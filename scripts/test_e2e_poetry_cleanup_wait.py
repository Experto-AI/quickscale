"""Focused tests for the E2E Poetry cleanup ordering helper."""

from __future__ import annotations

import fcntl
import subprocess
import sys
import time
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

HELPER = Path(__file__).with_name("e2e_poetry_cleanup_wait.py")
_HELPER_SPEC = spec_from_file_location("e2e_poetry_cleanup_wait_module", HELPER)
assert _HELPER_SPEC is not None
assert _HELPER_SPEC.loader is not None
_HELPER = module_from_spec(_HELPER_SPEC)
_HELPER_SPEC.loader.exec_module(_HELPER)


def _run_helper(
    lock_path: Path, run_directory: Path, *args: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HELPER), str(lock_path), str(run_directory), *args],
        capture_output=True,
        text=True,
        timeout=30,
    )


def _populate(tmp_path: Path) -> tuple[Path, Path]:
    run_directory = tmp_path / "run"
    cache_directory = run_directory / "poetry-cache"
    cache_directory.mkdir(parents=True)
    (cache_directory / "entry").write_text("cache", encoding="utf-8")
    lock_path = run_directory / "poetry.lock"
    lock_path.write_text("", encoding="utf-8")
    return lock_path, run_directory


def test_removes_the_run_directory_when_the_lock_is_free(tmp_path: Path) -> None:
    """An unheld lock lets the helper remove the directory while holding it."""
    lock_path, run_directory = _populate(tmp_path)

    result = _run_helper(lock_path, run_directory, "0", "0", "0", "0")

    assert result.returncode == 0
    assert not run_directory.exists()


def test_defers_while_the_lock_is_held(tmp_path: Path) -> None:
    """A live guarded command keeps the run directory in place."""
    lock_path, run_directory = _populate(tmp_path)
    with lock_path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        result = _run_helper(lock_path, run_directory, "0", "0", "0", "0")

    assert result.returncode == 1
    assert run_directory.exists()


def test_waits_for_a_live_lock_to_release(tmp_path: Path) -> None:
    """The helper waits within its budget and removes after the command."""
    lock_path, run_directory = _populate(tmp_path)
    with lock_path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        process = subprocess.Popen(
            [
                sys.executable,
                str(HELPER),
                str(lock_path),
                str(run_directory),
                "0",
                "0",
                "0",
                "10",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            time.sleep(0.2)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            process.communicate(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

    assert process.returncode == 0
    assert not run_directory.exists()


def test_failed_removal_leaves_admission_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An incomplete removal keeps the teardown marker and reports failure."""
    lock_path, run_directory = _populate(tmp_path)
    marker = Path(str(run_directory) + ".closed")

    def fail_removal(*_args: object, **_kwargs: object) -> None:
        raise OSError("directory still busy")

    monkeypatch.setattr(_HELPER.shutil, "rmtree", fail_removal)
    assert _HELPER.main([str(lock_path), str(run_directory), "0", "0", "0", "0"]) == 1
    assert marker.exists()
