"""
Tests for the release closeout attestation (scripts/check_release_closeout.py).

Regression context: a release publishes one verified candidate, but the
published bytes are reconciled only up to the GitHub Release attachment.  The
closeout check re-reads both indexes, binds the installed-artifact result and
the source revision to the same manifest, and records one attestation document.
A missing, changed or additional file must prevent closeout.

The dry-run seam is the fixture index document; these tests never touch the
network.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import _release_closeout_evidence as evidence
import check_release_closeout as closeout
import pytest
from test_check_release_published import (
    DISTRIBUTIONS,
    _candidate_files,
    _published_candidate,
    _write_manifest,
)
from test_release_candidate import VERSION as CANDIDATE_VERSION
from test_release_candidate import _fixture as _candidate_fixture
from test_release_candidate import _write as _write_candidate

RELEASE_VERSION = "0.90.0"
TESTPYPI = closeout.TESTPYPI_INDEX
PYPI = closeout.PYPI_INDEX


def _make_repo(tmp_path: Path) -> Path:
    """Build a synthetic repo with the real release roster and one module."""
    repo = tmp_path / "repo"
    (repo / "quickscale_modules" / "backups").mkdir(parents=True)
    (repo / "VERSION").write_text(f"{RELEASE_VERSION}\n", encoding="utf-8")
    (repo / "quickscale_modules" / "backups" / "module.yml").write_text(
        f'name: backups\nversion: "{RELEASE_VERSION}"\ndependencies:\n  - quickscale-core\n',
        encoding="utf-8",
    )
    scripts_dir = repo / "scripts"
    scripts_dir.mkdir()
    (scripts_dir / "gate_registry.json").write_bytes(
        (Path(__file__).resolve().parent / "gate_registry.json").read_bytes()
    )
    return repo


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_git(repo: Path, *arguments: str) -> str:
    # The empty hooks directory must exist before `init`: on current Git the
    # init ref transaction runs a reference-transaction hook, and an ambient
    # core.hooksPath would otherwise run (and fail) it. Every call carries
    # the same isolated config so ambient signing or identity cannot leak in.
    hooks = repo.parent / f"{repo.name}-empty-hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            f"core.hooksPath={hooks}",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "tag.gpgsign=false",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "-c",
            "author.name=Test",
            "-c",
            "author.email=test@example.com",
            "-c",
            "committer.name=Test",
            "-c",
            "committer.email=test@example.com",
            *arguments,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _commit_and_tag(repo: Path, tag: str | None) -> str:
    """Commit the fixture repo and return its HEAD revision."""
    _run_git(repo, "init")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "fixture")
    if tag is not None:
        _run_git(repo, "tag", tag)
    return _run_git(repo, "rev-parse", "HEAD")


def _write_sums(manifest: Path, entries: list[dict[str, object]]) -> None:
    manifest.with_name("release-candidate.sha256").write_text(
        "".join(f"{entry['sha256']}  {entry['name']}\n" for entry in entries),
        encoding="utf-8",
    )


def _write_evidence(
    repo: Path,
    manifest: Path,
    entries: list[dict[str, object]],
    **overrides: object,
) -> Path:
    document: dict[str, object] = {
        "schema_version": 1,
        "status": "passed",
        "version": RELEASE_VERSION,
        "manifest_sha256": _digest(manifest),
        "wheels": [entry["name"] for entry in entries if str(entry["name"]).endswith(".whl")],
        "captured_at": "2026-11-23T00:00:00+00:00",
    }
    document.update(overrides)
    path = repo / "install-evidence.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _write_index(repo: Path, document: dict[str, object]) -> Path:
    path = repo / "index-fixture.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _matching_indexes() -> dict[str, object]:
    return {
        TESTPYPI: _published_candidate(RELEASE_VERSION),
        PYPI: _published_candidate(RELEASE_VERSION),
    }


def _arguments(
    repo: Path,
    manifest: Path,
    evidence: Path,
    fixture: Path,
    output: Path,
    *extra: str,
) -> list[str]:
    return [
        "--repo-root",
        str(repo),
        "--manifest",
        str(manifest),
        "--install-evidence",
        str(evidence),
        "--index-fixture",
        str(fixture),
        "--output",
        str(output),
        "--source-revision",
        "a" * 40,
        *extra,
    ]


def _read(output: Path) -> dict[str, object]:
    return json.loads(output.read_text(encoding="utf-8"))


def _passing_setup(tmp_path: Path) -> tuple[Path, Path, Path, Path, Path]:
    repo = _make_repo(tmp_path)
    entries = _candidate_files(RELEASE_VERSION)
    manifest = _write_manifest(repo, RELEASE_VERSION, entries)
    _write_sums(manifest, entries)
    evidence = _write_evidence(repo, manifest, entries)
    fixture = _write_index(repo, _matching_indexes())
    return repo, manifest, evidence, fixture, tmp_path / "closeout.json"


def test_passing_closeout_records_the_full_evidence(tmp_path: Path) -> None:
    repo, manifest, evidence, fixture, output = _passing_setup(tmp_path)

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 0
    document = _read(output)
    assert document["result"] == "passed"
    assert document["mode"] == "dry-run"
    assert document["source"]["revision"] == "a" * 40
    assert document["candidate"]["manifest"] == "release-candidate.json"
    assert document["candidate"]["manifest_sha256"] == _digest(manifest)
    assert document["candidate"]["version"] == RELEASE_VERSION
    assert len(document["candidate"]["files"]) == len(DISTRIBUTIONS) * 2
    assert document["install"]["source"] == "recorded"
    assert document["install"]["status"] == "passed"
    indexes = {index["name"]: index for index in document["indexes"]}
    assert set(indexes) == {"testpypi", "pypi"}
    for index in indexes.values():
        assert index["checked"] is True
        assert index["evidence"] == "fixture"
        assert set(index["distributions"]) == set(DISTRIBUTIONS)
        for distribution in DISTRIBUTIONS:
            observed = index["distributions"][distribution]
            assert observed["version"] == RELEASE_VERSION
            assert observed["result"] == "matched"
            assert observed["observed"] == observed["expected"]
    assert document["failures"] == []


@pytest.mark.parametrize("target", ["manifest", "companion", "install_evidence", "index_fixture"])
def test_output_cannot_overlap_closeout_inputs(tmp_path: Path, target: str) -> None:
    repo, manifest, evidence, fixture, _output = _passing_setup(tmp_path)
    destinations = {
        "manifest": manifest,
        "companion": manifest.with_name("release-candidate.sha256"),
        "install_evidence": evidence,
        "index_fixture": fixture,
    }
    destination = destinations[target]
    before = {path: path.read_bytes() for path in destinations.values()}

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, destination))

    assert status == 2
    for path, content in before.items():
        assert path.read_bytes() == content


def test_output_beside_the_manifest_is_allowed(tmp_path: Path) -> None:
    repo, manifest, evidence, fixture, _output = _passing_setup(tmp_path)
    output = manifest.parent / "release-closeout.json"

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 0
    assert _read(output)["result"] == "passed"


def test_output_inside_the_candidate_dist_dir_is_an_input_error(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    repo = _candidate_fixture(tmp_path)
    manifest = _write_candidate(repo)
    fixture = _write_index(repo, _manifest_indexes(repo, manifest))
    output = repo / "dist" / "closeout.json"

    def _unexpected() -> None:
        raise AssertionError("the output guard must run before the smoke preflight")

    monkeypatch.setattr(closeout, "_ensure_smoke_interpreter", _unexpected)

    status = closeout.main(
        [
            "--repo-root",
            str(repo),
            "--manifest",
            str(manifest),
            "--dist-dir",
            str(repo / "dist"),
            "--index-fixture",
            str(fixture),
            "--output",
            str(output),
            "--source-revision",
            "b" * 40,
        ]
    )

    assert status == 2
    assert not output.exists()
    assert "verified candidate directory" in capsys.readouterr().err


def test_manifest_without_a_filename_is_an_input_error(tmp_path: Path, capsys) -> None:
    repo, _manifest, evidence, fixture, output = _passing_setup(tmp_path)

    status = closeout.main(
        [
            "--repo-root",
            str(repo),
            "--manifest",
            "/",
            "--install-evidence",
            str(evidence),
            "--index-fixture",
            str(fixture),
            "--output",
            str(output),
            "--source-revision",
            "a" * 40,
        ]
    )

    assert status == 2
    assert not output.exists()
    assert "no filename" in capsys.readouterr().err


def test_missing_file_on_testpypi_blocks_closeout(tmp_path: Path) -> None:
    repo, manifest, evidence, _, output = _passing_setup(tmp_path)
    indexes = _matching_indexes()
    indexes[TESTPYPI] = _published_candidate(
        RELEASE_VERSION, omit=frozenset({("quickscale-core", "sdist")})
    )
    fixture = _write_index(repo, indexes)

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 1
    document = _read(output)
    assert document["result"] == "failed"
    assert any(
        "quickscale_core-0.90.0.tar.gz is not indexed" in failure
        for failure in document["failures"]
    )
    testpypi = next(index for index in document["indexes"] if index["name"] == "testpypi")
    assert testpypi["distributions"]["quickscale-core"]["result"] == "missing"


def test_changed_digest_on_pypi_blocks_closeout(tmp_path: Path) -> None:
    repo, manifest, evidence, _, output = _passing_setup(tmp_path)
    indexes = _matching_indexes()
    pypi = indexes[PYPI]
    pypi["quickscale-core"]["releases"][RELEASE_VERSION][0]["digests"]["sha256"] = "b" * 64
    fixture = _write_index(repo, indexes)

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 1
    document = _read(output)
    assert document["result"] == "failed"
    assert any("SHA-256" in failure for failure in document["failures"])
    index = next(index for index in document["indexes"] if index["name"] == "pypi")
    assert index["distributions"]["quickscale-core"]["result"] == "mismatched"


def test_extra_indexed_file_blocks_closeout(tmp_path: Path) -> None:
    repo, manifest, evidence, _, output = _passing_setup(tmp_path)
    indexes = _matching_indexes()
    indexes[PYPI]["quickscale-core"]["releases"][RELEASE_VERSION].append(
        {
            "filename": f"quickscale_core-{RELEASE_VERSION}-cp314-cp314-manylinux_2_17_x86_64.whl",
            "digests": {"sha256": "c" * 64},
            "size": 123,
        }
    )
    fixture = _write_index(repo, indexes)

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 1
    document = _read(output)
    assert any("is not in the candidate" in failure for failure in document["failures"])


def test_missing_release_version_blocks_closeout(tmp_path: Path) -> None:
    repo, manifest, evidence, _, output = _passing_setup(tmp_path)
    indexes = {
        TESTPYPI: _published_candidate("0.89.0"),
        PYPI: _published_candidate("0.89.0"),
    }
    fixture = _write_index(repo, indexes)

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 1
    document = _read(output)
    assert any(
        f"quickscale-core=={RELEASE_VERSION} is not indexed" in failure
        for failure in document["failures"]
    )


def test_unavailable_index_returns_incomplete(tmp_path: Path, monkeypatch) -> None:
    repo, manifest, output = _live_setup(tmp_path, monkeypatch)
    _commit_and_tag(repo, CANDIDATE_VERSION)

    def _unavailable(distribution: str, index_url: str) -> dict[str, object]:
        raise closeout.published.IndexUnavailableError(
            f"Index lookup failed for {distribution}: HTTP 503"
        )

    monkeypatch.setattr(closeout.published, "fetch_index_payload", _unavailable)
    monkeypatch.setattr(evidence.time, "sleep", lambda _seconds: None)

    status = closeout.main(
        _live_dist_arguments(repo, manifest, output, "--retries", "1", "--retry-delay", "0")
    )

    assert status == 2
    document = _read(output)
    assert document["result"] == "incomplete"
    assert any("HTTP 503" in failure for failure in document["failures"])


def test_fixture_mode_never_reads_the_network(tmp_path: Path, monkeypatch) -> None:
    repo, manifest, evidence, fixture, output = _passing_setup(tmp_path)

    def _network_call(*args: object, **kwargs: object) -> dict[str, object]:
        raise AssertionError("fixture mode must not read an index")

    monkeypatch.setattr(closeout.published, "fetch_index_payload", _network_call)

    assert closeout.main(_arguments(repo, manifest, evidence, fixture, output)) == 0


def test_fixture_missing_a_distribution_is_an_input_error(tmp_path: Path) -> None:
    repo, manifest, evidence, _, output = _passing_setup(tmp_path)
    indexes = _matching_indexes()
    del indexes[PYPI]["quickscale-ui"]
    fixture = _write_index(repo, indexes)

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 2
    assert not output.exists()


def test_install_evidence_for_another_manifest_blocks_closeout(tmp_path: Path) -> None:
    repo, manifest, _, fixture, output = _passing_setup(tmp_path)
    entries = _candidate_files(RELEASE_VERSION)
    evidence = _write_evidence(repo, manifest, entries, manifest_sha256="0" * 64)

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 1
    document = _read(output)
    assert document["install"]["status"] == "failed"
    assert any("manifest SHA-256" in failure for failure in document["failures"])


def test_install_evidence_with_other_wheels_blocks_closeout(tmp_path: Path) -> None:
    repo, manifest, _, fixture, output = _passing_setup(tmp_path)
    entries = _candidate_files(RELEASE_VERSION)
    evidence = _write_evidence(repo, manifest, entries, wheels=["unrelated-0.90.0.whl"])

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 1
    document = _read(output)
    assert any("wheels do not match" in failure for failure in document["failures"])


def test_malformed_install_evidence_is_an_input_error(tmp_path: Path) -> None:
    repo, manifest, _, fixture, output = _passing_setup(tmp_path)
    evidence = repo / "install-evidence.json"
    evidence.write_text("{not json", encoding="utf-8")

    assert closeout.main(_arguments(repo, manifest, evidence, fixture, output)) == 2
    assert not output.exists()


def _manifest_indexes(repo: Path, manifest: Path) -> dict[str, object]:
    document = json.loads(manifest.read_text(encoding="utf-8"))
    distributions = closeout.published.release_distributions(repo)
    grouped: dict[str, list[dict[str, object]]] = {name: [] for name in distributions}
    for entry in document["files"]:
        owner = closeout.published.candidate_distribution(entry["name"], distributions)
        assert owner is not None
        grouped[owner].append(entry)
    return {
        index: {
            distribution: {
                "releases": {
                    document["version"]: [
                        {
                            "filename": entry["name"],
                            "digests": {"sha256": entry["sha256"]},
                            "size": entry["size"],
                        }
                        for entry in grouped[distribution]
                    ]
                }
            }
            for distribution in distributions
        }
        for index in (TESTPYPI, PYPI)
    }


def test_dist_dir_runs_the_installed_smoke(tmp_path: Path, monkeypatch) -> None:
    repo = _candidate_fixture(tmp_path)
    manifest = _write_candidate(repo)
    fixture = _write_index(repo, _manifest_indexes(repo, manifest))
    output = tmp_path / "closeout.json"
    monkeypatch.setattr(closeout, "_ensure_smoke_interpreter", lambda: None)
    calls: list[tuple[Path, Path, Path]] = []

    def _smoke(
        repo: Path, dist: Path, candidate_manifest: Path
    ) -> subprocess.CompletedProcess[str]:
        calls.append((repo, dist, candidate_manifest))
        return subprocess.CompletedProcess([], 0, stdout="smoke ok\n", stderr="")

    monkeypatch.setattr(closeout, "run_smoke_command", _smoke)

    status = closeout.main(
        [
            "--repo-root",
            str(repo),
            "--manifest",
            str(manifest),
            "--dist-dir",
            str(repo / "dist"),
            "--index-fixture",
            str(fixture),
            "--output",
            str(output),
            "--source-revision",
            "b" * 40,
        ]
    )

    assert status == 0
    document = _read(output)
    assert document["install"]["source"] == "run"
    assert document["install"]["exit_code"] == 0
    assert document["install"]["command"] == "bash scripts/smoke_install.sh"
    assert calls and calls[0][2] == manifest


def test_tampered_dist_blocks_before_the_smoke(tmp_path: Path, monkeypatch) -> None:
    repo = _candidate_fixture(tmp_path)
    manifest = _write_candidate(repo)
    fixture = _write_index(repo, _manifest_indexes(repo, manifest))
    output = tmp_path / "closeout.json"
    monkeypatch.setattr(closeout, "_ensure_smoke_interpreter", lambda: None)
    wheel = next((repo / "dist").glob("*.whl"))
    wheel.write_bytes(wheel.read_bytes() + b"tampered")

    def _smoke(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise AssertionError("a tampered candidate must not be installed")

    monkeypatch.setattr(closeout, "run_smoke_command", _smoke)

    status = closeout.main(
        [
            "--repo-root",
            str(repo),
            "--manifest",
            str(manifest),
            "--dist-dir",
            str(repo / "dist"),
            "--index-fixture",
            str(fixture),
            "--output",
            str(output),
            "--source-revision",
            "b" * 40,
        ]
    )

    assert status == 1
    document = _read(output)
    assert document["install"]["status"] == "failed"
    assert any("SHA-256" in failure for failure in document["failures"])


def test_production_only_records_testpypi_as_unchecked(tmp_path: Path) -> None:
    repo, manifest, evidence, _, output = _passing_setup(tmp_path)
    indexes = _matching_indexes()
    indexes[TESTPYPI] = {}
    fixture = _write_index(repo, indexes)

    status = closeout.main(
        _arguments(repo, manifest, evidence, fixture, output, "--production-only")
    )

    assert status == 0
    document = _read(output)
    assert document["result"] == "passed"
    indexes = {index["name"]: index for index in document["indexes"]}
    assert indexes["pypi"]["checked"] is True
    assert indexes["testpypi"]["checked"] is False
    assert indexes["testpypi"]["reason"] == "production-only publication"


def _live_arguments(
    repo: Path,
    manifest: Path,
    evidence: Path,
    output: Path,
    *extra: str,
) -> list[str]:
    return [
        "--repo-root",
        str(repo),
        "--manifest",
        str(manifest),
        "--install-evidence",
        str(evidence),
        "--output",
        str(output),
        *extra,
    ]


def _mock_live_fetch(monkeypatch, indexes: dict[str, object]) -> None:
    def _fetch(distribution: str, index_url: str) -> dict[str, object]:
        return indexes[index_url][distribution]

    monkeypatch.setattr(closeout.published, "fetch_index_payload", _fetch)


def _smoke_ok(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], 0, stdout="smoke ok\n", stderr="")


def _live_setup(tmp_path: Path, monkeypatch) -> tuple[Path, Path, Path]:
    repo = _candidate_fixture(tmp_path)
    manifest = _write_candidate(repo)
    _mock_live_fetch(monkeypatch, _manifest_indexes(repo, manifest))
    monkeypatch.setattr(closeout, "_ensure_smoke_interpreter", lambda: None)
    monkeypatch.setattr(closeout, "run_smoke_command", _smoke_ok)
    return repo, manifest, tmp_path / "closeout.json"


def _live_dist_arguments(
    repo: Path,
    manifest: Path,
    output: Path,
    *extra: str,
) -> list[str]:
    return [
        "--repo-root",
        str(repo),
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(repo / "dist"),
        "--output",
        str(output),
        *extra,
    ]


def test_offline_rehearsal_never_runs_the_installed_smoke(tmp_path: Path, monkeypatch) -> None:
    repo, manifest, evidence, fixture, output = _passing_setup(tmp_path)

    def _smoke(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise AssertionError("an offline rehearsal must not run the installed smoke")

    monkeypatch.setattr(closeout, "run_smoke_command", _smoke)

    assert closeout.main(_arguments(repo, manifest, evidence, fixture, output)) == 0


def test_live_pass_records_the_tagged_revision(tmp_path: Path, monkeypatch) -> None:
    repo, manifest, output = _live_setup(tmp_path, monkeypatch)
    revision = _commit_and_tag(repo, CANDIDATE_VERSION)

    status = closeout.main(_live_dist_arguments(repo, manifest, output))

    assert status == 0
    document = _read(output)
    assert document["mode"] == "live"
    assert document["source"]["revision"] == revision
    assert document["source"]["tree_clean"] is True
    assert document["source"]["tags"] == [CANDIDATE_VERSION]
    for index in document["indexes"]:
        assert index["evidence"] == "live"


def test_live_closeout_rejects_an_untagged_revision(tmp_path: Path, monkeypatch, capsys) -> None:
    repo, manifest, output = _live_setup(tmp_path, monkeypatch)
    _commit_and_tag(repo, None)

    status = closeout.main(_live_dist_arguments(repo, manifest, output))

    assert status == 2
    assert not output.exists()
    assert "not tagged" in capsys.readouterr().err


def test_live_closeout_rejects_a_mismatched_source_revision(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    repo, manifest, output = _live_setup(tmp_path, monkeypatch)
    _commit_and_tag(repo, CANDIDATE_VERSION)

    status = closeout.main(
        _live_dist_arguments(
            repo,
            manifest,
            output,
            "--source-revision",
            "f" * 40,
        )
    )

    assert status == 2
    assert not output.exists()
    assert "must match" in capsys.readouterr().err


def test_live_closeout_rejects_a_dirty_checkout(tmp_path: Path, monkeypatch, capsys) -> None:
    repo, manifest, output = _live_setup(tmp_path, monkeypatch)
    _commit_and_tag(repo, CANDIDATE_VERSION)
    (repo / "untracked.txt").write_text("dirty", encoding="utf-8")

    status = closeout.main(_live_dist_arguments(repo, manifest, output))

    assert status == 2
    assert not output.exists()
    assert "uncommitted changes" in capsys.readouterr().err


def test_live_output_inside_the_tagged_checkout_is_an_input_error(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    repo, manifest, _output = _live_setup(tmp_path, monkeypatch)
    _commit_and_tag(repo, CANDIDATE_VERSION)
    version_file = repo / "VERSION"
    before = version_file.read_bytes()

    def _unexpected() -> None:
        raise AssertionError("the output guard must run before the smoke preflight")

    monkeypatch.setattr(closeout, "_ensure_smoke_interpreter", _unexpected)

    status = closeout.main(_live_dist_arguments(repo, manifest, version_file))

    assert status == 2
    assert version_file.read_bytes() == before
    assert "outside the tagged checkout" in capsys.readouterr().err


def test_transient_index_failure_recovers_on_retry(tmp_path: Path, monkeypatch) -> None:
    repo, manifest, install_evidence, fixture, output = _passing_setup(tmp_path)
    real_fetch = evidence._fetch
    attempts = 0
    delays: list[float] = []

    def _flaky(distribution: str, index_url: str, fixture_data: dict | None) -> dict:
        nonlocal attempts
        attempts += 1
        if attempts <= len(DISTRIBUTIONS) * 2:
            raise closeout.published.IndexUnavailableError("HTTP 503")
        return real_fetch(distribution, index_url, fixture_data)

    monkeypatch.setattr(evidence, "_fetch", _flaky)
    monkeypatch.setattr(evidence.time, "sleep", delays.append)

    status = closeout.main(
        _arguments(
            repo,
            manifest,
            install_evidence,
            fixture,
            output,
            "--retries",
            "1",
            "--retry-delay",
            "0",
        )
    )

    assert status == 0
    assert attempts == len(DISTRIBUTIONS) * 4
    assert delays == [0.0]
    document = _read(output)
    assert document["result"] == "passed"
    for index in document["indexes"]:
        for distribution in DISTRIBUTIONS:
            assert index["distributions"][distribution]["result"] == "matched"


def test_malformed_index_payload_returns_incomplete(tmp_path: Path) -> None:
    repo, manifest, evidence, _, output = _passing_setup(tmp_path)
    indexes = _matching_indexes()
    indexes[PYPI]["quickscale-core"] = {"releases": []}
    fixture = _write_index(repo, indexes)

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 2
    document = _read(output)
    assert document["result"] == "incomplete"
    assert any("Unexpected index payload" in failure for failure in document["failures"])
    assert not any("is not indexed" in failure for failure in document["failures"])


def test_empty_release_payload_still_blocks(tmp_path: Path) -> None:
    repo, manifest, evidence, _, output = _passing_setup(tmp_path)
    indexes = {
        url: {distribution: {"releases": {}} for distribution in DISTRIBUTIONS}
        for url in (TESTPYPI, PYPI)
    }
    fixture = _write_index(repo, indexes)

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 1
    document = _read(output)
    assert document["result"] == "failed"
    assert any("is not indexed" in failure for failure in document["failures"])


def test_missing_checksum_companion_is_an_input_error(tmp_path: Path) -> None:
    repo, manifest, evidence, fixture, output = _passing_setup(tmp_path)
    manifest.with_name("release-candidate.sha256").unlink()

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 2
    assert not output.exists()


def test_missing_dist_dir_is_an_input_error(tmp_path: Path, monkeypatch) -> None:
    repo = _candidate_fixture(tmp_path)
    manifest = _write_candidate(repo)
    fixture = _write_index(repo, _manifest_indexes(repo, manifest))
    output = tmp_path / "closeout.json"
    monkeypatch.setattr(closeout, "_ensure_smoke_interpreter", lambda: None)

    status = closeout.main(
        [
            "--repo-root",
            str(repo),
            "--manifest",
            str(manifest),
            "--dist-dir",
            str(repo / "missing-dist"),
            "--index-fixture",
            str(fixture),
            "--output",
            str(output),
            "--source-revision",
            "b" * 40,
        ]
    )

    assert status == 2
    assert not output.exists()


def test_confirmed_disagreement_survives_an_unreadable_index(tmp_path: Path) -> None:
    repo, manifest, evidence, _, output = _passing_setup(tmp_path)
    indexes = _matching_indexes()
    indexes[TESTPYPI]["quickscale-core"] = {"releases": []}
    indexes[PYPI] = _published_candidate(
        RELEASE_VERSION, omit=frozenset({("quickscale-core", "sdist")})
    )
    fixture = _write_index(repo, indexes)

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 1
    document = _read(output)
    assert document["result"] == "failed"
    assert any("is not indexed" in failure for failure in document["failures"])
    assert any("Unexpected index payload" in failure for failure in document["failures"])


def test_present_digest_mismatch_survives_a_malformed_release(tmp_path: Path) -> None:
    repo, manifest, evidence, _, output = _passing_setup(tmp_path)
    indexes = _matching_indexes()
    core = indexes[TESTPYPI]["quickscale-core"]
    core["releases"][RELEASE_VERSION][0]["digests"]["sha256"] = "b" * 64
    core["releases"]["0.89.0"] = "not-a-list"
    fixture = _write_index(repo, indexes)

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 1
    document = _read(output)
    assert document["result"] == "failed"
    assert any("SHA-256" in failure for failure in document["failures"])


def test_checksum_digest_disagreement_blocks_with_exit_one(tmp_path: Path) -> None:
    repo, manifest, evidence, fixture, output = _passing_setup(tmp_path)
    companion = manifest.with_name("release-candidate.sha256")
    lines = companion.read_text(encoding="utf-8").splitlines()
    _digest_value, _, filename = lines[0].partition("  ")
    lines[0] = f"{'d' * 64}  {filename}"
    companion.write_text("\n".join(lines) + "\n", encoding="utf-8")

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 1
    assert not output.exists()


@pytest.mark.parametrize("unreadable", [[], None])
def test_malformed_fixture_payload_does_not_hide_a_confirmed_disagreement(
    tmp_path: Path, unreadable: object
) -> None:
    repo, manifest, evidence, _, output = _passing_setup(tmp_path)
    indexes = _matching_indexes()
    indexes[TESTPYPI]["quickscale-ui"] = unreadable
    indexes[PYPI] = _published_candidate(
        RELEASE_VERSION, omit=frozenset({("quickscale-core", "sdist")})
    )
    fixture = _write_index(repo, indexes)

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 1
    document = _read(output)
    assert document["result"] == "failed"
    assert any(
        "Unexpected index payload for quickscale-ui" in failure for failure in document["failures"]
    )
    assert any("is not indexed" in failure for failure in document["failures"])
    testpypi = next(index for index in document["indexes"] if index["name"] == "testpypi")
    assert testpypi["distributions"]["quickscale-ui"]["result"] == "unreadable"
    assert testpypi["distributions"]["quickscale-ui"]["observed"] == {}
    pypi = next(index for index in document["indexes"] if index["name"] == "pypi")
    assert pypi["distributions"]["quickscale-core"]["result"] == "missing"


def test_live_closeout_sees_untracked_files_when_git_hides_them(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    repo, manifest, output = _live_setup(tmp_path, monkeypatch)
    _commit_and_tag(repo, CANDIDATE_VERSION)
    _run_git(repo, "config", "status.showUntrackedFiles", "no")
    (repo / "local.txt").write_text("local", encoding="utf-8")

    status = closeout.main(_live_dist_arguments(repo, manifest, output))

    assert status == 2
    assert not output.exists()
    assert "uncommitted changes" in capsys.readouterr().err


def test_smoke_timeout_is_incomplete(tmp_path: Path, monkeypatch) -> None:
    repo = _candidate_fixture(tmp_path)
    manifest = _write_candidate(repo)
    fixture = _write_index(repo, _manifest_indexes(repo, manifest))
    output = tmp_path / "closeout.json"
    monkeypatch.setattr(closeout, "_ensure_smoke_interpreter", lambda: None)

    def _timeout(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired("bash", 1)

    monkeypatch.setattr(closeout, "run_smoke_command", _timeout)

    status = closeout.main(
        [
            "--repo-root",
            str(repo),
            "--manifest",
            str(manifest),
            "--dist-dir",
            str(repo / "dist"),
            "--index-fixture",
            str(fixture),
            "--output",
            str(output),
            "--source-revision",
            "b" * 40,
        ]
    )

    assert status == 2
    document = _read(output)
    assert document["result"] == "incomplete"
    assert document["install"]["status"] == "unavailable"


def test_missing_smoke_backend_is_an_input_error(tmp_path: Path, monkeypatch) -> None:
    repo = _candidate_fixture(tmp_path)
    manifest = _write_candidate(repo)
    fixture = _write_index(repo, _manifest_indexes(repo, manifest))
    output = tmp_path / "closeout.json"

    def _missing_backend() -> None:
        raise closeout.CloseoutError(
            "missing packaging, poetry-core, markdown-it-py, mdit-py-plugins "
            "and readme-renderer[md]"
        )

    monkeypatch.setattr(closeout, "_ensure_smoke_interpreter", _missing_backend)

    status = closeout.main(
        [
            "--repo-root",
            str(repo),
            "--manifest",
            str(manifest),
            "--dist-dir",
            str(repo / "dist"),
            "--index-fixture",
            str(fixture),
            "--output",
            str(output),
            "--source-revision",
            "b" * 40,
        ]
    )

    assert status == 2
    assert not output.exists()


def test_smoke_interpreter_preflight_accepts_the_backends(monkeypatch) -> None:
    def _ok(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args[0], 0, stdout="", stderr="")

    monkeypatch.setattr(closeout.subprocess, "run", _ok)

    closeout._ensure_smoke_interpreter()


def test_smoke_interpreter_preflight_rejects_missing_backends(monkeypatch) -> None:
    def _failed(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args[0], 1, stdout="", stderr="ModuleNotFoundError: poetry.core"
        )

    monkeypatch.setattr(closeout.subprocess, "run", _failed)

    with pytest.raises(closeout.CloseoutError, match="mdit-py-plugins and readme-renderer"):
        closeout._ensure_smoke_interpreter()


def test_smoke_interpreter_preflight_rejects_missing_markdown_backend(monkeypatch) -> None:
    """A backend-less readme-renderer (no comrak) must fail the render probe."""

    def _backend_missing(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        command = args[0][2]  # type: ignore[index]
        returncode = 1 if "render(" in command else 0
        return subprocess.CompletedProcess(args[0], returncode, stdout="", stderr="")

    monkeypatch.setattr(closeout.subprocess, "run", _backend_missing)

    with pytest.raises(closeout.CloseoutError, match="readme-renderer\\[md\\]"):
        closeout._ensure_smoke_interpreter()


def test_smoke_interpreter_preflight_rejects_backend_missing_interpreter(
    tmp_path: Path, monkeypatch
) -> None:
    """Run the real preflight probe against an interpreter lacking comrak."""
    shadow = tmp_path / "shadow"
    shadow.mkdir()
    (shadow / "comrak.py").write_text('raise ImportError("comrak blocked")\n', encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(shadow))

    with pytest.raises(closeout.CloseoutError, match="readme-renderer\\[md\\]"):
        closeout._ensure_smoke_interpreter()


def test_smoke_interpreter_preflight_passes_under_optimization(monkeypatch) -> None:
    """The render probe is an explicit exit status, not an assert -O strips."""
    monkeypatch.setenv("PYTHONOPTIMIZE", "1")

    closeout._ensure_smoke_interpreter()


def test_smoke_interpreter_rejects_a_whitespace_path(monkeypatch) -> None:
    monkeypatch.setattr(closeout.sys, "executable", "/tmp/release checkout/python")

    with pytest.raises(closeout.CloseoutError, match="without whitespace"):
        closeout._ensure_smoke_interpreter()


def test_live_closeout_rejects_recorded_install_evidence(tmp_path: Path) -> None:
    repo, manifest, evidence, _, output = _passing_setup(tmp_path)
    _commit_and_tag(repo, RELEASE_VERSION)

    status = closeout.main(_live_arguments(repo, manifest, evidence, output))

    assert status == 2
    assert not output.exists()


def test_candidate_version_disagreement_returns_exit_one(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    entries = _candidate_files("0.91.0")
    manifest = _write_manifest(repo, "0.91.0", entries)
    _write_sums(manifest, entries)
    evidence = _write_evidence(repo, manifest, entries)
    fixture = _write_index(repo, _matching_indexes())
    output = tmp_path / "closeout.json"

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 1
    assert not output.exists()


def test_git_fixtures_ignore_ambient_signing(tmp_path: Path, monkeypatch) -> None:
    hooks = tmp_path / "ambient-hooks"
    hooks.mkdir()
    hook = hooks / "reference-transaction"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    config = tmp_path / "gitconfig"
    config.write_text(
        f"[core]\n\thooksPath = {hooks}\n"
        "[commit]\n\tgpgsign = true\n[tag]\n\tgpgsign = true\n"
        "[user]\n\tname = Ambient\n\temail = ambient@example.com\n"
        "[author]\n\tname = Ambient Author\n\temail = ambient-author@example.com\n"
        "[committer]\n\tname = Ambient Committer\n\temail = ambient-committer@example.com\n"
        "[gpg]\n\tprogram = false\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    tagged = _make_repo(tmp_path / "tagged")
    _commit_and_tag(tagged, RELEASE_VERSION)
    assert _run_git(tagged, "tag", "--points-at", "HEAD").strip() == RELEASE_VERSION
    assert _run_git(tagged, "log", "-1", "--format=%an <%ae>|%cn <%ce>") == (
        "Test <test@example.com>|Test <test@example.com>"
    )
    untagged = _make_repo(tmp_path / "untagged")
    _commit_and_tag(untagged, None)
    assert _run_git(untagged, "tag", "--points-at", "HEAD").strip() == ""


def test_malformed_checkout_version_is_an_input_error(tmp_path: Path) -> None:
    repo, manifest, evidence, fixture, output = _passing_setup(tmp_path)
    (repo / "VERSION").write_text("not-a-version\n", encoding="utf-8")

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 2
    assert not output.exists()


def test_non_utf8_checkout_version_is_an_input_error(tmp_path: Path) -> None:
    repo, manifest, evidence, fixture, output = _passing_setup(tmp_path)
    (repo / "VERSION").write_bytes(b"\xff")

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 2
    assert not output.exists()


def test_unicode_digit_checkout_version_is_an_input_error(tmp_path: Path) -> None:
    repo, manifest, evidence, fixture, output = _passing_setup(tmp_path)
    (repo / "VERSION").write_text("٠.٩٠.٠\n", encoding="utf-8")

    status = closeout.main(_arguments(repo, manifest, evidence, fixture, output))

    assert status == 2
    assert not output.exists()


@pytest.mark.parametrize("delay", ["nan", "inf", "1e20"])
def test_non_finite_retry_delay_is_an_input_error(tmp_path: Path, delay: str) -> None:
    repo, manifest, evidence, fixture, output = _passing_setup(tmp_path)

    status = closeout.main(
        _arguments(repo, manifest, evidence, fixture, output, "--retry-delay", delay)
    )

    assert status == 2
    assert not output.exists()


def test_missing_smoke_entry_point_is_an_input_error(tmp_path: Path, monkeypatch) -> None:
    repo = _candidate_fixture(tmp_path)
    manifest = _write_candidate(repo)
    fixture = _write_index(repo, _manifest_indexes(repo, manifest))
    output = tmp_path / "closeout.json"
    monkeypatch.setattr(closeout, "_ensure_smoke_interpreter", lambda: None)
    assert not (repo / "scripts" / "smoke_install.sh").exists()

    status = closeout.main(
        [
            "--repo-root",
            str(repo),
            "--manifest",
            str(manifest),
            "--dist-dir",
            str(repo / "dist"),
            "--index-fixture",
            str(fixture),
            "--output",
            str(output),
            "--source-revision",
            "b" * 40,
        ]
    )

    assert status == 2
    assert not output.exists()


def test_smoke_handoff_passes_the_candidate_inputs(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    captured = repo / "captured.txt"
    (repo / "scripts" / "smoke_install.sh").write_text(
        "#!/bin/sh\n"
        'printf "%s\\n" "$PYTHON" "$_QS_CANDIDATE_DIST_DIR" '
        '"$_QS_CANDIDATE_MANIFEST" > "$CAPTURE"\n',
        encoding="utf-8",
    )
    dist = repo / "dist"
    dist.mkdir()
    manifest = repo / "release-candidate.json"
    manifest.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("CAPTURE", str(captured))

    closeout.run_smoke_command(repo, dist, manifest)

    assert captured.read_text(encoding="utf-8").splitlines() == [
        sys.executable,
        str(dist),
        str(manifest),
    ]
