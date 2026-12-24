"""Tests for the read-only media inventory report."""

from __future__ import annotations

import contextlib
import json
from io import StringIO
from pathlib import Path
from unittest import mock
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

from quickscale_modules_storage import services
from quickscale_modules_storage._helpers import (
    is_owner_scoped_media_key,
    list_local_media_inventory,
)
from quickscale_modules_storage.management.commands import (
    _media_inventory as media_inventory_module,
)
from tests.media_app.models import InventoryMedia

pytestmark = pytest.mark.django_db


def _write(root: Path, relative_path: str, content: bytes = b"x") -> Path:
    """Write one fixture object and return its path."""
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def _run_json() -> dict:
    """Run the report and parse its structured output."""
    output = StringIO()
    call_command("quickscale_storage_media_inventory", "--json", stdout=output)
    return json.loads(output.getvalue())


class TestLocalBackendReport:
    def test_lists_an_orphan_and_a_referenced_pre_owner_key(
        self, tmp_path: Path
    ) -> None:
        owner_id = uuid4()
        keep = _write(tmp_path, f"org/{owner_id.hex}/blog/uploads/keep.png")
        orphan = _write(tmp_path, f"org/{owner_id.hex}/blog/uploads/orphan.png")
        old = _write(tmp_path, "blog/images/old.png")
        InventoryMedia.objects.create(image=f"org/{owner_id.hex}/blog/uploads/keep.png")
        InventoryMedia.objects.create(document="blog/images/old.png")

        with override_settings(
            MEDIA_ROOT=str(tmp_path),
            QS_STORAGE_BACKEND="local",
        ):
            report = _run_json()

        assert report["backend"] == "local"
        assert report["source"] == {"media_root": str(tmp_path)}
        assert report["total_key_count"] == 3
        assert report["referenced_key_count"] == 2
        assert [entry["relative_path"] for entry in report["orphaned_keys"]] == [
            f"org/{owner_id.hex}/blog/uploads/orphan.png"
        ]
        assert [entry["relative_path"] for entry in report["pre_owner_keys"]] == [
            "blog/images/old.png"
        ]
        assert all(path.exists() for path in (keep, orphan, old))
        assert InventoryMedia.objects.count() == 2

    def test_human_report_names_both_findings(self, tmp_path: Path) -> None:
        _write(tmp_path, "org/abc123/blog/uploads/orphan.png")
        _write(tmp_path, "blog/images/old.png")

        with override_settings(
            MEDIA_ROOT=str(tmp_path),
            QS_STORAGE_BACKEND="local",
        ):
            output = StringIO()
            call_command(
                "quickscale_storage_media_inventory",
                stdout=output,
            )

        text = output.getvalue()
        assert "Backend: local" in text
        assert "Orphaned keys: 2" in text
        assert "blog/images/old.png" in text
        assert "Pre-owner keys: 1" in text

    def test_markdown_content_keeps_editor_media_out_of_the_orphan_list(
        self, tmp_path: Path
    ) -> None:
        in_use_key = "user/7/markdownx/uploads/in-use.png"
        orphan_key = "user/7/markdownx/uploads/orphan.png"
        in_use = _write(tmp_path, in_use_key)
        orphan = _write(tmp_path, orphan_key)
        InventoryMedia.objects.create(content=f"![hero](/media/{in_use_key})")

        with override_settings(
            MEDIA_ROOT=str(tmp_path),
            QS_STORAGE_BACKEND="local",
        ):
            report = _run_json()

        assert report["referenced_key_count"] == 1
        assert [entry["relative_path"] for entry in report["orphaned_keys"]] == [
            orphan_key
        ]
        assert report["pre_owner_keys"] == []
        assert in_use.exists()
        assert orphan.exists()

    def test_long_form_text_keeps_listing_editor_media_out_of_the_orphan_list(
        self, tmp_path: Path
    ) -> None:
        in_use_key = "user/7/markdownx/uploads/listing-in-use.png"
        orphan_key = "user/7/markdownx/uploads/listing-orphan.png"
        _write(tmp_path, in_use_key)
        _write(tmp_path, orphan_key)
        InventoryMedia.objects.create(description=f"![photo](/media/{in_use_key})")

        with override_settings(
            MEDIA_ROOT=str(tmp_path),
            QS_STORAGE_BACKEND="local",
        ):
            report = _run_json()

        assert report["referenced_key_count"] == 1
        assert [entry["relative_path"] for entry in report["orphaned_keys"]] == [
            orphan_key
        ]
        assert report["pre_owner_keys"] == []

    def test_missing_media_root_is_reported_as_a_command_error(self) -> None:
        with (
            override_settings(
                MEDIA_ROOT="",
                QS_STORAGE_BACKEND="local",
            ),
            pytest.raises(CommandError, match="MEDIA_ROOT"),
        ):
            call_command(
                "quickscale_storage_media_inventory",
                stdout=StringIO(),
            )


@pytest.mark.django_db
class TestS3BackendReport:
    def test_lists_an_orphan_and_a_referenced_pre_owner_key(self) -> None:
        owner_id = uuid4()
        entries = [
            {
                "relative_path": f"org/{owner_id.hex}/blog/uploads/keep.png",
                "storage_key": f"media/org/{owner_id.hex}/blog/uploads/keep.png",
                "size_bytes": 10,
            },
            {
                "relative_path": f"org/{owner_id.hex}/blog/uploads/orphan.png",
                "storage_key": f"media/org/{owner_id.hex}/blog/uploads/orphan.png",
                "size_bytes": 11,
            },
            {
                "relative_path": "blog/images/old.png",
                "storage_key": "media/blog/images/old.png",
                "size_bytes": 12,
            },
        ]
        InventoryMedia.objects.create(image=f"org/{owner_id.hex}/blog/uploads/keep.png")
        InventoryMedia.objects.create(document="blog/images/old.png")

        with (
            mock.patch.object(
                services,
                "list_s3_compatible_media_inventory",
                return_value=entries,
            ),
            override_settings(
                QS_STORAGE_BACKEND="s3",
                AWS_STORAGE_BUCKET_NAME="media-bucket",
            ),
        ):
            report = _run_json()

        assert report["backend"] == "s3"
        assert report["source"]["bucket_name"] == "media-bucket"
        assert report["total_key_count"] == 3
        assert [entry["relative_path"] for entry in report["orphaned_keys"]] == [
            f"org/{owner_id.hex}/blog/uploads/orphan.png"
        ]
        assert [entry["relative_path"] for entry in report["pre_owner_keys"]] == [
            "blog/images/old.png"
        ]


class TestLocalInventoryListing:
    def test_missing_root_is_an_empty_inventory(self, tmp_path: Path) -> None:
        assert list_local_media_inventory(tmp_path / "missing") == []

    def test_blank_root_is_a_configuration_error(self) -> None:
        with pytest.raises(ValueError, match="MEDIA_ROOT"):
            list_local_media_inventory("")

    def test_a_file_root_is_a_configuration_error(self, tmp_path: Path) -> None:
        file_path = tmp_path / "media"
        file_path.write_text("not a directory")

        with pytest.raises(ValueError, match="not a directory"):
            list_local_media_inventory(file_path)

    def test_lists_sorted_files_with_size_and_timestamp(self, tmp_path: Path) -> None:
        _write(tmp_path, "b/second.bin", b"1234")
        _write(tmp_path, "a/first.bin", b"1")
        (tmp_path / "empty").mkdir()

        inventory = list_local_media_inventory(tmp_path)

        assert [entry["relative_path"] for entry in inventory] == [
            "a/first.bin",
            "b/second.bin",
        ]
        assert [entry["size_bytes"] for entry in inventory] == [1, 4]
        assert all("modified_at" in entry for entry in inventory)


@pytest.mark.parametrize(
    ("relative_path", "expected"),
    [
        ("org/abc123/blog/uploads/hero.png", True),
        ("user/7/markdownx/uploads/hero.png", True),
        ("/org/abc123/blog/uploads/hero.png", True),
        ("blog/images/old.png", False),
        ("organizations/abc123/hero.png", False),
        ("org//hero.png", False),
    ],
)
def test_owner_scoped_classification(relative_path: str, expected: bool) -> None:
    assert is_owner_scoped_media_key(relative_path) is expected


class _FakeReadScopeProvider:
    """Stand-in provider declaring the operator read-scope capability."""

    def __init__(self, *, off: bool = False) -> None:
        self.off = off
        self.calls: list[tuple[str, str]] = []

    @contextlib.contextmanager
    def command_operator_read_scope(self, *, command: str, reason: str):
        if self.off:
            raise CommandError("The read-scope provider is switched off.")
        self.calls.append((command, reason))
        yield


class TestOperatorReadScope:
    def test_reads_directly_when_no_provider_is_installed(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(
            media_inventory_module,
            "collect_capabilities",
            lambda capability: (),
        )
        _write(tmp_path, "org/abc123/blog/uploads/keep.png")

        with override_settings(
            MEDIA_ROOT=str(tmp_path),
            QS_STORAGE_BACKEND="local",
        ):
            report = _run_json()

        assert report["total_key_count"] == 1

    def test_uses_the_supplied_scope_with_the_command_name_and_reason(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        provider = _FakeReadScopeProvider()
        requested: list[str] = []

        def fake_collect(capability: str) -> tuple[_FakeReadScopeProvider, ...]:
            requested.append(capability)
            return (provider,)

        monkeypatch.setattr(
            media_inventory_module, "collect_capabilities", fake_collect
        )

        with media_inventory_module._operator_read_scope():
            pass

        assert requested == [media_inventory_module._OPERATOR_READ_SCOPE_CAPABILITY]
        assert provider.calls == [
            (media_inventory_module._COMMAND_NAME, media_inventory_module._SCOPE_REASON)
        ]

    def test_fails_closed_when_the_provider_is_switched_off(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        provider = _FakeReadScopeProvider(off=True)
        monkeypatch.setattr(
            media_inventory_module,
            "collect_capabilities",
            lambda capability: (provider,),
        )

        with override_settings(
            MEDIA_ROOT=str(tmp_path),
            QS_STORAGE_BACKEND="local",
        ):
            with pytest.raises(CommandError, match="switched off"):
                _run_json()

    def test_fails_closed_when_more_than_one_provider_declares_the_scope(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            media_inventory_module,
            "collect_capabilities",
            lambda capability: (_FakeReadScopeProvider(), _FakeReadScopeProvider()),
        )

        with pytest.raises(CommandError, match="Exactly one"):
            with media_inventory_module._operator_read_scope():
                pass

    def test_fails_closed_when_a_provider_exposes_no_scope_hook(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            media_inventory_module,
            "collect_capabilities",
            lambda capability: (object(),),
        )

        with pytest.raises(CommandError, match="command_operator_read_scope"):
            with media_inventory_module._operator_read_scope():
                pass
