"""Reserved promotion paths and report-destination admission for iterate mode.

Iterate promotion owns a staging directory, a retained directory, a journal, a
lock and the ownership-marker names for every spelling of the recipient. A
report destination may not name any of those files, the recipient itself, or
live beneath one before its parents are created, and no promotion path may sit
inside the read-only donor.
"""

from .model import WebsiteMigrationInput
from .promotion_filesystem import (
    _PUBLISHED_MARKER,
    _RETAINED_MARKER,
    _STAGE_MARKER,
)
from .promotion_journal import _read_promotion_journal
from .recipient_promotion import (
    _iterate_promotion_journal,
    _iterate_promotion_lock,
    _iterate_retained_dir,
    _iterate_stage_dir,
)
from ..report_rendering import _reserved_prefix_match, _reserved_report_path
import os
import stat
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
                _iterate_stage_dir(candidate) / "run" / _STAGE_MARKER,
            ]
        )
        journal_path = _iterate_promotion_journal(candidate)
        if journal_path.is_file():
            try:
                journal = _read_promotion_journal(
                    journal_path,
                    recipient=candidate,
                    retained_dir=_iterate_retained_dir(candidate),
                    stage_dir=_iterate_stage_dir(candidate),
                )
            except ValueError:
                pass
            else:
                files.append(
                    _iterate_stage_dir(candidate)
                    / f".run-{journal.token}"
                    / _STAGE_MARKER
                )
    return tuple(dict.fromkeys(files)), tuple(dict.fromkeys(directories))


def _symlink_targets(path: Path) -> list[Path]:
    """Return resolved prefixes of every symlink target reached along the path."""
    targets: list[Path] = []
    pending = [Path(os.path.abspath(path))]
    seen: set[tuple[int, int]] = set()
    for _ in range(128):
        if not pending:
            break
        current = pending.pop()
        parts = current.parts
        prefix = Path(current.anchor)
        for index, part in enumerate(parts[1:], start=1):
            prefix = prefix / part
            try:
                info = os.lstat(prefix)
            except OSError:
                continue
            if not stat.S_ISLNK(info.st_mode):
                continue
            identity = (info.st_dev, info.st_ino)
            if identity in seen:
                break
            seen.add(identity)
            target = os.readlink(prefix)
            target_path = Path(prefix.parent.resolve()) / target
            for candidate in (target_path, *target_path.parents):
                targets.append(Path(os.path.realpath(candidate)))
            pending.append(target_path.joinpath(*parts[index + 1 :]))
            break
    return targets


def _reject_donor_containment(
    reserved_files: tuple[Path, ...],
    reserved_dirs: tuple[Path, ...],
    donor: Path,
) -> None:
    """Refuse a promotion path that resolves inside the read-only donor."""
    for reserved in (*reserved_files, *reserved_dirs):
        if reserved.resolve().is_relative_to(donor):
            raise ValueError(
                "The promotion paths must be outside the DONOR: "
                f"{reserved} is inside {donor}"
            )


def _admission_match(candidate: Path, admission_dirs: list[Path]) -> bool:
    """Return whether a candidate names or lives beneath an admission directory."""
    for directory in admission_dirs:
        directory_path = directory.resolve()
        if (
            candidate == directory_path
            or candidate.is_relative_to(directory_path)
            or _reserved_prefix_match(candidate, directory_path)
        ):
            return True
    return False


def _reject_admission_path(report_path: Path, admission_dirs: list[Path]) -> None:
    """Refuse a destination that traverses any reserved promotion directory."""
    lexical = Path(os.path.abspath(report_path))
    for candidate in (lexical, report_path.resolve()):
        for ancestor in (candidate, *candidate.parents):
            if _admission_match(ancestor.resolve(), admission_dirs):
                raise ValueError(
                    f"REPORT_PATH must not name a promotion directory: {report_path}"
                )
    for target in _symlink_targets(lexical):
        if _admission_match(target, admission_dirs):
            raise ValueError(
                f"REPORT_PATH must not name a promotion directory: {report_path}"
            )


def _validate_report_path(inputs: WebsiteMigrationInput) -> None:
    """Reserve the promotion paths and reject a lock inside the donor.

    The recipient itself is reserved at admission as well as at publication:
    a report written there could occupy the path a promotion publishes into,
    and publication refuses it after the mutation. The lexical spelling and
    every traversed symlink target are checked too, so a destination routed
    through a link inside the recipient is refused before promotion can
    replace the old tree and remove the link. Refusing both places keeps
    admission from accepting a destination the run cannot deliver, including
    during a journal-backed recovery.
    """
    reserved_files, reserved_dirs = _reserved_promotion_paths(inputs.recipient)
    if not inputs.dry_run:
        _reject_donor_containment(reserved_files, reserved_dirs, inputs.donor.resolve())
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
    admission_dirs.append(inputs.recipient)
    _reject_admission_path(inputs.report_path, admission_dirs)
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
