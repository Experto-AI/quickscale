"""Durable recovery record for ``quickscale remove``.

Removal is a project mutation that replaces the module tree, the desired and
applied state, dependency metadata, managed wiring and the lockfile.  An
interruption at any point used to leave those writes half applied because the
rollback snapshots lived in a ``TemporaryDirectory`` and only ordinary
exceptions reached them.

This module owns one durable record under ``.quickscale/remove-recovery/``:

- the store holds verified preimages of every path the removal may mutate, and
  the module tree itself is moved into the store instead of deleted, so its
  removal is one atomic rename;
- a closed-schema ``record.yml`` names the module, the recovery phase, the
  preimages and every content digest the transaction wrote;
- a later invocation either continues the recorded removal (when every live
  path is still a preimage, a recorded output or the recorded absence) or
  refuses for manual reconciliation; ambiguous bytes are never restored;
- compensation restores the recorded preimages, verifies each digest, and only
  then records ``rolled_back``.

The store is owner-only and carries its own ``.gitignore``.  Because a preimage
can contain local secrets (``.env``), the root ``.dockerignore`` must exclude
the store before any preimage is staged.

The record is recovery intent, never applied state: ``.quickscale/state.yml``
stays the sole applied-state owner.

The implementation lives in private sibling modules
(``_remove_recovery_record``, ``_remove_recovery_digest``,
``_remove_recovery_store``, ``_remove_recovery_publish`` and
``_remove_recovery_rollback``); this module keeps the ``begin``/``resume``
lifecycle and re-exports the public surface.
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

from quickscale_cli.commands import _remove_recovery_digest as _digest
from quickscale_cli.commands import _remove_recovery_publish as _publish
from quickscale_cli.commands import _remove_recovery_record as _record
from quickscale_cli.commands import _remove_recovery_rollback as _rollback
from quickscale_cli.commands import _remove_recovery_store as _store
from quickscale_cli.commands._remove_recovery_digest import (
    digest_bytes as digest_bytes,
    digest_path as digest_path,
)
from quickscale_cli.commands._remove_recovery_publish import (
    add_preimage as add_preimage,
    complete_pending_publication as complete_pending_publication,
    precompute_and_publish as precompute_and_publish,
    publish_absent as publish_absent,
    publish_directory as publish_directory,
    publish_file as publish_file,
    record_output_paths as record_output_paths,
    relocate_internal_symlinks as relocate_internal_symlinks,
    set_publication as set_publication,
    set_publication_paths as set_publication_paths,
)
from quickscale_cli.commands._remove_recovery_record import (
    _ABSENT,
    _MODULE_PATTERN,
    _PACKAGE_PATTERN,
    DOCKERIGNORE_RULE as DOCKERIGNORE_RULE,
    IGNORE_RELATIVE_PATH as IGNORE_RELATIVE_PATH,
    PHASES as PHASES,
    PREIMAGE_DIRECTORY,
    PUBLICATION_DIRECTORY as PUBLICATION_DIRECTORY,
    PUBLICATION_STATES as PUBLICATION_STATES,
    RECORD_RELATIVE_PATH as RECORD_RELATIVE_PATH,
    RECORD_TEMP_RELATIVE_PATH as RECORD_TEMP_RELATIVE_PATH,
    RECOVERY_DIRECTORY as RECOVERY_DIRECTORY,
    RemovalCleanupError as RemovalCleanupError,
    RemovalPreimage,
    RemovalRecord,
    RemovalRecoveryError as RemovalRecoveryError,
    ResumeOutcome,
    is_recovery_store as is_recovery_store,
    load_record as load_record,
    record_output as record_output,
    record_path as record_path,
    recovery_directory as recovery_directory,
    set_phase as set_phase,
)
from quickscale_cli.commands._remove_recovery_rollback import (
    ambiguous_paths as ambiguous_paths,
    compensate as compensate,
    finish_rolled_back as finish_rolled_back,
    move_module_tree as move_module_tree,
)
from quickscale_cli.commands._remove_recovery_store import (
    clean_state_stage_debris as clean_state_stage_debris,
    clear_committed as clear_committed,
    clear_rolled_back as clear_rolled_back,
    discard_prepared as discard_prepared,
    reclaim_orphaned_store as reclaim_orphaned_store,
)


def begin(
    project_path: Path,
    *,
    module: str,
    project_package: str,
    targets: Sequence[tuple[str, str, str]],
) -> RemovalRecord:
    """Create the record and stage every preimage before the first live write.

    *targets* is a sequence of ``(label, project-relative path, kind)`` where
    ``kind`` is ``"copy"`` or ``"move"``.  The record is published first; a
    crash before the record exists leaves no live mutation and the store is
    reclaimed by the next attempt.
    """
    if not _MODULE_PATTERN.fullmatch(module):
        raise RemovalRecoveryError(f"Unsupported module name: {module!r}")
    if not _PACKAGE_PATTERN.fullmatch(project_package):
        raise RemovalRecoveryError(f"Unsupported project package: {project_package!r}")
    existing = _record.load_record(project_path)
    if existing is not None:
        raise RemovalRecoveryError(
            "A removal recovery record already exists; retry the removal to "
            "continue it, or remove .quickscale/remove-recovery after manual "
            "reconciliation."
        )
    _store._ensure_dockerignore_rule(project_path)
    _store.clean_state_stage_debris(project_path)
    _store._prepare_store(project_path)
    (Path(project_path) / PREIMAGE_DIRECTORY).mkdir(parents=True, exist_ok=True)

    preimages: list[RemovalPreimage] = []
    for label, raw_relative, kind in targets:
        relative = _record._safe_relative(raw_relative)
        if kind not in {"copy", "move"}:
            raise RemovalRecoveryError(f"Unsupported preimage kind: {kind!r}")
        live = Path(project_path) / relative
        current = _digest.digest_path(live)
        preimages.append(
            RemovalPreimage(
                label=label,
                path=relative,
                kind=kind,
                existed=current != _ABSENT,
                is_dir=_store._is_real_directory(live),
                digest=current,
            )
        )
    record = RemovalRecord(
        transaction_id=secrets.token_hex(16),
        module=module,
        phase="prepared",
        started_at=datetime.now(timezone.utc).isoformat(),
        project_package=project_package,
        preimages=tuple(preimages),
        outputs={},
    )
    record = _record._save(project_path, record)
    _store._stage_preimages(project_path, record)
    return _record.set_phase(project_path, record, "mutating")


def _clean_up(
    project_path: Path,
    record: RemovalRecord,
    *,
    completed: bool,
) -> ResumeOutcome:
    """Clear a settled store, keeping a cleanup failure retryable."""
    try:
        _store._clear_store(project_path)
    except RemovalCleanupError as error:
        return ResumeOutcome(
            record=record if completed else None,
            completed=completed,
            start_fresh=False,
            cleanup_error=str(error),
        )
    return ResumeOutcome(
        record=record if completed else None,
        completed=completed,
        start_fresh=not completed,
    )


def resume(
    project_path: Path,
    *,
    module: str,
) -> ResumeOutcome:
    """Inspect a pending record for *module* and prepare the next step.

    - ``prepared`` re-verifies the live preimages, re-stages them and returns
      the record ready to continue;
    - ``mutating`` verifies every live path is a preimage or a recorded output
      and returns the record ready to continue;
    - ``finishing``/``committed`` verify the same and clean the store;
    - ``rolling_back``/``rolled_back`` finish or verify compensation, clean the
      store, and return no record so the caller can start a fresh removal.

    Raises:
        RemovalRecoveryError: When the record names another module or the live
            bytes are not provably this transaction's.
    """
    _store.clean_state_stage_debris(project_path)
    record = _record.load_record(project_path)
    if record is None:
        return ResumeOutcome(record=None, completed=False)
    if record.module != module:
        raise RemovalRecoveryError(
            f"An interrupted removal of module {record.module!r} is pending; "
            f"finish or reconcile it before removing {module!r}."
        )

    if record.phase == "prepared":
        _rollback._verify_preimages_unchanged(project_path, record)
        _store._stage_preimages(project_path, record)
        return ResumeOutcome(
            record=_record.set_phase(project_path, record, "mutating"),
            completed=False,
        )

    if record.phase in {"mutating", "finishing"}:
        _store._stage_preimages(project_path, record)
        changed = _rollback.ambiguous_paths(project_path, record)
        if changed:
            raise RemovalRecoveryError(
                "The interrupted removal left paths the record cannot prove it "
                f"wrote: {', '.join(changed)}. Reconcile them manually; no file "
                "was changed."
            )
        if record.publication_path is not None:
            record = _publish.complete_pending_publication(project_path, record)
        if record.phase == "finishing":
            record = _record.set_phase(
                project_path, record, "committed", publication="cleanup"
            )
            return _clean_up(project_path, record, completed=True)
        return ResumeOutcome(record=record, completed=False)

    if record.phase == "committed":
        return _clean_up(project_path, record, completed=True)

    if record.phase == "rolling_back":
        record = _rollback.compensate(project_path, record, strict=True)
        return _clean_up(project_path, record, completed=False)

    if record.phase == "rolled_back":
        if record.publication_path is not None:
            record = _publish.complete_pending_publication(project_path, record)
        for preimage in record.preimages:
            if (
                _digest.digest_path(Path(project_path) / preimage.path)
                != preimage.digest
            ):
                raise RemovalRecoveryError(
                    f"The path {preimage.path!r} does not match the rollback "
                    "record; reconcile the project manually."
                )
        return _clean_up(project_path, record, completed=False)

    raise RemovalRecoveryError(
        f"The removal recovery record has an unhandled phase {record.phase!r}."
    )
