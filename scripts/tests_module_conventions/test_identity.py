"""Control cases for the identity module-convention rules."""

from __future__ import annotations

import copy
from dataclasses import replace

import pytest

from scripts import check_module_conventions as checker
from scripts.module_conventions.rules_identity import RULE_37_ALLOWED_STRING_SITES
from scripts.tests_module_conventions._support import (
    _corpus,
    _golden_module,
    _violations,
    _with_files,
    _with_option,
)


def test_identity_names_control() -> None:
    module = _golden_module()
    broken = _with_files(module, apps=module.files["apps.py"].replace("label", "labels"))
    assert _violations(checker.rule_2_identity_names, broken)
    assert _violations(checker.rule_2_identity_names, module) == []


def test_identity_name_controls() -> None:
    """The remaining identity-name diagnostics stay with the rule's behavior tests."""
    module = _golden_module()
    renamed = _with_files(
        module,
        urls=module.files["urls.py"].replace(
            'app_name = "quickscale_demo"', 'app_name = "demo_app"'
        ),
    )
    assert any(
        "urls.py app_name is 'demo_app'" in violation
        for violation in _violations(checker.rule_2_identity_names, renamed)
    )
    directory = _with_files(module, **{"templates/other/page.html": "<html></html>\n"})
    assert any(
        "template directory 'other'" in violation
        for violation in _violations(checker.rule_2_identity_names, directory)
    )
    command = _with_files(module, **{"management/commands/run.py": "x = 1\n"})
    assert any(
        "command 'run' lacks the quickscale_demo_ prefix" in violation
        for violation in _violations(checker.rule_2_identity_names, command)
    )
    private_command = _with_files(module, **{"management/commands/_support.py": "seed = 1\n"})
    assert _violations(checker.rule_2_identity_names, private_command) == []
    db_table = _with_files(
        module,
        models=(
            "from django.db import models\n\n\n"
            "class Widget(models.Model):\n"
            "    class Meta:\n        db_table = 'widgets'\n"
        ),
    )
    assert any(
        "models.py sets db_table on Meta" in violation
        for violation in _violations(checker.rule_2_identity_names, db_table)
    )


def test_identity_accepts_single_quoted_literals() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        apps=module.files["apps.py"]
        .replace('"quickscale_modules_demo"', "'quickscale_modules_demo'")
        .replace('"quickscale_demo"', "'quickscale_demo'"),
        urls=module.files["urls.py"].replace('"quickscale_demo"', "'quickscale_demo'"),
    )
    assert _violations(checker.rule_2_identity_names, broken) == []


def test_py_typed_control() -> None:
    module = _golden_module()
    broken = replace(
        module, files={key: value for key, value in module.files.items() if key != "py.typed"}
    )
    assert any(
        "py.typed" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_datetime_now_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views="import datetime\n\n\ndef index():\n    return datetime.datetime.now()\n",
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_timezone_alias_is_not_datetime_now() -> None:
    module = _golden_module()
    good = _with_files(
        module,
        views=(
            "from django.utils import timezone as datetime_clock\n\n\n"
            "def index():\n    return datetime_clock.now()\n"
        ),
    )
    assert _violations(checker.rule_24_small_conventions, good) == []


def test_datetime_alias_controls() -> None:
    module = _golden_module()
    django_alias = _with_files(
        module,
        views=(
            "from django.utils import timezone as datetime\n\n\n"
            "def index():\n    return datetime.now()\n"
        ),
    )
    assert _violations(checker.rule_24_small_conventions, django_alias) == []
    stdlib_alias = _with_files(
        module,
        views="from datetime import datetime as dt\n\n\ndef index():\n    return dt.now()\n",
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, stdlib_alias)
    )
    module_alias = _with_files(
        module,
        views="import datetime as clock\n\n\ndef index():\n    return clock.datetime.now()\n",
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, module_alias)
    )


def test_datetime_scope_local_alias_does_not_mask_module_import() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from datetime import datetime\n\n\n"
            "def index():\n"
            "    return datetime.now()\n\n\n"
            "def other():\n"
            "    from django.utils import timezone as datetime\n"
            "    return datetime.now()\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_datetime_import_order_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from django.utils import timezone as clock\n"
            "from datetime import datetime as clock\n\n\n"
            "class View:\n"
            "    created = clock.now()\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )
    good = _with_files(
        module,
        views=(
            "from datetime import datetime as clock\n"
            "from django.utils import timezone as clock\n\n\n"
            "class View:\n"
            "    created = clock.now()\n"
        ),
    )
    assert _violations(checker.rule_24_small_conventions, good) == []


def test_datetime_call_before_rebinding_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from datetime import datetime as clock\n\n\n"
            "class View:\n"
            "    created = clock.now()\n\n\n"
            "from django.utils import timezone as clock\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_datetime_deferred_function_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from django.utils import timezone as clock\n\n\n"
            "def index():\n"
            "    return clock.now()\n\n\n"
            "from datetime import datetime as clock\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )
    good = _with_files(
        module,
        views=(
            "from datetime import datetime as clock\n\n\n"
            "def index():\n"
            "    return clock.now()\n\n\n"
            "from django.utils import timezone as clock\n"
        ),
    )
    assert _violations(checker.rule_24_small_conventions, good) == []


def test_datetime_compound_import_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "if True:\n"
            "    from datetime import datetime as clock\n\n\n"
            "def index():\n"
            "    return clock.now()\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )
    function_scope = _with_files(
        module,
        views=(
            "def index():\n"
            "    if True:\n"
            "        from datetime import datetime as clock\n"
            "    return clock.now()\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, function_scope)
    )


def test_datetime_unreachable_compound_import_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from datetime import datetime as clock\n\n"
            "if False:\n"
            "    from django.utils import timezone as clock\n\n\n"
            "def index():\n"
            "    return clock.now()\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_datetime_compound_call_before_rebind_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from datetime import datetime as clock\n\n"
            "if True:\n"
            "    created = clock.now()\n"
            "    from django.utils import timezone as clock\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_datetime_nested_function_closure_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from django.utils import timezone as clock\n\n\n"
            "def outer():\n"
            "    from datetime import datetime as clock\n\n"
            "    def inner():\n"
            "        return clock.now()\n\n"
            "    return inner()\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )
    good = _with_files(
        module,
        views=(
            "from datetime import datetime as clock\n\n\n"
            "def outer():\n"
            "    from django.utils import timezone as clock\n\n"
            "    def inner():\n"
            "        return clock.now()\n\n"
            "    return inner()\n"
        ),
    )
    assert _violations(checker.rule_24_small_conventions, good) == []


def test_datetime_while_false_import_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from datetime import datetime as clock\n\n"
            "while False:\n"
            "    from django.utils import timezone as clock\n\n\n"
            "def index():\n"
            "    return clock.now()\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_datetime_uncertain_branch_import_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from datetime import datetime as clock\n\n"
            "flag = False\n"
            "if flag:\n"
            "    from django.utils import timezone as clock\n\n\n"
            "def index():\n"
            "    return clock.now()\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_datetime_uncertain_branch_stdlib_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from django.utils import timezone as clock\n\n"
            "flag = True\n"
            "if flag:\n"
            "    from datetime import datetime as clock\n\n\n"
            "def index():\n"
            "    return clock.now()\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_datetime_class_while_false_positive() -> None:
    module = _golden_module()
    good = _with_files(
        module,
        views=(
            "from django.utils import timezone as clock\n\n\n"
            "class View:\n"
            "    while False:\n"
            "        from datetime import datetime as clock\n\n"
            "    created = clock.now()\n"
        ),
    )
    assert _violations(checker.rule_24_small_conventions, good) == []


def test_datetime_closure_after_definition_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from django.utils import timezone as clock\n\n\n"
            "def outer():\n"
            "    def inner():\n"
            "        return clock.now()\n\n"
            "    from datetime import datetime as clock\n"
            "    return inner()\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )
    good = _with_files(
        module,
        views=(
            "from datetime import datetime as clock\n\n\n"
            "def outer():\n"
            "    def inner():\n"
            "        return clock.now()\n\n"
            "    from django.utils import timezone as clock\n"
            "    return inner()\n"
        ),
    )
    assert _violations(checker.rule_24_small_conventions, good) == []


def test_datetime_class_body_call_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from datetime import datetime as clock\n\n\nclass View:\n    created = clock.now()\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_datetime_class_body_compound_call_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from datetime import datetime as clock\n\n\n"
            "class View:\n"
            "    if True:\n"
            "        created = clock.now()\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_datetime_class_body_timezone_positive() -> None:
    module = _golden_module()
    good = _with_files(
        module,
        views=(
            "from django.utils import timezone as clock\n\n\n"
            "class View:\n"
            "    created = clock.now()\n"
        ),
    )
    assert _violations(checker.rule_24_small_conventions, good) == []


def test_datetime_class_compound_method_scope() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from datetime import datetime as clock\n\n\n"
            "class View:\n"
            "    from django.utils import timezone as clock\n\n"
            "    if True:\n"
            "        def index(self):\n"
            "            return clock.now()\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_datetime_class_compound_method_accepts_enclosing_timezone() -> None:
    module = _golden_module()
    good = _with_files(
        module,
        views=(
            "from django.utils import timezone as clock\n\n\n"
            "class View:\n"
            "    from datetime import datetime as clock\n\n"
            "    if True:\n"
            "        def index(self):\n"
            "            return clock.now()\n"
        ),
    )
    assert _violations(checker.rule_24_small_conventions, good) == []


def test_datetime_method_default_uses_class_scope() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from django.utils import timezone as clock\n\n\n"
            "class View:\n"
            "    from datetime import datetime as clock\n\n"
            "    def index(self, now=clock.now()):\n"
            "        return now\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_datetime_method_default_accepts_class_timezone() -> None:
    module = _golden_module()
    good = _with_files(
        module,
        views=(
            "from datetime import datetime as clock\n\n\n"
            "class View:\n"
            "    from django.utils import timezone as clock\n\n"
            "    def index(self, now=clock.now()):\n"
            "        return now\n"
        ),
    )
    assert _violations(checker.rule_24_small_conventions, good) == []


def test_datetime_class_scope_does_not_leak_into_methods() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from datetime import datetime\n\n\n"
            "class View:\n"
            "    from django.utils import timezone as datetime\n\n"
            "    def index(self):\n"
            "        return datetime.now()\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_datetime_default_argument_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from datetime import datetime\n\n\ndef index(now=datetime.now()):\n    return now\n"
        ),
    )
    assert any(
        "datetime.now" in violation
        for violation in _violations(checker.rule_24_small_conventions, broken)
    )


def test_datetime_default_argument_accepts_timezone() -> None:
    module = _golden_module()
    good = _with_files(
        module,
        views=(
            "from django.utils import timezone\n\n\n"
            "def index(now=timezone.now()):\n"
            "    return now\n"
        ),
    )
    assert _violations(checker.rule_24_small_conventions, good) == []


def test_cache_key_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from django.core.cache import cache\n\n"
            "WIDGET_CACHE_KEY = 'widgets:all'\n\n"
            "def index():\n    cache.set('other:key', 1)\n"
        ),
    )
    violations = _violations(checker.rule_24_small_conventions, broken)
    assert any("WIDGET_CACHE_KEY lacks the quickscale_demo: stem" in item for item in violations)
    assert any("'other:key' lacks the module prefix" in item for item in violations)


def test_test_name_control() -> None:
    module = _golden_module()
    docstring = '"""SA999 widget behaviour."""\n\n\ndef test_widget():\n    pass\n'
    broken = replace(module, tests={**module.tests, "test_widget.py": docstring})
    assert _violations(checker.rule_29_test_names, broken)
    comment = "# SA999 legacy reason\ndef test_widget():\n    pass\n"
    commented = replace(module, tests={**module.tests, "test_widget.py": comment})
    assert _violations(checker.rule_29_test_names, commented)
    identifier = "class TestWidgetSA999:\n    pass\n"
    named = replace(module, tests={**module.tests, "test_widget.py": identifier})
    assert any(
        "identifier carries a ticket id" in violation
        for violation in _violations(checker.rule_29_test_names, named)
    )
    fixture = "@pytest.fixture\ndef _sa999_fixture():\n    return 1\n"
    conftest = replace(module, tests={**module.tests, "conftest.py": fixture})
    assert any(
        "identifier carries a ticket id" in violation
        for violation in _violations(checker.rule_29_test_names, conftest)
    )
    literal = "VALUE = 'sa999-widget'\n"
    text = replace(module, tests={**module.tests, "test_widget.py": literal})
    assert any(
        "string carries a ticket id" in violation
        for violation in _violations(checker.rule_29_test_names, text)
    )
    clean = "class TestWidget:\n    pass\n\n\nVALUE = 'usa42'\n"
    accepted = replace(module, tests={**module.tests, "test_widget.py": clean})
    assert _violations(checker.rule_29_test_names, accepted) == []
    ordinary = "class TestWidgetAA999:\n    pass\n"
    worded = replace(module, tests={**module.tests, "test_widget.py": ordinary})
    assert _violations(checker.rule_29_test_names, worded) == []


def test_shared_stem_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "def _lock_key(value):\n"
            "    return f'widget:lock:{value}'\n\n"
            "FUNC_NAME = 'widget_equality'\n"
        ),
    )
    violations = _violations(checker.rule_33_shared_stems, broken)
    assert any("advisory-lock key" in violation for violation in violations)
    assert any("database function" in violation for violation in violations)


def test_session_key_stem_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views="DEMO_SESSION_KEY = 'quickscale_modules_demo.demo_state'\n",
    )
    assert any(
        "session key" in violation
        for violation in _violations(checker.rule_33_shared_stems, broken)
    )
    prefixed = _with_files(module, views="DEMO_SESSION_KEY = 'quickscale_demo:demo_state'\n")
    assert _violations(checker.rule_33_shared_stems, prefixed) == []
    literal = _with_files(
        module,
        views="def index(request):\n    request.session['demokey'] = 'x'\n",
    )
    assert any(
        "session key" in violation
        for violation in _violations(checker.rule_33_shared_stems, literal)
    )
    literal_prefixed = _with_files(
        module,
        views=(
            "def index(request):\n"
            "    request.session['quickscale_demo:state'] = 'x'\n"
            "    return request.session.get('quickscale_demo:state')\n"
        ),
    )
    assert _violations(checker.rule_33_shared_stems, literal_prefixed) == []


def test_ticket_filename_control() -> None:
    module = _golden_module()
    broken = replace(
        module,
        tests={
            "settings.py": module.tests["settings.py"],
            "test_SA999_widget.py": '"""Widget."""\n',
        },
    )
    assert any(
        "ticket id" in violation for violation in _violations(checker.rule_29_test_names, broken)
    )


def test_name_reference_controls() -> None:
    orgs = _golden_module("orgs")
    assert _violations(checker.rule_34_name_references, orgs) == []
    upward = _with_files(
        orgs,
        services=(
            "from django.apps import apps\n\nPLAN = apps.get_model('quickscale_billing', 'Plan')\n"
        ),
    )
    assert any(
        "references billing by name upward" in violation
        for violation in _violations(checker.rule_34_name_references, upward)
    )
    namespace = _with_files(
        orgs,
        services=(
            "from django.urls import reverse\n\nURL = reverse('quickscale_billing:pricing')\n"
        ),
    )
    assert any(
        "references billing by name upward" in violation
        for violation in _violations(checker.rule_34_name_references, namespace)
    )
    label_prefix = _with_files(orgs, services="LABEL = 'quickscale_billing_'\n")
    assert any(
        "references billing by name upward" in violation
        for violation in _violations(checker.rule_34_name_references, label_prefix)
    )
    lookalike = _with_files(orgs, services="LABEL = 'quickscale_billingx'\n")
    assert _violations(checker.rule_34_name_references, lookalike) == []
    downward = _with_files(
        _golden_module("blog"),
        **{
            "services.py": (
                "from django.apps import apps\n\n"
                'X = apps.is_installed("quickscale_modules_storage")\n'
            )
        },
    )
    assert _violations(checker.rule_34_name_references, downward) == []
    self_reference = _with_files(
        orgs,
        services=(
            "from importlib import import_module\n\n"
            "mod = import_module('quickscale_modules_orgs.checks')\n"
        ),
    )
    assert _violations(checker.rule_34_name_references, self_reference) == []
    migration = _with_files(
        orgs,
        **{
            "migrations/0002_extra.py": (
                "from django.apps import apps\n\n"
                "PLAN = apps.get_model('quickscale_billing', 'Plan')\n"
            )
        },
    )
    assert _violations(checker.rule_34_name_references, migration) == []
    service_migration = _with_files(
        orgs,
        **{
            "migrations/0003_extra.py": (
                "from importlib import import_module\n\n"
                "mod = import_module('quickscale_modules_billing.services')\n"
            )
        },
    )
    assert any(
        "references billing by name upward" in violation
        for violation in _violations(checker.rule_34_name_references, service_migration)
    )
    app_config_migration = _with_files(
        orgs,
        **{
            "migrations/0004_extra.py": (
                "from django.apps import apps\n\n"
                "config = apps.get_app_config('quickscale_billing')\n"
            )
        },
    )
    assert any(
        "references billing by name upward" in violation
        for violation in _violations(checker.rule_34_name_references, app_config_migration)
    )
    keyword_migration = _with_files(
        orgs,
        **{
            "migrations/0005_extra.py": (
                "from django.apps import apps\n\n"
                "PLAN = apps.get_model(app_label='quickscale_billing', model_name='Plan')\n"
            )
        },
    )
    assert _violations(checker.rule_34_name_references, keyword_migration) == []
    annotated_dependencies = _with_files(
        orgs,
        **{
            "migrations/0006_extra.py": (
                "dependencies: list[tuple[str, str]] = [('quickscale_billing', '0001_initial')]\n"
            )
        },
    )
    assert _violations(checker.rule_34_name_references, annotated_dependencies) == []
    notifications = _with_files(
        _golden_module("notifications"),
        services=(
            'from django.apps import apps\n\nX = apps.is_installed("quickscale_modules_orgs")\n'
        ),
    )
    orgs_reference = _with_files(
        orgs,
        services=(
            "from django.apps import apps\n\n"
            'X = apps.is_installed("quickscale_modules_notifications")\n'
        ),
    )
    assert any(
        "cycle" in violation
        for violation in _violations(checker.rule_34_name_references, orgs_reference, notifications)
    )


def test_package_file_name_controls() -> None:
    module = _golden_module()
    assert _violations(checker.rule_28_file_names, module) == []
    extra = _with_files(module, **{"utils.py": "def helper():\n    return None\n"})
    assert any(
        "utils.py is not an allowed package file name" in violation
        for violation in _violations(checker.rule_28_file_names, extra)
    )
    private = _with_files(module, **{"_utils.py": "def helper():\n    return None\n"})
    assert _violations(checker.rule_28_file_names, private) == []
    events = _with_files(module, **{"events.py": 'PAGEVIEW = "$pageview"\n'})
    assert any(
        "events.py is not an allowed package file name" in violation
        for violation in _violations(checker.rule_28_file_names, events)
    )
    markdownx = _with_files(
        _golden_module("storage"), **{"markdownx_urls.py": "urlpatterns = []\n"}
    )
    assert _violations(checker.rule_28_file_names, markdownx) == []
    demo_markdownx = _with_files(module, **{"markdownx_urls.py": "urlpatterns = []\n"})
    assert any(
        "markdownx_urls.py is not an allowed package file name" in violation
        for violation in _violations(checker.rule_28_file_names, demo_markdownx)
    )


def test_private_facade_log_channel_controls() -> None:
    module = _golden_module()
    private_logger = "import logging\n\nlogger = logging.getLogger(__name__)\n"
    facade = _with_files(
        module,
        views="from ._helpers import helper\n",
        **{"_helpers.py": private_logger},
    )
    violations = _violations(checker.rule_28_file_names, facade)
    assert any(
        "_helpers.py" in violation and "getLogger(__name__)" in violation
        for violation in violations
    ), violations
    absolute = _with_files(
        module,
        views="from quickscale_modules_demo._helpers import helper\n",
        **{"_helpers.py": private_logger},
    )
    assert any(
        "_helpers.py" in violation
        for violation in _violations(checker.rule_28_file_names, absolute)
    )
    package_root = _with_files(
        module,
        views="from quickscale_modules_demo import _helpers\n",
        **{"_helpers.py": private_logger},
    )
    assert any(
        "_helpers.py" in violation
        for violation in _violations(checker.rule_28_file_names, package_root)
    )
    relative_root = _with_files(
        module,
        views="from . import _helpers\n",
        **{"_helpers.py": private_logger},
    )
    assert any(
        "_helpers.py" in violation
        for violation in _violations(checker.rule_28_file_names, relative_root)
    )
    facade_channel = _with_files(
        facade,
        **{
            "_helpers.py": 'import logging\n\nlogger = logging.getLogger("quickscale_demo.views")\n'
        },
    )
    assert _violations(checker.rule_28_file_names, facade_channel) == []
    orphan = _with_files(module, **{"_helpers.py": private_logger})
    assert _violations(checker.rule_28_file_names, orphan) == []
    private_only = _with_files(
        module,
        **{
            "_other.py": "from ._helpers import helper\n",
            "_helpers.py": private_logger,
        },
    )
    assert _violations(checker.rule_28_file_names, private_only) == []


def test_module_list_controls() -> None:
    corpus = _corpus(
        _golden_module("alpha"),
        _golden_module("beta"),
        _golden_module("gamma"),
    )
    assert checker.rule_37_module_lists(corpus) == []
    core_literal = replace(
        corpus,
        core_files={"contracts/registry.py": "REGISTRY = ('alpha', 'beta', 'gamma')\n"},
    )
    assert any(
        "literal REGISTRY lists 3 module names" in violation
        for violation in checker.rule_37_module_lists(core_literal)
    )
    cli_literal = replace(
        corpus,
        cli_files={"commands/registry.py": "SETTINGS = {'alpha': 1, 'beta': 2, 'gamma': 3}\n"},
    )
    assert any(
        "literal SETTINGS lists 3 module names" in violation
        for violation in checker.rule_37_module_lists(cli_literal)
    )
    short_cli_literal = replace(
        _corpus(_golden_module("alpha"), _golden_module("beta")),
        cli_files={"commands/other.py": "NAMES = ['alpha', 'beta']\n"},
    )
    assert any(
        "literal NAMES lists 2 module names: alpha, beta" in violation
        for violation in checker.rule_37_module_lists(short_cli_literal)
    )
    script_literal = replace(
        corpus,
        script_files={"other.py": "NAMES = ['alpha', 'beta', 'gamma']\n"},
    )
    assert any(
        "literal NAMES lists 3 module names" in violation
        for violation in checker.rule_37_module_lists(script_literal)
    )
    script_test = replace(
        corpus,
        script_files={"test_helper.py": "NAMES = ['alpha', 'beta', 'gamma']\n"},
    )
    assert checker.rule_37_module_lists(script_test) == []
    catalog = replace(
        corpus,
        core_files={"contracts/module_catalog.py": "MODULE_CATALOG = ('alpha', 'beta', 'gamma')\n"},
    )
    assert checker.rule_37_module_lists(catalog) == []
    harness = replace(
        corpus,
        script_files={
            "check_module_conventions.py": "MODULE_LAYERS = {'alpha': 1, 'beta': 2, 'gamma': 3}\n"
        },
    )
    assert checker.rule_37_module_lists(harness) == []
    registry = replace(
        corpus,
        cli_files={
            "commands/registry.py": (
                "ENTRIES = [\n"
                "    Entry(name='alpha'),\n"
                "    Entry(name='beta'),\n"
                "    Entry(name='gamma'),\n"
                "]\n"
            )
        },
    )
    assert any(
        "literal ENTRIES lists 3 module names" in violation
        for violation in checker.rule_37_module_lists(registry)
    )
    small_registry = replace(
        corpus,
        cli_files={"commands/small_registry.py": "MODULES = ['alpha', 'beta']\n"},
    )
    assert any(
        "literal MODULES lists 2 module names" in violation
        for violation in checker.rule_37_module_lists(small_registry)
    )
    singleton = replace(
        corpus,
        cli_files={"commands/singleton.py": "MODULES = ['alpha']\n"},
    )
    assert any(
        "literal MODULES lists 1 module name" in violation
        for violation in checker.rule_37_module_lists(singleton)
    )
    exclusion = replace(
        corpus,
        core_files={"runtime/seam.py": "_NON_SEAM_MODULES = frozenset({'alpha'})\n"},
    )
    assert checker.rule_37_module_lists(exclusion) == []
    returned = replace(
        corpus,
        cli_files={"commands/returned.py": "def get_modules():\n    return ['alpha']\n"},
    )
    assert any(
        "literal return:get_modules lists 1 module name" in violation
        for violation in checker.rule_37_module_lists(returned)
    )
    presentation = replace(
        corpus,
        core_files={
            "apply/steps/env_sync.py": (
                "ENV_EXAMPLE_MODULE_SPECS = (\n"
                "    Spec(module='alpha'),\n"
                "    Spec(module='beta'),\n"
                "    Spec(module='gamma'),\n"
                ")\n"
            ),
            "runtime/urls.py": (
                "_TEMPLATE_MODULE_URLS = (\n"
                "    ('alpha', 'a', 'b'),\n"
                "    ('beta', 'a', 'b'),\n"
                "    ('gamma', 'a', 'b'),\n"
                ")\n"
            ),
        },
    )
    assert checker.rule_37_module_lists(presentation) == []


def test_module_knowledge_branch_and_constant_controls() -> None:
    corpus = _corpus(_golden_module("alpha"), _golden_module("beta"))
    branch = replace(
        corpus,
        cli_files={
            "commands/select.py": "def pick(module_name):\n    return module_name == 'alpha'\n"
        },
    )
    assert any(
        "branches on module name 'alpha'" in violation
        for violation in checker.rule_37_module_lists(branch)
    )
    attribute = replace(
        corpus,
        cli_files={"commands/select.py": "def pick(entry):\n    return entry.name == 'beta'\n"},
    )
    assert any(
        "branches on module name 'beta'" in violation
        for violation in checker.rule_37_module_lists(attribute)
    )
    membership = replace(
        _corpus(_golden_module("billing")),
        cli_files={
            "commands/select.py": (
                "def enabled(modules):\n"
                "    if 'billing' in modules:\n"
                "        return True\n"
                "    return False\n"
            )
        },
    )
    assert any(
        "branches on module name 'billing': 'billing' in modules" in violation
        for violation in checker.rule_37_module_lists(membership)
    )
    non_membership = replace(
        corpus,
        cli_files={"commands/select.py": "def pick(modules):\n    return 'beta' not in modules\n"},
    )
    assert any(
        "branches on module name 'beta': 'beta' not in modules" in violation
        for violation in checker.rule_37_module_lists(non_membership)
    )
    lookup = replace(
        corpus,
        cli_files={"commands/select.py": "def pick(modules):\n    return modules.get('alpha')\n"},
    )
    assert any(
        "branches on module name 'alpha': modules.get('alpha')" in violation
        for violation in checker.rule_37_module_lists(lookup)
    )
    module_subscript = replace(
        corpus,
        cli_files={"commands/select.py": "def pick(modules):\n    return modules['beta']\n"},
    )
    assert any(
        "branches on module name 'beta': modules['beta']" in violation
        for violation in checker.rule_37_module_lists(module_subscript)
    )
    subscript = replace(
        corpus,
        cli_files={"commands/select.py": "def pick(entry):\n    return entry['name'] == 'alpha'\n"},
    )
    assert any(
        "branches on module name 'alpha'" in violation
        for violation in checker.rule_37_module_lists(subscript)
    )
    call = replace(
        corpus,
        cli_files={
            "commands/select.py": "def pick(entry):\n    return entry.get('name') == 'beta'\n"
        },
    )
    assert any(
        "branches on module name 'beta'" in violation
        for violation in checker.rule_37_module_lists(call)
    )
    constant = replace(corpus, cli_files={"commands/const.py": "ALPHA_STATE = 'x'\n"})
    assert any(
        "module-prefixed constant ALPHA_STATE" in violation
        for violation in checker.rule_37_module_lists(constant)
    )
    other_file_constant = replace(
        corpus, core_files={"contracts/registry.py": "ALPHA_STATE = 'x'\n"}
    )
    assert any(
        "module-prefixed constant ALPHA_STATE" in violation
        for violation in checker.rule_37_module_lists(other_file_constant)
    )
    script_branch = replace(
        corpus,
        script_files={"other.py": "def pick(module_name):\n    return module_name == 'alpha'\n"},
    )
    assert checker.rule_37_module_lists(script_branch) == []
    storage = replace(
        _corpus(_golden_module("storage")),
        cli_files={
            "utils/_dependency_io.py": (
                "def skip(module_name):\n    return module_name != 'storage'\n"
            )
        },
    )
    assert checker.rule_37_module_lists(storage) == []
    social = replace(
        _corpus(_golden_module("social")),
        core_files={"manifest/social_manifest.py": "SOCIAL_STATUS_ENABLED = 'enabled'\n"},
    )
    assert checker.rule_37_module_lists(social) == []
    operator_text = replace(
        _corpus(_golden_module("backups")),
        cli_files={
            "commands/_finalize.py": (
                "def next_steps(modules):\n"
                "    if 'backups' in modules:\n"
                "        return modules['backups']\n"
                "    return None\n"
            )
        },
    )
    assert checker.rule_37_module_lists(operator_text) == []
    runtime_lookup = replace(
        _corpus(_golden_module("backups")),
        cli_files={
            "commands/_runtime.py": (
                "def gitignore(config):\n    return config.modules.get('backups')\n"
            )
        },
    )
    assert checker.rule_37_module_lists(runtime_lookup) == []
    media_descriptor = replace(
        _corpus(_golden_module("storage")),
        core_files={
            "dr_engine/_media_transfer.py": "def copy(runtime):\n    return runtime['storage']\n"
        },
    )
    assert checker.rule_37_module_lists(media_descriptor) == []


def test_string_form_module_name_controls() -> None:
    """Rule 37 reads module identities in core and kit strings."""
    corpus = _corpus(
        _golden_module("alpha"),
        _golden_module("backups"),
        _golden_module("orgs"),
    )
    package = replace(
        corpus,
        core_files={
            "dr_engine/_probe.py": (
                "from importlib import import_module\n\n"
                '_load = import_module("quickscale_modules_alpha.services")\n'
            )
        },
    )
    assert any(
        "names module 'alpha' in a string: quickscale_modules_alpha" in violation
        for violation in checker.rule_37_module_lists(package)
    )
    settings_read = replace(
        corpus,
        core_files={"runtime/_probe.py": 'X = getattr(settings, "QS_BACKUPS_ENABLED", False)\n'},
    )
    assert any(
        "names module 'backups' in a string: QS_BACKUPS_ENABLED" in violation
        for violation in checker.rule_37_module_lists(settings_read)
    )
    environment_read = replace(
        corpus,
        core_files={"dr_engine/recovery.py": 'X = os.getenv("QS_BACKUPS_ALLOW_RESTORE", "")\n'},
    )
    assert any(
        "names module 'backups' in a string: QS_BACKUPS_ALLOW_RESTORE" in violation
        for violation in checker.rule_37_module_lists(environment_read)
    )
    install_check = replace(
        corpus,
        core_files={"runtime/purge_probe.py": 'X = apps.is_installed("quickscale_modules_orgs")\n'},
    )
    assert any(
        "names module 'orgs' in a string: quickscale_modules_orgs" in violation
        for violation in checker.rule_37_module_lists(install_check)
    )
    template_path = replace(
        corpus,
        core_files={"dr_engine/_probe.py": '_BANNER = "quickscale_orgs/_debug_banner.html"\n'},
    )
    assert any(
        "names module 'orgs' in a string: quickscale_orgs/" in violation
        for violation in checker.rule_37_module_lists(template_path)
    )
    app_label = replace(
        corpus,
        core_files={"dr_engine/_probe.py": '_LABEL = "quickscale_orgs"\n'},
    )
    assert any(
        "names module 'orgs' in a string: quickscale_orgs" in violation
        for violation in checker.rule_37_module_lists(app_label)
    )
    kit = replace(
        corpus,
        product_files={
            **corpus.product_files,
            "quickscale_ui/src/quickscale_ui/templatetags/_probe.py": (
                '_APP = "quickscale_modules_alpha"\n'
            ),
        },
    )
    assert any(
        "rule 37: kit/templatetags/_probe.py:1 names module 'alpha' in a string" in violation
        for violation in checker.rule_37_module_lists(kit)
    )
    docstring = replace(
        corpus,
        core_files={"dr_engine/_probe.py": '"""The quickscale_modules_alpha package."""\n'},
    )
    assert checker.rule_37_module_lists(docstring) == []
    core_owned = replace(
        corpus,
        core_files={
            "runtime/_probe.py": (
                'X = getattr(settings, "QS_PUBLIC_CACHING", False)\n'
                'Y = os.getenv("QS_SKIP_POETRY_LOCK")\n'
            )
        },
    )
    assert checker.rule_37_module_lists(core_owned) == []
    accepted = replace(
        corpus,
        core_files={
            "runtime/urls.py": "_TEMPLATE_MODULE_URLS = (('alpha', 'a', 'b'),)\n",
            "contracts/module_options.py": (
                'def gate(name):\n    return name == "QS_BACKUPS_ALLOW_RESTORE"\n'
            ),
        },
        product_files={
            **corpus.product_files,
            "quickscale_ui/src/quickscale_ui/templatetags/_shell.py": (
                '_ORGS_APP = "quickscale_modules_orgs"\n'
                '_BANNER = "quickscale_orgs/_debug_banner.html"\n'
            ),
        },
    )
    assert checker.rule_37_module_lists(accepted) == []


def test_rule_37_cross_database_source_site_is_listed(monkeypatch) -> None:
    """The source-history site is listed; removing its entry fails the check."""
    from scripts.module_conventions import rules_identity

    corpus = replace(
        _corpus(_golden_module("backups")),
        core_files={
            "dr_engine/_cross_database.py": (
                'SOURCE_DB_URL_ENV_VAR = "QS_BACKUPS_SOURCE_DB_URL"\n'
            ),
            "dr_engine/_connection.py": 'BACKUP_DB_URL_ENV_VAR = "QS_BACKUPS_DB_URL"\n',
        },
    )
    assert checker.rule_37_module_lists(corpus) == []
    without_site = {
        key: site
        for key, site in RULE_37_ALLOWED_STRING_SITES.items()
        if key != ("core", "dr_engine/_cross_database.py", "backups")
    }
    monkeypatch.setattr(rules_identity, "RULE_37_ALLOWED_STRING_SITES", without_site)
    findings = checker.rule_37_module_lists(corpus)
    assert any(
        "dr_engine/_cross_database.py" in finding
        and "names module 'backups' in a string: QS_BACKUPS_SOURCE_DB_URL" in finding
        for finding in findings
    )


def test_rule_37_string_sites_state_reason_trigger_and_fix() -> None:
    """Every string-form exception records why, when it retires, and its fix."""
    assert RULE_37_ALLOWED_STRING_SITES
    for key, site in RULE_37_ALLOWED_STRING_SITES.items():
        assert site.reason.strip(), key
        assert site.trigger.strip(), key
        assert site.fix.strip(), key


def test_rule_37_incomplete_string_site_fails_the_check(monkeypatch) -> None:
    """The convention entrypoint fails an exception missing its metadata."""
    from scripts.module_conventions import rules_identity

    incomplete = {
        ("core", "runtime/_probe.py", "alpha"): rules_identity.Rule37Site(
            reason="", trigger="SA999", fix="move it"
        )
    }
    monkeypatch.setattr(rules_identity, "RULE_37_ALLOWED_STRING_SITES", incomplete)
    findings = checker.rule_37_module_lists(_corpus(_golden_module("alpha")))
    assert any("exception for 'alpha' omits reason" in finding for finding in findings)


def test_module_list_template_control() -> None:
    """A module enumeration in a generator `.j2` file fails rule 37 (gap 13)."""
    corpus = _corpus(
        _golden_module("alpha"),
        _golden_module("beta"),
        _golden_module("gamma"),
    )
    template_literal = replace(
        corpus,
        core_files={
            "generator/templates/project_name/sample.j2": (
                "{% for m in ['alpha', 'beta'] %}{{ m }}{% endfor %}\n"
            )
        },
    )
    assert any(
        "literal <template literal> lists 2 module names: alpha, beta" in violation
        for violation in checker.rule_37_module_lists(template_literal)
    )
    template_alternation = replace(
        corpus,
        core_files={
            "generator/templates/project_name/sample.j2": ('re_path(r"^(alpha|beta)/?$", view)\n')
        },
    )
    assert any(
        "literal <template alternation:alpha|beta> lists 2 module names: alpha, beta" in violation
        for violation in checker.rule_37_module_lists(template_alternation)
    )
    non_capturing_alternation = replace(
        corpus,
        core_files={
            "generator/templates/project_name/sample.j2": ('re_path(r"^(?:alpha|beta)/?$", view)\n')
        },
    )
    assert any(
        "literal <template alternation:alpha|beta> lists 2 module names: alpha, beta" in violation
        for violation in checker.rule_37_module_lists(non_capturing_alternation)
    )
    # The exception is bound to the approved orgs reservation, not to every
    # alternation in the host URL template: an unrelated alternation there is
    # still rejected.
    unrelated_alternation = replace(
        corpus,
        core_files={
            "generator/templates/project_name/urls.py.j2": ('re_path(r"^(alpha|beta)/?$", view)\n')
        },
    )
    assert any(
        "lists 2 module names: alpha, beta" in violation
        for violation in checker.rule_37_module_lists(unrelated_alternation)
    )
    # The runtime URLconf's template-URL table and host route alternation are
    # the theme seam's route knowledge and are allowlisted; an equivalent
    # table or alternation anywhere else is not.
    runtime_table = replace(
        corpus,
        core_files={
            "runtime/urls.py": (
                "_TEMPLATE_MODULE_URLS: tuple[tuple[str, str, str], ...] = (\n"
                '    ("alpha", "quickscale_alpha:index", "quickscale_alpha:dashboard"),\n'
                ")\n"
            )
        },
    )
    assert checker.rule_37_module_lists(runtime_table) == []
    other_table = replace(
        corpus,
        core_files={
            "runtime/other.py": (
                "MODULE_URLS: tuple[tuple[str, str, str], ...] = (\n"
                '    ("alpha", "quickscale_alpha:index", "quickscale_alpha:dashboard"),\n'
                ")\n"
            )
        },
    )
    assert any(
        "lists 1 module name" in violation
        for violation in checker.rule_37_module_lists(other_table)
    )
    route_corpus = _corpus(_golden_module("blog"), _golden_module("listings"))
    runtime_alternation = replace(
        route_corpus,
        core_files={
            "runtime/urls.py": (
                "_TEMPLATE_MODULE_URLS = (('blog', 'a', 'b'), ('listings', 'a', 'b'))\n"
            )
        },
    )
    assert checker.rule_37_module_lists(runtime_alternation) == []
    other_alternation = replace(
        route_corpus,
        core_files={"runtime/other.py": ("PATTERNS = [re_path(r'^(blog|listings)/?$', view)]\n")},
    )
    assert any(
        "string alternation:blog|listings" in violation
        for violation in checker.rule_37_module_lists(other_alternation)
    )


def test_single_name_template_branch_and_constant_control() -> None:
    """A single module name in a core template fails rule 37."""
    corpus = _corpus(_golden_module("alpha"), _golden_module("beta"))
    branch = replace(
        corpus,
        core_files={
            "generator/templates/project_name/admin.html.j2": (
                '{% if app_label == "alpha" %}x{% endif %}\n'
            )
        },
    )
    assert any(
        "branches on module name 'alpha' in a template" in violation
        for violation in checker.rule_37_module_lists(branch)
    )
    membership = replace(
        corpus,
        core_files={
            "generator/templates/project_name/workflow.yml.j2": (
                '{% if selected_modules is none or "beta" in selected_modules %}x{% endif %}\n'
            )
        },
    )
    assert any(
        "branches on module name 'beta' in a template" in violation
        for violation in checker.rule_37_module_lists(membership)
    )
    constant = replace(
        corpus,
        core_files={
            "generator/templates/project_name/settings/base.py.j2": (
                'SECRET = globals().get("QUICKSCALE_ALPHA_WEBHOOK_SECRET")\n'
            )
        },
    )
    assert any(
        "declares module-prefixed template constant QUICKSCALE_ALPHA_WEBHOOK_SECRET" in violation
        for violation in checker.rule_37_module_lists(constant)
    )
    # Derived discovery and non-module core tokens are the passing controls.
    derived = replace(
        corpus,
        core_files={
            "generator/templates/project_name/admin.html.j2": (
                "{% for module in installed_modules %}{{ module }}{% endfor %}\n"
            )
        },
    )
    assert checker.rule_37_module_lists(derived) == []
    envelope = replace(
        corpus,
        core_files={"generator/templates/project_name/config.j2": ("QS_FRONTEND_ORIGIN=example\n")},
    )
    assert checker.rule_37_module_lists(envelope) == []
    # The theme's declared module surface is the recorded exception.
    theme = replace(
        corpus,
        core_files={
            "generator/templates/themes/showcase_react/templates/index.html.j2": (
                "QS_FRONTEND_ORIGIN\n"
            )
        },
    )
    assert checker.rule_37_module_lists(theme) == []


def test_tests_file_set_control() -> None:
    module = _golden_module()
    disallowed = replace(module, tests={**module.tests, "helpers.py": "VALUE = 1\n"})
    assert any(
        "outside rule 29" in violation
        for violation in _violations(checker.rule_29_test_names, disallowed)
    )
    allowed = replace(
        module,
        tests={
            **module.tests,
            "_helpers.py": "VALUE = 1\n",
            "templates/base.html": "x\n",
        },
    )
    assert _violations(checker.rule_29_test_names, allowed) == []


def test_shipped_source_ticket_control() -> None:
    module = _golden_module()
    broken = _with_files(module, models=module.files["models.py"] + "\n# SA999 legacy note\n")
    assert any(
        "in shipped source" in violation
        for violation in _violations(checker.rule_29_test_names, broken)
    )
    phase = _with_files(module, models=module.files["models.py"] + "\n# T9.9 legacy note\n")
    assert any(
        "in shipped source" in violation
        for violation in _violations(checker.rule_29_test_names, phase)
    )


@pytest.mark.parametrize("stamp", ["v0.80.0", "0.80.0"])
def test_shipped_source_release_stamp_control(stamp: str) -> None:
    """Coherence proposal 14: a source message names behaviour, not a release."""
    module = _golden_module()
    broken = _with_files(
        module,
        services=(f'def message() -> str:\n    return "Unsupported since {stamp}."\n'),
    )
    assert any(
        "message carries a release stamp" in violation
        for violation in _violations(checker.rule_29_test_names, broken)
    )
    assert _violations(checker.rule_29_test_names, module) == []


def test_manifest_ticket_control() -> None:
    module = _golden_module()
    broken = replace(module, manifest_text="# Manifest rules (T2.3 Phase 3)\n")
    assert any(
        "module.yml" in violation for violation in _violations(checker.rule_29_test_names, broken)
    )


def test_manifest_description_ticket_control() -> None:
    module = _golden_module()
    option = copy.deepcopy(module.manifest["config"]["mutable"]["backend"])
    option["description"] = "Backend selected by SA999 rollout."
    broken = _with_option(module, "backend", option)
    assert any(
        "description carries a ticket id" in violation
        for violation in _violations(checker.rule_29_test_names, broken)
    )
    assert _violations(checker.rule_29_test_names, module) == []


@pytest.mark.parametrize("stamp", ["v0.80.0", "v0.80", "0.80.0"])
def test_manifest_description_release_stamp_control(stamp: str) -> None:
    module = _golden_module()
    option = copy.deepcopy(module.manifest["config"]["mutable"]["backend"])
    option["description"] = f"Backend selector available since {stamp}."
    broken = _with_option(module, "backend", option)
    assert any(
        "release stamp" in violation
        for violation in _violations(checker.rule_29_test_names, broken)
    )
    assert _violations(checker.rule_29_test_names, module) == []


def test_manifest_contract_vintage_id_is_not_description_prose() -> None:
    module = _golden_module()
    manifest = copy.deepcopy(module.manifest)
    manifest["contract_vintage"] = {
        "id": "sa282-demo-adoption",
        "minimum": "0.87.0",
        "manual_adoption_steps": ["Adopt the demo step."],
    }
    assert _violations(checker.rule_29_test_names, replace(module, manifest=manifest)) == []
