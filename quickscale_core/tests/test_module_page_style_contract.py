"""Conformance checks for token-styled module page templates.

The module and page sets derive from discovery (module_conventions.md rules 8 and 37):
every module discovered under ``quickscale_modules/*/module.yml`` that ships
page templates must provide one flat
``templates/quickscale_<module>/base.html`` owning
``{% block <module>_content %}``; every page extends that base and emits no
document shell; module static files live under
``static/quickscale_<module>/{css,js,img}/``; template-tag libraries carry the
``quickscale_<module>`` stem.

Templates under ``email/`` and ``admin/`` follow the software that loads them
(rule 8 folder exceptions) and are outside the page contract.

Two accessibility rules cover the page templates themselves: a module template
never emits its own ``<main>`` landmark because the shell owns it, and every
kit form control it renders carries an accessible name from a label bound to
its ``id`` or from ``aria_label``.
"""

from __future__ import annotations

import ast
import os
import re
import shlex
import subprocess
import sys
from html.parser import HTMLParser
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from quickscale_core.contracts.module_discovery import (
    authoritative_module_names,
    discover_shipped_module_paths,
)

ROOT = Path(__file__).resolve().parents[2]

THEME_ROOT = (
    "quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react"
)
THEME_DESIGN_ROOT = f"{THEME_ROOT}/design"
THEME_TOKEN_SOURCE = f"{THEME_DESIGN_ROOT}/tokens.css"
NON_PAGE_TEMPLATE_PREFIXES = ("email/", "admin/")
NON_PAGE_TEMPLATE_NAMES = ("base.html",)
SOFTWARE_OWNED_TEMPLATE_FOLDERS = ("account", "admin")
NON_UI_TEMPLATE_TOP_LEVELS = (*SOFTWARE_OWNED_TEMPLATE_FOLDERS, "email")
NON_UI_TEMPLATE_PARTS = ("admin", "email")
SHELL_TEMPLATE_SOURCE = "quickscale_ui/src/quickscale_ui/templatetags/_shell.py"

ACCEPTED_FRONTEND_ORIGINS = (
    ("https://vite.example.test", "https://vite.example.test"),
    ("https://vite.example.test/", "https://vite.example.test"),
    ("http://127.0.0.1:45173", "http://127.0.0.1:45173"),
)

REJECTED_FRONTEND_ORIGINS = (
    "https://vite.example.test?",
    "https://vite.example.test#",
    "http://127.1",
    "http://2130706433",
    "http://0x7f000001",
    "http://0x7f.0.0.1",
    "http://0177.0.0.1",
    "http://127.0.0.0x1",
    "http://localhost:0",
    "http://é.example",
    "http://exa mple.test",
)


def _module_packages() -> dict[str, Path]:
    """Map each discovered module to its source package directory (rule 37)."""
    module_paths = discover_shipped_module_paths()
    packages: dict[str, Path] = {}
    for module_name in authoritative_module_names():
        module_path = module_paths.get(module_name)
        if module_path is not None:
            packages[module_name] = (
                module_path / "src" / f"quickscale_modules_{module_name}"
            )
    return packages


PACKAGES = _module_packages()
MODULE_NAMES = tuple(PACKAGES)
MODULE_TEMPLATE_NAMESPACES = {
    f"quickscale_{module_name}" for module_name in MODULE_NAMES
} | {f"qs_{module_name}" for module_name in MODULE_NAMES}


def _module_template_root(module_name: str) -> Path:
    return PACKAGES[module_name] / "templates" / f"quickscale_{module_name}"


def _page_templates(module_name: str) -> list[Path]:
    root = _module_template_root(module_name)
    if not root.is_dir():
        return []
    pages: list[Path] = []
    for path in sorted(root.rglob("*.html")):
        relative = path.relative_to(root).as_posix()
        if relative in NON_PAGE_TEMPLATE_NAMES:
            continue
        if relative.startswith(NON_PAGE_TEMPLATE_PREFIXES):
            continue
        if path.name.startswith("_"):
            continue
        pages.append(path)
    return pages


def _stray_page_templates(module_name: str) -> list[Path]:
    """Return ``.html`` templates outside the module's canonical namespace.

    ``templates/account/`` (django-allauth) and ``templates/admin/`` (Django
    admin) follow the software that loads them (rule 8 folder exceptions);
    every other page template must live under
    ``templates/quickscale_<module>/``.
    """
    templates_root = PACKAGES[module_name] / "templates"
    if not templates_root.is_dir():
        return []
    namespace = f"quickscale_{module_name}"
    stray: list[Path] = []
    for path in sorted(templates_root.rglob("*.html")):
        top = path.relative_to(templates_root).parts[0]
        if top in SOFTWARE_OWNED_TEMPLATE_FOLDERS or top == namespace:
            continue
        stray.append(path)
    return stray


def _block_tag_pattern(block_name: str) -> re.Pattern[str]:
    """Match a Django ``{% block <name> %}`` tag across valid spacing."""
    return re.compile(r"{%\s*block\s+" + re.escape(block_name) + r"\s*%}")


def _module_stylesheets() -> list[Path]:
    stylesheets: list[Path] = []
    for module_name in MODULE_NAMES:
        static_root = PACKAGES[module_name] / "static"
        if static_root.is_dir():
            stylesheets.extend(
                path for path in sorted(static_root.rglob("*.css")) if path.is_file()
            )
    return stylesheets


def _all_module_templates(module_name: str) -> list[Path]:
    """Return every ``.html`` template a module ships, including its page base."""
    templates_root = PACKAGES[module_name] / "templates"
    if not templates_root.is_dir():
        return []
    return sorted(templates_root.rglob("*.html"))


_MAIN_LANDMARK = re.compile(r"<main(?:\s[^>]*)?>", re.IGNORECASE)
_QS_MAIN_TAG = re.compile(r"{%\s*qs_main\b")
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_HASH_COMMENT = re.compile(r"{#.*?#}", re.DOTALL)
_DJANGO_COMMENT = re.compile(r"{%\s*comment\b.*?%}.*?{%\s*endcomment\s*%}", re.DOTALL)
_TEMPLATE_TAG = re.compile(r"{%\s*(?P<name>[a-z_]+)\b(?P<arguments>.*?)%}", re.DOTALL)
_KIT_CONTROL_NAMES = ("qs_select", "qs_input", "qs_textarea")
_BRANCH_STARTS = ("if", "for", "ifchanged")
_BRANCH_CONTINUATIONS = ("elif", "else", "empty")
_BRANCH_ENDS = ("endif", "endfor", "endifchanged")

BranchPath = tuple[tuple[int, int], ...]


def _source_without_comments(template: str) -> str:
    """Remove Django, template-tag and HTML comments before scanning."""
    source = _HASH_COMMENT.sub("", template)
    source = _DJANGO_COMMENT.sub("", source)
    return _HTML_COMMENT.sub("", source)


def _tag_attributes(tag_arguments: str) -> dict[str, str]:
    """Map a tag's ``name=value`` arguments, dropping Django filter suffixes."""
    try:
        tokens = shlex.split(tag_arguments)
    except ValueError:
        return {}
    attributes: dict[str, str] = {}
    for token in tokens:
        name, separator, value = token.partition("=")
        if separator:
            attributes[name] = value
    return attributes


def _main_landmarks(template: str) -> list[str]:
    """Return each emitted ``<main>`` element or ``qs_main`` tag in a template.

    Comments are ignored, and a longer element name such as ``<main-panel>``
    is not a landmark.  The scan cannot prove visibility; the rendered page
    tests own that.
    """
    source = _source_without_comments(template)
    landmarks = [match.group(0) for match in _MAIN_LANDMARK.finditer(source)]
    landmarks.extend(match.group(0) for match in _QS_MAIN_TAG.finditer(source))
    return landmarks


def _branch_path(stack: list[list[int]]) -> BranchPath:
    """Snapshot the branch each enclosing ``if``/``for`` frame selected."""
    return tuple((frame, branch) for frame, branch in stack)


def _is_in_scope(label_path: BranchPath, control_path: BranchPath) -> bool:
    """A label names a control only when it renders in every branch of it."""
    return control_path[: len(label_path)] == label_path


class _NativeLabelParser(HTMLParser):
    """Collect native label targets with their source positions."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.labels: list[tuple[tuple[int, int], str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "label":
            return
        for name, value in attrs:
            if name == "for" and value:
                self.labels.append((self.getpos(), value))


def _source_offset(source: str, position: tuple[int, int]) -> int:
    """Convert an ``HTMLParser`` line/column position to a character offset."""
    line, column = position
    start = 0
    for _ in range(line - 1):
        start = source.index("\n", start) + 1
    return start + column


def _form_control_events(
    template: str,
) -> tuple[list[tuple[BranchPath, str]], list[tuple[BranchPath, dict[str, str], str]]]:
    """Return label and kit-control events with their branch paths.

    Template tags are walked once so an ``{% if %}``/``{% elif %}``/``{% else %}``
    or ``{% for %}/{% empty %}`` branch is part of every label's and control's
    path; a native label inherits the path of the last tag before it.
    """
    source = _source_without_comments(template)
    stack: list[list[int]] = []
    next_frame = 0
    tag_positions: list[tuple[int, BranchPath]] = []
    labels: list[tuple[BranchPath, str]] = []
    controls: list[tuple[BranchPath, dict[str, str], str]] = []
    for match in _TEMPLATE_TAG.finditer(source):
        name = match.group("name")
        if name in _BRANCH_STARTS:
            stack.append([next_frame, 0])
            next_frame += 1
        elif name in _BRANCH_CONTINUATIONS and stack:
            stack[-1][1] += 1
        elif name in _BRANCH_ENDS and stack:
            stack.pop()
        path = _branch_path(stack)
        tag_positions.append((match.start(), path))
        if name == "qs_label":
            target = _tag_attributes(match.group("arguments")).get("for_id", "")
            if target:
                labels.append((path, target))
        elif name in _KIT_CONTROL_NAMES:
            controls.append(
                (path, _tag_attributes(match.group("arguments")), match.group(0))
            )

    parser = _NativeLabelParser()
    parser.feed(source)
    for position, target in parser.labels:
        offset = _source_offset(source, position)
        path: BranchPath = ()
        for tag_start, tag_path in tag_positions:
            if tag_start > offset:
                break
            path = tag_path
        labels.append((path, target))
    return labels, controls


def _unnamed_kit_form_controls(template: str) -> list[str]:
    """Return kit form controls with neither ``aria_label`` nor a label in scope.

    A label names a control only when the label's branch path is a prefix of
    the control's, so a label in a sibling ``if``/``elif``/``else`` branch does
    not count.  A dynamic ``aria_label`` that resolves empty, or a label
    supplied by an included partial, is outside a source scan; the rendered
    page tests cover the shipped call sites.
    """
    labels, controls = _form_control_events(template)
    unnamed: list[str] = []
    for control_path, attributes, markup in controls:
        if attributes.get("aria_label"):
            continue
        control_id = attributes.get("id", "")
        named = bool(control_id) and any(
            target == control_id and _is_in_scope(label_path, control_path)
            for label_path, target in labels
        )
        if not named:
            unnamed.append(markup)
    return unnamed


def _is_normal_ui_template(relative: Path) -> bool:
    """Return whether a template from a module's templates root is normal UI.

    Admin, allauth account and email templates follow the software that renders
    them.  Underscore partials, such as a shell-owned banner, are normal UI
    templates even though they are not standalone pages.
    """
    if relative.parts and relative.parts[0] in NON_UI_TEMPLATE_TOP_LEVELS:
        return False
    return not any(part in NON_UI_TEMPLATE_PARTS for part in relative.parts[:-1])


def _normal_ui_templates(module_name: str) -> list[Path]:
    """Return a module's normal project-UI templates, including partials."""
    templates_root = PACKAGES[module_name] / "templates"
    if not templates_root.is_dir():
        return []
    return [
        path
        for path in _all_module_templates(module_name)
        if _is_normal_ui_template(path.relative_to(templates_root))
    ]


class _InlineStyleAndButtonParser(HTMLParser):
    """Collect inline style attributes and raw button elements."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.style_tags: list[str] = []
        self.button_count = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if any(name.lower() == "style" for name, _ in attrs):
            self.style_tags.append(tag.lower())
        if tag.lower() == "button":
            self.button_count += 1


_TEMPLATE_TOKEN = re.compile(r"{%[\s\S]*?%}|{{[\s\S]*?}}")
_TEMPLATE_TOKEN_PLACEHOLDER = " __QS_TEMPLATE_TOKEN__ "


def _inline_style_and_raw_button_violations(template: str) -> list[str]:
    """Return inline style attributes and raw button elements in a template.

    Template tokens are replaced after comments with a spaced placeholder so a
    conditional attribute such as ``{% if n > 0 %}style="..."{% endif %}`` or
    an unquoted variable value ``id={{ item_id }}`` keeps its surrounding
    attributes visible to the HTML parser.
    """
    source = _TEMPLATE_TOKEN.sub(
        _TEMPLATE_TOKEN_PLACEHOLDER, _source_without_comments(template)
    )
    parser = _InlineStyleAndButtonParser()
    parser.feed(source)
    violations = [
        f"<{tag}> carries an inline style attribute" for tag in parser.style_tags
    ]
    violations.extend(
        "raw <button> element; render through qs_button"
        for _ in range(parser.button_count)
    )
    return violations


def _shell_module_template_names(source: str) -> list[str]:
    """Return module-template names the kit shell source references."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and node.value.endswith(".html")
            and "/" in node.value
            and node.value.split("/", 1)[0] in MODULE_TEMPLATE_NAMESPACES
        ):
            names.add(node.value)
    return sorted(names)


def _shell_owned_module_templates() -> list[Path]:
    """Resolve the module templates the kit shell renders from its source."""
    source = (ROOT / SHELL_TEMPLATE_SOURCE).read_text(encoding="utf-8")
    templates: list[Path] = []
    for name in _shell_module_template_names(source):
        matches = [
            package / "templates" / name
            for package in PACKAGES.values()
            if (package / "templates" / name).is_file()
        ]
        assert len(matches) == 1, f"shell template {name!r} resolves to {matches}"
        templates.append(matches[0])
    return templates


def test_main_landmark_scan_separates_rejecting_and_accepting_controls() -> None:
    """The pre-fix analytics markup is rejected and a shell page root passes."""
    rejecting = '<div id="analytics-root"><main><h1>Analytics</h1></main></div>'
    accepting = '<div class="mx-auto w-full max-w-6xl space-y-6"><h1>CRM</h1></div>'

    assert _main_landmarks(rejecting)
    assert not _main_landmarks(accepting)


def test_main_landmark_scan_ignores_comments_and_prefixes_but_refuses_qs_main() -> None:
    """A commented tag and a longer element name are not landmarks; qs_main is."""
    assert not _main_landmarks("<!-- <main> --><main-panel></main-panel>")
    assert _main_landmarks("{% qs_main %}Body{% endqs_main %}")


def test_accessible_name_scan_separates_rejecting_and_accepting_controls() -> None:
    """The pre-fix orgs select is rejected; labelled and named selects pass."""
    rejecting = '{% qs_select name="role" %}<option>Member</option>{% endqs_select %}'
    accepting_by_label = (
        '{% qs_label for_id="listing-filter-status" %}Status{% endqs_label %}'
        '{% qs_select name="status" id="listing-filter-status" %}'
        "<option>All</option>{% endqs_select %}"
    )
    accepting_by_aria_label = (
        '{% qs_select name="role" aria_label="Role for Ada" %}'
        "<option>Member</option>{% endqs_select %}"
    )

    assert _unnamed_kit_form_controls(rejecting)
    assert not _unnamed_kit_form_controls(accepting_by_label)
    assert not _unnamed_kit_form_controls(accepting_by_aria_label)


_SHARED_ID_LABEL = "{% qs_label for_id=row.id %}{{ row.field.label }}{% endqs_label %}"


def _shared_id_branches(
    select_label: str,
    textarea_label: str,
    input_label: str,
) -> str:
    """Mirror the forms page's mutually exclusive field branches."""
    return (
        '{% if row.field.field_type == "select" %}'
        + select_label
        + "{% qs_select name=row.field.name id=row.id %}{% endqs_select %}"
        + '{% elif row.field.field_type == "textarea" %}'
        + textarea_label
        + "{% qs_textarea name=row.field.name id=row.id %}{% endqs_textarea %}"
        + "{% else %}"
        + input_label
        + "{% qs_input name=row.field.name id=row.id %}"
        + "{% endif %}"
    )


def test_accessible_name_scan_rejects_one_unlabelled_shared_id_branch() -> None:
    """Mutually exclusive branches that share a loop id still need their label."""
    accepting = _shared_id_branches(
        _SHARED_ID_LABEL,
        _SHARED_ID_LABEL,
        _SHARED_ID_LABEL,
    )
    rejecting = _shared_id_branches("", _SHARED_ID_LABEL, _SHARED_ID_LABEL)

    assert not _unnamed_kit_form_controls(accepting)
    assert _unnamed_kit_form_controls(rejecting)


def test_accessible_name_scan_rejects_a_label_moved_to_a_sibling_branch() -> None:
    """Moving the select's label into the textarea branch leaves the select unnamed."""
    rejecting = _shared_id_branches(
        "",
        _SHARED_ID_LABEL + _SHARED_ID_LABEL,
        _SHARED_ID_LABEL,
    )

    assert _unnamed_kit_form_controls(rejecting)


def test_accessible_name_scan_ignores_annotated_django_comments() -> None:
    """A label inside a commented-out block with a note does not name a control."""
    commented_label = (
        '{% comment "Optional note" %}'
        + _SHARED_ID_LABEL
        + "{% endcomment %}"
        + "{% qs_select name=row.field.name id=row.id %}{% endqs_select %}"
    )

    assert _unnamed_kit_form_controls(commented_label)


def test_accessible_name_scan_reads_native_label_attributes() -> None:
    """A spaced or single-quoted ``for`` binds; attribute text and data-for do not."""
    labelled = (
        "<label for = 'native-id'>Label</label>"
        "{% qs_input name='field' id='native-id' %}"
    )
    attribute_text = (
        "<label title='example for=\"native-id\"'>Label</label>"
        "{% qs_input name='field' id='native-id' %}"
    )
    data_for = (
        '<label data-for="native-id">Label</label>'
        "{% qs_input name='field' id='native-id' %}"
    )

    assert not _unnamed_kit_form_controls(labelled)
    assert _unnamed_kit_form_controls(attribute_text)
    assert _unnamed_kit_form_controls(data_for)


@pytest.mark.parametrize("module_name", MODULE_NAMES)
def test_module_templates_keep_the_shell_main_landmark(module_name: str) -> None:
    offenders = [
        path
        for path in _all_module_templates(module_name)
        if _main_landmarks(path.read_text())
    ]
    assert not offenders, (
        f"module templates must not emit their own <main> landmark: {offenders}"
    )


@pytest.mark.parametrize("module_name", MODULE_NAMES)
def test_module_kit_form_controls_have_an_accessible_name(module_name: str) -> None:
    offenders = [
        (path, _unnamed_kit_form_controls(path.read_text()))
        for path in _all_module_templates(module_name)
    ]
    offenders = [(path, tags) for path, tags in offenders if tags]
    assert not offenders, (
        "module kit form controls need an aria_label or an id bound to a label: "
        f"{offenders}"
    )


def test_normal_ui_template_scan_excludes_admin_account_and_email_trees() -> None:
    """Admin, account and email templates follow their own software."""
    assert not _is_normal_ui_template(
        Path("admin/quickscale_demo/widget/change_list.html")
    )
    assert not _is_normal_ui_template(Path("account/login.html"))
    assert not _is_normal_ui_template(Path("quickscale_demo/email/base_email.html"))
    assert _is_normal_ui_template(Path("quickscale_demo/page.html"))
    assert _is_normal_ui_template(Path("quickscale_demo/_partial.html"))


def test_inline_style_and_raw_button_scan_separates_rejecting_and_accepting() -> None:
    """A style attribute and raw button are refused; kit tags are accepted."""
    rejecting = '<div style="color: #dc2626;"><button type="submit">Exit</button></div>'
    accepting = (
        '{% qs_alert variant="destructive" %}'
        "{% qs_alert_title %}VIEW-AS DEBUG MODE{% endqs_alert_title %}"
        '{% qs_button type="submit" %}Exit debug mode{% endqs_button %}'
        "{% endqs_alert %}"
    )

    violations = _inline_style_and_raw_button_violations(rejecting)
    assert any("inline style attribute" in violation for violation in violations)
    assert any("raw <button>" in violation for violation in violations)
    assert _inline_style_and_raw_button_violations(accepting) == []


def test_inline_style_scan_ignores_comments_and_attribute_text() -> None:
    """Comments and non-style attribute text do not trigger the scan."""
    ignored = (
        '<!-- <button style="color: red"> -->'
        '{% comment %}<button style="x">{% endcomment %}'
        '<a title="style=none" href="/">Link</a>'
    )

    assert _inline_style_and_raw_button_violations(ignored) == []


def test_inline_style_scan_catches_template_conditional_attribute() -> None:
    """A conditional style attribute inside an opening tag is still refused."""
    conditional = '<div {% if n > 0 %}style="color:red"{% endif %}>Warning</div>'
    conditional_button = "{% if n > 0 %}<button>Exit</button>{% endif %}"

    assert _inline_style_and_raw_button_violations(conditional)
    assert _inline_style_and_raw_button_violations(conditional_button)


def test_inline_style_scan_keeps_attributes_after_an_unquoted_variable() -> None:
    """An unquoted variable value does not swallow the following style attribute."""
    unquoted_variable = '<div id={{ item_id }} style="color:red">Warning</div>'

    assert _inline_style_and_raw_button_violations(unquoted_variable)


def test_shell_module_template_discovery_reads_module_template_references() -> None:
    """Only shell references to module HTML templates are discovered."""
    source = (
        '_BANNER_TEMPLATE = "quickscale_orgs/_debug_banner.html"\n'
        '_KIT_TEMPLATE = "qs_ui/alert.html"\n'
        '_SCRIPT = "quickscale_orgs/not-a-template.js"\n'
    )

    assert _shell_module_template_names(source) == [
        "quickscale_orgs/_debug_banner.html"
    ]


def test_shell_owned_module_templates_are_discovered_and_clean() -> None:
    """Shell-owned module partials are discovered and follow the kit UI contract."""
    shell_templates = _shell_owned_module_templates()
    assert shell_templates, "the kit shell should render a module template"
    scanned = {
        path
        for module_name in MODULE_NAMES
        for path in _normal_ui_templates(module_name)
    }
    for path in shell_templates:
        assert path in scanned, f"{path} is missing from the normal UI template scan"
        assert _inline_style_and_raw_button_violations(path.read_text()) == [], path


@pytest.mark.parametrize("module_name", MODULE_NAMES)
def test_module_ui_templates_use_kit_controls_without_inline_styles(
    module_name: str,
) -> None:
    offenders: list[tuple[Path, list[str]]] = []
    for path in _normal_ui_templates(module_name):
        violations = _inline_style_and_raw_button_violations(path.read_text())
        if violations:
            offenders.append((path, violations))
    assert not offenders, (
        "normal module UI templates must use kit controls and avoid inline styles: "
        f"{offenders}"
    )


@pytest.mark.parametrize("module_name", MODULE_NAMES)
def test_module_pages_extend_one_flat_module_base(module_name: str) -> None:
    stray = _stray_page_templates(module_name)
    assert not stray, (
        f"page templates must live under templates/quickscale_{module_name}/: {stray}"
    )

    pages = _page_templates(module_name)
    if not pages:
        pytest.skip(f"{module_name} ships no page templates")

    base = _module_template_root(module_name) / "base.html"
    assert base.is_file(), f"{module_name} pages need {base}"

    base_content = base.read_text()
    assert '{% extends "base.html" %}' in base_content, base
    assert _block_tag_pattern("content").search(base_content), base
    assert _block_tag_pattern(f"{module_name}_content").search(base_content), base
    assert "<html" not in base_content.lower(), base

    for page in pages:
        content = page.read_text()
        assert f'{{% extends "quickscale_{module_name}/base.html" %}}' in content, page
        assert _block_tag_pattern(f"{module_name}_content").search(content), page
        assert not _block_tag_pattern("content").search(content), page
        assert "<html" not in content.lower(), page
        assert "<!doctype" not in content.lower(), page


def test_module_bases_load_stylesheets_through_the_parent_block() -> None:
    for module_name in MODULE_NAMES:
        base = _module_template_root(module_name) / "base.html"
        if not base.is_file():
            continue
        content = base.read_text()
        assert "<style" not in content.lower(), base
        stylesheets = re.findall(r"{%\s*static\s+'([^']+\.css)'", content)
        if not stylesheets:
            continue
        assert "{% block extra_css %}" in content, base
        assert "{{ block.super }}" in content, base


@pytest.mark.parametrize("module_name", MODULE_NAMES)
def test_module_static_files_follow_the_quickscale_stem(module_name: str) -> None:
    static_root = PACKAGES[module_name] / "static"
    if not static_root.is_dir():
        pytest.skip(f"{module_name} ships no static files")

    files = sorted(
        path
        for path in static_root.rglob("*")
        if path.is_file() and not path.name.startswith(".")
    )
    assert files, static_root
    for path in files:
        relative = path.relative_to(static_root)
        assert relative.parts[0] == f"quickscale_{module_name}", path
        assert len(relative.parts) >= 2 and relative.parts[1] in {
            "css",
            "js",
            "img",
        }, path


@pytest.mark.parametrize("module_name", MODULE_NAMES)
def test_module_template_static_references_resolve(module_name: str) -> None:
    template_root = _module_template_root(module_name)
    if not template_root.is_dir():
        pytest.skip(f"{module_name} ships no templates")

    references: set[str] = set()
    for path in sorted(template_root.rglob("*")):
        if not path.is_file() or path.suffix not in {".html", ".txt"}:
            continue
        references.update(re.findall(r"{%\s*static\s+'([^']+)'", path.read_text()))

    for reference in sorted(references):
        assert reference.startswith(f"quickscale_{module_name}/"), reference
        assert (PACKAGES[module_name] / "static" / reference).is_file(), reference


@pytest.mark.parametrize("module_name", MODULE_NAMES)
def test_module_template_tag_libraries_carry_the_stem(module_name: str) -> None:
    templatetags = PACKAGES[module_name] / "templatetags"
    if not templatetags.is_dir():
        pytest.skip(f"{module_name} ships no template-tag libraries")

    libraries = [
        path for path in sorted(templatetags.glob("*.py")) if path.name != "__init__.py"
    ]
    assert libraries, f"{templatetags} has no library module"
    for library in libraries:
        stem = library.stem
        assert stem == f"quickscale_{module_name}" or stem.startswith(
            f"quickscale_{module_name}_"
        ), library


@pytest.mark.parametrize(
    "stylesheet",
    _module_stylesheets(),
    ids=lambda path: path.name,
)
def test_module_stylesheets_use_shared_tokens(stylesheet: Path) -> None:
    content = stylesheet.read_text()

    assert "var(--" in content
    assert "hsl(var(" not in content
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", content)
    assert not re.search(r"\brgba?\(", content)


@pytest.mark.parametrize(
    ("stylesheet", "required_rules"),
    [
        (
            "quickscale_modules/blog/src/quickscale_modules_blog/static/"
            "quickscale_blog/css/prose.css",
            (".blog-prose ul", "list-style: disc", "list-style: decimal"),
        ),
    ],
)
def test_semantic_module_lists_restore_markers_after_tailwind_preflight(
    stylesheet: str,
    required_rules: tuple[str, ...],
) -> None:
    content = (ROOT / stylesheet).read_text()

    for required_rule in required_rules:
        assert required_rule in content


def test_affected_presentation_references_only_canonical_tokens() -> None:
    token_source = (ROOT / THEME_TOKEN_SOURCE).read_text()
    canonical_tokens = set(re.findall(r"(--[a-z0-9-]+)\s*:", token_source))

    for module_name in MODULE_NAMES:
        package = PACKAGES[module_name]
        for pattern in ("*.css", "*.html", "*.js"):
            for path in package.rglob(pattern):
                if "admin" in path.relative_to(package).parts:
                    continue
                referenced_tokens = set(
                    re.findall(r"var\((--[a-z0-9-]+)", path.read_text())
                )
                assert referenced_tokens <= canonical_tokens, (
                    f"{path} references undefined tokens: "
                    f"{sorted(referenced_tokens - canonical_tokens)}"
                )


def test_auth_script_uses_token_backed_strength_utilities() -> None:
    auth_script = (
        PACKAGES["auth"] / "static" / "quickscale_auth" / "js" / "auth.js"
    ).read_text()

    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", auth_script)
    assert ".style.color" not in auth_script
    for utility in ("text-destructive", "text-accent-foreground", "text-primary"):
        assert utility in auth_script


def test_auth_script_dismisses_the_kit_message_region() -> None:
    auth_script = (
        PACKAGES["auth"] / "static" / "quickscale_auth" / "js" / "auth.js"
    ).read_text()

    assert "#qs-messages .qs-alert" in auth_script
    assert ".qs-shell-alert" in auth_script


def test_generated_shell_defines_the_module_block_contract() -> None:
    shell = (ROOT / THEME_ROOT / "templates/base.html.j2").read_text()

    for block in ("title", "extra_css", "content", "extra_js"):
        assert f"{{% block {block} %}}" in shell
    for block in ("head_extra", "header", "nav", "footer", "scripts"):
        assert f"{{% block {block} %}}" in shell


def test_generated_shell_renders_through_the_kit() -> None:
    shell = (ROOT / THEME_ROOT / "templates/base.html.j2").read_text()

    assert "{% load static qs_ui %}" in shell
    for tag in (
        "{% qs_page_metadata %}",
        "{% qs_header %}",
        "{% qs_main %}",
        "{% qs_messages %}",
        "{% qs_footer %}",
        "{% qs_theme_toggle %}",
        "{% qs_shell_banner %}",
    ):
        assert tag in shell
    assert "<style>" not in shell
    assert "settings.QS_SOCIAL" not in shell


def test_generated_shell_loads_the_react_token_source() -> None:
    theme = ROOT / THEME_ROOT
    token_source = (ROOT / THEME_TOKEN_SOURCE).read_text()
    entry = (theme / "src/index.css").read_text()
    shell = (theme / "templates/base.html.j2").read_text()

    assert "--primary:" in token_source
    assert "--radius:" in token_source
    assert '@import "../design/tokens.css"' in entry
    assert "frontend/assets/index.css" in shell
    assert "settings.QS_FRONTEND_ORIGIN" in shell
    assert "{% if settings.DEBUG %}" in shell
    assert "{% qs_shell_head %}" in shell
    assert "{% qs_shell_scripts %}" in shell
    assert 'const key = "qs-theme";' not in shell
    assert "theme-storage" not in shell
    assert "--primary:" not in shell


def test_generated_shell_resolves_tokens_for_development_and_production(
    generated_project_path: Path,
) -> None:
    shell = (generated_project_path / "templates" / "base.html").read_text()
    vite_config = (generated_project_path / "frontend" / "vite.config.ts").read_text()
    local_settings = (
        generated_project_path / "testproject" / "settings" / "local.py"
    ).read_text()

    assert (generated_project_path / "frontend" / "src" / "index.css").is_file()
    assert (
        generated_project_path / "frontend" / "src" / "quickscaleSources.css"
    ).is_file()
    generated_design = generated_project_path / "frontend" / "design"
    assert (generated_design / "tokens.css").is_file()
    assert not (generated_design / "tailwind.preset.js").exists()
    assert (generated_design / "fonts").is_dir()
    assert (generated_design / "brand").is_dir()
    assert (
        '@import "../design/tokens.css"'
        in (generated_project_path / "frontend" / "src" / "index.css").read_text()
    )
    assert (
        '@import "./quickscaleSources.css"'
        in (generated_project_path / "frontend" / "src" / "index.css").read_text()
    )
    assert "tailwindcss()" in vite_config
    assert "{% if settings.DEBUG %}" in shell
    live_token_href = (
        "{{ settings.QS_FRONTEND_ORIGIN|default:'http://localhost:5173' }}"
        "/static/frontend/src/index.css"
    )
    assert live_token_href in shell
    assert "def _quickscale_validate_frontend_host_port" in local_settings
    assert (
        "QS_FRONTEND_HOST_PORT = _quickscale_validate_frontend_host_port("
        in local_settings
    )
    assert "frontend_origin(config)" in local_settings
    assert "def _quickscale_validate_frontend_origin" in local_settings
    assert "must be a canonical HTTP(S) origin" in local_settings
    assert 'f"http://localhost:{QS_FRONTEND_HOST_PORT}"' in local_settings
    assert "{% static 'frontend/assets/index.css' %}" in shell
    assert "base: '/static/frontend/'" in vite_config
    assert "port: 5173" in vite_config
    assert "strictPort: true" in vite_config
    assert "QS_FRONTEND_HOST_PORT" in vite_config
    assert "http://localhost:${frontendHostPort}" in vite_config
    assert "QS_FRONTEND_ORIGIN" in vite_config
    assert "allowedHosts: frontendAllowedHosts" in vite_config
    assert "name: 'quickscale-exact-host'" in vite_config
    assert "server.middlewares.use" in vite_config
    assert "prependListener(" in vite_config
    assert "return requestHost === frontendOrigin.host" in vite_config
    assert (
        "QS_STATIC_DEV_PROXY_PATTERN = "
        "'^/static(?:$|/(?!frontend(?:/|$)))'" in vite_config
    )
    assert "proxy: quickscaleDevProxy()" in vite_config
    assert "'/static':" not in vite_config


def test_generated_debug_workflows_keep_vite_available(
    generated_project_path: Path,
) -> None:
    compose = (generated_project_path / "docker-compose.yml").read_text()
    readme = (generated_project_path / "README.md").read_text()

    assert "corepack pnpm run build && corepack pnpm run dev --host 0.0.0.0" in compose
    assert "--config.fetch-retries=5" in compose
    assert '"${QS_FRONTEND_HOST_PORT:-5173}:5173"' in compose
    assert compose.count("QS_FRONTEND_HOST_PORT=${QS_FRONTEND_HOST_PORT:-5173}") == 2
    assert compose.count("QS_FRONTEND_ORIGIN=${QS_FRONTEND_ORIGIN:-}") == 2
    assert "process.env.QS_FRONTEND_ORIGIN||('http://localhost:'+port)" in compose
    assert "headers:{Host:host}" in compose
    assert "path:'/static/frontend/src/index.css'" in compose
    assert "retries: 120" in compose
    assert "condition: service_healthy" in compose
    assert "pnpm --dir frontend build && pnpm --dir frontend dev" in readme
    assert "In a second terminal, from the project root" in readme


def test_generated_local_settings_origin_validators(
    generated_project_path: Path,
) -> None:
    local_settings = (
        generated_project_path / "testproject" / "settings" / "local.py"
    ).read_text()
    vite_config = (generated_project_path / "frontend" / "vite.config.ts").read_text()
    parsed_settings = ast.parse(local_settings)
    validator_nodes = [
        node
        for node in parsed_settings.body
        if isinstance(node, ast.FunctionDef)
        and node.name
        in {
            "_quickscale_canonical_frontend_hostname",
            "_quickscale_validate_frontend_host_port",
            "_quickscale_validate_frontend_origin",
        }
    ]
    namespace = {"ip_address": ip_address, "re": re, "urlsplit": urlsplit}
    exec(
        compile(
            ast.Module(body=validator_nodes, type_ignores=[]),
            "<generated-local-settings-origin-validators>",
            "exec",
        ),
        namespace,
    )
    host_port_validator = namespace["_quickscale_validate_frontend_host_port"]
    validator = namespace["_quickscale_validate_frontend_origin"]

    assert host_port_validator("1") == 1
    assert host_port_validator("5173") == 5173
    assert host_port_validator("65535") == 65535
    for configured_port in (
        "0",
        "-1",
        "+5173",
        "05173",
        "65536",
        "999999999999999999999999999999999999",
        "not-a-port",
    ):
        with pytest.raises(ValueError, match="must be between 1 and 65535"):
            host_port_validator(configured_port)
    assert "QS_FRONTEND_HOST_PORT must be between 1 and 65535" in vite_config

    for configured_origin, canonical_origin in ACCEPTED_FRONTEND_ORIGINS:
        assert validator(configured_origin) == canonical_origin

    for configured_origin in REJECTED_FRONTEND_ORIGINS:
        with pytest.raises(ValueError, match="must be a canonical HTTP\\(S\\) origin"):
            validator(configured_origin)
    assert "QS_FRONTEND_ORIGIN must be an HTTP(S) origin" in vite_config


def test_generated_local_settings_bracket_an_ipv6_dev_server_host(
    generated_project_path: Path,
) -> None:
    """django-vite receives a bracketed IPv6 authority, not a bare address."""
    shim_dir = generated_project_path.parent / "ipv6-shims"
    shim_dir.mkdir()
    (shim_dir / "dj_database_url.py").write_text(
        "from urllib.parse import urlsplit\n"
        "\n"
        "\n"
        "def parse(url, conn_max_age=0, conn_health_checks=False, engine=None, **kwargs):\n"
        "    parts = urlsplit(url)\n"
        "    return {\n"
        "        'ENGINE': engine or 'django.db.backends.postgresql',\n"
        "        'NAME': (parts.path or '/').lstrip('/'),\n"
        "        'USER': parts.username or '',\n"
        "        'PASSWORD': parts.password or '',\n"
        "        'HOST': parts.hostname or '',\n"
        "        'PORT': str(parts.port or ''),\n"
        "        'CONN_MAX_AGE': conn_max_age,\n"
        "        'CONN_HEALTH_CHECKS': conn_health_checks,\n"
        "    }\n",
        encoding="utf-8",
    )
    environment = dict(os.environ)
    environment.update(
        {
            "QS_FRONTEND_ORIGIN": "http://[::1]:5173",
            "DATABASE_URL": "postgresql://probe:probe@localhost:5432/probe",
            "ALLOWED_HOSTS": "localhost",
            "PYTHONPATH": os.pathsep.join(
                part
                for part in (
                    str(shim_dir),
                    str(generated_project_path),
                    environment.get("PYTHONPATH"),
                )
                if part
            ),
        }
    )
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from django.conf import settings\n"
                "settings.configure(STATIC_URL='/static/')\n"
                "from testproject.settings.local import DJANGO_VITE\n"
                "from django_vite.core.asset_loader import (\n"
                "    DjangoViteAppClient, DjangoViteConfig,\n"
                ")\n"
                "client = DjangoViteAppClient(DjangoViteConfig(**DJANGO_VITE['default']))\n"
                "print(client.get_dev_server_url(\n"
                "    'src/islands/quickscale/qs-blog-reading-progress.ts'\n"
                "))\n"
            ),
        ],
        cwd=generated_project_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == (
        "http://[::1]:5173/static/frontend/src/islands/quickscale/"
        "qs-blog-reading-progress.ts"
    )


def test_island_dependency_plugin_uses_vite_resolution() -> None:
    """External module imports must keep Vite's optimizer in charge.

    Returning ``require.resolve`` paths from the pre-resolution plugin served
    React's CommonJS files to the browser, so the dev-server island failed
    before mounting. The plugin must ask Vite's resolver from the frontend
    entry instead, which yields the optimized ESM dependency.
    """
    vite_config = (ROOT / THEME_ROOT / "vite.config.ts").read_text()

    assert "this.resolve(source, path.join(__dirname, 'src/main.tsx')," in vite_config
    assert "skipSelf: true" in vite_config
    assert "createRequire" not in vite_config


def test_generated_react_hosts_do_not_override_the_shell_token_stylesheet(
    generated_project_path: Path,
) -> None:
    templates = generated_project_path / "templates"
    live_token_href = (
        "{{ settings.QS_FRONTEND_ORIGIN|default:'http://localhost:5173' }}"
        "/static/frontend/src/index.css"
    )

    assert live_token_href in (templates / "base.html").read_text()
    assert not (templates / "index.html").exists()
    for relative_path in ("social/link_tree.html", "social/embeds.html"):
        social_host = (templates / relative_path).read_text()
        assert "frontend/assets/index.css" not in social_host
