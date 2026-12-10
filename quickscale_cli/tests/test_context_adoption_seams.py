"""Defining-module seams for the apply context's adoption checks."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest

from quickscale_cli.commands import _context
from quickscale_core.schema.state_schema import ProjectState, QuickScaleState


def _state() -> QuickScaleState:
    return QuickScaleState(
        version="1",
        project=ProjectState(
            slug="myapp",
            package="myapp",
            theme="showcase_react",
            created_at="2025-01-01T00:00:00",
            last_applied="2025-01-01T00:00:00",
        ),
    )


class _Context:
    def __init__(self, state: QuickScaleState, output_path: Path) -> None:
        self.existing_state = state
        self.output_path = output_path


def test_pending_adoption_checks_use_the_defining_module(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from quickscale_cli.commands import _contract_vintage_support

    mechanical = Mock(return_value=["sentinel"])
    package = Mock(return_value=["sentinel"])
    automatic = Mock(return_value=["sentinel"])
    monkeypatch.setattr(
        _contract_vintage_support,
        "applied_mechanical_step_classes",
        Mock(return_value=frozenset()),
    )
    monkeypatch.setattr(
        _contract_vintage_support, "pending_mechanical_step_ids", mechanical
    )
    monkeypatch.setattr(_contract_vintage_support, "pending_package_step_ids", package)
    monkeypatch.setattr(
        _contract_vintage_support, "pending_automatic_step_ids", automatic
    )
    ctx = _Context(_state(), tmp_path)

    assert _context._context_has_pending_mechanical_adoption(ctx) is True
    assert _context._context_has_pending_package_adoption(ctx) is True
    assert _context._context_has_pending_automatic_adoption(ctx) is True
    mechanical.assert_called_once()
    package.assert_called_once_with(ctx.existing_state, tmp_path)
    automatic.assert_called_once_with(ctx.existing_state, tmp_path)
