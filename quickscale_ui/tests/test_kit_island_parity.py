"""Host checks for partial-vs-island parity.

The pinned PNG lane checks how the kit looks.  This suite checks that the two
renderers of a component an island reuses emit the same semantics: the same tag,
the same stable class set, the same attributes and the same text.  The React
half is the theme's real TSX, server-rendered from the spike's esbuild bundle.
"""

from __future__ import annotations

import os
import re

import pytest

import yaml

from tests.kit_island_parity import (
    ISLAND_PROPS,
    ISLAND_SOURCE,
    PARITY_BUNDLE,
    PARITY_COMPONENTS,
    THEME_LOCK,
    THEME_REACT_DEPENDENCIES,
    assert_parity,
    parse_fragment,
    render_django_partial,
    render_react_partials,
)

ATTRIBUTE = re.compile(r'(?P<name>[A-Za-z-]+)="(?P<value>[^"]*)"')


def _require_bundle() -> None:
    if PARITY_BUNDLE.is_file():
        return
    if os.environ.get("_QS_REQUIRE_PARITY") == "1":
        pytest.fail(
            "The kit parity bundle is missing inside the pinned lane: "
            f"{PARITY_BUNDLE}. Run `cd quickscale_ui/spike && npm ci && npm run build`."
        )
    pytest.skip(
        "The kit parity bundle is not built; run "
        "`cd quickscale_ui/spike && npm ci && npm run build`."
    )


def _theme_lock_versions() -> dict[str, str]:
    """Return the versions the generated theme's lock resolves for React."""
    lock = yaml.safe_load(THEME_LOCK.read_text(encoding="utf-8"))
    importer = lock["importers"]["."]
    dependencies = {
        **importer.get("dependencies", {}),
        **importer.get("devDependencies", {}),
    }
    versions = {}
    for name in THEME_REACT_DEPENDENCIES:
        version = dependencies[name]["version"].split("(", 1)[0]
        versions[name] = version
    return versions


def _jsx_attributes(source: str, component: str) -> dict[str, str]:
    match = re.search(rf"<{component}\s+(?P<attrs>[^>]*)>", source)
    assert match is not None, f"the island renders no <{component}> element"
    return dict(ATTRIBUTE.findall(match.group("attrs")))


def test_the_island_reuses_exactly_the_parity_components() -> None:
    source = ISLAND_SOURCE.read_text(encoding="utf-8")
    imported = re.search(r"import \{([^}]*)\} from '@/components/kit'", source)
    assert imported is not None, "the island no longer imports the kit React components"
    imported_names = {
        name.strip() for name in imported.group(1).split(",") if name.strip()
    }
    assert imported_names == {component.component for component in PARITY_COMPONENTS}

    for component in PARITY_COMPONENTS:
        assert (
            _jsx_attributes(source, component.component)
            == ISLAND_PROPS[component.component]
        )


def test_spike_react_matches_the_theme_lock() -> None:
    """The SSR bundle must render the versions a fresh project installs."""
    import json

    spike_package = json.loads(
        (PARITY_BUNDLE.parents[1] / "package.json").read_text(encoding="utf-8")
    )
    for name, version in _theme_lock_versions().items():
        assert spike_package["devDependencies"][name] == version, name


def test_every_parity_component_is_rendered_by_the_bundle() -> None:
    _require_bundle()
    assert set(render_react_partials()) == {
        component.name for component in PARITY_COMPONENTS
    }


def test_partials_match_the_kit_react_components() -> None:
    _require_bundle()
    react_partials = render_react_partials()
    for component in PARITY_COMPONENTS:
        assert_parity(
            component,
            render_django_partial(component),
            react_partials[component.name],
        )


@pytest.mark.parametrize("component", PARITY_COMPONENTS, ids=lambda item: item.name)
def test_seeded_class_drift_fails(component) -> None:
    _require_bundle()
    react_partials = render_react_partials()
    django_html = render_django_partial(component)
    react_html = react_partials[component.name]

    drifted_django = django_html.replace(component.props["variant"], "outline")
    with pytest.raises(AssertionError, match="parity failed"):
        assert_parity(component, drifted_django, react_html)

    drifted_react = react_html.replace(component.props["variant"], "outline")
    with pytest.raises(AssertionError, match="parity failed"):
        assert_parity(component, django_html, drifted_react)


def test_seeded_state_drift_fails() -> None:
    _require_bundle()
    button = next(item for item in PARITY_COMPONENTS if item.component == "Button")
    react_partials = render_react_partials()
    django_html = render_django_partial(button)

    drifted_react = react_partials[button.name].replace(' type="button"', "")
    with pytest.raises(AssertionError, match="parity failed"):
        assert_parity(button, django_html, drifted_react)


def test_parsed_structure_ignores_attribute_order() -> None:
    first = '<button type="button" class="qs-btn qs-btn-ghost">Label</button>'
    second = '<button class="qs-btn-ghost qs-btn" type="button">Label</button>'
    assert parse_fragment(first) == parse_fragment(second)
