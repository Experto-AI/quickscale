#!/usr/bin/env python3
"""
Shared E2E wheel-build input inventory (SA548).

The E2E wheel build consumes a derived set of repository inputs: ``VERSION``,
the root and declared package READMEs, the workspace roster and its registry,
the core build and shared-preparation helpers, the materializer the core build
declares, every module manifest, and each release package's source tree and
``pyproject.toml``.  The generator projects this inventory into the generated
E2E path allowlist and the parity checker proves the projection covers it, so a
roster or build-declaration change reaches the workflow without a second hand
list.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

#: Files the E2E wheel build reads directly, plus the roster it derives from.
E2E_WHEEL_BUILD_FILES: tuple[str, ...] = (
    "VERSION",
    "README.md",
    "scripts/workspace_packages.py",
    "scripts/gate_registry.json",
    "scripts/build_core_wheel.sh",
    "scripts/prepare_publish.py",
    "scripts/_prepare_publish_toml.py",
)

#: Every module manifest is materialized into the built core wheel.
E2E_WHEEL_MODULE_MANIFEST_GLOB: str = "quickscale_modules/*/module.yml"

#: The core build owns the materializer path; this reads its declaration.
E2E_MATERIALIZER_DECLARATION_RE: re.Pattern[str] = re.compile(
    r'materializer="\$ROOT/(?P<path>[^"]+)"'
)


def e2e_materializer_path(repo_root: Path = ROOT) -> str:
    """
    Return the bundled-manifest materializer path the core build declares.

    ``build_core_wheel.sh`` owns the only core build, so its declaration is the
    authoritative source for the materializer the E2E build consumes. A
    missing declaration is a configuration error, not a silently empty input.
    """
    build_script = repo_root / "scripts" / "build_core_wheel.sh"
    try:
        text = build_script.read_text(encoding="utf-8")
    except OSError as error:
        raise ValueError(f"cannot read {build_script}: {error}") from error
    match = E2E_MATERIALIZER_DECLARATION_RE.search(text)
    if match is None:
        raise ValueError(
            "scripts/build_core_wheel.sh does not declare the bundled-manifest materializer"
        )
    return match.group("path")


def declared_package_readme(package: Any, repo_root: Path) -> str | None:
    """Return the README path the package's own pyproject declares."""
    pyproject = repo_root / package.name / "pyproject.toml"
    try:
        with pyproject.open("rb") as handle:
            data = tomllib.load(handle)
    except OSError, tomllib.TOMLDecodeError:
        return None
    readme: object = None
    project = data.get("project")
    if isinstance(project, dict):
        readme = project.get("readme")
    tool = data.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    if not isinstance(readme, str) and isinstance(poetry, dict):
        readme = poetry.get("readme")
    if not isinstance(readme, str):
        return None
    try:
        return (pyproject.parent / readme).resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return None


def e2e_wheel_build_inputs(registry_path: Path, repo_root: Path = ROOT) -> tuple[str, ...]:
    """
    Return every file the E2E wheel build reads from the repository.

    ``e2e.yml`` reads ``VERSION``, copies ``README.md``, copies its package
    list from ``workspace_packages.py``, and stages metadata through
    ``prepare_publish.py``, which reads the roster in ``gate_registry.json``.
    The core wheel routes through ``build_core_wheel.sh``, whose declared
    materializer step reads every ``quickscale_modules/*/module.yml``; each
    release package contributes its source tree, its declared README and its
    ``pyproject.toml``.  A package with no ``release_order`` is not built, so
    it contributes no input.
    """
    import workspace_packages

    packages = workspace_packages.release_packages(workspace_packages.load_packages(registry_path))
    sources = tuple(f"{package.source}/**" for package in packages)
    readmes = tuple(
        readme
        for package in packages
        if (readme := declared_package_readme(package, repo_root)) is not None
    )
    poetry_configs = (
        *(f"{package.name}/poetry.toml" for package in packages),
        "poetry.toml",
    )
    return (
        *E2E_WHEEL_BUILD_FILES,
        e2e_materializer_path(repo_root),
        E2E_WHEEL_MODULE_MANIFEST_GLOB,
        *sources,
        *readmes,
        *(f"{package.name}/pyproject.toml" for package in packages),
        *poetry_configs,
    )


def e2e_expected_module_manifests(repo_root: Path = ROOT) -> tuple[str, ...]:
    """Return the manifest every shipped module directory must provide."""
    modules_root = repo_root / "quickscale_modules"
    return tuple(
        sorted(
            f"quickscale_modules/{path.name}/module.yml"
            for path in modules_root.iterdir()
            if path.is_dir()
        )
    )


def e2e_missing_wheel_build_inputs(registry_path: Path, repo_root: Path = ROOT) -> list[str]:
    """
    Return derived wheel-build inputs that are absent from *repo_root*.

    The inventory is a declaration, not a filesystem fact: a renamed or removed
    helper, a missing package ``pyproject.toml``, a module directory without its
    manifest or an empty module tree must be reported here so the parity check
    fails instead of silently watching a path nothing builds from.
    """
    data = json.loads(registry_path.read_text(encoding="utf-8"))
    packages = data.get("packages")
    if not isinstance(packages, dict) or not isinstance(packages.get("roots"), list):
        return []
    missing: list[str] = []
    for path in e2e_wheel_build_inputs(registry_path, repo_root):
        # Poetry configuration is optional: Poetry supplies defaults when a
        # package or the root has no poetry.toml.
        if path == "poetry.toml" or path.endswith("/poetry.toml"):
            continue
        if path == E2E_WHEEL_MODULE_MANIFEST_GLOB:
            manifests = e2e_expected_module_manifests(repo_root)
            if not manifests:
                missing.append(path)
            missing.extend(
                manifest for manifest in manifests if not (repo_root / manifest).is_file()
            )
            continue
        if path.endswith("/**"):
            if not (repo_root / path[:-3]).is_dir():
                missing.append(path)
            continue
        if not (repo_root / path).is_file():
            missing.append(path)
    return missing


def github_paths_match(path: str, pattern: str) -> bool:
    """Match one path against a GitHub Actions path-filter pattern."""
    parts: list[str] = ["^"]
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "*":
            if pattern.startswith("**", index):
                parts.append(".*")
                index += 2
                continue
            parts.append("[^/]*")
        elif char == "?":
            parts.append("[^/]")
        else:
            parts.append(re.escape(char))
        index += 1
    parts.append("$")
    return re.match("".join(parts), path) is not None


def e2e_coverage_samples(path: str) -> tuple[str, ...]:
    """
    Return concrete paths a declared input must cover under GitHub semantics.

    A recursive source declaration is sampled at several depths so a narrower
    single-level glob such as ``src/*/*.py`` cannot pass by matching one
    synthetic file while missing a real nested source file.
    """
    if path.endswith("/**"):
        root = path[:-3]
        return (
            f"{root}/sample.py",
            f"{root}/nested/sample.py",
            f"{root}/deep/nested/sample.py",
        )
    return (path,)
