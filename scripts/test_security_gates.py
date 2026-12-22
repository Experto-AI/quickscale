"""
Focused tests for the fail-closed security gate infrastructure.

These tests cover the wrapper's contract and adjudication logic without
requiring network access or rerunning the scanners.
"""

from __future__ import annotations

import ast
import fnmatch
import hashlib
import json
import sys
import tomllib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import _security_gates_adjudication as adjudication
import _security_gates_bandit as bandit_module
import _security_gates_probes as probes_module
import _security_gates_support as support
import _security_gates_trivy as trivy_module
import pytest

import scripts.check_security_gates as gates
from scripts.check_security_gates import (
    ROOT,
    GateError,
    _adjudicate,
    _load_suppressions,
    _lock_inventory,
    _probe_lock,
    strict_json,
)


@pytest.fixture(autouse=True)
def _isolated_cache(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep every security-gate cache write inside the test's temporary directory."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


def _prime_trivy_database() -> None:
    """Write a fresh completion marker and database so no refresh is attempted."""
    cache = trivy_module._database_cache_directory()
    (cache / "db").mkdir(parents=True, exist_ok=True)
    (cache / "db" / "trivy.db").write_bytes(b"database")
    (cache / trivy_module.DATABASE_MARKER_NAME).touch()


@contextmanager
def _ready_database(_trivy: Path) -> Iterator[int]:
    """Keep report-validation controls independent of the Trivy database cache."""
    yield 0


def test_strict_json_rejects_duplicate_keys() -> None:
    """Duplicate JSON keys must not be silently accepted."""
    with pytest.raises(GateError, match="duplicate JSON key"):
        strict_json('{"version": "1", "version": "2"}', source="probe")


def test_strict_json_rejects_trailing_data() -> None:
    """Trailing JSON data must fail closed."""
    with pytest.raises(GateError, match="malformed JSON"):
        strict_json('{"ok": true}\nfalse', source="probe")


def test_probe_lock_is_parseable_and_contains_exact_probe_package(tmp_path: Path) -> None:
    """The synthetic Trivy probe lock must identify the observed package/version."""
    lock_path = tmp_path / "poetry.lock"
    _probe_lock(lock_path)
    document = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    package = document["package"][0]
    assert (package["name"], package["version"]) == ("sqlparse", "0.5.5")


def test_lock_inventory_uses_dev_only_sentinel() -> None:
    """The dependency gate must prove that a dev-only package was scanned."""
    _inventory, sentinel, expects_dev = _lock_inventory(ROOT / "poetry.lock")
    assert (sentinel, expects_dev) == ("ast-serialize", True)


def test_source_roots_discover_every_shipped_module() -> None:
    """Bandit scan roots derive from the module workspace manifests (rule 37)."""
    roots = gates._source_roots()
    for package in (
        "quickscale",
        "quickscale_cli",
        "quickscale_core",
        "quickscale_devtools",
        "quickscale_ui",
    ):
        assert ROOT / package / "src" in roots
    discovered = {
        entry
        for entry in gates.MODULES_ROOT.iterdir()
        if entry.is_dir() and (entry / "module.yml").is_file()
    }
    module_roots = {path.parent for path in roots if path.parent.parent == gates.MODULES_ROOT}
    assert module_roots == discovered
    assert module_roots, "no module source roots were discovered"


def test_source_roots_reject_incomplete_module_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A module directory without module.yml fails closed instead of being skipped."""
    (tmp_path / "broken").mkdir()
    monkeypatch.setattr(bandit_module, "MODULES_ROOT", tmp_path)
    with pytest.raises(GateError, match="without module.yml"):
        gates._discover_module_source_roots()


def _bandit_finding_for_entry(entry: dict) -> dict:
    """Return a realistic finding the ledger entry must account for."""
    if entry["code_identity"] == adjudication.FILE_SCOPE:
        line = 10_000
        fingerprint = hashlib.sha256(
            f"bandit|{entry['project']}|{entry['path']}|{entry['finding_id']}|line={line}".encode()
        ).hexdigest()
    else:
        line = int(entry["code_identity"].removeprefix("line="))
        fingerprint = entry["fingerprint"]
    return {
        "scanner": "bandit",
        "finding_id": entry["finding_id"],
        "project": entry["project"],
        "path": entry["path"],
        "code_identity": f"line={line}",
        "fingerprint": fingerprint,
    }


def _kit_entry(finding_id: str = "B308") -> dict:
    return next(
        entry
        for entry in _load_suppressions()
        if entry["project"] == adjudication.KIT_PROJECT and entry["finding_id"] == finding_id
    )


def _write_ledger(path: Path, *entries: dict) -> None:
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "description": "probe",
                "suppressions": list(entries),
            }
        ),
        encoding="utf-8",
    )


def test_adjudication_accounts_for_every_ledger_entry() -> None:
    """Every ledger entry accounts for a realistic finding, file-keyed kit entries included."""
    findings = [
        _bandit_finding_for_entry(entry)
        if entry["scanner"] == "bandit"
        else {
            key: entry[key]
            for key in (
                "scanner",
                "finding_id",
                "project",
                "path",
                "package",
                "installed_version",
                "fingerprint",
            )
        }
        for entry in _load_suppressions()
    ]
    unsuppressed, suppressed = _adjudicate(findings, executed_scanners={"bandit", "trivy"})
    assert unsuppressed == []
    assert suppressed == findings


def test_kit_suppressions_are_keyed_by_file_and_test_id() -> None:
    """The kit ledger has one file-keyed entry per file and Bandit test ID."""
    kit_entries = [
        entry for entry in _load_suppressions() if entry["project"] == adjudication.KIT_PROJECT
    ]
    assert kit_entries
    assert {entry["code_identity"] for entry in kit_entries} == {adjudication.FILE_SCOPE}
    identities = [(entry["path"], entry["finding_id"]) for entry in kit_entries]
    assert len(identities) == len(set(identities))


def test_file_keyed_suppression_survives_a_line_shift(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Moving a suppressed kit line needs no ledger edit."""
    entry = _kit_entry()
    monkeypatch.setattr(adjudication, "_load_suppressions", lambda: [entry])
    finding = {
        "scanner": "bandit",
        "finding_id": entry["finding_id"],
        "project": entry["project"],
        "path": entry["path"],
        "code_identity": "line=9999",
        "fingerprint": "shifted-line",
    }
    unsuppressed, suppressed = _adjudicate([finding], executed_scanners={"bandit"})
    assert unsuppressed == []
    assert suppressed == [finding]


def test_file_keyed_suppression_accounts_for_multiple_findings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One file-keyed entry may cover several findings of its rule in the file."""
    entry = _kit_entry()
    monkeypatch.setattr(adjudication, "_load_suppressions", lambda: [entry])
    findings = [
        {
            "scanner": "bandit",
            "finding_id": entry["finding_id"],
            "project": entry["project"],
            "path": entry["path"],
            "code_identity": f"line={line}",
            "fingerprint": f"line-{line}",
        }
        for line in (10, 20, 30)
    ]
    unsuppressed, suppressed = _adjudicate(findings, executed_scanners={"bandit"})
    assert unsuppressed == []
    assert suppressed == findings


def test_file_keyed_suppression_does_not_cover_a_new_test_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A finding of another Bandit rule in the same file is still unsuppressed."""
    entry = _kit_entry()
    monkeypatch.setattr(adjudication, "_load_suppressions", lambda: [entry])
    suppressed_finding = {
        "scanner": "bandit",
        "finding_id": entry["finding_id"],
        "project": entry["project"],
        "path": entry["path"],
        "code_identity": "line=1",
        "fingerprint": "suppressed",
    }
    new_finding = {
        "scanner": "bandit",
        "finding_id": "B602",
        "project": entry["project"],
        "path": entry["path"],
        "code_identity": "line=2",
        "fingerprint": "new",
    }
    unsuppressed, suppressed = _adjudicate(
        [suppressed_finding, new_finding], executed_scanners={"bandit"}
    )
    assert unsuppressed == [new_finding]
    assert suppressed == [suppressed_finding]


def test_static_gate_fails_on_a_new_finding_in_a_suppressed_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The gate reports an unledgered rule even beside a file-keyed suppression."""
    entry = _kit_entry()
    monkeypatch.setattr(adjudication, "_load_suppressions", lambda: [entry])
    suppressed_finding = {
        "scanner": "bandit",
        "finding_id": entry["finding_id"],
        "project": entry["project"],
        "path": entry["path"],
        "code_identity": "line=1",
        "fingerprint": "suppressed",
    }
    new_finding = {
        "scanner": "bandit",
        "finding_id": "B602",
        "project": entry["project"],
        "path": entry["path"],
        "code_identity": "line=2",
        "fingerprint": "new",
    }
    monkeypatch.setattr(
        bandit_module, "_bandit_scan", lambda: ([suppressed_finding, new_finding], {})
    )
    with pytest.raises(GateError, match="B602"):
        gates.static_gate()


def test_adjudication_rejects_a_stale_file_keyed_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A file-keyed suppression that matches no finding is an infrastructure failure."""
    entry = _kit_entry()
    monkeypatch.setattr(adjudication, "_load_suppressions", lambda: [entry])
    with pytest.raises(GateError, match="suppression cardinality failure"):
        _adjudicate([], executed_scanners={"bandit"})


def test_load_suppressions_refuses_a_line_keyed_kit_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A new line-pinned quickscale_ui entry is refused in favor of the file form."""
    entry = dict(_kit_entry(), code_identity="line=350")
    path = tmp_path / "suppressions.json"
    _write_ledger(path, entry)
    monkeypatch.setattr(adjudication, "SUPPRESSIONS_PATH", path)
    with pytest.raises(GateError, match="keyed by file and test ID"):
        _load_suppressions()


def test_load_suppressions_refuses_a_file_entry_with_a_foreign_fingerprint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file-keyed entry's fingerprint must match its canonical file identity."""
    entry = dict(_kit_entry(), fingerprint="foreign")
    path = tmp_path / "suppressions.json"
    _write_ledger(path, entry)
    monkeypatch.setattr(adjudication, "SUPPRESSIONS_PATH", path)
    with pytest.raises(GateError, match="fingerprint does not match"):
        _load_suppressions()


def test_adjudication_rejects_stale_entries(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every suppression for an executed scanner must match exactly once."""
    entry = {
        "scanner": "bandit",
        "finding_id": "B105",
        "project": "probe",
        "path": "probe.py",
        "code_identity": "line=1",
        "fingerprint": "stale",
    }
    monkeypatch.setattr(adjudication, "_load_suppressions", lambda: [entry])
    with pytest.raises(GateError, match="suppression cardinality failure"):
        _adjudicate(
            [
                {
                    "scanner": "bandit",
                    "finding_id": "B105",
                    "project": "probe",
                    "path": "probe.py",
                    "code_identity": "line=1",
                    "fingerprint": "unrelated",
                }
            ],
            executed_scanners={"bandit"},
        )


def test_adjudication_rejects_stale_entry_when_scanner_is_clean(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A clean executed scanner must not make its stale suppressions disappear."""
    entry = {
        "scanner": "bandit",
        "fingerprint": "stale",
    }
    monkeypatch.setattr(adjudication, "_load_suppressions", lambda: [entry])
    with pytest.raises(GateError, match="suppression cardinality failure"):
        _adjudicate([], executed_scanners={"bandit"})


def test_trivy_scan_accepts_clean_report(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A valid clean report returns no findings and preserves scan evidence."""
    _prime_trivy_database()
    report = {
        "SchemaVersion": 2,
        "Trivy": {"Version": "0.74.0"},
        "ArtifactName": "poetry.lock",
        "Results": [
            {
                "Target": "poetry.lock",
                "Type": "poetry",
                "Packages": [{"Name": "sentinel", "Version": "1"}],
                "Vulnerabilities": [],
            }
        ],
    }
    monkeypatch.setattr(
        trivy_module, "_lock_inventory", lambda _path: ({("sentinel", "1")}, "sentinel", False)
    )
    monkeypatch.setattr(
        support,
        "run_command",
        lambda *_args, **_kwargs: gates.Completed(0, json.dumps(report), ""),
    )
    findings, evidence = gates._trivy_scan(Path("trivy"), "probe", tmp_path / "poetry.lock")
    assert findings == []
    assert evidence["include_dev_deps"] is True


def test_trivy_scan_rejects_infrastructure_exit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Unexpected scanner exits are infrastructure failures, not findings."""
    _prime_trivy_database()
    monkeypatch.setattr(trivy_module, "_lock_inventory", lambda _path: (set(), "sentinel", False))
    monkeypatch.setattr(
        support,
        "run_command",
        lambda *_args, **_kwargs: gates.Completed(2, "", "database unavailable"),
    )
    with pytest.raises(GateError, match="infrastructure failure"):
        gates._trivy_scan(Path("trivy"), "probe", tmp_path / "poetry.lock")


def test_trivy_version_check_keeps_the_version_only_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The pinned CLI rejects scan flags on --version, so the check stays minimal."""
    commands: list[list[str]] = []

    def _run(argv: list[str], **_kwargs: object) -> support.Completed:
        commands.append(list(argv))
        return support.Completed(0, "Version: 0.74.0\n", "")

    monkeypatch.setattr(support, "acquire_verified_archive", lambda **_kwargs: Path("archive"))
    monkeypatch.setattr(
        support, "extract_archive_executable", lambda *_args, **_kwargs: Path("trivy")
    )
    monkeypatch.setattr(support, "run_command", _run)
    assert gates.acquire_trivy() == Path("trivy")
    assert commands == [
        [
            "trivy",
            "--version",
            "--cache-dir",
            str(trivy_module._database_cache_directory()),
        ]
    ]


@pytest.mark.parametrize(
    ("system", "machine", "archive", "digest"),
    [
        (
            "Linux",
            "x86_64",
            "trivy_0.74.0_Linux-64bit.tar.gz",
            "2ae6fe3ee734b7fdf11335663e18c75ea12dccc76062f09f164a3b0f8be4371a",
        ),
        (
            "Linux",
            "aarch64",
            "trivy_0.74.0_Linux-ARM64.tar.gz",
            "b94ce1976bbf3c15b514b605ee88be7c6d94a29be2302847ff01cb794d47aad5",
        ),
        (
            "Darwin",
            "x86_64",
            "trivy_0.74.0_macOS-64bit.tar.gz",
            "472816f6888dda689d075c30254d4210b4d1035acf365aa72332f584c2f60485",
        ),
        (
            "Darwin",
            "arm64",
            "trivy_0.74.0_macOS-ARM64.tar.gz",
            "1caada5e0e2091909357c7525d3aa76f4b660b13821bc143b190c7483e31cc11",
        ),
    ],
)
def test_trivy_asset_matches_supported_host_release_manifest(
    monkeypatch: pytest.MonkeyPatch,
    system: str,
    machine: str,
    archive: str,
    digest: str,
) -> None:
    """Every documented native host selects its checksum-pinned release asset."""
    monkeypatch.setattr(gates.platform, "system", lambda: system)
    monkeypatch.setattr(gates.platform, "machine", lambda: machine)
    assert gates._trivy_asset() == (archive, digest)


def test_trivy_asset_rejects_unsupported_native_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An undocumented native host fails explicitly rather than skipping the gate."""
    monkeypatch.setattr(gates.platform, "system", lambda: "Windows")
    monkeypatch.setattr(gates.platform, "machine", lambda: "AMD64")
    with pytest.raises(GateError, match="unsupported Trivy host Windows/amd64"):
        gates._trivy_asset()


def test_run_command_timeout_is_fail_closed() -> None:
    """A timed-out scanner command is terminated and reported as infrastructure failure."""
    with pytest.raises(GateError, match="command timed out"):
        gates.run_command(
            [sys.executable, "-c", "import time; time.sleep(5)"],
            timeout=0.05,
        )


def test_bandit_scan_binds_categories_and_forbids_exit_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bandit invocation must include all category IDs and ignore-nosec only."""
    commands: list[list[str]] = []

    def fake_run(argv: list[str], **_kwargs: object) -> gates.Completed:
        commands.append(argv)
        if argv[1:] == ["--version"]:
            return gates.Completed(0, "bandit 1.9.4", "")
        if argv[1:] == ["--help"]:
            return gates.Completed(0, " ".join(gates.BANDIT_TESTS), "")
        return gates.Completed(0, '{"results": []}', "")

    monkeypatch.setattr(support, "run_command", fake_run)
    monkeypatch.setattr(bandit_module, "_source_files", lambda: [Path("source.py")])
    findings, evidence = gates._bandit_scan()
    assert findings == []
    assert set(evidence["tests"]) == {
        test_id for ids in gates.CATEGORY_TESTS.values() for test_id in ids
    }
    scan_command = commands[-1]
    assert "--ignore-nosec" in scan_command
    assert "--exit-zero" not in scan_command


def test_main_rejects_conflicting_mode_selectors() -> None:
    """Contradictory positional and option modes must fail instead of winning by order."""
    with pytest.raises(SystemExit, match="2"):
        gates.main(["static", "--mode", "dependency"])


def test_generated_dockerfile_is_a_real_generated_project(tmp_path: Path) -> None:
    """The misconfiguration target is the Dockerfile a fresh project emits."""
    dockerfile = gates._generated_dockerfile(tmp_path)
    assert dockerfile.is_file()
    assert dockerfile.read_text(encoding="utf-8").startswith("# syntax=docker/dockerfile:1")


def _misconfig_payload(dockerfile: Path, *, misconfigurations: list[dict]) -> str:
    return json.dumps(
        {
            "SchemaVersion": 2,
            "Trivy": {"Version": "0.74.0"},
            "ArtifactName": str(dockerfile),
            "Results": [
                {
                    "Target": dockerfile.name,
                    "Type": "dockerfile",
                    "MisconfSummary": {"Successes": 20, "Failures": len(misconfigurations)},
                    "Misconfigurations": misconfigurations,
                }
            ],
        }
    )


def test_misconfig_scan_accepts_a_clean_generated_dockerfile(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A clean generated Dockerfile returns no findings and check evidence."""
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("FROM python:3.14-slim\n", encoding="utf-8")
    monkeypatch.setattr(
        support,
        "run_command",
        lambda *_args, **_kwargs: gates.Completed(
            0, _misconfig_payload(dockerfile, misconfigurations=[]), ""
        ),
    )
    findings, evidence = gates._trivy_misconfig_scan(Path("trivy"), dockerfile)
    assert findings == []
    assert evidence["checks_evaluated"] == 20


def test_misconfig_scan_reports_high_severity_findings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A high-severity finding is returned as a blocking record."""
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("FROM ubuntu:latest\nUSER root\n", encoding="utf-8")
    finding = {"ID": "DS-0002", "Severity": "HIGH", "Status": "FAIL", "Title": "root user"}
    monkeypatch.setattr(
        support,
        "run_command",
        lambda *_args, **_kwargs: gates.Completed(
            1, _misconfig_payload(dockerfile, misconfigurations=[finding]), ""
        ),
    )
    findings, evidence = gates._trivy_misconfig_scan(Path("trivy"), dockerfile)
    assert [item["finding_id"] for item in findings] == ["DS-0002"]
    assert evidence["blocking_findings"] == 1


def test_misconfig_scan_rejects_exit_status_report_disagreement(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An exit status that disagrees with the report fails closed."""
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("FROM python:3.14-slim\n", encoding="utf-8")
    monkeypatch.setattr(
        support,
        "run_command",
        lambda *_args, **_kwargs: gates.Completed(
            1, _misconfig_payload(dockerfile, misconfigurations=[]), ""
        ),
    )
    with pytest.raises(GateError, match="disagrees with its report"):
        gates._trivy_misconfig_scan(Path("trivy"), dockerfile)


def test_misconfig_scan_rejects_the_wrong_artifact(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A report about another file fails closed."""
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("FROM python:3.14-slim\n", encoding="utf-8")
    payload = json.loads(_misconfig_payload(dockerfile, misconfigurations=[]))
    payload["ArtifactName"] = str(tmp_path / "other" / "Dockerfile")
    monkeypatch.setattr(
        support,
        "run_command",
        lambda *_args, **_kwargs: gates.Completed(0, json.dumps(payload), ""),
    )
    with pytest.raises(GateError, match="wrong artifact"):
        gates._trivy_misconfig_scan(Path("trivy"), dockerfile)


def test_misconfig_scan_rejects_infrastructure_exit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Unexpected scanner exits are infrastructure failures, not findings."""
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("FROM python:3.14-slim\n", encoding="utf-8")
    monkeypatch.setattr(
        support,
        "run_command",
        lambda *_args, **_kwargs: gates.Completed(2, "", "checks bundle unavailable"),
    )
    with pytest.raises(GateError, match="infrastructure failure"):
        gates._trivy_misconfig_scan(Path("trivy"), dockerfile)


def test_probe_cases_bind_a_blocking_misconfiguration_control() -> None:
    """The misconfiguration control names a blocking check at the pinned version."""
    probes = json.loads(gates.PROBES_PATH.read_text(encoding="utf-8"))
    probe = probes["trivy_config"]
    assert probe["scanner_version"] == gates.TRIVY_VERSION
    assert probe["severity"] in gates.MISCONFIG_SEVERITIES
    assert probe["check_id"] == "DS-0002"


def test_dependency_gate_propagates_misconfiguration_findings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A blocking misconfiguration finding fails the dependency gate itself."""
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("FROM ubuntu:latest\nUSER root\n", encoding="utf-8")
    finding = {
        "scanner": "trivy",
        "project": "generated-dockerfile",
        "target": "Dockerfile",
        "finding_id": "DS-0002",
        "severity": "HIGH",
        "title": "Image user should not be 'root'",
    }
    monkeypatch.setattr(support, "_new_temp_dir", lambda _prefix: tmp_path)
    # The live ledger's entries are stale against this synthetic zero-finding scan.
    monkeypatch.setattr(adjudication, "_load_suppressions", lambda: [])
    monkeypatch.setattr(trivy_module, "_generated_dockerfile", lambda _destination: dockerfile)
    monkeypatch.setattr(trivy_module, "acquire_trivy", lambda: Path("trivy"))
    monkeypatch.setattr(trivy_module, "_trivy_scan", lambda *_args: ([], {"project": "root"}))
    monkeypatch.setattr(
        trivy_module,
        "_trivy_misconfig_scan",
        lambda *_args: ([finding], {"project": "generated-dockerfile"}),
    )
    with pytest.raises(gates.FindingsError, match="DS-0002"):
        gates.dependency_gate()


# ---------------------------------------------------------------------------
# Retired split-control diagnostics — behavior owned here
# ---------------------------------------------------------------------------

#: ``(module, facade module name)`` for every private sibling; a sibling must
#: never import its own facade back.
SPLIT_SIBLINGS = {
    "_security_gates_adjudication": "check_security_gates",
    "_security_gates_bandit": "check_security_gates",
    "_security_gates_probes": "check_security_gates",
    "_security_gates_support": "check_security_gates",
    "_security_gates_trivy": "check_security_gates",
}


def test_split_siblings_never_import_their_facade() -> None:
    """Siblings reach collaborators through defining siblings, never the facade."""
    for module_name, facade in SPLIT_SIBLINGS.items():
        module = __import__(module_name)
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[-1] != facade, (module_name, node.lineno)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[-1] != facade, (module_name, node.lineno)


_STANDARD_LOCK = ({("sentinel", "1")}, "sentinel", False)
_SENTINEL_ONLY_LOCK = (set(), "sentinel", False)


def _valid_trivy_report() -> dict:
    return {
        "SchemaVersion": 2,
        "Trivy": {"Version": "0.74.0"},
        "ArtifactName": "poetry.lock",
        "Results": [
            {
                "Target": "poetry.lock",
                "Type": "poetry",
                "Packages": [{"Name": "sentinel", "Version": "1"}],
                "Vulnerabilities": [],
            }
        ],
    }


def _mutated_trivy_report(change) -> dict:
    report = _valid_trivy_report()
    change(report)
    return report


#: ``(case, report, lock inventory, expected exact message)``.
TRIVY_REJECTION_CASES = (
    ("schema", lambda: [], _STANDARD_LOCK, "unexpected Trivy JSON schema for probe"),
    (
        "version",
        lambda: _mutated_trivy_report(
            lambda report: report["Trivy"].__setitem__("Version", "0.73.0")
        ),
        _STANDARD_LOCK,
        "Trivy JSON version mismatch for probe",
    ),
    (
        "artifact",
        lambda: _mutated_trivy_report(
            lambda report: report.__setitem__("ArtifactName", "other.lock")
        ),
        _STANDARD_LOCK,
        "Trivy scanned the wrong artifact for probe",
    ),
    (
        "target",
        lambda: _mutated_trivy_report(
            lambda report: report["Results"][0].__setitem__("Target", "other.lock")
        ),
        _STANDARD_LOCK,
        "Trivy report contains an unexpected target for probe",
    ),
    (
        "no-inventory",
        lambda: _mutated_trivy_report(lambda report: report["Results"][0].pop("Packages")),
        _STANDARD_LOCK,
        "Trivy report has no package inventory for probe",
    ),
    (
        "sentinel",
        lambda: _mutated_trivy_report(
            lambda report: report["Results"][0].__setitem__("Packages", [])
        ),
        _SENTINEL_ONLY_LOCK,
        "Trivy dev/package sentinel is missing for probe: sentinel",
    ),
    (
        "findings",
        lambda: _mutated_trivy_report(
            lambda report: report["Results"][0].__setitem__("Vulnerabilities", "nope")
        ),
        _STANDARD_LOCK,
        "invalid Trivy findings for probe",
    ),
)


@pytest.mark.parametrize(
    ("report_factory", "lock_inventory", "message"),
    [case[1:] for case in TRIVY_REJECTION_CASES],
    ids=[case[0] for case in TRIVY_REJECTION_CASES],
)
def test_trivy_scan_rejections_keep_their_exact_messages(
    report_factory,
    lock_inventory: tuple[set[tuple[str, str]], str, bool],
    message: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every Trivy validation failure keeps its exact wording."""
    monkeypatch.setattr(trivy_module, "_lock_inventory", lambda _path: lock_inventory)
    monkeypatch.setattr(trivy_module, "_database_ready", _ready_database)
    monkeypatch.setattr(
        support,
        "run_command",
        lambda *_args, **_kwargs: gates.Completed(0, json.dumps(report_factory()), ""),
    )
    with pytest.raises(GateError) as excinfo:
        gates._trivy_scan(Path("trivy"), "probe", Path("poetry.lock"))
    assert str(excinfo.value) == message


def test_adjudication_stale_message_is_exact(monkeypatch: pytest.MonkeyPatch) -> None:
    """A stale suppression keeps its exact cardinality diagnostic."""
    entry = {
        "scanner": "bandit",
        "finding_id": "B105",
        "project": "probe",
        "path": "probe.py",
        "code_identity": "line=1",
        "fingerprint": "stale",
    }
    finding = {
        "scanner": "bandit",
        "finding_id": "B105",
        "project": "probe",
        "path": "probe.py",
        "code_identity": "line=1",
        "fingerprint": "unrelated",
    }
    monkeypatch.setattr(adjudication, "_load_suppressions", lambda: [entry])
    with pytest.raises(GateError) as excinfo:
        gates._adjudicate([finding], executed_scanners={"bandit"})
    assert str(excinfo.value) == "suppression cardinality failure (zero or multiple matches): stale"


def test_adjudication_scanner_message_is_exact() -> None:
    """A finding from an unexecuted scanner keeps its exact diagnostic."""
    with pytest.raises(GateError) as excinfo:
        gates._adjudicate([{"scanner": "trivy"}], executed_scanners={"bandit"})
    assert str(excinfo.value) == "findings include a scanner that was not executed"


def _probe_case_document(**overrides) -> dict:
    document = {
        "schema_version": 1,
        "trivy": {
            "scanner_version": "0.74.0",
            "package": "sqlparse",
            "version": "0.5.5",
            "advisory": "CVE-1",
        },
        "trivy_config": {"scanner_version": "0.74.0", "check_id": "DS-0002", "severity": "HIGH"},
        "bandit": {"version": "1.9.4", "test_id": "B602", "line": 1},
    }
    document.update(overrides)
    return document


_TRIVY_PROBE_RECORD = {
    "scanner_version": "0.74.0",
    "package": "sqlparse",
    "version": "0.5.5",
    "advisory": "CVE-1",
}
_TRIVY_CONFIG_RECORD = {"scanner_version": "0.74.0", "check_id": "DS-0002", "severity": "HIGH"}

#: ``(case, overrides, expected exact message)``.
PROBE_REJECTION_CASES = (
    ("schema", {"schema_version": 2}, "invalid security probe case schema"),
    (
        "missing-record",
        {"trivy": None},
        "security probe cases must contain Trivy, Trivy-config, and Bandit records",
    ),
    ("missing-identity", {"trivy": {}}, "security probe cases omit required finding identities"),
    (
        "version",
        {"trivy": {**_TRIVY_PROBE_RECORD, "scanner_version": "0.73.0"}},
        "security probe scanner versions do not match the pinned tools",
    ),
    (
        "severity",
        {"trivy_config": {**_TRIVY_CONFIG_RECORD, "severity": "LOW"}},
        "security probe misconfiguration severity is not blocking",
    ),
)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [case[1:] for case in PROBE_REJECTION_CASES],
    ids=[case[0] for case in PROBE_REJECTION_CASES],
)
def test_probe_case_rejections_keep_their_exact_messages(
    overrides: dict,
    message: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Every probe-case schema failure keeps its exact wording."""
    document = _probe_case_document(**overrides)
    probes_path = tmp_path / "probe_cases.json"
    probes_path.write_text(json.dumps(document), encoding="utf-8")
    monkeypatch.setattr(probes_module, "PROBES_PATH", probes_path)
    with pytest.raises(GateError) as excinfo:
        probes_module._load_probe_cases()
    assert str(excinfo.value) == message


def test_main_requires_a_scanner_mode(capsys: pytest.CaptureFixture[str]) -> None:
    """The CLI keeps its exact usage error and exit code."""
    with pytest.raises(SystemExit) as excinfo:
        gates.main([])
    assert excinfo.value.code == 2
    assert capsys.readouterr().err.splitlines()[-1].endswith("error: a scanner mode is required")


def test_conflicting_mode_selectors_keep_their_exact_message(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Contradictory positional and option modes fail with the exact message."""
    with pytest.raises(SystemExit) as excinfo:
        gates.main(["static", "--mode", "dependency"])
    assert excinfo.value.code == 2
    assert "error: positional mode and --mode must agree" in capsys.readouterr().err


#: The pre-split docstring is the ``--help`` description (``main`` passes
#: ``__doc__`` to ``ArgumentParser``), so it is a user-visible contract.
V89_CLI_DESCRIPTION = (
    "\n"
    "Run QuickScale's fail-closed dependency and static-security gates.\n"
    "\n"
    "The wrapper intentionally owns scanner acquisition and adjudication.  Callers\n"
    "must not need to know how Trivy is downloaded, which files are scanned, or how\n"
    "the accountable suppression ledger is interpreted.\n"
)

#: The complete ``--help`` output captured with ``prog == "check_security_gates.py"``.
V89_HELP_TEXT = (
    "usage: check_security_gates.py [-h]\n"
    "                               [--mode {dependency,dependency-vulnerabilities,static,"
    "static-analysis,security-static-analysis,negative-probes,security-negative-probes}]\n"
    "                               [{dependency,dependency-vulnerabilities,static,"
    "static-analysis,security-static-analysis,negative-probes,security-negative-probes}]\n"
    "\n"
    "Run QuickScale's fail-closed dependency and static-security gates. The wrapper\n"
    "intentionally owns scanner acquisition and adjudication. Callers must not need\n"
    "to know how Trivy is downloaded, which files are scanned, or how the\n"
    "accountable suppression ledger is interpreted.\n"
    "\n"
    "positional arguments:\n"
    "  {dependency,dependency-vulnerabilities,static,static-analysis,"
    "security-static-analysis,negative-probes,security-negative-probes}\n"
    "\n"
    "options:\n"
    "  -h, --help            show this help message and exit\n"
    "  --mode {dependency,dependency-vulnerabilities,static,static-analysis,"
    "security-static-analysis,negative-probes,security-negative-probes}\n"
)


def test_module_docstring_is_the_cli_description() -> None:
    """The docstring that backs ``--help`` stays the user-visible text."""
    assert gates.__doc__ == V89_CLI_DESCRIPTION


def test_help_output_is_byte_identical(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The complete ``--help`` output is a user-visible contract."""
    monkeypatch.setattr(sys, "argv", ["check_security_gates.py"])
    # Python 3.14's argparse derives ``prog`` from ``__main__.__spec__``; pin it
    # to the simple-script path so the captured program name is stable under
    # ``python -m pytest``.
    monkeypatch.setattr(sys.modules["__main__"], "__spec__", None)
    with pytest.raises(SystemExit) as excinfo:
        gates.main(["--help"])
    assert excinfo.value.code == 0
    assert capsys.readouterr().out == V89_HELP_TEXT


def test_trigger_inputs_watch_every_split_sibling() -> None:
    """A sibling-only implementation change still matches the gate's declared trigger inputs."""
    repo_root = Path(gates.__file__).resolve().parent.parent
    registry = json.loads(
        (repo_root / "scripts" / "gate_registry.json").read_text(encoding="utf-8")
    )
    gate = next(
        entry for entry in registry["gates"] if entry["id"] == "check-security-static-analysis"
    )
    patterns = gate["trigger_inputs"]
    siblings = sorted((repo_root / "scripts").glob("_security_gates_*.py"))
    assert siblings
    unmatched = [
        path.relative_to(repo_root).as_posix()
        for path in siblings
        if not any(
            fnmatch.fnmatchcase(path.relative_to(repo_root).as_posix(), pattern)
            for pattern in patterns
        )
    ]
    assert unmatched == []
    sibling_patterns = [pattern for pattern in patterns if pattern.startswith("scripts/_")]
    assert sibling_patterns
