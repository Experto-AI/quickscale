"""Fresh-process import order for the DR engine modules."""

from __future__ import annotations

import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    "module_name",
    [
        "quickscale_core.dr_engine.recovery",
        "quickscale_core.dr_engine.primitives",
        "quickscale_core.dr_engine.adapter",
        "quickscale_core.dr_engine._safe_failures",
    ],
)
def test_module_imports_in_a_fresh_process(module_name: str) -> None:
    """A cold import of any DR module must not depend on another being first."""
    result = subprocess.run(
        [sys.executable, "-c", f"import {module_name}"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
