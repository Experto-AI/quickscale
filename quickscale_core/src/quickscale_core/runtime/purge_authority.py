"""Public durable purge-authority surface for the QuickScale runtime facade.

The module-neutral port records approved deletion intent, its terminal
outcome, and its deferred-file-effects completion outside the restorable
database; the filesystem adapter keeps an append-only journal under the
project's private ``.quickscale/backups/`` state area.  Restore reconciliation
reads the registered database purge history, the journal, and the existing v1
purge records as legacy terminal history.
The implementation lives in
:mod:`quickscale_core.purge_authority`; module code imports these names through
``quickscale_core.runtime`` so it never names a ``dr_engine`` internal.  A
module that owns a database purge-history table registers it through
:func:`register_purge_history_table`, so the DR engine excludes it from dumps
without naming the module; the same registration carries the owner's history
reader and re-applier, so an in-place restore reads the target's recorded
purges before ``pg_restore`` and re-applies them afterwards.

A production process must declare its journal directory through
``QS_PURGE_AUTHORITY_DIRECTORY``.  The directory must be absolute and outside the
application checkout, because a container redeploy replaces the checkout and
silently discards any history written there.  Purge, capture, restore and media
sync refuse an undeclared or container-local journal instead of writing history
that cannot survive.  Development keeps the default under ``BASE_DIR``.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import django.conf as _conf
from django.core.checks import CheckMessage, Error, register
from django.core.exceptions import ImproperlyConfigured

from quickscale_core._purge_authority_files import (
    _ensure_private_directory,
    _harden_private_directory,
)
from quickscale_core.purge_authority import (
    PURGE_AUTHORITY_SCHEMA_VERSION as PURGE_AUTHORITY_SCHEMA_VERSION,
    FilesystemPurgeAuthority as FilesystemPurgeAuthority,
    PurgeAuthorityError as PurgeAuthorityError,
    PurgeAuthorityPort as PurgeAuthorityPort,
    PurgeEffects as PurgeEffects,
    PurgeHistoryRecord as PurgeHistoryRecord,
    PurgeHistorySource as PurgeHistorySource,
    PurgeIntent as PurgeIntent,
    PurgeIntentState as PurgeIntentState,
    PurgeTerminal as PurgeTerminal,
    get_purge_authority as get_purge_authority,
    get_purge_authority_directory as get_purge_authority_directory,
    prepare_purge_history_restore as prepare_purge_history_restore,
    read_purge_history as read_purge_history,
    reapply_purge_history as reapply_purge_history,
    register_purge_history_table as register_purge_history_table,
    registered_purge_history_tables as registered_purge_history_tables,
)

_PURGE_AUTHORITY_CHECK_ID = "quickscale_purge_authority.E001"
_EPHEMERAL_DIRECTORY_ROOTS = (
    Path("/tmp"),  # noqa: S108 - refused as a journal location, never written
    Path("/var/tmp"),  # noqa: S108 - refused as a journal location, never written
    Path("/dev/shm"),  # noqa: S108 - refused as a journal location, never written
)
_check_registered = False
_consumer_declared = False


def configured_purge_authority_directory() -> Path:
    """Return the journal directory the project declares for its purge history.

    ``QS_PURGE_AUTHORITY_DIRECTORY`` wins when set and must name an absolute
    directory outside the application checkout.  Without a declaration, a
    development process keeps the default under ``BASE_DIR``; a production
    process refuses instead of writing to a location a redeploy replaces.
    """
    try:
        base_dir = getattr(_conf.settings, "BASE_DIR", None)
        debug = bool(getattr(_conf.settings, "DEBUG", True))
    except ImproperlyConfigured as exc:
        raise PurgeAuthorityError(
            "Django settings must be configured to locate the durable "
            "purge-authority store"
        ) from exc
    if base_dir is None or not str(base_dir).strip():
        raise PurgeAuthorityError(
            "the project declares no BASE_DIR, so the durable purge-authority "
            "store cannot be located"
        )

    allow_local = (
        bool(getattr(_conf.settings, "QS_ALLOW_LOCAL_PURGE_AUTHORITY", False))
        or os.environ.get("QS_ALLOW_LOCAL_PURGE_AUTHORITY") == "1"
    )
    declared = str(
        getattr(_conf.settings, "QS_PURGE_AUTHORITY_DIRECTORY", "")
        or os.environ.get("QS_PURGE_AUTHORITY_DIRECTORY", "")
    ).strip()
    if declared:
        directory = Path(declared).expanduser()
        if not directory.is_absolute():
            raise PurgeAuthorityError(
                "QS_PURGE_AUTHORITY_DIRECTORY must be an absolute directory on "
                f"a mounted persistent volume, got {declared!r}"
            )
        resolved = directory.resolve()
        base_resolved = Path(base_dir).resolve()
        try:
            resolved.relative_to(base_resolved)
        except ValueError:
            pass
        else:
            raise PurgeAuthorityError(
                f"QS_PURGE_AUTHORITY_DIRECTORY {declared!r} is inside the "
                "application checkout, which a container redeploy replaces; mount "
                "a persistent volume and name its journal directory instead"
            )
        if not allow_local:
            for ephemeral_root in _EPHEMERAL_DIRECTORY_ROOTS:
                if resolved.is_relative_to(ephemeral_root):
                    raise PurgeAuthorityError(
                        f"QS_PURGE_AUTHORITY_DIRECTORY {declared!r} is a "
                        "temporary directory that a container discards; mount a "
                        "persistent volume and name its journal directory instead"
                    )
        return directory
    if not debug and not allow_local:
        raise PurgeAuthorityError(
            "Production serving requires QS_PURGE_AUTHORITY_DIRECTORY to name an "
            "absolute directory on a mounted persistent volume; the default "
            f"journal under {get_purge_authority_directory(base_dir)} is lost on "
            "every container redeploy. Set QS_ALLOW_LOCAL_PURGE_AUTHORITY=1 only "
            "for a development or test deployment that accepts the loss."
        )
    return get_purge_authority_directory(base_dir)


def ensure_purge_authority_store(
    *,
    retained_recovery_points: bool | None = None,
) -> Path:
    """Prepare the journal store for a project with no retained history.

    A missing store is created only when the caller can prove the project
    retains no recovery point.  A missing store while a recovery point exists is
    unavailable authority: creating it would lift the restore refusal while the
    earlier history is gone.  The default ``retained_recovery_points`` asks the
    DR persistence seam; a project without the backups engine registers none.
    """
    directory = configured_purge_authority_directory()
    try:
        directory_stat = os.stat(directory, follow_symlinks=False)
    except FileNotFoundError:
        directory_stat = None
    except OSError as exc:
        raise PurgeAuthorityError(
            f"Durable purge-authority path {directory} is unavailable: {exc}"
        ) from exc
    if directory_stat is not None:
        if stat.S_ISLNK(directory_stat.st_mode) or not stat.S_ISDIR(
            directory_stat.st_mode
        ):
            raise PurgeAuthorityError(
                f"The durable purge-authority path {directory} is not a directory"
            )
        _harden_private_directory(directory)
        return directory

    if retained_recovery_points is None:
        retained_recovery_points = _has_retained_recovery_points()
    if retained_recovery_points:
        raise PurgeAuthorityError(
            f"Retained recovery points exist without the durable purge-authority "
            f"store at {directory}; the lost purge history cannot be proven. "
            "Restore or establish that store before capturing a new recovery point."
        )
    _ensure_private_directory(directory)
    return directory


def _has_retained_recovery_points() -> bool:
    """Return whether the DR persistence seam retains a recovery point."""
    from quickscale_core.dr_engine import persistence
    from quickscale_core.dr_engine.primitives import BackupConfigurationError

    try:
        return (
            persistence.get_newest_live_snapshot() is not None
            or persistence.get_newest_live_artifact() is not None
        )
    except BackupConfigurationError:
        # No backups engine is installed, so no recovery point can exist.
        return False


def check_purge_authority_location(
    app_configs: object = None,
    **kwargs: object,
) -> list[CheckMessage]:
    """Report a production process whose journal location is not durable.

    The check reports only after a journal consumer declares itself through
    :func:`register_purge_authority_check`.  The declaring module decides when
    its journal-using operations apply, so core reads a declaration rather
    than a module's name or setting.  It is a normal Django system check, not
    an eager startup refusal, so a web process that never purges or captures
    keeps serving; the purge and capture commands refuse independently.
    """
    if bool(getattr(_conf.settings, "DEBUG", True)):
        return []
    if os.environ.get("QS_PRIVILEGED_COMMAND") or os.environ.get("QS_NON_DB_COMMAND"):
        # One-shot launcher modes (migrate, createcachetable, collectstatic)
        # never purge, capture or serve; they must not require the journal.
        return []
    if not _consumer_declared:
        return []
    try:
        configured_purge_authority_directory()
    except PurgeAuthorityError as exc:
        return [
            Error(
                str(exc),
                hint=(
                    "Mount a persistent volume and set "
                    "QS_PURGE_AUTHORITY_DIRECTORY to its journal directory."
                ),
                id=_PURGE_AUTHORITY_CHECK_ID,
            )
        ]
    return []


def register_purge_authority_check() -> None:
    """Declare that the calling app consumes the purge journal.

    Call it from ``AppConfig.ready()`` when the app's journal-using operations
    apply, so the location check reports for exactly the installed consumers
    that declared it.  The call is the capability declaration: core needs no
    module name or setting, and repeated calls register the check once.
    """
    global _check_registered, _consumer_declared
    _consumer_declared = True
    if _check_registered:
        return
    register("quickscale_purge_authority")(check_purge_authority_location)
    _check_registered = True
