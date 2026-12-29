"""
Full end-to-end tests for QuickScale project generation workflow.

These tests verify the complete lifecycle:
1. Generate Django project
2. Install dependencies with Poetry
3. Run migrations against real PostgreSQL
4. Execute Django management commands
5. Start development server
6. Test frontend with Playwright browser automation
7. Verify Docker and Docker Compose v2 setup

Run with: pytest -m e2e
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import tomllib
import urllib.parse
from pathlib import Path

import pytest
from e2e_host_ports import _e2e_host_ports
from e2e_poetry import (
    POETRY_TIMEOUT_EXIT_CODE,
    run_poetry_install,
    run_poetry_lock,
)
from quickscale_cli.utils.docker_utils import get_docker_compose_command
from quickscale_core.generator.runtime_pins import (
    DJANGO_CI_MATRIX_VERSION,
    POSTGRES_VERSION,
    PYTHON_PATCH_VERSION,
)
from quickscale_core.utils.poetry_env import build_isolated_poetry_env


REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_DEPENDENCY_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+")
STORAGE_CLOUD_BACKENDS = {"r2", "s3"}
STORAGE_CLOUD_DEPENDENCIES = {"boto3", "django-storages"}
REPO_LOCAL_ARTIFACT_NAMES = frozenset(
    {
        ".mypy_cache",
        ".nox",
        ".pnpm-store",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".venv",
        "__pycache__",
        "build",
        "coverage.json",
        "coverage.xml",
        "dist",
        "htmlcov",
        "node_modules",
    }
)
REPO_LOCAL_ARTIFACT_SUFFIXES = (".egg-info", ".pyc", ".pyo")


def _is_repo_local_artifact(entry_name: str) -> bool:
    """Return whether a copied repo entry is a local-only artifact."""
    return (
        entry_name in REPO_LOCAL_ARTIFACT_NAMES
        or entry_name == ".coverage"
        or entry_name.startswith(".coverage.")
        or entry_name.endswith(REPO_LOCAL_ARTIFACT_SUFFIXES)
    )


def _ignore_repo_local_artifacts(_directory: str, entries: list[str]) -> list[str]:
    """Filter repo-local caches and coverage artifacts out of smoke-test copies."""
    return [entry for entry in entries if _is_repo_local_artifact(entry)]


def _copytree_for_generated_project_smoke(source: Path, destination: Path) -> None:
    """Copy shipped module content without repo-local test and cache artifacts."""
    shutil.copytree(
        source,
        destination,
        ignore=_ignore_repo_local_artifacts,
    )


def _is_network_failure(output: str) -> bool:
    """Detect common package-registry network failures."""
    lowered = output.lower()
    markers = [
        "eai_again",
        "enotfound",
        "err_pnpm_meta_fetch_fail",
        "etimedout",
        "registry.npmjs.org",
    ]
    return any(marker in lowered for marker in markers)


def _is_poetry_network_failure(output: str) -> bool:
    """Detect Poetry/PyPI connectivity failures."""
    lowered = output.lower()
    markers = [
        "all attempts to connect to pypi.org failed",
        "hostname cannot be resolved by your dns",
        "your network is not connected to the internet",
        "nameresolutionerror",
        "connection error",
    ]
    return any(marker in lowered for marker in markers)


def _timeout_output(exc: subprocess.TimeoutExpired) -> str:
    """Best-effort string output extraction from TimeoutExpired."""
    parts: list[str] = []
    for stream in (exc.stdout, exc.stderr):
        if stream is None:
            continue
        if isinstance(stream, bytes):
            parts.append(stream.decode(errors="ignore"))
        else:
            parts.append(stream)
    return "\n".join(parts)


def _module_manifest_path(module_name: str) -> Path:
    """Return the maintainer-side manifest path for a shipped module."""
    return REPO_ROOT / "quickscale_modules" / module_name / "module.yml"


def _module_pyproject_path(module_name: str) -> Path:
    """Return the maintainer-side pyproject path for a shipped module."""
    return REPO_ROOT / "quickscale_modules" / module_name / "pyproject.toml"


def _load_module_package_name(module_name: str) -> str:
    """Return the distribution name declared by a shipped module package."""
    pyproject_data = tomllib.loads(_module_pyproject_path(module_name).read_text())
    package_name = pyproject_data["project"]["name"]
    assert isinstance(package_name, str)
    return package_name


def _default_smoke_config(module_name: str) -> dict[str, object]:
    """Return a non-interactive module config suitable for dependency smoke tests."""
    from quickscale_cli.commands import module_config as module_config_commands

    entry = module_config_commands.MODULE_CONFIGURATOR_REGISTRY.get(module_name)
    if entry is not None and entry.get_defaults is not None:
        config = dict(entry.get_defaults())
    else:
        config_factory = getattr(
            module_config_commands,
            f"get_default_{module_name}_config",
            None,
        )
        assert callable(config_factory), (
            f"Missing default config factory for {module_name}"
        )
        config = dict(config_factory())
    if module_name == "storage":
        config["backend"] = "s3"
    return config


def _expected_distribution_names(
    module_name: str, module_config: dict[str, object]
) -> set[str]:
    """Return the path and third-party distributions required for a module smoke."""
    from quickscale_core.manifest.loader import load_manifest_from_path

    manifest = load_manifest_from_path(_module_manifest_path(module_name))
    expected_names = {_load_module_package_name(module_name)}
    storage_backend = str(module_config.get("backend", "local")).strip().lower()

    for dependency in manifest.dependencies:
        if isinstance(dependency, dict):
            dependency_spec = dependency.get("dependency_name") or dependency.get(
                "name"
            )
        else:
            dependency_spec = getattr(dependency, "dependency_name", dependency)

        assert isinstance(dependency_spec, str), (
            f"{module_name} manifest dependency must be string-like: {dependency!r}"
        )
        dependency_match = MANIFEST_DEPENDENCY_NAME_PATTERN.match(
            dependency_spec.strip()
        )
        assert dependency_match is not None, (
            f"{module_name} manifest dependency is missing a package name: {dependency_spec}"
        )

        dependency_name = dependency_match.group(0).lower()
        if (
            module_name == "storage"
            and dependency_name in STORAGE_CLOUD_DEPENDENCIES
            and storage_backend not in STORAGE_CLOUD_BACKENDS
        ):
            continue
        expected_names.add(dependency_name)

    return expected_names


def test_generated_project_copytree_ignores_repo_local_artifacts(tmp_path):
    """Smoke-copy helper should not carry repo-local caches into generated projects."""
    source = tmp_path / "source_module"
    source.mkdir()
    (source / "module.py").write_text('print("ok")\n')
    (source / "README.md").write_text("module docs\n")
    (source / ".ruff_cache").mkdir()
    (source / ".ruff_cache" / "cache.db").write_text("ignored\n")
    (source / ".pytest_cache").mkdir()
    (source / ".pytest_cache" / "README").write_text("ignored\n")
    (source / "htmlcov").mkdir()
    (source / "htmlcov" / "index.html").write_text("ignored\n")
    (source / "__pycache__").mkdir()
    (source / "__pycache__" / "module.cpython-314.pyc").write_bytes(b"cache")
    (source / "build").mkdir()
    (source / "build" / "artifact.txt").write_text("ignored\n")
    (source / ".coverage").write_text("ignored\n")
    (source / ".coverage.unit").write_text("ignored\n")

    destination = tmp_path / "copied_module"
    _copytree_for_generated_project_smoke(source, destination)

    assert (destination / "module.py").exists()
    assert (destination / "README.md").exists()
    assert not (destination / ".ruff_cache").exists()
    assert not (destination / ".pytest_cache").exists()
    assert not (destination / "htmlcov").exists()
    assert not (destination / "__pycache__").exists()
    assert not (destination / "build").exists()
    assert not (destination / ".coverage").exists()
    assert not (destination / ".coverage.unit").exists()


def _clear_worker_port_reservations(monkeypatch):
    """Drop ambient per-worker reservations so lane-pair cases stay hermetic."""
    for key in list(os.environ):
        if key.startswith("_QS_E2E_APP_PORT_GW") or key.startswith(
            "_QS_E2E_FRONTEND_PORT_GW"
        ):
            monkeypatch.delenv(key, raising=False)


def test_e2e_host_ports_preserve_parent_reservations_under_xdist(monkeypatch):
    """Core workers must retain the runner's collision-free lane ports."""
    _clear_worker_port_reservations(monkeypatch)
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
    monkeypatch.setenv("_QS_E2E_APP_PORT", "42001")
    monkeypatch.setenv("_QS_E2E_FRONTEND_PORT", "42002")

    def unexpected_allocation() -> int:
        raise AssertionError("parent-reserved ports must not be replaced")

    assert _e2e_host_ports(unexpected_allocation) == (42001, 42002)


def test_e2e_host_ports_use_the_worker_reservation(monkeypatch):
    """A nonzero worker must take its own assigned pair, not the lane pair."""
    _clear_worker_port_reservations(monkeypatch)
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw1")
    monkeypatch.setenv("_QS_E2E_APP_PORT", "42001")
    monkeypatch.setenv("_QS_E2E_FRONTEND_PORT", "42002")
    monkeypatch.setenv("_QS_E2E_APP_PORT_GW0", "42001")
    monkeypatch.setenv("_QS_E2E_FRONTEND_PORT_GW0", "42002")
    monkeypatch.setenv("_QS_E2E_APP_PORT_GW1", "42011")
    monkeypatch.setenv("_QS_E2E_FRONTEND_PORT_GW1", "42012")

    def unexpected_allocation() -> int:
        raise AssertionError("worker-reserved ports must not be replaced")

    assert _e2e_host_ports(unexpected_allocation) == (42011, 42012)


@pytest.fixture(scope="session")
def docker_available() -> None:
    """Skip E2E tests if Docker daemon is unavailable in this environment."""
    if shutil.which("docker") is None:
        pytest.skip("Docker CLI is not installed")

    check = subprocess.run(
        ["docker", "info"],
        capture_output=True,
        text=True,
    )
    if check.returncode != 0:
        pytest.skip("Docker daemon is not accessible in this environment")


@pytest.fixture(scope="session")
def playwright_browser_available(playwright) -> None:
    """
    Skip browser E2E tests if Playwright Chromium cannot launch.

    Under ``_QS_REQUIRE_BROWSER=1`` (``make ci-github``, matching hosted CI) a
    Chromium that cannot launch fails the tests instead.
    """
    try:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        browser.close()
    except Exception as exc:
        if os.environ.get("_QS_REQUIRE_BROWSER") == "1":
            pytest.fail(
                f"Playwright browser is unavailable (_QS_REQUIRE_BROWSER=1): {exc}"
            )
        pytest.skip(f"Playwright browser is unavailable: {exc}")


@pytest.fixture
def e2e_postgres_url(docker_available, postgres_url: str) -> str:
    """Ensure Docker is available before requesting postgres_url fixture."""
    return postgres_url


@pytest.fixture
def e2e_page(playwright_browser_available, page):
    """Ensure browser is launchable before requesting Playwright page fixture."""
    return page


@pytest.mark.e2e
class TestGeneratedProjectDependencyInstallSmoke:
    """Focused generated-project install smoke coverage for embedded modules."""

    def test_generated_project_forms_module_cli_install_refreshes_existing_lock(
        self, tmp_path
    ):
        """A generated project should install synced forms dependencies through the CLI path."""
        from quickscale_cli.commands._module_embed import _install_module_dependencies
        from quickscale_cli.commands.module_config import (
            MODULE_CONFIGURATOR_REGISTRY,
        )
        from quickscale_cli.utils._dependency_sync_ops import (
            sync_project_module_dependencies,
        )
        from quickscale_core.generator import ProjectGenerator
        from test_generated_project_runtime import _pin_project_core_dependency

        project_name = "forms_install_smoke"
        project_path = tmp_path / project_name

        ProjectGenerator(theme="showcase_react").generate(project_name, project_path)
        # The checkout's core version is unpublished until release, so the
        # bounded lockstep pin cannot resolve from PyPI.  Pin it to the local
        # wheel (the development-install path) before refreshing the lock.
        _pin_project_core_dependency(project_path)
        lock_result = run_poetry_lock(
            project_path,
            env=build_isolated_poetry_env(),
        )
        assert lock_result.returncode == 0, (
            "Poetry lock failed after pinning core to the local wheel: "
            f"{lock_result.stdout}\n{lock_result.stderr}"
        )
        assert (project_path / "poetry.lock").exists()

        embedded_module_path = project_path / "modules" / "forms"
        _copytree_for_generated_project_smoke(
            REPO_ROOT / "quickscale_modules" / "forms",
            embedded_module_path,
        )

        sync_result = sync_project_module_dependencies(
            project_path,
            {"forms": MODULE_CONFIGURATOR_REGISTRY["forms"].get_defaults()},
        )

        assert sync_result.added_path_dependencies == ["quickscale-module-forms"]
        assert sync_result.added_package_dependencies == [
            "django-filter",
            "djangorestframework",
            "sqlparse",
        ]

        pyproject_content = (project_path / "pyproject.toml").read_text()
        assert (
            'quickscale-module-forms = {path = "./modules/forms", develop = true}'
            in pyproject_content
        )
        assert 'django-filter = "^26.1"' in pyproject_content
        assert 'djangorestframework = "^3.18.2"' in pyproject_content
        assert 'sqlparse = ">=0.6.0"' in pyproject_content

        assert _install_module_dependencies(project_path, "forms") is True

        import_result = subprocess.run(
            [
                "poetry",
                "run",
                "python",
                "-c",
                "import django_filters, quickscale_modules_forms, rest_framework",
            ],
            cwd=project_path,
            capture_output=True,
            text=True,
            timeout=60,
            env=build_isolated_poetry_env(),
        )
        assert import_result.returncode == 0, (
            "Generated project dependencies did not install correctly: "
            f"{import_result.stderr}\n{import_result.stdout}"
        )

    def test_generated_project_ready_modules_install_required_dependencies(
        self, tmp_path
    ):
        """A generated project should install required dependency distributions for every ready module."""
        from quickscale_cli.commands._runtime import (
            _run_poetry_install,
            _run_poetry_lock,
        )
        from quickscale_core.contracts.module_catalog import (
            get_discovered_module_entries,
        )
        from quickscale_cli.utils._dependency_sync_ops import (
            sync_project_module_dependencies,
        )
        from quickscale_core.generator import ProjectGenerator

        project_name = "ready_modules_install_smoke"
        project_path = tmp_path / project_name

        ProjectGenerator(theme="showcase_react").generate(project_name, project_path)

        initial_pyproject = tomllib.loads((project_path / "pyproject.toml").read_text())
        initial_dependencies = initial_pyproject["tool"]["poetry"]["dependencies"]
        assert isinstance(initial_dependencies, dict)

        module_options_by_name: dict[str, dict[str, object]] = {}
        expected_distribution_names: set[str] = set()
        expected_module_package_names: set[str] = set()
        ready_module_names = [entry.name for entry in get_discovered_module_entries()]

        for module_name in ready_module_names:
            _copytree_for_generated_project_smoke(
                REPO_ROOT / "quickscale_modules" / module_name,
                project_path / "modules" / module_name,
            )
            module_config = _default_smoke_config(module_name)
            module_options_by_name[module_name] = module_config
            expected_distribution_names.update(
                _expected_distribution_names(module_name, module_config)
            )
            expected_module_package_names.add(_load_module_package_name(module_name))

        expected_package_dependencies = (
            expected_distribution_names - expected_module_package_names
        )
        expected_new_package_dependencies = {
            dependency_name
            for dependency_name in expected_package_dependencies
            if dependency_name not in initial_dependencies
        }
        expected_new_path_dependencies = {
            dependency_name
            for dependency_name in expected_module_package_names
            if dependency_name not in initial_dependencies
        }

        sync_result = sync_project_module_dependencies(
            project_path,
            module_options_by_name,
        )

        assert {
            dependency_name.lower()
            for dependency_name in sync_result.added_package_dependencies
        } == expected_new_package_dependencies
        assert (
            set(sync_result.added_path_dependencies) == expected_new_path_dependencies
        )

        synced_pyproject = tomllib.loads((project_path / "pyproject.toml").read_text())
        synced_dependencies = synced_pyproject["tool"]["poetry"]["dependencies"]
        assert isinstance(synced_dependencies, dict)
        normalized_synced_dependency_names = {
            dependency_name.lower() for dependency_name in synced_dependencies
        }

        for dependency_name in sorted(expected_distribution_names):
            assert dependency_name.lower() in normalized_synced_dependency_names, (
                f"Expected generated project dependency '{dependency_name}' to be present"
            )

        storage_path_dependency = synced_dependencies["quickscale-module-storage"]
        assert isinstance(storage_path_dependency, dict)
        assert storage_path_dependency["extras"] == ["cloud"]

        # The backups module's pyproject declares quickscale-core as a
        # monorepo-local path dependency; after the sync above, both the
        # generated project pyproject and the copied modules/backups
        # pyproject carry a version constraint for the unpublished
        # quickscale-core distribution, which poetry lock cannot resolve.
        # Rewrite both temporary entries to a path/develop dependency on the
        # maintainer-side package for the E2E duration only.
        #
        # NOTE: this rewrite deliberately masks "quickscale-core for the
        # current VERSION is not on PyPI" — pre-publish that is expected and
        # unavoidable here.  The published-side coverage lives in
        # scripts/check_release_published.py (wired into scripts/publish.sh
        # and the publish workflow), which fails the release when a shipped
        # CLI would pin a core version PyPI does not have.  Locally installed
        # builds resolve their own staged wheels instead (see
        # scripts/install_global.sh and quickscale_cli.utils
        # .module_dependency_sync._resolve_wheelhouse_dir).
        # Derived from VERSION rather than spelled out: the lockstep pin is
        # floor = the release being published, ceiling = the next minor.
        # Module manifests list the bare dependency name (rule 39); the
        # dependency synchronizer derives this spec from the running core
        # version for root sync and embedded module path repair.
        core_version = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        core_major, core_minor, *_ = core_version.split(".")
        core_ceiling = f"{core_major}.{int(core_minor) + 1}.0"
        synced_core_constraint = f'quickscale-core = ">={core_version},<{core_ceiling}"'
        core_path_value = str(REPO_ROOT / "quickscale_core").replace("\\", "\\\\")
        core_path_dependency = (
            f'quickscale-core = {{path = "{core_path_value}", develop = true}}'
        )
        # The kit's lockstep pin is unpublished for the same reason; rewrite
        # the project entry and each embedded module's patched entry to the
        # maintainer-side package for the E2E duration only.
        ui_ceiling = f"{core_major}.{int(core_minor) + 1}.0"
        synced_ui_constraint = f'quickscale-ui = ">={core_version},<{ui_ceiling}"'
        ui_path_value = str(REPO_ROOT / "quickscale_ui").replace("\\", "\\\\")
        ui_path_dependency = (
            f'quickscale-ui = {{path = "{ui_path_value}", develop = true}}'
        )
        ui_pyproject_paths = [
            project_path / "pyproject.toml",
            *(
                module_path / "pyproject.toml"
                for module_path in sorted((project_path / "modules").iterdir())
                if (module_path / "pyproject.toml").is_file()
            ),
        ]
        for ui_pyproject_path in ui_pyproject_paths:
            ui_pyproject_content = ui_pyproject_path.read_text()
            if synced_ui_constraint not in ui_pyproject_content:
                continue
            ui_pyproject_path.write_text(
                ui_pyproject_content.replace(
                    synced_ui_constraint,
                    ui_path_dependency,
                )
            )

        for core_pyproject_path in (
            project_path / "pyproject.toml",
            project_path / "modules" / "backups" / "pyproject.toml",
        ):
            core_pyproject_content = core_pyproject_path.read_text()
            assert synced_core_constraint in core_pyproject_content, (
                f"{core_pyproject_path} is missing the synced quickscale-core constraint"
            )
            core_pyproject_path.write_text(
                core_pyproject_content.replace(
                    synced_core_constraint,
                    core_path_dependency,
                )
            )

        assert _run_poetry_lock(project_path) is True
        # The lock assertion belongs here, after the local-artifact rewrite
        # above: the lockstep core pin is unpublished until release, so
        # generation alone cannot produce a resolvable lock.
        assert (project_path / "poetry.lock").exists()
        assert _run_poetry_install(project_path) is True

        verification_code = (
            "import importlib.metadata, json, sys\n"
            "expected = json.loads(sys.argv[1])\n"
            "missing = []\n"
            "for name in expected:\n"
            "    try:\n"
            "        importlib.metadata.version(name)\n"
            "    except importlib.metadata.PackageNotFoundError:\n"
            "        missing.append(name)\n"
            "if missing:\n"
            "    raise SystemExit('Missing distributions: ' + ', '.join(sorted(missing)))\n"
        )
        verification_result = subprocess.run(
            [
                "poetry",
                "run",
                "python",
                "-c",
                verification_code,
                json.dumps(sorted(expected_distribution_names)),
            ],
            cwd=project_path,
            capture_output=True,
            text=True,
            timeout=120,
            env=build_isolated_poetry_env(),
        )
        assert verification_result.returncode == 0, (
            "Generated project is missing synced shipped-module distributions: "
            f"{verification_result.stderr}\n{verification_result.stdout}"
        )


@pytest.mark.e2e
class TestFullE2EWorkflow:
    """Complete end-to-end workflow tests with PostgreSQL and browser automation."""

    def test_complete_project_lifecycle(self, tmp_path, e2e_postgres_url, e2e_page):
        """
        Test complete default lifecycle (React): generate → install → migrate → serve → browse.
        """
        from quickscale_core.generator import ProjectGenerator

        # Phase 1: Generate project
        generator = ProjectGenerator()
        assert generator.theme == "showcase_react"
        project_name = "e2e_test_project"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        # Verify basic structure
        assert (project_path / "manage.py").exists()
        assert (project_path / "pyproject.toml").exists()
        assert (project_path / project_name).is_dir()
        self._run_complete_theme_lifecycle(
            project_path=project_path,
            project_name=project_name,
            postgres_url=e2e_postgres_url,
            page=e2e_page,
            tmp_path=tmp_path,
            build_frontend=True,
            screenshot_name="homepage_screenshot_react_default.png",
        )

    def test_complete_react_with_database_lifecycle(
        self, tmp_path, e2e_postgres_url, e2e_page
    ):
        """
        Test complete React lifecycle with database: generate → install → migrate → serve → browse.
        """
        from quickscale_core.generator import ProjectGenerator

        generator = ProjectGenerator(theme="showcase_react")
        project_name = "e2e_react_db_project"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)
        self._run_complete_theme_lifecycle(
            project_path=project_path,
            project_name=project_name,
            postgres_url=e2e_postgres_url,
            page=e2e_page,
            tmp_path=tmp_path,
            build_frontend=True,
            screenshot_name="homepage_screenshot_react.png",
        )

    def test_docker_compose_configuration(self, tmp_path, docker_available):
        """Verify docker-compose.yml is valid and can be parsed by docker compose."""
        from quickscale_core.generator import ProjectGenerator

        generator = ProjectGenerator(theme="showcase_react")
        project_name = "docker_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        # Verify docker-compose file exists
        docker_compose_file = project_path / "docker-compose.yml"
        assert docker_compose_file.exists()

        # Verify docker compose config is valid
        result = subprocess.run(
            [*get_docker_compose_command(), "config", "--format", "json"],
            cwd=project_path,
            capture_output=True,
            text=True,
        )

        # Should successfully parse the config
        assert result.returncode == 0, f"docker compose config failed: {result.stderr}"

        config = json.loads(result.stdout)
        services = config["services"]
        expected_scope = os.environ.get("QS_RESOURCE_PREFIX", project_name)
        assert services["backend"]["image"] == "quickscale-backend:docker_test"
        assert (
            services["backend"]["build"]["args"]["QS_BACKEND_IMAGE_DIGEST"]
            == "direct-compose"
        )
        assert services["backend"]["build"]["args"]["QS_IMAGE_CONTRACT"] == "sa142"
        for service_name in ("db", "frontend", "backend"):
            labels = services[service_name]["labels"]
            assert labels["com.quickscale.owner"] == "quickscale"
            assert labels["com.quickscale.lifecycle"] == "e2e"
            assert labels["com.quickscale.scope"] == expected_scope
        assert services["backend"]["container_name"] == f"{expected_scope}_backend"
        assert services["db"]["container_name"] == f"{expected_scope}_db"
        assert services["frontend"]["container_name"] == f"{expected_scope}_frontend"

        volumes = config["volumes"]
        for volume_name in ("postgres_data", "static_volume", "media_volume"):
            labels = volumes[volume_name]["labels"]
            assert labels["com.quickscale.owner"] == "quickscale"
            assert labels["com.quickscale.lifecycle"] == "e2e"
            assert labels["com.quickscale.scope"] == expected_scope
        network_labels = config["networks"]["default"]["labels"]
        assert network_labels["com.quickscale.owner"] == "quickscale"
        assert network_labels["com.quickscale.lifecycle"] == "e2e"
        assert network_labels["com.quickscale.scope"] == expected_scope

        injected_env = {
            **os.environ,
            "QS_BACKEND_IMAGE": "quickscale-backend:sha256-bound",
            "QS_BACKEND_IMAGE_DIGEST": "bound-digest",
            "QS_FRONTEND_HOST_PORT": "45173",
            "QS_FRONTEND_ORIGIN": "https://vite.example.test",
            "QS_RESOURCE_PREFIX": "run-bound",
        }
        injected = subprocess.run(
            [*get_docker_compose_command(), "config", "--format", "json"],
            cwd=project_path,
            capture_output=True,
            text=True,
            env=injected_env,
        )
        assert injected.returncode == 0, (
            f"injected docker compose config failed: {injected.stderr}"
        )
        injected_config = json.loads(injected.stdout)
        injected_services = injected_config["services"]
        assert (
            injected_services["backend"]["image"] == "quickscale-backend:sha256-bound"
        )
        assert (
            injected_services["backend"]["build"]["args"]["QS_BACKEND_IMAGE_DIGEST"]
            == "bound-digest"
        )
        assert injected_services["backend"]["container_name"] == "run-bound_backend"
        assert (
            injected_services["backend"]["labels"]["com.quickscale.scope"]
            == "run-bound"
        )
        assert any(
            port["target"] == 5173 and port["published"] == "45173"
            for port in injected_services["frontend"]["ports"]
        )
        assert (
            injected_services["backend"]["environment"]["QS_FRONTEND_ORIGIN"]
            == "https://vite.example.test"
        )

        db_service = services["db"]
        healthcheck_command = db_service["healthcheck"]["test"][1]
        postgres_environment = db_service["environment"]
        postgres_db = postgres_environment["POSTGRES_DB"]
        postgres_password = postgres_environment["POSTGRES_PASSWORD"]
        resource_scope = f"quickscale-f002-{os.getpid()}-{time.time_ns()}"
        container_name = f"{resource_scope}-db"
        volume_name = f"{resource_scope}-data"
        resource_labels = [
            "--label",
            "com.quickscale.owner=quickscale",
            "--label",
            "com.quickscale.lifecycle=e2e",
            "--label",
            f"com.quickscale.scope={resource_scope}",
        ]

        try:
            volume_result = subprocess.run(
                ["docker", "volume", "create", *resource_labels, volume_name],
                capture_output=True,
                text=True,
                timeout=30,
            )
            assert volume_result.returncode == 0, volume_result.stderr

            start_result = subprocess.run(
                [
                    "docker",
                    "run",
                    "--detach",
                    "--name",
                    container_name,
                    *resource_labels,
                    "--env",
                    f"POSTGRES_DB={postgres_db}",
                    "--env",
                    f"POSTGRES_PASSWORD={postgres_password}",
                    "--volume",
                    f"{volume_name}:/var/lib/postgresql",
                    db_service["image"],
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            assert start_result.returncode == 0, start_result.stderr

            # Poll log snapshots rather than select() on a followed pipe:
            # readline() on a buffered text stream can hold the final
            # "ready to accept connections" line while select() waits on an
            # idle fd until the deadline. The deadline is only an upper bound;
            # a healthy start returns within seconds.
            init_marker = "PostgreSQL init process complete; ready for start up."
            accepting_marker = "database system is ready to accept connections"
            deadline = time.monotonic() + 120
            server_accepting = False
            postgres_logs = ""
            while time.monotonic() < deadline:
                # Read the state before the logs, so the snapshot of a
                # container that has exited holds everything it wrote.
                running_result = subprocess.run(
                    [
                        "docker",
                        "inspect",
                        "--format",
                        "{{.State.Running}}",
                        container_name,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                # Merge stderr into stdout so the entrypoint's init marker and
                # the server's log lines keep their relative order.
                logs_result = subprocess.run(
                    ["docker", "logs", container_name],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    errors="replace",
                    timeout=30,
                )
                postgres_logs = logs_result.stdout
                init_index = postgres_logs.find(init_marker)
                if (
                    init_index != -1
                    and postgres_logs.find(accepting_marker, init_index) != -1
                ):
                    server_accepting = True
                    break
                # An exited container will never log the marker: report its
                # logs now instead of spending the deadline.
                if running_result.stdout.strip() != "true":
                    break
                time.sleep(1)

            assert server_accepting, (
                "PostgreSQL did not reach final accepting state:\n"
                f"{postgres_logs[-4000:]}"
            )

            accepting_probe = subprocess.run(
                [
                    "docker",
                    "exec",
                    container_name,
                    "pg_isready",
                    "--username",
                    "postgres",
                    "--dbname",
                    postgres_db,
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            assert accepting_probe.returncode == 0, accepting_probe.stderr

            incomplete_probe = subprocess.run(
                ["docker", "exec", container_name, "sh", "-c", healthcheck_command],
                capture_output=True,
                text=True,
                timeout=30,
            )
            assert incomplete_probe.returncode != 0, (
                "Generated healthcheck must stay unhealthy while PostgreSQL accepts "
                "connections but generated initialization is incomplete"
            )

            init_result = subprocess.run(
                [
                    "docker",
                    "exec",
                    "--interactive",
                    container_name,
                    "psql",
                    "--set",
                    "ON_ERROR_STOP=1",
                    "--username",
                    "postgres",
                    "--dbname",
                    postgres_db,
                ],
                input=(project_path / "db" / "init.sql").read_text(),
                capture_output=True,
                text=True,
                timeout=30,
            )
            assert init_result.returncode == 0, init_result.stderr

            complete_probe = subprocess.run(
                ["docker", "exec", container_name, "sh", "-c", healthcheck_command],
                capture_output=True,
                text=True,
                timeout=30,
            )
            assert complete_probe.returncode == 0, complete_probe.stderr
        finally:
            subprocess.run(
                ["docker", "rm", "--force", "--volumes", container_name],
                capture_output=True,
                text=True,
                timeout=30,
            )
            subprocess.run(
                ["docker", "volume", "rm", "--force", volume_name],
                capture_output=True,
                text=True,
                timeout=30,
            )
            remaining_containers = subprocess.run(
                [
                    "docker",
                    "container",
                    "ls",
                    "--all",
                    "--filter",
                    f"label=com.quickscale.scope={resource_scope}",
                    "--format",
                    "{{.ID}}",
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            remaining_volumes = subprocess.run(
                [
                    "docker",
                    "volume",
                    "ls",
                    "--filter",
                    f"label=com.quickscale.scope={resource_scope}",
                    "--format",
                    "{{.Name}}",
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            assert remaining_containers.returncode == 0, remaining_containers.stderr
            assert remaining_containers.stdout.strip() == ""
            assert remaining_volumes.returncode == 0, remaining_volumes.stderr
            assert remaining_volumes.stdout.strip() == ""

    def test_generated_project_tests_run(self, tmp_path, e2e_postgres_url):
        """Verify the generated project's test suite runs successfully."""
        from quickscale_core.generator import ProjectGenerator

        generator = ProjectGenerator(theme="showcase_react")
        project_name = "test_runner_project"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        # Install dependencies first
        self._install_project_dependencies(project_path)

        # Configure test database
        self._configure_test_database(project_path, project_name, e2e_postgres_url)

        # Run migrations first
        self._run_migrations(project_path)

        # Run the generated project's tests
        result = subprocess.run(
            ["poetry", "run", "python", "manage.py", "test"],
            cwd=project_path,
            capture_output=True,
            text=True,
            env=build_isolated_poetry_env(
                {"DJANGO_SETTINGS_MODULE": f"{project_name}.settings.test_e2e"}
            ),
        )

        # Generated project tests should pass
        assert result.returncode == 0, f"Generated tests failed: {result.stderr}"

    def test_stray_tenant_manager_fails_startup(self, tmp_path, e2e_postgres_url):
        """A model with TenantManager but no TenantModel fails startup.

        Generates a project, embeds the orgs module, and adds the
        manager-only model shape.  Django must refuse to start — both
        ``manage.py check`` and ``manage.py migrate`` — naming the model and
        the inheritance contract.
        """
        from quickscale_core.generator import ProjectGenerator

        generator = ProjectGenerator(theme="showcase_react")
        project_name = "conformance_project"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)
        self._install_project_dependencies(project_path)

        # ── Embed auth and orgs through the managed wiring path ─────────
        # orgs depends on auth, so both must be available at lock time.  The
        # module set is declared and the managed wiring regenerated so
        # settings/modules.py carries each installed module's compiled schema:
        # the stray-manager check under test must not be preempted by the
        # generic settings-schema startup check.
        from quickscale_cli.commands.module_config import (
            default_module_config_from_manifest,
        )

        auth_options = default_module_config_from_manifest("auth")
        self._embed_auth_and_orgs_via_subtree(project_path)
        self._write_quickscale_yml_with_auth(
            project_path, project_name, "showcase_react", auth_options
        )
        self._sync_module_dependencies(project_path, auth_options)
        self._regenerate_wiring(project_path)

        # Regenerate lock and install with the new path dependencies
        poetry_env = build_isolated_poetry_env()
        lock_result = run_poetry_lock(project_path, env=poetry_env)
        assert lock_result.returncode == 0, (
            "poetry lock failed after adding orgs dep: "
            f"{lock_result.stdout}\n{lock_result.stderr}"
        )
        install_result = run_poetry_install(project_path, env=poetry_env)
        assert install_result.returncode == 0, (
            "poetry install failed after adding orgs dep: "
            f"{install_result.stdout}\n{install_result.stderr}"
        )

        # ── Create an app with the forbidden manager-only model ────────
        test_app_dir = project_path / project_name / "test_unprotected"
        test_app_dir.mkdir(exist_ok=True)
        (test_app_dir / "__init__.py").write_text("")

        (test_app_dir / "models.py").write_text(
            '"""Manager-only model — TenantManager without TenantModel."""\n'
            "from django.db import models\n"
            "from quickscale_modules_orgs.models import TenantManager\n"
            "\n"
            "\n"
            "class UnprotectedModel(models.Model):\n"
            '    """Model with TenantManager but no TenantModel inheritance — should fail startup."""\n'
            "    name = models.CharField(max_length=100)\n"
            "    objects = TenantManager()\n"
            "\n"
            "    class Meta:\n"
            '        app_label = "test_unprotected"\n'
        )

        # ── Register both the orgs module and the test app ─────────────
        test_settings = project_path / project_name / "settings" / "test_e2e.py"
        parsed = urllib.parse.urlparse(e2e_postgres_url)
        db_host = parsed.hostname or "localhost"
        db_port = str(parsed.port or "5432")
        db_name = parsed.path.lstrip("/") if parsed.path else "test_db"
        db_user = parsed.username or "test_user"
        db_password = parsed.password or "test_password"

        test_settings.write_text(
            f'"""E2E conformance test settings — includes orgs + unprotected test app."""\n'
            f"from .base import *\n"
            f"\n"
            f"QS_ORGS_MODE = 'solo'\n"
            f"\n"
            # The managed wiring already installs quickscale_modules_orgs;
            # only the stray-manager test app is added here.
            f"INSTALLED_APPS += [\n"
            f'    "{project_name}.test_unprotected",\n'
            f"]\n"
            f"\n"
            f"DATABASES = {{\n"
            f"    'default': {{\n"
            f"        'ENGINE': 'django.db.backends.postgresql',\n"
            f"        'NAME': '{db_name}',\n"
            f"        'USER': '{db_user}',\n"
            f"        'PASSWORD': '{db_password}',\n"
            f"        'HOST': '{db_host}',\n"
            f"        'PORT': '{db_port}',\n"
            f"    }}\n"
            f"}}\n"
            f"\n"
            f"DEBUG = False\n"
            f"ALLOWED_HOSTS = ['localhost', '127.0.0.1', 'testserver']\n"
            f"\n"
            f"CACHES = {{\n"
            f"    'default': {{\n"
            f"        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',\n"
            f"    }}\n"
            f"}}\n"
            f"\n"
            f"# Override logging to use console only (no file logging in tests)\n"
            f"LOGGING = {{\n"
            f"    'version': 1,\n"
            f"    'disable_existing_loggers': False,\n"
            f"    'formatters': {{\n"
            f"        'verbose': {{\n"
            f"            'format': '{{levelname}} {{asctime}} {{module}} {{message}}',\n"
            f"            'style': '{{',\n"
            f"        }},\n"
            f"    }},\n"
            f"    'handlers': {{\n"
            f"        'console': {{\n"
            f"            'class': 'logging.StreamHandler',\n"
            f"            'formatter': 'verbose',\n"
            f"        }},\n"
            f"    }},\n"
            f"    'root': {{\n"
            f"        'handlers': ['console'],\n"
            f"        'level': 'INFO',\n"
            f"    }},\n"
            f"    'loggers': {{\n"
            f"        'django': {{\n"
            f"            'handlers': ['console'],\n"
            f"            'level': 'INFO',\n"
            f"            'propagate': False,\n"
            f"        }},\n"
            f"    }},\n"
            f"}}\n"
        )

        # ── Django must refuse the manager-only model at startup ───────
        startup_result = subprocess.run(
            ["poetry", "run", "python", "manage.py", "check"],
            cwd=project_path,
            capture_output=True,
            text=True,
            env=build_isolated_poetry_env(
                {
                    "DJANGO_SETTINGS_MODULE": f"{project_name}.settings.test_e2e",
                    "QS_ALLOW_BYPASSRLS": "1",
                    "QS_NOTIFICATIONS_WEBHOOK_SECRET": (
                        "whsec_YWFhYWFhYWFhYWFhYWFhYQ=="
                    ),
                }
            ),
        )
        assert startup_result.returncode != 0, (
            "manage.py check should refuse a TenantManager on a model that "
            "does not inherit TenantModel but exited 0:\n"
            f"stdout: {startup_result.stdout}\n"
            f"stderr: {startup_result.stderr}"
        )
        startup_output = startup_result.stdout + startup_result.stderr
        assert "UnprotectedModel" in startup_output, (
            f"The stray-manager check should name the model:\n{startup_output}"
        )
        assert "quickscale_orgs.E003" in startup_output, (
            f"The stray-manager check should name its check id:\n{startup_output}"
        )

        # ── Migrations must refuse to start under the same model ───────
        migrate_result = subprocess.run(
            ["poetry", "run", "python", "manage.py", "migrate", "--noinput"],
            cwd=project_path,
            capture_output=True,
            text=True,
            env=build_isolated_poetry_env(
                {
                    "DJANGO_SETTINGS_MODULE": f"{project_name}.settings.test_e2e",
                    "QS_ALLOW_BYPASSRLS": "1",
                    "QS_NOTIFICATIONS_WEBHOOK_SECRET": (
                        "whsec_YWFhYWFhYWFhYWFhYWFhYQ=="
                    ),
                }
            ),
        )
        assert migrate_result.returncode != 0, (
            "manage.py migrate should refuse to start while the stray "
            "TenantManager model is installed but exited 0:\n"
            f"stdout: {migrate_result.stdout}\n"
            f"stderr: {migrate_result.stderr}"
        )
        migrate_output = migrate_result.stdout + migrate_result.stderr
        assert "UnprotectedModel" in migrate_output, (
            f"The startup refusal should name the model:\n{migrate_output}"
        )

    def test_generated_project_python_ruff_check(self, tmp_path):
        """Generated Python project should pass Ruff lint check."""
        from quickscale_core.generator import ProjectGenerator

        project_name = "quality_ruff_check"
        project_path = tmp_path / project_name
        ProjectGenerator(theme="showcase_react").generate(project_name, project_path)

        result = self._run_repo_poetry_command(
            ["ruff", "check", str(project_path)],
            timeout=120,
        )
        assert result.returncode == 0, (
            f"ruff check failed:\n{result.stderr}\n{result.stdout}"
        )

    def test_generated_project_python_ruff_format_check(self, tmp_path):
        """Generated Python project should pass Ruff formatter check mode."""
        from quickscale_core.generator import ProjectGenerator

        project_name = "quality_ruff_format"
        project_path = tmp_path / project_name
        ProjectGenerator(theme="showcase_react").generate(project_name, project_path)

        result = self._run_repo_poetry_command(
            ["ruff", "format", "--check", str(project_path)],
            timeout=120,
        )
        assert result.returncode == 0, (
            f"ruff format --check failed:\n{result.stderr}\n{result.stdout}"
        )

    def test_generated_project_python_mypy_check(self, tmp_path):
        """Generated Python project should pass mypy type checking."""
        from quickscale_core.generator import ProjectGenerator

        project_name = "quality_mypy"
        project_path = tmp_path / project_name
        ProjectGenerator(theme="showcase_react").generate(project_name, project_path)

        current_pythonpath = os.environ.get("PYTHONPATH", "")
        pythonpath = (
            f"{project_path}:{current_pythonpath}"
            if current_pythonpath
            else str(project_path)
        )
        env = {**os.environ, "PYTHONPATH": pythonpath}

        command = [
            "mypy",
            "--config-file",
            str(project_path / "pyproject.toml"),
            "--cache-dir",
            str(tmp_path / ".mypy_cache"),
            "--show-traceback",
            str(project_path / project_name),
        ]
        result = self._run_repo_poetry_command(command, env=env, timeout=180)
        if "INTERNAL ERROR" in result.stderr + result.stdout:
            # mypy 2.3 intermittently crashes on the hosted runner.  A crash is a
            # tool fault, not a type error, so retry once from a cold cache; a real
            # type error still fails, and a repeated crash fails with its traceback.
            shutil.rmtree(tmp_path / ".mypy_cache", ignore_errors=True)
            result = self._run_repo_poetry_command(command, env=env, timeout=180)
        assert result.returncode == 0, f"mypy failed:\n{result.stderr}\n{result.stdout}"

    def test_generated_lint_script_python_and_frontend(self, tmp_path):
        """Generated lint script should work for both python and frontend modes."""
        from quickscale_core.generator import ProjectGenerator

        project_name = "lint_script_parity"
        project_path = tmp_path / project_name
        ProjectGenerator(theme="showcase_react").generate(project_name, project_path)

        python_cmd = (
            f"cd {shlex.quote(str(project_path))} && "
            "POETRY_VIRTUALENVS_CREATE=false ./scripts/lint.sh --python"
        )
        python_result = self._run_repo_poetry_command(
            ["bash", "-lc", python_cmd],
            timeout=300,
        )
        assert python_result.returncode == 0, (
            f"scripts/lint.sh --python failed:\n"
            f"{python_result.stderr}\n{python_result.stdout}"
        )

        self._ensure_pnpm_available()

        frontend_cmd = (
            f"cd {shlex.quote(str(project_path))} && "
            "POETRY_VIRTUALENVS_CREATE=false ./scripts/lint.sh --frontend"
        )
        frontend_result = self._run_repo_poetry_command(
            ["bash", "-lc", frontend_cmd],
            timeout=600,
        )
        combined_output = f"{frontend_result.stdout}\n{frontend_result.stderr}"
        if frontend_result.returncode != 0 and _is_network_failure(combined_output):
            pytest.skip("npm registry is unreachable in this environment")

        assert frontend_result.returncode == 0, (
            f"scripts/lint.sh --frontend failed:\n"
            f"{frontend_result.stderr}\n{frontend_result.stdout}"
        )

    def test_complete_react_project_lifecycle(self, tmp_path, e2e_postgres_url):
        """
        Test full React lifecycle: generate → build frontend → serve → validate routes.
        """
        from quickscale_core.generator import ProjectGenerator

        generator = ProjectGenerator(theme="showcase_react")
        project_name = "e2e_react_project"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)
        self._install_project_dependencies(project_path)
        self._build_react_frontend(project_path)

        # Configure test database (creates settings/test_e2e.py)
        self._configure_test_database(project_path, project_name, e2e_postgres_url)
        self._run_migrations(project_path)
        self._collect_static(project_path)

        local_env = build_isolated_poetry_env(
            {"DJANGO_SETTINGS_MODULE": f"{project_name}.settings.test_e2e"}
        )
        check_result = subprocess.run(
            ["poetry", "run", "python", "manage.py", "check"],
            cwd=project_path,
            capture_output=True,
            text=True,
            env=local_env,
        )
        assert check_result.returncode == 0, (
            f"Django checks failed: {check_result.stderr}"
        )

        server_port = self._find_free_port()
        server_process = subprocess.Popen(
            [
                "poetry",
                "run",
                "python",
                "manage.py",
                "runserver",
                str(server_port),
                "--noreload",
            ],
            cwd=project_path,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=local_env,
            text=True,
            bufsize=1,
        )

        try:
            self._wait_for_server(
                f"http://localhost:{server_port}",
                timeout=30,
                server_process=server_process,
            )

            self._test_react_routes_render(server_port)
        finally:
            try:
                server_process.terminate()
                server_process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                server_process.kill()
                server_process.wait(timeout=2)

    def test_ci_workflow_is_valid(self, tmp_path):
        """Verify GitHub Actions CI workflow is valid YAML."""
        from quickscale_core.generator import ProjectGenerator

        generator = ProjectGenerator(theme="showcase_react")
        project_name = "ci_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        ci_file = project_path / ".github" / "workflows" / "ci.yml"
        assert ci_file.exists()

        ci_content = ci_file.read_text()
        assert "runs-on: ubuntu-24.04" in ci_content
        assert f'python-version: ["{PYTHON_PATCH_VERSION}"]' in ci_content
        assert "apt.postgresql.org" in ci_content
        assert "apt.postgresql.org.asc" in ci_content
        assert f"postgresql-client-{POSTGRES_VERSION}" in ci_content
        assert (
            f'echo "/usr/lib/postgresql/{POSTGRES_VERSION}/bin" >> "$GITHUB_PATH"'
            in ci_content
        )
        assert (
            f'test "$(command -v pg_dump)" = "/usr/lib/postgresql/{POSTGRES_VERSION}/bin/pg_dump"'
            in ci_content
        )
        assert (
            f'test "$(command -v pg_restore)" = "/usr/lib/postgresql/{POSTGRES_VERSION}/bin/pg_restore"'
            in ci_content
        )
        assert "pg_dump --version" in ci_content
        assert "pg_restore --version" in ci_content
        assert (
            "uses: codecov/codecov-action@303a32d7a59b442fa8d48b6a1cc6825c09c847a5 # v7.1.1"
            in ci_content
        )
        assert "files: ./coverage.xml" in ci_content
        assert "file: ./coverage.xml" not in ci_content
        assert "version: 11.18.0" in ci_content
        assert (
            f"if: matrix.python-version == '{PYTHON_PATCH_VERSION}' && "
            f"matrix.django-version == '{DJANGO_CI_MATRIX_VERSION}'" in ci_content
        )
        assert "3.13" not in ci_content
        assert "10.28.2" not in ci_content
        assert "codecov/codecov-action@v4" not in ci_content
        assert "codecov/codecov-action@v5" not in ci_content
        assert "permissions:" in ci_content
        assert "DATABASE_URL: postgres://postgres@localhost/postgres" in ci_content
        assert "gpg --dearmor" not in ci_content
        assert "gnupg" not in ci_content

        # Verify it's valid YAML
        import yaml

        with open(ci_file) as f:
            ci_config = yaml.safe_load(f)

        # Verify key CI elements exist
        assert "name" in ci_config
        assert "jobs" in ci_config
        assert ci_config["name"] == "CI"

    # Helper methods

    def _run_complete_theme_lifecycle(
        self,
        project_path: Path,
        project_name: str,
        postgres_url: str,
        page,
        tmp_path: Path,
        *,
        build_frontend: bool,
        screenshot_name: str,
    ) -> None:
        """Execute full lifecycle for a generated theme project."""
        # Phase 2: Install dependencies in the generated project
        self._install_project_dependencies(project_path)

        # React theme requires frontend build before collectstatic/browser assertions
        if build_frontend:
            self._build_react_frontend(project_path)

        # Phase 3: Configure database for E2E test
        self._configure_test_database(project_path, project_name, postgres_url)

        # Phase 4: Run Django management commands
        self._run_django_checks(project_path)
        self._run_migrations(project_path)
        self._collect_static(project_path)

        # Phase 5: Start development server in background
        server_port = self._find_free_port()
        server_process = self._start_dev_server(project_path, port=server_port)

        try:
            self._wait_for_server(
                f"http://localhost:{server_port}",
                timeout=30,
                server_process=server_process,
            )

            # Phase 6: Browser tests with Playwright
            self._test_homepage_loads(page, port=server_port)
            self._test_page_content(page, project_name, port=server_port)
            self._test_static_files_load(page, port=server_port)

            screenshot_path = tmp_path / screenshot_name
            page.screenshot(path=str(screenshot_path))
            assert screenshot_path.exists()

        finally:
            try:
                server_process.terminate()
                server_process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                server_process.kill()
                server_process.wait(timeout=2)

    def _find_free_port(self) -> int:
        """Find a free port by binding to port 0 and letting the OS assign one."""
        import socket

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            s.listen(1)
            port = s.getsockname()[1]
        return port

    def _ensure_port_free(self, port: int = 8000):
        """Ensure the specified port is free before starting server."""
        import socket

        # First, check if port is already free
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", port))
                print(f"✓ Port {port} is already free")
                return
        except OSError:
            pass  # Port is in use, try to free it

        # Try to kill any processes using the port
        result = subprocess.run(
            ["lsof", "-ti", f":{port}"],
            capture_output=True,
            text=True,
        )

        if result.returncode == 0 and result.stdout.strip():
            pids = result.stdout.strip().split("\n")
            for pid in pids:
                try:
                    subprocess.run(["kill", "-9", pid], check=True)
                    print(f"✓ Killed process {pid} on port {port}")
                except subprocess.CalledProcessError:
                    pass  # Process may have already terminated

        # Wait for port to actually be free (with timeout)
        max_wait = 10  # seconds (increased from 5)
        wait_interval = 0.2
        elapsed = 0

        while elapsed < max_wait:
            try:
                # Try to bind to the port to verify it's free
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.bind(("127.0.0.1", port))
                    # If we can bind, the port is free
                    print(f"✓ Port {port} is now free")
                    return
            except OSError:
                # Port is still in use, wait a bit
                time.sleep(wait_interval)
                elapsed += wait_interval

        # If we get here, port is still not free - raise an error
        raise RuntimeError(f"Port {port} is still in use after {max_wait} seconds")

    def _run_repo_poetry_command(
        self,
        args: list[str],
        timeout: int,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Run poetry command from quickscale_core package environment."""
        return subprocess.run(
            ["poetry", "run", *args],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )

    def _ensure_pnpm_available(self) -> None:
        """Ensure pnpm is installed and npm registry is reachable."""
        if shutil.which("pnpm") is None:
            pytest.skip("pnpm is not installed")

        try:
            probe = subprocess.run(
                ["pnpm", "view", "react", "version"],
                capture_output=True,
                text=True,
                timeout=20,
            )
        except subprocess.TimeoutExpired:
            pytest.skip("npm registry probe timed out in this environment")

        if probe.returncode != 0:
            combined_output = f"{probe.stdout}\n{probe.stderr}"
            if _is_network_failure(combined_output):
                pytest.skip("npm registry is unreachable in this environment")

    def _install_project_dependencies(self, project_path: Path):
        """Install dependencies in the generated project using poetry."""
        from test_generated_project_runtime import _pin_project_core_dependency

        _pin_project_core_dependency(project_path)
        # First, regenerate lock file to match current Python version
        poetry_env = build_isolated_poetry_env()
        lock_result = run_poetry_lock(project_path, env=poetry_env)
        lock_output = f"{lock_result.stdout}\n{lock_result.stderr}"
        if (
            lock_result.returncode != 0
            and lock_result.returncode != POETRY_TIMEOUT_EXIT_CODE
            and _is_poetry_network_failure(lock_output)
        ):
            pytest.skip("PyPI is unreachable in this environment")
        assert lock_result.returncode == 0, f"Poetry lock failed:\n{lock_output}"

        # Then install dependencies from the updated lock file
        install_result = run_poetry_install(project_path, env=poetry_env)
        install_output = f"{install_result.stdout}\n{install_result.stderr}"
        if (
            install_result.returncode != 0
            and install_result.returncode != POETRY_TIMEOUT_EXIT_CODE
            and _is_poetry_network_failure(install_output)
        ):
            pytest.skip("PyPI is unreachable in this environment")
        assert install_result.returncode == 0, (
            f"Poetry install failed:\n{install_output}"
        )

    def _get_local_repo_branch(self) -> str:
        """Return the current branch of the local maintainer repo."""
        result = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        )
        branch = result.stdout.strip()
        if not branch:
            # Detached HEAD fallback - subtree add accepts a commit-ish.
            return "HEAD"
        return branch

    def _embed_auth_and_orgs_via_subtree(self, project_path: Path) -> str:
        """Copy auth + orgs + notifications module content into the generated project.

        Sources the modules from ``quickscale_modules/`` into ``modules/`` so
        the layout matches generated-project expectations.  Orgs is embedded
        alongside auth because the auth manifest requires ``orgs`` — the auth
        module's views import ``quickscale_modules_orgs.models`` at import
        time — and notifications is embedded because orgs requires it (rule
        39), so the installed set satisfies every manifest's requirements.

        Returns the local repo branch name for logging continuity with callers
        that previously received a subtree branch label.
        """
        for module_name in ("auth", "orgs", "notifications"):
            _copytree_for_generated_project_smoke(
                REPO_ROOT / "quickscale_modules" / module_name,
                project_path / "modules" / module_name,
            )

        # Sanity-check that every embed actually landed.
        for module_name in ("auth", "orgs", "notifications"):
            module_dir = project_path / "modules" / module_name
            assert (module_dir / "module.yml").exists(), (
                f"{module_name} module manifest missing after copy"
            )
            assert (module_dir / "pyproject.toml").exists(), (
                f"{module_name} module pyproject.toml missing after copy"
            )
            assert (
                module_dir / "src" / f"quickscale_modules_{module_name}"
            ).is_dir(), f"{module_name} module source tree missing after copy"

        return self._get_local_repo_branch()

    def _write_quickscale_yml_with_auth(
        self,
        project_path: Path,
        project_name: str,
        theme: str,
        auth_options: dict[str, object],
        orgs_options: dict[str, object] | None = None,
        notifications_options: dict[str, object] | None = None,
    ) -> None:
        """Write a minimal quickscale.yml that declares auth + orgs + notifications.

        Org is included because the auth manifest declares
        ``required_modules: [orgs]`` — the auth module's views import
        ``quickscale_modules_orgs.models`` at import time — and notifications
        because orgs requires it, so the installed set satisfies rule 39.
        """
        import yaml

        if orgs_options is None:
            orgs_options = {"mode": "solo"}
        if notifications_options is None:
            from quickscale_cli.commands.module_config import (
                default_module_config_from_manifest,
            )

            notifications_options = default_module_config_from_manifest("notifications")

        config_payload = {
            "version": "1",
            "project": {
                "slug": project_name,
                "package": project_name,
                "theme": theme,
            },
            "docker": {"start": False},
            "modules": {
                "auth": dict(auth_options),
                "orgs": dict(orgs_options),
                "notifications": dict(notifications_options),
            },
        }
        rendered = yaml.safe_dump(
            config_payload,
            sort_keys=False,
            default_flow_style=False,
        )
        (project_path / "quickscale.yml").write_text(rendered)

    def _sync_module_dependencies(
        self,
        project_path: Path,
        auth_options: dict[str, object],
        orgs_options: dict[str, object] | None = None,
        notifications_options: dict[str, object] | None = None,
    ) -> None:
        """Add embedded auth + orgs + notifications as Poetry path dependencies.

        Regenerating managed wiring only writes settings/URL files; it does
        not register the module with Poetry. Without this step the module's
        Python packages are not importable from the generated project venv.

        Org is synced alongside auth because the auth manifest declares
        ``required_modules: [orgs]`` — the auth module's views import
        ``quickscale_modules_orgs.models`` at import time — and notifications
        because orgs requires it, so the installed set satisfies rule 39.
        """
        from quickscale_cli.utils._dependency_sync_ops import (
            sync_project_module_dependencies,
        )

        if orgs_options is None:
            orgs_options = {"mode": "solo"}
        if notifications_options is None:
            from quickscale_cli.commands.module_config import (
                default_module_config_from_manifest,
            )

            notifications_options = default_module_config_from_manifest("notifications")

        sync_result = sync_project_module_dependencies(
            project_path,
            {
                "auth": auth_options,
                "orgs": orgs_options,
                "notifications": notifications_options,
            },
        )
        assert "quickscale-module-auth" in sync_result.added_path_dependencies, (
            "sync_project_module_dependencies did not register the auth module "
            f"as a path dependency: {sync_result}"
        )
        assert "quickscale-module-orgs" in sync_result.added_path_dependencies, (
            "sync_project_module_dependencies did not register the orgs module "
            f"as a path dependency: {sync_result}"
        )
        assert (
            "quickscale-module-notifications" in sync_result.added_path_dependencies
        ), (
            "sync_project_module_dependencies did not register the notifications "
            f"module as a path dependency: {sync_result}"
        )

    def _regenerate_wiring(self, project_path: Path) -> None:
        """Regenerate managed settings/URL wiring for all embedded modules."""
        from quickscale_cli.utils.module_wiring_manager import (
            regenerate_managed_wiring,
        )

        success, message = regenerate_managed_wiring(project_path)
        assert success, f"regenerate_managed_wiring failed: {message}"

    def _build_react_frontend(self, project_path: Path) -> None:
        """Install, type-check, and build React frontend assets."""
        self._ensure_pnpm_available()
        frontend_path = project_path / "frontend"

        install_result: subprocess.CompletedProcess[str] | None = None
        install_attempts = 2
        install_timeout_seconds = 300

        for attempt in range(1, install_attempts + 1):
            try:
                install_result = subprocess.run(
                    ["pnpm", "install"],
                    cwd=frontend_path,
                    capture_output=True,
                    text=True,
                    timeout=install_timeout_seconds,
                )
            except subprocess.TimeoutExpired as exc:
                timeout_output = _timeout_output(exc)
                if _is_network_failure(timeout_output):
                    if attempt == install_attempts:
                        pytest.skip("npm registry is unreachable in this environment")
                    time.sleep(2)
                    continue
                raise AssertionError(
                    f"pnpm install timed out after {install_timeout_seconds}s"
                ) from exc

            combined_install_output = (
                f"{install_result.stdout}\n{install_result.stderr}"
            )
            if install_result.returncode == 0:
                break
            if _is_network_failure(combined_install_output):
                if attempt == install_attempts:
                    pytest.skip("npm registry is unreachable in this environment")
                time.sleep(2)
                continue
            raise AssertionError(f"pnpm install failed: {install_result.stderr}")

        assert install_result is not None
        assert install_result.returncode == 0, "pnpm install failed"

        typecheck_result = subprocess.run(
            ["pnpm", "run", "type-check"],
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=240,
        )
        assert typecheck_result.returncode == 0, (
            f"pnpm type-check failed: {typecheck_result.stderr}"
        )

        build_result = subprocess.run(
            ["pnpm", "run", "build"],
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=240,
        )
        assert build_result.returncode == 0, f"pnpm build failed: {build_result.stderr}"

    def _configure_test_database(
        self, project_path: Path, project_name: str, postgres_url: str
    ):
        """Configure generated project to use test PostgreSQL database.

        Database name, user, password, host, and port are all extracted
        from *postgres_url* — no fixed defaults — ensuring every caller
        gets a fully isolated per-test database.
        """
        # Create a test settings file that uses the test database
        test_settings = project_path / project_name / "settings" / "test_e2e.py"

        parsed = urllib.parse.urlparse(postgres_url)
        db_host = parsed.hostname or "localhost"
        db_port = str(parsed.port or "5432")
        db_name = parsed.path.lstrip("/") if parsed.path else "test_db"
        db_user = parsed.username or "test_user"
        db_password = parsed.password or "test_password"

        settings_content = f'''"""E2E test settings - uses test PostgreSQL."""
from .base import *

DATABASES = {{
    'default': {{
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': '{db_name}',
        'USER': '{db_user}',
        'PASSWORD': '{db_password}',
        'HOST': '{db_host}',
        'PORT': '{db_port}',
    }}
}}

# Disable debug for E2E tests
DEBUG = False
ALLOWED_HOSTS = ['localhost', '127.0.0.1', 'testserver']

# Use in-memory cache for testing
CACHES = {{
    'default': {{
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    }}
}}

# Override staticfiles storage for test/e2e context — no collectstatic is
# run before the dev server starts.  Without this override, any template
# referencing a static asset (e.g. ``images/favicon.svg`` in the auth
# login page) triggers:
#   ValueError: Missing staticfiles manifest entry for 'images/favicon.svg'
# This matches the pattern in
# ``test_generated_project_runtime.py::_write_postgres_test_settings``.
STORAGES = {{
    'default': {{
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    }},
    'staticfiles': {{
        'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
    }},
}}

# Override logging to use console only (no file logging in tests)
LOGGING = {{
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {{
        'verbose': {{
            'format': '{{levelname}} {{asctime}} {{module}} {{message}}',
            'style': '{{',
        }},
    }},
    'handlers': {{
        'console': {{
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
        }},
    }},
    'root': {{
        'handlers': ['console'],
        'level': 'INFO',
    }},
    'loggers': {{
        'django': {{
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        }},
    }},
}}
'''
        test_settings.write_text(settings_content)

    def _run_django_checks(self, project_path: Path):
        """Run Django system checks."""
        result = subprocess.run(
            ["poetry", "run", "python", "manage.py", "check"],
            cwd=project_path,
            capture_output=True,
            text=True,
            env=build_isolated_poetry_env(
                {"DJANGO_SETTINGS_MODULE": f"{project_path.name}.settings.test_e2e"}
            ),
        )
        assert result.returncode == 0, f"Django checks failed: {result.stderr}"

    def _run_migrations(
        self,
        project_path: Path,
        env_overrides: dict[str, str] | None = None,
    ):
        """Run database migrations.

        Args:
        ----
            project_path: Path to the generated project.
            env_overrides: Optional additional env vars merged into the
                subprocess environment. These override any existing
                environment variables with the same key.

        """
        env = build_isolated_poetry_env(
            {
                "DJANGO_SETTINGS_MODULE": f"{project_path.name}.settings.test_e2e",
                **(env_overrides or {}),
            }
        )

        result = subprocess.run(
            ["poetry", "run", "python", "manage.py", "migrate", "--noinput"],
            cwd=project_path,
            capture_output=True,
            text=True,
            env=env,
        )
        assert result.returncode == 0, f"Migrations failed: {result.stderr}"

    def _collect_static(self, project_path: Path):
        """Collect static files."""
        result = subprocess.run(
            ["poetry", "run", "python", "manage.py", "collectstatic", "--noinput"],
            cwd=project_path,
            capture_output=True,
            text=True,
            env=build_isolated_poetry_env(
                {"DJANGO_SETTINGS_MODULE": f"{project_path.name}.settings.test_e2e"}
            ),
        )
        assert result.returncode == 0, f"collectstatic failed: {result.stderr}"

    def _start_dev_server(
        self,
        project_path: Path,
        port: int = 8000,
        env_overrides: dict[str, str] | None = None,
    ):
        """Start Django development server in background.

        Args:
        ----
            project_path: Path to the generated project.
            port: TCP port for the dev server.
            env_overrides: Optional additional env vars merged into the
                subprocess environment. These override any existing
                environment variables with the same key.

        """
        env = build_isolated_poetry_env(
            {
                "DJANGO_SETTINGS_MODULE": f"{project_path.name}.settings.test_e2e",
                **(env_overrides or {}),
            }
        )

        # Start server without capturing output so we can see errors
        return subprocess.Popen(
            [
                "poetry",
                "run",
                "python",
                "manage.py",
                "runserver",
                str(port),
                "--noreload",
            ],
            cwd=project_path,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,  # Merge stderr into stdout for easier debugging
            env=env,
            text=True,
            bufsize=1,  # Line buffered
        )

    def _wait_for_server(self, url: str, timeout: int = 30, server_process=None):
        """
        Wait for server to be responsive.

        Args:
        ----
            url: URL to check
            timeout: Maximum seconds to wait (default 30)
            server_process: Optional Popen object to check if process crashed

        """
        import urllib.error
        import urllib.request

        start_time = time.time()
        last_error = None

        while time.time() - start_time < timeout:
            # Check if server process crashed
            if server_process and server_process.poll() is not None:
                # Process has terminated - capture output for debugging
                output = server_process.stdout.read() if server_process.stdout else ""
                exit_code = server_process.returncode
                raise RuntimeError(
                    f"Server process terminated unexpectedly with exit code {exit_code}.\n"
                    f"Output:\n{output}"
                )

            try:
                urllib.request.urlopen(url, timeout=1)
                return
            except (urllib.error.URLError, OSError) as e:
                last_error = e
                time.sleep(0.5)

        # Timeout - provide helpful error message
        error_msg = f"Server did not start within {timeout} seconds."
        if server_process and server_process.stdout:
            # Try to get some output for debugging
            output_lines = []
            try:
                for _ in range(
                    80
                ):  # Read up to 80 lines (bounded increase for diagnostics)
                    line = server_process.stdout.readline()
                    if not line:
                        break
                    output_lines.append(line)
                if output_lines:
                    error_msg += f"\n\nServer output:\n{''.join(output_lines)}"
            except Exception:
                pass

        if last_error:
            error_msg += f"\n\nLast connection error: {last_error}"

        raise TimeoutError(error_msg)

    def _test_homepage_loads(self, page, port: int = 8000):
        """Test that homepage loads successfully."""
        response = page.goto(f"http://localhost:{port}")
        assert response.status == 200, f"Homepage returned status {response.status}"

    def _test_page_content(self, page, project_name: str, port: int = 8000):
        """Test that page contains expected content."""
        page.goto(f"http://localhost:{port}")

        # Verify page has a title
        assert page.title(), "Page should have a title"

        # Verify body content exists
        body = page.locator("body")
        assert body.is_visible(), "Body should be visible"

    def _test_static_files_load(self, page, port: int = 8000):
        """Test that static files (CSS) load successfully."""
        page.goto(f"http://localhost:{port}")

        # Check if any CSS files are linked
        css_links = page.locator('link[rel="stylesheet"]')

        # If CSS files exist, verify they load
        if css_links.count() > 0:
            first_css = css_links.first
            href = first_css.get_attribute("href")

            # Navigate to CSS file to verify it loads
            if href:
                response = page.goto(f"http://localhost:{port}{href}")
                assert response.status == 200, f"CSS file failed to load: {href}"

    def _test_react_routes_render(self, port: int = 8000):
        """The theme routes render Django templates; an undeclared URL returns 404."""
        import urllib.error
        import urllib.request

        for path in ("/", "/settings"):
            url = f"http://localhost:{port}{path}"
            response = urllib.request.urlopen(url, timeout=10)
            assert response.status == 200, f"Route failed: {url}"

            html = response.read().decode("utf-8")
            assert "<!doctype html>" in html.lower(), f"Full document missing: {url}"
            assert '<div id="root"></div>' not in html, (
                f"Retired SPA root rendered for route: {url}"
            )
            assert "frontend/assets/index.css" in html, (
                f"Compiled stylesheet not referenced for route: {url}"
            )
            assert "frontend/assets/index.js" not in html, (
                f"Retired SPA bundle referenced for route: {url}"
            )

        with pytest.raises(urllib.error.HTTPError) as excinfo:
            urllib.request.urlopen(
                f"http://localhost:{port}/this-route-does-not-exist", timeout=10
            )
        assert excinfo.value.code == 404


def test_collect_static_uses_isolated_poetry_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Generated-project collectstatic must strip ambient Poetry state."""
    from unittest.mock import patch

    fake_venv = "/home/victor/code/quickscale/.venv"
    monkeypatch.setenv("VIRTUAL_ENV", fake_venv)
    monkeypatch.setenv("POETRY_ACTIVE", "1")
    monkeypatch.setenv("PATH", f"{fake_venv}/bin:/usr/bin:/bin")
    completed = subprocess.CompletedProcess([], 0, stdout="", stderr="")

    with patch.object(subprocess, "run", return_value=completed) as mock_run:
        TestFullE2EWorkflow()._collect_static(tmp_path)

    assert mock_run.call_count == 1
    passed_env = mock_run.call_args.kwargs["env"]
    assert "VIRTUAL_ENV" not in passed_env
    assert "POETRY_ACTIVE" not in passed_env
    assert f"{fake_venv}/bin" not in passed_env["PATH"].split(os.pathsep)
    assert passed_env["POETRY_VIRTUALENVS_IN_PROJECT"] == "true"
    assert passed_env["DJANGO_SETTINGS_MODULE"] == f"{tmp_path.name}.settings.test_e2e"


def test_lifecycle_install_timeout_is_not_a_network_skip(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A lifecycle command deadline fails with both streams instead of skipping."""
    import test_generated_project_runtime

    monkeypatch.setattr(
        test_generated_project_runtime,
        "_pin_project_core_dependency",
        lambda _path: None,
    )
    lock_success = subprocess.CompletedProcess(
        ["poetry", "lock"], 0, stdout="", stderr=""
    )
    install_timeout = subprocess.CompletedProcess(
        ["poetry", "install", "--no-interaction"],
        POETRY_TIMEOUT_EXIT_CODE,
        stdout="install progress",
        stderr="install timed out after 600 s\nConnection error; retrying",
    )
    monkeypatch.setattr(
        sys.modules[__name__], "run_poetry_lock", lambda *_args, **_kwargs: lock_success
    )
    monkeypatch.setattr(
        sys.modules[__name__],
        "run_poetry_install",
        lambda *_args, **_kwargs: install_timeout,
    )

    with pytest.raises(AssertionError) as failure:
        TestFullE2EWorkflow()._install_project_dependencies(tmp_path)

    message = str(failure.value)
    assert "install progress" in message
    assert "Connection error; retrying" in message
    assert "timed out after 600 s" in message


def test_repo_poetry_command_remains_ambient() -> None:
    """Maintainer-repository Poetry commands intentionally inherit the environment."""
    from unittest.mock import patch

    completed = subprocess.CompletedProcess([], 0, stdout="", stderr="")
    with patch.object(subprocess, "run", return_value=completed) as mock_run:
        TestFullE2EWorkflow()._run_repo_poetry_command(["python", "--version"], 10)

    assert mock_run.call_args.kwargs["env"] is None


@pytest.mark.e2e
class TestModuleEmbedE2E(TestFullE2EWorkflow):
    """End-to-end coverage for the full module embed workflow.

    Validates: generate -> real git subtree embed -> wiring regeneration ->
    Django boots -> module URL responds, for the auth module in both the
    HTML and React starter themes.

    The auth module's wiring spec (see manifest adapter for auth)
    mounts allauth and the module's own URLs at the ``accounts/`` prefix,
    so the login URL served by the module is ``/accounts/login/``.
    """

    def _run_git(
        self, project_path: Path, *args: str
    ) -> subprocess.CompletedProcess[str]:
        """Run a git command inside the generated project directory."""
        return subprocess.run(
            ["git", *args],
            cwd=project_path,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def _assert_auth_url_responds(
        self, server_process, port: int, timeout: int = 20
    ) -> None:
        """Hit the auth module's login URL and assert a 200 response.

        Note: the auth module's wiring spec mounts allauth and the module's
        own URLs at the ``accounts/`` prefix, so the login URL is
        ``/accounts/login/`` (not ``/auth/login/``).
        """
        import urllib.error
        import urllib.request

        url = f"http://localhost:{port}/accounts/login/"
        start = time.time()
        last_error: Exception | None = None

        while time.time() - start < timeout:
            if server_process.poll() is not None:
                output = ""
                if server_process.stdout is not None:
                    output = server_process.stdout.read()
                raise RuntimeError(
                    f"Server process exited with code "
                    f"{server_process.returncode} before responding.\n"
                    f"Output:\n{output}"
                )
            try:
                response = urllib.request.urlopen(url, timeout=2)
                if response.status == 200:
                    return
                last_error = AssertionError(
                    f"Auth login URL returned status {response.status}: {url}"
                )
            except urllib.error.HTTPError as exc:
                last_error = AssertionError(
                    f"Auth login URL returned status {exc.code}: {url}"
                )
            except (urllib.error.URLError, OSError) as exc:
                last_error = exc
            time.sleep(0.5)

        raise AssertionError(
            f"Auth login URL {url} did not respond with 200 within {timeout}s. "
            f"Last error: {last_error}"
        )

    def _run_module_embed_lifecycle(
        self,
        project_path: Path,
        project_name: str,
        theme: str,
        postgres_url: str,
        *,
        build_frontend: bool,
        subtree_branch: str,
    ) -> None:
        """Execute the embed -> wire -> boot -> serve -> assert lifecycle."""
        from quickscale_cli.commands.module_config import (
            default_module_config_from_manifest,
        )

        auth_options = default_module_config_from_manifest("auth")

        # Declarative config + managed wiring + path-dependency registration.
        # Org is handled alongside auth because the auth manifest declares
        # ``required_modules: [orgs]`` — the auth module's views import
        # ``quickscale_modules_orgs.models`` at import time.
        self._write_quickscale_yml_with_auth(
            project_path, project_name, theme, auth_options
        )
        self._sync_module_dependencies(project_path, auth_options)
        self._regenerate_wiring(project_path)

        # Install resolved dependencies (poetry lock + install).
        self._install_project_dependencies(project_path)

        if build_frontend:
            self._build_react_frontend(project_path)

        self._configure_test_database(project_path, project_name, postgres_url)
        # The generated-project test PostgreSQL role is a bootstrap superuser
        # with BYPASSRLS, so ``quickscale_modules_orgs.checks.check_rls_role()``
        # aborts unless QS_ALLOW_BYPASSRLS is set. Pass the escape-hatch
        # env var to both the migration and dev-server subprocesses, scoped
        # per-call so no ambient env leakage occurs.
        self._run_migrations(
            project_path,
            env_overrides={
                "QS_ALLOW_BYPASSRLS": "1",
                "QS_NOTIFICATIONS_WEBHOOK_SECRET": ("whsec_YWFhYWFhYWFhYWFhYWFhYQ=="),
            },
        )

        server_port = self._find_free_port()
        server_process = self._start_dev_server(
            project_path,
            port=server_port,
            env_overrides={
                "QS_ALLOW_BYPASSRLS": "1",
                "QS_NOTIFICATIONS_WEBHOOK_SECRET": ("whsec_YWFhYWFhYWFhYWFhYWFhYQ=="),
            },
        )

        try:
            self._wait_for_server(
                f"http://localhost:{server_port}",
                timeout=30,
                server_process=server_process,
            )
            self._assert_auth_url_responds(server_process, server_port)
        finally:
            try:
                server_process.terminate()
                server_process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                server_process.kill()
                server_process.wait(timeout=2)
        # Silence the unused-argument warning while keeping the branch label
        # visible in test logs.
        _ = subtree_branch

    def test_auth_module_embed_backend_only(self, tmp_path, e2e_postgres_url):
        """Validate the full auth embed workflow for the React theme (backend-only).

        Auth requires orgs per its manifest, so both modules are embedded.
        Frontend build is skipped for this variant.
        """
        from quickscale_core.generator import ProjectGenerator

        project_name = "embed_auth_backend"
        project_path = tmp_path / project_name

        ProjectGenerator(theme="showcase_react").generate(project_name, project_path)

        subtree_branch = self._embed_auth_and_orgs_via_subtree(project_path)

        self._run_module_embed_lifecycle(
            project_path=project_path,
            project_name=project_name,
            theme="showcase_react",
            postgres_url=e2e_postgres_url,
            build_frontend=False,
            subtree_branch=subtree_branch,
        )

    def test_auth_module_embed_react_theme(self, tmp_path, e2e_postgres_url):
        """Validate the full auth embed workflow for the showcase_react theme.

        Auth requires orgs per its manifest, so both modules are embedded.
        """
        from quickscale_core.generator import ProjectGenerator

        project_name = "embed_auth_react"
        project_path = tmp_path / project_name

        ProjectGenerator(theme="showcase_react").generate(project_name, project_path)

        subtree_branch = self._embed_auth_and_orgs_via_subtree(project_path)

        self._run_module_embed_lifecycle(
            project_path=project_path,
            project_name=project_name,
            theme="showcase_react",
            postgres_url=e2e_postgres_url,
            build_frontend=True,
            subtree_branch=subtree_branch,
        )


@pytest.mark.e2e
class TestDockerIntegration:
    """Test Docker-related functionality."""

    @pytest.mark.e2e
    def test_backend_image_reuse_and_warm_build(self, tmp_path, docker_available):
        """Measure one cold/no-cache start against two plain warm starts."""
        from quickscale_core.generator import ProjectGenerator
        from test_generated_project_runtime import _pin_project_core_dependency

        helper = TestFullE2EWorkflow()
        project_name = "retention_warm_build"
        project_path = tmp_path / project_name
        ProjectGenerator(theme="showcase_react").generate(project_name, project_path)
        # The checkout's core version is unpublished, so the lockstep pin must
        # resolve from the local wheel before the image build can install it.
        _pin_project_core_dependency(project_path)
        # The core test lane sets QS_SKIP_POETRY_LOCK=1 for hermetic generation.
        # A production generation always writes poetry.lock and the emitted
        # Dockerfile copies it without a wildcard, so create the lock here
        # before the image build reads the project.
        lock_result = run_poetry_lock(
            project_path,
            env=build_isolated_poetry_env(),
        )
        assert lock_result.returncode == 0, (
            "poetry lock failed after pinning the local lockstep wheels: "
            f"{lock_result.stdout}\n{lock_result.stderr}"
        )

        scope = os.environ.get("_QS_E2E_RESOURCE_SCOPE", "retention-warm-build")
        # The lane scope labels every resource for cleanup, but the Compose
        # namespace must be unique per checkout: the namespace owner guard
        # refuses a second checkout using the same name, and each test is its
        # own generated project.
        compose_project = f"{scope[:40]}-{project_name}"[:63]
        port, frontend_port = _e2e_host_ports(helper._find_free_port)
        env = {
            **os.environ,
            "COMPOSE_PROJECT_NAME": compose_project,
            "QS_RESOURCE_PREFIX": scope,
            "_QS_E2E_RESOURCE_SCOPE": scope,
            "PORT": str(port),
            "QS_FRONTEND_HOST_PORT": str(frontend_port),
        }

        def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                ["poetry", "run", "quickscale", *args],
                cwd=project_path,
                capture_output=True,
                text=True,
                env=env,
                timeout=1800,
            )

        def reset() -> None:
            down = run_cli("down", "--volumes")
            assert down.returncode == 0, down.stderr
            helper._ensure_port_free(port)

        durations: list[float] = []
        try:
            for iteration in range(3):
                reset()
                started = time.monotonic()
                up_args = ("up", "--no-cache") if iteration == 0 else ("up",)
                up = run_cli(*up_args)
                assert up.returncode == 0, up.stderr
                migrate = run_cli("manage", "migrate", "--noinput")
                assert migrate.returncode == 0, migrate.stderr
                durations.append(time.monotonic() - started)
                if iteration > 0:
                    assert "--build" not in up.stdout
            assert len(durations) == 3
            if os.environ.get("_QS_TIMING_ACCEPTANCE") == "1":
                cold, warm_one, warm_two = durations
                warm_variability = abs(warm_one - warm_two)
                assert warm_one < cold and warm_two < cold
                assert cold - max(warm_one, warm_two) > warm_variability
        finally:
            # Retained for diagnosis in no-cleanup mode; the per-iteration
            # resets above are measurement steps and always run.
            if os.environ.get("_QS_E2E_NO_CLEANUP") != "1":
                reset()

    @pytest.mark.e2e
    def test_frontend_builder_install_retry_recovers_in_docker_build(
        self, tmp_path, docker_available
    ):
        """A stubbed first frontend install attempt fails and the build recovers.

        The shim sits outside the managed frontend-install region, so the
        delivered loop text runs unchanged: attempt 1 fails fast, attempt 2
        delegates to real pnpm, and the non-interactive build continues
        through the frontend build and static collection. Serving the
        collected asset over HTTP through production settings is proved by
        the React Docker integration node in the CLI suite; this node proves
        the image build itself recovers and collects the nested asset.
        """
        from quickscale_core.generator import ProjectGenerator
        from test_generated_project_runtime import _pin_project_core_dependency

        project_name = "frontend_retry_build"
        project_path = tmp_path / project_name
        ProjectGenerator(theme="showcase_react").generate(project_name, project_path)
        # The checkout's core version is unpublished, so the lockstep pin must
        # resolve from the local wheel before the image build can install it,
        # and the emitted Dockerfile requires a poetry.lock in the context.
        _pin_project_core_dependency(project_path)
        lock_result = run_poetry_lock(
            project_path,
            env=build_isolated_poetry_env(),
        )
        assert lock_result.returncode == 0, (
            "poetry lock failed after pinning the local lockstep wheels: "
            f"{lock_result.stdout}\n{lock_result.stderr}"
        )

        public_asset = (
            project_path / "frontend" / "public" / "images" / "nested-public-probe.txt"
        )
        public_asset.parent.mkdir(parents=True)
        public_asset.write_text("nested public probe\n", encoding="utf-8")

        shim_path = project_path / "frontend-install-retry-stub"
        shim_path.write_text(
            "#!/bin/sh\n"
            "# Fail only the first pnpm invocation; delegate the rest to pnpm.\n"
            "marker=/tmp/frontend-install-retry-stub-done\n"
            'if [ ! -f "$marker" ]; then\n'
            '    touch "$marker"\n'
            '    echo "frontend install retry stub: failing first attempt" >&2\n'
            "    exit 1\n"
            "fi\n"
            'exec corepack pnpm "$@"\n',
            encoding="utf-8",
        )
        dockerfile_path = project_path / "Dockerfile"
        dockerfile = dockerfile_path.read_text(encoding="utf-8")
        corepack_line = "RUN corepack enable\n"
        assert dockerfile.count(corepack_line) == 1
        dockerfile_path.write_text(
            dockerfile.replace(
                corepack_line,
                corepack_line
                + "COPY frontend-install-retry-stub /opt/frontend-retry-bin/pnpm\n"
                + "RUN chmod +x /opt/frontend-retry-bin/pnpm\n"
                + 'ENV PATH="/opt/frontend-retry-bin:${PATH}"\n',
            ),
            encoding="utf-8",
        )

        scope = (
            os.environ.get("_QS_E2E_RESOURCE_SCOPE") or f"frontend-retry-{os.getpid()}"
        )
        assert re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", scope), scope
        image_ref = f"quickscale-frontend-retry-e2e:{scope}"
        try:
            # The frontend-builder stage must execute fresh on every run:
            # a warm layer cache would replay the install RUN without
            # emitting the retry lines this proof asserts.
            build = subprocess.run(
                [
                    "docker",
                    "build",
                    "--progress=plain",
                    "--no-cache-filter",
                    "frontend-builder",
                    "-t",
                    image_ref,
                    "--label",
                    "com.quickscale.owner=quickscale",
                    "--label",
                    "com.quickscale.lifecycle=e2e",
                    "--label",
                    f"com.quickscale.scope={scope}",
                    ".",
                ],
                cwd=project_path,
                capture_output=True,
                text=True,
                timeout=1800,
            )
            build_output = f"{build.stdout}\n{build.stderr}"
            assert build.returncode == 0, (
                f"Docker build failed:\n{build_output[-8000:]}"
            )
            assert "frontend install retry stub: failing first attempt" in build_output
            assert "Attempt 1 of 3" in build_output
            assert "Attempt 2 of 3" in build_output
            assert "retrying in 5 seconds" in build_output

            collected = subprocess.run(
                [
                    "docker",
                    "run",
                    "--rm",
                    image_ref,
                    "python",
                    "-c",
                    "import pathlib; print(pathlib.Path("
                    "'/app/staticfiles/frontend/images/nested-public-probe.txt'"
                    ").read_text(), end='')",
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            assert collected.returncode == 0, (
                "nested public asset missing from the image's staticfiles: "
                f"{collected.stdout}{collected.stderr}"
            )
            assert collected.stdout == "nested public probe\n"
        finally:
            if os.environ.get("_QS_E2E_NO_CLEANUP") != "1":
                subprocess.run(
                    ["docker", "rmi", "-f", image_ref],
                    capture_output=True,
                    text=True,
                    timeout=120,
                )

    @pytest.mark.e2e
    def test_no_cleanup_diagnostic_probe(self, tmp_path, docker_available):
        """Retain labelled resources and readable logs only in no-cleanup mode."""
        from quickscale_core.generator import ProjectGenerator
        from test_generated_project_runtime import _pin_project_core_dependency

        helper = TestFullE2EWorkflow()
        project_name = "retention_no_cleanup_probe"
        project_path = tmp_path / project_name
        ProjectGenerator(theme="showcase_react").generate(project_name, project_path)
        # The checkout's core version is unpublished, so the lockstep pin must
        # resolve from the local wheel before the image build can install it.
        _pin_project_core_dependency(project_path)
        # The core test lane sets QS_SKIP_POETRY_LOCK=1 for hermetic generation.
        # A production generation always writes poetry.lock and the emitted
        # Dockerfile copies it without a wildcard, so create the lock here
        # before the image build reads the project.
        lock_result = run_poetry_lock(
            project_path,
            env=build_isolated_poetry_env(),
        )
        assert lock_result.returncode == 0, (
            "poetry lock failed after pinning the local lockstep wheels: "
            f"{lock_result.stdout}\n{lock_result.stderr}"
        )
        scope = os.environ.get("_QS_E2E_RESOURCE_SCOPE", "retention-no-cleanup")
        # The lane scope labels every resource for cleanup, but the Compose
        # namespace must be unique per checkout: the namespace owner guard
        # refuses a second checkout using the same name, and each test is its
        # own generated project.
        compose_project = f"{scope[:40]}-{project_name}"[:63]
        port, frontend_port = _e2e_host_ports(helper._find_free_port)
        env = {
            **os.environ,
            "COMPOSE_PROJECT_NAME": compose_project,
            "QS_RESOURCE_PREFIX": scope,
            "_QS_E2E_RESOURCE_SCOPE": scope,
            "PORT": str(port),
            "QS_FRONTEND_HOST_PORT": str(frontend_port),
        }
        up = subprocess.run(
            ["poetry", "run", "quickscale", "up"],
            cwd=project_path,
            capture_output=True,
            text=True,
            env=env,
            timeout=1800,
        )
        assert up.returncode == 0, up.stderr
        try:
            logs = subprocess.run(
                ["docker", "logs", f"{scope}_backend"],
                capture_output=True,
                text=True,
                timeout=60,
            )
            assert logs.returncode == 0, logs.stderr
        finally:
            if os.environ.get("_QS_E2E_NO_CLEANUP") != "1":
                down = subprocess.run(
                    ["poetry", "run", "quickscale", "down", "--volumes"],
                    cwd=project_path,
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=180,
                )
                assert down.returncode == 0, down.stderr

    def test_dockerfile_is_valid(self, tmp_path):
        """Verify Dockerfile can be built successfully."""
        from quickscale_core.generator import ProjectGenerator

        generator = ProjectGenerator(theme="showcase_react")
        project_name = "dockerfile_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        dockerfile = project_path / "Dockerfile"
        assert dockerfile.exists()

        # Verify Dockerfile has essential instructions
        content = dockerfile.read_text()
        assert "FROM python:" in content
        assert "WORKDIR" in content
        assert "COPY" in content
        assert "RUN" in content

    def test_gitignore_is_comprehensive(self, tmp_path):
        """Verify .gitignore includes common patterns."""
        from quickscale_core.generator import ProjectGenerator

        generator = ProjectGenerator(theme="showcase_react")
        project_name = "gitignore_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        gitignore = project_path / ".gitignore"
        assert gitignore.exists()

        content = gitignore.read_text()

        # Should ignore common Python patterns
        assert "__pycache__" in content or "*.pyc" in content
        assert ".env" in content
        assert "venv" in content or "env/" in content

        # Should ignore IDE files
        assert ".vscode" in content or ".idea" in content


@pytest.mark.e2e
class TestProductionReadiness:
    """Test production-readiness features of generated projects."""

    def test_security_settings_are_present(self, tmp_path):
        """Verify production security settings exist."""
        from quickscale_core.generator import ProjectGenerator

        generator = ProjectGenerator(theme="showcase_react")
        project_name = "security_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        prod_settings = project_path / project_name / "settings" / "production.py"
        assert prod_settings.exists()

        content = prod_settings.read_text()

        # Key security settings should be present
        assert "DEBUG = False" in content or "DEBUG=False" in content
        assert "SECURE_" in content  # SECURE_* settings
        assert "ALLOWED_HOSTS" in content

    def test_environment_variable_configuration(self, tmp_path):
        """Verify environment variable configuration exists."""
        from quickscale_core.generator import ProjectGenerator

        generator = ProjectGenerator(theme="showcase_react")
        project_name = "env_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        # Should have example .env file
        env_example = project_path / ".env.example"
        if env_example.exists():
            content = env_example.read_text()
            assert "SECRET_KEY" in content or "DJANGO_SECRET_KEY" in content
