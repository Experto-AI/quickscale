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
from pathlib import Path

import click
import pytest
import yaml
from click.testing import CliRunner

import quickscale_cli.commands._context as _context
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


def _write_legacy_ledger(root: Path, slug: str) -> Path:
    state_dir = root / ".quickscale"
    state_dir.mkdir(parents=True, exist_ok=True)
    ledger = state_dir / "apply-recovery.yml"
    ledger.write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": slug,
                    "package": slug,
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
    assert "Restore its .quickscale records" in result.output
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
