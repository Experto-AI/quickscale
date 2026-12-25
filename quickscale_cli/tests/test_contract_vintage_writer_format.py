"""C2 writer-format controls for generated-project contract adoption.

Writers record new adoptions as release-keyed version keys, preserve legacy
tokens already present by union, persist the monotonic ``contract_version``
completion scalar, stamp fresh snapshots, and keep refusal paths free of
partial state mutation.  Displayed step lists keep legacy ids elsewhere.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import quickscale_cli.commands._apply_evidence as _apply_evidence
import quickscale_cli.commands._state as _state_module
import quickscale_cli.commands.contract_vintage as _contract_vintage
from quickscale_cli.commands._contract_vintage_support import (
    active_contract_steps,
    load_shipped_contract_manifests,
)
from quickscale_cli.commands._contract_vintage_tokens import (
    module_vintage_version_key,
    project_step_version_key,
)
from quickscale_cli.commands._state import _build_project_state_snapshot
from quickscale_cli.commands.contract_vintage import (
    record_automatic_contract_adoption,
    record_contract_adoption,
)
from quickscale_core.manifest import (
    ProjectContractStep,
    load_project_contract_vintage,
    parse_version_tuple,
)
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.schema.state_schema import StateManager

from test_contract_vintage_dual_read import (
    _DECLARATION,
    _FLOOR,
    _active,
    _module_vintages,
    _state,
)
from quickscale_core.contracts._adoption_applicability import (
    _is_well_formed_sealed_step,
)

from test_contract_vintage_enforcement import (
    _set_installed_versions,
    _stub_sealed_installation_proof as _stub_sealed_installation_proof,
    _write_declared_content_checks,
    _write_lockstep_pins,
)

_CURRENT_VERSION = "0.91.0"


def _current_recorded_tokens(
    active: tuple[object, ...],
) -> list[str]:
    return [project_step_version_key(step) for step in active]


def _write_union_fixture(
    tmp_path: Path,
) -> tuple[Path, object, str, list[str], str]:
    """Seed a state missing one informational step plus a legacy token."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    active = _active(_FLOOR, installed_modules=("orgs",))
    missing = next(step for step in active if step.step_class == "informational")
    legacy_token = next(
        step.id
        for step in _DECLARATION.steps
        if parse_version_tuple(step.minimum) < parse_version_tuple(_FLOOR)
    )
    orgs_vintage = _module_vintages(("orgs",))["orgs"]
    orgs_key = module_vintage_version_key("orgs", orgs_vintage)
    base_keys = [
        project_step_version_key(step) for step in active if step.id != missing.id
    ]
    adopted = [legacy_token, *base_keys, orgs_key]
    return project, missing, legacy_token, adopted, orgs_key


def test_automatic_writer_records_version_key_and_unions_legacy_tokens(
    tmp_path: Path,
) -> None:
    """Automatic adoption appends a version key and keeps prior legacy tokens."""
    project, missing, legacy_token, adopted, orgs_key = _write_union_fixture(tmp_path)
    state = _state(
        _FLOOR,
        modules=("orgs",),
        adopted_steps=adopted,
        contract_version=_FLOOR,
    )
    StateManager(project).save(state)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    state_file = project / ".quickscale" / "state.yml"

    report = record_automatic_contract_adoption(loaded, project)

    assert report == _CURRENT_VERSION
    saved = ProjectStateManager(project).load_state()
    assert saved is not None
    missing_key = project_step_version_key(missing)
    assert saved.project.adopted_contract_steps == [
        legacy_token,
        *adopted[1:],
        missing_key,
    ]
    assert missing.id not in saved.project.adopted_contract_steps
    assert orgs_key in saved.project.adopted_contract_steps
    assert saved.project.contract_version == _CURRENT_VERSION
    assert saved.project.project_contract == _CURRENT_VERSION
    state_bytes = state_file.read_bytes()

    assert record_automatic_contract_adoption(saved, project) == _CURRENT_VERSION
    assert state_file.read_bytes() == state_bytes


def test_confirmed_writer_records_version_key_and_unions_legacy_tokens(
    tmp_path: Path,
) -> None:
    """Confirmation appends a version key and keeps prior legacy tokens."""
    project, missing, legacy_token, adopted, _orgs_key = _write_union_fixture(tmp_path)
    state = _state(
        _FLOOR,
        modules=("orgs",),
        adopted_steps=adopted,
        contract_version=_FLOOR,
    )
    StateManager(project).save(state)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    state_file = project / ".quickscale" / "state.yml"

    report = record_contract_adoption(loaded, project)

    assert report == _CURRENT_VERSION
    saved = ProjectStateManager(project).load_state()
    assert saved is not None
    assert saved.project.adopted_contract_steps == [
        legacy_token,
        *adopted[1:],
        project_step_version_key(missing),
    ]
    assert saved.project.contract_version == _CURRENT_VERSION
    state_bytes = state_file.read_bytes()

    assert record_contract_adoption(saved, project) == _CURRENT_VERSION
    assert state_file.read_bytes() == state_bytes


def _write_blocked_fixture(
    tmp_path: Path,
    *,
    modules: tuple[str, ...] = (),
) -> tuple[Path, tuple[object, ...], object, dict[Path, str]]:
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=modules)
    active = _active(_FLOOR, installed_modules=modules)
    blocked = next(
        step
        for step in active
        if step.minimum == _CURRENT_VERSION
        and step.step_class == "manual"
        and step.content_check is not None
        and not step.content_check.requires_modules
    )
    originals: dict[Path, str] = {}
    for content_target in blocked.content_check.targets:
        target = project / content_target.path.replace("{package}", "example")
        if target not in originals:
            originals[target] = target.read_text(encoding="utf-8")
            target.write_text("unproved content\n", encoding="utf-8")
    return project, active, blocked, originals


def _write_partial_fixture(
    tmp_path: Path, stored_scalar: str
) -> tuple[Path, object, dict[Path, str]]:
    project, active, blocked, originals = _write_blocked_fixture(tmp_path)
    floor_steps = tuple(
        step
        for step in active
        if parse_version_tuple(step.minimum) <= parse_version_tuple(_FLOOR)
    )
    state = _state(
        _CURRENT_VERSION,
        adopted_steps=_current_recorded_tokens(floor_steps),
        contract_version=stored_scalar,
    )
    StateManager(project).save(state)
    return project, blocked, originals


def _restore_targets(originals: dict[Path, str]) -> None:
    for path, content in originals.items():
        path.write_text(content, encoding="utf-8")


def test_partial_release_persists_last_complete_scalar_until_resolved(
    tmp_path: Path,
) -> None:
    """A partly adopted release records proven steps without advancing scalar."""
    project, blocked, originals = _write_partial_fixture(tmp_path, _FLOOR)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    state_file = project / ".quickscale" / "state.yml"

    assert record_contract_adoption(loaded, project) == _CURRENT_VERSION
    saved = ProjectStateManager(project).load_state()
    assert saved is not None
    blocked_key = project_step_version_key(blocked)
    adopted = set(saved.project.adopted_contract_steps or ())
    assert blocked_key not in adopted
    assert blocked.id not in adopted
    assert saved.project.contract_version == _FLOOR
    assert saved.project.project_contract == _CURRENT_VERSION

    _restore_targets(originals)
    assert record_contract_adoption(saved, project) == _CURRENT_VERSION
    completed = ProjectStateManager(project).load_state()
    assert completed is not None
    assert blocked_key in (completed.project.adopted_contract_steps or ())
    assert completed.project.contract_version == _CURRENT_VERSION
    completed_bytes = state_file.read_bytes()

    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert record_contract_adoption(reloaded, project) == _CURRENT_VERSION
    assert state_file.read_bytes() == completed_bytes


@pytest.mark.parametrize("initial_contract", [None, _FLOOR, _CURRENT_VERSION])
def test_repaired_confirmation_mints_module_vintage_after_partial_scalar_persisted(
    tmp_path: Path,
    initial_contract: str | None,
) -> None:
    """A partial scalar does not suppress module minting when repaired."""
    project, active, blocked, originals = _write_blocked_fixture(
        tmp_path, modules=("backups", "orgs")
    )
    vintages = _module_vintages(("backups", "orgs"))
    backups_key = module_vintage_version_key("backups", vintages["backups"])
    orgs_key = module_vintage_version_key("orgs", vintages["orgs"])
    base_tokens = [
        project_step_version_key(step) for step in active if step.id != blocked.id
    ]
    state = _state(
        initial_contract,
        modules=("backups", "orgs"),
        adopted_steps=[*base_tokens, backups_key],
        contract_version=None,
    )
    StateManager(project).save(state)
    first = ProjectStateManager(project).load_state()
    assert first is not None

    record_contract_adoption(first, project)
    saved = ProjectStateManager(project).load_state()
    assert saved is not None
    assert saved.project.contract_version == "0.87.0"
    assert saved.project.project_contract == initial_contract
    adopted = set(saved.project.adopted_contract_steps or ())
    assert orgs_key not in adopted
    assert vintages["orgs"].id not in adopted

    _restore_targets(originals)
    repaired = ProjectStateManager(project).load_state()
    assert repaired is not None
    assert record_contract_adoption(repaired, project) == _CURRENT_VERSION
    completed = ProjectStateManager(project).load_state()
    assert completed is not None
    completed_tokens = set(completed.project.adopted_contract_steps or ())
    assert orgs_key in completed_tokens
    assert project_step_version_key(blocked) in completed_tokens
    assert completed.project.contract_version == _CURRENT_VERSION
    assert completed.project.project_contract == _CURRENT_VERSION
    state_file = project / ".quickscale" / "state.yml"
    completed_bytes = state_file.read_bytes()

    retry = ProjectStateManager(project).load_state()
    assert retry is not None
    assert record_contract_adoption(retry, project) == _CURRENT_VERSION
    assert state_file.read_bytes() == completed_bytes


def test_scalar_only_write_reports_no_false_target_version(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A scalar-only write reports the scalar without implying completion."""
    project, active, blocked, _originals = _write_blocked_fixture(tmp_path)
    base_tokens = [
        project_step_version_key(step) for step in active if step.id != blocked.id
    ]
    state = _state(
        _CURRENT_VERSION,
        adopted_steps=base_tokens,
        contract_version=None,
    )
    StateManager(project).save(state)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    state_file = project / ".quickscale" / "state.yml"
    before = state_file.read_bytes()

    assert record_contract_adoption(loaded, project) == _CURRENT_VERSION
    output = capsys.readouterr().out
    assert "Recorded generated-project contract steps:" not in output
    assert "Recorded the project contract completion scalar." in output
    assert blocked.id in output
    assert "Recorded the project contract completion as 0.91.0" not in output
    saved = ProjectStateManager(project).load_state()
    assert saved is not None
    assert saved.project.project_contract == _CURRENT_VERSION
    assert saved.project.contract_version == "0.90.0"
    assert state_file.read_bytes() != before


def _package_round_steps() -> tuple[ProjectContractStep, ProjectContractStep]:
    package = ProjectContractStep(
        id="fixture-package",
        minimum=_CURRENT_VERSION,
        title="Temporary package step",
        step_class="package",
        manual_adoption_steps=["Update the QuickScale dependency to this release."],
        package_minimum=_CURRENT_VERSION,
    )
    informational = ProjectContractStep(
        id="fixture-info",
        minimum=_CURRENT_VERSION,
        title="Temporary informational step",
        step_class="informational",
        manual_adoption_steps=["Read the note."],
    )
    return package, informational


@pytest.mark.parametrize("automatic", [False, True])
def test_failed_recorded_package_proof_holds_scalar_until_repaired(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    automatic: bool,
) -> None:
    """A failed recorded package proof holds the scalar below its release."""
    package, informational = _package_round_steps()
    steps = (package, informational)
    monkeypatch.setattr(_contract_vintage, "load_declared_project_steps", lambda: steps)
    _write_lockstep_pins(tmp_path, version=_CURRENT_VERSION)
    _set_installed_versions(tmp_path, core=_CURRENT_VERSION, ui="0.90.0")
    package_key = project_step_version_key(package)
    info_key = project_step_version_key(informational)
    state = _state(
        _CURRENT_VERSION,
        adopted_steps=[package_key],
        contract_version="0.90.0",
    )
    StateManager(tmp_path).save(state)
    state_file = tmp_path / ".quickscale" / "state.yml"
    writer = (
        record_automatic_contract_adoption if automatic else record_contract_adoption
    )

    first = ProjectStateManager(tmp_path).load_state()
    assert first is not None
    assert writer(first, tmp_path) == _CURRENT_VERSION
    saved = ProjectStateManager(tmp_path).load_state()
    assert saved is not None
    assert set(saved.project.adopted_contract_steps or ()) == {
        package_key,
        info_key,
    }
    assert saved.project.contract_version == "0.90.0"

    _set_installed_versions(tmp_path, core=_CURRENT_VERSION, ui=_CURRENT_VERSION)
    repaired = ProjectStateManager(tmp_path).load_state()
    assert repaired is not None
    assert writer(repaired, tmp_path) == _CURRENT_VERSION
    completed = ProjectStateManager(tmp_path).load_state()
    assert completed is not None
    assert completed.project.contract_version == _CURRENT_VERSION
    assert set(completed.project.adopted_contract_steps or ()) == {
        package_key,
        info_key,
    }
    completed_bytes = state_file.read_bytes()

    retry = ProjectStateManager(tmp_path).load_state()
    assert retry is not None
    assert writer(retry, tmp_path) == _CURRENT_VERSION
    assert state_file.read_bytes() == completed_bytes


def test_legacy_alias_credited_state_backfills_scalar_without_rewriting_tokens(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A legacy-token ledger persists the scalar and keeps its tokens unchanged."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    active = _active(_FLOOR, installed_modules=("orgs",))
    orgs_vintage = _module_vintages(("orgs",))["orgs"]
    assert orgs_vintage.id is not None
    legacy_tokens = [step.id for step in active] + [orgs_vintage.id]
    state = _state(
        _CURRENT_VERSION,
        modules=("orgs",),
        adopted_steps=legacy_tokens,
        contract_version=None,
    )
    StateManager(project).save(state)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    state_file = project / ".quickscale" / "state.yml"

    assert record_contract_adoption(loaded, project) == _CURRENT_VERSION
    output = capsys.readouterr().out
    assert "Recorded generated-project contract steps:" not in output
    assert "Recorded the project contract completion scalar." in output
    saved = ProjectStateManager(project).load_state()
    assert saved is not None
    assert saved.project.adopted_contract_steps == legacy_tokens
    assert saved.project.contract_version == _CURRENT_VERSION
    state_bytes = state_file.read_bytes()

    retry = ProjectStateManager(project).load_state()
    assert retry is not None
    assert record_contract_adoption(retry, project) == _CURRENT_VERSION
    assert state_file.read_bytes() == state_bytes


def test_writer_never_lowers_stored_contract_version(
    tmp_path: Path,
) -> None:
    """A derivation lowered by a blocked release leaves the stored scalar."""
    project, _blocked, _originals = _write_partial_fixture(tmp_path, _CURRENT_VERSION)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    assert record_contract_adoption(loaded, project) == _CURRENT_VERSION
    saved = ProjectStateManager(project).load_state()
    assert saved is not None
    assert saved.project.contract_version == _CURRENT_VERSION


def test_fresh_snapshot_stamps_contract_version_and_version_keys(
    tmp_path: Path,
) -> None:
    """A fresh project snapshot sets the scalar and records active version keys."""
    config = SimpleNamespace(
        project=SimpleNamespace(
            slug="example", package="example", theme="showcase_react"
        ),
        modules={},
    )
    snapshot = _build_project_state_snapshot(
        tmp_path, config, None, [], SimpleNamespace(config_deltas={})
    )
    declared = load_project_contract_vintage().steps
    assert snapshot.project.project_contract == _CURRENT_VERSION
    assert snapshot.project.contract_version == _CURRENT_VERSION
    assert set(snapshot.project.adopted_contract_steps or ()) == {
        project_step_version_key(step)
        for step in active_contract_steps(declared, _FLOOR, _FLOOR)
        # A fresh snapshot withholds sealed-module tokens until a proved
        # installation evaluates them.
        if not _is_well_formed_sealed_step(step)
    }


def test_first_install_adoption_ids_use_module_version_keys() -> None:
    """First-install evidence returns module version keys, not legacy ids."""
    vintage = load_shipped_contract_manifests(("orgs",))["orgs"].contract_vintage
    assert vintage is not None and vintage.id
    tokens = _apply_evidence.first_install_adoption_step_ids(_state(_FLOOR), ("orgs",))
    assert tokens == [module_vintage_version_key("orgs", vintage)]
    assert vintage.id not in tokens


def test_legacy_recovery_merge_unions_tokens_and_keeps_higher_scalar() -> None:
    """Legacy recovery overlays tokens by union and keeps the higher scalar."""
    keyed = "0.90.0/keyed-step"
    existing = _state(
        "0.91.0",
        adopted_steps=[keyed],
        contract_version="0.91.0",
    )
    legacy = _state(
        "0.89.0",
        adopted_steps=["legacy-step-id"],
        contract_version="0.90.0",
    )
    merged = _state_module._merge_legacy_recovery_state(existing, legacy)
    assert merged is not None
    assert merged.project.adopted_contract_steps == [keyed, "legacy-step-id"]
    assert merged.project.contract_version == "0.91.0"

    lower = _state(
        "0.90.0",
        adopted_steps=[],
        contract_version="0.90.0",
    )
    higher_legacy = _state(
        "0.91.0",
        adopted_steps=["legacy-only"],
        contract_version="0.91.0",
    )
    raised = _state_module._merge_legacy_recovery_state(lower, higher_legacy)
    assert raised is not None
    assert raised.project.adopted_contract_steps == ["legacy-only"]
    assert raised.project.contract_version == "0.91.0"
