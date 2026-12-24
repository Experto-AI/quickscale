"""Dual-read parity controls for contract-vintage readers and recorders.

Every pending/preflight/status reader credits a recorded token when it is a
step's release-keyed version key or a unique legacy alias while displaying
the same legacy ids, and C2 writers now record new adoptions by version key
while preserving legacy tokens by union.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterable
from pathlib import Path
from typing import cast

import click
import pytest
from click.testing import CliRunner

from quickscale_cli.commands import status_command
from quickscale_cli.commands._contract_vintage_tokens import (
    module_vintage_version_key,
    project_step_version_key,
)
from quickscale_cli.commands._status_diagnostics import _compute_drift_diagnostics
from quickscale_cli.commands.contract_vintage import (
    active_contract_steps,
    check_contract_vintage,
    enforce_contract_vintage,
    load_shipped_contract_manifests,
    pending_automatic_step_ids,
    pending_mechanical_step_ids,
    pending_package_step_ids,
    recorded_step_content_failures,
    recorded_step_package_proof_failures,
)
from quickscale_core.contracts.adoption_verification import (
    step_applies_to_installed_modules,
)
from quickscale_core.manifest import (
    ContentCheckTarget,
    ContractContentCheck,
    ContractVintage,
    ProjectContractStep,
    load_project_contract_vintage,
    parse_version_tuple,
)
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.schema.state_schema import (
    ModuleState,
    ProjectState,
    QuickScaleState,
    StateManager,
)

from quickscale_core.contracts._adoption_applicability import (
    _is_well_formed_sealed_step,
)

from test_contract_vintage_enforcement import (
    _write_declared_content_checks,
    _write_effective_pin_state,
)

_DECLARATION = load_project_contract_vintage()
_FLOOR = _DECLARATION.direct_upgrade_floor


def _state(
    project_contract: str | None,
    *,
    modules: tuple[str, ...] = (),
    adopted_steps: Iterable[str] = (),
    contract_version: str | None = None,
) -> QuickScaleState:
    return QuickScaleState(
        version="1",
        project=ProjectState(
            slug="example",
            package="example",
            theme="showcase_react",
            project_contract=project_contract,
            contract_version=contract_version,
            adopted_contract_steps=list(adopted_steps),
            created_at="2025-01-01T00:00:00",
            last_applied="2025-01-01T00:00:00",
        ),
        modules={
            name: ModuleState(
                name=name,
                version="0.90.0",
                embedded_at="2025-01-01T00:00:00",
                prefix=f"modules/{name}",
                branch=f"splits/{name}-module",
                installed_at="2026-09-16T00:00:00",
            )
            for name in modules
        },
    )


def _active(project_contract: str) -> tuple[ProjectContractStep, ...]:
    # These fixtures install no module whose sealed step they census: a
    # well-formed sealed-module step for an absent module is inapplicable
    # to every reader, so the census excludes it exactly as they do.
    return tuple(
        step
        for step in active_contract_steps(_DECLARATION.steps, project_contract, _FLOOR)
        if step_applies_to_installed_modules(step, ())
    )


def _baseline_steps(
    project_contract: str,
) -> tuple[ProjectContractStep, ...]:
    cap = parse_version_tuple(project_contract)
    return tuple(
        step
        for step in _active(project_contract)
        if parse_version_tuple(step.minimum) <= cap
    )


def _module_vintages(
    module_names: tuple[str, ...],
) -> dict[str, ContractVintage]:
    result: dict[str, ContractVintage] = {}
    for name, manifest in load_shipped_contract_manifests(module_names).items():
        if manifest.contract_vintage is not None:
            result[name] = manifest.contract_vintage
    return result


def _token_pair(
    steps: Iterable[ProjectContractStep],
    module_entries: Iterable[tuple[str, ContractVintage]],
) -> tuple[list[str], list[str]]:
    step_list = list(steps)
    vintage_list = list(module_entries)
    legacy = [step.id for step in step_list] + [
        vintage.id for _module, vintage in vintage_list if vintage.id
    ]
    release_keyed = [project_step_version_key(step) for step in step_list] + [
        module_vintage_version_key(module, vintage) for module, vintage in vintage_list
    ]
    return legacy, release_keyed


@pytest.mark.parametrize("baseline", ["0.89.0", "0.90.0"])
def test_check_contract_vintage_matches_for_legacy_and_release_keyed_tokens(
    baseline: str,
) -> None:
    """Both token forms leave the same ordered behind lists and counts."""
    recorded = _baseline_steps(baseline)
    recorded_ids = {step.id for step in recorded}
    installed = ("orgs", "billing")
    # A sealed step whose module is not installed is inapplicable, so it
    # is not behind; the installed billing sealed step stays behind. The
    # census starts from every active step, not the _active() subset.
    active_all = active_contract_steps(_DECLARATION.steps, baseline, _FLOOR)
    expected_behind = [
        step
        for step in active_all
        if step.id not in recorded_ids
        and not (
            _is_well_formed_sealed_step(step)
            and step.content_check is not None
            and step.content_check.requires_modules[0] not in installed
        )
    ]
    manifests = load_shipped_contract_manifests(installed)
    vintages = _module_vintages(installed)
    legacy_tokens, key_tokens = _token_pair(
        recorded, ((name, vintages[name]) for name in installed)
    )

    legacy = check_contract_vintage(
        baseline,
        manifests,
        project_steps=_DECLARATION.steps,
        adopted_steps=legacy_tokens,
        direct_upgrade_floor=_FLOOR,
    )
    keyed = check_contract_vintage(
        baseline,
        manifests,
        project_steps=_DECLARATION.steps,
        adopted_steps=key_tokens,
        direct_upgrade_floor=_FLOOR,
    )

    assert legacy == keyed
    behind = cast(list[dict[str, object]], legacy["project_steps_behind"])
    assert [(entry["id"], entry["class"], entry["minimum"]) for entry in behind] == [
        (step.id, step.step_class, step.minimum) for step in expected_behind
    ]
    # The declared count includes the inapplicable sealed step; the
    # behind census above does not.
    assert legacy["project_step_count"] == len(
        active_contract_steps(_DECLARATION.steps, baseline, _FLOOR)
    )
    assert legacy["project_steps_behind_count"] == len(expected_behind)
    assert legacy["modules_behind"] == []
    assert legacy["below_direct_upgrade_floor"] is (baseline == "0.89.0")


def test_pending_order_with_an_earlier_gap_matches_both_token_forms() -> None:
    """A missing earlier step stays ordered in the pending list on both token forms."""
    active = _active(_FLOOR)
    # Sealed steps are inapplicable while their module is absent from this
    # orgs-only fixture, so the gap indexes range over unsealed steps.
    candidates = [step for step in active if not _is_well_formed_sealed_step(step)]
    missing = {candidates[index].id for index in (1, 40, 100, len(candidates) - 1)}
    recorded = [step for step in active if step.id not in missing]
    manifests = load_shipped_contract_manifests(("orgs",))
    vintage = manifests["orgs"].contract_vintage
    assert vintage is not None
    legacy_tokens, key_tokens = _token_pair(recorded, (("orgs", vintage),))

    legacy = check_contract_vintage(
        _FLOOR,
        manifests,
        project_steps=_DECLARATION.steps,
        adopted_steps=legacy_tokens,
        direct_upgrade_floor=_FLOOR,
    )
    keyed = check_contract_vintage(
        _FLOOR,
        manifests,
        project_steps=_DECLARATION.steps,
        adopted_steps=key_tokens,
        direct_upgrade_floor=_FLOOR,
    )

    assert legacy == keyed
    behind = cast(list[dict[str, object]], legacy["project_steps_behind"])
    assert [entry["id"] for entry in behind] == [
        step.id for step in active if step.id in missing
    ]


def test_module_vintage_membership_change_credits_both_token_forms() -> None:
    """An installed module's vintage surfaces until a legacy or key token credits it."""
    recorded = _baseline_steps(_FLOOR)
    orgs = load_shipped_contract_manifests(("orgs",))
    billing = load_shipped_contract_manifests(("billing",))
    orgs_vintage = orgs["orgs"].contract_vintage
    billing_vintage = billing["billing"].contract_vintage
    assert orgs_vintage is not None and billing_vintage is not None
    manifests = {**orgs, **billing}
    base_legacy, base_keys = _token_pair(recorded, (("orgs", orgs_vintage),))

    legacy = check_contract_vintage(
        _FLOOR,
        manifests,
        project_steps=_DECLARATION.steps,
        adopted_steps=base_legacy,
        direct_upgrade_floor=_FLOOR,
    )
    keyed = check_contract_vintage(
        _FLOOR,
        manifests,
        project_steps=_DECLARATION.steps,
        adopted_steps=base_keys,
        direct_upgrade_floor=_FLOOR,
    )
    assert legacy == keyed
    assert [entry["module"] for entry in legacy["modules_behind"]] == ["billing"]
    assert legacy["modules_behind_count"] == 1

    for tokens, module, vintage in (
        ([*base_legacy, billing_vintage.id or ""], "billing", billing_vintage),
        (
            [
                *base_keys,
                module_vintage_version_key("billing", billing_vintage),
            ],
            "billing",
            billing_vintage,
        ),
    ):
        checked = check_contract_vintage(
            _FLOOR,
            manifests,
            project_steps=_DECLARATION.steps,
            adopted_steps=tokens,
            direct_upgrade_floor=_FLOOR,
        )
        assert checked["modules_behind"] == []
        assert module == "billing" and vintage.id is not None


def test_pending_readers_credit_release_keyed_tokens(
    tmp_path: Path,
) -> None:
    """Mechanical, package, and automatic pending readers accept key tokens."""
    project = tmp_path / "example"
    project.mkdir()
    (project / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    _write_effective_pin_state(project)
    (project / "settings.py").write_text("new shape\n", encoding="utf-8")
    steps = (
        ProjectContractStep(
            id="fixture-mech-recorded",
            minimum="0.90.0",
            title="Recorded managed step",
            step_class="managed",
            version_key="0.90.0/fixture-mech-recorded",
        ),
        ProjectContractStep(
            id="fixture-mech",
            minimum="0.90.0",
            title="Managed step",
            step_class="managed",
            version_key="0.90.0/fixture-mech",
        ),
        ProjectContractStep(
            id="fixture-pkg-recorded",
            minimum="0.90.0",
            title="Recorded package step",
            step_class="package",
            package_minimum="0.91.0",
            version_key="0.90.0/fixture-pkg-recorded",
        ),
        ProjectContractStep(
            id="fixture-pkg",
            minimum="0.90.0",
            title="Package step",
            step_class="package",
            package_minimum="0.91.0",
            version_key="0.90.0/fixture-pkg",
        ),
        ProjectContractStep(
            id="fixture-info",
            minimum="0.90.0",
            title="Informational step",
            step_class="informational",
            version_key="0.90.0/fixture-info",
        ),
        ProjectContractStep(
            id="fixture-manual-recorded",
            minimum="0.90.0",
            title="Recorded manual step",
            step_class="manual",
            manual_adoption_steps=["Adopt the change."],
            content_check=ContractContentCheck(
                targets=(ContentCheckTarget(path="settings.py", contains="new shape"),)
            ),
            version_key="0.90.0/fixture-manual-recorded",
        ),
        ProjectContractStep(
            id="fixture-manual",
            minimum="0.90.0",
            title="Manual step",
            step_class="manual",
            manual_adoption_steps=["Adopt the change."],
            content_check=ContractContentCheck(
                targets=(ContentCheckTarget(path="settings.py", contains="new shape"),)
            ),
            version_key="0.90.0/fixture-manual",
        ),
    )
    legacy = _state(
        _FLOOR,
        adopted_steps=(
            "fixture-mech-recorded",
            "fixture-pkg-recorded",
            "fixture-info",
            "fixture-manual-recorded",
        ),
    )
    keyed = _state(
        _FLOOR,
        adopted_steps=(
            "0.90.0/fixture-mech-recorded",
            "0.90.0/fixture-pkg-recorded",
            "0.90.0/fixture-info",
            "0.90.0/fixture-manual-recorded",
        ),
    )

    for reader in (
        lambda state: pending_mechanical_step_ids(state, project_steps=steps),
        lambda state: pending_package_step_ids(state, project, project_steps=steps),
        lambda state: pending_automatic_step_ids(state, project, project_steps=steps),
    ):
        legacy_pending = reader(legacy)
        keyed_pending = reader(keyed)
        assert legacy_pending == keyed_pending

    assert pending_mechanical_step_ids(legacy, project_steps=steps) == ("fixture-mech",)
    assert pending_package_step_ids(legacy, project, project_steps=steps) == (
        "fixture-pkg",
    )
    assert pending_automatic_step_ids(legacy, project, project_steps=steps) == (
        "fixture-manual",
    )


def test_recorded_checks_credit_release_keyed_tokens(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Recorded content and package proof failures resolve key tokens to legacy ids."""
    import quickscale_cli.commands.contract_vintage as contract_vintage

    project = tmp_path / "example"
    project.mkdir()
    (project / "settings.py").write_text("old shape\n", encoding="utf-8")
    manual = ProjectContractStep(
        id="fixture-recorded",
        minimum="0.90.0",
        title="Recorded manual step",
        step_class="manual",
        manual_adoption_steps=["Adopt the new shape."],
        content_check=ContractContentCheck(
            targets=(ContentCheckTarget(path="settings.py", contains="new shape"),)
        ),
        version_key="0.90.0/fixture-recorded",
    )
    monkeypatch.setattr(
        contract_vintage, "load_declared_project_steps", lambda: (manual,)
    )
    legacy = _state(_FLOOR, adopted_steps=("fixture-recorded",))
    keyed = _state(_FLOOR, adopted_steps=("0.90.0/fixture-recorded",))

    legacy_failures = recorded_step_content_failures(legacy, project)
    keyed_failures = recorded_step_content_failures(keyed, project)

    assert legacy_failures == keyed_failures
    assert [failure.step_id for failure in legacy_failures] == ["fixture-recorded"]

    package_project = tmp_path / "package-project"
    package_project.mkdir()
    (package_project / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        'quickscale-core = ">=0.90.0,<0.91.0"\n'
        'quickscale-ui = ">=0.90.0,<0.91.0"\n',
        encoding="utf-8",
    )
    _write_effective_pin_state(package_project)
    package = ProjectContractStep(
        id="fixture-package",
        minimum="0.90.0",
        title="Recorded package step",
        step_class="package",
        package_minimum="0.91.0",
        version_key="0.90.0/fixture-package",
    )
    monkeypatch.setattr(
        contract_vintage, "load_declared_project_steps", lambda: (package,)
    )
    package_legacy = _state("0.91.0", adopted_steps=("fixture-package",))
    package_keyed = _state("0.91.0", adopted_steps=("0.90.0/fixture-package",))

    legacy_proof = recorded_step_package_proof_failures(package_legacy, package_project)
    keyed_proof = recorded_step_package_proof_failures(package_keyed, package_project)

    assert legacy_proof == keyed_proof
    assert [failure.step_id for failure in legacy_proof] == ["fixture-package"]


def test_enforce_contract_vintage_output_matches_both_token_forms(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Missing-step and failing adopted-check refusals match for both token forms."""
    recorded = _baseline_steps(_FLOOR)
    vintages = _module_vintages(("orgs",))
    manifests = load_shipped_contract_manifests(("orgs",))
    legacy_tokens, key_tokens = _token_pair(recorded, (("orgs", vintages["orgs"]),))
    legacy_state = _state(_FLOOR, adopted_steps=legacy_tokens)
    keyed_state = _state(_FLOOR, adopted_steps=key_tokens)

    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            legacy_state,
            manifests,
            operation="'quickscale apply'",
            acknowledged=False,
            project_steps=_DECLARATION.steps,
            direct_upgrade_floor=_FLOOR,
        )
    legacy_output = capsys.readouterr().err

    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            keyed_state,
            manifests,
            operation="'quickscale apply'",
            acknowledged=False,
            project_steps=_DECLARATION.steps,
            direct_upgrade_floor=_FLOOR,
        )
    keyed_output = capsys.readouterr().err
    assert legacy_output == keyed_output

    active = _active(_FLOOR)
    full_legacy, full_keys = _token_pair(active, (("orgs", vintages["orgs"]),))
    enforce_contract_vintage(
        _state(_FLOOR, adopted_steps=full_legacy),
        manifests,
        operation="'quickscale deploy railway'",
        acknowledged=False,
        project_steps=_DECLARATION.steps,
        direct_upgrade_floor=_FLOOR,
    )
    enforce_contract_vintage(
        _state(_FLOOR, adopted_steps=full_keys),
        manifests,
        operation="'quickscale deploy railway'",
        acknowledged=False,
        project_steps=_DECLARATION.steps,
        direct_upgrade_floor=_FLOOR,
    )

    project = tmp_path / "adopted-check"
    project.mkdir()
    (project / "settings.py").write_text("old shape\n", encoding="utf-8")
    step = ProjectContractStep(
        id="fixture-adopted",
        minimum="0.90.0",
        title="Adopted failing step",
        step_class="manual",
        manual_adoption_steps=["Adopt the new shape."],
        content_check=ContractContentCheck(
            targets=(ContentCheckTarget(path="settings.py", contains="new shape"),),
            requires_modules=("orgs",),
        ),
        version_key="0.90.0/fixture-adopted",
    )
    messages: list[str] = []
    for tokens in (("fixture-adopted",), ("0.90.0/fixture-adopted",)):
        with pytest.raises(click.ClickException) as error:
            enforce_contract_vintage(
                _state(
                    _FLOOR,
                    modules=("orgs",),
                    adopted_steps=tokens,
                ),
                None,
                operation="'quickscale apply'",
                acknowledged=False,
                project_steps=(step,),
                direct_upgrade_floor=_FLOOR,
                project_path=project,
            )
        messages.append(str(error.value))
    assert messages[0] == messages[1]
    assert "fixture-adopted" in messages[0]


def test_status_readers_match_and_remain_idempotent_across_token_forms(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Status JSON is identical for both token forms and leaves state bytes untouched."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(
        project, package="example", modules=("orgs", "billing")
    )
    modules = ("orgs", "billing")
    for name in modules:
        module_dir = project / "modules" / name
        module_dir.mkdir(parents=True, exist_ok=True)
        source = Path(__file__).parents[2] / "quickscale_modules" / name / "module.yml"
        shutil.copyfile(source, module_dir / "module.yml")
    recorded = _baseline_steps(_FLOOR)
    vintages = _module_vintages(modules)
    legacy_tokens, key_tokens = _token_pair(
        recorded, ((name, vintages[name]) for name in modules)
    )
    state_file = project / ".quickscale" / "state.yml"
    monkeypatch.chdir(project)

    outputs: list[str] = []
    for tokens in (legacy_tokens, key_tokens):
        state = _state(_FLOOR, modules=modules, adopted_steps=tokens)
        StateManager(project).save(state)
        state_bytes = state_file.read_bytes()
        first = CliRunner().invoke(status_command.status, ["--json"])
        second = CliRunner().invoke(status_command.status, ["--json"])
        assert first.exit_code == 0, first.output
        assert second.exit_code == 0, second.output
        assert first.output == second.output
        assert state_file.read_bytes() == state_bytes
        outputs.append(first.output)
    assert outputs[0] == outputs[1]
    diagnostics = json.loads(outputs[1])["drift"]["contract_vintage"]
    assert diagnostics["project_steps_behind"]
    assert diagnostics["modules_behind"] == []

    # Direct drift diagnostics agree with the CLI output.
    state = ProjectStateManager(project).load_state()
    assert state is not None
    sm = StateManager(project)
    direct = _compute_drift_diagnostics(
        project,
        state,
        ProjectStateManager(project),
        sm,
        manifests=load_shipped_contract_manifests(modules),
        contract_manifests=load_shipped_contract_manifests(modules),
    )
    assert direct["contract_vintage"] == diagnostics


def test_reader_refuses_ambiguous_legacy_alias() -> None:
    """A shared bare legacy name refuses instead of crediting a step."""
    first = ProjectContractStep(
        id="shared-step",
        minimum="0.90.0",
        title="First",
        step_class="manual",
        version_key="0.90.0/shared-step",
    )
    second = ProjectContractStep(
        id="shared-step",
        minimum="0.91.0",
        title="Second",
        step_class="manual",
        version_key="0.91.0/shared-step",
    )

    with pytest.raises(click.ClickException, match="Ambiguous legacy contract"):
        check_contract_vintage(
            _FLOOR,
            None,
            project_steps=(first, second),
            adopted_steps=("shared-step",),
            direct_upgrade_floor=_FLOOR,
        )
    with pytest.raises(click.ClickException, match="Ambiguous legacy contract"):
        check_contract_vintage(
            _FLOOR,
            None,
            project_steps=(first, second),
            adopted_steps=("0.90.0/shared-step",),
            direct_upgrade_floor=_FLOOR,
        )
