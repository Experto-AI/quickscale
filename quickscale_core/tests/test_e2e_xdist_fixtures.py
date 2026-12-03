"""Tests for the ``docker_compose_project_name`` xdist-isolation fixture.

These tests exercise ``_build_docker_compose_project_name()`` directly
(the pure helper behind the session-scoped fixture) so they are
deterministic and need no Docker daemon.
"""

import os
import re
import shutil
import subprocess
import sys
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

    def test_isolation_creates_the_cache_directory(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """The helper creates and exports a directory for this session."""
        # Record the variable first so monkeypatch restores it even though
        # the helper under test exports it directly.
        monkeypatch.setenv("POETRY_CACHE_DIR", "unset-by-test")
        monkeypatch.delenv("POETRY_CACHE_DIR")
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

    def test_session_fixture_removes_the_cache_at_teardown(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """The session fixture exports the cache and removes it at session end."""
        # Record the variable first so monkeypatch restores it even though
        # the helper under test exports it directly.
        monkeypatch.setenv("POETRY_CACHE_DIR", "unset-by-test")
        monkeypatch.delenv("POETRY_CACHE_DIR")
        monkeypatch.setenv("_QS_E2E_POETRY_CACHE_BASE", str(tmp_path))
        monkeypatch.setenv("_QS_E2E_RUN_SCOPE", "run")
        monkeypatch.setenv("_QS_E2E_LANE", "core")
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw3")
        session = _CONFTEST.isolated_poetry_cache.__wrapped__()
        next(session)
        cache_dir = tmp_path / "qs-poetry-cache-run-core-gw3"
        assert os.environ["POETRY_CACHE_DIR"] == str(cache_dir)
        (cache_dir / "entry").write_text("cache", encoding="utf-8")
        with pytest.raises(StopIteration):
            next(session)
        assert not cache_dir.exists()


class TestPoetryHelpers:
    """Generated-project Poetry commands are bounded and keep both streams."""

    def test_helpers_pin_argv_cwd_env_and_timeouts(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """The helpers keep the literal argv, project cwd, env and deadlines."""
        calls: list[tuple[list[str], dict[str, object]]] = []

        def fake_run(
            command: list[str], **kwargs: object
        ) -> subprocess.CompletedProcess[str]:
            calls.append((list(command), kwargs))
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        monkeypatch.setattr(_E2E_POETRY.subprocess, "run", fake_run)
        env = {"POETRY_VIRTUALENVS_IN_PROJECT": "true"}
        _E2E_POETRY.run_poetry_lock(tmp_path, env=env)
        _E2E_POETRY.run_poetry_install(tmp_path, env=env)

        assert [command for command, _ in calls] == [
            ["poetry", "lock"],
            ["poetry", "install", "--no-interaction"],
        ]
        assert [kwargs["timeout"] for _, kwargs in calls] == [300, 600]
        for _, kwargs in calls:
            assert kwargs["cwd"] == tmp_path
            assert kwargs["env"] == env
            assert kwargs["capture_output"] is True
            assert kwargs["stdin"] is subprocess.DEVNULL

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

        result = _E2E_POETRY.run_poetry_install(tmp_path, timeout=1)

        assert result.returncode == _E2E_POETRY.POETRY_TIMEOUT_EXIT_CODE == 124
        assert result.args == ["poetry", "install", "--no-interaction"]
        assert "stdout-marker" in result.stdout
        assert "stderr-marker" in result.stderr
        assert "poetry install timed out after 1 s" in result.stderr
