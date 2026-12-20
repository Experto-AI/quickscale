"""Unit tests for the restore source and target boundary selection."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from quickscale_core.dr_engine import _prune, _remote, _restore_boundary
from quickscale_core.dr_engine._recovery_compatibility import (
    RestoreResult,
    RestoreWarning,
)
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked

_SOURCE_SETTINGS = {
    "ENGINE": "django.db.backends.postgresql",
    "HOST": "source.example",
    "PORT": "5432",
    "NAME": "source_db",
    "USER": "reader",
}
_TARGET_SETTINGS = {
    "ENGINE": "django.db.backends.postgresql",
    "HOST": "target.example",
    "PORT": "5432",
    "NAME": "target_db",
}
_ARTIFACT = SimpleNamespace(
    metadata_json={
        "source_database_identity": {
            "engine": "django.db.backends.postgresql",
            "host": "source.example",
            "port": "5432",
            "name": "source_db",
        },
        "source_purge_history": [],
    }
)


def test_source_boundary_settings_returns_declared_source_settings() -> None:
    source_connection = SimpleNamespace(settings=dict(_SOURCE_SETTINGS))
    with (
        patch.object(
            _restore_boundary._cross_database,
            "_declared_source_url",
            return_value="postgresql://reader@source.example:5432/source_db",
        ),
        patch.object(
            _restore_boundary._cross_database,
            "_resolve_source_connection",
            return_value=source_connection,
        ) as resolver,
    ):
        settings = _restore_boundary._source_boundary_settings(
            artifact=_ARTIFACT,
            target_settings=_TARGET_SETTINGS,
            recorded_source_metadata=None,
            source_lost_confirmation=None,
        )

    assert settings == _SOURCE_SETTINGS
    resolver.assert_called_once()


@pytest.mark.parametrize(
    ("source_lost", "target_settings", "declared"),
    [
        (
            "source_db",
            _TARGET_SETTINGS,
            "postgresql://reader@source.example:5432/source_db",
        ),
    ],
)
def test_source_boundary_settings_skips_where_no_second_boundary_applies(
    source_lost: str | None,
    target_settings: dict[str, str],
    declared: str,
) -> None:
    with patch.object(
        _restore_boundary._cross_database,
        "_declared_source_url",
        return_value=declared,
    ):
        assert (
            _restore_boundary._source_boundary_settings(
                artifact=_ARTIFACT,
                target_settings=target_settings,
                recorded_source_metadata=None,
                source_lost_confirmation=source_lost,
            )
            is None
        )


@pytest.mark.parametrize(
    ("recorded_host", "target_host", "target_port"),
    [
        ("/run/pg/primary", "/run/pg/Primary", "5432"),
    ],
)
def test_source_boundary_settings_ambiguous_identity_acquires_source_boundary(
    recorded_host: str,
    target_host: str,
    target_port: str,
) -> None:
    """Lossy recorded identities cannot prove the target is the source catalog.

    A case-distinct socket directory must fall through to acquiring the
    declared source boundary instead of skipping it as same-catalog.
    (A blank target port instead resolves to the effective port capture
    recorded; see the omitted-port control below.)
    """
    artifact = SimpleNamespace(
        metadata_json={
            "source_database_identity": {
                "engine": "django.db.backends.postgresql",
                "host": recorded_host,
                "port": "5432",
                "name": "source_db",
            },
            "source_purge_history": [],
        }
    )
    source_connection = SimpleNamespace(settings=dict(_SOURCE_SETTINGS))
    with (
        patch.object(
            _restore_boundary._cross_database,
            "_declared_source_url",
            return_value="postgresql://reader@source.example:5432/source_db",
        ),
        patch.object(
            _restore_boundary._cross_database,
            "_resolve_source_connection",
            return_value=source_connection,
        ) as resolver,
    ):
        settings = _restore_boundary._source_boundary_settings(
            artifact=artifact,
            target_settings={
                "ENGINE": "django.db.backends.postgresql",
                "HOST": target_host,
                "PORT": target_port,
                "NAME": "source_db",
            },
            recorded_source_metadata=None,
            source_lost_confirmation=None,
        )

    assert settings == _SOURCE_SETTINGS
    resolver.assert_called_once()


def test_source_boundary_settings_recorded_default_port_proves_same_catalog() -> None:
    """A recorded 5432 is the effective capture port like any other.

    Capture records the effective port (the settings port, else ``PGPORT``,
    else the 5432 default), so a recorded 5432 matching an explicit target
    proves the same catalog through the normal path and skips the source
    boundary instead of taking the target boundary as a sentinel case.
    """
    target_settings = {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": "source.example",
        "PORT": "5432",
        "NAME": "source_db",
    }
    with (
        patch.object(
            _restore_boundary._cross_database,
            "_declared_source_url",
            return_value="",
        ),
        patch.object(
            _restore_boundary._cross_database,
            "_resolve_source_connection",
        ) as resolver,
    ):
        settings = _restore_boundary._source_boundary_settings(
            artifact=_ARTIFACT,
            target_settings=target_settings,
            recorded_source_metadata=None,
            source_lost_confirmation=None,
        )

    assert settings is None
    resolver.assert_not_called()


def test_source_boundary_settings_omitted_target_port_proves_same_catalog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An omitted target port resolves to the recorded effective port.

    Generated projects carry port-omitting PostgreSQL URLs, so a fresh
    capture restored in place must prove the same catalog through the
    effective port (settings port, else ``PGPORT``, else 5432) instead of
    refusing as cross-catalog.  With ``PGPORT`` pointing elsewhere the
    effective ports differ and admission falls through to the declared
    source boundary, which refuses without a declaration.
    """
    monkeypatch.delenv("PGPORT", raising=False)
    target_settings = {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": "source.example",
        "PORT": "",
        "NAME": "source_db",
    }
    with patch.object(
        _restore_boundary._cross_database,
        "_declared_source_url",
        return_value="",
    ):
        assert (
            _restore_boundary._source_boundary_settings(
                artifact=_ARTIFACT,
                target_settings=target_settings,
                recorded_source_metadata=None,
                source_lost_confirmation=None,
            )
            is None
        )

        monkeypatch.setenv("PGPORT", "5544")
        with pytest.raises(BackupRestoreBlocked, match="QS_BACKUPS_SOURCE_DB_URL"):
            _restore_boundary._source_boundary_settings(
                artifact=_ARTIFACT,
                target_settings=target_settings,
                recorded_source_metadata=None,
                source_lost_confirmation=None,
            )

        monkeypatch.delenv("PGPORT", raising=False)
        monkeypatch.setenv("PGSERVICE", "svc")
        from quickscale_core.dr_engine.primitives import BackupConfigurationError

        with pytest.raises(BackupConfigurationError, match="PGSERVICE"):
            _restore_boundary._source_boundary_settings(
                artifact=_ARTIFACT,
                target_settings=target_settings,
                recorded_source_metadata=None,
                source_lost_confirmation=None,
            )

        monkeypatch.delenv("PGSERVICE", raising=False)
        monkeypatch.setenv("PGHOSTADDR", "127.0.0.2")
        from quickscale_core.dr_engine.primitives import BackupConfigurationError

        with pytest.raises(BackupConfigurationError, match="PGHOSTADDR"):
            _restore_boundary._source_boundary_settings(
                artifact=_ARTIFACT,
                target_settings={**target_settings, "PORT": "5432"},
                recorded_source_metadata=None,
                source_lost_confirmation=None,
            )


def test_source_database_identity_records_effective_port(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A blank capture PORT records the PGPORT-effective port, not 5432."""
    from quickscale_core.dr_engine import _metadata

    monkeypatch.setenv("PGPORT", "5544")
    blank_port = {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": "db.example",
        "PORT": "",
        "NAME": "catalog",
    }
    assert _metadata._source_database_identity(blank_port)["port"] == "5544"
    assert (
        _metadata._source_database_identity({**blank_port, "PORT": "5432"})["port"]
        == "5432"
    )

    from quickscale_core.dr_engine.primitives import BackupConfigurationError

    monkeypatch.setenv("PGSERVICE", "svc")
    with pytest.raises(BackupConfigurationError, match="PGSERVICE"):
        _metadata._source_database_identity(blank_port)
    with pytest.raises(BackupConfigurationError, match="PGSERVICE"):
        _metadata._source_database_identity({**blank_port, "PORT": "5432"})

    monkeypatch.delenv("PGSERVICE", raising=False)
    with pytest.raises(BackupConfigurationError, match="service"):
        _metadata._source_database_identity(
            {**blank_port, "OPTIONS": {"service": "svc"}}
        )

    monkeypatch.setenv("PGHOSTADDR", "127.0.0.2")
    with pytest.raises(BackupConfigurationError, match="PGHOSTADDR"):
        _metadata._source_database_identity({**blank_port, "PORT": "5432"})


def test_source_boundary_settings_refuses_a_missing_source_declaration() -> None:
    with (
        patch.object(
            _restore_boundary._cross_database,
            "_declared_source_url",
            return_value="",
        ),
        pytest.raises(BackupRestoreBlocked, match="QS_BACKUPS_SOURCE_DB_URL"),
    ):
        _restore_boundary._source_boundary_settings(
            artifact=_ARTIFACT,
            target_settings=_TARGET_SETTINGS,
            recorded_source_metadata=None,
            source_lost_confirmation=None,
        )


def test_source_boundary_settings_refuses_a_mismatched_lost_source() -> None:
    with (
        patch.object(
            _restore_boundary._cross_database,
            "_declared_source_url",
            return_value="",
        ),
        pytest.raises(BackupRestoreBlocked, match="does not match"),
    ):
        _restore_boundary._source_boundary_settings(
            artifact=_ARTIFACT,
            target_settings=_TARGET_SETTINGS,
            recorded_source_metadata=None,
            source_lost_confirmation="other_db",
        )


def test_source_boundary_settings_refuses_lost_ack_for_an_in_place_restore() -> None:
    with (
        patch.object(
            _restore_boundary._cross_database,
            "_declared_source_url",
            return_value="",
        ),
        pytest.raises(BackupRestoreBlocked, match="does not apply"),
    ):
        _restore_boundary._source_boundary_settings(
            artifact=_ARTIFACT,
            target_settings={
                "ENGINE": "django.db.backends.postgresql",
                "HOST": "source.example",
                "PORT": "5432",
                "NAME": "source_db",
            },
            recorded_source_metadata=None,
            source_lost_confirmation="source_db",
        )


def test_source_boundary_settings_refuses_an_unprovable_partial_identity() -> None:
    partial = SimpleNamespace(metadata_json={"source_purge_history": []})
    with (
        patch.object(
            _restore_boundary._cross_database,
            "_declared_source_url",
            return_value="",
        ),
        pytest.raises(BackupRestoreBlocked, match="only one of"),
    ):
        _restore_boundary._source_boundary_settings(
            artifact=partial,
            target_settings=_TARGET_SETTINGS,
            recorded_source_metadata=None,
            source_lost_confirmation=None,
        )


def test_source_boundary_settings_refuses_serving_process_before_source_lookup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QS_SERVING_PROCESS", "1")
    with (
        patch.object(
            _restore_boundary._cross_database,
            "_declared_source_url",
        ) as declared_source,
        patch.object(
            _restore_boundary._cross_database,
            "_resolve_source_connection",
        ) as resolve_source,
    ):
        with pytest.raises(
            _restore_boundary.BackupConfigurationError,
            match="serving web service",
        ):
            _restore_boundary._source_boundary_settings(
                artifact=_ARTIFACT,
                target_settings=_TARGET_SETTINGS,
                recorded_source_metadata=None,
                source_lost_confirmation=None,
            )

    declared_source.assert_not_called()
    resolve_source.assert_not_called()


def test_restore_admission_resolves_snapshot_under_target_before_source_boundary() -> (
    None
):
    artifact = SimpleNamespace(metadata_json=_ARTIFACT.metadata_json)
    target_lease = object()
    events: list[Any] = []

    @contextmanager
    def target_boundary(*_args: Any, **_kwargs: Any) -> Any:
        events.append("target-enter")
        try:
            yield target_lease
        finally:
            events.append("target-exit")

    @contextmanager
    def source_boundary(**kwargs: Any) -> Any:
        events.append(("source-enter", kwargs["artifact"]))
        try:
            yield
        finally:
            events.append("source-exit")

    with (
        patch.object(
            _restore_boundary._lock,
            "catalog_maintenance_lease",
            target_boundary,
        ),
        patch.object(
            _restore_boundary,
            "source_boundary_lease",
            source_boundary,
        ),
        patch(
            "quickscale_core.dr_engine._restore._resolve_authoritative_snapshot_dump",
            side_effect=lambda snapshot_id: (
                events.append(("resolve-snapshot", snapshot_id)) or artifact
            ),
        ),
    ):
        with _restore_boundary.restore_admission(
            snapshot_id="snap-boundary",
            dry_run=False,
        ) as (lease, resolved_artifact):
            assert lease is target_lease
            assert resolved_artifact is artifact
            events.append("body")

    assert events == [
        "target-enter",
        ("resolve-snapshot", "snap-boundary"),
        ("source-enter", artifact),
        "body",
        "source-exit",
        "target-exit",
    ]


def test_restore_admission_dry_run_resolves_nothing() -> None:
    with (
        patch.object(
            _restore_boundary._lock,
            "catalog_maintenance_lease",
        ) as lease_factory,
        patch(
            "quickscale_core.dr_engine._restore._resolve_authoritative_snapshot_dump",
        ) as snapshot_resolver,
    ):
        with _restore_boundary.restore_admission(
            snapshot_id="snap-dry-run",
            dry_run=True,
        ) as (lease, artifact):
            assert lease is None
            assert artifact is None

    lease_factory.assert_not_called()
    snapshot_resolver.assert_not_called()


@pytest.mark.parametrize(
    "refusal",
    [
        BackupRestoreBlocked("malformed identity"),
        _restore_boundary.BackupConfigurationError("bad declaration"),
    ],
)
def test_source_boundary_settings_propagates_unprovable_identity(
    refusal: Exception,
) -> None:
    with (
        patch.object(
            _restore_boundary._cross_database,
            "_recorded_identity",
            side_effect=refusal,
        ),
        patch.object(
            _restore_boundary._cross_database,
            "_declared_source_url",
            return_value="postgresql://reader@source.example:5432/source_db",
        ),
        pytest.raises(type(refusal)),
    ):
        _restore_boundary._source_boundary_settings(
            artifact=_ARTIFACT,
            target_settings=_TARGET_SETTINGS,
            recorded_source_metadata=None,
            source_lost_confirmation=None,
        )


def test_storage_owner_boundary_skips_a_same_catalog_artifact_in_serving(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QS_SERVING_PROCESS", "1")
    artifact = SimpleNamespace(
        metadata_json={
            "source_database_identity": {
                "engine": "django.db.backends.postgresql",
                "host": "target.example",
                "port": "5432",
                "name": "target_db",
            },
            "source_purge_history": [],
        }
    )
    with (
        patch.object(
            _restore_boundary,
            "_default_catalog_connection_settings",
            return_value=_TARGET_SETTINGS,
        ),
        patch.object(
            _restore_boundary._connection,
            "_require_maintenance_scope",
        ) as scope_guard,
        patch.object(
            _restore_boundary._cross_database,
            "_declared_source_url",
        ) as declared,
    ):
        with _restore_boundary.storage_owner_boundary_lease(artifact):
            pass

    scope_guard.assert_not_called()
    declared.assert_not_called()


def test_storage_owner_boundary_refuses_unproven_foreign_storage() -> None:
    with (
        patch.object(
            _restore_boundary,
            "_default_catalog_connection_settings",
            return_value=_TARGET_SETTINGS,
        ),
        patch.object(
            _restore_boundary._cross_database,
            "_declared_source_url",
            return_value="",
        ),
        patch.object(
            _restore_boundary._lock,
            "catalog_maintenance_lease",
        ) as lease,
        pytest.raises(BackupRestoreBlocked, match="QS_BACKUPS_SOURCE_DB_URL"),
    ):
        with _restore_boundary.storage_owner_boundary_lease(_ARTIFACT):
            pass

    lease.assert_not_called()


def test_storage_owner_boundary_holds_foreign_source_catalog(
    tmp_path: Any,
) -> None:
    source_connection = SimpleNamespace(settings=dict(_SOURCE_SETTINGS))

    @contextmanager
    def boundary(*_args: Any, **_kwargs: Any) -> Any:
        yield "foreign-boundary"

    with (
        patch.object(
            _restore_boundary,
            "_default_catalog_connection_settings",
            return_value=_TARGET_SETTINGS,
        ),
        patch.object(
            _restore_boundary._cross_database,
            "_declared_source_url",
            return_value="postgresql://reader@source.example:5432/source_db",
        ),
        patch.object(
            _restore_boundary._cross_database,
            "_resolve_source_connection",
            return_value=source_connection,
        ),
        patch.object(
            _restore_boundary._restore_preflight,
            "_configured_base_dir",
            return_value=tmp_path,
        ),
        patch.object(
            _restore_boundary._lock,
            "catalog_maintenance_lease",
            side_effect=boundary,
        ) as lease_factory,
    ):
        with _restore_boundary.storage_owner_boundary_lease(_ARTIFACT):
            assert lease_factory.call_count == 1

    lease_factory.assert_called_once_with(tmp_path, _SOURCE_SETTINGS)


def _fake_prune_snapshot(
    *,
    pk: int,
    status: str,
    local_root_path: str,
    descriptors: dict[str, Any],
    authoritative_dump: Any = None,
    failure_note: str = "",
    remote_root_key: str = "",
) -> MagicMock:
    snapshot = MagicMock()
    snapshot.pk = pk
    snapshot.status = status
    snapshot.snapshot_id = f"snap-{pk}"
    snapshot.local_root_path = local_root_path
    snapshot.remote_root_key = remote_root_key
    snapshot.failure_note = failure_note
    snapshot.child_descriptors_json = descriptors
    snapshot.authoritative_dump = authoritative_dump
    snapshot.has_active_rollback_pin.return_value = False
    return snapshot


def test_prune_metadata_only_failed_capture_does_not_block_cleanup(
    tmp_path: Any,
) -> None:
    """A failed capture whose staging tree was removed prunes as metadata only.

    Capture removes the local staging tree on failure, leaving the row
    with its recorded root path and empty sidecar descriptors.  That row
    must not veto the whole prune pass: the dry run and the real prune
    agree, and an independently eligible linked point is still deleted.
    """
    from contextlib import nullcontext
    from datetime import datetime, timezone

    failed = _fake_prune_snapshot(
        pk=1,
        status="failed",
        local_root_path=str(tmp_path / "removed-root"),
        descriptors={"sidecars": {}},
    )
    eligible_artifact = SimpleNamespace(
        pk=9,
        status="ready",
        deleted_at=None,
        filename="database.dump",
        local_path="",
        remote_key="snapshots/snap-2/database.dump",
    )
    eligible = _fake_prune_snapshot(
        pk=2,
        status="ready",
        local_root_path=str(tmp_path),
        descriptors={"database": {"remote_key": "snapshots/snap-2/database.dump"}},
        authoritative_dump=eligible_artifact,
    )
    policy = SimpleNamespace(retention_days=1)
    with (
        patch.object(
            _prune._lock, "catalog_maintenance_lease", return_value=nullcontext()
        ),
        patch.object(_prune, "_in_enclosing_transaction", return_value=False),
        patch.object(
            _prune._django_timezone,
            "now",
            return_value=datetime(2026, 1, 1, tzinfo=timezone.utc),
        ),
        patch.object(
            _prune._persistence, "get_newest_live_snapshot", return_value=None
        ),
        patch.object(
            _prune._persistence, "get_newest_live_artifact", return_value=None
        ),
        patch.object(_prune._persistence, "iter_retained_snapshots", return_value=[]),
        patch.object(
            _prune._persistence,
            "iter_expired_snapshots",
            side_effect=lambda cutoff: iter([failed, eligible]),
        ),
        patch.object(
            _prune._persistence,
            "iter_expired_unlinked_artifacts",
            side_effect=lambda cutoff: iter([]),
        ),
        patch.object(_prune._persistence, "save_snapshot") as save_snapshot,
        patch.object(_prune._persistence, "save_artifact"),
        patch.object(
            _prune._state, "_mark_snapshot_descriptors_deleted", return_value={}
        ),
        patch.object(_prune._remote, "_delete_snapshot_storage") as delete_storage,
    ):
        assert _prune.prune_expired_backups(policy=policy, dry_run=True) == 2
        assert _prune.prune_expired_backups(policy=policy) == 2

    assert save_snapshot.call_count == 2
    delete_storage.assert_called_once()


def test_prune_unlinked_snapshot_with_actual_storage_still_refuses(
    tmp_path: Any,
) -> None:
    """An unlinked point whose storage still exists keeps the refusal."""
    from contextlib import nullcontext
    from datetime import datetime, timezone

    existing_root = tmp_path / "still-present"
    existing_root.mkdir()
    stranded = _fake_prune_snapshot(
        pk=3,
        status="ready",
        local_root_path=str(existing_root),
        descriptors={"database": {"remote_key": "snapshots/snap-3/database.dump"}},
    )
    policy = SimpleNamespace(retention_days=1)
    with (
        patch.object(
            _prune._lock, "catalog_maintenance_lease", return_value=nullcontext()
        ),
        patch.object(_prune, "_in_enclosing_transaction", return_value=False),
        patch.object(
            _prune._django_timezone,
            "now",
            return_value=datetime(2026, 1, 1, tzinfo=timezone.utc),
        ),
        patch.object(
            _prune._persistence, "get_newest_live_snapshot", return_value=None
        ),
        patch.object(
            _prune._persistence, "get_newest_live_artifact", return_value=None
        ),
        patch.object(_prune._persistence, "iter_retained_snapshots", return_value=[]),
        patch.object(
            _prune._persistence,
            "iter_expired_snapshots",
            side_effect=lambda cutoff: iter([stranded]),
        ),
        patch.object(
            _prune._persistence,
            "iter_expired_unlinked_artifacts",
            side_effect=lambda cutoff: iter([]),
        ),
        patch.object(_prune._persistence, "save_snapshot"),
    ):
        with pytest.raises(BackupRestoreBlocked, match="backing storage"):
            _prune.prune_expired_backups(policy=policy, dry_run=True)
        with pytest.raises(BackupRestoreBlocked, match="backing storage"):
            _prune.prune_expired_backups(policy=policy)


def test_prune_inaccessible_storage_refuses_before_tombstone(
    tmp_path: Any,
) -> None:
    """Inaccessible recorded storage refuses instead of counting as absent."""
    from contextlib import nullcontext
    from datetime import datetime, timezone

    stranded = _fake_prune_snapshot(
        pk=4,
        status="failed",
        local_root_path=str(tmp_path / "inaccessible-root"),
        descriptors={"sidecars": {}},
    )
    policy = SimpleNamespace(retention_days=1)
    with (
        patch.object(
            _prune._lock, "catalog_maintenance_lease", return_value=nullcontext()
        ),
        patch.object(_prune, "_in_enclosing_transaction", return_value=False),
        patch.object(
            _prune._django_timezone,
            "now",
            return_value=datetime(2026, 1, 1, tzinfo=timezone.utc),
        ),
        patch.object(
            _prune._persistence, "get_newest_live_snapshot", return_value=None
        ),
        patch.object(
            _prune._persistence, "get_newest_live_artifact", return_value=None
        ),
        patch.object(_prune._persistence, "iter_retained_snapshots", return_value=[]),
        patch.object(
            _prune._persistence,
            "iter_expired_snapshots",
            side_effect=lambda cutoff: iter([stranded]),
        ),
        patch.object(
            _prune._persistence,
            "iter_expired_unlinked_artifacts",
            side_effect=lambda cutoff: iter([]),
        ),
        patch.object(
            _prune._remote,
            "_path_exists",
            side_effect=PermissionError("permission denied"),
        ),
        patch.object(_prune._persistence, "save_snapshot") as save_snapshot,
        pytest.raises(PermissionError, match="permission denied"),
    ):
        _prune.prune_expired_backups(policy=policy)

    save_snapshot.assert_not_called()


def test_storage_owner_is_foreign_under_inherited_hostaddr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An inherited host address disqualifies same-owner proof for deletion too."""
    from quickscale_core.dr_engine.primitives import BackupConfigurationError

    monkeypatch.setenv("PGHOSTADDR", "127.0.0.2")
    artifact = SimpleNamespace(
        metadata_json={
            "source_database_identity": {
                "engine": "django.db.backends.postgresql",
                "host": "target.example",
                "port": "5432",
                "name": "target_db",
            },
            "source_purge_history": [],
        }
    )
    with (
        patch.object(
            _restore_boundary,
            "_default_catalog_connection_settings",
            return_value=_TARGET_SETTINGS,
        ),
        pytest.raises(BackupConfigurationError, match="PGHOSTADDR"),
    ):
        _restore_boundary.artifact_storage_owner_is_foreign(artifact)


def test_snapshot_backing_storage_ignores_unusable_roots() -> None:
    """The working directory, its parents and the filesystem root are not storage."""
    for root in (".", "..", "/"):
        snapshot = SimpleNamespace(
            local_root_path=root,
            remote_root_key="",
            child_descriptors_json={},
            authoritative_dump=None,
        )
        assert _prune._snapshot_has_backing_storage(snapshot) is False


def test_storage_owner_refuses_under_inherited_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A service configuration disqualifies deletion ownership proof too."""
    from quickscale_core.dr_engine.primitives import BackupConfigurationError

    monkeypatch.setenv("PGSERVICE", "svc")
    artifact = SimpleNamespace(
        metadata_json={
            "source_database_identity": {
                "engine": "django.db.backends.postgresql",
                "host": "target.example",
                "port": "5432",
                "name": "target_db",
            },
            "source_purge_history": [],
        }
    )
    with (
        patch.object(
            _restore_boundary,
            "_default_catalog_connection_settings",
            return_value=_TARGET_SETTINGS,
        ),
        pytest.raises(BackupConfigurationError, match="PGSERVICE"),
    ):
        _restore_boundary.artifact_storage_owner_is_foreign(artifact)


@pytest.mark.parametrize("root", [".", "..", "/"])
def test_prune_unusable_root_is_metadata_only_in_both_modes(
    root: str,
    tmp_path: Any,
) -> None:
    """Documented unusable roots prune as metadata-only in dry and real modes."""
    from contextlib import nullcontext
    from datetime import datetime, timezone

    snapshot = _fake_prune_snapshot(
        pk=5,
        status="failed",
        local_root_path=root,
        descriptors={},
    )
    policy = SimpleNamespace(retention_days=1)
    with (
        patch.object(
            _prune._lock, "catalog_maintenance_lease", return_value=nullcontext()
        ),
        patch.object(_prune, "_in_enclosing_transaction", return_value=False),
        patch.object(
            _prune._django_timezone,
            "now",
            return_value=datetime(2026, 1, 1, tzinfo=timezone.utc),
        ),
        patch.object(
            _prune._persistence, "get_newest_live_snapshot", return_value=None
        ),
        patch.object(
            _prune._persistence, "get_newest_live_artifact", return_value=None
        ),
        patch.object(_prune._persistence, "iter_retained_snapshots", return_value=[]),
        patch.object(
            _prune._persistence,
            "iter_expired_snapshots",
            side_effect=lambda cutoff: iter([snapshot]),
        ),
        patch.object(
            _prune._persistence,
            "iter_expired_unlinked_artifacts",
            side_effect=lambda cutoff: iter([]),
        ),
        patch.object(_prune._persistence, "save_snapshot") as save_snapshot,
        patch.object(_prune._remote, "_delete_snapshot_storage") as delete_storage,
    ):
        assert _prune.prune_expired_backups(policy=policy, dry_run=True) == 1
        save_snapshot.assert_not_called()
        assert _prune.prune_expired_backups(policy=policy) == 1

    save_snapshot.assert_called_once()
    delete_storage.assert_not_called()
    assert snapshot.status == "deleted"


def test_declared_source_alias_refuses_inherited_redirection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A documented proxy alias never overrides inherited redirection."""
    from quickscale_core.dr_engine.primitives import BackupConfigurationError

    monkeypatch.setenv("PGHOSTADDR", "127.0.0.2")
    recorded = {
        "engine": "django.db.backends.postgresql",
        "host": "source.example",
        "port": "5432",
        "name": "source_db",
    }
    with pytest.raises(BackupConfigurationError, match="PGHOSTADDR"):
        _restore_boundary._cross_database._resolve_source_connection(
            "postgresql://reader@source.example:5432/source_db",
            recorded,
            allow_host_alias=True,
        )


def test_prune_preparation_failed_reserved_prefix_is_metadata_only(
    tmp_path: Any,
) -> None:
    """A reserved remote prefix from a failed preparation blocks no prune."""
    from contextlib import nullcontext
    from datetime import datetime, timezone

    snapshot = _fake_prune_snapshot(
        pk=6,
        status="failed",
        local_root_path=str(tmp_path / "gone"),
        descriptors={"sidecars": {}},
        failure_note="snapshot preparation failed: boom",
        remote_root_key="snapshots/snap-6",
    )
    assert _prune._snapshot_has_backing_storage(snapshot) is False
    later_failure = _fake_prune_snapshot(
        pk=7,
        status="failed",
        local_root_path=str(tmp_path / "gone"),
        descriptors={"sidecars": {}},
        failure_note="private remote upload failed",
        remote_root_key="snapshots/snap-7",
    )
    assert _prune._snapshot_has_backing_storage(later_failure) is True

    policy = SimpleNamespace(retention_days=1)
    with (
        patch.object(
            _prune._lock, "catalog_maintenance_lease", return_value=nullcontext()
        ),
        patch.object(_prune, "_in_enclosing_transaction", return_value=False),
        patch.object(
            _prune._django_timezone,
            "now",
            return_value=datetime(2026, 1, 1, tzinfo=timezone.utc),
        ),
        patch.object(
            _prune._persistence, "get_newest_live_snapshot", return_value=None
        ),
        patch.object(
            _prune._persistence, "get_newest_live_artifact", return_value=None
        ),
        patch.object(_prune._persistence, "iter_retained_snapshots", return_value=[]),
        patch.object(
            _prune._persistence,
            "iter_expired_snapshots",
            side_effect=lambda cutoff: iter([snapshot]),
        ),
        patch.object(
            _prune._persistence,
            "iter_expired_unlinked_artifacts",
            side_effect=lambda cutoff: iter([]),
        ),
        patch.object(_prune._persistence, "save_snapshot") as save_snapshot,
        patch.object(_prune._remote, "_delete_snapshot_storage") as delete_storage,
    ):
        assert _prune.prune_expired_backups(policy=policy, dry_run=True) == 1
        save_snapshot.assert_not_called()
        assert _prune.prune_expired_backups(policy=policy) == 1

    save_snapshot.assert_called_once()
    delete_storage.assert_not_called()
    assert snapshot.status == "deleted"


def test_unlinked_blank_root_snapshot_skips_the_storage_deleter() -> None:
    snapshot = SimpleNamespace(
        snapshot_id="blank-root",
        local_root_path="",
        remote_root_key="",
        child_descriptors_json={},
        authoritative_dump=None,
    )
    with patch.object(_remote, "_delete_snapshot_storage") as deleter:
        _prune._delete_snapshot_storage_under_lease(
            snapshot,
            policy=MagicMock(),
        )

    deleter.assert_not_called()


@pytest.mark.parametrize("root", ["", "././", "..", "/"])
def test_blank_snapshot_root_never_calls_rmtree_on_current_directory(
    root: str,
) -> None:
    snapshot = SimpleNamespace(
        snapshot_id="blank-root",
        local_root_path=root,
        remote_root_key="",
        child_descriptors_json={"database": {"remote_key": "remote-dump"}},
        authoritative_dump=None,
    )
    remote_deleter = MagicMock()
    with patch("quickscale_core.dr_engine._remote.shutil.rmtree") as rmtree:
        _remote._delete_snapshot_storage(
            snapshot,
            policy=MagicMock(),
            remote_deleter=remote_deleter,
        )

    rmtree.assert_not_called()
    remote_deleter.assert_called_once()


def test_source_boundary_lease_acquires_the_declared_source_catalog(
    tmp_path: Any,
) -> None:
    @contextmanager
    def boundary(base_dir: Any, settings: Any) -> Any:
        yield ("lease", base_dir, settings)

    with (
        patch.object(
            _restore_boundary,
            "_source_boundary_settings",
            return_value=_SOURCE_SETTINGS,
        ),
        patch.object(
            _restore_boundary._restore_preflight,
            "_configured_base_dir",
            return_value=tmp_path,
        ),
        patch.object(
            _restore_boundary._lock,
            "catalog_maintenance_lease",
            side_effect=boundary,
        ) as lease_factory,
    ):
        with _restore_boundary.source_boundary_lease(
            artifact=_ARTIFACT,
            target_settings=_TARGET_SETTINGS,
            recorded_source_metadata=None,
            source_lost_confirmation=None,
        ):
            assert lease_factory.call_count == 1

    lease_factory.assert_called_once_with(tmp_path, _SOURCE_SETTINGS)


def test_restore_boundaries_dry_run_takes_no_lease() -> None:
    with patch.object(
        _restore_boundary._lock, "catalog_maintenance_lease"
    ) as lease_factory:
        with _restore_boundary.restore_boundaries(
            artifact=None,
            dry_run=True,
        ) as lease:
            assert lease is None

    lease_factory.assert_not_called()


def test_restore_boundaries_uses_the_provided_target_lease_and_source_boundary(
    tmp_path: Any,
) -> None:
    target_lease = object()
    source_events: list[str] = []

    @contextmanager
    def source_boundary(*_args: Any, **_kwargs: Any) -> Any:
        source_events.append("enter")
        try:
            yield
        finally:
            source_events.append("exit")

    with (
        patch.object(
            _restore_boundary,
            "source_boundary_lease",
            side_effect=source_boundary,
        ) as source_lease,
        patch.object(
            _restore_boundary._lock,
            "_require_restore_lease",
        ) as require_lease,
    ):
        with _restore_boundary.restore_boundaries(
            artifact=None,
            target_settings=_TARGET_SETTINGS,
            dry_run=False,
            maintenance_lease=target_lease,
        ) as lease:
            assert lease is target_lease

    assert source_events == ["enter", "exit"]
    source_lease.assert_called_once_with(
        artifact=None,
        target_settings=_TARGET_SETTINGS,
        recorded_source_metadata=None,
        source_lost_confirmation=None,
    )
    require_lease.assert_called_once_with("django.db.backends.postgresql", target_lease)


def test_with_restore_boundary_skips_dry_run_and_wraps_execution(
    tmp_path: Any,
) -> None:
    source = SimpleNamespace(artifact=None)
    calls: list[Any] = []

    @_restore_boundary.with_restore_boundary
    def restore(resolved: Any, **kwargs: Any) -> RestoreResult:
        calls.append(kwargs.get("maintenance_lease"))
        return RestoreResult(executed=True, dry_run=False, message="done")

    dry_result = restore(source, dry_run=True)
    assert dry_result.executed is True
    assert calls == [None]

    lease = MagicMock(name="lease")

    @contextmanager
    def boundaries(**kwargs: Any) -> Any:
        assert kwargs["dry_run"] is False
        yield lease

    with patch.object(
        _restore_boundary,
        "restore_boundaries",
        boundaries,
    ):
        result = restore(source, dry_run=False)

    assert result.message == "done"
    assert calls == [None, lease]


def test_with_restore_boundary_converts_release_failure_to_warning() -> None:
    from quickscale_core.dr_engine._lock import BackupLockReleaseError

    source = SimpleNamespace(artifact=None)

    @_restore_boundary.with_restore_boundary
    def restore(_resolved: Any, **kwargs: Any) -> RestoreResult:
        del kwargs
        return RestoreResult(
            executed=True,
            dry_run=False,
            message="done",
            warnings=(RestoreWarning(code="media_not_captured", message="warn"),),
        )

    @contextmanager
    def boundaries(**_kwargs: Any) -> Any:
        yield object()
        raise BackupLockReleaseError("release failed")

    with patch.object(_restore_boundary, "restore_boundaries", boundaries):
        result = restore(source, dry_run=False)

    assert [warning.code for warning in result.warnings] == [
        "media_not_captured",
        "lifecycle_lock_release_failed",
    ]
    assert "Do not re-run" in result.warnings[-1].message


def test_owner_probe_refuses_incomplete_locator_for_catalog_backed_artifact() -> None:
    artifact_type = type(
        "FakeArtifact", (), {"_meta": SimpleNamespace(db_table="artifact_table")}
    )
    artifact = artifact_type()
    artifact.filename = "backup.dump"
    artifact.checksum_sha256 = ""
    artifact.metadata_json = dict(_ARTIFACT.metadata_json)
    with patch.object(
        _restore_boundary,
        "_source_boundary_settings",
        return_value=dict(_SOURCE_SETTINGS),
    ):
        with pytest.raises(BackupRestoreBlocked, match="locator is incomplete"):
            _restore_boundary._prove_owning_catalog_point_live(
                artifact,
                target_settings=_TARGET_SETTINGS,
                recorded_source_metadata=None,
                source_lost_confirmation=None,
            )


def test_pending_snapshot_without_dump_raises_the_not_linked_refusal() -> None:
    from quickscale_core.dr_engine import _restore

    pending = SimpleNamespace(
        snapshot_id="snap-pending",
        status="pending",
        authoritative_dump=None,
    )
    with patch.object(_restore._state, "get_backup_snapshot", return_value=pending):
        with pytest.raises(_restore._SnapshotDumpNotLinkedError) as exc_info:
            _restore._resolve_authoritative_snapshot_dump("snap-pending")

    assert isinstance(exc_info.value, BackupRestoreBlocked)
    message = str(exc_info.value)
    assert "does not have an authoritative database dump artifact" in message
    assert "saved-report route does not apply" in message
    assert "quickscale_orgs_reconcile_restore" in message
    assert "without it: keep deployment blocked and escalate" in message
    assert "does not prove this catalog can admit the source" in message


def test_rollback_pin_on_unlinked_snapshot_names_reconciliation() -> None:
    """The production pin step surfaces the same actionable refusal."""
    from contextlib import nullcontext

    from quickscale_core.dr_engine import _report_pins
    from quickscale_core.dr_engine._safe_failures import safe_backup_failure_message

    pending = SimpleNamespace(
        snapshot_id="snap-pending",
        status="pending",
        authoritative_dump=None,
    )
    with (
        patch.object(_report_pins, "_refuse_enclosing_transaction", lambda _a: None),
        patch.object(
            _report_pins._lock,
            "catalog_maintenance_lease",
            return_value=nullcontext(),
        ),
        patch.object(_report_pins._state, "get_backup_snapshot", return_value=pending),
    ):
        with pytest.raises(BackupRestoreBlocked) as exc_info:
            _report_pins.set_backup_snapshot_rollback_pin(
                "snap-pending", ttl_hours=24, reason="cutover"
            )

    message = str(exc_info.value)
    assert "does not have an authoritative dump" in message
    assert "saved-report route does not apply" in message
    assert "quickscale_orgs_reconcile_restore" in message
    assert "without it: keep deployment blocked and escalate" in message
    assert "does not prove this catalog can admit the source" in message
    # The bridge preserves this authored refusal instead of withholding it.
    assert safe_backup_failure_message(exc_info.value) == message
