"""Tests for quickscale_core.dr_engine._sidecar — sidecar building and lifecycle."""

from __future__ import annotations

import copy
import json
import os
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from quickscale_core.dr_engine import _verification_publication as _publication
from quickscale_core.dr_engine._errors import BackupSidecarNotFoundError
from quickscale_core.dr_engine.primitives import BackupError
from quickscale_core.dr_engine._sidecar import (
    _build_env_var_manifest,
    _build_media_sync_manifest,
    _build_promotion_verification_placeholder,
    _capture_snapshot_sidecars,
    _load_snapshot_sidecar_payload,
    _persist_snapshot_sidecar_payload,
    _upload_to_private_remote,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_FAKE_NOW = datetime(2026, 6, 15, 14, 30, 0, tzinfo=timezone.utc)

# Patch target prefixes
# Module-level imports in _sidecar.py — patch the _sidecar namespace directly.
_SIDE = "quickscale_core.dr_engine._sidecar"
# Lazy imports inside _sidecar functions — patch the orchestration module.
_ORCH = "quickscale_core.dr_engine.orchestration"
# Primitives (module-level import in _sidecar)
_PRIMS = "quickscale_core.dr_engine._primitives"


def _make_snapshot(**attrs: object) -> SimpleNamespace:
    defaults: dict[str, object] = {
        "local_root_path": str(Path("/tmp/snapshots/snap123")),
        "remote_root_key": "",
        "child_descriptors_json": None,
        "authoritative_dump": None,
        "status": "ready",
    }
    merged = {**defaults, **attrs}
    return SimpleNamespace(**merged)


def _make_artifact(**attrs: object) -> SimpleNamespace:
    defaults: dict[str, object] = {
        "local_path": None,
        "filename": "dump.dump",
        "remote_key": "",
        "size_bytes": 0,
        "checksum_sha256": "",
        "backup_format": "pg_dump_custom",
        "status": "ready",
        "storage_target": "local",
    }
    merged = {**defaults, **attrs}
    return SimpleNamespace(**merged)


# ---------------------------------------------------------------------------
# _build_env_var_manifest
# ---------------------------------------------------------------------------


class TestBuildEnvVarManifest:
    def test_basic_structure(self) -> None:
        """Returns a manifest with version, captured_at, status, and env var names."""
        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="staging",
            ),
            patch.dict(os.environ, {"PATH": "/usr/bin", "HOME": "/root"}, clear=True),
        ):
            manifest = _build_env_var_manifest(captured_at=_FAKE_NOW)

        assert manifest["manifest_version"] == 2
        assert manifest["project_slug"] == "myproj"
        assert manifest["source_environment"] == "staging"
        assert manifest["status"] == "ready"
        assert manifest["count"] == 2
        assert manifest["names"] == ["HOME", "PATH"]
        assert "captured_at" in manifest

    def test_empty_environment(self) -> None:
        """No env vars returns count 0 with empty list."""
        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="test",
            ),
            patch.dict(os.environ, {}, clear=True),
        ):
            manifest = _build_env_var_manifest(captured_at=_FAKE_NOW)

        assert manifest["count"] == 0
        assert manifest["names"] == []


# ---------------------------------------------------------------------------
# _build_promotion_verification_placeholder
# ---------------------------------------------------------------------------


class TestBuildPromotionVerificationPlaceholder:
    def test_basic_structure(self) -> None:
        """Placeholder has reserved status, empty reports, and rollback_pin."""
        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="production",
            ),
        ):
            placeholder = _build_promotion_verification_placeholder(
                captured_at=_FAKE_NOW
            )

        assert placeholder["manifest_version"] == 2
        assert placeholder["project_slug"] == "myproj"
        assert placeholder["source_environment"] == "production"
        assert placeholder["status"] == "reserved"
        assert placeholder["reports"] == []
        assert placeholder["rollback_pin"] == {"expires_at": None, "reason": ""}
        assert "notes" in placeholder


# ---------------------------------------------------------------------------
# _load_snapshot_sidecar_payload
# ---------------------------------------------------------------------------


class TestLoadSnapshotSidecarPayload:
    def test_loads_valid_json(self, tmp_path: Path) -> None:
        """Loads a valid JSON sidecar payload."""
        sidecar_path = tmp_path / "manifest.json"
        payload = {"key": "value", "count": 42}
        sidecar_path.write_text(json.dumps(payload))
        snapshot = _make_snapshot(local_root_path=str(tmp_path))
        result = _load_snapshot_sidecar_payload(snapshot, "manifest.json")
        assert result == payload

    def test_file_not_found_raises(self, tmp_path: Path) -> None:
        """Missing sidecar raises the distinct not-found BackupError subclass."""
        snapshot = _make_snapshot(local_root_path=str(tmp_path))
        with pytest.raises(
            BackupSidecarNotFoundError, match="Snapshot sidecar not found"
        ):
            _load_snapshot_sidecar_payload(snapshot, "nonexistent.json")
        assert issubclass(BackupSidecarNotFoundError, BackupError)

    def test_invalid_encoding_raises_unreadable(self, tmp_path: Path) -> None:
        """Invalid UTF-8 raises plain BackupError, not a raw decode error."""
        sidecar_path = tmp_path / "bad-encoding.json"
        sidecar_path.write_bytes(b"unl\xe9adable\n")
        snapshot = _make_snapshot(local_root_path=str(tmp_path))
        with pytest.raises(
            BackupError, match="Unable to read snapshot sidecar"
        ) as excinfo:
            _load_snapshot_sidecar_payload(snapshot, "bad-encoding.json")
        assert type(excinfo.value) is BackupError

    def test_invalid_json_raises(self, tmp_path: Path) -> None:
        """Malformed JSON raises plain BackupError, not the not-found subclass."""
        sidecar_path = tmp_path / "bad.json"
        sidecar_path.write_text("{invalid json}")
        snapshot = _make_snapshot(local_root_path=str(tmp_path))
        with pytest.raises(BackupError, match="not valid JSON") as excinfo:
            _load_snapshot_sidecar_payload(snapshot, "bad.json")
        assert type(excinfo.value) is BackupError

    def test_not_a_dict_raises(self, tmp_path: Path) -> None:
        """A JSON array is not a valid sidecar payload."""
        sidecar_path = tmp_path / "array.json"
        sidecar_path.write_text("[1, 2, 3]")
        snapshot = _make_snapshot(local_root_path=str(tmp_path))
        with pytest.raises(BackupError, match="must contain a JSON object"):
            _load_snapshot_sidecar_payload(snapshot, "array.json")


class TestAppendLock:
    def test_lock_survives_snapshot_root_replacement(self, tmp_path: Path) -> None:
        """Deleting and recreating the root cannot split appenders across inodes."""
        root = tmp_path / "snap-root"
        root.mkdir()
        snapshot = _make_snapshot(local_root_path=str(root), snapshot_id="snap-fixed")
        acquired = threading.Event()
        release = threading.Event()

        def holder() -> None:
            with _publication._snapshot_sidecar_append_lock(
                snapshot, "promotion-verification.json"
            ):
                acquired.set()
                release.wait(timeout=30)

        first = threading.Thread(target=holder)
        first.start()
        assert acquired.wait(timeout=30)
        shutil.rmtree(root)
        root.mkdir()

        second_acquired = threading.Event()

        def contender() -> None:
            with _publication._snapshot_sidecar_append_lock(
                snapshot, "promotion-verification.json"
            ):
                second_acquired.set()

        second = threading.Thread(target=contender)
        second.start()
        assert not second_acquired.wait(timeout=0.5)
        release.set()
        first.join(timeout=30)
        second.join(timeout=30)
        assert second_acquired.is_set()

    def test_lock_directory_failure_is_classified(self, tmp_path: Path) -> None:
        """Directory preparation failure surfaces as BackupError, not OSError."""
        root = tmp_path / "snap-root"
        root.mkdir()
        snapshot = _make_snapshot(local_root_path=str(root), snapshot_id="snap-fixed")
        real_ensure = _publication._primitives._ensure_private_directory

        def failing_ensure(directory: Path) -> Path:
            raise OSError(28, "No space left on device")

        with patch.object(
            _publication._primitives,
            "_ensure_private_directory",
            side_effect=failing_ensure,
        ):
            with pytest.raises(BackupError, match="Unable to lock snapshot sidecar"):
                with _publication._snapshot_sidecar_append_lock(
                    snapshot, "promotion-verification.json"
                ):
                    pass
        assert real_ensure(tmp_path) is not None


# ---------------------------------------------------------------------------
# _build_media_sync_manifest — local storage path
# ---------------------------------------------------------------------------


class TestBuildMediaSyncManifest:
    def test_local_storage_fallback(self, tmp_path: Path) -> None:
        """When _load_storage_helpers raises ModuleNotFoundError for storage module,
        falls back to local storage with media_root inventory."""
        media_dir = tmp_path / "media"
        media_dir.mkdir()
        (media_dir / "file1.txt").write_text("hello")
        (media_dir / "sub").mkdir()
        (media_dir / "sub" / "file2.txt").write_text("world")

        class FakeSettings:
            MEDIA_ROOT = str(media_dir)

        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="staging",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._load_storage_helpers",
                side_effect=ModuleNotFoundError(
                    "No module named 'quickscale_modules_storage'",
                    name="quickscale_modules_storage",
                ),
            ),
            patch(f"{_SIDE}.settings", FakeSettings()),
            patch(
                f"{_PRIMS}._compute_sha256",
                return_value="fake-sha",
            ),
        ):
            manifest = _build_media_sync_manifest(captured_at=_FAKE_NOW)

        assert manifest["status"] == "ready"
        assert manifest["storage"]["backend"] == "local"
        assert manifest["storage"]["media_root"] == str(media_dir)
        assert len(manifest["inventory"]) == 2
        paths = {item["relative_path"] for item in manifest["inventory"]}
        assert paths == {"file1.txt", "sub/file2.txt"}

    def test_missing_media_root_fallback(self) -> None:
        """When MEDIA_ROOT is empty string, returns missing_media_root status."""

        class FakeSettings:
            MEDIA_ROOT = ""

        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="staging",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._load_storage_helpers",
                side_effect=ModuleNotFoundError(
                    "No module named 'quickscale_modules_storage'",
                    name="quickscale_modules_storage",
                ),
            ),
            patch(f"{_SIDE}.settings", FakeSettings()),
        ):
            manifest = _build_media_sync_manifest(captured_at=_FAKE_NOW)

        assert manifest["status"] == "missing_media_root"
        assert manifest["inventory"] == []

    def test_media_root_does_not_exist(self, tmp_path: Path) -> None:
        """When MEDIA_ROOT path does not exist, returns missing_local_root."""

        class FakeSettings:
            MEDIA_ROOT = str(tmp_path / "nonexistent")

        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="staging",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._load_storage_helpers",
                side_effect=ModuleNotFoundError(
                    "No module named 'quickscale_modules_storage'",
                    name="quickscale_modules_storage",
                ),
            ),
            patch(f"{_SIDE}.settings", FakeSettings()),
        ):
            manifest = _build_media_sync_manifest(captured_at=_FAKE_NOW)

        assert manifest["status"] == "missing_local_root"
        assert manifest["inventory"] == []

    def test_media_root_not_a_directory(self, tmp_path: Path) -> None:
        """When MEDIA_ROOT is a file, returns invalid_local_root."""
        media_file = tmp_path / "not_a_dir.txt"
        media_file.write_text("data")

        class FakeSettings:
            MEDIA_ROOT = str(media_file)

        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="staging",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._load_storage_helpers",
                side_effect=ModuleNotFoundError(
                    "No module named 'quickscale_modules_storage'",
                    name="quickscale_modules_storage",
                ),
            ),
            patch(f"{_SIDE}.settings", FakeSettings()),
        ):
            manifest = _build_media_sync_manifest(captured_at=_FAKE_NOW)

        assert manifest["status"] == "invalid_local_root"
        assert manifest["inventory"] == []

    def test_local_storage_with_empty_media(self, tmp_path: Path) -> None:
        """Empty media directory returns ready status with empty inventory."""
        media_dir = tmp_path / "media"
        media_dir.mkdir()

        class FakeSettings:
            MEDIA_ROOT = str(media_dir)

        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="staging",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._load_storage_helpers",
                side_effect=ModuleNotFoundError(
                    "No module named 'quickscale_modules_storage'",
                    name="quickscale_modules_storage",
                ),
            ),
            patch(f"{_SIDE}.settings", FakeSettings()),
        ):
            manifest = _build_media_sync_manifest(captured_at=_FAKE_NOW)

        assert manifest["status"] == "ready"
        assert manifest["storage"]["backend"] == "local"
        assert manifest["inventory"] == []


# ---------------------------------------------------------------------------
# _persist_snapshot_sidecar_payload — basic success
# ---------------------------------------------------------------------------


class TestPersistSnapshotSidecarPayload:
    def test_persist_basic_success(self, tmp_path: Path) -> None:
        """Writes payload, builds descriptor, saves snapshot, returns descriptor."""
        snapshot = _make_snapshot(local_root_path=str(tmp_path))
        payload = {"status": "ready", "data": "test"}

        # _load_active_policy_snapshot is a lazy import (inside function body)
        # save_snapshot is a module-level import in _sidecar.py
        with (
            patch(
                "quickscale_core.dr_engine._policy._load_active_policy_snapshot"
            ) as mock_load,
            patch(
                f"{_SIDE}.save_snapshot",
            ) as mock_save,
        ):
            mock_load.return_value = SimpleNamespace(target_mode="local")
            descriptor = _persist_snapshot_sidecar_payload(
                snapshot,
                filename="test-manifest.json",
                kind="test_kind",
                payload=payload,
            )

        # Verify the sidecar file was written
        sidecar_path = tmp_path / "test-manifest.json"
        assert sidecar_path.exists()
        written = json.loads(sidecar_path.read_text())
        assert written == payload

        # Verify descriptor was built and saved
        assert descriptor["kind"] == "test_kind"
        assert descriptor["status"] == "ready"
        assert descriptor["relative_path"] == "test-manifest.json"
        assert "size_bytes" in descriptor
        assert "checksum_sha256" in descriptor
        assert descriptor["metadata"]["manifest_status"] == "ready"

        # Verify snapshot was saved
        mock_save.assert_called_once()
        assert snapshot.child_descriptors_json is not None
        assert "test-manifest.json" in snapshot.child_descriptors_json["sidecars"]

    def test_persist_with_existing_sidecars(self, tmp_path: Path) -> None:
        """Appends new sidecar descriptor to existing sidecars dict."""
        snapshot = _make_snapshot(
            local_root_path=str(tmp_path),
            child_descriptors_json={
                "sidecars": {"existing.json": {"status": "ready"}},
            },
        )
        payload = {"status": "ready"}

        with (
            patch(
                "quickscale_core.dr_engine._policy._load_active_policy_snapshot"
            ) as mock_load,
            patch(
                f"{_SIDE}.save_snapshot",
            ),
        ):
            mock_load.return_value = SimpleNamespace(target_mode="local")
            _persist_snapshot_sidecar_payload(
                snapshot,
                filename="new.json",
                kind="new",
                payload=payload,
            )

        assert "existing.json" in snapshot.child_descriptors_json["sidecars"]
        assert "new.json" in snapshot.child_descriptors_json["sidecars"]

    def test_persist_preserves_existing_remote_key(self, tmp_path: Path) -> None:
        """Existing sidecar remote_key is preserved in the new descriptor."""
        snapshot = _make_snapshot(
            local_root_path=str(tmp_path),
            child_descriptors_json={
                "sidecars": {
                    "re-upload.json": {
                        "status": "ready",
                        "remote_key": "s3://existing-key",
                    },
                },
            },
        )
        payload = {"status": "ready"}

        with (
            patch(
                "quickscale_core.dr_engine._policy._load_active_policy_snapshot"
            ) as mock_load,
            patch(
                f"{_SIDE}.save_snapshot",
            ),
        ):
            mock_load.return_value = SimpleNamespace(target_mode="local")
            descriptor = _persist_snapshot_sidecar_payload(
                snapshot,
                filename="re-upload.json",
                kind="sidecar",
                payload=payload,
            )

        assert descriptor["remote_key"] == "s3://existing-key"

    def test_persist_with_remote_upload(self, tmp_path: Path) -> None:
        """When snapshot has remote_root_key and policy is private_remote,
        upload is attempted and remote_key is recorded."""
        snapshot = _make_snapshot(
            local_root_path=str(tmp_path),
            remote_root_key="snapshots/snap1",
        )
        payload = {"status": "ready"}

        with (
            patch(
                "quickscale_core.dr_engine._policy._load_active_policy_snapshot"
            ) as mock_load,
            patch(
                f"{_SIDE}.save_snapshot",
            ),
            patch(
                "quickscale_core.dr_engine._remote._upload_snapshot_child_to_private_remote",
                return_value="s3://new-remote-key",
            ),
        ):
            mock_load.return_value = SimpleNamespace(target_mode="private_remote")
            descriptor = _persist_snapshot_sidecar_payload(
                snapshot,
                filename="remote.json",
                kind="sidecar",
                payload=payload,
                policy=SimpleNamespace(target_mode="private_remote"),
            )

        assert descriptor["remote_key"] == "s3://new-remote-key"
        assert descriptor["status"] == "ready"

    def test_persist_upload_backup_error(self, tmp_path: Path) -> None:
        """BackupError during upload sets descriptor status to 'failed' and re-raises."""
        snapshot = _make_snapshot(
            local_root_path=str(tmp_path),
            remote_root_key="snapshots/snap1",
        )
        payload = {"status": "ready"}

        with (
            patch(
                "quickscale_core.dr_engine._policy._load_active_policy_snapshot"
            ) as mock_load,
            patch(
                f"{_SIDE}.save_snapshot",
            ),
            patch(
                "quickscale_core.dr_engine._remote._upload_snapshot_child_to_private_remote",
                side_effect=BackupError("upload failed"),
            ),
        ):
            mock_load.return_value = SimpleNamespace(target_mode="private_remote")
            with pytest.raises(BackupError, match="upload failed"):
                _persist_snapshot_sidecar_payload(
                    snapshot,
                    filename="fail.json",
                    kind="sidecar",
                    payload=payload,
                    policy=SimpleNamespace(target_mode="private_remote"),
                )

        # Descriptor should be written with failed status before re-raise
        assert snapshot.child_descriptors_json is not None
        desc = snapshot.child_descriptors_json["sidecars"]["fail.json"]
        assert desc["status"] == "failed"
        assert "upload failed" in desc["error"]

    def test_persist_upload_generic_exception(self, tmp_path: Path) -> None:
        """Non-BackupError exception during upload wraps in BackupError."""
        snapshot = _make_snapshot(
            local_root_path=str(tmp_path),
            remote_root_key="snapshots/snap1",
        )
        payload = {"status": "ready"}

        with (
            patch(
                "quickscale_core.dr_engine._policy._load_active_policy_snapshot"
            ) as mock_load,
            patch(
                f"{_SIDE}.save_snapshot",
            ),
            patch(
                "quickscale_core.dr_engine._remote._upload_snapshot_child_to_private_remote",
                side_effect=ValueError("unexpected"),
            ),
        ):
            mock_load.return_value = SimpleNamespace(target_mode="private_remote")
            with pytest.raises(BackupError, match="Private remote upload failed"):
                _persist_snapshot_sidecar_payload(
                    snapshot,
                    filename="gen-exc.json",
                    kind="sidecar",
                    payload=payload,
                    policy=SimpleNamespace(target_mode="private_remote"),
                )

        # Descriptor should be marked failed before re-raise
        desc = snapshot.child_descriptors_json["sidecars"]["gen-exc.json"]
        assert desc["status"] == "failed"


# ---------------------------------------------------------------------------
# _capture_snapshot_sidecars — basic coverage
# ---------------------------------------------------------------------------


class TestCaptureSnapshotSidecars:
    def test_basic_capture_success(self, tmp_path: Path) -> None:
        """Captures all four sidecars successfully with local target_mode."""
        snapshot_root = tmp_path / "snap_root"
        snapshot_root.mkdir(parents=True)

        snapshot = _make_snapshot(local_root_path=str(snapshot_root))
        policy = SimpleNamespace(target_mode="local")

        class FakeSettings:
            MEDIA_ROOT = ""

        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="test",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._load_storage_helpers",
                side_effect=ModuleNotFoundError(
                    "No module named 'quickscale_modules_storage'",
                    name="quickscale_modules_storage",
                ),
            ),
            patch(f"{_SIDE}.settings", FakeSettings()),
            patch(
                "quickscale_core.dr_engine._metadata._build_release_metadata",
                return_value={"manifest_version": 1, "status": "ready"},
            ),
            patch(f"{_PRIMS}._compute_sha256", return_value="abc"),
        ):
            descriptors, failures = _capture_snapshot_sidecars(
                snapshot=snapshot,
                policy=policy,
                captured_at=_FAKE_NOW,
                remote_uploader=None,
            )

        assert failures == []
        assert "sidecars" in descriptors
        sidecar_keys = set(descriptors["sidecars"].keys())
        expected_keys = {
            "media-sync-manifest.json",
            "env-var-manifest.json",
            "release-metadata.json",
            "promotion-verification.json",
        }
        assert sidecar_keys == expected_keys

        # Verify each sidecar file was actually written to disk
        for key in expected_keys:
            assert (snapshot_root / key).exists(), f"Missing sidecar: {key}"

    def test_capture_preserves_existing_verification_reports(
        self, tmp_path: Path
    ) -> None:
        """Recapture keeps recorded verification reports instead of resetting."""
        snapshot_root = tmp_path / "snap_root"
        snapshot_root.mkdir(parents=True)
        existing_payload = {
            "reports": [{"route": "kept"}],
            "status": "ready",
            "notes": "keep me",
        }
        (snapshot_root / "promotion-verification.json").write_text(
            json.dumps(existing_payload)
        )
        snapshot = _make_snapshot(local_root_path=str(snapshot_root))
        policy = SimpleNamespace(target_mode="local")

        class FakeSettings:
            MEDIA_ROOT = ""

        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="test",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._load_storage_helpers",
                side_effect=ModuleNotFoundError(
                    "No module named 'quickscale_modules_storage'",
                    name="quickscale_modules_storage",
                ),
            ),
            patch(f"{_SIDE}.settings", FakeSettings()),
            patch(
                "quickscale_core.dr_engine._metadata._build_release_metadata",
                return_value={"manifest_version": 1, "status": "ready"},
            ),
            patch(f"{_PRIMS}._compute_sha256", return_value="abc"),
        ):
            _, failures = _capture_snapshot_sidecars(
                snapshot=snapshot,
                policy=policy,
                captured_at=_FAKE_NOW,
                remote_uploader=None,
            )

        assert failures == []
        preserved = json.loads(
            (snapshot_root / "promotion-verification.json").read_text()
        )
        assert preserved["reports"] == [{"route": "kept"}]
        assert preserved["notes"] == "keep me"

    def _run_capture(
        self, snapshot: SimpleNamespace, policy: object = None
    ) -> tuple[dict, list[str]]:
        policy = policy or SimpleNamespace(target_mode="local")

        class FakeSettings:
            MEDIA_ROOT = ""

        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="test",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._load_storage_helpers",
                side_effect=ModuleNotFoundError(
                    "No module named 'quickscale_modules_storage'",
                    name="quickscale_modules_storage",
                ),
            ),
            patch(f"{_SIDE}.settings", FakeSettings()),
            patch(
                "quickscale_core.dr_engine._metadata._build_release_metadata",
                return_value={"manifest_version": 1, "status": "ready"},
            ),
            patch(f"{_PRIMS}._compute_sha256", return_value="abc"),
        ):
            return _capture_snapshot_sidecars(
                snapshot=snapshot,
                policy=policy,
                captured_at=_FAKE_NOW,
                remote_uploader=None,
            )

    def test_capture_refuses_remote_only_verification_and_retains_key(
        self, tmp_path: Path
    ) -> None:
        """A remote-only report refuses recapture without losing its key."""
        snapshot_root = tmp_path / "snap_root"
        snapshot_root.mkdir(parents=True)
        snapshot = _make_snapshot(
            local_root_path=str(snapshot_root),
            child_descriptors_json={
                "sidecars": {
                    "promotion-verification.json": {
                        "status": "ready",
                        "remote_key": "snapshots/snap/remote.json",
                    }
                }
            },
        )

        descriptors, failures = self._run_capture(snapshot)

        assert any(
            "promotion-verification.json" in failure
            and "private-remote copy is recorded" in failure
            for failure in failures
        )
        descriptor = descriptors["sidecars"]["promotion-verification.json"]
        assert descriptor["status"] == "failed"
        assert descriptor["remote_key"] == "snapshots/snap/remote.json"
        assert not (snapshot_root / "promotion-verification.json").exists()

    def test_capture_missing_recorded_generation_refuses_on_repeated_resume(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A missing recorded generation stays refused until the local copy returns."""
        snapshot_root = tmp_path / "snap_root"
        snapshot_root.mkdir(parents=True)
        recorded_descriptor = {
            "status": "ready",
            "checksum_sha256": "recorded-checksum",
        }
        snapshot = _make_snapshot(
            local_root_path=str(snapshot_root),
            snapshot_id="snap-1",
            child_descriptors_json={
                "sidecars": {"promotion-verification.json": dict(recorded_descriptor)}
            },
        )
        catalog: dict[str, object] = {
            "sidecars": {"promotion-verification.json": dict(recorded_descriptor)}
        }
        monkeypatch.setattr(
            "quickscale_core.dr_engine._state.get_backup_snapshot",
            lambda snapshot_id: SimpleNamespace(child_descriptors_json=catalog),
        )

        descriptors, failures = self._run_capture(snapshot)

        first = descriptors["sidecars"]["promotion-verification.json"]
        assert any("recorded local generation" in failure for failure in failures)
        assert first["status"] == "failed"
        assert first.get("checksum_sha256") == "recorded-checksum"
        assert not (snapshot_root / "promotion-verification.json").exists()

        catalog = {"sidecars": {"promotion-verification.json": dict(first)}}
        resumed = _make_snapshot(
            local_root_path=str(snapshot_root),
            snapshot_id="snap-1",
            child_descriptors_json={
                "sidecars": {"promotion-verification.json": dict(first)}
            },
        )
        descriptors, failures = self._run_capture(resumed)

        second = descriptors["sidecars"]["promotion-verification.json"]
        assert any("recorded local generation" in failure for failure in failures)
        assert second["status"] == "failed"
        assert second.get("checksum_sha256") == "recorded-checksum"
        assert not (snapshot_root / "promotion-verification.json").exists()

    def test_capture_unreadable_verification_retains_bytes_and_key(
        self, tmp_path: Path
    ) -> None:
        """Unreadable verification evidence survives recapture with its key."""
        snapshot_root = tmp_path / "snap_root"
        snapshot_root.mkdir(parents=True)
        report_path = snapshot_root / "promotion-verification.json"
        corrupt_bytes = b"unl\xe9adable\n"
        report_path.write_bytes(corrupt_bytes)
        snapshot = _make_snapshot(
            local_root_path=str(snapshot_root),
            child_descriptors_json={
                "sidecars": {
                    "promotion-verification.json": {
                        "status": "ready",
                        "remote_key": "snapshots/snap/remote.json",
                    }
                }
            },
        )

        descriptors, failures = self._run_capture(snapshot)

        assert any(
            "promotion-verification.json" in failure
            and "Unable to read snapshot sidecar" in failure
            for failure in failures
        )
        descriptor = descriptors["sidecars"]["promotion-verification.json"]
        assert descriptor["status"] == "failed"
        assert descriptor["remote_key"] == "snapshots/snap/remote.json"
        assert report_path.read_bytes() == corrupt_bytes

    def test_capture_classification_raise_retains_baseline_key_and_checksum(
        self, tmp_path: Path
    ) -> None:
        """A classification raise commits a failed descriptor with its baseline."""
        snapshot_root = tmp_path / "snap_root"
        snapshot_root.mkdir(parents=True)
        report_path = snapshot_root / "promotion-verification.json"
        original_bytes = b'{"reports": [{"route": "kept"}]}\n'
        report_path.write_bytes(original_bytes)
        recorded_descriptor = {
            "status": "ready",
            "remote_key": "snapshots/snap/remote.json",
            "checksum_sha256": "recorded-checksum",
        }
        snapshot = _make_snapshot(
            local_root_path=str(snapshot_root),
            child_descriptors_json={
                "sidecars": {"promotion-verification.json": dict(recorded_descriptor)}
            },
        )
        saved_documents: list[dict] = []

        def recording_save(
            snapshot_arg: SimpleNamespace,
            update_fields: list[str] | None = None,
        ) -> None:
            saved_documents.append(copy.deepcopy(snapshot_arg.child_descriptors_json))

        # The loader raises instead of returning a classified error, as the
        # JSON decoder does for an integer over the digit limit. Injecting
        # the raise keeps the control independent of that ambient limit.
        classification_raise = ValueError(
            "Exceeds the limit (4300 digits) for integer string conversion"
        )

        def failing_verification_load(
            snapshot_arg: SimpleNamespace, filename: str
        ) -> dict:
            if filename == "promotion-verification.json":
                raise classification_raise
            return _load_snapshot_sidecar_payload(snapshot_arg, filename)

        with patch(
            f"{_SIDE}._load_snapshot_sidecar_payload",
            side_effect=failing_verification_load,
        ):
            descriptors, failures = self._run_capture(snapshot)

        assert snapshot._capture_verification_baseline == recorded_descriptor
        with (
            patch(
                "quickscale_core.dr_engine.persistence.save_snapshot",
                side_effect=recording_save,
            ),
            patch(
                "quickscale_core.dr_engine._state._persist_snapshot_metadata_on_artifact"
            ),
        ):
            _publication._commit_capture_outcome(
                _make_artifact(),
                snapshot,
                descriptors,
                snapshot._capture_verification_baseline,
                failures,
                "",
            )

        assert any("promotion-verification.json" in failure for failure in failures)
        assert snapshot.status == "failed"
        assert len(saved_documents) == 1
        saved_descriptor = saved_documents[0]["sidecars"]["promotion-verification.json"]
        assert saved_descriptor["status"] == "failed"
        assert saved_descriptor["remote_key"] == "snapshots/snap/remote.json"
        assert saved_descriptor["checksum_sha256"] == "recorded-checksum"
        assert report_path.read_bytes() == original_bytes

    def test_capture_refuses_malformed_reports_evidence(self, tmp_path: Path) -> None:
        """A non-list reports field refuses recapture and keeps its bytes."""
        snapshot_root = tmp_path / "snap_root"
        snapshot_root.mkdir(parents=True)
        report_path = snapshot_root / "promotion-verification.json"
        original_bytes = b'{"reports": "not-a-list"}\n'
        report_path.write_bytes(original_bytes)
        snapshot = _make_snapshot(local_root_path=str(snapshot_root))

        descriptors, failures = self._run_capture(snapshot)

        assert any(
            "promotion-verification.json" in failure and "malformed" in failure
            for failure in failures
        )
        assert descriptors["sidecars"]["promotion-verification.json"]["status"] == (
            "failed"
        )
        assert report_path.read_bytes() == original_bytes

    def test_capture_records_baseline_read_under_lock(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The baseline is the catalog generation read through the port under the lock."""
        snapshot_root = tmp_path / "snap_root"
        snapshot_root.mkdir(parents=True)
        (snapshot_root / "promotion-verification.json").write_text(
            json.dumps({"reports": [{"route": "kept"}], "status": "ready"})
        )
        refreshed_descriptor = {
            "status": "failed",
            "checksum_sha256": "committed-before-capture",
            "error": "upload failed",
        }
        snapshot = _make_snapshot(
            local_root_path=str(snapshot_root),
            snapshot_id="snap-1",
            child_descriptors_json={
                "sidecars": {
                    "promotion-verification.json": {
                        "status": "ready",
                        "checksum_sha256": "stale",
                    }
                }
            },
        )
        monkeypatch.setattr(
            "quickscale_core.dr_engine._state.get_backup_snapshot",
            lambda snapshot_id: SimpleNamespace(
                child_descriptors_json={
                    "sidecars": {
                        "promotion-verification.json": dict(refreshed_descriptor)
                    }
                }
            ),
        )

        self._run_capture(snapshot)

        assert snapshot._capture_verification_baseline == refreshed_descriptor

    def test_capture_failed_upload_retains_baseline_remote_key(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A failed re-upload keeps the locked generation's remote key."""
        snapshot_root = tmp_path / "snap_root"
        snapshot_root.mkdir(parents=True)
        (snapshot_root / "promotion-verification.json").write_text(
            json.dumps({"reports": [{"route": "kept"}], "status": "ready"})
        )
        baseline_descriptor = {
            "status": "ready",
            "checksum_sha256": "rival-checksum",
            "remote_key": "snapshots/snap/rival.json",
        }
        snapshot = _make_snapshot(
            local_root_path=str(snapshot_root),
            snapshot_id="snap-1",
            remote_root_key="snapshots/snap",
            child_descriptors_json={"sidecars": {}},
        )
        monkeypatch.setattr(
            "quickscale_core.dr_engine._state.get_backup_snapshot",
            lambda snapshot_id: SimpleNamespace(
                child_descriptors_json={
                    "sidecars": {
                        "promotion-verification.json": dict(baseline_descriptor)
                    }
                }
            ),
        )
        policy = SimpleNamespace(target_mode="private_remote")

        class FakeSettings:
            MEDIA_ROOT = ""

        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="test",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._load_storage_helpers",
                side_effect=ModuleNotFoundError(
                    "No module named 'quickscale_modules_storage'",
                    name="quickscale_modules_storage",
                ),
            ),
            patch(f"{_SIDE}.settings", FakeSettings()),
            patch(
                "quickscale_core.dr_engine._metadata._build_release_metadata",
                return_value={"manifest_version": 1, "status": "ready"},
            ),
            patch(f"{_PRIMS}._compute_sha256", return_value="abc"),
            patch(
                "quickscale_core.dr_engine._remote._upload_snapshot_child_to_private_remote",
                side_effect=BackupError("upload failed"),
            ),
        ):
            descriptors, failures = _capture_snapshot_sidecars(
                snapshot=snapshot,
                policy=policy,  # type: ignore[arg-type]
                captured_at=_FAKE_NOW,
                remote_uploader=None,
            )

        assert any("promotion-verification.json" in failure for failure in failures)
        descriptor = descriptors["sidecars"]["promotion-verification.json"]
        assert descriptor["status"] == "failed"
        assert descriptor["remote_key"] == "snapshots/snap/rival.json"

    def test_capture_lock_failure_joins_sidecar_failure_path(
        self, tmp_path: Path
    ) -> None:
        """A lock-acquisition failure records a failed sidecar, keeping bytes."""
        snapshot_root = tmp_path / "snap_root"
        snapshot_root.mkdir(parents=True)
        report_path = snapshot_root / "promotion-verification.json"
        original_bytes = b'{"reports": [{"route": "kept"}]}\n'
        report_path.write_bytes(original_bytes)
        snapshot = _make_snapshot(local_root_path=str(snapshot_root))
        real_open = os.open

        def failing_lock_open(path: object, *args: object, **kwargs: object) -> int:
            if ".lock" in str(path):
                raise OSError(28, "No space left on device")
            return real_open(path, *args, **kwargs)  # type: ignore[arg-type]

        with patch.object(os, "open", failing_lock_open):
            descriptors, failures = self._run_capture(snapshot)

        assert any(
            "promotion-verification.json" in failure
            and "No space left on device" in failure
            for failure in failures
        )
        assert descriptors["sidecars"]["promotion-verification.json"]["status"] == (
            "failed"
        )
        assert report_path.read_bytes() == original_bytes

    def test_capture_publish_failure_keeps_existing_verification_file(
        self, tmp_path: Path
    ) -> None:
        """A failed publish during recapture never deletes the prior report."""
        from quickscale_core.dr_engine._primitives import (
            _write_json_file as _real_write_json_file,
        )

        snapshot_root = tmp_path / "snap_root"
        snapshot_root.mkdir(parents=True)
        report_path = snapshot_root / "promotion-verification.json"
        original_bytes = b'{"reports": [{"route": "kept"}]}\n'
        report_path.write_bytes(original_bytes)
        snapshot = _make_snapshot(local_root_path=str(snapshot_root))
        policy = SimpleNamespace(target_mode="local")

        class FakeSettings:
            MEDIA_ROOT = ""

        def failing_verification_write(path: Path, payload: dict) -> None:
            if path.name == "promotion-verification.json":
                raise OSError("disk full")
            _real_write_json_file(path, payload)

        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="test",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._load_storage_helpers",
                side_effect=ModuleNotFoundError(
                    "No module named 'quickscale_modules_storage'",
                    name="quickscale_modules_storage",
                ),
            ),
            patch(f"{_SIDE}.settings", FakeSettings()),
            patch(
                "quickscale_core.dr_engine._metadata._build_release_metadata",
                return_value={"manifest_version": 1, "status": "ready"},
            ),
            patch(f"{_PRIMS}._compute_sha256", return_value="abc"),
            patch(
                f"{_PRIMS}._write_json_file",
                side_effect=failing_verification_write,
            ),
        ):
            _, failures = _capture_snapshot_sidecars(
                snapshot=snapshot,
                policy=policy,
                captured_at=_FAKE_NOW,
                remote_uploader=None,
            )

        assert any("promotion-verification.json" in failure for failure in failures)
        assert report_path.read_bytes() == original_bytes


# ---------------------------------------------------------------------------
# _build_media_sync_manifest — storage helper exception
# ---------------------------------------------------------------------------


class TestBuildMediaSyncManifestExceptions:
    def test_generic_exception_from_storage_helpers(self) -> None:
        """A generic Exception (non-ModuleNotFound) returns unsupported status."""
        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="staging",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._load_storage_helpers",
                side_effect=Exception("unexpected error"),
            ),
            patch(f"{_SIDE}.settings", type("Fake", (), {})()),
        ):
            manifest = _build_media_sync_manifest(captured_at=_FAKE_NOW)

        assert manifest["status"] == "unsupported"
        assert "unexpected error" in manifest["reason"]


class TestCaptureSnapshotSidecarsPrivateRemote:
    def test_private_remote_upload_failure(self, tmp_path: Path) -> None:
        """When target_mode is private_remote and upload fails, the failure is
        recorded and the descriptor status is set to 'failed'."""
        snapshot_root = tmp_path / "snap_root"
        snapshot_root.mkdir(parents=True)

        snapshot = _make_snapshot(
            local_root_path=str(snapshot_root),
            remote_root_key="snapshots/snap1",
        )
        policy = SimpleNamespace(target_mode="private_remote")

        with (
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="myproj",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="test",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._load_storage_helpers",
                side_effect=ModuleNotFoundError(
                    "No module named 'quickscale_modules_storage'",
                    name="quickscale_modules_storage",
                ),
            ),
            patch(f"{_SIDE}.settings", type("FakeSettings", (), {"MEDIA_ROOT": ""})()),
            patch(
                "quickscale_core.dr_engine._metadata._build_release_metadata",
                return_value={"manifest_version": 1, "status": "ready"},
            ),
            patch(f"{_PRIMS}._compute_sha256", return_value="abc"),
            patch(
                "quickscale_core.dr_engine._remote._upload_snapshot_child_to_private_remote",
                side_effect=BackupError("upload failed"),
            ),
        ):
            descriptors, failures = _capture_snapshot_sidecars(
                snapshot=snapshot,
                policy=policy,
                captured_at=_FAKE_NOW,
                remote_uploader=None,
            )

        assert len(failures) > 0
        assert any("upload failed" in f for f in failures)
        sidecars = descriptors["sidecars"]
        for name, desc in sidecars.items():
            if desc["status"] == "failed":
                assert "upload failed" in desc.get("error", "")


# ---------------------------------------------------------------------------
# _upload_to_private_remote — delegation path
# ---------------------------------------------------------------------------


class TestUploadToPrivateRemote:
    def test_delegates_to_core_upload(self, tmp_path: Path) -> None:
        """_upload_to_private_remote delegates to orchestration._upload_to_private_remote."""
        local_path = tmp_path / "test.txt"
        local_path.write_text("data")
        policy = SimpleNamespace(target_mode="private_remote")

        with patch(
            "quickscale_core.dr_engine._remote._upload_to_private_remote",
            return_value="s3://bucket/key",
        ):
            result = _upload_to_private_remote(local_path, policy)

        assert result == "s3://bucket/key"


class TestRecordMediaCaptureDescriptor:
    def test_partial_upload_retains_successful_remote_keys(
        self, tmp_path: Path
    ) -> None:
        from quickscale_core.dr_engine._sidecar import (
            _record_media_capture_descriptor,
        )

        snapshot_root = tmp_path / "snapshot"
        media_root = snapshot_root / "media"
        media_root.mkdir(parents=True)
        (media_root / "a.png").write_bytes(b"a")
        (media_root / "b.png").write_bytes(b"b")
        payload = {
            "capture": {
                "status": "captured",
                "relative_root": "media",
                "file_count": 2,
                "total_bytes": 2,
            },
            "inventory": [
                {"snapshot_relative_path": "media/a.png"},
                {"snapshot_relative_path": "media/b.png"},
            ],
        }
        uploader = MagicMock(side_effect=["remote/a.png", BackupError("offline")])
        failures: list[str] = []

        from quickscale_core.dr_engine.primitives import BackupPolicySnapshot

        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode="private_remote",
            local_directory=".quickscale/backups",
            remote_bucket_name="bucket",
            remote_prefix="backups/private",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="ACCESS",
            remote_secret_access_key_env_var="SECRET",
            automation_enabled=False,
            schedule="",
        )
        descriptor = _record_media_capture_descriptor(
            snapshot_root=snapshot_root,
            snapshot_remote_root="snapshots/snap-1",
            payload=payload,
            policy=policy,
            uploader=uploader,
            failures=failures,
        )

        assert descriptor["status"] == "failed"
        assert descriptor["remote_keys"] == ["remote/a.png"]
        assert failures == ["media/b.png: offline"]
