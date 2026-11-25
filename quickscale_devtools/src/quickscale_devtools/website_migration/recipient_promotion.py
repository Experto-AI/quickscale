"""Recipient retention, promotion and interruption recovery for iterate mode.

The iterate regeneration stages the applied project beside the destination and
then promotes it over the previous recipient. Promotion is a two-rename
transaction: the previous recipient moves to a sibling retained directory, and
the staged project moves into the recipient path (the commit point). Only
after the commit rename does the tool remove the retained copy.

A promotion journal beside the destination records the three owned paths,
rename-stable directory identities, an ownership token for the previous
recipient and the staged project, and whether the previous recipient held any
entry. It is written and synced before the first rename, and an exclusive marker
carrying the token is written into the retained directory, so a retry can prove
which directories this tool owns even when an interrupted cleanup has already
removed part of the retained tree. The marker stays until a restore rename has
succeeded and the restored identity is verified; a markerless retained
directory is restored only when the journal records that the previous recipient
was empty. The classifier below names one state for those paths; preflight
reports a refusal for an inconsistent state, and a retry either restores the
previous recipient before the commit point, finishes a partial retained cleanup
after it, or clears a stale journal from a fresh interruption.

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
)
from .promotion_journal import (
    PromotionJournal,
    _read_promotion_journal,
    _write_promotion_journal,
)
from .promotion_staging import _quarantine_path, _validate_staged_project
from .model import (
    WebsiteMigrationReport,
    _append_blocker,
    _append_check,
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
    "restored",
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


def _staged_tree_matches(journal: PromotionJournal) -> bool:
    """Return whether the recorded staged tree is at its path or its quarantine."""
    recorded = journal.staged_identity
    if _stable_identity(journal.stage_project) == recorded:
        return True
    quarantine = _quarantine_path(
        journal.stage_project.parent, journal.stage_project.name, journal.token
    )
    return _stable_identity(quarantine) == recorded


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
        recipient_entries = {entry.name for entry in recipient.iterdir()} - {
            _RETAINED_MARKER
        }
        if not recipient_entries and not journal.recipient_was_empty:
            return PromotionState(
                "inconsistent",
                "Refusing to clear a promotion journal because "
                f"{recipient} no longer holds the previous recipient's content, "
                f"while {journal_path} records that it held content. Inspect the "
                "recipient and the journal before retrying.",
            )
        if not _staged_tree_matches(journal):
            return PromotionState(
                "inconsistent",
                "Refusing to clear a stale promotion journal because the staged "
                f"project is no longer at the journal-recorded path "
                f"{journal.stage_project}; the staging directory is preserved. "
                f"Inspect {journal_path} before retrying.",
            )
        if (
            _stable_identity(journal.stage_project) is None
            and _stable_identity(
                _quarantine_path(
                    journal.stage_project.parent,
                    journal.stage_project.name,
                    journal.token,
                )
            )
            is None
        ):
            return PromotionState(
                "restored",
                "Removed a promotion journal left after the previous recipient was "
                f"restored; {recipient} is authoritative.",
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
    if not _staged_tree_matches(journal):
        return PromotionState(
            "inconsistent",
            "Refusing to restore the previous recipient because the staged project "
            f"is no longer at the journal-recorded path {journal.stage_project}; "
            "publication may have completed. Inspect the recipient and the journal "
            f"at {journal_path} before retrying.",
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
    retained_entries = {entry.name for entry in retained.iterdir()}
    if retained_entries <= {_RETAINED_MARKER} and not journal.recipient_was_empty:
        return PromotionState(
            "inconsistent",
            "Refusing to restore the retained directory: "
            f"{retained} holds no previous-recipient content, while "
            f"{journal_path} records that the previous recipient held content. "
            "Restoring an empty replacement for a non-empty recipient would lose "
            "it; inspect the retained directory and the journal.",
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
        if not _staged_tree_matches(journal):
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

    The journal is written first, then the previous recipient receives its
    ownership marker before the first rename so a crash on either side of that
    rename leaves a directory the next attempt can prove it owns. The commit
    point is the rename of the staged project into the recipient path. The
    retained previous recipient is removed only after the commit rename succeeds
    and its identity still matches the recorded previous recipient. A failed
    commit rename restores the previous recipient, or leaves both it and the
    staged project in place with the journal kept when the restore also fails.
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
    recipient_was_empty = current_identity is not None and not any(recipient.iterdir())
    token = secrets.token_hex(16)
    _write_owner_marker(project_dir, _PUBLISHED_MARKER, token)
    _write_promotion_journal(
        journal_path,
        recipient=recipient,
        project_dir=project_dir,
        retained_dir=retained_dir,
        recipient_identity=previous_identity,
        recipient_was_empty=recipient_was_empty,
        staged_identity=staged_identity,
        token=token,
    )
    if current_identity is not None:
        try:
            _write_owner_marker(
                recipient, _RETAINED_MARKER, token, temporary_in_parent=True
            )
        except ValueError as marker_exc:
            _validate_staged_project(project_dir, staged_identity, token, journal_path)
            raise ValueError(
                f"{marker_exc} The promotion journal at {journal_path} is kept so "
                "the next run cleans the staged project by the journal-recorded "
                "path."
            ) from marker_exc
        try:
            _rename_path(recipient, retained_dir)
        except (OSError, ValueError) as rename_exc:
            _validate_staged_project(project_dir, staged_identity, token, journal_path)
            try:
                _remove_retained_marker(recipient)
            except OSError as marker_exc:
                raise ValueError(
                    "The previous recipient could not be moved aside and its new "
                    f"ownership marker could not be removed: {marker_exc}. The "
                    f"promotion journal at {journal_path} is kept for the next retry."
                ) from marker_exc
            raise ValueError(
                "The previous recipient could not be moved aside: "
                f"{rename_exc}. The promotion journal at {journal_path} is kept so "
                "the next run cleans the staged project by the journal-recorded "
                "path."
            ) from rename_exc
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
            recipient_was_empty=recipient_was_empty,
            staged_identity=staged_identity,
            token=token,
            exc=exc,
        )
    _write_promotion_journal(
        journal_path,
        recipient=recipient,
        project_dir=project_dir,
        retained_dir=retained_dir,
        recipient_identity=previous_identity,
        recipient_was_empty=recipient_was_empty,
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
