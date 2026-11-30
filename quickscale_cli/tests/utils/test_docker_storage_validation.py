"""Validation tests for the read-only Compose database storage checks.

Each check must refuse an unproved or non-ordinary storage shape instead of
guessing that a resolved Compose model is safe to migrate on.
"""

from __future__ import annotations

import json

import pytest

import quickscale_cli.utils._docker_storage as _docker_storage


def test_declared_environment_parses_a_compose_environment_list() -> None:
    """A list-form environment keeps only entries that declare a value."""
    service = {
        "environment": [
            "PGDATA=/var/lib/postgresql/data",
            "POSTGRES_DB=app",
            "IGNORED",
            7,
        ]
    }

    assert _docker_storage._declared_environment(service) == {
        "PGDATA": "/var/lib/postgresql/data",
        "POSTGRES_DB": "app",
    }


def test_stock_data_directory_refuses_a_non_string_image() -> None:
    """An image reference that is not a string has no provable layout."""
    assert _docker_storage.stock_data_directory(None) is None


def test_stock_data_directory_refuses_an_unsupported_major() -> None:
    """Majors below the supported floor have no recorded data directory."""
    assert _docker_storage.stock_data_directory("postgres:9.6") is None


def test_command_tokens_reads_a_sequence() -> None:
    """A list-form command is preserved as string tokens."""
    assert _docker_storage._command_tokens(["postgres", "-D", 5]) == [
        "postgres",
        "-D",
        "5",
    ]


def test_command_tokens_refuses_an_unbalanced_quote() -> None:
    """A shell string that cannot be split is unprovable, not empty."""
    assert _docker_storage._command_tokens('postgres "unterminated') is None


def test_command_tokens_ignores_a_non_command_value() -> None:
    """A scalar that is not a command contributes no tokens."""
    assert _docker_storage._command_tokens(42) == []


@pytest.mark.parametrize(
    "service",
    [
        {"entrypoint": ["postgres", "-D", "/tmp"]},
        {"command": ["postgres", "-D/tmp"]},
        {"command": ["postgres", "--data-directory=/tmp"]},
        {"command": ["postgres", "-c", "data_directory=/tmp"]},
        {"command": ["postgres", "-cdata_directory=/tmp"]},
    ],
)
def test_command_data_override_refuses_each_documented_override(
    service: dict[str, object],
) -> None:
    """Every documented PostgreSQL command spelling is refused."""
    assert (
        _docker_storage._command_data_override(service)
        == "the PostgreSQL command overrides the data directory"
    )


def test_command_data_override_refuses_an_unparseable_command() -> None:
    """An unparseable service command cannot prove the data directory."""
    assert (
        _docker_storage._command_data_override({"command": 'postgres "unterminated'})
        == "the PostgreSQL command cannot be parsed"
    )


def test_volume_declaration_conflict_refuses_unreadable_json() -> None:
    """A Compose volume model that is not JSON is unreadable."""
    assert (
        _docker_storage._volume_declaration_conflict("{not json", "vol")
        == "the Compose volume model is unreadable"
    )


def test_volume_declaration_conflict_requires_a_volumes_mapping() -> None:
    """A model without a volumes mapping declares no named volume."""
    assert (
        _docker_storage._volume_declaration_conflict(json.dumps({}), "vol")
        == "the PostgreSQL named volume declaration is missing"
    )


def test_mount_overlap_conflict_refuses_extra_storage_sources() -> None:
    """volumes_from and tmpfs leave the storage shape unresolved."""
    for service in ({"volumes_from": ["db"]}, {"tmpfs": ["/tmp"]}):
        assert (
            _docker_storage._mount_overlap_conflict(service, "/var/lib/postgresql")
            == "the PostgreSQL service has additional unresolved storage mounts"
        )


def test_mount_overlap_conflict_requires_inspectable_mounts() -> None:
    """A non-list volumes value has no mounts to inspect."""
    assert (
        _docker_storage._mount_overlap_conflict(
            {"volumes": "dbdata"}, "/var/lib/postgresql"
        )
        == "the PostgreSQL service has no inspectable mounts"
    )


def test_mount_overlap_conflict_refuses_an_uninspectable_mount() -> None:
    """A short-form mount string carries no inspectable target."""
    assert (
        _docker_storage._mount_overlap_conflict(
            {"volumes": ["/var/lib/postgresql"]}, "/var/lib/postgresql"
        )
        == "the PostgreSQL service has an uninspectable mount"
    )


def test_mount_overlap_conflict_refuses_a_subpath_mount() -> None:
    """A subpath mount does not cover the whole named volume."""
    service = {
        "volumes": [
            {
                "type": "volume",
                "target": "/var/lib/postgresql",
                "volume": {"subpath": "data"},
            }
        ]
    }

    assert (
        _docker_storage._mount_overlap_conflict(service, "/var/lib/postgresql")
        == "the PostgreSQL volume mount at '/var/lib/postgresql' uses a subpath"
    )


def test_database_storage_conflict_requires_the_supported_volume_target() -> None:
    """A named volume elsewhere does not cover PostgreSQL's storage path."""
    assert (
        _docker_storage.database_storage_conflict(
            "{}", {}, "/var/lib/postgresql/data", "vol"
        )
        == "the PostgreSQL named volume does not cover the supported storage path"
    )
