"""Staged-project ownership validation and deletion for iterate promotions.

The staging directory is a reserved sibling of the recipient. A promotion
journal records the staged project path, its rename-stable identity and the
promotion token before the first rename, and the staged project carries the
published ownership marker with that token. A retry therefore deletes only the
marked tree, and only after the staging directory holds nothing else. Before
deletion the verified tree is renamed to a token-named quarantine in the staging
directory, so the tree and its marker stay together and a replacement that
appears at the original staged path after cleanup starts is preserved together
with the journal. A pre-apply cleanup has no journal; it accepts only the
current run's slug directory carrying a readable regular ``quickscale.yml``
whose slug matches, and refuses before deleting anything when another entry is
present.
"""

from .promotion_filesystem import (
    _PUBLISHED_MARKER,
    _published_marker_matches,
    _remove_owned_tree,
    _rename_path,
    _stable_identity,
)
from .promotion_journal import PromotionJournal
from pathlib import Path


def _quarantine_path(stage_dir: Path, staged_name: str, token: str) -> Path:
    """Return the token-named path that holds a verified tree during deletion."""
    return stage_dir / f".{staged_name}.discard-{token}"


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
    unexpected = sorted(entries - {staged.name, quarantine.name})
    if unexpected:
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


def _remove_staged_project(journal: PromotionJournal, journal_path: Path) -> None:
    """Remove the journal-verified staged project and its empty staging directory."""
    staged = journal.stage_project
    stage_dir = staged.parent
    quarantine = _quarantine_path(stage_dir, staged.name, journal.token)
    if staged.exists() or staged.is_symlink():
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
        if _stable_identity(staged) != journal.staged_identity:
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
    if quarantine.exists() or quarantine.is_symlink():
        if quarantine.is_symlink() or not quarantine.is_dir():
            raise ValueError(
                f"Refusing to clear the promotion journal at {journal_path}: the "
                f"staged-project quarantine {quarantine} is not a directory; the "
                "journal is preserved."
            )
        if _stable_identity(quarantine) != journal.staged_identity:
            raise ValueError(
                f"Refusing to clear the promotion journal at {journal_path}: the "
                f"staged-project quarantine {quarantine} no longer matches the "
                "recorded identity; the journal is preserved."
            )
        _remove_owned_tree(
            quarantine,
            marker_name=_PUBLISHED_MARKER,
            token=journal.token,
            expected_identity=journal.staged_identity,
            label="staged project",
        )
    if not (stage_dir.exists() or stage_dir.is_symlink()):
        return
    try:
        stage_dir.rmdir()
    except OSError as exc:
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: the "
            f"staging directory {stage_dir} could not be removed as an empty "
            f"directory: {exc}; the journal is preserved."
        ) from exc
