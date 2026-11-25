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
from .planning import (
    _build_pending_manual_actions,
    _fresh_first_actions,
    _prepare_website_migration_report,
)
from .package_json_editing import (
    _collect_missing_frontend_dependencies,
    _insert_frontend_dependencies,
)
from .preflight import (
    _protected_recipient_paths,
)
from .project_apps import (
    _copy_project_app,
    _mount_project_app_urls,
    _register_project_apps,
)
from .settings_facade import (
    _plan_pre_facade_settings_rewrite,
    _write_rewritten_settings,
)
from .promotion_filesystem import _PUBLISHED_MARKER, _RETAINED_MARKER
from .recipient_promotion import (
    PromotionContentionError,
    _iterate_promotion_journal,
    _iterate_promotion_lock,
    _iterate_retained_dir,
    _iterate_stage_dir,
    _promotion_lock,
)
from .regeneration import (
    _execute_regenerate_recipient,
    _plan_website_migration_iterate,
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
from quickscale_core.utils.git_errors import GitError
from quickscale_core.utils.git_repo import (
    has_git_repository,
    is_working_directory_clean,
)
from typing import Any
from .execution_verification import (
    _append_verification_result as _append_verification_result,
    _build_verification_subprocess_context as _build_verification_subprocess_context,
    _execute_verification_stack as _execute_verification_stack,
    _run_verification_command as _run_verification_command,
    _verification_command_specs as _verification_command_specs,
)


def _copy_path(source: Path, destination: Path) -> None:
    _remove_path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, destination)
        return
    shutil.copy2(source, destination)


def _existing_recipient_clean_tree_check(report: WebsiteMigrationReport) -> bool:
    """Refuse an in-place run when tracked recipient files are uncommitted.

    ``--existing-recipient`` preserves the baseline ``.git`` so the migration
    lands as a reviewable diff.  A tracked working tree with uncommitted
    changes cannot keep that promise, so the run blocks before any mutation.
    Untracked, non-ignored files are allowed: they are not part of the
    baseline the migration is layered on.
    """
    if report.recipient is None:
        raise ValueError("Recipient snapshot is unavailable.")

    recipient_path = report.recipient.path
    try:
        in_git_repository = has_git_repository(recipient_path)
    except GitError as exc:
        detail = (
            "Could not verify whether the existing RECIPIENT is a git "
            f"repository: {exc}. Install git or repair the repository before "
            "using --existing-recipient."
        )
        _append_check(
            report,
            name="existing-recipient-clean-tree",
            status="failed",
            detail=detail,
        )
        _append_blocker(report, detail)
        return False

    if not in_git_repository:
        _append_check(
            report,
            name="existing-recipient-clean-tree",
            status="passed",
            detail=(
                "Recipient is not a git repository; there is no tracked "
                "baseline to protect."
            ),
        )
        return True

    try:
        clean = is_working_directory_clean(
            recipient_path,
            include_untracked=False,
        )
    except GitError as exc:
        detail = (
            "Could not verify the existing RECIPIENT tracked working tree: "
            f"{exc}. Commit or discard tracked changes and retry."
        )
        _append_check(
            report,
            name="existing-recipient-clean-tree",
            status="failed",
            detail=detail,
        )
        _append_blocker(report, detail)
        return False

    if clean:
        _append_check(
            report,
            name="existing-recipient-clean-tree",
            status="passed",
            detail="Recipient tracked working tree is clean.",
        )
        return True

    detail = (
        "Existing RECIPIENT has uncommitted tracked changes. Commit or discard "
        "them before running with --existing-recipient so the migration stays a "
        "reviewable diff on the baseline commit."
    )
    _append_check(
        report,
        name="existing-recipient-clean-tree",
        status="failed",
        detail=detail,
    )
    _append_blocker(report, detail)
    return False


def _refresh_recipient_snapshot(report: WebsiteMigrationReport) -> ProjectSnapshot:
    """Reload the recipient snapshot after a mutation step."""
    if report.recipient is None:
        raise ValueError("Recipient snapshot is unavailable.")
    refreshed = _load_project_snapshot(report.recipient.path)
    report.recipient = refreshed
    if report.donor is not None and report.path_dependency_diff is not None:
        report.planned_actions = _fresh_first_actions(
            report.donor,
            refreshed,
            identity_reconciliation_required=report.identity_reconciliation_required,
            path_dependency_diff=report.path_dependency_diff,
            project_apps=report.donor.project_apps,
            frontend_dependency_merge=report.frontend_dependency_merge,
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
    state_lock = AdvisoryLock(
        recipient_snapshot.path,
        operation="website-migration-identity-reconciliation",
    )
    with state_lock:
        plan = _build_identity_reconciliation_plan(report)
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
    """Copy donor-only SPA pages into the recipient when the donor carries them.

    The templates-first starter has no SPA router or page directory, so a
    donor generated from the current theme has nothing to copy.  A legacy
    donor that still carries the retired shell keeps its custom pages until
    the site migration moves them onto Django templates.
    """
    if report.donor is None or report.recipient is None:
        raise ValueError("Donor and recipient snapshots are required before execution.")

    copied_app = False
    if FRESH_FIRST_REPLACED_ROOT_FILES:
        app_relative_path = FRESH_FIRST_REPLACED_ROOT_FILES[0]
        donor_app = report.donor.path / app_relative_path
        if donor_app.is_file():
            recipient_app = report.recipient.path / app_relative_path
            shutil.copy2(donor_app, recipient_app)
            _record_changed_file(report, recipient_app)
            copied_app = True

    copied_pages: list[str] = []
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
                if source_path.name in recipient_names:
                    continue
                destination_path = recipient_pages_dir / source_path.name
                _copy_path(source_path, destination_path)
                _record_changed_file(report, destination_path)
                copied_pages.append(source_path.name)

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
    """Copy the donor's project-owned apps without their migration history."""
    if report.donor is None or report.recipient is None:
        raise ValueError("Donor and recipient snapshots are required before execution.")

    for app_name in report.donor.project_apps:
        _copy_project_app(report.donor, report.recipient, app_name)
        _record_changed_file(report, report.recipient.path / app_name)

    _append_completed_step(
        report,
        step="copy-project-owned-apps",
        detail=(
            "Copied donor project-owned apps without migrations: "
            f"{', '.join(report.donor.project_apps) or '(none)'}"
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


def _execute_fresh_first(report: WebsiteMigrationReport) -> WebsiteMigrationReport:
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
        ("run-verification-stack", _execute_verification_stack),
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
            return report
        report = _execute_fresh_first(report)
        report.pending_manual_actions = _build_pending_manual_actions(report)
        return report

    try:
        _execute_regenerate_recipient(report, inputs)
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

    report = _execute_fresh_first(report)
    report.pending_manual_actions = _build_pending_manual_actions(report)
    return report


def _reserved_promotion_paths(
    recipient: Path,
) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
    """Return the reserved promotion files and directories for every spelling."""
    files: list[Path] = []
    directories: list[Path] = []
    for candidate in (recipient, recipient.resolve()):
        directories.extend(
            [_iterate_stage_dir(candidate), _iterate_retained_dir(candidate)]
        )
        files.extend(
            [
                _iterate_promotion_journal(candidate),
                _iterate_promotion_lock(candidate),
                candidate / _PUBLISHED_MARKER,
                _iterate_retained_dir(candidate) / _RETAINED_MARKER,
            ]
        )
    return tuple(dict.fromkeys(files)), tuple(dict.fromkeys(directories))


def _validate_report_path(inputs: WebsiteMigrationInput) -> None:
    """Reserve the promotion paths and reject a lock inside the donor."""
    reserved_files, reserved_dirs = _reserved_promotion_paths(inputs.recipient)
    if not inputs.dry_run:
        donor = inputs.donor.resolve()
        for reserved in (*reserved_files, *reserved_dirs):
            if reserved.resolve().is_relative_to(donor):
                raise ValueError(
                    "The promotion paths must be outside the DONOR: "
                    f"{reserved} is inside {donor}"
                )
    if inputs.report_path is None:
        return
    resolved = inputs.report_path.resolve()
    if any(
        resolved == directory.resolve() or resolved.is_relative_to(directory.resolve())
        for directory in reserved_dirs
    ):
        raise ValueError(
            "REPORT_PATH must not name a promotion staging or retained directory: "
            f"{inputs.report_path}"
        )
    for reserved in reserved_files:
        reserved_path = reserved.resolve()
        if resolved == reserved_path:
            raise ValueError(
                f"REPORT_PATH must not name a reserved promotion path: {inputs.report_path}"
            )
        if resolved.exists() and reserved_path.exists():
            try:
                if resolved.samefile(reserved_path):
                    raise ValueError(
                        "REPORT_PATH must not refer to the same file as a reserved "
                        f"promotion path: {inputs.report_path}"
                    )
            except OSError as exc:
                raise ValueError(
                    f"Could not verify the report path against {reserved_path}: {exc}"
                ) from exc


def _run_website_migration_without_lock(
    inputs: WebsiteMigrationInput,
) -> WebsiteMigrationReport:
    """Run a read-only planning pass without creating the admission lock."""
    if inputs.mode == "iterate":
        return _run_website_migration_iterate(inputs)
    report = _prepare_website_migration_report(inputs, execution_intent="run")
    report.pending_manual_actions = _build_pending_manual_actions(report)
    return report


def _run_website_migration_locked(
    inputs: WebsiteMigrationInput,
) -> WebsiteMigrationReport:
    """Run the mutating workflow under the recipient admission lock."""
    if inputs.mode == "iterate":
        return _run_website_migration_iterate(inputs)

    report = _prepare_website_migration_report(inputs, execution_intent="run")
    if report.blockers:
        report.pending_manual_actions = _build_pending_manual_actions(report)
        return report

    report = _execute_fresh_first(report)
    report.pending_manual_actions = _build_pending_manual_actions(report)
    return report


def run_website_migration(inputs: WebsiteMigrationInput) -> WebsiteMigrationReport:
    """Run the requested website migration workflow."""
    _validate_report_path(inputs)
    if inputs.dry_run:
        return _run_website_migration_without_lock(inputs)
    try:
        with _promotion_lock(inputs.recipient):
            return _run_website_migration_locked(inputs)
    except PromotionContentionError as exc:
        report = _make_report(inputs, phase="admission-refused")
        detail = f"Promotion admission refused: {exc}"
        _append_blocker(report, detail)
        report.pending_manual_actions = _build_pending_manual_actions(report)
        return report
