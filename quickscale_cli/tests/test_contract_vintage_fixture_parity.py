"""Fixture parity controls for contract-vintage legacy and keyed readers.

The migrated-shape and acceptance-probe fixtures run at recorded 0.89.0 and
0.90.0 baselines.  Each project's legacy adopted ledger is compared with the
same ledger rewritten to release-keyed version keys for ordered status and
enforcement output, repeat-status identity, and unchanged state bytes.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterable
from pathlib import Path
from typing import cast

import click
import pytest
from click.testing import CliRunner

from commands.test_post_release_migrated_shapes_update import (
    _BLOG_SHAPE,
    _LISTINGS_SHAPE,
    _adopted_baseline_steps,
    _write_migrated_fixture,
    _write_split_remote,
)
from quickscale_cli.commands import status_command
from quickscale_cli.commands._contract_vintage_tokens import (
    module_vintage_version_key,
    project_step_version_key,
)
from quickscale_cli.commands.contract_vintage import (
    active_contract_steps,
    enforce_contract_vintage,
    load_shipped_contract_manifests,
)
from quickscale_core.contracts._adoption_applicability import (
    _is_well_formed_sealed_step,
)
from quickscale_core.manifest import load_project_contract_vintage
from quickscale_core.schema.state_schema import StateManager

from test_contract_adoption_acceptance_probe import (
    _MODULES as _ACCEPTANCE_MODULES,
    _write_existing_project,
)

_DECLARATION = load_project_contract_vintage()
_FLOOR = _DECLARATION.direct_upgrade_floor


def _release_keyed_tokens(legacy_tokens: Iterable[str]) -> list[str]:
    steps_by_id = {step.id: step for step in _DECLARATION.steps}
    vintages_by_id = {
        vintage.id: vintage for vintage in _DECLARATION.module_vintages if vintage.id
    }
    mapped: list[str] = []
    for token in legacy_tokens:
        if token in steps_by_id:
            mapped.append(project_step_version_key(steps_by_id[token]))
        elif token in vintages_by_id:
            vintage = vintages_by_id[token]
            mapped.append(
                vintage.version_key
                or module_vintage_version_key(vintage.module or "", vintage)
            )
        else:
            raise AssertionError(f"unmapped adopted token {token!r}")
    return mapped


def _write_and_status_twice(
    project: Path,
    state: object,
    state_file: Path,
) -> str:
    StateManager(project).save(state)
    state_bytes = state_file.read_bytes()
    first = CliRunner().invoke(status_command.status, ["--json"])
    second = CliRunner().invoke(status_command.status, ["--json"])
    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output
    assert first.output == second.output
    assert state_file.read_bytes() == state_bytes
    return first.output


def _assert_status_behind(
    diagnostics: dict[str, object],
    baseline: str,
    legacy_tokens: list[str],
    installed_modules: Iterable[str] = (),
) -> None:
    active = active_contract_steps(_DECLARATION.steps, baseline, _FLOOR)
    installed = set(installed_modules)
    # A sealed step whose module the shape does not install is
    # inapplicable: it is neither behind nor counted for the shape.
    applicable = [
        step
        for step in active
        if not (
            _is_well_formed_sealed_step(step)
            and step.content_check is not None
            and step.content_check.requires_modules[0] not in installed
        )
    ]
    step_ids = {step.id for step in _DECLARATION.steps}
    behind = cast(list[dict[str, object]], diagnostics["project_steps_behind"])
    recorded_ids = {token for token in legacy_tokens if token in step_ids}
    expected = [
        (step.id, step.step_class, step.minimum)
        for step in applicable
        if step.id not in recorded_ids
    ]
    assert [
        (entry["id"], entry["class"], entry["minimum"]) for entry in behind
    ] == expected
    assert diagnostics["project_step_count"] == len(active)
    assert diagnostics["project_steps_behind_count"] == len(expected)
    assert diagnostics["module_count"] == 1
    assert diagnostics["modules_behind"] == []


def _enforcement_refusal(state: object, capsys: pytest.CaptureFixture[str]) -> str:
    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            state,
            load_shipped_contract_manifests(tuple(state.modules)),
            operation="'quickscale apply'",
            acknowledged=False,
            project_steps=_DECLARATION.steps,
            direct_upgrade_floor=_FLOOR,
        )
    return capsys.readouterr().err


def _assert_fixture_reader_parity(
    project: Path,
    baseline: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Compare ordered legacy-reader expectations for legacy and keyed states."""
    state_file = project / ".quickscale" / "state.yml"
    legacy_state = StateManager(project).load()
    assert legacy_state is not None
    legacy_tokens = list(legacy_state.project.adopted_contract_steps or ())
    vintage_ids = {vintage.id for vintage in _DECLARATION.module_vintages if vintage.id}
    assert vintage_ids & set(legacy_tokens)
    keyed_state = copy.deepcopy(legacy_state)
    keyed_tokens = _release_keyed_tokens(legacy_tokens)
    keyed_state.project.adopted_contract_steps = keyed_tokens
    monkeypatch.chdir(project)

    outputs: list[str] = []
    diagnostics_seen: list[dict[str, object]] = []
    for state in (legacy_state, keyed_state):
        output = _write_and_status_twice(project, state, state_file)
        outputs.append(output)
        diagnostics = cast(
            dict[str, object],
            json.loads(output)["drift"]["contract_vintage"],
        )
        diagnostics_seen.append(diagnostics)
        _assert_status_behind(
            diagnostics, baseline, legacy_tokens, tuple(legacy_state.modules)
        )
    assert outputs[0] == outputs[1]
    assert diagnostics_seen[0] == diagnostics_seen[1]

    enforce_outputs = [
        _enforcement_refusal(state, capsys) for state in (legacy_state, keyed_state)
    ]
    assert enforce_outputs[0] == enforce_outputs[1]


@pytest.mark.parametrize("baseline", ["0.89.0", "0.90.0"])
@pytest.mark.parametrize(
    "shape,package,modules",
    [
        ("listings", "bapapp", _LISTINGS_SHAPE),
        ("blog", "expertoapp", _BLOG_SHAPE),
    ],
    ids=["listings-shape", "blog-shape"],
)
def test_migrated_shape_reader_parity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    baseline: str,
    shape: str,
    package: str,
    modules: tuple[str, ...],
) -> None:
    """Both migrated shapes match legacy expectations at 0.89 and 0.90 baselines."""
    remote, initials, _targets = _write_split_remote(
        tmp_path, modules, baseline_version=baseline
    )
    project, _sentinels = _write_migrated_fixture(
        tmp_path,
        shape=shape,
        package=package,
        modules=modules,
        remote=remote,
        initials=initials,
        baseline_version=baseline,
    )

    _assert_fixture_reader_parity(project, baseline, monkeypatch, capsys)


@pytest.mark.parametrize("baseline", ["0.89.0", "0.90.0"])
def test_acceptance_probe_fixture_reader_parity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    baseline: str,
) -> None:
    """The pre-floor acceptance fixture matches at both recorded baselines."""
    adopted = _adopted_baseline_steps(
        baseline_version=baseline, modules=_ACCEPTANCE_MODULES
    )
    project = _write_existing_project(
        tmp_path,
        core_pin=f">={baseline},<0.91.0",
        adopted_steps=tuple(adopted),
        project_contract=baseline,
    )

    _assert_fixture_reader_parity(project, baseline, monkeypatch, capsys)
