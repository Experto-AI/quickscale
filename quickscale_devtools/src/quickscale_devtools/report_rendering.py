"""Human-readable website migration report rendering."""

from __future__ import annotations

import errno
import json
import os
from collections.abc import Iterable
from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .website_migration import (
        WebsiteMigrationReport,
        DiffSummary,
        PendingManualAction,
        VerificationCommandResult,
    )


def _json_ready(value: object) -> object:
    """Convert nested dataclasses and paths into JSON-ready primitives."""
    if isinstance(value, Path):
        return str(value)
    if is_dataclass(value):
        return {
            field.name: _json_ready(getattr(value, field.name))
            for field in fields(value)
        }
    if isinstance(value, dict):
        return {str(key): _json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item) for item in value]
    return value


def _render_diff_summary(diff: DiffSummary | None) -> str:
    """Render one ordered donor/recipient diff summary."""
    if diff is None:
        return "unavailable"
    return (
        f"donor-only={diff.donor_only or ['(none)']}, "
        f"recipient-only={diff.recipient_only or ['(none)']}"
    )


def _verification_counts(
    results: list[VerificationCommandResult],
) -> tuple[int, int]:
    """Count passed and failed verification results."""
    return (
        sum(result.status == "passed" for result in results),
        sum(result.status == "failed" for result in results),
    )


def _append_report_detail_lines(
    lines: list[str],
    *,
    blockers: list[str],
    verification_results: list[VerificationCommandResult],
    pending_actions: list[PendingManualAction],
    changed_files: list[str],
) -> None:
    """Append the detail sections in their established output order."""
    if blockers:
        lines.extend(f"Blocker: {blocker}" for blocker in blockers)

    for result in verification_results:
        if result.status == "failed":
            lines.append(
                f"Verification failure: {result.command} (cwd={result.cwd}, return_code={result.return_code})"
            )

    if pending_actions:
        for action in pending_actions:
            lines.append(f"Pending: {action.action} — {action.detail}")

    if changed_files:
        lines.append(
            f"Mutation summary: Updated {len(changed_files)} recipient paths during this run."
        )
    else:
        lines.append(
            "Mutation summary: No donor or recipient project files were modified."
        )


def render_report_summary(report: WebsiteMigrationReport) -> str:
    """Render the stable readable summary for stdout."""
    verification_passed, verification_failed = _verification_counts(
        report.verification_results
    )

    lines = [
        "Website migration summary",
        f"Mode: {report.mode}",
        f"Status: {report.status}",
        f"Phase: {report.phase}",
        f"Dry run: {'yes' if report.dry_run else 'no'}",
        f"Donor: {report.donor_path}",
        f"Recipient: {report.recipient_path}",
        f"Identity reconciliation: {'required' if report.identity_reconciliation_required else 'not required'}",
        (
            "Runtime provenance: unavailable"
            if report.runtime_provenance is None
            else (
                "Runtime provenance: "
                f"settings/production.py={report.runtime_provenance.settings_production}, "
                f"start.sh={report.runtime_provenance.start_sh}, "
                f"Dockerfile={report.runtime_provenance.dockerfile}"
            )
        ),
        f"Module diff: {_render_diff_summary(report.module_diff)}",
        f"Path dependency diff: {_render_diff_summary(report.path_dependency_diff)}",
        (
            "Frontend dependency merge: unavailable"
            if report.frontend_dependency_merge is None
            else (
                "Frontend dependency merge: "
                f"donor-only={report.frontend_dependency_merge.donor_only or ['(none)']}, "
                f"version conflicts={report.frontend_dependency_merge.conflicts or ['(none)']}"
            )
        ),
        f"Planned actions: {len(report.planned_actions)}",
        f"Changed files: {len(report.changed_files)}",
        f"Verification results: {verification_passed} passed, {verification_failed} failed",
        f"Pending manual actions: {len(report.pending_manual_actions)}",
        f"Blockers: {len(report.blockers)}",
    ]

    if report.donor_file_classification is not None:
        classification = report.donor_file_classification
        lines.append(
            "Donor file classification: "
            f"{len(classification.generated_untouched)} generated-untouched, "
            f"{len(classification.generated_customized)} generated-customized, "
            f"{len(classification.project_owned)} project-owned, "
            f"{len(classification.module_edited)} module-edited, "
            f"{len(classification.build_artifacts)} build artifacts"
        )

    if report.written_report_path:
        lines.append(f"Report file: {report.written_report_path}")

    _append_report_detail_lines(
        lines,
        blockers=report.blockers,
        verification_results=report.verification_results,
        pending_actions=report.pending_manual_actions,
        changed_files=report.changed_files,
    )
    return "\n".join(lines)


def render_report_json(report: WebsiteMigrationReport) -> str:
    """Render a JSON report for stdout or file output."""
    return json.dumps(_json_ready(report), indent=2)


def write_report_file(
    report: WebsiteMigrationReport,
    report_path: Path,
    *,
    reserved_paths: Iterable[Path] = (),
) -> Path:
    """Write a JSON report to disk, refusing a reserved promotion path.

    The comparison uses the filesystem identity when both paths exist, so a
    hard link or a late alias cannot truncate a promotion journal or lock.
    """
    resolved_path = (
        report_path.resolve()
        if report_path.is_absolute()
        else (Path.cwd() / report_path).resolve()
    )
    for reserved in reserved_paths:
        reserved_path = reserved.resolve()
        if resolved_path == reserved_path:
            raise ValueError(
                f"Refusing to write a report over the reserved path {reserved_path}"
            )
        try:
            if resolved_path.exists() and reserved_path.exists():
                if os.path.samefile(resolved_path, reserved_path):
                    raise ValueError(
                        "Refusing to write a report over the reserved path "
                        f"{reserved_path}"
                    )
        except OSError as exc:
            raise ValueError(
                f"Could not verify the report path against {reserved_path}: {exc}"
            ) from exc
    resolved_path.parent.mkdir(parents=True, exist_ok=True)
    report.written_report_path = str(resolved_path)
    payload = (render_report_json(report) + "\n").encode("utf-8")
    try:
        descriptor = os.open(
            resolved_path,
            os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW,
            0o644,
        )
    except OSError as exc:
        raise ValueError(
            f"Could not open the report path {resolved_path}: {exc}"
        ) from exc
    try:
        info = os.fstat(descriptor)
        for reserved in reserved_paths:
            try:
                reserved_info = os.stat(reserved)
            except FileNotFoundError:
                continue
            if (info.st_dev, info.st_ino) == (
                reserved_info.st_dev,
                reserved_info.st_ino,
            ):
                raise ValueError(
                    f"Refusing to write a report over the reserved path {reserved}"
                )
        os.ftruncate(descriptor, 0)
        offset = 0
        while offset < len(payload):
            written = os.write(descriptor, payload[offset:])
            if written <= 0:
                raise OSError(errno.EIO, "report write made no progress")
            offset += written
    finally:
        os.close(descriptor)
    return resolved_path
