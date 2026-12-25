"""Module-update snapshots, commits, and wiring persistence helpers.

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

from quickscale_cli.commands._module_shared import _UpdatePathSnapshot

import quickscale_core.project_state_hashes as _project_state_hashes
from quickscale_core.generator.analytics_assets import READER_OVERRIDES_RELATIVE_PATH
from quickscale_core.generator.island_entries import ISLAND_SHIM_DIRECTORY
from quickscale_core.generator.project_blocks import (
    ProjectBlockRegionError,
    managed_region_paths,
    restore_managed_region_content,
)
import quickscale_core.utils.git_errors as _git_errors
import quickscale_core.utils.poetry_env as _poetry_env
import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._module_update_ownership as _module_update_ownership
import quickscale_cli.commands._remove_recovery as _remove_recovery
import quickscale_cli.utils.module_wiring_manager as _module_wiring_manager
from quickscale_cli.commands._module_update_publication import (
    _discard_wiring_path as _discard_wiring_path,
    _publish_update_bytes as _publish_update_bytes,
    _publish_wiring_path as _publish_wiring_path,
    _remove_update_path as _remove_update_path,
    _seed_omitted_analytics_inputs,
    _unchanged_linked_analytics_path,
    _validate_linked_analytics_inputs,
    _wiring_publication_paths as _wiring_publication_paths,
    _wiring_refresh_ignore as _wiring_refresh_ignore,
)
from quickscale_cli.commands._module_update_restore import (
    _restore_non_region_paths as _restore_non_region_paths,
)
from quickscale_cli.commands._module_update_wheel_cache import (
    _referenced_wheel_paths as _referenced_wheel_paths,
    _unstage_wheel_cache as _unstage_wheel_cache,
)


#: Build output, VCS data and the update transaction's own transient data are
#: not regeneration inputs.  The supported local-wheel cache stays visible to
#: Poetry, and ``frontend/`` stays because the managed Vite files live there.
_WIRING_REFRESH_HEAVY_NAMES = frozenset(
    {
        ".git",
        ".venv",
        "__pycache__",
        "node_modules",
        "htmlcov",
        ".pytest_cache",
        "static",
        "media",
        "dist",
        "build",
    }
)


def _snapshot_update_path(
    path: Path,
    backup_root: Path,
    label: str,
) -> _UpdatePathSnapshot:
    """Snapshot a file or directory before a module update mutates it."""
    if not path.exists() and not path.is_symlink():
        return _UpdatePathSnapshot(
            path=path,
            backup_path=None,
            existed=False,
            is_dir=False,
        )

    backup_path = backup_root / label
    if path.is_dir() and not path.is_symlink():
        shutil.copytree(path, backup_path)
        return _UpdatePathSnapshot(
            path=path,
            backup_path=backup_path,
            existed=True,
            is_dir=True,
        )

    backup_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, backup_path, follow_symlinks=False)
    return _UpdatePathSnapshot(
        path=path,
        backup_path=backup_path,
        existed=True,
        is_dir=False,
    )


def _restore_update_snapshot(snapshot: _UpdatePathSnapshot) -> None:
    """Restore a single module update snapshot."""
    if not snapshot.existed:
        _remove_update_path(snapshot.path)
        return

    if snapshot.backup_path is None:
        raise RuntimeError(f"Missing rollback payload for {snapshot.path}")

    _remove_update_path(snapshot.path)
    if snapshot.is_dir:
        shutil.copytree(snapshot.backup_path, snapshot.path)
        return

    snapshot.path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(snapshot.backup_path, snapshot.path, follow_symlinks=False)


def _restore_update_snapshots(snapshots: list[_UpdatePathSnapshot]) -> None:
    """Restore all module update snapshots in reverse mutation order."""
    for snapshot in reversed(snapshots):
        _restore_update_snapshot(snapshot)


def _restore_update_snapshots_atomically(
    project_path: Path,
    snapshots: list[_UpdatePathSnapshot],
) -> None:
    """Restore snapshots through the transaction stage, never a live copy.

    A journaled compensation copies each complete image under the transaction
    root and publishes it atomically, so a killed compensation leaves the
    baseline, the staged image or an absent path, never a partial live tree.
    A direct caller without a journal keeps the temporary snapshot restore.
    """
    journal = _module_update_journal._load_update_journal(project_path)
    staging_root = (
        _module_update_journal._journal_staging_root(project_path, journal)
        if journal is not None
        else None
    )
    if staging_root is None:
        _restore_update_snapshots(snapshots)
        return
    restore_root = staging_root / "compensation"
    restore_root.mkdir(parents=True, exist_ok=True)
    for index, snapshot in enumerate(reversed(snapshots)):
        relative = snapshot.path.relative_to(project_path).as_posix()
        if not snapshot.existed:
            _discard_wiring_path(snapshot.path, staging_root)
            continue
        if snapshot.backup_path is None:
            raise RuntimeError(f"Missing rollback payload for {snapshot.path}")
        staged = restore_root / f"{index}-{snapshot.path.name}"
        if staged.exists() or staged.is_symlink():
            _remove_update_path(staged)
        if snapshot.is_dir:
            shutil.copytree(snapshot.backup_path, staged)
        else:
            shutil.copy2(snapshot.backup_path, staged, follow_symlinks=False)
        _publish_wiring_path(project_path, staging_root, relative, staged)


def _record_update_mutation_snapshots(
    project_path: Path,
    module_prefix: str,
    backup_root: Path,
) -> list[_UpdatePathSnapshot]:
    """Snapshot every artifact a subtree update may mutate locally."""
    snapshot_targets = [
        ("module-tree", project_path / module_prefix),
        ("legacy-config-yml", project_path / ".quickscale" / "config.yml"),
        ("state-yml", project_path / ".quickscale" / "state.yml"),
        ("pyproject-toml", project_path / "pyproject.toml"),
        ("poetry-lock", project_path / "poetry.lock"),
        *(
            (f"module-region-{index}", project_path / relative)
            for index, relative in enumerate(managed_region_paths())
        ),
    ]
    return [
        _snapshot_update_path(path, backup_root, label)
        for label, path in snapshot_targets
    ]


def _refresh_git_index_after_update_rollback(
    project_path: Path,
    snapshots: list[_UpdatePathSnapshot],
) -> bool:
    """Best-effort index refresh so restored files do not remain staged."""
    tracked_paths = [
        str(snapshot.path.relative_to(project_path))
        for snapshot in snapshots
        if snapshot.path.exists() or snapshot.existed
    ]
    if not tracked_paths:
        return True

    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "add", "-A", *tracked_paths],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        return True

    click.secho(
        "⚠️  Rollback restored files, but QuickScale could not refresh the git index.",
        fg="yellow",
        err=True,
    )
    if result.stderr:
        click.echo(result.stderr.strip(), err=True)
    return False


def _commit_contract_adoption() -> None:
    """Commit the recorded contract adoption so the tree stays clean.

    ``git subtree pull`` refuses to run on a tree with tracked modifications,
    so the adoption record is written only after the module mutations and
    committed here; the next command's clean-tree check then passes too.
    """
    state_path = Path(".quickscale") / "state.yml"
    commit_message = "chore: record generated-project contract adoption"
    try:
        subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "add", str(state_path)],  # noqa: S607 - PATH-resolved executable by design
            check=True,
            capture_output=True,
            text=True,
        )
        cached_diff = subprocess.run(
            ["git", "diff", "--cached", "--quiet"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            text=True,
        )
        if cached_diff.returncode == 0:
            return
        if cached_diff.returncode != 1:
            raise _git_errors.GitError(
                "Failed to inspect staged changes before recording contract adoption"
            )
        subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "commit", "-m", commit_message],  # noqa: S607 - PATH-resolved executable by design
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as e:
        raise _git_errors.GitError(
            f"Failed to commit the recorded contract adoption: {e.stderr}"
        )


def _regenerate_and_record_managed_wiring(
    project_path: Path,
    project_package: str,
    state: Any,
) -> tuple[bool, str]:
    """Regenerate the managed wiring in a staged copy and publish it atomically.

    Runs once per update, after all module pulls succeeded: regeneration
    validates every embedded manifest against the running core version, so a
    half-updated mixed-version set would fail mid-update.  The regeneration
    runs against an isolated copy, every intended image is recorded in the
    journal before publication, and each live path is replaced atomically, so
    a crash leaves the baseline, a recorded intent or a transaction-owned stage
    instead of a half-written settings file.  A direct caller without a journal
    restores the pre-update wiring from its snapshot when regeneration or hash
    recording fails in-process.  A journaled failure never restores through the
    live tree: each live path stays at its atomic image (baseline, intended or
    absent) and the transaction stage stays for the next update to resume.

    The managed-file hash records are refreshed in the caller's in-memory
    *state* and saved by the set's single ``state.yml`` write, so
    ``quickscale status`` does not report QuickScale's own regeneration as
    drift.
    """
    journal = _module_update_journal._load_update_journal(project_path)
    staging_root = (
        _module_update_journal._journal_staging_root(project_path, journal)
        if journal is not None
        else None
    )
    paths = _wiring_publication_paths(project_package)
    journaled = staging_root is not None
    succeeded = False
    source_dir: TemporaryDirectory | None = None
    with TemporaryDirectory(prefix="quickscale-update-wiring-backup-") as backup_dir:
        snapshots = [
            _snapshot_update_path(
                project_path / relative, Path(backup_dir), f"wiring-{index}"
            )
            for index, relative in enumerate(paths)
        ]
        try:
            _validate_linked_analytics_inputs(project_path)
            if staging_root is not None:
                staging_root.mkdir(parents=True, exist_ok=True)
                source = staging_root / "source"
                if source.exists():
                    shutil.rmtree(source)
                source.parent.mkdir(parents=True, exist_ok=True)
            else:
                source_dir = TemporaryDirectory(
                    prefix="quickscale-update-wiring-source-"
                )
                source = Path(source_dir.name) / "project"
            shutil.copytree(
                project_path,
                source,
                ignore=_wiring_refresh_ignore(project_path),
                symlinks=True,
            )
            _remove_recovery.relocate_internal_symlinks(source, project_path)
            _seed_omitted_analytics_inputs(project_path, source)
            success, message = _module_wiring_manager.regenerate_managed_wiring(
                source,
                project_package=project_package,
            )
            if not success:
                return False, message
            publications: list[tuple[str, Path, str]] = []
            for relative in paths:
                staged = source / relative
                live = project_path / relative
                if relative == ".env" and not staged.exists():
                    continue
                if _unchanged_linked_analytics_path(live, staged, relative):
                    continue
                staged_digest = _module_update_ownership._path_digest(staged)
                live_digest = _module_update_ownership._path_digest(live)
                if staged_digest == live_digest:
                    continue
                publications.append((relative, staged, staged_digest))
            intents = {
                relative: digest
                for relative, _staged, digest in publications
                if digest != "absent"
            }
            if intents:
                _module_update_journal._record_update_journal_intents(
                    project_path, intents
                )
            for relative, staged, _digest in publications:
                _publish_wiring_path(project_path, staging_root, relative, staged)
            _record_managed_wiring_hashes(state, project_path, project_package)
            succeeded = True
        except Exception as error:  # noqa: BLE001 - restore before surfacing
            if not journaled:
                _restore_update_snapshots(snapshots)
            return False, str(error)
        finally:
            if source_dir is not None:
                source_dir.cleanup()
            # Keep a journaled transaction's staged source after a failure so
            # the next update can prove or replace its recorded image; the
            # resume removes only its own staging root.
            if staging_root is not None and succeeded:
                source = staging_root / "source"
                if source.exists():
                    shutil.rmtree(source, ignore_errors=True)
    return True, message


def _refresh_update_lockfile(project_path: Path) -> bool:
    """Refresh ``poetry.lock`` after the module set's dependency entries change.

    Runs once, after every subtree pull and dependency repin, so the lock
    describes the whole updated set instead of an intermediate mix.  A project
    without ``pyproject.toml`` has no Poetry lock to refresh and passes.
    """
    pyproject_path = project_path / "pyproject.toml"
    if not pyproject_path.exists():
        click.echo("  • No pyproject.toml detected; skipping poetry.lock refresh.")
        return True

    click.echo("\n📦 Refreshing poetry.lock...")
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["poetry", "lock"],  # noqa: S607 - PATH-resolved executable by design
            cwd=project_path,
            capture_output=True,
            text=True,
            env=_poetry_env.build_isolated_poetry_env(),
        )
    except OSError as error:
        click.secho(
            f"❌ Failed to run 'poetry lock': {error}",
            fg="red",
            err=True,
        )
        click.echo(
            "💡 Install Poetry and retry, or run 'poetry lock' in the project "
            "before committing.",
            err=True,
        )
        return False

    if result.returncode != 0:
        click.secho("❌ Failed to refresh poetry.lock", fg="red", err=True)
        if result.stderr:
            click.echo(result.stderr.strip(), err=True)
        click.echo(
            "💡 Resolve the dependency error, then run 'poetry lock' in the project.",
            err=True,
        )
        return False

    click.secho("  ✅ poetry.lock refreshed", fg="green")
    return True


def _prepare_update_lockfile(project_path: Path) -> tuple[bool, bytes | None]:
    """Refresh ``poetry.lock`` in an isolated copy and return changed bytes.

    The removal-side helper already owns the isolated copy, the Poetry child
    boundary and the unchanged/symlink refusals; the update transaction reuses
    it and records/publishes the returned bytes itself.
    """
    if not (project_path / "pyproject.toml").exists():
        # Keep the existing refresh-report contract (and its focused failure
        # coverage) even though there is no lockfile to prepare.
        return _refresh_update_lockfile(project_path), None
    from quickscale_cli.commands import _remove_dependency

    return _remove_dependency._refresh_poetry_lock(project_path)


def _record_managed_wiring_hashes(
    state: Any,
    project_path: Path,
    project_package: str,
) -> None:
    """Record the regenerated wiring's hashes in the caller's state object.

    The caller loads state once for the whole module set and saves it once
    for the set; this helper only refreshes the hash records in memory.
    """
    _project_state_hashes.record_managed_file_hashes(
        state.managed_files,
        project_path,
        project_package,
        managed_regions=state.managed_regions,
    )


def _git_tracks_path(path: Path) -> bool:
    """Return whether git tracks any file under *path*."""
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "ls-files", "--", str(path)],  # noqa: S607 - PATH-resolved executable by design
        capture_output=True,
        text=True,
        check=False,
    )
    return bool(result.stdout.strip())


def _path_in_commit(project_path: Path, commit: str, path: str) -> bool:
    """Return whether *commit* holds any file under *path*."""
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "ls-tree", "--name-only", commit, "--", path],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    return bool(result.stdout.strip())


def _read_commit_path(
    project_path: Path, commit: str, relative_path: str
) -> str | None:
    """Return one tracked file's content at *commit*, or None when absent.

    Bytes are decoded without newline translation so a CRLF baseline keeps
    its terminators through region restoration.
    """
    result = subprocess.run(  # noqa: S603, S607 - fixed argv, PATH-resolved git
        ["git", "show", f"{commit}:{relative_path}"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8")


def _commit_exists(project_path: Path, commit: str) -> bool:
    """Return whether *commit* resolves to a commit in this repository."""
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "cat-file", "-e", f"{commit}^{{commit}}"],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0


def _is_ancestor(project_path: Path, ancestor: str) -> bool:
    """Return whether *ancestor* is reachable from the current HEAD."""
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "merge-base", "--is-ancestor", ancestor, "HEAD"],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0


def _commit_module_update_set(
    module_names: list[str],
    project_package: str | None,
    *,
    transaction_id: str | None = None,
) -> bool:
    """Commit the whole updated module set once.

    ``git subtree pull`` creates its own transport commit per module; this
    single commit carries the set's metadata: every pulled module prefix, the
    refreshed ``pyproject.toml``/``poetry.lock``, the staged candidate wheels
    a repin copied into ``.quickscale/wheels``, the surviving legacy
    tracking file, the one authoritative ``state.yml`` write, and the
    regenerated managed wiring and hash records.  The update journal is never
    staged.  Returns ``True`` when a commit moved ``HEAD`` and ``False`` for a
    successful no-op.
    """
    tracked_paths: list[str] = [f"modules/{name}" for name in module_names]
    managed_paths: list[Path] = [
        Path(".quickscale") / "config.yml",
        Path(".quickscale") / "state.yml",
        *_referenced_wheel_paths(module_names),
        Path("pyproject.toml"),
        Path("poetry.lock"),
    ]
    if project_package:
        managed_paths.extend(
            Path(relative) for relative in _managed_update_paths(project_package)
        )
        managed_paths.extend(Path(relative) for relative in managed_region_paths())
    for managed_path in managed_paths:
        # A path that no longer exists but is tracked must be staged so a
        # regeneration that removes a managed file commits its deletion.
        if managed_path.exists() or _git_tracks_path(managed_path):
            tracked_paths.append(str(managed_path))
    if not tracked_paths:
        return False

    try:
        subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "add", "-A", "--", *tracked_paths],  # noqa: S607 - PATH-resolved executable by design
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as e:
        raise _git_errors.GitError(
            f"Failed to stage the updated module set: {e.stderr}"
        )

    cached_diff = subprocess.run(
        ["git", "diff", "--cached", "--quiet"],  # noqa: S607 - PATH-resolved executable by design
        capture_output=True,
        text=True,
    )
    if cached_diff.returncode == 0:
        click.echo("ℹ️  No staged module-set changes detected; skipping commit")
        return False
    if cached_diff.returncode != 1:
        raise _git_errors.GitError(
            "Failed to inspect staged changes before the module-set commit"
        )

    commit_message = "chore(modules): update installed modules"
    if transaction_id:
        commit_message += f"\n\nQS-Update-Transaction: {transaction_id}"
    try:
        subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "commit", "-m", commit_message],  # noqa: S607 - PATH-resolved executable by design
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as e:
        raise _git_errors.GitError(
            f"Failed to commit the updated module set: {e.stderr}"
        )
    return True


def _managed_update_paths(project_package: str | None) -> list[str]:
    """Return the managed wiring paths a module update may rewrite."""
    if not project_package:
        return []
    return [
        f"{project_package}/settings/modules.py",
        f"{project_package}/urls_modules.py",
        f"{project_package}/quickscale_managed",
        ISLAND_SHIM_DIRECTORY,
        *_project_state_hashes.DEFAULT_MANAGED_PROJECT_PATHS,
        READER_OVERRIDES_RELATIVE_PATH,
    ]


def _update_tracking_paths(project_package: str | None) -> list[str]:
    """Return the tracking paths a resume restores from its baseline."""
    # The wheel cache is deliberately not a tracking path: resume owns it
    # per file through its journal receipts, and a directory entry would
    # demand a directory receipt no publication records.
    return [
        *_managed_update_paths(project_package),
        ".quickscale/state.yml",
        ".quickscale/config.yml",
        "pyproject.toml",
        "poetry.lock",
    ]


def _build_restore_paths(
    updated_modules: list[str], project_package: str | None
) -> list[str]:
    """Return the module and tracking paths a rollback restores."""
    return [
        *(f"modules/{name}" for name in updated_modules),
        *_update_tracking_paths(project_package),
    ]


def _prepare_region_restorations(
    project_path: Path, pre_update_head: str
) -> list[tuple[str, str]]:
    """Return the region-bearing files whose managed bodies differ from baseline.

    Outside-region content stays as the operator left it, committed or not.
    Every region's marker structure is validated here, before the caller
    mutates anything, so a malformed file fails the rollback cleanly.
    """
    updates: list[tuple[str, str]] = []
    for relative in managed_region_paths():
        baseline = _read_commit_path(project_path, pre_update_head, relative)
        if baseline is None:
            continue
        current_path = project_path / relative
        if current_path.is_file():
            current = current_path.read_bytes().decode("utf-8")
            restored = restore_managed_region_content(current, baseline)
            if restored != current:
                updates.append((relative, restored))
                continue
            staged = _module_update_ownership._read_index_text(project_path, relative)
            if staged is not None and staged.replace("\r\n", "\n") != restored.replace(
                "\r\n", "\n"
            ):
                # The worktree is already restored but the index still holds
                # the interrupted run's body; stage the restored image too.
                updates.append((relative, restored))
        else:
            updates.append((relative, baseline))
    return updates


def _write_and_stage_region_restorations(
    project_path: Path, region_updates: list[tuple[str, str]]
) -> None:
    """Record, atomically publish and stage the restored region bodies.

    A region file is a tracked replacement: its exact merged image is recorded
    in the journal before the staged complete file replaces the live one, so an
    interruption can never leave a truncated ``Makefile`` or lose the operator's
    outside-region lines.
    """
    journal = _module_update_journal._load_update_journal(project_path)
    staging_root = (
        _module_update_journal._journal_staging_root(project_path, journal)
        if journal is not None
        else None
    )
    for relative, content in region_updates:
        encoded = content.encode("utf-8")
        if journal is not None:
            _module_update_journal._record_update_journal_intents(
                project_path,
                {relative: _module_update_journal._digest_bytes(encoded)},
            )
        _publish_update_bytes(project_path, staging_root, relative, encoded)
    if region_updates:
        subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "add", "--", *[relative for relative, _ in region_updates]],  # noqa: S607 - PATH-resolved executable by design
            cwd=project_path,
            check=True,
            capture_output=True,
            text=True,
        )


def _commit_rollback_changes(project_path: Path, paths: list[str]) -> None:
    """Commit only the staged changes under the restored *paths*.

    Staged changes outside the restored paths (a module repin the
    interrupted set commit already staged, for example) stay in the
    index for the resumed set commit instead of being swept into a
    rollback commit whose tree would reference artifacts it does not
    contain.  Selecting the staged subset first keeps every committed
    pathspec known to git.
    """
    _unstage_wheel_cache(project_path)
    if not paths:
        return
    staged = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "diff", "--cached", "--name-only", "--", *paths],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        capture_output=True,
        text=True,
        check=True,
    )
    files = [line for line in staged.stdout.splitlines() if line.strip()]
    if not files:
        return
    subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "commit",
            "-m",
            "chore: roll back partial module update",
            "--only",
            "--",
            *files,
        ],
        cwd=project_path,
        check=True,
        capture_output=True,
        text=True,
    )


def _roll_back_partial_module_update(
    project_path: Path,
    pre_update_head: str,
    updated_modules: list[str],
    project_package: str | None = None,
) -> bool:
    """Restore module trees and tracking files from a pre-update commit.

    The update flow uses this with an empty module list to restore the
    transaction's tracking files (state, legacy config, pyproject, lock, and
    managed wiring) to the journal's baseline before it resumes a set.
    Passing module names also restores those trees and is used by focused
    recovery tests; the restoration is committed when it stages changes.
    Region-bearing files keep their content outside the managed markers, so
    an operator edit made between the interruption and the retry survives.

    Returns ``True`` when the pre-update content was restored (including the
    case where nothing needed restoring), and ``False`` when the restoration
    failed.  A caller that holds the update journal keeps it on ``False`` so
    the next run can retry the recovery.
    """
    if not pre_update_head:
        return True

    restore_paths = _build_restore_paths(updated_modules, project_package)
    try:
        region_updates = _prepare_region_restorations(project_path, pre_update_head)
        _restore_non_region_paths(project_path, pre_update_head, restore_paths)
        _write_and_stage_region_restorations(project_path, region_updates)
        _commit_rollback_changes(
            project_path,
            [*restore_paths, *[relative for relative, _ in region_updates]],
        )
    except (
        subprocess.CalledProcessError,
        _git_errors.GitError,
        ProjectBlockRegionError,
    ) as error:
        click.secho(
            "⚠️  Failed to roll back the modules updated before the failure; "
            "reconcile the module set before serving.",
            fg="yellow",
            err=True,
        )
        detail = getattr(error, "stderr", "") or str(error)
        if detail:
            click.echo(detail.strip(), err=True)
        return False
    return True
