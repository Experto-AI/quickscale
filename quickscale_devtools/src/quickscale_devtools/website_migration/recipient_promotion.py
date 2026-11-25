"""Recipient retention, promotion and interruption recovery for iterate mode.

The iterate regeneration stages the applied project beside the destination and
then promotes it over the previous recipient. Promotion is a two-rename
transaction: the previous recipient moves to a sibling retained directory, and
the staged project moves into the recipient path (the commit point). Only
after the commit rename does the tool remove the retained copy.

A promotion journal beside the destination records the three owned paths,
rename-stable directory identities and an ownership token for the previous
recipient and the staged project. It is written and synced before the first
rename, and an exclusive marker carrying the token is written into the
retained directory, so a retry can prove which directories this tool owns even
when an interrupted cleanup has already removed part of the retained tree. The
classifier below names one state for those paths; preflight reports a refusal
for an inconsistent state, and a retry either restores the previous recipient
before the commit point, finishes a partial retained cleanup after it, or clears
a stale journal from a fresh interruption.

Every transition is a rename-only, no-clobber operation, so a busy or
cross-device destination fails closed instead of copying and deleting a tree.
"""

from .promotion_filesystem import (
    _PUBLISHED_MARKER,
    _RETAINED_MARKER,
    _directory_identity,
    _published_marker_matches,
    _remove_recipient_entry,
    _remove_retained_copy,
    _verify_recipient_publication,
    _remove_retained_marker,
    _rename_path,
    _retained_is_owned,
    _retained_marker_matches,
    _stable_identity,
    _write_owner_marker,
    _write_retained_marker,
)
from .promotion_journal import (
    PromotionJournal,
    _read_promotion_journal,
    _write_promotion_journal,
)
from .model import (
    WebsiteMigrationReport,
    _append_blocker,
    _append_check,
    _append_completed_step,
    _remove_path,
)
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import os
import secrets
from pathlib import Path
from typing import Literal


class PromotionContentionError(ValueError):
    """Another promotion already holds the recipient admission lock."""


PromotionKind = Literal[
    "completed",
    "stale",
    "restore",
    "cleanup",
    "fresh-stale",
    "incomplete",
    "inconsistent",
]


@dataclass(frozen=True)
class PromotionState:
    """The classified recovery state and its step or refusal detail."""

    kind: PromotionKind
    detail: str


def _iterate_retained_dir(recipient: Path) -> Path:
    """Return the sibling directory holding the previous recipient."""
    return recipient.parent / f".{recipient.name}.previous"


def _iterate_stage_dir(recipient: Path) -> Path:
    """Return the staging directory used to apply the regenerated recipient."""
    return recipient.parent / f".{recipient.name}.stage"


def _iterate_promotion_journal(recipient: Path) -> Path:
    """Return the sibling journal that records one in-flight promotion."""
    return recipient.parent / f".{recipient.name}.promotion.json"


def _iterate_promotion_lock(recipient: Path) -> Path:
    """Return one admission lock for every accepted spelling of a recipient."""
    resolved = recipient.resolve()
    return resolved.parent / f".{resolved.name}.promotion.lock"


@contextmanager
def _promotion_lock(recipient: Path) -> Iterator[None]:
    """Serialize promotion work for one recipient, refusing overlap."""
    lock_path = _iterate_promotion_lock(recipient)
    try:
        descriptor = os.open(
            lock_path,
            os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o600,
        )
    except OSError as exc:
        raise ValueError(
            f"Could not open the promotion lock at {lock_path}: {exc}"
        ) from exc
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise PromotionContentionError(
                "Refusing to regenerate the RECIPIENT while another promotion is "
                f"active: {lock_path}"
            ) from exc
        yield
    finally:
        os.close(descriptor)


def _holds_replaceable_recipient(path: Path) -> bool:
    """Return whether a directory is empty, marker-only, or a QuickScale project.

    The iterate preflight accepts exactly these shapes as a replaceable
    recipient, so a retained directory of another shape is not a previous
    recipient this tool moved aside. A marker-only directory is a previously
    empty recipient retained by this tool.
    """
    entries = {entry.name for entry in path.iterdir()}
    if not entries or entries == {_RETAINED_MARKER}:
        return True
    return (path / "quickscale.yml").is_file()


def _classify_completed_or_stale(
    journal: PromotionJournal, journal_path: Path
) -> PromotionState:
    """Classify a present recipient with no retained directory."""
    recipient = journal.recipient
    current_identity = _stable_identity(recipient)
    if _published_marker_matches(recipient, journal.token) is True:
        return PromotionState(
            "completed",
            "Removed the promotion journal and the published ownership marker "
            f"left after the staged project was published; {recipient} is "
            "authoritative.",
        )
    if current_identity == journal.staged_identity:
        return PromotionState(
            "completed",
            "Removed the promotion journal left after the staged project was "
            f"published and its retained previous recipient removed; {recipient} "
            "is authoritative.",
        )
    if current_identity == journal.recipient_identity:
        if _stable_identity(journal.stage_project) != journal.staged_identity:
            return PromotionState(
                "inconsistent",
                "Refusing to clear a stale promotion journal because the staged "
                f"project is no longer at the journal-recorded path "
                f"{journal.stage_project}; the staging directory is preserved. "
                f"Inspect {journal_path} before retrying.",
            )
        return PromotionState(
            "stale",
            "Removed a stale promotion journal; no rename had started and "
            f"{recipient} is the recorded previous recipient.",
        )
    return PromotionState(
        "inconsistent",
        "Refusing an inconsistent promotion journal: "
        f"{recipient} matches neither the recorded previous recipient nor the "
        f"recorded staged project. Inspect {journal_path} before removing "
        "anything.",
    )


def _classify_restore(journal: PromotionJournal, journal_path: Path) -> PromotionState:
    """Classify an absent recipient with a retained directory present."""
    retained = journal.retained
    if journal.recipient_identity is None:
        return PromotionState(
            "inconsistent",
            "Refusing an inconsistent promotion journal: it records an absent "
            f"previous recipient, but the retained directory {retained} exists.",
        )
    if _stable_identity(retained) != journal.recipient_identity:
        return PromotionState(
            "inconsistent",
            "Refusing to restore the retained directory: "
            f"{retained} does not match the previous recipient identity recorded "
            f"in {journal_path}.",
        )
    if journal.phase == "published":
        return PromotionState(
            "inconsistent",
            "Refusing to restore the previous recipient because the promotion "
            f"journal at {journal_path} records a completed publication; inspect "
            "the recipient and the journal before retrying.",
        )
    if _stable_identity(journal.stage_project) != journal.staged_identity:
        return PromotionState(
            "inconsistent",
            "Refusing to restore the previous recipient because the staged project "
            f"is no longer at the journal-recorded path {journal.stage_project}; "
            "publication may have completed. Inspect the recipient and the journal "
            f"at {journal_path} before retrying.",
        )
    if not _holds_replaceable_recipient(retained):
        return PromotionState(
            "inconsistent",
            "Refusing to restore the retained directory: "
            f"{retained} does not hold the recorded previous recipient shape. "
            f"Inspect {journal_path} before retrying.",
        )
    marker_state = _retained_marker_matches(retained, journal.token)
    if marker_state is False:
        return PromotionState(
            "inconsistent",
            "Refusing to restore the retained directory: "
            f"{retained} carries a different ownership marker from the one "
            f"recorded in {journal_path}.",
        )
    if marker_state is None and any(retained.iterdir()):
        return PromotionState(
            "inconsistent",
            "Refusing to restore the retained directory: "
            f"{retained} has no ownership marker, so the recorded previous "
            f"recipient cannot be proved. Inspect {journal_path} and restore it "
            "manually.",
        )
    return PromotionState(
        "restore",
        "Restored the previous recipient from the journal-recorded retained "
        f"path {retained} to {journal.recipient}; the commit point was not "
        "reached, so the staged regeneration is discarded and rebuilt.",
    )


def _classify_cleanup(journal: PromotionJournal, journal_path: Path) -> PromotionState:
    """Classify a present recipient with a retained directory present."""
    recipient = journal.recipient
    retained = journal.retained
    if journal.recipient_identity is None:
        return PromotionState(
            "inconsistent",
            "Refusing an inconsistent promotion journal: it records no previous "
            f"recipient, but the retained directory {retained} exists.",
        )
    if _stable_identity(recipient) != journal.staged_identity:
        return PromotionState(
            "inconsistent",
            "Refusing to clean up the retained previous recipient because "
            f"{recipient} is not the staged project recorded by {journal_path}; "
            f"the retained directory at {retained} is preserved. Inspect both "
            "before retrying.",
        )
    if _published_marker_matches(recipient, journal.token) is not True:
        return PromotionState(
            "inconsistent",
            "Refusing to clean up the retained previous recipient: "
            f"{recipient} does not carry the published ownership marker recorded "
            f"in {journal_path}; the retained directory is preserved.",
        )
    if _stable_identity(retained) != journal.recipient_identity:
        return PromotionState(
            "inconsistent",
            "Refusing to clean up the retained previous recipient: "
            f"{retained} does not match the previous recipient identity recorded "
            f"in {journal_path}; the replacement is preserved.",
        )
    if not _retained_is_owned(retained, journal.token):
        return PromotionState(
            "inconsistent",
            "Refusing to clean up the retained previous recipient: "
            f"{retained} does not carry the ownership marker recorded in "
            f"{journal_path}; the replacement is preserved.",
        )
    return PromotionState(
        "cleanup",
        "Removed the retained previous recipient at "
        f"{retained} after the journal recorded that the staged project was "
        f"published at {recipient}.",
    )


def _classify_missing(journal: PromotionJournal, journal_path: Path) -> PromotionState:
    """Classify a state where neither the recipient nor the retained exists."""
    if journal.recipient_identity is None:
        if _stable_identity(journal.stage_project) != journal.staged_identity:
            return PromotionState(
                "inconsistent",
                "Refusing to clear a fresh promotion journal because the staged "
                f"project is no longer at the journal-recorded path "
                f"{journal.stage_project}; the staging directory is preserved. "
                f"Inspect {journal_path} before retrying.",
            )
        return PromotionState(
            "fresh-stale",
            "Removed a stale promotion journal for a fresh recipient; no previous "
            "recipient existed and the staged regeneration is discarded and "
            "rebuilt.",
        )
    return PromotionState(
        "incomplete",
        "Refusing an incomplete promotion state: the journal at "
        f"{journal_path} records a previous recipient, but neither "
        f"{journal.recipient} nor {journal.retained} exists.",
    )


def _classify_promotion_state(journal: PromotionJournal) -> PromotionState:
    """Classify the journal-recorded paths into one recovery state."""
    recipient = journal.recipient
    retained = journal.retained
    journal_path = _iterate_promotion_journal(recipient)
    recipient_present = recipient.exists() or recipient.is_symlink()
    retained_present = retained.exists() or retained.is_symlink()
    if recipient_present and not retained_present:
        return _classify_completed_or_stale(journal, journal_path)
    if not recipient_present and retained_present:
        return _classify_restore(journal, journal_path)
    if recipient_present and retained_present:
        return _classify_cleanup(journal, journal_path)
    return _classify_missing(journal, journal_path)


def _validate_iterate_retained_root(
    report: WebsiteMigrationReport,
    *,
    recipient: Path,
) -> bool:
    """Validate the retained path and the journal that proves its ownership."""
    journal_path = _iterate_promotion_journal(recipient)
    retained_dir = _iterate_retained_dir(recipient)

    if journal_path.is_symlink() or (
        journal_path.exists() and not journal_path.is_file()
    ):
        detail = f"Refusing an unexpected promotion journal path: {journal_path}"
        _append_check(
            report, name="RECIPIENT-promotion-journal", status="failed", detail=detail
        )
        _append_blocker(report, detail)
        return False

    journal: PromotionJournal | None = None
    if journal_path.is_file():
        try:
            journal = _read_promotion_journal(
                journal_path,
                recipient=recipient,
                retained_dir=retained_dir,
                stage_dir=_iterate_stage_dir(recipient),
            )
        except ValueError as exc:
            detail = str(exc)
            _append_check(
                report,
                name="RECIPIENT-promotion-journal",
                status="failed",
                detail=detail,
            )
            _append_blocker(report, detail)
            return False
        _append_check(
            report,
            name="RECIPIENT-promotion-journal",
            status="passed",
            detail=(
                "Promotion journal records "
                f"recipient={journal.recipient}, retained={journal.retained}, "
                f"staged project={journal.stage_project}."
            ),
        )

    if retained_dir.is_symlink():
        detail = (
            f"Refusing a symbolic-link retained prior-recipient path: {retained_dir}"
        )
        _append_check(
            report, name="RECIPIENT-retained-path", status="failed", detail=detail
        )
        _append_blocker(report, detail)
        return False

    if retained_dir.exists() and not retained_dir.is_dir():
        detail = (
            f"Refusing a non-directory retained prior-recipient path: {retained_dir}"
        )
        _append_check(
            report, name="RECIPIENT-retained-path", status="failed", detail=detail
        )
        _append_blocker(report, detail)
        return False

    if retained_dir.is_dir() and journal is None:
        detail = (
            "Refusing an unowned retained directory: "
            f"{retained_dir} exists without a promotion journal. Inspect or remove "
            "it before retrying."
        )
        _append_check(
            report, name="RECIPIENT-retained-path", status="failed", detail=detail
        )
        _append_blocker(report, detail)
        return False

    state: PromotionState | None = None
    if journal is not None:
        try:
            state = _classify_promotion_state(journal)
        except ValueError as exc:
            detail = str(exc)
            _append_check(
                report, name="RECIPIENT-retained-path", status="failed", detail=detail
            )
            _append_blocker(report, detail)
            return False
        if state.kind in {"inconsistent", "incomplete"}:
            _append_check(
                report,
                name="RECIPIENT-retained-path",
                status="failed",
                detail=state.detail,
            )
            _append_blocker(report, state.detail)
            return False

    detail = (
        "Retained prior-recipient path is absent or journal-backed; recovery "
        f"state: {state.kind if state is not None else 'none'}."
    )
    _append_check(
        report, name="RECIPIENT-retained-path", status="passed", detail=detail
    )
    return True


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
    if state.kind == "restore":
        _remove_retained_marker(journal.retained)
        _rename_path(journal.retained, recipient)
        _remove_path(journal_path)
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
        _remove_path(journal_path)
    else:
        if state.kind == "completed":
            _remove_recipient_entry(
                recipient,
                journal.staged_identity,
                _PUBLISHED_MARKER,
                directory=False,
            )
        _remove_path(journal_path)
    _append_completed_step(
        report, step="recover-interrupted-promotion", detail=state.detail
    )


def _restore_after_failed_commit(
    *,
    recipient: Path,
    project_dir: Path,
    retained_dir: Path,
    journal_path: Path,
    had_previous: bool,
    previous_identity: tuple[int, int] | None,
    token: str,
    exc: BaseException,
) -> None:
    """Restore the retained prior recipient after a failed commit rename."""
    if not had_previous:
        _remove_path(journal_path)
        raise ValueError(
            "Moving the staged project into the RECIPIENT failed: "
            f"{exc}. The staged project remains at {project_dir}."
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
    try:
        _remove_retained_marker(retained_dir)
    except OSError as marker_exc:
        raise ValueError(
            "Moving the staged project into the RECIPIENT failed and the retained "
            f"ownership marker in {retained_dir} could not be cleared: {marker_exc}. "
            f"Both {retained_dir} and {project_dir} are retained."
        ) from marker_exc
    try:
        _rename_path(retained_dir, recipient)
        if _stable_identity(recipient) != previous_identity:
            raise ValueError(
                "Moving the staged project into the RECIPIENT failed and the "
                f"restored directory does not match the recorded previous "
                f"recipient; both {retained_dir} and {project_dir} are preserved "
                f"with the promotion journal at {journal_path}."
            ) from exc
    except OSError as restore_exc:
        raise ValueError(
            "Moving the staged project into the RECIPIENT failed and the prior "
            f"recipient could not be restored from {retained_dir}: "
            f"{restore_exc}. Both {retained_dir} and {project_dir} are retained, "
            f"and the promotion journal at {journal_path} is kept for the next "
            "retry."
        ) from restore_exc
    _remove_path(journal_path)
    raise ValueError(
        "Moving the staged project into the RECIPIENT failed; the prior "
        f"recipient was restored from {retained_dir}."
    ) from exc


def _finish_promotion(
    *,
    recipient: Path,
    stage_dir: Path,
    retained_dir: Path,
    journal_path: Path,
    previous_identity: tuple[int, int] | None,
    staged_identity: tuple[int, int],
    token: str,
) -> None:
    """Remove the staging, the recipient .venv and the retained copy."""
    if _stable_identity(recipient) != staged_identity:
        raise ValueError(
            "Refusing to clean up after publication: "
            f"{recipient} is no longer the staged project recorded for this "
            "promotion; the retained previous recipient and the promotion journal "
            f"at {journal_path} are preserved."
        )
    if _published_marker_matches(recipient, token) is not True:
        raise ValueError(
            "Refusing to clean up after publication: "
            f"{recipient} does not carry the published ownership marker recorded "
            f"for this promotion; the retained previous recipient and the "
            f"promotion journal at {journal_path} are preserved."
        )
    try:
        stage_dir.rmdir()
    except OSError as exc:
        raise ValueError(
            f"The staged project was published, but the staging directory "
            f"{stage_dir} could not be removed as an empty directory: {exc}. The "
            f"retained previous recipient and the promotion journal at "
            f"{journal_path} are preserved."
        ) from exc
    _remove_recipient_entry(
        recipient,
        staged_identity,
        ".venv",
        directory=True,
    )
    if retained_dir.exists() or retained_dir.is_symlink():
        if (
            previous_identity is None
            or _stable_identity(retained_dir) != previous_identity
        ):
            raise ValueError(
                "Refusing to remove the retained directory: "
                f"{retained_dir} does not match the previous recipient identity "
                "recorded for this promotion; the replacement is preserved and the "
                f"promotion journal at {journal_path} is kept."
            )
        _verify_recipient_publication(recipient, staged_identity, token)
        try:
            _remove_retained_copy(retained_dir, token, previous_identity)
        except (OSError, ValueError) as exc:
            raise ValueError(
                f"The staged project was published at {recipient}, but the retained "
                f"prior recipient at {retained_dir} could not be removed: {exc}. "
                f"The promotion journal at {journal_path} is kept; retry to finish "
                "cleanup."
            ) from exc
    _remove_recipient_entry(
        recipient,
        staged_identity,
        _PUBLISHED_MARKER,
        directory=False,
    )
    try:
        _remove_path(journal_path)
    except OSError as exc:
        raise ValueError(
            f"The staged project was published at {recipient}, but the promotion "
            f"journal at {journal_path} could not be removed: {exc}. Retry to "
            "finish cleanup."
        ) from exc


def _promote_iterate_recipient(
    *,
    recipient: Path,
    project_dir: Path,
    stage_dir: Path,
    expected_identity: tuple[int, int, int] | None,
) -> None:
    """Publish the staged project, retaining the previous recipient until the move.

    The commit point is the rename of the staged project into the recipient
    path. The previous recipient is renamed beside the destination first; it
    is removed only after the commit rename succeeds and its identity still
    matches the recorded previous recipient. A failed commit rename restores
    the previous recipient, or leaves both it and the staged project in place
    with the journal kept when the restore also fails.
    """
    retained_dir = _iterate_retained_dir(recipient)
    journal_path = _iterate_promotion_journal(recipient)
    current_identity = _directory_identity(recipient)
    if current_identity != expected_identity:
        raise ValueError(
            "Refusing to promote the staged project into a RECIPIENT that changed "
            f"while it was applied: {recipient}. The staged project remains at "
            f"{project_dir}."
        )
    if current_identity is not None and not _holds_replaceable_recipient(recipient):
        raise ValueError(
            "Refusing to replace a RECIPIENT that changed after preflight: "
            f"{recipient} is non-empty and holds no quickscale.yml. No promotion "
            "was attempted."
        )
    if retained_dir.exists() or retained_dir.is_symlink():
        raise ValueError(
            "Refusing to promote while the retained prior-recipient path "
            f"already exists: {retained_dir}. Recover or remove it before retrying."
        )
    if journal_path.exists() or journal_path.is_symlink():
        raise ValueError(
            "Refusing to promote while a promotion journal already exists: "
            f"{journal_path}. Recover it before retrying."
        )
    staged_identity = _stable_identity(project_dir)
    if staged_identity is None:
        raise ValueError(f"Refusing to promote a missing staged project: {project_dir}")
    previous_identity = None if current_identity is None else current_identity[:2]
    token = secrets.token_hex(16)
    _write_owner_marker(project_dir, _PUBLISHED_MARKER, token)
    _write_promotion_journal(
        journal_path,
        recipient=recipient,
        project_dir=project_dir,
        retained_dir=retained_dir,
        recipient_identity=previous_identity,
        staged_identity=staged_identity,
        token=token,
    )
    if current_identity is not None:
        _rename_path(recipient, retained_dir)
        try:
            _write_retained_marker(retained_dir, token)
        except ValueError:
            _rename_path(retained_dir, recipient)
            if _stable_identity(recipient) != previous_identity:
                raise ValueError(
                    "The retained ownership marker could not be written and the "
                    f"restored recipient does not match the recorded previous "
                    f"recipient; both {retained_dir} and {project_dir} are "
                    f"preserved with the promotion journal at {journal_path}."
                ) from None
            _remove_path(journal_path)
            raise
    try:
        _rename_path(project_dir, recipient)
    except (Exception, KeyboardInterrupt) as exc:
        _restore_after_failed_commit(
            recipient=recipient,
            project_dir=project_dir,
            retained_dir=retained_dir,
            journal_path=journal_path,
            had_previous=current_identity is not None,
            previous_identity=previous_identity,
            token=token,
            exc=exc,
        )
    _write_promotion_journal(
        journal_path,
        recipient=recipient,
        project_dir=project_dir,
        retained_dir=retained_dir,
        recipient_identity=previous_identity,
        staged_identity=staged_identity,
        token=token,
        phase="published",
    )
    _finish_promotion(
        recipient=recipient,
        stage_dir=stage_dir,
        retained_dir=retained_dir,
        journal_path=journal_path,
        previous_identity=previous_identity,
        staged_identity=staged_identity,
        token=token,
    )
