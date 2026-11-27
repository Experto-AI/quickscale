"""Rollback of a failed publication rename for iterate promotions.

The retained previous recipient keeps its ownership marker until the restore
rename succeeds and the restored identity and content are verified. The
promotion journal stays in every branch, so the next attempt can delete the
staged project by the journal-recorded path or preserve the evidence when the
state is ambiguous.
"""

from .promotion_filesystem import (
    _RETAINED_MARKER,
    _remove_retained_marker,
    _rename_path,
    _retained_marker_matches,
    _stable_identity,
)
from .promotion_staging import _validate_staged_project
from pathlib import Path


def _restore_after_failed_commit(
    *,
    recipient: Path,
    project_dir: Path,
    retained_dir: Path,
    journal_path: Path,
    had_previous: bool,
    previous_identity: tuple[int, int] | None,
    recipient_was_empty: bool,
    staged_identity: tuple[int, int],
    token: str,
    exc: BaseException,
) -> None:
    """Restore the retained prior recipient after a failed commit rename.

    The retained ownership marker stays inside the retained directory until the
    restore rename has succeeded and the restored identity is verified, so a
    failed or interrupted restore leaves a directory the next attempt can still
    prove it owns. The rollback keeps the journal in every branch: the next
    attempt deletes the staged project by the journal-recorded path, and the
    journal also preserves the evidence when the restored directory no longer
    holds the previous recipient's recorded content or staging cannot be cleared.
    """
    if not had_previous:
        _validate_staged_project(project_dir, staged_identity, token, journal_path)
        raise ValueError(
            "Moving the staged project into the RECIPIENT failed: "
            f"{exc}. The staged project remains at {project_dir}; the promotion "
            f"journal at {journal_path} is kept so the next run cleans it by the "
            "journal-recorded path."
        ) from exc
    if recipient.exists() or recipient.is_symlink():
        raise ValueError(
            "Moving the staged project into the RECIPIENT failed and left "
            f"unexpected content at {recipient}; the prior recipient is "
            f"preserved at {retained_dir} and the promotion journal at "
            f"{journal_path} is kept. Inspect both before retrying."
        ) from exc
    if (
        previous_identity is None
        or _stable_identity(retained_dir) != previous_identity
        or _retained_marker_matches(retained_dir, token) is not True
    ):
        raise ValueError(
            "Moving the staged project into the RECIPIENT failed and the retained "
            f"directory {retained_dir} no longer matches the recorded previous "
            f"recipient; both {retained_dir} and {project_dir} are preserved with "
            f"the promotion journal at {journal_path}."
        ) from exc
    retained_entries = {entry.name for entry in retained_dir.iterdir()} - {
        _RETAINED_MARKER
    }
    if not retained_entries and not recipient_was_empty:
        raise ValueError(
            "Moving the staged project into the RECIPIENT failed and the retained "
            "directory no longer holds the previous recipient's content; the "
            f"retained directory {retained_dir}, its ownership marker, the staged "
            f"project at {project_dir}, and the promotion journal at {journal_path} "
            "are preserved. Inspect the retained directory before retrying."
        ) from exc
    try:
        _rename_path(retained_dir, recipient)
    except (OSError, ValueError) as restore_exc:
        raise ValueError(
            "Moving the staged project into the RECIPIENT failed and the prior "
            f"recipient could not be restored from {retained_dir}: {restore_exc}. "
            "The retained directory with its ownership marker, the staged project "
            f"at {project_dir}, and the promotion journal at {journal_path} are "
            "kept for the next retry."
        ) from restore_exc
    if _stable_identity(recipient) != previous_identity:
        raise ValueError(
            "Moving the staged project into the RECIPIENT failed and the restored "
            "directory does not match the recorded previous recipient; the "
            f"promotion journal at {journal_path} is kept. Inspect {recipient} and "
            f"{project_dir} before retrying."
        ) from exc
    restored_entries = {entry.name for entry in recipient.iterdir()} - {
        _RETAINED_MARKER
    }
    if not restored_entries and not recipient_was_empty:
        raise ValueError(
            "Moving the staged project into the RECIPIENT failed and the restored "
            "directory no longer holds the previous recipient's content; the "
            f"promotion journal at {journal_path} and its ownership marker are kept. "
            "Inspect the restored recipient before retrying."
        ) from exc
    try:
        _validate_staged_project(project_dir, staged_identity, token, journal_path)
    except ValueError as staging_exc:
        raise ValueError(
            "Moving the staged project into the RECIPIENT failed; the prior "
            f"recipient was restored from {retained_dir}, but the promotion journal "
            f"at {journal_path} is kept because the staging directory cannot be "
            f"cleared: {staging_exc}"
        ) from staging_exc
    try:
        _remove_retained_marker(recipient)
    except OSError as marker_exc:
        raise ValueError(
            "Moving the staged project into the RECIPIENT failed; the prior "
            f"recipient was restored from {retained_dir}, but its retained "
            f"ownership marker could not be removed: {marker_exc}. The promotion "
            f"journal at {journal_path} is kept; retry to finish."
        ) from marker_exc
    raise ValueError(
        "Moving the staged project into the RECIPIENT failed; the prior "
        f"recipient was restored from {retained_dir}. The staged project and the "
        f"promotion journal at {journal_path} are kept so the next run cleans them "
        "by the journal-recorded path."
    ) from exc
