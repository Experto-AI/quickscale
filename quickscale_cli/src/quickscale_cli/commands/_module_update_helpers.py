"""Journal, rollback, and target helpers for the module update flow.

The command orchestration stays in :mod:`quickscale_cli.commands._module_update`,
which re-exports these names so existing patch targets keep working.
"""

from __future__ import annotations

import io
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


def _rollback_failed_module_update(
    project_path: Path,
    snapshots: list[_UpdatePathSnapshot],
) -> str | None:
    """Restore recorded module update snapshots after a failed mutation."""
    try:
        _module_update_io._restore_update_snapshots(snapshots)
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
) -> bool:
    """Restore one module tree from the journal's pre-update commit.

    Only a module whose pull did not commit can be restored to a clean tree:
    a committed pull would leave staged differences against HEAD, so a retry
    cannot pull over it.  The worktree and stage must hold the pre-update
    baseline; any other content is operator work (or an unrecorded change) the
    resume must not delete.  Returns ``False`` when the module path is not in
    the baseline or the restoration is not clean.

    Raises:
        _UpdateJournalError: When the module holds unrecorded content.
    """
    module_prefix = f"modules/{module_name}"
    if not _module_update_io._path_in_commit(
        project_path, pre_update_head, module_prefix
    ):
        return False
    if not _module_update_ownership._module_matches_baseline(
        project_path, module_prefix, pre_update_head
    ):
        raise _module_update_journal._UpdateJournalError(
            f"{module_name!r} holds content other than its pre-update "  # noqa: S608 - operator diagnostic text, not SQL
            "baseline; resuming would discard work done after the "
            "interruption. Reconcile the module set manually, then remove "
            f"{_module_update_journal.UPDATE_JOURNAL_RELATIVE_PATH}."
        )
    _module_update_io._remove_update_path(project_path / module_prefix)
    restored = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "checkout", pre_update_head, "--", module_prefix],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if restored.returncode != 0:
        return False
    status = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "status", "--porcelain", "--", module_prefix],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    return status.returncode == 0 and not status.stdout.strip()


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


def _journal_skip_paths() -> set[str]:
    """Return paths that are transient QuickScale artifacts, not operator work."""
    return {
        str(_module_update_journal.UPDATE_JOURNAL_RELATIVE_PATH),
        str(_module_update_journal.UPDATE_JOURNAL_TEMP_RELATIVE_PATH),
        # The advisory lock is created while this check runs; it is a
        # transient QuickScale artifact, not operator work.
        str(Path(".quickscale") / "state.lock"),
    }


def _journal_git_status_lines(project_path: Path) -> list[str]:
    """Return the working tree's porcelain status lines."""
    status = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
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
    return status.stdout.splitlines()


def _journal_tracking_dirty_paths(
    project_path: Path,
    journal: Any,
    tracking_paths: list[str],
    index_tree: str | None,
) -> list[str]:
    """Return tracking paths the resume cannot prove are the transaction's own."""
    # Tracking paths are checked even when their status is clean: an ignored
    # file under a managed directory is invisible to ``git status`` but would
    # be deleted by the recursive restore.
    return [
        entry
        for entry in tracking_paths
        if not _module_update_ownership._tracking_path_owned(
            project_path, journal, entry, index_tree
        )
    ]


def _journal_ignored_module_paths(
    project_path: Path,
    target_prefixes: dict[str, str],
) -> list[str]:
    """Return ignored files under every recorded module tree."""
    # Ignored files under a module tree are invisible to ``git status`` and
    # would be deleted when that tree is restored from the baseline.
    ignored_paths: list[str] = []
    for prefix in target_prefixes:
        ignored_paths.extend(
            _module_update_ownership._ignored_files_under(project_path, prefix)
        )
    return ignored_paths


def _journal_region_dirty_paths(
    project_path: Path,
    region_paths: set[str],
) -> list[str]:
    """Return managed-region files whose staged copy would lose worktree work."""
    # Region files keep worktree content outside the markers; only a staged
    # copy that differs there would be lost when recovery stages the file.
    return [
        relative
        for relative in sorted(region_paths)
        if not _module_update_ownership._region_restore_safe(project_path, relative)
    ]


def _journal_status_path(line: str) -> str | None:
    """Return the changed path a porcelain status line names."""
    if not line.strip():
        return None
    path = line[3:].strip()
    if " -> " in path:
        path = path.split(" -> ", 1)[1]
    return path.strip('"')


def _journal_status_module_dirty(
    project_path: Path,
    journal: Any,
    path: str,
    *,
    target_prefixes: dict[str, str],
    target_names: dict[str, str],
    recorded_outputs: dict[str, tuple[str, ...]],
    module_verdicts: dict[str, bool],
    target_trees: dict[str, str | None],
) -> bool | None:
    """Return whether *path* is a dirty module path, or ``None`` if it is not."""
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
            target_prefixes[module_prefix],
        )
    if module_prefix not in module_verdicts:
        module_verdicts[module_prefix] = (
            _module_update_ownership._module_matches_baseline_or_target(
                project_path,
                module_prefix,
                journal.pre_update_head,
                target_trees[module_prefix],
                recorded_outputs.get(module_prefix, ()),
            )
        )
    return not module_verdicts[module_prefix]


def _journal_dirty_paths(
    project_path: Path, journal: Any, package: str | None
) -> list[str]:
    """Return changed paths the resume cannot prove are the transaction's own.

    Every path the resume would overwrite is checked by content: a module tree
    may hold the pre-update baseline, its recorded target, or a digest the
    interrupted run recorded; a tracking path's worktree and stage may hold the
    baseline, a recorded output, or be absent (its mid-restore state, whose
    recreation discards no content).  Ignored files under a recursively
    restored path are inspected separately because ``git status`` hides them,
    and a region file may only be staged when its outside-region content
    already matches the worktree.
    """
    target_prefixes = {
        f"modules/{target.name}": target.commit_sha for target in journal.targets
    }
    target_names = {f"modules/{target.name}": target.name for target in journal.targets}
    tracking_paths = _module_update_io._update_tracking_paths(package)
    recorded_outputs = getattr(journal, "outputs", {}) or {}
    region_paths = set(managed_region_paths())
    skip_paths = _journal_skip_paths()
    status_lines = _journal_git_status_lines(project_path)
    index_tree = _module_update_ownership._write_index_tree(project_path)

    dirty: list[str] = []
    seen: set[str] = set()

    def add(path: str) -> None:
        if path not in seen:
            seen.add(path)
            dirty.append(path)

    for entry in _journal_tracking_dirty_paths(
        project_path, journal, tracking_paths, index_tree
    ):
        add(entry)
    for ignored in _journal_ignored_module_paths(project_path, target_prefixes):
        add(ignored)
    for relative in _journal_region_dirty_paths(project_path, region_paths):
        add(relative)

    module_verdicts: dict[str, bool] = {}
    target_trees: dict[str, str | None] = {}
    for line in status_lines:
        path = _journal_status_path(line)
        if (
            path is None
            or path in skip_paths
            or path in region_paths
            or _is_removal_store_path(path)
        ):
            continue
        module_dirty = _journal_status_module_dirty(
            project_path,
            journal,
            path,
            target_prefixes=target_prefixes,
            target_names=target_names,
            recorded_outputs=recorded_outputs,
            module_verdicts=module_verdicts,
            target_trees=target_trees,
        )
        if module_dirty is not None:
            if module_dirty:
                add(path)
            continue
        if any(
            path == entry or path.startswith(entry + "/") for entry in tracking_paths
        ):
            continue
        add(path)
    return dirty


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
    if desired.exists():
        try:
            document = yaml.safe_load(desired.read_text()) or {}
        except yaml.YAMLError:
            document = {}
        package = (
            document.get("project", {}).get("package")
            if isinstance(document, dict)
            else None
        )
        if isinstance(package, str) and package:
            return package
    return None
