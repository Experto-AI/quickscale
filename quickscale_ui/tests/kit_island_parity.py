"""Partial-vs-island parity for the kit components an island reuses.

Step 14 of the shared design system requires parity snapshots only for the
components an island reuses, checking structure and states.  The blog
reading-progress island is the documented example, and it renders the kit
``Badge`` and ``Button`` React components.

The Django half is rendered through the real ``qs_ui`` tags; the React half is
the theme's own TSX, server-rendered from the spike's esbuild bundle.  The
comparison is semantic (tag, stable class set, attributes, text), so attribute
order and whitespace are not drift.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from django.template import Context, Engine

TESTS_DIR = Path(__file__).resolve().parent
UI_ROOT = TESTS_DIR.parent
REPO_ROOT = UI_ROOT.parent
SPIKE_ROOT = UI_ROOT / "spike"
PARITY_BUNDLE = SPIKE_ROOT / "dist" / "kit-parity.cjs"
THEME_ROOT = (
    REPO_ROOT
    / "quickscale_core"
    / "src"
    / "quickscale_core"
    / "generator"
    / "templates"
    / "themes"
    / "showcase_react"
)
THEME_LOCK = THEME_ROOT / "pnpm-lock.yaml"
THEME_REACT_DEPENDENCIES = ("react", "react-dom", "@radix-ui/react-slot")
ISLAND_SOURCE = (
    REPO_ROOT / "quickscale_modules" / "blog" / "islands" / "reading_progress.tsx"
)


@dataclass(frozen=True)
class ParityComponent:
    """One kit React component instance the island reuses."""

    name: str
    tag: str
    component: str
    props: dict[str, str] = field(default_factory=dict)


PARITY_COMPONENTS = (
    ParityComponent("badge-secondary", "span", "Badge", {"variant": "secondary"}),
    ParityComponent(
        "button-ghost-sm",
        "button",
        "Button",
        {"variant": "ghost", "size": "sm"},
    ),
)

#: The island's JSX attributes, in the form the kit tag accepts.
ISLAND_PROPS = {
    "Badge": {"variant": "secondary"},
    "Button": {"variant": "ghost", "size": "sm"},
}

_CLASS_SPLIT = re.compile(r"\s+")


class _Node:
    """One parsed HTML element with its normalized children."""

    def __init__(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tag = tag
        self.attrs = attrs
        self.children: list[_Node] = []
        self.text = ""

    def normalized(self) -> tuple[Any, ...]:
        attrs = []
        for name, value in self.attrs:
            value = "" if value is None else value
            if name == "class":
                value = " ".join(
                    sorted(token for token in _CLASS_SPLIT.split(value) if token)
                )
            attrs.append((name, value))
        attrs.sort()
        text = " ".join(self.text.split())
        return (
            self.tag,
            tuple(attrs),
            tuple(child.normalized() for child in self.children),
            text,
        )


class _FragmentParser(HTMLParser):
    """Parse one HTML fragment into a tree of normalized nodes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.roots: list[_Node] = []
        self.stack: list[_Node] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag, attrs)
        if self.stack:
            self.stack[-1].children.append(node)
        else:
            self.roots.append(node)
        self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag, attrs)
        if self.stack:
            self.stack[-1].children.append(node)
        else:
            self.roots.append(node)

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data: str) -> None:
        if self.stack:
            self.stack[-1].text += data


def parse_fragment(html: str) -> tuple[Any, ...]:
    """Return the normalized structure of a single-root HTML fragment."""
    parser = _FragmentParser()
    parser.feed(html)
    parser.close()
    if len(parser.roots) != 1:
        raise AssertionError(
            f"Expected one root element, parsed {len(parser.roots)}: {html!r}"
        )
    return parser.roots[0].normalized()


def render_django_partial(component: ParityComponent) -> str:
    """Render the Django partial through the real ``qs_ui`` tag."""
    engine = Engine(libraries={"qs_ui": "quickscale_ui.templatetags.qs_ui"})
    props = " ".join(f"{name}='{value}'" for name, value in component.props.items())
    if component.component == "Badge":
        source = "{% load qs_ui %}{% qs_badge " + props + " %}Label{% endqs_badge %}"
    elif component.component == "Button":
        source = "{% load qs_ui %}{% qs_button " + props + " %}Label{% endqs_button %}"
    else:
        raise SystemExit(f"Unsupported parity component: {component.component}")
    return engine.from_string(source).render(Context({}))


def render_react_partials() -> dict[str, str]:
    """Return each component's SSR markup from the spike's parity bundle."""
    if not PARITY_BUNDLE.is_file():
        raise FileNotFoundError(
            f"The kit parity bundle is missing: {PARITY_BUNDLE}. "
            "Run `cd quickscale_ui/spike && npm ci && npm run build`."
        )
    result = subprocess.run(
        ["node", str(PARITY_BUNDLE)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def assert_parity(
    component: ParityComponent, django_html: str, react_html: str
) -> None:
    """Fail when a partial and its React component disagree semantically."""
    expected = parse_fragment(django_html)
    actual = parse_fragment(react_html)
    if expected[0] != component.tag:
        raise AssertionError(
            f"Partial-vs-island parity failed for {component.name}: "
            f"expected a <{component.tag}> root, parsed <{expected[0]}>"
        )
    if expected != actual:
        raise AssertionError(
            f"Partial-vs-island parity failed for {component.name}:\n"
            f"Django: {django_html!r}\n"
            f"React:  {react_html!r}\n"
            f"Django structure: {expected}\n"
            f"React structure:  {actual}"
        )
