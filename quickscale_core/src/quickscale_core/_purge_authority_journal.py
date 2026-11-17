"""Filesystem adapter for the durable purge-authority contract.

The public facade :mod:`quickscale_core.purge_authority` re-exports the
adapter and its factory.  This private module owns the append-only journal,
its fail-closed readers, the directory permissions, and the legacy v1
read-through.  A journal carries ``intent``, ``terminal``, and ``effects``
events; the effects event proves the intent's deferred file work completed.  An append publishes the existing content plus the new event by
atomically replacing the journal file, so an interrupted append leaves the
previous complete journal readable.  Writes for one organization are
serialized by an advisory lock file that survives journal replacement.

The adapter never creates its store.  A missing store is unavailable authority,
not a fresh project: a redeploy or a dropped volume must not look like an empty
history.  The settings-aware callers create the store only when they can prove
the project retains no recovery point.
"""

from __future__ import annotations

import fcntl
import os
import secrets
import stat
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from quickscale_core._purge_authority_events import (
    _encode_event,
    _find_intent,
    _fold_events,
    _legacy_provisional_state,
    _legacy_state,
    _parse_header,
    _state_sort_key,
)
from quickscale_core._purge_authority_files import (
    _fsync_directory,
    _harden_private_directory,
    _journal_organization_id,
    _path_exists,
    _unlink_if_present,
    _write_all,
)
from quickscale_core._purge_authority_types import (
    PURGE_AUTHORITY_SCHEMA_VERSION,
    PurgeAuthorityError,
    PurgeEffects,
    PurgeIntent,
    PurgeIntentState,
    PurgeTerminal,
    _EVENT_STREAM,
    _require_aware_datetime,
)
from quickscale_core.purge_records import (
    PurgeRecordError,
    get_purge_record_directory,
    read_provisional_purge_records,
    read_purge_records,
)

_PROJECT_STATE_DIRECTORY_NAME = ".quickscale"
_DR_STATE_DIRECTORY_NAME = "backups"
_PURGE_AUTHORITY_DIRECTORY_NAME = "purge-authority"
_JOURNAL_SUFFIX = ".jsonl"
_LOCK_SUFFIX = ".lock"
_PRIVATE_FILE_MODE = 0o600


def get_purge_authority_directory(base_dir: str | Path) -> Path:
    """Return the project's durable purge-authority directory.

    The directory lives under the project's private DR state area, which the
    generated project already ignores.  It is independent of the optional
    backups module, the database, and ``MEDIA_ROOT``.
    """
    if not str(base_dir).strip():
        raise PurgeAuthorityError("base_dir must not be empty")
    return (
        Path(base_dir)
        / _PROJECT_STATE_DIRECTORY_NAME
        / _DR_STATE_DIRECTORY_NAME
        / _PURGE_AUTHORITY_DIRECTORY_NAME
    )


def get_purge_authority(
    base_dir: str | Path,
    *,
    journal_directory: str | Path | None = None,
) -> FilesystemPurgeAuthority:
    """Return the filesystem purge authority rooted at *base_dir*.

    ``journal_directory`` overrides the default ``.quickscale/backups/
    purge-authority`` location, so a deployment can place the journal on a
    mounted persistent volume.  The legacy v1 record directory still derives
    from *base_dir*.
    """
    return FilesystemPurgeAuthority(
        base_dir=base_dir,
        journal_directory=journal_directory,
    )


@contextmanager
def _journal_lock(directory: Path, organization_id: uuid.UUID) -> Iterator[None]:
    """Serialize one organization's journal writes across processes.

    The lock file is stable across journal replacement, so a writer that
    publishes a new journal cannot erase another writer's acknowledged
    events.  The operating system releases the lock when the descriptor
    closes, including on an abnormal exit.  The store must already exist: a
    missing store is refused instead of recreated, so a dropped journal cannot
    look like a fresh project.
    """
    try:
        directory_stat = os.stat(directory, follow_symlinks=False)
    except FileNotFoundError:
        raise PurgeAuthorityError(
            f"The durable purge-authority store is missing at {directory}; "
            "retained purge history cannot be proven, so no intent is recorded. "
            "Establish the store from a captured recovery point before retrying."
        ) from None
    except OSError as exc:
        raise PurgeAuthorityError(
            f"The durable purge-authority store at {directory} is unavailable: {exc}"
        ) from exc
    if stat.S_ISLNK(directory_stat.st_mode) or not stat.S_ISDIR(directory_stat.st_mode):
        raise PurgeAuthorityError(
            f"The durable purge-authority path {directory} is not a directory"
        )
    _harden_private_directory(directory)
    lock_path = directory / f"{organization_id}{_LOCK_SUFFIX}"
    try:
        descriptor = os.open(
            lock_path,
            os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0),
            _PRIVATE_FILE_MODE,
        )
    except OSError as exc:
        raise PurgeAuthorityError(
            f"Could not open durable purge-authority lock {lock_path}: {exc}"
        ) from exc
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
        except OSError as exc:
            raise PurgeAuthorityError(
                f"Could not lock durable purge-authority journal {lock_path}: {exc}"
            ) from exc
        yield
    finally:
        os.close(descriptor)


class FilesystemPurgeAuthority:
    """Append-only filesystem implementation of :class:`PurgeAuthorityPort`."""

    def __init__(
        self,
        *,
        base_dir: str | Path,
        legacy_directory: str | Path | None = None,
        journal_directory: str | Path | None = None,
    ) -> None:
        if legacy_directory is not None and not str(legacy_directory).strip():
            raise PurgeAuthorityError(
                "legacy_directory must not be empty when supplied"
            )
        if journal_directory is not None and not str(journal_directory).strip():
            raise PurgeAuthorityError(
                "journal_directory must not be empty when supplied"
            )
        self._directory = (
            Path(journal_directory)
            if journal_directory is not None
            else get_purge_authority_directory(base_dir)
        )
        self._legacy_directory = (
            Path(legacy_directory)
            if legacy_directory is not None
            else get_purge_record_directory(base_dir)
        )

    @property
    def directory(self) -> Path:
        """Return the journal directory."""
        return self._directory

    @property
    def legacy_directory(self) -> Path:
        """Return the legacy v1 purge-record directory."""
        return self._legacy_directory

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------

    def record_intent(self, intent: PurgeIntent) -> PurgeIntentState:
        """Append one pending intent, or return the existing identical state.

        A repeated write with the same identity and payload is idempotent.  A
        repeated identity with a different payload, or unreadable existing
        storage, fails closed instead of overwriting or appending past it.
        """
        if not isinstance(intent, PurgeIntent):
            raise PurgeAuthorityError(
                f"intent must be a PurgeIntent, got {type(intent).__name__}"
            )
        with _journal_lock(self._directory, intent.organization_id):
            return self._record_intent_locked(intent)

    def _record_intent_locked(self, intent: PurgeIntent) -> PurgeIntentState:
        """Append one pending intent while the organization lock is held."""
        path = self._journal_path(intent.organization_id)
        if not _path_exists(path):
            self._append_journal(
                path,
                intent.organization_id,
                (intent.to_dict(),),
                create=True,
            )
            return self._require_state(path, intent.intent_id)
        states = self._read_journal(path, missing_ok=False)
        existing = _find_intent(states, intent.intent_id)
        if existing is not None:
            if existing.intent == intent:
                self._fsync_journal(path)
                return existing
            raise PurgeAuthorityError(
                f"Purge intent {intent.intent_id} conflicts with the intent "
                f"already recorded at {path}"
            )
        self._append_journal(
            path,
            intent.organization_id,
            (intent.to_dict(),),
            create=False,
        )
        return self._require_state(path, intent.intent_id)

    def mark_terminal(
        self,
        intent: PurgeIntent,
        *,
        completed_at: datetime,
    ) -> PurgeIntentState:
        """Append the terminal outcome for a recorded intent.

        A missing intent, a mismatched payload, or a conflicting earlier
        terminal outcome fails closed; an identical repeated terminal mark is
        idempotent.
        """
        if not isinstance(intent, PurgeIntent):
            raise PurgeAuthorityError(
                f"intent must be a PurgeIntent, got {type(intent).__name__}"
            )
        _require_aware_datetime(completed_at, label="completed_at")
        with _journal_lock(self._directory, intent.organization_id):
            return self._mark_terminal_locked(intent, completed_at=completed_at)

    def _mark_terminal_locked(
        self,
        intent: PurgeIntent,
        *,
        completed_at: datetime,
    ) -> PurgeIntentState:
        """Append the terminal outcome while the organization lock is held."""
        path = self._journal_path(intent.organization_id)
        states = self._read_journal(path, missing_ok=True)
        existing = _find_intent(states, intent.intent_id)
        if existing is None:
            raise PurgeAuthorityError(
                f"Purge intent {intent.intent_id} is not recorded at {path}; "
                "cannot mark it terminal"
            )
        if existing.intent != intent:
            raise PurgeAuthorityError(
                f"Purge intent {intent.intent_id} does not match the intent "
                f"recorded at {path}"
            )
        if existing.terminal is not None:
            if existing.terminal.completed_at == completed_at:
                self._fsync_journal(path)
                return existing
            raise PurgeAuthorityError(
                f"Purge intent {intent.intent_id} already has a different "
                f"terminal outcome at {path}"
            )
        terminal = PurgeTerminal(
            intent_id=intent.intent_id,
            organization_id=intent.organization_id,
            completed_at=completed_at,
        )
        self._append_journal(
            path,
            intent.organization_id,
            (terminal.to_dict(),),
            create=False,
        )
        return self._require_state(path, intent.intent_id)

    def mark_effects_complete(
        self,
        intent: PurgeIntent,
        *,
        completed_at: datetime,
    ) -> PurgeIntentState:
        """Append the deferred-file-effects completion for a recorded intent.

        A missing intent, a mismatched payload, or a conflicting earlier
        completion fails closed; an identical repeated mark is idempotent.
        """
        if not isinstance(intent, PurgeIntent):
            raise PurgeAuthorityError(
                f"intent must be a PurgeIntent, got {type(intent).__name__}"
            )
        _require_aware_datetime(completed_at, label="completed_at")
        with _journal_lock(self._directory, intent.organization_id):
            return self._mark_effects_complete_locked(
                intent,
                completed_at=completed_at,
            )

    def _mark_effects_complete_locked(
        self,
        intent: PurgeIntent,
        *,
        completed_at: datetime,
    ) -> PurgeIntentState:
        """Append the effects completion while the organization lock is held."""
        path = self._journal_path(intent.organization_id)
        states = self._read_journal(path, missing_ok=True)
        existing = _find_intent(states, intent.intent_id)
        if existing is None:
            raise PurgeAuthorityError(
                f"Purge intent {intent.intent_id} is not recorded at {path}; "
                "cannot mark its effects complete"
            )
        if existing.intent != intent:
            raise PurgeAuthorityError(
                f"Purge intent {intent.intent_id} does not match the intent "
                f"recorded at {path}"
            )
        if existing.effects is not None:
            if existing.effects.completed_at == completed_at:
                self._fsync_journal(path)
                return existing
            raise PurgeAuthorityError(
                f"Purge intent {intent.intent_id} already has a different "
                f"effects completion at {path}"
            )
        effects = PurgeEffects(
            intent_id=intent.intent_id,
            organization_id=intent.organization_id,
            completed_at=completed_at,
        )
        self._append_journal(
            path,
            intent.organization_id,
            (effects.to_dict(),),
            create=False,
        )
        return self._require_state(path, intent.intent_id)

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    def read_pending(self) -> tuple[PurgeIntentState, ...]:
        """Return every intent without a terminal outcome."""
        return tuple(state for state in self._read_all_journals() if state.is_pending)

    def read_terminal(self) -> tuple[PurgeIntentState, ...]:
        """Return every journal intent with a terminal outcome."""
        return tuple(state for state in self._read_all_journals() if state.is_terminal)

    def read_legacy_terminal(self) -> tuple[PurgeIntentState, ...]:
        """Return the v1 purge records as legacy terminal history.

        The legacy records are read-only inputs: this method never converts,
        rewrites, or prunes them.  Any unreadable or malformed legacy record
        fails closed.
        """
        try:
            records = read_purge_records(directory=self._legacy_directory)
        except PurgeRecordError as exc:
            raise PurgeAuthorityError(
                f"Could not read legacy purge records at "
                f"{self._legacy_directory}: {exc}"
            ) from exc
        states = tuple(_legacy_state(record) for record in records)
        return tuple(sorted(states, key=_state_sort_key))

    def read_legacy_provisional(self) -> tuple[PurgeIntentState, ...]:
        """Return the v1 records whose terminal mark is missing.

        A provisional record is an unfinished purge attempt, not proof that
        the purge completed.  Restore reconciliation must refuse or resolve it
        explicitly; this method never converts, rewrites, or prunes the
        records, and any unreadable or malformed record fails closed.
        """
        try:
            records = read_provisional_purge_records(directory=self._legacy_directory)
        except PurgeRecordError as exc:
            raise PurgeAuthorityError(
                f"Could not read provisional legacy purge records at "
                f"{self._legacy_directory}: {exc}"
            ) from exc
        states = tuple(_legacy_provisional_state(record) for record in records)
        return tuple(sorted(states, key=_state_sort_key))

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _journal_path(self, organization_id: uuid.UUID) -> Path:
        return self._directory / f"{organization_id}{_JOURNAL_SUFFIX}"

    def _read_all_journals(self) -> tuple[PurgeIntentState, ...]:
        directory = self._directory
        try:
            directory_stat = os.stat(directory, follow_symlinks=False)
        except FileNotFoundError:
            return ()
        except OSError as exc:
            raise PurgeAuthorityError(
                f"Could not read durable purge-authority directory {directory}: {exc}"
            ) from exc
        if stat.S_ISLNK(directory_stat.st_mode) or not stat.S_ISDIR(
            directory_stat.st_mode
        ):
            raise PurgeAuthorityError(
                f"Durable purge-authority path {directory} is not a directory"
            )
        try:
            with os.scandir(directory) as iterator:
                entries = sorted(
                    (
                        Path(entry.path)
                        for entry in iterator
                        if entry.name.endswith(_JOURNAL_SUFFIX)
                    ),
                    key=lambda entry: entry.name,
                )
        except OSError as exc:
            raise PurgeAuthorityError(
                f"Could not read durable purge-authority directory {directory}: {exc}"
            ) from exc
        states: list[PurgeIntentState] = []
        for entry in entries:
            states.extend(self._read_journal(entry, missing_ok=False))
        return tuple(sorted(states, key=_state_sort_key))

    def _read_journal(
        self,
        path: Path,
        *,
        missing_ok: bool,
        empty_ok: bool = False,
    ) -> tuple[PurgeIntentState, ...]:
        content = self._read_journal_content(
            path,
            missing_ok=missing_ok,
            empty_ok=empty_ok,
        )
        if not content:
            return ()
        lines = content.splitlines()
        expected_organization_id = _journal_organization_id(path)
        _parse_header(
            lines[0],
            path=path,
            line=1,
            expected_organization_id=expected_organization_id,
        )
        return _fold_events(
            lines[1:],
            path=path,
            expected_organization_id=expected_organization_id,
        )

    def _read_journal_content(
        self,
        path: Path,
        *,
        missing_ok: bool,
        empty_ok: bool,
    ) -> str:
        try:
            descriptor = os.open(
                path,
                os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
            )
        except FileNotFoundError:
            if missing_ok:
                return ""
            raise PurgeAuthorityError(
                f"Durable purge-authority journal {path} is missing"
            ) from None
        except OSError as exc:
            raise PurgeAuthorityError(
                f"Durable purge-authority journal {path} is unreadable: {exc}"
            ) from exc
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise PurgeAuthorityError(
                    f"Durable purge-authority journal {path} must be a regular file"
                )
            with os.fdopen(descriptor, "r", encoding="utf-8") as handle:
                descriptor = -1
                content = handle.read()
        except PurgeAuthorityError:
            raise
        except (OSError, UnicodeError) as exc:
            raise PurgeAuthorityError(
                f"Durable purge-authority journal {path} is unreadable: {exc}"
            ) from exc
        finally:
            if descriptor >= 0:
                os.close(descriptor)
        if not content:
            if empty_ok:
                return ""
            raise PurgeAuthorityError(
                f"Durable purge-authority journal {path} is empty"
            )
        if not content.endswith("\n"):
            raise PurgeAuthorityError(
                f"Durable purge-authority journal {path} is truncated"
            )
        return content

    def _require_state(self, path: Path, intent_id: uuid.UUID) -> PurgeIntentState:
        state = _find_intent(
            self._read_journal(path, missing_ok=False),
            intent_id,
        )
        if state is None:
            raise PurgeAuthorityError(
                f"Purge intent {intent_id} is missing from {path} after its write"
            )
        return state

    def _fsync_journal(self, path: Path) -> None:
        """Persist an existing journal and its directory entry on a retry."""
        try:
            descriptor = os.open(
                path,
                os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
            )
        except OSError as exc:
            raise PurgeAuthorityError(
                f"Could not reopen durable purge-authority journal {path}: {exc}"
            ) from exc
        try:
            os.fsync(descriptor)
        except OSError as exc:
            raise PurgeAuthorityError(
                f"Could not persist durable purge-authority journal {path}: {exc}"
            ) from exc
        finally:
            os.close(descriptor)
        try:
            _fsync_directory(path.parent)
        except OSError as exc:
            raise PurgeAuthorityError(
                f"Could not persist durable purge-authority journal {path}: {exc}"
            ) from exc

    def _append_journal(
        self,
        path: Path,
        organization_id: uuid.UUID,
        events: tuple[dict[str, object], ...],
        *,
        create: bool,
    ) -> None:
        if create:
            self._create_journal(path, organization_id, events)
            return
        temporary = self._directory / (
            f".{organization_id}.{secrets.token_hex(8)}.journal"
        )
        try:
            descriptor = os.open(
                temporary,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                _PRIVATE_FILE_MODE,
            )
            try:
                source = os.open(
                    path,
                    os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
                )
                try:
                    if not stat.S_ISREG(os.fstat(source).st_mode):
                        raise PurgeAuthorityError(
                            f"Durable purge-authority journal {path} must be a "
                            "regular file"
                        )
                    while True:
                        chunk = os.read(source, 64 * 1024)
                        if not chunk:
                            break
                        _write_all(descriptor, chunk)
                finally:
                    os.close(source)
                for event in events:
                    _write_all(descriptor, _encode_event(event))
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            os.replace(temporary, path)
        except PurgeAuthorityError:
            raise
        except OSError as exc:
            raise PurgeAuthorityError(
                f"Could not append durable purge-authority journal {path}: {exc}"
            ) from exc
        finally:
            _unlink_if_present(temporary)
        try:
            _fsync_directory(self._directory)
        except OSError as exc:
            raise PurgeAuthorityError(
                f"Could not persist durable purge-authority journal {path}: {exc}"
            ) from exc

    def _create_journal(
        self,
        path: Path,
        organization_id: uuid.UUID,
        events: tuple[dict[str, object], ...],
    ) -> None:
        temporary = self._directory / (
            f".{organization_id}.{secrets.token_hex(8)}.journal"
        )
        try:
            descriptor = os.open(
                temporary,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                _PRIVATE_FILE_MODE,
            )
            try:
                _write_all(
                    descriptor,
                    _encode_event(
                        {
                            "event": _EVENT_STREAM,
                            "organization_id": str(organization_id),
                            "schema_version": PURGE_AUTHORITY_SCHEMA_VERSION,
                        }
                    ),
                )
                for event in events:
                    _write_all(descriptor, _encode_event(event))
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            os.link(temporary, path)
        except FileExistsError as exc:
            raise PurgeAuthorityError(
                f"Durable purge-authority journal {path} appeared while it was "
                "being created; retry the intent write"
            ) from exc
        except OSError as exc:
            raise PurgeAuthorityError(
                f"Could not create durable purge-authority journal {path}: {exc}"
            ) from exc
        finally:
            _unlink_if_present(temporary)
        try:
            _fsync_directory(self._directory)
        except OSError as exc:
            raise PurgeAuthorityError(
                f"Could not persist durable purge-authority journal {path}: {exc}"
            ) from exc
