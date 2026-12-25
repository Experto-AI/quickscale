"""Recorder retry controls for legacy and release-keyed contract adoption.

C2 recorders write new adoptions as release-keyed version keys, preserve
legacy recorded tokens by union, and persist the monotonic completion
scalar while retrying states whose adopted tokens are release-keyed.
These controls cover covering completed ledgers, a lagging
`project_contract`, an absent floor scalar with covering or partial
`contract_version`, partial-ledger module vintage refusal, and
release-keyed token writing for a new module vintage.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import cast

import click
import pytest

from quickscale_cli.commands._contract_vintage_tokens import (
    module_vintage_version_key,
    project_step_version_key,
)
from quickscale_cli.commands.contract_vintage import (
    check_contract_vintage,
    enforce_adoption_content,
    enforce_contract_vintage,
    load_shipped_contract_manifests,
    pending_automatic_step_ids,
    record_automatic_contract_adoption,
    record_confirmed_adoption,
    record_contract_adoption,
)
from quickscale_core.manifest import ProjectContractStep, parse_version_tuple
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.schema.state_schema import StateManager

from test_contract_vintage_dual_read import (
    _DECLARATION,
    _FLOOR,
    _active,
    _module_vintages,
    _state,
)
from test_contract_vintage_enforcement import (
    _record_fixture_region_hashes,
    _write_declared_content_checks,
)

import quickscale_cli.commands._sealed_proof_provider as _sealed_proof_provider_module
from quickscale_cli.commands._module_update_target import _SealedDeliveryProof


@pytest.fixture(autouse=True)
def _stub_sealed_installation_proof(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep recorder fixtures independent of seal receipts.

    Their fixture states carry no real seal receipts; a proved verdict
    keeps the sealed steps recordable and re-verifiable like the text
    witnesses the fixtures write, while the proof itself has dedicated
    coverage in the sealed-module controls.
    """
    monkeypatch.setattr(
        _sealed_proof_provider_module,
        "_prove_sealed_installation",
        lambda project_path, module_state, *, remote, minimum_version=None: (
            _SealedDeliveryProof(
                str(
                    module_state.get("name")
                    if isinstance(module_state, dict)
                    else getattr(module_state, "name", "unknown")
                ),
                True,
            )
        ),
    )


def test_recorder_treats_release_keyed_state_as_already_recorded(
    tmp_path: Path,
) -> None:
    """A synthetic version-keyed state retries byte-identically with no write."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    active = _active(_FLOOR, installed_modules=("orgs",))
    vintages = _module_vintages(("orgs",))
    tokens = [project_step_version_key(step) for step in active] + [
        module_vintage_version_key("orgs", vintages["orgs"])
    ]
    state = _state(
        "0.91.0",
        modules=("orgs",),
        adopted_steps=tokens,
        contract_version="0.91.0",
    )
    StateManager(project).save(state)
    state_file = project / ".quickscale" / "state.yml"
    state_bytes = state_file.read_bytes()

    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    assert record_contract_adoption(loaded, project) == "0.91.0"
    assert loaded.project.adopted_contract_steps == tokens
    assert loaded.project.contract_version == "0.91.0"
    assert state_file.read_bytes() == state_bytes

    confirmed = record_confirmed_adoption(project, operation="deploy")
    assert confirmed.report == "0.91.0"
    assert confirmed.written_state_bytes is None
    assert confirmed.state is not None
    assert confirmed.state.project.adopted_contract_steps == tokens
    assert state_file.read_bytes() == state_bytes

    automatic_state = ProjectStateManager(project).load_state()
    assert automatic_state is not None
    assert record_automatic_contract_adoption(automatic_state, project) == "0.91.0"
    assert automatic_state.project.adopted_contract_steps == tokens
    assert state_file.read_bytes() == state_bytes


def _assert_lagging_confirmations(
    project: Path,
    state_file: Path,
    state_bytes: bytes,
    tokens: list[str],
) -> None:
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    assert record_contract_adoption(loaded, project) == "0.91.0"
    assert loaded.project.project_contract == _FLOOR
    assert loaded.project.adopted_contract_steps == tokens
    assert loaded.project.contract_version == "0.91.0"
    assert state_file.read_bytes() == state_bytes
    confirmed = record_confirmed_adoption(project, operation="deploy")
    assert confirmed.report == "0.91.0"
    assert confirmed.written_state_bytes is None
    assert confirmed.state is not None
    assert confirmed.state.project.project_contract == _FLOOR
    assert state_file.read_bytes() == state_bytes


def _assert_lagging_automatic(
    project: Path, state_file: Path, state_bytes: bytes
) -> None:
    automatic_state = ProjectStateManager(project).load_state()
    assert automatic_state is not None
    assert record_automatic_contract_adoption(automatic_state, project) == "0.91.0"
    assert automatic_state.project.project_contract == _FLOOR
    assert state_file.read_bytes() == state_bytes


def test_recorder_retries_completed_keyed_state_with_lagging_floor_scalar(
    tmp_path: Path,
) -> None:
    """A completed version keys a lagging project_contract retry without a write."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    active = _active(_FLOOR, installed_modules=("orgs",))
    vintages = _module_vintages(("orgs",))
    orgs_vintage_id = cast(str, vintages["orgs"].id)
    tokens = [project_step_version_key(step) for step in active] + [
        module_vintage_version_key("orgs", vintages["orgs"])
    ]
    state = _state(
        _FLOOR,
        modules=("orgs",),
        adopted_steps=tokens,
        contract_version="0.91.0",
    )
    StateManager(project).save(state)
    state_file = project / ".quickscale" / "state.yml"
    state_bytes = state_file.read_bytes()

    _assert_lagging_confirmations(project, state_file, state_bytes, tokens)
    _assert_lagging_automatic(project, state_file, state_bytes)

    legacy_state = ProjectStateManager(project).load_state()
    assert legacy_state is not None
    legacy_state.project.contract_version = None
    legacy_state.project.adopted_contract_steps = [
        *(step.id for step in active),
        orgs_vintage_id,
    ]
    StateManager(project).save(legacy_state)
    assert record_contract_adoption(legacy_state, project) == "0.91.0"
    assert legacy_state.project.project_contract == "0.91.0"
    assert legacy_state.project.contract_version == "0.91.0"
    assert legacy_state.project.adopted_contract_steps == [
        *(step.id for step in active),
        orgs_vintage_id,
    ]


def test_recorder_retries_absent_floor_completed_keyed_state(
    tmp_path: Path,
) -> None:
    """An absent project_contract with a covering contract_version does not write."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    active = _active(_FLOOR, installed_modules=("orgs",))
    vintages = _module_vintages(("orgs",))
    tokens = [project_step_version_key(step) for step in active] + [
        module_vintage_version_key("orgs", vintages["orgs"])
    ]
    state = _state(
        None,
        modules=("orgs",),
        adopted_steps=tokens,
        contract_version="0.91.0",
    )
    StateManager(project).save(state)
    state_file = project / ".quickscale" / "state.yml"
    state_bytes = state_file.read_bytes()

    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    assert loaded.project.project_contract is None
    assert record_contract_adoption(loaded, project) == "0.91.0"
    assert loaded.project.project_contract is None
    assert loaded.project.adopted_contract_steps == tokens
    assert state_file.read_bytes() == state_bytes

    confirmed = record_confirmed_adoption(project, operation="deploy")
    assert confirmed.report == "0.91.0"
    assert confirmed.written_state_bytes is None
    assert confirmed.state is not None
    assert confirmed.state.project.project_contract is None
    assert state_file.read_bytes() == state_bytes

    automatic_state = ProjectStateManager(project).load_state()
    assert automatic_state is not None
    assert record_automatic_contract_adoption(automatic_state, project) == "0.91.0"
    assert automatic_state.project.project_contract is None
    assert automatic_state.project.adopted_contract_steps == tokens
    assert state_file.read_bytes() == state_bytes


def _partial_absent_floor_setup(project: Path):
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    active = _active(_FLOOR, installed_modules=("orgs",))
    missing = next(step for step in active if step.step_class == "informational")
    blocked = next(
        step
        for step in _DECLARATION.steps
        if parse_version_tuple(step.minimum) < parse_version_tuple(_FLOOR)
        and step.step_class == "manual"
        and step.content_check is not None
        and not step.content_check.requires_modules
    )
    target_path = project / blocked.content_check.targets[0].path.replace(
        "{package}", "example"
    )
    target_path.write_text("unproved content\n", encoding="utf-8")
    vintages = _module_vintages(("orgs",))
    base_tokens = [
        project_step_version_key(step) for step in active if step.id != missing.id
    ] + [module_vintage_version_key("orgs", vintages["orgs"])]
    state = _state(
        None,
        modules=("orgs",),
        adopted_steps=base_tokens,
        contract_version="0.90.0",
    )
    _record_fixture_region_hashes(state, project)
    return missing, blocked, state


def _assert_partial_confirmed_retry(
    project: Path,
    state: object,
    state_file: Path,
    missing: object,
    blocked: object,
    capsys: pytest.CaptureFixture[str],
) -> None:
    StateManager(project).save(state)
    confirmed_state = ProjectStateManager(project).load_state()
    assert confirmed_state is not None
    assert record_contract_adoption(confirmed_state, project) is None
    assert confirmed_state.project.project_contract is None
    # The failing pre-floor witness stays in the actionable window: the
    # scalar does not advance past it until it is repaired.
    assert confirmed_state.project.contract_version == "0.90.0"
    adopted = confirmed_state.project.adopted_contract_steps or []
    assert project_step_version_key(missing) in adopted
    assert project_step_version_key(blocked) not in adopted
    assert blocked.id not in adopted
    first_output = capsys.readouterr().out
    assert "Recorded generated-project contract steps" in first_output
    assert blocked.id in first_output
    confirmed_bytes = state_file.read_bytes()
    assert record_contract_adoption(confirmed_state, project) is None
    retry_output = capsys.readouterr().out
    assert "still behind" in retry_output
    assert blocked.id in retry_output
    assert state_file.read_bytes() == confirmed_bytes


def _assert_partial_automatic_retry(
    project: Path,
    state: object,
    state_file: Path,
    missing: object,
    blocked: object,
) -> None:
    StateManager(project).save(state)
    automatic_state = ProjectStateManager(project).load_state()
    assert automatic_state is not None
    assert record_automatic_contract_adoption(automatic_state, project) is None
    assert automatic_state.project.project_contract is None
    assert automatic_state.project.contract_version == "0.90.0"
    adopted = automatic_state.project.adopted_contract_steps or []
    assert project_step_version_key(missing) in adopted
    assert project_step_version_key(blocked) not in adopted
    assert blocked.id not in adopted
    automatic_bytes = state_file.read_bytes()
    assert record_automatic_contract_adoption(automatic_state, project) is None
    assert state_file.read_bytes() == automatic_bytes


def test_recorder_keeps_unknown_floor_scalar_when_completion_is_partial(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A partial absent-floor ledger records proven steps without stamping a floor."""
    project = tmp_path / "example"
    project.mkdir()
    missing, blocked, state = _partial_absent_floor_setup(project)
    state_file = project / ".quickscale" / "state.yml"
    _assert_partial_confirmed_retry(
        project, state, state_file, missing, blocked, capsys
    )
    _assert_partial_automatic_retry(project, state, state_file, missing, blocked)


def test_partial_confirmation_keeps_failing_witness_actionable_until_repair(
    tmp_path: Path,
) -> None:
    """A partial confirmation cannot retire a still-failing pre-floor witness.

    Advancing the completion scalar would narrow the absent-marker
    enforcement window to the floor window and drop the failing witness
    unrepaired; the scalar stays until the witness passes, then advances.
    """
    project = tmp_path / "example"
    project.mkdir()
    _missing, blocked, state = _partial_absent_floor_setup(project)
    StateManager(project).save(state)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    with pytest.raises(click.ClickException, match=blocked.id):
        enforce_adoption_content(loaded, project)

    record_contract_adoption(loaded, project)
    assert loaded.project.contract_version == "0.90.0"
    with pytest.raises(click.ClickException, match=blocked.id):
        enforce_adoption_content(loaded, project)

    _write_declared_content_checks(project, package="example", modules=("orgs",))
    record_contract_adoption(loaded, project)
    assert loaded.project.contract_version == "0.91.0"
    enforce_adoption_content(loaded, project)


def test_confirmed_adoption_does_not_mint_module_vintage_on_partial_absent_floor(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Partial absent-floor completion records project steps without minting modules.

    Once the project marker is recorded, the next explicit confirmation
    mints the outstanding module independently even though the scalar
    still lags, and a further confirmation writes nothing.
    """
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(
        project, package="example", modules=("orgs", "billing")
    )
    missing = next(
        step
        for step in _DECLARATION.steps
        if step.step_class == "informational" and step.minimum == "0.91.0"
    )
    vintages = _module_vintages(("orgs", "billing"))
    billing_vintage_id = cast(str, vintages["billing"].id)
    billing_vintage_key = module_vintage_version_key("billing", vintages["billing"])
    base_tokens = [
        project_step_version_key(step)
        for step in _DECLARATION.steps
        if step.id != missing.id
    ] + [module_vintage_version_key("orgs", vintages["orgs"])]
    state = _state(
        None,
        modules=("orgs", "billing"),
        adopted_steps=base_tokens,
        contract_version="0.90.0",
    )
    StateManager(project).save(state)

    first = record_confirmed_adoption(project, operation="deploy")
    assert "Outstanding installed modules: billing" in capsys.readouterr().out
    assert first.report == "0.91.0"
    assert first.written_state_bytes is not None
    assert first.state is not None
    assert first.state.project.project_contract == "0.91.0"
    assert first.state.project.contract_version == "0.90.0"
    adopted = first.state.project.adopted_contract_steps or []
    assert project_step_version_key(missing) in adopted
    assert billing_vintage_key not in adopted
    assert billing_vintage_id not in adopted
    diagnostics = check_contract_vintage(
        first.state.project.project_contract,
        load_shipped_contract_manifests(("orgs", "billing")),
        project_steps=_DECLARATION.steps,
        adopted_steps=adopted,
        direct_upgrade_floor=_FLOOR,
    )
    assert [
        entry["module"]
        for entry in cast(list[dict[str, object]], diagnostics["modules_behind"])
    ] == ["billing"]
    state_file = project / ".quickscale" / "state.yml"
    # The project is now recorded, so this confirmation handles the
    # outstanding billing vintage independently of the lagging scalar.
    retry = record_confirmed_adoption(project, operation="deploy")
    assert "Outstanding installed modules:" not in capsys.readouterr().out
    assert retry.report == "0.91.0"
    assert retry.written_state_bytes is not None
    assert retry.state is not None
    assert billing_vintage_key in (retry.state.project.adopted_contract_steps or ())
    assert retry.state.project.contract_version == "0.91.0"
    assert retry.state.project.project_contract == "0.91.0"
    diagnostics = check_contract_vintage(
        retry.state.project.project_contract,
        load_shipped_contract_manifests(("orgs", "billing")),
        project_steps=_DECLARATION.steps,
        adopted_steps=retry.state.project.adopted_contract_steps,
        direct_upgrade_floor=_FLOOR,
    )
    assert diagnostics["modules_behind"] == []
    minted_bytes = state_file.read_bytes()

    repeat = record_confirmed_adoption(project, operation="deploy")
    assert repeat.report == "0.91.0"
    assert repeat.written_state_bytes is None
    assert repeat.state is not None
    assert state_file.read_bytes() == minted_bytes


def test_confirmed_adoption_scalar_alone_does_not_mint_module_vintage(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A recorded marker and covering scalar never mint without verification.

    Every project step except one failing manual step is recorded and the
    scalar already covers the declared vintage, yet confirmation refuses
    the billing credit, names the module with its recovery, and writes
    nothing.
    """
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("billing",))
    blocked = next(
        step
        for step in _DECLARATION.steps
        if step.minimum == "0.91.0"
        and step.step_class == "manual"
        and step.content_check is not None
        and not step.content_check.requires_modules
    )
    for content_target in blocked.content_check.targets:
        target = project / content_target.path.replace("{package}", "example")
        target.write_text("unproved content\n", encoding="utf-8")
    vintages = _module_vintages(("billing",))
    billing_vintage_key = module_vintage_version_key("billing", vintages["billing"])
    base_tokens = [
        project_step_version_key(step)
        for step in _DECLARATION.steps
        if step.id != blocked.id
    ]
    state = _state(
        "0.91.0",
        modules=("billing",),
        adopted_steps=base_tokens,
        contract_version="0.91.0",
    )
    StateManager(project).save(state)
    state_file = project / ".quickscale" / "state.yml"
    state_bytes = state_file.read_bytes()

    result = record_confirmed_adoption(project, operation="deploy")

    assert result.report == "0.91.0"
    assert result.written_state_bytes is None
    assert result.state is not None
    adopted = result.state.project.adopted_contract_steps or []
    assert billing_vintage_key not in adopted
    assert vintages["billing"].id not in adopted
    assert state_file.read_bytes() == state_bytes
    output = capsys.readouterr().out
    assert "Outstanding installed modules: billing" in output
    assert "Stripe webhook endpoint" in output
    assert "--confirm-contract-adoption" in output
    assert "nor the scalar on its own records an installed module" in output
    diagnostics = check_contract_vintage(
        result.state.project.project_contract,
        load_shipped_contract_manifests(("billing",)),
        project_steps=_DECLARATION.steps,
        adopted_steps=adopted,
        direct_upgrade_floor=_FLOOR,
    )
    assert [
        entry["module"]
        for entry in cast(list[dict[str, object]], diagnostics["modules_behind"])
    ] == ["billing"]


def test_confirmed_adoption_failing_recorded_witness_blocks_module_mint(
    tmp_path: Path,
) -> None:
    """A recorded host witness that no longer verifies refuses the module mint.

    The project marker is already recorded and every step is credited,
    but one recorded manual target no longer carries its declared
    change: confirmation refuses before writing the billing token or
    advancing the scalar. Restoring the target lets the next
    confirmation mint, and a repeat writes nothing.
    """
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("billing",))
    witness = next(
        step
        for step in _DECLARATION.steps
        if step.minimum == "0.91.0"
        and step.step_class == "manual"
        and step.content_check is not None
        and not step.content_check.requires_modules
        and all(
            not target.path.startswith("modules/")
            for target in step.content_check.targets
        )
    )
    originals: dict[Path, str] = {}
    for content_target in witness.content_check.targets:
        target = project / content_target.path.replace("{package}", "example")
        if target not in originals:
            originals[target] = target.read_text(encoding="utf-8")
            target.write_text("unproved content\n", encoding="utf-8")
    vintages = _module_vintages(("billing",))
    billing_vintage_key = module_vintage_version_key("billing", vintages["billing"])
    base_tokens = [project_step_version_key(step) for step in _DECLARATION.steps]
    state = _state(
        "0.91.0",
        modules=("billing",),
        adopted_steps=base_tokens,
        contract_version="0.90.0",
    )
    StateManager(project).save(state)
    state_file = project / ".quickscale" / "state.yml"
    state_bytes = state_file.read_bytes()

    with pytest.raises(click.ClickException, match=witness.id) as excinfo:
        record_confirmed_adoption(project, operation="deploy")
    refusal = str(excinfo.value)
    assert "Outstanding installed modules: billing" in refusal
    assert "Stripe webhook endpoint" in refusal
    assert state_file.read_bytes() == state_bytes
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    assert billing_vintage_key not in (loaded.project.adopted_contract_steps or ())
    assert loaded.project.contract_version == "0.90.0"

    for target, text in originals.items():
        target.write_text(text, encoding="utf-8")
    repaired = record_confirmed_adoption(project, operation="deploy")
    assert repaired.written_state_bytes is not None
    assert repaired.state is not None
    assert billing_vintage_key in (repaired.state.project.adopted_contract_steps or ())
    assert repaired.state.project.contract_version == "0.91.0"
    minted_bytes = state_file.read_bytes()

    repeat = record_confirmed_adoption(project, operation="deploy")
    assert repeat.written_state_bytes is None
    assert state_file.read_bytes() == minted_bytes


def _billing_recorded_project(tmp_path: Path) -> Path:
    """Seed a recorded 0.91.0 project with billing installed but uncredited."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("billing",))
    tokens = [project_step_version_key(step) for step in _DECLARATION.steps]
    state = _state(
        "0.91.0",
        modules=("billing",),
        adopted_steps=tokens,
        contract_version="0.90.0",
    )
    StateManager(project).save(state)
    return project


def _corrupt_step_target(project: Path, step_id: str) -> None:
    step = next(entry for entry in _DECLARATION.steps if entry.id == step_id)
    assert step.content_check is not None
    for content_target in step.content_check.targets:
        target = project / content_target.path.replace("{package}", "example")
        target.write_text("stale recorded witness\n", encoding="utf-8")


def test_confirmed_adoption_module_witness_refusal_names_module_recovery(
    tmp_path: Path,
) -> None:
    """A failing recorded module witness refuses with the module recovery named."""
    project = _billing_recorded_project(tmp_path)
    _corrupt_step_target(project, "billing-webhook-provider-failure-classification")
    state_file = project / ".quickscale" / "state.yml"
    state_bytes = state_file.read_bytes()

    with pytest.raises(
        click.ClickException,
        match="billing-webhook-provider-failure-classification",
    ) as excinfo:
        record_confirmed_adoption(project, operation="deploy")

    refusal = str(excinfo.value)
    assert "Outstanding installed modules: billing" in refusal
    assert "Stripe webhook endpoint" in refusal
    assert state_file.read_bytes() == state_bytes


def test_confirming_admission_refusal_names_module_recovery(tmp_path: Path) -> None:
    """Deploy admission refuses a stale module witness naming the module recovery."""
    project = _billing_recorded_project(tmp_path)
    _corrupt_step_target(project, "billing-webhook-provider-failure-classification")
    state = ProjectStateManager(project).load_state()
    assert state is not None

    with pytest.raises(
        click.ClickException,
        match="billing-webhook-provider-failure-classification",
    ) as excinfo:
        enforce_contract_vintage(
            state,
            load_shipped_contract_manifests(("billing",)),
            operation="deploy",
            acknowledged=False,
            confirming=True,
            project_path=project,
        )

    refusal = str(excinfo.value)
    assert "Outstanding installed modules: billing" in refusal
    assert "Stripe webhook endpoint" in refusal


def test_post_write_gate_refuses_stale_recorded_witness_before_suffix(
    tmp_path: Path,
) -> None:
    """The pre-suffix apply gate refuses the witness the recorder would refuse."""
    from quickscale_cli.commands import _context

    project = _billing_recorded_project(tmp_path)
    witness = next(
        step
        for step in _DECLARATION.steps
        if step.minimum == "0.91.0"
        and step.step_class == "manual"
        and step.content_check is not None
        and not step.content_check.requires_modules
        and all(
            not target.path.startswith("modules/")
            for target in step.content_check.targets
        )
    )
    _corrupt_step_target(project, witness.id)
    ctx = SimpleNamespace(output_path=project, confirm_contract_adoption=True)

    with pytest.raises(click.ClickException, match=witness.id) as excinfo:
        _context._enforce_post_write_adoption(ctx)

    refusal = str(excinfo.value)
    assert "Outstanding installed modules: billing" in refusal
    assert "Stripe webhook endpoint" in refusal


def test_confirmed_adoption_lockstep_refusal_names_module_recovery(
    tmp_path: Path,
) -> None:
    """A broken recorded lockstep proof refuses naming the pending module."""
    project = _billing_recorded_project(tmp_path)
    pyproject = project / "pyproject.toml"
    lines = pyproject.read_text(encoding="utf-8").splitlines()
    pyproject.write_text(
        "\n".join(
            'quickscale-ui = ">=0.90.0,<0.91.0"'
            if line.startswith("quickscale-ui")
            else line
            for line in lines
        )
        + "\n",
        encoding="utf-8",
    )
    state_file = project / ".quickscale" / "state.yml"
    state_bytes = state_file.read_bytes()

    with pytest.raises(
        click.ClickException, match="ui-kit-lockstep-adoption"
    ) as excinfo:
        record_confirmed_adoption(project, operation="deploy")

    refusal = str(excinfo.value)
    assert "Outstanding installed modules: billing" in refusal
    assert "Stripe webhook endpoint" in refusal
    assert state_file.read_bytes() == state_bytes


def _host_witness_step(exclude: str = "") -> ProjectContractStep:
    return next(
        step
        for step in _DECLARATION.steps
        if step.minimum == "0.91.0"
        and step.step_class == "manual"
        and step.content_check is not None
        and not step.content_check.requires_modules
        and step.id != exclude
        and all(
            not target.path.startswith("modules/")
            for target in step.content_check.targets
        )
    )


def test_post_write_gate_partial_confirmation_proceeds_without_mint(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A confirmation that cannot complete keeps its partial path at the gate.

    One unrecorded manual step still fails, so the recorder would leave
    billing outstanding and proceed; the pre-suffix gate must not abort
    on the stale recorded witness in that posture.
    """
    from quickscale_cli.commands import _context

    project = _billing_recorded_project(tmp_path)
    recorded_witness = _host_witness_step()
    _corrupt_step_target(project, recorded_witness.id)
    unrecorded = _host_witness_step(exclude=recorded_witness.id)
    _corrupt_step_target(project, unrecorded.id)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    loaded.project.adopted_contract_steps = [
        token
        for token in (loaded.project.adopted_contract_steps or ())
        if token != project_step_version_key(unrecorded)
    ]
    StateManager(project).save(loaded)
    state_file = project / ".quickscale" / "state.yml"
    state_bytes = state_file.read_bytes()
    ctx = SimpleNamespace(output_path=project, confirm_contract_adoption=True)

    _context._enforce_post_write_adoption(ctx)

    result = record_confirmed_adoption(project, operation="deploy")
    output = capsys.readouterr().out
    assert "Outstanding installed modules: billing" in output
    assert result.state is not None
    billing_key = module_vintage_version_key(
        "billing", _module_vintages(("billing",))["billing"]
    )
    assert billing_key not in (result.state.project.adopted_contract_steps or ())
    assert state_file.read_bytes() == state_bytes


def test_post_write_gate_plain_run_ignores_module_mint_witness_check(
    tmp_path: Path,
) -> None:
    """A plain run cannot mint, so the mint witness check stays off."""
    from quickscale_cli.commands import _context

    project = _billing_recorded_project(tmp_path)
    witness = _host_witness_step()
    _corrupt_step_target(project, witness.id)

    _context._enforce_post_write_adoption(SimpleNamespace(output_path=project))


def _break_ui_pin(project: Path) -> None:
    pyproject = project / "pyproject.toml"
    lines = pyproject.read_text(encoding="utf-8").splitlines()
    pyproject.write_text(
        "\n".join(
            'quickscale-ui = ">=0.90.0,<0.91.0"'
            if line.startswith("quickscale-ui")
            else line
            for line in lines
        )
        + "\n",
        encoding="utf-8",
    )


def test_locked_apply_admission_lockstep_refusal_names_module_recovery(
    tmp_path: Path,
) -> None:
    """Locked apply admission names the pending module on its lockstep refusal."""
    from quickscale_cli.commands._context_contract import (
        _refuse_unrepaired_recorded_evidence,
    )

    project = _billing_recorded_project(tmp_path)
    _break_ui_pin(project)
    state = ProjectStateManager(project).load_state()
    assert state is not None

    with pytest.raises(
        click.ClickException, match="ui-kit-lockstep-adoption"
    ) as excinfo:
        _refuse_unrepaired_recorded_evidence(
            state,
            project,
            configured_modules=("billing",),
            install_pending=False,
            discard_recovery=False,
            acknowledged=False,
            confirming=True,
            dep_sync_pending=False,
            resume_from_start=True,
        )

    refusal = str(excinfo.value)
    assert "Outstanding installed modules: billing" in refusal
    assert "Stripe webhook endpoint" in refusal


def test_lock_repair_package_refusal_names_module_recovery_on_confirmation(
    tmp_path: Path,
) -> None:
    """The approved-lock-repair refusal names the pending module when confirming."""
    from quickscale_cli.commands.deployment_commands import (
        _verify_package_proof_after_lock_repair,
    )

    project = _billing_recorded_project(tmp_path)
    _break_ui_pin(project)
    state = ProjectStateManager(project).load_state()
    assert state is not None

    with pytest.raises(click.ClickException) as excinfo:
        _verify_package_proof_after_lock_repair(
            state, project, acknowledged=False, confirming=True
        )

    refusal = str(excinfo.value)
    assert "Outstanding installed modules: billing" in refusal
    assert "Stripe webhook endpoint" in refusal


def test_adoption_only_refusal_leaves_state_byte_identical(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refusing adoption-only confirmation publishes no wiring hashes."""
    from quickscale_cli.commands import _context

    project = _billing_recorded_project(tmp_path)
    witness = _host_witness_step()
    _corrupt_step_target(project, witness.id)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    ctx = SimpleNamespace(
        output_path=project,
        existing_state=loaded,
        confirm_contract_adoption=True,
        acknowledge_contract_vintage=False,
    )
    monkeypatch.setattr(
        _context,
        "_regenerate_managed_wiring_for_apply",
        lambda *_args, **_kwargs: True,
    )
    state_file = project / ".quickscale" / "state.yml"
    state_bytes = state_file.read_bytes()

    with pytest.raises(click.ClickException, match=witness.id) as excinfo:
        _context._regenerate_and_record_adoption(ctx, automatic=False)

    assert "Stripe webhook endpoint" in str(excinfo.value)
    assert state_file.read_bytes() == state_bytes


def test_update_finalize_gate_routes_mint_refusal_through_journal_recovery(
    tmp_path: Path,
) -> None:
    """A confirming update's mint refusal carries journal-aware recovery."""
    from quickscale_cli.commands._module_update_finalize import (
        _enforce_finalize_adoption_gate,
    )

    project = _billing_recorded_project(tmp_path)
    witness = _host_witness_step()
    _corrupt_step_target(project, witness.id)
    state = ProjectStateManager(project).load_state()
    assert state is not None

    # A plain update never mints, so the gate admits it unchanged.
    _enforce_finalize_adoption_gate(project, state, confirm_contract_adoption=False)

    with pytest.raises(click.ClickException, match=witness.id) as excinfo:
        _enforce_finalize_adoption_gate(project, state, confirm_contract_adoption=True)

    refusal = str(excinfo.value)
    assert "Outstanding installed modules: billing" in refusal
    assert "Stripe webhook endpoint" in refusal
    assert "reconcile manually" in refusal


def test_deferred_provenance_repair_publishes_only_after_mint_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refusing confirmation publishes neither provenance nor hashes."""
    from quickscale_cli.commands import _context

    project = _billing_recorded_project(tmp_path)
    witness = _host_witness_step()
    originals: dict[Path, str] = {}
    for content_target in witness.content_check.targets:  # type: ignore[union-attr]
        target = project / content_target.path.replace("{package}", "example")
        if target not in originals:
            originals[target] = target.read_text(encoding="utf-8")
            target.write_text("stale recorded witness\n", encoding="utf-8")
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    loaded.modules["billing"].commit_sha = None
    StateManager(project).save(loaded)
    state_file = project / ".quickscale" / "state.yml"
    state_bytes = state_file.read_bytes()
    monkeypatch.setattr(
        _context._module_provenance,
        "find_local_module_ref",
        lambda *_args, **_kwargs: ("b" * 40, ""),
    )
    monkeypatch.setattr(
        _context._loader,
        "get_manifest_for_module",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        _context._config,
        "_verify_desired_config_unchanged",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        _context,
        "_regenerate_managed_wiring_for_apply",
        lambda *_args, **_kwargs: True,
    )
    ctx = SimpleNamespace(
        output_path=project,
        existing_state=loaded,
        delta=SimpleNamespace(has_changes=False),
        confirm_contract_adoption=True,
        acknowledge_contract_vintage=False,
    )

    _context._attempt_provenance_repair_if_needed(ctx, defer_save=True)
    assert loaded.modules["billing"].commit_sha == "b" * 40
    assert state_file.read_bytes() == state_bytes

    with pytest.raises(click.ClickException, match=witness.id):
        _context._regenerate_and_record_adoption(ctx, automatic=False)
    assert state_file.read_bytes() == state_bytes

    for target, text in originals.items():
        target.write_text(text, encoding="utf-8")
    _context._regenerate_and_record_adoption(ctx, automatic=False)
    saved = ProjectStateManager(project).load_state()
    assert saved is not None
    assert saved.modules["billing"].commit_sha == "b" * 40
    assert saved.modules["billing"].version == loaded.modules["billing"].version


def test_covering_completion_scalar_retires_actionable_pre_floor_gap(
    tmp_path: Path,
) -> None:
    """A covering scalar retires actionable pre-floor gaps but keeps diagnostics."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    missing = next(
        step
        for step in _DECLARATION.steps
        if step.step_class == "informational"
        and parse_version_tuple(step.minimum) < parse_version_tuple(_FLOOR)
    )
    vintages = _module_vintages(("orgs",))
    base_tokens = [
        project_step_version_key(step)
        for step in _DECLARATION.steps
        if step.id != missing.id
    ] + [module_vintage_version_key("orgs", vintages["orgs"])]
    state = _state(
        None,
        modules=("orgs",),
        adopted_steps=base_tokens,
        contract_version="0.91.0",
    )
    diagnostic = check_contract_vintage(
        None,
        load_shipped_contract_manifests(("orgs",)),
        project_steps=_DECLARATION.steps,
        adopted_steps=base_tokens,
        direct_upgrade_floor=_FLOOR,
    )
    behind = cast(list[dict[str, object]], diagnostic["project_steps_behind"])
    assert [entry["id"] for entry in behind] == [missing.id]
    assert missing.id not in pending_automatic_step_ids(state, project)
    enforce_contract_vintage(
        state,
        load_shipped_contract_manifests(("orgs",)),
        operation="'quickscale deploy railway'",
        acknowledged=False,
        project_steps=_DECLARATION.steps,
        direct_upgrade_floor=_FLOOR,
    )
    StateManager(project).save(state)
    state_file = project / ".quickscale" / "state.yml"
    state_bytes = state_file.read_bytes()
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    assert record_contract_adoption(loaded, project) == "0.91.0"
    assert loaded.project.project_contract is None
    assert state_file.read_bytes() == state_bytes

    automatic = ProjectStateManager(project).load_state()
    assert automatic is not None
    assert record_automatic_contract_adoption(automatic, project) == "0.91.0"
    assert automatic.project.project_contract is None
    assert state_file.read_bytes() == state_bytes


def _full_absent_floor_setup(project: Path):
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    missing = next(
        step
        for step in _DECLARATION.steps
        if step.step_class == "informational" and step.minimum == "0.91.0"
    )
    vintages = _module_vintages(("orgs",))
    base_tokens = [
        project_step_version_key(step)
        for step in _DECLARATION.steps
        if step.id != missing.id
    ] + [module_vintage_version_key("orgs", vintages["orgs"])]
    state = _state(
        None,
        modules=("orgs",),
        adopted_steps=base_tokens,
        contract_version="0.90.0",
    )
    _record_fixture_region_hashes(state, project)
    return missing, base_tokens, state


def _assert_full_absent_confirmed(
    project: Path,
    state: object,
    missing: object,
    base_tokens: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_file = project / ".quickscale" / "state.yml"
    StateManager(project).save(state)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    assert record_contract_adoption(loaded, project) == "0.91.0"
    assert loaded.project.project_contract == "0.91.0"
    assert loaded.project.contract_version == "0.91.0"
    assert loaded.project.adopted_contract_steps == [
        *base_tokens,
        project_step_version_key(missing),
    ]
    assert missing.id in capsys.readouterr().out
    state_bytes = state_file.read_bytes()
    retry = ProjectStateManager(project).load_state()
    assert retry is not None
    assert record_contract_adoption(retry, project) == "0.91.0"
    assert "already recorded as 0.91.0" in capsys.readouterr().out
    assert state_file.read_bytes() == state_bytes


def _assert_full_absent_automatic(
    project: Path,
    state: object,
    missing: object,
    base_tokens: list[str],
) -> None:
    state_file = project / ".quickscale" / "state.yml"
    StateManager(project).save(state)
    automatic = ProjectStateManager(project).load_state()
    assert automatic is not None
    assert record_automatic_contract_adoption(automatic, project) == "0.91.0"
    assert automatic.project.project_contract == "0.91.0"
    assert automatic.project.contract_version == "0.91.0"
    assert automatic.project.adopted_contract_steps == [
        *base_tokens,
        project_step_version_key(missing),
    ]
    automatic_bytes = state_file.read_bytes()
    retry_auto = ProjectStateManager(project).load_state()
    assert retry_auto is not None
    assert record_automatic_contract_adoption(retry_auto, project) == "0.91.0"
    assert state_file.read_bytes() == automatic_bytes


def test_recorder_persists_project_contract_on_full_absent_floor_completion(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A full absent-floor ledger retry reports the persisted project_contract."""
    project = tmp_path / "example"
    project.mkdir()
    missing, base_tokens, state = _full_absent_floor_setup(project)
    _assert_full_absent_confirmed(project, state, missing, base_tokens, capsys)
    _assert_full_absent_automatic(project, state, missing, base_tokens)


def test_recorder_records_required_pre_floor_informational_gap(
    tmp_path: Path,
) -> None:
    """The recorder records a required unknown-floor informational gap."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=())
    missing = next(
        step
        for step in _DECLARATION.steps
        if step.step_class == "informational"
        and parse_version_tuple(step.minimum) < parse_version_tuple(_FLOOR)
    )
    base_tokens = [
        project_step_version_key(step)
        for step in _DECLARATION.steps
        if step.id != missing.id
    ]
    state = _state(
        None,
        modules=(),
        adopted_steps=base_tokens,
        contract_version="0.90.0",
    )
    assert missing.id in pending_automatic_step_ids(state, project)
    StateManager(project).save(state)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    assert record_contract_adoption(loaded, project) == "0.91.0"
    assert loaded.project.project_contract == "0.91.0"
    assert loaded.project.contract_version == "0.91.0"
    assert loaded.project.adopted_contract_steps == [
        *base_tokens,
        project_step_version_key(missing),
    ]

    StateManager(project).save(state)
    automatic = ProjectStateManager(project).load_state()
    assert automatic is not None
    assert record_automatic_contract_adoption(automatic, project) == "0.91.0"
    assert automatic.project.project_contract == "0.91.0"
    assert automatic.project.contract_version == "0.91.0"
    assert automatic.project.adopted_contract_steps == [
        *base_tokens,
        project_step_version_key(missing),
    ]


def test_recorder_writes_version_key_for_a_new_module_vintage(
    tmp_path: Path,
) -> None:
    """C2 records a new module vintage as its release-keyed token."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    active = _active(_FLOOR, installed_modules=("orgs",))
    project_keys = [project_step_version_key(step) for step in active]
    orgs_vintage_key = module_vintage_version_key(
        "orgs", _module_vintages(("orgs",))["orgs"]
    )
    state = _state(
        "0.91.0",
        modules=("orgs",),
        adopted_steps=project_keys,
        contract_version="0.91.0",
    )
    StateManager(project).save(state)

    assert record_contract_adoption(state, project) == "0.91.0"
    assert state.project.adopted_contract_steps == [
        *project_keys,
        orgs_vintage_key,
    ]
