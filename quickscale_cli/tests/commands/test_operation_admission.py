"""Under-lock admission checks for apply and update recovery records (SA505)."""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import click
import pytest
import yaml
from click.testing import CliRunner

from quickscale_core import __version__ as CORE_VERSION
from quickscale_core.advisory_lock import AdvisoryLock as _AdvisoryLock
from quickscale_core.schema.state_schema import StateManager
from quickscale_cli.commands import (
    _config,
    _module_shared,
    _context,
    _generation,
    _module_update,
    _module_update_guard,
    _module_update_journal,
    _operation_admission,
    _state,
    _steps,
)
from quickscale_cli.commands._module_update_journal import (
    _ModuleUpdateTarget,
    _UpdateJournalError,
    _update_journal_path,
    _write_update_journal,
)
from quickscale_cli.commands.apply_command import apply
from quickscale_cli.commands._module_update import update as update_command
from quickscale_core.apply import (
    APPLY_STEPS,
    ApplyExecutor,
    LedgerError,
    LedgerManager,
    RecoveryLedger,
    build_apply_intent,
)


def _seed_update_journal(project: Path) -> None:
    """Write a valid update journal that names one module target."""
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


def _seed_apply_recovery(project: Path) -> None:
    """Write a valid pending apply recovery ledger."""
    LedgerManager(project).save(RecoveryLedger(git_index_checkpoint="a" * 40))


def _seed_normalization_project(tmp_path: Path) -> tuple[Path, Path]:
    """Seed a settled project whose only desired change is module normalization."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    (project / ".quickscale" / "state.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": CORE_VERSION,
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {
                    "backups": {
                        "version": CORE_VERSION,
                        "commit_sha": "d" * 40,
                        "embedded_at": "2025-01-01T00:00:00",
                        "options": {"naming_prefix": "db"},
                    }
                },
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    module_dir = project / "modules" / "backups"
    module_dir.mkdir(parents=True)
    (module_dir / "module.yml").write_text(
        f'name: backups\nversion: "{CORE_VERSION}"\n'
    )
    config_path = project / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    return project, config_path


class _StopAfterEmbedGuard(Exception):
    """Sentinel raised after the real embed dirty-tree guard."""


class _JournalWritingLock:
    """A lock double that creates a record once acquire returns."""

    def __init__(self, project: Path) -> None:
        self.project = project
        self.acquired = False
        self.released = False

    def acquire(self) -> None:
        self.acquired = True
        _seed_update_journal(self.project)

    def release(self) -> None:
        self.released = True


class _PlainLock:
    """A lock double that records acquisition without creating a record."""

    def __init__(self) -> None:
        self.acquired = False
        self.released = False

    def acquire(self) -> None:
        self.acquired = True

    def release(self) -> None:
        self.released = True


class _RecoveryWritingLock:
    """A lock double that creates an apply recovery ledger once acquired."""

    def __init__(self, project: Path) -> None:
        self.project = project
        self.acquired = False
        self.released = False
        self.ledger_bytes = b""

    def acquire(self) -> None:
        self.acquired = True
        _seed_apply_recovery(self.project)
        self.ledger_bytes = (
            self.project / ".quickscale" / "apply-recovery.yml"
        ).read_bytes()

    def release(self) -> None:
        self.released = True


def test_apply_refuses_a_pending_update_journal(tmp_path: Path) -> None:
    _seed_update_journal(tmp_path)

    with pytest.raises(click.ClickException, match="interrupted module update"):
        _operation_admission.enforce_project_admission(tmp_path, operation="apply")


def test_apply_admits_its_own_recovery_ledger(tmp_path: Path) -> None:
    _seed_apply_recovery(tmp_path)

    _operation_admission.enforce_project_admission(tmp_path, operation="apply")


def test_update_refuses_a_pending_apply_recovery(tmp_path: Path) -> None:
    _seed_apply_recovery(tmp_path)

    with pytest.raises(click.ClickException, match="interrupted apply"):
        _operation_admission.enforce_project_admission(tmp_path, operation="update")


def test_update_admits_its_own_update_journal(tmp_path: Path) -> None:
    _seed_update_journal(tmp_path)

    _operation_admission.enforce_project_admission(tmp_path, operation="update")


def test_apply_refuses_a_malformed_update_journal(tmp_path: Path) -> None:
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "update-journal.yml").write_text("{}")

    with pytest.raises(click.ClickException, match="Failed to load"):
        _operation_admission.enforce_project_admission(tmp_path, operation="apply")


def test_apply_refuses_a_wrong_typed_update_journal_version(tmp_path: Path) -> None:
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "update-journal.yml").write_text("version: []\n")

    with pytest.raises(click.ClickException, match="interrupted module update"):
        _operation_admission.enforce_project_admission(tmp_path, operation="apply")


def test_apply_refuses_an_unreadable_update_journal(tmp_path: Path) -> None:
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "update-journal.yml").write_bytes(b"\xff\xfe")

    with pytest.raises(click.ClickException, match="interrupted module update"):
        _operation_admission.enforce_project_admission(tmp_path, operation="apply")


def test_apply_refuses_unknown_update_journal_keys(tmp_path: Path) -> None:
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "update-journal.yml").write_text('version: "2"\nrogue: 0\n42: 0\n')

    with pytest.raises(click.ClickException, match="interrupted module update"):
        _operation_admission.enforce_project_admission(tmp_path, operation="apply")


def test_update_refuses_a_malformed_apply_recovery(tmp_path: Path) -> None:
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "apply-recovery.yml").write_text("- not\n- a mapping\n")

    with pytest.raises(click.ClickException, match="Failed to load"):
        _operation_admission.enforce_project_admission(tmp_path, operation="update")


def test_update_refuses_a_directory_apply_recovery(tmp_path: Path) -> None:
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "apply-recovery.yml").mkdir()

    with pytest.raises(click.ClickException, match="not a regular file"):
        _operation_admission.enforce_project_admission(tmp_path, operation="update")


def test_apply_refuses_a_directory_update_journal(tmp_path: Path) -> None:
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "update-journal.yml").mkdir()

    with pytest.raises(click.ClickException, match="not a regular file"):
        _operation_admission.enforce_project_admission(tmp_path, operation="apply")


def test_apply_refuses_a_fifo_update_journal(tmp_path: Path) -> None:
    """A FIFO is refused before the loader can block reading it."""
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    os.mkfifo(state_dir / "update-journal.yml")

    with pytest.raises(click.ClickException, match="not a regular file"):
        _operation_admission.enforce_project_admission(tmp_path, operation="apply")


def test_update_refuses_a_fifo_apply_recovery(tmp_path: Path) -> None:
    """A FIFO sibling ledger is refused before the loader can block."""
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    os.mkfifo(state_dir / "apply-recovery.yml")

    with pytest.raises(click.ClickException, match="not a regular file"):
        _operation_admission.enforce_project_admission(tmp_path, operation="update")


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read mode-000 files")
def test_apply_refuses_a_permission_denied_update_journal(tmp_path: Path) -> None:
    _seed_update_journal(tmp_path)
    journal_path = tmp_path / ".quickscale" / "update-journal.yml"
    journal_path.chmod(0)
    try:
        with pytest.raises(click.ClickException, match="could not be read"):
            _operation_admission.enforce_project_admission(tmp_path, operation="apply")
    finally:
        journal_path.chmod(0o600)


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read mode-000 files")
def test_update_refuses_a_permission_denied_apply_recovery(tmp_path: Path) -> None:
    _seed_apply_recovery(tmp_path)
    ledger_path = tmp_path / ".quickscale" / "apply-recovery.yml"
    ledger_path.chmod(0)
    try:
        with pytest.raises(click.ClickException, match="could not be read"):
            _operation_admission.enforce_project_admission(tmp_path, operation="update")
    finally:
        ledger_path.chmod(0o600)


@pytest.mark.timeout(5)
def test_apply_recovery_loader_refuses_a_fifo_owner_record(tmp_path: Path) -> None:
    """The owner's ledger reader refuses a FIFO before opening it."""
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    os.mkfifo(state_dir / "apply-recovery.yml")

    with pytest.raises(LedgerError, match="not a regular file"):
        LedgerManager(tmp_path).load()


@pytest.mark.timeout(5)
def test_update_journal_loader_refuses_a_fifo_owner_record(tmp_path: Path) -> None:
    """The update's own journal reader refuses a FIFO before opening it."""
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    os.mkfifo(state_dir / "update-journal.yml")

    with pytest.raises(_UpdateJournalError, match="not a regular file"):
        _module_update_journal._load_update_journal(tmp_path)


@pytest.mark.timeout(5)
def test_legacy_ledger_state_reader_refuses_a_fifo(tmp_path: Path) -> None:
    """The legacy snapshot compatibility read refuses a FIFO before opening."""
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    os.mkfifo(state_dir / "apply-recovery.yml")

    with pytest.raises(LedgerError, match="not a regular file"):
        _state._load_legacy_ledger_state(tmp_path)


_REGULAR_STAT = os.stat_result([stat.S_IFREG | 0o600, 0, 0, 0, 0, 0, 0, 0, 0, 0])


@pytest.mark.timeout(5)
def test_ledger_loader_refuses_a_fifo_swapped_after_inspection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A FIFO swapped in after the lstat is caught on the opened descriptor."""
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    os.mkfifo(state_dir / "apply-recovery.yml")
    monkeypatch.setattr(Path, "lstat", lambda _self: _REGULAR_STAT)

    with pytest.raises(LedgerError, match="non-regular file"):
        LedgerManager(tmp_path).load()


@pytest.mark.timeout(5)
def test_update_journal_loader_refuses_a_fifo_swapped_after_inspection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A FIFO swapped in after the lstat is caught on the opened descriptor."""
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    os.mkfifo(state_dir / "update-journal.yml")
    monkeypatch.setattr(os, "lstat", lambda _path: _REGULAR_STAT)

    with pytest.raises(_UpdateJournalError, match="non-regular file"):
        _module_update_journal._load_update_journal(tmp_path)


@pytest.mark.timeout(5)
def test_ledger_loader_refuses_a_symlink_swapped_after_inspection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A symlink swapped in after the lstat is refused at open."""
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    target = tmp_path / "ledger-target.yml"
    target.write_text('git_index_checkpoint: "' + "a" * 40 + '"\n')
    (state_dir / "apply-recovery.yml").symlink_to(target)
    monkeypatch.setattr(Path, "lstat", lambda _self: _REGULAR_STAT)

    with pytest.raises(LedgerError, match="Failed to read recovery ledger"):
        LedgerManager(tmp_path).load()


@pytest.mark.timeout(5)
def test_legacy_ledger_reader_refuses_a_symlink_swapped_after_inspection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The legacy reader refuses a symlink swapped in after its lstat."""
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    target = tmp_path / "ledger-target.yml"
    target.write_text("project: {slug: myapp}\n")
    (state_dir / "apply-recovery.yml").symlink_to(target)
    monkeypatch.setattr(Path, "lstat", lambda _self: _REGULAR_STAT)

    with pytest.raises(LedgerError, match="Failed to read legacy"):
        _state._load_legacy_ledger_state(tmp_path)


@pytest.mark.timeout(5)
def test_update_journal_loader_refuses_a_symlink_swapped_after_inspection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The journal reader refuses a symlink swapped in after its lstat."""
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    target = tmp_path / "journal-target.yml"
    target.write_text('version: "2"\n')
    (state_dir / "update-journal.yml").symlink_to(target)
    monkeypatch.setattr(os, "lstat", lambda _path: _REGULAR_STAT)

    with pytest.raises(_UpdateJournalError, match="Failed to read the update journal"):
        _module_update_journal._load_update_journal(tmp_path)


def test_resume_checkpoint_refuses_an_unreadable_ledger(tmp_path: Path) -> None:
    """A non-regular owner ledger fails the checkpoint read, not step 1."""
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "apply-recovery.yml").mkdir()

    with pytest.raises(click.ClickException, match="apply-recovery.yml"):
        _steps._resume_first_unsatisfied_step(ApplyExecutor(tmp_path))


def test_resume_checkpoint_refuses_a_missing_ledger(tmp_path: Path) -> None:
    """A pending recovery whose ledger vanished refuses instead of step 1."""
    with pytest.raises(click.ClickException, match="disappeared"):
        _steps._resume_first_unsatisfied_step(ApplyExecutor(tmp_path))


def test_resume_checkpoint_starts_at_step_one_without_a_checkpoint(
    tmp_path: Path,
) -> None:
    """A valid ledger without a resume pointer still starts at step 1."""
    _seed_apply_recovery(tmp_path)

    step = _steps._resume_first_unsatisfied_step(ApplyExecutor(tmp_path))

    assert step == APPLY_STEPS[0]


def test_update_refuses_an_invalid_encoding_apply_recovery(tmp_path: Path) -> None:
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "apply-recovery.yml").write_bytes(b"\xff\xfe")

    with pytest.raises(click.ClickException, match="interrupted apply"):
        _operation_admission.enforce_project_admission(tmp_path, operation="update")


def test_admission_rejects_an_unsupported_operation(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unsupported project operation"):
        _operation_admission.enforce_project_admission(tmp_path, operation="remove")


def test_apply_mutation_entry_rechecks_the_update_journal_under_the_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    lock = _JournalWritingLock(project)
    monkeypatch.setattr(
        _steps._advisory_lock,
        "AdvisoryLock",
        lambda *_args, **_kwargs: lock,
    )
    monkeypatch.setattr(
        _steps._apply_intent,
        "enforce_pending_recovery_before_regeneration",
        lambda ctx: None,
    )
    monkeypatch.setattr(
        _steps._state,
        "_warn_version_drift_for_apply",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        _steps._generation,
        "_prepare_apply_project",
        lambda *_args, **_kwargs: False,
    )
    locked_steps = Mock()
    monkeypatch.setattr(_steps, "_execute_apply_steps_locked", locked_steps)
    ctx = SimpleNamespace(output_path=project, qs_config=object())

    with pytest.raises(click.ClickException, match="interrupted module update"):
        _steps._execute_apply_steps(ctx, False, False, False)

    assert lock.acquired is True
    assert lock.released is True
    locked_steps.assert_not_called()


def test_apply_refuses_when_desired_config_changed_after_preflight(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / ".quickscale").mkdir()
    config_path = project / "quickscale.yml"
    original = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  analytics:\n"
        "    provider: PostHog\n"
        "docker:\n"
        "  start: false\n"
    )
    config_path.write_text(original)
    qs_config = _config._load_and_validate_config(
        config_path, write_normalized=False, source_text=original
    )
    edited = original.replace("start: false", "start: true")
    config_path.write_text(edited)

    lock = _PlainLock()
    monkeypatch.setattr(
        _steps._advisory_lock,
        "AdvisoryLock",
        lambda *_args, **_kwargs: lock,
    )
    monkeypatch.setattr(
        _steps._state,
        "_warn_version_drift_for_apply",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        _steps._generation,
        "_prepare_apply_project",
        Mock(return_value=False),
    )
    ctx = SimpleNamespace(
        output_path=project,
        config_path=config_path,
        qs_config=qs_config,
        existing_state=object(),
        original_config_text=original,
        manifests={},
        delta=SimpleNamespace(has_changes=True),
    )

    with pytest.raises(click.ClickException, match="desired configuration changed"):
        _steps._execute_apply_steps(ctx, False, False, False)

    assert config_path.read_text() == edited
    assert lock.acquired is True
    assert lock.released is True


def test_apply_adoption_entry_rechecks_the_update_journal_under_the_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    lock = _JournalWritingLock(project)
    monkeypatch.setattr(
        _context._advisory_lock,
        "AdvisoryLock",
        lambda *_args, **_kwargs: lock,
    )
    refresh = Mock()
    monkeypatch.setattr(_context, "_refresh_context_after_lock", refresh)

    with pytest.raises(click.ClickException, match="interrupted module update"):
        _context._record_adoption(SimpleNamespace(output_path=project))

    assert lock.acquired is True
    assert lock.released is True
    refresh.assert_not_called()


def test_update_rechecks_the_apply_recovery_under_the_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    lock = _RecoveryWritingLock(project)

    def _acquire_update_lock(_project: Path) -> _RecoveryWritingLock:
        lock.acquire()
        return lock

    monkeypatch.setattr(
        _module_update,
        "_acquire_update_lock",
        _acquire_update_lock,
    )
    journal_load = Mock()
    monkeypatch.setattr(
        _module_update._module_update_journal,
        "_load_update_journal",
        journal_load,
    )

    with pytest.raises(click.ClickException, match="interrupted apply"):
        _module_update._run_update_under_lock(
            None,
            project,
            no_preview=True,
            confirm_contract_adoption=False,
            allow_local_changes=False,
        )

    assert lock.acquired is True
    assert lock.released is True
    journal_load.assert_not_called()
    assert _update_journal_path(project).exists() is False


def test_update_guard_reports_a_malformed_apply_recovery(tmp_path: Path) -> None:
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "apply-recovery.yml").write_text("- not\n- a mapping\n")

    assert (
        _module_update_guard._check_local_pre_pull_guard(
            tmp_path,
            "auth",
            SimpleNamespace(options={}),
        )
        is False
    )


def test_public_apply_refuses_a_late_journal_and_keeps_desired_yaml(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A journal created under the lock refuses without rewriting the YAML."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    (project / ".quickscale" / "state.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": CORE_VERSION,
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {},
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    config_path = tmp_path / "quickscale.yml"
    original = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  analytics:\n"
        "    provider: PostHog\n"
        "docker:\n"
        "  start: false\n"
    )
    config_path.write_text(original)
    journal_path = project / ".quickscale" / "update-journal.yml"
    journal_bytes: list[bytes] = []

    real_acquire = _AdvisoryLock.acquire

    def acquire_after_journal(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        _seed_update_journal(project)
        journal_bytes.append(journal_path.read_bytes())
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_after_journal)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "quickscale.yml",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "interrupted module update" in result.output.lower()
    assert config_path.read_text() == original
    assert journal_path.read_bytes() == journal_bytes[0]
    assert not (project / ".quickscale" / "state.lock").exists()


_MALFORMED_JOURNALS = (
    ("wrong-typed-version", "version: []\n"),
    ("missing-id", 'version: "2"\n'),
    (
        "mixed-top-level-keys",
        'version: "2"\nrogue: 0\n42: 0\n',
    ),
    (
        "mixed-module-keys",
        'version: "2"\n'
        'id: "tx"\n'
        f'pre_update_head: "{"b" * 40}"\n'
        'started_at: "now"\n'
        "modules:\n"
        "  - name: auth\n"
        '    version: "0.90.0"\n'
        "    branch: splits/auth-module\n"
        f'    commit_sha: "{"c" * 40}"\n'
        "    rogue: 0\n"
        "    42: 0\n",
    ),
    ("invalid-encoding", b"\xff\xfe"),
)


@pytest.mark.parametrize(("case_name", "payload"), _MALFORMED_JOURNALS)
def test_public_apply_reports_malformed_update_journal_cases(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case_name: str,
    payload: str | bytes,
) -> None:
    """Every malformed journal names its path and the recovery action."""
    del case_name
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    journal_path = project / ".quickscale" / "update-journal.yml"
    if isinstance(payload, bytes):
        journal_path.write_bytes(payload)
    else:
        journal_path.write_text(payload)
    (tmp_path / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "docker:\n"
        "  start: false\n"
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        ["quickscale.yml", "--no-docker", "--no-modules", "--yes"],
    )

    assert result.exit_code != 0
    assert ".quickscale/update-journal.yml" in result.output
    assert "quickscale update" in result.output


def test_normalization_keeps_comments_when_no_module_change_is_needed(
    tmp_path: Path,
) -> None:
    """A normalization-free config is not rewritten just for formatting."""
    config_path = tmp_path / "quickscale.yml"
    original = (
        "# user comment\n"
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "docker:\n"
        "  start: false\n"
    )
    config_path.write_text(original)
    qs_config = _config._load_and_validate_config(
        config_path, write_normalized=False, source_text=original
    )

    changed = _config._persist_normalized_desired_config(
        config_path, qs_config, expected_source=original
    )

    assert changed is False
    assert config_path.read_text() == original


def test_public_apply_keeps_comments_when_no_module_normalization_is_needed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A successful apply does not rewrite a normalization-free desired YAML."""
    project = tmp_path / "myapp"
    project.mkdir()
    config_path = project / "quickscale.yml"
    original = (
        "# user comment\n"
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "docker:\n"
        "  start: false\n"
    )
    config_path.write_text(original)
    monkeypatch.setattr(_steps, "_execute_apply_steps_locked", Mock())
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code == 0, result.output
    assert config_path.read_text() == original


def test_public_update_reports_an_invalid_encoding_apply_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public update path names the unreadable ledger and keeps its bytes."""
    project = tmp_path / "project"
    (project / ".quickscale").mkdir(parents=True)
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    payload = b"\xff\xfe"
    ledger_path.write_bytes(payload)
    monkeypatch.chdir(project)
    monkeypatch.setattr(
        _module_shared,
        "_validate_update_environment",
        lambda: None,
    )
    monkeypatch.setattr(
        _module_update,
        "_load_update_state",
        lambda _project: SimpleNamespace(
            modules={"auth": SimpleNamespace(version="0.90.0", options={})}
        ),
    )
    monkeypatch.setattr(
        _module_update,
        "_validate_update_preconditions",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr("click.confirm", lambda *_args, **_kwargs: True)

    result = CliRunner().invoke(
        update_command,
        ["--no-preview", "--yes"],
    )

    assert result.exit_code != 0
    assert ".quickscale/apply-recovery.yml" in result.output
    assert "quickscale apply" in result.output
    assert ledger_path.read_bytes() == payload


def test_public_apply_refuses_an_admission_time_config_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An edit made while apply waits for the lock refuses without rewriting."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    (project / ".quickscale" / "state.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": CORE_VERSION,
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {},
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    config_path = project / "quickscale.yml"
    original = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  analytics:\n"
        "    provider: PostHog\n"
        "docker:\n"
        "  start: false\n"
    )
    config_path.write_text(original)
    state_path = project / ".quickscale" / "state.yml"
    state_before = state_path.read_text()
    edited = original.replace("start: false", "start: true")

    real_acquire = _AdvisoryLock.acquire

    def acquire_after_edit(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        config_path.write_text(edited)
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_after_edit)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "desired configuration changed" in result.output
    assert config_path.read_text() == edited
    assert state_path.read_text() == state_before
    # The source is reread before the intent gate can bind a recovery ledger.
    assert not (project / ".quickscale" / "apply-recovery.yml").exists()


def test_public_apply_generates_into_a_precreated_empty_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The BASE generation path still accepts a pre-created empty target."""
    project = tmp_path / "myapp"
    project.mkdir()
    (tmp_path / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "docker:\n"
        "  start: false\n"
    )
    monkeypatch.setattr(_steps, "_execute_apply_steps_locked", Mock())
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "quickscale.yml",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code == 0, result.output
    assert (project / "manage.py").exists()
    assert "Directory already exists" not in result.output


def test_public_apply_refuses_a_removed_desired_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A desired YAML removed while apply waits for the lock refuses."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    (project / ".quickscale" / "state.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": CORE_VERSION,
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {},
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    config_path = project / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  analytics:\n"
        "    provider: PostHog\n"
        "docker:\n"
        "  start: false\n"
    )
    state_path = project / ".quickscale" / "state.yml"
    state_before = state_path.read_text()
    real_acquire = _AdvisoryLock.acquire

    def acquire_after_remove(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        config_path.unlink()
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_after_remove)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "could not be reread" in result.output
    assert not config_path.exists()
    assert state_path.read_text() == state_before
    assert not (project / ".quickscale" / "apply-recovery.yml").exists()


def test_public_apply_refuses_a_mismatched_recorded_intent_before_rewrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A ledger for another invocation refuses before the YAML is rewritten."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    (project / ".quickscale" / "state.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": CORE_VERSION,
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {},
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    config_path = project / "quickscale.yml"
    original = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  analytics:\n"
        "    provider: PostHog\n"
        "docker:\n"
        "  start: false\n"
    )
    config_path.write_text(original)
    recorded_config = _config._load_and_validate_config(
        config_path, write_normalized=False, source_text=original
    )
    intent = build_apply_intent(
        recorded_config,
        manifests={},
        modules_enabled=False,
        docker_enabled=False,
        split_refs={},
        deploy_requested=False,
    )
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    LedgerManager(project).save(
        RecoveryLedger(
            git_index_checkpoint="a" * 40,
            intent=intent.to_record(),
        )
    )
    ledger_before = ledger_path.read_bytes()
    edited = original.replace("start: false", "start: true")
    config_path.write_text(edited)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "Cannot resume this apply" in result.output
    assert config_path.read_text() == edited
    assert ledger_path.read_bytes() == ledger_before


def test_public_first_apply_commits_normalized_config_through_git_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A first apply normalizes and commits YAML before the real embed guard."""
    project = tmp_path / "myapp"
    project.mkdir()
    config_path = project / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  analytics:\n"
        "    provider: PostHog\n"
        "docker:\n"
        "  start: false\n"
    )

    def _after_guard(*_args: object, **_kwargs: object) -> bool:
        raise _StopAfterEmbedGuard()

    observed: dict[str, str] = {}
    real_init = _generation._git_ops._init_git_with_config

    def _init_and_record(project_path: Path) -> None:
        observed["config"] = config_path.read_text()
        real_init(project_path)

    monkeypatch.setattr(
        _module_shared,
        "_validate_module_not_exists",
        _after_guard,
    )
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _init_and_record)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "Working directory has uncommitted changes" not in result.output
    assert "provider: posthog" in observed["config"]
    committed = subprocess.run(
        ["git", "show", "HEAD:quickscale.yml"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "provider: posthog" in committed


def test_apply_refuses_a_broken_update_journal_symlink(tmp_path: Path) -> None:
    """A broken journal symlink is not treated as absence."""
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "update-journal.yml").symlink_to(tmp_path / "missing-journal")

    with pytest.raises(click.ClickException, match="interrupted module update"):
        _operation_admission.enforce_project_admission(tmp_path, operation="apply")


def test_update_refuses_a_broken_apply_recovery_symlink(tmp_path: Path) -> None:
    """A broken sibling ledger symlink is not treated as absence."""
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "apply-recovery.yml").symlink_to(tmp_path / "missing-ledger")

    with pytest.raises(click.ClickException, match="interrupted apply"):
        _operation_admission.enforce_project_admission(tmp_path, operation="update")


def test_public_apply_reports_a_broken_update_journal_symlink(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public apply diagnostic names an unreadable journal path."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    (project / ".quickscale" / "update-journal.yml").symlink_to(
        tmp_path / "missing-journal"
    )
    (tmp_path / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "docker:\n"
        "  start: false\n"
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        ["quickscale.yml", "--no-docker", "--no-modules", "--yes"],
    )

    assert result.exit_code != 0
    assert ".quickscale/update-journal.yml" in result.output
    assert "quickscale update" in result.output


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read mode-000 files")
def test_public_apply_reports_a_permission_denied_update_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public apply path refuses a journal the process cannot read."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    _seed_update_journal(project)
    journal_path = project / ".quickscale" / "update-journal.yml"
    journal_path.chmod(0)
    (tmp_path / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "docker:\n"
        "  start: false\n"
    )
    monkeypatch.chdir(tmp_path)
    try:
        result = CliRunner().invoke(
            apply,
            ["quickscale.yml", "--no-docker", "--no-modules", "--yes"],
        )
    finally:
        journal_path.chmod(0o600)

    assert result.exit_code != 0
    assert ".quickscale/update-journal.yml" in result.output
    assert "could not be read" in result.output
    assert "interrupted module update" in result.output.lower()


def test_public_apply_persists_a_normalization_only_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A normalization-only change is persisted under the project lock."""
    project, config_path = _seed_normalization_project(tmp_path)
    monkeypatch.setattr(_context, "_context_needs_adoption_refresh", lambda _ctx: False)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "Normalized quickscale.yml" in result.output
    assert "naming_prefix: db" in config_path.read_text()
    assert not (project / ".quickscale" / "apply-recovery.yml").exists()


def test_public_apply_normalization_waits_for_admission(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A late sibling journal refuses before the unlocked YAML rewrite."""
    project, config_path = _seed_normalization_project(tmp_path)
    original = config_path.read_text()
    journal_path = project / ".quickscale" / "update-journal.yml"
    journal_bytes: list[bytes] = []
    real_acquire = _AdvisoryLock.acquire

    def acquire_after_journal(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        _seed_update_journal(project)
        journal_bytes.append(journal_path.read_bytes())
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_after_journal)
    monkeypatch.setattr(_context, "_context_needs_adoption_refresh", lambda _ctx: False)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "interrupted module update" in result.output.lower()
    assert config_path.read_text() == original
    assert journal_path.read_bytes() == journal_bytes[0]
    assert not (project / ".quickscale" / "apply-recovery.yml").exists()


def test_public_apply_refuses_a_post_refresh_config_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A source edit after the locked refresh refuses without a ledger."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    (project / ".quickscale" / "state.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": CORE_VERSION,
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {},
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    config_path = project / "quickscale.yml"
    original = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        "    naming_prefix: db\n"
        "docker:\n"
        "  start: false\n"
    )
    config_path.write_text(original)
    edited = original.replace("start: false", "start: true")
    real_refresh = _context._refresh_context_after_lock

    def refresh_then_edit(ctx: object) -> None:
        real_refresh(ctx)  # type: ignore[arg-type]
        config_path.write_text(edited)

    monkeypatch.setattr(_context, "_refresh_context_after_lock", refresh_then_edit)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "desired configuration changed" in result.output
    assert config_path.read_text() == edited
    assert not (project / ".quickscale" / "apply-recovery.yml").exists()


def test_public_apply_refuses_a_refreshed_removal_before_rewrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refreshed delta refusal leaves desired YAML and recovery untouched."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    state_path = project / ".quickscale" / "state.yml"

    def _write_state(modules: dict[str, object]) -> None:
        state_path.write_text(
            yaml.safe_dump(
                {
                    "version": "1",
                    "project": {
                        "slug": "myapp",
                        "package": "myapp",
                        "theme": "showcase_react",
                        "project_contract": CORE_VERSION,
                        "created_at": "2025-01-01T00:00:00",
                        "last_applied": "2025-01-01T00:00:00",
                    },
                    "modules": modules,
                    "managed_files": {},
                },
                sort_keys=False,
            )
        )

    _write_state({})
    module_dir = project / "modules" / "analytics"
    module_dir.mkdir(parents=True)
    (module_dir / "module.yml").write_text(
        f'name: analytics\nversion: "{CORE_VERSION}"\n'
    )
    config_path = project / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    original = config_path.read_text()
    real_acquire = _AdvisoryLock.acquire

    def acquire_after_state_change(lock: _AdvisoryLock) -> object:
        # This fixture's raw YAML needs normalization, so a write before the
        # refreshed-delta refusal would be observable in the bytes below.
        metadata = real_acquire(lock)
        _write_state(
            {
                "analytics": {
                    "version": CORE_VERSION,
                    "commit_sha": "d" * 40,
                    "embedded_at": "2025-01-01T00:00:00",
                    "options": {},
                }
            }
        )
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_after_state_change)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "config-driven module removals are not supported" in result.output
    assert config_path.read_text() == original
    assert not (project / ".quickscale" / "apply-recovery.yml").exists()


def test_public_apply_force_generation_normalizes_before_initial_commit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A journal-free force target normalizes before generation commits."""
    project = tmp_path / "myapp"
    project.mkdir()
    (project / ".quickscale").mkdir()
    guard_calls: list[bool] = []
    config_path = project / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )

    def _after_guard(*_args: object, **_kwargs: object) -> bool:
        guard_calls.append(True)
        raise _StopAfterEmbedGuard()

    monkeypatch.setattr(_module_shared, "_validate_module_not_exists", _after_guard)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert guard_calls
    assert "Working directory has uncommitted changes" not in result.output
    committed = subprocess.run(
        ["git", "show", "HEAD:quickscale.yml"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "naming_prefix: db" in committed


def test_public_apply_discard_recovery_force_normalizes_before_commit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The advised discard-and-regenerate path commits normalized YAML."""
    project = tmp_path / "myapp"
    project.mkdir()
    guard_calls: list[bool] = []
    config_path = project / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    _seed_apply_recovery(project)

    def _after_guard(*_args: object, **_kwargs: object) -> bool:
        guard_calls.append(True)
        raise _StopAfterEmbedGuard()

    monkeypatch.setattr(_module_shared, "_validate_module_not_exists", _after_guard)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--discard-recovery",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert guard_calls
    assert "Working directory has uncommitted changes" not in result.output
    committed = subprocess.run(
        ["git", "show", "HEAD:quickscale.yml"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "naming_prefix: db" in committed


def test_public_apply_declined_fresh_target_keeps_source_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Declining the proceed gate leaves a fresh target's YAML untouched."""
    project = tmp_path / "myapp"
    project.mkdir()
    config_path = project / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    original = config_path.read_text()
    monkeypatch.setattr(click, "confirm", lambda *_args, **_kwargs: False)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        ["myapp/quickscale.yml", "--no-docker", "--no-modules"],
    )

    assert result.exit_code != 0
    assert "Cancelled" in result.output
    assert config_path.read_text() == original
    assert not (project / "manage.py").exists()


def test_public_apply_pre_generation_refusal_keeps_source_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A generation prerequisite refusal leaves a fresh target's YAML intact."""
    project = tmp_path / "myapp"
    project.mkdir()
    config_path = project / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    original = config_path.read_text()
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        ["myapp/quickscale.yml", "--no-docker", "--no-modules", "--yes"],
    )

    assert result.exit_code != 0
    assert "QS_LOCAL_WHEELHOUSE" in result.output
    assert config_path.read_text() == original
    assert not (project / "manage.py").exists()


def test_public_update_refuses_a_dangling_owner_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A present but invalid journal refuses through the real environment guard."""
    project = tmp_path / "project"
    (project / ".quickscale").mkdir(parents=True)
    journal_path = project / ".quickscale" / "update-journal.yml"
    journal_path.symlink_to(tmp_path / "missing-journal")
    subprocess.run(
        ["git", "init"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    )
    monkeypatch.chdir(project)

    result = CliRunner().invoke(update_command, ["--no-preview", "--yes"])

    assert result.exit_code != 0
    assert ".quickscale/update-journal.yml" in result.output
    assert "not a regular file" in result.output
    assert journal_path.is_symlink()


@pytest.mark.skipif(os.geteuid() == 0, reason="root can inspect mode-000 directories")
def test_public_update_reports_an_uninspectable_journal_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An uninspectable journal path refuses instead of no-op'ing update."""
    project = tmp_path / "project"
    state_dir = project / ".quickscale"
    state_dir.mkdir(parents=True)
    (state_dir / "update-journal.yml").write_text('version: "2"\n')
    subprocess.run(
        ["git", "init"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    )
    state_dir.chmod(0)
    monkeypatch.chdir(project)
    try:
        result = CliRunner().invoke(update_command, ["--no-preview", "--yes"])
    finally:
        state_dir.chmod(0o700)

    assert result.exit_code != 0
    assert ".quickscale/update-journal.yml" in result.output
    assert "Failed to inspect the update journal" in result.output


def test_public_apply_reports_a_malformed_legacy_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A malformed legacy snapshot fails through the ledger error boundary."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    payload = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        '  created_at: "2025-01-01T00:00:00"\n'
        '  last_applied: "2025-01-01T00:00:00"\n'
        "modules:\n"
        "  auth:\n"
        "    options: not-a-mapping\n"
        f'git_index_checkpoint: "{"a" * 40}"\n'
    )
    ledger_path.write_text(payload)
    (tmp_path / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "docker:\n"
        "  start: false\n"
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        ["quickscale.yml", "--no-docker", "--no-modules", "--yes"],
    )

    assert result.exit_code != 0
    assert ".quickscale/apply-recovery.yml" in result.output
    assert "Failed to load" in result.output
    assert ledger_path.read_text() == payload


def test_public_update_refuses_a_journal_that_disappears_under_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A resume whose journal vanishes at lock time refuses before mutation."""
    project = tmp_path / "project"
    project.mkdir()
    _seed_update_journal(project)
    (project / "dirty.txt").write_text("unrelated operator work\n")
    journal_path = _update_journal_path(project)
    subprocess.run(
        ["git", "init"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    )
    real_acquire = _AdvisoryLock.acquire

    def acquire_then_remove_journal(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        journal_path.unlink()
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_then_remove_journal)
    monkeypatch.chdir(project)

    result = CliRunner().invoke(update_command, ["--no-preview", "--yes"])

    assert result.exit_code != 0
    assert ".quickscale/update-journal.yml" in result.output
    assert "disappeared while update waited" in result.output
    assert not journal_path.exists()
    assert (project / "dirty.txt").read_text() == "unrelated operator work\n"


def test_public_apply_refuses_a_state_file_that_breaks_under_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An authoritative state read failure under the lock refuses before writes."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    state_path = project / ".quickscale" / "state.yml"
    state_path.write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": CORE_VERSION,
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {},
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    config_path = project / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    original = config_path.read_text()
    real_acquire = _AdvisoryLock.acquire

    def acquire_then_break_state(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        state_path.write_text("project: [broken\n")
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_then_break_state)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "Failed to load .quickscale/state.yml" in result.output
    assert config_path.read_text() == original
    assert not (project / ".quickscale" / "apply-recovery.yml").exists()


def test_public_apply_refuses_a_state_file_that_disappears_under_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An authoritative state file vanishing at lock time refuses by path."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    state_path = project / ".quickscale" / "state.yml"
    state_path.write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": CORE_VERSION,
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {},
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    config_path = project / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    original = config_path.read_text()
    real_acquire = _AdvisoryLock.acquire

    def acquire_then_remove_state(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        state_path.unlink()
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_then_remove_state)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert ".quickscale/state.yml" in result.output
    assert "disappeared while apply waited" in result.output
    assert config_path.read_text() == original
    assert not (project / ".quickscale" / "apply-recovery.yml").exists()


def test_public_apply_refuses_a_target_moved_under_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An existing target directory moved at lock time refuses by state path."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    (project / ".quickscale" / "state.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": CORE_VERSION,
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {},
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    config_path = tmp_path / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    original = config_path.read_text()
    moved = tmp_path / "myapp-moved"
    real_acquire = _AdvisoryLock.acquire

    def acquire_then_move_target(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        project.rename(moved)
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_then_move_target)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "quickscale.yml",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert ".quickscale/state.yml" in result.output
    assert "disappeared while apply waited" in result.output
    assert config_path.read_text() == original
    assert not (moved / ".quickscale" / "apply-recovery.yml").exists()


def test_public_apply_keeps_state_when_the_source_edits_during_repair(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lookup-time YAML edit refuses before provenance is persisted."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    state_path = project / ".quickscale" / "state.yml"
    state_path.write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": CORE_VERSION,
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {
                    "backups": {
                        "version": CORE_VERSION,
                        "commit_sha": None,
                        "embedded_at": "2025-01-01T00:00:00",
                        "branch": "splits/backups-module",
                        "options": {"naming_prefix": "db"},
                    }
                },
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    module_dir = project / "modules" / "backups"
    module_dir.mkdir(parents=True)
    (module_dir / "module.yml").write_text(
        f'name: backups\nversion: "{CORE_VERSION}"\n'
    )
    config_path = project / "quickscale.yml"
    original = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        "    naming_prefix: db\n"
        "docker:\n"
        "  start: false\n"
    )
    config_path.write_text(original)
    state_before = state_path.read_bytes()
    edited = original.replace("start: false", "start: true")

    def resolve_and_edit(*_args: object, **_kwargs: object) -> str:
        config_path.write_text(edited)
        return "e" * 40

    monkeypatch.setattr(_context._git_repo, "resolve_remote_ref", resolve_and_edit)
    monkeypatch.setattr(_context, "_context_needs_adoption_refresh", lambda _ctx: False)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "desired configuration changed" in result.output
    assert config_path.read_text() == edited
    assert state_path.read_bytes() == state_before


def test_public_apply_normalizes_and_repairs_provenance_together(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """QuickScale's own normalization is not mistaken for an operator edit."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    state_path = project / ".quickscale" / "state.yml"
    state_path.write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": CORE_VERSION,
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {
                    "backups": {
                        "version": CORE_VERSION,
                        "commit_sha": None,
                        "embedded_at": "2025-01-01T00:00:00",
                        "branch": "splits/backups-module",
                        "options": {"naming_prefix": "db"},
                    }
                },
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    module_dir = project / "modules" / "backups"
    module_dir.mkdir(parents=True)
    (module_dir / "module.yml").write_text(
        f'name: backups\nversion: "{CORE_VERSION}"\n'
    )
    config_path = project / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    repaired_sha = "f" * 40
    monkeypatch.setattr(
        _context._git_repo,
        "resolve_remote_ref",
        lambda *_args, **_kwargs: repaired_sha,
    )
    monkeypatch.setattr(_context, "_context_needs_adoption_refresh", lambda _ctx: False)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "naming_prefix: db" in config_path.read_text()
    state = StateManager(project).load()
    assert state is not None
    assert state.modules["backups"].commit_sha == repaired_sha


def test_public_apply_discard_refusal_keeps_the_prior_ledger(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lookup-time edit leaves the pre-existing recovery ledger untouched."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    (project / ".quickscale" / "state.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": CORE_VERSION,
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {
                    "backups": {
                        "version": CORE_VERSION,
                        "commit_sha": None,
                        "embedded_at": "2025-01-01T00:00:00",
                        "branch": "splits/backups-module",
                        "options": {"naming_prefix": "db"},
                    }
                },
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    module_dir = project / "modules" / "backups"
    module_dir.mkdir(parents=True)
    (module_dir / "module.yml").write_text(
        f'name: backups\nversion: "{CORE_VERSION}"\n'
    )
    config_path = project / "quickscale.yml"
    original = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        "    naming_prefix: db\n"
        "docker:\n"
        "  start: false\n"
    )
    config_path.write_text(original)
    _seed_apply_recovery(project)
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    ledger_before = ledger_path.read_bytes()
    state_path = project / ".quickscale" / "state.yml"
    state_before = state_path.read_bytes()
    edited = original.replace("start: false", "start: true")

    def resolve_and_edit(*_args: object, **_kwargs: object) -> str:
        config_path.write_text(edited)
        return "e" * 40

    monkeypatch.setattr(_context._git_repo, "resolve_remote_ref", resolve_and_edit)
    monkeypatch.setattr(_context, "_context_needs_adoption_refresh", lambda _ctx: False)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--discard-recovery",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "desired configuration changed" in result.output
    assert ledger_path.read_bytes() == ledger_before
    assert state_path.read_bytes() == state_before


def test_public_apply_reports_a_ledger_that_becomes_unreadable_under_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A ledger appearing unreadable under the lock refuses with its path."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    (project / ".quickscale" / "state.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": CORE_VERSION,
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {},
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    config_path = project / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        "    naming_prefix: db\n"
        "docker:\n"
        "  start: false\n"
    )
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    real_acquire = _AdvisoryLock.acquire

    def acquire_after_ledger(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        ledger_path.write_bytes(b"\xff\xfe")
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_after_ledger)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--discard-recovery",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert ".quickscale/apply-recovery.yml" in result.output
    assert "Failed to read recovery ledger" in result.output
    assert ledger_path.read_bytes() == b"\xff\xfe"


def test_public_apply_reports_an_invalid_encoding_apply_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public apply path names an undecodable own ledger and keeps bytes."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    ledger_path.write_bytes(b"\xff\xfe")
    (tmp_path / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "docker:\n"
        "  start: false\n"
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        ["quickscale.yml", "--no-docker", "--no-modules", "--yes"],
    )

    assert result.exit_code != 0
    assert ".quickscale/apply-recovery.yml" in result.output
    assert "Failed to read recovery ledger" in result.output
    assert ledger_path.read_bytes() == b"\xff\xfe"


def test_public_update_reports_a_broken_apply_recovery_symlink(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public update diagnostic names an unreadable sibling ledger path."""
    project = tmp_path / "project"
    (project / ".quickscale").mkdir(parents=True)
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    ledger_path.symlink_to(tmp_path / "missing-ledger")
    monkeypatch.chdir(project)
    monkeypatch.setattr(
        _module_shared,
        "_validate_update_environment",
        lambda: None,
    )
    monkeypatch.setattr(
        _module_update,
        "_load_update_state",
        lambda _project: SimpleNamespace(
            modules={"auth": SimpleNamespace(version="0.90.0", options={})}
        ),
    )
    monkeypatch.setattr(
        _module_update,
        "_validate_update_preconditions",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr("click.confirm", lambda *_args, **_kwargs: True)

    result = CliRunner().invoke(
        update_command,
        ["--no-preview", "--yes"],
    )

    assert result.exit_code != 0
    assert ".quickscale/apply-recovery.yml" in result.output
    assert "quickscale apply" in result.output
    assert ledger_path.is_symlink()
