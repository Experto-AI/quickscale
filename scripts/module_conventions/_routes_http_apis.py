"""
Rule 9's JSON-response, session-authentication, pagination, and content-policy mechanics.

Implementation detail of :mod:`scripts.module_conventions.rules_routes`; that
module re-exports every public name defined here, so existing import paths
keep working.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping

from scripts.module_conventions._routes_http_api_rules import (
    CORE_LIST_PAGINATION as CORE_LIST_PAGINATION,
)
from scripts.module_conventions._routes_http_api_rules import (
    CORE_SESSION_AUTHENTICATION as CORE_SESSION_AUTHENTICATION,
)
from scripts.module_conventions._routes_http_api_rules import (
    _as_view_get_action as _as_view_get_action,
)
from scripts.module_conventions._routes_http_api_rules import (
    _class_attribute_value as _class_attribute_value,
)
from scripts.module_conventions._routes_http_api_rules import (
    _class_uses_collection_base as _class_uses_collection_base,
)
from scripts.module_conventions._routes_http_api_rules import (
    _collection_route_violations as _collection_route_violations,
)
from scripts.module_conventions._routes_http_api_rules import (
    _declares_page_size_setting as _declares_page_size_setting,
)
from scripts.module_conventions._routes_http_api_rules import (
    _find_handler as _find_handler,
)
from scripts.module_conventions._routes_http_api_rules import (
    _last_route_segment_is_literal as _last_route_segment_is_literal,
)
from scripts.module_conventions._routes_http_api_rules import (
    _method_returns_a_collection as _method_returns_a_collection,
)
from scripts.module_conventions._routes_http_api_rules import (
    _mounted_api_candidates as _mounted_api_candidates,
)
from scripts.module_conventions._routes_http_api_rules import (
    _pagination_attribute_violations as _pagination_attribute_violations,
)
from scripts.module_conventions._routes_http_api_rules import (
    _pagination_bindings as _pagination_bindings,
)
from scripts.module_conventions._routes_http_api_rules import (
    _pagination_violations as _pagination_violations,
)
from scripts.module_conventions._routes_http_api_rules import (
    _paginator_class_violations as _paginator_class_violations,
)
from scripts.module_conventions._routes_http_api_rules import (
    _paginator_classifications as _paginator_classifications,
)
from scripts.module_conventions._routes_http_api_rules import (
    _resolves_to_core_list_pagination as _resolves_to_core_list_pagination,
)
from scripts.module_conventions._routes_http_api_rules import (
    _resolves_to_core_session_authentication as _resolves_to_core_session_authentication,
)
from scripts.module_conventions._routes_http_api_rules import (
    _resolves_to_drf_page_number_pagination as _resolves_to_drf_page_number_pagination,
)
from scripts.module_conventions._routes_http_api_rules import (
    _resolves_to_drf_session_authentication as _resolves_to_drf_session_authentication,
)
from scripts.module_conventions._routes_http_api_rules import (
    _session_authentication_bindings as _session_authentication_bindings,
)
from scripts.module_conventions._routes_http_api_rules import (
    _session_authentication_violations as _session_authentication_violations,
)
from scripts.module_conventions._routes_http_api_rules import (
    _sibling_paginator_imports as _sibling_paginator_imports,
)
from scripts.module_conventions._routes_http_api_rules import (
    _view_declares_pagination as _view_declares_pagination,
)
from scripts.module_conventions._routes_http_api_rules import (
    _view_is_a_collection as _view_is_a_collection,
)
from scripts.module_conventions._routes_view_index import (
    _dotted_name,
)
from scripts.module_conventions._routes_view_index import (
    _view_class_index as _view_class_index,
)
from scripts.module_conventions._webhooks_routes import _as_view_target, _route_entries
from scripts.module_conventions.core import (
    Corpus,
    Module,
    _call_func_name,
    _keyword,
    _literal,
    _parse,
    _uses_name,
)

#: Rule 9's JSON-only content contract: the generated ``REST_FRAMEWORK``
#: composes the JSON renderer and parser defaults through
#: ``quickscale_core.runtime.settings.compose_rest_framework``, so a module
#: view pins neither class.  A webhook reads its raw body and a file upload
#: declares the multipart parser it needs; those two keep their local policy.
JSON_RENDERER_CLASS = "rest_framework.renderers.JSONRenderer"
JSON_PARSER_CLASS = "rest_framework.parsers.JSONParser"
MULTIPART_PARSER_CLASSES = frozenset(
    {
        "rest_framework.parsers.FormParser",
        "rest_framework.parsers.MultiPartParser",
        "rest_framework.parsers.FileUploadParser",
    }
)
UPLOAD_MULTIPART_PARSERS = frozenset(
    {
        "rest_framework.parsers.MultiPartParser",
        "rest_framework.parsers.FileUploadParser",
    }
)
#: The two DRF view attributes rule 9's content contract claims.
CONTENT_POLICY_ATTRIBUTES = ("renderer_classes", "parser_classes")

_BARE_ERROR_RESPONSE_NAMES = frozenset(
    {
        "HttpResponse",
        "HttpResponseBadRequest",
        "HttpResponseForbidden",
        "HttpResponseGone",
        "HttpResponseNotAllowed",
        "HttpResponseNotFound",
        "HttpResponseServerError",
        "JsonResponse",
    }
)
_EXPLICIT_ERROR_RESPONSE_NAMES = _BARE_ERROR_RESPONSE_NAMES - {
    "HttpResponse",
    "JsonResponse",
}


#: The DRF generic list bases that are *not* first-class collections: a detail
#: or plain view has no list route, so the collection check does not claim it.


def rule_9_http_apis(
    corpus: Corpus,
    *,
    html_only_gates: Mapping[tuple[str, str, str], str],
) -> list[str]:
    """Rule 9 over the module corpus, with the recorded HTML-only gates."""
    violations: list[str] = []
    for module in corpus.modules:
        webhook_view_names = _webhook_view_names(module)
        paginator_classes = _paginator_classifications(module)
        for rel, text in module.files.items():
            if not rel.endswith(".py") or rel.startswith("migrations/"):
                continue
            tree = _parse(text)
            if _uses_name(tree, "JsonResponse"):
                violations.append(f"rule 9: {module.name}: {rel} uses JsonResponse")
            violations.extend(_session_authentication_violations(module.name, rel, tree))
            violations.extend(_pagination_violations(module.name, rel, tree, paginator_classes))
            violations.extend(
                _content_policy_pin_violations(f"{module.name}: {rel}", tree, webhook_view_names)
            )
            violations.extend(
                _gate_decorator_violations(module.name, rel, tree, html_only_gates=html_only_gates)
            )
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and _call_func_name(node) == "HttpResponse":
                    content_type = _literal(_keyword(node, "content_type"))
                    if isinstance(content_type, str) and "json" in content_type:
                        violations.append(
                            f"rule 9: {module.name}: {rel} builds a JSON HttpResponse"
                        )
                if isinstance(node, ast.Dict):
                    error_values = [
                        value
                        for key, value in zip(node.keys, node.values)
                        if isinstance(key, ast.Constant) and key.value == "error"
                    ]
                    if not error_values:
                        continue
                    value = error_values[0]
                    if isinstance(value, ast.Dict):
                        violations.append(
                            f"rule 9: {module.name}: {rel} builds an error body in module code"
                        )
        violations.extend(_collection_route_violations(module))
    violations.extend(_rendered_managed_json_violations())
    violations.extend(_composed_json_default_violations())
    return violations


def _http_response_bindings(tree: ast.Module) -> tuple[dict[str, str], dict[str, str]]:
    """
    Resolve a module's Django response-class bindings for the gate scan.

    Local bindings map a name (including an alias) to the canonical Django
    response class, so ``HttpResponseForbidden as Forbidden`` still reads as an
    error response.
    """
    imported: dict[str, str] = {}
    namespaces: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in {
            "django.http",
            "django.http.response",
        }:
            for alias in node.names:
                if alias.name in _BARE_ERROR_RESPONSE_NAMES:
                    imported[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in {"django.http", "django.http.response"}:
                    namespaces[alias.asname or alias.name.split(".")[0]] = alias.name
    return imported, namespaces


def _response_constructor(
    node: ast.expr,
    imported: dict[str, str],
    namespaces: dict[str, str],
) -> str | None:
    """Return the canonical Django response class a call target resolves to."""
    if isinstance(node, ast.Name):
        return imported.get(node.id)
    dotted = _dotted_name(node)
    if dotted is None:
        return None
    root, _, rest = dotted.partition(".")
    if not rest:
        return imported.get(dotted)
    if f"{namespaces.get(root, root)}.{rest}" in {
        f"django.http.{rest}",
        f"django.http.response.{rest}",
    }:
        return rest
    return None


def _error_status(call: ast.Call, constructor: str) -> bool:
    """
    Return whether a response construction carries a 4xx/5xx status.

    A status the detector cannot read fails closed: a gate must not answer with
    a response it builds whichever value a computed status holds.
    """
    if constructor in _EXPLICIT_ERROR_RESPONSE_NAMES:
        return True
    status_keyword = _keyword(call, "status")
    if status_keyword is None:
        return False
    status = _literal(status_keyword)
    if status is None:
        return True
    return isinstance(status, int) and not isinstance(status, bool) and 400 <= status <= 599


def _nested_function_ids(tree: ast.Module) -> set[int]:
    """Return the ids of every function defined inside another function."""
    nested_ids: set[int] = set()
    for parent in ast.walk(tree):
        if not isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for child in ast.walk(parent):
            if child is not parent and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                nested_ids.add(id(child))
    return nested_ids


def _gate_wrappers(factory: ast.FunctionDef) -> list[ast.FunctionDef]:
    """Return the wrapper functions a gate factory returns."""
    returned_names = {
        child.value.id
        for child in factory.body
        if isinstance(child, ast.Return) and isinstance(child.value, ast.Name)
    }
    if not returned_names:
        return []
    return [
        child
        for child in ast.walk(factory)
        if isinstance(child, ast.FunctionDef) and child.name in returned_names
    ]


def _gate_wrapper_violations(
    module_name: str,
    rel: str,
    factory: ast.FunctionDef,
    wrapper: ast.FunctionDef,
    imported: dict[str, str],
    namespaces: dict[str, str],
) -> list[str]:
    """Return bare-error-response violations for one gate wrapper."""
    violations: list[str] = []
    for child in ast.walk(wrapper):
        if not isinstance(child, ast.Return) or not isinstance(child.value, ast.Call):
            continue
        constructor = _response_constructor(child.value.func, imported, namespaces)
        if constructor is None or not _error_status(child.value, constructor):
            continue
        violations.append(
            f"rule 9: {module_name}: {rel}:{child.lineno} gate decorator "
            f"{factory.name} returns a bare {constructor}; raise a declared "
            "module error so the one handler renders the shared error shape"
        )
    return violations


def _gate_decorator_violations(
    module_name: str,
    rel: str,
    tree: ast.Module,
    *,
    html_only_gates: Mapping[tuple[str, str, str], str],
) -> list[str]:
    """
    Return rule 9's bare-error-response violations for gate decorators.

    A gate decorator factory returns a nested wrapper (directly or through a
    second nested function).  The wrapper must answer an error by raising a
    declared module error; a response it builds itself has no shared shape.
    """
    imported, namespaces = _http_response_bindings(tree)
    nested_ids = _nested_function_ids(tree)
    violations: list[str] = []
    for factory in ast.walk(tree):
        if not isinstance(factory, ast.FunctionDef) or id(factory) in nested_ids:
            continue
        if (module_name, rel, factory.name) in html_only_gates:
            continue
        for wrapper in _gate_wrappers(factory):
            violations.extend(
                _gate_wrapper_violations(module_name, rel, factory, wrapper, imported, namespaces)
            )
    return violations


def _webhook_view_names(module: Module) -> frozenset[str]:
    """
    Return the view names the module mounts on its webhook routes (rule 26).

    The webhook route definition is rule 26's (a ``webhooks/`` path or a
    ``*webhook*`` name); a view rule 26 discovers as a webhook keeps its local
    parser policy, so the pin ban reads the same set.
    """
    urls = module.files.get("urls.py")
    if urls is None:
        return frozenset()
    view_names, _route_violations = _route_entries(module.name, urls)
    return frozenset(view_names)


def _parser_class_bindings(tree: ast.Module) -> tuple[dict[str, str], dict[str, str]]:
    """
    Resolve the DRF parser classes and namespaces a module file binds.

    Returns the names bound to ``rest_framework.parsers`` classes and the
    namespace aliases bound to ``rest_framework`` or ``rest_framework.parsers``,
    so the direct import, the ``parsers`` module alias, and the fully qualified
    spelling all resolve.
    """
    imported: dict[str, str] = {}
    namespaces: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                binding = alias.asname or alias.name
                if node.module == "rest_framework.parsers":
                    imported[binding] = f"rest_framework.parsers.{alias.name}"
                elif node.module == "rest_framework" and alias.name == "parsers":
                    namespaces[binding] = "rest_framework.parsers"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "rest_framework":
                    namespaces[alias.asname or "rest_framework"] = "rest_framework"
                elif alias.name == "rest_framework.parsers":
                    if alias.asname:
                        namespaces[alias.asname] = "rest_framework.parsers"
                    else:
                        namespaces.setdefault("rest_framework", "rest_framework")
    return imported, namespaces


def _resolve_parser_class(
    node: ast.expr, imported: dict[str, str], namespaces: dict[str, str]
) -> str | None:
    """Resolve one parser-class expression to its dotted DRF parser name."""
    if isinstance(node, ast.Name):
        return imported.get(node.id)
    dotted = _dotted_name(node)
    if dotted is None:
        return None
    root, _, rest = dotted.partition(".")
    if not rest:
        return imported.get(dotted)
    resolved = f"{namespaces.get(root, root)}.{rest}"
    return resolved if resolved.startswith("rest_framework.parsers.") else None


def _is_multipart_upload_parser_list(
    value: ast.expr, imported: dict[str, str], namespaces: dict[str, str]
) -> bool:
    """
    Return whether a ``parser_classes`` value is a file upload's multipart policy.

    Closed world: the value is a literal list or tuple of DRF multipart parser
    classes and names at least one parser that reads an uploaded file, so a
    form-encoded-only pin (``[FormParser]``) and a mixed pin are not exempt.
    """
    if not isinstance(value, (ast.List, ast.Tuple)) or not value.elts:
        return False
    resolved = [_resolve_parser_class(element, imported, namespaces) for element in value.elts]
    if any(item is None for item in resolved):
        return False
    return all(item in MULTIPART_PARSER_CLASSES for item in resolved) and any(
        item in UPLOAD_MULTIPART_PARSERS for item in resolved
    )


def _class_attribute_pin_violations(
    label: str,
    tree: ast.Module,
    webhook_view_names: frozenset[str],
    imported: dict[str, str],
    namespaces: dict[str, str],
) -> list[str]:
    """Return rule 9's class-attribute renderer/parser pins for one source."""
    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or node.name in webhook_view_names:
            continue
        for statement in node.body:
            if isinstance(statement, ast.Assign):
                targets = statement.targets
                value = statement.value
            elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
                targets = [statement.target]
                value = statement.value
            else:
                continue
            names = {target.id for target in targets if isinstance(target, ast.Name)}
            for attribute in CONTENT_POLICY_ATTRIBUTES:
                if attribute not in names:
                    continue
                if attribute == "parser_classes" and _is_multipart_upload_parser_list(
                    value, imported, namespaces
                ):
                    continue
                violations.append(
                    f"rule 9: {label} pins {attribute} on {node.name}; the composed "
                    "REST_FRAMEWORK defaults carry the JSON content contract"
                )
    return violations


def _as_view_keyword_pin_violations(
    label: str,
    tree: ast.Module,
    webhook_view_names: frozenset[str],
    imported: dict[str, str],
    namespaces: dict[str, str],
) -> list[str]:
    """Return rule 9's ``as_view()`` keyword content-policy pins for one source."""
    violations: list[str] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr != "as_view":
            continue
        view_name, _target_error = _as_view_target(node)
        if view_name in webhook_view_names:
            continue
        for keyword in node.keywords:
            if keyword.arg not in CONTENT_POLICY_ATTRIBUTES:
                continue
            if keyword.arg == "parser_classes" and _is_multipart_upload_parser_list(
                keyword.value, imported, namespaces
            ):
                continue
            violations.append(
                f"rule 9: {label} pins {keyword.arg} in an as_view() override on "
                f"{view_name or 'an unresolved view'}; the composed REST_FRAMEWORK "
                "defaults carry the JSON content contract"
            )
    return violations


def _content_policy_pin_violations(
    label: str, tree: ast.Module, webhook_view_names: frozenset[str]
) -> list[str]:
    """
    Return rule 9's per-view renderer/parser pin violations for one source.

    ``label`` names the source in the finding (``"demo: views.py"`` or the
    rendered managed views).  Closed world: no view pins ``renderer_classes``
    or ``parser_classes`` — as a class attribute or as an ``as_view()``
    keyword override, which DRF applies to the instance — except a webhook
    view (its raw body is the input) and a file upload's multipart parser
    policy.
    """
    imported, namespaces = _parser_class_bindings(tree)
    return _class_attribute_pin_violations(
        label, tree, webhook_view_names, imported, namespaces
    ) + _as_view_keyword_pin_violations(label, tree, webhook_view_names, imported, namespaces)


def _composed_json_default_violations() -> list[str]:
    """
    Return rule 9 violations when the composed REST_FRAMEWORK is not JSON-only.

    The generated ``settings/base.py`` delegates its ``REST_FRAMEWORK`` to
    ``quickscale_core.runtime.settings.compose_rest_framework``; the composed
    defaults install DRF's JSON renderer and parser.  The helper is imported at
    call time so a control can substitute it.
    """
    from quickscale_core.runtime.settings import compose_rest_framework  # noqa: PLC0415

    composed = compose_rest_framework(use_x_forwarded_for=False, trusted_proxy_count=0)
    violations: list[str] = []
    if composed.get("DEFAULT_RENDERER_CLASSES") != [JSON_RENDERER_CLASS]:
        violations.append(
            "rule 9: the composed REST_FRAMEWORK does not install the JSON renderer default"
        )
    if composed.get("DEFAULT_PARSER_CLASSES") != [JSON_PARSER_CLASS]:
        violations.append(
            "rule 9: the composed REST_FRAMEWORK does not install the JSON parser default"
        )
    return violations


def _rendered_managed_json_violations() -> list[str]:
    """
    Return rule 9 violations from core's managed-file renderer output.

    The managed files core renders into a generated project are outside the
    module corpus, so the detector renders them once and parses the result
    the same way module source is parsed (rule 9: generated project code that
    serves JSON follows rule 9).
    """
    from quickscale_core.manifest.social_manifest import (  # noqa: PLC0415
        render_social_managed_views_module,
    )

    content = render_social_managed_views_module(
        provider_allowlist=["youtube", "tiktok"],
        embed_provider_allowlist=["youtube", "tiktok"],
        layout_variant="list",
        cache_ttl_seconds=300,
        links_per_page=24,
        embeds_per_page=12,
    )
    tree = _parse(content)
    violations: list[str] = []
    if _uses_name(tree, "JsonResponse"):
        violations.append("rule 9: managed social views (rendered) use JsonResponse")
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        error_values = [
            value
            for key, value in zip(node.keys, node.values)
            if isinstance(key, ast.Constant) and key.value == "error"
        ]
        if error_values and isinstance(error_values[0], ast.Dict):
            violations.append("rule 9: managed social views (rendered) build an error body")
    violations.extend(
        _content_policy_pin_violations("managed social views (rendered)", tree, frozenset())
    )
    return violations
