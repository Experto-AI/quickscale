"""Tests for blog models"""

import os
import warnings
from contextlib import nullcontext
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils.text import slugify
from PIL import Image

from quickscale_modules_blog import _storage
from quickscale_modules_blog.models import (
    _build_public_media_url,
    _prepare_thumbnail_image,
    _save_format_from_name,
    _thumbnail_save_kwargs,
    AuthorProfile,
    blog_media_upload_to,
    BlogMediaAsset,
    Category,
    Post,
    Tag,
)
from quickscale_modules_orgs.models import Organization
from quickscale_modules_storage.exceptions import StorageError

User = get_user_model()


def _uploaded_test_image(filename: str, image_format: str) -> SimpleUploadedFile:
    """Create an in-memory image upload whose name lies about its format."""
    image_bytes = BytesIO()
    Image.new("RGB", (32, 32), color="green").save(image_bytes, format=image_format)
    return SimpleUploadedFile(
        filename,
        image_bytes.getvalue(),
        content_type="text/html",
    )


class TestModelHelpers:
    """Tests for blog model helper functions."""

    def test_build_public_media_url_returns_empty_for_blank_reference(self, settings):
        """Blank media references should resolve to an empty URL."""
        settings.QS_STORAGE_PUBLIC_BASE_URL = ""
        settings.MEDIA_URL = "/media/"

        assert _build_public_media_url("") == ""

    def test_build_public_media_url_uses_configured_public_base_url(self, settings):
        """Configured CDN/public base URL should take precedence."""
        settings.QS_STORAGE_PUBLIC_BASE_URL = "https://cdn.example.com/media"
        settings.MEDIA_URL = "/media/"

        assert (
            _build_public_media_url("blog/images/example.png")
            == "https://cdn.example.com/media/blog/images/example.png"
        )

    def test_build_public_media_url_normalizes_relative_media_url(self, settings):
        """Relative MEDIA_URL values should be normalized into a public path."""
        settings.QS_STORAGE_PUBLIC_BASE_URL = ""
        settings.MEDIA_URL = "uploads"

        assert _build_public_media_url("blog/images/example.png") == (
            "/uploads/blog/images/example.png"
        )

    @pytest.mark.parametrize(
        ("file_name", "detected_format", "expected_format"),
        [
            ("example.jpg", None, "JPEG"),
            ("example.jpeg", None, "JPEG"),
            ("example.png", None, "PNG"),
            ("example.webp", None, "WEBP"),
            ("example.gif", None, "GIF"),
            ("example.unknown", None, "JPEG"),
            ("example.bin", "JPG", "JPEG"),
            ("example.bin", "png", "PNG"),
        ],
    )
    def test_save_format_from_name_resolves_supported_formats(
        self,
        file_name,
        detected_format,
        expected_format,
    ):
        """Thumbnail save format inference should cover extensions and detected types."""
        assert _save_format_from_name(file_name, detected_format) == expected_format

    def test_thumbnail_save_kwargs_match_format_expectations(self):
        """Thumbnail save options should match the target image format."""
        assert _thumbnail_save_kwargs("JPEG") == {"quality": 85, "optimize": True}
        assert _thumbnail_save_kwargs("WEBP") == {"quality": 85, "optimize": True}
        assert _thumbnail_save_kwargs("PNG") == {"optimize": True}
        assert _thumbnail_save_kwargs("GIF") == {}

    def test_prepare_thumbnail_image_converts_non_rgb_jpeg(self):
        """JPEG thumbnails should be converted to an RGB-compatible mode."""
        image = Image.new("RGBA", (20, 20), color="navy")

        prepared = _prepare_thumbnail_image(image, "JPEG")

        assert prepared.mode == "RGB"

    def test_prepare_thumbnail_image_leaves_non_jpeg_modes_unchanged(self):
        """Non-JPEG thumbnail formats should preserve the source image mode."""
        image = Image.new("RGBA", (20, 20), color="teal")

        prepared = _prepare_thumbnail_image(image, "PNG")

        assert prepared.mode == "RGBA"

    @pytest.mark.parametrize(
        ("image_format", "expected_extension"),
        [
            ("JPEG", ".jpg"),
            ("PNG", ".png"),
            ("WEBP", ".webp"),
            ("GIF", ".gif"),
            ("BMP", ".bmp"),
            ("TIFF", ".tif"),
        ],
    )
    @pytest.mark.parametrize("storage_missing", [False, True])
    def test_blog_media_upload_to_uses_the_validated_format(
        self,
        image_format,
        expected_extension,
        storage_missing,
        tmp_path,
        settings,
    ):
        """A valid image named x.html is stored under its Pillow format."""
        settings.MEDIA_ROOT = str(tmp_path)
        asset = BlogMediaAsset(organization_id=uuid4())
        uploaded = _uploaded_test_image("x.html", image_format)

        if storage_missing:
            with patch.object(_storage, "storage_services", return_value=None):
                asset.file.save(uploaded.name, uploaded, save=False)
        else:
            asset.file.save(uploaded.name, uploaded, save=False)

        assert asset.file.name.startswith(
            f"org/{asset.organization_id.hex}/blog/uploads/"
        )
        assert asset.file.name.endswith(expected_extension)
        assert not asset.file.name.endswith(".html")

    def test_blog_media_upload_to_follows_replaced_content(
        self,
        tmp_path,
        settings,
    ):
        """Replacing the file derives the extension from the new bytes."""
        settings.MEDIA_ROOT = str(tmp_path)
        asset = BlogMediaAsset(organization_id=uuid4())
        asset.file.save(
            "first.png", _uploaded_test_image("first.png", "PNG"), save=False
        )
        assert asset.file.name.endswith(".png")

        with patch.object(_storage, "storage_services", return_value=None):
            asset.file.save(
                "x.html", _uploaded_test_image("x.html", "JPEG"), save=False
            )

        assert asset.file.name.endswith(".jpg")
        assert not asset.file.name.endswith(".html")

    def test_blog_media_upload_to_without_a_recorded_format_uses_bin(
        self,
        tmp_path,
        settings,
    ):
        """A builder driven without the FieldFile hook stores a neutral .bin."""
        settings.MEDIA_ROOT = str(tmp_path)
        asset = BlogMediaAsset(organization_id=uuid4())

        with patch.object(_storage, "storage_services", return_value=None):
            stored_name = blog_media_upload_to(asset, "x.html")

        assert stored_name.startswith(f"org/{asset.organization_id.hex}/blog/uploads/")
        assert stored_name.endswith(".bin")
        assert not stored_name.endswith(".html")


class TestStorageSeam:
    """The blog module reaches storage only through its guarded service seam."""

    def test_storage_services_resolves_the_installed_module(self):
        """The blog suite installs storage, so the real service module resolves."""
        services = _storage.storage_services()

        assert services is not None
        assert services.__name__ == "quickscale_modules_storage.services"

    def test_storage_services_is_none_while_the_module_is_off(self):
        """A switched-off storage seam resolves to None with no is_installed guard."""
        with patch(
            "quickscale_modules_storage.services.is_enabled", return_value=False
        ):
            assert _storage.storage_services() is None

    def test_build_public_media_url_falls_back_to_media_url_without_storage(
        self, settings
    ):
        """Without storage, the model helper uses MEDIA_URL and no storage setting."""
        settings.QS_STORAGE_PUBLIC_BASE_URL = "https://cdn.example.com/media"
        settings.MEDIA_URL = "/media/"

        with patch.object(_storage, "storage_services", return_value=None):
            assert (
                _build_public_media_url("blog/images/example.png")
                == "/media/blog/images/example.png"
            )

    def test_build_public_media_url_keeps_absolute_reference_without_storage(self):
        """Without storage, absolute references pass through unchanged."""
        absolute = "https://cdn.example.com/blog/images/example.png"

        with patch.object(_storage, "storage_services", return_value=None):
            assert _build_public_media_url(absolute) == absolute

    def test_build_public_media_url_keeps_leading_slash_without_storage(self):
        """Without storage, leading-slash references pass through unchanged."""
        reference = "/media/blog/images/example.png"

        with patch.object(_storage, "storage_services", return_value=None):
            assert _build_public_media_url(reference) == reference


@pytest.mark.django_db
class TestCategory:
    """Tests for Category model"""

    def test_category_creation(self, org, blog_org_scope):
        """Test creating a category"""
        with blog_org_scope(org):
            category = Category.objects.create(
                name="Technology",
                description="Tech posts",
                organization=org,
            )
        assert category.name == "Technology"
        assert category.slug == "technology"
        assert str(category) == "Technology"

    def test_category_auto_slug(self, org, blog_org_scope):
        """Test automatic slug generation"""
        with blog_org_scope(org):
            category = Category.objects.create(name="Web Development", organization=org)
        assert category.slug == "web-development"

    def test_category_get_absolute_url(self, org, blog_org_scope):
        """Test category URL generation returns flat route"""
        with blog_org_scope(org):
            category = Category.objects.create(name="Python", organization=org)
        url = category.get_absolute_url()
        assert url == "/blog/category/python/"
        assert "org" not in url


@pytest.mark.django_db
class TestTag:
    """Tests for Tag model"""

    def test_tag_creation(self, org, blog_org_scope):
        """Test creating a tag"""
        with blog_org_scope(org):
            tag = Tag.objects.create(name="Django", organization=org)
        assert tag.name == "Django"
        assert tag.slug == "django"
        assert str(tag) == "Django"

    def test_tag_auto_slug(self, org, blog_org_scope):
        """Test automatic slug generation"""
        with blog_org_scope(org):
            tag = Tag.objects.create(name="Machine Learning", organization=org)
        assert tag.slug == "machine-learning"

    def test_tag_get_absolute_url(self, org, blog_org_scope):
        """Test tag URL generation returns flat route"""
        with blog_org_scope(org):
            tag = Tag.objects.create(name="Python", organization=org)
        url = tag.get_absolute_url()
        assert url == "/blog/tag/python/"
        assert "org" not in url


@pytest.mark.django_db
class TestAuthorProfile:
    """Tests for AuthorProfile model"""

    def test_author_profile_creation(self, user):
        """Test creating an author profile"""
        profile = AuthorProfile.objects.create(
            user=user,
            bio="Test author bio",
        )
        assert profile.user == user
        assert profile.bio == "Test author bio"
        assert str(profile) == f"{user.username} - Author Profile"

    def test_get_avatar_url_uses_public_base_url(self, user, tmp_path, settings):
        """Author avatars should resolve through the storage public URL helper."""
        settings.MEDIA_ROOT = str(tmp_path)
        settings.QS_STORAGE_PUBLIC_BASE_URL = "https://cdn.example.com/media"

        image = Image.new("RGB", (200, 200), color="teal")
        image_path = tmp_path / "avatar.png"
        image.save(str(image_path), format="PNG")

        with open(image_path, "rb") as image_handle:
            uploaded_file = SimpleUploadedFile(
                "avatar.png",
                image_handle.read(),
                content_type="image/png",
            )

        profile = AuthorProfile.objects.create(
            user=user,
            bio="Test author bio",
            avatar=uploaded_file,
        )

        assert profile.avatar.name.startswith(f"user/{user.pk}/blog/avatars/")
        assert profile.get_avatar_url().startswith(
            f"https://cdn.example.com/media/user/{user.pk}/blog/avatars/"
        )

    def test_avatar_upload_refuses_an_unsaved_user(self, tmp_path, settings):
        """An in-memory user is not a saved owner, even before it has a pk."""
        settings.MEDIA_ROOT = str(tmp_path)
        profile = AuthorProfile(user=User(username="unsaved-avatar"))

        with pytest.raises(StorageError, match="must be saved"):
            profile.avatar.save(
                "avatar.png",
                _uploaded_test_image("avatar.png", "PNG"),
                save=False,
            )


@pytest.mark.django_db
class TestPost:
    """Tests for Post model"""

    def test_post_creation(self, author_user, org, blog_org_scope):
        """Test creating a blog post"""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Test Post",
                author=author_user,
                content="# Test Content\n\nThis is a test post.",
                status="draft",
                organization=org,
            )
        assert post.title == "Test Post"
        assert post.slug == "test-post"
        assert post.author == author_user
        assert post.status == "draft"
        assert str(post) == "Test Post"

    def test_post_auto_slug(self, author_user, org, blog_org_scope):
        """Test automatic slug generation"""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="My Awesome Blog Post",
                author=author_user,
                content="Content here",
                organization=org,
            )
        assert post.slug == "my-awesome-blog-post"

    def test_post_auto_excerpt(self, author_user, org, blog_org_scope):
        """Test automatic excerpt generation"""
        long_content = "A" * 500  # 500 characters
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Test",
                author=author_user,
                content=long_content,
                organization=org,
            )
        assert len(post.excerpt) <= 303  # 300 + "..."
        assert post.excerpt.endswith("...")

    def test_post_manual_excerpt(self, author_user, org, blog_org_scope):
        """Test manual excerpt"""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Test",
                author=author_user,
                content="Long content here",
                excerpt="Custom excerpt",
                organization=org,
            )
        assert post.excerpt == "Custom excerpt"

    def test_post_partial_save_persists_a_generated_slug(
        self, author_user, org, blog_org_scope
    ):
        """A partial save writes the slug it derives from the new title."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Original Title",
                author=author_user,
                content="Content",
                organization=org,
            )
        post.slug = ""
        post.title = "Renamed Title"

        with blog_org_scope(org):
            post.save(update_fields=["title"])
            post.refresh_from_db()

        assert post.slug == "renamed-title"
        assert post.slug_history == ["original-title"]

    def test_post_partial_save_persists_a_generated_excerpt(
        self, author_user, org, blog_org_scope
    ):
        """A partial save writes the excerpt it derives from the new content."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Excerpt Post",
                author=author_user,
                content="Original content",
                organization=org,
            )
        post.content = "Rewritten content"
        post.excerpt = ""

        with blog_org_scope(org):
            post.save(update_fields=["content"])
            post.refresh_from_db()

        assert post.excerpt == "Rewritten content"

    def test_title_only_partial_save_keeps_an_unsaved_excerpt(
        self, author_user, org, blog_org_scope
    ):
        """A partial save does not persist an excerpt derived from unsaved content."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Title Only",
                author=author_user,
                content="Original content",
                organization=org,
            )
        post.title = "Renamed Title"
        post.content = "Private unsaved draft"
        post.excerpt = ""

        with blog_org_scope(org):
            post.save(update_fields=["title"])
            post.refresh_from_db()

        assert post.title == "Renamed Title"
        assert post.content == "Original content"
        assert post.excerpt == "Original content"

    def test_excerpt_only_save_with_unsaved_published_status_keeps_draft_markers(
        self, author_user, org, blog_org_scope
    ):
        """An excerpt-only save never publishes through a staged status."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Staged Publish",
                author=author_user,
                content="Original content",
                status="draft",
                organization=org,
            )
        post.status = "published"
        post.published_at = post.created_at
        post.excerpt = "Edited excerpt"

        with blog_org_scope(org):
            post.save(update_fields=["excerpt"])
            post.refresh_from_db()

        assert post.status == "draft"
        assert post.published_at is None
        assert post.ever_published is False
        assert post.excerpt == "Edited excerpt"

        with blog_org_scope(org):
            post.status = "published"
            post.save()
            post.refresh_from_db()

        assert post.status == "published"
        assert post.published_at is not None
        assert post.ever_published is True

    def test_status_only_republication_keeps_the_stored_published_at(
        self, author_user, org, blog_org_scope
    ):
        """A status-only republication never restamps the first publication."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Republication",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )
            published_at = post.published_at
            assert published_at is not None
            post.status = "draft"
            post.save()
            post.published_at = None
            post.status = "published"
            post.save(update_fields=["status"])
            post.refresh_from_db()

        assert post.status == "published"
        assert post.published_at == published_at
        assert post.ever_published is True

    def test_excerpt_only_save_with_unsaved_withdrawal_keeps_published_markers(
        self, author_user, org, blog_org_scope
    ):
        """An excerpt-only save never withdraws through a staged status."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Staged Withdrawal",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )
        published_at = post.published_at
        assert published_at is not None
        post.status = "draft"
        post.excerpt = "Edited excerpt"

        with blog_org_scope(org):
            post.save(update_fields=["excerpt"])
            post.refresh_from_db()

        assert post.status == "published"
        assert post.published_at == published_at
        assert post.ever_published is True
        assert post.excerpt == "Edited excerpt"

    def test_non_slug_partial_save_keeps_an_unsaved_slug(
        self, author_user, org, blog_org_scope
    ):
        """A partial save does not publish a slug derived from an unsaved title."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Original Title",
                author=author_user,
                content="Content",
                organization=org,
            )
        post.title = "Unsaved Title"
        post.slug = ""

        with blog_org_scope(org):
            post.save(update_fields=["status"])
            post.refresh_from_db()

        assert post.title == "Original Title"
        assert post.slug == "original-title"
        assert post.slug_history == []

    def test_post_empty_update_fields_remains_a_noop(
        self, author_user, org, blog_org_scope
    ):
        """An empty update_fields keeps Django's no-op and leaves the row alone."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="No Op",
                author=author_user,
                content="Content",
                organization=org,
            )
        post.slug = ""
        post.title = "Ignored Title"
        post.excerpt = ""

        with blog_org_scope(org):
            post.save(update_fields=[])
            post.refresh_from_db()

        assert post.title == "No Op"
        assert post.slug == "no-op"
        assert post.excerpt == "Content"

    def test_post_published_at_auto_set(self, author_user, org, blog_org_scope):
        """Test published_at is set when status changes to published"""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Test",
                author=author_user,
                content="Content",
                status="draft",
                organization=org,
            )
        assert post.published_at is None

        with blog_org_scope(org):
            post.status = "published"
            post.save()
        assert post.published_at is not None

    def test_published_post_with_unslugifiable_title_is_rejected(
        self, author_user, org, blog_org_scope
    ):
        """Publishing with neither a usable slug nor a derivable one fails."""
        with blog_org_scope(org):
            with pytest.raises(ValidationError) as excinfo:
                Post.objects.create(
                    title="!!!",
                    author=author_user,
                    content="Content",
                    status="published",
                    organization=org,
                )

        assert "slug" in excinfo.value.message_dict
        with blog_org_scope(org):
            assert not Post.objects.filter(title="!!!").exists()

    def test_draft_post_with_unslugifiable_title_keeps_blank_slug(
        self, author_user, org, blog_org_scope
    ):
        """A draft may hold the blank slug its title cannot derive."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="東京",
                author=author_user,
                content="Content",
                status="draft",
                organization=org,
            )
            post.clean()

        assert post.slug == ""
        assert post.status == "draft"

    def test_publishing_transition_rejects_unslugifiable_title(
        self, author_user, org, blog_org_scope
    ):
        """Flipping a blank-slug draft to published is refused without effects."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="!!!",
                author=author_user,
                content="Content",
                status="draft",
                organization=org,
            )
            post.status = "published"

            with pytest.raises(ValidationError):
                post.save()

            post.refresh_from_db()

        assert post.status == "draft"
        assert post.published_at is None

    def test_status_only_publish_rejects_legacy_blank_slug(
        self, author_user, org, blog_org_scope
    ):
        """A status-only publish of an unslugifiable legacy row is refused."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="!!!",
                author=author_user,
                content="Content",
                status="draft",
                organization=org,
            )
            post.status = "published"

            with pytest.raises(ValidationError):
                post.save(update_fields=["status"])

            post.refresh_from_db()

        assert post.status == "draft"
        assert post.published_at is None

    def test_status_only_publish_derives_slug_from_persisted_title(
        self, author_user, org, blog_org_scope
    ):
        """A status-only publish derives the slug the persisted title yields."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Legacy Title",
                author=author_user,
                content="Content",
                status="draft",
                organization=org,
            )
            Post.objects.filter(pk=post.pk).update(slug="")
            post.refresh_from_db()
            post.status = "published"
            post.save(update_fields=["status"])
            post.refresh_from_db()

        assert post.status == "published"
        assert post.slug == "legacy-title"
        assert post.published_at is not None

    def test_partial_publish_cannot_derive_slug_from_unsaved_title(
        self, author_user, org, blog_org_scope
    ):
        """A slug-only partial publish derives from the persisted title, not memory."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="東京",
                author=author_user,
                content="Content",
                status="draft",
                organization=org,
            )
            assert post.slug == ""
            post.title = "Unsaved English title"
            post.status = "published"

            with pytest.raises(ValidationError):
                post.save(update_fields=["status", "slug"])

            post.refresh_from_db()

        assert post.status == "draft"
        assert post.title == "東京"
        assert post.slug == ""

    def test_partial_edit_with_staged_title_keeps_legacy_blank_slug(
        self, author_user, org, blog_org_scope
    ):
        """A partial edit ignores a staged title for the legacy slug exemption."""
        with blog_org_scope(org):
            Post.objects.create(
                title="Repair Title",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )
            post = Post.objects.create(
                title="Repair Title",
                slug="legacy-slug",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )
            Post.objects.filter(pk=post.pk).update(slug="")
            post.refresh_from_db()
            post.title = "Staged Title"
            post.excerpt = "Edited excerpt"

            post.save(update_fields=["status", "slug", "excerpt"])
            post.refresh_from_db()

        assert post.title == "Repair Title"
        assert post.slug == ""
        assert post.excerpt == "Edited excerpt"
        assert post.status == "published"

    def test_explicit_unusable_slug_is_replaced_by_derived_on_publish(
        self, author_user, org, blog_org_scope
    ):
        """Publishing replaces an unusable explicit slug with the derived one."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Good Title",
                slug="!!!",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )

        assert post.slug == "good-title"

    def test_published_clean_rejects_unslugifiable_title(
        self, author_user, org, blog_org_scope
    ):
        """Form validation refuses a published post with no usable slug."""
        with blog_org_scope(org):
            post = Post(
                title="!!!",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )

            with pytest.raises(ValidationError) as excinfo:
                post.clean()

            Post(
                title="Good Title",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            ).clean()

        assert "slug" in excinfo.value.message_dict

    def test_already_published_blank_slug_partial_edit_saves(
        self, author_user, org, blog_org_scope
    ):
        """An unrelated partial edit of a legacy blank-slug row is not blocked."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Legacy Edit",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )
            Post.objects.filter(pk=post.pk).update(slug="")
            post.refresh_from_db()
            post.excerpt = "Edited excerpt"
            post.save(update_fields=["excerpt"])
            post.refresh_from_db()

        assert post.slug == ""
        assert post.excerpt == "Edited excerpt"

    def test_published_clean_allows_unrelated_edit_of_legacy_blank_slug(
        self, author_user, org, blog_org_scope
    ):
        """Form validation leaves an unchanged legacy blank slug editable."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="東京",
                slug="legacy-slug",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )
            Post.objects.filter(pk=post.pk).update(slug="")
            post.refresh_from_db()
            post.excerpt = "Edited excerpt"

            post.clean()
            post.save(update_fields=["excerpt"])
            post.refresh_from_db()

        assert post.slug == ""
        assert post.excerpt == "Edited excerpt"

    def test_published_clean_rejects_derived_slug_collision(
        self, author_user, org, blog_org_scope
    ):
        """Form validation refuses a derived slug another post already owns."""
        with blog_org_scope(org):
            Post.objects.create(
                title="Repair Title",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )
            candidate = Post(
                title="Repair Title",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )

            with pytest.raises(ValidationError) as excinfo:
                candidate.clean()

            Post(
                title="Available Title",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            ).clean()

        assert "slug" in excinfo.value.message_dict

    def test_published_clean_collision_leaves_the_instance_retryable(
        self, author_user, org, blog_org_scope
    ):
        """A rejected derived slug is not assigned, so fixing the title retries cleanly."""
        with blog_org_scope(org):
            Post.objects.create(
                title="Taken Title",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )
            candidate = Post(
                title="Taken Title",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )

            with pytest.raises(ValidationError):
                candidate.clean()

            assert candidate.slug == ""
            candidate.title = "Free Title"
            candidate.clean()

        assert candidate.slug == "free-title"

    def test_publishing_transition_rejects_derived_slug_collision(
        self, author_user, org, blog_org_scope
    ):
        """Publishing with a colliding derived slug fails without effects."""
        with blog_org_scope(org):
            Post.objects.create(
                title="Repair Title",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )
            post = Post.objects.create(
                title="Legacy Post",
                author=author_user,
                content="Content",
                status="draft",
                organization=org,
            )
            Post.objects.filter(pk=post.pk).update(slug="")
            post.refresh_from_db()
            post.title = "Repair Title"
            post.status = "published"

            with pytest.raises(ValidationError) as excinfo:
                post.save()

            post.refresh_from_db()

        assert "slug" in excinfo.value.message_dict
        assert post.status == "draft"

    def test_published_full_save_with_taken_derived_slug_keeps_blank_slug(
        self, author_user, org, blog_org_scope
    ):
        """An unrelated full save of a legacy row never rewrites its blank slug."""
        with blog_org_scope(org):
            Post.objects.create(
                title="Repair Title",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )
            post = Post.objects.create(
                title="Repair Title",
                slug="legacy-slug",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )
            Post.objects.filter(pk=post.pk).update(slug="")
            post.refresh_from_db()
            post.excerpt = "Edited excerpt"

            post.clean()
            post.save()
            post.refresh_from_db()

        assert post.slug == ""
        assert post.excerpt == "Edited excerpt"
        assert post.status == "published"

    def test_draft_save_rejects_colliding_derived_slug(
        self, author_user, org, blog_org_scope
    ):
        """A draft whose derived slug is taken fails as a slug error, not a 500."""
        with blog_org_scope(org):
            Post.objects.create(
                title="Repair Title",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )
            post = Post.objects.create(
                title="Legacy Post",
                slug="legacy-slug",
                author=author_user,
                content="Content",
                status="draft",
                organization=org,
            )
            Post.objects.filter(pk=post.pk).update(slug="")
            post.refresh_from_db()
            post.title = "Repair Title"

            with pytest.raises(ValidationError) as excinfo:
                post.save()

            post.refresh_from_db()

        assert "slug" in excinfo.value.message_dict
        assert post.slug == ""
        assert post.title == "Legacy Post"
        assert post.status == "draft"

    def test_draft_save_derives_available_slug_without_publishing(
        self, author_user, org, blog_org_scope
    ):
        """A draft repair derives an available slug and stays a draft."""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Legacy Post",
                slug="legacy-slug",
                author=author_user,
                content="Content",
                status="draft",
                organization=org,
            )
            Post.objects.filter(pk=post.pk).update(slug="")
            post.refresh_from_db()
            post.title = "Available Title"
            post.save()
            post.refresh_from_db()

        assert post.slug == "available-title"
        assert post.status == "draft"
        assert post.published_at is None

    def test_published_clean_assigns_the_derived_slug_it_will_write(
        self, author_user, org, blog_org_scope
    ):
        """Validation normalizes a blank slug to the derived slug persistence uses."""
        with blog_org_scope(org):
            post = Post(
                title="New public article",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )

            post.clean()

        assert post.slug == "new-public-article"

    def test_published_clean_rejects_overlong_derived_slug(
        self, author_user, org, blog_org_scope
    ):
        """A derived slug past the field bound is a slug error, not a database crash."""
        title = "ﬃ" * 67
        assert len(slugify(title)) == 201
        with blog_org_scope(org):
            post = Post(
                title=title,
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )

            with pytest.raises(ValidationError) as excinfo:
                post.clean()

        assert "slug" in excinfo.value.message_dict

    def test_draft_save_rejects_overlong_derived_slug(
        self, author_user, org, blog_org_scope
    ):
        """Derivation refuses an overlong slug on draft saves too."""
        title = "ﬃ" * 67
        with blog_org_scope(org):
            with pytest.raises(ValidationError) as excinfo:
                Post.objects.create(
                    title=title,
                    author=author_user,
                    content="Content",
                    status="draft",
                    organization=org,
                )

        assert "slug" in excinfo.value.message_dict
        with blog_org_scope(org):
            assert not Post.objects.filter(title=title).exists()

    def test_overlong_derived_slug_error_leaves_the_instance_retryable(
        self, author_user, org, blog_org_scope
    ):
        """Shortening the title after an overlong error lets the same instance save."""
        with blog_org_scope(org):
            post = Post(
                title="ﬃ" * 67,
                slug="!!!",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )

            with pytest.raises(ValidationError):
                post.save()

            assert post.slug == "!!!"
            post.title = "Good Title"
            post.save()

        assert post.slug == "good-title"
        assert post.status == "published"

    def test_post_with_category_and_tags(self, author_user, org, blog_org_scope):
        """Test post with category and tags"""
        with blog_org_scope(org):
            category = Category.objects.create(name="Tech", organization=org)
            tag1 = Tag.objects.create(name="Python", organization=org)
            tag2 = Tag.objects.create(name="Django", organization=org)

            post = Post.objects.create(
                title="Test",
                author=author_user,
                content="Content",
                category=category,
                organization=org,
            )
            post.tags.add(tag1, tag2)

            assert post.category == category
            assert post.tags.count() == 2
            assert tag1 in post.tags.all()
            assert tag2 in post.tags.all()

    def test_post_get_absolute_url(self, author_user, org, blog_org_scope):
        """Test post URL generation returns flat route"""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Test Post",
                author=author_user,
                content="Content",
                organization=org,
            )
        url = post.get_absolute_url()
        assert url == "/blog/post/test-post/"
        assert "org" not in url

    def test_post_short_content_no_ellipsis(self, author_user, org, blog_org_scope):
        """Test excerpt for short content has no ellipsis"""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Short",
                author=author_user,
                content="Short content",
                organization=org,
            )
        assert post.excerpt == "Short content"
        assert not post.excerpt.endswith("...")

    def test_post_save_with_featured_image(
        self, author_user, org, tmp_path, settings, blog_org_scope
    ):
        """Test saving a post with a featured image triggers thumbnail generation"""
        settings.MEDIA_ROOT = str(tmp_path)

        # Create a test image
        img_dir = tmp_path / "blog" / "images"
        img_dir.mkdir(parents=True)
        img_path = img_dir / "test.jpg"
        img = Image.new("RGB", (1200, 800), color="red")
        img.save(str(img_path), format="JPEG")

        # Create post with featured image
        with open(str(img_path), "rb") as f:
            image_file = SimpleUploadedFile(
                "test.jpg", f.read(), content_type="image/jpeg"
            )
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Image Post",
                author=author_user,
                content="Content with image",
                featured_image=image_file,
                organization=org,
            )

        # Verify thumbnails were generated
        image_dir = os.path.dirname(post.featured_image.path)
        thumb_dir = os.path.join(image_dir, "thumbnails")
        assert os.path.isdir(thumb_dir)
        assert post.featured_image.name.startswith(f"org/{org.id.hex}/blog/images/")

        # Check both small and medium thumbnails exist
        assert any("small" in f for f in os.listdir(thumb_dir))
        assert any("medium" in f for f in os.listdir(thumb_dir))

    def test_legacy_original_gets_owner_scoped_thumbnails(
        self, author_user, org, tmp_path, settings, blog_org_scope
    ):
        """A derivative written for a pre-owner original is owner-scoped."""
        settings.MEDIA_ROOT = str(tmp_path)
        legacy_dir = tmp_path / "blog" / "images"
        legacy_dir.mkdir(parents=True)
        Image.new("RGB", (1200, 800), color="silver").save(
            str(legacy_dir / "legacy.png"), format="PNG"
        )

        with blog_org_scope(org):
            post = Post.objects.create(
                title="Legacy Image Post",
                author=author_user,
                content="Content",
                featured_image="blog/images/legacy.png",
                organization=org,
            )

        owner_thumbnails = (
            tmp_path / "org" / org.id.hex / "blog" / "images" / "thumbnails"
        )
        assert post.featured_image.name == "blog/images/legacy.png"
        assert {path.name for path in owner_thumbnails.iterdir()} >= {
            "legacy_small.png",
            "legacy_medium.png",
        }
        assert not (legacy_dir / "thumbnails").exists()
        assert post.get_thumbnail_url("medium").endswith(
            f"/org/{org.id.hex}/blog/images/thumbnails/legacy_medium.png"
        )

    def test_get_thumbnail_url_with_image(
        self, author_user, org, tmp_path, settings, blog_org_scope
    ):
        """Test get_thumbnail_url returns correct URL when image exists"""
        settings.MEDIA_ROOT = str(tmp_path)
        settings.QS_STORAGE_PUBLIC_BASE_URL = "https://cdn.example.com/media"

        img_dir = tmp_path / "blog" / "images"
        img_dir.mkdir(parents=True)
        img_path = tmp_path / "thumb_test.jpg"
        img = Image.new("RGB", (1200, 800), color="blue")
        img.save(str(img_path), format="JPEG")

        with open(str(img_path), "rb") as f:
            image_file = SimpleUploadedFile(
                "thumb_test.jpg", f.read(), content_type="image/jpeg"
            )
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Thumbnail Post",
                author=author_user,
                content="Content",
                featured_image=image_file,
                organization=org,
            )

        medium_url = post.get_thumbnail_url("medium")
        assert medium_url.startswith("https://cdn.example.com/media/")
        assert "thumbnails" in medium_url
        assert "medium" in medium_url

        small_url = post.get_thumbnail_url("small")
        assert small_url.startswith("https://cdn.example.com/media/")
        assert "thumbnails" in small_url
        assert "small" in small_url

    def test_get_thumbnail_url_without_image(self, author_user, org, blog_org_scope):
        """Test get_thumbnail_url returns empty string when no image"""
        with blog_org_scope(org):
            post = Post.objects.create(
                title="No Image Post",
                author=author_user,
                content="Content",
                organization=org,
            )
        assert post.get_thumbnail_url() == ""
        assert post.get_thumbnail_url("small") == ""

    def test_get_thumbnail_url_falls_back_to_original_if_missing_variant(
        self,
        author_user,
        org,
        tmp_path,
        settings,
        blog_org_scope,
    ):
        """Test thumbnail URL falls back to the original image when variant is absent."""
        settings.MEDIA_ROOT = str(tmp_path)

        img_dir = tmp_path / "blog" / "images"
        img_dir.mkdir(parents=True)
        img_path = img_dir / "fallback.jpg"
        img = Image.new("RGB", (1200, 800), color="purple")
        img.save(str(img_path), format="JPEG")

        with open(str(img_path), "rb") as f:
            image_file = SimpleUploadedFile(
                "fallback.jpg", f.read(), content_type="image/jpeg"
            )
        with blog_org_scope(org):
            post = Post.objects.create(
                title="Fallback Post",
                author=author_user,
                content="Content",
                featured_image=image_file,
                organization=org,
            )

        assert post.get_thumbnail_url("large") == post.featured_image.url

    def test_get_featured_image_url_uses_public_base_url(
        self,
        author_user,
        org,
        tmp_path,
        settings,
        blog_org_scope,
    ):
        """Featured image public URL should be helper-backed when configured."""
        settings.MEDIA_ROOT = str(tmp_path)
        settings.QS_STORAGE_PUBLIC_BASE_URL = "https://cdn.example.com/media"

        image = Image.new("RGB", (800, 450), color="purple")
        image_path = tmp_path / "featured-helper.png"
        image.save(str(image_path), format="PNG")

        with open(image_path, "rb") as image_handle:
            uploaded_file = SimpleUploadedFile(
                "featured-helper.png",
                image_handle.read(),
                content_type="image/png",
            )

        with blog_org_scope(org):
            post = Post.objects.create(
                title="Helper Image Post",
                author=author_user,
                content="Content",
                featured_image=uploaded_file,
                organization=org,
            )

        assert post.get_featured_image_url().startswith(
            f"https://cdn.example.com/media/org/{org.id.hex}/blog/images/"
        )

    def test_generate_thumbnails_skips_non_filesystem_storage_path(
        self,
        author_user,
        org,
        tmp_path,
        settings,
        monkeypatch,
        blog_org_scope,
    ):
        """Test thumbnail generation exits cleanly when storage cannot open the source image."""
        settings.MEDIA_ROOT = str(tmp_path)

        image_bytes = BytesIO()
        Image.new("RGB", (400, 300), color="black").save(image_bytes, format="JPEG")
        image_file = SimpleUploadedFile(
            "remote.jpg",
            image_bytes.getvalue(),
            content_type="image/jpeg",
        )

        with blog_org_scope(org):
            post = Post.objects.create(
                title="Remote Storage Post",
                author=author_user,
                content="Content",
                featured_image=image_file,
                organization=org,
            )

        def _raise_not_implemented(*_args, **_kwargs):
            raise NotImplementedError

        monkeypatch.setattr(post.featured_image.storage, "open", _raise_not_implemented)
        post._generate_thumbnails()

    def test_generate_thumbnails_with_storage_open_without_filesystem_path(
        self,
        author_user,
        org,
        tmp_path,
        settings,
        monkeypatch,
        blog_org_scope,
    ):
        """Thumbnail generation should work via storage I/O without relying on `.path`."""
        settings.MEDIA_ROOT = str(tmp_path)
        settings.QS_STORAGE_PUBLIC_BASE_URL = "https://cdn.example.com/media"

        image_bytes = BytesIO()
        Image.new("RGB", (1200, 800), color="orange").save(
            image_bytes,
            format="JPEG",
        )
        image_file = SimpleUploadedFile(
            "remote-generated.jpg",
            image_bytes.getvalue(),
            content_type="image/jpeg",
        )

        with blog_org_scope(org):
            post = Post.objects.create(
                title="Remote Thumbnail Post",
                author=author_user,
                content="Content",
                featured_image=image_file,
                organization=org,
            )

        original_bytes = post.featured_image.read()
        stored_files: dict[str, bytes] = {post.featured_image.name: original_bytes}

        def _raise_not_implemented(_: str) -> str:
            raise NotImplementedError

        def _open(name: str, mode: str = "rb") -> BytesIO:
            return BytesIO(stored_files[name])

        def _save(name: str, content) -> str:
            stored_files[name] = content.read()
            return name

        def _exists(name: str) -> bool:
            return name in stored_files

        def _delete(name: str) -> None:
            stored_files.pop(name, None)

        monkeypatch.setattr(post.featured_image.storage, "path", _raise_not_implemented)
        monkeypatch.setattr(post.featured_image.storage, "open", _open)
        monkeypatch.setattr(post.featured_image.storage, "save", _save)
        monkeypatch.setattr(post.featured_image.storage, "exists", _exists)
        monkeypatch.setattr(post.featured_image.storage, "delete", _delete)
        post._generate_thumbnails()

        thumbnail_name = post._get_thumbnail_name("medium")
        assert post.featured_image.storage.exists(thumbnail_name)
        assert post.get_thumbnail_url("medium").startswith(
            "https://cdn.example.com/media/"
        )

    def test_generate_thumbnails_ignores_decompression_bomb_error(
        self,
        author_user,
        org,
        tmp_path,
        settings,
        blog_org_scope,
    ):
        """Thumbnail generation should swallow decompression-bomb image failures."""
        settings.MEDIA_ROOT = str(tmp_path)

        image = Image.new("RGB", (1200, 800), color="maroon")
        image_path = tmp_path / "bomb.jpg"
        image.save(str(image_path), format="JPEG")

        with open(image_path, "rb") as image_handle:
            uploaded_file = SimpleUploadedFile(
                "bomb.jpg",
                image_handle.read(),
                content_type="image/jpeg",
            )

        original_open = Image.open
        open_calls = 0

        def _bomb_after_the_upload_is_stored(*args, **kwargs):
            """Let the format capture read the upload; bomb only the thumbnail."""
            nonlocal open_calls
            open_calls += 1
            if open_calls == 1:
                return original_open(*args, **kwargs)
            raise Image.DecompressionBombError("too many pixels")

        with patch(
            "quickscale_modules_blog.models.Image.open",
            side_effect=_bomb_after_the_upload_is_stored,
        ):
            with blog_org_scope(org):
                post = Post.objects.create(
                    title="Bomb Post",
                    author=author_user,
                    content="Content",
                    featured_image=uploaded_file,
                    organization=org,
                )

        assert post.featured_image.name.endswith(".jpg")
        assert not os.path.exists(
            os.path.join(os.path.dirname(post.featured_image.path), "thumbnails")
        )

    def test_generate_thumbnails_ignores_decompression_bomb_warning(
        self,
        author_user,
        org,
        tmp_path,
        settings,
        blog_org_scope,
    ):
        """Thumbnail generation should treat warning-level decompression bombs as fatal."""
        settings.MEDIA_ROOT = str(tmp_path)

        image = Image.new("RGB", (1200, 800), color="olive")
        image_path = tmp_path / "warning-bomb.jpg"
        image.save(str(image_path), format="JPEG")

        with open(image_path, "rb") as image_handle:
            uploaded_file = SimpleUploadedFile(
                "warning-bomb.jpg",
                image_handle.read(),
                content_type="image/jpeg",
            )

        original_open = Image.open

        def _warn_then_open(*args, **kwargs):
            warnings.warn(
                "too many pixels",
                Image.DecompressionBombWarning,
                stacklevel=2,
            )
            return original_open(*args, **kwargs)

        with patch(
            "quickscale_modules_blog.models.Image.open",
            side_effect=_warn_then_open,
        ):
            with blog_org_scope(org):
                post = Post.objects.create(
                    title="Warning Bomb Post",
                    author=author_user,
                    content="Content",
                    featured_image=uploaded_file,
                    organization=org,
                )

        assert post.featured_image.name.endswith(".jpg")
        assert not os.path.exists(
            os.path.join(os.path.dirname(post.featured_image.path), "thumbnails")
        )

    def test_helper_backed_urls_do_not_depend_on_storage_url(
        self,
        author_user,
        org,
        tmp_path,
        settings,
        blog_org_scope,
    ):
        """Public featured/thumbnail URLs should not call storage `.url` when helper-backed."""
        settings.MEDIA_ROOT = str(tmp_path)
        settings.QS_STORAGE_PUBLIC_BASE_URL = "https://cdn.example.com/media"

        image = Image.new("RGB", (1200, 800), color="navy")
        image_path = tmp_path / "helper-only.jpg"
        image.save(str(image_path), format="JPEG")

        with open(image_path, "rb") as image_handle:
            uploaded_file = SimpleUploadedFile(
                "helper-only.jpg",
                image_handle.read(),
                content_type="image/jpeg",
            )

        with blog_org_scope(org):
            post = Post.objects.create(
                title="Helper Only URLs",
                author=author_user,
                content="Content",
                featured_image=uploaded_file,
                organization=org,
            )

        with patch.object(
            post.featured_image.storage, "url", side_effect=AssertionError
        ):
            assert post.get_featured_image_url().startswith(
                f"https://cdn.example.com/media/org/{org.id.hex}/blog/images/"
            )
            thumbnail_url = post.get_thumbnail_url("medium")
            assert thumbnail_url.startswith(
                f"https://cdn.example.com/media/org/{org.id.hex}/blog/images/"
            )
            assert "/thumbnails/" in thumbnail_url


@pytest.mark.django_db
class TestBlogMediaAsset:
    """Tests for BlogMediaAsset model."""

    def test_blog_media_asset_creation(
        self, author_user, org, tmp_path, settings, blog_org_scope
    ):
        """Test creating a blog media asset stores metadata."""
        settings.MEDIA_ROOT = str(tmp_path)

        image = Image.new("RGB", (640, 360), color="green")
        image_path = tmp_path / "asset.png"
        image.save(str(image_path), format="PNG")

        with open(image_path, "rb") as image_handle:
            uploaded_file = SimpleUploadedFile(
                "asset.png",
                image_handle.read(),
                content_type="image/png",
            )

        with blog_org_scope(org):
            asset = BlogMediaAsset.objects.create(
                file=uploaded_file,
                alt="Diagram",
                kind=BlogMediaAsset.Kind.INLINE,
                original_filename="asset.png",
                width=640,
                height=360,
                uploaded_by=author_user,
                organization=org,
            )

        assert asset.alt == "Diagram"
        assert asset.kind == BlogMediaAsset.Kind.INLINE
        assert asset.width == 640
        assert asset.height == 360
        assert asset.uploaded_by == author_user
        assert asset.file.name.startswith(f"org/{org.id.hex}/blog/uploads/")

    @pytest.mark.parametrize("storage_missing", [False, True])
    def test_upload_refuses_an_unsaved_organization(
        self, storage_missing, tmp_path, settings
    ):
        """A preallocated organization UUID does not make the owner saved."""
        settings.MEDIA_ROOT = str(tmp_path)
        organization = Organization(name="Unsaved", slug="unsaved")
        asset = BlogMediaAsset(organization=organization)

        storage_seam = (
            patch.object(_storage, "storage_services", return_value=None)
            if storage_missing
            else nullcontext()
        )
        with (
            storage_seam,
            pytest.raises((StorageError, ValueError), match="must be saved"),
        ):
            asset.file.save(
                "x.png",
                _uploaded_test_image("x.png", "PNG"),
                save=False,
            )

    @pytest.mark.parametrize("storage_missing", [False, True])
    def test_upload_accepts_a_string_form_organization_uuid(
        self, storage_missing, org, tmp_path, settings
    ):
        """A bare UUID string id is a saved owner in either builder path."""
        settings.MEDIA_ROOT = str(tmp_path)
        asset = BlogMediaAsset(organization_id=str(org.pk))
        storage_seam = (
            patch.object(_storage, "storage_services", return_value=None)
            if storage_missing
            else nullcontext()
        )

        with storage_seam:
            asset.file.save(
                "x.png",
                _uploaded_test_image("x.png", "PNG"),
                save=False,
            )

        assert asset.file.name.startswith(f"org/{org.id.hex}/blog/uploads/")

    def test_blog_media_asset_legacy_key_remains_readable(self, org, blog_org_scope):
        """A pre-owner key stored before this change still resolves."""
        with blog_org_scope(org):
            asset = BlogMediaAsset.objects.create(
                file="blog/uploads/2026/03/legacy.png",
                original_filename="legacy.png",
                organization=org,
            )

        assert asset.file.name == "blog/uploads/2026/03/legacy.png"
        assert asset.file.url.endswith("/blog/uploads/2026/03/legacy.png")
