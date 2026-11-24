"""
Tests for the published-release gate (scripts/check_release_published.py).

Regression context: QuickScale 0.87.0 shipped a CLI whose generated projects
pin ``quickscale-core>=0.87.0,<0.88.0`` while ``quickscale-core`` 0.87.0 was
never published to PyPI, so every ``quickscale apply`` embedding a
core-dependent module died at ``poetry lock`` with "which doesn't match any
versions".  This gate makes that state a hard release failure.

A later release retry can leave a different build under an already-present
filename.  The gate therefore reconciles the verified release candidate's
filenames and SHA-256 values against the index, including files a previous
attempt uploaded, and retries transient index errors inside the same budget.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import ssl
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = REPO_ROOT / "scripts" / "check_release_published.py"
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
_SPEC = importlib.util.spec_from_file_location(
    "check_release_published", REPO_ROOT / "scripts" / "check_release_published.py"
)
assert _SPEC is not None and _SPEC.loader is not None
check_release_published = importlib.util.module_from_spec(_SPEC)
sys.modules["check_release_published"] = check_release_published
_SPEC.loader.exec_module(check_release_published)

DISTRIBUTIONS = ("quickscale-core", "quickscale-ui", "quickscale-cli", "quickscale")
KINDS = ("wheel", "sdist")
_DEFAULT_DIGEST = "a" * 64


def _make_repo(tmp_path: Path, version: str) -> Path:
    """
    Build a synthetic repo whose single module declares core (rule 39).

    The constraint is derived from ``VERSION``: floor = the release being
    published, ceiling = the next minor.
    """
    repo = tmp_path / "repo"
    (repo / "quickscale_modules" / "backups").mkdir(parents=True)
    (repo / "VERSION").write_text(f"{version}\n")
    (repo / "quickscale_modules" / "backups" / "module.yml").write_text(
        f'name: backups\nversion: "{version}"\ndependencies:\n  - quickscale-core\n'
    )
    scripts_dir = repo / "scripts"
    scripts_dir.mkdir()
    shutil.copyfile(
        REPO_ROOT / "scripts" / "gate_registry.json", scripts_dir / "gate_registry.json"
    )
    return repo


def _filename(distribution: str, version: str, kind: str) -> str:
    stem = distribution.replace("-", "_")
    if kind == "wheel":
        return f"{stem}-{version}-py3-none-any.whl"
    return f"{stem}-{version}.tar.gz"


def _index_entry(
    distribution: str, version: str, kind: str, digest: str = _DEFAULT_DIGEST
) -> dict[str, object]:
    return {
        "filename": _filename(distribution, version, kind),
        "digests": {"sha256": digest},
        "size": 123,
    }


def _candidate_entry(
    distribution: str, version: str, kind: str, digest: str = _DEFAULT_DIGEST
) -> dict[str, object]:
    return {
        "name": _filename(distribution, version, kind),
        "sha256": digest,
        "size": 123,
    }


def _published_versions(table: dict[str, list[str]]) -> dict[str, object]:
    """Return an index payload with one sdist per listed version."""
    return {
        distribution: {
            "releases": {
                version: [_index_entry(distribution, version, "sdist")] for version in versions
            }
        }
        for distribution, versions in table.items()
    }


def _candidate_files(version: str) -> list[dict[str, object]]:
    return [
        _candidate_entry(distribution, version, kind)
        for distribution in DISTRIBUTIONS
        for kind in KINDS
    ]


def _published_candidate(
    version: str, *, digest: str = _DEFAULT_DIGEST, omit: frozenset[tuple[str, str]] = frozenset()
) -> dict[str, object]:
    """Return an index payload matching one full candidate."""
    return {
        distribution: {
            "releases": {
                version: [
                    _index_entry(distribution, version, kind, digest)
                    for kind in KINDS
                    if (distribution, kind) not in omit
                ]
            }
        }
        for distribution in DISTRIBUTIONS
    }


def _write_manifest(repo: Path, version: str, entries: list[dict[str, object]]) -> Path:
    manifest = repo / "release-candidate.json"
    manifest.write_text(
        json.dumps(
            {"schema_version": 1, "version": version, "files": entries},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return manifest


@pytest.fixture
def fake_index(monkeypatch):
    """Patch the index read with an in-memory payload table."""

    def _install(payload: dict[str, object]):
        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            return payload.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)

    return _install


class TestConstraintSatisfaction:
    """Constraint evaluation against published versions."""

    @pytest.mark.parametrize(
        "spec,versions,expected",
        [
            (">=0.87.0,<0.88.0", ["0.86.0"], False),
            (">=0.87.0,<0.88.0", ["0.86.0", "0.87.0"], True),
            (">=0.87.0,<0.88.0", ["0.88.0"], False),
            (">=0.87.0,<0.88.0", ["0.87.3"], True),
            ("", ["0.86.0"], True),
            ("", [], False),
            ("^0.87.0", ["0.87.1"], True),
        ],
    )
    def test_constraint_is_satisfied(self, spec, versions, expected):
        assert check_release_published.constraint_is_satisfied(spec, versions) is expected

    def test_unsupported_operator_raises(self):
        with pytest.raises(check_release_published.CheckError):
            check_release_published._clause_holds((0, 87, 0), "@@", "0.87.0")


class TestReleasePublishedGate:
    """End-to-end behaviour of the gate against a synthetic repository."""

    def test_fails_when_core_is_unpublished(self, tmp_path, fake_index, capsys):
        """The exact 0.87.0 regression: CLI shipped, core missing from PyPI."""
        repo = _make_repo(tmp_path, "0.87.0")
        fake_index(
            _published_versions(
                {
                    "quickscale-core": ["0.86.0"],
                    "quickscale-cli": ["0.86.0", "0.87.0"],
                    "quickscale": ["0.86.0", "0.87.0"],
                }
            )
        )

        result = check_release_published.run_check(repo, "https://example.invalid")

        output = capsys.readouterr().out
        assert result.status == 1
        assert "quickscale-core==0.87.0 is not published" in output
        assert "module 'backups' pins quickscale-core>=0.87.0,<0.88.0" in output

    def test_fails_when_the_ui_kit_is_unpublished(self, tmp_path, fake_index, capsys):
        """A generated project pins the kit, so a missing kit breaks apply too."""
        repo = _make_repo(tmp_path, "0.87.0")
        published = ["0.86.0", "0.87.0"]
        fake_index(
            _published_versions(
                {
                    "quickscale-core": published,
                    "quickscale-ui": ["0.86.0"],
                    "quickscale-cli": published,
                    "quickscale": published,
                }
            )
        )

        result = check_release_published.run_check(repo, "https://example.invalid")

        output = capsys.readouterr().out
        assert result.status == 1
        assert "quickscale-ui==0.87.0 is not published" in output

    def test_passes_when_every_distribution_is_published(self, tmp_path, fake_index, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        published = ["0.86.0", "0.87.0"]
        fake_index(
            _published_versions(
                {
                    "quickscale-core": published,
                    "quickscale-ui": published,
                    "quickscale-cli": published,
                    "quickscale": published,
                }
            )
        )

        result = check_release_published.run_check(repo, "https://example.invalid")

        assert result.status == 0
        assert "All pinned QuickScale distributions are published" in (capsys.readouterr().out)

    def test_missing_modules_directory_is_a_configuration_error(self, tmp_path, fake_index):
        repo = tmp_path / "empty"
        repo.mkdir()
        (repo / "VERSION").write_text("0.87.0\n")
        scripts_dir = repo / "scripts"
        scripts_dir.mkdir()
        shutil.copyfile(
            REPO_ROOT / "scripts" / "gate_registry.json",
            scripts_dir / "gate_registry.json",
        )
        fake_index(_published_versions({"quickscale-core": ["0.87.0"]}))

        with pytest.raises(check_release_published.CheckError):
            check_release_published.run_check(repo, "https://example.invalid")

    def test_selected_repository_roster_drives_verification(self, tmp_path, fake_index, capsys):
        """--repo-root's roster decides which distributions are verified."""
        repo = _make_repo(tmp_path, "0.87.0")
        registry_path = repo / "scripts" / "gate_registry.json"
        document = json.loads(registry_path.read_text(encoding="utf-8"))
        for entry in document["packages"]["roots"]:
            if entry["name"] == "quickscale_ui":
                entry["release_order"] = None
        registry_path.write_text(json.dumps(document), encoding="utf-8")
        published = ["0.86.0", "0.87.0"]
        fake_index(
            _published_versions(
                {
                    "quickscale-core": published,
                    "quickscale-cli": published,
                    "quickscale": published,
                }
            )
        )

        result = check_release_published.run_check(repo, "https://example.invalid")

        assert result.status == 0
        assert "quickscale-ui==0.87.0" not in capsys.readouterr().out

    def test_main_reports_configuration_errors_as_exit_two(self, tmp_path):
        status = check_release_published.main(["--repo-root", str(tmp_path / "does-not-exist")])
        assert status == 2

    def test_current_repository_manifests_declare_a_core_constraint(self):
        """Guards the parser against manifest format drift."""
        constraints = check_release_published.collect_core_constraints(REPO_ROOT)
        assert "backups" in constraints
        assert constraints["backups"].startswith(">=")


class TestCandidateIndexReconciliation:
    """The verified candidate's files are compared with the index bytes."""

    def test_matching_candidate_files_pass(self, tmp_path, fake_index, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        fake_index(_published_candidate("0.87.0"))
        manifest = _write_manifest(repo, "0.87.0", _candidate_files("0.87.0"))

        result = check_release_published.run_check(repo, "https://example.invalid", manifest)

        output = capsys.readouterr().out
        assert result.status == 0
        assert "sha256 matches" in output
        assert "candidate files match the index" in output

    def test_partial_upload_is_retried_until_the_file_appears(self, tmp_path, monkeypatch, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        manifest = _write_manifest(repo, "0.87.0", _candidate_files("0.87.0"))
        attempts = {"count": 0}

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            attempts["count"] += 1
            if attempts["count"] <= 4:
                return _published_candidate(
                    "0.87.0", omit=frozenset({("quickscale-core", "sdist")})
                ).get(distribution, {"releases": {}})
            return _published_candidate("0.87.0").get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)
        monkeypatch.setattr(check_release_published.time, "sleep", lambda _: None)

        status = check_release_published.run_check_with_retries(
            repo,
            "https://example.invalid",
            retries=2,
            retry_delay=0.0,
            manifest_path=manifest,
        )

        output = capsys.readouterr().out
        assert status == 0
        assert "is not indexed" in output
        assert "retrying" in output

    def test_differing_digest_fails_without_retrying(self, tmp_path, monkeypatch, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        entries = _candidate_files("0.87.0")
        entries[0]["sha256"] = "b" * 64
        manifest = _write_manifest(repo, "0.87.0", entries)
        payload = _published_candidate("0.87.0")
        fetches = {"count": 0}

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            fetches["count"] += 1
            return payload.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)
        monkeypatch.setattr(check_release_published.time, "sleep", lambda _: None)

        status = check_release_published.run_check_with_retries(
            repo,
            "https://example.invalid",
            retries=3,
            retry_delay=0.0,
            manifest_path=manifest,
        )

        output = capsys.readouterr().out
        assert status == 1
        assert "index SHA-256" in output
        assert "retrying" not in output
        assert fetches["count"] == len(DISTRIBUTIONS)

    def test_persistently_missing_sdist_is_named_after_the_budget(
        self, tmp_path, monkeypatch, capsys
    ):
        repo = _make_repo(tmp_path, "0.87.0")
        manifest = _write_manifest(repo, "0.87.0", _candidate_files("0.87.0"))
        payload = _published_candidate("0.87.0", omit=frozenset({("quickscale-core", "sdist")}))

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            return payload.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)
        monkeypatch.setattr(check_release_published.time, "sleep", lambda _: None)

        status = check_release_published.run_check_with_retries(
            repo,
            "https://example.invalid",
            retries=2,
            retry_delay=0.0,
            manifest_path=manifest,
        )

        output = capsys.readouterr().out
        assert status == 1
        assert "retrying" in output
        assert "quickscale_core-0.87.0.tar.gz is not indexed" in output

    def test_terminal_mismatch_wins_over_a_missing_version(self, tmp_path, monkeypatch, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        manifest = _write_manifest(repo, "0.87.0", _candidate_files("0.87.0"))
        payload = {
            "quickscale-core": {
                "releases": {
                    "0.87.0": [
                        _index_entry("quickscale-core", "0.87.0", "wheel", "b" * 64),
                        _index_entry("quickscale-core", "0.87.0", "sdist"),
                    ]
                }
            }
        }
        fetches = {"count": 0}

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            fetches["count"] += 1
            return payload.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)
        monkeypatch.setattr(check_release_published.time, "sleep", lambda _: None)

        status = check_release_published.run_check_with_retries(
            repo,
            "https://example.invalid",
            retries=3,
            retry_delay=0.0,
            manifest_path=manifest,
        )

        output = capsys.readouterr().out
        assert status == 1
        assert "MISMATCH" in output
        assert "retrying" not in output
        assert fetches["count"] == len(DISTRIBUTIONS)

    def test_terminal_mismatch_survives_a_later_index_outage(self, tmp_path, monkeypatch, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        manifest = _write_manifest(repo, "0.87.0", _candidate_files("0.87.0"))
        core_payload = {
            "releases": {
                "0.87.0": [
                    _index_entry("quickscale-core", "0.87.0", "wheel", "b" * 64),
                    _index_entry("quickscale-core", "0.87.0", "sdist"),
                ]
            }
        }
        complete = _published_candidate("0.87.0")

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            if distribution == "quickscale-core":
                return core_payload
            if distribution == "quickscale-ui":
                raise check_release_published.IndexUnavailableError("index outage")
            return complete.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)
        monkeypatch.setattr(check_release_published.time, "sleep", lambda _: None)

        status = check_release_published.run_check_with_retries(
            repo,
            "https://example.invalid",
            retries=3,
            retry_delay=0.0,
            manifest_path=manifest,
        )

        output = capsys.readouterr().out
        assert status == 1
        assert "MISMATCH" in output
        assert "UNAVAILABLE" in output
        assert "retrying" not in output

    def test_terminal_mismatch_survives_a_hard_sibling_error(self, tmp_path, monkeypatch, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        manifest = _write_manifest(repo, "0.87.0", _candidate_files("0.87.0"))
        core_payload = {
            "releases": {
                "0.87.0": [
                    _index_entry("quickscale-core", "0.87.0", "wheel", "b" * 64),
                    _index_entry("quickscale-core", "0.87.0", "sdist"),
                ]
            }
        }
        complete = _published_candidate("0.87.0")

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            if distribution == "quickscale-core":
                return core_payload
            if distribution == "quickscale-ui":
                return {"releases": []}
            return complete.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)

        result = check_release_published.run_check(repo, "https://example.invalid", manifest)

        output = capsys.readouterr().out
        assert result.status == 1
        assert not result.retryable
        assert not result.incomplete
        assert "MISMATCH" in output
        assert "ERROR Unexpected index payload for quickscale-ui" in output

    def test_unreadable_distribution_does_not_claim_missing_files(
        self, tmp_path, monkeypatch, capsys
    ):
        repo = _make_repo(tmp_path, "0.87.0")
        manifest = _write_manifest(repo, "0.87.0", _candidate_files("0.87.0"))
        complete = _published_candidate("0.87.0")

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            if distribution == "quickscale-ui":
                raise check_release_published.IndexUnavailableError("index outage")
            return complete.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)

        status = check_release_published.run_check_with_retries(
            repo,
            "https://example.invalid",
            retries=0,
            retry_delay=0.0,
            manifest_path=manifest,
        )

        output = capsys.readouterr().out
        assert status == 2
        assert "UNAVAILABLE" in output
        assert "quickscale_ui-0.87.0-py3-none-any.whl is not indexed" not in output
        assert "quickscale_ui-0.87.0.tar.gz is not indexed" not in output

    def test_hard_payload_error_returns_exit_two(self, tmp_path, monkeypatch, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        complete = _published_candidate("0.87.0")

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            if distribution == "quickscale-ui":
                return {"releases": []}
            return complete.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)

        status = check_release_published.run_check_with_retries(
            repo, "https://example.invalid", retries=2, retry_delay=0.0
        )

        output = capsys.readouterr().out
        assert status == 2
        assert "ERROR Unexpected index payload for quickscale-ui" in output

    def test_usable_records_survive_a_malformed_sibling_record(self, tmp_path, monkeypatch, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        manifest = _write_manifest(repo, "0.87.0", _candidate_files("0.87.0"))
        core_payload = {
            "releases": {
                "0.87.0": [
                    _index_entry("quickscale-core", "0.87.0", "wheel", "b" * 64),
                    _index_entry("quickscale-core", "0.87.0", "sdist"),
                ],
                "0.86.0": [{"filename": "quickscale_core-0.86.0.tar.gz"}],
            }
        }
        complete = _published_candidate("0.87.0")

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            if distribution == "quickscale-core":
                return core_payload
            return complete.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)
        monkeypatch.setattr(check_release_published.time, "sleep", lambda _: None)

        status = check_release_published.run_check_with_retries(
            repo,
            "https://example.invalid",
            retries=3,
            retry_delay=0.0,
            manifest_path=manifest,
        )

        output = capsys.readouterr().out
        assert status == 1
        assert "MISMATCH quickscale_core-0.87.0-py3-none-any.whl" in output
        assert "no SHA-256 for quickscale_core-0.86.0.tar.gz" in output
        assert "retrying" not in output

    def test_hard_payload_error_stops_missing_version_retries(self, tmp_path, monkeypatch, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        complete = _published_candidate("0.87.0")
        sleeps = {"count": 0}

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            if distribution == "quickscale-ui":
                return {"releases": []}
            if distribution == "quickscale-cli":
                return {"releases": {}}
            return complete.get(distribution, {"releases": {}})

        def _sleep(_seconds: float) -> None:
            sleeps["count"] += 1

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)
        monkeypatch.setattr(check_release_published.time, "sleep", _sleep)

        status = check_release_published.run_check_with_retries(
            repo, "https://example.invalid", retries=3, retry_delay=0.0
        )

        assert status == 2
        assert sleeps["count"] == 0
        assert "ERROR Unexpected index payload for quickscale-ui" in (capsys.readouterr().out)

    def test_misbucketed_record_is_not_counted_as_published(self, tmp_path, monkeypatch, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        complete = _published_candidate("0.87.0")
        core_payload = {
            "releases": {"0.87.0": [_index_entry("quickscale-core", "0.86.0", "sdist")]}
        }

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            if distribution == "quickscale-core":
                return core_payload
            return complete.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)

        status = check_release_published.run_check_with_retries(
            repo, "https://example.invalid", retries=0, retry_delay=0.0
        )

        output = capsys.readouterr().out
        assert status == 2
        assert "malformed sdist filename for quickscale-core==0.87.0" in output
        assert "quickscale-core==0.87.0 is not published" not in output
        assert "module 'backups' pins quickscale-core" not in output

    def test_conflicting_digest_records_fail_regardless_of_order(
        self, tmp_path, monkeypatch, capsys
    ):
        repo = _make_repo(tmp_path, "0.87.0")
        first = _index_entry("quickscale-core", "0.87.0", "wheel", "a" * 64)
        second = _index_entry("quickscale-core", "0.87.0", "wheel", "b" * 64)
        sdist = _index_entry("quickscale-core", "0.87.0", "sdist")

        for records in ([first, second, sdist], [second, first, sdist]):
            payload = {
                "quickscale-core": {"releases": {"0.87.0": records}},
            }

            def _fetch(
                distribution: str, index_url: str, payload: dict[str, object] = payload
            ) -> dict[str, object]:
                return payload.get(distribution, {"releases": {}})

            monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)

            status = check_release_published.run_check_with_retries(
                repo, "https://example.invalid", retries=0, retry_delay=0.0
            )

            output = capsys.readouterr().out
            assert status == 2
            assert "Conflicting SHA-256 records for" in output
            assert "quickscale-core==0.87.0 is not published" not in output

    def test_malformed_sdist_tail_is_not_published_evidence(self, tmp_path, monkeypatch, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        complete = _published_candidate("0.87.0")
        core_payload = {
            "releases": {
                "0.87.0": [
                    {
                        "filename": "quickscale_core-0.87.0-1.tar.gz",
                        "digests": {"sha256": "a" * 64},
                        "size": 123,
                    }
                ]
            }
        }

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            if distribution == "quickscale-core":
                return core_payload
            return complete.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)

        status = check_release_published.run_check_with_retries(
            repo, "https://example.invalid", retries=0, retry_delay=0.0
        )

        output = capsys.readouterr().out
        assert status == 2
        assert "malformed sdist filename for quickscale-core==0.87.0" in output
        assert "quickscale-core==0.87.0 is not published" not in output

    def test_uppercase_sdist_suffix_is_not_published_evidence(self, tmp_path, monkeypatch, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        complete = _published_candidate("0.87.0")
        core_payload = {
            "releases": {
                "0.87.0": [
                    {
                        "filename": "quickscale_core-0.87.0.TAR.GZ",
                        "digests": {"sha256": "a" * 64},
                        "size": 123,
                    }
                ]
            }
        }

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            if distribution == "quickscale-core":
                return core_payload
            return complete.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)

        status = check_release_published.run_check_with_retries(
            repo, "https://example.invalid", retries=0, retry_delay=0.0
        )

        output = capsys.readouterr().out
        assert status == 2
        assert "not a wheel or sdist" in output
        assert "quickscale-core==0.87.0 is not published" not in output

    def test_partial_current_core_record_does_not_claim_unpublished(
        self, tmp_path, monkeypatch, capsys
    ):
        repo = _make_repo(tmp_path, "0.87.0")
        complete = _published_candidate("0.87.0")
        core_payload = {
            "releases": {
                "0.87.0": [{"filename": "quickscale_core-0.87.0.tar.gz"}],
            }
        }

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            if distribution == "quickscale-core":
                return core_payload
            return complete.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)

        status = check_release_published.run_check_with_retries(
            repo, "https://example.invalid", retries=0, retry_delay=0.0
        )

        output = capsys.readouterr().out
        assert status == 2
        assert "no SHA-256" in output
        assert "quickscale-core==0.87.0 is not published" not in output
        assert "module 'backups' pins quickscale-core" not in output
        assert "INCOMPLETE quickscale-core==0.87.0" in output

    def test_invalid_utf8_manifest_is_a_configuration_error(self, tmp_path):
        repo = _make_repo(tmp_path, "0.87.0")
        manifest = repo / "release-candidate.json"
        manifest.write_bytes(b"\xff\xfe{}")

        with pytest.raises(check_release_published.CheckError):
            check_release_published.run_check(repo, "https://example.invalid", manifest)
        assert (
            check_release_published.main(["--repo-root", str(repo), "--manifest", str(manifest)])
            == 2
        )

    def test_manifest_version_must_match_the_release(self, tmp_path, fake_index, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        fake_index(_published_candidate("0.87.0"))
        manifest = _write_manifest(repo, "0.86.0", _candidate_files("0.86.0"))

        result = check_release_published.run_check(repo, "https://example.invalid", manifest)

        output = capsys.readouterr().out
        assert result.status == 1
        assert "candidate manifest version 0.86.0 != released 0.87.0" in output

    def test_candidate_missing_a_wheel_is_refused(self, tmp_path, fake_index, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        fake_index(_published_candidate("0.87.0"))
        entries = [
            entry for entry in _candidate_files("0.87.0") if not str(entry["name"]).endswith(".whl")
        ]
        manifest = _write_manifest(repo, "0.87.0", entries)

        result = check_release_published.run_check(repo, "https://example.invalid", manifest)

        assert result.status == 1
        assert "candidate manifest has no wheel" in capsys.readouterr().out

    def test_candidate_file_outside_the_roster_is_refused(self, tmp_path, fake_index, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        fake_index(_published_candidate("0.87.0"))
        entries = _candidate_files("0.87.0")
        entries.append(_candidate_entry("quickscale-devtools", "0.87.0", "sdist"))
        manifest = _write_manifest(repo, "0.87.0", entries)

        result = check_release_published.run_check(repo, "https://example.invalid", manifest)

        assert result.status == 1
        assert "names no release distribution" in capsys.readouterr().out


class TestTestPyPIPromotionEvidence:
    """The promotion gate reads the same candidate evidence from TestPyPI."""

    TESTPYPI_INDEX = "https://test.pypi.org/pypi"

    def test_complete_testpypi_evidence_passes(self, tmp_path, monkeypatch, capsys):
        repo = _make_repo(tmp_path, "0.87.0")
        manifest = _write_manifest(repo, "0.87.0", _candidate_files("0.87.0"))
        payload = _published_candidate("0.87.0")
        seen: list[str] = []

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            seen.append(index_url)
            return payload.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)

        status = check_release_published.main(
            [
                "--repo-root",
                str(repo),
                "--index-url",
                self.TESTPYPI_INDEX,
                "--manifest",
                str(manifest),
            ]
        )

        output = capsys.readouterr().out
        assert status == 0
        assert seen == [self.TESTPYPI_INDEX] * len(DISTRIBUTIONS)
        assert self.TESTPYPI_INDEX in output
        assert "candidate files match the index" in output

    def test_partial_testpypi_upload_blocks_promotion(self, tmp_path, monkeypatch, capsys):
        """A staging upload that missed one candidate file is not promotion evidence."""
        repo = _make_repo(tmp_path, "0.87.0")
        manifest = _write_manifest(repo, "0.87.0", _candidate_files("0.87.0"))
        payload = _published_candidate("0.87.0", omit=frozenset({("quickscale-core", "sdist")}))

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            return payload.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)
        monkeypatch.setattr(check_release_published.time, "sleep", lambda _: None)

        status = check_release_published.run_check_with_retries(
            repo,
            self.TESTPYPI_INDEX,
            retries=1,
            retry_delay=0.0,
            manifest_path=manifest,
        )

        output = capsys.readouterr().out
        assert status == 1
        assert "quickscale_core-0.87.0.tar.gz is not indexed" in output


class TestRetries:
    """Retry loop used while PyPI catches up after a publish."""

    def test_retries_until_the_index_catches_up(self, tmp_path, monkeypatch):
        repo = _make_repo(tmp_path, "0.87.0")
        attempts = {"count": 0}

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            attempts["count"] += 1
            if attempts["count"] <= 3:
                return _published_versions({"quickscale-core": ["0.86.0"]}).get(
                    distribution, {"releases": {}}
                )
            return _published_versions(
                {
                    "quickscale-core": ["0.86.0", "0.87.0"],
                    "quickscale-ui": ["0.87.0"],
                    "quickscale-cli": ["0.87.0"],
                    "quickscale": ["0.87.0"],
                }
            ).get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)
        monkeypatch.setattr(check_release_published.time, "sleep", lambda _: None)

        status = check_release_published.run_check_with_retries(
            repo, "https://example.invalid", retries=3, retry_delay=0.0
        )

        assert status == 0

    def test_gives_up_after_the_final_retry(self, tmp_path, monkeypatch):
        repo = _make_repo(tmp_path, "0.87.0")
        monkeypatch.setattr(
            check_release_published,
            "fetch_index_payload",
            lambda distribution, index_url: _published_versions(
                {"quickscale-core": ["0.86.0"]}
            ).get(distribution, {"releases": {}}),
        )
        monkeypatch.setattr(check_release_published.time, "sleep", lambda _: None)

        status = check_release_published.run_check_with_retries(
            repo, "https://example.invalid", retries=2, retry_delay=0.0
        )

        assert status == 1

    def test_transient_index_error_is_retried(self, tmp_path, monkeypatch):
        repo = _make_repo(tmp_path, "0.87.0")
        attempts = {"count": 0}
        payload = _published_candidate("0.87.0")

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            attempts["count"] += 1
            if attempts["count"] <= 2:
                raise check_release_published.IndexUnavailableError("connection reset")
            return payload.get(distribution, {"releases": {}})

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)
        monkeypatch.setattr(check_release_published.time, "sleep", lambda _: None)

        status = check_release_published.run_check_with_retries(
            repo, "https://example.invalid", retries=2, retry_delay=0.0
        )

        assert status == 0
        assert attempts["count"] > 2

    def test_transient_index_error_exhausts_the_budget(self, tmp_path, monkeypatch, capsys):
        repo = _make_repo(tmp_path, "0.87.0")

        def _fetch(distribution: str, index_url: str) -> dict[str, object]:
            raise check_release_published.IndexUnavailableError("index outage")

        monkeypatch.setattr(check_release_published, "fetch_index_payload", _fetch)
        monkeypatch.setattr(check_release_published.time, "sleep", lambda _: None)

        status = check_release_published.run_check_with_retries(
            repo, "https://example.invalid", retries=2, retry_delay=0.0
        )

        output = capsys.readouterr().out
        assert status == 2
        assert "UNAVAILABLE" in output
        assert "index outage" in output


class TestDependencyBoundary:
    """Presence-only modes stay usable without candidate-only dependencies."""

    def test_help_starts_without_site_packages(self):
        result = subprocess.run(
            [sys.executable, "-S", "-E", "-B", str(_SCRIPT), "--help"],
            capture_output=True,
            text=True,
            timeout=60,
        )

        assert result.returncode == 0, result.stderr
        assert "usage:" in result.stdout

    def test_manifest_mode_reports_missing_packaging(self, tmp_path):
        manifest = tmp_path / "release-candidate.json"
        manifest.write_text(
            '{"schema_version": 1, "version": "0.87.0", "files": []}',
            encoding="utf-8",
        )

        result = subprocess.run(
            [
                sys.executable,
                "-S",
                "-E",
                "-B",
                str(_SCRIPT),
                "--repo-root",
                str(REPO_ROOT),
                "--manifest",
                str(manifest),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )

        assert result.returncode == 2
        assert "requires the 'packaging' dependency" in result.stderr


class TestIndexErrorClassification:
    """Transport failures retry; unexpected payloads fail closed."""

    def test_url_error_is_transient(self, monkeypatch):
        def _raise(*args, **kwargs):
            raise urllib.error.URLError("connection refused")

        monkeypatch.setattr(check_release_published.urllib.request, "urlopen", _raise)

        with pytest.raises(check_release_published.IndexUnavailableError):
            check_release_published.fetch_index_payload("quickscale", "https://x.invalid")

    def test_tls_eof_during_body_read_is_transient(self, monkeypatch):
        class BrokenResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, *args, **kwargs):
                raise ssl.SSLEOFError("unexpected eof")

        monkeypatch.setattr(
            check_release_published.urllib.request,
            "urlopen",
            lambda *args, **kwargs: BrokenResponse(),
        )

        with pytest.raises(check_release_published.IndexUnavailableError):
            check_release_published.fetch_index_payload("quickscale", "https://x.invalid")

    def test_not_found_is_an_empty_release_set(self, monkeypatch):
        error = urllib.error.HTTPError("https://x.invalid", 404, "missing", {}, None)

        def _raise(*args, **kwargs):
            raise error

        monkeypatch.setattr(check_release_published.urllib.request, "urlopen", _raise)

        assert check_release_published.fetch_index_payload("quickscale", "https://x.invalid") == {
            "releases": {}
        }

    @pytest.mark.parametrize("status", [429, 500, 503])
    def test_rate_limit_and_server_errors_are_transient(self, monkeypatch, status):
        error = urllib.error.HTTPError("https://x.invalid", status, "unavailable", {}, None)

        def _raise(*args, **kwargs):
            raise error

        monkeypatch.setattr(check_release_published.urllib.request, "urlopen", _raise)

        with pytest.raises(check_release_published.IndexUnavailableError):
            check_release_published.fetch_index_payload("quickscale", "https://x.invalid")

    def test_client_error_is_terminal(self, monkeypatch):
        error = urllib.error.HTTPError("https://x.invalid", 403, "forbidden", {}, None)

        def _raise(*args, **kwargs):
            raise error

        monkeypatch.setattr(check_release_published.urllib.request, "urlopen", _raise)

        with pytest.raises(check_release_published.CheckError) as raised:
            check_release_published.fetch_index_payload("quickscale", "https://x.invalid")
        assert not isinstance(raised.value, check_release_published.IndexUnavailableError)

    def test_missing_digest_is_recorded_as_a_problem(self):
        payload = {"releases": {"0.87.0": [{"filename": "quickscale-0.87.0.tar.gz"}]}}

        parsed, problems = check_release_published.parse_index_releases("quickscale", payload)

        assert parsed == {"0.87.0": {}}
        assert any("no SHA-256" in problem for problem in problems)
