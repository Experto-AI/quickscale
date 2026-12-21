"""Failure reporting, state finalization, and step adapters.

Implementation detail of :mod:`quickscale_cli.commands.apply_command`;
collaborators are resolved through the sibling modules that define
them (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NoReturn, cast
from urllib.parse import urlparse

import click


from quickscale_cli.commands._module_shared import ModuleEmbedProvenance
from quickscale_core.schema.config_schema import (
    QuickScaleConfig,
)
from quickscale_core.schema.state_schema import (
    QuickScaleState,
)

# AF6 Phase 2 — core step bodies
from quickscale_core.apply.steps import (
    GitIndexSnapshot,
)
from quickscale_cli.commands._types import (
    ApplyContext,
    _APPLY_RECOVERY_FILENAME,
    _FAILED_STEP,
)

import quickscale_cli.commands._types as _types
import quickscale_core.apply.steps.types as _types_2
import quickscale_core.apply.steps as _steps
import quickscale_cli.commands._state as _state
import quickscale_cli.commands._context as _context
import quickscale_core.schema.state_schema as _state_schema
import quickscale_cli.commands._config as _config
import quickscale_cli.commands.interaction as _interaction
import quickscale_cli.commands.apply_support as _apply_support
import quickscale_cli.commands._git_ops as _git_ops
import quickscale_core.apply as _apply
import quickscale_cli.utils._railway_api as _railway_api
import quickscale_cli.utils._railway_cli as _railway_cli
import quickscale_cli.utils._railway_project as _railway_project
import quickscale_core.contracts.module_options as _module_options


def _display_next_steps_impl(
    output_path: Path,
    qs_config: QuickScaleConfig,
    no_docker: bool,
    docker_started: bool | None = None,
    existing_project: bool = False,
) -> None:
    """Display success message and next steps."""
    click.echo("\n" + "=" * 50)
    click.secho("🎉 Apply complete!", fg="green", bold=True)
    click.echo("=" * 50)

    click.echo("\n📋 Next steps:")
    if output_path != Path.cwd():
        click.echo(f"  cd {qs_config.project.slug}")

    _display_docker_next_steps(qs_config, no_docker, docker_started=docker_started)

    modules = qs_config.modules if isinstance(qs_config.modules, Mapping) else {}
    if "backups" in modules:
        _display_backups_next_steps(modules, existing_project=existing_project)
    if "notifications" in modules:
        _display_notifications_next_steps(modules)
    if "analytics" in modules:
        _display_analytics_next_steps(modules)
    if "social" in modules:
        _display_social_next_steps()
    if "billing" in modules:
        _display_billing_next_steps(modules)

    click.echo("\n  Visit: http://localhost:8000")


def _display_docker_next_steps(
    qs_config: QuickScaleConfig, no_docker: bool, *, docker_started: bool | None
) -> None:
    """Display the Docker startup guidance for the apply outcome."""
    if qs_config.docker.start and not no_docker:
        if docker_started is False:
            click.echo("  # Docker auto-start failed during apply")
            click.echo("  quickscale up --build  # Retry Docker startup")
            click.echo("  quickscale logs        # View failure details")
        else:
            click.echo("  # Docker services should be running")
            click.echo("  quickscale logs backend  # View logs")
            click.echo("  quickscale ps        # Check status")
        return
    click.echo("  quickscale up        # Start Docker services")
    click.echo("  quickscale manage migrate  # Run migrations after services start")
    click.echo("  # Or run without Docker (one-shot privileged mode for schema work):")
    click.echo(
        '  QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" poetry run python manage.py migrate'
    )
    click.echo("  poetry run python manage.py runserver")


def _display_backups_next_steps(
    modules: Mapping[str, Any], *, existing_project: bool
) -> None:
    """Display the backups module operations and credential guidance."""
    backups_options = _config._resolved_module_options(
        "backups", modules["backups"].options or {}
    )
    click.echo("\n  # Backups operations")
    click.echo("  poetry run python manage.py quickscale_backups_create")
    click.echo(
        "  poetry run python manage.py quickscale_backups_restore <id> --confirm BACKUP_FILENAME.dump --dry-run"
    )
    click.echo(
        "  poetry run python manage.py quickscale_backups_restore --file /path/to/BACKUP_FILENAME.dump --confirm BACKUP_FILENAME.dump --dry-run"
    )
    click.echo(
        "  export QS_BACKUPS_ALLOW_RESTORE=true  # Required for destructive restores outside local DEBUG"
    )
    click.echo(
        "  JSON artifacts are export-only; generated PostgreSQL projects restore only PostgreSQL 18 custom dumps."
    )
    click.echo("  Admin download and validate stay local-file-only in v1.")
    if existing_project:
        click.echo(
            "  quickscale apply does not rewrite user-owned Docker/CI/E2E files; manually adopt the PostgreSQL 18 tooling updates if this project predates the backups follow-up."
        )
    else:
        click.echo(
            "  Freshly generated Docker and GitHub CI files already install PostgreSQL 18 client tooling."
        )
    if backups_options.get("target_mode") == "private_remote":
        access_key_env_var = str(
            backups_options.get(
                _module_options.BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR_OPTION
            )
            or ""
        )
        secret_key_env_var = str(
            backups_options.get(
                _module_options.BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR_OPTION
            )
            or ""
        )
        click.echo(
            "  Configure runtime credentials via env vars "
            f"`{access_key_env_var}` and `{secret_key_env_var}` before relying "
            "on scheduled or production restore workflows."
        )


def _display_notifications_next_steps(modules: Mapping[str, Any]) -> None:
    """Display the notifications module setup guidance."""
    notifications_options = _config._resolved_module_options(
        "notifications", modules["notifications"].options or {}
    )
    resend_api_key_env_var = str(
        notifications_options.get(
            _module_options.NOTIFICATIONS_RESEND_API_KEY_ENV_VAR_OPTION
        )
        or ""
    )
    webhook_secret_env_var = str(
        notifications_options.get(
            _module_options.NOTIFICATIONS_WEBHOOK_SECRET_ENV_VAR_OPTION
        )
        or ""
    )
    click.echo("\n  # Notifications setup")
    notifications_adapter = _apply_support.module_adapter_module("notifications")
    if bool(notifications_options.get("enabled", True)):
        if notifications_adapter is not None and (
            notifications_adapter.notifications_live_delivery_configured(
                notifications_options
            )
        ):
            resend_domain = str(notifications_options.get("resend_domain", "")).strip()
            click.echo(
                "  Verify SPF/DKIM in Resend for "
                + (resend_domain or "your sending domain")
                + "."
            )
            click.echo(
                f"  Set `{resend_api_key_env_var}` before relying on live email delivery."
            )
        else:
            click.echo(
                "  Local development remains on the console email backend until "
                "you configure a verified Resend domain."
            )
            click.echo(
                f"  When ready, set `{resend_api_key_env_var}` and re-run `quickscale apply`."
            )
        click.echo(
            f"  Set `{webhook_secret_env_var}` before enabling signed delivery webhooks."
        )
    else:
        click.echo(
            "  Notifications is embedded but disabled. Re-enable it in quickscale.yml "
            "when you are ready to own email delivery through the module."
        )


def _display_analytics_next_steps(modules: Mapping[str, Any]) -> None:
    """Display the analytics module setup guidance."""
    analytics_options = _config._resolved_module_options(
        "analytics", modules["analytics"].options or {}
    )
    click.echo("\n  # Analytics setup")
    if bool(analytics_options.get("enabled", True)):
        posthog_api_key_env_var = str(
            analytics_options.get("posthog_api_key_env_var") or ""
        )
        posthog_host = str(analytics_options.get("posthog_host") or "")
        click.echo(
            f"  Set runtime Railway service variable: `{posthog_api_key_env_var}`."
        )
        if posthog_host:
            click.echo(f"  PostHog host from quickscale.yml: {posthog_host}.")
            parsed_host = urlparse(posthog_host)
            hostname = parsed_host.hostname or parsed_host.path.split("/")[0]
            if hostname.endswith(".i.posthog.com") and hostname.count(".") >= 3:
                dashboard_host = f"{hostname.split('.')[0]}.posthog.com"
                dashboard_authority = dashboard_host
            else:
                dashboard_host = hostname
                try:
                    port = parsed_host.port
                except ValueError:
                    port = None
                dashboard_authority = (
                    f"{hostname}:{port}" if port is not None else hostname
                )
            if dashboard_host:
                dashboard_url = (
                    f"{parsed_host.scheme or 'https'}://{dashboard_authority}"
                )
                click.echo(f"  PostHog dashboard: {dashboard_url}")
                click.echo(
                    f"  Live events: {dashboard_url}"
                    "/project/<project-id>/activity/explore"
                )
        else:
            click.echo(
                "  Set `modules.analytics.posthog_host` in quickscale.yml; "
                "there is no host environment variable or fallback."
            )
        click.echo(
            "  Browser analytics reads the server-rendered analytics config "
            "block; no build-time PostHog variables are used."
        )
        click.echo(
            "  Existing React and HTML theme files remain user-owned; quickscale apply "
            "does not rewrite them for analytics."
        )
        click.echo(
            "  The generated CSP derives its exact PostHog origins from "
            "`posthog_host`; delete any hand-written PostHog origins when "
            "adopting them."
        )
        return
    click.echo(
        "  Analytics is embedded but disabled. Re-enable it in quickscale.yml "
        "when you are ready to capture events."
    )


def _display_social_next_steps() -> None:
    """Display the social integration path guidance."""
    click.echo("\n  # Social integration")
    click.echo(
        "  Managed backend transport: "
        + f"{_module_options.SOCIAL_INTEGRATION_BASE_PATH} and {_module_options.SOCIAL_INTEGRATION_EMBEDS_PATH}"
    )
    click.echo(
        "  Fresh showcase_react generations keep Django-owned public pages at "
        + f"{_module_options.SOCIAL_LINK_TREE_PATH} and {_module_options.SOCIAL_EMBEDS_PATH}"
    )
    click.echo(
        "  showcase_react and existing generated projects only receive the managed "
        "backend transport automatically; use manual theme adoption if you want "
        "those public pages."
    )


def _display_billing_next_steps(modules: Mapping[str, Any]) -> None:
    """Display the billing module webhook setup guidance."""
    billing_options = _config._resolved_module_options(
        "billing", modules["billing"].options or {}
    )
    webhook_secret_env_var = str(billing_options.get("webhook_secret_env_var") or "")
    click.echo("\n  # Billing setup")
    click.echo(
        "  Create the Stripe webhook endpoint at API version "
        f"{_module_options.STRIPE_API_VERSION}, "
        "pointed at /billing/webhooks/stripe/."
    )
    click.echo(
        f"  Set `{webhook_secret_env_var}` to the endpoint's signing secret before "
        "enabling billing traffic."
    )
    click.echo(
        "  An endpoint on an older API version stops processing billing webhooks "
        "until it is recreated."
    )


def _display_next_steps(
    output_path: Path,
    qs_config: QuickScaleConfig,
    no_docker: bool,
    docker_started: bool | None = None,
    *,
    existing_project: bool = False,
) -> None:
    """Thin wrapper delegating to core step body (AF6 Phase 2)."""
    step_ctx = _types_2.StepContext(output_path=output_path, qs_config=qs_config)
    _steps.step_display_next_steps(
        step_ctx,
        display_next_steps_fn=_display_next_steps_impl,
        no_docker=no_docker,
        docker_started=docker_started,
        existing_project=existing_project,
    )


def _print_apply_failure_summary(failed_step: str, reason: str) -> None:
    """Print explicit failure summary and skipped steps."""
    click.echo("\n" + "=" * 50)
    click.secho("❌ Apply failed", fg="red", bold=True)
    click.echo("=" * 50)
    click.echo(f"\nFailed step: {failed_step}")
    click.echo(f"Reason: {reason}")
    click.echo("\nSkipped downstream steps:")
    click.echo("  • poetry install")
    click.echo("  • docker start")
    click.echo("  • database migrations")
    click.echo("  • railway deploy")
    click.echo("  • success completion output")


def _abort_after_post_embed_failure(
    ctx: ApplyContext,
    *,
    checkpoint_tree_id: str,
    failed_step: str,
    reason: str,
) -> NoReturn:
    """Persist the resume pointer before aborting post-embed failures.

    Applied state was already written to ``.quickscale/state.yml`` by the
    state-mutating checkpoint path, so the abort only needs to keep the resume
    ledger current.
    """
    if _state._save_apply_recovery_state(
        ctx.output_path,
        checkpoint_tree_id=checkpoint_tree_id,
    ):
        _print_apply_failure_summary(failed_step=failed_step, reason=reason)
        raise click.Abort()

    _print_apply_failure_summary(
        failed_step="apply recovery state persistence",
        reason=(
            f"{failed_step} failed: {reason} QuickScale could not save "
            f".quickscale/{_APPLY_RECOVERY_FILENAME} for rerun recovery."
        ),
    )
    raise click.Abort()


def _finalize_apply_state(
    ctx: ApplyContext,
    post_embed_state: QuickScaleState,
    *,
    checkpoint_tree_id: str,
) -> None:
    """Thin wrapper delegating to core step body (AF6 Phase 2)."""

    def _save_state() -> bool:
        return _state._save_project_state(
            ctx.output_path,
            ctx.qs_config,
            ctx.existing_state,
            list(post_embed_state.modules.keys()),
            ctx.delta,
            state_snapshot=post_embed_state,
        )

    def _save_recovery(*, checkpoint_tree_id: str) -> bool:
        return _state._save_apply_recovery_state(
            ctx.output_path,
            checkpoint_tree_id=checkpoint_tree_id,
        )

    def _clear_recovery() -> None:
        # A deferred clear leaves the flag-bearing ledger for the locked
        # sequence (_steps_lock) to remove only after adoption recording
        # is durable, so an interruption after this save stays resumable.
        if getattr(ctx, "defer_recovery_clear", False) is True:
            ctx.recovery_clear_deferred = True
            return
        _state._clear_apply_recovery_state(ctx.output_path)

    step_ctx = _context._build_step_context(ctx, state_snapshot=post_embed_state)
    outcome = _steps.step_finalize_state(
        step_ctx,
        save_project_state_fn=_save_state,
        save_recovery_state_fn=_save_recovery,
        clear_recovery_state_fn=_clear_recovery,
        checkpoint_tree_id=checkpoint_tree_id,
    )

    if outcome.success:
        return

    _print_apply_failure_summary(
        failed_step=_FAILED_STEP.get(
            "authoritative state persistence", "authoritative state persistence"
        ),
        reason=str(outcome.message),
    )
    raise click.Abort()


def _exec_step_post_embed_snapshot(
    ctx: ApplyContext,
    embedded_modules: list[str],
    provenance_payloads: dict[str, ModuleEmbedProvenance] | None,
    *,
    verified_commit_shas: dict[str, str] | None = None,
) -> tuple[QuickScaleState | None, str | None]:
    """Adapter for step 2 (post-embed state snapshot + git index capture).

    *verified_commit_shas* carries refs proved from local checkpoint evidence
    for modules a retry did not re-add.  Returns ``(post_embed_state,
    checkpoint_tree_id)`` on success, or ``(None, None)`` and raises
    ``click.Abort`` on failure.
    """
    step_ctx = _context._build_step_context(ctx, embedded_modules=embedded_modules)

    def _build_snapshot() -> QuickScaleState | None:
        return _state._build_project_state_snapshot(
            ctx.output_path,
            ctx.qs_config,
            ctx.existing_state,
            embedded_modules,
            ctx.delta,
            provenance_payloads=provenance_payloads,
            verified_commit_shas=verified_commit_shas,
        )

    def _capture_index() -> GitIndexSnapshot | None:
        snapshot = _git_ops._capture_git_index_snapshot(ctx.output_path)
        if snapshot is None:
            return None
        return _steps.GitIndexSnapshot(tree_id=snapshot.tree_id)

    outcome = _steps.step_post_embed_snapshot(
        step_ctx,
        build_state_snapshot=_build_snapshot,
        capture_git_index=_capture_index,
    )

    if not outcome.success:
        _print_apply_failure_summary(
            failed_step="post-embed state snapshot",
            reason=str(outcome.message),
        )
        raise click.Abort()

    post_embed_state = cast(_state_schema.QuickScaleState, step_ctx.state_snapshot)
    return post_embed_state, step_ctx.checkpoint_tree_id or ""


def _exec_step_apply_mutable_config(ctx: ApplyContext) -> None:
    """Adapter for step 11 (apply mutable config).

    Informational step — never fails.
    """
    step_ctx = _context._build_step_context(ctx)
    _steps.step_apply_mutable_config(step_ctx)


def _clear_railway_deploy_marker(executor: _apply.ApplyExecutor) -> None:
    """Best-effort marker clear after a proved-negative submission outcome.

    A failed clear leaves the marker in place, so the next retry refuses
    instead of submitting blindly.
    """
    try:
        executor.clear_railway_deploy_submitted()
    except _apply.LedgerError as error:
        click.secho(
            f"⚠️  Could not clear the Railway deploy submission marker: {error}",
            fg="yellow",
        )


def _legacy_railway_guidance() -> str:
    """Return the manual-reconciliation guidance for a pre-tracking ledger."""
    return (
        "Check the service's deployments in the Railway "
        "dashboard for a deployment created by the interrupted "
        "apply — an empty or unchanged listing alone is not "
        "proof it never submitted. If the dashboard shows such "
        "a deployment, set resume_checkpoint.resume_step_id "
        "to 'authoritative state persistence' and "
        "railway_deploy_tracking_format to 1 in "
        ".quickscale/apply-recovery.yml, then re-run "
        "'quickscale apply'. Only if the dashboard proves no "
        "such deployment exists, set "
        "railway_deploy_tracking_format to 1 and re-run to "
        "submit the deploy."
    )


def _refuse_legacy_railway_ambiguity(
    ctx: ApplyContext,
    executor: _apply.ApplyExecutor,
    *,
    checkpoint_tree_id: str,
    link_state: _railway_cli.RailwayLinkState | None,
) -> None:
    """Refuse step 14 while a pre-tracking ledger leaves submission unresolved.

    Recovery and execution share one decision: the effective state is the
    state recovery already read for this invocation when it cached one, so
    an inconclusive read cannot release the ledger here and a later linked
    read submit under it.  A confirmed-unlinked effective state releases
    the legacy ledger (nothing could have been submitted to a project the
    provider confirms is not linked now and was not marked then); every
    other state — linked, unknown, or a flip from the cached unlinked read
    to linked now — refuses.
    """
    try:
        ledger = executor.load_ledger()
    except _apply.LedgerError as error:
        _refuse_ambiguous_railway_deploy(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            service_name=_railway_project.get_app_service_name(
                ctx.qs_config.project.slug
            ),
            submitted_at="an unknown time",
            detail=f"the recovery ledger could not be read: {error}",
        )
        return
    if ledger is None or ledger.railway_deploy_tracking_format >= 1:
        return
    cached = getattr(ctx, "railway_link_state", None)
    effective = (
        cached if isinstance(cached, _railway_cli.RailwayLinkState) else link_state
    )
    flipped = (
        isinstance(cached, _railway_cli.RailwayLinkState)
        and cached is _railway_cli.RailwayLinkState.UNLINKED
        and link_state is _railway_cli.RailwayLinkState.LINKED
    )
    if (
        _railway_project.has_railway_link_marker(ctx.output_path)
        or effective is not _railway_cli.RailwayLinkState.UNLINKED
        or flipped
    ):
        _refuse_ambiguous_railway_deploy(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            service_name=_railway_project.get_app_service_name(
                ctx.qs_config.project.slug
            ),
            submitted_at="an unknown time",
            detail=(
                "the pending recovery ledger predates Railway "
                "submission tracking, so an earlier submission cannot "
                "be ruled out"
            ),
            recovery_guidance=_legacy_railway_guidance(),
        )


def _exec_step_railway_deploy(
    ctx: ApplyContext,
    post_embed_state: QuickScaleState,
    *,
    checkpoint_tree_id: str,
) -> None:
    """Adapter for step 14 (Railway deploy).

    Records the submission marker before dispatching ``up --detach`` so an
    interruption after Railway accepts it, or a timeout that loses the
    acknowledgement, is distinguishable on retry from a submission that
    never happened.  Only a missing CLI proves no dispatch occurred and
    clears the marker; every other outcome — a time-out, a non-zero exit, a
    signalled child — keeps it, because none proves Railway did not accept
    the submission.

    Whether a deploy is requested is revalidated against the live provider
    link state at the output path before anything is submitted: a stale
    local marker never authorizes a submission, a state that changed since
    the intent bound its request stops instead of deploying to a target the
    operator did not approve, and an unknown state stops without submitting.
    Only a context with no recorded request (a loose caller that never ran
    the intent gate) is decided by the fresh provider read alone.

    Raises ``click.Abort`` on failure via ``_abort_after_post_embed_failure``.
    """
    # An IaC-carrying project deploys only through the guarded deploy
    # sequence; apply never uploads it unverified, legacy entry or not, and
    # never reads the provider state for it.
    is_iac_project = _railway_project.has_railway_iac_file(ctx.output_path)
    executor = _apply.ApplyExecutor(ctx.output_path)
    link_state = (
        None if is_iac_project else _railway_cli.get_railway_link_state(ctx.output_path)
    )
    recorded_request = getattr(ctx, "railway_deploy_requested", None)
    if not isinstance(recorded_request, bool):
        recorded_request = None
    if link_state is _railway_cli.RailwayLinkState.UNKNOWN:
        _abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step="railway deploy",
            reason=(
                "QuickScale could not confirm whether "
                f"{ctx.output_path} is linked to a Railway project, so no "
                "deploy was submitted; a local .railway marker alone never "
                "authorizes one. Check the Railway CLI is installed and "
                "logged in and the connection to Railway, then re-run "
                "'quickscale apply'."
            ),
        )
    if (
        recorded_request is True
        and link_state is _railway_cli.RailwayLinkState.UNLINKED
    ):
        _abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step="railway deploy",
            reason=(
                "The project was linked to Railway when this apply's "
                "intent was bound, but the live provider state at "
                f"{ctx.output_path} now reports no linked project, so the "
                "target changed after approval. No deploy was submitted. "
                "Reconcile the Railway link for this project, then re-run "
                "'quickscale apply'."
            ),
        )
    if recorded_request is False and link_state is _railway_cli.RailwayLinkState.LINKED:
        _abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step="railway deploy",
            reason=(
                "The live provider state at "
                f"{ctx.output_path} now reports a linked Railway project, "
                "but this apply's bound intent requested no Railway "
                "deploy, so the target changed after approval. No deploy "
                "was submitted. Confirm the linked project is the intended "
                "target, then re-run 'quickscale apply --discard-recovery' "
                "so a fresh intent binds it."
            ),
        )
    if not is_iac_project:
        _refuse_legacy_railway_ambiguity(
            ctx,
            executor,
            checkpoint_tree_id=checkpoint_tree_id,
            link_state=link_state,
        )
    proved_target: _railway_api.RailwayLink | None = None
    if link_state is _railway_cli.RailwayLinkState.LINKED:
        # Pin the submission to the proved project/environment/service: a
        # boolean link cannot tell staging from production, so re-prove the
        # target now and refuse when it differs from the intent-bound one.
        try:
            proved_target = _railway_api.prove_railway_deploy_target(
                _railway_project.get_app_service_name(ctx.qs_config.project.slug),
                ctx.output_path,
            )
        except _railway_api.RailwayApiError as error:
            _abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step="railway deploy",
                reason=(
                    "QuickScale confirmed a Railway link at "
                    f"{ctx.output_path} but could not prove its project, "
                    f"environment and service ({error}), so no deploy was "
                    "submitted. Check the Railway CLI is installed and "
                    "logged in and the connection to Railway, then re-run "
                    "'quickscale apply'."
                ),
            )
        bound_target = getattr(ctx, "railway_deploy_target", None)
        if isinstance(bound_target, _railway_api.RailwayLink) and (
            bound_target.project_id,
            bound_target.environment_id,
            bound_target.service_id,
        ) != (
            proved_target.project_id,
            proved_target.environment_id,
            proved_target.service_id,
        ):
            _abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step="railway deploy",
                reason=(
                    "The linked Railway target changed since this apply's "
                    "intent was bound: it now resolves to a different "
                    "project, environment or service than the approved "
                    "one. No deploy was submitted. Confirm the intended "
                    "Railway project and environment, then re-run "
                    "'quickscale apply --discard-recovery' so a fresh "
                    "intent binds the target."
                ),
            )
    is_railway_linked = link_state is _railway_cli.RailwayLinkState.LINKED

    def _deploy_fn(
        project_path: Path,
        service_name: str,
    ) -> Any:
        executor.mark_railway_deploy_submitted(datetime.now(timezone.utc).isoformat())
        try:
            return _railway_cli.deploy_railway_service(
                project_path=project_path,
                service_name=service_name,
                project_id=proved_target.project_id if proved_target else None,
                environment_id=proved_target.environment_id if proved_target else None,
                service_id=proved_target.service_id if proved_target else None,
            )
        except FileNotFoundError:
            _clear_railway_deploy_marker(executor)
            raise

    step_ctx = _context._build_step_context(ctx, state_snapshot=post_embed_state)

    try:
        outcome = _steps.step_railway_deploy(
            step_ctx,
            is_railway_linked=is_railway_linked,
            deploy_railway_fn=_deploy_fn,
            get_service_name_fn=_railway_project.get_app_service_name,
            is_iac_project=is_iac_project,
        )
    except _apply.LedgerError as error:
        _abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step="railway deploy",
            reason=(
                "QuickScale could not record the Railway deploy submission "
                f"in .quickscale/apply-recovery.yml, so no deploy was submitted. {error}"
            ),
        )

    if not outcome.success:
        _abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step="railway deploy",
            reason=str(outcome.message),
        )

    if "Railway IaC project" in outcome.message:
        click.echo(f"ℹ️  {outcome.message}")


def _refuse_ambiguous_railway_deploy(
    ctx: ApplyContext,
    *,
    checkpoint_tree_id: str,
    service_name: str,
    submitted_at: str,
    detail: str,
    recovery_guidance: str | None = None,
) -> None:
    """Abort a retry whose earlier submission outcome cannot be proved."""
    guidance = recovery_guidance or (
        "Keep the railway_deploy_* marker fields in "
        ".quickscale/apply-recovery.yml in place until the Railway "
        "dashboard itself proves the outcome — an empty or unchanged "
        "deployment list may lag an accepted submission and is not "
        "proof. If the dashboard shows a deployment created by the "
        "interrupted apply, set resume_checkpoint.resume_step_id to "
        "'authoritative state persistence', remove only the "
        "railway_deploy_submitted_at field (keep "
        "railway_deploy_tracking_format), and re-run 'quickscale apply'. "
        "Only if the dashboard proves no such deployment exists, remove "
        "only the railway_deploy_submitted_at field (keep "
        "railway_deploy_tracking_format) and re-run to submit the deploy."
    )
    _abort_after_post_embed_failure(
        ctx,
        checkpoint_tree_id=checkpoint_tree_id,
        failed_step="railway deploy",
        reason=(
            f"An earlier apply may have submitted an ambiguous Railway "
            f"deployment for service {service_name!r} at {submitted_at}, and "
            f"its outcome could not be proved ({detail}). No second deploy "
            f"was submitted. {guidance}"
        ),
    )


def _reconcile_ambiguous_railway_deploy(
    ctx: ApplyContext,
    post_embed_state: QuickScaleState,
    *,
    checkpoint_tree_id: str,
) -> bool:
    """Reconcile a recorded step-14 submission before any second submit.

    Returns ``True`` never: no readback outcome is treated as proof, so a
    recorded marker always aborts with a refusal naming the ambiguous
    deployment and submits nothing.  Returns ``False`` only when no
    submission is outstanding, so the caller submits normally.  The
    operator reconciles the outcome in the Railway dashboard (see the
    refusal guidance) before any marker is removed or pointer advanced.

    The ledger is read before any link evidence: a recorded submission on a
    markerless linked project is ambiguous evidence exactly like one beside
    a local marker, so neither provider state nor the marker can waive it.
    """
    service_name = _railway_project.get_app_service_name(ctx.qs_config.project.slug)
    executor = _apply.ApplyExecutor(ctx.output_path)
    try:
        ledger = executor.load_ledger()
    except _apply.LedgerError as error:
        _refuse_ambiguous_railway_deploy(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            service_name=service_name,
            submitted_at="an unknown time",
            detail=f"the recovery ledger could not be read: {error}",
        )
        return False

    submitted_at_raw = (
        ledger.railway_deploy_submitted_at if ledger is not None else None
    )
    if not submitted_at_raw:
        # One cached read decides legacy ambiguity for this invocation:
        # execution reuses it, so an inconclusive read cannot release the
        # ledger here and a later linked read submit under it.
        cached_state = getattr(ctx, "railway_link_state", None)
        if isinstance(cached_state, _railway_cli.RailwayLinkState):
            legacy_state = cached_state
        elif (
            ledger is not None
            and ledger.railway_deploy_tracking_format < 1
            and not _railway_project.has_railway_iac_file(ctx.output_path)
            and not _railway_project.has_railway_link_marker(ctx.output_path)
        ):
            legacy_state = _railway_cli.get_railway_link_state(ctx.output_path)
            ctx.railway_link_state = legacy_state
        else:
            legacy_state = _railway_cli.RailwayLinkState.UNLINKED
        if (
            ledger is not None
            and ledger.railway_deploy_tracking_format < 1
            and (
                _railway_project.has_railway_link_marker(ctx.output_path)
                or (
                    not _railway_project.has_railway_iac_file(ctx.output_path)
                    and legacy_state is not _railway_cli.RailwayLinkState.UNLINKED
                )
            )
        ):
            # A ledger written before submission tracking existed cannot
            # prove step 14 never dispatched: the earlier CLI recorded no
            # marker, so its absence here is not evidence, whatever cursor
            # it carries (a failed best-effort checkpoint can leave the
            # cursor before step 14 even though the old CLI dispatched).
            # Only a fresh bind under a tracking CLI stamps the format, so
            # every pre-tracking ledger reaching step 14 lands here.
            _refuse_ambiguous_railway_deploy(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                service_name=service_name,
                submitted_at="an unknown time",
                detail=(
                    "the pending recovery ledger predates Railway "
                    "submission tracking, so an earlier submission cannot "
                    "be ruled out"
                ),
                recovery_guidance=_legacy_railway_guidance(),
            )
            return False
        return False

    # A deployment listing cannot distinguish a deployment that predates
    # this attempt (but was invisible to an earlier snapshot) from the
    # attempt itself, and may lag an accepted submission altogether.  No
    # readback outcome therefore proves the recorded submission, so the
    # retry refuses for manual reconciliation instead of submitting again
    # or checkpointing on a guess.
    _refuse_ambiguous_railway_deploy(
        ctx,
        checkpoint_tree_id=checkpoint_tree_id,
        service_name=service_name,
        submitted_at=submitted_at_raw,
        detail=(
            "the recorded submission was never checkpointed by the "
            "interrupted apply, and no deployment listing can prove "
            "which submission created a deployment"
        ),
    )
    return False


def _confirm_destructive_remote_phase(
    *,
    should_auto_start_docker: bool,
    should_run_local_migrations: bool,
    non_interactive: bool = False,
    railway_target: _railway_api.RailwayLink | None = None,
) -> None:
    """Display the destructive/remote banner and confirm before steps 11-16.

    When *railway_target* is given (the target this invocation's intent
    bound), the Railway bullet names that project, environment and service
    so the operator approves the actual target, not a conditional deploy.

    Silently returns when ``_AF5_DESTRUCTIVE_CONFIRM_BYPASS`` is set (test
    mode).  Raises ``click.Abort`` when the operator declines.
    """
    if _types._AF5_DESTRUCTIVE_CONFIRM_BYPASS:
        return

    click.echo("\n" + "=" * 50)
    click.secho("⚠️  DESTRUCTIVE / REMOTE OPERATIONS AHEAD", fg="red", bold=True)
    click.echo("=" * 50)
    click.echo(
        "\nThe following steps will modify your database and/or external services:"
    )
    click.echo("  • Apply mutable configuration changes")
    if should_auto_start_docker:
        click.echo("  • Start Docker services")
        click.echo("  • Run database migrations (inside Docker backend container)")
    elif should_run_local_migrations:
        click.echo("  • Run database migrations (local)")
    else:
        click.echo("  • Database migrations step (no migration path configured)")
    if railway_target is not None:
        click.echo(
            "  • Trigger Railway deployment to "
            f"{railway_target.service_name!r} in environment "
            f"{railway_target.environment_name!r} of project "
            f"{railway_target.project_id} (checked live; IaC projects "
            "deploy via 'quickscale deploy railway')"
        )
    else:
        click.echo(
            "  • Trigger Railway deployment when the project is linked to "
            "Railway (checked live; IaC projects deploy via "
            "'quickscale deploy railway')"
        )
    click.echo("  • Finalize authoritative apply state")
    click.echo("  • Display next steps\n")
    _interaction.confirm_or_cancel(
        "Proceed with destructive/remote operations?",
        default=True,
        non_interactive=non_interactive,
        cancelled_message=(
            "\n❌ Destructive/remote phase cancelled. "
            "Steps 1-10 completed successfully."
        ),
    )
