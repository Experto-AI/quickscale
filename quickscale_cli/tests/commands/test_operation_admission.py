"""Under-lock admission checks for apply and update recovery records (SA505)."""

from __future__ import annotations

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
from quickscale_cli.commands import (
    _config,
    _module_shared,
    _context,
    _module_update,
    _module_update_guard,
    _operation_admission,
    _steps,
)
from quickscale_cli.commands._module_update_journal import (
    _ModuleUpdateTarget,
    _update_journal_path,
    _write_update_journal,
)
from quickscale_cli.commands.apply_command import apply
from quickscale_cli.commands._module_update import update as update_command
from quickscale_core.apply import (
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


def test_update_refuses_an_unreadable_apply_recovery(tmp_path: Path) -> None:
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "apply-recovery.yml").mkdir()

    with pytest.raises(click.ClickException, match="Failed to load"):
        _operation_admission.enforce_project_admission(tmp_path, operation="update")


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

    monkeypatch.setattr(
        _module_shared,
        "_validate_module_not_exists",
        _after_guard,
    )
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
