"""Tests for the ``docker_compose_project_name`` xdist-isolation fixture.

These tests exercise ``_build_docker_compose_project_name()`` directly
(the pure helper behind the session-scoped fixture) so they are
deterministic and need no Docker daemon.
"""

import fcntl
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from typing import Final

import pytest

_CONFTEST_SPEC = spec_from_file_location(
    "quickscale_core_tests_conftest",
    Path(__file__).with_name("conftest.py"),
)
assert _CONFTEST_SPEC is not None
assert _CONFTEST_SPEC.loader is not None
_CONFTEST = module_from_spec(_CONFTEST_SPEC)
_CONFTEST_SPEC.loader.exec_module(_CONFTEST)
_build_docker_compose_project_name = _CONFTEST._build_docker_compose_project_name

_E2E_POETRY_SPEC = spec_from_file_location(
    "quickscale_core_tests_e2e_poetry",
    Path(__file__).with_name("e2e_poetry.py"),
)
assert _E2E_POETRY_SPEC is not None
assert _E2E_POETRY_SPEC.loader is not None
_E2E_POETRY = module_from_spec(_E2E_POETRY_SPEC)
_E2E_POETRY_SPEC.loader.exec_module(_E2E_POETRY)
_E2E_TESTS_DIR = Path(__file__).parent

_DOCKER_NAME_RE: Final = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


class TestDockerComposeProjectName:
    """Deterministic unit tests for project-name construction."""

    # ------------------------------------------------------------------
    # Base / no-xdist behaviour
    # ------------------------------------------------------------------

    def test_no_xdist_returns_base(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Without PYTEST_XDIST_WORKER the helper returns the base unchanged."""
        monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)
        monkeypatch.setenv("_QS_E2E_COMPOSE_PROJECT_NAME", "my-lane")
        assert _build_docker_compose_project_name() == "my-lane"

    def test_fallback_when_env_not_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """When neither env var is set, the default ``qscaletest`` is used."""
        monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)
        monkeypatch.delenv("_QS_E2E_COMPOSE_PROJECT_NAME", raising=False)
        name = _build_docker_compose_project_name()
        assert name == "qscaletest"
        assert _DOCKER_NAME_RE.match(name)

    # ------------------------------------------------------------------
    # xdist worker differentiation
    # ------------------------------------------------------------------

    def test_xdist_worker_appends_suffix(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """With PYTEST_XDIST_WORKER=gw0 the result appends ``-gw0``."""
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
        monkeypatch.setenv("_QS_E2E_COMPOSE_PROJECT_NAME", "my-lane")
        assert _build_docker_compose_project_name() == "my-lane-gw0"

    def test_xdist_worker_no_base_prefix(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """With only PYTEST_XDIST_WORKER set, fallback base gets the suffix."""
        monkeypatch.delenv("_QS_E2E_COMPOSE_PROJECT_NAME", raising=False)
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
        assert _build_docker_compose_project_name() == "qscaletest-gw0"

    def test_different_workers_produce_unique_names(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """gw0 and gw1 yield different, correctly-suffixed names."""
        monkeypatch.setenv("_QS_E2E_COMPOSE_PROJECT_NAME", "ci-lane")
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
        name0 = _build_docker_compose_project_name()
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw1")
        name1 = _build_docker_compose_project_name()
        assert name0 != name1
        assert name0 == "ci-lane-gw0"
        assert name1 == "ci-lane-gw1"

    # ------------------------------------------------------------------
    # Docker name validity
    # ------------------------------------------------------------------

    @pytest.mark.parametrize(
        "compose_env, worker_env, expected",
        [
            pytest.param(None, None, "qscaletest", id="fallback-no-worker"),
            pytest.param("simple", None, "simple", id="explicit-no-worker"),
            pytest.param("ci-pr-42", None, "ci-pr-42", id="lane-prefix-no-worker"),
            pytest.param(None, "gw0", "qscaletest-gw0", id="fallback-gw0"),
            pytest.param("simple", "gw0", "simple-gw0", id="explicit-gw0"),
            pytest.param("simple", "gw1", "simple-gw1", id="explicit-gw1"),
            pytest.param("ci-pr-42", "gw0", "ci-pr-42-gw0", id="lane-prefix-gw0"),
            pytest.param("ci-pr-42", "gw1", "ci-pr-42-gw1", id="lane-prefix-gw1"),
            pytest.param("ci-pr-42", "gw12", "ci-pr-42-gw12", id="multi-digit-worker"),
        ],
    )
    def test_all_outputs_satisfy_docker_name_regex(
        self,
        monkeypatch: pytest.MonkeyPatch,
        compose_env: str | None,
        worker_env: str | None,
        expected: str,
    ) -> None:
        """Every produced name matches ``^[a-z0-9][a-z0-9_-]*$``."""
        if compose_env is not None:
            monkeypatch.setenv("_QS_E2E_COMPOSE_PROJECT_NAME", compose_env)
        else:
            monkeypatch.delenv("_QS_E2E_COMPOSE_PROJECT_NAME", raising=False)
        if worker_env is not None:
            monkeypatch.setenv("PYTEST_XDIST_WORKER", worker_env)
        else:
            monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)

        name = _build_docker_compose_project_name()
        assert name == expected, f"Expected {expected!r}, got {name!r}"
        assert _DOCKER_NAME_RE.match(name), (
            f"{name!r} does not match Docker project name regex"
        )

    # ------------------------------------------------------------------
    # Prefix / lane preservation
    # ------------------------------------------------------------------

    def test_preserves_lane_prefix(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The _QS_E2E_COMPOSE_PROJECT_NAME prefix is preserved verbatim."""
        monkeypatch.setenv("_QS_E2E_COMPOSE_PROJECT_NAME", "ci-pr-42")
        monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)
        assert _build_docker_compose_project_name() == "ci-pr-42"

        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
        assert _build_docker_compose_project_name() == "ci-pr-42-gw0"

    # ------------------------------------------------------------------
    # Integration-level: session fixture (lightweight smoke)
    # ------------------------------------------------------------------

    def test_docker_compose_project_name_fixture(
        self, docker_compose_project_name: str
    ) -> None:
        """The session fixture returns a non-empty, Docker-valid name."""
        assert docker_compose_project_name
        assert _DOCKER_NAME_RE.match(docker_compose_project_name)


class TestPoetryCacheIsolation:
    """The generated-project Poetry cache is unique per run, lane and worker."""

    def test_directory_names_run_lane_and_worker(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """The directory carries the run, lane and xdist worker identities."""
        monkeypatch.setenv("_QS_E2E_RUN_SCOPE", "qs-e2e-abc123")
        monkeypatch.setenv("_QS_E2E_LANE", "core")
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw2")
        assert _CONFTEST._poetry_cache_directory(base_dir=tmp_path) == (
            tmp_path / "qs-poetry-cache-qs-e2e-abc123-core-gw2"
        )

    def test_directory_uses_runner_cache_base(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """The runner's run-scoped base nests every lane/worker cache."""
        cache_base = tmp_path / "run"
        monkeypatch.setenv("_QS_E2E_POETRY_CACHE_BASE", str(cache_base))
        monkeypatch.setenv("_QS_E2E_RUN_SCOPE", "run-1")
        monkeypatch.setenv("_QS_E2E_LANE", "cli")
        monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)
        assert _CONFTEST._poetry_cache_directory() == (
            cache_base / "qs-poetry-cache-run-1-cli-main"
        )

    def test_directory_sanitizes_and_defaults_segments(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Unsafe characters are normalized and empty segments fall back."""
        monkeypatch.setenv("_QS_E2E_RUN_SCOPE", "QS E2E/1")
        monkeypatch.setenv("_QS_E2E_LANE", "")
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
        assert _CONFTEST._poetry_cache_directory(base_dir=tmp_path).name == (
            "qs-poetry-cache-qs_e2e_1-local-gw0"
        )

    def test_ambient_cache_dir_is_honored_outside_the_runner(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An explicit POETRY_CACHE_DIR stays the operator's choice."""
        monkeypatch.setenv("POETRY_CACHE_DIR", "/operator/cache")
        monkeypatch.delenv("_QS_E2E_POETRY_CACHE_BASE", raising=False)
        assert _CONFTEST._isolate_poetry_cache_per_worker() is None

    def test_runner_cache_base_overrides_an_ambient_cache(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """The run-scoped base still derives per-worker caches under the runner."""
        monkeypatch.setenv("POETRY_CACHE_DIR", "/operator/cache")
        monkeypatch.setenv("_QS_E2E_POETRY_CACHE_BASE", str(tmp_path))
        monkeypatch.setenv("_QS_E2E_RUN_SCOPE", "run")
        monkeypatch.setenv("_QS_E2E_LANE", "core")
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
        cache_dir = _CONFTEST._isolate_poetry_cache_per_worker()
        try:
            assert cache_dir == tmp_path / "qs-poetry-cache-run-core-gw0"
            assert os.environ["POETRY_CACHE_DIR"] == str(cache_dir)
        finally:
            if cache_dir is not None:
                shutil.rmtree(cache_dir, ignore_errors=True)

    def test_teardown_defers_while_the_run_lock_is_held(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """A live guarded command keeps its cache directory at teardown."""
        lock_path = tmp_path / "poetry.lock"
        monkeypatch.setenv("_QS_E2E_POETRY_LOCK", str(lock_path))
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        (cache_dir / "entry").write_text("cache", encoding="utf-8")

        with lock_path.open("a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                _CONFTEST._remove_poetry_cache_when_idle(cache_dir)
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        assert cache_dir.exists()

        _CONFTEST._remove_poetry_cache_when_idle(cache_dir)
        assert not cache_dir.exists()

    def test_isolation_creates_the_cache_directory(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """The helper creates and exports a directory for this session."""
        monkeypatch.delenv("POETRY_CACHE_DIR", raising=False)
        monkeypatch.setenv("_QS_E2E_POETRY_CACHE_BASE", str(tmp_path))
        monkeypatch.setenv("_QS_E2E_RUN_SCOPE", "run")
        monkeypatch.setenv("_QS_E2E_LANE", "core")
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw1")
        cache_dir = _CONFTEST._isolate_poetry_cache_per_worker()
        try:
            assert cache_dir == tmp_path / "qs-poetry-cache-run-core-gw1"
            assert cache_dir.is_dir()
            assert os.environ["POETRY_CACHE_DIR"] == str(cache_dir)
        finally:
            if cache_dir is not None:
                shutil.rmtree(cache_dir, ignore_errors=True)


class TestPoetryLock:
    """The cross-process lock serializes Poetry commands and self-heals."""

    def test_configured_path_wins(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """The runner-exported lock path is used verbatim."""
        configured = tmp_path / "run.lock"
        monkeypatch.setenv("_QS_E2E_POETRY_LOCK", str(configured))
        assert _E2E_POETRY.poetry_lock_path() == configured

    def test_fallback_path_is_stable_per_checkout(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A direct pytest run still gets one stable lock per checkout."""
        monkeypatch.delenv("_QS_E2E_POETRY_LOCK", raising=False)
        first = _E2E_POETRY.poetry_lock_path()
        second = _E2E_POETRY.poetry_lock_path()
        assert first == second
        assert first.name.startswith("qs-e2e-poetry-")
        assert first.name.endswith(".lock")

    def test_wrappers_pin_argv_and_timeouts(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """The wrappers keep the literal argv and the reviewed timeouts."""
        monkeypatch.setenv("_QS_E2E_POETRY_LOCK", str(tmp_path / "poetry.lock"))
        calls: list[tuple[list[str], int, int]] = []

        def fake_guard(
            project_path: Path,
            args: tuple[str, ...],
            *,
            env: dict[str, str] | None,
            timeout: int,
            lock_fd: int,
        ) -> subprocess.CompletedProcess[str]:
            calls.append((list(args), timeout, lock_fd))
            return subprocess.CompletedProcess(
                ["poetry", *args], 0, stdout="", stderr=""
            )

        monkeypatch.setattr(_E2E_POETRY, "_run_guarded_poetry", fake_guard)
        _E2E_POETRY.run_poetry_lock(tmp_path)
        _E2E_POETRY.run_poetry_install(tmp_path)

        assert calls[0][0] == ["lock"]
        assert calls[1][0] == ["install", "--no-interaction"]
        assert calls[0][1] == 300
        assert calls[1][1] == 600
        assert isinstance(calls[0][2], int)
        assert isinstance(calls[1][2], int)

    def test_timeout_reports_both_streams(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """A deadline returns exit 124 with the captured streams."""
        fake_bin = tmp_path / "bin"
        fake_bin.mkdir()
        fake_poetry = fake_bin / "poetry"
        fake_poetry.write_text(
            f"#!{sys.executable}\n"
            "import sys\n"
            "import time\n"
            "print('stdout-marker', flush=True)\n"
            "print('stderr-marker', file=sys.stderr, flush=True)\n"
            "time.sleep(5)\n",
            encoding="utf-8",
        )
        fake_poetry.chmod(0o755)
        monkeypatch.setenv("PATH", f"{fake_bin}{os.pathsep}{os.environ['PATH']}")
        monkeypatch.setenv("_QS_E2E_POETRY_LOCK", str(tmp_path / "poetry.lock"))

        result = _E2E_POETRY.run_poetry_install(tmp_path, timeout=1)

        assert result.returncode == 124
        assert "stdout-marker" in result.stdout
        assert "stderr-marker" in result.stderr
        assert "timed out after 1 s" in result.stderr

    def test_adapter_call_bounds_poetry_and_inherits_the_lock(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Adapter-spawned Poetry calls get the bounds and the lock descriptor."""
        monkeypatch.setenv("_QS_E2E_POETRY_LOCK", str(tmp_path / "poetry.lock"))
        guard_calls: list[tuple[list[str], int, int]] = []
        passthrough: list[list[str]] = []

        def fake_guard(
            project_path: Path,
            args: tuple[str, ...],
            *,
            env: dict[str, str] | None,
            timeout: int,
            lock_fd: int,
        ) -> subprocess.CompletedProcess[str]:
            guard_calls.append((list(args), timeout, lock_fd))
            return subprocess.CompletedProcess(
                ["poetry", *args], 0, stdout="", stderr=""
            )

        def fake_run(
            command: list[str], **kwargs: object
        ) -> subprocess.CompletedProcess[str]:
            passthrough.append(list(command))
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        monkeypatch.setattr(_E2E_POETRY, "_run_guarded_poetry", fake_guard)
        monkeypatch.setattr(subprocess, "run", fake_run)
        with _E2E_POETRY.poetry_adapter_call():
            subprocess.run(["poetry", "lock"], cwd=tmp_path)
            subprocess.run(["poetry", "install"], cwd=tmp_path)
            subprocess.run(["git", "status"], cwd=tmp_path)

        assert guard_calls[0][0] == ["lock"]
        assert guard_calls[1][0] == ["install"]
        assert guard_calls[0][1] == 300
        assert guard_calls[1][1] == 600
        assert isinstance(guard_calls[0][2], int)
        assert isinstance(guard_calls[1][2], int)
        assert passthrough == [["git", "status"]]

    def test_adapter_call_timeout_reports_both_streams(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """An adapter-spawned Poetry deadline returns exit 124 with both streams."""
        monkeypatch.setenv("_QS_E2E_POETRY_LOCK", str(tmp_path / "poetry.lock"))

        def fake_guard(
            project_path: Path,
            args: tuple[str, ...],
            *,
            env: dict[str, str] | None,
            timeout: int,
            lock_fd: int,
        ) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                ["poetry", *args],
                124,
                stdout="stdout-marker",
                stderr="timed out after 300 s\nstderr-marker",
            )

        monkeypatch.setattr(_E2E_POETRY, "_run_guarded_poetry", fake_guard)
        with _E2E_POETRY.poetry_adapter_call():
            result = subprocess.run(["poetry", "lock"], cwd=tmp_path)

        assert result.returncode == 124
        assert result.stdout == "stdout-marker"
        assert "stderr-marker" in result.stderr
        assert "timed out after 300 s" in result.stderr

    def test_admission_covers_every_permitted_worker(self) -> None:
        """The default admission window covers every lane worker's install."""
        assert (
            _E2E_POETRY.POETRY_QUEUE_TIMEOUT_SECONDS
            >= 8 * _E2E_POETRY.POETRY_INSTALL_TIMEOUT_SECONDS
        )

    def test_queue_deadline_returns_a_diagnostic(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """A queued command reports admission, not an opaque call timeout."""
        lock_path = tmp_path / "poetry.lock"
        monkeypatch.setenv("_QS_E2E_POETRY_LOCK", str(lock_path))
        monkeypatch.setenv("_QS_E2E_POETRY_QUEUE_TIMEOUT", "1")
        with lock_path.open("a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                result = _E2E_POETRY.run_poetry_lock(tmp_path)
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

        assert result.returncode == 124
        assert "did not start" in result.stderr
        assert "waiting for the E2E Poetry lock" in result.stderr

    def test_adapter_call_queue_deadline_raises(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """An adapter call is rejected at admission instead of running late."""
        lock_path = tmp_path / "poetry.lock"
        monkeypatch.setenv("_QS_E2E_POETRY_LOCK", str(lock_path))
        monkeypatch.setenv("_QS_E2E_POETRY_QUEUE_TIMEOUT", "1")
        with lock_path.open("a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                with pytest.raises(_E2E_POETRY.PoetryLockTimeout):
                    with _E2E_POETRY.poetry_adapter_call():
                        pytest.fail("the adapter body must not run")
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def test_lock_outlives_a_killed_worker_until_its_child_exits(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """A killed worker's Poetry child keeps the lock until it exits."""
        fake_bin = tmp_path / "bin"
        fake_bin.mkdir()
        state_path = tmp_path / "child-state"
        fake_poetry = fake_bin / "poetry"
        fake_poetry.write_text(
            f"#!{sys.executable}\n"
            "import pathlib\n"
            "import time\n"
            f"state = pathlib.Path({str(state_path)!r})\n"
            "state.write_text('started', encoding='utf-8')\n"
            "time.sleep(2)\n"
            "state.write_text('finished', encoding='utf-8')\n",
            encoding="utf-8",
        )
        fake_poetry.chmod(0o755)

        lock_path = tmp_path / "poetry.lock"
        monkeypatch.setenv("_QS_E2E_POETRY_LOCK", str(lock_path))
        monkeypatch.setenv("PATH", f"{fake_bin}{os.pathsep}{os.environ['PATH']}")

        worker = tmp_path / "worker.py"
        worker.write_text(
            "import pathlib\n"
            "import sys\n"
            f"sys.path.insert(0, {str(_E2E_TESTS_DIR)!r})\n"
            "from e2e_poetry import run_poetry_lock\n"
            f"run_poetry_lock(pathlib.Path({str(tmp_path)!r}))\n",
            encoding="utf-8",
        )
        process = subprocess.Popen(
            [sys.executable, str(worker)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if (
                    state_path.exists()
                    and state_path.read_text(encoding="utf-8") == "started"
                ):
                    break
                time.sleep(0.02)
            assert state_path.read_text(encoding="utf-8") == "started"
            process.kill()
            process.wait(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

        with lock_path.open("a+", encoding="utf-8") as handle:
            with pytest.raises(BlockingIOError):
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if state_path.read_text(encoding="utf-8") == "finished":
                    break
                time.sleep(0.05)
            assert state_path.read_text(encoding="utf-8") == "finished"
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def test_hung_child_deadline_survives_a_killed_worker(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """A guard terminates a hung orphan so the peer is never wedged."""
        fake_bin = tmp_path / "bin"
        fake_bin.mkdir()
        state_path = tmp_path / "child-state"
        fake_poetry = fake_bin / "poetry"
        fake_poetry.write_text(
            f"#!{sys.executable}\n"
            "import pathlib\n"
            "import time\n"
            f"state = pathlib.Path({str(state_path)!r})\n"
            "state.write_text('started', encoding='utf-8')\n"
            "time.sleep(30)\n",
            encoding="utf-8",
        )
        fake_poetry.chmod(0o755)

        lock_path = tmp_path / "poetry.lock"
        monkeypatch.setenv("_QS_E2E_POETRY_LOCK", str(lock_path))
        monkeypatch.setenv("PATH", f"{fake_bin}{os.pathsep}{os.environ['PATH']}")

        worker = tmp_path / "worker.py"
        worker.write_text(
            "import pathlib\n"
            "import sys\n"
            f"sys.path.insert(0, {str(_E2E_TESTS_DIR)!r})\n"
            "from e2e_poetry import run_poetry_install\n"
            f"run_poetry_install(pathlib.Path({str(tmp_path)!r}), timeout=1)\n",
            encoding="utf-8",
        )
        process = subprocess.Popen(
            [sys.executable, str(worker)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if (
                    state_path.exists()
                    and state_path.read_text(encoding="utf-8") == "started"
                ):
                    break
                time.sleep(0.02)
            assert state_path.read_text(encoding="utf-8") == "started"
            process.kill()
            process.wait(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

        with lock_path.open("a+", encoding="utf-8") as handle:
            with pytest.raises(BlockingIOError):
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            deadline = time.monotonic() + 10
            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise AssertionError(
                            "peer stayed blocked past the guarded deadline"
                        )
                    time.sleep(0.05)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    @pytest.mark.skipif(
        not sys.platform.startswith("linux"),
        reason="parent-death signal is Linux-only",
    )
    def test_guard_death_terminates_the_hung_child(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Killing the worker and its guard leaves no unbounded Poetry child."""
        fake_bin = tmp_path / "bin"
        fake_bin.mkdir()
        state_path = tmp_path / "child-state"
        fake_poetry = fake_bin / "poetry"
        fake_poetry.write_text(
            f"#!{sys.executable}\n"
            "import os\n"
            "import pathlib\n"
            "import time\n"
            f"pathlib.Path({str(state_path)!r}).write_text("
            "f'{os.getpid()} {os.getppid()}')\n"
            "time.sleep(30)\n",
            encoding="utf-8",
        )
        fake_poetry.chmod(0o755)

        lock_path = tmp_path / "poetry.lock"
        monkeypatch.setenv("_QS_E2E_POETRY_LOCK", str(lock_path))
        monkeypatch.setenv("PATH", f"{fake_bin}{os.pathsep}{os.environ['PATH']}")

        worker = tmp_path / "worker.py"
        worker.write_text(
            "import pathlib\n"
            "import sys\n"
            f"sys.path.insert(0, {str(_E2E_TESTS_DIR)!r})\n"
            "from e2e_poetry import run_poetry_install\n"
            f"run_poetry_install(pathlib.Path({str(tmp_path)!r}), timeout=30)\n",
            encoding="utf-8",
        )
        process = subprocess.Popen(
            [sys.executable, str(worker)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if state_path.exists():
                    break
                time.sleep(0.02)
            assert state_path.exists()
            poetry_pid, guard_pid = (
                int(value) for value in state_path.read_text(encoding="utf-8").split()
            )
            process.kill()
            process.wait(timeout=10)
            os.kill(guard_pid, signal.SIGKILL)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                os.kill(poetry_pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("Poetry child survived its guard")

        with lock_path.open("a+", encoding="utf-8") as handle:
            deadline = time.monotonic() + 10
            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise AssertionError(
                            "peer stayed blocked after the guard terminated Poetry"
                        )
                    time.sleep(0.05)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def test_worker_sigint_keeps_the_lock_until_the_child_exits(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """A worker unwind does not release the lock while Poetry is live."""
        fake_bin = tmp_path / "bin"
        fake_bin.mkdir()
        state_path = tmp_path / "child-state"
        fake_poetry = fake_bin / "poetry"
        fake_poetry.write_text(
            f"#!{sys.executable}\n"
            "import pathlib\n"
            "import time\n"
            f"state = pathlib.Path({str(state_path)!r})\n"
            "state.write_text('started', encoding='utf-8')\n"
            "time.sleep(2)\n"
            "state.write_text('finished', encoding='utf-8')\n",
            encoding="utf-8",
        )
        fake_poetry.chmod(0o755)

        lock_path = tmp_path / "poetry.lock"
        monkeypatch.setenv("_QS_E2E_POETRY_LOCK", str(lock_path))
        monkeypatch.setenv("PATH", f"{fake_bin}{os.pathsep}{os.environ['PATH']}")

        worker = tmp_path / "worker.py"
        worker.write_text(
            "import pathlib\n"
            "import sys\n"
            f"sys.path.insert(0, {str(_E2E_TESTS_DIR)!r})\n"
            "from e2e_poetry import run_poetry_install\n"
            f"run_poetry_install(pathlib.Path({str(tmp_path)!r}))\n",
            encoding="utf-8",
        )
        process = subprocess.Popen(
            [sys.executable, str(worker)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if (
                    state_path.exists()
                    and state_path.read_text(encoding="utf-8") == "started"
                ):
                    break
                time.sleep(0.02)
            assert state_path.read_text(encoding="utf-8") == "started"
            process.send_signal(signal.SIGINT)
            process.wait(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

        with lock_path.open("a+", encoding="utf-8") as handle:
            with pytest.raises(BlockingIOError):
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if state_path.read_text(encoding="utf-8") == "finished":
                    break
                time.sleep(0.05)
            assert state_path.read_text(encoding="utf-8") == "finished"
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def test_lock_serializes_across_processes(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Two processes cannot hold the run lock at the same time."""
        monkeypatch.setenv("_QS_E2E_POETRY_LOCK", str(tmp_path / "poetry.lock"))
        script = tmp_path / "holder.py"
        script.write_text(_holder_script(0.4), encoding="utf-8")

        processes = [
            subprocess.Popen(
                [sys.executable, str(script)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for _ in range(2)
        ]
        outputs = [process.communicate(timeout=30) for process in processes]
        intervals: list[tuple[float, float]] = []
        for process, (stdout, stderr) in zip(processes, outputs, strict=True):
            assert process.returncode == 0, stderr
            lines = [line.split() for line in stdout.splitlines()]
            assert [line[0] for line in lines] == ["start", "end", "done"]
            intervals.append((float(lines[0][1]), float(lines[1][1])))
        intervals.sort()
        assert intervals[1][0] >= intervals[0][1]

    def test_lock_is_released_when_the_holder_is_killed(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """A SIGKILLed holder cannot leave the next run wedged."""
        lock_path = tmp_path / "poetry.lock"
        monkeypatch.setenv("_QS_E2E_POETRY_LOCK", str(lock_path))
        script = tmp_path / "holder.py"
        script.write_text(_holder_script(60), encoding="utf-8")

        process = subprocess.Popen(
            [sys.executable, str(script)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            assert process.stdout is not None
            assert process.stdout.readline().split()[0] == "start"
            process.kill()
            process.wait(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

        with lock_path.open("a+", encoding="utf-8") as handle:
            deadline = time.monotonic() + 10
            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise AssertionError("lock was not released after SIGKILL")
                    time.sleep(0.05)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _holder_script(hold_seconds: float) -> str:
    """Return a probe that reports when it acquires and releases the lock."""
    return (
        "import sys\n"
        "import time\n"
        f"sys.path.insert(0, {str(_E2E_TESTS_DIR)!r})\n"
        "from e2e_poetry import poetry_serialization\n"
        "\n"
        "with poetry_serialization():\n"
        "    print('start', time.monotonic(), flush=True)\n"
        f"    time.sleep({hold_seconds})\n"
        "    print('end', time.monotonic(), flush=True)\n"
        "print('done', flush=True)\n"
    )
