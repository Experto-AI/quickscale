"""Controls for read-only command previews and module-named path segments."""

import ast
from dataclasses import replace
from textwrap import indent

import pytest

from scripts.module_conventions._package_commands import _command_findings
from scripts.module_conventions.rules_identity import rule_37_module_lists
from scripts.tests_module_conventions._support import REPO_ROOT, _corpus, _golden_module


@pytest.mark.parametrize(
    ("handler", "default", "rejected"),
    [
        ('process(delete=options["delete"])', False, True),
        ('if options["delete"]:\n    delete_rows()', False, True),
        (
            'if options["delete"]:\n    delete_rows()\n'
            'else:\n    self.stdout.write("Would delete expired rows.")',
            False,
            False,
        ),
        (
            'if options["delete"]:\n    delete_rows()\n'
            'else:\n    self.stdout.write("Would delete expired rows.")',
            True,
            True,
        ),
        ('delete_rows()\nself.stdout.write("Would delete expired rows.")', False, True),
        (
            'if options["delete"]:\n    delete_rows()\nelse:\n'
            '    self.stdout.write("Would delete expired rows.")\n'
            '    raise CommandError("preview failed")',
            False,
            True,
        ),
        (
            'if options["delete"] and rows_ready():\n    delete_rows()\n'
            'self.stdout.write("Would delete expired rows.")\n'
            'if options["delete"] and rows_ready():\n    return\n'
            'else:\n    raise CommandError("preview failed")',
            False,
            True,
        ),
        (
            'first = options["delete"]\nsecond = first\n'
            "if second:\n    delete_rows()\n"
            'else:\n    self.stdout.write("Would delete expired rows.")',
            False,
            False,
        ),
    ],
)
def test_flag_selected_write_requires_preview(handler: str, default: bool, rejected: bool) -> None:
    source = (
        "from django.core.management.base import BaseCommand, CommandError\n"
        "class Command(BaseCommand):\n"
        "    def add_arguments(self, parser):\n"
        f"        parser.add_argument('--delete', action='store_true', default={default!r})\n"
        "    def handle(self, **options):\n" + indent(handler, "        ")
    )
    findings = _command_findings("demo", "quickscale_demo_process", ast.parse(source))
    assert bool(findings) is rejected
    assert all("takes no --dry-run" in finding for finding in findings)


def test_report_helper_must_write_on_the_default_path() -> None:
    """A helper that only prints under a verbose flag is not a preview."""
    source = (
        "from django.core.management.base import BaseCommand\n"
        "class Command(BaseCommand):\n"
        "    def add_arguments(self, parser):\n"
        "        parser.add_argument('--delete', action='store_true', default=False)\n"
        "    def _report(self, verbose):\n"
        "        if verbose:\n"
        "            self.stdout.write('Would delete expired rows.')\n"
        "    def handle(self, **options):\n"
        "        if options['delete']:\n"
        "            delete_rows()\n"
        "        else:\n"
        "            self._report(False)\n"
    )

    findings = _command_findings("demo", "quickscale_demo_process", ast.parse(source))

    assert any("takes no --dry-run" in finding for finding in findings)


def test_report_helper_with_possible_early_exit_is_not_definite() -> None:
    """A helper that can return before printing is not a default report."""
    source = (
        "from django.core.management.base import BaseCommand\n"
        "class Command(BaseCommand):\n"
        "    def add_arguments(self, parser):\n"
        "        parser.add_argument('--delete', action='store_true', default=False)\n"
        "    def _report(self, quiet):\n"
        "        if quiet:\n"
        "            return\n"
        "        self.stdout.write('Would delete expired rows.')\n"
        "    def handle(self, **options):\n"
        "        if options['delete']:\n"
        "            delete_rows()\n"
        "        else:\n"
        "            self._report(True)\n"
    )

    findings = _command_findings("demo", "quickscale_demo_process", ast.parse(source))

    assert any("takes no --dry-run" in finding for finding in findings)


def test_shipped_restore_reconciliation_passes_rule_17() -> None:
    command = "quickscale_orgs_reconcile_restore"
    source = (
        REPO_ROOT
        / "quickscale_modules/orgs/src/quickscale_modules_orgs/management/commands"
        / f"{command}.py"
    ).read_text()
    assert not _command_findings("orgs", command, ast.parse(source))
    without_report = source.replace("self._write_report(report)", "pass")
    assert _command_findings("orgs", command, ast.parse(without_report))


@pytest.mark.parametrize(
    ("source", "rejected"),
    [
        ('_DR_STATE_DIRECTORY_NAME = "backups"', True),
        ('_DR_STATE_DIRECTORY_NAME: str = "dr_state"', False),
        ('_DR_STATE_PATH = "var/backups/state.json"', True),
        ('_DR_STATE_PATH = Path("/var/backups/state.json")', True),
        ('state = Path("backups")', True),
        ('state = root / "backups"', True),
        ('state = ".quickscale/backups/state.json"', True),
        ('message = "backups"', False),
        ('route = "/backups/status"', False),
        ('state = root / "backups-cache"', False),
    ],
)
def test_rule_37_reads_module_named_path_segments(source: str, rejected: bool) -> None:
    corpus = replace(_corpus(_golden_module("backups")), core_files={"state.py": source})
    findings = rule_37_module_lists(corpus)
    assert bool(findings) is rejected
    assert all("names module 'backups' in a string" in finding for finding in findings)
