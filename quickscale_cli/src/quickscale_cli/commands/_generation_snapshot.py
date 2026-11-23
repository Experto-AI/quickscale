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


def _admit_replaced_config_entry(
    output_path: Path,
    snapshot: tuple[tuple[str, int, int], ...],
    preserved: Path | None,
    expected_text: str | None,
    expected_identity: tuple[int, int] | None,
) -> tuple[tuple[str, int, int], ...]:
    """Admit only the config owner's own atomic replacement of the preserved YAML.

    The desired-config writer publishes its text with one ``os.replace``, so
    the preserved configuration keeps its path but takes a new identity.  The
    replacement is admitted only when every other entry still matches the
    admission snapshot and the current file is the regular file carrying both
    the identity and the text the config owner reported writing; anything else
    leaves the snapshot unchanged so the ordinary refusal fires.
    """
    if preserved is None or expected_text is None or expected_identity is None:
        return snapshot
    try:
        relative = preserved.relative_to(output_path).as_posix()
    except ValueError:
        return snapshot
    current = {
        name: (device, inode)
        for name, device, inode in _target_entry_snapshot(output_path)
    }
    admitted = {name: (device, inode) for name, device, inode in snapshot}
    if set(current) != set(admitted):
        return snapshot
    changed = {
        name for name, identity in current.items() if admitted.get(name) != identity
    }
    if changed != {relative}:
        return snapshot
    if current[relative] != expected_identity:
        return snapshot
    entry = output_path / relative
    try:
        if entry.is_symlink() or not entry.is_file():
            return snapshot
        if entry.read_text(encoding="utf-8") != expected_text:
            return snapshot
    except OSError:
        return snapshot
    admitted[relative] = current[relative]
    return tuple(
        sorted((name, device, inode) for name, (device, inode) in admitted.items())
    )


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


def _verify_preserved_entry_identity(
    output_path: Path,
    snapshot: tuple[tuple[str, int, int], ...],
    preserved_name: str | None,
) -> None:
    """Refuse a preserved configuration replaced after its admitted identity."""
    if preserved_name is None:
        return
    expected = {path: (device, inode) for path, device, inode in snapshot}.get(
        preserved_name
    )
    if expected is None:
        return
    try:
        info = os.lstat(output_path / preserved_name)
    except OSError as error:
        raise click.ClickException(
            f"Failed to inspect the apply target {output_path}: {error}"
        ) from error
    if (info.st_dev, info.st_ino) != expected:
        raise _BackupChangedError(
            "The apply target changed while apply backed it up: "
            f"{output_path}. Re-run 'quickscale apply'."
        )


def _verify_backup_paths(
    backup_dir: Path,
    output_path: Path,
    snapshot: tuple[tuple[str, int, int], ...],
    preserved_name: str | None,
) -> None:
    """Prove the backup holds exactly the admitted inodes, no later arrival."""
    _verify_preserved_entry_identity(output_path, snapshot, preserved_name)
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
