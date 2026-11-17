"""Destructive-restore gate owned by the backups module.

The DR engine never reads the backups module's environment.  The backups
surfaces read the operator gate here once and pass its decision to the engine
as the explicit ``allow_restore`` value on each restore request.
"""

from __future__ import annotations

import os

RESTORE_GATE_ENV_VAR = "QS_BACKUPS_ALLOW_RESTORE"

RESTORE_GATE_MESSAGE = (
    "Restore execution is blocked outside local development until "
    f"{RESTORE_GATE_ENV_VAR}=true is set."
)


def restore_execution_allowed() -> bool:
    """Return whether the operator enabled destructive restore execution."""
    return os.getenv(RESTORE_GATE_ENV_VAR, "").strip().lower() == "true"


def restore_gate_refusal(*, allow_production: bool) -> str:
    """Return the operator-facing refusal for a closed restore gate."""
    message = RESTORE_GATE_MESSAGE
    if allow_production:
        message += " --allow-production does not bypass this environment gate."
    return message
