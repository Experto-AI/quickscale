"""Closed-world emission test: user-owned emitted files carry no module wiring.

Module Conventions rule 37's literal-list check, applied to the generator's
emission mapping: no Django-side user-owned emitted file may enumerate module
names or name a module URL (a namespaced route name, a module-stemmed flat
name, or a mount/route alternation), and no user-owned emitted TypeScript file
may declare the shipped module set (a typed key block, a quoted name list, a
union, or a complete flag object) or name a module route.  The server-rendered
module list resolves from settings; a single module reference — a gate, a card
entry, a navigation key — is rule 37's allowed theme surface and is not
flagged.

The same closed world covers module resource contracts: no user-owned
emitted TypeScript file may name a module's manifest-declared API resource
subpath (``stats/``), hand-write the shape a ``{parameter}`` path builder
produces (``members/${id}/role/``), or declare its payload type (``interface
CrmStats``, ``type OrgRole``).  Both live in the managed
``frontend/src/quickscaleSeam.hooks.ts`` file, rendered from the shipped
manifests' ``frontend_resources`` declarations, so a module that changes
either is covered without editing this test.  Module wiring (URL includes, shell routes,
template URLs) reaches a project only through the versioned
``quickscale_core.runtime`` library and the managed ``urls_modules.py`` /
``settings/modules.py`` files that ``apply`` regenerates, so a module release
changes no user-owned file.

The same closed world covers module CI environment values: an emitted
user-owned CI workflow (``.github/workflows/*.yml``) may not name a module's
declared CI environment variable or a declared placeholder value.  Those
values live in the managed ``.github/quickscale-ci-env`` file the workflow
loads in one step (``cat .github/quickscale-ci-env >> "$GITHUB_ENV"``), and
the names and values are derived from the shipped manifests' ``ci_env``
declarations, so a module that adds or renames a credential is covered
without editing this test.

The closed world also covers module-owned operations text: the
emitted user-owned operations guide (``OPERATIONS.md``) may not name a
module's declared operations value — a version, an event list, an endpoint,
or a declared option's name — nor a module CI value.  Those live in the
managed ``quickscale-operations.md`` page the guide links once (Markdown has
no include directive), rendered from the shipped manifests' ``operations``
declarations, so a module that changes its operations text is covered without
editing this test.

The scanned set is derived from ``get_generator_emission_mapping`` (the closed
world), not a hand-maintained path list; the managed wiring files and the
generated CI environment file are the documented exclusions.  Each detector
has a control case below proving it rejects the wiring shapes it exists to
catch.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from quickscale_core.contracts.module_catalog import MODULE_CATALOG
from quickscale_core.contracts.resolvers import load_module_manifest_with_fallback
from quickscale_core.generator import ProjectGenerator, get_generator_emission_mapping
from quickscale_core.generator.ci_environment import CI_ENVIRONMENT_RELATIVE_PATH
from quickscale_core.generator.dev_proxy_routes import DEV_PROXY_ROUTES_RELATIVE_PATH
from quickscale_core.generator.island_entries import ISLAND_ENTRIES_RELATIVE_PATH
from quickscale_core.generator.operations_page import (
    OPERATIONS_PAGE_RELATIVE_PATH,
    operations_sections,
)
from quickscale_core.project_state_hashes import DEFAULT_MANAGED_PROJECT_PATHS

_MANAGED_TS_PATHS = frozenset(
    relative_path
    for relative_path in DEFAULT_MANAGED_PROJECT_PATHS
    if relative_path.endswith(".ts")
)

_PROJECT_NAME = "emission_closed_world"
_TEMPLATE_ROOT = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "quickscale_core"
    / "generator"
    / "templates"
)

#: The managed wiring files ``apply`` regenerates: they own the module
#: wiring by design and are not user-owned.
_MANAGED_PACKAGE_PATHS = frozenset({"settings/modules.py", "urls_modules.py"})

_MODULE_NAMES = frozenset(entry.name for entry in MODULE_CATALOG)

#: The shipped module flag set: every catalog module except orgs.
_MODULE_FLAG_KEYS = frozenset(
    entry.name for entry in MODULE_CATALOG if entry.name != "orgs"
)

#: The generated managed CI environment file: the module-owned CI values
#: live there by design.
_MANAGED_CI_PATH = frozenset({CI_ENVIRONMENT_RELATIVE_PATH})

#: The generated managed island registry: it lists the declared island tags
#: and their managed Vite shims, so it is not user-owned theme source.
_MANAGED_ISLAND_PATH = frozenset({ISLAND_ENTRIES_RELATIVE_PATH})

#: The generated managed dev-proxy route list: it names the declared module
#: mounts by design, so it is not user-owned theme source.
_MANAGED_DEV_PROXY_PATH = frozenset({DEV_PROXY_ROUTES_RELATIVE_PATH})

#: The generated managed operations page: the module-owned operations text
#: lives there by design.
_MANAGED_OPERATIONS_PATH = frozenset({OPERATIONS_PAGE_RELATIVE_PATH})

#: The user-owned operations guide: it links the managed page once and names
#: no module value.
_USER_OWNED_OPERATIONS_GUIDE = "OPERATIONS.md"


def _declared_operations_values() -> frozenset[str]:
    """Return the module-owned operations values the shipped manifests declare.

    Each module's ``operations`` section declares the values its text
    references; the resolved sections carry those declared values plus the
    resolved values of the core and option tokens the text uses.  A declared
    group contributes each of its entries, which is exactly the set the
    managed ``quickscale-operations.md`` page renders and a user-owned file
    must not restate.
    """
    values: set[str] = set()
    for section in operations_sections(None):
        for value in section.values.values():
            if isinstance(value, tuple):
                values.update(entry for entry in value if entry)
            elif value:
                values.add(value)
    return frozenset(values)


_OPERATIONS_VALUES = _declared_operations_values()


def _declared_ci_environment() -> tuple[frozenset[str], frozenset[str]]:
    """Return the shipped manifests' CI variable names and placeholder values.

    Every module's ``ci_env`` declaration names an option whose declared
    default is the environment variable an enabled module's startup check
    reads; the declaration value is the non-live placeholder the managed CI
    environment file sets under it.
    """
    names: set[str] = set()
    values: set[str] = set()
    for entry in MODULE_CATALOG:
        manifest = load_module_manifest_with_fallback(entry.name)
        defaults = manifest.get_defaults()
        for option_name, placeholder in manifest.ci_env.items():
            name = str(defaults.get(option_name) or "").strip()
            if name:
                names.add(name)
            values.add(placeholder)
    return frozenset(names), frozenset(values)


_CI_ENV_NAMES, _CI_ENV_VALUES = _declared_ci_environment()


def _declared_frontend_contract() -> tuple[frozenset[str], frozenset[str]]:
    """Return the shipped manifests' frontend resource paths and payload types.

    Each module's ``frontend_resources`` section declares the API subpaths and
    payload types the managed hook file renders; a user-owned theme file must
    restate neither, because the managed hook is their one generated home.
    """
    paths: set[str] = set()
    payload_types: set[str] = set()
    for entry in MODULE_CATALOG:
        manifest = load_module_manifest_with_fallback(entry.name)
        contract = manifest.frontend_resources
        if contract is None:
            continue
        paths.update(contract.paths.values())
        payload_types.update(contract.payload_types)
    return frozenset(paths), frozenset(payload_types)


_FRONTEND_RESOURCE_PATHS, _FRONTEND_PAYLOAD_TYPES = _declared_frontend_contract()

#: A ``{parameter}`` placeholder in a declared resource path.
_RESOURCE_PLACEHOLDER = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")

#: One dynamic path segment: a JavaScript template expression, a literal
#: ``{parameter}`` placeholder, or a concrete identifier.
_RESOURCE_DYNAMIC_SEGMENT = r"(?:\$\{[^}]*\}|\{[^}]*\}|[^/\s'\"`]+)"


def _resource_template_pattern(template: str) -> re.Pattern[str] | None:
    """Return the matcher for a declared path's hand-written equivalent.

    A manifest declares ``members/{membershipId}/role/``; the managed hook
    renders a builder, so a user-owned file that writes the same path by hand
    has to spell one of the dynamic segment forms the matcher accepts.  A path
    whose only content is a placeholder (``{orgSlug}/``) carries no static
    module token to detect; its builder is the contract and the generated-hook
    tests pin it.
    """
    parts = _RESOURCE_PLACEHOLDER.split(template)
    if not any(part.strip("/") for part in parts):
        return None
    return re.compile(_RESOURCE_DYNAMIC_SEGMENT.join(re.escape(part) for part in parts))


#: A module's namespaced URL name (``quickscale_billing:pricing_page``).
_MODULE_URL_NAME = re.compile(
    r"quickscale_(?:modules_)?(?:" + "|".join(sorted(_MODULE_NAMES)) + r"):"
)

#: A module-stemmed flat name (``quickscale_crm_shell``, a shell route, and
#: likewise a command, cache key, or event name carrying the module stem).
_MODULE_FLAT_NAME = re.compile(
    r"quickscale_(?:" + "|".join(sorted(_MODULE_NAMES)) + r")_[a-z]"
)

_TEMPLATE_BRACKET_LITERAL = re.compile(r"[\[(]([^\])]*)[\])]")
_TEMPLATE_QUOTED_NAME = re.compile(r"['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]")
_TEMPLATE_PIPE_GROUP = re.compile(r"\((?:\?:)?([A-Za-z0-9_|]+)\)")

#: A TypeScript type declaration whose body can enumerate module keys
#: (``interface QuickScaleModules {``, ``type Seam = {``).
_TS_TYPE_BLOCK = re.compile(r"(?:interface|type)\s+\w+(?:\s*=\s*)?\s*\{")

#: One typed module-key member inside such a block (``auth: boolean``).
_TS_MEMBER = re.compile(
    r"^\s*(?:readonly\s+)?(" + "|".join(sorted(_MODULE_NAMES)) + r")\s*\??\s*:\s*"
    r"(?:boolean|string)\b",
    re.MULTILINE,
)

#: Two or more quoted module names joined by commas or pipes in one literal
#: run (``['auth', 'blog']``, ``'crm' | 'forms'``).
_TS_QUOTED_NAME = "['\"](?:" + "|".join(sorted(_MODULE_NAMES)) + ")['\"]"
_TS_NAME_RUN = re.compile(_TS_QUOTED_NAME + r"(?:\s*[,|]\s*" + _TS_QUOTED_NAME + r")+")

#: A key in a TypeScript object or type literal (``auth: false``,
#: ``'crm': '/crm'``), including members that open a line.
_TS_LITERAL_KEY = re.compile(
    r"(?:^|[,{;])\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?\s*[?:]",
    re.MULTILINE,
)


def _scan_kind(emitted_path: str, package_name: str) -> str | None:
    """Return the detector kind for an emitted path, or ``None`` when unscanned.

    Django-side Python means every emitted ``.py`` file outside the two
    managed wiring files: the project package, ``manage.py``, and the test
    scaffold all count.      Django-side templates are the emitted HTML under
    ``templates/``.  Emitted CI workflows are the YAML files under
    ``.github/workflows/``; the module CI values they reference live in the
    managed ``.github/quickscale-ci-env`` file. The emitted
    user-owned operations guide is ``OPERATIONS.md``; the module-owned
    operations values it references live in the managed
    ``quickscale-operations.md`` page. User-owned TypeScript is
    every emitted ``.ts``/``.tsx`` file under ``frontend/`` except the
    generated managed seam files, which carry the module set and each
    module's frontend resource contract by design, and the
    managed island registry, which lists the declared island tags and their
    shims by design, and the managed dev-proxy route list, which names
    the declared module mounts by design, and every managed ``.ts``
    destination in ``DEFAULT_MANAGED_PROJECT_PATHS`` (the managed analytics
    reader pair and shim); the user-owned analytics overrides file stays
    scanned.
    """
    if (
        emitted_path in _MANAGED_CI_PATH
        or emitted_path in _MANAGED_ISLAND_PATH
        or emitted_path in _MANAGED_DEV_PROXY_PATH
        or emitted_path in _MANAGED_OPERATIONS_PATH
    ):
        return None
    if emitted_path.startswith(".github/workflows/") and emitted_path.endswith(
        (".yml", ".yaml")
    ):
        return "ci_workflow"
    if emitted_path.endswith((".ts", ".tsx")):
        if emitted_path in _MANAGED_TS_PATHS:
            return None
        return "typescript" if emitted_path.startswith("frontend/") else None
    if emitted_path.endswith(".py"):
        if emitted_path.startswith("frontend/"):
            return None
        if emitted_path in {
            f"{package_name}/{relative}" for relative in _MANAGED_PACKAGE_PATHS
        }:
            return None
        return "python"
    if emitted_path.startswith("templates/") and emitted_path.endswith(".html"):
        return "template"
    if emitted_path == _USER_OWNED_OPERATIONS_GUIDE:
        return "operations_guide"
    return None


def _line_number(text: str, index: int) -> int:
    """Return the 1-based line number of an offset in *text*."""
    return text.count(chr(10), 0, index) + 1


def _string_violations(value: str, lineno: int) -> list[str]:
    """Return the module-wiring shapes inside one string constant."""
    violations: list[str] = []
    if _MODULE_URL_NAME.search(value):
        violations.append(f"line {lineno}: module URL name {value!r}")
    elif _MODULE_FLAT_NAME.search(value):
        violations.append(f"line {lineno}: module-stemmed name {value!r}")
    for match in _TEMPLATE_PIPE_GROUP.finditer(value):
        names = sorted(
            part for part in match.group(1).split("|") if part in _MODULE_NAMES
        )
        if len(names) >= 2:
            violations.append(
                f"line {lineno}: pipe alternation enumerates module names: "
                f"{', '.join(names)}"
            )
    return violations


def _python_violations(text: str) -> list[str]:
    """Return module-wiring violations in a Python source's string constants."""
    violations: list[str] = []
    tree = ast.parse(text)
    assigned_collections: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            assigned_collections.add(id(node.value))
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            assigned_collections.add(id(node.value))
        elif isinstance(node, ast.Return) and node.value is not None:
            assigned_collections.add(id(node.value))

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            violations.extend(_string_violations(node.value, node.lineno))
            continue
        if not isinstance(node, (ast.List, ast.Tuple, ast.Set, ast.Dict)):
            continue
        names = sorted(
            {
                inner.value
                for inner in ast.walk(node)
                if isinstance(inner, ast.Constant)
                and isinstance(inner.value, str)
                and inner.value in _MODULE_NAMES
            }
        )
        if len(names) >= 2 or (names and id(node) in assigned_collections):
            violations.append(
                f"line {node.lineno}: literal collection enumerates module "
                f"names: {', '.join(names)}"
            )
    return violations


def _template_violations(text: str) -> list[str]:
    """Return module-wiring violations found in a Django template's text."""
    violations: list[str] = []
    for match in _MODULE_URL_NAME.finditer(text):
        violations.append(
            f"line {_line_number(text, match.start())}: module URL name "
            f"{match.group(0)!r}"
        )
    for match in _MODULE_FLAT_NAME.finditer(text):
        violations.append(
            f"line {_line_number(text, match.start())}: module-stemmed name "
            f"{match.group(0)!r}"
        )
    for match in _TEMPLATE_BRACKET_LITERAL.finditer(text):
        names = sorted(
            {
                quoted.group(1)
                for quoted in _TEMPLATE_QUOTED_NAME.finditer(match.group(1))
                if quoted.group(1) in _MODULE_NAMES
            }
        )
        if len(names) >= 2:
            violations.append(
                f"line {_line_number(text, match.start())}: literal "
                f"collection enumerates module names: {', '.join(names)}"
            )
    for match in _TEMPLATE_PIPE_GROUP.finditer(text):
        names = sorted(
            part for part in match.group(1).split("|") if part in _MODULE_NAMES
        )
        if len(names) >= 2:
            violations.append(
                f"line {_line_number(text, match.start())}: pipe "
                f"alternation enumerates module names: {', '.join(names)}"
            )
    return violations


#: One import statement, including a multiline brace list.  A type import is
#: an import, not a declaration: the closed world forbids declaring a module
#: payload type in user-owned code, never importing it.
_TS_IMPORT = re.compile(
    r"^import\s+(?:type\s+)?(?:[\s\S]*?)\bfrom\s+['\"][^'\"]+['\"]\s*;?",
    re.MULTILINE,
)


def _strip_ts_imports(text: str) -> str:
    """Return *text* with its import statements removed."""
    return _TS_IMPORT.sub("", text)


def _strip_ts_comments(text: str) -> str:
    """Return *text* with line and block comments removed.

    The detector reads declarations, not prose: a control documents the
    ignored comment shapes.  The heuristic is deliberately simple — it can
    strip the tail of a string literal containing ``//``, which only removes
    text from the scan, never adds any.
    """
    without_line_comments = re.sub(r"//[^\n]*", "", text)
    return re.sub(r"/\*.*?\*/", "", without_line_comments, flags=re.DOTALL)


def _ts_type_blocks(text: str) -> Iterator[str]:
    """Yield each ``interface``/``type`` brace block's full text."""
    for match in _TS_TYPE_BLOCK.finditer(text):
        depth = 0
        for index in range(match.end() - 1, len(text)):
            if text[index] == "{":
                depth += 1
            elif text[index] == "}":
                depth -= 1
                if depth == 0:
                    yield text[match.start() : index + 1]
                    break


def _ts_brace_spans(text: str) -> Iterator[tuple[int, str]]:
    """Yield ``(offset, span_text)`` for every brace span, nested included."""
    stack: list[int] = []
    for index, char in enumerate(text):
        if char == "{":
            stack.append(index)
        elif char == "}" and stack:
            start = stack.pop()
            yield start, text[start : index + 1]


def _typescript_violations(text: str) -> list[str]:
    """Return module-wiring violations in one TypeScript source file."""
    violations: list[str] = []
    clean = _strip_ts_comments(text)
    for match in _MODULE_URL_NAME.finditer(clean):
        violations.append(
            f"line {_line_number(clean, match.start())}: module URL name "
            f"{match.group(0)!r}"
        )
    for match in _MODULE_FLAT_NAME.finditer(clean):
        violations.append(
            f"line {_line_number(clean, match.start())}: module-stemmed name "
            f"{match.group(0)!r}"
        )
    for match in _TS_NAME_RUN.finditer(clean):
        violations.append(
            f"line {_line_number(clean, match.start())}: literal list "
            f"enumerates module names: {match.group(0)!r}"
        )
    for block in _ts_type_blocks(clean):
        names = sorted({member.group(1) for member in _TS_MEMBER.finditer(block)})
        if len(names) >= 2:
            violations.append("type block enumerates module names: " + ", ".join(names))
    for offset, span in _ts_brace_spans(clean):
        keys = {match.group(1) for match in _TS_LITERAL_KEY.finditer(span)}
        if _MODULE_FLAG_KEYS <= keys:
            violations.append(
                f"line {_line_number(clean, offset)}: literal duplicates the "
                "shipped module flag set"
            )
    for resource_path in sorted(_FRONTEND_RESOURCE_PATHS):
        if _RESOURCE_PLACEHOLDER.search(resource_path):
            pattern = _resource_template_pattern(resource_path)
            if pattern is None:
                continue
            for match in pattern.finditer(clean):
                violations.append(
                    f"line {_line_number(clean, match.start())}: module resource "
                    f"path {resource_path!r}"
                )
            continue
        for match in re.finditer(re.escape(resource_path), clean):
            violations.append(
                f"line {_line_number(clean, match.start())}: module resource "
                f"subpath {resource_path!r}"
            )
    declarations = _strip_ts_imports(clean)
    for type_name in sorted(_FRONTEND_PAYLOAD_TYPES):
        pattern = re.compile(
            r"(?:^|[\n;])\s*(?:export\s+)?(?:interface|type)\s+"
            + re.escape(type_name)
            + r"\b",
            re.MULTILINE,
        )
        for match in pattern.finditer(declarations):
            violations.append(
                f"line {_line_number(clean, match.start())}: module payload "
                f"type declaration {type_name!r}"
            )
    return violations


def _ci_environment_violations(text: str) -> list[str]:
    """Return module CI environment values named in one emitted CI workflow.

    The names and placeholder values come from the shipped manifests'
    ``ci_env`` declarations: no user-owned CI workflow may name them, because
    the managed ``.github/quickscale-ci-env`` file is their one home.
    A single managed-file reference — the load step's
    ``.github/quickscale-ci-env`` path — names no module value and is not
    flagged.
    """
    violations: list[str] = []
    for name in sorted(_CI_ENV_NAMES):
        pattern = re.compile(r"\b" + re.escape(name) + r"\b")
        for match in pattern.finditer(text):
            violations.append(
                f"line {_line_number(text, match.start())}: module CI "
                f"environment variable {name!r}"
            )
    for value in sorted(_CI_ENV_VALUES):
        for match in re.finditer(re.escape(value), text):
            violations.append(
                f"line {_line_number(text, match.start())}: module CI "
                f"placeholder value {value!r}"
            )
    return violations


def _operations_guide_violations(text: str) -> list[str]:
    """Return module values named in one emitted user-owned operations guide.

    The guide names no module value: the module-owned operations values
    (derived from each module's ``operations`` declaration) live in the
    managed ``quickscale-operations.md`` page it links, and the module CI
    values live in the managed ``.github/quickscale-ci-env`` file, so a
    declared value of either kind in the guide fails.  The one legitimate
    reference — the managed page's link — names the path, not a value, and
    is not flagged; module URL names and module-stemmed flat names are
    covered by the shared shape checks.
    """
    violations: list[str] = []
    for match in _MODULE_URL_NAME.finditer(text):
        violations.append(
            f"line {_line_number(text, match.start())}: module URL name "
            f"{match.group(0)!r}"
        )
    for match in _MODULE_FLAT_NAME.finditer(text):
        violations.append(
            f"line {_line_number(text, match.start())}: module-stemmed name "
            f"{match.group(0)!r}"
        )
    for value in sorted(_OPERATIONS_VALUES):
        for match in re.finditer(re.escape(value), text):
            violations.append(
                f"line {_line_number(text, match.start())}: module operations "
                f"value {value!r}"
            )
    violations.extend(_ci_environment_violations(text))
    return violations


# ---------------------------------------------------------------------------
# Controls: each detector rejects the wiring shape it exists to catch.
# ---------------------------------------------------------------------------


def test_python_detector_rejects_a_module_name_collection() -> None:
    assert _python_violations('BUCKETS = ["blog", "forms"]\n')


def test_python_detector_rejects_a_singleton_registry() -> None:
    assert _python_violations('MODULE_URLS = {"billing": "/billing/"}\n')


def test_python_detector_rejects_a_module_url_name() -> None:
    assert _python_violations('reverse("quickscale_billing:pricing_page")\n')
    assert _python_violations('reverse("quickscale_crm_shell")\n')


def test_python_detector_rejects_a_namespaced_f_string() -> None:
    assert _python_violations('reverse(f"quickscale_blog:{name}")\n')


def test_python_detector_rejects_a_module_alternation() -> None:
    assert _python_violations(
        're_path(r"^orgs/(?!api(?:/|$))[^/]+/(?:blog|listings|members|settings)/?$", v)\n'
    )


def test_python_detector_accepts_single_references() -> None:
    # A single module name inside a call is a reference, not an enumeration;
    # a dotted package path and a bare app label are not URL names.
    assert not _python_violations('label = getattr(services, "blog")\n')
    assert not _python_violations('include("quickscale_modules_blog.urls")\n')
    assert not _python_violations('APP_LABEL = "quickscale_modules_blog"\n')


def test_template_detector_rejects_a_name_literal_collection() -> None:
    assert _template_violations('{% if kind in ["blog", "forms"] %}\n')


def test_template_detector_rejects_a_pipe_alternation() -> None:
    assert _template_violations('{% if kind in "(auth|billing)" %}\n')


def test_template_detector_rejects_a_module_url_name() -> None:
    assert _template_violations("{% url 'quickscale_blog:post_list' %}\n")
    assert _template_violations("{% url 'quickscale_crm_shell' %}\n")


def test_template_detector_accepts_single_references() -> None:
    assert not _template_violations("{% if kind == 'blog' %}\n")
    assert not _template_violations(
        "{% if 'quickscale_modules_social' in settings.INSTALLED_APPS %}\n"
    )


def test_typescript_detector_rejects_a_module_name_list() -> None:
    assert _typescript_violations("const KEYS = ['auth', 'blog']\n")


def test_typescript_detector_rejects_a_module_name_union() -> None:
    assert _typescript_violations("type SeamName = 'crm' | 'forms'\n")


def test_typescript_detector_rejects_a_typed_module_key_block() -> None:
    assert _typescript_violations(
        "interface QuickScaleModules {\n  auth: boolean\n  blog: boolean\n}\n"
    )


def test_typescript_detector_rejects_a_module_url_name() -> None:
    assert _typescript_violations("const route = 'quickscale_billing:pricing_page'\n")
    assert _typescript_violations("const shell = 'quickscale_crm_shell'\n")


def test_typescript_detector_rejects_a_complete_flag_object() -> None:
    body = "\n".join(f"    {name}: false," for name in sorted(_MODULE_FLAG_KEYS))
    assert _typescript_violations("const config = {\n" + body + "\n}\n")


def test_typescript_detector_accepts_single_references() -> None:
    # One module named at a time is a reference — a gate, a card entry, or a
    # query key — not a seam enumeration.
    assert not _typescript_violations("const card = { key: 'auth', label: 'Auth' }\n")
    assert not _typescript_violations("if (modules.crm) { openCrm() }\n")
    assert not _typescript_violations("const flags = { auth: false, blog: false }\n")
    # A path table's value overrides carry entries, not the module flag set.
    assert not _typescript_violations(
        "const paths = modulePaths({ crm: '/crm/', social: '/social',"
        " analytics: '/analytics/' })\n"
    )


def test_typescript_detector_ignores_comments() -> None:
    assert not _typescript_violations("// ['auth', 'blog']\n/* 'crm' | 'forms' */\n")


def test_typescript_detector_rejects_a_module_resource_subpath() -> None:
    assert _typescript_violations("const stats = `${crmApiBase}stats/`\n")


def test_typescript_detector_rejects_a_module_payload_type_declaration() -> None:
    assert _typescript_violations("interface CrmStats {\n  contacts: number\n}\n")
    assert _typescript_violations("type CrmStats = { contacts: number }\n")


def test_typescript_detector_rejects_a_hand_written_resource_builder_path() -> None:
    assert _typescript_violations("const path = `acme/members/${membershipId}/role/`\n")
    assert _typescript_violations("const path = 'acme/members/7/role/'\n")


def test_typescript_detector_rejects_a_payload_union_declaration() -> None:
    assert _typescript_violations(
        "export type OrgRole = 'viewer' | 'member' | 'admin' | 'owner'\n"
    )


def test_typescript_detector_accepts_a_multiline_type_import() -> None:
    # Importing a generated type is the prescribed use; only a declaration is
    # a user-owned restatement.
    assert not _typescript_violations(
        "import {\n  type OrgMember,\n  type OrgRole,\n"
        "} from '@/quickscaleSeam.hooks'\n"
    )


def test_typescript_detector_accepts_the_managed_hook_import() -> None:
    # The managed hook owns the subpath and the type; a page imports both and
    # is not flagged, which is what makes the managed file the passing control.
    assert not _typescript_violations(
        "import { CRM_RESOURCE_PATHS, type CrmStats } from '@/quickscaleSeam.hooks'\n"
        "const stats = `${crmApiBase}${CRM_RESOURCE_PATHS.stats}`\n"
    )
    # A parameterized path's builder is the managed form; only the managed
    # file carries the template itself.
    assert not _typescript_violations(
        "import { ORGS_RESOURCE_PATHS } from '@/quickscaleSeam.hooks'\n"
        "const path = ORGS_RESOURCE_PATHS.memberRole(7)\n"
    )


def test_ci_workflow_detector_rejects_a_module_credential_name() -> None:
    assert _ci_environment_violations("        POSTHOG_API_KEY: ph_test_ci\n")
    assert _ci_environment_violations("        STRIPE_SECRET_KEY: sk_test_ci\n")


def test_ci_workflow_detector_rejects_a_module_placeholder_value() -> None:
    # A placeholder under any key still leaks a module-owned CI value.
    assert _ci_environment_violations(
        "        SOME_KEY: whsec_YWFhYWFhYWFhYWFhYWFhYQ==\n"
    )


def test_ci_workflow_detector_accepts_the_managed_reference() -> None:
    # The one load step references the managed file by path, not by value.
    assert not _ci_environment_violations(
        '      run: cat .github/quickscale-ci-env >> "$GITHUB_ENV"\n'
    )
    assert not _ci_environment_violations("name: CI\non:\n  push:\n")


def test_operations_guide_detector_rejects_a_module_operations_value() -> None:
    assert _operations_guide_violations(
        "Set the webhook endpoint version to 2026-06-24.dahlia first.\n"
    )
    assert _operations_guide_violations(
        "Subscribe it to invoice.paid and the other billing events.\n"
    )
    assert _operations_guide_violations(
        "Point the endpoint at /billing/webhooks/stripe/ from the dashboard.\n"
    )


def test_operations_guide_detector_rejects_a_module_ci_value() -> None:
    assert _operations_guide_violations(
        "Set QS_BILLING_WEBHOOK_SECRET before enabling billing.\n"
    )
    assert _operations_guide_violations("Stripe CI key: sk_test_ci\n")


def test_operations_guide_detector_rejects_module_shapes() -> None:
    assert _operations_guide_violations(
        "Reverse the route 'quickscale_billing:pricing_page' for the link.\n"
    )
    assert _operations_guide_violations("Run quickscale_billing_sync nightly.\n")


def test_operations_guide_detector_accepts_the_managed_link() -> None:
    # The single link references the managed page by path, not by value.
    assert not _operations_guide_violations(
        "Module-owned details live in\n"
        "[quickscale-operations.md](quickscale-operations.md).\n"
    )
    assert not _operations_guide_violations(
        "## Module operations\n\nThe generated page carries the vendor details.\n"
    )


# ---------------------------------------------------------------------------
# The closed-world emission check.
# ---------------------------------------------------------------------------


def test_user_owned_emissions_carry_no_module_wiring(tmp_path: Path) -> None:
    """No user-owned emitted file enumerates or names modules."""
    mapping = get_generator_emission_mapping(
        _TEMPLATE_ROOT, theme="showcase_react", package_name=_PROJECT_NAME
    )
    assert mapping, "the emission mapping must be non-empty"

    output_path = tmp_path / _PROJECT_NAME
    ProjectGenerator(theme="showcase_react").generate(_PROJECT_NAME, output_path)

    detectors = {
        "python": _python_violations,
        "template": _template_violations,
        "typescript": _typescript_violations,
        "ci_workflow": _ci_environment_violations,
        "operations_guide": _operations_guide_violations,
    }
    scanned: list[str] = []
    missing: list[str] = []
    violations: list[str] = []
    for emitted_path in sorted(mapping):
        kind = _scan_kind(emitted_path, _PROJECT_NAME)
        if kind is None:
            continue
        scanned.append(emitted_path)
        file_path = output_path / emitted_path
        if not file_path.exists():
            missing.append(emitted_path)
            continue
        found = detectors[kind](file_path.read_text())
        violations.extend(f"{emitted_path}: {violation}" for violation in found)

    assert not missing, f"emitted files missing from the generated tree: {missing}"
    assert scanned, "the user-owned scan set must be non-empty"
    assert not violations, (
        "module wiring leaked into user-owned emissions:\n" + "\n".join(violations)
    )


def test_scan_set_excludes_only_the_managed_files() -> None:
    """The scan covers user-owned emissions; managed files stay out."""
    mapping = get_generator_emission_mapping(
        _TEMPLATE_ROOT, theme="showcase_react", package_name=_PROJECT_NAME
    )
    kinds = {path: _scan_kind(path, _PROJECT_NAME) for path in mapping}

    assert kinds.get(f"{_PROJECT_NAME}/urls_modules.py") is None
    assert kinds.get(f"{_PROJECT_NAME}/settings/modules.py") is None
    # The managed CI environment file is excluded; the user-owned workflow
    # that loads it is scanned.
    assert kinds.get(CI_ENVIRONMENT_RELATIVE_PATH) is None
    assert CI_ENVIRONMENT_RELATIVE_PATH in mapping
    assert kinds.get(".github/workflows/ci.yml") == "ci_workflow"
    # The managed island registry is excluded; a project island in the theme
    # is user-owned and scanned.
    assert kinds.get(ISLAND_ENTRIES_RELATIVE_PATH) is None
    assert ISLAND_ENTRIES_RELATIVE_PATH in mapping
    # The managed dev-proxy route list is excluded; it names the manifest
    # mounts by design.
    assert kinds.get(DEV_PROXY_ROUTES_RELATIVE_PATH) is None
    assert DEV_PROXY_ROUTES_RELATIVE_PATH in mapping
    assert (
        _scan_kind("frontend/src/islands/blog-reading.tsx", _PROJECT_NAME)
        == "typescript"
    )
    # The managed operations page is excluded; the user-owned guide that
    # links it is scanned.
    assert kinds.get(OPERATIONS_PAGE_RELATIVE_PATH) is None
    assert OPERATIONS_PAGE_RELATIVE_PATH in mapping
    assert kinds.get("OPERATIONS.md") == "operations_guide"

    assert kinds.get(f"{_PROJECT_NAME}/urls.py") == "python"
    assert kinds.get(f"{_PROJECT_NAME}/context_processors.py") == "python"
    assert kinds.get("templates/base.html") == "template"
    assert kinds.get("templates/dashboard.html") == "template"
    assert kinds.get("templates/index.html") is None
    # Root and test-scaffold Python are Django-side user-owned too.
    assert kinds.get("manage.py") == "python"
    assert kinds.get("tests/conftest.py") == "python"
    assert kinds.get("tests/test_example.py") == "python"
    # The theme's build-time TypeScript is user-owned and scanned, except
    # the managed analytics pair and shim; the overrides file is the
    # user-owned scanned surface.
    assert kinds.get("frontend/src/analytics.ts") is None
    assert kinds.get("frontend/src/quickscaleAnalytics.ts") is None
    assert kinds.get("frontend/src/posthog-js.d.ts") is None
    assert kinds.get("frontend/src/analyticsOverrides.ts") == "typescript"
    assert kinds.get("frontend/src/alpine.ts") == "typescript"


@pytest.mark.parametrize("module_name", sorted(_MODULE_NAMES))
def test_module_url_name_detector_matches_each_module(module_name: str) -> None:
    """The URL-name detectors cover every shipped module's names."""
    assert _MODULE_URL_NAME.search(f"quickscale_{module_name}:route")
    assert _MODULE_FLAT_NAME.search(f"quickscale_{module_name}_shell")
