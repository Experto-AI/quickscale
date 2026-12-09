#!/usr/bin/env python3
"""
Print per-module pytest-xdist worker counts for the integration runner.

The counts are declared in ``scripts/integration_workers.toml``. That
declaration lives in repository tooling rather than in a module's
``module.yml`` or ``pyproject.toml`` because the release seals and candidate
wheel identity bind each module tree: a test-runner setting must not stale a
sealed module.

Usage:
    python scripts/_integration_worker_counts.py [--config PATH]

Prints one ``<module> <workers>`` line per declared module, sorted by module
name. An undeclared module is absent from the output; the runner defaults it
to one worker.

Exit codes:
    0 — the declaration was read and printed
    2 — the declaration is missing, unreadable, or invalid
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = REPO_ROOT / "scripts" / "integration_workers.toml"
_MODULE_NAME = re.compile(r"^[a-z0-9_]+$")
#: The runner compares the count in bash arithmetic; larger values overflow.
MAX_WORKER_COUNT = 2**63 - 1


def load_worker_counts(config_path: Path) -> dict[str, int]:
    """Return the validated module name -> worker count declaration."""
    data = tomllib.loads(config_path.read_text(encoding="utf-8"))
    unknown = sorted(set(data) - {"workers"})
    if unknown:
        raise ValueError(f"unknown top-level key(s) in {config_path}: {', '.join(unknown)}")
    workers = data.get("workers", {})
    if not isinstance(workers, dict):
        raise ValueError(f"[workers] in {config_path} must be a table")
    counts: dict[str, int] = {}
    for module_name, worker_count in workers.items():
        if not isinstance(module_name, str) or not _MODULE_NAME.fullmatch(module_name):
            raise ValueError(f"invalid module name in {config_path}: {module_name!r}")
        if isinstance(worker_count, bool) or not isinstance(worker_count, int) or worker_count < 1:
            raise ValueError(
                f"worker count for {module_name!r} in {config_path} must be a positive integer"
            )
        if worker_count > MAX_WORKER_COUNT:
            raise ValueError(
                f"worker count for {module_name!r} in {config_path} overflows signed 64-bit integer"
            )
        counts[module_name] = worker_count
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args(argv)
    try:
        counts = load_worker_counts(args.config)
    except (OSError, tomllib.TOMLDecodeError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    for module_name in sorted(counts):
        print(f"{module_name} {counts[module_name]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
