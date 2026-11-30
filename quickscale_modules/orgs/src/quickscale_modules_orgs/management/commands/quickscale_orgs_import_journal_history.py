"""Import the file purge journal's terminal purges into the database history.

``quickscale_orgs_import_journal_history`` moves the terminal outcomes the
append-only file journal records into ``OrganizationPurgeHistory`` so a project
can retire the journal.  The journal is read-only: the command never appends,
rewrites, prunes, or deletes it.  Pass ``--directory`` to name the legacy
journal explicitly, because the generated settings now refuse the retired
``QS_PURGE_AUTHORITY_DIRECTORY`` variable at startup.

The database history is control-plane data outside the tenant-isolation
contract, and the generated runtime role writes it during a purge, so this
command runs under the restricted runtime role like orgs' other commands.

Idempotency and refusal contract:

* Missing journal store — ``CommandError``; a missing store is unavailable
  authority, not an empty history.
* Unreadable, malformed, or truncated journal — ``CommandError``.
* Pending intent with no later terminal intent — ``CommandError`` with no
  rows written.
* Another purge, restore or media sync running — ``CommandError``; the import
  holds the shared lifecycle lease so the journal and history are read as one
  consistent state.
* Terminal purge already recorded with the same identity — no-op.
* Terminal purge absent from the database — one history row per organization.
* ``--dry-run`` reports the same counts and writes nothing.
"""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandError

from quickscale_core.runtime import PurgeAuthorityError
from quickscale_modules_orgs._purge_history_import import (
    import_organization_purge_history,
)


class Command(BaseCommand):
    help = (
        "Import the terminal organization purges a legacy file purge journal "
        "records into the database purge history; a rerun is idempotent."
    )

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--directory",
            dest="directory",
            type=str,
            default=None,
            help=(
                "Absolute path to the legacy file purge journal directory. "
                "Required: the retired QS_PURGE_AUTHORITY_DIRECTORY setting is "
                "no longer read."
            ),
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help=(
                "Report the journal and the rows the import would create or "
                "update without writing."
            ),
        )

    def handle(self, *args: object, **options: Any) -> None:
        del args
        dry_run = bool(options["dry_run"])
        directory = options.get("directory")
        try:
            summary = import_organization_purge_history(
                directory=directory,
                dry_run=dry_run,
            )
        except PurgeAuthorityError as exc:
            raise CommandError(
                f"The purge-history import failed or was refused: {exc}"
            ) from exc
        if summary.dry_run:
            self.stdout.write(
                self.style.WARNING("Dry run: no purge-history rows were written.")
            )
        self.stdout.write(
            self.style.SUCCESS(
                "Purge journal: "
                f"{summary.terminal_records} terminal record(s) for "
                f"{summary.organization_count} organization(s)."
            )
        )
        if summary.dry_run:
            self.stdout.write(
                f"Would create {summary.created} row(s), update "
                f"{summary.updated} row(s), leave {summary.unchanged} unchanged."
            )
            return
        self.stdout.write(
            f"Created {summary.created} row(s), updated {summary.updated} row(s), "
            f"left {summary.unchanged} unchanged."
        )
