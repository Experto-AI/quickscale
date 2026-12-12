"""User-facing error reporting for ``quickscale up``."""

from __future__ import annotations

import re
import os
import subprocess
import sys
from pathlib import Path

import click

from quickscale_cli.utils._compose_identity import ComposeIdentity
from quickscale_cli.utils._docker_evidence import DOCKER_EVIDENCE_ENV_VAR
from quickscale_core.runtime._log_redaction import redact_sensitive_text


def _show_port_recovery_guidance(port: int | str) -> None:
    """Offer inspection without presuming authority over the port holder."""
    click.echo(
        f"Inspect the port holder with 'lsof -i :{port}'. Before changing either "
        "Compose project, check for an interrupted apply in both namespaces "
        "and confirm its Docker operations have settled. Follow the Docker "
        "workflow guide's pending-operation procedure.",
        err=True,
    )


def _show_manage_recovery_hint(*, standalone_tip: bool = True) -> None:
    """Keep apply-owned failures from suggesting a separate Docker mutation.

    ``standalone_tip`` keeps the historical startup suggestion for an ordinary
    ``manage`` lookup failure.  Paths that can also report an apply-owned child
    pass ``False`` so a standalone failure gains no new advice while an apply
    child still gets the settlement guidance.
    """
    if DOCKER_EVIDENCE_ENV_VAR in os.environ:
        click.echo(
            "Confirm Docker operations in this Compose namespace have settled "
            "and follow the Docker workflow guide's pending-operation procedure "
            "before making any manual change.",
            err=True,
        )
    elif standalone_tip:
        click.echo("💡 Tip: Start services with 'quickscale up' first", err=True)


def _echo_redacted_text(text: str, *, err: bool) -> None:
    """Write redacted text without failing on the destination encoding.

    Text can carry replacement characters from undecodable child output, and a
    non-UTF-8 terminal cannot encode every glyph.  Encode to the target
    stream's own encoding with replacement first, so the readable parts still
    reach the operator.
    """
    redacted = redact_sensitive_text(text)
    stream = sys.stderr if err else sys.stdout
    encoding = getattr(stream, "encoding", None) or "utf-8"
    try:
        safe = redacted.encode(encoding, errors="replace").decode(
            encoding, errors="replace"
        )
    except LookupError, UnicodeEncodeError:
        safe = redacted.encode("ascii", errors="backslashreplace").decode("ascii")
    click.echo(safe, nl=False, err=err)


def _echo_captured_child_output(error: subprocess.CalledProcessError) -> None:
    """Show a failed child's captured output once, on the failure stream.

    A child that ran with its output attached to the terminal leaves no
    captured bytes on the error, so this never repeats already streamed output.
    A nested caller such as the Docker-backed apply keeps stderr for the
    operator and may discard stdout, so the failure report carries both streams
    on stderr.  An unterminated stream gains one newline so it cannot run into
    the next diagnostic or the recovery hint.
    """
    for stream in (error.stdout, error.stderr):
        if not stream:
            continue
        rendered = str(stream)
        if not rendered.endswith("\n"):
            rendered += "\n"
        _echo_redacted_text(rendered, err=True)


def _report_manage_failure(error: subprocess.CalledProcessError) -> None:
    """Report a failed ``manage`` exec with its original status and output."""
    click.secho(
        f"❌ Error: Command failed (exit code: {error.returncode})",
        fg="red",
        err=True,
    )
    _echo_captured_child_output(error)
    # Any child failure can leave an apply-owned Docker effect in flight; never
    # suggest a manual change without the settlement procedure. A standalone
    # child failure gains no startup advice: its captured output names the cause.
    _show_manage_recovery_hint(standalone_tip=False)


def _report_manage_interruption() -> None:
    """Report an interrupted apply-owned exec without implying a safe mutation."""
    _echo_redacted_text("\n⚠️  Interrupted by user\n", err=False)
    _show_manage_recovery_hint(standalone_tip=False)


def _handle_up_error(error: subprocess.CalledProcessError) -> None:
    """Handle docker compose up errors with user-friendly messages."""
    error_output = error.stderr if error.stderr else ""
    stdout_output = error.stdout if error.stdout else ""
    full_output = error_output + stdout_output

    port_conflict_match = re.search(
        r"Bind for [\d.]+:(\d+) failed: port is already allocated",
        full_output,
        re.IGNORECASE,
    )

    if port_conflict_match:
        conflict_port = port_conflict_match.group(1)
        click.secho(
            f"❌ Error: Port {conflict_port} is already in use",
            fg="red",
            err=True,
        )
        _show_port_recovery_guidance(conflict_port)
    else:
        click.secho(
            f"❌ Error: Failed to start services (exit code: {error.returncode})",
            fg="red",
            err=True,
        )
        if full_output:
            click.echo(f"\nError output:\n{full_output}", err=True)
        click.echo(
            "💡 Tip: Check Docker logs with 'quickscale logs' for details",
            err=True,
        )


def _command_contains(error: subprocess.CalledProcessError, *tokens: str) -> bool:
    """Check whether error command contains all tokens"""
    cmd = error.cmd
    if isinstance(cmd, list):
        cmd_text = " ".join(str(part) for part in cmd)
    else:
        cmd_text = str(cmd)
    return all(token in cmd_text for token in tokens)


def _is_inconsistent_migration_history(error: subprocess.CalledProcessError) -> bool:
    """Return whether a failed migrate reported InconsistentMigrationHistory."""
    output = (error.stderr or "") + (error.stdout or "")
    return "InconsistentMigrationHistory" in output


def _show_inconsistent_migration_history_help(
    identity: ComposeIdentity | None = None,
) -> None:
    """Explain the leftover-volume cause of an inconsistent migration history.

    Compose names volumes after its effective project name, so a project that
    resolves to an earlier project's namespace attaches to that project's
    database.  Its recorded migration history predates the modules embedded
    now (a swapped ``AUTH_USER_MODEL`` in particular), and Django refuses to
    continue.
    """

    from quickscale_cli.utils.docker_utils import find_stale_project_volumes

    stale_volumes = find_stale_project_volumes(Path.cwd(), identity=identity)
    click.echo(
        "\n💡 This usually means the database predates the modules embedded in "
        "this project.\n"
        "   Docker volumes are named after the effective Compose project "
        "namespace\n"
        "   (the directory name by default), so a new project reuses the "
        "database of\n"
        "   any earlier project with the same namespace.",
        err=True,
    )
    if stale_volumes is None:
        click.echo(
            "\n   Could not inspect this project's Docker volumes, so no removal "
            "target is assumed.\n"
            "   After Docker is available, run 'quickscale down --volumes'; it "
            "removes only\n   volumes whose Compose project, logical key and "
            "physical name are proven.",
            err=True,
        )
        return
    if stale_volumes:
        click.echo(
            "\n   Volumes currently attached to this project's Compose namespace:",
            err=True,
        )
        for _logical_key, physical_name in stale_volumes:
            click.echo(f"     • {physical_name}", err=True)
        click.echo(
            "\n   To start from a clean database (destroys its contents):\n"
            "     quickscale down --volumes\n"
            "     quickscale up\n"
            "\n   The command re-resolves the project at execution time and removes\n"
            "   every volume it can prove; the list above is a snapshot from this\n"
            "   failure.",
            err=True,
        )
    else:
        click.echo(
            "\n   No volumes are currently attached to this project's Compose "
            "namespace.\n"
            "   If you need to clear the database, run 'quickscale down --volumes'\n"
            "   and then 'quickscale up'.",
            err=True,
        )
    click.echo(
        "\n   To keep the data instead, inspect it with 'quickscale logs backend' "
        "and reconcile\n   the migration history manually.",
        err=True,
    )


def _handle_up_process_error(
    error: subprocess.CalledProcessError,
    *,
    identity: ComposeIdentity | None = None,
) -> None:
    """Report a failed post-start action or Compose invocation."""
    if _command_contains(error, "manage.py", "migrate"):
        click.secho(
            "❌ Error: Services started but database migration failed",
            fg="red",
            err=True,
        )
        if error.stderr:
            click.echo(f"\nError output:\n{error.stderr}", err=True)
        if _is_inconsistent_migration_history(error):
            _show_inconsistent_migration_history_help(identity=identity)
        else:
            click.echo(
                "💡 Tip: Run 'quickscale manage migrate' and inspect logs with 'quickscale logs backend'",
                err=True,
            )
        return

    if _command_contains(error, "manage.py", "createsuperuser"):
        click.secho(
            "❌ Error: Services started but superuser creation failed",
            fg="red",
            err=True,
        )
        click.echo("💡 Tip: Run 'quickscale manage createsuperuser' manually", err=True)
        return

    _handle_up_error(error)
