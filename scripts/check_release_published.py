#!/usr/bin/env python3
"""
Verify that every QuickScale distribution a generated project pins is published.

Generated projects receive bounded ``quickscale-core`` and ``quickscale-ui``
lockstep constraints derived from ``VERSION`` (e.g.
``quickscale-core>=0.87.0,<0.88.0`` and ``quickscale-ui>=0.87.0,<0.88.0``)
whenever they embed a core-dependent module, and every generated project pins
the kit. If the CLI is published while a pinned distribution for that version
is missing from PyPI, every ``quickscale apply`` that embeds a
core-dependent module dies at ``poetry lock`` with "which doesn't match any
versions".

This gate closes that hole: for the repository's current ``VERSION`` it
checks that each released distribution from the workspace roster
(``scripts/gate_registry.json`` entries with a ``release_order``) exists on the
index, and that the derived ``quickscale-core`` constraint of every module that
declares the dependency in ``quickscale_modules/*/module.yml`` is satisfied by
at least one published release.

With ``--manifest`` it also reconciles the verified release candidate against
the index: every candidate filename must be listed for the released version
with the candidate's SHA-256. The comparison runs on every retry, so a file an
earlier attempt already uploaded is checked instead of being treated as
present.

Usage:
    python scripts/check_release_published.py [--repo-root DIR] [--index-url URL]
        [--manifest PATH] [--retries N] [--retry-delay SECONDS]

Exit codes:
    0 — every pinned distribution and candidate file matches the index
    1 — one or more distributions, constraints or candidate files disagree
    2 — configuration/filesystem error, or the index stayed unavailable through
        the bounded retry budget
"""

from __future__ import annotations

import argparse
import http.client
import json
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import workspace_packages

if TYPE_CHECKING:
    import release_candidate

DEFAULT_INDEX = "https://pypi.org/pypi"
_CLAUSE = re.compile(r"(?P<op>>=|<=|==|!=|<|>|~=|\^)\s*(?P<version>[0-9][0-9.]*)")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class CheckError(Exception):
    """Raised when the check cannot be completed."""


class IndexUnavailableError(CheckError):
    """A transient index read failure that the bounded retry may resolve."""


@dataclass(frozen=True)
class CheckResult:
    """A completed check's status and whether a retry may change it."""

    status: int
    retryable: bool = False
    incomplete: bool = False


def _version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split(".") if part.isdigit())


def fetch_index_payload(distribution: str, index_url: str) -> dict[str, Any]:
    """
    Return the raw JSON release payload for *distribution*.

    A 404 is an empty release set. Rate limits, server errors, transport
    failures and malformed responses are transient and retryable; any other
    HTTP failure is a configuration error.
    """
    url = f"{index_url.rstrip('/')}/{distribution}/json"
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {"releases": {}}
        if error.code == 429 or 500 <= error.code:
            raise IndexUnavailableError(
                f"Index lookup failed for {distribution}: HTTP {error.code}"
            ) from error
        raise CheckError(f"Index lookup failed for {distribution}: {error}") from error
    except (
        OSError,
        json.JSONDecodeError,
        UnicodeDecodeError,
        http.client.HTTPException,
    ) as error:
        raise IndexUnavailableError(f"Index lookup failed for {distribution}: {error}") from error

    if not isinstance(payload, dict):
        raise CheckError(f"Unexpected index payload for {distribution}")
    return payload


def parse_index_releases(
    distribution: str, payload: dict[str, Any]
) -> tuple[dict[str, dict[str, str]], list[str]]:
    """
    Return usable ``{version: {filename: sha256}}`` and malformed-entry problems.

    A malformed release or file record does not discard valid records in the
    same payload; the caller keeps the usable digests and reports the problems.
    """
    releases = payload.get("releases")
    if not isinstance(releases, dict):
        return {}, [f"Unexpected index payload for {distribution}"]
    parsed: dict[str, dict[str, str]] = {}
    problems: list[str] = []
    for version, raw_files in releases.items():
        if not isinstance(version, str) or not isinstance(raw_files, list):
            problems.append(f"Unexpected index payload for {distribution}: release {version!r}")
            continue
        files: dict[str, str] = {}
        conflicts: set[str] = set()
        for raw in raw_files:
            if not isinstance(raw, dict):
                problems.append(
                    f"Unexpected index payload for {distribution}: non-object file entry"
                )
                continue
            filename = raw.get("filename")
            digests = raw.get("digests")
            digest = digests.get("sha256") if isinstance(digests, dict) else None
            if not isinstance(filename, str) or not filename:
                problems.append(
                    f"Unexpected index payload for {distribution}: file entry has no filename"
                )
                continue
            if not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
                problems.append(f"Index payload for {distribution} has no SHA-256 for {filename}")
                continue
            if not filename.lower().startswith(distribution.lower().replace("-", "_") + "-"):
                problems.append(f"{filename}: not a file for {distribution}")
                continue
            lowered = filename.lower()
            if lowered.endswith(".tar.gz"):
                expected = f"{distribution.lower().replace('-', '_')}-{version}.tar.gz"
                if lowered != expected:
                    problems.append(
                        f"{filename}: malformed sdist filename for {distribution}=={version}"
                    )
                    continue
            elif not lowered.endswith(".whl"):
                problems.append(f"{filename}: not a wheel or sdist")
                continue
            if _candidate_version(filename, distribution) != version:
                problems.append(f"{filename}: version does not match {distribution}=={version}")
                continue
            if filename in conflicts:
                continue
            if filename in files:
                if files[filename] != digest:
                    problems.append(
                        f"Conflicting SHA-256 records for {filename} on {distribution}=={version}"
                    )
                    conflicts.add(filename)
                    del files[filename]
                continue
            files[filename] = digest
        parsed[version] = files
    return parsed, problems


def released_versions(releases: dict[str, dict[str, str]]) -> list[str]:
    """Return every numeric version that has at least one indexed file."""
    return [version for version, files in releases.items() if files and _version_tuple(version)]


def constraint_is_satisfied(spec: str, versions: list[str]) -> bool:
    """Return whether any of *versions* satisfies the Poetry constraint *spec*."""
    clauses = _CLAUSE.findall(spec)
    if not clauses:
        return bool(versions)

    for version in versions:
        candidate = _version_tuple(version)
        if not candidate:
            continue
        if all(_clause_holds(candidate, op, bound) for op, bound in clauses):
            return True
    return False


def _clause_holds(candidate: tuple[int, ...], op: str, bound: str) -> bool:
    target = _version_tuple(bound)
    if op == ">=":
        return candidate >= target
    if op == ">":
        return candidate > target
    if op == "<=":
        return candidate <= target
    if op == "<":
        return candidate < target
    if op == "==":
        return candidate == target
    if op == "!=":
        return candidate != target
    if op in {"~=", "^"}:
        return candidate >= target and candidate[:1] == target[:1]
    raise CheckError(f"Unsupported version operator: {op!r}")


def lockstep_core_spec(version: str) -> str:
    """Return the bounded lockstep ``quickscale-core`` spec for *version*."""
    major, minor, *_ = version.split(".")
    return f">={version},<{major}.{int(minor) + 1}.0"


def collect_core_constraints(repo_root: Path) -> dict[str, str]:
    """
    Return ``{module_name: quickscale-core spec}`` for core-dependent modules.

    Module manifests list the bare ``quickscale-core`` name (rule 39); the
    constraint a generated project receives is the lockstep spec derived from
    ``VERSION`` — floor = the release being published, ceiling = the next
    minor.
    """
    constraints: dict[str, str] = {}
    modules_dir = repo_root / "quickscale_modules"
    if not modules_dir.is_dir():
        raise CheckError(f"Modules directory not found: {modules_dir}")

    spec = lockstep_core_spec(read_version(repo_root))
    for manifest_path in sorted(modules_dir.glob("*/module.yml")):
        for raw_line in manifest_path.read_text(encoding="utf-8").splitlines():
            stripped = raw_line.strip()
            if not stripped.startswith("- quickscale-core"):
                continue
            constraints[manifest_path.parent.name] = spec
    return constraints


def read_version(repo_root: Path) -> str:
    version_file = repo_root / "VERSION"
    try:
        return version_file.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise CheckError(f"Unable to read {version_file}: {error}") from error


def release_distributions(repo_root: Path) -> tuple[str, ...]:
    """Return the release distributions selected by *repo_root*'s roster."""
    registry = repo_root / "scripts" / "gate_registry.json"
    if not registry.is_file():
        raise CheckError(f"Workspace roster not found: {registry}")
    try:
        packages = workspace_packages.load_packages(registry)
    except workspace_packages.RosterError as error:
        raise CheckError(f"Workspace roster is invalid: {error}") from error
    return workspace_packages.release_distributions(packages)


def load_candidate_manifest(
    manifest_path: Path,
) -> tuple[str, list[release_candidate.CandidateFile]]:
    """Load the shared release-candidate manifest, refusing a malformed one."""
    try:
        import release_candidate
    except ImportError as error:
        raise CheckError(
            "Reading a release-candidate manifest requires the 'packaging' "
            "dependency; install it or run through the project environment"
        ) from error
    try:
        return release_candidate.load_manifest(manifest_path)
    except (release_candidate.InspectionError, UnicodeDecodeError) as error:
        raise CheckError(
            f"Cannot read release candidate manifest {manifest_path}: {error}"
        ) from error


def _candidate_distribution(filename: str, distributions: tuple[str, ...]) -> str | None:
    """Return the release distribution a candidate filename belongs to."""
    lowered = filename.lower()
    for distribution in distributions:
        prefix = distribution.lower().replace("-", "_") + "-"
        if lowered.startswith(prefix):
            return distribution
    return None


def _candidate_version(filename: str, distribution: str) -> str:
    """Return the version encoded in a candidate wheel or sdist filename."""
    prefix = distribution.lower().replace("-", "_") + "-"
    remainder = filename.lower()[len(prefix) :]
    version = remainder.split("-", 1)[0]
    if version.endswith(".tar.gz"):
        version = version[: -len(".tar.gz")]
    return version


@dataclass
class _CheckState:
    """Accumulated results of one index pass."""

    failures: list[str] = field(default_factory=list)
    retryable: bool = False
    terminal: bool = False
    incomplete: bool = False
    hard_error: bool = False
    releases: dict[str, dict[str, dict[str, str]]] = field(default_factory=dict)
    unreadable: set[str] = field(default_factory=set)
    partial: set[str] = field(default_factory=set)
    core_versions: list[str] = field(default_factory=list)
    core_available: bool = True


def _candidate_failures(
    entries: list[release_candidate.CandidateFile],
    version: str,
    distributions: tuple[str, ...],
    releases: dict[str, dict[str, dict[str, str]]],
    unreadable: set[str],
    partial: set[str],
) -> tuple[list[str], bool, bool]:
    """
    Return candidate-versus-index failures, retryability and terminal state.

    A distribution whose index read failed is left to that diagnostic. A
    partially parsed distribution keeps its usable comparisons but does not
    report an absent file as confirmed missing.
    """
    failures: list[str] = []
    retryable = False
    terminal = False
    present = {distribution: {"wheel": 0, "sdist": 0} for distribution in distributions}

    for entry in entries:
        owner = _candidate_distribution(entry.name, distributions)
        if owner is None:
            print(f"  MISMATCH {entry.name}: names no release distribution")
            failures.append(f"{entry.name}: names no release distribution")
            terminal = True
            continue
        file_version = _candidate_version(entry.name, owner)
        if file_version != version:
            print(f"  MISMATCH {entry.name}: file version {file_version} != released {version}")
            failures.append(f"{entry.name}: file version {file_version} != released {version}")
            terminal = True
            continue
        kind = "wheel" if entry.name.endswith(".whl") else "sdist"
        present[owner][kind] += 1
        if owner in unreadable:
            continue
        digest = releases.get(owner, {}).get(version, {}).get(entry.name)
        if digest is None:
            if owner in partial:
                continue
            print(f"  MISSING {entry.name} is not indexed for {owner}=={version}")
            failures.append(f"{entry.name} is not indexed for {owner}=={version}")
            retryable = True
            continue
        if digest != entry.sha256:
            print(f"  MISMATCH {entry.name}: index SHA-256 {digest} != candidate {entry.sha256}")
            failures.append(f"{entry.name}: index SHA-256 {digest} != candidate {entry.sha256}")
            terminal = True
            continue
        print(f"  OK      {entry.name} (sha256 matches)")

    for distribution in distributions:
        for kind in ("wheel", "sdist"):
            if present[distribution][kind] == 0:
                print(f"  MISSING candidate has no {kind} for {distribution}")
                failures.append(f"candidate manifest has no {kind} for {distribution}")
                terminal = True

    return failures, retryable and not terminal, terminal


def _record_problems(state: _CheckState, distribution: str, problems: list[str]) -> None:
    """Record malformed index records while keeping any parsed digests."""
    for problem in problems:
        print(f"  ERROR {problem}")
        state.failures.append(problem)
    state.incomplete = True
    state.hard_error = True
    state.partial.add(distribution)


def _collect_indexes(
    state: _CheckState,
    distributions: tuple[str, ...],
    index_url: str,
    version: str,
) -> None:
    """Fetch and parse every distribution's release index into *state*."""
    for distribution in distributions:
        try:
            payload = fetch_index_payload(distribution, index_url)
        except IndexUnavailableError as error:
            print(f"  UNAVAILABLE {error}")
            state.failures.append(str(error))
            state.incomplete = True
            state.retryable = True
            state.unreadable.add(distribution)
            if distribution == "quickscale-core":
                state.core_available = False
            continue
        except CheckError as error:
            print(f"  ERROR {error}")
            state.failures.append(str(error))
            state.incomplete = True
            state.hard_error = True
            state.unreadable.add(distribution)
            if distribution == "quickscale-core":
                state.core_available = False
            continue

        parsed, problems = parse_index_releases(distribution, payload)
        state.releases[distribution] = parsed
        if problems:
            _record_problems(state, distribution, problems)
            if distribution == "quickscale-core":
                state.core_available = False
        versions = released_versions(parsed)
        if distribution == "quickscale-core":
            state.core_versions = versions
        if version in versions:
            print(f"  OK      {distribution}=={version}")
        elif distribution in state.partial:
            print(f"  INCOMPLETE {distribution}=={version}: no usable index record")
        else:
            print(f"  MISSING {distribution}=={version}")
            state.failures.append(f"{distribution}=={version} is not published")
            state.retryable = True


def _check_core_constraints(state: _CheckState, repo_root: Path) -> None:
    """Record module constraints that no published core release satisfies."""
    for module_name, spec in sorted(collect_core_constraints(repo_root).items()):
        if constraint_is_satisfied(spec, state.core_versions):
            print(f"  OK      {module_name}: quickscale-core{spec}")
        else:
            print(f"  MISSING {module_name}: quickscale-core{spec}")
            state.failures.append(
                f"module '{module_name}' pins quickscale-core{spec}, which no "
                "published release satisfies; generated projects cannot lock"
            )


def _check_candidate(
    state: _CheckState,
    manifest_version: str | None,
    manifest_entries: list[release_candidate.CandidateFile],
    version: str,
    distributions: tuple[str, ...],
) -> None:
    """Reconcile the verified candidate manifest with the collected index data."""
    assert manifest_version is not None
    if manifest_version != version:
        print(f"  MISMATCH candidate manifest version {manifest_version} != released {version}")
        state.failures.append(
            f"candidate manifest version {manifest_version} != released {version}"
        )
        state.terminal = True
        return
    failures, retryable, terminal = _candidate_failures(
        manifest_entries,
        version,
        distributions,
        state.releases,
        state.unreadable,
        state.partial,
    )
    state.failures.extend(failures)
    state.retryable = state.retryable or retryable
    state.terminal = state.terminal or terminal


def _report_failures(state: _CheckState) -> None:
    """Print the collected failures and the operator's next step."""
    print("\nRelease publication check FAILED:")
    for failure in state.failures:
        print(f"  - {failure}")
    print(
        "\nPublish the missing distributions or reconcile the candidate bytes "
        "before shipping the CLI; a locally built CLI must be installed with "
        "scripts/install_global.sh so it resolves its own staged wheels."
    )


def run_check(repo_root: Path, index_url: str, manifest_path: Path | None = None) -> CheckResult:
    """Run the published-release check, returning a status and retry eligibility."""
    version = read_version(repo_root)
    distributions = release_distributions(repo_root)
    manifest_version: str | None = None
    manifest_entries: list[release_candidate.CandidateFile] = []
    if manifest_path is not None:
        manifest_version, manifest_entries = load_candidate_manifest(manifest_path)

    state = _CheckState()
    print(f"Checking published releases for QuickScale {version} on {index_url}")
    _collect_indexes(state, distributions, index_url, version)
    if state.core_available:
        _check_core_constraints(state, repo_root)
    if manifest_path is not None:
        _check_candidate(state, manifest_version, manifest_entries, version, distributions)

    if state.failures:
        _report_failures(state)
        return CheckResult(
            1,
            state.retryable and not state.terminal and not state.hard_error,
            state.incomplete and not state.terminal,
        )

    if manifest_path is None:
        print("\nAll pinned QuickScale distributions are published.")
    else:
        print("\nAll pinned QuickScale distributions and candidate files match the index.")
    return CheckResult(0)


def run_check_with_retries(
    repo_root: Path,
    index_url: str,
    retries: int,
    retry_delay: float,
    manifest_path: Path | None = None,
) -> int:
    """Run the check, retrying missing data and transient index failures."""
    for attempt in range(retries + 1):
        result = run_check(repo_root, index_url, manifest_path)
        if result.status == 0 or not result.retryable or attempt == retries:
            return 2 if result.incomplete else result.status
        print(
            f"\nIndex may not have caught up yet; retrying in "
            f"{retry_delay:.0f}s ({attempt + 1}/{retries})\n"
        )
        time.sleep(retry_delay)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root (defaults to the checkout containing this script)",
    )
    parser.add_argument(
        "--index-url",
        default=DEFAULT_INDEX,
        help=f"PyPI JSON API base URL (default: {DEFAULT_INDEX})",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        help="Verified release-candidate manifest to reconcile against the index",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=0,
        help="Retries while the index catches up after a publish (default: 0)",
    )
    parser.add_argument(
        "--retry-delay",
        type=float,
        default=20.0,
        help="Seconds between retries (default: 20)",
    )
    args = parser.parse_args(argv)

    try:
        return run_check_with_retries(
            args.repo_root.resolve(),
            args.index_url,
            max(args.retries, 0),
            max(args.retry_delay, 0.0),
            args.manifest.resolve() if args.manifest else None,
        )
    except CheckError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
