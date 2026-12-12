"""Control cases for the docs module-convention rules."""

from __future__ import annotations

from dataclasses import replace

import pytest

from scripts import check_module_conventions as checker
from scripts.check_module_conventions import Module
from scripts.module_conventions import rules_docs
from scripts.tests_module_conventions._support import (
    GOLDEN_README,
    _corpus,
    _golden_module,
    _violations,
    _with_files,
)


def test_readme_content_control() -> None:
    module = _golden_module()
    broken = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": module.root_files["README.md"].replace(
                "`api_rate_limit` - throttle rate.", ""
            ),
        },
    )
    assert any(
        "api_rate_limit" in violation
        for violation in _violations(checker.rule_38_readme_content, broken)
    )


def test_readme_extending_contract_control() -> None:
    """Coherence proposal 9: Extending answers the five standard questions."""
    module = _golden_module()
    assert _violations(checker.rule_38_readme_content, module) == []
    readme = module.root_files["README.md"]
    bullet_only = readme[: readme.index("## Extending")] + (
        "## Extending\n\n- Module-specific extension notes.\n"
    )
    broken = replace(module, root_files={**module.root_files, "README.md": bullet_only})
    assert any(
        "Extending does not answer 'What QuickScale owns'" in violation
        for violation in _violations(checker.rule_38_readme_content, broken)
    )
    empty_answer = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": readme.replace(
                "The module's manifest wiring, managed settings, and migrations.",
                "",
            ),
        },
    )
    assert any(
        "Extending 'What QuickScale owns' has no answer" in violation
        for violation in _violations(checker.rule_38_readme_content, empty_answer)
    )
    empty_section = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": readme[: readme.index("## Extending")] + "## Extending\n",
        },
    )
    assert any(
        "Extending does not answer 'What QuickScale owns'" in violation
        for violation in _violations(checker.rule_38_readme_content, empty_section)
    )


def test_readme_command_flag_control() -> None:
    module = _with_files(
        _golden_module(),
        **{
            "management/commands/quickscale_demo_report.py": (
                "class Command:\n"
                "    def add_arguments(self, parser):\n"
                "        parser.add_argument('--format', choices=('human', 'json'))\n"
                "        parser.add_argument('snapshot_id')\n"
            )
        },
    )
    assert any(
        "does not name flag '--format'" in violation
        for violation in _violations(checker.rule_38_readme_content, module)
    )
    documented = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": module.root_files["README.md"].replace(
                "- `quickscale_demo_run`.",
                "- `quickscale_demo_run`.\n- `quickscale_demo_report --format`.",
            ),
        },
    )
    assert _violations(checker.rule_38_readme_content, documented) == []
    positional_only = _with_files(
        _golden_module(),
        **{
            "management/commands/quickscale_demo_run.py": (
                "class Command:\n"
                "    def add_arguments(self, parser):\n"
                "        parser.add_argument('snapshot_id')\n"
                "\n"
                "    def handle(self, *args, **options):\n"
                "        return None\n"
            )
        },
    )
    assert _violations(checker.rule_38_readme_content, positional_only) == []
    private_support = _with_files(
        _golden_module(),
        **{
            "management/commands/_support.py": (
                "def add_flags(parser):\n    parser.add_argument('--hidden')\n"
            )
        },
    )
    assert _violations(checker.rule_38_readme_content, private_support) == []


def test_readme_role_listing_control() -> None:
    module = _with_files(
        _golden_module(),
        views=(
            "from quickscale_modules_orgs.permissions import OrgRoleMixin\n\n"
            "class DashboardView(OrgRoleMixin):\n"
            "    min_org_role = 'viewer'\n"
        ),
    )
    assert any(
        "does not list the minimum role" in violation
        for violation in _violations(checker.rule_38_readme_content, module)
    )
    role_word_only = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": module.root_files["README.md"].replace(
                "Nothing.", "Uses organization roles."
            ),
        },
    )
    assert any(
        "does not list the minimum role" in violation
        for violation in _violations(checker.rule_38_readme_content, role_word_only)
    )
    empty_role_heading = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": module.root_files["README.md"].replace(
                "Nothing.", "### Role requirements"
            ),
        },
    )
    assert any(
        "does not list the minimum role" in violation
        for violation in _violations(checker.rule_38_readme_content, empty_role_heading)
    )
    tool_name_only = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": module.root_files["README.md"].replace(
                "Nothing.", "Uses min_org_role to authorize actions."
            ),
        },
    )
    assert any(
        "does not list the minimum role" in violation
        for violation in _violations(checker.rule_38_readme_content, tool_name_only)
    )
    empty_tool_heading = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": module.root_files["README.md"].replace("Nothing.", "### min_org_role"),
        },
    )
    assert any(
        "does not list the minimum role" in violation
        for violation in _violations(checker.rule_38_readme_content, empty_tool_heading)
    )
    incidental_role_mention = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": module.root_files["README.md"].replace(
                "Nothing.", "Provides member management APIs and a Django admin interface."
            ),
        },
    )
    assert any(
        "does not list the minimum role" in violation
        for violation in _violations(checker.rule_38_readme_content, incidental_role_mention)
    )
    empty_role_word_heading = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": module.root_files["README.md"].replace(
                "Nothing.", "### Member management"
            ),
        },
    )
    assert any(
        "does not list the minimum role" in violation
        for violation in _violations(checker.rule_38_readme_content, empty_role_word_heading)
    )
    incidental_admin_surface = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": module.root_files["README.md"].replace(
                "Nothing.", "Admin: `OrganizationAdmin` surfaces."
            ),
        },
    )
    assert any(
        "does not list the minimum role" in violation
        for violation in _violations(checker.rule_38_readme_content, incidental_admin_surface)
    )
    documented = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": module.root_files["README.md"].replace(
                "Nothing.", "Minimum role: `viewer`."
            ),
        },
    )
    assert _violations(checker.rule_38_readme_content, documented) == []
    admin_documented = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": module.root_files["README.md"].replace(
                "Nothing.", "Minimum role: `admin`."
            ),
        },
    )
    assert _violations(checker.rule_38_readme_content, admin_documented) == []
    table_form = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": module.root_files["README.md"].replace(
                "Nothing.", "| Role | Behavior |\n|------|----------|\n| `member` | reads |"
            ),
        },
    )
    assert _violations(checker.rule_38_readme_content, table_form) == []
    unbackticked_table_form = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": module.root_files["README.md"].replace(
                "Nothing.",
                "| Action | Minimum role |\n|--------|--------------|\n"
                "| Organization reads and dashboard | viewer |\n"
                "| Member management | admin |",
            ),
        },
    )
    assert _violations(checker.rule_38_readme_content, unbackticked_table_form) == []
    table_without_role_header = replace(
        module,
        root_files={
            **module.root_files,
            "README.md": module.root_files["README.md"].replace(
                "Nothing.", "| URL | Purpose |\n|-----|---------|\n| /admin/ | Django admin |"
            ),
        },
    )
    assert any(
        "does not list the minimum role" in violation
        for violation in _violations(checker.rule_38_readme_content, table_without_role_header)
    )


# The retired docs split control's exact-diagnostic corpus now
# lives with the rule's own behavior tests.
def _without_readme(name: str = "demo") -> Module:
    module = _golden_module(name)
    return replace(
        module,
        root_files={key: value for key, value in module.root_files.items() if key != "README.md"},
    )


def _with_readme(readme: str, name: str = "demo") -> Module:
    module = _golden_module(name)
    return replace(module, root_files={**module.root_files, "README.md": readme})


def _with_report_command(command: str, readme: str = GOLDEN_README) -> Module:
    module = _with_files(
        _golden_module(),
        **{"management/commands/quickscale_demo_report.py": command},
    )
    return replace(module, root_files={**module.root_files, "README.md": readme})


def _role_views() -> str:
    return (
        "from quickscale_modules_orgs.permissions import OrgRoleMixin\n\n"
        "class DashboardView(OrgRoleMixin):\n"
        "    min_org_role = 'viewer'\n"
    )


def _role_views_with_surface(surface: str) -> Module:
    module = _with_files(_golden_module(), views=_role_views())
    return replace(
        module,
        root_files={**module.root_files, "README.md": GOLDEN_README.replace("Nothing.", surface)},
    )


def _manifest_without_config() -> Module:
    module = _golden_module()
    manifest = {key: value for key, value in module.manifest.items() if key != "config"}
    return replace(module, manifest=manifest)


def _manifest_with_config(config: object) -> Module:
    module = _golden_module()
    return replace(module, manifest={**module.manifest, "config": config})


def _all_checks_failing() -> Module:
    readme = GOLDEN_README.replace("`api_rate_limit` - throttle rate.", "")
    readme = readme.replace("## Operations", "## 2.0 Notes\n\n## Operations")
    readme = readme.replace("## Operations\nNone.\n", "")
    module = _with_files(
        _golden_module(),
        views=_role_views(),
        **{
            "management/commands/quickscale_demo_extra.py": (
                "class Command:\n    def handle(self, *args, **options):\n        return None\n"
            )
        },
    )
    return replace(module, root_files={**module.root_files, "README.md": readme})


CASE_BUILDERS = {
    "clean": lambda: _corpus(_golden_module()),
    "missing_readme": lambda: _corpus(_without_readme()),
    "missing_heading": lambda: _corpus(
        _with_readme(GOLDEN_README.replace("## Operations\nNone.\n", ""))
    ),
    "out_of_order_heading": lambda: _corpus(
        _with_readme("## Extending\nNone.\n\n" + GOLDEN_README.split("## Extending")[0])
    ),
    "versioned_heading": lambda: _corpus(
        _with_readme(
            GOLDEN_README.replace("## Operations", "## 1.2 Notes\nSome notes.\n\n## Operations")
        )
    ),
    "config_option_missing": lambda: _corpus(
        _with_readme(GOLDEN_README.replace("`api_rate_limit` - throttle rate.", ""))
    ),
    "manifest_without_config": lambda: _corpus(_manifest_without_config()),
    "manifest_config_not_mapping": lambda: _corpus(_manifest_with_config("broken")),
    "non_string_option_key": lambda: _corpus(
        _manifest_with_config(
            {
                "mutable": {1: {"type": "string"}},
                "immutable": {},
            }
        )
    ),
    "command_missing": lambda: _corpus(
        _with_files(
            _golden_module(),
            **{
                "management/commands/quickscale_demo_extra.py": (
                    "class Command:\n    def handle(self, *args, **options):\n        return None\n"
                )
            },
        )
    ),
    "command_init_skipped": lambda: _corpus(
        _with_files(_golden_module(), **{"management/commands/__init__.py": ""})
    ),
    "command_private_skipped": lambda: _corpus(
        _with_files(
            _golden_module(),
            **{"management/commands/_support.py": "def seed():\n    return None\n"},
        )
    ),
    "command_flag_missing": lambda: _corpus(
        _with_report_command(
            "class Command:\n"
            "    def add_arguments(self, parser):\n"
            "        parser.add_argument('--format', choices=('human', 'json'))\n",
            GOLDEN_README.replace(
                "- `quickscale_demo_run`.",
                "- `quickscale_demo_run`.\n- `quickscale_demo_report`.",
            ),
        )
    ),
    "command_flag_documented": lambda: _corpus(
        _with_report_command(
            "class Command:\n"
            "    def add_arguments(self, parser):\n"
            "        parser.add_argument('--format', choices=('human', 'json'))\n",
            GOLDEN_README.replace(
                "- `quickscale_demo_run`.",
                "- `quickscale_demo_run`.\n- `quickscale_demo_report --format`.",
            ),
        )
    ),
    "command_flag_positional_skipped": lambda: _corpus(
        _with_report_command(
            "class Command:\n"
            "    def add_arguments(self, parser):\n"
            "        parser.add_argument('snapshot_id')\n",
            GOLDEN_README.replace(
                "- `quickscale_demo_run`.",
                "- `quickscale_demo_run`.\n- `quickscale_demo_report`.",
            ),
        )
    ),
    "command_flag_private_skipped": lambda: _corpus(
        _with_files(
            _golden_module(),
            **{
                "management/commands/_support.py": (
                    "def add_flags(parser):\n    parser.add_argument('--hidden')\n"
                )
            },
        )
    ),
    "role_required": lambda: _corpus(_role_views_with_surface("Nothing.")),
    "role_documented_inline": lambda: _corpus(_role_views_with_surface("Minimum role: `viewer`.")),
    "role_documented_table": lambda: _corpus(
        _role_views_with_surface("| Role | Behavior |\n|------|----------|\n| `member` | reads |")
    ),
    "two_modules_order": lambda: _corpus(
        _with_readme(GOLDEN_README.replace("## Operations\nNone.\n", "")),
        _without_readme("blog"),
    ),
    "all_checks_failing": lambda: _corpus(_all_checks_failing()),
}

#: (case, expected findings) captured from the pre-split module; each list is
#: exact, so order, wording, and duplicate findings are all pinned.
EXACT_FINDINGS = (
    ("clean", ()),
    ("missing_readme", ("rule 38: demo: README.md is missing",)),
    ("missing_heading", ("rule 38: demo: README heading 'Operations' missing",)),
    ("out_of_order_heading", ("rule 38: demo: README heading 'Extending' missing",)),
    ("versioned_heading", ("rule 38: demo: README heading '1.2 Notes' has a version",)),
    (
        "config_option_missing",
        ("rule 38: demo: Configuration does not name option 'api_rate_limit'",),
    ),
    ("manifest_without_config", ()),
    ("manifest_config_not_mapping", ()),
    ("non_string_option_key", ()),
    (
        "command_missing",
        ("rule 38: demo: Management commands does not name 'quickscale_demo_extra'",),
    ),
    ("command_init_skipped", ()),
    ("command_private_skipped", ()),
    (
        "command_flag_missing",
        ("rule 38: demo: Management commands does not name flag '--format'",),
    ),
    ("command_flag_documented", ()),
    ("command_flag_positional_skipped", ()),
    ("command_flag_private_skipped", ()),
    ("role_required", ("rule 38: demo: Public surface does not list the minimum role",)),
    ("role_documented_inline", ()),
    ("role_documented_table", ()),
    (
        "two_modules_order",
        (
            "rule 38: demo: README heading 'Operations' missing",
            "rule 38: blog: README.md is missing",
        ),
    ),
    (
        "all_checks_failing",
        (
            "rule 38: demo: README heading 'Operations' missing",
            "rule 38: demo: README heading '2.0 Notes' has a version",
            "rule 38: demo: Configuration does not name option 'api_rate_limit'",
            "rule 38: demo: Management commands does not name 'quickscale_demo_extra'",
            "rule 38: demo: Public surface does not list the minimum role",
        ),
    ),
)


@pytest.mark.parametrize(
    ("case", "expected"),
    EXACT_FINDINGS,
    ids=[case for case, _ in EXACT_FINDINGS],
)
def test_detector_findings_are_exact_and_ordered(case: str, expected: tuple[str, ...]) -> None:
    assert rules_docs.rule_38_readme_content(CASE_BUILDERS[case]()) == list(expected)
