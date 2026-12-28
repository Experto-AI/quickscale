"""Command-boundary controls for the analytics reader and its adoption."""

import os
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from quickscale_cli.commands import _module_update_io, _module_update_journal
from quickscale_cli.commands import _module_update_seal
from quickscale_cli.commands import _context, _runtime, _state
from quickscale_cli.commands import _module_update
from quickscale_cli.commands._module_update import update
from quickscale_cli.commands._module_update_flow import _missing_required_module_error
from quickscale_cli.commands.apply_command import apply
from quickscale_cli.commands._contract_vintage_tokens import project_step_version_key
from quickscale_cli.commands._contract_vintage_tokens import module_vintage_version_key
from quickscale_core.generator.analytics_assets import (
    READER_DECLARATION_RELATIVE_PATH,
    READER_IMPLEMENTATION_RELATIVE_PATH,
    READER_OVERRIDES_RELATIVE_PATH,
    READER_SHIM_RELATIVE_PATH,
    analytics_overrides_template,
    candidate_analytics_bytes,
    render_analytics_declaration,
    render_analytics_shim,
)
from quickscale_core.generator.island_entries import ISLAND_SHIM_DIRECTORY
from quickscale_core.apply import LedgerManager
from quickscale_core.manifest import load_project_contract_vintage
from quickscale_core.project_state_manager import ProjectStateManager
from quickscale_core.schema.state_schema import ModuleState, StateManager
from quickscale_core.utils import git_tags
from test_apply_command_extended import (
    TestAnalyticsApplyCommandRoutes as ApplyFixture,
    TestAnalyticsWindowFixture as WindowFixture,
)
from test_contract_vintage_enforcement import _write_declared_content_checks

_REAL_SEAL_PREFLIGHT = _module_update_seal._preflight_update_seals

# This suite drives real git/poetry subprocess pipelines whose wall time
# scales with hosted load; its timeout budget sits above the unit lane's
# 120s hang guard.
pytestmark = pytest.mark.timeout(600)
_REAL_REMOTE_TREES = _module_update_seal._remote_trees
_REAL_RESOLVE_TAG = git_tags.resolve_remote_tag


def _git(project, *args):
    return subprocess.run(
        ["git", "-C", str(project), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.mark.parametrize(
    "relative", [READER_DECLARATION_RELATIVE_PATH, READER_IMPLEMENTATION_RELATIVE_PATH]
)
def test_update_refuses_links_that_need_new_referent_bytes(
    tmp_path, monkeypatch, relative
):
    """Unsupported linked conversions refuse without starting the transaction."""
    fixture = WindowFixture()
    project = fixture._generated_analytics_project(tmp_path)
    fixture._pre_run_commit(project)
    link = project / relative
    referent = link.with_name("local-reader.ts")
    if link.is_file():
        link.rename(referent)
    prior = referent.read_bytes() if referent.is_file() else None
    link.symlink_to(referent.name)
    fixture._commit_all(project, "link a managed analytics destination")

    result = fixture._run_window_update(project, monkeypatch)

    assert result.exit_code != 0
    assert f"Cannot regenerate linked analytics file {relative!r}" in result.output
    assert os.readlink(link) == referent.name
    assert (referent.read_bytes() if referent.is_file() else None) == prior
    assert not _module_update_journal._update_journal_present(project)
    assert relative not in fixture._load_state(project).managed_files


class _Interrupted(BaseException):
    """Simulated interruption without in-process compensation."""


@pytest.mark.parametrize(
    ("omit_referent", "interrupt"), [(False, True), (True, False), (True, True)]
)
def test_update_preserves_relative_analytics_links(
    tmp_path, monkeypatch, omit_referent, interrupt
):
    fixture = WindowFixture()
    project, split, _candidate = _literal_update_project(
        tmp_path, refusal="declaration"
    )
    shim_dir = project / ISLAND_SHIM_DIRECTORY
    shim_dir.mkdir(parents=True, exist_ok=True)
    if interrupt:
        # Empty directories have no Git tree entry; the pre-existing resume
        # ownership check refuses that layout before restoring any links.
        # Keep a tracked leaf here to isolate analytics recovery.
        (shim_dir / ".gitkeep").touch()
    links = {}
    for relative in (READER_OVERRIDES_RELATIVE_PATH, READER_DECLARATION_RELATIVE_PATH):
        link = project / relative
        referent = link.with_name(f"local-{link.name}")
        if omit_referent:
            referent = project / "static" / referent.name
            referent.parent.mkdir(exist_ok=True)
        link.rename(referent)
        text = os.path.relpath(referent, link.parent)
        link.symlink_to(text)
        links[link] = (text, link.read_bytes())
        _git(project, "add", "-f", "--", referent.relative_to(project).as_posix())
    fixture._commit_all(project, "link the custom override and refused declaration")

    if interrupt:
        with patch.object(
            _module_update_io, "_commit_module_update_set", side_effect=_Interrupted
        ):
            with pytest.raises(_Interrupted):
                _literal_update(project, split, monkeypatch)
        assert _module_update_journal._update_journal_present(project)

    result = _literal_update(project, split, monkeypatch)

    assert result.exit_code == 0, result.output
    assert not _module_update_journal._update_journal_present(project)
    for link, (target, data) in links.items():
        assert os.readlink(link) == target
        assert link.read_bytes() == data
    assert (
        READER_DECLARATION_RELATIVE_PATH
        not in fixture._load_state(project).managed_files
    )


@pytest.mark.parametrize(
    "spelling",
    [
        READER_SHIM_RELATIVE_PATH,
        f"./{READER_SHIM_RELATIVE_PATH}",
        "frontend//src/analytics.ts",
    ],
)
def test_legacy_capture_clears_a_refused_only_analytics_record(tmp_path, spelling):
    manager = ProjectStateManager(tmp_path)
    path = tmp_path / READER_SHIM_RELATIVE_PATH
    path.parent.mkdir(parents=True)
    path.write_bytes(candidate_analytics_bytes()[READER_SHIM_RELATIVE_PATH])
    assert set(manager.capture_managed_file_hashes([spelling])) == {spelling}
    custom = b"// local reader\r\n"
    path.write_bytes(custom)

    assert [record.path for record in manager.detect_managed_file_drift()] == [spelling]
    assert manager.capture_managed_file_hashes([spelling]) == {}
    assert manager.load_managed_file_hashes() == {}
    assert manager.detect_managed_file_drift() == []
    assert path.read_bytes() == custom


def _complete_prerun(project, modules=()):
    vintage = load_project_contract_vintage()
    steps = vintage.steps
    state = StateManager(project).load()
    assert state is not None
    state.project.adopted_contract_steps = [
        project_step_version_key(step)
        for step in steps
        if tuple(map(int, step.minimum.split("."))) <= (0, 90, 0)
    ]
    state.project.adopted_contract_steps.extend(
        module_vintage_version_key(entry.module, entry)
        for entry in vintage.module_vintages
        if entry.module in modules
        and tuple(map(int, entry.minimum.split("."))) <= (0, 90, 0)
    )
    host_steps = []
    for step in steps:
        check = step.content_check
        if check is None:
            continue
        targets = tuple(
            target for target in check.targets if not target.path.startswith("modules/")
        )
        if targets:
            host_steps.append(
                replace(step, content_check=replace(check, targets=targets))
            )
    frontend = project / "frontend"
    existing_sources = set(frontend.rglob("*.ts")) | set(frontend.rglob("*.tsx"))
    _write_declared_content_checks(
        project, package="myapp", modules=modules, steps=host_steps
    )
    new_sources = (
        set(frontend.rglob("*.ts")) | set(frontend.rglob("*.tsx"))
    ) - existing_sources
    for path in new_sources - {
        project / READER_SHIM_RELATIVE_PATH,
        project / READER_OVERRIDES_RELATIVE_PATH,
    }:
        # Some historical literal witnesses name retired SPA files. Keep
        # their text evidence without turning it into invalid program text
        # in a fixture that also builds the current generated frontend.
        witness = path.read_text()
        assert "*/" not in witness, path
        path.write_text(f"/*\n{witness}*/\nexport {{}}\n")
    venv = project / ".venv"
    shutil.rmtree(venv)
    venv.symlink_to(Path(sys.executable).parent.parent, target_is_directory=True)
    with (project / ".gitignore").open("a") as ignore:
        ignore.write("\n.venv/\n.quickscale/*.lock\n")
    overrides = analytics_overrides_template().replace(
        "= {}", "= {\n  autocapture: false,\n}"
    )
    (project / READER_OVERRIDES_RELATIVE_PATH).write_text(overrides)
    StateManager(project).save(state)
    ApplyFixture()._commit(
        project, "complete candidate pre-run edits and effective pins"
    )


def _literal_module_free_project(tmp_path, *, declaration):
    project = ApplyFixture()._legacy_project(
        tmp_path, contract="0.90.0", starter_files=True, declaration=declaration
    )
    _complete_prerun(project)
    return project


def _literal_apply(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with (
        patch.object(_runtime, "_run_local_migrations", return_value=True),
        patch.object(_runtime, "_run_poetry_lock", return_value=True),
        patch.object(_runtime, "_run_poetry_install", return_value=True),
    ):
        return CliRunner().invoke(
            apply, ["myapp/quickscale.yml", "--no-docker", "--yes"]
        )


@pytest.mark.parametrize("declaration", ["v090", "custom"])
def test_literal_module_free_apply_uses_real_candidate_admission(
    tmp_path, monkeypatch, declaration
):
    project = _literal_module_free_project(tmp_path, declaration=declaration)
    overrides = (project / READER_OVERRIDES_RELATIVE_PATH).read_bytes()
    declaration_path = project / READER_DECLARATION_RELATIVE_PATH
    prior = declaration_path.read_bytes()

    result = _literal_apply(tmp_path, monkeypatch)

    assert result.exit_code == 0, result.output
    state = StateManager(project).load()
    assert state is not None
    credits = tuple(state.project.adopted_contract_steps or ())
    assert "0.91.0/analytics-reader-shim-adoption" in credits
    assert "0.91.0/analytics-reader-managed-assets" in credits
    assert not state.modules
    assert READER_IMPLEMENTATION_RELATIVE_PATH in state.managed_files
    if declaration == "custom":
        assert declaration_path.read_bytes() == prior
        assert READER_DECLARATION_RELATIVE_PATH not in state.managed_files
        declaration_path.write_text(render_analytics_declaration())
        ApplyFixture()._commit(project, "adopt the shipped declaration")
        rerun = _literal_apply(tmp_path, monkeypatch)
        assert rerun.exit_code == 0, rerun.output
        state = StateManager(project).load()
        assert state is not None
        assert tuple(state.project.adopted_contract_steps or ()) == credits
    assert READER_DECLARATION_RELATIVE_PATH in state.managed_files
    assert (project / READER_OVERRIDES_RELATIVE_PATH).read_bytes() == overrides


def test_literal_module_free_apply_requires_resolved_lockstep_pins(
    tmp_path, monkeypatch
):
    project = _literal_module_free_project(tmp_path, declaration="v090")
    (project / "poetry.lock").unlink()
    ApplyFixture()._commit(project, "remove resolved pin evidence")

    result = _literal_apply(tmp_path, monkeypatch)

    assert result.exit_code != 0
    assert "poetry.lock" in result.output
    assert not (project / READER_IMPLEMENTATION_RELATIVE_PATH).exists()


def _literal_update_project(tmp_path, *, refusal, historical=True):
    """Start from a v0.90 analytics split with a sealed local candidate."""
    project = WindowFixture()._generated_analytics_project(
        tmp_path, declaration="custom" if refusal in {"declaration", "both"} else "v090"
    )
    upstream = Path(__file__).resolve().parents[2]
    split = _new_fixture_split(tmp_path)
    modules = ("analytics", "auth", "notifications", "orgs")
    shutil.rmtree(project / "modules" / "analytics")
    ApplyFixture()._commit(project, "prepare historical subtrees")
    state = StateManager(project).load()
    assert state is not None
    for module in modules:
        baseline_sha, candidate_sha = _seal_fixture_module(
            upstream, split, project, module, historical=historical
        )
        if module == "analytics":
            analytics_candidate = candidate_sha
            state.modules[module].version = "0.90.0"
            state.modules[module].commit_sha = baseline_sha
        else:
            state.modules[module] = ModuleState(
                name=module,
                version="0.90.0",
                commit_sha=baseline_sha,
                prefix=f"modules/{module}",
                branch=f"splits/{module}-module",
                installed_at="2025-01-01T00:00:00",
                options={"mode": "solo"} if module == "orgs" else {},
            )
    StateManager(project).save(state)
    desired = project / "quickscale.yml"
    desired.write_text(
        desired.read_text().replace(
            "\ndocker:",
            "\n  auth: {}\n  notifications: {}\n  orgs:\n    mode: solo\ndocker:",
        )
    )
    _complete_prerun(project, modules=modules)
    if refusal in {"shim", "both"}:
        (project / READER_SHIM_RELATIVE_PATH).write_bytes(b"// custom reader\r\n")
        ApplyFixture()._commit(project, "select initial analytics witness bytes")
    return project, split, analytics_candidate


def _new_fixture_split(tmp_path: Path) -> Path:
    """Create the local remote used for sealed module fixtures."""
    split = tmp_path / "analytics-split"
    split.mkdir()
    _git(split, "init", "-q")
    _git(split, "config", "user.name", "Test User")
    _git(split, "config", "user.email", "test@example.invalid")
    return split


def _seal_fixture_module(upstream, split, project, module, *, historical):
    branch = f"splits/{module}-module"
    baseline = f"{branch}/0.90.0"
    if historical:
        _git(
            split, "fetch", str(upstream), f"refs/tags/{baseline}:refs/tags/{baseline}"
        )
        _git(split, "checkout", "-b", branch, baseline)
    else:
        # Hosted E2E uses a shallow checkout with no historical split tags.
        # Keep its build boundary real using a self-contained sealed module
        # version transition; the unit controls require the actual old tags.
        _git(split, "switch", "--orphan", branch)
        _copy_fixture_module(upstream, split, module)
        manifest = split / "module.yml"
        manifest.write_text(
            manifest.read_text().replace('version: "0.91.0"', 'version: "0.90.0"', 1)
        )
        _git(split, "add", "-A")
        _git(split, "commit", "-qm", "representative v0.90 module for the build lane")
        _git(split, "tag", "-a", baseline, "-m", "baseline fixture seal")
    baseline_sha = _git(split, "rev-parse", "HEAD")
    _git(split, "rm", "-rq", ".")
    candidate_sha = _commit_fixture_candidate(upstream, split, module)

    _git(
        project,
        "subtree",
        "add",
        f"--prefix=modules/{module}",
        str(split),
        baseline,
        "--squash",
    )
    return baseline_sha, candidate_sha


def _commit_fixture_candidate(upstream: Path, split: Path, module: str) -> str:
    """Commit and seal the candidate's actual distribution sources."""
    _copy_fixture_module(upstream, split, module)
    _git(split, "add", "-A")
    _git(split, "commit", "-qm", "candidate split from distribution sources")
    tag = f"splits/{module}-module/0.91.0"
    _git(split, "tag", "-a", tag, "-m", "candidate fixture seal")
    return _git(split, "rev-parse", "HEAD")


def _copy_fixture_module(upstream, split, module):
    prefix = f"quickscale_modules/{module}/"
    for relative in _git(upstream, "ls-files", "--", prefix).splitlines():
        target = split / relative.removeprefix(prefix)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(upstream / relative, target)


def _literal_update(project, split, monkeypatch):
    monkeypatch.chdir(project)
    monkeypatch.setattr(_module_update, "_MODULE_UPDATE_REMOTE", str(split))
    monkeypatch.setattr(
        _module_update, "_missing_required_module_error", _missing_required_module_error
    )
    monkeypatch.setattr(
        _module_update_seal, "_preflight_update_seals", _REAL_SEAL_PREFLIGHT
    )
    monkeypatch.setattr(_module_update_seal, "_remote_trees", _REAL_REMOTE_TREES)
    monkeypatch.setattr(git_tags, "resolve_remote_tag", _REAL_RESOLVE_TAG)
    with patch.object(
        _module_update_io, "_prepare_update_lockfile", return_value=(True, None)
    ):
        return CliRunner().invoke(update, ["--no-preview", "--yes"])


def _run_literal_update_control(tmp_path, monkeypatch, refusal, *, historical=True):
    project, split, candidate_sha = _literal_update_project(
        tmp_path, refusal=refusal, historical=historical
    )
    overrides = (project / READER_OVERRIDES_RELATIVE_PATH).read_bytes()
    refused = set()
    if refusal in {"shim", "both"}:
        refused.add(READER_SHIM_RELATIVE_PATH)
    if refusal in {"declaration", "both"}:
        refused.add(READER_DECLARATION_RELATIVE_PATH)
    before = {relative: (project / relative).read_bytes() for relative in refused}

    result = _literal_update(project, split, monkeypatch)

    assert result.exit_code == 0, result.output
    fixture = WindowFixture()
    state = fixture._load_state(project)
    assert state.modules["analytics"].commit_sha == candidate_sha
    assert state.modules["analytics"].version == "0.91.0"
    assert {
        "merged-ignore-and-redaction-resolution",
        "posthog-frontend-sdk-refresh-2026-12",
        "railway-python-service-settings",
        "frontend-whole-output-region",
        "dockerfile-frontend-install-region",
        "compose-frontend-install-region",
        "posthog-csp-from-configured-host",
        "analytics-reader-managed-assets",
    } <= fixture._keys(state)
    assert ("analytics-reader-shim-adoption" in fixture._keys(state)) == (
        READER_SHIM_RELATIVE_PATH not in refused
    )
    assert READER_IMPLEMENTATION_RELATIVE_PATH in state.managed_files
    for relative, old in before.items():
        assert relative not in state.managed_files
        assert (project / relative).read_bytes() == old
    assert (project / READER_OVERRIDES_RELATIVE_PATH).read_bytes() == overrides

    if before:
        candidate = candidate_analytics_bytes()
        for relative in before:
            (project / relative).write_bytes(candidate[relative])
        ApplyFixture()._commit(project, "hand-adopt the refused analytics files")
        rerun = _literal_update(project, split, monkeypatch)
        assert rerun.exit_code == 0, rerun.output
        state = fixture._load_state(project)
        assert "analytics-reader-shim-adoption" in fixture._keys(state)

    assert set(candidate_analytics_bytes()) <= state.managed_files.keys()
    assert (project / READER_OVERRIDES_RELATIVE_PATH).read_bytes() == overrides
    return project


@pytest.mark.parametrize(
    ("refusal", "historical"),
    [
        ("none", True),
        ("shim", True),
        ("declaration", True),
        ("both", True),
        ("none", False),
    ],
)
def test_literal_window_update_records_from_real_candidate_seal(
    tmp_path, monkeypatch, refusal, historical
):
    _run_literal_update_control(tmp_path, monkeypatch, refusal, historical=historical)


@pytest.mark.e2e
def test_literal_window_update_builds_the_recorded_tree(tmp_path, monkeypatch):
    project = _run_literal_update_control(
        tmp_path, monkeypatch, "none", historical=False
    )
    WindowFixture()._pnpm_build(project)
    frontend = project / "frontend"
    formatted = subprocess.run(
        ["pnpm", "exec", "prettier", "--stdin-filepath", "src/analyticsOverrides.ts"],
        cwd=frontend,
        input=analytics_overrides_template(),
        capture_output=True,
        text=True,
        check=True,
    )
    assert formatted.stdout == analytics_overrides_template()
    subprocess.run(
        ["node", "-e", _HOST_OVERRIDE_CONTROL],
        cwd=frontend,
        check=True,
    )


_HOST_OVERRIDE_CONTROL = """
const assert = require('node:assert/strict')
const fs = require('node:fs')
const ts = require('typescript')
let config
const sdk = {init: (_, options) => { config = options }}
global.document = {
  querySelector: () => ({textContent: JSON.stringify({
    enabled: true, posthog_api_key: 'fixture-key', posthog_host: 'https://eu.i.posthog.com',
  })}),
}
const exported = {}
const {outputText} = ts.transpileModule(fs.readFileSync('src/quickscaleAnalytics.ts', 'utf8'), {
  compilerOptions: {module: ts.ModuleKind.CommonJS, esModuleInterop: true},
})
new Function('require', 'exports', outputText)((name) => {
  assert.equal(name, 'posthog-js')
  return sdk
}, exported)
exported.initializeAnalytics({api_host: 'https://us.i.posthog.com', autocapture: false})
assert.equal(config.api_host, 'https://eu.i.posthog.com')
assert.equal(config.autocapture, false)
"""


def _install_sealed_analytics_for_apply(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Give apply's existing-module proof a real seal and installed receipt."""
    split = _new_fixture_split(tmp_path)
    upstream = Path(__file__).resolve().parents[2]
    revision = _commit_fixture_candidate(upstream, split, "analytics")
    shutil.rmtree(project / "modules" / "analytics")
    _git(project, "add", "-u", "--", "modules/analytics")
    _git(project, "commit", "-qm", "remove synthetic Analytics embed")
    _git(
        project,
        "subtree",
        "add",
        "--prefix=modules/analytics",
        str(split),
        "splits/analytics-module/0.91.0",
        "--squash",
    )
    manager = StateManager(project)
    state = manager.load()
    assert state is not None
    state.modules["analytics"].commit_sha = revision
    manager.save(state)
    monkeypatch.setattr(_module_update, "_MODULE_UPDATE_REMOTE", str(split))
    monkeypatch.setattr(git_tags, "resolve_remote_tag", _REAL_RESOLVE_TAG)


@pytest.mark.parametrize(
    ("interrupt", "declaration_refused"),
    [("wiring", True), ("wiring", False), ("capture", False)],
)
def test_staged_cli_interrupt_recovers_analytics_witnesses(
    tmp_path, monkeypatch, interrupt, declaration_refused
):
    fixture = WindowFixture()
    project = fixture._generated_analytics_project(
        tmp_path, declaration="custom" if declaration_refused else "v090"
    )
    _install_sealed_analytics_for_apply(project, tmp_path, monkeypatch)
    _complete_prerun(project, modules=("analytics",))
    shim = project / READER_SHIM_RELATIVE_PATH
    legacy = b"// custom reader\r\n"
    shim.write_bytes(legacy)
    desired = project / "quickscale.yml"
    desired.write_text(
        desired.read_text().replace("enabled: true", "enabled: false", 1)
    )
    fixture._commit_all(project, "stage option change with custom reader")
    overrides_path = project / READER_OVERRIDES_RELATIVE_PATH
    overrides = overrides_path.read_bytes()
    declaration = project / READER_DECLARATION_RELATIVE_PATH
    prior_declaration = declaration.read_bytes()
    real_wiring = _context._regenerate_managed_wiring_for_apply
    if interrupt == "wiring":
        crash = patch.object(
            _state, "_capture_managed_file_hashes_after_apply", side_effect=_Interrupted
        )
    else:
        crash = patch.object(
            _runtime, "_ensure_backups_gitignore_rules", side_effect=_Interrupted
        )

    with crash, pytest.raises(_Interrupted):
        _literal_apply(tmp_path, monkeypatch)
    assert LedgerManager(project).load() is not None
    assert overrides_path.read_bytes() == overrides
    state = fixture._load_state(project)
    assert "analytics-reader-managed-assets" not in fixture._keys(state)

    if interrupt == "wiring":
        with patch.object(
            _context, "_regenerate_managed_wiring_for_apply", wraps=real_wiring
        ) as wiring:
            refusal = _literal_apply(tmp_path, monkeypatch)
        assert refusal.exit_code != 0
        assert wiring.call_count == 0
        assert shim.read_bytes() == legacy
        assert declaration.read_bytes() == (
            prior_declaration
            if declaration_refused
            else render_analytics_declaration().encode()
        )
        assert overrides_path.read_bytes() == overrides
        state = fixture._load_state(project)
        assert READER_IMPLEMENTATION_RELATIVE_PATH in state.managed_files
        assert READER_SHIM_RELATIVE_PATH not in state.managed_files
        assert (READER_DECLARATION_RELATIVE_PATH in state.managed_files) == (
            not declaration_refused
        )
        assert "analytics-reader-managed-assets" not in fixture._keys(state)
        assert "analytics-reader-shim-adoption" not in fixture._keys(state)
        ledger = LedgerManager(project).load()
        assert ledger is not None and ledger.resume_checkpoint is not None
        assert (
            ledger.resume_checkpoint.resume_step_id
            == "managed module wiring generation"
        )
        if declaration_refused:
            declaration.write_text(render_analytics_declaration())
    else:
        assert READER_IMPLEMENTATION_RELATIVE_PATH in state.managed_files
        assert READER_DECLARATION_RELATIVE_PATH in state.managed_files
        assert READER_SHIM_RELATIVE_PATH not in state.managed_files

    shim.write_text(render_analytics_shim())
    _git(
        project,
        "add",
        "--",
        READER_SHIM_RELATIVE_PATH,
        READER_DECLARATION_RELATIVE_PATH,
    )
    _git(project, "commit", "-qm", "hand-adopt analytics while apply is stopped")
    with patch.object(
        _context, "_regenerate_managed_wiring_for_apply", wraps=real_wiring
    ) as wiring:
        resumed = _literal_apply(tmp_path, monkeypatch)

    assert resumed.exit_code == 0, resumed.output
    assert wiring.call_count == (1 if interrupt == "wiring" else 0)
    state = fixture._load_state(project)
    assert set(candidate_analytics_bytes()) <= state.managed_files.keys()
    assert {
        "analytics-reader-shim-adoption",
        "analytics-reader-managed-assets",
        "analytics-ordinary-settings-reads",
    } <= fixture._keys(state)
    assert overrides_path.read_bytes() == overrides
    assert LedgerManager(project).load() is None
