"""Tests for the durable purge-authority location contract (SA410).

A production process must name an absolute journal directory on a persistent
volume; a development process keeps the default under ``BASE_DIR``.  A missing
store is created only when the project retains no recovery point and no live
purge history, and the system check reports an undeclared production location
only when a journal consumer is installed.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.core.checks.registry import registry as check_registry

import quickscale_core.runtime as runtime
from quickscale_core.purge_authority import (
    PurgeAuthorityError,
    get_purge_authority_directory,
)
from quickscale_core.runtime import purge_authority as location


def _settings(
    monkeypatch: pytest.MonkeyPatch,
    *,
    base_dir: Path,
    debug: bool,
    declared: str = "",
) -> None:
    monkeypatch.setattr(
        location._conf,
        "settings",
        SimpleNamespace(
            BASE_DIR=base_dir,
            DEBUG=debug,
            QS_PURGE_AUTHORITY_DIRECTORY=declared,
        ),
    )


def _apps(monkeypatch: pytest.MonkeyPatch, *, installed: bool) -> None:
    monkeypatch.setattr(
        location,
        "apps",
        SimpleNamespace(is_installed=lambda _label: installed),
    )


def test_development_process_keeps_the_default_journal_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(monkeypatch, base_dir=tmp_path, debug=True)

    assert location.configured_purge_authority_directory() == (
        get_purge_authority_directory(tmp_path)
    )


def test_production_refuses_without_a_declared_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(monkeypatch, base_dir=tmp_path, debug=False)
    monkeypatch.delenv("QS_PURGE_AUTHORITY_DIRECTORY", raising=False)

    with pytest.raises(PurgeAuthorityError, match="QS_PURGE_AUTHORITY_DIRECTORY"):
        location.configured_purge_authority_directory()


def test_declared_directory_wins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    volume = Path("/data/quickscale/purge-authority")
    _settings(
        monkeypatch,
        base_dir=Path("/app"),
        debug=False,
        declared=str(volume),
    )

    assert location.configured_purge_authority_directory() == volume


def test_relative_declaration_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(
        monkeypatch,
        base_dir=tmp_path / "app",
        debug=False,
        declared="volume/purge-authority",
    )

    with pytest.raises(PurgeAuthorityError, match="absolute"):
        location.configured_purge_authority_directory()


def test_declaration_inside_the_checkout_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base_dir = tmp_path / "app"
    _settings(
        monkeypatch,
        base_dir=base_dir,
        debug=False,
        declared=str(base_dir / "purge-authority"),
    )

    with pytest.raises(PurgeAuthorityError, match="inside the application checkout"):
        location.configured_purge_authority_directory()


def test_declared_temporary_directory_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(
        monkeypatch,
        base_dir=Path("/app"),
        debug=False,
        declared=str(tmp_path),
    )
    monkeypatch.delenv("QS_ALLOW_LOCAL_PURGE_AUTHORITY", raising=False)

    with pytest.raises(PurgeAuthorityError, match="temporary directory"):
        location.configured_purge_authority_directory()


def test_temporary_checkout_does_not_exempt_an_ephemeral_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(
        monkeypatch,
        base_dir=tmp_path,
        debug=False,
        declared="/dev/shm/quickscale-purge-authority",
    )
    monkeypatch.delenv("QS_ALLOW_LOCAL_PURGE_AUTHORITY", raising=False)

    with pytest.raises(PurgeAuthorityError, match="temporary directory"):
        location.configured_purge_authority_directory()


def test_environment_declaration_is_read_without_a_settings_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    volume = Path("/data/quickscale/purge-authority")
    _settings(monkeypatch, base_dir=Path("/app"), debug=False)
    monkeypatch.setenv("QS_PURGE_AUTHORITY_DIRECTORY", str(volume))

    assert location.configured_purge_authority_directory() == volume


def test_ensure_creates_a_fresh_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(monkeypatch, base_dir=tmp_path, debug=True)

    directory = location.ensure_purge_authority_store(
        retained_recovery_points=False,
    )

    assert directory == get_purge_authority_directory(tmp_path)
    assert directory.is_dir()
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700


def test_ensure_hardens_an_existing_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(monkeypatch, base_dir=tmp_path, debug=True)
    directory = get_purge_authority_directory(tmp_path)
    directory.mkdir(parents=True)
    os.chmod(directory, 0o777)

    assert (
        location.ensure_purge_authority_store(retained_recovery_points=False)
        == directory
    )
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700


def test_ensure_refuses_when_a_recovery_point_exists(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(monkeypatch, base_dir=tmp_path, debug=True)

    with pytest.raises(PurgeAuthorityError, match="Retained recovery points"):
        location.ensure_purge_authority_store(retained_recovery_points=True)

    assert not get_purge_authority_directory(tmp_path).exists()


def test_retained_recovery_points_query_the_persistence_seam(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from quickscale_core.dr_engine import persistence

    monkeypatch.setattr(persistence, "get_newest_live_snapshot", lambda: None)
    monkeypatch.setattr(persistence, "get_newest_live_artifact", lambda: object())

    assert location._has_retained_recovery_points() is True


def test_retained_recovery_points_are_absent_without_an_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from quickscale_core.dr_engine import persistence
    from quickscale_core.dr_engine.primitives import BackupConfigurationError

    def fail() -> object:
        raise BackupConfigurationError("persistence is not registered")

    monkeypatch.setattr(persistence, "get_newest_live_snapshot", fail)

    assert location._has_retained_recovery_points() is False


def test_check_reports_an_undeclared_production_location(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(monkeypatch, base_dir=tmp_path, debug=False)
    _apps(monkeypatch, installed=True)
    monkeypatch.delenv("QS_PURGE_AUTHORITY_DIRECTORY", raising=False)

    messages = location.check_purge_authority_location()

    assert [message.id for message in messages] == ["quickscale_purge_authority.E001"]
    assert "QS_PURGE_AUTHORITY_DIRECTORY" in messages[0].msg
    assert messages[0].hint is not None
    assert "persistent volume" in messages[0].hint


def test_check_accepts_a_declared_production_location(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(
        monkeypatch,
        base_dir=Path("/app"),
        debug=False,
        declared="/data/quickscale/purge-authority",
    )
    _apps(monkeypatch, installed=True)

    assert location.check_purge_authority_location() == []


def test_check_is_inert_in_development(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(monkeypatch, base_dir=tmp_path, debug=True)
    _apps(monkeypatch, installed=True)

    assert location.check_purge_authority_location() == []


def test_check_is_inert_for_bootstrap_command_modes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(monkeypatch, base_dir=tmp_path, debug=False)
    _apps(monkeypatch, installed=True)
    monkeypatch.delenv("QS_ALLOW_LOCAL_PURGE_AUTHORITY", raising=False)
    monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")

    assert location.check_purge_authority_location() == []


def test_check_skips_a_project_without_a_journal_consumer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(monkeypatch, base_dir=tmp_path, debug=False)
    _apps(monkeypatch, installed=False)

    assert location.check_purge_authority_location() == []


def test_check_registration_is_idempotent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(location, "_check_registered", False)
    before = tuple(check_registry.registered_checks)
    try:
        location.register_purge_authority_check()
        location.register_purge_authority_check()
        matches = [
            check
            for check in check_registry.registered_checks
            if check is location.check_purge_authority_location
        ]
    finally:
        check_registry.registered_checks = list(before)

    assert len(matches) == 1


def test_runtime_exports_the_location_helpers() -> None:
    for name in (
        "check_purge_authority_location",
        "configured_purge_authority_directory",
        "ensure_purge_authority_store",
        "register_purge_authority_check",
    ):
        assert getattr(runtime, name) is getattr(location, name)
