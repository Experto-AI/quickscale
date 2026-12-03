#!/usr/bin/env python3
"""
Guard generated-project Poetry lock/install calls for every E2E lane.

``scripts/test_e2e.sh`` puts this wrapper on ``PATH`` as ``poetry`` for both
lanes and for the subprocesses they spawn, including the installed-wheel CLI.
For ``poetry lock`` and ``poetry install`` it takes the run-scoped lock, gives
the call a run/lane/worker Poetry cache, enforces the reviewed deadline and
reports both captured streams.  Every other Poetry command passes straight
through to the real executable.

The wrapper holds the lock descriptor while Poetry runs.  The Poetry child
inherits the descriptor and is killed if the wrapper dies (Linux parent-death
signal), so an interrupted wrapper cannot leave an unbounded Poetry process
holding the lock.
"""

from __future__ import annotations

import fcntl
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

LOCK_TIMEOUT_SECONDS = 300
INSTALL_TIMEOUT_SECONDS = 600
QUEUE_TIMEOUT_SECONDS = 8 * 600
TIMEOUT_EXIT_CODE = 124

_SCOPE_RE = re.compile(r"[^a-z0-9_-]+")


def _real_poetry() -> str:
    """Return the real Poetry executable the runner resolved."""
    return os.environ.get("_QS_E2E_REAL_POETRY") or "poetry"


def _cache_directory() -> Path:
    """Return the run/lane/worker Poetry cache directory."""

    def segment(value: str) -> str:
        normalized = _SCOPE_RE.sub("_", value.lower()).strip("_")
        return normalized or "local"

    base = Path(os.environ.get("_QS_E2E_POETRY_CACHE_BASE") or tempfile.gettempdir())
    run_scope = segment(os.environ.get("_QS_E2E_RUN_SCOPE", "local"))
    lane = segment(os.environ.get("_QS_E2E_LANE", "local"))
    worker = segment(os.environ.get("PYTEST_XDIST_WORKER", "main"))
    return base / f"qs-poetry-cache-{run_scope}-{lane}-{worker}"


def _queue_timeout() -> int:
    """Return the bounded admission deadline for the run lock."""
    return int(os.environ.get("_QS_E2E_POETRY_QUEUE_TIMEOUT", QUEUE_TIMEOUT_SECONDS))


def _teardown_marker() -> Path | None:
    """Return the marker the cleanup helper writes before removing the run."""
    cache_base = os.environ.get("_QS_E2E_POETRY_CACHE_BASE")
    if not cache_base:
        return None
    return Path(str(Path(cache_base).parent) + ".closed")


def _run_directory_alive() -> bool:
    """Return whether the runner's run directory is still accepting work."""
    cache_base = os.environ.get("_QS_E2E_POETRY_CACHE_BASE")
    if not cache_base:
        return True
    marker = _teardown_marker()
    if marker is not None and marker.exists():
        return False
    return Path(cache_base).parent.exists()


def _acquire_lock(lock_fd: int) -> bool:
    """Take the run lock within its admission deadline."""
    timeout = _queue_timeout()
    deadline = time.monotonic() + timeout
    while True:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.05)


def _timeout_for(subcommand: str) -> int:
    """Return the reviewed deadline for one generated-project command."""
    if subcommand == "lock":
        return int(os.environ.get("_QS_E2E_POETRY_LOCK_TIMEOUT", LOCK_TIMEOUT_SECONDS))
    return int(os.environ.get("_QS_E2E_POETRY_INSTALL_TIMEOUT", INSTALL_TIMEOUT_SECONDS))


def _set_parent_death_signal() -> None:
    """Kill the Poetry child if this wrapper dies (Linux only)."""
    if not sys.platform.startswith("linux"):
        return
    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(1, 9, 0, 0, 0) != 0:  # PR_SET_PDEATHSIG, SIGKILL
        raise OSError(ctypes.get_errno(), "prctl(PR_SET_PDEATHSIG) failed")
    if os.getppid() == 1:
        os._exit(1)


def _text(stream: str | bytes | None) -> str:
    """Return captured subprocess output as text, tolerating either mode."""
    if stream is None:
        return ""
    if isinstance(stream, bytes):
        return stream.decode(errors="replace")
    return stream


def main(argv: list[str]) -> int:
    """Run one guarded Poetry command, or hand any other command through."""
    real_poetry = _real_poetry()
    if not argv or argv[0] not in ("lock", "install"):
        os.execv(real_poetry, [real_poetry, *argv])

    lock_path = os.environ.get("_QS_E2E_POETRY_LOCK")
    if not lock_path:
        os.execv(real_poetry, [real_poetry, *argv])

    if not _run_directory_alive():
        sys.stderr.write(f"poetry {argv[0]} did not start: the E2E run is not active\n")
        sys.stderr.flush()
        return TIMEOUT_EXIT_CODE
    cache_dir = _cache_directory()
    try:
        # Create the run-local cache without recreating the runner's run
        # directory: a wrapper that reaches here after teardown must refuse
        # instead of starting a new run-local cache and lock file.
        cache_base = cache_dir.parent
        if not cache_base.parent.exists():
            raise FileNotFoundError(cache_base.parent)
        cache_base.mkdir(exist_ok=True)
        cache_dir.mkdir(exist_ok=True)
    except OSError:
        sys.stderr.write(f"poetry {argv[0]} did not start: the E2E run is not active\n")
        sys.stderr.flush()
        return TIMEOUT_EXIT_CODE
    environment = os.environ.copy()
    environment["POETRY_CACHE_DIR"] = str(cache_dir)
    timeout = _timeout_for(argv[0])

    try:
        handle = open(lock_path, "a+", encoding="utf-8")
    except OSError:
        sys.stderr.write(f"poetry {argv[0]} did not start: the E2E run is being torn down\n")
        sys.stderr.flush()
        return TIMEOUT_EXIT_CODE
    with handle:
        lock_fd = handle.fileno()
        if not _acquire_lock(lock_fd):
            sys.stderr.write(
                f"poetry {argv[0]} did not start: timed out after "
                f"{_queue_timeout()} s waiting for the E2E Poetry lock; "
                "another generated-project Poetry command still holds it\n"
            )
            sys.stderr.flush()
            return TIMEOUT_EXIT_CODE
        if not _run_directory_alive() or not os.path.exists(lock_path):
            sys.stderr.write(
                f"poetry {argv[0]} did not start: the E2E run was torn down "
                "while the command was queued\n"
            )
            sys.stderr.flush()
            return TIMEOUT_EXIT_CODE
        # Closing this descriptor releases only this reference; the Poetry
        # child keeps the inherited descriptor and the lock until it exits.
        try:
            result = subprocess.run(
                [real_poetry, *argv],
                capture_output=True,
                text=True,
                timeout=timeout,
                env=environment,
                pass_fds=(lock_fd,),
                preexec_fn=_set_parent_death_signal,
            )
        except subprocess.TimeoutExpired as exc:
            sys.stdout.write(_text(exc.stdout))
            sys.stdout.flush()
            captured = _text(exc.stderr)
            note = f"poetry {argv[0]} timed out after {timeout} s"
            sys.stderr.write(f"{note}\n{captured}" if captured else note)
            sys.stderr.flush()
            return TIMEOUT_EXIT_CODE
        except Exception as exc:
            sys.stderr.write(f"poetry {argv[0]} guard failed: {exc}\n")
            return 1
        sys.stdout.write(result.stdout or "")
        sys.stdout.flush()
        sys.stderr.write(result.stderr or "")
        sys.stderr.flush()
        return result.returncode


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
