"""One owner for acquiring the shared project operation lock for apply.

Apply, update and remove share ``.quickscale/state.lock``.  Apply must take it
before it publishes into an existing target and keep one acquisition through
Git initialization and the step runner; this module owns that acquisition so
publication and orchestration cannot drift into two lock lifetimes.
"""

from __future__ import annotations

from pathlib import Path

import click

import quickscale_core.advisory_lock as _advisory_lock


def _acquire_apply_lock(project_path: Path) -> _advisory_lock.AdvisoryLock:
    """Acquire the apply lock, aborting on contention."""
    lock = _advisory_lock.AdvisoryLock(project_path, operation="apply")
    try:
        lock.acquire()
    except _advisory_lock.AdvisoryLockContentionError as error:
        click.secho(f"❌ {error}", fg="red", err=True)
        raise click.Abort() from error
    return lock
