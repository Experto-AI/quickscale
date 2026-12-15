"""Tests for the social cache partition, entry and lock mechanics."""

from __future__ import annotations

import math
import threading
import time

import pytest
from django.core.cache import cache, caches
from django.core.cache.backends.base import DEFAULT_TIMEOUT
from django.db import connection
from django.test import override_settings

from quickscale_modules_orgs.current_org import set_current_org_id
from quickscale_modules_social import _cache
from quickscale_modules_social._contracts import (
    SOCIAL_EMBEDS_CACHE_KEY,
    SOCIAL_LINKS_CACHE_KEY,
)
from quickscale_modules_social._settings import get_social_runtime_settings


def _entry(
    records: list[dict[str, object]],
    *,
    generation: str = "generation-1",
    issued_at: float | None = None,
) -> dict[str, object]:
    return {
        "generation": generation,
        "issued_at": time.time() if issued_at is None else issued_at,
        "records": records,
    }


def _org_partition(base_key: str, org_id: object) -> str:
    return f"{base_key}:org:{org_id}"


def test_partition_key_is_bare_without_org_and_scoped_with_org() -> None:
    try:
        set_current_org_id(None)
        assert _cache.partition_key(SOCIAL_LINKS_CACHE_KEY) == SOCIAL_LINKS_CACHE_KEY
        set_current_org_id("00000000-0000-0000-0000-000000000042")
        assert _cache.partition_key(SOCIAL_LINKS_CACHE_KEY) == _org_partition(
            SOCIAL_LINKS_CACHE_KEY,
            "00000000-0000-0000-0000-000000000042",
        )
    finally:
        set_current_org_id(None)


def test_context_partition_keys_covers_both_surfaces_for_the_context() -> None:
    try:
        set_current_org_id(None)
        assert _cache.context_partition_keys() == (
            SOCIAL_LINKS_CACHE_KEY,
            SOCIAL_EMBEDS_CACHE_KEY,
        )
        set_current_org_id("00000000-0000-0000-0000-000000000042")
        assert _cache.context_partition_keys() == (
            _org_partition(
                SOCIAL_LINKS_CACHE_KEY, "00000000-0000-0000-0000-000000000042"
            ),
            _org_partition(
                SOCIAL_EMBEDS_CACHE_KEY, "00000000-0000-0000-0000-000000000042"
            ),
        )
    finally:
        set_current_org_id(None)


def test_organization_partitions_dedupes_bare_and_affected_org_keys() -> None:
    assert _cache.organization_partitions(
        (SOCIAL_LINKS_CACHE_KEY,),
        ("org-a", "org-b", "org-a"),
    ) == (
        SOCIAL_LINKS_CACHE_KEY,
        _org_partition(SOCIAL_LINKS_CACHE_KEY, "org-a"),
        _org_partition(SOCIAL_LINKS_CACHE_KEY, "org-b"),
    )
    assert _cache.organization_partitions((SOCIAL_LINKS_CACHE_KEY,), ()) == ()


def test_read_entry_returns_valid_fresh_records() -> None:
    key = "quickscale_social:links:test-fresh"
    records = [{"id": 7, "title": "Fresh"}]
    cache.set(key, _entry(records), timeout=None)

    assert _cache.read_entry(key, 300) == records


@pytest.mark.parametrize(
    "payload",
    [
        ["legacy-list-payload"],
        "legacy-string-payload",
        {"generation": "g", "issued_at": time.time()},
        {"generation": 1, "issued_at": time.time(), "records": []},
        {"generation": "", "issued_at": time.time(), "records": []},
        {"generation": "g", "issued_at": True, "records": []},
        {"generation": "g", "issued_at": "fresh", "records": []},
        {"generation": "g", "issued_at": math.nan, "records": []},
        {"generation": "g", "issued_at": math.inf, "records": []},
        {"generation": "g", "issued_at": time.time(), "records": "not-a-list"},
        {"generation": "g", "issued_at": time.time(), "records": ["not-a-dict"]},
        {
            "generation": "g",
            "issued_at": time.time(),
            "records": [],
            "unexpected": True,
        },
    ],
)
def test_read_entry_invalid_or_legacy_payload_is_a_miss_without_mutation(
    payload: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = "quickscale_social:links:test-invalid"
    cache.set(key, payload, timeout=None)
    backend = caches["default"]
    mutations: list[str] = []
    monkeypatch.setattr(
        backend,
        "set",
        lambda *args, **kwargs: mutations.append("set") or True,
    )
    monkeypatch.setattr(
        backend,
        "delete",
        lambda *args, **kwargs: mutations.append("delete") or True,
    )
    monkeypatch.setattr(
        backend,
        "delete_many",
        lambda *args, **kwargs: mutations.append("delete_many") or True,
    )

    assert _cache.read_entry(key, 300) is None
    assert mutations == []


def test_read_entry_missing_key_is_a_lock_free_miss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = caches["default"]
    mutations: list[str] = []
    monkeypatch.setattr(
        backend,
        "set",
        lambda *args, **kwargs: mutations.append("set") or True,
    )
    monkeypatch.setattr(
        backend,
        "delete",
        lambda *args, **kwargs: mutations.append("delete") or True,
    )
    monkeypatch.setattr(
        backend,
        "delete_many",
        lambda *args, **kwargs: mutations.append("delete_many") or True,
    )

    assert _cache.read_entry("quickscale_social:links:missing", 300) is None
    assert mutations == []


def test_read_entry_expires_from_issued_at_against_runtime_ttl(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = "quickscale_social:embeds:test-expiry"
    records = [{"id": 1}]
    cache.set(key, _entry(records, issued_at=900.0), timeout=None)
    monkeypatch.setattr(_cache, "_now", lambda: 1000.0)
    backend = caches["default"]
    mutations: list[str] = []
    monkeypatch.setattr(
        backend, "set", lambda *args, **kwargs: mutations.append("set") or True
    )
    monkeypatch.setattr(
        backend, "delete", lambda *args, **kwargs: mutations.append("delete") or True
    )
    monkeypatch.setattr(
        backend,
        "delete_many",
        lambda *args, **kwargs: mutations.append("delete_many") or True,
    )

    with override_settings(QS_SOCIAL_CACHE_TTL_SECONDS=50):
        assert (
            _cache.read_entry(key, get_social_runtime_settings().cache_ttl_seconds)
            is None
        )

    with override_settings(QS_SOCIAL_CACHE_TTL_SECONDS=200):
        assert (
            _cache.read_entry(key, get_social_runtime_settings().cache_ttl_seconds)
            == records
        )
    assert mutations == []


def test_read_entry_expiry_boundary_is_a_miss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = "quickscale_social:links:test-boundary"
    cache.set(key, _entry([{"id": 1}], issued_at=700.0), timeout=None)
    monkeypatch.setattr(_cache, "_now", lambda: 1000.0)

    assert _cache.read_entry(key, 300) is None
    cache.set(key, _entry([{"id": 1}], issued_at=701.0), timeout=None)
    assert _cache.read_entry(key, 300) == [{"id": 1}]


@pytest.mark.django_db
def test_locked_fill_writes_one_non_expiring_envelope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = "quickscale_social:links:test-write"
    records = [{"id": 3}]
    backend = caches["default"]
    writes: list[tuple[object, object, object]] = []
    original_set = backend.set

    def spy_set(
        write_key: str,
        value: object,
        timeout: object = DEFAULT_TIMEOUT,
        version: object = None,
    ) -> object:
        writes.append((write_key, value, timeout))
        return original_set(write_key, value, timeout, version)

    monkeypatch.setattr(backend, "set", spy_set)
    with _cache.partition_locks((key,)):
        _cache.write_entry(
            key,
            records,
            generation="generation-9",
            issued_at=1234.5,
        )

    assert len(writes) == 1
    assert writes[0][0] == key
    assert writes[0][1] == {
        "generation": "generation-9",
        "issued_at": 1234.5,
        "records": records,
    }
    assert writes[0][2] is None


@pytest.mark.django_db(transaction=True)
def test_locked_overwrite_is_visible_across_threads() -> None:
    key = "quickscale_social:links:test-thread-overwrite"
    cache.set(key, _entry([{"id": 1}], generation="generation-1"), timeout=None)
    started = threading.Event()
    errors: list[BaseException] = []

    def overwrite() -> None:
        try:
            started.set()
            with _cache.partition_locks((key,)):
                _cache.write_entry(
                    key,
                    [{"id": 2}],
                    generation="generation-2",
                    issued_at=time.time(),
                )
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    thread = threading.Thread(
        target=overwrite, name="social-cache-overwrite", daemon=True
    )
    thread.start()
    thread.join(timeout=60)
    assert not thread.is_alive()
    assert errors == []
    assert _cache.read_entry(key, 300) == [{"id": 2}]
    assert cache.get(key)["generation"] == "generation-2"  # type: ignore[index]


def _wait_for_advisory_waiter(lock_key: int, *, timeout: float = 30.0) -> bool:
    unsigned = lock_key & ((1 << 64) - 1)
    classid = unsigned >> 32
    objid = unsigned & 0xFFFF_FFFF
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' "
                "AND NOT granted AND classid = %s AND objid = %s",
                [classid, objid],
            )
            (waiting,) = cursor.fetchone()
        if waiting >= 1:
            return True
        time.sleep(0.02)
    return False


@pytest.mark.django_db(transaction=True)
def test_partition_lock_contends_and_releases_after_commit() -> None:
    key = "quickscale_social:links:test-contention"
    acquired = threading.Event()
    release = threading.Event()
    second_entered = threading.Event()
    errors: list[BaseException] = []

    def first() -> None:
        try:
            with _cache.partition_locks((key,)):
                acquired.set()
                release.wait(timeout=60)
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)
        finally:
            from django.db import connections

            connections.close_all()

    def second() -> None:
        try:
            with _cache.partition_locks((key,)):
                second_entered.set()
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)
        finally:
            from django.db import connections

            connections.close_all()

    first_thread = threading.Thread(target=first, name="social-lock-first", daemon=True)
    second_thread = threading.Thread(
        target=second, name="social-lock-second", daemon=True
    )
    first_thread.start()
    try:
        assert acquired.wait(timeout=60), "first holder never acquired its lock"
        second_thread.start()
        assert _wait_for_advisory_waiter(_cache._advisory_lock_key(key)), (
            "second thread never waited on the partition lock"
        )
        assert not second_entered.is_set()
    finally:
        release.set()
        first_thread.join(timeout=60)
        second_thread.join(timeout=60)

    assert not first_thread.is_alive() and not second_thread.is_alive()
    assert errors == []
    assert second_entered.is_set()
    with _cache.partition_locks((key,)):
        pass


@pytest.mark.django_db
def test_partition_locks_acquire_sorted_unique_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded: list[str] = []
    original_lock_key = _cache._advisory_lock_key

    def recording_lock_key(key: str) -> int:
        recorded.append(key)
        return original_lock_key(key)

    monkeypatch.setattr(_cache, "_advisory_lock_key", recording_lock_key)
    with _cache.partition_locks(("zeta", "alpha", "middle", "alpha")):
        pass

    assert recorded == ["alpha", "middle", "zeta"]


@pytest.mark.django_db
def test_invalidate_partitions_deletes_only_named_keys_under_sorted_locks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    keys = (
        "quickscale_social:links:test-delete-a",
        "quickscale_social:links:test-delete-b",
    )
    untouched = "quickscale_social:links:test-delete-untouched"
    cache.set(keys[0], _entry([{"id": 1}]), timeout=None)
    cache.set(keys[1], _entry([{"id": 2}]), timeout=None)
    untouched_payload = _entry([{"id": 3}])
    cache.set(untouched, untouched_payload, timeout=None)
    recorded: list[str] = []
    original_lock_key = _cache._advisory_lock_key

    def recording_lock_key(key: str) -> int:
        recorded.append(key)
        return original_lock_key(key)

    monkeypatch.setattr(_cache, "_advisory_lock_key", recording_lock_key)
    _cache.invalidate_partitions((keys[1], keys[0], keys[1]))

    assert recorded == sorted(keys)
    assert cache.get(keys[0]) is None
    assert cache.get(keys[1]) is None
    assert cache.get(untouched) == untouched_payload

    recorded.clear()
    _cache.invalidate_partitions(())
    assert recorded == []
