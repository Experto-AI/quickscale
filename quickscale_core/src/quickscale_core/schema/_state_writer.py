"""Atomic, invocation-owned publication of the applied-state document.

The writer stages the payload in an exclusively created file named after the
state file with a random suffix, proves the staged bytes, runs the caller's
publication check, and renames the stage into place.  The public error types
remain importable from :mod:`quickscale_core.schema.state_schema`, which
re-exports them.
"""

from __future__ import annotations

import errno
import os
import secrets
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from quickscale_core.utils.regular_file import (
    ProjectInputError,
    read_regular_bytes,
)


class StateError(Exception):
    """State file operation error"""

    pass


class StateVerificationError(StateError):
    """Publication verification refused the staged state write."""


def _stage_owned(path: Path, identity: os.stat_result) -> bool:
    """Return whether *path* still names the regular file this write created."""
    try:
        current = path.lstat()
    except OSError:
        return False
    if not stat.S_ISREG(current.st_mode) or not stat.S_ISREG(identity.st_mode):
        return False
    return (current.st_dev, current.st_ino) == (identity.st_dev, identity.st_ino)


def _stage_matches(path: Path, identity: os.stat_result) -> bool:
    """Return whether *path* still names the invocation-owned regular file.

    The inode pair is the primary proof; size and timestamps also catch a
    replaced entry that happens to reuse a freed inode number.
    """
    try:
        current = path.lstat()
    except OSError:
        return False
    if not stat.S_ISREG(current.st_mode) or not stat.S_ISREG(identity.st_mode):
        return False
    return (
        current.st_dev == identity.st_dev
        and current.st_ino == identity.st_ino
        and current.st_size == identity.st_size
        and current.st_mtime_ns == identity.st_mtime_ns
        and current.st_ctime_ns == identity.st_ctime_ns
    )


def _verify_stage_content(
    path: Path,
    identity: os.stat_result,
    expected: bytes,
) -> None:
    """Refuse a stage whose bytes no longer match this write's payload."""
    try:
        staged = read_regular_bytes(path)
    except ProjectInputError as error:
        cause = error.__cause__
        if isinstance(cause, OSError) and cause.errno in (
            errno.EACCES,
            errno.EPERM,
        ):
            # A creation policy can mask owner-read while still allowing this
            # write; identity, type and size remain the binding proof.
            if _stage_matches(path, identity):
                return
            raise StateError(
                "The staged state file changed before publication"
            ) from error
        raise
    if staged != expected:
        raise StateError("The staged state file changed before publication")


def _discard_stage(
    path: Path,
    identity: os.stat_result,
    expected: bytes | None = None,
) -> None:
    """Remove the stage only while it is still this write's own file."""
    if not _stage_owned(path, identity):
        return
    if expected is not None:
        try:
            if read_regular_bytes(path) != expected:
                return
        except ProjectInputError as error:
            cause = error.__cause__
            if not (
                isinstance(cause, OSError)
                and cause.errno in (errno.EACCES, errno.EPERM)
            ):
                return
    path.unlink(missing_ok=True)


def _stage_label(stage_tag: str | None) -> str:
    """Return a safe, non-empty stage-name fragment for *stage_tag*."""
    if not stage_tag:
        return ""
    label = "".join(
        character
        for character in stage_tag
        if character.isalnum() or character in "._-"
    )[:48]
    return f"{label}." if label else ""


def _create_stage(
    state_dir: Path, state_file: Path, stage_label: str
) -> tuple[Path, int]:
    """Create an exclusively owned stage and return its path and descriptor."""
    for _ in range(8):
        candidate = state_dir / (
            f".{state_file.name}.{stage_label}{secrets.token_hex(8)}.tmp"
        )
        try:
            return candidate, os.open(
                candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666
            )
        except FileExistsError:
            continue
    raise StateError("Unable to stage state.yml: no unique temporary file")


def _capture_stage_identity(stage: Path, descriptor: int) -> os.stat_result:
    """Capture the created stage's identity, closing it if capture fails."""
    try:
        return os.fstat(descriptor)
    except BaseException:
        # Ownership cannot be established for an entry swapped in before the
        # identity capture; never unlink it, and do not leak the descriptor
        # this invocation still owns.
        os.close(descriptor)
        raise


def _write_stage(
    stage: Path,
    descriptor: int,
    stage_identity: os.stat_result,
    text: str,
) -> tuple[bytes, os.stat_result]:
    """Write the stage and return the exact bytes and final stage status."""
    expected = text.encode("utf-8")
    try:
        handle = os.fdopen(descriptor, "w", encoding="utf-8")
    except BaseException:
        os.close(descriptor)
        if _stage_owned(stage, stage_identity):
            stage.unlink(missing_ok=True)
        raise
    try:
        with handle:
            handle.write(text)
            handle.flush()
            stage_stat = os.fstat(handle.fileno())
    except BaseException:
        # A partial write changes size and timestamps; ownership by inode
        # and type is enough to remove this invocation's file.
        if _stage_owned(stage, stage_identity):
            stage.unlink(missing_ok=True)
        raise
    return expected, stage_stat


def _run_intent(
    intent: Callable[[bytes], None] | None,
    expected: bytes,
    stage: Path,
    stage_stat: os.stat_result,
) -> None:
    """Run the intent recorder, discarding the stage on refusal."""
    if intent is None:
        return
    try:
        intent(expected)
    except BaseException:
        _discard_stage(stage, stage_stat, expected)
        raise


def _run_verify(
    verify: Callable[[], None] | None,
    stage: Path,
    stage_stat: os.stat_result,
    expected: bytes,
) -> None:
    """Run the caller's publication check, wrapping an ordinary refusal."""
    if verify is None:
        return
    try:
        verify()
    except BaseException as error:
        _discard_stage(stage, stage_stat, expected)
        if isinstance(error, Exception):
            raise StateVerificationError(str(error)) from error
        raise


def _publish_stage(
    stage: Path,
    stage_stat: os.stat_result,
    expected: bytes,
    state_file: Path,
) -> None:
    """Rename the proved stage only while it is still this write's own file."""
    try:
        if not _stage_matches(stage, stage_stat):
            raise StateError("The staged state file changed before publication")
        # Atomic rename (POSIX guarantees atomicity)
        stage.replace(state_file)
    except StateError:
        raise
    except BaseException:
        _discard_stage(stage, stage_stat, expected)
        raise


def publish_payload(
    state_dir: Path,
    state_file: Path,
    data: dict[str, Any],
    *,
    verify: Callable[[], None] | None = None,
    intent: Callable[[bytes], None] | None = None,
    stage_tag: str | None = None,
) -> bytes:
    """Stage *data* in an invocation-owned file and publish it atomically.

    The stage is created exclusively under a unique random name, so no
    cooperating writer shares it.  ``stage_tag`` names the owning transaction
    in the stage name, so a recovery sweep can recognize its own leftover stage.
    ``intent`` runs after the staged bytes are proved and before the rename; it
    records the exact image this write will publish.  Publication refuses a
    stage whose identity, size, timestamps or bytes changed after this
    invocation wrote it; where the creation policy masks owner-read, the byte
    comparison falls back to the recorded identity, type and size.  A refusal
    removes only this invocation's own file.  An out-of-band process that
    replaces the entry between the final identity check and the rename is
    outside the cooperative project-lock model, the same documented limit that
    applies to the admitted deployment inputs.
    """
    try:
        state_dir.mkdir(parents=True, exist_ok=True)

        # Stage the payload in an exclusively created, invocation-owned file.
        # The mode argument is masked by the operator's umask and any default
        # ACL, exactly like a plain create; no later chmod may widen it, and a
        # shared state.tmp name cannot be another writer's.
        text = yaml.dump(data, default_flow_style=False, sort_keys=False)
        stage_label = _stage_label(stage_tag)
        stage, descriptor = _create_stage(state_dir, state_file, stage_label)
        stage_identity = _capture_stage_identity(stage, descriptor)
        expected, stage_stat = _write_stage(stage, descriptor, stage_identity, text)

        # Prove the staged bytes before the caller's publication check, so
        # nothing this writer does after that check can change what is about to
        # be renamed into place.
        try:
            _verify_stage_content(stage, stage_stat, expected)
        except BaseException:
            _discard_stage(stage, stage_stat, expected)
            raise

        # Record the intended image while the proved stage still holds exactly
        # the bytes the rename will publish.
        _run_intent(intent, expected, stage, stage_stat)
        _run_verify(verify, stage, stage_stat, expected)
        _publish_stage(stage, stage_stat, expected, state_file)
        return expected

    except StateVerificationError:
        raise
    except Exception as e:
        raise StateError(f"Failed to save state: {e}") from e
