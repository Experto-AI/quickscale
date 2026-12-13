"""Loader coverage for the project-contract direct-upgrade floor.

The shipped declaration records the migrated 0.90.0 baseline as its
floor.  The parser validates a declared floor with the same strict
dotted-numeric rule as a step ``minimum`` and leaves declarations that
predate the key floorless instead of inventing one.
"""

from __future__ import annotations

import pytest

from quickscale_core.manifest.loader_errors import ManifestError
from quickscale_core.manifest.loader_sections import _parse_project_contract_vintage
from quickscale_core.manifest import load_project_contract_vintage

_STEP = {
    "id": "floor-probe-step",
    "minimum": "0.90.0",
    "title": "Probe step",
    "class": "informational",
    "adoption_steps": ["No project edit is needed."],
}


def _declaration(**extra: object) -> dict:
    return {"steps": [dict(_STEP)], **extra}


def test_shipped_declaration_declares_the_migrated_baseline_floor() -> None:
    """The packaged contract floors direct upgrades at 0.90.0."""
    assert load_project_contract_vintage().direct_upgrade_floor == "0.90.0"


def test_absent_floor_key_stays_floorless() -> None:
    """A declaration predating the key parses with no floor."""
    vintage = _parse_project_contract_vintage(_declaration())
    assert vintage.direct_upgrade_floor is None


def test_declared_floor_is_parsed_verbatim() -> None:
    """A valid dotted-numeric floor is carried onto the declaration."""
    vintage = _parse_project_contract_vintage(
        _declaration(direct_upgrade_floor="0.90.0")
    )
    assert vintage.direct_upgrade_floor == "0.90.0"


@pytest.mark.parametrize("floor", ["abc", "", None, 90])
def test_malformed_floor_fails_closed(floor: object) -> None:
    """A malformed floor refuses at load instead of parsing as version zero."""
    with pytest.raises(ManifestError, match="direct_upgrade_floor"):
        _parse_project_contract_vintage(_declaration(direct_upgrade_floor=floor))
