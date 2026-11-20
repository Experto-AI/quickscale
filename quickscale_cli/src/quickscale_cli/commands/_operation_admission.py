"""One under-lock admission check for project recovery journals.

Apply and update each keep a recovery record: the apply recovery ledger
(``.quickscale/apply-recovery.yml``) and the update journal
(``.quickscale/update-journal.yml``).  Either record means a project mutation
is unfinished, so a sibling command must not start while it is present.

Callers invoke :func:`enforce_project_admission` only after acquiring the
shared ``.quickscale/state.lock``.  The check then re-reads the existing
record formats under that lock, closing the preflight-to-lock window instead
of trusting a presence check taken before the lock.

The owner of a record is allowed through: ``apply`` ignores the apply ledger
(its own intent gate checks it), and ``update`` ignores the update journal
(its own resume loads it).  A malformed sibling record refuses the run rather
than being treated as absent, so a changed or unreadable intent never passes.
"""

from __future__ import annotations

from pathlib import Path

import click

import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._state as _state
import quickscale_core.apply as _apply


class AdmissionError(RuntimeError):
    """A recovery record cannot be read or does not match its schema."""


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
    try:
        return _module_update_journal._load_update_journal(project_path)
    except _module_update_journal._UpdateJournalError as error:
        raise AdmissionError(
            f"Failed to load .quickscale/update-journal.yml: {error} "
            "Fix or remove the journal before another project operation."
        ) from error


def pending_apply_recovery(project_path: Path) -> _apply.RecoveryLedger | None:
    """Return the validated pending apply recovery ledger, or ``None``.

    Raises:
        AdmissionError: When the ledger exists but cannot be read.
    """
    try:
        return _state._load_apply_recovery_ledger(project_path)
    except (_apply.LedgerError, OSError, UnicodeError) as error:
        raise AdmissionError(
            f"Failed to load .quickscale/apply-recovery.yml: {error} "
            "Fix or clear the recovery ledger before another project operation."
        ) from error


def enforce_project_admission(project_path: Path, *, operation: str) -> None:
    """Refuse *operation* while a sibling command's record is unresolved.

    Call this while holding the shared ``.quickscale/state.lock``.  The owner
    of a record is allowed through: ``apply`` ignores the apply ledger, and
    ``update`` ignores the update journal.

    Args:
        project_path: Root of the generated project.
        operation: ``"apply"`` or ``"update"``.

    Raises:
        click.ClickException: When a sibling record is pending or unreadable.
        ValueError: For an operation outside the admission contract.
    """
    try:
        if operation == "apply":
            if pending_update_journal(project_path) is not None:
                raise click.ClickException(
                    "An interrupted module update is pending. Run "
                    "'quickscale update' to restore or finish the recorded "
                    "module set before applying."
                )
            return

        if operation == "update":
            if pending_apply_recovery(project_path) is not None:
                raise click.ClickException(
                    "An interrupted apply is pending. Run 'quickscale apply' "
                    "to resume or finish it before updating modules. If it "
                    "cannot be resumed, review the project and run "
                    "'quickscale apply --discard-recovery' to remove only the "
                    "recovery pointer."
                )
            return
    except AdmissionError as error:
        if operation == "apply":
            raise click.ClickException(
                "An interrupted module update is pending, but its journal "
                f"could not be read. {error} Run 'quickscale update' after "
                "fixing the journal, or remove it before another project "
                "operation."
            ) from error
        raise click.ClickException(
            "An interrupted apply is pending, but its recovery ledger could "
            f"not be read. {error} Run 'quickscale apply' after fixing or "
            "clearing the ledger, or remove it before another project "
            "operation."
        ) from error

    raise ValueError(f"Unsupported project operation for admission: {operation!r}")
