"""Partial page-copy completion for website migration."""

import shutil
import subprocess
from pathlib import Path

from .model import WebsiteMigrationReport, _record_changed_file


def _is_truncated_page_copy(donor_file: Path, recipient_file: Path) -> bool:
    """Return whether the recipient copy is a strict prefix of the donor file."""
    donor_bytes = donor_file.read_bytes()
    recipient_bytes = recipient_file.read_bytes()
    return len(recipient_bytes) < len(donor_bytes) and donor_bytes.startswith(
        recipient_bytes
    )


def _is_proven_intact_page_copy(recipient_root: Path, recipient_file: Path) -> bool:
    """Return whether git proves the recipient page is a committed clean file.

    A tracked, unmodified page predates any interrupted copy, so a strict
    byte prefix of the donor file is its complete content, not a partial
    copy. Untracked or modified pages carry no such proof.
    """
    try:
        relative = recipient_file.relative_to(recipient_root).as_posix()
    except ValueError:
        return False
    git_prefix = ["git", "-C", str(recipient_root)]  # noqa: S607 - PATH-resolved executable by design
    try:
        tracked = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [*git_prefix, "ls-files", "--error-unmatch", "--", relative],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if tracked.returncode != 0:
            return False
        status = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [*git_prefix, "status", "--porcelain", "--", relative],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return False
    return status.returncode == 0 and not status.stdout.strip()


def _complete_partial_page_directory(
    report: WebsiteMigrationReport,
    source_path: Path,
    destination_path: Path,
    recipient_pages_dir: Path,
    incomplete_pages: list[str],
    recipient_root: Path,
) -> bool:
    """Copy missing files of a partially copied page directory.

    Present files are never overwritten; strict-prefix files are named
    for the caller's refusal instead.
    """
    copied_missing = False
    for donor_file in sorted(source_path.rglob("*")):
        if not donor_file.is_file():
            continue
        target_file = destination_path / donor_file.relative_to(source_path)
        if target_file.exists():
            if _is_truncated_page_copy(
                donor_file, target_file
            ) and not _is_proven_intact_page_copy(recipient_root, target_file):
                incomplete_pages.append(
                    target_file.relative_to(recipient_pages_dir).as_posix()
                )
            continue
        target_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(donor_file, target_file)
        copied_missing = True
    if copied_missing:
        _record_changed_file(report, destination_path)
    return copied_missing
