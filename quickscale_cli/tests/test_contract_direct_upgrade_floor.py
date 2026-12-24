"""Floor semantics for the CLI contract-vintage readers.

At or after the direct-upgrade floor, steps declared below it retire as
active predicates: they are not behind, do not block enforcement, and
do not pend for recording.  Below the floor, enforcement refuses with
the intermediate-path instruction even when the run is acknowledged,
while diagnostics keep the full behind list and flag the project.
Current steps at or after the floor still reject missing adoption.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

from unittest.mock import Mock

import click
import pytest
import yaml
from click.testing import CliRunner

from quickscale_core.contracts.adoption_verification import (
    step_applies_to_installed_modules,
)
from quickscale_core.manifest import (
    PROJECT_CONTRACT_DECLARATION_PATH,
    ProjectContractStep,
    load_project_contract_vintage,
    parse_version_tuple,
)
from quickscale_core.schema.state_schema import (
    ModuleState,
    ProjectState,
    QuickScaleState,
    StateManager,
)
import quickscale_cli.commands._deploy_steps as _deploy_steps
import quickscale_cli.commands._module_shared as _module_shared
import quickscale_cli.commands._module_update as _module_update
from quickscale_cli.commands._contract_vintage_support import (
    active_adoption_step_ids,
    active_contract_steps,
    check_contract_vintage,
    declared_check_target_paths,
    load_shipped_contract_manifests,
    pending_mechanical_step_ids,
)
from quickscale_cli.commands._contract_vintage_tokens import project_step_version_key
import quickscale_cli.commands.contract_vintage as _contract_vintage
from quickscale_cli.commands.contract_vintage import (
    apply_contract_adoption,
    enforce_contract_vintage,
    load_declared_project_steps,
    record_contract_adoption,
)
from quickscale_cli.commands._state import _build_project_state_snapshot
from quickscale_cli.commands.deployment_commands import (
    _admit_project_snapshot,
    railway as _deploy_railway,
)

_FLOOR = "0.90.0"


def _step(
    step_id: str, minimum: str, step_class: str = "manual"
) -> ProjectContractStep:
    return ProjectContractStep(
        id=step_id,
        minimum=minimum,
        title=f"Adopt {step_id}",
        step_class=step_class,
        manual_adoption_steps=[f"Complete {step_id}."],
    )


def _state(
    project_contract: str | None,
    adopted: tuple[str, ...] = (),
) -> QuickScaleState:
    return QuickScaleState(
        version="1",
        project=ProjectState(
            slug="floorprobe",
            package="floorprobe",
            theme="showcase_react",
            project_contract=project_contract,
            adopted_contract_steps=list(adopted),
            created_at="2025-01-01T00:00:00",
            last_applied="2025-01-01T00:00:00",
        ),
        modules={},
    )


_RETIRED = _step("retired-0-89-step", "0.89.0")
_CURRENT = _step("current-0-90-step", "0.90.0")
_STEPS = (_RETIRED, _CURRENT)


def test_at_floor_only_current_steps_are_behind() -> None:
    """A missing retired step is not behind; a missing current one is."""
    diagnostics = check_contract_vintage(
        _FLOOR,
        None,
        project_steps=_STEPS,
        adopted_steps=(),
        direct_upgrade_floor=_FLOOR,
    )
    assert diagnostics["below_direct_upgrade_floor"] is False
    assert diagnostics["direct_upgrade_floor"] == _FLOOR
    assert diagnostics["project_step_count"] == 1
    behind = cast(list[dict[str, object]], diagnostics["project_steps_behind"])
    assert [entry["id"] for entry in behind] == [_CURRENT.id]


def test_below_floor_keeps_full_behind_list_and_flags_the_project() -> None:
    """Below the floor, diagnostics flag it and list every unadopted step."""
    diagnostics = check_contract_vintage(
        "0.89.0",
        None,
        project_steps=_STEPS,
        adopted_steps=(),
        direct_upgrade_floor=_FLOOR,
    )
    assert diagnostics["below_direct_upgrade_floor"] is True
    assert diagnostics["project_step_count"] == 2


def test_unknown_recorded_contract_is_not_below_the_floor() -> None:
    """A legacy project with no recorded version stays id-enforced."""
    diagnostics = check_contract_vintage(
        None,
        None,
        project_steps=_STEPS,
        adopted_steps=(),
        direct_upgrade_floor=_FLOOR,
    )
    assert diagnostics["below_direct_upgrade_floor"] is False


def test_active_steps_without_a_floor_keep_every_step() -> None:
    """No declared floor means the pre-floor behavior, unchanged."""
    assert active_contract_steps(_STEPS, "0.89.0", None) == _STEPS


def test_below_floor_enforcement_refuses_even_when_acknowledged(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The floor is not bypassable: acknowledged runs still stop here."""
    state = _state("0.89.0")
    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            state,
            None,
            operation="'quickscale update'",
            acknowledged=True,
            project_steps=_STEPS,
            direct_upgrade_floor=_FLOOR,
        )
    err = capsys.readouterr().err
    assert "below the direct-upgrade floor 0.90.0" in err
    assert "Reach that baseline first" in err


def test_below_floor_confirming_run_also_refuses(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """No flag form carries a pre-baseline project into this release."""
    state = _state("0.89.0")
    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            state,
            None,
            operation="'quickscale update'",
            acknowledged=True,
            confirming=True,
            project_steps=_STEPS,
            direct_upgrade_floor=_FLOOR,
        )
    assert "below the direct-upgrade floor" in capsys.readouterr().err


def test_at_floor_missing_retired_step_does_not_block() -> None:
    """A project at the floor with only a retired gap proceeds."""
    state = _state(_FLOOR)
    enforce_contract_vintage(
        state,
        None,
        operation="'quickscale update'",
        acknowledged=False,
        project_steps=(_RETIRED,),
        direct_upgrade_floor=_FLOOR,
    )


def test_at_floor_missing_current_step_still_blocks(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Retirement never admits a missing current step."""
    state = _state(_FLOOR)
    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            state,
            None,
            operation="'quickscale update'",
            acknowledged=False,
            project_steps=_STEPS,
            direct_upgrade_floor=_FLOOR,
        )
    assert _CURRENT.id in capsys.readouterr().err


def test_pending_mechanical_readers_retire_pre_floor_steps() -> None:
    """The shipped declaration's pre-floor managed steps never pend at the floor."""
    state = _state(_FLOOR)
    pending = pending_mechanical_step_ids(state)
    floor_tuple = parse_version_tuple(_FLOOR)
    retired_ids = {
        step.id
        for step in load_declared_project_steps()
        if parse_version_tuple(step.minimum) < floor_tuple
    }
    assert retired_ids.isdisjoint(pending)
    assert pending  # the at-floor managed step still pends until recorded


def _retired_and_current_steps() -> tuple[ProjectContractStep, ...]:
    return (
        _step("retired-0-89-step", "0.89.0"),
        _step("current-info-step", "0.90.0", "informational"),
    )


def test_automatic_completion_never_mints_a_missing_retired_id(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    """Completing the active set records only active steps, never retired ones."""
    steps = _retired_and_current_steps()
    monkeypatch.setattr(_contract_vintage, "load_declared_project_steps", lambda: steps)
    state = _state(_FLOOR)

    adoption = apply_contract_adoption(
        state,
        step_classes=frozenset({"managed", "region"}),
        project_path=tmp_path,
    )

    assert adoption is not None
    assert adoption.complete
    assert state.project.adopted_contract_steps == [project_step_version_key(steps[1])]
    assert state.project.contract_version == "0.90.0"


def test_confirmed_completion_never_mints_but_retains_recorded_retired_ids(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    """Confirmation keeps a previously recorded retired id without minting new ones."""
    steps = _retired_and_current_steps()
    monkeypatch.setattr(_contract_vintage, "load_declared_project_steps", lambda: steps)

    fresh = _state(_FLOOR)
    record_contract_adoption(fresh, tmp_path)
    assert fresh.project.adopted_contract_steps == [project_step_version_key(steps[1])]
    assert fresh.project.contract_version == "0.90.0"

    retained = _state(_FLOOR, adopted=("retired-0-89-step",))
    record_contract_adoption(retained, tmp_path)
    assert set(retained.project.adopted_contract_steps or ()) == {
        "retired-0-89-step",
        project_step_version_key(steps[1]),
    }


def test_declared_check_target_paths_retire_pre_floor_only_targets() -> None:
    """Deploy admission lists active witnesses only for an at-floor project."""
    at_floor = declared_check_target_paths("example", _FLOOR)
    below_floor = declared_check_target_paths("example", "0.89.0")
    retired_only = set(below_floor) - set(at_floor)
    assert retired_only
    assert retired_only.isdisjoint(at_floor)
    assert "templates/base.html" in at_floor


def test_deploy_admission_ignores_retired_only_directory_but_refuses_active_one(
    tmp_path,
) -> None:
    """A repurposed retired-only path cannot refuse a supported deploy."""
    project = tmp_path / "example"
    project.mkdir()
    StateManager(project).save(_state(_FLOOR))
    retired_only = sorted(
        set(declared_check_target_paths("example", "0.89.0"))
        - set(declared_check_target_paths("example", _FLOOR))
    )
    retired_dir = project / retired_only[0]
    retired_dir.mkdir(parents=True)

    _admit_project_snapshot(project)

    active_dir = project / "templates" / "base.html"
    active_dir.mkdir(parents=True)
    with pytest.raises(click.ClickException):
        _admit_project_snapshot(project)


def test_fresh_adoption_ids_record_active_steps_and_module_vintages_only() -> None:
    """A fresh ledger stamps active project ids plus module vintage ids."""
    floor_tuple = parse_version_tuple(_FLOOR)
    retired_ids = {
        step.id
        for step in load_declared_project_steps()
        if parse_version_tuple(step.minimum) < floor_tuple
    }
    ids = active_adoption_step_ids(("orgs",), _FLOOR)
    assert retired_ids.isdisjoint(ids)
    orgs_vintage = load_shipped_contract_manifests(("orgs",))["orgs"].contract_vintage
    assert orgs_vintage is not None and orgs_vintage.id in ids


def test_fresh_snapshot_stamps_active_ids_only_through_production_path(
    tmp_path,
) -> None:
    """The fresh-state writer records active version keys and the scalar."""
    config = SimpleNamespace(
        project=SimpleNamespace(
            slug="example", package="example", theme="showcase_react"
        ),
        modules={},
    )
    snapshot = _build_project_state_snapshot(
        tmp_path, config, None, [], SimpleNamespace(config_deltas={})
    )
    declared = load_declared_project_steps()
    adopted = set(snapshot.project.adopted_contract_steps or ())
    # The fresh writer withholds well-formed sealed-module steps, whose
    # modules this snapshot does not install.
    assert adopted == {
        project_step_version_key(step)
        for step in active_contract_steps(declared, _FLOOR, _FLOOR)
        if step_applies_to_installed_modules(step, ())
    }
    assert snapshot.project.contract_version == "0.91.0"
    assert snapshot.project.project_contract == "0.91.0"


def test_deploy_admission_floor_refusal_precedes_witness_reads(
    tmp_path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A pre-floor deploy gets the instruction, not a witness-read error."""
    project = tmp_path / "example"
    project.mkdir()
    StateManager(project).save(_state("0.89.0"))
    retired_only = sorted(
        set(declared_check_target_paths("example", "0.89.0"))
        - set(declared_check_target_paths("example", _FLOOR))
    )
    (project / retired_only[0]).mkdir(parents=True)

    # Admission refuses unconditionally here; the confirming flag form is
    # covered at the command boundary below, so a retired-only witness
    # that cannot be read cannot mask the instruction on either form.
    with pytest.raises(click.Abort):
        _admit_project_snapshot(project)
    err = capsys.readouterr().err
    assert "below the direct-upgrade floor 0.90.0" in err
    assert "Reach that baseline first" in err
    assert "not a regular file" not in err


def _state_with_orgs(project_contract: str) -> QuickScaleState:
    state = _state(project_contract)
    state.modules = {
        "orgs": ModuleState(
            name="orgs",
            version="0.89.0",
            prefix="modules/orgs",
            branch="splits/orgs-module",
            installed_at="2026-09-16T00:00:00",
        )
    }
    return state


def test_update_confirming_below_floor_refuses_before_pull(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    """Confirming update stops at the floor: no pull, state untouched."""
    project = tmp_path / "example"
    project.mkdir()
    StateManager(project).save(_state_with_orgs("0.89.0"))
    state_path = project / ".quickscale" / "state.yml"
    before = state_path.read_bytes()
    run_update = Mock()

    monkeypatch.chdir(project)
    monkeypatch.setattr(_module_shared, "_validate_update_environment", Mock())
    monkeypatch.setattr(_module_update, "_run_update_under_lock", run_update)

    result = CliRunner().invoke(
        _module_update.update,
        ["--no-preview", "--confirm-contract-adoption"],
    )

    assert result.exit_code == 1
    assert "below the direct-upgrade floor 0.90.0" in result.output
    assert "Reach that baseline first" in result.output
    assert run_update.call_count == 0
    assert state_path.read_bytes() == before


def test_deploy_confirming_below_floor_refuses_before_witness_reads_and_remote(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    """Confirming deploy prints the floor instruction, not a witness error."""
    project = tmp_path / "example"
    project.mkdir()
    StateManager(project).save(_state("0.89.0"))
    state_path = project / ".quickscale" / "state.yml"
    before = state_path.read_bytes()
    retired_only = sorted(
        set(declared_check_target_paths("floorprobe", "0.89.0"))
        - set(declared_check_target_paths("floorprobe", _FLOOR))
    )
    (project / retired_only[0]).mkdir(parents=True)
    first_step = Mock()

    monkeypatch.chdir(project)
    monkeypatch.setattr(_deploy_steps, "_check_uncommitted_changes_step", first_step)

    result = CliRunner().invoke(
        _deploy_railway,
        ["--project-name", "example", "--confirm-contract-adoption"],
    )

    assert result.exit_code == 1
    assert "below the direct-upgrade floor 0.90.0" in result.output
    assert "Reach that baseline first" in result.output
    assert "not a regular file" not in result.output
    assert "cannot be read" not in result.output
    assert "Deploying to Railway" not in result.output
    assert first_step.call_count == 0
    assert state_path.read_bytes() == before


def test_superseded_steps_leave_the_floor_active_window() -> None:
    """A successor replaces its named steps only inside the active window."""
    old = _step("old-0-90-step", "0.90.0")
    new = ProjectContractStep(
        id="new-0-91-step",
        minimum="0.91.0",
        title="Adopt the replacement",
        step_class="manual",
        manual_adoption_steps=["Complete the replacement."],
        supersedes=("old-0-90-step",),
    )

    assert [step.id for step in active_contract_steps((old, new), _FLOOR, _FLOOR)] == [
        "new-0-91-step"
    ]
    for contract, floor in (("0.89.0", _FLOOR), (None, _FLOOR), (_FLOOR, None)):
        assert {
            step.id for step in active_contract_steps((old, new), contract, floor)
        } == {"old-0-90-step", "new-0-91-step"}


def test_shipped_superseded_ids_are_retired_in_the_active_window() -> None:
    """The shipped replacements retire the old witnesses at the floor."""
    declared = load_declared_project_steps()
    active = active_contract_steps(declared, _FLOOR, _FLOOR)
    active_ids = {step.id for step in active}
    superseded_ids = {old for step in active for old in step.supersedes}
    assert superseded_ids
    assert superseded_ids.isdisjoint(active_ids)
    assert {
        "orgs-restore-finalizer-chain-order",
        "ui-kit-lockstep-adoption",
    } <= active_ids

    diagnostics = check_contract_vintage(
        _FLOOR,
        None,
        project_steps=declared,
        adopted_steps=(),
        direct_upgrade_floor=_FLOOR,
    )
    behind_ids = {
        cast(dict[str, object], entry)["id"]
        for entry in cast(list[object], diagnostics["project_steps_behind"])
    }
    assert superseded_ids.isdisjoint(behind_ids)
    assert {
        "orgs-restore-finalizer-chain-order",
        "ui-kit-lockstep-adoption",
    } <= behind_ids
    fresh_ids = set(active_adoption_step_ids((), _FLOOR))
    assert superseded_ids.isdisjoint(fresh_ids)
    assert {
        "orgs-restore-finalizer-chain-order",
        "ui-kit-lockstep-adoption",
    } <= fresh_ids


def test_split_shipped_declaration_matches_inline_cli_diagnostics(tmp_path) -> None:
    """Regrouped shipped steps give the CLI reader identical pending output.

    The shipped split declaration is compared against an inline twin
    built from its aggregated steps (shipped order kept, ``order`` keys
    dropped) in a directory with no release files.  Under identical
    recorded states the legacy CLI diagnostics must match exactly,
    including a recorded at-floor step reducing the behind list.
    """
    shipped_raw = yaml.safe_load(
        PROJECT_CONTRACT_DECLARATION_PATH.read_text(encoding="utf-8")
    )
    if "steps" in shipped_raw:
        shipped_steps = shipped_raw["steps"]
    else:
        shipped_steps = []
        releases_dir = PROJECT_CONTRACT_DECLARATION_PATH.parent / "contract_steps"
        for release_file in sorted(releases_dir.glob("*.yml")):
            shipped_steps.extend(
                yaml.safe_load(release_file.read_text(encoding="utf-8")).get(
                    "steps", []
                )
            )
        shipped_steps.sort(key=lambda step: step["order"])
    index = {key: value for key, value in shipped_raw.items() if key != "steps"}
    inline_steps = [
        {key: value for key, value in step.items() if key != "order"}
        for step in shipped_steps
    ]
    declaration_path = tmp_path / "project_contract.yml"
    declaration_path.write_text(
        yaml.safe_dump({**index, "steps": inline_steps}, sort_keys=False),
        encoding="utf-8",
    )

    split = load_project_contract_vintage()
    inline = load_project_contract_vintage(declaration_path)
    assert inline.steps == split.steps

    floor = inline.direct_upgrade_floor
    assert floor is not None
    first_active = active_contract_steps(inline.steps, _FLOOR, floor)[0]
    recorded_states = [
        (None, ()),
        ("0.89.0", ()),
        (_FLOOR, ()),
        (_FLOOR, (first_active.id,)),
    ]
    for project_contract, adopted in recorded_states:
        inline_diagnostics = check_contract_vintage(
            project_contract,
            None,
            project_steps=inline.steps,
            adopted_steps=adopted,
            direct_upgrade_floor=floor,
        )
        split_diagnostics = check_contract_vintage(
            project_contract,
            None,
            project_steps=split.steps,
            adopted_steps=adopted,
            direct_upgrade_floor=split.direct_upgrade_floor,
        )
        assert split_diagnostics == inline_diagnostics
        assert inline_diagnostics["project_steps_behind"]
