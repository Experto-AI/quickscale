"""Tests for blog's public service surface (Module Conventions rules 4, 23)."""

from __future__ import annotations

import inspect
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from django.test import override_settings
from PIL import Image

from quickscale_modules_blog import services
from quickscale_modules_blog.exceptions import (
    BlogError,
    BlogMediaUploadError,
    BlogMediaUploadValidationError,
    BlogPublishConflictError,
    BlogPublishError,
    BlogPublishValidationError,
)
from quickscale_modules_blog.models import BlogMediaAsset, Post, Tag

#: Exactly the names rule 23 makes the module's public service surface.
SERVICE_SURFACE = [
    "BlogError",
    "create_blog_media_asset_from_request",
    "create_published_post_from_payload",
    "is_enabled",
]


def test_services_publishes_exactly_the_declared_surface() -> None:
    """``__all__`` is the module's public surface, and nothing else is public."""
    assert services.__all__ == SERVICE_SURFACE
    for name in SERVICE_SURFACE:
        assert hasattr(services, name), f"{name} is missing from services.py"


def test_services_reexports_the_module_error_base() -> None:
    """Rule 10: ``services.py`` re-exports the one ``BlogError`` base."""
    assert services.BlogError is BlogError


@pytest.mark.parametrize(
    "name",
    [
        "create_blog_media_asset_from_request",
        "create_published_post_from_payload",
    ],
)
def test_publish_services_take_one_subject_then_keyword_only(name: str) -> None:
    """Rule 23: at most one leading subject; every other argument is keyword-only."""
    parameters = list(inspect.signature(getattr(services, name)).parameters.values())

    assert parameters[0].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert all(
        parameter.kind is inspect.Parameter.KEYWORD_ONLY for parameter in parameters[1:]
    )


@pytest.mark.django_db
class TestCreatePublishedPostFromPayload:
    """The publish operation answers through the module's own error classes."""

    def test_creates_a_published_post_scoped_to_the_organization(
        self,
        org,
        author_user,
        blog_org_scope,
    ) -> None:
        with blog_org_scope(org):
            post = services.create_published_post_from_payload(
                {"title": "Hello World", "content": "Body text"},
                author=author_user,
                organization=org,
            )

        assert post.slug == "hello-world"
        assert post.status == "published"
        assert post.author == author_user
        assert post.organization == org

    def test_links_tags_and_category_scoped_to_the_organization(
        self,
        org,
        author_user,
        blog_org_scope,
    ) -> None:
        from quickscale_modules_blog.models import Category

        with blog_org_scope(org):
            category = Category.objects.create(name="News", organization=org)
            post = services.create_published_post_from_payload(
                {
                    "title": "Tagged Post",
                    "content": "Body text",
                    "category_slug": category.slug,
                    "tags": ["Django", "Testing"],
                },
                author=author_user,
                organization=org,
            )
            tag_names = sorted(post.tags.values_list("name", flat=True))

        assert post.category == category
        assert tag_names == [
            "Django",
            "Testing",
        ]

    def test_invalid_payload_raises_the_module_validation_error(
        self,
        org,
        author_user,
    ) -> None:
        with pytest.raises(BlogPublishValidationError) as error:
            services.create_published_post_from_payload(
                {},
                author=author_user,
                organization=org,
            )

        assert error.value.errors == {
            "title": "This field is required",
            "content": "This field is required",
        }

    def test_title_at_the_model_bound_creates_a_post(
        self,
        org,
        author_user,
        blog_org_scope,
    ) -> None:
        title_max_length = Post._meta.get_field("title").max_length
        slug_max_length = Post._meta.get_field("slug").max_length
        title = "a" * title_max_length

        with blog_org_scope(org):
            post = services.create_published_post_from_payload(
                {"title": title, "content": "Body text"},
                author=author_user,
                organization=org,
            )

        assert post.title == title
        assert len(post.slug) == title_max_length
        assert len(post.slug) <= slug_max_length

    def test_title_over_the_model_bound_raises_the_module_validation_error(
        self,
        org,
        author_user,
    ) -> None:
        title_max_length = Post._meta.get_field("title").max_length
        title = "a" * (title_max_length + 1)

        with pytest.raises(BlogPublishValidationError) as error:
            services.create_published_post_from_payload(
                {"title": title, "content": "Body text"},
                author=author_user,
                organization=org,
            )

        assert error.value.errors == {
            "title": f"Must be {title_max_length} characters or fewer"
        }

    def test_tag_at_the_model_bound_is_created(
        self,
        org,
        author_user,
        blog_org_scope,
    ) -> None:
        tag_name = "a" * Tag._meta.get_field("name").max_length

        with blog_org_scope(org):
            post = services.create_published_post_from_payload(
                {"title": "Bounded Tag", "content": "Body text", "tags": [tag_name]},
                author=author_user,
                organization=org,
            )
            tag = Tag.all_objects.get(organization=org, slug=tag_name)
            assert post.tags.filter(pk=tag.pk).exists()

        assert tag.name == tag_name

    def test_tag_over_the_model_bound_raises_the_module_validation_error(
        self,
        org,
        author_user,
    ) -> None:
        tag_name_max_length = Tag._meta.get_field("name").max_length
        tag_name = "a" * (tag_name_max_length + 1)

        with pytest.raises(BlogPublishValidationError) as error:
            services.create_published_post_from_payload(
                {"title": "Bounded Tag", "content": "Body text", "tags": [tag_name]},
                author=author_user,
                organization=org,
            )

        assert error.value.errors == {
            "tags": f"Each tag must be {tag_name_max_length} characters or fewer"
        }

    def test_tag_slug_over_the_model_bound_raises_the_module_validation_error(
        self,
        org,
        author_user,
    ) -> None:
        tag_slug_max_length = Tag._meta.get_field("slug").max_length
        generated_slug = "x" * (tag_slug_max_length + 1)

        with patch.object(
            services,
            "slugify",
            side_effect=["valid-title", generated_slug],
        ):
            with pytest.raises(BlogPublishValidationError) as error:
                services.create_published_post_from_payload(
                    {
                        "title": "Valid Title",
                        "content": "Body text",
                        "tags": ["Valid Tag"],
                    },
                    author=author_user,
                    organization=org,
                )

        assert error.value.errors == {
            "tags": (
                "Each tag must generate a slug of "
                f"{tag_slug_max_length} characters or fewer"
            )
        }

    def test_featured_image_alt_at_the_model_bound_creates_a_post(
        self,
        org,
        author_user,
        blog_org_scope,
    ) -> None:
        alt_max_length = Post._meta.get_field("featured_image_alt").max_length
        alt = "a" * alt_max_length

        with blog_org_scope(org):
            asset = BlogMediaAsset.objects.create(
                file="blog/uploads/featured.png",
                alt="Cover",
                original_filename="featured.png",
                uploaded_by=author_user,
                organization=org,
            )
            post = services.create_published_post_from_payload(
                {
                    "title": "Bounded Alt",
                    "content": "Body text",
                    "featured_image_id": asset.pk,
                    "featured_image_alt": alt,
                },
                author=author_user,
                organization=org,
            )

        assert post.featured_image_alt == alt

    def test_featured_image_alt_over_the_model_bound_raises_the_module_validation_error(
        self,
        org,
        author_user,
        blog_org_scope,
    ) -> None:
        alt_max_length = Post._meta.get_field("featured_image_alt").max_length
        alt = "a" * (alt_max_length + 1)

        with blog_org_scope(org):
            asset = BlogMediaAsset.objects.create(
                file="blog/uploads/featured.png",
                alt="Cover",
                original_filename="featured.png",
                uploaded_by=author_user,
                organization=org,
            )

            with pytest.raises(BlogPublishValidationError) as error:
                services.create_published_post_from_payload(
                    {
                        "title": "Bounded Alt",
                        "content": "Body text",
                        "featured_image_id": asset.pk,
                        "featured_image_alt": alt,
                    },
                    author=author_user,
                    organization=org,
                )

        assert error.value.errors == {
            "featured_image_alt": (f"Must be {alt_max_length} characters or fewer")
        }

    def test_generated_slug_over_the_model_bound_raises_the_module_validation_error(
        self,
        org,
        author_user,
    ) -> None:
        slug_max_length = Post._meta.get_field("slug").max_length
        generated_slug = "x" * (slug_max_length + 1)

        with patch.object(
            services,
            "slugify",
            side_effect=["valid-title", generated_slug],
        ):
            with pytest.raises(BlogPublishValidationError) as error:
                services.create_published_post_from_payload(
                    {"title": "Valid Title", "content": "Body text"},
                    author=author_user,
                    organization=org,
                )

        assert error.value.errors == {
            "title": (f"Must generate a slug of {slug_max_length} characters or fewer")
        }

    def test_duplicate_slug_raises_the_module_conflict_error(
        self,
        org,
        author_user,
        blog_org_scope,
    ) -> None:
        with blog_org_scope(org):
            services.create_published_post_from_payload(
                {"title": "Same Title", "content": "Body text"},
                author=author_user,
                organization=org,
            )

            with pytest.raises(BlogPublishConflictError):
                services.create_published_post_from_payload(
                    {"title": "Same Title", "content": "Body text"},
                    author=author_user,
                    organization=org,
                )

    def test_unexpected_integrity_error_raises_the_module_error(
        self,
        org,
        author_user,
        blog_org_scope,
    ) -> None:
        from django.db import IntegrityError as DjangoIntegrityError

        from quickscale_modules_blog.models import Post

        with blog_org_scope(org):
            with patch.object(
                Post.objects,
                "create",
                side_effect=DjangoIntegrityError("unexpected"),
            ):
                with pytest.raises(BlogPublishError):
                    services.create_published_post_from_payload(
                        {"title": "Broken Write", "content": "Body text"},
                        author=author_user,
                        organization=org,
                    )

    def test_conflict_race_inside_a_transaction_raises_the_module_conflict_error(
        self,
        org,
        author_user,
        blog_org_scope,
    ) -> None:
        """A real unique violation inside org_scope stays a BlogError."""
        from quickscale_modules_blog.models import Post

        with blog_org_scope(org):
            Post.objects.create(
                title="Race Winner",
                slug="race-title",
                content="Body text",
                author=author_user,
                organization=org,
            )
            missed = Post.all_objects.none()
            conflict = Post.all_objects.filter(slug="race-title", organization=org)

            with patch.object(
                Post.all_objects,
                "filter",
                side_effect=[missed, conflict],
            ):
                with pytest.raises(BlogPublishConflictError):
                    services.create_published_post_from_payload(
                        {"title": "Race Title", "content": "Body text"},
                        author=author_user,
                        organization=org,
                    )

            # The savepoint rollback left the surrounding transaction usable.
            assert Post.all_objects.filter(organization=org).exists()

    def test_tag_write_failure_rolls_back_the_post_and_raises_the_module_error(
        self,
        org,
        author_user,
        blog_org_scope,
    ) -> None:
        """A failed tag write leaves no partial post and answers with BlogError."""
        from quickscale_modules_blog.models import Post, Tag

        with blog_org_scope(org):
            Tag.objects.create(
                name="Django",
                slug="custom-django",
                organization=org,
            )

            with pytest.raises(BlogPublishError):
                services.create_published_post_from_payload(
                    {
                        "title": "Tagged Post",
                        "content": "Body text",
                        "tags": ["Django"],
                    },
                    author=author_user,
                    organization=org,
                )

            assert not Post.all_objects.filter(organization=org).exists()


@pytest.mark.django_db
class TestCreateBlogMediaAssetFromRequest:
    """The upload entry point validates before it writes."""

    def test_missing_file_raises_the_module_validation_error(
        self,
        org,
        author_user,
    ) -> None:
        request = SimpleNamespace(FILES={}, POST={})

        with pytest.raises(BlogMediaUploadValidationError) as error:
            services.create_blog_media_asset_from_request(
                request,
                author=author_user,
                organization=org,
            )

        assert error.value.errors == {"file": "This field is required"}

    def test_unsupported_kind_raises_the_module_validation_error(
        self,
        org,
        author_user,
    ) -> None:
        request: Any = SimpleNamespace(
            FILES={},
            POST={"kind": "banner"},
        )

        with pytest.raises(BlogMediaUploadValidationError) as error:
            services.create_blog_media_asset_from_request(
                request,
                author=author_user,
                organization=org,
            )

        assert "kind" in error.value.errors

    def test_media_write_failure_raises_the_module_media_error(
        self,
        org,
        author_user,
    ) -> None:
        """A storage/DB write failure reaches callers as a BlogError."""
        from django.core.files.uploadedfile import SimpleUploadedFile

        from quickscale_modules_blog.models import BlogMediaAsset

        request = SimpleNamespace(
            FILES={
                "file": SimpleUploadedFile(
                    "hero.png",
                    b"fake-bytes",
                    content_type="image/png",
                )
            },
            POST={},
        )

        with (
            patch.object(
                services,
                "_validate_blog_image_upload",
                return_value=(10, 10),
            ),
            patch.object(
                BlogMediaAsset.objects,
                "create",
                side_effect=OSError("disk full"),
            ),
        ):
            with pytest.raises(BlogMediaUploadError):
                services.create_blog_media_asset_from_request(
                    request,
                    author=author_user,
                    organization=org,
                )


def test_is_enabled_reads_the_module_enabled_setting() -> None:
    """Rule 1: ``is_enabled()`` reports ``QUICKSCALE_BLOG_ENABLED`` both ways."""
    with override_settings(QUICKSCALE_BLOG_ENABLED=True):
        assert services.is_enabled() is True
    with override_settings(QUICKSCALE_BLOG_ENABLED=False):
        assert services.is_enabled() is False


class TestBlogUploadValidationOrder:
    """The storage-off fallback applies every cap before it decodes pixels."""

    @staticmethod
    def _uploaded_file():
        from django.core.files.uploadedfile import SimpleUploadedFile

        return SimpleUploadedFile(
            "hero.png",
            b"header-only",
            content_type="image/png",
        )

    def test_rejects_oversized_dimensions_before_decoding(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A too-wide image is refused from the header without load()."""
        load_called = False

        class HeaderOnlyImage:
            format = "PNG"
            width = 4097
            height = 10
            size = (4097, 10)

            def load(self) -> None:
                nonlocal load_called
                load_called = True

        monkeypatch.setattr(services._storage, "storage_services", lambda: None)
        monkeypatch.setattr(
            "quickscale_modules_blog.services.Image.open",
            lambda *args, **kwargs: HeaderOnlyImage(),
        )

        with pytest.raises(BlogMediaUploadValidationError) as error:
            services._validate_blog_image_upload(self._uploaded_file())

        assert "width" in error.value.errors["file"]
        assert load_called is False, "a rejected dimension cap must not decode pixels"

    def test_rejects_oversized_pixel_budget_before_decoding(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The pixel budget is refused from the header without load()."""
        load_called = False

        class HeaderOnlyImage:
            format = "PNG"
            width = 10
            height = 10
            size = (10, 10)

            def load(self) -> None:
                nonlocal load_called
                load_called = True

        monkeypatch.setattr(services._storage, "storage_services", lambda: None)
        monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 50)
        monkeypatch.setattr(
            "quickscale_modules_blog.services.Image.open",
            lambda *args, **kwargs: HeaderOnlyImage(),
        )

        with pytest.raises(BlogMediaUploadValidationError) as error:
            services._validate_blog_image_upload(self._uploaded_file())

        assert "pixel limit" in error.value.errors["file"]
        assert load_called is False, "a rejected pixel budget must not decode pixels"
