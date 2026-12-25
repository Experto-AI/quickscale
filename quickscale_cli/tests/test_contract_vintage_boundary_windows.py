"""Boundary-window controls for contract-step enforcement.

An absent ``project_contract`` whose stored ``contract_version`` covers the
declared vintage uses the direct-upgrade-floor window at apply's post-write
check and deploy's witness admission.  Retired pre-floor manual witnesses
therefore never refuse either boundary, while read-only diagnostics keep the
all-steps window and a non-covering scalar keeps the all-steps fallback.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import cast

import click
import pytest

from quickscale_cli.commands._contract_vintage_support import (
    declared_check_target_paths,
)
from quickscale_cli.commands._contract_vintage_tokens import project_step_version_key
from quickscale_cli.commands.contract_vintage import (
    check_contract_vintage,
    enforce_adoption_content,
    load_shipped_contract_manifests,
)
from quickscale_cli.commands.deployment_commands import _admit_project_snapshot
from quickscale_core.manifest import ProjectContractStep
from quickscale_core.schema.state_schema import StateManager

from test_contract_vintage_dual_read import (
    _DECLARATION,
    _FLOOR,
    _active,
    _state,
)
from test_contract_vintage_enforcement import _write_declared_content_checks


def _retired_manual_step() -> ProjectContractStep:
    """Return a pre-floor manual step whose targets no active step names."""
    active = _active(_FLOOR)
    active_ids = {step.id for step in active}
    active_paths = {
        target.path.replace("{package}", "example")
        for step in active
        if step.content_check is not None
        for target in step.content_check.targets
    }
    for step in _DECLARATION.steps:
        if step.id in active_ids or step.step_class != "manual":
            continue
        check = step.content_check
        if check is None or check.requires_modules:
            continue
        paths = [
            target.path.replace("{package}", "example") for target in check.targets
        ]
        if (
            paths
            and all(not path.startswith("modules/") for path in paths)
            and set(paths).isdisjoint(active_paths)
            and all(target.sha256 is None for target in check.targets)
        ):
            return step
    raise AssertionError("no retired manual witness with an unused target")


def _active_manual_step() -> ProjectContractStep:
    """Return an active manual step with one writable content witness."""
    for step in _active(_FLOOR):
        check = step.content_check
        if step.step_class != "manual" or check is None or check.requires_modules:
            continue
        targets = check.targets
        if len(targets) != 1:
            continue
        target = targets[0]
        if (
            target.sha256 is None
            and target.contains is not None
            and not target.path.startswith("modules/")
        ):
            return step
    raise AssertionError("no active manual witness with one content target")


def _overwrite_witness(project: Path, step: ProjectContractStep, text: str) -> None:
    check = step.content_check
    assert check is not None
    for target in check.targets:
        path = project / target.path.replace("{package}", "example")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _active_tokens_except(step: ProjectContractStep) -> list[str]:
    return [
        project_step_version_key(active)
        for active in _active(_FLOOR)
        if active.id != step.id
    ]


def test_apply_post_write_check_uses_covering_scalar_floor_window(
    tmp_path: Path,
) -> None:
    """A retired manual witness never refuses apply under a covering scalar."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=())
    retired = _retired_manual_step()
    active = _active_manual_step()
    _overwrite_witness(project, retired, "unproved retired witness\n")
    tokens = _active_tokens_except(active)
    covering = _state(None, adopted_steps=tokens, contract_version="0.91.0")

    diagnostics = check_contract_vintage(
        None,
        load_shipped_contract_manifests(()),
        project_steps=_DECLARATION.steps,
        adopted_steps=tokens,
        direct_upgrade_floor=_FLOOR,
    )
    behind = cast(list[dict[str, object]], diagnostics["project_steps_behind"])
    assert retired.id in {entry["id"] for entry in behind}

    enforce_adoption_content(covering, project)

    partial = _state(None, adopted_steps=tokens, contract_version="0.90.0")
    with pytest.raises(click.ClickException) as error:
        enforce_adoption_content(partial, project)
    assert retired.id in str(error.value)

    _overwrite_witness(project, active, "unproved active witness\n")
    with pytest.raises(click.ClickException) as error:
        enforce_adoption_content(covering, project)
    message = str(error.value)
    assert active.id in message
    assert retired.id not in message


def test_deploy_witness_admission_uses_covering_scalar_floor_window(
    tmp_path: Path,
) -> None:
    """A retired-only witness path never refuses deploy under a covering scalar."""
    project = tmp_path / "example"
    project.mkdir()
    covering = _state(None, contract_version="0.91.0")
    StateManager(project).save(covering)
    retired_only = sorted(
        set(declared_check_target_paths("example", "0.89.0"))
        - set(declared_check_target_paths("example", _FLOOR))
    )
    assert retired_only
    (project / retired_only[0]).mkdir(parents=True)

    _admit_project_snapshot(project)

    covering_paths = set(declared_check_target_paths("example", None, state=covering))
    assert retired_only[0] not in covering_paths
    assert "templates/base.html" in covering_paths
    partial = _state(None, contract_version="0.90.0")
    assert retired_only[0] in declared_check_target_paths(
        "example", None, state=partial
    )
    active_dir = project / "templates" / "base.html"
    active_dir.mkdir(parents=True)
    with pytest.raises(click.ClickException):
        _admit_project_snapshot(project)


def test_non_string_project_contract_normalizes_like_an_absent_scalar() -> None:
    """A malformed scalar value follows the unknown-contract floor window."""
    malformed = SimpleNamespace(
        project=SimpleNamespace(project_contract=0.90, contract_version="0.91.0")
    )
    assert declared_check_target_paths(
        "example", None, state=malformed
    ) == declared_check_target_paths("example", _FLOOR)
