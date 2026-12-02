"""Filesystem helpers for the legacy purge-authority journal reader.

These helpers are private to the authority package and cover only the
fail-closed path check the read-only import needs.  The journal writer and its
durability barriers are retired with the journal itself.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from quickscale_core._purge_authority_types import PurgeAuthorityError

_JOURNAL_SUFFIX = ".jsonl"


def _journal_organization_id(path: Path) -> uuid.UUID:
    if not path.name.endswith(_JOURNAL_SUFFIX):
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} has no {_JOURNAL_SUFFIX} suffix"
        )
    raw = path.name[: -len(_JOURNAL_SUFFIX)]
    try:
        return uuid.UUID(raw)
    except (AttributeError, TypeError, ValueError) as exc:
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} is not named for an "
            f"organization UUID: {raw!r}"
        ) from exc
