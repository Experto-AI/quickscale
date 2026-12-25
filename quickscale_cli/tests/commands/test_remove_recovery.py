"""Durable removal recovery: interruption, restart and admission controls."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import click
import pytest
import yaml
from click.testing import CliRunner

import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._remove_dependency as _remove_dependency
import quickscale_cli.commands._remove_recovery as _remove_recovery
import quickscale_cli.commands._remove_recovery_publish as _remove_recovery_publish
import quickscale_cli.commands._remove_plan as _remove_plan
import quickscale_cli.commands._remove_recovery_record as _remove_recovery_record
import quickscale_cli.commands._remove_recovery_rollback as _remove_recovery_rollback
import quickscale_cli.commands._remove_recovery_store as _remove_recovery_store
from quickscale_cli.commands import (
    _generation_files,
    _generation_target,
    _module_update_helpers,
)
from quickscale_cli.commands import remove_command as _remove_command_module
from quickscale_cli.commands.remove_command import _removal_targets, remove
from quickscale_core.advisory_lock import AdvisoryLock
from quickscale_core.schema.state_schema import StateManager

_MODULES_ROOT = Path(__file__).resolve().parents[3] / "quickscale_modules"
_RULE = ".quickscale/remove-recovery/\n"


def _write_project(project_path: Path, module: str = "auth") -> None:
    """Write a generated-project layout with one embedded module."""
    project_path.mkdir()
    module_dir = project_path / "modules" / module
    module_dir.mkdir(parents=True)
    (module_dir / "__init__.py").write_text("")
    (module_dir / "module.yml").write_text(
        (_MODULES_ROOT / module / "module.yml").read_text()
    )

    package_dir = project_path / "myproject"
    (package_dir / "settings").mkdir(parents=True)
    (package_dir / "__init__.py").write_text("")
    (package_dir / "settings" / "__init__.py").write_text("")
    (package_dir / "settings" / "modules.py").write_text("ORIGINAL = ['auth']\n")
    (package_dir / "urls_modules.py").write_text("ORIGINAL_URLS = ['auth']\n")
    managed_dir = package_dir / "quickscale_managed"
    managed_dir.mkdir()
    (managed_dir / "__init__.py").write_text("# managed\n")

    quickscale_dir = project_path / ".quickscale"
    quickscale_dir.mkdir()
    (quickscale_dir / "state.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myproject",
                    "package": "myproject",
                    "theme": "showcase_react",
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {
                    module: {
                        "version": "0.88.0",
                        "commit_sha": "abc123",
                        "embedded_at": "2025-01-01T00:00:00",
                        "options": {},
                    }
                },
            },
            sort_keys=False,
        )
    )
    (quickscale_dir / "config.yml").write_text(
        yaml.safe_dump(
            {
                "default_remote": "https://github.com/Experto-AI/quickscale.git",
                "modules": {
                    module: {
                        "prefix": f"modules/{module}",
                        "branch": f"splits/{module}-module",
                        "installed_version": "0.88.0",
                        "installed_at": "2025-01-01",
                    }
                },
            },
            sort_keys=False,
        )
    )
    (project_path / "quickscale.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myproject",
                    "package": "myproject",
                    "theme": "showcase_react",
                },
                "modules": {module: {}},
                "docker": {"start": False},
            },
            sort_keys=False,
        )
    )
    (project_path / ".dockerignore").write_text(_RULE)
    (project_path / ".env").write_text("DJANGO_SETTINGS_MODULE=myproject.settings\n")
    (project_path / "pyproject.toml").write_text('[tool.poetry]\nname = "myproject"\n')


def _snapshot(root: Path) -> dict[str, tuple[str, bytes | None]]:
    """Capture every project file (and link) except the recovery store."""
    snapshot: dict[str, tuple[str, bytes | None]] = {}
    store = root / ".quickscale" / "remove-recovery"
    for entry in sorted(root.rglob("*")):
        if entry == store or store in entry.parents:
            continue
        if entry.is_dir() and not entry.is_symlink():
            continue
        relative = entry.relative_to(root).as_posix()
        if entry.is_symlink():
            snapshot[relative] = ("symlink", os.readlink(entry).encode())
        else:
            snapshot[relative] = ("file", entry.read_bytes())
    return snapshot


def _begin_record(
    project_path: Path, module: str = "auth"
) -> _remove_recovery.RemovalRecord:
    """Create the durable record exactly as the command does before its writes."""
    return _remove_recovery.begin(
        project_path,
        module=module,
        project_package="myproject",
        targets=_removal_targets(module, "myproject"),
    )


def _invoke_remove(project_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(project_path)
    return CliRunner().invoke(
        remove,
        ["auth", "--force"],
        catch_exceptions=False,
    )


def _patch_lock_refresh(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the real Poetry binary out of the test process."""
    monkeypatch.setattr(
        _remove_dependency, "_remove_managed_module_dependency", lambda *_: True
    )
    monkeypatch.setattr(
        _module_update_io, "_refresh_update_lockfile", lambda _path: True
    )


# ---------------------------------------------------------------------------
# Interruption: the same compensation covers Ctrl-C and ordinary failures
# ---------------------------------------------------------------------------


def test_keyboard_interrupt_during_regeneration_rolls_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ctrl-C at the slow wiring step restores every mutation and exits 130."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    original = _snapshot(project_path)

    monkeypatch.chdir(project_path)
    with patch(
        "quickscale_cli.commands.remove_command.regenerate_managed_wiring",
        side_effect=KeyboardInterrupt,
    ):
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

    assert result.exit_code == 130
    assert _snapshot(project_path) == original
    assert not (project_path / ".quickscale" / "remove-recovery").exists()


def test_keyboard_interrupt_during_state_save_rolls_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ctrl-C before the applied-state write restores the pre-removal tree."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    original = _snapshot(project_path)

    monkeypatch.chdir(project_path)
    with patch.object(StateManager, "save", side_effect=KeyboardInterrupt):
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

    assert result.exit_code == 130
    assert _snapshot(project_path) == original
    assert not (project_path / ".quickscale" / "remove-recovery").exists()


def test_keyboard_interrupt_during_lock_refresh_rolls_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The audit's named fault point restores managed files and the module tree."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    original = _snapshot(project_path)
    monkeypatch.setattr(
        _remove_dependency, "_remove_managed_module_dependency", lambda *_: True
    )
    monkeypatch.setattr(
        _remove_dependency,
        "_refresh_poetry_lock",
        lambda _path: (_ for _ in ()).throw(KeyboardInterrupt),
    )

    monkeypatch.chdir(project_path)
    result = CliRunner().invoke(
        remove,
        ["auth", "--force"],
        catch_exceptions=False,
    )

    assert result.exit_code == 130
    assert _snapshot(project_path) == original


def test_rollback_failure_is_reported_separately(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed compensation keeps the interrupt and names the rollback failure."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)

    def _interrupt_then_fail_restore(*_args: object, **_kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.chdir(project_path)
    with (
        patch(
            "quickscale_cli.commands.remove_command.regenerate_managed_wiring",
            side_effect=KeyboardInterrupt,
        ),
        patch.object(
            _remove_recovery_rollback,
            "compensate",
            side_effect=_remove_recovery.RemovalRecoveryError("rollback broke"),
        ),
    ):
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

    assert result.exit_code == 130
    assert "rollback failed" in result.output.lower()
    assert "rollback broke" in result.output
    assert (project_path / ".quickscale" / "remove-recovery" / "record.yml").exists()


# ---------------------------------------------------------------------------
# Hard kill: a fresh process continues, refuses or cleans the record
# ---------------------------------------------------------------------------


def test_hard_kill_after_module_move_resumes_forward(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fresh invocation continues a removal interrupted after the tree move."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    record = _begin_record(project_path)
    record = _remove_recovery.move_module_tree(project_path, record, "modules/auth")
    assert not (project_path / "modules" / "auth").exists()
    assert record.outputs["modules/auth"] == ("absent",)

    monkeypatch.chdir(project_path)
    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert not (project_path / "modules" / "auth").exists()
    assert not (project_path / ".quickscale" / "remove-recovery").exists()
    state = yaml.safe_load((project_path / ".quickscale" / "state.yml").read_text())
    assert "auth" not in state.get("modules", {})


def test_prepared_record_restages_before_continuing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A record still in ``prepared`` re-stages its preimages and continues."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    record = _begin_record(project_path)
    _remove_recovery.set_phase(project_path, record, "prepared")

    monkeypatch.chdir(project_path)
    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert not (project_path / "modules" / "auth").exists()
    assert not (project_path / ".quickscale" / "remove-recovery").exists()


def test_resume_after_prune_still_refreshes_the_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A resumed run must refresh the lock even though the prune reports False."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    pyproject = project_path / "pyproject.toml"
    record = _begin_record(project_path)
    pyproject.write_text('[tool.poetry]\nname = "myproject"\nversion = "0.2.0"\n')
    record = _remove_recovery.record_output(
        project_path,
        record,
        "pyproject.toml",
        _remove_recovery.digest_path(pyproject),
    )
    record = _remove_recovery.set_phase(project_path, record, "mutating")
    calls = []

    def _false_prune(*_args: object, **_kwargs: object) -> bool:
        return False

    def _refresh(_path: Path) -> tuple[bool, bytes | None]:
        calls.append(_path)
        return True, None

    monkeypatch.setattr(
        _remove_dependency, "_remove_managed_module_dependency", _false_prune
    )
    monkeypatch.setattr(_remove_dependency, "_refresh_poetry_lock", _refresh)
    monkeypatch.chdir(project_path)

    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert calls == [project_path]


@pytest.mark.parametrize(
    ("patcher", "message"),
    [
        (
            "quickscale_cli.commands._remove_plan._record_regenerated_managed_hashes",
            "hash",
        ),
        (
            "quickscale_cli.commands.remove_command._remove_dependency._remove_managed_module_dependency",
            "prune",
        ),
    ],
)
def test_keyboard_interrupt_at_each_remaining_step_rolls_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    patcher: str,
    message: str,
) -> None:
    """Every recorded step runs the same compensation on Ctrl-C."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    original = _snapshot(project_path)
    monkeypatch.chdir(project_path)

    if message == "hash":
        target = (
            "quickscale_cli.commands._remove_plan._record_regenerated_managed_hashes"
        )
    else:
        target = (
            "quickscale_cli.commands.remove_command._remove_dependency."
            "_remove_managed_module_dependency"
        )
    with patch(target, side_effect=KeyboardInterrupt):
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

    assert result.exit_code == 130
    assert _snapshot(project_path) == original


def test_resume_after_module_left_state_and_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A retry whose module is already absent from state and config continues."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    record = _begin_record(project_path)
    state_path = project_path / ".quickscale" / "state.yml"
    state = yaml.safe_load(state_path.read_text())
    state["modules"] = {}
    state_path.write_text(yaml.safe_dump(state, sort_keys=False))
    record = _remove_recovery.record_output(
        project_path,
        record,
        ".quickscale/state.yml",
        _remove_recovery.digest_path(state_path),
    )
    config_path = project_path / "quickscale.yml"
    config = yaml.safe_load(config_path.read_text())
    config["modules"] = {}
    config_path.write_text(yaml.safe_dump(config, sort_keys=False))
    record = _remove_recovery.record_output(
        project_path,
        record,
        "quickscale.yml",
        _remove_recovery.digest_path(config_path),
    )
    _remove_recovery.set_phase(project_path, record, "mutating")

    monkeypatch.chdir(project_path)
    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert not (project_path / "modules" / "auth").exists()
    assert not (project_path / ".quickscale" / "remove-recovery").exists()


def test_precomputed_regeneration_outputs_are_recorded_before_the_live_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every wiring output digest is present before the live publication."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    original = _remove_recovery.publish_file

    def _checked_publish(
        live_project: Path,
        record: _remove_recovery.RemovalRecord,
        relative: str,
        source: Path,
    ) -> _remove_recovery.RemovalRecord:
        if relative == "myproject/settings/modules.py":
            assert record.outputs.get(relative)
        return original(live_project, record, relative, source)

    monkeypatch.setattr(_remove_recovery_publish, "publish_file", _checked_publish)
    monkeypatch.chdir(project_path)

    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code == 0, result.output


def test_isolated_lock_refresh_does_not_publish_before_verification(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The Poetry child writes the copy; the live lock changes only on publish."""
    project_path = tmp_path / "myproject"
    project_path.mkdir()
    (project_path / "pyproject.toml").write_text('[tool.poetry]\nname = "myproject"\n')
    (project_path / "poetry.lock").write_text("original-lock\n")

    def _write_isolated_lock(path: Path) -> bool:
        assert path != project_path
        (path / "poetry.lock").write_text("refreshed-lock\n")
        return True

    monkeypatch.setattr(
        _module_update_io, "_refresh_update_lockfile", _write_isolated_lock
    )

    success, payload = _remove_dependency._refresh_poetry_lock(project_path)

    assert success is True
    assert payload == b"refreshed-lock\n"
    assert (project_path / "poetry.lock").read_text() == "original-lock\n"

    _remove_dependency._publish_poetry_lock(project_path, payload)
    assert (project_path / "poetry.lock").read_text() == "refreshed-lock\n"


def test_post_rename_absence_resumes_from_the_staged_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A kill between the module rename and its receipt still resumes."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    record = _begin_record(project_path)
    record = _remove_recovery.move_module_tree(project_path, record, "modules/auth")
    # Simulate the kill before the ``absent`` receipt was published.
    record = _remove_recovery_record._save(
        project_path,
        replace(record, outputs={}),
    )
    _remove_recovery.set_phase(project_path, record, "mutating")

    monkeypatch.chdir(project_path)
    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert not (project_path / "modules" / "auth").exists()
    assert not (project_path / ".quickscale" / "remove-recovery").exists()


def test_keyboard_interrupt_while_staging_clears_the_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ctrl-C before the first live write exits 130 and leaves no store."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    original = _snapshot(project_path)
    monkeypatch.chdir(project_path)

    with patch.object(
        _remove_recovery_store,
        "_stage_preimages",
        side_effect=KeyboardInterrupt,
    ):
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

    assert result.exit_code == 130
    assert _snapshot(project_path) == original
    assert not (project_path / ".quickscale" / "remove-recovery").exists()


def test_keyboard_interrupt_during_committed_cleanup_does_not_roll_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """After commit, an interrupted cleanup leaves only retryable cleanup."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    monkeypatch.chdir(project_path)
    original = _remove_recovery_store._clear_store

    def _interrupt_cleanup(path: Path) -> None:
        if (path / ".quickscale" / "remove-recovery" / "record.yml").exists():
            raise KeyboardInterrupt
        original(path)

    with patch.object(_remove_recovery_store, "_clear_store", _interrupt_cleanup):
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

    assert result.exit_code == 130
    assert not (project_path / "modules" / "auth").exists()
    record = _remove_recovery.load_record(project_path)
    assert record is not None
    assert record.phase == "committed"

    result = _invoke_remove(project_path, monkeypatch)
    assert result.exit_code == 0, result.output
    assert not (project_path / ".quickscale" / "remove-recovery").exists()


def test_malformed_record_field_type_is_refused(tmp_path: Path) -> None:
    """A wrong-typed preimage field is a refusal, not a TypeError."""
    record = {
        "version": "1",
        "id": "a" * 32,
        "module": "auth",
        "phase": "mutating",
        "started_at": "2025-01-01T00:00:00+00:00",
        "project_package": "myproject",
        "publication": None,
        "preimages": [
            {
                "label": "module-dir",
                "path": "modules/auth",
                "kind": ["copy"],
                "existed": True,
                "is_dir": True,
                "digest": "sha256:" + "b" * 64,
            }
        ],
        "outputs": {},
    }
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True)
    (store / "record.yml").write_text(yaml.safe_dump(record))

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.load_record(tmp_path)


def test_duplicate_record_keys_are_refused(tmp_path: Path) -> None:
    """A duplicated phase key cannot silently select the later value."""
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True)
    # The payload is otherwise valid, so only duplicate-key refusal (not a
    # later schema failure) can reject it: silently accepting the duplicate
    # would load the record with the second phase value.
    valid = yaml.safe_dump(_record_payload(), sort_keys=False)
    (store / "record.yml").write_text(valid + "phase: committed\n")

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.load_record(tmp_path)


def test_isolated_refresh_keeps_the_local_wheel_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A supported .quickscale/wheels/ dependency survives the copy."""
    project_path = tmp_path / "myproject"
    wheel_dir = project_path / ".quickscale" / "wheels"
    wheel_dir.mkdir(parents=True)
    wheel = wheel_dir / "quickscale_core-0.90.0-py3-none-any.whl"
    wheel.write_bytes(b"wheel")
    (project_path / "pyproject.toml").write_text(
        '[tool.poetry]\nname = "myproject"\n\n'
        "[tool.poetry.dependencies]\n"
        'quickscale-core = {path = ".quickscale/wheels/'
        'quickscale_core-0.90.0-py3-none-any.whl"}\n'
    )
    (project_path / "poetry.lock").write_text("original-lock\n")
    seen: list[Path] = []

    def _check_wheel(path: Path) -> bool:
        seen.append(path / ".quickscale" / "wheels" / wheel.name)
        assert seen[-1].is_file()
        return True

    monkeypatch.setattr(_module_update_io, "_refresh_update_lockfile", _check_wheel)

    success, payload = _remove_dependency._refresh_poetry_lock(project_path)

    assert success is True
    assert payload is None
    assert len(seen) == 1


def test_missing_copy_preimage_without_an_absence_receipt_refuses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A file the removal never deletes cannot vanish between attempts."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    record = _begin_record(project_path)
    _remove_recovery.set_phase(project_path, record, "mutating")
    (project_path / "myproject" / "settings" / "modules.py").unlink()

    monkeypatch.chdir(project_path)
    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code != 0
    assert "cannot prove it wrote" in result.output
    assert (project_path / ".quickscale" / "remove-recovery" / "record.yml").exists()


def test_rolling_back_absence_without_a_receipt_refuses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rollback never treats an unreceipted deletion as its own."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    record = _begin_record(project_path)
    _remove_recovery.set_phase(project_path, record, "rolling_back")
    (project_path / "myproject" / "settings" / "modules.py").unlink()

    monkeypatch.chdir(project_path)
    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code != 0
    assert "cannot prove it wrote" in result.output


def test_move_restore_resumes_after_the_first_rename(
    tmp_path: Path,
) -> None:
    """The rollback swap records the preimages-staged tree before renaming."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    record = _remove_recovery.move_module_tree(project_path, record, "modules/auth")
    record = _remove_recovery.set_phase(project_path, record, "rolling_back")
    preimage = next(entry for entry in record.preimages if entry.path == "modules/auth")
    live = project_path / "modules" / "auth"
    original_replace = os.replace

    def _fail_at_live(src: object, dst: object) -> None:
        if Path(dst) == live:
            raise OSError("stop before the restore rename")
        original_replace(src, dst)

    os.replace = _fail_at_live
    try:
        with pytest.raises(_remove_recovery.RemovalRecoveryError):
            _remove_recovery_rollback._restore_move(
                project_path, preimage, strict=False, record=record
            )
    finally:
        os.replace = original_replace

    assert not live.exists()
    record = _remove_recovery.load_record(project_path)
    assert record is not None
    _remove_recovery.compensate(project_path, record, strict=True)
    assert (live / "__init__.py").exists()


def test_absolute_internal_symlink_keeps_the_live_referent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A write through an absolute internal link never reaches the live file."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    referent = project_path / ".env.local"
    referent.write_text("LOCAL=1\n")
    (project_path / ".env").unlink()
    (project_path / ".env").symlink_to(referent)
    _patch_lock_refresh(monkeypatch)

    monkeypatch.chdir(project_path)
    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert (project_path / ".env").is_symlink()
    assert os.readlink(project_path / ".env") == str(referent)
    assert referent.read_text() == "LOCAL=1\n"


@pytest.mark.parametrize("link_kind", ["absolute", "relative"])
def test_changed_internal_symlink_referent_is_published(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    link_kind: str,
) -> None:
    """A surviving module's placeholder reaches a linked .env referent."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    notifications = project_path / "modules" / "notifications"
    notifications.mkdir(parents=True)
    (notifications / "__init__.py").write_text("")
    (notifications / "module.yml").write_text(
        (_MODULES_ROOT / "notifications" / "module.yml").read_text()
    )
    for relative, key in (
        (".quickscale/state.yml", "modules"),
        (".quickscale/config.yml", "modules"),
        ("quickscale.yml", "modules"),
    ):
        path = project_path / relative
        document = yaml.safe_load(path.read_text())
        if key == "modules" and relative == ".quickscale/state.yml":
            document["modules"]["notifications"] = {
                "version": "0.88.0",
                "commit_sha": "def456",
                "embedded_at": "2025-01-01T00:00:00",
                "options": {},
            }
        elif relative == ".quickscale/config.yml":
            document["modules"]["notifications"] = {
                "prefix": "modules/notifications",
                "branch": "splits/notifications-module",
                "installed_version": "0.88.0",
                "installed_at": "2025-01-01",
            }
        else:
            document["modules"]["notifications"] = {}
        path.write_text(yaml.safe_dump(document, sort_keys=False))

    referent = project_path / ".env.local"
    referent.write_text("LOCAL=1\n")
    (project_path / ".env").unlink()
    if link_kind == "absolute":
        link_target: Path = referent
    else:
        link_target = Path("..") / project_path.name / ".env.local"
    (project_path / ".env").symlink_to(link_target)
    _patch_lock_refresh(monkeypatch)

    monkeypatch.chdir(project_path)
    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert (project_path / ".env").is_symlink()
    assert os.readlink(project_path / ".env") == str(link_target)
    content = referent.read_text()
    assert "LOCAL=1" in content
    assert "QS_NOTIFICATIONS_WEBHOOK_SECRET" in content


def test_late_linked_preimage_is_restaged_on_resume(tmp_path: Path) -> None:
    """A recorded-but-unstaged referent is staged before the retry classifies."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    local = project_path / ".env.local"
    local.write_text("LOCAL=1\n")
    preimage = _remove_recovery.RemovalPreimage(
        label="linked-test",
        path=".env.local",
        kind="copy",
        existed=True,
        is_dir=False,
        digest=_remove_recovery.digest_path(local),
    )
    record = _remove_recovery_record._save(
        project_path,
        replace(record, preimages=(*record.preimages, preimage)),
    )
    _remove_recovery.set_phase(project_path, record, "mutating")

    outcome = _remove_recovery.resume(project_path, module="auth")

    assert outcome.record is not None
    assert (
        project_path / ".quickscale" / "remove-recovery" / "preimages" / "linked-test"
    ).read_text() == "LOCAL=1\n"


def test_pending_swap_is_classified_before_it_completes(tmp_path: Path) -> None:
    """A refusal preserves both the live and the staged tree."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    live = project_path / "myproject" / "quickscale_managed"
    publication = project_path / ".quickscale" / "remove-recovery" / "publication"
    publication.mkdir(parents=True)
    staged = publication / "swap-staged"
    shutil.copytree(live, staged)
    record = _remove_recovery.set_publication_paths(
        project_path,
        record,
        publication_path="myproject/quickscale_managed",
        staged_directory=staged.relative_to(project_path).as_posix(),
        discarded_directory=(publication / "swap-discarded")
        .relative_to(project_path)
        .as_posix(),
    )
    _remove_recovery.set_phase(project_path, record, "mutating")
    (project_path / ".env").write_text("operator edit\n")

    with pytest.raises(_remove_recovery.RemovalRecoveryError, match="cannot prove"):
        _remove_recovery.resume(project_path, module="auth")

    assert staged.exists()
    assert (live / "__init__.py").exists()


def test_interrupt_during_resume_compensates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pre-commit interrupt during forward recovery rolls the effects back."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    record = _begin_record(project_path)
    _remove_recovery.move_module_tree(project_path, record, "modules/auth")
    monkeypatch.chdir(project_path)

    with patch.object(_remove_recovery, "resume", side_effect=KeyboardInterrupt):
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

    assert result.exit_code == 130
    assert (project_path / "modules" / "auth").exists()
    assert not (project_path / ".quickscale" / "remove-recovery").exists()


def test_interrupt_at_the_under_lock_admission_compensates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An interrupt after the retry classifier still settles the transaction."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    record = _begin_record(project_path)
    _remove_recovery.move_module_tree(project_path, record, "modules/auth")
    original = _remove_plan._enforce_remove_admission
    calls = []

    def _interrupt_under_lock(project: Path, module: str) -> None:
        calls.append(project)
        if len(calls) == 2:
            raise KeyboardInterrupt
        original(project, module)

    monkeypatch.setattr(
        _remove_plan, "_enforce_remove_admission", _interrupt_under_lock
    )
    monkeypatch.chdir(project_path)

    result = CliRunner().invoke(
        remove,
        ["auth", "--force"],
        catch_exceptions=False,
    )

    assert len(calls) == 2
    assert result.exit_code == 130
    assert (project_path / "modules" / "auth").exists()
    assert not (project_path / ".quickscale" / "remove-recovery").exists()


def test_interrupt_preserves_an_unrecorded_retry_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A retry interrupt never restores over bytes the record cannot prove."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    _remove_recovery.move_module_tree(project_path, record, "modules/auth")
    env_path = project_path / ".env"
    env_path.write_text("operator edit\n")
    monkeypatch.chdir(project_path)

    with patch.object(_remove_recovery, "resume", side_effect=KeyboardInterrupt):
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

    assert result.exit_code == 130
    assert env_path.read_text() == "operator edit\n"
    assert (project_path / ".quickscale" / "remove-recovery" / "record.yml").exists()


def test_rolled_back_cleanup_finishes_without_discarded_backups(
    tmp_path: Path,
) -> None:
    """A cleanup interrupt after rollback does not reopen the transaction."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    record = _remove_recovery.compensate(project_path, record, strict=False)
    assert record.phase == "rolled_back"

    # Simulate cleanup that already deleted one stored preimage.
    (project_path / ".quickscale" / "remove-recovery" / "preimages" / "dotenv").unlink()
    current = _remove_recovery.load_record(project_path)
    assert current is not None
    _remove_recovery.finish_rolled_back(project_path, current)

    assert not (project_path / ".quickscale" / "remove-recovery").exists()


def test_linked_poetry_lock_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A linked lock destination is refused before Poetry can write live."""
    project_path = tmp_path / "myproject"
    project_path.mkdir()
    (project_path / "pyproject.toml").write_text('[tool.poetry]\nname = "myproject"\n')
    target = tmp_path / "target.lock"
    (project_path / "poetry.lock").symlink_to(target)
    called: list[Path] = []
    monkeypatch.setattr(
        _module_update_io,
        "_refresh_update_lockfile",
        lambda path: called.append(path) or True,
    )

    success, payload = _remove_dependency._refresh_poetry_lock(project_path)

    assert success is False
    assert payload is None
    assert called == []
    assert (project_path / "poetry.lock").is_symlink()
    assert not target.exists()


def test_interrupt_never_settles_another_modules_record(
    tmp_path: Path,
) -> None:
    """The interrupt path leaves a record that names a different module."""
    from quickscale_cli.commands.remove_command import _handle_recovery_interrupt

    project_path = tmp_path / "myproject"
    _write_project(project_path)
    (project_path / "modules" / "blog").mkdir()
    (project_path / "modules" / "blog" / "__init__.py").write_text("")
    record = _begin_record(project_path, module="blog")
    _remove_recovery.move_module_tree(project_path, record, "modules/blog")

    _handle_recovery_interrupt(project_path, None, "auth")

    assert (project_path / ".quickscale" / "remove-recovery" / "record.yml").exists()
    assert not (project_path / "modules" / "blog").exists()


def test_untouched_link_to_an_omitted_path_does_not_block(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A root link to build output stays untouched and the removal succeeds."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    (project_path / "static").mkdir()
    (project_path / "static" / "app.css").write_text("body {}\n")
    (project_path / "public-assets").symlink_to("static")
    _patch_lock_refresh(monkeypatch)
    monkeypatch.chdir(project_path)

    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert (project_path / "public-assets").is_symlink()
    assert os.readlink(project_path / "public-assets") == "static"


@pytest.mark.parametrize(
    "negation",
    [
        "!.quickscale/remove-recovery/",
        "!.quickscale/remove-recovery/preimages/dotenv",
        "!*",
        "!.quickscal[e]/remove-recover[y]/preimages/dotenv",
    ],
)
def test_dockerignore_negation_after_the_rule_refuses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    negation: str,
) -> None:
    """A later Docker negation cannot re-include the preimage store."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    (project_path / ".dockerignore").write_text(
        f".quickscale/remove-recovery/\n{negation}\n"
    )
    monkeypatch.chdir(project_path)

    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code != 0
    assert "re-includes" in result.output
    assert not (project_path / ".quickscale" / "remove-recovery").exists()


def test_state_stage_debris_is_cleaned_on_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A killed state publication leaves its stage for the next removal."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    stage = project_path / ".quickscale" / ".state.yml.deadbeefdeadbeef.tmp"
    stage.write_text("partial")
    monkeypatch.chdir(project_path)

    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert not stage.exists()


def test_pending_swap_refuses_an_edited_live_tree(tmp_path: Path) -> None:
    """A live directory edited between attempts is never moved or deleted."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    live = project_path / "myproject" / "quickscale_managed"
    publication = project_path / ".quickscale" / "remove-recovery" / "publication"
    publication.mkdir(parents=True)
    staged = publication / "swap-staged"
    shutil.copytree(live, staged)
    record = _remove_recovery.set_publication_paths(
        project_path,
        record,
        publication_path="myproject/quickscale_managed",
        staged_directory=staged.relative_to(project_path).as_posix(),
        discarded_directory=(publication / "swap-discarded")
        .relative_to(project_path)
        .as_posix(),
    )
    (live / "operator.txt").write_text("edit\n")

    with pytest.raises(_remove_recovery.RemovalRecoveryError, match="unrecorded"):
        _remove_recovery.complete_pending_publication(project_path, record)

    assert (live / "operator.txt").read_text() == "edit\n"
    assert staged.exists()


def test_directory_rollback_swap_resumes_from_the_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A restore swap recorded before interruption completes on retry."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    record = _begin_record(project_path)
    live = project_path / "myproject" / "quickscale_managed"
    publication = project_path / ".quickscale" / "remove-recovery" / "publication"
    publication.mkdir(parents=True)
    staged = publication / "restore-staged"
    shutil.copytree(live, staged)
    record = _remove_recovery.record_output(
        project_path,
        record,
        "myproject/quickscale_managed",
        _remove_recovery.digest_path(staged),
    )
    record = _remove_recovery.set_publication_paths(
        project_path,
        record,
        publication_path="myproject/quickscale_managed",
        staged_directory=staged.relative_to(project_path).as_posix(),
        discarded_directory=(publication / "restore-discarded")
        .relative_to(project_path)
        .as_posix(),
    )
    record = _remove_recovery.set_phase(project_path, record, "rolling_back")

    record = _remove_recovery.compensate(project_path, record, strict=True)

    expected = _remove_recovery.digest_path(
        project_path / "myproject" / "quickscale_managed"
    )
    assert expected == next(
        preimage.digest
        for preimage in record.preimages
        if preimage.path == "myproject/quickscale_managed"
    )


def test_orphaned_committed_store_is_reclaimed_on_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A store whose record is gone is cleanup debris, not a wedge."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    monkeypatch.chdir(project_path)
    first = _invoke_remove(project_path, monkeypatch)
    assert first.exit_code == 0, first.output

    store = project_path / ".quickscale" / "remove-recovery"
    store.mkdir()
    (store / "preimages").mkdir()

    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert not store.exists()


def test_publication_temp_lives_under_the_recovery_store(
    tmp_path: Path,
) -> None:
    """A killed file publication leaves debris in the store, never beside it."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    source = project_path / "myproject" / "settings" / "modules.py"
    live_parent = project_path / "myproject" / "settings"
    original_replace = os.replace
    calls = []

    def _fail_replace(src: object, dst: object) -> None:
        calls.append((src, dst))
        if Path(dst) == source:
            raise OSError("boom")
        original_replace(src, dst)

    os.replace = _fail_replace
    try:
        with pytest.raises(OSError):
            _remove_recovery.publish_file(
                project_path,
                record,
                "myproject/settings/modules.py",
                source,
            )
    finally:
        os.replace = original_replace

    publication = project_path / ".quickscale" / "remove-recovery" / "publication"
    assert any(Path(src).is_relative_to(publication) for src, _dst in calls)
    assert not list(live_parent.glob(".*.tmp"))


def test_symlinked_dotenv_stays_a_symlink(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The recovery copy preserves link targets instead of dereferencing them."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    (project_path / ".env").unlink()
    (project_path / ".env.local").write_text("LOCAL=1\n")
    (project_path / ".env").symlink_to(".env.local")
    _patch_lock_refresh(monkeypatch)

    monkeypatch.chdir(project_path)
    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert (project_path / ".env").is_symlink()
    assert os.readlink(project_path / ".env") == ".env.local"


def test_unhashable_record_key_is_refused(tmp_path: Path) -> None:
    """A sequence-valued YAML mapping key follows the malformed refusal."""
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True)
    (store / "record.yml").write_text("? [phase]\n: committed\n")

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.load_record(tmp_path)


def test_ambiguous_edit_refuses_without_restore(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Operator bytes in a recorded path refuse; the module tree is not restored."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    record = _begin_record(project_path)
    _remove_recovery.move_module_tree(project_path, record, "modules/auth")
    edited_path = project_path / "myproject" / "settings" / "modules.py"
    edited_path.write_text("operator edit\n")

    monkeypatch.chdir(project_path)
    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code != 0
    assert "cannot prove it wrote" in result.output
    assert edited_path.read_text() == "operator edit\n"
    assert not (project_path / "modules" / "auth").exists()
    assert (project_path / ".quickscale" / "remove-recovery" / "record.yml").exists()


def test_committed_record_cleans_without_a_second_removal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A committed record retries only the store cleanup."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    _remove_recovery.set_phase(project_path, record, "committed", publication="cleanup")

    monkeypatch.chdir(project_path)
    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert not (project_path / ".quickscale" / "remove-recovery").exists()


def test_rolling_back_record_compensates_then_removes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A recorded rollback restores the preimages before the fresh removal."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    record = _begin_record(project_path)
    settings_path = project_path / "myproject" / "settings" / "modules.py"
    settings_path.write_text("BROKEN\n")
    record = _remove_recovery.record_output(
        project_path,
        record,
        "myproject/settings/modules.py",
        _remove_recovery.digest_path(settings_path),
    )
    _remove_recovery.set_phase(project_path, record, "rolling_back")

    monkeypatch.chdir(project_path)
    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert not (project_path / "modules" / "auth").exists()
    assert not (project_path / ".quickscale" / "remove-recovery").exists()
    state = yaml.safe_load((project_path / ".quickscale" / "state.yml").read_text())
    assert "auth" not in state.get("modules", {})


# ---------------------------------------------------------------------------
# Store refusals and the ignore rules
# ---------------------------------------------------------------------------


def test_missing_dockerignore_refuses_before_staging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No preimage is staged where a Docker build could capture it."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    (project_path / ".dockerignore").unlink()
    original = _snapshot(project_path)

    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code != 0
    assert "Add the line" in result.output
    assert _snapshot(project_path) == original
    assert not (project_path / ".quickscale" / "remove-recovery").exists()


def test_wrong_dockerignore_rule_refuses_before_staging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A blanket ``.quickscale/`` line is not the store's exclusion."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    (project_path / ".dockerignore").write_text(".quickscale/\n")

    result = _invoke_remove(project_path, monkeypatch)

    assert result.exit_code != 0
    assert "Add the line" in result.output
    assert not (project_path / ".quickscale" / "remove-recovery").exists()


def test_store_is_ignored_by_git_and_docker(tmp_path: Path) -> None:
    """The store's own ignore file and the root rule keep preimages out."""
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _begin_record(project_path)
    subprocess.run(["git", "init", "-q"], cwd=project_path, check=True)

    ignored = subprocess.run(
        [
            "git",
            "check-ignore",
            "-q",
            ".quickscale/remove-recovery/record.yml",
        ],
        cwd=project_path,
        check=False,
    )

    assert ignored.returncode == 0
    assert (
        project_path / ".quickscale" / "remove-recovery" / ".gitignore"
    ).read_text() == "*\n"
    assert _RULE.strip() in (project_path / ".dockerignore").read_text()


@pytest.mark.parametrize(
    "content",
    [
        "version: '1'\n",
        "version: '1'\nid: not-a-transaction\n",
        "version: '1'\nid: " + "a" * 32 + "\nmodule: auth\nphase: done\n",
        "version: '1'\nunknown: true\n",
    ],
)
def test_malformed_record_is_refused(tmp_path: Path, content: str) -> None:
    """A record outside the closed schema is a refusal, not an absent record."""
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True)
    (store / "record.yml").write_text(content)

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.load_record(tmp_path)


def test_fifo_record_is_refused(tmp_path: Path) -> None:
    """A FIFO record cannot block the loader or pass as a record."""
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True)
    os.mkfifo(store / "record.yml")

    with pytest.raises(
        _remove_recovery.RemovalRecoveryError, match="not a regular file"
    ):
        _remove_recovery.load_record(tmp_path)


def test_symlink_record_is_refused(tmp_path: Path) -> None:
    """A record that is a symlink is refused before it is followed."""
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True)
    target = tmp_path / "elsewhere.yml"
    target.write_text("version: '1'\n")
    (store / "record.yml").symlink_to(target)

    with pytest.raises(
        _remove_recovery.RemovalRecoveryError, match="not a regular file"
    ):
        _remove_recovery.load_record(tmp_path)


def test_store_path_traversal_is_refused(tmp_path: Path) -> None:
    """A record cannot name a path outside the project."""
    record = {
        "version": "1",
        "id": "a" * 32,
        "module": "auth",
        "phase": "mutating",
        "started_at": "2025-01-01T00:00:00+00:00",
        "project_package": "myproject",
        "publication": None,
        "preimages": [
            {
                "label": "module-dir",
                "path": "modules/auth",
                "kind": "move",
                "existed": True,
                "is_dir": True,
                "digest": "sha256:" + "b" * 64,
            },
            {
                "label": "escape",
                "path": "../outside",
                "kind": "copy",
                "existed": False,
                "is_dir": False,
                "digest": "absent",
            },
        ],
        "outputs": {},
    }
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True)
    (store / "record.yml").write_text(yaml.safe_dump(record))

    with pytest.raises(_remove_recovery.RemovalRecoveryError, match="unsafe path"):
        _remove_recovery.load_record(tmp_path)


# ---------------------------------------------------------------------------
# The store is recognised by the apply and update bookkeeping
# ---------------------------------------------------------------------------


def test_publishable_empty_target_accepts_the_store(tmp_path: Path) -> None:
    """An apply retry must not treat the store as a foreign entry."""
    state_dir = tmp_path / ".quickscale"
    (state_dir / "remove-recovery").mkdir(parents=True)
    (state_dir / "state.lock").write_text("")

    assert _generation_target._target_is_publishable_empty(tmp_path) is True


def test_apply_backup_preserves_the_store(tmp_path: Path) -> None:
    """The store stays live while apply backs up every other entry."""
    output_path = tmp_path / "project"
    store = output_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True)
    (store / "record.yml").write_text("record\n")
    (output_path / "manage.py").write_text("# manage\n")
    backup_dir = tmp_path / "backup"
    backup_dir.mkdir()

    _generation_files._backup_project_items(output_path, backup_dir, frozenset())

    assert (store / "record.yml").read_text() == "record\n"
    assert not (backup_dir / ".quickscale" / "remove-recovery").exists()
    assert (backup_dir / "manage.py").exists()


def test_update_resume_treats_the_store_as_quick_scale_owned() -> None:
    """Nested store paths are not operator work for an update resume."""
    assert _module_update_helpers._is_removal_store_path(
        ".quickscale/remove-recovery/record.yml"
    )
    assert _module_update_helpers._is_removal_store_path(".quickscale/remove-recovery")
    assert not _module_update_helpers._is_removal_store_path(
        ".quickscale/remove-recovery-notes.txt"
    )


# ---------------------------------------------------------------------------
# Schema, store and publication refusals (coverage of the recovery boundaries)
# ---------------------------------------------------------------------------

_VALID_DIGEST = "sha256:" + "b" * 64
_VALID_OUTPUT = "sha256:" + "c" * 64


def _record_payload() -> dict[str, object]:
    return {
        "version": "1",
        "id": "a" * 32,
        "module": "auth",
        "phase": "mutating",
        "started_at": "2025-01-01T00:00:00+00:00",
        "project_package": "myproject",
        "publication": None,
        "publication_path": None,
        "staged_directory": None,
        "discarded_directory": None,
        "preimages": [
            {
                "label": "module-dir",
                "path": "modules/auth",
                "kind": "move",
                "existed": True,
                "is_dir": True,
                "digest": _VALID_DIGEST,
            },
            {
                "label": "dotenv",
                "path": ".env",
                "kind": "copy",
                "existed": False,
                "is_dir": False,
                "digest": "absent",
            },
        ],
        "outputs": {},
    }


def _write_payload(project_path: Path, payload: dict[str, object]) -> None:
    store = project_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True, exist_ok=True)
    (store / "record.yml").write_text(yaml.safe_dump(payload))


def _set_preimage_unknown(payload: dict[str, object]) -> None:
    payload["preimages"][0]["unknown"] = True  # type: ignore[index]


def _set_duplicate_label(payload: dict[str, object]) -> None:
    payload["preimages"].append(dict(payload["preimages"][1]))  # type: ignore[index]


def _set_duplicate_path(payload: dict[str, object]) -> None:
    duplicate = dict(payload["preimages"][1])  # type: ignore[index]
    duplicate["label"] = "dotenv-2"
    payload["preimages"].append(duplicate)  # type: ignore[index]


def _set_bad_kind(payload: dict[str, object]) -> None:
    payload["preimages"][1]["kind"] = ["copy"]  # type: ignore[index]


def _set_bad_digest(payload: dict[str, object]) -> None:
    payload["preimages"][1]["digest"] = "sha256:zz"  # type: ignore[index]


def _set_absent_with_digest(payload: dict[str, object]) -> None:
    payload["preimages"][1]["digest"] = _VALID_DIGEST  # type: ignore[index]


def _set_move_outside_modules(payload: dict[str, object]) -> None:
    payload["preimages"][0]["path"] = "myproject/auth"  # type: ignore[index]


def _set_move_not_dir(payload: dict[str, object]) -> None:
    payload["preimages"][0]["is_dir"] = False  # type: ignore[index]


def _set_output_unknown_path(payload: dict[str, object]) -> None:
    payload["outputs"] = {"other.txt": [_VALID_OUTPUT]}


def _set_output_no_digest(payload: dict[str, object]) -> None:
    payload["outputs"] = {".env": []}


def _set_output_bad_digest(payload: dict[str, object]) -> None:
    payload["outputs"] = {".env": ["bogus"]}


def _set_incomplete_publication(payload: dict[str, object]) -> None:
    payload["publication_path"] = "modules/auth"


def _set_publication_outside_store(payload: dict[str, object]) -> None:
    payload["publication_path"] = "modules/auth"
    payload["staged_directory"] = ".quickscale/other/staged"
    payload["discarded_directory"] = ".quickscale/remove-recovery/publication/x"


def _set_publication_not_preimage(payload: dict[str, object]) -> None:
    payload["publication_path"] = "other.txt"
    payload["staged_directory"] = ".quickscale/remove-recovery/publication/staged"
    payload["discarded_directory"] = ".quickscale/remove-recovery/publication/old"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda payload: payload.update(version="2"),
        lambda payload: payload.update(id="bad"),
        lambda payload: payload.update(module="bad name"),
        lambda payload: payload.update(phase="done"),
        lambda payload: payload.update(started_at=""),
        lambda payload: payload.update(project_package="1bad"),
        lambda payload: payload.update(publication="bogus"),
        lambda payload: payload.update(preimages=[]),
        lambda payload: payload["preimages"].append("x"),
        _set_preimage_unknown,
        lambda payload: payload["preimages"][0].update(label="Bad_Label"),
        _set_duplicate_label,
        _set_duplicate_path,
        lambda payload: payload["preimages"][0].update(path="../outside"),
        _set_bad_kind,
        lambda payload: payload["preimages"][1].update(existed="yes"),
        _set_bad_digest,
        _set_absent_with_digest,
        _set_move_outside_modules,
        _set_move_not_dir,
        lambda payload: payload.update(outputs=[]),
        _set_output_unknown_path,
        _set_output_no_digest,
        _set_output_bad_digest,
        _set_incomplete_publication,
        _set_publication_outside_store,
        _set_publication_not_preimage,
    ],
)
def test_record_schema_refusals(tmp_path: Path, mutate) -> None:
    payload = _record_payload()
    mutate(payload)
    _write_payload(tmp_path, payload)

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.load_record(tmp_path)


def test_record_store_must_be_a_directory(tmp_path: Path) -> None:
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.parent.mkdir(parents=True)
    store.write_text("not a directory\n")

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.load_record(tmp_path)


def test_record_store_must_not_be_a_symlink(tmp_path: Path) -> None:
    target = tmp_path / "elsewhere"
    target.mkdir()
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.parent.mkdir(parents=True)
    store.symlink_to(target)

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.load_record(tmp_path)


def test_record_file_must_not_be_a_directory(tmp_path: Path) -> None:
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True)
    (store / "record.yml").mkdir()

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.load_record(tmp_path)


def test_record_write_failure_cleans_its_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    original = os.replace

    def _fail(src: object, dst: object) -> None:
        if Path(dst).name == "record.yml":
            raise OSError("boom")
        original(src, dst)

    monkeypatch.setattr(os, "replace", _fail)
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.set_phase(project_path, record, "finishing")

    assert not (
        project_path / ".quickscale" / "remove-recovery" / "record.yml.tmp"
    ).exists()


def test_digest_refuses_a_special_file(tmp_path: Path) -> None:
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.digest_path(fifo)


def test_tree_digest_refuses_a_special_child(tmp_path: Path) -> None:
    directory = tmp_path / "tree"
    directory.mkdir()
    os.mkfifo(directory / "fifo")

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.digest_path(directory)


def test_store_preparation_refuses_unexpected_debris(tmp_path: Path) -> None:
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True)
    (store / "unexpected").write_text("x")

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.begin(
            tmp_path,
            module="auth",
            project_package="myproject",
            targets=[],
        )


def test_begin_refuses_an_existing_record(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _begin_record(project_path)

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _begin_record(project_path)


def test_begin_refuses_a_bad_module_or_package(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.begin(
            project_path, module="bad name", project_package="myproject", targets=[]
        )
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.begin(
            project_path, module="auth", project_package="1bad", targets=[]
        )
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.begin(
            project_path,
            module="auth",
            project_package="myproject",
            targets=[("x", ".env", "bogus")],
        )


def test_dockerignore_directory_is_refused(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    (project_path / ".dockerignore").unlink()
    (project_path / ".dockerignore").mkdir()

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.begin(
            project_path, module="auth", project_package="myproject", targets=[]
        )


def test_staging_copy_failure_and_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    original = _remove_recovery_store._copy_preimage

    def _raise(source: Path, destination: Path) -> None:
        raise OSError("boom")

    monkeypatch.setattr(_remove_recovery_store, "_copy_preimage", _raise)
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _begin_record(project_path)

    monkeypatch.setattr(
        _remove_recovery_store,
        "_copy_preimage",
        lambda source, destination: Path(destination).write_bytes(b"wrong"),
    )
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _begin_record(project_path)
    monkeypatch.setattr(_remove_recovery_store, "_copy_preimage", original)


def test_publish_directory_replace_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    source = project_path / "myproject" / "quickscale_managed"
    original = os.replace

    def _fail(src: object, dst: object) -> None:
        if Path(dst) == project_path / "myproject" / "quickscale_managed":
            raise OSError("boom")
        original(src, dst)

    monkeypatch.setattr(os, "replace", _fail)
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.publish_directory(
            project_path, record, "myproject/quickscale_managed", source
        )


def test_publish_absent_removes_a_directory(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)

    record = _remove_recovery.publish_absent(
        project_path, record, "myproject/quickscale_managed"
    )

    assert not (project_path / "myproject" / "quickscale_managed").exists()
    assert record.outputs["myproject/quickscale_managed"] == ("absent",)


def test_complete_publication_refusals(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    publication = project_path / ".quickscale" / "remove-recovery" / "publication"
    publication.mkdir()

    incomplete = replace(record, publication_path="myproject/quickscale_managed")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.complete_pending_publication(project_path, incomplete)

    staged = publication / "staged"
    staged.mkdir()
    (staged / "file").write_text("x")
    lost = replace(
        record,
        publication_path="myproject/quickscale_managed",
        staged_directory=staged.relative_to(project_path).as_posix(),
        discarded_directory=(publication / "old").relative_to(project_path).as_posix(),
    )
    (publication / "old").mkdir()
    (project_path / "myproject" / "quickscale_managed" / "operator.txt").write_text("x")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.complete_pending_publication(project_path, lost)

    (project_path / "myproject" / "quickscale_managed" / "operator.txt").unlink()
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.complete_pending_publication(project_path, lost)


def test_add_preimage_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    (project_path / ".env.local").write_text("x")

    def _raise(source: Path, destination: Path) -> None:
        raise OSError("boom")

    monkeypatch.setattr(_remove_recovery_store, "_copy_preimage", _raise)
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.add_preimage(project_path, record, ".env.local")

    monkeypatch.setattr(
        _remove_recovery_store,
        "_copy_preimage",
        lambda source, destination: Path(destination).write_bytes(b"wrong"),
    )
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.add_preimage(project_path, record, ".env.local")


def test_move_module_tree_refusals(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    non_move = next(p for p in record.preimages if p.path == ".env")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.move_module_tree(project_path, record, ".env")
    assert non_move.path == ".env"

    (project_path / "modules" / "auth" / "extra.txt").write_text("changed")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.move_module_tree(project_path, record, "modules/auth")


def test_restore_refusals(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    preimage = next(p for p in record.preimages if p.path == ".env")
    _remove_recovery_store._remove_owned_entry(
        project_path / ".quickscale" / "remove-recovery" / "preimages" / preimage.label
    )
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery_rollback._restore_copy(project_path, preimage, record)

    move = next(p for p in record.preimages if p.path == "modules/auth")
    (project_path / "modules" / "auth" / "operator.txt").write_text("edit")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery_rollback._restore_move(
            project_path, move, strict=True, record=record
        )


def test_finish_rolled_back_refusals(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.finish_rolled_back(project_path, record)

    rolled = replace(record, phase="rolled_back")
    (project_path / "myproject" / "settings" / "modules.py").write_text("changed")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.finish_rolled_back(project_path, rolled)


def test_clear_store_failure_and_reclaim(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)

    def _raise(path: Path) -> None:
        raise _remove_recovery.RemovalRecoveryError("boom")

    monkeypatch.setattr(_remove_recovery_store, "_remove_owned_entry", _raise)
    with pytest.raises(_remove_recovery.RemovalCleanupError):
        _remove_recovery.clear_committed(
            project_path,
            replace(record, phase="committed"),
        )

    assert _remove_recovery.reclaim_orphaned_store(project_path) is False
    empty = tmp_path / "empty"
    empty.mkdir()
    assert _remove_recovery.reclaim_orphaned_store(empty) is False


def test_resume_cleanup_error_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    record = _remove_recovery.set_phase(
        project_path, record, "committed", publication="cleanup"
    )

    def _raise(path: Path) -> None:
        raise _remove_recovery.RemovalCleanupError("boom")

    monkeypatch.setattr(_remove_recovery_store, "_clear_store", _raise)
    outcome = _remove_recovery.resume(project_path, module="auth")

    assert outcome.completed is True
    assert outcome.cleanup_error == "boom"


def test_resume_finishing_and_different_module(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    _remove_recovery.set_phase(project_path, record, "finishing")

    outcome = _remove_recovery.resume(project_path, module="auth")

    assert outcome.completed is True
    assert not (project_path / ".quickscale" / "remove-recovery").exists()

    other_root = tmp_path / "other"
    other_root.mkdir()
    other = other_root / "myproject"
    _write_project(other)
    other_record = _begin_record(other)
    assert other_record.phase == "mutating"
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.resume(other, module="blog")


def test_publication_and_output_argument_refusals(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.set_publication(project_path, record, "bogus")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.record_output(project_path, record, ".env", "bogus")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.record_output(project_path, record, "other.txt", "absent")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery_record._preimage_for(record, "other.txt")


def test_precompute_copy_and_external_target_refusals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)

    def _raise(*_args: object, **_kwargs: object) -> None:
        raise shutil.Error("boom")

    monkeypatch.setattr(shutil, "copytree", _raise)
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.precompute_and_publish(
            project_path,
            record,
            [("dotenv", ".env", "copy")],
            apply=lambda _copy: None,
        )
    monkeypatch.undo()

    (project_path / ".env").unlink()
    (project_path / ".env").symlink_to("/etc/hostname")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.precompute_and_publish(
            project_path,
            record,
            [("dotenv", ".env", "copy")],
            apply=lambda _copy: None,
        )


def test_relocate_leaves_an_external_link(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    (project_path / ".env").unlink()
    (project_path / ".env").symlink_to("/etc/hostname")
    copy = tmp_path / "copy"
    shutil.copytree(project_path, copy, symlinks=True)

    _remove_recovery.relocate_internal_symlinks(copy, project_path)

    assert os.readlink(copy / ".env") == "/etc/hostname"


def test_verify_preimages_unchanged_refusal(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    _remove_recovery.set_phase(project_path, record, "prepared")
    (project_path / ".env").write_text("changed")

    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.resume(project_path, module="auth")


def test_digest_path_read_and_inspect_errors(tmp_path: Path) -> None:
    unreadable = tmp_path / "unreadable"
    unreadable.write_text("x")
    unreadable.chmod(0)
    try:
        with pytest.raises(_remove_recovery.RemovalRecoveryError):
            _remove_recovery.digest_path(unreadable)
    finally:
        unreadable.chmod(0o600)

    blocked = tmp_path / "blocked"
    blocked.mkdir()
    (blocked / "file").write_text("x")
    blocked.chmod(0)
    try:
        with pytest.raises(_remove_recovery.RemovalRecoveryError):
            _remove_recovery.digest_path(blocked / "file")
    finally:
        blocked.chmod(0o700)


def test_record_read_refusals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True)
    record = store / "record.yml"
    record.write_bytes(b"\xff\xfe")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.load_record(tmp_path)

    record.write_text("version: '1'\n")
    original = os.open

    def _fail(path: object, *_args: object, **_kwargs: object) -> int:
        if Path(path) == record:
            raise OSError("boom")
        return original(path, *_args, **_kwargs)

    monkeypatch.setattr(os, "open", _fail)
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.load_record(tmp_path)


def test_record_lstat_refusals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True)
    (store / "record.yml").write_text("version: '1'\n")
    original = os.lstat

    def _fail_store(path: object) -> object:
        if Path(path) == store:
            raise PermissionError("boom")
        return original(path)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "lstat", _fail_store)
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.load_record(tmp_path)

    def _fail_record(path: object) -> object:
        if Path(path) == store / "record.yml":
            raise PermissionError("boom")
        return original(path)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "lstat", _fail_record)
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.load_record(tmp_path)


def test_record_write_open_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    original = os.open

    def _fail(path: object, flags: int, *args: object, **kwargs: object) -> int:
        if Path(path).name == "record.yml.tmp":
            raise OSError("boom")
        return original(path, flags, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "open", _fail)
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.begin(
            project_path,
            module="auth",
            project_package="myproject",
            targets=[("dotenv", ".env", "copy")],
        )


def test_remove_owned_entry_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    file_path = tmp_path / "file"
    file_path.write_text("x")
    original_unlink = Path.unlink

    def _fail_unlink(self: Path, *_args: object, **_kwargs: object) -> None:
        raise PermissionError("boom")

    monkeypatch.setattr(Path, "unlink", _fail_unlink)
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery_store._remove_owned_entry(file_path)
    monkeypatch.setattr(Path, "unlink", original_unlink)

    directory = tmp_path / "directory"
    directory.mkdir()
    original_rmtree = shutil.rmtree
    monkeypatch.setattr(
        shutil,
        "rmtree",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(PermissionError("boom")),
    )
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery_store._remove_owned_entry(directory)
    monkeypatch.setattr(shutil, "rmtree", original_rmtree)


def test_state_stage_debris_refusals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / ".state.yml.deadbeefdeadbeef.tmp").mkdir()
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.clean_state_stage_debris(tmp_path)
    (state_dir / ".state.yml.deadbeefdeadbeef.tmp").rmdir()

    stage = state_dir / ".state.yml.feedfacefeedface.tmp"
    stage.write_text("x")
    original_unlink = Path.unlink
    monkeypatch.setattr(
        Path,
        "unlink",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(PermissionError("boom")),
    )
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.clean_state_stage_debris(tmp_path)
    monkeypatch.setattr(Path, "unlink", original_unlink)


def test_abandoned_store_inspection_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True)
    monkeypatch.setattr(
        Path,
        "iterdir",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(PermissionError("boom")),
    )
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery_store._abandoned_store_entries(store)


def test_prepare_store_refusals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.parent.mkdir(parents=True)
    store.write_text("x")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery_store._prepare_store(tmp_path)
    store.unlink()
    target = tmp_path / "target"
    target.mkdir()
    store.symlink_to(target)
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery_store._prepare_store(tmp_path)
    store.unlink()
    store.mkdir()
    (store / "record.yml").write_text("x")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery_store._prepare_store(tmp_path)


def test_prepare_store_creation_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_mkdir = Path.mkdir
    monkeypatch.setattr(
        Path,
        "mkdir",
        lambda self, *args, **kwargs: (_ for _ in ()).throw(PermissionError("boom")),
    )
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery_store._prepare_store(tmp_path)
    monkeypatch.setattr(Path, "mkdir", original_mkdir)
    original_open = os.open

    def _fail(path: object, flags: int, *args: object, **kwargs: object) -> int:
        if Path(path).name == ".gitignore":
            raise OSError("boom")
        return original_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "open", _fail)
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery_store._prepare_store(tmp_path)


def test_complete_publication_expected_absent_and_mismatch(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    publication = project_path / ".quickscale" / "remove-recovery" / "publication"
    publication.mkdir()
    staged = publication / "staged"
    staged.mkdir()
    discarded = publication / "old"
    base = replace(
        record,
        publication_path="myproject/quickscale_managed",
        staged_directory=staged.relative_to(project_path).as_posix(),
        discarded_directory=discarded.relative_to(project_path).as_posix(),
    )
    absent = _remove_recovery.record_output(
        project_path, base, "myproject/quickscale_managed", "absent"
    )
    (project_path / "myproject" / "quickscale_managed").rename(
        project_path / "managed-aside"
    )
    staged.rmdir()
    result = _remove_recovery.complete_pending_publication(project_path, absent)
    assert result.publication_path is None
    os.replace(
        project_path / "managed-aside",
        project_path / "myproject" / "quickscale_managed",
    )


def test_additional_guard_branches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    assert _remove_recovery.add_preimage(project_path, record, ".env") is record


def test_move_module_tree_late_failures(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    module_preimage = next(
        preimage for preimage in record.preimages if preimage.path == "modules/auth"
    )
    _remove_recovery_store._remove_owned_entry(project_path / "modules" / "auth")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.move_module_tree(project_path, record, "modules/auth")

    staged = (
        project_path
        / ".quickscale"
        / "remove-recovery"
        / "preimages"
        / module_preimage.label
    )
    staged.mkdir(parents=True)
    (staged / "wrong").write_text("x")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.move_module_tree(project_path, record, "modules/auth")


def test_restore_move_leftover_and_compensate_refusals(tmp_path: Path) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    move = next(
        preimage for preimage in record.preimages if preimage.path == "modules/auth"
    )
    staged = project_path / ".quickscale" / "remove-recovery" / "preimages" / move.label
    shutil.copytree(project_path / "modules" / "auth", staged)
    (staged / "extra.txt").write_text("x")
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery_rollback._restore_move(
            project_path, move, strict=False, record=record
        )

    _remove_recovery_store._remove_owned_entry(staged)
    assert (
        _remove_recovery_rollback._restore_move(
            project_path, move, strict=False, record=record
        )
        is record
    )

    missing = replace(
        record,
        phase="rolling_back",
    )
    _remove_recovery_store._remove_owned_entry(
        project_path / ".quickscale" / "remove-recovery" / "preimages" / "dotenv"
    )
    with pytest.raises(_remove_recovery.RemovalRecoveryError):
        _remove_recovery.compensate(project_path, missing, strict=True)


def _plan(project_path: Path):
    return _remove_command_module._build_removal_plan(
        project_path, "auth", StateManager(project_path)
    )


def test_handle_recovery_interrupt_branches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)

    monkeypatch.setattr(
        _remove_recovery_record,
        "load_record",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            _remove_recovery.RemovalRecoveryError("boom")
        ),
    )
    _remove_command_module._handle_recovery_interrupt(project_path, None, "auth")
    monkeypatch.undo()

    _remove_recovery.set_phase(project_path, record, "prepared")
    monkeypatch.setattr(
        _remove_recovery_store,
        "discard_prepared",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            _remove_recovery.RemovalRecoveryError("boom")
        ),
    )
    _remove_command_module._handle_recovery_interrupt(project_path, None, "auth")
    monkeypatch.undo()

    _remove_recovery.set_phase(project_path, record, "committed")
    assert (
        _remove_command_module._handle_recovery_interrupt(project_path, None, "auth")
        is None
    )

    _remove_recovery.set_phase(project_path, record, "rolled_back")
    monkeypatch.setattr(
        _remove_recovery_rollback,
        "finish_rolled_back",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            _remove_recovery.RemovalRecoveryError("boom")
        ),
    )
    _remove_command_module._handle_recovery_interrupt(project_path, None, "auth")
    monkeypatch.undo()

    _remove_recovery.set_phase(project_path, record, "mutating")
    monkeypatch.setattr(
        _remove_recovery_rollback,
        "ambiguous_paths",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            _remove_recovery.RemovalRecoveryError("boom")
        ),
    )
    _remove_command_module._handle_recovery_interrupt(project_path, None, "auth")
    monkeypatch.undo()

    monkeypatch.setattr(
        _remove_command_module,
        "_compensate_after_failure",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            _remove_recovery.RemovalRecoveryError("boom")
        ),
    )
    _remove_command_module._handle_recovery_interrupt(project_path, None, "auth")


def test_owner_loader_refusal_refuses_admission_and_stops_interrupt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An owner-injected record-read refusal stops admission and interrupt handling."""
    from quickscale_cli.commands import _operation_admission

    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _begin_record(project_path)
    record_path = project_path / ".quickscale" / "remove-recovery" / "record.yml"
    record_bytes = record_path.read_bytes()
    snapshot = _snapshot(project_path)
    downstream: list[str] = []

    def _refuse_load(*_args: object) -> None:
        raise _remove_recovery.RemovalRecoveryError("boom")

    monkeypatch.setattr(_remove_recovery_record, "load_record", _refuse_load)
    with pytest.raises(click.exceptions.ClickException, match="could not be read"):
        _operation_admission.enforce_project_admission(
            project_path, operation="remove", module="auth"
        )

    monkeypatch.setattr(
        _remove_recovery_rollback,
        "ambiguous_paths",
        lambda *_args, **_kwargs: downstream.append("classified"),
    )
    monkeypatch.setattr(
        _remove_command_module,
        "_compensate_after_failure",
        lambda *_args, **_kwargs: downstream.append("compensated"),
    )
    _remove_command_module._handle_recovery_interrupt(project_path, None, "auth")

    assert "could not be read" in capsys.readouterr().err
    assert downstream == []
    assert record_path.read_bytes() == record_bytes
    assert _snapshot(project_path) == snapshot


def test_latest_record_falls_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    monkeypatch.setattr(
        _remove_recovery_record,
        "load_record",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            _remove_recovery.RemovalRecoveryError("boom")
        ),
    )
    assert _remove_command_module._latest_record(project_path, record) is record


def test_perform_steps_terminal_and_cleanup_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    plan = _plan(project_path)

    committed = _begin_record(project_path)
    _remove_recovery.set_phase(project_path, committed, "committed")
    monkeypatch.setattr(
        _remove_command_module,
        "_run_removal_steps",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    returned = _remove_command_module._perform_removal_steps(
        project_path,
        "auth",
        plan,
        StateManager(project_path),
        committed,
    )
    assert returned.phase == "committed"

    rolled = replace(committed, phase="rolled_back")
    monkeypatch.setattr(
        _remove_command_module,
        "_run_removal_steps",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(KeyboardInterrupt),
    )
    _remove_recovery_record._save(project_path, rolled)
    with pytest.raises(click.exceptions.Exit):
        _remove_command_module._perform_removal_steps(
            project_path,
            "auth",
            plan,
            StateManager(project_path),
            rolled,
        )

    _remove_recovery.set_phase(project_path, committed, "mutating")
    monkeypatch.setattr(
        _remove_command_module,
        "_run_removal_steps",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(SystemExit(3)),
    )
    with pytest.raises(SystemExit):
        _remove_command_module._perform_removal_steps(
            project_path,
            "auth",
            plan,
            StateManager(project_path),
            committed,
        )


def test_perform_steps_cleanup_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    plan = _plan(project_path)
    record = _begin_record(project_path)
    _remove_recovery.set_phase(project_path, record, "mutating")
    monkeypatch.setattr(
        _remove_command_module,
        "_run_removal_steps",
        lambda project, module, plan_arg, manager, current: current,
    )
    monkeypatch.setattr(
        _remove_recovery_store,
        "clear_committed",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            _remove_recovery.RemovalCleanupError("boom")
        ),
    )
    returned = _remove_command_module._perform_removal_steps(
        project_path,
        "auth",
        plan,
        StateManager(project_path),
        record,
    )
    assert returned.phase == "committed"

    monkeypatch.setattr(
        _remove_recovery_store,
        "clear_committed",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(KeyboardInterrupt),
    )
    with pytest.raises(click.exceptions.Exit):
        _remove_command_module._perform_removal_steps(
            project_path,
            "auth",
            plan,
            StateManager(project_path),
            replace(record, phase="mutating"),
        )


def test_remove_lock_contention(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    monkeypatch.chdir(project_path)
    held = AdvisoryLock(project_path, operation="other")
    held.acquire()
    try:
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )
    finally:
        held.release()

    assert result.exit_code != 0
    assert "already held" in result.output.lower() or "hold" in result.output.lower()


def test_publish_text_failure_rolls_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    _patch_lock_refresh(monkeypatch)
    original = os.replace

    def _fail(src: object, dst: object) -> None:
        if Path(dst) == project_path / "quickscale.yml":
            raise OSError("boom")
        original(src, dst)

    monkeypatch.setattr(os, "replace", _fail)
    monkeypatch.chdir(project_path)
    result = CliRunner().invoke(
        remove,
        ["auth", "--force"],
        catch_exceptions=False,
    )

    assert result.exit_code != 0
    assert "Remove failed" in result.output
    assert (project_path / "modules" / "auth").exists()


def test_malformed_legacy_config_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    (project_path / ".quickscale" / "config.yml").write_text("modules: [\n")
    monkeypatch.chdir(project_path)

    result = CliRunner().invoke(
        remove,
        ["auth", "--force"],
        catch_exceptions=False,
    )

    assert result.exit_code != 0
    assert "Failed to load .quickscale/config.yml" in result.output


def test_rollback_cleanup_error_stops_the_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_project(project_path)
    record = _begin_record(project_path)
    _remove_recovery.move_module_tree(project_path, record, "modules/auth")
    _remove_recovery.set_phase(project_path, record, "rolling_back")
    monkeypatch.setattr(
        _remove_recovery_store,
        "_clear_store",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            _remove_recovery.RemovalCleanupError("boom")
        ),
    )
    monkeypatch.chdir(project_path)
    result = CliRunner().invoke(
        remove,
        ["auth", "--force"],
        catch_exceptions=False,
    )

    assert result.exit_code != 0
    assert "boom" in result.output
