"""Coverage for the journaled module-set update transaction."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

import click
import pytest
import yaml
from click.testing import CliRunner

from quickscale_core import __version__ as CORE_VERSION
from quickscale_core.generator.runtime_pins import QS_CORE_PIN
from quickscale_core.manifest import ProjectContractStep
from quickscale_core.project_state_manager import ProjectStateManager
from quickscale_core.schema.state_schema import StateManager
from quickscale_cli.commands import _context
from quickscale_cli.commands import _module_embed
from quickscale_cli.commands import _module_update
from quickscale_cli.commands import _module_update_io
import quickscale_cli.commands._module_update_finalize as _module_update_finalize

import quickscale_cli.utils._dependency_io as _dependency_io
import quickscale_cli.utils._dependency_write as _dependency_write
from quickscale_cli.commands import _module_update_helpers
from quickscale_cli.commands import _module_update_wheel_cache
from quickscale_cli.commands import _module_update_ownership
import quickscale_cli.commands.contract_vintage as contract_vintage
from quickscale_cli.commands import _module_update_guard
import quickscale_cli.commands._module_update_seal as _module_update_seal
from quickscale_cli.commands import _module_update_journal as journal
import quickscale_cli.commands._module_update_journal_model as journal_model
import quickscale_cli.commands._module_update_journal_staging as journal_staging
from quickscale_cli.commands._module_shared import _validate_update_environment
from quickscale_cli.commands._module_update import (
    _run_update_under_lock,
    update,
)
from quickscale_cli.commands._module_update_journal import (
    _ModuleUpdateTarget,
    _UpdateJournalError,
)
from quickscale_cli.commands._module_update_target import _SealedDeliveryProof

_REAL_MISSING_REQUIRED = _module_update._missing_required_module_error

# This suite drives real git/poetry subprocess pipelines whose wall time
# scales with hosted load; its timeout budget sits above the unit lane's
# 120s hang guard.
pytestmark = pytest.mark.timeout(600)

_MODULES = ("backups", "notifications")
_PREFIX = "modules"


class _SimulatedKill(BaseException):
    """A hard interruption that bypasses the handled-failure rollback."""


@pytest.fixture(autouse=True)
def _stub_module_content_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fixtures embed modules without a real subtree history."""
    monkeypatch.setattr(
        _module_update_guard,
        "_collect_module_content_drift",
        lambda state, project_path: [],
    )


@pytest.fixture(autouse=True)
def _stub_finalize_seal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep transaction-recovery fixtures independent of candidate seal verification."""

    # These fixtures isolate interruption and receipt ownership, including
    # with synthetic commits. Real final-tree comparisons run in the
    # ownership, local-changes and migrated-shape probes.
    def _proven(
        _project: Path,
        target: _ModuleUpdateTarget,
        _journal: journal._UpdateJournal,
        *,
        remote: str,
    ) -> _SealedDeliveryProof:
        return _SealedDeliveryProof(target.name, True)

    monkeypatch.setattr(_module_update_finalize, "_prove_sealed_delivery", _proven)


def _git(project: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _write_project(tmp_path: Path) -> Path:
    """Create a two-module generated project as a real git repository."""
    project = tmp_path / "project"
    project.mkdir()
    (project / "myapp" / "settings").mkdir(parents=True)
    (project / "myapp" / "__init__.py").write_text("")
    (project / "myapp" / "settings" / "__init__.py").write_text("")
    (project / "myapp" / "settings" / "modules.py").write_text("# managed\n")
    (project / "myapp" / "urls_modules.py").write_text("# managed urls\n")
    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\npython = "^3.14"\n'
    )
    (project / ".gitignore").write_text(".quickscale/*.lock\n*.bak\n")
    (project / "quickscale.yml").write_text(
        "\n".join(
            [
                'version: "1"',
                "project:",
                "  slug: myapp",
                "  package: myapp",
                "  theme: showcase_react",
                "modules:",
                *[f"  {name}: {{}}" for name in _MODULES],
                "docker:",
                "  start: false",
                "",
            ]
        )
    )
    state_dir = project / ".quickscale"
    state_dir.mkdir()
    (state_dir / "state.yml").write_text(
        yaml.dump(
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
                    name: {
                        "name": name,
                        "version": "0.88.0",
                        "commit_sha": "c" * 40,
                        "embedded_at": "2025-01-01T00:00:00",
                        "prefix": f"{_PREFIX}/{name}",
                        "branch": f"splits/{name}-module",
                        "installed_at": "2025-01-01",
                        "options": {},
                    }
                    for name in _MODULES
                },
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    for name in _MODULES:
        module_dir = project / _PREFIX / name
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text(
            f'name: {name}\nversion: "{CORE_VERSION}"\n'
        )
        (module_dir / "pulled.py").write_text("# old content\n")
    for command in (
        ["init", "-q"],
        ["config", "user.name", "Test User"],
        ["config", "user.email", "test@example.invalid"],
        ["add", "-A"],
        ["commit", "-qm", "baseline"],
    ):
        _git(project, *command)
    return project


def _commit_pull(project: Path, prefix: str) -> str:
    """Mirror the transport commit a real ``git subtree pull`` creates."""
    module_name = prefix.rsplit("/", 1)[-1]
    (project / prefix / "module.yml").write_text(
        f'name: {module_name}\nversion: "{CORE_VERSION}"\n'
    )
    (project / prefix / "pulled.py").write_text("# updated content\n")
    _git(project, "add", "-A", "--", prefix)
    _git(project, "commit", "-qm", f"subtree pull {module_name}")
    return "updated"


def _pull_side_effect(project: Path, *, kill_on: str | None = None, probe=None):
    def _pull(prefix: str, remote: str, branch: str, squash: bool) -> str:
        del remote, branch, squash
        module_name = prefix.rsplit("/", 1)[-1]
        if kill_on == module_name:
            raise _SimulatedKill
        if probe is not None:
            probe(project)
        return _commit_pull(project, prefix)

    return _pull


def _fake_content_matcher(
    project: Path,
    target: _ModuleUpdateTarget,
    recorded_digests: tuple[str, ...] = (),
    pre_update_head: str = "",
    remote: str = "",
) -> bool:
    """The fake pulls write this marker instead of a real split commit."""
    del recorded_digests, pre_update_head, remote
    return (
        project / _PREFIX / target.name / "pulled.py"
    ).read_text() == "# updated content\n"


def _journal_present_with_the_set(project: Path) -> None:
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    assert {target.name for target in recorded.targets} == set(_MODULES)
    assert recorded.pre_update_head


def _state_save_spy() -> tuple[object, list[object]]:
    calls: list[object] = []
    real_save = ProjectStateManager.save_state

    def _save(self, state, **kwargs):
        calls.append(state)
        real_save(self, state, **kwargs)

    return _save, calls


def _invoke_update(project: Path, monkeypatch: pytest.MonkeyPatch, *args: str):
    monkeypatch.chdir(project)
    with patch("click.confirm", return_value=True):
        return CliRunner().invoke(update, ["--no-preview", *args])


def test_update_journals_the_set_writes_state_once_and_commits_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _write_project(tmp_path)
    spy, save_calls = _state_save_spy()

    with (
        patch(
            "quickscale_core.utils.git_repo.resolve_remote_ref",
            return_value="a" * 40,
        ),
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            side_effect=_pull_side_effect(project, probe=_journal_present_with_the_set),
        ),
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(ProjectStateManager, "save_state", spy),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code == 0, result.output
    assert journal._update_journal_path(project).exists() is False
    assert len(save_calls) == 1

    state = StateManager(project).load()
    assert state is not None
    for name in _MODULES:
        assert state.modules[name].version == CORE_VERSION
        assert state.modules[name].commit_sha == "a" * 40
        assert state.modules[name].branch == f"splits/{name}-module"
        assert (
            project / _PREFIX / name / "module.yml"
        ).read_text() == f'name: {name}\nversion: "{CORE_VERSION}"\n'

    messages = _git(project, "log", "--pretty=%s").splitlines()
    assert messages.count("chore(modules): update installed modules") == 1
    assert not any(
        message.startswith("chore(modules): update ")
        and message != "chore(modules): update installed modules"
        for message in messages
    )
    assert _git(project, "status", "--porcelain") == ""
    committed = _git(project, "show", "--name-only", "--format=", "HEAD").split()
    assert "update-journal.yml" not in committed


def test_killed_update_resumes_to_one_coherent_set(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    state = ProjectStateManager(project).load_state()
    assert state is not None

    with (
        patch(
            "quickscale_core.utils.git_repo.resolve_remote_ref",
            return_value="a" * 40,
        ),
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            side_effect=_pull_side_effect(project, kill_on=_MODULES[1]),
        ),
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
    ):
        with pytest.raises(_SimulatedKill):
            _run_update_under_lock(
                state,
                project,
                no_preview=True,
                confirm_contract_adoption=False,
                allow_local_changes=False,
            )

    # The journal survives a hard interruption; the first module's transport
    # commit is at HEAD while state still describes the old set.
    assert journal._update_journal_path(project).exists()
    interrupted = StateManager(project).load()
    assert interrupted is not None
    assert interrupted.modules[_MODULES[0]].commit_sha == "c" * 40
    assert (
        project / _PREFIX / _MODULES[0] / "pulled.py"
    ).read_text() == "# updated content\n"
    assert (
        project / _PREFIX / _MODULES[1] / "pulled.py"
    ).read_text() == "# old content\n"

    spy, save_calls = _state_save_spy()
    resumed_state = ProjectStateManager(project).load_state()
    assert resumed_state is not None
    with (
        patch(
            "quickscale_core.utils.git_repo.resolve_remote_ref",
            return_value="a" * 40,
        ),
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            side_effect=_pull_side_effect(project),
        ),
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
        patch.object(ProjectStateManager, "save_state", spy),
    ):
        outcome = _run_update_under_lock(
            resumed_state,
            project,
            no_preview=True,
            confirm_contract_adoption=False,
            allow_local_changes=False,
        )

    assert outcome.failed_modules == []
    assert journal._update_journal_path(project).exists() is False
    assert len(save_calls) == 1
    final_state = StateManager(project).load()
    assert final_state is not None
    for name in _MODULES:
        assert final_state.modules[name].version == CORE_VERSION
        assert final_state.modules[name].commit_sha == "a" * 40
        assert (project / _PREFIX / name / "pulled.py").read_text() == (
            "# updated content\n"
        )
    assert _git(project, "status", "--porcelain") == ""
    messages = _git(project, "log", "--pretty=%s").splitlines()
    assert messages.count("chore(modules): update installed modules") == 1


def test_resume_reloads_state_after_a_crash_between_the_state_write_and_commit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The restored state, not the interrupted run's state, drives the rerun.

    A crash after ``state.yml`` was written but before the set commit leaves
    a journal plus a new state file over mixed content.  Recovery restores
    both files; the flow must reload state before the hand-edit guard judges
    the restored tree.
    """
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    # Simulate the interrupted run: one pull landed and state.yml was saved
    # for the whole set before the process died.  The real finalize records
    # the digest of every tracking file it rewrites, so the resume can prove
    # this write is the transaction's own.
    _commit_pull(project, f"{_PREFIX}/backups")
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    for name in _MODULES:
        state_document["modules"][name]["version"] = CORE_VERSION
        state_document["modules"][name]["commit_sha"] = "a" * 40
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    _module_update_ownership._record_update_journal_outputs(
        project, [".quickscale/state.yml"]
    )
    _module_update_finalize._record_update_journal_state_intent(
        project, journal._digest_bytes(state_path.read_bytes())
    )

    state = ProjectStateManager(project).load_state()
    assert state is not None
    with (
        patch(
            "quickscale_core.utils.git_repo.resolve_remote_ref",
            return_value="a" * 40,
        ),
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            side_effect=_pull_side_effect(project),
        ),
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        outcome = _run_update_under_lock(
            state,
            project,
            no_preview=True,
            confirm_contract_adoption=False,
            allow_local_changes=False,
        )

    assert outcome.failed_modules == []
    final_state = StateManager(project).load()
    assert final_state is not None
    for name in _MODULES:
        assert final_state.modules[name].version == CORE_VERSION
        assert final_state.modules[name].commit_sha == "a" * 40
        assert (project / _PREFIX / name / "pulled.py").read_text() == (
            "# updated content\n"
        )
    assert journal._update_journal_path(project).exists() is False


def test_public_update_resumes_with_recorded_transaction_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public CLI recovers before the ordinary clean-tree gate refuses."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    targets = tuple(
        _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
        for name in _MODULES
    )
    journal._write_update_journal(
        project, pre_update_head=pre_update_head, targets=targets
    )
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    state_document["modules"][_MODULES[0]]["version"] = "0.89.1"
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\npython = "^3.14"\n# interrupted\n'
    )
    # A managed output the interrupted regeneration created before its commit:
    # Git reports it as an individual untracked file, not a collapsed dir.
    (project / ".github").mkdir()
    (project / ".github" / "quickscale-ci-env").write_text("POSTHOG_API_KEY=ph_test\n")
    # The finalize records each path it writes; only recorded content may be
    # restored away by the resume.
    _module_update_ownership._record_update_journal_outputs(
        project,
        [
            ".quickscale/state.yml",
            "pyproject.toml",
            ".github/quickscale-ci-env",
        ],
    )
    _module_update_finalize._record_update_journal_state_intent(
        project, journal._digest_bytes(state_path.read_bytes())
    )

    with (
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            side_effect=_pull_side_effect(project),
        ),
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code == 0, result.output
    assert journal._update_journal_path(project).exists() is False
    state = StateManager(project).load()
    assert state is not None
    for name in _MODULES:
        assert state.modules[name].version == CORE_VERSION
        assert state.modules[name].commit_sha == "a" * 40
    assert _git(project, "status", "--porcelain") == ""


def _write_two_split_branches(
    tmp_path: Path,
) -> tuple[Path, dict[str, str], dict[str, str]]:
    """Create a bare remote with one sealed-shape branch per fixture module."""
    remote = tmp_path / "remote.git"
    subprocess.run(
        ["git", "init", "-q", "--bare", str(remote)], check=True, capture_output=True
    )
    initials: dict[str, str] = {}
    targets: dict[str, str] = {}
    for name in _MODULES:
        work = tmp_path / f"work-{name}"
        work.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=work, check=True, capture_output=True)
        _git(work, "config", "user.name", "Test User")
        _git(work, "config", "user.email", "test@example.invalid")
        _git(work, "checkout", "-b", f"splits/{name}-module")
        (work / "module.yml").write_text(f'name: {name}\nversion: "{CORE_VERSION}"\n')
        (work / "pulled.py").write_text("# old content\n")
        (work / "pyproject.toml").write_text(
            f'[project]\nname = "quickscale-module-{name}"\n'
            f'version = "{CORE_VERSION}"\nrequires-python = ">=3.14,<3.15"\n\n'
            '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
            'quickscale-core = {path = "../../quickscale_core"}\n'
        )
        _git(work, "add", "-A")
        _git(work, "commit", "-qm", "initial module content")
        initials[name] = _git(work, "rev-parse", "HEAD")
        _git(work, "push", "-q", str(remote), f"splits/{name}-module")
        (work / "pulled.py").write_text("# updated content\n")
        _git(work, "add", "-A")
        _git(work, "commit", "-qm", "updated module content")
        targets[name] = _git(work, "rev-parse", "HEAD")
        _git(work, "push", "-q", str(remote), f"splits/{name}-module")
    return remote, initials, targets


def _write_real_project(tmp_path: Path, remote: Path, initials: dict[str, str]) -> Path:
    """Create a project whose module subtrees came from the split remote."""
    from quickscale_core.utils.git_subtree import run_git_subtree_add

    project = _write_project(tmp_path)
    for name in _MODULES:
        shutil.rmtree(project / _PREFIX / name)
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "prepare for subtree add")
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    for name in _MODULES:
        run_git_subtree_add(
            prefix=f"{_PREFIX}/{name}",
            remote=str(remote),
            branch=initials[name],
            squash=True,
            path=project,
        )
        state_document["modules"][name]["commit_sha"] = initials[name]
        state_document["modules"][name]["version"] = "0.88.0"
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "embedded module baseline")
    return project


def test_real_subtree_resume_skips_completed_pulls_and_finishes_the_set(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A completed subtree pull is not re-pulled; the remaining one is."""
    from quickscale_core.utils.git_subtree import run_git_subtree_pull

    remote, initials, targets = _write_two_split_branches(tmp_path)
    project = _write_real_project(tmp_path, remote, initials)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(
                name, CORE_VERSION, f"splits/{name}-module", targets[name]
            )
            for name in _MODULES
        ),
    )
    # Simulate the interrupted run: the first module's real subtree pull committed,
    # never ran, and state.yml still describes the old set.
    run_git_subtree_pull(
        prefix=f"{_PREFIX}/backups",
        remote=str(remote),
        branch=targets["backups"],
        squash=True,
        path=project,
    )
    assert (
        project / _PREFIX / _MODULES[0] / "pulled.py"
    ).read_text() == "# updated content\n"

    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch("click.confirm", return_value=True),
    ):
        monkeypatch.chdir(project)
        result = CliRunner().invoke(
            update, ["--no-preview", "--acknowledge-contract-vintage"]
        )

    assert result.exit_code == 0, result.output
    # The completed pull is still at its target and was not reverted; the
    # remaining module reached the same target through a real subtree pull.
    for name in _MODULES:
        assert (project / _PREFIX / name / "pulled.py").read_text() == (
            "# updated content\n"
        )
    state = StateManager(project).load()
    assert state is not None
    for name in _MODULES:
        assert state.modules[name].commit_sha == targets[name]
        assert state.modules[name].version == CORE_VERSION
    assert journal._update_journal_path(project).exists() is False
    assert _git(project, "status", "--porcelain") == ""


def test_resume_keeps_a_pull_that_preserves_the_dependency_pin(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A real pull that keeps the committed pin is owned, not refused."""
    from quickscale_core.utils.git_subtree import run_git_subtree_pull

    remote, initials, targets = _write_two_split_branches(tmp_path)
    project = _write_real_project(tmp_path, remote, initials)
    assert _module_embed._sync_module_dependencies(
        project, {name: {} for name in _MODULES}
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "dependency pins")
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(
                name, CORE_VERSION, f"splits/{name}-module", targets[name]
            )
            for name in _MODULES
        ),
    )
    run_git_subtree_pull(
        prefix=f"{_PREFIX}/backups",
        remote=str(remote),
        branch=targets["backups"],
        squash=True,
        path=project,
    )
    pinned = f'quickscale-core = "{QS_CORE_PIN}"'
    assert pinned in (project / _PREFIX / "backups" / "pyproject.toml").read_text()
    assert (
        project / _PREFIX / "backups" / "pulled.py"
    ).read_text() == "# updated content\n"

    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
        patch("click.confirm", return_value=True),
    ):
        monkeypatch.chdir(project)
        result = CliRunner().invoke(
            update, ["--no-preview", "--acknowledge-contract-vintage"]
        )

    assert result.exit_code == 0, result.output
    assert journal._update_journal_path(project).exists() is False
    for name in _MODULES:
        assert pinned in (project / _PREFIX / name / "pyproject.toml").read_text()
    assert _git(project, "status", "--porcelain") == ""


def test_resume_refuses_an_operator_edit_when_only_the_squash_commit_remains(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pruned split object does not let an operator module edit through."""
    from quickscale_core.utils.git_subtree import run_git_subtree_pull

    remote, initials, targets = _write_two_split_branches(tmp_path)
    project = _write_real_project(tmp_path, remote, initials)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    target_specs = tuple(
        _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", targets[name])
        for name in _MODULES
    )
    journal._write_update_journal(
        project, pre_update_head=pre_update_head, targets=target_specs
    )
    run_git_subtree_pull(
        prefix=f"{_PREFIX}/backups",
        remote=str(remote),
        branch=targets["backups"],
        squash=True,
        path=project,
    )
    (project / _PREFIX / "backups" / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = {path = "../../operator-core"}\n'
    )
    _git(project, "add", "-A", "--", f"{_PREFIX}/backups")
    _git(project, "commit", "-qm", "operator dependency edit")

    clone = tmp_path / "clone"
    subprocess.run(
        ["git", "clone", "-q", "--no-local", str(project), str(clone)],
        check=True,
        capture_output=True,
    )
    journal._write_update_journal(
        clone, pre_update_head=pre_update_head, targets=target_specs
    )

    with (
        patch.object(
            _module_update, "_MODULE_UPDATE_REMOTE", str(tmp_path / "no-remote")
        ),
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
    ):
        result = _invoke_update(clone, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code != 0
    assert "holds content other than its pre-update baseline" in result.output
    mock_pull.assert_not_called()
    assert (
        "../../operator-core"
        in (clone / _PREFIX / "backups" / "pyproject.toml").read_text()
    )
    assert journal._update_journal_path(clone).exists()


def test_resume_refuses_unrelated_staged_work_before_restoring(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Operator work outside the transaction is never committed by recovery."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    (project / "operator-note.txt").write_text("keep me\n")
    _git(project, "add", "--", "operator-note.txt")

    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code != 0
    assert "Uncommitted changes block the interrupted update's resume" in result.output
    mock_pull.assert_not_called()
    assert _git(project, "rev-parse", "HEAD") == pre_update_head
    assert "operator-note.txt" in _git(project, "diff", "--cached", "--name-only")
    assert (project / "operator-note.txt").read_text() == "keep me\n"
    assert journal._update_journal_path(project).exists()


def test_resume_refuses_a_committed_dependency_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A dependency commit after the interruption is preserved, not reverted."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\npython = "^3.14"\nrequests = "^2.32"\n'
    )
    _git(project, "add", "pyproject.toml")
    _git(project, "commit", "-qm", "operator adds a dependency")
    operator_head = _git(project, "rev-parse", "HEAD")

    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code != 0
    assert "not part of its recorded transaction" in result.output
    assert "pyproject.toml" in result.output
    mock_pull.assert_not_called()
    assert _git(project, "rev-parse", "HEAD") == operator_head
    assert "requests" in (project / "pyproject.toml").read_text()
    assert journal._update_journal_path(project).exists()


def test_resume_refuses_an_uncommitted_dependency_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unrecorded dependency edit is refused instead of restored away."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\npython = "^3.14"\nrequests = "^2.32"\n'
    )

    with patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull:
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code != 0
    assert "Uncommitted changes block the interrupted update's resume" in result.output
    assert "pyproject.toml" in result.output
    mock_pull.assert_not_called()
    assert "requests" in (project / "pyproject.toml").read_text()
    assert _git(project, "rev-parse", "HEAD") == pre_update_head
    assert journal._update_journal_path(project).exists()


def test_resume_refuses_a_staged_dependency_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A staged-only dependency edit is not discarded by the restore either."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    pyproject = project / "pyproject.toml"
    baseline = pyproject.read_text()
    pyproject.write_text(
        '[tool.poetry.dependencies]\npython = "^3.14"\nrequests = "^2.32"\n'
    )
    _git(project, "add", "pyproject.toml")
    pyproject.write_text(baseline)

    with patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull:
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code != 0
    assert "Uncommitted changes block the interrupted update's resume" in result.output
    assert "pyproject.toml" in result.output
    mock_pull.assert_not_called()
    assert pyproject.read_text() == baseline
    assert _git(project, "diff", "--cached", "--name-only") == "pyproject.toml"
    assert journal._update_journal_path(project).exists()


def test_resume_refuses_a_committed_module_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A module commit after the interruption is preserved, not restored."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    edited = project / _PREFIX / _MODULES[0] / "pulled.py"
    edited.write_text("# operator change\n")
    _git(project, "add", "-A", "--", f"{_PREFIX}/{_MODULES[0]}")
    _git(project, "commit", "-qm", "operator edits a module")
    operator_head = _git(project, "rev-parse", "HEAD")

    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code != 0
    assert "holds content other than its pre-update baseline" in result.output
    mock_pull.assert_not_called()
    assert edited.read_text() == "# operator change\n"
    assert _git(project, "rev-parse", "HEAD") == operator_head
    assert journal._update_journal_path(project).exists()


def test_resume_accepts_a_recorded_module_rewrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dependency sync's module pyproject rewrite is the transaction's output."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    # The interrupted run's pulls landed, dependency sync rewrote the first
    # module's pyproject.toml, and the set commit was staged before the
    # process died.
    for name in _MODULES:
        (project / _PREFIX / name / "pulled.py").write_text("# updated content\n")
    _git(project, "add", "-A", "--", _PREFIX)
    _git(project, "commit", "-qm", "subtree pulls")
    rewritten = project / _PREFIX / _MODULES[0] / "pyproject.toml"
    rewritten.write_text('[tool.poetry.dependencies]\nquickscale-core = "^0.90"\n')
    _git(project, "add", "--", f"{_PREFIX}/{_MODULES[0]}/pyproject.toml")
    _module_update_ownership._record_update_journal_outputs(
        project, [f"{_PREFIX}/{_MODULES[0]}"]
    )

    with (
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code == 0, result.output
    assert journal._update_journal_path(project).exists() is False
    assert rewritten.exists()
    assert _git(project, "status", "--porcelain") == ""


def _write_real_split_module(tmp_path: Path, name: str, *, pulled: str) -> str:
    """Create a split-shaped module commit and return its SHA."""
    work = tmp_path / f"split-{name}"
    work.mkdir()
    _git(work, "init", "-q")
    _git(work, "config", "user.name", "Test User")
    _git(work, "config", "user.email", "test@example.invalid")
    _git(work, "checkout", "-q", "-b", f"splits/{name}-module")
    (work / "module.yml").write_text(f'name: {name}\nversion: "{CORE_VERSION}"\n')
    (work / "pulled.py").write_text(pulled)
    (work / "pyproject.toml").write_text(
        f'[project]\nname = "quickscale-module-{name}"\n'
        f'version = "{CORE_VERSION}"\nrequires-python = ">=3.14,<3.15"\n\n'
        '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        'quickscale-core = {path = "../../quickscale_core"}\n'
    )
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", f"split {name}")
    return _git(work, "rev-parse", "HEAD")


def test_resume_runs_real_dependency_sync_and_refuses_an_unrecorded_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real sync rewrite resumes; an unrecorded path change is preserved."""
    project = _write_project(tmp_path)
    for name in _MODULES:
        (project / _PREFIX / name / "pyproject.toml").write_text(
            f'[project]\nname = "quickscale-module-{name}"\n'
            f'version = "{CORE_VERSION}"\nrequires-python = ">=3.14,<3.15"\n\n'
            '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
            'quickscale-core = {path = "../../quickscale_core"}\n'
        )
    _git(project, "add", "-A", "--", _PREFIX)
    _git(project, "commit", "-qm", "module pyproject baselines")
    pre_update_head = _git(project, "rev-parse", "HEAD")
    targets = {
        name: _write_real_split_module(tmp_path, name, pulled="# updated content\n")
        for name in _MODULES
    }
    for name, target in targets.items():
        _git(project, "fetch", str(tmp_path / f"split-{name}"), target)
    recorded_journal = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(
                name, CORE_VERSION, f"splits/{name}-module", targets[name]
            )
            for name in _MODULES
        ),
    )
    for name in _MODULES:
        (project / _PREFIX / name / "pulled.py").write_text("# updated content\n")
        _git(project, "add", "-A", "--", f"{_PREFIX}/{name}")
        _git(project, "commit", "-qm", f"subtree pull {name}")

    state = ProjectStateManager(project).load_state()
    assert state is not None
    with patch(
        "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
        return_value=False,
    ):
        outcome = _module_update._finalize_update_set(
            project,
            state,
            [
                _ModuleUpdateTarget(
                    name, CORE_VERSION, f"splits/{name}-module", targets[name]
                )
                for name in _MODULES
            ],
            confirm_contract_adoption=False,
            transaction_id=recorded_journal.transaction_id,
        )
    assert outcome.lock_failed is True
    synced: dict[str, str] = {}
    for name in _MODULES:
        path = project / _PREFIX / name / "pyproject.toml"
        synced[name] = path.read_text()
        assert "quickscale-core = " in synced[name]
        assert "../../quickscale_core" not in synced[name]

    # An unrecorded operator path change is refused and preserved.
    (project / _PREFIX / _MODULES[0] / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = {path = "../../operator-core"}\n'
    )
    with patch.object(
        _module_update, "_missing_required_module_error", return_value=None
    ):
        refused = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")
    assert refused.exit_code != 0
    assert "Uncommitted changes block the interrupted update's resume" in (
        refused.output
    )
    assert (
        "../../operator-core"
        in (project / _PREFIX / _MODULES[0] / "pyproject.toml").read_text()
    )
    assert journal._update_journal_path(project).exists()

    (project / _PREFIX / _MODULES[0] / "pyproject.toml").write_text(synced[_MODULES[0]])
    with (
        patch(
            "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code == 0, result.output
    assert journal._update_journal_path(project).exists() is False
    for name in _MODULES:
        assert (
            "../../quickscale_core"
            not in (project / _PREFIX / name / "pyproject.toml").read_text()
        )
    assert _git(project, "status", "--porcelain") == ""


def test_journal_dirty_paths_refuses_an_ignored_module_file(
    tmp_path: Path,
) -> None:
    """An ignored file under a module tree would be deleted by its restore."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    (project / _PREFIX / _MODULES[0] / "operator.bak").write_text("keep me\n")

    recorded = journal._load_update_journal(project)
    assert recorded is not None
    assert _module_update._journal_dirty_paths(project, recorded, "myapp") == [
        f"{_PREFIX}/{_MODULES[0]}/operator.bak"
    ]


def test_journal_temp_file_is_not_operator_work(tmp_path: Path) -> None:
    """A half-written journal temp file does not block the resume."""
    assert journal.UPDATE_JOURNAL_TEMP_RELATIVE_PATH.as_posix() == (
        ".quickscale/update-journal.tmp"
    )
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    (project / journal.UPDATE_JOURNAL_TEMP_RELATIVE_PATH).write_text("partial\n")

    recorded = journal._load_update_journal(project)
    assert recorded is not None
    assert _module_update._journal_dirty_paths(project, recorded, "myapp") == []


def test_local_guard_refusal_never_creates_a_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pre-pull guard refusal leaves apply reachable on every retry."""
    project = _write_project(tmp_path)
    (project / "quickscale.yml").write_text(
        "\n".join(
            [
                'version: "1"',
                "project:",
                "  slug: myapp",
                "  package: myapp",
                "  theme: showcase_react",
                "modules:",
                f"  {_MODULES[0]}: {{}}",
                "docker:",
                "  start: false",
                "",
            ]
        )
    )

    _git(project, "add", "quickscale.yml")
    _git(project, "commit", "-qm", "desired state removes a module")

    with patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull:
        first = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")
        second = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert first.exit_code != 0
    assert second.exit_code != 0
    assert "no longer includes this installed module" in first.output
    assert "no longer includes this installed module" in second.output
    assert journal._update_journal_path(project).exists() is False
    mock_pull.assert_not_called()


def test_target_only_required_module_is_fetched_before_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A requirement present only in the target refuses before the journal.

    The seal can equal the branch tip, in which case preflight has no reason
    to fetch the target object; the requirement check must fetch it itself
    instead of silently treating the target manifest as absent.
    """
    remote, initials, targets = _write_two_split_branches(tmp_path)
    work = tmp_path / "work-backups"
    (work / "module.yml").write_text(
        f'name: backups\nversion: "{CORE_VERSION}"\nrequired_modules:\n  - storage\n'
    )
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "target requires storage")
    targets["backups"] = _git(work, "rev-parse", "HEAD")
    _git(work, "push", "-q", str(remote), "splits/backups-module")

    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    state = ProjectStateManager(project).load_state()
    assert state is not None
    plans = {
        name: _module_update_seal._UpdateSealPlan(
            module=name,
            version=CORE_VERSION,
            tag=f"splits/{name}-module/{CORE_VERSION}",
            tag_sha=targets[name],
            branch=f"splits/{name}-module",
            branch_sha=targets[name],
        )
        for name in _MODULES
    }

    with patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)):
        error = _REAL_MISSING_REQUIRED(project, state, plans)

    assert error is not None
    assert "'backups' requires 'storage'" in error
    target_check = subprocess.run(
        ["git", "cat-file", "-e", f"{targets['backups']}^{{commit}}"],
        cwd=project,
        capture_output=True,
        check=False,
    )
    assert target_check.returncode == 0


def test_crash_after_the_set_commit_clears_the_journal_without_redoing_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An already-committed transaction is recognized, not restored again."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    for name in _MODULES:
        state_document["modules"][name]["version"] = CORE_VERSION
        state_document["modules"][name]["commit_sha"] = "a" * 40
        (project / _PREFIX / name / "pulled.py").write_text("# updated content\n")
    state_document["project"]["adopted_contract_steps"] = ["sa-test-adoption"]
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    _git(project, "add", "-A", "--", "modules", ".quickscale/state.yml")
    _git(
        project,
        "commit",
        "-qm",
        "chore(modules): update installed modules"
        f"\n\nQS-Update-Transaction: {recorded.transaction_id}",
    )
    set_head = _git(project, "rev-parse", "HEAD")
    commit_count = int(_git(project, "rev-list", "--count", "HEAD"))

    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code == 0, result.output
    assert journal._update_journal_path(project).exists() is False
    assert _git(project, "rev-parse", "HEAD") == set_head
    assert int(_git(project, "rev-list", "--count", "HEAD")) == commit_count
    mock_pull.assert_not_called()
    final_state = StateManager(project).load()
    assert final_state is not None
    assert final_state.project.adopted_contract_steps == ["sa-test-adoption"]


def test_committed_set_with_a_later_output_change_refuses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A later commit that changes a recorded output is not the transaction's set."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    lock_path = project / "poetry.lock"
    lock_path.write_text("transaction lock\n")
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    for name in _MODULES:
        state_document["modules"][name]["version"] = CORE_VERSION
        state_document["modules"][name]["commit_sha"] = "a" * 40
        (project / _PREFIX / name / "pulled.py").write_text("# updated content\n")
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    journal._record_update_journal_intents(
        project, {"poetry.lock": journal._digest_bytes(b"transaction lock\n")}
    )
    journal._append_update_journal_outputs(
        project, {"poetry.lock": journal._digest_bytes(b"original lock\n")}
    )
    journal._append_update_journal_outputs(
        project, {"poetry.lock": journal._digest_bytes(b"transaction lock\n")}
    )
    _git(project, "add", "-A", "--", "modules", ".quickscale/state.yml", "poetry.lock")
    _git(
        project,
        "commit",
        "-qm",
        "chore(modules): update installed modules"
        f"\n\nQS-Update-Transaction: {recorded.transaction_id}",
    )
    journal._set_update_journal_phase(project, journal.PHASE_COMMITTED)
    lock_path.write_text("original lock\n")
    _git(project, "add", "poetry.lock")
    _git(project, "commit", "-qm", "operator reverts the lockfile")
    operator_head = _git(project, "rev-parse", "HEAD")

    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code != 0
    assert "records a committed set" in result.output
    mock_pull.assert_not_called()
    assert _git(project, "rev-parse", "HEAD") == operator_head
    assert lock_path.read_text() == "original lock\n"
    assert journal._update_journal_path(project).exists()


def test_lost_committed_receipt_with_a_failed_final_image_refuses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A proved set commit still refuses when its final image no longer proves it."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    lock_path = project / "poetry.lock"
    lock_path.write_text("transaction lock\n")
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    for name in _MODULES:
        state_document["modules"][name]["version"] = CORE_VERSION
        state_document["modules"][name]["commit_sha"] = "a" * 40
        (project / _PREFIX / name / "pulled.py").write_text("# updated content\n")
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    journal._record_update_journal_intents(
        project, {"poetry.lock": journal._digest_bytes(b"transaction lock\n")}
    )
    journal._append_update_journal_outputs(
        project, {"poetry.lock": journal._digest_bytes(b"original lock\n")}
    )
    journal._append_update_journal_outputs(
        project, {"poetry.lock": journal._digest_bytes(b"transaction lock\n")}
    )
    _git(project, "add", "-A", "--", "modules", ".quickscale/state.yml", "poetry.lock")
    _git(
        project,
        "commit",
        "-qm",
        "chore(modules): update installed modules"
        f"\n\nQS-Update-Transaction: {recorded.transaction_id}",
    )
    journal._set_update_journal_phase(project, journal.PHASE_FINISHING)
    lock_path.write_text("original lock\n")
    _git(project, "add", "poetry.lock")
    _git(project, "commit", "-qm", "operator reverts the lockfile")
    operator_head = _git(project, "rev-parse", "HEAD")

    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code != 0
    assert "set commit exists" in result.output
    mock_pull.assert_not_called()
    assert _git(project, "rev-parse", "HEAD") == operator_head
    assert lock_path.read_text() == "original lock\n"
    assert journal._update_journal_path(project).exists()


def test_lost_committed_receipt_with_a_state_mode_change_refuses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A mode-only commit after the set commit refuses the completed proof."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    for name in _MODULES:
        state_document["modules"][name]["version"] = CORE_VERSION
        state_document["modules"][name]["commit_sha"] = "a" * 40
        (project / _PREFIX / name / "pulled.py").write_text("# updated content\n")
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    journal._append_update_journal_outputs(
        project,
        {".quickscale/state.yml": journal._digest_bytes(state_path.read_bytes())},
    )
    _git(project, "add", "-A", "--", "modules", ".quickscale/state.yml")
    _git(
        project,
        "commit",
        "-qm",
        "chore(modules): update installed modules"
        f"\n\nQS-Update-Transaction: {recorded.transaction_id}",
    )
    journal._set_update_journal_phase(project, journal.PHASE_FINISHING)
    state_path.chmod(0o755)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "operator chmods state")
    operator_head = _git(project, "rev-parse", "HEAD")

    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code != 0
    assert "set commit exists" in result.output
    mock_pull.assert_not_called()
    assert _git(project, "rev-parse", "HEAD") == operator_head
    assert journal._update_journal_path(project).exists()


def _completed_wheel_set(tmp_path: Path) -> tuple[Path, Path]:
    """Create a committed set with an uncommitted local-wheel output."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    wheel = (
        project / ".quickscale" / "wheels" / "quickscale_core-0.90.0-py3-none-any.whl"
    )
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"wheel bytes\n")
    wheel_relative = wheel.relative_to(project).as_posix()
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    for name in _MODULES:
        state_document["modules"][name]["version"] = CORE_VERSION
        state_document["modules"][name]["commit_sha"] = "a" * 40
        (project / _PREFIX / name / "pulled.py").write_text("# updated content\n")
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    journal._append_update_journal_outputs(
        project, {wheel_relative: journal._digest_bytes(b"wheel bytes\n")}
    )
    _git(project, "add", "-A", "--", "modules", ".quickscale/state.yml")
    _git(
        project,
        "commit",
        "-qm",
        "chore(modules): update installed modules"
        f"\n\nQS-Update-Transaction: {recorded.transaction_id}",
    )
    journal._set_update_journal_phase(project, journal.PHASE_COMMITTED)
    return project, wheel


def _run_completed_wheel_update(project: Path, monkeypatch: pytest.MonkeyPatch):
    """Run the public update against a completed wheel set."""
    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")
    return result, mock_pull


def test_completed_set_with_a_wheel_cache_output_clears(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An uncommitted wheel-cache output that matches its image does not block."""
    project, _wheel = _completed_wheel_set(tmp_path)

    result, mock_pull = _run_completed_wheel_update(project, monkeypatch)

    assert result.exit_code == 0, result.output
    mock_pull.assert_not_called()
    assert journal._update_journal_path(project).exists() is False


def test_completed_set_with_a_missing_wheel_cache_output_refuses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A recorded wheel that disappeared refuses the completed proof."""
    project, wheel = _completed_wheel_set(tmp_path)
    wheel.unlink()

    result, mock_pull = _run_completed_wheel_update(project, monkeypatch)

    assert result.exit_code != 0
    assert "records a committed set" in result.output
    mock_pull.assert_not_called()
    assert journal._update_journal_path(project).exists()


def test_completed_set_with_a_changed_wheel_cache_output_refuses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A recorded wheel whose bytes changed refuses the completed proof."""
    project, wheel = _completed_wheel_set(tmp_path)
    wheel.write_bytes(b"changed wheel bytes\n")

    result, mock_pull = _run_completed_wheel_update(project, monkeypatch)

    assert result.exit_code != 0
    assert "records a committed set" in result.output
    mock_pull.assert_not_called()
    assert journal._update_journal_path(project).exists()


def test_outputs_proof_checks_an_ignored_env_intent(tmp_path: Path) -> None:
    """An ignored wiring publication is proved by its recorded final image."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    gitignore = project / ".gitignore"
    existing_ignore = gitignore.read_text() if gitignore.exists() else ""
    gitignore.write_text(existing_ignore + "\n.env\n")
    env_path = project / ".env"
    env_path.write_text("SEED=1\n")
    assert (
        subprocess.run(
            ["git", "check-ignore", "-q", ".env"],
            cwd=project,
            check=False,
        ).returncode
        == 0
    )
    journal._record_update_journal_intents(
        project, {".env": journal._digest_bytes(b"SEED=1\n")}
    )
    (project / "marker.txt").write_text("set\n")
    _git(project, "add", "-A", "--", "marker.txt")
    _git(
        project,
        "commit",
        "-qm",
        "chore(modules): update installed modules"
        f"\n\nQS-Update-Transaction: {recorded.transaction_id}",
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    assert _module_update._journal_outputs_prove_set(project, recorded)

    env_path.write_text("SEED=2\n")

    assert not _module_update._journal_outputs_prove_set(project, recorded)


def test_outputs_proof_checks_a_directory_mode(tmp_path: Path) -> None:
    """A directory output is proved by the set commit's Git tree."""
    project = _write_project(tmp_path)
    managed = project / "myapp" / "quickscale_managed"
    managed.mkdir()
    (managed / "child.py").write_text("# child\n")
    pre_update_head = _git(project, "rev-parse", "HEAD")
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    journal._append_update_journal_outputs(
        project,
        {"myapp/quickscale_managed": _module_update_ownership._path_digest(managed)},
    )
    _git(project, "add", "-A", "--", "myapp/quickscale_managed")
    _git(
        project,
        "commit",
        "-qm",
        "chore(modules): update installed modules"
        f"\n\nQS-Update-Transaction: {recorded.transaction_id}",
    )
    live = journal._load_update_journal(project)
    assert live is not None
    assert _module_update._journal_outputs_prove_set(project, live)

    (managed / "child.py").chmod(0o755)
    _git(project, "add", "--", "myapp/quickscale_managed/child.py")
    _git(project, "commit", "-qm", "operator chmods a managed child")

    assert not _module_update._journal_outputs_prove_set(project, live)


def test_outputs_proof_accepts_a_tracked_deletion(tmp_path: Path) -> None:
    """A set commit's tracked deletion is final; a stale intent cannot revive it."""
    project = _write_project(tmp_path)
    managed = project / "myapp" / "quickscale_managed"
    managed.mkdir()
    (managed / "child.py").write_text("# child\n")
    _git(project, "add", "-A", "--", "myapp/quickscale_managed")
    _git(project, "commit", "-qm", "managed baseline")
    pre_update_head = _git(project, "rev-parse", "HEAD")
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    journal._record_update_journal_intents(
        project,
        {"myapp/quickscale_managed": _module_update_ownership._path_digest(managed)},
    )
    shutil.rmtree(managed)
    _git(project, "add", "-A", "--", "myapp/quickscale_managed")
    _git(
        project,
        "commit",
        "-qm",
        "chore(modules): update installed modules"
        f"\n\nQS-Update-Transaction: {recorded.transaction_id}",
    )
    live = journal._load_update_journal(project)
    assert live is not None
    assert _module_update._journal_outputs_prove_set(project, live)

    managed.mkdir()
    (managed / "child.py").write_text("# resurrected\n")

    assert not _module_update._journal_outputs_prove_set(project, live)

    shutil.rmtree(managed)
    os.symlink("missing-target", managed)

    assert not _module_update._journal_outputs_prove_set(project, live)


def test_completed_set_with_a_later_region_change_refuses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A later change to a managed region is not the transaction's set."""
    project = _write_project(tmp_path)
    makefile = project / "Makefile"
    makefile.write_text(
        "USER_LINE := keep\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := new\n"
        "# End QuickScale module make targets\n"
    )
    _git(project, "add", "Makefile")
    _git(project, "commit", "-qm", "managed region")
    pre_update_head = _git(project, "rev-parse", "HEAD")
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    for name in _MODULES:
        state_document["modules"][name]["version"] = CORE_VERSION
        state_document["modules"][name]["commit_sha"] = "a" * 40
        (project / _PREFIX / name / "pulled.py").write_text("# updated content\n")
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    journal._record_update_journal_intents(
        project, {"Makefile": journal._digest_bytes(makefile.read_bytes())}
    )
    _git(project, "add", "-A", "--", "modules", ".quickscale/state.yml", "Makefile")
    _git(
        project,
        "commit",
        "-qm",
        "chore(modules): update installed modules"
        f"\n\nQS-Update-Transaction: {recorded.transaction_id}",
    )
    journal._set_update_journal_phase(project, journal.PHASE_COMMITTED)
    makefile.write_text(
        "USER_LINE := keep\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := reverted\n"
        "# End QuickScale module make targets\n"
    )
    _git(project, "add", "Makefile")
    _git(project, "commit", "-qm", "operator reverts the managed block")
    operator_head = _git(project, "rev-parse", "HEAD")

    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code != 0
    assert "records a committed set" in result.output
    mock_pull.assert_not_called()
    assert _git(project, "rev-parse", "HEAD") == operator_head
    assert journal._update_journal_path(project).exists()


def test_resume_recovers_when_state_was_deleted_mid_restoration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing state.yml does not turn a pending recovery into a no-op."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    (project / ".quickscale" / "state.yml").unlink()

    with (
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            side_effect=_pull_side_effect(project),
        ),
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code == 0, result.output
    assert "No modules installed" not in result.output
    assert (project / ".quickscale" / "state.yml").exists()
    assert journal._update_journal_path(project).exists() is False
    final_state = StateManager(project).load()
    assert final_state is not None
    for name in _MODULES:
        assert final_state.modules[name].commit_sha == "a" * 40
    assert _git(project, "status", "--porcelain") == ""


def test_noop_transaction_is_not_mistaken_for_an_already_committed_set(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A no-op update still finalizes its adoption instead of short-circuiting."""
    project = _write_project(tmp_path)
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    for name in _MODULES:
        state_document["modules"][name]["commit_sha"] = "a" * 40
        (project / _PREFIX / name / "pulled.py").write_text("# updated content\n")
    state_document["project"].pop("adopted_contract_steps", None)
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    _git(project, "add", "-A", "--", "modules", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "already at target")
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )

    monkeypatch.setattr(
        contract_vintage,
        "load_declared_project_steps",
        lambda: (
            ProjectContractStep(
                id="fixture-test-informational",
                minimum="0.89.0",
                title="Temporary informational step",
                step_class="informational",
                manual_adoption_steps=["Adopt the change."],
            ),
        ),
    )

    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        result = _invoke_update(project, monkeypatch, "--confirm-contract-adoption")

    assert result.exit_code == 0, result.output
    assert "already completed" not in result.output
    mock_pull.assert_not_called()
    assert journal._update_journal_path(project).exists() is False
    assert _git(project, "rev-parse", "HEAD") != pre_update_head
    final_state = StateManager(project).load()
    assert final_state is not None
    assert final_state.project.adopted_contract_steps


def test_malformed_journal_fails_closed_before_any_pull(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    (project / ".quickscale" / "update-journal.yml").write_text("modules: [\n")
    state = ProjectStateManager(project).load_state()
    assert state is not None

    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        pytest.raises(_UpdateJournalError),
    ):
        _run_update_under_lock(
            state,
            project,
            no_preview=True,
            confirm_contract_adoption=False,
            allow_local_changes=False,
        )

    mock_pull.assert_not_called()
    assert (project / ".quickscale" / "update-journal.yml").exists()


def test_malformed_target_manifest_refuses_before_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A target manifest that cannot be validated fails closed."""
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    (project / "module.yml").write_text("required_modules: [\n")
    _git(project, "add", "module.yml")
    _git(project, "commit", "-qm", "malformed target manifest")
    target = _git(project, "rev-parse", "HEAD")
    state = ProjectStateManager(project).load_state()
    assert state is not None
    plan = _module_update_seal._UpdateSealPlan(
        module=_MODULES[0],
        version=CORE_VERSION,
        tag=f"splits/{_MODULES[0]}-module/{CORE_VERSION}",
        tag_sha=target,
        branch=f"splits/{_MODULES[0]}-module",
        branch_sha=target,
    )

    error = _REAL_MISSING_REQUIRED(project, state, {_MODULES[0]: plan})

    assert error is not None
    assert "not valid YAML" in error
    assert journal._update_journal_path(project).exists() is False


def test_guard_refusal_for_option_drift_never_creates_a_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Desired/applied option drift refuses before the journal on every retry."""
    project = _write_project(tmp_path)
    (project / "quickscale.yml").write_text(
        "\n".join(
            [
                'version: "1"',
                "project:",
                "  slug: myapp",
                "  package: myapp",
                "  theme: showcase_react",
                "modules:",
                f"  {_MODULES[0]}:",
                "    retention_days: 7",
                f"  {_MODULES[1]}: {{}}",
                "docker:",
                "  start: false",
                "",
            ]
        )
    )
    _git(project, "add", "quickscale.yml")
    _git(project, "commit", "-qm", "desired option drift")

    with patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull:
        first = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")
        second = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert first.exit_code != 0
    assert second.exit_code != 0
    assert "Local desired state differs from applied module options" in first.output
    assert journal._update_journal_path(project).exists() is False
    mock_pull.assert_not_called()


def test_guard_allows_required_host_cutover_drift(tmp_path: Path) -> None:
    """Supplying a newly required host (and dropping a retired key) passes."""
    from quickscale_cli.commands._module_update_guard import (
        _check_local_pre_pull_guard,
    )
    from quickscale_core.schema.state_schema import parse_state_document

    project = tmp_path / "myapp"
    project.mkdir()
    # The pre-upgrade embedded manifest carries no required_when: the host
    # only became required in the current release.
    embedded = project / "modules" / "analytics"
    embedded.mkdir(parents=True)
    current_manifest = (
        Path(__file__).resolve().parents[3]
        / "quickscale_modules"
        / "analytics"
        / "module.yml"
    ).read_text()
    old_manifest = current_manifest.replace(
        "        required_when:\n          enabled: true\n          debug: false\n", ""
    ).replace('version: "0.91.0"', 'version: "0.90.0"')
    assert "required_when" not in old_manifest
    (embedded / "module.yml").write_text(old_manifest)
    (project / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  analytics:\n"
        "    posthog_host: https://eu.i.posthog.com\n"
        "docker:\n"
        "  start: false\n"
    )
    state = parse_state_document(
        {
            "version": "1",
            "project": {
                "slug": "myapp",
                "package": "myapp",
                "theme": "showcase_react",
            },
            "modules": {
                "analytics": {
                    "version": "0.90.0",
                    "options": {"posthog_host_env_var": "POSTHOG_HOST"},
                }
            },
        }
    )

    # The retired key is dropped at state load; the only remaining drift is
    # the newly required host, which the guard lets the update reconcile.
    assert (
        _check_local_pre_pull_guard(project, "analytics", state.modules["analytics"])
        is True
    )

    # Finalize persists the reconciled host into applied state.
    from quickscale_cli.commands._module_update_finalize import (
        _reconcile_required_cutover_options,
    )

    _reconcile_required_cutover_options(project, state)
    assert state.modules["analytics"].options["posthog_host"] == (
        "https://eu.i.posthog.com"
    )

    # Moving an already-configured host (the env-override cutover) also passes.
    us_state = parse_state_document(
        {
            "version": "1",
            "project": {
                "slug": "myapp",
                "package": "myapp",
                "theme": "showcase_react",
            },
            "modules": {
                "analytics": {
                    "version": "0.90.0",
                    "options": {
                        "posthog_host": "https://us.i.posthog.com",
                        "posthog_host_env_var": "POSTHOG_HOST",
                    },
                }
            },
        }
    )
    assert (
        _check_local_pre_pull_guard(project, "analytics", us_state.modules["analytics"])
        is True
    )

    # Clearing an obsolete host while analytics ends disabled also passes,
    # and finalize drops the obsolete value from applied state.
    (project / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  analytics:\n"
        "    enabled: false\n"
        "docker:\n"
        "  start: false\n"
    )
    disabled_state = parse_state_document(
        {
            "version": "1",
            "project": {
                "slug": "myapp",
                "package": "myapp",
                "theme": "showcase_react",
            },
            "modules": {
                "analytics": {
                    "version": "0.90.0",
                    "options": {
                        "enabled": False,
                        "posthog_host": "https://posthog.example.com/ingest",
                    },
                }
            },
        }
    )
    assert (
        _check_local_pre_pull_guard(
            project, "analytics", disabled_state.modules["analytics"]
        )
        is True
    )
    _reconcile_required_cutover_options(project, disabled_state)
    assert "posthog_host" not in disabled_state.modules["analytics"].options

    # A host still present in desired state is retained while disabled, so
    # the following update still compares equal instead of refusing drift.
    retained_state = parse_state_document(
        {
            "version": "1",
            "project": {
                "slug": "myapp",
                "package": "myapp",
                "theme": "showcase_react",
            },
            "modules": {
                "analytics": {
                    "version": "0.90.0",
                    "options": {
                        "enabled": False,
                        "posthog_host": "https://eu.i.posthog.com",
                    },
                }
            },
        }
    )
    (project / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  analytics:\n"
        "    enabled: false\n"
        "    posthog_host: https://eu.i.posthog.com\n"
        "docker:\n"
        "  start: false\n"
    )
    assert (
        _check_local_pre_pull_guard(
            project, "analytics", retained_state.modules["analytics"]
        )
        is True
    )
    _reconcile_required_cutover_options(project, retained_state)
    assert retained_state.modules["analytics"].options["posthog_host"] == (
        "https://eu.i.posthog.com"
    )
    assert (
        _check_local_pre_pull_guard(
            project, "analytics", retained_state.modules["analytics"]
        )
        is True
    )

    # Ordinary option drift still refuses.
    (project / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  analytics:\n"
        "    posthog_host: https://eu.i.posthog.com\n"
        "    exclude_staff: true\n"
        "docker:\n"
        "  start: false\n"
    )
    assert (
        _check_local_pre_pull_guard(project, "analytics", state.modules["analytics"])
        is False
    )


def test_apply_refuses_while_an_update_journal_is_pending(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project = _write_project(tmp_path)
    (project / ".quickscale" / "update-journal.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "pre_update_head": "b" * 40,
                "modules": [
                    {
                        "name": "auth",
                        "version": CORE_VERSION,
                        "branch": "splits/auth-module",
                        "commit_sha": "a" * 40,
                    }
                ],
            }
        )
    )

    with pytest.raises(click.Abort):
        _context._enforce_apply_contract_vintage_preflight(
            project / "quickscale.yml",
            project,
            acknowledged=False,
        )

    assert "interrupted module update" in capsys.readouterr().err.lower()


def test_deploy_refuses_while_an_update_journal_is_pending(tmp_path: Path) -> None:
    project = _write_project(tmp_path)
    (project / ".quickscale" / "update-journal.yml").write_text("{}")

    from quickscale_cli.commands.deployment_commands import railway

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.chdir(project)
        result = CliRunner().invoke(railway, [])

    assert result.exit_code != 0
    assert "interrupted module update" in result.output.lower()


def test_update_environment_defers_to_the_pending_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    (project / ".quickscale" / "update-journal.yml").write_text("{}")

    # The journal owns its dirty paths; the resume path validates them under
    # the lock instead of the ordinary clean-tree gate.
    (project / "other-untracked.txt").write_text("dirty\n")
    _validate_update_environment()

    (project / ".quickscale" / "update-journal.yml").unlink()
    with pytest.raises(Exception):
        _validate_update_environment()


def test_journal_round_trip_and_closed_schema(tmp_path: Path) -> None:
    targets = (
        _ModuleUpdateTarget("auth", CORE_VERSION, "splits/auth-module", "a" * 40),
        _ModuleUpdateTarget("blog", CORE_VERSION, "splits/blog-module", "b" * 40),
    )
    recorded = journal._write_update_journal(
        tmp_path, pre_update_head="b" * 40, targets=targets
    )
    assert recorded.phase == journal.PHASE_PREPARED
    assert recorded.intents == {}

    recorded = journal._load_update_journal(tmp_path)
    assert recorded is not None
    assert recorded.pre_update_head == "b" * 40
    assert recorded.targets == targets
    assert recorded.outputs == {}
    assert recorded.phase == journal.PHASE_PREPARED
    assert recorded.intents == {}

    digest = "blob256:" + "a" * 64
    journal._append_update_journal_outputs(tmp_path, {"pyproject.toml": digest})
    journal._append_update_journal_outputs(tmp_path, {"pyproject.toml": digest})
    recorded = journal._load_update_journal(tmp_path)
    assert recorded is not None
    assert recorded.outputs == {"pyproject.toml": (digest,)}

    journal._record_update_journal_intents(tmp_path, {"poetry.lock": digest})
    recorded = journal._load_update_journal(tmp_path)
    assert recorded is not None
    assert recorded.intents == {"poetry.lock": digest}
    assert recorded.publications == {}
    assert recorded.publications_recorded is True

    journal._record_update_journal_publication(tmp_path, "poetry.lock", digest)
    recorded = journal._load_update_journal(tmp_path)
    assert recorded is not None
    assert recorded.publications == {"poetry.lock": (digest,)}
    assert recorded.outputs == {"pyproject.toml": (digest,), "poetry.lock": (digest,)}

    payload = yaml.safe_load(journal._update_journal_path(tmp_path).read_text())
    assert payload["version"] == "4"
    assert payload["phase"] == journal.PHASE_PREPARED
    assert payload["outputs"] == {
        "poetry.lock": [digest],
        "pyproject.toml": [digest],
    }
    assert payload["intents"] == {"poetry.lock": digest}
    assert payload["publications"] == {"poetry.lock": [digest]}
    assert payload["publications_recorded"] is True

    legacy = dict(payload)
    legacy["version"] = "2"
    legacy.pop("phase")
    legacy.pop("intents")
    legacy.pop("state_intent", None)
    legacy.pop("publications")
    legacy.pop("publications_recorded")
    journal._update_journal_path(tmp_path).write_text(yaml.safe_dump(legacy))
    loaded = journal._load_update_journal(tmp_path)
    assert loaded is not None
    assert loaded.phase == journal.PHASE_PREPARED
    assert loaded.intents == {}

    legacy_with_phase = dict(legacy)
    legacy_with_phase["phase"] = journal.PHASE_MUTATING
    journal._update_journal_path(tmp_path).write_text(yaml.safe_dump(legacy_with_phase))
    with pytest.raises(_UpdateJournalError, match="legacy version"):
        journal._load_update_journal(tmp_path)

    payload["unknown"] = "value"
    journal._update_journal_path(tmp_path).write_text(yaml.safe_dump(payload))
    with pytest.raises(_UpdateJournalError, match="unknown keys"):
        journal._load_update_journal(tmp_path)

    payload.pop("unknown")
    payload["phase"] = "forged"
    journal._update_journal_path(tmp_path).write_text(yaml.safe_dump(payload))
    with pytest.raises(_UpdateJournalError, match="unknown phase"):
        journal._load_update_journal(tmp_path)

    payload["phase"] = []
    journal._update_journal_path(tmp_path).write_text(yaml.safe_dump(payload))
    with pytest.raises(_UpdateJournalError, match="unknown phase"):
        journal._load_update_journal(tmp_path)

    payload["phase"] = journal.PHASE_FINISHING
    payload["intents"] = {"../escape": digest}
    journal._update_journal_path(tmp_path).write_text(yaml.safe_dump(payload))
    with pytest.raises(_UpdateJournalError, match="invalid intent path"):
        journal._load_update_journal(tmp_path)

    payload["intents"] = {"poetry.lock": "not-a-digest"}
    journal._update_journal_path(tmp_path).write_text(yaml.safe_dump(payload))
    with pytest.raises(_UpdateJournalError, match="invalid intended image"):
        journal._load_update_journal(tmp_path)

    with pytest.raises(_UpdateJournalError, match="unknown update-journal phase"):
        journal._set_update_journal_phase(tmp_path, "forged")

    with pytest.raises(_UpdateJournalError, match="without a module target"):
        journal._write_update_journal(tmp_path, pre_update_head="b" * 40, targets=())

    journal._clear_update_journal(tmp_path)
    assert journal._load_update_journal(tmp_path) is None


def test_journal_phase_staging_and_clear_gate(tmp_path: Path) -> None:
    """Phases advance durably; only this transaction's staged entries clear."""
    targets = (
        _ModuleUpdateTarget("auth", CORE_VERSION, "splits/auth-module", "a" * 40),
    )
    recorded = journal._write_update_journal(
        tmp_path, pre_update_head="b" * 40, targets=targets
    )
    staged_phase = journal._set_update_journal_phase(tmp_path, journal.PHASE_MUTATING)
    assert staged_phase is not None
    assert staged_phase.phase == journal.PHASE_MUTATING
    staged_phase = journal._set_update_journal_phase(tmp_path, journal.PHASE_FINISHING)
    assert staged_phase is not None
    assert staged_phase.phase == journal.PHASE_FINISHING

    root = journal._journal_staging_root(tmp_path, recorded)
    root.mkdir(parents=True)
    (root / "dependency" / "stage.tmp").parent.mkdir()
    (root / "dependency" / "stage.tmp").write_text("partial\n")
    foreign = tmp_path / journal.UPDATE_STAGING_RELATIVE_PATH / "other"
    foreign.mkdir()
    with pytest.raises(_UpdateJournalError, match="another transaction"):
        journal._discard_journal_staging_root(tmp_path, recorded)
    shutil.rmtree(foreign)
    journal._discard_journal_staging_root(tmp_path, recorded)
    assert not root.exists()

    state_stage = (
        tmp_path / ".quickscale" / f".state.yml.{recorded.transaction_id}.abc.tmp"
    )
    state_stage.write_text("partial state\n")
    journal._discard_journal_state_stages(tmp_path, recorded)
    assert not state_stage.exists()

    assert journal._clear_update_journal_when_proven(tmp_path, recorded) is False
    assert journal._update_journal_path(tmp_path).exists()
    assert (
        journal._clear_update_journal_when_proven(tmp_path, recorded, no_op=True)
        is True
    )
    assert not journal._update_journal_path(tmp_path).exists()


def test_discarding_a_staging_root_unstages_its_entries(tmp_path: Path) -> None:
    """A staged transaction stage never rides into the rollback commit."""
    project = _write_project(tmp_path)
    recorded = journal._write_update_journal(
        project,
        pre_update_head=_git(project, "rev-parse", "HEAD"),
        targets=(
            _ModuleUpdateTarget(
                "backups", CORE_VERSION, "splits/backups-module", "a" * 40
            ),
        ),
    )
    root = journal._journal_staging_root(project, recorded)
    (root / "copy").mkdir(parents=True)
    (root / "copy" / "leak.txt").write_text("stage bytes\n")
    relative = root.relative_to(project).as_posix()
    _git(project, "add", "--", relative)
    assert relative in _git(project, "diff", "--cached", "--name-only")

    journal._discard_journal_staging_root(project, recorded)

    assert not root.exists()
    assert relative not in _git(project, "diff", "--cached", "--name-only")


def test_conflict_image_matches_gits_conflict_output(tmp_path: Path) -> None:
    """The conflict proof regenerates the exact Git conflict image."""
    from quickscale_cli.commands import _module_update_conflict

    project = tmp_path / "project"
    project.mkdir()
    _git(project, "init", "-q")
    _git(project, "config", "user.name", "Test User")
    _git(project, "config", "user.email", "test@example.invalid")
    (project / "f.txt").write_text("base\n")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "base")
    _git(project, "checkout", "-q", "-b", "other")
    (project / "f.txt").write_text("theirs\n")
    _git(project, "commit", "-qam", "theirs")
    _git(project, "checkout", "-q", "-")
    (project / "f.txt").write_text("ours\n")
    _git(project, "commit", "-qam", "ours")
    subprocess.run(
        ["git", "merge", "other"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    conflict = (project / "f.txt").read_bytes()

    assert _module_update_conflict._normalize_conflict(
        _module_update_conflict._conflict_image(project, "f.txt")
    ) == _module_update_conflict._normalize_conflict(conflict)
    (project / "f.txt").write_text("operator edit\n")
    assert _module_update_conflict._conflict_image(project, "f.txt") != (
        b"operator edit\n"
    )
    assert (project / "f.txt").read_bytes() == b"operator edit\n"


def test_conflict_image_interruption_leaves_the_live_file_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An interrupted off-tree inspection never writes the live worktree."""
    from quickscale_cli.commands import _module_update_conflict

    project = tmp_path / "project"
    project.mkdir()
    _git(project, "init", "-q")
    _git(project, "config", "user.name", "Test User")
    _git(project, "config", "user.email", "test@example.invalid")
    (project / "f.txt").write_text("base\n")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "base")
    _git(project, "checkout", "-q", "-b", "other")
    (project / "f.txt").write_text("theirs\n")
    _git(project, "commit", "-qam", "theirs")
    _git(project, "checkout", "-q", "-")
    (project / "f.txt").write_text("ours\n")
    _git(project, "commit", "-qam", "ours")
    subprocess.run(
        ["git", "merge", "other"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    (project / "f.txt").write_text("operator edit\n")
    index_before = _git(project, "ls-files", "-s")
    real_run = subprocess.run

    def _fail_merge_file(argv, *args, **kwargs):
        if isinstance(argv, (list, tuple)) and list(argv)[:2] == [
            "git",
            "merge-file",
        ]:
            raise RuntimeError("inspection interrupted")
        return real_run(argv, *args, **kwargs)

    monkeypatch.setattr(_module_update_conflict.subprocess, "run", _fail_merge_file)
    with pytest.raises(RuntimeError, match="inspection interrupted"):
        _module_update_conflict._conflict_image(project, "f.txt")

    assert (project / "f.txt").read_bytes() == b"operator edit\n"
    assert _git(project, "ls-files", "-s") == index_before


def _pending_transaction_merge(
    tmp_path: Path,
) -> tuple[Path, journal._UpdateJournal, str, str]:
    """Create a project with a journaled, target-tree ``MERGE_HEAD``."""
    project = _write_project(tmp_path)
    head = _git(project, "rev-parse", "HEAD")
    module_tree = _git(project, "rev-parse", "HEAD:modules/backups")
    target = subprocess.run(
        ["git", "commit-tree", module_tree, "-m", "split target"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    recorded = journal._write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            _ModuleUpdateTarget(
                "backups", CORE_VERSION, "splits/backups-module", target
            ),
        ),
    )
    (project / ".git" / "MERGE_HEAD").write_text(target + "\n")
    return project, recorded, target, head


def test_settlement_refuses_an_unrelated_staged_entry_without_touching_the_merge(
    tmp_path: Path,
) -> None:
    """An unrelated staged entry leaves the merge, index, tree and journal intact."""
    from quickscale_cli.commands import _module_update_conflict

    project, recorded, target, head = _pending_transaction_merge(tmp_path)
    (project / "operator-note.txt").write_text("keep me\n")
    _git(project, "add", "--", "operator-note.txt")
    journal_bytes = journal._update_journal_path(project).read_bytes()
    index_before = _git(project, "ls-files", "-s")
    worktree_before = _git(project, "status", "--porcelain")
    raw_index_before = (project / ".git" / "index").read_bytes()

    with pytest.raises(
        journal._UpdateJournalError, match="outside its recorded target"
    ):
        _module_update_conflict._settle_transaction_merge(project, recorded)

    assert (project / ".git" / "MERGE_HEAD").read_text().strip() == target
    assert _git(project, "rev-parse", "HEAD") == head
    assert _git(project, "ls-files", "-s") == index_before
    assert (project / ".git" / "index").read_bytes() == raw_index_before
    assert _git(project, "status", "--porcelain") == worktree_before
    assert journal._update_journal_path(project).read_bytes() == journal_bytes


def test_settlement_refuses_a_staged_rename_outside_the_transport(
    tmp_path: Path,
) -> None:
    """A rename's outside endpoint is a foreign staged path and refuses."""
    from quickscale_cli.commands import _module_update_conflict

    project, recorded, target, head = _pending_transaction_merge(tmp_path)
    _git(project, "mv", "modules/backups/module.yml", "outside-module.yml")
    journal_bytes = journal._update_journal_path(project).read_bytes()
    index_before = _git(project, "ls-files", "-s")
    worktree_before = _git(project, "status", "--porcelain")
    raw_index_before = (project / ".git" / "index").read_bytes()

    with pytest.raises(
        journal._UpdateJournalError, match="outside its recorded target"
    ):
        _module_update_conflict._settle_transaction_merge(project, recorded)

    assert (project / ".git" / "MERGE_HEAD").read_text().strip() == target
    assert _git(project, "rev-parse", "HEAD") == head
    assert _git(project, "ls-files", "-s") == index_before
    assert (project / ".git" / "index").read_bytes() == raw_index_before
    assert _git(project, "status", "--porcelain") == worktree_before
    assert journal._update_journal_path(project).read_bytes() == journal_bytes


def test_settlement_refuses_a_foreign_staged_module_image(
    tmp_path: Path,
) -> None:
    """A staged module entry outside the target transport leaves the merge intact."""
    from quickscale_cli.commands import _module_update_conflict

    project, recorded, target, head = _pending_transaction_merge(tmp_path)
    (project / "modules" / "backups" / "foreign.txt").write_text("foreign\n")
    _git(project, "add", "--", "modules/backups/foreign.txt")
    index_before = _git(project, "ls-files", "-s")
    worktree_before = _git(project, "status", "--porcelain")
    raw_index_before = (project / ".git" / "index").read_bytes()

    with pytest.raises(journal._UpdateJournalError, match="staged module image"):
        _module_update_conflict._settle_transaction_merge(project, recorded)

    assert (project / ".git" / "MERGE_HEAD").read_text().strip() == target
    assert _git(project, "rev-parse", "HEAD") == head
    assert _git(project, "ls-files", "-s") == index_before
    assert (project / ".git" / "index").read_bytes() == raw_index_before
    assert _git(project, "status", "--porcelain") == worktree_before


def test_settlement_refuses_a_staged_bytecode_entry(tmp_path: Path) -> None:
    """An explicitly staged bytecode entry is a foreign module image."""
    from quickscale_cli.commands import _module_update_conflict

    project, recorded, target, head = _pending_transaction_merge(tmp_path)
    (project / "modules" / "backups" / "foreign.pyc").write_text("bytecode\n")
    _git(project, "add", "--", "modules/backups/foreign.pyc")
    index_before = _git(project, "ls-files", "-s")
    worktree_before = _git(project, "status", "--porcelain")
    raw_index_before = (project / ".git" / "index").read_bytes()

    with pytest.raises(journal._UpdateJournalError, match="staged module image"):
        _module_update_conflict._settle_transaction_merge(project, recorded)

    assert (project / ".git" / "MERGE_HEAD").read_text().strip() == target
    assert _git(project, "rev-parse", "HEAD") == head
    assert _git(project, "ls-files", "-s") == index_before
    assert (project / ".git" / "index").read_bytes() == raw_index_before
    assert _git(project, "status", "--porcelain") == worktree_before


def test_settlement_owner_staging_refusal_leaves_the_merge_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An owner staging refusal stops settlement before the merge is touched."""
    from quickscale_cli.commands import _module_update_conflict

    project, recorded, target, head = _pending_transaction_merge(tmp_path)
    journal_bytes = journal._update_journal_path(project).read_bytes()
    index_before = _git(project, "ls-files", "-s")
    worktree_before = _git(project, "status", "--porcelain")
    raw_index_before = (project / ".git" / "index").read_bytes()

    def _refuse(*_args: object) -> None:
        raise journal._UpdateJournalError("foreign staging entry")

    monkeypatch.setattr(journal_staging, "_assert_journal_staging_owned", _refuse)
    with pytest.raises(journal._UpdateJournalError, match="foreign staging entry"):
        _module_update_conflict._settle_transaction_merge(project, recorded)

    assert (project / ".git" / "MERGE_HEAD").read_text().strip() == target
    assert _git(project, "rev-parse", "HEAD") == head
    assert _git(project, "ls-files", "-s") == index_before
    assert (project / ".git" / "index").read_bytes() == raw_index_before
    assert _git(project, "status", "--porcelain") == worktree_before
    assert journal._update_journal_path(project).read_bytes() == journal_bytes


def test_foreign_staging_index_entry_refuses(tmp_path: Path) -> None:
    """An index-only foreign staging entry is refused before any commit."""
    project = _write_project(tmp_path)
    recorded = journal._write_update_journal(
        project,
        pre_update_head=_git(project, "rev-parse", "HEAD"),
        targets=(
            _ModuleUpdateTarget(
                "backups", CORE_VERSION, "splits/backups-module", "a" * 40
            ),
        ),
    )
    foreign = ".quickscale/update-staging/other/leak.txt"
    (project / foreign).parent.mkdir(parents=True)
    (project / foreign).write_text("leak\n")
    _git(project, "add", "--", foreign)
    (project / foreign).unlink()
    (project / foreign).parent.rmdir()

    with pytest.raises(journal._UpdateJournalError, match="another transaction"):
        journal._discard_journal_staging_root(project, recorded)

    assert journal._update_journal_path(project).exists()
    assert foreign in _git(project, "diff", "--cached", "--name-only")


def test_staging_prefix_helpers_cover_an_empty_transaction_id() -> None:
    """A journal without an id prefixes the whole staging and state-stage areas."""
    blank = SimpleNamespace(transaction_id="")
    assert (
        journal_staging._journal_staging_relative_prefix(blank)
        == ".quickscale/update-staging"
    )
    assert journal_staging._journal_state_stage_prefix(blank) == ""


def test_staging_inspection_failures_refuse(tmp_path: Path) -> None:
    """Uninspectable staging areas refuse instead of being treated as absent."""
    project = _write_project(tmp_path)
    recorded = journal._write_update_journal(
        project,
        pre_update_head=_git(project, "rev-parse", "HEAD"),
        targets=(
            _ModuleUpdateTarget(
                "backups", CORE_VERSION, "splits/backups-module", "a" * 40
            ),
        ),
    )
    state_dir_file = tmp_path / "state-dir-file"
    state_dir_file.mkdir()
    (state_dir_file / ".quickscale").write_text("not a directory\n")
    with pytest.raises(journal._UpdateJournalError, match="state staging directory"):
        journal_staging._journal_state_stage_entries(state_dir_file, recorded)

    staging_parent = project / ".quickscale" / "update-staging"
    staging_parent.write_text("not a directory\n")
    with pytest.raises(journal._UpdateJournalError, match="update staging area"):
        journal_staging._assert_journal_staging_owned(project, recorded)
    staging_parent.unlink()

    staging_parent.mkdir()
    (staging_parent / recorded.transaction_id).write_text("not a directory\n")
    with pytest.raises(journal._UpdateJournalError, match="not a directory"):
        journal_staging._assert_journal_staging_owned(project, recorded)


def test_staging_root_discard_failure_modes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed staging-root removal refuses; a failed parent rmdir is tolerated."""
    project = _write_project(tmp_path)
    recorded = journal._write_update_journal(
        project,
        pre_update_head=_git(project, "rev-parse", "HEAD"),
        targets=(
            _ModuleUpdateTarget(
                "backups", CORE_VERSION, "splits/backups-module", "a" * 40
            ),
        ),
    )
    root = journal_staging._journal_staging_root(project, recorded)
    root.mkdir(parents=True)
    (root / "stage.txt").write_text("stage\n")

    def _raise_oserror(*_args: object) -> None:
        raise OSError("boom")

    monkeypatch.setattr(journal_staging.shutil, "rmtree", _raise_oserror)
    with pytest.raises(journal._UpdateJournalError, match="Failed to remove"):
        journal_staging._discard_journal_staging_root(project, recorded)
    assert journal._update_journal_path(project).exists()

    monkeypatch.undo()
    shutil.rmtree(root)
    monkeypatch.setattr(Path, "rmdir", _raise_oserror)
    journal_staging._discard_journal_staging_root(project, recorded)
    assert journal._update_journal_path(project).exists()


def test_state_intent_records_the_exact_staged_bytes(tmp_path: Path) -> None:
    """The state writer exposes its proved bytes before the rename."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    manager = ProjectStateManager(project)
    state = manager.load_state()
    assert state is not None
    state.project.last_applied = "intent-test"
    observed: dict[str, object] = {}

    def _intent(expected: bytes) -> None:
        assert list(
            (project / ".quickscale").glob(
                f".state.yml.{recorded.transaction_id}.*.tmp"
            )
        )
        _module_update_finalize._record_update_journal_state_intent(
            project, journal._digest_bytes(expected)
        )
        live = journal._load_update_journal(project)
        assert live is not None
        assert live.state_intent == journal._digest_bytes(expected)
        observed["live"] = (project / ".quickscale" / "state.yml").read_bytes()

    manager.save_state(state, intent=_intent, stage_tag=recorded.transaction_id)
    assert observed["live"] != (project / ".quickscale" / "state.yml").read_bytes()
    assert not list((project / ".quickscale").glob(".state.yml.*.tmp"))


def test_dependency_intent_is_recorded_before_publication(tmp_path: Path) -> None:
    """A dependency write records its image before replacing the live file."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    for name in _MODULES:
        (project / _PREFIX / name / "pyproject.toml").write_text(
            f'[project]\nname = "quickscale-module-{name}"\n'
            f'version = "{CORE_VERSION}"\nrequires-python = ">=3.14,<3.15"\n\n'
            '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
            'quickscale-core = {path = "../../quickscale_core"}\n'
        )
    baseline = (project / "pyproject.toml").read_text()
    real_replace = os.replace

    def _fail_on_pyproject(source: object, target: object) -> None:
        if Path(target).name == "pyproject.toml":
            raise OSError("publication interrupted")
        real_replace(source, target)

    def _intent(path: Path, content: bytes) -> None:
        journal._record_update_journal_intents(
            project,
            {path.relative_to(project).as_posix(): journal._digest_bytes(content)},
        )

    with patch(
        "quickscale_cli.utils._dependency_write.os.replace",
        side_effect=_fail_on_pyproject,
    ):
        with pytest.raises(OSError, match="publication interrupted"):
            _module_embed._sync_module_dependencies(
                project,
                {name: {} for name in _MODULES},
                on_prepare=_intent,
                stage_dir=journal._journal_staging_root(project, recorded)
                / "dependencies",
            )

    live = journal._load_update_journal(project)
    assert live is not None
    assert "pyproject.toml" in live.intents
    assert (project / "pyproject.toml").read_text() == baseline


def test_lockfile_intent_is_recorded_before_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The isolated lockfile is recorded before its verified bytes publish."""
    project = _write_project(tmp_path)
    lock_path = project / "poetry.lock"
    lock_path.write_text("baseline lock\n")
    pre_update_head = _git(project, "rev-parse", "HEAD")
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )

    def _refresh(isolated: Path) -> bool:
        (isolated / "poetry.lock").write_text("refreshed lock\n")
        return True

    monkeypatch.setattr(_module_update_io, "_refresh_update_lockfile", _refresh)
    success, payload = _module_update_io._prepare_update_lockfile(project)
    assert success is True
    assert payload == b"refreshed lock\n"

    real_replace = os.replace

    def _fail_on_lock(source: object, target: object) -> None:
        if Path(target) == lock_path:
            live = journal._load_update_journal(project)
            assert live is not None
            assert live.intents["poetry.lock"] == journal._digest_bytes(payload)
            raise OSError("publication interrupted")
        real_replace(source, target)

    journal._record_update_journal_intents(
        project, {"poetry.lock": journal._digest_bytes(payload)}
    )
    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_publication.os.replace", _fail_on_lock
    )
    staging_root = journal._journal_staging_root(project, recorded)
    staging_root.mkdir(parents=True)
    with pytest.raises(OSError, match="publication interrupted"):
        _module_update_io._publish_update_bytes(
            project, staging_root, "poetry.lock", payload
        )
    assert lock_path.read_text() == "baseline lock\n"


def test_committed_journal_without_proof_refuses_and_keeps_the_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A committed phase whose proof fails is never restored or cleared."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    journal._set_update_journal_phase(project, journal.PHASE_COMMITTED)

    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code != 0
    assert "records a committed set" in result.output
    mock_pull.assert_not_called()
    assert _git(project, "rev-parse", "HEAD") == pre_update_head
    assert journal._update_journal_path(project).exists()


def test_legacy_journal_clears_only_through_the_complete_proof(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A v1 journal with a proved complete set clears without restoring."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    for name in _MODULES:
        state_document["modules"][name]["version"] = CORE_VERSION
        state_document["modules"][name]["commit_sha"] = "a" * 40
        (project / _PREFIX / name / "pulled.py").write_text("# updated content\n")
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    _git(project, "add", "-A", "--", "modules", ".quickscale/state.yml")
    _git(
        project,
        "commit",
        "-qm",
        "chore(modules): update installed modules"
        f"\n\nQS-Update-Transaction: {recorded.transaction_id}",
    )
    set_head = _git(project, "rev-parse", "HEAD")
    payload = yaml.safe_load(journal._update_journal_path(project).read_text())
    payload["version"] = "1"
    payload.pop("phase")
    payload.pop("intents")
    payload.pop("outputs")
    payload.pop("state_intent", None)
    payload.pop("publications")
    payload.pop("publications_recorded")
    journal._update_journal_path(project).write_text(yaml.safe_dump(payload))

    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code == 0, result.output
    assert journal._update_journal_path(project).exists() is False
    assert _git(project, "rev-parse", "HEAD") == set_head
    mock_pull.assert_not_called()


def test_legacy_journal_refuses_a_later_committed_state_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A v1 journal cannot clear over a state change committed after its set."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    for name in _MODULES:
        state_document["modules"][name]["version"] = CORE_VERSION
        state_document["modules"][name]["commit_sha"] = "a" * 40
        (project / _PREFIX / name / "pulled.py").write_text("# updated content\n")
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    _git(project, "add", "-A", "--", "modules", ".quickscale/state.yml")
    _git(
        project,
        "commit",
        "-qm",
        "chore(modules): update installed modules"
        f"\n\nQS-Update-Transaction: {recorded.transaction_id}",
    )
    state_document["project"]["last_applied"] = "operator-edit"
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "operator edits state")
    operator_head = _git(project, "rev-parse", "HEAD")
    payload = yaml.safe_load(journal._update_journal_path(project).read_text())
    payload["version"] = "1"
    payload.pop("phase")
    payload.pop("intents")
    payload.pop("outputs")
    payload.pop("state_intent", None)
    payload.pop("publications")
    payload.pop("publications_recorded")
    journal._update_journal_path(project).write_text(yaml.safe_dump(payload))

    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code != 0
    assert "set commit exists" in result.output
    mock_pull.assert_not_called()
    assert _git(project, "rev-parse", "HEAD") == operator_head
    assert journal._update_journal_path(project).exists()


def test_resume_accepts_an_intended_repin_with_the_post_pull_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A recorded repin plus the post-pull index resumes through the CLI."""
    from quickscale_core.utils.git_subtree import run_git_subtree_pull

    remote, initials, targets = _write_two_split_branches(tmp_path)
    project = _write_real_project(tmp_path, remote, initials)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(
                name, CORE_VERSION, f"splits/{name}-module", targets[name]
            )
            for name in _MODULES
        ),
    )
    for name in _MODULES:
        run_git_subtree_pull(
            prefix=f"{_PREFIX}/{name}",
            remote=str(remote),
            branch=targets[name],
            squash=True,
            path=project,
        )
    repinned = '[tool.poetry.dependencies]\nquickscale-core = "^0.91"\n'
    repinned_path = project / _PREFIX / "backups" / "pyproject.toml"
    repinned_path.write_text(repinned)
    journal._record_update_journal_intents(
        project,
        {f"{_PREFIX}/backups/pyproject.toml": journal._digest_bytes(repinned.encode())},
    )
    remote_url = str(remote)
    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", remote_url),
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
        patch("click.confirm", return_value=True),
    ):
        monkeypatch.chdir(project)
        result = CliRunner().invoke(
            update, ["--no-preview", "--acknowledge-contract-vintage"]
        )

    assert result.exit_code == 0, result.output
    mock_pull.assert_not_called()
    assert repinned in repinned_path.read_text()
    assert journal._update_journal_path(project).exists() is False
    assert _git(project, "status", "--porcelain") == ""


def test_a_later_dependency_intent_keeps_the_published_image_provable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A second write to the same file cannot erase the first image's proof."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=(
            _ModuleUpdateTarget(
                "backups", CORE_VERSION, "splits/backups-module", "a" * 40
            ),
        ),
    )
    pyproject = project / "pyproject.toml"
    pyproject.write_text(
        '[tool.poetry.dependencies]\npython = "^3.14"\nredis = "^7.0"\n'
    )

    def _intent(path: Path, content: bytes) -> None:
        journal._record_update_journal_intents(
            project,
            {path.relative_to(project).as_posix(): journal._digest_bytes(content)},
        )

    def _published(path: Path, content: bytes) -> None:
        journal._append_update_journal_outputs(
            project,
            {path.relative_to(project).as_posix(): journal._digest_bytes(content)},
        )

    real_replace = os.replace
    published_calls = 0

    def _fail_second(source: object, target: object) -> None:
        nonlocal published_calls
        if Path(target) == pyproject:
            published_calls += 1
            if published_calls == 2:
                raise OSError("second publication interrupted")
        real_replace(source, target)

    monkeypatch.setattr(
        "quickscale_cli.utils._dependency_write.os.replace", _fail_second
    )
    _dependency_write._update_dependency_entries(
        pyproject,
        {"redis": "^8.0"},
        on_prepare=_intent,
        on_publish=_published,
    )
    first_image = pyproject.read_bytes()
    with pytest.raises(OSError, match="second publication interrupted"):
        _dependency_write._append_dependency_entries(
            pyproject,
            [("django", "^5.0")],
            on_prepare=_intent,
            on_publish=_published,
        )

    recorded = journal._load_update_journal(project)
    assert recorded is not None
    digest = journal._digest_bytes(first_image)
    assert recorded.outputs["pyproject.toml"] == (digest,)
    assert pyproject.read_bytes() == first_image
    index_tree = _module_update_ownership._write_index_tree(project)
    assert _module_update_ownership._tracking_path_owned(
        project, recorded, "pyproject.toml", index_tree
    )


def test_resume_advances_a_prepared_journal_before_the_first_pull(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A retry records mutating before its first resumed pull."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    observed: dict[str, str] = {}
    real_pull = _pull_side_effect(project)

    def _pull(prefix: str, remote: str, branch: str, squash: bool) -> str:
        recorded = journal._load_update_journal(project)
        assert recorded is not None
        observed["phase"] = recorded.phase
        return real_pull(prefix, remote, branch, squash)

    state = ProjectStateManager(project).load_state()
    assert state is not None
    monkeypatch.chdir(project)
    with (
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            side_effect=_pull,
        ),
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        outcome = _run_update_under_lock(
            state,
            project,
            no_preview=True,
            confirm_contract_adoption=False,
            allow_local_changes=False,
        )

    assert observed["phase"] == journal.PHASE_MUTATING
    assert outcome.failed_modules == []


def test_local_wheel_publication_is_staged_and_owned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A local wheel is staged under the transaction root and recorded."""
    project = tmp_path / "project"
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    wheel = wheelhouse / "quickscale_core-0.90.0-py3-none-any.whl"
    wheel.write_bytes(b"wheel bytes\n")
    journal._write_update_journal(
        project,
        pre_update_head="b" * 40,
        targets=(
            _ModuleUpdateTarget("auth", CORE_VERSION, "splits/auth-module", "a" * 40),
        ),
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    stage_dir = journal._journal_staging_root(project, recorded) / "dependencies"
    live = project / ".quickscale" / "wheels" / wheel.name
    relative = live.relative_to(project).as_posix()

    def _intent(path: Path, content: bytes) -> None:
        journal._record_update_journal_intents(
            project,
            {path.relative_to(project).as_posix(): journal._digest_bytes(content)},
        )

    def _published(path: Path, content: bytes) -> None:
        journal._append_update_journal_outputs(
            project,
            {path.relative_to(project).as_posix(): journal._digest_bytes(content)},
        )

    real_replace = os.replace

    def _fail(source: object, target: object) -> None:
        if Path(target) == live:
            raise OSError("wheel publication interrupted")
        real_replace(source, target)

    monkeypatch.setattr("quickscale_cli.utils._dependency_io.os.replace", _fail)
    with pytest.raises(OSError, match="wheel publication interrupted"):
        _dependency_io._resolve_local_wheel_dependency(
            project,
            project,
            "quickscale-core",
            wheelhouse,
            stage_dir=stage_dir,
            on_prepare=_intent,
            on_publish=_published,
        )

    interrupted = journal._load_update_journal(project)
    assert interrupted is not None
    assert interrupted.intents[relative] == journal._digest_bytes(b"wheel bytes\n")
    assert not live.exists()

    monkeypatch.setattr("quickscale_cli.utils._dependency_io.os.replace", real_replace)
    _dependency_io._resolve_local_wheel_dependency(
        project,
        project,
        "quickscale-core",
        wheelhouse,
        stage_dir=stage_dir,
        on_prepare=_intent,
        on_publish=_published,
    )
    published = journal._load_update_journal(project)
    assert published is not None
    assert live.read_bytes() == b"wheel bytes\n"
    assert _module_update_ownership._wheel_cache_owned(project, published, relative)


def test_state_intent_is_recorded_when_publication_is_interrupted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The state writer records its exact image before the interrupted rename."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state.project.last_applied = "interrupted"
    state_path = project / ".quickscale" / "state.yml"
    baseline = state_path.read_bytes()
    real_replace = os.replace

    def _fail(source: object, target: object) -> None:
        if Path(target) == state_path:
            raise OSError("state publication interrupted")
        real_replace(source, target)

    monkeypatch.setattr("quickscale_core.schema._state_writer.os.replace", _fail)
    with (
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
    ):
        with pytest.raises(Exception, match="state"):
            _module_update._finalize_update_set(
                project,
                state,
                [
                    _ModuleUpdateTarget(
                        name, CORE_VERSION, f"splits/{name}-module", "a" * 40
                    )
                    for name in _MODULES
                ],
                confirm_contract_adoption=False,
            )

    assert state_path.read_bytes() == baseline
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    assert recorded.state_intent is not None
    assert recorded.state_intent.startswith("blob256:")


def test_finalize_records_the_lockfile_intent_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The production finalize records the isolated lock image before publishing."""
    project = _write_project(tmp_path)
    lock_path = project / "poetry.lock"
    lock_path.write_text("baseline lock\n")
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None

    def _refresh(isolated: Path) -> bool:
        (isolated / "poetry.lock").write_text("refreshed lock\n")
        return True

    real_replace = os.replace

    def _fail(source: object, target: object) -> None:
        if Path(target) == lock_path:
            recorded = journal._load_update_journal(project)
            assert recorded is not None
            assert recorded.intents["poetry.lock"].startswith("blob256:")
            raise OSError("lock publication interrupted")
        real_replace(source, target)

    monkeypatch.setattr(_module_update_io, "_refresh_update_lockfile", _refresh)
    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_publication.os.replace", _fail
    )
    with (
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
    ):
        with pytest.raises(OSError, match="lock publication interrupted"):
            _module_update._finalize_update_set(
                project,
                state,
                [
                    _ModuleUpdateTarget(
                        name, CORE_VERSION, f"splits/{name}-module", "a" * 40
                    )
                    for name in _MODULES
                ],
                confirm_contract_adoption=False,
            )

    assert lock_path.read_text() == "baseline lock\n"


def test_owner_journal_path_is_used_by_writer_loader_admission_and_clear(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The model owner's journal path governs write, load, admission and clear."""
    from quickscale_cli.commands import _operation_admission

    project = _write_project(tmp_path)
    custom_path = project / ".quickscale" / "custom-journal.yml"
    monkeypatch.setattr(
        journal_model, "_update_journal_path", lambda _path: custom_path
    )

    recorded = journal._write_update_journal(
        project,
        pre_update_head=_git(project, "rev-parse", "HEAD"),
        targets=(
            _ModuleUpdateTarget(
                "backups", CORE_VERSION, "splits/backups-module", "a" * 40
            ),
        ),
    )

    assert custom_path.exists()
    assert journal._load_update_journal(project) == recorded
    assert _operation_admission.pending_update_journal(project) == recorded
    journal._clear_update_journal(project)
    assert not custom_path.exists()


def test_noop_finalize_crash_before_clear_reruns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A real no-op finalize interrupted before its clear re-runs and clears."""
    project = _write_project(tmp_path)
    state_document = yaml.safe_load((project / ".quickscale" / "state.yml").read_text())
    state_path = project / ".quickscale" / "state.yml"
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    state = ProjectStateManager(project).load_state()
    assert state is not None
    ProjectStateManager(project).save_state(state)
    _git(project, "add", "-A", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "canonical baseline")
    pre_update_head = _git(project, "rev-parse", "HEAD")
    monkeypatch.chdir(project)
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=(
            _ModuleUpdateTarget(
                "backups", CORE_VERSION, "splits/backups-module", "a" * 40
            ),
        ),
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    real_clear = journal._clear_update_journal_when_proven
    clear_calls: list[bool] = []

    def _clear_once(project_path: Path, recorded, **kwargs) -> bool:
        clear_calls.append(True)
        if len(clear_calls) == 1:
            raise RuntimeError("crash before the no-op clear")
        return real_clear(project_path, recorded, **kwargs)

    real_commit = _module_update_io._commit_module_update_set
    commit_calls: list[bool] = []

    def _commit(*args, **kwargs) -> bool:
        result = real_commit(*args, **kwargs)
        commit_calls.append(result)
        return result

    monkeypatch.setattr(
        journal_staging, "_clear_update_journal_when_proven", _clear_once
    )
    monkeypatch.setattr(_module_update_io, "_commit_module_update_set", _commit)
    with (
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch(
            "quickscale_cli.commands._module_update_finalize.apply_automatic_contract_adoption",
            return_value=None,
        ),
    ):
        with pytest.raises(RuntimeError, match="crash before the no-op clear"):
            _module_update._finalize_update_set(
                project, state, [], confirm_contract_adoption=False
            )
        assert _git(project, "rev-parse", "HEAD") == pre_update_head
        assert journal._update_journal_path(project).exists()
        second = _module_update._finalize_update_set(
            project, state, [], confirm_contract_adoption=False
        )

    assert second.failed_modules == []
    assert commit_calls == [False, False]
    assert _git(project, "rev-parse", "HEAD") == pre_update_head
    assert journal._update_journal_path(project).exists() is False


def test_production_dependency_sync_keeps_the_first_root_repin_provable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The root dependency writer keeps the first published image provable."""
    project = _write_project(tmp_path)
    module = project / _PREFIX / "backups"
    (module / "module.yml").write_text(
        f'name: backups\nversion: "{CORE_VERSION}"\n'
        "dependencies:\n  - redis\n  - django\n"
    )
    (module / "pyproject.toml").write_text(
        f'[project]\nname = "quickscale-module-backups"\n'
        f'version = "{CORE_VERSION}"\nrequires-python = ">=3.14,<3.15"\n\n'
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        'redis = "^8.0"\n'
        'django = "^5.0"\n'
    )
    pyproject = project / "pyproject.toml"
    pyproject.write_text(
        '[tool.poetry.dependencies]\npython = "^3.14"\nredis = "^7.0"\n'
    )
    pre_update_head = _git(project, "rev-parse", "HEAD")
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=(
            _ModuleUpdateTarget(
                "backups", CORE_VERSION, "splits/backups-module", "a" * 40
            ),
        ),
    )
    stage_dir = journal._journal_staging_root(project, recorded) / "dependencies"

    def _intent(path: Path, content: bytes) -> None:
        journal._record_update_journal_intents(
            project,
            {path.relative_to(project).as_posix(): journal._digest_bytes(content)},
        )

    def _published(path: Path, content: bytes) -> None:
        journal._append_update_journal_outputs(
            project,
            {path.relative_to(project).as_posix(): journal._digest_bytes(content)},
        )

    real_replace = os.replace
    root_writes = 0

    def _fail_second_root_write(source: object, target: object) -> None:
        nonlocal root_writes
        if Path(target) == pyproject:
            root_writes += 1
            if root_writes == 2:
                raise OSError("second root write interrupted")
        real_replace(source, target)

    monkeypatch.setattr(
        "quickscale_cli.utils._dependency_write.os.replace",
        _fail_second_root_write,
    )
    with pytest.raises(OSError, match="second root write interrupted"):
        _module_embed._sync_module_dependencies(
            project,
            {"backups": {}},
            on_prepare=_intent,
            on_publish=_published,
            stage_dir=stage_dir,
        )

    live = pyproject.read_text()
    assert 'redis = "^8.0"' in live
    assert "django" not in live
    loaded = journal._load_update_journal(project)
    assert loaded is not None
    assert loaded.outputs["pyproject.toml"] == (journal._digest_bytes(live.encode()),)
    index_tree = _module_update_ownership._write_index_tree(project)
    assert _module_update_ownership._tracking_path_owned(
        project, loaded, "pyproject.toml", index_tree
    )


def test_module_path_dependency_wheel_is_staged_and_owned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The module rewrite's local wheel is staged and recorded, not copied live."""
    project = _write_project(tmp_path)
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    wheel = wheelhouse / "quickscale_core-0.90.0-py3-none-any.whl"
    wheel.write_bytes(b"wheel bytes\n")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    module = project / _PREFIX / "backups"
    (module / "module.yml").write_text(f'name: backups\nversion: "{CORE_VERSION}"\n')
    module_pyproject = module / "pyproject.toml"
    module_pyproject.write_text(
        f'[project]\nname = "quickscale-module-backups"\n'
        f'version = "{CORE_VERSION}"\nrequires-python = ">=3.14,<3.15"\n\n'
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        'quickscale-core = {path = "../../missing_core"}\n'
    )
    pre_update_head = _git(project, "rev-parse", "HEAD")
    recorded = journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=(
            _ModuleUpdateTarget(
                "backups", CORE_VERSION, "splits/backups-module", "a" * 40
            ),
        ),
    )
    stage_dir = journal._journal_staging_root(project, recorded) / "dependencies"
    live_wheel = project / ".quickscale" / "wheels" / wheel.name
    relative = live_wheel.relative_to(project).as_posix()

    def _intent(path: Path, content: bytes) -> None:
        journal._record_update_journal_intents(
            project,
            {path.relative_to(project).as_posix(): journal._digest_bytes(content)},
        )

    def _published(path: Path, content: bytes) -> None:
        journal._append_update_journal_outputs(
            project,
            {path.relative_to(project).as_posix(): journal._digest_bytes(content)},
        )

    real_replace = os.replace

    def _fail(source: object, target: object) -> None:
        if Path(target) == live_wheel:
            raise OSError("module wheel publication interrupted")
        real_replace(source, target)

    monkeypatch.setattr("quickscale_cli.utils._dependency_io.os.replace", _fail)
    with pytest.raises(OSError, match="module wheel publication interrupted"):
        _module_embed._sync_module_dependencies(
            project,
            {"backups": {}},
            on_prepare=_intent,
            on_publish=_published,
            stage_dir=stage_dir,
        )

    interrupted = journal._load_update_journal(project)
    assert interrupted is not None
    assert interrupted.intents[relative] == journal._digest_bytes(b"wheel bytes\n")
    assert not live_wheel.exists()

    monkeypatch.setattr("quickscale_cli.utils._dependency_io.os.replace", real_replace)
    assert _module_embed._sync_module_dependencies(
        project,
        {"backups": {}},
        on_prepare=_intent,
        on_publish=_published,
        stage_dir=stage_dir,
    )
    published = journal._load_update_journal(project)
    assert published is not None
    assert live_wheel.read_bytes() == b"wheel bytes\n"
    assert _module_update_ownership._wheel_cache_owned(project, published, relative)
    assert "../../missing_core" not in module_pyproject.read_text()
    assert wheel.name in module_pyproject.read_text()


def test_wheel_ownership_refuses_a_different_staged_image(tmp_path: Path) -> None:
    """A matching worktree wheel does not own an unrelated staged image."""
    project = tmp_path / "project"
    project.mkdir()
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    wheel = wheelhouse / "quickscale_core-0.90.0-py3-none-any.whl"
    wheel.write_bytes(b"wheel bytes\n")
    journal._write_update_journal(
        project,
        pre_update_head="b" * 40,
        targets=(
            _ModuleUpdateTarget("auth", CORE_VERSION, "splits/auth-module", "a" * 40),
        ),
    )
    live = project / ".quickscale" / "wheels" / wheel.name
    live.parent.mkdir(parents=True)
    live.write_bytes(b"wheel bytes\n")
    journal._append_update_journal_outputs(
        project,
        {live.relative_to(project).as_posix(): journal._digest_bytes(b"wheel bytes\n")},
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    relative = live.relative_to(project).as_posix()

    _git(project, "init", "-q")
    _git(project, "config", "user.name", "Test User")
    _git(project, "config", "user.email", "test@example.invalid")
    live.write_bytes(b"unrelated staged bytes\n")
    _git(project, "add", "--", relative)
    live.write_bytes(b"wheel bytes\n")

    assert not _module_update_ownership._wheel_cache_owned(project, recorded, relative)


def test_a_superseded_intent_remains_owned_as_an_output(tmp_path: Path) -> None:
    """Recording a later intent keeps the still-live earlier image provable."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=(
            _ModuleUpdateTarget(
                "backups", CORE_VERSION, "splits/backups-module", "a" * 40
            ),
        ),
    )
    pyproject = project / "pyproject.toml"
    update_image = '[tool.poetry.dependencies]\npython = "^3.14"\nredis = "^8.0"\n'
    pyproject.write_text(update_image)
    journal._record_update_journal_intents(
        project, {"pyproject.toml": journal._digest_bytes(update_image.encode())}
    )
    baseline = _git(project, "show", "HEAD:pyproject.toml")
    journal._record_update_journal_intents(
        project, {"pyproject.toml": journal._digest_bytes(baseline.encode())}
    )

    recorded = journal._load_update_journal(project)
    assert recorded is not None
    assert recorded.intents["pyproject.toml"] == journal._digest_bytes(
        baseline.encode()
    )
    assert recorded.outputs["pyproject.toml"] == (
        journal._digest_bytes(update_image.encode()),
    )
    index_tree = _module_update_ownership._write_index_tree(project)
    assert _module_update_ownership._tracking_path_owned(
        project, recorded, "pyproject.toml", index_tree
    )


def test_public_resume_accepts_a_baseline_already_at_the_pinned_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A committed checkout at the target with its pin resumes without a pull."""
    from quickscale_core.utils.git_subtree import run_git_subtree_pull

    remote, initials, targets = _write_two_split_branches(tmp_path)
    project = _write_real_project(tmp_path, remote, initials)
    for name in _MODULES:
        run_git_subtree_pull(
            prefix=f"{_PREFIX}/{name}",
            remote=str(remote),
            branch=targets[name],
            squash=True,
            path=project,
        )
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(
                name, CORE_VERSION, f"splits/{name}-module", targets[name]
            )
            for name in _MODULES
        ),
    )
    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
        patch("click.confirm", return_value=True),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code == 0, result.output
    mock_pull.assert_not_called()
    assert journal._update_journal_path(project).exists() is False
    state = StateManager(project).load()
    assert state is not None
    for name in _MODULES:
        assert state.modules[name].commit_sha == targets[name]


def test_public_resume_pulls_a_target_that_adds_a_dependency(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unpulled target that adds a dependency is pulled, not skipped."""
    from quickscale_core.utils.git_subtree import run_git_subtree_pull

    remote, initials, targets = _write_two_split_branches(tmp_path)
    # Extend the backups target so the only divergence from the baseline is the
    # pyproject's added dependency; the module content itself stays old.
    work = tmp_path / "work-backups"
    _git(work, "reset", "--hard", "-q", initials["backups"])
    (work / "pyproject.toml").write_text(
        f'[project]\nname = "quickscale-module-backups"\n'
        f'version = "{CORE_VERSION}"\nrequires-python = ">=3.14,<3.15"\n\n'
        '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        'quickscale-core = {path = "../../quickscale_core"}\n'
        'requests = "^2.32"\n'
    )
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "target adds a dependency")
    targets["backups"] = _git(work, "rev-parse", "HEAD")
    _git(work, "push", "-q", "--force", str(remote), "splits/backups-module")

    project = _write_real_project(tmp_path, remote, initials)
    assert _module_embed._sync_module_dependencies(
        project, {name: {} for name in _MODULES}
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "dependency pins")
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(
                name, CORE_VERSION, f"splits/{name}-module", targets[name]
            )
            for name in _MODULES
        ),
    )
    pinned = f'quickscale-core = "{QS_CORE_PIN}"'
    assert pinned in (project / _PREFIX / "backups" / "pyproject.toml").read_text()
    assert (
        project / _PREFIX / "backups" / "pulled.py"
    ).read_text() == "# old content\n"

    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            wraps=run_git_subtree_pull,
        ) as mock_pull,
        patch(
            "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
        patch("click.confirm", return_value=True),
    ):
        monkeypatch.chdir(project)
        result = CliRunner().invoke(
            update, ["--no-preview", "--acknowledge-contract-vintage"]
        )

    assert result.exit_code == 0, result.output
    assert mock_pull.called
    assert journal._update_journal_path(project).exists() is False
    backups_pyproject = (project / _PREFIX / "backups" / "pyproject.toml").read_text()
    assert 'requests = "^2.32"' in backups_pyproject
    assert pinned in backups_pyproject
    assert (
        project / _PREFIX / "backups" / "pulled.py"
    ).read_text() == "# old content\n"
    state = StateManager(project).load()
    assert state is not None
    assert state.modules["backups"].commit_sha == targets["backups"]
    assert _git(project, "status", "--porcelain") == ""


def test_public_retry_settles_an_interrupted_pin_conflict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pending transaction merge is settled by the next public update."""
    remote, initials, targets = _write_two_split_branches(tmp_path)
    work = tmp_path / "work-backups"
    _git(work, "reset", "--hard", "-q", initials["backups"])
    (work / "pyproject.toml").write_text(
        f'[project]\nname = "quickscale-module-backups"\n'
        f'version = "{CORE_VERSION}"\nrequires-python = ">=3.14,<3.15"\n\n'
        '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        'quickscale-core = {path = "../../quickscale_core"}\n'
        'requests = "^2.32"\n'
    )
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "target adds a dependency")
    targets["backups"] = _git(work, "rev-parse", "HEAD")
    _git(work, "push", "-q", "--force", str(remote), "splits/backups-module")

    project = _write_real_project(tmp_path, remote, initials)
    assert _module_embed._sync_module_dependencies(
        project, {name: {} for name in _MODULES}
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "dependency pins")
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(
                name, CORE_VERSION, f"splits/{name}-module", targets[name]
            )
            for name in _MODULES
        ),
    )
    real_publish = _module_update_io._publish_update_bytes

    def _publish_then_die(
        project_path: Path,
        staging_root: Path | None,
        relative: str,
        payload: bytes,
    ) -> None:
        real_publish(project_path, staging_root, relative, payload)
        raise _SimulatedKill

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_io._publish_update_bytes",
        _publish_then_die,
    )
    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
        patch("click.confirm", return_value=True),
    ):
        with pytest.raises(_SimulatedKill):
            _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    merge_head = subprocess.run(
        ["git", "rev-parse", "--verify", "MERGE_HEAD"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    assert merge_head.returncode == 0
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    assert f"{_PREFIX}/backups/pyproject.toml" in recorded.intents

    pyproject_path = project / _PREFIX / "backups" / "pyproject.toml"
    merged_text = pyproject_path.read_text()
    pyproject_path.chmod(0o755)
    raw_index_before = (project / ".git" / "index").read_bytes()
    journal_bytes = journal._update_journal_path(project).read_bytes()
    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
        patch("click.confirm", return_value=True),
    ):
        blocked = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert blocked.exit_code != 0
    assert (pyproject_path.stat().st_mode & 0o777) == 0o755
    assert (project / ".git" / "index").read_bytes() == raw_index_before
    assert journal._update_journal_path(project).read_bytes() == journal_bytes
    assert _git(project, "rev-parse", "HEAD") == pre_update_head
    mode_merge_head = subprocess.run(
        ["git", "rev-parse", "--verify", "MERGE_HEAD"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    assert mode_merge_head.returncode == 0
    assert journal._update_journal_path(project).exists()
    pyproject_path.chmod(0o644)
    pyproject_path.write_text("operator edit\n")
    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
        patch("click.confirm", return_value=True),
        patch(
            "quickscale_cli.commands._module_update_conflict._conflict_image",
            side_effect=RuntimeError("inspection interrupted"),
        ),
    ):
        interrupted = _invoke_update(
            project, monkeypatch, "--acknowledge-contract-vintage"
        )

    assert interrupted.exit_code != 0
    assert pyproject_path.read_text() == "operator edit\n"
    merge_head = subprocess.run(
        ["git", "rev-parse", "--verify", "MERGE_HEAD"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    assert merge_head.returncode == 0
    pyproject_path.write_text(merged_text)

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_io._publish_update_bytes",
        real_publish,
    )
    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
        patch("click.confirm", return_value=True),
    ):
        second = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert second.exit_code == 0, second.output
    assert journal._update_journal_path(project).exists() is False
    backups_pyproject = (project / _PREFIX / "backups" / "pyproject.toml").read_text()
    assert 'requests = "^2.32"' in backups_pyproject
    assert f'quickscale-core = "{QS_CORE_PIN}"' in backups_pyproject
    assert _git(project, "status", "--porcelain") == ""


def test_public_retry_recovers_a_journaled_managed_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A public retry restores a managed directory after a journaled rename failure."""
    project = _write_project(tmp_path)
    managed = project / "myapp" / "quickscale_managed"
    managed.mkdir()
    (managed / "__init__.py").write_text("")
    (managed / "social_urls.py").write_text("# baseline\n")
    for name in _MODULES:
        (project / _PREFIX / name / "pulled.py").write_text("# updated content\n")
    _git(project, "add", "-A", "--", "myapp/quickscale_managed", "modules")
    _git(project, "commit", "-qm", "managed and module baseline")
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    # Simulate the interrupted update: its managed tree is live and intended,
    # but the output receipt and set commit were lost.
    (managed / "social_urls.py").unlink()
    (managed / "other.py").write_text("# update output\n")
    journal._record_update_journal_intents(
        project,
        {"myapp/quickscale_managed": journal._digest_bytes(b"tree-placeholder\n")},
    )
    # The digest must match the live tree; record it through the ownership helper.
    journal._append_update_journal_outputs(
        project,
        {"myapp/quickscale_managed": _module_update_ownership._path_digest(managed)},
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None

    real_replace = os.replace

    def _fail_rename(source: object, target: object) -> None:
        if Path(target) == managed and Path(source).is_dir():
            raise OSError("managed directory rename refused")
        real_replace(source, target)

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_publication.os.replace",
        _fail_rename,
    )
    with (
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        first = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert first.exit_code != 0
    assert "managed directory rename refused" in first.output
    assert not managed.exists()
    assert journal._update_journal_path(project).exists()

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_publication.os.replace", real_replace
    )
    with (
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
    ):
        second = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert second.exit_code == 0, second.output
    assert (managed / "__init__.py").exists()
    assert (managed / "social_urls.py").read_text() == "# baseline\n"
    assert not (managed / "other.py").exists()
    assert journal._update_journal_path(project).exists() is False


def _write_nested_split_remote(tmp_path: Path) -> tuple[Path, str, str]:
    """Create a split remote whose package lives under quickscale_modules/."""
    remote = tmp_path / "nested-remote.git"
    subprocess.run(
        ["git", "init", "-q", "--bare", str(remote)], check=True, capture_output=True
    )
    work = tmp_path / "nested-split"
    work.mkdir()
    _git(work, "init", "-q")
    _git(work, "config", "user.name", "Test User")
    _git(work, "config", "user.email", "test@example.invalid")
    _git(work, "checkout", "-q", "-b", "splits/backups-module")
    (work / "module.yml").write_text(f'name: backups\nversion: "{CORE_VERSION}"\n')
    (work / "pulled.py").write_text("# old content\n")
    nested = work / "quickscale_modules" / "backups"
    nested.mkdir(parents=True)
    (nested / "pyproject.toml").write_text(
        f'[project]\nname = "quickscale-module-backups"\n'
        f'version = "{CORE_VERSION}"\nrequires-python = ">=3.14,<3.15"\n\n'
        '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        'quickscale-core = {path = "../../../quickscale_core"}\n'
    )
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "initial nested module content")
    initial = _git(work, "rev-parse", "HEAD")
    _git(work, "push", "-q", str(remote), "splits/backups-module")
    (work / "pulled.py").write_text("# updated content\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "updated nested module content")
    target = _git(work, "rev-parse", "HEAD")
    _git(work, "push", "-q", str(remote), "splits/backups-module")
    return remote, initial, target


def test_public_retry_recovers_a_nested_module_repin_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A nested install-path repin resumes after its output receipt is lost."""
    from quickscale_core.utils.git_subtree import run_git_subtree_add

    remote, initial, target = _write_nested_split_remote(tmp_path)
    project = _write_project(tmp_path)
    shutil.rmtree(project / _PREFIX / "backups")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "prepare for nested subtree add")
    run_git_subtree_add(
        prefix=f"{_PREFIX}/backups",
        remote=str(remote),
        branch=initial,
        squash=True,
        path=project,
    )
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    state_document["modules"]["backups"]["commit_sha"] = initial
    state_document["modules"]["backups"]["version"] = "0.88.0"
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    _git(project, "add", "-A", "--", _PREFIX, ".quickscale/state.yml")
    _git(project, "commit", "-qm", "nested module baseline")
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=(
            _ModuleUpdateTarget(
                "backups", CORE_VERSION, "splits/backups-module", target
            ),
        ),
    )
    nested = (
        project
        / _PREFIX
        / "backups"
        / "quickscale_modules"
        / "backups"
        / "pyproject.toml"
    )
    real_published = _module_update_finalize._record_dependency_published

    def _lost_receipt(project_path: Path, path: Path, content: bytes) -> None:
        if "quickscale_modules" in path.as_posix():
            raise RuntimeError("nested receipt lost")
        real_published(project_path, path, content)

    monkeypatch.setattr(
        _module_update_finalize, "_record_dependency_published", _lost_receipt
    )
    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
        patch("click.confirm", return_value=True),
    ):
        first = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert first.exit_code != 0
    assert "nested receipt lost" in first.output
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    assert (
        f"{_PREFIX}/backups/quickscale_modules/backups/pyproject.toml"
        in recorded.intents
    )
    assert "quickscale-core" in nested.read_text()
    assert "../../../quickscale_core" not in nested.read_text()
    assert journal._update_journal_path(project).exists()

    monkeypatch.setattr(
        _module_update_finalize,
        "_record_dependency_published",
        real_published,
    )
    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
        patch("click.confirm", return_value=True),
    ):
        second = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert second.exit_code == 0, second.output
    assert journal._update_journal_path(project).exists() is False
    state = StateManager(project).load()
    assert state is not None
    assert state.modules["backups"].commit_sha == target


def test_public_retry_refuses_a_state_copy_at_the_legacy_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The state intent owns only the authoritative state path, not a copy."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    intended = b"interrupted state copy\n"
    _module_update_finalize._record_update_journal_state_intent(
        project, journal._digest_bytes(intended)
    )
    copy_path = project / ".quickscale" / "config.yml"
    copy_path.write_bytes(intended)
    _git(project, "add", "--", ".quickscale/config.yml")
    journal_bytes = journal._update_journal_path(project).read_bytes()
    index_bytes = (project / ".git" / "index").read_bytes()

    with (
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            side_effect=_pull_side_effect(project),
        ) as mock_pull,
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(_module_update, "_module_matches_target", _fake_content_matcher),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code != 0
    assert "Uncommitted changes block the interrupted update's resume" in result.output
    assert ".quickscale/config.yml" in result.output
    mock_pull.assert_not_called()
    assert copy_path.read_bytes() == intended
    assert _git(project, "rev-parse", "HEAD") == pre_update_head
    assert (project / ".git" / "index").read_bytes() == index_bytes
    assert journal._update_journal_path(project).read_bytes() == journal_bytes


def test_public_retry_refuses_a_dangling_module_root_symlink(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A dangling symlink at a deleted module root is not a mid-restore absence."""
    project = _write_project(tmp_path)
    pre_update_head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=pre_update_head,
        targets=tuple(
            _ModuleUpdateTarget(name, CORE_VERSION, f"splits/{name}-module", "a" * 40)
            for name in _MODULES
        ),
    )
    module_root = project / _PREFIX / _MODULES[0]
    target = tmp_path / "missing-module-root"
    shutil.rmtree(module_root)
    module_root.symlink_to(target)
    assert not module_root.exists()
    assert module_root.is_symlink()
    journal_bytes = journal._update_journal_path(project).read_bytes()
    index_bytes = (project / ".git" / "index").read_bytes()

    with (
        patch("quickscale_core.utils.git_subtree.run_git_subtree_pull") as mock_pull,
    ):
        result = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert result.exit_code != 0
    assert "Uncommitted changes block the interrupted update's resume" in result.output
    mock_pull.assert_not_called()
    assert module_root.is_symlink()
    assert os.readlink(module_root) == str(target)
    assert _git(project, "rev-parse", "HEAD") == pre_update_head
    assert (project / ".git" / "index").read_bytes() == index_bytes
    assert journal._update_journal_path(project).read_bytes() == journal_bytes


def test_public_retry_after_wheel_publication_completes_the_repin(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A kill right after the candidate wheel publishes does not strand the retry.

    The wheel cache is owned per file through journal receipts, so the
    resumed update accepts its own published wheel, still refuses an
    unrelated cache file, and commits the repinned wheel on completion.
    """
    remote, initials, targets = _write_two_split_branches(tmp_path)
    for name in _MODULES:
        work = tmp_path / f"work-{name}"
        manifest_path = work / "module.yml"
        manifest_path.write_text(
            manifest_path.read_text() + "dependencies:\n  - quickscale-core\n"
        )
        _git(work, "add", "-A")
        _git(work, "commit", "-qm", "declare core dependency")
        targets[name] = _git(work, "rev-parse", "HEAD")
        _git(work, "push", "-q", "--force", str(remote), f"splits/{name}-module")
    project = _write_real_project(tmp_path, remote, initials)
    wheels_dir = project / ".quickscale" / "wheels"
    wheels_dir.mkdir(parents=True)
    baseline_wheel = "quickscale_core-0.89.0-py3-none-any.whl"
    candidate_wheel = "quickscale_core-0.90.0-py3-none-any.whl"
    (wheels_dir / baseline_wheel).write_bytes(b"baseline")
    pyproject_path = project / "pyproject.toml"
    pyproject_path.write_text(
        pyproject_path.read_text().replace(
            "[tool.poetry.dependencies]\n",
            "[tool.poetry.dependencies]\n"
            f'quickscale-core = {{path = ".quickscale/wheels/{baseline_wheel}"}}\n',
            1,
        )
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "wheel pin baseline")
    journal._write_update_journal(
        project,
        pre_update_head=_git(project, "rev-parse", "HEAD"),
        targets=tuple(
            _ModuleUpdateTarget(
                name, CORE_VERSION, f"splits/{name}-module", targets[name]
            )
            for name in _MODULES
        ),
    )

    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / candidate_wheel).write_bytes(b"candidate")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))

    real_resolve = _dependency_io._resolve_local_wheel_dependency

    def _kill_after_first_wheel(*args, **kwargs):
        result = real_resolve(*args, **kwargs)
        if result is not None:
            raise _SimulatedKill
        return result

    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
        patch(
            "quickscale_cli.utils._dependency_io._resolve_local_wheel_dependency",
            side_effect=_kill_after_first_wheel,
        ),
    ):
        with pytest.raises(_SimulatedKill):
            _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert journal._update_journal_path(project).exists()
    assert (wheels_dir / candidate_wheel).read_bytes() == b"candidate"
    assert baseline_wheel in pyproject_path.read_text()

    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE")
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "empty-prefix"))
    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
    ):
        refused_no_wheelhouse = _invoke_update(
            project, monkeypatch, "--acknowledge-contract-vintage"
        )

    assert refused_no_wheelhouse.exit_code != 0
    assert "cannot reproduce" in refused_no_wheelhouse.output
    assert candidate_wheel in refused_no_wheelhouse.output
    assert journal._update_journal_path(project).exists()
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))

    junk_wheel = wheels_dir / "unrelated-1.0-py3-none-any.whl"
    junk_wheel.write_bytes(b"junk")
    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
    ):
        refused = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert refused.exit_code != 0
    assert "Uncommitted changes block the interrupted update's resume" in refused.output
    assert journal._update_journal_path(project).exists()

    junk_wheel.unlink()
    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
    ):
        retried = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert retried.exit_code == 0, retried.output
    assert journal._update_journal_path(project).exists() is False
    assert (
        f'path = ".quickscale/wheels/{candidate_wheel}"' in pyproject_path.read_text()
    )
    assert candidate_wheel in _git(project, "ls-files", ".quickscale/wheels")
    assert _git(project, "status", "--porcelain") == ""


def test_public_retry_after_set_staging_keeps_wheels_out_of_rollback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A kill after the set commit stages wheels retries into one coherent set.

    The staged candidate wheel stays out of the scoped rollback commit, so
    the retry can finish the same repin instead of refusing its own
    recovery commit as foreign.
    """
    remote, initials, targets = _write_two_split_branches(tmp_path)
    for name in _MODULES:
        work = tmp_path / f"work-{name}"
        manifest_path = work / "module.yml"
        manifest_path.write_text(
            manifest_path.read_text() + "dependencies:\n  - quickscale-core\n"
        )
        _git(work, "add", "-A")
        _git(work, "commit", "-qm", "declare core dependency")
        targets[name] = _git(work, "rev-parse", "HEAD")
        _git(work, "push", "-q", "--force", str(remote), f"splits/{name}-module")
    project = _write_real_project(tmp_path, remote, initials)
    wheels_dir = project / ".quickscale" / "wheels"
    wheels_dir.mkdir(parents=True)
    baseline_wheel = "quickscale_core-0.89.0-py3-none-any.whl"
    candidate_wheel = "quickscale_core-0.90.0-py3-none-any.whl"
    (wheels_dir / baseline_wheel).write_bytes(b"baseline")
    pyproject_path = project / "pyproject.toml"
    pyproject_path.write_text(
        pyproject_path.read_text().replace(
            "[tool.poetry.dependencies]\n",
            "[tool.poetry.dependencies]\n"
            f'quickscale-core = {{path = ".quickscale/wheels/{baseline_wheel}"}}\n',
            1,
        )
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "wheel pin baseline")
    journal._write_update_journal(
        project,
        pre_update_head=_git(project, "rev-parse", "HEAD"),
        targets=tuple(
            _ModuleUpdateTarget(
                name, CORE_VERSION, f"splits/{name}-module", targets[name]
            )
            for name in _MODULES
        ),
    )

    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / candidate_wheel).write_bytes(b"candidate")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))

    real_run = subprocess.run
    killed: list[bool] = []

    def _kill_at_set_commit(*args, **kwargs):
        command = args[0] if args else kwargs.get("args")
        if (
            not killed
            and isinstance(command, (list, tuple))
            and list(command[:3]) == ["git", "commit", "-m"]
            and "update installed modules" in str(command[3])
        ):
            killed.append(True)
            raise _SimulatedKill
        return real_run(*args, **kwargs)

    patches = (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
    )
    with ExitStack() as stack:
        for patcher in patches:
            stack.enter_context(patcher)
        stack.enter_context(
            patch(
                "quickscale_cli.commands._module_update_io.subprocess.run",
                side_effect=_kill_at_set_commit,
            )
        )
        with pytest.raises(_SimulatedKill):
            _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert journal._update_journal_path(project).exists()
    staged = _git(project, "diff", "--cached", "--name-only")
    assert candidate_wheel in staged

    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE")
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "empty-prefix"))
    with ExitStack() as stack:
        for patcher in patches:
            stack.enter_context(patcher)
        refused_no_wheelhouse = _invoke_update(
            project, monkeypatch, "--acknowledge-contract-vintage"
        )

    assert refused_no_wheelhouse.exit_code != 0
    assert "cannot reproduce" in refused_no_wheelhouse.output
    assert journal._update_journal_path(project).exists()
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))

    with ExitStack() as stack:
        for patcher in patches:
            stack.enter_context(patcher)
        retried = _invoke_update(project, monkeypatch, "--acknowledge-contract-vintage")

    assert retried.exit_code == 0, retried.output
    assert journal._update_journal_path(project).exists() is False
    assert (
        f'path = ".quickscale/wheels/{candidate_wheel}"' in pyproject_path.read_text()
    )
    assert candidate_wheel in _git(project, "ls-files", ".quickscale/wheels")
    assert _git(project, "status", "--porcelain") == ""
    log_lines = _git(project, "log", "--pretty=%H %s").splitlines()
    assert sum("update installed modules" in line for line in log_lines) == 1
    rollback_commits = [
        line.split()[0] for line in log_lines if "roll back partial" in line
    ]
    for rollback_commit in rollback_commits:
        rollback_tree = _git(project, "ls-tree", "-r", "--name-only", rollback_commit)
        assert candidate_wheel not in rollback_tree
        rollback_module_pyproject = _git(
            project, "show", f"{rollback_commit}:modules/backups/pyproject.toml"
        )
        assert candidate_wheel not in rollback_module_pyproject


@pytest.mark.parametrize("suffix", [".whl", ".WHL"])
def test_unreproduced_journal_wheels_covers_accepted_suffix_spellings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    """Every suffix spelling wheel resolution accepts is checked on resume."""
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    name = f"quickscale_core-0.90.0-py3-none-any{suffix}"
    (wheelhouse / name).write_bytes(b"candidate")
    relative = f".quickscale/wheels/{name}"
    live = tmp_path / ".quickscale" / "wheels" / name
    live.parent.mkdir(parents=True)
    live.write_bytes(b"candidate")
    recorded = SimpleNamespace(
        outputs={relative: (journal._digest_bytes(b"candidate"),)},
        intents={},
    )
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "prefix"))
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    assert (
        _module_update_wheel_cache._unreproduced_journal_wheels(tmp_path, recorded)
        == []
    )

    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE")
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "empty-prefix"))
    assert _module_update_wheel_cache._unreproduced_journal_wheels(
        tmp_path, recorded
    ) == [relative]


def test_unreproduced_journal_wheels_ignores_unchanged_preimage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A live wheel identical to its committed preimage was never republished."""
    project = tmp_path / "project"
    wheels_dir = project / ".quickscale" / "wheels"
    wheels_dir.mkdir(parents=True)
    name = "quickscale_core-0.91.0-py3-none-any.whl"
    (wheels_dir / name).write_bytes(b"committed")
    (project / "pyproject.toml").write_text("pin\n")
    _git(project, "init", "-q")
    _git(project, "config", "user.name", "Test User")
    _git(project, "config", "user.email", "test@example.invalid")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    relative = f".quickscale/wheels/{name}"
    recorded = SimpleNamespace(
        pre_update_head=_git(project, "rev-parse", "HEAD"),
        outputs={},
        intents={relative: journal._digest_bytes(b"candidate")},
        publications={},
        publications_recorded=True,
    )
    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "empty-prefix"))
    assert (
        _module_update_wheel_cache._unreproduced_journal_wheels(project, recorded) == []
    )

    (wheels_dir / name).write_bytes(b"candidate")
    assert _module_update_wheel_cache._unreproduced_journal_wheels(
        project, recorded
    ) == [relative]


def test_wheel_output_proves_abandoned_intent_only_when_unreferenced(
    tmp_path: Path,
) -> None:
    """Terminal proof accepts an intent that never landed unless a pin needs it."""
    project = tmp_path / "project"
    project.mkdir()
    (project / "pyproject.toml").write_text("pin-old\n")
    _git(project, "init", "-q")
    _git(project, "config", "user.name", "Test User")
    _git(project, "config", "user.email", "test@example.invalid")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    baseline = _git(project, "rev-parse", "HEAD")
    candidate = "quickscale_core-0.90.0-py3-none-any.whl"
    relative = f".quickscale/wheels/{candidate}"
    journal_stub = SimpleNamespace(pre_update_head=baseline, targets=())
    intents = {relative: journal._digest_bytes(b"candidate")}

    assert _module_update_helpers._wheel_output_proves(
        project, {}, intents, relative, baseline, journal_stub
    )

    (project / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        f'quickscale-core = {{path = ".quickscale/wheels/{candidate}"}}\n'
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "pin candidate")
    set_commit = _git(project, "rev-parse", "HEAD")
    assert not _module_update_helpers._wheel_output_proves(
        project, {}, intents, relative, set_commit, journal_stub
    )


def test_wheel_output_proves_uses_the_effective_nested_layout(
    tmp_path: Path,
) -> None:
    """A shadowed flat pyproject cannot strand a set the nested layout completed."""
    project = tmp_path / "project"
    project.mkdir()
    (project / "pyproject.toml").write_text("pin-old\n")
    _git(project, "init", "-q")
    _git(project, "config", "user.name", "Test User")
    _git(project, "config", "user.email", "test@example.invalid")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    baseline = _git(project, "rev-parse", "HEAD")
    candidate = "quickscale_core-0.90.0-py3-none-any.whl"
    relative = f".quickscale/wheels/{candidate}"
    journal_stub = SimpleNamespace(
        pre_update_head=baseline, targets=(SimpleNamespace(name="backups"),)
    )
    intents = {relative: journal._digest_bytes(b"candidate")}
    flat = project / "modules" / "backups" / "pyproject.toml"
    flat.parent.mkdir(parents=True)
    flat.write_text(
        "[tool.poetry.dependencies]\n"
        f'quickscale-core = {{path = "../../../.quickscale/wheels/{candidate}"}}\n'
    )
    nested = (
        project
        / "modules"
        / "backups"
        / "quickscale_modules"
        / "backups"
        / "pyproject.toml"
    )
    nested.parent.mkdir(parents=True)
    nested.write_text(
        '[tool.poetry.dependencies]\nquickscale-core = ">=0.91.0,<0.92.0"\n'
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "shadowed flat pin")
    set_commit = _git(project, "rev-parse", "HEAD")
    assert _module_update_helpers._wheel_output_proves(
        project, {}, intents, relative, set_commit, journal_stub
    )

    nested.write_text(
        "[tool.poetry.dependencies]\n"
        f'quickscale-core = {{path = "../../../../.quickscale/wheels/{candidate}"}}\n'
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "effective nested pin")
    set_commit = _git(project, "rev-parse", "HEAD")
    assert not _module_update_helpers._wheel_output_proves(
        project, {}, intents, relative, set_commit, journal_stub
    )


def test_unreproduced_journal_wheels_ignores_unpublished_intent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An intent whose rename never landed needs no reproduction; a live wheel does."""
    name = "quickscale_core-0.90.0-py3-none-any.whl"
    relative = f".quickscale/wheels/{name}"
    intent_only = SimpleNamespace(
        outputs={},
        intents={relative: journal._digest_bytes(b"candidate")},
    )
    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "empty-prefix"))
    assert (
        _module_update_wheel_cache._unreproduced_journal_wheels(tmp_path, intent_only)
        == []
    )

    live = tmp_path / ".quickscale" / "wheels" / name
    live.parent.mkdir(parents=True)
    live.write_bytes(b"candidate")
    assert _module_update_wheel_cache._unreproduced_journal_wheels(
        tmp_path, intent_only
    ) == [relative]

    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / name).write_bytes(b"candidate")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    assert (
        _module_update_wheel_cache._unreproduced_journal_wheels(tmp_path, intent_only)
        == []
    )


def test_unreproduced_journal_wheels_rejects_a_superseded_intent_wheel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A superseded intent's wheel never reproduces the live publication."""
    name = "quickscale_core-0.90.0-py3-none-any.whl"
    relative = f".quickscale/wheels/{name}"
    superseded = b"superseded candidate\n"
    published = b"published candidate\n"
    # The first publication is a recorded output and the second replaced
    # its intent; both digests stay in the journal as history.
    recorded = SimpleNamespace(
        outputs={
            relative: (
                journal._digest_bytes(superseded),
                journal._digest_bytes(published),
            )
        },
        intents={relative: journal._digest_bytes(published)},
    )
    live = tmp_path / ".quickscale" / "wheels" / name
    live.parent.mkdir(parents=True)
    live.write_bytes(published)

    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / name).write_bytes(superseded)
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "empty-prefix"))
    assert _module_update_wheel_cache._unreproduced_journal_wheels(
        tmp_path, recorded
    ) == [relative]

    (wheelhouse / name).write_bytes(published)
    assert (
        _module_update_wheel_cache._unreproduced_journal_wheels(tmp_path, recorded)
        == []
    )


def test_unreproduced_journal_wheels_requires_a_receipted_baseline_wheel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A baseline-equal wheel with a publication receipt still needs exact reproduction."""
    project = tmp_path / "project"
    wheels_dir = project / ".quickscale" / "wheels"
    wheels_dir.mkdir(parents=True)
    name = "quickscale_core-0.91.0-py3-none-any.whl"
    (wheels_dir / name).write_bytes(b"published\n")
    (project / "pyproject.toml").write_text("pin\n")
    _git(project, "init", "-q")
    _git(project, "config", "user.name", "Test User")
    _git(project, "config", "user.email", "test@example.invalid")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    relative = f".quickscale/wheels/{name}"
    recorded = SimpleNamespace(
        pre_update_head=_git(project, "rev-parse", "HEAD"),
        outputs={
            relative: (
                journal._digest_bytes(b"superseded\n"),
                journal._digest_bytes(b"published\n"),
            )
        },
        intents={relative: journal._digest_bytes(b"published\n")},
    )

    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / name).write_bytes(b"superseded\n")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "empty-prefix"))
    assert _module_update_wheel_cache._unreproduced_journal_wheels(
        project, recorded
    ) == [relative]

    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE")
    assert _module_update_wheel_cache._unreproduced_journal_wheels(
        project, recorded
    ) == [relative]

    (wheelhouse / name).write_bytes(b"published\n")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    assert (
        _module_update_wheel_cache._unreproduced_journal_wheels(project, recorded) == []
    )


def test_unreproduced_journal_wheels_ignores_a_promoted_baseline_intent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A superseded intent promoted to outputs never landed; the baseline needs no wheelhouse."""
    project = tmp_path / "project"
    wheels_dir = project / ".quickscale" / "wheels"
    wheels_dir.mkdir(parents=True)
    name = "quickscale_core-0.91.0-py3-none-any.whl"
    (wheels_dir / name).write_bytes(b"baseline\n")
    (project / "pyproject.toml").write_text("pin\n")
    _git(project, "init", "-q")
    _git(project, "config", "user.name", "Test User")
    _git(project, "config", "user.email", "test@example.invalid")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    relative = f".quickscale/wheels/{name}"
    journal._write_update_journal(
        project,
        pre_update_head=_git(project, "rev-parse", "HEAD"),
        targets=(
            _ModuleUpdateTarget("auth", CORE_VERSION, "splits/auth-module", "a" * 40),
        ),
    )
    # Neither rename lands: the first intent is superseded before publication,
    # which promotes its digest into outputs without publishing it.
    journal._record_update_journal_intents(
        project, {relative: journal._digest_bytes(b"baseline\n")}
    )
    journal._record_update_journal_intents(
        project, {relative: journal._digest_bytes(b"superseded\n")}
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    assert recorded.outputs[relative] == (journal._digest_bytes(b"baseline\n"),)

    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "empty-prefix"))
    assert (
        _module_update_wheel_cache._unreproduced_journal_wheels(project, recorded) == []
    )


def test_unreproduced_journal_wheels_requires_exact_after_real_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A receipted baseline-equal publication needs its exact wheel, whoever wrote the journal."""
    project = tmp_path / "project"
    wheels_dir = project / ".quickscale" / "wheels"
    wheels_dir.mkdir(parents=True)
    name = "quickscale_core-0.91.0-py3-none-any.whl"
    (wheels_dir / name).write_bytes(b"published\n")
    (project / "pyproject.toml").write_text("pin\n")
    _git(project, "init", "-q")
    _git(project, "config", "user.name", "Test User")
    _git(project, "config", "user.email", "test@example.invalid")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    relative = f".quickscale/wheels/{name}"
    journal._write_update_journal(
        project,
        pre_update_head=_git(project, "rev-parse", "HEAD"),
        targets=(
            _ModuleUpdateTarget("auth", CORE_VERSION, "splits/auth-module", "a" * 40),
        ),
    )
    journal._record_update_journal_intents(
        project, {relative: journal._digest_bytes(b"superseded\n")}
    )
    journal._record_update_journal_intents(
        project, {relative: journal._digest_bytes(b"published\n")}
    )
    _module_update_finalize._record_dependency_published(
        project, project / relative, b"published\n"
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    assert recorded.publications_recorded is True
    assert recorded.publications[relative] == (journal._digest_bytes(b"published\n"),)

    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / name).write_bytes(b"superseded\n")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "empty-prefix"))
    assert _module_update_wheel_cache._unreproduced_journal_wheels(
        project, recorded
    ) == [relative]

    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE")
    assert _module_update_wheel_cache._unreproduced_journal_wheels(
        project, recorded
    ) == [relative]

    (wheelhouse / name).write_bytes(b"published\n")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    assert (
        _module_update_wheel_cache._unreproduced_journal_wheels(project, recorded) == []
    )


def test_unreproduced_journal_wheels_refuses_an_ambiguous_legacy_baseline_wheel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A v3 journal cannot prove a baseline wheel unpublished, so exact reproduction decides."""
    project = tmp_path / "project"
    wheels_dir = project / ".quickscale" / "wheels"
    wheels_dir.mkdir(parents=True)
    name = "quickscale_core-0.91.0-py3-none-any.whl"
    (wheels_dir / name).write_bytes(b"published\n")
    (project / "pyproject.toml").write_text("pin\n")
    _git(project, "init", "-q")
    _git(project, "config", "user.name", "Test User")
    _git(project, "config", "user.email", "test@example.invalid")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    relative = f".quickscale/wheels/{name}"
    journal._write_update_journal(
        project,
        pre_update_head=_git(project, "rev-parse", "HEAD"),
        targets=(
            _ModuleUpdateTarget("auth", CORE_VERSION, "splits/auth-module", "a" * 40),
        ),
    )
    # The persisted shape a pre-separation writer left for both the
    # receipted and the untouched history: outputs in first-seen order.
    payload = yaml.safe_load(journal._update_journal_path(project).read_text())
    payload["version"] = "3"
    payload.pop("publications", None)
    payload.pop("publications_recorded", None)
    payload["outputs"] = {
        relative: [
            journal._digest_bytes(b"published\n"),
            journal._digest_bytes(b"superseded\n"),
        ]
    }
    payload["intents"] = {relative: journal._digest_bytes(b"published\n")}
    journal._update_journal_path(project).write_text(yaml.safe_dump(payload))
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    assert recorded.publications_recorded is False

    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / name).write_bytes(b"superseded\n")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "empty-prefix"))
    assert _module_update_wheel_cache._unreproduced_journal_wheels(
        project, recorded
    ) == [relative]

    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE")
    assert _module_update_wheel_cache._unreproduced_journal_wheels(
        project, recorded
    ) == [relative]

    (wheelhouse / name).write_bytes(b"published\n")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    assert (
        _module_update_wheel_cache._unreproduced_journal_wheels(project, recorded) == []
    )


def test_unreproduced_journal_wheels_rejects_an_unreceipted_live_wheel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only a live wheel the journal receipted can be reproduced."""
    name = "quickscale_core-0.90.0-py3-none-any.whl"
    relative = f".quickscale/wheels/{name}"
    recorded = SimpleNamespace(
        outputs={relative: (journal._digest_bytes(b"receipted\n"),)},
        intents={relative: journal._digest_bytes(b"receipted\n")},
    )
    live = tmp_path / ".quickscale" / "wheels" / name
    live.parent.mkdir(parents=True)
    live.write_bytes(b"unreceipted\n")

    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / name).write_bytes(b"unreceipted\n")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "empty-prefix"))
    assert _module_update_wheel_cache._unreproduced_journal_wheels(
        tmp_path, recorded
    ) == [relative]
