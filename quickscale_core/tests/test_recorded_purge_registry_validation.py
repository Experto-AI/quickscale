"""Validation tests for the live-tombstone table registry."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from quickscale_core import _recorded_purge_registry as registry


@pytest.fixture(autouse=True)
def _isolated_registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep one test's registration out of every other test's source set."""
    monkeypatch.setattr(registry, "_RECORDED_PURGE_SOURCES", {})
    yield


def test_registration_stores_the_default_column_names() -> None:
    registry.register_recorded_purge_table("orgs_tombstone")

    assert registry.registered_recorded_purge_tables() == ("orgs_tombstone",)
    source = registry.registered_recorded_purge_sources()[0]
    assert source.table_name == "orgs_tombstone"
    assert source.organization_column == "organization_id"
    assert source.purged_at_column == "purged_at"


def test_registration_accepts_explicit_columns() -> None:
    registry.register_recorded_purge_table(
        "orgs_tombstone",
        organization_column="org_id",
        purged_at_column="removed_at",
    )

    source = registry.registered_recorded_purge_sources()[0]
    assert source.organization_column == "org_id"
    assert source.purged_at_column == "removed_at"


def test_registration_is_idempotent() -> None:
    registry.register_recorded_purge_table("orgs_tombstone")
    registry.register_recorded_purge_table("orgs_tombstone")

    assert registry.registered_recorded_purge_tables() == ("orgs_tombstone",)


@pytest.mark.parametrize(
    "value", ["", "  ", "1table", "table-name", "table name", "a;b"]
)
def test_registration_refuses_a_malformed_identifier(value: str) -> None:
    with pytest.raises(ValueError, match="plain SQL identifier"):
        registry.register_recorded_purge_table(value)


def test_registration_refuses_a_non_string_identifier() -> None:
    with pytest.raises(TypeError, match="must be a string"):
        registry.register_recorded_purge_table(42)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="organization column must be a string"):
        registry.register_recorded_purge_table(
            "orgs_tombstone",
            organization_column=42,  # type: ignore[arg-type]
        )
