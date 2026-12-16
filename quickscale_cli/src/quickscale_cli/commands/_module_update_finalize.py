"""Finalization of the journaled module update set.

Implementation detail of :mod:`quickscale_cli.commands._module_update`; that
module re-exports the public entry point so existing patch targets keep
working.  Every tracked replacement records its exact intended image before it
publishes and its output after it, so a resume can prove either crash window.
The journal clears only through this process's set commit, a just-returned
no-op, or the resumed complete proof.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from quickscale_cli.commands._contract_vintage_support import (
    applied_mechanical_step_classes,
    report_contract_adoption,
)
from quickscale_cli.commands._module_shared import _apply_state_module_version
from quickscale_cli.commands._module_update_helpers import _UpdateOutcome
from quickscale_cli.commands._module_update_journal import (
    PHASE_COMMITTED,
    PHASE_FINISHING,
    _ModuleUpdateTarget,
    _UpdateJournal,
    _UpdateJournalError,
)
from quickscale_cli.commands._module_update_target import (
    _record_update_intent,
    _record_update_outputs,
)
from quickscale_cli.commands.contract_vintage import (
    apply_automatic_contract_adoption,
    apply_contract_adoption,
)

import quickscale_cli.commands._module_embed as _module_embed
import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._module_update_journal_model as _journal_model
import quickscale_cli.commands._module_update_journal_staging as _module_update_journal_staging
import quickscale_core.project_state_manager as _project_state_manager


def _facade() -> Any:
    """Return the orchestration module so patched names resolve through it."""
    from quickscale_cli.commands import _module_update

    return _module_update


def _record_update_journal_state_intent(project_path: Path, digest: str) -> None:
    """Record the state writer's exact published bytes before its rename."""
    if not isinstance(
        digest, str
    ) or not _module_update_journal._DIGEST_PATTERN.fullmatch(digest):
        raise _module_update_journal._UpdateJournalError(
            f"The update journal cannot record the state image {digest!r}: it "
            "is not a blob256 or tree256 token."
        )
    journal = _module_update_journal._load_update_journal(project_path)
    if journal is None:
        return
    if journal.state_intent == digest:
        return
    _module_update_journal._save_update_journal(
        project_path, replace(journal, state_intent=digest)
    )


def _record_dependency_intent(project_path: Path, path: Path, content: bytes) -> None:
    """Record one dependency file's planned image before it publishes."""
    _record_update_intent(
        project_path,
        path.relative_to(project_path).as_posix(),
        content,
    )


def _record_dependency_published(
    project_path: Path, path: Path, content: bytes
) -> None:
    """Record a published dependency image so a later intent cannot erase it.

    The publish callback runs after the rename lands, so the journal keeps
    it as a publication receipt apart from outputs ownership history.
    """
    _module_update_journal._record_update_journal_publication(
        project_path,
        path.relative_to(project_path).as_posix(),
        _journal_model._digest_bytes(content),
    )


def _finalize_dependencies(
    project_path: Path,
    state: Any,
    targets: list[_ModuleUpdateTarget],
    staging_root: Path,
) -> bool:
    """Write the set's dependency entries from the transaction staging root."""
    all_modules_options: dict[str, dict[str, Any] | None] = {
        module_name: (module_state.options if module_state else {})
        for module_name, module_state in state.modules.items()
    }
    synced = _module_embed._sync_module_dependencies(
        project_path,
        all_modules_options,
        on_prepare=lambda path, content: _record_dependency_intent(
            project_path, path, content
        ),
        on_publish=lambda path, content: _record_dependency_published(
            project_path, path, content
        ),
        stage_dir=staging_root / "dependencies",
        retry_command="quickscale update",
    )
    _record_update_outputs(project_path, state, targets)
    return synced


def _finalize_lockfile(project_path: Path, staging_root: Path) -> bool:
    """Prepare the isolated lockfile, record its image, and publish it."""
    refreshed, payload = _module_update_io._prepare_update_lockfile(project_path)
    if refreshed and payload is not None:
        _record_update_intent(project_path, "poetry.lock", payload)
        _module_update_io._publish_update_bytes(
            project_path, staging_root, "poetry.lock", payload
        )
    return refreshed


def _finalize_contract_adoption(
    project_path: Path, state: Any, confirm_contract_adoption: bool
) -> Any:
    """Record the managed/region/package/verified steps the finalize proved."""
    if confirm_contract_adoption:
        return apply_contract_adoption(
            state,
            project_path=project_path,
            mechanical_classes=(applied_mechanical_step_classes(project_path)),
        )
    return apply_automatic_contract_adoption(state, project_path)


def _finalize_state(project_path: Path, state: Any, journal: _UpdateJournal) -> None:
    """Save the set's single state write with its exact intended image."""

    def _record_state_intent(published: bytes) -> None:
        _record_update_journal_state_intent(
            project_path, _journal_model._digest_bytes(published)
        )

    _project_state_manager.ProjectStateManager(project_path).save_state(
        state,
        intent=_record_state_intent,
        stage_tag=journal.transaction_id,
    )


def _finalize_commit_and_clear(
    project_path: Path,
    state: Any,
    targets: list[_ModuleUpdateTarget],
    journal: _UpdateJournal,
    *,
    transaction_id: str,
    adoption: Any,
    confirm_contract_adoption: bool,
) -> None:
    """Commit the set once and clear only through a proved terminal state."""
    committed = _module_update_io._commit_module_update_set(
        [target.name for target in targets],
        state.project.package,
        transaction_id=transaction_id,
    )
    if adoption is not None and (
        confirm_contract_adoption
        or not adoption.already_recorded
        or adoption.failed_checks
    ):
        report_contract_adoption(adoption)
    if committed:
        _module_update_journal._set_update_journal_phase(project_path, PHASE_COMMITTED)
        _module_update_journal_staging._clear_update_journal_when_proven(
            project_path, journal, just_committed=True
        )
    else:
        _module_update_journal_staging._clear_update_journal_when_proven(
            project_path, journal, no_op=True
        )


def _finalize_update_set(
    project_path: Path,
    state: Any,
    targets: list[_ModuleUpdateTarget],
    *,
    confirm_contract_adoption: bool,
    transaction_id: str | None = None,
) -> _UpdateOutcome:
    """Write the set's state once, commit it once, and clear the journal."""
    journal = _module_update_journal._load_update_journal(project_path)
    if journal is None:
        raise _UpdateJournalError(
            "Cannot finalize the module set: .quickscale/update-journal.yml is "
            "missing. Reconcile the module set and retry."
        )
    transaction_id = transaction_id or journal.transaction_id
    _module_update_journal._set_update_journal_phase(project_path, PHASE_FINISHING)
    staging_root = _module_update_journal_staging._journal_staging_root(
        project_path, journal
    )
    staging_root.mkdir(parents=True, exist_ok=True)
    for target in targets:
        _apply_state_module_version(
            state,
            target.name,
            target.version,
            commit_sha=target.commit_sha,
            branch=target.branch,
        )

    if not _finalize_dependencies(project_path, state, targets, staging_root):
        return _UpdateOutcome(
            [],
            [target.name for target in targets],
            False,
            False,
            "Failed to sync dependency entries for the updated module set",
        )
    if not _finalize_lockfile(project_path, staging_root):
        return _UpdateOutcome([], [target.name for target in targets], True, False)
    _record_update_outputs(project_path, state, targets)
    if not _facade()._regenerate_update_wiring(project_path, state):
        return _UpdateOutcome([], [target.name for target in targets], False, True)
    _record_update_outputs(project_path, state, targets)

    adoption = _finalize_contract_adoption(
        project_path, state, confirm_contract_adoption
    )
    _finalize_state(project_path, state, journal)
    _record_update_outputs(project_path, state, targets)
    _finalize_commit_and_clear(
        project_path,
        state,
        targets,
        journal,
        transaction_id=transaction_id,
        adoption=adoption,
        confirm_contract_adoption=confirm_contract_adoption,
    )
    return _UpdateOutcome([], [target.name for target in targets], False, False)
