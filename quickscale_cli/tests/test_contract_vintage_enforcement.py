"""Regression coverage for enforced generated-file contract vintages."""

from __future__ import annotations
import quickscale_cli.commands._deploy_steps as _deploy_steps
import quickscale_cli.commands._deploy_service_config as _deploy_service_config
import quickscale_cli.commands._module_shared as _module_shared
import quickscale_core.project_state_manager as _project_state_manager
import quickscale_cli.commands._module_embed as _module_embed
import quickscale_cli.commands._module_update as _module_update
import quickscale_cli.commands._module_update_flow as _module_update_flow
import quickscale_cli.commands._module_update_guard as _module_update_guard
import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._module_update_journal as _module_update_journal
from quickscale_cli.commands._module_update_journal import _ModuleUpdateTarget
import quickscale_core.advisory_lock as _advisory_lock
import quickscale_cli.commands._state as _state_2
import quickscale_cli.commands._context as _context
import quickscale_cli.commands._context_contract as _context_contract
import quickscale_cli.commands._context_provenance as _context_provenance
import quickscale_cli.commands._split_refs as _split_refs
import quickscale_cli.commands._steps as _steps
import quickscale_cli.commands._generation as _generation
import quickscale_cli.commands.contract_vintage as _contract_vintage
import quickscale_cli.commands.apply_support as _apply_support
import quickscale_cli.commands._sealed_proof_provider as _sealed_proof_provider_module
from quickscale_cli.commands._module_update_target import _SealedDeliveryProof
from quickscale_core.contracts._adoption_applicability import (
    _is_well_formed_sealed_step,
)

import json
import os
import re
import stat
import subprocess
import tomllib
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import click
from click.testing import CliRunner
import pytest
import yaml

from quickscale_cli.commands import (
    apply_command,
    deployment_commands,
    status_command,
)
from quickscale_cli.commands.contract_vintage import (
    active_contract_steps,
    check_contract_vintage,
    declared_adoption_step_ids,
    enforce_contract_vintage,
    enforce_shipped_contract_vintage,
    record_contract_adoption,
)
from quickscale_cli.commands._contract_vintage_tokens import (
    module_vintage_version_key,
    project_step_version_key,
)
from quickscale_core.contracts.adoption_checks import (
    CHECK_FAILED,
    CHECK_NOT_APPLICABLE,
    CHECK_PASSED,
    check_contract_content,
)
from quickscale_core.contracts.adoption_verification import (
    step_applies_to_installed_modules,
)
from quickscale_core.manifest import (
    MECHANICAL_CONTRACT_STEP_CLASSES,
    ContentCheckTarget,
    ContractContentCheck,
    ContractVintage,
    ModuleManifest,
    ProjectContractStep,
    parse_version_tuple,
)
from quickscale_core.manifest.loader import (
    load_manifest_from_path,
    load_project_contract_vintage,
)
from quickscale_core.project_state import (
    ModuleConfig,
    ModuleInfo,
    ProjectStateManager,
    compute_file_hashes,
)
from quickscale_core.schema.state_schema import (
    ModuleState,
    ProjectState,
    QuickScaleState,
    StateManager,
)
from quickscale_core.generator.kit_styles import (
    KIT_STYLES_RELATIVE_PATH,
    parse_kit_styles_stamp,
    render_kit_styles,
)
from quickscale_core.version import __version__ as _CORE_VERSION
import quickscale_cli.commands.check_command as _check_command


_DECLARED_STEP_IDS = tuple(step.id for step in load_project_contract_vintage().steps)
# Well-formed sealed-module steps record only through a proved sealed
# installation; fixture baselines that stamp every step must leave them
# out (absent modules are inapplicable and fresh snapshots withhold them).
_SEALED_STEP_IDS = frozenset(
    step.id
    for step in load_project_contract_vintage().steps
    if _is_well_formed_sealed_step(step)
)
# Steps active at the 0.90.0 direct-upgrade floor: pre-floor and superseded
# steps retire as predicates and completion never mints their ids
# (previously recorded ids are retained through the adopted-before union).
_ACTIVE_STEP_IDS = tuple(
    step.id
    for step in active_contract_steps(
        load_project_contract_vintage().steps, "0.90.0", "0.90.0"
    )
    if step_applies_to_installed_modules(step, ())
)


def test_active_steps_resolve_version_keyed_supersedes() -> None:
    """A version-keyed supersedes retires its target like the loader resolves it."""
    old = ProjectContractStep(
        id="old-step",
        minimum="0.90.0",
        title="Old",
        step_class="manual",
        version_key="0.90.0/old-step",
    )
    new = ProjectContractStep(
        id="new-step",
        minimum="0.90.0",
        title="New",
        step_class="manual",
        supersedes=("0.90.0/old-step",),
        supersedes_version_keys=("0.90.0/old-step",),
        version_key="0.90.0/new-step",
    )

    active = active_contract_steps((old, new), "0.90.0", "0.90.0")

    assert [step.id for step in active] == ["new-step"]


def test_active_steps_exact_version_key_wins_over_same_spelled_id() -> None:
    """Loader-resolved supersession keeps a same-spelled legacy id active."""
    beta = ProjectContractStep(
        id="beta-step",
        minimum="0.90.0",
        title="Beta",
        step_class="informational",
        version_key="0.90.0/beta-step",
    )
    successor = ProjectContractStep(
        id="0.90.0/beta-step",
        minimum="0.91.0",
        title="Successor",
        step_class="informational",
        supersedes=("0.90.0/beta-step",),
        supersedes_version_keys=("0.90.0/beta-step",),
        version_key="0.91.0/0.90.0/beta-step",
    )

    active = active_contract_steps((beta, successor), "0.90.0", "0.90.0")

    assert [step.id for step in active] == ["0.90.0/beta-step"]


@pytest.fixture(autouse=True)
def _stub_sealed_installation_proof(monkeypatch: pytest.MonkeyPatch) -> None:
    _prove_fixture_seals(monkeypatch)


def _prove_fixture_seals(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep vintage-mechanics fixtures independent of seal receipts.

    Their fixture states carry no real seal receipts, so the installation
    proof cannot run against them; the proof itself has dedicated
    coverage in the sealed-module controls.  A proved verdict keeps the
    sealed steps recordable wherever their module is installed.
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


@pytest.fixture(autouse=True)
def _stub_module_content_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep contract-vintage tests independent of adoption provenance.

    Their fixture state records no real subtree history, so the hand-edit
    guard would refuse every update; the guard has dedicated command-boundary
    coverage in test_update_local_changes.py.
    """
    monkeypatch.setattr(
        _module_update_guard,
        "_collect_module_content_drift",
        lambda state, project_path: [],
    )


# The ids and release-keyed tokens a confirmation records for the default
# fixture state: the project declaration steps plus each installed module's
# declared vintage.
_DECLARATION = load_project_contract_vintage()
_STEP_BY_ID = {step.id: step for step in _DECLARATION.steps}
_MODULE_VINTAGES = tuple(
    (entry.module or "", entry) for entry in _DECLARATION.module_vintages
)
_RECORDED_STEP_IDS = tuple(
    step_id
    for step_id in declared_adoption_step_ids(("orgs",))
    if step_id not in _SEALED_STEP_IDS
    or step_applies_to_installed_modules(_STEP_BY_ID[step_id], ("orgs",))
)


def _version_key(step_id: str) -> str:
    """Return the release-keyed token for a declared project or module id."""
    step = _STEP_BY_ID.get(step_id)
    if step is not None:
        return project_step_version_key(step)
    for module_name, vintage in _MODULE_VINTAGES:
        if vintage.id == step_id:
            return module_vintage_version_key(module_name, vintage)
    raise KeyError(step_id)


def _records_declared_id(tokens: Iterable[str] | None, step_id: str) -> bool:
    """Return whether either token form for *step_id* is present."""
    return not {step_id, _version_key(step_id)}.isdisjoint(tokens or ())


_ACTIVE_STEP_KEYS = tuple(
    _version_key(step_id)
    for step_id in _ACTIVE_STEP_IDS
    if step_id not in _SEALED_STEP_IDS
)
_ACTIVE_ORGS_STEP_KEYS = tuple(
    project_step_version_key(step)
    for step in active_contract_steps(_DECLARATION.steps, "0.90.0", "0.90.0")
    if step_applies_to_installed_modules(step, ("orgs",))
)
_RECORDED_STEP_KEYS = tuple(_version_key(step_id) for step_id in _RECORDED_STEP_IDS)
_ORGS_VINTAGE_KEY = _version_key("sa221-orgs-check-id")


def _ensure_toml_dependency(target: Path, dependency: str) -> None:
    """Write a Poetry dependency into *target*, preserving existing content."""
    text = target.read_text(encoding="utf-8") if target.exists() else ""
    try:
        data = tomllib.loads(text) if text else {}
    except tomllib.TOMLDecodeError:
        data = {}
    tool = data.get("tool") if isinstance(data, dict) else None
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
    if isinstance(dependencies, dict) and dependency in dependencies:
        return
    line = f'{dependency} = ">=0.91.0,<0.92.0"\n'
    header = "[tool.poetry.dependencies]"
    lines = text.splitlines(keepends=True)
    if any(current.strip() == header for current in lines):
        index = next(
            position
            for position, current in enumerate(lines)
            if current.strip() == header
        )
        lines.insert(index + 1, line)
        target.write_text("".join(lines), encoding="utf-8")
        return
    prefix = text if not text or text.endswith("\n") else f"{text}\n"
    target.write_text(f"{prefix}{header}\n{line}", encoding="utf-8")


def _declared_pin_floor(spec: object) -> str:
    """Return the floor version of a test pin written as a range string."""
    if isinstance(spec, dict):
        path_value = spec.get("path")
        if isinstance(path_value, str):
            parts = Path(path_value).name.split("-")
            if len(parts) >= 2:
                return parts[1]
        return "0.91.0"
    match = re.search(r"(\d+(?:\.\d+)*)", str(spec))
    if match is None:
        return "0.91.0"
    parts = [int(part) for part in match.group(1).split(".")]
    while len(parts) < 3:
        parts.append(0)
    return ".".join(str(part) for part in parts[:3])


def _write_iac_service(project: Path, service_name: str) -> None:
    """Write a valid generated IaC file declaring *service_name*.

    Deploy validates the admitted IaC definition before remote setup, so
    command fixtures that exercise later stages need a parseable file
    naming the targeted service.
    """
    iac_file = project / ".railway" / "railway.py"
    iac_file.parent.mkdir(parents=True, exist_ok=True)
    iac_file.write_text(
        "from railway_sdk import define_railway, project, service\n"
        f'service("{service_name}", start="./start.sh")\n',
        encoding="utf-8",
    )


def _write_effective_pin_state(project: Path) -> None:
    """Write the lock and fake project interpreter the package proof reads.

    Versions come from the declared core/UI pin floors in the project's
    ``pyproject.toml``; a missing UI pin is added at the declaration
    release first, matching a generated project's lockstep declaration.
    """
    pyproject_path = project / "pyproject.toml"
    _ensure_toml_dependency(pyproject_path, "quickscale-ui")
    try:
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    except OSError, tomllib.TOMLDecodeError:
        data = {}
    tool = data.get("tool") if isinstance(data, dict) else None
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
    if not isinstance(dependencies, dict):
        dependencies = {}
    versions = {
        name: _declared_pin_floor(dependencies.get(name, ">=0.91.0,<0.92.0"))
        for name in ("quickscale-core", "quickscale-ui")
    }
    (project / "poetry.lock").write_text(
        "".join(
            f'[[package]]\nname = "{name}"\nversion = "{version}"\n'
            for name, version in versions.items()
        ),
        encoding="utf-8",
    )
    bin_dir = project / ".venv" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "python"
    payload = json.dumps(versions)
    script.write_text(f"#!/bin/sh\nprintf \"%s\\n\" '{payload}'\n", encoding="utf-8")
    script.chmod(0o755)


def _set_installed_versions(project: Path, core: str | None, ui: str | None) -> None:
    """Rewrite the fake project interpreter's installed lockstep versions."""
    bin_dir = project / ".venv" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "python"
    payload = json.dumps({"quickscale-core": core, "quickscale-ui": ui})
    script.write_text(f"#!/bin/sh\nprintf \"%s\\n\" '{payload}'\n", encoding="utf-8")
    script.chmod(0o755)


def _write_declared_content_checks(
    project: Path,
    *,
    package: str,
    modules: tuple[str, ...],
    steps: Iterable[ProjectContractStep] | None = None,
) -> None:
    """Materialize every applicable manual check target in a test project.

    These tests exercise vintage arithmetic and command wiring, not the
    shipped declaration's content.  A confirmation now verifies each manual
    target, so the fixture writes the minimal file each applicable
    check names.  The project's lockstep pin is written at the declaration's
    release so a package-only step is provable; a test that exercises an
    older pin replaces the file.  A sha256 check is preimaged from the
    shipped candidate bytes for a managed destination this fixture can
    render; any other sha256 check fails loudly instead of silently
    skipping the check.

    The fixture also writes the effective pin state the package proof
    adjudicates — a resolved ``poetry.lock`` and a fake project
    interpreter reporting the installed lockstep versions — matching the
    declared floors, so only a test that deliberately varies a source
    sees a proof failure.
    """
    pyproject_path = project / "pyproject.toml"
    if not pyproject_path.exists():
        pyproject_path.write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.91.0,<0.92.0"\n',
            encoding="utf-8",
        )
    for step in load_project_contract_vintage().steps if steps is None else steps:
        check = step.content_check
        if step.step_class != "manual" or check is None:
            continue
        if not set(check.requires_modules) <= set(modules):
            continue
        for content_target in check.targets:
            if content_target.sha256 is not None:
                from quickscale_core.generator.analytics_assets import (
                    candidate_analytics_bytes,
                )

                relative = content_target.path.replace("{package}", package)
                candidates = candidate_analytics_bytes()
                if relative not in candidates:
                    raise AssertionError(
                        f"{step.id} declares a sha256 check; this fixture cannot "
                        "synthesize its target"
                    )
                target = project / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(candidates[relative])
                continue
            if content_target.path.startswith("modules/"):
                module_name = content_target.path.split("/")[1]
                if module_name not in modules:
                    # The fixture owns only the modules it declares; an
                    # absent optional module target already verifies.
                    continue
            target = project / content_target.path.replace("{package}", package)
            target.parent.mkdir(parents=True, exist_ok=True)
            if content_target.manifest_enabled_setting is not None:
                module_name = content_target.path.split("/")[1]
                source_manifest = (
                    Path(__file__).parents[2]
                    / "quickscale_modules"
                    / module_name
                    / "module.yml"
                )
                target.write_text(
                    source_manifest.read_text(encoding="utf-8"), encoding="utf-8"
                )
                continue
            if content_target.manifest_dependency is not None:
                module_name = content_target.path.split("/")[1]
                source_manifest = (
                    Path(__file__).parents[2]
                    / "quickscale_modules"
                    / module_name
                    / "module.yml"
                )
                target.write_text(
                    source_manifest.read_text(encoding="utf-8"), encoding="utf-8"
                )
                continue
            if content_target.toml_dependency is not None:
                if content_target.path.startswith("modules/") and not target.exists():
                    continue
                _ensure_toml_dependency(target, content_target.toml_dependency)
                continue
            if content_target.toml_lockstep_dependency is not None:
                if content_target.path.startswith("modules/") and not target.exists():
                    continue
                _ensure_toml_dependency(target, "quickscale-core")
                _ensure_toml_dependency(target, content_target.toml_lockstep_dependency)
                continue
            prefix = target.read_text(encoding="utf-8") if target.exists() else ""
            if content_target.managed_region is not None:
                expected = (content_target.managed_region_contains or "").replace(
                    "{package}", package
                )
                from quickscale_core.generator.project_blocks import (
                    REGIONS as _PROJECT_REGIONS,
                    render_project_block_content as _render_blocks,
                )

                rendered_region = next(
                    (
                        region
                        for region in _PROJECT_REGIONS
                        if region.relative_path
                        == content_target.path.replace("{package}", package)
                        and region.title == content_target.managed_region
                    ),
                    None,
                )
                if rendered_region is not None:
                    rendered = _render_blocks(list(modules), package_name=package)
                    rendered_body = getattr(rendered, rendered_region.content_attribute)
                    if rendered_body:
                        expected = rendered_body
                if not expected.endswith("\n"):
                    expected += "\n"
                title = content_target.managed_region
                start_marker = f"# QuickScale {title} (managed)"
                end_marker = f"# End QuickScale {title}"
                existing_lines = prefix.splitlines(keepends=True)
                starts = [
                    index
                    for index, line in enumerate(existing_lines)
                    if line.strip() == start_marker
                ]
                ends = [
                    index
                    for index, line in enumerate(existing_lines)
                    if line.strip() == end_marker
                ]
                if len(starts) == 1 and len(ends) == 1 and ends[0] > starts[0]:
                    updated = "".join(
                        [
                            *existing_lines[: starts[0] + 1],
                            expected,
                            *existing_lines[ends[0] :],
                        ]
                    )
                else:
                    separator = "\n" if prefix and not prefix.endswith("\n") else ""
                    updated = (
                        f"{prefix}{separator}{start_marker}\n{expected}{end_marker}\n"
                    )
                target.write_text(updated, encoding="utf-8")
                continue
            if content_target.package_call is not None:
                declared_call = content_target.package_call
                if declared_call.startswith("qs_ui."):
                    line = f"{{% {declared_call.removeprefix('qs_ui.')} %}}\n"
                else:
                    module, _, symbol = declared_call.rpartition(".")
                    line = (
                        f"from {module} import {symbol}\n"
                        f"_QUICKSCALE_PACKAGE_CALL = ({symbol},)\n"
                    )
                separator = "\n" if prefix and not prefix.endswith("\n") else ""
                target.write_text(f"{prefix}{separator}{line}", encoding="utf-8")
                continue
            if content_target.python_ast_contains is not None:
                snippet = content_target.python_ast_contains.rstrip()
                separator = "\n" if prefix and not prefix.endswith("\n") else ""
                target.write_text(f"{prefix}{separator}{snippet}\n", encoding="utf-8")
                continue
            if content_target.logging_handlers_require_filter is not None:
                required = content_target.logging_handlers_require_filter
                line = (
                    "LOGGING = {\n"
                    '    "version": 1,\n'
                    '    "handlers": {\n'
                    '        "console": {"filters": ["correlation_id", "'
                    + required
                    + '"]},\n'
                    "    },\n"
                    "}\n"
                )
                target.write_text(f"{prefix}{line}", encoding="utf-8")
                continue
            if content_target.yaml_path is not None:
                expected = (content_target.yaml_equals or "").replace(
                    "{package}", package
                )
                text = target.read_text(encoding="utf-8") if target.exists() else ""
                comments = [line for line in text.splitlines() if line.startswith("#")]
                try:
                    payload = yaml.safe_load(text)
                except yaml.YAMLError:
                    payload = None
                if not isinstance(payload, dict):
                    payload = {}
                cursor = payload
                segments = content_target.yaml_path.split(".")
                for segment in segments[:-1]:
                    child = cursor.get(segment)
                    if not isinstance(child, dict):
                        child = {}
                        cursor[segment] = child
                    cursor = child
                cursor[segments[-1]] = expected
                body = yaml.safe_dump(payload, sort_keys=True)
                target.write_text("\n".join([*comments, body]), encoding="utf-8")
                continue

            alternatives = tuple(
                alternative.replace("{package}", package)
                for alternative in (content_target.contains_any or ())
            )
            if any(alternative in prefix for alternative in alternatives):
                continue
            declared = (
                content_target.contains or (alternatives[0] if alternatives else "")
            ).replace("{package}", package)
            if declared in prefix:
                continue
            # A Python target's fragments go in a module-level string so the
            # synthesized project stays importable and a multi-line declared
            # block survives verbatim (comment prefixes would break the exact
            # text match).  The pyproject target also carries the lockstep pin
            # this fixture reads: the file stays valid TOML while containing
            # the text.
            if target.suffix == ".py":
                if "\n" in declared:
                    target.write_text(
                        f'{prefix}\n_QUICKSCALE_CONTRACT_TEXT = """{declared}"""\n',
                        encoding="utf-8",
                    )
                else:
                    target.write_text(f"{prefix}# {declared}\n", encoding="utf-8")
                continue
            if target.name == "pyproject.toml" or target.suffix in {".yml", ".yaml"}:
                line = f"# {declared}"
            else:
                line = declared
            target.write_text(f"{prefix}{line}\n", encoding="utf-8")
    _write_effective_pin_state(project)


def _record_fixture_region_hashes(state: QuickScaleState, project: Path) -> None:
    """Record present region hashes like a generated project's applied state."""
    from quickscale_core.project_state_hashes import record_managed_region_hashes

    record_managed_region_hashes(state.managed_regions, project)


def _record_fixture_analytics_hashes(state: QuickScaleState, project: Path) -> None:
    """Record candidate analytics hashes like a generated project's applied state."""
    from quickscale_core.generator.analytics_assets import (
        READER_MANAGED_RELATIVE_PATHS,
        analytics_path_at_candidate_bytes,
    )
    from quickscale_core.project_state_hashes import hash_managed_file
    from quickscale_core.schema.state_schema import ManagedFileRecord

    for relative in READER_MANAGED_RELATIVE_PATHS:
        if analytics_path_at_candidate_bytes(project, relative):
            state.managed_files[relative] = ManagedFileRecord(
                path=relative,
                hash=hash_managed_file(project / relative),
                applied_at="2025-01-01T00:00:00",
            )


def _state(
    project_contract: str | None,
    *,
    modules: tuple[str, ...] = ("orgs",),
    adopted_steps: tuple[str, ...] = (),
) -> QuickScaleState:
    return QuickScaleState(
        version="1",
        project=ProjectState(
            slug="example",
            package="example",
            theme="showcase_react",
            project_contract=project_contract,
            adopted_contract_steps=list(adopted_steps),
        ),
        modules={
            name: ModuleState(
                name=name,
                version="0.89.0",
                prefix=f"modules/{name}",
                branch=f"splits/{name}-module",
                installed_at="2026-09-16T00:00:00",
            )
            for name in modules
        },
    )


def _orgs_manifest() -> ModuleManifest:
    return ModuleManifest(
        name="orgs",
        version="0.89.0",
        contract_vintage=ContractVintage(
            id="sa221-orgs-check-id",
            minimum="0.89.0",
            manual_adoption_steps=[
                "Adopt settings/production.py",
                "Adopt start.sh",
                "Adopt Dockerfile",
            ],
        ),
    )


def test_orgs_no_longer_owns_the_runtime_role_contract() -> None:
    """The project-wide runtime-role contract lives in the declaration.

    Gives orgs its own provider-ID classification step; that step must
    not reintroduce the relocated runtime-role prose.
    """
    manifest_path = Path(__file__).parents[2] / "quickscale_modules/orgs/module.yml"
    manifest = load_manifest_from_path(manifest_path)

    vintage = manifest.contract_vintage
    steps = " ".join(vintage.manual_adoption_steps) if vintage is not None else ""
    assert "QS_RUNTIME_DB_ROLE" not in steps
    assert "quickscale_runtime" not in steps
    assert "start.sh" not in steps
    assert "db/init.sql" not in steps


def test_orgs_declares_the_provider_id_classification_step() -> None:
    """The conformance boundary is an identified adoption step."""
    manifest_path = Path(__file__).parents[2] / "quickscale_modules/orgs/module.yml"
    manifest = load_manifest_from_path(manifest_path)

    vintage = manifest.contract_vintage
    assert vintage is not None
    assert vintage.id == "sa221-orgs-check-id"
    assert vintage.minimum == "0.89.0"
    steps = " ".join(vintage.manual_adoption_steps)
    assert "provider_id_classification" in steps
    assert "provider-backed" in steps
    assert "not-provider-backed" in steps
    assert "quickscale_orgs.E001" in steps


@pytest.mark.parametrize("module_name", ["auth", "billing", "blog", "listings", "crm"])
def test_styled_modules_no_longer_copy_the_design_contract(module_name: str) -> None:
    """The shared-design prose lives once, at the project level."""
    manifest_path = (
        Path(__file__).parents[2] / f"quickscale_modules/{module_name}/module.yml"
    )
    manifest = load_manifest_from_path(manifest_path)

    if manifest.contract_vintage is None:
        return
    steps = " ".join(manifest.contract_vintage.manual_adoption_steps)
    assert "templates/base.html" not in steps
    assert "frontend/vite.config.ts" not in steps
    assert "QS_FRONTEND_HOST_PORT" not in steps


def test_project_declaration_declares_each_template_contract_step() -> None:
    declaration = load_project_contract_vintage()
    steps = {step.id: step for step in declaration.steps}

    assert {
        "sa192-shared-design",
        "sa200-proxy-trust",
        "sa201-throttling",
        "sa206-runtime-settings-facade",
        "sa485-runtime-role-provisioning",
        "sa486-runtime-database-selection-v3",
    } <= set(steps)
    for step in steps.values():
        assert step.minimum in {"0.89.0", "0.90.0", "0.91.0"}
        assert step.title
        assert step.manual_adoption_steps
    assert steps["sa365-tailwind4-theme"].minimum == "0.90.0"

    runtime_role = " ".join(
        steps["sa485-runtime-role-provisioning"].manual_adoption_steps
    )
    assert "predeploy.sh" in runtime_role
    assert "start.sh" in runtime_role
    assert "db/init.sql" in runtime_role
    assert ".env.example" in runtime_role
    assert "docker-compose.yml" in runtime_role
    assert "existing local database" in runtime_role
    assert "adopted local" in runtime_role
    assert "QS_RUNTIME_DB_URL" in runtime_role
    assert "reset the disposable Compose database volume" in runtime_role

    selection = " ".join(
        steps["sa486-runtime-database-selection-v3"].manual_adoption_steps
    )
    assert "settings/production.py" in selection
    assert "settings/local.py" in selection
    assert "allow_database_url_fallback=True" in selection

    shared_design = " ".join(steps["sa192-shared-design"].manual_adoption_steps)
    assert "templates/base.html" in shared_design
    assert "frontend/vite.config.ts" in shared_design
    assert "QS_FRONTEND_HOST_PORT" in shared_design
    assert "pnpm build" in shared_design

    proxy_trust = " ".join(steps["sa200-proxy-trust"].manual_adoption_steps)
    assert "SECURE_PROXY_SSL_HEADER" in proxy_trust
    assert "USE_X_FORWARDED_FOR" in proxy_trust

    throttling = " ".join(steps["sa201-throttling"].manual_adoption_steps)
    assert "ScopedRateThrottle" in throttling
    assert "quickscale_billing_checkout" in throttling
    assert "REST_FRAMEWORK" in throttling

    runtime_settings = " ".join(
        steps["sa206-runtime-settings-facade"].manual_adoption_steps
    )
    assert "quickscale_core.runtime.settings" in runtime_settings


def test_railway_guide_lists_the_complete_089_adoption_path() -> None:
    guide_path = Path(__file__).parents[2] / "docs/deployment/railway.md"
    guide = guide_path.read_text()
    adoption = guide.split("For an existing generated project", 1)[1].split(
        "## Manual Deployment", 1
    )[0]
    normalized_adoption = " ".join(adoption.split())

    for generated_path in (
        "settings/production.py",
        "settings/base.py",
        "db/init.sql",
        ".env.example",
        "docker-compose.yml",
        "start.sh",
        "Dockerfile",
        "OPERATIONS.md",
    ):
        assert f"`{generated_path}`" in normalized_adoption
    assert "existing local database" in normalized_adoption
    assert "password in the adopted local `QS_RUNTIME_DB_URL`" in normalized_adoption
    assert "reset the disposable Compose database" in normalized_adoption


# Historical shipped adoption IDs: identity-bearing fixtures, not ticket
# citations, preserved per the roadmap ticket-ID rule.
def _billing_manifest() -> ModuleManifest:
    return ModuleManifest(
        name="billing",
        version="0.89.0",
        contract_vintage=ContractVintage(
            id="sa209-stripe-webhook-version",
            minimum="0.89.0",
            manual_adoption_steps=["Recreate the Stripe webhook endpoint"],
        ),
    )


@pytest.mark.parametrize("project_contract", [None, "0.87.0"])
def test_shared_enforcement_refuses_old_projects(project_contract: str | None) -> None:
    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            _state(project_contract),
            {"orgs": _orgs_manifest()},
            operation="'quickscale update'",
            acknowledged=False,
        )


def test_mid_cycle_generation_is_refused_despite_current_version(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A project sharing the package version has not adopted the step."""
    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            _state("0.90.0", modules=("orgs", "billing")),
            {"billing": _billing_manifest()},
            operation="'quickscale update'",
            acknowledged=False,
        )

    captured = capsys.readouterr()
    assert "generated project (sa486-tenant-isolation-lane-v3)" in captured.err
    assert (
        "billing adoption step sa209-stripe-webhook-version "
        "(introduced in 0.89.0) is not recorded" in captured.err
    )
    assert "unadopted contract requirements remain" in captured.err
    assert "is behind" not in captured.err


def test_adopted_step_ids_satisfy_the_declaration() -> None:
    enforce_contract_vintage(
        _state(
            "0.90.0",
            adopted_steps=(*_DECLARED_STEP_IDS, "sa209-stripe-webhook-version"),
        ),
        {"billing": _billing_manifest()},
        operation="'quickscale update'",
        acknowledged=False,
    )


# Same historical-ID convention as the Billing fixture above.
def _orgs_provider_id_manifest() -> ModuleManifest:
    return ModuleManifest(
        name="orgs",
        version="0.89.0",
        contract_vintage=ContractVintage(
            id="sa208-provider-id-classification",
            minimum="0.89.0",
            manual_adoption_steps=["Classify every *_id field"],
        ),
    )


def test_provider_id_step_refuses_an_unadopted_project(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The conformance boundary is enforced as an identified step."""
    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            _state("0.90.0", adopted_steps=_DECLARED_STEP_IDS),
            {"orgs": _orgs_provider_id_manifest()},
            operation="'quickscale update'",
            acknowledged=False,
        )

    captured = capsys.readouterr()
    assert (
        "orgs adoption step sa208-provider-id-classification "
        "(introduced in 0.89.0) is not recorded" in captured.err
    )
    assert "unadopted contract requirements remain" in captured.err
    assert "is behind" not in captured.err
    assert "Classify every *_id field" in captured.err


def test_provider_id_step_is_satisfied_when_the_id_is_recorded() -> None:
    enforce_contract_vintage(
        _state(
            "0.90.0",
            adopted_steps=(
                *_DECLARED_STEP_IDS,
                "sa208-provider-id-classification",
            ),
        ),
        {"orgs": _orgs_provider_id_manifest()},
        operation="'quickscale update'",
        acknowledged=False,
    )


def test_first_install_copy_records_absent_module_only() -> None:
    """A first install is judged current; an installed module is not."""
    absent_state = _state("0.90.0", modules=(), adopted_steps=_DECLARED_STEP_IDS)
    copied = _context_contract.state_with_first_install_adoption(
        absent_state, ["orgs"], {"orgs": _orgs_manifest()}
    )
    assert _ORGS_VINTAGE_KEY in (copied.project.adopted_contract_steps or ())
    # The caller's state is untouched: nothing is recorded before install.
    assert not _records_declared_id(
        absent_state.project.adopted_contract_steps, "sa221-orgs-check-id"
    )
    enforce_contract_vintage(
        copied,
        {"orgs": _orgs_manifest()},
        operation="'quickscale apply'",
        acknowledged=False,
    )

    installed_state = _state(
        "0.90.0", modules=("orgs",), adopted_steps=_DECLARED_STEP_IDS
    )
    copied_installed = _context_contract.state_with_first_install_adoption(
        installed_state, ["orgs"], {"orgs": _orgs_manifest()}
    )
    assert not _records_declared_id(
        copied_installed.project.adopted_contract_steps, "sa221-orgs-check-id"
    )
    # Verified first-embed evidence (a completed checkpoint) does stamp.
    verified = _context_contract.state_with_first_install_adoption(
        installed_state,
        ["orgs"],
        {"orgs": _orgs_manifest()},
        verified_first_installs={"orgs"},
    )
    assert _ORGS_VINTAGE_KEY in (verified.project.adopted_contract_steps or ())
    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            copied_installed,
            {"orgs": _orgs_manifest()},
            operation="'quickscale apply'",
            acknowledged=False,
        )


def _snapshot_config() -> Mock:
    config = Mock()
    config.project.slug = "example"
    config.project.package = "example"
    config.project.theme = "showcase_react"
    config.modules = {"orgs": Mock(options={})}
    return config


def test_install_snapshot_stamps_first_install_vintage_id(tmp_path: Path) -> None:
    """The post-embed snapshot records the id when the module first lands."""
    delta = Mock()
    delta.config_deltas = {}
    snapshot = _state_2._build_project_state_snapshot(
        tmp_path,
        _snapshot_config(),
        _state("0.90.0", modules=(), adopted_steps=_ACTIVE_STEP_IDS),
        ["orgs"],
        delta,
    )
    assert "orgs" in snapshot.modules
    assert _ORGS_VINTAGE_KEY in (snapshot.project.adopted_contract_steps or ())


def test_install_snapshot_does_not_stamp_unverified_carry(tmp_path: Path) -> None:
    """A carried module without this operation's checkpoint proof keeps blocking."""
    delta = Mock()
    delta.config_deltas = {}
    snapshot = _state_2._build_project_state_snapshot(
        tmp_path,
        _snapshot_config(),
        _state("0.90.0", modules=(), adopted_steps=_ACTIVE_STEP_IDS),
        ["orgs"],
        delta,
        verified_commit_shas={"orgs": "a" * 40},
    )
    assert not _records_declared_id(
        snapshot.project.adopted_contract_steps, "sa221-orgs-check-id"
    )


def test_install_snapshot_never_stamps_installed_module(tmp_path: Path) -> None:
    """An already-installed module keeps the blocking rule in the snapshot."""
    delta = Mock()
    delta.config_deltas = {}
    snapshot = _state_2._build_project_state_snapshot(
        tmp_path,
        _snapshot_config(),
        _state("0.90.0", modules=("orgs",), adopted_steps=_ACTIVE_STEP_IDS),
        ["orgs"],
        delta,
    )
    assert not _records_declared_id(
        snapshot.project.adopted_contract_steps, "sa221-orgs-check-id"
    )


def _first_install_preflight_project(
    tmp_path: Path, *, installed: bool
) -> tuple[Path, Path]:
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(
        project,
        package="example",
        modules=("orgs",) if installed else (),
    )
    StateManager(project).save(
        _state(
            "0.90.0",
            modules=("orgs",) if installed else (),
            adopted_steps=_ACTIVE_STEP_IDS,
        )
    )
    config_path = tmp_path / "quickscale.yml"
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
    return project, config_path


def test_apply_preflight_admits_first_install_without_flag(tmp_path: Path) -> None:
    """Adding orgs to a module-less project passes the vintage preflight."""
    project, config_path = _first_install_preflight_project(tmp_path, installed=False)
    _context_contract._enforce_apply_contract_vintage_preflight(
        config_path, project, acknowledged=False
    )


def test_apply_preflight_still_refuses_installed_unrecorded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Installed orgs without the recorded id still blocks, naming the id."""
    project, config_path = _first_install_preflight_project(tmp_path, installed=True)
    with pytest.raises(click.Abort):
        _context_contract._enforce_apply_contract_vintage_preflight(
            config_path, project, acknowledged=False
        )
    captured = capsys.readouterr()
    assert "sa221-orgs-check-id" in captured.err
    assert "(introduced in 0.89.0) is not recorded" in captured.err


def _legacy_first_install_project(
    tmp_path: Path, *, interrupted: bool
) -> tuple[Path, Path]:
    """Unconsolidated project whose legacy tracking gained orgs mid-embed."""
    from quickscale_core.apply import LedgerManager, RecoveryLedger
    from quickscale_core.config import add_module

    project, config_path = _first_install_preflight_project(tmp_path, installed=False)
    # Read-through makes orgs installed, so orgs-requiring checks apply.
    _write_declared_content_checks(project, package="example", modules=("auth", "orgs"))
    (project / ".quickscale" / "state.yml").write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": "example",
                    "package": "example",
                    "theme": "showcase_react",
                    "project_contract": "0.90.0",
                    "adopted_contract_steps": list(_ACTIVE_STEP_IDS),
                    "created_at": "2026-09-16T00:00:00",
                    "last_applied": "2026-09-16T00:00:00",
                },
                "modules": {"auth": {"name": "auth", "version": "0.90.0"}},
            }
        ),
        encoding="utf-8",
    )
    add_module(
        "auth",
        prefix="modules/auth",
        branch="splits/auth-module",
        version="0.90.0",
        project_path=project,
    )
    add_module(
        "orgs",
        prefix="modules/orgs",
        branch="splits/orgs-module",
        version="0.90.0",
        project_path=project,
    )
    if interrupted:
        LedgerManager(project).save(RecoveryLedger(git_index_checkpoint="pending"))
    return project, config_path


def test_read_through_without_embed_evidence_still_refuses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A pending ledger alone is not first-install evidence for orgs."""
    project, config_path = _legacy_first_install_project(tmp_path, interrupted=True)
    with pytest.raises(click.Abort):
        _context_contract._enforce_apply_contract_vintage_preflight(
            config_path, project, acknowledged=False
        )
    captured = capsys.readouterr()
    assert "sa221-orgs-check-id" in captured.err
    merged = _project_state_manager.ProjectStateManager(project).load_state()
    assert merged is not None
    assert "orgs" in merged.modules  # supplied only by legacy read-through
    delta = Mock()
    delta.config_deltas = {}
    snapshot = _state_2._build_project_state_snapshot(
        project, _snapshot_config(), merged, ["orgs"], delta
    )
    assert not _records_declared_id(
        snapshot.project.adopted_contract_steps, "sa221-orgs-check-id"
    )


def test_genuine_legacy_install_still_refuses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The same read-through orgs without an interruption still blocks."""
    project, config_path = _legacy_first_install_project(tmp_path, interrupted=False)
    with pytest.raises(click.Abort):
        _context_contract._enforce_apply_contract_vintage_preflight(
            config_path, project, acknowledged=False
        )
    captured = capsys.readouterr()
    assert "sa221-orgs-check-id" in captured.err
    merged = _project_state_manager.ProjectStateManager(project).load_state()
    assert merged is not None
    delta = Mock()
    delta.config_deltas = {}
    snapshot = _state_2._build_project_state_snapshot(
        project, _snapshot_config(), merged, ["orgs"], delta
    )
    assert not _records_declared_id(
        snapshot.project.adopted_contract_steps, "sa221-orgs-check-id"
    )


def test_update_records_adoption_after_module_mutations(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The adoption write never dirties the tree before a subtree pull."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    state = _state("0.90.0")
    StateManager(project).save(state)
    for module_name in state.modules:
        (project / "modules" / module_name).mkdir(parents=True, exist_ok=True)
        (project / "modules" / module_name / "module.yml").write_text(
            f"name: {module_name}\nversion: '0.89.0'\n"
            "dependencies:\n  - quickscale-ui\n"
        )
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Test User"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=project, check=True, capture_output=True, text=True)

    observed: dict[str, str] = {}

    def _update(
        name: str,
        module_state: object,
        remote: str,
        no_preview: bool,
        *,
        seal_plan: object | None = None,
    ) -> _ModuleUpdateTarget:
        del module_state, remote, no_preview, seal_plan
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=project,
            check=True,
            capture_output=True,
            text=True,
        )
        observed[name] = status.stdout.strip()
        module = state.modules[name]
        return _ModuleUpdateTarget(
            name,
            module.version or "0.89.0",
            module.branch or f"splits/{name}-module",
            "a" * 40,
        )

    monkeypatch.chdir(project)
    monkeypatch.setattr(_module_shared, "_validate_update_environment", Mock())
    monkeypatch.setattr(_module_shared, "_warn_version_drift_for_update", Mock())
    monkeypatch.setattr(
        _module_shared, "_validate_module_readiness", Mock(return_value=True)
    )
    monkeypatch.setattr(_module_update, "_update_single_module", _update)
    monkeypatch.setattr(
        "quickscale_cli.commands._module_embed._sync_module_dependencies",
        lambda *args, **kwargs: True,
    )
    monkeypatch.setattr(
        _module_update_io,
        "_regenerate_and_record_managed_wiring",
        lambda *args, **kwargs: (True, "regenerated"),
    )
    monkeypatch.setattr(_advisory_lock, "AdvisoryLock", Mock(return_value=Mock()))
    monkeypatch.setattr("click.confirm", Mock(return_value=True))

    result = CliRunner().invoke(
        _module_update.update, ["--no-preview", "--confirm-contract-adoption"]
    )

    assert result.exit_code == 0, result.output
    # The journal is the only untracked artifact while the pulls run; the
    # adoption itself is written only after every pull.
    assert all("update-journal.yml" in line for line in observed["orgs"].splitlines())
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.project.project_contract == "0.91.0"
    assert reloaded.project.adopted_contract_steps == [
        *_ACTIVE_ORGS_STEP_KEYS,
        _ORGS_VINTAGE_KEY,
    ]
    status_after = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    )
    assert status_after.stdout.strip() == ""
    log = subprocess.run(
        ["git", "log", "-1", "--format=%s"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    )
    assert log.stdout.strip() == "chore(modules): update installed modules"


def test_confirmed_update_completes_with_two_pre_id_embedded_vintages(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """F-001 regression: a batch update over base-revision copies must not abort.

    Both embedded manifests predate the vintage-id requirement, and the
    update path's dependency sync reads every installed module's manifest
    after each pull; the sync must tolerate the not-yet-updated copies so
    the confirmed update completes and records both new ids.
    """
    project = tmp_path / "example"
    project.mkdir()
    state = _state("0.90.0", modules=("backups", "social"))
    StateManager(project).save(state)
    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\npython = "^3.14"\n'
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'redis = "^8.1.0"\n'
        'Django = ">=6.0.8,<6.1.0"\n'
        '\n[tool.pytest.ini_options]\ntestpaths = ["tests"]\n'
    )
    _write_declared_content_checks(
        project, package="example", modules=("backups", "social")
    )
    for module in ("backups", "social"):
        module_dir = project / "modules" / module
        module_dir.mkdir(parents=True, exist_ok=True)
        (module_dir / "module.yml").write_text(
            f"name: {module}\n"
            "version: '0.88.0'\n"
            "contract_vintage:\n"
            "  minimum: '0.87.0'\n"
            "  manual_adoption_steps:\n"
            "    - 'Adopt the tooling'\n"
            "dependencies:\n"
            "  - quickscale-core\n"
            "  - quickscale-ui\n"
        )
        (module_dir / "pyproject.toml").write_text(
            f'[project]\nname = "quickscale-modules-{module}"\n\n'
            '[tool.poetry.dependencies]\npython = "^3.14"\n'
            'quickscale-core = ">=0.91.0,<0.92.0"\n'
            'quickscale-ui = ">=0.91.0,<0.92.0"\n'
        )
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Test User"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=project, check=True, capture_output=True, text=True)

    sync_results: list[bool] = []
    real_sync = _module_embed._sync_module_dependencies

    def _record_sync(
        project_path: Path, options: dict[str, object], **_kwargs: object
    ) -> bool:
        result = real_sync(project_path, options)
        sync_results.append(result)
        return result

    def _update(
        name: str,
        module_state: object,
        remote: str,
        no_preview: bool,
        *,
        seal_plan: object | None = None,
    ) -> _ModuleUpdateTarget:
        del module_state, remote, no_preview, seal_plan
        module = state.modules[name]
        return _ModuleUpdateTarget(
            name,
            module.version or "0.89.0",
            module.branch or f"splits/{name}-module",
            "a" * 40,
        )

    monkeypatch.chdir(project)
    monkeypatch.setattr(_module_shared, "_validate_update_environment", Mock())
    monkeypatch.setattr(
        "quickscale_cli.commands._module_embed._sync_module_dependencies",
        _record_sync,
    )
    monkeypatch.setattr(_module_shared, "_warn_version_drift_for_update", Mock())
    monkeypatch.setattr(
        _module_shared, "_validate_module_readiness", Mock(return_value=True)
    )
    monkeypatch.setattr(_module_update, "_update_single_module", _update)
    monkeypatch.setattr(
        _module_update_io,
        "_regenerate_and_record_managed_wiring",
        lambda *args, **kwargs: (True, "regenerated"),
    )
    monkeypatch.setattr(
        _module_update_io,
        "_commit_module_update_set",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(_advisory_lock, "AdvisoryLock", Mock(return_value=Mock()))
    monkeypatch.setattr("click.confirm", Mock(return_value=True))

    result = CliRunner().invoke(
        _module_update.update, ["--no-preview", "--confirm-contract-adoption"]
    )

    assert result.exit_code == 0, result.output
    # The set's dependency sync runs once, after both pulls.
    assert sync_results == [True]
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    recorded = set(reloaded.project.adopted_contract_steps or ())
    assert {
        _version_key("sa282-backups-pg18-tooling"),
        _version_key("sa282-social-public-pages"),
    } <= recorded


def test_update_below_the_floor_names_the_intermediate_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pre-floor project is refused with the path to the baseline, before any pull."""
    state = _state("0.87.0", modules=("billing", "orgs"))
    manager = Mock()
    manager.load_state.return_value = state
    update_module = Mock(
        return_value=_ModuleUpdateTarget(
            "auth", "0.89.0", "splits/auth-module", "a" * 40
        )
    )

    monkeypatch.setattr(_module_shared, "_validate_update_environment", Mock())
    monkeypatch.setattr(
        _project_state_manager, "ProjectStateManager", Mock(return_value=manager)
    )
    monkeypatch.setattr(_module_shared, "_warn_version_drift_for_update", Mock())
    monkeypatch.setattr(
        _module_shared, "_validate_module_readiness", Mock(return_value=True)
    )
    monkeypatch.setattr(_module_update, "_update_single_module", update_module)

    result = CliRunner().invoke(_module_update.update, ["--no-preview"])

    assert result.exit_code == 1
    assert "below the direct-upgrade floor 0.90.0" in result.output
    assert "Reach that baseline first" in result.output
    assert update_module.call_count == 0


def test_update_confirm_contract_adoption_records_and_proceeds(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    state = _state("0.90.0")
    StateManager(project).save(state)
    module_name = next(iter(state.modules))
    (project / "modules" / module_name).mkdir(parents=True, exist_ok=True)
    (project / "modules" / module_name / "module.yml").write_text(
        f"name: {module_name}\nversion: '0.89.0'\ndependencies:\n  - quickscale-ui\n"
    )
    update_module = Mock(
        return_value=_ModuleUpdateTarget(
            module_name, "0.89.0", f"splits/{module_name}-module", "a" * 40
        )
    )
    lock = Mock()

    monkeypatch.chdir(project)
    monkeypatch.setattr(_module_shared, "_validate_update_environment", Mock())
    monkeypatch.setattr(_module_shared, "_warn_version_drift_for_update", Mock())
    monkeypatch.setattr(
        _module_shared, "_validate_module_readiness", Mock(return_value=True)
    )
    monkeypatch.setattr(_module_update, "_update_single_module", update_module)
    monkeypatch.setattr(
        _module_update, "_resolve_pre_update_head", lambda path: "b" * 40
    )
    monkeypatch.setattr(
        "quickscale_cli.commands._module_embed._sync_module_dependencies",
        lambda *args, **kwargs: True,
    )
    monkeypatch.setattr(
        _module_update_io,
        "_regenerate_and_record_managed_wiring",
        lambda *args, **kwargs: (True, "regenerated"),
    )
    monkeypatch.setattr(
        _module_update_io,
        "_commit_module_update_set",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(_advisory_lock, "AdvisoryLock", Mock(return_value=lock))
    monkeypatch.setattr(_module_update_io, "_commit_contract_adoption", Mock())
    monkeypatch.setattr("click.confirm", Mock(return_value=True))

    result = CliRunner().invoke(
        _module_update.update, ["--no-preview", "--confirm-contract-adoption"]
    )

    assert result.exit_code == 0, result.output
    assert update_module.call_count == 1
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.project.project_contract == "0.91.0"
    assert reloaded.project.adopted_contract_steps == [
        *_ACTIVE_ORGS_STEP_KEYS,
        _ORGS_VINTAGE_KEY,
    ]


def test_executed_apply_records_adoption_under_its_own_lock(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The execution path records under the lock it already holds."""
    _write_declared_content_checks(tmp_path, package="example", modules=("orgs",))
    state = _state("0.87.0")
    StateManager(tmp_path).save(state)
    ctx = SimpleNamespace(
        existing_state=state,
        qs_config=SimpleNamespace(modules={"orgs": object()}),
        delta=SimpleNamespace(has_changes=True),
        output_path=tmp_path,
        has_pending_post_embed_recovery=False,
        confirm_contract_adoption=True,
    )
    execute_locked = Mock()

    monkeypatch.setattr(_state_2, "_warn_version_drift_for_apply", Mock())
    monkeypatch.setattr(_context, "_refresh_context_after_lock", Mock())
    monkeypatch.setattr(_split_refs, "_validate_split_ref_override_coverage", Mock())
    monkeypatch.setattr(
        _context_provenance, "_attempt_provenance_repair_if_needed", Mock()
    )
    monkeypatch.setattr(_context, "_handle_delta_and_existing_state", Mock())
    monkeypatch.setattr(_steps, "_execute_apply_steps_locked", execute_locked)

    _steps._execute_apply_steps(ctx, False, True, True)

    assert execute_locked.call_count == 1
    reloaded = ProjectStateManager(tmp_path).load_state()
    assert reloaded is not None
    assert reloaded.project.project_contract == "0.91.0"
    assert reloaded.project.adopted_contract_steps == list(_RECORDED_STEP_KEYS)


def test_record_contract_adoption_never_moves_the_vintage_backwards(
    tmp_path: Path,
) -> None:
    """A newer recorded contract survives an older CLI's confirmation."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    state = _state("0.90.0")

    recorded = record_contract_adoption(state, project)

    assert recorded == "0.91.0"
    assert state.project.project_contract == "0.91.0"
    assert state.project.adopted_contract_steps == [
        *_ACTIVE_ORGS_STEP_KEYS,
        _ORGS_VINTAGE_KEY,
    ]


def test_status_treats_empty_modules_marker_as_consolidated(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The explicit empty modules marker is authoritative for status."""
    project = tmp_path / "example"
    project.mkdir()
    StateManager(project).save(_state("0.89.0", modules=()))
    (project / ".quickscale" / "config.yml").write_text(
        "default_remote: https://example.com/r.git\nmodules: {}\n"
    )
    monkeypatch.chdir(project)

    result = CliRunner().invoke(status_command.status, ["--json"])

    assert result.exit_code == 0
    diagnostics = json.loads(result.output)["drift"]
    assert diagnostics["state_consolidated"] is True
    assert diagnostics["legacy_compat_active"] is False


def test_record_contract_adoption_preserves_unknown_newer_ids(
    tmp_path: Path,
) -> None:
    """An older CLI must not discard ids it does not declare."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    state = _state("0.90.0", adopted_steps=("fixture-new-verified-step",))

    recorded = record_contract_adoption(state, project)

    assert recorded == "0.91.0"
    assert state.project.project_contract == "0.91.0"
    assert set(state.project.adopted_contract_steps or ()) >= {
        "fixture-new-verified-step",
        *_ACTIVE_ORGS_STEP_KEYS,
        _ORGS_VINTAGE_KEY,
    }


def test_status_text_marks_ignored_legacy_hashes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A stale legacy ledger is reported as ignored, not in use."""
    project = tmp_path / "example"
    project.mkdir()
    StateManager(project).save(_state("0.89.0", modules=()))
    ProjectStateManager(project).save_managed_file_hashes(
        {"example/settings/modules.py": "abc123"}
    )
    monkeypatch.chdir(project)

    result = CliRunner().invoke(status_command.status, [])

    assert result.exit_code == 0
    assert "ignored" in result.output
    assert "using legacy" not in result.output


def test_record_contract_adoption_is_idempotent(tmp_path: Path) -> None:
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    state = _state("0.89.0")

    recorded = record_contract_adoption(state, project)
    recorded_again = record_contract_adoption(state, project)

    assert recorded == "0.91.0"
    assert recorded_again == "0.91.0"
    assert state.project.project_contract == "0.91.0"
    assert state.project.adopted_contract_steps == list(_RECORDED_STEP_KEYS)


def _temporary_step(
    step_id: str, step_class: str, *, contains: str | None = None
) -> ProjectContractStep:
    return ProjectContractStep(
        id=step_id,
        minimum="0.89.0",
        title=f"Temporary {step_class} step",
        step_class=step_class,
        manual_adoption_steps=["Adopt the change."],
        content_check=(
            ContractContentCheck(
                targets=(ContentCheckTarget(path="settings.py", contains=contains),)
            )
            if contains is not None
            else None
        ),
    )


def test_confirmation_proceeds_without_recording_an_unchanged_manual_target(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Acceptance: an unchanged manual target stays unrecorded after the flag."""
    step = _temporary_step("fixture-manual", "manual", contains="new shape")
    monkeypatch.setattr(
        _contract_vintage, "load_declared_project_steps", lambda: (step,)
    )
    project = tmp_path / "example"
    project.mkdir()
    (project / "settings.py").write_text("old shape\n", encoding="utf-8")
    state = _state("0.89.0", modules=())

    # The flag proceeds for this invocation, records nothing for the failing
    # step, and names the file.
    recorded = record_contract_adoption(state, project)

    assert recorded == "0.89.0"
    assert state.project.adopted_contract_steps == []
    captured = capsys.readouterr()
    assert "fixture-manual" in captured.err
    assert "settings.py" in captured.err
    assert "does not contain the declared text" in captured.err

    (project / "settings.py").write_text("new shape\n", encoding="utf-8")
    recorded = record_contract_adoption(state, project)

    assert recorded == "0.89.0"
    assert state.project.adopted_contract_steps == [project_step_version_key(step)]


def test_confirmation_records_only_verified_and_informational_steps(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The confirmation stops recording a mechanical step it did not write."""
    steps = (
        _temporary_step("fixture-managed", "managed"),
        _temporary_step("fixture-manual", "manual", contains="new shape"),
        _temporary_step("fixture-informational", "informational"),
    )
    monkeypatch.setattr(_contract_vintage, "load_declared_project_steps", lambda: steps)
    project = tmp_path / "example"
    project.mkdir()
    (project / "settings.py").write_text("new shape\n", encoding="utf-8")
    state = _state("0.87.0", modules=())

    first = _contract_vintage.apply_contract_adoption(
        state, project_path=project, mechanical_classes=frozenset()
    )

    assert first is not None
    assert not first.complete
    assert first.outstanding_steps == ("fixture-managed",)
    assert set(state.project.adopted_contract_steps or ()) == {
        project_step_version_key(steps[1]),
        project_step_version_key(steps[2]),
    }
    assert state.project.project_contract == "0.87.0"

    second = _contract_vintage.apply_contract_adoption(state, project_path=project)

    assert second is not None
    assert second.complete
    assert set(state.project.adopted_contract_steps or ()) == {
        project_step_version_key(step) for step in steps
    }
    assert state.project.project_contract == "0.89.0"


def test_confirmation_records_no_step_without_the_tenant_lane(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Acceptance: an incomplete tenant lane makes the flag record nothing."""
    step = next(
        declared_step
        for declared_step in load_project_contract_vintage().steps
        if declared_step.id == "sa486-tenant-isolation-lane-v3"
    )
    monkeypatch.setattr(
        _contract_vintage,
        "load_declared_project_steps",
        lambda: (step,),
    )
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    workflow = project / ".github" / "workflows" / "ci.yml"
    workflow.write_text("jobs:\n  test:\n    runs-on: ubuntu-24.04\n", encoding="utf-8")
    state = _state("0.89.0", modules=("orgs",))

    # The flag proceeds but records nothing for the incomplete lane.
    record_contract_adoption(state, project)

    captured = capsys.readouterr()
    assert "sa486-tenant-isolation-lane-v3" in captured.err
    assert "does not contain the declared text" in captured.err
    assert state.project.adopted_contract_steps == []

    # Every lane target is verified, not just the CI job.
    (project / "tests" / "conftest.py").unlink()
    workflow.write_text(
        "jobs:\n  tenant-isolation:\n    runs-on: ubuntu-24.04\n",
        encoding="utf-8",
    )
    record_contract_adoption(state, project)
    missing_tests = capsys.readouterr()
    assert "tests/conftest.py" in missing_tests.err
    assert "target is missing" in missing_tests.err
    assert state.project.adopted_contract_steps == []

    (project / "tests" / "conftest.py").write_text(
        'TENANT_ISOLATION_REQUIRED_ENV_VAR = "QS_REQUIRE_TENANT_ISOLATION"\n',
        encoding="utf-8",
    )

    # The former bulk confirmation could record the id without the lane.  An
    # already-adopted id is re-verified, so the missing lane is rejected on a
    # later operation too (F-001).
    recorded_state = _state(
        "0.90.0",
        modules=("orgs",),
        adopted_steps=(step.id,),
    )
    workflow.write_text("jobs: {}\n", encoding="utf-8")
    with pytest.raises(click.ClickException):
        record_contract_adoption(recorded_state, project)
    with pytest.raises(click.ClickException):
        enforce_contract_vintage(
            recorded_state,
            {},
            operation="'quickscale deploy railway'",
            acknowledged=False,
            project_path=project,
        )

    workflow.write_text(
        "jobs:\n  tenant-isolation:\n    runs-on: ubuntu-24.04\n",
        encoding="utf-8",
    )
    record_contract_adoption(state, project)

    assert project_step_version_key(step) in (
        state.project.adopted_contract_steps or ()
    )
    enforce_contract_vintage(
        recorded_state,
        {},
        operation="'quickscale deploy railway'",
        acknowledged=False,
        project_path=project,
    )


@pytest.mark.parametrize(
    "step_id",
    [
        "sa486-tenant-isolation-lane-v3",
        "sa320c-project-blocks",
    ],
)
def test_recorded_tenant_lane_steps_are_reverified(
    step_id: str,
    tmp_path: Path,
) -> None:
    """A recorded tenant-lane or project-block step id cannot hide a missing lane."""
    step = next(
        declared_step
        for declared_step in load_project_contract_vintage().steps
        if declared_step.id == step_id
    )
    state = _state("0.89.0", modules=("orgs",), adopted_steps=(step_id,))
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    workflow = project / ".github" / "workflows" / "ci.yml"
    workflow.write_text("jobs: {}\n", encoding="utf-8")

    with pytest.raises(click.ClickException):
        enforce_contract_vintage(
            state,
            {},
            operation="'quickscale apply'",
            acknowledged=False,
            project_steps=(step,),
            project_path=project,
        )

    workflow.write_text("jobs:\n  tenant-isolation:\n", encoding="utf-8")
    enforce_contract_vintage(
        state,
        {},
        operation="'quickscale apply'",
        acknowledged=False,
        project_steps=(step,),
        project_path=project,
    )


def test_confirmation_flag_proceeds_without_recording_a_failed_target(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The flag may proceed for one invocation but never records the failure."""
    project = tmp_path / "example"
    project.mkdir()
    (project / "settings.py").write_text("old shape\n", encoding="utf-8")
    step = _temporary_step("fixture-manual", "manual", contains="new shape")
    monkeypatch.setattr(
        _contract_vintage, "load_declared_project_steps", lambda: (step,)
    )
    state = _state("0.89.0", modules=())

    enforce_contract_vintage(
        state,
        {},
        operation="'quickscale apply'",
        acknowledged=True,
        project_steps=(step,),
        confirming=True,
        project_path=project,
    )

    assert state.project.adopted_contract_steps == []
    recorded = record_contract_adoption(state, project)
    assert recorded == "0.89.0"
    assert state.project.adopted_contract_steps == []


def test_record_contract_adoption_keeps_consolidated_state_authoritative(
    tmp_path: Path,
) -> None:
    """Recording must not re-activate legacy read-through import."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=())
    ProjectStateManager(project).save_state(_state("0.87.0", modules=()))
    ProjectStateManager(project).save_managed_file_hashes(
        {"example/settings/modules.py": "abc123"}
    )
    before = ProjectStateManager(project).load_state()
    assert before is not None
    assert before.managed_files == {}

    record_contract_adoption(before, project)

    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.project.project_contract == "0.91.0"
    assert reloaded.managed_files == {}


def test_locked_apply_path_records_confirmation_on_no_delta(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The provenance-repair no-delta path records under the lock."""
    _write_declared_content_checks(tmp_path, package="example", modules=("orgs",))
    state = _state("0.87.0")
    StateManager(tmp_path).save(state)
    ctx = SimpleNamespace(
        output_path=tmp_path,
        existing_state=state,
        qs_config=SimpleNamespace(
            modules={"orgs": object()},
            project=SimpleNamespace(package="example"),
        ),
        delta=SimpleNamespace(has_changes=False),
        has_pending_post_embed_recovery=False,
        confirm_contract_adoption=True,
    )
    handle_delta = Mock()
    execute_locked = Mock()
    regenerate = Mock(return_value=True)
    repair = Mock()

    monkeypatch.setattr(_context, "_refresh_context_after_lock", Mock())
    monkeypatch.setattr(_split_refs, "_validate_split_ref_override_coverage", Mock())
    monkeypatch.setattr(
        _context_provenance, "_attempt_provenance_repair_if_needed", repair
    )
    monkeypatch.setattr(_context, "_handle_delta_and_existing_state", handle_delta)
    monkeypatch.setattr(_steps, "_execute_apply_steps_locked", execute_locked)
    monkeypatch.setattr(_context, "_regenerate_managed_wiring_for_apply", regenerate)

    _steps._execute_apply_steps(ctx, False, True, True)

    assert handle_delta.call_count == 1
    assert handle_delta.call_args.kwargs["has_pending_adoption"] is True
    repair.assert_called_once_with(ctx, defer_save=True)
    assert execute_locked.call_count == 0
    regenerate.assert_called_once_with(ctx, ["orgs"])
    reloaded = ProjectStateManager(tmp_path).load_state()
    assert reloaded is not None
    assert reloaded.project.adopted_contract_steps == list(_RECORDED_STEP_KEYS)


def test_deploy_confirm_contract_adoption_records(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Deploy records the confirmed adoption after its preflight."""
    state = _state("0.90.0", modules=())
    _write_declared_content_checks(tmp_path, package="example", modules=())
    StateManager(tmp_path).save(state)
    _write_iac_service(tmp_path, "example")
    manager = Mock()
    manager.load_state.return_value = state
    first_step = Mock()

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        _project_state_manager, "ProjectStateManager", Mock(return_value=manager)
    )
    monkeypatch.setattr(_deploy_steps, "_check_uncommitted_changes_step", first_step)
    monkeypatch.setattr(_deploy_steps, "_verify_railway_files_step", Mock())
    monkeypatch.setattr(_deploy_steps, "_verify_dependencies_step", Mock())
    monkeypatch.setattr(_deploy_steps, "_check_poetry_lock_step", Mock())
    monkeypatch.setattr(_deploy_steps, "_ensure_railway_cli_step", Mock())
    monkeypatch.setattr(_deploy_steps, "_ensure_railway_auth_step", Mock())
    monkeypatch.setattr(_deploy_steps, "_init_railway_project_step", Mock())
    monkeypatch.setattr(
        _deploy_steps, "_app_service_exists_step", Mock(return_value=False)
    )
    monkeypatch.setattr(
        _deploy_steps, "_setup_postgres_step", Mock(return_value="Postgres")
    )
    monkeypatch.setattr(_deploy_steps, "_create_app_service_step", Mock())
    monkeypatch.setattr(
        _deploy_service_config, "_existing_service_variables", Mock(return_value={})
    )
    monkeypatch.setattr(_deploy_steps, "_link_database_step", Mock(return_value=True))
    monkeypatch.setattr(
        _deploy_steps, "_generate_domain_step", Mock(return_value="example.test")
    )
    monkeypatch.setattr(_deploy_service_config, "_configure_env_vars_step", Mock())
    monkeypatch.setattr(
        _deploy_service_config, "_refuse_unbootable_service_configuration", Mock()
    )
    monkeypatch.setattr(
        _deploy_service_config,
        "_apply_service_settings_step",
        Mock(return_value=Mock()),
    )
    monkeypatch.setattr(
        _deploy_service_config,
        "_prove_railway_target",
        Mock(return_value=Mock()),
    )
    monkeypatch.setattr(_deploy_service_config, "_deploy_app_step", Mock())
    monkeypatch.setattr(
        _deploy_service_config, "_verify_deployment_step", Mock(return_value=True)
    )
    monkeypatch.setattr(_deploy_service_config, "_display_summary", Mock())

    result = CliRunner().invoke(
        deployment_commands.railway,
        ["--project-name", "example", "--confirm-contract-adoption"],
    )

    assert result.exit_code == 0
    assert first_step.call_count == 1
    reloaded = ProjectStateManager(tmp_path).load_state()
    assert reloaded is not None
    mechanical_ids = {
        step.id
        for step in load_project_contract_vintage().steps
        if step.step_class in MECHANICAL_CONTRACT_STEP_CLASSES
    }
    assert reloaded.project.adopted_contract_steps == [
        project_step_version_key(step)
        for step in load_project_contract_vintage().steps
        if step.id in _ACTIVE_STEP_IDS
        and step.id not in mechanical_ids
        and step.id not in _SEALED_STEP_IDS
    ]
    # Deploy rewrites no managed file or region, so those steps stay behind
    # and the vintage does not advance until an apply/update writes them.
    assert reloaded.project.project_contract == "0.90.0"


def _run_deploy_with_lock_repair(
    monkeypatch: pytest.MonkeyPatch,
    project: Path,
    *,
    repaired_version: str,
    extra_args: tuple[str, ...] = (),
    comment: str = "",
) -> tuple[object, Mock]:
    """Invoke deploy with every Railway step stubbed except the vintage gates."""
    _write_iac_service(project, "example")

    def _repair(**_kwargs: object) -> bytes:
        content = (
            comment
            + f'[[package]]\nname = "quickscale-core"\nversion = "{repaired_version}"\n'
            f'[[package]]\nname = "quickscale-ui"\nversion = "{repaired_version}"\n'
        ).encode()
        (project / "poetry.lock").write_bytes(content)
        return content

    cli_step = Mock()
    monkeypatch.chdir(project)
    monkeypatch.setattr(_deploy_steps, "_check_uncommitted_changes_step", Mock())
    monkeypatch.setattr(_deploy_steps, "_verify_railway_files_step", Mock())
    monkeypatch.setattr(_deploy_steps, "_verify_dependencies_step", Mock())
    monkeypatch.setattr(
        _deploy_steps, "_check_poetry_lock_step", Mock(side_effect=_repair)
    )
    monkeypatch.setattr(_deploy_steps, "_ensure_railway_cli_step", cli_step)
    monkeypatch.setattr(_deploy_steps, "_ensure_railway_auth_step", Mock())
    monkeypatch.setattr(_deploy_steps, "_init_railway_project_step", Mock())
    monkeypatch.setattr(
        _deploy_steps, "_app_service_exists_step", Mock(return_value=False)
    )
    monkeypatch.setattr(
        _deploy_steps, "_setup_postgres_step", Mock(return_value="Postgres")
    )
    monkeypatch.setattr(_deploy_steps, "_create_app_service_step", Mock())
    monkeypatch.setattr(
        _deploy_service_config, "_existing_service_variables", Mock(return_value={})
    )
    monkeypatch.setattr(_deploy_steps, "_link_database_step", Mock(return_value=True))
    monkeypatch.setattr(
        _deploy_steps, "_generate_domain_step", Mock(return_value="example.test")
    )
    monkeypatch.setattr(_deploy_service_config, "_configure_env_vars_step", Mock())
    monkeypatch.setattr(
        _deploy_service_config, "_refuse_unbootable_service_configuration", Mock()
    )
    monkeypatch.setattr(
        _deploy_service_config,
        "_apply_service_settings_step",
        Mock(return_value=Mock()),
    )
    monkeypatch.setattr(
        _deploy_service_config,
        "_prove_railway_target",
        Mock(return_value=Mock()),
    )
    monkeypatch.setattr(_deploy_service_config, "_deploy_app_step", Mock())
    monkeypatch.setattr(
        _deploy_service_config, "_verify_deployment_step", Mock(return_value=True)
    )
    monkeypatch.setattr(_deploy_service_config, "_display_summary", Mock())
    result = CliRunner().invoke(
        deployment_commands.railway,
        ["--project-name", "example", *extra_args],
    )
    return result, cli_step


def test_deploy_refuses_a_lock_repair_that_breaks_package_proof(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """An approved repair to an uninstalled version refuses before Railway setup."""
    project = tmp_path / "example"
    project.mkdir()
    _write_lockstep_pins(project)
    state = _state("0.90.0", modules=(), adopted_steps=_ACTIVE_STEP_IDS)
    StateManager(project).save(state)
    state_bytes = (project / ".quickscale" / "state.yml").read_bytes()

    result, cli_step = _run_deploy_with_lock_repair(
        monkeypatch, project, repaired_version="0.91.1"
    )

    assert result.exit_code != 0, result.output
    assert cli_step.call_count == 0
    assert "does not match locked version" in result.output
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_bytes


def test_deploy_confirm_refuses_before_recording_a_broken_repair(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Confirmation never records against the pre-repair lock."""
    project = tmp_path / "example"
    project.mkdir()
    _write_lockstep_pins(project)
    state = _state("0.90.0", modules=(), adopted_steps=_ACTIVE_STEP_IDS)
    StateManager(project).save(state)
    state_bytes = (project / ".quickscale" / "state.yml").read_bytes()

    result, cli_step = _run_deploy_with_lock_repair(
        monkeypatch,
        project,
        repaired_version="0.91.1",
        extra_args=("--confirm-contract-adoption",),
    )

    assert result.exit_code != 0, result.output
    assert cli_step.call_count == 0
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_bytes


def test_deploy_admits_a_lock_repair_that_preserves_package_proof(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A repair that preserves the effective proof reaches Railway setup."""
    project = tmp_path / "example"
    project.mkdir()
    _write_lockstep_pins(project)
    state = _state("0.90.0", modules=(), adopted_steps=_ACTIVE_STEP_IDS)
    StateManager(project).save(state)

    result, cli_step = _run_deploy_with_lock_repair(
        monkeypatch, project, repaired_version="0.91.0", comment="# repaired lock\n"
    )

    assert result.exit_code == 0, result.output
    assert cli_step.call_count == 1


def test_retired_sa321_recording_is_inert() -> None:
    """A project that recorded the retired step sees no drift or refusal for it."""
    result = check_contract_vintage(
        "0.90.0",
        {},
        project_steps=load_project_contract_vintage().steps,
        adopted_steps=(*_DECLARED_STEP_IDS, "sa321-production-deploy-contract"),
    )

    assert result["project_steps_behind"] == []
    assert "sa321-production-deploy-contract" not in json.dumps(result)


def test_record_confirmed_adoption_reuses_a_caller_held_lock(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A caller's single admission acquisition records adoption without re-acquiring."""
    state = _state("0.87.0", modules=())
    _write_declared_content_checks(tmp_path, package="example", modules=())
    StateManager(tmp_path).save(state)
    lock = _advisory_lock.AdvisoryLock(tmp_path, operation="deploy")
    lock.acquire()
    try:
        result = _contract_vintage.record_confirmed_adoption(
            tmp_path, operation="deploy", lock=lock
        )
        assert result.state is not None
        assert result.written_state_bytes is not None
    finally:
        lock.release()


def test_record_confirmed_adoption_refuses_an_unheld_lock(tmp_path: Path) -> None:
    """A lock object that was never acquired cannot authorize the adoption write."""
    lock = _advisory_lock.AdvisoryLock(tmp_path, operation="deploy")

    with pytest.raises(click.ClickException, match="not held"):
        _contract_vintage.record_confirmed_adoption(
            tmp_path, operation="deploy", lock=lock
        )


def test_record_confirmed_adoption_refuses_a_lock_for_another_project(
    tmp_path: Path,
) -> None:
    """A lock acquired for another project cannot authorize this adoption write."""
    other = tmp_path / "other"
    other.mkdir()
    lock = _advisory_lock.AdvisoryLock(other, operation="deploy")
    lock.acquire()
    try:
        with pytest.raises(click.ClickException, match="different project"):
            _contract_vintage.record_confirmed_adoption(
                tmp_path, operation="deploy", lock=lock
            )
    finally:
        lock.release()


def test_record_confirmed_adoption_refuses_another_lock_name(
    tmp_path: Path,
) -> None:
    """Only this project's shared state lock can authorize the adoption write."""
    StateManager(tmp_path).save(_state("0.87.0", modules=()))
    lock = _advisory_lock.AdvisoryLock(tmp_path, operation="deploy", name="other")
    lock.acquire()
    try:
        with pytest.raises(click.ClickException, match="shared state lock"):
            _contract_vintage.record_confirmed_adoption(
                tmp_path, operation="deploy", lock=lock
            )
    finally:
        lock.release()


def test_record_confirmed_adoption_refuses_a_replaced_acquisition(
    tmp_path: Path,
) -> None:
    """A cleared or replaced lock path refuses the adoption before any write."""
    StateManager(tmp_path).save(_state("0.87.0", modules=()))
    lock = _advisory_lock.AdvisoryLock(tmp_path, operation="deploy")
    lock.acquire()
    try:
        (tmp_path / ".quickscale" / "state.lock").unlink()
        with pytest.raises(click.ClickException, match="no longer owns"):
            _contract_vintage.record_confirmed_adoption(
                tmp_path, operation="deploy", lock=lock
            )
    finally:
        lock.release()

    reloaded = ProjectStateManager(tmp_path).load_state()
    assert reloaded is not None
    assert not reloaded.project.adopted_contract_steps


def test_record_confirmed_adoption_refuses_changed_expected_state(
    tmp_path: Path,
) -> None:
    """The adoption write refuses state bytes other than the admitted ones."""
    StateManager(tmp_path).save(_state("0.87.0", modules=()))
    admitted = (tmp_path / ".quickscale" / "state.yml").read_bytes()
    (tmp_path / ".quickscale" / "state.yml").write_text(
        "changed: true\n", encoding="utf-8"
    )
    lock = _advisory_lock.AdvisoryLock(tmp_path, operation="deploy")
    lock.acquire()
    try:
        with pytest.raises(click.ClickException, match="project state changed"):
            _contract_vintage.record_confirmed_adoption(
                tmp_path,
                operation="deploy",
                lock=lock,
                expected_state_bytes=admitted,
                verify_state_bytes=True,
            )
    finally:
        lock.release()


def test_record_confirmed_adoption_refuses_state_changed_during_the_write(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A state edit between the pre-check and the save refuses at the save boundary."""
    StateManager(tmp_path).save(_state("0.87.0", modules=()))
    admitted = (tmp_path / ".quickscale" / "state.yml").read_bytes()
    _write_declared_content_checks(tmp_path, package="example", modules=())
    real_load = ProjectStateManager.load_state

    def _load_then_edit(manager: ProjectStateManager):
        state = real_load(manager)
        (tmp_path / ".quickscale" / "state.yml").write_text(
            "changed: true\n", encoding="utf-8"
        )
        return state

    monkeypatch.setattr(ProjectStateManager, "load_state", _load_then_edit)
    lock = _advisory_lock.AdvisoryLock(tmp_path, operation="deploy")
    lock.acquire()
    try:
        with pytest.raises(
            click.ClickException, match="before the contract adoption was saved"
        ):
            _contract_vintage.record_confirmed_adoption(
                tmp_path,
                operation="deploy",
                lock=lock,
                expected_state_bytes=admitted,
                verify_state_bytes=True,
            )
    finally:
        lock.release()
    captured = capsys.readouterr()
    assert "Recorded generated-project contract steps" not in (
        captured.out + captured.err
    )


def test_confirmation_flag_help_states_each_command_scope() -> None:
    """The flag help names the per-step record and the failing-target behavior."""
    for command in (apply_command.apply, _module_update.update):
        result = CliRunner().invoke(command, ["--help"])
        assert result.exit_code == 0, result.output
        help_text = " ".join(result.output.split())
        assert "Proceed for this invocation" in help_text
        assert (
            "record only the generated-project contract steps whose check passes"
            in help_text
        )
        assert "stays unrecorded and is named" in help_text
        assert "'quickscale status' lists" in help_text

    deploy = CliRunner().invoke(deployment_commands.railway, ["--help"])
    assert deploy.exit_code == 0, deploy.output
    deploy_help = " ".join(deploy.output.split())
    assert "Record the generated-project contract steps that verify" in deploy_help
    assert "stays unrecorded and is named" in deploy_help
    assert "rewrites no managed file or region" in deploy_help
    assert "apply or update" in deploy_help


def test_apply_refuses_before_normalizing_config(tmp_path: Path) -> None:
    project = tmp_path / "example"
    project.mkdir()
    StateManager(project).save(_state(None, modules=("auth",)))
    config_path = project / "quickscale.yml"
    original_config = """\
version: "1"
project:
  slug: example
  package: example
  theme: showcase_react
modules:
  auth:
docker:
  start: false
"""
    config_path.write_text(original_config)

    result = CliRunner().invoke(
        apply_command.apply,
        [str(config_path), "--no-modules", "--no-docker"],
    )

    assert result.exit_code == 1
    # An unknown legacy contract keeps the named-step refusal.
    assert "unadopted contract requirements remain" in result.output
    assert config_path.read_text() == original_config
    assert "Added required module config" not in result.output


def test_status_uses_shipped_vintage_for_old_embedded_manifest(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    project = tmp_path / "example"
    project.mkdir()
    StateManager(project).save(_state("0.87.0", modules=("billing",)))
    embedded_module = project / "modules" / "billing"
    embedded_module.mkdir(parents=True)
    (embedded_module / "module.yml").write_text('name: billing\nversion: "0.87.0"\n')
    monkeypatch.chdir(project)

    result = CliRunner().invoke(status_command.status, ["--json"])

    assert result.exit_code == 0
    diagnostics = json.loads(result.output)["drift"]["contract_vintage"]
    assert diagnostics["project_contract"] == "0.87.0"
    # The installed billing sealed step is behind; the blog sealed step is
    # inapplicable while blog is not installed, so it is not counted.
    absent_sealed = [
        step_id
        for step_id in _SEALED_STEP_IDS
        if _STEP_BY_ID[step_id].content_check is not None
        and _STEP_BY_ID[step_id].content_check.requires_modules[0] != "billing"
    ]
    assert diagnostics["project_steps_behind_count"] == len(_DECLARED_STEP_IDS) - len(
        absent_sealed
    )
    assert diagnostics["modules_behind_count"] == 1
    assert diagnostics["modules_behind"][0]["module"] == "billing"
    assert diagnostics["modules_behind"][0]["minimum"] == "0.89.0"


def test_status_reports_adopted_steps_as_satisfied(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Status must consult the recorded ids, not just the version."""
    project = tmp_path / "example"
    project.mkdir()
    StateManager(project).save(
        _state("0.89.0", modules=(), adopted_steps=_DECLARED_STEP_IDS)
    )
    monkeypatch.chdir(project)

    result = CliRunner().invoke(status_command.status, ["--json"])

    assert result.exit_code == 0
    diagnostics = json.loads(result.output)["drift"]["contract_vintage"]
    # The declared count includes every active step; the census above
    # excludes only the inapplicable sealed step from the behind list.
    assert diagnostics["project_step_count"] == len(
        active_contract_steps(load_project_contract_vintage().steps, "0.89.0", "0.90.0")
    )
    assert diagnostics["project_steps_behind_count"] == 0


def test_status_reports_a_recorded_step_whose_check_now_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Status surfaces drift in an already-recorded manual step."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    StateManager(project).save(
        _state("0.89.0", modules=("orgs",), adopted_steps=_RECORDED_STEP_IDS)
    )
    (project / "Makefile").write_text(".DEFAULT_GOAL := help\n", encoding="utf-8")
    monkeypatch.chdir(project)

    result = CliRunner().invoke(status_command.status, ["--json"])

    assert result.exit_code == 0, result.output
    diagnostics = json.loads(result.output)["drift"]["contract_vintage"]
    assert diagnostics["content_check_failure_count"] >= 1
    assert {
        "id": "sa486-tenant-isolation-lane-v3",
        "targets": [
            {
                "path": "Makefile",
                "reason": "target does not contain the declared text",
            }
        ],
    } in diagnostics["content_check_failures"]

    text_result = CliRunner().invoke(status_command.status, [])

    assert text_result.exit_code == 0, text_result.output
    assert "Recorded steps failing their content check" in text_result.output
    assert "sa486-tenant-isolation-lane-v3" in text_result.output
    assert "Makefile" in text_result.output


def _adoption_only_apply_context(
    tmp_path: Path,
    *,
    modules: tuple[str, ...] = ("orgs",),
) -> SimpleNamespace:
    """Build the pre-lock context an adoption-only apply run sees."""
    state = _state("0.90.0", modules=modules)
    StateManager(tmp_path).save(state)
    return SimpleNamespace(
        existing_state=state,
        qs_config=SimpleNamespace(
            modules={module: object() for module in modules},
            project=SimpleNamespace(package="example"),
        ),
        delta=SimpleNamespace(has_changes=False),
        output_path=tmp_path,
        has_pending_post_embed_recovery=False,
    )


def _patch_apply_preflight(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    context: SimpleNamespace,
) -> Mock:
    """Patch the apply preflight and return the execute-steps spy."""
    execute = Mock()
    config_path = tmp_path / "quickscale.yml"
    config_path.write_text("version: '1'\n")

    monkeypatch.setattr(
        _context, "_resolve_apply_preflight", Mock(return_value=context.output_path)
    )
    monkeypatch.setattr(_context, "_prepare_apply_context", Mock(return_value=context))
    monkeypatch.setattr(_split_refs, "_validate_split_ref_override_coverage", Mock())
    monkeypatch.setattr(_generation, "_display_config_summary", Mock())
    monkeypatch.setattr(
        _context_provenance,
        "_provenance_repair_might_be_needed",
        Mock(return_value=False),
    )
    monkeypatch.setattr(_context, "_refresh_context_after_lock", Mock())
    monkeypatch.setattr(_steps, "_execute_apply_steps", execute)
    return execute


def test_apply_confirm_contract_adoption_regenerates_then_records_without_config_change(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """An unchanged configuration adopts by regenerating wiring."""
    context = _adoption_only_apply_context(tmp_path)
    _write_declared_content_checks(tmp_path, package="example", modules=("orgs",))
    execute = _patch_apply_preflight(monkeypatch, tmp_path, context)
    regenerate = Mock(return_value=True)
    monkeypatch.setattr(_context, "_regenerate_managed_wiring_for_apply", regenerate)

    result = CliRunner().invoke(
        apply_command.apply,
        [str(tmp_path / "quickscale.yml"), "--confirm-contract-adoption"],
    )

    assert result.exit_code == 0
    assert execute.call_count == 0
    regenerate.assert_called_once_with(context, ["orgs"])
    reloaded = ProjectStateManager(tmp_path).load_state()
    assert reloaded is not None
    assert reloaded.project.project_contract == "0.91.0"
    assert reloaded.project.adopted_contract_steps == [
        *_ACTIVE_ORGS_STEP_KEYS,
        _ORGS_VINTAGE_KEY,
    ]


def test_apply_confirm_contract_adoption_records_regenerated_wiring_hashes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The adoption's own regeneration must not read back as drift."""
    context = _adoption_only_apply_context(tmp_path)
    _write_declared_content_checks(tmp_path, package="example", modules=("orgs",))
    _patch_apply_preflight(monkeypatch, tmp_path, context)
    monkeypatch.setattr(
        _context, "_regenerate_managed_wiring_for_apply", Mock(return_value=True)
    )
    package_dir = tmp_path / "example"
    (package_dir / "settings").mkdir(parents=True, exist_ok=True)
    (package_dir / "settings" / "modules.py").write_text(
        "MODULE_SETTINGS_SCHEMA = {}\n"
    )
    (package_dir / "urls_modules.py").write_text("MODULE_URLPATTERNS = []\n")
    _write_declared_content_checks(tmp_path, package="example", modules=("orgs",))

    result = CliRunner().invoke(
        apply_command.apply,
        [str(tmp_path / "quickscale.yml"), "--confirm-contract-adoption"],
    )

    assert result.exit_code == 0, result.output
    reloaded_state = StateManager(tmp_path).load()
    assert reloaded_state is not None
    expected = compute_file_hashes(
        tmp_path,
        ["example/settings/modules.py", "example/urls_modules.py"],
    )
    assert expected
    assert {
        path: reloaded_state.managed_files[path].hash for path in expected
    } == expected


def test_apply_adoption_aborts_when_configuration_changes_under_lock(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A concurrent apply must not be overwritten from a stale desired snapshot."""
    project_dir = tmp_path / "Project A"
    project_dir.mkdir()
    config_path = project_dir / "quickscale.yml"
    config_path.write_text("version: '1'\n")
    context = _adoption_only_apply_context(tmp_path)
    _write_declared_content_checks(tmp_path, package="example", modules=("orgs",))
    execute = _patch_apply_preflight(monkeypatch, tmp_path, context)
    regenerate = Mock(return_value=True)
    monkeypatch.setattr(_context, "_regenerate_managed_wiring_for_apply", regenerate)

    def _refresh(ctx: object) -> None:
        ctx.delta = SimpleNamespace(has_changes=True)

    monkeypatch.setattr(_context, "_refresh_context_after_lock", _refresh)

    result = CliRunner().invoke(
        apply_command.apply,
        [str(config_path), "--confirm-contract-adoption"],
    )

    assert result.exit_code != 0
    assert execute.call_count == 0
    regenerate.assert_not_called()
    assert "Re-run the original command" in result.output
    assert "--confirm-contract-adoption" not in result.output
    reloaded = ProjectStateManager(tmp_path).load_state()
    assert reloaded is not None
    assert reloaded.project.adopted_contract_steps == []


def test_apply_mechanical_retry_does_not_add_the_confirmation_flag(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A mechanical-only retry repeats the original command without the flag."""
    non_mechanical = tuple(
        step.id
        for step in load_project_contract_vintage().steps
        if step.step_class not in MECHANICAL_CONTRACT_STEP_CLASSES
    )
    state = _state("0.90.0", modules=(), adopted_steps=non_mechanical)
    StateManager(tmp_path).save(state)
    _write_lockstep_pins(tmp_path)
    context = SimpleNamespace(
        existing_state=state,
        qs_config=SimpleNamespace(
            modules={}, project=SimpleNamespace(package="example")
        ),
        delta=SimpleNamespace(has_changes=False),
        output_path=tmp_path,
        has_pending_post_embed_recovery=False,
    )
    _patch_apply_preflight(monkeypatch, tmp_path, context)

    def _refresh(ctx: object) -> None:
        ctx.delta = SimpleNamespace(has_changes=True)

    monkeypatch.setattr(_context, "_refresh_context_after_lock", _refresh)

    result = CliRunner().invoke(
        apply_command.apply,
        [str(tmp_path / "quickscale.yml")],
    )

    assert result.exit_code != 0
    assert "Re-run the original command" in result.output
    assert "--confirm-contract-adoption" not in result.output
    reloaded = ProjectStateManager(tmp_path).load_state()
    assert reloaded is not None
    assert reloaded.project.adopted_contract_steps == list(non_mechanical)


def test_adoption_records_hashes_without_dropping_legacy_module_tracking(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A pre-consolidation project keeps its legacy tracking through adoption."""
    context = _adoption_only_apply_context(tmp_path)
    _write_declared_content_checks(tmp_path, package="example", modules=("orgs",))
    legacy_state = QuickScaleState(
        version="1",
        project=ProjectState(
            slug="example",
            package="example",
            theme="showcase_react",
        ),
        modules={"orgs": ModuleState(name="orgs", version="0.89.0")},
    )
    StateManager(tmp_path).save(legacy_state)
    state_manager = ProjectStateManager(tmp_path)
    legacy_config = ModuleConfig(default_remote="https://example.com/r.git")
    legacy_config.modules["orgs"] = ModuleInfo(
        prefix="modules/orgs",
        branch="splits/orgs-module",
        installed_version="0.89.0",
        installed_at="2026-09-01",
    )
    state_manager.save_config(legacy_config)
    state_manager.save_managed_file_hashes({"example/settings/modules.py": "oldhash"})

    _patch_apply_preflight(monkeypatch, tmp_path, context)
    monkeypatch.setattr(
        _context, "_regenerate_managed_wiring_for_apply", Mock(return_value=True)
    )
    package_dir = tmp_path / "example"
    (package_dir / "settings").mkdir(parents=True, exist_ok=True)
    (package_dir / "settings" / "modules.py").write_text("SCHEMA = {}\n")
    (package_dir / "urls_modules.py").write_text("PATTERNS = []\n")
    _write_declared_content_checks(tmp_path, package="example", modules=("orgs",))

    result = CliRunner().invoke(
        apply_command.apply,
        [str(tmp_path / "quickscale.yml"), "--confirm-contract-adoption"],
    )

    assert result.exit_code == 0, result.output
    reloaded = ProjectStateManager(tmp_path).load_state()
    assert reloaded is not None
    assert reloaded.modules["orgs"].prefix == "modules/orgs"
    assert reloaded.modules["orgs"].branch == "splits/orgs-module"
    assert reloaded.modules["orgs"].installed_at == "2026-09-01"
    expected = compute_file_hashes(
        tmp_path,
        ["example/settings/modules.py", "example/urls_modules.py"],
    )
    assert expected
    assert {path: reloaded.managed_files[path].hash for path in expected} == expected


def test_record_confirmed_adoption_defers_when_the_delta_appears_under_lock(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A concurrent apply that lands under the lock is not overwritten."""
    context = _adoption_only_apply_context(tmp_path)
    _write_declared_content_checks(tmp_path, package="example", modules=("orgs",))
    regenerate = Mock(return_value=True)
    monkeypatch.setattr(_context, "_regenerate_managed_wiring_for_apply", regenerate)

    def _refresh(ctx: object) -> None:
        ctx.delta = SimpleNamespace(has_changes=True)

    monkeypatch.setattr(_context, "_refresh_context_after_lock", _refresh)

    assert _context._record_adoption(context) is None
    regenerate.assert_not_called()
    reloaded = ProjectStateManager(tmp_path).load_state()
    assert reloaded is not None
    assert reloaded.project.adopted_contract_steps == []


def test_apply_confirm_contract_adoption_not_recorded_when_regeneration_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A failed managed-wiring regeneration must not record an adoption."""
    context = _adoption_only_apply_context(tmp_path)
    _write_declared_content_checks(tmp_path, package="example", modules=("orgs",))
    _patch_apply_preflight(monkeypatch, tmp_path, context)
    monkeypatch.setattr(
        _context, "_regenerate_managed_wiring_for_apply", Mock(return_value=False)
    )
    record = Mock()
    monkeypatch.setattr(_contract_vintage, "record_contract_adoption", record)

    result = CliRunner().invoke(
        apply_command.apply,
        [str(tmp_path / "quickscale.yml"), "--confirm-contract-adoption"],
    )

    assert result.exit_code != 0
    record.assert_not_called()
    reloaded = ProjectStateManager(tmp_path).load_state()
    assert reloaded is not None
    assert reloaded.project.project_contract == "0.90.0"
    assert reloaded.project.adopted_contract_steps == []


def test_status_keeps_unknown_orphan_as_drift(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    project = tmp_path / "example"
    project.mkdir()
    StateManager(project).save(_state("0.89.0", modules=("auth",)))
    orphan_module = project / "modules" / "mystery"
    orphan_module.mkdir(parents=True)
    (orphan_module / "module.yml").write_text('name: mystery\nversion: "0.89.0"\n')
    monkeypatch.chdir(project)

    result = CliRunner().invoke(status_command.status, ["--json"])

    assert result.exit_code == 0
    filesystem_drift = json.loads(result.output)["drift"]["filesystem_drift"]
    assert filesystem_drift["missing_modules"] == ["auth"]
    assert filesystem_drift["orphaned_modules"] == ["mystery"]


@pytest.mark.parametrize(
    ("project_contract", "adopted_steps", "acknowledged", "expected_exit"),
    [
        ("0.87.0", (), False, 1),
        (None, (), False, 1),
        ("0.90.0", (), True, 0),
        # A mid-cycle generation shares 0.89.0 but never adopted the steps.
        ("0.89.0", (), False, 1),
        # The recorded confirmation covers the project steps and orgs' id.
        ("0.90.0", _RECORDED_STEP_IDS, False, 0),
    ],
)
def test_update_enforces_vintage_before_module_mutation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    project_contract: str | None,
    adopted_steps: tuple[str, ...],
    acknowledged: bool,
    expected_exit: int,
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_lockstep_pins(tmp_path)
    _write_declared_content_checks(tmp_path, package="example", modules=("orgs",))
    state = _state(project_contract, adopted_steps=adopted_steps)
    manager = Mock()
    manager.load_state.return_value = state
    update_module = Mock(
        return_value=_ModuleUpdateTarget(
            "auth", "0.89.0", "splits/auth-module", "a" * 40
        )
    )
    lock = Mock()

    monkeypatch.setattr(_module_shared, "_validate_update_environment", Mock())
    monkeypatch.setattr(
        _project_state_manager, "ProjectStateManager", Mock(return_value=manager)
    )
    monkeypatch.setattr(_module_shared, "_warn_version_drift_for_update", Mock())
    monkeypatch.setattr(
        _module_shared, "_validate_module_readiness", Mock(return_value=True)
    )
    monkeypatch.setattr(
        _module_update_flow,
        "enforce_shipped_contract_vintage",
        lambda current_state, module_names, **kwargs: enforce_contract_vintage(
            current_state,
            {"orgs": _orgs_manifest()},
            operation=kwargs["operation"],
            acknowledged=kwargs["acknowledged"],
        ),
    )
    monkeypatch.setattr(_module_update, "_update_single_module", update_module)
    monkeypatch.setattr(
        _module_update, "_resolve_pre_update_head", lambda path: "b" * 40
    )
    monkeypatch.setattr(
        "quickscale_cli.commands._module_embed._sync_module_dependencies",
        lambda *args, **kwargs: True,
    )
    monkeypatch.setattr(
        _module_update_io,
        "_regenerate_and_record_managed_wiring",
        lambda *args, **kwargs: (True, "regenerated"),
    )
    monkeypatch.setattr(
        _module_update_io,
        "_commit_module_update_set",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(_advisory_lock, "AdvisoryLock", Mock(return_value=lock))
    monkeypatch.setattr("click.confirm", Mock(return_value=True))

    args = ["--no-preview"]
    if acknowledged:
        args.append("--acknowledge-contract-vintage")
    result = CliRunner().invoke(_module_update.update, args)

    assert result.exit_code == expected_exit
    assert update_module.call_count == (1 if expected_exit == 0 else 0)
    if expected_exit:
        assert "Cannot run 'quickscale update'" in result.output
        # Known pre-floor versions get the instruction; an unknown legacy
        # contract keeps the named-step refusal.
        assert (
            "below the direct-upgrade floor 0.90.0" in result.output
            or "generated project (sa192-shared-design)" in result.output
        )


@pytest.mark.parametrize(
    ("project_contract", "adopted_steps", "has_state", "acknowledged", "expected_exit"),
    [
        ("0.87.0", (), True, False, 1),
        (None, (), True, False, 1),
        ("0.90.0", (), True, True, 0),
        ("0.89.0", (), True, False, 1),
        ("0.90.0", _RECORDED_STEP_IDS, True, False, 0),
        (None, (), False, False, 0),
    ],
)
def test_apply_enforces_vintage_before_execution(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
    project_contract: str | None,
    adopted_steps: tuple[str, ...],
    has_state: bool,
    acknowledged: bool,
    expected_exit: int,
) -> None:
    state = _state(project_contract, adopted_steps=adopted_steps) if has_state else None
    context = SimpleNamespace(
        existing_state=state,
        qs_config=SimpleNamespace(modules={"orgs": object()}),
        delta=SimpleNamespace(has_changes=True),
        output_path=tmp_path,
        has_pending_post_embed_recovery=False,
    )
    execute = Mock()
    config_path = tmp_path / "quickscale.yml"
    config_path.write_text("version: '1'\n")

    monkeypatch.setattr(
        _context, "_resolve_apply_preflight", Mock(return_value=context.output_path)
    )
    monkeypatch.setattr(_context, "_prepare_apply_context", Mock(return_value=context))
    monkeypatch.setattr(
        _contract_vintage,
        "enforce_shipped_contract_vintage",
        lambda current_state, module_names, **kwargs: enforce_contract_vintage(
            current_state,
            {"orgs": _orgs_manifest()},
            operation=kwargs["operation"],
            acknowledged=kwargs["acknowledged"],
        ),
    )
    monkeypatch.setattr(
        _context_contract,
        "enforce_shipped_contract_vintage",
        lambda current_state, module_names, **kwargs: enforce_contract_vintage(
            current_state,
            {"orgs": _orgs_manifest()},
            operation=kwargs["operation"],
            acknowledged=kwargs["acknowledged"],
        ),
    )
    monkeypatch.setattr(_split_refs, "_validate_split_ref_override_coverage", Mock())
    monkeypatch.setattr(_generation, "_display_config_summary", Mock())
    monkeypatch.setattr(
        _context_provenance,
        "_provenance_repair_might_be_needed",
        Mock(return_value=False),
    )
    monkeypatch.setattr(_context, "_handle_delta_and_existing_state", Mock())
    monkeypatch.setattr(_generation, "_check_output_directory", Mock())
    monkeypatch.setattr(_apply_support, "_confirm_apply", Mock(return_value=False))
    monkeypatch.setattr(_steps, "_execute_apply_steps", execute)

    args = [str(config_path)]
    if acknowledged:
        args.append("--acknowledge-contract-vintage")
    result = CliRunner().invoke(apply_command.apply, args)

    assert result.exit_code == expected_exit
    assert execute.call_count == (1 if expected_exit == 0 else 0)
    if expected_exit:
        assert "Cannot run 'quickscale apply'" in result.output
        assert (
            "below the direct-upgrade floor 0.90.0" in result.output
            or "generated project (sa192-shared-design)" in result.output
        )


@pytest.mark.parametrize(
    ("project_contract", "adopted_steps", "has_state", "acknowledged", "expected_exit"),
    [
        ("0.87.0", (), True, False, 1),
        (None, (), True, False, 1),
        ("0.90.0", (), True, True, 0),
        ("0.89.0", (), True, False, 1),
        ("0.90.0", _DECLARED_STEP_IDS, True, False, 0),
        (None, (), False, False, 0),
    ],
)
def test_deploy_enforces_vintage_before_preflight(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    project_contract: str | None,
    adopted_steps: tuple[str, ...],
    has_state: bool,
    acknowledged: bool,
    expected_exit: int,
) -> None:
    state = (
        _state(project_contract, modules=(), adopted_steps=adopted_steps)
        if has_state
        else None
    )
    manager = Mock()
    manager.load_state.return_value = state
    first_step = Mock()

    monkeypatch.chdir(tmp_path)
    _write_lockstep_pins(tmp_path)
    _write_iac_service(tmp_path, "example")
    monkeypatch.setattr(
        _project_state_manager, "ProjectStateManager", Mock(return_value=manager)
    )
    monkeypatch.setattr(_deploy_steps, "_check_uncommitted_changes_step", first_step)
    monkeypatch.setattr(_deploy_steps, "_verify_railway_files_step", Mock())
    monkeypatch.setattr(_deploy_steps, "_verify_dependencies_step", Mock())
    monkeypatch.setattr(_deploy_steps, "_check_poetry_lock_step", Mock())
    monkeypatch.setattr(_deploy_steps, "_ensure_railway_cli_step", Mock())
    monkeypatch.setattr(_deploy_steps, "_ensure_railway_auth_step", Mock())
    monkeypatch.setattr(_deploy_steps, "_init_railway_project_step", Mock())
    monkeypatch.setattr(
        _deploy_steps, "_app_service_exists_step", Mock(return_value=False)
    )
    monkeypatch.setattr(
        _deploy_steps, "_setup_postgres_step", Mock(return_value="Postgres")
    )
    monkeypatch.setattr(_deploy_steps, "_create_app_service_step", Mock())
    monkeypatch.setattr(
        _deploy_service_config, "_existing_service_variables", Mock(return_value={})
    )
    monkeypatch.setattr(_deploy_steps, "_link_database_step", Mock(return_value=True))
    monkeypatch.setattr(
        _deploy_steps, "_generate_domain_step", Mock(return_value="example.test")
    )
    monkeypatch.setattr(_deploy_service_config, "_configure_env_vars_step", Mock())
    monkeypatch.setattr(
        _deploy_service_config, "_refuse_unbootable_service_configuration", Mock()
    )
    monkeypatch.setattr(
        _deploy_service_config,
        "_apply_service_settings_step",
        Mock(return_value=Mock()),
    )
    monkeypatch.setattr(
        _deploy_service_config,
        "_prove_railway_target",
        Mock(return_value=Mock()),
    )
    monkeypatch.setattr(_deploy_service_config, "_deploy_app_step", Mock())
    monkeypatch.setattr(
        _deploy_service_config, "_verify_deployment_step", Mock(return_value=True)
    )
    monkeypatch.setattr(_deploy_service_config, "_display_summary", Mock())

    args = ["--project-name", "example"]
    if acknowledged:
        args.append("--acknowledge-contract-vintage")
    result = CliRunner().invoke(deployment_commands.railway, args)

    assert result.exit_code == expected_exit
    assert first_step.call_count == (1 if expected_exit == 0 else 0)
    if expected_exit:
        expected_contract = project_contract or "unknown (legacy project)"
        assert (
            f"Cannot run 'quickscale deploy railway': project contract"
            f" {expected_contract} is below the direct-upgrade floor 0.90.0."
            in result.output
            or "unadopted contract requirements remain." in result.output
        )


def _classified_step(step_id: str, step_class: str) -> ProjectContractStep:
    return ProjectContractStep(
        id=step_id,
        minimum="0.89.0",
        title=f"Temporary {step_class} step",
        step_class=step_class,
        manual_adoption_steps=["Temporary adoption step"],
    )


@pytest.mark.parametrize("step_class", ["managed", "region"])
def test_mechanical_steps_do_not_block_a_deterministic_write(
    step_class: str,
) -> None:
    """Apply/update may run when only a managed/region step is behind."""
    enforce_contract_vintage(
        _state("0.89.0", modules=()),
        {},
        operation="'quickscale apply'",
        acknowledged=False,
        project_steps=(_classified_step("fixture-temporary", step_class),),
        allow_mechanical_steps=True,
    )


def test_failed_manual_step_still_blocks_a_plain_run(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A manual step whose check fails keeps blocking a plain run."""
    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            _state("0.89.0", modules=()),
            {},
            operation="'quickscale apply'",
            acknowledged=False,
            project_steps=(_classified_step("fixture-temporary", "manual"),),
            allow_mechanical_steps=True,
            records_verified_steps=True,
        )
    assert "fixture-temporary" in capsys.readouterr().err


def test_informational_step_does_not_block_a_plain_run() -> None:
    """Informational steps auto-record, so they never block a plain run."""
    enforce_contract_vintage(
        _state("0.89.0", modules=()),
        {},
        operation="'quickscale apply'",
        acknowledged=False,
        project_steps=(_classified_step("fixture-temporary", "informational"),),
        allow_mechanical_steps=True,
        records_verified_steps=True,
    )


def test_mechanical_adoption_records_managed_region_and_informational_steps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The automatic path records informational but never an unverified manual step."""
    steps = (
        _classified_step("fixture-managed", "managed"),
        _classified_step("fixture-region", "region"),
        _classified_step("fixture-informational", "informational"),
        _classified_step("fixture-manual", "manual"),
    )
    monkeypatch.setattr(_contract_vintage, "load_declared_project_steps", lambda: steps)
    state = _state("0.89.0", modules=())

    adoption = _contract_vintage.apply_contract_adoption(
        state, step_classes=MECHANICAL_CONTRACT_STEP_CLASSES
    )

    assert state.project.project_contract == "0.89.0"
    assert state.project.adopted_contract_steps == [
        project_step_version_key(steps[0]),
        project_step_version_key(steps[1]),
        project_step_version_key(steps[2]),
    ]
    assert adoption is not None
    assert adoption.recorded_steps == (
        "fixture-managed",
        "fixture-region",
        "fixture-informational",
    )


def _seed_finalize_journal(project: Path) -> None:
    """Give a direct finalize call the transaction every production run has."""
    _module_update_journal._write_update_journal(
        project,
        pre_update_head="b" * 40,
        targets=(
            _ModuleUpdateTarget("social", "0.90.0", "splits/social-module", "a" * 40),
        ),
    )


def _write_core_pin(project: Path, pin: str) -> None:
    """Write a project lockstep pin the package-step tests can vary.

    The UI pin, resolved lock entries, and fake project interpreter are
    written at the same pin floor, so the effective state agrees with
    the declared bounds unless a test varies a source itself.
    """
    (project / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        f'quickscale-core = "{pin}"\n'
        f'quickscale-ui = "{pin}"\n',
        encoding="utf-8",
    )
    _write_effective_pin_state(project)


def _write_lockstep_pins(project: Path, version: str = "0.91.0") -> None:
    """Write matching core and UI lockstep pins for completed-state fixtures."""
    major, minor, *_ = version.split(".")
    pin = f">={version},<{major}.{int(minor) + 1}.0"
    (project / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        f'quickscale-core = "{pin}"\n'
        f'quickscale-ui = "{pin}"\n',
        encoding="utf-8",
    )
    _write_effective_pin_state(project)


def _package_step(step_id: str = "fixture-package") -> ProjectContractStep:
    return ProjectContractStep(
        id=step_id,
        minimum="0.89.0",
        title="Temporary package step",
        step_class="package",
        manual_adoption_steps=["Update the QuickScale dependency to this release."],
        package_minimum="0.90.0",
    )


def test_package_step_records_from_the_lockstep_pin_without_the_flag(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Acceptance: a package-only fix records from the installed pin."""
    steps = (_package_step(),)
    monkeypatch.setattr(_contract_vintage, "load_declared_project_steps", lambda: steps)
    _write_core_pin(tmp_path, ">=0.90.0,<0.91.0")
    state = _state("0.89.0", modules=())

    enforce_contract_vintage(
        state,
        {},
        operation="'quickscale apply'",
        acknowledged=False,
        project_steps=steps,
        allow_mechanical_steps=True,
        project_path=tmp_path,
    )
    adoption = _contract_vintage.apply_contract_adoption(
        state,
        step_classes=MECHANICAL_CONTRACT_STEP_CLASSES,
        project_path=tmp_path,
    )

    assert adoption is not None
    assert adoption.recorded_steps == ("fixture-package",)
    assert state.project.adopted_contract_steps == [project_step_version_key(steps[0])]
    assert state.project.project_contract == "0.89.0"


def test_shipped_package_steps_record_from_the_pin(
    tmp_path: Path,
) -> None:
    """Acceptance: the shipped package steps record with no flag."""
    _write_core_pin(tmp_path, ">=0.90.0,<0.91.0")
    state = _state("0.89.0", modules=())

    adoption = _contract_vintage.apply_contract_adoption(
        state,
        step_classes=frozenset(),
        project_path=tmp_path,
    )

    assert adoption is not None
    assert {
        "sa334a-request-only-shell-routes",
        "sa334b-read-only-admin-union",
    } <= set(adoption.recorded_steps)
    assert _version_key("sa334a-request-only-shell-routes") in (
        state.project.adopted_contract_steps or ()
    )


def test_shipped_package_steps_stay_behind_on_the_old_pin(
    tmp_path: Path,
) -> None:
    """An 0.89.0 pin does not prove the 0.90.0 package fixes."""
    _write_core_pin(tmp_path, ">=0.89.0,<0.90.0")
    state = _state("0.89.0", modules=())

    adoption = _contract_vintage.apply_contract_adoption(
        state,
        step_classes=frozenset(),
        project_path=tmp_path,
    )

    assert adoption is not None
    adopted = state.project.adopted_contract_steps
    assert not _records_declared_id(adopted, "sa334a-request-only-shell-routes")
    assert not _records_declared_id(adopted, "sa334b-read-only-admin-union")


def test_package_step_stays_behind_on_an_older_pin(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An older lockstep pin proves nothing, with or without the flag."""
    steps = (_package_step(),)
    monkeypatch.setattr(_contract_vintage, "load_declared_project_steps", lambda: steps)
    _write_core_pin(tmp_path, ">=0.89.0,<0.90.0")
    state = _state("0.89.0", modules=())

    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            state,
            {},
            operation="'quickscale apply'",
            acknowledged=False,
            project_steps=steps,
            allow_mechanical_steps=True,
            project_path=tmp_path,
        )
    assert (
        "requires quickscale-core and quickscale-ui >= 0.90.0"
        in capsys.readouterr().err
    )

    adoption = _contract_vintage.apply_contract_adoption(
        state,
        step_classes=MECHANICAL_CONTRACT_STEP_CLASSES,
        project_path=tmp_path,
    )
    assert adoption is not None
    assert adoption.already_recorded
    assert state.project.adopted_contract_steps == []

    recorded = record_contract_adoption(state, tmp_path)
    assert recorded == "0.89.0"
    assert state.project.adopted_contract_steps == []


def test_informational_step_records_without_the_pin(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Informational steps auto-record; the pin proves only a package step."""
    steps = (
        _package_step(),
        _temporary_step("fixture-informational", "informational"),
    )
    monkeypatch.setattr(_contract_vintage, "load_declared_project_steps", lambda: steps)
    _write_core_pin(tmp_path, ">=0.89.0,<0.90.0")
    state = _state("0.89.0", modules=())

    adoption = _contract_vintage.apply_contract_adoption(
        state,
        step_classes=MECHANICAL_CONTRACT_STEP_CLASSES,
        project_path=tmp_path,
    )

    assert adoption is not None
    # The older pin proves nothing for the package step; informational records
    # regardless because it changes no runtime behavior.
    assert adoption.recorded_steps == ("fixture-informational",)
    assert state.project.adopted_contract_steps == [project_step_version_key(steps[1])]


def test_plain_enforce_refuses_a_package_step_it_cannot_establish(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A non-syncing preflight (deploy/no-delta shape) names the proof gap."""
    steps = (_package_step(),)
    monkeypatch.setattr(_contract_vintage, "load_declared_project_steps", lambda: steps)
    _write_lockstep_pins(tmp_path, version="0.90.0")
    _set_installed_versions(tmp_path, core="0.90.0", ui=None)
    state = _state("0.89.0", modules=())

    # The same run with a pending sync defers to the sync that installs.
    enforce_contract_vintage(
        state,
        {},
        operation="'quickscale apply'",
        acknowledged=False,
        project_steps=steps,
        allow_mechanical_steps=True,
        project_path=tmp_path,
        package_sync_pending=True,
    )
    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            state,
            {},
            operation="'quickscale deploy railway'",
            acknowledged=False,
            project_steps=steps,
            project_path=tmp_path,
        )
    err = capsys.readouterr().err
    assert "fixture-package" in err
    assert "quickscale-ui is not installed" in err


def test_no_delta_apply_refuses_a_package_step_missing_its_install(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A plain no-delta apply cannot establish the installed pair, so it refuses."""
    steps = (replace(_package_step(), minimum="0.90.0"),)
    monkeypatch.setattr(_contract_vintage, "load_declared_project_steps", lambda: steps)
    project = tmp_path / "example"
    project.mkdir()
    _write_lockstep_pins(project, version="0.90.0")
    _set_installed_versions(project, core="0.90.0", ui=None)
    state = _state("0.90.0", modules=())
    StateManager(project).save(state)

    result, execute = _run_no_delta_apply(monkeypatch, tmp_path, project, state)

    assert result.exit_code != 0, result.output
    assert execute.call_count == 0
    assert "fixture-package" in result.output
    assert "quickscale-ui is not installed" in result.output
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = set(reloaded.project.adopted_contract_steps or ())
    assert steps[0].id not in adopted
    assert project_step_version_key(steps[0]) not in adopted


def test_package_recording_waits_for_the_installed_versions(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Lock-only progress records nothing; the install then records the step."""
    steps = (_package_step(),)
    monkeypatch.setattr(_contract_vintage, "load_declared_project_steps", lambda: steps)
    _write_lockstep_pins(tmp_path, version="0.91.0")
    _set_installed_versions(tmp_path, core="0.90.0", ui="0.90.0")
    state = _state("0.89.0", modules=())

    adoption = _contract_vintage.apply_contract_adoption(
        state,
        step_classes=MECHANICAL_CONTRACT_STEP_CLASSES,
        project_path=tmp_path,
    )

    assert adoption is not None
    adopted = set(state.project.adopted_contract_steps or ())
    assert steps[0].id not in adopted
    assert project_step_version_key(steps[0]) not in adopted
    assert "does not match locked version" in adoption.failed_checks[0].reason

    _set_installed_versions(tmp_path, core="0.91.0", ui="0.91.0")
    adoption = _contract_vintage.apply_contract_adoption(
        state,
        step_classes=MECHANICAL_CONTRACT_STEP_CLASSES,
        project_path=tmp_path,
    )

    assert adoption is not None
    assert project_step_version_key(steps[0]) in (
        state.project.adopted_contract_steps or ()
    )


def test_recorded_package_proof_is_rechecked_at_the_same_vintage(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A recorded package step downgraded in place is not current satisfaction."""
    step = replace(_package_step(), minimum="0.90.0")
    monkeypatch.setattr(
        _contract_vintage, "load_declared_project_steps", lambda: (step,)
    )
    _write_lockstep_pins(tmp_path, version="0.91.0")
    _set_installed_versions(tmp_path, core="0.91.0", ui=None)
    state = _state("0.91.0", modules=("orgs",), adopted_steps=("fixture-package",))

    adoption = _contract_vintage.apply_contract_adoption(
        state,
        step_classes=frozenset(),
        project_path=tmp_path,
    )

    assert adoption is not None
    assert not adoption.complete
    assert adoption.outstanding_steps == ("fixture-package",)
    assert {failure.step_id for failure in adoption.failed_checks} == {
        "fixture-package"
    }
    assert state.project.adopted_contract_steps == ["fixture-package"]

    confirmed = _contract_vintage.apply_contract_adoption(state, project_path=tmp_path)
    assert confirmed is not None
    assert not confirmed.complete
    assert confirmed.outstanding_steps == ("fixture-package",)
    assert {failure.step_id for failure in confirmed.failed_checks} == {
        "fixture-package"
    }
    assert state.project.adopted_contract_steps == ["fixture-package"]
    # Completion was provisional only: the orgs module vintage token is not
    # minted while the recorded package proof is broken.
    assert not _records_declared_id(
        state.project.adopted_contract_steps, "sa221-orgs-check-id"
    )

    _set_installed_versions(tmp_path, core="0.91.0", ui="0.91.0")
    adoption = _contract_vintage.apply_contract_adoption(
        state,
        step_classes=frozenset(),
        project_path=tmp_path,
    )

    assert adoption is not None
    assert adoption.complete
    assert state.project.adopted_contract_steps == ["fixture-package"]

    confirmed = _contract_vintage.apply_contract_adoption(state, project_path=tmp_path)
    assert confirmed is not None
    assert confirmed.complete
    assert _ORGS_VINTAGE_KEY in (state.project.adopted_contract_steps or ())


def test_package_install_pending_covers_the_install_checkpoint(tmp_path: Path) -> None:
    """A resume at the lock/install step can still establish package proof."""
    from quickscale_core.apply import LedgerManager, RecoveryLedger, ResumeCheckpoint

    from quickscale_cli.commands._context_contract import package_install_pending

    project = tmp_path / "example"
    project.mkdir()
    assert not package_install_pending(
        project, delta_has_changes=False, has_pending_recovery=False
    )
    assert package_install_pending(
        project, delta_has_changes=True, has_pending_recovery=False
    )

    def _seed(resume_step_id: str) -> None:
        LedgerManager(project).save(
            RecoveryLedger(
                git_index_checkpoint="a" * 40,
                resume_checkpoint=ResumeCheckpoint(
                    resume_step_id=resume_step_id,
                    checkpoint_tree_id="a" * 40,
                ),
                first_provision=False,
            )
        )

    _seed("post-generation dependency and migration setup")
    assert package_install_pending(
        project, delta_has_changes=False, has_pending_recovery=True
    )
    _seed("docker startup")
    assert not package_install_pending(
        project, delta_has_changes=False, has_pending_recovery=True
    )


def test_update_finalize_reports_an_installed_version_mismatch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An acknowledged lock-only update reports the mismatch instead of recording."""
    project = tmp_path / "example"
    project.mkdir()
    _write_lockstep_pins(project)
    _set_installed_versions(project, core="0.90.0", ui="0.90.0")
    package_ids = {
        "sa334a-request-only-shell-routes",
        "sa334b-read-only-admin-union",
    }
    package_keys = {_version_key(step_id) for step_id in package_ids}
    adopted = tuple(
        step_id for step_id in _DECLARED_STEP_IDS if step_id not in package_ids
    )
    state = _state("0.89.0", modules=(), adopted_steps=adopted)

    monkeypatch.setattr(
        _module_embed, "_sync_module_dependencies", lambda *args, **kwargs: True
    )
    monkeypatch.setattr(
        _module_update_io, "_refresh_update_lockfile", lambda *args, **kwargs: True
    )
    monkeypatch.setattr(
        _module_update, "_regenerate_update_wiring", lambda *args, **kwargs: True
    )
    monkeypatch.setattr(
        _module_update_io, "_commit_module_update_set", lambda *args, **kwargs: None
    )

    _seed_finalize_journal(project)
    outcome = _module_update._finalize_update_set(
        project,
        state,
        [],
        confirm_contract_adoption=False,
        acknowledge_contract_vintage=True,
    )

    assert outcome.failed_modules == []
    err = capsys.readouterr().err
    assert "does not match locked version" in err
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = set(reloaded.project.adopted_contract_steps or ())
    assert not (package_ids | package_keys) & adopted

    _set_installed_versions(project, core="0.91.0", ui="0.91.0")
    adoption = _contract_vintage.apply_automatic_contract_adoption(reloaded, project)
    assert adoption is not None
    assert package_keys <= set(reloaded.project.adopted_contract_steps or ())


def test_post_write_gate_refuses_a_deferred_package_proof(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A plain delta apply stops before the destructive phase on proof failure."""
    step = replace(_package_step(), minimum="0.90.0", package_minimum="0.91.0")
    monkeypatch.setattr(
        _contract_vintage, "load_declared_project_steps", lambda: (step,)
    )
    (tmp_path / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        'quickscale-core = ">=0.90.0,<0.92.0"\n'
        'quickscale-ui = ">=0.90.0,<0.92.0"\n',
        encoding="utf-8",
    )
    _write_effective_pin_state(tmp_path)
    _set_installed_versions(tmp_path, core="0.90.0", ui="0.90.0")
    state = _state("0.90.0", modules=())

    with pytest.raises(click.ClickException, match="below package_minimum"):
        _contract_vintage.enforce_adoption_content(state, tmp_path)

    _set_installed_versions(tmp_path, core="0.91.0", ui="0.91.0")
    (tmp_path / "poetry.lock").write_text(
        '[[package]]\nname = "quickscale-core"\nversion = "0.91.0"\n'
        '[[package]]\nname = "quickscale-ui"\nversion = "0.91.0"\n',
        encoding="utf-8",
    )
    _contract_vintage.enforce_adoption_content(state, tmp_path)

    recorded_state = _state("0.90.0", modules=(), adopted_steps=("fixture-package",))
    _set_installed_versions(tmp_path, core="0.91.0", ui=None)
    with pytest.raises(click.ClickException, match="not installed"):
        _contract_vintage.enforce_adoption_content(recorded_state, tmp_path)
    assert recorded_state.project.adopted_contract_steps == ["fixture-package"]

    # An ordinary missing lock refuses even when the shell still carries
    # QS_SKIP_POETRY_LOCK=1; only a generation-recorded skip marker may
    # proceed lockless.
    (tmp_path / "poetry.lock").unlink()
    monkeypatch.setenv("QS_SKIP_POETRY_LOCK", "1")
    with pytest.raises(click.ClickException, match="poetry.lock is missing"):
        _contract_vintage.enforce_adoption_content(recorded_state, tmp_path)
    monkeypatch.delenv("QS_SKIP_POETRY_LOCK", raising=False)
    marker = tmp_path / ".quickscale" / "poetry-lock-skipped.lock"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("", encoding="utf-8")
    _contract_vintage.enforce_adoption_content(recorded_state, tmp_path)


def test_recorded_check_refuses_an_ordinary_missing_lock(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Deploy-shaped recorded enforcement distinguishes skip-lock from missing lock."""
    steps = (_package_step(),)
    monkeypatch.setattr(_contract_vintage, "load_declared_project_steps", lambda: steps)
    _write_lockstep_pins(tmp_path, version="0.90.0")
    (tmp_path / "poetry.lock").unlink()
    state = _state("0.89.0", modules=(), adopted_steps=("fixture-package",))

    # An inherited QS_SKIP_POETRY_LOCK=1 alone does not bind the exception:
    # only the generation-recorded skip marker may proceed lockless.
    monkeypatch.setenv("QS_SKIP_POETRY_LOCK", "1")
    with pytest.raises(click.ClickException, match="poetry.lock is missing"):
        enforce_contract_vintage(
            state,
            {},
            operation="'quickscale deploy railway'",
            acknowledged=False,
            project_steps=steps,
            project_path=tmp_path,
            check_recorded_package_proof=True,
        )
    monkeypatch.delenv("QS_SKIP_POETRY_LOCK", raising=False)
    marker = tmp_path / ".quickscale" / "poetry-lock-skipped.lock"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("", encoding="utf-8")
    enforce_contract_vintage(
        state,
        {},
        operation="'quickscale deploy railway'",
        acknowledged=False,
        project_steps=steps,
        project_path=tmp_path,
        check_recorded_package_proof=True,
    )


def test_no_delta_apply_completes_the_vintage_after_proof_repair(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A plain no-delta retry advances the vintage once every proof holds."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=())
    state = _state("0.90.0", modules=(), adopted_steps=_ACTIVE_STEP_IDS)
    StateManager(project).save(state)

    result, execute = _run_no_delta_apply(monkeypatch, tmp_path, project, state)

    assert result.exit_code == 0, result.output
    assert execute.call_count == 0
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.project.project_contract == "0.91.0"


def test_no_delta_apply_completes_writer_produced_mixed_ledger_idempotently(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A version-key adoption still reaches the no-delta proof-repair path."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=())
    active = active_contract_steps(
        load_project_contract_vintage().steps, "0.90.0", "0.90.0"
    )
    readme = next(
        step
        for step in active
        if step.id == "readme-railway-and-starter-guidance-merge"
    )
    base_tokens = [step.id for step in active if step.id != readme.id]
    state = _state("0.90.0", modules=(), adopted_steps=tuple(base_tokens))
    StateManager(project).save(state)
    _set_installed_versions(project, core="0.91.0", ui="0.90.0")
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    assert record_contract_adoption(loaded, project) == "0.90.0"
    mixed = ProjectStateManager(project).load_state()
    assert mixed is not None
    mixed_tokens = set(mixed.project.adopted_contract_steps or ())
    assert project_step_version_key(readme) in mixed_tokens
    assert readme.id not in mixed_tokens
    assert mixed.project.project_contract == "0.90.0"
    assert mixed.project.contract_version is None

    _set_installed_versions(project, core="0.91.0", ui="0.91.0")
    state_file = project / ".quickscale" / "state.yml"
    result, execute = _run_no_delta_apply(
        monkeypatch, tmp_path, project, mixed, real_hashes=True
    )

    assert result.exit_code == 0, result.output
    assert execute.call_count == 0
    completed = ProjectStateManager(project).load_state()
    assert completed is not None
    assert completed.project.project_contract == "0.91.0"
    assert completed.project.contract_version == "0.91.0"
    completed_bytes = state_file.read_bytes()

    retry, retry_execute = _run_no_delta_apply(
        monkeypatch, tmp_path, project, completed, real_hashes=True
    )
    assert retry.exit_code == 0, retry.output
    assert retry_execute.call_count == 0
    assert state_file.read_bytes() == completed_bytes


def test_no_delta_apply_keeps_completed_keyed_state_with_real_hashes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A covering scalar suppresses marker catch-up and repeated state writes."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    active = active_contract_steps(
        load_project_contract_vintage().steps, "0.90.0", "0.90.0"
    )
    tokens = [project_step_version_key(step) for step in active] + [_ORGS_VINTAGE_KEY]
    state = _state("0.90.0", modules=("orgs",), adopted_steps=tuple(tokens))
    state.project.contract_version = "0.91.0"
    _record_fixture_region_hashes(state, project)
    _record_fixture_analytics_hashes(state, project)
    StateManager(project).save(state)
    state_file = project / ".quickscale" / "state.yml"
    before = state_file.read_bytes()

    for _ in range(2):
        result, execute = _run_no_delta_apply(
            monkeypatch, tmp_path, project, state, real_hashes=True
        )
        assert result.exit_code == 0, result.output
        assert execute.call_count == 0
        assert state_file.read_bytes() == before


def test_no_delta_apply_skips_unsatisfiable_completion_refresh_until_proof_repair(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A blocked completion refresh waits until the package proof can pass."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    (project / "poetry.lock").unlink()
    marker = project / ".quickscale" / "poetry-lock-skipped.lock"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("", encoding="utf-8")
    active = active_contract_steps(
        load_project_contract_vintage().steps, "0.90.0", "0.90.0"
    )
    tokens = [project_step_version_key(step) for step in active] + [_ORGS_VINTAGE_KEY]
    state = _state("0.91.0", modules=("orgs",), adopted_steps=tuple(tokens))
    _record_fixture_region_hashes(state, project)
    _record_fixture_analytics_hashes(state, project)
    StateManager(project).save(state)
    state_file = project / ".quickscale" / "state.yml"
    before = state_file.read_bytes()
    regenerate = Mock(return_value=True)

    result, execute = _run_no_delta_apply(
        monkeypatch,
        tmp_path,
        project,
        state,
        regenerate=regenerate,
        real_hashes=True,
    )

    assert result.exit_code == 0, result.output
    assert execute.call_count == 0
    assert regenerate.call_count == 0
    assert state_file.read_bytes() == before

    _write_effective_pin_state(project)
    marker.unlink()
    repaired, repaired_execute = _run_no_delta_apply(
        monkeypatch,
        tmp_path,
        project,
        state,
        regenerate=regenerate,
        real_hashes=True,
    )

    assert repaired.exit_code == 0, repaired.output
    assert repaired_execute.call_count == 0
    assert regenerate.call_count == 1
    completed = ProjectStateManager(project).load_state()
    assert completed is not None
    assert completed.project.contract_version == "0.91.0"
    assert completed.project.project_contract == "0.91.0"


def test_no_delta_apply_acknowledged_uncredited_module_retries_byte_identically(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """An uncredited module vintage does not schedule endless completion work."""
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    active = active_contract_steps(
        load_project_contract_vintage().steps, "0.90.0", "0.90.0"
    )
    tokens = [project_step_version_key(step) for step in active]
    state = _state("0.90.0", modules=("orgs",), adopted_steps=tuple(tokens))
    StateManager(project).save(state)
    state_file = project / ".quickscale" / "state.yml"

    first, first_execute = _run_no_delta_apply(
        monkeypatch,
        tmp_path,
        project,
        state,
        extra_args=("--acknowledge-contract-vintage",),
        real_hashes=True,
    )

    assert first.exit_code == 0, first.output
    assert first_execute.call_count == 0
    assert "Recorded project_contract as 0.91.0." in first.output
    assert "completion scalar" not in first.output
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.project.project_contract == "0.91.0"
    assert reloaded.project.contract_version is None
    assert _ORGS_VINTAGE_KEY not in (reloaded.project.adopted_contract_steps or ())
    retry_bytes = state_file.read_bytes()
    regenerate = Mock(return_value=True)

    for _ in range(2):
        retry, retry_execute = _run_no_delta_apply(
            monkeypatch,
            tmp_path,
            project,
            reloaded,
            extra_args=("--acknowledge-contract-vintage",),
            regenerate=regenerate,
            real_hashes=True,
        )
        assert retry.exit_code == 0, retry.output
        assert retry_execute.call_count == 0
        assert state_file.read_bytes() == retry_bytes
    assert regenerate.call_count == 0


def _safety_witness_project(tmp_path: Path):
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    witness = project / "modules/orgs/src/quickscale_modules_orgs/_api_views.py"
    witness.write_text("# stale orgs api views\n", encoding="utf-8")
    active = active_contract_steps(
        load_project_contract_vintage().steps, "0.90.0", "0.90.0"
    )
    witness_step = next(
        step
        for step in active
        if step.content_check is not None
        and any(
            target.path.endswith("_api_views.py") and "modules/orgs/" in target.path
            for target in step.content_check.targets
        )
    )
    pending = next(
        step
        for step in active
        if step.step_class == "informational" and step.minimum == "0.91.0"
    )
    base_tokens = [
        project_step_version_key(step) for step in active if step.id != pending.id
    ] + [_ORGS_VINTAGE_KEY]
    state = _state("0.90.0", modules=("orgs",), adopted_steps=tuple(base_tokens))
    state.project.contract_version = "0.90.0"
    _record_fixture_region_hashes(state, project)
    _record_fixture_analytics_hashes(state, project)
    StateManager(project).save(state)
    return project, witness_step, pending, base_tokens, state


def test_no_delta_apply_refuses_recorded_safety_witness_before_adoption_write(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A stale recorded safety witness refuses before adoption fields change."""
    project, witness_step, _pending, base_tokens, state = _safety_witness_project(
        tmp_path
    )

    result, execute = _run_no_delta_apply(monkeypatch, tmp_path, project, state)

    assert result.exit_code != 0
    assert witness_step.id in result.output
    assert "_api_views.py" in result.output
    assert execute.call_count == 0
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.project.adopted_contract_steps == base_tokens
    assert reloaded.project.contract_version == "0.90.0"
    assert reloaded.project.project_contract == "0.90.0"


def test_no_delta_apply_acknowledge_proceeds_without_completion_advance(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Acknowledgement proceeds but holds completion below the failed witness."""
    project, witness_step, pending, base_tokens, state = _safety_witness_project(
        tmp_path
    )

    result, execute = _run_no_delta_apply(
        monkeypatch,
        tmp_path,
        project,
        state,
        extra_args=("--acknowledge-contract-vintage",),
    )

    assert result.exit_code == 0, result.output
    assert witness_step.id in result.output
    assert execute.call_count == 0
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert project_step_version_key(pending) in adopted
    assert set(base_tokens) <= set(adopted)
    assert reloaded.project.contract_version == "0.90.0"
    assert reloaded.project.project_contract == "0.90.0"
    state_file = project / ".quickscale" / "state.yml"
    retry_bytes = state_file.read_bytes()
    regenerate = Mock(return_value=True)

    for _ in range(2):
        retry, retry_execute = _run_no_delta_apply(
            monkeypatch,
            tmp_path,
            project,
            reloaded,
            extra_args=("--acknowledge-contract-vintage",),
            regenerate=regenerate,
            real_hashes=True,
        )
        assert retry.exit_code == 0, retry.output
        assert retry_execute.call_count == 0
        assert state_file.read_bytes() == retry_bytes
    assert regenerate.call_count == 0


def _run_no_delta_apply(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    project: Path,
    state: QuickScaleState,
    *,
    extra_args: tuple[str, ...] = (),
    regenerate=None,
    real_hashes: bool = False,
) -> tuple[object, Mock]:
    """Invoke apply against a no-delta project with command seams stubbed."""
    context = SimpleNamespace(
        existing_state=state,
        qs_config=SimpleNamespace(
            modules={}, project=SimpleNamespace(package="example")
        ),
        delta=SimpleNamespace(has_changes=False),
        output_path=project,
        has_pending_post_embed_recovery=False,
        confirm_contract_adoption="--confirm-contract-adoption" in extra_args,
        acknowledge_contract_vintage="--acknowledge-contract-vintage" in extra_args,
    )
    execute = Mock()
    config_path = tmp_path / "quickscale.yml"
    config_path.write_text("version: '1'\n")

    monkeypatch.setattr(
        _context, "_resolve_apply_preflight", Mock(return_value=project)
    )
    monkeypatch.setattr(_context, "_prepare_apply_context", Mock(return_value=context))
    if regenerate is None:
        regenerate = Mock(return_value=True)
    monkeypatch.setattr(_context, "_regenerate_managed_wiring_for_apply", regenerate)
    if not real_hashes:
        monkeypatch.setattr(_context, "_record_regenerated_wiring_hashes", Mock())
    monkeypatch.setattr(_split_refs, "_validate_split_ref_override_coverage", Mock())
    monkeypatch.setattr(_generation, "_display_config_summary", Mock())
    monkeypatch.setattr(
        _context_provenance,
        "_provenance_repair_might_be_needed",
        Mock(return_value=False),
    )
    monkeypatch.setattr(_context, "_refresh_context_after_lock", Mock())
    monkeypatch.setattr(_steps, "_execute_apply_steps", execute)

    result = CliRunner().invoke(apply_command.apply, [str(config_path), *extra_args])
    return result, execute


def test_no_delta_apply_repairs_a_stale_kit_stylesheet(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A stale kit stamp reaches the no-delta regeneration and check passes."""
    project = tmp_path / "example"
    project.mkdir()
    (project / "quickscale.yml").write_text("version: '1'\n", encoding="utf-8")
    _write_lockstep_pins(project)
    _write_declared_content_checks(project, package="example", modules=())
    stylesheet = project / KIT_STYLES_RELATIVE_PATH
    stylesheet.parent.mkdir(parents=True, exist_ok=True)
    stylesheet.write_text(render_kit_styles("0.0.0-stale"), encoding="utf-8")
    state = _state("0.90.0", modules=(), adopted_steps=_DECLARED_STEP_IDS)
    StateManager(project).save(state)

    monkeypatch.setattr(
        _check_command, "_installed_kit_version", lambda _project_path: _CORE_VERSION
    )
    monkeypatch.chdir(project)
    stale_check = CliRunner().invoke(_check_command.check, [])
    assert stale_check.exit_code == 1, stale_check.output
    assert "managed UI kit stylesheet is out of date" in stale_check.output

    regenerated: list[object] = []

    def _regenerate(ctx: object, embedded_modules: list[str]) -> bool:
        regenerated.append(ctx)
        stylesheet.write_text(render_kit_styles(), encoding="utf-8")
        return True

    result, execute = _run_no_delta_apply(
        monkeypatch, tmp_path, project, state, regenerate=_regenerate
    )

    assert result.exit_code == 0, result.output
    assert execute.call_count == 0
    assert len(regenerated) == 1
    assert parse_kit_styles_stamp(stylesheet.read_text(encoding="utf-8")) == (
        _CORE_VERSION
    )

    check_result = CliRunner().invoke(_check_command.check, [])

    assert check_result.exit_code == 0, check_result.output
    assert "UI kit stylesheet stamp matches" in check_result.output


def test_plain_apply_records_all_verified_steps_without_a_flag(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Acceptance: a project whose checks all pass records with no flag."""
    project = tmp_path / "example"
    project.mkdir()
    _write_core_pin(project, ">=0.91.0,<0.92.0")
    _write_declared_content_checks(project, package="example", modules=())
    state = _state("0.90.0", modules=())
    StateManager(project).save(state)

    result, execute = _run_no_delta_apply(monkeypatch, tmp_path, project, state)

    assert result.exit_code == 0, result.output
    assert execute.call_count == 0
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert set(reloaded.project.adopted_contract_steps or ()) == set(_ACTIVE_STEP_KEYS)
    assert reloaded.project.project_contract == "0.91.0"


def _manual_pair() -> tuple[ProjectContractStep, ProjectContractStep]:
    # Declared at the direct-upgrade floor so the pair stays active for a
    # baseline project; pre-floor synthetic steps retire at the floor.
    return (
        replace(
            _temporary_step("fixture-manual-pass", "manual", contains="present"),
            minimum="0.90.0",
        ),
        replace(
            _temporary_step("fixture-manual-fail", "manual", contains="new shape"),
            minimum="0.90.0",
        ),
    )


def test_apply_flag_records_only_passing_steps_and_names_the_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Acceptance: the flag proceeds and leaves an unchanged target unrecorded."""
    passing, failing = _manual_pair()
    monkeypatch.setattr(
        _contract_vintage, "load_declared_project_steps", lambda: (passing, failing)
    )
    project = tmp_path / "example"
    project.mkdir()
    (project / "settings.py").write_text("present\n", encoding="utf-8")
    state = _state("0.90.0", modules=())
    StateManager(project).save(state)

    result, _ = _run_no_delta_apply(
        monkeypatch,
        tmp_path,
        project,
        state,
        extra_args=("--confirm-contract-adoption",),
    )

    assert result.exit_code == 0, result.output
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.project.adopted_contract_steps == [
        project_step_version_key(passing)
    ]
    assert "fixture-manual-fail" in result.output
    assert "settings.py" in result.output
    assert "does not contain the declared text" in result.output


def test_acknowledged_apply_proceeds_without_recording_the_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The acknowledgement flag keeps its one-invocation bypass after writes."""
    passing, failing = _manual_pair()
    monkeypatch.setattr(
        _contract_vintage, "load_declared_project_steps", lambda: (passing, failing)
    )
    project = tmp_path / "example"
    project.mkdir()
    (project / "settings.py").write_text("present\n", encoding="utf-8")
    state = _state("0.90.0", modules=())
    StateManager(project).save(state)

    result, _ = _run_no_delta_apply(
        monkeypatch,
        tmp_path,
        project,
        state,
        extra_args=("--acknowledge-contract-vintage",),
    )

    assert result.exit_code == 0, result.output
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.project.adopted_contract_steps == [
        project_step_version_key(passing)
    ]


def test_automatic_recording_requires_the_check_to_pass_now(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A deferred preflight check is not proof until its write lands."""
    step = ProjectContractStep(
        id="fixture-module-source",
        minimum="0.89.0",
        title="Adopt the module source marker",
        step_class="manual",
        manual_adoption_steps=["Adopt the module source marker."],
        content_check=ContractContentCheck(
            targets=(
                ContentCheckTarget(
                    path="modules/social/services.py",
                    contains="fixed marker",
                ),
            )
        ),
    )
    monkeypatch.setattr(
        _contract_vintage, "load_declared_project_steps", lambda: (step,)
    )
    project = tmp_path / "example"
    project.mkdir()
    source = project / "modules" / "social" / "services.py"
    source.parent.mkdir(parents=True)
    source.write_text("old marker\n", encoding="utf-8")
    state = _state("0.89.0", modules=())

    adoption = _contract_vintage.apply_contract_adoption(
        state,
        step_classes=MECHANICAL_CONTRACT_STEP_CLASSES,
        project_path=project,
    )

    assert adoption is not None
    assert adoption.recorded_steps == ()
    assert state.project.adopted_contract_steps == []
    assert {failure.step_id for failure in adoption.failed_checks} == {
        "fixture-module-source"
    }

    source.write_text("fixed marker\n", encoding="utf-8")
    adoption = _contract_vintage.apply_contract_adoption(
        state,
        step_classes=MECHANICAL_CONTRACT_STEP_CLASSES,
        project_path=project,
    )

    assert adoption is not None
    assert adoption.recorded_steps == ("fixture-module-source",)
    assert state.project.adopted_contract_steps == [project_step_version_key(step)]


def test_adopted_region_check_defers_to_the_pending_region_refresh(
    tmp_path: Path,
) -> None:
    """A checked modified region refreshes with no flag."""
    from quickscale_core.generator.project_blocks import (
        render_project_block_content,
        sync_project_block_regions,
    )

    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("orgs",))
    makefile = project / "Makefile"
    makefile.write_text(
        "# QuickScale module make targets (managed)\n"
        "STALE := 1\n"
        "# End QuickScale module make targets\n",
        encoding="utf-8",
    )
    state = _state(
        "0.90.0",
        modules=("orgs",),
        adopted_steps=(*_DECLARED_STEP_IDS, "sa221-orgs-check-id"),
    )

    # The adopted tenant-lane check no longer verifies its Makefile target, but
    # the pending region render supplies the text, so the preflight defers.
    enforce_shipped_contract_vintage(
        state,
        ("orgs",),
        operation="'quickscale apply'",
        acknowledged=False,
        project_path=project,
        writes_managed_files=True,
        records_verified_steps=True,
    )

    content = render_project_block_content(["orgs"], {}, package_name="example")
    sync_project_block_regions(project, content)
    assert "test-tenant-isolation:" in makefile.read_text(encoding="utf-8")
    _contract_vintage.enforce_adoption_content(state, project)


def test_post_write_gate_honors_the_one_invocation_flags(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Both operator flags keep their promised bypass through execution."""
    enforce = Mock()
    monkeypatch.setattr(_context, "_enforce_adoption_content", enforce)

    _context._enforce_post_write_adoption(SimpleNamespace(output_path=tmp_path))
    assert enforce.call_count == 1

    _context._enforce_post_write_adoption(
        SimpleNamespace(output_path=tmp_path, confirm_contract_adoption=True)
    )
    assert enforce.call_count == 1

    _context._enforce_post_write_adoption(
        SimpleNamespace(output_path=tmp_path, acknowledge_contract_vintage=True)
    )
    assert enforce.call_count == 1


def test_update_automatic_recording_does_not_persist_a_failed_target(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Update records only the steps its pull actually proves."""
    step = ProjectContractStep(
        id="fixture-update-manual",
        minimum="0.89.0",
        title="Adopt the module source marker",
        step_class="manual",
        manual_adoption_steps=["Adopt the module source marker."],
        content_check=ContractContentCheck(
            targets=(
                ContentCheckTarget(
                    path="modules/social/services.py",
                    contains="fixed marker",
                ),
            )
        ),
    )
    monkeypatch.setattr(
        _contract_vintage, "load_declared_project_steps", lambda: (step,)
    )
    project = tmp_path / "example"
    project.mkdir()
    source = project / "modules" / "social" / "services.py"
    source.parent.mkdir(parents=True)
    source.write_text("old marker\n", encoding="utf-8")
    state = _state("0.89.0", modules=())

    monkeypatch.setattr(
        _module_embed, "_sync_module_dependencies", lambda *args, **kwargs: True
    )
    monkeypatch.setattr(
        _module_update_io, "_refresh_update_lockfile", lambda *args, **kwargs: True
    )
    monkeypatch.setattr(
        _module_update, "_regenerate_update_wiring", lambda *args, **kwargs: True
    )
    monkeypatch.setattr(
        _module_update_io, "_commit_module_update_set", lambda *args, **kwargs: None
    )

    _seed_finalize_journal(project)
    outcome = _module_update._finalize_update_set(
        project, state, [], confirm_contract_adoption=False
    )

    assert outcome.failed_modules == []
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = set(reloaded.project.adopted_contract_steps or ())
    assert step.id not in adopted
    assert project_step_version_key(step) not in adopted


def test_plain_apply_blocks_on_a_failing_manual_target(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A failing manual target blocks a plain run and records nothing."""
    passing, failing = _manual_pair()
    monkeypatch.setattr(
        _contract_vintage, "load_declared_project_steps", lambda: (passing, failing)
    )
    project = tmp_path / "example"
    project.mkdir()
    (project / "settings.py").write_text("present\n", encoding="utf-8")
    state = _state("0.90.0", modules=())
    StateManager(project).save(state)

    result, _ = _run_no_delta_apply(monkeypatch, tmp_path, project, state)

    assert result.exit_code != 0
    assert "fixture-manual-fail" in result.output
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert not reloaded.project.adopted_contract_steps


def test_apply_adopts_managed_steps_without_a_confirmation_flag(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A generated project adopts managed steps through apply's own write."""
    from quickscale_core.generator.generator import ProjectGenerator
    from quickscale_core.project_state_hashes import detect_managed_region_drift

    monkeypatch.setenv("QS_SKIP_POETRY_LOCK", "1")
    project = tmp_path / "example"
    ProjectGenerator(theme="showcase_react", selected_modules=[]).generate(
        "example", project
    )
    # Generation skipped the lock for speed; write the effective lock and
    # installed state a locked generation would have produced.
    _write_effective_pin_state(project)

    managed_ids = {
        step.id
        for step in load_project_contract_vintage().steps
        if step.step_class in MECHANICAL_CONTRACT_STEP_CLASSES
    }
    adopted = tuple(
        step_id for step_id in _DECLARED_STEP_IDS if step_id not in managed_ids
    )
    state = _state("0.90.0", modules=(), adopted_steps=adopted)
    StateManager(project).save(state)

    # Make both mechanical classes observably stale before apply.
    managed_file = project / "frontend" / "src" / "quickscaleSources.css"
    managed_file.write_text("/* stale managed content */\n")
    makefile = project / "Makefile"
    makefile.write_text(
        makefile.read_text().replace(
            "# End QuickScale module make targets",
            "STALE := 1\n# End QuickScale module make targets",
        )
    )

    context = SimpleNamespace(
        existing_state=state,
        qs_config=SimpleNamespace(
            modules={}, project=SimpleNamespace(package="example")
        ),
        delta=SimpleNamespace(has_changes=False),
        output_path=project,
        has_pending_post_embed_recovery=False,
    )
    execute = Mock()
    config_path = tmp_path / "quickscale.yml"
    config_path.write_text("version: '1'\n")

    monkeypatch.setattr(
        _context, "_resolve_apply_preflight", Mock(return_value=project)
    )
    monkeypatch.setattr(_context, "_prepare_apply_context", Mock(return_value=context))
    monkeypatch.setattr(_split_refs, "_validate_split_ref_override_coverage", Mock())
    monkeypatch.setattr(_generation, "_display_config_summary", Mock())
    monkeypatch.setattr(
        _context_provenance,
        "_provenance_repair_might_be_needed",
        Mock(return_value=False),
    )
    monkeypatch.setattr(_context, "_refresh_context_after_lock", Mock())
    monkeypatch.setattr(_steps, "_execute_apply_steps", execute)

    result = CliRunner().invoke(apply_command.apply, [str(config_path)])

    assert result.exit_code == 0, result.output
    assert execute.call_count == 0
    assert managed_file.read_text() != "/* stale managed content */\n"
    assert "STALE := 1" not in makefile.read_text()
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    # Every previously recorded token stays; the run records the active
    # mechanical step and never mints the retired managed ids.
    retired_managed_ids = {
        step.id
        for step in load_project_contract_vintage().steps
        if step.step_class in MECHANICAL_CONTRACT_STEP_CLASSES
        and parse_version_tuple(step.minimum) < parse_version_tuple("0.90.0")
    }
    active_managed = [
        step
        for step in active_contract_steps(
            load_project_contract_vintage().steps, "0.90.0", "0.90.0"
        )
        if step.step_class in MECHANICAL_CONTRACT_STEP_CLASSES
    ]
    expected = (set(_DECLARED_STEP_IDS) - managed_ids - retired_managed_ids) | {
        project_step_version_key(step) for step in active_managed
    }
    assert set(reloaded.project.adopted_contract_steps or ()) == expected
    assert reloaded.project.project_contract == "0.91.0"
    assert reloaded.managed_regions
    assert detect_managed_region_drift(project, reloaded.managed_regions) == []
    assert "Recorded generated-project contract steps" in result.output


def test_apply_records_package_only_pending_steps_without_the_flag(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A no-delta apply records a pin-proven package step."""
    project = tmp_path / "example"
    project.mkdir()
    _write_lockstep_pins(project)
    package_ids = {
        "quality-refactor-core-runtime",
        "runtime-logging-redaction-split",
    }
    package_keys = {_version_key(step_id) for step_id in package_ids}
    adopted = tuple(
        step_id for step_id in _DECLARED_STEP_IDS if step_id not in package_ids
    )
    state = _state("0.90.0", modules=(), adopted_steps=adopted)
    StateManager(project).save(state)
    context = SimpleNamespace(
        existing_state=state,
        qs_config=SimpleNamespace(
            modules={}, project=SimpleNamespace(package="example")
        ),
        delta=SimpleNamespace(has_changes=False),
        output_path=project,
        has_pending_post_embed_recovery=False,
    )
    _patch_apply_preflight(monkeypatch, tmp_path, context)
    monkeypatch.setattr(
        _context, "_regenerate_managed_wiring_for_apply", Mock(return_value=True)
    )

    result = CliRunner().invoke(apply_command.apply, [str(tmp_path / "quickscale.yml")])

    assert result.exit_code == 0, result.output
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert package_keys <= set(reloaded.project.adopted_contract_steps or ())


def test_executed_apply_records_package_steps_after_a_delta(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A delta apply records a pin-proven package step after its write."""
    project = tmp_path / "example"
    project.mkdir()
    _write_lockstep_pins(project)
    package_ids = {
        "sa334a-request-only-shell-routes",
        "sa334b-read-only-admin-union",
    }
    adopted = tuple(
        step_id for step_id in _DECLARED_STEP_IDS if step_id not in package_ids
    )
    state = _state("0.89.0", modules=(), adopted_steps=adopted)
    StateManager(project).save(state)
    ctx = SimpleNamespace(
        existing_state=state,
        qs_config=SimpleNamespace(
            modules={}, project=SimpleNamespace(package="example")
        ),
        delta=SimpleNamespace(has_changes=True),
        output_path=project,
        has_pending_post_embed_recovery=False,
        confirm_contract_adoption=False,
    )
    execute_locked = Mock()

    monkeypatch.setattr(_context, "_refresh_context_after_lock", Mock())
    monkeypatch.setattr(_split_refs, "_validate_split_ref_override_coverage", Mock())
    monkeypatch.setattr(
        _context_provenance, "_attempt_provenance_repair_if_needed", Mock()
    )
    monkeypatch.setattr(_context, "_handle_delta_and_existing_state", Mock())
    monkeypatch.setattr(_steps, "_execute_apply_steps_locked", execute_locked)

    _steps._execute_apply_steps(ctx, False, True, True)

    assert execute_locked.call_count == 1
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert {_version_key(step_id) for step_id in package_ids} <= set(
        reloaded.project.adopted_contract_steps or ()
    )


def test_update_records_package_steps_without_a_confirmation_flag(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Update finalization records a pin-proven package step."""
    project = tmp_path / "example"
    project.mkdir()
    _write_lockstep_pins(project)
    package_ids = {
        "sa334a-request-only-shell-routes",
        "sa334b-read-only-admin-union",
    }
    adopted = tuple(
        step_id for step_id in _DECLARED_STEP_IDS if step_id not in package_ids
    )
    state = _state("0.89.0", modules=(), adopted_steps=adopted)

    monkeypatch.setattr(
        _module_embed, "_sync_module_dependencies", lambda *args, **kwargs: True
    )
    monkeypatch.setattr(
        _module_update_io, "_refresh_update_lockfile", lambda *args, **kwargs: True
    )
    monkeypatch.setattr(
        _module_update, "_regenerate_update_wiring", lambda *args, **kwargs: True
    )
    monkeypatch.setattr(
        _module_update_io, "_commit_module_update_set", lambda *args, **kwargs: None
    )

    _seed_finalize_journal(project)
    outcome = _module_update._finalize_update_set(
        project, state, [], confirm_contract_adoption=False
    )

    assert outcome.failed_modules == []
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert {_version_key(step_id) for step_id in package_ids} <= set(
        reloaded.project.adopted_contract_steps or ()
    )


def test_update_records_mechanical_adoption_without_a_confirmation_flag(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The update set records the managed/region classes its wiring rewrote."""
    project = tmp_path / "example"
    project.mkdir()
    _write_lockstep_pins(project)
    managed_ids = {
        step.id
        for step in load_project_contract_vintage().steps
        if step.step_class in MECHANICAL_CONTRACT_STEP_CLASSES
    }
    adopted = tuple(
        step_id for step_id in _DECLARED_STEP_IDS if step_id not in managed_ids
    )
    state = _state("0.89.0", modules=(), adopted_steps=adopted)

    monkeypatch.setattr(
        _module_embed, "_sync_module_dependencies", lambda *args, **kwargs: True
    )
    monkeypatch.setattr(
        _module_update_io, "_refresh_update_lockfile", lambda *args, **kwargs: True
    )
    monkeypatch.setattr(
        _module_update, "_regenerate_update_wiring", lambda *args, **kwargs: True
    )
    monkeypatch.setattr(
        _module_update_io, "_commit_module_update_set", lambda *args, **kwargs: None
    )

    _seed_finalize_journal(project)
    outcome = _module_update._finalize_update_set(
        project, state, [], confirm_contract_adoption=False
    )

    assert outcome.failed_modules == []
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    all_steps = load_project_contract_vintage().steps
    # The seeded adopted set above (every declared id outside the managed
    # classes) is retained by the adopted-before union, sealed ids included.
    expected = {step.id for step in all_steps if step.id not in managed_ids} | {
        project_step_version_key(step)
        for step in all_steps
        if step.step_class in MECHANICAL_CONTRACT_STEP_CLASSES
    }
    assert set(reloaded.project.adopted_contract_steps or ()) == expected
    assert reloaded.project.project_contract == "0.91.0"


def test_region_step_without_markers_stays_blocking(tmp_path: Path) -> None:
    """A region step is not mechanically satisfied when the sync cannot write it."""
    (tmp_path / "Makefile").write_text(".DEFAULT_GOAL := help\n")

    classes = _contract_vintage.applied_mechanical_step_classes(tmp_path)

    assert classes == frozenset({"managed"})
    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            _state("0.89.0", modules=()),
            {},
            operation="'quickscale apply'",
            acknowledged=False,
            project_steps=(_classified_step("fixture-region", "region"),),
            allow_mechanical_steps=True,
            applied_mechanical_classes=classes,
        )


def test_region_step_applies_when_markers_are_complete(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A complete marker pair makes the region class mechanically applicable."""
    (tmp_path / "Makefile").write_text(
        "# QuickScale module make targets (managed)\n"
        "# End QuickScale module make targets\n"
    )
    monkeypatch.setattr(
        _contract_vintage,
        "load_declared_project_steps",
        lambda: (_classified_step("fixture-region", "region"),),
    )
    state = _state("0.89.0", modules=())

    _contract_vintage.apply_automatic_contract_adoption(state, tmp_path)

    assert state.project.adopted_contract_steps == ["0.89.0/fixture-region"]


def test_mechanical_adoption_leaves_a_region_step_pending_without_markers(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The automatic path cannot record a region step the sync skipped."""
    (tmp_path / "Makefile").write_text(".DEFAULT_GOAL := help\n")
    monkeypatch.setattr(
        _contract_vintage,
        "load_declared_project_steps",
        lambda: (_classified_step("fixture-region", "region"),),
    )
    state = _state("0.89.0", modules=())

    adoption = _contract_vintage.apply_automatic_contract_adoption(state, tmp_path)

    assert adoption is not None
    assert adoption.already_recorded
    assert state.project.adopted_contract_steps == []


def test_status_missing_marker_repair_sequence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Acceptance: a plain apply refreshes a marked region with no flag."""
    from quickscale_core.generator.generator import ProjectGenerator
    from quickscale_core.project_state_hashes import detect_managed_region_drift

    monkeypatch.setenv("QS_SKIP_POETRY_LOCK", "1")
    project = tmp_path / "example"
    ProjectGenerator(theme="showcase_react", selected_modules=[]).generate(
        "example", project
    )
    _write_effective_pin_state(project)
    state = _state("0.90.0", modules=(), adopted_steps=_DECLARED_STEP_IDS)
    StateManager(project).save(state)

    makefile = project / "Makefile"
    makefile.write_text(".DEFAULT_GOAL := help\n")
    monkeypatch.chdir(project)
    before = CliRunner().invoke(status_command.status, [])
    assert before.exit_code == 0, before.output
    assert "Makefile [module make targets]: missing marker pair" in before.output
    assert "no adoption flag is needed" in before.output
    assert "--confirm-contract-adoption" not in before.output

    makefile.write_text(
        ".DEFAULT_GOAL := help\n"
        "# QuickScale module make targets (managed)\n"
        "STALE := 1\n"
        "# End QuickScale module make targets\n"
    )

    context = SimpleNamespace(
        existing_state=state,
        qs_config=SimpleNamespace(
            modules={}, project=SimpleNamespace(package="example")
        ),
        delta=SimpleNamespace(has_changes=False),
        output_path=project,
        has_pending_post_embed_recovery=False,
    )
    config_path = tmp_path / "quickscale.yml"
    config_path.write_text("version: '1'\n")
    monkeypatch.setattr(
        _context, "_resolve_apply_preflight", Mock(return_value=project)
    )
    monkeypatch.setattr(_context, "_prepare_apply_context", Mock(return_value=context))
    monkeypatch.setattr(_split_refs, "_validate_split_ref_override_coverage", Mock())
    monkeypatch.setattr(_generation, "_display_config_summary", Mock())
    monkeypatch.setattr(
        _context_provenance,
        "_provenance_repair_might_be_needed",
        Mock(return_value=False),
    )
    monkeypatch.setattr(_context, "_refresh_context_after_lock", Mock())
    monkeypatch.setattr(_steps, "_execute_apply_steps", Mock())

    repaired = CliRunner().invoke(apply_command.apply, [str(config_path)])

    assert repaired.exit_code == 0, repaired.output
    assert "STALE := 1" not in makefile.read_text()
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.managed_regions
    assert detect_managed_region_drift(project, reloaded.managed_regions) == []

    # A recorded body edited after the refresh is drift; the same plain run
    # refreshes it with no flag.
    context.existing_state = reloaded
    makefile.write_text(
        makefile.read_text()
        .replace("STALE := 1", "STALE_LATER := 1")
        .replace(
            "# End QuickScale module make targets",
            "STALE_LATER := 1\n# End QuickScale module make targets",
        )
    )

    refreshed = CliRunner().invoke(apply_command.apply, [str(config_path)])

    assert refreshed.exit_code == 0, refreshed.output
    assert "STALE_LATER := 1" not in makefile.read_text()
    after_state = ProjectStateManager(project).load_state()
    assert after_state is not None
    assert detect_managed_region_drift(project, after_state.managed_regions) == []
    after = CliRunner().invoke(status_command.status, ["--json"])
    assert after.exit_code == 0, after.output
    assert json.loads(after.output)["drift"]["region_drift"] == []


def test_blog_routable_slug_successor_is_the_active_sealed_obligation() -> None:
    """The sealed successor retires the AST witness; the predecessor stays readable.

    The historical ``blog-routable-slugs`` predicate expects the routable
    filter as a bare statement, which the shipped chained ``return`` in the
    Blog list view can never satisfy.  Its sealed successor carries the same
    Blog targets as path-only sealed evidence, supersedes the predecessor,
    and is the active obligation at the direct-upgrade floor, while the
    predecessor declaration remains in the full loaded set so a recorded id
    stays readable.
    """
    declaration = load_project_contract_vintage()
    steps = {step.id: step for step in declaration.steps}
    predecessor = steps["blog-routable-slugs"]
    successor = steps["blog-routable-slugs-sealed"]

    assert successor.structured_evidence is True
    assert successor.minimum == "0.91.0"
    assert successor.order > predecessor.order
    assert successor.supersedes == ("blog-routable-slugs",)
    assert successor.supersedes_version_keys == ("0.91.0/blog-routable-slugs",)
    assert _is_well_formed_sealed_step(successor)

    check = successor.content_check
    predecessor_check = predecessor.content_check
    assert check is not None and predecessor_check is not None
    assert check.requires_modules == ("blog",)
    assert [target.path for target in check.targets] == [
        target.path for target in predecessor_check.targets
    ]
    assert all(
        target.contains is None
        and target.python_ast_contains is None
        and target.sha256 is None
        and target.managed_region is None
        and target.optional is False
        for target in check.targets
    )

    # The predecessor stays declared (recorded ids remain readable); only
    # its predicate retires once the successor is active at the floor.
    assert "blog-routable-slugs" in _DECLARED_STEP_IDS
    active_ids = {
        step.id for step in active_contract_steps(declaration.steps, "0.90.0", "0.90.0")
    }
    assert "blog-routable-slugs-sealed" in active_ids
    assert "blog-routable-slugs" not in active_ids


def test_every_declared_manual_check_passes_on_a_generated_project(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Every active manual check targets the current generated project.

    A refreshed template can silently invalidate a historical step's check;
    generating the full module set and regenerating its managed wiring proves
    the active obligations describe what the generator emits.
    """
    from quickscale_cli.utils.module_wiring_manager import regenerate_managed_wiring
    from quickscale_core.contracts.adoption_checks import failed_content_checks
    from quickscale_core.contracts.module_catalog import get_discovered_module_names
    from quickscale_core.generator.generator import ProjectGenerator

    monkeypatch.setenv("QS_SKIP_POETRY_LOCK", "1")
    modules = tuple(sorted(get_discovered_module_names()))
    project = tmp_path / "example"
    ProjectGenerator(theme="showcase_react", selected_modules=list(modules)).generate(
        "example", project
    )
    success, message = regenerate_managed_wiring(
        project,
        module_names=list(modules),
        option_overrides={"analytics": {"posthog_host": "https://eu.i.posthog.com"}},
        project_package="example",
    )
    assert success, message

    declaration = load_project_contract_vintage()
    # Sealed-module steps carry no content check to pass here; they are
    # proved by seal comparison (covered by the acceptance probe), and
    # no 0.91.0 seal exists before publication.
    steps = tuple(
        step
        for step in active_contract_steps(
            declaration.steps,
            declaration.direct_upgrade_floor,
            declaration.direct_upgrade_floor,
        )
        if step_applies_to_installed_modules(step, ())
    )
    # Populate the actual shipped targets before checking all applicable
    # obligations. Checking only the first target for each path can hide a
    # second failing predicate on the same file.
    repository_root = Path(__file__).parents[2]
    for step in steps:
        if step.content_check is None:
            continue
        for target in step.content_check.targets:
            parts = target.path.split("/")
            if parts[0] != "modules" or parts[1] not in modules:
                continue
            source = repository_root / "quickscale_modules" / Path(*parts[1:])
            destination = project / target.path
            if source.is_file():
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(source.read_bytes())

    failures = failed_content_checks(
        steps,
        project,
        package="example",
        installed_modules=modules,
        # The generated tree carries the shipped module files this test
        # copies in; a proved verdict keeps sealed steps adjudicated on
        # that tree instead of failing closed for want of a seal.
        sealed_proof_provider=lambda module, minimum_version: SimpleNamespace(
            module=module, proven=True, reason="", divergent_paths=()
        ),
    )
    assert failures == ()


def test_email_fallback_check_distinguishes_the_fixed_block() -> None:
    """F-004: the check rejects the pre-change bytes it used to accept."""
    step = next(
        declared_step
        for declared_step in load_project_contract_vintage().steps
        if declared_step.id == "sa334-5-generated-email-fallback"
    )
    check = step.content_check
    assert check is not None
    assert len(check.targets) == 1
    contains = check.targets[0].contains
    assert contains is not None

    old_block = (
        "# ADMINS - receive error emails\n"
        "ADMINS = [\n"
        '    ("Admin", config("ADMIN_EMAIL", default="admin@example.com")),\n'
        "]\n"
        "MANAGERS = ADMINS\n"
    )
    template = (
        Path(__file__).parents[2]
        / "quickscale_core/src/quickscale_core/generator/templates/"
        "project_name/settings/production.py.j2"
    )

    assert contains not in old_block
    assert contains in template.read_text(encoding="utf-8")


def test_manual_checks_tolerate_disabled_modules_and_renamed_credentials(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """F-002/F-003: a supported module configuration still verifies."""
    from quickscale_cli.utils.module_wiring_manager import regenerate_managed_wiring
    from quickscale_core.contracts.adoption_checks import failed_content_checks
    from quickscale_core.contracts.module_catalog import get_discovered_module_names
    from quickscale_core.generator.generator import ProjectGenerator

    monkeypatch.setenv("QS_SKIP_POETRY_LOCK", "1")
    modules = tuple(sorted(get_discovered_module_names()))
    project = tmp_path / "example"
    ProjectGenerator(theme="showcase_react", selected_modules=list(modules)).generate(
        "example", project
    )
    success, message = regenerate_managed_wiring(
        project,
        module_names=list(modules),
        option_overrides={
            "analytics": {"posthog_host": "https://eu.i.posthog.com"},
            "billing": {
                "enabled": False,
                "secret_key_env_var": "CUSTOM_STRIPE_SECRET",
                "publishable_key_env_var": "CUSTOM_STRIPE_PUBLISHABLE",
                "webhook_secret_env_var": "CUSTOM_STRIPE_WEBHOOK",
            },
            "orgs": {"enabled": False},
        },
        project_package="example",
    )
    assert success, message

    vintage = load_project_contract_vintage()
    failures = failed_content_checks(
        active_contract_steps(
            vintage.steps,
            vintage.direct_upgrade_floor,
            vintage.direct_upgrade_floor,
        ),
        project,
        package="example",
        installed_modules=modules,
    )

    # Only an embedded module's own source can be absent before apply embeds
    # it; every project-owned surface still carries its declared change.
    assert all(failure.path.startswith("modules/") for failure in failures)

    # The billing credential projection is a pre-floor obligation the floor
    # window no longer evaluates; keep its regression check explicit so a
    # disabled-billing, custom-credential configuration still verifies. The
    # exact entry assertion distinguishes the projected setting from its
    # sibling env-var-name entry, which a substring check cannot.
    modules_py = (project / "example" / "settings" / "modules.py").read_text(
        encoding="utf-8"
    )
    assert re.search(
        r"^\s*'QS_BILLING_SECRET_KEY':\s*os\.environ\.get\(\"CUSTOM_STRIPE_SECRET\", \"\"\)",
        modules_py,
        re.MULTILINE,
    )


def test_confirmed_update_defers_an_embedded_module_check_until_after_the_pull(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-006: update must reach the pull that installs the checked source."""
    step = next(
        declared_step
        for declared_step in load_project_contract_vintage().steps
        if declared_step.id == "sa373b-scheduled-enabled-setting-forms-v2"
    )
    state = _state("0.90.0", modules=("forms",))
    project = tmp_path / "example"
    project.mkdir()
    repository_root = Path(__file__).parents[2]
    current_manifest = (
        repository_root / "quickscale_modules/forms/module.yml"
    ).read_text(encoding="utf-8")
    current_source = (
        repository_root
        / "quickscale_modules/forms/src/quickscale_modules_forms/services.py"
    ).read_text(encoding="utf-8")
    module_source = project / "modules/forms/src/quickscale_modules_forms/services.py"
    module_source.parent.mkdir(parents=True)
    module_source.write_text("# old source\n", encoding="utf-8")
    manifest_path = project / "modules/forms/module.yml"
    manifest_path.write_text(
        current_manifest.replace(
            "django_setting: QS_FORMS_ENABLED",
            "django_setting: QUICKSCALE_FORMS_ENABLED",
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(_module_shared, "_warn_version_drift_for_update", Mock())
    monkeypatch.setattr(
        _module_shared, "_validate_module_readiness", Mock(return_value=True)
    )

    # The pre-pull preflight defers the embedded-module targets: the update is
    # the command that installs the implementation the check names.
    _module_update._validate_update_preconditions(
        state, project, acknowledged=True, confirming=True
    )

    # Recording before the pull proceeds but records nothing for the step:
    # the old source is unchanged, so the failure is named and it stays behind.
    record_contract_adoption(state, project, mechanical_classes=frozenset())
    adopted = set(state.project.adopted_contract_steps or ())
    assert step.id not in adopted
    assert project_step_version_key(step) not in adopted
    assert "modules/forms/src/quickscale_modules_forms/services.py" in (
        capsys.readouterr().err
    )

    # After the pull the same checks verify and the adoption records.
    module_source.write_text(current_source, encoding="utf-8")
    manifest_path.write_text(current_manifest, encoding="utf-8")
    record_contract_adoption(state, project, mechanical_classes=frozenset())

    assert project_step_version_key(step) in (
        state.project.adopted_contract_steps or ()
    )

    # A recorded module-source check is deferred too: a later regression is
    # repaired by the same update, and the recorder verifies it after the pull.
    module_source.write_text("# old source\n", encoding="utf-8")
    _module_update._validate_update_preconditions(
        state, project, acknowledged=True, confirming=True
    )


def test_scheduled_enabled_steps_bind_installed_module_evidence(
    tmp_path: Path,
) -> None:
    """Stale, wrong, missing, absent and updated evidence stay distinct."""
    declared = {step.id: step for step in load_project_contract_vintage().steps}
    assert declared["sa373b-scheduled-enabled-setting-v2"].step_class == "package"
    steps = [
        step
        for step in declared.values()
        if step.id.startswith("sa373b-scheduled-enabled-setting-")
        and step.step_class == "manual"
    ]
    assert len(steps) == 4
    forms = next(step for step in steps if "forms" in step.id)
    check = forms.content_check
    assert check is not None
    assert check.requires_modules == ("forms",)
    assert check.targets[0].path == "modules/forms/module.yml"
    assert check.targets[0].manifest_enabled_setting == "QS_FORMS_ENABLED"
    assert check.targets[1].path.endswith("/services.py")
    assert check.targets[1].contains == "settings.QS_FORMS_ENABLED"
    assert all(target.optional is False for target in check.targets)

    repository_root = Path(__file__).parents[2]
    current = (repository_root / "quickscale_modules/forms/module.yml").read_text(
        encoding="utf-8"
    )
    current_source = (
        repository_root
        / "quickscale_modules/forms/src/quickscale_modules_forms/services.py"
    ).read_text(encoding="utf-8")
    project = tmp_path / "example"
    module = project / "modules" / "forms"
    source = module / "src" / "quickscale_modules_forms" / "services.py"
    module.mkdir(parents=True)
    source.parent.mkdir(parents=True)
    source.write_text(current_source, encoding="utf-8")

    def run() -> tuple[str, ...]:
        return tuple(
            result.outcome
            for result in check_contract_content(
                forms, project, package="example", installed_modules=("forms",)
            )
        )

    stale = current.replace(
        "django_setting: QS_FORMS_ENABLED",
        "django_setting: QUICKSCALE_FORMS_ENABLED",
    )
    (module / "module.yml").write_text(stale, encoding="utf-8")
    assert run()[0] == CHECK_FAILED

    wrong = current.replace(
        "django_setting: QS_FORMS_ENABLED",
        "django_setting: QS_FORMS_ENABLED_LEGACY",
    )
    (module / "module.yml").write_text(wrong, encoding="utf-8")
    assert run()[0] == CHECK_FAILED

    (module / "module.yml").write_bytes(b"\xff")
    assert run()[0] == CHECK_FAILED

    (module / "module.yml").write_text(current.replace("\n", "\r\n"), encoding="utf-8")
    assert run() == (CHECK_PASSED, CHECK_PASSED)

    (module / "module.yml").unlink()
    assert run()[0] == CHECK_FAILED

    assert (
        check_contract_content(forms, project, package="example", installed_modules=())[
            0
        ].outcome
        == CHECK_NOT_APPLICABLE
    )

    (module / "module.yml").write_text(current, encoding="utf-8")
    assert run() == (CHECK_PASSED, CHECK_PASSED)


def test_scheduled_enabled_requires_the_pin_and_module_evidence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The core pin and the embedded module are independent prerequisites."""
    declared = {step.id: step for step in load_project_contract_vintage().steps}
    package = declared["sa373b-scheduled-enabled-setting-v2"]
    forms = declared["sa373b-scheduled-enabled-setting-forms-v2"]
    steps = (package, forms)
    monkeypatch.setattr(_contract_vintage, "load_declared_project_steps", lambda: steps)
    project = tmp_path / "example"
    project.mkdir()
    _write_declared_content_checks(project, package="example", modules=("forms",))
    current = (project / "modules/forms/module.yml").read_text(encoding="utf-8")
    stale = current.replace(
        "django_setting: QS_FORMS_ENABLED",
        "django_setting: QUICKSCALE_FORMS_ENABLED",
    )

    package_key = project_step_version_key(package)
    forms_key = project_step_version_key(forms)
    _write_core_pin(project, ">=0.89.0,<0.90.0")
    state = _state("0.90.0", modules=("forms",))
    adoption = _contract_vintage.apply_contract_adoption(state, project_path=project)
    assert adoption is not None
    assert forms_key in (state.project.adopted_contract_steps or ())
    assert not _records_declared_id(state.project.adopted_contract_steps, package.id)
    assert not adoption.complete

    _write_core_pin(project, ">=0.90.0,<0.91.0")
    (project / "modules/forms/module.yml").write_text(stale, encoding="utf-8")
    state = _state("0.90.0", modules=("forms",))
    adoption = _contract_vintage.apply_contract_adoption(state, project_path=project)
    assert adoption is not None
    assert package_key in (state.project.adopted_contract_steps or ())
    assert not _records_declared_id(state.project.adopted_contract_steps, forms.id)
    assert not adoption.complete

    (project / "modules/forms/module.yml").write_text(current, encoding="utf-8")
    state = _state("0.90.0", modules=("forms",))
    adoption = _contract_vintage.apply_contract_adoption(state, project_path=project)
    assert adoption is not None
    assert adoption.complete
    assert set(state.project.adopted_contract_steps or ()) == {
        package_key,
        forms_key,
    }


def test_preflight_defers_only_checks_the_region_sync_can_write(
    tmp_path: Path,
) -> None:
    """F-007: only a check the pending region sync can write is deferred."""
    steps = {step.id: step for step in load_project_contract_vintage().steps}
    project = tmp_path / "example"
    project.mkdir()
    (project / ".github" / "workflows").mkdir(parents=True)
    (project / ".github" / "workflows" / "ci.yml").write_text(
        "jobs: {}\n", encoding="utf-8"
    )

    # The ci-env load step lives outside the managed CI regions, so the sync
    # cannot install it: the preflight must refuse before any mutation.
    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            _state("0.89.0", modules=()),
            {},
            operation="'quickscale apply'",
            acknowledged=False,
            project_steps=(steps["sa286-managed-ci-environment"],),
            project_path=project,
            writes_managed_files=True,
            records_verified_steps=True,
        )

    # The lane's user-owned targets are present; its Makefile and CI job are
    # the region-owned targets this test defers or refuses.
    tests_dir = project / "tests"
    tests_dir.mkdir()
    (tests_dir / "conftest.py").write_text(
        'TENANT_ISOLATION_REQUIRED_ENV_VAR = "QS_REQUIRE_TENANT_ISOLATION"\n',
        encoding="utf-8",
    )
    (tests_dir / "test_tenant_isolation.py").write_text(
        "pytestmark = pytest.mark.tenant_isolation\n", encoding="utf-8"
    )
    settings_dir = project / "example" / "settings"
    settings_dir.mkdir(parents=True)
    (settings_dir / "production.py").write_text(
        "allow_bypass_rls=bypass_rls_enabled()\n",
        encoding="utf-8",
    )

    # Neither region check has its marker pair: the sync skips both files, so
    # the preflight must refuse.
    state = _state("0.90.0", modules=("orgs",), adopted_steps=("sa221-orgs-check-id",))
    with pytest.raises(click.Abort):
        enforce_shipped_contract_vintage(
            state,
            ("orgs",),
            operation="'quickscale apply'",
            acknowledged=False,
            project_steps=(steps["sa486-tenant-isolation-lane-v3"],),
            project_path=project,
            writes_managed_files=True,
            records_verified_steps=True,
        )

    # With only the CI marker pair present, the Makefile target still cannot
    # be written: one deferred target never masks another.
    (project / ".github" / "workflows" / "ci.yml").write_text(
        "jobs:\n"
        "  # QuickScale module CI jobs (managed)\n"
        "  # End QuickScale module CI jobs\n",
        encoding="utf-8",
    )
    with pytest.raises(click.Abort):
        enforce_shipped_contract_vintage(
            state,
            ("orgs",),
            operation="'quickscale apply'",
            acknowledged=False,
            project_steps=(steps["sa486-tenant-isolation-lane-v3"],),
            project_path=project,
            writes_managed_files=True,
            records_verified_steps=True,
        )

    # With both marker pairs present the sync can write both regions, so the
    # preflight defers the two checks.
    (project / "Makefile").write_text(
        "# QuickScale module make targets (managed)\n"
        "# End QuickScale module make targets\n",
        encoding="utf-8",
    )
    enforce_shipped_contract_vintage(
        state,
        ("orgs",),
        operation="'quickscale apply'",
        acknowledged=False,
        project_steps=(steps["sa486-tenant-isolation-lane-v3"],),
        project_path=project,
        writes_managed_files=True,
        records_verified_steps=True,
    )


def test_post_write_verification_refuses_a_deferred_manual_target(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A plain apply refuses a deferred check its write did not satisfy."""
    step = _temporary_step("fixture-manual", "manual", contains="new shape")
    monkeypatch.setattr(
        _contract_vintage, "load_declared_project_steps", lambda: (step,)
    )
    project = tmp_path / "example"
    project.mkdir()
    (project / "settings.py").write_text("old shape\n", encoding="utf-8")
    state = _state("0.89.0", modules=())

    with pytest.raises(click.ClickException):
        _contract_vintage.enforce_adoption_content(state, project)

    (project / "settings.py").write_text("new shape\n", encoding="utf-8")
    _contract_vintage.enforce_adoption_content(state, project)


def test_managed_urlconf_check_rejects_the_historical_bucket_import(
    tmp_path: Path,
) -> None:
    """The managed-URLconf check distinguishes the old bucket import from the include."""
    step = next(
        declared_step
        for declared_step in load_project_contract_vintage().steps
        if declared_step.id == "sa258-managed-urlconf"
    )
    package_dir = tmp_path / "example"
    package_dir.mkdir()
    urls = package_dir / "urls.py"
    historical = (
        "from example.urls_modules import (\n"
        "    POST_HOME_MODULE_URLPATTERNS,\n"
        ")\n"
        "urlpatterns += POST_HOME_MODULE_URLPATTERNS\n"
    )
    urls.write_text(historical, encoding="utf-8")

    refused = check_contract_content(step, tmp_path, package="example")[0]

    assert refused.outcome == CHECK_FAILED

    urls.write_text('path("", include("example.urls_modules")),\n', encoding="utf-8")
    assert check_contract_content(step, tmp_path, package="example")[0].outcome == (
        CHECK_PASSED
    )


def test_error_parser_check_rejects_the_historical_parser(tmp_path: Path) -> None:
    """The theme error-parser check rejects the parser that still read retired shapes."""
    step = next(
        declared_step
        for declared_step in load_project_contract_vintage().steps
        if declared_step.id == "sa289-theme-one-error-parser-v2"
    )
    hook = tmp_path / "frontend" / "src" / "hooks" / "useApi.ts"
    hook.parent.mkdir(parents=True)
    historical = (
        "function getErrorFields(payload: unknown) {\n"
        "  const error = payload.error\n"
        "  if (isRecord(error)) {\n"
        "    return isRecord(error.fields) ? normalizeFieldErrors(error.fields) : null\n"
        "  }\n"
        "\n"
        "  const errors = payload.errors\n"
        "  return isRecord(errors) ? normalizeFieldErrors(errors) : null\n"
        "}\n"
    )
    hook.write_text(historical, encoding="utf-8")

    assert check_contract_content(step, tmp_path, package="example")[0].outcome == (
        CHECK_FAILED
    )

    current = (
        "function getErrorFields(payload: unknown) {\n"
        "  const error = payload.error\n"
        "  if (isRecord(error)) {\n"
        "    return isRecord(error.fields) ? normalizeFieldErrors(error.fields) : null\n"
        "  }\n"
        "\n"
        "  return null\n"
        "}\n"
    )
    hook.write_text(current, encoding="utf-8")
    assert check_contract_content(step, tmp_path, package="example")[0].outcome == (
        CHECK_PASSED
    )


def test_record_confirmed_adoption_returns_its_payload_not_a_disk_read(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The returned bytes are this write's payload, not a post-save disk read."""
    StateManager(tmp_path).save(_state("0.87.0", modules=()))
    _write_declared_content_checks(tmp_path, package="example", modules=())
    admitted = (tmp_path / ".quickscale" / "state.yml").read_bytes()
    real_save = ProjectStateManager.save_state
    replacement = b"replaced: true\n"

    def _save_then_replace(manager: ProjectStateManager, state, **kwargs) -> bytes:
        written = real_save(manager, state, **kwargs)
        (tmp_path / ".quickscale" / "state.yml").write_bytes(replacement)
        return written

    monkeypatch.setattr(ProjectStateManager, "save_state", _save_then_replace)
    lock = _advisory_lock.AdvisoryLock(tmp_path, operation="deploy")
    lock.acquire()
    try:
        result = _contract_vintage.record_confirmed_adoption(
            tmp_path,
            operation="deploy",
            lock=lock,
            expected_state_bytes=admitted,
            verify_state_bytes=True,
        )
    finally:
        lock.release()

    assert result.written_state_bytes is not None
    assert result.written_state_bytes != replacement
    assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == replacement


def test_record_confirmed_adoption_refuses_a_failed_publication_verification(
    tmp_path: Path,
) -> None:
    """A publication-boundary refusal leaves the prior state unchanged."""
    StateManager(tmp_path).save(_state("0.87.0", modules=()))
    _write_declared_content_checks(tmp_path, package="example", modules=())
    lock = _advisory_lock.AdvisoryLock(tmp_path, operation="deploy")
    lock.acquire()

    def _refuse() -> None:
        raise click.ClickException("project snapshot changed")

    try:
        with pytest.raises(click.ClickException, match="project snapshot changed"):
            _contract_vintage.record_confirmed_adoption(
                tmp_path, operation="deploy", lock=lock, verify_project=_refuse
            )
    finally:
        lock.release()

    reloaded = ProjectStateManager(tmp_path).load_state()
    assert reloaded is not None
    assert not reloaded.project.adopted_contract_steps


def test_state_save_stages_in_an_invocation_owned_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refusing save removes only its own stage, never a shared state.tmp."""
    from quickscale_core.schema import _state_writer, state_schema as _state_schema

    StateManager(tmp_path).save(_state("0.87.0", modules=()))
    stages: list[Path] = []
    real_open = _state_writer.os.open

    def _record_open(path, flags, mode=0o777):
        if flags & os.O_CREAT and flags & os.O_EXCL:
            stages.append(Path(path))
        return real_open(path, flags, mode)

    monkeypatch.setattr(_state_writer.os, "open", _record_open)

    def _refuse() -> None:
        raise click.ClickException("refused")

    with pytest.raises(_state_schema.StateVerificationError):
        StateManager(tmp_path).save(_state("0.87.0", modules=()), verify=_refuse)

    assert stages
    assert stages[0].name != "state.tmp"
    assert not stages[0].exists()


def test_state_save_respects_a_restrictive_umask(tmp_path: Path) -> None:
    """The published state keeps the operator's umask, not a widened mode."""
    previous = os.umask(0o077)
    try:
        StateManager(tmp_path).save(_state("0.87.0", modules=()))
    finally:
        os.umask(previous)

    mode = stat.S_IMODE((tmp_path / ".quickscale" / "state.yml").stat().st_mode)
    assert mode == 0o600
