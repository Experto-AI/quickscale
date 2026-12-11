#!/usr/bin/env python3
"""
Build the UI kit scratch assets for the pinned PNG snapshot lane.

``npm run build`` always runs: a stale ``spike/dist`` must never be able to
mask a change to the kit stylesheet, widget script or Tailwind inputs.
``npm ci`` runs only when the dependency tree is missing or older than the
lockfile.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

NpmRunner = Callable[..., subprocess.CompletedProcess]


def _run_npm(
    args: list[str],
    *,
    cwd: Path,
    run: NpmRunner = subprocess.run,
) -> subprocess.CompletedProcess:
    return run(["npm", *args], cwd=cwd, check=True)


def dependencies_are_current(
    spike_dir: Path,
) -> bool:
    """Return whether the installed tree can satisfy the committed lockfile."""
    installed = spike_dir / "node_modules" / ".package-lock.json"
    lockfile = spike_dir / "package-lock.json"
    if not installed.is_file():
        return False
    if lockfile.is_file() and lockfile.stat().st_mtime > installed.stat().st_mtime:
        return False
    return True


def build_assets(spike_dir: Path, *, run: NpmRunner = subprocess.run) -> None:
    """Install when needed, then always rebuild the Tailwind and esbuild outputs."""
    if shutil.which("npm") is None:
        raise SystemExit("❌ npm is required to build the kit snapshot assets; install Node 24+.")
    if not dependencies_are_current(spike_dir):
        _run_npm(["ci"], cwd=spike_dir, run=run)
    _run_npm(["run", "build"], cwd=spike_dir, run=run)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        raise SystemExit("usage: ui_snapshot_assets.py <quickscale_ui/spike>")
    build_assets(Path(args[0]).resolve())
    print("✓ Built the kit snapshot assets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
