"""
Regression tests for the kit snapshot asset build.

The pinned PNG lane must rebuild Tailwind/esbuild output on every run, even
when ``spike/dist`` already exists, or an edited kit source can be masked by a
stale bundle.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from scripts import ui_snapshot_assets


class NpmRecorder:
    """Record npm invocations and return a successful CompletedProcess."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(
        self, command: list[str], *, cwd: Path, check: bool = True
    ) -> subprocess.CompletedProcess:
        assert command[:1] == ["npm"]
        assert check is True
        self.calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")


@pytest.fixture(autouse=True)
def _npm_available(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ui_snapshot_assets.shutil, "which", lambda _: "/usr/bin/npm")


def _spike(tmp_path: Path, *, with_install: bool = True) -> Path:
    spike = tmp_path / "spike"
    spike.mkdir()
    (spike / "package-lock.json").write_text("{}", encoding="utf-8")
    if with_install:
        node_modules = spike / "node_modules"
        node_modules.mkdir()
        (node_modules / ".package-lock.json").write_text("{}", encoding="utf-8")
    return spike


def test_existing_assets_still_rebuild(tmp_path: Path) -> None:
    spike = _spike(tmp_path)
    recorder = NpmRecorder()

    ui_snapshot_assets.build_assets(spike, run=recorder)

    assert recorder.calls == [["npm", "run", "build"]]


def test_missing_install_runs_npm_ci_then_build(tmp_path: Path) -> None:
    spike = _spike(tmp_path, with_install=False)
    recorder = NpmRecorder()

    ui_snapshot_assets.build_assets(spike, run=recorder)

    assert recorder.calls == [["npm", "ci"], ["npm", "run", "build"]]


def test_newer_lockfile_runs_npm_ci_then_build(tmp_path: Path) -> None:
    spike = _spike(tmp_path)
    installed = spike / "node_modules" / ".package-lock.json"
    lockfile = spike / "package-lock.json"
    os.utime(installed, (1_000, 1_000))
    os.utime(lockfile, (2_000, 2_000))
    recorder = NpmRecorder()

    ui_snapshot_assets.build_assets(spike, run=recorder)

    assert recorder.calls == [["npm", "ci"], ["npm", "run", "build"]]


def test_build_fails_without_npm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spike = _spike(tmp_path)
    monkeypatch.setattr(ui_snapshot_assets.shutil, "which", lambda _: None)

    with pytest.raises(SystemExit, match="npm is required"):
        ui_snapshot_assets.build_assets(spike, run=NpmRecorder())
