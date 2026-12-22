"""Deploy submission evidence, dispatch, verification, and summary.

Implementation detail of :mod:`quickscale_cli.commands._deploy_service_config`;
that module re-exports every name defined here;
its docstring states which patch targets stay on the facade and which move to
the defining sibling.
"""

from __future__ import annotations

import json
import os
import pathlib as _pathlib
import shlex
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import click

import quickscale_core.generator.runtime_database as _runtime_database
import quickscale_cli.utils._railway_api as _railway_api
import quickscale_cli.utils._railway_cli as _railway_cli
import quickscale_cli.utils._railway_project as _railway_project


#: Transient evidence that a standalone deploy submission was dispatched
#: without Railway acknowledging it.  It is written before dispatch and
#: removed only on acknowledgement (or a proved never-dispatched missing
#: CLI), so an interrupted attempt refuses a blind rerun until the
#: operator reconciles it against the Railway deployment history.  It
#: carries no secret: the service name, the proved target IDs, the
#: submission time and the original invocation's retry arguments only.
#: The ``.lock`` suffix deliberately matches the transient-local-state
#: ``.quickscale/*.lock`` exclusion shipped in both generated ignore
#: files, so the record never enters source or image packaging.
_DEPLOY_SUBMISSION_MARKER = (
    _pathlib.Path(".quickscale") / "deploy-railway-submission.lock"
)


#: Output fragments with which the Railway child itself reports that it
#: timed out before the submission was acknowledged.  The parent-side
#: subprocess timeout arrives as ``TimeoutError`` instead; these are the
#: child-reported spellings this classification covers, and no others.
_CHILD_TIMEOUT_MARKERS = ("timed out", "timeout", "deadline exceeded")


def _child_reported_timeout(result: Any) -> bool:
    """Return whether a failed child's output reports its own timeout."""
    output = f"{result.stderr or ''}\n{result.stdout or ''}".casefold()
    return any(marker in output for marker in _CHILD_TIMEOUT_MARKERS)


def _unknown_deploy_submission_message(app_service: str, cause: str) -> str:
    """Return the lost-acknowledgement diagnostic for one submission."""
    return (
        f"Deployment submission for service {app_service!r} has an unknown "
        f"outcome: the Railway CLI {cause}, so Railway may or may not have "
        "accepted the submission. Check the service's deployment history "
        "in the Railway dashboard before resubmitting. Resubmit only if "
        "that history proves no deployment was created by this submission; "
        "an empty or unchanged listing does not prove that. If a deployment "
        "from this submission exists, do not resubmit. Nothing was retried "
        "automatically."
    )


def _deploy_submission_marker_path(project_path: _pathlib.Path) -> _pathlib.Path:
    """Return the submission-evidence path under *project_path*."""
    return project_path / _DEPLOY_SUBMISSION_MARKER


def _valid_deploy_submission_payload(payload: dict[str, Any]) -> bool:
    """Return whether *payload* has exactly the writer's record shape.

    Every field the writer records must be present with its written type;
    anything else is malformed evidence, never a record to reconstruct a
    retry command from by guessing the missing original options.
    """
    string_fields = (
        "submitted_at",
        "service",
        "project_id",
        "environment_id",
        "service_id",
    )
    if not all(
        isinstance(payload.get(field), str) and payload.get(field)
        for field in string_fields
    ):
        return False
    retry_args = payload.get("retry_args")
    if not (
        isinstance(retry_args, list)
        and len(retry_args) >= 2
        and retry_args[0] == "--project-name"
        and retry_args[1] == payload.get("service")
    ):
        return False
    # The writer emits only the two adoption flags, in this order, each
    # at most once; any other suffix is not a record the writer produced.
    return retry_args[2:] in (
        [],
        ["--acknowledge-contract-vintage"],
        ["--confirm-contract-adoption"],
        ["--acknowledge-contract-vintage", "--confirm-contract-adoption"],
    )


def _deploy_retry_command(payload: dict[str, Any]) -> str:
    """Return the original invocation's deploy command for the refusal.

    Callers validate the record shape first; an invalid shape never
    reaches this helper, so the stored arguments are the only source.
    """
    args = payload.get("retry_args") or []
    return "quickscale deploy railway " + " ".join(shlex.quote(arg) for arg in args)


def _record_deploy_submission(
    project_path: _pathlib.Path,
    app_service: str,
    link: _railway_api.RailwayLink,
    retry_flags: str = "",
) -> None:
    """Persist submission evidence before dispatch, refusing if it cannot.

    The record is staged beside the marker and atomically replaced, so an
    interruption during the write itself leaves either the previous state
    or the complete record, never a partial one.  A failed record refuses
    the dispatch: submitting without evidence would reintroduce the blind
    rerun this record exists to prevent.
    """
    marker = _deploy_submission_marker_path(project_path)
    payload = {
        "submitted_at": datetime.now(timezone.utc).isoformat(),
        "service": app_service,
        "project_id": link.project_id,
        "environment_id": link.environment_id,
        "service_id": link.service_id,
        # The rerun must reuse the original service override and adoption
        # options: a bare command in a differently named checkout would
        # target the wrong service and refuse on the IaC mismatch.
        "retry_args": ["--project-name", app_service, *shlex.split(retry_flags)],
    }
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        temporary = marker.parent / (marker.name + ".tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, marker)
    except OSError as error:
        raise click.ClickException(
            "Could not record the Railway deploy submission in "
            f"{_DEPLOY_SUBMISSION_MARKER.as_posix()}; nothing was submitted. "
            "Fix the project directory and re-run "
            f"'quickscale deploy railway --project-name {app_service}' ({error})."
        ) from error


def _clear_deploy_submission(project_path: _pathlib.Path) -> None:
    """Remove submission evidence after acknowledgement or proved no-dispatch.

    A removal failure warns naming the record: the next deploy refuses
    while it remains, and its refusal names the manual reconciliation and
    removal step, so the failure stays loud instead of silent.
    """
    marker = _deploy_submission_marker_path(project_path)
    try:
        marker.unlink(missing_ok=True)
    except OSError as error:
        click.secho(
            f"⚠️  Could not remove the deploy submission record {marker}: "
            f"{error}. The next deploy refuses until it is removed after "
            "reconciling the deployment in the Railway dashboard.",
            fg="yellow",
            err=True,
        )


def _unreconciled_recovery_guidance(marker: str, retry_phrase: str) -> str:
    """Return the two-branch manual reconciliation guidance.

    A deployment proved to exist clears the record for *future* deploys
    without resubmitting the interrupted attempt; only proof that no
    deployment was created may resubmit it.  An empty or unchanged
    listing proves neither branch.
    """
    return (
        "If a deployment from that attempt exists, do not re-run this "
        "deploy for that attempt; remove "
        f"{marker} to record the reconciliation so future deploys can "
        "proceed. Only if the history proves no deployment was created "
        f"by that attempt, remove the marker and re-run {retry_phrase}. "
        "An empty or unchanged listing does not prove non-submission."
    )


def _refuse_unreconciled_deploy_submission(project_path: _pathlib.Path) -> None:
    """Refuse a deploy while an earlier submission outcome is unresolved.

    An unreadable or malformed record refuses closed: only the operator
    reconciling the dashboard history can prove what happened, and the
    refusal names that manual step plus the record to remove afterwards.
    """
    marker = _deploy_submission_marker_path(project_path)
    try:
        raw = marker.read_text(encoding="utf-8")
    except FileNotFoundError:
        return
    except (OSError, UnicodeDecodeError) as error:
        raise click.ClickException(
            f"Could not read the unreconciled Railway deploy submission "
            f"record {marker.as_posix()}: {error}. Check the service's "
            "deployment history in the Railway dashboard. "
            + _unreconciled_recovery_guidance(
                marker.as_posix(),
                "'quickscale deploy railway' with the same options as the "
                "interrupted attempt",
            )
        ) from error
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        payload = None
    if not isinstance(payload, dict) or not _valid_deploy_submission_payload(payload):
        raise click.ClickException(
            f"The unreconciled Railway deploy submission record "
            f"{marker.as_posix()} is unreadable, so the earlier command "
            "cannot be proved complete or incomplete. Check the service's "
            "deployment history in the Railway dashboard. "
            + _unreconciled_recovery_guidance(
                marker.as_posix(),
                "'quickscale deploy railway' with the same options as the "
                "interrupted attempt",
            )
        ) from None
    service = str(payload.get("service") or "an unknown service")
    submitted_at = str(payload.get("submitted_at") or "an unknown time")
    raise click.ClickException(
        f"A previous Railway deploy submission record for service {service!r} "
        f"at {submitted_at} is unreconciled: this record alone cannot prove "
        "whether the earlier command completed or was interrupted, whether "
        "Railway received anything, acknowledged it, or was never "
        "dispatched. Before submitting again, check "
        "that service's deployment history in the Railway dashboard. "
        + _unreconciled_recovery_guidance(
            _DEPLOY_SUBMISSION_MARKER.as_posix(),
            f"'{_deploy_retry_command(payload)}'",
        )
    )


def _deploy_app_step(
    app_service: str,
    link: _railway_api.RailwayLink,
    verify: Callable[[], None] | None = None,
    retry_flags: str = "",
) -> None:
    """Deploy application to Railway with the verified link IDs."""
    click.echo(
        "💡 Using the project contract's Railway service settings declared in "
        ".railway/railway.py"
    )
    click.echo(
        "💡 The pre-deploy command runs ./predeploy.sh (migrations + cache table)"
    )
    click.echo("This may take a few minutes...")
    if verify is not None:
        verify()

    project_path = _pathlib.Path.cwd()
    _record_deploy_submission(project_path, app_service, link, retry_flags)
    try:
        result = _railway_cli.deploy_railway_service(
            project_path=project_path,
            service_name=app_service,
            timeout=60,
            project_id=link.project_id,
            environment_id=link.environment_id,
            service_id=link.service_id,
        )
    except FileNotFoundError:
        # A missing CLI proves no dispatch occurred, so the record clears
        # like the apply path's proved-negative outcome; every other
        # outcome keeps it for the next invocation's refusal.
        _clear_deploy_submission(project_path)
        raise
    except TimeoutError:
        raise click.ClickException(
            _unknown_deploy_submission_message(
                app_service, "timed out before acknowledging it"
            )
        ) from None
    except KeyboardInterrupt:
        raise click.ClickException(
            _unknown_deploy_submission_message(
                app_service, "was interrupted before acknowledging it"
            )
        ) from None

    if result.returncode < 0:
        raise click.ClickException(
            _unknown_deploy_submission_message(
                app_service, "ended by a signal before acknowledging it"
            )
        ) from None
    if result.returncode != 0:
        if _child_reported_timeout(result):
            raise click.ClickException(
                _unknown_deploy_submission_message(
                    app_service, "reported a timeout before acknowledging it"
                )
            ) from None
        click.secho("❌ Error: Deployment failed", fg="red", err=True)
        click.echo(f"\n{result.stderr}", err=True)
        click.echo("\n💡 Troubleshooting:", err=True)
        click.echo("   - Check build logs: railway logs", err=True)
        click.echo("   - Verify Dockerfile is present", err=True)
        click.echo("   - Check pyproject.toml dependencies", err=True)
        click.echo("   - Ensure DATABASE_URL is linked to PostgreSQL service", err=True)
        click.echo(
            "   - Check the applied service settings in the Railway service",
            err=True,
        )
        sys.exit(1)

    # The acknowledgement alone does not clear the evidence: an
    # interruption before the command completes (readback or summary)
    # must still refuse a blind rerun, so the deploy command clears the
    # record only after the final summary has printed.
    click.secho("✅ Deployment started", fg="green")
    click.echo("💡 Railway is building and preparing your application...")
    click.echo("💡 The applied service settings will:")
    click.echo("   1. Run ./predeploy.sh (runtime role + migrations + cache table)")
    click.echo("   2. Start ./start.sh (Gunicorn under the restricted role)")
    click.echo("   3. Gate the deployment on readiness (/ready/)")


def _verify_deployment_step(app_service: str) -> bool:
    """Verify environment variables were set correctly."""
    try:
        deployed_vars = _railway_project.get_railway_variables(app_service)
    except Exception as exc:
        raise click.ClickException(
            f"Unable to verify Railway variables for service '{app_service}': {exc}"
        ) from exc
    if deployed_vars is None:
        raise click.ClickException(
            f"Unable to verify Railway variables for service '{app_service}'."
        )
    database_url_present = False

    required_vars = [
        "DATABASE_URL",
        "SECRET_KEY",
        "DEBUG",
        "DJANGO_SETTINGS_MODULE",
        "ALLOWED_HOSTS",
    ]
    missing_vars: list[str] = []
    present_vars: list[tuple[str, str]] = []
    for var in required_vars:
        # A sealed variable reads back as None: the provider reports the
        # name present with an unreadable value, which proves presence
        # exactly as a readable value did before sealed reads existed.
        # An absent name or a blank readable value proves nothing.
        if var not in deployed_vars or deployed_vars[var] == "":
            missing_vars.append(var)
            continue
        if var == "SECRET_KEY":
            present_vars.append((var, "<set>"))
        elif var == "DATABASE_URL":
            present_vars.append((var, "<linked to PostgreSQL>"))
            database_url_present = True
        else:
            value = deployed_vars[var]
            if value is None:
                present_vars.append((var, "<sealed>"))
            else:
                if len(value) > 50:
                    value = value[:50] + "..."
                present_vars.append((var, value))

    if not missing_vars:
        click.secho("✅ Environment variables verified", fg="green")
    else:
        click.secho(
            f"⚠️  Environment variables partially configured "
            f"({len(missing_vars)} missing)",
            fg="yellow",
        )
    for var, value in present_vars:
        click.echo(f"   • {var}={value}")
    for var in missing_vars:
        click.secho(f"   ⚠️  {var} not set", fg="yellow")

    return database_url_present


def _display_summary(
    app_service: str,
    domain_url: str | None,
    database_linked: bool,
    postgres_service: str,
    *,
    link: _railway_api.RailwayLink | None = None,
) -> None:
    """Display deployment summary."""
    # Every manual follow-up command binds to the proved target (or the
    # app service by name when no link was proved here), never to whatever
    # service the directory happens to link by default.
    selector = (
        f"--project {link.project_id} --environment {link.environment_id} "
        f"--service {link.service_id}"
        if link is not None
        else f"--service {app_service}"
    )
    click.echo("\n" + "=" * 60)
    click.secho("🎉 DEPLOYMENT SUMMARY", fg="green", bold=True)
    click.echo("=" * 60)

    click.echo(f"\n📦 Project: {app_service}")
    if domain_url:
        click.echo(f"🌐 URL: {domain_url}")
        click.echo("💡 Note: First deployment may take 5-10 minutes")
    else:
        click.echo("🌐 URL: Not confirmed")

    click.echo("\n✅ Services configured:")
    click.echo("   • PostgreSQL database")
    click.echo(f"   • {app_service} application")
    if database_linked:
        click.echo("   • DATABASE_URL linked")
    else:
        click.echo("   • DATABASE_URL not linked (manual action required)")
    if domain_url:
        click.echo("   • Public domain generated")
    else:
        # No confirmed URL is not proof no domain exists: generation may
        # have timed out after creating one.  Report only the unconfirmed
        # result and bind the manual follow-up to the proved target.
        click.echo("   • Public domain not confirmed (manual action required)")
        click.echo(
            "     Check the proved service first (domain-list command "
            "above); generate only if none is listed, then set "
            "ALLOWED_HOSTS on that target."
        )

    click.echo("\n📋 Next steps:")
    click.echo(
        "   1. Verify this submission is the latest deployment in the "
        "Railway dashboard history for the proved target"
    )
    click.echo(
        f"   2. Monitor deployment: railway logs --latest {selector}; "
        "if it is no longer the latest, open that deployment in the "
        "dashboard to inspect it, then wait for it to complete"
    )
    if domain_url:
        click.echo(f"   3. Visit your site: {domain_url}")
    else:
        click.echo("   3. Get URL: once the domain check above identifies it")
    click.echo(
        "   4. Create superuser automatically: set DJANGO_SUPERUSER_USERNAME, "
        "DJANGO_SUPERUSER_EMAIL and DJANGO_SUPERUSER_PASSWORD variables in Railway "
        "dashboard — start.sh will create it on next deploy"
    )
    click.echo(
        f"      Or manually: railway ssh --service {app_service} "
        f"python manage.py createsuperuser"
    )
    if domain_url:
        # A custom hostname is a different command from generating the
        # Railway-provided domain: it names the hostname explicitly.
        # With no confirmed domain the check-first bullet above is the
        # only domain path, so this step is omitted rather than repeated.
        click.echo(
            "   5. Configure a custom hostname (optional): "
            f"railway domain <custom-hostname> {selector}"
        )

    click.echo("\n⚠️  Important:")
    click.echo(
        "   • Monitor logs for startup errors only after the history "
        f"verification above: railway logs --latest {selector}"
    )
    click.echo("   • Verify DATABASE_URL in Railway dashboard > Variables")
    if not database_linked:
        click.echo(
            "   • Link DB manually: railway variable set "
            f"'DATABASE_URL=${{{{{postgres_service}.DATABASE_URL}}}}' "
            f"{selector}"
        )
    click.echo("   • Check healthcheck status in Railway dashboard")
    click.echo(
        "   • predeploy.sh creates the restricted "
        f"'{_runtime_database.QS_RUNTIME_DB_ROLE}' database role, then applies "
        "migrations and the cache table"
    )
    click.echo(
        "   • start.sh strips the superuser database URLs and serves under "
        "the restricted role"
    )

    click.echo("\n📖 Documentation:")
    click.echo("   • Railway: https://docs.railway.app")
    click.echo("   • QuickScale: docs/deployment/railway.md")

    click.echo("\n" + "=" * 60)
    click.secho("✅ Deployment process completed successfully!", fg="green", bold=True)
    click.echo("=" * 60)
