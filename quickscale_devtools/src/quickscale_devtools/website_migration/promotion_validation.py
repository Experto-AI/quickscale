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
    """Validate the temporary run directory's legitimate creation states.

    The tool creates the directory, writes exactly one marker temporary, and
    renames that file to the final marker before renaming the directory. An
    interrupted marker write therefore leaves exactly one temporary file; an
    interrupted rename leaves the final marker. Anything else - a second
    temporary, both spellings, or unrelated content - is a foreign tree and is
    preserved together with the journal.
    """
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
    if len(entries) == 1 and _is_stage_marker_temporary(entries[0]):
        return
    if any(_is_stage_marker_temporary(entry) for entry in entries):
        raise ValueError(
            f"Refusing to discard the staged run directory {directory}: it holds "
            f"more than one marker temporary or additional content; the journal at "
            f"{journal_path} is preserved."
        )
    raise ValueError(
        f"Refusing to discard the staged run directory {directory}: it holds "
        f"unexpected content; the journal at {journal_path} is preserved."
    )


def _validate_outer_stage(
    run_dir: Path,
    token: str,
    journal_path: Path,
    *,
    allow_temporary_run: bool,
    expected_stage_identity: tuple[int, int] | None,
) -> None:
    """Validate the outer staging directory and its allowed entry names."""
    outer_stage_dir = run_dir.parent
    temporary_run = outer_stage_dir / f".run-{token}"
    if outer_stage_dir.is_symlink() or (
        outer_stage_dir.exists() and not outer_stage_dir.is_dir()
    ):
        raise ValueError(
            "Refusing to remove the staged run directory: the staging path "
            f"{outer_stage_dir} is not a directory; the journal at {journal_path} "
            "is preserved."
        )
    if not outer_stage_dir.exists():
        return
    entries = {entry.name for entry in outer_stage_dir.iterdir()}
    allowed = {run_dir.name}
    if allow_temporary_run:
        allowed.add(temporary_run.name)
    unexpected = sorted(entries - allowed)
    if unexpected:
        raise ValueError(
            "Refusing to remove the staged run directory: the staging "
            f"directory {outer_stage_dir} holds unexpected content "
            f"({', '.join(unexpected)}); the journal at {journal_path} is "
            "preserved."
        )
    if (
        allow_temporary_run
        and run_dir.name in entries
        and temporary_run.name in entries
    ):
        raise ValueError(
            "Refusing to remove the staged run directory: the staging "
            f"directory {outer_stage_dir} holds both the run directory and its "
            f"marker temporary; the journal at {journal_path} is preserved."
        )
    if not entries and expected_stage_identity is not None:
        if _stable_identity(outer_stage_dir) != expected_stage_identity:
            raise ValueError(
                f"Refusing to remove the staging directory {outer_stage_dir}: it no "
                f"longer matches the identity recorded in {journal_path}; the "
                "journal is preserved."
            )
    if allow_temporary_run:
        _validate_temporary_run(temporary_run, token, journal_path)


def _validate_empty_run_identity(
    run_dir: Path,
    journal_path: Path,
    expected_run_identity: tuple[int, int] | None,
) -> None:
    """Require the recorded identity for an empty run directory."""
    if expected_run_identity is None:
        raise ValueError(
            f"Refusing to remove the empty staged run directory {run_dir}: no "
            f"directory identity is recorded in {journal_path}; the journal is "
            "preserved."
        )
    if _stable_identity(run_dir) != expected_run_identity:
        raise ValueError(
            f"Refusing to remove the staged run directory {run_dir}: it no "
            f"longer matches the identity recorded in {journal_path}; the "
            "journal is preserved."
        )


def _validate_run_cleanup_entries(
    run_dir: Path,
    token: str,
    journal_path: Path,
    *,
    allow_staged_entries: bool,
    expected_run_identity: tuple[int, int] | None,
) -> None:
    """Validate the marked run directory's entries before deletion."""
    entries = {entry.name for entry in run_dir.iterdir()}
    if not entries:
        _validate_empty_run_identity(run_dir, journal_path, expected_run_identity)
        return
    marker_state = _owner_marker_matches(run_dir, _STAGE_MARKER, token)
    if marker_state is False:
        raise ValueError(
            f"Refusing to remove the staged run directory {run_dir}: it carries a "
            f"different ownership marker; the journal at {journal_path} is "
            "preserved."
        )
    if marker_state is None:
        raise ValueError(
            f"Refusing to remove the staged run directory {run_dir}: it does not "
            f"carry the ownership marker recorded in {journal_path}; the journal "
            "is preserved."
        )
    if not allow_staged_entries:
        unexpected = sorted(entries - {_STAGE_MARKER})
        if unexpected:
            raise ValueError(
                f"Refusing to remove the staged run directory {run_dir}: it holds "
                f"unexpected content ({', '.join(unexpected)}); the journal at "
                f"{journal_path} is preserved."
            )


def _validate_stage_cleanup_boundary(
    run_dir: Path,
    token: str,
    journal_path: Path,
    *,
    allow_staged_entries: bool,
    allow_temporary_run: bool = False,
    expected_run_identity: tuple[int, int] | None = None,
    expected_stage_identity: tuple[int, int] | None = None,
) -> None:
    """Validate the outer stage and token-owned run directory before deletion.

    Every destructive recovery step and every journal advance calls this first,
    so a foreign run marker, a duplicate temporary or an unexpected outer-stage
    entry is refused while the journal and both trees stay in place. Callers
    that are still discarding a staged project pass ``allow_staged_entries``;
    post-publication cleanup accepts only the final marker or an empty run
    directory. ``allow_temporary_run`` is reserved for initialization, where the
    marker write or the directory rename may have stopped before ``run``
    appeared; every later phase refuses that initialization-only directory.
    """
    _validate_outer_stage(
        run_dir,
        token,
        journal_path,
        allow_temporary_run=allow_temporary_run,
        expected_stage_identity=expected_stage_identity,
    )
    if not (run_dir.exists() or run_dir.is_symlink()):
        return
    if run_dir.is_symlink() or not run_dir.is_dir():
        raise ValueError(
            f"Refusing to remove the staged run directory {run_dir}: it is not a "
            f"directory; the journal at {journal_path} is preserved."
        )
    _validate_run_cleanup_entries(
        run_dir,
        token,
        journal_path,
        allow_staged_entries=allow_staged_entries,
        expected_run_identity=expected_run_identity,
    )


def _validate_staged_project_state(
    journal: PromotionJournal, journal_path: Path
) -> None:
    """Validate the journal-recorded staged project itself."""
    project = journal.stage_project
    if not (project.exists() or project.is_symlink()):
        return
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
    if _published_marker_matches(project, journal.token) is False:
        raise ValueError(
            f"Refusing to discard the staged project {project}: it carries a "
            "different published ownership marker; the journal at "
            f"{journal_path} is preserved."
        )


def _validate_staged_scratch_root(
    run_dir: Path,
    journal: PromotionJournal,
    journal_path: Path,
    scratch_name: str,
) -> None:
    """Validate the token-owned apply scratch root before deletion."""
    scratch_path = run_dir / scratch_name
    if scratch_path.is_symlink() or not scratch_path.is_dir():
        raise ValueError(
            f"Refusing to discard the staged apply scratch root {scratch_path}: it "
            f"is not a directory; the journal at {journal_path} is preserved."
        )
    marker_state = _owner_marker_matches(scratch_path, _STAGE_MARKER, journal.token)
    if marker_state is False:
        raise ValueError(
            f"Refusing to discard the staged apply scratch root {scratch_path}: it "
            f"carries a different ownership marker; the journal at {journal_path} "
            "is preserved."
        )
    if marker_state is None:
        scratch_entries = list(scratch_path.iterdir())
        if not (
            len(scratch_entries) == 1 and _is_stage_marker_temporary(scratch_entries[0])
        ):
            raise ValueError(
                f"Refusing to discard the staged apply scratch root {scratch_path}: "
                f"it holds content without an ownership marker; the journal at "
                f"{journal_path} is preserved."
            )


def _validate_stage_initialization(
    journal: PromotionJournal, journal_path: Path
) -> None:
    """Validate the journal's token-marked run directory and recorded project."""
    run_dir = journal.stage_project.parent
    _validate_stage_cleanup_boundary(
        run_dir,
        journal.token,
        journal_path,
        allow_staged_entries=True,
        allow_temporary_run=True,
        expected_run_identity=journal.run_identity,
        expected_stage_identity=journal.stage_identity,
    )
    _validate_staged_project_state(journal, journal_path)
    if not run_dir.is_dir():
        return
    run_entries = {entry.name for entry in run_dir.iterdir()}
    run_entries.discard(_STAGE_MARKER)
    scratch_name = f".scratch-{journal.token}"
    allowed_entries = {scratch_name}
    project = journal.stage_project
    if project.exists() or project.is_symlink():
        allowed_entries.add(project.name)
    unexpected = sorted(run_entries - allowed_entries)
    if unexpected:
        raise ValueError(
            f"Refusing to discard the staged run directory {run_dir}: it holds "
            f"unexpected content ({', '.join(unexpected)}); the journal at "
            f"{journal_path} is preserved."
        )
    if scratch_name in run_entries:
        _validate_staged_scratch_root(run_dir, journal, journal_path, scratch_name)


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
