"""Sealed successors for the Backups module-only steps.

Each successor replaces a historical embedded-text witness with the
sealed-installation proof over the same module paths: an intact sealed
embed at or above the step minimum records the successor while the
recorded predecessor token stays readable, an edited or older-sealed
embed stays pending, and a project without the module owes no sealed
obligation.  The recording lane generalizes the Blog routable-slug
pilot in the acceptance probe; the migrated-shape lane drives real
sealed updates (and a byte-identical repeat) on both site shapes.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from commands.test_post_release_migrated_shapes_update import (
    _BASELINE_CONTENT,
    _BLOG_SHAPE,
    _CANDIDATE_CONTENT,
    _LISTINGS_SHAPE,
    _REAL_MISSING_REQUIRED,
    _REAL_PREFLIGHT,
    _REAL_REMOTE_TREES,
    _REAL_RESOLVE_REMOTE_TAG,
    _invoke_sealed_update,
    _regen_with_real_capture,
    _write_migrated_fixture,
    _write_split_remote,
)
from quickscale_cli.commands import _module_update
from quickscale_cli.commands import _module_update_seal as _seal_module
from quickscale_cli.commands._contract_vintage_tokens import (
    project_step_version_key,
)
from quickscale_cli.commands._module_update_journal import _update_journal_path
from quickscale_cli.commands.contract_vintage import (
    active_contract_steps,
    enforce_contract_vintage,
    pending_automatic_step_ids,
    record_automatic_contract_adoption,
    recorded_step_content_failures,
)
from quickscale_core.contracts._adoption_applicability import (
    _is_well_formed_sealed_step,
)
from quickscale_core.contracts.adoption_verification import (
    pending_contract_steps,
    recordable_manual_step_ids,
)
from quickscale_core.manifest import (
    ProjectContractStep,
    load_project_contract_vintage,
)
from quickscale_core.project_state_manager import ProjectStateManager
from quickscale_core.schema.state_schema import (
    ModuleState,
    ProjectState,
    QuickScaleState,
    StateManager,
)

from test_contract_adoption_acceptance_probe import (
    _SEALED_PATH_PIN,
    _declared_steps,
    _git,
    _init_git_repo,
    _load_sealed_state,
    _restore_real_sealed_tag_resolution,
    _sealed_applicability_project,
    _sealed_applicability_state,
)

# (predecessor id, successor id, module) for the six replaced predicates.
# This suite drives real git/poetry subprocess pipelines whose wall time
# scales with hosted load; its timeout budget sits above the unit lane's
# 120s hang guard.
pytestmark = pytest.mark.timeout(600)

_SUCCESSORS = (
    (
        "backups-policy-snapshot-direct-reads",
        "backups-policy-snapshot-direct-reads-sealed",
        "backups",
    ),
    (
        "backups-catalog-maintenance-boundary",
        "backups-catalog-maintenance-boundary-sealed",
        "backups",
    ),
    (
        "backups-restore-claim-ownership-v2",
        "backups-restore-claim-ownership-v2-sealed",
        "backups",
    ),
    (
        "backups-catalog-maintenance-retention",
        "backups-catalog-maintenance-retention-sealed",
        "backups",
    ),
    (
        "backups-partial-media-sync-failure",
        "backups-partial-media-sync-failure-sealed",
        "backups",
    ),
    (
        "backups-restored-snapshot-relink-guard",
        "backups-restored-snapshot-relink-guard-sealed",
        "backups",
    ),
)

_TARGET_CONTENTS = {
    "backups": {
        "_settings.py": "def snapshot():\n    return None\n",
        "admin.py": "def admin():\n    return None\n",
        "_admin_artifact.py": "def delete_artifact():\n    return None\n",
        "_restore_dispatch.py": "def dispatch_restore():\n    return None\n",
        "services.py": "def backup_service():\n    return None\n",
        "persistence.py": "def persistence():\n    return None\n",
        "_persistence_snapshots.py": "def snapshots():\n    return None\n",
        "management/commands/quickscale_backups_restore.py": (
            "def restore_command():\n    return None\n"
        ),
        "management/commands/quickscale_backups_sync_media.py": (
            "def sync_media():\n    return None\n"
        ),
    },
}


def _successor_ids() -> list[str]:
    return [successor for _predecessor, successor, _module in _SUCCESSORS]


@pytest.mark.parametrize(
    "predecessor_id,successor_id,module",
    _SUCCESSORS,
    ids=_successor_ids(),
)
def test_successor_is_the_active_sealed_obligation(
    predecessor_id: str, successor_id: str, module: str
) -> None:
    """The successor retires the text witness; the predecessor stays readable."""
    declaration = load_project_contract_vintage()
    steps = {step.id: step for step in declaration.steps}
    predecessor = steps[predecessor_id]
    successor = steps[successor_id]

    assert successor.structured_evidence is True
    assert successor.minimum == "0.91.0"
    assert successor.order > predecessor.order
    assert successor.supersedes == (predecessor_id,)
    assert successor.supersedes_version_keys == (f"0.91.0/{predecessor_id}",)
    assert _is_well_formed_sealed_step(successor)

    check = successor.content_check
    predecessor_check = predecessor.content_check
    assert check is not None and predecessor_check is not None
    assert check.requires_modules == (module,)
    assert [target.path for target in check.targets] == list(
        dict.fromkeys(target.path for target in predecessor_check.targets)
    )
    assert all(
        target.contains is None
        and target.python_ast_contains is None
        and target.sha256 is None
        and target.managed_region is None
        and target.optional is False
        for target in check.targets
    )

    assert predecessor_id in {step.id for step in declaration.steps}
    active_ids = {
        step.id for step in active_contract_steps(declaration.steps, "0.90.0", "0.90.0")
    }
    assert successor_id in active_ids
    assert predecessor_id not in active_ids


def _write_module_tree(root: Path, module: str, *, core_pin: str, version: str) -> None:
    """Write one sealed module tree at *root* with its shipped target files."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "module.yml").write_text(f'name: {module}\nversion: "{version}"\n')
    source = root / "src" / f"quickscale_modules_{module}"
    source.mkdir(parents=True, exist_ok=True)
    for filename, content in _TARGET_CONTENTS[module].items():
        target = source / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    (root / "pyproject.toml").write_text(
        "[project]\n"
        f'name = "quickscale-module-{module}"\n'
        f'version = "{version}"\n'
        'requires-python = ">=3.14,<3.15"\n\n'
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        f"quickscale-core = {core_pin}\n"
    )


def _sealed_remote(
    tmp_path: Path, module: str, *, seal_version: str
) -> tuple[Path, str]:
    """Build a bare split remote for *module*; return (remote, candidate sha)."""
    split = tmp_path / f"split-{module}"
    _init_git_repo(split)
    _git(split, "checkout", "-b", f"splits/{module}-module")
    _write_module_tree(split, module, core_pin=_SEALED_PATH_PIN, version=seal_version)
    _git(split, "add", "-A")
    _git(split, "commit", "-qm", "sealed candidate")
    candidate = _git(split, "rev-parse", "HEAD")
    bare = tmp_path / f"{module}-remote.git"
    _git(tmp_path, "init", "--bare", "-q", str(bare))
    _git(
        split,
        "tag",
        "-a",
        f"splits/{module}-module/{seal_version}",
        "-m",
        f"seal {module}",
        candidate,
    )
    _git(
        split,
        "push",
        "-q",
        str(bare),
        f"{candidate}:refs/heads/splits/{module}-module",
        f"refs/tags/splits/{module}-module/{seal_version}",
    )
    return bare, candidate


def _sealed_embed_project(
    tmp_path: Path,
    module: str,
    predecessor_key: str,
    bare: Path,
    candidate: str,
    *,
    receipt_version: str,
    edited_path: Path | None = None,
) -> Path:
    """Build a committed project carrying the module seal receipt.

    The predecessor step is already recorded, as a project that adopted
    the historical text witness holds it; recording must retain that
    token while minting only the successor the seal proves.
    """
    project = tmp_path / f"{module}-sealed-embed"
    _init_git_repo(project)
    major, minor = receipt_version.split(".")[:2]
    _write_module_tree(
        project / "modules" / module,
        module,
        core_pin=f'">={receipt_version},<{major}.{int(minor) + 1}.0"',
        version=receipt_version,
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", f"installed sealed {module}")
    state = QuickScaleState(
        version="1",
        project=ProjectState(
            slug="example",
            package="example",
            theme="showcase_react",
            project_contract="0.90.0",
            adopted_contract_steps=[predecessor_key],
        ),
        modules={
            module: ModuleState(
                name=module,
                version=receipt_version,
                commit_sha=candidate,
                prefix=f"modules/{module}",
                branch=f"splits/{module}-module",
                installed_at="2026-01-01T00:00:00",
            )
        },
    )
    StateManager(project).save(state)
    _git(project, "add", "-A", "--", ".quickscale")
    _git(project, "commit", "-qm", "record seal receipt")
    _git(project, "fetch", "-q", str(bare), candidate)
    _git(
        project,
        "config",
        f"url.{bare}.insteadOf",
        _module_update._MODULE_UPDATE_REMOTE,
    )
    if edited_path is not None:
        target = project / edited_path
        target.write_text(target.read_text() + "# post-install edit\n")
    return project


def _recording_fixture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    predecessor_id: str,
    successor_id: str,
    module: str,
    *,
    seal_version: str = "0.91.0",
    edited: bool = False,
) -> tuple[Path, tuple[ProjectContractStep, ...]]:
    """Build the sealed project and point recording at the shipped pair."""
    _restore_real_sealed_tag_resolution(monkeypatch)
    bare, candidate = _sealed_remote(tmp_path, module, seal_version=seal_version)
    steps = _declared_steps(predecessor_id, successor_id)
    predecessor_key = project_step_version_key(steps[0])
    edited_path = None
    if edited:
        successor = steps[1]
        assert successor.content_check is not None
        target = successor.content_check.targets[0].path
        relative = target.removeprefix(f"modules/{module}/")
        edited_path = Path("modules") / module / relative
    project = _sealed_embed_project(
        tmp_path,
        module,
        predecessor_key,
        bare,
        candidate,
        receipt_version=seal_version,
        edited_path=edited_path,
    )
    monkeypatch.setattr(
        "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
        lambda: steps,
    )
    return project, steps


@pytest.mark.parametrize(
    "predecessor_id,successor_id,module",
    _SUCCESSORS,
    ids=_successor_ids(),
)
def test_intact_seal_records_successor_and_retains_predecessor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    predecessor_id: str,
    successor_id: str,
    module: str,
) -> None:
    """Intact seal: the successor records; the predecessor token stays."""
    project, steps = _recording_fixture(
        tmp_path, monkeypatch, predecessor_id, successor_id, module
    )
    successor_key = project_step_version_key(steps[1])
    predecessor_key = project_step_version_key(steps[0])
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    record_automatic_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert successor_key in adopted
    assert predecessor_key in adopted
    failures = recorded_step_content_failures(reloaded, project)
    assert successor_id not in {failure.step_id for failure in failures}
    enforce_contract_vintage(
        reloaded,
        {},
        operation="'quickscale apply'",
        acknowledged=False,
        project_steps=steps,
        direct_upgrade_floor="0.90.0",
        project_path=project,
    )


@pytest.mark.parametrize(
    "predecessor_id,successor_id,module",
    _SUCCESSORS,
    ids=_successor_ids(),
)
def test_edited_seal_stays_pending_and_fails_when_credited(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    predecessor_id: str,
    successor_id: str,
    module: str,
) -> None:
    """Edited tree: the successor never records and re-verifies as failed."""
    project, steps = _recording_fixture(
        tmp_path, monkeypatch, predecessor_id, successor_id, module, edited=True
    )
    successor_key = project_step_version_key(steps[1])
    predecessor_key = project_step_version_key(steps[0])
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    record_automatic_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert successor_key not in adopted
    assert predecessor_key in adopted

    reloaded.project.adopted_contract_steps = [predecessor_key, successor_key]
    StateManager(project).save(reloaded)
    failures = recorded_step_content_failures(reloaded, project)
    assert {failure.step_id for failure in failures} == {successor_id}


@pytest.mark.parametrize(
    "predecessor_id,successor_id,module",
    _SUCCESSORS,
    ids=_successor_ids(),
)
def test_older_seal_stays_pending_through_recording(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    predecessor_id: str,
    successor_id: str,
    module: str,
) -> None:
    """Intact but older seal: below the successor minimum it stays pending."""
    project, steps = _recording_fixture(
        tmp_path,
        monkeypatch,
        predecessor_id,
        successor_id,
        module,
        seal_version="0.90.0",
    )
    successor_key = project_step_version_key(steps[1])
    predecessor_key = project_step_version_key(steps[0])
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    record_automatic_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert successor_key not in adopted
    assert predecessor_key in adopted


@pytest.mark.parametrize(
    "predecessor_id,successor_id,module",
    _SUCCESSORS,
    ids=_successor_ids(),
)
def test_absent_module_is_inapplicable_through_recording(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    predecessor_id: str,
    successor_id: str,
    module: str,
) -> None:
    """Absent module: neither recordable nor pending, and never minted."""
    project = _sealed_applicability_project(tmp_path)
    steps = _declared_steps(predecessor_id, successor_id)
    successor_key = project_step_version_key(steps[1])
    state = _sealed_applicability_state()

    pending = pending_contract_steps(
        steps,
        recorded_steps=(),
        installed_modules=state.modules,
        direct_upgrade_floor="0.90.0",
        installed_version="0.91.0",
    )
    assert successor_id not in {step.id for step in pending}
    assert successor_id not in recordable_manual_step_ids(
        state, steps, project, writes_managed_files=False
    )
    # The installed-but-unproved control appears as pending: only the
    # absent module makes the successor inapplicable.
    unproved = _sealed_applicability_state(modules=("orgs", module))
    unproved_pending = pending_contract_steps(
        steps,
        recorded_steps=(),
        installed_modules=unproved.modules,
        direct_upgrade_floor="0.90.0",
        installed_version="0.91.0",
    )
    assert successor_id in {step.id for step in unproved_pending}

    monkeypatch.setattr(
        "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
        lambda: steps,
    )
    loaded = _load_sealed_state(project, state)
    record_automatic_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert successor_id not in adopted
    assert successor_key not in adopted


@pytest.mark.parametrize(
    "shape,package,modules",
    [("listings", "bapapp", _LISTINGS_SHAPE), ("blog", "expertoapp", _BLOG_SHAPE)],
    ids=["listings-shape", "blog-shape"],
)
@pytest.mark.parametrize("module", ["backups"])
def test_absent_module_is_not_pending_on_migrated_shape(
    tmp_path: Path,
    shape: str,
    package: str,
    modules: tuple[str, ...],
    module: str,
) -> None:
    """A migrated shape without the module owes no sealed successor for it."""
    installed = tuple(name for name in modules if name != module)
    remote, initials, _targets = _write_split_remote(tmp_path, installed)
    project, _sentinels = _write_migrated_fixture(
        tmp_path,
        shape=shape,
        package=package,
        modules=installed,
        remote=remote,
        initials=initials,
    )
    state = StateManager(project).load()
    assert state is not None
    assert module not in state.modules
    pending = pending_automatic_step_ids(state, project)
    pending_ids = {
        step.id
        for step in pending_contract_steps(
            load_project_contract_vintage().steps,
            recorded_steps=state.project.adopted_contract_steps or (),
            installed_modules=state.modules,
            direct_upgrade_floor="0.90.0",
            installed_version="0.91.0",
        )
    }
    for _predecessor_id, successor_id, successor_module in _SUCCESSORS:
        if successor_module == module:
            assert successor_id not in pending
            assert successor_id not in pending_ids


def _restore_real_update_seams(monkeypatch: pytest.MonkeyPatch) -> None:
    """Restore the real seal and required-module checks the suite stubs."""
    monkeypatch.setattr(_seal_module, "_preflight_update_seals", _REAL_PREFLIGHT)
    monkeypatch.setattr(_seal_module, "_remote_trees", _REAL_REMOTE_TREES)
    monkeypatch.setattr(
        "quickscale_core.utils.git_tags.resolve_remote_tag",
        _REAL_RESOLVE_REMOTE_TAG,
    )
    monkeypatch.setattr(
        _module_update, "_missing_required_module_error", _REAL_MISSING_REQUIRED
    )


@pytest.mark.parametrize(
    "shape,package,modules",
    [("listings", "bapapp", _LISTINGS_SHAPE), ("blog", "expertoapp", _BLOG_SHAPE)],
    ids=["listings-shape", "blog-shape"],
)
def test_sealed_update_records_successors_and_repeats_byte_identical(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    shape: str,
    package: str,
    modules: tuple[str, ...],
) -> None:
    """Both shapes record every successor once; the repeat changes nothing.

    Neither migrated shape installs Backups, so the fixture adds it: the
    sealed candidate then proves the Backups successors beside the other
    modules the shapes carry.
    """
    installed = tuple(dict.fromkeys([*modules, "backups"]))
    remote, initials, _targets = _write_split_remote(tmp_path, installed)
    project, sentinels_before = _write_migrated_fixture(
        tmp_path,
        shape=shape,
        package=package,
        modules=installed,
        remote=remote,
        initials=initials,
    )
    monkeypatch.chdir(project)
    _restore_real_update_seams(monkeypatch)

    first = _invoke_sealed_update(project, remote)
    assert first.exit_code == 0, first.output
    state_after_first = (project / ".quickscale" / "state.yml").read_bytes()
    state = StateManager(project).load()
    assert state is not None
    adopted = set(state.project.adopted_contract_steps or [])
    monkeypatch.setattr(_module_update, "_MODULE_UPDATE_REMOTE", str(remote))
    failure_ids = {
        failure.step_id for failure in recorded_step_content_failures(state, project)
    }
    for _predecessor_id, successor_id, _module in _SUCCESSORS:
        successor = _declared_steps(successor_id)[0]
        key = project_step_version_key(successor)
        assert key in adopted, successor_id
        assert successor_id not in failure_ids, successor_id

    second = _invoke_sealed_update(project, remote)
    assert second.exit_code == 0, second.output

    assert (project / ".quickscale" / "state.yml").read_bytes() == state_after_first
    for relative, before in sentinels_before.items():
        assert (project / relative).read_bytes() == before, relative
    assert _update_journal_path(project).exists() is False
    assert _git(project, "status", "--porcelain") == ""
    messages = _git(project, "log", "--pretty=%s").splitlines()
    assert messages.count("chore(modules): update installed modules") == 1


@pytest.mark.parametrize(
    "shape,package,modules",
    [("listings", "bapapp", _LISTINGS_SHAPE), ("blog", "expertoapp", _BLOG_SHAPE)],
    ids=["listings-shape", "blog-shape"],
)
@pytest.mark.parametrize("module", ["backups"])
def test_stale_pulled_module_refuses_update_and_resumes_on_both_shapes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    shape: str,
    package: str,
    modules: tuple[str, ...],
    module: str,
) -> None:
    """A divergent pull for a successor module refuses, then resumes clean.

    The regeneration seam leaves the baseline bytes over the pulled
    candidate file after the real pull, so the sealed-delivery proof at
    publication diverges from the seal tag tree: the update refuses
    naming the path, publishes no state and keeps its journal.  Undoing
    only that injected edit and resuming records the module's
    successors (the rollback/retry probe).
    """
    installed = tuple(dict.fromkeys([*modules, "backups"]))
    remote, initials, targets = _write_split_remote(tmp_path, installed)
    project, sentinels_before = _write_migrated_fixture(
        tmp_path,
        shape=shape,
        package=package,
        modules=installed,
        remote=remote,
        initials=initials,
    )
    state_path = project / ".quickscale" / "state.yml"
    baseline_bytes = state_path.read_bytes()
    relative = f"modules/{module}/pulled.py"
    monkeypatch.chdir(project)
    _restore_real_update_seams(monkeypatch)

    def _leave_stale_result(project_path: Path, package: str, state):
        target = project_path / relative
        assert target.read_text() == _CANDIDATE_CONTENT
        target.write_text(_BASELINE_CONTENT)
        return _regen_with_real_capture(project_path, package, state)

    refused = _invoke_sealed_update(project, remote, regen=_leave_stale_result)

    assert refused.exit_code == 1, refused.output
    assert "sealed-delivery proof did not prove" in refused.output
    assert relative in refused.output
    assert state_path.read_bytes() == baseline_bytes
    assert _update_journal_path(project).is_file()
    refused_state = StateManager(project).load()
    assert refused_state is not None
    refused_adopted = set(refused_state.project.adopted_contract_steps or [])
    # Non-networking pending derivation: the sealed-update invoke scopes
    # its fixture remote to its own block, so a provider-backed query
    # here would resolve seals over live transport.
    refused_pending = {
        step.id
        for step in pending_contract_steps(
            load_project_contract_vintage().steps,
            recorded_steps=refused_state.project.adopted_contract_steps or (),
            installed_modules=refused_state.modules,
            direct_upgrade_floor="0.90.0",
            installed_version="0.91.0",
        )
    }
    for _predecessor_id, successor_id, successor_module in _SUCCESSORS:
        if successor_module == module:
            successor = _declared_steps(successor_id)[0]
            assert project_step_version_key(successor) not in refused_adopted, (
                successor_id
            )
            assert successor_id in refused_pending, successor_id

    _git(project, "restore", "--", relative)
    resumed = _invoke_sealed_update(project, remote)

    assert resumed.exit_code == 0, resumed.output
    final = StateManager(project).load()
    assert final is not None
    assert final.modules[module].commit_sha == targets[module]
    adopted = set(final.project.adopted_contract_steps or [])
    for _predecessor_id, successor_id, successor_module in _SUCCESSORS:
        if successor_module == module:
            successor = _declared_steps(successor_id)[0]
            assert project_step_version_key(successor) in adopted, successor_id
    assert _update_journal_path(project).exists() is False
    assert _git(project, "status", "--porcelain") == ""
    for relative_path, before in sentinels_before.items():
        assert (project / relative_path).read_bytes() == before, relative_path
