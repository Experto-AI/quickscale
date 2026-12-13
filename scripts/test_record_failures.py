"""Contract tests for the failure-replay helper used by `make retry`."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import record_failures

SCRIPT = Path(record_failures.__file__).resolve()


def _write_lastfailed(root: Path, entries: dict[str, bool]) -> Path:
    cache = root / ".pytest_cache" / "v" / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / "lastfailed"
    target.write_text(json.dumps(entries), encoding="utf-8")
    return target


@pytest.fixture
def fake_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Build a repo layout with the four rootdir shapes the helper knows."""
    (tmp_path / "quickscale_core" / "tests").mkdir(parents=True)
    (tmp_path / "quickscale_cli" / "tests").mkdir(parents=True)
    (tmp_path / "quickscale_modules" / "blog" / "tests").mkdir(parents=True)
    monkeypatch.setattr(record_failures, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(
        record_failures, "RECORD_PATH", tmp_path / ".quickscale" / "last-failures.json"
    )
    return tmp_path


def test_roots_cover_core_cli_and_every_module(fake_repo: Path) -> None:
    kinds = {kind: path.name for kind, path in record_failures._roots()}
    assert kinds["core"] == "quickscale_core"
    assert kinds["cli"] == "quickscale_cli"
    assert kinds["ui"] == "quickscale_ui"
    assert kinds["module"] == "blog"


def test_node_ids_become_a_keyword_expression(fake_repo: Path) -> None:
    """
    Reduce node ids to bare function names.

    The make targets already pass a test directory positionally, so a raw node
    id would add a second selection instead of narrowing the first.
    """
    names = record_failures._test_names(
        [
            "tests/test_a.py::TestThing::test_alpha",
            "tests/test_b.py::test_beta[case-1]",
            "tests/test_c.py::test_beta[case-2]",
        ]
    )
    assert names == ["test_alpha", "test_beta"]


def test_repro_commands_are_shaped_per_root_kind(fake_repo: Path) -> None:
    _write_lastfailed(fake_repo / "quickscale_core", {"tests/test_x.py::test_one": True})
    _write_lastfailed(
        fake_repo / "quickscale_modules" / "blog", {"tests/test_y.py::test_two": True}
    )
    record = record_failures._collect("integration")
    repros = {entry["kind"]: entry["repro"] for entry in record["entries"]}
    # A core failure maps to test-unit even though the integration stage
    # surfaced it: `make test-integration` only runs module suites.
    assert repros["core"] == "make test-unit SECTIONS=core K=test_one"
    assert repros["module"] == "make test-integration MODULE=blog K=test_two"


def test_e2e_stage_maps_core_and_cli_roots_to_the_e2e_target(fake_repo: Path) -> None:
    _write_lastfailed(fake_repo / "quickscale_cli", {"tests/test_e2e.py::test_flow": True})
    record = record_failures._collect("e2e")
    assert record["entries"][0]["repro"] == "make test-e2e K=test_flow"


def test_keyword_with_shell_metacharacters_is_quoted(fake_repo: Path) -> None:
    """The repro string is executed by `make retry`, so it must be shell-safe."""
    _write_lastfailed(fake_repo / "quickscale_core", {"tests/t.py::test_a": True})
    _write_lastfailed(fake_repo / "quickscale_cli", {"tests/t.py::test_b": True})
    for entry in record_failures._collect("unit")["entries"]:
        assert entry["repro"].count("K=") == 1
    # Multiple names collapse into one quoted -k expression.
    _write_lastfailed(
        fake_repo / "quickscale_core",
        {"tests/t.py::test_a": True, "tests/t.py::test_b": True},
    )
    core = record_failures._collect("unit")["entries"][0]
    assert core["repro"].endswith("K='test_a or test_b'")


def test_passing_entries_in_the_cache_are_ignored(fake_repo: Path) -> None:
    """Pytest stores cleared tests as falsy values; those are not failures."""
    _write_lastfailed(
        fake_repo / "quickscale_cli",
        {"tests/test_x.py::test_kept": True, "tests/test_x.py::test_cleared": False},
    )
    record = record_failures._collect("unit")
    assert record["entries"][0]["ids"] == ["tests/test_x.py::test_kept"]


def test_stale_caches_are_excluded_by_the_since_bound(fake_repo: Path) -> None:
    """
    Exclude caches this run never touched.

    Pytest keeps lastfailed until a run clears it, so an untouched cache holds
    failures from an unrelated session; replaying those is worse than nothing.
    """
    cache = _write_lastfailed(fake_repo / "quickscale_core", {"tests/t.py::test_old": True})
    import os

    os.utime(cache, (1_000_000, 1_000_000))
    assert record_failures._collect("unit", since=2_000_000)["entries"] == []
    assert record_failures._collect("unit", since=None)["entries"] != []


def test_replay_without_a_record_refuses_to_guess(fake_repo: Path, capsys) -> None:
    """No record file must not silently replay whatever the caches still hold."""
    _write_lastfailed(fake_repo / "quickscale_core", {"tests/t.py::test_ancient": True})
    exit_code = record_failures.main(["replay"])
    assert exit_code == 0
    output = capsys.readouterr().out
    assert "No recorded failures" in output
    assert "test_ancient" not in output


def test_record_then_replay_round_trips(fake_repo: Path, capsys) -> None:
    _write_lastfailed(fake_repo / "quickscale_cli", {"tests/t.py::test_round": True})
    assert record_failures.main(["record", "--stage", "coverage"]) == 0
    capsys.readouterr()
    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.strip() == "make test-unit SECTIONS=cli K=test_round"


def test_replay_falls_back_to_a_stage_command_when_no_cache_exists(fake_repo: Path, capsys) -> None:
    """Stages running with -p no:cacheprovider still get a usable rerun command."""
    assert record_failures.main(["record", "--stage", "integration"]) == 0
    capsys.readouterr()
    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.strip() == "make ci ONLY=integration"


def test_unreadable_record_reports_instead_of_crashing(fake_repo: Path, capsys) -> None:
    record_failures.RECORD_PATH.parent.mkdir(parents=True, exist_ok=True)
    record_failures.RECORD_PATH.write_text("{not json", encoding="utf-8")
    assert record_failures.main(["replay"]) == 2
    assert "unreadable" in capsys.readouterr().err


def test_forced_failed_section_gets_a_section_level_repro(fake_repo: Path) -> None:
    """A coverage-only failure has no node ids but must still replay the section."""
    failed = fake_repo / "failed-sections.txt"
    failed.write_text("core\nui\n", encoding="utf-8")
    record = record_failures._collect("unit", failed_sections_file=failed)
    by_kind = {entry["kind"]: entry for entry in record["entries"]}
    assert by_kind["core"]["ids"] == []
    assert by_kind["core"]["repro"] == "make test-unit SECTIONS=core"
    assert by_kind["ui"]["repro"] == "make test-unit SECTIONS=ui"


def test_failed_section_with_a_cache_keeps_the_narrowed_repro(fake_repo: Path) -> None:
    _write_lastfailed(fake_repo / "quickscale_core", {"tests/t.py::test_one": True})
    failed = fake_repo / "failed-sections.txt"
    failed.write_text("core\nui\n", encoding="utf-8")
    record = record_failures._collect("unit", failed_sections_file=failed)
    by_kind = {entry["kind"]: entry for entry in record["entries"]}
    assert by_kind["core"]["repro"] == "make test-unit SECTIONS=core K=test_one"
    assert by_kind["ui"]["ids"] == []


def test_record_with_failed_sections_file_replays_each_section(fake_repo: Path, capsys) -> None:
    failed = fake_repo / "failed-sections.txt"
    failed.write_text("cli\nui\n", encoding="utf-8")
    assert (
        record_failures.main(["record", "--stage", "unit", "--failed-sections-file", str(failed)])
        == 0
    )
    capsys.readouterr()
    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "make test-unit SECTIONS=cli",
        "make test-unit SECTIONS=ui",
    ]


def test_record_clear_when_empty_removes_the_record(fake_repo: Path, capsys) -> None:
    """A successful retry must not leave a stage fallback for the next retry."""
    assert record_failures.main(["record", "--stage", "unit"]) == 0
    assert record_failures.RECORD_PATH.is_file()
    capsys.readouterr()
    assert record_failures.main(["record", "--stage", "unit", "--clear-when-empty"]) == 0
    assert not record_failures.RECORD_PATH.exists()


def test_stage_command_reports_the_recorded_stage(fake_repo: Path, capsys) -> None:
    assert record_failures.main(["record", "--stage", "coverage"]) == 0
    capsys.readouterr()
    assert record_failures.main(["stage"]) == 0
    assert capsys.readouterr().out.strip() == "coverage"


def test_stage_command_defaults_to_unit_without_a_record(fake_repo: Path, capsys) -> None:
    assert record_failures.main(["stage"]) == 0
    assert capsys.readouterr().out.strip() == "unit"


def _record(
    stage: str,
    recorded_at: str,
    *,
    entries: list[dict] | None = None,
    fallback: str | None = None,
) -> dict:
    return {
        "stage": stage,
        "recorded_at": recorded_at,
        "entries": entries or [],
        "fallback_repro": fallback or f"make ci ONLY={stage}",
    }


def _write_records(records: list[dict]) -> None:
    record_failures.RECORD_PATH.parent.mkdir(parents=True, exist_ok=True)
    record_failures.RECORD_PATH.write_text(
        json.dumps({"version": 2, "records": records}), encoding="utf-8"
    )


def test_two_stages_keep_separate_records_and_both_replay(fake_repo: Path, capsys) -> None:
    """A later stage's snapshot must not erase the earlier stage's failures."""
    _write_lastfailed(fake_repo / "quickscale_core", {"tests/t.py::test_core": True})
    assert record_failures.main(["record", "--stage", "coverage"]) == 0
    # The next stage's own cache clear removes the earlier run's cache.
    (fake_repo / "quickscale_core" / ".pytest_cache" / "v" / "cache" / "lastfailed").unlink()
    _write_lastfailed(fake_repo / "quickscale_modules" / "blog", {"tests/t.py::test_blog": True})
    assert record_failures.main(["record", "--stage", "integration"]) == 0
    capsys.readouterr()

    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "make test-unit SECTIONS=core K=test_core",
        "make test-integration MODULE=blog K=test_blog",
    ]


def test_fallback_only_records_the_step_command_and_ignores_caches(fake_repo: Path, capsys) -> None:
    """A ci-github step replays its own command, never a stray node id."""
    _write_lastfailed(fake_repo / "quickscale_core", {"tests/t.py::test_stray": True})
    assert (
        record_failures.main(
            [
                "record",
                "--stage",
                "hosted-ui-snapshots",
                "--fallback",
                "make ui-snapshots",
                "--fallback-only",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert record_failures.main(["replay", "--quiet", "--stage-map"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "hosted-ui-snapshots:fallback\tmake ui-snapshots"
    ]


def test_forget_drops_only_the_named_stage(fake_repo: Path, capsys) -> None:
    """A step that passes clears its own record and keeps the others."""
    for stage, command in (
        ("hosted-ui-snapshots", "make ui-snapshots"),
        ("hosted-gate-parity", "make check-gate-parity"),
    ):
        assert (
            record_failures.main(
                ["record", "--stage", stage, "--fallback", command, "--fallback-only"]
            )
            == 0
        )
    assert record_failures.main(["forget", "--stage", "hosted-ui-snapshots"]) == 0
    capsys.readouterr()
    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.splitlines() == ["make check-gate-parity"]

    assert record_failures.main(["forget", "--stage", "hosted-gate-parity"]) == 0
    assert not record_failures.RECORD_PATH.exists()
    # Forgetting with no record file is a no-op.
    assert record_failures.main(["forget", "--stage", "hosted-gate-parity"]) == 0


def test_forget_drops_every_named_stage_in_one_call(fake_repo: Path, capsys) -> None:
    """A lane that owns several stages clears them all at once."""
    for stage in ("coverage", "integration", "e2e"):
        assert record_failures.main(["record", "--stage", stage, "--fallback-only"]) == 0
    assert record_failures.main(["forget", "--stage", "coverage", "--stage", "integration"]) == 0
    capsys.readouterr()
    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.splitlines() == ["make test-e2e"]


def test_each_stage_keeps_its_own_threshold_fallback(fake_repo: Path, capsys) -> None:
    """A threshold-only failure in each stage keeps that stage's rerun command."""
    assert record_failures.main(["record", "--stage", "coverage"]) == 0
    assert record_failures.main(["record", "--stage", "integration"]) == 0
    capsys.readouterr()

    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "make ci ONLY=coverage",
        "make ci ONLY=integration",
    ]
    assert record_failures.main(["stage"]) == 0
    assert capsys.readouterr().out.strip() == "integration"


def test_green_retry_clears_only_the_records_it_replayed(fake_repo: Path, capsys) -> None:
    """A record written after the retry started was not replayed and survives."""
    _write_records(
        [
            _record("coverage", "2026-12-07T00:00:00+00:00"),
            _record("integration", "2026-12-07T00:01:00+00:00"),
            _record("e2e", "2999-01-01T00:00:00+00:00"),
        ]
    )
    assert (
        record_failures.main(
            [
                "record",
                "--stage",
                "integration",
                "--since",
                "1796650000",
                "--clear-when-empty",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.strip() == "make ci ONLY=e2e"

    assert (
        record_failures.main(
            [
                "record",
                "--stage",
                "e2e",
                "--since",
                "40000000000",
                "--clear-when-empty",
            ]
        )
        == 0
    )
    assert not record_failures.RECORD_PATH.exists()


def test_replay_stage_map_names_each_command_record(fake_repo: Path, capsys) -> None:
    """`make retry` needs each command's stage to reconcile the record set."""
    _write_records(
        [
            _record("coverage", "2026-12-07T00:00:00+00:00"),
            _record(
                "integration",
                "2026-12-07T00:01:00+00:00",
                entries=[
                    {
                        "kind": "module",
                        "root": "quickscale_modules/blog",
                        "module": "blog",
                        "ids": ["tests/t.py::test_blog"],
                        "repro": "make test-integration MODULE=blog K=test_blog",
                    }
                ],
            ),
        ]
    )
    assert record_failures.main(["replay", "--quiet", "--stage-map"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "coverage:fallback\tmake ci ONLY=coverage",
        "integration:entry:0\tmake test-integration MODULE=blog K=test_blog",
    ]


def test_stage_map_dedupes_a_command_shared_by_two_stages(fake_repo: Path, capsys) -> None:
    """One command runs once and carries every originating selector."""
    shared = "make test-integration MODULE=backups K=test_backup"
    entry = {
        "kind": "module",
        "root": "quickscale_modules/backups",
        "module": "backups",
        "ids": ["tests/t.py::test_backup"],
        "repro": shared,
    }
    _write_records(
        [
            _record("coverage", "2026-12-07T00:00:00+00:00", entries=[entry]),
            _record("integration", "2026-12-07T00:01:00+00:00", entries=[entry]),
        ]
    )
    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.strip() == shared

    assert record_failures.main(["replay", "--quiet", "--stage-map"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"coverage:entry:0,integration:entry:0\t{shared}"
    ]


def test_retain_keeps_failed_stages_and_newer_records(fake_repo: Path, capsys) -> None:
    """A failed retry keeps the red stage and drops the green one."""
    _write_records(
        [
            _record("coverage", "2026-12-07T00:00:00+00:00"),
            _record("integration", "2026-12-07T00:01:00+00:00"),
            _record("e2e", "2999-01-01T00:00:00+00:00"),
        ]
    )
    assert (
        record_failures.main(["retain", "--keep", "integration:fallback", "--since", "1796650000"])
        == 0
    )
    capsys.readouterr()
    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "make ci ONLY=integration",
        "make ci ONLY=e2e",
    ]


def test_retain_keeps_a_newer_same_stage_record_whole(fake_repo: Path, capsys) -> None:
    """Selectors from the retry snapshot do not apply to a newer replacement."""
    _write_records(
        [
            _record(
                "unit",
                "2999-01-01T00:00:00+00:00",
                entries=[
                    {
                        "kind": "ui",
                        "root": "quickscale_ui",
                        "module": None,
                        "ids": ["tests/t.py::test_ui"],
                        "repro": "make test-unit SECTIONS=ui K=test_ui",
                    }
                ],
            )
        ]
    )
    assert record_failures.main(["retain", "--keep", "unit:entry:1", "--since", "1796650000"]) == 0
    capsys.readouterr()
    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.strip() == "make test-unit SECTIONS=ui K=test_ui"
    assert record_failures.RECORD_PATH.is_file()


def test_retain_clears_the_record_when_no_stage_remains(fake_repo: Path) -> None:
    _write_records([_record("coverage", "2026-12-07T00:00:00+00:00")])
    assert record_failures.main(["retain", "--keep", "", "--since", "1796650000"]) == 0
    assert not record_failures.RECORD_PATH.exists()


def test_retain_keeps_only_the_failed_entries_within_a_stage(fake_repo: Path, capsys) -> None:
    """A fixed entry is dropped from a still-red stage; its red siblings stay."""
    _write_records(
        [
            _record(
                "unit",
                "2026-12-07T00:00:00+00:00",
                entries=[
                    {
                        "kind": "core",
                        "root": "quickscale_core",
                        "module": None,
                        "ids": ["tests/t.py::test_cli"],
                        "repro": "make test-unit SECTIONS=core K=test_cli",
                    },
                    {
                        "kind": "core",
                        "root": "quickscale_core",
                        "module": None,
                        "ids": ["tests/t.py::test_core"],
                        "repro": "make test-unit SECTIONS=core K=test_core",
                    },
                    {
                        "kind": "ui",
                        "root": "quickscale_ui",
                        "module": None,
                        "ids": ["tests/t.py::test_ui"],
                        "repro": "make test-unit SECTIONS=ui K=test_ui",
                    },
                ],
            )
        ]
    )
    assert (
        record_failures.main(
            ["retain", "--keep", "unit:entry:1,unit:entry:2", "--since", "1796650000"]
        )
        == 0
    )
    capsys.readouterr()
    record = json.loads(record_failures.RECORD_PATH.read_text(encoding="utf-8"))["records"][0]
    assert [entry["repro"] for entry in record["entries"]] == [
        "make test-unit SECTIONS=core K=test_core",
        "make test-unit SECTIONS=ui K=test_ui",
    ]


def test_repository_root_cache_maps_each_package_group(fake_repo: Path) -> None:
    """The combined coverage phase writes one repository-root cache."""
    _write_lastfailed(
        fake_repo,
        {
            "quickscale_core/tests/test_a.py::test_core": True,
            "quickscale_cli/tests/test_b.py::test_cli": True,
            "quickscale_modules/blog/tests/test_c.py::test_blog": True,
        },
    )
    record = record_failures._collect("coverage")
    assert sorted(entry["repro"] for entry in record["entries"]) == [
        "make test SECTIONS=cli K=test_cli",
        "make test SECTIONS=core K=test_core",
        "make test-integration MODULE=blog K=test_blog",
    ]


def test_root_coverage_replay_selects_integration_marked_core_tests(fake_repo: Path) -> None:
    """The coverage phase runs integration-marked core tests; the replay must keep them."""
    node = (
        "quickscale_core/tests/test_integration.py::"
        "TestProjectGenerationIntegration::test_generate_and_validate_project"
    )
    _write_lastfailed(fake_repo, {node: True})
    entry = record_failures._collect("coverage")["entries"][0]
    assert entry["repro"] == "make test SECTIONS=core K=test_generate_and_validate_project"

    real_root = Path(record_failures.__file__).resolve().parents[1]
    wanted = "TestProjectGenerationIntegration::test_generate_and_validate_project"
    for marker, selected in (("not integration and not e2e", False), ("not e2e", True)):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                node,
                "--collect-only",
                "-q",
                "-m",
                marker,
                "-o",
                "addopts=",
                "--no-cov",
                "-p",
                "no:cacheprovider",
            ],
            cwd=real_root,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert (wanted in result.stdout) is selected, (marker, result.stdout, result.stderr)


def test_repository_root_cache_respects_the_since_bound(fake_repo: Path) -> None:
    cache = _write_lastfailed(fake_repo, {"quickscale_core/tests/test_a.py::test_old": True})
    import os

    os.utime(cache, (1_000_000, 1_000_000))
    assert record_failures._collect("coverage", since=2_000_000)["entries"] == []


def test_collection_error_replays_the_section_not_a_keyword(
    fake_repo: Path, tmp_path: Path
) -> None:
    """A collection-error id is a file path; a -k selector cannot match it."""
    broken = fake_repo / "quickscale_core" / "tests" / "test_broken.py"
    broken.write_text("import definitely_missing_module_for_retry_probe\n", encoding="utf-8")
    failed = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "quickscale_core/tests/test_broken.py",
            "-q",
            "-o",
            "addopts=",
            "--no-cov",
        ],
        cwd=fake_repo,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert failed.returncode != 0
    cache = fake_repo / ".pytest_cache" / "v" / "cache" / "lastfailed"
    assert "quickscale_core/tests/test_broken.py" in cache.read_text(encoding="utf-8")

    record = record_failures._collect("coverage")
    assert [entry["repro"] for entry in record["entries"]] == ["make ci ONLY=coverage"]

    broken.write_text("def test_fixed():\n    assert True\n", encoding="utf-8")
    collected = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "quickscale_core",
            "--collect-only",
            "-q",
            "-m",
            "not e2e",
            "-o",
            "addopts=",
            "--no-cov",
            "-p",
            "no:cacheprovider",
        ],
        cwd=fake_repo,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert "test_fixed" in collected.stdout


def test_legacy_single_record_still_replays(fake_repo: Path, capsys) -> None:
    """A file written before records were kept per stage still replays."""
    record_failures.RECORD_PATH.parent.mkdir(parents=True, exist_ok=True)
    record_failures.RECORD_PATH.write_text(
        json.dumps(
            {
                "stage": "coverage",
                "recorded_at": "2026-12-07T00:00:00+00:00",
                "entries": [],
                "fallback_repro": "make ci ONLY=coverage",
            }
        ),
        encoding="utf-8",
    )
    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.strip() == "make ci ONLY=coverage"
    assert record_failures.main(["stage"]) == 0
    assert capsys.readouterr().out.strip() == "coverage"


def test_unit_collection_errors_keep_independent_section_replays(
    fake_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Two collection errors must not collapse onto one unscoped replay."""
    _write_lastfailed(fake_repo / "quickscale_core", {"tests/test_broken.py": True})
    _write_lastfailed(fake_repo / "quickscale_cli", {"tests/test_broken.py": True})
    failed = fake_repo / "failed-sections.txt"
    failed.write_text("core\ncli\n", encoding="utf-8")
    assert (
        record_failures.main(["record", "--stage", "unit", "--failed-sections-file", str(failed)])
        == 0
    )
    capsys.readouterr()
    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "make test-unit SECTIONS=core",
        "make test-unit SECTIONS=cli",
    ]


def test_failed_module_without_a_cache_keeps_its_replay(
    fake_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A cacheless failed module replays beside a cached module's entries."""
    (fake_repo / "quickscale_modules" / "orgs" / "tests").mkdir(parents=True)
    _write_lastfailed(fake_repo / "quickscale_modules" / "blog", {"tests/t.py::test_blog": True})
    failed = fake_repo / "failed-modules.txt"
    failed.write_text("blog\norgs\n", encoding="utf-8")
    assert (
        record_failures.main(
            [
                "record",
                "--stage",
                "integration",
                "--failed-modules-file",
                str(failed),
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "make test-integration MODULE=blog K=test_blog",
        "make test-integration MODULE=orgs",
    ]


def test_failed_module_with_a_non_slug_name_is_never_recorded(
    fake_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Only bare-slug module names may become replay command text."""
    (fake_repo / "quickscale_modules" / "orgs" / "tests").mkdir(parents=True)
    failed = fake_repo / "failed-modules.txt"
    # Metacharacters and padding are both refused, never sanitized into a
    # valid replay.
    failed.write_text("blog; rm -rf /\nblog \norgs\n", encoding="utf-8")
    assert (
        record_failures.main(
            [
                "record",
                "--stage",
                "integration",
                "--failed-modules-file",
                str(failed),
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.splitlines() == ["make test-integration MODULE=orgs"]


def test_named_module_collection_error_replays_its_own_suite(
    fake_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A named module's collection error replays that module, not all of CI."""
    _write_lastfailed(fake_repo / "quickscale_modules" / "blog", {"tests/test_broken.py": True})
    failed = fake_repo / "failed-modules.txt"
    failed.write_text("blog\n", encoding="utf-8")
    assert (
        record_failures.main(
            [
                "record",
                "--stage",
                "integration",
                "--failed-modules-file",
                str(failed),
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert record_failures.main(["replay", "--quiet"]) == 0
    assert capsys.readouterr().out.splitlines() == ["make test-integration MODULE=blog"]


def test_module_is_executable_as_a_script(tmp_path: Path) -> None:
    """`make retry` shells out to this file, so the CLI entrypoint must work."""
    environment = dict(os.environ)
    environment["_QS_FAILURE_RECORD"] = str(tmp_path / "last-failures.json")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "replay", "--quiet"],
        capture_output=True,
        text=True,
        timeout=60,
        env=environment,
    )
    assert result.returncode == 0
