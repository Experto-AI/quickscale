"""Contracts for the change-aware inner-loop selector (``make check-fast``)."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import _git_refs
import check_fast
import pytest
import workspace_packages
import yaml
from _gate_registry_schema import _TRIGGER_INPUTS_CONTRACT
from _sync_ci_gate_core import _parse_registry

REPO_ROOT = Path(__file__).resolve().parent.parent
REGISTRY = REPO_ROOT / "scripts" / "gate_registry.json"


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    hooks = repo.parent / f"{repo.name}-empty-hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={hooks}",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "tag.gpgsign=false",
            *args,
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )


def _commit(repo: Path, message: str, files: dict[str, str]) -> str:
    for relative, content in files.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", message)
    return _git(repo, "rev-parse", "HEAD").stdout.strip()


@pytest.fixture
def clean_base_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("CHECK_FAST_BASE_REF", "GITHUB_EVENT_PATH", "GITHUB_BASE_REF"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def repository(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(repo, "initial", {"README.md": "initial\n"})
    return repo, base


@pytest.fixture(scope="module")
def registry() -> tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]]:
    gates = _parse_registry(REGISTRY)
    packages = workspace_packages.load_packages(REGISTRY)
    candidates = check_fast._candidate_gates(gates)
    return packages, candidates


def _changes(*paths: str) -> check_fast.ChangeSet:
    return check_fast.ChangeSet(tuple(paths), "HEAD^", "0" * 40, None)


def _all_targets(candidates: tuple[dict[str, object], ...]) -> set[str]:
    return {str(gate["bindings"]["make_target"]) for gate in candidates}


# ---------------------------------------------------------------------------
# Path classification
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("quickscale_core/src/quickscale_core/x.py", "core"),
        ("quickscale_core/tests/test_x.py", "core"),
        ("quickscale_cli/src/quickscale_cli/x.py", "cli"),
        ("quickscale_ui/src/quickscale_ui/x.py", "ui"),
        ("quickscale_devtools/src/quickscale_devtools/x.py", "devtools"),
        ("quickscale/src/quickscale/x.py", "quickscale"),
        ("quickscale_modules/blog/src/blog/x.py", "modules"),
        ("quickscale_core/README.md", "core"),
        ("docs/technical/roadmap.md", None),
        ("README.md", None),
        ("pyproject.toml", None),
    ],
)
def test_section_for_path_table(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    path: str,
    expected: str | None,
) -> None:
    packages, _candidates = registry
    assert check_fast._section_for_path(path, packages) == expected


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------


def test_candidate_gates_match_the_local_context_contract(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
) -> None:
    _packages, candidates = registry
    gates = _parse_registry(REGISTRY)
    expected = {
        gate["bindings"]["make_target"]
        for gate in gates
        if isinstance(gate.get("bindings"), dict)
        and isinstance(gate["bindings"].get("make_target"), str)
        and {"local-serial", "local-parallel"}.intersection(gate.get("required_contexts") or ())
    }

    assert _all_targets(candidates) == expected
    assert "quality" in expected
    assert "check-commit-testimony" not in expected


def test_docs_only_change_skips_heavy_gates(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
) -> None:
    packages, candidates = registry
    plan = check_fast.plan_selection(
        _changes("docs/technical/roadmap.md", "CHANGELOG.md"), packages, candidates
    )

    assert plan.full_set is False
    assert plan.sections == ()
    assert plan.selected_gates == ()
    assert {target for target, _reason in plan.skipped_gates} == _all_targets(candidates)


@pytest.mark.parametrize(
    "path",
    ["scripts/gate_registry.json", "Makefile", "scripts/gates.mk", "tools/unknown.txt"],
)
def test_full_set_paths_run_every_gate(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    path: str,
) -> None:
    packages, candidates = registry
    plan = check_fast.plan_selection(_changes(path), packages, candidates)

    assert plan.full_set is True
    assert set(plan.selected_gates) == _all_targets(candidates)
    assert plan.skipped_gates == ()
    assert set(plan.sections) == {
        *(package.section for package in packages),
        check_fast.MODULES_SECTION,
    }


def test_fail_open_runs_every_gate(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
) -> None:
    packages, candidates = registry
    changes = check_fast.ChangeSet((), None, None, "detached HEAD or no Git repository")
    plan = check_fast.plan_selection(changes, packages, candidates)

    assert plan.full_set is True
    assert set(plan.selected_gates) == _all_targets(candidates)
    assert plan.skipped_gates == ()


def test_empty_change_set_selects_nothing(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
) -> None:
    packages, candidates = registry
    plan = check_fast.plan_selection(_changes(), packages, candidates)

    assert plan.full_set is False
    assert plan.sections == ()
    assert plan.selected_gates == ()
    assert len(plan.skipped_gates) == len(candidates)


@pytest.mark.parametrize(
    ("path", "expected_sections", "selected", "skipped"),
    [
        (
            "quickscale_modules/backups/src/backups/x.py",
            {"modules"},
            {"check-core-compat"},
            {"check-module-core-imports"},
        ),
        (
            "quickscale_cli/src/quickscale_cli/commands/plan_command.py",
            {"cli"},
            {"check-module-core-imports"},
            {"check-core-compat"},
        ),
        (
            "quickscale_core/src/quickscale_core/generator/templates/Dockerfile.j2",
            {"core"},
            {"check-org-context-primitives"},
            {"check-core-compat"},
        ),
        (
            "quickscale_core/tests/test_generator/test_templates.py",
            {"core"},
            {"check-csrf-exempt"},
            {"check-core-compat"},
        ),
        (
            "quickscale_core/src/quickscale_core/runtime/settings.py",
            {"core"},
            {"check-security-static-analysis"},
            {"check-core-compat"},
        ),
        (
            "docs/technical/roadmap.md",
            set(),
            set(),
            {"check-core-compat"},
        ),
    ],
)
def test_path_to_gates_table(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    path: str,
    expected_sections: set[str],
    selected: set[str],
    skipped: set[str],
) -> None:
    packages, candidates = registry
    plan = check_fast.plan_selection(_changes(path), packages, candidates)

    assert set(plan.sections) == expected_sections
    assert selected <= set(plan.selected_gates)
    assert skipped.isdisjoint(set(plan.selected_gates))


def test_run_plan_launches_gates_through_runner(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    class Result:
        returncode = 0

    def fake_run(args: list[str], **kwargs: object) -> Result:
        calls.append(list(args))
        return Result()

    monkeypatch.setattr(check_fast.subprocess, "run", fake_run)
    plan = check_fast.Plan(("core",), ("check-core-compat",), (), False, "test")

    assert check_fast.run_plan(plan, make="make", quiet="") == 0
    assert calls[0] == [str(check_fast.RUN_CHECK_GATES), "check-core-compat"]
    assert calls[1] == ["make", "lint", "typecheck", "SECTIONS=core"]
    assert calls[2] == ["make", "test-unit", "SECTIONS=core"]


def test_run_plan_reports_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    class Result:
        returncode = 1

    monkeypatch.setattr(check_fast.subprocess, "run", lambda *args, **kwargs: Result())
    plan = check_fast.Plan(("core",), ("check-core-compat",), (), False, "test")

    assert check_fast.run_plan(plan, make="make", quiet="") == 1


def test_run_plan_reports_a_missing_command(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fake_run(*args: object, **kwargs: object) -> object:
        raise FileNotFoundError("missing")

    monkeypatch.setattr(check_fast.subprocess, "run", fake_run)
    plan = check_fast.Plan((), ("check-core-compat",), (), False, "test")

    assert check_fast.run_plan(plan, make="make", quiet="") == 2
    assert "cannot run" in capsys.readouterr().err


def test_run_plan_treats_a_signalled_lane_as_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Result:
        returncode = -9

    monkeypatch.setattr(check_fast.subprocess, "run", lambda *args, **kwargs: Result())
    plan = check_fast.Plan(("core",), ("check-core-compat",), (), False, "test")

    assert check_fast.run_plan(plan, make="make", quiet="") == 2


def test_run_plan_captures_successful_quiet_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class Result:
        returncode = 0

    def fake_run(args: list[str], **kwargs: object) -> Result:
        stdout = kwargs.get("stdout")
        if stdout is not None:
            stdout.write(b"quiet lint output\n")
        return Result()

    monkeypatch.setattr(check_fast.subprocess, "run", fake_run)
    plan = check_fast.Plan(("core",), (), (), False, "test")

    assert check_fast.run_plan(plan, make="make", quiet="1") == 0
    captured = capsys.readouterr()
    assert "quiet lint output" not in captured.out
    assert "quiet lint output" not in captured.err


def test_run_plan_replays_failing_quiet_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class Result:
        returncode = 1

    def fake_run(args: list[str], **kwargs: object) -> Result:
        stdout = kwargs.get("stdout")
        if stdout is not None:
            stdout.write(b"quiet failure output\n")
        return Result()

    monkeypatch.setattr(check_fast.subprocess, "run", fake_run)
    plan = check_fast.Plan(("core",), (), (), False, "test")

    assert check_fast.run_plan(plan, make="make", quiet="1") == 1
    assert "quiet failure output" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# Task-depth selection (`make check-task`)
# ---------------------------------------------------------------------------


def _task_calls(
    monkeypatch: pytest.MonkeyPatch,
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    *paths: str,
    explicit_sections: str | None = None,
    explicit_module: str | None = None,
) -> tuple[list[list[str]], check_fast.TaskPlan]:
    packages, candidates = registry
    plan = check_fast.plan_task_selection(
        _changes(*paths),
        packages,
        candidates,
        explicit_sections=explicit_sections,
        explicit_module=explicit_module,
    )
    calls: list[list[str]] = []

    class Result:
        returncode = 0

    def fake_run(args: list[str], **kwargs: object) -> Result:
        calls.append(list(args))
        return Result()

    monkeypatch.setattr(check_fast.subprocess, "run", fake_run)
    assert check_fast.run_task_plan(plan, make="make", quiet="") == 0
    return calls, plan


def test_task_plan_cli_test_change_runs_only_the_cli_unit_suite(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls, plan = _task_calls(monkeypatch, registry, "quickscale_cli/tests/test_example.py")

    assert plan.check_sections is None
    assert plan.unit_sections == ("cli",)
    assert plan.modules == ()
    assert calls == [
        [
            "make",
            "test-unit",
            "SECTIONS=cli",
            "K=",
            "ARGS=",
            "SECTION=",
            "ONLY=",
            "FROM=",
            "UNIT_COVERAGE_REPORT_ONLY=",
            "MODULE=",
        ]
    ]


def test_task_plan_cli_source_trigger_scopes_make_check_to_cli(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A CLI source path matches registry gates, so `make check` replaces the
    # separate unit run — scoped to the detected section, so the unit suite
    # that runs is still only the CLI one.
    path = "quickscale_cli/src/quickscale_cli/commands/plan_command.py"
    calls, plan = _task_calls(monkeypatch, registry, path)

    assert "check-module-core-imports" in plan.selected_gates
    assert plan.check_sections == ("cli",)
    assert plan.unit_sections == ()
    assert calls == [
        [
            "make",
            "check",
            "QUIET=1",
            "SECTIONS=cli",
            "K=",
            "ARGS=",
            "SECTION=",
            "ONLY=",
            "FROM=",
            "UNIT_COVERAGE_REPORT_ONLY=",
            "MODULE=",
        ]
    ]


def test_task_plan_blog_test_change_runs_only_the_blog_integration_suite(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls, plan = _task_calls(
        monkeypatch, registry, "quickscale_modules/blog/tests/test_example.py"
    )

    assert plan.check_sections is None
    assert plan.unit_sections == ()
    assert plan.modules == ("blog",)
    assert calls == [
        [
            "make",
            "test-integration",
            "MODULE=blog",
            "K=",
            "ARGS=",
            "SECTION=",
            "ONLY=",
            "FROM=",
            "UNIT_COVERAGE_REPORT_ONLY=",
        ]
    ]


def test_task_plan_blog_source_trigger_scopes_check_and_keeps_blog_integration(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A blog source path matches the security gate's inputs; the scoped check
    # covers the gates and the module lint/typecheck, and the blog
    # integration suite still runs on its own.
    calls, plan = _task_calls(monkeypatch, registry, "quickscale_modules/blog/src/blog/x.py")

    assert "check-security-static-analysis" in plan.selected_gates
    assert plan.check_sections == ("modules",)
    assert plan.check_module == "blog"
    assert calls == [
        [
            "make",
            "check",
            "QUIET=1",
            "SECTIONS=modules",
            "MODULE=blog",
            "K=",
            "ARGS=",
            "SECTION=",
            "ONLY=",
            "FROM=",
            "UNIT_COVERAGE_REPORT_ONLY=",
        ],
        [
            "make",
            "test-integration",
            "MODULE=blog",
            "K=",
            "ARGS=",
            "SECTION=",
            "ONLY=",
            "FROM=",
            "UNIT_COVERAGE_REPORT_ONLY=",
        ],
    ]


def test_task_plan_makefile_change_runs_plain_make_check(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls, plan = _task_calls(monkeypatch, registry, "Makefile")

    assert plan.check_sections == ()
    assert calls == [
        [
            "make",
            "check",
            "QUIET=1",
            "K=",
            "ARGS=",
            "SECTION=",
            "ONLY=",
            "FROM=",
            "UNIT_COVERAGE_REPORT_ONLY=",
            "MODULE=",
        ]
    ]


def test_task_plan_explicit_selection_replaces_detection(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Even on a path that would trigger gates and detect the core section,
    # explicit values run exactly the named suites and nothing else.
    calls, plan = _task_calls(
        monkeypatch,
        registry,
        "quickscale_core/src/quickscale_core/runtime/settings.py",
        explicit_sections="cli",
        explicit_module="blog",
    )

    assert plan.check_sections is None
    assert plan.selected_gates == ()
    assert calls == [
        [
            "make",
            "test-unit",
            "SECTIONS=cli",
            "K=",
            "ARGS=",
            "SECTION=",
            "ONLY=",
            "FROM=",
            "UNIT_COVERAGE_REPORT_ONLY=",
            "MODULE=",
        ],
        [
            "make",
            "test-integration",
            "MODULE=blog",
            "K=",
            "ARGS=",
            "SECTION=",
            "ONLY=",
            "FROM=",
            "UNIT_COVERAGE_REPORT_ONLY=",
        ],
    ]


def test_task_plan_explicit_modules_section_runs_every_module_suite(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # `SECTIONS=modules` without `MODULE=` is the all-modules scope, never an
    # empty green: one integration run with an empty MODULE value.
    calls, plan = _task_calls(
        monkeypatch,
        registry,
        "quickscale_core/src/quickscale_core/x.py",
        explicit_sections="modules",
    )

    assert plan.modules == ("",)
    assert calls == [
        [
            "make",
            "test-integration",
            "MODULE=",
            "K=",
            "ARGS=",
            "SECTION=",
            "ONLY=",
            "FROM=",
            "UNIT_COVERAGE_REPORT_ONLY=",
        ]
    ]


def test_task_plan_two_unit_sections_run_as_separate_invocations(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # One invocation per section, so a serial run still attempts the second
    # suite when the first fails (a batched serial test-unit stops there).
    calls, plan = _task_calls(
        monkeypatch,
        registry,
        "quickscale_core/tests/test_example.py",
        "quickscale_cli/tests/test_example.py",
    )

    assert plan.unit_sections == ("core", "cli")
    neutral = [
        "K=",
        "ARGS=",
        "SECTION=",
        "ONLY=",
        "FROM=",
        "UNIT_COVERAGE_REPORT_ONLY=",
        "MODULE=",
    ]
    assert calls == [
        ["make", "test-unit", "SECTIONS=core", *neutral],
        ["make", "test-unit", "SECTIONS=cli", *neutral],
    ]


def test_task_plan_failed_unit_sections_share_one_retry_record(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both sections are attempted and one record keeps both section replays."""
    packages, candidates = registry
    plan = check_fast.plan_task_selection(
        _changes(
            "quickscale_core/tests/test_example.py",
            "quickscale_cli/tests/test_example.py",
        ),
        packages,
        candidates,
    )
    calls: list[list[str]] = []
    environments: list[dict[str, str]] = []
    recorded_sections: list[str] = []

    class Result:
        def __init__(self, returncode: int) -> None:
            self.returncode = returncode

    def fake_run(args: list[str], **kwargs: object) -> Result:
        calls.append(list(args))
        environment = kwargs.get("env")
        if isinstance(environment, dict):
            environments.append(environment)
        if "record_failures.py" in str(args):
            path = Path(args[args.index("--failed-sections-file") + 1])
            recorded_sections.extend(path.read_text(encoding="utf-8").split())
            return Result(0)
        # Both unit suites fail; every planned suite is still attempted.
        return Result(1 if "test-unit" in args else 0)

    monkeypatch.setattr(check_fast.subprocess, "run", fake_run)

    assert check_fast.run_task_plan(plan, make="make", quiet="") == 1
    units = [call for call in calls if "test-unit" in call]
    records = [call for call in calls if "record_failures.py" in str(call)]
    assert [call[2] for call in units] == ["SECTIONS=core", "SECTIONS=cli"]
    assert all(environment.get("_QS_RETRY") == "1" for environment in environments)
    assert len(records) == 1
    assert "--stage" in records[0] and records[0][records[0].index("--stage") + 1] == "unit"
    assert recorded_sections == ["core", "cli"]


def test_task_plan_failed_modules_share_one_retry_record(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Both failing modules stay replayable: one recorder call after both runs."""
    # Multi-module clearing must stay inside a temporary root: this test
    # never touches the checkout's own failure caches.
    monkeypatch.setattr(check_fast, "REPO_ROOT", tmp_path)
    seeded = (
        tmp_path / "quickscale_modules" / "blog" / ".pytest_cache" / "v" / "cache" / "lastfailed"
    )
    seeded.parent.mkdir(parents=True)
    seeded.write_text('{"tests/test_example.py::test_stale": true}\n', encoding="utf-8")
    packages, candidates = registry
    plan = check_fast.plan_task_selection(
        _changes(
            "quickscale_modules/blog/tests/test_example.py",
            "quickscale_modules/orgs/tests/test_example.py",
        ),
        packages,
        candidates,
    )
    calls: list[list[str]] = []
    environments: list[dict[str, str]] = []
    recorded_modules: list[str] = []

    class Result:
        def __init__(self, returncode: int) -> None:
            self.returncode = returncode

    def fake_run(args: list[str], **kwargs: object) -> Result:
        calls.append(list(args))
        environment = kwargs.get("env")
        if isinstance(environment, dict):
            environments.append(environment)
        if "record_failures.py" in str(args):
            path = Path(args[args.index("--failed-modules-file") + 1])
            recorded_modules.extend(path.read_text(encoding="utf-8").split())
            return Result(0)
        # Both module suites fail; the recorder call itself succeeds.
        return Result(1 if "test-integration" in args else 0)

    monkeypatch.setattr(check_fast.subprocess, "run", fake_run)

    assert check_fast.run_task_plan(plan, make="make", quiet="") == 1
    integrations = [call for call in calls if "test-integration" in call]
    records = [call for call in calls if "record_failures.py" in str(call)]
    assert len(integrations) == 2
    assert all(call[-1] == "RESET_FAILURE_CACHES=:" for call in integrations)
    assert environments
    assert all(environment.get("_QS_RETRY") == "1" for environment in environments)
    assert len(records) == 1
    assert records[0][records[0].index("--stage") + 1] == "integration"
    assert recorded_modules == ["blog", "orgs"]
    assert calls.index(records[0]) == len(calls) - 1
    # Clearing happened only under the temporary root.
    assert not seeded.exists()


def test_task_plan_dry_run_preserves_failure_caches(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Under `make -n` the planner shows commands but mutates no caches."""
    monkeypatch.setattr(check_fast, "REPO_ROOT", tmp_path)
    seeded = tmp_path / "quickscale_modules" / "blog" / ".pytest_cache" / "v" / "cache"
    seeded.mkdir(parents=True)
    cache = seeded / "lastfailed"
    cache.write_text('{"tests/test_example.py::test_x": true}\n', encoding="utf-8")
    packages, candidates = registry
    plan = check_fast.plan_task_selection(
        _changes(
            "quickscale_modules/blog/tests/test_example.py",
            "quickscale_modules/orgs/tests/test_example.py",
        ),
        packages,
        candidates,
    )

    calls: list[list[str]] = []

    def fake_run(args: list[str], **kwargs: object) -> object:
        calls.append(list(args))

        class Result:
            returncode = 0

        return Result()

    monkeypatch.setattr(check_fast.subprocess, "run", fake_run)
    monkeypatch.setenv("MAKEFLAGS", "n")

    assert check_fast.run_task_plan(plan, make="make", quiet="") == 0
    # Nothing was spawned, so no inline recipe command ran either.
    assert calls == []
    assert "test-integration" in capsys.readouterr().out
    assert cache.read_text(encoding="utf-8") == '{"tests/test_example.py::test_x": true}\n'


def test_is_dry_run_reads_makeflags_without_assignments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MAKEFLAGS", "n")
    assert check_fast._is_dry_run() is True
    monkeypatch.setenv("MAKEFLAGS", "--dry-run")
    assert check_fast._is_dry_run() is True
    monkeypatch.setenv("MAKEFLAGS", "K=nothing SECTION=integration")
    assert check_fast._is_dry_run() is False
    # An escaped multiword assignment after `--` is payload, not options.
    monkeypatch.setenv("MAKEFLAGS", r" -- K=not\ integration")
    assert check_fast._is_dry_run() is False
    monkeypatch.setenv("MAKEFLAGS", "n -- K=ci")
    assert check_fast._is_dry_run() is True
    # An argument-bearing option's attached value is not a short cluster.
    monkeypatch.setenv("MAKEFLAGS", "-Iinclude")
    assert check_fast._is_dry_run() is False
    monkeypatch.setenv("MAKEFLAGS", "-nIinclude")
    assert check_fast._is_dry_run() is True


_TASK_FIXTURE_FAKE_PYTHON = """\
#!/usr/bin/env bash
set -u
for arg in "$@"; do
    case "$arg" in
        *sync_ci_gate_jobs.py) echo check-fake; exit 0 ;;
    esac
done
tests_dir=""
for arg in "$@"; do
    case "$arg" in
        */tests) tests_dir="$arg" ;;
    esac
done
case "$tests_dir" in
    *quickscale_core/tests) section=core ;;
    *quickscale_cli/tests) section=cli ;;
    *) section=unknown ;;
esac
for failing in ${FAKE_UNIT_FAIL:-}; do
    if [ "$failing" = "$section" ]; then
        echo "failure detail of $section" >&2
        case "$section" in
            core) cache_dir="quickscale_core/.pytest_cache/v/cache" ;;
            cli) cache_dir="quickscale_cli/.pytest_cache/v/cache" ;;
            *) cache_dir="" ;;
        esac
        if [ -n "$cache_dir" ]; then
            mkdir -p "$cache_dir"
            printf '%s' '{"tests/test_broken.py": true}' > "$cache_dir/lastfailed"
        fi
        exit 7
    fi
done
exit 0
"""


def test_task_run_preserves_every_failed_suite_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Real Makefile, cache reset, and recorder: no failed suite loses its replay.

    Both unit sections fail in serial mode and both modules fail integration;
    the saved record keeps a replay for each of the four suites.
    """
    fixture = tmp_path / "repo"
    fixture.mkdir()
    shutil.copytree(
        REPO_ROOT / "scripts",
        fixture / "scripts",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    shutil.copy2(REPO_ROOT / "Makefile", fixture / "Makefile")
    for module in ("blog", "orgs"):
        (fixture / "quickscale_modules" / module / "tests").mkdir(parents=True)
    fake_integration = fixture / "scripts" / "test_integration.sh"
    # Like pytest, the fake merges its fresh failure into any existing cache;
    # orgs fails before writing a cache at all.
    fake_integration.write_text(
        "#!/usr/bin/env bash\n"
        "set -u\n"
        'module="${_QS_TEST_MODULE:-}"\n'
        'if [ "$module" != orgs ]; then\n'
        '    cache="quickscale_modules/$module/.pytest_cache/v/cache"\n'
        '    mkdir -p "$cache"\n'
        "    python3 -c 'import json,pathlib,sys; p=pathlib.Path(sys.argv[1]); "
        "data=json.loads(p.read_text()) if p.exists() else {}; "
        'data["tests/test_example.py::test_miss"]=True; p.write_text(json.dumps(data))\' '
        '"$cache/lastfailed"\n'
        "fi\n"
        'echo "failure detail of $module" >&2\n'
        "exit 1\n",
        encoding="utf-8",
    )
    fake_integration.chmod(0o755)
    # A stale blog failure from an earlier session: the planner must clear it
    # before blog runs so it cannot ride into this run's recording.
    stale_cache = (
        fixture / "quickscale_modules" / "blog" / ".pytest_cache" / "v" / "cache" / "lastfailed"
    )
    stale_cache.parent.mkdir(parents=True)
    stale_cache.write_text('{"tests/test_example.py::test_removed": true}\n', encoding="utf-8")
    fake_python = tmp_path / "fake_python"
    fake_python.write_text(_TASK_FIXTURE_FAKE_PYTHON, encoding="utf-8")
    fake_python.chmod(0o755)

    spec = importlib.util.spec_from_file_location(
        "check_fast_task_fixture", fixture / "scripts" / "check_fast.py"
    )
    assert spec is not None and spec.loader is not None
    fixture_module = importlib.util.module_from_spec(spec)
    # dataclasses resolve their module through sys.modules during class creation.
    sys.modules[spec.name] = fixture_module
    spec.loader.exec_module(fixture_module)

    monkeypatch.chdir(fixture)
    monkeypatch.setenv("PYTHON", str(fake_python))
    monkeypatch.setenv("FAKE_UNIT_FAIL", "core cli")
    monkeypatch.setenv("PYTEST_XDIST_WORKERS", "0")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.delenv("_QS_FAILURE_RECORD", raising=False)
    plan = fixture_module.TaskPlan(("core", "cli"), ("blog", "orgs"), None, None, (), (), "fixture")

    assert fixture_module.run_task_plan(plan, make="make", quiet="") != 0

    record = json.loads(
        (fixture / ".quickscale" / "last-failures.json").read_text(encoding="utf-8")
    )
    by_stage = {item["stage"]: item for item in record["records"]}
    assert {entry["repro"] for entry in by_stage["unit"]["entries"]} == {
        "make test-unit SECTIONS=core",
        "make test-unit SECTIONS=cli",
    }
    assert {entry["module"] for entry in by_stage["integration"]["entries"]} == {
        "blog",
        "orgs",
    }
    integration_by_module = {entry["module"]: entry for entry in by_stage["integration"]["entries"]}
    # The seeded stale blog id was cleared before blog ran; only the fresh
    # failure is recorded.
    assert integration_by_module["blog"]["ids"] == ["tests/test_example.py::test_miss"]
    # Orgs failed without writing a cache; it still keeps its module replay.
    assert integration_by_module["orgs"]["ids"] == []
    assert integration_by_module["orgs"]["repro"] == "make test-integration MODULE=orgs"


def test_task_plan_unknown_explicit_section_is_refused(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
) -> None:
    packages, candidates = registry

    with pytest.raises(ValueError, match="unknown section"):
        check_fast.plan_task_selection(
            _changes("quickscale_cli/tests/test_example.py"),
            packages,
            candidates,
            explicit_sections="bogus",
        )


def test_task_plan_invalid_explicit_module_is_refused(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
) -> None:
    """A rejected selector must never be dispatched or reach a retry record."""
    packages, candidates = registry

    with pytest.raises(ValueError, match="invalid module name"):
        check_fast.plan_task_selection(
            _changes("quickscale_cli/tests/test_example.py"),
            packages,
            candidates,
            explicit_module="bad; rm -rf /",
        )
    # A padded name the integration recipe would reject is not sanitized
    # into validity either.
    with pytest.raises(ValueError, match="invalid module name"):
        check_fast.plan_task_selection(
            _changes("quickscale_cli/tests/test_example.py"),
            packages,
            candidates,
            explicit_module="blog ",
        )


def test_task_plan_suite_less_explicit_section_is_refused(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
) -> None:
    """An explicit section with no suite must fail, never pass empty."""
    packages, candidates = registry

    with pytest.raises(ValueError, match="selects no suites"):
        check_fast.plan_task_selection(
            _changes("quickscale_cli/tests/test_example.py"),
            packages,
            candidates,
            explicit_sections="devtools",
        )


def test_task_plan_detected_suite_less_section_falls_back_to_make_check(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Detected non-doc work with no task suite runs the full check."""
    calls, plan = _task_calls(monkeypatch, registry, "quickscale/pyproject.toml")

    assert plan.check_sections == ()
    assert calls == [
        [
            "make",
            "check",
            "QUIET=1",
            "K=",
            "ARGS=",
            "SECTION=",
            "ONLY=",
            "FROM=",
            "UNIT_COVERAGE_REPORT_ONLY=",
            "MODULE=",
        ]
    ]


def test_task_plan_docs_only_change_runs_nothing(
    registry: tuple[tuple[workspace_packages.Package, ...], tuple[dict[str, object], ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls, plan = _task_calls(monkeypatch, registry, "docs/technical/roadmap.md")

    assert plan.check_sections is None
    assert calls == []


def test_detect_modules_names_only_module_directories() -> None:
    assert check_fast._detect_modules(
        (
            "quickscale_modules/blog/src/blog/x.py",
            "quickscale_modules/README.md",
            "quickscale_modules/blog/tests/test_x.py",
            "quickscale_modules/orgs/src/orgs/x.py",
            "quickscale_cli/src/quickscale_cli/x.py",
        )
    ) == ("blog", "orgs")


# ---------------------------------------------------------------------------
# Changed-path collection
# ---------------------------------------------------------------------------


def test_working_tree_paths_reports_worktree_index_and_untracked(
    repository: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _base = repository
    monkeypatch.chdir(repo)
    (repo / "README.md").write_text("modified\n", encoding="utf-8")
    (repo / "staged.txt").write_text("staged\n", encoding="utf-8")
    _git(repo, "add", "staged.txt")
    (repo / "untracked.txt").write_text("untracked\n", encoding="utf-8")

    paths = _git_refs.working_tree_paths(check_fast.CheckFastError)

    assert set(paths) == {"README.md", "staged.txt", "untracked.txt"}


def test_working_tree_paths_returns_empty_for_a_clean_tree(
    repository: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _base = repository
    monkeypatch.chdir(repo)

    assert _git_refs.working_tree_paths(check_fast.CheckFastError) == ()


def test_working_tree_paths_raises_distinctly_on_git_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    with pytest.raises(check_fast.CheckFastError):
        _git_refs.working_tree_paths(check_fast.CheckFastError)


def test_working_tree_paths_keeps_non_ascii_names_unquoted(
    repository: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _base = repository
    monkeypatch.chdir(repo)
    (repo / "docs").mkdir()
    (repo / "docs" / "café.md").write_text("café\n", encoding="utf-8")

    paths = _git_refs.working_tree_paths(check_fast.CheckFastError)

    assert "docs/café.md" in paths


def test_range_paths_keeps_non_ascii_names_unquoted(
    repository: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base = repository
    monkeypatch.chdir(repo)
    _commit(repo, "unicode", {"docs/café.md": "café\n"})

    paths = _git_refs.range_paths(base, "HEAD", check_fast.CheckFastError)

    assert "docs/café.md" in paths


def test_working_tree_paths_handles_non_utf8_names(
    repository: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _base = repository
    monkeypatch.chdir(repo)
    (repo / "docs").mkdir()
    name = os.fsdecode(b"docs/caf\xe9.md")
    (repo / name).write_bytes(b"x")

    paths = _git_refs.working_tree_paths(check_fast.CheckFastError)

    assert name in paths


def test_range_paths_handles_non_utf8_names(
    repository: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base = repository
    monkeypatch.chdir(repo)
    (repo / "docs").mkdir()
    name = os.fsdecode(b"docs/caf\xe9.md")
    (repo / name).write_bytes(b"x")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "non-utf8")

    paths = _git_refs.range_paths(base, "HEAD", check_fast.CheckFastError)

    assert name in paths


def test_collect_changes_includes_range_and_working_tree(
    repository: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base = repository
    monkeypatch.chdir(repo)
    _commit(repo, "change", {"committed.txt": "committed\n"})
    (repo / "working.txt").write_text("working\n", encoding="utf-8")

    changes = check_fast.collect_changes(base)

    assert changes.fail_open_reason is None
    assert changes.base_ref == base
    assert "committed.txt" in changes.paths
    assert "working.txt" in changes.paths


def test_collect_changes_uses_the_main_worktree_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clean_base_env: None
) -> None:
    main = tmp_path / "main"
    main.mkdir()
    _git(main, "init", "-q", "-b", "integration")
    _git(main, "config", "user.name", "Test User")
    _git(main, "config", "user.email", "test@example.invalid")
    _commit(main, "initial", {"README.md": "initial\n"})
    feature = tmp_path / "feature"
    _git(main, "worktree", "add", "-q", "-b", "feature", str(feature))
    _commit(feature, "core", {"quickscale_core/src/quickscale_core/x.py": "x = 1\n"})
    _commit(feature, "docs", {"docs/notes.md": "notes\n"})
    monkeypatch.chdir(feature)

    changes = check_fast.collect_changes(None)

    assert changes.fail_open_reason is None
    assert changes.base_ref == "integration"
    assert "quickscale_core/src/quickscale_core/x.py" in changes.paths
    assert "docs/notes.md" in changes.paths


def test_collect_changes_detached_head_fails_open(
    repository: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _base = repository
    monkeypatch.chdir(repo)
    _git(repo, "checkout", "--detach", "-q")

    changes = check_fast.collect_changes(None)

    assert changes.fail_open_reason is not None
    assert "detached" in changes.fail_open_reason.lower()


def test_collect_changes_without_a_repository_fails_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    changes = check_fast.collect_changes(None)

    assert changes.fail_open_reason is not None


def test_collect_changes_non_utf8_event_fails_open(
    repository: tuple[Path, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clean_base_env: None,
) -> None:
    repo, _base = repository
    monkeypatch.chdir(repo)
    event = tmp_path / "event.json"
    event.write_bytes(b"\xff")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))

    changes = check_fast.collect_changes(None)

    assert changes.fail_open_reason is not None


def test_collect_changes_handles_non_utf8_paths(
    repository: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base = repository
    monkeypatch.chdir(repo)
    (repo / "docs").mkdir()
    name = os.fsdecode(b"docs/caf\xe9.md")
    (repo / name).write_bytes(b"x")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "non-utf8")

    changes = check_fast.collect_changes(base)

    assert changes.fail_open_reason is None
    assert name in changes.paths


def test_collect_changes_rejects_unpassable_event_ref(
    repository: tuple[Path, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clean_base_env: None,
) -> None:
    repo, _base = repository
    monkeypatch.chdir(repo)
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"before": "bad\u0000ref"}), encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))

    changes = check_fast.collect_changes(None)

    assert changes.fail_open_reason is not None


def test_print_plan_escapes_non_utf8_paths(capsys: pytest.CaptureFixture[str]) -> None:
    name = os.fsdecode(b"docs/caf\xe9.md")
    changes = check_fast.ChangeSet((name,), "HEAD", "a" * 40, None)
    plan = check_fast.Plan((), (), (), False, "test")

    check_fast.print_plan(changes, plan)

    out = capsys.readouterr().out
    assert "caf" in out
    assert "\\udce9" in out


def test_print_plan_escapes_non_utf8_base_ref(capsys: pytest.CaptureFixture[str]) -> None:
    base = os.fsdecode(b"integration-caf\xe9")
    changes = check_fast.ChangeSet((), base, "a" * 40, None)
    plan = check_fast.Plan((), (), (), False, "test")

    check_fast.print_plan(changes, plan)

    out = capsys.readouterr().out
    assert "caf" in out
    assert "\\udce9" in out


def test_print_plan_flushes_before_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeStdout:
        def __init__(self) -> None:
            self.flushed = False

        def write(self, _text: str) -> None:
            pass

        def flush(self) -> None:
            self.flushed = True

    fake = FakeStdout()
    monkeypatch.setattr(check_fast.sys, "stdout", fake)
    changes = check_fast.ChangeSet((), None, None, "detached HEAD")
    plan = check_fast.Plan((), (), (), True, "detached HEAD")

    check_fast.print_plan(changes, plan)

    assert fake.flushed is True


def test_collect_changes_handles_non_utf8_branch_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clean_base_env: None
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    _commit(repo, "initial", {"README.md": "initial\n"})
    branch = os.fsdecode(b"feature-caf\xe9")
    _git(repo, "checkout", "-q", "-b", branch)
    _commit(repo, "change", {"docs/notes.md": "notes\n"})
    monkeypatch.chdir(repo)

    changes = check_fast.collect_changes(None)

    assert changes.fail_open_reason is None
    assert changes.base_ref == "main"
    assert "docs/notes.md" in changes.paths


def test_main_reaches_dispatch_with_non_utf8_base(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clean_base_env: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    main = tmp_path / "main"
    main.mkdir()
    _git(main, "init", "-q", "-b", "integration")
    _git(main, "config", "user.name", "Test User")
    _git(main, "config", "user.email", "test@example.invalid")
    _commit(main, "initial", {"README.md": "initial\n"})
    base_branch = os.fsdecode(b"integration-caf\xe9")
    _git(main, "checkout", "-q", "-b", base_branch)
    _commit(main, "base", {"base.txt": "base\n"})
    feature = tmp_path / "feature"
    _git(main, "worktree", "add", "-q", "-b", "feature", str(feature))
    _commit(feature, "change", {"docs/notes.md": "notes\n"})
    monkeypatch.chdir(feature)
    dispatched: dict[str, check_fast.Plan] = {}

    def fake_run_plan(plan: check_fast.Plan, *, make: str, quiet: str) -> int:
        dispatched["plan"] = plan
        return 0

    monkeypatch.setattr(check_fast, "run_plan", fake_run_plan)

    assert check_fast.main(["--registry", str(REGISTRY)]) == 0
    out = capsys.readouterr().out
    assert "caf" in out
    assert "\\udce9" in out
    assert dispatched["plan"].sections == ()
    assert dispatched["plan"].selected_gates == ()


def test_main_fails_open_when_git_trace_is_not_utf8(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clean_base_env: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    main = tmp_path / "main"
    main.mkdir()
    _git(main, "init", "-q", "-b", "integration")
    _git(main, "config", "user.name", "Test User")
    _git(main, "config", "user.email", "test@example.invalid")
    _commit(main, "initial", {"README.md": "initial\n"})
    base_branch = os.fsdecode(b"integration-caf\xe9")
    _git(main, "checkout", "-q", "-b", base_branch)
    _commit(main, "base", {"base.txt": "base\n"})
    feature = tmp_path / "feature"
    _git(main, "worktree", "add", "-q", "-b", "feature", str(feature))
    _commit(feature, "change", {"docs/notes.md": "notes\n"})
    monkeypatch.chdir(feature)
    monkeypatch.setenv("GIT_TRACE", "1")
    dispatched: dict[str, check_fast.Plan] = {}

    def fake_run_plan(plan: check_fast.Plan, *, make: str, quiet: str) -> int:
        dispatched["plan"] = plan
        return 0

    monkeypatch.setattr(check_fast, "run_plan", fake_run_plan)

    assert check_fast.main(["--registry", str(REGISTRY)]) == 0
    assert dispatched["plan"].full_set is True
    assert "full set" in capsys.readouterr().out


def test_collect_changes_handles_non_utf8_worktree_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clean_base_env: None
) -> None:
    main = tmp_path / "main"
    main.mkdir()
    _git(main, "init", "-q", "-b", "integration")
    _git(main, "config", "user.name", "Test User")
    _git(main, "config", "user.email", "test@example.invalid")
    _commit(main, "initial", {"README.md": "initial\n"})
    feature = tmp_path / os.fsdecode(b"feature-caf\xe9")
    _git(main, "worktree", "add", "-q", "-b", "feature", os.fsdecode(feature))
    _commit(feature, "change", {"docs/notes.md": "notes\n"})
    monkeypatch.chdir(feature)

    changes = check_fast.collect_changes(None)

    assert changes.fail_open_reason is None
    assert changes.base_ref == "integration"
    assert "docs/notes.md" in changes.paths


# ---------------------------------------------------------------------------
# One shared base-ref implementation and the tier documentation
# ---------------------------------------------------------------------------


def test_both_gates_use_the_shared_base_ref_implementation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import _vintage_git
    import check_commit_testimony

    calls: list[tuple[str, type[Exception]]] = []

    def fake_resolve(ref: str, error_cls: type[Exception]) -> str:
        calls.append((ref, error_cls))
        return "a" * 40

    monkeypatch.setattr(_git_refs, "resolve_commit", fake_resolve)

    assert check_commit_testimony._resolve_commit("HEAD") == "a" * 40
    assert _vintage_git._resolve_commit("HEAD") == "a" * 40
    assert calls == [
        ("HEAD", check_commit_testimony.TestimonyError),
        ("HEAD", _vintage_git.VintageError),
    ]


def test_check_fast_uses_the_shared_base_ref_selection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str | None, dict[str, object]]] = []

    def fake_select(explicit: str | None, **kwargs: object) -> str | None:
        calls.append((explicit, kwargs))
        return "main"

    monkeypatch.setattr(_git_refs, "select_base_ref", fake_select)

    assert check_fast._select_base_ref(None) == "main"
    assert calls == [
        (
            None,
            {
                "env_var": "CHECK_FAST_BASE_REF",
                "error_cls": check_fast.CheckFastError,
                "fallback": None,
            },
        )
    ]


def test_registry_description_names_the_check_fast_exception() -> None:
    data = json.loads(REGISTRY.read_text(encoding="utf-8"))
    description = " ".join(data["description"].split()).lower()

    assert "make check" in description
    assert "make check-fast" in description
    assert "skip" in description
    assert "make check-fast" in _TRIGGER_INPUTS_CONTRACT


TIER_TARGETS = {
    "change": "make check-change T=<path-or-node>",
    "task": "make check-task",
    "release": "make check-release",
}


def _tier_table_commands(path: str) -> dict[str, str]:
    lines = (REPO_ROOT / path).read_text(encoding="utf-8").splitlines()
    header = next(i for i, line in enumerate(lines) if re.match(r"^\|?\s*Tier\s*\|", line.strip()))
    commands = {}
    for line in lines[header + 2 :]:
        stripped = line.strip()
        if not stripped or "|" not in stripped:
            break
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        tier = cells[0].strip("`")
        assert tier in TIER_TARGETS, (path, tier, line)
        assert tier not in commands, (path, tier)
        found = re.findall(r"`(make [^`]+)`", cells[-1])
        assert len(found) == 1, (path, tier, cells[-1])
        commands[tier] = found[0]
    assert len(commands) == len(TIER_TARGETS), (path, sorted(commands))
    return commands


def test_adaptive_tiers_match_validation_policy() -> None:
    intake = yaml.safe_load((REPO_ROOT / "adaptive.intake.yml").read_text(encoding="utf-8"))
    tiers = intake["quality_gate_authority"]["gates"]

    assert sorted(tiers) == ["change", "release", "task"]
    assert all(len(tiers[tier]) == 1 for tier in TIER_TARGETS)
    assert {tier: tiers[tier][0] for tier in TIER_TARGETS} == TIER_TARGETS
    assert _tier_table_commands("docs/technical/validation_policy.md") == TIER_TARGETS


def test_ai_context_tiers_match_the_validation_tier_targets() -> None:
    assert _tier_table_commands("docs/technical/ai_context.md") == TIER_TARGETS


def test_latest_release_tag_picks_the_highest_version(
    repository: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Version order is numeric, the ``v`` prefix is accepted, other tags are not releases."""
    repo, _base = repository
    monkeypatch.chdir(repo)

    assert _git_refs.latest_release_tag(RuntimeError) is None

    _git(repo, "tag", "0.9.0")
    _git(repo, "tag", "9")
    _commit(repo, "second", {"README.md": "second\n"})
    _git(repo, "tag", "-a", "v0.10.0", "-m", "release")
    _commit(repo, "third", {"README.md": "third\n"})
    _git(repo, "tag", "nightly-1")

    assert _git_refs.latest_release_tag(RuntimeError) == "v0.10.0"


def test_latest_release_tag_excludes_the_tag_at_head(
    repository: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The checked-out release is not its own baseline."""
    repo, _base = repository
    monkeypatch.chdir(repo)
    _git(repo, "tag", "0.9.0")
    _commit(repo, "second", {"README.md": "second\n"})
    _git(repo, "tag", "0.10.0")

    assert _git_refs.latest_release_tag(RuntimeError) == "0.9.0"


def test_latest_release_tag_excludes_the_requested_head(
    repository: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A tagged requested head distinct from checkout HEAD is never its own baseline."""
    repo, _base = repository
    monkeypatch.chdir(repo)
    _git(repo, "tag", "0.9.0")
    _commit(repo, "second", {"README.md": "second\n"})
    _git(repo, "tag", "0.10.0")
    _commit(repo, "third", {"README.md": "third\n"})

    assert _git_refs.latest_release_tag(RuntimeError, head_ref="0.10.0") == "0.9.0"
    assert _git_refs.latest_release_tag(RuntimeError) == "0.10.0"
    # A tag descending from the requested head is not an eligible baseline either.
    assert _git_refs.latest_release_tag(RuntimeError, head_ref="0.9.0") is None


def test_latest_release_tag_is_keyed_to_requested_head_not_checkout(
    repository: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same qualifying ancestor tag is selected from any checkout."""
    repo, _base = repository
    monkeypatch.chdir(repo)
    _git(repo, "tag", "0.9.0")
    second = _commit(repo, "second", {"README.md": "second\n"})
    _git(repo, "tag", "0.10.0")
    third = _commit(repo, "third", {"README.md": "third\n"})

    assert _git_refs.latest_release_tag(RuntimeError, head_ref=third) == "0.10.0"
    _git(repo, "checkout", "-q", second)
    assert _git_refs.latest_release_tag(RuntimeError, head_ref=third) == "0.10.0"
    assert _git_refs.latest_release_tag(RuntimeError, head_ref=second) == "0.9.0"
