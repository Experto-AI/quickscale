"""Reserved promotion paths and report-destination admission for iterate mode.

Iterate promotion owns a staging directory, a retained directory, a journal, a
lock and two ownership-marker names for every spelling of the recipient. A
report destination may not name any of those files or live beneath one before
its parents are created, and no promotion path may sit inside the read-only
donor.
"""

from .model import WebsiteMigrationInput
from .promotion_filesystem import _PUBLISHED_MARKER, _RETAINED_MARKER
from .recipient_promotion import (
    _iterate_promotion_journal,
    _iterate_promotion_lock,
    _iterate_retained_dir,
    _iterate_stage_dir,
)
from ..report_rendering import _reserved_prefix_match, _reserved_report_path
from pathlib import Path


def _reserved_promotion_paths(
    recipient: Path,
) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
    """Return the reserved promotion files and directories for every spelling."""
    files: list[Path] = []
    directories: list[Path] = []
    for candidate in (recipient, recipient.resolve()):
        directories.extend(
            [_iterate_stage_dir(candidate), _iterate_retained_dir(candidate)]
        )
        files.extend(
            [
                _iterate_promotion_journal(candidate),
                _iterate_promotion_lock(candidate),
                candidate / _PUBLISHED_MARKER,
                _iterate_retained_dir(candidate) / _RETAINED_MARKER,
                candidate / _RETAINED_MARKER,
            ]
        )
    return tuple(dict.fromkeys(files)), tuple(dict.fromkeys(directories))


def _validate_report_path(inputs: WebsiteMigrationInput) -> None:
    """Reserve the promotion paths and reject a lock inside the donor."""
    reserved_files, reserved_dirs = _reserved_promotion_paths(inputs.recipient)
    if not inputs.dry_run:
        donor = inputs.donor.resolve()
        for reserved in (*reserved_files, *reserved_dirs):
            if reserved.resolve().is_relative_to(donor):
                raise ValueError(
                    "The promotion paths must be outside the DONOR: "
                    f"{reserved} is inside {donor}"
                )
    if inputs.report_path is None:
        return
    resolved = inputs.report_path.resolve()
    reserved_match = _reserved_report_path(inputs.report_path, reserved_files)
    if reserved_match is not None:
        raise ValueError(
            "REPORT_PATH must not name a reserved promotion path or a path beneath "
            f"one: {inputs.report_path}"
        )
    admission_dirs = list(reserved_dirs)
    pending_recovery = (
        not inputs.recipient.exists()
        and _iterate_promotion_journal(inputs.recipient).is_file()
    )
    if not pending_recovery:
        admission_dirs.append(inputs.recipient)
    if any(
        resolved == directory.resolve()
        or resolved.is_relative_to(directory.resolve())
        or _reserved_prefix_match(resolved, directory.resolve())
        for directory in admission_dirs
    ):
        raise ValueError(
            f"REPORT_PATH must not name a promotion directory: {inputs.report_path}"
        )
    for reserved in reserved_files:
        reserved_path = reserved.resolve()
        if not (resolved.exists() and reserved_path.exists()):
            continue
        try:
            if resolved.samefile(reserved_path):
                raise ValueError(
                    "REPORT_PATH must not refer to the same file as a reserved "
                    f"promotion path: {inputs.report_path}"
                )
        except OSError as exc:
            raise ValueError(
                f"Could not verify the report path against {reserved_path}: {exc}"
            ) from exc
