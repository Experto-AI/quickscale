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
        ".github/workflows/ci.yml",
        (
            "make lint -- --cli --devtools",
            "make typecheck -- --cli --devtools",
        ),
    ),
)

FULL_STATIC_COMMANDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (".github/workflows/ci.yml", ("make lint", "make typecheck")),
    (".github/workflows/publish.yml", ("make lint", "make typecheck")),
    (
        "scripts/check_ci_locally.sh",
        ("make lint", "make typecheck", "make lint", "make typecheck"),
    ),
    ("scripts/lint.sh", ("make lint-fix", "make typecheck")),
)

FRONTEND_WORKFLOWS = (".github/workflows/ci.yml", ".github/workflows/publish.yml")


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

with event_log.open("a", encoding="utf-8") as stream:
    stream.write(f"CALL {target} {' '.join(args)}\n")
    stream.write(f"START {target} {os.getpid()}\n")
    stream.flush()
time.sleep(delay)
with event_log.open("a", encoding="utf-8") as stream:
    stream.write(f"END {target} {os.getpid()}\n")
sys.exit(1 if target in failures else 0)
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
    if poetry_forwards_python:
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
) -> subprocess.CompletedProcess[str]:
    if script is None:
        # Run against a scratch checkout: a failing stage records its retry
        # state under the script's ROOT, which must never be this checkout.
        script = _copy_stage_recording_repo(tmp_path) / "scripts" / "check_ci_locally.sh"
    _, environment = _fake_environment(
        tmp_path,
        missing_tools=missing_tools,
        poetry_forwards_python=poetry_forwards_python,
    )
    if poetry_forwards_python:
        environment.pop("PYTHON3", None)
    environment["FAKE_CI_FAILURES"] = failures
    environment["FAKE_CI_DELAY"] = "0.2"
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
    for event in events:
        if not event.startswith("START "):
            continue
        parts = event.split()
        if target is not None and parts[1] != target:
            continue
        pid = int(parts[-1])
        # A signalled child can take a moment to exit, and a reparented zombie
        # still answers `kill -0`; poll briefly and treat zombies as dead.
        deadline = time.monotonic() + 5
        while _pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not _pid_alive(pid), f"{target or 'worker'} {pid} was left running"


def _pid_alive(pid: int) -> bool:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        with subprocess.Popen(["kill", "-0", str(pid)], stderr=subprocess.DEVNULL) as probe:
            return probe.wait() == 0
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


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
        if relative_path != ".github/workflows/ci.yml":
            # The branch workflow keeps one focused --cli --devtools selector;
            # every other full context must carry no hand-written section list.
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


def test_frontend_workflows_match_maintained_toolchain_pattern() -> None:
    """Frontend jobs use the maintained Node/pnpm majors and store cache shape."""
    repository_root = SCRIPT.parents[1]

    for relative_path in FRONTEND_WORKFLOWS:
        content = (repository_root / relative_path).read_text(encoding="utf-8")
        node_setup = content.index(
            "uses: actions/setup-node@949feb2413d6458794dcd2491c4babbbce0c15c1 # v7.1.0"
        )
        pnpm_setup = content.index(
            "uses: pnpm/action-setup@73e46992e05b19abd31f2f3c20e0e7370d762115 # v6.1.1"
        )

        assert node_setup < pnpm_setup
        assert 'node-version: "24.22.1"' in content
        assert "version: 11.18.0" in content
        assert 'echo "STORE_PATH=$(pnpm store path --silent)" >> $GITHUB_ENV' in content
        assert "uses: actions/cache@55cc8345863c7cc4c66a329aec7e433d2d1c52a9 # v6.1.0" in content
        assert "path: ${{ env.STORE_PATH }}" in content
        assert (
            "hashFiles('quickscale_core/src/quickscale_core/generator/"
            "templates/themes/showcase_react/package.json.j2')" in content
        )
        assert "runner.os }}-pnpm-store-" in content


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
    _assert_pids_dead(_events(tmp_path), target="lint")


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


def _copy_stage_recording_repo(tmp_path: Path) -> Path:
    """Copy the CI script and its stage-record helper into a scratch checkout."""
    repo = tmp_path / "stage-recording-repo"
    scripts = repo / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    for name in ("check_ci_locally.sh", "record_failures.py", "_qs_jobs.sh"):
        shutil.copy2(SCRIPT.with_name(name), scripts / name)
    shutil.copy2(REGISTRY, scripts / "gate_registry.json")
    return repo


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
