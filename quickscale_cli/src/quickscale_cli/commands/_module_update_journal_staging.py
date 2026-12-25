"""Staging cleanup for the module-update journal transaction.

Implementation detail of :mod:`quickscale_cli.commands._module_update_journal`.
Discard of transaction-owned staging roots and state stages lives beside
the journal surface in its own module, so the hub module stays below the
source-size gate.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import quickscale_cli.commands._module_update_journal_model as _journal_model
from quickscale_cli.commands._module_update_journal_model import (
    _UNSTAGE_ARGV,
    UPDATE_STAGING_RELATIVE_PATH,
    _UpdateJournal,
    _UpdateJournalError,
)


def _journal_staging_root(project_path: Path, journal: _UpdateJournal) -> Path:
    """Return the transaction-owned staging root for *journal*."""
    return Path(project_path) / UPDATE_STAGING_RELATIVE_PATH / journal.transaction_id


def _journal_staging_relative_prefix(journal: _UpdateJournal) -> str:
    """Return the transaction-owned staging prefix as a POSIX relative path."""
    transaction_id = getattr(journal, "transaction_id", "")
    if not transaction_id:
        return UPDATE_STAGING_RELATIVE_PATH.as_posix()
    return (UPDATE_STAGING_RELATIVE_PATH / transaction_id).as_posix()


def _journal_state_stage_prefix(journal: _UpdateJournal) -> str:
    """Return the transaction-owned state-writer stage prefix."""
    transaction_id = getattr(journal, "transaction_id", "")
    return f".quickscale/.state.yml.{transaction_id}." if transaction_id else ""


def _journal_state_stage_entries(
    project_path: Path, journal: _UpdateJournal
) -> list[Path]:
    """Return this transaction's leftover state-writer stages."""
    state_dir = Path(project_path) / ".quickscale"
    prefix = f"state.yml.{journal.transaction_id}."
    try:
        entries = sorted(state_dir.iterdir(), key=lambda entry: entry.name)
    except FileNotFoundError:
        return []
    except OSError as error:
        raise _UpdateJournalError(
            f"Failed to inspect the state staging directory {state_dir}: {error}. "
            "Reconcile the module set manually."
        ) from error
    return [
        entry
        for entry in entries
        if entry.name.startswith(f".{prefix}") and entry.name.endswith(".tmp")
    ]


def _unstage_journal_path(project_path: Path, relative: str) -> None:
    """Remove a transaction path's index entries without touching its bytes.

    The removal is forced so a modified worktree copy cannot keep the entry,
    and the index is re-read so cleanup refuses rather than leaving an entry
    for a later rollback commit.  A non-Git project has no index to clean.
    """
    removed = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [*_UNSTAGE_ARGV, relative],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if removed.returncode != 0:
        if "not a git repository" in removed.stderr:
            return
        raise _UpdateJournalError(  # noqa: S608 - operator diagnostic text, not SQL
            f"Failed to unstage the transaction path {relative}: "  # noqa: S608
            f"{removed.stderr.strip() or 'git rm failed'}. Reconcile the module "
            "set manually."
        )
    remaining = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "ls-files", "-z", "--", relative],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if remaining.returncode != 0 or remaining.stdout.strip():
        raise _UpdateJournalError(  # noqa: S608 - operator diagnostic text, not SQL
            f"The transaction path {relative} still has index entries after "  # noqa: S608
            "cleanup. Reconcile the module set manually."
        )


def _discard_journal_state_stages(project_path: Path, journal: _UpdateJournal) -> None:
    """Remove only this transaction's leftover state-writer stages."""
    _unstage_journal_path(
        project_path,
        f".quickscale/.state.yml.{journal.transaction_id}.*.tmp",
    )
    for entry in _journal_state_stage_entries(project_path, journal):
        try:
            mode = os.lstat(entry).st_mode
        except FileNotFoundError:
            continue
        except OSError as error:
            raise _UpdateJournalError(
                f"Failed to inspect the state stage {entry}: {error}. "
                "Reconcile the module set manually."
            ) from error
        if not stat.S_ISREG(mode):
            raise _UpdateJournalError(
                f"The state stage {entry} is not a regular file. "
                "Reconcile the module set manually."
            )
        _unstage_journal_path(project_path, entry.relative_to(project_path).as_posix())
        try:
            entry.unlink(missing_ok=True)
        except OSError as error:
            raise _UpdateJournalError(
                f"Failed to remove the state stage {entry}: {error}. "
                "Fix the filesystem state and retry."
            ) from error


def _assert_journal_staging_owned(project_path: Path, journal: _UpdateJournal) -> None:
    """Refuse a staging area that names another transaction or a special entry."""
    parent = Path(project_path) / UPDATE_STAGING_RELATIVE_PATH
    try:
        entries = sorted(parent.iterdir(), key=lambda entry: entry.name)
    except FileNotFoundError:
        entries = []
    except OSError as error:
        raise _UpdateJournalError(
            f"Failed to inspect the update staging area {parent}: {error}. "  # noqa: S608
            "Reconcile the module set manually."
        ) from error
    foreign = [entry.name for entry in entries if entry.name != journal.transaction_id]
    if foreign:
        raise _UpdateJournalError(  # noqa: S608 - operator diagnostic text, not SQL
            "The update staging area holds entries from another transaction or "  # noqa: S608
            f"operator work: {', '.join(foreign)}. Resuming would treat them as "
            "its own, so reconcile the module set manually."
        )
    staging_relative = UPDATE_STAGING_RELATIVE_PATH.as_posix()
    listing = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "ls-files", "-z", "--", staging_relative],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if listing.returncode == 0:
        allowed_prefix = f"{staging_relative}/{journal.transaction_id}"
        foreign_index = [
            path
            for path in listing.stdout.split("\0")
            if path
            and path != allowed_prefix
            and not path.startswith(allowed_prefix + "/")
        ]
        if foreign_index:
            raise _UpdateJournalError(
                "The update staging area holds index entries from another "  # noqa: S608
                f"transaction or operator work: {', '.join(foreign_index[:5])}. "
                "Resuming would commit them, so reconcile the module set manually."
            )
    elif "not a git repository" not in listing.stderr:
        raise _UpdateJournalError(
            "The update staging area's index entries could not be inspected. "
            "Reconcile the module set manually."
        )
    root = parent / journal.transaction_id
    try:
        mode = os.lstat(root).st_mode
    except FileNotFoundError:
        return
    except OSError as error:
        raise _UpdateJournalError(  # noqa: S608 - operator diagnostic text, not SQL
            f"Failed to inspect the update staging root {root}: {error}. "  # noqa: S608
            "Reconcile the module set manually."
        ) from error
    if not stat.S_ISDIR(mode):
        raise _UpdateJournalError(  # noqa: S608 - operator diagnostic text, not SQL
            f"The update staging root {root} is not a directory. "  # noqa: S608
            "Reconcile the module set manually."
        )


def _discard_journal_staging_root(project_path: Path, journal: _UpdateJournal) -> None:
    """Remove only this transaction's staging root, after proving its name."""
    _assert_journal_staging_owned(project_path, journal)
    parent = Path(project_path) / UPDATE_STAGING_RELATIVE_PATH
    root = parent / journal.transaction_id
    _unstage_journal_path(project_path, _journal_staging_relative_prefix(journal))
    if root.exists():
        try:
            shutil.rmtree(root)
        except OSError as error:
            raise _UpdateJournalError(  # noqa: S608 - operator diagnostic text, not SQL
                f"Failed to remove the update staging root {root}: {error}. "
                "Fix the filesystem state and retry."
            ) from error
    if parent.exists():
        try:
            parent.rmdir()
        except FileNotFoundError:
            pass
        except OSError:
            # A concurrent writer or a non-empty parent is handled by the next
            # resume's ownership check; do not hide a foreign entry by force.
            pass


def _clear_update_journal_when_proven(
    project_path: Path,
    journal: _UpdateJournal,
    *,
    just_committed: bool = False,
    no_op: bool = False,
    complete: bool = False,
) -> bool:
    """Clear only through a just-finished set or the resumed complete proof.

    ``just_committed`` is passed immediately after this process's set commit
    moved ``HEAD``; ``no_op`` after a successful finalize that staged nothing;
    ``complete`` when the resumed proof shows every target, state and tree
    already matches.  ``prepared``, ``mutating`` and ``finishing`` phases never
    clear without one of those signals, and an unknown phase is refused by the
    loader before this gate runs.
    """
    if not (just_committed or no_op or complete):
        return False
    _discard_journal_state_stages(project_path, journal)
    _discard_journal_staging_root(project_path, journal)
    _journal_model._clear_update_journal(project_path)
    return True
