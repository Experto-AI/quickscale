"""
Stem-agnostic control cases for the naming migration.

Every detector accepts a module spelled with today's ``quickscale_`` stems and
the migration target's ``qs_`` stems, while the existing reject controls still
fire on the target spelling.  The broad case runs every registered rule over
the same golden corpus in both spellings; the focused cases exercise the
stem-bearing clauses with a target-spelling corpus and its violation.
"""

from __future__ import annotations

import copy
from dataclasses import replace

import pytest

from scripts import check_module_conventions as checker
from scripts.module_conventions.registry import RULES
from scripts.tests_module_conventions._support import (
    _corpus,
    _golden_module,
    _qs_corpus,
    _qs_module,
    _violations,
    _with_files,
    _with_option,
    _with_pyproject,
)


@pytest.mark.parametrize("rule", RULES, ids=lambda rule: f"rule-{rule.number}")
def test_every_rule_accepts_both_stems(rule) -> None:
    assert rule.detector(_corpus(_golden_module())) == []
    assert rule.detector(_qs_corpus(_golden_module())) == []


def test_rule_1_accepts_qs_settings_and_rejects_a_foreign_prefix() -> None:
    module = _qs_module(_golden_module())
    assert _violations(checker.rule_1_settings_names, module) == []
    enabled = dict(module.manifest["config"]["mutable"]["enabled"])
    enabled["django_setting"] = "QS_OTHER_ENABLED"
    broken = _with_option(module, "enabled", enabled)
    assert any(
        "enabled setting" in violation
        for violation in _violations(checker.rule_1_settings_names, broken)
    )


def test_rule_1_accepts_the_qs_env_var_default_exception() -> None:
    module = _qs_module(_golden_module("backups"))
    option = {
        "type": "string",
        "default": "QS_BACKUPS_REMOTE_ACCESS_KEY_ID",
        "description": "Backups' own remote credential reference.",
        "validation": {},
    }
    accepted = _with_option(module, "remote_access_key_id_env_var", option)
    assert not any(
        "remote_access_key_id_env_var" in violation
        for violation in _violations(checker.rule_1_settings_names, accepted)
    )
    foreign = _with_option(
        module,
        "remote_access_key_id_env_var",
        {**option, "default": "QS_OTHER_REMOTE_ACCESS_KEY_ID"},
    )
    assert any(
        "remote_access_key_id_env_var" in violation and "authorized as" in violation
        for violation in _violations(checker.rule_1_settings_names, foreign)
    )


def test_rule_2_accepts_qs_identity_names_and_rejects_controls() -> None:
    module = _qs_module(_golden_module())
    assert _violations(checker.rule_2_identity_names, module) == []
    label = _with_files(
        module,
        apps=module.files["apps.py"].replace('label = "qs_demo"', 'label = "demo_app"'),
    )
    assert any(
        "apps.py label" in violation
        for violation in _violations(checker.rule_2_identity_names, label)
    )
    command = _with_files(module, **{"management/commands/run.py": "x = 1\n"})
    assert any(
        "command 'run'" in violation
        for violation in _violations(checker.rule_2_identity_names, command)
    )
    template = _with_files(module, **{"templates/other/page.html": "<html></html>\n"})
    assert any(
        "template directory 'other'" in violation
        for violation in _violations(checker.rule_2_identity_names, template)
    )


def test_rule_4_resolves_qs_package_paths() -> None:
    module = _qs_module(_golden_module())
    private = _with_files(module, services="from qs_orgs.models import _private_helper\n")
    corpus = replace(_qs_corpus(_golden_module()), modules=(private,))
    assert any(
        "imports private name '_private_helper' from orgs" in violation
        for violation in checker.rule_4_public_surface(corpus)
    )


def test_rule_5_resolves_qs_imports() -> None:
    orgs = _qs_module(_golden_module("orgs"))
    upward = _with_files(orgs, services="from qs_billing.services import is_enabled\n")
    assert any(
        "imports upward from billing" in violation
        for violation in _violations(checker.rule_5_dependency_direction, upward)
    )


def test_rule_6_recognizes_qs_setting_relists() -> None:
    module = _qs_module(_golden_module())
    broken = _with_files(
        module,
        checks='def check_demo() -> list[str]:\n    return ["QS_DEMO_ENABLED"]\n',
    )
    assert any(
        "names setting QS_DEMO_ENABLED" in violation
        for violation in _violations(checker.rule_6_no_legacy_names, broken)
    )


def test_rule_7_accepts_qs_url_includes_and_rejects_a_foreign_mount() -> None:
    module = _qs_module(_golden_module())
    assert _violations(checker.rule_7_urls, module) == []
    manifest = copy.deepcopy(module.manifest)
    for projection in manifest["derivation"]["wiring_projections"]:
        if projection.get("wiring_field") == "url_includes":
            projection["expression"]["value"] = [["demo/", "qs_other.urls"]]
    foreign = replace(module, manifest=manifest)
    assert any(
        "does not mount" in violation for violation in _violations(checker.rule_7_urls, foreign)
    )


def test_rule_8_accepts_qs_template_and_static_roots() -> None:
    module = _qs_module(_golden_module())
    assert _violations(checker.rule_8_templates, module) == []
    static = _with_files(module, **{"static/qs_other/a.css": "body {}\n"})
    assert any(
        "static path" in violation for violation in _violations(checker.rule_8_templates, static)
    )
    library = _with_files(module, **{"templatetags/reports.py": "x = 1\n"})
    assert any(
        "template tag library 'reports'" in violation
        for violation in _violations(checker.rule_8_templates, library)
    )


def test_rule_11_accepts_qs_tenant_tables_and_rejects_a_foreign_table() -> None:
    module = _qs_module(_golden_module())
    assert _violations(checker.rule_11_package_files, module) == []
    tests = dict(module.tests)
    tests["test_rls_boundary.py"] = tests["test_rls_boundary.py"].replace(
        "qs_demo_widget", "other_widget"
    )
    foreign = replace(module, tests=tests)
    assert any(
        "does not query tenant table qs_demo_widget" in violation
        for violation in _violations(checker.rule_11_package_files, foreign)
    )


def test_rule_13_accepts_a_qs_orgs_admin_base() -> None:
    module = _qs_module(_golden_module())
    admin = (
        "from django.contrib import admin\n"
        "from qs_orgs.admin import TenantModelAdmin\n"
        "from qs_demo.models import Widget\n\n\n"
        "@admin.register(Widget)\n"
        "class WidgetAdmin(TenantModelAdmin):\n"
        "    list_display = ['organization']\n"
        "    list_filter = ['organization']\n"
    )
    accepted = _with_files(module, **{"admin.py": admin})
    assert _violations(checker.rule_13_tenant_models, accepted) == []


def test_rule_14_accepts_qs_user_relations_and_rejects_a_plain_name() -> None:
    module = _qs_module(_golden_module())
    models = (
        "from django.db import models\n\n\n"
        "class Widget(models.Model):\n"
        "    owner = models.ForeignKey(\n"
        "        'qs_auth.User',\n"
        "        on_delete=models.SET_NULL,\n"
        "        null=True,\n"
        "        related_name='qs_demo_widgets',\n"
        "    )\n\n"
        "    class Meta:\n"
        "        ordering = ['pk']\n\n"
        "    def __str__(self) -> str:\n"
        "        return 'widget'\n"
    )
    assert _violations(checker.rule_14_model_basics, _with_files(module, models=models)) == []
    plain = _with_files(module, models=models.replace("qs_demo_widgets", "widgets"))
    assert any(
        "related_name 'widgets'" in violation
        for violation in _violations(checker.rule_14_model_basics, plain)
    )


def test_rule_18_accepts_qs_project_paths_and_rejects_a_foreign_cov_target() -> None:
    module = _qs_module(_golden_module())
    assert _violations(checker.rule_18_package_tooling, module) == []
    pyproject = module.root_files["pyproject.toml"].replace("--cov=qs_demo", "--cov=other")
    assert any(
        "--cov target" in violation
        for violation in _violations(
            checker.rule_18_package_tooling, _with_pyproject(module, pyproject)
        )
    )


def test_rule_19_resolves_qs_sibling_helpers() -> None:
    module = _qs_module(_golden_module())
    views = (
        "from rest_framework.permissions import AllowAny\n"
        "from rest_framework.views import APIView\n\n"
        "from qs_demo._helpers import reads_user\n\n\n"
        "class PublicView(APIView):\n"
        "    permission_classes = [AllowAny]\n\n"
        "    def get(self, request):\n"
        "        return reads_user(request)\n"
    )
    helpers = "def reads_user(request):\n    return request.user.is_authenticated\n"
    corpus = replace(
        _qs_corpus(_golden_module()),
        modules=(_with_files(module, views=views, **{"_helpers.py": helpers}),),
    )
    assert any("reads_user()" in violation for violation in checker.rule_19_authorization(corpus))


def test_rule_22_accepts_qs_event_stems_and_rejects_a_plain_name() -> None:
    module = _qs_module(_golden_module())
    good = _with_files(module, views="capture_event(event='qs_demo_signup')\n")
    assert _violations(checker.rule_22_analytics_events, good) == []
    bad = _with_files(module, views="capture_event(event='signup')\n")
    assert any(
        "event 'signup' lacks the" in violation
        for violation in _violations(checker.rule_22_analytics_events, bad)
    )


def test_rule_23_resolves_qs_package_sibling_services() -> None:
    module = _qs_module(_golden_module())
    services = (
        '"""Demo service surface."""\n\n'
        '__all__ = ["demo_query", "is_enabled", "thing"]\n\n'
        "from qs_demo._impl import thing\n\n\n"
        "def demo_query(*, subject: str) -> str:\n"
        "    return subject\n\n\n"
        "def is_enabled() -> bool:\n"
        "    return True\n"
    )
    impl = "def thing(a, b):\n    return a\n"
    broken = _with_files(module, **{"services.py": services, "_impl.py": impl})
    assert any(
        "thing takes 2 positional" in violation
        for violation in _violations(checker.rule_23_service_surface, broken)
    )


def test_rule_24_accepts_qs_cache_keys_and_rejects_a_plain_key() -> None:
    module = _qs_module(_golden_module())
    good = _with_files(module, views='WIDGET_CACHE_KEY = "qs_demo:widgets"\n')
    assert _violations(checker.rule_24_small_conventions, good) == []
    bad = _with_files(module, views='WIDGET_CACHE_KEY = "widgets:all"\n')
    assert any(
        "cache key WIDGET_CACHE_KEY" in violation
        for violation in _violations(checker.rule_24_small_conventions, bad)
    )


def test_rule_25_accepts_qs_constraint_names_and_rejects_a_foreign_prefix() -> None:
    module = _qs_module(_golden_module())
    assert _violations(checker.rule_25_constraint_names, module) == []
    models = module.files["models.py"].replace(
        "qs_demo_widget_slug_unique", "qs_other_widget_slug_unique"
    )
    assert any(
        "constraint" in violation
        for violation in _violations(
            checker.rule_25_constraint_names, _with_files(module, models=models)
        )
    )


def test_rule_30_recognizes_qs_core_template_settings() -> None:
    corpus = replace(
        _qs_corpus(_golden_module()),
        core_files={"generator/templates/base.html.j2": "{{ QS_DEMO_ENABLED }}\n"},
    )
    assert any(
        "core template reads module setting QS_DEMO_ENABLED" in violation
        for violation in checker.rule_30_settings_composition(corpus)
    )


def test_rule_32_accepts_qs_throttle_scopes_and_rejects_a_plain_scope() -> None:
    module = _qs_module(_golden_module())
    good = _with_files(module, views='class IndexView:\n    throttle_scope = "qs_demo_api"\n')
    assert _violations(checker.rule_32_throttles, good) == []
    bad = _with_files(module, views='class IndexView:\n    throttle_scope = "demo_api"\n')
    assert any(
        "throttle scope" in violation for violation in _violations(checker.rule_32_throttles, bad)
    )


def test_rule_33_accepts_qs_shared_stems_and_rejects_plain_names() -> None:
    module = _qs_module(_golden_module())
    good = _with_files(
        module,
        **{
            "services.py": (
                'FUNC_NAME = "qs_demo_fn"\n'
                'SESSION_KEY = "qs_demo:state"\n\n'
                "def lock_key(org_id):\n"
                "    return f'qs_demo:lock:{org_id}'\n"
            )
        },
    )
    assert _violations(checker.rule_33_shared_stems, good) == []
    bad = _with_files(
        module,
        **{
            "services.py": (
                'FUNC_NAME = "other_fn"\n'
                'SESSION_KEY = "other:state"\n\n'
                "def lock_key(org_id):\n"
                "    return f'other:lock:{org_id}'\n"
            )
        },
    )
    assert _violations(checker.rule_33_shared_stems, bad)


def test_rule_34_resolves_qs_labels_and_rejects_an_upward_reference() -> None:
    orgs = _qs_module(_golden_module("orgs"))
    upward = _with_files(
        orgs,
        services="from django.apps import apps\n\nPLAN = apps.get_model('qs_billing', 'Plan')\n",
    )
    assert any(
        "references billing by name upward" in violation
        for violation in _violations(checker.rule_34_name_references, upward)
    )
    blog = _qs_module(_golden_module("blog"))
    downward = _with_files(
        blog,
        services="from django.apps import apps\n\nX = apps.is_installed('qs_storage')\n",
    )
    assert _violations(checker.rule_34_name_references, downward) == []


def test_rule_35_rejects_direct_orgs_reads_and_accepts_the_runtime_decider() -> None:
    orgs = _qs_module(_golden_module("orgs"))
    direct = _with_files(
        orgs,
        checks=(
            "import os\n\n"
            "ALLOW = os.getenv('QS_ALLOW_BYPASSRLS')\n"
            "COMMAND = os.getenv('QS_PRIVILEGED_COMMAND')\n"
        ),
    )
    violations = _violations(checker.rule_35_secrets, direct)
    assert len(violations) == 2
    text = "\n".join(violations)
    assert "QS_ALLOW_BYPASSRLS" in text
    assert "QS_PRIVILEGED_COMMAND" in text
    delegated = _with_files(
        orgs,
        checks=("from quickscale_core.runtime import privilege_mode\n\nMODE = privilege_mode()\n"),
    )
    assert _violations(checker.rule_35_secrets, delegated) == []
    bad = _with_files(orgs, checks="import os\n\nALLOW = os.getenv('QS_OTHER')\n")
    assert _violations(checker.rule_35_secrets, bad)


def test_rule_36_accepts_a_qs_mypy_section_and_rejects_a_missing_one() -> None:
    corpus = _qs_corpus(_golden_module())
    assert checker.rule_36_typecheck_config(corpus) == []
    missing = replace(corpus, mypy_ini="")
    assert any(
        "has no [mypy-quickscale_modules_demo.*] section" in violation
        for violation in checker.rule_36_typecheck_config(missing)
    )


def test_rule_37_recognizes_qs_template_module_constants() -> None:
    blog = _qs_module(_golden_module("blog"))
    corpus = replace(
        _qs_corpus(blog),
        core_files={"generator/templates/base.html.j2": "{{ QS_BLOG_ENABLED }}\n"},
    )
    assert any(
        "declares module-prefixed template constant QS_BLOG_ENABLED" in violation
        for violation in checker.rule_37_module_lists(corpus)
    )
    unrelated = replace(
        corpus,
        core_files={"generator/templates/base.html.j2": "{{ QS_UI_ENABLED }}\n"},
    )
    assert checker.rule_37_module_lists(unrelated) == []


def test_rule_44_recognizes_qs_orgs_membership() -> None:
    blog = _qs_module(_golden_module("blog"))
    services = (
        "from qs_orgs.models import OrganizationMembership\n\n\n"
        "def admins():\n"
        "    return OrganizationMembership.objects.filter(role='admin')\n"
    )
    corpus = replace(
        _qs_corpus(blog),
        modules=(_with_files(blog, services=services),),
    )
    assert checker.rule_44_role_checks(corpus)


def test_load_corpus_accepts_a_qs_package(tmp_path) -> None:
    module_dir = tmp_path / "quickscale_modules" / "demo"
    (module_dir / "src" / "qs_demo").mkdir(parents=True)
    (module_dir / "module.yml").write_text("name: demo\n", encoding="utf-8")
    (module_dir / "src" / "qs_demo" / "__init__.py").write_text("", encoding="utf-8")
    corpus = checker.load_corpus(tmp_path)
    assert [module.name for module in corpus.modules] == ["demo"]
    assert "apps.py" not in corpus.modules[0].files
    assert corpus.modules[0].files.keys() == {"__init__.py"}


def test_version_lockstep_inventory_accepts_a_qs_package(tmp_path) -> None:
    from _version_lockstep_lock_parse import _expected_inventory

    package = tmp_path / "quickscale_modules" / "demo" / "src" / "qs_demo"
    package.mkdir(parents=True)
    paths = _expected_inventory(tmp_path, ["demo"])
    assert "quickscale_modules/demo/src/qs_demo/__init__.py" in paths
    assert "quickscale_modules/demo/src/quickscale_modules_demo/__init__.py" not in paths
