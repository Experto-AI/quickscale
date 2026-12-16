"""Git index checkpointing, staging, and pre-embed dirty-tree checks.

Implementation detail of :mod:`quickscale_cli.commands.apply_command`;
collaborators are resolved through the sibling modules that define
them (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

import click


# AF6 Phase 2 — core step bodies
from quickscale_cli.commands._types import _GitIndexTreeSnapshot

import quickscale_cli.commands._types as _types
import quickscale_core.utils.git_repo as _git_repo


_APPLY_RECOVERY_LEDGER_RELATIVE_PATH = f".quickscale/{_types._APPLY_RECOVERY_FILENAME}"


def _capture_git_index_snapshot(project_path: Path) -> _GitIndexTreeSnapshot | None:
    """Capture the current git index tree for later index-only restoration."""
    try:
        result = subprocess.run(
            ["git", "write-tree"],  # noqa: S607 - PATH-resolved executable by design
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as error:
        click.secho(
            f"❌ Failed to snapshot git index before apply checkpoint: {error}",
            fg="red",
            err=True,
        )
        return None
    if result.returncode != 0:
        click.secho(
            "❌ Failed to snapshot git index before apply checkpoint.",
            fg="red",
            err=True,
        )
        if result.stderr:
            click.echo(result.stderr.strip(), err=True)
        return None

    tree_id = result.stdout.strip()
    if not tree_id:
        click.secho(
            "❌ Failed to snapshot git index before apply checkpoint: git write-tree returned no tree id.",
            fg="red",
            err=True,
        )
        return None

    return _types._GitIndexTreeSnapshot(tree_id=tree_id)


def _restore_git_index_snapshot(
    project_path: Path,
    snapshot: _GitIndexTreeSnapshot,
) -> bool:
    """Restore the git index snapshot after an apply-owned checkpoint failure."""
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "read-tree", "--reset", snapshot.tree_id],  # noqa: S607 - PATH-resolved executable by design
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as error:
        click.secho(
            f"❌ Failed to restore git index after apply checkpoint failure: {error}",
            fg="red",
            err=True,
        )
        return False
    if result.returncode == 0:
        return True

    click.secho(
        "❌ Failed to restore git index after apply checkpoint failure.",
        fg="red",
        err=True,
    )
    if result.stderr:
        click.echo(result.stderr.strip(), err=True)
    return False


def _restore_failed_apply_checkpoint(
    project_path: Path,
    snapshot: _GitIndexTreeSnapshot,
) -> None:
    """Best-effort index restore for failed apply-owned checkpoint commands."""
    if _restore_git_index_snapshot(project_path, snapshot):
        return

    click.secho(
        "❌ QuickScale could not restore the git index after the failed apply checkpoint.",
        fg="red",
        err=True,
    )


def _stage_and_commit_with_index_restore(
    project_path: Path,
    *,
    stage_cmd: list[str],
    stage_description: str,
    commit_cmd: list[str],
    commit_description: str,
) -> bool:
    """Run an apply-owned stage/commit pair and restore the prior index on failure."""
    snapshot = _capture_git_index_snapshot(project_path)
    if snapshot is None:
        return False

    staged, _ = _run_command(stage_cmd, project_path, stage_description)
    if not staged:
        _restore_failed_apply_checkpoint(project_path, snapshot)
        return False

    committed, _ = _run_command(commit_cmd, project_path, commit_description)
    if committed:
        return True

    _restore_failed_apply_checkpoint(project_path, snapshot)
    return False


def _git_index_has_changes(project_path: Path, paths: list[str]) -> bool | None:
    """Return whether the index differs from ``HEAD`` under *paths*.

    ``None`` means the comparison could not be made, so the caller must treat
    the checkpoint as failed rather than silently committing or skipping.
    """
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "--literal-pathspecs", "diff", "--cached", "--quiet", "--", *paths],  # noqa: S607 - PATH-resolved executable by design
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as error:
        click.secho(
            f"❌ Failed to inspect staged apply paths: {error}",
            fg="red",
            err=True,
        )
        return None
    if result.returncode == 0:
        return False
    if result.returncode == 1:
        return True

    click.secho(
        "❌ Failed to inspect staged apply paths.",
        fg="red",
        err=True,
    )
    if result.stderr:
        click.echo(result.stderr.strip(), err=True)
    return None


def _checkpoint_path_groups(
    project_path: Path,
    owned_paths: list[str],
) -> tuple[list[str], list[str]] | None:
    """Return the checkpoint's owned files and the ones the worktree can stage.

    Directories are expanded to their concrete files so an ignore rule on the
    module directory cannot reject a pathspec that names it.  A file recorded
    only in ``HEAD`` is included for the commit (an interrupted staged
    deletion) but not staged again.
    """
    tracked = _git_path_names(project_path, ["ls-files", "-z", "--", *owned_paths])
    if tracked is None:
        return None
    untracked = _git_path_names(
        project_path,
        ["ls-files", "--others", "--exclude-standard", "-z", "--", *owned_paths],
    )
    if untracked is None:
        return None

    candidates: set[str] = set()
    stageable: set[str] = set()
    for path in owned_paths:
        if path in tracked or path in untracked:
            candidates.add(path)
            stageable.add(path)
            continue

        tracked_children = {child for child in tracked if child.startswith(f"{path}/")}
        untracked_children = {
            child for child in untracked if child.startswith(f"{path}/")
        }
        candidates.update(tracked_children | untracked_children)
        stageable.update(tracked_children | untracked_children)

        head_children = _git_path_names(
            project_path,
            ["ls-tree", "-r", "--name-only", "-z", "HEAD", "--", path],
        )
        if head_children is None:
            return None
        candidates.update(head_children)
        stageable.update(
            child for child in head_children if child in tracked or child in untracked
        )

    return sorted(candidates), sorted(stageable)


def _git_path_names(project_path: Path, arguments: list[str]) -> set[str] | None:
    """Return the NUL-delimited path names from one read-only Git query."""
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "--literal-pathspecs", *arguments],  # noqa: S607 - PATH-resolved executable by design
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as error:
        click.secho(
            f"❌ Failed to inspect QuickScale apply paths: {error}",
            fg="red",
            err=True,
        )
        return None
    if result.returncode != 0:
        click.secho(
            "❌ Failed to inspect QuickScale apply paths.",
            fg="red",
            err=True,
        )
        if result.stderr:
            click.echo(result.stderr.strip(), err=True)
        return None
    return {path for path in result.stdout.split("\0") if path}


def _commit_module_index(
    project_path: Path,
    message: str,
    candidates: list[str],
    stageable: list[str],
) -> bool:
    """Commit the checkpoint from a temporary index built on ``HEAD``.

    A path-limited ``git commit`` reads worktree bytes for its pathspec, which
    would recommit a local copy whose deletion is already staged.  Building the
    commit from a temporary index keeps those staged deletions, applies the
    stageable worktree files, and leaves every unrelated staged edit out of the
    commit.
    """
    stageable_set = set(stageable)
    head_only = [path for path in candidates if path not in stageable_set]

    with tempfile.TemporaryDirectory(prefix="quickscale-apply-commit-") as temp_dir:
        environment = {
            **os.environ,
            "GIT_INDEX_FILE": str(Path(temp_dir) / "index"),
        }
        prepared, _ = _run_command(
            ["git", "read-tree", "HEAD"],
            project_path,
            "Preparing the module checkpoint index",
            env=environment,
        )
        if not prepared:
            return False

        if stageable:
            staged, _ = _run_command(
                ["git", "--literal-pathspecs", "add", "-A", "-f", "--", *stageable],
                project_path,
                "Staging apply-owned module files",
                env=environment,
            )
            if not staged:
                return False

        if head_only:
            removed, _ = _run_command(
                [
                    "git",
                    "--literal-pathspecs",
                    "rm",
                    "--cached",
                    "-f",
                    "--",
                    *head_only,
                ],
                project_path,
                "Recording owned module deletions",
                env=environment,
            )
            if not removed:
                return False

        committed, _ = _run_command(
            ["git", "commit", "-m", message],
            project_path,
            f"Committing: {message}",
            env=environment,
        )
        return committed


def _commit_module_checkpoint(
    project_path: Path,
    message: str,
    module_name: str,
) -> bool:
    """Commit one module's embed checkpoint with its owned path set.

    The owned set is the authoritative QuickScale files plus
    ``modules/<module>``.  The transient recovery ledger and unrelated staged
    edits are never staged, and an unchanged owned set succeeds without
    creating an empty commit.
    """
    owned_paths = _types._get_module_checkpoint_paths(module_name)
    groups = _checkpoint_path_groups(project_path, owned_paths)
    if groups is None:
        return False
    candidates, stageable = groups
    if not candidates:
        return True

    snapshot = _capture_git_index_snapshot(project_path)
    if snapshot is None:
        return False

    if stageable:
        staged, _ = _run_command(
            ["git", "--literal-pathspecs", "add", "-A", "-f", "--", *stageable],
            project_path,
            f"Staging apply-owned module files for: {message}",
        )
        if not staged:
            _restore_failed_apply_checkpoint(project_path, snapshot)
            return False

    has_changes = _git_index_has_changes(project_path, candidates)
    if has_changes is None:
        _restore_failed_apply_checkpoint(project_path, snapshot)
        return False
    if not has_changes:
        return True

    if _commit_module_index(project_path, message, candidates, stageable):
        return True

    _restore_failed_apply_checkpoint(project_path, snapshot)
    return False


def _untrack_tracked_apply_recovery_ledger(project_path: Path) -> bool:
    """Commit the index removal of an already-tracked apply recovery ledger.

    An older QuickScale release could commit the transient ledger into project
    history.  Git's own unfiltered subtree cleanliness check then refuses the
    first ``git subtree add`` while the live worktree copy differs from the
    tracked blob.  Removing only the index entry keeps the old blob in history,
    leaves the transient worktree file in place, and lets the real subtree add
    proceed.  The removal is its own commit before the first embed.  A retry
    after a stop between the index removal and its commit resumes that same
    commit rather than mistaking the staged deletion for completed work.
    """
    ledger_path = _APPLY_RECOVERY_LEDGER_RELATIVE_PATH
    try:
        probe = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "rev-parse", "--git-dir"],  # noqa: S607 - PATH-resolved executable by design
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as error:
        click.secho(
            f"❌ Failed to inspect the git repository before embedding: {error}",
            fg="red",
            err=True,
        )
        return False
    if probe.returncode != 0:
        # Not a repository: embed validation refuses later with its own message.
        return True

    tracked = _git_path_names(project_path, ["ls-files", "-z", "--", ledger_path])
    if tracked is None:
        return False
    index_tracks = bool(tracked)

    head_probe = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "cat-file", "-e", f"HEAD:{ledger_path}"],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    head_tracks = head_probe.returncode == 0

    if not head_tracks:
        if not index_tracks:
            return True
        # Merely staged, never committed: dropping the index entry needs no
        # history entry, and the worktree file stays transient.
        staged_only, _ = _run_command(
            ["git", "rm", "--cached", "-f", "--", ledger_path],
            project_path,
            "Untracking transient apply recovery ledger",
        )
        return staged_only

    snapshot = _capture_git_index_snapshot(project_path)
    if snapshot is None:
        return False

    if index_tracks:
        # ``-f`` discards only the transient ledger's staged index copy.  The
        # worktree record and the committed blob stay untouched; without it an
        # older apply that staged a ledger update before stopping leaves three
        # differing versions and blocks the subtree add.
        staged, _ = _run_command(
            ["git", "rm", "--cached", "-f", "--", ledger_path],
            project_path,
            "Untracking transient apply recovery ledger",
        )
        if not staged:
            _restore_failed_apply_checkpoint(project_path, snapshot)
            return False
    # Otherwise a previous attempt stopped after ``git rm --cached`` and before
    # its commit.  The staged deletion below is still the work to publish.

    # The removal is the only history change: a separate checkpoint must not
    # absorb unrelated staged edits.  The pre-embed gate already refuses those,
    # so a difference here means the assumption was broken.
    diff_result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "diff", "--cached", "--name-only", "-z"],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if diff_result.returncode != 0:
        click.secho(
            "❌ Failed to inspect staged changes before untracking the apply "
            "recovery ledger.",
            fg="red",
            err=True,
        )
        if diff_result.stderr:
            click.echo(diff_result.stderr.strip(), err=True)
        _restore_failed_apply_checkpoint(project_path, snapshot)
        return False
    staged_paths = {path for path in diff_result.stdout.split("\0") if path}
    if staged_paths != {ledger_path}:
        click.secho(
            "❌ Cannot untrack the legacy apply recovery ledger because "
            "unrelated staged changes are present.",
            fg="red",
            err=True,
        )
        _restore_failed_apply_checkpoint(project_path, snapshot)
        return False

    committed, _ = _run_command(
        ["git", "commit", "-m", "Untrack transient apply recovery ledger"],
        project_path,
        "Committing transient apply recovery ledger untracking",
    )
    if committed:
        return True

    _restore_failed_apply_checkpoint(project_path, snapshot)
    return False


def _run_command(
    cmd: list[str],
    cwd: Path,
    description: str,
    capture: bool = True,
    env: dict[str, str] | None = None,
) -> tuple[bool, str]:
    """Run a shell command with progress output

    Args:
        cmd: Command and arguments
        cwd: Working directory
        description: Description for progress output
        capture: Whether to capture output
        env: Optional environment dict for the subprocess.
            When ``None`` (default), the subprocess inherits the parent's
            environment (``os.environ``).

    Returns:
        Tuple of (success, output)

    """
    click.echo(f"⏳ {description}...")
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            cmd,
            cwd=cwd,
            capture_output=capture,
            text=True,
            errors="replace",
            check=False,
            env=env,
        )
        if result.returncode == 0:
            click.secho(f"✅ {description}", fg="green")
            return True, result.stdout if capture else ""
        else:
            click.secho(f"❌ {description} failed", fg="red")
            if capture and result.stderr:
                click.echo(result.stderr, err=True)
            return False, result.stderr if capture else ""
    except FileNotFoundError as e:
        click.secho(f"❌ Command not found: {cmd[0]}", fg="red", err=True)
        return False, str(e)
    except Exception as e:
        click.secho(f"❌ Unexpected error: {e}", fg="red", err=True)
        return False, str(e)


def _init_git(project_path: Path) -> bool:
    """Initialize git repository"""
    success, _ = _run_command(
        ["git", "init"],
        project_path,
        "Initializing git repository",
    )
    return success


def _git_commit(
    project_path: Path,
    message: str,
    *,
    module_name: str | None = None,
    operation_token: str | None = None,
) -> bool:
    """Create a git commit.

    A fresh project's initial commit carries every generated file.  A module
    embed checkpoint passes *module_name* and commits only that module's owned
    paths, so the transient recovery ledger and unrelated staged edits stay out
    of project history.  *operation_token* (the admitted apply operation's
    token) is recorded as a commit trailer so a retry can prove this
    operation embedded the module.
    """
    if operation_token:
        message = f"{message}\n\nQuickScale-Operation: {operation_token}"
    if module_name is not None:
        return _commit_module_checkpoint(project_path, message, module_name)

    return _stage_and_commit_with_index_restore(
        project_path,
        stage_cmd=["git", "add", "-A"],
        stage_description=f"Staging files for: {message}",
        commit_cmd=["git", "commit", "-m", message],
        commit_description=f"Committing: {message}",
    )


def _init_git_with_config(output_path: Path) -> None:
    """Initialize git repository with configuration."""
    if not _init_git(output_path):
        click.secho("⚠️  Git initialization failed, continuing...", fg="yellow")
        return

    subprocess.run(
        ["git", "config", "user.email", "quickscale@example.com"],  # noqa: S607 - PATH-resolved executable by design
        cwd=output_path,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "QuickScale"],  # noqa: S607 - PATH-resolved executable by design
        cwd=output_path,
        capture_output=True,
    )

    if not _git_commit(output_path, "Initial project structure"):
        click.secho("⚠️  Initial commit failed, continuing...", fg="yellow")


def _list_git_changed_paths(
    project_path: Path,
    git_args: list[str],
    *,
    description: str,
) -> list[str]:
    """Return changed git paths for pre-embed safety checks."""
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", *git_args],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        click.secho(
            f"\n❌ Failed to inspect {description} before module embedding.",
            fg="red",
            err=True,
        )
        if result.stderr:
            click.echo(result.stderr.strip(), err=True)
        raise click.Abort()

    return sorted({line.strip() for line in result.stdout.splitlines() if line.strip()})


def _commit_pending_config_changes(output_path: Path) -> None:
    """Commit pending QuickScale config changes before module embedding

    Stages and commits authoritative QuickScale config/state changes so
    git subtree operations have a clean working directory. Called before
    embedding modules in existing projects.

    Args:
        output_path: Path to the project directory

    """
    if _git_repo.is_working_directory_clean(output_path):
        return

    staged_paths = _list_git_changed_paths(
        output_path,
        ["diff", "--cached", "--name-only"],
        description="staged changes",
    )
    unstaged_paths = _list_git_changed_paths(
        output_path,
        ["diff", "--name-only"],
        description="unstaged changes",
    )
    untracked_paths = _list_git_changed_paths(
        output_path,
        ["ls-files", "--others", "--exclude-standard"],
        description="untracked files",
    )

    dirty_paths = sorted(set(staged_paths) | set(unstaged_paths) | set(untracked_paths))
    unrelated_dirty_paths = [
        path
        for path in dirty_paths
        if not _types._is_pre_embed_allowed_dirty_path(path)
    ]
    checkpoint_paths = _types._get_pre_embed_checkpoint_paths(dirty_paths)

    if unrelated_dirty_paths:
        click.secho(
            "\n❌ Cannot embed modules during 'quickscale apply' because unrelated staged, unstaged, or untracked changes are present:",
            fg="red",
            err=True,
        )
        for path in unrelated_dirty_paths:
            click.echo(f"  • {path}", err=True)
        click.echo(
            "\n💡 Commit, stash, or clean the unrelated changes and re-run 'quickscale apply'. Existing-project apply only permits dirty authoritative QuickScale files in quickscale.yml, .quickscale/state.yml, or .quickscale/config.yml before module embedding.",
            err=True,
        )
        raise click.Abort()

    if not checkpoint_paths:
        return

    if _stage_and_commit_with_index_restore(
        output_path,
        stage_cmd=["git", "add", "--", *checkpoint_paths],
        stage_description="Staging pending QuickScale configuration changes",
        commit_cmd=[
            "git",
            "commit",
            "-m",
            "Update QuickScale configuration",
            "--",
            *checkpoint_paths,
        ],
        commit_description="Committing pending QuickScale configuration changes",
    ):
        return

    click.secho(
        "\n❌ Cannot continue 'quickscale apply' because QuickScale could not checkpoint managed configuration changes before module embedding.",
        fg="red",
        err=True,
    )
    raise click.Abort()
