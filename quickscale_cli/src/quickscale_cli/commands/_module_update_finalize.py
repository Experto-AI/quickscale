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

import click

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
from quickscale_cli.commands._recorded_evidence import (
    _RecordedEvidenceError,
    _enforce_recorded_adoption_content_for_state,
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
from quickscale_core.schema.state_schema import QuickScaleState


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
    project_path: Path,
    state: Any,
    confirm_contract_adoption: bool,
    acknowledge_contract_vintage: bool = False,
) -> Any:
    """Record the managed/region/package/verified steps the finalize proved."""
    if confirm_contract_adoption:
        return apply_contract_adoption(
            state,
            project_path=project_path,
            mechanical_classes=(applied_mechanical_step_classes(project_path)),
        )
    return apply_automatic_contract_adoption(
        state,
        project_path,
        acknowledged=acknowledge_contract_vintage,
    )


def _reconcile_required_cutover_options(project_path: Path, state: Any) -> None:
    """Persist guard-admitted required-cutover options into applied state.

    The pre-pull guard lets an update proceed when desired/applied drift is
    only retiring options and supplying newly required ones. Wiring already
    renders from desired options; without this step the saved applied
    state would keep the pre-cutover values and drift would persist after
    the update. Only ``required_when`` options present in desired state are
    copied, mirroring the guard's allowance exactly.
    """
    config_path = project_path / "quickscale.yml"
    if not config_path.is_file():
        return
    try:
        from quickscale_core.contracts.resolvers import (
            load_module_manifest_with_fallback,
        )
        from quickscale_core.schema.config_schema import validate_config

        desired = validate_config(config_path.read_text())
    except Exception:  # noqa: BLE001 - guard already validated; keep prior state
        return
    for module_name, module_state in (state.modules or {}).items():
        desired_module = desired.modules.get(module_name)
        if desired_module is None:
            continue
        manifest = None
        try:
            manifest = load_module_manifest_with_fallback(module_name)
        except Exception:  # noqa: BLE001 - unknown modules keep prior options
            manifest = None
        if manifest is None:
            continue
        required = {
            name
            for name, option in manifest.get_all_options().items()
            if option.validation.get("required_when")
        }
        if not required:
            continue
        options = dict(module_state.options or {})
        desired_options = desired_module.options or {}
        changed = False
        for name in required:
            if name in desired_options and options.get(name) != desired_options[name]:
                options[name] = desired_options[name]
                changed = True
            elif (
                desired_options.get("enabled") is False
                and name not in desired_options
                and name in options
            ):
                # Disabled cutover: the obsolete required value is cleared
                # from applied state along with its desired removal.  A
                # host still present in desired state is retained, matching
                # what the pre-pull guard compared it against.
                options.pop(name)
                changed = True
        if changed:
            module_state.options = options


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


def _enforce_finalize_adoption_gate(
    project_path: Path,
    state: Any,
    *,
    confirm_contract_adoption: bool,
    acknowledge_contract_vintage: bool = False,
) -> None:
    """Recheck applicable installed targets before the locked publication.

    Runs after the dependency sync, lockfile publication and wiring
    regeneration have written their targets, and before adoption is
    recorded or ``state.yml`` publishes: a pulled target that broke a
    recorded step's witness, lockstep or package proof refuses here, so
    the journal stays ``finishing`` with the completion unadvanced.  The
    refusal appends update-specific recovery guidance: tracked witness
    repairs cannot ride a resume (journal ownership refuses them), so
    the operator either resumes acknowledged with the gap outstanding or
    reconciles manually and restarts from a fresh recorded set.  The
    posture dispatch mirrors apply's recorded-evidence
    gate: confirmation and plain runs stop on recorded evidence, while
    acknowledgement keeps its bypass for content and package gaps but
    not for recorded lockstep.  Unrecorded gaps stay outstanding for the
    recorder to report, exactly as a fresh plain preflight would have
    named them before the first pull.
    """
    if not isinstance(state, QuickScaleState):
        return
    try:
        if acknowledge_contract_vintage and not confirm_contract_adoption:
            _enforce_recorded_adoption_content_for_state(
                state, project_path, lockstep_only=True
            )
            return
        _enforce_recorded_adoption_content_for_state(
            state, project_path, check_module_mint=confirm_contract_adoption
        )
    except _RecordedEvidenceError as error:
        reset_restore = (
            "git reset --mixed <pre_update_head> (the commit recorded in "
            ".quickscale/update-journal.yml), git restore --staged "
            "--worktree -- . to return every tracked file to that "
            "baseline, remove the journal, .quickscale/update-staging/ "
            "and any file the attempt itself created that the baseline "
            "commit lacks (preserve pre-existing ignored files such as "
            ".env, even if the attempt rewrote them)"
        )
        tail = (
            "Editing tracked files while the journal is pending is "
            "refused by resume ownership, so a plain retry over an "
            "uncommitted fix refuses again."
        )
        manual = (
            f"reconcile manually: {reset_restore}, commit the tracked "
            "fix, then re-run 'quickscale update' with the same options "
            "as the refused run (acknowledgement does not bypass the "
            "repaired lockstep refusal, but retains its bypass for other "
            f"gaps the original run admitted). {tail}"
        )
        sealed = (
            "failures naming targets under modules/ belong to the sealed "
            "candidate: do not edit or commit the pulled module tree — "
            "publish a corrected sealed candidate upstream and re-seal "
            "it first"
        )
        module_failures = [
            failure
            for failure in error.failures
            if failure.path == "modules" or failure.path.startswith("modules/")
        ]
        if module_failures and len(module_failures) == len(error.failures):
            # Every failed target sits in a sealed module tree: a local
            # edit committed there is drift the next update refuses, so
            # recovery is a corrected candidate, never a tracked fix.
            guidance = (
                f"To recover this interrupted update, {sealed}; then "
                f"reconcile manually: {reset_restore}; then re-run "
                "'quickscale update' with the same options as the refused "
                "run once the corrected candidate is sealed. Until then "
                "the journal stays retained and blocks apply, deploy and "
                f"remove. {tail}"
            )
            if not error.lockstep_failures:
                guidance += (
                    " An acknowledged resume publishes the recorded set "
                    "with these gaps outstanding where acknowledgement "
                    "applies."
                )
        elif error.lockstep_failures:
            # Acknowledgement never bypasses a recorded lockstep refusal,
            # so offering it here would send the operator into the same
            # refusal; only the manual path recovers a lockstep gap.
            guidance = f"To recover this interrupted update, {manual}"
            if module_failures:
                guidance += (
                    " Failures naming targets under modules/ belong to "
                    "the sealed candidate: publish a corrected sealed "
                    "candidate upstream and re-seal it rather than "
                    "editing the pulled tree locally."
                )
        else:
            guidance = (
                "To recover this interrupted update, either resume with "  # noqa: S608 - operator diagnostic text, not SQL
                "'quickscale update --acknowledge-contract-vintage' to "
                "publish the recorded module set with this gap outstanding "
                f"(status keeps naming it), or {manual}"
            )
            if module_failures:
                guidance += (
                    " Failures naming targets under modules/ belong to "
                    "the sealed candidate: publish a corrected sealed "
                    "candidate upstream and re-seal it rather than "
                    "editing the pulled tree locally."
                )
        raise click.ClickException(
            f"{error.message}\n{guidance}"  # noqa: S608 - operator diagnostic text, not SQL
        ) from error


def _finalize_update_set(
    project_path: Path,
    state: Any,
    targets: list[_ModuleUpdateTarget],
    *,
    confirm_contract_adoption: bool,
    acknowledge_contract_vintage: bool = False,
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
    _enforce_finalize_adoption_gate(
        project_path,
        state,
        confirm_contract_adoption=confirm_contract_adoption,
        acknowledge_contract_vintage=acknowledge_contract_vintage,
    )

    adoption = _finalize_contract_adoption(
        project_path, state, confirm_contract_adoption, acknowledge_contract_vintage
    )
    _reconcile_required_cutover_options(project_path, state)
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
