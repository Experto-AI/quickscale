"""Pending manual actions derived from a website-migration report."""

from .model import (
    DonorFileClassification,
    PendingManualAction,
    WebsiteMigrationReport,
)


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
