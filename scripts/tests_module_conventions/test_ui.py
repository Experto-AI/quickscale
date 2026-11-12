"""Control cases for rule 51's module UI contract checks (SA393 (b))."""

from __future__ import annotations

from dataclasses import replace

from scripts import check_module_conventions as checker
from scripts.module_conventions.rules_ui import KIT_STYLESHEET
from scripts.tests_module_conventions._support import (
    REPO_ROOT,
    _corpus,
    _golden_module,
    _violations,
    _with_files,
)


def test_rule_51_is_registered() -> None:
    assert 51 in {rule.number for rule in checker.RULES}


def test_clean_module_passes() -> None:
    assert _violations(checker.rule_51_module_ui, _golden_module()) == []


def test_live_tree_carries_the_kit_stylesheet() -> None:
    corpus = checker.load_corpus(REPO_ROOT)
    assert KIT_STYLESHEET in corpus.product_files


def test_live_tree_passes_rule_51() -> None:
    assert checker.rule_51_module_ui(checker.load_corpus(REPO_ROOT)) == []


def test_missing_kit_stylesheet_is_reported() -> None:
    corpus = replace(_corpus(_golden_module()), product_files={})
    assert checker.rule_51_module_ui(corpus) == [
        f"rule 51: the kit stylesheet {KIT_STYLESHEET} is missing from the corpus"
    ]


def test_missing_ui_contract_is_refused() -> None:
    module = _golden_module()
    manifest = dict(module.manifest)
    manifest.pop("ui_contract")
    violations = _violations(checker.rule_51_module_ui, replace(module, manifest=manifest))
    assert any("does not declare 'ui_contract: v1'" in violation for violation in violations)


def test_unsupported_ui_contract_is_refused() -> None:
    module = _golden_module()
    violations = _violations(
        checker.rule_51_module_ui,
        replace(module, manifest={**module.manifest, "ui_contract": "v2"}),
    )
    assert any("unsupported ui_contract 'v2'" in violation for violation in violations)


def test_direct_kit_class_in_a_module_template_is_refused() -> None:
    module = _with_files(
        _golden_module(),
        **{"templates/quickscale_demo/page.html": '<button class="qs-btn">Go</button>\n'},
    )
    violations = _violations(checker.rule_51_module_ui, module)
    assert any("writes kit class 'qs-btn'" in violation for violation in violations)


def test_kit_class_adjacent_to_a_template_expression_is_refused() -> None:
    module = _with_files(
        _golden_module(),
        **{
            "templates/quickscale_demo/page.html": (
                '<button class="qs-btn{{ variant }}">Go</button>\n'
            )
        },
    )
    violations = _violations(checker.rule_51_module_ui, module)
    assert any("writes kit class 'qs-btn'" in violation for violation in violations)


def test_kit_class_outside_a_class_attribute_is_not_a_finding() -> None:
    module = _with_files(
        _golden_module(),
        **{"templates/quickscale_demo/page.html": "<p>qs-btn is a class name.</p>\n"},
    )
    assert _violations(checker.rule_51_module_ui, module) == []


def test_admin_and_account_templates_follow_their_own_software() -> None:
    module = _with_files(
        _golden_module(),
        **{
            "templates/admin/quickscale_demo/widget/change_list.html": (
                '<a class="qs-btn">Admin</a>\n'
            ),
            "templates/account/login.html": '<a class="qs-card">Account</a>\n',
        },
    )
    assert _violations(checker.rule_51_module_ui, module) == []


def test_unlisted_module_stylesheet_is_refused() -> None:
    module = _with_files(
        _golden_module(),
        **{"static/quickscale_demo/css/buttons.css": ".button { color: red; }\n"},
    )
    violations = _violations(checker.rule_51_module_ui, module)
    assert any("module stylesheet" in violation for violation in violations)


def test_listed_content_stylesheet_passes_in_both_stems() -> None:
    for root in ("quickscale_blog", "qs_blog"):
        blog = _with_files(
            _golden_module("blog"),
            **{f"static/{root}/css/prose.css": ".blog-prose h2 { margin: 0; }\n"},
        )
        assert _violations(checker.rule_51_module_ui, blog) == []


def test_listed_content_stylesheet_is_owned_by_its_module() -> None:
    demo = _with_files(
        _golden_module(),
        **{"static/quickscale_demo/css/prose.css": ".demo-prose h2 { margin: 0; }\n"},
    )
    violations = _violations(checker.rule_51_module_ui, demo)
    assert any("module stylesheet" in violation for violation in violations)
