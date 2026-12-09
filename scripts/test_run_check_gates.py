"""Behavioural tests for scripts/run_check_gates.sh, `make check`'s gate fan-out (SA604)."""

from __future__ import annotations

import os
import signal
import subprocess
import textwrap
import time
from pathlib import Path

import pytest

_LAUNCHER = Path(__file__).resolve().parent / "run_check_gates.sh"

# The fake make prints a per-target line, records each start, and behaves per
# environment: FAKE_FAIL lists failing targets, FAKE_WAIT_FOR maps a target to
# the marker another target writes (only satisfiable when both run at once),
# and FAKE_SLEEP keeps every target alive so a signal can reach it.
_FAKE_MAKE = textwrap.dedent(
    """\
    #!/usr/bin/env bash
    target="$1"
    echo "start $target $$" >> "$FAKE_EVENTS"
    : > "$FAKE_DIR/started_$target"
    for wait_spec in ${FAKE_WAIT_FOR:-}; do
        waiter="${wait_spec%%=*}"
        marker="${wait_spec#*=}"
        if [ "$waiter" = "$target" ]; then
            for _ in $(seq 1 100); do
                [ -e "$FAKE_DIR/started_$marker" ] && break
                sleep 0.05
            done
            [ -e "$FAKE_DIR/started_$marker" ] || { echo "no overlap with $marker"; exit 3; }
        fi
    done
    if [ -n "${FAKE_SLEEP:-}" ]; then
        sleep "$FAKE_SLEEP"
    fi
    echo "output of $target"
    for failing in ${FAKE_FAIL:-}; do
        if [ "$failing" = "$target" ]; then
            echo "failure detail of $target" >&2
            exit 7
        fi
    done
    exit 0
    """
)


def _fake_make(tmp_path: Path) -> Path:
    fake = tmp_path / "fake_make"
    fake.write_text(_FAKE_MAKE, encoding="utf-8")
    fake.chmod(0o755)
    return fake


def _environment(tmp_path: Path, **extra: str) -> dict[str, str]:
    environment = os.environ.copy()
    for name in ("QUIET", "MAKEFLAGS", "MFLAGS", "MAKELEVEL"):
        environment.pop(name, None)
    environment.update(
        MAKE=str(_fake_make(tmp_path)),
        FAKE_EVENTS=str(tmp_path / "events.log"),
        FAKE_DIR=str(tmp_path),
        TMPDIR=str(tmp_path),
    )
    environment.update(extra)
    return environment


def _run(tmp_path: Path, *targets: str, **extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(_LAUNCHER), *targets],
        capture_output=True,
        text=True,
        env=_environment(tmp_path, **extra),
        timeout=60,
        check=False,
    )


def test_all_gates_pass_and_logs_replay_in_argument_order(tmp_path: Path) -> None:
    result = _run(tmp_path, "gate-c", "gate-a", "gate-b")
    assert result.returncode == 0, result.stdout + result.stderr
    outputs = [line for line in result.stdout.splitlines() if line.startswith("output of")]
    assert outputs == ["output of gate-c", "output of gate-a", "output of gate-b"]
    assert "✓ All 3 repository gates passed" in result.stdout


def test_every_failing_gate_is_reported_and_the_rest_still_run(tmp_path: Path) -> None:
    result = _run(tmp_path, "gate-a", "gate-b", "gate-c", FAKE_FAIL="gate-a gate-c")
    assert result.returncode == 1
    started = (tmp_path / "events.log").read_text(encoding="utf-8")
    assert all(f"start {gate} " in started for gate in ("gate-a", "gate-b", "gate-c"))
    assert "failure detail of gate-a" in result.stdout
    assert "failure detail of gate-c" in result.stdout
    assert "✗ 2 of 3 repository gate(s) failed:" in result.stdout
    assert "  ✗ gate-a (exit 7)" in result.stdout
    assert "  ✗ gate-c (exit 7)" in result.stdout
    assert "gate-b (exit" not in result.stdout


def test_quiet_replays_only_failing_gate_logs(tmp_path: Path) -> None:
    result = _run(tmp_path, "gate-a", "gate-b", FAKE_FAIL="gate-b", QUIET="1")
    assert result.returncode == 1
    assert "output of gate-a" not in result.stdout
    assert "failure detail of gate-b" in result.stdout


def test_quiet_success_prints_nothing(tmp_path: Path) -> None:
    result = _run(tmp_path, "gate-a", "gate-b", QUIET="1")
    assert result.returncode == 0
    assert result.stdout == ""


def test_gates_run_concurrently(tmp_path: Path) -> None:
    """Each gate waits for the other's start marker: only a concurrent run passes."""
    result = _run(
        tmp_path,
        "gate-a",
        "gate-b",
        FAKE_WAIT_FOR="gate-a=gate-b gate-b=gate-a",
    )
    assert result.returncode == 0, result.stdout


def test_no_target_is_a_usage_error(tmp_path: Path) -> None:
    result = _run(tmp_path)
    assert result.returncode == 2
    assert "needs at least one gate target" in result.stderr


def test_temporary_logs_are_removed(tmp_path: Path) -> None:
    _run(tmp_path, "gate-a", FAKE_FAIL="gate-a")
    assert not list(tmp_path.glob("quickscale-check-gates.*"))


@pytest.mark.parametrize(
    ("signal_number", "expected_exit"), [(signal.SIGTERM, 143), (signal.SIGINT, 130)]
)
def test_signal_terminates_every_gate_worker(
    tmp_path: Path, signal_number: int, expected_exit: int
) -> None:
    process = subprocess.Popen(
        [str(_LAUNCHER), "gate-a", "gate-b"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=_environment(tmp_path, FAKE_SLEEP="30"),
    )
    events = tmp_path / "events.log"
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if events.exists() and events.read_text(encoding="utf-8").count("start ") == 2:
            break
        time.sleep(0.05)
    worker_pids = [int(line.split()[2]) for line in events.read_text(encoding="utf-8").splitlines()]
    process.send_signal(signal_number)
    process.communicate(timeout=15)
    assert process.returncode == expected_exit
    deadline = time.monotonic() + 5
    alive = worker_pids
    while alive and time.monotonic() < deadline:
        alive = [pid for pid in worker_pids if Path(f"/proc/{pid}").exists()]
        time.sleep(0.05)
    assert not alive, f"gate workers survived the signal: {alive}"
    assert not list(tmp_path.glob("quickscale-check-gates.*"))
