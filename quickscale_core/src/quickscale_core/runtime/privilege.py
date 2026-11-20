"""The one owner of QuickScale's database-privilege classification.

Generated launchers select a one-shot command mode with environment variables:
``QS_PRIVILEGED_COMMAND`` runs schema work under the superuser ``DATABASE_URL``,
``QS_NON_DB_COMMAND`` runs a bootstrap command that needs no database, and
``QS_ALLOW_BYPASSRLS=1`` is the non-serving development and test escape hatch.
Every QuickScale package that has to know which mode a process is in reads those
selectors through this module, so the organizations boot guard, the launcher
helpers and the settings resolver cannot drift into separate policies.

``PRIVILEGED_COMMANDS`` is the only declaration of the sanctioned privileged
commands.  The runtime settings facade re-exports it as
``KNOWN_PRIVILEGED_COMMANDS``; no other package defines its own copy.
"""

from __future__ import annotations

import os

#: The only sanctioned ``QS_PRIVILEGED_COMMAND`` values.  Generated launchers
#: select these commands to run schema work under the superuser ``DATABASE_URL``
#: with ``QS_RUNTIME_DB_URL=""``; any other value fails closed.
PRIVILEGED_COMMANDS: frozenset[str] = frozenset({"migrate", "createcachetable"})

#: A sanctioned privileged command is selected for this process.
PRIVILEGE_MODE_PRIVILEGED = "privileged"
#: ``QS_ALLOW_BYPASSRLS=1`` is set for this non-serving process.
PRIVILEGE_MODE_BYPASS = "bypass"
#: A non-database bootstrap command is selected for this process.
PRIVILEGE_MODE_NON_DB = "non_db"
#: This process is an ordinary serving process.
PRIVILEGE_MODE_SERVING = "serving"


def bypass_rls_enabled() -> bool:
    """Return whether the non-serving ``QS_ALLOW_BYPASSRLS=1`` opt-in is set.

    The opt-in is never persisted configuration: the generated launchers set it
    as a one-shot prefix on a development or test command.
    """
    return os.environ.get("QS_ALLOW_BYPASSRLS") == "1"


def privilege_mode() -> str:
    """Classify this process's database-privilege mode.

    The precedence keeps every existing fail-closed exemption intact:

    1. a sanctioned ``QS_PRIVILEGED_COMMAND`` is ``"privileged"``, even when the
       bypass flag is also present;
    2. ``QS_ALLOW_BYPASSRLS=1`` is ``"bypass"``;
    3. any ``QS_NON_DB_COMMAND`` is ``"non_db"``; the settings resolver still
       validates its value against its own allowlist before serving;
    4. otherwise the process is ``"serving"``.

    An unrecognised or empty ``QS_PRIVILEGED_COMMAND`` never returns
    ``"privileged"``, so an unknown value cannot become an escape hatch.  The
    organizations boot guard exempts only ``"privileged"`` and ``"bypass"``;
    every other mode must still fail closed under a BYPASSRLS or SUPERUSER role.
    """
    privileged_command = os.environ.get("QS_PRIVILEGED_COMMAND", "")
    if privileged_command in PRIVILEGED_COMMANDS:
        return PRIVILEGE_MODE_PRIVILEGED
    if bypass_rls_enabled():
        return PRIVILEGE_MODE_BYPASS
    if os.environ.get("QS_NON_DB_COMMAND", ""):
        return PRIVILEGE_MODE_NON_DB
    return PRIVILEGE_MODE_SERVING


def privileged_command_environment(command: str) -> dict[str, str]:
    """Return the one-shot environment selecting *command*'s privileged role.

    Raises ``ValueError`` for a command outside :data:`PRIVILEGED_COMMANDS`, so
    a child process cannot run an unsanctioned management command under the
    superuser ``DATABASE_URL``.  The caller supplies the resolved privileged URL
    as ``DATABASE_URL``; this mapping only selects the command mode and clears
    the restricted runtime URL.
    """
    if command not in PRIVILEGED_COMMANDS:
        supported = ", ".join(sorted(PRIVILEGED_COMMANDS))
        raise ValueError(
            f"{command!r} is not a sanctioned privileged command. "
            f"Supported values: {supported}."
        )
    return {"QS_PRIVILEGED_COMMAND": command, "QS_RUNTIME_DB_URL": ""}
