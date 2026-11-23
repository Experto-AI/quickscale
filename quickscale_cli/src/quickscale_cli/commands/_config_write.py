"""Atomic desired-configuration writes.

Implementation detail of :mod:`quickscale_cli.commands._config`; the plan
flows and apply's normalization publish ``quickscale.yml`` through this one
owner, which stages beside the destination and replaces it in one step.
"""

from __future__ import annotations

import errno
import os
import secrets
import stat
from pathlib import Path
from typing import NamedTuple

import click

import quickscale_core.schema.config_schema as _config_schema


class _WrittenDesiredConfig(NamedTuple):
    """The text and target identity installed by one desired-config write."""

    text: str
    identity: tuple[int, int]


def _copy_posix_acl(source: Path, staged: Path) -> None:
    """Match the stage's access ACL to the source, or refuse before publication.

    A source without an access ACL clears an ACL the stage inherited from a
    directory default ACL, so the replacement never grants a named entry the
    original file did not have.
    """
    if not hasattr(os, "getxattr") or not hasattr(os, "setxattr"):
        return
    absent = {
        getattr(errno, name)
        for name in ("ENODATA", "ENOTSUP", "EOPNOTSUPP")
        if hasattr(errno, name)
    }
    try:
        access_acl = os.getxattr(source, "system.posix_acl_access")
    except OSError as error:
        if error.errno in absent:
            _clear_posix_acl(source, staged, absent)
            return
        raise click.ClickException(
            f"Refusing to replace {source}: its access ACL cannot be read: {error}"
        ) from error
    try:
        os.setxattr(staged, "system.posix_acl_access", access_acl)
    except OSError as error:
        raise click.ClickException(
            f"Refusing to replace {source}: its access ACL cannot be preserved: {error}"
        ) from error


def _clear_posix_acl(source: Path, staged: Path, absent: set[int]) -> None:
    """Remove an access ACL the stage inherited when the source has none."""
    if not hasattr(os, "removexattr"):
        return
    try:
        os.removexattr(staged, "system.posix_acl_access")
    except OSError as error:
        if error.errno in absent:
            return
        raise click.ClickException(
            f"Refusing to replace {source}: its access ACL cannot be cleared: {error}"
        ) from error


def _create_stage(directory: Path, name: str, mode: int) -> tuple[int, Path]:
    """Create a fresh sibling stage with the caller's creation mode."""
    for _ in range(100):
        candidate = directory / f".{name[:32]}.{secrets.token_hex(8)}.tmp"
        try:
            descriptor = os.open(
                candidate,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                mode,
            )
        except FileExistsError:
            continue
        return descriptor, candidate
    raise click.ClickException(
        f"Failed to create a staging file beside {name} in {directory}"
    )


def _write_desired_config(
    config_path: Path,
    content: str,
    *,
    expected_source: str | None = None,
    expected_identity: tuple[int, int] | None = None,
    expect_absent: bool = False,
) -> _WrittenDesiredConfig:
    """Publish desired YAML without truncating the previous file on failure.

    The text is checked by :func:`validate_config` and staged in a sibling
    temporary file created with ordinary-create permission semantics, so a
    failed write or replacement leaves the destination's prior bytes intact
    and removes the staging file.  The stage is fully prepared (readable for
    its parser check, ownership, access ACL and final mode) before the final
    destination proof, which is the last read before the one replacement.

    With *expected_source* or *expected_identity*, a destination changed after
    the caller inspected it refuses instead of being overwritten.  With
    *expect_absent*, a destination that appeared after the caller confirmed
    absence refuses.  A writer that changes the path between the completed
    proof and the rename is a known limit of path-based atomic replacement.
    A symlinked destination keeps its link: the resolved target is replaced,
    and retargeting the link during the write refuses.

    Returns:
        The text written and the installed target's device and inode identity.
    """
    try:
        _config_schema.validate_config(content)
    except _config_schema.ConfigValidationError as error:
        raise click.ClickException(
            f"Refusing to write an invalid desired configuration to "
            f"{config_path}: {error}"
        ) from error

    symlinked = config_path.is_symlink()
    target = config_path.resolve() if symlinked else config_path
    try:
        destination = target.stat()
    except FileNotFoundError:
        destination = None
    changed = click.ClickException(
        "The desired configuration changed while it was being written: "
        f"{config_path}. Re-run the command."
    )
    if expect_absent and destination is not None:
        raise changed
    if destination is not None and not stat.S_ISREG(destination.st_mode):
        raise click.ClickException(
            f"Refusing to replace a non-regular desired configuration: {config_path}"
        )
    if destination is not None and not os.access(target, os.W_OK):
        raise click.ClickException(
            f"Refusing to replace the read-only desired configuration: {config_path}"
        )
    if expected_source is not None and destination is None:
        raise changed
    descriptor, temporary_path = _create_stage(
        target.parent,
        target.name,
        0o600 if destination is not None else 0o666,
    )
    stage_mode = os.fstat(descriptor).st_mode & 0o777
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        # The stage may be write-only under a restrictive umask; this run must
        # reopen it through the same parser, then publish the final policy.
        temporary_path.chmod(0o600)
        _config_schema.validate_config(temporary_path.read_text(encoding="utf-8"))
        if destination is not None:
            try:
                os.chown(temporary_path, destination.st_uid, destination.st_gid)
            except OSError as error:
                raise click.ClickException(
                    f"Refusing to replace {config_path}: its ownership cannot "
                    f"be preserved: {error}"
                ) from error
            _copy_posix_acl(target, temporary_path)
            temporary_path.chmod(destination.st_mode & 0o777)
        else:
            # Restore the mode ordinary creation produced, including a
            # directory default ACL's mask, instead of the umask default.
            temporary_path.chmod(stage_mode)
        staged = temporary_path.stat()
        identity = (staged.st_dev, staged.st_ino)
        _verify_destination_before_replace(
            config_path,
            target,
            destination,
            expected_source,
            expected_identity,
            expect_absent,
            symlinked,
        )
        os.replace(temporary_path, target)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise
    return _WrittenDesiredConfig(text=content, identity=identity)


def _verify_destination_before_replace(
    config_path: Path,
    target: Path,
    destination: os.stat_result | None,
    expected_source: str | None,
    expected_identity: tuple[int, int] | None,
    expect_absent: bool,
    symlinked: bool,
) -> None:
    """Prove the destination is unchanged immediately before the replacement."""
    changed = click.ClickException(
        "The desired configuration changed while it was being written: "
        f"{config_path}. Re-run the command."
    )
    if expect_absent:
        if os.path.lexists(config_path):
            raise changed
        return
    if destination is None:
        if expected_identity is not None or os.path.lexists(target):
            raise changed
        return
    try:
        if config_path.is_symlink() != symlinked:
            raise changed
        if symlinked and config_path.resolve() != target:
            raise changed
        final = os.lstat(target)
    except OSError as error:
        raise changed from error
    destination_identity = (destination.st_dev, destination.st_ino)
    destination_permissions = (
        destination.st_mode & 0o777,
        destination.st_uid,
        destination.st_gid,
    )
    if (
        not stat.S_ISREG(final.st_mode)
        or (final.st_dev, final.st_ino) != destination_identity
        or (expected_identity is not None and expected_identity != destination_identity)
    ):
        raise changed
    if expected_source is None:
        return
    try:
        with target.open(encoding="utf-8") as handle:
            live = os.fstat(handle.fileno())
            live_text = handle.read()
        if config_path.is_symlink() != symlinked:
            raise changed
        if symlinked and config_path.resolve() != target:
            raise changed
        after = os.lstat(target)
    except OSError as error:
        raise changed from error
    live_permissions = (live.st_mode & 0o777, live.st_uid, live.st_gid)
    after_permissions = (after.st_mode & 0o777, after.st_uid, after.st_gid)
    if (
        live_text != expected_source
        or (live.st_dev, live.st_ino) != destination_identity
        or (after.st_dev, after.st_ino) != destination_identity
        or (after.st_size, after.st_mtime_ns) != (live.st_size, live.st_mtime_ns)
        or live_permissions != destination_permissions
        or after_permissions != destination_permissions
    ):
        raise changed
