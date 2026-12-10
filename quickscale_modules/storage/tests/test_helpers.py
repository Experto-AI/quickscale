"""Tests for storage helper utilities."""

from __future__ import annotations

import os

from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

from quickscale_modules_storage._helpers import (
    build_public_media_url,
    build_upload_path,
    build_user_upload_path,
    delete_organization_media,
    list_s3_compatible_media_inventory,
    make_cache_friendly_name,
    sanitize_relative_media_path,
    select_storage_backend,
    validate_file_upload,
)
from quickscale_modules_storage.exceptions import StorageError


def _storage_settings(**overrides: object) -> dict[str, object]:
    """A complete declared storage settings mapping for helper tests.

    Rule 3 removed the helper's defaults, so callers hand over every setting
    ``select_storage_backend`` reads (the same set ``apply`` writes).
    """
    values: dict[str, object] = {
        "QS_STORAGE_BACKEND": "local",
        "AWS_STORAGE_BUCKET_NAME": "",
        "AWS_S3_ENDPOINT_URL": "",
        "AWS_S3_REGION_NAME": "",
        "AWS_ACCESS_KEY_ID": "",
        "AWS_SECRET_ACCESS_KEY": "",
        "AWS_DEFAULT_ACL": "",
        "AWS_QUERYSTRING_AUTH": False,
    }
    values.update(overrides)
    return values


def _uploaded_image(
    *,
    filename: str = "asset.png",
    image_format: str = "PNG",
    size: tuple[int, int] = (800, 600),
) -> SimpleUploadedFile:
    image_bytes = BytesIO()
    image = Image.new("RGB", size, color="navy")
    image.save(image_bytes, format=image_format)
    return SimpleUploadedFile(
        filename,
        image_bytes.getvalue(),
        content_type=f"image/{image_format.lower()}",
    )


class TestSelectStorageBackend:
    def test_missing_backend_raises_improperly_configured(self) -> None:
        """Missing QS_STORAGE_BACKEND raises ImproperlyConfigured."""
        with pytest.raises(
            ImproperlyConfigured,
            match="QS_STORAGE_BACKEND setting is required",
        ):
            select_storage_backend({})

    def test_missing_backend_on_settings_object_raises_improperly_configured(
        self,
    ) -> None:
        """Missing QS_STORAGE_BACKEND on settings object raises."""

        class Settings:
            pass

        with pytest.raises(
            ImproperlyConfigured,
            match="QS_STORAGE_BACKEND setting is required",
        ):
            select_storage_backend(Settings())

    def test_invalid_backend_on_settings_object_raises_improperly_configured(
        self,
    ) -> None:
        """Invalid backend raises ImproperlyConfigured instead of normalizing."""

        class Settings:
            QS_STORAGE_BACKEND = "invalid"

        with pytest.raises(
            ImproperlyConfigured,
            match="QS_STORAGE_BACKEND must be one of",
        ):
            select_storage_backend(Settings())

    def test_empty_backend_string_raises_improperly_configured(self) -> None:
        """Empty QS_STORAGE_BACKEND raises ImproperlyConfigured."""
        with pytest.raises(
            ImproperlyConfigured,
            match="QS_STORAGE_BACKEND setting is required",
        ):
            select_storage_backend({"QS_STORAGE_BACKEND": ""})

    def test_local_backend_explicit(self) -> None:
        """Explicit 'local' backend returns local selection."""
        resolved = select_storage_backend({"QS_STORAGE_BACKEND": "local"})
        assert resolved.backend == "local"
        assert resolved.use_s3_compatible is False
        assert resolved.django_backend == "django.core.files.storage.FileSystemStorage"

    def test_s3_backend_uses_s3_storage(self) -> None:
        resolved = select_storage_backend(
            _storage_settings(
                QS_STORAGE_BACKEND="s3",
                AWS_STORAGE_BUCKET_NAME="my-bucket",
            )
        )
        assert resolved.backend == "s3"
        assert resolved.use_s3_compatible is True
        assert resolved.django_backend == (
            "quickscale_modules_storage._backends.UniqueKeyS3Storage"
        )
        assert resolved.options["bucket_name"] == "my-bucket"
        assert "custom_domain" not in resolved.options

    def test_r2_backend_accepts_endpoint_mode(self) -> None:
        resolved = select_storage_backend(
            _storage_settings(
                QS_STORAGE_BACKEND="r2",
                AWS_S3_ENDPOINT_URL="https://example.r2.cloudflarestorage.com",
            )
        )
        assert resolved.backend == "r2"
        assert resolved.options["endpoint_url"].startswith("https://")

    def test_list_s3_compatible_media_inventory_returns_bucket_objects(self) -> None:
        class FakePaginator:
            def paginate(self, **kwargs):  # type: ignore[no-untyped-def]
                assert kwargs == {
                    "Bucket": "media-bucket",
                    "Prefix": "media/",
                }
                return [
                    {
                        "Contents": [
                            {
                                "Key": "media/blog/uploads/hero.png",
                                "Size": 128,
                                "ETag": '"etag-123"',
                                "LastModified": datetime(
                                    2026,
                                    4,
                                    6,
                                    12,
                                    30,
                                    tzinfo=timezone.utc,
                                ),
                            },
                            {
                                "Key": "media/blog/uploads/",
                                "Size": 0,
                            },
                        ]
                    }
                ]

        class FakeClient:
            def get_paginator(self, name: str) -> FakePaginator:
                assert name == "list_objects_v2"
                return FakePaginator()

        class FakeStorage:
            def __init__(self, **kwargs: object) -> None:
                assert kwargs == {
                    "bucket_name": "media-bucket",
                    "querystring_auth": False,
                    "default_acl": "",
                    "endpoint_url": "https://objects.example.invalid",
                    "region_name": "auto",
                    "access_key": "key-id",
                    "secret_key": "secret-key",
                }
                self.location = "media"
                self.connection = type(
                    "FakeConnection",
                    (),
                    {"meta": type("FakeMeta", (), {"client": FakeClient()})()},
                )()

        inventory = list_s3_compatible_media_inventory(
            {
                "QS_STORAGE_BACKEND": "s3",
                "AWS_STORAGE_BUCKET_NAME": "media-bucket",
                "AWS_S3_ENDPOINT_URL": "https://objects.example.invalid",
                "AWS_S3_REGION_NAME": "auto",
                "AWS_ACCESS_KEY_ID": "key-id",
                "AWS_SECRET_ACCESS_KEY": "secret-key",
                "AWS_DEFAULT_ACL": "",
                "AWS_QUERYSTRING_AUTH": False,
            },
            storage_factory=FakeStorage,
        )

        assert inventory == [
            {
                "relative_path": "blog/uploads/hero.png",
                "storage_key": "media/blog/uploads/hero.png",
                "size_bytes": 128,
                "provider_etag": "etag-123",
                "modified_at": "2026-04-06T12:30:00+00:00",
            }
        ]

    def test_list_s3_compatible_media_inventory_rejects_non_s3_backend(self) -> None:
        with pytest.raises(
            ValueError,
            match="requires an s3-compatible backend",
        ):
            list_s3_compatible_media_inventory({"QS_STORAGE_BACKEND": "local"})


class TestUploadPathAndNaming:
    def test_make_cache_friendly_name_uses_hash(self) -> None:
        name = make_cache_friendly_name("hero image.png", content=b"abc")
        assert name.startswith("hero-image-")
        assert len(name.split("-")) >= 3

    def test_make_cache_friendly_name_uses_version_when_provided(self) -> None:
        name = make_cache_friendly_name("hero image.png", version="Release 1")
        assert name.startswith("hero-image-release-1-")

    def test_build_upload_path_scopes_by_owner_module_kind_and_date(self) -> None:
        organization = uuid4()
        path = build_upload_path(
            "blog",
            asset_kind="uploads",
            filename="hero.png",
            organization=organization,
            image_format="PNG",
            now=datetime(2026, 3, 18, tzinfo=timezone.utc),
            content=b"abc",
        )
        assert path.startswith(f"org/{organization.hex}/blog/uploads/2026/03/")
        assert path.endswith(".png")

    def test_build_upload_path_scopes_a_user_owner(self) -> None:
        """A user-owned key carries the user's ``user/<id>`` segment."""
        path = build_user_upload_path(
            "markdownx",
            asset_kind="uploads",
            filename="editor.png",
            user=SimpleNamespace(pk=4242),
            image_format="PNG",
            now=datetime(2026, 3, 18, tzinfo=timezone.utc),
        )

        assert path.startswith("user/4242/markdownx/uploads/2026/03/")
        assert path.endswith(".png")

    def test_build_upload_path_accepts_a_primary_key_directly(self) -> None:
        """A caller may pass the owner's UUID or an owner instance."""
        organization_id = uuid4()

        path = build_upload_path(
            "blog",
            asset_kind="uploads",
            filename="hero.png",
            organization=organization_id,
            image_format="PNG",
        )

        assert path.startswith(f"org/{organization_id.hex}/")

    def test_build_upload_path_requires_an_organization(self) -> None:
        """Rule 23: the organization service never defaults its owner."""
        with pytest.raises(TypeError):
            build_upload_path(  # type: ignore[call-arg]
                "blog",
                asset_kind="uploads",
                filename="hero.png",
                image_format="PNG",
            )

    def test_build_user_upload_path_requires_a_user(self) -> None:
        """The user-owned service never defaults its owner."""
        with pytest.raises(TypeError):
            build_user_upload_path(  # type: ignore[call-arg]
                "markdownx",
                asset_kind="uploads",
                filename="editor.png",
                image_format="PNG",
            )

    def test_build_upload_path_refuses_an_unsaved_owner(self) -> None:
        """An unsaved owner has no key identity, so the path is refused."""
        with pytest.raises(StorageError, match="saved primary key"):
            build_upload_path(
                "blog",
                asset_kind="uploads",
                filename="hero.png",
                organization=SimpleNamespace(pk=None),
            )

    def test_build_upload_path_refuses_an_unsaved_owner_instance(self) -> None:
        """A preallocated UUID does not make an in-memory owner saved."""
        unsaved_owner = SimpleNamespace(
            pk=uuid4(),
            _state=SimpleNamespace(adding=True),
        )

        with pytest.raises(StorageError, match="must be saved"):
            build_upload_path(
                "blog",
                asset_kind="uploads",
                filename="hero.png",
                organization=unsaved_owner,
            )

    def test_build_upload_path_defaults_to_django_timezone_now(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Without ``now``, the date segment comes from django.utils.timezone.now()."""
        frozen = datetime(2031, 5, 6, 12, 0, tzinfo=timezone.utc)
        organization = uuid4()
        monkeypatch.setattr(
            "quickscale_modules_storage._helpers.timezone.now", lambda: frozen
        )

        path = build_upload_path(
            "blog",
            asset_kind="uploads",
            filename="hero.png",
            organization=organization,
            image_format="PNG",
            content=b"abc",
        )

        assert path.startswith(f"org/{organization.hex}/blog/uploads/2031/05/")
        assert path.endswith(".png")

    def test_build_upload_path_uses_the_validated_format_over_the_client_name(
        self,
    ) -> None:
        """A valid PNG named x.html is stored as .png, not as the client suffix."""
        uploaded = _uploaded_image(filename="x.html", image_format="PNG")
        validated = validate_file_upload(
            uploaded,
            max_size_bytes=2_000_000,
            allowed_image_formats={"PNG"},
        )

        path = build_upload_path(
            "blog",
            asset_kind="uploads",
            filename=uploaded.name,
            organization=uuid4(),
            image_format=validated.format,
        )

        assert path.endswith(".png")
        assert not path.endswith(".html")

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
    def test_build_upload_path_maps_each_validated_format(
        self,
        image_format: str,
        expected_extension: str,
    ) -> None:
        path = build_upload_path(
            "blog",
            asset_kind="uploads",
            filename="x.html",
            organization=uuid4(),
            image_format=image_format,
        )

        assert path.endswith(expected_extension)

    def test_build_upload_path_without_a_validated_format_never_trusts_the_name(
        self,
    ) -> None:
        path = build_upload_path(
            "blog",
            asset_kind="uploads",
            filename="x.html",
            organization=uuid4(),
        )

        assert path.endswith(".bin")
        assert not path.endswith(".html")


class TestDeleteOrganizationMedia:
    def test_local_backend_deletes_only_the_organization_module_prefix(
        self,
        tmp_path: Path,
    ) -> None:
        organization_id = uuid4()
        other_id = uuid4()
        with override_settings(
            STORAGES={
                "default": {
                    "BACKEND": "django.core.files.storage.FileSystemStorage",
                    "OPTIONS": {"location": str(tmp_path)},
                }
            }
        ):
            owned = (
                tmp_path
                / "org"
                / organization_id.hex
                / "blog"
                / "uploads"
                / "2026"
                / "03"
            )
            owned.mkdir(parents=True)
            (owned / "hero.png").write_bytes(b"hero")
            (owned / "other.png").write_bytes(b"other")
            sibling = tmp_path / "org" / other_id.hex / "blog" / "uploads"
            sibling.mkdir(parents=True)
            (sibling / "keep.png").write_bytes(b"keep")
            legacy = tmp_path / "blog" / "uploads"
            legacy.mkdir(parents=True)
            (legacy / "old.png").write_bytes(b"legacy")

            deleted = delete_organization_media(
                organization_id,
                module_name="blog",
                settings_obj={"QS_STORAGE_BACKEND": "local"},
            )

            assert deleted == 2
            assert not (tmp_path / "org" / organization_id.hex).exists()
            assert (sibling / "keep.png").exists()
            assert (legacy / "old.png").exists()

    def test_local_backend_without_a_module_deletes_the_whole_owner_prefix(
        self,
        tmp_path: Path,
    ) -> None:
        organization_id = uuid4()
        with override_settings(
            STORAGES={
                "default": {
                    "BACKEND": "django.core.files.storage.FileSystemStorage",
                    "OPTIONS": {"location": str(tmp_path)},
                }
            }
        ):
            for module in ("blog", "listings"):
                target = tmp_path / "org" / organization_id.hex / module
                target.mkdir(parents=True)
                (target / "asset.png").write_bytes(b"asset")

            deleted = delete_organization_media(
                organization_id,
                settings_obj={"QS_STORAGE_BACKEND": "local"},
            )

            assert deleted == 2
            assert not (tmp_path / "org" / organization_id.hex).exists()

    def test_local_backend_returns_zero_for_an_absent_prefix(
        self,
        tmp_path: Path,
    ) -> None:
        with override_settings(
            STORAGES={
                "default": {
                    "BACKEND": "django.core.files.storage.FileSystemStorage",
                    "OPTIONS": {"location": str(tmp_path)},
                }
            }
        ):
            assert (
                delete_organization_media(
                    uuid4(),
                    module_name="blog",
                    settings_obj={"QS_STORAGE_BACKEND": "local"},
                )
                == 0
            )

    @pytest.mark.skipif(
        os.name != "posix" or os.geteuid() == 0,
        reason="permission checks need a non-root POSIX user",
    )
    def test_local_backend_fails_when_the_owner_prefix_is_inaccessible(
        self,
        tmp_path: Path,
    ) -> None:
        """An unreadable prefix fails the purge instead of reading as absent."""
        organization_id = uuid4()
        owner = tmp_path / "org" / organization_id.hex
        owned = owner / "blog"
        owned.mkdir(parents=True)
        (owned / "a.png").write_bytes(b"a")

        with override_settings(
            STORAGES={
                "default": {
                    "BACKEND": "django.core.files.storage.FileSystemStorage",
                    "OPTIONS": {"location": str(tmp_path)},
                }
            }
        ):
            os.chmod(owner, 0)
            try:
                with pytest.raises(StorageError, match="Failed to inspect"):
                    delete_organization_media(
                        organization_id,
                        module_name="blog",
                        settings_obj={"QS_STORAGE_BACKEND": "local"},
                    )
            finally:
                os.chmod(owner, 0o700)

        assert (owned / "a.png").exists()

    def test_local_backend_refuses_a_symlinked_organization_directory(
        self,
        tmp_path: Path,
    ) -> None:
        """A symlinked ancestor cannot redirect the prune outside MEDIA_ROOT."""
        organization_id = uuid4()
        outside = tmp_path / "outside"
        (outside / "blog").mkdir(parents=True)
        (outside / "blog" / "keep.png").write_bytes(b"keep")
        (tmp_path / "org").mkdir()
        (tmp_path / "org" / organization_id.hex).symlink_to(
            outside,
            target_is_directory=True,
        )

        with override_settings(
            STORAGES={
                "default": {
                    "BACKEND": "django.core.files.storage.FileSystemStorage",
                    "OPTIONS": {"location": str(tmp_path)},
                }
            }
        ):
            with pytest.raises(StorageError, match="symbolic link"):
                delete_organization_media(
                    organization_id,
                    module_name="blog",
                    settings_obj={"QS_STORAGE_BACKEND": "local"},
                )

        assert (outside / "blog" / "keep.png").exists()

    def test_local_backend_refuses_a_symlinked_owner_prefix(
        self,
        tmp_path: Path,
    ) -> None:
        """A symlinked prefix cannot redirect the prune outside MEDIA_ROOT."""
        organization_id = uuid4()
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "keep.png").write_bytes(b"keep")
        owner = tmp_path / "org" / organization_id.hex
        owner.mkdir(parents=True)
        (owner / "blog").symlink_to(outside, target_is_directory=True)

        with override_settings(
            STORAGES={
                "default": {
                    "BACKEND": "django.core.files.storage.FileSystemStorage",
                    "OPTIONS": {"location": str(tmp_path)},
                }
            }
        ):
            with pytest.raises(StorageError, match="symbolic link"):
                delete_organization_media(
                    organization_id,
                    module_name="blog",
                    settings_obj={"QS_STORAGE_BACKEND": "local"},
                )

        assert (outside / "keep.png").exists()

    def test_missing_backend_setting_fails_loudly(self) -> None:
        with pytest.raises(
            ImproperlyConfigured,
            match="QS_STORAGE_BACKEND",
        ):
            delete_organization_media(uuid4(), settings_obj={})

    def test_s3_backend_lists_and_batch_deletes_the_owner_prefix(self) -> None:
        organization_id = uuid4()
        deleted_batches: list[dict[str, object]] = []
        paginate_calls: list[dict[str, object]] = []
        keys = [
            f"media/org/{organization_id.hex}/blog/uploads/2026/03/a.png",
            f"media/org/{organization_id.hex}/blog/uploads/2026/03/b.png",
        ]

        class FakePaginator:
            def paginate(self, **kwargs: object) -> list[dict[str, object]]:
                paginate_calls.append(kwargs)
                return [{"Contents": [{"Key": key} for key in keys]}]

        class FakeClient:
            def get_paginator(self, name: str) -> FakePaginator:
                assert name == "list_objects_v2"
                return FakePaginator()

            def delete_objects(self, **kwargs: object) -> dict[str, object]:
                deleted_batches.append(kwargs)
                return {}

        class FakeStorage:
            def __init__(self, **kwargs: object) -> None:
                assert kwargs["bucket_name"] == "media-bucket"
                self.location = "media"
                self.connection = SimpleNamespace(
                    meta=SimpleNamespace(client=FakeClient())
                )

        deleted = delete_organization_media(
            organization_id,
            module_name="blog",
            settings_obj=_storage_settings(
                QS_STORAGE_BACKEND="s3",
                AWS_STORAGE_BUCKET_NAME="media-bucket",
            ),
            storage_factory=FakeStorage,
        )

        assert deleted == 2
        assert paginate_calls == [
            {
                "Bucket": "media-bucket",
                "Prefix": f"media/org/{organization_id.hex}/blog/",
            }
        ]
        assert deleted_batches == [
            {
                "Bucket": "media-bucket",
                "Delete": {
                    "Objects": [{"Key": key} for key in keys],
                    "Quiet": True,
                },
            }
        ]

    def test_s3_backend_reports_a_partial_delete_failure(self) -> None:
        "A per-object provider error fails the service instead of reporting success."

        class FakePaginator:
            def paginate(self, **_kwargs: object) -> list[dict[str, object]]:
                return [{"Contents": [{"Key": "media/org/abc/blog/a.png"}]}]

        class FakeClient:
            def get_paginator(self, _name: str) -> FakePaginator:
                return FakePaginator()

            def delete_objects(self, **_kwargs: object) -> dict[str, object]:
                return {"Errors": [{"Key": "media/org/abc/blog/a.png"}]}

        class FakeStorage:
            def __init__(self, **_kwargs: object) -> None:
                self.location = "media"
                self.connection = SimpleNamespace(
                    meta=SimpleNamespace(client=FakeClient())
                )

        with pytest.raises(StorageError, match="Failed to delete"):
            delete_organization_media(
                uuid4(),
                module_name="blog",
                settings_obj=_storage_settings(
                    QS_STORAGE_BACKEND="s3",
                    AWS_STORAGE_BUCKET_NAME="media-bucket",
                ),
                storage_factory=FakeStorage,
            )

    def test_s3_backend_without_a_bucket_fails_loudly(self) -> None:
        with pytest.raises(ValueError, match="AWS_STORAGE_BUCKET_NAME"):
            delete_organization_media(
                uuid4(),
                settings_obj=_storage_settings(QS_STORAGE_BACKEND="s3"),
            )


class TestPublicUrlHelpers:
    class _Request:
        def build_absolute_uri(self, path: str) -> str:
            return f"http://testserver{path}"

    def test_build_public_media_url_with_absolute_reference(self) -> None:
        absolute_url = "https://cdn.example.com/blog/uploads/image.png"
        resolved = build_public_media_url(absolute_url, media_url="/media/")
        assert resolved == absolute_url

    def test_build_public_media_url_with_empty_reference(self) -> None:
        assert build_public_media_url("", media_url="/media/") == ""

    def test_build_public_media_url_with_public_base_url(self) -> None:
        resolved = build_public_media_url(
            "blog/uploads/image.png",
            public_base_url="https://cdn.example.com/media",
            media_url="/media/",
        )
        assert resolved == "https://cdn.example.com/media/blog/uploads/image.png"

    def test_build_public_media_url_joins_before_query_and_fragment(self) -> None:
        resolved = build_public_media_url(
            "blog/uploads/image.png",
            public_base_url="https://cdn.example.com/media?x=1#f",
            media_url="/media/",
        )
        assert resolved == (
            "https://cdn.example.com/media/blog/uploads/image.png?x=1#f"
        )

    def test_build_public_media_url_keeps_a_suffix_trailing_slash(self) -> None:
        resolved = build_public_media_url(
            "blog/uploads/image.png",
            public_base_url="https://cdn.example.com/media?token=abc/",
            media_url="/media/",
        )
        assert resolved == (
            "https://cdn.example.com/media/blog/uploads/image.png?token=abc/"
        )

    def test_build_public_media_url_joins_absolute_media_prefix(self) -> None:
        resolved = build_public_media_url(
            "blog/uploads/image.png",
            media_url="https://media.example.com/uploads/",
        )
        assert resolved == ("https://media.example.com/uploads/blog/uploads/image.png")

    def test_build_public_media_url_keeps_absolute_prefix_query_and_fragment(
        self,
    ) -> None:
        resolved = build_public_media_url(
            "blog/uploads/image.png",
            media_url="https://media.example.com/uploads?x=1#f",
        )
        assert resolved == (
            "https://media.example.com/uploads/blog/uploads/image.png?x=1#f"
        )

    def test_build_public_media_url_keeps_relative_prefix_query_and_fragment(
        self,
    ) -> None:
        resolved = build_public_media_url(
            "blog/uploads/image.png",
            media_url="/media?x=1#f",
        )
        assert resolved == "/media/blog/uploads/image.png?x=1#f"

    def test_build_public_media_url_with_media_prefix(self) -> None:
        resolved = build_public_media_url(
            "blog/uploads/image.png",
            media_url="/media/",
        )
        assert resolved == "/media/blog/uploads/image.png"

    def test_build_public_media_url_keeps_frozen_double_slash_prefix(self) -> None:
        resolved = build_public_media_url("hero.png", media_url="uploads//")
        assert resolved == "/uploads//hero.png"

    def test_build_public_media_url_refuses_a_blank_media_prefix(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="MEDIA_URL"):
            build_public_media_url("blog/uploads/image.png", media_url=" ")

    def test_build_public_media_url_with_relative_media_prefix_and_request(
        self,
    ) -> None:
        resolved = build_public_media_url(
            "blog/uploads/image.png",
            media_url="media",
            request=self._Request(),
        )
        assert resolved == "http://testserver/media/blog/uploads/image.png"

    def test_build_public_media_url_with_leading_slash_uses_request_uri(self) -> None:
        resolved = build_public_media_url(
            "/media/blog/uploads/image.png",
            media_url="/media/",
            request=self._Request(),
        )
        assert resolved == "http://testserver/media/blog/uploads/image.png"


class TestValidateFileUpload:
    def test_validate_file_upload_accepts_supported_image(self) -> None:
        uploaded = _uploaded_image(image_format="PNG", size=(640, 360))
        validated = validate_file_upload(
            uploaded,
            max_size_bytes=2_000_000,
            allowed_image_formats={"PNG", "JPEG"},
            max_width=2000,
            max_height=2000,
        )
        assert validated.width == 640
        assert validated.height == 360
        assert validated.format == "PNG"

    def test_validate_file_upload_rejects_unsupported_format(self) -> None:
        uploaded = _uploaded_image(image_format="GIF")
        with pytest.raises(ValueError, match="Unsupported image format"):
            validate_file_upload(
                uploaded,
                max_size_bytes=2_000_000,
                allowed_image_formats={"PNG", "JPEG"},
            )

    def test_validate_file_upload_rejects_oversize(self) -> None:
        payload = SimpleUploadedFile(
            "small.txt",
            b"12345",
            content_type="text/plain",
        )
        with pytest.raises(ValueError, match="maximum upload size"):
            validate_file_upload(
                payload,
                max_size_bytes=2,
                allowed_image_formats={"PNG"},
            )

    def test_validate_file_upload_rejects_invalid_image_file(self) -> None:
        payload = SimpleUploadedFile(
            "invalid.txt",
            b"not an image",
            content_type="text/plain",
        )

        with pytest.raises(ValueError, match="Unsupported or invalid image file"):
            validate_file_upload(
                payload,
                max_size_bytes=2_000_000,
                allowed_image_formats={"PNG"},
            )

    def test_validate_file_upload_rejects_decompression_bomb(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        uploaded = _uploaded_image()

        def raise_decompression_bomb(*args: object, **kwargs: object) -> None:
            del args, kwargs
            raise Image.DecompressionBombError("too many pixels")

        monkeypatch.setattr(
            "quickscale_modules_storage._helpers.Image.open",
            raise_decompression_bomb,
        )

        with pytest.raises(ValueError, match="Image exceeds safe pixel limit"):
            validate_file_upload(
                uploaded,
                max_size_bytes=2_000_000,
                allowed_image_formats={"PNG"},
            )

    def test_validate_file_upload_rejects_excessive_width(self) -> None:
        uploaded = _uploaded_image(image_format="PNG", size=(641, 360))

        with pytest.raises(ValueError, match="Image width exceeds maximum"):
            validate_file_upload(
                uploaded,
                max_size_bytes=2_000_000,
                allowed_image_formats={"PNG"},
                max_width=640,
            )

    def test_validate_file_upload_rejects_excessive_height(self) -> None:
        uploaded = _uploaded_image(image_format="PNG", size=(640, 361))

        with pytest.raises(ValueError, match="Image height exceeds maximum"):
            validate_file_upload(
                uploaded,
                max_size_bytes=2_000_000,
                allowed_image_formats={"PNG"},
                max_height=360,
            )

    def test_validate_file_upload_rejects_oversized_dimensions_before_decoding(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The dimension cap is judged from the header, before load() decodes."""
        uploaded = _uploaded_image()
        load_called = False

        class HeaderOnlyImage:
            format = "PNG"
            width = 20_000
            height = 20_000
            size = (20_000, 20_000)

            def load(self) -> None:
                nonlocal load_called
                load_called = True

        monkeypatch.setattr(
            "quickscale_modules_storage._helpers.Image.open",
            lambda *args, **kwargs: HeaderOnlyImage(),
        )

        with pytest.raises(ValueError, match="Image width exceeds maximum"):
            validate_file_upload(
                uploaded,
                max_size_bytes=2_000_000,
                allowed_image_formats={"PNG"},
                max_width=4096,
            )

        assert load_called is False, "a rejected dimension cap must not decode pixels"

    def test_validate_file_upload_rejects_oversized_pixel_budget_before_decoding(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The pixel budget is judged from the header, before load() decodes."""
        uploaded = _uploaded_image()
        load_called = False

        class HeaderOnlyImage:
            format = "PNG"
            width = 10
            height = 10
            size = (10, 10)

            def load(self) -> None:
                nonlocal load_called
                load_called = True

        monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 50)
        monkeypatch.setattr(
            "quickscale_modules_storage._helpers.Image.open",
            lambda *args, **kwargs: HeaderOnlyImage(),
        )

        with pytest.raises(ValueError, match="Image exceeds safe pixel limit"):
            validate_file_upload(
                uploaded,
                max_size_bytes=2_000_000,
                allowed_image_formats={"PNG"},
            )

        assert load_called is False, "a rejected pixel budget must not decode pixels"


class TestPathSanitization:
    def test_sanitize_relative_media_path_removes_leading_slashes_and_traversal(
        self,
    ) -> None:
        assert sanitize_relative_media_path(" //../blog/uploads/image.png ") == (
            "blog/uploads/image.png"
        )
