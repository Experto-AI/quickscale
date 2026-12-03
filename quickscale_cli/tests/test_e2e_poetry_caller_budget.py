"""Focused tests for the CLI E2E Poetry caller budget."""

from __future__ import annotations

import subprocess
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

_CONFTEST_SPEC = spec_from_file_location(
    "quickscale_cli_tests_conftest_budget",
    Path(__file__).with_name("conftest.py"),
)
assert _CONFTEST_SPEC is not None
assert _CONFTEST_SPEC.loader is not None
_CONFTEST = module_from_spec(_CONFTEST_SPEC)
_CONFTEST_SPEC.loader.exec_module(_CONFTEST)
_poetry_caller_timeout = _CONFTEST._poetry_caller_timeout
_pin_generated_project = _CONFTEST._pin_generated_project


def _stub_dependency_sync(monkeypatch: pytest.MonkeyPatch) -> None:
    """Return a successful dependency pin without touching the project."""
    module = "quickscale_cli.utils._dependency_sync_ops"
    monkeypatch.setattr(
        f"{module}.sync_project_core_dependency",
        lambda _path, _wheelhouse: True,
    )
    monkeypatch.setattr(
        f"{module}.sync_project_ui_dependency",
        lambda _path, _wheelhouse: True,
    )


def test_default_budget_covers_admission_and_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The default caller budget covers the wrapper's admission and command."""
    monkeypatch.delenv("_QS_E2E_POETRY_QUEUE_TIMEOUT", raising=False)
    monkeypatch.delenv("_QS_E2E_POETRY_LOCK_TIMEOUT", raising=False)
    assert _poetry_caller_timeout() == 4800 + 300 + 60


def test_pin_fixture_budget_covers_configured_admission_and_command(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The fixture's call site uses a budget larger than configured delays."""
    monkeypatch.setenv("_QS_E2E_POETRY_QUEUE_TIMEOUT", "600")
    monkeypatch.setenv("_QS_E2E_POETRY_LOCK_TIMEOUT", "1300")
    _stub_dependency_sync(monkeypatch)
    captured: dict[str, object] = {}

    def fake_run(
        command: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        captured.update(kwargs)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    _pin_generated_project(tmp_path, tmp_path / "wheelhouse")

    assert captured["timeout"] > 600 + 1300


def test_pin_fixture_reports_both_streams(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The fixture's failure message carries stdout and stderr markers."""
    monkeypatch.delenv("_QS_E2E_POETRY_QUEUE_TIMEOUT", raising=False)
    monkeypatch.delenv("_QS_E2E_POETRY_LOCK_TIMEOUT", raising=False)
    _stub_dependency_sync(monkeypatch)

    def fake_run(
        command: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            command,
            124,
            stdout="stdout-marker",
            stderr="stderr-marker",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(AssertionError) as failure:
        _pin_generated_project(tmp_path, tmp_path / "wheelhouse")

    message = str(failure.value)
    assert "stdout:\nstdout-marker" in message
    assert "stderr:\nstderr-marker" in message
