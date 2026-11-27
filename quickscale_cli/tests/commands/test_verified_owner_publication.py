"""Regression controls for publishing a verified namespace owner."""

from __future__ import annotations

from pathlib import Path

import pytest

from quickscale_cli.commands._steps_recovery import (
    _StartupRefusal,
    publish_verified_owner,
)
from quickscale_cli.utils._compose_start_lock import (
    claim_namespace_owner,
    namespace_owner_database,
)


def _database() -> dict[str, object]:
    return {
        "service": "db",
        "container": "test87_db",
        "storage_volume": "test87_postgres_data",
        "storage_target": "/var/lib/postgresql",
        "data_directory": "/var/lib/postgresql/18/docker",
        "database": "test87",
        "system_identifier": "7412345678901234567",
        "database_oid": "16384",
        "volume_created_at": "2026-11-25T00:00:00Z",
    }


def _evidence() -> dict[str, object]:
    return {
        "compose": {"project": "test87", "digest": "digest"},
        "daemon": {"id": "daemon-a"},
        "volumes": [
            {
                "key": "postgres_data",
                "name": "test87_postgres_data",
                "created_at": "2026-11-25T00:00:00Z",
            }
        ],
        "database": _database(),
    }


def test_matching_evidence_in_another_checkout_cannot_inherit_the_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The owner check precedes the matching-record fast path."""
    monkeypatch.setenv("HOME", str(tmp_path))
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    claim_namespace_owner(
        "test87",
        first,
        database=_database(),
        daemon="daemon-a",
    )

    with pytest.raises(_StartupRefusal, match="claimed by the checkout"):
        publish_verified_owner(second, _evidence())

    assert namespace_owner_database("test87") == _database()


def test_matching_evidence_in_the_owning_checkout_is_a_no_op(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The admitted owner keeps its existing matching record."""
    monkeypatch.setenv("HOME", str(tmp_path))
    first = tmp_path / "first"
    first.mkdir()
    claim_namespace_owner(
        "test87",
        first,
        database=_database(),
        daemon="daemon-a",
    )

    publish_verified_owner(first, _evidence())

    assert namespace_owner_database("test87") == _database()
