"""Tests for the core conftest's xdist-isolation fixtures and Poetry helpers.

These tests exercise the pure helpers behind the session-scoped fixtures
(the Docker Compose project name and the persistent, locked Poetry cache)
directly, so they are deterministic and need no Docker daemon or network.
"""

import fcntl
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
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
    """The generated-project Poetry cache is persistent per checkout, lane and worker."""

    @pytest.fixture
    def unset_poetry_cache_dir(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Unset POETRY_CACHE_DIR so monkeypatch restores it after the helper exports it."""
        monkeypatch.setenv("POETRY_CACHE_DIR", "unset-by-test")
        monkeypatch.delenv("POETRY_CACHE_DIR")

    @staticmethod
    def _entry(root: Path, name: str, *, age_days: float, key: str = "0" * 16) -> Path:
        """Create one cache entry whose lock was last used ``age_days`` ago."""
        cache_dir = root / key / name
        cache_dir.mkdir(parents=True)
        (cache_dir / "artifact.whl").write_text("wheel", encoding="utf-8")
        lock_path = cache_dir.with_name(f"{name}.lock")
        lock_path.write_text("", encoding="utf-8")
        used = time.time() - age_days * 24 * 60 * 60
        os.utime(lock_path, (used, used))
        return cache_dir

    def test_directory_names_checkout_lane_and_worker(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """The directory carries the checkout key, lane and xdist worker."""
        monkeypatch.setenv("_QS_E2E_RUN_SCOPE", "qs-e2e-abc123")
        monkeypatch.setenv("_QS_E2E_LANE", "core")
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw2")
        assert _CONFTEST._poetry_cache_directory(root=tmp_path) == (
            tmp_path / _CONFTEST._checkout_key() / "core-gw2"
        )

    def test_checkout_key_is_stable_and_distinct_per_checkout(self) -> None:
        """Each checkout path gets its own stable 16-hex key."""
        first = _CONFTEST._checkout_key(Path("/work/quickscale"))
        assert first == _CONFTEST._checkout_key(Path("/work/quickscale"))
        assert first != _CONFTEST._checkout_key(Path("/work/quickscale-wt-track2"))
        assert re.fullmatch(r"[0-9a-f]{16}", first)
        assert _CONFTEST._checkout_key() == _CONFTEST._checkout_key(
            Path(__file__).resolve().parents[2]
        )

    def test_directory_defaults_the_worker_outside_xdist(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """A session without an xdist worker id uses the ``main`` segment."""
        monkeypatch.setenv("_QS_E2E_LANE", "cli")
        monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)
        assert _CONFTEST._poetry_cache_directory(tmp_path) == (
            tmp_path / _CONFTEST._checkout_key() / "cli-main"
        )

    def test_directory_sanitizes_and_defaults_segments(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Unsafe characters and dots are normalized and empty segments fall back."""
        monkeypatch.setenv("_QS_E2E_LANE", "")
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "GW 0.lock")
        assert _CONFTEST._poetry_cache_directory(root=tmp_path).name == (
            "local-gw_0_lock"
        )

    def test_ambient_cache_dir_is_honored_outside_the_runner(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An explicit POETRY_CACHE_DIR stays the operator's choice."""
        monkeypatch.setenv("POETRY_CACHE_DIR", "/operator/cache")
        monkeypatch.delenv("_QS_E2E_POETRY_CACHE_BASE", raising=False)
        assert _CONFTEST._isolate_poetry_cache_per_worker() is None

    @pytest.mark.usefixtures("unset_poetry_cache_dir")
    def test_direct_xdist_session_gets_a_private_temporary_cache(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Outside the runner sessions never wait on a lock and never share a cache."""
        monkeypatch.delenv("_QS_E2E_POETRY_CACHE_BASE", raising=False)
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
        session = _CONFTEST.isolated_poetry_cache.__wrapped__()
        next(session)
        cache_dir = Path(os.environ["POETRY_CACHE_DIR"])
        # A concurrent session in another process starts without the export.
        monkeypatch.delenv("POETRY_CACHE_DIR")
        other = _CONFTEST._isolate_poetry_cache_per_worker()
        try:
            assert other is not None and other[1] is None
            assert other[0] != cache_dir
            assert cache_dir.is_dir()
            assert cache_dir.parent == Path(tempfile.gettempdir())
        finally:
            if other is not None:
                shutil.rmtree(other[0])
        with pytest.raises(StopIteration):
            next(session)
        assert not cache_dir.exists()

    @pytest.mark.usefixtures("unset_poetry_cache_dir")
    def test_runner_root_overrides_an_ambient_cache_and_holds_the_lock(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Under the runner the session exports and locks its own cache."""
        monkeypatch.setenv("_QS_E2E_POETRY_CACHE_BASE", str(tmp_path))
        monkeypatch.setenv("_QS_E2E_LANE", "core")
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
        lease = _CONFTEST._isolate_poetry_cache_per_worker()
        assert lease is not None
        cache_dir, descriptor = lease
        assert descriptor is not None
        try:
            assert cache_dir == tmp_path / _CONFTEST._checkout_key() / "core-gw0"
            assert cache_dir.is_dir()
            assert os.environ["POETRY_CACHE_DIR"] == str(cache_dir)
            probe = os.open(cache_dir.with_name("core-gw0.lock"), os.O_RDWR)
            try:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                os.close(probe)
        finally:
            os.close(descriptor)

    @pytest.mark.usefixtures("unset_poetry_cache_dir")
    def test_session_fixture_keeps_the_cache_and_releases_the_lock(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """The cache survives session end for the next run; the lock does not."""
        monkeypatch.setenv("_QS_E2E_POETRY_CACHE_BASE", str(tmp_path))
        monkeypatch.setenv("_QS_E2E_LANE", "core")
        monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw3")
        session = _CONFTEST.isolated_poetry_cache.__wrapped__()
        next(session)
        cache_dir = tmp_path / _CONFTEST._checkout_key() / "core-gw3"
        assert os.environ["POETRY_CACHE_DIR"] == str(cache_dir)
        (cache_dir / "entry").write_text("cache", encoding="utf-8")
        with pytest.raises(StopIteration):
            next(session)
        assert (cache_dir / "entry").read_text(encoding="utf-8") == "cache"
        probe = os.open(cache_dir.with_name("core-gw3.lock"), os.O_RDWR)
        try:
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(probe)

    def test_second_session_waits_for_the_first(self, tmp_path: Path) -> None:
        """Two runs from one checkout wait on the cache lock rather than share it."""
        cache_dir = tmp_path / "0" / "core-gw0"
        first = _CONFTEST._lock_poetry_cache(cache_dir)
        acquired: list[int] = []
        waiter = threading.Thread(
            target=lambda: acquired.append(_CONFTEST._lock_poetry_cache(cache_dir))
        )
        try:
            waiter.start()
            waiter.join(timeout=0.5)
            assert waiter.is_alive() and not acquired
        finally:
            os.close(first)
        waiter.join(timeout=10)
        assert not waiter.is_alive() and len(acquired) == 1
        os.close(acquired[0])

    def test_waiter_relocks_the_new_file_after_a_cleanup_unlinked_its_lock(
        self, tmp_path: Path
    ) -> None:
        """A waiter on a removed lock file locks the recreated file, not the orphan."""
        cache_dir = self._entry(tmp_path, "core-gw0", age_days=15)
        lock_path = cache_dir.with_name("core-gw0.lock")
        cleaner = os.open(lock_path, os.O_RDWR)
        fcntl.flock(cleaner, fcntl.LOCK_EX)
        acquired: list[int] = []
        waiter = threading.Thread(
            target=lambda: acquired.append(_CONFTEST._lock_poetry_cache(cache_dir))
        )
        try:
            waiter.start()
            waiter.join(timeout=0.5)
            assert waiter.is_alive() and not acquired
            # The cleanup's removal sequence, run while it holds the old lock.
            shutil.rmtree(cache_dir)
            lock_path.unlink()
        finally:
            os.close(cleaner)
        waiter.join(timeout=10)
        assert not waiter.is_alive() and len(acquired) == 1
        try:
            assert os.fstat(acquired[0]).st_ino == os.stat(lock_path).st_ino
            assert cache_dir.is_dir()
        finally:
            os.close(acquired[0])

    def test_lock_is_retaken_when_its_file_was_replaced(self, tmp_path: Path) -> None:
        """A descriptor whose lock file was unlinked no longer counts as held."""
        lock_path = tmp_path / "core-gw0.lock"
        lock_path.write_text("", encoding="utf-8")
        descriptor = os.open(lock_path, os.O_RDWR)
        try:
            assert _CONFTEST._is_locked_path(descriptor, lock_path)
            lock_path.unlink()
            assert not _CONFTEST._is_locked_path(descriptor, lock_path)
            lock_path.write_text("", encoding="utf-8")
            assert not _CONFTEST._is_locked_path(descriptor, lock_path)
        finally:
            os.close(descriptor)

    def test_cleanup_removes_only_unlocked_stale_caches(self, tmp_path: Path) -> None:
        """Stale unlocked caches go; fresh or held ones stay."""
        stale = self._entry(tmp_path, "core-gw0", age_days=15)
        fresh = self._entry(tmp_path, "core-gw1", age_days=1)
        held = self._entry(tmp_path, "core-gw2", age_days=15)
        holder = os.open(held.with_name("core-gw2.lock"), os.O_RDWR)
        fcntl.flock(holder, fcntl.LOCK_EX)
        try:
            removed = _CONFTEST._remove_stale_poetry_caches(tmp_path)
        finally:
            os.close(holder)

        assert removed == [stale]
        assert not stale.exists()
        assert not stale.with_name("core-gw0.lock").exists()
        assert (fresh / "artifact.whl").is_file()
        assert (held / "artifact.whl").is_file()

    def test_cleanup_reclaims_another_checkout_and_its_directory(
        self, tmp_path: Path
    ) -> None:
        """A deleted worktree's stale caches and emptied key directory are removed."""
        stale = self._entry(tmp_path, "core-gw0", age_days=30, key="f" * 16)
        assert _CONFTEST._remove_stale_poetry_caches(tmp_path) == [stale]
        assert not (tmp_path / ("f" * 16)).exists()

    def test_cleanup_leaves_entries_it_cannot_prove_it_owns(
        self, tmp_path: Path
    ) -> None:
        """Foreign names, lockless dirs and symlinked entries are never removed."""
        old = time.time() - 30 * 24 * 60 * 60
        foreign_dir = tmp_path / "not-a-checkout-key"
        foreign_dir.mkdir()
        (foreign_dir / "core-gw0.lock").write_text("", encoding="utf-8")
        os.utime(foreign_dir / "core-gw0.lock", (old, old))
        lockless = tmp_path / ("a" * 16) / "core-gw0"
        lockless.mkdir(parents=True)
        target = tmp_path / "outside"
        target.mkdir()
        (target / "keep").write_text("keep", encoding="utf-8")
        linked = tmp_path / ("b" * 16)
        linked.mkdir()
        (linked / "core-gw0").symlink_to(target)
        (linked / "core-gw0.lock").write_text("", encoding="utf-8")
        os.utime(linked / "core-gw0.lock", (old, old))

        aside = tmp_path / ("c" * 16)
        self._entry(tmp_path, "core-gw0", age_days=30, key="c" * 16)
        (aside / "core-gw0.removing").symlink_to(target)

        assert _CONFTEST._remove_stale_poetry_caches(tmp_path) == []
        assert (aside / "core-gw0" / "artifact.whl").is_file()
        assert (foreign_dir / "core-gw0.lock").exists()
        assert lockless.is_dir()
        assert (target / "keep").is_file()
        assert (linked / "core-gw0").is_symlink()

    def test_cleanup_finishes_an_interrupted_removal(self, tmp_path: Path) -> None:
        """A moved-aside copy left by an interrupted cleanup is removed next time."""
        stale = self._entry(tmp_path, "core-gw0", age_days=15)
        stale.rename(stale.with_name("core-gw0.removing"))

        assert _CONFTEST._remove_stale_poetry_caches(tmp_path) == [stale]
        assert not (tmp_path / ("0" * 16)).exists()

    def test_session_discards_a_moved_aside_copy_and_keeps_its_cache(
        self, tmp_path: Path
    ) -> None:
        """Reusing a cache whose old copy was being removed starts from a whole cache."""
        cache_dir = self._entry(tmp_path, "core-gw0", age_days=0)
        leftover = cache_dir.with_name("core-gw0.removing")
        leftover.mkdir()
        (leftover / "partial.whl").write_text("partial", encoding="utf-8")

        descriptor = _CONFTEST._lock_poetry_cache(cache_dir)
        os.close(descriptor)

        assert not leftover.exists()
        assert (cache_dir / "artifact.whl").is_file()

    def test_cleanup_of_a_missing_root_is_a_no_op(self, tmp_path: Path) -> None:
        """A first run has no root yet and nothing to remove."""
        assert _CONFTEST._remove_stale_poetry_caches(tmp_path / "absent") == []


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
