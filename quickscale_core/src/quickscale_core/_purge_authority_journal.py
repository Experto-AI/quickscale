"""Legacy filesystem purge-journal reader for the organizations import.

The file journal is retired: no production path writes it or reads it as purge
authority.  This private module keeps the fail-closed readers and the legacy v1
read-through that ``quickscale_orgs_import_journal_history`` needs to move an
existing journal into the database purge history.  A journal carries ``intent``,
``terminal``, and ``effects`` events; the effects event proves the intent's
deferred file work completed.

The reader never creates, rewrites, or prunes its store.  A missing store is
unavailable authority, not an empty history: a redeploy or a dropped volume must
not look like an empty history.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

from quickscale_core._purge_authority_events import (
    _fold_events,
    _legacy_provisional_state,
    _legacy_state,
    _parse_header,
    _state_sort_key,
)
from quickscale_core._purge_authority_files import _journal_organization_id
from quickscale_core._purge_authority_types import (
    PurgeAuthorityError,
    PurgeIntentState,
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


class FilesystemPurgeAuthority:
    """Read-only filesystem reader for the retired purge journal."""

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
            states.extend(self._read_journal(entry))
        return tuple(sorted(states, key=_state_sort_key))

    def _read_journal(self, path: Path) -> tuple[PurgeIntentState, ...]:
        content = self._read_journal_content(path)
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

    def _read_journal_content(self, path: Path) -> str:
        try:
            descriptor = os.open(
                path,
                os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
            )
        except FileNotFoundError:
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
            raise PurgeAuthorityError(
                f"Durable purge-authority journal {path} is empty"
            )
        if not content.endswith("\n"):
            raise PurgeAuthorityError(
                f"Durable purge-authority journal {path} is truncated"
            )
        return content
