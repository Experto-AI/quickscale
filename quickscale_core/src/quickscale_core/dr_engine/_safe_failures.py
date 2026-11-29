"""Safe failure classification shared by DR operator and stored surfaces."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from quickscale_core.dr_engine._errors import (
    BackupConfigurationError,
    BackupError,
)


#: Marks a source identity the operator surface must withhold whole.
SOURCE_IDENTITY_WITHHELD = "identity withheld"

#: A plain database identity component.  A credential URL — plain or carrying
#: an apostrophe password — does not match, so the whole identity is withheld
#: instead of trying to redact a URL substring out of it.  ``=`` is excluded so
#: a credential assignment such as ``password=secret`` cannot pass as a name.
_PLAIN_IDENTITY_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,254}")

#: A plain retained-report label.  The loader's ``pk=<number>`` fallback is
#: known-safe and remains renderable; any other value is held to the plain form.
_PLAIN_REPORT_LABEL = re.compile(r"(?:pk=\d+|[A-Za-z0-9][A-Za-z0-9._:-]{0,254})")


def safe_source_identity_text(value: object) -> str | None:
    """Return *value* only when it is a plain identity token, else ``None``.

    A saved report's source identity and label are untrusted metadata.  The
    caller withholds the whole value rather than echoing a fragment of a
    credential URL: the URL redactor stops at a libpq apostrophe password, so
    a partial value could expose the remainder of the connection string.
    """
    text = str(value or "").strip()
    if not text or _PLAIN_IDENTITY_TOKEN.fullmatch(text) is None:
        return None
    return text


def safe_report_label_value(value: object) -> str | None:
    """Return a plain retained-report label, or ``None`` when it is unsafe."""
    text = str(value or "").strip()
    if not text or _PLAIN_REPORT_LABEL.fullmatch(text) is None:
        return None
    return text


def safe_report_label(value: object) -> str:
    """Return a quoted retained-report label, withholding an unsafe one whole."""
    text = safe_report_label_value(value)
    if text is None:
        return f"(label {SOURCE_IDENTITY_WITHHELD})"
    return f"'{text}'"


def safe_source_identity_description(
    identity: Mapping[str, Any] | None,
) -> str | None:
    """Return a display form only when every identity component is plain.

    When any component — engine, host, port or name — is unsafe the whole
    identity is withheld, because a display that keeps one part while dropping
    another still echoes untrusted metadata.
    """
    if not isinstance(identity, Mapping):
        return None
    engine_raw = identity.get("engine")
    engine = "" if engine_raw is None else str(engine_raw).strip()
    if engine and safe_source_identity_text(engine) is None:
        return None
    name = safe_source_identity_text(identity.get("name"))
    if name is None:
        return None
    host_raw = identity.get("host")
    host = "" if host_raw is None else str(host_raw).strip()
    if host and safe_source_identity_text(host) is None:
        return None
    port_raw = identity.get("port")
    port = "" if port_raw is None else str(port_raw).strip()
    if port and safe_source_identity_text(port) is None:
        return None
    location = (
        f"{host or 'a local socket'}:{port}" if port else (host or "a local socket")
    )
    return f"database '{name}' at {location}"


def declared_source_mismatch_message(
    *,
    environment_variable: str,
    current_identity: Mapping[str, Any],
    recorded_identity: Mapping[str, Any],
) -> str:
    """Return the refusal when the declared source names another database."""
    current_display = safe_source_identity_description(current_identity)
    recorded_display = safe_source_identity_description(recorded_identity)
    if current_display is None or recorded_display is None:
        return (
            "Restore blocked because the declared source connection "
            f"({environment_variable}) does not match the backup artifact's "
            "recorded source database identity "
            f"({SOURCE_IDENTITY_WITHHELD}); one identity could not be shown "
            "safely. Point the declaration at the source database the artifact "
            "records."
        )
    return (
        "Restore blocked because the declared source connection "
        f"({environment_variable}) names {current_display}, but the backup "
        f"artifact was captured from {recorded_display}. Point the declaration "
        "at the source database the artifact records."
    )


def source_lost_mismatch_message(recorded_identity: Mapping[str, Any]) -> str:
    """Return the refusal when the lost-source acknowledgement does not match."""
    if safe_source_identity_description(recorded_identity) is None:
        recorded_label = f"({SOURCE_IDENTITY_WITHHELD})"
    else:
        recorded_label = f"('{recorded_identity['name']}')"
    return (
        "Restore blocked because the source-lost acknowledgement does not "
        f"match the source database the artifact records {recorded_label}. "
        "Type the recorded source database name to acknowledge it is lost."
    )


def missing_source_declaration_message(
    *,
    environment_variable: str,
    recorded_identity: Mapping[str, Any],
    target_identity: Mapping[str, Any],
) -> str:
    """Return the refusal when a copy restore declares no source connection."""
    recorded_display = safe_source_identity_description(recorded_identity)
    target_display = safe_source_identity_description(target_identity)
    if recorded_display is None or target_display is None:
        capture_and_target = (
            "Restore blocked because the backup artifact was captured from a "
            "different database than this restore targets, and one identity "
            f"cannot be shown safely ({SOURCE_IDENTITY_WITHHELD})."
        )
    else:
        capture_and_target = (
            "Restore blocked because the backup artifact was captured from "
            f"database '{recorded_identity['name']}' but this restore targets "
            f"'{target_identity['name']}'."
        )
    return (
        f"{capture_and_target} Declare the source database's read-only "
        f"connection in {environment_variable} so its current purge history can "
        "be read; without it a purge recorded after the capture could return. "
        "If the source database is permanently lost, acknowledge that "
        "explicitly instead."
    )


class BackupStageError(BackupError):
    """A backup stage failed with a QuickScale-authored safe summary.

    The message states the stage, exit status and target only.  It never
    contains raw child output or an untrusted exception suffix, so operator
    surfaces and the stored attempt may render it as it stands.
    """


class BackupLookupError(BackupError):
    """A requested backup record does not exist; the message is safe."""


#: Marks a classified bridge failure on the CLI transport.
SAFE_DR_ERROR_MARKER = "QS_SAFE_DR_ERROR/v1: "

#: Rendered for any untrusted restore exception.
RAW_DIAGNOSTIC_WITHHELD_MESSAGE = (
    "Restore failed; raw diagnostics are withheld. Run the documented "
    "read-only checks for the diagnosis."
)

#: Rendered for any untrusted non-restore backup exception.
RAW_BACKUP_DIAGNOSTIC_WITHHELD_MESSAGE = (
    "Backup operation failed; raw diagnostics are withheld. Run the documented "
    "read-only checks for the diagnosis."
)

_SAFE_BACKUP_ERROR_TYPES = (
    BackupStageError,
    BackupConfigurationError,
    BackupLookupError,
)


def safe_restore_failure_message(error: BaseException) -> str:
    """Return the operator-safe message for a restore failure.

    Only QuickScale-authored stage, preflight, lookup, tooling and lease
    messages are returned; any other exception reveals no text, because its
    message may carry a restored row value, a SQL statement or a credential.
    Email addresses in a trusted message are replaced before it is returned.
    """
    from quickscale_core.dr_engine import _primitives as _primitives
    from quickscale_core.dr_engine._lock import BackupLockError
    from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
    from quickscale_core.runtime.redaction import redact_addresses

    if isinstance(
        error,
        (*_SAFE_BACKUP_ERROR_TYPES, BackupRestoreBlocked, BackupLockError),
    ):
        return redact_addresses(
            _primitives._redact_database_connection_urls(str(error))
        )
    return RAW_DIAGNOSTIC_WITHHELD_MESSAGE


def safe_backup_failure_message(error: BaseException) -> str:
    """Return the operator-safe message for a non-restore backup operation."""
    from quickscale_core.dr_engine import _primitives as _primitives
    from quickscale_core.dr_engine._lock import BackupLockError
    from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
    from quickscale_core.runtime.redaction import redact_addresses

    if isinstance(
        error,
        (*_SAFE_BACKUP_ERROR_TYPES, BackupRestoreBlocked, BackupLockError),
    ):
        return redact_addresses(
            _primitives._redact_database_connection_urls(str(error))
        )
    return RAW_BACKUP_DIAGNOSTIC_WITHHELD_MESSAGE


def safe_restore_target_identity(
    connection_settings: Mapping[str, Any] | None,
) -> str:
    """Describe a restore target without exposing its credentials."""
    settings = connection_settings or {}
    engine = str(settings.get("ENGINE") or "unknown engine").strip()
    host = str(settings.get("HOST") or "").strip() or "local"
    port = str(settings.get("PORT") or "").strip()
    name = str(settings.get("NAME") or "").strip() or "default database"
    location = f"{host}:{port}" if port else host
    return f"{engine} {location}/{name}"
