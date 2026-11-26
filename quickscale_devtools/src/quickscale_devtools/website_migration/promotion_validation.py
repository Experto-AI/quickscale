"""State validation for an in-flight iterate promotion journal."""

from .promotion_filesystem import (
    _STAGE_MARKER,
    _owner_marker_matches,
    _published_marker_matches,
    _stable_identity,
)
from .promotion_journal import PromotionJournal
from pathlib import Path


def _validate_initializing_state(journal: PromotionJournal, journal_path: Path) -> None:
    """Refuse a journal whose initialization is no longer the recorded state."""
    if journal.retained.exists() or journal.retained.is_symlink():
        raise ValueError(
            "Refusing to discard a staged initialization: the retained directory "
            f"{journal.retained} exists, but the journal at {journal_path} records "
            "that no recipient move started."
        )
    if _stable_identity(journal.recipient) != journal.recipient_identity:
        raise ValueError(
            "Refusing to discard a staged initialization: the recipient changed "
            f"after the journal at {journal_path} recorded it; inspect both "
            "before retrying."
        )


def _is_stage_marker_temporary(entry: Path) -> bool:
    """Return whether an entry is this tool's unfinished stage-marker write."""
    return (
        entry.name.startswith(f".{_STAGE_MARKER}.")
        and entry.name.endswith(".tmp")
        and entry.is_file()
        and not entry.is_symlink()
    )


def _validate_temporary_run(directory: Path, token: str, journal_path: Path) -> None:
    """Validate the temporary run directory's legitimate creation states."""
    if not (directory.exists() or directory.is_symlink()):
        return
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(
            f"Refusing to discard the staged run directory {directory}: it is not "
            f"a directory; the journal at {journal_path} is preserved."
        )
    entries = list(directory.iterdir())
    if not entries:
        return
    names = {entry.name for entry in entries}
    if names == {_STAGE_MARKER}:
        if _owner_marker_matches(directory, _STAGE_MARKER, token) is not True:
            raise ValueError(
                f"Refusing to discard the staged run directory {directory}: it "
                f"does not carry the ownership marker recorded in {journal_path}."
            )
        return
    if all(_is_stage_marker_temporary(entry) for entry in entries):
        return
    raise ValueError(
        f"Refusing to discard the staged run directory {directory}: it holds "
        f"unexpected content; the journal at {journal_path} is preserved."
    )


def _validate_run_directory(directory: Path, token: str, journal_path: Path) -> None:
    """Refuse a present run directory that is not a marked tool-owned tree."""
    if not (directory.exists() or directory.is_symlink()):
        return
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(
            f"Refusing to discard the staged run directory {directory}: it is not "
            f"a directory; the journal at {journal_path} is preserved."
        )
    entries = list(directory.iterdir())
    if not entries:
        return
    if _owner_marker_matches(directory, _STAGE_MARKER, token) is True:
        return
    if all(_is_stage_marker_temporary(entry) for entry in entries):
        return
    raise ValueError(
        f"Refusing to discard the staged run directory {directory}: it does "
        f"not carry the ownership marker recorded in {journal_path}."
    )


def _validate_stage_initialization(
    journal: PromotionJournal, journal_path: Path
) -> None:
    """Validate the journal's token-marked run directory and recorded project."""
    run_dir = journal.stage_project.parent
    outer_stage_dir = run_dir.parent
    temporary_run = outer_stage_dir / f".run-{journal.token}"
    if outer_stage_dir.is_symlink() or (
        outer_stage_dir.exists() and not outer_stage_dir.is_dir()
    ):
        raise ValueError(
            "Refusing to discard a staged initialization: the staging path "
            f"{outer_stage_dir} is not a directory; the journal at {journal_path} "
            "is preserved."
        )
    if outer_stage_dir.exists():
        entries = {entry.name for entry in outer_stage_dir.iterdir()}
        unexpected = sorted(entries - {run_dir.name, temporary_run.name})
        if unexpected:
            raise ValueError(
                "Refusing to discard a staged initialization: the staging "
                f"directory {outer_stage_dir} holds unexpected content "
                f"({', '.join(unexpected)}); the journal at {journal_path} is "
                "preserved."
            )
    _validate_temporary_run(temporary_run, journal.token, journal_path)
    _validate_run_directory(run_dir, journal.token, journal_path)
    project = journal.stage_project
    if project.exists() or project.is_symlink():
        if project.is_symlink() or not project.is_dir():
            raise ValueError(
                f"Refusing to discard the staged project {project}: it is not a "
                f"directory; the journal at {journal_path} is preserved."
            )
        if any(project.iterdir()) and journal.staged_identity is None:
            raise ValueError(
                f"Refusing to discard the staged project {project}: it holds "
                f"content without a recorded identity in {journal_path}."
            )
        if (
            journal.staged_identity is not None
            and _stable_identity(project) != journal.staged_identity
        ):
            raise ValueError(
                f"Refusing to discard the staged project {project}: it no longer "
                f"matches the identity recorded in {journal_path}."
            )


def _validate_discarding_state(journal: PromotionJournal, journal_path: Path) -> None:
    """Refuse a discard journal whose recipient or retained state is unexpected."""
    if journal.retained.exists() or journal.retained.is_symlink():
        raise ValueError(
            "Refusing to finish the staged-project discard: the retained directory "
            f"{journal.retained} exists, but the journal at {journal_path} records "
            "that the prior-recipient cleanup completed."
        )
    current_identity = _stable_identity(journal.recipient)
    if current_identity != journal.discard_identity:
        raise ValueError(
            "Refusing to finish the staged-project discard: "
            f"{journal.recipient} is not the exact recipient state recorded when "
            f"the discard began in {journal_path}."
        )
    if (
        journal.recipient.exists() or journal.recipient.is_symlink()
    ) and _published_marker_matches(journal.recipient, journal.token) is False:
        raise ValueError(
            "Refusing to finish the staged-project discard: "
            f"{journal.recipient} carries a different published ownership marker "
            f"from the one recorded in {journal_path}."
        )
