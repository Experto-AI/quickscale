"""Environment helpers for Poetry subprocesses in generated projects."""

import os
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path


def build_isolated_poetry_env(
    overrides: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Build an environment that keeps Poetry out of an ambient virtualenv.

    Poetry gives an active ``VIRTUAL_ENV`` precedence over its own project
    environment.  Generated-project subprocesses must therefore scrub the
    caller's active environment while retaining unrelated variables, such as
    per-worker Poetry cache directories.  Generated-project installs run
    serially because Poetry's parallel installer can wedge its worker pool and
    leave dependency installs blocked indefinitely.
    """
    ambient_venv_path = os.environ.get("VIRTUAL_ENV")
    env = os.environ.copy()
    if overrides:
        env.update(overrides)

    env.pop("VIRTUAL_ENV", None)
    env.pop("POETRY_ACTIVE", None)
    if ambient_venv_path:
        ambient_venv_bin = str(Path(ambient_venv_path) / "bin")
        env["PATH"] = os.pathsep.join(
            entry
            for entry in env.get("PATH", "").split(os.pathsep)
            if entry != ambient_venv_bin
        )
    env["POETRY_VIRTUALENVS_IN_PROJECT"] = "true"
    env["POETRY_INSTALLER_PARALLEL"] = "false"
    return env


def isolated_project_env() -> dict[str, str]:
    """Return an environment that cannot leak the caller's active virtualenv.

    Poetry gives an active ``VIRTUAL_ENV`` precedence over the project's own
    environment, and ``POETRY_ACTIVE`` marks the caller's Poetry shell.  Both
    are scrubbed for a project-environment lookup, along with ``PYTHONPATH``,
    so the caller's import path cannot shadow the project's packages.
    """
    env = os.environ.copy()
    ambient = env.pop("VIRTUAL_ENV", None)
    env.pop("POETRY_ACTIVE", None)
    env.pop("PYTHONPATH", None)
    if ambient:
        ambient_bin = str(Path(ambient) / "bin")
        env["PATH"] = os.pathsep.join(
            entry
            for entry in env.get("PATH", "").split(os.pathsep)
            if entry != ambient_bin
        )
    return env


def project_python(project_path: Path) -> Path | None:
    """Return the project environment's interpreter, or ``None`` when absent.

    A project-local ``.venv`` wins.  Otherwise Poetry is asked for the
    project's environment path, so a probe reads the environment the project
    actually runs, never the caller's own interpreter.
    """
    for relative in (".venv/bin/python", ".venv/Scripts/python.exe"):
        candidate = project_path / relative
        if candidate.is_file():
            return candidate
    poetry = shutil.which("poetry")
    if poetry is None:
        return None
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [poetry, "env", "info", "--path"],
            cwd=project_path,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            env=isolated_project_env(),
        )
    except OSError, subprocess.TimeoutExpired:
        return None
    if result.returncode != 0:
        return None
    environment = Path(result.stdout.strip())
    if not environment.is_dir():
        return None
    for relative in ("bin/python", "Scripts/python.exe"):
        candidate = environment / relative
        if candidate.is_file():
            return candidate
    return None
