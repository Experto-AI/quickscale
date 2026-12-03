#!/usr/bin/env python3
"""
Wait for the E2E Poetry lock before removing the run temp directory.

A guarded Poetry command started by an interrupted worker can outlive its
lane.  The runner calls this helper before deleting the run's temporary
directory.  It takes the lock (waiting within the runner's configured budgets)
and removes the directory while still holding exclusive ownership.  Expiry
returns 1 so the caller defers removal; queued Poetry processes see the removed
run directory after acquiring the old lock and refuse to start.
"""

from __future__ import annotations

import fcntl
import os
import shutil
import sys
import time
from pathlib import Path

DEFAULT_QUEUE_SECONDS = 4800
DEFAULT_LOCK_SECONDS = 300
DEFAULT_INSTALL_SECONDS = 600
DEFAULT_MARGIN_SECONDS = 60


def _seconds(value: str | None, default: int) -> int:
    """Return a non-negative integer override or the default."""
    try:
        parsed = int(value) if value else default
    except ValueError:
        return default
    return max(parsed, 0)


def main(argv: list[str]) -> int:
    """Remove the run directory while holding the run's Poetry lock."""
    if len(argv) < 2:
        return 1
    lock_path = argv[0]
    run_directory = argv[1]
    if not os.path.isdir(run_directory):
        return 0
    try:
        descriptor = os.open(lock_path, os.O_RDWR)
    except OSError:
        shutil.rmtree(run_directory, ignore_errors=True)
        return 0
    queue = _seconds(argv[2] if len(argv) > 2 else None, DEFAULT_QUEUE_SECONDS)
    lock = _seconds(argv[3] if len(argv) > 3 else None, DEFAULT_LOCK_SECONDS)
    install = _seconds(argv[4] if len(argv) > 4 else None, DEFAULT_INSTALL_SECONDS)
    margin = _seconds(argv[5] if len(argv) > 5 else None, DEFAULT_MARGIN_SECONDS)
    deadline = time.monotonic() + queue + max(lock, install) + margin
    acquired = False
    while True:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
            break
        except BlockingIOError:
            if time.monotonic() >= deadline:
                break
            time.sleep(0.05)
    if not acquired:
        os.close(descriptor)
        return 1
    # Mark the teardown outside the removed directory: a wrapper that opens a
    # replacement lock during the window between the unlink and the directory
    # removal sees the marker and refuses admission.  Keep the marker when
    # removal is incomplete so admission stays closed.
    marker = Path(str(run_directory) + ".closed")
    try:
        marker.write_text("", encoding="utf-8")
        try:
            shutil.rmtree(run_directory)
        except OSError as exc:
            sys.stderr.write(f"cleanup incomplete for {run_directory}: {exc}\n")
            return 1
        marker.unlink(missing_ok=True)
    finally:
        os.close(descriptor)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
