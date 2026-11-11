"""The module kit-contract declaration (SA389).

Every shipped module declares the kit compatibility contract it renders
against, and generation refuses a module whose declaration is missing or names
a contract this release does not support.  Embedded historical copies stay
readable so an older project can be inspected and upgraded.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from quickscale_core.contracts.module_discovery import (
    ModuleResolutionSource,
    get_modules_base_path,
    get_resolution_source,
    set_modules_base_path,
)
from quickscale_core.contracts.resolvers import load_module_manifest_with_fallback
from quickscale_core.generator.generator import ProjectGenerator
from quickscale_core.manifest.loader import (
    ManifestError,
    get_manifest_for_module,
    load_manifest,
    load_manifest_from_path,
    require_ui_contract,
)
from quickscale_core.manifest.schema import SUPPORTED_UI_CONTRACTS

_REPO_ROOT = Path(__file__).resolve().parents[2]
_MODULES_ROOT = _REPO_ROOT / "quickscale_modules"


def _manifest_yaml(*, ui_contract: str | None = "v1") -> str:
    contract = "" if ui_contract is None else f"ui_contract: {ui_contract}\n"
    return f"name: demo\nversion: '0.90.0'\n{contract}"


@pytest.fixture
def module_base(tmp_path: Path):
    """Point shipped-manifest resolution at a temporary modules workspace.

    Teardown restores the exact prior provenance: an explicit override keeps
    its path, while a monorepo or bundled source is restored by clearing the
    override.  The final assertion fails the test if the fixture leaks an
    override, because a leaked override changes ``require_vintage_id``
    decisions in later tests.
    """
    base = tmp_path / "modules"
    base.mkdir()
    prior_source = get_resolution_source()
    prior_base = (
        get_modules_base_path()
        if prior_source is ModuleResolutionSource.OVERRIDE
        else None
    )
    set_modules_base_path(base)
    try:
        yield base
    finally:
        set_modules_base_path(prior_base)
        assert get_resolution_source() is prior_source


def _write_module(base: Path, *, ui_contract: str | None) -> None:
    module_dir = base / "demo"
    module_dir.mkdir()
    (module_dir / "module.yml").write_text(_manifest_yaml(ui_contract=ui_contract))


def test_every_shipped_manifest_declares_the_supported_contract() -> None:
    """The whole shipped module set carries the one supported contract."""
    assert SUPPORTED_UI_CONTRACTS == frozenset({"v1"})
    manifests = sorted(_MODULES_ROOT.glob("*/module.yml"))
    assert manifests, "no shipped module manifests discovered"
    for manifest_path in manifests:
        manifest = load_manifest_from_path(manifest_path)
        assert manifest.ui_contract == "v1", (
            f"{manifest_path.relative_to(_REPO_ROOT)} must declare 'ui_contract: v1'"
        )


def test_loader_accepts_a_supported_contract() -> None:
    manifest = load_manifest(_manifest_yaml(), "demo")

    assert manifest.ui_contract == "v1"


@pytest.mark.parametrize("value", ["v2", "1", ""])
def test_loader_refuses_an_unsupported_contract(value: object) -> None:
    with pytest.raises(ManifestError, match="ui_contract"):
        load_manifest(_manifest_yaml(ui_contract=value), "demo")


def test_require_ui_contract_refuses_a_missing_declaration() -> None:
    manifest = load_manifest(_manifest_yaml(ui_contract=None), "demo")

    with pytest.raises(ManifestError, match="does not declare 'ui_contract'"):
        require_ui_contract(manifest, "demo")


def test_require_ui_contract_accepts_a_supported_declaration() -> None:
    manifest = load_manifest(_manifest_yaml(), "demo")

    assert require_ui_contract(manifest, "demo") is None


def test_shipped_reader_refuses_a_missing_declaration(module_base: Path) -> None:
    _write_module(module_base, ui_contract=None)

    with pytest.raises(ManifestError, match="does not declare 'ui_contract'"):
        load_module_manifest_with_fallback("demo")


def test_shipped_reader_refuses_an_unsupported_declaration(module_base: Path) -> None:
    _write_module(module_base, ui_contract="v2")

    with pytest.raises(ManifestError, match="must name a supported kit contract"):
        load_module_manifest_with_fallback("demo")


def test_shipped_reader_accepts_a_supported_declaration(module_base: Path) -> None:
    _write_module(module_base, ui_contract="v1")

    manifest = load_module_manifest_with_fallback("demo")

    assert manifest.ui_contract == "v1"


def test_generation_refuses_a_module_without_the_contract(
    module_base: Path, tmp_path: Path
) -> None:
    _write_module(module_base, ui_contract=None)
    generator = ProjectGenerator(theme="showcase_react", selected_modules=["demo"])

    with pytest.raises(RuntimeError, match="does not declare 'ui_contract'"):
        generator.generate("demoapp", tmp_path / "demoapp")


def test_generation_refuses_an_unsupported_contract(
    module_base: Path, tmp_path: Path
) -> None:
    _write_module(module_base, ui_contract="v2")
    generator = ProjectGenerator(theme="showcase_react", selected_modules=["demo"])

    with pytest.raises(RuntimeError, match="ui_contract"):
        generator.generate("demoapp", tmp_path / "demoapp")


def test_an_embedded_historical_copy_stays_readable(tmp_path: Path) -> None:
    """A project generated before SA389 keeps status/upgrade access."""
    module_dir = tmp_path / "modules" / "demo"
    module_dir.mkdir(parents=True)
    (module_dir / "module.yml").write_text(
        "name: demo\nversion: '0.89.0'\n", encoding="utf-8"
    )

    manifest = get_manifest_for_module(tmp_path, "demo", strict=True)

    assert manifest is not None
    assert manifest.ui_contract is None
