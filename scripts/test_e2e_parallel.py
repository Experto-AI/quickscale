"""Focused behavioural tests for the Core/CLI E2E lane runner."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("test_e2e.sh")
REPO_ROOT = SCRIPT.parents[1]


FAKE_POETRY = r"""#!/usr/bin/env python3
import json
import os
import signal
import sys
import time
from pathlib import Path

args = sys.argv[1:]
if args[:3] == ["run", "playwright", "install"]:
    raise SystemExit(1 if os.environ.get("FAKE_E2E_PLAYWRIGHT_INSTALL_FAIL") == "1" else 0)
if args[:2] == ["run", "python"] and "sync_playwright" in " ".join(args):
    # The _QS_REQUIRE_BROWSER=1 Chromium launch check.
    with open(os.environ["FAKE_E2E_EVENT_LOG"], "a", encoding="utf-8") as stream:
        stream.write("LAUNCH_CHECK\n")
    raise SystemExit(1 if os.environ.get("FAKE_E2E_CHROMIUM_FAIL") == "1" else 0)

assert args[:2] == ["run", "pytest"], args
lane = os.environ["_QS_E2E_LANE"]
event_log = Path(os.environ["FAKE_E2E_EVENT_LOG"])


def handle_signal(signum, _frame):
    with event_log.open("a", encoding="utf-8") as stream:
        stream.write(f"SIGNAL|{lane}|{os.getpid()}|{signum}\n")
        stream.flush()
    raise SystemExit(128 + signum)


for signal_number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
    signal.signal(signal_number, handle_signal)

delay = float(
    os.environ.get(f"FAKE_E2E_DELAY_{lane.upper()}", os.environ.get("FAKE_E2E_DELAY", "0.2"))
)
failure = os.environ.get("FAKE_E2E_FAILURE", "") == lane
no_tests = os.environ.get("FAKE_E2E_NO_TESTS", "").split()
crash = os.environ.get("FAKE_E2E_CRASH", "").split()

if "--collect-only" in args:
    with event_log.open("a", encoding="utf-8") as stream:
        stream.write(f"COLLECT|{lane}|{' '.join(args[2:])}\n")
    if os.environ.get("FAKE_E2E_REAL_COLLECTION") == "1":
        os.execv(sys.executable, [sys.executable, "-m", "pytest", *args[2:]])
    if lane in no_tests:
        print("no tests collected (0 deselected) in 0.01s")
        raise SystemExit(5)
    print("tests/test_placeholder.py::test_focused")
    print("1/1 tests collected (0 deselected) in 0.01s")
    raise SystemExit(0)

with event_log.open("a", encoding="utf-8") as stream:
    stream.write(f"CALL|{lane}|{' '.join(args[2:])}\n")
    stream.write(f"ARGV|{lane}|{json.dumps(args[2:])}\n")
    stream.write(
        "ENV|"
        f"{lane}|{os.environ['_QS_E2E_RESOURCE_SCOPE']}|"
        f"{os.environ['_QS_E2E_COMPOSE_PROJECT_NAME']}|"
        f"{os.environ['COMPOSE_PROJECT_NAME']}|"
        f"{os.environ.get('_QS_E2E_POETRY_CACHE_BASE', '')}|"
        f"{os.environ.get('POETRY_KEYRING_ENABLED', '')}|"
        f"{os.environ.get('POETRY_REQUESTS_TIMEOUT', '')}|"
        f"{os.environ.get('POETRY_REQUESTS_MAX_RETRIES', '')}|"
        f"{os.environ.get('POETRY_CACHE_DIR', '')}\n"
    )
    port_environment = {
        key: value
        for key, value in os.environ.items()
        if key.startswith("_QS_E2E_APP_PORT") or key.startswith("_QS_E2E_FRONTEND_PORT")
    }
    stream.write(f"PORTS|{lane}|{json.dumps(port_environment, sort_keys=True)}\n")
    stream.write(
        f"RESERVED|{lane}|{os.environ.get('_QS_E2E_RESERVED_HOST_PORTS', '')}\n"
    )
    stream.write(f"LOCK|{lane}|{os.environ.get('_QS_E2E_PORT_LOCK_PATH', '')}\n")
    stream.write(f"START|{lane}|{os.getpid()}\n")
    stream.flush()
lock_path = os.environ.get("_QS_E2E_PORT_LOCK_PATH")
if lock_path and os.environ.get("FAKE_E2E_OPEN_LOCK") == "1":
    retained = os.environ.get("_QS_E2E_NO_CLEANUP") == "1"
    with event_log.open("a", encoding="utf-8") as stream:
        stream.write(f"LOCKOPEN|{lane}|{int(retained)}\n")
    if retained:
        os.chdir(os.path.dirname(lock_path))
        with open(lock_path, "a+", encoding="utf-8") as lock:
            lock.seek(0)
            lock.read()
            lock.write(f"{lane}\n")
if os.environ.get("FAKE_E2E_WAIT_FOR_PEER") == "1":
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        starts = sum(
            line.startswith("START|")
            for line in event_log.read_text(encoding="utf-8").splitlines()
        )
        if starts == 2:
            break
        time.sleep(0.01)
    else:
        raise SystemExit("timed out waiting for the peer E2E lane")
time.sleep(delay)
with event_log.open("a", encoding="utf-8") as stream:
    stream.write(f"END|{lane}|{os.getpid()}\n")
    stream.flush()
raise SystemExit(5 if lane in crash else (5 if lane in no_tests else (1 if failure else 0)))
"""


FAKE_DOCKER = r"""#!/usr/bin/env python3
import os
import sys


args = sys.argv[1:]
if os.environ.get("FAKE_E2E_DOCKER_LOG"):
    with open(os.environ["FAKE_E2E_DOCKER_LOG"], "a", encoding="utf-8") as stream:
        stream.write(f"DOCKER|{' '.join(args)}|{os.environ.get('_QS_E2E_LANE', '')}\n")


def image_records():
    state_path = os.environ.get("FAKE_E2E_IMAGE_STATE")
    if not state_path or not os.path.exists(state_path):
        return []
    records = []
    with open(state_path, encoding="utf-8") as stream:
        for line in stream:
            fields = line.rstrip("\n").split("|")
            if len(fields) == 7:
                records.append(fields)
    return records


def save_image_records(records):
    state_path = os.environ["FAKE_E2E_IMAGE_STATE"]
    with open(state_path, "w", encoding="utf-8") as stream:
        for record in records:
            stream.write("|".join(record) + "\n")


if args[:1] == ["info"]:
    raise SystemExit(
        1 if os.environ.get("FAKE_E2E_DOCKER_INFO_FAIL") == "1" else 0
    )

if args[:3] == ["image", "ls", "-aq"]:
    requested_scope = next(
        (
            value.removeprefix("label=com.quickscale.scope=")
            for value in args
            if value.startswith("label=com.quickscale.scope=")
        ),
        None,
    )
    for (
        image_id,
        owner,
        lifecycle,
        listed_scope,
        _inspect_scope,
        _image_contract,
        tagged,
    ) in image_records():
        if (
            owner == "quickscale"
            and lifecycle == "e2e"
            and listed_scope == requested_scope
            and ("dangling=false" not in args or tagged == "1")
        ):
            print(image_id)
    raise SystemExit(0)

if args[:2] == ["image", "inspect"]:
    image_id = args[-1]
    for record in image_records():
        if record[0] == image_id:
            print("|".join((record[1], record[2], record[4])))
            raise SystemExit(0)
    raise SystemExit(1)

if args[:2] == ["image", "rm"]:
    removed_ids = set(args[2:])
    remaining = [record for record in image_records() if record[0] not in removed_ids]
    save_image_records(remaining)
    raise SystemExit(0)

# The runner tests only need non-image resources to enumerate as empty.
raise SystemExit(0)
"""


def _fake_environment(tmp_path: Path, *, failure: str = "") -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, content in (("poetry", FAKE_POETRY), ("docker", FAKE_DOCKER)):
        executable = bin_dir / name
        executable.write_text(content, encoding="utf-8")
        executable.chmod(0o755)

    # A caller that sets FAKE_FREE_PORT_STATE receives a deterministic
    # sequence from find_free_port; every other Python invocation is the real
    # interpreter, so the fake poetry/docker scripts still run.
    real_python = sys.executable
    find_free_port_code = (
        'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); '
        "print(s.getsockname()[1]); s.close()"
    )
    fake_python = f"""#!/bin/sh
if [ "$1" = "-c" ] \\
    && [ "$2" = '{find_free_port_code}' ] \\
    && [ -n "${{FAKE_FREE_PORT_STATE:-}}" ]; then
    port="$(head -n 1 "$FAKE_FREE_PORT_STATE")"
    if [ -z "$port" ]; then
        echo "free-port sequence exhausted" >&2
        exit 1
    fi
    tail -n +2 "$FAKE_FREE_PORT_STATE" > "$FAKE_FREE_PORT_STATE.next"
    mv "$FAKE_FREE_PORT_STATE.next" "$FAKE_FREE_PORT_STATE"
    printf '%s\\n' "$port"
    exit 0
fi
exec "{real_python}" "$@"
"""
    executable = bin_dir / "python3"
    executable.write_text(fake_python, encoding="utf-8")
    executable.chmod(0o755)

    environment = os.environ.copy()
    # This helper defines the baseline for runner self-tests.  Do not let an
    # outer acceptance campaign silently force its serial lane/worker settings
    # into tests that are meant to exercise the runner defaults.  Individual
    # tests can still opt into either setting through _run() overrides.
    environment.pop("_QS_E2E_PARALLEL", None)
    environment.pop("_QS_E2E_XDIST_WORKERS", None)
    environment.pop("_QS_E2E_APP_PORT", None)
    environment.pop("_QS_E2E_FRONTEND_PORT", None)
    environment.pop("QS_FRONTEND_HOST_PORT", None)
    environment.pop("PYTEST_ADDOPTS", None)
    environment.pop("FAKE_E2E_NO_TESTS", None)
    environment.pop("FAKE_E2E_DOCKER_INFO_FAIL", None)
    environment.pop("FAKE_E2E_OPEN_LOCK", None)
    environment.pop("FAKE_E2E_CRASH", None)
    environment.pop("FAKE_E2E_REAL_COLLECTION", None)
    environment.pop("FAKE_E2E_PLAYWRIGHT_INSTALL_FAIL", None)
    environment.pop("FAKE_E2E_CHROMIUM_FAIL", None)
    environment.pop("_QS_REQUIRE_BROWSER", None)
    environment["PATH"] = f"{bin_dir}:{environment['PATH']}"
    environment["FAKE_E2E_EVENT_LOG"] = str(tmp_path / "events.log")
    environment["FAKE_E2E_DOCKER_LOG"] = str(tmp_path / "docker.log")
    environment["FAKE_E2E_FAILURE"] = failure
    environment["FAKE_E2E_DELAY"] = "0.2"
    # The low-memory preflight would flip concurrent lanes to serial on a
    # memory-tight host, breaking the concurrency assertions below.  Disable it
    # so lane scheduling is deterministic regardless of the runner's free RAM.
    environment["_QS_E2E_NO_MEMORY_GUARD"] = "1"
    return environment


def test_fake_environment_ignores_outer_lane_and_worker_controls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An outer serial campaign cannot contaminate runner-default tests."""
    monkeypatch.setenv("_QS_E2E_PARALLEL", "0")
    monkeypatch.setenv("_QS_E2E_XDIST_WORKERS", "1")
    monkeypatch.setenv("PYTEST_ADDOPTS", "--maxprocesses=1")

    environment = _fake_environment(tmp_path)

    assert "_QS_E2E_PARALLEL" not in environment
    assert "_QS_E2E_XDIST_WORKERS" not in environment
    assert "PYTEST_ADDOPTS" not in environment


def _run(
    tmp_path: Path, *args: str, failure: str = "", **environment: str
) -> subprocess.CompletedProcess[str]:
    child_environment = _fake_environment(tmp_path, failure=failure)
    child_environment.update(environment)
    return subprocess.run(
        [str(SCRIPT.relative_to(REPO_ROOT)), *args],
        cwd=REPO_ROOT,
        env=child_environment,
        capture_output=True,
        text=True,
        timeout=30,
    )


def _events(tmp_path: Path) -> list[str]:
    return (tmp_path / "events.log").read_text(encoding="utf-8").splitlines()


def _lane_ports(result: subprocess.CompletedProcess[str], service: str = "App") -> dict[str, str]:
    return {
        line.removeprefix("[").split("]", 1)[0].lower(): line.rsplit(":", 1)[1].strip()
        for line in result.stdout.splitlines()
        if f"{service} host port:" in line
    }


def _lane_docker_scopes(result: subprocess.CompletedProcess[str]) -> dict[str, str]:
    return {
        line.removeprefix("[").split("]", 1)[0].lower(): line.rsplit(":", 1)[1].strip()
        for line in result.stdout.splitlines()
        if "Docker scope:" in line
    }


def _max_active(events: list[str]) -> int:
    active = 0
    maximum = 0
    for event in events:
        if event.startswith("START|"):
            active += 1
            maximum = max(maximum, active)
        elif event.startswith("END|"):
            active -= 1
    return maximum


def test_parallel_lanes_overlap_and_replay_in_lane_order(tmp_path: Path) -> None:
    """The default launches both lanes and replays Core before CLI."""
    result = _run(
        tmp_path,
        FAKE_E2E_DELAY_CORE="0.2",
        FAKE_E2E_DELAY_CLI="0.05",
        FAKE_E2E_WAIT_FOR_PEER="1",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    events = _events(tmp_path)
    assert _max_active(events) == 2
    starts = [event for event in events if event.startswith("START|")]
    assert {event.split("|", 2)[1] for event in starts} == {"core", "cli"}
    lane_lines = [line for line in result.stdout.splitlines() if "App host port:" in line]
    assert len(lane_lines) == 2
    assert len({line.rsplit(":", 1)[1].strip() for line in lane_lines}) == 2
    app_ports = _lane_ports(result)
    frontend_ports = _lane_ports(result, "Frontend")
    assert len(app_ports) == 2
    assert len(frontend_ports) == 2
    assert len({*app_ports.values(), *frontend_ports.values()}) == 4
    core_start = next(event for event in events if event.startswith("START|core"))
    core_end = next(event for event in events if event.startswith("END|core"))
    assert events.index(core_start) < events.index(core_end)
    assert result.stdout.index("[Core] Lane:") < result.stdout.index("[CLI] Lane:")
    assert "All E2E Tests Passed" in result.stdout


def test_parallel_lane_workers_get_distinct_host_port_pairs(tmp_path: Path) -> None:
    """Every lane worker gets its own parent-reserved app/frontend pair."""
    result = _run(tmp_path, _QS_E2E_XDIST_WORKERS="3")

    assert result.returncode == 0, result.stdout + result.stderr
    ports_by_lane = [
        json.loads(event.split("|", 2)[2])
        for event in _events(tmp_path)
        if event.startswith("PORTS|")
    ]
    assert len(ports_by_lane) == 2
    all_ports: list[str] = []
    for ports in ports_by_lane:
        for worker_index in range(3):
            app = ports[f"_QS_E2E_APP_PORT_GW{worker_index}"]
            frontend = ports[f"_QS_E2E_FRONTEND_PORT_GW{worker_index}"]
            assert app and frontend
            assert app != frontend
            all_ports.extend((app, frontend))
    assert len(set(all_ports)) == len(all_ports)


def test_parallel_lane_workers_reject_duplicate_allocations(tmp_path: Path) -> None:
    """A repeated draw across a worker boundary is skipped before export."""
    sequence = tmp_path / "free-ports"
    sequence.write_text(
        "\n".join(
            [
                "43123",
                "43124",
                "43123",
                "43125",
                "43126",
                "43127",
                "43128",
                "43129",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    result = _run(
        tmp_path,
        _QS_E2E_APP_PORT="43001",
        _QS_E2E_FRONTEND_PORT="43002",
        _QS_E2E_XDIST_WORKERS="2",
        FAKE_FREE_PORT_STATE=str(sequence),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    ports_by_lane = [
        json.loads(event.split("|", 2)[2])
        for event in _events(tmp_path)
        if event.startswith("PORTS|")
    ]
    assert len(ports_by_lane) == 2
    all_ports: list[str] = []
    for ports in ports_by_lane:
        for worker_index in range(2):
            all_ports.extend(
                (
                    ports[f"_QS_E2E_APP_PORT_GW{worker_index}"],
                    ports[f"_QS_E2E_FRONTEND_PORT_GW{worker_index}"],
                )
            )
    assert all(all_ports)
    assert len(set(all_ports)) == len(all_ports)


@pytest.mark.parametrize(
    "args",
    [
        ("-n", "2"),
        ("-n=2",),
        ("-nauto",),
        ("-nlogical",),
        ("-d", "load"),
        ("-d=load",),
        ("--numprocesses=2",),
        ("--maxprocesses=1",),
        ("--dist", "loadfile"),
        ("--lf",),
        ("-x",),
        ("tests/test_e2e_development_workflow.py::TestDevelopmentWorkflowCommandsE2E",),
    ],
    ids=[
        "short-workers",
        "attached-workers",
        "auto-workers",
        "logical-workers",
        "short-distribution",
        "attached-distribution",
        "long-workers",
        "maxprocesses",
        "distribution",
        "last-failed",
        "exit-first",
        "node-id",
    ],
)
def test_runner_rejects_unsupported_forwarded_tokens(tmp_path: Path, args: tuple[str, ...]) -> None:
    """Only -k forwards; worker, selection and node-id controls stay with the runner."""
    result = _run(tmp_path, *args)

    assert result.returncode != 0
    assert "test-e2e forwards only -k <expr>" in result.stderr
    events = tmp_path / "events.log"
    assert not events.exists() or not any(
        line.startswith(("PORTS|", "CALL|"))
        for line in events.read_text(encoding="utf-8").splitlines()
    )


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("-k",), "requires an expression after -k"),
        (("-k", ""), "non-empty keyword expression"),
        (("-k", "   "), "non-empty keyword expression"),
        (("-k", "\u00a0"), "non-empty keyword expression"),
        (("-k", "-x"), "requires a keyword expression after -k"),
        (("-k", "--help"), "requires a keyword expression after -k"),
    ],
    ids=[
        "missing-expression",
        "blank-expression",
        "whitespace-expression",
        "unicode-blank-expression",
        "option-shaped-expression",
        "runner-option-expression",
    ],
)
def test_runner_rejects_invalid_focus_operands(
    tmp_path: Path, args: tuple[str, ...], message: str
) -> None:
    """A missing, blank, whitespace-only or option-shaped -k operand never runs."""
    result = _run(tmp_path, *args)

    assert result.returncode == 2
    assert message in result.stderr
    assert "QuickScale E2E Test Runner" not in result.stdout
    events = tmp_path / "events.log"
    assert not events.exists() or not any(
        line.startswith(("PORTS|", "CALL|"))
        for line in events.read_text(encoding="utf-8").splitlines()
    )


def test_runner_preserves_a_quoted_multiword_focus(tmp_path: Path) -> None:
    """A quoted multiword expression still forwards as one -k operand."""
    result = _run(tmp_path, "-k", "smoke or focus")

    assert result.returncode == 0, result.stdout + result.stderr
    argv_by_lane = {
        event.split("|", 2)[1]: json.loads(event.split("|", 2)[2])
        for event in _events(tmp_path)
        if event.startswith("ARGV|")
    }
    assert set(argv_by_lane) == {"core", "cli"}
    for argv in argv_by_lane.values():
        index = argv.index("-k")
        assert argv[index + 1] == "smoke or focus"


@pytest.mark.parametrize(
    "addopts",
    [
        "-n2 --dist loadfile",
        "--maxprocesses=1",
        '--durations=0 -m "not e2e" --maxfail=0',
    ],
    ids=["workers", "maxprocesses", "diagnostics"],
)
def test_runner_ignores_ambient_pytest_addopts(tmp_path: Path, addopts: str) -> None:
    """Ambient addopts cannot change the lane's selection or settings."""
    result = _run(tmp_path, PYTEST_ADDOPTS=addopts)

    assert result.returncode == 0, result.stdout + result.stderr
    calls = [e for e in _events(tmp_path) if e.startswith("CALL|")]
    for call in calls:
        assert call.endswith("-m e2e")
        assert "-n2" not in call
        assert "--maxprocesses=1" not in call
        assert "--dist loadfile" not in call
        assert "--durations=0" not in call
        assert "not e2e" not in call
        assert "--maxfail=0" not in call


def test_pytest_compose_project_is_disjoint_from_resource_scope(tmp_path: Path) -> None:
    """CLI Compose teardown cannot remove pytest-docker's lane database."""
    result = _run(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    environments = [event.split("|") for event in _events(tmp_path) if event.startswith("ENV|")]
    assert len(environments) == 2
    for _event, _lane, resource_scope, pytest_compose_project, compose_project, *_ in environments:
        assert pytest_compose_project != resource_scope
        assert compose_project == pytest_compose_project


def test_lane_environment_bounds_poetry_and_roots_its_persistent_cache(
    tmp_path: Path,
) -> None:
    """Both lanes get the Poetry env and the persistent XDG cache root."""
    ambient_cache = "/tmp/ambient-poetry-cache"
    cache_home = tmp_path / "xdg-cache"
    result = _run(tmp_path, POETRY_CACHE_DIR=ambient_cache, XDG_CACHE_HOME=str(cache_home))

    assert result.returncode == 0, result.stdout + result.stderr
    environments = [event.split("|") for event in _events(tmp_path) if event.startswith("ENV|")]
    assert {fields[1] for fields in environments} == {"core", "cli"}
    assert {fields[5] for fields in environments} == {str(cache_home / "quickscale-e2e")}
    # The root outlives the run: the runner neither creates nor removes it;
    # the core conftest owns the caches, their locks and their age cleanup.
    assert not cache_home.exists()
    for fields in environments:
        assert fields[6] == "false"
        assert fields[7] == "60"
        assert fields[8] == "3"
        # The lane keeps the cache its `poetry run pytest` environment was
        # prepared with; the core conftest derives generated-project caches
        # from the persistent root instead.
        assert fields[9] == ambient_cache


@pytest.mark.parametrize("xdg_cache_home", ["", "relative/cache"], ids=["unset", "relative"])
def test_cache_root_falls_back_to_home_without_an_absolute_xdg_cache_home(
    tmp_path: Path, xdg_cache_home: str
) -> None:
    """An empty or relative XDG_CACHE_HOME roots the caches under ~/.cache."""
    home = tmp_path / "home"
    result = _run(tmp_path, HOME=str(home), XDG_CACHE_HOME=xdg_cache_home)

    assert result.returncode == 0, result.stdout + result.stderr
    environments = [event.split("|") for event in _events(tmp_path) if event.startswith("ENV|")]
    assert len(environments) == 2
    assert {fields[5] for fields in environments} == {str(home / ".cache" / "quickscale-e2e")}


def test_lane_command_reports_slow_test_durations(tmp_path: Path) -> None:
    """Every lane's pytest command reports the slowest tests at 5 s and up."""
    result = _run(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    calls = [event for event in _events(tmp_path) if event.startswith("CALL|")]
    assert {call.split("|", 2)[1] for call in calls} == {"core", "cli"}
    assert all("--durations=30 --durations-min=5" in call for call in calls)


def test_serial_opt_out_forwards_flags_and_preserves_cleanup_mode(tmp_path: Path) -> None:
    """The opt-out is serial and command flags reach the intended lane."""
    result = _run(
        tmp_path,
        "--headed",
        "--no-cleanup",
        "--full",
        "-k",
        "smoke",
        _QS_E2E_PARALLEL="0",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    events = _events(tmp_path)
    assert _max_active(events) == 1
    calls = [event for event in events if event.startswith("CALL|")]
    assert any(
        "CALL|core|" in event and "--headed" in event and "-k smoke" in event for event in calls
    )
    assert any("CALL|cli|" in event and "-k smoke" in event for event in calls)
    assert all(" -q" not in event for event in calls)
    assert result.stdout.count("Skipping cleanup (--no-cleanup specified)") == 2


def test_diagnostic_output_names_every_exact_xdist_scope(tmp_path: Path) -> None:
    """The presented Docker scope and retained worker scopes must be actionable."""
    result = _run(
        tmp_path,
        "--no-cleanup",
        _QS_E2E_XDIST_WORKERS="3",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    output_lines = result.stdout.splitlines()
    for lane, root_scope in _lane_docker_scopes(result).items():
        lane_label = "Core" if lane == "core" else "CLI"
        diagnostic_header = next(
            index
            for index, line in enumerate(output_lines)
            if f"[{lane_label}] Diagnostic scopes:" in line
        )
        next_lane = next(
            (
                index
                for index in range(diagnostic_header + 1, len(output_lines))
                if output_lines[index].endswith("Lane: core")
                or output_lines[index].endswith("Lane: cli")
            ),
            len(output_lines),
        )
        diagnostic_block = output_lines[diagnostic_header:next_lane]
        assert f"  {root_scope}" in diagnostic_block
        for worker_index in range(3):
            assert f"  {root_scope}-gw{worker_index}" in diagnostic_block


def test_normal_cleanup_enumerates_every_exact_xdist_scope(tmp_path: Path) -> None:
    """Lane cleanup must reclaim parent and worker-labelled resources."""
    result = _run(tmp_path, _QS_E2E_XDIST_WORKERS="3")

    assert result.returncode == 0, result.stdout + result.stderr
    docker_events = (tmp_path / "docker.log").read_text(encoding="utf-8").splitlines()
    for root_scope in _lane_docker_scopes(result).values():
        expected_scopes = [root_scope, *(f"{root_scope}-gw{i}" for i in range(3))]
        for exact_scope in expected_scopes:
            assert any(
                f"label=com.quickscale.scope={exact_scope}" in event for event in docker_events
            )


def test_parallel_explicit_port_is_reserved_for_core_lane(tmp_path: Path) -> None:
    """A caller port belongs to Core while CLI receives a distinct parent allocation."""
    result = _run(tmp_path, _QS_E2E_APP_PORT="43123")

    assert result.returncode == 0, result.stdout + result.stderr
    ports = _lane_ports(result)
    assert ports["core"] == "43123"
    assert ports["cli"] != "43123"


def test_parallel_explicit_frontend_port_is_reserved_without_collision(
    tmp_path: Path,
) -> None:
    """Core keeps caller ports while all concurrent lane endpoints stay unique."""
    result = _run(
        tmp_path,
        _QS_E2E_APP_PORT="43123",
        _QS_E2E_FRONTEND_PORT="45173",
        _QS_E2E_XDIST_WORKERS="3",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    app_ports = _lane_ports(result)
    frontend_ports = _lane_ports(result, "Frontend")
    assert app_ports["core"] == "43123"
    assert frontend_ports["core"] == "45173"
    assert len({*app_ports.values(), *frontend_ports.values()}) == 4


def test_explicit_frontend_host_port_is_never_automatically_allocated(
    tmp_path: Path,
) -> None:
    """
    No lane or worker pair takes the pinned installed-wheel frontend port.

    The deterministic draw sequence offers the pinned port first; the
    allocator must skip it for every automatic endpoint in both lanes.
    """
    sequence = tmp_path / "free-ports"
    sequence.write_text(
        "\n".join(
            [
                "48111",
                "49111",
                "49112",
                "49113",
                "49114",
                "49115",
                "49116",
                "49117",
                "49118",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    result = _run(
        tmp_path,
        QS_FRONTEND_HOST_PORT="48111",
        _QS_E2E_XDIST_WORKERS="2",
        FAKE_FREE_PORT_STATE=str(sequence),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    ports_by_lane = [
        json.loads(event.split("|", 2)[2])
        for event in _events(tmp_path)
        if event.startswith("PORTS|")
    ]
    assert len(ports_by_lane) == 2
    all_ports: list[str] = []
    for ports in ports_by_lane:
        for worker_index in range(2):
            all_ports.extend(
                (
                    ports[f"_QS_E2E_APP_PORT_GW{worker_index}"],
                    ports[f"_QS_E2E_FRONTEND_PORT_GW{worker_index}"],
                )
            )
    assert "48111" not in all_ports
    assert len(set(all_ports)) == len(all_ports) == 8
    reserved_exports = [
        event.split("|", 2)[2] for event in _events(tmp_path) if event.startswith("RESERVED|")
    ]
    assert len(reserved_exports) == 2
    assert all("48111" in exported.split() for exported in reserved_exports)


def test_explicit_frontend_host_port_must_differ_from_reserved_ports(
    tmp_path: Path,
) -> None:
    """A caller-reserved app port equal to the pinned frontend port fails fast."""
    result = _run(
        tmp_path,
        QS_FRONTEND_HOST_PORT="43123",
        _QS_E2E_APP_PORT="43123",
    )

    assert result.returncode != 0
    assert "QS_FRONTEND_HOST_PORT must differ" in result.stderr
    assert "App host port:" not in result.stdout


@pytest.mark.parametrize(
    "variable", ["_QS_E2E_APP_PORT", "_QS_E2E_FRONTEND_PORT", "QS_FRONTEND_HOST_PORT"]
)
def test_oversized_explicit_host_port_fails_without_shell_overflow(
    tmp_path: Path, variable: str
) -> None:
    """Arbitrarily large decimal ports fail before shell integer arithmetic."""
    result = _run(
        tmp_path,
        **{variable: "999999999999999999999999999999999999"},
    )

    assert result.returncode != 0
    assert f"{variable} must be between 1 and 65535" in result.stderr
    assert "integer expression expected" not in result.stderr


def test_zero_padded_equivalent_host_ports_fail_before_collision_checks(
    tmp_path: Path,
) -> None:
    """Equivalent decimal spellings cannot bypass raw-string collision checks."""
    result = _run(
        tmp_path,
        _QS_E2E_APP_PORT="043123",
        _QS_E2E_FRONTEND_PORT="43123",
    )

    assert result.returncode != 0
    assert "_QS_E2E_APP_PORT must be between 1 and 65535" in result.stderr
    assert "App host port:" not in result.stdout


def test_serial_explicit_port_is_reused_by_sequential_lanes(tmp_path: Path) -> None:
    """Serial lanes may intentionally share the caller-selected host port."""
    result = _run(tmp_path, _QS_E2E_PARALLEL="0", _QS_E2E_APP_PORT="43123")

    assert result.returncode == 0, result.stdout + result.stderr
    assert _lane_ports(result) == {"core": "43123", "cli": "43123"}


def test_serial_retained_lanes_keep_distinct_endpoints(tmp_path: Path) -> None:
    """Retained serial lanes must not share endpoints the Core stack keeps bound."""
    result = _run(
        tmp_path,
        "--no-cleanup",
        _QS_E2E_PARALLEL="0",
        _QS_E2E_APP_PORT="43123",
        _QS_E2E_FRONTEND_PORT="45173",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    app_ports = _lane_ports(result)
    frontend_ports = _lane_ports(result, "Frontend")
    assert app_ports["core"] == "43123"
    assert frontend_ports["core"] == "45173"
    assert app_ports["cli"] != "43123"
    assert frontend_ports["cli"] != "45173"
    assert len({*app_ports.values(), *frontend_ports.values()}) == 4


def test_memory_guard_falls_back_to_serial_when_headroom_is_low(tmp_path: Path) -> None:
    """Low resting RAM headroom downshifts lanes and xdist workers to serial."""
    # Re-enable the guard (the fake env disables it) and set an unsatisfiable
    # available-RAM floor so the preflight always trips on any host.
    result = _run(
        tmp_path,
        _QS_E2E_NO_MEMORY_GUARD="0",
        _QS_E2E_MIN_AVAIL_MB="999999999",
        _QS_E2E_XDIST_WORKERS="4",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert _max_active(_events(tmp_path)) == 1
    assert "Lane mode: serial" in result.stdout
    assert "Xdist: serial" in result.stdout
    calls = [event for event in _events(tmp_path) if event.startswith("CALL|")]
    assert all(" -n 0" in event for event in calls)
    assert all("--dist" not in event for event in calls)
    assert "Low memory headroom" in result.stderr
    assert "pytest will run serially in each lane" in result.stderr


def test_memory_guard_can_be_disabled(tmp_path: Path) -> None:
    """The opt-out keeps lanes concurrent and preserves explicit xdist workers."""
    result = _run(
        tmp_path,
        _QS_E2E_NO_MEMORY_GUARD="1",
        _QS_E2E_MIN_AVAIL_MB="999999999",
        _QS_E2E_XDIST_WORKERS="4",
        FAKE_E2E_WAIT_FOR_PEER="1",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert _max_active(_events(tmp_path)) == 2
    assert "Xdist: 4 per lane" in result.stdout
    calls = [event for event in _events(tmp_path) if event.startswith("CALL|")]
    assert all(" -n 4 " in event for event in calls)
    assert all("--dist loadscope" in event for event in calls)
    assert "Low memory headroom" not in result.stderr


def test_browser_setup_failure_only_warns_by_default(tmp_path: Path) -> None:
    result = _run(tmp_path, FAKE_E2E_PLAYWRIGHT_INSTALL_FAIL="1")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Continuing anyway..." in result.stdout
    assert "LAUNCH_CHECK" not in _events(tmp_path)


@pytest.mark.parametrize(
    ("failure", "message"),
    (
        ("FAKE_E2E_PLAYWRIGHT_INSTALL_FAIL", "Playwright browser installation failed"),
        ("FAKE_E2E_CHROMIUM_FAIL", "Chromium cannot launch"),
    ),
)
def test_required_browser_fails_before_any_lane(tmp_path: Path, failure: str, message: str) -> None:
    """Under _QS_REQUIRE_BROWSER=1 (make ci-github) browser setup must work."""
    result = _run(tmp_path, _QS_REQUIRE_BROWSER="1", **{failure: "1"})

    assert result.returncode != 0
    assert message in result.stderr
    events_log = tmp_path / "events.log"
    events = events_log.read_text(encoding="utf-8").splitlines() if events_log.exists() else []
    assert not any(event.startswith("START") for event in events)


def test_required_browser_runs_the_launch_check_then_the_lanes(tmp_path: Path) -> None:
    result = _run(tmp_path, _QS_REQUIRE_BROWSER="1")

    assert result.returncode == 0, result.stdout + result.stderr
    events = _events(tmp_path)
    assert events[0] == "LAUNCH_CHECK"
    assert any(event.startswith("START") for event in events)


def test_cli_only_failure_is_attributed_and_nonzero(tmp_path: Path) -> None:
    """A CLI failure cannot be hidden by a successful Core lane."""
    result = _run(tmp_path, failure="cli")

    assert result.returncode != 0
    assert "[Core] ✓ Core E2E tests passed" in result.stdout
    assert "[CLI] ✗ CLI E2E tests failed" in result.stdout
    assert "E2E failure attribution:" in result.stdout
    assert "✗ CLI E2E tests (exit 1)" in result.stdout
    assert "All E2E Tests Passed" not in result.stdout


@pytest.mark.parametrize(
    ("signal_number", "exit_code"),
    ((signal.SIGTERM, 143), (signal.SIGINT, 130), (signal.SIGHUP, 129)),
)
def test_signal_stops_both_lane_workers_and_cleans_up(
    tmp_path: Path, signal_number: signal.Signals, exit_code: int
) -> None:
    """Parent signals stop lanes and every lane performs its own cleanup."""
    environment = _fake_environment(tmp_path)
    environment["FAKE_E2E_DELAY"] = "10"
    process = subprocess.Popen(
        [str(SCRIPT)],
        cwd=SCRIPT.parents[1],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if (tmp_path / "events.log").exists() and sum(
                event.startswith("START|") for event in _events(tmp_path)
            ) == 2:
                break
            time.sleep(0.05)
        assert sum(event.startswith("START|") for event in _events(tmp_path)) == 2
        process.send_signal(signal_number)
        stdout, stderr = process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    assert process.returncode == exit_code, (stdout, stderr)
    assert "terminating worker subprocesses" in stderr
    for event in _events(tmp_path):
        if event.startswith("START|"):
            pid = int(event.rsplit("|", 1)[1])
            with subprocess.Popen(["kill", "-0", str(pid)]) as probe:
                assert probe.wait() != 0, f"lane worker {pid} was left running"
    docker_events = (tmp_path / "docker.log").read_text(encoding="utf-8").splitlines()
    assert not any("compose" in event and " down " in event for event in docker_events)
    assert any("label=com.quickscale.owner=quickscale" in event for event in docker_events)
    assert not any("--remove-orphans" in event or "name=" in event for event in docker_events)


def test_signal_after_core_lane_completes_only_targets_active_lane(tmp_path: Path) -> None:
    """A completed lane is not signal-visible while the other lane joins."""
    environment = _fake_environment(tmp_path)
    environment["FAKE_E2E_DELAY_CORE"] = "0.05"
    environment["FAKE_E2E_DELAY_CLI"] = "10"
    process = subprocess.Popen(
        [str(SCRIPT)],
        cwd=SCRIPT.parents[1],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if (tmp_path / "events.log").exists() and any(
                event.startswith("END|core|") for event in _events(tmp_path)
            ):
                break
            time.sleep(0.05)
        assert any(event.startswith("END|core|") for event in _events(tmp_path))
        process.send_signal(signal.SIGTERM)
        stdout, stderr = process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    assert process.returncode == 143, (stdout, stderr)
    events = _events(tmp_path)
    assert any(event.startswith("SIGNAL|cli|") for event in events)
    assert not any(event.startswith("SIGNAL|core|") for event in events)


def test_two_scope_cleanup_isolates_tagged_images(tmp_path: Path) -> None:
    """Cleaning one exact scope leaves another and foreign images untouched."""
    state = tmp_path / "images.state"
    state.write_text(
        "image-a|quickscale|e2e|scope-a|scope-a|sa142|1\n"
        "image-b|quickscale|e2e|scope-b|scope-b|sa142|1\n"
        "foreign|other-owner|e2e|scope-b|scope-b|foreign|1\n",
        encoding="utf-8",
    )
    scope_b_dir = tmp_path / "scope-b"
    scope_b_dir.mkdir()
    result_b = _run(
        scope_b_dir,
        "--cleanup-scope",
        "scope-b",
        FAKE_E2E_IMAGE_STATE=str(state),
        QS_BACKEND_IMAGE_DIGEST="foreign-digest",
    )

    assert result_b.returncode == 0, result_b.stdout + result_b.stderr
    assert state.read_text(encoding="utf-8"), "fake image state unexpectedly vanished"
    remaining_after_b = state.read_text(encoding="utf-8").splitlines()
    assert remaining_after_b == [
        "image-a|quickscale|e2e|scope-a|scope-a|sa142|1",
        "foreign|other-owner|e2e|scope-b|scope-b|foreign|1",
    ]
    docker_events = (scope_b_dir / "docker.log").read_text(encoding="utf-8").splitlines()
    image_list_events = [event for event in docker_events if "image ls -aq" in event]
    assert image_list_events
    assert all(
        "label=com.quickscale.owner=quickscale" in event
        and "label=com.quickscale.lifecycle=e2e" in event
        and "label=com.quickscale.scope=scope-b" in event
        and "dangling=false" in event
        and "label!=com.quickscale.image-contract=sa142" not in event
        for event in image_list_events
    )
    assert not any("label=com.quickscale.image-digest=" in event for event in docker_events)
    assert any("image inspect" in event and "image-b" in event for event in docker_events)
    assert any("image rm image-b" in event for event in docker_events)
    assert not any("image-a" in event and "image rm" in event for event in docker_events)
    inspect_index = next(
        index
        for index, event in enumerate(docker_events)
        if "image inspect" in event and "image-b" in event
    )
    remove_index = next(
        index for index, event in enumerate(docker_events) if "image rm image-b" in event
    )
    assert inspect_index < remove_index

    scope_a_dir = tmp_path / "scope-a"
    scope_a_dir.mkdir()
    result_a = _run(
        scope_a_dir,
        "--cleanup-scope",
        "scope-a",
        FAKE_E2E_IMAGE_STATE=str(state),
    )
    assert result_a.returncode == 0, result_a.stdout + result_a.stderr
    assert state.read_text(encoding="utf-8").splitlines() == [
        "foreign|other-owner|e2e|scope-b|scope-b|foreign|1",
    ]


def test_cleanup_refuses_image_label_mismatch(tmp_path: Path) -> None:
    """A filter hit with changed labels is never deleted."""
    state = tmp_path / "images.state"
    original = "mismatch|quickscale|e2e|scope-a|scope-other|sa142|1"
    state.write_text(original + "\n", encoding="utf-8")
    mismatch_dir = tmp_path / "mismatch"
    mismatch_dir.mkdir()

    result = _run(
        mismatch_dir,
        "--cleanup-scope",
        "scope-a",
        FAKE_E2E_IMAGE_STATE=str(state),
    )

    assert result.returncode != 0
    assert "failed label reinspection" in result.stderr
    assert state.read_text(encoding="utf-8").splitlines() == [original]


def test_cleanup_scope_bypasses_frontend_port_collision(tmp_path: Path) -> None:
    """Exact-scope cleanup runs even when the pinned frontend port collides."""
    cleanup_dir = tmp_path / "cleanup"
    cleanup_dir.mkdir()

    result = _run(
        cleanup_dir,
        "--cleanup-scope",
        "scope-a",
        QS_FRONTEND_HOST_PORT="43123",
        _QS_E2E_APP_PORT="43123",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "QS_FRONTEND_HOST_PORT must differ" not in result.stderr
    assert "Cleaning labelled E2E resources in scope scope-a" in result.stdout


def test_cleanup_scope_bypasses_frontend_port_validation(tmp_path: Path) -> None:
    """Exact-scope cleanup runs even when the pinned frontend port is invalid."""
    cleanup_dir = tmp_path / "cleanup"
    cleanup_dir.mkdir()

    result = _run(
        cleanup_dir,
        "--cleanup-scope",
        "scope-a",
        QS_FRONTEND_HOST_PORT="badvalue",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Cleaning labelled E2E resources in scope scope-a" in result.stdout


# ── _QS_E2E_XDIST_WORKERS (Phase 2) ──────────────────────────────────────


def test_xdist_default_resolves(tmp_path: Path) -> None:
    """The default _QS_E2E_XDIST_WORKERS heuristic resolves and banners correctly."""
    result = _run(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    xdist_lines = [line for line in result.stdout.splitlines() if "Xdist:" in line]
    assert len(xdist_lines) == 1
    xdist_line = xdist_lines[0]

    events = _events(tmp_path)
    calls = [e for e in events if e.startswith("CALL|")]
    assert len(calls) == 2

    if "serial" in xdist_line:
        assert all(" -n 0" in c for c in calls)
        assert all("--dist" not in c for c in calls)
    else:
        assert "per lane" in xdist_line
        assert all(" -n " in c for c in calls)
        assert all("--dist loadscope" in c for c in calls)


def test_xdist_serial_when_zero(tmp_path: Path) -> None:
    """_QS_E2E_XDIST_WORKERS=0 runs with -n 0 and no --dist on every lane."""
    result = _run(tmp_path, _QS_E2E_XDIST_WORKERS="0")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Xdist: serial" in result.stdout
    events = _events(tmp_path)
    calls = [e for e in events if e.startswith("CALL|")]
    assert all(" -n 0" in c for c in calls)
    assert all("--dist" not in c for c in calls)


def test_xdist_serial_when_one(tmp_path: Path) -> None:
    """_QS_E2E_XDIST_WORKERS=1 also runs with -n 0 and no --dist on every lane."""
    result = _run(tmp_path, _QS_E2E_XDIST_WORKERS="1")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Xdist: serial" in result.stdout
    events = _events(tmp_path)
    calls = [e for e in events if e.startswith("CALL|")]
    assert all(" -n 0" in c for c in calls)
    assert all("--dist" not in c for c in calls)


def test_xdist_explicit_workers(tmp_path: Path) -> None:
    """_QS_E2E_XDIST_WORKERS=4 adds -n 4 --dist loadscope to each lane."""
    result = _run(tmp_path, _QS_E2E_XDIST_WORKERS="4")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Xdist: 4 per lane" in result.stdout
    assert "total 8 across 2 lanes" in result.stdout
    events = _events(tmp_path)
    calls = [e for e in events if e.startswith("CALL|")]
    for call in calls:
        assert " -n 4 " in call
        assert "--dist loadscope" in call


def test_xdist_malformed_non_numeric(tmp_path: Path) -> None:
    """A non-numeric _QS_E2E_XDIST_WORKERS fails early."""
    result = _run(tmp_path, _QS_E2E_XDIST_WORKERS="abc")

    assert result.returncode != 0
    assert "must be a non-negative integer" in result.stderr


def test_xdist_malformed_negative(tmp_path: Path) -> None:
    """A negative _QS_E2E_XDIST_WORKERS fails early."""
    result = _run(tmp_path, _QS_E2E_XDIST_WORKERS="-1")

    assert result.returncode != 0
    assert "must be a non-negative integer" in result.stderr


@pytest.mark.parametrize(("value", "expected"), [("010", "10"), ("08", "8")], ids=["ten", "eight"])
def test_xdist_zero_padded_worker_count_normalizes(
    tmp_path: Path, value: str, expected: str
) -> None:
    """A leading zero is decimal, matching pytest, not Bash octal."""
    result = _run(tmp_path, _QS_E2E_XDIST_WORKERS=value)

    assert result.returncode == 0, result.stdout + result.stderr
    calls = [e for e in _events(tmp_path) if e.startswith("CALL|")]
    assert all(f" -n {expected} " in c for c in calls)
    ports = [json.loads(e.split("|", 2)[2]) for e in _events(tmp_path) if e.startswith("PORTS|")]
    assert all(f"_QS_E2E_APP_PORT_GW{int(expected) - 1}" in p for p in ports)


def test_forwarded_focus_and_ambient_addopts_are_bounded(tmp_path: Path) -> None:
    """Only -k forwards; ambient addopts cannot change the lane."""
    result = _run(
        tmp_path,
        "-k",
        "smoke",
        PYTEST_ADDOPTS='--durations=0 -m "not e2e" --maxfail=0',
    )

    assert result.returncode == 0, result.stdout + result.stderr
    calls = [e for e in _events(tmp_path) if e.startswith("CALL|")]
    for call in calls:
        assert " -k smoke" in call
        assert "--durations=0" not in call
        assert "not e2e" not in call
        assert "--maxfail=0" not in call
        assert call.endswith("-m e2e")


def test_focused_run_skips_a_lane_with_no_matching_tests(tmp_path: Path) -> None:
    """A -k focus that matches one lane leaves the other lane green and skipped."""
    result = _run(tmp_path, "-k", "smoke", FAKE_E2E_NO_TESTS="core")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "[Core] No tests matched the -k focus in this lane" in result.stdout
    assert "[CLI] ✓ CLI E2E tests passed" in result.stdout
    assert "All E2E Tests Passed" in result.stdout


def test_focused_run_fails_when_no_lane_matches(tmp_path: Path) -> None:
    """A focus that matches neither lane fails instead of passing an empty run."""
    result = _run(tmp_path, "-k", "smoke", FAKE_E2E_NO_TESTS="core cli")

    assert result.returncode != 0
    assert "no E2E test matched the -k focus in either lane" in result.stderr
    assert "All E2E Tests Passed" not in result.stdout


def test_unfocused_lane_with_no_tests_still_fails(tmp_path: Path) -> None:
    """Without a -k focus, pytest's no-tests exit stays a lane failure."""
    result = _run(tmp_path, FAKE_E2E_NO_TESTS="core")

    assert result.returncode != 0
    assert "[Core] ✗ Core E2E tests failed" in result.stdout
    assert "All E2E Tests Passed" not in result.stdout


def test_focused_run_fails_when_a_lane_exits_no_tests_after_a_nonempty_collection(
    tmp_path: Path,
) -> None:
    """A run-time no-tests exit after a non-empty collection is a failure."""
    result = _run(tmp_path, "-k", "smoke", FAKE_E2E_CRASH="cli")

    assert result.returncode != 0
    assert "[CLI] ✗ CLI E2E tests failed" in result.stdout
    assert "All E2E Tests Passed" not in result.stdout
    collect_events = [e for e in _events(tmp_path) if e.startswith("COLLECT|")]
    assert {e.split("|")[1] for e in collect_events} == {"core", "cli"}


@pytest.mark.parametrize(
    ("tests_path", "pythonpath_parts", "expression", "expected"),
    [
        pytest.param(
            "quickscale_cli/tests",
            ("quickscale_cli", "quickscale_cli/src"),
            "TestDevelopmentWorkflowCommandsE2E",
            [
                "tests/test_e2e_development_workflow.py::"
                "TestDevelopmentWorkflowCommandsE2E::test_up_reconciles_own_running_backend",
                "tests/test_e2e_development_workflow.py::"
                "TestDevelopmentWorkflowCommandsE2E::test_full_development_workflow",
                "tests/test_e2e_development_workflow.py::"
                "TestDevelopmentWorkflowCommandsE2E::test_logs_with_options",
                "tests/test_e2e_development_workflow.py::"
                "TestDevelopmentWorkflowCommandsE2E::test_down_with_volumes",
                "tests/test_e2e_development_workflow.py::"
                "TestDevelopmentWorkflowCommandsE2E::"
                "test_manage_command_no_args_reports_stopped_stack",
            ],
            id="cli-workflow-class",
        ),
        pytest.param(
            "quickscale_core/tests",
            ("", "quickscale_core", "quickscale_core/src"),
            "test_generated_playwright_checks_pass_fresh_and_fail_on_seeded_faults",
            [
                "tests/test_generated_e2e_harness.py::"
                "test_generated_playwright_checks_pass_fresh_and_fail_on_seeded_faults",
            ],
            id="core-harness-test",
        ),
    ],
)
def test_focus_keyword_selects_real_lane_collection(
    tests_path: str,
    pythonpath_parts: tuple[str, ...],
    expression: str,
    expected: list[str],
) -> None:
    """The supported -k focus is proven against each lane's real collection."""
    lane_root = REPO_ROOT / tests_path.split("/", 1)[0]
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        str(REPO_ROOT / part) if part else str(REPO_ROOT) for part in pythonpath_parts
    )
    environment.pop("PYTEST_ADDOPTS", None)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(REPO_ROOT / tests_path),
            f"--rootdir={lane_root}",
            "-o",
            "addopts=",
            "--collect-only",
            "-q",
            "-p",
            "no:cacheprovider",
            "-k",
            expression,
            "-m",
            "e2e",
        ],
        cwd=REPO_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    selected = [
        line.strip()
        for line in result.stdout.splitlines()
        if "::" in line and not line.startswith(" ")
    ]
    assert selected == expected


def test_runner_collection_argv_selects_real_lane_tests(tmp_path: Path) -> None:
    """The runner's own collection command delegates to real pytest per lane."""
    result = _run(
        tmp_path,
        "-k",
        "TestDevelopmentWorkflowCommandsE2E",
        FAKE_E2E_REAL_COLLECTION="1",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "[Core] No tests matched the -k focus in this lane" in result.stdout
    assert "[CLI] ✓ CLI E2E tests passed" in result.stdout


def _relative_temp_base(tmp_path: Path) -> tuple[Path, Path]:
    base = tmp_path / "relative-tmp"
    base.mkdir()
    sentinel = base / "keep.txt"
    sentinel.write_text("keep\n", encoding="utf-8")
    return base, sentinel


def test_retained_port_lock_path_is_absolute_under_a_relative_tmpdir(
    tmp_path: Path,
) -> None:
    """A relative TMPDIR still yields an absolute runner-owned lock path."""
    base, sentinel = _relative_temp_base(tmp_path)
    result = _run(tmp_path, TMPDIR=os.path.relpath(base, REPO_ROOT))

    assert result.returncode == 0, result.stdout + result.stderr
    lock_paths = [
        event.split("|", 2)[2] for event in _events(tmp_path) if event.startswith("LOCK|")
    ]
    assert len(lock_paths) == 2
    for path in lock_paths:
        assert os.path.isabs(path)
        assert os.path.realpath(path).startswith(os.path.realpath(base) + os.sep)
    # The EXIT trap removes only the runner's mktemp directory.
    assert sentinel.read_text(encoding="utf-8") == "keep\n"
    assert not [entry for entry in base.iterdir() if entry.name.startswith("tmp.")]


def test_early_failure_cleanup_removes_only_the_run_temp_directory(
    tmp_path: Path,
) -> None:
    """A failure after the temp allocation still leaves the base intact."""
    base, sentinel = _relative_temp_base(tmp_path)
    result = _run(
        tmp_path,
        TMPDIR=os.path.relpath(base, REPO_ROOT),
        FAKE_E2E_DOCKER_INFO_FAIL="1",
    )

    assert result.returncode != 0
    assert "Docker is not running" in result.stdout
    assert sentinel.read_text(encoding="utf-8") == "keep\n"
    assert not [entry for entry in base.iterdir() if entry.name.startswith("tmp.")]


def test_relative_invocation_keeps_the_retained_lock_usable(tmp_path: Path) -> None:
    """The Make-style relative invocation yields a lock the lane can open."""
    base, sentinel = _relative_temp_base(tmp_path)
    result = _run(
        tmp_path,
        "--no-cleanup",
        TMPDIR=os.path.relpath(base, REPO_ROOT),
        FAKE_E2E_OPEN_LOCK="1",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    lock_open = [event.split("|") for event in _events(tmp_path) if event.startswith("LOCKOPEN|")]
    assert {fields[1] for fields in lock_open} == {"core", "cli"}
    assert all(fields[2] == "1" for fields in lock_open)
    assert sentinel.read_text(encoding="utf-8") == "keep\n"
    assert not [entry for entry in base.iterdir() if entry.name.startswith("tmp.")]


def test_parallel_lanes_disable_worker_restarts(tmp_path: Path) -> None:
    """A crashed worker stops the lane instead of taking an unallocated id."""
    result = _run(tmp_path, _QS_E2E_XDIST_WORKERS="2")

    assert result.returncode == 0, result.stdout + result.stderr
    calls = [e for e in _events(tmp_path) if e.startswith("CALL|")]
    assert all("--max-worker-restart=0" in call for call in calls)
