"""
Focused regression tests for the CSRF-exempt AST gate.

These tests validate that the tightened AST gate correctly:

* **rejects** false positives (helper calls nested in dead code, helper
  calls in unrelated sibling methods),
* **accepts** all current real-world call-sites (billing, notifications,
  blog),
* **rejects** missing helper calls.

Most tests exercise the module's internal helpers or the full
``_CsrfExemptVisitor`` with synthetic AST trees constructed from source
strings; the file-backed CLI controls in the second half add temporary
module trees for ``main()`` output and recorded-exemption behavior.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from scripts import check_csrf_exempt_gate as gate
from scripts.check_csrf_exempt_gate import (
    _body_always_exits,
    _body_contains_helper_call,
    _CsrfExemptVisitor,
    _extract_method_decorator_name,
    _is_csrf_exempt_decorator,
    _literal_truthiness,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _parse_body(source: str) -> list[ast.stmt]:
    """Parse *source* into a function body (list of statements)."""
    tree = ast.parse(source)
    assert isinstance(tree, ast.Module)
    assert len(tree.body) == 1
    func = tree.body[0]
    assert isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef))
    return func.body


def _iter_decorators(source: str) -> list[ast.expr]:
    """Return the decorator list from a function or class definition."""
    tree = ast.parse(source)
    assert isinstance(tree, ast.Module)
    assert len(tree.body) == 1
    node = tree.body[0]
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return node.decorator_list
    raise TypeError(f"unexpected node type: {type(node).__name__}")


def _get_violation_count(source: str) -> int:
    """Parse *source* as a module and return the violation count."""
    tree = ast.parse(source)
    visitor = _CsrfExemptVisitor()
    visitor.visit(tree)
    return len(visitor.violations)


# ---------------------------------------------------------------------------
# _node_walks_helper_call  —  surface-only traversal
# ---------------------------------------------------------------------------


class TestNodeWalksHelperCall:
    """``_node_walks_helper_call`` skips nested scope boundaries."""

    def test_direct_call_found(self) -> None:
        """A direct helper call at the surface is found."""
        body = _parse_body("def f():\n    _enforce_csrf(request)\n    return\n")
        assert _body_contains_helper_call(body)

    def test_call_in_if_branch_found(self) -> None:
        """A helper call inside an ``if`` (same scope) is found."""
        body = _parse_body("def f():\n    if True:\n        _enforce_csrf(request)\n    return\n")
        assert _body_contains_helper_call(body)

    def test_call_in_try_found(self) -> None:
        """A helper call inside a ``try`` (same scope) is found."""
        body = _parse_body(
            "def f():\n"
            "    try:\n"
            "        _enforce_csrf(request)\n"
            "    except Exception:\n"
            "        pass\n"
            "    return\n"
        )
        assert _body_contains_helper_call(body)

    def test_call_in_with_found(self) -> None:
        """A helper call inside a ``with`` block (same scope) is found."""
        body = _parse_body(
            "def f():\n    with mock():\n        _enforce_csrf(request)\n    return\n"
        )
        assert _body_contains_helper_call(body)

    def test_nested_function_def_skipped(self) -> None:
        """A helper call inside a nested ``def`` is NOT found."""
        body = _parse_body(
            "def f():\n    def inner():\n        _enforce_csrf(request)\n    return\n"
        )
        assert not _body_contains_helper_call(body)

    def test_nested_async_function_def_skipped(self) -> None:
        """A helper call inside a nested ``async def`` is NOT found."""
        body = _parse_body(
            "def f():\n    async def inner():\n        _enforce_csrf(request)\n    return\n"
        )
        assert not _body_contains_helper_call(body)

    def test_nested_class_def_skipped(self) -> None:
        """A helper call inside a nested class is NOT found."""
        body = _parse_body(
            "def f():\n    class Inner:\n        _enforce_csrf(request)\n    return\n"
        )
        assert not _body_contains_helper_call(body)

    def test_lambda_skipped(self) -> None:
        """A helper call inside a ``lambda`` is NOT found."""
        body = _parse_body("def f():\n    cb = lambda req: _enforce_csrf(req)\n    return\n")
        assert not _body_contains_helper_call(body)

    def test_deeply_nested_function_def_skipped(self) -> None:
        """A helper two levels deep is NOT found."""
        body = _parse_body(
            "def f():\n"
            "    def outer():\n"
            "        def inner():\n"
            "            _enforce_csrf(request)\n"
            "        return\n"
            "    return\n"
        )
        assert not _body_contains_helper_call(body)

    def test_multiple_nested_function_defs_skipped(self) -> None:
        """Helpers in multiple nested functions are all skipped."""
        body = _parse_body(
            "def f():\n"
            "    def a():\n"
            "        _enforce_csrf(request)\n"
            "    def b():\n"
            "        _enforce_csrf(request)\n"
            "    return\n"
        )
        assert not _body_contains_helper_call(body)

    def test_mixed_surface_and_nested(self) -> None:
        """A surface helper is still found even when nested helpers exist."""
        body = _parse_body(
            "def f():\n"
            "    _enforce_csrf(request)\n"
            "    if True:\n"
            "        def inner():\n"
            "            pass\n"
            "    return\n"
        )
        assert _body_contains_helper_call(body)


# ---------------------------------------------------------------------------
# _body_always_exits  —  terminal-exit detection
# ---------------------------------------------------------------------------


class TestBodyAlwaysExits:
    """``_body_always_exits`` detects terminal exits even with dead trailing code."""

    def _body(self, source: str) -> list[ast.stmt]:
        return _parse_body(source)

    def test_empty_body(self) -> None:
        assert not _body_always_exits([])

    def test_single_return_exits(self) -> None:
        """A single ``return`` exits."""
        assert _body_always_exits(self._body("def f():\n    return\n"))

    def test_single_raise_exits(self) -> None:
        """A single ``raise`` exits."""
        assert _body_always_exits(self._body("def f():\n    raise NotImplementedError()\n"))

    def test_return_with_dead_trailing_stmt_exits(self) -> None:
        """``return`` followed by a dead statement still exits."""
        assert _body_always_exits(self._body("def f():\n    return\n    x = 1\n"))

    def test_raise_with_dead_trailing_stmt_exits(self) -> None:
        """``raise`` followed by a dead statement still exits."""
        assert _body_always_exits(
            self._body("def f():\n    raise NotImplementedError()\n    x = 1\n")
        )

    def test_if_true_return_with_dead_trailing_stmt_exits(self) -> None:
        """``if True: return`` followed by a dead statement exits."""
        assert _body_always_exits(self._body("def f():\n    if True:\n        return\n    x = 1\n"))

    def test_if_true_branch_with_dead_trailing_stmt_exits(self) -> None:
        """``if True: [return, dead_stmt]`` — dead trailing inside if-body."""
        assert _body_always_exits(
            self._body("def f():\n    if True:\n        return\n        x = 1\n")
        )

    def test_non_exiting_body_returns_false(self) -> None:
        """A body with just ``pass`` does not exit."""
        assert not _body_always_exits(self._body("def f():\n    pass\n"))

    def test_if_true_pass_does_not_exit(self) -> None:
        """``if True: pass`` does not exit — execution falls through."""
        assert not _body_always_exits(self._body("def f():\n    if True:\n        pass\n"))

    def test_if_false_else_return_exits(self) -> None:
        """``if False: pass; else: return`` exits via else."""
        assert _body_always_exits(
            self._body("def f():\n    if False:\n        pass\n    else:\n        return\n")
        )

    def test_both_branches_return_exits(self) -> None:
        """``if x: return; else: return`` exits."""
        assert _body_always_exits(
            self._body(
                "def f():\n    if some_condition:\n        return\n    else:\n        return\n"
            )
        )

    def test_assignment_then_return_exits(self) -> None:
        """``x = 1; return`` exits — all paths reach the return."""
        assert _body_always_exits(self._body("def f():\n    x = 1\n    return\n"))

    def test_return_dead_if_exits(self) -> None:
        """``return; if True: pass`` — if is dead, body exits via return."""
        assert _body_always_exits(self._body("def f():\n    return\n    if True:\n        pass\n"))


# ---------------------------------------------------------------------------
# _literal_truthiness  —  direct literal-truthiness tests (literal-folding review)
# ---------------------------------------------------------------------------


class TestLiteralTruthiness:
    """``_literal_truthiness`` handles all Python literal types."""

    @staticmethod
    def _truth(source: str) -> bool | None:
        tree = ast.parse(source, mode="eval")
        assert isinstance(tree, ast.Expression)
        return _literal_truthiness(tree.body)

    # --- ast.Constant types ------------------------------------------------

    def test_true(self) -> None:
        assert self._truth("True") is True

    def test_false(self) -> None:
        assert self._truth("False") is False

    def test_int_nonzero(self) -> None:
        assert self._truth("42") is True

    def test_int_zero(self) -> None:
        assert self._truth("0") is False

    def test_float_nonzero(self) -> None:
        assert self._truth("1.5") is True

    def test_float_zero(self) -> None:
        assert self._truth("0.0") is False

    def test_float_neg_zero(self) -> None:
        # ``-0.0`` in source code parses as ``UnaryOp(USub, Constant(0.0))``,
        # but the float value ``-0.0`` can appear directly in an ``ast.Constant``
        # node (e.g. from generated/transformed ASTs).  Test both forms.
        assert _literal_truthiness(ast.Constant(value=-0.0)) is False
        assert self._truth("0.0") is False  # positive zero also falsey

    def test_complex_nonzero(self) -> None:
        assert self._truth("1j") is True

    def test_complex_zero(self) -> None:
        assert self._truth("0j") is False

    def test_none(self) -> None:
        assert self._truth("None") is False

    def test_ellipsis(self) -> None:
        assert self._truth("...") is True

    def test_nonempty_str(self) -> None:
        assert self._truth('"x"') is True

    def test_empty_str(self) -> None:
        assert self._truth('""') is False

    def test_nonempty_bytes(self) -> None:
        assert self._truth('b"x"') is True

    def test_empty_bytes(self) -> None:
        assert self._truth('b""') is False

    # --- Literal containers ------------------------------------------------

    def test_empty_tuple(self) -> None:
        assert self._truth("()") is False

    def test_nonempty_tuple(self) -> None:
        assert self._truth("(1,)") is True

    def test_empty_list(self) -> None:
        assert self._truth("[]") is False

    def test_nonempty_list(self) -> None:
        assert self._truth("[1]") is True

    def test_empty_dict(self) -> None:
        assert self._truth("{}") is False

    def test_nonempty_dict(self) -> None:
        assert self._truth('{"k": "v"}') is True

    def test_nonempty_set(self) -> None:
        assert self._truth("{1}") is True

    # --- Unpacked containers (unpacked-container review) ----------------------

    def test_starred_list_is_uncertain(self) -> None:
        """``[*x]`` — starred unpack makes runtime length uncertain."""
        assert self._truth("[*x]") is None

    def test_starred_tuple_is_uncertain(self) -> None:
        """``(*x,)`` — starred unpack makes runtime length uncertain."""
        assert self._truth("(*x,)") is None

    def test_starred_set_is_uncertain(self) -> None:
        """``{*x}`` — starred unpack makes runtime length uncertain."""
        assert self._truth("{*x}") is None

    def test_starred_dict_is_uncertain(self) -> None:
        """``{**x}`` — dict unpack makes runtime length uncertain."""
        assert self._truth("{**x}") is None

    # --- Mixed fixed+unpack containers (unpacked-container review) ------------

    def test_mixed_list_guaranteed_truthy(self) -> None:
        """``[1, *x]`` — mixed fixed+unpack is guaranteed nonempty."""
        assert self._truth("[1, *x]") is True

    def test_mixed_tuple_guaranteed_truthy(self) -> None:
        """``(1, *x)`` — mixed fixed+unpack is guaranteed nonempty."""
        assert self._truth("(1, *x)") is True

    def test_mixed_set_guaranteed_truthy(self) -> None:
        """``{1, *x}`` — mixed fixed+unpack is guaranteed nonempty."""
        assert self._truth("{1, *x}") is True

    def test_mixed_dict_guaranteed_truthy(self) -> None:
        r"""``{\"k\": 1, **x}`` — mixed fixed+unpack is guaranteed nonempty."""
        assert self._truth('{"k": 1, **x}') is True

    # --- Signed numeric literals (``ast.UnaryOp`` with ``UAdd``/``USub``) --

    def test_neg_int_nonzero(self) -> None:
        """``-1`` is truthy."""
        assert self._truth("-1") is True

    def test_pos_int_nonzero(self) -> None:
        """``+1`` is truthy."""
        assert self._truth("+1") is True

    def test_neg_int_zero(self) -> None:
        """``-0`` is falsey (``-0 == 0``)."""
        assert self._truth("-0") is False

    def test_pos_int_zero(self) -> None:
        """``+0`` is falsey."""
        assert self._truth("+0") is False

    def test_neg_float_nonzero(self) -> None:
        """``-1.5`` is truthy."""
        assert self._truth("-1.5") is True

    def test_neg_float_zero(self) -> None:
        """``-0.0`` is falsey."""
        assert self._truth("-0.0") is False

    def test_pos_float_zero(self) -> None:
        """``+0.0`` is falsey."""
        assert self._truth("+0.0") is False

    def test_neg_complex_nonzero(self) -> None:
        """``-1j`` is truthy."""
        assert self._truth("-1j") is True

    def test_neg_complex_zero(self) -> None:
        """``-0j`` is falsey."""
        assert self._truth("-0j") is False

    def test_unary_not_returns_none(self) -> None:
        """``not x`` is not folded."""
        assert self._truth("not x") is None

    def test_unary_invert_returns_none(self) -> None:
        """``~x`` is not folded."""
        assert self._truth("~x") is None

    def test_unary_uadd_bool_folded(self) -> None:
        """``+True`` is truthy (``+True == True``)."""
        assert self._truth("+True") is True

    def test_unary_usub_bool_truthy(self) -> None:
        """``-True`` is truthy (``-True == -1``)."""
        assert self._truth("-True") is True

    def test_unary_nested_returns_none(self) -> None:
        """``--1`` (nested unary) is not folded — operand is not Constant."""
        assert self._truth("--1") is None

    # --- ``ast.Not`` literal folding (signed-literal review) ---------------------

    def test_not_true(self) -> None:
        """``not True`` is falsey."""
        assert self._truth("not True") is False

    def test_not_false(self) -> None:
        """``not False`` is truthy."""
        assert self._truth("not False") is True

    def test_not_int_nonzero(self) -> None:
        """``not 1`` is falsey."""
        assert self._truth("not 1") is False

    def test_not_int_zero(self) -> None:
        """``not 0`` is truthy."""
        assert self._truth("not 0") is True

    def test_not_float_nonzero(self) -> None:
        """``not 1.5`` is falsey."""
        assert self._truth("not 1.5") is False

    def test_not_float_zero(self) -> None:
        """``not 0.0`` is truthy."""
        assert self._truth("not 0.0") is True

    def test_not_complex_nonzero(self) -> None:
        """``not 1j`` is falsey."""
        assert self._truth("not 1j") is False

    def test_not_complex_zero(self) -> None:
        """``not 0j`` is truthy."""
        assert self._truth("not 0j") is True

    def test_not_none(self) -> None:
        """``not None`` is truthy."""
        assert self._truth("not None") is True

    def test_not_ellipsis(self) -> None:
        """``not ...`` is falsey."""
        assert self._truth("not ...") is False

    def test_not_nonempty_str(self) -> None:
        r"""``not "x"`` is falsey."""
        assert self._truth('not "x"') is False

    def test_not_empty_str(self) -> None:
        r"""``not ""`` is truthy."""
        assert self._truth('not ""') is True

    def test_not_nonempty_bytes(self) -> None:
        r"""``not b"x"`` is falsey."""
        assert self._truth('not b"x"') is False

    def test_not_empty_bytes(self) -> None:
        r"""``not b""`` is truthy."""
        assert self._truth('not b""') is True

    def test_not_empty_tuple(self) -> None:
        """``not ()`` is truthy."""
        assert self._truth("not ()") is True

    def test_not_nonempty_tuple(self) -> None:
        """``not (1,)`` is falsey."""
        assert self._truth("not (1,)") is False

    def test_not_empty_list(self) -> None:
        """``not []`` is truthy."""
        assert self._truth("not []") is True

    def test_not_nonempty_list(self) -> None:
        """``not [1]`` is falsey."""
        assert self._truth("not [1]") is False

    def test_not_empty_dict(self) -> None:
        """``not {}`` is truthy."""
        assert self._truth("not {}") is True

    def test_not_nonempty_dict(self) -> None:
        r"""``not {"k": "v"}`` is falsey."""
        assert self._truth('not {"k": "v"}') is False

    def test_not_nonempty_set(self) -> None:
        """``not {1}`` is falsey."""
        assert self._truth("not {1}") is False

    def test_not_nonconstant(self) -> None:
        """``not x`` (non-constant) is not folded."""
        assert self._truth("not x") is None

    # --- ``ast.Not`` on unpacked containers (unpacked-container review) ------

    def test_not_starred_list_is_uncertain(self) -> None:
        """``not [*x]`` — starred unpack makes operand uncertain."""
        assert self._truth("not [*x]") is None

    def test_not_starred_tuple_is_uncertain(self) -> None:
        """``not (*x,)`` — starred unpack makes operand uncertain."""
        assert self._truth("not (*x,)") is None

    def test_not_starred_set_is_uncertain(self) -> None:
        """``not {*x}`` — starred unpack makes operand uncertain."""
        assert self._truth("not {*x}") is None

    def test_not_starred_dict_is_uncertain(self) -> None:
        """``not {**x}`` — dict unpack makes operand uncertain."""
        assert self._truth("not {**x}") is None

    # --- ``not`` on mixed fixed+unpack containers (unpacked-container review)

    def test_not_mixed_list_guaranteed_falsey(self) -> None:
        """``not [1, *x]`` — mixed fixed+unpack is guaranteed truthy, not is falsey."""
        assert self._truth("not [1, *x]") is False

    def test_not_mixed_tuple_guaranteed_falsey(self) -> None:
        """``not (1, *x)`` — mixed fixed+unpack is guaranteed truthy, not is falsey."""
        assert self._truth("not (1, *x)") is False

    def test_not_mixed_set_guaranteed_falsey(self) -> None:
        """``not {1, *x}`` — mixed fixed+unpack is guaranteed truthy, not is falsey."""
        assert self._truth("not {1, *x}") is False

    def test_not_mixed_dict_guaranteed_falsey(self) -> None:
        r"""``not {\"k\": 1, **x}`` — mixed fixed+unpack is guaranteed truthy, not is falsey."""
        assert self._truth('not {"k": 1, **x}') is False

    # --- ``ast.Invert`` literal folding (signed-literal review) ------------------

    def test_invert_int_zero(self) -> None:
        """``~0`` is truthy (``~0 == -1``)."""
        assert self._truth("~0") is True

    def test_invert_int_nonzero(self) -> None:
        """``~1`` is truthy (``~1 == -2``)."""
        assert self._truth("~1") is True

    def test_invert_bool_true(self) -> None:
        """``~True`` is truthy (``~True == -2``)."""
        assert self._truth("~True") is True

    def test_invert_bool_false(self) -> None:
        """``~False`` is truthy (``~False == -1``)."""
        assert self._truth("~False") is True

    def test_invert_nonconstant(self) -> None:
        """``~x`` (non-constant) is not folded."""
        assert self._truth("~x") is None

    # --- ``UAdd``/``USub`` over ``bool`` (signed-literal review) -----------------

    def test_uadd_bool_true(self) -> None:
        """``+True`` is truthy."""
        assert self._truth("+True") is True

    def test_uadd_bool_false(self) -> None:
        """``+False`` is falsey."""
        assert self._truth("+False") is False

    def test_usub_bool_false(self) -> None:
        """``-False`` is falsey (``-False == 0``)."""
        assert self._truth("-False") is False

    # --- Non-constant expressions (should return None) ---------------------

    def test_name(self) -> None:
        assert self._truth("x") is None

    def test_call(self) -> None:
        assert self._truth("foo()") is None


# ---------------------------------------------------------------------------
# _is_csrf_exempt_decorator
# ---------------------------------------------------------------------------


class TestIsCsrfExemptDecorator:
    """Decorator recognition for ``csrf_exempt`` and ``_typed_csrf_exempt``."""

    def test_direct_csrf_exempt(self) -> None:
        """``@csrf_exempt`` is recognized."""
        decos = _iter_decorators("@csrf_exempt\ndef f():\n    pass\n")
        assert _is_csrf_exempt_decorator(decos[0])

    def test_direct_typed_csrf_exempt(self) -> None:
        """``@_typed_csrf_exempt`` is recognized."""
        decos = _iter_decorators("@_typed_csrf_exempt\ndef f():\n    pass\n")
        assert _is_csrf_exempt_decorator(decos[0])

    def test_method_decorator_with_csrf_exempt(self) -> None:
        """``@method_decorator(csrf_exempt, name='dispatch')`` is recognized."""
        decos = _iter_decorators(
            "@method_decorator(csrf_exempt, name='dispatch')\nclass Cls:\n    pass\n"
        )
        assert _is_csrf_exempt_decorator(decos[0])

    def test_other_decorator_not_recognized(self) -> None:
        """An unrelated decorator is not recognized."""
        decos = _iter_decorators("@login_required\ndef f():\n    pass\n")
        assert not _is_csrf_exempt_decorator(decos[0])

    def test_method_decorator_with_other_name_not_recognized(self) -> None:
        """``@method_decorator(login_required, name='dispatch')`` is not."""
        decos = _iter_decorators(
            "@method_decorator(login_required, name='dispatch')\nclass Cls:\n    pass\n"
        )
        assert not _is_csrf_exempt_decorator(decos[0])


# ---------------------------------------------------------------------------
# _extract_method_decorator_name
# ---------------------------------------------------------------------------


class TestExtractMethodDecoratorName:
    """Extract the ``name=`` value from ``@method_decorator`` calls."""

    def test_name_keyword_found(self) -> None:
        decos = _iter_decorators(
            "@method_decorator(csrf_exempt, name='dispatch')\nclass Cls:\n    pass\n"
        )
        name = _extract_method_decorator_name(decos[0])
        assert name == "dispatch"

    def test_double_quoted_name(self) -> None:
        decos = _iter_decorators(
            '@method_decorator(csrf_exempt, name="dispatch")\nclass Cls:\n    pass\n'
        )
        name = _extract_method_decorator_name(decos[0])
        assert name == "dispatch"

    def test_no_name_keyword(self) -> None:
        decos = _iter_decorators("@method_decorator(csrf_exempt)\nclass Cls:\n    pass\n")
        name = _extract_method_decorator_name(decos[0])
        assert name is None

    def test_not_a_method_decorator(self) -> None:
        decos = _iter_decorators("@csrf_exempt\ndef f():\n    pass\n")
        name = _extract_method_decorator_name(decos[0])
        assert name is None


# ---------------------------------------------------------------------------
# _CsrfExemptVisitor  —  class-level scans (sibling-method gate)
# ---------------------------------------------------------------------------


class TestCsrfExemptVisitorClassLevel:
    """Class-level exemptions are rejected; per-handler exemptions are paired."""

    DISPATCH_WITH_HELPER_IN_POST = (
        "@method_decorator(csrf_exempt, name='dispatch')\n"
        "class MyView(View):\n"
        "    def post(self, request):\n"
        "        _enforce_csrf(request)\n"
        "        return JsonResponse({})\n"
    )

    DISPATCH_WITH_HELPER_IN_DISPATCH = (
        "@method_decorator(csrf_exempt, name='dispatch')\n"
        "class MyView(View):\n"
        "    def dispatch(self, request, *args, **kwargs):\n"
        "        _enforce_csrf(request)\n"
        "        return super().dispatch(request, *args, **kwargs)\n"
        "    def post(self, request):\n"
        "        return JsonResponse({})\n"
    )

    PER_HANDLER_WITH_HELPER = (
        "@method_decorator(csrf_exempt, name='post')\n"
        "class MyView(View):\n"
        "    def post(self, request):\n"
        "        _enforce_csrf(request)\n"
        "        return JsonResponse({})\n"
        "    def get(self, request):\n"
        "        return JsonResponse({})\n"
    )

    PER_HANDLER_WITHOUT_HELPER = (
        "@method_decorator(csrf_exempt, name='post')\n"
        "class MyView(View):\n"
        "    def post(self, request):\n"
        "        return JsonResponse({})\n"
    )

    PER_HANDLER_HELPER_ONLY_IN_OTHER_HANDLER = (
        "@method_decorator(csrf_exempt, name='post')\n"
        "class MyView(View):\n"
        "    def post(self, request):\n"
        "        return JsonResponse({})\n"
        "    def get(self, request):\n"
        "        _enforce_csrf(request)\n"
        "        return JsonResponse({})\n"
    )

    def test_dispatch_level_helper_in_post_is_rejected(self) -> None:
        """A helper in one handler no longer excuses a dispatch-level exemption."""
        assert _get_violation_count(self.DISPATCH_WITH_HELPER_IN_POST) == 1

    def test_dispatch_level_helper_in_dispatch_is_rejected(self) -> None:
        """A dispatch-level exemption is rejected even when dispatch re-enforces."""
        assert _get_violation_count(self.DISPATCH_WITH_HELPER_IN_DISPATCH) == 1

    def test_bare_class_decorator_is_rejected(self) -> None:
        """A bare ``@csrf_exempt`` on a class is a dispatch-level exemption."""
        source = (
            "@csrf_exempt\nclass MyView(View):\n"
            "    def post(self, request):\n"
            "        return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_method_decorator_without_name_is_rejected(self) -> None:
        """A class-level ``method_decorator`` that names no method is rejected."""
        source = (
            "@method_decorator(csrf_exempt)\nclass MyView(View):\n"
            "    def post(self, request):\n"
            "        return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_per_handler_exemption_with_helper_passes(self) -> None:
        """A per-handler exemption whose handler re-enforces CSRF passes."""
        assert _get_violation_count(self.PER_HANDLER_WITH_HELPER) == 0

    def test_per_handler_exemption_without_helper_fails(self) -> None:
        """A per-handler exemption without a helper in that handler fails."""
        assert _get_violation_count(self.PER_HANDLER_WITHOUT_HELPER) == 1

    def test_per_handler_helper_in_another_handler_fails(self) -> None:
        """A helper in a different handler cannot satisfy the named handler."""
        assert _get_violation_count(self.PER_HANDLER_HELPER_ONLY_IN_OTHER_HANDLER) == 1

    def test_dispatch_helper_under_constant_true_is_still_rejected(self) -> None:
        """Reachability analysis does not soften the class-level rejection."""
        source = (
            "@method_decorator(csrf_exempt, name='dispatch')\n"
            "class MyView(View):\n"
            "    def post(self, request):\n"
            "        if True:\n"
            "            _enforce_csrf(request)\n"
            "        return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1


class TestCsrfExemptVisitorFunctionLevel:
    """Function-level csrf_exempt scans must reject nested-def bypasses."""

    PASS_FUNC_HELPER_DIRECT = (
        "@csrf_exempt\n"
        "def my_view(request):\n"
        "    _enforce_csrf(request)\n"
        "    return JsonResponse({})\n"
    )

    FAIL_FUNC_HELPER_ONLY_IN_NESTED_DEF = (
        "@csrf_exempt\n"
        "def my_view(request):\n"
        "    def helper():\n"
        "        _enforce_csrf(request)\n"
        "    return JsonResponse({})\n"
    )

    FAIL_FUNC_NO_HELPER = "@csrf_exempt\ndef my_view(request):\n    return JsonResponse({})\n"

    FAIL_FUNC_TYPED_CSRF_EXEMPT_RETIRED_HELPER = (
        "@_typed_csrf_exempt\n"
        "def upload_media_api(request):\n"
        "    author, auth_error = authenticate_blog_api_request(request)\n"
        "    if auth_error is not None:\n"
        "        return auth_error\n"
        "    return JsonResponse({}, status=201)\n"
    )

    def test_direct_helper_in_body_passes(self) -> None:
        assert _get_violation_count(self.PASS_FUNC_HELPER_DIRECT) == 0

    def test_nested_def_helper_fails(self) -> None:
        assert _get_violation_count(self.FAIL_FUNC_HELPER_ONLY_IN_NESTED_DEF) == 1

    def test_no_helper_fails(self) -> None:
        assert _get_violation_count(self.FAIL_FUNC_NO_HELPER) == 1

    def test_typed_csrf_exempt_with_retired_auth_helper_fails(self) -> None:
        """The retired blog session-or-token helper is no longer approved."""
        assert _get_violation_count(self.FAIL_FUNC_TYPED_CSRF_EXEMPT_RETIRED_HELPER) == 1

    def test_nested_async_def_helper_fails(self) -> None:
        """Helper only in async nested def is rejected."""
        source = (
            "@csrf_exempt\n"
            "async def my_view(request):\n"
            "    async def inner():\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_deeply_nested_helpers_all_fail(self) -> None:
        """Helper several levels deep is still rejected."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    def level1():\n"
            "        def level2():\n"
            "            _enforce_csrf(request)\n"
            "        return\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    # ------------------------------------------------------------------
    # Reachability: unreachable helpers must NOT satisfy the pairing
    # ------------------------------------------------------------------

    def test_helper_after_return_unreachable_fails(self) -> None:
        """Helper after unconditional ``return`` is unreachable and rejected."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    return JsonResponse({})\n"
            "    _enforce_csrf(request)\n"  # unreachable
        )
        assert _get_violation_count(source) == 1

    def test_helper_after_raise_unreachable_fails(self) -> None:
        """Helper after unconditional ``raise`` is unreachable and rejected."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    raise NotImplementedError()\n"
            "    _enforce_csrf(request)\n"  # unreachable
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_false_unreachable_fails(self) -> None:
        """Helper inside ``if False:`` body is unreachable and rejected."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if False:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_zero_unreachable_fails(self) -> None:
        """Helper inside ``if 0:`` body is unreachable and rejected."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if 0:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_true_is_reachable_passes(self) -> None:
        """Helper inside ``if True:`` body is reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if True:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_analyzed_source_invert_true_verdict_passes(self) -> None:
        """The analyzed ``~True`` branch remains reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if ~True:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_analyzed_source_invert_false_verdict_passes(self) -> None:
        """The analyzed ``~False`` branch remains reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if ~False:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_one_is_reachable_passes(self) -> None:
        """Helper inside ``if 1:`` body is reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if 1:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_before_return_is_reachable_passes(self) -> None:
        """Helper before unconditional return is reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_in_if_false_else_branch_passes(self) -> None:
        """Helper in the ``else`` of ``if False:`` is reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if False:\n"
            "        pass\n"
            "    else:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    # ------------------------------------------------------------------
    # Compile-time truthy literal handling (literal-coverage review)
    # ------------------------------------------------------------------

    def test_helper_under_if_true_else_unreachable_fails(self) -> None:
        """Helper in ``else`` of ``if True: return ... else:`` is unreachable."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if True:\n"
            "        return JsonResponse({})\n"
            "    else:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_nonempty_string_is_reachable_passes(self) -> None:
        r"""Helper inside ``if \"x\":`` body is reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            '    if "x":\n'
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_nonempty_string_else_unreachable_fails(self) -> None:
        r"""Helper in ``else`` of ``if \"x\": return ... else:`` is unreachable."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            '    if "x":\n'
            "        return JsonResponse({})\n"
            "    else:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_nonempty_bytes_is_reachable_passes(self) -> None:
        r"""Helper inside ``if b\"x\":`` body is reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            '    if b"x":\n'
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_empty_string_is_unreachable_fails(self) -> None:
        r"""Helper inside ``if "":`` body is unreachable and rejected."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            '    if "":\n'
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    # ------------------------------------------------------------------
    # Additional literal type coverage (literal-coverage review resolution)
    # ------------------------------------------------------------------

    def test_helper_under_if_nonzero_float_is_reachable_passes(self) -> None:
        """Helper inside ``if 1.0:`` body is reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if 1.0:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_nonzero_float_else_unreachable_fails(self) -> None:
        """Helper in ``else`` of ``if 1.0: return ...`` is unreachable."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if 1.0:\n"
            "        return JsonResponse({})\n"
            "    else:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_empty_bytes_is_unreachable_fails(self) -> None:
        r"""Helper inside ``if b"":`` body is unreachable and rejected."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            '    if b"":\n'
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_empty_tuple_is_unreachable_fails(self) -> None:
        """Helper inside ``if ():`` body is unreachable and rejected."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if ():\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_empty_list_is_unreachable_fails(self) -> None:
        """Helper inside ``if []:`` body is unreachable and rejected."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if []:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_empty_dict_is_unreachable_fails(self) -> None:
        """Helper inside ``if {}:`` body is unreachable and rejected."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if {}:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_nonempty_tuple_is_reachable_passes(self) -> None:
        """Helper inside ``if (1,):`` body is reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if (1,):\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_nonempty_list_is_reachable_passes(self) -> None:
        """Helper inside ``if [1]:`` body is reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if [1]:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_nonempty_dict_is_reachable_passes(self) -> None:
        """Helper inside ``if {'k': 'v'}:`` body is reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if {'k': 'v'}:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_nonempty_tuple_else_unreachable_fails(self) -> None:
        """Helper in ``else`` of ``if (1,): return ...`` is unreachable."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if (1,):\n"
            "        return JsonResponse({})\n"
            "    else:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    # ------------------------------------------------------------------
    # complex and Ellipsis literal coverage  (literal-folding review)
    # ------------------------------------------------------------------

    def test_helper_under_if_nonzero_complex_is_reachable_passes(self) -> None:
        """Helper inside ``if 1j:`` body is reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if 1j:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_zero_complex_is_unreachable_fails(self) -> None:
        """Helper inside ``if 0j:`` body is unreachable and rejected."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if 0j:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_nonzero_complex_else_unreachable_fails(self) -> None:
        """Helper in ``else`` of ``if 1j: return ...`` is unreachable."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if 1j:\n"
            "        return JsonResponse({})\n"
            "    else:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_ellipsis_is_reachable_passes(self) -> None:
        """Helper inside ``if ...:`` body is reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if ...:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_ellipsis_else_unreachable_fails(self) -> None:
        """Helper in ``else`` of ``if ...: return ...`` is unreachable."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if ...:\n"
            "        return JsonResponse({})\n"
            "    else:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    # ------------------------------------------------------------------
    # ast.Set literal coverage  (literal-folding review)
    # ------------------------------------------------------------------

    def test_helper_under_if_nonempty_set_is_reachable_passes(self) -> None:
        """Helper inside ``if {1}:`` body is reachable and accepted."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if {1}:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_nonempty_set_else_unreachable_fails(self) -> None:
        """Helper in ``else`` of ``if {1}: return ...`` is unreachable."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if {1}:\n"
            "        return JsonResponse({})\n"
            "    else:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    # ------------------------------------------------------------------
    # Signed numeric literal reachability  (literal-folding review)
    # ------------------------------------------------------------------

    def test_helper_under_if_neg_int_reachable_passes(self) -> None:
        """Helper inside ``if -1:`` body is reachable."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if -1:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_neg_float_zero_unreachable_fails(self) -> None:
        """Helper inside ``if -0.0:`` body is unreachable."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if -0.0:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_neg_complex_reachable_passes(self) -> None:
        """Helper inside ``if -1j:`` body is reachable."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if -1j:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_neg_complex_zero_unreachable_fails(self) -> None:
        """Helper inside ``if -0j:`` body is unreachable."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if -0j:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    # ------------------------------------------------------------------
    # Unary literal reachability — ``not`` / ``~`` / unary-on-bool
    # (signed-literal review)
    # ------------------------------------------------------------------

    def test_helper_under_if_not_zero_is_reachable_passes(self) -> None:
        """Helper inside ``if not 0:`` body is reachable (``not 0`` is True)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not 0:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_not_one_is_unreachable_fails(self) -> None:
        """Helper inside ``if not 1:`` body is unreachable (``not 1`` is False)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not 1:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_not_zero_else_unreachable_fails(self) -> None:
        """Helper in ``else`` of ``if not 0: return ...`` is unreachable."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not 0:\n"
            "        return JsonResponse({})\n"
            "    else:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_invert_zero_is_reachable_passes(self) -> None:
        """Helper inside ``if ~0:`` body is reachable (``~0`` is -1, truthy)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if ~0:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_plus_true_is_reachable_passes(self) -> None:
        """Helper inside ``if +True:`` body is reachable (``+True`` is True)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if +True:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_minus_true_is_reachable_passes(self) -> None:
        """Helper inside ``if -True:`` body is reachable (``-True`` is -1, truthy)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if -True:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_minus_false_is_unreachable_fails(self) -> None:
        """Helper inside ``if -False:`` body is unreachable (``-False`` is 0)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if -False:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_not_nonempty_str_is_unreachable_fails(self) -> None:
        r"""Helper inside ``if not \"x\":`` is unreachable (``not \"x"`` is False)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            '    if not "x":\n'
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_not_empty_str_is_reachable_passes(self) -> None:
        r"""Helper inside ``if not \"\":`` is reachable (``not \"\"`` is True)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            '    if not "":\n'
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    # --- Unpacked-container reachability (unpacked-container review) --------

    def test_helper_under_if_not_starred_list_is_reachable_passes(self) -> None:
        """Helper inside ``if not [*x]:`` is reachable (uncertain condition)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not [*x]:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_not_starred_tuple_is_reachable_passes(self) -> None:
        """Helper inside ``if not (*x,):`` is reachable (uncertain condition)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not (*x,):\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_not_starred_set_is_reachable_passes(self) -> None:
        """Helper inside ``if not {*x}:`` is reachable (uncertain condition)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not {*x}:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_under_if_not_starred_dict_is_reachable_passes(self) -> None:
        """Helper inside ``if not {**x}:`` is reachable (uncertain condition)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not {**x}:\n"
            "        _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_after_if_not_starred_list_return_is_reachable_passes(self) -> None:
        """Helper after ``if not [*x]: return`` is reachable (uncertain condition)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not [*x]:\n"
            "        return JsonResponse({})\n"
            "    _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_after_if_not_starred_tuple_return_is_reachable_passes(self) -> None:
        """Helper after ``if not (*x,): return`` is reachable (uncertain condition)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not (*x,):\n"
            "        return JsonResponse({})\n"
            "    _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_after_if_not_starred_set_return_is_reachable_passes(self) -> None:
        """Helper after ``if not {*x}: return`` is reachable (uncertain condition)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not {*x}:\n"
            "        return JsonResponse({})\n"
            "    _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    def test_helper_after_if_not_starred_dict_return_is_reachable_passes(self) -> None:
        """Helper after ``if not {**x}: return`` is reachable (uncertain condition)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not {**x}:\n"
            "        return JsonResponse({})\n"
            "    _enforce_csrf(request)\n"
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 0

    # --- Mixed fixed+unpack container reachability (unpacked-container review)

    def test_helper_under_if_not_mixed_list_is_unreachable_fails(self) -> None:
        """Helper inside ``if not [1, *x]:`` is unreachable (guaranteed truthy)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not [1, *x]:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_not_mixed_tuple_is_unreachable_fails(self) -> None:
        """Helper inside ``if not (1, *x):`` is unreachable (guaranteed truthy)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not (1, *x):\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_not_mixed_set_is_unreachable_fails(self) -> None:
        """Helper inside ``if not {1, *x}:`` is unreachable (guaranteed truthy)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not {1, *x}:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_under_if_not_mixed_dict_is_unreachable_fails(self) -> None:
        r"""Helper inside ``if not {\"k\": 1, **x}:`` is unreachable (guaranteed truthy)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if not {'k': 1, **x}:\n"
            "        _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_after_if_mixed_list_return_is_unreachable_fails(self) -> None:
        """Helper after ``if [1, *x]: return`` is unreachable (guaranteed truthy)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if [1, *x]:\n"
            "        return JsonResponse({})\n"
            "    _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_after_if_mixed_tuple_return_is_unreachable_fails(self) -> None:
        """Helper after ``if (1, *x): return`` is unreachable (guaranteed truthy)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if (1, *x):\n"
            "        return JsonResponse({})\n"
            "    _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_after_if_mixed_set_return_is_unreachable_fails(self) -> None:
        """Helper after ``if {1, *x}: return`` is unreachable (guaranteed truthy)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if {1, *x}:\n"
            "        return JsonResponse({})\n"
            "    _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    def test_helper_after_if_mixed_dict_return_is_unreachable_fails(self) -> None:
        r"""Helper after ``if {\"k\": 1, **x}: return`` is unreachable (guaranteed truthy)."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if {'k': 1, **x}:\n"
            "        return JsonResponse({})\n"
            "    _enforce_csrf(request)\n"  # unreachable
            "    return JsonResponse({})\n"
        )
        assert _get_violation_count(source) == 1

    # ------------------------------------------------------------------
    # Terminal-exit propagation through if/elif/else  (terminal-exit review)
    # ------------------------------------------------------------------

    def test_helper_after_if_true_return_unreachable_fails(self) -> None:
        """Helper after ``if True: return`` is unreachable and rejected."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if True:\n"
            "        return JsonResponse({})\n"
            "    _enforce_csrf(request)\n"  # unreachable
        )
        assert _get_violation_count(source) == 1

    def test_helper_after_if_true_raise_unreachable_fails(self) -> None:
        """Helper after ``if True: raise`` is unreachable and rejected."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if True:\n"
            "        raise NotImplementedError()\n"
            "    _enforce_csrf(request)\n"  # unreachable
        )
        assert _get_violation_count(source) == 1

    def test_helper_after_if_true_return_dead_trailing_stmt_unreachable_fails(
        self,
    ) -> None:
        """Helper after ``if True: return; x=1`` is unreachable — dead trailing stmt."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if True:\n"
            "        return JsonResponse({})\n"
            "        x = 1\n"  # dead trailing statement
            "    _enforce_csrf(request)\n"  # unreachable (was scanned w/o fix)
        )
        assert _get_violation_count(source) == 1

    def test_helper_after_return_dead_trailing_stmt_unreachable_fails(self) -> None:
        """Helper after ``return; x=1`` is unreachable — dead trailing stmt."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    return JsonResponse({})\n"
            "    x = 1\n"  # dead trailing statement
            "    _enforce_csrf(request)\n"  # unreachable
        )
        assert _get_violation_count(source) == 1

    def test_helper_after_if_true_return_dead_trailing_if_unreachable_fails(
        self,
    ) -> None:
        """Helper after ``if True: return; if True: pass`` — dead trailing if stmt."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if True:\n"
            "        return JsonResponse({})\n"
            "    if True:\n"
            "        pass\n"  # dead trailing if (unreachable)
            "    _enforce_csrf(request)\n"  # unreachable
        )
        assert _get_violation_count(source) == 1

    def test_helper_after_if_false_else_return_unreachable_fails(self) -> None:
        """Helper after ``if False: pass; else: return`` is unreachable."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if False:\n"
            "        pass\n"
            "    else:\n"
            "        return JsonResponse({})\n"
            "    _enforce_csrf(request)\n"  # unreachable
        )
        assert _get_violation_count(source) == 1

    def test_helper_after_nonconstant_if_both_return_unreachable_fails(self) -> None:
        """Helper after ``if x: return; else: return`` is unreachable."""
        source = (
            "@csrf_exempt\n"
            "def my_view(request):\n"
            "    if some_condition:\n"
            "        return JsonResponse({})\n"
            "    else:\n"
            "        return JsonResponse({})\n"
            "    _enforce_csrf(request)\n"  # unreachable
        )
        assert _get_violation_count(source) == 1


# ---------------------------------------------------------------------------
# Integration: all currently valid real-world patterns still pass
# ---------------------------------------------------------------------------
# Integration: all currently valid real-world patterns still pass
# ---------------------------------------------------------------------------


class TestCurrentCallSites:
    """All existing csrf_exempt call-sites in the repo pass the tightened gate."""

    def test_billing_session_view_pattern(self) -> None:
        """Billing session-authed view: the POST handler is exempt and re-enforces."""
        source = (
            "@method_decorator(csrf_exempt, name='post')\n"
            "class CreateCheckoutSessionView(View):\n"
            "    http_method_names = ['post']\n"
            "    def post(self, request, *args, **kwargs):\n"
            "        csrf_response = _enforce_csrf(request)\n"
            "        if csrf_response is not None:\n"
            "            return csrf_response\n"
            "        return JsonResponse({'checkout_url': 'https://...'})\n"
        )
        assert _get_violation_count(source) == 0

    def test_blog_upload_media_pattern_is_retired(self) -> None:
        """The pre-DRF blog upload-media pattern no longer passes the gate."""
        source = (
            "@_typed_csrf_exempt\n"
            "def upload_media_api(request):\n"
            "    author, auth_error = authenticate_blog_api_request(request)\n"
            "    if auth_error is not None:\n"
            "        return auth_error\n"
            "    return JsonResponse({}, status=201)\n"
        )
        assert _get_violation_count(source) == 1

    def test_blog_publish_post_pattern_is_retired(self) -> None:
        """The pre-DRF blog publish-post pattern no longer passes the gate."""
        source = (
            "@_typed_csrf_exempt\n"
            "def publish_post_api(request):\n"
            "    author, auth_error = authenticate_blog_api_request(request)\n"
            "    if auth_error is not None:\n"
            "        return auth_error\n"
            "    post = _create_post_from_payload(author, payload)\n"
            "    return JsonResponse({}, status=201)\n"
        )
        assert _get_violation_count(source) == 1


# ---------------------------------------------------------------------------
# Sanity: missing-helper violations are still detected
# ---------------------------------------------------------------------------


class TestMissingHelperDetected:
    """Scopes without any helper call are still flagged."""

    def test_function_no_helper_fails(self) -> None:
        source = "@csrf_exempt\ndef bad_view(request):\n    return JsonResponse({'oops': True})\n"
        assert _get_violation_count(source) == 1

    def test_class_no_helper_fails(self) -> None:
        source = (
            "@method_decorator(csrf_exempt, name='dispatch')\n"
            "class BadView(View):\n"
            "    def post(self, request):\n"
            "        return JsonResponse({'oops': True})\n"
        )
        assert _get_violation_count(source) == 1

    def test_async_function_no_helper_fails(self) -> None:
        source = (
            "@csrf_exempt\nasync def bad_view(request):\n    return JsonResponse({'oops': True})\n"
        )
        assert _get_violation_count(source) == 1

    def test_unrelated_decorator_no_false_positive(self) -> None:
        """A non-csrf_exempt function should never be flagged."""
        source = "def normal_view(request):\n    return JsonResponse({'ok': True})\n"
        assert _get_violation_count(source) == 0


# ---------------------------------------------------------------------------
# Retired split-control diagnostics — behavior owned here
# ---------------------------------------------------------------------------

CLEAN_OUTPUT = (
    "No unprotected csrf_exempt usage found — "
    "all csrf_exempt-annotated scopes pair with an approved "
    "verification helper.\n"
)

VIOLATING_SOURCE = (
    "from django.views.decorators.csrf import csrf_exempt\n"
    "\n"
    "\n"
    "@csrf_exempt\n"
    "def get(request):\n"
    "    return None\n"
)


def test_invert_neg_one_is_uncertain() -> None:
    """``~-1`` is not folded — the operand is not a Constant."""
    node = ast.parse("~-1", mode="eval").body
    assert _literal_truthiness(node) is None


def test_binop_is_uncertain() -> None:
    """``x + 1`` is not folded."""
    node = ast.parse("x + 1", mode="eval").body
    assert _literal_truthiness(node) is None


def test_clean_scan_keeps_its_exact_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An empty module tree keeps the exact success line and exit code."""
    (tmp_path / "quickscale_modules").mkdir()
    assert gate.main([str(tmp_path)]) == 0
    assert capsys.readouterr().out == CLEAN_OUTPUT


def test_missing_modules_directory_keeps_its_exact_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A repo root without the module workspace keeps its exact diagnostic."""
    absent = (tmp_path / "quickscale_modules").resolve()
    assert gate.main([str(tmp_path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"ERROR: Modules directory not found: {absent}\n"


def test_violation_keeps_its_exact_findings_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A violating module keeps the exact header, line, and hard-fail block."""
    source_dir = tmp_path / "quickscale_modules" / "demo" / "src"
    source_dir.mkdir(parents=True)
    source_file = source_dir / "views.py"
    source_file.write_text(VIOLATING_SOURCE, encoding="utf-8")
    lineno = ast.parse(VIOLATING_SOURCE).body[-1].lineno

    assert gate.main([str(tmp_path)]) == 1
    assert capsys.readouterr().out == (
        "[demo] Unprotected csrf_exempt usage:\n"
        f"  views.py:{lineno}  function get applies csrf_exempt without calling an "
        "approved verification helper (_enforce_csrf)\n"
        "\n"
        "❌ 1 unprotected csrf_exempt usage(s) found (hard-fail after the CSRF-exempt gate).\n"
        "Every csrf_exempt callsite must call one of:\n"
        "    _enforce_csrf\n"
        "\n"
    )


def test_package_root_scan_catches_an_unrecorded_csrf_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A workspace package root is scanned, not only the module workspace."""
    (tmp_path / "quickscale_modules").mkdir()
    source_dir = tmp_path / "demo" / "src"
    source_dir.mkdir(parents=True)
    (source_dir / "views.py").write_text(VIOLATING_SOURCE, encoding="utf-8")
    monkeypatch.setattr(gate._workspace_packages, "gate_roots", lambda _gate: ("demo/src",))

    assert gate.main([str(tmp_path)]) == 1
    output = capsys.readouterr().out
    assert "[demo] Unprotected csrf_exempt usage:" in output
    assert "1 unprotected csrf_exempt usage(s)" in output


def test_recorded_exemption_skips_only_that_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A named exception is the only way a package callsite is skipped."""
    (tmp_path / "quickscale_modules").mkdir()
    source_dir = tmp_path / "demo" / "src"
    source_dir.mkdir(parents=True)
    (source_dir / "views.py").write_text(VIOLATING_SOURCE, encoding="utf-8")
    monkeypatch.setattr(gate._workspace_packages, "gate_roots", lambda _gate: ("demo/src",))
    monkeypatch.setattr(gate, "EXEMPT_SCOPES", {("demo/src/views.py", "get"): "test exemption"})

    assert gate.main([str(tmp_path)]) == 0


def test_kit_csp_report_is_a_recorded_exemption() -> None:
    """The kit's intentionally exempt CSP endpoint is recorded by name."""
    assert ("quickscale_ui/src/quickscale_ui/reporting.py", "csp_report") in (gate.EXEMPT_SCOPES)
