"""Shared database-cache readiness prerequisite.

The generated production settings select Django's database-backed cache when
``REDIS_URL`` is unset.  The pre-deploy bootstrap and the readiness probe must
observe one prerequisite, so this module reads the effective ``CACHES``
configuration rather than repeating the environment condition.  The settings
facade re-exports :func:`database_cache_table_missing` as public API.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from django.core.exceptions import ImproperlyConfigured

__all__ = ["database_cache_table_missing"]


def database_cache_table_missing(connection: Any, caches: Mapping[str, object]) -> bool:
    """Return whether the selected database cache's table is absent.

    Django's ``createcachetable`` creates the table only for a
    ``BaseDatabaseCache`` subclass and skips every other backend, so the
    effective ``CACHES`` entry is the one bootstrap prerequisite.  Readiness
    reports not-ready only while that same table is missing.  A shared backend
    that needs no table (Redis, LocMem) reports nothing missing.  A
    database-cache selection without a usable table name fails closed with
    ``ImproperlyConfigured`` instead of passing readiness.
    """
    default = caches.get("default")
    if not isinstance(default, Mapping):
        return False

    from django.core.cache.backends.db import BaseDatabaseCache
    from django.utils.module_loading import import_string

    backend = default.get("BACKEND")
    if isinstance(backend, str) and backend:
        try:
            backend_class = import_string(backend)
        except ImportError as exc:
            raise ImproperlyConfigured(
                f"CACHES['default'] names an unimportable backend {backend!r}: {exc}"
            ) from exc
    elif isinstance(backend, type):
        backend_class = backend
    else:
        return False

    if not (
        isinstance(backend_class, type) and issubclass(backend_class, BaseDatabaseCache)
    ):
        return False

    table = default.get("LOCATION")
    if not isinstance(table, str) or not table:
        raise ImproperlyConfigured(
            "CACHES['default'] selects the database cache without a LOCATION table name."
        )
    return table not in connection.introspection.table_names()
