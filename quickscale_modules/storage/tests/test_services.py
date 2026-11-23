"""Tests for storage's public service surface (Module Conventions rules 4, 23)."""

from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from django.test import override_settings

from quickscale_modules_storage import _helpers, _media_contract, services

#: Exactly the names rule 23 makes the module's public service surface.
SERVICE_SURFACE = [
    "StorageBackendSelection",
    "StorageError",
    "ValidatedUpload",
    "build_public_media_url",
    "build_upload_path",
    "build_user_upload_path",
    "delete_organization_media",
    "detect_image_format",
    "image_extension_for_format",
    "is_enabled",
    "join_media_url",
    "list_s3_compatible_media_inventory",
    "make_cache_friendly_name",
    "media_owner_identifier",
    "media_owner_reference",
    "media_owner_segment",
    "sanitize_relative_media_path",
    "select_storage_backend",
    "validate_file_upload",
]


def test_services_publishes_exactly_the_declared_surface() -> None:
    """``__all__`` is the module's public surface, and nothing else is public."""
    assert services.__all__ == SERVICE_SURFACE
    for name in SERVICE_SURFACE:
        assert hasattr(services, name), f"{name} is missing from services.py"


def test_services_reexports_the_helper_implementations() -> None:
    """The public surface stays one implementation, not a parallel copy."""
    assert services.build_upload_path is _helpers.build_upload_path
    assert services.build_user_upload_path is _helpers.build_user_upload_path
    assert services.select_storage_backend is _helpers.select_storage_backend
    assert services.make_cache_friendly_name is _helpers.make_cache_friendly_name
    assert services.detect_image_format is _media_contract.detect_image_format
    assert (
        services.image_extension_for_format
        is _media_contract.image_extension_for_format
    )
    assert services.media_owner_identifier is _media_contract.media_owner_identifier
    assert services.media_owner_reference is _media_contract.media_owner_reference
    assert services.media_owner_segment is _media_contract.media_owner_segment
    assert (
        services.sanitize_relative_media_path is _helpers.sanitize_relative_media_path
    )


def test_delete_organization_media_passes_the_project_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public service resolves storage's declared settings once (rule 3)."""
    calls: list[tuple[object, str | None, object]] = []

    def fake_delete(
        organization: object,
        *,
        module_name: str | None,
        settings_obj: object,
    ) -> int:
        calls.append((organization, module_name, settings_obj))
        return 4

    monkeypatch.setattr(services, "_delete_organization_media", fake_delete)

    assert services.delete_organization_media("org-id", module_name="blog") == 4
    assert calls == [("org-id", "blog", services.settings)]


def test_build_upload_path_takes_its_asset_arguments_keyword_only() -> None:
    """Rule 23: at most one leading subject; the rest stay keyword-only."""
    with pytest.raises(TypeError):
        services.build_upload_path("blog", "uploads", "hero.png")  # type: ignore[call-arg]


def test_public_builders_raise_storage_error_for_an_unsaved_owner() -> None:
    """Rule 23: the public builders raise the module's one error base."""
    unsaved_owner = SimpleNamespace(pk=None)

    with pytest.raises(services.StorageError, match="saved primary key"):
        services.build_upload_path(
            "blog",
            asset_kind="uploads",
            filename="hero.png",
            organization=unsaved_owner,
        )
    with pytest.raises(services.StorageError, match="saved primary key"):
        services.build_user_upload_path(
            "markdownx",
            asset_kind="uploads",
            filename="editor.png",
            user=unsaved_owner,
        )


class TestBuildPublicMediaUrl:
    """The service resolves storage's own declared settings (rule 3)."""

    def test_uses_the_declared_public_base_url(self) -> None:
        with override_settings(
            QS_STORAGE_PUBLIC_BASE_URL="https://cdn.example.com/media",
            MEDIA_URL="/media/",
        ):
            assert (
                services.build_public_media_url("blog/uploads/2026/03/hero.png")
                == "https://cdn.example.com/media/blog/uploads/2026/03/hero.png"
            )

    def test_falls_back_to_media_url_without_a_public_base(self) -> None:
        with override_settings(
            QS_STORAGE_PUBLIC_BASE_URL="",
            MEDIA_URL="/media/",
        ):
            assert (
                services.build_public_media_url("blog/uploads/2026/03/hero.png")
                == "/media/blog/uploads/2026/03/hero.png"
            )

    def test_authored_media_suffix_survives_the_public_url(self) -> None:
        with override_settings(
            QS_STORAGE_PUBLIC_BASE_URL="",
            MEDIA_URL="https://cdn.example.com/media/",
            MEDIA_URL_SUFFIX="?build=1#release",
        ):
            assert services.build_public_media_url("blog/hero.png") == (
                "https://cdn.example.com/media/blog/hero.png?build=1#release"
            )

    def test_join_media_url_joins_before_any_suffix(self) -> None:
        with override_settings(MEDIA_URL="/media/", MEDIA_URL_SUFFIX="?x=1#f"):
            assert services.join_media_url("listings/hero.png") == (
                "/media/listings/hero.png?x=1#f"
            )

    def test_the_effective_media_path_is_authoritative(self) -> None:
        """A runtime MEDIA_URL override stays the base the helper joins into."""
        with override_settings(MEDIA_URL="/current/", MEDIA_URL_SUFFIX="?x=1#f"):
            assert services.build_public_media_url("hero.png") == (
                "/current/hero.png?x=1#f"
            )
            assert services.join_media_url("hero.png") == "/current/hero.png?x=1#f"

    def test_absolute_reference_is_returned_unchanged(self) -> None:
        with override_settings(
            QS_STORAGE_PUBLIC_BASE_URL="https://cdn.example.com/media",
            MEDIA_URL="/media/",
        ):
            absolute = "https://other.example.com/hero.png"
            assert services.build_public_media_url(absolute) == absolute

    def test_blank_reference_is_empty(self) -> None:
        with override_settings(
            QS_STORAGE_PUBLIC_BASE_URL="",
            MEDIA_URL="/media/",
        ):
            assert services.build_public_media_url("") == ""


class TestServiceErrors:
    """Rule 23: a service that cannot do what it was asked raises StorageError."""

    def test_validate_file_upload_rejects_an_invalid_image_with_storage_error(
        self,
    ) -> None:
        upload = SimpleUploadedFile(
            "notes.txt",
            b"not an image",
            content_type="text/plain",
        )

        with pytest.raises(services.StorageError) as error:
            services.validate_file_upload(
                upload,
                max_size_bytes=1024,
                allowed_image_formats={"PNG", "JPEG"},
            )

        assert "Unsupported or invalid image file" in str(error.value)

    def test_validate_file_upload_rejects_an_oversize_file_with_storage_error(
        self,
    ) -> None:
        upload = SimpleUploadedFile("big.png", b"x" * 32, content_type="image/png")

        with pytest.raises(services.StorageError):
            services.validate_file_upload(
                upload,
                max_size_bytes=8,
                allowed_image_formats={"PNG"},
            )

    def test_list_s3_compatible_media_inventory_refuses_local_with_storage_error(
        self,
    ) -> None:
        with pytest.raises(services.StorageError) as error:
            services.list_s3_compatible_media_inventory({"QS_STORAGE_BACKEND": "local"})

        assert "s3-compatible" in str(error.value)

    def test_list_s3_compatible_media_inventory_wraps_provider_failures(
        self,
    ) -> None:
        """A provider request failure reaches callers as the module's error."""
        exceptions = pytest.importorskip("botocore.exceptions")
        provider_error = exceptions.ClientError(
            {"Error": {"Code": "AccessDenied", "Message": "denied"}},
            "ListObjectsV2",
        )

        class _FailingStorage:
            def __init__(self, **_options: object) -> None:
                raise provider_error

        settings_map = {
            "QS_STORAGE_BACKEND": "s3",
            "AWS_STORAGE_BUCKET_NAME": "bucket",
            "AWS_S3_ENDPOINT_URL": "",
            "AWS_S3_REGION_NAME": "",
            "AWS_ACCESS_KEY_ID": "",
            "AWS_SECRET_ACCESS_KEY": "",
            "AWS_DEFAULT_ACL": "",
            "AWS_QUERYSTRING_AUTH": False,
        }

        with pytest.raises(services.StorageError) as error:
            services.list_s3_compatible_media_inventory(
                settings_map,
                storage_factory=_FailingStorage,
            )

        assert isinstance(error.value.__cause__, exceptions.ClientError)

    def test_delete_organization_media_wraps_provider_failures(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A provider deletion failure reaches callers as the module's error."""
        exceptions = pytest.importorskip("botocore.exceptions")
        provider_error = exceptions.ClientError(
            {"Error": {"Code": "AccessDenied", "Message": "denied"}},
            "DeleteObjects",
        )

        def fail_delete(*_args: object, **_kwargs: object) -> int:
            raise provider_error

        monkeypatch.setattr(services, "_delete_organization_media", fail_delete)

        with pytest.raises(services.StorageError) as error:
            services.delete_organization_media("org-id")

        assert isinstance(error.value.__cause__, exceptions.ClientError)

    def test_storage_error_is_the_module_error_base(self) -> None:
        assert issubclass(services.StorageError, Exception)


def test_is_enabled_reads_the_module_enabled_setting() -> None:
    """Rule 1: ``is_enabled()`` reports ``QS_STORAGE_ENABLED`` both ways."""
    with override_settings(QS_STORAGE_ENABLED=True):
        assert services.is_enabled() is True
    with override_settings(QS_STORAGE_ENABLED=False):
        assert services.is_enabled() is False


def _image_upload(image_format: str = "PNG") -> SimpleUploadedFile:
    """Return a small real image upload for the shared format detector."""
    payload = BytesIO()
    Image.new("RGB", (2, 2), color="blue").save(payload, format=image_format)
    return SimpleUploadedFile("upload.bin", payload.getvalue())


def test_shared_image_contract_reads_the_decoded_format() -> None:
    """The public helpers map a decoded format only, never the filename."""
    assert services.detect_image_format(_image_upload("PNG")) == "PNG"
    assert services.detect_image_format(_image_upload("JPEG")) == "JPEG"
    with pytest.raises(services.StorageError, match="readable image"):
        services.detect_image_format(SimpleUploadedFile("x.bin", b"not an image"))
    with pytest.raises(services.StorageError, match="readable image"):
        services.detect_image_format(None)
    assert services.image_extension_for_format("PNG") == ".png"
    assert services.image_extension_for_format("JPEG") == ".jpg"
    assert services.image_extension_for_format("WEBP") == ".webp"
    assert services.image_extension_for_format("unknown") == ".bin"
    assert services.image_extension_for_format(None) == ".bin"


def test_shared_owner_contract_keeps_the_fallback_semantics() -> None:
    """The public owner helpers honor StorageError; the fallback keeps ValueError."""
    saved = SimpleNamespace(pk=uuid4(), _state=SimpleNamespace(adding=False))
    assert services.media_owner_identifier(saved) == saved.pk.hex
    assert services.media_owner_segment(owner_kind="org", owner=saved) == (
        f"org/{saved.pk.hex}"
    )

    unsaved = SimpleNamespace(pk=uuid4(), _state=SimpleNamespace(adding=True))
    with pytest.raises(services.StorageError, match="saved before media is stored"):
        services.media_owner_identifier(unsaved)
    with pytest.raises(services.StorageError, match="saved before media is stored"):
        services.media_owner_identifier(unsaved, strict=True)

    unsafe = SimpleNamespace(pk="owner-id", _state=SimpleNamespace(adding=False))
    assert services.media_owner_identifier(unsafe) == "owner-id"
    with pytest.raises(services.StorageError, match="path-safe"):
        services.media_owner_identifier(unsafe, strict=True)
    with pytest.raises(services.StorageError, match="path-safe"):
        services.media_owner_segment(owner_kind="org", owner=unsafe, strict=True)

    assert services.media_owner_identifier("42") == "42"
    assert services.media_owner_identifier("42", strict=True) == "42"

    cached = SimpleNamespace(
        _state=SimpleNamespace(fields_cache={"organization": "cached-owner"}),
        organization_id="fk-owner",
    )
    assert (
        services.media_owner_reference(cached, field_name="organization")
        == "cached-owner"
    )
    uncached = SimpleNamespace(
        _state=SimpleNamespace(fields_cache={}), organization_id="fk-owner"
    )
    assert (
        services.media_owner_reference(uncached, field_name="organization")
        == "fk-owner"
    )
