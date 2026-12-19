"""Read-only snapshot completeness classification from restore prerequisites.

The classifier routes the same evidence the full-backup report contract in
``_report`` collects (dump status and integrity, required sidecar
descriptors and payloads, provenance agreement, captured-media integrity)
into proven failures and unproven prerequisites instead of the contract's
single complete/incomplete bit.  A recorded remote key never proves a copy:
only local bytes satisfying the restore integrity checks, or bytes a
supplied remote reader returns that satisfy them, count as proof.  Nothing
in this module writes.
"""

from __future__ import annotations

import hashlib
import json
import stat
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import quickscale_core.dr_engine._paths as _paths
import quickscale_core.dr_engine._primitives as _primitives
import quickscale_core.dr_engine._sidecar as _sidecar
import quickscale_core.dr_engine._state as _state
from quickscale_core.dr_engine._completeness_media import (
    _classify_snapshot_media,
    _media_manifest_candidate_issues,
)
from quickscale_core.dr_engine._errors import BackupError, BackupSidecarNotFoundError
from quickscale_core.dr_engine._report import (
    _EXPECTED_SIDECAR_MANIFEST_STATUSES,
    _collect_sidecar_provenance,
    _resolve_snapshot_provenance_value,
    _sidecar_completeness_issues,
    _sidecar_descriptor_fields,
)
from quickscale_core.dr_engine._recovery_compatibility import (
    _collect_artifact_manifest_version,
    _collect_artifact_migration_hashes,
    _collect_artifact_project_migration_hashes,
)
from quickscale_core.dr_engine.recovery import (
    _collect_local_backup_validation_issues,
)


@dataclass(frozen=True)
class _SnapshotCompleteness:
    """Tri-state restore-prerequisite classification for one snapshot.

    ``complete`` is proven from local bytes or a reader-proven remote copy.
    ``incomplete`` is proven failed or absent in every recorded store.
    ``unknown`` means a prerequisite could not be proven either way: a
    recorded remote key alone, an unreadable local copy beside an unproven
    remote copy, or a failed dump whose bytes no copy proves.  A proven
    failure dominates unknowns, because the snapshot cannot be a complete
    recovery point while any prerequisite is proven missing.
    """

    snapshot_id: str
    status: str
    issues: tuple[str, ...]
    unknowns: tuple[str, ...]


# A remote reader returns the stored bytes for one remote key (a mapping
# payload for a sidecar, bytes for a dump or media object), ``None`` when
# the object is proven absent, and raises when the read itself fails.
_RemoteReader = Callable[[str], Any]


def _local_file_state(path: Path) -> str:
    """Return ``present``, ``absent``, or ``unreadable`` for one local path."""
    try:
        mode = path.stat().st_mode
    except FileNotFoundError, NotADirectoryError:
        return "absent"
    except OSError:
        return "unreadable"
    return "present" if stat.S_ISREG(mode) else "unreadable"


def _classify_remote_copy(
    remote_reader: _RemoteReader | None,
    remote_key: str,
) -> tuple[str, Any, str]:
    """Classify one recorded remote copy without treating its key as proof."""
    if remote_reader is None:
        return "unknown", None, "no remote reader was supplied"
    try:
        payload = remote_reader(remote_key)
    except Exception as exc:  # a failed read proves nothing either way
        return "unknown", None, f"remote read failed with {type(exc).__name__}"
    if payload is None:
        return "absent", None, ""
    return "proven", payload, ""


def _recorded_dump_integrity(dump: Any) -> tuple[str, int | None]:
    """Return the recorded checksum and size a dump copy must satisfy."""
    checksum = str(getattr(dump, "checksum_sha256", "") or "").strip().lower()
    size = getattr(dump, "size_bytes", None)
    size_arg = (
        size
        if isinstance(size, int) and not isinstance(size, bool) and size > 0
        else None
    )
    return checksum, size_arg


def _dump_local_proof(dump: Any, local_path: Path) -> tuple[str, list[str]]:
    """Return ``match``/``mismatch``/``unrecorded`` for the local dump bytes."""
    checksum, size_arg = _recorded_dump_integrity(dump)
    try:
        issues = _collect_local_backup_validation_issues(
            local_path,
            backup_format=str(getattr(dump, "backup_format", "") or ""),
            expected_checksum=checksum or None,
            expected_size=size_arg,
        )
    except OSError:
        # A stat-able but unreadable dump proves nothing either way; the
        # caller consults the remote copy and otherwise stays unknown.
        return "unreadable", []
    if issues:
        return "mismatch", issues
    if not checksum and size_arg is None:
        return "unrecorded", []
    return "match", []


def _dump_remote_proof(dump: Any, payload: Any) -> tuple[str, list[str]]:
    """Return ``match``/``mismatch``/``unrecorded``/``unproven`` for remote bytes."""
    if not isinstance(payload, (bytes, bytearray)):
        return "unproven", []
    data = bytes(payload)
    checksum, size_arg = _recorded_dump_integrity(dump)
    issues: list[str] = []
    if checksum and hashlib.sha256(data).hexdigest() != checksum:
        issues.append("checksum mismatch detected")
    if size_arg is not None and len(data) != size_arg:
        issues.append("size mismatch detected")
    if str(getattr(dump, "backup_format", "") or "") == "json":
        try:
            json.loads(data.decode("utf-8"))
        except UnicodeDecodeError, json.JSONDecodeError:
            issues.append("json backup payload is not valid JSON")
    if issues:
        return "mismatch", issues
    if not checksum and size_arg is None:
        return "unrecorded", []
    return "match", []


def _route_dump_proof(
    *,
    dump_status: str,
    local_proof: str,
    local_issues: list[str],
    remote_proof: str,
    remote_issues: list[str],
    remote_detail: str,
    issues: list[str],
    unknowns: list[str],
) -> None:
    """Route dump proof outcomes into the proven/unknown buckets."""
    if local_proof == "match" or remote_proof == "match":
        pass
    elif local_proof == "mismatch" or remote_proof == "mismatch":
        other_unproven = (
            local_proof == "mismatch"
            and remote_proof in {"unknown", "unproven", "unrecorded"}
        ) or (
            remote_proof == "mismatch" and local_proof in {"unrecorded", "unreadable"}
        )
        if other_unproven:
            unknowns.append(
                "database dump copies disagree: one proven mismatch and "
                "the other copy is unproven"
            )
        else:
            detail = "; ".join(dict.fromkeys([*local_issues, *remote_issues]))
            issues.append(
                f"database dump bytes do not satisfy restore integrity checks: {detail}"
            )
    elif dump_status == "failed" and (
        local_proof == "unrecorded" or remote_proof == "unrecorded"
    ):
        unknowns.append(
            "failed database dump has no recorded checksum or size to prove its bytes"
        )
    elif local_proof == "unreadable":
        unknowns.append("database dump local copy could not be inspected")
    elif local_proof == "absent" and remote_proof == "absent":
        issues.append("database dump is unavailable in both local and remote storage")
    elif remote_proof == "unknown":
        unknowns.append(
            f"database dump remote copy could not be proven readable ({remote_detail})"
        )
    elif remote_proof == "unproven":
        unknowns.append(
            "database dump remote copy bytes were not returned for integrity proof"
        )
    if dump_status not in {"ready", "validated", "restored", "failed"}:
        issues.append(f"authoritative database dump status is '{dump_status}'")


def _dump_is_export_only(dump: Any) -> bool:
    """Return whether a dump's effective restore scope is export-only.

    Mirrors the artifact model's conservative inference (recorded scope
    wins; otherwise JSON is export-only and pg_dump_custom is local-only)
    for provider-agnostic rows that carry no ``effective_restore_scope``.
    """
    scope: Any = None
    effective = getattr(dump, "effective_restore_scope", None)
    if callable(effective):
        try:
            scope = effective()
        except Exception:  # a broken scope classifier proves nothing
            scope = None
    if scope is None:
        scope = str(getattr(dump, "restore_scope", "") or "") or None
    if scope is None:
        backup_format = str(getattr(dump, "backup_format", "") or "")
        if backup_format == "json":
            scope = "export_only"
        elif backup_format == "pg_dump_custom":
            scope = "local_only"
    return bool(scope == "export_only")


def _dump_manifest_identity_issues(dump: Any) -> list[str]:
    """Return target-independent dump manifest identity failures.

    Mirrors the intrinsic half of the restore manifest guard: a supported
    recorded format version, a recorded dump checksum, and recorded migration
    identity (module and project) must exist before byte integrity can prove
    anything.  The module identity must hold at least one file hash; an empty
    project map stays valid.
    """
    identity_issues: list[str] = []
    version = _collect_artifact_manifest_version(dump)
    if version is None:
        identity_issues.append("backup manifest records no format version")
    elif version not in _primitives._SUPPORTED_BACKUP_MANIFEST_VERSIONS:
        identity_issues.append(f"backup manifest version '{version}' is not supported")
    checksum, _recorded_size = _recorded_dump_integrity(dump)
    if not checksum:
        identity_issues.append("backup records no dump checksum")
    if _collect_artifact_project_migration_hashes(dump) is None:
        identity_issues.append(
            "backup manifest records no project migration content identity"
        )
    module_migration_hashes = _collect_artifact_migration_hashes(dump)
    if module_migration_hashes is None or not any(module_migration_hashes.values()):
        identity_issues.append("backup records no migration content identity")
    return identity_issues


def _classify_snapshot_database(
    snapshot: Any,
    database_descriptor: Any,
    *,
    remote_reader: _RemoteReader | None,
    issues: list[str],
    unknowns: list[str],
) -> None:
    """Route every database-prerequisite problem to its proven/unknown bucket."""
    if str(getattr(snapshot, "status", "") or "") != "ready":
        issues.append(f"snapshot status is '{getattr(snapshot, 'status', '')}'")
    dump = getattr(snapshot, "authoritative_dump", None)
    if dump is None:
        issues.append("authoritative database dump is missing")
        return
    dump_status = str(getattr(dump, "status", "") or "")
    if dump_status == "deleted":
        issues.append("authoritative database dump has been deleted")
        return
    if _dump_is_export_only(dump):
        issues.append(
            "authoritative database dump is export-only and not a "
            "supported restore input"
        )
        return
    issues.extend(_dump_manifest_identity_issues(dump))
    descriptor_status = str(database_descriptor.get("status", "")).strip() or "missing"
    if descriptor_status != "ready":
        issues.append(f"database dump status is '{descriptor_status}'")
    local_path = _state._resolve_snapshot_database_local_path(snapshot, dump)
    local_state = _local_file_state(local_path)
    local_proof = local_state if local_state != "present" else "absent"
    local_issues: list[str] = []
    if local_state == "present":
        local_proof, local_issues = _dump_local_proof(dump, local_path)
    remote_key = (
        str(database_descriptor.get("remote_key", "")).strip()
        or str(getattr(dump, "remote_key", "") or "").strip()
    )
    remote_proof = "absent" if not remote_key else "unknown"
    remote_issues: list[str] = []
    remote_detail = ""
    if local_proof != "match" and remote_key:
        remote_state, remote_payload, remote_detail = _classify_remote_copy(
            remote_reader, remote_key
        )
        if remote_state == "proven":
            remote_proof, remote_issues = _dump_remote_proof(dump, remote_payload)
        else:
            remote_proof = remote_state
    _route_dump_proof(
        dump_status=dump_status,
        local_proof=local_proof,
        local_issues=local_issues,
        remote_proof=remote_proof,
        remote_issues=remote_issues,
        remote_detail=remote_detail,
        issues=issues,
        unknowns=unknowns,
    )


def _load_sidecar_outcome(
    snapshot: Any, filename: str
) -> tuple[dict[str, Any] | None, str, str]:
    """Load one local sidecar, distinguishing absent/unreadable/invalid bytes."""
    try:
        return _sidecar._load_snapshot_sidecar_payload(snapshot, filename), "loaded", ""
    except BackupSidecarNotFoundError:
        return None, "absent", ""
    except BackupError as exc:
        cause = exc.__cause__
        kind = "unreadable" if isinstance(cause, OSError) else "invalid"
        return None, kind, str(exc)


def _remote_sidecar_candidate(
    filename: str,
    *,
    remote_reader: _RemoteReader | None,
    remote_key: str,
    unknowns: list[str],
) -> tuple[dict[str, Any] | None, str]:
    """Return the recorded remote payload candidate and its read state."""
    remote_state, remote_payload, detail = _classify_remote_copy(
        remote_reader, remote_key
    )
    if remote_state == "proven" and isinstance(remote_payload, Mapping):
        return dict(remote_payload), "proven"
    if remote_state == "proven":
        unknowns.append(f"{filename} remote copy was readable but returned no payload")
        return None, "unproven"
    if remote_state == "absent":
        return None, "absent"
    unknowns.append(f"{filename} remote copy could not be proven readable ({detail})")
    return None, "unknown"


def _bucket_absent_sidecar_remote(
    filename: str,
    *,
    load_kind: str,
    load_error: str,
    local_state: str,
    local_req_issues: list[str],
    issues: list[str],
    unknowns: list[str],
) -> None:
    """Bucket a sidecar whose recorded remote copy is proven absent."""
    if local_req_issues:
        issues.extend(local_req_issues)
    elif load_kind == "invalid":
        issues.append(
            f"{filename} could not be loaded for provenance validation: {load_error}"
        )
    elif load_kind == "unreadable" or local_state == "unreadable":
        unknowns.append(f"{filename} local copy could not be inspected")
    else:
        issues.append(f"{filename} is unavailable in both local and remote storage")


def _resolve_sidecar_payload(
    filename: str,
    local_payload: dict[str, Any] | None,
    *,
    snapshot: Any,
    load_kind: str,
    load_error: str,
    local_state: str,
    remote_available: bool,
    remote_key: str,
    expected_manifest_status: str | None,
    remote_reader: _RemoteReader | None,
    issues: list[str],
    unknowns: list[str],
) -> dict[str, Any] | None:
    """Return the first payload copy satisfying the sidecar requirements.

    A parseable local payload that fails its requirements is failed local
    proof, not a verdict: the recorded remote copy is consulted before the
    classification becomes proven incomplete or unknown.
    """
    local_req_issues = (
        _sidecar_requirement_issues(
            filename,
            local_payload,
            expected_manifest_status=expected_manifest_status,
            snapshot=snapshot,
        )
        if local_payload is not None
        else []
    )
    if local_payload is not None and not local_req_issues:
        return local_payload
    if not remote_available:
        if local_payload is not None:
            issues.extend(local_req_issues)
        elif load_kind == "invalid":
            issues.append(
                f"{filename} could not be loaded for provenance validation: {load_error}"
            )
        elif load_kind == "unreadable":
            unknowns.append(
                f"{filename} could not be loaded for provenance validation: {load_error}"
            )
        elif load_kind == "absent" and local_state == "present":
            issues.append(f"{filename} is unavailable in both local and remote storage")
        elif load_kind == "stat-unreadable":
            unknowns.append(f"{filename} local copy could not be inspected")
        return None
    candidate, remote_state = _remote_sidecar_candidate(
        filename,
        remote_reader=remote_reader,
        remote_key=remote_key,
        unknowns=unknowns,
    )
    if candidate is not None:
        candidate_req_issues = _sidecar_requirement_issues(
            filename,
            candidate,
            expected_manifest_status=expected_manifest_status,
            snapshot=snapshot,
        )
        if not candidate_req_issues:
            return candidate
        if local_payload is None and (
            load_kind == "unreadable" or local_state == "unreadable"
        ):
            # The unread local copy might satisfy the requirements; a bad
            # remote copy proves nothing while it stays uninspected.
            unknowns.append(
                f"{filename} remote copy failed payload requirements and "
                "the local copy could not be inspected"
            )
        else:
            issues.extend(
                candidate_req_issues if local_payload is None else local_req_issues
            )
        return None
    if remote_state == "absent":
        _bucket_absent_sidecar_remote(
            filename,
            load_kind=load_kind,
            load_error=load_error,
            local_state=local_state,
            local_req_issues=local_req_issues,
            issues=issues,
            unknowns=unknowns,
        )
    return None


def _classify_required_sidecar(
    snapshot: Any,
    filename: str,
    raw_descriptor: Any,
    *,
    expected_manifest_status: str | None,
    remote_reader: _RemoteReader | None,
    issues: list[str],
    unknowns: list[str],
    loaded_payloads: dict[str, dict[str, Any]],
) -> None:
    """Route one required sidecar's problems to proven/unknown buckets."""
    (
        _entry,
        sidecar_status,
        manifest_status,
        entry_local_available,
        remote_available,
    ) = _sidecar_descriptor_fields(snapshot, filename, raw_descriptor)
    descriptor = raw_descriptor if isinstance(raw_descriptor, dict) else {}
    local_path_text = str(descriptor.get("local_path", "")).strip()
    local_path = (
        Path(local_path_text)
        if local_path_text
        else _paths._snapshot_sidecar_path(snapshot, filename)
    )
    local_state = _local_file_state(local_path)
    remote_key = str(descriptor.get("remote_key", "")).strip()
    for issue in _sidecar_completeness_issues(
        raw_descriptor,
        filename,
        sidecar_status=sidecar_status,
        manifest_status=manifest_status,
        local_available=entry_local_available,
        remote_available=remote_available,
        expected_manifest_status=expected_manifest_status,
    ):
        if local_state == "unreadable" and issue.endswith(
            "is unavailable in both local and remote storage"
        ):
            continue
        issues.append(issue)
    local_payload: dict[str, Any] | None = None
    load_kind = "absent" if local_state == "absent" else "stat-unreadable"
    load_error = ""
    if local_state == "present":
        local_payload, load_kind, load_error = _load_sidecar_outcome(snapshot, filename)
    payload = _resolve_sidecar_payload(
        filename,
        local_payload,
        snapshot=snapshot,
        load_kind=load_kind,
        load_error=load_error,
        local_state=local_state,
        remote_available=remote_available,
        remote_key=remote_key,
        expected_manifest_status=expected_manifest_status,
        remote_reader=remote_reader,
        issues=issues,
        unknowns=unknowns,
    )
    if payload is not None:
        loaded_payloads[filename] = payload


def _sidecar_requirement_issues(
    filename: str,
    payload: dict[str, Any],
    *,
    expected_manifest_status: str | None,
    snapshot: Any = None,
) -> list[str]:
    """Return proven payload-level failures for one loaded sidecar."""
    req_issues: list[str] = []
    if filename == _primitives._MEDIA_SYNC_MANIFEST_FILENAME and snapshot is not None:
        # Media manifest candidates must satisfy the media-sync version,
        # capture-state, and inventory-reconciliation rules before either
        # copy is accepted; failure is failed local proof, and the resolver
        # consults the recorded remote copy before any verdict.
        req_issues.extend(_media_manifest_candidate_issues(snapshot, payload))
    if expected_manifest_status is not None:
        payload_status = str(payload.get("status", "")).strip()
        if payload_status != expected_manifest_status:
            req_issues.append(
                f"{filename} payload status is '{payload_status}' "
                f"instead of '{expected_manifest_status}'"
            )
    if filename == _primitives._PROMOTION_VERIFICATION_FILENAME and not isinstance(
        payload.get("reports"), list
    ):
        req_issues.append(f"{filename} has malformed 'reports' evidence")
    if not str(payload.get("project_slug", "")).strip():
        req_issues.append(f"{filename} is missing project_slug")
    if not str(payload.get("source_environment", "")).strip():
        req_issues.append(f"{filename} is missing source_environment")
    return req_issues


def _provenance_issues_for(
    snapshot: Any,
    loaded_payloads: dict[str, dict[str, Any]],
) -> list[str]:
    """Return provenance issues for one set of loaded sidecar payloads."""
    (
        project_slug_candidates,
        source_environment_candidates,
        provenance_issues,
        _sidecar_captured_at,
    ) = _collect_sidecar_provenance(loaded_payloads)
    source_environment_candidates.insert(
        0, ("snapshot", snapshot.source_environment.strip())
    )
    # With no payload loaded, provenance is unexamined (every sidecar is
    # remote-only or missing), not proven inconsistent: the missing-value
    # resolution issues would wrongly demote an unknown snapshot to proven
    # incomplete.  Per-payload issues above only fire for loaded payloads.
    if loaded_payloads:
        _resolve_snapshot_provenance_value(
            field_name="project_slug",
            candidates=project_slug_candidates,
            issues=provenance_issues,
        )
        _resolve_snapshot_provenance_value(
            field_name="source_environment",
            candidates=source_environment_candidates,
            issues=provenance_issues,
        )
    return provenance_issues


def _try_provenance_remote_replacements(
    snapshot: Any,
    loaded_payloads: dict[str, dict[str, Any]],
    sidecars: dict[str, Any],
    *,
    remote_reader: _RemoteReader | None,
) -> str:
    """Try recorded remote copies for provenance-conflicting sidecars.

    Returns ``resolved`` when replacing one loaded payload with its remote
    copy clears provenance (the replacement is kept), ``unknown`` when a
    needed remote read could not be proven, and ``unresolved`` otherwise.
    """
    saw_unknown = False
    for filename in _primitives._REQUIRED_SNAPSHOT_SIDECAR_FILENAMES:
        if filename not in loaded_payloads:
            continue
        descriptor = sidecars.get(filename)
        remote_key = (
            str(descriptor.get("remote_key", "")).strip()
            if isinstance(descriptor, dict)
            else ""
        )
        if not remote_key:
            continue
        remote_state, remote_payload, _detail = _classify_remote_copy(
            remote_reader, remote_key
        )
        if remote_state == "unknown":
            saw_unknown = True
            continue
        if remote_state != "proven" or not isinstance(remote_payload, Mapping):
            if remote_state == "proven":
                saw_unknown = True
            continue
        candidate = dict(remote_payload)
        if _sidecar_requirement_issues(
            filename,
            candidate,
            expected_manifest_status=_EXPECTED_SIDECAR_MANIFEST_STATUSES.get(filename),
            snapshot=snapshot,
        ):
            continue
        trial = {**loaded_payloads, filename: candidate}
        if not _provenance_issues_for(snapshot, trial):
            loaded_payloads[filename] = candidate
            return "resolved"
    return "unknown" if saw_unknown else "unresolved"


def _classify_media_with_alternate(
    snapshot: Any,
    loaded_payloads: dict[str, dict[str, Any]],
    sidecars: dict[str, Any],
    *,
    remote_reader: _RemoteReader | None,
) -> tuple[list[str], list[str]]:
    """Classify captured media, evaluating the recorded alternate manifest.

    The sidecar resolver accepts the first structurally valid manifest, but
    structural validity does not prove the captured bytes: a corrupt recorded
    checksum passes candidate validation and fails only the per-file byte
    check.  Before the captured set is declared proven incomplete, the
    recorded alternate manifest is evaluated the same way the resolver
    evaluates alternate sidecar copies; an alternate that cannot be inspected
    leaves the set unknown rather than proven incomplete.
    """
    issues: list[str] = []
    unknowns: list[str] = []
    filename = _primitives._MEDIA_SYNC_MANIFEST_FILENAME
    _classify_snapshot_media(
        snapshot,
        loaded_payloads.get(filename),
        remote_reader=remote_reader,
        issues=issues,
        unknowns=unknowns,
    )
    if not issues or filename not in loaded_payloads:
        return issues, unknowns
    descriptor = sidecars.get(filename)
    remote_key = (
        str(descriptor.get("remote_key", "")).strip()
        if isinstance(descriptor, dict)
        else ""
    )
    if not remote_key:
        return issues, unknowns
    remote_state, remote_payload, _detail = _classify_remote_copy(
        remote_reader, remote_key
    )
    if remote_state == "absent":
        return issues, unknowns
    if remote_state == "unknown" or not isinstance(remote_payload, Mapping):
        return [], [
            *unknowns,
            "captured media set alternate manifest could not be proven readable",
        ]
    alternate = dict(remote_payload)
    if _sidecar_requirement_issues(
        filename,
        alternate,
        expected_manifest_status=_EXPECTED_SIDECAR_MANIFEST_STATUSES.get(filename),
        snapshot=snapshot,
    ):
        return issues, unknowns
    alternate_issues: list[str] = []
    alternate_unknowns: list[str] = []
    _classify_snapshot_media(
        snapshot,
        alternate,
        remote_reader=remote_reader,
        issues=alternate_issues,
        unknowns=alternate_unknowns,
    )
    if alternate_issues:
        return issues, unknowns
    return alternate_issues, alternate_unknowns


def classify_snapshot_completeness(
    snapshot: Any,
    *,
    remote_reader: _RemoteReader | None = None,
) -> _SnapshotCompleteness:
    """Classify one snapshot read-only from its restore prerequisites.

    The prerequisites are the snapshot and dump statuses, the dump bytes'
    recorded checksum/size/format integrity, every required sidecar
    descriptor and payload, the loaded sidecars' provenance agreement, and
    the captured media set with its file checksums: the same evidence
    ``_build_snapshot_full_backup_contract`` reports, routed into proven
    failures (``issues``) and unproven prerequisites (``unknowns``) instead
    of its single complete/incomplete bit.  A recorded remote key never
    proves a copy on its own; ``remote_reader`` (see ``_RemoteReader``) is
    the only way a remote-only prerequisite becomes proven, and a reader
    failure leaves it unknown.  Nothing is written.
    """
    issues: list[str] = []
    unknowns: list[str] = []
    _, database_descriptor, sidecars = _paths._get_snapshot_report_children(snapshot)
    _classify_snapshot_database(
        snapshot,
        database_descriptor,
        remote_reader=remote_reader,
        issues=issues,
        unknowns=unknowns,
    )
    loaded_payloads: dict[str, dict[str, Any]] = {}
    for filename in _primitives._REQUIRED_SNAPSHOT_SIDECAR_FILENAMES:
        _classify_required_sidecar(
            snapshot,
            filename,
            sidecars.get(filename),
            expected_manifest_status=_EXPECTED_SIDECAR_MANIFEST_STATUSES.get(filename),
            remote_reader=remote_reader,
            issues=issues,
            unknowns=unknowns,
            loaded_payloads=loaded_payloads,
        )
    media_issues, media_unknowns = _classify_media_with_alternate(
        snapshot,
        loaded_payloads,
        sidecars,
        remote_reader=remote_reader,
    )
    issues.extend(media_issues)
    unknowns.extend(media_unknowns)
    provenance_issues = _provenance_issues_for(snapshot, loaded_payloads)
    if provenance_issues:
        # A provenance failure in the chosen copies is not yet a verdict
        # while a recorded remote copy could still agree with the rest:
        # try replacements before proving incomplete, and stay unknown
        # when a needed remote read cannot be proven.
        outcome = _try_provenance_remote_replacements(
            snapshot,
            loaded_payloads,
            sidecars,
            remote_reader=remote_reader,
        )
        if outcome == "resolved":
            pass
        elif outcome == "unknown":
            unknowns.append(
                "sidecar provenance remote copies could not be proven readable"
            )
        else:
            issues.extend(provenance_issues)
    if issues:
        status = "incomplete"
    elif unknowns:
        status = "unknown"
    else:
        status = "complete"
    return _SnapshotCompleteness(
        snapshot_id=str(getattr(snapshot, "snapshot_id", "") or ""),
        status=status,
        issues=tuple(dict.fromkeys(issues)),
        unknowns=tuple(dict.fromkeys(unknowns)),
    )
