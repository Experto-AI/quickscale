"""Source-preserving rewrite of the pre-facade local-media read."""

from __future__ import annotations

import ast
import symtable

_MEDIA_READ_LITERAL = "QS_ALLOW_LOCAL_MEDIA"
_MEDIA_READ_REPLACEMENT = "allow_local_media(config)"
_MEDIA_HELPER_NAME = "allow_local_media"
_SCOPE_NODES = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.Lambda,
    ast.ClassDef,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
    ast.TypeAlias,
)


def _is_canonical_media_read(node: ast.Call) -> bool:
    """Return whether *node* is the retired inline local-media allowance read."""
    if not (isinstance(node.func, ast.Name) and node.func.id == "config"):
        return False
    if len(node.args) != 1:
        return False
    argument = node.args[0]
    if not (
        isinstance(argument, ast.Constant) and argument.value == _MEDIA_READ_LITERAL
    ):
        return False
    keywords = {keyword.arg: keyword.value for keyword in node.keywords}
    if set(keywords) != {"default", "cast"}:
        return False
    default = keywords["default"]
    cast = keywords["cast"]
    return (
        isinstance(default, ast.Constant)
        and default.value is False
        and isinstance(cast, ast.Name)
        and cast.id == "bool"
    )


def _media_read_nodes(tree: ast.AST) -> tuple[list[ast.Call], bool]:
    """Return canonical media reads and whether another read shape exists."""
    canonical = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and _is_canonical_media_read(node)
    ]
    allowed_literals = {
        id(node.args[0])
        for node in canonical
        if node.args and isinstance(node.args[0], ast.Constant)
    }
    unsupported = any(
        isinstance(node, ast.Constant)
        and node.value == _MEDIA_READ_LITERAL
        and id(node) not in allowed_literals
        for node in ast.walk(tree)
    )
    return canonical, unsupported


def _replace_media_reads(
    segment: str, nodes: list[ast.Call], *, first_line: int
) -> str:
    """Replace canonical media-read source spans inside *segment*."""
    if not nodes:
        return segment
    offsets = [0]
    for line in segment.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line.encode("utf-8")))
    data = segment.encode("utf-8")
    spans = []
    for node in nodes:
        start = offsets[node.lineno - first_line] + node.col_offset
        end_line = node.end_lineno or node.lineno
        end = offsets[end_line - first_line] + (node.end_col_offset or 0)
        spans.append((start, end))
    for start, end in sorted(spans, reverse=True):
        data = data[:start] + _MEDIA_READ_REPLACEMENT.encode("utf-8") + data[end:]
    return data.decode("utf-8")


def _binds_media_helper(text: str) -> bool:
    """Return whether the module scope binds the helper name.

    Python's symbol table owns the scope rules, so a binding inside a
    module-level branch, loop or ``try`` is caught, while an import that only
    binds another name (``import pkg.allow_local_media``) is not.
    """
    try:
        module_table = symtable.symtable(text, "<settings>", "exec")
        symbol = module_table.lookup(_MEDIA_HELPER_NAME)
    except SyntaxError, KeyError:
        return False
    return symbol.is_assigned() or symbol.is_imported() or symbol.is_namespace()


def _module_scope_media_reads(
    tree: ast.Module,
) -> tuple[list[ast.Call] | None, bool]:
    """Return media reads only when every read lives at module scope.

    The helper import ships in the module-level replacement block; a read
    inside a function, class, lambda or comprehension can resolve
    ``allow_local_media`` to a donor binding in that scope, so the rewrite
    refuses instead of proving each nested scope.
    """
    parents: dict[int, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[id(child)] = parent
    media_reads, unsupported = _media_read_nodes(tree)
    for node in media_reads:
        ancestor = parents.get(id(node))
        while ancestor is not None and not isinstance(ancestor, ast.Module):
            if isinstance(ancestor, _SCOPE_NODES):
                return None, unsupported
            ancestor = parents.get(id(ancestor))
    return media_reads, unsupported


def _rewrite_media_reads(
    text: str,
    tree: ast.Module,
    span: tuple[int, int],
    block: str,
) -> str | None:
    """Rewrite the donor's executable media reads around the contract *span*.

    The helper import ships with *block*, so only module-scope reads after the
    span can be rewritten.  A donor with an earlier, inside-span, nested-scope
    or differently shaped read, or one that already binds
    ``allow_local_media``, returns ``None``; the caller keeps its fail-closed
    refusal instead of hoisting imports, calling a donor binding, or
    manufacturing a read the donor never had.
    """
    if _binds_media_helper(text):
        return None
    media_reads, unsupported = _module_scope_media_reads(tree)
    if media_reads is None or unsupported:
        return None
    if media_reads and any(node.lineno <= span[1] for node in media_reads):
        return None
    if not media_reads:
        return None
    lines = text.splitlines(keepends=True)
    return (
        "".join(lines[: span[0] - 1])
        + block
        + _replace_media_reads(
            "".join(lines[span[1] :]), media_reads, first_line=span[1] + 1
        )
    )
