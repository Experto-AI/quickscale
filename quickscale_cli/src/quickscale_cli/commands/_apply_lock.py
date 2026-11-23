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


def _acquire_apply_lock(
    project_path: Path,
    lock: _advisory_lock.AdvisoryLock | None = None,
) -> _advisory_lock.AdvisoryLock:
    """Acquire the apply lock, aborting on contention.

    *lock*, when supplied, is the caller's acquisition owner, created before
    this call so the caller can release an acquisition whose return value
    never arrives. A cancellation at the return handoff therefore cannot
    strand ``state.lock``.
    """
    acquired = (
        lock
        if lock is not None
        else _advisory_lock.AdvisoryLock(project_path, operation="apply")
    )
    try:
        acquired.acquire()
        return acquired
    except _advisory_lock.AdvisoryLockContentionError as error:
        click.secho(f"❌ {error}", fg="red", err=True)
        raise click.Abort() from error
    except BaseException:
        try:
            acquired.release()
        except _advisory_lock.AdvisoryLockError as error:
            click.secho(
                f"❌ Could not release the apply lock after cancellation: {error}",
                fg="red",
                err=True,
            )
        raise
