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
from quickscale_core.manifest import parse_version_tuple
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.schema.state_schema import StateManager

from test_contract_vintage_dual_read import (
    _DECLARATION,
    _FLOOR,
    _active,
    _module_vintages,
    _state,
)
from test_contract_vintage_enforcement import _write_declared_content_checks


def test_recorder_treats_release_keyed_state_as_already_recorded(
    tmp_path: Path,
) -> None:
    """A synthetic version-keyed state retries byte-identically with no write."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    active = _active(_FLOOR)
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
    active = _active(_FLOOR)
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
    active = _active(_FLOOR)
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
    active = _active(_FLOOR)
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
) -> None:
    """Partial absent-floor completion records project steps without minting modules."""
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
    state_bytes = state_file.read_bytes()
    retry = record_confirmed_adoption(project, operation="deploy")
    assert retry.report == "0.91.0"
    assert retry.written_state_bytes is None
    assert retry.state is not None
    assert billing_vintage_key not in (retry.state.project.adopted_contract_steps or ())
    assert billing_vintage_id not in (retry.state.project.adopted_contract_steps or ())
    assert state_file.read_bytes() == state_bytes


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
    active = _active(_FLOOR)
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
