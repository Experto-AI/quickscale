"""Target and backup snapshots for apply's staged publication.

Implementation detail of :mod:`quickscale_cli.commands._generation_private`;
these helpers prove the admitted target and its backup have not changed while
the project was rendered, backed up or moved.
"""

from __future__ import annotations

import os
from pathlib import Path

import click


class _BackupChangedError(click.ClickException):
    """The backup no longer matches the admitted entries; restore from it."""


def _target_entry_snapshot(
    output_path: Path,
) -> tuple[tuple[str, int, int], ...]:
    """Return every admitted target entry's relative path and inode identity."""

    def _raise_walk_error(error: OSError) -> None:
        raise error

    entries: list[tuple[str, int, int]] = []
    try:
        for directory, dirnames, filenames in os.walk(
            output_path,
            followlinks=False,
            onerror=_raise_walk_error,
        ):
            base = Path(directory)
            for name in filenames + dirnames:
                path = base / name
                info = os.lstat(path)
                entries.append(
                    (
                        str(path.relative_to(output_path)),
                        info.st_dev,
                        info.st_ino,
                    )
                )
    except OSError as error:
        raise click.ClickException(
            f"Failed to inspect the apply target {output_path}: {error}"
        ) from error
    return tuple(sorted(entries))


def _tree_identities(root: Path) -> dict[str, tuple[int, int]]:
    """Return every entry path below *root* and its inode identity."""

    def _raise_walk_error(error: OSError) -> None:
        raise error

    identities: dict[str, tuple[int, int]] = {}
    for directory, dirnames, filenames in os.walk(
        root,
        followlinks=False,
        onerror=_raise_walk_error,
    ):
        base = Path(directory)
        for name in filenames + dirnames:
            path = base / name
            info = os.lstat(path)
            identities[str(path.relative_to(root))] = (
                info.st_dev,
                info.st_ino,
            )
    return identities


def _tree_paths(root: Path) -> tuple[str, ...]:
    """Return every entry path below *root*, failing on an unreadable subtree."""

    def _raise_walk_error(error: OSError) -> None:
        raise error

    paths: list[str] = []
    for directory, dirnames, filenames in os.walk(
        root,
        followlinks=False,
        onerror=_raise_walk_error,
    ):
        base = Path(directory)
        for name in filenames + dirnames:
            paths.append(str((base / name).relative_to(root)))
    return tuple(sorted(paths))


def _verify_backup_paths(
    backup_dir: Path,
    output_path: Path,
    snapshot: tuple[tuple[str, int, int], ...],
    preserved_name: str | None,
) -> None:
    """Prove the backup holds exactly the admitted inodes, no later arrival."""
    expected = {path: (dev, ino) for path, dev, ino in snapshot}
    expected.pop(".quickscale", None)
    expected.pop(".quickscale/state.lock", None)
    if preserved_name is not None:
        expected.pop(preserved_name, None)
    try:
        actual = _tree_identities(backup_dir)
    except OSError as error:
        raise click.ClickException(
            f"Failed to inspect the backup of {output_path}: {error}"
        ) from error
    actual.pop(".quickscale", None)
    if actual != expected:
        raise _BackupChangedError(
            "The apply target changed while apply backed it up: "
            f"{output_path}. Re-run 'quickscale apply'."
        )
    allowed_top = {".quickscale"}
    if preserved_name is not None:
        allowed_top.add(preserved_name)
    try:
        residual = list(output_path.iterdir())
        state_residual = (
            list((output_path / ".quickscale").iterdir())
            if (output_path / ".quickscale").is_dir()
            else []
        )
    except OSError as error:
        raise click.ClickException(
            f"Failed to inspect the apply target {output_path}: {error}"
        ) from error
    if any(entry.name not in allowed_top for entry in residual) or any(
        entry.name != "state.lock" for entry in state_residual
    ):
        raise _BackupChangedError(
            "The apply target changed while apply backed it up: "
            f"{output_path}. Re-run 'quickscale apply'."
        )


def _verify_target_entry_snapshot(
    output_path: Path,
    snapshot: tuple[tuple[str, int, int], ...],
) -> None:
    """Refuse when an entry arrived while the project was rendered."""
    if _target_entry_snapshot(output_path) != snapshot:
        raise click.ClickException(
            "The apply target changed while apply prepared its publication: "
            f"{output_path}. Re-run 'quickscale apply'."
        )
