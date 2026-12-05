"""Control cases for the misc module-convention rules."""

from __future__ import annotations

from dataclasses import replace

import pytest

from scripts import check_module_conventions as checker
from scripts.check_module_conventions import Module
from scripts.module_conventions import rules_misc
from scripts.tests_module_conventions._support import (
    _corpus,
    _golden_module,
    _violations,
    _with_files,
)


def test_check_registration_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace("register_module_checks(self, [check_demo])", "pass"),
    )
    assert _violations(checker.rule_10_checks_errors, broken)


def test_error_base_control() -> None:
    module = _golden_module()
    broken = _with_files(module, exceptions="class DemoProblem(Exception):\n    pass\n")
    assert _violations(checker.rule_10_checks_errors, broken)


def test_error_base_name_control() -> None:
    """The base is named after the module as spelled, not any ``*Error`` name."""
    module = _golden_module()
    assert _violations(checker.rule_10_checks_errors, module) == []
    renamed_base = _with_files(
        module,
        exceptions=(
            "class DemoIssueError(Exception):\n    pass\n\n\n"
            "class DemoProblemError(DemoIssueError):\n    pass\n"
        ),
    )
    assert any(
        "no DemoError base" in violation
        for violation in _violations(checker.rule_10_checks_errors, renamed_base)
    )


def test_api_exception_hierarchy_control() -> None:
    """No module error hierarchy may derive from DRF's ``APIException``."""
    module = _golden_module()
    broken = _with_files(
        module,
        exceptions=(
            "from rest_framework.exceptions import APIException\n\n\n"
            "class DemoError(Exception):\n    pass\n\n\n"
            "class DemoProblemError(DemoError, APIException):\n    pass\n"
        ),
    )
    assert any(
        "derives from Exception alone" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )


def test_second_error_root_control() -> None:
    """Every module error derives from the one ``<Module>Error`` base."""
    module = _golden_module()
    subclass = _with_files(
        module,
        exceptions=(
            "class DemoError(Exception):\n    pass\n\n\n"
            "class DemoValidationError(DemoError):\n    pass\n"
        ),
    )
    assert _violations(checker.rule_10_checks_errors, subclass) == []
    broken = _with_files(
        module,
        exceptions=(
            "class DemoError(Exception):\n    pass\n\n\n"
            "class DemoOtherError(Exception):\n    pass\n"
        ),
    )
    assert any(
        "does not derive from the module error base" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )
    suffixless_root = _with_files(
        module,
        exceptions=(
            "class DemoError(Exception):\n    pass\n\n\n"
            "class PaymentRequired(Exception):\n"
            "    status_code = 402\n"
            "    default_code = 'payment_required'\n"
        ),
    )
    assert any(
        "does not derive from the module error base" in violation
        for violation in _violations(checker.rule_10_checks_errors, suffixless_root)
    )
    nested_root = _with_files(
        module,
        exceptions=(
            "class DemoError(Exception):\n    pass\n\n\n"
            "class Errors:\n"
            "    class OtherError(Exception):\n"
            "        pass\n"
        ),
    )
    assert any(
        "does not derive from the module error base" in violation
        for violation in _violations(checker.rule_10_checks_errors, nested_root)
    )


def test_error_ancestry_control() -> None:
    """Ancestry runs through every declaration, suffixless intermediates included."""
    module = _golden_module()
    chain = _with_files(
        module,
        exceptions=(
            "class DemoError(Exception):\n    pass\n\n\n"
            "class PaymentRequired(DemoError):\n    pass\n\n\n"
            "class CardDeclined(PaymentRequired):\n    pass\n\n\n"
            "class InsufficientFundsError(CardDeclined):\n    pass\n"
        ),
    )
    assert _violations(checker.rule_10_checks_errors, chain) == []
    same_name = _with_files(
        module,
        exceptions=(
            "class DemoError(Exception):\n    pass\n\n\n"
            "class OtherError(Exception):\n    pass\n\n\n"
            "class Errors:\n"
            "    class OtherError(DemoError):\n"
            "        pass\n"
        ),
    )
    flagged = [
        violation
        for violation in _violations(checker.rule_10_checks_errors, same_name)
        if "OtherError does not derive" in violation
    ]
    assert len(flagged) == 1


def test_missing_exceptions_file_control() -> None:
    """A module without exceptions.py must raise no error class of its own."""
    module = _golden_module()
    without_exceptions = replace(
        module,
        files={key: value for key, value in module.files.items() if key != "exceptions.py"},
    )
    assert _violations(checker.rule_10_checks_errors, without_exceptions) == []
    declares_elsewhere = _with_files(
        without_exceptions,
        services=(
            '"""Demo service surface."""\n\n\nclass DemoServiceError(Exception):\n    pass\n'
        ),
    )
    assert any(
        "ships no exceptions.py" in violation
        for violation in _violations(checker.rule_10_checks_errors, declares_elsewhere)
    )
    suffixless = _with_files(
        without_exceptions,
        services=('"""Demo service surface."""\n\n\nclass DemoProblem(Exception):\n    pass\n'),
    )
    assert any(
        "ships no exceptions.py" in violation
        for violation in _violations(checker.rule_10_checks_errors, suffixless)
    )
    builtin_base = _with_files(
        without_exceptions,
        services=('"""Demo service surface."""\n\n\nclass DemoProblem(ValueError):\n    pass\n'),
    )
    assert any(
        "ships no exceptions.py" in violation
        for violation in _violations(checker.rule_10_checks_errors, builtin_base)
    )
    api_exception_base = _with_files(
        without_exceptions,
        services=(
            "from rest_framework.exceptions import APIException\n\n\n"
            "class PaymentRequired(APIException):\n"
            "    status_code = 402\n"
            "    default_code = 'payment_required'\n"
        ),
    )
    assert any(
        "ships no exceptions.py" in violation
        for violation in _violations(checker.rule_10_checks_errors, api_exception_base)
    )
    nested_suffixless = _with_files(
        without_exceptions,
        services=(
            '"""Demo service surface."""\n\n\n'
            "class Errors:\n"
            "    class DemoProblem(Exception):\n"
            "        pass\n"
        ),
    )
    assert any(
        "ships no exceptions.py" in violation
        for violation in _violations(checker.rule_10_checks_errors, nested_suffixless)
    )


def test_api_exception_prohibition_control() -> None:
    """No module class may derive from DRF's ``APIException``, anywhere."""
    module = _golden_module()
    assert _violations(checker.rule_10_checks_errors, module) == []
    suffixless_in_exceptions = _with_files(
        module,
        exceptions=(
            "from rest_framework.exceptions import APIException\n\n\n"
            "class DemoError(Exception):\n    pass\n\n\n"
            "class PaymentRequired(DemoError, APIException):\n"
            "    status_code = 402\n"
            "    default_code = 'payment_required'\n"
        ),
    )
    assert any(
        "derives from Exception alone" in violation
        for violation in _violations(checker.rule_10_checks_errors, suffixless_in_exceptions)
    )
    in_other_file = _with_files(
        module,
        services=(
            "from rest_framework.exceptions import APIException\n\n\n"
            "class PaymentRequired(APIException):\n"
            "    status_code = 402\n"
            "    default_code = 'payment_required'\n"
        ),
    )
    assert any(
        "derives from Exception alone" in violation
        for violation in _violations(checker.rule_10_checks_errors, in_other_file)
    )
    aliased_import = _with_files(
        module,
        services=(
            "from rest_framework.exceptions import APIException as DrfError\n\n\n"
            "class PaymentRequired(DrfError):\n    pass\n"
        ),
    )
    assert any(
        "derives from Exception alone" in violation
        for violation in _violations(checker.rule_10_checks_errors, aliased_import)
    )
    indirect_drf_base = _with_files(
        module,
        exceptions=(
            "from rest_framework.exceptions import NotFound\n\n\n"
            "class DemoError(Exception):\n    pass\n\n\n"
            "class DemoProblemError(DemoError, NotFound):\n    pass\n"
        ),
    )
    assert any(
        "derives from Exception alone" in violation
        for violation in _violations(checker.rule_10_checks_errors, indirect_drf_base)
    )
    qualified_drf_base = _with_files(
        module,
        exceptions=(
            "import rest_framework.exceptions as drf_exceptions\n\n\n"
            "class DemoError(Exception):\n    pass\n\n\n"
            "class PaymentRequired(drf_exceptions.NotFound):\n    pass\n"
        ),
    )
    assert any(
        "derives from Exception alone" in violation
        for violation in _violations(checker.rule_10_checks_errors, qualified_drf_base)
    )
    plain_import_drf_base = _with_files(
        module,
        exceptions=(
            "import rest_framework.exceptions\n\n\n"
            "class DemoError(Exception):\n    pass\n\n\n"
            "class PaymentRequired(rest_framework.exceptions.NotFound):\n    pass\n"
        ),
    )
    assert any(
        "derives from Exception alone" in violation
        for violation in _violations(checker.rule_10_checks_errors, plain_import_drf_base)
    )
    compound = _with_files(
        module,
        services=(
            "try:\n"
            "    from rest_framework.exceptions import APIException\n"
            "except ImportError:\n"
            "    pass\n"
            "else:\n"
            "    class PaymentRequired(APIException):\n"
            "        pass\n"
        ),
    )
    assert any(
        "derives from Exception alone" in violation
        for violation in _violations(checker.rule_10_checks_errors, compound)
    )
    nested = _with_files(
        module,
        services=(
            "from rest_framework.exceptions import APIException\n\n\n"
            "class Errors:\n"
            "    class PaymentRequired(APIException):\n"
            "        pass\n"
        ),
    )
    assert any(
        "derives from Exception alone" in violation
        for violation in _violations(checker.rule_10_checks_errors, nested)
    )


def test_settings_check_order_control() -> None:
    """The generic settings check registers before the module's own checks."""
    module = _golden_module()
    both_in_order = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "register_module_checks(self, [check_demo])",
            "register_module_settings_check(self, 'demo')\n        "
            "register_module_checks(self, [check_demo])",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, both_in_order) == []
    inverted = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "register_module_checks(self, [check_demo])",
            "register_module_checks(self, [check_demo])\n        "
            "register_module_settings_check(self, 'demo')",
        ),
    )
    assert any(
        "before the generic settings check" in violation
        for violation in _violations(checker.rule_10_checks_errors, inverted)
    )


def test_settings_check_order_follows_helper_execution() -> None:
    """A helper called before the module checks registers the settings check."""
    module = _golden_module()
    via_helper = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "    def ready(self) -> None:\n"
            "        from quickscale_modules_demo.checks import check_demo\n\n"
            "        register_module_checks(self, [check_demo])",
            "    def _setup_settings(self) -> None:\n"
            "        register_module_settings_check(self, 'demo')\n\n"
            "    def ready(self) -> None:\n"
            "        from quickscale_modules_demo.checks import check_demo\n\n"
            "        self._setup_settings()\n"
            "        register_module_checks(self, [check_demo])",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, via_helper) == []
    helper_after = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "    def ready(self) -> None:\n"
            "        from quickscale_modules_demo.checks import check_demo\n\n"
            "        register_module_checks(self, [check_demo])",
            "    def _setup_settings(self) -> None:\n"
            "        register_module_settings_check(self, 'demo')\n\n"
            "    def ready(self) -> None:\n"
            "        from quickscale_modules_demo.checks import check_demo\n\n"
            "        register_module_checks(self, [check_demo])\n"
            "        self._setup_settings()",
        ),
    )
    assert any(
        "before the generic settings check" in violation
        for violation in _violations(checker.rule_10_checks_errors, helper_after)
    )


def test_ready_raise_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "register_module_checks(self, [check_demo])",
            "raise RuntimeError('boom')",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, broken)


def test_email_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from django.core.mail import send_mail\n\n\n"
            "def index():\n    send_mail('a', 'b', 'c', ['d'])\n"
        ),
    )
    assert _violations(checker.rule_20_email, broken)


def test_email_requirement_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views="from quickscale_modules_notifications.services import send_notification\n",
    )
    assert any(
        "requiring notifications" in violation
        for violation in _violations(checker.rule_20_email, broken)
    )


def test_registration_after_return_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        return\n        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )


def test_registration_in_dead_branch_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        if False:\n            register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )


def test_registration_after_terminal_branch_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        if True:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )


def test_registration_after_terminal_try_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        try:\n"
            "            return\n"
            "        finally:\n"
            "            pass\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )


def test_registration_in_short_circuited_expression_control() -> None:
    module = _golden_module()
    dead = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        if False and register_module_checks(self, [check_demo]):\n            pass\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, dead)
    )
    short_circuit = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        True or register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, short_circuit)
    )


def test_registration_with_static_boolop_test_control() -> None:
    module = _golden_module()
    dead = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        if False and True:\n            register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, dead)
    )
    terminal = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        if True or False:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, terminal)
    )
    executed = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        if True and True:\n            register_module_checks(self, [check_demo])\n",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, executed) == []


def test_registration_in_uncalled_lambda_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        unused = lambda: register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )


def test_registration_in_later_handler_control() -> None:
    module = _golden_module()
    good = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        self.setup_checks()\n"
            "\n"
            "    def setup_checks(self) -> None:\n"
            "        try:\n"
            "            raise ValueError('boom')\n"
            "        except TypeError:\n"
            "            pass\n"
            "        except ValueError:\n"
            "            register_module_checks(self, [check_demo])\n",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, good) == []


def test_registration_after_break_bypasses_else_control() -> None:
    module = _golden_module()
    good = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, good) == []
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            pass\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )
    nested_break = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            for inner in [1]:\n"
            "                break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, nested_break)
    )
    dead_break = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            if False:\n"
            "                break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, dead_break)
    )
    try_star = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            try:\n"
            "                break\n"
            "            except* Exception:\n"
            "                pass\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, try_star) == []
    unreachable_break = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            return\n"
            "            break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, unreachable_break)
    )
    terminal_try = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            try:\n"
            "                return\n"
            "            finally:\n"
            "                pass\n"
            "            break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, terminal_try)
    )
    terminal_match = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            match 1:\n"
            "                case _:\n"
            "                    return\n"
            "            break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, terminal_match)
    )
    finally_override = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            try:\n"
            "                break\n"
            "            finally:\n"
            "                return\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, finally_override)
    )


def test_registration_loop_termination_controls() -> None:
    module = _golden_module()
    nested_terminal_loop = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            for inner in []:\n"
            "                pass\n"
            "            else:\n"
            "                return\n"
            "            break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, nested_terminal_loop)
    )
    nested_terminal_match = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            if True:\n"
            "                match 1:\n"
            "                    case _:\n"
            "                        return\n"
            "            break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, nested_terminal_match)
    )
    continue_before_break = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            continue\n"
            "            break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, continue_before_break)
    )
    finally_continue = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            try:\n"
            "                break\n"
            "            finally:\n"
            "                continue\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, finally_continue)
    )
    caught_raise = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        self.setup_checks()\n"
            "\n"
            "    def setup_checks(self) -> None:\n"
            "        for _ in [1]:\n"
            "            try:\n"
            "                raise ValueError('boom')\n"
            "            except ValueError:\n"
            "                pass\n"
            "            break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, caught_raise) == []
    guarded_match = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        self.setup_checks()\n"
            "\n"
            "    def setup_checks(self) -> None:\n"
            "        for _ in [1]:\n"
            "            match 1:\n"
            "                case _ if False:\n"
            "                    return\n"
            "            break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, guarded_match) == []
    compound_continue = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            if True:\n"
            "                continue\n"
            "            break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, compound_continue)
    )
    match_subject = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        match register_module_checks(self, [check_demo]):\n"
            "            case _:\n"
            "                pass\n",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, match_subject) == []
    match_guard = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        match 1:\n"
            "            case _ if register_module_checks(self, [check_demo]) is None:\n"
            "                pass\n",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, match_guard) == []
    conditional_finally = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        flag = False\n"
            "        for _ in [1]:\n"
            "            try:\n"
            "                break\n"
            "            finally:\n"
            "                if flag:\n"
            "                    continue\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, conditional_finally) == []
    compound_continue_suffix = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            if True:\n"
            "                if flag:\n"
            "                    pass\n"
            "                continue\n"
            "            break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, compound_continue_suffix)
    )
    finally_suffix = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            try:\n"
            "                break\n"
            "            finally:\n"
            "                if flag:\n"
            "                    pass\n"
            "                continue\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, finally_suffix)
    )
    wrapped_continue_call = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            if True:\n"
            "                continue\n"
            "            register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, wrapped_continue_call)
    )
    dead_match = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        for _ in [1]:\n"
            "            match 1:\n"
            "                case _ if False:\n"
            "                    break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, dead_match)
    )


def test_registration_after_return_inside_loop_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        while True:\n"
            "            return\n"
            "            register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )


def test_registration_in_conditional_expression_control() -> None:
    module = _golden_module()
    good = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        value = 1 if (register_module_checks(self, [check_demo]) or True) else 2\n",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, good) == []


def test_registration_context_expression_control() -> None:
    module = _golden_module()
    good = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        with nullcontext(register_module_checks(self, [check_demo])):\n"
            "            pass\n",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, good) == []


def test_registration_after_caught_raise_control() -> None:
    module = _golden_module()
    good = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        self.setup_checks()\n"
            "\n"
            "    def setup_checks(self) -> None:\n"
            "        try:\n"
            "            raise ValueError('boom')\n"
            "        except ValueError:\n"
            "            pass\n"
            "        register_module_checks(self, [check_demo])\n",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, good) == []


def test_registration_in_evaluated_condition_control() -> None:
    module = _golden_module()
    good = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        if register_module_checks(self, [check_demo]):\n            pass\n",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, good) == []


def test_registration_returned_call_is_credited() -> None:
    module = _golden_module()
    good = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        return register_module_checks(self, [check_demo])\n",
        ),
    )
    assert _violations(checker.rule_10_checks_errors, good) == []


def test_registration_in_unrelated_class_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        pass\n",
        )
        + (
            "\n\nclass OtherConfig:\n"
            "    def ready(self) -> None:\n"
            "        register_module_checks(self, [check_demo])\n"
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )


def test_registration_in_uncalled_nested_function_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        def unused() -> None:\n"
            "            register_module_checks(self, [check_demo])\n",
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )


def test_registration_class_method_shadowed_by_module_helper_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        self.setup_checks()\n\n    def setup_checks(self) -> None:\n        pass\n",
        )
        + "\n\ndef setup_checks() -> None:\n    register_module_checks(None, [])\n",
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )


def test_registration_module_helper_shadowed_by_class_method_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        setup_checks()\n\n"
            "    def setup_checks(self) -> None:\n"
            "        register_module_checks(self, [check_demo])\n",
        )
        + "\n\ndef setup_checks() -> None:\n    pass\n",
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )


def test_registration_outside_ready_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "def ready(self) -> None:", "def unused(self) -> None:"
        ),
    )
    assert any(
        "registers nothing" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )


def test_swallowed_registration_in_except_star_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        try:\n"
            "            register_module_checks(self, [check_demo])\n"
            "        except* Exception:\n"
            "            pass\n",
        ),
    )
    assert any(
        "catches a registration failure" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )


def test_swallowed_registration_failure_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            "        try:\n"
            "            register_module_checks(self, [check_demo])\n"
            "        except Exception:\n"
            "            pass\n",
        ),
    )
    assert any(
        "catches a registration failure" in violation
        for violation in _violations(checker.rule_10_checks_errors, broken)
    )


def test_email_dependency_shape_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views="from quickscale_modules_notifications.services import send_notification\n",
    )
    broken = replace(broken, manifest={**broken.manifest, "required_modules": 1})
    assert any(
        "requiring notifications" in violation
        for violation in _violations(checker.rule_20_email, broken)
    )
    assert any(
        "must be a list" in violation
        for violation in _violations(checker.rule_39_module_dependencies, broken)
    )


def test_notification_person_link_controls() -> None:
    module = _golden_module()
    assert _violations(checker.rule_50_notification_links, module) == []

    dict_key = _with_files(
        module,
        views=(
            "def invite(send_notification, user):\n"
            "    send_notification(context={'actor_user_id': str(user.pk)})\n"
        ),
    )
    assert any(
        "actor_user_id" in violation
        for violation in _violations(checker.rule_50_notification_links, dict_key)
    )

    subscript_key = _with_files(
        module,
        views=(
            "def invite(send_notification, context, user):\n"
            "    context['actor_user_id'] = str(user.pk)\n"
        ),
    )
    assert any(
        "rule 50" in violation
        for violation in _violations(checker.rule_50_notification_links, subscript_key)
    )

    keyword_key = _with_files(
        module,
        views=(
            "def invite(send_notification, user):\n"
            "    send_notification(context=dict(actor_user_id=str(user.pk)))\n"
        ),
    )
    assert any(
        "rule 50" in violation
        for violation in _violations(checker.rule_50_notification_links, keyword_key)
    )

    declared = _with_files(
        module,
        views=(
            "def invite(send_notification, user):\n"
            "    send_notification(context={}, about_users=[user])\n"
        ),
    )
    assert _violations(checker.rule_50_notification_links, declared) == []


def test_stub_exemption_controls() -> None:
    module = _golden_module()
    assert _violations(checker.rule_45_stub_exemptions, module) == []
    per_module = replace(
        module,
        root_files={
            **module.root_files,
            "pyproject.toml": module.root_files["pyproject.toml"]
            + "\n[tool.mypy]\ndisallow_untyped_defs = false\n",
        },
    )
    assert any(
        "declares a per-module [tool.mypy] table" in violation
        for violation in _violations(checker.rule_45_stub_exemptions, per_module)
    )
    overrides_only = replace(
        module,
        root_files={
            **module.root_files,
            "pyproject.toml": module.root_files["pyproject.toml"]
            + '\n[[tool.mypy.overrides]]\nmodule = "anymail.*"\n'
            "ignore_missing_imports = true\n",
        },
    )
    assert any(
        "declares a per-module [tool.mypy] table" in violation
        for violation in _violations(checker.rule_45_stub_exemptions, overrides_only)
    )


# The retired misc split control's exact-diagnostic corpus now
# lives with the rule's own behavior tests.
def _apps(replacement: str) -> Module:
    """Build the golden module with its ready() registration replaced."""
    module = _golden_module()
    return _with_files(
        module,
        apps=module.files["apps.py"].replace(
            "        register_module_checks(self, [check_demo])\n",
            replacement,
        ),
    )


def _exceptions(source: str) -> Module:
    return _with_files(_golden_module(), exceptions=source)


def _views(source: str) -> Module:
    return _with_files(_golden_module(), views=source)


def _mypy_table() -> Module:
    module = _golden_module()
    return replace(
        module,
        root_files={
            **module.root_files,
            "pyproject.toml": module.root_files["pyproject.toml"]
            + "\n[tool.mypy]\ndisallow_untyped_defs = false\n",
        },
    )


def _stray_error() -> Module:
    module = _golden_module()
    without_exceptions = replace(
        module,
        files={key: value for key, value in module.files.items() if key != "exceptions.py"},
    )
    return _with_files(
        without_exceptions,
        services=(
            '"""Demo service surface."""\n\n\nclass DemoServiceError(Exception):\n    pass\n'
        ),
    )


CASE_BUILDERS = {
    "clean": lambda: _corpus(_golden_module()),
    "no_registration": lambda: _corpus(_apps("        pass\n")),
    "inverted_registration": lambda: _corpus(
        _apps(
            "        register_module_checks(self, [check_demo])\n"
            "        register_module_settings_check(self, 'demo')\n"
        ),
    ),
    "ready_catches": lambda: _corpus(
        _apps(
            "        try:\n"
            "            register_module_checks(self, [check_demo])\n"
            "        except Exception:\n"
            "            pass\n"
        ),
    ),
    "ready_raises": lambda: _corpus(_apps("        raise RuntimeError('boom')\n")),
    "dead_branch": lambda: _corpus(
        _apps("        if False:\n            register_module_checks(self, [check_demo])\n"),
    ),
    "terminal_branch": lambda: _corpus(
        _apps(
            "        if True:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n"
        ),
    ),
    "loop_break_else": lambda: _corpus(
        _apps(
            "        for _ in [1]:\n"
            "            break\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n"
        ),
    ),
    "loop_no_break_else": lambda: _corpus(
        _apps(
            "        for _ in [1]:\n"
            "            pass\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n"
        ),
    ),
    "try_finally_override": lambda: _corpus(
        _apps(
            "        for _ in [1]:\n"
            "            try:\n"
            "                break\n"
            "            finally:\n"
            "                return\n"
            "        else:\n"
            "            return\n"
            "        register_module_checks(self, [check_demo])\n"
        ),
    ),
    "short_circuit": lambda: _corpus(
        _apps("        True or register_module_checks(self, [check_demo])\n"),
    ),
    "lambda_default": lambda: _corpus(
        _apps("        unused = lambda x=register_module_checks(self, [check_demo]): x\n"),
    ),
    "lambda_body": lambda: _corpus(
        _apps("        unused = lambda: register_module_checks(self, [check_demo])\n"),
    ),
    "renamed_base": lambda: _corpus(
        _exceptions(
            "class DemoIssueError(Exception):\n    pass\n\n\n"
            "class DemoProblemError(DemoIssueError):\n    pass\n"
        ),
    ),
    "drf_base": lambda: _corpus(
        _exceptions(
            "from rest_framework.exceptions import APIException\n\n\n"
            "class DemoError(Exception):\n    pass\n\n\n"
            "class DemoProblemError(DemoError, APIException):\n    pass\n"
        ),
    ),
    "stray_error": lambda: _corpus(_stray_error()),
    "email_direct": lambda: _corpus(
        _views(
            "from django.core.mail import send_mail\n\n\n"
            "def index():\n    send_mail('a', 'b', 'c', ['d'])\n"
        ),
    ),
    "person_link_dict": lambda: _corpus(
        _views(
            "def invite(send_notification, user):\n"
            "    send_notification(context={'actor_user_id': str(user.pk)})\n"
        ),
    ),
    "mypy_table": lambda: _corpus(_mypy_table()),
}

#: (case, detector, expected findings) captured from the pre-split module; the
#: list is exact, so order, wording, and duplicate findings are all pinned.
EXACT_FINDINGS = (
    ("clean", "rule_10_checks_errors", ()),
    (
        "no_registration",
        "rule_10_checks_errors",
        ("rule 10: demo: checks.py exists but ready() registers nothing",),
    ),
    (
        "inverted_registration",
        "rule_10_checks_errors",
        ("rule 10: demo: ready() registers module checks before the generic settings check",),
    ),
    (
        "ready_catches",
        "rule_10_checks_errors",
        ("rule 10: demo: ready() catches a registration failure",),
    ),
    (
        "ready_raises",
        "rule_10_checks_errors",
        (
            "rule 10: demo: checks.py exists but ready() registers nothing",
            "rule 10: demo: ready() raises outside the shared helper",
        ),
    ),
    (
        "dead_branch",
        "rule_10_checks_errors",
        ("rule 10: demo: checks.py exists but ready() registers nothing",),
    ),
    (
        "terminal_branch",
        "rule_10_checks_errors",
        ("rule 10: demo: checks.py exists but ready() registers nothing",),
    ),
    ("loop_break_else", "rule_10_checks_errors", ()),
    (
        "loop_no_break_else",
        "rule_10_checks_errors",
        ("rule 10: demo: checks.py exists but ready() registers nothing",),
    ),
    (
        "try_finally_override",
        "rule_10_checks_errors",
        ("rule 10: demo: checks.py exists but ready() registers nothing",),
    ),
    (
        "short_circuit",
        "rule_10_checks_errors",
        ("rule 10: demo: checks.py exists but ready() registers nothing",),
    ),
    ("lambda_default", "rule_10_checks_errors", ()),
    (
        "lambda_body",
        "rule_10_checks_errors",
        ("rule 10: demo: checks.py exists but ready() registers nothing",),
    ),
    (
        "renamed_base",
        "rule_10_checks_errors",
        (
            "rule 10: demo: exceptions.py has no DemoError base; "
            "the base is named after the module as spelled",
            "rule 10: demo: DemoIssueError does not derive from the module error base",
            "rule 10: demo: DemoProblemError does not derive from the module error base",
        ),
    ),
    (
        "drf_base",
        "rule_10_checks_errors",
        (
            "rule 10: demo: exceptions.py defines DemoProblemError with base "
            "'APIException' outside Exception and the module's own classes; "
            "the module hierarchy derives from Exception alone",
        ),
    ),
    (
        "stray_error",
        "rule_10_checks_errors",
        (
            "rule 10: demo: services.py defines DemoServiceError but the module "
            "ships no exceptions.py",
        ),
    ),
    (
        "email_direct",
        "rule_20_email",
        ("rule 20: demo: views.py sends email directly",),
    ),
    (
        "person_link_dict",
        "rule_50_notification_links",
        (
            "rule 50: demo: views.py:2 writes the reserved notification person-link key "
            "'actor_user_id' in module source; pass send_notification(about_users=...) "
            "instead",
        ),
    ),
    (
        "mypy_table",
        "rule_45_stub_exemptions",
        ("rule 45: demo: pyproject.toml declares a per-module [tool.mypy] table",),
    ),
)


@pytest.mark.parametrize(
    ("case", "detector", "expected"),
    EXACT_FINDINGS,
    ids=[f"{case}-{detector}" for case, detector, _ in EXACT_FINDINGS],
)
def test_detector_findings_are_exact_and_ordered(
    case: str, detector: str, expected: tuple[str, ...]
) -> None:
    corpus = CASE_BUILDERS[case]()
    assert getattr(rules_misc, detector)(corpus) == list(expected)
