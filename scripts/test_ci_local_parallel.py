"""Focused behavioural tests for TP1 static-gate parallelism."""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("check_ci_locally.sh")


def _signal_ready_script_command(script: Path = SCRIPT) -> list[str]:
    """
    Return the CI script command with lifecycle signals reset to defaults.

    Detached Make invocations can inherit SIGINT as ignored.  A POSIX shell
    cannot install a trap for a signal ignored when the shell starts, so reset
    the lifecycle dispositions before the signal tests execute the script.
    """
    return [
        "env",
        "--default-signal=HUP",
        "--default-signal=INT",
        "--default-signal=TERM",
        str(script),
    ]


REGISTRY = SCRIPT.with_name("gate_registry.json")

# The static fan-out's fixed workers. The scripts harness suites
# (test_ci_local_parallel, test_ci_coverage_policy,
# test_integration_worker_pool, test_e2e_parallel) are intentionally absent:
# check-gate-suites owns them once, so the fan-out starts no second run.
FIXED_STATIC_WORKER_TARGETS: tuple[str, ...] = (
    "lint",
    "typecheck",
    "lint-frontend",
)


def _registry_local_gate_entries(
    registry: Path = REGISTRY,
) -> list[tuple[int, str]]:
    data = json.loads(registry.read_text(encoding="utf-8"))
    gates = [
        (gate["bindings"]["local_ci_stage"], index, gate["bindings"]["make_target"])
        for index, gate in enumerate(data["gates"])
        if gate["bindings"].get("make_target")
        and gate["bindings"].get("local_ci_stage") is not None
        and 3 <= gate["bindings"]["local_ci_stage"] <= 7
    ]
    return [(stage, target) for stage, _, target in sorted(gates)]


def _registry_local_gate_targets(registry: Path = REGISTRY) -> list[str]:
    return [target for _, target in _registry_local_gate_entries(registry)]


def _registry_local_gate_banners(registry: Path = REGISTRY) -> dict[str, str]:
    """
    Return each local-stage gate's runtime banner, straight from the registry.

    The generated display arms print ``local.description`` verbatim, and a gate
    without local metadata keeps the generic ``Running <target>...`` fallback,
    so deriving the replay markers keeps a new gate from being a hand edit
    here.
    """
    data = json.loads(registry.read_text(encoding="utf-8"))
    banners: dict[str, str] = {}
    for gate in data["gates"]:
        bindings = gate.get("bindings")
        if not isinstance(bindings, dict):
            continue
        target = bindings.get("make_target")
        stage = bindings.get("local_ci_stage")
        if not isinstance(target, str) or not isinstance(stage, int):
            continue
        if not 3 <= stage <= 7:
            continue
        local = gate.get("local")
        if isinstance(local, dict):
            banners[target] = local["description"]
        else:
            banners[target] = f"Running {target}..."
    return banners


# Only a focused selector may pass a section list; every full context leaves
# package selection to the generated roster include.
EXPECTED_CI_COMMANDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        ".github/workflows/verify.yml",
        (
            "make lint -- --cli --devtools",
            "make typecheck -- --cli --devtools",
        ),
    ),
)

FULL_STATIC_COMMANDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (".github/workflows/verify.yml", ("make lint", "make typecheck")),
    (
        "scripts/check_ci_locally.sh",
        ("make lint", "make typecheck", "make lint", "make typecheck"),
    ),
    ("scripts/lint.sh", ("make lint-fix", "make typecheck")),
)

FRONTEND_WORKFLOWS = (".github/workflows/verify.yml",)

MAINTAINED_NODE_SETUP_USE = (
    "uses: actions/setup-node@8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce # v7.2.0"
)
MAINTAINED_NODE_VERSION = "24.22.1"
MAINTAINED_PNPM_SETUP_USE = (
    "uses: pnpm/action-setup@73e46992e05b19abd31f2f3c20e0e7370d762115 # v6.1.1"
)


def _make_lint_typecheck_commands(path: Path) -> list[str]:
    command_pattern = re.compile(r"\bmake (?:lint|typecheck) --[ \t]+[^\r\n#]+")
    return [
        " ".join(match.group(0).split())
        for line in path.read_text(encoding="utf-8").splitlines()
        if (match := command_pattern.search(line))
    ]


FAKE_MAKE = r"""#!/usr/bin/env python3
import os
import sys
import time
from pathlib import Path

args = sys.argv[1:]
target = next(argument for argument in args if argument != "--" and not argument.startswith("-"))
event_log = Path(os.environ["FAKE_CI_EVENT_LOG"])
failures = set(filter(None, os.environ.get("FAKE_CI_FAILURES", "").split(",")))
delay_name = f"FAKE_CI_DELAY_{target.replace('-', '_').upper()}"
delay = float(os.environ.get(delay_name, os.environ.get("FAKE_CI_DELAY", "0.2")))
xdist_workers = os.environ.get("PYTEST_XDIST_WORKERS")
for argument in args:
    if argument.startswith("PYTEST_XDIST_WORKERS="):
        xdist_workers = argument.split("=", 1)[1]

with event_log.open("a", encoding="utf-8") as stream:
    stream.write(f"CALL {target} {' '.join(args)}\n")
    try:
        _starttime = (
            Path(f"/proc/{os.getpid()}/stat")
            .read_text(encoding="utf-8")
            .rsplit(")", 1)[1]
            .split()[19]
        )
    except (OSError, IndexError):
        _starttime = "-"
    stream.write(f"STARTMETA {target} {os.getpid()} {_starttime}\n")
    stream.write(f"START {target} {os.getpid()}\n")
    for key, value in (
        ("_QS_CI_COVERAGE_DIR", os.environ.get("_QS_CI_COVERAGE_DIR")),
        ("PYTEST_XDIST_WORKERS", xdist_workers),
    ):
        if value:
            stream.write(f"ENV {target} {key}={value}\n")
    stream.flush()
time.sleep(delay)
with event_log.open("a", encoding="utf-8") as stream:
    stream.write(f"END {target} {os.getpid()}\n")
failed_node = os.environ.get("FAKE_CI_FAILED_NODE")
if target == "test-cov" and failed_node:
    cache = Path(".pytest_cache/v/cache/lastfailed")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text('{"%s": true}' % failed_node, encoding="utf-8")
gate_status = os.environ.get("_QS_COVERAGE_GATE_STATUS")
if target == "test-cov" and gate_status:
    # The real recipe writes `passed` only when the coverage policy passed.
    default = "failed" if target in failures else "passed"
    Path(gate_status).write_text(
        os.environ.get("FAKE_CI_COVERAGE_GATE", default) + "\n", encoding="utf-8"
    )
sys.exit(1 if target in failures else 0)
"""


FAKE_INTEGRATION = r"""#!/usr/bin/env bash
set -euo pipefail
event_log="${FAKE_CI_EVENT_LOG:?}"
printf 'CALL integration %s\n' "$*" >> "$event_log"
if [ -n "${FAKE_CI_INTEGRATION_PID_FILE:-}" ]; then
    printf '%s\n' "$$" > "$FAKE_CI_INTEGRATION_PID_FILE"
fi
if [ -n "${FAKE_CI_INTEGRATION_TERM_DELAY:-}" ]; then
    term_handler() {
        if [ -n "${FAKE_CI_INTEGRATION_TERM_MARKER_FILE:-}" ]; then
            printf 'term\n' > "$FAKE_CI_INTEGRATION_TERM_MARKER_FILE"
        fi
        sleep "${FAKE_CI_INTEGRATION_TERM_DELAY}"
        exit 143
    }
    trap term_handler TERM
fi
integration_starttime=$(awk '{print $22}' "/proc/$$/stat" 2>/dev/null || printf '-')
printf 'STARTMETA integration %s %s\n' "$$" "$integration_starttime" >> "$event_log"
printf 'START integration %s\n' "$$" >> "$event_log"
for name in _QS_BACKUPS_COVERAGE_DIR _QS_INTEGRATION_JOBS _QS_TEST_MODULE; do
    if [ -n "${!name:-}" ]; then
        printf 'ENV integration %s=%s\n' "$name" "${!name}" >> "$event_log"
    fi
done
sleep "${FAKE_CI_DELAY_INTEGRATION:-${FAKE_CI_DELAY:-0.2}}"
printf 'END integration %s\n' "$$" >> "$event_log"
case ",${FAKE_CI_FAILURES:-}," in
    *,integration,*) exit 1 ;;
esac
exit 0
"""


def _fake_environment(
    tmp_path: Path,
    *,
    missing_tools: tuple[str, ...] = (),
    poetry_forwards_python: bool = False,
) -> tuple[Path, dict[str, str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    make = bin_dir / "make"
    make.write_text(
        FAKE_MAKE.replace("#!/usr/bin/env python3", f"#!{sys.executable}"),
        encoding="utf-8",
    )
    make.chmod(0o755)
    poetry = bin_dir / "poetry"
    poetry_script = "#!/usr/bin/env bash\nset -euo pipefail\n"
    poetry_script += (
        'printf \'%s\\n\' "$*" >> "$FAKE_CI_POETRY_LOG"\n'
        'if [[ "${1:-}" == "run" && "${2:-}" == "python" ]]; then\n'
        "    shift 2\n"
        '    exec "$FAKE_CI_PYTHON" "$@"\n'
        "fi\n"
    )
    poetry_script += "exit 0\n"
    poetry.write_text(poetry_script, encoding="utf-8")
    poetry.chmod(0o755)
    if "python3" not in missing_tools:
        python3 = bin_dir / "python3"
        python3.write_text(
            f"#!{sys.executable}\n"
            "import os\n"
            "import sys\n"
            "from pathlib import Path\n"
            'with Path(os.environ["FAKE_CI_PYTHON_LOG"]).open("a", encoding="utf-8") as log:\n'
            '    log.write(" ".join(sys.argv[1:]) + "\\n")\n'
            f"os.execv({sys.executable!r}, [{sys.executable!r}, *sys.argv[1:]])\n",
            encoding="utf-8",
        )
        python3.chmod(0o755)
    pg_isready = bin_dir / "pg_isready"
    pg_isready.write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
    pg_isready.chmod(0o755)
    nproc = bin_dir / "nproc"
    nproc.write_text(
        '#!/usr/bin/env bash\necho "${FAKE_CI_NPROC:-24}"\n',
        encoding="utf-8",
    )
    nproc.chmod(0o755)
    for executable in ("node", "pnpm"):
        if executable in missing_tools:
            continue
        tool = bin_dir / executable
        tool.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        tool.chmod(0o755)

    environment = os.environ.copy()
    # The fixture must model a direct, lease-free invocation even when this
    # suite itself is run beneath the local CI provisioning helper. Otherwise
    # the production entrypoint legitimately reuses the outer lease and the
    # fake PATH no longer exercises the unavailable-service boundary.
    for key in (
        "_QS_POSTGRES_LEASE",
        "_QS_POSTGRES_LEASE_TOKEN",
        "_QS_POSTGRES_LEASE_VALIDATED",
        "PGHOST",
        "PGPORT",
        "_QS_CI_PARALLEL",
        # The gate tests must not inherit a caller's database-stage tuning or
        # handoff inputs; the cases that need them set them explicitly.
        "_QS_INTEGRATION_JOBS",
        "_QS_CI_COVERAGE_DIR",
        "_QS_BACKUPS_COVERAGE_DIR",
        "_QS_BACKUPS_COVERAGE_HANDOFF_TIMEOUT",
        "_QS_CI_STAGE_RESULT_FILE",
        "_QS_CI_PAIRED_RETRY",
        # `make ci-github` runs this suite inside its static lane, and `make
        # retry` inside a replay: their strictness, stage trace, coverage-gate
        # report and recording suppression must not reach the fixture.
        "_QS_REQUIRE_FRONTEND_LINT",
        "_QS_CI_STAGE_TRACE",
        "_QS_COVERAGE_GATE_STATUS",
        "_QS_RETRY",
        "PYTEST_XDIST_WORKERS",
        "JOBS",
        # A hosted runner's markers would switch the fixture onto the hosted path.
        "GITHUB_ACTIONS",
        "RUNNER_TEMP",
        "GITHUB_ENV",
        "GITHUB_PATH",
    ):
        environment.pop(key, None)
    runtime_bin = tmp_path / "runtime-bin"
    runtime_bin.mkdir()
    # Keep the static-gate harness hermetic. The local-CI production path now
    # owns its database lane through the provisioning helper; leaking host
    # Docker/PostgreSQL binaries into this fake PATH would accidentally launch
    # a real lifecycle instead of exercising the intended unavailable-service
    # boundary.
    lifecycle_tools = {"docker", "psql", "pg_dump", "pg_restore"}
    available_names = {entry.name for entry in bin_dir.iterdir()}
    for path_entry in environment["PATH"].split(os.pathsep):
        if not path_entry:
            continue
        source_dir = Path(path_entry)
        if not source_dir.is_dir():
            continue
        for source in source_dir.iterdir():
            if (
                source.name in available_names
                or source.name in missing_tools
                or source.name in lifecycle_tools
            ):
                continue
            if source.is_file() and os.access(source, os.X_OK):
                (runtime_bin / source.name).symlink_to(source)
                available_names.add(source.name)
    environment["PATH"] = os.pathsep.join((str(bin_dir), str(runtime_bin)))
    environment["FAKE_CI_EVENT_LOG"] = str(tmp_path / "events.log")
    environment["FAKE_CI_PYTHON_LOG"] = str(tmp_path / "python.log")
    environment["FAKE_CI_POETRY_LOG"] = str(tmp_path / "poetry.log")
    environment["FAKE_CI_PYTHON"] = sys.executable
    return bin_dir, environment


def _run_ci(
    tmp_path: Path,
    *,
    parallel: str | None = None,
    failures: str = "",
    missing_tools: tuple[str, ...] = (),
    registry: Path | None = None,
    poetry_forwards_python: bool = False,
    args: tuple[str, ...] = (),
    script: Path | None = None,
    with_integration_runner: bool = False,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    if script is None:
        # Run against a scratch checkout: a failing stage records its retry
        # state under the script's ROOT, which must never be this checkout.
        script = (
            _copy_stage_recording_repo(tmp_path, with_integration_runner=with_integration_runner)
            / "scripts"
            / "check_ci_locally.sh"
        )
    _, environment = _fake_environment(
        tmp_path,
        missing_tools=missing_tools,
        poetry_forwards_python=poetry_forwards_python,
    )
    if poetry_forwards_python:
        environment.pop("PYTHON3", None)
    environment["FAKE_CI_FAILURES"] = failures
    environment["FAKE_CI_DELAY"] = "0.2"
    if extra_env:
        environment.update(extra_env)
    if parallel is not None:
        environment["_QS_CI_PARALLEL"] = parallel
    else:
        # The harness's default mode is parallel.  Set it explicitly so an
        # outer `make ci CI_PARALLEL=0` cannot silently turn these worker
        # lifecycle tests into the serial path before the reap-boundary hook.
        environment["_QS_CI_PARALLEL"] = "1"
    if registry is not None:
        environment["GATE_REGISTRY"] = str(registry)
    return subprocess.run(
        [str(script), *args],
        cwd=script.parents[1],
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )


def _run_help(tmp_path: Path) -> subprocess.CompletedProcess[str]:
    """Capture bootstrap-free help in the same fake environment as CI runs."""
    help_tmp_path = tmp_path / "help"
    help_tmp_path.mkdir()
    _, environment = _fake_environment(help_tmp_path)
    environment["PYTHON3"] = str(help_tmp_path / "missing-python")
    environment["GATE_REGISTRY"] = str(help_tmp_path / "missing-registry.json")
    return subprocess.run(
        [str(SCRIPT), "--help"],
        cwd=SCRIPT.parents[1],
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )


def _events(tmp_path: Path) -> list[str]:
    return (tmp_path / "events.log").read_text(encoding="utf-8").splitlines()


def _wait_for_pid_file(path: Path, timeout: float = 10) -> int:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return int(path.read_text(encoding="utf-8"))
        time.sleep(0.05)
    raise AssertionError(f"Timed out waiting for PID file {path}")


def _max_active(events: list[str]) -> int:
    active = 0
    maximum = 0
    for event in events:
        if event.startswith("START "):
            active += 1
            maximum = max(maximum, active)
        elif event.startswith("END "):
            active -= 1
    return maximum


def _wait_for_event(tmp_path: Path, marker: str, timeout: float = 10) -> list[str]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if (tmp_path / "events.log").exists():
            events = _events(tmp_path)
            if any(event.startswith(marker) for event in events):
                return events
        time.sleep(0.05)
    raise AssertionError(f"Timed out waiting for {marker!r}")


def _assert_pids_dead(events: list[str], *, target: str | None = None) -> None:
    # The fake workers record their /proc start time (field 22) beside each
    # START line, so the death wait identifies the owned process instead of
    # trusting a bare numeric PID that the kernel may have recycled.
    starttimes: dict[int, str] = {}
    for event in events:
        if event.startswith("STARTMETA "):
            parts = event.split()
            if len(parts) == 4:
                starttimes[int(parts[2])] = parts[3]
    for event in events:
        if not event.startswith("START "):
            continue
        parts = event.split()
        if target is not None and parts[1] != target:
            continue
        pid = int(parts[-1])
        expected_starttime = starttimes.get(pid)
        # A signalled child can take a moment to exit, and a reparented
        # zombie still answers `kill -0`; poll briefly and treat zombies
        # (or a recycled PID) as dead. The bound stays at the prior five
        # seconds: identity, not a wider tolerance, closes the reuse race.
        deadline = time.monotonic() + 5
        while _pid_alive(pid, expected_starttime) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not _pid_alive(pid, expected_starttime), (
            f"{target or 'worker'} {pid} was left running"
        )


def _pid_alive(pid: int, starttime: str | None = None) -> bool:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        with subprocess.Popen(["kill", "-0", str(pid)], stderr=subprocess.DEVNULL) as probe:
            return probe.wait() == 0
    fields = stat.rsplit(")", 1)[1].split()
    if fields[0] == "Z":
        return False
    if starttime not in (None, "-") and len(fields) > 19 and fields[19] != starttime:
        return False
    return True


def test_focused_static_sites_require_devtools_and_full_sites_use_the_roster() -> None:
    """Focused selectors stay scoped; full lanes carry no hand-written section list."""
    repository_root = SCRIPT.parents[1]
    focused_commands: list[str] = []

    for relative_path, expected_commands in EXPECTED_CI_COMMANDS:
        actual_commands = _make_lint_typecheck_commands(repository_root / relative_path)
        assert actual_commands == list(expected_commands), relative_path
        focused_commands.extend(actual_commands)

    assert len(focused_commands) == 2
    assert all("--devtools" in command.split() for command in focused_commands)

    for relative_path, expected_commands in FULL_STATIC_COMMANDS:
        text = (repository_root / relative_path).read_text(encoding="utf-8")
        actual_commands = tuple(
            match.group(0).strip()
            for match in re.finditer(r"^\s*make (?:lint|lint-fix|typecheck)$", text, re.MULTILINE)
        )
        assert actual_commands == expected_commands, relative_path
        if relative_path != ".github/workflows/verify.yml":
            # The shared verify workflow keeps one focused --cli --devtools
            # selector; every other full context carries no hand section list.
            for command in ("make lint --", "make lint-fix --", "make typecheck --"):
                assert command not in text, (relative_path, command)

    # The generated roster include supplies the full lanes' sections,
    # including devtools and the UI kit.
    include = (repository_root / "scripts/workspace_packages.mk").read_text(encoding="utf-8")
    sections = include.split("WS_SECTIONS :=", 1)[1].splitlines()[0].split()
    assert {"devtools", "ui"} <= set(sections)


def _rule_carries_no_prerequisite(makefile: str, target: str) -> bool:
    """
    Return True when every rule line for target carries no prerequisite.

    Trailing comments are ignored. The scan is textual, so a ``target:`` token
    inside a backslash-continued comment is rejected conservatively; the
    repository Makefile does not use that form.
    """
    rules = re.findall(rf"^{re.escape(target)}:([^\n]*)$", makefile, re.MULTILINE)
    assert rules, f"missing {target} target"
    return all(rule.split("#", 1)[0].strip() == "" for rule in rules)


def test_ci_target_has_no_duplicate_harness_prerequisite() -> None:
    """check-gate-suites runs the scripts harness suites once; ci adds no rerun."""
    makefile = (SCRIPT.parents[1] / "Makefile").read_text(encoding="utf-8")
    assert _rule_carries_no_prerequisite(makefile, "ci"), (
        "the ci target must stay prerequisite-free: check-gate-suites already runs "
        "scripts/test_ci_local_parallel.py and the other harness suites"
    )
    assert re.search(r"^test-ci-local-parallel:", makefile, re.MULTILINE), (
        "make test-ci-local-parallel must stay a standalone target"
    )
    script = SCRIPT.read_text(encoding="utf-8")
    for target in ("test-cov-policy", "test-integration-worker-pool", "test-ci-local-parallel"):
        assert f"make {target}" not in script, (
            f"the static fan-out must not rerun scripts suites through {target}"
        )


def _maintained_node_step_index(content: str) -> int:
    """Return the setup-node line index, bound to the maintained active step."""
    lines = content.splitlines()
    for index, line in enumerate(lines):
        if "uses: actions/setup-node@" not in line:
            continue
        assert line.strip() == MAINTAINED_NODE_SETUP_USE, (
            f"unexpected setup-node pin: {line.strip()}"
        )
        step_end = index + 1
        while step_end < len(lines) and not lines[step_end].lstrip().startswith("- "):
            step_end += 1
        node_versions = [
            line.split("node-version:", 1)[1].split("#", 1)[0].strip().strip("'\"")
            for line in lines[index:step_end]
            if not line.lstrip().startswith("#") and "node-version:" in line
        ]
        assert node_versions == [MAINTAINED_NODE_VERSION], (
            "the setup-node step does not carry exactly the maintained node version"
        )
        return index
    raise AssertionError("no actions/setup-node step found")


def test_frontend_workflows_match_maintained_toolchain_pattern() -> None:
    """Frontend jobs use the maintained Node/pnpm majors and store cache shape."""
    repository_root = SCRIPT.parents[1]

    for relative_path in FRONTEND_WORKFLOWS:
        content = (repository_root / relative_path).read_text(encoding="utf-8")
        node_setup = _maintained_node_step_index(content)
        pnpm_setup = next(
            index
            for index, line in enumerate(content.splitlines())
            if line.strip() == MAINTAINED_PNPM_SETUP_USE
        )

        assert node_setup < pnpm_setup
        assert "version: 11.18.0" in content
        assert 'echo "STORE_PATH=$(pnpm store path --silent)" >> $GITHUB_ENV' in content
        assert "uses: actions/cache@55cc8345863c7cc4c66a329aec7e433d2d1c52a9 # v6.1.0" in content
        assert "path: ${{ env.STORE_PATH }}" in content
        assert (
            "hashFiles('quickscale_core/src/quickscale_core/generator/"
            "templates/themes/showcase_react/package.json.j2')" in content
        )
        assert "runner.os }}-pnpm-store-" in content


def test_verify_workflow_uses_maintained_node_pin() -> None:
    """The verify workflow's E2E job carries the maintained Node setup pin."""
    repository_root = SCRIPT.parents[1]
    content = (repository_root / ".github/workflows/verify.yml").read_text(encoding="utf-8")
    job_start = content.index("  e2e-tests:\n")
    job_end = content.index("\n  docker-build-test:\n", job_start)
    _maintained_node_step_index(content[job_start:job_end])


def test_parallel_replay_and_aggregate_failures(tmp_path: Path) -> None:
    """All static gates run, replay in order, and report multiple failures."""
    result = _run_ci(
        tmp_path,
        failures="lint,typecheck,check-module-app-declaration,lint-frontend",
    )
    assert result.returncode != 0
    assert "database-dependent stages will not run" in result.stdout
    assert "Linting (exit 1)" in result.stdout
    assert "Type Checks (exit 1)" in result.stdout
    assert "Module App Declaration Gate (exit 1)" in result.stdout
    assert "Frontend Lint (exit 1)" in result.stdout
    assert "[10/" not in result.stdout

    # Every declared static worker started before the replay, and at least two
    # overlapped. The scripts harness suites are not separate workers.
    events = _events(tmp_path)
    expected_worker_count = len(_registry_local_gate_targets()) + len(FIXED_STATIC_WORKER_TARGETS)
    assert sum(event.startswith("START ") for event in events) == expected_worker_count
    assert _max_active(events) > 1

    replay_banners = _registry_local_gate_banners()
    replay_markers = [
        "[2/11] Running linters",
        *[
            f"[{stage}/11] {replay_banners[target]}"
            for stage, target in _registry_local_gate_entries()
        ],
        "[8/11] Running type checks",
        "[9/11] Running rendered frontend",
    ]
    positions = [result.stdout.index(marker) for marker in replay_markers]
    assert positions == sorted(positions)

    # The full static workers pass no section list; the Make lanes read the roster.
    calls = [event for event in events if event.startswith("CALL ")]
    assert "CALL lint lint" in calls
    assert "CALL typecheck typecheck" in calls
    # A duplicate harness run would show up as its own CALL; the four suites
    # run only inside check-gate-suites.
    for redundant in (
        "test-cov-policy",
        "test-integration-worker-pool",
        "test-ci-local-parallel",
    ):
        assert not any(call.startswith(f"CALL {redundant} ") for call in calls), redundant


@pytest.mark.parametrize(
    ("failure", "failure_label"),
    [
        ("lint", "Linting"),
        ("typecheck", "Type Checks"),
        ("check-module-app-declaration", "Module App Declaration Gate"),
    ],
)
def test_parallel_isolated_failure_is_attributed_to_its_gate(
    tmp_path: Path, failure: str, failure_label: str
) -> None:
    """Each injected static failure keeps its own declaration-order attribution."""
    result = _run_ci(tmp_path, failures=failure)

    assert result.returncode != 0
    assert f"{failure_label} (exit 1)" in result.stdout
    assert "database-dependent stages will not run" in result.stdout
    assert "[10/" not in result.stdout

    attribution_lines = [
        line.strip() for line in result.stdout.splitlines() if line.startswith("  ✗ ")
    ]
    assert attribution_lines == [f"✗ {failure_label} (exit 1)"]


def test_serial_opt_out_has_no_overlap_and_stops_before_db_stages(tmp_path: Path) -> None:
    """_QS_CI_PARALLEL=0 retains serial short-circuit behaviour."""
    result = _run_ci(tmp_path, parallel="0", failures="check-module-app-declaration")
    assert result.returncode != 0
    assert "[2/11] Running linters" in result.stdout
    assert "[6/11] Running module app declaration gate" in result.stdout
    assert "[7/11]" not in result.stdout
    assert "[10/" not in result.stdout
    assert _max_active(_events(tmp_path)) == 1


def test_registry_loader_uses_python_from_path(tmp_path: Path) -> None:
    """Registry loading uses the supported PATH interpreter when no override is set."""
    script = _copy_stage_recording_repo(tmp_path) / "scripts" / "check_ci_locally.sh"
    _, environment = _fake_environment(tmp_path)
    environment.pop("PYTHON3", None)
    result = subprocess.run(
        [str(script), "--help"],
        cwd=script.parents[1],
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0

    # Help must not bootstrap the registry interpreter; the PATH-only check is
    # exercised by the normal entrypoint below with a deliberately absent override.
    assert not (tmp_path / "python.log").exists()

    environment.pop("GATE_REGISTRY", None)
    result = subprocess.run(
        [str(script)],
        cwd=script.parents[1],
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0  # PostgreSQL is intentionally unavailable here.
    python_invocations = (tmp_path / "python.log").read_text(encoding="utf-8").splitlines()
    assert any(invocation.startswith("- ") for invocation in python_invocations)


def test_failure_injection_does_not_touch_the_caller_retry_record(tmp_path: Path) -> None:
    """The harness's injected failures must not become this checkout's retry state."""
    live_record = SCRIPT.parents[1] / ".quickscale" / "last-failures.json"
    before = live_record.read_bytes() if live_record.exists() else None
    result = _run_ci(tmp_path, failures="test-cov")
    assert result.returncode != 0
    after = live_record.read_bytes() if live_record.exists() else None
    assert after == before


@pytest.mark.parametrize(
    ("failures", "reached"),
    (
        ("lint", ["install", "static"]),
        ("", ["install", "static", "coverage", "integration"]),
    ),
)
def test_stage_trace_names_the_stages_a_run_reached(
    tmp_path: Path, failures: str, reached: list[str]
) -> None:
    """`make ci-github` reads the trace to name the stages a failure skipped."""
    trace = tmp_path / "stages.trace"
    result = _run_ci(
        tmp_path,
        failures=failures,
        with_integration_runner=True,
        extra_env={"_QS_CI_STAGE_TRACE": str(trace)},
    )
    assert (result.returncode != 0) == bool(failures), result.stdout + result.stderr
    assert trace.read_text(encoding="utf-8").split() == reached


@pytest.mark.parametrize("option", ["-h", "--help"])
def test_help_skips_registry_and_interpreter_bootstrap(tmp_path: Path, option: str) -> None:
    """Help succeeds even when both the registry and interpreter are unavailable."""
    _, environment = _fake_environment(tmp_path)
    environment["PYTHON3"] = str(tmp_path / "missing-python")
    environment["GATE_REGISTRY"] = str(tmp_path / "missing-registry.json")

    result = subprocess.run(
        [str(SCRIPT), option],
        cwd=SCRIPT.parents[1],
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0
    assert "Usage: ./scripts/check_ci_locally.sh [OPTIONS]" in result.stdout
    assert not (tmp_path / "python.log").exists()


def test_help_stage_numbers_match_runtime_stage_order(tmp_path: Path) -> None:
    """Help headings follow the stages emitted by the fake serial runtime."""
    runtime = _run_ci(tmp_path, parallel="0")
    assert runtime.returncode != 0  # PostgreSQL is intentionally unavailable here.

    runtime_prefixes: list[tuple[int, int]] = []
    prefix_pattern = re.compile(r"^\[(\d+)/(\d+)\]", re.MULTILINE)
    for prefix in prefix_pattern.findall(runtime.stdout):
        parsed = (int(prefix[0]), int(prefix[1]))
        if parsed not in runtime_prefixes:
            runtime_prefixes.append(parsed)

    help_result = _run_help(tmp_path)
    assert help_result.returncode == 0
    help_headings = [
        int(number) for number in re.findall(r"^\s*(\d+)\.\s+", help_result.stdout, re.MULTILINE)
    ]

    assert help_headings[:-1] == [number for number, _ in runtime_prefixes]
    assert help_headings[-1] == runtime_prefixes[-1][0] + 1
    for grouped_heading in (
        "  6. Module app declaration and org-context primitives gates",
        "  7. Registered script suites, CSRF-exempt, dependency vulnerability, "
        "security static-analysis, security negative-probes, website-migration smoke, "
        "generated deploy posture, workflow security, generated workflow lint, "
        "migration hashes, and tree-and-history secret scanning gates",
        "  9. Rendered frontend lint",
        " 12. E2E tests (optional, with --e2e flag)",
    ):
        assert grouped_heading in help_result.stdout


def test_registry_addition_is_used_by_serial_and_parallel_modes(tmp_path: Path) -> None:
    """A local registry addition is launched by both execution contexts."""
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    registry["gates"].append(
        {
            "id": "temporary-local-gate",
            "description": "Temporary local derivation gate",
            "required_contexts": ["local-serial", "local-parallel"],
            "bindings": {
                "make_target": "check-temporary-local-gate",
                "ci_job": None,
                "local_ci_stage": 7,
            },
            "depends_on": [],
            "trigger_inputs": [],
        }
    )
    registry_path = tmp_path / "gate_registry.json"
    registry_path.write_text(json.dumps(registry), encoding="utf-8")

    for mode, run_path in (("0", tmp_path / "serial"), (None, tmp_path / "parallel")):
        run_path.mkdir()
        result = _run_ci(run_path, parallel=mode, registry=registry_path)
        assert result.returncode != 0  # PostgreSQL is intentionally unavailable here.
        calls = [event for event in _events(run_path) if event.startswith("CALL ")]
        assert calls.count("CALL check-temporary-local-gate check-temporary-local-gate") == 1


def test_registry_loader_uses_poetry_without_python3_in_serial_and_parallel_modes(
    tmp_path: Path,
) -> None:
    """Poetry-only environments load the registry in both normal execution modes."""
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    registry["gates"].append(
        {
            "id": "temporary-poetry-local-gate",
            "description": "Temporary Poetry-only local derivation gate",
            "required_contexts": ["local-serial", "local-parallel"],
            "bindings": {
                "make_target": "check-temporary-poetry-local-gate",
                "ci_job": None,
                "local_ci_stage": 7,
            },
            "depends_on": [],
            "trigger_inputs": [],
        }
    )
    registry_path = tmp_path / "gate_registry.json"
    registry_path.write_text(json.dumps(registry), encoding="utf-8")

    for mode, run_path in (("0", tmp_path / "serial"), (None, tmp_path / "parallel")):
        run_path.mkdir()
        result = _run_ci(
            run_path,
            parallel=mode,
            missing_tools=("python3",),
            poetry_forwards_python=True,
            registry=registry_path,
        )
        assert result.returncode != 0  # PostgreSQL is intentionally unavailable here.
        calls = [event for event in _events(run_path) if event.startswith("CALL ")]
        assert (
            calls.count("CALL check-temporary-poetry-local-gate check-temporary-poetry-local-gate")
            == 1
        )

        poetry_invocations = (run_path / "poetry.log").read_text(encoding="utf-8").splitlines()
        assert sum(invocation.startswith("run python - ") for invocation in poetry_invocations) == 1
        assert any(invocation.startswith("install --with dev") for invocation in poetry_invocations)

        events = _events(run_path)
        if mode == "0":
            assert _max_active(events) == 1
        else:
            assert _max_active(events) > 1


def test_frontend_lint_skips_when_node_is_absent(tmp_path: Path) -> None:
    """Missing Node skips only the optional rendered frontend lint stage."""
    result = _run_ci(tmp_path, missing_tools=("node",))

    assert result.returncode != 0  # PostgreSQL is intentionally unavailable here.
    assert "Skipping rendered frontend lint (Node.js is not available)." in result.stdout
    assert "Frontend Lint Failed" not in result.stdout
    assert "[10/11] Running coverage checks" in result.stdout


def test_frontend_lint_skips_when_pnpm_is_absent(tmp_path: Path) -> None:
    """Missing pnpm skips only the optional rendered frontend lint stage."""
    result = _run_ci(tmp_path, missing_tools=("pnpm",))

    assert result.returncode != 0  # PostgreSQL is intentionally unavailable here.
    assert "Skipping rendered frontend lint (pnpm is not available)." in result.stdout
    assert "Frontend Lint Failed" not in result.stdout
    assert "[10/11] Running coverage checks" in result.stdout


def test_required_frontend_lint_fails_when_node_is_absent(tmp_path: Path) -> None:
    """`make ci-github` requires the hosted frontend lint lane: no skip."""
    result = _run_ci(
        tmp_path,
        parallel="0",
        missing_tools=("node",),
        extra_env={"_QS_REQUIRE_FRONTEND_LINT": "1"},
    )

    assert result.returncode != 0
    assert "rendered frontend lint needs Node.js" in result.stdout + result.stderr
    assert "Skipping rendered frontend lint" not in result.stdout
    assert "[10/11] Running coverage checks" not in result.stdout


def test_serial_frontend_lint_failure_blocks_before_database_stages(tmp_path: Path) -> None:
    """An actual frontend lint failure is not treated as a missing-tool skip."""
    result = _run_ci(tmp_path, parallel="0", failures="lint-frontend")

    assert result.returncode != 0
    assert "[9/11] Running rendered frontend lint" in result.stdout
    assert "Frontend Lint Failed" in result.stdout
    assert "Skipping rendered frontend lint" not in result.stdout
    assert "[10/11] Running coverage checks" not in result.stdout


@pytest.mark.parametrize(
    ("signum", "expected"),
    [
        (signal.SIGTERM, 143),
        (signal.SIGINT, 130),
        (signal.SIGHUP, 129),
    ],
    ids=["TERM", "INT", "HUP"],
)
def test_signals_terminate_static_workers(
    tmp_path: Path, signum: signal.Signals, expected: int
) -> None:
    """Static TERM/INT/HUP cleanup reaps every tracked worker tree."""
    _, environment = _fake_environment(tmp_path)
    environment.pop("_QS_CI_PARALLEL", None)
    environment["FAKE_CI_DELAY"] = "10"
    process = subprocess.Popen(
        _signal_ready_script_command(),
        cwd=SCRIPT.parents[1],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10
        expected_worker_count = len(_registry_local_gate_targets()) + len(
            FIXED_STATIC_WORKER_TARGETS
        )
        while time.monotonic() < deadline:
            if (tmp_path / "events.log").exists():
                events = _events(tmp_path)
                if sum(line.startswith("START ") for line in events) >= expected_worker_count:
                    break
            time.sleep(0.05)
        events = _events(tmp_path)
        assert sum(line.startswith("START ") for line in events) == expected_worker_count
        process.send_signal(signum)
        stdout, stderr = process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    assert process.returncode == expected, (stdout, stderr)
    assert "static gate workers" in stderr
    _assert_pids_dead(_events(tmp_path))


@pytest.mark.parametrize(
    "signum",
    [signal.SIGTERM, signal.SIGINT, signal.SIGHUP],
    ids=["TERM", "INT", "HUP"],
)
def test_reap_boundary_signal_skips_unrelated_pid_and_kills_active_workers(
    tmp_path: Path, signum: signal.Signals
) -> None:
    """A reap-boundary signal skips a stale/reused PID value."""
    _, environment = _fake_environment(tmp_path)
    environment["FAKE_CI_DELAY"] = "10"
    environment["FAKE_CI_DELAY_LINT"] = "0.05"
    unrelated_pid_file = tmp_path / "unrelated.pid"
    bash_env = tmp_path / "bash_env"
    bash_env.write_text(
        """wait() {
    builtin wait "$@"
        if [[ -z "${FAKE_CI_REAP_BOUNDARY_INJECTED:-}" ]]; then
            FAKE_CI_REAP_BOUNDARY_INJECTED=1
        nohup sleep 10 >/dev/null 2>&1 &
        unrelated_pid=$!
        disown "$unrelated_pid"
        printf '%s\\n' "$unrelated_pid" > "$FAKE_CI_UNRELATED_PID_FILE"
        WORKER_PIDS[0]="$unrelated_pid"
        kill "-$FAKE_CI_SIGNAL_NAME" "$$"
    fi
}
""",
        encoding="utf-8",
    )
    environment["BASH_ENV"] = str(bash_env)
    environment["FAKE_CI_REAP_BOUNDARY_INJECTED"] = ""
    environment["FAKE_CI_SIGNAL_NAME"] = signum.name.removeprefix("SIG")
    environment["FAKE_CI_UNRELATED_PID_FILE"] = str(unrelated_pid_file)
    process = subprocess.Popen(
        _signal_ready_script_command(),
        cwd=SCRIPT.parents[1],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    unrelated_pid: int | None = None
    try:
        unrelated_pid = _wait_for_pid_file(unrelated_pid_file)
        stdout, stderr = process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    try:
        assert (
            process.returncode
            == {
                signal.SIGTERM: 143,
                signal.SIGINT: 130,
                signal.SIGHUP: 129,
            }[signum]
        ), (stdout, stderr)
        assert "static gate workers" in stderr
        events = _events(tmp_path)
        _assert_pids_dead(events)
        assert unrelated_pid is not None
        try:
            os.kill(unrelated_pid, 0)
        except ProcessLookupError as error:
            raise AssertionError("unrelated PID was signaled at the reap boundary") from error
    finally:
        if unrelated_pid is not None:
            try:
                os.kill(unrelated_pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


@pytest.mark.parametrize(
    ("signum", "expected"),
    [
        (signal.SIGTERM, -signal.SIGTERM),
        (signal.SIGINT, -signal.SIGINT),
        (signal.SIGHUP, -signal.SIGHUP),
    ],
    ids=["TERM", "INT", "HUP"],
)
def test_signals_in_serial_foreground_mode_do_not_use_worker_trap(
    tmp_path: Path, signum: signal.Signals, expected: int
) -> None:
    """Serial foreground commands use native process-group signal handling."""
    _, environment = _fake_environment(tmp_path)
    environment["_QS_CI_PARALLEL"] = "0"
    environment["FAKE_CI_DELAY_LINT"] = "10"
    process = subprocess.Popen(
        _signal_ready_script_command(),
        cwd=SCRIPT.parents[1],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        _wait_for_event(tmp_path, "START lint ")
        os.killpg(process.pid, signum)
        stdout, stderr = process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()

    assert process.returncode == expected, (stdout, stderr)
    assert "static gate workers" not in stderr
    events = _events(tmp_path)
    _assert_pids_dead(events, target="lint")
    # communicate() can outwait a worker that missed the signal until its
    # natural exit, so death alone does not prove signal termination: the
    # fake worker writes END only after its full sleep completes.
    lint_pid = next(int(event.split()[-1]) for event in events if event.startswith("START lint "))
    assert f"END lint {lint_pid}" not in events, (
        "lint worker exited naturally after missing the signal"
    )


@pytest.mark.parametrize(
    ("signum", "expected"),
    [
        (signal.SIGTERM, -signal.SIGTERM),
        (signal.SIGINT, -signal.SIGINT),
        (signal.SIGHUP, -signal.SIGHUP),
    ],
    ids=["TERM", "INT", "HUP"],
)
def test_signals_after_static_fanout_use_foreground_semantics(
    tmp_path: Path, signum: signal.Signals, expected: int
) -> None:
    """Post-static commands cannot target stale, already-reaped worker PIDs."""
    script = _copy_stage_recording_repo(tmp_path) / "scripts" / "check_ci_locally.sh"
    caller = tmp_path / "caller"
    caller_caches = [
        caller / ".pytest_cache" / "v" / "cache" / "lastfailed",
        caller / "quickscale_cli" / ".pytest_cache" / "v" / "cache" / "lastfailed",
    ]
    seeded = '{"tests/t.py::test_keep": true}'
    for cache in caller_caches:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(seeded, encoding="utf-8")
    caller_record = caller / ".quickscale" / "last-failures.json"
    caller_record.parent.mkdir(parents=True, exist_ok=True)
    caller_record.write_text('{"stage": "unit"}', encoding="utf-8")
    _, environment = _fake_environment(tmp_path)
    environment.pop("_QS_CI_PARALLEL", None)
    environment["FAKE_CI_DELAY"] = "0.05"
    environment["FAKE_CI_DELAY_TEST_COV"] = "10"
    process = subprocess.Popen(
        _signal_ready_script_command(script),
        cwd=caller,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        events = _wait_for_event(tmp_path, "START test-cov ", timeout=20)
        expected_worker_count = len(_registry_local_gate_targets()) + len(
            FIXED_STATIC_WORKER_TARGETS
        )
        assert sum(event.startswith("END ") for event in events) >= expected_worker_count - 1
        os.killpg(process.pid, signum)
        stdout, stderr = process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()

    assert process.returncode == expected, (stdout, stderr)
    assert "static gate workers" not in stderr
    events = _events(tmp_path)
    _assert_pids_dead(events)
    _assert_pids_dead(events, target="test-cov")
    for cache in caller_caches:
        assert cache.read_text(encoding="utf-8") == seeded
    assert caller_record.read_text(encoding="utf-8") == '{"stage": "unit"}'


@pytest.mark.parametrize(
    ("signum", "expected"),
    [
        (signal.SIGTERM, -signal.SIGTERM),
        (signal.SIGINT, -signal.SIGINT),
        (signal.SIGHUP, -signal.SIGHUP),
    ],
    ids=["TERM", "INT", "HUP"],
)
def test_signals_terminate_both_database_stage_workers(
    tmp_path: Path, signum: signal.Signals, expected: int
) -> None:
    """A signal during the overlap kills and reaps both owned database stage trees."""
    repo = _copy_stage_recording_repo(tmp_path, with_integration_runner=True)
    script = repo / "scripts" / "check_ci_locally.sh"
    _, environment = _fake_environment(tmp_path)
    environment["FAKE_CI_DELAY"] = "0.5"
    environment["FAKE_CI_DELAY_TEST_COV"] = "10"
    environment["FAKE_CI_DELAY_INTEGRATION"] = "10"
    process = subprocess.Popen(
        _signal_ready_script_command(script),
        cwd=repo,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _wait_for_event(tmp_path, "START test-cov ", timeout=20)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if any(event.startswith("START integration ") for event in _events(tmp_path)):
                break
            time.sleep(0.05)
        else:
            raise AssertionError("integration stage did not start")
        process.send_signal(signum)
        stdout, stderr = process.communicate(timeout=15)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    assert process.returncode == expected, (stdout, stderr)
    assert "database stage workers" in stderr
    events = _events(tmp_path)
    _assert_pids_dead(events, target="test-cov")
    _assert_pids_dead(events, target="integration")


def test_signal_at_integration_launch_boundary_is_deferred_then_reaped(
    tmp_path: Path,
) -> None:
    """A TERM between integration launch and its PID assignment still reaps the worker."""
    repo = _copy_stage_recording_repo(tmp_path, with_integration_runner=True)
    script = repo / "scripts" / "check_ci_locally.sh"
    _, environment = _fake_environment(tmp_path)
    environment["FAKE_CI_DELAY"] = "0.05"
    environment["FAKE_CI_DELAY_TEST_COV"] = "10"
    environment["FAKE_CI_DELAY_INTEGRATION"] = "10"
    integration_pid_file = tmp_path / "integration.pid"
    environment["FAKE_CI_INTEGRATION_PID_FILE"] = str(integration_pid_file)
    environment["DB_HOOK_FIRED"] = ""
    bash_env = tmp_path / "bash_env"
    bash_env.write_text(
        """db_hook() {
    if [[ "${BASH_COMMAND:-}" == 'INTEGRATION_STAGE_PID=$!' ]] && [ -z "${DB_HOOK_FIRED:-}" ]; then
        DB_HOOK_FIRED=1
        hook_deadline=$((SECONDS + 10))
        while [ ! -s "${FAKE_CI_INTEGRATION_PID_FILE:-/nonexistent}" ] && \\
              [ "$SECONDS" -lt "$hook_deadline" ]; do
            sleep 0.05
        done
        kill -TERM $$
    fi
}
trap db_hook DEBUG
""",
        encoding="utf-8",
    )
    environment["BASH_ENV"] = str(bash_env)
    process = subprocess.Popen(
        _signal_ready_script_command(script),
        cwd=repo,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    assert process.returncode == -signal.SIGTERM, (stdout, stderr)
    assert "database stage workers" in stderr
    integration_pid = int(integration_pid_file.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 5
    while _pid_alive(integration_pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _pid_alive(integration_pid), "integration worker survived the launch-boundary signal"
    _assert_pids_dead(_events(tmp_path), target="test-cov")


def test_signal_waits_for_a_delayed_database_descendant(tmp_path: Path) -> None:
    """A handler keeps artifacts until a TERM-trapping descendant has exited."""
    repo = _copy_stage_recording_repo(tmp_path, with_integration_runner=True)
    script = repo / "scripts" / "check_ci_locally.sh"
    _, environment = _fake_environment(tmp_path)
    environment["FAKE_CI_DELAY"] = "0.5"
    environment["FAKE_CI_DELAY_TEST_COV"] = "10"
    environment["FAKE_CI_DELAY_INTEGRATION"] = "10"
    environment["FAKE_CI_INTEGRATION_TERM_DELAY"] = "0.5"
    integration_pid_file = tmp_path / "integration.pid"
    environment["FAKE_CI_INTEGRATION_PID_FILE"] = str(integration_pid_file)
    process = subprocess.Popen(
        _signal_ready_script_command(script),
        cwd=repo,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _wait_for_event(tmp_path, "START test-cov ", timeout=20)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if any(event.startswith("START integration ") for event in _events(tmp_path)):
                break
            time.sleep(0.05)
        else:
            raise AssertionError("integration stage did not start")
        process.send_signal(signal.SIGTERM)
        stdout, stderr = process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    assert process.returncode == -signal.SIGTERM, (stdout, stderr)
    integration_pid = int(integration_pid_file.read_text(encoding="utf-8"))
    assert not _pid_alive(integration_pid), "delayed integration descendant survived cleanup"
    assert "database stage workers" in stderr


def test_second_signal_does_not_interrupt_database_cleanup(tmp_path: Path) -> None:
    """The first signal stays authoritative while the descendant tree shuts down."""
    repo = _copy_stage_recording_repo(tmp_path, with_integration_runner=True)
    script = repo / "scripts" / "check_ci_locally.sh"
    _, environment = _fake_environment(tmp_path)
    environment["FAKE_CI_DELAY"] = "0.5"
    environment["FAKE_CI_DELAY_TEST_COV"] = "10"
    environment["FAKE_CI_DELAY_INTEGRATION"] = "10"
    environment["FAKE_CI_INTEGRATION_TERM_DELAY"] = "0.5"
    marker = tmp_path / "integration-term-marker"
    environment["FAKE_CI_INTEGRATION_TERM_MARKER_FILE"] = str(marker)
    integration_pid_file = tmp_path / "integration.pid"
    environment["FAKE_CI_INTEGRATION_PID_FILE"] = str(integration_pid_file)
    process = subprocess.Popen(
        _signal_ready_script_command(script),
        cwd=repo,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _wait_for_event(tmp_path, "START test-cov ", timeout=20)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if any(event.startswith("START integration ") for event in _events(tmp_path)):
                break
            time.sleep(0.05)
        else:
            raise AssertionError("integration stage did not start")
        process.send_signal(signal.SIGTERM)
        marker_deadline = time.monotonic() + 10
        while not marker.exists() and time.monotonic() < marker_deadline:
            time.sleep(0.05)
        assert marker.exists(), "the integration descendant never received TERM"
        process.send_signal(signal.SIGHUP)
        stdout, stderr = process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    assert process.returncode == -signal.SIGTERM, (stdout, stderr)
    integration_pid = int(integration_pid_file.read_text(encoding="utf-8"))
    assert not _pid_alive(integration_pid)
    assert "database stage workers" in stderr


def test_signal_at_trap_restoration_does_not_report_success(tmp_path: Path) -> None:
    """TERM after both joins but before the original traps return is still fatal."""
    repo = _copy_stage_recording_repo(tmp_path, with_integration_runner=True)
    script = repo / "scripts" / "check_ci_locally.sh"
    _, environment = _fake_environment(tmp_path)
    environment["FAKE_CI_DELAY"] = "0.2"
    environment["FAKE_CI_DELAY_TEST_COV"] = "0.2"
    environment["FAKE_CI_DELAY_INTEGRATION"] = "0.2"
    environment["DB_HOOK_FIRED"] = ""
    bash_env = tmp_path / "bash_env"
    bash_env.write_text(
        """db_hook() {
    if [[ "${BASH_COMMAND:-}" == '[ -n "$DB_TRAP_TERM" ]' ]] && [ -z "${DB_HOOK_FIRED:-}" ]; then
        DB_HOOK_FIRED=1
        kill -TERM $$
    fi
}
trap db_hook DEBUG
""",
        encoding="utf-8",
    )
    environment["BASH_ENV"] = str(bash_env)
    result = subprocess.run(
        _signal_ready_script_command(script),
        cwd=repo,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == -signal.SIGTERM, (result.stdout, result.stderr)
    assert "All CI Checks Passed" not in result.stdout
    assert "database stage workers" in result.stderr


def test_second_signal_at_registration_does_not_replace_the_deferred_first(
    tmp_path: Path,
) -> None:
    """TERM deferred at launch stays authoritative when HUP arrives at registration."""
    repo = _copy_stage_recording_repo(tmp_path, with_integration_runner=True)
    script = repo / "scripts" / "check_ci_locally.sh"
    _, environment = _fake_environment(tmp_path)
    environment["FAKE_CI_DELAY"] = "0.5"
    environment["FAKE_CI_DELAY_TEST_COV"] = "10"
    environment["FAKE_CI_DELAY_INTEGRATION"] = "10"
    integration_pid_file = tmp_path / "integration.pid"
    environment["FAKE_CI_INTEGRATION_PID_FILE"] = str(integration_pid_file)
    environment["DB_HOOK_TERM"] = ""
    environment["DB_HOOK_HUP"] = ""
    bash_env = tmp_path / "bash_env"
    bash_env.write_text(
        """db_hook() {
    if [[ "${BASH_COMMAND:-}" == 'INTEGRATION_STAGE_PID=$!' ]] && [ -z "${DB_HOOK_TERM:-}" ]; then
        DB_HOOK_TERM=1
        hook_deadline=$((SECONDS + 10))
        while [ ! -s "${FAKE_CI_INTEGRATION_PID_FILE:-/nonexistent}" ] && \\
              [ "$SECONDS" -lt "$hook_deadline" ]; do
            sleep 0.05
        done
        kill -TERM $$
    elif [[ "${BASH_COMMAND:-}" == '[ -n "$DB_PENDING_SIGNAL" ]' ]] && \\
         [ -z "${DB_HOOK_HUP:-}" ]; then
        DB_HOOK_HUP=1
        kill -HUP $$
    fi
}
trap db_hook DEBUG
""",
        encoding="utf-8",
    )
    environment["BASH_ENV"] = str(bash_env)
    result = subprocess.run(
        _signal_ready_script_command(script),
        cwd=repo,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == -signal.SIGTERM, (result.stdout, result.stderr)
    assert "database stage workers" in result.stderr
    integration_pid = int(integration_pid_file.read_text(encoding="utf-8"))
    assert not _pid_alive(integration_pid)


def test_group_signal_waits_for_a_delayed_database_descendant(tmp_path: Path) -> None:
    """A provisioner-style group signal still reaps the session-isolated workers."""
    repo = _copy_stage_recording_repo(tmp_path, with_integration_runner=True)
    script = repo / "scripts" / "check_ci_locally.sh"
    _, environment = _fake_environment(tmp_path)
    environment["FAKE_CI_DELAY"] = "0.5"
    environment["FAKE_CI_DELAY_TEST_COV"] = "10"
    environment["FAKE_CI_DELAY_INTEGRATION"] = "10"
    environment["FAKE_CI_INTEGRATION_TERM_DELAY"] = "0.5"
    integration_pid_file = tmp_path / "integration.pid"
    environment["FAKE_CI_INTEGRATION_PID_FILE"] = str(integration_pid_file)
    process = subprocess.Popen(
        _signal_ready_script_command(script),
        cwd=repo,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        _wait_for_event(tmp_path, "START test-cov ", timeout=20)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if any(event.startswith("START integration ") for event in _events(tmp_path)):
                break
            time.sleep(0.05)
        else:
            raise AssertionError("integration stage did not start")
        os.killpg(process.pid, signal.SIGTERM)
        stdout, stderr = process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()

    assert process.returncode == -signal.SIGTERM, (stdout, stderr)
    integration_pid = int(integration_pid_file.read_text(encoding="utf-8"))
    assert not _pid_alive(integration_pid), "session-isolated descendant survived the group signal"


# --- Partial-run stage selection (--only / --from / --skip-install) ---------
#
# These exercise the fast-iteration entry points. The fake environment replaces
# make and poetry, so no database, Docker, or real gate ever runs here.


def test_only_integration_skips_install_and_static_stages(tmp_path: Path) -> None:
    """`--only integration` runs neither the install nor the static fan-out."""
    result = _run_ci(tmp_path, args=("--only", "integration"))
    assert "[1/11] Installing dependencies..." in result.stdout
    assert "(skipped)" in result.stdout
    assert "[2/11] Running linters" not in result.stdout
    assert "[10/11] Running coverage checks" not in result.stdout
    assert "[11/11] Running integration tests" in result.stdout


def test_from_coverage_skips_the_static_fan_out(tmp_path: Path) -> None:
    """`--from NAME` starts at NAME and keeps every later stage."""
    result = _run_ci(tmp_path, args=("--from", "coverage"))
    assert "[2/11] Running linters" not in result.stdout
    assert "Skipping static gate stages" in result.stdout
    assert "[10/11] Running coverage checks" in result.stdout
    assert "[11/11] Running integration tests" in result.stdout


def test_skip_install_keeps_the_stage_heading_but_not_the_install(tmp_path: Path) -> None:
    """The stage-1 heading is a parity marker, so it survives --skip-install."""
    result = _run_ci(tmp_path, args=("--skip-install",))
    assert "[1/11] Installing dependencies..." in result.stdout
    assert "(skipped)" in result.stdout
    assert "[2/11] Running linters" in result.stdout


def test_partial_run_never_claims_a_full_pass(tmp_path: Path) -> None:
    """A narrowed run must not read as a green CI gate."""
    result = _run_ci(tmp_path, args=("--only", "static"))
    assert "⚠ PARTIAL run" in result.stdout
    assert "All CI Checks Passed" not in result.stdout
    assert "Ready to push to GitHub." not in result.stdout
    assert "PARTIAL CI" in result.stdout
    assert "does not authorise a push" in result.stdout


def test_default_run_is_unchanged_by_the_stage_selection_support(tmp_path: Path) -> None:
    """With no selection flags the run is a full one and says so."""
    result = _run_ci(tmp_path, parallel="0")
    assert "PARTIAL" not in result.stdout
    assert "(skipped)" not in result.stdout
    assert "[2/11] Running linters" in result.stdout


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("--only", "nope"), "unknown stage name: nope"),
        (("--from", "nope"), "unknown stage name: nope"),
        (("--from",), "--from requires a stage name"),
        (("--only",), "--only requires a stage name"),
        (("--only", ",,"), "--only requires a stage name"),
        (("--bogus",), "unknown option: --bogus"),
    ],
)
def test_invalid_stage_selection_fails_closed(
    tmp_path: Path, args: tuple[str, ...], expected: str
) -> None:
    """Bad selections exit 2 before any stage runs, rather than running everything."""
    result = _run_ci(tmp_path, args=args)
    assert result.returncode == 2
    assert expected in result.stderr
    assert "Installing dependencies" not in result.stdout


def test_help_documents_stage_selection_without_new_numbered_headings() -> None:
    r"""
    Keep option docs out of the numbered stage list.

    test_help_stage_numbers_match_runtime_stage_order pairs help headings
    matched by ``^\s*(\d+)\.\s+`` against runtime ``[N/M]`` prefixes, so
    option documentation must never be written as a numbered list.
    """
    help_text = subprocess.run(
        [str(SCRIPT), "--help"],
        cwd=SCRIPT.parents[1],
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout
    for flag in ("--skip-install", "--from NAME", "--only NAME[,...]"):
        assert flag in help_text
    numbered = re.findall(r"^\s*(\d+)\.\s+", help_text, re.MULTILINE)
    # The numbered headings are the runtime stage markers (the manifest materializer retired
    # the stage-5 manifest-sync gate, so 5 is deliberately absent).
    assert numbered == ["1", "2", "3", "4", "6", "7", "8", "9", "10", "11", "12"]


def test_ci_stage_recording_is_suppressed_during_a_retry(tmp_path: Path) -> None:
    """A retried stage run does not rewrite the record the retry recipe owns."""
    result = _run_ci(tmp_path, failures="test-cov", extra_env={"_QS_RETRY": "1"})
    assert result.returncode != 0
    python_log = tmp_path / "python.log"
    invocations = python_log.read_text(encoding="utf-8") if python_log.exists() else ""
    assert "record_failures.py record --stage coverage" not in invocations


def test_failing_recorded_stage_snapshots_failures_for_retry(tmp_path: Path) -> None:
    """A failing coverage stage hands `make retry` something to replay."""
    result = _run_ci(tmp_path, failures="test-cov")
    assert result.returncode != 0
    assert "Coverage Checks Failed" in result.stdout
    python_log = tmp_path / "python.log"
    assert python_log.is_file()
    invocations = python_log.read_text(encoding="utf-8")
    assert "record_failures.py" in invocations
    assert "--stage coverage" in invocations


def test_recording_never_masks_the_stage_failure(tmp_path: Path) -> None:
    """Recording is a convenience; it must not turn a failing stage green."""
    result = _run_ci(tmp_path, failures="test-cov")
    assert result.returncode == 1
    assert "All CI Checks Passed" not in result.stdout


def _db_stage_events(tmp_path: Path) -> list[str]:
    return [
        event
        for event in _events(tmp_path)
        if event.startswith(
            (
                "START test-cov ",
                "END test-cov ",
                "START integration ",
                "END integration ",
            )
        )
    ]


def test_parallel_db_stages_overlap_and_share_the_handoff(tmp_path: Path) -> None:
    """Coverage and integration run at once on one handoff directory and share workers."""
    result = _run_ci(
        tmp_path,
        with_integration_runner=True,
        extra_env={
            "FAKE_CI_DELAY_TEST_COV": "0.5",
            "FAKE_CI_DELAY_INTEGRATION": "0.5",
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "All CI Checks Passed" in result.stdout
    assert "The two stages overlap" in result.stdout

    db_events = _db_stage_events(tmp_path)
    assert db_events[0].startswith("START ")
    assert db_events[1].startswith("START ")
    assert _max_active(db_events) == 2

    events = _events(tmp_path)
    coverage_env = [
        event for event in events if event.startswith("ENV test-cov _QS_CI_COVERAGE_DIR=")
    ]
    integration_env = [
        event for event in events if event.startswith("ENV integration _QS_BACKUPS_COVERAGE_DIR=")
    ]
    assert len(coverage_env) == 1
    assert len(integration_env) == 1
    coverage_dir = coverage_env[0].split("=", 1)[1]
    assert integration_env[0].split("=", 1)[1] == coverage_dir

    cap_lines = [
        event for event in events if event.startswith("ENV integration _QS_INTEGRATION_JOBS=")
    ]
    assert len(cap_lines) == 1
    assert int(cap_lines[0].split("=", 1)[1]) >= 1


def test_serial_db_stages_keep_the_order_and_handoff(tmp_path: Path) -> None:
    """CI_PARALLEL=0 runs coverage then integration, with the same single-run handoff."""
    result = _run_ci(tmp_path, parallel="0", with_integration_runner=True)
    assert result.returncode == 0, result.stdout + result.stderr

    db_events = _db_stage_events(tmp_path)
    assert _max_active(db_events) == 1
    ordered = [
        event for event in db_events if event.startswith(("END test-cov ", "START integration "))
    ]
    assert ordered and ordered[0].startswith("END test-cov ")

    events = _events(tmp_path)
    assert any(event.startswith("ENV integration _QS_BACKUPS_COVERAGE_DIR=") for event in events)
    assert not any(event.startswith("ENV integration _QS_INTEGRATION_JOBS=") for event in events)


def test_parallel_db_stage_failures_record_both_stages(tmp_path: Path) -> None:
    """Both concurrent stages keep their own retry record when both fail."""
    repo = _copy_stage_recording_repo(tmp_path, with_integration_runner=True)
    script = repo / "scripts" / "check_ci_locally.sh"
    result = _run_ci(
        tmp_path,
        failures="test-cov,integration",
        script=script,
        extra_env={
            "FAKE_CI_DELAY_TEST_COV": "0.5",
            "FAKE_CI_DELAY_INTEGRATION": "0.5",
        },
    )
    assert result.returncode == 1
    assert "Coverage Checks Failed" in result.stdout
    assert "Integration Tests Failed" in result.stdout
    assert "All CI Checks Passed" not in result.stdout

    invocations = (tmp_path / "python.log").read_text(encoding="utf-8")
    assert "--stage coverage" in invocations
    assert "--stage integration" in invocations
    records = json.loads((repo / ".quickscale" / "last-failures.json").read_text(encoding="utf-8"))[
        "records"
    ]
    assert [record["stage"] for record in records] == ["coverage", "integration"]
    integration_record = next(record for record in records if record["stage"] == "integration")
    assert integration_record["fallback_repro"] == "scripts/ci_handoff_retry.sh"
    assert integration_record["always_fallback"] is True
    replay = subprocess.run(
        [
            sys.executable,
            str(repo / "scripts" / "record_failures.py"),
            "replay",
            "--quiet",
            "--stage-map",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert replay.returncode == 0
    assert any(
        line.startswith("integration:fallback\t") and line.endswith("scripts/ci_handoff_retry.sh")
        for line in replay.stdout.splitlines()
    )


@pytest.mark.parametrize(
    ("failures", "expected"),
    [
        ("test-cov", ["coverage=1", "integration=0"]),
        ("test-cov,integration", ["coverage=1", "integration=1"]),
    ],
)
def test_parallel_db_stage_result_file_records_each_stage(
    tmp_path: Path, failures: str, expected: list[str]
) -> None:
    """The paired run exposes each stage's own exit for the retry wrapper."""
    result_file = tmp_path / "stage-result"
    result = _run_ci(
        tmp_path,
        failures=failures,
        with_integration_runner=True,
        extra_env={
            "_QS_CI_STAGE_RESULT_FILE": str(result_file),
            "FAKE_CI_DELAY_TEST_COV": "0.5",
            "FAKE_CI_DELAY_INTEGRATION": "0.5",
        },
    )
    assert result.returncode == 1
    assert result_file.read_text(encoding="utf-8").splitlines() == expected


@pytest.mark.parametrize(
    ("integration_status", "expected_exit", "provisioner_status"),
    [
        ("0", 0, 1),
        ("1", 1, 1),
        ("skipped", 130, 1),
        ("", 130, 1),
        ("256", 130, 1),
        ("0", 143, 143),
        ("143", 143, 1),
    ],
)
def test_handoff_retry_reports_only_the_integration_stage(
    tmp_path: Path, integration_status: str, expected_exit: int, provisioner_status: int
) -> None:
    """`make ci-handoff-retry` clears only a passed, completed integration stage."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy2(
        SCRIPT.with_name("ci_handoff_retry.sh"),
        scripts / "ci_handoff_retry.sh",
    )
    provisioner = scripts / "provision_ci_postgres.sh"
    provisioner.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        'while [ "${1:-}" != "--" ]; do shift; done\n'
        "shift\n"
        'exec "$@"\n',
        encoding="utf-8",
    )
    provisioner.chmod(0o755)
    check = scripts / "check_ci_locally.sh"
    check.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        'if [ -n "${FAKE_WRITE_RESULT:-}" ]; then\n'
        "    printf 'coverage=1\\nintegration=%s\\n' \"$FAKE_INTEGRATION_STATUS\""
        ' > "$_QS_CI_STAGE_RESULT_FILE"\n'
        "fi\n"
        "exit ${FAKE_PROVISIONER_STATUS:-1}\n",
        encoding="utf-8",
    )
    check.chmod(0o755)
    environment = os.environ.copy()
    environment.update(
        {
            "FAKE_WRITE_RESULT": "1",
            "FAKE_INTEGRATION_STATUS": integration_status,
            "FAKE_PROVISIONER_STATUS": str(provisioner_status),
            "PYTHON": sys.executable,
        }
    )
    result = subprocess.run(
        ["bash", str(scripts / "ci_handoff_retry.sh")],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == expected_exit, result.stderr


def test_ci_dry_run_keeps_the_provisioner_interpreter_path_clean() -> None:
    """The Make entrypoints do not feed the project command into the provisioner's PYTHON."""
    result = subprocess.run(
        ["make", "-n", "ci", "ONLY=coverage,integration"],
        cwd=SCRIPT.parents[1],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    provisioner_lines = [
        line
        for line in result.stdout.splitlines()
        if "provision_ci_postgres.sh run --profile restricted" in line
    ]
    assert provisioner_lines
    assert all("PYTHON=" not in line for line in provisioner_lines)

    retry = subprocess.run(
        ["make", "-n", "ci-handoff-retry"],
        cwd=SCRIPT.parents[1],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert retry.returncode == 0, retry.stderr
    assert "ci_handoff_retry.sh" in retry.stdout
    assert "PYTHON=" not in retry.stdout


def test_parallel_db_stage_budget_accounts_for_module_workers(tmp_path: Path) -> None:
    """A 24-core/13-worker host leaves ten integration workers, or seven module slots."""
    result = _run_ci(
        tmp_path,
        with_integration_runner=True,
        extra_env={
            "PYTEST_XDIST_WORKERS": "13",
            "FAKE_CI_DELAY_TEST_COV": "0.5",
            "FAKE_CI_DELAY_INTEGRATION": "0.5",
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    events = _events(tmp_path)
    assert "ENV test-cov PYTEST_XDIST_WORKERS=13" in events
    # A 13-worker budget launches 12 core/CLI workers, one UI worker and the
    # serial backups process (14).  integration_workers.toml declares orgs = 4,
    # so the remaining ten workers fit seven module slots: 14 + 10 = 24.
    assert "ENV integration _QS_INTEGRATION_JOBS=7" in events


def test_parallel_db_stage_budget_accounts_for_every_declared_fan_out(
    tmp_path: Path,
) -> None:
    """Two declared four-worker modules cap the pool by their combined cost."""
    repo = _copy_stage_recording_repo(tmp_path, with_integration_runner=True)
    (repo / "scripts" / "integration_workers.toml").write_text(
        "[workers]\norgs = 4\nnotifications = 4\nbackups = 4\n",
        encoding="utf-8",
    )
    result = _run_ci(
        tmp_path,
        script=repo / "scripts" / "check_ci_locally.sh",
        with_integration_runner=True,
        extra_env={
            "PYTEST_XDIST_WORKERS": "13",
            "FAKE_CI_DELAY_TEST_COV": "0.5",
            "FAKE_CI_DELAY_INTEGRATION": "0.5",
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    events = _events(tmp_path)
    # 24 cores - 14 coverage processes = 10 integration workers; the two
    # four-worker modules plus two one-worker modules fit (4+4+1+1=10).  The
    # backups declaration is excluded because the coverage stage owns that run.
    assert "ENV integration _QS_INTEGRATION_JOBS=4" in events


def test_parallel_db_stage_budget_borrows_from_coverage_when_needed(tmp_path: Path) -> None:
    """When integration's smallest fan-out cannot fit, coverage gives up the difference."""
    result = _run_ci(
        tmp_path,
        with_integration_runner=True,
        extra_env={
            "PYTEST_XDIST_WORKERS": "22",
            "FAKE_CI_DELAY_TEST_COV": "0.5",
            "FAKE_CI_DELAY_INTEGRATION": "0.5",
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    events = _events(tmp_path)
    # 24 cores - 22 coverage workers leaves nothing for the 4-worker orgs
    # module; coverage drops to 19 (21 phase-1 workers + UI + backups = 20
    # processes) and integration runs one module at a time.
    assert "ENV test-cov PYTEST_XDIST_WORKERS=19" in events
    assert "ENV integration _QS_INTEGRATION_JOBS=1" in events


def test_low_cpu_host_keeps_the_serial_order_with_the_handoff(tmp_path: Path) -> None:
    """A host too small for the overlap runs coverage then integration, one backups run."""
    result = _run_ci(
        tmp_path,
        with_integration_runner=True,
        extra_env={
            "FAKE_CI_NPROC": "4",
            "PYTEST_XDIST_WORKERS": "4",
            "FAKE_CI_DELAY_TEST_COV": "0.5",
            "FAKE_CI_DELAY_INTEGRATION": "0.5",
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Host worker budget cannot fit both database stages at once" in result.stdout

    db_events = _db_stage_events(tmp_path)
    assert _max_active(db_events) == 1
    ordered = [
        event for event in db_events if event.startswith(("END test-cov ", "START integration "))
    ]
    assert ordered and ordered[0].startswith("END test-cov ")

    events = _events(tmp_path)
    assert any(event.startswith("ENV integration _QS_BACKUPS_COVERAGE_DIR=") for event in events)
    assert not any(event.startswith("ENV integration _QS_INTEGRATION_JOBS=") for event in events)
    assert "CALL test-cov test-cov REQUIRE_BACKUPS_COVERAGE=1 PYTEST_XDIST_WORKERS=4" in events


def test_paired_retry_runs_integration_after_independent_coverage_failure(
    tmp_path: Path,
) -> None:
    """A paired retry reaches integration even when coverage fails in the serial fallback."""
    repo = _copy_stage_recording_repo(tmp_path, with_integration_runner=True)
    result_file = tmp_path / "stage-result"
    result = _run_ci(
        tmp_path,
        script=repo / "scripts" / "check_ci_locally.sh",
        failures="test-cov",
        extra_env={
            "FAKE_CI_NPROC": "4",
            "PYTEST_XDIST_WORKERS": "logical",
            "_QS_CI_PAIRED_RETRY": "1",
            "_QS_CI_STAGE_RESULT_FILE": str(result_file),
            "FAKE_CI_DELAY_TEST_COV": "0.5",
            "FAKE_CI_DELAY_INTEGRATION": "0.5",
        },
    )
    assert result.returncode == 1
    assert result_file.read_text(encoding="utf-8").splitlines() == [
        "coverage=1",
        "integration=0",
    ]
    db_events = _db_stage_events(tmp_path)
    assert _max_active(db_events) == 1
    ordered = [
        event for event in db_events if event.startswith(("END test-cov ", "START integration "))
    ]
    assert ordered and ordered[0].startswith("END test-cov ")


@pytest.mark.parametrize("worker_mode", ["4", "logical"])
def test_explicit_integration_job_cap_cannot_bypass_the_low_host_guard(
    tmp_path: Path, worker_mode: str
) -> None:
    """An explicit integration cap is an upper bound, not permission to overlap."""
    result = _run_ci(
        tmp_path,
        with_integration_runner=True,
        extra_env={
            "FAKE_CI_NPROC": "4",
            "PYTEST_XDIST_WORKERS": worker_mode,
            "_QS_INTEGRATION_JOBS": "1",
            "FAKE_CI_DELAY_TEST_COV": "0.5",
            "FAKE_CI_DELAY_INTEGRATION": "0.5",
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Host worker budget cannot fit both database stages at once" in result.stdout
    assert _max_active(_db_stage_events(tmp_path)) == 1
    events = _events(tmp_path)
    assert "ENV integration _QS_INTEGRATION_JOBS=1" in events
    assert "CALL test-cov test-cov REQUIRE_BACKUPS_COVERAGE=1 PYTEST_XDIST_WORKERS=4" in events


def test_worker_declaration_uses_the_project_interpreter(tmp_path: Path) -> None:
    """The fit planner reads the worker declaration through the runner's Poetry path."""
    result = _run_ci(
        tmp_path,
        with_integration_runner=True,
        extra_env={
            "PYTEST_XDIST_WORKERS": "13",
            "FAKE_CI_DELAY_TEST_COV": "0.5",
            "FAKE_CI_DELAY_INTEGRATION": "0.5",
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    invocations = (tmp_path / "poetry.log").read_text(encoding="utf-8").splitlines()
    assert any(
        line.startswith("run python ") and line.endswith("_integration_worker_counts.py")
        for line in invocations
    )


def test_unreadable_worker_declaration_keeps_the_serial_order(tmp_path: Path) -> None:
    """An unreadable declaration never permits an overlap."""
    repo = _copy_stage_recording_repo(tmp_path, with_integration_runner=True)
    (repo / "scripts" / "integration_workers.toml").unlink()
    result = _run_ci(
        tmp_path,
        script=repo / "scripts" / "check_ci_locally.sh",
        extra_env={
            "PYTEST_XDIST_WORKERS": "13",
            "FAKE_CI_DELAY_TEST_COV": "0.5",
            "FAKE_CI_DELAY_INTEGRATION": "0.5",
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "integration worker declaration unreadable" in result.stdout
    assert _max_active(_db_stage_events(tmp_path)) == 1


def test_harness_clears_inherited_db_stage_tuning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The gate harness does not inherit a caller's DB-stage knobs."""
    for key in (
        "_QS_INTEGRATION_JOBS",
        "PYTEST_XDIST_WORKERS",
        "_QS_CI_STAGE_RESULT_FILE",
    ):
        monkeypatch.setenv(key, "1")
    _, environment = _fake_environment(tmp_path)
    for key in (
        "_QS_INTEGRATION_JOBS",
        "PYTEST_XDIST_WORKERS",
        "_QS_CI_STAGE_RESULT_FILE",
    ):
        assert key not in environment


def test_child_make_command_line_budget_overrides_parent_makeflags(tmp_path: Path) -> None:
    """The computed budget survives `make ci PYTEST_XDIST_WORKERS=...` via a child make argument."""
    makefile = tmp_path / "Makefile"
    makefile.write_text(
        "PYTEST_XDIST_WORKERS ?= default\n"
        "transport_value = $(if $(filter command line environment environment override,"
        "$(origin $(1))),$(value $(1)),$($(1)))\n"
        "child:\n"
        '\t@echo "EFFECTIVE=$(call transport_value,PYTEST_XDIST_WORKERS)"\n'
        "parent:\n"
        "\t@$(MAKE) -f $(CURDIR)/Makefile child PYTEST_XDIST_WORKERS=18\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            "make",
            "-f",
            str(makefile),
            "parent",
            "PYTEST_XDIST_WORKERS=22",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "EFFECTIVE=18" in result.stdout


def test_db_stage_failure_records_keep_their_own_paths(tmp_path: Path) -> None:
    """A coverage node id never supplies the integration stage's record."""
    repo = _copy_stage_recording_repo(tmp_path)
    tool = repo / "scripts" / "record_failures.py"
    root_cache = repo / ".pytest_cache" / "v" / "cache" / "lastfailed"
    root_cache.parent.mkdir(parents=True)
    root_cache.write_text(
        json.dumps({"quickscale_cli/tests/test_cli.py::test_cli": True}),
        encoding="utf-8",
    )
    backups_cache = (
        repo / "quickscale_modules" / "backups" / ".pytest_cache" / "v" / "cache" / "lastfailed"
    )
    backups_cache.parent.mkdir(parents=True)
    (repo / "quickscale_modules" / "backups" / "tests").mkdir(parents=True, exist_ok=True)
    backups_cache.write_text(
        json.dumps({"tests/test_backups.py::test_backup": True}),
        encoding="utf-8",
    )

    coverage = subprocess.run(
        [
            sys.executable,
            str(tool),
            "record",
            "--stage",
            "coverage",
            "--since",
            "0",
            "--include-paths",
            "quickscale_core/,quickscale_cli/,quickscale_ui/,quickscale_modules/backups/",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert coverage.returncode == 0
    integration = subprocess.run(
        [
            sys.executable,
            str(tool),
            "record",
            "--stage",
            "integration",
            "--since",
            "0",
            "--include-paths",
            "quickscale_modules/",
            "--exclude-paths",
            "quickscale_modules/backups/",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert integration.returncode == 0

    records = json.loads((repo / ".quickscale" / "last-failures.json").read_text(encoding="utf-8"))[
        "records"
    ]
    coverage_record = next(record for record in records if record["stage"] == "coverage")
    integration_record = next(record for record in records if record["stage"] == "integration")
    coverage_ids = [node_id for entry in coverage_record["entries"] for node_id in entry["ids"]]
    assert "quickscale_cli/tests/test_cli.py::test_cli" in coverage_ids
    assert "tests/test_backups.py::test_backup" in coverage_ids
    assert integration_record["entries"] == []
    assert integration_record["fallback_repro"] == "make ci ONLY=integration"

    replay = subprocess.run(
        [sys.executable, str(tool), "replay", "--quiet", "--stage-map"],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert replay.returncode == 0
    assert any(
        line.startswith("integration:fallback\t") and line.endswith("make ci ONLY=integration")
        for line in replay.stdout.splitlines()
    )
    assert any("make test SECTIONS=cli K=test_cli" in line for line in replay.stdout.splitlines())

    retain = subprocess.run(
        [sys.executable, str(tool), "retain", "--keep", "integration:fallback"],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert retain.returncode == 0
    retained = json.loads(
        (repo / ".quickscale" / "last-failures.json").read_text(encoding="utf-8")
    )["records"]
    assert [record["stage"] for record in retained] == ["integration"]


def test_handoff_failure_keeps_the_paired_retry_command(tmp_path: Path) -> None:
    """A handoff failure replays the paired path even when a module node id is present."""
    repo = _copy_stage_recording_repo(tmp_path)
    tool = repo / "scripts" / "record_failures.py"
    (repo / "quickscale_modules" / "orgs" / "tests").mkdir(parents=True, exist_ok=True)
    cache = repo / "quickscale_modules" / "orgs" / ".pytest_cache" / "v" / "cache" / "lastfailed"
    cache.parent.mkdir(parents=True)
    cache.write_text(
        json.dumps({"tests/test_orgs.py::test_orgs": True}),
        encoding="utf-8",
    )
    recorded = subprocess.run(
        [
            sys.executable,
            str(tool),
            "record",
            "--stage",
            "integration",
            "--since",
            "0",
            "--include-paths",
            "quickscale_modules/",
            "--exclude-paths",
            "quickscale_modules/backups/",
            "--fallback",
            "scripts/ci_handoff_retry.sh",
            "--always-fallback",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert recorded.returncode == 0

    def stage_map() -> list[str]:
        result = subprocess.run(
            [sys.executable, str(tool), "replay", "--quiet", "--stage-map"],
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0
        return result.stdout.splitlines()

    lines = stage_map()
    assert any("make test-integration MODULE=orgs" in line for line in lines)
    assert any(line.endswith("scripts/ci_handoff_retry.sh") for line in lines)

    # The handoff passed but the node id still fails: only the node id replays.
    failed_entry = subprocess.run(
        [sys.executable, str(tool), "retain", "--keep", "integration:entry:0"],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert failed_entry.returncode == 0
    lines = stage_map()
    assert any("make test-integration MODULE=orgs" in line for line in lines)
    assert not any(line.endswith("scripts/ci_handoff_retry.sh") for line in lines)

    # Record again, then let the node id pass while the fallback still fails.
    rerecorded = subprocess.run(
        [
            sys.executable,
            str(tool),
            "record",
            "--stage",
            "integration",
            "--since",
            "0",
            "--include-paths",
            "quickscale_modules/",
            "--exclude-paths",
            "quickscale_modules/backups/",
            "--fallback",
            "scripts/ci_handoff_retry.sh",
            "--always-fallback",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert rerecorded.returncode == 0
    failed_fallback = subprocess.run(
        [sys.executable, str(tool), "retain", "--keep", "integration:fallback"],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert failed_fallback.returncode == 0
    lines = stage_map()
    assert not any("make test-integration MODULE=orgs" in line for line in lines)
    assert any(line.endswith("scripts/ci_handoff_retry.sh") for line in lines)


def test_collection_error_replays_the_paired_fallback_once(tmp_path: Path) -> None:
    """A file-only lastfailed key uses the paired fallback, not standalone integration."""
    repo = _copy_stage_recording_repo(tmp_path)
    tool = repo / "scripts" / "record_failures.py"
    (repo / "quickscale_modules" / "orgs" / "tests").mkdir(parents=True, exist_ok=True)
    cache = repo / "quickscale_modules" / "orgs" / ".pytest_cache" / "v" / "cache" / "lastfailed"
    cache.parent.mkdir(parents=True)
    cache.write_text(json.dumps({"tests/test_orgs.py": True}), encoding="utf-8")
    recorded = subprocess.run(
        [
            sys.executable,
            str(tool),
            "record",
            "--stage",
            "integration",
            "--since",
            "0",
            "--include-paths",
            "quickscale_modules/",
            "--exclude-paths",
            "quickscale_modules/backups/",
            "--fallback",
            "scripts/ci_handoff_retry.sh",
            "--always-fallback",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert recorded.returncode == 0
    stage_map = subprocess.run(
        [sys.executable, str(tool), "replay", "--quiet", "--stage-map"],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert stage_map.returncode == 0
    lines = stage_map.stdout.splitlines()
    assert len(lines) == 1, lines
    assert lines[0].endswith("scripts/ci_handoff_retry.sh")


def test_coverage_phase_split_flags_match_the_budget(tmp_path: Path) -> None:
    """The coverage runner launches phase 1 with workers-1 and the UI kit with one."""
    fake_python = tmp_path / "fake-python"
    fake_python.write_text(
        "#!/usr/bin/env bash\n"
        'printf \'%s\\n\' "$*" >> "$FAKE_PY_LOG"\n'
        'case "$*" in *" -c "*) exit 1 ;; esac\n'
        "exit 0\n",
        encoding="utf-8",
    )
    fake_python.chmod(0o755)
    log = tmp_path / "python.log"
    coverage_dir = tmp_path / "coverage"
    coverage_dir.mkdir()
    environment = os.environ.copy()
    environment.update(
        {
            "PYTHON": str(fake_python),
            "FAKE_PY_LOG": str(log),
            "COVERAGE_DIR": str(coverage_dir),
            "COV_PHASE1_FILE": str(coverage_dir / "combined.phase1"),
            "COV_PHASE1_UI_FILE": str(coverage_dir / "combined.phase1_ui"),
            "COV_PHASE2_FILE": str(coverage_dir / "combined.phase2"),
            "COV_PHASE1_TESTS": "quickscale_core/tests quickscale_cli/tests",
            "COV_UI_TESTS": "quickscale_ui/tests",
            "PYTEST_XDIST_WORKERS": "13",
            "REQUIRE_BACKUPS_COVERAGE": "",
        }
    )
    result = subprocess.run(
        ["bash", str(SCRIPT.with_name("run_coverage_phases.sh"))],
        cwd=SCRIPT.parents[1],
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, (result.stdout, result.stderr)
    invocations = log.read_text(encoding="utf-8").splitlines()
    assert any("-n 12 --dist loadfile" in line for line in invocations)
    assert any("-n 1 --dist loadfile" in line for line in invocations)


def _retry_recipe() -> str:
    """Extract the delivered Makefile retry recipe for an isolated checkout."""
    makefile = (SCRIPT.parents[1] / "Makefile").read_text(encoding="utf-8")
    lines = makefile.splitlines()
    start = next(index for index, line in enumerate(lines) if line.startswith("retry:"))
    recipe = [lines[start]]
    for line in lines[start + 1 :]:
        if line.startswith("\t") or not line.strip():
            recipe.append(line)
            continue
        break
    while recipe and not recipe[-1].strip():
        recipe.pop()
    return "\n".join(recipe) + "\n"


def _retry_fixture(tmp_path: Path) -> tuple[Path, Path]:
    scratch = tmp_path / "retry-scratch"
    scripts = scratch / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(SCRIPT.with_name("record_failures.py"), scripts / "record_failures.py")
    shutil.copy2(
        SCRIPT.with_name("_record_failures_replay.py"),
        scripts / "_record_failures_replay.py",
    )
    (scratch / ".quickscale").mkdir()
    (scratch / "Makefile").write_text(
        f"PYTHON := {sys.executable}\nMAKEFILE_ROOT := {scratch}/\n" + _retry_recipe(),
        encoding="utf-8",
    )
    return scratch, scratch / ".quickscale" / "last-failures.json"


def test_retry_recipe_clears_the_green_stage_and_keeps_the_red_one(tmp_path: Path) -> None:
    """The delivered retry recipe drops a passed stage and retains the failing one."""
    scratch, record_path = _retry_fixture(tmp_path)
    old = "2026-12-08T00:00:00+00:00"
    record_path.write_text(
        json.dumps(
            {
                "version": 2,
                "records": [
                    {
                        "stage": "coverage",
                        "recorded_at": old,
                        "entries": [],
                        "fallback_repro": "false",
                    },
                    {
                        "stage": "integration",
                        "recorded_at": old,
                        "entries": [],
                        "fallback_repro": "true",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    first = subprocess.run(
        ["make", "-f", str(scratch / "Makefile"), "retry"],
        cwd=scratch,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert first.returncode != 0, (first.stdout, first.stderr)
    records = json.loads(record_path.read_text(encoding="utf-8"))["records"]
    assert [record["stage"] for record in records] == ["coverage"]

    records[0]["fallback_repro"] = "true"
    record_path.write_text(json.dumps({"version": 2, "records": records}), encoding="utf-8")
    second = subprocess.run(
        ["make", "-f", str(scratch / "Makefile"), "retry"],
        cwd=scratch,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert second.returncode == 0, (second.stdout, second.stderr)
    assert not record_path.exists()


def test_retry_recipe_interruption_keeps_the_saved_record(tmp_path: Path) -> None:
    """An interrupted retry leaves the scratch checkout's saved record untouched."""
    scratch, record_path = _retry_fixture(tmp_path)
    record_path.write_text(
        json.dumps(
            {
                "version": 2,
                "records": [
                    {
                        "stage": "unit",
                        "recorded_at": "2026-12-08T00:00:00+00:00",
                        "entries": [],
                        "fallback_repro": "sleep 10",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    before = record_path.read_bytes()
    process = subprocess.Popen(
        ["make", "-f", str(scratch / "Makefile"), "retry"],
        cwd=scratch,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        time.sleep(0.5)
        os.killpg(process.pid, signal.SIGTERM)
        process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
    assert record_path.read_bytes() == before


def test_retry_recipe_preserves_the_record_when_a_command_is_interrupted(
    tmp_path: Path,
) -> None:
    """A signal-derived command exit aborts reconciliation and keeps the record."""
    scratch, record_path = _retry_fixture(tmp_path)
    record_path.write_text(
        json.dumps(
            {
                "version": 2,
                "records": [
                    {
                        "stage": "integration",
                        "recorded_at": "2026-12-08T00:00:00+00:00",
                        "entries": [
                            {
                                "kind": "module",
                                "root": "quickscale_modules/orgs",
                                "module": "orgs",
                                "ids": ["tests/test_orgs.py::test_orgs"],
                                "repro": "true",
                            }
                        ],
                        "fallback_repro": "exit 143",
                        "always_fallback": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    before = record_path.read_bytes()
    result = subprocess.run(
        ["make", "-f", str(scratch / "Makefile"), "retry"],
        cwd=scratch,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode != 0, result.stdout + result.stderr
    assert record_path.read_bytes() == before


def _paired_retry_fixture(
    tmp_path: Path,
    *,
    integration_status: str = "0",
    check_exit: str = "0",
) -> tuple[Path, Path, Path]:
    """Build a scratch retry repo whose paired fallback runs the real wrapper."""
    scratch, record_path = _retry_fixture(tmp_path)
    scripts = scratch / "scripts"
    shutil.copy2(SCRIPT.with_name("ci_handoff_retry.sh"), scripts / "ci_handoff_retry.sh")
    provisioner = scripts / "provision_ci_postgres.sh"
    provisioner.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        'while [ "${1:-}" != "--" ]; do shift; done\n'
        "shift\n"
        'exec "$@"\n',
        encoding="utf-8",
    )
    provisioner.chmod(0o755)
    check = scripts / "check_ci_locally.sh"
    check.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        f"printf 'coverage=1\\nintegration={integration_status}\\n' "
        '> "$_QS_CI_STAGE_RESULT_FILE"\n'
        f"exit {check_exit}\n",
        encoding="utf-8",
    )
    check.chmod(0o755)
    return scratch, record_path, scratch / "Makefile"


def _write_paired_retry_record(record_path: Path) -> None:
    record_path.write_text(
        json.dumps(
            {
                "version": 2,
                "records": [
                    {
                        "stage": "integration",
                        "recorded_at": "2026-12-08T00:00:00+00:00",
                        "entries": [
                            {
                                "kind": "module",
                                "root": "quickscale_modules/orgs",
                                "module": "orgs",
                                "ids": ["tests/test_orgs.py::test_orgs"],
                                "repro": "true",
                            }
                        ],
                        "fallback_repro": "scripts/ci_handoff_retry.sh",
                        "always_fallback": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )


def _run_retry_target(
    scratch: Path,
    makefile: Path,
    *,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["make", "-f", str(makefile), "retry"],
        cwd=scratch,
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
    )


def test_retry_target_preserves_the_record_when_the_paired_retry_is_interrupted(
    tmp_path: Path,
) -> None:
    """A signal-derived aggregate exit aborts reconciliation and keeps the record."""
    scratch, record_path, makefile = _paired_retry_fixture(
        tmp_path, integration_status="0", check_exit="143"
    )
    _write_paired_retry_record(record_path)
    before = record_path.read_bytes()
    result = _run_retry_target(scratch, makefile)
    assert result.returncode != 0, result.stdout + result.stderr
    assert record_path.read_bytes() == before


def test_retry_target_preserves_the_record_when_the_stage_result_is_interrupted(
    tmp_path: Path,
) -> None:
    """A stage-level signal result aborts reconciliation even when the coordinator exits 1."""
    scratch, record_path, makefile = _paired_retry_fixture(
        tmp_path, integration_status="143", check_exit="1"
    )
    _write_paired_retry_record(record_path)
    before = record_path.read_bytes()
    result = _run_retry_target(scratch, makefile)
    assert result.returncode != 0, result.stdout + result.stderr
    assert record_path.read_bytes() == before


def test_retry_target_preserves_the_record_when_the_integration_result_is_missing(
    tmp_path: Path,
) -> None:
    """A result file without an integration line exits 130 and keeps the record."""
    scratch, record_path, makefile = _paired_retry_fixture(tmp_path)
    check = scratch / "scripts" / "check_ci_locally.sh"
    check.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        "printf 'coverage=1\\n' > \"$_QS_CI_STAGE_RESULT_FILE\"\n"
        "exit 0\n",
        encoding="utf-8",
    )
    check.chmod(0o755)
    _write_paired_retry_record(record_path)
    before = record_path.read_bytes()

    direct = subprocess.run(
        ["bash", str(scratch / "scripts" / "ci_handoff_retry.sh")],
        cwd=scratch,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert direct.returncode == 130, direct.stdout + direct.stderr
    assert "unusable integration status (<missing>)" in direct.stderr

    result = _run_retry_target(scratch, makefile)
    assert result.returncode != 0, result.stdout + result.stderr
    assert record_path.read_bytes() == before


def test_retry_target_preserves_the_record_when_the_coverage_result_is_a_signal(
    tmp_path: Path,
) -> None:
    """A signal-derived coverage result aborts the pair and keeps the record."""
    scratch, record_path, makefile = _paired_retry_fixture(
        tmp_path, integration_status="0", check_exit="1"
    )
    check = scratch / "scripts" / "check_ci_locally.sh"
    check.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        "printf 'coverage=143\\nintegration=0\\n' > \"$_QS_CI_STAGE_RESULT_FILE\"\n"
        "exit 1\n",
        encoding="utf-8",
    )
    check.chmod(0o755)
    _write_paired_retry_record(record_path)
    before = record_path.read_bytes()

    direct = subprocess.run(
        ["bash", str(scratch / "scripts" / "ci_handoff_retry.sh")],
        cwd=scratch,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert direct.returncode == 143, direct.stdout + direct.stderr

    result = _run_retry_target(scratch, makefile)
    assert result.returncode != 0, result.stdout + result.stderr
    assert record_path.read_bytes() == before


def test_retry_target_reconciles_a_completed_paired_retry(tmp_path: Path) -> None:
    """A completed coverage-red/integration-green pair clears its saved record."""
    scratch, record_path, makefile = _paired_retry_fixture(
        tmp_path, integration_status="0", check_exit="0"
    )
    _write_paired_retry_record(record_path)
    result = _run_retry_target(scratch, makefile)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not record_path.exists()


def test_retry_target_keeps_an_ordinary_red_stage_fallback(tmp_path: Path) -> None:
    """A completed integration-red pair keeps the fallback and drops the passing entry."""
    scratch, record_path, makefile = _paired_retry_fixture(
        tmp_path, integration_status="1", check_exit="0"
    )
    _write_paired_retry_record(record_path)
    result = _run_retry_target(scratch, makefile)
    assert result.returncode != 0, result.stdout + result.stderr
    records = json.loads(record_path.read_text(encoding="utf-8"))["records"]
    assert [record["stage"] for record in records] == ["integration"]
    assert records[0]["entries"] == []
    assert records[0]["fallback_repro"] == "scripts/ci_handoff_retry.sh"


def test_retry_target_preserves_the_record_when_the_result_file_is_unavailable(
    tmp_path: Path,
) -> None:
    """Only the wrapper's result allocation fails; the retry restores the record."""
    scratch, record_path, makefile = _paired_retry_fixture(tmp_path)
    _write_paired_retry_record(record_path)
    real_mktemp = shutil.which("mktemp")
    assert real_mktemp is not None
    fake_bin = tmp_path / "mktemp-bin"
    fake_bin.mkdir()
    fake_mktemp = fake_bin / "mktemp"
    fake_mktemp.write_text(
        "#!/bin/sh\n"
        'case "$1" in\n'
        '    *quickscale-ci-stage-result*) echo "mktemp: failed" >&2; exit 1 ;;\n'
        "esac\n"
        f'exec "{real_mktemp}" "$@"\n',
        encoding="utf-8",
    )
    fake_mktemp.chmod(0o755)
    before = record_path.read_bytes()
    result = _run_retry_target(
        scratch,
        makefile,
        extra_env={"PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}"},
    )
    assert result.returncode != 0, result.stdout + result.stderr
    assert "cannot allocate the paired-retry result file" in result.stderr
    assert record_path.read_bytes() == before


def test_retry_target_preserves_the_record_for_an_out_of_range_status(
    tmp_path: Path,
) -> None:
    """An out-of-range integration status aborts reconciliation and keeps the record."""
    scratch, record_path, makefile = _paired_retry_fixture(
        tmp_path, integration_status="256", check_exit="1"
    )
    _write_paired_retry_record(record_path)
    before = record_path.read_bytes()
    result = _run_retry_target(scratch, makefile)
    assert result.returncode != 0, result.stdout + result.stderr
    assert record_path.read_bytes() == before


def test_retry_target_normalizes_a_legacy_paired_fallback(tmp_path: Path) -> None:
    """An older saved `make ci-handoff-retry` fallback replays the direct script."""
    scratch, record_path, makefile = _paired_retry_fixture(
        tmp_path, integration_status="0", check_exit="0"
    )
    _write_paired_retry_record(record_path)
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record["records"][0]["fallback_repro"] = "make ci-handoff-retry"
    record_path.write_text(json.dumps(record), encoding="utf-8")
    result = _run_retry_target(scratch, makefile)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not record_path.exists()
    assert "scripts/ci_handoff_retry.sh" in result.stdout


def test_retry_target_preserves_the_record_through_the_real_serial_coordinator(
    tmp_path: Path,
) -> None:
    """A group TERM on the low-budget serial paired path leaves the record untouched."""
    repo = _copy_stage_recording_repo(tmp_path, with_integration_runner=True)
    scripts = repo / "scripts"
    shutil.copy2(SCRIPT.with_name("ci_handoff_retry.sh"), scripts / "ci_handoff_retry.sh")
    coordinator_pid_file = tmp_path / "coordinator.pid"
    provisioner = scripts / "provision_ci_postgres.sh"
    provisioner.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        'while [ "${1:-}" != "--" ]; do shift; done\n'
        "shift\n"
        'setsid "$@" &\n'
        "child=$!\n"
        # Keep the detached coordinator stopped until its PID is published, so
        # teardown owns the group before any detached work can proceed.
        'kill -STOP "$child" 2>/dev/null || true\n'
        'printf "%s\\n" "$child" > "$FAKE_COORDINATOR_PID_FILE"\n'
        'kill -CONT "$child" 2>/dev/null || true\n'
        'wait "$child"\n',
        encoding="utf-8",
    )
    provisioner.chmod(0o755)
    makefile = repo / "Makefile"
    makefile.write_text(
        f"PYTHON := {sys.executable}\nMAKEFILE_ROOT := {repo}/\n" + _retry_recipe(),
        encoding="utf-8",
    )
    record_path = repo / ".quickscale" / "last-failures.json"
    record_path.parent.mkdir()
    _write_paired_retry_record(record_path)
    before = record_path.read_bytes()
    marker = tmp_path / "integration-started"
    _, environment = _fake_environment(tmp_path)
    environment.update(
        {
            "FAKE_CI_FAILURES": "test-cov",
            "FAKE_CI_DELAY": "0.2",
            "FAKE_CI_DELAY_TEST_COV": "0.5",
            "FAKE_CI_DELAY_INTEGRATION": "30",
            "FAKE_CI_NPROC": "4",
            "PYTEST_XDIST_WORKERS": "4",
            "FAKE_CI_INTEGRATION_PID_FILE": str(marker),
            "FAKE_COORDINATOR_PID_FILE": str(coordinator_pid_file),
        }
    )
    real_make = shutil.which("make")
    assert real_make is not None
    process = subprocess.Popen(
        [real_make, "-f", str(makefile), "retry"],
        cwd=repo,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    coordinator_pid: int | None = None
    coordinator_signaled = False
    try:
        deadline = time.monotonic() + 30
        while not marker.exists() or not coordinator_pid_file.exists():
            if process.poll() is not None:
                raise AssertionError(
                    "retry exited before the serial integration started: " + process.stdout.read()
                )
            if time.monotonic() > deadline:
                raise AssertionError("serial integration did not start")
            time.sleep(0.05)
        _wait_for_event(tmp_path, "START integration ", timeout=30)
        events = _events(tmp_path)
        coverage_end = next(
            index for index, event in enumerate(events) if event.startswith("END test-cov ")
        )
        integration_start = next(
            index for index, event in enumerate(events) if event.startswith("START integration ")
        )
        assert coverage_end < integration_start, "the coverage stage did not run first"
        coordinator_pid = int(coordinator_pid_file.read_text(encoding="utf-8"))
        os.killpg(coordinator_pid, signal.SIGTERM)
        _, stderr = process.communicate(timeout=30)
        coordinator_signaled = True
    finally:
        if not coordinator_signaled:
            try:
                cleanup_pid = int(coordinator_pid_file.read_text(encoding="utf-8"))
            except OSError, ValueError:
                cleanup_pid = None
            if cleanup_pid is not None:
                try:
                    os.killpg(cleanup_pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
    assert process.returncode > 0, process.returncode
    assert "retry command was interrupted (exit 143)" in stderr, stderr
    assert record_path.read_bytes() == before


def test_retry_target_preserves_the_record_when_the_group_is_terminated(
    tmp_path: Path,
) -> None:
    """A process-group TERM during the paired retry leaves the saved record untouched."""
    scratch, record_path, makefile = _paired_retry_fixture(tmp_path)
    marker = scratch / "integration-started"
    check = scratch / "scripts" / "check_ci_locally.sh"
    check.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        "printf 'coverage=1\\nintegration=0\\n' > \"$_QS_CI_STAGE_RESULT_FILE\"\n"
        f'touch "{marker}"\n'
        "sleep 30\n",
        encoding="utf-8",
    )
    check.chmod(0o755)
    _write_paired_retry_record(record_path)
    before = record_path.read_bytes()
    process = subprocess.Popen(
        ["make", "-f", str(makefile), "retry"],
        cwd=scratch,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + 10
        while not marker.exists():
            if process.poll() is not None:
                raise AssertionError("retry exited before the paired retry started")
            if time.monotonic() > deadline:
                raise AssertionError("paired retry did not start")
            time.sleep(0.05)
        os.killpg(process.pid, signal.SIGTERM)
        process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
    assert record_path.read_bytes() == before


def test_phase2_coverage_survives_the_combine_for_the_integration_handoff(
    tmp_path: Path,
) -> None:
    """The combine keeps the phase-2 input the integration stage reads."""
    makefile = (SCRIPT.parents[1] / "Makefile").read_text(encoding="utf-8")
    assert "coverage combine --keep" in makefile

    scratch = tmp_path / "coverage-run"
    module_dir = scratch / "quickscale_modules" / "backups" / "src" / "quickscale_modules_backups"
    module_dir.mkdir(parents=True)
    (module_dir / "sample.py").write_text("first = 1\nsecond = 2\n", encoding="utf-8")
    (scratch / "coverage").mkdir()
    create = (
        "from coverage.data import CoverageData\n"
        "data = CoverageData('coverage/combined.phase2')\n"
        "data.add_lines({'quickscale_modules/backups/src/quickscale_modules_backups/sample.py':"
        " {1, 2}})\n"
        "data.write()\n"
    )
    created = subprocess.run(
        [sys.executable, "-c", create],
        cwd=scratch,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert created.returncode == 0, created.stderr

    combine = subprocess.run(
        [
            sys.executable,
            "-m",
            "coverage",
            "combine",
            "--keep",
            "--data-file=coverage/combined",
            "coverage",
        ],
        cwd=scratch,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert combine.returncode == 0, combine.stderr
    phase2 = scratch / "coverage" / "combined.phase2"
    assert phase2.exists()

    coveragerc = scratch / "coveragerc"
    coveragerc.write_text("[report]\nfail_under = 90\n", encoding="utf-8")
    xml = scratch / "backups.xml"
    no_override = subprocess.run(
        [
            sys.executable,
            "-m",
            "coverage",
            "xml",
            f"--rcfile={coveragerc}",
            "--data-file=coverage/combined.phase2",
            "--include=quickscale_modules/backups/*",
            "-o",
            str(xml),
        ],
        cwd=scratch,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert no_override.returncode != 0, "the module-level threshold must be overridden"

    xml_report = subprocess.run(
        [
            sys.executable,
            "-m",
            "coverage",
            "xml",
            f"--rcfile={coveragerc}",
            "--data-file=coverage/combined.phase2",
            "--include=quickscale_modules/backups/*",
            "--fail-under=0",
            "-o",
            str(xml),
        ],
        cwd=scratch,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert xml_report.returncode == 0, xml_report.stderr
    assert 'line-rate="' in xml.read_text(encoding="utf-8")

    floor = subprocess.run(
        [
            sys.executable,
            "-m",
            "coverage",
            "report",
            f"--rcfile={coveragerc}",
            "--data-file=coverage/combined.phase2",
            "--include=quickscale_modules/backups/*",
            "-m",
            "--fail-under=0",
        ],
        cwd=scratch,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert floor.returncode == 0, floor.stderr
    assert "TOTAL" in floor.stdout


def test_phase2_handoff_survives_the_coverage_report_sequence(tmp_path: Path) -> None:
    """The report commands' implicit combine cannot delete the integration handoff."""
    makefile = (SCRIPT.parents[1] / "Makefile").read_text(encoding="utf-8")
    copy_at = makefile.index('cp "$$phase2_file" "$$phase2_handoff_file"')
    html_at = makefile.index('coverage html --data-file="$$combined_file"')
    assert copy_at < html_at, "the handoff copy must precede the report commands"

    scratch = tmp_path / "coverage-run"
    module_dir = scratch / "quickscale_modules" / "backups" / "src" / "quickscale_modules_backups"
    module_dir.mkdir(parents=True)
    (module_dir / "sample.py").write_text("first = 1\nsecond = 2\n", encoding="utf-8")
    (scratch / "coverage").mkdir()
    create = (
        "from coverage.data import CoverageData\n"
        "data = CoverageData('coverage/combined.phase2')\n"
        "data.add_lines({'quickscale_modules/backups/src/quickscale_modules_backups/sample.py':"
        " {1, 2}})\n"
        "data.write()\n"
    )
    created = subprocess.run(
        [sys.executable, "-c", create],
        cwd=scratch,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert created.returncode == 0, created.stderr
    handoff = scratch / "coverage" / "phase2-handoff"
    shutil.copyfile(scratch / "coverage" / "combined.phase2", handoff)

    combine = subprocess.run(
        [
            sys.executable,
            "-m",
            "coverage",
            "combine",
            "--keep",
            "--data-file=coverage/combined",
            "coverage",
        ],
        cwd=scratch,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert combine.returncode == 0, combine.stderr
    for report in (
        [sys.executable, "-m", "coverage", "html", "--data-file=coverage/combined"],
        [
            sys.executable,
            "-m",
            "coverage",
            "report",
            "--data-file=coverage/combined",
            "--fail-under=0",
        ],
        [sys.executable, "-m", "coverage", "json", "--data-file=coverage/combined"],
    ):
        completed = subprocess.run(
            report,
            cwd=scratch,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert completed.returncode == 0, completed.stderr
    assert not (scratch / "coverage" / "combined.phase2").exists(), (
        "the report sequence deletes its combine inputs"
    )
    assert handoff.exists(), "the dedicated handoff must survive the report sequence"
    xml = subprocess.run(
        [
            sys.executable,
            "-m",
            "coverage",
            "xml",
            "--data-file=coverage/phase2-handoff",
            "--include=quickscale_modules/backups/*",
            "--fail-under=0",
            "-o",
            "backups.xml",
        ],
        cwd=scratch,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert xml.returncode == 0, xml.stderr
    assert 'line-rate="' in (scratch / "backups.xml").read_text(encoding="utf-8")


def _copy_stage_recording_repo(tmp_path: Path, *, with_integration_runner: bool = False) -> Path:
    """Copy the CI script and its stage-record helper into a scratch checkout."""
    repo = tmp_path / "stage-recording-repo"
    scripts = repo / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    for name in (
        "check_ci_locally.sh",
        "record_failures.py",
        "_record_failures_replay.py",
        "_qs_jobs.sh",
    ):
        shutil.copy2(SCRIPT.with_name(name), scripts / name)
    shutil.copy2(REGISTRY, scripts / "gate_registry.json")
    shutil.copy2(
        SCRIPT.with_name("_integration_worker_counts.py"),
        scripts / "_integration_worker_counts.py",
    )
    shutil.copy2(
        SCRIPT.with_name("integration_workers.toml"),
        scripts / "integration_workers.toml",
    )
    if with_integration_runner:
        runner = scripts / "test_integration.sh"
        runner.write_text(FAKE_INTEGRATION, encoding="utf-8")
        runner.chmod(0o755)
    for module in (
        "analytics",
        "auth",
        "backups",
        "billing",
        "blog",
        "crm",
        "forms",
        "listings",
        "notifications",
        "orgs",
        "social",
        "storage",
    ):
        (repo / "quickscale_modules" / module / "tests").mkdir(parents=True, exist_ok=True)
    return repo


@pytest.mark.parametrize(
    ("gate", "replayed"),
    (
        # The policy passed: the failing test alone is the retry.
        ("passed", ["quickscale_core/tests/test_cov.py::test_cov"]),
        # The policy failed too: the retry must recheck it with the whole stage.
        ("failed", ["quickscale_core/tests/test_cov.py::test_cov", "make ci ONLY=coverage"]),
    ),
)
def test_coverage_record_keeps_the_stage_when_the_policy_failed(
    tmp_path: Path, gate: str, replayed: list[str]
) -> None:
    """A failing test recorded with a failed coverage policy still replays the policy."""
    repo = _copy_stage_recording_repo(tmp_path)
    script = repo / "scripts" / "check_ci_locally.sh"
    node = "quickscale_core/tests/test_cov.py::test_cov"
    result = _run_ci(
        tmp_path,
        failures="test-cov",
        args=("--only", "coverage"),
        script=script,
        extra_env={"FAKE_CI_FAILED_NODE": node, "FAKE_CI_COVERAGE_GATE": gate},
    )
    assert result.returncode != 0, result.stdout + result.stderr

    records = json.loads((repo / ".quickscale" / "last-failures.json").read_text(encoding="utf-8"))[
        "records"
    ]
    assert [record["stage"] for record in records] == ["coverage"]
    assert [node_id for entry in records[0]["entries"] for node_id in entry["ids"]] == [node]
    assert bool(records[0].get("always_fallback")) is (gate == "failed")

    replay = subprocess.run(
        [sys.executable, str(repo / "scripts" / "record_failures.py"), "replay", "--quiet"],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert replay.returncode == 0, replay.stderr
    lines = replay.stdout.splitlines()
    assert len(lines) == len(replayed)
    assert "test_cov" in lines[0]
    assert lines[1:] == replayed[1:]


def test_failing_stages_accumulate_and_a_green_retry_clears_them(tmp_path: Path) -> None:
    """A coverage failure and an integration failure replay together, then clear."""
    repo = _copy_stage_recording_repo(tmp_path)
    script = repo / "scripts" / "check_ci_locally.sh"
    tool = repo / "scripts" / "record_failures.py"
    coverage_dir = tmp_path / "coverage-run"
    integration_dir = tmp_path / "integration-run"
    coverage_dir.mkdir()
    integration_dir.mkdir()
    root_cache = repo / ".pytest_cache" / "v" / "cache" / "lastfailed"
    root_cache.parent.mkdir(parents=True)
    root_cache.write_text(
        json.dumps({"quickscale_core/tests/test_old.py::test_old": True}),
        encoding="utf-8",
    )

    coverage = _run_ci(
        coverage_dir,
        failures="test-cov",
        args=("--only", "coverage"),
        script=script,
    )
    assert coverage.returncode != 0
    # The stage start clears the repository-root cache as well as the package
    # caches, so a previous run's carried-forward entry cannot be recorded.
    assert not root_cache.exists()
    integration = _run_ci(
        integration_dir,
        args=("--only", "integration"),
        script=script,
    )
    assert integration.returncode != 0  # the scratch checkout has no integration runner

    # Each stage records against its own start time, not the later stage's.
    coverage_log = (coverage_dir / "python.log").read_text(encoding="utf-8")
    integration_log = (integration_dir / "python.log").read_text(encoding="utf-8")
    assert re.search(r"record_failures\.py record --stage coverage --since \d+", coverage_log)
    assert re.search(r"record_failures\.py record --stage integration --since \d+", integration_log)

    record_path = repo / ".quickscale" / "last-failures.json"
    records = json.loads(record_path.read_text(encoding="utf-8"))["records"]
    assert [record["stage"] for record in records] == ["coverage", "integration"]

    replay = subprocess.run(
        [sys.executable, str(tool), "replay", "--quiet"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert replay.returncode == 0
    assert replay.stdout.splitlines() == [
        "make ci ONLY=coverage",
        "make ci ONLY=integration",
    ]

    stage_map = subprocess.run(
        [sys.executable, str(tool), "replay", "--quiet", "--stage-map"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert stage_map.returncode == 0
    assert stage_map.stdout.splitlines() == [
        "coverage:fallback\tmake ci ONLY=coverage",
        "integration:fallback\tmake ci ONLY=integration",
    ]

    clear = subprocess.run(
        [
            sys.executable,
            str(tool),
            "record",
            "--stage",
            "integration",
            "--since",
            str(int(time.time()) + 60),
            "--clear-when-empty",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert clear.returncode == 0
    assert not record_path.exists()

    replay_after = subprocess.run(
        [sys.executable, str(tool), "replay", "--quiet"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert replay_after.returncode == 0
    assert replay_after.stdout.strip() == ""
