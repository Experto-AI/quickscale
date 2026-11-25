"""Recovery of a journal-recorded iterate recipient promotion.

A promotion journal records the owned paths, identities, token and whether the
previous recipient held any entry. This module resolves an interrupted run from
that record: it restores the retained previous recipient before the commit
point, finishes a partial retained cleanup after it, or clears a stale journal
from a fresh interruption. The staging directory is the only place a discarded
staged project is removed from, and only after the journal-recorded staged
project and its identity are verified. The retained ownership marker stays in
place until a restore rename succeeds and the restored identity is verified.
"""

from .model import (
    WebsiteMigrationReport,
    _append_completed_step,
    _remove_path,
)
from .promotion_filesystem import (
    _PUBLISHED_MARKER,
    _RETAINED_MARKER,
    _remove_recipient_entry,
    _remove_retained_copy,
    _remove_retained_marker,
    _retained_marker_matches,
    _rename_path,
    _stable_identity,
    _verify_recipient_publication,
)
from .promotion_journal import (
    PromotionJournal,
    _read_promotion_journal,
    _write_promotion_journal,
)
from .promotion_staging import (
    _remove_staged_project,
    _validate_staged_project,
)
from .recipient_promotion import (
    _classify_promotion_state,
    _iterate_promotion_journal,
    _iterate_retained_dir,
    _iterate_stage_dir,
)
from pathlib import Path


def _clear_restored_marker(journal: PromotionJournal, journal_path: Path) -> None:
    """Remove a leftover retained marker from a restored previous recipient."""
    marker_state = _retained_marker_matches(journal.recipient, journal.token)
    if marker_state is False:
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: "
            f"{journal.recipient} carries a different retained ownership marker; "
            "the journal is preserved."
        )
    if marker_state is not True:
        return
    try:
        _remove_retained_marker(journal.recipient)
    except OSError as exc:
        raise ValueError(
            "The previous recipient was restored, but its retained ownership "
            f"marker could not be removed: {exc}. The promotion journal at "
            f"{journal_path} is preserved; retry to finish."
        ) from exc


def _proven_marker_only_recipient(recipient: Path) -> bool:
    """Return whether a marker-only recipient is a journal-proven restore state."""
    if {entry.name for entry in recipient.iterdir()} != {_RETAINED_MARKER}:
        return False
    journal_path = _iterate_promotion_journal(recipient)
    if journal_path.is_symlink() or not journal_path.is_file():
        return False
    try:
        journal = _read_promotion_journal(
            journal_path,
            recipient=recipient,
            retained_dir=_iterate_retained_dir(recipient),
            stage_dir=_iterate_stage_dir(recipient),
        )
    except ValueError:
        return False
    if not journal.recipient_was_empty:
        return False
    if _stable_identity(recipient) != journal.recipient_identity:
        return False
    return _retained_marker_matches(recipient, journal.token) is True


def _restore_retained_recipient(journal: PromotionJournal, journal_path: Path) -> None:
    """Restore the retained previous recipient, clearing its marker last."""
    recipient = journal.recipient
    retained = journal.retained
    previous_identity = journal.recipient_identity
    if previous_identity is None:
        raise ValueError(
            "Refusing to restore a previous recipient the promotion journal never "
            f"recorded; the journal at {journal_path} is preserved."
        )
    try:
        _rename_path(retained, recipient)
    except (OSError, ValueError) as exc:
        raise ValueError(
            "The previous recipient could not be restored from the retained "
            f"directory {retained}, and its ownership marker is preserved: {exc}. "
            f"The promotion journal at {journal_path} is kept for the next retry."
        ) from exc
    if _stable_identity(recipient) != previous_identity:
        raise ValueError(
            "The previous recipient could not be restored: "
            f"{recipient} does not match the identity recorded in {journal_path}; "
            "the promotion journal is preserved. Inspect both before retrying."
        )
    marker_state = _retained_marker_matches(recipient, journal.token)
    if marker_state is False:
        raise ValueError(
            "The previous recipient could not be restored: the retained directory "
            "carries a different ownership marker from the one recorded in "
            f"{journal_path}; the promotion journal is preserved."
        )
    if marker_state is True:
        try:
            _remove_retained_marker(recipient)
        except OSError as exc:
            raise ValueError(
                "The previous recipient was restored, but its retained ownership "
                f"marker could not be removed: {exc}. The promotion journal at "
                f"{journal_path} is preserved; retry to finish."
            ) from exc


def _recover_interrupted_promotion(
    report: WebsiteMigrationReport, *, recipient: Path
) -> None:
    """Resolve a journal-recorded promotion left by an interrupted run."""
    journal_path = _iterate_promotion_journal(recipient)
    if not journal_path.exists() and not journal_path.is_symlink():
        return
    journal = _read_promotion_journal(
        journal_path,
        recipient=recipient,
        retained_dir=_iterate_retained_dir(recipient),
        stage_dir=_iterate_stage_dir(recipient),
    )
    state = _classify_promotion_state(journal)
    if state.kind in {"inconsistent", "incomplete"}:
        raise ValueError(state.detail)
    _validate_staged_project(
        journal.stage_project,
        journal.staged_identity,
        journal.token,
        journal_path,
    )
    if state.kind == "restore":
        _restore_retained_recipient(journal, journal_path)
    elif state.kind == "cleanup":
        if journal.recipient_identity is None:
            raise ValueError(
                "Refusing to clean up the retained previous recipient: the "
                "promotion journal records no previous recipient identity."
            )
        _write_promotion_journal(
            journal_path,
            recipient=recipient,
            project_dir=journal.stage_project,
            retained_dir=journal.retained,
            recipient_identity=journal.recipient_identity,
            recipient_was_empty=journal.recipient_was_empty,
            staged_identity=journal.staged_identity,
            token=journal.token,
            phase="published",
        )
        _verify_recipient_publication(
            recipient,
            journal.staged_identity,
            journal.token,
        )
        _remove_retained_copy(
            journal.retained,
            journal.token,
            journal.recipient_identity,
        )
        _remove_recipient_entry(
            recipient,
            journal.staged_identity,
            _PUBLISHED_MARKER,
            directory=False,
        )
    elif state.kind == "completed":
        _remove_recipient_entry(
            recipient,
            journal.staged_identity,
            _PUBLISHED_MARKER,
            directory=False,
        )
    elif state.kind in {"stale", "restored"}:
        _clear_restored_marker(journal, journal_path)
    _remove_staged_project(journal, journal_path)
    _remove_path(journal_path)
    _append_completed_step(
        report, step="recover-interrupted-promotion", detail=state.detail
    )
