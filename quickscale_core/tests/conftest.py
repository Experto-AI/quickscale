"""Pytest configuration for quickscale_core tests."""

import errno
import fcntl
import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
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
_CHECKOUT_ROOT = Path(__file__).resolve().parents[2]
_CHECKOUT_KEY_RE = re.compile(r"^[0-9a-f]{16}$")
_CACHE_LOCK_RE = re.compile(r"^[a-z0-9_-]+\.lock$")
POETRY_CACHE_MAX_AGE_SECONDS = 14 * 24 * 60 * 60


def _checkout_key(checkout: Path = _CHECKOUT_ROOT) -> str:
    """Return the stable cache key of one checkout (worktree) path."""
    return hashlib.sha256(str(checkout).encode("utf-8")).hexdigest()[:16]


def _poetry_cache_directory(root: Path) -> Path:
    """Return the checkout/lane/worker-scoped persistent Poetry cache directory.

    The Core and CLI lanes run concurrently, xdist reuses worker ids across
    runs and several checkouts (worktrees) run E2E suites, so the cache is
    keyed by all three.  Lane and worker segments are normalized to safe path
    components without dots, so the sibling ``.lock`` name is unambiguous.
    """

    def segment(value: str) -> str:
        normalized = _CACHE_SCOPE_RE.sub("_", value.lower()).strip("_")
        return normalized or "local"

    lane = segment(os.environ.get("_QS_E2E_LANE", "local"))
    worker = segment(os.environ.get("PYTEST_XDIST_WORKER", "main"))
    return root / _checkout_key() / f"{lane}-{worker}"


def _cache_lock_path(cache_dir: Path) -> Path:
    """Return the lock file guarding one cache directory."""
    return cache_dir.with_name(f"{cache_dir.name}.lock")


def _cache_removal_path(cache_dir: Path) -> Path:
    """Return where a cache is moved while it is being removed."""
    return cache_dir.with_name(f"{cache_dir.name}.removing")


def _is_locked_path(descriptor: int, lock_path: Path) -> bool:
    """Return whether ``descriptor`` still is the file at ``lock_path``.

    A cleanup unlinks a lock file while holding it, so a waiter that opened
    the old file must not treat the lock it eventually gets as current.
    """
    try:
        current = os.stat(lock_path, follow_symlinks=False)
    except FileNotFoundError:
        return False
    held = os.fstat(descriptor)
    return (held.st_dev, held.st_ino) == (current.st_dev, current.st_ino)


def _lock_poetry_cache(cache_dir: Path) -> int:
    """Hold the cache's ``flock`` for this session and return its descriptor.

    A second run from the same checkout waits here until the first one ends,
    rather than sharing the cache.  The lock file's modification time records
    the last session that used the cache, which drives the age cleanup.
    """
    lock_path = _cache_lock_path(cache_dir)
    while True:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            descriptor = os.open(
                lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600
            )
        except FileNotFoundError:
            # A cleanup removed the emptied checkout directory in between.
            continue
        try:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print(
                    f"waiting for Poetry cache lock {lock_path} (held by another run)",
                    file=sys.stderr,
                    flush=True,
                )
                fcntl.flock(descriptor, fcntl.LOCK_EX)
            if _is_locked_path(descriptor, lock_path):
                os.utime(descriptor)
                # An interrupted age cleanup leaves the moved-away cache here.
                removal_dir = _cache_removal_path(cache_dir)
                if removal_dir.exists():
                    shutil.rmtree(removal_dir)
                cache_dir.mkdir(exist_ok=True)
                return descriptor
        except BaseException:
            os.close(descriptor)
            raise
        os.close(descriptor)


def _remove_stale_cache_entry(lock_path: Path, cutoff: float) -> bool:
    """Remove one cache and its lock when unused since ``cutoff`` and unlocked.

    Only a regular lock file that this process can lock without waiting, and
    whose cache is a real directory (or already gone), is removed.  The cache
    is first moved aside and its lock unlinked last, so an interrupted removal
    never leaves a partial cache in place: the next session on that cache, or
    the next cleanup, finishes removing the moved-aside copy.
    """
    try:
        descriptor = os.open(lock_path, os.O_RDWR | os.O_NOFOLLOW)
    except FileNotFoundError:
        return False
    except OSError as error:
        # A symlink or directory under a lock name is not an entry this
        # module created.
        if error.errno in (errno.ELOOP, errno.EISDIR):
            return False
        raise
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        held = os.fstat(descriptor)
        if (
            not stat.S_ISREG(held.st_mode)
            or not _is_locked_path(descriptor, lock_path)
            or held.st_mtime >= cutoff
        ):
            return False
        cache_dir = lock_path.with_name(lock_path.name.removesuffix(".lock"))
        removal_dir = _cache_removal_path(cache_dir)
        if any(
            path.is_symlink() or (path.exists() and not path.is_dir())
            for path in (cache_dir, removal_dir)
        ):
            return False
        if removal_dir.exists():
            shutil.rmtree(removal_dir)
        if cache_dir.exists():
            cache_dir.rename(removal_dir)
            shutil.rmtree(removal_dir)
        lock_path.unlink()
        return True
    finally:
        os.close(descriptor)


def _remove_stale_poetry_caches(root: Path) -> list[Path]:
    """Remove caches under ``root`` unused for ``POETRY_CACHE_MAX_AGE_SECONDS``.

    Covers every checkout's caches, so a deleted worktree's caches are
    reclaimed too.  Only entries matching the layout this module creates
    (``<16-hex checkout key>/<lane>-<worker>.lock``) are considered; a held
    lock is never waited on or removed.  Returns the removed cache paths.
    """
    if not root.is_dir():
        return []
    cutoff = time.time() - POETRY_CACHE_MAX_AGE_SECONDS
    removed: list[Path] = []
    for checkout_dir in sorted(root.iterdir()):
        if (
            not _CHECKOUT_KEY_RE.match(checkout_dir.name)
            or checkout_dir.is_symlink()
            or not checkout_dir.is_dir()
        ):
            continue
        try:
            entries = sorted(checkout_dir.iterdir())
        except FileNotFoundError:
            # Another session's cleanup removed the emptied directory.
            continue
        for lock_path in entries:
            if _CACHE_LOCK_RE.match(lock_path.name) and _remove_stale_cache_entry(
                lock_path, cutoff
            ):
                removed.append(
                    lock_path.with_name(lock_path.name.removesuffix(".lock"))
                )
        try:
            checkout_dir.rmdir()
        except OSError as error:
            # A non-empty or concurrently removed checkout directory stays.
            if error.errno not in (errno.ENOTEMPTY, errno.EEXIST, errno.ENOENT):
                raise
    return removed


def _isolate_poetry_cache_per_worker() -> tuple[Path, int | None] | None:
    """Give this test session its own Poetry cache.

    The e2e/runtime tests shell out to ``poetry lock``/``poetry install`` in
    generated projects (see ``test_generated_project_runtime.py`` and
    ``test_e2e_full_workflow.py``). Under several workers they otherwise hit
    Poetry's shared global cache (``~/.cache/pypoetry``) at once, corrupting
    entries or serializing on its global lock and wedging the run.

    Under the E2E runner (``_QS_E2E_POETRY_CACHE_BASE`` set) the session holds
    the lock of its persistent checkout/lane/worker cache, which stays warm
    between runs; Poetry writes archives and HTTP entries through a temporary
    file and an atomic rename, and drops a corrupt metadata entry on read, so
    a run interrupted mid-download leaves no partial artifact that a re-run
    reads.  The lane's prepared repository Poetry cache stays in place for its
    launch.  A direct xdist session outside the runner (such as the core unit
    lane) never waits on that lock: it gets a private temporary cache removed
    at session end, unless an explicit ``POETRY_CACHE_DIR`` is set.  Returns
    the cache directory and the held lock descriptor (``None`` for a private
    temporary cache).
    """
    runner_root = os.environ.get("_QS_E2E_POETRY_CACHE_BASE")
    if runner_root:
        root = Path(runner_root)
        cache_dir = _poetry_cache_directory(root)
        descriptor = _lock_poetry_cache(cache_dir)
        try:
            _remove_stale_poetry_caches(root)
        except BaseException:
            os.close(descriptor)
            raise
        os.environ["POETRY_CACHE_DIR"] = str(cache_dir)
        return cache_dir, descriptor
    if "POETRY_CACHE_DIR" in os.environ or not os.environ.get("PYTEST_XDIST_WORKER"):
        return None
    cache_dir = Path(tempfile.mkdtemp(prefix="qs-poetry-cache-"))
    os.environ["POETRY_CACHE_DIR"] = str(cache_dir)
    return cache_dir, None


@pytest.fixture(scope="session", autouse=True)
def isolated_poetry_cache() -> Iterator[None]:
    """Hold the session's Poetry cache for the session and release it at the end.

    A runner cache persists for the next run and only its lock is released; a
    private temporary cache is removed.  A session fixture rather than
    conftest import time is deliberate: the xdist controller imports this
    conftest too, and setting the variable at import time would leak the
    controller's cache into every worker's inherited environment.  The fixture
    runs in each worker process instead.
    """
    lease = _isolate_poetry_cache_per_worker()
    try:
        yield
    finally:
        if lease is not None:
            cache_dir, descriptor = lease
            if descriptor is None:
                shutil.rmtree(cache_dir, ignore_errors=True)
            else:
                os.close(descriptor)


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
