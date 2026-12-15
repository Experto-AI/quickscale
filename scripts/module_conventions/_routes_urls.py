"""
Rule 7's URL mounts, route names, and mount-literal mechanics.

Implementation detail of :mod:`scripts.module_conventions.rules_routes`; that
module keeps rule 37's module-name exception tables (``rule_37`` exempts only
``rules_routes.py``), orchestrates the rule's ordered finding groups, and
re-exports every name defined here, so existing import paths and test patch
targets keep working.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from scripts.module_conventions.core import (
    SNAKE_CASE,
    Corpus,
    Module,
    _call_func_name,
    _declared_url_mounts,
    _keyword,
    _literal,
    _parse,
    _string_assignments,
    _wiring_projection,
    module_packages,
)

#: Adapter keywords and assignment targets whose values must come only from
#: the module manifest (Module Wiring Authority): the wiring fields an
#: adapter may project, never declare as Python literals.
WIRING_LITERAL_FIELDS = (
    "apps",
    "middleware",
    "url_includes",
    "pre_home_url_includes",
)


def _declares_literal_wiring(value: ast.expr) -> bool:
    """
    Return True when a non-empty list/tuple literal hard-codes module wiring.

    The manifest is the only place that sets a module's apps, middleware, and
    URL mounts, so an adapter naming literal wiring entries violates it.  An
    *empty* literal declares nothing at all: it is how a switched-off module
    mounts none of its public URLs (rule 1), so it stays allowed and the check
    must not flag it.
    """
    return isinstance(value, (ast.List, ast.Tuple)) and bool(value.elts)


def _keyword_literal_wiring_violations(module: Module, node: ast.Call) -> list[str]:
    """Return rule 7 violations for one call's literal wiring keywords."""
    violations: list[str] = []
    for keyword in node.keywords:
        if keyword.arg in WIRING_LITERAL_FIELDS and _declares_literal_wiring(keyword.value):
            violations.append(f"rule 7: {module.name}: adapter.py declares a literal {keyword.arg}")
    if (
        isinstance(node.func, ast.Attribute)
        and node.func.attr in {"append", "insert"}
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in WIRING_LITERAL_FIELDS
        and any(
            isinstance(argument, ast.Constant) and isinstance(argument.value, str)
            for argument in node.args
        )
    ):
        violations.append(
            f"rule 7: {module.name}: adapter.py appends a literal to {node.func.value.id}"
        )
    return violations


def _target_literal_wiring_violations(module: Module, node: ast.AST) -> list[str]:
    """Return rule 7 violations for literal wiring assigned in one adapter."""
    targets: list[ast.expr] = []
    if isinstance(node, ast.Assign) and _declares_literal_wiring(node.value):
        targets = list(node.targets)
    elif (
        isinstance(node, ast.AnnAssign)
        and node.value is not None
        and _declares_literal_wiring(node.value)
    ):
        targets = [node.target]
    return [
        f"rule 7: {module.name}: adapter.py declares a literal {target.id}"
        for target in targets
        if isinstance(target, ast.Name) and target.id in WIRING_LITERAL_FIELDS
    ]


def _adapter_literal_wiring_violations(module: Module, adapter: str) -> list[str]:
    """Return rule 7 violations for literal wiring declared in one adapter."""
    violations: list[str] = []
    for node in ast.walk(_parse(adapter)):
        if isinstance(node, ast.Call):
            violations.extend(_keyword_literal_wiring_violations(module, node))
            continue
        violations.extend(_target_literal_wiring_violations(module, node))
    return violations


def _urls_route_name_violations(module_name: str, tree: ast.Module) -> list[str]:
    """Return rule 7's route-name violations for one module's ``urls.py``."""
    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = _call_func_name(node)
        if func in {"path", "re_path"}:
            name = _literal(_keyword(node, "name"))
            if isinstance(name, str):
                violations.extend(_route_name_violations(module_name, name, "path name"))
        elif func == "register" and node.args and isinstance(node.args[0], ast.Constant):
            basename = _literal(_keyword(node, "basename"))
            if isinstance(basename, str):
                violations.extend(_route_name_violations(module_name, basename, "router basename"))
            elif basename is None:
                violations.append(
                    f"rule 7: {module_name}: router.register without an explicit basename"
                )
    root_view_name = _string_assignments(tree).get("root_view_name")
    if root_view_name is not None:
        violations.extend(_route_name_violations(module_name, root_view_name, "api root"))
    return violations


def _module_url_violations(module: Module) -> list[str]:
    """Return rule 7's manifest, adapter, and route-name violations for one module."""
    violations: list[str] = []
    packages = module_packages(module.name)
    targets = {f"{package}.urls" for package in packages}
    includes = _wiring_projection(module.manifest, "url_includes")
    pre_home_includes = _wiring_projection(module.manifest, "pre_home_url_includes")
    declared_includes = [*pre_home_includes, *includes]
    own = [
        entry
        for entry in declared_includes
        if isinstance(entry, list)
        and len(entry) == 2
        and isinstance(entry[1], str)
        and entry[1] in targets
    ]
    for entry in declared_includes:
        if not isinstance(entry, list) or len(entry) != 2:
            violations.append(f"rule 7: {module.name}: malformed url_includes entry {entry!r}")
            continue
        mount = entry[0]
        if not isinstance(mount, str) or not mount or mount.startswith("/"):
            violations.append(
                f"rule 7: {module.name}: url mount {mount!r} must be a non-empty relative path"
            )
    if "urls.py" in module.files and not own:
        violations.append(
            f"rule 7: {module.name}: manifest url_includes or pre_home_url_includes "
            f"does not mount {packages[0]}.urls"
        )
    adapter = module.files.get("adapter.py", "")
    if adapter:
        violations.extend(_adapter_literal_wiring_violations(module, adapter))
    urls = module.files.get("urls.py")
    if urls is None:
        return violations
    violations.extend(_urls_route_name_violations(module.name, _parse(urls)))
    return violations


def _route_name_violations(module: str, name: str, where: str) -> list[str]:
    violations: list[str] = []
    skeleton = name.replace("{basename}", "x").replace("{url_name}", "x").replace("{lookup}", "x")
    if "{" in skeleton or "}" in skeleton:
        violations.append(f"rule 7: {module}: unresolved route template {name!r} in {where}")
        return violations
    if not SNAKE_CASE.match(skeleton):
        violations.append(f"rule 7: {module}: route name {name!r} in {where} is not snake_case")
    if re.search(rf"(^|_){module}(_|$)", skeleton):
        violations.append(f"rule 7: {module}: route name {name!r} in {where} repeats the module")
    return violations


def _url_prefix_collision_violations(corpus: Corpus) -> list[str]:
    """
    Rule 41 over the manifests: a URL prefix belongs to one module.

    The pre-home and post-home buckets render into one URLconf, so the owner
    registry spans both.  One module may chain several targets under one
    prefix (auth composes ``accounts/`` that way) and the identical
    ``(prefix, target)`` pair from two modules is the equal-contribution merge
    rule 30 sanctions; a second *module* claiming a prefix with a different
    target fails here and in ``apply`` itself (``collect_url_wiring``).
    """
    owners: dict[str, str] = {}
    seen_pairs: set[tuple[str, str]] = set()
    violations: list[str] = []
    for module in corpus.modules:
        for field in ("pre_home_url_includes", "url_includes"):
            for entry in _wiring_projection(module.manifest, field):
                if not (
                    isinstance(entry, (list, tuple))
                    and len(entry) == 2
                    and all(isinstance(part, str) for part in entry)
                ):
                    continue
                prefix, target = entry
                pair = (prefix, target)
                owner = owners.get(prefix)
                if owner is None:
                    owners[prefix] = module.name
                elif owner != module.name and pair not in seen_pairs:
                    violations.append(
                        f"rule 7: modules '{owner}' and '{module.name}' both mount URL "
                        f"prefix '{prefix}' with different targets"
                    )
                    continue
                seen_pairs.add(pair)
    return violations


@dataclass(frozen=True)
class _UrlRouteOwner:
    """One effective route path discovered under its module's declared mount."""

    path: str
    name: str | None
    module: str


@dataclass(frozen=True)
class _UrlMountOwner:
    """One effective URL include target discovered under a declared mount."""

    prefix: str
    target: str
    module: str


def _module_urlconf_index(
    corpus: Corpus,
) -> dict[str, tuple[str, str, Mapping[str, str]]]:
    """Map a module URLconf's dotted target to its module file and source."""
    index: dict[str, tuple[str, str, Mapping[str, str]]] = {}
    for module in corpus.modules:
        for package in module_packages(module.name):
            for rel in module.files:
                if not rel.endswith(".py"):
                    continue
                parts = rel[:-3].split("/")
                if parts[-1] == "__init__":
                    parts = parts[:-1]
                dotted = ".".join([package, *parts]) if parts else package
                index.setdefault(dotted, (module.name, rel, module.files))
    return index


def _static_string(node: ast.expr | None, constants: Mapping[str, str]) -> str | None:
    """Return a literal string, resolving a module-level string constant too."""
    value = _literal(node)
    if isinstance(value, str):
        return value
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    return None


def _include_details(node: ast.Call, constants: Mapping[str, str]) -> tuple[str | None, str | None]:
    """Return the include target and explicit namespace of a ``path()`` include."""
    if not node.args:
        return None, None
    argument = node.args[0]
    target: str | None = None
    app_name: str | None = None
    if isinstance(argument, (ast.Tuple, ast.List)) and argument.elts:
        target = _static_string(argument.elts[0], constants)
        if len(argument.elts) > 1:
            app_name = _static_string(argument.elts[1], constants)
    else:
        target = _static_string(argument, constants)
    namespace = _static_string(_keyword(node, "namespace"), constants)
    return target, namespace or app_name


def _collect_pattern_calls(
    node: ast.AST,
    constants: Mapping[str, str],
    calls: list[tuple[ast.Call, str]],
) -> None:
    """Collect ``path()``/``re_path()`` calls outside nested ``include()`` args."""
    if isinstance(node, ast.Call):
        func = _call_func_name(node)
        if func in {"path", "re_path"}:
            route = _static_string(node.args[0] if node.args else None, constants)
            if route is not None:
                calls.append((node, route))
            return
        if func == "include":
            return
    for child in ast.iter_child_nodes(node):
        _collect_pattern_calls(child, constants, calls)


def _sorted_calls(calls: list[tuple[ast.Call, str]]) -> list[tuple[ast.Call, str]]:
    """Return calls in source order for deterministic findings."""
    return sorted(calls, key=lambda item: (item[0].lineno, item[0].col_offset))


def _urlconf_calls(tree: ast.Module, constants: Mapping[str, str]) -> list[tuple[ast.Call, str]]:
    """Return ``path()``/``re_path()`` calls with a static route, in source order."""
    calls: list[tuple[ast.Call, str]] = []
    _collect_pattern_calls(tree, constants, calls)
    return _sorted_calls(calls)


def _inline_include_calls(
    node: ast.Call, constants: Mapping[str, str]
) -> list[tuple[ast.Call, str]] | None:
    """Return inline ``include([...])`` pattern calls, or ``None`` for another form."""
    if not node.args:
        return None
    argument = node.args[0]
    items: list[ast.expr] | None = None
    if isinstance(argument, ast.List):
        items = list(argument.elts)
    elif (
        isinstance(argument, ast.Tuple)
        and len(argument.elts) == 2
        and isinstance(argument.elts[0], (ast.List, ast.Tuple))
    ):
        items = list(argument.elts[0].elts)
    if items is None:
        return None
    calls: list[tuple[ast.Call, str]] = []
    for item in items:
        _collect_pattern_calls(item, constants, calls)
    return _sorted_calls(calls)


def _walk_include(
    node: ast.Call,
    *,
    prefix: str,
    module_name: str,
    constants: Mapping[str, str],
    index: Mapping[str, tuple[str, str, Mapping[str, str]]],
    stack: tuple[tuple[str, str], ...],
    routes: list[_UrlRouteOwner],
    mounts: list[_UrlMountOwner],
) -> None:
    """Record and expand one ``include()`` call under its effective prefix."""
    target, _namespace = _include_details(node, constants)
    if target is not None:
        mounts.append(_UrlMountOwner(prefix=prefix, target=target, module=module_name))
        resolved = index.get(target)
        if resolved is None:
            return
        target_module, target_rel, target_files = resolved
        key = (target_module, target_rel)
        if key in stack:
            return
        _walk_urlconf_routes(
            module_name=module_name,
            file_rel=target_rel,
            files=target_files,
            index=index,
            prefix=prefix,
            stack=(*stack, key),
            routes=routes,
            mounts=mounts,
        )
        return
    inline_calls = _inline_include_calls(node, constants)
    if inline_calls is not None:
        _walk_pattern_calls(
            inline_calls,
            prefix=prefix,
            module_name=module_name,
            constants=constants,
            index=index,
            stack=stack,
            routes=routes,
            mounts=mounts,
        )


def _walk_pattern_calls(
    calls: list[tuple[ast.Call, str]],
    *,
    prefix: str,
    module_name: str,
    constants: Mapping[str, str],
    index: Mapping[str, tuple[str, str, Mapping[str, str]]],
    stack: tuple[tuple[str, str], ...],
    routes: list[_UrlRouteOwner],
    mounts: list[_UrlMountOwner],
) -> None:
    """Collect routes and include mounts from one list of pattern calls."""
    for node, route in calls:
        effective = f"{prefix}{route}"
        second = node.args[1] if len(node.args) > 1 else None
        if isinstance(second, ast.Call) and _call_func_name(second) == "include":
            _walk_include(
                second,
                prefix=effective,
                module_name=module_name,
                constants=constants,
                index=index,
                stack=stack,
                routes=routes,
                mounts=mounts,
            )
            continue
        name = _static_string(_keyword(node, "name"), constants)
        routes.append(_UrlRouteOwner(path=effective, name=name, module=module_name))


def _walk_urlconf_routes(
    *,
    module_name: str,
    file_rel: str,
    files: Mapping[str, str],
    index: Mapping[str, tuple[str, str, Mapping[str, str]]],
    prefix: str,
    stack: tuple[tuple[str, str], ...],
    routes: list[_UrlRouteOwner],
    mounts: list[_UrlMountOwner],
) -> None:
    """Collect nested routes and include mounts for one reachable URLconf file."""
    text = files.get(file_rel)
    if text is None:
        return
    tree = _parse(text)
    constants = _string_assignments(tree)
    _walk_pattern_calls(
        _urlconf_calls(tree, constants),
        prefix=prefix,
        module_name=module_name,
        constants=constants,
        index=index,
        stack=stack,
        routes=routes,
        mounts=mounts,
    )


def _declared_url_pairs(corpus: Corpus) -> list[tuple[str, str, str]]:
    """Return each distinct ``(module, prefix, target)`` manifest mount once."""
    pairs: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str]] = set()
    for module in sorted(corpus.modules, key=lambda item: item.name):
        for field in ("pre_home_url_includes", "url_includes"):
            for entry in _wiring_projection(module.manifest, field):
                if not (
                    isinstance(entry, (list, tuple))
                    and len(entry) == 2
                    and all(isinstance(part, str) for part in entry)
                ):
                    continue
                prefix, target = entry
                if (prefix, target) in seen:
                    continue
                seen.add((prefix, target))
                pairs.append((module.name, prefix, target))
    return pairs


def _effective_route_owners(
    corpus: Corpus,
) -> tuple[list[_UrlRouteOwner], list[_UrlMountOwner]]:
    """Expand every declared module mount into effective routes and nested mounts."""
    index = _module_urlconf_index(corpus)
    routes: list[_UrlRouteOwner] = []
    mounts: list[_UrlMountOwner] = []
    for module_name, prefix, target in _declared_url_pairs(corpus):
        mounts.append(_UrlMountOwner(prefix=prefix, target=target, module=module_name))
        resolved = index.get(target)
        if resolved is None:
            continue
        target_module, target_rel, target_files = resolved
        _walk_urlconf_routes(
            module_name=module_name,
            file_rel=target_rel,
            files=target_files,
            index=index,
            prefix=prefix,
            stack=((target_module, target_rel),),
            routes=routes,
            mounts=mounts,
        )
    return routes, mounts


def _duplicate_route_violations(routes: list[_UrlRouteOwner]) -> list[str]:
    """Return rule 7 findings for effective route paths claimed more than once."""
    by_path: dict[str, list[_UrlRouteOwner]] = {}
    for route in routes:
        by_path.setdefault(route.path, []).append(route)
    violations: list[str] = []
    for path, owners in sorted(by_path.items()):
        if len(owners) < 2:
            continue
        modules = ", ".join(sorted({owner.module for owner in owners}))
        names = ", ".join(sorted({f"'{owner.name}'" for owner in owners if owner.name is not None}))
        named = f" (names {names})" if names else ""
        violations.append(
            f"rule 7: duplicate route path {path!r} in module(s) {modules}{named}; "
            "two routes resolving the same path need one owner (rule 41)"
        )
    return violations


def _duplicate_mount_violations(mounts: list[_UrlMountOwner]) -> list[str]:
    """Return rule 7 findings for a repeated target mount under one effective prefix."""
    by_target: dict[tuple[str, str], list[_UrlMountOwner]] = {}
    for mount in mounts:
        by_target.setdefault((mount.prefix, mount.target), []).append(mount)
    violations: list[str] = []
    for (prefix, target), owners in sorted(by_target.items()):
        if len(owners) < 2:
            continue
        modules = ", ".join(sorted({owner.module for owner in owners}))
        violations.append(
            f"rule 7: URL mount '{prefix}' to target '{target}' is repeated in "
            f"module(s) {modules}; two routes resolving the same path need one "
            "owner (rule 41)"
        )
    return violations


def _nested_route_ownership_violations(corpus: Corpus) -> list[str]:
    """
    Rule 41 over effective paths: discover nested routes and reject duplicates.

    Manifest comparisons alone stop at each declared ``(prefix, target)`` pair,
    so a module's URLconf including another manifest target under the same
    prefix (or repeating an effective route path) was invisible.  This walk
    expands module-owned URLconfs through nested includes, records effective
    route paths alongside their route names, and rejects two routes that
    resolve one path while accepting distinct routes under a shared prefix.
    Third-party include targets are opaque: their repeated mount under one
    effective prefix is rejected, but their leaf routes cannot be enumerated.
    """
    routes, mounts = _effective_route_owners(corpus)
    return _duplicate_route_violations(routes) + _duplicate_mount_violations(mounts)


#: Rule 41's theme-API-literal scan root and its test-file exemption: the
#: theme's own Vitest files build fetch targets by hand.
THEME_TS_ROOT = "generator/templates/themes/showcase_react/src/"
THEME_TS_TEST_MARKER = "/test/"

#: Rule 7's dev-proxy scan target: the generated theme's Vite config keeps only
#: the project-owned core routes; module mounts come from the managed route
#: list rendered from the manifests.
THEME_DEV_PROXY_CONFIG = "generator/templates/themes/showcase_react/vite.config.ts"


def _theme_api_literal_violations(corpus: Corpus) -> list[str]:
    """
    Rule 41 over the theme's TypeScript: module API bases come from the seam.

    The theme reads every module API base from ``moduleApiPaths``, so any
    quoted ``/<mount>/api`` in its TypeScript is the mount written by hand.
    The trailing lookahead only stops a longer segment (``/orgs/apiary``)
    from matching; a route-pattern or prose spelling of the mount counts just
    the same.
    """
    violations: list[str] = []
    for module in corpus.modules:
        for mount in _declared_url_mounts(module):
            if not mount:
                continue
            anchor = mount.rstrip("/")
            pattern = re.compile(rf"""["'`]/{re.escape(anchor)}/api(?![A-Za-z0-9_.-])""")
            for rel, text in corpus.core_files.items():
                if not (
                    rel.startswith(THEME_TS_ROOT)
                    and rel.endswith((".ts", ".tsx"))
                    and THEME_TS_TEST_MARKER not in rel
                ):
                    continue
                for match in pattern.finditer(text):
                    line = text.count("\n", 0, match.start()) + 1
                    violations.append(
                        f"rule 7: core {rel}:{line}: module '{module.name}' API path "
                        f"{match.group(0)[1:]!r} is written as a literal; the theme reads "
                        "moduleApiPaths from the seam"
                    )
    return violations


def _declared_proxy_mounts(module: Module) -> list[str]:
    """
    Rule 7: the URL mounts the managed dev-proxy route list emits.

    Mirrors ``url_prefixes.declared_url_includes`` over the raw manifest:
    module-level projections first, then each option derivation's
    projections.  A static projection contributes its value (or its default
    when the value is absent), a conditional one every branch plus its
    default, and a ``direct``/``computed`` one its default.  The dev-proxy
    scan must see the same mounts the emitter renders, or a default-only or
    option-scoped mount escapes the literal check.
    """
    derivation = module.manifest.get("derivation")
    if not isinstance(derivation, Mapping):
        return []
    projections: list[Any] = list(derivation.get("wiring_projections") or ())
    option_derivations = derivation.get("option_derivations")
    if isinstance(option_derivations, Mapping):
        for option in option_derivations.values():
            if isinstance(option, Mapping):
                option_projections = option.get("wiring_projections")
                if isinstance(option_projections, list):
                    projections.extend(option_projections)
    mounts: list[str] = []
    for projection in projections:
        if not isinstance(projection, Mapping):
            continue
        if projection.get("wiring_field") not in (
            "pre_home_url_includes",
            "url_includes",
        ):
            continue
        for entry in _projection_declared_url_values(projection):
            if (
                isinstance(entry, (list, tuple))
                and entry
                and isinstance(entry[0], str)
                and entry[0] not in mounts
            ):
                mounts.append(entry[0])
    return mounts


def _projection_declared_url_values(projection: Mapping[str, Any]) -> list[Any]:
    """Return the URL contributions one raw projection can declare."""
    expression = projection.get("expression")
    expression = expression if isinstance(expression, Mapping) else {}
    default = projection.get("default")
    derivation_type = projection.get("derivation_type", "static")
    if derivation_type == "static":
        value = expression.get("value")
        contributions: Any = value if isinstance(value, list) else default
    elif derivation_type == "conditional":
        contributions = []
        branches = expression.get("branches")
        if isinstance(branches, Mapping):
            for branch in branches.values():
                if isinstance(branch, list):
                    contributions.extend(branch)
        if isinstance(default, list):
            contributions.extend(default)
    else:
        contributions = default
    return contributions if isinstance(contributions, list) else []


def _dev_proxy_mount_literal_violations(corpus: Corpus) -> list[str]:
    """
    Rule 7 over the theme's Vite dev-proxy table.

    A module mount written as a proxy path literal repeats the manifest's
    declaration, so the proxy drifts as soon as a module joins or leaves the
    project.  The Vite config reads ``QS_DEV_PROXY_ROUTES`` from the managed
    route list; only the project-owned core prefixes stay in the config.  The
    trailing lookahead stops a longer segment from matching the mount, and a
    route-pattern spelling of the mount counts just the same as a bare quote.
    """
    text = corpus.core_files.get(THEME_DEV_PROXY_CONFIG)
    if text is None:
        return []
    violations: list[str] = []
    for module in corpus.modules:
        for mount in _declared_proxy_mounts(module):
            if not mount:
                continue
            anchor = mount.rstrip("/")
            pattern = re.compile(rf"""["'`](?:\^)?/{re.escape(anchor)}(?![A-Za-z0-9_.-])""")
            for match in pattern.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                violations.append(
                    f"rule 7: core {THEME_DEV_PROXY_CONFIG}:{line}: module "
                    f"'{module.name}' mount '/{anchor}' is written as a dev-proxy "
                    "route literal; the Vite config reads QS_DEV_PROXY_ROUTES from "
                    "the manifest-derived route list"
                )
    return violations
