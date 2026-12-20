"""Dry-run or execute snapshot media sync against target runtime settings."""

import json

from django.core.management.base import BaseCommand, CommandError

from quickscale_core.runtime import (
    ADAPTER_FUNCTIONS,
    BackupError,
    mark_maintenance_job,
)


class Command(BaseCommand):
    """Management command for source-side media sync execution."""

    help = "Dry-run or execute media sync for a stored backup snapshot"

    def add_arguments(self, parser) -> None:  # type: ignore[no-untyped-def]
        parser.add_argument("snapshot_id", help="Public stored snapshot locator")
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Validate media sync inputs without copying objects.",
        )
        parser.add_argument(
            "--target-runtime-json",
            default="{}",
            help=(
                "JSON object of target runtime settings for the adapter call. "
                'Example: \'{"MEDIA_ROOT": "/path/to/target"}\'.'
            ),
        )
        parser.add_argument(
            "--json",
            action="store_true",
            dest="as_json",
            help="Emit structured media sync output for automation.",
        )

    def handle(self, *args, **options) -> None:  # type: ignore[no-untyped-def]
        # This management command is the explicitly scoped operator job: it may
        # run inside a deployment whose web process declares itself serving.
        mark_maintenance_job("backups-sync-media")
        try:
            target_runtime_settings = json.loads(options["target_runtime_json"])
        except json.JSONDecodeError as exc:
            raise CommandError(
                "--target-runtime-json must be a valid JSON object."
            ) from exc
        if not isinstance(target_runtime_settings, dict):
            raise CommandError("--target-runtime-json must be a JSON object.")

        try:
            result = ADAPTER_FUNCTIONS["sync_media"](
                options["snapshot_id"],
                dry_run=bool(options["dry_run"]),
                target_runtime_settings=target_runtime_settings,
            )
        except BackupError as exc:
            raise CommandError(str(exc)) from exc

        # A mutating sync that copied only part of the planned files is a
        # failure, not a success: emit the one report first, then raise so
        # automation sees a nonzero exit. A dry run copies nothing, so its
        # partial report stays a succeeding preview outcome.
        partial_failure = None
        if (
            not options["dry_run"]
            and str(result.get("status") or "").strip() == "partial"
        ):
            partial_failure = self._partial_failure_message(result)

        if options["as_json"]:
            self.stdout.write(json.dumps(result, indent=2, sort_keys=True))
            if partial_failure is not None:
                raise CommandError(partial_failure)
            return

        if partial_failure is None:
            action = "Validated" if options["dry_run"] else "Synced"
            self.stdout.write(
                self.style.SUCCESS(
                    f"{action} media for snapshot {result['snapshot_id']}"
                )
            )
        self.stdout.write(f"Status: {result['status']}")
        self.stdout.write(f"Strategy: {result['strategy']}")
        self.stdout.write(f"Planned count: {result['planned_count']}")
        self.stdout.write(f"Copied count: {result['copied_count']}")
        self.stdout.write(f"Missing paths: {len(result['missing_paths'])}")
        if partial_failure is not None:
            raise CommandError(partial_failure)

    def _partial_failure_message(self, result: dict[str, object]) -> str:
        """Name the missing paths and where the copied files landed."""
        missing_paths = result.get("missing_paths")
        missing = (
            ", ".join(str(path) for path in missing_paths)
            if isinstance(missing_paths, list) and missing_paths
            else "unknown paths"
        )
        destination = result.get("target_destination")
        where = "at the target destination in the report"
        if isinstance(destination, dict):
            backend = str(destination.get("backend") or "").strip().lower()
            if backend in {"local", "filesystem", "file"}:
                media_root = str(destination.get("media_root") or "").strip()
                if media_root:
                    where = f"under {media_root}"
            elif backend in {"s3", "r2"}:
                bucket = str(destination.get("bucket_name") or "").strip()
                # Quote the core-reported prefix verbatim, trailing
                # whitespace included: it is the exact object-key prefix
                # the copies landed under.
                location = str(destination.get("location") or "")
                if bucket:
                    where = f"in bucket {bucket}"
                    if location:
                        where += f" under the '{location}' object-key prefix"
        return (
            f"Partial media sync for snapshot {result['snapshot_id']}: "
            f"copied {result['copied_count']} of {result['planned_count']} "
            f"file(s); missing: {missing}. "
            f"Inspect the already copied files {where} before retrying: "
            "read the planned inventory from media-sync-manifest.json with "
            f"`python manage.py quickscale_backups_report {result['snapshot_id']} "
            "--sidecar-payload media-sync-manifest.json --json` inside the backend "
            f"and compare it with missing_paths at {where} in the transfer's "
            "normalized form (trimming surrounding whitespace, converting "
            "backslashes to forward slashes, removing leading slashes, and "
            "collapsing repeated slashes): inventory entries with no match "
            "in missing_paths are the files already copied."
        )
