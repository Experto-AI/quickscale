"""Website migration report planning and planned-action assembly."""

from .classification import _classify_donor_files
from .compatibility import (
    _validate_legacy_env_names,
    _validate_package_owned_env_reads,
    _validate_runtime_compatibility,
)
from .constants import (
    DESIGN_LAYER_RELATIVE_DIR,
    DRY_RUN_REASON,
    FRESH_FIRST_DONOR_DJANGO_FILES,
    FRESH_FIRST_UTILITY_DIRS,
    PHASE_BOUNDARY_REASON,
)
from .deployment_contract import _deployment_contract_action
from .design_layer import (
    _design_port_sources,
    _validate_design_port_targets,
)
from .identity import _validate_identity_reconciliation
from .model import (
    WebsiteMigrationInput,
    WebsiteMigrationReport,
    DiffSummary,
    FrontendDependencyMerge,
    PendingManualAction,
    PlannedAction,
    ProjectSnapshot,
    VerificationCommandResult,
    _append_completed_step,
    _append_parse_arguments_step,
    _append_skipped_step,
    _make_report,
)
from .package_json_editing import (
    _validate_fresh_first_frontend_dependency_targets,
)
from .project_apps import (
    _donor_migration_carry_inventory,
    _validate_project_app_targets,
)
from .report_actions import (
    _cleanup_actions,
    _manual_continuation_pending_actions,
    _manual_continuation_actions,
    _module_divergence_action,
    _resume_from_report_action,
)
from .settings_facade import _plan_pre_facade_settings_rewrite
from .preflight import (
    _blocked_due_to_missing_snapshots,
    _fresh_first_identity_targets,
    _protected_recipient_paths,
    _render_verification_commands,
    _validate_distinct_paths,
    _validate_fresh_first_snapshot_paths,
    _validate_project_root,
    _validate_required_paths,
    _validate_theme_preflight_checks,
)
from .regeneration import _plan_website_migration_iterate
from .snapshots import _compute_diff, _load_project_snapshot, _record_snapshot_load
from .toml_editing import _validate_fresh_first_path_dependency_targets
from ..handoff_prompt import HANDOFF_PROMPT_FILENAME
from pathlib import Path
from typing import Literal
import re


def _fresh_first_actions(
    donor: ProjectSnapshot,
    recipient: ProjectSnapshot,
    *,
    identity_reconciliation_required: bool,
    path_dependency_diff: DiffSummary,
    project_apps: tuple[str, ...] = (),
    frontend_dependency_merge: FrontendDependencyMerge | None = None,
) -> list[PlannedAction]:
    """Build the fresh-first planned action list."""
    actions: list[PlannedAction] = [
        PlannedAction(
            step="identity-reconciliation",
            description=(
                "Reconcile the fresh scaffold identity to the donor identity before any copy steps "
                "when slug or package values differ."
                if identity_reconciliation_required
                else "Recipient identity already matches the donor identity; this step is a no-op."
            ),
            targets=[str(path) for path in _fresh_first_identity_targets(recipient)],
        ),
        PlannedAction(
            step="copy-custom-router-and-pages",
            description=(
                "Copy App.tsx and donor-only custom pages into the fresh scaffold while preserving "
                "recipient scaffold-owned pages."
            ),
            targets=[
                str(donor.path / "frontend" / "src" / "App.tsx"),
                str(recipient.path / "frontend" / "src" / "App.tsx"),
                str(donor.path / "frontend" / "src" / "pages"),
                str(recipient.path / "frontend" / "src" / "pages"),
            ],
        ),
        PlannedAction(
            step="copy-custom-components-and-utilities",
            description=(
                "Copy donor custom component directories except ui/ and transplant custom frontend "
                "utility directories such as assets, data, types, and stores."
            ),
            targets=[
                str(donor.path / "frontend" / "src" / "components"),
                str(recipient.path / "frontend" / "src" / "components"),
                *[
                    str(recipient.path / "frontend" / "src" / relative_dir)
                    for relative_dir in FRESH_FIRST_UTILITY_DIRS
                ],
            ],
        ),
        PlannedAction(
            step="copy-selected-django-files",
            description=(
                "Copy donor hand-written Django files into the recipient package while preserving "
                "recipient-managed wiring files, preserving current-scaffold symbols the donor "
                "files lack, and adopting donor-only package-root modules."
            ),
            targets=[
                *[
                    str(donor.package_dir / relative_path)
                    for relative_path in FRESH_FIRST_DONOR_DJANGO_FILES
                ],
                *[str(path) for path in _protected_recipient_paths(recipient)],
            ],
        ),
    ]
    donor_production_settings = donor.package_dir / "settings" / "production.py"
    pre_facade_rewrite = _plan_pre_facade_settings_rewrite(donor_production_settings)
    if pre_facade_rewrite is not None:
        actions.append(
            PlannedAction(
                step="rewrite-pre-facade-production-settings",
                description=(
                    "Rewrite the donor's pre-facade database-selection contract onto the "
                    "versioned QuickScale runtime settings facade and its local-media read "
                    "onto the package helper in the recipient while carrying the remaining "
                    "donor production source unchanged and reporting the carried set."
                ),
                targets=[
                    str(donor_production_settings),
                    str(recipient.package_dir / "settings" / "production.py"),
                ],
                commands=[
                    "Carried donor settings: "
                    + (", ".join(pre_facade_rewrite.carried_settings) or "(none)")
                ],
            )
        )
    if project_apps:
        carry_commands = [
            f"Donor migration carry: {line}"
            for line in _donor_migration_carry_inventory(donor)
        ]
        actions.append(
            PlannedAction(
                step="copy-project-owned-apps",
                description=(
                    "Copy the donor's project-owned Django apps into the recipient; apps "
                    "with donor migrations carry those files byte for byte and "
                    "makemigrations adds only a delta migration for model changes "
                    "before migrate runs, while apps without donor migrations keep "
                    "recipient-local regeneration."
                ),
                targets=[
                    *[str(donor.path / app_name) for app_name in project_apps],
                    *[str(recipient.path / app_name) for app_name in project_apps],
                ],
                commands=carry_commands,
            )
        )
        actions.append(
            PlannedAction(
                step="register-and-mount-project-owned-apps",
                description=(
                    "Register each copied app in the recipient's user-owned settings/base.py "
                    "INSTALLED_APPS and mount its urls.py in the recipient's user-owned urls.py."
                ),
                targets=[
                    str(recipient.package_dir / "settings" / "base.py"),
                    str(recipient.package_dir / "urls.py"),
                ],
            )
        )
    actions.append(
        PlannedAction(
            step="sync-missing-path-dependencies",
            description=(
                "Add only the donor path dependencies missing from the fresh scaffold pyproject.toml; "
                "keep the recipient's fresher non-path dependency set."
            ),
            targets=[str(recipient.pyproject_path)],
            commands=[
                f"Missing path dependencies to add: {', '.join(path_dependency_diff.donor_only) or '(none)'}"
            ],
        )
    )
    if frontend_dependency_merge is not None and (
        frontend_dependency_merge.donor_only or frontend_dependency_merge.conflicts
    ):
        merge_commands = [
            "Frontend dependencies to add: "
            f"{', '.join(frontend_dependency_merge.donor_only) or '(none)'}"
        ]
        merge_commands.extend(
            f"Frontend version conflict (recipient version kept): {conflict}"
            for conflict in frontend_dependency_merge.conflicts
        )
        actions.append(
            PlannedAction(
                step="merge-frontend-dependencies",
                description=(
                    "Add the donor-only frontend dependencies to the recipient's "
                    "frontend/package.json, keep the recipient's version on a version "
                    "conflict, and report every conflict."
                ),
                targets=[str(recipient.path / "frontend" / "package.json")],
                commands=merge_commands,
            )
        )
    design_sources = _design_port_sources(donor.path)
    actions.append(
        PlannedAction(
            step="port-donor-design",
            description=(
                "Copy the donor's design into the recipient's never-overwritten "
                f"{DESIGN_LAYER_RELATIVE_DIR}/ layer: every donor design-layer file when "
                "the donor has one, otherwise the legacy frontend/src/index.css and "
                "frontend/tailwind.config.js design sources."
            ),
            targets=[
                str(recipient.path / DESIGN_LAYER_RELATIVE_DIR),
                *[str(source) for source, _ in design_sources],
            ],
        )
    )
    actions.extend(
        [
            PlannedAction(
                step="preserve-managed-recipient-files",
                description=(
                    "Keep the fresh scaffold's managed backend/runtime files in place during fresh-first."
                ),
                targets=[str(path) for path in _protected_recipient_paths(recipient)],
            ),
            PlannedAction(
                step="start-recipient-services",
                description=(
                    "Start the recipient's database service under a unique run-owned "
                    "Docker Compose project with a reserved loopback port before the "
                    "database-backed verification command. Startup replays the frozen "
                    "model resolved from Compose, so later file or dotenv edits cannot "
                    "change the resource set. The production backend image is not built "
                    "because its frontend stage compiles the pre-port frontend sources "
                    "the manual port owns, and the migration runs in the recipient's own "
                    "Poetry environment against the Compose database."
                ),
                commands=[
                    "docker compose --project-name <run-owned verification project> -f - up -d db",
                    "<resolved Compose model from docker compose config on stdin>",
                ],
                targets=[str(recipient.path)],
            ),
            PlannedAction(
                step="run-verification-stack",
                description="Run the shared verification subprocess stack in the recipient working tree.",
                commands=_render_verification_commands(recipient.path, donor=donor),
                targets=[str(recipient.path)],
            ),
            PlannedAction(
                step="stop-recipient-services",
                description=(
                    "Stop the run-owned Docker Compose project from its resolved model "
                    "and remove only volumes whose Compose labels prove that project "
                    "created them, plus an image-declared volume the run-owned database "
                    "container mounted outside that model, after the verification stack, "
                    "even when a verification command fails. Keep the run marker and "
                    "report the leftover resources when a run-owned network or volume "
                    "remains."
                ),
                commands=[
                    "docker compose --project-name <run-owned verification project> -f - down",
                    "docker volume rm <volumes whose project and logical labels match the resolved model, or whose exact names the run-owned db container mounted outside it>",
                ],
                targets=[str(recipient.path)],
            ),
            PlannedAction(
                step="write-handoff-prompt",
                description=(
                    "Write MIGRATION_PROMPT.md into the recipient from the run report so a coding "
                    "assistant can complete the remaining work."
                ),
                targets=[str(recipient.path / HANDOFF_PROMPT_FILENAME)],
            ),
            PlannedAction(
                step="manual-handoff",
                description=(
                    "After local verification succeeds, keep smoke testing, repo replacement, PR/merge, "
                    "deploy, env vars, and rollback as explicit operator steps."
                ),
                requires_review=True,
                targets=[str(recipient.path)],
            ),
        ]
    )
    return actions


def _pre_port_action_name(command: str) -> str:
    """Return a stable action name for a recorded pre-port command failure."""
    slug = re.sub(r"[^a-z0-9]+", "-", command.lower()).strip("-")
    return f"resolve-pre-port-surface-{slug}"


def _pre_port_action_paths(report: WebsiteMigrationReport, cwd: str) -> list[str]:
    """Return the recipient-relative working directory for a failed command."""
    if report.recipient is None:
        return ["."]
    try:
        relative = Path(cwd).relative_to(report.recipient.path)
    except ValueError:
        return ["."]
    return [relative.as_posix() or "."]


def _pre_port_failure_excerpt(result: VerificationCommandResult) -> str:
    """Return a bounded one-line diagnostic excerpt for a recorded failure."""
    output = " ".join((result.stderr.strip() or result.stdout.strip()).split())
    return output[-300:] if len(output) > 300 else output


def _build_pending_manual_actions(
    report: WebsiteMigrationReport,
) -> list[PendingManualAction]:
    """Build pending manual actions based on the current report state."""
    actions: list[PendingManualAction] = []
    cleanup_actions = _cleanup_actions(report)
    module_paths = (
        [f"modules/{module}" for module in report.recipient.modules]
        if report.recipient is not None
        else []
    )

    if report.blockers:
        actions.append(
            PendingManualAction(
                action="clear-blockers-and-rerun",
                detail=(
                    "Resolve the reported blockers listed in this report and "
                    "preserve the evidence they name; any rerun follows the "
                    "classification this report proves."
                ),
                rule=(
                    "Blockers refuse before further mutation; a blocker raised after "
                    "recorded writes names them in changed_files and verification "
                    "results — preserve that evidence. A rerun never contradicts "
                    "this report's classification-specific actions: a published or "
                    "unclear promotion tree is preserved and escalated without "
                    "regenerating iterate, an in-place interruption whose bare "
                    "retry refuses at the clean-tree guard resumes only through "
                    "the lock-held manual continuation so completeness is proved "
                    "before verification, and a same-command retry runs only when "
                    "its admission guard passes on retry."
                ),
            )
        )
        if report.mode == "iterate" and report.phase == "iterate-regeneration-failed":
            actions.append(
                PendingManualAction(
                    action="rerun-to-recover-promotion",
                    detail=(
                        "Classify the promotion journal first. Rerun the same iterate command "
                        "only when classification proves the previous-identity + staged-intact "
                        "shape; a published or unclear tree must be preserved and escalated, "
                        "never regenerated."
                    ),
                    paths=["."],
                    rule=(
                        "Journal recovery owns the staging, run, retained and journal paths; do "
                        "not delete or edit them before classifying. Published or unclear "
                        "state: stop and escalate — never rerun iterate."
                    ),
                )
            )
        elif report.changed_files:
            actions.append(_resume_from_report_action(report))
        actions.extend(cleanup_actions)
        return actions

    if report.phase in {
        "planning-only",
        "dry-run",
        "fresh-first-execution-pending",
    }:
        if report.manual_continuation:
            actions.extend(_manual_continuation_pending_actions())
            return actions
        actions.extend(
            [
                PendingManualAction(
                    action="review-fresh-first-plan",
                    detail="Review the planned fresh-first copy order and protected-file boundaries.",
                    paths=["."],
                    rule=(
                        "Protected recipient-managed files are never overwritten by donor "
                        "content; the planned action list is the binding copy boundary."
                    ),
                ),
                PendingManualAction(
                    action="run-fresh-first-without-dry-run",
                    detail="Rerun the maintainer workflow without --dry-run to mutate the throwaway recipient and execute local verification.",
                    paths=["."],
                    rule=(
                        "A dry run mutates nothing and executes no verification; only a run "
                        "that completes its verification stack writes the handoff prompt."
                    ),
                ),
            ]
        )
        return actions

    for result in report.verification_results:
        if result.status != "failed" or not result.pre_port_surface:
            continue
        detail = (
            f"Complete the manual port for `{result.command}` and re-run it; the "
            f"command failed with exit code {result.return_code} on a pre-port "
            "surface the migration prompt assigns to the manual port."
        )
        excerpt = _pre_port_failure_excerpt(result)
        if excerpt:
            detail += f" Captured output tail: {excerpt}"
        actions.append(
            PendingManualAction(
                action=_pre_port_action_name(result.command),
                detail=detail,
                paths=_pre_port_action_paths(report, result.cwd),
                rule=(
                    "Pre-port build and test surfaces are recorded instead of blocking: "
                    "reconcile the donor's divergent frontend sources and pre-port tests "
                    "in the recipient, then re-run the command."
                ),
            )
        )

    actions.extend(cleanup_actions)

    module_divergence_action = _module_divergence_action(
        report.donor_file_classification
    )
    if module_divergence_action is not None:
        actions.append(module_divergence_action)

    deployment_contract_action = _deployment_contract_action(report)
    if deployment_contract_action is not None:
        actions.append(deployment_contract_action)

    actions.extend(
        [
            PendingManualAction(
                action="run-local-smoke-checks",
                detail="Start the verified recipient, confirm the home page, admin, custom routes, and any installed public module pages.",
                paths=["."],
                rule=(
                    "Smoke-check every surface the live site serves before replacing any "
                    "repository."
                ),
            ),
            PendingManualAction(
                action="replace-existing-repository",
                detail="Copy the verified recipient into the real beta-site repository while excluding .git, media, .env, and poetry.lock.",
                paths=["."],
                rule=(
                    "Never copy `.git`, `media/`, `.env`, or `poetry.lock` between the donor "
                    "and the real repository."
                ),
            ),
            PendingManualAction(
                action="create-pr-and-merge",
                detail="Commit in the real repository, open a PR, review the diff, prove the intended project/environment/service IDs first, capture the service's recovery baseline (see deploy-and-verify), disable the service's auto-deploy, and merge after approval.",
                paths=["."],
                rule=(
                    "Merge exactly the reviewed and verified recipient with the service "
                    "auto-deploy disabled; a merge must not trigger the first migrated "
                    "deployment."
                ),
            ),
            PendingManualAction(
                action="set-module-env-vars",
                detail="Configure any required Railway environment variables for newly adopted modules without storing secret values in the report. For each environment, prove the intended target first (the deploy-and-verify proof below). Before the first write, capture the same-target recovery record (settings readback fields, per-variable digests never values, volume mounts, source/path states, trigger state, generated-domain state), prove every value to be overwritten exactly restorable from a secured source, and stop on any unexpected or unproved inventory entry — the first record per target is the immutable rollback baseline; reuse that record when it already stands for the target. Then pin each write to the proved project, environment and service IDs, with --skip-deploys on every write so preparatory writes cannot deploy before the gated deployment. Stop before any variable removal: Railway 5.78 `variable delete` accepts no --skip-deploys and triggers a deployment of the service, so do not remove variables in this preparatory step — perform removal only as a separately gated operator action once that triggered deployment is safe.",
                paths=module_paths,
                rule=(
                    "Set only the modules' declared environment variables; never store secret "
                    "values in the report or the repository."
                ),
            ),
            PendingManualAction(
                action="deploy-and-verify",
                detail="Run the operator-gated `quickscale deploy railway` from the merged candidate after disabling auto-deploy. Install `railway-sdk` in the deploy environment first (`pip install railway-sdk`). Before deploying, always link the intended environment and prove it is active (the `isLinked: true` entry of `railway environment list --json`; project status alone does not prove the linked environment) with `.railway/railway.py` present and no `.railway/railway.ts` beside it, and record the project ID (`railway status --json`), that environment's ID and the app service ID, for every affected target. Reuse the immutable baseline record when one already stands for that target; otherwise, before disabling auto-deploy or any other remote mutation, capture the same-target recovery record (settings readback fields, per-variable digests never values, volume mounts, source/path states, trigger state, generated-domain state), prove every value to be overwritten exactly restorable from a secured source, and stop on any unexpected or unproved inventory entry — the first record per target is the immutable rollback baseline, later snapshots are labelled verification snapshots. Only when a service still carries a stored Config File path, record that path from the service settings, clear it separately with `railway config migrate cutover --service <app-service-name>` only after the deployment guide's inheritance-scope check proves every affected environment and the migration/handoff record contains recorded authorization for the selected environment and every affected inheriting environment (stop if the scope or that recorded authorization is missing from the record), with every affected inheritor's immutable baseline captured or verified before confirming the clear and verified again after any undo, and retain the `.railway/.cac-migration.json` snapshot the cutover writes archived as `<environment-id>-<app-service-id>.cac-migration.json` (copy it back to that fixed path before any undo); the deploy refuses at `railway config plan` until a set path is clear. If the service still carries a GitHub source, detach it in Railway before deploying and record the detachment in the migration/handoff record (the generated file omits source and the deploy refuses a plan that would clear it). Before invoking the deploy, pass a same-target structured preview (`railway config plan --json`) under Existing Services step 5 and stop when it failed, is destructive or out of contract, or the target cannot be proved — the CLI writes variables before its internal plan refusal. The deploy prints the config plan (refusing any destroy), applies it with `railway config apply --yes`, reads the live service settings back on the same verified project, environment and service IDs and refuses the upload unless they match the contract, and only then uploads with the verified IDs; retain the plan and apply output as apply evidence only — that same-target live readback, not the plan/apply output, proves the settings are live. Confirm migrations in logs and run production smoke checks.",
                paths=["."],
                rule=(
                    "A merge must not trigger the first migrated deployment: Railway "
                    "watches the repository, and an auto-deploy does not apply the IaC "
                    "service settings declared in .railway/railway.py. The first deploy "
                    "runs through `quickscale deploy railway`, which proves the live "
                    "settings by same-target readback against the verified link before "
                    "uploading; plan/apply output alone proves only that apply ran."
                ),
            ),
            PendingManualAction(
                action="keep-rollback-reference",
                detail="Keep the previous git and Railway deployment reference available until the new release is validated.",
                rule=(
                    "Retain the previous git and Railway deployment reference until the "
                    "reseeded site is verified."
                ),
            ),
        ]
    )
    return actions


def _select_report_phase(
    inputs: WebsiteMigrationInput, execution_intent: Literal["plan", "run"]
) -> str:
    if inputs.dry_run:
        return "dry-run"
    if execution_intent == "run":
        return "fresh-first-execution-pending"
    return "planning-only"


def _load_report_snapshots(
    report: WebsiteMigrationReport,
    inputs: WebsiteMigrationInput,
    *,
    donor_ok: bool,
    recipient_ok: bool,
    theme_ok: bool,
) -> None:
    if not (donor_ok and recipient_ok and not report.blockers and theme_ok):
        return
    for role, project_path in (
        ("donor", inputs.donor),
        ("recipient", inputs.recipient),
    ):
        try:
            snapshot = _load_project_snapshot(project_path)
        except Exception as exc:
            _record_snapshot_load(report, role=role, snapshot=None, error=exc)
        else:
            setattr(report, role, snapshot)
            _record_snapshot_load(report, role=role, snapshot=snapshot)


def _validate_report_snapshot_paths(report: WebsiteMigrationReport) -> None:
    if report.blockers or report.donor is None or report.recipient is None:
        return
    if _validate_fresh_first_snapshot_paths(report, report.donor, report.recipient):
        _append_completed_step(
            report,
            step="validate-fresh-first-runtime-files",
            detail="Validated snapshot-dependent donor and recipient files required for fresh-first mutation and verification.",
        )


def _populate_report_diffs(report: WebsiteMigrationReport) -> None:
    if report.donor is None or report.recipient is None:
        raise ValueError(
            "Project snapshots are required before building planned actions."
        )

    report.identity_reconciliation_required = (
        report.donor.identity.slug != report.recipient.identity.slug
        or report.donor.identity.package != report.recipient.identity.package
    )
    report.module_diff = _compute_diff(report.donor.modules, report.recipient.modules)
    report.path_dependency_diff = _compute_diff(
        report.donor.path_dependencies, report.recipient.path_dependencies
    )
    _append_completed_step(
        report,
        step="load-project-identities-and-diffs",
        detail=(
            "Loaded donor/recipient identities and computed module diff: "
            f"donor_only={report.module_diff.donor_only}, "
            f"recipient_only={report.module_diff.recipient_only}."
        ),
    )


def _build_report_planned_actions(report: WebsiteMigrationReport) -> None:
    if report.donor is None or report.recipient is None:
        raise ValueError(
            "Project snapshots are required before building planned actions."
        )
    if report.path_dependency_diff is None:
        raise ValueError("Path dependency diff is required for fresh-first actions.")
    fresh_first_actions = _fresh_first_actions(
        report.donor,
        report.recipient,
        identity_reconciliation_required=report.identity_reconciliation_required,
        path_dependency_diff=report.path_dependency_diff,
        project_apps=report.donor.project_apps,
        frontend_dependency_merge=report.frontend_dependency_merge,
    )
    report.planned_actions = (
        _manual_continuation_actions(
            report.donor, report.recipient, fresh_first_actions=fresh_first_actions
        )
        if report.manual_continuation
        else fresh_first_actions
    )
    _append_completed_step(
        report,
        step="build-planned-actions",
        detail=f"Built {len(report.planned_actions)} planned actions for the {report.mode} workflow.",
    )


def _prepare_report_plan(report: WebsiteMigrationReport) -> None:
    if _blocked_due_to_missing_snapshots(report):
        return
    if report.blockers:
        # The donor-design refusal is independent of the blockers recorded
        # before this point (for example the runtime-settings-facade shape), so
        # report it beside them instead of skipping the whole plan.
        _validate_design_port_targets(report)
        return
    _populate_report_diffs(report)
    _classify_donor_files(report)
    _validate_fresh_first_path_dependency_targets(report)
    _validate_fresh_first_frontend_dependency_targets(report)
    _validate_project_app_targets(report)
    _validate_design_port_targets(report)
    _validate_legacy_env_names(report)
    _validate_package_owned_env_reads(report)
    _validate_identity_reconciliation(report)
    if not report.blockers:
        _build_report_planned_actions(report)


def _append_report_boundary_steps(
    report: WebsiteMigrationReport,
    inputs: WebsiteMigrationInput,
    execution_intent: Literal["plan", "run"],
) -> None:
    boundary_reason = DRY_RUN_REASON if inputs.dry_run else PHASE_BOUNDARY_REASON
    if execution_intent == "plan" or inputs.dry_run:
        if report.manual_continuation:
            _append_skipped_step(
                report,
                step="execute-manual-continuation",
                detail=boundary_reason,
            )
            _append_skipped_step(
                report,
                step="execute-verification-subprocesses",
                detail=boundary_reason,
            )
            return
        _append_skipped_step(
            report,
            step="perform-fresh-first-file-copy-sequence",
            detail=boundary_reason,
        )
        _append_skipped_step(
            report,
            step="execute-verification-subprocesses",
            detail=boundary_reason,
        )


def _prepare_website_migration_report(
    inputs: WebsiteMigrationInput,
    *,
    execution_intent: Literal["plan", "run"],
    report: WebsiteMigrationReport | None = None,
) -> WebsiteMigrationReport:
    """Build the shared report skeleton for planning and execution paths.

    When ``report`` is passed, its existing steps are kept and only the
    post-regeneration preparation runs against it (the iterate mode).
    """
    if report is None:
        report = _make_report(
            inputs,
            phase=_select_report_phase(inputs, execution_intent=execution_intent),
        )
        _append_parse_arguments_step(report, inputs)
    else:
        report.phase = _select_report_phase(inputs, execution_intent=execution_intent)

    donor_ok = _validate_project_root(report, label="DONOR", path=inputs.donor)
    recipient_ok = _validate_project_root(
        report, label="RECIPIENT", path=inputs.recipient
    )
    if donor_ok and recipient_ok:
        _validate_distinct_paths(report, inputs.donor, inputs.recipient)

    if donor_ok:
        _validate_required_paths(
            report,
            role="donor",
            project_path=inputs.donor,
            mode=inputs.mode,
        )
    if recipient_ok:
        _validate_required_paths(
            report,
            role="recipient",
            project_path=inputs.recipient,
            mode=inputs.mode,
        )

    if not report.blockers:
        _append_completed_step(
            report,
            step="run-preflight-validations",
            detail="Validated input paths and required static files for the selected workflow.",
        )

    # Validate themes before snapshot loading, subprocess probes, or mutation steps.
    theme_ok = True
    if donor_ok and recipient_ok and not report.blockers:
        theme_ok = _validate_theme_preflight_checks(
            report, donor_path=inputs.donor, recipient_path=inputs.recipient
        )

    _load_report_snapshots(
        report,
        inputs,
        donor_ok=donor_ok,
        recipient_ok=recipient_ok,
        theme_ok=theme_ok,
    )
    _validate_report_snapshot_paths(report)
    _validate_runtime_compatibility(report)
    _prepare_report_plan(report)
    _append_report_boundary_steps(report, inputs, execution_intent=execution_intent)

    report.status = "blocked" if report.blockers else "ready"
    report.pending_manual_actions = _build_pending_manual_actions(report)
    return report


def plan_website_migration(inputs: WebsiteMigrationInput) -> WebsiteMigrationReport:
    """Plan the requested website migration workflow without mutating anything."""
    if inputs.mode == "iterate":
        report = _plan_website_migration_iterate(inputs, execution_intent="plan")
        report.pending_manual_actions = _build_pending_manual_actions(report)
        return report
    return _prepare_website_migration_report(inputs, execution_intent="plan")
