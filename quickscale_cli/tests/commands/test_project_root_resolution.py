"""One existing-project root beside the selected configuration.

Plan, status and apply resolve the same root: a configuration directory
holding durable project state is the project root even when the directory
is not named for the project slug, so a version-suffixed migration recipient
keeps owning its lock and journal before and after the folder swap and no
unintended child project is created.  A configuration with no beside-config
project keeps explicit standalone creation.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import click
import pytest
import yaml
from click.testing import CliRunner

import quickscale_cli.commands._context as _context
import quickscale_cli.commands._generation_files as _generation_files
import quickscale_cli.commands._generation_target as _generation_target
import quickscale_cli.commands._plan_validation as _plan_validation
import quickscale_cli.commands._status_context as _status_context
import quickscale_cli.commands.apply_support as _apply_support
from quickscale_core.advisory_lock import AdvisoryLock as _AdvisoryLock
from quickscale_core.apply import LedgerManager, RecoveryLedger

from quickscale_cli.commands import _generation
from quickscale_cli.commands._module_update_journal import (
    _ModuleUpdateTarget,
    _write_update_journal,
)
from quickscale_cli.commands.apply_command import apply
from quickscale_cli.commands.plan_command import plan
from quickscale_cli.commands.status_command import status

_CONFIG_TEXT = (
    'version: "1"\n'
    "project:\n"
    "  slug: myapp\n"
    "  package: myapp\n"
    "  theme: showcase_react\n"
    "docker:\n"
    "  start: false\n"
)


def _write_config(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_CONFIG_TEXT)
    return path


def _write_state(root: Path, slug: str = "myapp", package: str | None = None) -> Path:
    state_dir = root / ".quickscale"
    state_dir.mkdir(parents=True, exist_ok=True)
    state_path = state_dir / "state.yml"
    state_path.write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": slug,
                    "package": package or slug,
                    "theme": "showcase_react",
                    "created_at": "2025-12-01T10:00:00",
                    "last_applied": "2025-12-01T12:00:00",
                },
                "modules": {},
            }
        )
    )
    return state_path


def _write_marker(root: Path, name: str) -> Path:
    state_dir = root / ".quickscale"
    state_dir.mkdir(parents=True, exist_ok=True)
    marker = state_dir / name
    marker.write_text("pending\n")
    return marker


def _identity(path: Path) -> tuple[int, int]:
    info = path.stat()
    return info.st_dev, info.st_ino


def _write_bound_backup(parent: Path, root: Path, suffix: str = "-scratch") -> Path:
    dev, ino = _identity(root)
    backup = parent / f".qs-swap-{dev:x}-{ino:x}{suffix}"
    backup_state = backup / ".quickscale"
    backup_state.mkdir(parents=True)
    (backup_state / "apply-recovery.yml").write_text("resume_step_id: null\n")
    return backup


def _write_completion_marker(backup: Path) -> Path:
    marker = backup.with_name(backup.name + ".complete")
    marker.write_text("complete\n")
    return marker


def _write_installing_marker(backup: Path) -> Path:
    marker = backup.with_name(backup.name + ".installing")
    marker.write_text("installing\n")
    return marker


def _write_bound_backup_payload(
    parent: Path, root: Path, filename: str, text: str
) -> Path:
    dev, ino = _identity(root)
    backup = parent / f".qs-swap-{dev:x}-{ino:x}-payload"
    backup.mkdir(parents=True)
    (backup / filename).write_text(text)
    return backup


@pytest.mark.parametrize(
    "marker",
    [None, "update-journal.yml", "apply-recovery.yml"],
    ids=["state", "update-journal", "apply-recovery"],
)
def test_determine_output_path_selects_the_beside_config_project(
    tmp_path: Path, marker: str | None
) -> None:
    """Durable beside-config state makes its directory the apply root."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    if marker is None:
        _write_state(project)
    else:
        _write_marker(project, marker)

    result = _generation_target._determine_output_path(config, "myapp")

    assert result == project.resolve()
    assert not (project / "myapp").exists()


def test_determine_output_path_keeps_the_slug_parent_without_state(
    tmp_path: Path,
) -> None:
    """A planned project in its slug directory stays the apply root."""
    project = tmp_path / "myapp"
    config = _write_config(project / "quickscale.yml")

    result = _generation_target._determine_output_path(config, "myapp")

    assert result == project.resolve()


def test_standalone_config_keeps_explicit_child_creation(
    tmp_path: Path, monkeypatch
) -> None:
    """No beside-config project: standalone creation stays at cwd/slug."""
    scratch = tmp_path / "scratch"
    config = _write_config(scratch / "intent.yml")
    monkeypatch.chdir(scratch)

    assert _generation_target._resolve_existing_project_root(config, "myapp") is None
    assert _generation_target._determine_output_path(config, "myapp") == (
        scratch / "myapp"
    )
    assert _apply_support._resolve_apply_raw_root(config) == scratch / "myapp"
    assert not (scratch / "myapp").exists()


def test_plan_status_and_apply_share_the_version_suffixed_parent(
    tmp_path: Path, monkeypatch
) -> None:
    """Plan, status, raw and parsed apply all resolve the same parent."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    _write_state(project)
    monkeypatch.chdir(project)

    plan_root, plan_config = _plan_validation._detect_existing_project()
    status_root, status_config, status_state = _status_context._detect_project_context()
    parsed_root = _generation_target._determine_output_path(config, "myapp")
    raw_root = _apply_support._resolve_apply_raw_root(config)

    assert plan_root == project.resolve()
    assert plan_config is not None and plan_config.project.slug == "myapp"
    assert status_root == project.resolve()
    assert status_config == project.resolve() / "quickscale.yml"
    assert status_state == project.resolve() / ".quickscale" / "state.yml"
    assert parsed_root == raw_root == project.resolve()
    assert not (project / "myapp").exists()


def test_resolution_follows_the_folder_across_the_migration_swap(
    tmp_path: Path, monkeypatch
) -> None:
    """The same directory owns state after it takes the slug name."""
    recipient = tmp_path / "myapp-v0.91"
    config = _write_config(recipient / "quickscale.yml")
    state_path = _write_state(recipient)
    journal_path = _write_marker(recipient, "update-journal.yml")
    directory_identity = _identity(recipient)
    state_identity = _identity(state_path)
    journal_identity = _identity(journal_path)

    before = _generation_target._determine_output_path(config, "myapp")
    assert before == recipient.resolve()

    swapped = tmp_path / "myapp"
    recipient.rename(swapped)
    monkeypatch.chdir(swapped)

    after = _generation_target._determine_output_path(
        swapped / "quickscale.yml", "myapp"
    )

    assert after == swapped.resolve()
    assert _identity(swapped) == directory_identity
    assert _identity(swapped / ".quickscale" / "state.yml") == state_identity
    assert _identity(swapped / ".quickscale" / "update-journal.yml") == (
        journal_identity
    )
    assert not (swapped / "myapp").exists()


def test_missing_child_under_an_existing_parent_is_not_created(
    tmp_path: Path, monkeypatch
) -> None:
    """Resolution beside the config never creates the slug child."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    _write_state(project)
    monkeypatch.chdir(project)

    _plan_validation._detect_existing_project()
    _status_context._detect_project_context()
    _generation_target._determine_output_path(config, "myapp")

    assert not (project / "myapp").exists()


def test_occupied_child_under_an_existing_parent_is_left_alone(
    tmp_path: Path, monkeypatch
) -> None:
    """A foreign slug child does not divert resolution from the parent."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    _write_state(project)
    child = project / "myapp"
    child.mkdir()
    foreign = child / "notes.txt"
    foreign.write_text("not a project\n")
    monkeypatch.chdir(project)

    root = _generation_target._determine_output_path(config, "myapp")
    plan_root, _ = _plan_validation._detect_existing_project()
    status_root, _, _ = _status_context._detect_project_context()

    assert root == plan_root == status_root == project.resolve()
    assert foreign.read_text() == "not a project\n"
    assert not (child / "manage.py").exists()

    locked_paths: list[Path] = []
    real_acquire = _AdvisoryLock.acquire

    def _recording_acquire(lock) -> object:
        locked_paths.append(lock.project_path)
        return real_acquire(lock)

    monkeypatch.setattr(_AdvisoryLock, "acquire", _recording_acquire)
    result = CliRunner().invoke(
        apply,
        ["--no-docker", "--yes", "--acknowledge-contract-vintage"],
    )

    assert locked_paths, result.output
    assert all(path == project.resolve() for path in locked_paths)
    assert foreign.read_text() == "not a project\n"
    assert not (child / "manage.py").exists()


def test_symlinked_config_in_a_version_suffixed_parent_names_that_parent(
    tmp_path: Path,
) -> None:
    """The config link's referent never selects the root."""
    project = tmp_path / "myapp-v0.91"
    project.mkdir()
    _write_state(project)
    referent = tmp_path / "outside.yml"
    referent.write_text(_CONFIG_TEXT)
    config = project / "quickscale.yml"
    config.symlink_to(referent)

    result = _generation_target._determine_output_path(config, "myapp")

    assert result == project.resolve()


def test_config_through_an_ancestor_alias_names_the_version_suffixed_parent(
    tmp_path: Path,
) -> None:
    """An alias above the project still resolves beside the config."""
    parent = tmp_path / "checkout"
    project = parent / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    _write_state(project)
    alias = tmp_path / "checkout-alias"
    alias.symlink_to(parent, target_is_directory=True)

    result = _generation_target._determine_output_path(
        alias / "myapp-v0.91" / "quickscale.yml", "myapp"
    )

    assert result == project.resolve()
    assert config.is_file()


def test_conflicting_recorded_slug_refuses_writers_but_status_reports(
    tmp_path: Path, monkeypatch
) -> None:
    """State for another project refuses plan/apply; status still reports."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    _write_state(project, slug="otherapp")
    monkeypatch.chdir(project)

    with pytest.raises(click.ClickException, match="conflicting project identity"):
        _generation_target._determine_output_path(config, "myapp")
    with pytest.raises(click.ClickException, match="conflicting project identity"):
        _apply_support._resolve_apply_raw_root(config)
    with pytest.raises(click.ClickException, match="conflicting project identity"):
        _plan_validation._detect_existing_project()

    status_root, _, _ = _status_context._detect_project_context()
    assert status_root == project.resolve()


def test_second_existing_project_at_the_standalone_child_is_ambiguous(
    tmp_path: Path, monkeypatch
) -> None:
    """Beside-config state plus child state refuses instead of guessing."""
    beside = tmp_path / "myapp-v0.91"
    config = _write_config(beside / "quickscale.yml")
    _write_state(beside)
    work = tmp_path / "work"
    _write_state(work / "myapp")
    monkeypatch.chdir(work)

    with pytest.raises(click.ClickException, match="Ambiguous project roots"):
        _generation_target._determine_output_path(config, "myapp")


def test_prepare_apply_context_loads_state_from_the_version_suffixed_parent(
    tmp_path: Path,
) -> None:
    """Parsed apply reads applied state from the beside-config root."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    _write_state(project)
    _write_marker(project, "update-journal.yml")

    ctx = _context._prepare_apply_context(config)

    assert ctx.output_path == project.resolve()
    assert ctx.existing_state is not None
    assert ctx.existing_state.project.slug == "myapp"
    assert ctx.output_path_identity == _identity(project)


def test_refresh_after_lock_refuses_a_replaced_project_directory(
    tmp_path: Path,
) -> None:
    """A directory swapped in during the lock wait refuses before writes."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    _write_marker(project, "update-journal.yml")
    ctx = _context._prepare_apply_context(config)
    assert ctx.output_path == project.resolve()

    moved = tmp_path / "moved"
    project.rename(moved)
    project.mkdir()
    _write_config(project / "quickscale.yml")

    with pytest.raises(click.ClickException, match="changed while apply waited"):
        _context._refresh_context_after_lock(ctx)


def test_refresh_after_lock_refuses_beside_state_appearing_during_the_wait(
    tmp_path: Path, monkeypatch
) -> None:
    """Resolution changing under the lock refuses instead of splitting."""
    scratch = tmp_path / "scratch"
    config = _write_config(scratch / "quickscale.yml")
    monkeypatch.chdir(scratch)
    ctx = _context._prepare_apply_context(config)
    assert ctx.output_path == scratch / "myapp"
    assert ctx.output_path_identity == (0, 0)

    _write_state(scratch)

    with pytest.raises(
        click.ClickException, match="project root changed while apply waited"
    ):
        _context._refresh_context_after_lock(ctx)


def test_refresh_after_lock_accepts_the_unchanged_parent(tmp_path: Path) -> None:
    """The unchanged beside-config root refreshes from its own state."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    _write_state(project)
    ctx = _context._prepare_apply_context(config)

    _context._refresh_context_after_lock(ctx)

    assert ctx.output_path == project.resolve()
    assert ctx.existing_state is not None
    assert ctx.existing_state.project.slug == "myapp"
    assert not (project / "myapp").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_uninspectable_state_directory_refuses_instead_of_falling_back(
    tmp_path: Path,
) -> None:
    """Untraversable beside-config state refuses, never selects the child."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    _write_state(project)
    state_dir = project / ".quickscale"
    state_dir.chmod(0o000)
    try:
        with pytest.raises(click.ClickException, match="could not be inspected"):
            _generation_target._determine_output_path(config, "myapp")
    finally:
        state_dir.chmod(0o755)


def test_fifo_state_file_refuses_instead_of_blocking(tmp_path: Path) -> None:
    """A FIFO at state.yml refuses through the nonblocking reader."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    state_dir = project / ".quickscale"
    state_dir.mkdir(parents=True)
    os.mkfifo(state_dir / "state.yml")

    with pytest.raises(click.ClickException, match="not a regular file"):
        _generation_target._determine_output_path(config, "myapp")


def test_alias_ancestor_slug_does_not_displace_beside_state(tmp_path: Path) -> None:
    """A slug-named outer directory reached by alias loses to beside state."""
    outer = tmp_path / "myapp"
    project = outer / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    _write_state(project)
    alias = tmp_path / "checkout-alias"
    alias.symlink_to(outer, target_is_directory=True)

    direct = _generation_target._determine_output_path(config, "myapp")
    via_alias = _generation_target._determine_output_path(
        alias / "myapp-v0.91" / "quickscale.yml", "myapp"
    )

    assert direct == via_alias == project.resolve()


def test_alias_with_two_existing_projects_is_ambiguous(tmp_path: Path) -> None:
    """Beside state and an alias-selected existing project refuse as ambiguous."""
    outer = tmp_path / "myapp"
    project = outer / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    _write_state(project)
    _write_state(outer)
    alias = tmp_path / "checkout-alias"
    alias.symlink_to(outer, target_is_directory=True)

    with pytest.raises(click.ClickException, match="Ambiguous project roots"):
        _generation_target._determine_output_path(
            alias / "myapp-v0.91" / "quickscale.yml", "myapp"
        )


def test_standalone_child_recording_another_project_refuses(
    tmp_path: Path, monkeypatch
) -> None:
    """Standalone creation never admits a child recording a different slug."""
    work = tmp_path / "work"
    config = _write_config(work / "intent.yml")
    _write_state(work / "myapp", slug="otherapp")
    monkeypatch.chdir(work)

    with pytest.raises(click.ClickException, match="conflicting project identity"):
        _generation_target._determine_output_path(config, "myapp")

    _write_state(work / "myapp", slug="myapp")
    assert _generation_target._determine_output_path(config, "myapp") == work / "myapp"


def test_apply_publishes_no_child_when_beside_state_appears_during_generation(
    tmp_path: Path, monkeypatch
) -> None:
    """State restored beside the config stops publication into the child."""
    work = tmp_path / "work"
    _write_config(work / "intent.yml")

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        _write_state(work)
        return True

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    monkeypatch.chdir(work)

    result = CliRunner().invoke(
        apply,
        [
            "intent.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "root changed while apply waited" in result.output
    assert not (work / "myapp" / "manage.py").exists()


def _seed_pending_journal(project: Path) -> Path:
    _write_update_journal(
        project,
        pre_update_head="b" * 40,
        targets=(
            _ModuleUpdateTarget(
                name="auth",
                version="0.90.0",
                branch="splits/auth-module",
                commit_sha="c" * 40,
            ),
        ),
    )
    return project / ".quickscale" / "update-journal.yml"


def test_status_and_apply_admission_follow_the_parent_across_the_swap(
    tmp_path: Path, monkeypatch
) -> None:
    """Public status and apply admission read the parent before and after swap."""
    recipient = tmp_path / "myapp-v0.91"
    _write_config(recipient / "quickscale.yml")
    _write_state(recipient)

    project = recipient
    for phase in ("before-swap", "after-swap"):
        journal_path = _seed_pending_journal(project)
        journal_identity = _identity(journal_path)
        monkeypatch.chdir(project)

        status_result = CliRunner().invoke(status)
        assert status_result.exit_code == 0, status_result.output
        assert not (project / "myapp").exists()

        apply_result = CliRunner().invoke(
            apply,
            ["--no-docker", "--yes", "--acknowledge-contract-vintage"],
        )
        assert apply_result.exit_code != 0, apply_result.output
        assert "interrupted module update is pending" in apply_result.output
        assert _identity(journal_path) == journal_identity
        assert not (project / "myapp").exists()

        plan_result = CliRunner().invoke(plan, ["--reconfigure", "--yes"])
        assert plan_result.exit_code == 0, plan_result.output
        assert "slug: myapp" in (project / "quickscale.yml").read_text()
        assert not (project / "myapp").exists()

        journal_path.unlink()
        locked_paths: list[Path] = []
        real_acquire = _AdvisoryLock.acquire

        def _recording_acquire(lock, _recorded=locked_paths) -> object:
            _recorded.append(lock.project_path)
            return real_acquire(lock)

        monkeypatch.setattr(_AdvisoryLock, "acquire", _recording_acquire)
        locked_result = CliRunner().invoke(
            apply,
            ["--no-docker", "--yes", "--acknowledge-contract-vintage"],
        )
        monkeypatch.undo()
        assert locked_paths, locked_result.output
        assert all(path == project.resolve() for path in locked_paths)
        assert not (project / "myapp").exists()

        if phase == "before-swap":
            swapped = tmp_path / "myapp"
            project.rename(swapped)
            project = swapped


def test_plan_new_saves_no_config_beside_conflicting_state(
    tmp_path: Path, monkeypatch
) -> None:
    """New-project plan validates the slug beside existing state before saving."""
    project = tmp_path / "myapp-v0.91"
    project.mkdir()
    _write_state(project, slug="otherapp")
    monkeypatch.chdir(project)

    result = CliRunner().invoke(plan, ["myapp", "--output", "quickscale.yml", "--yes"])

    assert result.exit_code != 0, result.output
    assert "conflicting project identity" in result.output
    assert not (project / "quickscale.yml").exists()


def test_apply_publishes_no_occupied_child_when_beside_state_appears_during_rendering(
    tmp_path: Path, monkeypatch
) -> None:
    """An occupied standalone child stays untouched when the root changes."""
    work = tmp_path / "work"
    _write_config(work / "intent.yml")
    child = work / "myapp"
    child.mkdir(parents=True)
    notes = child / "notes.txt"
    notes.write_text("keep me\n")

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        _write_state(work)
        return True

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    monkeypatch.chdir(work)

    result = CliRunner().invoke(
        apply,
        [
            "intent.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "root changed while apply waited" in result.output
    assert notes.read_text() == "keep me\n"
    assert not (child / "manage.py").exists()


def test_dangling_state_directory_link_refuses_instead_of_falling_back(
    tmp_path: Path,
) -> None:
    """A dangling .quickscale link is an invalid binding, never absence."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    (project / ".quickscale").symlink_to(
        tmp_path / "missing-state-dir", target_is_directory=True
    )

    with pytest.raises(click.ClickException, match="is a symbolic link"):
        _generation_target._determine_output_path(config, "myapp")


def test_plan_new_validates_the_standalone_target_apply_would_use(
    tmp_path: Path, monkeypatch
) -> None:
    """Plan-new refuses when the advertised apply target records another slug."""
    work = tmp_path / "work"
    work.mkdir()
    _write_state(work / "myapp", slug="otherapp")
    monkeypatch.chdir(work)

    result = CliRunner().invoke(plan, ["myapp", "--output", "intent.yml", "--yes"])

    assert result.exit_code != 0, result.output
    assert "conflicting project identity" in result.output
    assert not (work / "intent.yml").exists()


def test_internal_alias_keeps_the_slug_candidate_over_partial_state(
    tmp_path: Path,
) -> None:
    """State at a partial-walk directory never displaces the alias boundary."""
    project = tmp_path / "myapp"
    nested = project / "nested"
    _write_state(nested)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "intent.yml").write_text(_CONFIG_TEXT)
    (nested / "alias").symlink_to(outside, target_is_directory=True)

    result = _generation_target._determine_output_path(
        project / "nested" / "alias" / "intent.yml", "myapp"
    )

    assert result == project.resolve()


def _write_legacy_ledger(root: Path, slug: str, package: str | None = None) -> Path:
    state_dir = root / ".quickscale"
    state_dir.mkdir(parents=True, exist_ok=True)
    ledger = state_dir / "apply-recovery.yml"
    ledger.write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": slug,
                    "package": package or slug,
                    "theme": "showcase_react",
                    "created_at": "2025-12-01T10:00:00",
                    "last_applied": "2025-12-01T12:00:00",
                },
                "modules": {},
            }
        )
    )
    return ledger


def test_standalone_child_with_conflicting_legacy_snapshot_refuses(
    tmp_path: Path, monkeypatch
) -> None:
    """A legacy recovery snapshot slug conflicts exactly like state.yml."""
    work = tmp_path / "work"
    config = _write_config(work / "intent.yml")
    _write_legacy_ledger(work / "myapp", slug="otherapp")
    monkeypatch.chdir(work)

    with pytest.raises(click.ClickException, match="conflicting project identity"):
        _generation_target._determine_output_path(config, "myapp")

    _write_legacy_ledger(work / "myapp", slug="myapp")
    assert _generation_target._determine_output_path(config, "myapp") == work / "myapp"


def test_reachable_state_directory_link_refuses_without_creating_a_child(
    tmp_path: Path,
) -> None:
    """A linked state directory with no records refuses instead of falling back."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    target = tmp_path / "state-elsewhere"
    target.mkdir()
    (project / ".quickscale").symlink_to(target, target_is_directory=True)

    with pytest.raises(click.ClickException, match="is a symbolic link"):
        _generation_target._determine_output_path(config, "myapp")
    assert not (project / "myapp").exists()


def test_force_apply_on_a_recovery_only_recipient_publishes_in_the_parent(
    tmp_path: Path, monkeypatch
) -> None:
    """The swap backup moving the sole ledger is not mistaken for a root change."""
    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    (project / ".qs-swap-complete").write_text("user data\n")
    LedgerManager(project).save(RecoveryLedger(git_index_checkpoint="a" * 40))

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        [
            "--discard-recovery",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert "post-publication stop" in result.output
    assert "root changed" not in result.output
    assert (project / "manage.py").exists()
    assert not (project / "myapp").exists()
    backups = [path for path in tmp_path.glob(".qs-swap-*") if path.is_dir()]
    assert any(
        (backup / ".qs-swap-complete").read_text() == "user data\n"
        for backup in backups
    )
    assert list(tmp_path.glob(".qs-swap-*.complete"))
    assert (
        _generation_target._determine_output_path(project / "quickscale.yml", "myapp")
        == project.resolve()
    )


def test_plan_new_default_output_validates_from_the_advertised_directory(
    tmp_path: Path, monkeypatch
) -> None:
    """Default-output plan refuses ambiguity from the printed apply directory."""
    work = tmp_path / "work"
    _write_state(work / "myapp")
    _write_state(work / "myapp" / "myapp")
    monkeypatch.chdir(work)

    result = CliRunner().invoke(plan, ["myapp", "--yes"])

    assert result.exit_code != 0, result.output
    assert "Ambiguous project roots" in result.output
    assert not (work / "myapp" / "quickscale.yml").exists()


def test_plan_reconfigure_refuses_a_conflicting_standalone_child(
    tmp_path: Path, monkeypatch
) -> None:
    """Existing-project plan validates the emitted apply target before rewriting."""
    work = tmp_path / "work"
    config = _write_config(work / "quickscale.yml")
    original = config.read_text()
    _write_state(work / "myapp", slug="otherapp")
    monkeypatch.chdir(work)

    result = CliRunner().invoke(plan, ["--reconfigure", "--yes"])

    assert result.exit_code != 0, result.output
    assert "conflicting project identity" in result.output
    assert config.read_text() == original


def test_status_reports_a_slug_disagreement_without_claiming_a_match(
    tmp_path: Path, monkeypatch
) -> None:
    """Status reports slug drift in text and JSON while staying read-only."""
    import json

    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    _write_state(project, slug="otherapp", package="myapp")
    monkeypatch.chdir(project)

    text_result = CliRunner().invoke(status)
    assert text_result.exit_code == 0, text_result.output
    assert "Project slug differs" in text_result.output
    assert "Configuration matches applied state" not in text_result.output

    json_result = CliRunner().invoke(status, ["--json"])
    assert json_result.exit_code == 0, json_result.output
    payload = json.loads(json_result.output)
    pending = payload["pending_changes"]
    assert pending["has_changes"] is True
    assert pending["slug_conflict"] is True
    assert pending["configuration_slug"] == "myapp"
    assert pending["recorded_slug"] == "otherapp"


def test_retry_after_stranded_swap_backup_refuses_with_recovery_location(
    tmp_path: Path, monkeypatch
) -> None:
    """A stranded bound backup refuses retry naming its exact location."""
    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    # Simulate interruption after the force-swap backup moved the ledger:
    # the recipient keeps no .quickscale, and the inode-bound sibling
    # backup the writer actually creates retains it at its .quickscale.
    dev, ino = _identity(project)
    backup_state = tmp_path / f".qs-swap-{dev:x}-{ino:x}-scratch" / ".quickscale"
    backup_state.mkdir(parents=True)
    (backup_state / "apply-recovery.yml").write_text("resume_step_id: null\n")

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        [
            "--discard-recovery",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "interrupted apply backup" in result.output
    assert f".qs-swap-{dev:x}-{ino:x}-scratch" in result.output
    assert "`git status`" in result.output
    assert "`git restore -- <path>`" in result.output
    assert "never a blanket `git clean`" in result.output
    assert not (project / "manage.py").exists()
    assert not (project / "myapp").exists()


def test_plan_new_default_output_validates_through_an_aliased_slug_directory(
    tmp_path: Path, monkeypatch
) -> None:
    """Default-output validation sees the config as the printed cd reaches it."""
    work = tmp_path / "myapp"
    work.mkdir()
    recipient = tmp_path / "recipient-v0.91"
    _write_state(recipient, slug="otherapp")
    (work / "myapp").symlink_to(recipient, target_is_directory=True)
    monkeypatch.chdir(work)

    result = CliRunner().invoke(plan, ["myapp", "--yes"])

    assert result.exit_code != 0, result.output
    assert "conflicting project identity" in result.output
    assert not (recipient / "quickscale.yml").exists()


def test_plan_reconfigure_from_state_alone_validates_the_emitted_apply(
    tmp_path: Path, monkeypatch
) -> None:
    """State-only reconfigure refuses ambiguity before creating YAML."""
    project = tmp_path / "myapp-v0.91"
    _write_state(project)
    _write_state(project / "myapp")
    monkeypatch.chdir(project)

    result = CliRunner().invoke(plan, ["--reconfigure", "--yes"])

    assert result.exit_code != 0, result.output
    assert "Ambiguous project roots" in result.output
    assert not (project / "quickscale.yml").exists()


def test_status_reports_a_legacy_snapshot_slug_conflict(
    tmp_path: Path, monkeypatch
) -> None:
    """Status reports the legacy-recorded slug without materializing state."""
    import json

    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    _write_legacy_ledger(project, slug="otherapp")
    monkeypatch.chdir(project)

    text_result = CliRunner().invoke(status)
    assert text_result.exit_code == 0, text_result.output
    assert "Project slug differs" in text_result.output
    assert "Run 'quickscale apply' to initialize" not in text_result.output
    assert "no state yet — run 'quickscale apply'" not in text_result.output
    assert "apply refuses this identity" in text_result.output
    assert text_result.output.index(
        "apply refuses this identity"
    ) < text_result.output.index("Contract Vintage")
    assert not (project / ".quickscale" / "state.yml").exists()

    json_result = CliRunner().invoke(status, ["--json"])
    assert json_result.exit_code == 0, json_result.output
    pending = json.loads(json_result.output)["pending_changes"]
    assert pending["has_changes"] is True
    assert pending["slug_conflict"] is True
    assert pending["recorded_slug"] == "otherapp"


def test_status_slug_conflict_takes_guidance_precedence_over_pending_delta(
    tmp_path: Path, monkeypatch
) -> None:
    """Reconciliation guidance replaces the run-apply hint on slug conflict."""
    project = tmp_path / "myapp-v0.91"
    config_text = _CONFIG_TEXT + "modules:\n  blog:\n    enabled: true\n"
    project.mkdir()
    (project / "quickscale.yml").write_text(config_text)
    _write_state(project, slug="otherapp", package="myapp")
    monkeypatch.chdir(project)

    result = CliRunner().invoke(status)

    assert result.exit_code == 0, result.output
    assert "Project slug differs" in result.output
    assert "Reconcile quickscale.yml" in result.output
    assert "Run 'quickscale apply' to apply these changes" not in result.output


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_unlistable_parent_refuses_instead_of_missing_a_stranded_backup(
    tmp_path: Path,
) -> None:
    """An unlistable parent refuses with the manual recovery step."""
    parent = tmp_path / "parent"
    project = parent / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    dev, ino = _identity(project)
    backup_state = parent / f".qs-swap-{dev:x}-{ino:x}-scratch" / ".quickscale"
    backup_state.mkdir(parents=True)
    (backup_state / "apply-recovery.yml").write_text("resume_step_id: null\n")
    parent.chmod(0o300)
    try:
        with pytest.raises(click.ClickException, match="cannot be listed"):
            _generation_target._determine_output_path(config, "myapp")
    finally:
        parent.chmod(0o700)


def test_region_drift_guidance_reconciles_slug_before_apply(capsys) -> None:
    """Region guidance names slug reconciliation before any apply step."""
    import quickscale_cli.commands._status_display as _status_display

    _status_display._display_region_drift(
        {
            "region_drift": [
                {"path": "Makefile", "region": "core", "state": "markers_missing"}
            ]
        },
        slug_conflict=True,
    )

    output = capsys.readouterr().out
    assert output.index("reconcile the recorded project slug") < output.index(
        "run 'quickscale apply'"
    )


def test_stranded_swap_backup_refuses_before_publication(
    tmp_path: Path, monkeypatch
) -> None:
    """A stranded bound backup refuses apply naming its exact path."""
    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    dev, ino = _identity(project)
    backup = tmp_path / f".qs-swap-{dev:x}-{ino:x}-scratch"
    backup_state = backup / ".quickscale"
    backup_state.mkdir(parents=True)
    (backup_state / "apply-recovery.yml").write_text("resume_step_id: null\n")
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        ["--no-docker", "--yes", "--acknowledge-contract-vintage"],
    )

    assert result.exit_code != 0
    assert "interrupted apply backup" in result.output
    assert str(backup) in result.output
    assert not (project / "manage.py").exists()
    assert not (project / "myapp").exists()


def test_status_reads_the_standalone_child_state_apply_would_target(
    tmp_path: Path, monkeypatch
) -> None:
    """Status reports the child project its selected YAML applies to."""
    import json

    launcher = tmp_path / "launcher"
    _write_config(launcher / "quickscale.yml")
    _write_state(launcher / "myapp", slug="otherapp", package="myapp")
    monkeypatch.chdir(launcher)

    text_result = CliRunner().invoke(status)
    assert text_result.exit_code == 0, text_result.output
    assert "Project slug differs" in text_result.output
    assert "No state file found" not in text_result.output

    json_result = CliRunner().invoke(status, ["--json"])
    assert json_result.exit_code == 0, json_result.output
    payload = json.loads(json_result.output)
    assert payload["has_state"] is True
    assert payload["pending_changes"]["slug_conflict"] is True
    assert payload["pending_changes"]["recorded_slug"] == "otherapp"


def test_status_with_matching_standalone_child_reports_its_state(
    tmp_path: Path, monkeypatch
) -> None:
    """A matching standalone child state is reported as the project state."""
    import json

    launcher = tmp_path / "launcher"
    _write_config(launcher / "quickscale.yml")
    _write_state(launcher / "myapp")
    monkeypatch.chdir(launcher)

    result = CliRunner().invoke(status, ["--json"])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["has_state"] is True
    assert payload["pending_changes"]["slug_conflict"] is False


def test_version_drift_footer_reconciles_slug_first(capsys, monkeypatch) -> None:
    """Version-drift guidance reconciles the slug before promising apply."""
    from types import SimpleNamespace

    import quickscale_cli.commands._status_display as _status_display

    monkeypatch.setattr(
        _status_display._project_state_drift,
        "check_version_drift",
        lambda state, config: [SimpleNamespace(message="auth version drift")],
    )
    manager = SimpleNamespace(load_state=lambda: object(), load_config=lambda: object())

    _status_display._display_version_drift_warnings(manager, slug_conflict=True)

    output = capsys.readouterr().out
    assert "Reconcile the recorded project slug first" in output
    assert "Apply will reconcile" not in output


def test_stranded_backup_for_another_root_does_not_count(
    tmp_path: Path, monkeypatch
) -> None:
    """A backup bound to a different directory inode is not beside identity."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    backup_state = tmp_path / ".qs-swap-dead-beef-scratch" / ".quickscale"
    backup_state.mkdir(parents=True)
    (backup_state / "apply-recovery.yml").write_text("resume_step_id: null\n")
    monkeypatch.chdir(project)

    assert _generation_target._resolve_existing_project_root(config, "myapp") is None


def test_plan_new_default_output_with_symlinked_yaml_validates_beside_the_link(
    tmp_path: Path, monkeypatch
) -> None:
    """A symlinked YAML still validates beside the link, not its referent."""
    work = tmp_path / "work"
    project = work / "myapp"
    _write_state(project)
    _write_state(project / "myapp")
    external = tmp_path / "external.yml"
    external.write_text(_CONFIG_TEXT)
    (project / "quickscale.yml").symlink_to(external)
    monkeypatch.chdir(work)

    result = CliRunner().invoke(plan, ["myapp"], input="\ny\n1\n\ny\ny\nn\ny\n")

    assert result.exit_code != 0, result.output
    assert "Ambiguous project roots" in result.output
    assert external.read_text() == _CONFIG_TEXT


def test_fallback_target_with_stranded_swap_backup_refuses(
    tmp_path: Path, monkeypatch
) -> None:
    """A stranded backup bound to the standalone child refuses that target."""
    work = tmp_path / "work"
    config = _write_config(work / "intent.yml")
    child = work / "myapp"
    child.mkdir(parents=True)
    backup = _write_bound_backup(work, child)
    monkeypatch.chdir(work)

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(config, "myapp")

    assert str(backup) in str(exc.value)
    assert "`git restore -- <path>`" in str(exc.value)
    assert not (child / "manage.py").exists()


def test_partial_swap_install_with_stranded_backup_refuses(
    tmp_path: Path,
) -> None:
    """A published scaffold alone does not prove a swap completed."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    (project / "manage.py").write_text("# generated\n")
    backup = _write_bound_backup(tmp_path, project)

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(config, "myapp")

    assert str(backup) in str(exc.value)


def test_completed_swap_install_with_stranded_backup_is_not_stranded(
    tmp_path: Path,
) -> None:
    """The swap completion marker, not manage.py, proves the install finished."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    (project / "manage.py").write_text("# generated\n")
    backup = _write_bound_backup(tmp_path, project)
    _write_completion_marker(backup)

    assert _generation_target._determine_output_path(config, "myapp") == (
        project.resolve()
    )


def test_an_unmarked_newer_backup_is_stranded_beside_a_completed_one(
    tmp_path: Path,
) -> None:
    """A completed older backup does not mask a newer partial swap."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    (project / "manage.py").write_text("# generated\n")
    completed = _write_bound_backup(tmp_path, project, suffix="-old")
    _write_completion_marker(completed)
    stranded = _write_bound_backup(tmp_path, project, suffix="-new")

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(config, "myapp")

    assert str(stranded) in str(exc.value)
    assert str(completed) not in str(exc.value)


def test_status_reports_stranded_swap_backup_instead_of_advising_apply(
    tmp_path: Path, monkeypatch
) -> None:
    """Status names the stranded backup in text and JSON, never plain apply."""
    import json

    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    backup = _write_bound_backup(tmp_path, project)
    monkeypatch.chdir(project)

    text_result = CliRunner().invoke(status)
    assert text_result.exit_code == 0, text_result.output
    assert str(backup) in text_result.output
    assert "`git restore -- <path>`" in text_result.output
    assert "Run 'quickscale apply' to initialize" not in text_result.output
    assert "Run 'quickscale apply' to apply these changes" not in text_result.output
    assert "no state yet — run 'quickscale apply'" not in text_result.output

    json_result = CliRunner().invoke(status, ["--json"])
    assert json_result.exit_code == 0, json_result.output
    payload = json.loads(json_result.output)
    assert payload["has_state"] is False
    assert payload["stranded_swap_backup"] == str(backup)


def test_status_docker_probe_runs_in_the_resolved_project_root(
    tmp_path: Path, monkeypatch
) -> None:
    """The Docker probe's working directory is the resolved project root."""
    captured: dict[str, object] = {}

    def _run(command, capture_output, text, check, cwd=None):
        captured["command"] = command
        captured["cwd"] = cwd
        return SimpleNamespace(returncode=0, stdout="app: Up\n")

    monkeypatch.setattr(_status_context.subprocess, "run", _run)

    assert _status_context._get_docker_status(tmp_path) == {"app": "Up"}
    assert captured["cwd"] == str(tmp_path)


def test_stateless_fallback_target_with_stranded_payload_refuses(
    tmp_path: Path, monkeypatch
) -> None:
    """A backup holding only user files still strands the fallback child."""
    work = tmp_path / "work"
    config = _write_config(work / "intent.yml")
    child = work / "myapp"
    state_dir = child / ".quickscale"
    state_dir.mkdir(parents=True)
    (state_dir / "state.lock").write_text("")
    backup = _write_bound_backup_payload(work, child, "notes.txt", "only copy\n")
    monkeypatch.chdir(work)

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(config, "myapp")

    assert str(backup) in str(exc.value)
    assert (backup / "notes.txt").read_text() == "only copy\n"
    assert not (child / "manage.py").exists()


def test_public_apply_refuses_a_stateless_fallback_target_with_stranded_payload(
    tmp_path: Path, monkeypatch
) -> None:
    """Public apply names the stranded backup before publishing anything."""
    work = tmp_path / "work"
    _write_config(work / "intent.yml")
    child = work / "myapp"
    state_dir = child / ".quickscale"
    state_dir.mkdir(parents=True)
    (state_dir / "state.lock").write_text("")
    backup = _write_bound_backup_payload(work, child, "notes.txt", "only copy\n")
    monkeypatch.chdir(work)

    result = CliRunner().invoke(
        apply,
        [
            "intent.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "interrupted apply backup" in result.output
    assert str(backup) in result.output
    assert not (child / "manage.py").exists()
    assert (backup / "notes.txt").read_text() == "only copy\n"


def test_stateless_beside_config_target_with_stranded_payload_refuses(
    tmp_path: Path,
) -> None:
    """A backup holding only user files strands the beside-config root."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    state_dir = project / ".quickscale"
    state_dir.mkdir(parents=True)
    (state_dir / "state.lock").write_text("")
    backup = _write_bound_backup_payload(tmp_path, project, "notes.txt", "only copy\n")

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(config, "myapp")

    assert str(backup) in str(exc.value)


def test_completed_stateless_swap_with_payload_is_not_stranded(
    tmp_path: Path,
) -> None:
    """A marked completed swap of a stateless target is ordinary history."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    (project / "manage.py").write_text("# generated\n")
    backup = _write_bound_backup_payload(tmp_path, project, "notes.txt", "only copy\n")
    _write_completion_marker(backup)

    assert _generation_target._determine_output_path(config, "myapp") == (
        project.resolve()
    )
    assert (backup / "notes.txt").read_text() == "only copy\n"


def test_user_completion_named_payload_is_not_completion(
    tmp_path: Path,
) -> None:
    """A moved user file named like the marker never proves completion."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    (project / "manage.py").write_text("# generated\n")
    backup = _write_bound_backup_payload(
        tmp_path, project, ".qs-swap-complete", "user data\n"
    )

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(config, "myapp")

    assert str(backup) in str(exc.value)
    assert (backup / ".qs-swap-complete").read_text() == "user data\n"


def test_empty_bound_backup_does_not_strand_the_fallback_child(
    tmp_path: Path, monkeypatch
) -> None:
    """A backup from a swap that moved nothing strands nothing."""
    work = tmp_path / "work"
    config = _write_config(work / "intent.yml")
    child = work / "myapp"
    child.mkdir(parents=True)
    (child / "notes.txt").write_text("still here\n")
    dev, ino = _identity(child)
    (work / f".qs-swap-{dev:x}-{ino:x}-empty").mkdir()
    monkeypatch.chdir(work)

    assert _generation_target._determine_output_path(config, "myapp") == child


def test_partially_backed_up_file_missing_from_root_refuses(
    tmp_path: Path,
) -> None:
    """A file moved before records still strands a root holding records."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    _write_state(project)
    backup = _write_bound_backup_payload(
        tmp_path, project, "moved-notes.txt", "only copy\n"
    )

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(config, "myapp")

    assert str(backup) in str(exc.value)


def test_restored_backup_copy_present_in_root_is_not_stranded(
    tmp_path: Path,
) -> None:
    """A rolled-back backup whose entries all returned strands nothing."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    _write_state(project)
    (project / "notes.txt").write_text("restored copy\n")
    _write_bound_backup_payload(tmp_path, project, "notes.txt", "restored copy\n")

    assert _generation_target._determine_output_path(config, "myapp") == (
        project.resolve()
    )


def test_swap_completion_marker_failure_leaves_a_recoverable_backup(
    tmp_path: Path, monkeypatch
) -> None:
    """A failed marker write warns and leaves the backup stranded, not lost."""
    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    LedgerManager(project).save(RecoveryLedger(git_index_checkpoint="a" * 40))

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    def _fail_mark(_backup_dir, suffix):
        if suffix == ".complete":
            raise OSError(28, "No space left on device")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    monkeypatch.setattr(_generation_files, "_mark_swap_marker", _fail_mark)
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        [
            "--discard-recovery",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert "post-publication stop" in result.output
    assert "completion marker" in result.output
    assert (project / "manage.py").exists()
    assert not list(tmp_path.glob(".qs-swap-*.complete"))
    backups = [path for path in tmp_path.glob(".qs-swap-*") if path.is_dir()]
    assert backups
    with pytest.raises(click.ClickException, match="interrupted apply backup"):
        _generation_target._determine_output_path(project / "quickscale.yml", "myapp")


def test_swap_completion_cancellation_after_install_does_not_roll_back(
    tmp_path: Path, monkeypatch
) -> None:
    """Ctrl-C at the marker boundary leaves the completed install, no rollback."""
    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    LedgerManager(project).save(RecoveryLedger(git_index_checkpoint="a" * 40))

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _cancel_mark(_backup_dir, suffix):
        if suffix == ".complete":
            raise KeyboardInterrupt
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation_files, "_mark_swap_marker", _cancel_mark)
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        [
            "--discard-recovery",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "changed while restoring" not in result.output
    assert (project / "manage.py").read_text() == "# generated\n"


def test_stateless_rollback_retry_proceeds_after_verified_restore(
    tmp_path: Path, monkeypatch
) -> None:
    """A cancelled stateless swap that restored its originals retries cleanly."""
    from quickscale_core.schema.config_schema import validate_config

    work = tmp_path / "work"
    _write_config(work / "intent.yml")
    child = work / "myapp"
    child.mkdir(parents=True)
    (child / "quickscale.yml").write_text(_CONFIG_TEXT)
    (child / "manage.py").write_text("# original\n")
    (child / "notes.txt").write_text("keep me\n")

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _cancel(*_args, **_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.chdir(work)

    with pytest.raises(KeyboardInterrupt):
        _generation._swap_generated_project(
            validate_config(_CONFIG_TEXT),
            child,
            preserve_config=child / "quickscale.yml",
            pre_publish_check=_cancel,
        )

    assert (child / "manage.py").read_text() == "# original\n"
    assert (child / "notes.txt").read_text() == "keep me\n"

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    result = CliRunner().invoke(
        apply,
        [
            "intent.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert "interrupted apply backup" not in result.output
    assert "post-publication stop" in result.output


def test_status_reports_stranded_backup_when_state_is_present(
    tmp_path: Path, monkeypatch
) -> None:
    """Text status names the stranded backup even when state.yml exists."""
    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    _write_state(project)
    backup = _write_bound_backup_payload(tmp_path, project, "notes.txt", "only copy\n")
    monkeypatch.chdir(project)

    result = CliRunner().invoke(status)

    assert result.exit_code == 0, result.output
    assert str(backup) in result.output
    assert "`git restore -- <path>`" in result.output


def test_installing_marker_strands_an_empty_backup_partial_install(
    tmp_path: Path,
) -> None:
    """Installation-begun evidence strands even an empty-backup partial tree."""
    project = tmp_path / "myapp"
    config = _write_config(project / "quickscale.yml")
    (project / "manage.py").write_text("# generated\n")
    dev, ino = _identity(project)
    backup = tmp_path / f".qs-swap-{dev:x}-{ino:x}-scratch"
    (backup / ".quickscale").mkdir(parents=True)
    _write_installing_marker(backup)

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(config, "myapp")

    assert str(backup) in str(exc.value)


def test_empty_backup_without_installing_marker_does_not_strand(
    tmp_path: Path,
) -> None:
    """A swap that never installed anything is not stranded by its backup."""
    project = tmp_path / "myapp"
    config = _write_config(project / "quickscale.yml")
    dev, ino = _identity(project)
    backup = tmp_path / f".qs-swap-{dev:x}-{ino:x}-scratch"
    (backup / ".quickscale").mkdir(parents=True)

    assert _generation_target._determine_output_path(config, "myapp") == (
        project.resolve()
    )


def test_installing_marker_recorded_before_the_move_strands_the_retry(
    tmp_path: Path, monkeypatch
) -> None:
    """Installation begun is recorded before publishing, so a kill strands."""
    project = tmp_path / "myapp"
    _write_config(project / "quickscale.yml")
    dev, ino = _identity(project)
    backup = tmp_path / f".qs-swap-{dev:x}-{ino:x}-scratch"
    backup.mkdir()
    temp_dir = tmp_path / "stage"
    temp_project = temp_dir / "myapp"
    temp_project.mkdir(parents=True)
    (temp_project / "manage.py").write_text("# generated\n")

    def _die(*_args, **_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(
        _generation_files, "_move_staged_project_items_with_post_check", _die
    )
    monkeypatch.setattr(_generation_files, "_rollback_interrupted_swap", _die)
    # A killed process runs no exception-handler cleanup: staging stays.
    import quickscale_cli.commands._generation_swap as _generation_swap

    monkeypatch.setattr(
        _generation_swap.shutil, "rmtree", lambda *_args, **_kwargs: None
    )

    with pytest.raises(KeyboardInterrupt):
        _generation._install_swap_items(
            project,
            temp_project,
            temp_dir,
            backup,
            _generation_files._target_entry_snapshot(project),
            frozenset({"quickscale.yml"}),
            verify=lambda: None,
            pre_publish_check=None,
        )

    assert (tmp_path / (backup.name + ".installing")).exists()
    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(project / "quickscale.yml", "myapp")
    assert str(backup) in str(exc.value)


def test_manual_restore_keeping_the_backup_still_refuses_with_working_procedure(
    tmp_path: Path, monkeypatch
) -> None:
    """Restoring files alone is not recovery; the backup must then be removed."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    (project / "notes.txt").write_text("restored copy\n")
    _write_bound_backup_payload(tmp_path, project, "notes.txt", "restored copy\n")
    monkeypatch.chdir(project)

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(config, "myapp")

    message = str(exc.value)
    assert "`git status`" in message
    assert "`git restore -- <path>`" in message
    assert "never a blanket `git clean`" in message
    assert "verify the restored files, then remove the marker and the backup" in message
    assert "original 'quickscale apply' command" in message
    assert f"'quickscale apply' {project / 'quickscale.yml'}" not in message
    assert "--force" in message
    assert "only remaining copy" not in message

    result = CliRunner().invoke(status)
    assert result.exit_code == 0, result.output
    assert "`git restore -- <path>`" in result.output
    assert "verify the restored files, then remove the marker and the backup" in (
        result.output
    )
    assert "original 'quickscale apply' command" in result.output
    assert f"'quickscale apply' {project}" not in result.output
    assert (
        "Restore, verify, and remove the stranded backup above before apply"
        in result.output
    )
    assert "only remaining copy" not in result.output


def test_region_drift_guidance_reconciles_stranded_backup_before_apply(
    capsys,
) -> None:
    """Region guidance names stranded reconciliation before any apply step."""
    import quickscale_cli.commands._status_display as _status_display

    _status_display._display_region_drift(
        {
            "region_drift": [
                {"path": "Makefile", "region": "core", "state": "markers_missing"}
            ]
        },
        stranded_backup=True,
    )

    output = capsys.readouterr().out
    assert output.index("stranded backup") < output.index("run 'quickscale apply'")


def test_contract_vintage_package_footer_reconciles_stranded_backup_first(
    capsys,
) -> None:
    """Package-proof footer names stranded reconciliation before apply."""
    import quickscale_cli.commands._status_display as _status_display

    _status_display._display_contract_vintage(
        {
            "contract_vintage": {
                "project_contract": "0.91.0",
                "project_step_count": 0,
                "package_proof_failures": [{"id": "pkg", "targets": []}],
            }
        },
        stranded_backup=True,
    )

    output = capsys.readouterr().out
    assert output.index("stranded backup") < output.index("run 'quickscale apply'")


def test_managed_and_version_drift_guidance_reconcile_stranded_backup_first(
    capsys, monkeypatch
) -> None:
    """Managed/version drift guidance names stranded backup before apply."""
    import quickscale_cli.commands._status_display as _status_display

    manager = SimpleNamespace(
        detect_managed_file_drift=lambda: [
            SimpleNamespace(path="Makefile", hash="0" * 40)
        ]
    )
    _status_display._display_managed_file_drift_warnings(manager, stranded_backup=True)
    managed_output = capsys.readouterr().out
    assert "stranded backup" in managed_output
    assert "Re-run apply to restore them" not in managed_output

    monkeypatch.setattr(
        _status_display._project_state_drift,
        "check_version_drift",
        lambda state, config: [SimpleNamespace(message="auth version drift")],
    )
    version_manager = SimpleNamespace(
        load_state=lambda: object(), load_config=lambda: object()
    )
    _status_display._display_version_drift_warnings(
        version_manager, stranded_backup=True
    )
    version_output = capsys.readouterr().out
    assert "stranded backup" in version_output
    assert "Apply will reconcile" not in version_output


def test_plan_reconfigure_reads_applied_child_state_and_writes_launcher_yaml(
    tmp_path: Path, monkeypatch
) -> None:
    """Plan reads the applied child state but saves the selected launcher YAML."""
    work = tmp_path / "work"
    work.mkdir()
    (work / "quickscale.yml").write_text(
        _CONFIG_TEXT + "modules:\n  blog:\n    enabled: true\n"
    )
    child = work / "myapp"
    state_dir = child / ".quickscale"
    state_dir.mkdir(parents=True)
    (state_dir / "state.yml").write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "created_at": "2025-12-01T10:00:00",
                    "last_applied": "2025-12-01T12:00:00",
                },
                "modules": {
                    "blog": {
                        "version": None,
                        "commit_sha": None,
                        "embedded_at": "2025-12-01T11:00:00",
                        "options": {},
                    }
                },
            }
        )
    )
    monkeypatch.chdir(work)

    detected_path, _config = _plan_validation._detect_existing_project()
    assert detected_path is not None
    assert detected_path.resolve() == child.resolve()

    result = CliRunner().invoke(plan, ["--reconfigure", "--yes"])

    assert result.exit_code == 0, result.output
    assert "blog (applied)" in result.output
    assert "blog (pending)" not in result.output
    assert "slug: myapp" in (work / "quickscale.yml").read_text()
    assert not (child / "quickscale.yml").exists()


def test_installing_marker_strands_when_only_a_state_child_was_published(
    tmp_path: Path,
) -> None:
    """A leftover installing marker strands even with only a state child out."""
    project = tmp_path / "myapp"
    config = _write_config(project / "quickscale.yml")
    state_dir = project / ".quickscale"
    state_dir.mkdir(parents=True)
    (state_dir / "config.yml").write_text("staged mirror\n")
    dev, ino = _identity(project)
    backup = tmp_path / f".qs-swap-{dev:x}-{ino:x}-scratch"
    (backup / ".quickscale").mkdir(parents=True)
    _write_installing_marker(backup)

    with pytest.raises(click.ClickException, match="interrupted apply backup"):
        _generation_target._determine_output_path(config, "myapp")


def test_contract_vintage_adoption_steps_name_stranded_prerequisite(
    capsys,
) -> None:
    """Shipped adoption instructions are gated on stranded reconciliation."""
    import quickscale_cli.commands._status_display as _status_display

    _status_display._display_contract_vintage(
        {
            "contract_vintage": {
                "project_contract": "0.88.0",
                "project_step_count": 1,
                "project_steps_behind": [
                    {
                        "id": "managed-seam-types",
                        "minimum": "0.89.0",
                        "manual_adoption_steps": [
                            "From a clean tree, run `quickscale apply`"
                        ],
                    }
                ],
            }
        },
        stranded_backup=True,
    )

    output = capsys.readouterr().out
    assert output.index("stranded backup") < output.index(
        "From a clean tree, run `quickscale apply`"
    )


def test_public_status_gates_adoption_guidance_on_stranded_reconciliation(
    tmp_path: Path, monkeypatch
) -> None:
    """Public status gates region and adoption apply advice on the backup."""
    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    state_dir = project / ".quickscale"
    state_dir.mkdir(parents=True)
    (state_dir / "state.yml").write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "created_at": "2025-12-01T10:00:00",
                    "last_applied": "2025-12-01T12:00:00",
                    "project_contract": "0.88.0",
                },
                "modules": {},
                "managed_regions": [
                    {"path": "Makefile", "region": "core", "hash": "0" * 64}
                ],
            }
        )
    )
    (project / "Makefile").write_text("all:\n\techo hi\n")
    _write_bound_backup_payload(tmp_path, project, "notes.txt", "only copy\n")
    monkeypatch.chdir(project)

    result = CliRunner().invoke(status)

    assert result.exit_code == 0, result.output
    region_prefix = result.output.index(
        "First restore, verify, and remove the stranded backup above"
    )
    assert region_prefix < result.output.index("Add each missing marker pair")
    prerequisite = result.output.index(
        "complete the adoption guidance below only after that"
    )
    assert prerequisite < result.output.index(
        "From a clean tree, run `quickscale apply`"
    )


def test_installing_marker_with_missing_originals_still_strands(
    tmp_path: Path,
) -> None:
    """Backed-up originals absent from the root strand a marked attempt."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    backup = _write_bound_backup_payload(tmp_path, project, "notes.txt", "only copy\n")
    _write_installing_marker(backup)

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(config, "myapp")

    assert str(backup) in str(exc.value)


def test_writer_first_published_entry_strands_through_the_reader(
    tmp_path: Path, monkeypatch
) -> None:
    """A kill after the first entry leaves the installing marker, which strands."""
    project = tmp_path / "myapp"
    _write_config(project / "quickscale.yml")
    dev, ino = _identity(project)
    backup = tmp_path / f".qs-swap-{dev:x}-{ino:x}-scratch"
    backup.mkdir()
    temp_dir = tmp_path / "stage"
    temp_project = temp_dir / "myapp"
    temp_project.mkdir(parents=True)
    (temp_project / "aaa-first.txt").write_text("first\n")
    (temp_project / "zzz-second.txt").write_text("second\n")
    real_install = _generation_files._install_no_overwrite
    calls: list[Path] = []

    def _install_then_die(source, dest, installed, verify=None, **kwargs):
        calls.append(source)
        if len(calls) > 1:
            raise KeyboardInterrupt
        return real_install(source, dest, installed, verify=verify, **kwargs)

    def _die(*_args, **_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(_generation_files, "_install_no_overwrite", _install_then_die)
    monkeypatch.setattr(_generation_files, "_rollback_interrupted_swap", _die)

    with pytest.raises(KeyboardInterrupt):
        _generation._install_swap_items(
            project,
            temp_project,
            temp_dir,
            backup,
            _generation_files._target_entry_snapshot(project),
            frozenset({"quickscale.yml"}),
            verify=lambda: None,
            pre_publish_check=None,
        )

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(project / "quickscale.yml", "myapp")
    assert str(backup) in str(exc.value)


def test_installation_marker_failure_refuses_before_publishing(
    tmp_path: Path, monkeypatch
) -> None:
    """Without the installation marker recorded, nothing is published."""
    import quickscale_cli.commands._generation_swap as _generation_swap

    project = tmp_path / "myapp"
    _write_config(project / "quickscale.yml")
    dev, ino = _identity(project)
    backup = tmp_path / f".qs-swap-{dev:x}-{ino:x}-scratch"
    backup.mkdir()
    (backup / "notes.txt").write_text("only copy\n")
    temp_dir = tmp_path / "stage"
    temp_project = temp_dir / "myapp"
    temp_project.mkdir(parents=True)
    (temp_project / "manage.py").write_text("# generated\n")
    moved: list[Path] = []

    def _record(*_args, **_kwargs):
        return False

    def _move(*_args, **_kwargs):
        moved.append(project)
        raise AssertionError("move must not run")

    monkeypatch.setattr(_generation_swap, "_record_swap_installing", _record)
    monkeypatch.setattr(
        _generation_files, "_move_staged_project_items_with_post_check", _move
    )

    with pytest.raises(click.ClickException, match="installation marker"):
        _generation._install_swap_items(
            project,
            temp_project,
            temp_dir,
            backup,
            _generation_files._target_entry_snapshot(project),
            frozenset({"quickscale.yml"}),
            verify=lambda: None,
            pre_publish_check=None,
        )

    assert not moved
    assert (project / "notes.txt").read_text() == "only copy\n"
    assert not (project / "manage.py").exists()


def test_status_selects_the_slug_named_parent_over_an_applied_child(
    tmp_path: Path, monkeypatch
) -> None:
    """Status shares apply's slug-parent precedence on a regular YAML."""
    import json

    project = tmp_path / "myapp"
    _write_config(project / "quickscale.yml")
    _write_state(project / "myapp")
    monkeypatch.chdir(project)

    result = CliRunner().invoke(status, ["--json"])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["project_path"] == str(project.resolve())


def test_kill_after_first_link_before_staging_unlink_strands(
    tmp_path: Path, monkeypatch
) -> None:
    """A kill after the first link leaves the installing marker, which strands."""
    import quickscale_cli.commands._generation_swap as _generation_swap

    project = tmp_path / "myapp"
    _write_config(project / "quickscale.yml")
    dev, ino = _identity(project)
    backup = tmp_path / f".qs-swap-{dev:x}-{ino:x}-scratch"
    backup.mkdir()
    temp_dir = tmp_path / "stage"
    temp_project = temp_dir / "myapp"
    temp_project.mkdir(parents=True)
    (temp_project / "manage.py").write_text("# generated\n")
    real_link = _generation_files.os.link

    def _link_then_die(source, dest, **kwargs):
        real_link(source, dest, **kwargs)
        raise KeyboardInterrupt

    def _die(*_args, **_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(_generation_files.os, "link", _link_then_die)
    monkeypatch.setattr(_generation_files, "_rollback_interrupted_swap", _die)
    monkeypatch.setattr(
        _generation_files, "_remove_installed_entries", lambda *_a, **_k: None
    )
    monkeypatch.setattr(
        _generation_swap.shutil, "rmtree", lambda *_args, **_kwargs: None
    )

    with pytest.raises(KeyboardInterrupt):
        _generation._install_swap_items(
            project,
            temp_project,
            temp_dir,
            backup,
            _generation_files._target_entry_snapshot(project),
            frozenset({"quickscale.yml"}),
            verify=lambda: None,
            pre_publish_check=None,
        )

    assert (project / "manage.py").exists()
    assert (temp_project / "manage.py").exists()
    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(project / "quickscale.yml", "myapp")
    assert str(backup) in str(exc.value)


def test_later_completed_retry_does_not_settle_a_leftover_installing_marker(
    tmp_path: Path,
) -> None:
    """A leftover installing marker strands even beside a completed retry."""
    project = tmp_path / "myapp"
    config = _write_config(project / "quickscale.yml")
    (project / "manage.py").write_text("# generated by retry\n")
    dev, ino = _identity(project)
    old_backup = tmp_path / f".qs-swap-{dev:x}-{ino:x}-old"
    old_backup.mkdir()
    _write_installing_marker(old_backup)
    new_backup = _write_bound_backup_payload(
        tmp_path, project, "notes.txt", "recovery copy\n"
    )
    _write_completion_marker(new_backup)

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(config, "myapp")

    assert str(old_backup) in str(exc.value)
    assert str(new_backup) not in str(exc.value)


def test_plain_retry_output_does_not_settle_a_leftover_installing_marker(
    tmp_path: Path,
) -> None:
    """Later plain-apply output never settles a leftover installing marker."""
    project = tmp_path / "myapp"
    config = _write_config(project / "quickscale.yml")
    (project / "manage.py").write_text("# plain retry output\n")
    dev, ino = _identity(project)
    backup = tmp_path / f".qs-swap-{dev:x}-{ino:x}-scratch"
    backup.mkdir()
    _write_installing_marker(backup)

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(config, "myapp")

    assert str(backup) in str(exc.value)


def test_public_status_reports_ambiguous_project_roots(
    tmp_path: Path, monkeypatch
) -> None:
    """Status names both ambiguous roots instead of an unqualified match."""
    import json

    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    _write_state(project)
    _write_state(project / "myapp")
    monkeypatch.chdir(project)

    text_result = CliRunner().invoke(status)
    assert text_result.exit_code == 0, text_result.output
    assert "Ambiguous project roots" in text_result.output
    assert str(project.resolve()) in text_result.output
    assert str((project / "myapp").resolve()) in text_result.output
    assert "Configuration matches applied state" not in text_result.output

    json_result = CliRunner().invoke(status, ["--json"])
    assert json_result.exit_code == 0, json_result.output
    payload = json.loads(json_result.output)
    assert payload["ambiguous_project_roots"] == [
        str(project.resolve()),
        str((project / "myapp").resolve()),
    ]
    assert payload["pending_changes"]["has_changes"] is True
    assert payload["pending_changes"]["ambiguous_project_roots"] == [
        str(project.resolve()),
        str((project / "myapp").resolve()),
    ]


def test_kill_after_directory_rename_before_source_discard_strands(
    tmp_path: Path, monkeypatch
) -> None:
    """A kill after the directory rename leaves the marker, which strands."""
    import quickscale_cli.commands._generation_swap as _generation_swap

    project = tmp_path / "myapp"
    _write_config(project / "quickscale.yml")
    dev, ino = _identity(project)
    backup = tmp_path / f".qs-swap-{dev:x}-{ino:x}-scratch"
    backup.mkdir()
    temp_dir = tmp_path / "stage"
    temp_project = temp_dir / "myapp"
    staged_db = temp_project / "db"
    staged_db.mkdir(parents=True)
    (staged_db / "data.txt").write_text("data\n")
    real_rename = _generation_files._rename_no_replace

    def _rename_then_die(source, dest, **kwargs):
        real_rename(source, dest, **kwargs)
        raise KeyboardInterrupt

    def _die(*_args, **_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(_generation_files, "_rename_no_replace", _rename_then_die)
    monkeypatch.setattr(_generation_files, "_rollback_interrupted_swap", _die)
    monkeypatch.setattr(
        _generation_files, "_remove_installed_entries", lambda *_a, **_k: None
    )
    monkeypatch.setattr(
        _generation_swap.shutil, "rmtree", lambda *_args, **_kwargs: None
    )

    with pytest.raises(KeyboardInterrupt):
        _generation._install_swap_items(
            project,
            temp_project,
            temp_dir,
            backup,
            _generation_files._target_entry_snapshot(project),
            frozenset({"quickscale.yml"}),
            verify=lambda: None,
            pre_publish_check=None,
        )

    assert (project / "db" / "data.txt").exists()
    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(project / "quickscale.yml", "myapp")
    assert str(backup) in str(exc.value)


def test_public_status_ambiguous_ledger_only_root_withholds_apply_advice(
    tmp_path: Path, monkeypatch
) -> None:
    """Ledger-only ambiguous roots get no unconditional apply hints."""
    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    _write_legacy_ledger(project, slug="myapp")
    _write_state(project / "myapp")
    monkeypatch.chdir(project)

    result = CliRunner().invoke(status)

    assert result.exit_code == 0, result.output
    assert "Ambiguous project roots" in result.output
    assert "Run 'quickscale apply' to initialize" not in result.output
    assert "no state yet — run 'quickscale apply'" not in result.output


def test_stranded_git_recovery_moves_git_metadata_and_every_backed_up_file(
    tmp_path: Path,
) -> None:
    """Following the refusal text recovers a real Git checkout byte for byte."""
    project = tmp_path / "myapp"
    project.mkdir()
    _write_config(project / "quickscale.yml")
    _write_state(project)
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    (project / "tracked.txt").write_text("committed\n")
    subprocess.run(
        ["git", "add", "tracked.txt", "quickscale.yml"], cwd=project, check=True
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=test@example.com",
            "-c",
            "user.name=Test",
            "commit",
            "-qm",
            "initial",
        ],
        cwd=project,
        check=True,
    )
    (project / "tracked.txt").write_text("uncommitted change\n")
    (project / "notes.txt").write_text("untracked only copy\n")
    with (project / "quickscale.yml").open("a", encoding="utf-8") as config:
        config.write("# unstaged edit\n")

    dev, ino = _identity(project)
    backup = tmp_path / f".qs-swap-{dev:x}-{ino:x}-scratch"
    backup.mkdir()
    for name in (".git", "tracked.txt", "notes.txt"):
        shutil.move(str(project / name), str(backup / name))
    _write_installing_marker(backup)

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(project / "quickscale.yml", "myapp")

    message = str(exc.value)
    assert "`.git`" in message
    assert "uncommitted changes" in message
    assert "live originals" in message
    assert "untracked" in message

    shutil.move(str(backup / ".git"), str(project / ".git"))
    status_probe = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    assert status_probe.returncode == 0, status_probe.stderr
    for name in ("tracked.txt", "notes.txt"):
        shutil.move(str(backup / name), str(project / name))
    assert (project / "tracked.txt").read_text() == "uncommitted change\n"
    assert (project / "notes.txt").read_text() == "untracked only copy\n"
    assert (project / "quickscale.yml").read_text().endswith("# unstaged edit\n")

    (tmp_path / (backup.name + ".installing")).unlink()
    shutil.rmtree(backup)
    assert (
        _generation_target._determine_output_path(project / "quickscale.yml", "myapp")
        == project.resolve()
    )


def test_status_reports_stranded_backup_in_child_without_config_or_state(
    tmp_path: Path, monkeypatch
) -> None:
    """Status names the stranded backup even when the swap moved both inputs."""
    import json

    child = tmp_path / "myapp"
    child.mkdir()
    backup = _write_bound_backup_payload(tmp_path, child, "notes.txt", "only copy\n")
    _write_installing_marker(backup)
    monkeypatch.chdir(child)

    text_result = CliRunner().invoke(status)
    assert text_result.exit_code != 0, text_result.output
    assert str(backup) in text_result.output
    assert "`git restore -- <path>`" in text_result.output
    assert "Not in a QuickScale project directory" not in text_result.output

    json_result = CliRunner().invoke(status, ["--json"])
    assert json_result.exit_code == 0, json_result.output
    payload = json.loads(json_result.output)
    assert payload["stranded_swap_backup"] == str(backup)


def test_public_status_json_withholds_adoption_steps_for_ambiguous_roots(
    tmp_path: Path, monkeypatch
) -> None:
    """Ambiguous-root JSON keeps step facts but withholds apply instructions."""
    import json

    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    state_dir = project / ".quickscale"
    state_dir.mkdir(parents=True)
    (state_dir / "state.yml").write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "created_at": "2025-12-01T10:00:00",
                    "last_applied": "2025-12-01T12:00:00",
                    "project_contract": "0.88.0",
                },
                "modules": {
                    "orgs": {
                        "version": "0.88.0",
                        "commit_sha": None,
                        "embedded_at": "2025-12-01T11:00:00",
                        "options": {},
                    }
                },
                "managed_regions": [
                    {"path": "Makefile", "region": "core", "hash": "0" * 64}
                ],
            }
        )
    )
    (project / "Makefile").write_text("all:\n\techo hi\n")
    orgs_manifest = project / "modules" / "orgs" / "module.yml"
    orgs_manifest.parent.mkdir(parents=True)
    shipped_manifest = (
        Path(__file__).parents[3] / "quickscale_modules" / "orgs" / "module.yml"
    )
    shutil.copy(shipped_manifest, orgs_manifest)
    _write_state(project / "myapp")
    monkeypatch.chdir(project)

    result = CliRunner().invoke(status, ["--json"])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["ambiguous_project_roots"] == [
        str(project.resolve()),
        str((project / "myapp").resolve()),
    ]
    steps = payload["drift"]["contract_vintage"]["project_steps_behind"]
    assert steps
    assert all(not step.get("manual_adoption_steps") for step in steps)
    modules_behind = payload["drift"]["contract_vintage"]["modules_behind"]
    assert modules_behind
    assert all(not entry.get("manual_adoption_steps") for entry in modules_behind)
    assert "Run `quickscale apply`" not in result.output


def test_symlinked_child_target_refuses_in_plan_apply_and_status_advice(
    tmp_path: Path, monkeypatch
) -> None:
    """A symlinked standalone child refuses like apply, before any YAML write."""
    import json

    work = tmp_path / "work"
    config = _write_config(work / "quickscale.yml")
    original = config.read_text()
    checkout = tmp_path / "checkout"
    _write_state(checkout)
    (work / "myapp").symlink_to(checkout, target_is_directory=True)
    monkeypatch.chdir(work)

    plan_result = CliRunner().invoke(plan, ["--reconfigure", "--yes"])
    assert plan_result.exit_code != 0, plan_result.output
    assert "symbolic link" in plan_result.output
    assert config.read_text() == original

    apply_result = CliRunner().invoke(
        apply,
        ["--force", "--no-docker", "--yes", "--acknowledge-contract-vintage"],
    )
    assert apply_result.exit_code != 0, apply_result.output
    assert "symbolic link" in apply_result.output

    text_result = CliRunner().invoke(status)
    assert text_result.exit_code == 0, text_result.output
    assert "symbolic link" in text_result.output
    assert "Configuration matches applied state" not in text_result.output
    assert "Run 'quickscale apply' to apply these changes" not in text_result.output

    json_result = CliRunner().invoke(status, ["--json"])
    assert json_result.exit_code == 0, json_result.output
    pending = json.loads(json_result.output)["pending_changes"]
    assert pending["symlinked_target"] is True
    assert pending["has_changes"] is True


def test_symlinked_child_to_empty_referent_still_blocks_status_apply_advice(
    tmp_path: Path, monkeypatch
) -> None:
    """A symlinked child blocks status advice even with no referent identity."""
    import json

    work = tmp_path / "work"
    config = _write_config(work / "quickscale.yml")
    original = config.read_text()
    empty = tmp_path / "empty"
    empty.mkdir()
    (work / "myapp").symlink_to(empty, target_is_directory=True)
    monkeypatch.chdir(work)

    plan_result = CliRunner().invoke(plan, ["--reconfigure", "--yes"])
    assert plan_result.exit_code != 0, plan_result.output
    assert "symbolic link" in plan_result.output
    assert config.read_text() == original

    text_result = CliRunner().invoke(status)
    assert text_result.exit_code == 0, text_result.output
    assert "symbolic link" in text_result.output
    assert "Configuration matches applied state" not in text_result.output
    assert "Run 'quickscale apply' to initialize" not in text_result.output

    json_result = CliRunner().invoke(status, ["--json"])
    assert json_result.exit_code == 0, json_result.output
    payload = json.loads(json_result.output)
    assert payload["pending_changes"]["symlinked_target"] is True
    assert "Run `quickscale apply`" not in json_result.output


def test_symlinked_child_with_region_drift_qualifies_apply_advice(
    tmp_path: Path, monkeypatch
) -> None:
    """Region-drift apply advice stays qualified behind a symlinked target."""
    work = tmp_path / "work"
    _write_config(work / "quickscale.yml")
    checkout = tmp_path / "checkout"
    state_dir = checkout / ".quickscale"
    state_dir.mkdir(parents=True)
    (checkout / "Makefile").write_text("all:\n\techo hi\n")
    (state_dir / "state.yml").write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "created_at": "2025-12-01T10:00:00",
                    "last_applied": "2025-12-01T12:00:00",
                    "project_contract": "0.88.0",
                },
                "modules": {},
                "managed_regions": [
                    {"path": "Makefile", "region": "core", "hash": "0" * 64}
                ],
            }
        )
    )
    (work / "myapp").symlink_to(checkout, target_is_directory=True)
    monkeypatch.chdir(work)

    result = CliRunner().invoke(status)

    assert result.exit_code == 0, result.output
    assert "symbolic link" in result.output
    assert result.output.index(
        "symbolic-link project target above"
    ) < result.output.index("Add each missing marker pair")


def test_unused_symlink_child_beside_applied_parent_does_not_block_status(
    tmp_path: Path, monkeypatch
) -> None:
    """A non-selected child link beside an applied parent is not the target."""
    import json

    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    _write_state(project)
    empty = tmp_path / "empty"
    empty.mkdir()
    (project / "myapp").symlink_to(empty, target_is_directory=True)
    monkeypatch.chdir(project)

    assert _generation_target._determine_output_path(config, "myapp") == (
        project.resolve()
    )

    text_result = CliRunner().invoke(status)
    assert text_result.exit_code == 0, text_result.output
    assert "symbolic link" not in text_result.output
    assert "Configuration matches applied state" in text_result.output

    json_result = CliRunner().invoke(status, ["--json"])
    assert json_result.exit_code == 0, json_result.output
    pending = json.loads(json_result.output)["pending_changes"]
    assert pending.get("symlinked_target") is not True
    assert pending["has_changes"] is False


def test_stranded_recovery_quarantines_published_directory_collision(
    tmp_path: Path,
) -> None:
    """A published directory collision is quarantined, never silently overwritten."""
    project = tmp_path / "myapp"
    package = project / "pkg"
    package.mkdir(parents=True)
    _write_config(project / "quickscale.yml")
    _write_state(project)
    (package / "settings.py").write_text("original edit\n")

    dev, ino = _identity(project)
    backup = tmp_path / f".qs-swap-{dev:x}-{ino:x}-scratch"
    backup.mkdir()
    shutil.move(str(package), str(backup / "pkg"))
    published = project / "pkg"
    published.mkdir()
    (published / "settings.py").write_text("generated\n")
    (published / "urls.py").write_text("generated urls\n")
    _write_installing_marker(backup)

    with pytest.raises(click.ClickException, match="interrupted apply backup") as exc:
        _generation_target._determine_output_path(project / "quickscale.yml", "myapp")
    assert "quarantine" in str(exc.value)

    quarantine = project / "pkg.published-quarantine"
    published.rename(quarantine)
    shutil.move(str(backup / "pkg"), str(project / "pkg"))

    assert (project / "pkg" / "settings.py").read_text() == "original edit\n"
    assert (quarantine / "settings.py").read_text() == "generated\n"
    assert (quarantine / "urls.py").read_text() == "generated urls\n"

    (tmp_path / (backup.name + ".installing")).unlink()
    shutil.rmtree(backup)
    assert (
        _generation_target._determine_output_path(project / "quickscale.yml", "myapp")
        == project.resolve()
    )


def test_status_reports_a_package_disagreement_without_claiming_a_match(
    tmp_path: Path, monkeypatch
) -> None:
    """Status reports a package-only edit as pending, never as a match."""
    import json

    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    _write_state(project, package="recordedapp")
    monkeypatch.chdir(project)

    text_result = CliRunner().invoke(status)
    assert text_result.exit_code == 0, text_result.output
    assert "Package: recordedapp → myapp" in text_result.output
    assert "Project package differs" in text_result.output
    assert "Run 'quickscale apply' to apply these changes" not in text_result.output
    assert "Configuration matches applied state" not in text_result.output

    json_result = CliRunner().invoke(status, ["--json"])
    assert json_result.exit_code == 0, json_result.output
    pending = json.loads(json_result.output)["pending_changes"]
    assert pending["has_changes"] is True
    assert pending["package_changed"] is True
    assert pending["slug_conflict"] is False


def test_apply_refuses_a_package_disagreement_without_writes(
    tmp_path: Path, monkeypatch
) -> None:
    """Apply refuses a package-only edit before any write or journal."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    state_path = _write_state(project, package="recordedapp")
    state_bytes = state_path.read_bytes()
    config_bytes = config.read_bytes()
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        ["--no-docker", "--yes", "--acknowledge-contract-vintage"],
    )

    assert result.exit_code != 0, result.output
    assert "names project package" in result.output
    assert state_path.read_bytes() == state_bytes
    assert config.read_bytes() == config_bytes
    assert not (project / "manage.py").exists()
    assert not (project / "myapp").exists()
    assert not (project / ".quickscale" / "update-journal.yml").exists()


def test_apply_with_pending_journal_and_package_disagreement_writes_nothing(
    tmp_path: Path, monkeypatch
) -> None:
    """A pending journal refuses apply without touching any record."""
    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    state_path = _write_state(project, package="recordedapp")
    journal_path = _seed_pending_journal(project)
    state_bytes = state_path.read_bytes()
    config_bytes = config.read_bytes()
    journal_bytes = journal_path.read_bytes()
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        ["--no-docker", "--yes", "--acknowledge-contract-vintage"],
    )

    assert result.exit_code != 0, result.output
    assert state_path.read_bytes() == state_bytes
    assert config.read_bytes() == config_bytes
    assert journal_path.read_bytes() == journal_bytes
    assert not (project / "manage.py").exists()
    assert not (project / "myapp").exists()


def test_update_preconditions_refuse_a_package_disagreement(tmp_path: Path) -> None:
    """Update refuses a package-only edit before vintage, guards, or journal."""
    import quickscale_cli.commands._module_update_flow as _update_flow
    from quickscale_core.project_state import ProjectStateManager

    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    _write_state(project, package="recordedapp")
    state = ProjectStateManager(project).load_state()
    assert state is not None

    with pytest.raises(click.ClickException, match="names project package"):
        _update_flow._validate_update_preconditions(
            state, project, acknowledged=False, confirming=False
        )
    assert not (project / ".quickscale" / "update-journal.yml").exists()

    _write_state(project)
    matching_state = ProjectStateManager(project).load_state()
    assert matching_state is not None
    _update_flow._refuse_package_disagreement(matching_state, project)
    assert _update_flow._load_update_state(project) is None

    _write_state(project, package="recordedapp")
    with pytest.raises(click.ClickException, match="names project package"):
        _update_flow._load_update_state(project)

    _write_state(project, package="recordedapp")
    mismatched_state = ProjectStateManager(project).load_state()
    assert mismatched_state is not None
    (project / "quickscale.yml").rename(project / "intent.yml")
    _update_flow._refuse_package_disagreement(mismatched_state, project)

    from quickscale_cli.commands._module_update_journal import _UpdateJournalError

    target = project / "target.yml"
    target.write_text(_CONFIG_TEXT)
    (project / "quickscale.yml").symlink_to(target)
    with pytest.raises(_UpdateJournalError, match="quickscale.yml"):
        _update_flow._load_update_state(project)


def test_removal_plan_refuses_a_package_disagreement_without_writes(
    tmp_path: Path,
) -> None:
    """Removal planning refuses a package-only edit before any staging."""
    import quickscale_cli.commands._remove_plan as _remove_plan
    from quickscale_cli.commands.remove_command import _build_removal_plan
    from quickscale_core.project_state import ProjectStateManager
    from quickscale_core.schema.config_schema import validate_config
    from quickscale_core.schema.state_schema import StateManager

    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    state_path = _write_state(project, package="recordedapp")
    state_bytes = state_path.read_bytes()

    with pytest.raises(click.ClickException, match="names project package"):
        _build_removal_plan(project, "auth", StateManager(project))
    assert state_path.read_bytes() == state_bytes
    assert not (project / ".quickscale" / "remove-recovery").exists()

    _write_state(project)
    matching_state = ProjectStateManager(project).load_state()
    assert matching_state is not None
    resolved = _remove_plan._resolve_project_package(
        validate_config(_CONFIG_TEXT), matching_state
    )
    assert resolved == "myapp"


def test_deploy_admission_refuses_a_package_disagreement(tmp_path: Path) -> None:
    """Deploy admission refuses a package-only edit from snapshot bytes."""
    import quickscale_cli.commands.deployment_commands as _deployment

    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    _write_state(project, package="recordedapp")

    with pytest.raises(click.ClickException, match="names project package"):
        _deployment._admit_project_snapshot(project)

    legacy = tmp_path / "legacy"
    _write_config(legacy / "quickscale.yml")
    state, _snapshot = _deployment._admit_project_snapshot(legacy)
    assert state is None


def test_standalone_apply_context_has_no_package_disagreement(tmp_path: Path) -> None:
    """Standalone creation keeps no existing state and no package change."""
    scratch = tmp_path / "scratch"
    config = _write_config(scratch / "intent.yml")

    ctx = _context._prepare_apply_context(config)

    assert ctx.existing_state is None
    assert ctx.delta.package_changed is False
    assert ctx.delta.has_changes is True


def _write_state_with_auth_module(project: Path, package: str) -> Path:
    state_dir = project / ".quickscale"
    state_dir.mkdir(parents=True, exist_ok=True)
    state_path = state_dir / "state.yml"
    state_path.write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": package,
                    "theme": "showcase_react",
                    "created_at": "2025-12-01T10:00:00",
                    "last_applied": "2025-12-01T12:00:00",
                },
                "modules": {
                    "auth": {
                        "version": "0.90.0",
                        "commit_sha": "c" * 40,
                        "embedded_at": "2025-12-01T11:00:00",
                        "options": {},
                    }
                },
            }
        )
    )
    return state_path


def _git_init_and_commit(project: Path) -> str:
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    subprocess.run(
        ["git", "add", "quickscale.yml", ".quickscale/state.yml"],
        cwd=project,
        check=True,
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=test@example.com",
            "-c",
            "user.name=Test",
            "commit",
            "-qm",
            "initial",
        ],
        cwd=project,
        check=True,
    )
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def test_public_update_refuses_a_package_disagreement_without_writes(
    tmp_path: Path, monkeypatch
) -> None:
    """Public update dispatch refuses before any journal or pull."""
    from quickscale_cli.commands._module_update import update as update_command

    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    state_path = _write_state_with_auth_module(project, package="recordedapp")
    _git_init_and_commit(project)
    state_bytes = state_path.read_bytes()
    monkeypatch.chdir(project)

    result = CliRunner().invoke(update_command)

    assert result.exit_code != 0, result.output
    assert "names project package" in result.output
    assert state_path.read_bytes() == state_bytes
    assert not (project / ".quickscale" / "update-journal.yml").exists()


def test_public_remove_refuses_a_package_disagreement_without_writes(
    tmp_path: Path, monkeypatch
) -> None:
    """Public remove dispatch refuses during planning, before staging."""
    from quickscale_cli.commands.remove_command import remove as remove_command

    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    state_path = _write_state_with_auth_module(project, package="recordedapp")
    (project / "modules" / "auth").mkdir(parents=True)
    (project / "myapp").mkdir()
    state_bytes = state_path.read_bytes()
    monkeypatch.chdir(project)

    result = CliRunner().invoke(remove_command, ["auth", "--force"])

    assert result.exit_code != 0, result.output
    assert "names project package" in result.output
    assert state_path.read_bytes() == state_bytes
    assert not (project / ".quickscale" / "remove-recovery").exists()


def test_public_deploy_refuses_a_package_disagreement_without_writes(
    tmp_path: Path, monkeypatch
) -> None:
    """Public deploy dispatch refuses during admission, before remote work."""
    from quickscale_cli.commands.deployment_commands import railway

    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    state_path = _write_state(project, package="recordedapp")
    state_bytes = state_path.read_bytes()
    monkeypatch.chdir(project)

    result = CliRunner().invoke(railway)

    assert result.exit_code != 0, result.output
    assert "names project package" in result.output
    assert state_path.read_bytes() == state_bytes


def test_public_interrupted_update_refuses_a_package_disagreement(
    tmp_path: Path, monkeypatch
) -> None:
    """A journaled resume refuses a package edit before any recovery step."""
    from quickscale_cli.commands._module_update import update as update_command

    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    state_path = _write_state_with_auth_module(project, package="myapp")
    head = _git_init_and_commit(project)
    journal_path = _seed_pending_journal(project)
    # Re-seed the journal on the real baseline commit.
    journal_path.unlink()
    _write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            _ModuleUpdateTarget(
                name="auth",
                version="0.91.0",
                branch="splits/auth-module",
                commit_sha="d" * 40,
            ),
        ),
    )
    config.write_text(config.read_text().replace("package: myapp", "package: otherapp"))
    journal_bytes = journal_path.read_bytes()
    state_bytes = state_path.read_bytes()
    monkeypatch.chdir(project)

    result = CliRunner().invoke(update_command, ["--yes"])

    assert result.exit_code != 0, result.output
    assert "names project package" in result.output
    assert journal_path.read_bytes() == journal_bytes
    assert state_path.read_bytes() == state_bytes
    assert not (project / ".quickscale" / "update-staging").exists()


def test_status_package_conflict_takes_drift_guidance_precedence(
    tmp_path: Path, monkeypatch
) -> None:
    """Region-drift guidance reconciles the package before advising apply."""
    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    state_dir = project / ".quickscale"
    state_dir.mkdir(parents=True)
    (state_dir / "state.yml").write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "recordedapp",
                    "theme": "showcase_react",
                    "created_at": "2025-12-01T10:00:00",
                    "last_applied": "2025-12-01T12:00:00",
                },
                "modules": {},
                "managed_regions": [
                    {"path": "Makefile", "region": "core", "hash": "0" * 64}
                ],
            }
        )
    )
    (project / "Makefile").write_text("all:\n\techo hi\n")
    monkeypatch.chdir(project)

    result = CliRunner().invoke(status)

    assert result.exit_code == 0, result.output
    assert "Project package differs" in result.output
    assert result.output.index(
        "reconcile the recorded project package"
    ) < result.output.index("Add each missing marker pair")


def test_status_reports_a_legacy_snapshot_package_conflict(
    tmp_path: Path, monkeypatch
) -> None:
    """Status reports the legacy-recorded package without materializing state."""
    import json

    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    _write_legacy_ledger(project, slug="myapp", package="recordedapp")
    monkeypatch.chdir(project)

    text_result = CliRunner().invoke(status)
    assert text_result.exit_code == 0, text_result.output
    assert "Project package differs" in text_result.output
    assert "Run 'quickscale apply' to initialize" not in text_result.output
    assert "no state yet — run 'quickscale apply'" not in text_result.output
    assert "Configuration matches applied state" not in text_result.output
    assert not (project / ".quickscale" / "state.yml").exists()

    json_result = CliRunner().invoke(status, ["--json"])
    assert json_result.exit_code == 0, json_result.output
    pending = json.loads(json_result.output)["pending_changes"]
    assert pending["has_changes"] is True
    assert pending["package_conflict"] is True
    assert pending["recorded_package"] == "recordedapp"
    assert pending["slug_conflict"] is False


def test_public_interrupted_update_refuses_a_fifo_desired_config_promptly(
    tmp_path: Path, monkeypatch
) -> None:
    """A FIFO desired config refuses promptly instead of blocking the read."""
    from quickscale_cli.commands._module_update import update as update_command

    project = tmp_path / "myapp-v0.91"
    config = _write_config(project / "quickscale.yml")
    _write_state_with_auth_module(project, package="myapp")
    head = _git_init_and_commit(project)
    _write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            _ModuleUpdateTarget(
                name="auth",
                version="0.91.0",
                branch="splits/auth-module",
                commit_sha="d" * 40,
            ),
        ),
    )
    journal_path = project / ".quickscale" / "update-journal.yml"
    journal_bytes = journal_path.read_bytes()
    transaction_id = yaml.safe_load(journal_bytes)["id"]
    staging = project / ".quickscale" / "update-staging" / transaction_id
    staging.mkdir(parents=True)
    sentinel = staging / "keep.txt"
    sentinel.write_text("keep\n")
    config.unlink()
    os.mkfifo(config)
    monkeypatch.chdir(project)

    result = CliRunner().invoke(update_command, ["--yes"])

    assert result.exit_code != 0, result.output
    assert "quickscale.yml" in result.output
    assert "not a regular file" in result.output
    assert journal_path.read_bytes() == journal_bytes
    assert sentinel.read_text() == "keep\n"


def test_apply_custom_config_path_names_the_selected_file(
    tmp_path: Path, monkeypatch
) -> None:
    """A custom-path apply refusal names that file and the original invocation."""
    project = tmp_path / "myapp-v0.91"
    _write_config(project / "selected config.yml")
    state_path = _write_state(project, package="recordedapp")
    state_bytes = state_path.read_bytes()
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        [
            "selected config.yml",
            "--no-docker",
            "--yes",
            "--acknowledge-contract-vintage",
        ],
    )

    assert result.exit_code != 0, result.output
    assert "selected config.yml" in result.output
    assert "original 'quickscale apply' invocation" in result.output
    assert state_path.read_bytes() == state_bytes


def test_status_json_withholds_adoption_steps_for_a_package_conflict(
    tmp_path: Path, monkeypatch
) -> None:
    """JSON keeps step facts but withholds apply instructions on package conflict."""
    import json

    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    state_dir = project / ".quickscale"
    state_dir.mkdir(parents=True)
    (state_dir / "state.yml").write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "recordedapp",
                    "theme": "showcase_react",
                    "created_at": "2025-12-01T10:00:00",
                    "last_applied": "2025-12-01T12:00:00",
                    "project_contract": "0.88.0",
                },
                "modules": {},
            }
        )
    )
    monkeypatch.chdir(project)

    result = CliRunner().invoke(status, ["--json"])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["pending_changes"]["package_conflict"] is True
    steps = payload["drift"]["contract_vintage"]["project_steps_behind"]
    assert steps
    assert all(not step.get("manual_adoption_steps") for step in steps)


def test_module_content_drift_advice_reconciles_package_first(capsys) -> None:
    """Module-content drift advice names package reconciliation before update."""
    import quickscale_cli.commands._status_display as _status_display

    _status_display._display_module_content_drift(
        {
            "module_content_drift": [
                {
                    "module": "auth",
                    "changed_paths": ["modules/auth/views.py"],
                    "unverifiable_reason": None,
                }
            ]
        },
        package_conflict=True,
    )

    output = capsys.readouterr().out
    assert "Reconcile the recorded project package first" in output


def test_deploy_admission_selects_the_desired_package_without_state(
    tmp_path: Path,
) -> None:
    """Stateless deploy admission binds the admitted desired package."""
    import quickscale_cli.commands.deployment_commands as _deployment
    from quickscale_core.project_state import ProjectStateManager

    legacy = tmp_path / "legacy"
    legacy.mkdir()
    (legacy / "quickscale.yml").write_text(
        _CONFIG_TEXT.replace("package: myapp", "package: actual_pkg")
    )
    state, snapshot = _deployment._admit_project_snapshot(legacy)

    assert state is None
    assert "actual_pkg/settings/production.py" in snapshot
    assert (
        _deployment._deploy_settings_package(
            None, {"quickscale.yml": b"project:\n  package: actual_pkg\n"}
        )
        == "actual_pkg"
    )
    assert _deployment._deploy_settings_package(None, {}) is None

    _write_state(legacy, package="recordedapp")
    recorded_state = ProjectStateManager(legacy).load_state()
    assert recorded_state is not None
    assert (
        _deployment._deploy_settings_package(
            recorded_state, {"quickscale.yml": b"project:\n  package: actual_pkg\n"}
        )
        == "recordedapp"
    )


def test_deploy_admission_refuses_stateless_package_against_dockerfile(
    tmp_path: Path,
) -> None:
    """A stateless scaffold naming another package refuses admission."""
    import quickscale_cli.commands.deployment_commands as _deployment

    scaffold = tmp_path / "myapp"
    _write_config(scaffold / "quickscale.yml")
    (scaffold / "Dockerfile").write_text(
        "ENV DJANGO_SETTINGS_MODULE=myapp.settings.production\n"
    )
    production = scaffold / "myapp" / "settings" / "production.py"
    production.parent.mkdir(parents=True)
    production.write_text("# production settings\n")
    (scaffold / "quickscale.yml").write_text(
        _CONFIG_TEXT.replace("package: myapp", "package: renamedapp")
    )

    with pytest.raises(click.ClickException, match="Dockerfile selects"):
        _deployment._admit_project_snapshot(scaffold)

    (scaffold / "quickscale.yml").write_text(_CONFIG_TEXT)
    state, snapshot = _deployment._admit_project_snapshot(scaffold)
    assert state is None
    assert "myapp/settings/production.py" in snapshot


def test_apply_legacy_only_refusal_names_the_recorded_state(
    tmp_path: Path, monkeypatch
) -> None:
    """A ledger-only package refusal uses source-neutral wording."""
    project = tmp_path / "myapp-v0.91"
    _write_config(project / "quickscale.yml")
    state_dir = project / ".quickscale"
    state_dir.mkdir(parents=True)
    (state_dir / "apply-recovery.yml").write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "recordedapp",
                    "theme": "showcase_react",
                    "created_at": "2025-12-01T10:00:00",
                    "last_applied": "2025-12-01T12:00:00",
                },
                "modules": {},
                "git_index_checkpoint": "a" * 40,
            }
        )
    )
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        ["--no-docker", "--yes", "--acknowledge-contract-vintage"],
    )

    assert result.exit_code != 0, result.output
    assert "the recorded state records 'recordedapp'" in result.output
    assert ".quickscale/state.yml records" not in result.output
    assert "original 'quickscale apply' invocation" in result.output
    assert not (project / ".quickscale" / "state.yml").exists()


def test_deploy_admission_resolves_package_from_dockerfile_only(
    tmp_path: Path,
) -> None:
    """Dockerfile-only evidence binds selection; labels never override ENV."""
    import quickscale_cli.commands.deployment_commands as _deployment

    scaffold = tmp_path / "recipient-v91"
    scaffold.mkdir()
    dockerfile = scaffold / "Dockerfile"
    dockerfile.write_text(
        "FROM python:3.14 AS build\n"
        "ENV DJANGO_SETTINGS_MODULE=stage_pkg.settings.production\n"
        "FROM python:3.14\n"
        'LABEL legacy="old_pkg.settings.production"\n'
        "ENV PYTHONUNBUFFERED=1 \\\n"
        "    DJANGO_SETTINGS_MODULE=donor_pkg.settings.production\n"
    )

    # No desired YAML: the effective final-stage assignment binds.
    state, snapshot = _deployment._admit_project_snapshot(scaffold)
    assert state is None
    assert "donor_pkg/settings/production.py" in snapshot
    assert _deployment._deploy_settings_package(None, snapshot) == "donor_pkg"

    # A matching desired package is accepted despite the LABEL mention.
    (scaffold / "quickscale.yml").write_text(
        _CONFIG_TEXT.replace("package: myapp", "package: donor_pkg")
    )
    state, snapshot = _deployment._admit_project_snapshot(scaffold)
    assert state is None
    assert _deployment._deploy_settings_package(None, snapshot) == "donor_pkg"

    # A quoted mention inside another ENV value is not an assignment.
    dockerfile.write_text(
        dockerfile.read_text()
        + 'ENV APP_DESCRIPTION="uses DJANGO_SETTINGS_MODULE=old_pkg.settings.production"\n'
    )
    state, snapshot = _deployment._admit_project_snapshot(scaffold)
    assert state is None
    assert _deployment._deploy_settings_package(None, snapshot) == "donor_pkg"

    # The legacy space form assigns the whole remainder to its own key.
    dockerfile.write_text(
        dockerfile.read_text()
        + "ENV APP_DESCRIPTION uses DJANGO_SETTINGS_MODULE=old_pkg.settings.production\n"
    )
    state, snapshot = _deployment._admit_project_snapshot(scaffold)
    assert state is None
    assert _deployment._deploy_settings_package(None, snapshot) == "donor_pkg"

    # A tab delimiter is BuildKit-valid instruction syntax and binds alone.
    dockerfile.write_text(
        dockerfile.read_text().replace(
            "ENV PYTHONUNBUFFERED=1 \\\n"
            "    DJANGO_SETTINGS_MODULE=donor_pkg.settings.production\n",
            "ENV PYTHONUNBUFFERED=1\n"
            "ENV\tDJANGO_SETTINGS_MODULE=donor_pkg.settings.production\n",
        )
    )
    assert "\tDJANGO_SETTINGS_MODULE=donor_pkg" in dockerfile.read_text()
    (scaffold / "quickscale.yml").unlink()
    state, snapshot = _deployment._admit_project_snapshot(scaffold)
    assert state is None
    assert _deployment._deploy_settings_package(None, snapshot) == "donor_pkg"
    (scaffold / "quickscale.yml").write_text(
        _CONFIG_TEXT.replace("package: myapp", "package: donor_pkg")
    )

    # A conflicting effective assignment refuses before remote work.
    dockerfile.write_text(
        dockerfile.read_text().replace(
            "DJANGO_SETTINGS_MODULE=donor_pkg.settings.production",
            "DJANGO_SETTINGS_MODULE=other_pkg.settings.production",
        )
    )
    with pytest.raises(click.ClickException, match="Dockerfile selects"):
        _deployment._admit_project_snapshot(scaffold)


def test_public_deploy_refuses_stateless_conflict_without_creating_state_dir(
    tmp_path: Path, monkeypatch
) -> None:
    """Public deploy refuses a stateless conflict leaving no new path."""
    from quickscale_cli.commands.deployment_commands import railway

    scaffold = tmp_path / "myapp"
    scaffold.mkdir()
    (scaffold / "Dockerfile").write_text(
        "FROM python:3.14\nENV DJANGO_SETTINGS_MODULE=myapp.settings.production\n"
    )
    (scaffold / "quickscale.yml").write_text(
        _CONFIG_TEXT.replace("package: myapp", "package: renamedapp")
    )
    before = sorted(path.name for path in scaffold.iterdir())
    monkeypatch.chdir(scaffold)

    result = CliRunner().invoke(railway)

    assert result.exit_code != 0, result.output
    assert "Dockerfile selects" in result.output
    assert sorted(path.name for path in scaffold.iterdir()) == before
    assert not (scaffold / ".quickscale").exists()
