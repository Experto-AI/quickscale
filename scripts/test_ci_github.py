"""
Pin `make ci-github` to the hosted workflow it mirrors.

Every job in .github/workflows/verify.yml, and every command its jobs run,
must be covered locally by a named scripts/ci_github.sh lane.  A new hosted
job or step without a local counterpart fails here instead of surfacing first
as a red hosted run.  The driver tests below run the real script, and the real
Makefile for `make ci-github`, `make retry` and `make retry-show`, against
fake nested tools.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "verify.yml"
REGISTRY = ROOT / "scripts" / "gate_registry.json"
DRIVER = ROOT / "scripts" / "ci_github.sh"

LANE = "lane"
COMMANDS = "commands"
STATIC = (LANE, "static")
DATABASE = (LANE, "database")

# Hand-written verify.yml jobs.  The generated gate jobs are derived from the
# registry below.  A job marked COMMANDS is covered command by command.
JOB_COVERAGE: dict[str, tuple[str, str]] = {
    "bypassrls": (LANE, "bypassrls"),
    "lint-frontend": (COMMANDS, "see COMMAND_COVERAGE"),
    "backups-validation": (COMMANDS, "see COMMAND_COVERAGE"),
    "module-manifest-contract": (COMMANDS, "see COMMAND_COVERAGE"),
    "test": (COMMANDS, "see COMMAND_COVERAGE"),
    "isolation-conformance": (COMMANDS, "see COMMAND_COVERAGE"),
    "lint-cli": (COMMANDS, "see COMMAND_COVERAGE"),
    "build": (COMMANDS, "see COMMAND_COVERAGE"),
    "candidate-smoke": (COMMANDS, "see COMMAND_COVERAGE"),
    "e2e-tests": (COMMANDS, "see COMMAND_COVERAGE"),
    "docker-build-test": (COMMANDS, "see COMMAND_COVERAGE"),
}

# Every command a hand-written job runs (setup steps excluded), whitespace
# normalized, mapped to the lane that runs it.  The static lane runs unscoped
# `make lint`/`make typecheck`, a superset of every scoped hosted call.  The
# generated gate jobs' `make check-*` commands are derived from the registry.
COMMAND_COVERAGE: dict[str, tuple[str, str]] = {
    # test
    "make check-gate-parity": (LANE, "gate-parity"),
    "make check-workspace-environments": (LANE, "stale-venvs"),
    "make frontend-proof": (LANE, "frontend-proof"),
    "make release-check-module-seals": (LANE, "module-seals"),
    "make ui-snapshots": (LANE, "ui-snapshots"),
    "make lint": STATIC,
    "make typecheck": STATIC,
    "make test-unit": (LANE, "unit"),
    "./scripts/test_integration.sh": DATABASE,
    "make test-cov REQUIRE_BACKUPS_COVERAGE=1": DATABASE,
    # lint-frontend
    "make lint-frontend": STATIC,
    # backups-validation: the standalone suite, its own lane as its own job
    (
        'PYTHONPATH="quickscale_modules/backups:quickscale_modules/backups/src" '
        "poetry run pytest quickscale_modules/backups/tests -q --no-cov "
        "-p pytest_django --ds=tests.settings"
    ): (LANE, "backups"),
    # module-manifest-contract
    "poetry run pytest quickscale_cli/tests/test_module_manifest_contract.py -q": (
        LANE,
        "manifest-contract",
    ),
    # isolation-conformance
    "make isolation-conformance": (LANE, "isolation"),
    # lint-cli
    "make lint -- --cli --devtools": STATIC,
    "make typecheck -- --cli --devtools": STATIC,
    # build, candidate-smoke
    'scripts/ci_build_candidate.sh --root "$GITHUB_WORKSPACE" --python python3': (
        LANE,
        "build-smoke",
    ),
    "make smoke-install": (LANE, "build-smoke"),
    # e2e-tests
    "./scripts/test_e2e.sh": (LANE, "e2e"),
    # docker-build-test
    'scripts/ci_docker_build_test.sh --root "$GITHUB_WORKSPACE" --python python3': (
        LANE,
        "docker-build",
    ),
}
# Runner setup: dependency installs, service provisioning, caches, uploads.
SETUP_PREFIXES = (
    'echo "STORE_PATH=',
    "poetry install",
    "poetry run playwright install",
    "scripts/provision_ci_postgres.sh hosted-setup",
    "COVERAGE_FILES=",
    "python3 -m pip install",
    "python -m pip install",
    "for i in {1..3}; do python3 -m pip install --user poetry==",
)


def _workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _normalize(command: str) -> str:
    return " ".join(re.sub(r"\\\n", " ", command).split())


def _effective_env(document: dict, job: dict, step: dict) -> dict[str, str]:
    """Environment a step runs with: workflow, job and step env merged."""
    env: dict[str, str] = {}
    for layer in (document.get("env"), job.get("env"), step.get("env")):
        for key, value in (layer or {}).items():
            env[str(key)] = str(value)
    return env


def _driver_lanes() -> list[str]:
    result = subprocess.run(
        [str(DRIVER), "--list"], capture_output=True, text=True, check=True, cwd=ROOT
    )
    return result.stdout.split()


def _driver_release_lanes() -> list[str]:
    result = subprocess.run(
        [str(DRIVER), "--release-list"], capture_output=True, text=True, check=True, cwd=ROOT
    )
    return result.stdout.split()


def _gates() -> list[dict]:
    return json.loads(REGISTRY.read_text(encoding="utf-8"))["gates"]


def _gate_coverage(bindings: dict) -> tuple[str, str] | None:
    stage = bindings.get("local_ci_stage")
    if stage is not None and 3 <= stage <= 7:
        return STATIC
    if bindings["make_target"] == "check-commit-testimony":
        return (LANE, "testimony")
    return None


def _registry_gate_jobs() -> dict[str, tuple[str, str]]:
    """Map each generated gate job to the local run that covers it."""
    coverage: dict[str, tuple[str, str]] = {}
    for gate in _gates():
        bindings = gate["bindings"]
        job = bindings.get("ci_job")
        covered = _gate_coverage(bindings)
        if job and covered:
            coverage[job] = covered
    return coverage


def _registry_gate_commands() -> dict[str, tuple[str, str]]:
    """Map each generated gate job's `make <target>` to its local run."""
    coverage: dict[str, tuple[str, str]] = {}
    for gate in _gates():
        bindings = gate["bindings"]
        covered = _gate_coverage(bindings)
        if bindings.get("ci_job") and covered:
            coverage[f"make {bindings['make_target']}"] = covered
    return coverage


def _coverage() -> dict[str, tuple[str, str]]:
    return {**_registry_gate_jobs(), **JOB_COVERAGE}


def _command_coverage() -> dict[str, tuple[str, str]]:
    return {**_registry_gate_commands(), **COMMAND_COVERAGE}


def _hosted_commands() -> set[str]:
    commands = {
        _normalize(step["run"])
        for job in _workflow()["jobs"].values()
        for step in job.get("steps", [])
        if "run" in step
    }
    return {command for command in commands if not command.startswith(SETUP_PREFIXES)}


def test_every_hosted_job_is_covered_locally() -> None:
    jobs = set(_workflow()["jobs"])
    coverage = _coverage()
    assert sorted(jobs - set(coverage)) == [], "hosted jobs with no local counterpart"
    assert sorted(set(coverage) - jobs) == [], "mapped jobs that verify.yml no longer has"


def test_every_hosted_command_is_covered_locally() -> None:
    commands = _hosted_commands()
    coverage = _command_coverage()
    assert sorted(commands - set(coverage)) == [], "hosted commands with no local counterpart"
    assert sorted(set(coverage) - commands) == [], "mapped commands verify.yml no longer runs"


def test_hosted_harness_suites_run_once_through_check_gate_suites() -> None:
    """
    The scripts harness suites expand through the needs dependency only.

    ``check-gate-suites`` collects every scripts suite once and the ``test``
    job already needs it, so no hosted step may re-run a focused harness
    target for a suite that aggregate already collects. The focused Make
    targets remain for standalone use.
    """
    needs = _workflow()["jobs"]["test"].get("needs") or []
    if isinstance(needs, str):
        needs = [needs]
    assert "check-gate-suites" in needs
    hosted_commands = _hosted_commands()
    for target in ("make test-integration-worker-pool", "make test-ci-local-parallel"):
        assert target not in hosted_commands, target
    aggregate_owners = [
        job_name
        for job_name, job in _workflow()["jobs"].items()
        for step in job.get("steps", [])
        if _normalize(step.get("run", "")) == "make check-gate-suites"
    ]
    assert aggregate_owners == ["check-gate-suites"]


def test_every_named_lane_exists_and_every_lane_is_used() -> None:
    lanes = _driver_lanes()
    named = {
        target
        for kind, target in [*_coverage().values(), *_command_coverage().values()]
        if kind == LANE
    }
    assert sorted(named - set(lanes)) == [], "mapped lanes scripts/ci_github.sh lacks"
    assert sorted(set(lanes) - named) == [], "ci_github.sh lanes no hosted job needs"


def test_every_mapping_names_a_lane() -> None:
    for job, (kind, target) in _coverage().items():
        assert kind in {LANE, COMMANDS}, job
        assert target, job
    for command, (kind, target) in _command_coverage().items():
        assert kind == LANE, command
        assert target, command


def test_unknown_step_is_refused() -> None:
    result = subprocess.run(
        [str(DRIVER), "--step", "nope"], capture_output=True, text=True, cwd=ROOT
    )
    assert result.returncode == 2
    assert "Unknown step: nope" in result.stderr


def test_hosted_steps_share_the_extracted_scripts() -> None:
    """The workflow and the driver run one copy of each extracted block."""
    workflow = WORKFLOW.read_text(encoding="utf-8")
    driver = DRIVER.read_text(encoding="utf-8")
    for script in (
        "scripts/ci_build_candidate.sh",
        "scripts/ci_docker_build_test.sh",
    ):
        assert script in workflow, script
        assert script in driver, script


def test_both_hosted_callers_use_the_shared_verify_workflow() -> None:
    """ci.yml and publish.yml both delegate to the one verify.yml E2E job."""
    for name in ("ci.yml", "publish.yml"):
        caller = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
        uses = [job.get("uses") for job in caller["jobs"].values()]
        assert "./.github/workflows/verify.yml" in uses, name


def test_hosted_e2e_requires_a_working_browser_at_the_shared_chromium_location() -> None:
    """
    The hosted E2E step requires a launchable Chromium at the install location.

    The workflow install step and the E2E run step resolve the same browsers
    path (workflow/job/step env merged; equal values, and no literal tilde
    that Playwright would resolve relative to the workspace), and the run
    step sets the required-browser flag the local release wrapper sets, so a
    launch failure after a successful install fails both hosted callers and
    the local release run instead of skipping the browser tests.
    """
    document = _workflow()
    job = document["jobs"]["e2e-tests"]
    steps = job["steps"]
    install = next(
        step for step in steps if "playwright install --with-deps chromium" in step.get("run", "")
    )
    run_step = next(
        step for step in steps if step.get("run", "").strip() == "./scripts/test_e2e.sh"
    )
    install_env = _effective_env(document, job, install)
    run_env = _effective_env(document, job, run_step)

    browsers_path = run_env.get("PLAYWRIGHT_BROWSERS_PATH")
    assert install_env.get("PLAYWRIGHT_BROWSERS_PATH") == browsers_path
    assert browsers_path is None or not browsers_path.startswith("~")
    assert run_env.get("_QS_REQUIRE_BROWSER") == "1"
    assert "_QS_REQUIRE_BROWSER=1 make test-e2e" in DRIVER.read_text(encoding="utf-8")


FAKE_MAKE = """#!/usr/bin/env bash
# Log each call with the variables the driver sets, emulate the Makefile's
# failure-recording trap, and fail the targets named in FAKE_MAKE_FAIL.
target="$1"
if [ -n "${PYTHON:-}" ] && [[ "${PYTHON}" == *" "* ]]; then
    echo "ERROR: make target $target received a multi-word PYTHON launcher: $PYTHON" >&2
    exit 2
fi
case " ${MAKEFLAGS:-} " in
    *" PYTHON="*)
        echo "ERROR: make target $target received a PYTHON assignment in MAKEFLAGS" >&2
        exit 2
        ;;
esac
printf '%s strict=%s browser=%s retry=%s base=%s\\n' "$*" \\
    "${_QS_REQUIRE_FRONTEND_LINT:-}" "${_QS_REQUIRE_BROWSER:-}" "${_QS_RETRY:-}" \\
    "${TESTIMONY_BASE_REF:-}" >> "$FAKE_MAKE_LOG"
case "${FAKE_INTERRUPT:-}" in
    "$target:exit") exit 130 ;;
    "$target:signal") kill -INT "$PPID"; exit 0 ;;
esac
failing=false
for name in ${FAKE_MAKE_FAIL:-}; do
    [ "$target" = "$name" ] && failing=true
done
if [ "$target" = check-commit-testimony ] && [ -n "${FAKE_BAD_BASE:-}" ] \\
    && [ "${TESTIMONY_BASE_REF:-}" = "$FAKE_BAD_BASE" ]; then
    failing=true
fi
[ "$failing" = true ] || exit 0
case "$target" in
    test-unit|test-e2e)
        # The real targets record their stage unless _QS_RETRY suppresses it.
        if [ -z "${_QS_RETRY:-}" ]; then
            "$FAKE_PYTHON" scripts/record_failures.py record --stage "${target#test-}" \\
                >/dev/null 2>&1
        fi
        ;;
esac
exit 1
"""

# Stands in for scripts/check_ci_locally.sh: the static lane runs
# `--only install,static`, the database lane `--only coverage,integration`.
FAKE_CHECK_CI = """#!/usr/bin/env bash
[ "$1" = --only ] || exit 64
case "$2" in
    install,static) lane=static; reached="${FAKE_STATIC_REACHED-install static}" ;;
    coverage,integration) lane=database; reached="${FAKE_DATABASE_REACHED-coverage integration}" ;;
    *) exit 64 ;;
esac
printf 'check-ci %s strict=%s retry=%s\\n' "$lane" "${_QS_REQUIRE_FRONTEND_LINT:-}" \\
    "${_QS_RETRY:-}" >> "$FAKE_MAKE_LOG"
if [ -n "${_QS_CI_STAGE_TRACE:-}" ]; then
    printf '%s\\n' $reached >> "$_QS_CI_STAGE_TRACE"
fi
record() {
    # check_ci_locally.sh records its database stages unless _QS_RETRY is set.
    local stage
    [ -z "${_QS_RETRY:-}" ] || return 0
    for stage in ${FAKE_DATABASE_RECORDS:-}; do
        "$FAKE_PYTHON" scripts/record_failures.py record --stage "$stage" --fallback-only \\
            >/dev/null 2>&1
    done
}
case "${FAKE_INTERRUPT:-}" in
    "ci-$lane:exit") [ "$lane" = database ] && record; exit 130 ;;
esac
case " ${FAKE_MAKE_FAIL:-} " in
    *" ci-$lane "*) [ "$lane" = database ] && record; exit 1 ;;
esac
exit 0
"""

FAKE_POETRY = """#!/usr/bin/env bash
if [ "$1" = run ] && [ "$2" = python ]; then
    shift 2
    exec "$FAKE_PYTHON" "$@"
fi
if [ "$1" = run ] && [ "$2" = pytest ]; then
    shift 2
    printf 'pytest %s pythonpath=%s\\n' "$*" "${PYTHONPATH:-}" >> "$FAKE_MAKE_LOG"
    case " ${FAKE_MAKE_FAIL:-} " in *" pytest "*) exit 1 ;; esac
    exit 0
fi
[ "$1" = --version ] && echo "Poetry (version 0.0.0)" && exit 0
exit 1
"""

# Provisioning is outside these tests: log the profile, then run the command.
FAKE_PROVISION = """#!/usr/bin/env bash
[ "$1" = run ] && [ "$2" = --profile ] || exit 64
if [ -n "${PYTHON:-}" ] && [[ "${PYTHON}" != */* ]]; then
    echo "ERROR: provisioner requires an executable PYTHON path; got '$PYTHON'" >&2
    exit 2
fi
printf 'provision %s\\n' "$3" >> "$FAKE_MAKE_LOG"
while [ "$#" -gt 0 ] && [ "$1" != -- ]; do shift; done
shift
exec "$@"
"""

# The release tier's version-parity preflight; the real script needs the full
# checkout, which this sandbox omits. It checks the fixture's VERSION against
# quickscale/pyproject.toml so a metadata mismatch exercises the real refusal
# path instead of a test-controlled exit.
FAKE_VERSION_TOOL = """#!/usr/bin/env bash
if [ -n "${PYTHON:-}" ] && [[ "${PYTHON}" != */* ]]; then
    echo "ERROR: PYTHON must name an explicit project interpreter path; refusing bare '$PYTHON'" >&2
    exit 2
fi
printf 'version-tool %s\\n' "$*" >> "$FAKE_MAKE_LOG"
version="$(tr -d '[:space:]' < VERSION)"
pyproject_version="$(awk -F'"' '/^version =/{print $2; exit}' quickscale/pyproject.toml)"
if [ "$version" != "$pyproject_version" ]; then
    echo "VERSION mismatch: VERSION=$version quickscale/pyproject.toml=$pyproject_version" >&2
    exit 2
fi
exit 0
"""

REAL_MAKE = shutil.which("make")
SCOPE_VARIABLES = ("ONLY", "FROM", "SKIP_INSTALL", "K", "ARGS", "SECTIONS", "SECTION", "MODULE")
STRIPPED_ENV = {
    *SCOPE_VARIABLES,
    "MAKEFLAGS",
    "MFLAGS",
    "MAKELEVEL",
    "MAKEOVERRIDES",
    "_QS_RETRY",
    "_QS_CI_GITHUB_LANES",
    "_QS_CI_STAGE_TRACE",
    "_QS_CI_PARALLEL",
    "_QS_COVERAGE_GATE_STATUS",
    "_QS_REQUIRE_FRONTEND_LINT",
    "_QS_REQUIRE_BROWSER",
    "TESTIMONY_BASE_REF",
    "PYTHON",
}


def _git(repo: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }
    result = subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=env
    )
    return result.stdout.strip()


def _driver_sandbox(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """
    Build a throwaway repository: the Makefile, scripts/ and verify.yml.

    The real GNU make runs `make ci-github`, `make retry` and `make retry-show`
    from the copied Makefile; every nested `make` the driver calls resolves to
    a fake on PATH, and the local-CI runner and the provisioner are fakes.
    """
    repo = tmp_path / "repo"
    listed = subprocess.run(
        [
            "git",
            "-C",
            str(ROOT),
            "ls-files",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
            "scripts",
            "Makefile",
            ".github/workflows/verify.yml",
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    for relative in listed:
        source = ROOT / relative
        if source.is_file():
            (repo / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, repo / relative)
    for name, body in (
        ("provision_ci_postgres.sh", FAKE_PROVISION),
        ("check_ci_locally.sh", FAKE_CHECK_CI),
        ("version_tool.sh", FAKE_VERSION_TOOL),
    ):
        fake = repo / "scripts" / name
        fake.write_text(body, encoding="utf-8")
        fake.chmod(0o755)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for index in range(3):
        (repo / "history.txt").write_text(f"{index}\n", encoding="utf-8")
        _git(repo, "add", "history.txt")
        _git(repo, "commit", "-q", "-m", f"commit {index}")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "make").write_text(FAKE_MAKE, encoding="utf-8")
    (bin_dir / "poetry").write_text(FAKE_POETRY, encoding="utf-8")
    for tool in ("make", "poetry"):
        (bin_dir / tool).chmod(0o755)
    env = {key: value for key, value in os.environ.items() if key not in STRIPPED_ENV}
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    env["FAKE_MAKE_LOG"] = str(tmp_path / "make.log")
    env["FAKE_PYTHON"] = sys.executable
    return repo, env


def _run(repo: Path, env: dict[str, str], *command: str, **extra: str):
    return subprocess.run(
        list(command), cwd=repo, env={**env, **extra}, capture_output=True, text=True
    )


def _drive(repo: Path, env: dict[str, str], *args: str, **extra: str):
    return _run(repo, env, str(repo / "scripts" / "ci_github.sh"), *args, **extra)


def _real_make(repo: Path, env: dict[str, str], *args: str, **extra: str):
    assert REAL_MAKE, "GNU make is required"
    if "retry" in args:
        # The recipe keeps records written at or after its whole-second start
        # (they were not replayed); step past the second the record was made.
        time.sleep(1.1)
    return _run(repo, env, REAL_MAKE, "-s", *args, f"PYTHON={sys.executable}", **extra)


def _make_calls(env: dict[str, str], *, reset: bool = False) -> list[str]:
    log = Path(env["FAKE_MAKE_LOG"])
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    if reset:
        log.unlink(missing_ok=True)
    return calls


def _record_path(repo: Path) -> Path:
    return repo / ".quickscale" / "last-failures.json"


def _records(repo: Path) -> list[tuple[str, str]]:
    path = _record_path(repo)
    if not path.exists():
        return []
    records = json.loads(path.read_text(encoding="utf-8"))["records"]
    return [(record["stage"], record["fallback_repro"]) for record in records]


def _seed(repo: Path, env: dict[str, str], stage: str) -> None:
    recorder = str(repo / "scripts" / "record_failures.py")
    seeded = _run(
        repo, env, sys.executable, recorder, "record", "--stage", stage, "--fallback-only"
    )
    assert seeded.returncode == 0, seeded.stderr


def test_a_failing_static_lane_does_not_stop_the_others_and_names_what_it_skipped(
    tmp_path: Path,
) -> None:
    repo, env = _driver_sandbox(tmp_path)

    # The static lane fails at install, recording nothing.
    run = _drive(
        repo,
        env,
        FAKE_MAKE_FAIL="ci-static",
        FAKE_STATIC_REACHED="install",
        _QS_CI_GITHUB_LANES="static database gate-parity e2e",
    )
    assert run.returncode == 1, run.stdout + run.stderr
    calls = _make_calls(env, reset=True)
    # The static lane runs strict and without PostgreSQL; the database lane
    # still runs, under the restricted profile.
    assert calls[:3] == [
        "check-ci static strict=1 retry=",
        "provision restricted",
        "check-ci database strict= retry=",
    ]
    # Hosted steps run with the browser required and recording left to the driver.
    assert "test-e2e strict= browser=1 retry=1 base=" in calls
    assert "check-gate-parity strict= browser= retry=1 base=" in calls
    assert "✗ static" in run.stdout
    assert "not reached after the failure: static" in run.stdout
    assert "✓ database" in run.stdout
    assert _records(repo) == [("ci-static", "scripts/ci_github.sh --step static")]

    # Fixed: `make retry` replays the static lane, strict, and clears it.
    retry = _real_make(repo, env, "retry")
    assert retry.returncode == 0, retry.stdout + retry.stderr
    assert _make_calls(env, reset=True) == ["check-ci static strict=1 retry=1"]
    assert _records(repo) == []
    assert "No recorded failures" in _real_make(repo, env, "retry-show").stdout


def test_a_failing_database_lane_keeps_its_focused_records(tmp_path: Path) -> None:
    repo, env = _driver_sandbox(tmp_path)
    run = _drive(
        repo,
        env,
        FAKE_MAKE_FAIL="ci-database",
        FAKE_DATABASE_RECORDS="coverage",
        _QS_CI_GITHUB_LANES="static database",
    )
    assert run.returncode == 1, run.stdout + run.stderr
    # The focused record stands; no whole-lane record replays it twice.
    assert _records(repo) == [("coverage", "make ci ONLY=coverage")]


def test_each_failing_lane_leaves_one_record_cleared_when_it_passes(tmp_path: Path) -> None:
    repo, env = _driver_sandbox(tmp_path)
    # Records an earlier run left: a coverage one (database lane) and a
    # legacy unit one (unit lane).
    _seed(repo, env, "coverage")
    _seed(repo, env, "unit")
    assert [stage for stage, _ in _records(repo)] == ["coverage", "unit"]
    time.sleep(1.1)  # the run starts in a later second than the seeds

    run = _drive(repo, env, FAKE_MAKE_FAIL="test-unit", _QS_CI_GITHUB_LANES="database unit")
    assert run.returncode == 1, run.stdout + run.stderr
    # The green database lane cleared the coverage record; the red unit lane
    # dropped the earlier unit record and wrote one record of its own.
    assert _records(repo) == [("hosted-unit", "scripts/ci_github.sh --step unit")]
    show = _real_make(repo, env, "retry-show")
    assert "scripts/ci_github.sh --step unit" in show.stdout
    assert "make test-unit" not in show.stdout
    _make_calls(env, reset=True)

    # Still red: the record stays, and the tests ran once, under the
    # restricted profile as on the hosted `test` job.
    retry = _real_make(repo, env, "retry", FAKE_MAKE_FAIL="test-unit")
    assert retry.returncode != 0
    assert [c.split()[0] for c in _make_calls(env, reset=True)] == ["provision", "test-unit"]
    assert _records(repo) == [("hosted-unit", "scripts/ci_github.sh --step unit")]

    # Green: the record clears.
    retry = _real_make(repo, env, "retry")
    assert retry.returncode == 0, retry.stdout + retry.stderr
    assert _records(repo) == []
    assert "No recorded failures" in _real_make(repo, env, "retry-show").stdout


@pytest.mark.parametrize(
    ("lane", "interrupt"),
    (
        # The step's command exits 130 (its own process was interrupted).
        ("gate-parity", "check-gate-parity:exit"),
        # The driver itself receives SIGINT while the step runs.
        ("gate-parity", "check-gate-parity:signal"),
        # A database lane interrupted after writing a fresh coverage record.
        ("database", "ci-database:exit"),
    ),
)
def test_an_interrupted_lane_restores_the_saved_records(
    tmp_path: Path, lane: str, interrupt: str
) -> None:
    repo, env = _driver_sandbox(tmp_path)
    failed = _drive(
        repo,
        env,
        FAKE_MAKE_FAIL="check-gate-parity ci-database",
        _QS_CI_GITHUB_LANES="database gate-parity",
    )
    assert failed.returncode == 1, failed.stdout + failed.stderr
    saved = _record_path(repo).read_text(encoding="utf-8")
    assert [stage for stage, _ in _records(repo)] == ["ci-database", "hosted-gate-parity"]

    interrupted = _drive(
        repo,
        env,
        FAKE_INTERRUPT=interrupt,
        FAKE_DATABASE_RECORDS="coverage",
        _QS_CI_GITHUB_LANES=lane,
    )
    assert interrupted.returncode == 130, interrupted.stdout + interrupted.stderr
    assert _record_path(repo).read_text(encoding="utf-8") == saved


def test_retry_keeps_the_testimony_range_from_a_fresh_shell(tmp_path: Path) -> None:
    repo, env = _driver_sandbox(tmp_path)
    root_commit = _git(repo, "rev-list", "--max-parents=0", "HEAD")

    # Red only over the explicit range; the default HEAD^ range would pass.
    run = _drive(
        repo,
        env,
        TESTIMONY_BASE_REF=root_commit,
        FAKE_BAD_BASE=root_commit,
        _QS_CI_GITHUB_LANES="testimony",
    )
    assert run.returncode == 1, run.stdout + run.stderr
    assert _records(repo) == [
        (
            "hosted-testimony",
            f"TESTIMONY_BASE_REF={root_commit} scripts/ci_github.sh --step testimony",
        )
    ]
    _make_calls(env, reset=True)

    # `make retry` from a fresh shell (no TESTIMONY_BASE_REF) checks the same range.
    retry = _real_make(repo, env, "retry", FAKE_BAD_BASE=root_commit)
    assert retry.returncode != 0
    assert _make_calls(env) == [
        f"check-commit-testimony strict= browser= retry=1 base={root_commit}"
    ]


def test_the_backups_lane_runs_the_hosted_command(tmp_path: Path) -> None:
    repo, env = _driver_sandbox(tmp_path)
    run = _drive(repo, env, _QS_CI_GITHUB_LANES="backups")
    assert run.returncode == 0, run.stdout + run.stderr
    assert _make_calls(env) == [
        "provision restricted",
        "pytest quickscale_modules/backups/tests -q --no-cov -p pytest_django "
        "--ds=tests.settings "
        "pythonpath=quickscale_modules/backups:quickscale_modules/backups/src",
    ]
    assert "PARTIAL run (lanes: backups): not a full pass." in run.stdout


@pytest.mark.parametrize(
    ("make_args", "make_env"),
    (
        (("ONLY=install",), {}),
        (("FROM=coverage",), {}),
        (("SKIP_INSTALL=1",), {}),
        (("K=foo",), {}),
        (("ARGS=--collect-only",), {}),
        (("SECTIONS=core",), {}),
        (("MODULE=auth",), {}),
        ((), {"K": "foo"}),
        ((), {"ONLY": "install"}),
        (("--", "--core"), {}),
    ),
)
def test_make_ci_github_refuses_scoping(
    tmp_path: Path, make_args: tuple[str, ...], make_env: dict[str, str]
) -> None:
    """The real target refuses scoping before any lane, from either source."""
    repo, env = _driver_sandbox(tmp_path)
    run = _real_make(repo, env, "ci-github", *make_args, **make_env)
    assert run.returncode == 2, run.stdout + run.stderr
    assert "always a full run" in run.stderr
    assert _make_calls(env) == []
    assert not _record_path(repo).exists()


def test_make_ci_github_never_expands_a_scoping_value(tmp_path: Path) -> None:
    repo, env = _driver_sandbox(tmp_path)
    marker = tmp_path / "expanded"
    run = _real_make(repo, env, "ci-github", f"K=$(shell touch {marker})")
    assert run.returncode == 2, run.stdout + run.stderr
    assert "refuses K." in run.stderr
    assert not marker.exists()


@pytest.mark.parametrize(
    "extra",
    (
        {"ONLY": "install"},
        {"MAKEFLAGS": " -- ONLY=install"},
        {"MAKEFLAGS": "s -- K=foo CI_PARALLEL=0"},
    ),
)
@pytest.mark.parametrize("args", ((), ("--step", "static"), ("--release",)))
def test_driver_refuses_scoping_variables(
    tmp_path: Path, extra: dict[str, str], args: tuple[str, ...]
) -> None:
    repo, env = _driver_sandbox(tmp_path)
    run = _drive(repo, env, *args, **extra)
    assert run.returncode == 2, run.stdout + run.stderr
    assert "always a full run" in run.stderr
    assert _make_calls(env) == []
    assert not (repo / ".quickscale").exists()


def test_driver_ignores_tuning_assignments_in_makeflags(tmp_path: Path) -> None:
    repo, env = _driver_sandbox(tmp_path)
    run = _drive(
        repo, env, MAKEFLAGS=" -- CI_PARALLEL=0 PYTEST_ARGS=x", _QS_CI_GITHUB_LANES="gate-parity"
    )
    assert run.returncode == 0, run.stdout + run.stderr


@pytest.mark.parametrize(
    ("lanes", "message"),
    (
        ("static nope", "Unknown lane in _QS_CI_GITHUB_LANES: nope"),
        ("unit " * 16, "Lane named twice in _QS_CI_GITHUB_LANES: unit"),
    ),
)
def test_lane_selection_is_validated(tmp_path: Path, lanes: str, message: str) -> None:
    repo, env = _driver_sandbox(tmp_path)
    run = _drive(repo, env, _QS_CI_GITHUB_LANES=lanes)
    assert run.returncode == 2, run.stdout + run.stderr
    assert message in run.stderr
    assert _make_calls(env) == []


def test_release_lanes_are_the_ci_github_lanes_without_the_seal_lane() -> None:
    """
    `make check-release` adds no lane ci-github lacks and drops only the seal lane.

    Every release-tier closeout lane is already covered by this set: the migration
    topology suite through the database lane's coverage stage, the
    generated-project proof through the e2e lane, and ui-snapshots as its
    own lane.  The seal lane is the one exclusion, because seal freshness is
    a publish step and a validation verdict must not flip on a tag.
    """
    assert _driver_release_lanes() == [lane for lane in _driver_lanes() if lane != "module-seals"]


def test_release_mode_refuses_lane_narrowing_before_dispatch(tmp_path: Path) -> None:
    # The test-only lane selector must never narrow (or re-include the seal
    # lane in) a release run: refusal happens before any lane executes.
    repo, env = _driver_sandbox(tmp_path)
    run = _drive(repo, env, "--release", _QS_CI_GITHUB_LANES="module-seals")
    assert run.returncode == 2, run.stdout + run.stderr
    assert "refuses _QS_CI_GITHUB_LANES lane narrowing" in run.stderr
    assert _make_calls(env) == []


def _release_dispatch_sandbox(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    repo, env = _driver_sandbox(tmp_path)
    for name in ("ci_build_candidate.sh", "ci_docker_build_test.sh"):
        script = repo / "scripts" / name
        script.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        script.chmod(0o755)
    # Seed a working smoke venv (config + lib link) so the driver reuses it
    # instead of provisioning one with a real package install.
    smoke_venv = repo / ".quickscale" / "ci-github" / "smoke-python"
    venv_bin = smoke_venv / "bin"
    venv_bin.mkdir(parents=True)
    (venv_bin / "python").symlink_to(sys.executable)
    real_venv = Path(sys.executable).parents[1]
    (smoke_venv / "pyvenv.cfg").write_text(
        (real_venv / "pyvenv.cfg").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (smoke_venv / "lib").symlink_to(real_venv / "lib", target_is_directory=True)
    (repo / "VERSION").write_text("0.91.0\n", encoding="utf-8")
    (repo / "quickscale").mkdir()
    (repo / "quickscale" / "pyproject.toml").write_text('version = "0.91.0"\n', encoding="utf-8")
    _git(repo, "tag", "0.91.0")
    return repo, env


def test_make_check_release_dispatches_release_lanes_on_a_tag(tmp_path: Path) -> None:
    """A tagged dispatch runs the release lanes and never a publication step."""
    repo, env = _release_dispatch_sandbox(tmp_path)
    run = _real_make(repo, env, "check-release", PIP_NO_INDEX="1")
    assert run.returncode == 0, run.stdout + run.stderr
    calls = _make_calls(env)
    assert calls[0] == "version-tool check"
    assert not any(
        "release-check-module-seals" in call or "release-tag-check" in call for call in calls
    )
    assert "make check-release summary" in run.stdout
    assert "module-seals" not in run.stdout
    for lane in _driver_release_lanes():
        assert f"✓ {lane}" in run.stdout


@pytest.mark.parametrize("launcher_args", [(), ("PYTHON=poetry run python",)])
def test_make_check_release_accepts_the_standard_python_launcher(
    tmp_path: Path, launcher_args: tuple[str, ...]
) -> None:
    """The implicit and explicitly passed Make launcher both reach the preflight."""
    assert REAL_MAKE, "GNU make is required"
    repo, env = _release_dispatch_sandbox(tmp_path)
    run = _run(repo, env, REAL_MAKE, "-s", "check-release", *launcher_args, PIP_NO_INDEX="1")
    assert run.returncode == 0, run.stdout + run.stderr
    assert _make_calls(env)[0] == "version-tool check"


def test_make_check_release_refuses_version_parity_failure(tmp_path: Path) -> None:
    """A mismatched VERSION and manifest stops before any lane runs."""
    assert REAL_MAKE, "GNU make is required"
    repo, env = _release_dispatch_sandbox(tmp_path)
    (repo / "quickscale" / "pyproject.toml").write_text('version = "0.90.0"\n', encoding="utf-8")
    run = _run(
        repo,
        env,
        REAL_MAKE,
        "-s",
        "check-release",
        "PYTHON=poetry run python",
        PIP_NO_INDEX="1",
    )
    assert run.returncode != 0, run.stdout + run.stderr
    assert "VERSION parity check failed" in run.stderr
    assert "VERSION mismatch" in run.stderr
    assert _make_calls(env) == ["version-tool check"]


def test_driver_refuses_unresolvable_python_launcher(tmp_path: Path) -> None:
    repo, env = _driver_sandbox(tmp_path)
    run = _drive(repo, env, "--release", PYTHON="missing-python --flag")
    assert run.returncode == 2, run.stdout + run.stderr
    assert "PYTHON launcher cannot resolve an interpreter" in run.stderr
    assert _make_calls(env) == []


@pytest.mark.parametrize(
    ("make_args", "make_env"),
    (
        (("ONLY=install",), {}),
        (("SECTIONS=core",), {}),
        (("MODULE=auth",), {}),
        ((), {"K": "foo"}),
        (("--", "--core"), {}),
        ((), {"_QS_CI_GITHUB_LANES": "module-seals"}),
    ),
)
def test_make_check_release_refuses_scoping(
    tmp_path: Path, make_args: tuple[str, ...], make_env: dict[str, str]
) -> None:
    """The real release target refuses scoping before any lane, exit 2."""
    repo, env = _driver_sandbox(tmp_path)
    run = _real_make(repo, env, "check-release", *make_args, **make_env)
    assert run.returncode == 2, run.stdout + run.stderr
    assert "always a full run" in run.stderr
    assert _make_calls(env) == []
    assert not _record_path(repo).exists()


def test_build_smoke_lane_reports_missing_render_prerequisites(tmp_path: Path) -> None:
    repo, env = _driver_sandbox(tmp_path)
    shim = tmp_path / "renderless-python"
    shim.write_text(
        "#!/usr/bin/env bash\n"
        'if [[ "${1:-}" == "-c" && "${2:-}" == *"print(sys.executable)"* ]]; then\n'
        '    printf "%s\\n" "$0"; exit 0\n'
        "fi\n"
        'if [[ "${1:-}" == "-c" && "${2:-}" == *mdit_py_plugins* ]]; then\n'
        '    echo "ModuleNotFoundError: No module named comrak" >&2; exit 1\n'
        "fi\n"
        "exit 0\n",
        encoding="utf-8",
    )
    shim.chmod(0o755)

    run = _drive(repo, env, "--step", "build-smoke", FAKE_PYTHON=str(shim))

    assert run.returncode == 1, run.stdout + run.stderr
    assert "mdit-py-plugins" in run.stderr


def test_hosted_render_preflights_report_missing_prerequisites(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("python", "python3"):
        shim = bin_dir / name
        shim.write_text(
            "#!/usr/bin/env bash\n"
            'case "$*" in\n'
            "  *mdit_py_plugins*)\n"
            '    echo "ModuleNotFoundError: No module named comrak" >&2\n'
            "    exit 1 ;;\n"
            "  *) exit 0 ;;\n"
            "esac\n",
            encoding="utf-8",
        )
        shim.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "GITHUB_WORKSPACE": str(tmp_path),
    }
    steps: list[tuple[str, str]] = []
    for workflow in (WORKFLOW, ROOT / ".github" / "workflows" / "publish.yml"):
        document = yaml.safe_load(workflow.read_text(encoding="utf-8"))
        for job in document["jobs"].values():
            for step in job.get("steps", []):
                run = step.get("run", "")
                if "mdit_py_plugins" in run and "readme_renderer" in run:
                    steps.append((workflow.name, run))
    assert steps

    for workflow_name, run_text in steps:
        result = subprocess.run(
            ["bash", "-c", run_text],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode != 0, (workflow_name, result.stdout, result.stderr)
        assert "mdit-py-plugins" in result.stderr, (workflow_name, result.stderr)
