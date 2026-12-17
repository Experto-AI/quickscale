"""Deadline controls for the backups owner-liveness probe wrapper."""

from __future__ import annotations

import subprocess
import time
from typing import Any

import pytest

from quickscale_modules_backups import persistence as persistence_module
from quickscale_modules_backups.persistence import _BackupArtifactPersistenceProvider


class _FakeClock:
    """Controllable monotonic clock shared by the wrapper and its child."""

    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _FakeProcess:
    """Fake ``Popen`` handle recording the timeout the wrapper passes."""

    def __init__(
        self,
        clock: _FakeClock,
        *,
        stdout: str,
        returncode: int,
        communicate_advance: float,
        expire: bool = False,
        error: bool = False,
    ) -> None:
        self._clock = clock
        self._stdout = stdout
        self.returncode = returncode
        self._communicate_advance = communicate_advance
        self._expire = expire
        self._error = error
        self.communicate_timeout: float | None = None
        self.communicate_input: str | None = None
        self.killed = False
        self.waited = False

    def communicate(
        self, *, input: str | None = None, timeout: float | None = None
    ) -> tuple[str, str]:
        self.communicate_timeout = timeout
        self.communicate_input = input
        self._clock.advance(self._communicate_advance)
        if self._expire:
            raise subprocess.TimeoutExpired(cmd="probe", timeout=timeout)
        if self._error:
            raise OSError("simulated pipe failure")
        return self._stdout, ""

    def kill(self) -> None:
        self.killed = True

    def wait(self) -> None:
        self.waited = True


class _FakePopenFactory:
    """Fake ``_POPEN`` binding that charges spawn time to the clock."""

    def __init__(
        self, clock: _FakeClock, process: _FakeProcess, *, spawn_advance: float
    ) -> None:
        self._clock = clock
        self._process = process
        self._spawn_advance = spawn_advance
        self.calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    def __call__(self, *args: Any, **kwargs: Any) -> _FakeProcess:
        self.calls.append((args, kwargs))
        self._clock.advance(self._spawn_advance)
        return self._process


def _install_probe_fakes(
    monkeypatch: pytest.MonkeyPatch,
    *,
    stdout: str = "true\n",
    returncode: int = 0,
    spawn_advance: float = 0.0,
    communicate_advance: float = 0.0,
    expire: bool = False,
    error: bool = False,
) -> _FakeProcess:
    clock = _FakeClock()
    process = _FakeProcess(
        clock,
        stdout=stdout,
        returncode=returncode,
        communicate_advance=communicate_advance,
        expire=expire,
        error=error,
    )
    factory = _FakePopenFactory(clock, process, spawn_advance=spawn_advance)
    monkeypatch.setattr(time, "monotonic", clock)
    monkeypatch.setattr(persistence_module, "_POPEN", factory)
    return process


def _probe() -> bool:
    return _BackupArtifactPersistenceProvider().owner_point_is_live(
        connection_settings={
            "NAME": "owning_catalog",
            "USER": "reader",
            "PASSWORD": "secret",
            "HOST": "db.example",
            "PORT": "5432",
        },
        snapshot_id="snapshot-1",
        filename=None,
        checksum_sha256=None,
    )


class TestOwnerProbeDeadline:
    def test_accepts_true_within_budget_and_passes_remaining_timeout(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Spawn time counts against the 10 seconds given to the child."""
        process = _install_probe_fakes(
            monkeypatch, spawn_advance=2.0, communicate_advance=3.0
        )

        assert _probe() is True
        assert process.communicate_timeout == pytest.approx(8.0)

    def test_rejects_true_proof_returning_after_the_deadline(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Proof arriving past 10 seconds from before spawn is rejected."""
        process = _install_probe_fakes(
            monkeypatch, spawn_advance=6.0, communicate_advance=5.0
        )

        assert _probe() is False
        assert process.communicate_timeout == pytest.approx(4.0)

    def test_rejects_true_proof_when_spawn_consumes_the_budget(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A spawn that eats the whole budget leaves no time to accept proof."""
        process = _install_probe_fakes(
            monkeypatch, spawn_advance=11.0, communicate_advance=0.0
        )

        assert _probe() is False
        assert process.communicate_timeout == 0.0

    @pytest.mark.parametrize("returncode", [1, -9])
    def test_rejects_positive_token_with_abnormal_exit(
        self, monkeypatch: pytest.MonkeyPatch, returncode: int
    ) -> None:
        """A true token followed by abnormal termination is not proof."""
        _install_probe_fakes(
            monkeypatch,
            returncode=returncode,
            spawn_advance=1.0,
            communicate_advance=1.0,
        )

        assert _probe() is False

    def test_timeout_kills_child_and_rejects_proof(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A child that does not finish in the remaining budget is killed."""
        process = _install_probe_fakes(
            monkeypatch, spawn_advance=1.0, communicate_advance=9.5, expire=True
        )

        assert _probe() is False
        assert process.killed is True
        assert process.waited is True

    def test_communicate_failure_kills_child_and_rejects_proof(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A non-timeout communicate failure still kills and reaps the child."""
        process = _install_probe_fakes(
            monkeypatch, spawn_advance=1.0, communicate_advance=1.0, error=True
        )

        assert _probe() is False
        assert process.killed is True
        assert process.waited is True
