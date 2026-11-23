"""Shared isolation for development-command tests."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _clear_inherited_compose_selectors(monkeypatch):
    """Keep an operator shell's census and file selectors out of tests."""
    monkeypatch.delenv("_QS_COMPOSE_CONFIG_DIGEST", raising=False)
    monkeypatch.delenv("COMPOSE_FILE", raising=False)
