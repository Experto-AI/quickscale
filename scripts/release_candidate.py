#!/usr/bin/env python3
"""
Write, verify and select from one coordinated-release candidate bundle.

A release candidate is the exact set of files a publisher may upload: one wheel
and one sdist for every coordinated-release distribution in the workspace
roster (``scripts/gate_registry.json``), plus a ``release-candidate.json``
manifest carrying each file's name, size and SHA-256 digest and a
``release-candidate.sha256`` file in ``sha256sum -c`` form.  The hosted build
job writes both; the install and release consumers verify the manifest, while
the two index publishers verify the checksum file and exact extracted inventory
before uploading, so a mutated or extra artifact fails closed instead of
reaching an index.

The dependency policy is shared with ``check_release_wheel_metadata.py``
through ``_release_metadata.py``: a coordinated sibling must be named by a
supported version range that admits the release, never by a path or direct
reference, and a range that differs from the source declaration is refused.
The wheel half is delegated to that checker; the sdist half applies the same
policy to ``PKG-INFO``, and ``verify --build-sdists`` checks the rebuilt
wheel's dependency ranges and console/GUI entry points against the source.

Usage:
    python scripts/release_candidate.py write --repo-root PATH [--dist-dir PATH]
        [--manifest PATH] [--version VERSION]
    python scripts/release_candidate.py verify --repo-root PATH [--dist-dir PATH]
        --manifest PATH [--version VERSION] [--build-sdists]
    python scripts/release_candidate.py check-sums --manifest PATH
    python scripts/release_candidate.py stage --manifest PATH --dist-dir PATH
        --distribution NAME --output PATH
    python scripts/release_candidate.py list --manifest PATH --dist-dir PATH
        --kind wheel|sdist [--distribution NAME]

``--dist-dir`` defaults to ``<REPO_ROOT>/dist``; ``write`` defaults the manifest
to ``<REPO_ROOT>/release-candidate.json``; ``--version`` defaults to the
trimmed ``<REPO_ROOT>/VERSION``.

Exit codes:
    0 - the candidate is complete and its artifacts verify
    1 - the file set, a digest, an artifact identity or coordinated metadata is
        invalid
    2 - the manifest, directory, roster, VERSION or an artifact could not be
        inspected (fail closed)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from email.parser import BytesParser
from email.policy import compat32
from importlib import metadata
from pathlib import Path
from typing import Any

import check_release_wheel_metadata
import workspace_packages
from _release_candidate_sdist import (
    rebuilt_entry_point_violations,
    script_groups,
    sdist_members,
    sdist_violations,
)
from _release_metadata import (
    SDIST_SUFFIX,
    WHEEL_SUFFIX,
    InspectionError,
    canonical_names,
    declared_coordinated_dependencies,
    declared_violations,
    parse_released_version,
    read_version,
    release_roster,
    requirement_violations,
    sdist_identity,
    wheel_identity,
    wheel_metadata,
)
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

MANIFEST_SCHEMA_VERSION: int = 1
MANIFEST_NAME: str = "release-candidate.json"
SUMS_NAME: str = "release-candidate.sha256"
WHEEL_KIND: str = "wheel"
SDIST_KIND: str = "sdist"
_SHA256_RE: re.Pattern[str] = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class CandidateFile:
    """One artifact entry in the candidate manifest."""

    name: str
    sha256: str
    size: int

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "sha256": self.sha256, "size": self.size}


def _artifact_kind(name: str) -> str | None:
    """Return the release-artifact kind implied by *name*, or ``None``."""
    if name.endswith(WHEEL_SUFFIX):
        return WHEEL_KIND
    if name.endswith(SDIST_SUFFIX):
        return SDIST_KIND
    return None


def _artifact_identity(path: Path, kind: str) -> tuple[str, str]:
    """Return the canonical distribution name and version of *path*."""
    if kind == WHEEL_KIND:
        return wheel_identity(path)
    return sdist_identity(path)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _dist_files(dist_dir: Path) -> list[Path]:
    """Return every regular file in *dist_dir*, refusing other node types."""
    if not dist_dir.is_dir():
        raise InspectionError(f"distribution directory not found: {dist_dir}")
    files: list[Path] = []
    for path in sorted(dist_dir.iterdir()):
        if path.is_symlink():
            raise InspectionError(f"distribution directory holds a symlink: {path}")
        if path.is_file():
            files.append(path)
        else:
            raise InspectionError(f"distribution directory holds a non-file entry: {path}")
    return files


def _release_inventory(
    repo_root: Path,
    dist_dir: Path,
    version: str,
) -> tuple[dict[str, dict[str, Path]], list[str]]:
    """
    Return one wheel and one sdist per release distribution, plus violations.

    The roster owns membership and order.  An artifact for an unregistered
    distribution, a second artifact for the same slot, a filename version that
    disagrees with the release, or a missing kind is a violation.
    """
    release = release_roster(repo_root)
    expected: dict[str, workspace_packages.Package] = {
        canonicalize_name(package.distribution): package for package in release
    }
    inventory: dict[str, dict[str, Path]] = {name: {} for name in expected}
    violations: list[str] = []
    for path in _dist_files(dist_dir):
        kind = _artifact_kind(path.name)
        if kind is None:
            violations.append(f"{path.name}: not a wheel or sdist")
            continue
        try:
            name, artifact_version = _artifact_identity(path, kind)
        except InspectionError as exc:
            violations.append(str(exc))
            continue
        if name not in expected:
            violations.append(f"{path.name}: distribution {name} is not in the release roster")
            continue
        expected_prefix = canonicalize_name(name).replace("-", "_") + "-"
        if not path.name.startswith(expected_prefix):
            violations.append(
                f"{path.name}: filename does not use Poetry's {expected_prefix} prefix"
            )
        if artifact_version != version:
            violations.append(
                f"{path.name}: filename version {artifact_version} != released {version}"
            )
        if kind in inventory[name]:
            violations.append(
                f"{path.name}: duplicate {kind} for {expected[name].distribution}; "
                f"already found {inventory[name][kind].name}"
            )
            continue
        inventory[name][kind] = path
    for name, package in expected.items():
        for kind in (WHEEL_KIND, SDIST_KIND):
            if kind not in inventory[name]:
                violations.append(f"no {kind} for release distribution {package.distribution}")
    return inventory, violations


def content_violations(
    repo_root: Path,
    dist_dir: Path,
    inventory: dict[str, dict[str, Path]],
    version: str,
) -> list[str]:
    """Return wheel and sdist metadata violations for the inventoried artifacts."""
    release = release_roster(repo_root)
    by_name = {canonicalize_name(package.distribution): package for package in release}
    release_names = canonical_names(release)
    violations = check_release_wheel_metadata.collect_release_violations(
        repo_root, dist_dir, version
    )
    for name, package in by_name.items():
        sdist = inventory.get(name, {}).get(SDIST_KIND)
        if sdist is None:
            continue
        try:
            violations.extend(sdist_violations(repo_root, sdist, package, release_names, version))
        except InspectionError as exc:
            violations.append(str(exc))
    return violations


def _manifest_payload(version: str, files: list[Path]) -> dict[str, Any]:
    """Return the canonical manifest document for *files* in the given order."""
    entries = [
        CandidateFile(name=path.name, sha256=_sha256(path), size=path.stat().st_size)
        for path in files
    ]
    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "version": version,
        "files": [entry.as_dict() for entry in entries],
    }


def _sums_text(entries: list[CandidateFile]) -> str:
    """Return the candidate's ``sha256sum -c`` compatible checksum manifest."""
    return "".join(f"{entry.sha256}  {entry.name}\n" for entry in entries)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write *payload* as stable JSON, replacing *path* atomically."""
    _write_text(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _write_text(path: Path, text: str) -> None:
    """Write *text* to *path* atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as handle:
        handle.write(text)
        temporary = Path(handle.name)
    try:
        temporary.replace(path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def _manifest_entry(raw: Any, index: int) -> CandidateFile:
    """Validate and return one manifest entry."""
    if not isinstance(raw, dict):
        raise InspectionError(f"manifest files[{index}] is not an object")
    unknown = set(raw) - {"name", "sha256", "size"}
    if unknown:
        raise InspectionError(
            f"manifest files[{index}] has unknown key(s): {', '.join(sorted(unknown))}"
        )
    name = raw.get("name")
    digest = raw.get("sha256")
    size = raw.get("size")
    if not isinstance(name, str) or not name or Path(name).name != name:
        raise InspectionError(f"manifest files[{index}].name is not a plain file name")
    if _artifact_kind(name) is None:
        raise InspectionError(f"manifest files[{index}].name is not a wheel or sdist: {name}")
    if not isinstance(digest, str) or not _SHA256_RE.match(digest):
        raise InspectionError(f"manifest files[{index}].sha256 is not a lowercase SHA-256")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise InspectionError(f"manifest files[{index}].size is not a non-negative integer")
    return CandidateFile(name=name, sha256=digest, size=size)


def load_manifest(manifest_path: Path) -> tuple[str, list[CandidateFile]]:
    """Load and validate a candidate manifest, refusing any malformed field."""
    try:
        document = json.loads(manifest_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise InspectionError(f"cannot read manifest {manifest_path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise InspectionError(f"manifest is not valid JSON: {manifest_path}: {exc}") from exc
    if not isinstance(document, dict):
        raise InspectionError(f"manifest root is not an object: {manifest_path}")
    if document.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        raise InspectionError(
            f"manifest schema_version must be {MANIFEST_SCHEMA_VERSION}: {manifest_path}"
        )
    version = document.get("version")
    if not isinstance(version, str) or not version.strip():
        raise InspectionError(f"manifest version is missing or empty: {manifest_path}")
    raw_files = document.get("files")
    if not isinstance(raw_files, list) or not raw_files:
        raise InspectionError(f"manifest files must be a non-empty list: {manifest_path}")
    files = [_manifest_entry(raw, index) for index, raw in enumerate(raw_files)]
    names = [entry.name for entry in files]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise InspectionError(f"manifest names duplicate files: {', '.join(duplicates)}")
    return version.strip(), files


def verify_manifest(
    repo_root: Path,
    dist_dir: Path,
    manifest_path: Path,
    version: str | None = None,
    *,
    build_sdists: bool = False,
) -> list[str]:
    """Return every violation of the candidate manifest and its artifacts."""
    manifest_version, entries = load_manifest(manifest_path)
    expected_version = read_version(repo_root, version)
    violations: list[str] = []
    if manifest_version != expected_version:
        violations.append(f"manifest version {manifest_version} != released {expected_version}")
    actual = [path.name for path in _dist_files(dist_dir)]
    manifest_names = {entry.name for entry in entries}
    for name in sorted(set(actual) - manifest_names):
        violations.append(f"{name}: file is not listed in the manifest")
    for name in sorted(manifest_names - set(actual)):
        violations.append(f"{name}: manifest entry has no file in {dist_dir}")
    for entry in entries:
        path = dist_dir / entry.name
        if not path.is_file():
            continue
        if path.stat().st_size != entry.size:
            violations.append(f"{entry.name}: size {path.stat().st_size} != manifest {entry.size}")
        digest = _sha256(path)
        if digest != entry.sha256:
            violations.append(f"{entry.name}: SHA-256 {digest} != manifest {entry.sha256}")
    inventory, inventory_violations = _release_inventory(repo_root, dist_dir, expected_version)
    violations.extend(inventory_violations)
    if inventory_violations:
        return violations
    violations.extend(content_violations(repo_root, dist_dir, inventory, expected_version))
    if build_sdists and not violations:
        for package in release_roster(repo_root):
            sdist = inventory[canonicalize_name(package.distribution)][SDIST_KIND]
            violations.extend(
                verify_sdist_buildability(repo_root, sdist, package, expected_version)
            )
    return violations


def _build_requirement_violations(sdist: Path, document: dict[str, Any]) -> list[str]:
    """Validate the archived build requirements against the provisioned backend."""
    build_system = document.get("build-system")
    requires = build_system.get("requires") if isinstance(build_system, dict) else None
    try:
        backend_version = Version(metadata.version("poetry-core"))
    except metadata.PackageNotFoundError:
        return [f"{sdist.name}: poetry-core is not installed for the sdist build check"]
    requirements: list[Requirement] = []
    if isinstance(requires, list):
        for raw in requires:
            if not isinstance(raw, str):
                continue
            try:
                requirements.append(Requirement(raw))
            except InvalidRequirement:
                continue
    poetry_core = [
        requirement
        for requirement in requirements
        if canonicalize_name(requirement.name) == "poetry-core"
    ]
    if len(requirements) != 1 or len(poetry_core) != 1:
        return [f"{sdist.name}: [build-system].requires must name only poetry-core"]
    requirement = poetry_core[0]
    if requirement.marker is not None:
        return [f"{sdist.name}: [build-system].requires must be unconditional"]
    if not requirement.specifier or backend_version not in requirement.specifier:
        return [
            f"{sdist.name}: poetry-core {backend_version} does not satisfy "
            f"{requirement.specifier or '(no range)'}"
        ]
    return []


def _rebuilt_wheel_violations(
    sdist: Path, wheels: list[Path], package: workspace_packages.Package, version: str
) -> list[str]:
    """Return violations for the wheel a supported sdist rebuild produced."""
    if len(wheels) != 1:
        return [f"{sdist.name}: sdist build produced {len(wheels)} wheels, expected one"]
    name, wheel_version = wheel_identity(wheels[0])
    expected_name = canonicalize_name(package.distribution)
    if name != expected_name or wheel_version != version:
        return [
            f"{sdist.name}: rebuilt wheel {wheels[0].name} does not match {expected_name}-{version}"
        ]
    return []


def _source_entry_point_groups(
    repo_root: Path, package: workspace_packages.Package
) -> dict[str, dict[str, str]]:
    """Return the effective console/GUI groups the source package declares."""
    source_project = repo_root / package.name / "pyproject.toml"
    if not source_project.is_file():
        return {"console": {}, "gui": {}}
    document = tomllib.loads(source_project.read_text(encoding="utf-8"))
    return script_groups(document)


def _rebuilt_wheel_contract_violations(
    repo_root: Path,
    sdist: Path,
    wheel: Path,
    package: workspace_packages.Package,
    version: str,
) -> list[str]:
    """Return violations in the rebuilt wheel's metadata and entry points."""
    message = BytesParser(policy=compat32).parsebytes(wheel_metadata(wheel))
    release_names = canonical_names(release_roster(repo_root))
    released = parse_released_version(version)
    declared = declared_coordinated_dependencies(repo_root, package, release_names, version)
    violations, present = requirement_violations(
        wheel,
        message.get_all("Requires-Dist", []),
        release_names,
        released,
        version,
    )
    violations.extend(declared_violations(wheel, declared, present))
    violations.extend(
        rebuilt_entry_point_violations(sdist, wheel, _source_entry_point_groups(repo_root, package))
    )
    return violations


def verify_sdist_buildability(
    repo_root: Path, sdist: Path, package: workspace_packages.Package, version: str
) -> list[str]:
    """Return a violation unless the archived sdist builds the expected wheel as-is."""
    try:
        _root, _pkg_info, pyproject_text, _members = sdist_members(sdist)
        document = tomllib.loads(pyproject_text.decode("utf-8"))
    except (InspectionError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        return [f"{sdist.name}: cannot inspect the sdist before building: {exc}"]
    violations = _build_requirement_violations(sdist, document)
    if violations:
        return violations
    wheels: list[Path] = []
    try:
        with tempfile.TemporaryDirectory(prefix="qs-sdist-build-") as wheel_dir:
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "wheel",
                    "--disable-pip-version-check",
                    "--no-index",
                    "--no-deps",
                    "--no-build-isolation",
                    "--no-cache-dir",
                    "--wheel-dir",
                    wheel_dir,
                    str(sdist),
                ],
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
            if result.returncode != 0:
                detail = next(
                    (line.strip() for line in reversed(result.stderr.splitlines()) if line.strip()),
                    "unknown error",
                )
                return [f"{sdist.name}: cannot build a wheel from the archived sdist: {detail}"]
            wheels = sorted(Path(wheel_dir).glob("*.whl"))
            violations = _rebuilt_wheel_violations(sdist, wheels, package, version)
            if violations:
                return violations
            return _rebuilt_wheel_contract_violations(repo_root, sdist, wheels[0], package, version)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [f"{sdist.name}: cannot run the sdist build check: {exc}"]


def _ordered_candidate_files(repo_root: Path, inventory: dict[str, dict[str, Path]]) -> list[Path]:
    """Return wheel then sdist for each release package in roster order."""
    files: list[Path] = []
    for package in release_roster(repo_root):
        slots = inventory[canonicalize_name(package.distribution)]
        for kind in (WHEEL_KIND, SDIST_KIND):
            files.append(slots[kind])
    return files


def write_manifest(
    repo_root: Path,
    dist_dir: Path,
    manifest_path: Path,
    version: str | None = None,
) -> list[str]:
    """Write the candidate manifest and return any verification violations."""
    expected_version = read_version(repo_root, version)
    inventory, violations = _release_inventory(repo_root, dist_dir, expected_version)
    if violations:
        return violations
    violations = content_violations(repo_root, dist_dir, inventory, expected_version)
    if violations:
        return violations
    files = _ordered_candidate_files(repo_root, inventory)
    _write_json(manifest_path, _manifest_payload(expected_version, files))
    violations = verify_manifest(repo_root, dist_dir, manifest_path, expected_version)
    if violations:
        manifest_path.unlink(missing_ok=True)
        return violations
    _version, entries = load_manifest(manifest_path)
    _write_text(manifest_path.with_name(SUMS_NAME), _sums_text(entries))
    return []


def manifest_paths(
    manifest_path: Path,
    dist_dir: Path,
    kind: str,
    distribution: str | None = None,
) -> list[Path]:
    """Return the manifest's artifact paths of *kind*, in manifest order."""
    _version, entries = load_manifest(manifest_path)
    if distribution is None:
        return [dist_dir / entry.name for entry in entries if _artifact_kind(entry.name) == kind]
    target = canonicalize_name(distribution)
    return [
        dist_dir / entry.name
        for entry in entries
        if _artifact_kind(entry.name) == kind and _distribution_for_entry(entry, dist_dir) == target
    ]


def _distribution_for_entry(entry: CandidateFile, dist_dir: Path) -> str:
    """Return the canonical distribution named by *entry*'s artifact."""
    kind = _artifact_kind(entry.name)
    if kind is None:
        raise InspectionError(f"manifest entry is not a wheel or sdist: {entry.name}")
    path = dist_dir / entry.name
    if path.is_symlink():
        raise InspectionError(f"manifest entry is a symlink: {path}")
    name, _version = _artifact_identity(path, kind)
    return canonicalize_name(name)


def verify_sums_file(manifest_path: Path) -> list[str]:
    """Return violations of the manifest's ``sha256sum -c`` companion."""
    _version, entries = load_manifest(manifest_path)
    sums_path = manifest_path.with_name(SUMS_NAME)
    try:
        lines = sums_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        return [f"cannot read checksum manifest {sums_path}: {exc}"]
    violations: list[str] = []
    seen: dict[str, str] = {}
    for number, line in enumerate(lines, 1):
        if not line:
            continue
        parts = line.split("  ", 1)
        if len(parts) != 2:
            violations.append(f"{sums_path.name}:{number}: expected '<sha256>  <name>'")
            continue
        digest, name = parts
        if not _SHA256_RE.match(digest):
            violations.append(f"{sums_path.name}:{number}: sha256 is not a lowercase SHA-256")
        if not name or Path(name).name != name:
            violations.append(f"{sums_path.name}:{number}: name is not a plain file name")
            continue
        if name in seen:
            violations.append(f"{sums_path.name}:{number}: duplicate entry for {name}")
            continue
        seen[name] = digest
    expected = {entry.name: entry.sha256 for entry in entries}
    for name, digest in seen.items():
        if name not in expected:
            violations.append(f"{sums_path.name}: {name} is not listed in the manifest")
        elif digest != expected[name]:
            violations.append(
                f"{sums_path.name}: {name} digest {digest} != manifest {expected[name]}"
            )
    for name in expected:
        if name not in seen:
            violations.append(f"{sums_path.name}: missing entry for {name}")
    return violations


def stage_distribution(
    manifest_path: Path,
    dist_dir: Path,
    distribution: str,
    output_dir: Path,
) -> list[Path]:
    """Copy one release distribution's manifest artifacts into *output_dir*."""
    _version, entries = load_manifest(manifest_path)
    target = canonicalize_name(distribution)
    selected: dict[str, tuple[Path, CandidateFile]] = {}
    for entry in entries:
        kind = _artifact_kind(entry.name)
        if kind is None or _distribution_for_entry(entry, dist_dir) != target:
            continue
        if kind in selected:
            raise InspectionError(
                f"manifest lists more than one {kind} for {distribution}: "
                f"{selected[kind][1].name}, {entry.name}"
            )
        selected[kind] = (dist_dir / entry.name, entry)
    missing = [kind for kind in (WHEEL_KIND, SDIST_KIND) if kind not in selected]
    if missing:
        raise InspectionError(f"manifest has no {' or '.join(missing)} for {distribution}")
    if output_dir.exists():
        if not output_dir.is_dir():
            raise InspectionError(f"output path is not a directory: {output_dir}")
        if any(output_dir.iterdir()):
            raise InspectionError(f"output directory is not empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    staged: list[Path] = []
    for kind in (WHEEL_KIND, SDIST_KIND):
        source, entry = selected[kind]
        if not source.is_file():
            raise InspectionError(f"manifest entry has no file in {dist_dir}: {entry.name}")
        if _sha256(source) != entry.sha256:
            raise InspectionError(f"{entry.name}: SHA-256 does not match the manifest")
        target_path = output_dir / entry.name
        shutil.copy2(source, target_path)
        if _sha256(target_path) != entry.sha256:
            raise InspectionError(f"{entry.name}: staged SHA-256 does not match the manifest")
        staged.append(target_path)
    return staged


def _dist_dir_for(args: argparse.Namespace, repo_root: Path) -> Path:
    return Path(args.dist_dir).resolve() if args.dist_dir else repo_root / "dist"


def _manifest_for(args: argparse.Namespace, repo_root: Path) -> Path:
    return Path(args.manifest).resolve() if args.manifest else repo_root / MANIFEST_NAME


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="release_candidate.py",
        description="Write and verify one coordinated-release candidate bundle.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    write_parser = subparsers.add_parser("write", help="write and verify a candidate manifest")
    write_parser.add_argument("--repo-root", type=Path, required=True)
    write_parser.add_argument("--dist-dir", help="directory holding the release artifacts")
    write_parser.add_argument("--manifest", help="manifest path to write")
    write_parser.add_argument("--version", help="released version (default: <repo-root>/VERSION)")

    verify_parser = subparsers.add_parser("verify", help="verify a candidate manifest")
    verify_parser.add_argument("--repo-root", type=Path, required=True)
    verify_parser.add_argument("--dist-dir", help="directory holding the release artifacts")
    verify_parser.add_argument("--manifest", required=True)
    verify_parser.add_argument("--version", help="released version (default: <repo-root>/VERSION)")
    verify_parser.add_argument(
        "--build-sdists",
        action="store_true",
        help="build a wheel from each archived sdist with the supported backend",
    )

    checksums_parser = subparsers.add_parser(
        "check-sums", help="verify the manifest's sha256sum companion"
    )
    checksums_parser.add_argument("--manifest", type=Path, required=True)

    stage_parser = subparsers.add_parser(
        "stage", help="copy one distribution's manifest artifacts to a directory"
    )
    stage_parser.add_argument("--manifest", type=Path, required=True)
    stage_parser.add_argument("--dist-dir", type=Path, required=True)
    stage_parser.add_argument("--distribution", required=True)
    stage_parser.add_argument("--output", type=Path, required=True)

    list_parser = subparsers.add_parser("list", help="print manifest artifact paths")
    list_parser.add_argument("--manifest", type=Path, required=True)
    list_parser.add_argument("--dist-dir", type=Path, required=True)
    list_parser.add_argument("--kind", choices=(WHEEL_KIND, SDIST_KIND), required=True)
    list_parser.add_argument("--distribution", help="filter to one release distribution")
    return parser


def _print_violations(violations: list[str], context: str) -> None:
    print(f"Release candidate violations in {context}:")
    for violation in violations:
        print(f"  {violation}")
    print(f"\n{len(violations)} violation(s) found.", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    """Run the release-candidate command and return an exit code."""
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "list":
            for path in manifest_paths(
                Path(args.manifest).resolve(),
                Path(args.dist_dir).resolve(),
                args.kind,
                args.distribution,
            ):
                print(path)
            return 0

        if args.command == "check-sums":
            manifest_path = Path(args.manifest).resolve()
            violations = verify_sums_file(manifest_path)
            if violations:
                _print_violations(violations, str(manifest_path))
                return 1
            print(f"Checksum manifest verified: {manifest_path.with_name(SUMS_NAME)}")
            return 0

        if args.command == "stage":
            for path in stage_distribution(
                Path(args.manifest).resolve(),
                Path(args.dist_dir).resolve(),
                args.distribution,
                Path(args.output).resolve(),
            ):
                print(path)
            return 0

        repo_root = Path(args.repo_root).resolve()
        if not repo_root.is_dir():
            raise InspectionError(f"repository root is not a directory: {repo_root}")
        dist_dir = _dist_dir_for(args, repo_root)
        manifest_path = _manifest_for(args, repo_root)
        if args.command == "write":
            violations = write_manifest(repo_root, dist_dir, manifest_path, args.version)
            if violations:
                _print_violations(violations, str(dist_dir))
                return 1
            print(f"wrote and verified {manifest_path}")
            return 0
        violations = verify_manifest(
            repo_root,
            dist_dir,
            manifest_path,
            args.version,
            build_sdists=args.build_sdists,
        )
        if violations:
            _print_violations(violations, str(dist_dir))
            return 1
    except (InspectionError, workspace_packages.RosterError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"ERROR: I/O error: {exc}", file=sys.stderr)
        return 2
    print(f"Release candidate verified: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
