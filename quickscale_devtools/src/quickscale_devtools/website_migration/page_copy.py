"""Page and router copy helpers for website migration."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .model import WebsiteMigrationReport, _record_changed_file


def _copy_router_app_staged(donor_app: Path, recipient_app: Path) -> None:
    """Stage the donor App.tsx beside the recipient, then replace its entry.

    Staging first means the donor bytes exist under a new inode before
    the recipient path is touched, so a donor App.tsx symlinked to the
    recipient file never loses its only copy to an unlink that runs
    before the copy reads it. A destination resolving to a directory
    refuses before staging, so no interruption can delete the bytes it
    holds before the staged file is installed.
    """
    if recipient_app.is_dir():
        raise ValueError(
            f"recipient router path {recipient_app} is a directory; "
            "preserve its contents byte-for-byte outside both trees and stop — "
            "a donor App.tsx may point inside it, so changing this path could "
            "destroy the only copy or leave that donor App.tsx dangling; "
            "reconcile the preserved contents manually, then rerun the "
            "website migration"
        )
    recipient_app.parent.mkdir(parents=True, exist_ok=True)
    staged_fd, staged_name = tempfile.mkstemp(
        dir=recipient_app.parent,
        prefix=f".{recipient_app.name}.",
        suffix=".tmp",
    )
    os.close(staged_fd)
    staged_path = Path(staged_name)
    try:
        shutil.copy2(donor_app, staged_path)
        os.replace(staged_path, recipient_app)
    except BaseException:
        staged_path.unlink(missing_ok=True)
        raise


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
