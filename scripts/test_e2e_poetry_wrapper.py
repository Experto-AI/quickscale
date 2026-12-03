"""Focused tests for the E2E Poetry guard wrapper."""

from __future__ import annotations

import fcntl
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import e2e_poetry_wrapper
import pytest

WRAPPER = Path(__file__).with_name("e2e_poetry_wrapper.py")


def _fake_poetry(tmp_path: Path, body: str) -> Path:
    """Write an executable stand-in for the real Poetry binary."""
    path = tmp_path / "real-poetry"
    path.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def _environment(tmp_path: Path, real_poetry: Path, **overrides: str) -> dict[str, str]:
    """Return the runner-shaped environment for one wrapper invocation."""
    environment = os.environ.copy()
    environment["_QS_E2E_REAL_POETRY"] = str(real_poetry)
    environment["_QS_E2E_POETRY_LOCK"] = str(tmp_path / "poetry.lock")
    environment["_QS_E2E_POETRY_CACHE_BASE"] = str(tmp_path / "cache-base")
    environment["_QS_E2E_RUN_SCOPE"] = "run"
    environment["_QS_E2E_LANE"] = "cli"
    environment.pop("PYTEST_XDIST_WORKER", None)
    environment.update(overrides)
    return environment


def _run_wrapper(environment: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    """Run the wrapper process with a fixed argv."""
    return subprocess.run(
        [sys.executable, str(WRAPPER), *args],
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_non_generated_commands_pass_through(tmp_path: Path) -> None:
    """Every command other than lock/install reaches the real Poetry unchanged."""
    real_poetry = _fake_poetry(
        tmp_path,
        "import sys\nprint('|'.join(sys.argv[1:]))",
    )
    result = _run_wrapper(_environment(tmp_path, real_poetry), "run", "python")

    assert result.returncode == 0
    assert result.stdout.strip() == "run|python"


def test_lock_and_install_use_the_worker_cache(tmp_path: Path) -> None:
    """Lock and install see the run/lane/worker cache directory."""
    real_poetry = _fake_poetry(
        tmp_path,
        "import os\nprint(os.environ['POETRY_CACHE_DIR'])",
    )
    environment = _environment(tmp_path, real_poetry, PYTEST_XDIST_WORKER="gw0")

    lock_result = _run_wrapper(environment, "lock")
    install_result = _run_wrapper(environment, "install")

    expected = "qs-poetry-cache-run-cli-gw0"
    assert lock_result.returncode == 0
    assert install_result.returncode == 0
    assert expected in lock_result.stdout
    assert expected in install_result.stdout


def test_wrapper_blocks_while_a_peer_holds_the_run_lock(tmp_path: Path) -> None:
    """A generated-project command cannot enter while the lock is held."""
    marker = tmp_path / "ran"
    real_poetry = _fake_poetry(
        tmp_path,
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran')",
    )
    environment = _environment(tmp_path, real_poetry)

    with (tmp_path / "poetry.lock").open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        process = subprocess.Popen(
            [sys.executable, str(WRAPPER), "lock"],
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            time.sleep(0.5)
            assert not marker.exists()
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            process.communicate(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

    assert marker.exists()


def test_wrapper_queue_deadline_reports_without_running(tmp_path: Path) -> None:
    """A queued command fails with a clear admission diagnostic, not a run."""
    marker = tmp_path / "ran"
    real_poetry = _fake_poetry(
        tmp_path,
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran')",
    )
    environment = _environment(
        tmp_path,
        real_poetry,
        _QS_E2E_POETRY_QUEUE_TIMEOUT="1",
    )

    with (tmp_path / "poetry.lock").open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            result = _run_wrapper(environment, "lock")
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    assert result.returncode == 124
    assert "did not start" in result.stderr
    assert "waiting for the E2E Poetry lock" in result.stderr
    assert not marker.exists()


def test_admission_covers_one_full_install() -> None:
    """The default admission window tolerates one permitted install."""
    assert e2e_poetry_wrapper.QUEUE_TIMEOUT_SECONDS >= e2e_poetry_wrapper.INSTALL_TIMEOUT_SECONDS


def test_wrapper_admits_behind_successive_holders(tmp_path: Path) -> None:
    """A queued command survives two successive permitted holders."""
    marker = tmp_path / "ran"
    real_poetry = _fake_poetry(
        tmp_path,
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran')",
    )
    environment = _environment(tmp_path, real_poetry)

    with (tmp_path / "poetry.lock").open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        process = subprocess.Popen(
            [sys.executable, str(WRAPPER), "lock"],
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            time.sleep(0.3)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            time.sleep(0.3)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            process.communicate(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

    assert process.returncode == 0
    assert marker.exists()


def test_wrapper_refuses_while_the_teardown_marker_exists(tmp_path: Path) -> None:
    """A replacement lock during teardown cannot admit a new command."""
    run_directory = tmp_path / "run"
    run_directory.mkdir()
    (run_directory.parent / (run_directory.name + ".closed")).write_text("", encoding="utf-8")
    marker = tmp_path / "ran"
    real_poetry = _fake_poetry(
        tmp_path,
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran')",
    )
    environment = _environment(
        tmp_path,
        real_poetry,
        _QS_E2E_POETRY_LOCK=str(run_directory / "poetry.lock"),
        _QS_E2E_POETRY_CACHE_BASE=str(run_directory / "poetry-cache"),
    )

    result = _run_wrapper(environment, "lock")

    assert result.returncode == 124
    assert not marker.exists()


def test_wrapper_refuses_admission_after_teardown(tmp_path: Path) -> None:
    """A queued command cannot start against a run directory being removed."""
    run_directory = tmp_path / "run"
    run_directory.mkdir()
    lock_path = run_directory / "poetry.lock"
    marker = tmp_path / "ran"
    real_poetry = _fake_poetry(
        tmp_path,
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran')",
    )
    environment = _environment(
        tmp_path,
        real_poetry,
        _QS_E2E_POETRY_LOCK=str(lock_path),
        _QS_E2E_POETRY_CACHE_BASE=str(run_directory / "poetry-cache"),
    )

    with lock_path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        process = subprocess.Popen(
            [sys.executable, str(WRAPPER), "lock"],
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            time.sleep(0.3)
            shutil.rmtree(run_directory)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            _stdout, stderr = process.communicate(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

    assert process.returncode == 124, stderr
    assert "torn down" in stderr
    assert not marker.exists()


def test_wrapper_timeout_reports_both_streams(tmp_path: Path) -> None:
    """A generated-project deadline returns exit 124 with both streams."""
    real_poetry = _fake_poetry(
        tmp_path,
        "import sys\nimport time\n"
        "print('stdout-marker', flush=True)\n"
        "print('stderr-marker', file=sys.stderr, flush=True)\n"
        "time.sleep(5)",
    )
    environment = _environment(
        tmp_path,
        real_poetry,
        _QS_E2E_POETRY_LOCK_TIMEOUT="1",
    )

    result = _run_wrapper(environment, "lock")

    assert result.returncode == 124
    assert "stdout-marker" in result.stdout
    assert "stderr-marker" in result.stderr
    assert "timed out after 1 s" in result.stderr


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="parent-death signal is Linux-only",
)
def test_wrapper_death_kills_the_poetry_child(tmp_path: Path) -> None:
    """The Poetry child dies with the wrapper, so the lock cannot outlive it."""
    pid_path = tmp_path / "child.pid"
    real_poetry = _fake_poetry(
        tmp_path,
        "import os\nimport time\nfrom pathlib import Path\n"
        f"Path({str(pid_path)!r}).write_text(str(os.getpid()))\n"
        "time.sleep(30)",
    )
    environment = _environment(tmp_path, real_poetry)
    process = subprocess.Popen(
        [sys.executable, str(WRAPPER), "lock"],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if pid_path.exists():
                break
            time.sleep(0.02)
        assert pid_path.exists()
        poetry_pid = int(pid_path.read_text())
        process.kill()
        process.wait(timeout=10)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            os.kill(poetry_pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        raise AssertionError("Poetry child survived the wrapper's death")
