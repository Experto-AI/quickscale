"""Poetry lock consistency checks for Railway deployment.

Implementation detail of :mod:`quickscale_cli.utils.railway_utils`;
that module re-exports the public names defined here, so existing
import paths keep working and tests patch this defining module.
"""

from __future__ import annotations

import subprocess
import tempfile
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import cast


import quickscale_core.utils.poetry_env as _poetry_env
from quickscale_core.utils.regular_file import ProjectInputError


def check_poetry_lock_consistency(
    pyproject_bytes: bytes | None = None,
    lock_bytes: bytes | None = None,
    *,
    admitted: bool = False,
    metadata_bytes: Mapping[str, bytes | None] | None = None,
) -> tuple[bool, str]:
    """
    Check if poetry.lock is consistent with pyproject.toml.

    With *admitted*, *pyproject_bytes* and *lock_bytes* are the caller's
    admitted inputs (``None`` means admitted absent): Poetry checks a private
    copy of exactly those inputs and the live project is not reopened.
    *metadata_bytes* supplies the admitted bytes of the README/license files
    the pyproject declares, so Poetry's metadata verdict matches the admitted
    project instead of a fabricated file.  Without *admitted*, the live files
    are probed as regular files before the check.

    Returns
    -------
        Tuple of (is_consistent, message)
        - is_consistent: True if poetry.lock is consistent with pyproject.toml
        - message: Status message

    """
    if admitted:
        if pyproject_bytes is None:
            return False, "pyproject.toml not found"
        if lock_bytes is None:
            return False, "poetry.lock not found - run 'poetry lock' to create it"
        return _check_poetry_lock_bytes(
            pyproject_bytes, lock_bytes, metadata_bytes or {}
        )

    pyproject_path = Path("pyproject.toml")
    poetry_lock_path = Path("poetry.lock")

    # The live probe resolves its reader through _railway_project, whose
    # read_regular_bytes binding is the baseline patch seam shared with the
    # project helpers that stayed there.  The import is local because that
    # module imports this one for its delegating wrappers.
    from quickscale_cli.utils import _railway_project as _project_module

    for path in (pyproject_path, poetry_lock_path):
        try:
            present = _project_module.read_regular_bytes(path) is not None
        except ProjectInputError as error:
            return False, f"Error reading {path.name}: {error}"
        if not present:
            if path == pyproject_path:
                return False, "pyproject.toml not found"
            return False, "poetry.lock not found - run 'poetry lock' to create it"

    try:
        # Run poetry check to verify lock file consistency
        result = subprocess.run(
            ["poetry", "check", "--lock"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            text=True,
            timeout=10,
            env=_poetry_env.build_isolated_poetry_env(),
        )

        if result.returncode == 0:
            return True, "poetry.lock is consistent with pyproject.toml"
        if result.returncode == 1 and _is_stale_lock_verdict(result):
            return False, "poetry.lock is inconsistent with pyproject.toml"
        return False, (
            "The poetry.lock consistency check did not complete "
            f"(exit {result.returncode}); re-run once the project is idle"
        )
    except subprocess.TimeoutExpired:
        # A check that cannot finish must fail closed, not report success.
        return False, (
            "The poetry.lock consistency check timed out; re-run once the "
            "project is idle"
        )
    except subprocess.SubprocessError, FileNotFoundError:
        # If poetry is not available, the check is unverified, not consistent
        return False, "Unable to verify poetry.lock consistency (poetry not found)"


def _check_poetry_lock_bytes(
    pyproject_bytes: bytes,
    lock_bytes: bytes,
    metadata_bytes: Mapping[str, bytes | None],
) -> tuple[bool, str]:
    """Run Poetry's lock check on a private copy of the admitted inputs."""
    with tempfile.TemporaryDirectory(prefix="quickscale-poetry-check-") as directory:
        root = Path(directory)
        (root / "pyproject.toml").write_bytes(pyproject_bytes)
        (root / "poetry.lock").write_bytes(lock_bytes)
        _write_poetry_context(root, pyproject_bytes, metadata_bytes)
        try:
            result = subprocess.run(
                ["poetry", "check", "--lock"],  # noqa: S607 - PATH-resolved executable by design
                capture_output=True,
                text=True,
                timeout=10,
                cwd=root,
                env=_poetry_env.build_isolated_poetry_env(),
            )
        except subprocess.TimeoutExpired:
            return False, (
                "The poetry.lock consistency check timed out; re-run once the "
                "project is idle"
            )
        except subprocess.SubprocessError, FileNotFoundError:
            return False, "Unable to verify poetry.lock consistency (poetry not found)"

    if result.returncode == 0:
        return True, "poetry.lock is consistent with pyproject.toml"
    if result.returncode == 1 and _is_stale_lock_verdict(result):
        return False, "poetry.lock is inconsistent with pyproject.toml"
    return False, (
        "The poetry.lock consistency check did not complete "
        f"(exit {result.returncode}); re-run once the project is idle"
    )


_STALE_LOCK_DIAGNOSTICS = (
    "pyproject.toml changed significantly since poetry.lock was last generated",
    "lock file is not up to date",
)


def _is_stale_lock_verdict(result: subprocess.CompletedProcess[str]) -> bool:
    """Return whether Poetry reported a completed stale-lock verdict."""
    output = f"{result.stdout}\n{result.stderr}".lower()
    return any(marker in output for marker in _STALE_LOCK_DIAGNOSTICS)


def _declared_metadata_paths(value: object, *, allow_string: bool = True) -> list[str]:
    """Return the declared metadata file paths, including Poetry's list form."""
    if allow_string and isinstance(value, str):
        return [value]
    if isinstance(value, dict) and isinstance(value.get("file"), str):
        return [cast(str, value["file"])]
    if isinstance(value, list):
        paths: list[str] = []
        for item in value:
            paths.extend(_declared_metadata_paths(item, allow_string=allow_string))
        return paths
    return []


def _poetry_metadata_paths(pyproject_bytes: bytes) -> tuple[str, ...]:
    """Return the metadata files the pyproject declares and Poetry validates."""
    try:
        data = tomllib.loads(pyproject_bytes.decode("utf-8"))
    except UnicodeDecodeError, tomllib.TOMLDecodeError:
        return ()
    candidates: list[str] = []
    for table in (data.get("tool", {}).get("poetry", {}), data.get("project", {})):
        if not isinstance(table, dict):
            continue
        for key, allow_string in (("readme", True), ("license", False)):
            candidates.extend(
                _declared_metadata_paths(table.get(key), allow_string=allow_string)
            )
    return tuple(
        dict.fromkeys(
            relative
            for relative in candidates
            if not Path(relative).is_absolute() and ".." not in Path(relative).parts
        )
    )


def _write_poetry_context(
    root: Path,
    pyproject_bytes: bytes,
    metadata_bytes: Mapping[str, bytes | None],
) -> None:
    """Write exactly the admitted metadata files Poetry validates."""
    # Resolve through _railway_project for the same baseline patch seam as
    # the live probe reader; its wrapper delegates back here at call time.
    from quickscale_cli.utils import _railway_project as _project_module

    for relative in _project_module._poetry_metadata_paths(pyproject_bytes):
        content = metadata_bytes.get(relative)
        if content is None:
            continue
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)


def fix_poetry_lock() -> tuple[bool, str]:
    """
    Fix poetry.lock by running poetry lock.

    Returns
    -------
        Tuple of (success, message)
        - success: True if lock file was fixed successfully
        - message: Status message

    """
    try:
        result = subprocess.run(
            ["poetry", "lock"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            text=True,
            timeout=120,
            env=_poetry_env.build_isolated_poetry_env(),
        )

        if result.returncode == 0:
            return True, "poetry.lock updated successfully"

        return False, f"Failed to update poetry.lock: {result.stderr}"
    except subprocess.TimeoutExpired:
        return False, "poetry lock timed out"
    except (subprocess.SubprocessError, FileNotFoundError) as e:
        return False, f"Failed to run poetry lock: {e}"
