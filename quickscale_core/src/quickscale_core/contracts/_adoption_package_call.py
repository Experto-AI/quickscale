"""Verified package-call evidence for generated-project contract adoption.

This sibling owns the ``package_call`` predicate, split from
:mod:`_adoption_modes` under the same split-facade seam: a Python target
passes only on a live call or binding of the named facade symbol, and a
template target only on a live ``qs_ui`` tag invocation.  The template
scan is self-contained and never imports Django, because the generator
runtime that evaluates adoption checks is Django-free.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator, Sequence

from quickscale_core.manifest._package_call import (
    PACKAGE_CALL_MODULES,
    PACKAGE_CALL_TEMPLATE_LIBRARY,
)


def _container_truthiness(
    node: ast.List | ast.Tuple | ast.Set | ast.Dict,
) -> bool | None:
    """Return a literal container's truthiness, or ``None`` when open.

    A starred element or ``**`` unpacking can make the runtime container
    empty or non-empty regardless of the literal, so it stays open.
    """
    if isinstance(node, ast.Dict):
        if any(key is None for key in node.keys):
            return None
        return bool(node.keys)
    if any(isinstance(elt, ast.Starred) for elt in node.elts):
        return None
    return bool(node.elts)


def _bool_op_truthiness(node: ast.BoolOp) -> bool | None:
    """Return a short-circuit expression's definite truthiness, if any."""
    truths = [_constant_truthiness(value) for value in node.values]
    if isinstance(node.op, ast.And):
        if any(truth is False for truth in truths):
            return False
        return True if all(truth is True for truth in truths) else None
    if any(truth is True for truth in truths):
        return True
    return False if all(truth is False for truth in truths) else None


def _constant_truthiness(node: ast.expr) -> bool | None:
    """Return a literal test's truthiness, or ``None`` when it is not literal.

    ``TYPE_CHECKING`` tests are constant-dead, and ``and``/``or`` fold over
    their constant operands, so ``False and X`` and ``TYPE_CHECKING and X``
    are dead while ``True or X`` is definitely live.
    """
    if isinstance(node, ast.Name) and node.id == "TYPE_CHECKING":
        return False
    if isinstance(node, ast.Attribute) and node.attr == "TYPE_CHECKING":
        return False
    if isinstance(node, ast.Constant):
        return bool(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        inner = _constant_truthiness(node.operand)
        return None if inner is None else not inner
    if isinstance(node, ast.BoolOp):
        return _bool_op_truthiness(node)
    if isinstance(node, (ast.List, ast.Tuple, ast.Set, ast.Dict)):
        return _container_truthiness(node)
    return None


def _dotted_parts(node: ast.AST) -> tuple[str, ...] | None:
    """Return the dotted name *node* spells, or ``None``."""
    parts: list[str] = []
    current = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if not isinstance(current, ast.Name):
        return None
    parts.append(current.id)
    return tuple(reversed(parts))


def _resolve_dotted(parts: tuple[str, ...], bindings: dict[str, str]) -> str:
    """Resolve a dotted name through the live import bindings."""
    base = bindings.get(parts[0], parts[0])
    return ".".join((base, *parts[1:]))


def _drop(bindings: dict[str, str], name: str | None) -> None:
    """Forget *name*'s binding, if it had one."""
    if name is not None:
        bindings.pop(name, None)


def _visit_arguments(
    args: ast.arguments, bindings: dict[str, str], declared: str
) -> bool:
    """Return whether any executed argument expression uses *declared*."""
    annotated = (
        *args.posonlyargs,
        *args.args,
        *args.kwonlyargs,
        *((args.vararg,) if args.vararg else ()),
        *((args.kwarg,) if args.kwarg else ()),
    )
    for arg in annotated:
        if arg.annotation is not None and _visit_expr(
            arg.annotation, bindings, declared
        ):
            return True
    defaults = (*args.defaults, *(d for d in args.kw_defaults if d is not None))
    return any(_visit_expr(default, bindings, declared) for default in defaults)


def _visit_target(node: ast.AST, bindings: dict[str, str], declared: str) -> bool:
    """Apply one binding target, returning whether its reads use *declared*."""
    if isinstance(node, ast.Name):
        _drop(bindings, node.id)
        return False
    if isinstance(node, (ast.Tuple, ast.List)):
        return any(_visit_target(elt, bindings, declared) for elt in node.elts)
    if isinstance(node, ast.Starred):
        return _visit_target(node.value, bindings, declared)
    if isinstance(node, ast.Attribute):
        return _visit_expr(node.value, bindings, declared)
    if isinstance(node, ast.Subscript):
        return _visit_expr(node.value, bindings, declared) or _visit_expr(
            node.slice, bindings, declared
        )
    return False


def _visit_comprehension(
    generators: list[ast.comprehension],
    elements: tuple[ast.expr, ...],
    bindings: dict[str, str],
    declared: str,
) -> bool:
    """Return whether a comprehension body uses *declared* in its own scope."""
    local = dict(bindings)
    for generator in generators:
        if _visit_expr(generator.iter, local, declared):
            return True
        if _visit_target(generator.target, local, declared):
            return True
        if any(_visit_expr(cond, local, declared) for cond in generator.ifs):
            return True
    return any(_visit_expr(element, local, declared) for element in elements)


def _visit_pattern(node: ast.AST, bindings: dict[str, str], declared: str) -> bool:
    """Apply one match pattern, dropping every name it captures."""
    if isinstance(node, ast.MatchValue):
        return _visit_expr(node.value, bindings, declared)
    if isinstance(node, ast.MatchAs):
        matched = (
            _visit_pattern(node.pattern, bindings, declared)
            if node.pattern is not None
            else False
        )
        _drop(bindings, node.name)
        return matched
    if isinstance(node, ast.MatchStar):
        _drop(bindings, node.name)
        return False
    if isinstance(node, ast.MatchMapping):
        matched = any(
            _visit_expr(key, bindings, declared) for key in node.keys if key is not None
        ) or any(_visit_pattern(p, bindings, declared) for p in node.patterns)
        _drop(bindings, node.rest)
        return matched
    if isinstance(node, ast.MatchClass):
        return (
            _visit_expr(node.cls, bindings, declared)
            or any(_visit_pattern(p, bindings, declared) for p in node.patterns)
            or any(_visit_pattern(p, bindings, declared) for p in node.kwd_patterns)
        )
    if isinstance(node, (ast.MatchSequence, ast.MatchOr)):
        return any(_visit_pattern(p, bindings, declared) for p in node.patterns)
    return False


def _visit_name_or_attribute(
    node: ast.Name | ast.Attribute, bindings: dict[str, str], declared: str
) -> bool:
    """Return whether a name or dotted attribute uses *declared*."""
    if isinstance(node, ast.Name):
        return isinstance(node.ctx, ast.Load) and bindings.get(node.id) == declared
    if isinstance(node.ctx, ast.Load):
        parts = _dotted_parts(node)
        if parts is not None and _resolve_dotted(parts, bindings) == declared:
            return True
    return _visit_expr(node.value, bindings, declared)


def _visit_conditional_expr(
    node: ast.IfExp | ast.BoolOp, bindings: dict[str, str], declared: str
) -> bool:
    """Return whether a conditional or short-circuit expression uses it live."""
    if isinstance(node, ast.IfExp):
        if _visit_expr(node.test, bindings, declared):
            return True
        truthiness = _constant_truthiness(node.test)
        if truthiness is not False and _visit_expr(node.body, bindings, declared):
            return True
        return truthiness is not True and _visit_expr(node.orelse, bindings, declared)
    for value in node.values:
        if _visit_expr(value, bindings, declared):
            return True
        truthiness = _constant_truthiness(value)
        if isinstance(node.op, ast.And) and truthiness is False:
            break
        if isinstance(node.op, ast.Or) and truthiness is True:
            break
    return False


def _visit_comprehension_expr(
    node: ast.ListComp | ast.SetComp | ast.GeneratorExp | ast.DictComp,
    bindings: dict[str, str],
    declared: str,
) -> bool:
    """Return whether a comprehension body uses *declared*."""
    elements = (node.key, node.value) if isinstance(node, ast.DictComp) else (node.elt,)
    return _visit_comprehension(node.generators, elements, bindings, declared)


def _visit_child_exprs(node: ast.AST, bindings: dict[str, str], declared: str) -> bool:
    """Return whether any child expression of *node* uses *declared*."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.keyword):
            if _visit_expr(child.value, bindings, declared):
                return True
        elif isinstance(child, ast.expr):
            if _visit_expr(child, bindings, declared):
                return True
    return False


def _visit_expr(node: ast.AST, bindings: dict[str, str], declared: str) -> bool:
    """Return whether an executed expression uses the declared symbol."""
    if isinstance(node, (ast.Name, ast.Attribute)):
        return _visit_name_or_attribute(node, bindings, declared)
    if isinstance(node, ast.Lambda):
        return _visit_arguments(node.args, bindings, declared)
    if isinstance(node, (ast.IfExp, ast.BoolOp)):
        return _visit_conditional_expr(node, bindings, declared)
    if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
        return _visit_comprehension_expr(node, bindings, declared)
    if isinstance(node, ast.NamedExpr):
        return _visit_expr(node.value, bindings, declared) or _visit_target(
            node.target, bindings, declared
        )
    return _visit_child_exprs(node, bindings, declared)


def _register_import(
    node: ast.Import | ast.ImportFrom, bindings: dict[str, str]
) -> None:
    """Register an import's bindings in the one live namespace.

    Registering overwrites any earlier binding of the same local name, in
    either form; a star import clears every binding, because it may shadow
    any name.  A relative import binds a name this checker cannot resolve
    to a facade path, so it drops the local binding instead of registering.
    """
    if isinstance(node, ast.ImportFrom):
        for alias in node.names:
            if alias.name == "*":
                bindings.clear()
                continue
            local = alias.asname or alias.name
            if node.level == 0 and node.module:
                bindings[local] = f"{node.module}.{alias.name}"
            else:
                bindings.pop(local, None)
        return
    for alias in node.names:
        if alias.asname:
            bindings[alias.asname] = alias.name
        else:
            root = alias.name.split(".", 1)[0]
            bindings[root] = root


def _visit_function_def(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    bindings: dict[str, str],
    declared: str,
) -> bool:
    """Visit a definition's executed parts; its body never runs here."""
    if any(_visit_expr(dec, bindings, declared) for dec in node.decorator_list):
        return True
    matched = _visit_arguments(node.args, bindings, declared)
    _drop(bindings, node.name)
    return matched


def _declared_global_names(statements: Sequence[ast.stmt]) -> set[str]:
    """Return names declared ``global`` in a class body, functions excluded."""
    names: set[str] = set()
    stack: list[ast.AST] = list(statements)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        if isinstance(node, ast.Global):
            names.update(node.names)
            continue
        stack.extend(ast.iter_child_nodes(node))
    return names


def _visit_class_def(
    node: ast.ClassDef, bindings: dict[str, str], declared: str
) -> bool:
    """Visit a class body in its own namespace copy, then bind its name.

    Writes to names the body declares ``global`` propagate back to the
    enclosing namespace, matching CPython class-body scoping.
    """
    if any(_visit_expr(dec, bindings, declared) for dec in node.decorator_list):
        return True
    if any(_visit_expr(base, bindings, declared) for base in node.bases):
        return True
    if any(_visit_expr(kw.value, bindings, declared) for kw in node.keywords):
        return True
    local = dict(bindings)
    matched = _visit_statements(node.body, local, declared)
    for name in _declared_global_names(node.body):
        if name in local:
            bindings[name] = local[name]
        else:
            _drop(bindings, name)
    _drop(bindings, node.name)
    return matched


def _visit_aug_assign(
    node: ast.AugAssign, bindings: dict[str, str], declared: str
) -> bool:
    """Visit an augmented assignment: the target reads, then rebinds."""
    if isinstance(node.target, ast.Name):
        if bindings.get(node.target.id) == declared:
            return True
        if _visit_expr(node.value, bindings, declared):
            return True
        _drop(bindings, node.target.id)
        return False
    return _visit_target(node.target, bindings, declared) or _visit_expr(
        node.value, bindings, declared
    )


def _visit_try(
    node: ast.Try | ast.TryStar, bindings: dict[str, str], declared: str
) -> bool:
    """Visit a ``try`` statement's suites in order."""
    if _visit_statements(node.body, bindings, declared):
        return True
    for handler in node.handlers:
        if handler.type is not None and _visit_expr(handler.type, bindings, declared):
            return True
        _drop(bindings, handler.name)
        if _visit_statements(handler.body, bindings, declared):
            return True
    return _visit_statements(node.orelse, bindings, declared) or _visit_statements(
        node.finalbody, bindings, declared
    )


def _visit_match(node: ast.Match, bindings: dict[str, str], declared: str) -> bool:
    """Visit a ``match`` subject, case patterns, guards, and bodies."""
    if _visit_expr(node.subject, bindings, declared):
        return True
    for case in node.cases:
        if _visit_pattern(case.pattern, bindings, declared):
            return True
        if case.guard is not None and _visit_expr(case.guard, bindings, declared):
            return True
        if _visit_statements(case.body, bindings, declared):
            return True
    return False


def _visit_branch_statement(
    node: ast.If | ast.While, bindings: dict[str, str], declared: str
) -> bool:
    """Visit an ``if``/``while`` test and its constant-live arms."""
    if _visit_expr(node.test, bindings, declared):
        return True
    truthiness = _constant_truthiness(node.test)
    if truthiness is not False and _visit_statements(node.body, bindings, declared):
        return True
    return truthiness is not True and _visit_statements(node.orelse, bindings, declared)


def _visit_for_statement(
    node: ast.For | ast.AsyncFor, bindings: dict[str, str], declared: str
) -> bool:
    """Visit a loop's iterable, target, body, and ``else`` suite."""
    return (
        _visit_expr(node.iter, bindings, declared)
        or _visit_target(node.target, bindings, declared)
        or _visit_statements(node.body, bindings, declared)
        or _visit_statements(node.orelse, bindings, declared)
    )


def _visit_with_statement(
    node: ast.With | ast.AsyncWith, bindings: dict[str, str], declared: str
) -> bool:
    """Visit a ``with`` statement's items and body."""
    for item in node.items:
        if _visit_expr(item.context_expr, bindings, declared):
            return True
        if item.optional_vars is not None and _visit_target(
            item.optional_vars, bindings, declared
        ):
            return True
    return _visit_statements(node.body, bindings, declared)


def _visit_assignment_statement(
    node: ast.Assign | ast.AnnAssign | ast.AugAssign | ast.Delete | ast.TypeAlias,
    bindings: dict[str, str],
    declared: str,
) -> bool:
    """Visit a binding statement after its value."""
    if isinstance(node, ast.Assign):
        return _visit_expr(node.value, bindings, declared) or any(
            _visit_target(target, bindings, declared) for target in node.targets
        )
    if isinstance(node, ast.AnnAssign):
        return (
            (
                node.annotation is not None
                and _visit_expr(node.annotation, bindings, declared)
            )
            or (node.value is not None and _visit_expr(node.value, bindings, declared))
            or _visit_target(node.target, bindings, declared)
        )
    if isinstance(node, ast.AugAssign):
        return _visit_aug_assign(node, bindings, declared)
    if isinstance(node, ast.Delete):
        return any(_visit_target(t, bindings, declared) for t in node.targets)
    return _visit_expr(node.value, bindings, declared) or _visit_target(
        node.name, bindings, declared
    )


def _visit_generic_statement(
    node: ast.stmt, bindings: dict[str, str], declared: str
) -> bool:
    """Return whether any child statement or expression uses *declared*."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.stmt):
            if _visit_statement(child, bindings, declared):
                return True
        elif isinstance(child, ast.expr):
            if _visit_expr(child, bindings, declared):
                return True
    return False


def _visit_statement(node: ast.stmt, bindings: dict[str, str], declared: str) -> bool:
    """Visit one statement in order, applying its bindings to *bindings*."""
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        _register_import(node, bindings)
        return False
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return _visit_function_def(node, bindings, declared)
    if isinstance(node, ast.ClassDef):
        return _visit_class_def(node, bindings, declared)
    if isinstance(node, (ast.If, ast.While)):
        return _visit_branch_statement(node, bindings, declared)
    if isinstance(node, (ast.For, ast.AsyncFor)):
        return _visit_for_statement(node, bindings, declared)
    if isinstance(node, (ast.With, ast.AsyncWith)):
        return _visit_with_statement(node, bindings, declared)
    if isinstance(node, (ast.Try, ast.TryStar)):
        return _visit_try(node, bindings, declared)
    if isinstance(node, ast.Match):
        return _visit_match(node, bindings, declared)
    if isinstance(
        node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Delete, ast.TypeAlias)
    ):
        return _visit_assignment_statement(node, bindings, declared)
    return _visit_generic_statement(node, bindings, declared)


def _visit_statements(
    statements: Sequence[ast.stmt], bindings: dict[str, str], declared: str
) -> bool:
    """Visit a statement list in order, stopping after a terminator."""
    for statement in statements:
        if _visit_statement(statement, bindings, declared):
            return True
        if isinstance(statement, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
            break
    return False


def _python_package_call_problem(source: str, declared: str) -> str | None:
    """Return why *source* has no live call or binding of *declared*."""
    module = declared.rpartition(".")[0]
    if module not in PACKAGE_CALL_MODULES:
        return f"declared package call {declared!r} does not name a facade symbol"
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return f"target is not valid Python: {error.msg}"
    if _visit_statements(tree.body, {}, declared):
        return None
    return f"target has no live call or binding of {declared!r}"


_TEMPLATE_TOKEN_RE = re.compile(r"{#.*?#}|{%.*?%}|{{.*?}}")


def _template_tag_names(source: str) -> Iterator[str]:
    """Yield live ``{% tag %}`` names under Django 6.x lexer tokenization.

    Tokens are single-line ``{# ... #}``, ``{% ... %}``, and ``{{ ... }}``
    spans, mirroring ``django.template.base.Lexer``: a dash form's first
    word is ``-`` (an invalid tag, never an invocation), a tag split over
    lines is text, and an unclosed opener matches nothing without hiding
    a later complete token.  ``comment`` and ``verbatim`` spans are
    skipped to their end tags, matched by first word only: a named
    ``verbatim`` block or an end tag carrying arguments diverges from
    Django's exact end-state and stays a known limit.
    """
    skipped: str | None = None
    for match in _TEMPLATE_TOKEN_RE.finditer(source):
        token = match.group(0)
        if not token.startswith("{%"):
            continue
        words = token[2:-2].split()
        name = words[0] if words else ""
        if skipped is not None:
            if name == f"end{skipped}":
                skipped = None
            continue
        if name in {"comment", "verbatim"}:
            skipped = name
            continue
        if name:
            yield name


def _template_package_call_problem(source: str, declared: str) -> str | None:
    """Return why *source* has no live invocation of the declared tag."""
    tag = declared.removeprefix(f"{PACKAGE_CALL_TEMPLATE_LIBRARY}.")
    if any(name == tag for name in _template_tag_names(source)):
        return None
    return f"target has no live {tag!r} tag invocation"


def package_call_problem(source: str, declared: str) -> str | None:
    """Return why *source* lacks the declared verified package call.

    A Python declaration (``<module>.<symbol>``) passes on a live call or
    binding of that symbol, in executed statement order: a use before its
    import, after a rebinding of the imported name (by assignment, ``def``,
    ``class``, import, ``except ... as``, or a match capture), inside a
    dead branch, or inside a function body proves nothing, and class-body
    bindings stay in the class namespace.  Comments and strings carry no
    such node, and an import beside unrelated text proves nothing.  A
    template declaration (``qs_ui.<tag>``) passes on a live tag invocation
    outside ``comment`` and ``verbatim`` spans; a ``load`` line is not
    required, since the invocation itself is the witness.  Malformed
    input fails closed.  Known limits, fail-closed or documented here:
    non-constant arms share one sequential bindings namespace rather than
    merging per path; empty-literal loop and comprehension bodies, lazy
    generator-expression bodies, a ``__name__`` guard, ``assert False``
    fallthrough, and handler-type references are not folded dead; and a
    bare ``import`` of a package root resolves dotted paths under it
    without proving the submodule was imported.
    """
    if declared.startswith(f"{PACKAGE_CALL_TEMPLATE_LIBRARY}."):
        return _template_package_call_problem(source, declared)
    return _python_package_call_problem(source, declared)
