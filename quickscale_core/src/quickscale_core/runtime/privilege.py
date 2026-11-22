"""The one owner of QuickScale's database-privilege and credential scope.

Generated launchers select a one-shot command mode with environment variables:
``QS_PRIVILEGED_COMMAND`` runs schema work under the superuser ``DATABASE_URL``,
``QS_NON_DB_COMMAND`` runs a bootstrap command that needs no database, and
``QS_ALLOW_BYPASSRLS=1`` is the non-serving development and test escape hatch.
Every QuickScale package that has to know which mode a process is in reads those
selectors through this module, so the organizations boot guard, the launcher
helpers and the settings resolver cannot drift into separate policies.

The serving launcher also declares ``QS_SERVING_PROCESS=1`` for the web
process.  Maintenance work — a database backup, a restore, or a lifecycle lock —
must not resolve its privileged credential there: a serving worker keeps only
the restricted runtime connection.  ``maintenance_credentials_available()`` is
that decision, and the serving declaration always wins: a separate operator
process runs maintenance work, and may label itself with
``QS_MAINTENANCE_JOB=<job>`` for diagnostics, but that label never overrides
the serving declaration.  The DR resolver calls
:func:`require_maintenance_credentials` before it reads any environment
variable or project dotenv file, so inherited settings cannot make a serving
worker a maintenance client.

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

#: The generated serving launcher sets this selector for the web process.
SERVING_PROCESS_ENV_VAR = "QS_SERVING_PROCESS"
#: An explicitly scoped operator job selects itself with this variable.
MAINTENANCE_JOB_ENV_VAR = "QS_MAINTENANCE_JOB"
#: The one-shot command-mode selectors generated launchers set.
PRIVILEGED_COMMAND_ENV_VAR = "QS_PRIVILEGED_COMMAND"
NON_DB_COMMAND_ENV_VAR = "QS_NON_DB_COMMAND"
#: The non-serving development and test escape hatch.
BYPASS_RLS_ENV_VAR = "QS_ALLOW_BYPASSRLS"
#: The restricted runtime-role connection the serving process selects.
RUNTIME_DATABASE_URL_ENV_VAR = "QS_RUNTIME_DB_URL"


class MaintenanceCredentialError(RuntimeError):
    """A serving process tried to resolve a maintenance credential."""


def serving_process_selected() -> bool:
    """Return whether this process declares itself the serving web service."""
    return os.environ.get(SERVING_PROCESS_ENV_VAR) == "1"


def maintenance_job_selected() -> bool:
    """Return whether this process carries an operator-job diagnostic label.

    The label identifies a one-off job in diagnostics.  It never grants
    maintenance credentials and never overrides the serving declaration.
    """
    return bool(os.environ.get(MAINTENANCE_JOB_ENV_VAR, "").strip())


def maintenance_credentials_available() -> bool:
    """Return whether this process may resolve maintenance credentials.

    The serving declaration is absolute: a process that declares itself the
    serving web service never resolves a maintenance credential, even when an
    inherited :data:`MAINTENANCE_JOB_ENV_VAR` label is present.  A separate
    operator process — one that does not carry the serving declaration — is the
    only maintenance scope.
    """
    return not serving_process_selected()


def mark_maintenance_job(job: str) -> None:
    """Label this process as a maintenance job for diagnostics.

    Operator entry points call this before they ask the DR engine for a
    privileged connection.  *job* is a non-empty diagnostic label such as
    ``backups-create`` or ``dr-restore``; the value is not a credential, and
    the label never overrides the serving declaration.
    """
    scope = job.strip()
    if not scope:
        raise ValueError("A maintenance job needs a non-empty scope name.")
    os.environ[MAINTENANCE_JOB_ENV_VAR] = scope


def require_maintenance_credentials(operation: str) -> None:
    """Refuse maintenance-credential resolution from the serving process.

    The DR engine calls this *before* it reads any credential source, so an
    inherited environment variable or project dotenv file cannot turn a serving
    worker into a maintenance client.  The serving declaration is absolute; a
    one-off job runs in a separate process outside it and may label itself with
    :func:`mark_maintenance_job` or ``QS_MAINTENANCE_JOB=<job>`` for diagnostics.
    """
    if maintenance_credentials_available():
        return
    raise MaintenanceCredentialError(
        f"{operation} needs a maintenance credential, but this process is the "
        "serving web service. Run it as a separate operator job outside the "
        "serving process; the serving declaration always wins, and "
        f"{MAINTENANCE_JOB_ENV_VAR} is only a diagnostic label."
    )


def selected_privileged_command() -> str:
    """Return the one-shot privileged command selector, or an empty string."""
    return os.environ.get(PRIVILEGED_COMMAND_ENV_VAR, "")


def selected_non_db_command() -> str:
    """Return the one-shot non-database command selector, or an empty string."""
    return os.environ.get(NON_DB_COMMAND_ENV_VAR, "")


def bypass_rls_enabled() -> bool:
    """Return whether the non-serving ``QS_ALLOW_BYPASSRLS=1`` opt-in is set.

    The opt-in is never persisted configuration: the generated launchers set it
    as a one-shot prefix on a development or test command.
    """
    return os.environ.get(BYPASS_RLS_ENV_VAR) == "1"


def bootstrap_command_selected() -> bool:
    """Return whether a one-shot bootstrap command selector is present.

    The generated media-durability guard uses this to exempt bootstrap command
    modes from serving rules.  It matches the database selection's effective
    precedence: a present ``QS_PRIVILEGED_COMMAND`` or ``QS_NON_DB_COMMAND``
    means the process is not a serving process, even when the non-serving
    ``QS_ALLOW_BYPASSRLS`` flag is also present.  The database resolver still
    validates the selector value itself and fails closed on an unknown
    privileged command.
    """
    return bool(selected_privileged_command() or selected_non_db_command())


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
    privileged_command = selected_privileged_command()
    if privileged_command in PRIVILEGED_COMMANDS:
        return PRIVILEGE_MODE_PRIVILEGED
    if bypass_rls_enabled():
        return PRIVILEGE_MODE_BYPASS
    if selected_non_db_command():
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
    return {PRIVILEGED_COMMAND_ENV_VAR: command, RUNTIME_DATABASE_URL_ENV_VAR: ""}
