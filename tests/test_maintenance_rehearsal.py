"""PostgreSQL rehearsal harness for the shared backup-maintenance boundary.

The harness runs the real ``quickscale_backups_prune``,
``quickscale_backups_pin`` and ``quickscale_backups_restore`` commands in
separate child processes against disposable scratch databases.  Deterministic
marker files coordinate the paused children (no fixed sleeps), and a temporary
``sitecustomize`` module injects the fake remote deleter into the prune child.
"""

from __future__ import annotations

import hashlib
import json
import os
import select
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import psycopg2

from tests.test_restore_drill import drill_environment  # noqa: F401
from tests.test_restore_drill import replacement_target_environment  # noqa: F401
from tests.test_restore_drill import (
    _MODULE_ROOT,
    _capture_row,
    _install_artifact,
    _project_note_titles,
    _read_snapshot_report,
    _run_django,
    _seed_project_note,
)

_OTHER_SOURCE_IDENTITY = {
    "engine": "django.db.backends.postgresql",
    "host": "source.example",
    "port": "5432",
    "name": "other_source_db",
}

_SITECUSTOMIZE_SOURCE = """\
import json
import os
import select
import time
from pathlib import Path


def _wait_for_marker(marker, release_marker, *, timeout=120):
    deadline = time.monotonic() + timeout
    while not Path(release_marker).exists():
        if time.monotonic() >= deadline:
            raise RuntimeError(f"rehearsal release marker was not created: {marker}")
        select.select([], [], [], 0.02)


def _record_remote_event(log_path, event, remote_key):
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"event": event, "key": remote_key}) + "\\n")
        handle.flush()
        os.fsync(handle.fileno())


def _patch_remote_deleter():
    log_path = os.environ.get("_QS_REHEARSAL_REMOTE_LOG", "")
    if not log_path:
        return
    from quickscale_core.dr_engine import _remote
    from quickscale_core.dr_engine._errors import BackupError

    pause_key = os.environ.get("_QS_REHEARSAL_PAUSE_KEY", "")
    ready_marker = os.environ.get("_QS_REHEARSAL_READY_MARKER", "")
    release_marker = os.environ.get("_QS_REHEARSAL_RELEASE_MARKER", "")
    fail_key = os.environ.get("_QS_REHEARSAL_FAIL_KEY", "")

    def fake_delete(remote_key, policy):
        del policy
        _record_remote_event(log_path, "attempt", remote_key)
        if pause_key and remote_key == pause_key:
            Path(ready_marker).write_text("paused", encoding="utf-8")
            _wait_for_marker(remote_key, release_marker)
        if fail_key and remote_key == fail_key:
            _record_remote_event(log_path, "failed", remote_key)
            raise BackupError("simulated remote deletion failure for " + remote_key)
        _record_remote_event(log_path, "deleted", remote_key)

    _remote._delete_private_remote_key = fake_delete


def _patch_remote_materializer():
    log_path = os.environ.get("_QS_REHEARSAL_MATERIALIZE_LOG", "")
    if not log_path:
        return
    from quickscale_core.dr_engine import _remote
    from quickscale_core.dr_engine._errors import BackupError

    def fake_materialize(remote_key, policy, destination):
        del policy, destination
        _record_remote_event(log_path, "materialize", remote_key)
        raise BackupError(
            "rehearsal remote materialization should not run for " + remote_key
        )

    _remote._materialize_private_remote_key = fake_materialize


def _patch_restore_pause():
    ready_marker = os.environ.get("_QS_REHEARSAL_RESTORE_READY_MARKER", "")
    if not ready_marker:
        return
    release_marker = os.environ["_QS_REHEARSAL_RESTORE_RELEASE_MARKER"]
    from quickscale_core.dr_engine import _restore
    from quickscale_core.dr_engine.recovery import BackupRestoreBlocked

    real_validate = _restore._validated_restore_source

    def paused_validate(restore_source, confirmation):
        Path(ready_marker).write_text("paused", encoding="utf-8")
        deadline = time.monotonic() + 120
        while not Path(release_marker).exists():
            if time.monotonic() >= deadline:
                raise BackupRestoreBlocked(
                    "rehearsal restore pause was not released"
                )
            select.select([], [], [], 0.02)
        return real_validate(restore_source, confirmation)

    _restore._validated_restore_source = paused_validate


def _patch_prune_retention_pause():
    ready_marker = os.environ.get("_QS_REHEARSAL_PRUNE_READY_MARKER", "")
    if not ready_marker:
        return
    release_marker = os.environ["_QS_REHEARSAL_PRUNE_RELEASE_MARKER"]
    from quickscale_core.dr_engine import _prune

    real_eligible = _prune._eligible_expired_snapshots

    def paused_eligible(*args, **kwargs):
        Path(ready_marker).write_text("paused", encoding="utf-8")
        deadline = time.monotonic() + 120
        while not Path(release_marker).exists():
            if time.monotonic() >= deadline:
                raise RuntimeError("rehearsal prune pause was not released")
            select.select([], [], [], 0.02)
        return real_eligible(*args, **kwargs)

    _prune._eligible_expired_snapshots = paused_eligible


def _patch_execution_guard():
    log_path = os.environ.get("_QS_REHEARSAL_EXECUTE_LOG", "")
    if not log_path:
        return
    from quickscale_core.dr_engine import _restore
    from quickscale_core.dr_engine._errors import BackupError

    def guarded_execute(restore_source, **kwargs):
        del restore_source, kwargs
        _record_remote_event(log_path, "execute", "local-archive")
        raise BackupError(
            "rehearsal execution should not run after admission refusal"
        )

    _restore._execute_restore_for_resolved_source = guarded_execute


_patch_remote_deleter()
_patch_remote_materializer()
_patch_restore_pause()
_patch_prune_retention_pause()
_patch_execution_guard()
"""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _maybe_json(value: Any) -> Any:
    if isinstance(value, str):
        return json.loads(value)
    return value


def _fetch_snapshot(database_url: str, snapshot_id: str) -> dict[str, Any]:
    connection = psycopg2.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, snapshot_id, status, created_at, local_root_path, "
                "child_descriptors_json, rollback_pin_expires_at, "
                "rollback_pin_reason, authoritative_dump_id "
                "FROM quickscale_backups_backupsnapshot WHERE snapshot_id = %s",
                (snapshot_id,),
            )
            row = cursor.fetchone()
            columns = [description[0] for description in cursor.description]
    finally:
        connection.close()
    assert row is not None, f"snapshot row missing: {snapshot_id}"
    result = dict(zip(columns, row, strict=True))
    result["child_descriptors_json"] = _maybe_json(result["child_descriptors_json"])
    return result


def _fetch_artifact(database_url: str, artifact_id: int) -> dict[str, Any]:
    connection = psycopg2.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, filename, status, local_path, remote_key, "
                "checksum_sha256, size_bytes, metadata_json, created_at, "
                "deleted_at, restore_started_at, restore_error "
                "FROM quickscale_backups_backupartifact WHERE id = %s",
                (artifact_id,),
            )
            row = cursor.fetchone()
            columns = [description[0] for description in cursor.description]
    finally:
        connection.close()
    assert row is not None, f"artifact row missing: {artifact_id}"
    result = dict(zip(columns, row, strict=True))
    result["metadata_json"] = _maybe_json(result["metadata_json"])
    return result


def _age_snapshot(
    database_url: str,
    snapshot_id: str,
    artifact_id: int,
    *,
    days: int = 30,
) -> None:
    created_at = datetime.now(timezone.utc) - timedelta(days=days)
    connection = psycopg2.connect(database_url)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE quickscale_backups_backupsnapshot "
                "SET created_at = %s WHERE snapshot_id = %s",
                (created_at, snapshot_id),
            )
            cursor.execute(
                "UPDATE quickscale_backups_backupartifact "
                "SET created_at = %s WHERE id = %s",
                (created_at, artifact_id),
            )
    finally:
        connection.close()


def _install_remote_descriptors(
    database_url: str,
    snapshot_id: str,
    artifact_id: int,
    *,
    sidecar_key: str,
    database_key: str,
    artifact_key: str,
) -> tuple[str, ...]:
    snapshot = _fetch_snapshot(database_url, snapshot_id)
    descriptors = snapshot["child_descriptors_json"]
    database_descriptor = dict(descriptors.get("database") or {"status": "ready"})
    database_descriptor["remote_key"] = database_key
    sidecars = dict(descriptors.get("sidecars") or {})
    sidecar_descriptor = dict(sidecars.get("env-var-manifest.json") or {})
    sidecar_descriptor.setdefault("status", "ready")
    sidecar_descriptor["remote_key"] = sidecar_key
    sidecars["env-var-manifest.json"] = sidecar_descriptor
    descriptors["database"] = database_descriptor
    descriptors["sidecars"] = sidecars
    connection = psycopg2.connect(database_url)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE quickscale_backups_backupsnapshot "
                "SET child_descriptors_json = %s::jsonb WHERE snapshot_id = %s",
                (json.dumps(descriptors), snapshot_id),
            )
            cursor.execute(
                "UPDATE quickscale_backups_backupartifact "
                "SET remote_key = %s WHERE id = %s",
                (artifact_key, artifact_id),
            )
    finally:
        connection.close()
    return (sidecar_key, database_key, artifact_key)


def _update_artifact_metadata(
    database_url: str,
    artifact_id: int,
    metadata: dict[str, Any],
) -> None:
    connection = psycopg2.connect(database_url)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE quickscale_backups_backupartifact "
                "SET metadata_json = %s::jsonb WHERE id = %s",
                (json.dumps(metadata), artifact_id),
            )
    finally:
        connection.close()


def _mark_newer_capture_incomplete(
    database_url: str,
    snapshot_id: str,
    artifact_id: int,
) -> None:
    connection = psycopg2.connect(database_url)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE quickscale_backups_backupsnapshot "
                "SET status = 'failed' WHERE snapshot_id = %s",
                (snapshot_id,),
            )
            cursor.execute(
                "UPDATE quickscale_backups_backupartifact "
                "SET status = 'failed' WHERE id = %s",
                (artifact_id,),
            )
    finally:
        connection.close()


def _mark_artifact_status(
    database_url: str,
    artifact_id: int,
    status: str,
) -> None:
    connection = psycopg2.connect(database_url)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE quickscale_backups_backupartifact "
                "SET status = %s WHERE id = %s",
                (status, artifact_id),
            )
    finally:
        connection.close()


def _claim_restore(database_url: str, artifact_id: int, started_at: Any) -> None:
    connection = psycopg2.connect(database_url)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE quickscale_backups_backupartifact "
                "SET status = 'restoring', restore_started_at = %s WHERE id = %s",
                (started_at, artifact_id),
            )
    finally:
        connection.close()


def _with_sitecustomize(
    environment: dict[str, str],
    tmp_path: Path,
    *,
    tag: str,
    remote_log: Path | None = None,
    pause_key: str = "",
    ready_marker: Path | None = None,
    release_marker: Path | None = None,
    fail_key: str = "",
    restore_ready_marker: Path | None = None,
    restore_release_marker: Path | None = None,
    materialize_log: Path | None = None,
    execute_log: Path | None = None,
    prune_ready_marker: Path | None = None,
    prune_release_marker: Path | None = None,
) -> dict[str, str]:
    directory = tmp_path / f"sitecustomize-{tag}"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "sitecustomize.py").write_text(
        _SITECUSTOMIZE_SOURCE,
        encoding="utf-8",
    )
    child_environment = dict(environment)
    python_paths = [str(directory)]
    if child_environment.get("PYTHONPATH"):
        python_paths.append(child_environment["PYTHONPATH"])
    child_environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    for name in (
        "_QS_REHEARSAL_REMOTE_LOG",
        "_QS_REHEARSAL_PAUSE_KEY",
        "_QS_REHEARSAL_READY_MARKER",
        "_QS_REHEARSAL_RELEASE_MARKER",
        "_QS_REHEARSAL_FAIL_KEY",
        "_QS_REHEARSAL_RESTORE_READY_MARKER",
        "_QS_REHEARSAL_RESTORE_RELEASE_MARKER",
        "_QS_REHEARSAL_MATERIALIZE_LOG",
        "_QS_REHEARSAL_EXECUTE_LOG",
        "_QS_REHEARSAL_PRUNE_READY_MARKER",
        "_QS_REHEARSAL_PRUNE_RELEASE_MARKER",
    ):
        child_environment.pop(name, None)
    if remote_log is not None:
        child_environment["_QS_REHEARSAL_REMOTE_LOG"] = str(remote_log)
    if pause_key:
        child_environment["_QS_REHEARSAL_PAUSE_KEY"] = pause_key
    if ready_marker is not None:
        child_environment["_QS_REHEARSAL_READY_MARKER"] = str(ready_marker)
    if release_marker is not None:
        child_environment["_QS_REHEARSAL_RELEASE_MARKER"] = str(release_marker)
    if fail_key:
        child_environment["_QS_REHEARSAL_FAIL_KEY"] = fail_key
    if restore_ready_marker is not None:
        child_environment["_QS_REHEARSAL_RESTORE_READY_MARKER"] = str(
            restore_ready_marker
        )
    if restore_release_marker is not None:
        child_environment["_QS_REHEARSAL_RESTORE_RELEASE_MARKER"] = str(
            restore_release_marker
        )
    if materialize_log is not None:
        child_environment["_QS_REHEARSAL_MATERIALIZE_LOG"] = str(materialize_log)
    if execute_log is not None:
        child_environment["_QS_REHEARSAL_EXECUTE_LOG"] = str(execute_log)
    if prune_ready_marker is not None:
        child_environment["_QS_REHEARSAL_PRUNE_READY_MARKER"] = str(prune_ready_marker)
    if prune_release_marker is not None:
        child_environment["_QS_REHEARSAL_PRUNE_RELEASE_MARKER"] = str(
            prune_release_marker
        )
    return child_environment


def _start_django(
    arguments: list[str],
    *,
    environment: dict[str, str],
    tmp_path: Path,
    tag: str,
    pgappname: str,
) -> tuple[subprocess.Popen[str], Path, Path]:
    stdout_path = tmp_path / f"{tag}.stdout"
    stderr_path = tmp_path / f"{tag}.stderr"
    child_environment = {**environment, "PGAPPNAME": pgappname}
    with (
        stdout_path.open("w", encoding="utf-8") as stdout_handle,
        stderr_path.open("w", encoding="utf-8") as stderr_handle,
    ):
        process = subprocess.Popen(  # noqa: S603 - fixed argv list in a test
            [sys.executable, "-m", "django", *arguments],
            cwd=_MODULE_ROOT,
            env=child_environment,
            stdout=stdout_handle,
            stderr=stderr_handle,
            text=True,
        )
    return process, stdout_path, stderr_path


def _wait_for_marker(
    marker: Path,
    process: subprocess.Popen[str],
    stdout_path: Path,
    stderr_path: Path,
    *,
    description: str,
    timeout: float = 120.0,
) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if marker.exists():
            return
        if process.poll() is not None:
            raise AssertionError(
                f"{description} exited before its marker: "
                f"{stdout_path.read_text(encoding='utf-8') + stderr_path.read_text(encoding='utf-8')}"
            )
        select.select([], [], [], 0.02)
    raise AssertionError(f"timed out waiting for {description}")


def _finish_process(
    process: subprocess.Popen[str],
    stdout_path: Path,
    stderr_path: Path,
    *,
    timeout: float = 180.0,
) -> subprocess.CompletedProcess[str]:
    try:
        returncode = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)
        raise AssertionError(
            "child command did not finish: "
            f"{stdout_path.read_text(encoding='utf-8') + stderr_path.read_text(encoding='utf-8')}"
        ) from None
    return subprocess.CompletedProcess(
        process.args,
        returncode,
        stdout_path.read_text(encoding="utf-8"),
        stderr_path.read_text(encoding="utf-8"),
    )


def _remote_events(log_path: Path) -> list[dict[str, str]]:
    if not log_path.exists():
        return []
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _deleted_remote_keys(log_path: Path) -> set[str]:
    return {
        event["key"]
        for event in _remote_events(log_path)
        if event["event"] == "deleted"
    }


def _capture(environment: dict[str, str]) -> dict[str, Any]:
    return _read_snapshot_report(
        _run_django(
            ["quickscale_backups_create", "--json"],
            environment=environment,
        )
    )


def _run_prune(environment: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return _run_django(
        ["quickscale_backups_prune"],
        environment=environment,
    )


def _pin(
    environment: dict[str, str],
    snapshot_id: str,
) -> subprocess.CompletedProcess[str]:
    return _run_django(
        [
            "quickscale_backups_pin",
            snapshot_id,
            "--hours",
            "24",
            "--reason",
            "maintenance rehearsal",
            "--json",
        ],
        environment=environment,
    )


def _restore_command(
    artifact_id: int,
    filename: str,
    *,
    extra_args: list[str] | None = None,
) -> list[str]:
    return [
        "quickscale_backups_restore",
        str(artifact_id),
        "--confirm",
        filename,
        *(extra_args or []),
    ]


def _restore_snapshot_command(
    snapshot_id: str,
    filename: str,
    *,
    extra_args: list[str] | None = None,
) -> list[str]:
    return [
        "quickscale_backups_restore",
        "--snapshot-id",
        snapshot_id,
        "--confirm",
        filename,
        *(extra_args or []),
    ]


def _install_snapshot(
    environment: dict[str, str],
    *,
    snapshot_id: str,
    artifact_id: int | None,
    local_root_path: str,
    descriptors: dict[str, Any],
) -> None:
    """Install one target-catalog snapshot row pointing at the trusted artifact."""
    payload = {
        "snapshot_id": snapshot_id,
        "artifact_id": artifact_id,
        "local_root_path": local_root_path,
        "child_descriptors_json": descriptors,
    }
    script = (
        "import json, os; "
        "from quickscale_modules_backups.models import BackupArtifact, BackupSnapshot; "
        "payload = json.loads(os.environ['_QS_DRILL_SNAPSHOT']); "
        "artifact = (BackupArtifact.objects.get(pk=payload['artifact_id']) "
        "if payload['artifact_id'] is not None else None); "
        "BackupSnapshot.objects.update_or_create("
        "snapshot_id=payload['snapshot_id'], defaults={"
        "'authoritative_dump': artifact, 'status': 'ready', "
        "'source_environment': 'source', "
        "'local_root_path': payload['local_root_path'], "
        "'child_descriptors_json': payload['child_descriptors_json']}); "
        "print('snapshot installed')"
    )
    installed = _run_django(
        ["shell", "-c", script],
        environment={
            **environment,
            "_QS_DRILL_SNAPSHOT": json.dumps(payload),
        },
    )
    assert installed.returncode == 0, installed.stdout + installed.stderr


def _report_paths(report: dict[str, Any]) -> tuple[Path, Path]:
    artifact = report["authoritative_dump"]
    dump_path = Path(artifact["local_path"])
    return dump_path, dump_path.parents[1]


def test_prune_paused_in_remote_deletion_refuses_overlapping_pin(
    drill_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """A paused prune holds the boundary; a competing pin changes nothing."""
    environment = drill_environment["environment"]
    database_url = drill_environment["database_url"]
    target = _capture(environment)
    newest = _capture(environment)
    target_id = str(target["snapshot_id"])
    artifact_id = int(target["authoritative_dump"]["artifact_id"])
    target_dump, target_root = _report_paths(target)
    newest_dump, _ = _report_paths(newest)

    _age_snapshot(database_url, target_id, artifact_id)
    pause_key = "rehearsal-a-sidecar"
    keys = _install_remote_descriptors(
        database_url,
        target_id,
        artifact_id,
        sidecar_key=pause_key,
        database_key="rehearsal-b-database",
        artifact_key="rehearsal-z-artifact",
    )
    before_artifact = _fetch_artifact(database_url, artifact_id)
    log_path = tmp_path / "prune-remote.jsonl"
    ready_marker = tmp_path / "prune-ready.marker"
    release_marker = tmp_path / "prune-release.marker"
    prune_environment = _with_sitecustomize(
        environment,
        tmp_path,
        tag="prune-pause",
        remote_log=log_path,
        pause_key=pause_key,
        ready_marker=ready_marker,
        release_marker=release_marker,
    )
    process, stdout_path, stderr_path = _start_django(
        ["quickscale_backups_prune"],
        environment=prune_environment,
        tmp_path=tmp_path,
        tag="prune-paused",
        pgappname="qs-rehearsal-prune",
    )
    try:
        _wait_for_marker(
            ready_marker,
            process,
            stdout_path,
            stderr_path,
            description="prune remote deletion pause",
        )
        assert _deleted_remote_keys(log_path) == set()
        assert any(
            event["event"] == "attempt" and event["key"] == pause_key
            for event in _remote_events(log_path)
        )
        paused_snapshot = _fetch_snapshot(database_url, target_id)
        assert paused_snapshot["status"] == "deleted"

        pin_result = _pin(environment, target_id)
        assert pin_result.returncode != 0
        assert "backup maintenance operation is already in progress" in (
            pin_result.stdout + pin_result.stderr
        )
        assert _fetch_snapshot(database_url, target_id) == paused_snapshot
        assert _fetch_artifact(database_url, artifact_id) == before_artifact
        assert target_dump.is_file()
        assert target_root.is_dir()
        assert _deleted_remote_keys(log_path) == set()
    finally:
        release_marker.write_text("release", encoding="utf-8")

    completed = _finish_process(process, stdout_path, stderr_path)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "Pruned 1 expired backup artifact(s)" in completed.stdout
    assert _fetch_snapshot(database_url, target_id)["status"] == "deleted"
    assert _fetch_artifact(database_url, artifact_id)["status"] == "deleted"
    assert not target_dump.exists()
    assert not target_root.exists()
    assert _deleted_remote_keys(log_path) == set(keys)
    assert (
        _fetch_snapshot(database_url, str(newest["snapshot_id"]))["status"] == "ready"
    )
    assert newest_dump.is_file()


def test_prune_compensation_between_reads_in_separate_process_keeps_sole_dump(
    drill_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """Real cross-process claim compensation cannot admit a claimed dump to prune.

    The pause sits at eligibility entry: after retention under the old
    retention-first ordering (where compensation admits the dump to
    deletion) and before both reads under the current candidate-first
    ordering (where the later retention computation protects it).
    """
    environment = drill_environment["environment"]
    database_url = drill_environment["database_url"]
    target = _capture(environment)
    target_id = str(target["snapshot_id"])
    artifact_id = int(target["authoritative_dump"]["artifact_id"])
    target_dump, _target_root = _report_paths(target)
    dump_bytes = target_dump.read_bytes()
    _age_snapshot(database_url, target_id, artifact_id)
    before_claim = _fetch_artifact(database_url, artifact_id)
    started_at = datetime.now(timezone.utc)
    _claim_restore(database_url, artifact_id, started_at)

    ready_marker = tmp_path / "prune-retention-ready.marker"
    release_marker = tmp_path / "prune-retention-release.marker"
    prune_environment = _with_sitecustomize(
        environment,
        tmp_path,
        tag="prune-retention-pause",
        prune_ready_marker=ready_marker,
        prune_release_marker=release_marker,
    )
    process, stdout_path, stderr_path = _start_django(
        ["quickscale_backups_prune"],
        environment=prune_environment,
        tmp_path=tmp_path,
        tag="prune-retention-paused",
        pgappname="qs-rehearsal-prune-compensation",
    )
    try:
        _wait_for_marker(
            ready_marker,
            process,
            stdout_path,
            stderr_path,
            description="prune candidate pause",
        )
        pre_claim_json = json.dumps(
            {
                "status": before_claim["status"],
                "restore_started_at": None,
                "restore_error": "",
            }
        )
        compensation_code = "\n".join(
            [
                "from datetime import datetime",
                "from quickscale_modules_backups.management.commands."
                "quickscale_backups_restore import _restore_parent_claim_after_refusal",
                f"_claim = datetime.fromisoformat({started_at.isoformat()!r})",
                f"_restore_parent_claim_after_refusal({artifact_id}, _claim, "
                f"{pre_claim_json!r})",
                "from quickscale_modules_backups.models import BackupArtifact as _BA",
                f"_row = _BA.objects.get(pk={artifact_id})",
                "print(f'compensated status={_row.status}')",
            ]
        )
        comp_process, comp_stdout, comp_stderr = _start_django(
            ["shell", "-c", compensation_code],
            environment=environment,
            tmp_path=tmp_path,
            tag="claim-compensation",
            pgappname="qs-rehearsal-compensation",
        )
        completed_compensation = _finish_process(comp_process, comp_stdout, comp_stderr)
        assert completed_compensation.returncode == 0, (
            completed_compensation.stdout + completed_compensation.stderr
        )
        assert "compensated" in completed_compensation.stdout
        compensated = _fetch_artifact(database_url, artifact_id)
        assert compensated["status"] == before_claim["status"], (
            completed_compensation.stdout
        )
    finally:
        release_marker.write_text("release", encoding="utf-8")

    completed = _finish_process(process, stdout_path, stderr_path)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "Pruned 0 expired backup artifact(s)" in completed.stdout
    assert _fetch_snapshot(database_url, target_id)["status"] == "ready"
    surviving = _fetch_artifact(database_url, artifact_id)
    assert surviving["status"] == before_claim["status"]
    assert surviving["deleted_at"] is None
    assert target_dump.read_bytes() == dump_bytes
    assert _sha256(target_dump) == surviving["checksum_sha256"]


def test_prune_keeps_expired_pinned_snapshot_and_deletes_unpinned(
    drill_environment: dict[str, Any],  # noqa: F811
) -> None:
    """A pin written before prune survives cleanup while the unpinned point goes."""
    environment = drill_environment["environment"]
    database_url = drill_environment["database_url"]
    pinned = _capture(environment)
    unpinned = _capture(environment)
    newest = _capture(environment)
    pinned_id = str(pinned["snapshot_id"])
    unpinned_id = str(unpinned["snapshot_id"])
    pinned_artifact_id = int(pinned["authoritative_dump"]["artifact_id"])
    unpinned_artifact_id = int(unpinned["authoritative_dump"]["artifact_id"])
    pinned_dump, pinned_root = _report_paths(pinned)
    unpinned_dump, unpinned_root = _report_paths(unpinned)

    _age_snapshot(database_url, pinned_id, pinned_artifact_id)
    _age_snapshot(database_url, unpinned_id, unpinned_artifact_id)
    pin_result = _pin(environment, pinned_id)
    assert pin_result.returncode == 0, pin_result.stdout + pin_result.stderr
    assert json.loads(pin_result.stdout)["rollback_pin"]["active"] is True
    pinned_checksum = pinned["authoritative_dump"]["checksum_sha256"]

    pruned = _run_prune(environment)
    assert pruned.returncode == 0, pruned.stdout + pruned.stderr
    assert "Pruned 1 expired backup artifact(s)" in pruned.stdout

    pinned_snapshot = _fetch_snapshot(database_url, pinned_id)
    assert pinned_snapshot["status"] == "ready"
    assert pinned_snapshot["rollback_pin_expires_at"] is not None
    assert pinned_snapshot["rollback_pin_reason"] == "maintenance rehearsal"
    assert pinned_dump.is_file()
    assert _sha256(pinned_dump) == pinned_checksum
    assert pinned_root.is_dir()

    assert _fetch_snapshot(database_url, unpinned_id)["status"] == "deleted"
    assert _fetch_artifact(database_url, unpinned_artifact_id)["status"] == "deleted"
    assert not unpinned_dump.exists()
    assert not unpinned_root.exists()
    assert (
        _fetch_snapshot(database_url, str(newest["snapshot_id"]))["status"] == "ready"
    )


def test_failed_remote_deletion_retry_preserves_last_recoverable_copy(
    drill_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """A partial remote failure leaves the point and newest dump readable for retry."""
    environment = drill_environment["environment"]
    database_url = drill_environment["database_url"]
    target = _capture(environment)
    newest = _capture(environment)
    target_id = str(target["snapshot_id"])
    artifact_id = int(target["authoritative_dump"]["artifact_id"])
    target_dump, target_root = _report_paths(target)
    newest_dump, newest_root = _report_paths(newest)
    newest_checksum = newest["authoritative_dump"]["checksum_sha256"]
    newest_bytes = newest_dump.read_bytes()

    _age_snapshot(database_url, target_id, artifact_id)
    keys = _install_remote_descriptors(
        database_url,
        target_id,
        artifact_id,
        sidecar_key="rehearsal-a-sidecar",
        database_key="rehearsal-b-database",
        artifact_key="rehearsal-z-artifact",
    )
    log_path = tmp_path / "prune-retry.jsonl"
    fail_key = "rehearsal-b-database"
    fail_environment = _with_sitecustomize(
        environment,
        tmp_path,
        tag="prune-fail",
        remote_log=log_path,
        fail_key=fail_key,
    )

    failed = _run_prune(fail_environment)
    assert failed.returncode != 0
    assert "simulated remote deletion failure" in (failed.stdout + failed.stderr)
    assert _deleted_remote_keys(log_path) == {"rehearsal-a-sidecar"}
    assert any(
        event["event"] == "failed" and event["key"] == fail_key
        for event in _remote_events(log_path)
    )
    assert _fetch_snapshot(database_url, target_id)["status"] == "deleted"
    assert _fetch_artifact(database_url, artifact_id)["status"] == "ready"
    assert _fetch_artifact(database_url, artifact_id)["deleted_at"] is None
    assert target_dump.is_file()
    assert target_root.is_dir()
    assert (
        _fetch_snapshot(database_url, str(newest["snapshot_id"]))["status"] == "ready"
    )
    assert newest_dump.read_bytes() == newest_bytes
    assert _sha256(newest_dump) == newest_checksum

    retry_environment = _with_sitecustomize(
        environment,
        tmp_path,
        tag="prune-retry",
        remote_log=log_path,
    )
    retried = _run_prune(retry_environment)
    assert retried.returncode == 0, retried.stdout + retried.stderr
    assert "Pruned 1 expired backup artifact(s)" in retried.stdout
    assert _fetch_snapshot(database_url, target_id)["status"] == "deleted"
    assert _fetch_artifact(database_url, artifact_id)["status"] == "deleted"
    assert not target_dump.exists()
    assert not target_root.exists()
    assert _deleted_remote_keys(log_path) == set(keys)
    assert (
        _fetch_snapshot(database_url, str(newest["snapshot_id"]))["status"] == "ready"
    )
    assert newest_dump.read_bytes() == newest_bytes
    assert _sha256(newest_dump) == newest_checksum
    assert newest_root.is_dir()


def test_overlapping_restore_is_refused_without_target_or_catalog_change(
    drill_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """A competing restore is refused busy while the first holds the boundary."""
    environment = drill_environment["environment"]
    database_url = drill_environment["database_url"]
    report = _capture(environment)
    artifact_id = int(report["authoritative_dump"]["artifact_id"])
    filename = str(report["authoritative_dump"]["filename"])
    snapshot_id = str(report["snapshot_id"])
    _seed_project_note(database_url, title="target-only note")

    ready_marker = tmp_path / "restore-ready.marker"
    release_marker = tmp_path / "restore-release.marker"
    paused_environment = _with_sitecustomize(
        environment,
        tmp_path,
        tag="restore-pause",
        restore_ready_marker=ready_marker,
        restore_release_marker=release_marker,
    )
    process, stdout_path, stderr_path = _start_django(
        _restore_command(artifact_id, filename),
        environment=paused_environment,
        tmp_path=tmp_path,
        tag="restore-first",
        pgappname="qs-rehearsal-restore",
    )
    try:
        _wait_for_marker(
            ready_marker,
            process,
            stdout_path,
            stderr_path,
            description="restore validation pause",
        )
        frozen_titles = _project_note_titles(database_url)
        assert frozen_titles == ["captured note", "target-only note"]
        frozen_snapshot = _fetch_snapshot(database_url, snapshot_id)
        frozen_artifact = _fetch_artifact(database_url, artifact_id)

        competing = _run_django(
            _restore_command(artifact_id, filename),
            environment=environment,
        )
        assert competing.returncode != 0
        assert "backup maintenance operation is already in progress" in (
            competing.stdout + competing.stderr
        )
        assert _project_note_titles(database_url) == frozen_titles
        assert _fetch_snapshot(database_url, snapshot_id) == frozen_snapshot
        assert _fetch_artifact(database_url, artifact_id) == frozen_artifact
    finally:
        release_marker.write_text("release", encoding="utf-8")

    completed = _finish_process(process, stdout_path, stderr_path)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert _project_note_titles(database_url) == ["captured note"]


def test_cross_target_restore_contends_on_the_catalog_boundary(
    drill_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """A cross-source restore contends on the same catalog boundary."""
    environment = drill_environment["environment"]
    database_url = drill_environment["database_url"]
    report = _capture(environment)
    artifact_id = int(report["authoritative_dump"]["artifact_id"])
    filename = str(report["authoritative_dump"]["filename"])
    metadata = dict(_fetch_artifact(database_url, artifact_id)["metadata_json"])
    metadata["source_database_identity"] = dict(_OTHER_SOURCE_IDENTITY)
    metadata.setdefault("source_purge_history", [])
    _update_artifact_metadata(database_url, artifact_id, metadata)
    _seed_project_note(database_url, title="target-only note")

    ready_marker = tmp_path / "cross-restore-ready.marker"
    release_marker = tmp_path / "cross-restore-release.marker"
    paused_environment = _with_sitecustomize(
        environment,
        tmp_path,
        tag="cross-restore-pause",
        restore_ready_marker=ready_marker,
        restore_release_marker=release_marker,
    )
    cross_arguments = _restore_command(
        artifact_id,
        filename,
        extra_args=["--source-lost", _OTHER_SOURCE_IDENTITY["name"]],
    )
    process, stdout_path, stderr_path = _start_django(
        cross_arguments,
        environment=paused_environment,
        tmp_path=tmp_path,
        tag="cross-restore-first",
        pgappname="qs-rehearsal-cross-restore",
    )
    try:
        _wait_for_marker(
            ready_marker,
            process,
            stdout_path,
            stderr_path,
            description="cross-target restore pause",
        )
        frozen_titles = _project_note_titles(database_url)
        frozen_snapshot = _fetch_snapshot(database_url, str(report["snapshot_id"]))
        frozen_artifact = _fetch_artifact(database_url, artifact_id)

        competing = _run_django(
            _restore_command(artifact_id, filename),
            environment=environment,
        )
        assert competing.returncode != 0
        assert "backup maintenance operation is already in progress" in (
            competing.stdout + competing.stderr
        )
        assert _project_note_titles(database_url) == frozen_titles
        assert (
            _fetch_snapshot(database_url, str(report["snapshot_id"])) == frozen_snapshot
        )
        assert _fetch_artifact(database_url, artifact_id) == frozen_artifact
    finally:
        release_marker.write_text("release", encoding="utf-8")

    completed = _finish_process(process, stdout_path, stderr_path)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert _project_note_titles(database_url) == ["captured note"]


def test_cross_target_restore_contends_with_source_catalog_prune(
    replacement_target_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """A real cross-destination restore holds the declared source catalog boundary."""
    source_url = replacement_target_environment["source_url"]
    target_url = replacement_target_environment["target_url"]
    source_environment = replacement_target_environment["source_environment"]
    target_environment = replacement_target_environment["target_environment"]
    target = _capture(source_environment)
    _capture(source_environment)
    snapshot_id = str(target["snapshot_id"])
    artifact_id = int(target["authoritative_dump"]["artifact_id"])
    filename = str(target["authoritative_dump"]["filename"])
    archive = Path(target["authoritative_dump"]["local_path"])
    row = _capture_row(source_url, artifact_id)
    _install_artifact(
        target_environment,
        pk=artifact_id,
        row=row,
        archive=archive,
    )
    _age_snapshot(source_url, snapshot_id, artifact_id)
    _seed_project_note(target_url, title="target-only note")
    source_snapshot_before = _fetch_snapshot(source_url, snapshot_id)
    source_artifact_before = _fetch_artifact(source_url, artifact_id)
    target_titles_before = _project_note_titles(target_url)

    ready_marker = tmp_path / "cross-target-ready.marker"
    release_marker = tmp_path / "cross-target-release.marker"
    paused_environment = _with_sitecustomize(
        target_environment,
        tmp_path,
        tag="cross-target-pause",
        restore_ready_marker=ready_marker,
        restore_release_marker=release_marker,
    )
    paused_environment["QS_BACKUPS_SOURCE_DB_URL"] = source_url
    process, stdout_path, stderr_path = _start_django(
        _restore_command(artifact_id, filename),
        environment=paused_environment,
        tmp_path=tmp_path,
        tag="cross-target-first",
        pgappname="qs-rehearsal-cross-target",
    )
    try:
        _wait_for_marker(
            ready_marker,
            process,
            stdout_path,
            stderr_path,
            description="cross-target restore pause",
        )
        prune = _run_prune(source_environment)
        assert prune.returncode != 0
        assert "backup maintenance operation is already in progress" in (
            prune.stdout + prune.stderr
        )
        assert archive.is_file()
        assert _fetch_snapshot(source_url, snapshot_id) == source_snapshot_before
        assert _fetch_artifact(source_url, artifact_id) == source_artifact_before
        assert _project_note_titles(target_url) == target_titles_before
    finally:
        release_marker.write_text("release", encoding="utf-8")

    completed = _finish_process(process, stdout_path, stderr_path)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert _project_note_titles(target_url) == ["captured note"]
    assert archive.is_file()
    assert _fetch_snapshot(source_url, snapshot_id)["status"] == "ready"


def test_cross_target_snapshot_restore_refuses_source_busy_before_materialization(
    replacement_target_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """A snapshot-ID restore takes the source lease before reading source bytes."""
    source_url = replacement_target_environment["source_url"]
    target_url = replacement_target_environment["target_url"]
    source_environment = replacement_target_environment["source_environment"]
    target_environment = replacement_target_environment["target_environment"]
    target = _capture(source_environment)
    _capture(source_environment)
    snapshot_id = str(target["snapshot_id"])
    artifact_id = int(target["authoritative_dump"]["artifact_id"])
    filename = str(target["authoritative_dump"]["filename"])
    _age_snapshot(source_url, snapshot_id, artifact_id)
    pause_key = "rehearsal-snapshot-sidecar"
    _install_remote_descriptors(
        source_url,
        snapshot_id,
        artifact_id,
        sidecar_key=pause_key,
        database_key="rehearsal-snapshot-database",
        artifact_key="rehearsal-snapshot-artifact",
    )
    source_snapshot = _fetch_snapshot(source_url, snapshot_id)
    row = _capture_row(source_url, artifact_id)
    _install_artifact(
        target_environment,
        pk=artifact_id,
        row=row,
        archive=tmp_path / "missing-target-source.dump",
    )
    _install_snapshot(
        target_environment,
        snapshot_id=snapshot_id,
        artifact_id=artifact_id,
        local_root_path=str(source_snapshot["local_root_path"]),
        descriptors=source_snapshot["child_descriptors_json"],
    )
    _seed_project_note(target_url, title="target-only note")
    target_titles_before = _project_note_titles(target_url)
    target_snapshot_before = _fetch_snapshot(target_url, snapshot_id)
    target_artifact_before = _fetch_artifact(target_url, artifact_id)

    prune_log = tmp_path / "snapshot-prune-remote.jsonl"
    prune_ready = tmp_path / "snapshot-prune-ready.marker"
    prune_release = tmp_path / "snapshot-prune-release.marker"
    prune_environment = _with_sitecustomize(
        source_environment,
        tmp_path,
        tag="snapshot-prune",
        remote_log=prune_log,
        pause_key=pause_key,
        ready_marker=prune_ready,
        release_marker=prune_release,
    )
    process, stdout_path, stderr_path = _start_django(
        ["quickscale_backups_prune"],
        environment=prune_environment,
        tmp_path=tmp_path,
        tag="snapshot-prune-paused",
        pgappname="qs-rehearsal-snapshot-prune",
    )
    materialize_log = tmp_path / "snapshot-restore-materialize.jsonl"
    try:
        _wait_for_marker(
            prune_ready,
            process,
            stdout_path,
            stderr_path,
            description="source prune remote deletion pause",
        )
        restore_environment = _with_sitecustomize(
            target_environment,
            tmp_path,
            tag="snapshot-target-restore",
            materialize_log=materialize_log,
        )
        restore_environment["QS_BACKUPS_SOURCE_DB_URL"] = source_url
        refused = _run_django(
            _restore_snapshot_command(snapshot_id, filename),
            environment=restore_environment,
        )
        assert refused.returncode != 0
        assert "backup maintenance operation is already in progress" in (
            refused.stdout + refused.stderr
        )
        assert _remote_events(materialize_log) == []
        assert _fetch_snapshot(target_url, snapshot_id) == target_snapshot_before
        assert _fetch_artifact(target_url, artifact_id) == target_artifact_before
        assert _project_note_titles(target_url) == target_titles_before
    finally:
        prune_release.write_text("release", encoding="utf-8")

    completed = _finish_process(process, stdout_path, stderr_path)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert _fetch_snapshot(target_url, snapshot_id) == target_snapshot_before
    assert _fetch_artifact(target_url, artifact_id) == target_artifact_before
    assert _project_note_titles(target_url) == target_titles_before
    assert _remote_events(materialize_log) == []


def test_snapshot_restore_invalid_source_proof_refuses_before_materialization(
    replacement_target_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """Invalid source proof and a missing declaration refuse before source bytes."""
    source_url = replacement_target_environment["source_url"]
    target_url = replacement_target_environment["target_url"]
    source_environment = replacement_target_environment["source_environment"]
    target_environment = replacement_target_environment["target_environment"]
    target = _capture(source_environment)
    snapshot_id = str(target["snapshot_id"])
    artifact_id = int(target["authoritative_dump"]["artifact_id"])
    filename = str(target["authoritative_dump"]["filename"])
    _install_remote_descriptors(
        source_url,
        snapshot_id,
        artifact_id,
        sidecar_key="rehearsal-invalid-sidecar",
        database_key="rehearsal-invalid-database",
        artifact_key="rehearsal-invalid-artifact",
    )
    source_snapshot = _fetch_snapshot(source_url, snapshot_id)
    row = _capture_row(source_url, artifact_id)
    _install_artifact(
        target_environment,
        pk=artifact_id,
        row=row,
        archive=tmp_path / "missing-invalid-source.dump",
    )
    _install_snapshot(
        target_environment,
        snapshot_id=snapshot_id,
        artifact_id=artifact_id,
        local_root_path=str(source_snapshot["local_root_path"]),
        descriptors=source_snapshot["child_descriptors_json"],
    )
    target_artifact = _fetch_artifact(target_url, artifact_id)
    original_metadata = dict(target_artifact["metadata_json"])
    malformed_metadata = dict(original_metadata)
    malformed_identity = dict(malformed_metadata["source_database_identity"])
    malformed_identity.pop("name")
    malformed_metadata["source_database_identity"] = malformed_identity
    _update_artifact_metadata(target_url, artifact_id, malformed_metadata)
    malformed_artifact_before = _fetch_artifact(target_url, artifact_id)
    malformed_snapshot_before = _fetch_snapshot(target_url, snapshot_id)

    malformed_log = tmp_path / "invalid-proof-materialize.jsonl"
    malformed_environment = _with_sitecustomize(
        target_environment,
        tmp_path,
        tag="invalid-proof-restore",
        materialize_log=malformed_log,
    )
    malformed = _run_django(
        _restore_snapshot_command(snapshot_id, filename),
        environment=malformed_environment,
    )
    assert malformed.returncode != 0
    assert "source database identity has no string 'name' component" in (
        malformed.stdout + malformed.stderr
    )
    assert _remote_events(malformed_log) == []
    assert _fetch_snapshot(target_url, snapshot_id) == malformed_snapshot_before
    assert _fetch_artifact(target_url, artifact_id) == malformed_artifact_before

    _update_artifact_metadata(target_url, artifact_id, original_metadata)
    valid_artifact_before = _fetch_artifact(target_url, artifact_id)
    missing_log = tmp_path / "missing-declaration-materialize.jsonl"
    missing_environment = _with_sitecustomize(
        target_environment,
        tmp_path,
        tag="missing-declaration-restore",
        materialize_log=missing_log,
    )
    missing = _run_django(
        _restore_snapshot_command(snapshot_id, filename),
        environment=missing_environment,
    )
    assert missing.returncode != 0
    assert "QS_BACKUPS_SOURCE_DB_URL" in (missing.stdout + missing.stderr)
    assert _remote_events(missing_log) == []
    assert _fetch_snapshot(target_url, snapshot_id) == malformed_snapshot_before
    assert _fetch_artifact(target_url, artifact_id) == valid_artifact_before


def test_copied_catalog_prune_leaves_foreign_owned_archive_to_its_owner(
    replacement_target_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """Prune in a copied catalog never expires the source catalog's archive.

    Local retention and pin state cannot prove the owning catalog's pin or
    last-recovery protections, so the copied point is left to its owner even
    after the source lease is free.
    """
    source_url = replacement_target_environment["source_url"]
    target_url = replacement_target_environment["target_url"]
    source_environment = replacement_target_environment["source_environment"]
    target_environment = replacement_target_environment["target_environment"]
    source_capture = _capture(source_environment)
    snapshot_id = str(source_capture["snapshot_id"])
    artifact_id = int(source_capture["authoritative_dump"]["artifact_id"])
    filename = str(source_capture["authoritative_dump"]["filename"])
    archive = Path(source_capture["authoritative_dump"]["local_path"])
    archive_bytes = archive.read_bytes()
    row = _capture_row(source_url, artifact_id)
    copied_pk = artifact_id + 1000
    _install_artifact(
        target_environment,
        pk=copied_pk,
        row=row,
        archive=archive,
    )
    _age_snapshot(target_url, snapshot_id, copied_pk)
    newer_target = _capture(target_environment)
    newer_dump, _ = _report_paths(newer_target)
    copied_before = _fetch_artifact(target_url, copied_pk)

    restore_ready = tmp_path / "source-restore-ready.marker"
    restore_release = tmp_path / "source-restore-release.marker"
    paused_environment = _with_sitecustomize(
        source_environment,
        tmp_path,
        tag="source-restore-hold",
        restore_ready_marker=restore_ready,
        restore_release_marker=restore_release,
    )
    process, stdout_path, stderr_path = _start_django(
        _restore_command(artifact_id, filename),
        environment=paused_environment,
        tmp_path=tmp_path,
        tag="source-restore-holding",
        pgappname="qs-rehearsal-source-holding",
    )
    try:
        _wait_for_marker(
            restore_ready,
            process,
            stdout_path,
            stderr_path,
            description="source restore pause",
        )
        prune_environment = {
            **target_environment,
            "QS_BACKUPS_SOURCE_DB_URL": source_url,
        }
        pruned = _run_django(
            ["quickscale_backups_prune"],
            environment=prune_environment,
        )
        assert pruned.returncode == 0, pruned.stdout + pruned.stderr
        assert "Pruned 0 expired backup artifact(s)" in pruned.stdout
        assert archive.is_file()
        assert archive.read_bytes() == archive_bytes
        assert _fetch_artifact(target_url, copied_pk) == copied_before
        assert newer_dump.is_file()
        assert (
            _fetch_artifact(
                target_url,
                int(newer_target["authoritative_dump"]["artifact_id"]),
            )["status"]
            == "ready"
        )
    finally:
        restore_release.write_text("release", encoding="utf-8")

    completed = _finish_process(process, stdout_path, stderr_path)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert archive.is_file()
    assert archive.read_bytes() == archive_bytes
    assert _fetch_artifact(target_url, copied_pk) == copied_before

    pinned = _pin(source_environment, snapshot_id)
    assert pinned.returncode == 0, pinned.stdout + pinned.stderr
    retried = _run_django(
        ["quickscale_backups_prune"],
        environment={
            **target_environment,
            "QS_BACKUPS_SOURCE_DB_URL": source_url,
        },
    )
    assert retried.returncode == 0, retried.stdout + retried.stderr
    assert "Pruned 0 expired backup artifact(s)" in retried.stdout
    owner_snapshot = _fetch_snapshot(source_url, snapshot_id)
    assert owner_snapshot["status"] == "ready"
    assert owner_snapshot["rollback_pin_reason"] == "maintenance rehearsal"
    assert archive.is_file()
    assert archive.read_bytes() == archive_bytes
    assert _fetch_artifact(target_url, copied_pk) == copied_before


def test_copied_snapshot_without_artifact_link_refuses_storage_deletion(
    replacement_target_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """An unlinked copied snapshot must not delete another catalog's storage."""
    source_url = replacement_target_environment["source_url"]
    target_url = replacement_target_environment["target_url"]
    source_environment = replacement_target_environment["source_environment"]
    target_environment = replacement_target_environment["target_environment"]
    source_capture = _capture(source_environment)
    snapshot_id = str(source_capture["snapshot_id"])
    artifact_id = int(source_capture["authoritative_dump"]["artifact_id"])
    filename = str(source_capture["authoritative_dump"]["filename"])
    archive = Path(source_capture["authoritative_dump"]["local_path"])
    archive_bytes = archive.read_bytes()
    source_snapshot = _fetch_snapshot(source_url, snapshot_id)
    _capture(target_environment)
    _install_snapshot(
        target_environment,
        snapshot_id=snapshot_id,
        artifact_id=None,
        local_root_path=str(source_snapshot["local_root_path"]),
        descriptors=source_snapshot["child_descriptors_json"],
    )
    _age_snapshot(target_url, snapshot_id, 0)
    copied_before = _fetch_snapshot(target_url, snapshot_id)

    restore_ready = tmp_path / "unlinked-restore-ready.marker"
    restore_release = tmp_path / "unlinked-restore-release.marker"
    paused_environment = _with_sitecustomize(
        source_environment,
        tmp_path,
        tag="unlinked-source-restore",
        restore_ready_marker=restore_ready,
        restore_release_marker=restore_release,
    )
    process, stdout_path, stderr_path = _start_django(
        _restore_command(artifact_id, filename),
        environment=paused_environment,
        tmp_path=tmp_path,
        tag="unlinked-source-holding",
        pgappname="qs-rehearsal-unlinked-holding",
    )
    try:
        _wait_for_marker(
            restore_ready,
            process,
            stdout_path,
            stderr_path,
            description="unlinked source restore pause",
        )
        pruned = _run_django(
            ["quickscale_backups_prune"],
            environment={
                **target_environment,
                "QS_BACKUPS_SOURCE_DB_URL": source_url,
            },
        )
        assert pruned.returncode != 0
        assert "no linked authoritative artifact" in (pruned.stdout + pruned.stderr)
        assert archive.is_file()
        assert archive.read_bytes() == archive_bytes
        assert _fetch_snapshot(target_url, snapshot_id) == copied_before
    finally:
        restore_release.write_text("release", encoding="utf-8")

    completed = _finish_process(process, stdout_path, stderr_path)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert archive.is_file()
    assert archive.read_bytes() == archive_bytes
    assert _fetch_snapshot(target_url, snapshot_id) == copied_before


def test_dispatch_claim_does_not_make_last_complete_snapshot_prunable(
    drill_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """A transient RESTORING claim never lets retention drop the last complete point."""
    del tmp_path
    environment = drill_environment["environment"]
    database_url = drill_environment["database_url"]
    complete = _capture(environment)
    complete_snapshot_id = str(complete["snapshot_id"])
    complete_artifact_id = int(complete["authoritative_dump"]["artifact_id"])
    complete_dump = Path(complete["authoritative_dump"]["local_path"])
    complete_bytes = complete_dump.read_bytes()
    complete_checksum = complete["authoritative_dump"]["checksum_sha256"]
    newer = _capture(environment)
    _mark_newer_capture_incomplete(
        database_url,
        str(newer["snapshot_id"]),
        int(newer["authoritative_dump"]["artifact_id"]),
    )
    _age_snapshot(database_url, complete_snapshot_id, complete_artifact_id)
    claimed = _run_django(
        [
            "shell",
            "-c",
            (
                "from quickscale_modules_backups.models import BackupArtifact; "
                "from quickscale_modules_backups.services import _atomic_claim_restore; "
                f"artifact = BackupArtifact.objects.get(pk={complete_artifact_id}); "
                "assert _atomic_claim_restore(artifact)"
            ),
        ],
        environment=environment,
    )
    assert claimed.returncode == 0, claimed.stdout + claimed.stderr

    pruned = _run_prune(environment)
    assert pruned.returncode == 0, pruned.stdout + pruned.stderr
    assert _fetch_snapshot(database_url, complete_snapshot_id)["status"] == "ready"
    assert _fetch_artifact(database_url, complete_artifact_id)["status"] == "restoring"
    assert complete_dump.is_file()
    assert complete_dump.read_bytes() == complete_bytes
    assert _sha256(complete_dump) == complete_checksum


def test_claim_on_failed_newer_dump_does_not_displace_intact_recovery_point(
    drill_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """A retry claim on a failed newer dump keeps the older intact snapshot."""
    del tmp_path
    environment = drill_environment["environment"]
    database_url = drill_environment["database_url"]
    intact = _capture(environment)
    intact_snapshot_id = str(intact["snapshot_id"])
    intact_artifact_id = int(intact["authoritative_dump"]["artifact_id"])
    intact_dump = Path(intact["authoritative_dump"]["local_path"])
    intact_bytes = intact_dump.read_bytes()
    intact_checksum = intact["authoritative_dump"]["checksum_sha256"]
    newer = _capture(environment)
    newer_artifact_id = int(newer["authoritative_dump"]["artifact_id"])
    _mark_artifact_status(database_url, newer_artifact_id, "failed")
    _age_snapshot(database_url, intact_snapshot_id, intact_artifact_id)
    claimed = _run_django(
        [
            "shell",
            "-c",
            (
                "from quickscale_modules_backups.models import BackupArtifact; "
                "from quickscale_modules_backups.services import _atomic_claim_restore; "
                f"artifact = BackupArtifact.objects.get(pk={newer_artifact_id}); "
                "assert _atomic_claim_restore(artifact)"
            ),
        ],
        environment=environment,
    )
    assert claimed.returncode == 0, claimed.stdout + claimed.stderr

    pruned = _run_prune(environment)
    assert pruned.returncode == 0, pruned.stdout + pruned.stderr
    assert _fetch_snapshot(database_url, intact_snapshot_id)["status"] == "ready"
    assert _fetch_artifact(database_url, intact_artifact_id)["status"] == "ready"
    assert intact_dump.is_file()
    assert intact_dump.read_bytes() == intact_bytes
    assert _sha256(intact_dump) == intact_checksum


def test_unprovable_source_identity_refuses_before_target_mutation(
    drill_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """Malformed identity and a mismatched declaration refuse with target intact."""
    environment = drill_environment["environment"]
    database_url = drill_environment["database_url"]
    report = _capture(environment)
    artifact_id = int(report["authoritative_dump"]["artifact_id"])
    filename = str(report["authoritative_dump"]["filename"])
    snapshot_id = str(report["snapshot_id"])
    _seed_project_note(database_url, title="target-only note")
    baseline_titles = _project_note_titles(database_url)
    baseline_snapshot = _fetch_snapshot(database_url, snapshot_id)
    baseline_artifact = _fetch_artifact(database_url, artifact_id)

    metadata = dict(baseline_artifact["metadata_json"])
    malformed_identity = dict(_OTHER_SOURCE_IDENTITY)
    malformed_identity.pop("name")
    metadata["source_database_identity"] = malformed_identity
    metadata["source_purge_history"] = []
    _update_artifact_metadata(database_url, artifact_id, metadata)
    malformed_artifact = _fetch_artifact(database_url, artifact_id)

    malformed = _run_django(
        _restore_command(artifact_id, filename),
        environment=environment,
    )
    assert malformed.returncode != 0
    assert "source database identity has no string 'name' component" in (
        malformed.stdout + malformed.stderr
    )
    assert _project_note_titles(database_url) == baseline_titles
    assert _fetch_snapshot(database_url, snapshot_id) == baseline_snapshot
    assert _fetch_artifact(database_url, artifact_id) == malformed_artifact

    mismatched_metadata = dict(malformed_artifact["metadata_json"])
    mismatched_metadata["source_database_identity"] = dict(_OTHER_SOURCE_IDENTITY)
    mismatched_metadata["source_purge_history"] = []
    _update_artifact_metadata(database_url, artifact_id, mismatched_metadata)
    mismatched_artifact = _fetch_artifact(database_url, artifact_id)
    mismatched_environment = {
        **environment,
        "QS_BACKUPS_SOURCE_DB_URL": database_url,
    }
    mismatched = _run_django(
        _restore_command(artifact_id, filename),
        environment=mismatched_environment,
    )
    assert mismatched.returncode != 0
    assert "was captured from database 'other_source_db'" in (
        mismatched.stdout + mismatched.stderr
    )
    assert _project_note_titles(database_url) == baseline_titles
    assert _fetch_snapshot(database_url, snapshot_id) == baseline_snapshot
    assert _fetch_artifact(database_url, artifact_id) == mismatched_artifact


def test_cross_target_artifact_restore_refuses_point_retired_by_interrupted_prune(
    replacement_target_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """An artifact-only copied row still refuses after owner snapshot retirement.

    The destination has no snapshot link, so admission-by-artifact must
    consult the owning catalog's linked snapshot: the interrupted source
    prune tombstoned it while the owner artifact row still reads ready.
    """
    source_url = replacement_target_environment["source_url"]
    target_url = replacement_target_environment["target_url"]
    source_environment = replacement_target_environment["source_environment"]
    target_environment = replacement_target_environment["target_environment"]
    target = _capture(source_environment)
    _capture(source_environment)
    snapshot_id = str(target["snapshot_id"])
    artifact_id = int(target["authoritative_dump"]["artifact_id"])
    filename = str(target["authoritative_dump"]["filename"])
    archive = Path(target["authoritative_dump"]["local_path"])
    _age_snapshot(source_url, snapshot_id, artifact_id)
    _install_remote_descriptors(
        source_url,
        snapshot_id,
        artifact_id,
        sidecar_key="rehearsal-artifact-only-sidecar",
        database_key="rehearsal-artifact-only-database",
        artifact_key="rehearsal-artifact-only-artifact",
    )
    row = _capture_row(source_url, artifact_id)
    _install_artifact(
        target_environment,
        pk=artifact_id,
        row=row,
        archive=tmp_path / "missing-artifact-only-source.dump",
    )
    _seed_project_note(target_url, title="target-only note")
    target_titles_before = _project_note_titles(target_url)
    target_artifact_before = _fetch_artifact(target_url, artifact_id)

    prune_log = tmp_path / "artifact-only-prune-remote.jsonl"
    failing_environment = _with_sitecustomize(
        source_environment,
        tmp_path,
        tag="artifact-only-prune-fail",
        remote_log=prune_log,
        fail_key="rehearsal-artifact-only-database",
    )
    failed_prune = _run_prune(failing_environment)
    assert failed_prune.returncode != 0
    assert _fetch_snapshot(source_url, snapshot_id)["status"] == "deleted"
    assert _fetch_artifact(source_url, artifact_id)["status"] == "ready"
    assert archive.is_file()

    materialize_log = tmp_path / "artifact-only-materialize.jsonl"

    def run_target_restore(tag: str) -> subprocess.CompletedProcess[str]:
        restore_environment = _with_sitecustomize(
            target_environment,
            tmp_path,
            tag=tag,
            materialize_log=materialize_log,
        )
        restore_environment["QS_BACKUPS_SOURCE_DB_URL"] = source_url
        return _run_django(
            _restore_command(artifact_id, filename),
            environment=restore_environment,
        )

    refused = run_target_restore("artifact-only-restore")
    assert refused.returncode != 0
    assert "deleted or pruned in its owning catalog" in (
        refused.stdout + refused.stderr
    )
    assert _remote_events(materialize_log) == []
    assert _fetch_artifact(target_url, artifact_id) == target_artifact_before
    assert _project_note_titles(target_url) == target_titles_before
    assert archive.is_file()

    retry_environment = _with_sitecustomize(
        source_environment,
        tmp_path,
        tag="artifact-only-prune-retry",
        remote_log=prune_log,
    )
    retried_prune = _run_prune(retry_environment)
    assert retried_prune.returncode == 0, retried_prune.stdout + retried_prune.stderr

    refused_again = run_target_restore("artifact-only-restore-retry")
    assert refused_again.returncode != 0
    assert "deleted or pruned in its owning catalog" in (
        refused_again.stdout + refused_again.stderr
    )
    assert _remote_events(materialize_log) == []
    assert _fetch_artifact(target_url, artifact_id) == target_artifact_before
    assert _project_note_titles(target_url) == target_titles_before

    # With no usable checksum locator, admission refuses before any
    # archive access instead of skipping the owner proof.
    locator_connection = psycopg2.connect(target_url)
    locator_connection.autocommit = True
    try:
        with locator_connection.cursor() as cursor:
            cursor.execute(
                "UPDATE quickscale_backups_backupartifact "
                "SET checksum_sha256 = '' WHERE id = %s",
                (artifact_id,),
            )
    finally:
        locator_connection.close()
    refused_incomplete = run_target_restore("artifact-only-restore-incomplete")
    assert refused_incomplete.returncode != 0
    assert "locator is incomplete" in (
        refused_incomplete.stdout + refused_incomplete.stderr
    )
    assert _remote_events(materialize_log) == []
    assert _project_note_titles(target_url) == target_titles_before


def test_saved_report_restore_refuses_point_retired_by_interrupted_source_prune(
    replacement_target_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """A saved report with no destination row still proves owner liveness.

    The adapter falls back to file mode when the snapshot is absent from
    the target catalog; the report's point locators must still refuse a
    point the interrupted owner prune already retired.
    """
    source_url = replacement_target_environment["source_url"]
    target_url = replacement_target_environment["target_url"]
    source_environment = replacement_target_environment["source_environment"]
    target_environment = replacement_target_environment["target_environment"]
    report = _capture(source_environment)
    _capture(source_environment)
    snapshot_id = str(report["snapshot_id"])
    artifact_id = int(report["authoritative_dump"]["artifact_id"])
    archive = Path(report["authoritative_dump"]["local_path"])
    _age_snapshot(source_url, snapshot_id, artifact_id)
    _install_remote_descriptors(
        source_url,
        snapshot_id,
        artifact_id,
        sidecar_key="rehearsal-saved-report-sidecar",
        database_key="rehearsal-saved-report-database",
        artifact_key="rehearsal-saved-report-artifact",
    )
    _seed_project_note(target_url, title="target-only note")
    target_titles_before = _project_note_titles(target_url)

    prune_log = tmp_path / "saved-report-prune-remote.jsonl"
    failing_environment = _with_sitecustomize(
        source_environment,
        tmp_path,
        tag="saved-report-prune-fail",
        remote_log=prune_log,
        fail_key="rehearsal-saved-report-database",
    )
    failed_prune = _run_prune(failing_environment)
    assert failed_prune.returncode != 0
    assert _fetch_snapshot(source_url, snapshot_id)["status"] == "deleted"
    assert _fetch_artifact(source_url, artifact_id)["status"] == "ready"
    assert archive.is_file()

    materialize_log = tmp_path / "saved-report-materialize.jsonl"
    execute_log = tmp_path / "saved-report-execute.jsonl"
    restore_environment = _with_sitecustomize(
        target_environment,
        tmp_path,
        tag="saved-report-restore",
        materialize_log=materialize_log,
        execute_log=execute_log,
    )
    restore_environment["QS_BACKUPS_SOURCE_DB_URL"] = source_url
    restore_environment["_QS_DRILL_REPORT"] = json.dumps(report)
    refused = _run_django(
        [
            "shell",
            "-c",
            (
                "import json, os; "
                "from quickscale_core.dr_engine.adapter import execute_database_restore; "
                "execute_database_restore(json.loads(os.environ['_QS_DRILL_REPORT']), allow_restore=True)"
            ),
        ],
        environment=restore_environment,
    )

    assert refused.returncode != 0
    assert "deleted or pruned in its owning catalog" in (
        refused.stdout + refused.stderr
    )
    assert _remote_events(materialize_log) == []
    assert _remote_events(execute_log) == []
    assert _project_note_titles(target_url) == target_titles_before
    assert archive.is_file()


def test_cross_target_restore_succeeds_with_least_privilege_source_reader(
    replacement_target_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """The documented read-only source role can lease, prove and restore."""
    from urllib.parse import quote, urlparse, urlunsplit

    from psycopg2 import sql as pg_sql

    source_url = replacement_target_environment["source_url"]
    target_url = replacement_target_environment["target_url"]
    source_environment = replacement_target_environment["source_environment"]
    target_environment = replacement_target_environment["target_environment"]
    target = _capture(source_environment)
    _capture(source_environment)
    snapshot_id = str(target["snapshot_id"])
    artifact_id = int(target["authoritative_dump"]["artifact_id"])
    filename = str(target["authoritative_dump"]["filename"])
    archive = Path(target["authoritative_dump"]["local_path"])
    row = _capture_row(source_url, artifact_id)
    _install_artifact(
        target_environment,
        pk=artifact_id,
        row=row,
        archive=archive,
    )
    _seed_project_note(target_url, title="target-only note")

    parsed = urlparse(source_url)
    database_name = parsed.path.lstrip("/")
    role_suffix = hashlib.sha256(str(tmp_path).encode()).hexdigest()[:12]
    role_name = f"qs_reader_{role_suffix}"
    reader_password = "reader-pass-12345"
    admin_connection = psycopg2.connect(source_url)
    admin_connection.autocommit = True
    reader_url = ""
    try:
        with admin_connection.cursor() as cursor:
            cursor.execute(
                pg_sql.SQL("DROP ROLE IF EXISTS {}").format(
                    pg_sql.Identifier(role_name)
                )
            )
            cursor.execute(
                pg_sql.SQL("CREATE ROLE {} LOGIN PASSWORD %s").format(
                    pg_sql.Identifier(role_name)
                ),
                [reader_password],
            )
            cursor.execute(
                pg_sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    pg_sql.Identifier(database_name), pg_sql.Identifier(role_name)
                )
            )
            cursor.execute(
                pg_sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(
                    pg_sql.Identifier(role_name)
                )
            )
            cursor.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                "AND (tablename LIKE '%%purge%%' OR tablename LIKE '%%tombstone%%')"
            )
            purge_tables = [str(row[0]) for row in cursor.fetchall()]
            for table_name in [
                "quickscale_backups_backupsnapshot",
                "quickscale_backups_backupartifact",
                *purge_tables,
            ]:
                cursor.execute(
                    pg_sql.SQL("GRANT SELECT ON {} TO {}").format(
                        pg_sql.Identifier(table_name), pg_sql.Identifier(role_name)
                    )
                )
        reader_url = urlunsplit(
            (
                parsed.scheme,
                f"{quote(role_name)}:{quote(reader_password)}@{parsed.hostname}:{parsed.port}",
                parsed.path,
                "",
                "",
            )
        )
        reader_probe = psycopg2.connect(reader_url)
        try:
            reader_probe.autocommit = True
            with reader_probe.cursor() as cursor:
                cursor.execute(
                    "SELECT 1 FROM quickscale_backups_backupsnapshot LIMIT 1"
                )
                cursor.fetchone()
        finally:
            reader_probe.close()
    finally:
        admin_connection.close()

    ready_marker = tmp_path / "reader-restore-ready.marker"
    release_marker = tmp_path / "reader-restore-release.marker"
    paused_environment = _with_sitecustomize(
        target_environment,
        tmp_path,
        tag="reader-restore-pause",
        restore_ready_marker=ready_marker,
        restore_release_marker=release_marker,
    )
    paused_environment["QS_BACKUPS_SOURCE_DB_URL"] = reader_url
    process, stdout_path, stderr_path = _start_django(
        _restore_command(artifact_id, filename),
        environment=paused_environment,
        tmp_path=tmp_path,
        tag="reader-restore-first",
        pgappname="qs-rehearsal-reader-restore",
    )
    try:
        _wait_for_marker(
            ready_marker,
            process,
            stdout_path,
            stderr_path,
            description="least-privilege cross-target restore pause",
        )
        prune = _run_prune(source_environment)
        assert prune.returncode != 0
        assert "backup maintenance operation is already in progress" in (
            prune.stdout + prune.stderr
        )
        assert archive.is_file()
    finally:
        release_marker.write_text("release", encoding="utf-8")

    try:
        completed = _finish_process(process, stdout_path, stderr_path)
        assert completed.returncode == 0, completed.stdout + completed.stderr
        assert _project_note_titles(target_url) == ["captured note"]
        assert archive.is_file()
        assert _fetch_snapshot(source_url, snapshot_id)["status"] == "ready"
    finally:
        cleanup = psycopg2.connect(source_url)
        cleanup.autocommit = True
        try:
            with cleanup.cursor() as cursor:
                cursor.execute(
                    pg_sql.SQL("DROP OWNED BY {}").format(pg_sql.Identifier(role_name))
                )
                cursor.execute(
                    pg_sql.SQL("DROP ROLE IF EXISTS {}").format(
                        pg_sql.Identifier(role_name)
                    )
                )
        finally:
            cleanup.close()


def test_cross_target_restore_refuses_point_retired_by_interrupted_source_prune(
    replacement_target_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """An interrupted owner prune's tombstone refuses a copied-row restore.

    The source prune tombstones the snapshot and deletes one remote
    sidecar, then fails before the database key; the lease is free again
    but the point is retired.  A restore from the copied ready row in the
    target catalog must refuse from the owning catalog's tombstone before
    any source bytes are materialized, and still refuse after the prune
    retry completes.
    """
    source_url = replacement_target_environment["source_url"]
    target_url = replacement_target_environment["target_url"]
    source_environment = replacement_target_environment["source_environment"]
    target_environment = replacement_target_environment["target_environment"]
    target = _capture(source_environment)
    _capture(source_environment)
    snapshot_id = str(target["snapshot_id"])
    artifact_id = int(target["authoritative_dump"]["artifact_id"])
    filename = str(target["authoritative_dump"]["filename"])
    archive = Path(target["authoritative_dump"]["local_path"])
    _age_snapshot(source_url, snapshot_id, artifact_id)
    _install_remote_descriptors(
        source_url,
        snapshot_id,
        artifact_id,
        sidecar_key="rehearsal-retired-sidecar",
        database_key="rehearsal-retired-database",
        artifact_key="rehearsal-retired-artifact",
    )
    source_snapshot = _fetch_snapshot(source_url, snapshot_id)
    row = _capture_row(source_url, artifact_id)
    _install_artifact(
        target_environment,
        pk=artifact_id,
        row=row,
        archive=tmp_path / "missing-retired-source.dump",
    )
    _install_snapshot(
        target_environment,
        snapshot_id=snapshot_id,
        artifact_id=artifact_id,
        local_root_path=str(source_snapshot["local_root_path"]),
        descriptors=source_snapshot["child_descriptors_json"],
    )
    _seed_project_note(target_url, title="target-only note")
    target_titles_before = _project_note_titles(target_url)
    target_snapshot_before = _fetch_snapshot(target_url, snapshot_id)
    target_artifact_before = _fetch_artifact(target_url, artifact_id)

    prune_log = tmp_path / "retired-prune-remote.jsonl"
    failing_environment = _with_sitecustomize(
        source_environment,
        tmp_path,
        tag="retired-prune-fail",
        remote_log=prune_log,
        fail_key="rehearsal-retired-database",
    )
    failed_prune = _run_prune(failing_environment)
    assert failed_prune.returncode != 0
    assert "simulated remote deletion failure" in (
        failed_prune.stdout + failed_prune.stderr
    )
    assert _fetch_snapshot(source_url, snapshot_id)["status"] == "deleted"
    assert _fetch_artifact(source_url, artifact_id)["status"] == "ready"
    assert archive.is_file()

    materialize_log = tmp_path / "retired-restore-materialize.jsonl"

    def run_target_restore(tag: str) -> subprocess.CompletedProcess[str]:
        restore_environment = _with_sitecustomize(
            target_environment,
            tmp_path,
            tag=tag,
            materialize_log=materialize_log,
        )
        restore_environment["QS_BACKUPS_SOURCE_DB_URL"] = source_url
        return _run_django(
            _restore_snapshot_command(snapshot_id, filename),
            environment=restore_environment,
        )

    refused = run_target_restore("retired-restore")
    assert refused.returncode != 0
    assert "deleted or pruned in its owning catalog" in (
        refused.stdout + refused.stderr
    )
    assert _remote_events(materialize_log) == []
    assert _fetch_snapshot(target_url, snapshot_id) == target_snapshot_before
    assert _fetch_artifact(target_url, artifact_id) == target_artifact_before
    assert _project_note_titles(target_url) == target_titles_before
    assert archive.is_file()

    retry_environment = _with_sitecustomize(
        source_environment,
        tmp_path,
        tag="retired-prune-retry",
        remote_log=prune_log,
    )
    retried_prune = _run_prune(retry_environment)
    assert retried_prune.returncode == 0, retried_prune.stdout + retried_prune.stderr
    assert _fetch_snapshot(source_url, snapshot_id)["status"] == "deleted"
    assert _fetch_artifact(source_url, artifact_id)["status"] == "deleted"

    refused_again = run_target_restore("retired-restore-retry")
    assert refused_again.returncode != 0
    assert "deleted or pruned in its owning catalog" in (
        refused_again.stdout + refused_again.stderr
    )
    assert _remote_events(materialize_log) == []
    assert _fetch_snapshot(target_url, snapshot_id) == target_snapshot_before
    assert _fetch_artifact(target_url, artifact_id) == target_artifact_before
    assert _project_note_titles(target_url) == target_titles_before


def test_copied_catalog_pin_refuses_without_owner_protection(
    replacement_target_environment: dict[str, Any],  # noqa: F811
    tmp_path: Path,
) -> None:
    """Pinning a copied row must not claim protection the owner cannot see."""
    source_url = replacement_target_environment["source_url"]
    target_url = replacement_target_environment["target_url"]
    source_environment = replacement_target_environment["source_environment"]
    target_environment = replacement_target_environment["target_environment"]
    source_capture = _capture(source_environment)
    snapshot_id = str(source_capture["snapshot_id"])
    artifact_id = int(source_capture["authoritative_dump"]["artifact_id"])
    archive = Path(source_capture["authoritative_dump"]["local_path"])
    source_snapshot = _fetch_snapshot(source_url, snapshot_id)
    row = _capture_row(source_url, artifact_id)
    _install_artifact(
        target_environment,
        pk=artifact_id,
        row=row,
        archive=archive,
    )
    _install_snapshot(
        target_environment,
        snapshot_id=snapshot_id,
        artifact_id=artifact_id,
        local_root_path=str(source_snapshot["local_root_path"]),
        descriptors=source_snapshot["child_descriptors_json"],
    )
    copied_before = _fetch_snapshot(target_url, snapshot_id)

    pin_result = _pin(target_environment, snapshot_id)

    assert pin_result.returncode != 0
    assert "owned by another catalog" in (pin_result.stdout + pin_result.stderr)
    copied_after = _fetch_snapshot(target_url, snapshot_id)
    assert copied_after == copied_before
    assert copied_after["rollback_pin_expires_at"] is None
    owner_snapshot = _fetch_snapshot(source_url, snapshot_id)
    assert owner_snapshot["status"] == "ready"
    assert owner_snapshot["rollback_pin_expires_at"] is None
    assert archive.is_file()
