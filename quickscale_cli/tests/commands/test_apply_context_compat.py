"""Positional compatibility for the re-exported ApplyContext constructor."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

from quickscale_cli.commands.apply_command import ApplyContext


def test_historical_positional_slots_keep_their_meaning(tmp_path: Path) -> None:
    """The tenth positional argument still selects contract adoption."""
    ctx = ApplyContext(
        tmp_path / "quickscale.yml",
        Mock(),
        tmp_path,
        Mock(),
        None,
        {},
        Mock(),
        False,
        False,
        True,
        False,
        False,
        None,
        None,
        False,
        None,
    )

    assert ctx.confirm_contract_adoption is True
    assert ctx.first_provision is None
    assert ctx.docker_namespace is None
