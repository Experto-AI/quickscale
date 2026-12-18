"""Report manual actions and manual-continuation planned actions."""

from .model import (
    DonorFileClassification,
    PendingManualAction,
    PlannedAction,
    ProjectSnapshot,
    WebsiteMigrationReport,
)
from .manual_checks import _manual_promotion_journal_failure
from .project_apps import (
    _donor_migration_carry_inventory,
    _project_app_has_donor_migrations,
    _project_app_migration_labels,
)
from ..handoff_prompt import HANDOFF_PROMPT_FILENAME


def _module_divergence_action(
    classification: DonorFileClassification | None,
) -> PendingManualAction | None:
    """Return the module-divergence triage action for a classified donor.

    Classification compares donor module content against the recipient's
    current module content, so the list holds both stale donor copies the
    current content supersedes and real local edits. The port triages each
    path instead of treating every recorded divergence as an edit to
    re-express; the action emits those recorded paths instead of only
    counting them.
    """
    if classification is None or not classification.module_edited:
        return None
    divergent_paths = list(classification.module_edited)
    return PendingManualAction(
        action="triage-module-divergences",
        detail=(
            "Triage the donor's module divergences; the migration never copies donor "
            "module content verbatim, so each of the "
            f"{len(divergent_paths)} differing path(s) is either module content the "
            "current version supersedes (keep the current content) or a real local "
            "edit to upstream or re-express as project-owned code."
        ),
        paths=divergent_paths,
        rule=(
            "In-place edits under vendored module source are outside the extension "
            "contract: keep the current module content where the donor path is only "
            "an older copy, and upstream or re-express a real local edit, so the "
            "recipient is handed over with no edits under `modules/`."
        ),
    )


def _cleanup_actions(
    report: WebsiteMigrationReport,
) -> list[PendingManualAction]:
    """Return the cleanup action for an incomplete verification teardown.

    The refusal itself stays in the report's skipped steps; this action makes
    the pending cleanup part of the report's manual work whether or not a
    verification blocker also ended the run. The structured teardown outcome
    selects marker-only recovery, so a detail string that happens to contain
    the marker message cannot change the action.
    """
    teardown = report.recipient_services_teardown
    if teardown is None or teardown.completed:
        return []
    detail = next(
        (
            step.detail
            for step in report.skipped_steps
            if step.step == "stop-recipient-services"
        ),
        teardown.detail,
    )
    if teardown.marker_removal_failed and not teardown.docker_resources_may_remain:
        return [
            PendingManualAction(
                action="remove-recipient-services-marker",
                detail=(
                    "Remove the run-owned verification marker named in the "
                    f"report: {detail}"
                ),
                paths=["."],
                rule=(
                    "Remove only the run-specific marker file named in the "
                    "report; do not run a Compose or volume teardown for this "
                    "run."
                ),
            )
        ]
    if teardown.preserved_container:
        model_volumes = ", ".join(teardown.model_volume_names) or "none"
        return [
            PendingManualAction(
                action="complete-recipient-services-cleanup",
                detail=(
                    "Complete the run-owned verification Compose cleanup; the "
                    f"resources were left in place: {detail}; model volume "
                    f"names: {model_volumes}"
                ),
                paths=["."],
                rule=(
                    "The run left the database container in place because its "
                    "mount evidence could not be read. Verify the container "
                    "named in the report carries this run's Compose project and "
                    "db service labels; while it still exists, read its mount "
                    "table and record every volume that is not one of the model "
                    "volume names listed in the report as image-declared. "
                    "Remove the verified run-owned container and project first, "
                    "and only after it is gone remove those recorded "
                    "image-declared volumes. Model-declared volumes remain "
                    "subject to their separate label checks. If the container "
                    "is absent, its labels do not prove this run owns it, or the "
                    "report lists no model volume names, stop instead of guessing."
                ),
            )
        ]
    return [
        PendingManualAction(
            action="complete-recipient-services-cleanup",
            detail=(
                "Complete the run-owned verification Compose cleanup; the "
                f"resources were left in place: {detail}"
            ),
            paths=["."],
            rule=(
                "Inspect the named verification project and remove only "
                "resources whose Compose project label and model-declared "
                "identity prove this run created them: the resolved network "
                "name for a network and the logical-volume label for a named "
                "volume. A volume the report names as image-declared was "
                "mounted by the run-owned database container before teardown, "
                "and the report records that exact name; remove only that "
                "named volume when it is not one of the model's named volumes. "
                "If the report names no image-declared volume, leave that route "
                "out; that case does not block removing a network or named "
                "volume whose own labels and model identity prove this run "
                "created it. Never run a name-only volume teardown. If a "
                "network or named volume cannot prove its own label and model "
                "identity, stop instead of guessing."
            ),
        )
    ]


def _resume_from_report_action(
    report: WebsiteMigrationReport,
) -> PendingManualAction:
    """Return the resume action classified from this report's own evidence.

    The clean-tree guard outcome, manual-continuation flag and mode are the
    proof available at report time; each route text matches only the replay
    that proof admits, so no action both forbids and directs the same replay.
    """
    guard_statuses = [
        check.status
        for check in report.preflight_checks
        if check.name == "existing-recipient-clean-tree"
    ]
    journal_failure = (
        _manual_promotion_journal_failure(report.recipient.path)
        if report.recipient is not None
        else None
    )
    if journal_failure is not None:
        route = (
            "A promotion journal is present or unverifiable beside the "
            "recipient: preserve the tree and the journal and escalate "
            "under the documented promotion-journal procedure; a "
            "published or unclear tree must never be regenerated by "
            "rerunning. Do not rerun until classification proves the "
            "previous-identity + staged-intact shape."
        )
    elif any(step.step == "regenerate-recipient" for step in report.completed_steps):
        route = (
            "This report proves an iterate run already regenerated and "
            "promoted the recipient: preserve the published tree and "
            "never rerun iterate, which would replace it. Complete the "
            "remaining carry only through the lock-held manual "
            "continuation when its completeness proofs pass; if it "
            "refuses an incomplete app copy or any other unfinished "
            "station, preserve the tree and escalate instead of "
            "forcing the carry."
        )
    elif "failed" in guard_statuses:
        route = (
            "This report's clean-tree guard refused, so tracked writes "
            "landed: resume through the lock-held manual continuation so "
            "completeness is proved under the promotion lock before "
            "verification."
        )
    elif report.manual_continuation:
        route = (
            "Resolve the blockers this report names, then rerun the "
            "manual continuation: it re-proves completeness under the "
            "promotion lock before verification."
        )
    elif "passed" in guard_statuses:
        route = (
            "Rerun the same command only when its admission proves "
            "the interruption left only untracked output — the "
            "clean-tree guard passes on an in-place retry. When the "
            "guard refuses because tracked writes landed, resume "
            "through the lock-held manual continuation so completeness "
            "is proved under the promotion lock before verification."
        )
    elif report.mode == "iterate":
        route = (
            "Rerun the same iterate command: regeneration rebuilds "
            "the recipient wholesale under the promotion lock. A "
            "promotion journal overrides this route — a published "
            "or unclear tree must never be regenerated."
        )
    else:
        route = (
            "Rerun the same command: donor app copies restart "
            "wholesale under the promotion lock and repair the "
            "partial tree; never hand-finish a fresh-first app tree."
        )
    return PendingManualAction(
        action="resume-from-report",
        detail=(
            "Resume from this report's evidence (completed_steps, "
            "skipped_steps, changed_files, verification_results) "
            "instead of re-deriving phases. " + route
        ),
        paths=["."],
        rule=(
            "Only the station replay this report's classification "
            "proves may re-run: wholesale recopy replaces tool-owned "
            "partial output, tracked-dirty in-place work resumes "
            "only through the lock-held manual continuation, and a "
            "published or unclear promotion tree is never "
            "regenerated by rerunning iterate."
        ),
    )


def _manual_pre_stack_actions(
    donor: ProjectSnapshot, recipient: ProjectSnapshot
) -> list[PlannedAction]:
    """Build the manual-continuation actions before the verification stack."""
    carry_commands = [
        f"Donor migration carry: {line}"
        for line in _donor_migration_carry_inventory(donor)
    ]
    carried_history = any(
        _project_app_has_donor_migrations(donor.path / app_name)
        for app_name in donor.project_apps
    )
    actions: list[PlannedAction] = [
        PlannedAction(
            step="manual-continuation-promotion-journal",
            description=(
                "Refuse under the promotion lock while any promotion journal is "
                "present or unverifiable beside the recipient, leaving the tree "
                "untouched for iterate recovery to classify. A dry run cannot "
                "prove journal state."
            ),
            commands=[
                "Refuse beside any promotion journal under the promotion lock "
                "before any mutation; leave classification to the documented "
                "promotion-journal procedure (a dry run cannot prove journal state)"
            ],
            targets=[str(recipient.path)],
        ),
    ]
    if donor.project_apps:
        actions.append(
            PlannedAction(
                step="prove-donor-app-source-complete",
                description=(
                    "Prove under the promotion lock that every donor app file "
                    "is byte-identical in the recipient, no recipient-only "
                    "source shadows it, and the earlier deterministic carry "
                    "stations are completed before generation."
                ),
                commands=carry_commands,
                targets=[
                    *[str(donor.path / app_name) for app_name in donor.project_apps],
                    *[
                        str(recipient.path / app_name)
                        for app_name in donor.project_apps
                    ],
                ],
            )
        )
        if carried_history:
            actions.append(
                PlannedAction(
                    step="prove-donor-migration-completeness",
                    description=(
                        "Prove under the promotion lock that every donor migration "
                        "file is byte-identical in the recipient and no pre-existing "
                        "extra migration is present; the only permitted extra is "
                        "the delta this continuation generates, proved after "
                        "generation chained from the carried leaf."
                    ),
                    commands=[
                        *carry_commands,
                        "Byte-identical donor migrations (package marker included "
                        "when the donor declares it); no pre-existing extra files",
                    ],
                    targets=[
                        *[
                            str(donor.path / app_name)
                            for app_name in donor.project_apps
                        ],
                        *[
                            str(recipient.path / app_name)
                            for app_name in donor.project_apps
                        ],
                    ],
                )
            )
    actions.append(
        PlannedAction(
            step="replay-carry-stations",
            description=(
                "Complete the deterministic carry stations under the promotion "
                "lock before verification: identity reconciliation, custom "
                "router/pages, components and utilities, selected Django "
                "files, pre-facade settings rewrite, path-dependency sync, "
                "frontend dependency merge, and the design port. Stations "
                "already completed re-derive the same writes idempotently. "
                "A dry run performs no writes."
            ),
            targets=[
                str(recipient.config_path),
                str(recipient.path / ".quickscale" / "state.yml"),
                str(recipient.package_dir),
                str(recipient.path / "frontend" / "src"),
                str(recipient.pyproject_path),
                str(recipient.path / "frontend" / "package.json"),
                str(recipient.path / "frontend" / "design"),
            ],
        )
    )
    actions.append(
        PlannedAction(
            step="manual-continuation-pending-carry",
            description=(
                "Refuse under the promotion lock, naming the unfinished "
                "stations, when carry work after app wiring is still pending: "
                "missing path dependencies, unmerged donor frontend "
                "dependencies, or an unported donor design. A dry run cannot "
                "prove these stations against the live recipient files."
            ),
            targets=[
                str(recipient.pyproject_path),
                str(recipient.path / "frontend" / "package.json"),
                str(recipient.path / "frontend" / "design"),
            ],
        )
    )
    if donor.project_apps:
        actions.append(
            PlannedAction(
                step="register-and-mount-project-owned-apps",
                description=(
                    "Complete any interrupted app registration or URL mount "
                    "idempotently under the promotion lock before verification; "
                    "already-wired apps are no-ops."
                ),
                targets=[
                    str(recipient.package_dir / "settings" / "base.py"),
                    str(recipient.package_dir / "urls.py"),
                ],
            )
        )
    return actions


def _manual_continuation_pending_actions() -> list[PendingManualAction]:
    """Return the pending actions for a manual-continuation planning report."""
    return [
        PendingManualAction(
            action="review-manual-continuation-plan",
            detail=(
                "Review the manual continuation station order: promotion "
                "journal refusal, the completeness and source proofs "
                "applicable to this donor, carry replay, pending-carry "
                "check, wiring completion, then the verification stack."
            ),
            paths=["."],
            rule=(
                "A dry run cannot prove promotion journal state; the live "
                "continuation refuses beside any present or unverifiable "
                "promotion journal under the promotion lock before any "
                "mutation, and classification follows the documented "
                "promotion-journal procedure."
            ),
        ),
        PendingManualAction(
            action="run-manual-continuation-without-dry-run",
            detail=(
                "Rerun the manual continuation without --dry-run to run "
                "the lock-held journal refusal, the proofs "
                "applicable to this donor, any wiring completion, and "
                "the verification stack."
            ),
            paths=["."],
            rule=(
                "A dry run mutates nothing and executes no verification; "
                "only the live continuation proves completeness and refuses "
                "beside any present or unverifiable promotion journal."
            ),
        ),
    ]


def _manual_continuation_actions(
    donor: ProjectSnapshot,
    recipient: ProjectSnapshot,
    *,
    fresh_first_actions: list[PlannedAction],
) -> list[PlannedAction]:
    """Build the manual-continuation plan in the live station order.

    A continuation preview must show what the live command does — journal
    refusal, completeness proof, wiring completion, then the verification
    stack with its post-generation ``makemigrations --check`` — never the
    fresh-first copy sequence it does not run.
    """
    stack_steps = {
        "start-recipient-services",
        "run-verification-stack",
        "stop-recipient-services",
    }
    stack_actions: list[PlannedAction] = []
    for action in fresh_first_actions:
        if action.step not in stack_steps:
            continue
        if action.step == "run-verification-stack":
            labels = _project_app_migration_labels(donor)
            commands = list(action.commands)
            # Render the live guard order around generation: recipient-bound
            # graph proof, generation, completeness re-proof, then the clean
            # check — all before migrate, never appended after it.
            bound_proof = (
                "Recipient-bound migration graph proof: carried donor edges "
                "and nodes resolve in the recipient loader inventory"
            )
            reproof = (
                "Manual completeness re-proof: byte-identical carry plus the "
                "single delta this generation produced"
            )
            check_command = (
                "poetry run python manage.py makemigrations "
                + " ".join(labels)
                + " --check --dry-run (after generation, before migrate)"
            )
            generation_index = next(
                (
                    index
                    for index, command in enumerate(commands)
                    if "makemigrations" in command and "--check" not in command
                ),
                None,
            )
            # Guards render only when the live stack runs them: no
            # generation spec means no bound proof and no re-proof, and a
            # donor without carried migrations skips the loader proof.
            if generation_index is not None:
                carried_history = any(
                    _project_app_has_donor_migrations(donor.path / app_name)
                    for app_name in donor.project_apps
                )
                bound_prefix = [bound_proof] if carried_history else []
                # The re-proof only checks carried-history apps live, so it
                # renders only for them; the clean check runs whenever
                # generation runs with labels.
                insertion = [reproof] if carried_history else []
                if labels:
                    insertion.append(check_command)
                commands[generation_index:generation_index] = bound_prefix
                resume_at = generation_index + len(bound_prefix) + 1
                commands[resume_at:resume_at] = insertion
            action = PlannedAction(
                step=action.step,
                description=action.description,
                targets=action.targets,
                commands=commands,
                destructive=action.destructive,
                requires_review=action.requires_review,
            )
        stack_actions.append(action)
    actions = _manual_pre_stack_actions(donor, recipient)
    actions.extend(stack_actions)
    actions.append(
        PlannedAction(
            step="write-handoff-prompt",
            description=(
                "Write MIGRATION_PROMPT.md into the recipient from the run "
                "report after completed verification, attributed to the manual "
                "continuation, so a coding assistant can complete the "
                "remaining work. A dry run performs no write."
            ),
            targets=[str(recipient.path / HANDOFF_PROMPT_FILENAME)],
        )
    )
    return actions
