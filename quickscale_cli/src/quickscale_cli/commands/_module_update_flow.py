"""Preflight helpers and the ``update`` command for the module update flow.

The orchestration that patch targets depend on stays in
:mod:`quickscale_cli.commands._module_update`; this module re-exports through it
via :func:`_facade` so patching the orchestration module keeps working.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import click
import yaml

from quickscale_cli.cli_help import QuickScaleCommand
from quickscale_cli.commands._module_update_helpers import (
    _UpdateOutcome,
    _journal_baseline_package,
)
from quickscale_core.utils.regular_file import ProjectInputError, read_regular_bytes
from quickscale_cli.commands._module_update_journal import _UpdateJournalError
from quickscale_cli.commands._module_update_publication import (
    _validate_linked_analytics_inputs,
)

import quickscale_core.advisory_lock as _advisory_lock
import quickscale_core.config as _config
import quickscale_core.project_state_manager as _project_state_manager
import quickscale_core.schema.state_schema as _state_schema
import quickscale_core.utils.git_errors as _git_errors
import quickscale_cli.commands._module_shared as _module_shared
import quickscale_cli.commands._module_update_guard as _module_update_guard
import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._module_update_seal as _module_update_seal
from quickscale_cli.commands._contract_vintage_support import (
    applied_mechanical_step_classes,
    declared_manifest_dependencies,
    load_shipped_contract_manifests,
)
from quickscale_cli.commands.contract_vintage import (
    enforce_shipped_contract_vintage,
)
import quickscale_cli.commands.interaction as _interaction


def _facade() -> Any:
    """Return the orchestration module so patched names resolve through it."""
    from quickscale_cli.commands import _module_update

    return _module_update


def _ensure_authoritative_state_for_update(
    project_path: Path,
    *,
    publish: bool = True,
) -> Any | None:
    """Ensure authoritative state is available before update mutations.

    For config-only / non-consolidated projects, this materializes the
    ``state.yml`` model from ``quickscale.yml`` and legacy ``config.yml``.
    ``publish=False`` keeps the legacy on-disk state untouched; the journaled
    update then publishes the materialized state from its set finalize under
    the transaction's recorded intent.  Returns the loaded (or freshly
    materialized) :class:`QuickScaleState`, or ``None`` when authoritative
    metadata cannot be derived.

    The update path must abort before git mutation when this returns
    ``None`` — synthetic project metadata must never be written.

    Raises:
        StateError: When ``state.yml`` exists but is malformed.  The
            caller's existing ``StateError`` handler surfaces this.
    """
    manager = _project_state_manager.ProjectStateManager(project_path)

    # If state.yml already has consolidated sections, just load and return.
    if manager._state_file_has_consolidated_sections():
        return manager.load_state()

    # If state.yml exists but lacks consolidated sections, check whether
    # it is at least parseable.  A malformed state.yml must surface as
    # StateError (not silently fall through to quickscale.yml).
    if manager.state_file.exists():
        try:
            existing = manager._state_manager.load()
        except _state_schema.StateError:
            raise  # Let caller surface the malformed-state error.
        if existing is not None:
            # Parseable but non-consolidated — materialize.
            return manager.materialize_authoritative_state(publish=publish)

    # No state.yml at all — try quickscale.yml for project metadata.
    return manager.materialize_authoritative_state(publish=publish)


def _load_update_state(project_path: Path) -> Any:
    """Load authoritative state, aborting on failure or no installed modules.

    Returns None when the command should stop because nothing is installed.
    """
    manager = _project_state_manager.ProjectStateManager(project_path)
    try:
        state = manager.load_state()
    except Exception as error:
        click.secho(
            f"❌ Failed to load .quickscale/state.yml: {error}",
            fg="red",
            err=True,
        )
        click.echo(
            "💡 Fix or restore .quickscale/state.yml before running "
            "'quickscale update'.",
            err=True,
        )
        raise click.Abort() from error

    if state is not None:
        _refuse_package_disagreement(state, project_path)

    if state is None or not state.modules:
        click.secho("✅ No modules installed. Nothing to update.", fg="green")
        click.echo("\n💡 Tip: Add modules with 'quickscale plan --add'")
        return None
    return state


def _desired_package_from_config(project_path: Path) -> str | None:
    """Return ``project.package`` positively read from ``quickscale.yml``.

    Only a mapping with a non-empty string package yields a value.  An
    absent config or unparseable regular-file contents return ``None``:
    legacy and materialized projects whose recorded state is the sole
    identity source keep their current behavior, and no disagreement can
    be proved from a config that does not positively name a package.
    A rejected file (non-regular or unreadable) raises
    :class:`_UpdateJournalError` instead of being treated as absent.
    """
    config_path = project_path / "quickscale.yml"
    try:
        payload = read_regular_bytes(config_path)
    except ProjectInputError as error:
        raise _UpdateJournalError(
            f"Cannot read the desired project package: {error}. "
            f"Fix or replace {config_path} and re-run 'quickscale update'. "
            "No files were changed."
        ) from error
    if payload is None:
        return None
    try:
        document = yaml.safe_load(payload.decode("utf-8"))
    except UnicodeDecodeError, yaml.YAMLError:
        return None
    if not isinstance(document, dict):
        return None
    project = document.get("project")
    if not isinstance(project, dict):
        return None
    package = project.get("package")
    return package if isinstance(package, str) and package else None


def _refuse_package_disagreement(state: Any, project_path: Path) -> None:
    """Refuse when desired package positively differs from recorded package.

    Update otherwise selects the recorded package only.  A package-only
    edit in ``quickscale.yml`` is a rename this command does not support,
    so it refuses here, before any guard, seal, journal, or pull.
    """
    desired_package = _desired_package_from_config(project_path)
    if desired_package is None:
        return
    recorded_package = getattr(getattr(state, "project", None), "package", None)
    if not isinstance(recorded_package, str) or not recorded_package:
        return
    if desired_package != recorded_package:
        raise click.ClickException(
            "quickscale.yml names project package "
            f"'{desired_package}', but .quickscale/state.yml records "
            f"'{recorded_package}'. Package renames are not supported "
            "after generation; reconcile quickscale.yml with the recorded "
            "package (or restore the recorded state) and re-run "
            "'quickscale update'. No files were changed."
        )


def _refuse_resume_package_disagreement(
    project_path: Path, pre_update_head: str
) -> None:
    """Refuse a journaled resume whose package identity no longer agrees.

    The journal's baseline package selects the resumed transaction.  A
    positively read desired or recorded package that differs from it
    refuses before any recovery mutation; an unresolvable baseline keeps
    the resume path's existing refusal.
    """
    baseline_package = _journal_baseline_package(project_path, pre_update_head)
    if baseline_package is None:
        return
    desired_package = _desired_package_from_config(project_path)
    if desired_package is not None and desired_package != baseline_package:
        raise _UpdateJournalError(
            "quickscale.yml names project package "
            f"'{desired_package}', but the interrupted update's baseline "
            f"records '{baseline_package}'. Package renames are not "
            "supported after generation; reconcile quickscale.yml with "
            "the recorded package (or restore the recorded state), then "
            "re-run 'quickscale update' to resume the recorded set. "
            "No recovery step was run."
        )
    try:
        live_state = _project_state_manager.ProjectStateManager(
            project_path
        ).load_state()
    except Exception:  # noqa: BLE001 - absent live state leaves the baseline check
        live_state = None
    recorded_package = getattr(getattr(live_state, "project", None), "package", None)
    if (
        isinstance(recorded_package, str)
        and recorded_package
        and recorded_package != baseline_package
    ):
        raise _UpdateJournalError(
            ".quickscale/state.yml names project package "
            f"'{recorded_package}', but the interrupted update's baseline "
            f"records '{baseline_package}'. Package renames are not "
            "supported after generation; reconcile the recorded state "
            "with the baseline, then re-run 'quickscale update' to "
            "resume the recorded set. No recovery step was run."
        )


def _validate_update_preconditions(
    state: Any, project_path: Path, *, acknowledged: bool, confirming: bool
) -> None:
    """Enforce contract vintage, warn on drift, and validate module readiness."""
    _refuse_package_disagreement(state, project_path)
    shipped_manifests = load_shipped_contract_manifests(state.modules)
    enforce_shipped_contract_vintage(
        state,
        state.modules,
        operation="'quickscale update'",
        acknowledged=acknowledged,
        allow_mechanical_steps=True,
        applied_mechanical_classes=applied_mechanical_step_classes(project_path),
        confirming=confirming,
        project_path=project_path,
        writes_managed_files=True,
        records_verified_steps=True,
        pending_dependencies=declared_manifest_dependencies(shipped_manifests),
        # Finalize syncs dependency entries and refreshes the lock, then
        # re-proves package steps from the effective state and reports
        # any installed-version mismatch the lock refresh cannot fix.
        package_sync_pending=True,
    )

    # Surface module version drift between state and legacy config.
    # Non-fatal: update reconciles both files at the end.
    try:
        legacy_config = _config.load_config()
    except _config.ConfigError:
        legacy_config = None
    _module_shared._warn_version_drift_for_update(project_path, legacy_config)

    for name in state.modules:
        if not _module_shared._validate_module_readiness(name):
            raise click.Abort()


def _acquire_update_lock(project_path: Path) -> Any:
    """Acquire the update advisory lock, aborting on contention."""
    lock = _advisory_lock.AdvisoryLock(project_path, operation="update")
    try:
        lock.acquire()
    except _advisory_lock.AdvisoryLockContentionError as error:
        click.secho(f"❌ {error}", fg="red", err=True)
        raise click.Abort() from error
    return lock


def _resolve_pre_update_head(project_path: Path) -> str:
    """Return the pre-update HEAD, or an empty string when unresolvable."""
    try:
        return subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "rev-parse", "HEAD"],  # noqa: S607 - PATH-resolved executable by design
            cwd=project_path,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except subprocess.CalledProcessError:
        # ``_validate_update_environment`` already required a git repository;
        # without a resolvable HEAD there is no committed state to roll back
        # to, so partial-failure rollback is skipped.
        return ""


def _regenerate_update_wiring(project_path: Path, state: Any) -> bool:
    """Regenerate the managed wiring after every pull; True on success.

    The refreshed hash records are written into *state*, which the caller
    saves once with the module provenance.  A journaled failure leaves the
    atomic live images and keeps the transaction journal; the caller reports
    the set as failed and the next update resumes it.
    """
    try:
        wiring_success, wiring_message = (
            _module_update_io._regenerate_and_record_managed_wiring(
                project_path,
                state.project.package,
                state,
            )
        )
        if not wiring_success:
            raise RuntimeError(wiring_message)
        click.echo("  ✅ Regenerated managed module wiring")
    except Exception as error:  # noqa: BLE001 - rollback is handled by the caller
        click.secho(
            f"❌ Failed to regenerate managed module wiring: {error}",
            fg="red",
            err=True,
        )
        click.echo(
            "💡 Fix the reported cause, then re-run 'quickscale update' "
            "to resume the recorded set.",
            err=True,
        )
        return False
    return True


def _preflight_local_guards(
    project_path: Path,
    state: Any,
) -> str | None:
    """Run every module's local pre-pull guard before writing the journal.

    A refusal here must leave no journal: the documented repair is
    ``quickscale apply``, and a pending journal would make apply refuse it.
    Returns the failing module name, or ``None`` when every module passes.
    """
    try:
        _validate_linked_analytics_inputs(project_path)
    except ValueError as error:
        raise click.ClickException(str(error)) from error
    for name, module_state in state.modules.items():
        if not _module_update_guard._check_local_pre_pull_guard(
            project_path, name, module_state
        ):
            return str(name)
    return None


def _format_required_module_error(offenders: list[tuple[str, str]]) -> str:
    """Format a required-module refusal for the update command."""
    pairs = ", ".join(
        f"'{dependant}' requires '{required}'" for dependant, required in offenders
    )
    return (
        f"Installed modules are missing a required module: {pairs}. "
        "Run 'quickscale apply' to add the required module, or remove the "
        "dependant first; the transaction is not started until the installed "
        "set satisfies every requirement."
    )


def _missing_required_module_error(
    project_path: Path,
    state: Any,
    seal_plans: dict[str, _module_update_seal._UpdateSealPlan],
) -> str | None:
    """Return a required-module gap before any pull or journal write.

    An update that cannot satisfy the installed set's (or the target
    manifests') ``required_modules`` must not start a transaction: the
    documented repair is ``quickscale apply`` to add the required module, and
    a pending journal would make apply refuse it.  Checking before the journal
    keeps that repair reachable.
    """
    installed = set(state.modules)
    offenders: list[tuple[str, str]] = []

    def _collect(document: Any, name: str, source: str) -> str | None:
        if not isinstance(document, dict):
            return f"{source} is not a YAML mapping"
        required_modules = document.get("required_modules", [])
        if not isinstance(required_modules, list):
            return f"{source} has a non-list required_modules"
        for required in required_modules:
            if not isinstance(required, str):
                return f"{source} has a non-string required_modules entry"
            if required not in installed:
                pair = (name, required)
                if pair not in offenders:
                    offenders.append(pair)
        return None

    # The installed manifests are always readable; check them before any
    # target object is needed, so a local gap is reported as itself.
    for name in sorted(installed):
        local_manifest = project_path / "modules" / name / "module.yml"
        if not local_manifest.exists():
            continue
        try:
            document = yaml.safe_load(local_manifest.read_text())
        except yaml.YAMLError as error:
            return (
                f"Cannot update: the manifest for {name!r} is not valid YAML: "
                f"{error}. Reconcile the module set before retrying."
            )
        problem = _collect(document, name, f"the manifest for {name!r}")
        if problem is not None:
            return f"Cannot update: {problem}. Reconcile the module set."
    if offenders:
        return _format_required_module_error(offenders)

    for name in sorted(installed):
        plan = seal_plans.get(name)
        if plan is None:
            continue
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "show", f"{plan.branch_sha}:module.yml"],  # noqa: S607 - PATH-resolved executable by design
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            # The seal may equal the branch tip, so the preflight had no
            # reason to fetch the target object.  Fetch it before deciding
            # the requirement is absent; an unreadable target fails closed.
            try:
                _module_update_seal._fetch_remote_commit(
                    _facade()._MODULE_UPDATE_REMOTE, plan.branch_sha
                )
            except _git_errors.GitError as error:
                return (
                    f"Cannot update: the target manifest for {name!r} "
                    f"({plan.branch_sha[:12]}) could not be read: {error}. "
                    "Reconcile the module set before retrying."
                )
            result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
                ["git", "show", f"{plan.branch_sha}:module.yml"],  # noqa: S607 - PATH-resolved executable by design
                cwd=project_path,
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode != 0:
                return (
                    f"Cannot update: the target manifest for {name!r} "
                    f"({plan.branch_sha[:12]}) could not be read. "
                    "Reconcile the module set before retrying."
                )
        try:
            document = yaml.safe_load(result.stdout)
        except yaml.YAMLError as error:
            return (
                f"Cannot update: the target manifest for {name!r} "
                f"({plan.branch_sha[:12]}) is not valid YAML: {error}. "
                "Reconcile the module set before retrying."
            )
        problem = _collect(
            document,
            name,
            f"the target manifest for {name!r} ({plan.branch_sha[:12]})",
        )
        if problem is not None:
            return f"Cannot update: {problem}. Reconcile the module set."

    if not offenders:
        return None
    return _format_required_module_error(offenders)


def _report_update_outcome(outcome: _UpdateOutcome) -> None:
    """Print the failure report or the success banner for a finished update."""
    if outcome.failed_modules:
        click.secho(
            "\n❌ Module update stopped due to failure",
            fg="red",
            bold=True,
            err=True,
        )
        click.echo(
            f"Failed module(s): {', '.join(outcome.failed_modules)}",
            err=True,
        )
        if outcome.updated_modules:
            click.echo(
                "The recorded module set is kept; fix the failure and re-run "
                "'quickscale update' to resume it.",
                err=True,
            )
        raise click.Abort()

    if outcome.set_failed:
        click.secho(
            f"\n❌ {outcome.set_failed}",
            fg="red",
            bold=True,
            err=True,
        )
        if outcome.updated_modules:
            click.echo(
                "The recorded module set is kept; fix the failure and re-run "
                "'quickscale update' to resume it.",
                err=True,
            )
        raise click.Abort()

    if outcome.lock_failed:
        click.secho(
            "\n❌ Module update finished without a refreshed poetry.lock",
            fg="red",
            bold=True,
            err=True,
        )
        if outcome.updated_modules:
            click.echo(
                "The recorded module set is kept; fix the failure and re-run "
                "'quickscale update' to resume it.",
                err=True,
            )
        raise click.Abort()

    if outcome.wiring_failed:
        click.secho(
            "\n❌ Module update finished without regenerated managed wiring",
            fg="red",
            bold=True,
            err=True,
        )
        if outcome.updated_modules:
            click.echo(
                "The recorded module set is kept; fix the failure and re-run "
                "'quickscale update' to resume it.",
                err=True,
            )
        raise click.Abort()

    click.secho("\n🎉 Module update complete!", fg="green", bold=True)


@click.command(cls=QuickScaleCommand)
@click.option(
    "--no-preview",
    is_flag=True,
    help="Skip diff preview before updating",
)
@click.option(
    "--acknowledge-contract-vintage",
    is_flag=True,
    help="Proceed after manually adopting every required generated-file contract.",
)
@click.option(
    "--confirm-contract-adoption",
    is_flag=True,
    help=(
        "Proceed for this invocation and record only the generated-project "
        "contract steps whose check passes. Each unadopted manual step's "
        "content/hash check is verified first; a failing step stays "
        "unrecorded and is named, and no longer blocks this run. Complete the "
        "manual steps 'quickscale status' lists to record them."
    ),
)
@_interaction.non_interactive_option
@_module_update_guard.allow_local_changes_option
def update(
    no_preview: bool,
    acknowledge_contract_vintage: bool,
    confirm_contract_adoption: bool,
    allow_local_changes: bool,
    non_interactive: bool,
) -> None:
    r"""
    Update all installed QuickScale modules to their latest versions.

    \b
    This command:
      - Reads installed modules from .quickscale/state.yml
      - Refuses modules whose files were edited since their recorded commit,
        or whose recorded tree cannot be verified
      - Verifies every module's sealed release tag and split-branch tree
        before the first pull
      - Updates ONLY modules you've explicitly installed
      - Shows a diff preview before updating (unless --no-preview)
      - Asks for confirmation before starting; --yes/--non-interactive
        accepts the prompt's declared default
      - Journals the set before the first pull, writes state.yml once, and
        commits the updated module set once
      - Refreshes poetry.lock after the module set's dependencies change
      - Restores an interrupted update's recorded set on the next run
    """
    flow = _facade()
    try:
        _module_shared._validate_update_environment()

        project_path = Path.cwd()
        pending = _module_update_journal._update_journal_present(project_path)
        state = None
        if pending:
            # Recovery must not depend on the current state: an interrupted
            # tracking restore can leave state.yml temporarily absent.
            click.secho(
                "⚠️  An interrupted module update is pending; resuming it.",
                fg="yellow",
                bold=True,
            )
            _interaction.confirm_or_cancel(
                "\n❓ Continue with update?",
                default=True,
                non_interactive=non_interactive,
                cancelled_message="❌ Update cancelled",
            )
        else:
            state = flow._load_update_state(project_path)
            if state is None:
                return

            flow._validate_update_preconditions(
                state,
                project_path,
                acknowledged=acknowledge_contract_vintage or confirm_contract_adoption,
                confirming=confirm_contract_adoption,
            )

            # Show installed modules
            click.echo(f"📦 Found {len(state.modules)} installed module(s):")
            for name, module_state in state.modules.items():
                click.echo(f"  - {name} ({module_state.version})")

            if not no_preview:
                click.echo("\n🔍 Preview mode: Changes will be shown before updating")

            # Confirm update
            _interaction.confirm_or_cancel(
                "\n❓ Continue with update?",
                default=True,
                non_interactive=non_interactive,
                cancelled_message="❌ Update cancelled",
            )

        outcome = flow._run_update_under_lock(
            state,
            project_path,
            no_preview=no_preview,
            confirm_contract_adoption=confirm_contract_adoption,
            allow_local_changes=allow_local_changes,
            resume_requested=pending,
            acknowledge_contract_vintage=acknowledge_contract_vintage,
        )
        _report_update_outcome(outcome)

    except _git_errors.GitError as e:
        click.secho(f"❌ Git error: {e}", fg="red", err=True)
        raise click.Abort()
    except click.Abort:
        raise
    except click.ClickException:
        raise
    except _UpdateJournalError as e:
        click.secho(f"❌ {e}", fg="red", err=True)
        raise click.Abort() from e
    except Exception as e:
        click.secho(f"❌ Unexpected error: {e}", fg="red", err=True)
        raise click.Abort()
