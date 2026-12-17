"""Trust-chain helpers for resolving admin-uploaded restore artifacts."""

from __future__ import annotations

from typing import Any


def _get_admin_uploaded_restore_artifact_trust_issue(
    artifact: Any,
) -> str | None:
    """Return why one checksum-matched artifact is not trusted for admin upload."""
    artifact_issue = _admin_uploaded_artifact_trust_issue(artifact)
    if artifact_issue is not None:
        return artifact_issue
    return _admin_uploaded_snapshot_trust_issue(artifact)


def _admin_uploaded_artifact_trust_issue(artifact: Any) -> str | None:
    """Return why the artifact row itself is not a trusted restore candidate."""
    from quickscale_modules_backups.models import BackupArtifact

    if artifact.status == BackupArtifact.Status.DELETED:
        return "matching recorded artifact has been deleted"
    if artifact.is_export_only() or artifact.backup_format != "pg_dump_custom":
        return (
            "matching recorded artifact is not a PostgreSQL custom-format "
            "restore candidate"
        )
    if artifact.effective_restore_scope() not in {
        BackupArtifact.RestoreScope.LOCAL_ONLY,
        BackupArtifact.RestoreScope.PORTABLE,
    }:
        return (
            "matching recorded artifact is not classified as an eligible "
            "restore candidate"
        )
    return None


def _admin_uploaded_snapshot_trust_issue(artifact: Any) -> str | None:
    """Return why the linked snapshot fails the full-backup trust contract."""
    from quickscale_core.runtime import (
        _build_snapshot_full_backup_contract,
        _get_authoritative_snapshot_for_artifact,
    )
    from quickscale_modules_backups.models import BackupSnapshot

    snapshot = _get_authoritative_snapshot_for_artifact(artifact)
    if snapshot is None:
        return "matching recorded artifact is not linked to an authoritative snapshot"
    if snapshot.status == BackupSnapshot.Status.DELETED:
        return "matching authoritative snapshot has been deleted or pruned"

    full_backup_contract = _build_snapshot_full_backup_contract(snapshot)
    if str(full_backup_contract.get("status", "")).strip() != "complete":
        contract_issues = _summarize_full_backup_contract_issues(full_backup_contract)
        if contract_issues:
            return (
                "matching authoritative snapshot does not satisfy the full-backup "
                f"contract: {contract_issues}"
            )
        return (
            "matching authoritative snapshot does not satisfy the full-backup contract"
        )

    return _admin_uploaded_dump_provenance_trust_issue(artifact, full_backup_contract)


def _admin_uploaded_dump_provenance_trust_issue(
    artifact: Any,
    full_backup_contract: dict[str, Any],
) -> str | None:
    """Return why the snapshot's authoritative-dump metadata does not match."""
    provenance = full_backup_contract.get("provenance", {})
    authoritative_dump = (
        provenance.get("authoritative_dump", {}) if isinstance(provenance, dict) else {}
    )
    if not isinstance(authoritative_dump, dict):
        return (
            "matching authoritative snapshot does not record authoritative "
            "dump metadata"
        )
    if authoritative_dump.get("artifact_id") != artifact.pk:
        return "matching authoritative snapshot does not point back to this artifact"
    if (
        str(authoritative_dump.get("checksum_sha256", "")).strip()
        != artifact.checksum_sha256
    ):
        return (
            "matching authoritative snapshot checksum metadata does not match "
            "the artifact row"
        )
    if authoritative_dump.get("size_bytes") != artifact.size_bytes:
        return (
            "matching authoritative snapshot size metadata does not match "
            "the artifact row"
        )

    return None


def _summarize_full_backup_contract_issues(
    full_backup_contract: dict[str, Any],
) -> str:
    """Flatten completeness and provenance issues from the Phase 1 contract."""
    issues: list[str] = []

    completeness = full_backup_contract.get("completeness", {})
    if isinstance(completeness, dict):
        completeness_issues = completeness.get("issues", [])
        if isinstance(completeness_issues, list):
            issues.extend(
                str(issue).strip()
                for issue in completeness_issues
                if str(issue).strip()
            )

    provenance = full_backup_contract.get("provenance", {})
    if isinstance(provenance, dict):
        provenance_issues = provenance.get("issues", [])
        if isinstance(provenance_issues, list):
            issues.extend(
                str(issue).strip() for issue in provenance_issues if str(issue).strip()
            )

    return "; ".join(dict.fromkeys(issues))
