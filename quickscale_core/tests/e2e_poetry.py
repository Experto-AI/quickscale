"""Bounded generated-project Poetry commands for the core E2E suite.

The core E2E suite runs generated-project ``poetry lock`` and ``poetry install``
in several xdist workers while the CLI lane runs concurrently.  The runner
disables the keyring and bounds registry requests for every lane
(``scripts/test_e2e.sh``), and ``conftest.py`` gives each checkout, lane and
worker its own persistent, flock-guarded Poetry cache.  These helpers add one
deadline per command, sized for a loaded concurrent lane rather than a hung
one, and keep both output streams on a deadline so a failure shows how far the
command got.
"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping
from pathlib import Path

POETRY_LOCK_TIMEOUT_SECONDS = 300
POETRY_INSTALL_TIMEOUT_SECONDS = 600
POETRY_TIMEOUT_EXIT_CODE = 124


def _stream_text(stream: str | bytes | None) -> str:
    """Return captured subprocess output as text, tolerating either mode."""
    if stream is None:
        return ""
    if isinstance(stream, bytes):
        return stream.decode(errors="replace")
    return stream


def run_poetry(
    project_path: Path,
    *args: str,
    env: Mapping[str, str] | None = None,
    timeout: int,
) -> subprocess.CompletedProcess[str]:
    """Run one Poetry command in a generated project within ``timeout`` seconds.

    A deadline returns exit ``POETRY_TIMEOUT_EXIT_CODE`` with the output
    captured so far and a note naming the deadline, instead of raising.
    """
    command = ["poetry", *args]
    try:
        return subprocess.run(
            command,
            cwd=project_path,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=dict(env) if env is not None else None,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as exc:
        captured = _stream_text(exc.stderr)
        note = f"poetry {args[0]} timed out after {timeout} s"
        return subprocess.CompletedProcess(
            command,
            POETRY_TIMEOUT_EXIT_CODE,
            stdout=_stream_text(exc.stdout),
            stderr=f"{note}\n{captured}" if captured else note,
        )


def run_poetry_lock(
    project_path: Path,
    *,
    env: Mapping[str, str] | None = None,
    timeout: int = POETRY_LOCK_TIMEOUT_SECONDS,
) -> subprocess.CompletedProcess[str]:
    """Return the result of a bounded ``poetry lock``."""
    return run_poetry(project_path, "lock", env=env, timeout=timeout)


def run_poetry_install(
    project_path: Path,
    *,
    env: Mapping[str, str] | None = None,
    timeout: int = POETRY_INSTALL_TIMEOUT_SECONDS,
) -> subprocess.CompletedProcess[str]:
    """Return the result of a bounded non-interactive ``poetry install``."""
    return run_poetry(
        project_path,
        "install",
        "--no-interaction",
        env=env,
        timeout=timeout,
    )
