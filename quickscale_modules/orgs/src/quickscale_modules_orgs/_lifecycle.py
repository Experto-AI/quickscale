"""Shared lifecycle lease for organization operator operations."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from quickscale_core.runtime import BackupError, PurgeAuthorityError, lifecycle_lease


@contextmanager
def lifecycle_operation_lease(
    base_dir: Path,
    connection_settings: Mapping[str, Any],
    *,
    operation: str,
) -> Iterator[None]:
    """Hold the shared purge/restore/media-sync lease for one operator operation.

    The target database's session advisory lock serializes a purge, a restore,
    a media sync and this operation across processes and hosts.  A second
    operation is refused with the shared busy message instead of proceeding
    against state another operation is changing.  Acquisition and release
    failures raise :class:`PurgeAuthorityError`; a release failure after the
    body completes says the operation completed so the caller does not invite
    a repeat.
    """
    try:
        lease = lifecycle_lease(base_dir, connection_settings)
        lease.__enter__()
    except (BackupError, OSError) as exc:
        raise PurgeAuthorityError(
            f"The {operation} was refused because another lifecycle operation "
            f"is running: {exc}"
        ) from exc
    try:
        yield
    except BaseException as body_error:
        try:
            lease.__exit__(
                type(body_error),
                body_error,
                body_error.__traceback__,
            )
        except (BackupError, OSError) as release_error:
            body_error.add_note(
                f"The lifecycle lease could not be released: {release_error}"
            )
        raise
    try:
        lease.__exit__(None, None, None)
    except (BackupError, OSError) as exc:
        raise PurgeAuthorityError(
            f"The {operation} completed, but its lifecycle lease could not be "
            f"released: {exc}"
        ) from exc
