"""Generated distribution pins use the complete release version."""

import pytest

from quickscale_core.generator.runtime_pins import _lockstep_pin


@pytest.mark.parametrize(
    ("version", "expected"),
    [("0.90.0", ">=0.90.0,<0.91.0"), ("0.90.3", ">=0.90.3,<0.91.0")],
)
def test_lockstep_floor_includes_patch(version: str, expected: str) -> None:
    assert _lockstep_pin(version) == expected
