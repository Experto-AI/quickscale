"""Fresh-process import order for the CLI command modules."""

from __future__ import annotations

import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    "module_name",
    [
        "quickscale_cli.commands.plan_command",
        "quickscale_cli.commands.apply_support",
        "quickscale_cli.commands.apply_command",
    ],
)
def test_module_imports_in_a_fresh_process(module_name: str) -> None:
    """A cold import of any CLI command module must not depend on another being first."""
    result = subprocess.run(
        [sys.executable, "-c", f"import {module_name}"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
