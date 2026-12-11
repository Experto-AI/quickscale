"""Shared pytest options for the QuickScale UI kit tests."""

from __future__ import annotations


def pytest_addoption(parser) -> None:
    """Add the kit browser snapshot update switch."""
    parser.addoption(
        "--update-kit-snapshots",
        action="store_true",
        default=False,
        help=(
            "Rewrite the kit browser snapshot references under tests/snapshots/. "
            "Review every rewritten reference before committing it."
        ),
    )
