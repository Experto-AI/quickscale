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


def _resolve_report_destination(report_path: Path) -> Path:
    """Resolve a report destination without creating it."""
    if report_path.is_absolute():
        return report_path.resolve()
    return (Path.cwd() / report_path).resolve()


def _reserved_prefix_match(path: Path, reserved: Path) -> bool:
    """Compare path components case-insensitively for alias-prone filesystems."""
    path_parts = [part.casefold() for part in path.parts]
    reserved_parts = [part.casefold() for part in reserved.parts]
    return (
        len(path_parts) >= len(reserved_parts)
        and path_parts[: len(reserved_parts)] == reserved_parts
    )


def _reserved_report_path(
    report_path: Path, reserved_paths: Iterable[Path]
) -> Path | None:
    """Return the reserved path the destination names or lives beneath, if any."""
    resolved_path = _resolve_report_destination(report_path)
    for reserved in reserved_paths:
        reserved_path = reserved.resolve()
        if (
            resolved_path == reserved_path
            or resolved_path.is_relative_to(reserved_path)
            or _reserved_prefix_match(resolved_path, reserved_path)
        ):
            return reserved_path
    return None


def write_report_file(
    report: WebsiteMigrationReport,
    report_path: Path,
    *,
    reserved_paths: Iterable[Path] = (),
    reserved_directories: Iterable[Path] = (),
) -> Path:
    """Write a JSON report to disk, refusing a reserved promotion path.

    A destination at or beneath a reserved journal, marker or lock file, or
    inside a reserved promotion directory (including an absent recipient), is
    refused before any parent directory is created. The comparison uses the
    filesystem identity when both paths exist, so a hard link or a late alias
    cannot truncate a promotion journal or lock.
    """
    reserved = tuple(reserved_paths)
    resolved_path = _resolve_report_destination(report_path)
    reserved_match = _reserved_report_path(report_path, reserved)
    if reserved_match is not None:
        raise ValueError(
            f"Refusing to write a report over the reserved path {reserved_match}"
        )
    for directory in reserved_directories:
        directory_path = directory.resolve()
        if (
            resolved_path == directory_path
            or resolved_path.is_relative_to(directory_path)
            or _reserved_prefix_match(resolved_path, directory_path)
        ):
            raise ValueError(
                f"Refusing to write a report into the reserved directory "
                f"{directory_path}"
            )
    reserved_identities: dict[tuple[int, int], Path] = {}
    for candidate in reserved:
        try:
            info = os.stat(candidate)
        except FileNotFoundError, NotADirectoryError:
            continue
        except OSError as exc:
            raise ValueError(
                f"Could not verify the report path against {candidate}: {exc}"
            ) from exc
        reserved_identities[(info.st_dev, info.st_ino)] = candidate
    if resolved_path.exists():
        try:
            report_info = os.stat(resolved_path)
        except OSError as exc:
            raise ValueError(
                f"Could not verify the report path {resolved_path}: {exc}"
            ) from exc
        occupied = reserved_identities.get((report_info.st_dev, report_info.st_ino))
        if occupied is not None:
            raise ValueError(
                f"Refusing to write a report over the reserved path {occupied}"
            )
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
        occupied = reserved_identities.get((info.st_dev, info.st_ino))
        if occupied is not None:
            raise ValueError(
                f"Refusing to write a report over the reserved path {occupied}"
            )
        for candidate in reserved:
            try:
                current = os.stat(candidate)
            except FileNotFoundError, NotADirectoryError:
                continue
            except OSError as exc:
                raise ValueError(
                    f"Could not verify the report path against {candidate}: {exc}"
                ) from exc
            if (current.st_dev, current.st_ino) == (info.st_dev, info.st_ino):
                raise ValueError(
                    f"Refusing to write a report over the reserved path {candidate}"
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
