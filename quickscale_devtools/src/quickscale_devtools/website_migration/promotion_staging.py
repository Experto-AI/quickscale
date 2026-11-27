"""Staged-project ownership validation and deletion for iterate promotions.

The staging directory is a reserved sibling of the recipient. The promotion
journal is written before the staged project exists and records its path,
rename-stable identity (once available) and token through the initializing,
applying, prepared and published phases. A retry therefore deletes only the
journal-recorded tree, and only after the staging directory holds nothing else.
Before deletion the verified tree is renamed to a token-named quarantine in the
staging directory, so the tree and its marker stay together and a replacement
that appears at the original staged path after cleanup starts is preserved
together with the journal. An unjournaled stage, empty or not, is refused rather than
deleted, so a pre-existing tree is never treated as this tool's.
"""

from .promotion_filesystem import (
    _PUBLISHED_MARKER,
    _RETAINED_MARKER,
    _STAGE_MARKER,
    _owner_marker_matches,
    _published_marker_matches,
    _remove_owner_marker,
    _remove_owned_tree,
    _rename_path,
    _stable_identity,
)
from .promotion_journal import PromotionJournal
from .promotion_validation import _validate_stage_cleanup_boundary
from pathlib import Path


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


def _quarantine_path(stage_dir: Path, staged_name: str, token: str) -> Path:
    """Return the token-named path that holds a verified tree during deletion."""
    return stage_dir / f".{staged_name}.discard-{token}"


def _refuse_unexpected_stage_entries(
    stage_dir: Path,
    staged: Path,
    quarantine: Path,
    entries: set[str],
    journal_path: Path,
) -> None:
    """Refuse a staging directory holding anything but the recorded tree."""
    allowed = {staged.name, quarantine.name, _STAGE_MARKER}
    unexpected = sorted(entries - allowed)
    if not unexpected:
        return
    detail = (
        f"Refusing to clear the promotion journal at {journal_path}: the "
        f"staging directory {stage_dir} holds unexpected content "
        f"({', '.join(unexpected)}); the journal is preserved."
    )
    if staged.name not in entries and quarantine.name not in entries:
        detail = (
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"staged project is no longer at the journal-recorded path "
            f"{staged}, and the staging directory holds unexpected content "
            f"({', '.join(unexpected)}); the journal is preserved."
        )
    raise ValueError(detail)


def _validate_staged_project(
    stage_project: Path,
    staged_identity: tuple[int, int],
    token: str,
    journal_path: Path,
) -> None:
    """Refuse a staging path that is not the journal's owned staged project.

    The checks run before the journal is cleared: the staging directory may
    hold only the journal-recorded staged project or its quarantine, a present
    tree must keep the recorded identity and its published ownership marker,
    and an unproven markerless tree is refused even when it reuses the recorded
    identity. Anything else is preserved with the journal.
    """
    staged = stage_project
    stage_dir = staged.parent
    quarantine = _quarantine_path(stage_dir, staged.name, token)
    if stage_dir.is_symlink() or (stage_dir.exists() and not stage_dir.is_dir()):
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"staging path {stage_dir} is not a directory; the journal is preserved."
        )
    if not stage_dir.exists():
        return
    entries = {entry.name for entry in stage_dir.iterdir()}
    _refuse_unexpected_stage_entries(
        stage_dir, staged, quarantine, entries, journal_path
    )
    if staged.name in entries and quarantine.name in entries:
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: both the "
            f"staged project {staged} and its quarantine {quarantine} exist; the "
            "journal is preserved."
        )
    candidate = staged if staged.name in entries else quarantine
    if candidate.name not in entries:
        return
    if candidate.is_symlink() or not candidate.is_dir():
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"journal-recorded staged project {candidate} is not a directory; the "
            "journal is preserved."
        )
    if _stable_identity(candidate) != staged_identity:
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"journal-recorded staged project {candidate} no longer matches its "
            "recorded identity; the journal is preserved."
        )
    marker_state = _published_marker_matches(candidate, token)
    if marker_state is False:
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"journal-recorded staged project {candidate} carries a different "
            "ownership marker; the journal is preserved."
        )
    if marker_state is None and any(candidate.iterdir()):
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"journal-recorded staged project {candidate} is not empty and has no "
            "published ownership marker; the journal is preserved."
        )
    if marker_state is None and candidate == staged and staged.name in entries:
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"journal-recorded staged project {staged} is empty and has no "
            "published ownership marker; the journal is preserved."
        )


def _move_staged_project_to_quarantine(
    staged: Path,
    quarantine: Path,
    staged_identity: tuple[int, int],
    journal: PromotionJournal,
    journal_path: Path,
) -> None:
    """Verify the recorded staged tree and move it into its quarantine."""
    if quarantine.exists() or quarantine.is_symlink():
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: both "
            f"the staged project {staged} and its quarantine {quarantine} exist; "
            "the journal is preserved."
        )
    if staged.is_symlink() or not staged.is_dir():
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"journal-recorded staged project {staged} is not a directory; the "
            "journal is preserved."
        )
    if _stable_identity(staged) != staged_identity:
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"journal-recorded staged project {staged} no longer matches its "
            "recorded identity; the journal is preserved."
        )
    if _published_marker_matches(staged, journal.token) is not True:
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"journal-recorded staged project {staged} carries no published "
            "ownership marker; the journal is preserved."
        )
    _rename_path(staged, quarantine)


def _remove_staged_quarantine(
    quarantine: Path,
    staged_identity: tuple[int, int],
    journal: PromotionJournal,
    journal_path: Path,
) -> None:
    """Remove one verified quarantine through its marker-last deletion."""
    if quarantine.is_symlink() or not quarantine.is_dir():
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"staged-project quarantine {quarantine} is not a directory; the "
            "journal is preserved."
        )
    if _stable_identity(quarantine) != staged_identity:
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"staged-project quarantine {quarantine} no longer matches the "
            "recorded identity; the journal is preserved."
        )
    _remove_owned_tree(
        quarantine,
        marker_name=_PUBLISHED_MARKER,
        token=journal.token,
        expected_identity=staged_identity,
        label="staged project",
    )


def _validate_empty_outer_stage_identity(
    outer_stage_dir: Path,
    journal_path: Path,
    expected_identity: tuple[int, int] | None,
) -> None:
    """Require the recorded identity for an empty outer staging directory."""
    if expected_identity is None:
        # The creation window can leave an empty outer stage before the journal
        # records its identity. Removing an empty directory loses no bytes.
        return
    if _stable_identity(outer_stage_dir) != expected_identity:
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"empty staging directory {outer_stage_dir} no longer matches its "
            "recorded identity; the journal is preserved."
        )


def _remove_empty_run_directory(
    stage_dir: Path,
    journal_path: Path,
    token: str,
    expected_identity: tuple[int, int] | None = None,
    expected_stage_identity: tuple[int, int] | None = None,
) -> None:
    """Remove the token-marked run directory and the outer staging directory."""
    outer_stage_dir = stage_dir.parent
    if outer_stage_dir.exists() or outer_stage_dir.is_symlink():
        entries = {entry.name for entry in outer_stage_dir.iterdir()} - {stage_dir.name}
        if entries:
            raise ValueError(
                f"Refusing to clear the promotion journal at {journal_path}: the "
                f"staging directory {outer_stage_dir} holds unexpected content "
                f"({', '.join(sorted(entries))}); the journal is preserved."
            )
    if not (stage_dir.exists() or stage_dir.is_symlink()):
        if outer_stage_dir.exists() or outer_stage_dir.is_symlink():
            _validate_empty_outer_stage_identity(
                outer_stage_dir, journal_path, expected_stage_identity
            )
            try:
                outer_stage_dir.rmdir()
            except OSError as exc:
                raise ValueError(
                    f"Refusing to clear the promotion journal at {journal_path}: "
                    f"the staging directory {outer_stage_dir} could not be removed "
                    f"as an empty directory: {exc}; the journal is preserved."
                ) from exc
        return
    if not any(stage_dir.iterdir()):
        if expected_identity is None:
            raise ValueError(
                f"Refusing to clear the promotion journal at {journal_path}: the "
                f"empty staged run directory {stage_dir} has no recorded identity; "
                "the journal is preserved."
            )
        if _stable_identity(stage_dir) != expected_identity:
            raise ValueError(
                f"Refusing to clear the promotion journal at {journal_path}: the "
                f"empty staged run directory {stage_dir} no longer matches its "
                "recorded identity; the journal is preserved."
            )
    marker_state = _owner_marker_matches(stage_dir, _STAGE_MARKER, token)
    if marker_state is False:
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"staged run directory {stage_dir} carries a different ownership "
            "marker; the journal is preserved."
        )
    if marker_state is True:
        _remove_owner_marker(stage_dir, _STAGE_MARKER)
    try:
        stage_dir.rmdir()
    except OSError as exc:
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"token-bound run directory {stage_dir} could not be removed as an "
            f"empty directory: {exc}; the journal is preserved."
        ) from exc
    outer_stage_dir = stage_dir.parent
    if outer_stage_dir.exists() or outer_stage_dir.is_symlink():
        _validate_empty_outer_stage_identity(
            outer_stage_dir, journal_path, expected_stage_identity
        )
        try:
            outer_stage_dir.rmdir()
        except OSError as exc:
            raise ValueError(
                f"Refusing to clear the promotion journal at {journal_path}: the "
                f"staging directory {outer_stage_dir} could not be removed as an "
                f"empty directory: {exc}; the journal is preserved."
            ) from exc


def _remove_staged_project(journal: PromotionJournal, journal_path: Path) -> None:
    """Remove the journal-verified staged project and its empty staging directory."""
    staged = journal.stage_project
    stage_dir = staged.parent
    staged_identity = journal.staged_identity
    if staged_identity is None:
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: it "
            "records no staged project; the journal is preserved."
        )
    _validate_stage_cleanup_boundary(
        stage_dir,
        journal.token,
        journal_path,
        allow_staged_entries=True,
        expected_run_identity=journal.run_identity,
        expected_stage_identity=journal.stage_identity,
    )
    quarantine = _quarantine_path(stage_dir, staged.name, journal.token)
    if staged.exists() or staged.is_symlink():
        _move_staged_project_to_quarantine(
            staged, quarantine, staged_identity, journal, journal_path
        )
    if quarantine.exists() or quarantine.is_symlink():
        _remove_staged_quarantine(quarantine, staged_identity, journal, journal_path)
    _remove_empty_run_directory(
        stage_dir,
        journal_path,
        journal.token,
        journal.run_identity,
        journal.stage_identity,
    )
