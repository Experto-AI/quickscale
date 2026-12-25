"""Tests for blog's public service surface (Module Conventions rules 4, 23)."""

from __future__ import annotations

import inspect
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from django.test import override_settings
from PIL import Image

from quickscale_modules_blog import _publishing, services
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
            _publishing,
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
            _publishing,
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

        write_calls: list[str] = []
        original_write = services._write_filesystem_exact

        def counting_write(storage_self: Any, *, final_name: str, content: Any) -> Any:
            write_calls.append(final_name)
            return original_write(
                storage_self,
                final_name=final_name,
                content=content,
            )

        monkeypatch.setattr(services, "_write_filesystem_exact", counting_write)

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
            assert write_calls == [shared_name]
            write_calls.clear()

            with pytest.raises(BlogMediaUploadError):
                services.create_blog_media_asset_from_request(
                    self._media_request(b"second-bytes", filename="beta.png"),
                    author=author_user,
                    organization=org,
                )
            assert write_calls == []
            assert _read(shared_name, first.file.storage) == b"first-bytes"
            assert BlogMediaAsset.all_objects.filter(organization=org).count() == 1

            BlogMediaAsset.all_objects.filter(pk=first.pk).delete()
            with pytest.raises(BlogMediaUploadError):
                services.create_blog_media_asset_from_request(
                    self._media_request(b"third-bytes", filename="gamma.png"),
                    author=author_user,
                    organization=org,
                )
            assert write_calls == []
            assert _read(shared_name, first.file.storage) == b"first-bytes"
            assert BlogMediaAsset.all_objects.filter(organization=org).count() == 0

    def test_non_guaranteeing_backend_retains_object_on_failed_insert(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A backend without an explicit no-overwrite guarantee retains.

        With the filesystem backend in overwrite mode it does not claim the
        exclusive-create guarantee: the upload takes the ordinary field-save
        path, and a definitely failed insert leaves this attempt's stored
        object in place with no row instead of deleting it.
        """
        settings.MEDIA_ROOT = str(tmp_path)
        field_storage = BlogMediaAsset._meta.get_field("file").storage
        monkeypatch.setattr(field_storage, "_allow_overwrite", True)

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
                    self._media_request(b"retained-bytes"),
                    author=author_user,
                    organization=org,
                )

            assert not BlogMediaAsset.all_objects.filter(organization=org).exists()
            stored_files = [path for path in tmp_path.rglob("*") if path.is_file()]
            assert len(stored_files) == 1
            assert stored_files[0].read_bytes() == b"retained-bytes"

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

    def test_unprovable_compensation_check_retains_the_stored_object(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
    ) -> None:
        """A compensation whose reference check cannot complete retains the object."""
        from django.db import DatabaseError

        settings.MEDIA_ROOT = str(tmp_path)

        with (
            blog_org_scope(org),
            patch.object(
                services,
                "_validate_blog_image_upload",
                return_value=(10, 10),
            ),
            patch.object(
                services,
                "_media_name_is_referenced",
                side_effect=DatabaseError("reference check unavailable"),
            ),
        ):
            with self._insert_failure(), pytest.raises(BlogMediaUploadError):
                services.create_blog_media_asset_from_request(
                    self._media_request(b"unprovable-bytes"),
                    author=author_user,
                    organization=org,
                )

            assert not BlogMediaAsset.all_objects.filter(organization=org).exists()
            stored_files = [path for path in tmp_path.rglob("*") if path.is_file()]
            assert len(stored_files) == 1
            assert stored_files[0].read_bytes() == b"unprovable-bytes"

    def test_unmarked_storage_subclass_retains_object_on_failed_insert(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A filesystem subclass overriding ``_save`` is not a guarantee.

        It inherits ``_allow_overwrite = False`` but writes last-write-wins:
        the upload takes the ordinary field-save path and a definitely failed
        insert leaves this attempt's stored bytes in place with no row.
        """
        from pathlib import Path

        from django.core.files.storage import FileSystemStorage

        class OverwritingStorage(FileSystemStorage):
            def _save(self, name: str, content: Any) -> str:
                full_path = Path(self.path(name))
                full_path.parent.mkdir(parents=True, exist_ok=True)
                with full_path.open("wb") as target:
                    for chunk in content.chunks():
                        target.write(chunk)
                return name

        settings.MEDIA_ROOT = str(tmp_path)
        field = BlogMediaAsset._meta.get_field("file")
        monkeypatch.setattr(
            field, "storage", OverwritingStorage(location=str(tmp_path))
        )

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
                    self._media_request(b"subclass-bytes"),
                    author=author_user,
                    organization=org,
                )
            assert not BlogMediaAsset.all_objects.filter(organization=org).exists()
            stored_files = [path for path in tmp_path.rglob("*") if path.is_file()]
            assert len(stored_files) == 1
            assert stored_files[0].read_bytes() == b"subclass-bytes"

    def test_field_length_limit_collision_creates_no_alternate_object(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A stale freshness check at the field limit cannot create an alternate."""
        from pathlib import Path

        from django.core.files.storage import FileSystemStorage

        settings.MEDIA_ROOT = str(tmp_path)
        field_storage = BlogMediaAsset._meta.get_field("file").storage
        max_length = BlogMediaAsset._meta.get_field("file").max_length
        assert max_length is not None
        competitor = b"competitor-bytes"
        captured: list[str] = []
        retry_allocations: list[str] = []

        def allocate_or_alternate(
            storage_self: Any,
            name: str,
            max_length: int | None = None,
        ) -> str:
            if max_length is None:
                retry_allocations.append(name)
                return name + "-alternate"
            captured.append(name)
            path = Path(storage_self.path(name))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(competitor)
            return name

        monkeypatch.setattr(
            FileSystemStorage, "get_available_name", allocate_or_alternate
        )
        monkeypatch.setattr(field_storage, "exists", lambda name: False)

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
                    self._media_request(b"attempt-bytes", filename="a" * 400 + ".png"),
                    author=author_user,
                    organization=org,
                )

        assert len(captured) == 1
        final_name = captured[0]
        assert len(final_name) == max_length
        assert retry_allocations == []
        assert not BlogMediaAsset.all_objects.filter(organization=org).exists()
        stored_files = [path for path in tmp_path.rglob("*") if path.is_file()]
        assert stored_files == [tmp_path / final_name]
        assert stored_files[0].read_bytes() == competitor

    def test_unprovable_compensation_lock_retains_the_stored_object(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A compensation lock failure retains the stored object."""
        from django.db import DatabaseError

        settings.MEDIA_ROOT = str(tmp_path)
        original_write = services._write_filesystem_exact
        original_lock = services._acquire_storage_key_lock
        wrote = False

        def mark_written(storage_self: Any, *, final_name: str, content: Any) -> Any:
            nonlocal wrote
            result = original_write(
                storage_self,
                final_name=final_name,
                content=content,
            )
            wrote = True
            return result

        def failing_lock(name: str) -> None:
            if wrote:
                raise DatabaseError("lock unavailable")
            original_lock(name)

        monkeypatch.setattr(services, "_write_filesystem_exact", mark_written)
        monkeypatch.setattr(services, "_acquire_storage_key_lock", failing_lock)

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
                    self._media_request(b"lock-failed-bytes"),
                    author=author_user,
                    organization=org,
                )

            assert not BlogMediaAsset.all_objects.filter(organization=org).exists()
            stored_files = [path for path in tmp_path.rglob("*") if path.is_file()]
            assert len(stored_files) == 1
            assert stored_files[0].read_bytes() == b"lock-failed-bytes"

    def test_unreadable_incarnation_check_retains_the_stored_object(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An incarnation check that cannot stat the object retains it."""
        settings.MEDIA_ROOT = str(tmp_path)

        def unreadable(path: str) -> Any:
            raise PermissionError("cannot stat object")

        monkeypatch.setattr(services, "_current_file_incarnation", unreadable)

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
                    self._media_request(b"unreadable-incarnation-bytes"),
                    author=author_user,
                    organization=org,
                )

            assert not BlogMediaAsset.all_objects.filter(organization=org).exists()
            stored_files = [path for path in tmp_path.rglob("*") if path.is_file()]
            assert len(stored_files) == 1
            assert stored_files[0].read_bytes() == b"unreadable-incarnation-bytes"

    def test_compensation_delete_refuses_after_identical_content_replacement(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Identical replacement bytes do not let compensation delete a competitor."""
        import os

        settings.MEDIA_ROOT = str(tmp_path)
        original_reference = services._media_name_is_referenced
        inodes: dict[str, int] = {}

        def replace_before_delete(*, organization: Any, name: str) -> bool:
            referenced = original_reference(organization=organization, name=name)
            if not referenced and "original" not in inodes:
                stored_path = tmp_path / name
                inodes["original"] = stored_path.stat().st_ino
                replacement = stored_path.with_name(stored_path.name + ".replacement")
                replacement.write_bytes(stored_path.read_bytes())
                os.replace(replacement, stored_path)
                inodes["replacement"] = stored_path.stat().st_ino
            return referenced

        monkeypatch.setattr(
            services, "_media_name_is_referenced", replace_before_delete
        )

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
                    self._media_request(b"identical-replacement-bytes"),
                    author=author_user,
                    organization=org,
                )

            assert not BlogMediaAsset.all_objects.filter(organization=org).exists()
            stored_files = [path for path in tmp_path.rglob("*") if path.is_file()]
            assert len(stored_files) == 1
            assert stored_files[0].read_bytes() == b"identical-replacement-bytes"
        assert inodes["original"] != inodes["replacement"]

    def test_unversioned_guarded_backend_retains_without_delete(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A guarded backend with no provable incarnation retains its object."""
        from pathlib import Path

        from django.core.files.storage import FileSystemStorage

        settings.MEDIA_ROOT = str(tmp_path)

        class UnversionedGuardedStorage(FileSystemStorage):
            def __init__(self, **kwargs: Any) -> None:
                super().__init__(**kwargs)
                self.delete_requests: list[str] = []

            def _save(self, name: str, content: Any) -> str:
                raise AssertionError("guarded writes must not use the stock _save")

            def write_guarded_exact(
                self, name: str, content: Any
            ) -> tuple[str, str | None]:
                full_path = Path(self.path(name))
                full_path.parent.mkdir(parents=True, exist_ok=True)
                full_path.write_bytes(content.read())
                return name, None

            def delete_guarded_incarnation(
                self, name: str, *, version_id: str | None
            ) -> bool:
                self.delete_requests.append(name)
                return False

        storage = UnversionedGuardedStorage(location=str(tmp_path))
        field = BlogMediaAsset._meta.get_field("file")
        monkeypatch.setattr(field, "storage", storage)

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
                    self._media_request(b"unversioned-bytes"),
                    author=author_user,
                    organization=org,
                )

            assert not BlogMediaAsset.all_objects.filter(organization=org).exists()
            assert storage.delete_requests == []
            stored_files = [path for path in tmp_path.rglob("*") if path.is_file()]
            assert len(stored_files) == 1
            assert stored_files[0].read_bytes() == b"unversioned-bytes"

    def test_failed_guarded_delete_retains_the_stored_object(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A rejected guarded delete retains the object while the upload fails."""
        settings.MEDIA_ROOT = str(tmp_path)

        def failing_delete(
            storage_self: Any,
            *,
            stored_name: str,
            incarnation: Any,
        ) -> bool:
            raise OSError("delete failed")

        monkeypatch.setattr(services, "_delete_filesystem_incarnation", failing_delete)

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
                    self._media_request(b"failed-delete-bytes"),
                    author=author_user,
                    organization=org,
                )

            assert not BlogMediaAsset.all_objects.filter(organization=org).exists()
            stored_files = [path for path in tmp_path.rglob("*") if path.is_file()]
            assert len(stored_files) == 1
            assert stored_files[0].read_bytes() == b"failed-delete-bytes"

    @pytest.mark.parametrize(
        "responses",
        [
            [("ServiceUnavailable", 503)],
            [("404", 404), ("ServiceUnavailable", 503)],
        ],
        ids=["allocation", "freshness-check"],
    )
    def test_guarded_s3_check_failure_raises_blog_error_without_write_or_delete(
        self,
        org,
        author_user,
        blog_org_scope,
        monkeypatch: pytest.MonkeyPatch,
        responses: list[tuple[str, int]],
    ) -> None:
        """A provider failure in guarded allocation or freshness is a BlogError."""
        pytest.importorskip("storages.backends.s3")
        from botocore.stub import ANY, Stubber
        from quickscale_modules_storage._backends import UniqueKeyS3Storage

        storage = UniqueKeyS3Storage(
            bucket_name="bucket",
            access_key="access-key",
            secret_key="secret-key",
            endpoint_url="https://s3.amazonaws.com",
            region_name="us-east-1",
            file_overwrite=False,
        )
        client = storage.connection.meta.client
        stubber = Stubber(client)
        for code, status in responses:
            stubber.add_client_error(
                "head_object",
                service_error_code=code,
                service_message="provider unavailable",
                http_status_code=status,
                expected_params={"Bucket": "bucket", "Key": ANY},
            )
        write_calls: list[str] = []
        delete_calls: list[str] = []

        def forbidden_write(name: str, content: Any) -> tuple[str, str | None]:
            write_calls.append(name)
            raise AssertionError("guarded write must not run after a failed check")

        def forbidden_delete(name: str, *, version_id: str | None) -> bool:
            delete_calls.append(name)
            return False

        monkeypatch.setattr(storage, "write_guarded_exact", forbidden_write)
        monkeypatch.setattr(storage, "delete_guarded_incarnation", forbidden_delete)
        field = BlogMediaAsset._meta.get_field("file")
        monkeypatch.setattr(field, "storage", storage)
        stubber.activate()
        try:
            with (
                blog_org_scope(org),
                patch.object(
                    services,
                    "_validate_blog_image_upload",
                    return_value=(10, 10),
                ),
                pytest.raises(BlogMediaUploadError) as error,
            ):
                services.create_blog_media_asset_from_request(
                    self._media_request(b"payload"),
                    author=author_user,
                    organization=org,
                )
        finally:
            stubber.deactivate()

        assert isinstance(error.value, BlogError)
        assert write_calls == []
        assert delete_calls == []
        stubber.assert_no_pending_responses()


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
        original_delete = services._delete_filesystem_incarnation

        def pausing_delete(
            storage_self: Any,
            *,
            stored_name: str,
            incarnation: Any,
        ) -> bool:
            if threading.current_thread().name == "failed-media-upload":
                shared_name_holder.append(stored_name)
                a_compensating.set()
                release_a.wait(timeout=90)
            return original_delete(
                storage_self,
                stored_name=stored_name,
                incarnation=incarnation,
            )

        monkeypatch.setattr(services, "_delete_filesystem_incarnation", pausing_delete)

        original_execute = CursorWrapper.execute

        def failing_execute_a(wrapper: Any, sql: str, params: Any = None) -> Any:
            if threading.current_thread().name == "failed-media-upload" and (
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
            name="failed-media-upload",
            daemon=True,
        )
        thread_b = threading.Thread(
            target=upload_b, name="competing-media-upload", daemon=True
        )

        with (
            patch.object(
                services,
                "_validate_blog_image_upload",
                return_value=(10, 10),
            ),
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
        """Terminating the lock-holding session lets B win without overwrite."""
        import threading
        from uuid import UUID

        from django.core.files.uploadedfile import SimpleUploadedFile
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
        a_paused = threading.Event()
        release_a = threading.Event()
        captured: dict[str, Any] = {}
        original_write = services._write_filesystem_exact

        def pausing_write(storage_self: Any, *, final_name: str, content: Any) -> Any:
            if threading.current_thread().name == "lock-losing-upload":
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    (pid,) = cursor.fetchone()
                captured["pid"] = pid
                captured["final_name"] = final_name
                a_paused.set()
                release_a.wait(timeout=90)
            return original_write(
                storage_self,
                final_name=final_name,
                content=content,
            )

        monkeypatch.setattr(services, "_write_filesystem_exact", pausing_write)
        outcomes: dict[str, Any] = {}

        def upload(label: str, content: bytes) -> None:
            try:
                with blog_org_scope(org):
                    asset = services.create_blog_media_asset_from_request(
                        _request(content),
                        author=author_user,
                        organization=org,
                    )
                outcomes[label] = ("ok", asset)
            except Exception as exc:  # noqa: BLE001 - captured for assertions
                outcomes[label] = ("error", exc)
            finally:
                connections.close_all()

        thread_a = threading.Thread(
            target=upload,
            args=("a", b"a-bytes"),
            name="lock-losing-upload",
            daemon=True,
        )
        thread_b = threading.Thread(
            target=upload,
            args=("b", b"b-bytes"),
            name="winning-media-upload",
            daemon=True,
        )
        with patch.object(
            services,
            "_validate_blog_image_upload",
            return_value=(10, 10),
        ):
            thread_a.start()
            try:
                assert a_paused.wait(timeout=60), "A never reached its exact write"
                pid = captured["pid"]
                final_name = captured["final_name"]
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    (main_pid,) = cursor.fetchone()
                    assert pid != main_pid
                    cursor.execute("SELECT hashtextextended(%s, 0)", [final_name])
                    (key_hash,) = cursor.fetchone()
                    unsigned = key_hash & ((1 << 64) - 1)
                    classid = unsigned >> 32
                    objid = unsigned & 0xFFFF_FFFF
                    cursor.execute(
                        "SELECT count(*) FROM pg_locks "
                        "WHERE locktype = 'advisory' AND granted "
                        "AND pid = %s AND classid = %s AND objid = %s",
                        [pid, classid, objid],
                    )
                    (held,) = cursor.fetchone()
                assert held >= 1, "A does not hold the granted final-key lock"
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_terminate_backend(%s)", [pid])
                    (terminated,) = cursor.fetchone()
                assert terminated is True
                thread_b.start()
                thread_b.join(timeout=90)
                assert not thread_b.is_alive()
            finally:
                release_a.set()
                thread_a.join(timeout=90)
                if thread_b.is_alive():
                    thread_b.join(timeout=90)

        assert not thread_a.is_alive() and not thread_b.is_alive()
        a_status, a_value = outcomes["a"]
        b_status, b_asset = outcomes["b"]
        assert a_status == "error" and isinstance(a_value, BlogMediaUploadError)
        assert b_status == "ok"
        with blog_org_scope(org):
            assert BlogMediaAsset.all_objects.filter(organization=org).count() == 1
            winning_row = BlogMediaAsset.all_objects.get(organization=org)
        assert str(winning_row.file.name) == captured["final_name"]
        stored_files = [path for path in tmp_path.rglob("*") if path.is_file()]
        assert stored_files == [tmp_path / winning_row.file.name]
        assert (tmp_path / winning_row.file.name).read_bytes() == b"b-bytes"
        assert str(b_asset.file.name) == str(winning_row.file.name)

    def test_identical_content_lost_reply_lock_loss_does_not_delete_competitor(
        self,
        org,
        author_user,
        blog_org_scope,
        tmp_path,
        settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A stale guarded delete refuses another attempt's identical content.

        A's compensation deletes its object, then pauses holding the final-key
        lock with no reply. The test terminates only A's backend, proves its
        granted advisory lock is released while A is still paused, lets B
        write identical content at the same key and commit, then drives A's
        stale guarded delete with A's recorded incarnation directly at the
        storage boundary: a key-only delete would remove B's bytes, while the
        guard refuses and B's reloaded row still resolves to them.
        """
        import os
        import posixpath
        import threading
        import time
        from uuid import UUID

        from django.core.files.storage import FileSystemStorage
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.db import connection, connections
        from django.db.backends.utils import CursorWrapper
        from django.db.utils import IntegrityError

        settings.MEDIA_ROOT = str(tmp_path)
        monkeypatch.setattr(
            "quickscale_modules_storage._helpers.uuid4",
            lambda: UUID("12345678-1234-5678-1234-567812345678"),
        )
        shared_basename = "shared.bin"
        monkeypatch.setattr(
            FileSystemStorage,
            "get_available_name",
            lambda self, name, max_length=None: posixpath.join(
                posixpath.dirname(name), shared_basename
            ),
        )
        identical = b"identical-content-bytes"
        captured: dict[str, Any] = {}
        original_delete = services._delete_filesystem_incarnation
        a_deleted = threading.Event()
        release_a = threading.Event()

        def losing_delete(
            storage_self: Any,
            *,
            stored_name: str,
            incarnation: Any,
        ) -> bool:
            captured["stored_name"] = stored_name
            captured["incarnation"] = incarnation
            captured["held_descriptor"] = os.open(
                storage_self.path(stored_name), os.O_RDONLY
            )
            original_delete(
                storage_self,
                stored_name=stored_name,
                incarnation=incarnation,
            )
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                (pid,) = cursor.fetchone()
            captured["pid"] = pid
            a_deleted.set()
            release_a.wait(timeout=90)
            raise ConnectionResetError("delete reply lost")

        monkeypatch.setattr(services, "_delete_filesystem_incarnation", losing_delete)
        outcomes: dict[str, Any] = {}

        def upload_a() -> None:
            try:
                with blog_org_scope(org):
                    asset = services.create_blog_media_asset_from_request(
                        SimpleNamespace(
                            FILES={
                                "file": SimpleUploadedFile(
                                    "hero.png",
                                    identical,
                                    content_type="image/png",
                                )
                            },
                            POST={},
                        ),
                        author=author_user,
                        organization=org,
                    )
                outcomes["a"] = ("ok", asset)
            except Exception as exc:  # noqa: BLE001 - captured for assertions
                outcomes["a"] = ("error", exc)
            finally:
                connections.close_all()

        original_execute = CursorWrapper.execute

        def failing_execute_a(wrapper: Any, sql: str, params: Any = None) -> Any:
            if threading.current_thread().name == "lost-reply-upload" and (
                'INSERT INTO "quickscale_blog_blogmediaasset"' in sql
            ):
                raise IntegrityError("insert failed")
            return original_execute(wrapper, sql, params)

        thread_a = threading.Thread(
            target=upload_a,
            name="lost-reply-upload",
            daemon=True,
        )
        with (
            patch.object(
                services,
                "_validate_blog_image_upload",
                return_value=(10, 10),
            ),
            patch.object(CursorWrapper, "execute", failing_execute_a),
        ):
            thread_a.start()
            try:
                assert a_deleted.wait(timeout=60), "A never reached compensation delete"
                pid = captured["pid"]
                shared_name = captured["stored_name"]
                assert shared_name.endswith(shared_basename)
                assert not (tmp_path / shared_name).exists()
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    (main_pid,) = cursor.fetchone()
                    assert pid != main_pid
                    cursor.execute("SELECT hashtextextended(%s, 0)", [shared_name])
                    (key_hash,) = cursor.fetchone()
                    unsigned = key_hash & ((1 << 64) - 1)
                    classid = unsigned >> 32
                    objid = unsigned & 0xFFFF_FFFF
                    cursor.execute(
                        "SELECT count(*) FROM pg_locks "
                        "WHERE locktype = 'advisory' AND granted "
                        "AND pid = %s AND classid = %s AND objid = %s",
                        [pid, classid, objid],
                    )
                    (held,) = cursor.fetchone()
                assert held >= 1, "A does not hold the granted final-key lock"
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_terminate_backend(%s)", [pid])
                    (terminated,) = cursor.fetchone()
                assert terminated is True
                deadline = time.monotonic() + 30
                released = False
                while time.monotonic() < deadline and not released:
                    with connection.cursor() as cursor:
                        cursor.execute(
                            "SELECT count(*) FROM pg_locks "
                            "WHERE locktype = 'advisory' AND granted "
                            "AND pid = %s AND classid = %s AND objid = %s",
                            [pid, classid, objid],
                        )
                        (remaining,) = cursor.fetchone()
                    released = remaining == 0
                    if not released:
                        time.sleep(0.05)
                assert released, "A's backend lock was not released by termination"
                assert thread_a.is_alive(), "A unwound before B could commit"

                with blog_org_scope(org):
                    b_asset = services.create_blog_media_asset_from_request(
                        SimpleNamespace(
                            FILES={
                                "file": SimpleUploadedFile(
                                    "hero.png",
                                    identical,
                                    content_type="image/png",
                                )
                            },
                            POST={},
                        ),
                        author=author_user,
                        organization=org,
                    )
                    b_row = BlogMediaAsset.all_objects.get(pk=b_asset.pk)

                assert str(b_row.file.name) == shared_name
                assert (tmp_path / b_row.file.name).read_bytes() == identical
                assert (
                    captured["incarnation"].inode
                    != (tmp_path / shared_name).stat().st_ino
                )
                stale_deleted = original_delete(
                    BlogMediaAsset._meta.get_field("file").storage,
                    stored_name=shared_name,
                    incarnation=captured["incarnation"],
                )
                assert stale_deleted is False
                assert (tmp_path / shared_name).read_bytes() == identical
                with blog_org_scope(org):
                    reloaded = BlogMediaAsset.all_objects.get(pk=b_asset.pk)
                assert str(reloaded.file.name) == shared_name
                assert (tmp_path / reloaded.file.name).read_bytes() == identical
            finally:
                release_a.set()
                thread_a.join(timeout=90)
                held_descriptor = captured.get("held_descriptor")
                if held_descriptor is not None:
                    os.close(held_descriptor)

        assert not thread_a.is_alive()
        a_status, a_value = outcomes["a"]
        assert a_status == "error" and isinstance(a_value, BlogMediaUploadError)


def test_guarded_write_kind_classification(tmp_path) -> None:
    """Only the proven filesystem create or guarded capability qualifies."""
    from django.core.files.storage import FileSystemStorage

    assert (
        services._guarded_write_kind(FileSystemStorage(location=str(tmp_path)))
        == "filesystem"
    )
    assert (
        services._guarded_write_kind(
            FileSystemStorage(location=str(tmp_path), allow_overwrite=True)
        )
        is None
    )

    class OverwritingStorage(FileSystemStorage):
        def _save(self, name: str, content: Any) -> str:
            return name

    assert (
        services._guarded_write_kind(OverwritingStorage(location=str(tmp_path))) is None
    )
    # An unmarked backend merely carrying an allow_overwrite flag is not
    # proof of exclusive creation; a plain S3-style _save is an
    # unconditional put and file_overwrite=False there only steers
    # save()-time allocation, not the write itself.
    assert services._guarded_write_kind(SimpleNamespace(_allow_overwrite=False)) is None
    assert services._guarded_write_kind(SimpleNamespace(file_overwrite=False)) is None
    assert (
        services._guarded_write_kind(SimpleNamespace(guarantees_no_overwrite=True))
        is None
    )

    class GuardedStorage:
        def write_guarded_exact(self, name: str, content: Any) -> Any:
            return name, None

        def delete_guarded_incarnation(
            self,
            name: str,
            *,
            version_id: str | None,
        ) -> bool:
            return False

    assert services._guarded_write_kind(GuardedStorage()) == "guarded-exact"
    pytest.importorskip("storages.backends.s3")
    from quickscale_modules_storage._backends import UniqueKeyS3Storage

    unique_storage = UniqueKeyS3Storage(
        bucket_name="bucket",
        access_key="access-key",
        secret_key="secret-key",
    )
    assert services._guarded_write_kind(unique_storage) == "guarded-exact"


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
