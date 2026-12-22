"""Under-lock admission checks for apply and update recovery records."""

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
from quickscale_core.advisory_lock import (
    AdvisoryLock as _AdvisoryLock,
    AdvisoryLockContentionError as _AdvisoryLockContentionError,
)
from quickscale_core.schema.state_schema import StateManager
from quickscale_cli.commands import (
    _apply_lock,
    _steps_lock,
    _config,
    _module_shared,
    _context,
    _generation,
    _generation_files,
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
from quickscale_cli.commands import apply_support as _apply_support
from quickscale_cli.commands._module_update import update as update_command
from quickscale_core.apply import (
    APPLY_STEPS,
    ApplyExecutor,
    LedgerError,
    LedgerManager,
    RecoveryLedger,
    build_apply_intent,
)

_VALID_OWNER_TOKEN = "aB3dEfGhIjKlMnOpQrStUv"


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


def _run_git(project: Path, *args: str) -> str:
    """Run one git command in *project* and return its stripped stdout."""
    return subprocess.run(
        ["git", *args],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _seed_local_subtree_evidence(
    project: Path,
    module_name: str,
    split_sha: str,
) -> None:
    """Commit the local squash trailer that proves an embedded module ref."""
    _run_git(project, "init")
    _run_git(project, "config", "user.email", "quickscale-tests@example.com")
    _run_git(project, "config", "user.name", "QuickScale Tests")
    _run_git(project, "add", "-A")
    _run_git(
        project,
        "commit",
        "-qm",
        f"Add module '{module_name}' from {split_sha}\n\n"
        f"git-subtree-dir: modules/{module_name}\n"
        f"git-subtree-split: {split_sha}",
    )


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

    def verify_ownership(self) -> bool:
        return True


class _PlainLock:
    """A lock double that records acquisition without creating a record."""

    def __init__(self) -> None:
        self.acquired = False
        self.released = False

    def acquire(self) -> None:
        self.acquired = True

    def release(self) -> None:
        self.released = True

    def verify_ownership(self) -> bool:
        return True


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
        _operation_admission.enforce_project_admission(tmp_path, operation="status")


def test_apply_mutation_entry_rechecks_the_update_journal_under_the_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    lock = _JournalWritingLock(project)
    monkeypatch.setattr(
        _apply_lock._advisory_lock,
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
        "    posthog_host: https://eu.i.posthog.com\n"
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
        _apply_lock._advisory_lock,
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
        "    posthog_host: https://eu.i.posthog.com\n"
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

    assert changed is None
    assert config_path.read_text() == original


def test_normalization_snapshot_is_the_written_text_not_a_reread(
    tmp_path: Path,
) -> None:
    """The expected snapshot advances to the exact bytes this run wrote."""
    config_path = tmp_path / "quickscale.yml"
    original = (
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
    config_path.write_text(original)
    qs_config = _config._load_and_validate_config(
        config_path, write_normalized=False, source_text=original
    )

    written = _config._persist_normalized_desired_config(
        config_path, qs_config, expected_source=original
    )

    assert written is not None
    assert written.text == config_path.read_text()
    config_path.write_text(written.text.replace("start: false", "start: true"))
    with pytest.raises(click.ClickException, match="desired configuration changed"):
        _config._read_desired_config_after_lock(config_path, written.text)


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
        "    posthog_host: https://eu.i.posthog.com\n"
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
        "    posthog_host: https://eu.i.posthog.com\n"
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
        "    posthog_host: https://eu.i.posthog.com\n"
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
        "    posthog_host: https://eu.i.posthog.com\n"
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
    """An existing target directory moved at lock time refuses at the root proof."""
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
    assert "changed while apply waited for the lock" in result.output
    assert str(project) in result.output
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

    def find_and_edit(*_args: object, **_kwargs: object) -> tuple[str, None]:
        config_path.write_text(edited)
        return "e" * 40, None

    monkeypatch.setattr(
        _context._module_provenance,
        "find_local_module_ref",
        find_and_edit,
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
    _seed_local_subtree_evidence(project, "backups", repaired_sha)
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
    # Stamp the tracking format a current CLI writes, so no unresolved
    # Railway submission ambiguity belongs to this discard scenario.
    _seeded = LedgerManager(project).load()
    assert _seeded is not None
    LedgerManager(project).save(
        RecoveryLedger(
            git_index_checkpoint=_seeded.git_index_checkpoint,
            railway_deploy_tracking_format=1,
        )
    )
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    ledger_before = ledger_path.read_bytes()
    state_path = project / ".quickscale" / "state.yml"
    state_before = state_path.read_bytes()
    edited = original.replace("start: false", "start: true")

    def find_and_edit(*_args: object, **_kwargs: object) -> tuple[str, None]:
        config_path.write_text(edited)
        return "e" * 40, None

    monkeypatch.setattr(
        _context._module_provenance,
        "find_local_module_ref",
        find_and_edit,
    )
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


# ============================================================================
# lock-continuous generation and publication
# ============================================================================


def test_atomic_probe_runs_after_the_target_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The publication probe never writes inside a destination before its lock."""
    project = tmp_path / "project"
    project.mkdir()
    order: list[str] = []
    lock = _PlainLock()

    monkeypatch.setattr(
        _apply_lock,
        "_acquire_apply_lock",
        lambda _path, *_args: (order.append("lock"), lock)[1],
    )
    monkeypatch.setattr(
        _generation_files,
        "_require_atomic_publication",
        lambda _path: order.append("probe"),
    )
    monkeypatch.setattr(_generation, "_publish_existing_project", lambda *a, **k: None)

    _generation._publish_staged_project(
        SimpleNamespace(),
        project,
        False,
        apply_lock=None,
        admit=None,
        post_generation_check=None,
        pre_publish_check=None,
    )

    assert order == ["lock", "probe"]


def test_cancellation_at_lock_handoff_leaves_it_reacquirable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancellation at the acquisition handoff releases the apply lock."""
    project = tmp_path / "project"
    project.mkdir()
    real_acquire = _AdvisoryLock.acquire
    cancelled: list[int] = []

    def acquire_then_cancel(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        if not cancelled:
            cancelled.append(1)
            raise KeyboardInterrupt
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_then_cancel)

    with pytest.raises(KeyboardInterrupt):
        _apply_lock._acquire_apply_lock(project)

    assert cancelled
    retry = _AdvisoryLock(project, operation="retry")
    retry.acquire()
    try:
        assert retry.is_held_locally
    finally:
        retry.release()


def test_admission_refusal_leaves_stale_entries_untouched(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cleanup waits for locked admission; a refusal preserves stale entries."""
    project = tmp_path / "project"
    project.mkdir()
    probe = project / ".qs-probe-aaaaaaaaaaaaaaaa"
    probe.mkdir()

    def refuse_admission() -> None:
        raise click.ClickException("pending module update")

    monkeypatch.setattr(_generation, "_publish_existing_project", lambda *a, **k: None)

    with pytest.raises(click.ClickException, match="pending module update"):
        _generation._publish_staged_project(
            SimpleNamespace(),
            project,
            False,
            apply_lock=None,
            admit=refuse_admission,
            post_generation_check=None,
            pre_publish_check=None,
        )

    assert probe.is_dir()


def test_fresh_target_replacement_before_cleanup_keeps_its_entries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A successor lock on a replacement target never authorizes its cleanup."""
    target = tmp_path / "proj"
    moved = tmp_path / "proj-moved"

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    def replace_then_lock(project: Path, *_args: object) -> _AdvisoryLock:
        project.rename(moved)
        project.mkdir()
        (project / "sentinel.txt").write_text("keep\n")
        (project / ".qs-probe-aaaaaaaaaaaaaaaa").mkdir()
        lock = _AdvisoryLock(project, operation="successor")
        lock.acquire()
        return lock

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.setattr(
        _generation._apply_lock,
        "_acquire_apply_lock",
        replace_then_lock,
    )

    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _generation._publish_new_target(
            SimpleNamespace(project=SimpleNamespace(slug="proj")),
            target,
            admit=None,
            pre_publish_check=None,
        )

    assert (target / "sentinel.txt").read_text() == "keep\n"
    assert (target / ".qs-probe-aaaaaaaaaaaaaaaa").is_dir()
    assert moved.is_dir()


def test_empty_target_generates_before_locking(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty target cannot carry a journal, so generation runs first."""
    project = tmp_path / "project"
    project.mkdir()
    order: list[str] = []

    monkeypatch.setattr(
        _steps._state,
        "_warn_version_drift_for_apply",
        lambda *_args, **_kwargs: None,
    )

    def _prepare(*_args: object, **_kwargs: object) -> bool:
        order.append("prepare")
        return False

    def _lock(*_args: object, **_kwargs: object) -> object:
        order.append("lock")
        return _PlainLock()

    monkeypatch.setattr(_steps._generation, "_prepare_apply_project", _prepare)
    monkeypatch.setattr(_steps._apply_lock, "_acquire_apply_lock", _lock)
    sequence = Mock()
    monkeypatch.setattr(_steps_lock, "_run_locked_apply_sequence", sequence)

    ctx = SimpleNamespace(
        output_path=project,
        qs_config=object(),
        existing_state=object(),
    )

    _steps._execute_apply_steps(ctx, False, False, False)

    assert order == ["prepare", "lock"]
    sequence.assert_called_once()


def _write_simple_config(path: Path) -> None:
    path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "docker:\n"
        "  start: false\n"
    )


def test_public_apply_retries_past_a_stale_probe_and_staging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A plain retry removes apply-owned stale probe/staging entries."""
    target = tmp_path / "myapp"
    target.mkdir()
    (target / ".quickscale").mkdir()
    (target / ".qs-probe-aaaaaaaaaaaaaaaa").mkdir()
    staged = target / ".qs-publish-bbbbbbbbbbbbbbbb"
    staged.mkdir()
    (staged / ".qs-owner-cccccccccccc").write_text(_VALID_OWNER_TOKEN)
    quarantine = target / ".qs-discard-dddddddddddddddd"
    quarantine.mkdir()
    (quarantine / "copy").write_text("copy\n")
    copy_info = (quarantine / "copy").stat()
    (quarantine / ".qs-owner-eeeeeeeeeeee").write_text(
        f"{_VALID_OWNER_TOKEN}\n{copy_info.st_dev}:{copy_info.st_ino}"
    )
    _write_simple_config(tmp_path / "quickscale.yml")

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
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
    assert (target / "manage.py").exists()
    assert not (target / ".qs-probe-aaaaaaaaaaaaaaaa").exists()
    assert not staged.exists()
    assert not quarantine.exists()


def test_public_apply_names_an_unproven_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unprovable copy stage is named, not treated as generic content."""
    target = tmp_path / "myapp"
    target.mkdir()
    (target / ".quickscale").mkdir()
    (target / "original.txt").write_text("original\n")
    stage = target / ".qs-publish-aaaaaaaaaaaaaaaa"
    stage.mkdir()
    (stage / ".qs-owner-bbbbbbbbbbbb").write_text(_VALID_OWNER_TOKEN)
    (stage / "copy").write_text("foreign\n")
    _write_simple_config(tmp_path / "quickscale.yml")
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
    assert str(stage) in result.output
    assert "could not be proven apply-owned" in result.output
    assert "Use --force" not in result.output
    assert (stage / "copy").read_text() == "foreign\n"


def test_public_apply_refuses_a_symlinked_state_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A symlinked .quickscale is refused before any lock write."""
    referent = tmp_path / "state"
    referent.mkdir()
    (referent / "canary.txt").write_text("canary\n")
    target = tmp_path / "myapp"
    target.mkdir()
    (target / ".quickscale").symlink_to(referent, target_is_directory=True)
    _write_simple_config(tmp_path / "quickscale.yml")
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
    assert "state directory is a symbolic link" in result.output
    assert not (referent / "state.lock").exists()
    assert (referent / "canary.txt").read_text() == "canary\n"


def test_public_apply_refuses_symlinked_state_before_adoption(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The symlink guard runs before context preparation or adoption locking."""
    referent = tmp_path / "state"
    referent.mkdir()
    target = tmp_path / "myapp"
    target.mkdir()
    (target / ".quickscale").symlink_to(referent, target_is_directory=True)
    _write_simple_config(tmp_path / "quickscale.yml")
    monkeypatch.chdir(tmp_path)
    prepared: list[int] = []

    def fail_prepare(*_args: object, **_kwargs: object) -> object:
        prepared.append(1)
        raise AssertionError("apply context was prepared")

    monkeypatch.setattr(_context, "_prepare_apply_context", fail_prepare)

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
    assert "state directory is a symbolic link" in result.output
    assert not prepared
    assert not (referent / "state.lock").exists()


def test_public_apply_holds_the_lock_before_staging_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A competing real lock cannot acquire while apply stages a replacement."""
    project = tmp_path / "myapp"
    project.mkdir()
    _write_simple_config(project / "quickscale.yml")
    (project / "sentinel.txt").write_text("keep\n")
    competing: list[str] = []

    def fake_generate(_config: object, _output: Path) -> bool:
        lock = _AdvisoryLock(project, operation="competing")
        try:
            lock.acquire()
        except _AdvisoryLockContentionError:
            competing.append("blocked")
        else:
            competing.append("acquired")
            lock.release()
        raise click.Abort()

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert competing == ["blocked"]
    assert (project / "sentinel.txt").read_text() == "keep\n"
    assert not (project / "manage.py").exists()


def test_public_apply_does_not_publish_after_a_staging_time_config_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A config edited during staging refuses before the target is replaced."""
    project = tmp_path / "myapp"
    project.mkdir()
    config_path = project / "quickscale.yml"
    _write_simple_config(config_path)
    original = config_path.read_text()
    (project / "sentinel.txt").write_text("keep\n")
    edited = original.replace("start: false", "start: true")

    def fake_generate(_config: object, output: Path) -> bool:
        config_path.write_text(edited)
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "desired configuration changed" in result.output
    assert (project / "sentinel.txt").read_text() == "keep\n"
    assert not (project / "manage.py").exists()
    assert config_path.read_text() == edited
    assert [
        path
        for path in tmp_path.iterdir()
        if path.is_dir() and path.name.startswith("tmp")
    ] == []


def test_public_apply_absent_target_edit_during_render_publishes_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A first render that races a desired-YAML edit leaves no scaffold or Git."""
    target = tmp_path / "myapp"
    config_path = tmp_path / "quickscale.yml"
    _write_simple_config(config_path)
    original = config_path.read_text()
    edited = original.replace("start: false", "start: true")

    def fake_generate(_config: object, output: Path) -> bool:
        config_path.write_text(edited)
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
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
    assert "desired configuration changed" in result.output
    assert not target.exists()
    assert config_path.read_text() == edited


def test_public_apply_refuses_a_pending_recovery_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A non-empty target's pending apply recovery survives a forced apply."""
    project = tmp_path / "myapp"
    project.mkdir()
    _write_simple_config(project / "quickscale.yml")
    (project / "sentinel.txt").write_text("keep\n")
    (project / ".quickscale").mkdir()
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    LedgerManager(project).save(RecoveryLedger(git_index_checkpoint="a" * 40))
    ledger_bytes = ledger_path.read_bytes()
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "pending apply recovery" in result.output.lower()
    assert ledger_path.read_bytes() == ledger_bytes
    assert (project / "sentinel.txt").read_text() == "keep\n"
    assert not (project / "manage.py").exists()


def test_prepare_project_admits_a_target_that_appeared_after_the_check(
    tmp_path: Path,
) -> None:
    """A late-existing target is admitted before any replacement."""
    project = tmp_path / "project"
    project.mkdir()
    (project / ".quickscale").mkdir()
    _seed_update_journal(project)
    ctx = SimpleNamespace(
        existing_state=None,
        output_path=project,
        qs_config=object(),
    )

    with pytest.raises(click.ClickException, match="interrupted module update"):
        _generation._prepare_apply_project(ctx, False)

    assert _update_journal_path(project).exists()
    assert not (project / "manage.py").exists()


def test_git_init_cancellation_releases_the_late_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancellation during Git initialization releases the returned lock."""
    lock = Mock()
    monkeypatch.setattr(
        _generation,
        "_generate_new_project",
        lambda *_args, **_kwargs: lock,
    )
    monkeypatch.setattr(
        _generation._git_ops,
        "_init_git_with_config",
        Mock(side_effect=KeyboardInterrupt),
    )
    ctx = SimpleNamespace(
        existing_state=None,
        qs_config=object(),
        output_path=tmp_path / "proj",
    )

    with pytest.raises(KeyboardInterrupt):
        _generation._prepare_apply_project(ctx, False)

    lock.release.assert_called_once()
    assert ctx.late_apply_lock is None


def test_new_target_admission_refusal_preserves_the_destination(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An admission refusal keeps files another operation wrote in the target."""
    target = tmp_path / "proj"

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    def fake_admit() -> None:
        (target / "sentinel.txt").write_text("keep\n")
        (target / ".quickscale" / "apply-recovery.yml").write_text("ledger\n")
        raise click.ClickException("pending recovery")

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)

    with pytest.raises(click.ClickException, match="pending recovery"):
        _generation._publish_new_target(
            SimpleNamespace(project=SimpleNamespace(slug="proj")),
            target,
            admit=fake_admit,
            pre_publish_check=None,
        )

    assert (target / "sentinel.txt").read_text() == "keep\n"
    assert (target / ".quickscale" / "apply-recovery.yml").read_text() == "ledger\n"
    assert not (target / "manage.py").exists()


def test_new_target_late_arrival_preserves_competing_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A target created during render is refused without removing its files."""
    target = tmp_path / "proj"

    def fake_generate(_config: object, output: Path) -> bool:
        target.mkdir()
        (target / "sentinel.txt").write_text("keep\n")
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)

    with pytest.raises(click.ClickException, match="appeared"):
        _generation._publish_new_target(
            SimpleNamespace(project=SimpleNamespace(slug="proj")),
            target,
            admit=None,
            pre_publish_check=None,
        )

    assert (target / "sentinel.txt").read_text() == "keep\n"
    assert not (target / "manage.py").exists()


def test_new_target_stage_cleanup_cancellation_releases_the_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cancellation during stage cleanup leaves the real lock reacquirable."""
    target = tmp_path / "proj"

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.setattr(
        _generation.shutil,
        "rmtree",
        Mock(side_effect=KeyboardInterrupt),
    )

    with pytest.raises(KeyboardInterrupt):
        _generation._publish_new_target(
            SimpleNamespace(project=SimpleNamespace(slug="proj")),
            target,
            admit=None,
            pre_publish_check=None,
        )

    lock = _AdvisoryLock(target, operation="after-cancel")
    lock.acquire()
    lock.release()


def test_public_apply_refuses_a_symlinked_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A symlinked destination is refused before any lock or publication."""
    real_target = tmp_path / "real"
    real_target.mkdir()
    (tmp_path / "myapp").symlink_to(real_target)
    _write_simple_config(tmp_path / "quickscale.yml")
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
    assert "symbolic link" in result.output
    assert list(real_target.iterdir()) == []


def test_public_apply_refuses_a_target_that_appears_during_render(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A destination created while apply renders is preserved, not replaced."""
    target = tmp_path / "myapp"
    _write_simple_config(tmp_path / "quickscale.yml")

    def fake_generate(_config: object, output: Path) -> bool:
        target.mkdir()
        (target / "sentinel.txt").write_text("keep\n")
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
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
    assert "appeared" in result.output
    assert (target / "sentinel.txt").read_text() == "keep\n"
    assert not (target / "manage.py").exists()


def test_public_apply_refuses_a_journal_created_at_fresh_target_admission(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A journal that appears under a fresh target's lock is refused intact."""
    target = tmp_path / "myapp"
    _write_simple_config(tmp_path / "quickscale.yml")
    journal_path = target / ".quickscale" / "update-journal.yml"
    journal_bytes: list[bytes] = []

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    real_acquire = _AdvisoryLock.acquire

    def acquire_after_journal(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        _seed_update_journal(target)
        journal_bytes.append(journal_path.read_bytes())
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_after_journal)
    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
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
    assert journal_path.read_bytes() == journal_bytes[0]
    assert not (target / "manage.py").exists()


def test_public_apply_holds_the_late_lock_through_git_initialization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The publication lock blocks a contender through Git init and steps."""
    target = tmp_path / "myapp"
    _write_simple_config(tmp_path / "quickscale.yml")
    competing: list[str] = []

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    def record_competitor(project: Path) -> None:
        lock = _AdvisoryLock(project, operation="competing")
        try:
            lock.acquire()
        except _AdvisoryLockContentionError:
            competing.append("blocked")
        else:
            competing.append("acquired")
            lock.release()

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)

    def record_step_competitor(*_args: object, **_kwargs: object) -> None:
        record_competitor(target)

    monkeypatch.setattr(
        _generation._git_ops, "_init_git_with_config", record_competitor
    )
    monkeypatch.setattr(_steps, "_execute_apply_steps_locked", record_step_competitor)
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
    assert competing == ["blocked", "blocked"]
    assert target.exists()


def test_public_apply_restores_originals_after_a_backup_time_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A YAML edit during the backup refuses and restores the originals."""
    project = tmp_path / "myapp"
    project.mkdir()
    config_path = project / "quickscale.yml"
    _write_simple_config(config_path)
    original = config_path.read_text()
    edited = original.replace("start: false", "start: true")
    (project / "sentinel.txt").write_text("keep\n")

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    real_backup = _generation_files._backup_project_items

    def backup_then_edit(
        output: Path,
        backup: Path,
        preserved: str | None,
        verify: object = None,
    ) -> None:
        real_backup(output, backup, preserved, verify=verify)
        config_path.write_text(edited)

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.setattr(_generation_files, "_backup_project_items", backup_then_edit)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "desired configuration changed" in result.output
    assert (project / "sentinel.txt").read_text() == "keep\n"
    assert not (project / "manage.py").exists()
    assert config_path.read_text() == edited


def test_public_apply_retries_without_force_after_an_admission_refusal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refused fresh publication leaves no directory that blocks a retry."""
    target = tmp_path / "myapp"
    config_path = tmp_path / "quickscale.yml"
    _write_simple_config(config_path)
    original = config_path.read_text()
    edited = original.replace("start: false", "start: true")

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    real_acquire = _AdvisoryLock.acquire
    acquisitions: list[int] = []

    def acquire_then_edit(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        acquisitions.append(1)
        if len(acquisitions) == 1:
            config_path.write_text(edited)
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_then_edit)
    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.setattr(_steps, "_execute_apply_steps_locked", Mock())
    monkeypatch.chdir(tmp_path)
    args = [
        "quickscale.yml",
        "--no-docker",
        "--no-modules",
        "--acknowledge-contract-vintage",
        "--yes",
    ]

    first = CliRunner().invoke(apply, args)

    assert first.exit_code != 0
    assert "desired configuration changed" in first.output
    assert not target.exists()
    config_path.write_text(original)

    second = CliRunner().invoke(apply, args)

    assert second.exit_code == 0, second.output
    assert (target / "manage.py").exists()


def test_public_apply_rolls_back_an_interrupted_force_swap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ctrl-C during the staged move restores the originals and frees the lock."""
    project = tmp_path / "myapp"
    project.mkdir()
    _write_simple_config(project / "quickscale.yml")
    (project / "sentinel.txt").write_text("keep\n")

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    def interrupted_move(
        _temp: Path,
        output: Path,
        _preserved: str | None,
        verify: object = None,
    ) -> None:
        del verify
        (output / "partial.txt").write_text("partial\n")
        raise KeyboardInterrupt

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.setattr(
        _generation_files, "_move_staged_project_items", interrupted_move
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert (project / "sentinel.txt").read_text() == "keep\n"
    assert (project / "quickscale.yml").exists()
    # The stub's partial file is not an entry the mover installed or recorded,
    # so rollback preserves it rather than sweeping the destination.
    assert (project / "partial.txt").read_text() == "partial\n"
    assert not (project / "manage.py").exists()
    lock = _AdvisoryLock(project, operation="after-cancel")
    lock.acquire()
    lock.release()


def test_public_apply_refuses_a_replaced_target_after_admission(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A destination moved or replaced at acquisition is never written into."""
    target = tmp_path / "myapp"
    moved = tmp_path / "myapp-moved"
    _write_simple_config(tmp_path / "quickscale.yml")
    replacement = tmp_path / "replacement"
    replacement.mkdir()
    (replacement / "sentinel.txt").write_text("keep\n")

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    real_acquire = _AdvisoryLock.acquire

    def acquire_then_replace(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        target.rename(moved)
        replacement.rename(target)
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_then_replace)
    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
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
    assert "changed while apply prepared" in result.output
    assert (target / "sentinel.txt").read_text() == "keep\n"
    assert not (target / "manage.py").exists()
    assert (moved / ".quickscale" / "state.lock").exists()


def test_public_apply_refuses_a_vanished_legacy_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A legacy ledger that disappears before the lock refuses, not stale-resumes."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    _write_simple_config(project / "quickscale.yml")
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    ledger_path.write_text(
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
                "git_index_checkpoint": "a" * 40,
            },
            sort_keys=False,
        )
    )

    real_acquire = _AdvisoryLock.acquire

    def acquire_then_remove(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        ledger_path.unlink()
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_then_remove)
    monkeypatch.setattr(_steps, "_execute_apply_steps_locked", Mock())
    monkeypatch.chdir(project)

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
    assert "disappeared while apply waited" in result.output
    assert not (project / ".quickscale" / "state.yml").exists()
    assert not ledger_path.exists()


def test_public_apply_refuses_a_replacement_between_staged_moves(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A replacement after the backup is never used for moves or rollback."""
    project = tmp_path / "myapp"
    project.mkdir()
    _write_simple_config(project / "quickscale.yml")
    (project / "sentinel.txt").write_text("keep\n")
    moved = tmp_path / "myapp-moved"
    replacement = tmp_path / "replacement"

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        (output / "second.py").write_text("# second\n")
        return True

    real_backup = _generation_files._backup_project_items

    def backup_then_replace(
        output: Path,
        backup: Path,
        preserved: str | None,
        verify: object = None,
    ) -> None:
        real_backup(output, backup, preserved, verify=verify)
        output.rename(moved)
        replacement.mkdir()
        (replacement / "sentinel.txt").write_text("replacement\n")

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.setattr(_generation_files, "_backup_project_items", backup_then_replace)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "original files remain" in result.output
    assert (replacement / "sentinel.txt").read_text() == "replacement\n"
    assert not (replacement / "manage.py").exists()
    assert not (replacement / "second.py").exists()


def test_public_apply_never_rolls_back_into_a_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An ownership loss during the move leaves the replacement untouched."""
    project = tmp_path / "myapp"
    project.mkdir()
    _write_simple_config(project / "quickscale.yml")
    (project / "sentinel.txt").write_text("keep\n")
    moved = tmp_path / "myapp-moved"
    replacement = tmp_path / "replacement"

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        (output / "second.py").write_text("# second\n")
        return True

    def replace_before_first_move(
        _temp: Path,
        output: Path,
        _preserved: str | None,
        verify: object = None,
    ) -> None:
        del verify
        output.rename(moved)
        replacement.mkdir()
        (replacement / "sentinel.txt").write_text("replacement\n")
        raise click.ClickException("target changed")

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.setattr(
        _generation_files, "_move_staged_project_items", replace_before_first_move
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "original files remain" in result.output
    assert (replacement / "sentinel.txt").read_text() == "replacement\n"
    assert not (replacement / "first.txt").exists()
    assert not (replacement / "manage.py").exists()


def test_new_target_cleanup_preserves_a_replacement_with_an_empty_state_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cleanup is gated on the created directory identity, not its contents."""
    target = tmp_path / "proj"
    moved = tmp_path / "proj-moved"

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    def replace_then_abort(_project: Path, *_args: object) -> object:
        target.rename(moved)
        (target / ".quickscale").mkdir(parents=True)
        raise click.Abort()

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.setattr(
        _generation._apply_lock, "_acquire_apply_lock", replace_then_abort
    )

    with pytest.raises(click.Abort):
        _generation._publish_new_target(
            SimpleNamespace(project=SimpleNamespace(slug="proj")),
            target,
            admit=None,
            pre_publish_check=None,
        )

    assert (target / ".quickscale").is_dir()
    assert not (target / "manage.py").exists()
    assert moved.is_dir()


def test_public_apply_accepts_a_legacy_completion_that_wrote_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A vanished ledger is fine when authoritative state is present."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    _write_simple_config(project / "quickscale.yml")
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    ledger_path.write_text(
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
                "git_index_checkpoint": "a" * 40,
            },
            sort_keys=False,
        )
    )
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_dump(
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

    real_acquire = _AdvisoryLock.acquire

    def acquire_then_complete(lock: _AdvisoryLock) -> object:
        metadata = real_acquire(lock)
        state_path.write_text(state_document)
        ledger_path.unlink()
        return metadata

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_then_complete)
    monkeypatch.setattr(_context, "_context_needs_adoption_refresh", lambda _ctx: False)
    monkeypatch.setattr(_steps, "_execute_apply_steps_locked", Mock())
    monkeypatch.chdir(project)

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
    assert "disappeared while apply waited" not in result.output
    assert state_path.exists()


def test_public_apply_cleans_up_after_losing_fresh_target_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lost fresh-target lock leaves no empty destination that blocks retry."""
    target = tmp_path / "myapp"
    _write_simple_config(tmp_path / "quickscale.yml")

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    real_acquire = _AdvisoryLock.acquire
    acquisitions: list[int] = []

    def acquire_then_lose(lock: _AdvisoryLock) -> object:
        acquisitions.append(1)
        if len(acquisitions) == 1:
            competing = _AdvisoryLock(lock.project_path, operation="competing")
            competing.acquire()
            competing.release()
            raise _AdvisoryLockContentionError("competing owner held the lock")
        return real_acquire(lock)

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_then_lose)
    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.setattr(_steps, "_execute_apply_steps_locked", Mock())
    monkeypatch.chdir(tmp_path)
    args = [
        "quickscale.yml",
        "--no-docker",
        "--no-modules",
        "--acknowledge-contract-vintage",
        "--yes",
    ]

    first = CliRunner().invoke(apply, args)

    assert first.exit_code != 0
    assert not target.exists()

    second = CliRunner().invoke(apply, args)

    assert second.exit_code == 0, second.output
    assert (target / "manage.py").exists()


def test_public_apply_cancellation_at_lock_handoff_leaves_it_reacquirable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fresh-target handoff cancellation publishes nothing and frees the lock."""
    target = tmp_path / "myapp"
    _write_simple_config(tmp_path / "quickscale.yml")

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    real_acquire_apply_lock = _apply_lock._acquire_apply_lock

    def acquire_then_cancel(project: Path, *args: object, **kwargs: object) -> object:
        real_acquire_apply_lock(project, *args, **kwargs)  # type: ignore[arg-type]
        raise KeyboardInterrupt

    monkeypatch.setattr(
        _generation._apply_lock,
        "_acquire_apply_lock",
        acquire_then_cancel,
    )
    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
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

    assert result.exit_code != 0
    assert not (target / "manage.py").exists()
    retry = _AdvisoryLock(target, operation="retry")
    retry.acquire()
    try:
        assert retry.is_held_locally
    finally:
        retry.release()


def test_public_apply_cancellation_at_publication_return_leaves_lock_reacquirable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A publication-return cancellation leaves the completed target lock-free."""
    target = tmp_path / "myapp"
    _write_simple_config(tmp_path / "quickscale.yml")

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    real_generate_new = _generation._generate_new_project

    def generate_then_cancel(*args: object, **kwargs: object) -> object:
        real_generate_new(*args, **kwargs)  # type: ignore[arg-type]
        raise KeyboardInterrupt

    monkeypatch.setattr(_generation, "_generate_new_project", generate_then_cancel)
    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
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

    assert result.exit_code != 0
    assert (target / "manage.py").exists()
    retry = _AdvisoryLock(target, operation="retry")
    retry.acquire()
    try:
        assert retry.is_held_locally
    finally:
        retry.release()


def test_public_apply_retries_after_live_fresh_contention(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A live contender, once released, leaves a destination a plain retry admits."""
    target = tmp_path / "myapp"
    _write_simple_config(tmp_path / "quickscale.yml")

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    real_acquire = _AdvisoryLock.acquire
    contenders: list[_AdvisoryLock] = []
    acquisitions: list[int] = []

    def acquire_with_live_contender(lock: _AdvisoryLock) -> object:
        acquisitions.append(1)
        if len(acquisitions) == 1:
            contender = _AdvisoryLock(lock.project_path, operation="contender")
            real_acquire(contender)
            contenders.append(contender)
        return real_acquire(lock)

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_with_live_contender)
    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.setattr(_steps, "_execute_apply_steps_locked", Mock())
    monkeypatch.chdir(tmp_path)
    args = [
        "quickscale.yml",
        "--no-docker",
        "--no-modules",
        "--acknowledge-contract-vintage",
        "--yes",
    ]

    first = CliRunner().invoke(apply, args)

    assert first.exit_code != 0
    assert contenders
    assert (target / ".quickscale" / "state.lock").exists()
    contenders[0].release()

    second = CliRunner().invoke(apply, args)

    assert second.exit_code == 0, second.output
    assert (target / "manage.py").exists()


def test_public_apply_refuses_a_released_fresh_contender_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A contender's file that outlives its lock is never overwritten."""
    target = tmp_path / "myapp"
    _write_simple_config(tmp_path / "quickscale.yml")

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    real_acquire = _AdvisoryLock.acquire
    acquisitions: list[int] = []

    def acquire_after_contender_wrote(lock: _AdvisoryLock) -> object:
        acquisitions.append(1)
        if len(acquisitions) == 1:
            contender = _AdvisoryLock(lock.project_path, operation="contender")
            real_acquire(contender)
            (target / "manage.py").write_text("competing\n")
            contender.release()
        return real_acquire(lock)

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_after_contender_wrote)
    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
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
    assert "changed while apply prepared" in result.output
    assert (target / "manage.py").read_text() == "competing\n"


def test_public_apply_preserves_a_precreated_empty_target_on_cancel(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A user-created empty destination survives a cancelled render."""
    target = tmp_path / "myapp"
    target.mkdir()
    _write_simple_config(tmp_path / "quickscale.yml")

    def cancelled_generate(_config: object, _output: Path) -> bool:
        raise KeyboardInterrupt

    monkeypatch.setattr(_generation, "_generate_project", cancelled_generate)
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
    assert target.is_dir()
    assert not (target / "manage.py").exists()
    state_dir = target / ".quickscale"
    assert not state_dir.exists() or list(state_dir.iterdir()) == []


def test_public_apply_verifies_lock_at_the_runner_handoff(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A replacement after the gates return is refused before the runner."""
    target = tmp_path / "myapp"
    moved = tmp_path / "myapp-moved"
    replacement = tmp_path / "replacement"
    _write_simple_config(tmp_path / "quickscale.yml")

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    runner = Mock()
    real_gates = _steps_lock._run_locked_apply_gates

    def gates_then_replace(ctx: object, **kwargs: object) -> object:
        result = real_gates(ctx, **kwargs)  # type: ignore[arg-type]
        target.rename(moved)
        replacement.mkdir()
        (replacement / "sentinel.txt").write_text("keep\n")
        return result

    monkeypatch.setattr(_steps_lock, "_run_locked_apply_gates", gates_then_replace)
    monkeypatch.setattr(_steps, "_execute_apply_steps_locked", runner)
    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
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
    assert "changed while apply prepared" in result.output
    assert (replacement / "sentinel.txt").read_text() == "keep\n"
    assert not (replacement / "manage.py").exists()
    runner.assert_not_called()


def test_no_overwrite_install_refuses_an_existing_destination(
    tmp_path: Path,
) -> None:
    """The installing operation itself refuses a late destination entry."""
    staging = tmp_path / "stage" / "proj"
    staging.mkdir(parents=True)
    (staging / "manage.py").write_text("generated\n")
    target = tmp_path / "target"
    target.mkdir()
    (target / "manage.py").write_text("competing\n")

    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _generation_files._move_staged_project_items(staging, target, frozenset())

    assert (target / "manage.py").read_text() == "competing\n"
    assert (staging / "manage.py").exists()


def test_public_apply_refuses_content_arriving_at_a_bookkeeping_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A bookkeeping-only target that gains project content is refused."""
    target = tmp_path / "myapp"
    (target / ".quickscale").mkdir(parents=True)
    _write_simple_config(tmp_path / "quickscale.yml")

    real_acquire = _AdvisoryLock.acquire
    acquisitions: list[int] = []

    def acquire_after_contender_content(lock: _AdvisoryLock) -> object:
        acquisitions.append(1)
        if len(acquisitions) == 1:
            contender = _AdvisoryLock(lock.project_path, operation="contender")
            real_acquire(contender)
            _write_simple_config(target / "quickscale.yml")
            (target / "manage.py").write_text("competing\n")
            contender.release()
        return real_acquire(lock)

    monkeypatch.setattr(_AdvisoryLock, "acquire", acquire_after_contender_content)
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
    assert "changed while apply waited" in result.output
    assert (target / "manage.py").read_text() == "competing\n"


def test_public_apply_refuses_content_arriving_during_confirmation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The pre-confirmation empty decision survives a contender's late write."""
    target = tmp_path / "myapp"
    (target / ".quickscale").mkdir(parents=True)
    _write_simple_config(tmp_path / "quickscale.yml")

    def confirm_after_contender_wrote(*_args: object, **_kwargs: object) -> bool:
        _write_simple_config(target / "quickscale.yml")
        (target / "manage.py").write_text("competing\n")
        return False

    monkeypatch.setattr(_apply_support, "_confirm_apply", confirm_after_contender_wrote)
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
    assert "changed while apply waited" in result.output
    assert (target / "manage.py").read_text() == "competing\n"


def test_installed_cleanup_skips_a_replacement_file(tmp_path: Path) -> None:
    """Cleanup uses the installed identity, not a same-named replacement."""
    installed_path = tmp_path / "manage.py"
    installed_path.write_text("installed\n")
    identity = (
        installed_path.stat().st_dev,
        installed_path.stat().st_ino,
    )
    replacement = tmp_path / "replacement"
    replacement.write_text("replacement\n")
    installed_path.unlink()
    replacement.rename(installed_path)

    _generation_files._remove_installed_entries([(installed_path, identity, False)])

    assert installed_path.read_text() == "replacement\n"


def test_public_apply_restores_originals_without_deleting_new_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pre-move refusal restores the backup and preserves later files."""
    project = tmp_path / "myapp"
    project.mkdir()
    config_path = project / "quickscale.yml"
    _write_simple_config(config_path)
    original = config_path.read_text()
    edited = original.replace("start: false", "start: true")
    (project / "sentinel.txt").write_text("keep\n")

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    real_backup = _generation_files._backup_project_items

    def backup_then_add(
        output: Path,
        backup: Path,
        preserved: str | None,
        verify: object = None,
    ) -> None:
        real_backup(output, backup, preserved, verify=verify)
        (output / "notes.txt").write_text("operator notes\n")
        (output / ".quickscale" / "apply-recovery.yml").write_text("ledger\n")
        config_path.write_text(edited)

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.setattr(_generation_files, "_backup_project_items", backup_then_add)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "desired configuration changed" in result.output
    assert (project / "sentinel.txt").read_text() == "keep\n"
    assert (project / "notes.txt").read_text() == "operator notes\n"
    assert (project / ".quickscale" / "apply-recovery.yml").read_text() == "ledger\n"
    assert not (project / "manage.py").exists()


def test_install_interruption_after_link_is_cleaned_up(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancellation between linking and recording leaves no partial file."""
    staging = tmp_path / "stage" / "proj"
    staging.mkdir(parents=True)
    (staging / "manage.py").write_text("generated\n")
    target = tmp_path / "target"
    target.mkdir()

    real_link = _generation_files.os.link

    def link_then_interrupt(source: object, dest: object) -> None:
        real_link(source, dest)
        raise KeyboardInterrupt

    monkeypatch.setattr(_generation_files.os, "link", link_then_interrupt)

    with pytest.raises(KeyboardInterrupt):
        _generation_files._move_staged_project_items(staging, target, frozenset())

    assert not (target / "manage.py").exists()


def test_restore_without_overwrite_refuses_a_collision(tmp_path: Path) -> None:
    """Restore does not overwrite a file added after the backup."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "notes.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    (target / "notes.txt").write_text("new\n")

    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _generation_files._restore_backup_items(backup, target, no_overwrite=True)

    assert (target / "notes.txt").read_text() == "new\n"
    assert (backup / "notes.txt").read_text() == "original\n"


def test_public_apply_does_not_replace_a_file_added_during_render(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A plain apply with a config refuses a contender's late file."""
    project = tmp_path / "myapp"
    project.mkdir()
    _write_simple_config(project / "quickscale.yml")

    def fake_generate(_config: object, output: Path) -> bool:
        (project / "manage.py").write_text("competing\n")
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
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
    assert "changed while apply prepared" in result.output
    assert (project / "manage.py").read_text() == "competing\n"


def test_forced_swap_cancellation_preserves_late_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancelled move restores originals and leaves later files alone."""
    project = tmp_path / "myapp"
    project.mkdir()
    _write_simple_config(project / "quickscale.yml")
    (project / "sentinel.txt").write_text("keep\n")

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    real_backup = _generation_files._backup_project_items

    def backup_then_add(
        output: Path,
        backup: Path,
        preserved: str | None,
        verify: object = None,
    ) -> None:
        real_backup(output, backup, preserved, verify=verify)
        (output / "notes.txt").write_text("operator notes\n")
        (output / ".quickscale" / "apply-recovery.yml").write_text("ledger\n")

    def interrupted_move(
        _temp: Path,
        _output: Path,
        _preserved: str | None,
        verify: object = None,
    ) -> None:
        del verify
        raise KeyboardInterrupt

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.setattr(_generation_files, "_backup_project_items", backup_then_add)
    monkeypatch.setattr(
        _generation_files, "_move_staged_project_items", interrupted_move
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--no-docker",
            "--no-modules",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert (project / "sentinel.txt").read_text() == "keep\n"
    assert (project / "notes.txt").read_text() == "operator notes\n"
    assert (project / ".quickscale" / "apply-recovery.yml").read_text() == "ledger\n"
    assert not (project / "manage.py").exists()


def test_fresh_lock_handoff_cancellation_releases_the_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cancellation after publication returns releases the pending lock."""
    target = tmp_path / "myapp"
    _write_simple_config(tmp_path / "quickscale.yml")

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    real_prepare = _generation._prepare_apply_project

    def prepare_then_interrupt(*args: object, **kwargs: object) -> bool:
        real_prepare(*args, **kwargs)  # type: ignore[arg-type]
        raise KeyboardInterrupt

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.setattr(_generation, "_prepare_apply_project", prepare_then_interrupt)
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
    lock = _AdvisoryLock(target, operation="after-cancel")
    lock.acquire()
    lock.release()


def test_restore_preserves_directory_permissions(tmp_path: Path) -> None:
    """No-overwrite restore keeps a backed-up directory's mode."""
    backup = tmp_path / "backup"
    backup.mkdir()
    private_dir = backup / "private"
    private_dir.mkdir(mode=0o700)
    (private_dir / "secret.txt").write_text("secret\n")
    target = tmp_path / "target"
    target.mkdir()

    _generation_files._restore_backup_items(backup, target, no_overwrite=True)

    restored = target / "private"
    assert (restored / "secret.txt").read_text() == "secret\n"
    assert stat.S_IMODE(restored.stat().st_mode) == 0o700


def _seed_removal_record(project: Path, module: str = "auth") -> None:
    """Create one owner-only removal record with a move and a copy preimage."""
    from quickscale_cli.commands import _remove_recovery

    (project / ".dockerignore").write_text(".quickscale/remove-recovery/\n")
    module_dir = project / "modules" / module
    module_dir.mkdir(parents=True)
    (module_dir / "__init__.py").write_text("")
    (project / ".quickscale").mkdir(exist_ok=True)
    _remove_recovery.begin(
        project,
        module=module,
        project_package="myapp",
        targets=[
            ("module-dir", f"modules/{module}", "move"),
            ("state-yml", ".quickscale/state.yml", "copy"),
        ],
    )


@pytest.mark.parametrize("operation", ["apply", "update", "deploy"])
def test_admission_refuses_a_pending_removal(
    operation: str,
    tmp_path: Path,
) -> None:
    """Every mutator that does not own the removal record refuses it."""
    _seed_removal_record(tmp_path)

    with pytest.raises(click.ClickException, match="interrupted removal"):
        _operation_admission.enforce_project_admission(tmp_path, operation=operation)


def test_remove_admission_allows_its_own_module_and_refuses_another(
    tmp_path: Path,
) -> None:
    """Only the recorded module may continue its interrupted removal."""
    _seed_removal_record(tmp_path)

    _operation_admission.enforce_project_admission(
        tmp_path, operation="remove", module="auth"
    )

    with pytest.raises(click.ClickException, match="interrupted removal of module"):
        _operation_admission.enforce_project_admission(
            tmp_path, operation="remove", module="blog"
        )


def test_remove_admission_refuses_a_pending_update_journal(tmp_path: Path) -> None:
    """A removal never races the update resume that restores its baseline."""
    _seed_update_journal(tmp_path)

    with pytest.raises(click.ClickException, match="interrupted module update"):
        _operation_admission.enforce_project_admission(
            tmp_path, operation="remove", module="auth"
        )


def test_remove_admission_refuses_a_pending_apply_ledger(tmp_path: Path) -> None:
    """A removal never runs while an interrupted apply owns the project."""
    _seed_apply_recovery(tmp_path)

    with pytest.raises(click.ClickException, match="interrupted apply"):
        _operation_admission.enforce_project_admission(
            tmp_path, operation="remove", module="auth"
        )


def test_admission_refuses_a_malformed_removal_record(tmp_path: Path) -> None:
    """A record that cannot be read blocks every mutator."""
    store = tmp_path / ".quickscale" / "remove-recovery"
    store.mkdir(parents=True)
    (store / "record.yml").write_text("version: '1'\n")

    with pytest.raises(click.ClickException, match="interrupted removal"):
        _operation_admission.enforce_project_admission(tmp_path, operation="apply")
