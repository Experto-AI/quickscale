"""Cache partition, entry, and serialization mechanics for the social module.

Each org-aware partition holds one non-expiring cache entry shaped as
``{"generation": <uuid4().hex>, "issued_at": <epoch seconds>, "records": <list>}``.
The configured cache TTL is enforced from ``issued_at`` on read, so no cache row
relies on backend expiry and one fill performs one cache write.  Every cache
mutation (fill store and invalidation delete) runs under a transaction-scoped
PostgreSQL advisory lock over the sorted partition keys; the lock is released
only after the surrounding atomic transaction commits and the cache write or
delete is visible.
"""

from __future__ import annotations

import hashlib
import math
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from uuid import uuid4

from django.core.cache import cache
from django.db import connection, transaction

from quickscale_modules_orgs.current_org import get_current_org_id

from quickscale_modules_social._contracts import (
    SOCIAL_EMBEDS_CACHE_KEY,
    SOCIAL_LINKS_CACHE_KEY,
)

_CACHE_ENTRY_KEYS = frozenset({"generation", "issued_at", "records"})
_ADVISORY_LOCK_NAMESPACE = "quickscale_social:cache"
_GLOBAL_BACKEND_LOCK_NAME = "_global_backend"


def _now() -> float:
    return time.time()


def _org_partition_key(base_key: str, organization_id: object) -> str:
    return f"{base_key}:org:{organization_id}"


def context_partition_keys() -> tuple[str, ...]:
    """Return both surface partitions for the current organization context.

    Every fill locks this pair in sorted order, so successive fills composed in
    one outer transaction hold the same lock set a purge or model invalidation
    takes and cannot form a lock cycle with it.
    """
    base_keys = (SOCIAL_LINKS_CACHE_KEY, SOCIAL_EMBEDS_CACHE_KEY)
    org_id = get_current_org_id()
    if org_id is None:
        return base_keys
    return tuple(_org_partition_key(base_key, org_id) for base_key in base_keys)


def partition_key(base_key: str) -> str:
    """Return an org-aware cache key when a tenant context is active.

    Keys are partitioned by org identity so that one org's cached payload is
    never served to another org.  When no tenant context is set (e.g. before
    middleware resolves the org), the bare key is used — this is the expected
    path for the System org public singleton after the manifest layer has set
    the context.
    """
    org_id = get_current_org_id()
    if org_id is None:
        return base_key
    return _org_partition_key(base_key, org_id)


def organization_cache_keys(organization_id: object) -> tuple[str, ...]:
    """Return social's organization-scoped cache keys for *organization_id*.

    Social's locked invalidation hook uses these key shapes.  The generic
    unlocked ``organization_cache_keys`` capability is not declared, so orgs'
    generic clear never collects them.
    """
    return (
        SOCIAL_LINKS_CACHE_KEY,
        _org_partition_key(SOCIAL_LINKS_CACHE_KEY, organization_id),
        SOCIAL_EMBEDS_CACHE_KEY,
        _org_partition_key(SOCIAL_EMBEDS_CACHE_KEY, organization_id),
    )


def organization_partitions(
    base_keys: Iterable[str],
    organization_ids: Iterable[object],
) -> tuple[str, ...]:
    """Return deduped bare and affected-org partitions for *organization_ids*.

    A model write invalidates its bare partitions and one partition per affected
    organization; an empty organization list invalidates nothing.
    """
    unique_organizations = list(dict.fromkeys(organization_ids))
    if not unique_organizations:
        return ()
    partitions: list[str] = []
    for base_key in dict.fromkeys(base_keys):
        partitions.append(base_key)
        partitions.extend(
            _org_partition_key(base_key, organization_id)
            for organization_id in unique_organizations
            if organization_id is not None
        )
    return tuple(dict.fromkeys(partitions))


def _advisory_lock_key(partition_key_value: str) -> int:
    digest = hashlib.sha256(
        f"{_ADVISORY_LOCK_NAMESPACE}:{partition_key_value}".encode("utf-8")
    ).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=True)


def _global_backend_lock_key() -> int:
    return _advisory_lock_key(_GLOBAL_BACKEND_LOCK_NAME)


def _uses_database_cache() -> bool:
    from django.core.cache import caches
    from django.core.cache.backends.db import BaseDatabaseCache

    return isinstance(caches["default"], BaseDatabaseCache)


@contextmanager
def partition_locks(partition_keys: Iterable[str]) -> Iterator[None]:
    """Hold transaction-scoped PostgreSQL advisory locks for the partitions.

    Keys are acquired in sorted order inside ``transaction.atomic()`` so a
    nested fill under ``org_scope()`` keeps the transaction-scoped lock until
    the outer transaction commits, after the cache write becomes visible.  A
    fill acquires both surface partitions of its current organization context
    so composed fills and a multi-partition purge or invalidation share one
    sorted lock order.  When Django's database cache is configured, a global
    Social cache-mutation lock is taken first because its backend may cull the
    shared cache table across organizations while holding row locks.  Supported
    deployments are PostgreSQL; on another vendor the lock is a no-op and the
    atomic block still bounds the mutation.
    """
    keys = sorted(dict.fromkeys(partition_keys))
    with transaction.atomic():
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                if _uses_database_cache():
                    cursor.execute(
                        "SELECT pg_advisory_xact_lock(%s)",
                        [_global_backend_lock_key()],
                    )
                for key in keys:
                    cursor.execute(
                        "SELECT pg_advisory_xact_lock(%s)",
                        [_advisory_lock_key(key)],
                    )
        yield


def begin_fill() -> tuple[str, float]:
    """Capture the generation and issue timestamp for one cache fill."""
    return uuid4().hex, _now()


def read_entry(
    partition_key_value: str,
    ttl_seconds: int,
) -> list[dict[str, object]] | None:
    """Return the records of a valid unexpired entry, else ``None``.

    This lock-free read never writes or deletes cache rows: a missing,
    malformed, legacy or expired entry is simply a miss for the locked fill.
    """
    payload = cache.get(partition_key_value)
    if not isinstance(payload, dict) or set(payload) != _CACHE_ENTRY_KEYS:
        return None
    generation = payload["generation"]
    issued_at = payload["issued_at"]
    records = payload["records"]
    if not isinstance(generation, str) or not generation:
        return None
    if isinstance(issued_at, bool) or not isinstance(issued_at, (int, float)):
        return None
    if not math.isfinite(issued_at):
        return None
    if _now() - float(issued_at) >= ttl_seconds:
        return None
    if not isinstance(records, list) or not all(
        isinstance(record, dict) for record in records
    ):
        return None
    return records


def write_entry(
    partition_key_value: str,
    records: list[dict[str, object]],
    *,
    generation: str,
    issued_at: float,
) -> None:
    """Write one partition's single non-expiring cache entry."""
    cache.set(
        partition_key_value,
        {
            "generation": generation,
            "issued_at": issued_at,
            "records": records,
        },
        timeout=None,
    )


def invalidate_partitions(partition_keys: Iterable[str]) -> None:
    """Delete the named partitions under their sorted partition locks.

    A kill before the single delete leaves the old entry for a retry to
    remove; after it the entry is gone and a retry is a no-op.
    """
    keys = sorted(dict.fromkeys(partition_keys))
    if not keys:
        return
    with partition_locks(keys):
        cache.delete_many(keys)
