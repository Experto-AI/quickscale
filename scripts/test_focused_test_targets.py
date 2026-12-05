"""
The focused-run passthrough (`make test-unit K=...` / `ARGS=...`).

The behaviour under test is the reason the feature exists: the per-package
pyproject.toml addopts carry ``--cov-fail-under=90``, so a narrowed selection
used to fail on coverage even when every selected test passed. These assertions
pin the focused-run behavior and the diagnostic unit coverage reports.

``make -n`` is used so nothing is executed; only the recipe text is inspected.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _environment(*, extra: dict[str, str] | None = None) -> dict[str, str]:
    """Caller settings that would otherwise change the recipe under test."""
    # These suites run inside `make check-gate-suites`, so an outer `make ci
    # ONLY=...` would reach the nested make through MAKEFLAGS (which carries
    # command-line variable assignments to sub-makes regardless of `unexport`)
    # and contaminate the recipe under test. An outer worker-count or section
    # selection is equally irrelevant when a case is asserting the repository
    # default. Each invocation must stand alone; tests for explicit overrides
    # pass them directly in make_args or extra below.
    environment = {
        key: value
        for key, value in os.environ.items()
        if key
        not in {
            "MAKEFLAGS",
            "MFLAGS",
            "MAKELEVEL",
            "GNUMAKEFLAGS",
            "K",
            "ARGS",
            "MODULE",
            "SECTIONS",
            "SECTION",
            "ONLY",
            "FROM",
            "PYTEST_XDIST_WORKERS",
        }
    }
    if extra:
        environment.update(extra)
    return environment


def _recipe(*make_args: str, extra_env: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        ["make", "-n", *make_args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        env=_environment(extra=extra_env),
    )
    assert result.returncode == 0, result.stderr
    # Recipes are backslash-continued; flatten so flags are greppable.
    return " ".join(result.stdout.replace("\\\n", " ").split())


@pytest.mark.parametrize("section", ["core", "cli", "ui"])
def test_default_unit_run_defers_to_combined_coverage_gate(section: str) -> None:
    recipe = _recipe("test-unit", f"SECTION={section}", "UNIT_COVERAGE_REPORT_ONLY=1")
    assert "--cov-fail-under=0" in recipe
    assert "--no-cov" not in recipe


def test_standalone_cli_keeps_coverage_threshold() -> None:
    assert "--cov-fail-under=90" in _recipe("test-unit", "SECTION=cli")


def test_focused_run_drops_the_coverage_gate() -> None:
    """A narrowed selection measures almost no code; the 90% gate is noise."""
    recipe = _recipe("test-unit", "K=test_example")
    assert "--cov-fail-under" not in recipe
    assert "--no-cov" in recipe
    # -o addopts= is required: the gate is re-imposed by pyproject addopts
    # regardless of what the recipe passes.
    assert "-o addopts=" in recipe
    assert "-k 'test_example'" in recipe


def test_focused_run_still_excludes_integration_and_e2e_markers() -> None:
    """Clearing addopts must not widen the selection to slow or DB-bound tests."""
    recipe = _recipe("test-unit", "K=test_example")
    assert '-m "not integration and not e2e"' in recipe


def test_raw_args_are_word_split_for_pytest() -> None:
    recipe = _recipe("test-unit", "ARGS=-x --lf")
    assert "-x --lf" in recipe


def test_focused_run_defaults_to_serial() -> None:
    """A one-test selection should not pay for a 16-worker xdist fan-out."""
    assert "--dist loadfile" not in _recipe("test-unit", "K=test_example")


def test_explicit_worker_count_still_wins_in_focused_mode() -> None:
    recipe = _recipe("test-unit", "K=test_example", "PYTEST_XDIST_WORKERS=4")
    assert "-n 4 --dist loadfile" in recipe


def test_focused_run_warns_that_it_is_not_a_gate() -> None:
    assert "coverage gate disabled" in _recipe("test-unit", "K=test_example")


def test_unfocused_run_prints_no_warning() -> None:
    """An unscoped run produces reports without a focused-run warning."""
    assert "coverage gate disabled" not in _recipe("test-unit")


@pytest.mark.parametrize(
    ("make_args", "expected"),
    [
        (("ONLY=integration",), "--only 'integration'"),
        (("FROM=coverage",), "--from 'coverage'"),
        (("SKIP_INSTALL=1",), "--skip-install"),
    ],
)
def test_ci_forwards_stage_selection(make_args: tuple[str, ...], expected: str) -> None:
    assert expected in _recipe("ci", *make_args)


def test_ci_without_selection_forwards_no_stage_flags() -> None:
    """The default `make ci` invocation must stay exactly as it was."""
    recipe = _recipe("ci")
    for flag in ("--only", "--from", "--skip-install"):
        assert flag not in recipe


def test_full_ci_e2e_runs_privileged_lane_once_after_restricted_ci() -> None:
    recipe = _recipe("ci-e2e")
    restricted = "scripts/check_ci_locally.sh --e2e"
    privileged = "make test-bypassrls"
    assert recipe.count(privileged) == 1
    assert recipe.index(restricted) < recipe.index(privileged)


@pytest.mark.parametrize(
    "selector",
    ["ONLY=integration", "FROM=coverage", "SKIP_INSTALL=1"],
)
def test_partial_ci_e2e_does_not_run_privileged_lane(selector: str) -> None:
    assert "make test-bypassrls" not in _recipe("ci-e2e", selector)


def test_website_migration_paths_preserve_literal_make_syntax() -> None:
    """The documented migration entrypoint must transport path syntax as data."""
    recipe = _recipe(
        "website-migrate-fresh",
        "DONOR=/tmp/$(shell uname -s)",
        "RECIPIENT=/tmp/recipient path",
        "REPORT=/tmp/report's $(HOME).json",
    )
    assert "/tmp/$(shell uname -s)" in recipe
    assert "/tmp/Linux" not in recipe
    assert "/tmp/recipient path" in recipe
    assert "/tmp/report'\\''s $(HOME).json" in recipe


def test_website_migration_executes_with_literal_path_arguments(
    tmp_path: Path,
) -> None:
    """Make and shell syntax in paths must reach the CLI without evaluation."""
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    capture_path = tmp_path / "captured-arguments"
    fake_poetry = fake_bin / "poetry"
    fake_poetry.write_text('#!/bin/sh\nprintf \'%s\\n\' "$@" > "$WEBSITE_MIGRATION_CAPTURE"\n')
    fake_poetry.chmod(0o755)
    donor = "/tmp/$(shell printf make-expanded)"
    recipient = "/tmp/$(printf shell-expanded)"
    report = "/tmp/report's $(HOME).json"
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in {"MAKEFLAGS", "MFLAGS", "MAKELEVEL", "GNUMAKEFLAGS"}
    }
    environment["PATH"] = f"{fake_bin}{os.pathsep}{environment['PATH']}"
    environment["WEBSITE_MIGRATION_CAPTURE"] = str(capture_path)

    result = subprocess.run(
        [
            "make",
            "website-migrate-fresh",
            f"DONOR={donor}",
            f"RECIPIENT={recipient}",
            f"REPORT={report}",
            f"PYTHON={sys.executable}",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        env=environment,
    )

    assert result.returncode == 0, result.stderr
    assert capture_path.read_text().splitlines() == [
        "run",
        "python",
        "scripts/website_migrate.py",
        "fresh-first",
        "--donor",
        donor,
        "--recipient",
        recipient,
        "--report-path",
        report,
    ]


def test_website_migration_iterate_paths_preserve_literal_make_syntax() -> None:
    """The iterate entrypoint must transport path syntax as data."""
    recipe = _recipe(
        "website-migrate-iterate",
        "DONOR=/tmp/$(shell uname -s)",
        "RECIPIENT=/tmp/recipient path",
        "REPORT=/tmp/report's $(HOME).json",
    )
    assert "/tmp/$(shell uname -s)" in recipe
    assert "/tmp/Linux" not in recipe
    assert "/tmp/recipient path" in recipe
    assert "/tmp/report'\\''s $(HOME).json" in recipe


def test_website_migration_iterate_executes_with_literal_path_arguments(
    tmp_path: Path,
) -> None:
    """Make and shell syntax in paths must reach the iterate CLI without evaluation."""
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    capture_path = tmp_path / "captured-arguments"
    fake_poetry = fake_bin / "poetry"
    fake_poetry.write_text('#!/bin/sh\nprintf \'%s\\n\' "$@" > "$WEBSITE_MIGRATION_CAPTURE"\n')
    fake_poetry.chmod(0o755)
    donor = "/tmp/$(shell printf make-expanded)"
    recipient = "/tmp/$(printf shell-expanded)"
    report = "/tmp/report's $(HOME).json"
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in {"MAKEFLAGS", "MFLAGS", "MAKELEVEL", "GNUMAKEFLAGS"}
    }
    environment["PATH"] = f"{fake_bin}{os.pathsep}{environment['PATH']}"
    environment["WEBSITE_MIGRATION_CAPTURE"] = str(capture_path)

    result = subprocess.run(
        [
            "make",
            "website-migrate-iterate",
            f"DONOR={donor}",
            f"RECIPIENT={recipient}",
            f"REPORT={report}",
            f"PYTHON={sys.executable}",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        env=environment,
    )

    assert result.returncode == 0, result.stderr
    assert capture_path.read_text().splitlines() == [
        "run",
        "python",
        "scripts/website_migrate.py",
        "iterate",
        "--donor",
        donor,
        "--recipient",
        recipient,
        "--report-path",
        report,
    ]


def test_release_gate_does_not_repeat_ci_e2e_privileged_lane() -> None:
    assert "make test-bypassrls" not in _recipe("release-gate")


def test_integration_focus_disables_the_module_coverage_gate() -> None:
    """The per-module mean-coverage check is as meaningless on a subset."""
    recipe = _recipe("test-integration", "K=test_example")
    assert "_QS_SKIP_COVERAGE_GATE=1" in recipe
    assert "-- -k 'test_example'" in recipe


def test_integration_without_focus_keeps_its_coverage_gate() -> None:
    recipe = _recipe("test-integration")
    assert "_QS_SKIP_COVERAGE_GATE=1" not in recipe


def test_integration_module_scopes_the_run() -> None:
    """MODULE=<name> must actually reach the runner, not just the help text."""
    recipe = _recipe("test-integration", "MODULE=blog")
    assert "_QS_TEST_MODULE='blog'" in recipe


def test_integration_without_module_passes_empty_scope() -> None:
    """No MODULE keeps today's all-module behaviour (empty _QS_TEST_MODULE)."""
    recipe = _recipe("test-integration")
    assert "_QS_TEST_MODULE=''" in recipe


def test_integration_jobs_make_variable_reaches_the_runner() -> None:
    """JOBS is the public make knob; the runner receives it as an internal variable."""
    recipe = _recipe("test-integration", "JOBS=8")
    assert "_QS_INTEGRATION_JOBS='8'" in recipe


def test_focused_single_module_run_requires_a_collected_test() -> None:
    """A mistyped -k in one module must fail instead of passing zero tests."""
    recipe = _recipe("test-integration", "MODULE=blog", "K=test_example")
    assert "_QS_REQUIRE_TESTS=1" in recipe


def test_focused_all_module_run_requires_one_collected_test() -> None:
    """An all-module -k run tolerates per-module misses but not a total miss."""
    recipe = _recipe("test-integration", "K=test_example")
    assert "_QS_REQUIRE_TESTS=1" not in recipe
    assert "_QS_REQUIRE_ANY_TESTS=1" in recipe


def test_ci_parallel_make_variable_reaches_the_runner() -> None:
    """CI_PARALLEL is the public make knob; the runner receives it as an internal variable."""
    recipe = _recipe("ci", "CI_PARALLEL=0")
    assert "_QS_CI_PARALLEL='0'" in recipe


# --- Scoped module test routing --------------------------------------------
#
# The `test` target is excluded from the plain `make -n` helper above because a
# recipe line containing `$(MAKE)` is executed even in dry-run mode. These cases
# keep that recursion but pass `RESET_FAILURE_CACHES=:` so the outer shell only
# reaches the recursively dry-run integration target; nothing runs pytest.


def test_default_test_run_propagates_a_unit_failure() -> None:
    """A failed unit child stops the default combined target, not exit 0."""
    recipe = _recipe(
        "test",
        "RESET_FAILURE_CACHES=:",
        "RECORD_FAILURES_ON_FAIL_DELEGATED=:",
    )
    assert "make test-unit SECTIONS=" in recipe
    assert "; make test-integration" in recipe
    assert "make test-unit && make test-integration" not in recipe


def test_explicit_full_sections_run_both_children() -> None:
    """An explicit full SECTIONS selection keeps the combined dispatch."""
    recipe = _recipe(
        "test",
        "SECTIONS=quickscale core cli devtools ui modules",
        "RESET_FAILURE_CACHES=:",
        "RECORD_FAILURES_ON_FAIL=:",
        "RECORD_FAILURES_ON_FAIL_DELEGATED=:",
    )
    assert 'make test-unit SECTIONS="quickscale core cli devtools ui"' in recipe
    assert "make test-integration" in recipe


def test_split_selector_clears_section_for_the_unit_child() -> None:
    """A split default selection cannot leak SECTION=modules into the unit child."""
    recipe = _recipe(
        "test",
        "SECTIONS=quickscale core cli devtools ui",
        "SECTION=modules",
        "RESET_FAILURE_CACHES=:",
        "RECORD_FAILURES_ON_FAIL=:",
        "RECORD_FAILURES_ON_FAIL_DELEGATED=:",
    )
    assert 'make test-unit SECTIONS="quickscale core cli devtools ui" SECTION=""' in recipe
    assert "make test-integration" in recipe


def test_default_test_run_forwards_environment_focus() -> None:
    """Environment-supplied focus reaches both combined children."""
    recipe = _recipe(
        "test",
        "RESET_FAILURE_CACHES=:",
        "RECORD_FAILURES_ON_FAIL=:",
        "RECORD_FAILURES_ON_FAIL_DELEGATED=:",
        extra_env={"K": "test_example", "ARGS": "-x --lf"},
    )
    assert (
        'make test-unit SECTIONS="quickscale core cli devtools ui" '
        "SECTION=\"\" K='test_example' ARGS='-x --lf'" in recipe
    )
    assert "make test-integration K='test_example' ARGS='-x --lf'" in recipe


def test_scoped_module_test_routes_through_the_owned_postgres_profile() -> None:
    """A scoped module run must not fall back to an ambient database."""
    # An invalid PYTEST_ADDOPTS is a sentinel: if an inherited selector wakes
    # a direct core/CLI/UI pytest branch, that pytest fails instead of running.
    recipe = _recipe(
        "test",
        "SECTION=modules",
        "RESET_FAILURE_CACHES=:",
        "RECORD_FAILURES_ON_FAIL=:",
        "RECORD_FAILURES_ON_FAIL_DELEGATED=:",
        extra_env={"PYTEST_ADDOPTS": "--qs-control-sentinel"},
    )
    assert (
        "provision_ci_postgres.sh run --profile restricted -- scripts/test_integration.sh" in recipe
    )
    assert 'pytest "$mod/tests/"' not in recipe


def test_scoped_module_test_forwards_module_and_focus_to_the_runner() -> None:
    """MODULE and K= keep their existing scope semantics on the owned runner."""
    recipe = _recipe(
        "test",
        "SECTION=modules",
        "MODULE=blog",
        "K=test_example",
        "RESET_FAILURE_CACHES=:",
        "RECORD_FAILURES_ON_FAIL=:",
        "RECORD_FAILURES_ON_FAIL_DELEGATED=:",
        extra_env={"PYTEST_ADDOPTS": "--qs-control-sentinel"},
    )
    assert "_QS_TEST_MODULE='blog'" in recipe
    assert "_QS_SKIP_COVERAGE_GATE=1" in recipe
    assert "_QS_REQUIRE_TESTS=1" in recipe
    assert "-- -k 'test_example'" in recipe


def test_scoped_module_test_forwards_environment_jobs_to_the_runner() -> None:
    """JOBS supplied through the environment keeps its worker cap through delegation."""
    recipe = _recipe(
        "test",
        "SECTION=modules",
        "RESET_FAILURE_CACHES=:",
        "RECORD_FAILURES_ON_FAIL=:",
        "RECORD_FAILURES_ON_FAIL_DELEGATED=:",
        extra_env={"JOBS": "2", "PYTEST_ADDOPTS": "--qs-control-sentinel"},
    )
    assert "JOBS='2'" in recipe
    assert "_QS_INTEGRATION_JOBS='2'" in recipe


def test_scoped_module_test_forwards_environment_focus_to_the_runner() -> None:
    """K=/ARGS= supplied through the environment keep working through delegation."""
    recipe = _recipe(
        "test",
        "SECTION=modules",
        "RESET_FAILURE_CACHES=:",
        "RECORD_FAILURES_ON_FAIL=:",
        "RECORD_FAILURES_ON_FAIL_DELEGATED=:",
        extra_env={
            "K": "test_example",
            "ARGS": "-x --lf",
            "PYTEST_ADDOPTS": "--qs-control-sentinel",
        },
    )
    assert "_QS_SKIP_COVERAGE_GATE=1" in recipe
    assert "-- -k 'test_example' -x --lf" in recipe


def test_scoped_module_test_requires_any_match_for_all_modules() -> None:
    """A focused all-module delegation must reject a wholly empty selection."""
    recipe = _recipe(
        "test",
        "SECTION=modules",
        "K=test_example",
        "RESET_FAILURE_CACHES=:",
        "RECORD_FAILURES_ON_FAIL=:",
        "RECORD_FAILURES_ON_FAIL_DELEGATED=:",
        extra_env={"PYTEST_ADDOPTS": "--qs-control-sentinel"},
    )
    assert "_QS_REQUIRE_ANY_TESTS=1" in recipe


@pytest.mark.parametrize("selector", ['blog"', "blog/"])
def test_scoped_module_test_rejects_an_unsafe_module_selector(selector: str) -> None:
    """A non-slug MODULE fails before the recursive dispatch or provisioning."""
    result = subprocess.run(
        [
            "make",
            "-n",
            "test",
            "SECTION=modules",
            f"MODULE={selector}",
            "RESET_FAILURE_CACHES=:",
            "RECORD_FAILURES_ON_FAIL=:",
            "RECORD_FAILURES_ON_FAIL_DELEGATED=:",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        env=_environment(),
    )
    assert result.returncode != 0
    assert "MODULE must be a bare alphanumeric slug" in result.stdout
    # The control itself must not overwrite the shared retry record.
    assert "record_failures.py record" not in result.stdout


def test_integration_rejects_a_non_slug_module_before_provisioning() -> None:
    """A direct test-integration selector is validated before any container."""
    environment = _environment()
    environment["GITHUB_ACTIONS"] = "true"
    result = subprocess.run(
        [
            "make",
            "test-integration",
            "MODULE=blog/",
            "RESET_FAILURE_CACHES=:",
            "RECORD_FAILURES_ON_FAIL=:",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        env=environment,
    )
    assert result.returncode != 0
    assert "MODULE must be a bare alphanumeric slug" in result.stdout
    assert "record_failures.py record" not in result.stdout


def test_concurrency_make_variables_transport_make_syntax_literally() -> None:
    """Caller values are data: Make syntax must not execute while preparing the recipe."""
    hostile = "$(shell printf hacked)"
    assert hostile in _recipe("test-integration", f"JOBS={hostile}")
    assert hostile in _recipe("ci", f"CI_PARALLEL={hostile}")


def test_coverage_phase_transports_the_tooling_backups_connection() -> None:
    """Standalone test-cov maps _QS_BACKUPS_DB_* onto the suite's product names."""
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    expected = {
        "NAME": "test_quickscale_backups",
        "USER": "postgres",
        "HOST": "localhost",
        "PORT": "5432",
        "PASSWORD": "",
    }
    for suffix, default in expected.items():
        assert f'QS_BACKUPS_DB_{suffix}="$${{_QS_BACKUPS_DB_{suffix}:-{default}}}"' in makefile


def test_integration_rejects_an_unknown_module() -> None:
    """An unknown MODULE fails fast, mirroring the `test` target's check."""
    result = subprocess.run(
        [
            "make",
            "test-integration",
            "MODULE=does-not-exist",
            "RESET_FAILURE_CACHES=:",
            "RECORD_FAILURES_ON_FAIL=:",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        env=_environment(),
    )
    assert result.returncode != 0
    assert "MODULE=does-not-exist does not exist" in result.stdout


def test_integration_rejects_a_module_scope_with_no_eligible_suite() -> None:
    """
    A MODULE with no eligible suite must not silently run zero and pass.

    A trailing slash, or a module with no ``tests/``, passes the ``-d`` check
    but selects nothing. GITHUB_ACTIONS=true skips the PostgreSQL
    lease/provisioning path so this needs no database.
    """
    environment = dict(os.environ)
    environment["GITHUB_ACTIONS"] = "true"
    environment["_QS_TEST_MODULE"] = "blog/"
    result = subprocess.run(
        ["bash", "scripts/test_integration.sh"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        env=environment,
    )
    assert result.returncode == 1
    assert "MODULE=blog/ has no" in result.stderr


# --- Failure recording safety properties -----------------------------------


def test_recording_trap_restores_the_original_exit_status() -> None:
    """
    Pin the exit-status restore in the recording trap.

    A shell that leaves an EXIT trap on a failing command adopts that command's
    status, so without the explicit re-exit a recorder hiccup could rewrite a
    failing test run's exit code -- including turning a red run green.
    """
    recipe = _recipe("test-unit")
    assert 'exit "$qs_status"' in recipe


def test_stale_failure_caches_are_cleared_before_a_recorded_run() -> None:
    """
    Pin the pre-run cache reset.

    Pytest only rewrites lastfailed for tests a run collected, so entries for
    deselected tests persist across sessions. Without this reset, a narrowed run
    records dozens of unrelated failures for `make retry` to replay.
    """
    recipe = _recipe("test-unit")
    assert "rm -f quickscale_core/.pytest_cache/v/cache/lastfailed" in recipe
    assert "quickscale_modules/*/.pytest_cache/v/cache/lastfailed" in recipe


@pytest.mark.parametrize("flag", ["--lf", "--last-failed", "--ff", "--stepwise"])
def test_cache_dependent_flags_suppress_the_reset(flag: str) -> None:
    """`ARGS='--lf'` needs pytest's cache intact, so the reset must stand down."""
    recipe = _recipe("test-unit", f"ARGS={flag}")
    assert "rm -f quickscale_core/.pytest_cache" not in recipe


def test_release_gate_skip_flag_drops_only_ci_e2e_covered_lanes() -> None:
    full = _recipe("release-gate")
    skipped = _recipe("release-gate", "SKIP_STEPS_COVERED_BY_CI_E2E=1")
    for lane in ("test-integration", "typecheck", "test-e2e", "quality"):
        assert f"make {lane}" in full
        assert f"make {lane}" not in skipped
    for kept in (
        "release-check-module-seals",
        "test_module_migration_topology.py",
        "test_all_module_initial_migrations_apply_from_embedded_sources",
        "make ui-snapshots",
    ):
        assert kept in full
        assert kept in skipped
