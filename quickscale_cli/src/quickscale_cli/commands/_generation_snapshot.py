"""Target and backup snapshots for apply's staged publication.

Implementation detail of :mod:`quickscale_cli.commands._generation_private`;
these helpers prove the admitted target and its backup have not changed while
the project was rendered, backed up or moved.
"""

from __future__ import annotations

import os
from pathlib import Path

import click

import quickscale_cli.commands._config_write as _config_write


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


def _replaced_config_entry(output_path: Path, preserved: Path) -> str | None:
    """Return the in-target entry the config writer replaces, if any."""
    try:
        target = preserved.resolve() if preserved.is_symlink() else preserved
        return target.relative_to(output_path).as_posix()
    except OSError, ValueError:
        return None


def _preserved_link_still_resolves(
    preserved: Path,
    entry: Path,
    admitted: dict[str, tuple[int, int]],
) -> bool:
    """Return whether a symlinked preserved path still points at *entry* unchanged."""
    if not preserved.is_symlink():
        return True
    try:
        return (
            os.lstat(preserved).st_ino == admitted[preserved.name][1]
            and preserved.resolve() == entry
        )
    except KeyError, OSError:
        return False


def _admit_replaced_config_entry(
    output_path: Path,
    snapshot: tuple[tuple[str, int, int], ...],
    preserved: Path | None,
    expected_text: str | None,
    expected_identity: tuple[int, int] | None,
) -> tuple[tuple[str, int, int], ...]:
    """Admit only the config owner's own atomic replacement of the preserved YAML.

    The desired-config writer publishes its text with one ``os.replace``, so
    the replaced entry keeps its path but takes a new identity.  That entry is
    the preserved path itself, or the resolved referent of a symlinked
    preserved path (inside the target).  The replacement is admitted only when
    every other entry still matches the admission snapshot, the replaced entry
    is the regular file carrying both the identity and the text the config
    owner reported writing, and a symlinked preserved path still resolves to
    it with its own identity unchanged; anything else leaves the snapshot
    unchanged so the ordinary refusal fires.
    """
    if preserved is None or expected_text is None or expected_identity is None:
        return snapshot
    relative = _replaced_config_entry(output_path, preserved)
    if relative is None:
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
        if entry.is_symlink():
            return snapshot
        _, text = _config_write._read_regular_text(
            entry, expected_identity=expected_identity
        )
    except (
        _config_write._ChangedDesiredFile,
        _config_write._NonRegularDesiredFile,
        _config_write._UndecodableDesiredFile,
        OSError,
    ):
        return snapshot
    if text != expected_text:
        return snapshot
    if not _preserved_link_still_resolves(preserved, entry, admitted):
        return snapshot
    admitted[relative] = current[relative]
    return tuple(
        sorted((name, device, inode) for name, (device, inode) in admitted.items())
    )


def _preserved_config_paths(
    output_path: Path,
    preserve_config: Path | None,
) -> frozenset[str]:
    """Return the target-relative config entries the swap keeps in place.

    The requested path is preserved, together with every target-root entry of
    its symlink chain and the resolved target-root referent, so the chain stays
    valid through the backup and the staged move.  An entry below a target-root
    directory is refused before mutation because the swap moves whole
    directories and cannot preserve one nested entry inside them.
    """
    if preserve_config is None:
        return frozenset()
    try:
        root = output_path.resolve()
    except OSError, RuntimeError:
        root = output_path
    names = {preserve_config.name}
    chain = _config_link_chain(root, preserve_config)
    if chain is not None:
        names.update(chain)
    return frozenset(names)


def _config_link_chain(output_path: Path, config_path: Path) -> set[str] | None:
    """Return the target-root entries of a config symlink chain.

    Each hop's parent directory is resolved first, so a link reached through a
    symlinked directory is preserved under its real target-root name.  The
    final referent is the fully resolved path.  Returns ``None`` when the chain
    cannot be followed, so only the requested path is preserved.
    """
    names: set[str] = set()
    current = config_path
    seen: set[str] = set()
    for _ in range(40):
        if not current.is_symlink():
            break
        try:
            link_text = os.readlink(current)
            entry = current.parent.resolve() / current.name
        except OSError:
            return None
        relative = _top_level_entry(output_path, entry)
        if relative is not None:
            names.add(relative)
        next_path = (
            Path(link_text) if os.path.isabs(link_text) else current.parent / link_text
        )
        _add_chain_directory_symlinks(names, output_path, next_path)
        current = Path(os.path.normpath(str(next_path)))
        key = str(current)
        if key in seen:
            return None
        seen.add(key)
    else:
        raise click.ClickException(
            "The desired configuration symlink chain is too long to preserve: "
            f"{output_path}. Move it outside the project or shorten the chain. "
            "No project files were changed."
        )
    try:
        referent = current.resolve()
    except OSError, RuntimeError:
        return None
    relative = _top_level_entry(output_path, referent)
    if relative is not None:
        names.add(relative)
    return names


def _add_chain_directory_symlinks(
    names: set[str], output_path: Path, path: Path
) -> None:
    """Add every in-target target-root symlink the path resolution visits."""
    _walk_resolution(names, output_path, path, 0)


def _walk_resolution(
    names: set[str], output_path: Path, path: Path, depth: int
) -> None:
    """Resolve *path* in component order, adding each target-root symlink.

    Components are visited shallowest first, so a symlink reached through an
    earlier symlink is still recorded before its own target is followed.  A
    chain beyond the bound is refused instead of silently truncating the set.
    """
    if depth > 20:
        raise click.ClickException(
            "The desired configuration symlink chain is too deep to preserve: "
            f"{output_path}. Move it outside the project or shorten the chain. "
            "No project files were changed."
        )
    parts = path.parts
    current = Path(parts[0])
    for index in range(1, len(parts)):
        current = current / parts[index]
        if not current.is_symlink():
            continue
        _add_root_symlink(names, output_path, current)
        try:
            link_text = os.readlink(current)
        except OSError:
            return
        target = (
            Path(link_text) if os.path.isabs(link_text) else current.parent / link_text
        )
        remaining = Path(*parts[index + 1 :]) if index + 1 < len(parts) else Path()
        _walk_resolution(
            names,
            output_path,
            Path(os.path.normpath(str(target))) / remaining,
            depth + 1,
        )
        return


def _add_root_symlink(names: set[str], output_path: Path, link_path: Path) -> None:
    """Add *link_path* when it is a target-root symlink."""
    try:
        entry = link_path.parent.resolve() / link_path.name
        relative = entry.relative_to(output_path)
    except OSError, RuntimeError, ValueError:
        return
    if len(relative.parts) == 1:
        names.add(relative.parts[0])


def _top_level_entry(output_path: Path, path: Path) -> str | None:
    """Return the target-root name for *path*, refusing a nested entry."""
    try:
        relative = path.relative_to(output_path)
    except ValueError:
        return None
    if not relative.parts:
        return None
    if len(relative.parts) != 1:
        raise click.ClickException(
            "The desired configuration link resolves inside the apply target "
            f"at {relative.as_posix()}; keep its referent at the target root "
            "or outside the project. No project files were changed."
        )
    return relative.as_posix()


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
    preserved_names: frozenset[str],
) -> None:
    """Refuse a preserved configuration or referent replaced after admission."""
    if not preserved_names:
        return
    expected = {path: (device, inode) for path, device, inode in snapshot}
    for name in sorted(preserved_names):
        identity = expected.get(name)
        if identity is None:
            continue
        try:
            info = os.lstat(output_path / name)
        except OSError as error:
            raise click.ClickException(
                f"Failed to inspect the apply target {output_path}: {error}"
            ) from error
        if (info.st_dev, info.st_ino) != identity:
            raise _BackupChangedError(
                "The apply target changed while apply backed it up: "
                f"{output_path}. Re-run 'quickscale apply'."
            )


def _verify_backup_paths(
    backup_dir: Path,
    output_path: Path,
    snapshot: tuple[tuple[str, int, int], ...],
    preserved_names: frozenset[str],
) -> None:
    """Prove the backup holds exactly the admitted inodes, no later arrival."""
    _verify_preserved_entry_identity(output_path, snapshot, preserved_names)
    expected = {path: (dev, ino) for path, dev, ino in snapshot}
    expected.pop(".quickscale", None)
    expected.pop(".quickscale/state.lock", None)
    for name in preserved_names:
        expected.pop(name, None)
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
    allowed_top = {".quickscale", *preserved_names}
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
