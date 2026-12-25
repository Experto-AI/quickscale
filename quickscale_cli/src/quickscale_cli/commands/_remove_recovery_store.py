"""Recovery-store primitives for ``quickscale remove``.

Implementation detail of :mod:`quickscale_cli.commands._remove_recovery`.
The store layout, staging and cleanup helpers live beside the lifecycle
surface in their own module, so the hub module stays below the source-size
gate.
"""

from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path

from quickscale_cli.commands import _remove_recovery_digest as _digest
from quickscale_cli.commands import _remove_recovery_record as _record
from quickscale_cli.commands._remove_recovery_record import (
    DOCKERIGNORE_RULE,
    IGNORE_RELATIVE_PATH,
    PREIMAGE_DIRECTORY,
    RemovalCleanupError,
    RemovalPreimage,
    RemovalRecord,
    RemovalRecoveryError,
)


def _ensure_dockerignore_rule(project_path: Path) -> None:
    """Refuse before staging when a Docker build could capture the store."""
    path = Path(project_path) / ".dockerignore"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise RemovalRecoveryError(
            "Removal stages local preimages under .quickscale/remove-recovery/, "
            "and the project has no .dockerignore to keep that store out of a "
            f"Docker build. Add the line {DOCKERIGNORE_RULE!r} to "
            f"{path} and retry."
        ) from error
    except (OSError, UnicodeError) as error:
        raise RemovalRecoveryError(
            f"Failed to read {path}: {error}. Add the line "
            f"{DOCKERIGNORE_RULE!r} and retry."
        ) from error
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.startswith("#")
    ]
    entries = set(lines)
    if DOCKERIGNORE_RULE not in entries:
        raise RemovalRecoveryError(
            "Removal stages local preimages under .quickscale/remove-recovery/, "
            "and .dockerignore does not exclude that store. Add the line "
            f"{DOCKERIGNORE_RULE!r} to {path} and retry."
        )
    rule_index = max(
        index for index, line in enumerate(lines) if line == DOCKERIGNORE_RULE
    )
    for line in lines[rule_index + 1 :]:
        if not line.startswith("!"):
            continue
        pattern = line[1:].strip().lstrip("/").rstrip("/")
        first_segment = pattern.split("/", 1)[0]
        if (
            "/" not in pattern
            or any(character in first_segment for character in "*?[")
            or first_segment in {".quickscale", "remove-recovery"}
            or "remove-recovery" in pattern
            or ".quickscale" in pattern
        ):
            raise RemovalRecoveryError(
                "Removal stages local preimages under "
                ".quickscale/remove-recovery/, and .dockerignore re-includes "
                f"that store after the exclusion with {line!r}. Remove the "
                "exception before removing modules."
            )


def _remove_owned_entry(path: Path) -> None:
    """Remove a live path without following a symbolic link."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return
    except OSError as error:
        raise RemovalRecoveryError(f"Failed to inspect {path}: {error}") from error
    try:
        if stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode):
            shutil.rmtree(path)
        else:
            path.unlink()
    except OSError as error:
        raise RemovalRecoveryError(f"Failed to remove {path}: {error}") from error


def _abandoned_store_entries(store: Path) -> list[str]:
    """Return the entries of an unpublished store that are not its own layout."""
    allowed = {".gitignore", "preimages", "publication", "record.yml.tmp"}
    try:
        return sorted(
            entry.name for entry in store.iterdir() if entry.name not in allowed
        )
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to inspect the removal recovery store {store}: {error}"
        ) from error


def clean_state_stage_debris(project_path: Path) -> None:
    """Remove an interrupted state publication's live sibling stage."""
    state_dir = Path(project_path) / ".quickscale"
    if not state_dir.is_dir():
        return
    try:
        entries = list(state_dir.glob(".state.yml.*.tmp"))
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to inspect the state staging directory {state_dir}: {error}"
        ) from error
    for entry in entries:
        try:
            info = os.lstat(entry)
        except FileNotFoundError:
            continue
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to inspect the state stage {entry}: {error}"
            ) from error
        if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
            raise RemovalRecoveryError(
                f"The state stage {entry} is not a regular file; reconcile it "
                "before another project operation."
            )
        try:
            entry.unlink()
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to remove the state stage {entry}: {error}"
            ) from error


def _prepare_store(project_path: Path) -> Path:
    """Create the owner-only store, reclaiming an unpublished leftover."""
    store = _record.recovery_directory(project_path)
    try:
        info = os.lstat(store)
    except FileNotFoundError:
        info = None
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to inspect the removal recovery store {store}: {error}"
        ) from error
    if info is not None:
        if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
            raise RemovalRecoveryError(
                f"The removal recovery store {store} is not a regular directory."
            )
        if os.path.lexists(_record.record_path(project_path)):
            raise RemovalRecoveryError(
                "A removal recovery record already exists; retry the removal "
                "to continue it, or remove .quickscale/remove-recovery after "
                "manual reconciliation."
            )
        unexpected = _abandoned_store_entries(store)
        if unexpected:
            raise RemovalRecoveryError(
                f"The abandoned removal recovery store {store} carries entries "
                f"this command cannot prove it owns: "
                f"{', '.join(unexpected)}. Remove the store after verifying "
                "its contents."
            )
        _remove_owned_entry(store)
    try:
        store.mkdir(mode=0o700, parents=True)
        os.chmod(store, 0o700)
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to create the removal recovery store {store}: {error}"
        ) from error
    ignore = Path(project_path) / IGNORE_RELATIVE_PATH
    try:
        descriptor = os.open(
            ignore, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600
        )
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write("*\n")
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to write the removal store ignore file {ignore}: {error}"
        ) from error
    return store


def _is_real_directory(path: Path) -> bool:
    """Return whether *path* itself is a directory (never a symlink)."""
    try:
        return stat.S_ISDIR(os.lstat(path).st_mode)
    except OSError:
        return False


def _staged_path(project_path: Path, preimage: RemovalPreimage) -> Path:
    """Return the store path holding *preimage*'s recorded copy."""
    return Path(project_path) / PREIMAGE_DIRECTORY / preimage.label


def _copy_preimage(source: Path, destination: Path) -> None:
    """Copy a file, directory or symbolic link without following the link."""
    info = os.lstat(source)
    if stat.S_ISLNK(info.st_mode):
        os.symlink(os.readlink(source), destination)
    elif stat.S_ISDIR(info.st_mode):
        shutil.copytree(source, destination, symlinks=True)
    else:
        shutil.copy2(source, destination)


def _stage_preimages(project_path: Path, record: RemovalRecord) -> None:
    """Copy every ``copy`` preimage into the store and verify its digest."""
    for preimage in record.preimages:
        if not preimage.existed or preimage.kind != "copy":
            continue
        source = Path(project_path) / preimage.path
        staged = _staged_path(project_path, preimage)
        staged.parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(staged):
            if _digest.digest_path(staged) == preimage.digest:
                continue
            _remove_owned_entry(staged)
        try:
            _copy_preimage(source, staged)
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to stage the removal preimage {source}: {error}"
            ) from error
        if _digest.digest_path(staged) != preimage.digest:
            raise RemovalRecoveryError(
                f"The staged removal preimage {staged} does not match the "
                f"recorded digest for {preimage.path}."
            )


def discard_prepared(project_path: Path) -> None:
    """Remove an interrupted staging store that made no live write."""
    record = _record.load_record(project_path)
    if record is not None and record.phase != "prepared":
        raise RemovalRecoveryError(
            "The interrupted removal advanced past staging; reconcile "
            ".quickscale/remove-recovery before another project operation."
        )
    _clear_store(project_path)


def _clear_store(project_path: Path) -> None:
    """Remove the recovery store after a committed or rolled-back removal."""
    store = _record.recovery_directory(project_path)
    if not os.path.lexists(store):
        return
    try:
        info = os.lstat(store)
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to inspect the removal recovery store {store}: {error}"
        ) from error
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise RemovalRecoveryError(
            f"The removal recovery store {store} is not a regular directory; "
            "remove it after verifying its contents."
        )
    record = store / "record.yml"
    try:
        for child in list(store.iterdir()):
            if child.name == "record.yml":
                continue
            _remove_owned_entry(child)
        record.unlink(missing_ok=True)
        store.rmdir()
    except (OSError, RemovalRecoveryError) as error:
        raise RemovalCleanupError(
            f"Failed to clear the removal recovery store {store}: {error}"
        ) from error


def reclaim_orphaned_store(project_path: Path) -> bool:
    """Reclaim a store whose record was already removed by a committed cleanup.

    A store without a record made no live mutation (the record is published
    before the first write) or is the last debris of a committed removal whose
    receipt was removed before the remaining store entries.  The store is
    owner-only, so the next removal can safely retry its cleanup.
    """
    if _record.load_record(project_path) is not None:
        return False
    store = _record.recovery_directory(project_path)
    if not os.path.lexists(store):
        return False
    _clear_store(project_path)
    return True


def clear_committed(project_path: Path, record: RemovalRecord) -> RemovalRecord:
    """Record ``committed`` and remove the store, keeping the record durable.

    If the store cannot be cleared the record stays ``committed`` so the next
    invocation retries the cleanup instead of starting a second rollback.
    """
    record = _record.set_phase(project_path, record, "committed", publication="cleanup")
    _clear_store(project_path)
    return record


def clear_rolled_back(project_path: Path, record: RemovalRecord) -> RemovalRecord:
    """Remove the store after a verified rollback."""
    _clear_store(project_path)
    return record
