"""Publish each local xdist worker's current unit test for runner diagnostics."""

import os
from pathlib import Path


def _worker_file() -> Path | None:
    directory = os.environ.get("_QS_UNIT_PROGRESS_DIR")
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if directory and worker:
        return Path(directory) / f"active_{worker}"
    return None


def pytest_runtest_logstart(nodeid: str) -> None:
    """Publish a complete node ID before the worker starts the test."""
    path = _worker_file()
    if path is not None:
        draft = path.with_suffix(".tmp")
        draft.write_text(f"{nodeid}\n", encoding="utf-8")
        draft.replace(path)


def pytest_runtest_logfinish() -> None:
    """Clear the node ID after teardown finishes."""
    path = _worker_file()
    if path is not None:
        path.unlink(missing_ok=True)
