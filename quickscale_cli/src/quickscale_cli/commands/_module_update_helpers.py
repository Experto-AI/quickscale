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
import quickscale_cli.commands._module_update_seal as _module_update_seal
import quickscale_core.manifest.loader_errors as _loader_errors
import quickscale_core.project_state_hashes as _project_state_hashes
import quickscale_core.schema.state_schema as _state_schema
import quickscale_core.utils.git_errors as _git_errors
from quickscale_core.generator.island_entries import ISLAND_SHIM_DIRECTORY
from quickscale_core.generator.project_blocks import (
    managed_region_paths,
    strip_managed_region_content,
)


_MODULE_UPDATE_REMOTE = "https://github.com/Experto-AI/quickscale.git"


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
    cannot pull over it.  Returns ``False`` when the module path is not in the
    baseline or the restoration is not clean.
    """
    module_prefix = f"modules/{module_name}"
    if not _module_update_io._path_in_commit(
        project_path, pre_update_head, module_prefix
    ):
        return False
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


def _region_only_difference(
    project_path: Path, journal: Any, relative_path: str
) -> bool:
    """Return whether *relative_path* differs only inside managed regions."""
    baseline = _module_update_io._read_commit_path(
        project_path, journal.pre_update_head, relative_path
    )
    if baseline is None:
        return False
    current_path = project_path / relative_path
    if not current_path.is_file():
        return False
    current = current_path.read_text(encoding="utf-8")
    return strip_managed_region_content(current) == strip_managed_region_content(
        baseline
    )


def _journal_dirty_paths(
    project_path: Path, journal: Any, package: str | None
) -> list[str]:
    """Return dirty paths outside the interrupted transaction's own outputs."""
    allowed_prefixes = {f"modules/{target.name}" for target in journal.targets}
    allowed_prefixes.update(
        {
            str(_module_update_journal.UPDATE_JOURNAL_RELATIVE_PATH),
            # The advisory lock is created while this check runs; it is a
            # transient QuickScale artifact, not operator work.
            str(Path(".quickscale") / "state.lock"),
            ".quickscale/state.yml",
            ".quickscale/config.yml",
            "pyproject.toml",
            "poetry.lock",
        }
    )
    if package:
        allowed_prefixes.update(
            {
                f"{package}/settings/modules.py",
                f"{package}/urls_modules.py",
                f"{package}/quickscale_managed",
                ISLAND_SHIM_DIRECTORY,
                *_project_state_hashes.DEFAULT_MANAGED_PROJECT_PATHS,
            }
        )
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
    region_paths = set(managed_region_paths())
    dirty: list[str] = []
    for line in status.stdout.splitlines():
        if not line.strip():
            continue
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        path = path.strip('"')
        if any(
            path == prefix or path.startswith(prefix + "/")
            for prefix in allowed_prefixes
        ):
            continue
        if path in region_paths and _region_only_difference(
            project_path, journal, path
        ):
            continue
        dirty.append(path)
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
