"""Cross-checkout serialization for apply's Compose startup.

The per-project advisory lock is checkout-scoped.  Two checkouts that resolve
the same Compose project name (for example a copied directory) can both pass
the first-start absence check before either starts, so one can attach the
volumes created by the other.  This lock is keyed by the effective Compose
project name in the local user's cache and serializes startup admission,
attachment and the following migration across that user's checkouts.
"""

from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
import os
from pathlib import Path
from collections.abc import Iterator


@contextmanager
def first_start_lock(project_name: str) -> Iterator[None]:
    """Hold an exclusive cross-checkout lock for one Compose project name."""
    digest = hashlib.sha256(project_name.encode("utf-8")).hexdigest()[:16]
    base = Path.home() / ".cache" / "quickscale" / "locks"
    base.mkdir(parents=True, exist_ok=True)
    path = base / f"quickscale-compose-{digest}.lock"
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)
