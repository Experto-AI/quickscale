"""Post-restore migration and system-check steps for the DR adapter."""

from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING, Any

from quickscale_core.dr_engine._errors import BackupError
from quickscale_core.dr_engine._safe_failures import BackupStageError
from quickscale_core.runtime.privilege import privileged_command_environment

if TYPE_CHECKING:
    from collections.abc import Sequence


def _resolve_post_restore_target(guarded_connections: Sequence[Any]) -> Any:
    """Return the guarded connection the restore used for the post-restore steps.

    The restore resolves its target through the one guarded entry point.  The
    post-restore migration must run on that same database, so re-resolving the
    environment here would let a changed ``QS_BACKUPS_DB_URL`` bind the
    migration to another target after the restore already wrote the first one.
    """
    if not guarded_connections:
        raise BackupError(
            "Post-restore steps require the guarded connection the restore resolved."
        )
    return guarded_connections[0]


def _restore_target_identity(connection: Any) -> str:
    """Describe a restore target without exposing its credentials."""
    settings_dict = connection.settings
    engine = str(settings_dict.get("ENGINE") or "unknown engine").strip()
    host = str(settings_dict.get("HOST") or "").strip() or "local"
    port = str(settings_dict.get("PORT") or "").strip()
    name = str(settings_dict.get("NAME") or "").strip() or "default database"
    location = f"{host}:{port}" if port else host
    return f"{engine} {location}/{name}"


def _run_post_restore_migration(
    connection: Any,
    *,
    target_identity: str,
) -> str:
    """Run the post-restore forward migration in a fresh child process.

    The child is bound to the same restore target.  When the backup
    connection resolved a privileged URL, the launcher command mode
    (:func:`quickscale_core.runtime.privilege.privileged_command_environment`
    selects ``QS_PRIVILEGED_COMMAND=migrate`` and an explicitly blank
    ``QS_RUNTIME_DB_URL``) selects it.  A project that configures its
    already-privileged default connection directly inherits the same settings
    and connection configuration in the child instead.  Django's long-lived
    serving connection is never elevated or switched.
    """
    environment = os.environ.copy()
    environment.pop("QS_NON_DB_COMMAND", None)
    database_url = str(connection.url or "").strip()
    if database_url:
        environment.update(privileged_command_environment("migrate"))
        environment["DATABASE_URL"] = database_url
    else:
        # The project's own settings already define this privileged default
        # target; inherit them unchanged rather than inventing a URL.
        environment.pop("QS_PRIVILEGED_COMMAND", None)

    try:
        completed = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [
                sys.executable,
                "-m",
                "django",
                "migrate",
                "--noinput",
                # The durable purge replay-pending marker is deliberately
                # present while this recovery migration runs, so the
                # deploy-blocking check that reports it must not stop the
                # restore's own schema step.  The post-restore system check
                # below runs the full check set once the purges are re-applied.
                "--skip-checks",
            ],
            capture_output=True,
            text=True,
            check=False,
            env=environment,
        )
    except OSError as exc:
        raise BackupStageError(
            f"Unable to launch the post-restore forward migration for target "
            f"{target_identity}; check the runtime's Python and PostgreSQL "
            "tooling."
        ) from exc

    if completed.returncode != 0:
        raise BackupStageError(
            f"Post-restore forward migration failed for target {target_identity} "
            f"(exit {completed.returncode}); raw diagnostics are withheld."
        )
    return "Post-restore forward migration completed."


def _safe_object_label(obj: Any) -> str:
    """Return verified Django model/field metadata, never an instance's text."""
    from django.db import models

    if isinstance(obj, models.Field):
        model = getattr(obj, "model", None)
        if model is None:
            # An unbound field (a check fixture, for example) has no verified
            # model label.  Omit the prefix and keep the check id.
            return ""
        meta = model._meta
        return f"{meta.app_label}.{meta.object_name}.{obj.name}"
    if isinstance(obj, models.Model):
        meta = obj._meta
        return f"{meta.app_label}.{meta.object_name}"
    if isinstance(obj, type) and issubclass(obj, models.Model):
        # Django's standard model checks (for example models.E015) pass the
        # model class itself, not an instance.
        meta = obj._meta
        return f"{meta.app_label}.{meta.object_name}"
    return ""


def _format_post_restore_check_message(message: Any) -> str:
    """Render only the structural object/code; the read-only check has the text."""
    label = _safe_object_label(message.obj)
    prefix = f"{label}: " if label else ""
    return (
        f"{prefix}({message.id}) see the documented read-only check output "
        "for the reason."
    )


def _run_post_restore_check(*, target_identity: str) -> str:
    """Run Django's system checks under the serving connection and return output."""
    from io import StringIO

    from django.core.management import call_command
    from django.core.management.base import SystemCheckError

    check_stdout = StringIO()
    check_stderr = StringIO()
    try:
        call_command(
            "check",
            stdout=check_stdout,
            stderr=check_stderr,
        )
    except SystemCheckError:
        # The exception carries rendered check text, not structured evidence.
        # Re-run the framework and render only structural object/id fields;
        # the read-only check carries the reason text.
        from django.core import checks

        try:
            issues = checks.run_checks()
        except Exception:
            issues = []
        serious = [
            message
            for message in issues
            if message.is_serious() and not message.is_silenced()
        ]
        message = f"Post-restore system check failed for target {target_identity}."
        if serious:
            message += "\n" + "\n".join(
                _format_post_restore_check_message(item) for item in serious
            )
        raise BackupStageError(message) from None
    except Exception:
        raise BackupStageError(
            f"Post-restore system check failed for target {target_identity}; "
            "run the documented read-only checks for the diagnosis."
        ) from None
    # Warning-only output is not rendered: a check's free text is untrusted
    # even when the command exits successfully.
    return "System check passed; run `manage.py check` for any warnings."
