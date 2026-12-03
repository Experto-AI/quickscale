"""Pytest configuration for quickscale_core tests."""

import fcntl
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

SRC_PATH = Path(__file__).resolve().parents[1] / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))


def _materialize_bundled_manifests() -> None:
    """Derive the bundled manifests before any test module reads them.

    A fresh clone does not track ``quickscale_core/data/manifests/``; several
    suites read the bundled tree at import or call time (the installed-context
    fallback proxy, discovery tests, the env-example conformance
    parametrization), so the repository materializes it here exactly as a wheel
    build does.  Runs at conftest import time, before test modules are imported.
    """
    repo_root = Path(__file__).resolve().parents[2]
    script = repo_root / "scripts" / "sync_module_manifests.py"
    if not (repo_root / "quickscale_modules").is_dir() or not script.is_file():
        return
    result = subprocess.run(
        [sys.executable, str(script), str(repo_root)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(
            "failed to materialize the bundled module manifests:\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )


_materialize_bundled_manifests()


_CACHE_SCOPE_RE = re.compile(r"[^a-z0-9_-]+")


def _poetry_cache_directory(base_dir: Path | None = None) -> Path:
    """Return the run/lane/worker-scoped Poetry cache directory.

    The Core and CLI lanes run concurrently and xdist reuses worker ids across
    runs, so a cache keyed only by the worker id can collide with another run
    or lane.  Each segment is normalized to a safe path component; a direct
    pytest run without the E2E runner falls back to ``local``/``main`` values
    and still gets an isolated cache.
    """

    def segment(value: str) -> str:
        normalized = _CACHE_SCOPE_RE.sub("_", value.lower()).strip("_")
        return normalized or "local"

    if base_dir is not None:
        base = base_dir
    elif os.environ.get("_QS_E2E_POETRY_CACHE_BASE"):
        base = Path(os.environ["_QS_E2E_POETRY_CACHE_BASE"])
    else:
        base = Path(tempfile.gettempdir())
    run_scope = segment(os.environ.get("_QS_E2E_RUN_SCOPE", "local"))
    lane = segment(os.environ.get("_QS_E2E_LANE", "local"))
    worker = segment(os.environ.get("PYTEST_XDIST_WORKER", "main"))
    return base / f"qs-poetry-cache-{run_scope}-{lane}-{worker}"


def _isolate_poetry_cache_per_worker() -> Path | None:
    """Give each test session its run/lane/worker Poetry cache.

    The e2e/runtime tests shell out to ``poetry lock``/``poetry install`` in
    generated projects (see ``test_generated_project_runtime.py`` and
    ``test_e2e_full_workflow.py``). Under several workers they otherwise hit
    Poetry's shared global cache (``~/.cache/pypoetry``) at once, corrupting
    entries or serializing on its global lock and wedging the run.  A
    run/lane/worker cache dir removes the contention.  Honors an explicit
    ``POETRY_CACHE_DIR`` override outside the E2E runner; under the runner
    every test process derives its own cache from the run-scoped base, leaving
    the lane's prepared repository Poetry cache in place for its launch.
    """
    runner_base = os.environ.get("_QS_E2E_POETRY_CACHE_BASE")
    if runner_base is None and (
        "POETRY_CACHE_DIR" in os.environ or not os.environ.get("PYTEST_XDIST_WORKER")
    ):
        return None
    cache_dir = _poetry_cache_directory()
    cache_dir.mkdir(parents=True, exist_ok=True)
    os.environ["POETRY_CACHE_DIR"] = str(cache_dir)
    return cache_dir


def _remove_poetry_cache_when_idle(cache_dir: Path) -> None:
    """Remove a worker cache only when no guarded Poetry command owns it."""
    if not cache_dir.exists():
        return
    lock_path = os.environ.get("_QS_E2E_POETRY_LOCK")
    if lock_path:
        try:
            lock_handle = open(lock_path, "a+", encoding="utf-8")
        except OSError:
            return
        try:
            try:
                fcntl.flock(
                    lock_handle.fileno(),
                    fcntl.LOCK_EX | fcntl.LOCK_NB,
                )
            except BlockingIOError:
                # An interrupted worker's guard still owns the cache; the
                # runner's run-scoped cleanup removes it after that command.
                return
            # Hold exclusive ownership through deletion; releasing first
            # would let a queued Poetry command start against a removed cache.
            shutil.rmtree(cache_dir, ignore_errors=True)
        finally:
            lock_handle.close()
    else:
        shutil.rmtree(cache_dir, ignore_errors=True)


@pytest.fixture(scope="session", autouse=True)
def isolated_poetry_cache() -> Iterator[None]:
    """Apply the per-session Poetry cache and remove it at session end.

    A session fixture rather than conftest import time is deliberate: the
    xdist controller imports this conftest too, and setting the variable at
    import time would leak the controller's cache into every worker's inherited
    environment.  The fixture runs in each worker process instead.
    """
    cache_dir = _isolate_poetry_cache_per_worker()
    yield
    if cache_dir is not None:
        _remove_poetry_cache_when_idle(cache_dir)


_HERMETIC_POETRY_LOCK_CONTENT = """\
# Test-only deterministic Poetry lock; not for dependency installation.
package = []

[metadata]
lock-version = "2.1"
python-versions = "*"
content-hash = "quickscale-test-shim"
"""


def _build_docker_compose_project_name() -> str:
    """Build a Docker Compose project name from environment context.

    Outside xdist, returns the base name from ``_QS_E2E_COMPOSE_PROJECT_NAME``
    or a Docker-valid fallback (``qscaletest``). Under xdist, appends the
    worker ID with a ``-`` separator so workers each get an isolated Compose
    project and avoid container name collisions.
    """
    base = os.environ.get("_QS_E2E_COMPOSE_PROJECT_NAME", "qscaletest")
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if worker:
        return f"{base}-{worker}"
    return base


@pytest.fixture(scope="session")
def docker_compose_project_name() -> str:
    """Provide a Docker Compose project name unique per xdist worker.

    Overrides pytest-docker's default project name so each xdist worker
    gets its own Compose namespace.  The base comes from the
    ``_QS_E2E_COMPOSE_PROJECT_NAME`` env var (fallback: ``qscaletest``);
    under xdist the ``PYTEST_XDIST_WORKER`` (e.g. ``gw0``) is appended.
    """
    return _build_docker_compose_project_name()


# Generation requires a resolvable lock; test lanes cannot resolve the
# checkout's unpublished lockstep pins from an index, so generation always
# runs the offline path. A test that needs a real lock (the generated-project
# proofs and e2e lanes) creates it explicitly after pinning candidate wheels.
os.environ["QS_SKIP_POETRY_LOCK"] = "1"


@pytest.fixture
def hermetic_poetry_lock(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> tuple[str, Path]:
    """Run generated-project ``poetry lock`` through a fail-closed test shim."""
    shim_dir = tmp_path / "poetry-shim-bin"
    invocation_log = tmp_path / "poetry-shim-invocations.jsonl"
    shim_dir.mkdir()

    poetry_shim = shim_dir / "poetry"
    poetry_shim.write_text(
        f"""#!{sys.executable}
import json
import sys
from pathlib import Path

invocation_log = Path({str(invocation_log)!r})
with invocation_log.open("a", encoding="utf-8") as stream:
    stream.write(json.dumps(["poetry", *sys.argv[1:]]) + "\\n")

if sys.argv[1:] != ["lock"]:
    print("test Poetry shim accepts only: poetry lock", file=sys.stderr)
    raise SystemExit(64)

project_path = Path.cwd()
missing = [
    name
    for name in ("pyproject.toml", "manage.py")
    if not (project_path / name).is_file()
]
if missing:
    print(
        "poetry lock must run in a generated project; missing: "
        + ", ".join(missing),
        file=sys.stderr,
    )
    raise SystemExit(65)

(project_path / "poetry.lock").write_bytes(
    {_HERMETIC_POETRY_LOCK_CONTENT.encode("utf-8")!r}
)
"""
    )
    poetry_shim.chmod(0o755)

    monkeypatch.delenv("QS_SKIP_POETRY_LOCK", raising=False)
    monkeypatch.setenv("PATH", str(shim_dir), prepend=os.pathsep)
    return _HERMETIC_POETRY_LOCK_CONTENT, invocation_log


@pytest.fixture
def sample_project_name() -> str:
    """Provide a sample project name for testing."""
    return "testproject"


@pytest.fixture
def project_name(sample_project_name: str) -> str:
    """Alias for sample_project_name for backwards compatibility."""
    return sample_project_name


@pytest.fixture
def sample_project_config() -> dict[str, str]:
    """Provide sample project configuration dictionary for testing."""
    return {
        "project_name": "testproject",
        "author": "Test Author",
        "email": "test@example.com",
        "description": "A test Django project",
    }


@pytest.fixture
def generated_project_path(tmp_path: Path, sample_project_name: str) -> Path:
    """Generate a test project and return its path.

    This fixture creates a temporary project using the ProjectGenerator
    and cleans it up after the test completes.
    """
    from quickscale_core.generator.generator import ProjectGenerator

    output_path = tmp_path / sample_project_name

    # Generate project
    generator = ProjectGenerator(theme="showcase_react")
    generator.generate(sample_project_name, output_path)

    # Return path for test assertions
    yield output_path

    # Cleanup is automatic with tmp_path


def _generate_unique_db_name() -> str:
    """Generate a unique database name for per-test database isolation."""
    import uuid

    return f"qs_test_{uuid.uuid4().hex[:12]}"


def pytest_configure(config):
    """Register custom markers"""
    config.addinivalue_line(
        "markers", "integration: mark test as integration test (end-to-end workflow)"
    )
    config.addinivalue_line(
        "markers", "e2e: mark test as full end-to-end test (requires Docker, browser)"
    )


# E2E Test Fixtures


@pytest.fixture(scope="session")
def docker_compose_file(pytestconfig):
    """Provide path to docker-compose file for pytest-docker."""
    return Path(__file__).parent / "docker-compose.test.yml"


@pytest.fixture(scope="session")
def postgres_service(docker_ip, docker_services):
    """Ensure PostgreSQL service is up and responsive."""
    port = docker_services.port_for("postgres", 5432)

    def is_responsive():
        try:
            import psycopg2

            conn = psycopg2.connect(
                host=docker_ip,
                port=port,
                user="test_user",
                password="test_password",
                dbname="test_db",
            )
            conn.close()
            return True
        except Exception:
            return False

    docker_services.wait_until_responsive(timeout=30.0, pause=0.5, check=is_responsive)

    return {
        "host": docker_ip,
        "port": port,
        "user": "test_user",
        "password": "test_password",
        "database": "test_db",
    }


@pytest.fixture
def unique_db_name() -> str:
    """Generate a unique database name for per-test isolation."""
    return _generate_unique_db_name()


@pytest.fixture
def per_test_db(postgres_service, unique_db_name):
    """Create a unique PostgreSQL database and drop it after the test.

    Uses the session-scoped docker PostgreSQL container but creates an
    isolated database per requesting test, eliminating cross-test
    contamination from shared fixed database names.
    """
    import psycopg2

    host = postgres_service["host"]
    port = postgres_service["port"]
    user = postgres_service["user"]
    password = postgres_service["password"]
    db_name = unique_db_name

    conn = psycopg2.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        dbname="postgres",
    )
    conn.autocommit = True

    with conn.cursor() as cur:
        cur.execute(f'CREATE DATABASE "{db_name}"')

    yield {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "database": db_name,
    }

    # Teardown: terminate connections and drop the database
    with conn.cursor() as cur:
        cur.execute(
            "SELECT pg_terminate_backend(pg_stat_activity.pid) "
            "FROM pg_stat_activity "
            "WHERE pg_stat_activity.datname = %s "
            "AND pid <> pg_backend_pid()",
            (db_name,),
        )
        cur.execute(f'DROP DATABASE IF EXISTS "{db_name}"')

    conn.close()


@pytest.fixture
def postgres_url(per_test_db):
    """Provide PostgreSQL connection URL with a unique per-test database."""
    return (
        f"postgresql://{per_test_db['user']}:{per_test_db['password']}"
        f"@{per_test_db['host']}:{per_test_db['port']}/{per_test_db['database']}"
    )


@pytest.fixture
def browser_context_args(browser_context_args):
    """Configure Playwright browser context for E2E tests."""
    return {
        **browser_context_args,
        "viewport": {"width": 1920, "height": 1080},
        "ignore_https_errors": True,
    }
