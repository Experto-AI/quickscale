"""Website migration command-line entry points."""

from .execution import run_website_migration
from .model import (
    WebsiteMigrationInput,
    _append_blocker,
    _append_check,
    _append_completed_step,
)
from .planning import _build_pending_manual_actions
from .promotion_journal import _read_promotion_journal
from .promotion_paths import _reserved_promotion_paths
from .recipient_promotion import (
    PromotionLockError,
    _iterate_promotion_journal,
    _iterate_retained_dir,
    _iterate_stage_dir,
    _promotion_lock,
)
import argparse
import stat
import sys
from ..report_rendering import (
    render_report_json,
    render_report_summary,
    write_report_file,
)
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO


def _add_common_arguments(subparser: argparse.ArgumentParser) -> None:
    """Add the donor/recipient inputs shared by every workflow mode."""
    subparser.add_argument(
        "--donor",
        required=True,
        help="Absolute path to the donor project",
    )
    subparser.add_argument(
        "--recipient",
        required=True,
        help="Absolute path to the recipient project",
    )
    subparser.add_argument(
        "--dry-run",
        action="store_true",
        help="Emit the planned actions only without mutating files or running verification",
    )
    subparser.add_argument(
        "--report-path",
        help=(
            "Optional path outside the recipient and promotion paths where the "
            "JSON report should be written"
        ),
    )


def build_argument_parser() -> argparse.ArgumentParser:
    """Build the website migration argument parser."""
    parser = argparse.ArgumentParser(
        description=(
            "Run the maintainer-only fresh-first website migration workflow. The "
            "workflow can execute deterministically through local verification."
        )
    )
    subparsers = parser.add_subparsers(dest="mode", required=True)

    fresh_first = subparsers.add_parser(
        "fresh-first",
        help=(
            "Run the fresh-first workflow: donor is the current beta site and recipient "
            "is a fresh scaffold."
        ),
    )
    _add_common_arguments(fresh_first)

    iterate = subparsers.add_parser(
        "iterate",
        help=(
            "Run one migration iteration: regenerate the throwaway recipient from the "
            "donor's quickscale.yml, then run the fresh-first workflow."
        ),
    )
    _add_common_arguments(iterate)
    iterate.add_argument(
        "--existing-recipient",
        action="store_true",
        help=(
            "Skip the regeneration: migrate an existing plan + apply baseline in place, "
            "keeping its .git history"
        ),
    )

    return parser


def parse_cli_args(argv: Sequence[str] | None = None) -> WebsiteMigrationInput:
    """Parse CLI arguments into a normalized input object."""
    parser = build_argument_parser()
    parsed = parser.parse_args(list(argv) if argv is not None else None)
    return WebsiteMigrationInput(
        mode=parsed.mode,
        donor=Path(parsed.donor),
        recipient=Path(parsed.recipient),
        dry_run=parsed.dry_run,
        report_path=Path(parsed.report_path) if parsed.report_path else None,
        existing_recipient=getattr(parsed, "existing_recipient", False),
    )


def _promotion_journal_error(recipient: Path) -> ValueError | None:
    """Return the error that makes a reserved-spelling journal unverifiable.

    Report admission reserves the promotion journal for the recipient spelling
    and its resolved spelling, including the resolved target of a rejected
    recipient symlink. Publication is suppressed when any of those spellings
    carries an unverifiable journal.
    """
    spellings = tuple(dict.fromkeys((recipient, recipient.resolve())))
    for spelling in spellings:
        error = _journal_spelling_error(spelling)
        if error is not None:
            return error
    return None


def _journal_present(recipient: Path) -> bool:
    """Return whether a journal exists or cannot be inspected."""
    try:
        _iterate_promotion_journal(recipient).lstat()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


def _locked_promotion_journal_error(recipient: Path) -> ValueError | None:
    """Check the journal under the admission lock so a concurrent run cannot race."""
    spellings = tuple(dict.fromkeys((recipient, recipient.resolve())))
    if not any(_journal_present(spelling) for spelling in spellings):
        return None
    try:
        with _promotion_lock(recipient):
            return _promotion_journal_error(recipient)
    except PromotionLockError as exc:
        return ValueError(f"Could not inspect the promotion journal: {exc}")


def _journal_spelling_error(recipient: Path) -> ValueError | None:
    """Return the error that makes one recipient spelling's journal unverifiable."""
    journal_path = _iterate_promotion_journal(recipient)
    try:
        info = journal_path.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        return ValueError(f"Could not inspect the promotion journal: {exc}")
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        return ValueError(
            f"the promotion journal path {journal_path} is not a regular file"
        )
    try:
        _read_promotion_journal(
            journal_path,
            recipient=recipient,
            retained_dir=_iterate_retained_dir(recipient),
            stage_dir=_iterate_stage_dir(recipient),
        )
    except ValueError as exc:
        return exc
    return None


def run_website_migration_cli(
    argv: Sequence[str] | None = None,
    *,
    stdout: TextIO | None = None,
) -> int:
    """Execute the website migration CLI."""
    output_stream = stdout if stdout is not None else sys.stdout
    inputs = parse_cli_args(argv)
    try:
        report = run_website_migration(inputs)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if inputs.report_path is not None and not any(
        check.name == "report-path" and check.status == "failed"
        for check in report.preflight_checks
    ):
        reserved_files, reserved_dirs = _reserved_promotion_paths(inputs.recipient)
        admitted_destination = (
            Path(report.admitted_report_path)
            if report.admitted_report_path is not None
            else None
        )
        admitted_mutation = not inputs.dry_run and report.phase in {
            "fresh-first-executed",
            "fresh-first-partial",
            "iterate-regeneration-failed",
        }
        journal_error = (
            _locked_promotion_journal_error(inputs.recipient)
            if admitted_mutation
            else _promotion_journal_error(inputs.recipient)
        )
        if journal_error is not None:
            detail = (
                "Refusing to write the report while the promotion journal cannot "
                f"be verified: {journal_error}"
            )
            _append_check(
                report, name="write-report-file", status="failed", detail=detail
            )
            _append_blocker(report, detail)
            report.status = "blocked"
            report.pending_manual_actions = _build_pending_manual_actions(report)
        else:
            try:
                written_path = write_report_file(
                    report,
                    (
                        admitted_destination
                        if admitted_destination is not None
                        else inputs.report_path
                    ),
                    reserved_paths=reserved_files,
                    reserved_directories=(*reserved_dirs, inputs.recipient),
                    expected_destination=admitted_destination,
                )
            except (OSError, ValueError) as exc:
                detail = f"Failed to write report to {inputs.report_path}: {exc}"
                _append_check(
                    report, name="write-report-file", status="failed", detail=detail
                )
                _append_blocker(report, detail)
                report.status = "blocked"
                report.pending_manual_actions = _build_pending_manual_actions(report)
            else:
                _append_completed_step(
                    report,
                    step="write-report-file",
                    detail=f"Wrote JSON report to {written_path}",
                )

    _append_completed_step(
        report,
        step="emit-stdout-report",
        detail="Rendered the readable summary and structured JSON report to stdout.",
    )

    output_stream.write(render_report_summary(report))
    output_stream.write("\n\n")
    output_stream.write(render_report_json(report))
    output_stream.write("\n")

    return 1 if report.status == "blocked" else 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the website migration maintainer workflow as a script entrypoint."""
    return run_website_migration_cli(argv)
