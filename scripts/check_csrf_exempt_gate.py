#!/usr/bin/env python3
"""
Hard-fail AST lint gate requiring csrf_exempt + an approved verification helper.

Scans every workspace package root from the one roster in
``scripts/gate_registry.json`` and every ``quickscale_modules/*/src/`` tree for
function and class definitions that apply ``csrf_exempt`` (directly, via
``@method_decorator(csrf_exempt, ...)``, or via the blog's
``@_typed_csrf_exempt`` wrapper) and verifies the same callable calls at least
one approved verification helper.  A class-level exemption is rejected
outright: a dispatch-level exemption covers every HTTP verb, including
handlers added later, so no sibling handler can prove the whole request path
re-enforces CSRF.  A per-handler
``method_decorator(csrf_exempt, name='<handler>')`` remains the supported
shape and must call the helper from that handler.

One callsite is recorded as a named exemption: the UI kit's browser CSP-report
endpoint cannot receive a CSRF token, and the gate must still know that it is
exempt rather than silently skipping the package root.

Approved verification helpers:
  - ``_enforce_csrf`` — explicit CSRF re-enforcement.

The blog module's session-or-token helper ``authenticate_blog_api_request``
was retired with the blog module's DRF conversion (Module Conventions rule 9),
so it is no longer approved: a scope calling it fails this gate.

The Stripe and notifications webhooks are DRF ``APIView``s (Module
Conventions rule 26); DRF does not CSRF-check them, so they carry no helper
here.

Any ``csrf_exempt``-annotated scope that lacks a call to one of these helpers
**fails CI** (exit 1).

Exit codes:
    0 — no violations found
    1 — one or more violations detected (hard-fail)
    2 — a configuration or filesystem error
"""

from __future__ import annotations

import ast
import os
import sys
from pathlib import Path

import workspace_packages as _workspace_packages

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

REPO_ROOT_ENV: str = "REPO_ROOT"
_DEFAULT_REPO_ROOT: Path = Path(os.environ.get(REPO_ROOT_ENV, os.getcwd())).resolve()

MODULES_DIR_RELATIVE: Path = Path("quickscale_modules")

# Decorator names that indicate csrf_exempt is applied to the decorated node.
# This covers both Django's ``csrf_exempt`` and the historical blog
# ``_typed_csrf_exempt`` wrapper, kept recognized so a reappearance of the
# wrapper is caught by this gate rather than silently skipped.
CSRF_EXEMPT_DECORATOR_NAMES: frozenset[str] = frozenset(
    {
        "csrf_exempt",
        "_typed_csrf_exempt",
    }
)

# Name of the ``method_decorator`` helper that can carry ``csrf_exempt`` as
# an argument (e.g. ``@method_decorator(csrf_exempt, name='dispatch')``).
METHOD_DECORATOR_NAME: str = "method_decorator"

# Approved verification helper names.
# A csrf_exempt-annotated scope must contain at least one call to one of these
# functions (direct call, not method call on an object).  These are the known
# patterns for re-enforcing CSRF or verifying a cryptographic signature.
APPROVED_VERIFICATION_HELPERS: frozenset[str] = frozenset(
    {
        "_enforce_csrf",
    }
)

# Module names that are exempt from the lint gate.
# Currently none — all modules are scanned.
EXEMPT_MODULES: frozenset[str] = frozenset()

# Exact ``(repository-relative file, function)`` callsites that are exempt from
# the pairing rule, each with the reason it is safe.  A package root may only
# skip a callsite through an entry here; there is no package-level skip.
EXEMPT_SCOPES: dict[tuple[str, str], str] = {
    (
        "quickscale_ui/src/quickscale_ui/reporting.py",
        "csp_report",
    ): (
        "browser CSP reports cannot carry a CSRF token; the view bounds the "
        "body, requires the report content type and throttles per client"
    ),
}


# ---------------------------------------------------------------------------
# Helper predicates
# ---------------------------------------------------------------------------


def _is_csrf_exempt_decorator(decorator: ast.expr) -> bool:
    """
    Return ``True`` if *decorator* applies ``csrf_exempt``.

    Handles:
      - ``@csrf_exempt``                         (ast.Name)
      - ``@_typed_csrf_exempt``                  (ast.Name)
      - ``@method_decorator(csrf_exempt, ...)``   (ast.Call)
    """
    if isinstance(decorator, ast.Name) and decorator.id in CSRF_EXEMPT_DECORATOR_NAMES:
        return True

    if (
        isinstance(decorator, ast.Call)
        and isinstance(decorator.func, ast.Name)
        and decorator.func.id == METHOD_DECORATOR_NAME
    ):
        # Check positional args: ``@method_decorator(csrf_exempt, ...)``
        for arg in decorator.args:
            if isinstance(arg, ast.Name) and arg.id == "csrf_exempt":
                return True
        # Check keyword values: ``@method_decorator(csrf_exempt=...)``
        # (unusual but handled for completeness)
        for kw in decorator.keywords:
            if isinstance(kw.value, ast.Name) and kw.value.id == "csrf_exempt":
                return True

    return False


def _body_contains_helper_call(body: list[ast.stmt]) -> bool:
    """
    Return ``True`` if *body* contains a direct call to an approved helper.

    Walks descendant AST nodes but **does not** descend into nested
    ``FunctionDef``, ``AsyncFunctionDef``, ``ClassDef``, or ``Lambda``
    bodies.  This prevents dead-code or deeply nested helpers from
    satisfying the pairing requirement — only helpers reachable in the
    immediate request-path handler body count.
    """
    for stmt in body:
        if _node_walks_helper_call(stmt):
            return True
    return False


def _node_walks_helper_call(node: ast.AST) -> bool:
    """
    Recursively walk *node*'s descendants looking for an approved helper call.

    **Does not descend** into ``FunctionDef``, ``AsyncFunctionDef``,
    ``ClassDef``, or ``Lambda`` boundaries.  The guard is on *node* itself
    (not just its children) so that even the internals of a nested scope are
    never inspected — helpers buried in dead or deeply nested code can never
    satisfy the csrf_exempt pairing requirement.
    """
    # Do NOT cross scope boundaries
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
        return False

    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        if node.func.id in APPROVED_VERIFICATION_HELPERS:
            return True

    for child in ast.iter_child_nodes(node):
        if _node_walks_helper_call(child):
            return True

    return False


def _extract_method_decorator_name(decorator: ast.AST) -> str | None:
    """
    Extract the ``name=`` argument from a ``@method_decorator(...)`` call.

    Returns the method-name string if the decorator is a ``Call`` with a
    ``name`` keyword whose value is a string literal; returns ``None``
    otherwise (including when *decorator* is not a ``Call`` at all).
    """
    if not isinstance(decorator, ast.Call):
        return None
    for kw in decorator.keywords:
        if (
            kw.arg == "name"
            and isinstance(kw.value, ast.Constant)
            and isinstance(kw.value.value, str)
        ):
            return kw.value.value
    return None


# ---------------------------------------------------------------------------
# Control-flow predicates
# ---------------------------------------------------------------------------


def _literal_truthiness(node: ast.expr) -> bool | None:
    """
    Return the truthiness of *node* if it is a compile-time literal constant.

    Returns ``True`` for truthy constants, ``False`` for falsey constants,
    and ``None`` for non-constant expressions (the caller should treat as
    uncertain and conservatively scan both branches).

    Handles all Python literal types:

      * ``True`` (truthy), ``False`` (falsey)
      * non-zero ``int`` (truthy), ``0`` (falsey)
      * non-zero ``float`` (truthy), ``0.0``/``-0.0`` (falsey)
      * non-zero ``complex`` (truthy), ``0j`` (falsey)
      * ``None`` (falsey)
      * ``...`` / ``Ellipsis`` (truthy)
      * non-empty ``str`` (truthy), ``""`` (falsey)
      * non-empty ``bytes`` (truthy), ``b""`` (falsey)
      * literal ``tuple``/``list``/``dict``/``set`` — empty containers (``()`` / ``[]`` / ``{}``)
        are falsey; any non-empty literal container is truthy regardless of
        element values, since ``bool`` on a container depends only on length.
      * containers with unpack elements (``[*x]``, ``(*x,)``, ``{*x}``,
        ``{**x}``) — pure unpack-only containers have runtime-dependent length
        and are treated as uncertain (``None``); mixed fixed+unpack containers
        (``[1, *x]``, ``(1, *x)``, ``{1, *x}``, ``{"k": 1, **x}``) are
        guaranteed nonempty and return ``True``.

    Also folds parsed-source signed numeric literals:

      * ``-1``, ``+1`` (truthy), ``-0``, ``+0`` (falsey)
      * ``-1.5`` (truthy), ``-0.0``, ``+0.0`` (falsey)
      * ``-1j`` (truthy), ``-0j``, ``+0j`` (falsey)

    Also folds unary ``not`` expressions where the operand truthiness is
    known:

      * ``not True`` (falsey), ``not False`` (truthy)
      * ``not 0`` (truthy), ``not 1`` (falsey)
      * ``not ""`` (truthy), ``not "x"`` (falsey)
      * (any literal for which ``_literal_truthiness`` returns a definite value)

    Also folds ``~`` (bitwise invert) over ``int`` and ``bool`` constant
    operands:

      * ``~0`` (truthy, ``~0 == -1``), ``~1`` (truthy, ``~1 == -2``)
      * ``~True`` (truthy, ``~True == -2``), ``~False`` (truthy, ``~False == -1``)
      * ``~-1`` is **not** folded (operand is a signed expression, not a bare
        constant — nested unary is conservatively treated as uncertain)

    Also folds ``+``/``-`` over ``bool`` constant operands (previously excluded):

      * ``+True`` (truthy), ``+False`` (falsey)
      * ``-True`` (truthy, ``-True == -1``), ``-False`` (falsey)
    """
    if isinstance(node, ast.UnaryOp):
        return _unary_truthiness(node)
    if isinstance(node, ast.Constant):
        return _constant_truthiness(node)
    return _container_truthiness(node)


def _unary_truthiness(node: ast.expr) -> bool | None:
    """Fold a unary operator over a constant operand when its truthiness is known."""
    # --- Unary operators ----------------------------------------------------
    if isinstance(node, ast.UnaryOp):
        # ``-1``, ``+0.0``, ``-1j`` etc. are parsed as
        # ``ast.UnaryOp(op=ast.USub()|ast.UAdd(), operand=ast.Constant(...))``.
        if isinstance(node.op, (ast.UAdd, ast.USub)):
            if isinstance(node.operand, ast.Constant):
                val = node.operand.value
                if isinstance(val, (int, float, complex, bool)):
                    if isinstance(node.op, ast.USub):
                        return -val != 0
                    return val != 0
            return None

        # ``not <literal>`` — invert truthiness when operand is defined
        if isinstance(node.op, ast.Not):
            operand_truth = _literal_truthiness(node.operand)
            if operand_truth is not None:
                return not operand_truth
            return None

        # ``~<int>`` / ``~<bool>`` — bitwise invert; compute on int/bool
        if isinstance(node.op, ast.Invert):
            if isinstance(node.operand, ast.Constant):
                val = node.operand.value
                if isinstance(val, (int, bool)):
                    return ~int(val) != 0
            return None

        # Any other unary op (nested unary, non-constant operand, …)
        return None

    return None


def _constant_truthiness(node: ast.expr) -> bool | None:
    """Return the truthiness of a literal constant, or ``None`` when not foldable."""
    # --- ``ast.Constant`` values --------------------------------------------
    if isinstance(node, ast.Constant):
        val = node.value

        # ``bool`` is a subclass of ``int`` in Python — check first
        if isinstance(val, bool):
            return val

        if isinstance(val, (int, float)):
            return val != 0

        if isinstance(val, complex):
            return val != 0j

        if val is None:
            return False

        if val is Ellipsis:
            return True

        if isinstance(val, str):
            return val != ""

        if isinstance(val, bytes):
            return val != b""

    return None


def _container_truthiness(node: ast.expr) -> bool | None:
    """Return the truthiness of a literal container, or ``None`` when uncertain."""
    # --- Literal containers: truthiness depends only on length -------------
    # ``ast.Tuple`` and ``ast.List`` are used for literal ``()``, ``(1,)``,
    # ``[]``, ``[1]`` etc. in the AST — they are not ``ast.Constant`` nodes.
    # ``bool(literal_container)`` is equivalent to ``len(container) > 0``
    # regardless of the elements' types, so we do not need to recursively
    # verify that every element is itself a literal.
    #
    # However, containers with starred/unpack elements (``[*x]``, ``(*x,)``,
    # ``{*x}``, ``{**x}``) have runtime-dependent length — the unpacked
    # iterable could be empty, making the container empty.  Treat such
    # containers as uncertain (``None``) so ``not`` folding stays
    # conservative (unpacked-container review).
    if isinstance(node, (ast.Tuple, ast.List)):
        # ``ast.Starred`` elements indicate unpacking (``*args``).
        # Pure unpack-only containers (``[*x]``, ``(*x,)``) have
        # runtime-dependent length; mixed fixed+unpack (``[1, *x]``)
        # are guaranteed nonempty.
        if node.elts and all(isinstance(elt, ast.Starred) for elt in node.elts):
            return None
        return bool(node.elts)

    if isinstance(node, ast.Dict):
        # ``None`` keys indicate ``**dict`` unpack syntax (e.g. ``{**x}``).
        # Pure unpack-only dicts have runtime-dependent length; mixed
        # fixed+unpack (``{"k": 1, **x}``) are guaranteed nonempty.
        if node.keys and all(key is None for key in node.keys):
            return None
        return bool(node.keys)

    # ``ast.Set`` — no empty-set literal syntax in Python, so ``ast.Set``
    # always has at least one element at the AST level. The container-length
    # rule still applies: ``bool({1})`` is ``True``.
    if isinstance(node, ast.Set):
        # Starred elements in set displays indicate unpacking (``{*x}``).
        # Pure unpack-only sets have runtime-dependent length; mixed
        # fixed+unpack (``{1, *x}``) are guaranteed nonempty.
        if node.elts and all(isinstance(elt, ast.Starred) for elt in node.elts):
            return None
        return bool(node.elts)

    return None


def _body_always_exits(body: list[ast.stmt]) -> bool:
    """
    Return ``True`` if *body* always exits on every control-flow path.

    Scans forward through *body* — an unconditional ``return``/``raise`` at
    any position makes subsequent sibling statements unreachable, so the
    body always exits regardless of dead trailing code.  An ``if``/``elif``
    chain where every reachable branch always exits also makes the body
    terminal.
    """
    if not body:
        return False

    for stmt in body:
        if isinstance(stmt, (ast.Return, ast.Raise)):
            return True
        if isinstance(stmt, ast.If):
            truth = _literal_truthiness(stmt.test)
            if truth is True:
                if _body_always_exits(stmt.body):
                    return True
                # if-body doesn't exit — execution falls through
                continue
            if truth is False:
                if stmt.orelse and _body_always_exits(stmt.orelse):
                    return True
                continue
            # Non-constant condition: both branches must exit
            if _body_always_exits(stmt.body) and stmt.orelse and _body_always_exits(stmt.orelse):
                return True
            continue
        # Any other reachable statement — execution continues

    return False


def _has_reachable_helper_in_body(body: list[ast.stmt]) -> bool:
    """
    Return ``True`` if *body* contains a reachable call to an approved helper.

    Conservative control-flow analysis that skips clearly unreachable code:

    * After an unconditional ``return`` or ``raise`` at the current nesting
      level, subsequent sibling statements are treated as unreachable.
    * The body of ``if False:`` / ``if 0:`` (constant-false condition) is
      treated as unreachable; the ``else`` / ``elif`` branch is still checked.
    * The body of ``if True:`` / ``if 1:`` (constant-true condition) is
      treated as reachable; the ``else`` branch is skipped.
    * When a constant-condition ``if`` body (or its ``else``/``elif`` chain)
      always exits (ends with ``return``/``raise`` on every path), the
      terminal exit propagates — subsequent sibling statements are treated
      as unreachable.
    * Non-constant ``if`` conditions have both branches scanned as reachable
      (fails open for uncertainty); when both branches always exit, the
      terminal exit also propagates.
    * ``try`` / ``with`` / ``for`` / ``while`` compound statements are
      scanned at the surface level via ``_node_walks_helper_call``.

    Does **not** descend into nested ``FunctionDef``, ``AsyncFunctionDef``,
    ``ClassDef``, or ``Lambda`` boundaries — that is delegated to
    ``_node_walks_helper_call``.
    """
    for stmt in body:
        # --- ``if`` statements: special reachability handling ---------------
        if isinstance(stmt, ast.If):
            truth = _literal_truthiness(stmt.test)
            if truth is False:
                # Body is unreachable; check orelse (elif/else) only
                if stmt.orelse and _has_reachable_helper_in_body(stmt.orelse):
                    return True
                # If the else/elif chain always exits, subsequent code is
                # unreachable — propagate the terminal exit.
                if stmt.orelse and _body_always_exits(stmt.orelse):
                    return False
            elif truth is True:
                # Body is definitely reachable; else branch is unreachable
                if _has_reachable_helper_in_body(stmt.body):
                    return True
                # If the body always exits, subsequent code is unreachable.
                if _body_always_exits(stmt.body):
                    return False
            else:
                # Non-constant condition: scan both branches conservatively
                if _has_reachable_helper_in_body(stmt.body):
                    return True
                if stmt.orelse and _has_reachable_helper_in_body(stmt.orelse):
                    return True
                # If both branches always exit, subsequent code is unreachable.
                body_exits = _body_always_exits(stmt.body)
                orelse_exits = stmt.orelse and _body_always_exits(stmt.orelse)
                if body_exits and orelse_exits:
                    return False
            continue

        # --- Other statement types -----------------------------------------
        if _node_walks_helper_call(stmt):
            return True

        # Unconditional exit — subsequent siblings are unreachable
        if isinstance(stmt, (ast.Return, ast.Raise)):
            return False

    return False


# ---------------------------------------------------------------------------
# AST visitor
# ---------------------------------------------------------------------------


class _CsrfExemptVisitor(ast.NodeVisitor):
    """Collect ``csrf_exempt`` scopes that lack an approved verification call."""

    def __init__(self, exempt_names: frozenset[str] = frozenset()) -> None:
        super().__init__()
        # List of (lineno, description) for each uncovered csrf_exempt scope
        self.violations: list[tuple[int, str]] = []
        self.exempt_names = exempt_names

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """Check standalone function definitions."""
        if node.name not in self.exempt_names:
            self._check_csrf_exempt_scope(node, node.decorator_list, node.body)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        """Check async function definitions."""
        if node.name not in self.exempt_names:
            self._check_csrf_exempt_scope(node, node.decorator_list, node.body)
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """
        Reject class-level ``csrf_exempt`` and check per-handler exemptions.

        A dispatch-level exemption covers every HTTP verb, including handlers
        added later, so no single sibling handler can prove the request path
        re-enforces CSRF.  The gate therefore rejects a bare ``@csrf_exempt``
        on a class and any ``method_decorator(csrf_exempt, ...)`` that names
        ``dispatch`` or names no method at all.

        A per-handler ``method_decorator(csrf_exempt, name='post')`` is the
        supported shape: only the named handler is exempt, so only that
        handler must call an approved helper.  Other handlers are not checked
        because the exemption does not apply to them.
        """
        class_level = False
        named_scopes: list[str] = []
        for decorator in node.decorator_list:
            if not _is_csrf_exempt_decorator(decorator):
                continue
            if isinstance(decorator, ast.Name):
                class_level = True
                continue
            name_val = _extract_method_decorator_name(decorator)
            if name_val is None or name_val == "dispatch":
                class_level = True
            else:
                named_scopes.append(name_val)

        if not class_level and not named_scopes:
            self.generic_visit(node)
            return

        if class_level:
            self.violations.append(
                (
                    node.lineno,
                    f"class {node.name} applies csrf_exempt at dispatch level; "
                    f"apply it to the individual handler instead",
                )
            )
        else:
            methods = {
                item.name: item
                for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            helpers_display = "/".join(sorted(APPROVED_VERIFICATION_HELPERS))
            for scope in named_scopes:
                method = methods.get(scope)
                if method is None or not _has_reachable_helper_in_body(method.body):
                    self.violations.append(
                        (
                            node.lineno,
                            f"class {node.name} applies csrf_exempt to {scope} without "
                            f"calling an approved verification helper ({helpers_display})",
                        )
                    )

        self.generic_visit(node)

    def _check_csrf_exempt_scope(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        decorator_list: list[ast.expr],
        body: list[ast.stmt],
    ) -> None:
        if not any(_is_csrf_exempt_decorator(d) for d in decorator_list):
            return

        if not _has_reachable_helper_in_body(body):
            helpers_display = "/".join(sorted(APPROVED_VERIFICATION_HELPERS))
            self.violations.append(
                (
                    node.lineno,
                    f"function {node.name} applies csrf_exempt without calling an "
                    f"approved verification helper ({helpers_display})",
                )
            )


# ---------------------------------------------------------------------------
# Scanning
# ---------------------------------------------------------------------------


def _check_module_source(
    source_dir: Path,
    repo_root: Path,
) -> dict[Path, list[tuple[int, str]]]:
    """
    Scan *source_dir* for unprotected ``csrf_exempt`` callsites.

    Returns a mapping from file path to list of ``(lineno, description)``
    tuples for every uncovered call found.  A function named by an exact
    ``EXEMPT_SCOPES`` entry for the file is skipped.
    """
    results: dict[Path, list[tuple[int, str]]] = {}
    for py_file in sorted(source_dir.rglob("*.py")):
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
        except SyntaxError:
            # Skip files with syntax errors (unlikely in a healthy repo)
            continue
        relative = py_file.relative_to(repo_root).as_posix()
        exempt_names = frozenset(name for (path, name) in EXEMPT_SCOPES if path == relative)
        visitor = _CsrfExemptVisitor(exempt_names)
        visitor.visit(tree)
        if visitor.violations:
            results[py_file] = visitor.violations
    return results


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    """Run the csrf_exempt gate; exit 0 on clean, 1 on violations, 2 on error."""
    if argv is None:
        argv = sys.argv[1:]

    repo_root = _DEFAULT_REPO_ROOT
    if argv:
        repo_root = Path(argv[0]).resolve()

    modules_root = (repo_root / MODULES_DIR_RELATIVE).resolve()

    if not modules_root.is_dir():
        print(f"ERROR: Modules directory not found: {modules_root}", file=sys.stderr)
        return 2

    all_violations: list[tuple[str, Path, int, str]] = []

    # ---- Workspace package roots from the one roster -----------------------
    scan_roots: list[tuple[str, Path]] = []
    for root in _workspace_packages.gate_roots("csrf"):
        src_dir = repo_root / root
        if src_dir.is_dir():
            scan_roots.append((root.split("/", 1)[0], src_dir))

    # ---- quickscale_modules/*/src/ ----------------------------------------
    for mod_dir in sorted(modules_root.iterdir()):
        if not mod_dir.is_dir() or mod_dir.name in EXEMPT_MODULES:
            continue
        src_dir = mod_dir / "src"
        if src_dir.is_dir():
            scan_roots.append((mod_dir.name, src_dir))

    for label, src_dir in scan_roots:
        violations_by_file = _check_module_source(src_dir, repo_root)

        if not violations_by_file:
            continue

        header_printed = False
        for py_file, violations in sorted(violations_by_file.items()):
            rel_path = py_file.relative_to(src_dir)
            for lineno, description in violations:
                if not header_printed:
                    print(f"[{label}] Unprotected csrf_exempt usage:")
                    header_printed = True
                print(f"  {rel_path}:{lineno}  {description}")
                all_violations.append((label, rel_path, lineno, description))

    total = len(all_violations)
    if total == 0:
        print(
            "No unprotected csrf_exempt usage found — "
            "all csrf_exempt-annotated scopes pair with an approved "
            "verification helper."
        )
    else:
        helpers_display = ", ".join(sorted(APPROVED_VERIFICATION_HELPERS))
        print(
            f"\n❌ {total} unprotected csrf_exempt usage(s) found "
            f"(hard-fail after the CSRF-exempt gate).\n"
            f"Every csrf_exempt callsite must call one of:\n"
            f"    {helpers_display}\n"
        )

    # Hard-fail: exit 1 when violations exist, 0 on clean
    return 1 if total > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
