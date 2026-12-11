"""Contracts for the change-aware inner-loop selector (``make check-fast``)."""

from __future__ import annotations

import json
import os
import subprocess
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


def test_adaptive_change_tier_names_check_fast() -> None:
    intake = yaml.safe_load((REPO_ROOT / "adaptive.intake.yml").read_text(encoding="utf-8"))
    tiers = intake["quality_gate_authority"]["gates"]

    assert any("make check-fast QUIET=1" in line for line in tiers["change"])
    assert not any(line.strip() in {"make lint", "make typecheck"} for line in tiers["change"])
    assert any("poetry run pytest" in line for line in tiers["change"])
    assert any("make check QUIET=1" in line for line in tiers["task"])


def test_validation_policy_tiers_name_check_fast() -> None:
    text = (REPO_ROOT / "docs/technical/validation_policy.md").read_text(encoding="utf-8")
    change_row = next(line for line in text.splitlines() if line.startswith("| `change`"))
    task_row = next(line for line in text.splitlines() if line.startswith("| `task`"))

    assert "make check-fast QUIET=1" in change_row
    assert "make check QUIET=1" in task_row


def test_ai_context_change_tier_names_check_fast() -> None:
    text = (REPO_ROOT / "docs/technical/ai_context.md").read_text(encoding="utf-8")
    change_row = next(line for line in text.splitlines() if line.startswith("| `change`"))

    assert "make check-fast QUIET=1" in change_row
    assert '-m "not e2e"' in change_row
    assert "-o addopts= --no-cov" in change_row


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
