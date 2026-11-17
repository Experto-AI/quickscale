"""Tests for the purge-history table registry that scopes DR database dumps."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from quickscale_core import purge_authority


@pytest.fixture(autouse=True)
def _isolated_registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep one test's registration out of every other test's dump command."""
    monkeypatch.setattr(purge_authority, "_PURGE_HISTORY_TABLES", set())
    yield


def test_register_purge_history_table_declares_the_table() -> None:
    purge_authority.register_purge_history_table("quickscale_orgs_purgehistory")

    assert purge_authority.registered_purge_history_tables() == (
        "quickscale_orgs_purgehistory",
    )


def test_registration_is_idempotent() -> None:
    purge_authority.register_purge_history_table("quickscale_orgs_purgehistory")
    purge_authority.register_purge_history_table("quickscale_orgs_purgehistory")

    assert purge_authority.registered_purge_history_tables() == (
        "quickscale_orgs_purgehistory",
    )


def test_registered_tables_are_sorted() -> None:
    purge_authority.register_purge_history_table("zzz_history")
    purge_authority.register_purge_history_table("aaa_history")

    assert purge_authority.registered_purge_history_tables() == (
        "aaa_history",
        "zzz_history",
    )


def test_table_name_is_stripped() -> None:
    purge_authority.register_purge_history_table("  quickscale_orgs_purgehistory  ")

    assert purge_authority.registered_purge_history_tables() == (
        "quickscale_orgs_purgehistory",
    )


def test_non_string_table_name_is_refused() -> None:
    with pytest.raises(TypeError, match="must be a string"):
        purge_authority.register_purge_history_table(42)  # type: ignore[arg-type]


def test_empty_table_name_is_refused() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        purge_authority.register_purge_history_table("   ")
