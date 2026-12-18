"""Deterministic fresh-first execution and verification."""

from .constants import (
    EXISTING_RECIPIENT_REASON,
    FRESH_FIRST_COMPONENT_DIR_SKIP,
    FRESH_FIRST_COPY_MISSING_DIRS,
    FRESH_FIRST_DONOR_DJANGO_FILES,
    FRESH_FIRST_MANAGED_PACKAGE_ROOT_FILES,
    FRESH_FIRST_NO_SYMBOL_MERGE,
    FRESH_FIRST_REPLACED_ROOT_FILES,
    FRESH_FIRST_UTILITY_DIRS,
    MANUAL_HANDOFF_REASON,
)
from .design_layer import _execute_port_donor_design
from .identity import _build_identity_reconciliation_plan
from .manual_checks import _identity_write_through_alias_failure
from .model import (
    WebsiteMigrationInput,
    WebsiteMigrationReport,
    ProjectSnapshot,
    _append_blocker,
    _append_check,
    _append_completed_step,
    _append_skipped_step,
    _make_report,
    _record_changed_file,
    _remove_path,
)
from .page_copy import (
    _complete_partial_page_directory,
    _copy_router_app_staged,
    _is_proven_intact_page_copy,
    _is_truncated_page_copy,
)
from .planning import (
    _build_pending_manual_actions,
    _fresh_first_actions,
    _prepare_website_migration_report,
)
from .report_actions import _manual_continuation_actions
from .package_json_editing import (
    _collect_missing_frontend_dependencies,
    _insert_frontend_dependencies,
)
from .preflight import (
    _existing_recipient_clean_tree_check,
    _protected_recipient_paths,
    _validate_distinct_paths,
    _validate_project_root,
)
from .project_apps import (
    _copy_project_app,
    _donor_migration_carry_inventory,
    _mount_project_app_urls,
    _register_project_apps,
)
from .settings_facade import (
    _plan_pre_facade_settings_rewrite,
    _write_rewritten_settings,
)
from .promotion_paths import ReportPathOperationalError, _validate_report_path
from .recipient_promotion import PromotionLockError, _promotion_lock
from .regeneration import (
    _execute_regenerate_recipient,
    _plan_website_migration_iterate,
    _preflight_iterate_paths,
)
from .snapshots import _load_project_snapshot
from .symbol_merge import append_missing_generated_symbols
from .toml_editing import (
    _collect_missing_path_dependency_values,
    _insert_missing_path_dependencies,
)
import shutil
from ..handoff_prompt import HANDOFF_PROMPT_FILENAME, write_handoff_prompt
from pathlib import Path
from quickscale_core.advisory_lock import AdvisoryLock
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.schema.state_schema import StateManager
from typing import Any
from .execution_verification import (
    _admit_journal_dependent_report_path as _admit_journal_dependent_report_path,
    _append_verification_result as _append_verification_result,
    _build_verification_subprocess_context as _build_verification_subprocess_context,
    _execute_verification_stack as _execute_verification_stack,
    _report_path_failure as _report_path_failure,
    _run_verification_command as _run_verification_command,
    _verification_command_specs as _verification_command_specs,
    run_manual_continuation as run_manual_continuation,
)


def _copy_path(source: Path, destination: Path) -> None:
    _remove_path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, destination)
        return
    shutil.copy2(source, destination)


def _refresh_recipient_snapshot(report: WebsiteMigrationReport) -> ProjectSnapshot:
    """Reload the recipient snapshot after a mutation step."""
    if report.recipient is None:
        raise ValueError("Recipient snapshot is unavailable.")
    refreshed = _load_project_snapshot(report.recipient.path)
    report.recipient = refreshed
    if report.donor is not None and report.path_dependency_diff is not None:
        fresh_first_actions = _fresh_first_actions(
            report.donor,
            refreshed,
            identity_reconciliation_required=report.identity_reconciliation_required,
            path_dependency_diff=report.path_dependency_diff,
            project_apps=report.donor.project_apps,
            frontend_dependency_merge=report.frontend_dependency_merge,
        )
        report.planned_actions = (
            _manual_continuation_actions(
                report.donor, refreshed, fresh_first_actions=fresh_first_actions
            )
            if report.manual_continuation
            else fresh_first_actions
        )
    return refreshed


def _execute_identity_reconciliation(report: WebsiteMigrationReport) -> None:
    """Reconcile the recipient identity to the donor identity when required."""
    if report.donor is None or report.recipient is None:
        raise ValueError("Donor and recipient snapshots are required before execution.")

    if not report.identity_reconciliation_required:
        _append_completed_step(
            report,
            step="identity-reconciliation",
            detail="Recipient slug/package already match the donor identity; no reconciliation was required.",
        )
        return

    recipient_snapshot = report.recipient
    old_slug = recipient_snapshot.identity.slug
    old_package = recipient_snapshot.identity.package
    # Refuse an aliased donor hard link before taking the state lock,
    # whose acquisition creates the recipient .quickscale directory;
    # the locked re-check below stays authoritative for the writes.
    pre_lock_plan = _build_identity_reconciliation_plan(report)
    pre_lock_failure = _identity_write_through_alias_failure(report, pre_lock_plan)
    if pre_lock_failure is not None:
        raise ValueError(pre_lock_failure)
    state_lock = AdvisoryLock(
        recipient_snapshot.path,
        operation="website-migration-identity-reconciliation",
    )
    with state_lock:
        plan = _build_identity_reconciliation_plan(report)
        alias_failure = _identity_write_through_alias_failure(report, plan)
        if alias_failure is not None:
            raise ValueError(alias_failure)
        recipient_snapshot.config_path.write_text(plan.config_content)
        _record_changed_file(report, recipient_snapshot.config_path)

        if plan.source_package_dir != plan.target_package_dir:
            plan.source_package_dir.rename(plan.target_package_dir)
            _record_changed_file(report, plan.source_package_dir)
            _record_changed_file(report, plan.target_package_dir)

        for target_path, content in plan.file_updates:
            target_path.write_text(content)
            _record_changed_file(report, target_path)

        if plan.state is not None:
            project_state = ProjectStateManager(recipient_snapshot.path)
            project_state.save_state(plan.state)
            StateManager(recipient_snapshot.path).flush_empty_consolidated_sections()
            _record_changed_file(
                report,
                recipient_snapshot.path / ".quickscale" / "state.yml",
            )

    refreshed = _refresh_recipient_snapshot(report)
    _append_completed_step(
        report,
        step="identity-reconciliation",
        detail=(
            f"Reconciled recipient identity from slug={old_slug}, package={old_package} "
            f"to slug={refreshed.identity.slug}, package={refreshed.identity.package}."
        ),
    )


def _execute_copy_custom_router_and_pages(report: WebsiteMigrationReport) -> None:
    """Copy donor-only SPA pages into the recipient when the donor carries them."""
    if report.donor is None or report.recipient is None:
        raise ValueError("Donor and recipient snapshots are required before execution.")

    copied_app = False
    if FRESH_FIRST_REPLACED_ROOT_FILES:
        app_relative_path = FRESH_FIRST_REPLACED_ROOT_FILES[0]
        donor_app = report.donor.path / app_relative_path
        if donor_app.is_file():
            recipient_app = report.recipient.path / app_relative_path
            _copy_router_app_staged(donor_app, recipient_app)
            _record_changed_file(report, recipient_app)
            copied_app = True

    copied_pages: list[str] = []
    incomplete_pages: list[str] = []
    if FRESH_FIRST_COPY_MISSING_DIRS:
        pages_relative_path = FRESH_FIRST_COPY_MISSING_DIRS[0]
        donor_pages_dir = report.donor.path / pages_relative_path
        if donor_pages_dir.is_dir():
            recipient_pages_dir = report.recipient.path / pages_relative_path
            recipient_pages_dir.mkdir(parents=True, exist_ok=True)
            recipient_names = {path.name for path in recipient_pages_dir.iterdir()}
            for source_path in sorted(
                donor_pages_dir.iterdir(), key=lambda item: item.name
            ):
                destination_path = recipient_pages_dir / source_path.name
                if source_path.is_dir() and destination_path.is_dir():
                    if _complete_partial_page_directory(
                        report,
                        source_path,
                        destination_path,
                        recipient_pages_dir,
                        incomplete_pages,
                        report.recipient.path,
                    ):
                        copied_pages.append(source_path.name)
                    continue
                if source_path.name in recipient_names:
                    if (
                        source_path.is_file()
                        and destination_path.is_file()
                        and _is_truncated_page_copy(source_path, destination_path)
                        and not _is_proven_intact_page_copy(
                            report.recipient.path, destination_path
                        )
                    ):
                        incomplete_pages.append(source_path.name)
                    continue
                _copy_path(source_path, destination_path)
                _record_changed_file(report, destination_path)
                copied_pages.append(source_path.name)
    if incomplete_pages:
        raise ValueError(
            "copy-custom-router-and-pages: partially copied page file(s) "
            f"remain: {', '.join(sorted(incomplete_pages))}; if a named file "
            "is a complete page, preserve it outside the tree before "
            "removing it, remove partial copies, and rerun"
        )

    _append_completed_step(
        report,
        step="copy-custom-router-and-pages",
        detail=(
            f"Copied donor App.tsx: {'yes' if copied_app else 'no'}; "
            f"donor-only pages: {', '.join(copied_pages) or '(none)'}."
        ),
    )


def _execute_copy_custom_components_and_utilities(
    report: WebsiteMigrationReport,
) -> None:
    """Copy donor component directories and utility trees into the recipient."""
    if report.donor is None or report.recipient is None:
        raise ValueError("Donor and recipient snapshots are required before execution.")

    donor_components_dir = report.donor.path / "frontend" / "src" / "components"
    recipient_components_dir = report.recipient.path / "frontend" / "src" / "components"

    copied_component_dirs: list[str] = []
    component_sources = (
        sorted(donor_components_dir.iterdir(), key=lambda item: item.name)
        if donor_components_dir.is_dir()
        else ()
    )
    for source_dir in component_sources:
        if not source_dir.is_dir() or source_dir.name in FRESH_FIRST_COMPONENT_DIR_SKIP:
            continue
        destination_dir = recipient_components_dir / source_dir.name
        _copy_path(source_dir, destination_dir)
        _record_changed_file(report, destination_dir)
        copied_component_dirs.append(f"{source_dir.name}/")

    copied_utility_dirs: list[str] = []
    for relative_dir in FRESH_FIRST_UTILITY_DIRS:
        source_dir = report.donor.path / "frontend" / "src" / relative_dir
        if not source_dir.is_dir():
            continue
        destination_dir = report.recipient.path / "frontend" / "src" / relative_dir
        _copy_path(source_dir, destination_dir)
        _record_changed_file(report, destination_dir)
        copied_utility_dirs.append(f"{relative_dir}/")

    _append_completed_step(
        report,
        step="copy-custom-components-and-utilities",
        detail=(
            "Copied donor component dirs "
            f"{', '.join(copied_component_dirs) or '(none)'} and utility dirs "
            f"{', '.join(copied_utility_dirs) or '(none)'}."
        ),
    )


def _execute_copy_selected_django_files(report: WebsiteMigrationReport) -> None:
    """Copy selected donor Django files into the recipient package.

    A copied donor file keeps the donor's own symbols; generated top-level
    symbols the current scaffold's wiring imports but the donor file lacks
    (for example the React shell view) are appended from the recipient's
    pre-copy file, with the imports they need, so the regenerated wiring keeps
    resolving after the donor copy. Donor package-root modules the recipient
    lacks are copied in too, except scaffold-managed names, so donor helpers
    referenced by carried apps and files come along.
    """
    if report.donor is None or report.recipient is None:
        raise ValueError("Donor and recipient snapshots are required before execution.")

    copied_files: list[str] = []
    merged_symbols: dict[str, list[str]] = {}
    for relative_path in FRESH_FIRST_DONOR_DJANGO_FILES:
        source_path = report.donor.package_dir / relative_path
        if not source_path.exists():
            continue
        destination_path = report.recipient.package_dir / relative_path
        generated_source = (
            destination_path.read_text() if destination_path.is_file() else None
        )
        _copy_path(source_path, destination_path)
        _record_changed_file(report, destination_path)
        copied_files.append(relative_path)
        if generated_source is None or relative_path in FRESH_FIRST_NO_SYMBOL_MERGE:
            continue
        preserved = append_missing_generated_symbols(destination_path, generated_source)
        if preserved:
            merged_symbols[relative_path] = preserved

    copied_modules: list[str] = []
    for source_path in sorted(
        report.donor.package_dir.glob("*.py"), key=lambda item: item.name
    ):
        if source_path.name in FRESH_FIRST_MANAGED_PACKAGE_ROOT_FILES:
            continue
        destination_path = report.recipient.package_dir / source_path.name
        if destination_path.exists():
            continue
        shutil.copy2(source_path, destination_path)
        _record_changed_file(report, destination_path)
        copied_modules.append(source_path.name)

    detail = f"Copied donor Django files: {', '.join(copied_files) or '(none)'}"
    if copied_modules:
        detail += ". Copied donor-only package modules: " + ", ".join(copied_modules)
    if merged_symbols:
        detail += ". Preserved current-scaffold symbols: " + "; ".join(
            f"{relative_path} ({', '.join(names)})"
            for relative_path, names in merged_symbols.items()
        )
    _append_completed_step(
        report,
        step="copy-selected-django-files",
        detail=detail,
    )


def _execute_rewrite_pre_facade_production_settings(
    report: WebsiteMigrationReport,
) -> None:
    """Rewrite a recognized pre-facade donor database selection onto the facade."""
    if report.donor is None or report.recipient is None:
        raise ValueError("Donor and recipient snapshots are required before execution.")

    donor_settings = report.donor.package_dir / "settings" / "production.py"
    rewrite = _plan_pre_facade_settings_rewrite(donor_settings)
    if rewrite is None:
        _append_completed_step(
            report,
            step="rewrite-pre-facade-production-settings",
            detail=(
                "Donor settings/production.py already selects its database through the "
                "QuickScale runtime settings facade; no rewrite was required."
            ),
        )
        return

    recipient_settings = report.recipient.package_dir / "settings" / "production.py"
    _write_rewritten_settings(recipient_settings, rewrite)
    _record_changed_file(report, recipient_settings)
    carried = ", ".join(rewrite.carried_settings) or "(none)"
    _append_completed_step(
        report,
        step="rewrite-pre-facade-production-settings",
        detail=(
            "Rewrote the donor's pre-facade database selection "
            f"(lines {rewrite.contract_lines[0]}-{rewrite.contract_lines[1]}) through the "
            f"QuickScale runtime settings facade in {recipient_settings}; carried donor "
            f"settings unchanged: {carried}."
        ),
    )


def _execute_copy_project_owned_apps(report: WebsiteMigrationReport) -> None:
    """Copy the donor's project-owned apps, carrying donor migrations byte for byte."""
    if report.donor is None or report.recipient is None:
        raise ValueError("Donor and recipient snapshots are required before execution.")

    for app_name in report.donor.project_apps:
        _copy_project_app(report.donor, report.recipient, app_name)
        _record_changed_file(report, report.recipient.path / app_name)

    inventory = "; ".join(_donor_migration_carry_inventory(report.donor)) or "(none)"
    _append_completed_step(
        report,
        step="copy-project-owned-apps",
        detail=(
            "Copied donor project-owned apps into the recipient: "
            f"{', '.join(report.donor.project_apps) or '(none)'}. "
            f"Donor migration carry: {inventory}."
        ),
    )


def _execute_register_and_mount_project_owned_apps(
    report: WebsiteMigrationReport,
) -> None:
    """Register copied apps in user-owned settings and mount their URLs."""
    registration_detail = _register_project_apps(report)
    mount_detail = _mount_project_app_urls(report)
    _append_completed_step(
        report,
        step="register-and-mount-project-owned-apps",
        detail=f"{registration_detail} {mount_detail}",
    )


def _execute_sync_missing_path_dependencies(report: WebsiteMigrationReport) -> None:
    """Add any missing donor path dependencies to the recipient pyproject.toml."""
    if report.recipient is None:
        raise ValueError("Recipient snapshot is unavailable.")

    missing_dependencies = _collect_missing_path_dependency_values(report)
    if not missing_dependencies:
        _append_completed_step(
            report,
            step="sync-missing-path-dependencies",
            detail="Recipient pyproject.toml already contained all donor path dependencies.",
        )
        return

    if _insert_missing_path_dependencies(
        report.recipient.pyproject_path, missing_dependencies
    ):
        _record_changed_file(report, report.recipient.pyproject_path)
        _refresh_recipient_snapshot(report)

    _append_completed_step(
        report,
        step="sync-missing-path-dependencies",
        detail=(
            "Added missing donor path dependencies to recipient pyproject.toml: "
            f"{', '.join(missing_dependencies.keys())}"
        ),
    )


def _execute_merge_frontend_dependencies(report: WebsiteMigrationReport) -> None:
    """Merge donor-only frontend dependencies into the recipient manifest."""
    if report.donor is None or report.recipient is None:
        raise ValueError("Donor and recipient snapshots are required before execution.")

    missing_dependencies = _collect_missing_frontend_dependencies(report)
    package_json_path = report.recipient.path / "frontend" / "package.json"
    if not any(missing_dependencies.values()):
        _append_completed_step(
            report,
            step="merge-frontend-dependencies",
            detail=(
                "Recipient frontend/package.json already declared every donor frontend "
                "dependency."
            ),
        )
        return

    _insert_frontend_dependencies(package_json_path, missing_dependencies)
    _record_changed_file(report, package_json_path)
    added_names = sorted(
        name for entries in missing_dependencies.values() for name in entries
    )
    conflicts = (
        report.frontend_dependency_merge.conflicts
        if report.frontend_dependency_merge is not None
        else []
    )
    _append_completed_step(
        report,
        step="merge-frontend-dependencies",
        detail=(
            f"Added donor frontend dependencies {', '.join(added_names)} to "
            f"frontend/package.json; reported version conflicts: "
            f"{'; '.join(conflicts) or '(none)'}."
        ),
    )


def _execute_preserve_managed_recipient_files(report: WebsiteMigrationReport) -> None:
    """Record the protected recipient-managed file boundary."""
    if report.recipient is None:
        raise ValueError("Recipient snapshot is unavailable.")

    protected_paths = ", ".join(
        str(path) for path in _protected_recipient_paths(report.recipient)
    )
    _append_completed_step(
        report,
        step="preserve-managed-recipient-files",
        detail=f"Preserved recipient-managed files without donor overwrite: {protected_paths}",
    )


def _execute_write_handoff_prompt(report: WebsiteMigrationReport) -> None:
    """Write the report-derived handoff prompt into the recipient."""
    if report.recipient is None:
        raise ValueError("Recipient snapshot is unavailable.")

    report.pending_manual_actions = _build_pending_manual_actions(report)
    prompt_path = write_handoff_prompt(report)
    _record_changed_file(report, prompt_path)
    _append_completed_step(
        report,
        step="write-handoff-prompt",
        detail=(
            f"Wrote {HANDOFF_PROMPT_FILENAME} into the recipient with "
            f"{len(report.pending_manual_actions)} remaining manual actions."
        ),
    )


def _execute_fresh_first(
    report: WebsiteMigrationReport, *, lock_fd: int | None = None
) -> WebsiteMigrationReport:
    """Execute the deterministic fresh-first workflow on the recipient."""
    step_handlers: list[tuple[str, Any]] = [
        ("identity-reconciliation", _execute_identity_reconciliation),
        ("copy-custom-router-and-pages", _execute_copy_custom_router_and_pages),
        (
            "copy-custom-components-and-utilities",
            _execute_copy_custom_components_and_utilities,
        ),
        ("copy-selected-django-files", _execute_copy_selected_django_files),
        (
            "rewrite-pre-facade-production-settings",
            _execute_rewrite_pre_facade_production_settings,
        ),
        ("copy-project-owned-apps", _execute_copy_project_owned_apps),
        (
            "register-and-mount-project-owned-apps",
            _execute_register_and_mount_project_owned_apps,
        ),
        ("sync-missing-path-dependencies", _execute_sync_missing_path_dependencies),
        ("merge-frontend-dependencies", _execute_merge_frontend_dependencies),
        ("port-donor-design", _execute_port_donor_design),
        ("preserve-managed-recipient-files", _execute_preserve_managed_recipient_files),
        (
            "run-verification-stack",
            lambda step_report: _execute_verification_stack(
                step_report, lock_fd=lock_fd
            ),
        ),
        ("write-handoff-prompt", _execute_write_handoff_prompt),
    ]

    report.phase = "fresh-first-executed"
    for index, (step_name, handler) in enumerate(step_handlers):
        try:
            handler(report)
        except Exception as exc:
            report.phase = "fresh-first-partial"
            report.status = "blocked"
            _append_blocker(report, f"{step_name} failed: {exc}")
            for remaining_step_name, _ in step_handlers[index + 1 :]:
                _append_skipped_step(
                    report,
                    step=remaining_step_name,
                    detail=f"Skipped after blocker in {step_name}: {exc}",
                )
            _append_skipped_step(
                report,
                step="replace-production-repository-and-deploy",
                detail=MANUAL_HANDOFF_REASON,
            )
            return report

    _append_completed_step(
        report,
        step="finish-fresh-first-run",
        detail="Fresh-first completed through deterministic file mutation and local verification.",
    )
    _append_skipped_step(
        report,
        step="run-local-smoke-tests",
        detail=MANUAL_HANDOFF_REASON,
    )
    _append_skipped_step(
        report,
        step="replace-production-repository-and-deploy",
        detail=MANUAL_HANDOFF_REASON,
    )
    report.status = "ready"
    return report


def _run_website_migration_iterate(
    inputs: WebsiteMigrationInput,
    *,
    lock_fd: int | None = None,
) -> WebsiteMigrationReport:
    """Regenerate the throwaway recipient, then run the fresh-first workflow."""
    report = _plan_website_migration_iterate(inputs, execution_intent="run")
    if report.blockers or inputs.dry_run:
        report.pending_manual_actions = _build_pending_manual_actions(report)
        return report

    if inputs.existing_recipient:
        _append_skipped_step(
            report, step="regenerate-recipient", detail=EXISTING_RECIPIENT_REASON
        )
        report = _prepare_website_migration_report(
            inputs, execution_intent="run", report=report
        )
        if report.blockers:
            return report
        if not _existing_recipient_clean_tree_check(report):
            report.status = "blocked"
            report.pending_manual_actions = _build_pending_manual_actions(report)
            return report
        report = _execute_fresh_first(report, lock_fd=lock_fd)
        report.pending_manual_actions = _build_pending_manual_actions(report)
        return report

    try:
        _execute_regenerate_recipient(report, inputs, lock_fd=lock_fd)
    except Exception as exc:
        report.phase = "iterate-regeneration-failed"
        report.status = "blocked"
        _append_blocker(report, f"regenerate-recipient failed: {exc}")
        report.pending_manual_actions = _build_pending_manual_actions(report)
        return report

    report = _prepare_website_migration_report(
        inputs, execution_intent="run", report=report
    )
    if report.blockers:
        return report

    report = _execute_fresh_first(report, lock_fd=lock_fd)
    report.pending_manual_actions = _build_pending_manual_actions(report)
    return report


def _run_website_migration_without_lock(
    inputs: WebsiteMigrationInput,
) -> WebsiteMigrationReport:
    """Run a read-only planning pass without creating the admission lock."""
    if inputs.dry_run and inputs.report_path is not None:
        # A dry run never takes the admission lock, so its journal-dependent
        # report reservation is checked here; the mutating path re-checks it
        # under the lock instead.
        _destination, failure = _admit_journal_dependent_report_path(inputs)
        if failure is not None:
            return failure
    if inputs.mode == "iterate":
        return _run_website_migration_iterate(inputs)
    report = _prepare_website_migration_report(inputs, execution_intent="run")
    report.pending_manual_actions = _build_pending_manual_actions(report)
    return report


def _run_website_migration_locked(
    inputs: WebsiteMigrationInput,
    *,
    lock_fd: int | None = None,
) -> WebsiteMigrationReport:
    """Run the mutating workflow under the recipient admission lock."""
    if inputs.mode == "iterate":
        return _run_website_migration_iterate(inputs, lock_fd=lock_fd)

    report = _prepare_website_migration_report(inputs, execution_intent="run")
    if report.blockers:
        report.pending_manual_actions = _build_pending_manual_actions(report)
        return report

    report = _execute_fresh_first(report, lock_fd=lock_fd)
    report.pending_manual_actions = _build_pending_manual_actions(report)
    return report


def _preflight_shared_paths(
    inputs: WebsiteMigrationInput,
) -> WebsiteMigrationReport | None:
    """Refuse invalid or overlapping donor/recipient roots before the lock."""
    report = _make_report(inputs, phase="admission")
    donor_ok = _validate_project_root(report, label="DONOR", path=inputs.donor)
    recipient_ok = _validate_project_root(
        report, label="RECIPIENT", path=inputs.recipient
    )
    if donor_ok and recipient_ok:
        _validate_distinct_paths(report, inputs.donor, inputs.recipient)
    if not report.blockers:
        return None
    report.pending_manual_actions = _build_pending_manual_actions(report)
    return report


def run_website_migration(inputs: WebsiteMigrationInput) -> WebsiteMigrationReport:
    """Run the requested website migration workflow.

    The report destination is admitted before any mutation and recorded on
    the report; invalid iterate paths refuse before the admission lock, and
    the same checks run again under the lock.
    """
    try:
        admitted_report_path = _validate_report_path(inputs, include_journal=False)
    except (ReportPathOperationalError, OSError) as exc:
        return _report_path_failure(inputs, exc)
    if inputs.mode == "iterate" and not inputs.dry_run:
        preflight = _preflight_iterate_paths(inputs)
        if preflight is not None:
            preflight.admitted_report_path = (
                None if admitted_report_path is None else str(admitted_report_path)
            )
            preflight.pending_manual_actions = _build_pending_manual_actions(preflight)
            return preflight
    elif not inputs.dry_run:
        shared_preflight = _preflight_shared_paths(inputs)
        if shared_preflight is not None:
            shared_preflight.admitted_report_path = (
                None if admitted_report_path is None else str(admitted_report_path)
            )
            return shared_preflight
    if inputs.manual_continuation:
        report = run_manual_continuation(inputs, admitted_report_path)
    elif not inputs.recipient.parent.is_dir():
        # The admission lock lives beside the recipient. A missing or invalid
        # parent is a preflight blocker, so render it through the structured
        # report instead of failing while opening the lock.
        report = _run_website_migration_without_lock(inputs)
    else:
        report = _run_website_migration_admitted(inputs, admitted_report_path)
    if not any(
        check.name == "report-path" and check.status == "failed"
        for check in report.preflight_checks
    ):
        report.admitted_report_path = (
            None if admitted_report_path is None else str(admitted_report_path)
        )
    return report


def _run_website_migration_admitted(
    inputs: WebsiteMigrationInput,
    admitted_report_path: Path | None,
) -> WebsiteMigrationReport:
    """Run the workflow after the report destination has been admitted."""
    if inputs.dry_run:
        return _run_website_migration_without_lock(inputs)
    try:
        with _promotion_lock(inputs.recipient) as lock_fd:
            # Re-check the journal-dependent reservation under the lock so the
            # answer is bound to the state the mutation will observe.
            locked_destination, failure = _admit_journal_dependent_report_path(inputs)
            if failure is not None:
                return failure
            if (
                inputs.report_path is not None
                and locked_destination != admitted_report_path
            ):
                raise ValueError(
                    "REPORT_PATH changed after admission: "
                    f"admitted {admitted_report_path}, now {locked_destination}"
                )
            return _run_website_migration_locked(inputs, lock_fd=lock_fd)
    except PromotionLockError as exc:
        report = _make_report(inputs, phase="admission")
        detail = str(exc)
        _append_check(report, name="promotion-lock", status="failed", detail=detail)
        _append_blocker(report, detail)
        report.pending_manual_actions = _build_pending_manual_actions(report)
        return report
