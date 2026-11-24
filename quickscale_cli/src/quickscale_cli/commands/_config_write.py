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

_ACL_ABSENT_ERRNOS = frozenset(
    getattr(errno, name)
    for name in ("ENODATA", "ENOTSUP", "EOPNOTSUPP")
    if hasattr(errno, name)
)
_ACL_UNSUPPORTED = object()


class _WrittenDesiredConfig(NamedTuple):
    """The text and target identity installed by one desired-config write."""

    text: str
    identity: tuple[int, int]


class _LinkBinding(NamedTuple):
    """A symlinked destination inspected before a write.

    ``identity`` is the link's own device and inode, ``target`` its link text
    and ``referent`` the path it resolved to at inspection time.  The three
    fields let a later proof refuse a retargeted link, and
    ``referent_absent`` records that the inspected referent did not exist, so
    a referent created after inspection is never overwritten.
    """

    identity: tuple[int, int]
    target: str
    referent: Path
    referent_absent: bool


class _NonRegularDesiredFile(Exception):
    """The desired path is a FIFO, device or directory, not a regular file."""


class _UndecodableDesiredFile(Exception):
    """The desired file is regular but its bytes are not UTF-8."""

    def __init__(self, info: os.stat_result) -> None:
        self.info = info
        super().__init__("the desired configuration is not UTF-8")


class _ChangedDesiredFile(Exception):
    """The opened regular file is not the identity the caller expects."""


def _changed(config_path: Path) -> click.ClickException:
    """Return the refusal for a destination changed after its inspection."""
    return click.ClickException(
        "The desired configuration changed while it was being written: "
        f"{config_path}. Re-run the command."
    )


def _link_binding_matches(config_path: Path, binding: _LinkBinding) -> bool:
    """Return whether *config_path* is still the inspected symlink."""
    try:
        info = os.lstat(config_path)
        if not stat.S_ISLNK(info.st_mode):
            return False
        if (info.st_dev, info.st_ino) != binding.identity:
            return False
        if os.readlink(config_path) != binding.target:
            return False
        return config_path.resolve() == binding.referent
    except OSError, RuntimeError:
        return False


def _verify_link_binding(config_path: Path, expected_link: _LinkBinding | None) -> None:
    """Refuse a symlink retargeted after the caller inspected it."""
    if expected_link is not None and not _link_binding_matches(
        config_path, expected_link
    ):
        raise _changed(config_path)


def _read_regular_text(
    path: Path,
    *,
    expected_identity: tuple[int, int] | None = None,
) -> tuple[os.stat_result, str]:
    """Read one regular file through a nonblocking descriptor.

    The descriptor is checked for a regular file, and against
    *expected_identity* when given, before any read, so a path that became a
    FIFO, device or different file after the caller last inspected it is
    refused without blocking or reading foreign bytes.

    Raises:
        _NonRegularDesiredFile: When the opened entry is not a regular file.
        _ChangedDesiredFile: When the opened file is not *expected_identity*.
        _UndecodableDesiredFile: When the file's bytes are not UTF-8.
        OSError: When the path cannot be opened or read.
    """
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise _NonRegularDesiredFile(str(path))
        if expected_identity is not None and (
            (info.st_dev, info.st_ino) != expected_identity
        ):
            raise _ChangedDesiredFile(str(path))
        with os.fdopen(descriptor, "r", encoding="utf-8", newline="") as handle:
            descriptor = -1
            try:
                return info, handle.read()
            except UnicodeError as error:
                raise _UndecodableDesiredFile(info) from error
    finally:
        if descriptor != -1:
            os.close(descriptor)


def _read_access_acl(path: Path) -> bytes | None:
    """Return a file's access ACL bytes, or ``None`` when it carries none."""
    try:
        return os.getxattr(path, "system.posix_acl_access")
    except OSError as error:
        if error.errno in _ACL_ABSENT_ERRNOS:
            return None
        raise


def _copy_posix_acl(source: Path, staged: Path) -> bytes | None | object:
    """Copy the source's access ACL to the stage, or refuse before publication.

    A source without an access ACL clears an ACL the stage inherited from a
    directory default ACL, so the replacement never grants a named entry the
    original file did not have.

    Returns:
        The ACL the stage now carries: its bytes, ``None`` when the source has
        no access ACL, or ``_ACL_UNSUPPORTED`` when extended attributes are
        unavailable, so the final proof can require the same ACL again.
    """
    if not hasattr(os, "getxattr") or not hasattr(os, "setxattr"):
        return _ACL_UNSUPPORTED
    try:
        access_acl = os.getxattr(source, "system.posix_acl_access")
    except OSError as error:
        if error.errno in _ACL_ABSENT_ERRNOS:
            _clear_posix_acl(source, staged)
            return None
        raise click.ClickException(
            f"Refusing to replace {source}: its access ACL cannot be read: {error}"
        ) from error
    try:
        os.setxattr(staged, "system.posix_acl_access", access_acl)
    except OSError as error:
        raise click.ClickException(
            f"Refusing to replace {source}: its access ACL cannot be preserved: {error}"
        ) from error
    return access_acl


def _clear_posix_acl(source: Path, staged: Path) -> None:
    """Remove an access ACL the stage inherited when the source has none."""
    if not hasattr(os, "removexattr"):
        return
    try:
        os.removexattr(staged, "system.posix_acl_access")
    except OSError as error:
        if error.errno in _ACL_ABSENT_ERRNOS:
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


def _link_requires_directory(link_text: str) -> bool:
    """Return whether a link target's trailing syntax requires a directory."""
    return link_text.endswith(os.sep) or link_text.endswith(f"{os.sep}.")


def _link_target_reaches(config_path: Path, leaf: Path) -> bool:
    """Return whether creating *leaf* makes the original link path resolve.

    The link target is walked in component order: every component before the
    leaf must be an existing directory, symlinks are followed before ``..`` is
    applied, and the leaf itself may be absent.  This is the kernel pathname
    rule a lexical ``resolve()`` cannot express for a missing prefix
    (``missing/../x``).
    """
    try:
        link_text = os.readlink(config_path)
    except OSError:
        return False
    if _link_requires_directory(link_text):
        return False
    base = config_path.parent.resolve()
    target = Path(link_text) if os.path.isabs(link_text) else base / link_text
    walked = _walk_existing_components(target, 0)
    return walked is not None and walked == leaf


def _walk_existing_components(path: Path, depth: int) -> Path | None:
    """Walk *path* in component order, requiring every non-leaf component."""
    if depth > 40:
        return None
    if not path.is_absolute():
        path = Path.cwd() / path
    parts = path.parts
    current = Path(parts[0])
    for index in range(1, len(parts)):
        part = parts[index]
        if part == os.pardir:
            current = current.parent
            continue
        if part == os.curdir:
            continue
        candidate = current / part
        last = index == len(parts) - 1
        if candidate.is_symlink():
            try:
                link_text = os.readlink(candidate)
            except OSError:
                return None
            # Directory-only syntax on an intermediate link is resolved by the
            # kernel when its target is a directory; only the final leaf must
            # be a regular file.
            if last and _link_requires_directory(link_text):
                return None
            target = (
                Path(link_text)
                if os.path.isabs(link_text)
                else candidate.parent / link_text
            )
            remaining = Path(*parts[index + 1 :]) if not last else Path()
            return _walk_existing_components(target / remaining, depth + 1)
        if not last and not candidate.is_dir():
            return None
        current = candidate
    return current


def _write_desired_config(
    config_path: Path,
    content: str,
    *,
    expected_source: str | None = None,
    expected_identity: tuple[int, int] | None = None,
    expected_link: _LinkBinding | None = None,
    expect_absent: bool = False,
) -> _WrittenDesiredConfig:
    """Publish desired YAML without truncating the previous file on failure.

    The text is checked by :func:`validate_config` and staged in a sibling
    temporary file created with ordinary-create permission semantics, so a
    failed write or replacement leaves the destination's prior bytes intact
    and removes the staging file.  The stage is fully prepared (readable for
    its parser check, ownership, access ACL and final mode) before the final
    destination proof, which is the last read before the one replacement.

    With *expected_source*, *expected_identity* or *expected_link*, a
    destination changed after the caller inspected it refuses instead of being
    overwritten; the link binding also refuses a retargeted symlink or a
    referent that appeared after a dangling link was inspected.  With
    *expect_absent*, a destination that appeared after the caller confirmed
    absence refuses.  A writer that changes the path between the completed
    proof and the rename is the documented limit of path-based atomic
    replacement.  A symlinked destination keeps its link: the resolved target
    is replaced, and retargeting the link during the write refuses.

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
    _verify_link_binding(config_path, expected_link)
    try:
        target = config_path.resolve() if symlinked else config_path
        destination = target.stat()
    except FileNotFoundError:
        destination = None
    except (OSError, RuntimeError) as error:
        raise click.ClickException(
            f"Refusing to write the desired configuration {config_path}: {error}"
        ) from error
    _verify_destination_admissible(
        config_path,
        target,
        destination,
        expected_source,
        expected_link,
        expect_absent,
    )
    if (
        symlinked
        and destination is None
        and not _link_target_reaches(config_path, target)
    ):
        raise click.ClickException(
            f"Refusing to write the desired configuration {config_path}: "
            "the link target cannot be resolved"
        )
    descriptor, temporary_path = _create_stage(
        target.parent,
        target.name,
        0o600 if destination is not None else 0o666,
    )
    prepared_acl: bytes | None | object = _ACL_UNSUPPORTED
    try:
        stage_mode = stat.S_IMODE(os.fstat(descriptor).st_mode)
        handle = os.fdopen(descriptor, "w", encoding="utf-8", newline="")
        descriptor = -1
        with handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        # The stage may be write-only under a restrictive umask; this run must
        # reopen it through the same parser, then publish the final policy.
        temporary_path.chmod(0o600)
        try:
            _config_schema.validate_config(temporary_path.read_text(encoding="utf-8"))
        except _config_schema.ConfigValidationError as error:
            raise click.ClickException(
                f"Refusing to write an invalid desired configuration to "
                f"{config_path}: {error}"
            ) from error
        if destination is not None:
            try:
                os.chown(temporary_path, destination.st_uid, destination.st_gid)
            except OSError as error:
                raise click.ClickException(
                    f"Refusing to replace {config_path}: its ownership cannot "
                    f"be preserved: {error}"
                ) from error
            prepared_acl = _copy_posix_acl(target, temporary_path)
            temporary_path.chmod(stat.S_IMODE(destination.st_mode))
            if stat.S_IMODE(temporary_path.stat().st_mode) != stat.S_IMODE(
                destination.st_mode
            ):
                raise click.ClickException(
                    f"Refusing to replace {config_path}: its permissions "
                    "cannot be preserved"
                )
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
            expected_link,
            prepared_acl,
            expect_absent,
            symlinked,
        )
        if symlinked and destination is None:
            if not _link_target_reaches(config_path, target):
                raise click.ClickException(
                    f"Refusing to write the desired configuration {config_path}: "
                    "the link target cannot be resolved"
                )
            if os.path.lexists(target):
                raise _changed(config_path)
        os.replace(temporary_path, target)
    except BaseException:
        if descriptor != -1:
            os.close(descriptor)
        temporary_path.unlink(missing_ok=True)
        raise
    return _WrittenDesiredConfig(text=content, identity=identity)


def _verify_destination_admissible(
    config_path: Path,
    target: Path,
    destination: os.stat_result | None,
    expected_source: str | None,
    expected_link: _LinkBinding | None,
    expect_absent: bool,
) -> None:
    """Refuse a destination the inspected state no longer authorizes."""
    changed = _changed(config_path)
    if (
        expected_link is not None
        and expected_link.referent_absent
        and destination is not None
    ):
        raise changed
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


def _verify_destination_before_replace(
    config_path: Path,
    target: Path,
    destination: os.stat_result | None,
    expected_source: str | None,
    expected_identity: tuple[int, int] | None,
    expected_link: _LinkBinding | None,
    prepared_acl: bytes | None | object,
    expect_absent: bool,
    symlinked: bool,
) -> None:
    """Prove the destination is unchanged immediately before the replacement.

    The proof binds the inspected symlink, the destination identity, the
    permission metadata and access ACL the stage was prepared from and, for a
    text-bound write, the live bytes.  A writer that changes the path after
    this proof and before the atomic replacement is the documented limit.
    """
    _verify_link_binding(config_path, expected_link)
    if expect_absent:
        _verify_absent_destination(config_path)
        return
    if destination is None:
        _verify_new_destination(config_path, target, expected_identity)
        return
    _require_same_link(config_path, target, symlinked)
    _verify_regular_identity(
        config_path,
        target,
        destination,
        expected_identity,
        prepared_acl,
        symlinked,
    )
    if expected_source is not None:
        _verify_live_source(
            config_path,
            target,
            destination,
            expected_source,
            prepared_acl,
            symlinked,
        )


def _verify_absent_destination(config_path: Path) -> None:
    """Refuse a destination that appeared after the caller confirmed absence."""
    if os.path.lexists(config_path):
        raise _changed(config_path)


def _verify_new_destination(
    config_path: Path,
    target: Path,
    expected_identity: tuple[int, int] | None,
) -> None:
    """Refuse creating a referent that no longer matches the inspected state."""
    if expected_identity is not None or os.path.lexists(target):
        raise _changed(config_path)


def _require_same_link(config_path: Path, target: Path, symlinked: bool) -> None:
    """Refuse a requested path that changed kind or symlink referent."""
    if config_path.is_symlink() != symlinked:
        raise _changed(config_path)
    if symlinked and config_path.resolve() != target:
        raise _changed(config_path)


def _permissions(info: os.stat_result) -> tuple[int, int, int]:
    """Return the mode, owner and group the stage was prepared from."""
    return stat.S_IMODE(info.st_mode), info.st_uid, info.st_gid


def _verify_access_acl(
    config_path: Path,
    target: Path,
    destination: os.stat_result,
    prepared_acl: bytes | None | object,
) -> None:
    """Prove the inspected file still carries the ACL the stage was prepared from.

    The ACL is read by pathname, which does not require read permission on a
    write-only destination.  The closing identity check then compares the
    inode's change time, so an ACL-only change that lands after this sample is
    still refused before the replacement.
    """
    if prepared_acl is _ACL_UNSUPPORTED:
        return
    changed = _changed(config_path)
    try:
        info = os.lstat(target)
    except OSError as error:
        raise changed from error
    if (info.st_dev, info.st_ino) != (destination.st_dev, destination.st_ino):
        raise changed
    try:
        current_acl = _read_access_acl(target)
    except OSError as error:
        raise changed from error
    if current_acl != prepared_acl:
        raise changed


def _verify_closing_identity(
    config_path: Path,
    target: Path,
    destination: os.stat_result,
    symlinked: bool,
    changed: click.ClickException,
) -> os.stat_result:
    """Close the proof over the requested link and the destination metadata.

    Running after the ACL lookup, this check catches a link retargeted, a file
    replaced, or an ACL-only change that advanced the inode's change time
    while that lookup was underway; a change after it is the documented
    proof-to-rename limit.
    """
    _require_same_link(config_path, target, symlinked)
    try:
        closing = os.lstat(target)
    except OSError as error:
        raise changed from error
    if (closing.st_dev, closing.st_ino) != (destination.st_dev, destination.st_ino):
        raise changed
    if _permissions(closing) != _permissions(destination):
        raise changed
    if closing.st_ctime_ns != destination.st_ctime_ns:
        raise changed
    return closing


def _verify_regular_identity(
    config_path: Path,
    target: Path,
    destination: os.stat_result,
    expected_identity: tuple[int, int] | None,
    prepared_acl: bytes | None | object,
    symlinked: bool,
) -> None:
    """Prove the destination is the same regular file with its prepared metadata."""
    changed = _changed(config_path)
    try:
        final = os.lstat(target)
    except OSError as error:
        raise changed from error
    destination_identity = (destination.st_dev, destination.st_ino)
    if not stat.S_ISREG(final.st_mode):
        raise changed
    if (final.st_dev, final.st_ino) != destination_identity:
        raise changed
    if expected_identity is not None and expected_identity != destination_identity:
        raise changed
    if _permissions(final) != _permissions(destination):
        raise changed
    _verify_access_acl(config_path, target, destination, prepared_acl)
    _verify_closing_identity(config_path, target, destination, symlinked, changed)


def _verify_live_source(
    config_path: Path,
    target: Path,
    destination: os.stat_result,
    expected_source: str,
    prepared_acl: bytes | None | object,
    symlinked: bool,
) -> None:
    """Prove the destination still carries the caller's inspected bytes."""
    changed = _changed(config_path)
    destination_identity = (destination.st_dev, destination.st_ino)
    try:
        live, live_text = _read_regular_text(
            target, expected_identity=destination_identity
        )
        _require_same_link(config_path, target, symlinked)
        after = os.lstat(target)
    except (
        _ChangedDesiredFile,
        _NonRegularDesiredFile,
        _UndecodableDesiredFile,
        OSError,
    ) as error:
        raise changed from error
    if live_text != expected_source:
        raise changed
    if (live.st_dev, live.st_ino) != destination_identity:
        raise changed
    if (after.st_dev, after.st_ino) != destination_identity:
        raise changed
    if (after.st_size, after.st_mtime_ns) != (live.st_size, live.st_mtime_ns):
        raise changed
    if _permissions(live) != _permissions(destination):
        raise changed
    if _permissions(after) != _permissions(destination):
        raise changed
    _verify_access_acl(config_path, target, destination, prepared_acl)
    closing = _verify_closing_identity(
        config_path, target, destination, symlinked, changed
    )
    if (closing.st_size, closing.st_mtime_ns) != (live.st_size, live.st_mtime_ns):
        raise changed
