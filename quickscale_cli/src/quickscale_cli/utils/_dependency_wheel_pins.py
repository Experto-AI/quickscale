"""Wheel file parsing and pinned-wheel resolution for dependency syncing.

Implementation detail of :mod:`quickscale_cli.utils._dependency_write`;
that module imports these helpers so its existing import paths and
test patch targets keep working.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import quickscale_core.contracts._adoption_sealed as _adoption_sealed


def _resolve_declared_dependency_path(
    install_path: Path, dep_value: Any
) -> Path | None:
    """Return the filesystem path a path-style dependency points at, if any."""
    if not isinstance(dep_value, dict) or "path" not in dep_value:
        return None
    dep_path = Path(dep_value["path"])
    if not dep_path.is_absolute():
        dep_path = (install_path / dep_path).resolve()
    return dep_path


def _pinned_wheel_file(
    project_path: Path, dep_value: Any, dependency_name: str | None = None
) -> Path | None:
    """Return the on-disk wheel a project dependency entry already pins, if any.

    When *dependency_name* is given, the wheel filename must name
    that distribution: reuse follows the sealed reader's rule on
    every accepted wheel path.
    """
    dep_path = _resolve_declared_dependency_path(project_path, dep_value)
    if (
        dep_path is not None
        and dep_path.is_file()
        and dep_path.suffix.lower() == ".whl"
        and (
            dependency_name is None
            or _adoption_sealed.wheel_matches_distribution(
                dep_path.name, dependency_name
            )
        )
    ):
        return dep_path
    return None


_WHEEL_VERSION_PATTERN = re.compile(
    r"^(?:(\d+)!)?(\d+(?:\.\d+)*)"
    r"(?:\.?(alpha|a|beta|b|rc|c|pre|preview)\.?(\d*))?"
    r"(?:\.post\.?(\d*))?"
    r"(?:\.dev\.?(\d*))?"
    r"(?:\+([0-9A-Za-z.]+))?$",
    re.IGNORECASE,
)

_PRE_RELEASE_RANKS = {
    "a": 1,
    "alpha": 1,
    "b": 2,
    "beta": 2,
    "rc": 3,
    "c": 3,
    "pre": 3,
    "preview": 3,
}


def _parse_wheel_version(
    raw: str,
) -> tuple[int, tuple[int, ...], tuple[int, int, int, int]] | None:
    """Parse a wheel version into a PEP 440-ordered comparable key.

    Returns ``(epoch, release, phase)`` where phase orders ``.devN`` before pre-releases (a < b < rc), the final release, then ``.postN``.  Forms outside the pattern — local-version labels and pre-release-plus-post combinations, whose ordering this parser does not implement — return ``None`` and never supersede a pin.
    """
    match = _WHEEL_VERSION_PATTERN.match(raw.strip())
    if match is None:
        return None
    epoch_text, release_text, pre_word, pre_num, post_num, dev_num, local_text = (
        match.groups()
    )
    if local_text is not None or (pre_word is not None and post_num is not None):
        return None
    epoch = int(epoch_text) if epoch_text else 0
    release = tuple(int(part) for part in release_text.split("."))
    has_dev = dev_num is not None
    if pre_word is not None:
        phase = (
            _PRE_RELEASE_RANKS[pre_word.lower()],
            int(pre_num or 0),
            -1 if has_dev else 0,
            int(dev_num or 0),
        )
    elif post_num is not None:
        phase = (5, int(post_num or 0), -1 if has_dev else 0, int(dev_num or 0))
    elif has_dev:
        phase = (0, 0, 0, int(dev_num or 0))
    else:
        phase = (4, 0, 0, 0)
    return (epoch, release, phase)


def _wheel_version_at_least(candidate_raw: str, current_raw: str) -> bool:
    """Return whether a candidate version orders at or after the pinned one."""
    candidate = _parse_wheel_version(candidate_raw)
    current = _parse_wheel_version(current_raw)
    if candidate is None or current is None:
        return False
    width = max(len(candidate[1]), len(current[1]))
    candidate_key = (
        candidate[0],
        candidate[1] + (0,) * (width - len(candidate[1])),
        candidate[2],
    )
    current_key = (
        current[0],
        current[1] + (0,) * (width - len(current[1])),
        current[2],
    )
    return candidate_key >= current_key


def _wheel_filename_version(filename: str) -> str | None:
    """Return the version component of a wheel filename, if it has the shape."""
    parts = filename.split("-")
    if len(parts) < 5 or not filename.lower().endswith(".whl"):
        return None
    return parts[1]


def _wheel_entry_version(dep_value: Any) -> str | None:
    """Return the raw version a wheel-path dependency entry names, if any."""
    if not isinstance(dep_value, dict):
        return None
    raw_path = dep_value.get("path")
    if not isinstance(raw_path, str):
        return None
    return _wheel_filename_version(Path(raw_path).name)
