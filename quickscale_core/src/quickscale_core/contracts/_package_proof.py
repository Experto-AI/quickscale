"""Effective-pin proof for generated-project contract package steps.

A ``package`` step changes no project file: the fix ships inside the
lockstep packages, so its proof is the project's effective pin state.
For each of ``quickscale-core`` and ``quickscale-ui`` the proof requires
three agreeing sources: the declared version bounds in ``pyproject.toml``,
the resolved version in ``poetry.lock``, and the installed distribution
metadata in the project's own environment.  Each effective version must
lie inside the declared bounds, meet the step's ``package_minimum``, and
agree with the other source; a missing, mismatched, or downgraded source
leaves the proof unsatisfied without touching recorded step ids.  Versions
are dotted numeric only: a post/pre-release suffix fails closed as
unverifiable rather than being approximated.  The
public adoption-check facade re-exports these names from this defining
module (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from quickscale_core.manifest.schema import ProjectContractStep
from quickscale_core.utils.poetry_env import isolated_project_env, project_python
from quickscale_core.utils.regular_file import (
    ProjectInputError,
    read_regular_bytes,
)

from ._adoption_modes import (
    VersionRange,
    dependency_range,
    exact_version_range,
    parsed_version_tuple,
    range_admits_at_least,
    range_contains,
)

_CORE_DEPENDENCY_NAME = "quickscale-core"
_UI_DEPENDENCY_NAME = "quickscale-ui"
_PACKAGE_DISTRIBUTIONS = (_CORE_DEPENDENCY_NAME, _UI_DEPENDENCY_NAME)
_DEPENDENCY_VERSION_RE = re.compile(r"(\d+(?:\.\d+)*)")
_SOURCE_VERSION_RE = re.compile(r"""__version__\s*=\s*["']([^"']+)["']""")
_LOWER_BOUND_PREFIXES = (">=", ">", "==", "^", "~")


def _version_tuple(version: str) -> tuple[int, int, int] | None:
    """Parse a dotted version into a padded three-part tuple, or ``None``."""
    match = _DEPENDENCY_VERSION_RE.match(version.strip())
    if match is None:
        return None
    parts = [int(part) for part in match.group(1).split(".")]
    while len(parts) < 3:
        parts.append(0)
    return parts[0], parts[1], parts[2]


def _pin_floor(spec: str) -> str | None:
    """Return the lowest version a Poetry version string admits, or ``None``.

    Only a lower bound is a floor: ``>=0.90.0,<0.91.0``, ``^0.90.0``,
    ``~0.90``, and a bare ``0.90.0`` all floor at 0.90.0, while an upper bound
    alone or a wildcard proves nothing.  The highest lower bound wins, so a
    pin with several floors never understates the declared version.
    """
    floors: list[tuple[int, int, int]] = []
    for clause in spec.split(","):
        clause = clause.strip()
        if not clause or clause.startswith(("!=", "<")):
            continue
        if clause.startswith(_LOWER_BOUND_PREFIXES):
            match = _DEPENDENCY_VERSION_RE.search(clause)
        elif _DEPENDENCY_VERSION_RE.fullmatch(clause):
            match = _DEPENDENCY_VERSION_RE.fullmatch(clause)
        else:
            match = None
        if match is None:
            continue
        parsed = _version_tuple(match.group(1))
        if parsed is not None:
            floors.append(parsed)
    if not floors:
        return None
    floor = max(floors)
    return ".".join(str(part) for part in floor)


def _read_toml(path: Path) -> dict[str, object] | None:
    """Return the TOML document at *path*, or ``None`` when unreadable."""
    try:
        payload = read_regular_bytes(path)
    except ProjectInputError:
        return None
    if payload is None:
        return None
    try:
        data = tomllib.loads(payload.decode("utf-8"))
    except UnicodeDecodeError, tomllib.TOMLDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _wheel_version(wheel_path: Path) -> str | None:
    """Return the version component of a wheel filename, or ``None``."""
    parts = wheel_path.name.split("-")
    if len(parts) < 2 or _version_tuple(parts[1]) is None:
        return None
    return parts[1]


def _source_version(source_path: Path, dependency_name: str) -> str | None:
    """Return a local source tree's version for *dependency_name*, or ``None``."""
    package = dependency_name.replace("-", "_")
    candidates = (
        source_path / "version.py",
        source_path / "_version.py",
        source_path / package / "version.py",
        source_path / package / "_version.py",
        source_path / "src" / package / "version.py",
        source_path / "src" / package / "_version.py",
    )
    for candidate in candidates:
        try:
            payload = read_regular_bytes(candidate)
        except ProjectInputError:
            continue
        if payload is None:
            continue
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError:
            continue
        match = _SOURCE_VERSION_RE.search(text)
        if match is not None:
            return match.group(1)
    data = _read_toml(source_path / "pyproject.toml")
    if data is not None:
        tool = data.get("tool")
        poetry = tool.get("poetry") if isinstance(tool, dict) else None
        version = poetry.get("version") if isinstance(poetry, dict) else None
        if not isinstance(version, str) or not version:
            project = data.get("project")
            version = project.get("version") if isinstance(project, dict) else None
        if isinstance(version, str) and parsed_version_tuple(version) is not None:
            return version
    return None


def _declared_dependencies(project_path: Path) -> dict[str, object] | None:
    """Return the project's declared Poetry dependency table, or ``None``."""
    data = _read_toml(project_path / "pyproject.toml")
    if data is None:
        return None
    tool = data.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
    return dependencies if isinstance(dependencies, dict) else None


def declared_core_version(project_path: Path) -> str | None:
    """Return the project's declared ``quickscale-core`` pin floor.

    The generated project declares one bounded lockstep pin in
    ``pyproject.toml``.  A local wheel or source path is read for its
    version.  A missing, malformed, or floorless pin returns ``None``, so an
    unverifiable dependency never satisfies a package step.  This names the
    declared floor only; effective package proof is
    :func:`package_step_satisfied`.
    """
    dependencies = _declared_dependencies(project_path)
    if dependencies is None:
        return None
    declared = dependencies.get(_CORE_DEPENDENCY_NAME)
    if isinstance(declared, str):
        return _pin_floor(declared)
    if isinstance(declared, dict):
        path_value = declared.get("path")
        if not isinstance(path_value, str) or not path_value:
            return None
        dependency_path = Path(path_value)
        if not dependency_path.is_absolute():
            dependency_path = project_path / dependency_path
        if dependency_path.suffix.lower() == ".whl":
            return _wheel_version(dependency_path)
        return _source_version(dependency_path, _CORE_DEPENDENCY_NAME)
    return None


@dataclass(frozen=True)
class _DistributionEvidence:
    """One distribution's declared, locked, and installed versions."""

    name: str
    declared_range: VersionRange | None
    declared_problem: str | None
    lock_versions: tuple[str, ...]
    installed_version: str | None


@dataclass(frozen=True)
class _ProofSnapshot:
    """The three-source evidence for both lockstep distributions."""

    distributions: tuple[_DistributionEvidence, ...]
    lock_problem: str | None
    installed_problem: str | None


def _normalized_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _declared_range(
    name: str,
    value: object,
    project_path: Path,
) -> tuple[VersionRange | None, str | None]:
    """Return one dependency's declared range, or why it has none."""
    version_range, problem = dependency_range(value)
    if version_range is not None:
        return version_range, None
    if isinstance(value, dict):
        path_value = value.get("path")
        if isinstance(path_value, str) and path_value:
            dependency_path = Path(path_value)
            if not dependency_path.is_absolute():
                dependency_path = project_path / dependency_path
            if dependency_path.suffix.lower() != ".whl":
                source_version = _source_version(dependency_path, name)
                if source_version is not None:
                    exact = exact_version_range(source_version)
                    if exact is not None:
                        return exact, None
    return None, problem or f"{name!r} declares no usable version range"


def _locked_versions(
    project_path: Path,
) -> tuple[dict[str, tuple[str, ...]], str | None]:
    """Return resolved ``poetry.lock`` versions by distribution, or a problem."""
    data = _read_toml(project_path / "poetry.lock")
    if data is None:
        return {}, (
            "poetry.lock is missing or unreadable, so the resolved "
            "quickscale-core and quickscale-ui versions cannot be verified"
        )
    packages = data.get("package")
    if not isinstance(packages, list):
        return {}, "poetry.lock declares no resolved packages"
    versions: dict[str, list[str]] = {}
    for package in packages:
        if not isinstance(package, dict):
            continue
        name = package.get("name")
        version = package.get("version")
        if isinstance(name, str) and isinstance(version, str) and version:
            versions.setdefault(_normalized_name(name), []).append(version)
    return {name: tuple(found) for name, found in versions.items()}, None


def _installed_versions(
    project_path: Path,
) -> tuple[dict[str, str | None], str | None]:
    """Return versions installed in the project environment, or a problem.

    The query runs in the project's own interpreter (see
    :func:`quickscale_core.utils.poetry_env.project_python`), never the
    caller's, so a maintainer environment cannot prove a generated
    project's pin.  No interpreter, a broken probe, or malformed output
    fails closed with a problem instead of a guess.
    """
    python = project_python(project_path)
    if python is None:
        return {}, (
            "the project environment has no measurable interpreter, so "
            "installed quickscale-core and quickscale-ui versions cannot "
            "be verified"
        )
    script = (
        "import importlib.metadata as metadata, json\n"
        "names = ['quickscale-core', 'quickscale-ui']\n"
        "out = {}\n"
        "for name in names:\n"
        "    try:\n"
        "        out[name] = metadata.version(name)\n"
        "    except metadata.PackageNotFoundError:\n"
        "        out[name] = None\n"
        "print(json.dumps(out))\n"
    )
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [str(python), "-c", script],
            cwd=project_path,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            env=isolated_project_env(),
        )
    except OSError, subprocess.TimeoutExpired:
        return {}, (
            "the project environment could not be queried for installed "
            "quickscale-core and quickscale-ui versions"
        )
    if result.returncode != 0:
        return {}, (
            "the project environment could not be queried for installed "
            "quickscale-core and quickscale-ui versions"
        )
    try:
        decoded = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {}, "the installed-version probe returned unreadable output"
    if not isinstance(decoded, dict):
        return {}, "the installed-version probe returned unreadable output"
    versions: dict[str, str | None] = {}
    for name in _PACKAGE_DISTRIBUTIONS:
        value = decoded.get(name)
        versions[name] = value if isinstance(value, str) and value else None
    return versions, None


def _declared_evidence(
    project_path: Path,
) -> tuple[tuple[str, VersionRange | None, str | None], ...]:
    """Return each distribution's declared range and why it may be unusable."""
    dependencies = _declared_dependencies(project_path)
    evidence: list[tuple[str, VersionRange | None, str | None]] = []
    for name in _PACKAGE_DISTRIBUTIONS:
        if dependencies is None:
            evidence.append(
                (
                    name,
                    None,
                    "pyproject.toml is missing or declares no "
                    "[tool.poetry.dependencies] table",
                )
            )
        elif name not in dependencies:
            evidence.append(
                (name, None, f"pyproject.toml declares no {name!r} dependency")
            )
        else:
            version_range, problem = _declared_range(
                name, dependencies[name], project_path
            )
            evidence.append((name, version_range, problem))
    return tuple(evidence)


def _effective_snapshot(project_path: Path) -> _ProofSnapshot:
    """Probe the declared, locked, and installed evidence once."""
    locked, lock_problem = _locked_versions(project_path)
    installed, installed_problem = _installed_versions(project_path)
    distributions = tuple(
        _DistributionEvidence(
            name=name,
            declared_range=version_range,
            declared_problem=problem,
            lock_versions=locked.get(_normalized_name(name), ()),
            installed_version=installed.get(name),
        )
        for name, version_range, problem in _declared_evidence(project_path)
    )
    return _ProofSnapshot(
        distributions=distributions,
        lock_problem=lock_problem,
        installed_problem=installed_problem,
    )


def _padded_pair(
    first: tuple[int, ...], second: tuple[int, ...]
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    width = max(len(first), len(second), 3)
    return (
        first + (0,) * (width - len(first)),
        second + (0,) * (width - len(second)),
    )


def _declared_problems(
    step: ProjectContractStep,
    declared: tuple[tuple[str, VersionRange | None, str | None], ...],
    *,
    pending_dependencies: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return why the declared bounds alone do not admit *step*.

    A distribution the pending dependency sync may still add (named in
    *pending_dependencies* and absent from the declared table) is not a
    problem: the sync writes its pin before the recording proof runs,
    exactly as a deferred manual lockstep target is re-verified after
    its write.  A declared range that excludes the minimum is never
    deferred.
    """
    if step.package_minimum is None:
        return ("the step declares no package_minimum",)
    minimum = parsed_version_tuple(step.package_minimum)
    if minimum is None:
        return (f"package_minimum {step.package_minimum!r} is not a version",)
    pending = set(pending_dependencies)
    problems: list[str] = []
    for name, version_range, problem in declared:
        if version_range is None:
            if name in pending and str(problem).startswith(
                f"pyproject.toml declares no {name!r}"
            ):
                continue
            problems.append(str(problem))
        elif not range_admits_at_least(version_range, minimum):
            problems.append(
                f"{name} declared bounds do not admit {step.package_minimum}"
            )
    return tuple(problems)


def _locked_problems(
    evidence: _DistributionEvidence,
    snapshot: _ProofSnapshot,
    minimum: tuple[int, ...],
    package_minimum: str,
) -> tuple[list[str], tuple[int, ...] | None]:
    """Return why one distribution's locked version does not prove a step."""
    problems: list[str] = []
    if snapshot.lock_problem is not None:
        return problems, None
    name = evidence.name
    if not evidence.lock_versions:
        return [f"{name} has no resolved poetry.lock entry"], None
    if len(set(evidence.lock_versions)) != 1:
        versions = ", ".join(evidence.lock_versions)
        return [f"{name} resolves to multiple poetry.lock versions ({versions})"], None
    locked_version = evidence.lock_versions[0]
    locked_tuple = parsed_version_tuple(locked_version)
    if locked_tuple is None:
        return [f"{name} locked version {locked_version!r} is not a version"], None
    if evidence.declared_range is not None and not range_contains(
        evidence.declared_range, locked_tuple
    ):
        problems.append(
            f"{name} locked version {locked_version} lies outside the declared bounds"
        )
    locked_padded, minimum_padded = _padded_pair(locked_tuple, minimum)
    if locked_padded < minimum_padded:
        problems.append(
            f"{name} locked version {locked_version} is below "
            f"package_minimum {package_minimum}"
        )
    return problems, locked_tuple


def _installed_problems(
    evidence: _DistributionEvidence,
    snapshot: _ProofSnapshot,
    minimum: tuple[int, ...],
    package_minimum: str,
    locked_tuple: tuple[int, ...] | None,
) -> list[str]:
    """Return why one distribution's installed version does not prove a step."""
    problems: list[str] = []
    if snapshot.installed_problem is not None:
        return problems
    name = evidence.name
    if evidence.installed_version is None:
        return [f"{name} is not installed in the project environment"]
    installed_tuple = parsed_version_tuple(evidence.installed_version)
    if installed_tuple is None:
        return [
            f"{name} installed version {evidence.installed_version!r} is not a version"
        ]
    if evidence.declared_range is not None and not range_contains(
        evidence.declared_range, installed_tuple
    ):
        problems.append(
            f"{name} installed version {evidence.installed_version} lies "
            "outside the declared bounds"
        )
    installed_padded, minimum_padded = _padded_pair(installed_tuple, minimum)
    if installed_padded < minimum_padded:
        problems.append(
            f"{name} installed version {evidence.installed_version} is below "
            f"package_minimum {package_minimum}"
        )
    if locked_tuple is not None:
        locked_padded, installed_padded = _padded_pair(locked_tuple, installed_tuple)
        if locked_padded != installed_padded:
            problems.append(
                f"{name} installed version {evidence.installed_version} does not "
                f"match locked version {evidence.lock_versions[0]}"
            )
    return problems


def _proof_problems(
    step: ProjectContractStep,
    snapshot: _ProofSnapshot,
) -> tuple[str, ...]:
    """Return every reason the effective sources do not prove *step*."""
    if step.step_class != "package":
        return (f"step class {step.step_class!r} is not package",)
    if step.package_minimum is None:
        return ("the step declares no package_minimum",)
    minimum = parsed_version_tuple(step.package_minimum)
    if minimum is None:
        return (f"package_minimum {step.package_minimum!r} is not a version",)
    problems: list[str] = []
    if snapshot.lock_problem is not None:
        problems.append(snapshot.lock_problem)
    if snapshot.installed_problem is not None:
        problems.append(snapshot.installed_problem)
    for evidence in snapshot.distributions:
        if evidence.declared_range is None:
            problems.append(str(evidence.declared_problem))
        elif not range_admits_at_least(evidence.declared_range, minimum):
            problems.append(
                f"{evidence.name} declared bounds do not admit {step.package_minimum}"
            )
        locked_problems, locked_tuple = _locked_problems(
            evidence, snapshot, minimum, step.package_minimum
        )
        problems.extend(locked_problems)
        problems.extend(
            _installed_problems(
                evidence, snapshot, minimum, step.package_minimum, locked_tuple
            )
        )
    return tuple(problems)


def package_step_satisfied(step: ProjectContractStep, project_path: Path) -> bool:
    """Return whether the effective pin state proves a package-only step.

    Both lockstep distributions must be declared, locked, and installed
    at versions inside their declared bounds, at or after the step's
    ``package_minimum``, with lock and installed versions agreeing.  A
    step of any other class, or without a declared minimum, proves
    nothing.
    """
    if step.step_class != "package" or step.package_minimum is None:
        return False
    return not _proof_problems(step, _effective_snapshot(project_path))


def package_step_proof_problems(
    step: ProjectContractStep, project_path: Path
) -> tuple[str, ...]:
    """Return every reason the effective pin state does not prove *step*."""
    return _proof_problems(step, _effective_snapshot(project_path))


def package_proof_problems_by_id(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
) -> dict[str, tuple[str, ...]]:
    """Return each package step's effective-proof problems, probing once."""
    snapshot = _effective_snapshot(project_path)
    return {
        step.id: problems
        for step in steps
        if step.step_class == "package"
        and (problems := _proof_problems(step, snapshot))
    }


def satisfied_package_step_ids(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
) -> tuple[str, ...]:
    """Return the package-only steps the effective pin state proves."""
    snapshot = _effective_snapshot(project_path)
    return tuple(
        step.id
        for step in steps
        if step.step_class == "package" and not _proof_problems(step, snapshot)
    )


def declared_package_step_satisfied(
    step: ProjectContractStep,
    project_path: Path,
    *,
    pending_dependencies: Iterable[str] = (),
) -> bool:
    """Return whether both declared lockstep bounds admit a package step.

    This is the preflight question — can the declared pins carry the
    step once the run syncs and installs them — not the recording proof,
    which additionally requires the resolved lock and installed
    distributions to agree (see :func:`package_step_satisfied`).  A
    distribution *pending_dependencies* names may be absent here when
    the pending sync will add its pin.
    """
    if step.step_class != "package" or step.package_minimum is None:
        return False
    return not _declared_problems(
        step,
        _declared_evidence(project_path),
        pending_dependencies=pending_dependencies,
    )


def satisfied_declared_package_step_ids(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    pending_dependencies: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return the package-only steps both declared lockstep bounds admit."""
    declared = _declared_evidence(project_path)
    pending = tuple(pending_dependencies)
    return tuple(
        step.id
        for step in steps
        if step.step_class == "package"
        and not _declared_problems(step, declared, pending_dependencies=pending)
    )


def recorded_package_proof_problems(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    adopted_steps: Iterable[str] = (),
) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Return recorded package steps whose current effective proof fails.

    Each entry pairs a recorded step id with every reason its declared,
    locked, or installed evidence no longer proves it.  Recorded ids are
    reported, never removed: the ledger keeps the history and the caller
    decides how to surface the drift.
    """
    adopted = set(adopted_steps)
    recorded = [
        step for step in steps if step.step_class == "package" and step.id in adopted
    ]
    if not recorded:
        return ()
    snapshot = _effective_snapshot(project_path)
    return tuple(
        (step.id, problems)
        for step in recorded
        if (problems := _proof_problems(step, snapshot))
    )
