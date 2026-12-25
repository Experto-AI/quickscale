"""Behavioural tests for scripts/run_unit_sections.sh, `make test-unit`'s fan-out."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

_LAUNCHER = Path(__file__).resolve().parent / "run_unit_sections.sh"

# The fake interpreter records the section's pytest arguments, its
# COVERAGE_FILE and its start/end events.  FAKE_WAIT_FOR gates a section on
# another section's start marker (only satisfiable when both run at once),
# FAKE_SLEEP keeps every section alive so a signal can reach it, and FAKE_FAIL
# lists the sections that exit nonzero.
_FAKE_PYTHON = textwrap.dedent(
    """\
    #!/usr/bin/env bash
    set -u
    tests_dir="$3"
    section="$(basename "$(dirname "$tests_dir")")"
    printf '%s|%s\\n' "$section" "$*" >> "$FAKE_ARGS"
    printf '%s|%s\\n' "$section" "${COVERAGE_FILE:-unset}" >> "$FAKE_COVERAGE"
    echo "start $section $$" >> "$FAKE_EVENTS"
    printf 'fake/%s/tests/test_example.py::test_running\\n' "$section" \
        > "$_QS_UNIT_PROGRESS_DIR/active_gw0"
    echo "started test in $section"
    : > "$FAKE_DIR/started_$section"
    for wait_spec in ${FAKE_WAIT_FOR:-}; do
        waiter="${wait_spec%%=*}"
        marker="${wait_spec#*=}"
        if [ "$waiter" = "$section" ]; then
            for _ in $(seq 1 200); do
                [ -e "$FAKE_DIR/started_$marker" ] && break
                sleep 0.05
            done
            [ -e "$FAKE_DIR/started_$marker" ] || { echo "no overlap with $marker"; exit 3; }
        fi
    done
    if [ -n "${FAKE_SLEEP:-}" ]; then
        sleep "$FAKE_SLEEP"
    fi
    if [ "${FAKE_SILENT:-}" = "$section" ]; then
        trap '' TERM
        sleep 30
    fi
    if [ "${FAKE_STOP:-}" = "$section" ]; then
        kill -STOP "$$"
    fi
    if [ "${FAKE_FINISH_ON_CORE_TERM:-}" = "1" ]; then
        if [ "$section" = core ]; then
            trap ': > "$FAKE_DIR/core_term"' TERM
            : > "$FAKE_DIR/core_armed"
            while :; do sleep 0.1; done
        fi
        if [ "$section" = cli ]; then
            : > "$FAKE_DIR/cli_armed"
            while [ ! -f "$FAKE_DIR/core_term" ]; do sleep 0.05; done
        fi
    fi
    if [ "${FAKE_DETACHED:-}" = "$section" ]; then
        setsid bash -c 'echo "$$" > "$FAKE_DIR/detached_pid"; exec sleep 30' &
        wait
    fi
    if [ "${FAKE_CHATTY:-}" = "$section" ]; then
        for _ in {1..5}; do
            echo "progress from $section"
            sleep 0.6
        done
    fi
    rm "$_QS_UNIT_PROGRESS_DIR/active_gw0"
    echo "output of $section"
    echo "end $section $$" >> "$FAKE_EVENTS"
    for failing in ${FAKE_FAIL:-}; do
        if [ "$failing" = "$section" ]; then
            echo "failure detail of $section" >&2
            exit 7
        fi
    done
    exit 0
    """
)


def _fake_python(tmp_path: Path) -> Path:
    fake = tmp_path / "fake_python"
    fake.write_text(_FAKE_PYTHON, encoding="utf-8")
    fake.chmod(0o755)
    return fake


def _environment(tmp_path: Path, **extra: str) -> dict[str, str]:
    environment = {
        key: value
        for key, value in os.environ.items()
        if key
        not in {
            "QUIET",
            "PYTHON",
            "UNIT_SECTIONS",
            "PYTEST_XDIST_WORKERS",
            "PYTEST_TIMEOUT_ARGS",
            "WS_TESTS_core",
            "WS_TESTS_cli",
            "WS_TESTS_ui",
            "CORE_UNIT_COV_ARGS",
            "CLI_UNIT_COV_ARGS",
            "UI_UNIT_COV_ARGS",
            "UNIT_FAILED_SECTIONS_FILE",
            "MAKEFLAGS",
            "MFLAGS",
            "MAKELEVEL",
            "_QS_UNIT_IDLE_SECONDS",
        }
    }
    environment.update(
        {
            "PYTHON": str(_fake_python(tmp_path)),
            "UNIT_SECTIONS": "core cli ui",
            "PYTEST_XDIST_WORKERS": "10",
            "PYTEST_TIMEOUT_ARGS": "--timeout=120 --timeout-method=thread",
            "WS_TESTS_core": "fake/core/tests",
            "WS_TESTS_cli": "fake/cli/tests",
            "WS_TESTS_ui": "fake/ui/tests",
            "CORE_UNIT_COV_ARGS": (
                "--cov=fake_core --cov-report=html:htmlcov_core --cov-fail-under=90"
            ),
            "CLI_UNIT_COV_ARGS": (
                "--cov=fake_cli --cov-report=html:htmlcov_cli --cov-fail-under=90"
            ),
            "UI_UNIT_COV_ARGS": "--cov=fake_ui --cov-report=html:htmlcov_ui",
            "UNIT_FAILED_SECTIONS_FILE": str(tmp_path / "failed-sections.log"),
            "FAKE_ARGS": str(tmp_path / "args.log"),
            "FAKE_COVERAGE": str(tmp_path / "coverage.log"),
            "FAKE_EVENTS": str(tmp_path / "events.log"),
            "FAKE_DIR": str(tmp_path),
            "TMPDIR": str(tmp_path),
        }
    )
    environment.update(extra)
    return environment


def _run(tmp_path: Path, **extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(_LAUNCHER)],
        capture_output=True,
        text=True,
        env=_environment(tmp_path, **extra),
        timeout=60,
        check=False,
    )


def _split_lines(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            section, _, payload = line.partition("|")
            entries[section] = payload
    return entries


def test_sections_run_concurrently_and_replay_in_section_order(tmp_path: Path) -> None:
    result = _run(tmp_path, FAKE_WAIT_FOR="core=cli cli=core")
    assert result.returncode == 0, result.stdout + result.stderr
    outputs = [line for line in result.stdout.splitlines() if line.startswith("output of")]
    assert outputs == ["output of core", "output of cli", "output of ui"]
    assert "✓ All 3 unit sections passed" in result.stdout


def test_every_failing_section_is_reported_and_the_rest_still_run(tmp_path: Path) -> None:
    result = _run(tmp_path, FAKE_FAIL="core ui")
    assert result.returncode == 1
    started = (tmp_path / "events.log").read_text(encoding="utf-8")
    assert all(f"start {section} " in started for section in ("core", "cli", "ui"))
    assert "failure detail of core" in result.stdout
    assert "failure detail of ui" in result.stdout
    assert "✗ 2 of 3 unit section(s) failed:" in result.stdout
    assert "core (exit 7)" in result.stdout
    assert "ui (exit 7)" in result.stdout
    assert "cli (exit" not in result.stdout
    assert (tmp_path / "failed-sections.log").read_text(encoding="utf-8").splitlines() == [
        "core",
        "ui",
    ]


def test_quiet_replays_only_failing_section_logs(tmp_path: Path) -> None:
    result = _run(tmp_path, FAKE_FAIL="cli", QUIET="1")
    assert result.returncode == 1
    assert "output of core" not in result.stdout
    assert "failure detail of cli" in result.stdout


def test_workers_are_split_and_coverage_artifacts_are_isolated(tmp_path: Path) -> None:
    result = _run(tmp_path, PYTEST_XDIST_WORKERS="10")
    assert result.returncode == 0, result.stdout + result.stderr

    arguments = _split_lines(tmp_path / "args.log")
    assert "-n 6 --dist loadfile" in arguments["core"]
    assert "-n 3 --dist loadfile" in arguments["cli"]
    assert "-n 1 --dist loadfile" in arguments["ui"]

    # The core and CLI addopts carried strict markers; the UI package never did.
    assert "--strict-markers --strict-config" in arguments["core"]
    assert "--strict-markers --strict-config" in arguments["cli"]
    assert "--strict-markers" not in arguments["ui"]
    for section in ("core", "cli", "ui"):
        assert "-o addopts=" in arguments[section]
        assert "--cov-report=html:htmlcov_" + section in arguments[section]

    coverage_files = [payload for payload in _split_lines(tmp_path / "coverage.log").values()]
    assert len(coverage_files) == 3
    assert len(set(coverage_files)) == 3
    assert all(path.startswith(str(tmp_path)) for path in coverage_files)


def test_leading_zero_worker_count_is_decimal(tmp_path: Path) -> None:
    """The make knob is decimal; bash arithmetic would read 08 as octal."""
    result = _run(tmp_path, PYTEST_XDIST_WORKERS="08")
    assert result.returncode == 0, result.stdout + result.stderr

    arguments = _split_lines(tmp_path / "args.log")
    assert "-n 4 --dist loadfile" in arguments["core"]
    assert "-n 3 --dist loadfile" in arguments["cli"]
    assert "-n 1 --dist loadfile" in arguments["ui"]


def test_temporary_directory_is_removed(tmp_path: Path) -> None:
    _run(tmp_path, FAKE_FAIL="core")
    assert not list(tmp_path.glob("quickscale-unit-sections.*"))


@pytest.mark.parametrize("idle_mode", ["FAKE_SILENT", "FAKE_STOP"])
def test_silent_section_stops_without_stopping_a_progressing_peer(
    tmp_path: Path, idle_mode: str
) -> None:
    result = _run(tmp_path, FAKE_CHATTY="core", _QS_UNIT_IDLE_SECONDS="2", **{idle_mode: "cli"})
    assert result.returncode == 1
    assert "cli (exit 124)" in result.stdout
    assert "cli stopped: no output for 2 seconds" in result.stderr
    assert "fake/cli/tests/test_example.py::test_running" in result.stderr
    (logs,) = tmp_path.glob("quickscale-unit-sections.*")
    assert "started test in cli" in (logs / "log_cli").read_text()
    assert "output of core" in (logs / "log_core").read_text()
    assert "output of core" in result.stderr
    assert (tmp_path / "failed-sections.log").read_text() == "cli\n"


def test_silent_run_reports_a_real_xdist_node(tmp_path: Path) -> None:
    tests = tmp_path / "tests"
    tests.mkdir()
    test = tests / "test_silent.py"
    test.write_text("import time\n\ndef test_sleeping():\n    time.sleep(120)\n")
    result = _run(
        tmp_path,
        PYTHON=sys.executable,
        UNIT_SECTIONS="cli ui",
        PYTEST_TIMEOUT_ARGS="",
        WS_TESTS_cli=str(test),
        WS_TESTS_ui=str(test),
        CLI_UNIT_COV_ARGS="",
        UI_UNIT_COV_ARGS="",
        _QS_UNIT_IDLE_SECONDS="12",
    )
    assert result.returncode == 1
    assert "cli stopped: no output" in result.stderr
    assert "ui stopped: no output" in result.stderr
    assert "test_silent.py::test_sleeping" in result.stderr


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ({"UNIT_SECTIONS": ""}, "UNIT_SECTIONS is required"),
        ({"UNIT_SECTIONS": "core"}, "at least two sections"),
        ({"UNIT_SECTIONS": "core nope"}, "unknown unit section 'nope'"),
        ({"PYTEST_XDIST_WORKERS": "0"}, "positive integer"),
        ({"PYTEST_XDIST_WORKERS": "auto"}, "positive integer"),
        ({"PYTEST_XDIST_WORKERS": "7"}, "at least 8 workers"),
    ],
)
def test_invalid_arguments_fail_closed(tmp_path: Path, extra: dict[str, str], message: str) -> None:
    result = _run(tmp_path, **extra)
    assert result.returncode == 2
    assert message in result.stderr


@pytest.mark.parametrize(
    ("signal_number", "expected_exit"), [(signal.SIGTERM, 143), (signal.SIGINT, 130)]
)
def test_signal_terminates_every_section_worker(
    tmp_path: Path, signal_number: int, expected_exit: int
) -> None:
    process = subprocess.Popen(
        [str(_LAUNCHER)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=_environment(tmp_path, FAKE_SLEEP="30"),
    )
    events = tmp_path / "events.log"
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if events.exists() and events.read_text(encoding="utf-8").count("start ") == 3:
            break
        time.sleep(0.05)
    worker_pids = [int(line.split()[2]) for line in events.read_text(encoding="utf-8").splitlines()]
    process.send_signal(signal_number)
    _, stderr = process.communicate(timeout=15)
    assert process.returncode == expected_exit
    deadline = time.monotonic() + 5
    alive = worker_pids
    while alive and time.monotonic() < deadline:
        alive = [pid for pid in worker_pids if Path(f"/proc/{pid}").exists()]
        time.sleep(0.05)
    assert not alive, f"section workers survived the signal: {alive}"
    (logs,) = tmp_path.glob("quickscale-unit-sections.*")
    assert str(logs) in stderr
    for section in ("core", "cli", "ui"):
        assert f"fake/{section}/tests/test_example.py::test_running" in stderr
        assert f"started test in {section}" in stderr
        assert f"started test in {section}" in (logs / f"log_{section}").read_text()


def _wait_for_marker(path: Path) -> None:
    """Wait for a test process to publish a marker before signaling the run."""
    deadline = time.monotonic() + 15
    while not path.is_file() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert path.is_file(), f"worker did not publish {path.name}"


def test_signal_reports_peer_that_finishes_during_termination(tmp_path: Path) -> None:
    process = subprocess.Popen(
        [str(_LAUNCHER)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=_environment(tmp_path, UNIT_SECTIONS="core cli", FAKE_FINISH_ON_CORE_TERM="1"),
    )
    try:
        _wait_for_marker(tmp_path / "core_armed")
        _wait_for_marker(tmp_path / "cli_armed")
        process.terminate()
        _, stderr = process.communicate(timeout=15)
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=15)

    assert process.returncode == 143
    assert "fake/cli/tests/test_example.py::test_running" in stderr


def test_signal_reaches_child_in_its_own_session(tmp_path: Path) -> None:
    process = subprocess.Popen(
        [str(_LAUNCHER)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=_environment(tmp_path, FAKE_DETACHED="cli"),
    )
    child_status = None
    try:
        pid_file = tmp_path / "detached_pid"
        _wait_for_marker(pid_file)
        pid = int(pid_file.read_text(encoding="utf-8"))
        child_status = Path(f"/proc/{pid}/stat")
        process.terminate()
        _, stderr = process.communicate(timeout=15)

        assert process.returncode == 143, stderr
        # A reparented, already-dead process can briefly await PID 1's reap.
        try:
            status = child_status.read_text()
        except FileNotFoundError:
            pass
        else:
            assert status.rsplit(")", 1)[1].split()[0] == "Z"
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=15)
        if child_status is not None and child_status.exists():
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
