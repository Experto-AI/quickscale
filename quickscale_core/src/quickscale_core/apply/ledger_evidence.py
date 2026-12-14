"""Docker recovery-evidence validation for the apply recovery ledger.

Split from :mod:`quickscale_core.apply.ledger` so the ledger schema module
stays below the repository file-size gate; ``ledger`` re-exports
:data:`DOCKER_EVIDENCE_VERSION` and :func:`validate_docker_evidence` for
existing import paths.  The error type stays
:class:`~quickscale_core.apply.ledger.LedgerError`, imported lazily at raise
time to avoid a module cycle.
"""

from __future__ import annotations

from typing import Any, NoReturn

#: Current Docker evidence format.  Version 1 (the legacy
#: ``{fingerprint, environment}`` shape) stays readable for diagnostics but is
#: never accepted as a retry authorization.
DOCKER_EVIDENCE_VERSION = 2
_DOCKER_EVIDENCE_KEYS = frozenset(
    {
        "version",
        "compose",
        "daemon",
        "volumes",
        "database",
        "environment",
        "captured_at",
    }
)
_DOCKER_EVIDENCE_REQUIRED_KEYS = frozenset(
    {"version", "compose", "daemon", "volumes", "environment", "captured_at"}
)


def _ledger_error(message: str) -> Exception:
    """Build the shared ledger error without a module cycle."""
    from quickscale_core.apply.ledger import LedgerError

    return LedgerError(message)


def _validated_nonempty_string(value: Any, label: str) -> str:
    """Return a non-empty string, refusing every other shape."""
    if not isinstance(value, str) or not value:
        raise _ledger_error(f"Invalid Docker recovery evidence: {label}")
    return value


def _invalid_evidence(label: str) -> NoReturn:
    """Raise the shared evidence refusal."""
    raise _ledger_error(f"Invalid Docker recovery evidence: {label}")


def _validate_compose_evidence(value: Any) -> None:
    """Validate the recorded effective Compose identity."""
    if not isinstance(value, dict) or set(value) != {"project", "digest"}:
        _invalid_evidence("compose")
    _validated_nonempty_string(value["project"], "compose project")
    _validated_nonempty_string(value["digest"], "compose digest")


def _validate_daemon_evidence(value: Any) -> None:
    """Validate the recorded Docker daemon identity."""
    if not isinstance(value, dict) or set(value) != {"id"}:
        _invalid_evidence("daemon")
    _validated_nonempty_string(value["id"], "daemon id")


def _validate_volume_evidence(value: Any) -> None:
    """Validate the recorded owned volume identities."""
    if not isinstance(value, list):
        _invalid_evidence("volumes")
    seen_keys: set[str] = set()
    seen_names: set[str] = set()
    for volume in value:
        if not isinstance(volume, dict) or set(volume) != {
            "key",
            "name",
            "created_at",
            "driver",
        }:
            _invalid_evidence("volume entry")
        key = _validated_nonempty_string(volume["key"], "volume key")
        name = _validated_nonempty_string(volume["name"], "volume name")
        _validated_nonempty_string(volume["created_at"], "volume creation time")
        _validated_nonempty_string(volume["driver"], "volume driver")
        if key in seen_keys or name in seen_names:
            _invalid_evidence("duplicate volume")
        seen_keys.add(key)
        seen_names.add(name)


def _validate_database_evidence(value: Any) -> None:
    """Validate the recorded migration connection identity."""
    if not isinstance(value, dict) or set(value) != {
        "service",
        "container",
        "backend_container",
        "database",
        "system_identifier",
        "database_oid",
        "user",
        "storage_volume",
        "storage_target",
        "data_directory",
        "backend_container_id",
    }:
        _invalid_evidence("database")
    for field_name in (
        "service",
        "container",
        "backend_container",
        "database",
        "system_identifier",
        "database_oid",
        "user",
        "storage_volume",
        "storage_target",
        "data_directory",
        "backend_container_id",
    ):
        _validated_nonempty_string(value[field_name], f"database {field_name}")


def _validate_evidence_environment(value: Any) -> None:
    """Validate the bounded interpolation overlay."""
    if not isinstance(value, dict) or not all(
        isinstance(key, str) and isinstance(item, str) for key, item in value.items()
    ):
        _invalid_evidence("environment")


def validate_docker_evidence(evidence: Any) -> dict[str, Any]:
    """Validate one Docker evidence record.

    Version 2 is the retry-authorizing shape.  The legacy version 1 record
    keeps loading so an older interrupted run can still be read and
    explicitly discarded, but it never identifies the live target.
    """
    if not isinstance(evidence, dict):
        raise _ledger_error("Invalid Docker recovery evidence")

    if evidence.get("version") != DOCKER_EVIDENCE_VERSION:
        if set(evidence) == {"fingerprint", "environment"}:
            _validated_nonempty_string(evidence["fingerprint"], "fingerprint")
            _validate_evidence_environment(evidence["environment"])
            return evidence
        raise _ledger_error("Invalid Docker recovery evidence")

    if set(evidence) - _DOCKER_EVIDENCE_KEYS:
        raise _ledger_error("Invalid Docker recovery evidence")
    if _DOCKER_EVIDENCE_REQUIRED_KEYS - set(evidence):
        raise _ledger_error("Invalid Docker recovery evidence")

    _validate_compose_evidence(evidence["compose"])
    _validate_daemon_evidence(evidence["daemon"])
    _validate_volume_evidence(evidence["volumes"])
    database = evidence.get("database")
    if database is not None:
        _validate_database_evidence(database)
    _validate_evidence_environment(evidence["environment"])
    _validated_nonempty_string(evidence["captured_at"], "capture time")

    return evidence


__all__ = [
    "DOCKER_EVIDENCE_VERSION",
    "validate_docker_evidence",
]
