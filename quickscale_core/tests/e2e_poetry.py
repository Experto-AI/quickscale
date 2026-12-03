"""Cross-process serialization for generated-project Poetry operations.

The core E2E suite runs generated-project ``poetry lock`` and ``poetry install``
in several xdist workers while the CLI lane runs concurrently.  Poetry keeps
host-wide state - the keyring backend, its HTTP cache and the shared download
pool - and overlapping commands can corrupt a cache entry or exhaust the
network, surfacing as ``Item does not exist!``, ``Cannot install <package>``
or an install that never finishes.  A single blocking ``flock`` serializes the
commands that share that state.

Each Poetry command runs under a small guard process that inherits the lock
descriptor and owns the command deadline.  flock locks belong to the open file
description, so killing the pytest worker does not release the lock, while the
guard survives the worker, terminates a hung Poetry child at its deadline, and
then releases the lock.  Acquire the lock around one operation at a time; it is
not reentrant within a process.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, cast
from unittest import mock

POETRY_LOCK_TIMEOUT_SECONDS = 300
POETRY_INSTALL_TIMEOUT_SECONDS = 600
POETRY_QUEUE_TIMEOUT_SECONDS = 8 * 600
POETRY_TIMEOUT_EXIT_CODE = 124

# Runs in its own interpreter: reads one JSON payload from stdin, runs the
# Poetry child with the reviewed deadline while holding the inherited lock
# descriptor, and writes one JSON result to stdout.  The deadline and the lock
# therefore outlive the pytest worker that started them.
_GUARD_SCRIPT = r"""
import json
import os
import subprocess
import sys


def text(stream):
    if stream is None:
        return ""
    if isinstance(stream, bytes):
        return stream.decode(errors="replace")
    return stream


def set_parent_death_signal():
    if not sys.platform.startswith("linux"):
        return
    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(1, 9, 0, 0, 0) != 0:  # PR_SET_PDEATHSIG, SIGKILL
        raise OSError(ctypes.get_errno(), "prctl(PR_SET_PDEATHSIG) failed")
    if os.getppid() == 1:
        os._exit(1)


payload = json.loads(sys.stdin.read())
try:
    result = subprocess.run(
        payload["argv"],
        cwd=payload["cwd"],
        env=payload["env"],
        capture_output=True,
        text=True,
        timeout=payload["timeout"],
        pass_fds=(payload["lock_fd"],),
        preexec_fn=set_parent_death_signal,
        stdin=subprocess.DEVNULL,
    )
    status = result.returncode
    stdout = result.stdout
    stderr = result.stderr
except subprocess.TimeoutExpired as exc:
    status = 124
    stdout = text(exc.stdout)
    captured = text(exc.stderr)
    note = (
        f"poetry {payload['subcommand']} timed out after "
        f"{payload['timeout']} s"
    )
    stderr = f"{note}\n{captured}" if captured else note
except Exception as exc:
    status = 1
    stdout = ""
    stderr = f"poetry {payload['subcommand']} guard failed: {exc}"
json.dump({"returncode": status, "stdout": stdout, "stderr": stderr}, sys.stdout)
sys.stdout.flush()
"""


def _stream_text(stream: str | bytes | None) -> str:
    """Return captured subprocess output as text, tolerating either mode."""
    if stream is None:
        return ""
    if isinstance(stream, bytes):
        return stream.decode(errors="replace")
    return stream


def _poetry_subcommand(command: object) -> str | None:
    """Return ``lock``/``install`` for a Poetry invocation, else ``None``."""
    if not isinstance(command, (list, tuple)) or len(command) < 2:
        return None
    if command[0] != "poetry" or command[1] not in ("lock", "install"):
        return None
    return str(command[1])


def poetry_lock_path() -> Path:
    """Return the lock file shared by every Poetry command in this run."""
    configured = os.environ.get("_QS_E2E_POETRY_LOCK")
    if configured:
        return Path(configured)
    # A direct pytest run has no runner-exported path; keep one stable lock per
    # checkout so two ad hoc runs on the same tree still serialize.
    repo_root = Path(__file__).resolve().parents[2]
    repo_key = hashlib.sha256(str(repo_root).encode("utf-8")).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"qs-e2e-poetry-{repo_key}.lock"


class PoetryLockTimeout(RuntimeError):
    """The run-scoped Poetry lock was not admitted within its queue budget."""


def _queue_timeout() -> int:
    """Return the bounded admission deadline for the run lock."""
    return int(
        os.environ.get(
            "_QS_E2E_POETRY_QUEUE_TIMEOUT",
            POETRY_QUEUE_TIMEOUT_SECONDS,
        )
    )


def _acquire_lock(lock_fd: int) -> None:
    """Take the run lock within its admission deadline, or raise."""
    timeout = _queue_timeout()
    deadline = time.monotonic() + timeout
    while True:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise PoetryLockTimeout(
                    f"timed out after {timeout} s waiting for the E2E Poetry "
                    "lock; another generated-project Poetry command still "
                    "holds it"
                ) from None
            time.sleep(0.05)


@contextlib.contextmanager
def poetry_serialization() -> Iterator[int]:
    """Hold the run's Poetry lock and yield its descriptor."""
    lock_path = poetry_lock_path()
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as handle:
        lock_fd = handle.fileno()
        _acquire_lock(lock_fd)
        # Closing this descriptor releases only this reference.  An explicit
        # LOCK_UN would release the whole open file description and let a peer
        # enter while the guard and its Poetry child still hold inherited
        # descriptors.
        yield lock_fd


def _run_guarded_poetry(
    project_path: Path,
    args: Sequence[str],
    *,
    env: Mapping[str, str] | None,
    timeout: int,
    lock_fd: int,
) -> subprocess.CompletedProcess[str]:
    """Run one Poetry command in the guard process that owns its deadline."""
    real_poetry = os.environ.get("_QS_E2E_REAL_POETRY", "poetry")
    payload = json.dumps(
        {
            "argv": [real_poetry, *args],
            "cwd": str(project_path),
            "env": dict(env) if env is not None else None,
            "lock_fd": lock_fd,
            "subcommand": args[0],
            "timeout": timeout,
        }
    )
    guard_process = subprocess.Popen(
        [sys.executable, "-c", _GUARD_SCRIPT],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=dict(env) if env is not None else None,
        pass_fds=(lock_fd,),
    )
    try:
        guard_stdout, guard_stderr = guard_process.communicate(payload)
    except BaseException:
        # Never kill the guard on a worker unwind (SIGINT included): it owns
        # the command deadline and the inherited lock descriptor.  Let it
        # finish or terminate Poetry at its deadline in its own time.
        raise
    try:
        result = json.loads(guard_stdout)
    except json.JSONDecodeError:
        return subprocess.CompletedProcess(
            ["poetry", *args],
            1,
            stdout=guard_stdout,
            stderr=(f"poetry {args[0]} guard produced no result:\n{guard_stderr}"),
        )
    return subprocess.CompletedProcess(
        ["poetry", *args],
        int(result["returncode"]),
        stdout=str(result["stdout"]),
        stderr=str(result["stderr"]),
    )


def run_poetry(
    project_path: Path,
    *args: str,
    env: Mapping[str, str] | None = None,
    timeout: int,
) -> subprocess.CompletedProcess[str]:
    """Run one serialized Poetry command in a generated project."""
    try:
        with poetry_serialization() as lock_fd:
            return _run_guarded_poetry(
                project_path,
                args,
                env=env,
                timeout=timeout,
                lock_fd=lock_fd,
            )
    except PoetryLockTimeout as exc:
        return subprocess.CompletedProcess(
            ["poetry", *args],
            POETRY_TIMEOUT_EXIT_CODE,
            stdout="",
            stderr=f"poetry {args[0]} did not start: {exc}",
        )


def run_poetry_lock(
    project_path: Path,
    *,
    env: Mapping[str, str] | None = None,
    timeout: int = POETRY_LOCK_TIMEOUT_SECONDS,
) -> subprocess.CompletedProcess[str]:
    """Return the result of a serialized ``poetry lock``."""
    return run_poetry(project_path, "lock", env=env, timeout=timeout)


def run_poetry_install(
    project_path: Path,
    *,
    env: Mapping[str, str] | None = None,
    timeout: int = POETRY_INSTALL_TIMEOUT_SECONDS,
) -> subprocess.CompletedProcess[str]:
    """Return the result of a serialized non-interactive ``poetry install``."""
    return run_poetry(
        project_path,
        "install",
        "--no-interaction",
        env=env,
        timeout=timeout,
    )


@contextlib.contextmanager
def poetry_adapter_call() -> Iterator[None]:
    """Serialize one in-process CLI adapter that shells out to Poetry.

    The shipped CLI adapters call ``subprocess.run`` without a timeout, so the
    harness routes their Poetry lock/install subprocesses through the same
    guarded, lock-inheriting path.  Non-Poetry commands pass through unchanged.
    """
    with poetry_serialization() as lock_fd:
        real_run = subprocess.run

        def bounded_run(
            command: Sequence[str], *args: Any, **kwargs: Any
        ) -> subprocess.CompletedProcess[str]:
            subcommand = _poetry_subcommand(command)
            if subcommand is None:
                return cast(
                    subprocess.CompletedProcess[str],
                    real_run(command, *args, **kwargs),
                )
            timeout = (
                POETRY_LOCK_TIMEOUT_SECONDS
                if subcommand == "lock"
                else POETRY_INSTALL_TIMEOUT_SECONDS
            )
            result = _run_guarded_poetry(
                Path(kwargs.get("cwd") or Path.cwd()),
                tuple(command)[1:],
                env=cast(Mapping[str, str] | None, kwargs.get("env")),
                timeout=timeout,
                lock_fd=lock_fd,
            )
            if result.returncode != 0:
                sys.stderr.write(
                    f"[poetry {subcommand}] failed with exit {result.returncode}\n"
                    f"stdout:\n{result.stdout or ''}\n"
                    f"stderr:\n{result.stderr or ''}\n"
                )
                sys.stderr.flush()
            if kwargs.get("check") and result.returncode != 0:
                raise subprocess.CalledProcessError(
                    result.returncode,
                    result.args,
                    output=result.stdout,
                    stderr=result.stderr,
                )
            return result

        with mock.patch.object(subprocess, "run", bounded_run):
            yield
