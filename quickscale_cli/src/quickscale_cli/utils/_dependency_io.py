"""Dependency-sync data types and TOML/install-path reading helpers.

Implementation detail of
:mod:`quickscale_cli.utils.module_dependency_sync`; that module re-exports
every name defined here (Module Conventions rule 28), so existing import
paths and test patch targets keep working.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping


_DEPENDENCY_NAME_PATTERN = re.compile(r"^\s*([A-Za-z0-9_.-]+)")
_VERSION_PATTERN = re.compile(r"(\d+(?:\.\d+)*)")
_STORAGE_CLOUD_BACKENDS = frozenset({"r2", "s3"})
_STORAGE_CLOUD_DEPENDENCIES = frozenset({"boto3", "django-storages"})
_STORAGE_CLOUD_EXTRA = "cloud"
_LOCAL_WHEELHOUSE_ENV = "QS_LOCAL_WHEELHOUSE"
_LOCAL_WHEEL_DISTRIBUTIONS = frozenset({"quickscale-core", "quickscale-ui"})
# Wheelhouse staged next to a locally installed CLI (scripts/install_global.sh).
# A local (unpublished) build must resolve its own quickscale-core and
# quickscale-ui from these wheels; without them every generated project pins a
# PyPI version that does not exist yet and `poetry lock` fails during
# `quickscale apply`.
_INSTALL_WHEELHOUSE_DIRNAME = "quickscale_wheels"


class DependencySyncError(Exception):
    """Raised when generated-project dependency synchronization cannot proceed."""


@dataclass(frozen=True)
class ProjectDependencySyncResult:
    """Summary of dependency entries added or updated in a generated project."""

    added_path_dependencies: list[str] = field(default_factory=list)
    added_package_dependencies: list[str] = field(default_factory=list)
    updated_package_dependencies: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        """Return True when the project pyproject.toml was updated."""
        return bool(
            self.added_path_dependencies
            or self.added_package_dependencies
            or self.updated_package_dependencies
        )


def resolve_embedded_module_install_path(
    project_path: Path, module: str
) -> Path | None:
    """Return the installable package path for an embedded module, if any."""
    module_dir = project_path / "modules" / module
    if not module_dir.exists():
        return None

    nested_path = module_dir / "quickscale_modules" / module
    if nested_path.exists() and (nested_path / "pyproject.toml").exists():
        return nested_path

    if (module_dir / "pyproject.toml").exists():
        return module_dir

    return None


def resolve_embedded_module_dependency_identity(
    project_path: Path, module: str
) -> tuple[str, Path] | None:
    """Return the Poetry package name and install path for an embedded module.

    The identity is resolved from the module's own ``pyproject.toml`` before
    its tree is deleted, so module removal can identify exactly the managed
    project dependency that ``sync_project_module_dependencies`` added.  A
    module without an installable package has no managed dependency entry.
    """
    install_path = resolve_embedded_module_install_path(project_path, module)
    if install_path is None:
        return None

    module_pyproject_path = install_path / "pyproject.toml"
    module_pyproject = _load_toml_file(module_pyproject_path)
    package_name = _load_project_name(module_pyproject_path, module_pyproject, module)
    return package_name, install_path


def _load_toml_file(path: Path) -> dict[str, Any]:
    """Load a TOML document from disk."""
    try:
        with open(path, "rb") as file_handle:
            data = tomllib.load(file_handle)
    except OSError as error:
        raise DependencySyncError(
            f"Failed to read TOML file {path}: {error}"
        ) from error
    except tomllib.TOMLDecodeError as error:
        raise DependencySyncError(f"Invalid TOML in {path}: {error}") from error

    if not isinstance(data, dict):
        raise DependencySyncError(f"TOML file {path} did not parse to a mapping")
    return data


def _load_project_name(
    pyproject_path: Path, data: dict[str, Any], module_name: str
) -> str:
    """Load the module package name from `[project].name`."""
    project_table = data.get("project", {})
    if not isinstance(project_table, dict):
        raise DependencySyncError(
            f"Embedded {module_name} pyproject.toml is missing a valid [project] table"
        )

    package_name = project_table.get("name")
    if not isinstance(package_name, str) or not package_name.strip():
        raise DependencySyncError(
            f"Embedded {module_name} pyproject.toml is missing [project].name"
        )
    return package_name.strip()


def _load_poetry_dependencies(
    pyproject_path: Path, data: dict[str, Any]
) -> dict[str, Any]:
    """Load `[tool.poetry.dependencies]` from a TOML document."""
    tool_table = data.get("tool", {})
    if not isinstance(tool_table, dict):
        raise DependencySyncError(
            f"Unable to locate [tool.poetry.dependencies] in {pyproject_path}"
        )

    poetry_table = tool_table.get("poetry", {})
    if not isinstance(poetry_table, dict):
        raise DependencySyncError(
            f"Unable to locate [tool.poetry.dependencies] in {pyproject_path}"
        )

    dependencies = poetry_table.get("dependencies", {})
    if not isinstance(dependencies, dict):
        raise DependencySyncError(
            f"[tool.poetry.dependencies] must be a mapping in {pyproject_path}"
        )

    return dependencies


def _extract_dependency_name(requirement: str, module_name: str) -> str:
    """Extract a dependency key name from a manifest requirement string."""
    match = _DEPENDENCY_NAME_PATTERN.match(requirement)
    if match is None:
        raise DependencySyncError(
            f"Unable to parse dependency name from {module_name} manifest entry: {requirement!r}"
        )
    return match.group(1)


def _should_skip_manifest_dependency(
    module_name: str,
    dependency_name: str,
    module_options: Mapping[str, Any] | None,
) -> bool:
    """Return True when a module dependency is intentionally skipped."""
    if module_name != "storage":
        return False

    backend = str((module_options or {}).get("backend", "local")).strip().lower()
    if backend in _STORAGE_CLOUD_BACKENDS:
        return False
    return dependency_name in _STORAGE_CLOUD_DEPENDENCIES


def _resolve_wheelhouse_dir() -> Path | None:
    """Return the wheelhouse to resolve QuickScale distributions from, if any.

    ``QS_LOCAL_WHEELHOUSE`` wins when set (installed-wheel acceptance
    runs).  Otherwise a wheelhouse staged beside the running CLI install is
    used, so a locally installed build resolves its own unpublished wheels
    instead of pinning a PyPI version that does not exist.
    """
    if _LOCAL_WHEELHOUSE_ENV in os.environ:
        wheelhouse_value = os.environ[_LOCAL_WHEELHOUSE_ENV]
        wheelhouse = Path(wheelhouse_value)
        if not wheelhouse.is_absolute() or not wheelhouse.is_dir():
            raise DependencySyncError(
                f"{_LOCAL_WHEELHOUSE_ENV} must name an absolute wheelhouse directory"
            )
        return wheelhouse

    install_wheelhouse = Path(sys.prefix) / _INSTALL_WHEELHOUSE_DIRNAME
    if install_wheelhouse.is_dir():
        return install_wheelhouse
    return None


def _find_local_wheel_candidates(
    wheelhouse: Path,
    normalized_name: str,
) -> list[Path]:
    """Return wheels whose distribution component matches a normalized name."""
    return sorted(
        candidate
        for candidate in wheelhouse.iterdir()
        if candidate.is_file()
        and candidate.suffix.lower() == ".whl"
        and re.sub(r"[-_.]+", "_", candidate.name.split("-", 1)[0]).lower()
        == normalized_name
    )


def _raise_for_missing_explicit_wheel(
    wheelhouse: Path,
    dependency_name: str,
    wheel_pattern: str,
) -> None:
    """Fail when an explicit wheelhouse lacks its requested local artifact."""
    if _LOCAL_WHEELHOUSE_ENV not in os.environ:
        return

    available_wheels = sorted(
        candidate.name
        for candidate in wheelhouse.iterdir()
        if candidate.is_file() and candidate.suffix.lower() == ".whl"
    )
    raise DependencySyncError(
        f"{_LOCAL_WHEELHOUSE_ENV} requested local dependency "
        f"{dependency_name}, but no matching wheel was found in "
        f"{wheelhouse}; searched directory {wheelhouse} with pattern "
        f"{wheel_pattern!r}. Available wheels: "
        f"{available_wheels or '[none]'}. Build or copy a wheel matching "
        f"{wheel_pattern!r}, or unset "
        f"{_LOCAL_WHEELHOUSE_ENV} to use the "
        "published lockstep pin."
    )


def _resolve_local_wheel_dependency(
    project_path: Path,
    dependency_base: Path,
    dependency_name: str,
    wheelhouse: Path | None,
    *,
    stage_dir: Path | None = None,
    on_prepare: Callable[[Path, bytes], None] | None = None,
    on_publish: Callable[[Path, bytes], None] | None = None,
) -> dict[str, str] | None:
    """Materialize and return an exact local wheel for installed acceptance.

    The wheel lands in the project's supported cache.  An update transaction
    passes ``stage_dir`` and the callbacks so the copy is prepared under its
    transaction-owned stage, its intended image is recorded, and the verified
    bytes publish atomically; a caller without that context keeps the plain
    copy.
    """
    normalized_name = re.sub(r"[-_.]+", "-", dependency_name).lower()
    if normalized_name not in _LOCAL_WHEEL_DISTRIBUTIONS:
        return None

    if wheelhouse is None:
        return None

    # Wheel distribution names use the PEP 503 spelling: runs of hyphens,
    # underscores, and dots compare as one underscore, case-insensitively.
    # Do the comparison against the filename's distribution component rather
    # than relying on Path.glob's case-sensitive, hyphen-only matching.
    normalized_name = re.sub(r"[-_.]+", "_", dependency_name).lower()
    wheel_pattern = f"{normalized_name}-*.whl"
    candidates = _find_local_wheel_candidates(wheelhouse, normalized_name)
    if not candidates:
        _raise_for_missing_explicit_wheel(
            wheelhouse,
            dependency_name,
            wheel_pattern,
        )
        return None
    if len(candidates) != 1:
        raise DependencySyncError(
            f"Wheelhouse {wheelhouse} has ambiguous wheels for {dependency_name}: "
            f"{[candidate.name for candidate in candidates]}"
        )

    project_wheelhouse = project_path / ".quickscale" / "wheels"
    project_wheelhouse.mkdir(parents=True, exist_ok=True)
    project_wheel = project_wheelhouse / candidates[0].name
    if project_wheel.is_dir():
        raise DependencySyncError(
            f"Wheel cache destination {project_wheel} is a directory; "
            "remove it and re-run."
        )
    if stage_dir is None and on_prepare is None and on_publish is None:
        # Reuse an identical cached wheel: copy2 preserves the staged
        # wheel's mode, so a second copy onto a read-only destination
        # would fail after an earlier pin already changed.
        identical = False
        if project_wheel.is_file():
            try:
                identical = project_wheel.read_bytes() == candidates[0].read_bytes()
            except OSError:
                identical = False
        if not identical:
            shutil.copy2(candidates[0], project_wheel)
    else:
        payload = candidates[0].read_bytes()
        if on_prepare is not None:
            on_prepare(project_wheel, payload)
        if stage_dir is not None:
            stage_dir.mkdir(parents=True, exist_ok=True)
            temporary_path = stage_dir / f"{secrets.token_hex(8)}-{project_wheel.name}"
        else:
            temporary_path = project_wheel.parent / (
                f".{project_wheel.name}.{secrets.token_hex(8)}.tmp"
            )
        try:
            with temporary_path.open("wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, project_wheel)
        except BaseException:
            temporary_path.unlink(missing_ok=True)
            raise
        if on_publish is not None:
            on_publish(project_wheel, payload)
    relative_wheel = os.path.relpath(project_wheel, start=dependency_base)
    return {"path": Path(relative_wheel).as_posix()}


def _build_module_path_dependency_value(
    module_name: str,
    relative_install_path: str,
    module_options: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Build the project path-dependency entry for an embedded module."""
    dependency_value: dict[str, Any] = {
        "path": f"./{relative_install_path}",
        "develop": True,
    }

    if module_name == "storage":
        backend = str((module_options or {}).get("backend", "local")).strip().lower()
        if backend in _STORAGE_CLOUD_BACKENDS:
            dependency_value["extras"] = [_STORAGE_CLOUD_EXTRA]

    return dependency_value


def _iter_required_dependency_names(
    module_name: str,
    manifest_dependencies: list[str],
    module_options: Mapping[str, Any] | None,
) -> list[str]:
    """Resolve manifest dependency requirements to project dependency keys."""
    dependency_names: list[str] = []
    for requirement in manifest_dependencies:
        dependency_name = _extract_dependency_name(requirement, module_name)
        if _should_skip_manifest_dependency(
            module_name, dependency_name, module_options
        ):
            continue
        dependency_names.append(dependency_name)
    return dependency_names
