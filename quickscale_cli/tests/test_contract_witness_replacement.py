"""Transition and stale-witness controls for the replaced adoption witnesses."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Iterable
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock

import click
import pytest
import yaml
from click.testing import CliRunner

from test_contract_vintage_enforcement import (
    _run_no_delta_apply,
    _state,
    _stub_sealed_installation_proof as _stub_sealed_installation_proof,
    _write_declared_content_checks,
)
import quickscale_cli.commands._context as _context
import quickscale_cli.commands._context_provenance as _context_provenance
import quickscale_cli.commands._module_embed as _module_embed
import quickscale_cli.commands._module_shared as _module_shared
import quickscale_cli.commands._module_update as _module_update
import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._module_update_seal as _module_update_seal
import quickscale_cli.commands._runtime as _runtime
import quickscale_cli.commands._state as _state_module
import quickscale_cli.commands._steps as _steps_module
import quickscale_cli.utils._dependency_io as _dependency_io
import quickscale_cli.commands.apply_support as _apply_support
import quickscale_cli.commands._generation as _generation
import quickscale_cli.commands._finalize as _finalize
from quickscale_cli.commands._context_contract import (
    _enforce_apply_contract_vintage_preflight,
)
from quickscale_cli.commands._module_update import update
from quickscale_cli.commands._module_update_journal import _ModuleUpdateTarget
import quickscale_core.advisory_lock as _advisory_lock
from quickscale_cli.commands import apply_command, status_command
from quickscale_cli.commands.contract_vintage import (
    active_contract_steps,
    apply_automatic_contract_adoption,
    apply_contract_adoption,
    enforce_adoption_content,
    load_shipped_contract_manifests,
    record_automatic_contract_adoption,
    record_contract_adoption,
    recorded_step_content_failures,
)
from quickscale_cli.commands._contract_vintage_tokens import project_step_version_key
from quickscale_core.apply import LedgerManager, RecoveryLedger, ResumeCheckpoint
from quickscale_core.manifest import load_project_contract_vintage
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.schema.config_schema import validate_config
from quickscale_core.schema.state_schema import StateManager

_DECLARATION = load_project_contract_vintage()
_BY_ID = {step.id: step for step in _DECLARATION.steps}
_FINALIZER_STEP = _BY_ID["orgs-restore-finalizer-chain-order"]
_KIT_STEP = _BY_ID["ui-kit-lockstep-adoption"]
_NEW_IDS = (_FINALIZER_STEP.id, _KIT_STEP.id)
_KIT_TOKEN = project_step_version_key(_KIT_STEP)
_NEW_TOKENS = (project_step_version_key(_FINALIZER_STEP), _KIT_TOKEN)
_OLD_IDS = (*_FINALIZER_STEP.supersedes, *_KIT_STEP.supersedes)


def _assert_kit_absent(adopted: Iterable[str] | None) -> None:
    """Reject either token form for the kit successor step."""
    tokens = set(adopted or ())
    assert _KIT_TOKEN not in tokens
    assert _KIT_STEP.id not in tokens


def _assert_new_absent(adopted: Iterable[str] | None) -> None:
    """Reject either token form for both successor witnesses."""
    tokens = set(adopted or ())
    assert set(_NEW_IDS).isdisjoint(tokens)
    assert set(_NEW_TOKENS).isdisjoint(tokens)


_BASELINE_STEPS = tuple(
    step.id for step in _DECLARATION.steps if step.minimum <= "0.90.0"
) + tuple(
    vintage_id
    for manifest in load_shipped_contract_manifests(("orgs",)).values()
    if manifest.contract_vintage is not None
    and manifest.contract_vintage.id is not None
    for vintage_id in (manifest.contract_vintage.id,)
)


@pytest.fixture(autouse=True)
def _stub_module_content_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fixtures embed modules without a real subtree history."""
    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_guard._collect_module_content_drift",
        lambda state, project_path: [],
    )


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    return project


def _baseline_state(project: Path):
    state = _state(
        "0.90.0",
        modules=("orgs",),
        adopted_steps=_BASELINE_STEPS,
    )
    from quickscale_core.schema.state_schema import StateManager

    StateManager(project).save(state)
    return state


def test_older_installed_baseline_keeps_recorded_ids_and_status_is_idempotent(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A 0.90 fixture stays readable, exposes both successors, and repeats cleanly."""
    project = _project(tmp_path)
    state = _baseline_state(project)
    state_file = project / ".quickscale" / "state.yml"
    state_bytes = state_file.read_bytes()
    monkeypatch.chdir(project)

    first = CliRunner().invoke(status_command.status, ["--json"])
    second = CliRunner().invoke(status_command.status, ["--json"])

    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output
    assert first.output == second.output
    diagnostics = json.loads(first.output)["drift"]["contract_vintage"]
    behind_ids = {
        cast(dict[str, object], entry)["id"]
        for entry in cast(list[object], diagnostics["project_steps_behind"])
    }
    active_ids = {
        step.id
        for step in active_contract_steps(_DECLARATION.steps, "0.90.0", "0.90.0")
    }
    assert diagnostics["project_contract"] == "0.90.0"
    assert diagnostics["project_step_count"] == len(active_ids)
    assert set(_NEW_IDS) <= behind_ids
    assert set(_OLD_IDS).isdisjoint(behind_ids)
    assert diagnostics["content_check_failure_count"] == 0
    assert state_file.read_bytes() == state_bytes
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert set(reloaded.project.adopted_contract_steps or ()) == set(
        state.project.adopted_contract_steps or ()
    )
    for old_id in _OLD_IDS:
        assert old_id in _BY_ID
        assert _BY_ID[old_id].content_check is not None


def test_already_adopted_project_records_successors_and_keeps_old_ids(
    tmp_path: Path,
) -> None:
    """The replacement transition adds new ids without dropping recorded history."""
    project = _project(tmp_path)
    state = _baseline_state(project)

    recorded = record_contract_adoption(state, project)

    assert recorded == "0.91.0"
    assert state.project.project_contract == "0.91.0"
    adopted = set(state.project.adopted_contract_steps or ())
    assert set(_OLD_IDS) <= adopted
    assert set(_NEW_TOKENS) <= adopted
    state_bytes = (project / ".quickscale" / "state.yml").read_bytes()

    recorded_again = record_contract_adoption(state, project)

    assert recorded_again == "0.91.0"
    assert set(state.project.adopted_contract_steps or ()) == adopted
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_bytes
    assert recorded_step_content_failures(state, project) == ()


def test_stale_finalizer_and_kit_witnesses_stay_outstanding_after_adoption(
    tmp_path: Path,
) -> None:
    """Old ids do not admit a stale implementation; superseded checks raise no drift."""
    project = _project(tmp_path)
    state = _baseline_state(project)
    repo_source = (
        Path(__file__).parents[2]
        / "quickscale_modules/orgs/src/quickscale_modules_orgs/_restore_lease.py"
    ).read_text(encoding="utf-8")
    fixed_loop = (
        "    for row in prior:\n"
        "        problem = _supersede_problem(\n"
        "            started_at=row[1],\n"
        "            finished_at=row[2],\n"
        "            outcome=row[3],\n"
        "            cross_database=row[5],\n"
        "            retry_started_at=current[1],\n"
        "        )\n"
        "        if problem is not None:\n"
        "            raise PurgeAuthorityError(problem)\n"
        "        if row[3] in RESOLVED_RESTORE_ATTEMPT_OUTCOMES:\n"
        "            delete_ids.append(row[0])\n"
        "            continue\n"
    )
    stale_loop = (
        "    for row in prior:\n"
        "        if row[3] in RESOLVED_RESTORE_ATTEMPT_OUTCOMES:\n"
        "            delete_ids.append(row[0])\n"
        "            continue\n"
        "        problem = _supersede_problem(\n"
        "            started_at=row[1],\n"
        "            finished_at=row[2],\n"
        "            outcome=row[3],\n"
        "            cross_database=row[5],\n"
        "            retry_started_at=current[1],\n"
        "        )\n"
        "        if problem is not None:\n"
        "            raise PurgeAuthorityError(problem)\n"
    )
    assert fixed_loop in repo_source
    stale_source = repo_source.replace(fixed_loop, stale_loop)
    (project / "modules/orgs/src/quickscale_modules_orgs/_restore_lease.py").write_text(
        stale_source, encoding="utf-8"
    )
    settings_path = project / "example/settings/base.py"
    settings_path.write_text(
        settings_path.read_text(encoding="utf-8")
        .replace("from quickscale_ui.settings import KIT_APPS\n", "")
        .replace("INSTALLED_APPS = [*KIT_APPS]\n", ""),
        encoding="utf-8",
    )
    pyproject_path = project / "pyproject.toml"
    pyproject_path.write_text(
        "\n".join(
            line
            for line in pyproject_path.read_text(encoding="utf-8").splitlines()
            if not line.startswith("quickscale-ui =")
        )
        + "\n",
        encoding="utf-8",
    )

    adoption = apply_contract_adoption(state, project_path=project)

    assert adoption is not None
    assert not adoption.complete
    failed_ids = {failure.step_id for failure in adoption.failed_checks}
    assert set(_NEW_IDS) <= failed_ids
    assert set(_NEW_IDS) <= set(adoption.outstanding_steps)
    adopted = set(state.project.adopted_contract_steps or ())
    assert set(_OLD_IDS) <= adopted
    _assert_new_absent(adopted)
    assert state.project.project_contract == "0.90.0"

    # Removing the old v2 comment fails that superseded text check only; the
    # active window no longer re-verifies the replaced witnesses.
    (project / "modules/orgs/src/quickscale_modules_orgs/_restore_lease.py").write_text(
        stale_source.replace(
            "    # The shared predicate runs before the resolved-row deletion; equal starts refuse.\n",
            "",
        ),
        encoding="utf-8",
    )
    failures = recorded_step_content_failures(state, project)
    assert set(_OLD_IDS).isdisjoint({failure.step_id for failure in failures})


def test_kit_successor_rejects_disjoint_declared_pins_and_preserves_old_ids(
    tmp_path: Path,
) -> None:
    """A stale UI pin that excludes the core release cannot record the kit step."""
    project = _project(tmp_path)
    state = _baseline_state(project)
    old_adopted = set(state.project.adopted_contract_steps or ())
    pyproject_path = project / "pyproject.toml"
    pyproject_path.write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.90.0,<0.91.0"\n',
        encoding="utf-8",
    )

    stale = apply_contract_adoption(state, project_path=project)

    assert stale is not None
    assert not stale.complete
    assert _KIT_STEP.id in {failure.step_id for failure in stale.failed_checks}
    _assert_kit_absent(state.project.adopted_contract_steps)
    assert old_adopted <= set(state.project.adopted_contract_steps or ())
    assert state.project.project_contract == "0.90.0"

    pyproject_path.write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        'quickscale-core = ">=0.90.0,<0.91.0"\n'
        'quickscale-ui = ">=0.90.0,<0.91.0"\n',
        encoding="utf-8",
    )
    prior_release = apply_contract_adoption(state, project_path=project)

    assert prior_release is not None
    assert not prior_release.complete
    assert _KIT_STEP.id in {failure.step_id for failure in prior_release.failed_checks}
    _assert_kit_absent(state.project.adopted_contract_steps)
    assert old_adopted <= set(state.project.adopted_contract_steps or ())
    assert state.project.project_contract == "0.90.0"

    pyproject_path.write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    matching = apply_contract_adoption(state, project_path=project)

    assert matching is not None
    assert matching.complete
    assert _KIT_TOKEN in (state.project.adopted_contract_steps or ())
    assert old_adopted <= set(state.project.adopted_contract_steps or ())
    assert state.project.project_contract == "0.91.0"


def test_recorded_lockstep_proof_is_rechecked_before_vintage_completion(
    tmp_path: Path,
) -> None:
    """A recorded kit proof must still verify before the vintage advances."""
    project = _project(tmp_path)
    state = _baseline_state(project)
    old_adopted = set(state.project.adopted_contract_steps or ())
    pending_target = project / "modules/orgs/src/quickscale_modules_orgs/middleware.py"
    pending_source = pending_target.read_text(encoding="utf-8")
    pending_target.write_text("# orgs middleware witness pending\n", encoding="utf-8")
    pyproject_path = project / "pyproject.toml"
    pyproject_path.write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )

    record_contract_adoption(state, project)

    assert state.project.project_contract == "0.90.0"
    assert state.project.contract_version == "0.90.0"
    assert _KIT_TOKEN in (state.project.adopted_contract_steps or ())
    assert old_adopted <= set(state.project.adopted_contract_steps or ())
    adopted_before_refusal = list(state.project.adopted_contract_steps or ())

    pending_target.write_text(pending_source, encoding="utf-8")
    pyproject_path.write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        'quickscale-core = ">=0.90.0,<0.91.0"\n'
        'quickscale-ui = ">=0.90.0,<0.91.0"\n',
        encoding="utf-8",
    )

    with pytest.raises(click.ClickException) as automatic_error:
        record_automatic_contract_adoption(state, project)
    assert "ui-kit-lockstep-adoption" in str(automatic_error.value)
    assert state.project.contract_version == "0.90.0"
    assert state.project.adopted_contract_steps == adopted_before_refusal
    with pytest.raises(click.ClickException) as confirmation_error:
        record_contract_adoption(state, project)
    assert "ui-kit-lockstep-adoption" in str(confirmation_error.value)
    assert state.project.contract_version == "0.90.0"
    assert state.project.adopted_contract_steps == adopted_before_refusal

    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.project.project_contract == "0.90.0"
    assert reloaded.project.contract_version == "0.90.0"
    assert _KIT_TOKEN in (reloaded.project.adopted_contract_steps or ())
    assert old_adopted <= set(reloaded.project.adopted_contract_steps or ())

    pyproject_path.write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    record_contract_adoption(state, project)

    assert state.project.project_contract == "0.91.0"
    assert state.project.contract_version == "0.91.0"
    assert _KIT_TOKEN in (state.project.adopted_contract_steps or ())
    assert old_adopted <= set(state.project.adopted_contract_steps or ())


def _without_root_ui_pin(project: Path) -> None:
    (project / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        'quickscale-core = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )


def _add_root_ui_pin(project: Path) -> None:
    pyproject = project / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    if "quickscale-ui =" in text:
        return
    pyproject.write_text(
        text.replace(
            "[tool.poetry.dependencies]\n",
            '[tool.poetry.dependencies]\nquickscale-ui = ">=0.91.0,<0.92.0"\n',
            1,
        ),
        encoding="utf-8",
    )


def _git_commit_baseline(project: Path) -> None:
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Test User"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=project, check=True, capture_output=True, text=True)


def _run_plain_update(project: Path, monkeypatch, *, sync_adds_pin: bool):
    calls: list[str] = []

    def _fixture_seal_tree(
        project_path: Path, remote: str, module: str, version: str, commit_sha: str
    ) -> str:
        """Supply the sealed tree for the synthetic pull, without Git transport."""
        assert version == "0.91.0" and commit_sha == "a" * 40
        return subprocess.check_output(
            ["git", "rev-parse", f"HEAD:modules/{module}"],
            cwd=project_path,
            text=True,
        ).strip()

    def _sync(name: str, options: object, **kwargs: object) -> bool:
        del name, options, kwargs
        calls.append("sync")
        if sync_adds_pin:
            _add_root_ui_pin(project)
        return True

    def _update(
        name: str,
        module_state: object,
        remote: str,
        no_preview: bool,
        *,
        seal_plan: object | None = None,
    ) -> _ModuleUpdateTarget:
        del module_state, remote, no_preview, seal_plan
        return _ModuleUpdateTarget(
            name,
            "0.91.0",
            f"splits/{name}-module",
            "a" * 40,
        )

    monkeypatch.chdir(project)
    monkeypatch.setattr(_module_shared, "_validate_update_environment", Mock())
    monkeypatch.setattr(_module_shared, "_warn_version_drift_for_update", Mock())
    monkeypatch.setattr(
        _module_shared, "_validate_module_readiness", Mock(return_value=True)
    )
    monkeypatch.setattr(_module_update, "_update_single_module", _update)
    monkeypatch.setattr(_module_update_seal, "_sealed_tag_tree", _fixture_seal_tree)
    monkeypatch.setattr(_module_embed, "_sync_module_dependencies", _sync)
    monkeypatch.setattr(
        _module_update_io,
        "_regenerate_and_record_managed_wiring",
        lambda *args, **kwargs: (True, "regenerated"),
    )
    monkeypatch.setattr(_advisory_lock, "AdvisoryLock", Mock(return_value=Mock()))
    monkeypatch.setattr("click.confirm", Mock(return_value=True))
    result = CliRunner().invoke(update, ["--no-preview", "--yes"])
    return result, calls


def test_plain_update_defers_a_root_pin_the_pending_sync_supplies(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A missing root kit pin is deferred to update's dependency sync."""
    project = _project(tmp_path)
    _baseline_state(project)
    _without_root_ui_pin(project)
    _git_commit_baseline(project)

    result, calls = _run_plain_update(project, monkeypatch, sync_adds_pin=True)

    assert result.exit_code == 0, result.output
    assert calls == ["sync"]
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.project.project_contract == "0.91.0"
    adopted = set(reloaded.project.adopted_contract_steps or ())
    assert set(_OLD_IDS) <= adopted
    assert set(_NEW_TOKENS) <= adopted


def test_plain_update_does_not_record_successor_when_sync_leaves_pin_missing(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """The post-sync recorded check decides publication.

    A pin the pending sync leaves missing breaks recorded package
    proofs, so the plain update rejects the stale finalization before
    the state write: the successor stays unrecorded and the baseline
    state, journal included, is kept for the retry.
    """
    project = _project(tmp_path)
    _baseline_state(project)
    _without_root_ui_pin(project)
    _git_commit_baseline(project)
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    result, calls = _run_plain_update(project, monkeypatch, sync_adds_pin=False)

    assert result.exit_code == 1, result.output
    assert "quickscale-ui" in result.output
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert (project / ".quickscale" / "update-journal.yml").exists()
    assert calls == ["sync"]
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = set(reloaded.project.adopted_contract_steps or ())
    assert set(_OLD_IDS) <= adopted
    _assert_kit_absent(adopted)
    assert reloaded.project.project_contract == "0.90.0"


def test_plain_update_refusal_names_a_working_recovery_path(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """The prescribed manual path recovers directly from the first refusal.

    Commit the tracked fix, remove the journal and the interrupted
    transaction's staging directory, then a fresh update records the
    successor — no intervening retry, which would clear the stage as a
    side effect and mask a missing staging instruction.
    """
    project = _project(tmp_path)
    _baseline_state(project)
    _without_root_ui_pin(project)
    _git_commit_baseline(project)

    refused, calls = _run_plain_update(project, monkeypatch, sync_adds_pin=False)

    assert refused.exit_code == 1, refused.output
    assert "--acknowledge-contract-vintage" in refused.output
    assert "git reset --mixed <pre_update_head>" in refused.output
    assert "restore --staged --worktree -- ." in refused.output
    assert "preserve pre-existing ignored files such as .env" in refused.output
    assert ".quickscale/update-staging/" in refused.output
    assert (project / ".quickscale" / "update-staging").is_dir()
    assert calls == ["sync"]

    # Guidance order: reset and restore tracked files to the journal
    # baseline, drop the journal and stage before committing, so the
    # commit cannot sweep the untracked journal into git history.
    journal_doc = yaml.safe_load(
        (project / ".quickscale" / "update-journal.yml").read_text()
    )
    subprocess.run(
        ["git", "reset", "--mixed", journal_doc["pre_update_head"]],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "restore", "--staged", "--worktree", "--", "."],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    )
    _add_root_ui_pin(project)
    (project / ".quickscale" / "update-journal.yml").unlink()
    shutil.rmtree(project / ".quickscale" / "update-staging")
    _git_commit_baseline(project)
    recovered, calls = _run_plain_update(project, monkeypatch, sync_adds_pin=False)

    assert recovered.exit_code == 0, recovered.output
    assert calls == ["sync"]
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.project.project_contract == "0.91.0"
    adopted = set(reloaded.project.adopted_contract_steps or ())
    assert set(_OLD_IDS) <= adopted
    assert set(_NEW_TOKENS) <= adopted


def test_plain_retry_over_an_uncommitted_tracked_fix_refuses(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Resume ownership refuses the tracked repair the shared text suggests."""
    project = _project(tmp_path)
    _baseline_state(project)
    _without_root_ui_pin(project)
    _git_commit_baseline(project)

    refused, _calls = _run_plain_update(project, monkeypatch, sync_adds_pin=False)
    assert refused.exit_code == 1, refused.output

    _add_root_ui_pin(project)
    blocked, _calls = _run_plain_update(project, monkeypatch, sync_adds_pin=False)
    assert blocked.exit_code == 1, blocked.output
    assert "Uncommitted changes block the interrupted update's resume" in (
        blocked.output
    )


def test_plain_no_delta_apply_refuses_a_missing_root_pin_with_a_diagnostic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A no-delta apply never runs dependency sync, so it refuses the gap."""
    project = _project(tmp_path)
    active_ids = [
        step.id
        for step in active_contract_steps(_DECLARATION.steps, "0.90.0", "0.90.0")
    ]
    state = _state(
        "0.90.0",
        modules=("orgs",),
        adopted_steps=tuple(
            step_id for step_id in active_ids if step_id != _KIT_STEP.id
        ),
    )
    StateManager(project).save(state)
    _without_root_ui_pin(project)

    result, execute = _run_no_delta_apply(monkeypatch, tmp_path, project, state)

    assert result.exit_code == 1, result.output
    assert execute.call_count == 0
    assert "ui-kit-lockstep-adoption" in result.output
    assert "quickscale-ui" in result.output


def _supplier_staging_config(tmp_path: Path) -> Path:
    config_path = tmp_path / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: example\n"
        "  package: example\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  auth: {}\n"
        "  orgs: {}\n"
        "docker:\n"
        "  start: false\n",
        encoding="utf-8",
    )
    return config_path


def _orgs_only_staging_config(tmp_path: Path) -> Path:
    config_path = tmp_path / "quickscale-orgs.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: example\n"
        "  package: example\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  orgs: {}\n"
        "docker:\n"
        "  start: false\n",
        encoding="utf-8",
    )
    return config_path


def _staged_supplier_state(project: Path):
    active_ids = [
        step.id
        for step in active_contract_steps(_DECLARATION.steps, "0.90.0", "0.90.0")
    ]
    vintage_ids = tuple(
        manifest.contract_vintage.id
        for manifest in load_shipped_contract_manifests(("auth", "orgs")).values()
        if manifest.contract_vintage is not None
        and manifest.contract_vintage.id is not None
    )
    state = _state(
        "0.90.0",
        modules=(),
        adopted_steps=tuple(
            step_id for step_id in active_ids if step_id != _KIT_STEP.id
        )
        + vintage_ids,
    )
    StateManager(project).save(state)
    return state


def test_apply_preflight_defers_pin_when_invocation_installs_a_supplier(
    tmp_path: Path,
) -> None:
    """An invocation that embeds a supplier admits the deferred pin repair."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=())
    state = _staged_supplier_state(project)
    _without_root_ui_pin(project)
    config_path = _supplier_staging_config(tmp_path)

    _enforce_apply_contract_vintage_preflight(config_path, project, acknowledged=False)
    apply_automatic_contract_adoption(state, project)
    _assert_kit_absent(state.project.adopted_contract_steps)

    _add_root_ui_pin(project)
    apply_automatic_contract_adoption(state, project)
    assert _KIT_TOKEN in (state.project.adopted_contract_steps or ())
    assert state.project.project_contract == "0.91.0"


def test_post_write_gate_rechecks_adopted_kit_module_targets(
    tmp_path: Path,
) -> None:
    """Old module bytes refuse; current bytes pass without erasing the kit id."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("social",))
    active_ids = tuple(
        step.id
        for step in active_contract_steps(_DECLARATION.steps, "0.90.0", "0.90.0")
    )
    state = _state("0.90.0", modules=("social",), adopted_steps=active_ids)
    social = project / "modules" / "social"
    social.mkdir(parents=True, exist_ok=True)
    (social / "module.yml").write_text(
        'name: social\nversion: "0.89.0"\ndependencies:\n  - quickscale-core\n',
        encoding="utf-8",
    )
    (social / "pyproject.toml").write_text(
        '[project]\nname = "quickscale-module-social"\nversion = "0.89.0"\n\n'
        '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        'quickscale-core = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    services = social / "src" / "quickscale_modules_social" / "services.py"
    services.parent.mkdir(parents=True, exist_ok=True)
    # The helper already materializes every current Social content check.
    # Keep that content while varying only the kit manifest and dependency.
    assert services.is_file()
    recorded_before = tuple(state.project.adopted_contract_steps or ())
    assert _KIT_STEP.id in recorded_before

    with pytest.raises(click.ClickException) as error:
        enforce_adoption_content(state, project)

    message = str(error.value)
    assert "modules/social/module.yml" in message
    assert "modules/social/pyproject.toml" in message

    repo_root = Path(__file__).parents[2]
    (social / "module.yml").write_text(
        (repo_root / "quickscale_modules/social/module.yml").read_text(
            encoding="utf-8"
        ),
        encoding="utf-8",
    )
    (social / "pyproject.toml").write_text(
        '[project]\nname = "quickscale-module-social"\nversion = "0.91.0"\n\n'
        '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    enforce_adoption_content(state, project)

    assert _KIT_STEP.id in (state.project.adopted_contract_steps or ())
    assert tuple(state.project.adopted_contract_steps or ()) == recorded_before


def test_apply_refusing_explicit_wheelhouse_aborts_with_resume_pointer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An explicit wheelhouse missing the kit wheel refuses during sync."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    state = _baseline_state(project)
    adopted_before = tuple(state.project.adopted_contract_steps or ())
    state_bytes = (project / ".quickscale" / "state.yml").read_bytes()
    _without_root_ui_pin(project)
    _install_current_orgs_supplier(project)
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    config_path = _supplier_staging_config(tmp_path)
    context = _supplier_apply_context(project, state, real_config=False)
    observed = _patch_supplier_apply_entry(monkeypatch, project, context)

    result = CliRunner().invoke(apply_command.apply, [str(config_path), "--no-modules"])

    assert result.exit_code != 0, result.output
    assert cast(Mock, observed["prepare"]).call_count == 1
    assert "Module dependency sync failed" in result.output
    assert "quickscale-ui" in result.output
    assert "Apply recovery saved to .quickscale/apply-recovery.yml" in result.output
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    assert ledger_path.is_file()
    ledger = LedgerManager(project).load()
    assert ledger is not None
    assert ledger.resume_checkpoint is not None
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert tuple(reloaded.project.adopted_contract_steps or ()) == adopted_before
    _assert_kit_absent(reloaded.project.adopted_contract_steps)
    assert reloaded.project.project_contract == "0.90.0"
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_bytes


def _install_current_orgs_supplier(project: Path) -> None:
    orgs = project / "modules" / "orgs"
    orgs.mkdir(parents=True, exist_ok=True)
    repo_root = Path(__file__).parents[2]
    (orgs / "module.yml").write_text(
        (repo_root / "quickscale_modules/orgs/module.yml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    nested = orgs / "quickscale_modules" / "orgs"
    nested.mkdir(parents=True, exist_ok=True)
    (nested / "pyproject.toml").write_text(
        '[project]\nname = "quickscale-module-orgs"\nversion = "0.91.0"\n\n'
        '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        'djangorestframework = ">=3.18.2"\n'
        'django-allauth = ">=65.18.0,<66.0.0"\n'
        'sqlparse = ">=0.6.0"\n'
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )


def _seed_checkpoint_past_sync(project: Path) -> None:
    LedgerManager(project).save(
        RecoveryLedger(
            git_index_checkpoint="a" * 40,
            resume_checkpoint=ResumeCheckpoint(
                resume_step_id="post-generation dependency and migration setup",
                checkpoint_tree_id="a" * 40,
            ),
            first_provision=False,
        )
    )


def _supplier_apply_context(
    project: Path,
    state: object,
    *,
    real_config: bool,
    config_text: str = "",
    delta_has_changes: bool = True,
    has_pending_recovery: bool = False,
    discard_recovery: bool = False,
) -> SimpleNamespace:
    if real_config:
        qs_config: object = validate_config(config_text)
    else:
        qs_config = SimpleNamespace(
            modules={"orgs": SimpleNamespace(options={})},
            project=SimpleNamespace(
                slug="example", package="example", theme="showcase_react"
            ),
            docker=SimpleNamespace(start=False, build=False),
        )
    return SimpleNamespace(
        output_path=project,
        config_path=None,
        existing_state=state,
        manifests={},
        qs_config=qs_config,
        delta=SimpleNamespace(has_changes=delta_has_changes, modules_to_add=[]),
        has_pending_post_embed_recovery=has_pending_recovery,
        had_existing_state=True,
        confirm_contract_adoption=False,
        acknowledge_contract_vintage=False,
        discard_recovery=discard_recovery,
    )


def _patch_supplier_apply_entry(
    monkeypatch: pytest.MonkeyPatch,
    project: Path,
    context: SimpleNamespace,
) -> dict[str, object]:
    observed: dict[str, object] = {}
    real_sync = _runtime._sync_project_module_dependencies_for_apply_impl

    def _record_sync(output_path: Path, qs_config: object) -> bool:
        before = ProjectStateManager(project).load_state()
        assert before is not None
        observed["before_adopted"] = set(before.project.adopted_contract_steps or ())
        _assert_kit_absent(observed["before_adopted"])
        result = real_sync(output_path, qs_config)
        observed["sync_result"] = result
        return result

    monkeypatch.setattr(
        _runtime,
        "_sync_project_module_dependencies_for_apply_impl",
        _record_sync,
    )
    prepare = Mock(return_value=context)
    observed["prepare"] = prepare
    monkeypatch.setattr(
        _context, "_resolve_apply_preflight", Mock(return_value=project)
    )
    monkeypatch.setattr(_context, "_prepare_apply_context", prepare)
    monkeypatch.setattr(_generation, "_display_config_summary", Mock())
    monkeypatch.setattr(_context, "_handle_delta_and_existing_state", Mock())
    monkeypatch.setattr(_generation, "_check_output_directory", Mock())
    monkeypatch.setattr(_apply_support, "_confirm_apply", Mock(return_value=False))
    monkeypatch.setattr(_state_module, "_warn_version_drift_for_apply", Mock())
    monkeypatch.setattr(_context, "_refresh_context_after_lock", Mock())
    monkeypatch.setattr(
        _context_provenance, "_attempt_provenance_repair_if_needed", Mock()
    )
    monkeypatch.setattr(
        "quickscale_cli.commands._split_refs._validate_split_ref_override_coverage",
        Mock(),
    )
    monkeypatch.setattr(
        _context, "_context_needs_adoption_refresh", Mock(return_value=True)
    )
    monkeypatch.setattr(
        _steps_module,
        "_dependency_setup_flags",
        Mock(return_value=(False, False)),
    )
    monkeypatch.setattr(
        _steps_module,
        "_resume_post_embed_state",
        Mock(return_value=(context.existing_state, "abc123")),
    )
    monkeypatch.setattr(_steps_module, "_run_managed_artifact_steps", Mock())
    monkeypatch.setattr(_steps_module, "_run_env_example_sync_steps", Mock())
    monkeypatch.setattr(_runtime, "_sync_billing_env_example", Mock(return_value=True))
    monkeypatch.setattr(_steps_module, "_run_dependency_setup_step", Mock())
    monkeypatch.setattr(_finalize, "_confirm_destructive_remote_phase", Mock())
    monkeypatch.setattr(_steps_module, "_run_mutable_config_step", Mock())
    monkeypatch.setattr(
        _steps_module,
        "_run_docker_startup_step",
        Mock(return_value=(False, None)),
    )
    monkeypatch.setattr(_steps_module, "_run_migration_step", Mock())
    monkeypatch.setattr(_steps_module, "_run_final_apply_steps", Mock())
    return observed


def test_apply_preflight_normalizes_required_modules_before_sync_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An orgs-only config adds required modules before deciding sync reachability."""
    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    state = _baseline_state(project)
    _without_root_ui_pin(project)
    _install_current_orgs_supplier(project)
    config_path = _orgs_only_staging_config(tmp_path)
    context = _supplier_apply_context(project, state, real_config=False)
    observed = _patch_supplier_apply_entry(monkeypatch, project, context)

    result = CliRunner().invoke(apply_command.apply, [str(config_path)])

    assert result.exit_code == 0, result.output
    assert cast(Mock, observed["prepare"]).call_count == 1
    assert observed["sync_result"] is True
    _assert_kit_absent(observed["before_adopted"])
    assert 'quickscale-ui = ">=0.91.0,<0.92.0"' in (
        project / "pyproject.toml"
    ).read_text(encoding="utf-8")
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert _KIT_TOKEN in (reloaded.project.adopted_contract_steps or ())


def test_apply_kit_step_records_after_real_sync_with_implicit_wheelhouse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An implicit wheelhouse missing the kit wheel still writes the published pin."""
    prefix = tmp_path / "prefix"
    wheelhouse = prefix / "quickscale_wheels"
    wheelhouse.mkdir(parents=True)
    (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core")
    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
    monkeypatch.setattr(_dependency_io, "sys", SimpleNamespace(prefix=str(prefix)))
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    state = _baseline_state(project)
    _without_root_ui_pin(project)
    _install_current_orgs_supplier(project)
    config_path = _supplier_staging_config(tmp_path)
    context = _supplier_apply_context(project, state, real_config=False)
    observed = _patch_supplier_apply_entry(monkeypatch, project, context)

    result = CliRunner().invoke(apply_command.apply, [str(config_path), "--no-modules"])

    assert result.exit_code == 0, result.output
    assert cast(Mock, observed["prepare"]).call_count == 1
    assert observed["sync_result"] is True
    _assert_kit_absent(observed["before_adopted"])
    pyproject_text = (project / "pyproject.toml").read_text(encoding="utf-8")
    assert 'quickscale-ui = ">=0.91.0,<0.92.0"' in pyproject_text
    wheel_cache = project / ".quickscale" / "wheels"
    assert not list(wheel_cache.glob("quickscale_ui-*.whl"))
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert _KIT_TOKEN in (reloaded.project.adopted_contract_steps or ())
    assert reloaded.project.project_contract == "0.91.0"


def test_apply_checkpoint_past_sync_refuses_without_discard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An ordinary resume past sync will not supply the pin."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    _baseline_state(project)
    _without_root_ui_pin(project)
    _install_current_orgs_supplier(project)
    _seed_checkpoint_past_sync(project)
    config_path = _supplier_staging_config(tmp_path)
    state_path = project / ".quickscale" / "state.yml"
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    state_bytes = state_path.read_bytes()
    ledger_bytes = ledger_path.read_bytes()
    prepare = Mock()

    monkeypatch.setattr(
        _context, "_resolve_apply_preflight", Mock(return_value=project)
    )
    monkeypatch.setattr(_context, "_prepare_apply_context", prepare)
    result = CliRunner().invoke(apply_command.apply, [str(config_path), "--no-modules"])

    assert result.exit_code != 0, result.output
    assert "ui-kit-lockstep-adoption" in result.output
    assert "quickscale-ui" in result.output
    assert prepare.call_count == 0
    assert state_path.read_bytes() == state_bytes
    assert ledger_path.read_bytes() == ledger_bytes


def test_apply_checkpoint_past_sync_discard_restarts_sync_then_records(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Discard restarts before sync, which supplies the pin before recording."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    state = _baseline_state(project)
    _without_root_ui_pin(project)
    _install_current_orgs_supplier(project)
    _seed_checkpoint_past_sync(project)
    # Stamp the tracking format a current CLI writes, so no unresolved
    # Railway submission ambiguity belongs to this discard scenario.
    from dataclasses import replace as _replace

    _seeded = LedgerManager(project).load()
    assert _seeded is not None
    LedgerManager(project).save(_replace(_seeded, railway_deploy_tracking_format=1))
    config_path = _supplier_staging_config(tmp_path)
    context = _supplier_apply_context(
        project,
        state,
        real_config=True,
        config_text=config_path.read_text(encoding="utf-8"),
        delta_has_changes=False,
        has_pending_recovery=True,
        discard_recovery=True,
    )
    observed = _patch_supplier_apply_entry(monkeypatch, project, context)

    result = CliRunner().invoke(
        apply_command.apply,
        [str(config_path), "--no-modules", "--discard-recovery"],
    )

    assert result.exit_code == 0, result.output
    assert observed["sync_result"] is True
    _assert_kit_absent(observed["before_adopted"])
    assert "quickscale-ui =" in (project / "pyproject.toml").read_text(encoding="utf-8")
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert _KIT_TOKEN in (reloaded.project.adopted_contract_steps or ())
