#!/usr/bin/env python3
"""
Attest the exact published release bytes before a release is closed out.

The release-candidate manifest lists each wheel and sdist with its size and
SHA-256, and an isolated install job proves those wheels install and smoke.
This check re-establishes that evidence: it verifies the manifest and its
``sha256sum -c`` companion against the checkout's ``VERSION``; it re-runs the
installed-artifact smoke on the exact wheels or consumes a recorded passing
result bound to the same manifest; it reads TestPyPI and PyPI and requires
every candidate filename at the released version with the candidate's SHA-256,
refusing an additional file; and it records the release source revision, the
manifest, the install result and each index's observed filename, version and
digest in one JSON document.

A missing, changed or additional file prevents closeout.  ``--index-fixture``
replaces only index reads; pair it with ``--install-evidence`` for a fully
offline rehearsal because ``--dist-dir`` still runs the installed smoke.  A
fixture run records ``"mode": "dry-run"`` and is not release evidence.  A live
run requires the checked-out revision to be tagged with the release version on
a clean tree and refuses ``--source-revision`` when it differs from ``HEAD``.
Fixtures map index URLs to distribution payloads; recorded evidence is
accepted only with ``--index-fixture``.  The smoke interpreter must import
``packaging`` and ``poetry-core``.  The candidate directory must stay immutable
while the check runs.

Exit codes:
    0 — every checked index carries exactly the candidate's files
    1 — the candidate, the install result or a published file disagrees
    2 — malformed input, missing fixture data, or an index unavailable through
        the bounded retry budget
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import check_release_published as published

if TYPE_CHECKING:
    import release_candidate

TESTPYPI_INDEX = "https://test.pypi.org/pypi"
PYPI_INDEX = "https://pypi.org/pypi"
NORMAL_INDEXES = (("testpypi", TESTPYPI_INDEX), ("pypi", PYPI_INDEX))
PRODUCTION_ONLY_INDEXES = (("pypi", PYPI_INDEX),)
ATTESTATION_SCHEMA_VERSION = 1
INSTALL_EVIDENCE_SCHEMA_VERSION = 1
SMOKE_TIMEOUT_SECONDS = 1800
MAX_RETRY_DELAY = 86400
OUTPUT_TAIL_LINES = 20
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


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_document(path: Path, document: dict[str, Any]) -> None:
    """Write the attestation as stable JSON, replacing *path* atomically."""
    _release_candidate().write_json(path, document)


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


def _install_document(
    *,
    source: str,
    status: str,
    candidate: Candidate,
    wheels: list[str],
    captured_at: str,
    exit_code: int | None = None,
    command: str | None = None,
    output_tail: list[str] | None = None,
    failures: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "source": source,
        "status": status,
        "version": candidate.version,
        "manifest_sha256": candidate.manifest_sha256,
        "wheels": wheels,
        "captured_at": captured_at,
        "exit_code": exit_code,
        "command": command,
        "output_tail": output_tail or [],
        "failures": failures or [],
    }


def _failed_install(
    candidate: Candidate,
    wheels: list[str],
    failures: list[str],
    *,
    status: str = "failed",
    command: str | None = None,
) -> dict[str, Any]:
    return _install_document(
        source="run",
        status=status,
        candidate=candidate,
        wheels=wheels,
        captured_at=_now(),
        command=command,
        failures=failures,
    )


def _ensure_smoke_interpreter() -> None:
    try:
        completed = subprocess.run(
            [sys.executable, "-c", "import packaging, poetry.core"],
            capture_output=True,
            check=False,
        )
    except OSError as error:
        raise CloseoutError(f"cannot check the smoke interpreter: {error}") from error
    if completed.returncode != 0:
        raise CloseoutError(
            "the installed-artifact smoke requires packaging and poetry-core for "
            f"{sys.executable}; install them (recorded evidence is rehearsal-only)"
        )


def run_smoke_command(
    repo_root: Path,
    dist_dir: Path,
    manifest_path: Path,
) -> subprocess.CompletedProcess[str]:
    """Run the installed-artifact smoke in candidate mode for these paths."""
    script = repo_root / "scripts" / "smoke_install.sh"
    if not script.is_file() or not os.access(script, os.R_OK):
        raise CloseoutError(f"installed-artifact smoke entry point is missing: {script}")
    environment = os.environ.copy()
    environment.update(
        {
            "PYTHON": sys.executable,
            "_QS_CANDIDATE_DIST_DIR": str(dist_dir),
            "_QS_CANDIDATE_MANIFEST": str(manifest_path),
        }
    )
    return subprocess.run(
        ["bash", str(script)],
        cwd=repo_root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=SMOKE_TIMEOUT_SECONDS,
        check=False,
    )


def run_install_smoke(
    repo_root: Path,
    dist_dir: Path,
    manifest_path: Path,
    candidate: Candidate,
) -> dict[str, Any]:
    """Verify the candidate and run the installed-artifact smoke on its wheels."""
    module = _release_candidate()
    _ensure_smoke_interpreter()
    wheels = [entry.name for entry in candidate.entries if entry.name.endswith(".whl")]
    try:
        violations = module.verify_manifest(
            repo_root, dist_dir, manifest_path, version=candidate.version
        )
    except module.InspectionError as error:
        raise CloseoutError(f"candidate cannot be inspected: {error}") from error
    if violations:
        return _failed_install(candidate, wheels, violations)

    try:
        completed = run_smoke_command(repo_root, dist_dir, manifest_path)
    except subprocess.TimeoutExpired:
        return _failed_install(
            candidate,
            wheels,
            [f"installed-artifact smoke exceeded {SMOKE_TIMEOUT_SECONDS}s"],
            status="unavailable",
            command="bash scripts/smoke_install.sh",
        )
    except OSError as error:
        return _failed_install(
            candidate,
            wheels,
            [f"cannot run the installed-artifact smoke: {error}"],
            status="unavailable",
            command="bash scripts/smoke_install.sh",
        )

    output = "\n".join(part for part in (completed.stdout, completed.stderr) if part)
    tail = output.strip().splitlines()[-OUTPUT_TAIL_LINES:]
    passed = completed.returncode == 0
    failures = []
    if not passed:
        failures.append(f"installed-artifact smoke exited {completed.returncode}; see output_tail")
    return _install_document(
        source="run",
        status="passed" if passed else "failed",
        candidate=candidate,
        wheels=wheels,
        captured_at=_now(),
        exit_code=completed.returncode,
        command="bash scripts/smoke_install.sh",
        output_tail=tail,
        failures=failures,
    )


def load_install_evidence(
    evidence_path: Path,
    candidate: Candidate,
) -> dict[str, Any]:
    """Read a recorded install result bound to *candidate*."""
    try:
        document = json.loads(evidence_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise CloseoutError(f"cannot read install evidence {evidence_path}: {error}") from error
    if not isinstance(document, dict):
        raise CloseoutError(f"install evidence is not a JSON object: {evidence_path}")
    if document.get("schema_version") != INSTALL_EVIDENCE_SCHEMA_VERSION:
        raise CloseoutError(
            "install evidence schema_version must be "
            f"{INSTALL_EVIDENCE_SCHEMA_VERSION}: {evidence_path}"
        )
    wheels = document.get("wheels")
    if not isinstance(wheels, list) or not all(isinstance(name, str) for name in wheels):
        raise CloseoutError(f"install evidence wheels must be a list of names: {evidence_path}")
    captured_at = document.get("captured_at")
    if not isinstance(captured_at, str) or not captured_at:
        captured_at = _now()

    failures: list[str] = []
    if document.get("status") != "passed":
        failures.append(f"recorded install result is {document.get('status')!r}, not 'passed'")
    if document.get("version") != candidate.version:
        failures.append(
            f"recorded install version {document.get('version')!r} != candidate {candidate.version}"
        )
    if document.get("manifest_sha256") != candidate.manifest_sha256:
        failures.append("recorded install manifest SHA-256 does not match the candidate")
    expected_wheels = sorted(
        entry.name for entry in candidate.entries if entry.name.endswith(".whl")
    )
    if sorted(wheels) != expected_wheels:
        failures.append("recorded install wheels do not match the candidate's wheels")

    return _install_document(
        source="recorded",
        status="failed" if failures else "passed",
        candidate=candidate,
        wheels=sorted(wheels),
        captured_at=captured_at,
        failures=failures,
    )


def _git(repo_root: Path, *arguments: str) -> str:
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo_root), *arguments],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as error:
        raise CloseoutError(f"cannot run git: {error}") from error
    if completed.returncode != 0:
        raise CloseoutError(f"git {' '.join(arguments)} failed: {completed.stderr.strip()}")
    return completed.stdout


def _source_document(
    repo_root: Path,
    explicit_revision: str | None,
    *,
    version: str,
    dry_run: bool,
) -> dict[str, Any]:
    """Return the recorded source identity, enforcing a tagged clean checkout live."""
    revision = (explicit_revision or "").strip()
    try:
        head = _git(repo_root, "rev-parse", "HEAD").strip()
    except CloseoutError:
        head = ""
    if dry_run:
        revision = revision or head
        if not revision:
            raise CloseoutError(
                "cannot determine the recorded source revision; pass --source-revision"
            )
    else:
        if not head:
            raise CloseoutError(
                "cannot determine the release source revision from git; check out the release tag"
            )
        if revision and revision != head:
            raise CloseoutError(
                "--source-revision must match the checked-out HEAD for a live closeout"
            )
        revision = head
    try:
        status = _git(repo_root, "status", "--porcelain", "--untracked-files=all")
        tree_clean: bool | None = not status.strip()
    except CloseoutError as error:
        if not dry_run:
            raise CloseoutError(
                f"cannot verify the release checkout's working tree: {error}"
            ) from error
        tree_clean = None
    try:
        tagged = _git(repo_root, "tag", "--points-at", revision)
        tags = sorted(line.strip() for line in tagged.splitlines() if line.strip())
    except CloseoutError as error:
        if not dry_run:
            raise CloseoutError(f"cannot read the tags at the release revision: {error}") from error
        tags = []
    if not dry_run:
        if tree_clean is not True:
            raise CloseoutError("the release checkout has uncommitted changes")
        if version not in tags:
            raise CloseoutError(f"the release source revision is not tagged {version}")
    return {"revision": revision, "tree_clean": tree_clean, "tags": tags}


def load_index_fixture(path: Path) -> dict[str, dict[str, Any]]:
    """Read a dry-run fixture keyed by index URL and distribution."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise CloseoutError(f"cannot read index fixture {path}: {error}") from error
    if not isinstance(document, dict):
        raise CloseoutError(f"index fixture is not a JSON object: {path}")
    for url, distributions in document.items():
        if not isinstance(url, str) or not isinstance(distributions, dict):
            raise CloseoutError(f"index fixture entry {url!r} must map distributions to payloads")
    return document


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


def _report(failures: list[str]) -> None:
    print("\nRelease closeout check FAILED:")
    for failure in failures:
        print(f"  - {failure}")


def _obtain_install(
    repo_root: Path,
    manifest_path: Path,
    dist_dir: Path | None,
    install_evidence: Path | None,
    candidate: Candidate,
    *,
    dry_run: bool,
) -> dict[str, Any]:
    """Return the install evidence from a fresh smoke run or a recorded result."""
    if install_evidence is not None and not dry_run:
        raise CloseoutError("--install-evidence requires --index-fixture")
    if dist_dir is not None:
        return run_install_smoke(repo_root, dist_dir, manifest_path, candidate)
    if install_evidence is not None:
        return load_install_evidence(install_evidence, candidate)
    raise CloseoutError("one of --dist-dir or --install-evidence is required")


def _base_document(
    source: dict[str, Any],
    candidate: Candidate,
    install: dict[str, Any],
    *,
    dry_run: bool,
) -> dict[str, Any]:
    return {
        "schema_version": ATTESTATION_SCHEMA_VERSION,
        "mode": "dry-run" if dry_run else "live",
        "captured_at": _now(),
        "source": source,
        "candidate": candidate.document(),
        "install": install,
        "indexes": [],
        "failures": [],
        "result": "failed",
    }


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


def _complete_indexes(results: list[IndexResult]) -> None:
    """Record an index this run did not check, such as TestPyPI in production-only mode."""
    for name, url in NORMAL_INDEXES:
        if not any(result.name == name for result in results):
            results.append(IndexResult(name=name, url=url, checked=False, evidence="none"))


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


def run_closeout(
    *,
    repo_root: Path,
    manifest_path: Path,
    dist_dir: Path | None,
    install_evidence: Path | None,
    output: Path,
    source_revision: str | None,
    production_only: bool,
    fixture_path: Path | None,
    retries: int,
    retry_delay: float,
) -> int:
    """Run the closeout check and write its attestation document."""
    candidate = _load_candidate(manifest_path, repo_root)
    dry_run = fixture_path is not None
    source = _source_document(
        repo_root, source_revision, version=candidate.version, dry_run=dry_run
    )
    fixture = load_index_fixture(fixture_path) if fixture_path is not None else None
    install = _obtain_install(
        repo_root, manifest_path, dist_dir, install_evidence, candidate, dry_run=dry_run
    )
    document = _base_document(source, candidate, install, dry_run=dry_run)

    if install["status"] != "passed":
        unavailable = install["status"] == "unavailable"
        document["result"] = "incomplete" if unavailable else "failed"
        document["failures"] = list(install.get("failures", []))
        _report(document["failures"])
        _write_document(output, document)
        print(f"\nAttestation written to {output}")
        return 2 if unavailable else 1

    index_specs = PRODUCTION_ONLY_INDEXES if production_only else NORMAL_INDEXES
    results = _check_indexes_with_retries(index_specs, candidate, fixture, retries, retry_delay)
    _complete_indexes(results)
    outcome, failures = _outcome(results)
    document["result"] = outcome
    document["indexes"] = [result.document() for result in results]
    document["failures"] = failures
    _write_document(output, document)

    if outcome == "passed":
        print(f"Release closeout check passed for {candidate.version}.")
        print(f"Attestation written to {output}")
        return 0
    _report(failures)
    print(f"\nAttestation written to {output}")
    return 2 if outcome == "incomplete" else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="check_release_closeout.py",
        description="Attest the exact published release bytes before closeout.",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Tagged checkout root (defaults to the checkout containing this script)",
    )
    parser.add_argument("--manifest", type=Path, required=True, help="Candidate manifest")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--dist-dir", type=Path, help="Verified candidate directory")
    source.add_argument("--install-evidence", type=Path, help="Recorded install result")
    parser.add_argument("--output", type=Path, required=True, help="Attestation document to write")
    parser.add_argument(
        "--source-revision", help="Release source revision to record (default: git HEAD)"
    )
    parser.add_argument("--production-only", action="store_true", help="Attest PyPI only")
    parser.add_argument("--index-fixture", type=Path, help="Dry-run fixture index payloads")
    parser.add_argument("--retries", type=int, default=0, help="Retries while the index catches up")
    parser.add_argument("--retry-delay", type=float, default=20.0, help="Seconds between retries")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if not 0 <= args.retry_delay <= MAX_RETRY_DELAY:
        print("ERROR: --retry-delay must be between 0 and 86400 seconds", file=sys.stderr)
        return 2
    try:
        return run_closeout(
            repo_root=args.repo_root.resolve(),
            manifest_path=args.manifest.resolve(),
            dist_dir=args.dist_dir.resolve() if args.dist_dir else None,
            install_evidence=args.install_evidence.resolve() if args.install_evidence else None,
            output=args.output.resolve(),
            source_revision=args.source_revision,
            production_only=args.production_only,
            fixture_path=args.index_fixture.resolve() if args.index_fixture else None,
            retries=max(args.retries, 0),
            retry_delay=max(args.retry_delay, 0.0),
        )
    except CandidateMismatchError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    except (CloseoutError, published.CheckError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    except OSError as error:
        print(f"ERROR: I/O error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
