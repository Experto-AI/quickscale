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
                BlogMediaAsset,
                "save",
                side_effect=OSError("disk full"),
            ),
        ):
            with pytest.raises(BlogMediaUploadError):
                services.create_blog_media_asset_from_request(
                    request,
                    author=author_user,
                    organization=org,
                )

    @staticmethod
    def _media_request(
        content: bytes = b"fake-bytes",
        filename: str = "hero.png",
    ) -> Any:
        from django.core.files.uploadedfile import SimpleUploadedFile

        return SimpleNamespace(
            FILES={
                "file": SimpleUploadedFile(
                    filename,
                    content,
                    content_type="image/png",
                )
            },
            POST={},
        )

    @staticmethod
    def _insert_failure() -> Any:
        """Fail only the media-asset INSERT, after the file field has written.

        The storage write runs in the field's pre-save, before the INSERT
        executes, so raising here reproduces the definite insert failure the
        compensation answers: the object already exists when the row refuses.
        """
        from contextlib import contextmanager

        from django.db.backends.utils import CursorWrapper
        from django.db.utils import IntegrityError

        original_execute = CursorWrapper.execute

        def failing_execute(
            cursor_wrapper: Any,
            sql: str,
            params: Any = None,
        ) -> Any:
            if 'INSERT INTO "quickscale_blog_blogmediaasset"' in sql:
                raise IntegrityError("insert failed")
            return original_execute(cursor_wrapper, sql, params)

        @contextmanager
        def _fail_insert() -> Any:
            with patch.object(CursorWrapper, "execute", failing_execute):
                yield

        return _fail_insert()

    def test_failed_insert_compensates_the_stored_object_and_retry_succeeds(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
    ) -> None:
        """A definite insert failure deletes this attempt's object only."""
        settings.MEDIA_ROOT = str(tmp_path)

        with (
            blog_org_scope(org),
            patch.object(
                services,
                "_validate_blog_image_upload",
                return_value=(10, 10),
            ),
        ):
            with self._insert_failure(), pytest.raises(BlogMediaUploadError):
                services.create_blog_media_asset_from_request(
                    self._media_request(),
                    author=author_user,
                    organization=org,
                )

            assert not BlogMediaAsset.all_objects.filter(organization=org).exists()
            assert [path for path in tmp_path.rglob("*") if path.is_file()] == []

            asset = services.create_blog_media_asset_from_request(
                self._media_request(),
                author=author_user,
                organization=org,
            )

        assert asset.pk is not None
        assert asset.file.storage.exists(asset.file.name)

    def test_second_upload_to_a_claimed_candidate_preserves_the_first_bytes(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A claimed candidate yields a fresh variant, never an overwrite.

        Both attempts generate the same candidate name (the uuid source is
        pinned). The filesystem allocator derives a fresh variant final key
        for the second upload, so the first object's bytes survive — with
        its row present, and again after the row is deleted (the orphaned
        pre-existing object case).
        """
        from uuid import UUID

        settings.MEDIA_ROOT = str(tmp_path)
        monkeypatch.setattr(
            "quickscale_modules_storage._helpers.uuid4",
            lambda: UUID("12345678-1234-5678-1234-567812345678"),
        )

        def _read(stored_name: str, storage: Any) -> bytes:
            with storage.open(stored_name, "rb") as stored:
                return stored.read()

        with (
            blog_org_scope(org),
            patch.object(
                services,
                "_validate_blog_image_upload",
                return_value=(10, 10),
            ),
        ):
            first = services.create_blog_media_asset_from_request(
                self._media_request(b"first-bytes"),
                author=author_user,
                organization=org,
            )
            first_name = str(first.file.name)
            assert first.file.storage.exists(first_name)

            second = services.create_blog_media_asset_from_request(
                self._media_request(b"second-bytes"),
                author=author_user,
                organization=org,
            )
            assert _read(first_name, first.file.storage) == b"first-bytes"
            assert _read(str(second.file.name), second.file.storage) == b"second-bytes"

            BlogMediaAsset.all_objects.filter(pk=first.pk).delete()
            assert not BlogMediaAsset.all_objects.filter(pk=first.pk).exists()

            third = services.create_blog_media_asset_from_request(
                self._media_request(b"third-bytes"),
                author=author_user,
                organization=org,
            )
            assert _read(first_name, first.file.storage) == b"first-bytes"
            assert _read(str(third.file.name), third.file.storage) == b"third-bytes"
            assert BlogMediaAsset.all_objects.filter(organization=org).count() == 2

    def test_overwrite_allocator_refuses_a_claimed_final_name(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An allocator returning the claimed key itself is refused pre-write.

        Simulates an overwrite-capable backend whose allocator returns the
        candidate unchanged even when it is occupied: the final-key exists
        check must refuse the second upload before writing, leaving the
        first object's bytes and row count untouched.
        """
        from uuid import UUID

        from django.core.files.storage import FileSystemStorage

        settings.MEDIA_ROOT = str(tmp_path)
        monkeypatch.setattr(
            "quickscale_modules_storage._helpers.uuid4",
            lambda: UUID("12345678-1234-5678-1234-567812345678"),
        )
        monkeypatch.setattr(
            FileSystemStorage,
            "get_available_name",
            lambda self, name, max_length=None: name,
        )

        with (
            blog_org_scope(org),
            patch.object(
                services,
                "_validate_blog_image_upload",
                return_value=(10, 10),
            ),
        ):
            first = services.create_blog_media_asset_from_request(
                self._media_request(b"first-bytes"),
                author=author_user,
                organization=org,
            )

            with pytest.raises(BlogMediaUploadError):
                services.create_blog_media_asset_from_request(
                    self._media_request(b"second-bytes"),
                    author=author_user,
                    organization=org,
                )

            assert BlogMediaAsset.all_objects.filter(organization=org).count() == 1

        with first.file.storage.open(first.file.name, "rb") as stored:
            assert stored.read() == b"first-bytes"

    def test_remapped_occupied_final_key_is_refused_before_writing(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A vacant candidate remapped to an occupied final key is refused.

        The allocator maps every candidate to one shared final key (as a
        truncating/tokenising backend can land distinct candidates on one
        key), on an admitted exclusive backend: the first upload stores
        there; later uploads with different candidates must refuse at the
        final-key occupancy check without any write call (the _save spy
        proves it, independently of the overwrite-backend refusal) — with
        the referencing row present, and again after it is deleted —
        leaving the original bytes untouched.
        """
        import posixpath

        from django.core.files.storage import FileSystemStorage

        settings.MEDIA_ROOT = str(tmp_path)
        monkeypatch.setattr(
            FileSystemStorage,
            "get_available_name",
            lambda self, name, max_length=None: posixpath.join(
                posixpath.dirname(name), "shared.bin"
            ),
        )

        save_calls: list[str] = []
        original_save = FileSystemStorage._save

        def counting_save(storage_self: Any, name: str, content: Any) -> str:
            save_calls.append(name)
            return str(original_save(storage_self, name, content))

        monkeypatch.setattr(FileSystemStorage, "_save", counting_save)

        def _read(stored_name: str, storage: Any) -> bytes:
            with storage.open(stored_name, "rb") as stored:
                return stored.read()

        with (
            blog_org_scope(org),
            patch.object(
                services,
                "_validate_blog_image_upload",
                return_value=(10, 10),
            ),
        ):
            first = services.create_blog_media_asset_from_request(
                self._media_request(b"first-bytes", filename="alpha.png"),
                author=author_user,
                organization=org,
            )
            shared_name = str(first.file.name)
            assert shared_name.endswith("shared.bin")
            assert save_calls == [shared_name]
            save_calls.clear()

            with pytest.raises(BlogMediaUploadError):
                services.create_blog_media_asset_from_request(
                    self._media_request(b"second-bytes", filename="beta.png"),
                    author=author_user,
                    organization=org,
                )
            assert save_calls == []
            assert _read(shared_name, first.file.storage) == b"first-bytes"
            assert BlogMediaAsset.all_objects.filter(organization=org).count() == 1

            BlogMediaAsset.all_objects.filter(pk=first.pk).delete()
            with pytest.raises(BlogMediaUploadError):
                services.create_blog_media_asset_from_request(
                    self._media_request(b"third-bytes", filename="gamma.png"),
                    author=author_user,
                    organization=org,
                )
            assert save_calls == []
            assert _read(shared_name, first.file.storage) == b"first-bytes"
            assert BlogMediaAsset.all_objects.filter(organization=org).count() == 0

    def test_overwrite_backend_is_refused_before_any_write(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A backend whose write could replace an occupied key is refused.

        With the filesystem backend in overwrite mode, the upload must fail
        before any write call: no object, no row. Together with the
        conditional-put S3 backend and the exclusive filesystem create,
        only backends whose write cannot replace an occupied key — even if
        the allocation lock is lost mid-write — may store blog media.
        """
        from django.core.files.storage import FileSystemStorage

        settings.MEDIA_ROOT = str(tmp_path)
        field_storage = BlogMediaAsset._meta.get_field("file").storage
        monkeypatch.setattr(field_storage, "_allow_overwrite", True)

        save_calls: list[str] = []
        original_save = FileSystemStorage._save

        def counting_save(storage_self: Any, name: str, content: Any) -> str:
            save_calls.append(name)
            return str(original_save(storage_self, name, content))

        monkeypatch.setattr(FileSystemStorage, "_save", counting_save)

        with (
            blog_org_scope(org),
            patch.object(
                services,
                "_validate_blog_image_upload",
                return_value=(10, 10),
            ),
        ):
            with pytest.raises(BlogMediaUploadError):
                services.create_blog_media_asset_from_request(
                    self._media_request(b"refused-bytes"),
                    author=author_user,
                    organization=org,
                )

            assert save_calls == []
            assert [path for path in tmp_path.rglob("*") if path.is_file()] == []
            assert not BlogMediaAsset.all_objects.filter(organization=org).exists()

    def test_long_filename_upload_fits_the_field_length_without_truncation(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
    ) -> None:
        """A long client stem is shortened before generation, not truncated.

        The candidate must fit the file field's max_length so no backend
        truncation can remap it onto another upload's key: the stored name
        fits the limit with the generated digest intact, and a second upload
        of the same long name stores under a different key.
        """
        from django.core.files.uploadedfile import SimpleUploadedFile

        settings.MEDIA_ROOT = str(tmp_path)
        long_name = "a" * 120 + ".png"

        def _long_request(content: bytes) -> Any:
            return SimpleNamespace(
                FILES={
                    "file": SimpleUploadedFile(
                        long_name,
                        content,
                        content_type="image/png",
                    )
                },
                POST={},
            )

        with (
            blog_org_scope(org),
            patch.object(
                services,
                "_validate_blog_image_upload",
                return_value=(10, 10),
            ),
        ):
            first = services.create_blog_media_asset_from_request(
                _long_request(b"long-first"),
                author=author_user,
                organization=org,
            )
            second = services.create_blog_media_asset_from_request(
                _long_request(b"long-second"),
                author=author_user,
                organization=org,
            )

        max_length = BlogMediaAsset._meta.get_field("file").max_length
        assert max_length is not None
        assert len(str(first.file.name)) <= max_length
        assert len(str(second.file.name)) <= max_length
        assert first.file.name != second.file.name
        with first.file.storage.open(first.file.name, "rb") as stored:
            assert stored.read() == b"long-first"
        with second.file.storage.open(second.file.name, "rb") as stored:
            assert stored.read() == b"long-second"

    def test_commit_failure_retains_the_stored_object(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
    ) -> None:
        """An ambiguous commit outcome after save() retains the object."""
        from django.db import OperationalError, transaction

        settings.MEDIA_ROOT = str(tmp_path)
        real_atomic = transaction.atomic

        class _AmbiguousCommit:
            """Real atomic block whose exit then reports an unknown commit."""

            def __init__(self) -> None:
                self._atomic = real_atomic()

            def __enter__(self) -> Any:
                return self._atomic.__enter__()

            def __exit__(self, exc_type: Any, exc_value: Any, tb: Any) -> bool:
                if exc_type is None:
                    # Roll the savepoint back so no row is visible, then
                    # report the commit outcome as unknown: only the
                    # row-saved flag — not a reference check — can retain
                    # the stored object here.
                    rollback = OperationalError("rolled back")
                    self._atomic.__exit__(
                        OperationalError, rollback, rollback.__traceback__
                    )
                    raise OperationalError("commit outcome unknown")
                return bool(self._atomic.__exit__(exc_type, exc_value, tb))

        with (
            blog_org_scope(org),
            patch.object(
                services,
                "_validate_blog_image_upload",
                return_value=(10, 10),
            ),
            patch.object(
                services,
                "transaction",
                SimpleNamespace(atomic=lambda *args, **kwargs: _AmbiguousCommit()),
            ),
        ):
            with pytest.raises(BlogMediaUploadError):
                services.create_blog_media_asset_from_request(
                    self._media_request(),
                    author=author_user,
                    organization=org,
                )

            assert not BlogMediaAsset.all_objects.filter(organization=org).exists()
            assert len([path for path in tmp_path.rglob("*") if path.is_file()]) == 1


@pytest.mark.django_db(transaction=True)
class TestBlogMediaUploadConcurrency:
    """Two uploads claiming one generated name cannot destroy each other."""

    def test_competing_upload_claiming_the_same_name_waits_for_compensation(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A claim arriving during another attempt's compensation waits.

        The attempts generate distinct candidates (alpha.png vs beta.png),
        and the allocator maps both onto one shared final key, as a
        truncating/tokenising backend can. Attempt A stores its object at
        the shared key, its insert fails, and compensation pauses inside the
        storage delete (key locks held). Attempt B then claims that final
        key; the main thread polls ``pg_locks`` and asserts B is blocked,
        ungranted, on the shared key's advisory lock before releasing A.
        B then waits for A's compensation to finish, stores and inserts its
        own bytes — never deleting B's object, never pointing its row at a
        deleted key. Locking only its own candidate would never block on the
        shared key, so the observation times out and the test fails.
        """
        import threading
        import time
        from uuid import UUID

        from django.core.files.storage import FileSystemStorage
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.db import connection, connections
        from django.db.backends.utils import CursorWrapper
        from django.db.utils import IntegrityError

        def _request(content: bytes, filename: str) -> Any:
            return SimpleNamespace(
                FILES={
                    "file": SimpleUploadedFile(
                        filename,
                        content,
                        content_type="image/png",
                    )
                },
                POST={},
            )

        settings.MEDIA_ROOT = str(tmp_path)
        monkeypatch.setattr(
            "quickscale_modules_storage._helpers.uuid4",
            lambda: UUID("12345678-1234-5678-1234-567812345678"),
        )

        import posixpath

        monkeypatch.setattr(
            FileSystemStorage,
            "get_available_name",
            lambda self, name, max_length=None: posixpath.join(
                posixpath.dirname(name), "shared.bin"
            ),
        )

        a_compensating = threading.Event()
        release_a = threading.Event()
        shared_name_holder: list[str] = []
        original_delete = FileSystemStorage.delete

        def pausing_delete(storage_self: Any, name: str) -> Any:
            if threading.current_thread().name == "sa539-a":
                shared_name_holder.append(name)
                a_compensating.set()
                release_a.wait(timeout=90)
            return original_delete(storage_self, name)

        original_execute = CursorWrapper.execute

        def failing_execute_a(wrapper: Any, sql: str, params: Any = None) -> Any:
            if threading.current_thread().name == "sa539-a" and (
                'INSERT INTO "quickscale_blog_blogmediaasset"' in sql
            ):
                raise IntegrityError("insert failed")
            return original_execute(wrapper, sql, params)

        outcomes: dict[str, Any] = {}

        def upload(label: str, content: bytes, filename: str) -> None:
            try:
                with blog_org_scope(org):
                    asset = services.create_blog_media_asset_from_request(
                        _request(content, filename),
                        author=author_user,
                        organization=org,
                    )
                outcomes[label] = ("ok", asset)
            except Exception as exc:  # noqa: BLE001 - captured for assertions
                outcomes[label] = ("error", exc)
            finally:
                connections.close_all()

        def upload_b() -> None:
            upload("b", b"b-bytes", "beta.png")

        thread_a = threading.Thread(
            target=upload,
            args=("a", b"a-bytes", "alpha.png"),
            name="sa539-a",
            daemon=True,
        )
        thread_b = threading.Thread(target=upload_b, name="sa539-b", daemon=True)

        with (
            patch.object(
                services,
                "_validate_blog_image_upload",
                return_value=(10, 10),
            ),
            patch.object(FileSystemStorage, "delete", pausing_delete),
            patch.object(CursorWrapper, "execute", failing_execute_a),
        ):
            thread_a.start()
            assert a_compensating.wait(timeout=60), "A never reached compensation"
            thread_b.start()
            try:
                shared_name = shared_name_holder[0]
                deadline = time.monotonic() + 30
                observed_blocked = False
                while time.monotonic() < deadline and not observed_blocked:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT hashtextextended(%s, 0)", [shared_name])
                        (key_hash,) = cursor.fetchone()
                        unsigned = key_hash & ((1 << 64) - 1)
                        classid = unsigned >> 32
                        objid = unsigned & 0xFFFF_FFFF
                        cursor.execute(
                            "SELECT count(*) FROM pg_locks "
                            "WHERE locktype = 'advisory' AND NOT granted "
                            "AND classid = %s AND objid = %s",
                            [classid, objid],
                        )
                        (waiting,) = cursor.fetchone()
                        observed_blocked = waiting >= 1
                    if not observed_blocked:
                        time.sleep(0.05)
                assert observed_blocked, (
                    "B was never observed blocked on the shared final key lock"
                )
            finally:
                release_a.set()
                thread_a.join(timeout=90)
                thread_b.join(timeout=90)

        assert not thread_a.is_alive() and not thread_b.is_alive()
        a_status, a_value = outcomes["a"]
        b_status, b_asset = outcomes["b"]
        assert a_status == "error" and isinstance(a_value, BlogMediaUploadError)
        assert b_status == "ok"
        with blog_org_scope(org):
            assert BlogMediaAsset.all_objects.filter(organization=org).count() == 1
            winning_row = BlogMediaAsset.all_objects.get(organization=org)
        assert str(winning_row.file.name).endswith("shared.bin")
        stored_files = [path for path in tmp_path.rglob("*") if path.is_file()]
        assert stored_files == [tmp_path / winning_row.file.name]
        assert (tmp_path / winning_row.file.name).read_bytes() == b"b-bytes"
        assert str(b_asset.file.name) == str(winning_row.file.name)

    def test_deferred_constraint_rejection_at_commit_compensates(
        self,
        org,
        author_user,
        tmp_path,
        settings,
    ) -> None:
        """A definite commit-time FK rejection removes only this attempt's object.

        The author row does not exist, so PostgreSQL accepts the insert
        statement and rejects the transaction at commit on the deferred
        ``uploaded_by`` foreign key. The org context is primed from the
        ContextVar only (no org_scope transaction), so the service-owned
        atomic block is the outermost transaction and the rejection lands
        at its commit: no row survives and the stored object must be
        compensated. A retry with a real author then succeeds.
        """
        from django.core.files.uploadedfile import SimpleUploadedFile

        from quickscale_modules_orgs.current_org import (
            reset_current_org_id,
            set_current_org_id,
        )

        settings.MEDIA_ROOT = str(tmp_path)
        unknown_author = author_user.__class__(pk=999_999_999)

        def _request(content: bytes) -> Any:
            return SimpleNamespace(
                FILES={
                    "file": SimpleUploadedFile(
                        "hero.png",
                        content,
                        content_type="image/png",
                    )
                },
                POST={},
            )

        set_current_org_id(org.pk)
        try:
            with patch.object(
                services,
                "_validate_blog_image_upload",
                return_value=(10, 10),
            ):
                with pytest.raises(BlogMediaUploadError):
                    services.create_blog_media_asset_from_request(
                        _request(b"rejected-bytes"),
                        author=unknown_author,
                        organization=org,
                    )

                assert not BlogMediaAsset.all_objects.filter(organization=org).exists()
                assert [path for path in tmp_path.rglob("*") if path.is_file()] == []

                asset = services.create_blog_media_asset_from_request(
                    _request(b"retry-bytes"),
                    author=author_user,
                    organization=org,
                )
        finally:
            reset_current_org_id()

        assert asset.file.storage.exists(asset.file.name)
        with asset.file.storage.open(asset.file.name, "rb") as stored:
            assert stored.read() == b"retry-bytes"

    def test_lock_loss_before_write_cannot_overwrite_the_competitor(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Losing the advisory lock mid-write cannot replace B's committed bytes.

        Attempt A pauses inside its storage write (freshness check passed,
        key lock held). Its PostgreSQL backend is terminated — the lock is
        released with the session — then attempt B (same generated
        candidate) writes and commits. When A resumes, its exclusive
        filesystem write must not replace B's object: B's reloaded row still
        reads B's bytes, whatever A's own outcome is.
        """
        import threading
        from uuid import UUID

        from django.core.files.storage import FileSystemStorage
        from django.core.files.uploadedfile import (
            SimpleUploadedFile,
            TemporaryUploadedFile,
        )
        from django.db import connection, connections

        def _request(content: bytes) -> Any:
            return SimpleNamespace(
                FILES={
                    "file": SimpleUploadedFile(
                        "hero.png",
                        content,
                        content_type="image/png",
                    )
                },
                POST={},
            )

        settings.MEDIA_ROOT = str(tmp_path)
        monkeypatch.setattr(
            "quickscale_modules_storage._helpers.uuid4",
            lambda: UUID("12345678-1234-5678-1234-567812345678"),
        )

        # A arrives disk-spooled, as Django forms/parsers deliver larger
        # uploads: the service must still take the exclusive-create branch.
        temp_upload = TemporaryUploadedFile(
            "hero.png",
            "image/png",
            len(b"a-bytes"),
            "utf-8",
        )
        temp_upload.file.write(b"a-bytes")
        temp_upload.file.seek(0)
        a_request = SimpleNamespace(FILES={"file": temp_upload}, POST={})

        a_paused = threading.Event()
        release_a = threading.Event()
        pause_armed = threading.Event()
        pause_armed.set()
        original_save = FileSystemStorage._save

        captured_contents: list[Any] = []
        captured_names: list[str] = []

        def pausing_save(storage_self: Any, name: str, content: Any) -> str:
            if threading.current_thread().name == "sa539-lockloss-a" and (
                pause_armed.is_set()
            ):
                pause_armed.clear()
                captured_contents.append(content)
                captured_names.append(name)
                a_paused.set()
                release_a.wait(timeout=90)
            return str(original_save(storage_self, name, content))

        outcomes: dict[str, Any] = {}
        a_backend_pid: list[int | None] = []

        def upload(label: str, request: Any) -> None:
            try:
                with blog_org_scope(org):
                    asset = services.create_blog_media_asset_from_request(
                        request,
                        author=author_user,
                        organization=org,
                    )
                outcomes[label] = ("ok", asset)
            except Exception as exc:  # noqa: BLE001 - captured for assertions
                outcomes[label] = ("error", exc)
            finally:
                connections.close_all()

        def upload_a() -> None:
            try:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    a_backend_pid.append(cursor.fetchone()[0])
            except Exception:  # noqa: BLE001 - asserted by the main thread
                a_backend_pid.append(None)
            upload("a", a_request)

        thread_a = threading.Thread(
            target=upload_a,
            name="sa539-lockloss-a",
            daemon=True,
        )
        thread_b = threading.Thread(
            target=upload,
            args=("b", _request(b"b-bytes")),
            name="sa539-lockloss-b",
            daemon=True,
        )

        with (
            patch.object(
                services,
                "_validate_blog_image_upload",
                return_value=(10, 10),
            ),
            patch.object(FileSystemStorage, "_save", pausing_save),
        ):
            thread_a.start()
            try:
                assert a_paused.wait(timeout=60), "A never paused at its write"
                a_pid = a_backend_pid[0]
                assert a_pid, "A's backend PID was not captured"
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT hashtextextended(%s, 0)", [captured_names[0]]
                    )
                    (key_hash,) = cursor.fetchone()
                    unsigned = key_hash & ((1 << 64) - 1)
                    cursor.execute(
                        "SELECT count(*) FROM pg_locks WHERE pid = %s "
                        "AND locktype = 'advisory' AND granted "
                        "AND classid = %s AND objid = %s",
                        [a_pid, unsigned >> 32, unsigned & 0xFFFF_FFFF],
                    )
                    (owned_locks,) = cursor.fetchone()
                    assert owned_locks >= 1, "A does not hold the expected lock"
                    cursor.execute("SELECT pg_terminate_backend(%s)", [a_pid])
                    (terminated,) = cursor.fetchone()
                assert terminated, "A's backend was not terminated"
                thread_b.start()
                thread_b.join(timeout=90)
                assert not thread_b.is_alive()
                b_status, b_asset = outcomes["b"]
                assert b_status == "ok"
            finally:
                release_a.set()
                thread_a.join(timeout=90)
                if thread_b.ident is not None:
                    thread_b.join(timeout=90)

        assert not thread_a.is_alive()
        a_status, a_value = outcomes["a"]
        with blog_org_scope(org):
            winning_row = BlogMediaAsset.all_objects.get(
                organization=org, file=str(b_asset.file.name)
            )
        assert (tmp_path / winning_row.file.name).read_bytes() == b"b-bytes"
        # A resumes on a dead session: the exclusive create collides with
        # B's committed key, the backend renames, and the service removes
        # that remapped variant and fails this attempt — no alternate
        # object remains and B's bytes are untouched.
        assert a_status == "error" and isinstance(a_value, BlogMediaUploadError)
        assert [path for path in tmp_path.rglob("*") if path.is_file()] == [
            tmp_path / winning_row.file.name
        ]
        # The write that paused held in-memory content, never the
        # disk-spooled upload itself (which would take file_move_safe).
        assert len(captured_contents) == 1
        assert not hasattr(captured_contents[0], "temporary_file_path")
        temp_upload.close()


def test_storage_write_cannot_overwrite_classification(tmp_path) -> None:
    """Only proven exclusive/conditional writes qualify, sized appropriately."""
    from django.core.files.storage import FileSystemStorage

    assert (
        services._storage_write_cannot_overwrite(
            FileSystemStorage(location=str(tmp_path)),
            content_size=1,
        )
        is True
    )
    assert (
        services._storage_write_cannot_overwrite(
            FileSystemStorage(location=str(tmp_path), allow_overwrite=True),
            content_size=1,
        )
        is False
    )
    # An unmarked backend merely carrying an allow_overwrite flag is not
    # proof of exclusive creation; a plain S3-style _save is an
    # unconditional put and file_overwrite=False there only steers
    # save()-time allocation, not the write itself.
    assert (
        services._storage_write_cannot_overwrite(
            SimpleNamespace(_allow_overwrite=False),
            content_size=1,
        )
        is False
    )
    assert (
        services._storage_write_cannot_overwrite(
            SimpleNamespace(file_overwrite=False),
            content_size=1,
        )
        is False
    )
    pytest.importorskip("storages.backends.s3")
    from quickscale_modules_storage._backends import UniqueKeyS3Storage

    unique_storage = UniqueKeyS3Storage(
        bucket_name="bucket",
        access_key="access-key",
        secret_key="secret-key",
    )
    assert (
        services._storage_write_cannot_overwrite(unique_storage, content_size=1) is True
    )
    assert (
        services._storage_write_cannot_overwrite(
            unique_storage,
            content_size=unique_storage.conditional_put_max_bytes + 1,
        )
        is False
    )


def test_is_enabled_reads_the_module_enabled_setting() -> None:
    """Rule 1: ``is_enabled()`` reports ``QS_BLOG_ENABLED`` both ways."""
    with override_settings(QS_BLOG_ENABLED=True):
        assert services.is_enabled() is True
    with override_settings(QS_BLOG_ENABLED=False):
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
