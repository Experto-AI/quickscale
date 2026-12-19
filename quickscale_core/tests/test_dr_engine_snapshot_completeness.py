"""Pure-mock tests for snapshot completeness classification and retention replay.

Snapshots are ``SimpleNamespace`` rows over real files under ``tmp_path``;
no database or storage backend is involved (mirrors the orchestration
suite's mock builders).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import quickscale_core.dr_engine._completeness as _completeness_module
import quickscale_core.dr_engine._prune as _prune_module

_VERIFICATION_FILENAME = "promotion-verification.json"


def _complete_snapshot(
    tmp_path: Path,
    *,
    snapshot_id: str = "snap-a",
    pk: int = 1,
) -> SimpleNamespace:
    """Build one complete snapshot whose dump and sidecars are local files."""
    root = tmp_path / snapshot_id
    (root / "database").mkdir(parents=True)
    dump_path = root / "database" / "dump.dump"
    dump_path.write_bytes(b"dump-bytes")
    artifact = SimpleNamespace(
        pk=pk + 100,
        status="ready",
        local_path=str(dump_path),
        remote_key="",
        checksum_sha256=hashlib.sha256(dump_path.read_bytes()).hexdigest(),
        size_bytes=dump_path.stat().st_size,
        backup_format="pg_dump_custom",
        metadata_json={
            "manifest_version": 2,
            "migration_hashes": {"app": {"0001_initial.py": "digest"}},
            "project_migration_hashes": {},
        },
        filename="dump.dump",
    )
    payloads: dict[str, dict[str, Any]] = {
        "media-sync-manifest.json": {
            "status": "ready",
            "manifest_version": 2,
            "project_slug": "demo",
            "source_environment": "local",
            "capture": {"status": "empty", "file_count": 0},
            "inventory": [],
        },
        "env-var-manifest.json": {
            "status": "ready",
            "project_slug": "demo",
            "source_environment": "local",
        },
        "release-metadata.json": {
            "status": "ready",
            "project_slug": "demo",
            "source_environment": "local",
        },
        _VERIFICATION_FILENAME: {
            "status": "reserved",
            "project_slug": "demo",
            "source_environment": "local",
            "reports": [],
        },
    }
    descriptors: dict[str, dict[str, Any]] = {}
    for filename, payload in payloads.items():
        (root / filename).write_text(json.dumps(payload), encoding="utf-8")
        descriptors[filename] = {
            "kind": "sidecar",
            "status": "ready",
            "local_path": str(root / filename),
            "remote_key": "",
            "metadata": {"manifest_status": str(payload["status"])},
        }
    return SimpleNamespace(
        pk=pk,
        snapshot_id=snapshot_id,
        status="ready",
        source_environment="local",
        local_root_path=str(root),
        authoritative_dump=artifact,
        authoritative_dump_id=artifact.pk,
        child_descriptors_json={
            "database": {"status": "ready", "remote_key": ""},
            "sidecars": descriptors,
        },
    )


def _verification_descriptor(snapshot: SimpleNamespace) -> dict[str, Any]:
    return snapshot.child_descriptors_json["sidecars"][_VERIFICATION_FILENAME]  # type: ignore[no-any-return]


def _make_verification_remote_only(snapshot: SimpleNamespace) -> Path:
    """Detach B's verification sidecar locally and record a remote key instead."""
    path = Path(snapshot.local_root_path) / _VERIFICATION_FILENAME
    path.unlink()
    _verification_descriptor(snapshot)["remote_key"] = "ops/promotion-verification.json"
    return path


def _captured_media_snapshot(tmp_path: Path) -> SimpleNamespace:
    """Build a complete snapshot whose one captured media object is remote-only."""
    snapshot = _complete_snapshot(tmp_path)
    payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["capture"] = {"status": "captured", "file_count": 1}
    payload["inventory"] = [
        {
            "relative_path": "hello.txt",
            "snapshot_relative_path": "media/hello.txt",
            "snapshot_size_bytes": len(b"media-bytes"),
            "snapshot_checksum_sha256": hashlib.sha256(b"media-bytes").hexdigest(),
        }
    ]
    payload_path.write_text(json.dumps(payload), encoding="utf-8")
    snapshot.child_descriptors_json["media"] = {
        "status": "ready",
        "remote_keys": ["ops/media/hello.txt"],
        "metadata": {"capture_status": "captured", "file_count": 1},
    }
    return snapshot


def _two_file_media_snapshot(tmp_path: Path) -> SimpleNamespace:
    """Build a snapshot capturing hello.txt and other.txt, both remote-only."""
    snapshot = _complete_snapshot(tmp_path)
    payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["capture"] = {"status": "captured", "file_count": 2}
    payload["inventory"] = [
        {
            "relative_path": "hello.txt",
            "snapshot_relative_path": "media/hello.txt",
            "snapshot_size_bytes": len(b"hello-bytes"),
            "snapshot_checksum_sha256": hashlib.sha256(b"hello-bytes").hexdigest(),
        },
        {
            "relative_path": "other.txt",
            "snapshot_relative_path": "media/other.txt",
            "snapshot_size_bytes": len(b"other-bytes"),
            "snapshot_checksum_sha256": hashlib.sha256(b"other-bytes").hexdigest(),
        },
    ]
    payload_path.write_text(json.dumps(payload), encoding="utf-8")
    snapshot.child_descriptors_json["media"] = {
        "status": "ready",
        "remote_keys": ["ops/media/hello.txt", "ops/media/other.txt"],
        "metadata": {"capture_status": "captured", "file_count": 2},
    }
    return snapshot


class TestSnapshotCompletenessClassifier:
    """Tri-state classification over mock snapshots backed by real files."""

    def test_complete_snapshot_classifies_complete(self, tmp_path: Path) -> None:
        snapshot = _complete_snapshot(tmp_path)

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "complete"
        assert result.issues == ()
        assert result.unknowns == ()

    def test_missing_verification_file_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _complete_snapshot(tmp_path)
        (Path(snapshot.local_root_path) / _VERIFICATION_FILENAME).unlink()

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any(_VERIFICATION_FILENAME in issue for issue in result.issues)

    def test_failed_verification_descriptor_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _complete_snapshot(tmp_path)
        _verification_descriptor(snapshot)["status"] = "failed"

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any(_VERIFICATION_FILENAME in issue for issue in result.issues)

    def test_malformed_verification_reports_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _complete_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / _VERIFICATION_FILENAME
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        payload["reports"] = "not-a-list"
        payload_path.write_text(json.dumps(payload), encoding="utf-8")

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("malformed 'reports'" in issue for issue in result.issues)

    def test_snapshot_without_dump_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _complete_snapshot(tmp_path)
        snapshot.authoritative_dump = None

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert "authoritative database dump is missing" in result.issues

    def test_remote_only_verification_is_unknown_without_reader(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        _make_verification_remote_only(snapshot)

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "unknown"
        assert any(_VERIFICATION_FILENAME in item for item in result.unknowns)

    def test_remote_only_verification_is_unknown_when_reader_fails(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        _make_verification_remote_only(snapshot)

        def failing_reader(key: str) -> None:
            raise RuntimeError("object storage offline")

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=failing_reader
        )

        assert result.status == "unknown"

    def test_remote_only_verification_is_complete_when_reader_returns_payload(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        _make_verification_remote_only(snapshot)
        payload = {
            "status": "reserved",
            "project_slug": "demo",
            "source_environment": "local",
            "reports": [],
        }

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=lambda key: payload
        )

        assert result.status == "complete"

    def test_all_remote_only_sidecars_are_unknown_without_reader(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        for filename, descriptor in snapshot.child_descriptors_json["sidecars"].items():
            (Path(snapshot.local_root_path) / filename).unlink()
            descriptor["remote_key"] = f"ops/{filename}"

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "unknown"
        assert result.issues == ()

    def test_all_remote_only_sidecars_are_complete_when_reader_returns_payloads(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        payloads = {
            "media-sync-manifest.json": {
                "status": "ready",
                "manifest_version": 2,
                "project_slug": "demo",
                "source_environment": "local",
                "capture": {"status": "empty", "file_count": 0},
                "inventory": [],
            },
            "env-var-manifest.json": {
                "status": "ready",
                "project_slug": "demo",
                "source_environment": "local",
            },
            "release-metadata.json": {
                "status": "ready",
                "project_slug": "demo",
                "source_environment": "local",
            },
            _VERIFICATION_FILENAME: {
                "status": "reserved",
                "project_slug": "demo",
                "source_environment": "local",
                "reports": [],
            },
        }
        for filename, descriptor in snapshot.child_descriptors_json["sidecars"].items():
            (Path(snapshot.local_root_path) / filename).unlink()
            descriptor["remote_key"] = f"ops/{filename}"

        def reader(key: str) -> dict[str, Any]:
            return payloads[key.removeprefix("ops/")]

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=reader
        )

        assert result.status == "complete"

    def test_remote_only_verification_is_incomplete_when_reader_proves_absent(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        _make_verification_remote_only(snapshot)

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=lambda key: None
        )

        assert result.status == "incomplete"

    def test_missing_captured_media_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _complete_snapshot(tmp_path)
        root = Path(snapshot.local_root_path)
        payload_path = root / "media-sync-manifest.json"
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        payload["capture"] = {"status": "captured", "file_count": 1}
        payload["inventory"] = [
            {
                "relative_path": "hello.txt",
                "snapshot_size_bytes": 3,
                "snapshot_checksum_sha256": hashlib.sha256(b"media-bytes").hexdigest(),
            }
        ]
        payload_path.write_text(json.dumps(payload), encoding="utf-8")

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("captured media file is missing" in issue for issue in result.issues)

    def test_failed_dump_checksum_mismatch_is_incomplete_without_remote(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        artifact = snapshot.authoritative_dump
        Path(artifact.local_path).write_bytes(b"corrupt-bytes")
        artifact.status = "failed"

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("checksum" in issue for issue in result.issues)

    def test_failed_dump_checksum_mismatch_is_unknown_with_remote_key(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        artifact = snapshot.authoritative_dump
        Path(artifact.local_path).write_bytes(b"corrupt-bytes")
        artifact.status = "failed"
        artifact.remote_key = "ops/dump.dump"

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "unknown"

    def test_ready_dump_truncated_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _complete_snapshot(tmp_path)
        Path(snapshot.authoritative_dump.local_path).write_bytes(b"")

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("checksum" in issue for issue in result.issues)

    def test_ready_dump_same_size_corruption_is_incomplete(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        Path(snapshot.authoritative_dump.local_path).write_bytes(b"dump-bytex")

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("checksum" in issue for issue in result.issues)

    def test_failed_dump_is_complete_when_reader_proves_matching_remote_bytes(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        artifact = snapshot.authoritative_dump
        Path(artifact.local_path).write_bytes(b"corrupt-bytes")
        artifact.status = "failed"
        artifact.remote_key = "ops/dump.dump"

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=lambda key: b"dump-bytes"
        )

        assert result.status == "complete"

    def test_failed_dump_is_incomplete_when_reader_proves_remote_absent(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        artifact = snapshot.authoritative_dump
        Path(artifact.local_path).write_bytes(b"corrupt-bytes")
        artifact.status = "failed"
        artifact.remote_key = "ops/dump.dump"

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=lambda key: None
        )

        assert result.status == "incomplete"

    def test_media_same_size_content_change_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _captured_media_snapshot(tmp_path)
        snapshot.child_descriptors_json["media"]["remote_keys"] = []
        media_path = Path(snapshot.local_root_path) / "media" / "hello.txt"
        media_path.parent.mkdir(parents=True, exist_ok=True)
        media_path.write_bytes(b"media-bytex")

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("changed content" in issue for issue in result.issues)

    def test_media_payload_status_failed_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _complete_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        payload["status"] = "failed"
        payload_path.write_text(json.dumps(payload), encoding="utf-8")

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("payload status" in issue for issue in result.issues)

    def test_unreadable_verification_payload_is_unknown(self, tmp_path: Path) -> None:
        snapshot = _complete_snapshot(tmp_path)
        verification_path = Path(snapshot.local_root_path) / _VERIFICATION_FILENAME
        verification_path.chmod(0o000)
        try:
            result = _completeness_module.classify_snapshot_completeness(snapshot)
        finally:
            verification_path.chmod(0o644)

        assert result.status == "unknown"

    def test_remote_media_object_absent_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _captured_media_snapshot(tmp_path)

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=lambda key: None
        )

        assert result.status == "incomplete"
        assert any("captured media file is missing" in issue for issue in result.issues)

    def test_remote_media_object_matching_bytes_is_complete(
        self, tmp_path: Path
    ) -> None:
        snapshot = _captured_media_snapshot(tmp_path)

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=lambda key: b"media-bytes"
        )

        assert result.status == "complete"

    def test_unreadable_dump_is_unknown_without_remote(self, tmp_path: Path) -> None:
        snapshot = _complete_snapshot(tmp_path)
        dump_path = Path(snapshot.authoritative_dump.local_path)
        dump_path.chmod(0o000)
        try:
            result = _completeness_module.classify_snapshot_completeness(snapshot)
        finally:
            dump_path.chmod(0o644)

        assert result.status == "unknown"
        assert result.issues == ()

    def test_unreadable_dump_is_complete_when_reader_proves_remote_bytes(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        artifact = snapshot.authoritative_dump
        artifact.remote_key = "ops/dump.dump"
        dump_path = Path(artifact.local_path)
        dump_path.chmod(0o000)
        try:
            result = _completeness_module.classify_snapshot_completeness(
                snapshot, remote_reader=lambda key: b"dump-bytes"
            )
        finally:
            dump_path.chmod(0o644)

        assert result.status == "complete"

    def test_unreadable_media_file_is_unknown_without_remote(
        self, tmp_path: Path
    ) -> None:
        snapshot = _captured_media_snapshot(tmp_path)
        snapshot.child_descriptors_json["media"]["remote_keys"] = []
        media_path = Path(snapshot.local_root_path) / "media" / "hello.txt"
        media_path.parent.mkdir(parents=True, exist_ok=True)
        media_path.write_bytes(b"media-bytes")
        media_path.chmod(0o000)
        try:
            result = _completeness_module.classify_snapshot_completeness(snapshot)
        finally:
            media_path.chmod(0o644)

        assert result.status == "unknown"

    def test_swapped_remote_media_contents_are_incomplete(self, tmp_path: Path) -> None:
        snapshot = _two_file_media_snapshot(tmp_path)
        swapped = {
            "ops/media/hello.txt": b"other-bytes",
            "ops/media/other.txt": b"hello-bytes",
        }

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=lambda key: swapped[key]
        )

        assert result.status == "incomplete"

    def test_unbindable_remote_media_keys_stay_unknown(self, tmp_path: Path) -> None:
        snapshot = _two_file_media_snapshot(tmp_path)
        snapshot.child_descriptors_json["media"]["status"] = "failed"
        remote = {
            "ops/media/hello.txt": b"hello-bytes",
            "ops/media/other.txt": b"other-bytes",
        }

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=lambda key: remote[key]
        )

        assert result.status == "unknown"

    def test_split_store_media_is_complete(self, tmp_path: Path) -> None:
        snapshot = _two_file_media_snapshot(tmp_path)
        hello_path = Path(snapshot.local_root_path) / "media" / "hello.txt"
        hello_path.parent.mkdir(parents=True, exist_ok=True)
        hello_path.write_bytes(b"hello-bytes")
        remote = {"ops/media/hello.txt": None, "ops/media/other.txt": b"other-bytes"}

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=lambda key: remote[key]
        )

        assert result.status == "complete"

    def test_shortened_media_inventory_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _captured_media_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        payload["inventory"] = []
        payload_path.write_text(json.dumps(payload), encoding="utf-8")

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("does not account" in issue for issue in result.issues)

    def test_duplicate_media_inventory_path_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _two_file_media_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        payload["inventory"][1] = dict(payload["inventory"][0])
        payload["capture"] = {
            "status": "captured",
            "file_count": 2,
            "total_bytes": 22,
        }
        payload_path.write_text(json.dumps(payload), encoding="utf-8")
        snapshot.child_descriptors_json["media"]["metadata"] = {
            "capture_status": "captured",
            "file_count": 2,
            "total_bytes": 22,
        }
        hello_path = Path(snapshot.local_root_path) / "media" / "hello.txt"
        hello_path.parent.mkdir(parents=True, exist_ok=True)
        hello_path.write_bytes(b"hello-bytes")

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("duplicates" in issue for issue in result.issues)

    def test_captured_media_without_checksum_is_incomplete_locally(
        self, tmp_path: Path
    ) -> None:
        snapshot = _captured_media_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        payload["inventory"][0].pop("snapshot_checksum_sha256")
        payload_path.write_text(json.dumps(payload), encoding="utf-8")
        media_path = Path(snapshot.local_root_path) / "media" / "hello.txt"
        media_path.parent.mkdir(parents=True, exist_ok=True)
        media_path.write_bytes(b"media-bytes")

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("records no checksum" in issue for issue in result.issues)

    def test_captured_media_without_checksum_is_incomplete_via_remote(
        self, tmp_path: Path
    ) -> None:
        snapshot = _captured_media_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        payload["inventory"][0].pop("snapshot_checksum_sha256")
        payload_path.write_text(json.dumps(payload), encoding="utf-8")

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=lambda key: b"media-bytes"
        )

        assert result.status == "incomplete"
        assert result.issues

    def _damaged_media_manifest_snapshot(self, tmp_path: Path) -> SimpleNamespace:
        snapshot = _captured_media_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
        damaged = json.loads(payload_path.read_text(encoding="utf-8"))
        damaged["inventory"][0].pop("snapshot_checksum_sha256")
        payload_path.write_text(json.dumps(damaged), encoding="utf-8")
        media_path = Path(snapshot.local_root_path) / "media" / "hello.txt"
        media_path.parent.mkdir(parents=True, exist_ok=True)
        media_path.write_bytes(b"media-bytes")
        snapshot.child_descriptors_json["sidecars"]["media-sync-manifest.json"][
            "remote_key"
        ] = "ops/media-sync-manifest.json"
        return snapshot

    def test_media_manifest_without_checksum_recovers_via_remote_manifest(
        self, tmp_path: Path
    ) -> None:
        snapshot = self._damaged_media_manifest_snapshot(tmp_path)
        intact = json.loads(
            (Path(snapshot.local_root_path) / "media-sync-manifest.json").read_text(
                encoding="utf-8"
            )
        )
        intact["inventory"][0]["snapshot_checksum_sha256"] = hashlib.sha256(
            b"media-bytes"
        ).hexdigest()
        reader_calls: list[str] = []

        def reader(key: str) -> dict[str, Any]:
            reader_calls.append(key)
            return intact

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=reader
        )

        assert result.status == "complete"
        assert reader_calls == ["ops/media-sync-manifest.json"]

    def test_media_manifest_without_checksum_is_unknown_without_reader(
        self, tmp_path: Path
    ) -> None:
        snapshot = self._damaged_media_manifest_snapshot(tmp_path)

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "unknown"
        assert any("media-sync-manifest.json" in unknown for unknown in result.unknowns)

    def _corrupt_media_manifest_snapshot(
        self, tmp_path: Path
    ) -> tuple[SimpleNamespace, dict[str, Any]]:
        snapshot = _captured_media_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
        intact = json.loads(payload_path.read_text(encoding="utf-8"))
        digest = str(intact["inventory"][0]["snapshot_checksum_sha256"])
        intact["inventory"][0]["snapshot_checksum_sha256"] = (
            "0" if digest[0] != "0" else "1"
        ) + digest[1:]
        payload_path.write_text(json.dumps(intact), encoding="utf-8")
        intact["inventory"][0]["snapshot_checksum_sha256"] = digest
        media_path = Path(snapshot.local_root_path) / "media" / "hello.txt"
        media_path.parent.mkdir(parents=True, exist_ok=True)
        media_path.write_bytes(b"media-bytes")
        snapshot.child_descriptors_json["sidecars"]["media-sync-manifest.json"][
            "remote_key"
        ] = "ops/media-sync-manifest.json"
        return snapshot, intact

    def test_corrupt_media_checksum_recovers_via_remote_manifest(
        self, tmp_path: Path
    ) -> None:
        snapshot, intact = self._corrupt_media_manifest_snapshot(tmp_path)
        reader_calls: list[str] = []

        def reader(key: str) -> Any:
            reader_calls.append(key)
            if key == "ops/media-sync-manifest.json":
                return intact
            return b"media-bytes"

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=reader
        )

        assert result.status == "complete"
        assert "ops/media-sync-manifest.json" in reader_calls

    def test_corrupt_media_checksum_is_unknown_without_reader(
        self, tmp_path: Path
    ) -> None:
        snapshot, _intact = self._corrupt_media_manifest_snapshot(tmp_path)

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "unknown"
        assert result.issues == ()
        assert any("captured media set" in unknown for unknown in result.unknowns)

    def test_corrupt_media_checksum_with_failed_remote_status_is_incomplete(
        self, tmp_path: Path
    ) -> None:
        snapshot, intact = self._corrupt_media_manifest_snapshot(tmp_path)
        intact["status"] = "failed"

        def reader(key: str) -> Any:
            if key == "ops/media-sync-manifest.json":
                return intact
            return b"media-bytes"

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=reader
        )

        assert result.status == "incomplete"

    def test_unsupported_media_manifest_version_is_incomplete(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        payload["manifest_version"] = 3
        payload_path.write_text(json.dumps(payload), encoding="utf-8")

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("media manifest version" in issue for issue in result.issues)

    def _invalid_local_verification_snapshot(self, tmp_path: Path) -> SimpleNamespace:
        snapshot = _complete_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / _VERIFICATION_FILENAME
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        payload["reports"] = None
        payload_path.write_text(json.dumps(payload), encoding="utf-8")
        _verification_descriptor(snapshot)["remote_key"] = (
            "ops/promotion-verification.json"
        )
        return snapshot

    def test_invalid_local_verification_payload_is_complete_via_valid_remote(
        self, tmp_path: Path
    ) -> None:
        snapshot = self._invalid_local_verification_snapshot(tmp_path)
        reader_calls: list[str] = []

        def reader(key: str) -> dict[str, Any]:
            reader_calls.append(key)
            return {
                "status": "reserved",
                "project_slug": "demo",
                "source_environment": "local",
                "reports": [],
            }

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=reader
        )

        assert result.status == "complete"
        assert reader_calls == ["ops/promotion-verification.json"]

    def test_invalid_local_verification_payload_with_invalid_remote_is_incomplete(
        self, tmp_path: Path
    ) -> None:
        snapshot = self._invalid_local_verification_snapshot(tmp_path)

        result = _completeness_module.classify_snapshot_completeness(
            snapshot,
            remote_reader=lambda key: {
                "status": "reserved",
                "project_slug": "demo",
                "source_environment": "local",
                "reports": None,
            },
        )

        assert result.status == "incomplete"
        assert any("malformed 'reports'" in issue for issue in result.issues)

    def test_invalid_local_verification_payload_with_failing_reader_is_unknown(
        self, tmp_path: Path
    ) -> None:
        snapshot = self._invalid_local_verification_snapshot(tmp_path)

        def failing_reader(key: str) -> None:
            raise RuntimeError("object storage offline")

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=failing_reader
        )

        assert result.status == "unknown"

    def test_empty_manifest_swap_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _captured_media_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
        payload_path.write_text(
            json.dumps(
                {
                    "status": "ready",
                    "manifest_version": 2,
                    "project_slug": "demo",
                    "source_environment": "local",
                    "capture": {"status": "empty", "file_count": 0, "total_bytes": 0},
                    "inventory": [],
                }
            ),
            encoding="utf-8",
        )

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("does not account" in issue for issue in result.issues)

    def _unsupported_version_media_snapshot(self, tmp_path: Path) -> SimpleNamespace:
        snapshot = _complete_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        payload["manifest_version"] = 3
        payload_path.write_text(json.dumps(payload), encoding="utf-8")
        snapshot.child_descriptors_json["sidecars"]["media-sync-manifest.json"][
            "remote_key"
        ] = "ops/media-sync-manifest.json"
        return snapshot

    def test_unsupported_local_media_version_is_complete_via_valid_remote(
        self, tmp_path: Path
    ) -> None:
        snapshot = self._unsupported_version_media_snapshot(tmp_path)
        reader_calls: list[str] = []

        def reader(key: str) -> dict[str, Any]:
            reader_calls.append(key)
            return {
                "status": "ready",
                "manifest_version": 2,
                "project_slug": "demo",
                "source_environment": "local",
                "capture": {"status": "empty", "file_count": 0},
                "inventory": [],
            }

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=reader
        )

        assert result.status == "complete"
        assert reader_calls == ["ops/media-sync-manifest.json"]

    def test_unsupported_local_media_version_with_failing_reader_is_unknown(
        self, tmp_path: Path
    ) -> None:
        snapshot = self._unsupported_version_media_snapshot(tmp_path)

        def failing_reader(key: str) -> None:
            raise RuntimeError("object storage offline")

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=failing_reader
        )

        assert result.status == "unknown"
        assert not any("media manifest version" in issue for issue in result.issues)

    def test_legacy_media_manifest_with_catalog_capture_is_incomplete(
        self, tmp_path: Path
    ) -> None:
        snapshot = _captured_media_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
        payload_path.write_text(
            json.dumps(
                {
                    "status": "ready",
                    "manifest_version": 1,
                    "project_slug": "demo",
                    "source_environment": "local",
                    "inventory": [
                        {
                            "relative_path": "hello.txt",
                            "snapshot_relative_path": "media/hello.txt",
                            "snapshot_size_bytes": len(b"media-bytes"),
                            "snapshot_checksum_sha256": hashlib.sha256(
                                b"media-bytes"
                            ).hexdigest(),
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("no complete captured media set" in issue for issue in result.issues)

    def test_empty_manifest_with_intact_remote_is_complete_via_remote(
        self, tmp_path: Path
    ) -> None:
        snapshot = _captured_media_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
        original_payload = json.loads(payload_path.read_text(encoding="utf-8"))
        payload_path.write_text(
            json.dumps(
                {
                    "status": "ready",
                    "manifest_version": 2,
                    "project_slug": "demo",
                    "source_environment": "local",
                    "capture": {"status": "empty", "file_count": 0, "total_bytes": 0},
                    "inventory": [],
                }
            ),
            encoding="utf-8",
        )
        snapshot.child_descriptors_json["sidecars"]["media-sync-manifest.json"][
            "remote_key"
        ] = "ops/media-sync-manifest.json"
        reader_calls: list[str] = []

        def reader(key: str) -> Any:
            reader_calls.append(key)
            if key == "ops/media-sync-manifest.json":
                return original_payload
            return b"media-bytes"

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=reader
        )

        assert result.status == "complete"
        assert "ops/media-sync-manifest.json" in reader_calls

    def test_empty_status_with_inventory_falls_back_to_intact_remote(
        self, tmp_path: Path
    ) -> None:
        snapshot = _captured_media_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
        original_payload = json.loads(payload_path.read_text(encoding="utf-8"))
        tampered = {
            **original_payload,
            "capture": {**original_payload["capture"], "status": "empty"},
        }
        payload_path.write_text(json.dumps(tampered), encoding="utf-8")
        snapshot.child_descriptors_json["sidecars"]["media-sync-manifest.json"][
            "remote_key"
        ] = "ops/media-sync-manifest.json"
        reader_calls: list[str] = []

        def reader(key: str) -> Any:
            reader_calls.append(key)
            if key == "ops/media-sync-manifest.json":
                return original_payload
            return b"media-bytes"

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=reader
        )

        assert result.status == "complete"
        assert "ops/media-sync-manifest.json" in reader_calls

    def test_empty_manifest_with_failing_reader_is_unknown(
        self, tmp_path: Path
    ) -> None:
        snapshot = _captured_media_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
        payload_path.write_text(
            json.dumps(
                {
                    "status": "ready",
                    "manifest_version": 2,
                    "project_slug": "demo",
                    "source_environment": "local",
                    "capture": {"status": "empty", "file_count": 0, "total_bytes": 0},
                    "inventory": [],
                }
            ),
            encoding="utf-8",
        )
        snapshot.child_descriptors_json["sidecars"]["media-sync-manifest.json"][
            "remote_key"
        ] = "ops/media-sync-manifest.json"

        def failing_reader(key: str) -> None:
            raise RuntimeError("object storage offline")

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=failing_reader
        )

        assert result.status == "unknown"
        assert not any("does not account" in issue for issue in result.issues)

    def test_unreadable_local_verification_with_invalid_remote_is_unknown(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        verification_path = Path(snapshot.local_root_path) / _VERIFICATION_FILENAME
        _verification_descriptor(snapshot)["remote_key"] = (
            "ops/promotion-verification.json"
        )
        verification_path.chmod(0o000)
        try:
            result = _completeness_module.classify_snapshot_completeness(
                snapshot,
                remote_reader=lambda key: {
                    "status": "reserved",
                    "project_slug": "demo",
                    "source_environment": "local",
                    "reports": None,
                },
            )
        finally:
            verification_path.chmod(0o644)

        assert result.status == "unknown"

    def test_json_export_only_dump_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _complete_snapshot(tmp_path)
        artifact = snapshot.authoritative_dump
        artifact.backup_format = "json"
        dump_path = Path(artifact.local_path)
        dump_path.write_bytes(b"[]")
        artifact.checksum_sha256 = hashlib.sha256(b"[]").hexdigest()
        artifact.size_bytes = 2

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("export-only" in issue for issue in result.issues)

    def test_dump_manifest_version_unsupported_is_incomplete(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        snapshot.authoritative_dump.metadata_json = {
            **snapshot.authoritative_dump.metadata_json,
            "manifest_version": 3,
        }

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any(
            "backup manifest version '3' is not supported" in issue
            for issue in result.issues
        )

    def test_dump_manifest_identity_missing_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _complete_snapshot(tmp_path)
        snapshot.authoritative_dump.metadata_json = {}

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("records no format version" in issue for issue in result.issues)
        assert any("no migration content identity" in issue for issue in result.issues)

    def test_dump_module_map_without_file_hashes_is_incomplete(
        self, tmp_path: Path
    ) -> None:
        snapshot = _complete_snapshot(tmp_path)
        snapshot.authoritative_dump.metadata_json = {
            **snapshot.authoritative_dump.metadata_json,
            "migration_hashes": {"app": {}, "blog": {}},
        }

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert "backup records no migration content identity" in result.issues
        assert not any(
            "project migration content identity" in issue for issue in result.issues
        )

    def test_dump_without_recorded_checksum_is_incomplete(self, tmp_path: Path) -> None:
        snapshot = _complete_snapshot(tmp_path)
        snapshot.authoritative_dump.checksum_sha256 = ""

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert "backup records no dump checksum" in result.issues

    def _provenance_conflict_snapshot(self, tmp_path: Path) -> SimpleNamespace:
        snapshot = _complete_snapshot(tmp_path)
        payload_path = Path(snapshot.local_root_path) / "env-var-manifest.json"
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        payload["project_slug"] = "other-project"
        payload_path.write_text(json.dumps(payload), encoding="utf-8")
        snapshot.child_descriptors_json["sidecars"]["env-var-manifest.json"][
            "remote_key"
        ] = "ops/env-var-manifest.json"
        return snapshot

    def test_provenance_conflict_recovers_via_remote_copy(self, tmp_path: Path) -> None:
        snapshot = self._provenance_conflict_snapshot(tmp_path)
        reader_calls: list[str] = []

        def reader(key: str) -> dict[str, Any]:
            reader_calls.append(key)
            return {
                "status": "ready",
                "project_slug": "demo",
                "source_environment": "local",
            }

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=reader
        )

        assert result.status == "complete"
        assert reader_calls == ["ops/env-var-manifest.json"]

    def test_provenance_conflict_with_failing_reader_is_unknown(
        self, tmp_path: Path
    ) -> None:
        snapshot = self._provenance_conflict_snapshot(tmp_path)

        def failing_reader(key: str) -> None:
            raise RuntimeError("object storage offline")

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=failing_reader
        )

        assert result.status == "unknown"

    def test_provenance_conflict_without_reader_is_unknown(
        self, tmp_path: Path
    ) -> None:
        snapshot = self._provenance_conflict_snapshot(tmp_path)

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "unknown"
        assert any("provenance" in unknown for unknown in result.unknowns)

    def test_provenance_conflict_without_recorded_remote_is_incomplete(
        self, tmp_path: Path
    ) -> None:
        snapshot = self._provenance_conflict_snapshot(tmp_path)
        snapshot.child_descriptors_json["sidecars"]["env-var-manifest.json"].pop(
            "remote_key"
        )

        result = _completeness_module.classify_snapshot_completeness(snapshot)

        assert result.status == "incomplete"
        assert any("inconsistent" in issue for issue in result.issues)

    def test_provenance_conflict_with_absent_remote_is_incomplete(
        self, tmp_path: Path
    ) -> None:
        snapshot = self._provenance_conflict_snapshot(tmp_path)

        result = _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=lambda key: None
        )

        assert result.status == "incomplete"
        assert any("inconsistent" in issue for issue in result.issues)


class TestClassifierRetentionReplay:
    """Two-slot replay over mocked persistence selectors."""

    def _install_fakes(
        self,
        monkeypatch: pytest.MonkeyPatch,
        snapshots_newest_first: list[SimpleNamespace],
        artifacts_newest_first: list[SimpleNamespace],
    ) -> None:
        def fake_iter_retained() -> list[SimpleNamespace]:
            # The provider yields oldest-first; replay reverses it.
            return list(reversed(snapshots_newest_first))

        def fake_newest_artifact(predicate: Any = None) -> SimpleNamespace | None:
            for artifact in artifacts_newest_first:
                if predicate is None or not predicate(artifact):
                    return artifact
            return None

        linked = {
            snapshot.authoritative_dump.pk: snapshot
            for snapshot in snapshots_newest_first
        }
        monkeypatch.setattr(
            _prune_module._persistence,
            "iter_retained_snapshots",
            fake_iter_retained,
        )
        monkeypatch.setattr(
            _prune_module._persistence,
            "get_newest_live_artifact",
            fake_newest_artifact,
        )
        monkeypatch.setattr(
            _prune_module._state,
            "_get_authoritative_snapshot_for_artifact",
            lambda artifact: linked.get(artifact.pk),
        )
        monkeypatch.setattr(
            _prune_module._restore_boundary,
            "artifact_storage_owner_is_foreign",
            lambda artifact: False,
        )

    def test_replay_selects_complete_a_and_protects_newer_b_dump(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        a_snapshot = _complete_snapshot(tmp_path, snapshot_id="snap-a", pk=1)
        b_snapshot = _complete_snapshot(tmp_path, snapshot_id="snap-b", pk=2)
        (Path(b_snapshot.local_root_path) / _VERIFICATION_FILENAME).unlink()
        self._install_fakes(
            monkeypatch,
            [b_snapshot, a_snapshot],
            [b_snapshot.authoritative_dump, a_snapshot.authoritative_dump],
        )

        replay = _prune_module._get_retained_recovery_point_ids_by_classifier()

        assert replay.complete_snapshot_id == a_snapshot.pk
        assert a_snapshot.pk in replay.snapshot_ids
        assert a_snapshot.authoritative_dump.pk in replay.artifact_ids
        assert b_snapshot.authoritative_dump.pk in replay.artifact_ids

    def test_replay_without_complete_snapshot_selects_none(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        a_snapshot = _complete_snapshot(tmp_path, snapshot_id="snap-a", pk=1)
        b_snapshot = _complete_snapshot(tmp_path, snapshot_id="snap-b", pk=2)
        for snapshot in (a_snapshot, b_snapshot):
            (Path(snapshot.local_root_path) / _VERIFICATION_FILENAME).unlink()
        self._install_fakes(
            monkeypatch,
            [b_snapshot, a_snapshot],
            [b_snapshot.authoritative_dump, a_snapshot.authoritative_dump],
        )

        replay = _prune_module._get_retained_recovery_point_ids_by_classifier()

        assert replay.complete_snapshot_id is None
        assert b_snapshot.authoritative_dump.pk in replay.artifact_ids

    def test_replay_selects_newer_complete_snapshot_regardless_of_dump_tier(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        a_snapshot = _complete_snapshot(tmp_path, snapshot_id="snap-a", pk=1)
        b_snapshot = _complete_snapshot(tmp_path, snapshot_id="snap-b", pk=2)
        b_artifact = b_snapshot.authoritative_dump
        Path(b_artifact.local_path).write_bytes(b"corrupt-bytes")
        b_artifact.status = "failed"
        b_artifact.remote_key = "ops/dump.dump"
        self._install_fakes(
            monkeypatch,
            [b_snapshot, a_snapshot],
            [b_snapshot.authoritative_dump, a_snapshot.authoritative_dump],
        )

        replay = _prune_module._get_retained_recovery_point_ids_by_classifier(
            remote_reader=lambda key: b"dump-bytes"
        )

        assert replay.complete_snapshot_id == b_snapshot.pk

    def test_replay_shortened_media_inventory_cannot_win(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        b_snapshot = _captured_media_snapshot(tmp_path)
        a_snapshot = _complete_snapshot(tmp_path, snapshot_id="snap-other", pk=1)
        b_snapshot.pk = 2
        b_snapshot.snapshot_id = "snap-b"
        b_snapshot.authoritative_dump.pk = 102
        b_snapshot.authoritative_dump_id = 102
        payload_path = Path(b_snapshot.local_root_path) / "media-sync-manifest.json"
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        payload["inventory"] = []
        payload_path.write_text(json.dumps(payload), encoding="utf-8")
        self._install_fakes(
            monkeypatch,
            [b_snapshot, a_snapshot],
            [b_snapshot.authoritative_dump, a_snapshot.authoritative_dump],
        )

        replay = _prune_module._get_retained_recovery_point_ids_by_classifier()

        assert replay.complete_snapshot_id == a_snapshot.pk

    def test_replay_missing_media_checksum_cannot_win(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        b_snapshot = _captured_media_snapshot(tmp_path)
        a_snapshot = _complete_snapshot(tmp_path, snapshot_id="snap-other", pk=1)
        b_snapshot.pk = 2
        b_snapshot.snapshot_id = "snap-b"
        b_snapshot.authoritative_dump.pk = 102
        b_snapshot.authoritative_dump_id = 102
        payload_path = Path(b_snapshot.local_root_path) / "media-sync-manifest.json"
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        payload["inventory"][0].pop("snapshot_checksum_sha256")
        payload_path.write_text(json.dumps(payload), encoding="utf-8")
        media_path = Path(b_snapshot.local_root_path) / "media" / "hello.txt"
        media_path.parent.mkdir(parents=True, exist_ok=True)
        media_path.write_bytes(b"media-bytes")
        b_snapshot.child_descriptors_json["media"]["remote_keys"] = []
        self._install_fakes(
            monkeypatch,
            [b_snapshot, a_snapshot],
            [b_snapshot.authoritative_dump, a_snapshot.authoritative_dump],
        )

        replay = _prune_module._get_retained_recovery_point_ids_by_classifier()

        assert replay.complete_snapshot_id == a_snapshot.pk
        assert b_snapshot.authoritative_dump.pk in replay.artifact_ids

    def test_replay_corrupt_media_checksum_recovers_via_remote_manifest(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        b_snapshot = _captured_media_snapshot(tmp_path)
        a_snapshot = _complete_snapshot(tmp_path, snapshot_id="snap-other", pk=1)
        b_snapshot.pk = 2
        b_snapshot.snapshot_id = "snap-b"
        b_snapshot.authoritative_dump.pk = 102
        b_snapshot.authoritative_dump_id = 102
        payload_path = Path(b_snapshot.local_root_path) / "media-sync-manifest.json"
        intact = json.loads(payload_path.read_text(encoding="utf-8"))
        digest = str(intact["inventory"][0]["snapshot_checksum_sha256"])
        intact["inventory"][0]["snapshot_checksum_sha256"] = (
            "0" if digest[0] != "0" else "1"
        ) + digest[1:]
        payload_path.write_text(json.dumps(intact), encoding="utf-8")
        intact["inventory"][0]["snapshot_checksum_sha256"] = digest
        media_path = Path(b_snapshot.local_root_path) / "media" / "hello.txt"
        media_path.parent.mkdir(parents=True, exist_ok=True)
        media_path.write_bytes(b"media-bytes")
        b_snapshot.child_descriptors_json["sidecars"]["media-sync-manifest.json"][
            "remote_key"
        ] = "ops/media-sync-manifest.json"
        self._install_fakes(
            monkeypatch,
            [b_snapshot, a_snapshot],
            [b_snapshot.authoritative_dump, a_snapshot.authoritative_dump],
        )

        def reader(key: str) -> Any:
            if key == "ops/media-sync-manifest.json":
                return intact
            return b"media-bytes"

        replay = _prune_module._get_retained_recovery_point_ids_by_classifier(
            remote_reader=reader
        )

        assert replay.complete_snapshot_id == b_snapshot.pk

    def test_replay_empty_manifest_swap_cannot_win(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        b_snapshot = _captured_media_snapshot(tmp_path)
        a_snapshot = _complete_snapshot(tmp_path, snapshot_id="snap-other", pk=1)
        b_snapshot.pk = 2
        b_snapshot.snapshot_id = "snap-b"
        b_snapshot.authoritative_dump.pk = 102
        b_snapshot.authoritative_dump_id = 102
        payload_path = Path(b_snapshot.local_root_path) / "media-sync-manifest.json"
        payload_path.write_text(
            json.dumps(
                {
                    "status": "ready",
                    "manifest_version": 2,
                    "project_slug": "demo",
                    "source_environment": "local",
                    "capture": {"status": "empty", "file_count": 0, "total_bytes": 0},
                    "inventory": [],
                }
            ),
            encoding="utf-8",
        )
        self._install_fakes(
            monkeypatch,
            [b_snapshot, a_snapshot],
            [b_snapshot.authoritative_dump, a_snapshot.authoritative_dump],
        )

        replay = _prune_module._get_retained_recovery_point_ids_by_classifier()

        assert replay.complete_snapshot_id == a_snapshot.pk

    def test_replay_refuses_when_live_artifact_selection_cannot_inspect_storage(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        a_snapshot = _complete_snapshot(tmp_path, snapshot_id="snap-a", pk=1)
        self._install_fakes(
            monkeypatch,
            [a_snapshot],
            [a_snapshot.authoritative_dump],
        )

        def denying_artifact_selector(predicate: Any = None) -> None:
            raise PermissionError("storage inspection denied")

        monkeypatch.setattr(
            _prune_module._persistence,
            "get_newest_live_artifact",
            denying_artifact_selector,
        )

        with pytest.raises(
            _prune_module.BackupRestoreBlocked,
            match="Retention replay refused",
        ):
            _prune_module._get_retained_recovery_point_ids_by_classifier()

    def test_replay_legacy_manifest_swap_cannot_win(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        b_snapshot = _captured_media_snapshot(tmp_path)
        a_snapshot = _complete_snapshot(tmp_path, snapshot_id="snap-other", pk=1)
        b_snapshot.pk = 2
        b_snapshot.snapshot_id = "snap-b"
        b_snapshot.authoritative_dump.pk = 102
        b_snapshot.authoritative_dump_id = 102
        payload_path = Path(b_snapshot.local_root_path) / "media-sync-manifest.json"
        payload_path.write_text(
            json.dumps(
                {
                    "status": "ready",
                    "manifest_version": 1,
                    "project_slug": "demo",
                    "source_environment": "local",
                    "inventory": [
                        {
                            "relative_path": "hello.txt",
                            "snapshot_relative_path": "media/hello.txt",
                            "snapshot_size_bytes": len(b"media-bytes"),
                            "snapshot_checksum_sha256": hashlib.sha256(
                                b"media-bytes"
                            ).hexdigest(),
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        self._install_fakes(
            monkeypatch,
            [b_snapshot, a_snapshot],
            [b_snapshot.authoritative_dump, a_snapshot.authoritative_dump],
        )

        replay = _prune_module._get_retained_recovery_point_ids_by_classifier()

        assert replay.complete_snapshot_id == a_snapshot.pk
