"""
Rule 9's session-authentication, pagination, and collection mechanics.

Implementation detail of :mod:`scripts.module_conventions._routes_http_apis`;
that module re-exports these names so existing import paths keep working.
"""

from __future__ import annotations

import ast

from scripts.module_conventions._routes_http_api_actions import (
    _action_answers_unpaged_collection,
    _find_get_actions,
    _method_returns_a_collection,
)
from scripts.module_conventions._routes_view_index import (
    _base_name,
    _base_view_target,
    _dotted_name,
    _view_class_index,
)
from scripts.module_conventions._webhooks_routes import _as_view_target
from scripts.module_conventions.core import (
    Module,
    _call_func_name,
    _literal,
    _parse,
    module_packages,
)

#: Rule 9's one session authentication class, shipped in the
#: ``quickscale_core.runtime`` facade.  A module-defined subclass or a direct
#: DRF spelling fails the closed world.
CORE_SESSION_AUTHENTICATION = "QuickscaleSessionAuthentication"

#: Rule 9's one list paginator, shipped in the
#: ``quickscale_core.runtime`` facade.  A module paginator subclasses it and
#: declares the ``<THING>_PER_PAGE`` setting it reads; a
#: ``PageNumberPagination`` subclass outside that world and a literal
#: ``page_size`` both fail the closed world.
CORE_LIST_PAGINATION = "PlainListPagination"

#: Rule 9's DRF generic collection bases.  A mounted route backed by one of
#: these serves a first-class collection, so an omitted paginator cannot pass
#: merely because no paginator declaration exists to validate (gap 37).
_DRF_COLLECTION_BASE_TARGETS = frozenset(
    {
        "rest_framework.generics.ListAPIView",
        "rest_framework.generics.ListCreateAPIView",
        "rest_framework.viewsets.ModelViewSet",
        "rest_framework.viewsets.ReadOnlyModelViewSet",
    }
)


def _session_authentication_bindings(
    tree: ast.Module,
) -> tuple[set[str], set[str], dict[str, str]]:
    """
    Resolve a module's DRF and core session-authentication bindings.

    Returns the names bound to DRF's ``SessionAuthentication``, the names
    bound to core's one session authentication class, and the namespace
    aliases bound to ``rest_framework.authentication``, so ``from
    rest_framework.authentication import SessionAuthentication``,
    ``from rest_framework import authentication``, and the fully qualified
    ``rest_framework.authentication.SessionAuthentication`` all resolve.
    """
    drf_names: set[str] = set()
    core_names: set[str] = set()
    namespaces: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                binding = alias.asname or alias.name
                if (
                    node.module == "rest_framework.authentication"
                    and alias.name == "SessionAuthentication"
                ):
                    drf_names.add(binding)
                elif (
                    node.module == "quickscale_core.runtime"
                    or node.module.startswith("quickscale_core.runtime.")
                ) and alias.name == CORE_SESSION_AUTHENTICATION:
                    core_names.add(binding)
                elif node.module == "rest_framework" and alias.name == "authentication":
                    namespaces[binding] = "rest_framework.authentication"
                elif node.module == "quickscale_core" and alias.name == "runtime":
                    namespaces[binding] = "quickscale_core.runtime"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in {
                    "rest_framework",
                    "rest_framework.authentication",
                    "quickscale_core",
                    "quickscale_core.runtime",
                }:
                    root = alias.asname or alias.name.split(".")[0]
                    namespaces[root] = alias.name if alias.asname else root
    return drf_names, core_names, namespaces


def _resolves_to_drf_session_authentication(
    node: ast.expr, drf_names: set[str], namespaces: dict[str, str]
) -> bool:
    """Return whether a base or value resolves to DRF's SessionAuthentication."""
    if isinstance(node, ast.Name):
        return node.id in drf_names
    dotted = _dotted_name(node)
    if dotted is None:
        return False
    root, _, rest = dotted.partition(".")
    if not rest:
        return dotted in drf_names
    resolved = f"{namespaces.get(root, root)}.{rest}"
    return resolved == "rest_framework.authentication.SessionAuthentication"


def _resolves_to_core_session_authentication(
    node: ast.expr, core_names: set[str], namespaces: dict[str, str]
) -> bool:
    """Return whether a value resolves to core's one session authentication class."""
    if isinstance(node, ast.Name):
        return node.id in core_names
    dotted = _dotted_name(node)
    if dotted is None:
        return False
    root, _, rest = dotted.partition(".")
    if not rest:
        return dotted in core_names
    return f"{namespaces.get(root, root)}.{rest}" in {
        "quickscale_core.runtime.QuickscaleSessionAuthentication",
        "quickscale_core.runtime.drf.QuickscaleSessionAuthentication",
    }


def _session_authentication_violations(module_name: str, rel: str, tree: ast.Module) -> list[str]:
    """
    Return rule 9's session-authentication violations for one module file.

    Closed world: a module defines no ``SessionAuthentication`` subclass, and
    an ``authentication_classes`` literal names core's one session
    authentication class or is empty (the webhook and public-read case).
    """
    violations: list[str] = []
    drf_names, core_names, namespaces = _session_authentication_bindings(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        if any(
            _resolves_to_drf_session_authentication(base, drf_names, namespaces)
            for base in node.bases
        ):
            violations.append(
                f"rule 9: {module_name}: {rel} defines a SessionAuthentication subclass"
            )
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets
            value = node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
            value = node.value
        else:
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == "authentication_classes"
            for target in targets
        ):
            continue
        if isinstance(value, (ast.List, ast.Tuple)):
            elements = value.elts
        else:
            violations.append(
                f"rule 9: {module_name}: {rel} sets authentication_classes to a non-literal value"
            )
            continue
        for element in elements:
            if _resolves_to_core_session_authentication(element, core_names, namespaces):
                continue
            if _resolves_to_drf_session_authentication(element, drf_names, namespaces):
                violations.append(
                    f"rule 9: {module_name}: {rel} names DRF's SessionAuthentication directly"
                )
            else:
                violations.append(
                    f"rule 9: {module_name}: {rel} authentication_classes entry is "
                    "not core's session authentication class"
                )
    return violations


def _pagination_bindings(
    tree: ast.Module,
) -> tuple[set[str], set[str], dict[str, str]]:
    """
    Resolve a module's DRF and core list-pagination bindings.

    Returns the names bound to DRF's ``PageNumberPagination``, the names
    bound to core's one list paginator, and the namespace aliases bound to
    ``rest_framework.pagination``, so the direct import, the ``pagination``
    module alias, and the fully qualified spelling all resolve.
    """
    drf_names: set[str] = set()
    core_names: set[str] = set()
    namespaces: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                binding = alias.asname or alias.name
                if (
                    node.module == "rest_framework.pagination"
                    and alias.name == "PageNumberPagination"
                ):
                    drf_names.add(binding)
                elif (
                    node.module == "quickscale_core.runtime"
                    or node.module.startswith("quickscale_core.runtime.")
                ) and alias.name == CORE_LIST_PAGINATION:
                    core_names.add(binding)
                elif node.module == "rest_framework" and alias.name == "pagination":
                    namespaces[binding] = "rest_framework.pagination"
                elif node.module == "quickscale_core" and alias.name == "runtime":
                    namespaces[binding] = "quickscale_core.runtime"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in {
                    "rest_framework",
                    "rest_framework.pagination",
                    "quickscale_core",
                    "quickscale_core.runtime",
                }:
                    root = alias.asname or alias.name.split(".")[0]
                    namespaces[root] = alias.name if alias.asname else root
    return drf_names, core_names, namespaces


def _resolves_to_drf_page_number_pagination(
    node: ast.expr, drf_names: set[str], namespaces: dict[str, str]
) -> bool:
    """Return whether a base resolves to DRF's PageNumberPagination."""
    if isinstance(node, ast.Name):
        return node.id in drf_names
    dotted = _dotted_name(node)
    if dotted is None:
        return False
    root, _, rest = dotted.partition(".")
    if not rest:
        return dotted in drf_names
    return (
        f"{namespaces.get(root, root)}.{rest}" == "rest_framework.pagination.PageNumberPagination"
    )


def _resolves_to_core_list_pagination(
    node: ast.expr, core_names: set[str], namespaces: dict[str, str]
) -> bool:
    """Return whether a base resolves to core's one list paginator."""
    if isinstance(node, ast.Name):
        return node.id in core_names
    dotted = _dotted_name(node)
    if dotted is None:
        return False
    root, _, rest = dotted.partition(".")
    if not rest:
        return dotted in core_names
    return f"{namespaces.get(root, root)}.{rest}" in {
        "quickscale_core.runtime.PlainListPagination",
        "quickscale_core.runtime.drf.PlainListPagination",
    }


def _declares_page_size_setting(class_node: ast.ClassDef) -> bool:
    """Return whether a paginator subclass declares a literal page_size_setting."""
    for statement in class_node.body:
        if isinstance(statement, ast.Assign):
            targets = statement.targets
            value = statement.value
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            targets = [statement.target]
            value = statement.value
        else:
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == "page_size_setting" for target in targets
        ):
            continue
        return isinstance(value, ast.Constant) and isinstance(value.value, str)
    return False


def _paginator_classifications(module: Module) -> dict[str, dict[str, str]]:
    """
    Classify the paginator classes each module file defines.

    Maps a package-relative file to ``{class name: "core" | "drf"}`` for every
    class whose direct base resolves to core's one list paginator or to DRF's
    ``PageNumberPagination``.  The map lets another file's ``pagination_class``
    resolve a paginator imported from a sibling module file (rule 28 sanctions
    private sibling modules).
    """
    classifications: dict[str, dict[str, str]] = {}
    for rel, text in module.files.items():
        if not rel.endswith(".py") or rel.startswith("migrations/"):
            continue
        tree = _parse(text)
        drf_names, core_names, namespaces = _pagination_bindings(tree)
        classes: dict[str, str] = {}
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            if any(
                _resolves_to_core_list_pagination(base, core_names, namespaces)
                for base in node.bases
            ):
                classes[node.name] = "core"
            elif any(
                _resolves_to_drf_page_number_pagination(base, drf_names, namespaces)
                for base in node.bases
            ):
                classes[node.name] = "drf"
        classifications[rel] = classes
    return classifications


def _sibling_paginator_imports(
    module_name: str,
    tree: ast.Module,
    classifications: dict[str, dict[str, str]],
) -> dict[str, str]:
    """
    Map imported names to the paginator class they resolve to in a sibling file.

    Resolves relative imports (``from ._pagination import DemoPagination``) and
    the module's own absolute package imports
    (``from quickscale_modules_<name>._pagination import ...`` or
    ``from qs_<name>._pagination``) against the per-file classifications.
    """
    imports: dict[str, str] = {}
    packages = module_packages(module_name)
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        target_rel: str | None = None
        if node.level == 1 and node.module:
            target_rel = f"{node.module.replace('.', '/')}.py"
        elif node.module:
            package = next(
                (
                    candidate
                    for candidate in packages
                    if node.module == candidate or node.module.startswith(f"{candidate}.")
                ),
                None,
            )
            if package is not None:
                remainder = node.module[len(package) :].lstrip(".")
                if remainder:
                    target_rel = f"{remainder.replace('.', '/')}.py"
        if target_rel is None:
            continue
        target_classes = classifications.get(target_rel)
        if not target_classes:
            continue
        for alias in node.names:
            if alias.name in target_classes:
                imports[alias.asname or alias.name] = target_classes[alias.name]
    return imports


def _paginator_class_violations(
    module_name: str,
    rel: str,
    tree: ast.Module,
    drf_names: set[str],
    core_names: set[str],
    namespaces: dict[str, str],
    sibling_imports: dict[str, str],
) -> tuple[list[str], set[str]]:
    """Return rule 9's paginator-class violations and the local core subclasses."""
    violations: list[str] = []
    local_core_paginators: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        core_base = any(
            _resolves_to_core_list_pagination(base, core_names, namespaces) for base in node.bases
        ) or any(
            isinstance(base, ast.Name) and sibling_imports.get(base.id) == "core"
            for base in node.bases
        )
        if core_base:
            local_core_paginators.add(node.name)
            if not _declares_page_size_setting(node):
                violations.append(
                    f"rule 9: {module_name}: {rel} paginator {node.name} must declare "
                    "page_size_setting"
                )
            continue
        drf_base = any(
            _resolves_to_drf_page_number_pagination(base, drf_names, namespaces)
            for base in node.bases
        ) or any(
            isinstance(base, ast.Name) and sibling_imports.get(base.id) == "drf"
            for base in node.bases
        )
        if drf_base:
            violations.append(
                f"rule 9: {module_name}: {rel} defines a PageNumberPagination subclass "
                f"{node.name} outside core"
            )
    return violations, local_core_paginators


def _pagination_attribute_violations(
    module_name: str,
    rel: str,
    tree: ast.Module,
    sibling_imports: dict[str, str],
    local_core_paginators: set[str],
) -> list[str]:
    """Return rule 9's literal-``page_size`` and ``pagination_class`` violations."""
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets
            value = node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
            value = node.value
        else:
            continue
        if not any(isinstance(target, ast.Name) for target in targets):
            continue
        names = {target.id for target in targets if isinstance(target, ast.Name)}
        if "page_size" in names and isinstance(value, ast.Constant):
            if isinstance(value.value, int):
                violations.append(f"rule 9: {module_name}: {rel} sets a literal page_size")
        if "pagination_class" in names:
            resolved = None
            if isinstance(value, ast.Name):
                if value.id in local_core_paginators:
                    resolved = "core"
                else:
                    resolved = sibling_imports.get(value.id)
            if resolved != "core":
                violations.append(
                    f"rule 9: {module_name}: {rel} pagination_class must name a subclass "
                    "of core's PlainListPagination"
                )
    return violations


def _pagination_violations(
    module_name: str,
    rel: str,
    tree: ast.Module,
    paginator_classes: dict[str, dict[str, str]],
) -> list[str]:
    """
    Return rule 9's list-pagination violations for one module file.

    Closed world: a module defines no ``PageNumberPagination`` subclass
    outside core's one list paginator; a paginator subclass declares the
    ``page_size_setting`` it reads; a ``pagination_class`` names such a
    subclass (defined here or imported from a sibling module file); and no
    code sets a literal ``page_size``.
    """
    drf_names, core_names, namespaces = _pagination_bindings(tree)
    sibling_imports = _sibling_paginator_imports(module_name, tree, paginator_classes)
    violations, local_core_paginators = _paginator_class_violations(
        module_name, rel, tree, drf_names, core_names, namespaces, sibling_imports
    )
    violations.extend(
        _pagination_attribute_violations(
            module_name, rel, tree, sibling_imports, local_core_paginators
        )
    )
    return violations


def _as_view_get_action(view: ast.expr) -> str | None:
    """
    Return the action a viewset's ``as_view()`` maps a GET request to.

    A DRF viewset mounted through ``as_view({"get": "list"})`` serves a list
    route even when no router registration names it; the corresponding
    ``{"get": "retrieve"}`` mapping is a detail route and stays outside the
    collection role.  A non-viewset ``as_view()`` call maps nothing.
    """
    if not (
        isinstance(view, ast.Call)
        and isinstance(view.func, ast.Attribute)
        and view.func.attr == "as_view"
        and view.args
    ):
        return None
    mapping = view.args[0]
    if not isinstance(mapping, ast.Dict):
        return None
    for key, value in zip(mapping.keys, mapping.values):
        if (
            isinstance(key, ast.Constant)
            and key.value == "get"
            and isinstance(value, ast.Constant)
            and isinstance(value.value, str)
        ):
            return value.value
    return None


def _mounted_api_candidates(module: Module) -> list[tuple[str, str, bool]]:
    """
    Return ``(route, view name, serves list route)`` for each mounted API route.

    A ``path()`` route is a candidate when it is mounted under the
    module-relative ``api/`` prefix and its last segment is a literal: a detail
    route ending in ``<...>`` cannot be a first-class collection.  A DRF
    ``router.register()`` adds its list route, and a viewset mounted with
    ``as_view({"get": "list"})`` adds its explicit list route.  ``include()``,
    non-``as_view()`` mounts and ``{"get": "retrieve"}`` detail actions name no
    list route and stay outside the classification.
    """
    urls = module.files.get("urls.py")
    if urls is None:
        return []
    candidates: list[tuple[str, str, bool]] = []
    for node in ast.walk(_parse(urls)):
        if not isinstance(node, ast.Call):
            continue
        func_name = _call_func_name(node)
        if func_name == "path":
            route = _literal(node.args[0]) if node.args else None
            if not isinstance(route, str) or not route.startswith("api/"):
                continue
            if not _last_route_segment_is_literal(route):
                continue
            if len(node.args) < 2:
                continue
            get_action = _as_view_get_action(node.args[1])
            if get_action == "retrieve":
                continue
            view_name, _target_error = _as_view_target(node.args[1])
            if view_name is not None:
                candidates.append((route, view_name, get_action == "list"))
        elif func_name == "register":
            if len(node.args) < 2:
                continue
            prefix = _literal(node.args[0])
            view_name = _base_name(node.args[1])
            if isinstance(prefix, str) and view_name is not None:
                candidates.append((f"api/{prefix}/", view_name, True))
    return candidates


def _last_route_segment_is_literal(route: str) -> bool:
    """Return whether a route's final segment is a literal, not a converter."""
    segments = [segment for segment in route.split("/") if segment]
    return bool(segments) and not segments[-1].startswith("<")


def _class_attribute_value(class_node: ast.ClassDef, attribute: str) -> ast.expr | None:
    """Return the value a class assigns to ``attribute``, when it does."""
    for statement in class_node.body:
        if isinstance(statement, ast.Assign):
            targets = statement.targets
            value = statement.value
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            targets = [statement.target]
            value = statement.value
        else:
            continue
        if any(isinstance(target, ast.Name) and target.id == attribute for target in targets):
            return value
    return None


def _class_uses_collection_base(
    name: str,
    classes: dict[str, tuple[ast.ClassDef, str]],
    bindings: dict[str, tuple[set[str], dict[str, str]]],
    seen: set[str],
) -> bool:
    """Return whether a view class inherits a DRF generic list/viewset base."""
    if name in seen or name not in classes:
        return False
    seen.add(name)
    node, rel = classes[name]
    names, namespaces = bindings.get(rel, (set(), {}))
    for base in node.bases:
        if _base_view_target(base, names, namespaces) in _DRF_COLLECTION_BASE_TARGETS:
            return True
        base_name = _base_name(base)
        if base_name is not None and _class_uses_collection_base(
            base_name, classes, bindings, seen
        ):
            return True
    return False


def _find_handler(
    name: str,
    handler: str,
    classes: dict[str, tuple[ast.ClassDef, str]],
    seen: set[str],
) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    """Return a view method, following in-module base classes when needed."""
    if name in seen or name not in classes:
        return None
    seen.add(name)
    node, _rel = classes[name]
    for statement in node.body:
        if (
            isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef))
            and statement.name == handler
        ):
            return statement
    for base in node.bases:
        base_name = _base_name(base)
        if base_name is not None:
            found = _find_handler(base_name, handler, classes, seen)
            if found is not None:
                return found
    return None


def _view_is_a_collection(
    view_name: str,
    serves_list_route: bool,
    classes: dict[str, tuple[ast.ClassDef, str]],
    bindings: dict[str, tuple[set[str], dict[str, str]]],
) -> bool:
    """Classify one mounted view as a first-class collection or a document."""
    if serves_list_route:
        return True
    if _class_uses_collection_base(view_name, classes, bindings, set()):
        return True
    for handler in ("get", "list"):
        method = _find_handler(view_name, handler, classes, set())
        if method is not None and _method_returns_a_collection(method):
            return True
    return False


def _view_declares_pagination(
    name: str,
    classes: dict[str, tuple[ast.ClassDef, str]],
    seen: set[str],
) -> bool:
    """Return whether a view declares ``pagination_class`` in its ancestry."""
    if name in seen or name not in classes:
        return False
    seen.add(name)
    node, _rel = classes[name]
    if _class_attribute_value(node, "pagination_class") is not None:
        return True
    for base in node.bases:
        base_name = _base_name(base)
        if base_name is not None and _view_declares_pagination(base_name, classes, seen):
            return True
    return False


def _collection_route_violations(module: Module) -> list[str]:
    """
    Return rule 9's unpaginated-collection violations for one module.

    Discovery classifies every mounted JSON API route before validating a
    paginator declaration, so an endpoint that simply omits pagination can no
    longer pass (gap 37).  A DRF router list route, a DRF generic list view, or
    a view whose GET body is a bare list or a one-list-key document is a
    first-class collection; a detail route, a composite document, a POST-only
    action and an upload endpoint are accepted.  A collection must declare a
    ``pagination_class`` somewhere in its ancestry; the separate declaration
    check grades whether the class actually subclasses core's paginator.

    A router GET action on a mounted view is discovered the same way (gap
    77): when it answers a bare list or a one-list-key document it is a
    collection the host view's paginator declaration does not page, so the
    action itself must page independently of any ordering its queryset
    carries — a bare list built from a ``paginate_queryset`` result, or a
    ``get_paginated_response`` around such data.  A one-list-key envelope in
    an action is claimed for detection and fails even when its data is
    paged, because a paged list answers a bare list.  A multi-key composite
    document and a POST-only action are not claimed.
    """
    classes, _view_names, bindings, _aliases = _view_class_index(module)
    violations: list[str] = []
    reported: set[str] = set()
    reported_actions: set[tuple[str, str]] = set()
    actions_by_view: dict[str, list[tuple[ast.FunctionDef | ast.AsyncFunctionDef, str]]] = {}
    for route, view_name, serves_list_route in _mounted_api_candidates(module):
        rel = classes[view_name][1] if view_name in classes else "urls.py"
        if view_name not in reported and _view_is_a_collection(
            view_name, serves_list_route, classes, bindings
        ):
            if not _view_declares_pagination(view_name, classes, set()):
                reported.add(view_name)
                violations.append(
                    f"rule 9: {module.name}: {rel} collection route {route!r} "
                    f"({view_name}) must paginate through core's PlainListPagination "
                    "and declare its <THING>_PER_PAGE setting"
                )
        if view_name not in actions_by_view:
            found: list[tuple[ast.FunctionDef | ast.AsyncFunctionDef, str]] = []
            _find_get_actions(view_name, classes, set(), found, set())
            actions_by_view[view_name] = found
        for method, owner in actions_by_view[view_name]:
            key = (view_name, method.name)
            if key in reported_actions:
                continue
            reported_actions.add(key)
            if not _action_answers_unpaged_collection(method):
                continue
            owner_rel = classes[owner][1] if owner in classes else rel
            violations.append(
                f"rule 9: {module.name}: {owner_rel} collection route {route!r} "
                f"({view_name}.{method.name}) must paginate through core's "
                "PlainListPagination as a bare list and declare its "
                "<THING>_PER_PAGE setting"
            )
    return violations
