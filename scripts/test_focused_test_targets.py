"""
The focused-run passthrough (`make test-unit K=...` / `ARGS=...`).

The behaviour under test is the reason the feature exists: the per-package
pyproject.toml addopts carry ``--cov-fail-under=90``, so a narrowed selection
used to fail on coverage even when every selected test passed. These assertions
pin the focused-run behavior and the diagnostic unit coverage reports.

``make -n`` is used so nothing is executed; only the recipe text is inspected.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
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
    runner = (REPO_ROOT / "scripts" / "run_coverage_phases.sh").read_text(encoding="utf-8")
    expected = {
        "NAME": "test_quickscale_backups",
        "USER": "postgres",
        "HOST": "localhost",
        "PORT": "5432",
        "PASSWORD": "",
    }
    for suffix, default in expected.items():
        assert f'QS_BACKUPS_DB_{suffix}="${{_QS_BACKUPS_DB_{suffix}:-{default}}}"' in runner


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


def test_scoped_unit_run_clears_only_its_own_cache() -> None:
    """A scoped run must not erase another section's failure selection."""
    recipe = _recipe("test-unit", "SECTIONS=core")
    assert "rm -f quickscale_core/.pytest_cache" in recipe
    assert "quickscale_cli/.pytest_cache" not in recipe
    assert "quickscale_ui/.pytest_cache" not in recipe


# --- Unit-section fan-out wiring -------------------------------------------

# The fixture runs the real Makefile with a fake interpreter, so the wiring
# tests never touch this checkout's pytest caches or product files.  The fake
# answers the parse-time gate-target probe, records the recorder invocation,
# and can sleep or fail per section.
_FAKE_UNIT_PYTHON = """\
#!/usr/bin/env bash
set -u
if [ "${1:-}" = "scripts/sync_ci_gate_jobs.py" ] || [ "${1%*/sync_ci_gate_jobs.py}" != "$1" ]; then
    echo "check-fake"
    exit 0
fi
if [ "${1%*/record_failures.py}" != "$1" ]; then
    if [ "${2:-}" = "stage" ]; then
        echo unit
        exit 0
    fi
    printf 'record|%s\\n' "$*" >> "$FAKE_UNIT_CALLS"
    if [ "${2:-}" = "replay" ]; then
        printf '%s\\n' "${FAKE_RETRY_COMMANDS:-}"
    fi
    if [ "${2:-}" = "record" ]; then
        previous=""
        for arg in "$@"; do
            if [ "$previous" = "--failed-sections-file" ]; then
                cp "$arg" "$FAKE_RECORD_SECTIONS" 2>/dev/null || true
            fi
            previous="$arg"
        done
    fi
    exit 0
fi
tests_dir=""
for arg in "$@"; do
    case "$arg" in
        */tests) tests_dir="$arg" ;;
    esac
done
case "$tests_dir" in
    *quickscale_core/tests) section=core ;;
    *quickscale_cli/tests) section=cli ;;
    *quickscale_ui/tests) section=ui ;;
    *) section=unknown ;;
esac
printf '%s|%s\\n' "$section" "$*" >> "$FAKE_UNIT_ARGS"
printf '%s|%s\\n' "$section" "${COVERAGE_FILE:-none}" >> "$FAKE_UNIT_COVERAGE"
printf 'started test in %s\\n' "$section"
printf 'start %s %s\\n' "$section" "$$" >> "$FAKE_UNIT_EVENTS"
if [ -n "${FAKE_UNIT_SLEEP:-}" ]; then
    sleep "$FAKE_UNIT_SLEEP"
fi
echo "output of $section"
for failing in ${FAKE_UNIT_FAIL:-}; do
    if [ "$failing" = "$section" ]; then
        echo "failure detail of $section" >&2
        exit 7
    fi
done
exit 0
"""


def _unit_fixture(tmp_path: Path) -> Path:
    """Build a scratch checkout wired to the real Makefile and runner scripts."""
    fixture = tmp_path / "repo"
    fixture.mkdir()
    (fixture / "Makefile").symlink_to(REPO_ROOT / "Makefile")
    scripts = fixture / "scripts"
    scripts.mkdir()
    for name in ("gates.mk", "workspace_packages.mk", "_qs_jobs.sh", "run_unit_sections.sh"):
        (scripts / name).symlink_to(REPO_ROOT / "scripts" / name)
    return fixture


def _unit_environment(tmp_path: Path, **extra: str) -> dict[str, str]:
    fake_python = tmp_path / "fake_unit_python"
    fake_python.write_text(_FAKE_UNIT_PYTHON, encoding="utf-8")
    fake_python.chmod(0o755)
    environment = {
        key: value
        for key, value in os.environ.items()
        if key
        not in {
            "MAKEFLAGS",
            "MFLAGS",
            "MAKELEVEL",
            "K",
            "ARGS",
            "MODULE",
            "SECTIONS",
            "SECTION",
            "PYTHON",
            "PYTEST_XDIST_WORKERS",
            "QUIET",
            "UNIT_FAILED_SECTIONS_FILE",
            "COVERAGE_FILE",
            "_QS_RETRY",
        }
    }
    environment.update(
        {
            "PYTHON": str(fake_python),
            "FAKE_UNIT_ARGS": str(tmp_path / "args.log"),
            "FAKE_UNIT_COVERAGE": str(tmp_path / "coverage.log"),
            "FAKE_UNIT_CALLS": str(tmp_path / "calls.log"),
            "FAKE_UNIT_EVENTS": str(tmp_path / "events.log"),
            "FAKE_RECORD_SECTIONS": str(tmp_path / "recorded-sections.log"),
            "TMPDIR": str(tmp_path),
        }
    )
    environment.update(extra)
    return environment


def _run_make(tmp_path: Path, *make_args: str, **extra: str) -> subprocess.CompletedProcess[str]:
    fixture = _unit_fixture(tmp_path)
    return subprocess.run(
        ["make", *make_args],
        cwd=fixture,
        capture_output=True,
        text=True,
        timeout=180,
        env=_unit_environment(tmp_path, **extra),
    )


def _read_pairs(path: Path) -> dict[str, str]:
    pairs: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            section, _, payload = line.partition("|")
            pairs[section] = payload
    return pairs


def test_full_unit_run_fans_out_the_sections_when_workers_allow(tmp_path: Path) -> None:
    """An unscoped run with enough workers delegates to the concurrent runner."""
    result = _run_make(tmp_path, "test-unit", "PYTEST_XDIST_WORKERS=10")
    assert result.returncode == 0, result.stdout + result.stderr

    outputs = [line for line in result.stdout.splitlines() if line.startswith("output of")]
    assert outputs == ["output of core", "output of cli", "output of ui"]
    arguments = _read_pairs(tmp_path / "args.log")
    assert "-n 6 --dist loadfile" in arguments["core"]
    assert "-n 3 --dist loadfile" in arguments["cli"]
    assert "-n 1 --dist loadfile" in arguments["ui"]
    assert "--cov-report=html:htmlcov_core" in arguments["core"]
    assert "--cov-report=html:htmlcov_cli" in arguments["cli"]
    assert "--cov-report=html:htmlcov_ui" in arguments["ui"]
    assert len(set(_read_pairs(tmp_path / "coverage.log").values())) == 3


def test_serial_unit_run_keeps_the_sequential_recipe(tmp_path: Path) -> None:
    """PYTEST_XDIST_WORKERS=0 stays sequential with the inline coverage flags."""
    result = _run_make(tmp_path, "test-unit", "PYTEST_XDIST_WORKERS=0")
    assert result.returncode == 0, result.stdout + result.stderr

    arguments = _read_pairs(tmp_path / "args.log")
    assert "-n " not in arguments["core"]
    assert "--dist loadfile" not in arguments["core"]
    assert "htmlcov_core" not in arguments["core"]
    assert "--cov-report=html" in arguments["cli"]
    outputs = [line for line in result.stdout.splitlines() if line.startswith("output of")]
    assert outputs == ["output of core", "output of cli", "output of ui"]


def test_focused_unit_run_keeps_the_sequential_recipe(tmp_path: Path) -> None:
    """K= stays sequential with the coverage gate off."""
    result = _run_make(tmp_path, "test-unit", "K=test_example")
    assert result.returncode == 0, result.stdout + result.stderr

    arguments = _read_pairs(tmp_path / "args.log")
    for section in ("core", "cli", "ui"):
        assert "-k test_example" in arguments[section]
        assert "--no-cov" in arguments[section]
        assert "-o addopts=" in arguments[section]
        assert "-n " not in arguments[section]


def test_retry_attempts_every_recorded_command(tmp_path: Path) -> None:
    """A failing first rerun must not stop the remaining recorded commands."""
    result = _run_make(
        tmp_path,
        "retry",
        FAKE_RETRY_COMMANDS=("unit:entry:0\texit 3\nunit:entry:1\techo second-command-ran"),
    )
    assert result.returncode != 0
    assert "▶ exit 3" in result.stdout
    assert "▶ echo second-command-ran" in result.stdout
    assert "second-command-ran" in result.stdout
    calls = (tmp_path / "calls.log").read_text(encoding="utf-8")
    assert " retain " in calls
    assert " record " not in calls


def test_unscoped_fallback_retry_suppresses_the_child_record(tmp_path: Path) -> None:
    """The retry recipe owns the record; a fallback child must not rewrite it."""
    result = _run_make(
        tmp_path,
        "retry",
        FAKE_RETRY_COMMANDS="unit:fallback\tmake test-unit",
        FAKE_UNIT_FAIL="core",
    )
    assert result.returncode != 0
    calls = (tmp_path / "calls.log").read_text(encoding="utf-8")
    assert " record " not in calls
    retain_calls = [line for line in calls.splitlines() if " retain " in line]
    assert len(retain_calls) == 1
    assert "--keep unit:fallback," in retain_calls[0]


def test_green_retry_clears_the_record(tmp_path: Path) -> None:
    """A fully green replay reconciles to an empty keep set without rescanning caches."""
    result = _run_make(tmp_path, "retry", FAKE_RETRY_COMMANDS="unit:entry:0\ttrue")
    assert result.returncode == 0
    calls = (tmp_path / "calls.log").read_text(encoding="utf-8")
    retain_calls = [line for line in calls.splitlines() if " retain " in line]
    assert len(retain_calls) == 1
    assert "--keep" in retain_calls[0]
    assert " record " not in calls


@pytest.mark.parametrize(
    ("retry_commands", "kept", "dropped"),
    [
        (
            "coverage:fallback\tfalse\nintegration:fallback\ttrue",
            "coverage",
            "integration",
        ),
        (
            "coverage:fallback\ttrue\nintegration:fallback\tfalse",
            "integration",
            "coverage",
        ),
    ],
)
def test_mixed_retry_keeps_only_the_failed_stage(
    tmp_path: Path, retry_commands: str, kept: str, dropped: str
) -> None:
    """A stage whose replay passed is dropped; the red stage's record is kept."""
    result = _run_make(tmp_path, "retry", FAKE_RETRY_COMMANDS=retry_commands)
    assert result.returncode != 0
    assert "▶ false" in result.stdout
    assert "▶ true" in result.stdout
    calls = (tmp_path / "calls.log").read_text(encoding="utf-8")
    retain_calls = [line for line in calls.splitlines() if " retain " in line]
    assert len(retain_calls) == 1
    assert f"--keep {kept}:fallback," in retain_calls[0]
    assert dropped not in retain_calls[0]


def test_both_failed_stages_are_retained_together(tmp_path: Path) -> None:
    """A retry where both stages still fail keeps both records."""
    result = _run_make(
        tmp_path,
        "retry",
        FAKE_RETRY_COMMANDS=("coverage:fallback\tfalse\nintegration:fallback\tfalse"),
    )
    assert result.returncode != 0
    calls = (tmp_path / "calls.log").read_text(encoding="utf-8")
    retain_calls = [line for line in calls.splitlines() if " retain " in line]
    assert len(retain_calls) == 1
    assert "--keep coverage:fallback,integration:fallback," in retain_calls[0]


def test_all_replay_commands_suppress_child_recording(tmp_path: Path) -> None:
    """Every replay command suppresses child recording; the outer reconciliation owns the record."""
    result = _run_make(
        tmp_path,
        "retry",
        FAKE_RETRY_COMMANDS=(
            "integration:entry:0\techo entry-${_QS_RETRY:-none}\n"
            "coverage:fallback\techo fallback-${_QS_RETRY:-none}"
        ),
    )
    assert result.returncode == 0
    assert "entry-1" in result.stdout
    assert "fallback-1" in result.stdout


def _persisted_retry_fixture(tmp_path: Path, records: list[dict]) -> tuple[Path, Path]:
    """Build a scratch checkout that runs the real recorder through the retry recipe."""
    fixture = _unit_fixture(tmp_path)
    shutil.copy2(
        REPO_ROOT / "scripts" / "record_failures.py",
        fixture / "scripts" / "record_failures.py",
    )
    shutil.copy2(
        REPO_ROOT / "scripts" / "_record_failures_replay.py",
        fixture / "scripts" / "_record_failures_replay.py",
    )
    record_dir = fixture / ".quickscale"
    record_dir.mkdir()
    (record_dir / "last-failures.json").write_text(
        json.dumps({"version": 2, "records": records}), encoding="utf-8"
    )
    return fixture, record_dir


def _run_persisted_retry(
    tmp_path: Path,
    fixture: Path,
    *,
    tmpdir: Path | None = None,
    path_prefix: Path | None = None,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    fake_python = tmp_path / "real_recorder_python"
    fake_python.write_text(
        "#!/usr/bin/env bash\n"
        "set -u\n"
        'if [ "${1:-}" = "scripts/sync_ci_gate_jobs.py" ] || '
        '[ "${1%*/sync_ci_gate_jobs.py}" != "$1" ]; then echo check-fake; exit 0; fi\n'
        f'if [ "${{1%*/record_failures.py}}" != "$1" ]; then exec "{sys.executable}" "$@"; fi\n'
        "exit 0\n",
        encoding="utf-8",
    )
    fake_python.chmod(0o755)
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in {"MAKEFLAGS", "MFLAGS", "MAKELEVEL", "PYTHON", "TMPDIR"}
    }
    environment.update({"PYTHON": str(fake_python), "TMPDIR": str(tmpdir or tmp_path)})
    if path_prefix is not None:
        environment["PATH"] = f"{path_prefix}{os.pathsep}{environment['PATH']}"
    if extra_env is not None:
        environment.update(extra_env)
    return subprocess.run(
        ["make", "retry"],
        cwd=fixture,
        capture_output=True,
        text=True,
        timeout=180,
        env=environment,
    )


def _persisted_entry(repro: str, *, root: str = "quickscale_core") -> dict:
    return {
        "kind": "core",
        "root": root,
        "module": None,
        "ids": [f"tests/t.py::{repro}"],
        "repro": repro,
    }


def _persisted_record(stage: str, recorded_at: str, entries: list[dict]) -> dict:
    return {
        "stage": stage,
        "recorded_at": recorded_at,
        "entries": entries,
        "fallback_repro": f"make ci ONLY={stage}",
    }


def test_failed_retry_persists_every_originating_entry(tmp_path: Path) -> None:
    """Two failed focused entries keep both records, not just the last one."""
    fixture, record_dir = _persisted_retry_fixture(
        tmp_path,
        [
            _persisted_record("coverage", "2026-12-07T00:00:00+00:00", [_persisted_entry("false")]),
            _persisted_record(
                "integration",
                "2026-12-07T00:01:00+00:00",
                [_persisted_entry("false", root="quickscale_modules/blog")],
            ),
        ],
    )
    result = _run_persisted_retry(tmp_path, fixture)
    assert result.returncode != 0
    records = json.loads((record_dir / "last-failures.json").read_text(encoding="utf-8"))["records"]
    assert [record["stage"] for record in records] == ["coverage", "integration"]
    assert [record["entries"][0]["repro"] for record in records] == ["false", "false"]


def test_mixed_retry_drops_a_green_entry_within_the_same_stage(tmp_path: Path) -> None:
    """A fixed entry is dropped from a still-red stage; its red sibling stays."""
    fixture, record_dir = _persisted_retry_fixture(
        tmp_path,
        [
            _persisted_record(
                "unit",
                "2026-12-07T00:00:00+00:00",
                [_persisted_entry("true"), _persisted_entry("false")],
            )
        ],
    )
    result = _run_persisted_retry(tmp_path, fixture)
    assert result.returncode != 0
    records = json.loads((record_dir / "last-failures.json").read_text(encoding="utf-8"))["records"]
    assert [record["stage"] for record in records] == ["unit"]
    assert [entry["repro"] for entry in records[0]["entries"]] == ["false"]


def test_retry_replays_a_repaired_collection_error_via_the_stage(
    tmp_path: Path,
) -> None:
    """A collection error replays the originating lane and clears when it passes."""
    fixture = _unit_fixture(tmp_path)
    shutil.copy2(
        REPO_ROOT / "scripts" / "record_failures.py",
        fixture / "scripts" / "record_failures.py",
    )
    shutil.copy2(
        REPO_ROOT / "scripts" / "_record_failures_replay.py",
        fixture / "scripts" / "_record_failures_replay.py",
    )
    tests_dir = fixture / "quickscale_core" / "tests"
    tests_dir.mkdir(parents=True)
    broken = tests_dir / "test_broken.py"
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
        cwd=fixture,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert failed.returncode != 0
    recorded = subprocess.run(
        [sys.executable, "scripts/record_failures.py", "record", "--stage", "coverage"],
        cwd=fixture,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert recorded.returncode == 0
    record_path = fixture / ".quickscale" / "last-failures.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert [entry["repro"] for entry in record["records"][0]["entries"]] == [
        "make ci ONLY=coverage"
    ]
    # Age the record: a record written in the retry's start second is
    # conservatively kept (the documented limit), so this exercises the clear.
    for saved in record["records"]:
        saved["recorded_at"] = "2026-12-07T00:00:00+00:00"
    record_path.write_text(json.dumps(record), encoding="utf-8")

    broken.write_text("def test_fixed():\n    assert True\n", encoding="utf-8")
    real_make = shutil.which("make")
    assert real_make is not None
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    fake_make = fake_bin / "make"
    fake_make.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_make.chmod(0o755)
    fake_python = tmp_path / "real_recorder_python"
    fake_python.write_text(
        "#!/usr/bin/env bash\n"
        "set -u\n"
        'if [ "${1:-}" = "scripts/sync_ci_gate_jobs.py" ] || '
        '[ "${1%*/sync_ci_gate_jobs.py}" != "$1" ]; then echo check-fake; exit 0; fi\n'
        f'if [ "${{1%*/record_failures.py}}" != "$1" ]; then exec "{sys.executable}" "$@"; fi\n'
        "exit 0\n",
        encoding="utf-8",
    )
    fake_python.chmod(0o755)
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in {"MAKEFLAGS", "MFLAGS", "MAKELEVEL", "PYTHON", "TMPDIR"}
    }
    environment["PATH"] = f"{fake_bin}{os.pathsep}{environment['PATH']}"
    environment.update({"PYTHON": str(fake_python), "TMPDIR": str(tmp_path)})
    result = subprocess.run(
        [real_make, "retry"],
        cwd=fixture,
        capture_output=True,
        text=True,
        timeout=180,
        env=environment,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert not record_path.exists()


def test_retry_keeps_saved_records_when_selector_storage_fails(
    tmp_path: Path,
) -> None:
    """Bookkeeping failure must not reconcile away still-red saved records."""
    fixture, record_dir = _persisted_retry_fixture(
        tmp_path,
        [
            _persisted_record("coverage", "2026-12-07T00:00:00+00:00", [_persisted_entry("false")]),
            _persisted_record(
                "integration",
                "2026-12-07T00:01:00+00:00",
                [_persisted_entry("false", root="quickscale_modules/blog")],
            ),
        ],
    )
    result = _run_persisted_retry(tmp_path, fixture, tmpdir=tmp_path / "missing-tmpdir")
    assert result.returncode != 0
    records = json.loads((record_dir / "last-failures.json").read_text(encoding="utf-8"))["records"]
    assert [record["stage"] for record in records] == ["coverage", "integration"]


def test_retry_keeps_saved_records_when_selector_readback_fails(
    tmp_path: Path,
) -> None:
    """Record-writing fallback children must not replace the saved records on a readback failure."""
    recorder = shlex.quote(sys.executable)
    fixture, record_dir = _persisted_retry_fixture(
        tmp_path,
        [
            {
                "stage": "coverage",
                "recorded_at": "2026-12-07T00:00:00+00:00",
                "entries": [],
                "fallback_repro": (
                    f"{recorder} scripts/record_failures.py record --stage coverage; false"
                ),
            },
            {
                "stage": "integration",
                "recorded_at": "2026-12-07T00:01:00+00:00",
                "entries": [],
                "fallback_repro": (
                    f"{recorder} scripts/record_failures.py record --stage integration; false"
                ),
            },
        ],
    )
    record_path = record_dir / "last-failures.json"
    saved = record_path.read_text(encoding="utf-8")
    fake_bin = tmp_path / "readback-failure-bin"
    fake_bin.mkdir()
    fake_sort = fake_bin / "sort"
    fake_sort.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    fake_sort.chmod(0o755)

    result = _run_persisted_retry(tmp_path, fixture, path_prefix=fake_bin)

    assert result.returncode != 0
    assert "could not read back its failed-selector bookkeeping" in result.stderr
    assert "leaving the saved failures untouched" in result.stderr
    # Both fallback children re-recorded during the replay; the failed readback
    # must restore the pre-retry bytes instead of keeping those newer records.
    assert result.stdout.count("No fresh pytest failure cache") == 2
    assert record_path.read_text(encoding="utf-8") == saved
    records = json.loads(saved)["records"]
    assert [record["stage"] for record in records] == ["coverage", "integration"]


def test_retry_keeps_the_snapshot_when_the_restore_fails(tmp_path: Path) -> None:
    """A failed restore must keep and name the pre-retry snapshot."""
    recorder = shlex.quote(sys.executable)
    fixture, record_dir = _persisted_retry_fixture(
        tmp_path,
        [
            {
                "stage": "coverage",
                "recorded_at": "2026-12-07T00:00:00+00:00",
                "entries": [],
                "fallback_repro": (
                    f"{recorder} scripts/record_failures.py record --stage coverage; false"
                ),
            },
            {
                "stage": "integration",
                "recorded_at": "2026-12-07T00:01:00+00:00",
                "entries": [],
                "fallback_repro": (
                    f"{recorder} scripts/record_failures.py record --stage integration; false"
                ),
            },
        ],
    )
    record_path = record_dir / "last-failures.json"
    saved = record_path.read_text(encoding="utf-8")
    fake_bin = tmp_path / "restore-failure-bin"
    fake_bin.mkdir()
    fake_sort = fake_bin / "sort"
    fake_sort.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    fake_sort.chmod(0o755)
    real_cp = shutil.which("cp")
    assert real_cp is not None
    fake_cp = fake_bin / "cp"
    fake_cp.write_text(
        "#!/bin/sh\n"
        'count_file="${FAKE_CP_COUNT}"\n'
        'count=$(cat "$count_file" 2>/dev/null || echo 0)\n'
        "count=$((count + 1))\n"
        'printf \'%s\\n\' "$count" > "$count_file"\n'
        'if [ "$count" -ge 2 ]; then exit 1; fi\n'
        f'exec "{real_cp}" "$@"\n',
        encoding="utf-8",
    )
    fake_cp.chmod(0o755)

    result = _run_persisted_retry(
        tmp_path,
        fixture,
        path_prefix=fake_bin,
        extra_env={"FAKE_CP_COUNT": str(tmp_path / "cp-count")},
    )

    assert result.returncode != 0
    assert "could not restore the saved failures" in result.stderr
    assert "the pre-retry snapshot is kept at" in result.stderr
    snapshots = list(tmp_path.glob("quickscale-retry-record.*"))
    assert len(snapshots) == 1
    assert snapshots[0].read_text(encoding="utf-8") == saved
    assert snapshots[0].as_posix() in result.stderr
    # The fallback children replaced the live records; the snapshot is the
    # recoverable copy the diagnostic names.
    assert record_path.read_text(encoding="utf-8") != saved


def test_serial_failure_records_its_section(tmp_path: Path) -> None:
    """A serial coverage-only failure still names the failed section."""
    result = _run_make(
        tmp_path,
        "test-unit",
        "PYTEST_XDIST_WORKERS=0",
        FAKE_UNIT_FAIL="core",
    )
    assert result.returncode != 0
    assert (tmp_path / "recorded-sections.log").read_text(encoding="utf-8").splitlines() == ["core"]


def _mixed_retry_fixture(tmp_path: Path) -> Path:
    """Build a real-pytest checkout with core/UI coverage failures and a CLI assertion failure."""
    fixture = tmp_path / "repo"
    fixture.mkdir()
    shutil.copy2(REPO_ROOT / "Makefile", fixture / "Makefile")
    shutil.copy2(REPO_ROOT / ".coveragerc", fixture / ".coveragerc")
    shutil.copytree(REPO_ROOT / "scripts", fixture / "scripts")
    for package in ("quickscale_core", "quickscale_cli", "quickscale_ui"):
        (fixture / package / "tests").mkdir(parents=True)
        (fixture / package / "src" / package).mkdir(parents=True)
        shutil.copy2(REPO_ROOT / package / "pyproject.toml", fixture / package / "pyproject.toml")
        (fixture / package / "src" / package / "uncovered.py").write_text(
            "def uncovered():\n    return 1\n", encoding="utf-8"
        )
    (fixture / "quickscale_ui" / "tests" / "settings.py").write_text(
        'SECRET_KEY = "x"\nINSTALLED_APPS = []\nDATABASES = {}\nUSE_TZ = True\n',
        encoding="utf-8",
    )
    (fixture / "quickscale_core" / "tests" / "test_control.py").write_text(
        "def test_core_ok():\n    assert True\n", encoding="utf-8"
    )
    (fixture / "quickscale_cli" / "tests" / "test_control.py").write_text(
        "def test_cli_target():\n    assert False\n\n\ndef test_cli_other():\n    assert True\n",
        encoding="utf-8",
    )
    (fixture / "quickscale_ui" / "tests" / "test_control.py").write_text(
        "def test_ui_ok():\n    assert True\n", encoding="utf-8"
    )
    (fixture / ".quickscale").mkdir()
    (fixture / ".quickscale" / "last-failures.json").write_text(
        json.dumps(
            {
                "stage": "unit",
                "recorded_at": "2026-12-07T00:00:00+00:00",
                "entries": [],
                "fallback_repro": "make test-unit",
            }
        ),
        encoding="utf-8",
    )
    return fixture


def _mixed_retry_environment(tmp_path: Path) -> dict[str, str]:
    environment = {
        key: value
        for key, value in os.environ.items()
        if key
        not in {
            "MAKEFLAGS",
            "MFLAGS",
            "MAKELEVEL",
            "MODULE",
            "SECTIONS",
            "SECTION",
            "PYTHON",
            "PYTEST_XDIST_WORKERS",
            "PYTEST_ADDOPTS",
            "PYTHONPATH",
            "UNIT_COVERAGE_REPORT_ONLY",
            "COVERAGE_FILE",
            "_QS_RETRY",
        }
    }
    environment.update(
        {"PYTHON": sys.executable, "PYTEST_XDIST_WORKERS": "8", "TMPDIR": str(tmp_path)}
    )
    return environment


def _run_mixed_retry(
    tmp_path: Path, fixture: Path, *make_args: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["make", *make_args],
        cwd=fixture,
        capture_output=True,
        text=True,
        timeout=240,
        env=_mixed_retry_environment(tmp_path),
    )


def test_repeated_fallback_retries_keep_the_stage_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The outer reconciliation keeps a still-red fallback across repeated retries."""
    sentinel = tmp_path / "outside-coverage"
    sentinel.write_bytes(b"sentinel")
    monkeypatch.setenv("COVERAGE_FILE", str(sentinel))
    fixture = _mixed_retry_fixture(tmp_path)

    initial = _run_mixed_retry(tmp_path, fixture, "retry-show")
    assert initial.returncode == 0
    assert "Nearest re-run: make test-unit" in initial.stdout

    first = _run_mixed_retry(tmp_path, fixture, "retry")
    assert first.returncode != 0

    after_first = _run_mixed_retry(tmp_path, fixture, "retry-show")
    assert after_first.returncode == 0
    assert "Nearest re-run: make test-unit" in after_first.stdout
    assert "SECTIONS=" not in after_first.stdout

    second = _run_mixed_retry(tmp_path, fixture, "retry")
    assert second.returncode != 0
    assert "▶ make test-unit" in second.stdout

    after_second = _run_mixed_retry(tmp_path, fixture, "retry-show")
    assert after_second.returncode == 0
    assert "Nearest re-run: make test-unit" in after_second.stdout
    assert "SECTIONS=" not in after_second.stdout
    assert sentinel.read_bytes() == b"sentinel"


def test_failed_section_is_passed_to_the_recorder(tmp_path: Path) -> None:
    """A coverage-only section failure must reach the recorder with its name."""
    result = _run_make(
        tmp_path,
        "test-unit",
        "PYTEST_XDIST_WORKERS=10",
        FAKE_UNIT_FAIL="core",
    )
    assert result.returncode != 0
    calls = (tmp_path / "calls.log").read_text(encoding="utf-8")
    assert "record|" in calls
    assert "--failed-sections-file" in calls


def test_retry_retains_every_stage_that_still_fails(tmp_path: Path) -> None:
    """A second retry must keep every stage whose replay still failed."""
    result = _run_make(
        tmp_path,
        "retry",
        FAKE_RETRY_COMMANDS=(
            "unit:entry:0\tmake test-unit SECTIONS=core\nunit:entry:1\tmake test-unit SECTIONS=cli"
        ),
        FAKE_UNIT_FAIL="core cli",
    )
    assert result.returncode != 0
    assert "▶ make test-unit SECTIONS=core" in result.stdout
    assert "▶ make test-unit SECTIONS=cli" in result.stdout
    calls = (tmp_path / "calls.log").read_text(encoding="utf-8")
    retain_calls = [line for line in calls.splitlines() if " retain " in line]
    assert len(retain_calls) == 1
    assert "--keep unit:entry:0,unit:entry:1," in retain_calls[0]


def test_wiring_fixture_ignores_inherited_section_selectors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A scoped outer invocation must not narrow the fixture's unscoped run."""
    monkeypatch.setenv("SECTIONS", "core")
    monkeypatch.setenv("SECTION", "core")
    result = _run_make(tmp_path, "test-unit", "PYTEST_XDIST_WORKERS=10")
    assert result.returncode == 0, result.stdout + result.stderr
    outputs = [line for line in result.stdout.splitlines() if line.startswith("output of")]
    assert outputs == ["output of core", "output of cli", "output of ui"]


def test_make_sigterm_stops_the_section_workers(tmp_path: Path) -> None:
    """Cancelling the make process group stops all workers and keeps their logs."""
    fixture = _unit_fixture(tmp_path)
    process = subprocess.Popen(
        ["make", "test-unit", "PYTEST_XDIST_WORKERS=10"],
        cwd=fixture,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=_unit_environment(tmp_path, FAKE_UNIT_SLEEP="30"),
        # Ctrl-C and CI cancellation signal the foreground/job process group.
        start_new_session=True,
    )
    events = tmp_path / "events.log"
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if events.exists() and events.read_text(encoding="utf-8").count("start ") == 3:
            break
        time.sleep(0.05)
    worker_pids = [int(line.split()[2]) for line in events.read_text(encoding="utf-8").splitlines()]
    os.killpg(process.pid, signal.SIGTERM)
    _, stderr = process.communicate(timeout=30)
    deadline = time.monotonic() + 10
    alive = worker_pids
    while alive and time.monotonic() < deadline:
        alive = [pid for pid in worker_pids if Path(f"/proc/{pid}").exists()]
        time.sleep(0.05)
    assert not alive, f"section workers survived make's signal: {alive}"
    assert process.returncode != 0
    (logs,) = tmp_path.glob("quickscale-unit-sections.*")
    assert str(logs) in stderr
    for section in ("core", "cli", "ui"):
        assert f"started test in {section}" in stderr
        assert f"started test in {section}" in (logs / f"log_{section}").read_text()
    assert not list(tmp_path.glob("quickscale-unit-failed.*"))


# --- Validation tier targets ------------------------------------------------


def test_check_change_without_t_runs_only_check_fast() -> None:
    recipe = _recipe("check-change")
    assert "make check-fast QUIET=1" in recipe
    # The focused pytest line stays behind an empty-T guard: nothing else runs.
    assert "[ -n '' ]" in recipe


def test_check_change_quoted_node_id_stays_one_literal_argument() -> None:
    node = 'tests/test_example.py::test_case["two words"]'
    recipe = _recipe("check-change", f"T={node}")
    assert f"[ -n '{node}' ]" in recipe
    assert f"--no-cov '{node}'" in recipe


def test_check_change_with_t_runs_one_focused_pytest_node() -> None:
    recipe = _recipe("check-change", "T=scripts/test_example.py::test_node")
    assert "make check-fast QUIET=1" in recipe
    assert (
        "-m pytest --tb=short "
        "-m \"not e2e\" -o addopts= --no-cov 'scripts/test_example.py::test_node'"
    ) in recipe


def test_check_change_focused_leg_executes_through_default_python_launcher() -> None:
    """The default Poetry launcher must pass the pytest argv without re-parsing it."""
    result = subprocess.run(
        [
            "make",
            "check-change",
            "MAKE=true",
            "T=scripts/test_check_fast.py::test_adaptive_tiers_match_validation_policy",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        env=_environment(
            extra={
                "PYTHON": "poetry run python",
                "PYTEST_ADDOPTS": "-p no:cacheprovider",
            }
        ),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout


def test_check_change_make_syntax_in_t_is_literal_data() -> None:
    # The marker appears only inside the two literal recipe occurrences
    # (guard and pytest argument); an execution during Make's export
    # expansion would print it a third time.
    literal = "$(info QS_MARKER_SHOULD_NOT_PRINT)scripts/test_x.py"
    recipe = _recipe("check-change", f"T={literal}")
    # Guard, flag check, and pytest argument carry it literally; an export
    # expansion would print the marker a fourth time.
    assert recipe.count(literal) == 3
    assert recipe.count("QS_MARKER_SHOULD_NOT_PRINT") == 3


def test_check_change_rejects_a_flag_shaped_t() -> None:
    recipe = _recipe("check-change", "T=--version")
    assert "must not be a flag" in recipe


def test_check_task_recipe_reaches_the_task_planner_with_explicit_values() -> None:
    recipe = _recipe("check-task", "SECTIONS=cli", "MODULE=blog")
    assert "scripts/check_fast.py" in recipe
    assert "--task" in recipe
    assert "--sections 'cli'" in recipe
    assert "--module 'blog'" in recipe


def test_check_release_recipe_dispatches_the_driver_release_mode() -> None:
    assert "scripts/ci_github.sh --release" in _recipe("check-release")


@pytest.mark.parametrize("target", ["check-change", "check-task", "check-release"])
def test_no_validation_tier_target_invokes_a_publish_step(target: str) -> None:
    """Seal freshness and the pre-tag check stay publish steps, never tier lanes."""
    recipe = _recipe(target)
    assert "release-tag-check" not in recipe
    assert "release-check-module-seals" not in recipe
