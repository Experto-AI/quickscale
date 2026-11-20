"""The emitter's dynamic outputs own their actual generated files (SA498).

The template mapping covers files rendered from the template tree.  The
generator also writes data-driven outputs the tree cannot enumerate: the
lockfile, the island registry, and one Vite shim per declared island.  This
test compares the actual generated tree with the declared ownership, so a new
dynamic output class cannot escape the inventory the website-migration
classifier consumes.
"""

from __future__ import annotations

from pathlib import Path

from quickscale_core.generator import ProjectGenerator, get_generator_emission_mapping
from quickscale_core.generator.emission_mapping import (
    DYNAMIC_EMISSION_OUTPUTS,
    dynamic_emission_owner,
    is_dynamic_emission_output,
)
from quickscale_core.generator.island_entries import (
    ISLAND_ENTRIES_RELATIVE_PATH,
    ISLAND_SHIM_DIRECTORY,
    load_declared_islands,
)

_PROJECT_NAME = "dynamic_emission_outputs"
_TEMPLATE_ROOT = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "quickscale_core"
    / "generator"
    / "templates"
)


def test_dynamic_owner_map_recognizes_the_registry_and_shim_family() -> None:
    """The map owns the exact registry and only the managed shim family."""
    assert dynamic_emission_owner(ISLAND_ENTRIES_RELATIVE_PATH) is not None
    assert is_dynamic_emission_output(
        f"{ISLAND_SHIM_DIRECTORY}/qs-blog-reading-progress.ts"
    )
    # The family matches the stale-shim cleanup's ``*.ts`` direct children,
    # including a file named exactly ``.ts``.
    assert is_dynamic_emission_output(f"{ISLAND_SHIM_DIRECTORY}/.ts")
    # A nested file, another suffix, or a project island is not managed output.
    assert not is_dynamic_emission_output(f"{ISLAND_SHIM_DIRECTORY}/nested/qs-x.ts")
    assert not is_dynamic_emission_output(f"{ISLAND_SHIM_DIRECTORY}/qs-x.tsx")
    assert not is_dynamic_emission_output("frontend/src/islands/property-map.tsx")
    assert not is_dynamic_emission_output("frontend/src/islands/_defineIsland.tsx")


def test_exact_dynamic_outputs_stay_in_the_template_mapping() -> None:
    """Exact dynamic outputs are declared paths; families stay out of it."""
    mapping = get_generator_emission_mapping(_TEMPLATE_ROOT)
    for output in DYNAMIC_EMISSION_OUTPUTS:
        if output.suffix:
            assert output.path not in mapping
        else:
            assert mapping[output.path].startswith("<dynamic:")


def test_generated_tree_matches_the_declared_dynamic_ownership(
    tmp_path: Path,
) -> None:
    """Every generated file is a mapping entry or a declared dynamic output."""
    output_path = tmp_path / _PROJECT_NAME
    ProjectGenerator(theme="showcase_react", selected_modules=["blog"]).generate(
        _PROJECT_NAME, output_path
    )

    mapping = get_generator_emission_mapping(
        _TEMPLATE_ROOT,
        theme="showcase_react",
        package_name=_PROJECT_NAME,
        selected_modules=["blog"],
    )
    emitted = {
        path.relative_to(output_path).as_posix()
        for path in output_path.rglob("*")
        if path.is_file()
    }
    dynamic_paths = {path for path in emitted if is_dynamic_emission_output(path)}
    declared_paths = {entry.shim_path for entry in load_declared_islands(["blog"])}
    declared_paths.add(ISLAND_ENTRIES_RELATIVE_PATH)

    # The family comes from the module manifests, not from the generated tree.
    assert dynamic_paths == declared_paths
    assert f"{ISLAND_SHIM_DIRECTORY}/qs-blog-reading-progress.ts" in declared_paths
    # ``poetry.lock`` is declared dynamic, but the offline test lane skips the
    # lock; every other generated file is a template mapping entry or a
    # declared dynamic output.
    assert emitted == (set(mapping) - {"poetry.lock"}) | dynamic_paths
