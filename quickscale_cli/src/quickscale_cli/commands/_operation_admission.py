"""One under-lock admission check for project recovery records.

Apply, update and removal each keep a recovery record: the apply recovery
ledger (``.quickscale/apply-recovery.yml``), the update journal
(``.quickscale/update-journal.yml``) and the removal recovery record
(``.quickscale/remove-recovery/record.yml``).  Any record means a project
mutation is unfinished, so a sibling command must not start while it is present.

Callers invoke :func:`enforce_project_admission` only after acquiring the
shared ``.quickscale/state.lock``.  The check then re-reads the existing
record formats under that lock, closing the preflight-to-lock window instead
of trusting a presence check taken before the lock.

The owner of a record is allowed through: ``apply`` ignores the apply ledger
(its own intent gate checks it), ``update`` ignores the update journal (its own
resume loads it), and a removal retry for the recorded module ignores that
module's removal record (``remove_command`` continues it).  ``deploy`` owns no
record and refuses all three.  ``remove`` refuses the update journal and the
apply ledger, and refuses another module's removal record.  A malformed
sibling record refuses the run rather than being treated as absent, so a
changed or unreadable intent never passes.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import click

import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._module_update_journal_model as _journal_model
import quickscale_cli.commands._remove_recovery as _remove_recovery
import quickscale_cli.commands._remove_recovery_record as _record
import quickscale_cli.commands._state as _state
import quickscale_core.apply as _apply


class AdmissionError(RuntimeError):
    """A recovery record cannot be read or does not match its schema."""


def _record_state(path: Path) -> str:
    """Return ``"absent"`` only for a missing record that is safe to read.

    A record that exists must be a regular file.  Refusing a directory, FIFO,
    socket, device or symlink here keeps the loader from blocking on a special
    file or following an operator's link.
    """
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return "absent"
    except OSError as error:
        raise AdmissionError(f"Failed to inspect {path}: {error}") from error
    if not stat.S_ISREG(info.st_mode):
        raise AdmissionError(
            f"Failed to load {path}: the path exists but is not a regular "
            "file. Fix or remove it before another project operation."
        )
    return "present"


def pending_update_journal(
    project_path: Path,
) -> _module_update_journal._UpdateJournal | None:
    """Return the validated pending update journal, or ``None`` when absent.

    The existing closed-schema loader is the authority: a journal that cannot
    be read is a refusal, not an absent record.

    Raises:
        AdmissionError: When the journal exists but cannot be read or does not
            match the supported schema.
    """
    path = _journal_model._update_journal_path(project_path)
    if _record_state(path) == "absent":
        return None
    try:
        journal = _module_update_journal._load_update_journal(project_path)
    except (
        _module_update_journal._UpdateJournalError,
        OSError,
        UnicodeError,
    ) as error:
        raise AdmissionError(
            f"Failed to load .quickscale/update-journal.yml: {error} "
            "Fix or remove the journal before another project operation."
        ) from error
    if journal is None:
        raise AdmissionError(
            "Failed to load .quickscale/update-journal.yml: the path exists "
            "but is not a readable journal. Fix or remove it before another "
            "project operation."
        )
    return journal


def pending_apply_recovery(project_path: Path) -> _apply.RecoveryLedger | None:
    """Return the validated pending apply recovery ledger, or ``None``.

    Raises:
        AdmissionError: When the ledger exists but cannot be read.
    """
    path = Path(project_path) / ".quickscale" / "apply-recovery.yml"
    if _record_state(path) == "absent":
        return None
    try:
        ledger = _state._load_apply_recovery_ledger(project_path)
    except (_apply.LedgerError, OSError, UnicodeError) as error:
        raise AdmissionError(
            f"Failed to load .quickscale/apply-recovery.yml: {error} "
            "Fix or clear the recovery ledger before another project operation."
        ) from error
    if ledger is None:
        raise AdmissionError(
            "Failed to load .quickscale/apply-recovery.yml: the path exists "
            "but is not a readable ledger. Fix or clear it before another "
            "project operation."
        )
    return ledger


def pending_remove_recovery(
    project_path: Path,
) -> _remove_recovery.RemovalRecord | None:
    """Return the validated pending removal record, or ``None``.

    Raises:
        AdmissionError: When the store or record exists but cannot be read.
    """
    try:
        return _record.load_record(project_path)
    except _record.RemovalRecoveryError as error:
        raise AdmissionError(
            "Failed to load .quickscale/remove-recovery/record.yml: "
            f"{error} Reconcile the removal before another project operation."
        ) from error


def _refuse_pending_removal(
    project_path: Path,
    *,
    operation: str,
    module: str | None,
) -> None:
    """Refuse *operation* while a removal record it does not own is pending."""
    try:
        record = pending_remove_recovery(project_path)
    except AdmissionError as error:
        raise click.ClickException(
            "An interrupted removal is pending, but its recovery record could "
            f"not be read. {error} Finish or reconcile the removal before "
            f"{operation}."
        ) from error
    if record is None:
        return
    if operation == "remove" and module is not None and record.module == module:
        return
    if operation == "remove":
        raise click.ClickException(
            f"An interrupted removal of module {record.module!r} is pending. "
            "Retry that removal to continue it, or reconcile "
            ".quickscale/remove-recovery before removing a different module."
        )
    raise click.ClickException(
        f"An interrupted removal of module {record.module!r} is pending. "
        f"Retry that removal to finish or roll it back before {operation}."
    )


def _refuse_pending_journal(
    project_path: Path,
    *,
    operation: str,
) -> None:
    """Refuse *operation* while an update journal the operation does not own exists."""
    try:
        journal = pending_update_journal(project_path)
    except AdmissionError as error:
        raise click.ClickException(
            "An interrupted module update is pending, but its journal could "
            f"not be read. {error} Run 'quickscale update' after fixing the "
            f"journal, or remove it before {operation}."
        ) from error
    if journal is not None:
        raise click.ClickException(
            "An interrupted module update is pending. Run 'quickscale update' "  # noqa: S608 - operator diagnostic text, not SQL
            "to restore or finish the recorded module set before "
            f"{operation}."
        )


def _refuse_pending_apply(
    project_path: Path,
    *,
    operation: str,
) -> None:
    """Refuse *operation* while an apply recovery ledger the operation does not own exists."""
    try:
        ledger = pending_apply_recovery(project_path)
    except AdmissionError as error:
        raise click.ClickException(
            "An interrupted apply is pending, but its recovery ledger could "
            f"not be read. {error} Run 'quickscale apply' after fixing or "
            f"clearing the ledger, or remove it before {operation}."
        ) from error
    if ledger is not None:
        raise click.ClickException(
            "An interrupted apply is pending. Run 'quickscale apply' to resume "
            f"or finish it before {operation}. If it cannot be resumed, review "
            "the project and run 'quickscale apply --discard-recovery' to "
            "remove only the recovery pointer."
        )


def enforce_project_admission(
    project_path: Path,
    *,
    operation: str,
    module: str | None = None,
) -> None:
    """Refuse *operation* while a sibling command's record is unresolved.

    Call this while holding the shared ``.quickscale/state.lock``.  The owner
    of a record is allowed through: ``apply`` ignores the apply ledger,
    ``update`` ignores the update journal, a removal retry for the recorded
    module ignores its removal record, and ``deploy`` refuses every record it
    does not own.

    Args:
        project_path: Root of the generated project.
        operation: ``"apply"``, ``"update"``, ``"remove"`` or ``"deploy"``.
        module: The module a removal retry names, when *operation* is
            ``"remove"``.

    Raises:
        click.ClickException: When a sibling record is pending or unreadable.
        ValueError: For an operation outside the admission contract.
    """
    if operation == "deploy":
        _refuse_pending_journal(project_path, operation="deploying")
        _refuse_pending_apply(project_path, operation="deploying")
        _refuse_pending_removal(project_path, operation="deploy", module=None)
        return

    if operation == "apply":
        _refuse_pending_journal(project_path, operation="applying")
        _refuse_pending_removal(project_path, operation="apply", module=None)
        return

    if operation == "update":
        _refuse_pending_apply(project_path, operation="updating modules")
        _refuse_pending_removal(project_path, operation="update", module=None)
        return

    if operation == "remove":
        _refuse_pending_journal(project_path, operation="removing modules")
        _refuse_pending_apply(project_path, operation="removing modules")
        _refuse_pending_removal(project_path, operation="remove", module=module)
        return

    raise ValueError(f"Unsupported project operation for admission: {operation!r}")
