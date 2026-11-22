"""
Sdist inspection helpers for the release-candidate checker.

The release-candidate CLI owns the manifest and bundle flow; this module owns
the supported Poetry sdist contract: one `<distribution>-<version>/` root,
`PKG-INFO`, `pyproject.toml`, declared readmes, package sources, bundled core
manifests, entry-point modules, and coordinated dependency ranges.  Keeping
the archive checks here keeps each module inside the repository's quality
thresholds and gives one owner for every sdist rule.
"""

from __future__ import annotations

import tarfile
import tomllib
from email.parser import BytesParser
from email.policy import compat32
from pathlib import Path
from typing import Any

import workspace_packages
from _release_metadata import (
    SDIST_SUFFIX,
    InspectionError,
    declared_coordinated_dependencies,
    declared_violations,
    parse_released_version,
    requirement_violations,
    source_specifier,
)
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

SDIST_METADATA_FILE: str = "PKG-INFO"
SDIST_PROJECT_FILE: str = "pyproject.toml"


def sdist_members(sdist: Path) -> tuple[str, bytes, bytes, dict[str, bytes]]:
    """
    Return the sdist root, ``PKG-INFO``, ``pyproject.toml`` and all member names.

    A supported Poetry sdist carries metadata, build configuration and every
    declared build input under one ``<distribution>-<version>/`` root.  A
    metadata-only archive is refused: clients cannot build it even though its
    metadata parses.
    """
    expected_root = sdist.name.removesuffix(SDIST_SUFFIX)
    try:
        with tarfile.open(sdist, "r:gz") as archive:
            roots: dict[str, dict[str, bytes]] = {}
            for member in archive.getmembers():
                name = member.name.rstrip("/")
                if not name:
                    continue
                if name == expected_root and member.isdir():
                    continue
                parts = name.split("/")
                if len(parts) < 2 or parts[0] != expected_root or ".." in parts:
                    raise InspectionError(
                        f"{sdist.name}: unsafe or out-of-root member {member.name!r}"
                    )
                if not member.isfile():
                    continue
                extracted = archive.extractfile(member)
                if extracted is None:
                    raise InspectionError(f"cannot read {member.name} from {sdist.name}")
                roots.setdefault(parts[0], {})["/".join(parts[1:])] = extracted.read()
    except (OSError, tarfile.TarError) as exc:
        raise InspectionError(f"cannot read sdist {sdist}: {exc}") from exc
    if len(roots) != 1:
        raise InspectionError(
            f"expected one <distribution>-<version>/ root in {sdist.name}, found {len(roots)}"
        )
    root, members = next(iter(roots.items()))
    missing = [
        file_name
        for file_name in (SDIST_METADATA_FILE, SDIST_PROJECT_FILE)
        if file_name not in members
    ]
    if missing:
        raise InspectionError(f"{sdist.name}: missing {', '.join(missing)} under {root}/")
    return root, members[SDIST_METADATA_FILE], members[SDIST_PROJECT_FILE], members


def archived_readme_paths(document: dict[str, Any]) -> list[str]:
    """Return the readme paths an archived pyproject declares."""
    paths: list[str] = []
    project = document.get("project")
    if isinstance(project, dict):
        readme = project.get("readme")
        if isinstance(readme, str):
            paths.append(readme)
        elif isinstance(readme, dict) and isinstance(readme.get("file"), str):
            paths.append(readme["file"])
    tool = document.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    if isinstance(poetry, dict):
        readme = poetry.get("readme")
        if isinstance(readme, str):
            paths.append(readme)
    return paths


def archived_version(document: dict[str, Any]) -> str | None:
    """Return the version an archived pyproject declares, if any."""
    project = document.get("project")
    if isinstance(project, dict) and isinstance(project.get("version"), str):
        return project["version"]
    tool = document.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    if isinstance(poetry, dict) and isinstance(poetry.get("version"), str):
        return poetry["version"]
    return None


def archived_build_violations(
    sdist: Path, document: dict[str, Any], members: dict[str, bytes], version: str
) -> list[str]:
    """Return build-configuration violations for one archived pyproject."""
    violations: list[str] = []
    build_system = document.get("build-system")
    if not isinstance(build_system, dict):
        violations.append(f"{sdist.name}: pyproject.toml has no [build-system]")
    else:
        backend = build_system.get("build-backend")
        if backend != "poetry.core.masonry.api":
            violations.append(
                f"{sdist.name}: unsupported build backend {backend!r}; "
                "the supported sdist uses poetry.core.masonry.api"
            )
        requires = build_system.get("requires")
        requirements: list[Requirement] = []
        if isinstance(requires, list):
            for raw in requires:
                if not isinstance(raw, str):
                    continue
                try:
                    requirements.append(Requirement(raw))
                except InvalidRequirement:
                    continue
        names = [canonicalize_name(requirement.name) for requirement in requirements]
        if names != ["poetry-core"] or len(requirements) != 1:
            violations.append(f"{sdist.name}: [build-system].requires must name only poetry-core")
        elif requirements[0].marker is not None:
            violations.append(f"{sdist.name}: [build-system].requires must be unconditional")
        elif not requirements[0].specifier:
            violations.append(
                f"{sdist.name}: [build-system].requires needs a poetry-core version range"
            )
    project_version = archived_version(document)
    if project_version != version:
        violations.append(
            f"{sdist.name}: archived project version {project_version or '(missing)'} "
            f"!= released {version}"
        )
    for readme in archived_readme_paths(document):
        normalized = readme.replace("\\", "/")
        parts = normalized.split("/")
        if not normalized or normalized.startswith("/") or ".." in parts:
            violations.append(f"{sdist.name}: unsafe readme path {readme!r}")
            continue
        if normalized not in members:
            violations.append(
                f"{sdist.name}: declared readme {readme!r} is missing from the archive"
            )
    return violations


def archived_dependencies(document: dict[str, Any]) -> dict[str, Any]:
    """Return an archived pyproject's coordinated-dependency table by canonical name."""
    tool = document.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    if not isinstance(poetry, dict):
        return {}
    dependencies = poetry.get("dependencies")
    if not isinstance(dependencies, dict):
        return {}
    return {canonicalize_name(name): value for name, value in dependencies.items()}


def missing_source_violations(
    repo_root: Path,
    sdist: Path,
    package: workspace_packages.Package,
    members: dict[str, bytes],
) -> list[str]:
    """Return violations for source packages the archive omits."""
    source_root = repo_root / package.source
    if not source_root.is_dir():
        return []
    violations: list[str] = []
    for child in sorted(source_root.iterdir()):
        if not child.is_dir():
            continue
        prefix = f"src/{child.name}/"
        if not any(name.startswith(prefix) and name.endswith(".py") for name in members):
            violations.append(f"{sdist.name}: package source {prefix} is missing")
    return violations


def core_manifest_violations(
    repo_root: Path,
    sdist: Path,
    package: workspace_packages.Package,
    members: dict[str, bytes],
) -> list[str]:
    """Return violations for the core wheel's required bundled manifests."""
    if package.name != "quickscale_core":
        return []
    modules_root = repo_root / "quickscale_modules"
    if not modules_root.is_dir():
        return []
    expected = {
        module_dir.name: (module_dir / "module.yml").read_bytes()
        for module_dir in modules_root.iterdir()
        if (module_dir / "module.yml").is_file()
    }
    if not expected:
        return []
    prefix = "src/quickscale_core/data/manifests/"
    violations: list[str] = []
    for module, content in expected.items():
        relative = f"{prefix}{module}/module.yml"
        if relative not in members:
            violations.append(f"{sdist.name}: bundled manifest {relative} is missing")
        elif members[relative] != content:
            violations.append(f"{sdist.name}: bundled manifest {relative} is stale")
    archived_modules = {
        name[len(prefix) :].split("/", 1)[0]
        for name in members
        if name.startswith(prefix) and name.endswith("/module.yml")
    }
    for extra in sorted(archived_modules - set(expected)):
        violations.append(f"{sdist.name}: unexpected bundled manifest for {extra}")
    return violations


def _string_map(value: Any) -> dict[str, str]:
    """Return the string-to-string entries of *value*."""
    if not isinstance(value, dict):
        return {}
    return {
        name: target
        for name, target in value.items()
        if isinstance(name, str) and isinstance(target, str)
    }


def script_groups(document: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Return each declared script by effective group, name and target."""
    groups: dict[str, dict[str, str]] = {"console": {}, "gui": {}}
    project = document.get("project")
    if isinstance(project, dict):
        groups["console"] = _string_map(project.get("scripts"))
        groups["gui"] = _string_map(project.get("gui-scripts"))
    tool = document.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    legacy = _string_map(poetry.get("scripts")) if isinstance(poetry, dict) else {}
    if not groups["console"]:
        # Poetry uses the legacy table only when [project.scripts] is empty.
        groups["console"] = legacy
    return groups


def entry_point_violations(
    repo_root: Path,
    sdist: Path,
    document: dict[str, Any],
    package: workspace_packages.Package,
    members: dict[str, bytes],
) -> list[str]:
    """Return violations for changed or unbuildable console scripts."""
    expected: dict[str, dict[str, str]] = {"console": {}, "gui": {}}
    source_project = repo_root / package.name / "pyproject.toml"
    if source_project.is_file():
        expected = script_groups(tomllib.loads(source_project.read_text(encoding="utf-8")))
    archived = script_groups(document)
    violations: list[str] = []
    for group in ("console", "gui"):
        for name, target in sorted(expected[group].items()):
            if archived[group].get(name) != target:
                violations.append(
                    f"{sdist.name}: {group} entry-point declaration {name!r} is missing or changed"
                )
        for name in sorted(set(archived[group]) - set(expected[group])):
            violations.append(f"{sdist.name}: unexpected {group} entry-point declaration {name!r}")
    scripts = {**expected["console"], **expected["gui"], **archived["console"], **archived["gui"]}
    for name, value in sorted(scripts.items()):
        if ":" not in value:
            continue
        module = value.split(":", 1)[0].strip()
        if not module:
            continue
        relative = module.replace(".", "/")
        candidates = (f"src/{relative}.py", f"src/{relative}/__init__.py")
        if not any(candidate in members for candidate in candidates):
            violations.append(f"{sdist.name}: missing entry-point module {module!r} for {name!r}")
    return violations


def sdist_violations(
    repo_root: Path,
    sdist: Path,
    package: workspace_packages.Package,
    release_names: set[str],
    version: str,
) -> list[str]:
    """Return identity and coordinated-dependency violations for one sdist."""
    released = parse_released_version(version)
    expected_name = canonicalize_name(package.distribution)
    violations: list[str] = []
    root, pkg_info, pyproject_text, members = sdist_members(sdist)
    expected_root = sdist.name.removesuffix(SDIST_SUFFIX)
    if root != expected_root:
        violations.append(f"{sdist.name}: archive root {root} != {expected_root}")
    message = BytesParser(policy=compat32).parsebytes(pkg_info)
    metadata_name = canonicalize_name((message.get("Name") or "").strip())
    if metadata_name != expected_name:
        violations.append(
            f"{sdist.name}: metadata name {metadata_name or '(missing)'} "
            f"!= distribution {expected_name}"
        )
    metadata_version = (message.get("Version") or "").strip()
    if metadata_version != version:
        violations.append(
            f"{sdist.name}: metadata version {metadata_version or '(missing)'} "
            f"!= released {version}"
        )
    try:
        archived = tomllib.loads(pyproject_text.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        violations.append(f"{sdist.name}: pyproject.toml is unreadable: {exc}")
        archived = {}
    violations.extend(archived_build_violations(sdist, archived, members, version))
    violations.extend(missing_source_violations(repo_root, sdist, package, members))
    violations.extend(core_manifest_violations(repo_root, sdist, package, members))
    violations.extend(entry_point_violations(repo_root, sdist, archived, package, members))
    archived_deps = archived_dependencies(archived)
    declared = declared_coordinated_dependencies(repo_root, package, release_names, version)
    for dependency, expected in declared.items():
        value = archived_deps.get(dependency)
        if value is None:
            violations.append(
                f"{sdist.name}: archived pyproject.toml does not declare {dependency}"
            )
            continue
        if not isinstance(value, str):
            violations.append(f"{sdist.name}: archived {dependency} is not a version range")
            continue
        try:
            actual = source_specifier(value, dependency)
        except InspectionError as exc:
            violations.append(f"{sdist.name}: {exc}")
            continue
        if expected is not None and str(actual) != str(expected):
            violations.append(
                f"{sdist.name}: archived {dependency} range {actual} does not match "
                f"the declared policy {expected}"
            )
    range_violations, present = requirement_violations(
        sdist,
        message.get_all("Requires-Dist", []),
        release_names,
        released,
        version,
    )
    violations.extend(range_violations)
    violations.extend(declared_violations(sdist, declared, present))
    return violations
