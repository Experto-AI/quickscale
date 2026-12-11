"""
Verified candidate and index evidence for the release closeout check.

The CLI and attestation writer live in ``check_release_closeout``; this private
sibling keeps the candidate loader and the per-index comparison under the
governance quality thresholds.
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import check_release_published as published

if TYPE_CHECKING:
    import release_candidate

_VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")


class CloseoutError(Exception):
    """The closeout check cannot be completed from the supplied inputs."""


class CandidateMismatchError(CloseoutError):
    """A readable candidate companion disagrees with the verified manifest."""


@dataclass(frozen=True)
class Candidate:
    """The verified candidate manifest a closeout attests."""

    version: str
    entries: list[release_candidate.CandidateFile]
    distributions: tuple[str, ...]
    expected: dict[str, dict[str, str]]
    manifest_name: str
    manifest_sha256: str

    def document(self) -> dict[str, Any]:
        """Return the candidate section of the attestation."""
        files = [
            {
                "name": entry.name,
                "sha256": entry.sha256,
                "size": entry.size,
                "distribution": published.candidate_distribution(entry.name, self.distributions),
                "kind": "wheel" if entry.name.endswith(".whl") else "sdist",
            }
            for entry in self.entries
        ]
        return {
            "manifest": self.manifest_name,
            "version": self.version,
            "manifest_sha256": self.manifest_sha256,
            "files": files,
        }


@dataclass
class IndexResult:
    """One index's observations and the failures they imply."""

    name: str
    url: str
    checked: bool
    evidence: str
    distributions: dict[str, dict[str, Any]] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)
    retryable: bool = False
    incomplete: bool = False
    terminal: bool = False
    hard_error: bool = False
    confirmed: bool = False

    def document(self) -> dict[str, Any]:
        """Return the index section of the attestation."""
        payload: dict[str, Any] = {
            "name": self.name,
            "url": self.url,
            "checked": self.checked,
            "evidence": self.evidence,
            "distributions": self.distributions,
        }
        if not self.checked:
            payload["reason"] = "production-only publication"
        return payload


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _release_candidate() -> Any:
    try:
        import release_candidate
    except ImportError as error:
        raise CloseoutError(
            "Reading a release-candidate manifest requires the 'packaging' and "
            "'poetry-core' dependencies; install them or run through the project "
            "environment"
        ) from error
    return release_candidate


def _load_candidate(manifest_path: Path, repo_root: Path) -> Candidate:
    """Validate the manifest and map every entry to its release distribution."""
    version, entries = published.load_candidate_manifest(manifest_path)
    try:
        released = published.read_version(repo_root)
    except UnicodeDecodeError as error:
        raise CloseoutError(f"checkout VERSION is not readable: {error}") from error
    if not _VERSION_RE.fullmatch(version) or not _VERSION_RE.fullmatch(released):
        raise CloseoutError(f"version is not valid: {version!r}, {released!r}")
    if version != released:
        raise CandidateMismatchError(f"manifest version {version} != VERSION {released}")
    module = _release_candidate()
    try:
        companion_violations = module.verify_sums_file(manifest_path)
    except module.InspectionError as error:
        raise CloseoutError(f"candidate checksum companion cannot be read: {error}") from error
    if companion_violations:
        joined = "; ".join(companion_violations)
        if all(" digest " in item and "!= manifest" in item for item in companion_violations):
            raise CandidateMismatchError(f"checksum companion disagrees: {joined}")
        raise CloseoutError(f"checksum companion is invalid: {joined}")
    distributions = published.release_distributions(repo_root)
    expected: dict[str, dict[str, str]] = {distribution: {} for distribution in distributions}
    for entry in entries:
        owner = published.candidate_distribution(entry.name, distributions)
        if owner is None:
            raise CloseoutError(f"{entry.name} names no release distribution")
        file_version = published.candidate_version(entry.name, owner)
        if file_version != version:
            raise CloseoutError(f"{entry.name}: file version {file_version} != released {version}")
        expected[owner][entry.name] = entry.sha256
    for distribution in distributions:
        for suffix, label in ((".whl", "wheel"), (".tar.gz", "sdist")):
            matches = [name for name in expected[distribution] if name.endswith(suffix)]
            if len(matches) != 1:
                raise CloseoutError(
                    f"candidate manifest has {len(matches)} {label} entries for "
                    f"{distribution}; exactly one is required"
                )
    return Candidate(
        version=version,
        entries=entries,
        distributions=distributions,
        expected=expected,
        manifest_name=manifest_path.name,
        manifest_sha256=_sha256(manifest_path),
    )


def _fetch(
    distribution: str,
    index_url: str,
    fixture: dict[str, dict[str, Any]] | None,
) -> dict[str, Any]:
    if fixture is None:
        return published.fetch_index_payload(distribution, index_url)
    missing = object()
    payload = fixture.get(index_url, {}).get(distribution, missing)
    if payload is missing:
        raise CloseoutError(f"index fixture has no payload for {distribution} at {index_url}")
    if not isinstance(payload, dict):
        raise published.CheckError(f"Unexpected index payload for {distribution}")
    return payload


def check_index(
    name: str,
    url: str,
    candidate: Candidate,
    fixture: dict[str, dict[str, Any]] | None,
) -> IndexResult:
    """Compare one index's released version with the verified candidate."""
    result = IndexResult(
        name=name,
        url=url,
        checked=True,
        evidence="fixture" if fixture is not None else "live",
    )
    for distribution in candidate.distributions:
        expected_files = candidate.expected[distribution]
        try:
            payload = _fetch(distribution, url, fixture)
        except published.IndexUnavailableError as error:
            result.failures.append(str(error))
            result.retryable = True
            result.incomplete = True
            result.distributions[distribution] = {
                "version": candidate.version,
                "expected": expected_files,
                "observed": {},
                "result": "unavailable",
                "error": str(error),
            }
            continue
        except published.CheckError as error:
            result.failures.append(str(error))
            result.hard_error = True
            result.incomplete = True
            result.distributions[distribution] = {
                "version": candidate.version,
                "expected": expected_files,
                "observed": {},
                "result": "unreadable",
                "error": str(error),
            }
            continue

        parsed, problems = published.parse_index_releases(distribution, payload)
        if problems:
            result.failures.extend(problems)
            result.hard_error = True
            result.incomplete = True
        observed = parsed.get(candidate.version, {})
        status = "unreadable" if problems else "matched"
        if not problems and not observed:
            status = "missing"
            result.failures.append(f"{distribution}=={candidate.version} is not indexed on {name}")
            result.retryable = True
            result.confirmed = True
        else:
            for filename, digest in sorted(expected_files.items()):
                if filename not in observed:
                    if problems:
                        continue
                    if status != "mismatched":
                        status = "missing"
                    result.failures.append(
                        f"{filename} is not indexed for {distribution}=={candidate.version} "
                        f"on {name}"
                    )
                    result.retryable = True
                    result.confirmed = True
                elif observed[filename] != digest:
                    status = "mismatched"
                    result.failures.append(
                        f"{filename}: {name} SHA-256 {observed[filename]} != candidate {digest}"
                    )
                    result.terminal = True
                    result.confirmed = True
            for filename in sorted(set(observed) - set(expected_files)):
                status = "mismatched"
                result.failures.append(
                    f"{filename} is indexed for {distribution}=={candidate.version} on "
                    f"{name} but is not in the candidate"
                )
                result.terminal = True
                result.confirmed = True
        result.distributions[distribution] = {
            "version": candidate.version,
            "expected": dict(sorted(expected_files.items())),
            "observed": dict(sorted(observed.items())),
            "result": status,
        }
        if problems:
            result.distributions[distribution]["error"] = "; ".join(problems)
    if result.terminal or result.hard_error:
        result.retryable = False
    return result


def _check_indexes_with_retries(
    index_specs: tuple[tuple[str, str], ...],
    candidate: Candidate,
    fixture: dict[str, dict[str, Any]] | None,
    retries: int,
    retry_delay: float,
) -> list[IndexResult]:
    """Check the requested indexes, retrying expected index lag."""
    results: list[IndexResult] = []
    for attempt in range(retries + 1):
        results = [check_index(name, url, candidate, fixture) for name, url in index_specs]
        failures = [failure for result in results for failure in result.failures]
        if not failures:
            break
        retryable = any(result.retryable for result in results)
        terminal = any(result.terminal or result.hard_error for result in results)
        if terminal or not retryable or attempt == retries:
            break
        print(
            f"\nIndex may not have caught up yet; retrying in "
            f"{retry_delay:.0f}s ({attempt + 1}/{retries})\n"
        )
        time.sleep(retry_delay)
    return results


def _outcome(results: list[IndexResult]) -> tuple[str, list[str]]:
    """Return the attestation result and its failures."""
    failures = [failure for result in results for failure in result.failures]
    if not failures:
        return "passed", []
    if any(result.confirmed for result in results if result.checked):
        return "failed", failures
    if any(result.incomplete or result.hard_error for result in results if result.checked):
        return "incomplete", failures
    return "failed", failures
