"""Journal, rollback, and target helpers for the module update flow.

The command orchestration stays in :mod:`quickscale_cli.commands._module_update`,
which re-exports these names so existing patch targets keep working.
"""

from __future__ import annotations

import io
import os
import subprocess
import tarfile
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import click
import yaml

from quickscale_cli.commands._module_shared import _UpdatePathSnapshot
from quickscale_cli.commands._module_update_identity import (
    _collect_update_migration_identity,
    _get_update_migration_issues,
    _is_frozen_update_vintage,
    _update_migration_identity_reason,
    _UpdateMigrationIdentityError,
)

import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._remove_recovery as _remove_recovery
import quickscale_cli.commands._module_update_ownership as _module_update_ownership
import quickscale_cli.commands._module_update_seal as _module_update_seal
import quickscale_core.manifest.loader_errors as _loader_errors
import quickscale_core.schema.state_schema as _state_schema
import quickscale_core.utils.git_errors as _git_errors
from quickscale_core.utils.regular_file import ProjectInputError, read_regular_bytes
from quickscale_core.generator.project_blocks import managed_region_paths


_MODULE_UPDATE_REMOTE = "https://github.com/Experto-AI/quickscale.git"
_REMOVAL_STORE_PREFIX = _remove_recovery.RECOVERY_DIRECTORY.as_posix()


def _is_removal_store_path(path: str) -> bool:
    """Return whether *path* is the removal store or one of its children."""
    return path == _REMOVAL_STORE_PREFIX or path.startswith(_REMOVAL_STORE_PREFIX + "/")


@dataclass(frozen=True)
class _UpdateOutcome:
    """Reportable result of the locked update sequence."""

    failed_modules: list[str]
    updated_modules: list[str]
    lock_failed: bool
    wiring_failed: bool
    set_failed: str | None = None


def _abort_pending_merge(project_path: Path) -> None:
    """Best-effort abort of a failed subtree merge so a retry is not wedged."""
    subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "merge", "--abort"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )


def _rollback_failed_module_update(
    project_path: Path,
    snapshots: list[_UpdatePathSnapshot],
) -> str | None:
    """Restore recorded module update snapshots after a failed mutation."""
    _abort_pending_merge(project_path)
    try:
        _module_update_io._restore_update_snapshots_atomically(project_path, snapshots)
    except Exception as rollback_error:
        return f"Rollback also failed: {rollback_error}"

    _module_update_io._refresh_git_index_after_update_rollback(project_path, snapshots)
    click.secho("✅ Restored pre-pull update snapshot", fg="green")
    return None


def _report_module_update_error(name: str, error: Exception) -> None:
    """Preserve the update command's type-specific failure reports."""
    if isinstance(error, _state_schema.StateError):
        click.secho(
            f"❌ Failed to load .quickscale/state.yml: {error}",
            fg="red",
            err=True,
        )
        click.echo(
            "💡 Fix .quickscale/state.yml or regenerate it with 'quickscale apply' "
            "before updating modules.",
            err=True,
        )
        return

    click.secho(f"❌ Failed to update {name}: {error}", fg="red", err=True)
    if isinstance(error, _loader_errors.ManifestError):
        click.echo(
            f"💡 Fix modules/{name}/module.yml or remove and re-embed the module.",
            err=True,
        )
    elif isinstance(error, _git_errors.GitError):
        click.echo(f"💡 Tip: Check for conflicts in modules/{name}/", err=True)
    elif isinstance(error, _loader_errors.ModuleVersionMismatchError):
        click.echo(
            "\n💡 Update QuickScale to the latest version before updating modules.",
            err=True,
        )
    elif isinstance(error, _UpdateMigrationIdentityError):
        click.echo(
            "\n💡 An update must keep every applied migration file "
            "byte-identical — under an unchanged version label, and on every "
            "pull from the migration freeze vintage on: replacing one would "
            "leave the database's applied schema unidentified. Reconcile the "
            "embedded module content before updating, or move to the new "
            "content through a fresh database.",
            err=True,
        )
    elif isinstance(error, _module_update_seal._UpdateSealError):
        click.echo(
            "\n💡 An update pulls only content that matches the module's "
            "immutable release tag for this QuickScale version. If you "
            "maintain the release, publish the split branch and seal the tag, "
            "then retry; otherwise update QuickScale to a released version.",
            err=True,
        )


def _restore_module_from_baseline(
    project_path: Path,
    pre_update_head: str,
    module_name: str,
    *,
    journal: Any | None = None,
) -> bool:
    """Prove a module that did not reach its target is safe to pull again.

    A module at the pre-update baseline (worktree and index) needs no restore:
    deleting it and checking it back out would open an unnecessary destructive
    window between those two steps.  An absent live module is accepted only
    when the index still carries the baseline or recorded target image the
    compensation left; any other content is operator work or an unrecorded
    change, so the resume must not delete it.

    Returns ``False`` when the module path is not in the baseline.

    Raises:
        _UpdateJournalError: When the module holds unrecorded content.
    """
    module_prefix = f"modules/{module_name}"
    if not _module_update_io._path_in_commit(
        project_path, pre_update_head, module_prefix
    ):
        return False
    if not os.path.lexists(project_path / module_prefix):
        target_tree = None
        intents = None
        if journal is not None:
            intents = getattr(journal, "intents", {}) or {}
            for target in journal.targets:
                if target.name == module_name:
                    target_tree = _module_update_ownership._resolve_target_tree(
                        project_path, target.name, target.commit_sha
                    )
                    break
        if not _module_update_ownership._absent_module_index_owned(
            project_path,
            module_prefix,
            pre_update_head,
            target_tree,
            intents,
        ):
            raise _module_update_journal._UpdateJournalError(
                f"{module_name!r} is absent with a staged module image that is "  # noqa: S608 - operator diagnostic text, not SQL
                "not its pre-update baseline or recorded target; resuming "
                "would restore over operator work. Reconcile the module set "
                "manually."
            )
        # The compensation moved the module aside before it was interrupted;
        # restore the complete baseline from the pre-update commit.
        _module_update_io._restore_non_region_paths(
            project_path, pre_update_head, [module_prefix]
        )
        return True
    if not _module_update_ownership._module_matches_baseline(
        project_path, module_prefix, pre_update_head
    ):
        raise _module_update_journal._UpdateJournalError(
            f"{module_name!r} holds content other than its pre-update "  # noqa: S608 - operator diagnostic text, not SQL
            "baseline; resuming would discard work done after the "
            "interruption. Reconcile the module set manually, then remove "
            f"{_module_update_journal.UPDATE_JOURNAL_RELATIVE_PATH}."
        )
    return True


def _journal_set_commit(project_path: Path, journal: Any) -> str | None:
    """Return the commit that carries the journal's set transaction id."""
    head = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "rev-parse", "HEAD"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if not head or head == journal.pre_update_head:
        return None
    committed = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "rev-list",
            "--first-parent",
            "--reverse",
            f"{journal.pre_update_head}..HEAD",
        ],
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if committed.returncode != 0:
        return None
    marker = f"QS-Update-Transaction: {journal.transaction_id}"
    for commit in committed.stdout.split():
        body = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "log", "-1", "--format=%B", commit],  # noqa: S607
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
        if body.returncode == 0 and marker in body.stdout:
            return commit
    return None


def _journal_unowned_commits(project_path: Path, journal: Any) -> list[str]:
    """Return commits after the interruption that the transaction does not own.

    A commit belongs to the interrupted transaction when it carries the
    journal's transaction id, when it is a transport commit for a recorded
    module target, or when it only touches managed-region files (recovery
    preserves their content outside the markers) or the journal and its lock.
    Any other commit is operator work the resume must not restore over.  Only
    the first-parent chain is inspected: a squash merge's side-branch commits
    carry the merge's module content, which that merge already covers.
    """
    commits = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "rev-list",
            "--first-parent",
            "--reverse",
            f"{journal.pre_update_head}..HEAD",
        ],
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if commits.returncode != 0:
        raise _module_update_journal._UpdateJournalError(
            "Cannot inspect the commits made after the interrupted update; "
            "fix the repository state and retry."
        )

    target_prefixes = tuple(f"modules/{target.name}" for target in journal.targets)
    journal_path = str(_module_update_journal.UPDATE_JOURNAL_RELATIVE_PATH)
    owned_paths = set(managed_region_paths())
    owned_paths.update(
        {
            journal_path,
            str(_module_update_journal.UPDATE_JOURNAL_TEMP_RELATIVE_PATH),
        }
    )
    owned_paths.add(str(Path(".quickscale") / "state.lock"))
    owned_paths.add(_REMOVAL_STORE_PREFIX)
    owned_paths.add(_module_update_journal._journal_staging_relative_prefix(journal))
    state_stage_prefix = (
        _module_update_journal._journal_state_stage_prefix(journal) or None
    )

    unowned: list[str] = []
    for commit in commits.stdout.split():
        body = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "log", "-1", "--format=%B", commit],  # noqa: S607 - PATH-resolved executable by design
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
        if body.returncode != 0:
            raise _module_update_journal._UpdateJournalError(
                f"Cannot read commit {commit[:12]} while resuming the "
                "interrupted update; fix the repository state and retry."
            )
        if f"QS-Update-Transaction: {journal.transaction_id}" in body.stdout:
            continue
        changed = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [  # noqa: S607 - PATH-resolved executable by design
                "git",
                "diff-tree",
                "--name-only",
                "-r",
                "-z",
                f"{commit}^1",
                commit,
            ],
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
        if changed.returncode != 0:
            raise _module_update_journal._UpdateJournalError(
                f"Cannot inspect commit {commit[:12]} while resuming the "
                "interrupted update; fix the repository state and retry."
            )
        paths = [path for path in changed.stdout.split("\0") if path]
        if not paths:
            continue
        if all(
            path in owned_paths
            or (state_stage_prefix is not None and path.startswith(state_stage_prefix))
            or _is_removal_store_path(path)
            or any(
                path == prefix or path.startswith(prefix + "/")
                for prefix in target_prefixes
            )
            for path in paths
        ):
            continue
        named = ", ".join(paths[:5])
        if len(paths) > 5:
            named += ", …"
        unowned.append(f"{commit[:12]} ({named})")
    return unowned


def _wheel_output_proves(
    project_path: Path,
    outputs: dict[str, tuple[str, ...]],
    intents: dict[str, str],
    relative: str,
    set_commit: str | None = None,
    journal: Any = None,
) -> bool:
    """Return whether the local-wheel cache still holds its final image.

    An intent whose rename never landed leaves the baseline preimage
    (or absence) in place; that proves the completed set only when no
    pin at the set commit references the missing wheel.  A published
    wheel that went missing never proves.
    """
    from quickscale_cli.commands._module_update_wheel_cache import (
        _set_commit_references_wheel,
    )

    expected = intents.get(relative)
    if expected is None:
        recorded = outputs.get(relative, ())
        expected = recorded[-1] if recorded else None
    if expected is None:
        return False
    current = _module_update_ownership._path_digest(project_path / relative)
    if current != "absent" and current == expected:
        return True
    if outputs.get(relative):
        return False
    if set_commit is None or journal is None:
        return False
    baseline = _module_update_ownership._commit_path_digest(
        project_path, journal.pre_update_head, relative
    )
    if current != baseline:
        return False
    return not _set_commit_references_wheel(
        project_path, set_commit, journal, Path(relative).name
    )


def _tracked_deletion_state(
    project_path: Path, set_commit: str, relative: str
) -> bool | None:
    """Return the deletion verdict, or ``None`` when the path was never tracked."""
    parent = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "rev-parse", f"{set_commit}^"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    parent_path = (
        _module_update_ownership._commit_path_digest(
            project_path, parent.stdout.strip(), relative
        )
        if parent.returncode == 0 and parent.stdout.strip()
        else "absent"
    )
    if parent_path == "absent":
        return None
    return not os.path.lexists(project_path / relative)


def _tracked_output_proves(
    project_path: Path,
    set_commit: str,
    outputs: dict[str, tuple[str, ...]],
    intents: dict[str, str],
    relative: str,
) -> bool:
    """Return whether one tracked output still matches the set commit's image."""
    expected_tree = _module_update_ownership._commit_tree_at(
        project_path, set_commit, relative
    )
    if expected_tree is not None:
        current_tree = _module_update_ownership._worktree_tree_at(
            project_path, relative
        )
        return current_tree == expected_tree
    expected: str | None = _module_update_ownership._commit_path_digest(
        project_path, set_commit, relative
    )
    if expected == "absent":
        deletion = _tracked_deletion_state(project_path, set_commit, relative)
        if deletion is not None:
            return deletion
        expected = intents.get(relative)
        if expected is None:
            recorded = outputs.get(relative, ())
            expected = recorded[-1] if recorded else None
        if expected is None:
            return False
    current = _module_update_ownership._path_digest(project_path / relative)
    if current != expected:
        return False
    expected_mode = _module_update_ownership._commit_path_mode(
        project_path, set_commit, relative
    )
    current_mode = _module_update_ownership._git_file_mode(project_path / relative)
    return not (
        expected_mode is not None
        and current_mode is not None
        and current_mode != expected_mode
    )


def _journal_outputs_prove_set(project_path: Path, journal: Any) -> bool:
    """Return whether every recorded output matches the set commit's image."""
    set_commit = _journal_set_commit(project_path, journal)
    if set_commit is None:
        return False
    outputs = getattr(journal, "outputs", {}) or {}
    intents = getattr(journal, "intents", {}) or {}
    if not outputs and not intents:
        # A legacy journal records no receipts; the set commit's tree is the
        # only final-image witness, so a later tracked change refuses.
        diff = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "diff", "--quiet", set_commit, "--", "."],  # noqa: S607
            cwd=project_path,
            capture_output=True,
            check=False,
        )
        return diff.returncode == 0
    for relative in set(outputs) | set(intents):
        if relative.startswith(".quickscale/wheels/"):
            if not _wheel_output_proves(
                project_path, outputs, intents, relative, set_commit, journal
            ):
                return False
            continue
        if not _tracked_output_proves(
            project_path, set_commit, outputs, intents, relative
        ):
            return False
    return True


def _journal_target_prefixes(journal: Any) -> tuple[set[str], dict[str, str]]:
    """Return the recorded module prefixes and their names."""
    prefixes = {f"modules/{target.name}" for target in journal.targets}
    names = {f"modules/{target.name}": target.name for target in journal.targets}
    return prefixes, names


def _fixed_dirty_paths(
    project_path: Path, journal: Any, package: str | None
) -> list[str]:
    """Return dirty tracking paths, ignored module files and unsafe regions."""
    target_prefixes, _ = _journal_target_prefixes(journal)
    tracking_paths = _module_update_io._update_tracking_paths(package)
    index_tree = _module_update_ownership._write_index_tree(project_path)
    dirty: list[str] = []
    for entry in tracking_paths:
        if not _module_update_ownership._tracking_path_owned(
            project_path, journal, entry, index_tree
        ):
            dirty.append(entry)
    for prefix in target_prefixes:
        dirty.extend(
            _module_update_ownership._ignored_files_under(project_path, prefix)
        )
    for relative in sorted(managed_region_paths()):
        if not _module_update_ownership._region_restore_safe(project_path, relative):
            dirty.append(relative)
    return dirty


def _status_path(line: str) -> str | None:
    """Return the effective path named by one porcelain status line."""
    if not line.strip():
        return None
    path = line[3:].strip()
    if " -> " in path:
        path = path.split(" -> ", 1)[1]
    return path.strip('"')


def _status_path_is_transient(project_path: Path, path: str, journal: Any) -> bool:
    """Return whether a status path is this transaction's transient state."""
    if path in {
        str(_module_update_journal.UPDATE_JOURNAL_RELATIVE_PATH),
        str(_module_update_journal.UPDATE_JOURNAL_TEMP_RELATIVE_PATH),
        str(Path(".quickscale") / "state.lock"),
    }:
        return True
    staging_parent = _module_update_journal.UPDATE_STAGING_RELATIVE_PATH.as_posix()
    if path == staging_parent or path.startswith(staging_parent + "/"):
        return True
    state_stage_prefix = _module_update_journal._journal_state_stage_prefix(journal)
    if state_stage_prefix and path.startswith(state_stage_prefix):
        return True
    if _is_removal_store_path(path):
        return True
    return path.startswith(".quickscale/wheels/") and (
        _module_update_ownership._wheel_cache_owned(project_path, journal, path)
    )


def _module_path_owned(
    project_path: Path,
    journal: Any,
    path: str,
    target_prefixes: set[str],
    target_names: dict[str, str],
    target_trees: dict[str, str | None],
    module_verdicts: dict[str, bool],
) -> bool | None:
    """Return module-tree ownership for *path*, or ``None`` for a non-module."""
    module_prefix = next(
        (
            prefix
            for prefix in target_prefixes
            if path == prefix or path.startswith(prefix + "/")
        ),
        None,
    )
    if module_prefix is None:
        return None
    if module_prefix not in target_trees:
        target_trees[module_prefix] = _module_update_ownership._resolve_target_tree(
            project_path,
            target_names[module_prefix],
            next(
                target.commit_sha
                for target in journal.targets
                if target.name == target_names[module_prefix]
            ),
        )
    if module_prefix not in module_verdicts:
        recorded = getattr(journal, "outputs", {}) or {}
        intents = getattr(journal, "intents", {}) or {}
        module_verdicts[module_prefix] = (
            _module_update_ownership._module_matches_baseline_or_target(
                project_path,
                module_prefix,
                journal.pre_update_head,
                target_trees[module_prefix],
                recorded.get(module_prefix, ()),
                intents,
            )
        )
    return module_verdicts[module_prefix]


def _status_dirty_paths(
    project_path: Path, journal: Any, package: str | None
) -> list[str]:
    """Return status paths that are not this transaction's owned work."""
    target_prefixes, target_names = _journal_target_prefixes(journal)
    tracking_paths = _module_update_io._update_tracking_paths(package)
    region_paths = set(managed_region_paths())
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
        raise _module_update_journal._UpdateJournalError(
            "Cannot inspect the working tree while resuming the interrupted "
            "update; fix the repository state and retry."
        )
    target_trees: dict[str, str | None] = {}
    module_verdicts: dict[str, bool] = {}
    dirty: list[str] = []
    for line in status.stdout.splitlines():
        path = _status_path(line)
        if path is None or _status_path_is_transient(project_path, path, journal):
            continue
        if path in region_paths:
            continue
        owned = _module_path_owned(
            project_path,
            journal,
            path,
            target_prefixes,
            target_names,
            target_trees,
            module_verdicts,
        )
        if owned is not None:
            if not owned:
                dirty.append(path)
            continue
        if any(
            path == entry or path.startswith(entry + "/") for entry in tracking_paths
        ):
            continue
        dirty.append(path)
    return dirty


def _journal_dirty_paths(
    project_path: Path, journal: Any, package: str | None
) -> list[str]:
    """Return changed paths the resume cannot prove are the transaction's own.

    Every path the resume would overwrite is checked by content: a module tree
    may hold the pre-update baseline, its recorded target, a recorded output,
    an intended image or a proved post-pull index; a tracking path's worktree
    and stage may hold the baseline, a recorded output, an intended image or be
    absent (its mid-restore state, whose recreation discards no content).
    Ignored files under a recursively restored path are inspected separately
    because ``git status`` hides them, and a region file may only be staged
    when its outside-region content already matches the worktree.
    """
    fixed = _fixed_dirty_paths(project_path, journal, package)
    status = _status_dirty_paths(project_path, journal, package)
    return list(dict.fromkeys([*fixed, *status]))


def _baseline_migration_identity(
    project_path: Path,
    pre_update_head: str,
    module_prefix: str,
) -> dict[str, str] | None:
    """Read a module's applied migration hashes from the pre-update commit."""
    archived = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "archive", "--format=tar", f"{pre_update_head}:{module_prefix}"],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        capture_output=True,
        check=False,
    )
    if archived.returncode != 0:
        return None
    module_name = Path(module_prefix).name
    with TemporaryDirectory(prefix="quickscale-update-baseline-") as temp_dir:
        extracted = Path(temp_dir) / module_name
        extracted.mkdir()
        with tarfile.open(fileobj=io.BytesIO(archived.stdout), mode="r:") as archive:
            archive.extractall(extracted, filter="data")
        return _collect_update_migration_identity(Path(temp_dir), module_name)


def _resume_identity_guard(
    project_path: Path,
    state: Any,
    target: Any,
    pre_update_head: str,
    installed_version: str,
) -> None:
    """Re-run the applied migration-content guard for an already-pulled module.

    A crash can leave a module at its target after the pull but before (or
    during) the identity check.  Skipping the module on content alone would
    silently accept a rewrite the original run refused, so compare the
    baseline's applied hashes with the target's.
    """
    module_state = state.modules.get(target.name)
    applied_version = module_state.version if module_state is not None else None
    reason = _update_migration_identity_reason(applied_version, installed_version)
    if reason is None:
        return
    module_prefix = f"modules/{target.name}"
    applied_identity = _baseline_migration_identity(
        project_path, pre_update_head, module_prefix
    )
    if applied_identity is None and _is_frozen_update_vintage(applied_version):
        raise _module_update_journal._UpdateJournalError(
            "the applied migration content identity could not be established "
            f"for the frozen vintage '{applied_version}': restore the embedded "
            "module tree before updating"
        )
    issues = _get_update_migration_issues(
        applied_identity,
        _collect_update_migration_identity(project_path, module_prefix),
    )
    if issues:
        raise _module_update_journal._UpdateJournalError(
            f"applied migration content changed {reason}: " + "; ".join(issues)
        )


def _journal_seal_plan(target: Any) -> Any:
    """Build the pull seam for one recorded target without re-resolving it."""
    return _module_update_seal._UpdateSealPlan(
        module=target.name,
        version=target.version,
        tag=f"splits/{target.name}-module/{target.version}",
        tag_sha=target.commit_sha,
        branch=target.branch,
        branch_sha=target.commit_sha,
    )


def _journal_baseline_package(
    project_path: Path,
    pre_update_head: str,
) -> str | None:
    """Resolve the project package from the journal's pre-update baseline."""
    archived = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "show", f"{pre_update_head}:.quickscale/state.yml"],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if archived.returncode == 0:
        try:
            document = yaml.safe_load(archived.stdout) or {}
        except yaml.YAMLError:
            document = {}
        package = (
            document.get("project", {}).get("package")
            if isinstance(document, dict)
            else None
        )
        if isinstance(package, str) and package:
            return package

    desired = project_path / "quickscale.yml"
    try:
        payload = read_regular_bytes(desired)
    except ProjectInputError as error:
        raise _module_update_journal._UpdateJournalError(
            f"Cannot read the desired project package: {error}. "
            f"Fix or replace {desired} and re-run 'quickscale update' "
            "to resume the recorded set. No recovery step was run."
        ) from error
    if payload is None:
        return None
    try:
        document = yaml.safe_load(payload.decode("utf-8")) or {}
    except UnicodeDecodeError, yaml.YAMLError:
        document = {}
    package = (
        document.get("project", {}).get("package")
        if isinstance(document, dict)
        else None
    )
    if isinstance(package, str) and package:
        return package
    return None
