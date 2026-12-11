"""Human-readable website migration report rendering."""

from __future__ import annotations

import json
import os
import tempfile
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
    expected_destination: Path | None = None,
) -> Path:
    """Write a JSON report to disk, refusing a reserved promotion path.

    A destination at or beneath a reserved journal, marker or lock file, or
    inside a reserved promotion directory (including an absent recipient), is
    refused before any parent directory is created. ``expected_destination``
    binds publication to the destination admitted before any mutation: if an
    intermediate path now resolves somewhere else, the write is refused rather
    than delivered to a different place. The comparison uses the filesystem
    identity when both paths exist, so a hard link or a late alias cannot
    truncate a promotion journal or lock.
    """
    reserved = tuple(reserved_paths)
    resolved_path = _resolve_report_destination(report_path)
    _reject_report_destination_guards(
        report_path,
        resolved_path,
        reserved,
        reserved_directories,
        expected_destination,
    )
    resolved_path.parent.mkdir(parents=True, exist_ok=True)
    previous_written_path = report.written_report_path
    report.written_report_path = str(resolved_path)
    try:
        payload = (render_report_json(report) + "\n").encode("utf-8")
        _publish_report_atomically(resolved_path, payload, reserved)
    except BaseException:
        report.written_report_path = previous_written_path
        raise
    return resolved_path


def _reserved_report_identities(
    reserved: tuple[Path, ...],
) -> dict[tuple[int, int], Path]:
    """Map the existing reserved paths to their filesystem identities."""
    identities: dict[tuple[int, int], Path] = {}
    for candidate in reserved:
        try:
            info = os.stat(candidate)
        except FileNotFoundError, NotADirectoryError:
            continue
        except OSError as exc:
            raise ValueError(
                f"Could not verify the report path against {candidate}: {exc}"
            ) from exc
        identities[(info.st_dev, info.st_ino)] = candidate
    return identities


def _reject_report_destination_guards(
    report_path: Path,
    resolved_path: Path,
    reserved: tuple[Path, ...],
    reserved_directories: Iterable[Path],
    expected_destination: Path | None,
) -> None:
    """Refuse a changed, reserved or unusable report destination before writing."""
    if expected_destination is not None and resolved_path != expected_destination:
        raise ValueError(
            "Refusing to publish the report to a destination that changed after "
            f"admission: admitted {expected_destination}, now {resolved_path}"
        )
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
    reserved_identities = _reserved_report_identities(reserved)
    if not resolved_path.exists():
        return
    if not resolved_path.is_file():
        raise ValueError(
            f"Refusing to replace a non-regular report destination: {resolved_path}"
        )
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


def _reject_late_reserved_aliases(
    temporary_identity: tuple[int, int],
    resolved_path: Path,
    reserved: tuple[Path, ...],
) -> None:
    """Refuse a temporary or destination that became a reserved alias."""
    for candidate in reserved:
        try:
            current = os.stat(candidate)
        except FileNotFoundError, NotADirectoryError:
            continue
        except OSError as exc:
            raise ValueError(
                f"Could not verify the report path against {candidate}: {exc}"
            ) from exc
        if (current.st_dev, current.st_ino) == temporary_identity:
            raise ValueError(
                f"Refusing to write a report over the reserved path {candidate}"
            )
        if resolved_path.exists():
            destination_info = resolved_path.stat()
            if (current.st_dev, current.st_ino) == (
                destination_info.st_dev,
                destination_info.st_ino,
            ):
                raise ValueError(
                    f"Refusing to write a report over the reserved path {candidate}"
                )
    if resolved_path.exists() and resolved_path.stat().st_nlink > 1:
        raise ValueError(
            "Refusing to write a report over a hard-linked destination: "
            f"{resolved_path}"
        )


def _publish_report_atomically(
    resolved_path: Path, payload: bytes, reserved: tuple[Path, ...]
) -> None:
    """Write a complete temporary report, then replace the destination once."""
    temporary_path: Path | None = None
    try:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".qs-report-",
            suffix=".tmp",
            dir=resolved_path.parent,
        )
        temporary_path = Path(temporary_name)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        temporary_info = temporary_path.stat()
        _reject_late_reserved_aliases(
            (temporary_info.st_dev, temporary_info.st_ino),
            resolved_path,
            reserved,
        )
        os.replace(temporary_path, resolved_path)
        temporary_path = None
    except OSError as exc:
        raise ValueError(
            f"Could not write the report path {resolved_path}: {exc}"
        ) from exc
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except OSError:
                pass
