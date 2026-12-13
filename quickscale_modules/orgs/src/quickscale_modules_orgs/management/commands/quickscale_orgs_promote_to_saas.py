"""Normalize personal organizations for SaaS mode adoption."""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand

from quickscale_modules_orgs.management.commands._promotion import (
    promote_personal_organization_slugs,
)


class Command(BaseCommand):
    help = (
        "Ensure every personal organization has a valid unique slug and print the "
        "required QS_ORGS_MODE SaaS setting change."
    )

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--dry-run",
            action="store_true",
            default=False,
            help="Report the slug changes without saving them.",
        )

    def handle(self, *args: object, **options: object) -> None:
        del args
        dry_run = bool(options.get("dry_run", False))
        lines, updated_count = promote_personal_organization_slugs(dry_run=dry_run)

        for line in lines:
            self.stdout.write(line)

        if dry_run:
            summary = (
                "quickscale_orgs_promote_to_saas would update "
                f"{updated_count} personal organizations."
            )
        else:
            summary = (
                "quickscale_orgs_promote_to_saas updated "
                f"{updated_count} personal organizations."
            )
        self.stdout.write(self.style.SUCCESS(summary))
        self.stdout.write("Required settings change: QS_ORGS_MODE = 'saas'")
