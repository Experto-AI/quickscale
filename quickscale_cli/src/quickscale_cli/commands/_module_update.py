"""Module update flow, local guards, and the update command.

Implementation detail of :mod:`quickscale_cli.commands.module_commands`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import click

from quickscale_cli.commands._module_update_flow import (
    _acquire_update_lock as _acquire_update_lock,
    _ensure_authoritative_state_for_update as _ensure_authoritative_state_for_update,
    _format_required_module_error as _format_required_module_error,
    _load_update_state as _load_update_state,
    _missing_required_module_error as _missing_required_module_error,
    _preflight_local_guards as _preflight_local_guards,
    _refuse_package_disagreement as _refuse_package_disagreement,
    _refuse_resume_package_disagreement as _refuse_resume_package_disagreement,
    _regenerate_update_wiring as _regenerate_update_wiring,
    _report_update_outcome as _report_update_outcome,
    _resolve_pre_update_head as _resolve_pre_update_head,
    _validate_update_preconditions as _validate_update_preconditions,
    update as update,
)
from quickscale_cli.commands._module_update_target import (
    _module_matches_target as _module_matches_target,
)
from quickscale_cli.commands._module_update_finalize import (
    _finalize_update_set as _finalize_update_set,
)
from quickscale_cli.commands._module_update_helpers import (
    _MODULE_UPDATE_REMOTE as _MODULE_UPDATE_REMOTE,
    _UpdateOutcome as _UpdateOutcome,
    _journal_baseline_package as _journal_baseline_package,
    _journal_outputs_prove_set as _journal_outputs_prove_set,
    _journal_set_commit as _journal_set_commit,
    _journal_dirty_paths as _journal_dirty_paths,
    _journal_seal_plan as _journal_seal_plan,
    _journal_unowned_commits as _journal_unowned_commits,
    _report_module_update_error as _report_module_update_error,
    _restore_module_from_baseline as _restore_module_from_baseline,
    _resume_identity_guard as _resume_identity_guard,
    _rollback_failed_module_update as _rollback_failed_module_update,
)
from quickscale_cli.commands._module_update_wheel_cache import (
    _journal_wheel_refusal as _journal_wheel_refusal,
)
from quickscale_cli.commands._module_update_identity import (
    _collect_update_migration_identity,
    _get_update_migration_issues,
    _is_frozen_update_vintage,
    _update_migration_identity_reason,
    _UpdateMigrationIdentityError,
)
from quickscale_cli.commands._module_update_journal import (
    _ModuleUpdateTarget,
    _UpdateJournalError,
)

import quickscale_core as _quickscale_core
import quickscale_core.project_state_manager as _project_state_manager
import quickscale_core.utils.git_errors as _git_errors
import quickscale_core.utils.git_subtree as _git_subtree
import quickscale_cli.commands._module_shared as _module_shared
import quickscale_cli.commands._module_update_guard as _module_update_guard
import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._module_update_ownership as _module_update_ownership
import quickscale_cli.commands._operation_admission as _operation_admission
import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._module_update_journal_staging as _module_update_journal_staging
import quickscale_cli.commands._module_update_conflict as _module_update_conflict
import quickscale_cli.commands._module_update_seal as _module_update_seal


def _update_single_module(
    name: str,
    info: Any,
    default_remote: str,
    no_preview: bool,
    *,
    seal_plan: _module_update_seal._UpdateSealPlan | None = None,
    resume: bool = False,
) -> _ModuleUpdateTarget | None:
    """Pull one module to its verified target and return its provenance.

    This is the per-module transport step of the journaled set transaction:
    it verifies the seal, pulls the subtree, and checks the
    applied migration identity.  It deliberately does not write state or
    commit tracking files; the set finalization writes ``state.yml`` once and
    commits once after every pull succeeded.
    """
    click.echo(f"\n📥 Updating {name} module...")
    project_path = Path.cwd()

    try:
        # A resume is already authorized by the journal: the transaction owns
        # the module and tracking paths until it completes or is abandoned.
        if not resume and not _module_update_guard._check_local_pre_pull_guard(
            project_path, name, info
        ):
            return None

        # Capture the applied migration content identity before
        # the pull so the pull cannot replace it: an equal version label must
        # keep it, and from the migration freeze vintage on every pull must.
        # A vintage before the freeze is a release upgrade whose database
        # handling is the documented fresh-database path, so it compares
        # nothing there.
        applied_version = info.version if info is not None else None
        applied_migrations = (
            _collect_update_migration_identity(project_path, info.prefix)
            if applied_version is not None
            else None
        )

        # Resolve the sealed tag and prove the canonical split
        # branch tip still carries its tree before the first pull.  The
        # command preflights the whole set and passes the plan in; a direct
        # call resolves its own module first.  The resolved branch SHA is
        # reused for both the subtree pull and state persistence
        # so the pull cannot drift after verification.
        try:
            seal = seal_plan or _module_update_seal._resolve_update_seal(
                default_remote,
                name,
                _quickscale_core.__version__,
            )
        except _module_update_seal._UpdateSealError as seal_error:
            _report_module_update_error(name, seal_error)
            return None
        source_ref = seal.branch_sha

        with TemporaryDirectory(prefix="quickscale-module-update-") as temp_dir:
            try:
                snapshots = _module_update_io._record_update_mutation_snapshots(
                    project_path,
                    info.prefix,
                    Path(temp_dir),
                )
            except (OSError, shutil.Error) as snapshot_error:
                click.secho(
                    f"❌ Failed to create pre-update snapshot for {name}: {snapshot_error}",
                    fg="red",
                    err=True,
                )
                click.echo(
                    "💡 Check disk space and permissions, then retry.",
                    err=True,
                )
                return None

            pre_pull_head = _resolve_pre_update_head(project_path)
            try:
                # Bind the subtree pull to the
                # exact resolved commit SHA so the pulled content matches
                # the commit_sha persisted to state.yml.  Passing the branch
                # name here would allow the pull to drift if the remote
                # branch advances between resolve_remote_ref and subtree.
                #
                # ``git subtree pull <remote> <40-char SHA>
                # --squash`` is verified to work on Git 2.43.0+ because
                # ``git fetch <url> <hex>`` officially supports fully-spelled
                # hex object names and git-subtree forwards the ref to
                # ``git fetch``.  See the hermetic integration proof in
                # ``quickscale_core/tests/test_git_utils.py``
                # (TestSubtreePullWithCommitSha).
                try:
                    output = _git_subtree.run_git_subtree_pull(
                        prefix=info.prefix,
                        remote=default_remote,
                        branch=source_ref,
                        squash=True,
                    )
                except _git_errors.GitError:
                    if not _module_update_conflict._resolve_module_pin_conflict(
                        project_path, info.prefix, source_ref, pre_pull_head
                    ):
                        raise
                    output = "resolved the module pyproject pin conflict"

                installed_version = _module_shared._read_embedded_module_version(
                    project_path, name
                )

                # From the freeze vintage on, a pull must not change
                # applied migration content, and it must not proceed while
                # that content cannot be identified: a frozen project has no
                # fresh-database escape hatch, so an unknown identity refuses
                # the pull instead of silently authorizing it.
                if applied_migrations is None and _is_frozen_update_vintage(
                    applied_version
                ):
                    raise _UpdateMigrationIdentityError(
                        "the applied migration content identity could not be "
                        f"established for the frozen vintage '{applied_version}': "
                        "restore the embedded module tree before updating"
                    )

                # An applied migration file must survive the
                # pull byte-identical — under an unchanged version label, and
                # on every pull from the migration freeze vintage on — so a
                # rewrite or removal raises the identity refusal.
                identity_reason = _update_migration_identity_reason(
                    applied_version, installed_version
                )
                if identity_reason is not None:
                    migration_issues = _get_update_migration_issues(
                        applied_migrations,
                        _collect_update_migration_identity(project_path, info.prefix),
                    )
                    if migration_issues:
                        raise _UpdateMigrationIdentityError(
                            f"applied migration content changed {identity_reason}: "
                            + "; ".join(migration_issues)
                        )
            except Exception as error:
                # A pull that committed is the recorded target: leave it in
                # place so the journaled transaction can re-check it on the
                # next run.  Re-pulling an already merged split commit would
                # not reapply its content.  A pull that failed before its
                # commit is restored from the snapshot as before.
                if _resolve_pre_update_head(project_path) == pre_pull_head:
                    rollback_error = _rollback_failed_module_update(
                        project_path, snapshots
                    )
                    if rollback_error is not None:
                        raise RuntimeError(rollback_error) from error
                else:
                    click.secho(
                        f"ℹ️  {name}'s pull committed; the recorded set is kept "
                        "for the next update to resume.",
                        fg="yellow",
                    )
                raise

        click.secho(f"✅ Updated {name} successfully", fg="green")

        if output and not no_preview:
            click.echo("\n📋 Changes summary:")
            click.echo(output[:500])  # Show first 500 chars

        return _ModuleUpdateTarget(
            name=name,
            version=installed_version,
            branch=seal.branch,
            commit_sha=source_ref,
        )

    except Exception as error:
        _report_module_update_error(name, error)
        return None


def _update_all_modules(
    state: Any,
    *,
    no_preview: bool,
    seal_plans: dict[str, _module_update_seal._UpdateSealPlan] | None = None,
) -> tuple[list[str], list[_ModuleUpdateTarget]]:
    """Pull each installed module in order; stop at the first failure."""
    failed_modules: list[str] = []
    updated_modules: list[_ModuleUpdateTarget] = []
    for name, module_state in state.modules.items():
        plan = (seal_plans or {}).get(name)
        updated = _update_single_module(
            name,
            module_state,
            _MODULE_UPDATE_REMOTE,
            no_preview,
            seal_plan=plan,
        )
        if updated is None:
            failed_modules.append(name)
            break
        updated_modules.append(updated)
    return failed_modules, updated_modules


def _journal_targets_prove_set(project_path: Path, journal: Any, state: Any) -> bool:
    """Return whether every recorded target reached its recorded state."""
    for target in journal.targets:
        module_state = state.modules.get(target.name)
        if module_state is None or module_state.commit_sha != target.commit_sha:
            return False
        if (
            _module_matches_target(
                project_path,
                target,
                tuple(journal.outputs.get(f"modules/{target.name}", ())),
                journal.pre_update_head,
                _MODULE_UPDATE_REMOTE,
            )
            is not True
        ):
            return False
    return True


def _journal_status_is_clean(project_path: Path, journal: Any) -> bool:
    """Return whether the tree holds only this transaction's transient files."""
    status = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "--no-optional-locks",
            "status",
            "--porcelain=v1",
            "--untracked-files=all",
        ],
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if status.returncode != 0:
        return False
    journal_path = str(_module_update_journal.UPDATE_JOURNAL_RELATIVE_PATH)
    transient_paths = {
        journal_path,
        str(_module_update_journal.UPDATE_JOURNAL_TEMP_RELATIVE_PATH),
    }
    staging_parent = _module_update_journal.UPDATE_STAGING_RELATIVE_PATH.as_posix()
    state_stage_prefix = _module_update_journal_staging._journal_state_stage_prefix(
        journal
    )
    for line in status.stdout.splitlines():
        if not line.strip():
            continue
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        path = path.strip('"')
        if path in transient_paths:
            continue
        if path == staging_parent or path.startswith(staging_parent + "/"):
            continue
        if state_stage_prefix and path.startswith(state_stage_prefix):
            continue
        if path == str(Path(".quickscale") / "state.lock"):
            continue
        if path.startswith(".quickscale/wheels/") and (
            _module_update_ownership._wheel_cache_owned(project_path, journal, path)
        ):
            continue
        return False
    return True


def _journal_transaction_complete(
    project_path: Path,
    journal: Any,
    state: Any,
) -> bool:
    """Return whether the interrupted transaction already committed its set."""
    return (
        _journal_set_commit(project_path, journal) is not None
        and _journal_targets_prove_set(project_path, journal, state)
        and _journal_outputs_prove_set(project_path, journal)
        and _journal_status_is_clean(project_path, journal)
    )


def _resume_existing_target(
    project_path: Path,
    state: Any,
    journal: Any,
    target: _ModuleUpdateTarget,
) -> _ModuleUpdateTarget:
    """Re-verify an already-pulled module and return its recorded target."""
    try:
        version = _module_shared._read_embedded_module_version(
            project_path, target.name
        )
    except Exception as error:  # noqa: BLE001 - report as a journal failure
        raise _UpdateJournalError(
            f"The recorded target for {target.name!r} has an invalid "
            f"embedded manifest: {error}. Reconcile the module set "
            "before retrying."
        ) from error
    _resume_identity_guard(
        project_path,
        state,
        target,
        journal.pre_update_head,
        version,
    )
    return _ModuleUpdateTarget(
        name=target.name,
        version=version,
        branch=target.branch,
        commit_sha=target.commit_sha,
    )


def _resume_missing_target(
    project_path: Path,
    state: Any,
    journal: Any,
    target: _ModuleUpdateTarget,
) -> _ModuleUpdateTarget | None:
    """Restore and pull a module that has not reached its recorded target."""
    module_state = state.modules.get(target.name)
    if module_state is None:
        raise _UpdateJournalError(
            f"The interrupted update's state does not list {target.name!r}. "
            "Reconcile .quickscale/state.yml and retry."
        )
    if not _restore_module_from_baseline(
        project_path,
        journal.pre_update_head,
        target.name,
        journal=journal,
    ):
        raise _UpdateJournalError(
            f"{target.name!r} has committed content that differs from both "
            "its baseline and its recorded target. Reconcile the module "
            "set manually."
        )
    result = _update_single_module(
        target.name,
        module_state,
        _MODULE_UPDATE_REMOTE,
        no_preview=True,
        seal_plan=_journal_seal_plan(target),
        resume=True,
    )
    if result is not None and (
        _module_matches_target(
            project_path,
            target,
            tuple(journal.outputs.get(f"modules/{target.name}", ())),
            journal.pre_update_head,
            _MODULE_UPDATE_REMOTE,
        )
        is not True
    ):
        raise _UpdateJournalError(
            f"{target.name!r} did not reach its recorded target "
            f"{target.commit_sha[:12]}. Reconcile the module set manually."
        )
    return result


def _clear_or_refuse_settled_journal(
    project_path: Path,
    journal: Any,
    current_state: Any,
) -> bool:
    """Clear a proved completion or refuse a set-commit mismatch."""
    if current_state is not None and _journal_transaction_complete(
        project_path, journal, current_state
    ):
        _module_update_journal_staging._clear_update_journal_when_proven(
            project_path, journal, complete=True
        )
        click.secho(
            "✅ The interrupted module update already completed; cleared its journal.",
            fg="green",
        )
        return True
    if journal.phase == _module_update_journal.PHASE_COMMITTED:
        raise _UpdateJournalError(  # noqa: S608 - operator diagnostic text, not SQL
            "The update journal records a committed set, but its targets, "  # noqa: S608
            "state or tree no longer prove that commit completed. Resuming "
            "would overwrite work done after it. Reconcile the module set "
            "manually, then remove "
            f"{_module_update_journal.UPDATE_JOURNAL_RELATIVE_PATH}."
        )
    if _journal_set_commit(project_path, journal) is not None:
        # The set commit exists but its final-image proof failed before the
        # committed phase receipt could be written.  Restoring the baseline
        # would overwrite work done after that commit, so refuse instead.
        raise _UpdateJournalError(  # noqa: S608 - operator diagnostic text, not SQL
            "The update journal's set commit exists, but its targets, "  # noqa: S608
            "state or tree no longer prove that commit completed. Resuming "
            "would overwrite work done after it. Reconcile the module set "
            "manually, then remove "
            f"{_module_update_journal.UPDATE_JOURNAL_RELATIVE_PATH}."
        )
    return False


def _resume_journaled_update(
    project_path: Path,
    journal: Any,
    *,
    confirm_contract_adoption: bool,
    acknowledge_contract_vintage: bool = False,
) -> _UpdateOutcome:
    """Complete the module set recorded by an interrupted update.

    Completed pulls are left in place: re-pulling an already merged split
    commit would report the target integrated without reapplying content.
    Remaining modules are pulled, then finalized with one state write.
    """
    _refuse_resume_package_disagreement(project_path, journal.pre_update_head)
    if not _module_update_io._commit_exists(project_path, journal.pre_update_head):
        raise _UpdateJournalError(
            "The journal records a pre-pull commit that is not in this "
            "repository. Reconcile the module set manually, then remove the "
            "journal before pulling again."
        )
    if not _module_update_io._is_ancestor(project_path, journal.pre_update_head):
        raise _UpdateJournalError(
            "The journal's pre-pull commit is not reachable from HEAD, so its "
            "module set cannot be restored safely. Reconcile the module set "
            "manually, then remove the journal."
        )

    # A crash after the set commit but before the journal clear left a
    # completed transaction.  Verify it against the recorded targets and the
    # committed tree, then clear the journal without undoing the adoption or
    # writing a second set commit.
    try:
        current_state = _project_state_manager.ProjectStateManager(
            project_path
        ).load_state()
    except Exception:  # noqa: BLE001 - a missing/corrupt state is handled below
        current_state = None
    if _clear_or_refuse_settled_journal(project_path, journal, current_state):
        return _UpdateOutcome(
            [], [target.name for target in journal.targets], False, False
        )

    # A pending merge is this transaction's own pull when its paths are under
    # the recorded targets; settle it before the ownership scan, or refuse a
    # foreign merge without aborting it.
    _module_update_conflict._settle_transaction_merge(project_path, journal)

    # Pre-publication stages are the transaction's own.  Refuse another
    # transaction's stage, then remove this transaction's before the baseline
    # restore so a partial stage is never mistaken for operator work.
    _module_update_journal_staging._discard_journal_state_stages(project_path, journal)
    _module_update_journal_staging._discard_journal_staging_root(project_path, journal)

    # A commit after the interruption belongs to this transaction only when it
    # carries the journal's transaction id or is a recorded transport/region
    # change.  Any other commit is operator work the restore below would
    # overwrite, so refuse before any restoration runs.
    unowned_commits = _journal_unowned_commits(project_path, journal)
    if unowned_commits:
        raise _UpdateJournalError(
            "Commits made after the interrupted update are not part of its "  # noqa: S608 - operator diagnostic text, not SQL
            "recorded transaction: " + "; ".join(unowned_commits) + ". "
            "Resuming would restore the transaction's files over them. "
            "Reconcile the module set manually, then remove "
            f"{_module_update_journal.UPDATE_JOURNAL_RELATIVE_PATH}."  # noqa: S608
        )

    package = _journal_baseline_package(project_path, journal.pre_update_head)
    if package is None:
        raise _UpdateJournalError(
            "The journal's pre-update project package could not be resolved. "
            "Fix .quickscale/state.yml or quickscale.yml and re-run "
            "'quickscale update'."
        )

    click.secho(
        "\n⚠️  Resuming the interrupted module update...",
        fg="yellow",
        bold=True,
    )

    # Refuse unrelated operator work before any restoration can stage or
    # commit it.  The transaction's own tracking outputs are allowed; an
    # unrelated staged file would otherwise ride into the restoration commit.
    dirty_paths = _journal_dirty_paths(project_path, journal, package)
    if dirty_paths:
        raise _UpdateJournalError(
            "Uncommitted changes block the interrupted update's resume: "
            + ", ".join(dirty_paths)
            + ". The resume cannot prove they are the transaction's recorded "
            "output, so restoring its baseline would discard them. Stash or "
            "revert them before resuming, or reconcile the module set "
            "manually and remove "
            f"{_module_update_journal.UPDATE_JOURNAL_RELATIVE_PATH}."  # noqa: S608
        )

    wheel_refusal = _journal_wheel_refusal(project_path, journal)
    if wheel_refusal is not None:
        raise _UpdateJournalError(wheel_refusal)

    # The interrupted run may have written tracking files before its commit.
    # Restore them to the pre-update baseline so the pulls and the migration
    # identity guard judge the same applied state the original run used.
    if not _module_update_io._roll_back_partial_module_update(
        project_path,
        journal.pre_update_head,
        [],
        package,
    ):
        raise _UpdateJournalError(
            "The interrupted update's tracking files could not be restored. "
            "Fix the repository state and re-run 'quickscale update'."
        )
    state = _ensure_authoritative_state_for_update(project_path, publish=False)
    if state is None:
        raise _UpdateJournalError(
            "The interrupted update's state could not be loaded after "
            "restoring its baseline. Fix .quickscale/state.yml and re-run "
            "'quickscale update'."
        )

    # A crash can land between the prepared journal write and the fresh run's
    # first pull.  Advance the durable phase before the retry's first pull so
    # the same boundary is recorded on a resumed transaction.
    if journal.phase == _module_update_journal.PHASE_PREPARED:
        _module_update_journal._set_update_journal_phase(
            project_path, _module_update_journal.PHASE_MUTATING
        )

    targets: list[_ModuleUpdateTarget] = []
    failed_modules: list[str] = []
    for target in journal.targets:
        matches = _module_matches_target(
            project_path,
            target,
            tuple(journal.outputs.get(f"modules/{target.name}", ())),
            journal.pre_update_head,
            _MODULE_UPDATE_REMOTE,
        )
        if matches is None:
            raise _UpdateJournalError(
                f"The recorded target {target.commit_sha[:12]} for "
                f"{target.name!r} is not readable from the project or the "
                "module remote. Reconcile the module set manually."
            )
        if matches:
            targets.append(
                _resume_existing_target(project_path, state, journal, target)
            )
            continue
        result = _resume_missing_target(project_path, state, journal, target)
        if result is None:
            failed_modules.append(target.name)
            break
        targets.append(result)

    if failed_modules:
        return _UpdateOutcome(
            failed_modules,
            [target.name for target in targets],
            False,
            False,
            "The interrupted module set could not be completed",
        )
    return _finalize_update_set(
        project_path,
        state,
        targets,
        confirm_contract_adoption=confirm_contract_adoption,
        acknowledge_contract_vintage=acknowledge_contract_vintage,
        transaction_id=journal.transaction_id,
    )


def _run_update_under_lock(
    state: Any,
    project_path: Path,
    *,
    no_preview: bool,
    confirm_contract_adoption: bool,
    allow_local_changes: bool,
    resume_requested: bool = False,
    acknowledge_contract_vintage: bool = False,
) -> _UpdateOutcome:
    """Run the locked journaled update sequence.

    *resume_requested* records the preflight's pending-journal observation; if
    that journal disappears while the lock is acquired, the run refuses.
    """
    lock = _acquire_update_lock(project_path)
    try:
        # A competing apply recovery ledger may have appeared after the
        # preflight.  Re-read it under the shared lock before resuming a
        # journaled set or starting any pull.
        _operation_admission.enforce_project_admission(project_path, operation="update")
        journal = _module_update_journal._load_update_journal(project_path)
        if journal is not None:
            return _resume_journaled_update(
                project_path,
                journal,
                confirm_contract_adoption=confirm_contract_adoption,
                acknowledge_contract_vintage=acknowledge_contract_vintage,
            )
        if resume_requested:
            raise click.ClickException(
                "The interrupted update journal .quickscale/update-journal.yml "
                "disappeared while update waited for the project lock. "
                "Re-run 'quickscale update'."
            )

        # Phase 2.3b: materialize authoritative state before any mutation.
        # The set-scoped call replaces the old per-module materialization, so
        # the whole transaction reads the same state exactly once.
        applied_state = _ensure_authoritative_state_for_update(
            project_path, publish=False
        )
        if applied_state is None:
            click.secho(
                "❌ Cannot update: authoritative project metadata "
                "(slug/package/theme) could not be derived from "
                ".quickscale/state.yml or quickscale.yml.",
                fg="red",
                err=True,
                bold=True,
            )
            click.echo(
                "💡 Fix quickscale.yml or regenerate state with "
                "'quickscale apply' before updating modules.",
                err=True,
            )
            raise click.Abort()
        state = applied_state
        _refuse_package_disagreement(state, project_path)
        # The hand-edit check runs under the lock, after the last read of
        # state and before the first pull, so it judges the tree the update
        # is about to replace.
        _module_update_guard._enforce_no_local_module_changes(
            state,
            project_path,
            allow_local_changes=allow_local_changes,
        )

        local_guard_failure = _preflight_local_guards(project_path, state)
        if local_guard_failure is not None:
            return _UpdateOutcome([local_guard_failure], [], False, False)

        # Verify every installed module's sealed tag and split
        # branch tree before the first pull.  A failure aborts the set
        # without mutating any module.
        seal_plans, seal_failure = _module_update_seal._preflight_update_seals(
            state,
            _MODULE_UPDATE_REMOTE,
            _quickscale_core.__version__,
        )
        if seal_failure is not None:
            failed_name, seal_error = seal_failure
            _report_module_update_error(failed_name, seal_error)
            return _UpdateOutcome([failed_name], [], False, False)

        required_error = _missing_required_module_error(project_path, state, seal_plans)
        if required_error is not None:
            return _UpdateOutcome([], [], False, False, required_error)

        pre_update_head = _resolve_pre_update_head(project_path)
        if not pre_update_head:
            raise _UpdateJournalError(
                "Cannot update: the project has no resolvable HEAD to record "
                "for resumption."
            )

        # Record the whole set before the first pull.  A process
        # that dies mid-set leaves this journal for the next update to resume.
        journal = _module_update_journal._write_update_journal(
            project_path,
            pre_update_head=pre_update_head,
            targets=tuple(
                _ModuleUpdateTarget(
                    name=plan.module,
                    version=plan.version,
                    branch=plan.branch,
                    commit_sha=plan.branch_sha,
                )
                for plan in seal_plans.values()
            ),
        )
        _module_update_journal._set_update_journal_phase(
            project_path, _module_update_journal.PHASE_MUTATING
        )

        failed_modules, updated_modules = _update_all_modules(
            state, no_preview=no_preview, seal_plans=seal_plans
        )
        if failed_modules:
            # Completed pulls stay in place and the journal remains, so the
            # next update resumes the recorded set instead of re-pulling an
            # already merged split commit.
            return _UpdateOutcome(
                failed_modules,
                [target.name for target in updated_modules],
                False,
                False,
            )
        return _finalize_update_set(
            project_path,
            state,
            updated_modules,
            confirm_contract_adoption=confirm_contract_adoption,
            acknowledge_contract_vintage=acknowledge_contract_vintage,
            transaction_id=journal.transaction_id,
        )
    finally:
        lock.release()
