"""Ambiguity classification and compensation for ``quickscale remove``.

Implementation detail of :mod:`quickscale_cli.commands._remove_recovery`.
Moving the module tree, classifying ambiguous paths and restoring
preimages live beside the lifecycle surface in their own module, so the
hub module stays below the source-size gate.
"""

from __future__ import annotations

import os
import secrets
import shutil
from pathlib import Path

from quickscale_cli.commands import _remove_recovery_digest as _digest
from quickscale_cli.commands import _remove_recovery_publish as _publish
from quickscale_cli.commands import _remove_recovery_record as _record
from quickscale_cli.commands import _remove_recovery_store as _store
from quickscale_cli.commands._remove_recovery_record import (
    _ABSENT,
    PUBLICATION_DIRECTORY,
    RemovalPreimage,
    RemovalRecord,
    RemovalRecoveryError,
)


def move_module_tree(
    project_path: Path,
    record: RemovalRecord,
    relative: str,
) -> RemovalRecord:
    """Move the module tree into the store as one atomic rename.

    The live path becomes absent without a recursive delete, so a hard kill
    either keeps the tree in place or leaves it fully staged.  The publication
    sub-states are recorded around the rename.
    """
    preimage = _record._preimage_for(record, relative)
    if preimage.kind != "move" or (preimage.existed and not preimage.is_dir):
        raise RemovalRecoveryError(
            f"The removal record does not name {relative!r} as a moved tree."
        )
    live = Path(project_path) / relative
    staged = _store._staged_path(project_path, preimage)
    current = _digest.digest_path(live)
    if not preimage.existed:
        if current == _ABSENT:
            return _record.record_output(project_path, record, relative, _ABSENT)
        raise RemovalRecoveryError(
            f"The module tree {relative!r} was absent before the removal but "
            "now holds bytes; reconcile the project manually."
        )
    if current == _ABSENT:
        if not os.path.lexists(staged):
            raise RemovalRecoveryError(
                f"The module tree {relative!r} is absent and its preimage is "
                "missing; reconcile the project manually."
            )
        if _digest.digest_path(staged) != preimage.digest:
            raise RemovalRecoveryError(
                f"The staged module tree for {relative!r} does not match its "
                "recorded digest; reconcile the project manually."
            )
        record = _record.record_output(project_path, record, relative, _ABSENT)
        return _record.set_phase(
            project_path, record, "mutating", publication="published"
        )
    if current != preimage.digest:
        raise RemovalRecoveryError(
            f"The module tree {relative!r} changed after its preimage was "
            "recorded; reconcile the project manually."
        )
    record = _record.set_phase(project_path, record, "mutating", publication="staging")
    try:
        staged.parent.mkdir(parents=True, exist_ok=True)
        os.replace(live, staged)
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to move the module tree {live} into the removal store: {error}"
        ) from error
    record = _record.set_phase(project_path, record, "mutating", publication="swapped")
    record = _record.record_output(project_path, record, relative, _ABSENT)
    if _digest.digest_path(live) != _ABSENT:
        raise RemovalRecoveryError(
            f"The module tree {relative!r} is still present after its move."
        )
    return _record.set_phase(project_path, record, "mutating", publication="published")


def _allowed_outputs(record: RemovalRecord, relative: str) -> set[str]:
    """Return the digests a live path may carry without becoming ambiguous."""
    return set(record.outputs.get(relative, ()))


def _absence_is_restorable(
    project_path: Path,
    record: RemovalRecord,
    preimage: RemovalPreimage,
    current: str,
) -> bool:
    """Return whether an absent live path is a recorded or restorable state."""
    if current != _ABSENT:
        return False
    if _ABSENT in _allowed_outputs(record, preimage.path):
        return True
    if preimage.kind == "move" and os.path.lexists(
        _store._staged_path(project_path, preimage)
    ):
        # The module tree's own removal is the recorded move; its absence is
        # intended and the staged tree proves the preimage is intact.
        return True
    if (
        record.publication_path == preimage.path
        and record.staged_directory is not None
        and os.path.lexists(Path(project_path) / record.staged_directory)
    ):
        return True
    return False


def ambiguous_paths(project_path: Path, record: RemovalRecord) -> list[str]:
    """Return preimage paths whose live bytes are neither preimage nor output."""
    ambiguous: list[str] = []
    for preimage in record.preimages:
        live = Path(project_path) / preimage.path
        current = _digest.digest_path(live)
        allowed = {preimage.digest, *_allowed_outputs(record, preimage.path)}
        if current in allowed or _absence_is_restorable(
            project_path, record, preimage, current
        ):
            continue
        ambiguous.append(preimage.path)
    return ambiguous


def _verify_preimages_unchanged(project_path: Path, record: RemovalRecord) -> None:
    """Refuse a ``prepared`` retry whose live preimages changed since staging."""
    changed = [
        preimage.path
        for preimage in record.preimages
        if _digest.digest_path(Path(project_path) / preimage.path) != preimage.digest
    ]
    if changed:
        raise RemovalRecoveryError(
            "The interrupted removal recorded preimages that no longer match "
            f"the project: {', '.join(changed)}. Reconcile the project "
            "manually; no file was restored."
        )


def _restore_copy(
    project_path: Path,
    preimage: RemovalPreimage,
    record: RemovalRecord,
) -> RemovalRecord:
    """Restore one ``copy`` preimage from the store and verify its digest."""
    staged = _store._staged_path(project_path, preimage)
    if not os.path.lexists(staged) or _digest.digest_path(staged) != preimage.digest:
        raise RemovalRecoveryError(
            f"The stored preimage for {preimage.path!r} is missing or does not "
            "match its recorded digest; no file was restored."
        )
    live = Path(project_path) / preimage.path
    if _digest.digest_path(live) == preimage.digest:
        return record
    publication_root = Path(project_path) / PUBLICATION_DIRECTORY
    publication_root.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(8)
    if _store._is_real_directory(staged):
        restored = publication_root / f"{token}-staged"
        discarded = publication_root / f"{token}-discarded"
        try:
            shutil.copytree(staged, restored, symlinks=True)
        except (OSError, shutil.Error) as error:
            raise RemovalRecoveryError(
                f"Failed to stage the restoration of {preimage.path!r}: {error}"
            ) from error
        if _digest.digest_path(restored) != preimage.digest:
            raise RemovalRecoveryError(
                f"The staged restoration of {preimage.path!r} does not match "
                "its recorded digest."
            )
        return _publish._swap_directory(
            project_path,
            record,
            preimage.path,
            restored,
            discarded,
            preimage.digest,
        )
    restored_file = publication_root / f"{token}-file"
    try:
        _store._copy_preimage(staged, restored_file)
        os.replace(restored_file, live)
    except BaseException as error:
        restored_file.unlink(missing_ok=True)
        if isinstance(error, OSError):
            raise RemovalRecoveryError(
                f"Failed to restore the removal preimage {live}: {error}"
            ) from error
        raise
    if _digest.digest_path(live) != preimage.digest:
        raise RemovalRecoveryError(
            f"The restored path {live} does not match its recorded digest."
        )
    return _record.record_output(project_path, record, preimage.path, preimage.digest)


def _restore_move(
    project_path: Path,
    preimage: RemovalPreimage,
    *,
    strict: bool,
    record: RemovalRecord,
) -> RemovalRecord:
    """Move one staged module tree back to its live path."""
    live = Path(project_path) / preimage.path
    staged = _store._staged_path(project_path, preimage)
    live_digest = _digest.digest_path(live)
    if live_digest == preimage.digest:
        if os.path.lexists(staged):
            if _digest.digest_path(staged) != preimage.digest:
                raise RemovalRecoveryError(
                    f"The staged module tree for {preimage.path!r} does not "
                    "match its recorded digest."
                )
            _store._remove_owned_entry(staged)
        return record
    if not os.path.lexists(staged) or _digest.digest_path(staged) != preimage.digest:
        raise RemovalRecoveryError(
            f"The staged module tree for {preimage.path!r} is missing or does "
            "not match its recorded digest; no file was restored."
        )
    if live_digest != _ABSENT:
        if strict and live_digest not in _allowed_outputs(record, preimage.path):
            raise RemovalRecoveryError(
                f"The path {preimage.path!r} holds bytes the removal did not "
                "record; no file was restored."
            )
    publication_root = Path(project_path) / PUBLICATION_DIRECTORY
    publication_root.mkdir(parents=True, exist_ok=True)
    discarded = publication_root / f"{secrets.token_hex(8)}-discarded"
    return _publish._swap_directory(
        project_path,
        record,
        preimage.path,
        staged,
        discarded,
        preimage.digest,
    )


def _remove_for_rollback(
    project_path: Path,
    record: RemovalRecord,
    preimage: RemovalPreimage,
) -> RemovalRecord:
    """Remove a path that did not exist before the removal, resumably."""
    record = _record.record_output(project_path, record, preimage.path, _ABSENT)
    live = Path(project_path) / preimage.path
    if not os.path.lexists(live):
        return record
    if _store._is_real_directory(live):
        publication_root = Path(project_path) / PUBLICATION_DIRECTORY
        publication_root.mkdir(parents=True, exist_ok=True)
        discarded = publication_root / f"{secrets.token_hex(8)}-discarded"
        os.replace(live, discarded)
        try:
            _store._remove_owned_entry(discarded)
        except RemovalRecoveryError:
            pass
        return record
    _store._remove_owned_entry(live)
    return record


def finish_rolled_back(
    project_path: Path,
    record: RemovalRecord,
) -> RemovalRecord:
    """Verify a completed rollback and clear its store without restoring again."""
    if record.phase != "rolled_back":
        raise RemovalRecoveryError(
            f"Cannot finish a rollback in the {record.phase!r} phase."
        )
    for preimage in record.preimages:
        if _digest.digest_path(Path(project_path) / preimage.path) != preimage.digest:
            raise RemovalRecoveryError(
                f"The path {preimage.path!r} does not match the rollback record; "
                "reconcile the project manually."
            )
    _store._clear_store(project_path)
    return record


def compensate(
    project_path: Path,
    record: RemovalRecord,
    *,
    strict: bool,
) -> RemovalRecord:
    """Restore every recorded preimage, verify it, and record ``rolled_back``.

    ``strict`` is used when the failure happened in an earlier process: a live
    path must then still carry its preimage, a digest the transaction recorded,
    or its recorded absence.  A failure caught in this process is compensated
    without that check because every write since the preimages were staged was
    made by this invocation under the project lock.
    """
    latest = _record.load_record(project_path)
    if latest is not None and latest.transaction_id == record.transaction_id:
        record = latest
    if record.phase == "rolled_back":
        return finish_rolled_back(project_path, record)
    if record.phase != "rolling_back":
        record = _record.set_phase(project_path, record, "rolling_back")
    if strict:
        changed = ambiguous_paths(project_path, record)
        if changed:
            raise RemovalRecoveryError(
                "The interrupted removal left paths the record cannot prove "
                f"it wrote: {', '.join(changed)}. Reconcile them manually; no "
                "file was restored."
            )
    if record.publication_path is not None:
        record = _publish.complete_pending_publication(project_path, record)
    for preimage in reversed(record.preimages):
        if not preimage.existed:
            live = Path(project_path) / preimage.path
            current = _digest.digest_path(live)
            if current == _ABSENT:
                continue
            if strict and current not in _allowed_outputs(record, preimage.path):
                raise RemovalRecoveryError(
                    f"The path {preimage.path!r} did not exist before the "
                    "removal but now holds unrecorded bytes; no file was "
                    "removed."
                )
            record = _remove_for_rollback(project_path, record, preimage)
            continue
        if preimage.kind == "move":
            record = _restore_move(project_path, preimage, strict=strict, record=record)
        else:
            record = _restore_copy(project_path, preimage, record)
    for preimage in record.preimages:
        current = _digest.digest_path(Path(project_path) / preimage.path)
        if current != preimage.digest:
            raise RemovalRecoveryError(
                f"The restored path {preimage.path!r} does not match the "
                "preimage recorded before the removal."
            )
    return _record.set_phase(project_path, record, "rolled_back", publication="cleanup")
