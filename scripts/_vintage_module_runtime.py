"""
Shipped-module runtime-path derivation for the runtime-adoption rule.

A change under ``quickscale_modules/<name>/src/`` reaches an existing project
through its embedded module, so the gate watches that tree separately from the
core runtime.  Mechanical release stamps and comment/docstring-only Python
edits are not behavior changes and stay exempt.  The private sibling also owns
the content-check target helpers, so the class rule keeps one implementation
and remains below the file-size ceiling.  Siblings never import the facade
(decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterable

#: Root of the shipped module workspace; only a module's ``src/`` tree is
#: runtime code that an existing project carries through its embedded copy.
MODULE_RUNTIME_ROOT = "quickscale_modules/"


def _module_runtime_module(path: str) -> str | None:
    """Return the shipped module whose runtime tree *path* belongs to."""
    if not path.startswith(MODULE_RUNTIME_ROOT):
        return None
    parts = path[len(MODULE_RUNTIME_ROOT) :].split("/")
    if len(parts) < 3 or not parts[0] or parts[1] != "src" or not parts[2]:
        return None
    return parts[0]


def _module_runtime_paths(paths: Iterable[str]) -> tuple[str, ...]:
    """Return the changed paths under a shipped module's runtime tree."""
    return tuple(path for path in paths if _module_runtime_module(path) is not None)


def _module_runtime_modules(paths: Iterable[str]) -> tuple[str, ...]:
    """Return the distinct shipped modules whose runtime code changed."""
    return tuple(
        sorted({module for path in paths if (module := _module_runtime_module(path)) is not None})
    )


def _is_module_version_file(path: str) -> bool:
    """Return whether *path* is a shipped module package's version file."""
    parts = path.split("/")
    return (
        len(parts) == 5
        and parts[0] == "quickscale_modules"
        and bool(parts[1])
        and parts[2] == "src"
        and parts[3] == f"quickscale_modules_{parts[1]}"
        and parts[4] == "__init__.py"
    )


def _version_stamp_normalized(text: str) -> str:
    """Return an AST dump with every module-level release stamp value masked."""
    tree = ast.parse(text)
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "__version__"
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            node.value = ast.Constant(value="<stamp>")
    return ast.dump(tree, include_attributes=False)


def _is_version_stamp_only(before: str, after: str) -> bool:
    """Return whether two sources differ only in a module-level release stamp."""
    try:
        return _version_stamp_normalized(before) == _version_stamp_normalized(after)
    except SyntaxError, ValueError:
        return False


def _strip_docstrings(tree: ast.AST) -> None:
    """Remove module, class and function docstrings from *tree* in place."""
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = getattr(node, "body", [])
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            node.body = body[1:]


def _ast_dump(text: str) -> str | None:
    """Return a docstring-free AST dump, or ``None`` when it cannot parse."""
    try:
        tree = ast.parse(text)
    except SyntaxError, ValueError:
        return None
    _strip_docstrings(tree)
    return ast.dump(tree, include_attributes=False)


def _is_comment_or_docstring_only(before: str, after: str) -> bool:
    """Return whether two Python sources differ only in prose."""
    before_dump = _ast_dump(before)
    return before_dump is not None and before_dump == _ast_dump(after)


def _module_runtime_contract_paths(
    paths: Iterable[str],
    *,
    before_text: Callable[[str], tuple[str | None, ...]],
    after_text: Callable[[str], str | None],
) -> tuple[str, ...]:
    """
    Return module runtime paths that changed beyond metadata edits.

    ``make bump-version`` rewrites every module package ``__init__.py`` stamp
    in lockstep, and a Python edit whose only difference is a comment or
    docstring changes no runtime behavior.  Neither metadata edit demands an
    adoption step.  A behavior edit in the same file still differs after both
    normalizations and stays watched, and a version-looking assignment in any
    other runtime file is not exempt.  An empty retained file is a real before
    side; only an absent one leaves an addition or deletion watched.
    """
    kept: list[str] = []
    for path in _module_runtime_paths(paths):
        after = after_text(path)
        if after is None:
            kept.append(path)
            continue
        before_values = tuple(text for text in before_text(path) if text is not None)
        if (
            _is_module_version_file(path)
            and before_values
            and all(_is_version_stamp_only(text, after) for text in before_values)
        ):
            continue
        if (
            path.endswith(".py")
            and before_values
            and all(_is_comment_or_docstring_only(text, after) for text in before_values)
        ):
            continue
        kept.append(path)
    return tuple(kept)


def _runtime_beyond_prose(
    paths: Iterable[str],
    *,
    before_text: Callable[[str], tuple[str | None, ...]],
    after_text: Callable[[str], str | None],
) -> tuple[str, ...]:
    """Return public runtime paths that changed beyond Python prose."""
    kept: list[str] = []
    for path in paths:
        after = after_text(path)
        if after is None:
            kept.append(path)
            continue
        before_values = tuple(text for text in before_text(path) if text is not None)
        if (
            path.endswith(".py")
            and before_values
            and all(_is_comment_or_docstring_only(text, after) for text in before_values)
        ):
            continue
        kept.append(path)
    return tuple(kept)


def _content_check_target_paths(raw_check: object) -> tuple[str, ...]:
    """Return the declared target paths of a content/hash check."""
    if not isinstance(raw_check, dict):
        return ()
    targets = raw_check.get("targets")
    if isinstance(targets, list):
        return tuple(
            target["path"]
            for target in targets
            if isinstance(target, dict) and isinstance(target.get("path"), str)
        )
    path = raw_check.get("path")
    return (path,) if isinstance(path, str) else ()


def _content_check_target_entries(
    raw_check: object,
) -> tuple[dict[str, object], ...]:
    """Return the declared target mappings of a content/hash check."""
    if not isinstance(raw_check, dict):
        return ()
    targets = raw_check.get("targets")
    if isinstance(targets, list):
        return tuple(target for target in targets if isinstance(target, dict))
    return (raw_check,)
