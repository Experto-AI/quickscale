"""
Rule 9's collection-shape and router GET action mechanics.

Implementation detail of :mod:`scripts.module_conventions._routes_http_api_rules`;
that module imports the collection predicate from here.
"""

from __future__ import annotations

import ast

from scripts.module_conventions._routes_view_index import _base_name, _dotted_name
from scripts.module_conventions.core import _call_func_name


def _function_last_assignments(
    method: ast.FunctionDef | ast.AsyncFunctionDef,
    before: tuple[int, int] | None = None,
) -> dict[str, ast.expr]:
    """
    Return each local name's last assigned value in *method*, by position.

    Assignments at or after *before* (a return's position) are excluded, so a
    name rebound on another branch does not shadow the value a return reads.
    """
    found: dict[str, tuple[tuple[int, int], ast.expr]] = {}
    for node in ast.walk(method):
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        position = (node.lineno, node.col_offset)
        if before is not None and position >= before:
            continue
        for target in targets:
            if isinstance(target, ast.Name) and (
                target.id not in found or position >= found[target.id][0]
            ):
                found[target.id] = (position, value)
    return {name: value for name, (_position, value) in found.items()}


def _call_declares_many(call: ast.Call) -> bool:
    """Return whether a serializer call declares ``many=True`` literally."""
    return any(
        keyword.arg == "many"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is True
        for keyword in call.keywords
    )


def _value_is_a_list_value(
    value: ast.expr,
    assignments: dict[str, ast.expr],
    depth: int = 0,
) -> bool:
    """
    Return whether an expression visibly holds a list.

    A literal list or comprehension is a list; so is a name bound to one, a
    ``many=True`` serializer's ``.data``, a ``paginate_queryset`` result, and
    a name bound to any of these.  Anything else (a scalar, a one-object
    serializer's ``.data``, a computed value) is not claimed, so a one-key
    detail document stays a detail.
    """
    if isinstance(value, (ast.List, ast.ListComp)):
        return True
    if depth > 2:
        return False
    if isinstance(value, ast.Name):
        assigned = assignments.get(value.id)
        return assigned is not None and _value_is_a_list_value(assigned, assignments, depth + 1)
    if isinstance(value, ast.Attribute) and value.attr == "data":
        source = value.value
        if isinstance(source, ast.Call):
            return _call_declares_many(source)
        if isinstance(source, ast.Name):
            assigned = assignments.get(source.id)
            return isinstance(assigned, ast.Call) and _call_declares_many(assigned)
    if isinstance(value, ast.Call):
        callee = _call_func_name(value)
        if callee is None:
            return False
        callee_name = callee.rsplit(".", 1)[-1]
        if callee_name == "paginate_queryset":
            return True
        if callee_name == "list":
            return any(
                _value_is_a_list_value(argument, assignments, depth + 1) for argument in value.args
            )
    return False


def _call_body(call: ast.Call) -> ast.expr | None:
    """Return a response call's body: its first argument or ``data=`` value."""
    if call.args:
        return call.args[0]
    return next((keyword.value for keyword in call.keywords if keyword.arg == "data"), None)


def _resolve_assigned(
    value: ast.expr,
    assignments: dict[str, ast.expr],
    depth: int = 0,
) -> ast.expr:
    """Resolve a local name to its assigned value, within a bounded chain."""
    while isinstance(value, ast.Name) and depth <= 3:
        assigned = assignments.get(value.id)
        if assigned is None:
            break
        value = assigned
        depth += 1
    return value


def _is_one_list_envelope(body: ast.expr, assignments: dict[str, ast.expr]) -> bool:
    """Return whether *body* visibly is a one-list-key document."""
    resolved = _resolve_assigned(body, assignments)
    return (
        isinstance(resolved, ast.Dict)
        and len(resolved.keys) == 1
        and _value_is_a_list_value(resolved.values[0], assignments)
    )


def _method_returns_a_collection(
    method: ast.FunctionDef | ast.AsyncFunctionDef,
) -> bool:
    """
    Return whether a handler body answers with a collection shape.

    A paginated bare list answers through ``get_paginated_response``; an
    unpaginated collection answers a bare list or a one-list-key document
    (the orgs ``{"organizations": [...]}`` envelope).  A multi-key document is
    a composite, and a one-key scalar document is a detail; neither is claimed.
    """
    for node in ast.walk(method):
        if not isinstance(node, ast.Return) or not isinstance(node.value, ast.Call):
            continue
        assignments = _function_last_assignments(method, before=(node.lineno, node.col_offset))
        callee = _call_func_name(node.value)
        if callee is None:
            continue
        callee_name = callee.rsplit(".", 1)[-1]
        if callee_name == "get_paginated_response":
            return True
        if callee_name != "Response":
            continue
        body = _call_body(node.value)
        if body is None:
            continue
        if _value_is_a_list_value(body, assignments):
            return True
        if _is_one_list_envelope(body, assignments):
            return True
    return False


def _is_router_get_action(method: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """
    Return whether *method* is a DRF ``@action`` serving GET.

    DRF's ``@action`` defaults to ``methods=["get"]``, so a missing
    ``methods`` value is a GET action.  A literal ``methods`` list is a GET
    action only when it names ``get``; a non-literal value cannot prove the
    action POST-only and is discovered as a GET action.
    """
    for decorator in method.decorator_list:
        func = decorator.func if isinstance(decorator, ast.Call) else decorator
        dotted = _dotted_name(func)
        if dotted is None or dotted.rsplit(".", 1)[-1] != "action":
            continue
        if not isinstance(decorator, ast.Call):
            return True
        methods = next(
            (keyword.value for keyword in decorator.keywords if keyword.arg == "methods"),
            # DRF binds `methods` as @action's first positional argument.
            decorator.args[0] if decorator.args else None,
        )
        if methods is None:
            return True
        if isinstance(methods, (ast.List, ast.Tuple)) and all(
            isinstance(element, ast.Constant) and isinstance(element.value, str)
            for element in methods.elts
        ):
            return any(
                element.value.lower() == "get"  # type: ignore[attr-defined]
                for element in methods.elts
            )
        return True
    return False


def _find_get_actions(
    name: str,
    classes: dict[str, tuple[ast.ClassDef, str]],
    seen: set[str],
    found: list[tuple[ast.FunctionDef | ast.AsyncFunctionDef, str]],
    reported_names: set[str],
) -> None:
    """Collect a view's router GET actions, following in-module bases."""
    if name in seen or name not in classes:
        return
    seen.add(name)
    node, _rel = classes[name]
    for statement in node.body:
        if not isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if statement.name in reported_names:
            continue
        reported_names.add(statement.name)
        if _is_router_get_action(statement):
            found.append((statement, name))
    for base in node.bases:
        base_name = _base_name(base)
        if base_name is not None:
            _find_get_actions(base_name, classes, seen, found, reported_names)


def _paginated_variable_names(assignments: dict[str, ast.expr]) -> set[str]:
    """Return local names bound to a ``paginate_queryset`` call's result."""
    names: set[str] = set()
    for name, value in assignments.items():
        if not isinstance(value, ast.Call):
            continue
        callee = _call_func_name(value)
        if callee is not None and callee.rsplit(".", 1)[-1] == "paginate_queryset":
            names.add(name)
    return names


def _derives_from_paginated(
    value: ast.expr,
    paginated: set[str],
    assignments: dict[str, ast.expr],
    depth: int = 0,
) -> bool:
    """Return whether *value* is built from a paginated variable's result."""
    if isinstance(value, ast.Name) and value.id in paginated:
        return True
    if depth > 3:
        return False
    if isinstance(value, ast.Name):
        assigned = assignments.get(value.id)
        return assigned is not None and _derives_from_paginated(
            assigned, paginated, assignments, depth + 1
        )
    if isinstance(value, ast.ListComp):
        return any(
            _derives_from_paginated(generator.iter, paginated, assignments, depth + 1)
            for generator in value.generators
        )
    if isinstance(value, (ast.List, ast.Tuple)):
        return any(
            _derives_from_paginated(element, paginated, assignments, depth + 1)
            for element in value.elts
        )
    if isinstance(value, ast.Dict):
        return any(
            _derives_from_paginated(item, paginated, assignments, depth + 1)
            for item in value.values
        )
    if isinstance(value, ast.Attribute) and value.attr == "data":
        return _derives_from_paginated(value.value, paginated, assignments, depth + 1)
    if isinstance(value, ast.Call):
        callee = _call_func_name(value)
        if callee is not None and callee.rsplit(".", 1)[-1] == "paginate_queryset":
            return True
        return any(
            _derives_from_paginated(argument, paginated, assignments, depth + 1)
            for argument in value.args
        )
    if isinstance(value, ast.Subscript):
        return _derives_from_paginated(value.value, paginated, assignments, depth + 1)
    return False


def _action_answers_unpaged_collection(method: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """
    Return whether a GET action answers a collection outside the bare-list form.

    Detection is not authorization: a one-list-key envelope is claimed as a
    collection and fails in an action even when its data is paged, because a
    paged list answers the bare list ``get_paginated_response`` returns.  A
    bare list must be built from a ``paginate_queryset`` result, and a
    ``get_paginated_response`` return must wrap such derived data.  A
    paginator call whose page never reaches the return, and ordering alone,
    do not page the answer.
    """
    for node in ast.walk(method):
        if not isinstance(node, ast.Return) or not isinstance(node.value, ast.Call):
            continue
        assignments = _function_last_assignments(method, before=(node.lineno, node.col_offset))
        paginated = _paginated_variable_names(assignments)
        callee = _call_func_name(node.value)
        if callee is None:
            continue
        callee_name = callee.rsplit(".", 1)[-1]
        if callee_name == "get_paginated_response":
            data = _call_body(node.value)
            if (
                data is not None
                and not _is_one_list_envelope(data, assignments)
                and _derives_from_paginated(data, paginated, assignments)
            ):
                continue
            return True
        if callee_name != "Response":
            continue
        body = _call_body(node.value)
        if body is None:
            continue
        if _is_one_list_envelope(body, assignments):
            return True
        if _value_is_a_list_value(body, assignments) and not _derives_from_paginated(
            body, paginated, assignments
        ):
            return True
    return False
