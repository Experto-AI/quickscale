"""Tests for website migration maintainer tooling."""

import hashlib
import io
import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import quickscale_core.schema as schema_module
import quickscale_devtools.report_rendering as report_rendering
from quickscale_core.advisory_lock import AdvisoryLock
from quickscale_core.schema.state_schema import (
    ManagedFileRecord,
    ProjectState,
    QuickScaleState,
    StateManager,
)

from quickscale_devtools.website_migration import (
    WebsiteMigrationInput,
    _insert_missing_path_dependencies,
    _locate_toml_section_bounds,
    _write_validated_toml,
    parse_cli_args,
    plan_website_migration,
    run_website_migration,
    run_website_migration_cli,
)
from quickscale_devtools.website_migration.constants import VERIFICATION_COMMAND_SPECS
from quickscale_devtools.website_migration.services import (
    RecipientServicesRun,
    _anonymous_database_volumes,
    _database_override_path,
    _recipient_database_url,
    _write_database_override,
)
from quickscale_devtools.website_migration.symbol_merge import (
    append_missing_generated_symbols,
)
from quickscale_devtools.website_migration.project_environment import (
    project_ci_test_environment,
    project_declared_runtime_database_url,
)
from _website_migration_docker_doubles import (
    RESERVED_DATABASE_PORTS as _RESERVED_DATABASE_PORTS,
)

from quickscale_devtools.website_migration.verification_environment import (
    VerificationComposeIdentity,
    VerificationComposeService,
    VerificationComposeVolume,
    owned_verification_volumes,
    remove_owned_verification_volumes,
    resolve_verification_compose_identity,
    verification_compose_project_name,
)

EXPECTED_VERIFICATION_SEQUENCE = [
    (("poetry", "lock"), "poetry lock", "."),
    (("poetry", "install"), "poetry install", "."),
    (
        ("pnpm", "install", "--config.confirmModulesPurge=false"),
        "pnpm install",
        "frontend",
    ),
    (("pnpm", "build"), "pnpm build", "frontend"),
    (
        ("poetry", "run", "python", "manage.py", "migrate"),
        "poetry run python manage.py migrate",
        ".",
    ),
    (("poetry", "run", "pytest"), "poetry run pytest", "."),
    (("pnpm", "test"), "pnpm test", "frontend"),
]


def _compose_argv(
    recipient: Path, project_name: str, *tail: str, override: bool = False
) -> tuple[str, ...]:
    """Build an expected file-backed Compose argv (the identity resolution)."""
    argv = [
        "docker",
        "compose",
        "--project-name",
        project_name,
        "-f",
        str(recipient / "docker-compose.yml"),
    ]
    if override:
        argv.extend(["-f", str(_database_override_path(recipient, project_name))])
    argv.extend(tail)
    return tuple(argv)


def _compose_model_argv(project_name: str, *tail: str) -> tuple[str, ...]:
    """Build an expected frozen-model Compose argv (start or teardown)."""
    return ("docker", "compose", "--project-name", project_name, "-f", "-", *tail)


def _compose_project_name_from_calls(
    calls: list[tuple[tuple[str, ...], Path]],
) -> str:
    """Return the run-owned project name the lifecycle actually used."""
    for command, _cwd in calls:
        if command[:3] == ("docker", "compose", "--project-name"):
            return command[3]
    raise AssertionError(f"No run-owned Compose call was recorded: {calls}")


def _docker_inspect_result(
    command_tuple: tuple[str, ...],
) -> subprocess.CompletedProcess[str]:
    """Return the stub result for one docker inspect call."""
    inspect_format = command_tuple[3]
    if inspect_format == "{{.State.Health.Status}}":
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout="healthy", stderr=""
        )
    if "Config.Labels" in inspect_format:
        container = command_tuple[4]
        project = container.removesuffix("_db")
        return subprocess.CompletedProcess(
            command_tuple,
            0,
            stdout=json.dumps(
                {
                    "com.docker.compose.project": project,
                    "com.docker.compose.service": "db",
                }
            ),
            stderr="",
        )
    if "Config.Env" in inspect_format:
        return subprocess.CompletedProcess(
            command_tuple,
            0,
            stdout=json.dumps(
                [
                    "POSTGRES_DB=beta_site",
                    "POSTGRES_USER=postgres",
                    "POSTGRES_PASSWORD=postgres",
                ]
            ),
            stderr="",
        )
    if "Mounts" in inspect_format:
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout=json.dumps([]), stderr=""
        )
    if "NetworkSettings.Ports" in inspect_format:
        container = command_tuple[4]
        project = container.removesuffix("_db")
        database_port = _RESERVED_DATABASE_PORTS.get(project)
        if database_port is None:
            raise AssertionError(
                f"No reserved database publication was recorded for {project}."
            )
        return subprocess.CompletedProcess(
            command_tuple,
            0,
            stdout=json.dumps(
                {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": database_port}]}
            ),
            stderr="",
        )
    return subprocess.CompletedProcess(command_tuple, 0, stdout="true", stderr="")


_VERIFICATION_VOLUME_KEYS = ("postgres_data", "static_volume", "media_volume")


_VERIFICATION_DATABASE_PUBLICATION = re.compile(r"127\.0\.0\.1:(\d+):5432")


def _reserved_database_port(command_tuple: tuple[str, ...]) -> str | None:
    """Return the reserved loopback port the override file names, if any."""
    compose_files = [
        Path(command_tuple[index + 1])
        for index, token in enumerate(command_tuple[:-1])
        if token == "-f" and command_tuple[index + 1] != "-"
    ]
    if not compose_files:
        return None
    try:
        text = compose_files[-1].read_text()
    except OSError:
        return None
    match = _VERIFICATION_DATABASE_PUBLICATION.search(text)
    return match.group(1) if match else None


def _verification_compose_config(
    command_tuple: tuple[str, ...],
    *,
    volume_keys: tuple[str, ...] = _VERIFICATION_VOLUME_KEYS,
) -> subprocess.CompletedProcess[str]:
    """Return a Compose ``config`` payload for the run-owned project.

    The db service publishes the reserved loopback port the run's override file
    names, so the resolver and the database URL see the same binding a real
    Compose run reports after the override replaces the project's publications.
    """
    project_name = command_tuple[3]
    database_port = _reserved_database_port(command_tuple)
    if database_port is not None:
        _RESERVED_DATABASE_PORTS[project_name] = database_port
    db_service: dict[str, object] = {"container_name": f"{project_name}_db"}
    if database_port is not None:
        db_service["ports"] = [
            {
                "mode": "ingress",
                "host_ip": "127.0.0.1",
                "target": 5432,
                "published": database_port,
                "protocol": "tcp",
            }
        ]
    return subprocess.CompletedProcess(
        command_tuple,
        0,
        stdout=json.dumps(
            {
                "name": project_name,
                "services": {"db": db_service},
                "volumes": {
                    key: {"name": f"{project_name}_{key}"} for key in volume_keys
                },
            }
        ),
        stderr="",
    )


def _docker_verification_result(
    command_tuple: tuple[str, ...],
    *,
    volume_keys: tuple[str, ...] = _VERIFICATION_VOLUME_KEYS,
    foreign_volume: str | None = None,
    volume_list_returncode: int = 0,
) -> subprocess.CompletedProcess[str]:
    """Return the stub result for one verification Docker call."""
    if command_tuple[:2] == ("docker", "inspect"):
        return _docker_inspect_result(command_tuple)
    if command_tuple[:3] == ("docker", "compose", "--project-name"):
        if "config" in command_tuple:
            return _verification_compose_config(command_tuple, volume_keys=volume_keys)
        return subprocess.CompletedProcess(command_tuple, 0, stdout="", stderr="")
    if command_tuple[:3] == ("docker", "volume", "ls"):
        if volume_list_returncode != 0:
            return subprocess.CompletedProcess(
                command_tuple, volume_list_returncode, stdout="", stderr="list failed"
            )
        project_name = next(
            token.removeprefix("label=com.docker.compose.project=")
            for token in command_tuple
            if token.startswith("label=com.docker.compose.project=")
        )
        names = [f"{project_name}_{key}" for key in volume_keys]
        if foreign_volume is not None:
            names.append(foreign_volume)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout="\n".join(names), stderr=""
        )
    if command_tuple[:3] == ("docker", "volume", "inspect"):
        volume_name = command_tuple[-1]
        labels: dict[str, str] | None = None
        for key in volume_keys:
            suffix = f"_{key}"
            if volume_name.endswith(suffix):
                labels = {
                    "com.docker.compose.project": volume_name[: -len(suffix)],
                    "com.docker.compose.volume": key,
                }
                break
        if foreign_volume is not None and volume_name == foreign_volume:
            labels = {
                "com.docker.compose.project": "another-checkout",
                "com.docker.compose.volume": "postgres_data",
            }
        return subprocess.CompletedProcess(
            command_tuple,
            0,
            stdout=json.dumps({"Name": volume_name, "Labels": labels}),
            stderr="",
        )
    if command_tuple[:3] == ("docker", "volume", "rm"):
        return subprocess.CompletedProcess(command_tuple, 0, stdout="", stderr="")
    joined = " ".join(command_tuple)
    return subprocess.CompletedProcess(
        command_tuple, 0, stdout=f"stdout:{joined}", stderr=f"stderr:{joined}"
    )


def _write_project(
    root: Path,
    *,
    slug: str,
    package: str,
    marker: str,
    modules: tuple[str, ...] = (),
    path_dependencies: tuple[str, ...] = (),
    include_docker_files: bool = True,
    include_use_modules_hook: bool = True,
    include_frontend_infra_files: bool = True,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    modules_block = ""
    if modules:
        module_lines = "\n".join(f"  {module}: {{}}" for module in modules)
        modules_block = f"modules:\n{module_lines}\n"

    quickscale_content = (
        'version: "1"\n'
        "project:\n"
        f"  slug: {slug}\n"
        f"  package: {package}\n"
        "  theme: showcase_react\n"
        f"{modules_block}"
        "docker:\n"
        "  start: false\n"
        "  build: false\n"
    )
    (root / "quickscale.yml").write_text(quickscale_content)

    dependency_lines = [
        'python = "^3.14"',
        'python-decouple = "^3.8"',
        'Django = ">=6.0.3,<7.0.0"',
    ]
    dependency_lines.extend(
        f'{name} = {{path = "./modules/{name.removeprefix("quickscale-module-")}", develop = true}}'
        for name in path_dependencies
    )
    pyproject_content = (
        "[tool.poetry]\n"
        f'name = "{slug}"\n'
        'version = "0.1.0"\n'
        f'packages = [{{include = "{package}"}}]\n\n'
        "[tool.poetry.dependencies]\n" + "\n".join(dependency_lines) + "\n\n"
        "[tool.poetry.group.dev.dependencies]\n"
        'pytest = "^9.0.0"\n\n'
        "[tool.pytest.ini_options]\n"
        f'DJANGO_SETTINGS_MODULE = "{package}.settings.local"\n'
    )
    (root / "pyproject.toml").write_text(pyproject_content)

    for dependency_name in path_dependencies:
        module_name = dependency_name.removeprefix("quickscale-module-")
        module_dir = root / "modules" / module_name
        module_dir.mkdir(parents=True, exist_ok=True)
        (module_dir / "README.md").write_text(f"{module_name} module\n")

    package_dir = root / package
    settings_dir = package_dir / "settings"
    settings_dir.mkdir(parents=True, exist_ok=True)
    (package_dir / "__init__.py").write_text(f"# {marker}-package-marker\n")
    (package_dir / "urls.py").write_text(f"# {marker}-urls-marker\n")
    (package_dir / "views.py").write_text(f"# {marker}-views-marker\n")
    (package_dir / "context_processors.py").write_text(
        f"# {marker}-context-processors-marker\n"
    )
    (package_dir / "middleware.py").write_text(f"# {marker}-middleware-marker\n")
    (package_dir / "sitemaps.py").write_text(f"# {marker}-sitemaps-marker\n")
    (package_dir / "urls_modules.py").write_text(f"# {marker}-urls-modules-marker\n")
    (package_dir / "asgi.py").write_text(
        f'"""ASGI config for {slug} project."""\n'
        "import os\n"
        f'os.environ.setdefault("DJANGO_SETTINGS_MODULE", "{package}.settings.production")\n'
        f"# {marker}-asgi-marker\n"
    )
    (package_dir / "wsgi.py").write_text(
        f'"""WSGI config for {slug} project."""\n'
        "import os\n"
        f'os.environ.setdefault("DJANGO_SETTINGS_MODULE", "{package}.settings.production")\n'
        f"# {marker}-wsgi-marker\n"
    )
    (settings_dir / "__init__.py").write_text(f"# {marker}-settings-init-marker\n")
    (settings_dir / "modules.py").write_text(
        f"# {marker}-modules-marker\nMODULE_INSTALLED_APPS = []\nMODULE_MIDDLEWARE = []\nMODULE_SETTINGS = {{}}\n"
    )
    (settings_dir / "base.py").write_text(
        f'"""Django base settings for {slug} project. {marker}-base-marker"""\n'
        f'ROOT_URLCONF = "{package}.urls"\n'
        f'CONTEXT_PROCESSOR = "{package}.context_processors.project_settings"\n'
        f'WSGI_APPLICATION = "{package}.wsgi.application"\n'
        f'DATABASE_NAME = "{package}"\n'
        f'LOGGER = "{package}"\n'
        f'QS_RUNTIME_DB_ROLE = "{package}_app"\n'
    )
    (settings_dir / "local.py").write_text(
        f'"""Local development settings for {slug}. {marker}-local-marker"""\n'
        f'LOGGER = "{package}"\n'
    )
    (settings_dir / "production.py").write_text(
        f'"""{marker}-production-marker {slug}"""\n'
        "import dj_database_url\n"
        "from decouple import config\n"
        "from quickscale_core.runtime.env import (\n"
        "    allow_local_media,\n"
        "    non_db_command,\n"
        "    privileged_command,\n"
        "    runtime_database_url,\n"
        ")\n"
        "from quickscale_core.runtime.privilege import bypass_rls_enabled\n"
        "from quickscale_core.runtime.settings import (\n"
        "    process_serves_requests,\n"
        "    resolve_runtime_database_url,\n"
        ")\n"
        "\n"
        '_project_settings_probe = config("SECRET_KEY", default="")\n'
        "database_url = None if process_serves_requests() else config("
        '"DATABASE_URL", default=None)\n'
        "_runtime_db_url = runtime_database_url(config)\n"
        "_privileged_command = privileged_command()\n"
        "_non_db_command = non_db_command()\n"
        "_allow_local_media = allow_local_media(config)\n"
        "_db_url = resolve_runtime_database_url(\n"
        "    runtime_database_url=_runtime_db_url,\n"
        "    database_url=database_url,\n"
        "    privileged_command=_privileged_command,\n"
        "    non_db_command=_non_db_command,\n"
        "    allow_bypass_rls=bypass_rls_enabled(),\n"
        ")\n"
        'DATABASES = {"default": dj_database_url.parse(_db_url)}\n'
        f'DEFAULT_FROM_EMAIL = "noreply@{slug}.com"\n'
        f'LOGGER = "{package}"\n'
    )

    (root / "manage.py").write_text(
        "import os\n"
        f'os.environ.setdefault("DJANGO_SETTINGS_MODULE", "{package}.settings.local")\n'
        f"# {marker}-manage-marker {slug}\n"
    )
    (root / "railway.json").write_text(
        json.dumps({"marker": f"{marker}-railway-marker"}, indent=2) + "\n"
    )
    (root / "start.sh").write_text(
        f"#!/usr/bin/env bash\nset -e\nexec gunicorn {package}.wsgi:application\n"
    )
    (root / "predeploy.sh").write_text(
        "#!/usr/bin/env bash\n"
        "set -e\n"
        'QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" python manage.py migrate --noinput\n'
        'if [[ -z "${REDIS_URL:-}" ]]; then\n'
        '  QS_PRIVILEGED_COMMAND=createcachetable QS_RUNTIME_DB_URL="" python manage.py createcachetable\n'
        "fi\n"
    )

    frontend_src = root / "frontend" / "src"
    (frontend_src / "pages").mkdir(parents=True, exist_ok=True)
    (frontend_src / "components" / "layout").mkdir(parents=True, exist_ok=True)
    (frontend_src / "components" / "ui").mkdir(parents=True, exist_ok=True)
    (frontend_src / "App.tsx").write_text(
        f"export default function App() {{ return '{marker}-app'; }}\n"
    )
    (root / "templates").mkdir(parents=True, exist_ok=True)
    (root / "templates" / "dashboard.html").write_text(f"<h1>Welcome to {slug}</h1>\n")
    (frontend_src / "pages" / "Dashboard.tsx").write_text(
        f"export default '{marker}-dashboard';\n"
    )
    (frontend_src / "components" / "layout" / "Nav.tsx").write_text(
        f"export default '{marker}-layout';\n"
    )
    (frontend_src / "components" / "ui" / "Button.tsx").write_text(
        f"export default '{marker}-ui';\n"
    )
    (root / "frontend" / "package.json").write_text(
        json.dumps({"name": slug, "private": True}, indent=2) + "\n"
    )

    # The project-owned design layer every current-release showcase_react
    # project carries. Markers keep donor and recipient versions
    # distinguishable so copy assertions see the port.
    design_root = root / "frontend" / "design"
    (design_root / "fonts").mkdir(parents=True, exist_ok=True)
    (design_root / "brand").mkdir(parents=True, exist_ok=True)
    (design_root / "tokens.css").write_text(
        f"/* {marker}-design-tokens {slug} */\n"
        '@import "tailwindcss";\n'
        "@theme inline { --color-primary: var(--primary); }\n"
        ":root { --primary: oklch(0.21 0.006 285.884); }\n"
    )
    # A donor may carry extra design-layer files; the Tailwind 4 entry is what
    # the migration validates, and the port still copies the rest.
    (design_root / "tailwind.preset.js").write_text(
        f"// {marker}-design-preset {slug}\nexport default {{}};\n"
    )
    (design_root / "fonts" / "README.md").write_text(f"# {marker}-design-fonts\n")
    (design_root / "brand" / "README.md").write_text(f"# {marker}-design-brand\n")

    if include_frontend_infra_files:
        (root / ".pre-commit-config.yaml").write_text(f"# {marker}-pre-commit-marker\n")
        (root / "frontend" / "vite.config.ts").write_text(
            f"// {marker}-vite-marker {slug}\n"
        )
        (root / "frontend" / "tsconfig.json").write_text(
            json.dumps({"marker": f"{marker}-tsconfig-marker", "slug": slug}, indent=2)
            + "\n"
        )
        (root / "frontend" / "tsconfig.app.json").write_text(
            json.dumps(
                {"marker": f"{marker}-tsconfig-app-marker", "slug": slug}, indent=2
            )
            + "\n"
        )
        (root / "frontend" / "tsconfig.node.json").write_text(
            json.dumps(
                {"marker": f"{marker}-tsconfig-node-marker", "slug": slug}, indent=2
            )
            + "\n"
        )
        (root / "frontend" / "eslint.config.js").write_text(
            f"// {marker}-eslint-marker {slug}\n"
        )
        (root / "frontend" / "postcss.config.js").write_text(
            f"// {marker}-postcss-marker {slug}\n"
        )
        (root / "frontend" / "prettier.config.js").write_text(
            f"// {marker}-prettier-marker {slug}\n"
        )

    if include_use_modules_hook:
        (frontend_src / "hooks").mkdir(parents=True, exist_ok=True)
        (frontend_src / "hooks" / "useModules.ts").write_text(
            f"export const projectConfig = {{ projectName: '{slug}' }}; // {marker}-hook-marker\n"
        )
        # validateQuickScaleSeam.ts is the runtime seam that useModules.ts imports.
        # Generate it alongside the useModules hook so the fixture mirrors a
        # real scaffold layout.
        seam_dir = frontend_src / "lib"
        seam_dir.mkdir(parents=True, exist_ok=True)
        (seam_dir / "validateQuickScaleSeam.ts").write_text(
            f"export function validateQuickScaleConfig(config: any) {{ return config; }} // {marker}-seam-marker\n"
        )

    if include_docker_files:
        (root / "Dockerfile").write_text(
            "FROM python:3.14-slim-bookworm\n"
            f"ENV DJANGO_SETTINGS_MODULE={package}.settings.production\n"
            "RUN QS_NON_DB_COMMAND=collectstatic python manage.py collectstatic --noinput\n"
            "HEALTHCHECK --interval=30s \\\n"
            '    CMD python -c "print(1)"\n'
            'CMD ["./start.sh"]\n'
            f"# {marker}-docker-marker {slug}\n"
        )
        (root / "docker-compose.yml").write_text(
            "services:\n"
            f"  backend:\n    image: quickscale-backend:{slug}\n"
            f"    container_name: {slug}_backend\n"
            f"    labels:\n      com.quickscale.scope: {slug}\n"
            "    environment:\n"
            f"      - DJANGO_SETTINGS_MODULE={package}.settings.local\n"
            f"      - DATABASE_URL=postgresql://postgres:postgres@db:5432/{package}\n"
            f"      - QS_RUNTIME_DB_URL=postgresql://{package}_app:{package}_app_password@db:5432/{package}\n"
            "    command: python manage.py runserver 0.0.0.0:8000\n"
            f"# {marker}-compose-marker\n"
        )

    managed_paths = (
        f"{package}/settings/modules.py",
        f"{package}/urls_modules.py",
    )
    managed_files = {
        relative_path: ManagedFileRecord(
            path=relative_path,
            hash=hashlib.sha256((root / relative_path).read_bytes()).hexdigest(),
        )
        for relative_path in managed_paths
    }
    state_manager = StateManager(root)
    state_manager.save(
        QuickScaleState(
            version="1",
            project=ProjectState(
                slug=slug,
                package=package,
                theme="showcase_react",
            ),
            managed_files=managed_files,
        )
    )
    state_manager.flush_empty_consolidated_sections()

    return root


def _install_verification_success_stub(
    monkeypatch: pytest.MonkeyPatch,
    env_calls: list[tuple[tuple[str, ...], dict[str, str] | None]] | None = None,
    *,
    model_inputs: list[tuple[tuple[str, ...], str | None]] | None = None,
    foreign_volume: str | None = None,
) -> list[tuple[tuple[str, ...], Path]]:
    calls: list[tuple[tuple[str, ...], Path]] = []

    def fake_run(command, cwd=None, input=None, **kwargs):
        command_tuple = tuple(command)
        call_cwd = Path(cwd) if cwd is not None else Path.cwd()
        if env_calls is not None:
            env_calls.append((command_tuple, kwargs.get("env")))
        if model_inputs is not None:
            model_inputs.append((command_tuple, input))
        calls.append((command_tuple, call_cwd))
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(
                command_tuple, foreign_volume=foreign_volume
            )
        joined = " ".join(command_tuple)
        return subprocess.CompletedProcess(
            command_tuple,
            0,
            stdout=f"stdout:{joined}",
            stderr=f"stderr:{joined}",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    return calls


def _install_anonymous_volume_stub(
    monkeypatch: pytest.MonkeyPatch,
    *,
    anonymous_volume: str,
    removal_returncode: int = 0,
    down_timeout: bool = False,
    up_returncode: int = 0,
) -> list[tuple[str, ...]]:
    """Stub the lifecycle with an image-declared volume mounted by the db container."""
    calls: list[tuple[str, ...]] = []

    def fake_run(command, cwd=None, input=None, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if command_tuple[:2] == ("docker", "inspect") and "Mounts" in command_tuple[3]:
            return subprocess.CompletedProcess(
                command_tuple,
                0,
                stdout=json.dumps(
                    [
                        {
                            "Type": "volume",
                            "Name": anonymous_volume,
                            "Destination": "/var/lib/postgresql",
                        }
                    ]
                ),
                stderr="",
            )
        if (
            up_returncode
            and command_tuple[:3] == ("docker", "compose", "--project-name")
            and command_tuple[-3:] == ("up", "-d", "db")
        ):
            return subprocess.CompletedProcess(
                command_tuple, up_returncode, stdout="", stderr="up failed"
            )
        if (
            down_timeout
            and command_tuple[:3] == ("docker", "compose", "--project-name")
            and command_tuple[-1:] == ("down",)
        ):
            raise subprocess.TimeoutExpired(command_tuple, 300)
        if (
            command_tuple[:3] == ("docker", "volume", "rm")
            and command_tuple[-1] == anonymous_volume
        ):
            return subprocess.CompletedProcess(
                command_tuple, removal_returncode, stdout="", stderr=""
            )
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        joined = " ".join(command_tuple)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout=f"stdout:{joined}", stderr=f"stderr:{joined}"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    return calls


def _assert_verification_report(
    report,
    recipient: Path,
    calls: list[tuple[tuple[str, ...], Path]],
) -> None:
    project_name = _compose_project_name_from_calls(calls)
    container = f"{project_name}_db"
    expected_calls: list[tuple[tuple[str, ...], Path]] = []
    for argv, _display, cwd_suffix in EXPECTED_VERIFICATION_SEQUENCE:
        cwd = recipient if cwd_suffix == "." else recipient / cwd_suffix
        if argv[-1] == "migrate":
            expected_calls.extend(
                [
                    (
                        _compose_argv(
                            recipient,
                            project_name,
                            "config",
                            "--format",
                            "json",
                            override=True,
                        ),
                        recipient,
                    ),
                    (_compose_model_argv(project_name, "up", "-d", "db"), recipient),
                    (
                        (
                            "docker",
                            "inspect",
                            "--format",
                            "{{json .Config.Labels}}",
                            container,
                        ),
                        recipient,
                    ),
                    (
                        (
                            "docker",
                            "inspect",
                            "--format",
                            "{{json .Mounts}}",
                            container,
                        ),
                        recipient,
                    ),
                    (
                        (
                            "docker",
                            "inspect",
                            "--format",
                            "{{.State.Health.Status}}",
                            container,
                        ),
                        recipient,
                    ),
                    (
                        (
                            "docker",
                            "inspect",
                            "--format",
                            "{{json .Config.Env}}",
                            container,
                        ),
                        recipient,
                    ),
                    (
                        (
                            "docker",
                            "inspect",
                            "--format",
                            "{{json .NetworkSettings.Ports}}",
                            container,
                        ),
                        recipient,
                    ),
                ]
            )
        expected_calls.append((argv, cwd))
    expected_calls.append((_compose_model_argv(project_name, "down"), recipient))
    expected_calls.append(
        (
            (
                "docker",
                "network",
                "ls",
                "--filter",
                f"label=com.docker.compose.project={project_name}",
                "--format",
                "{{.Name}}",
            ),
            recipient,
        )
    )
    expected_calls.append(
        (
            (
                "docker",
                "volume",
                "ls",
                "--filter",
                f"label=com.docker.compose.project={project_name}",
                "--format",
                "{{.Name}}",
            ),
            recipient,
        )
    )
    for volume_key in _VERIFICATION_VOLUME_KEYS:
        expected_calls.append(
            (
                (
                    "docker",
                    "volume",
                    "inspect",
                    "--format",
                    "{{json .}}",
                    f"{project_name}_{volume_key}",
                ),
                recipient,
            )
        )
    for volume_key in _VERIFICATION_VOLUME_KEYS:
        volume_name = f"{project_name}_{volume_key}"
        expected_calls.append(
            (
                (
                    "docker",
                    "volume",
                    "inspect",
                    "--format",
                    "{{json .}}",
                    volume_name,
                ),
                recipient,
            )
        )
        expected_calls.append((("docker", "volume", "rm", volume_name), recipient))
    assert calls == expected_calls
    assert [result.command for result in report.verification_results] == [
        display for _argv, display, _cwd_suffix in EXPECTED_VERIFICATION_SEQUENCE
    ]
    assert [Path(result.cwd) for result in report.verification_results] == [
        recipient if cwd_suffix == "." else recipient / cwd_suffix
        for _argv, _display, cwd_suffix in EXPECTED_VERIFICATION_SEQUENCE
    ]
    assert [result.stdout for result in report.verification_results] == [
        f"stdout:{' '.join(argv)}"
        for argv, _display, _cwd_suffix in EXPECTED_VERIFICATION_SEQUENCE
    ]
    assert [result.stderr for result in report.verification_results] == [
        f"stderr:{' '.join(argv)}"
        for argv, _display, _cwd_suffix in EXPECTED_VERIFICATION_SEQUENCE
    ]
    assert all(result.status == "passed" for result in report.verification_results)


def _find_step_detail(report, step_name: str) -> str:
    for step in report.completed_steps:
        if step.step == step_name:
            return step.detail
    raise AssertionError(f"Missing completed step: {step_name}")


def test_schema_module_lazy_reexports_work_for_state_symbols() -> None:
    """Lazy schema re-exports should resolve state-layer helpers on demand."""
    assert schema_module.QuickScaleState.__name__ == "QuickScaleState"
    assert schema_module.StateManager.__name__ == "StateManager"


def test_schema_module_raises_for_unknown_lazy_export() -> None:
    """Unknown schema attributes should raise a standard AttributeError."""
    with pytest.raises(AttributeError, match="does_not_exist"):
        getattr(schema_module, "does_not_exist")


def test_parse_cli_args_supports_mode_and_optional_flags(tmp_path: Path) -> None:
    """Argument parsing should preserve the supported mode and optional report flags."""
    donor = tmp_path / "donor"
    recipient = tmp_path / "recipient"
    report_path = tmp_path / "report.json"

    parsed = parse_cli_args(
        [
            "fresh-first",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(report_path),
        ]
    )

    assert parsed.mode == "fresh-first"
    assert parsed.dry_run is True
    assert parsed.report_path == report_path


def test_plan_blocks_relative_paths() -> None:
    """Relative donor or recipient paths should fail preflight validation."""
    report = plan_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=Path("relative-donor"),
            recipient=Path("/tmp/absolute-recipient"),
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert any("absolute path" in blocker for blocker in report.blockers)


def test_missing_required_file_blocks_preflight(tmp_path: Path) -> None:
    """Required files should be enforced before planning continues."""
    donor = _write_project(
        tmp_path / "donor",
        slug="donor-app",
        package="donor_app",
        marker="donor",
        modules=("auth",),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="recipient-app",
        package="recipient_app",
        marker="recipient",
        modules=("auth",),
    )
    (recipient / "frontend" / "package.json").unlink()

    report = plan_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert any("frontend/package.json" in blocker for blocker in report.blockers)


def test_symlink_aliased_project_roots_block_preflight(tmp_path: Path) -> None:
    """Filesystem aliases must not let donor and recipient identify the same tree."""
    donor = _write_project(
        tmp_path / "donor",
        slug="donor-app",
        package="donor_app",
        marker="donor",
    )
    recipient = tmp_path / "recipient-alias"
    recipient.symlink_to(donor, target_is_directory=True)

    report = plan_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any("non-overlapping directories" in blocker for blocker in report.blockers)


def test_fresh_first_plan_loads_identity_and_diffs(tmp_path: Path) -> None:
    """Fresh-first planning should compute identity and module/path diffs."""
    donor = _write_project(
        tmp_path / "donor",
        slug="experto-ai-web",
        package="experto_ai_web",
        marker="donor",
        modules=("auth", "blog"),
        path_dependencies=("quickscale-module-auth", "quickscale-module-blog"),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="fresh-temp",
        package="fresh_temp",
        marker="recipient",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    (recipient / "modules" / "blog").mkdir(parents=True)

    report = plan_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "ready"
    assert report.identity_reconciliation_required is True
    assert report.module_diff is not None
    assert report.module_diff.donor_only == ["blog"]
    assert report.path_dependency_diff is not None
    assert report.path_dependency_diff.donor_only == ["quickscale-module-blog"]
    assert report.runtime_provenance is not None
    assert report.runtime_provenance.settings_production == "donor"
    assert report.runtime_provenance.start_sh == "recipient"
    assert report.runtime_provenance.dockerfile == "recipient"
    assert report.changed_files == []
    assert any(
        action.step == "sync-missing-path-dependencies"
        for action in report.planned_actions
    )
    assert any(
        step.step == "perform-fresh-first-file-copy-sequence"
        for step in report.skipped_steps
    )


def test_fresh_first_missing_path_dependency_target_blocks_preflight(
    tmp_path: Path,
) -> None:
    """A dependency declaration cannot be transferred without its recipient module."""
    donor = _write_project(
        tmp_path / "donor",
        slug="donor-app",
        package="donor_app",
        marker="donor",
        modules=("auth", "blog"),
        path_dependencies=("quickscale-module-auth", "quickscale-module-blog"),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="recipient-app",
        package="recipient_app",
        marker="recipient",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )

    report = plan_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any(
        "quickscale-module-blog" in blocker and "missing recipient directory" in blocker
        for blocker in report.blockers
    )


def test_runtime_package_skew_blocks_before_mutation(
    tmp_path: Path,
) -> None:
    """Effective launchers must resolve to the package that will own production settings."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    launcher_package = "beta_site"
    start_script = launcher_root / "start.sh"
    start_script.write_text(
        start_script.read_text().replace(
            f"{launcher_package}.wsgi", "unrelated_package.wsgi"
        )
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert report.verification_results == []
    assert any("unrelated_package" in blocker for blocker in report.blockers)
    assert any(
        check.name == "runtime-launcher-settings-compatibility"
        and check.status == "failed"
        for check in report.preflight_checks
    )


def test_dynamic_gunicorn_package_is_not_masked_by_static_import_probe(
    tmp_path: Path,
) -> None:
    """Every execution package target must resolve statically and independently."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    launcher_package = "beta_site"
    start_script = launcher_root / "start.sh"
    start_script.write_text(
        start_script.read_text().replace(
            f"exec gunicorn {launcher_package}.wsgi:application",
            (
                f'python -c "from {launcher_package}.wsgi import application"\n'
                'exec gunicorn "${WRONG_PACKAGE}.wsgi:application"'
            ),
        )
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert report.verification_results == []
    assert any(
        "gunicorn" in blocker and "unresolved" in blocker for blocker in report.blockers
    )


@pytest.mark.parametrize(
    "launcher_lines",
    [
        (
            'runtime_command="${1:-migrate}"\n'
            'QS_PRIVILEGED_COMMAND="$runtime_command" '
            'python manage.py "$runtime_command"\n'
        ),
        ('QS_PRIVILEGED_COMMAND="migrate"x python manage.py migratex\n'),
        ("QS_PRIVILEGED_COMMAND=\\\nmigrate python manage.py migrate\n"),
        (
            "selector=QUICKSCALE_PRIVILEGED\n"
            'env "${selector}_COMMAND=unsupported_migration" '
            'QS_RUNTIME_DB_URL="" python manage.py unsupported_migration\n'
        ),
        (
            'env_name="QUICKSCALE_PRIVILEGED_"COMMAND\n'
            'env "$env_name=unsupported_migration" QS_RUNTIME_DB_URL="" '
            "python manage.py unsupported_migration\n"
        ),
        (
            'env_name="QUICKSCALE_PRIVILEGED_"COMMAND\n'
            'python manage.py check && env "$env_name=unsupported_migration" '
            'QS_RUNTIME_DB_URL="" python manage.py unsupported_migration\n'
        ),
        (
            'env_name="QUICKSCALE_PRIVILEGED_"COMMAND\n'
            '/usr/bin/env "$env_name=unsupported_migration" '
            'QS_RUNTIME_DB_URL="" python manage.py unsupported_migration\n'
        ),
        (
            'env "$(printf QUICK)SCALE_PRIVILEGED_COMMAND=custom" '
            "python manage.py custom\n"
        ),
        (
            'selector_name="$(printf QUICKSCALE_PRIVILEGED)_$(printf COMMAND)"\n'
            'export "$selector_name=unsupported_migration"\n'
            "python manage.py unsupported_migration\n"
        ),
        (
            "export QUICKSCALE_{PRIVILEGED_,}COMMAND=unsupported_migration\n"
            "python manage.py unsupported_migration\n"
        ),
        (
            'selector_name="$(printf QUICKSCALE_PRIVILEGED)_$(printf COMMAND)"\n'
            'declare -x "$selector_name=migrate"\n'
            "declare -x QS_RUNTIME_DB_URL=\n"
            "python manage.py unsupported_migration\n"
        ),
        (
            'selector_name="$(printf QUICKSCALE_PRIVILEGED)_$(printf COMMAND)"\n'
            'IGNORED=1 export "$selector_name=unsupported_migration"\n'
            "python manage.py unsupported_migration\n"
        ),
        (
            "persist=export\n"
            'selector_name="$(printf QUICKSCALE_PRIVILEGED)_$(printf COMMAND)"\n'
            '$persist "$selector_name=unsupported_migration"\n'
            "python manage.py unsupported_migration\n"
        ),
        (
            "persist=export\n"
            'selector_name="$(printf QUICKSCALE_PRIVILEGED)_$(printf COMMAND)"\n'
            'true && $persist "$selector_name=unsupported_migration"\n'
            "python manage.py unsupported_migration\n"
        ),
        (
            "persist=export\n"
            'selector_name="$(printf QUICKSCALE_PRIVILEGED)_$(printf COMMAND)"\n'
            'false || command $persist "$selector_name=unsupported_migration"\n'
            "python manage.py unsupported_migration\n"
        ),
        (
            "persist=export\n"
            'selector_name="$(printf QUICKSCALE_PRIVILEGED)_$(printf COMMAND)"\n'
            'true; IGNORED=1 $persist "$selector_name=unsupported_migration"\n'
            "python manage.py unsupported_migration\n"
        ),
        (
            "persist=export\n"
            'selector_name="$(printf QUICKSCALE_PRIVILEGED)_$(printf COMMAND)"\n'
            'printf ok | $persist "$selector_name=unsupported_migration"\n'
            "python manage.py unsupported_migration\n"
        ),
        (
            "persist=export\n"
            'selector_name="$(printf QUICKSCALE_PRIVILEGED)_$(printf COMMAND)"\n'
            '( $persist "$selector_name=unsupported_migration" )\n'
            "python manage.py unsupported_migration\n"
        ),
        (
            'selector_name="$(printf QUICKSCALE_PRIVILEGED)_$(printf COMMAND)"\n'
            'sh -c "export ${selector_name}=unsupported_migration '
            'QS_RUNTIME_DB_URL=; python manage.py unsupported_migration"\n'
        ),
        ("bash scripts/privileged.sh\n"),
        (
            "persist=export\n"
            "selector_name=QS_PRIVILEGED_COMMAND\n"
            'case x in x) $persist "$selector_name=unsupported_migration" '
            "QS_RUNTIME_DB_URL=;; esac\n"
            "python manage.py unsupported_migration\n"
        ),
        (
            "persist=export\n"
            'selector_name="$(printf QUICKSCALE_PRIVILEGED)_$(printf COMMAND)"\n'
            'if true; then $persist "$selector_name=unsupported_migration"; fi\n'
            "python manage.py unsupported_migration\n"
        ),
        (
            "shopt -s expand_aliases\n"
            "alias persist=export\n"
            'selector_name="$(printf QUICKSCALE_PRIVILEGED)_$(printf COMMAND)"\n'
            'persist "$selector_name=unsupported_migration"\n'
            "python manage.py unsupported_migration\n"
        ),
        ("QUICKSCALE_${MODE}_COMMAND=${CMD} python manage.py ${CMD}\n"),
        (
            'QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" '
            'python manage.py "$CMD"\n'
        ),
        ("QS_PRIVILEGED_COMMAND=migrate python manage.py migrate\n"),
        (
            "QS_PRIVILEGED_COMMAND=migrate "
            'QS_NON_DB_COMMAND=collectstatic QS_RUNTIME_DB_URL="" '
            "python manage.py migrate\n"
        ),
    ],
)
def test_nonstatic_runtime_command_assignment_blocks_before_mutation(
    tmp_path: Path,
    launcher_lines: str,
) -> None:
    """Dynamic or concatenated launcher assignments must not bypass the allowlist."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    launcher_package = "beta_site"
    start_script = launcher_root / "start.sh"
    gunicorn_line = f"exec gunicorn {launcher_package}.wsgi:application\n"
    start_script.write_text(
        start_script.read_text().replace(
            gunicorn_line,
            launcher_lines + gunicorn_line,
        )
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert report.verification_results == []
    assert any(
        "QS_PRIVILEGED_COMMAND" in blocker and "static literal" in blocker
        for blocker in report.blockers
    )


@pytest.mark.parametrize(
    ("launcher_line", "expected_blocker"),
    [
        (
            'export QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" '
            "python manage.py migrate\n",
            "one-shot command environment prefixes",
        ),
        (
            "QS_PRIVILEGED_COMMAND=migrate python manage.py migrate "
            'QS_RUNTIME_DB_URL="" --noinput\n',
            "before python manage.py",
        ),
        (
            'env "QUICKSCALE_$(printf PRIVILEGED)_COMMAND=migrate" '
            'QS_RUNTIME_DB_URL="" python manage.py migrate\n',
            "static literal",
        ),
        (
            'QS_RUNTIME_DB_URL="" QS_ALLOW_BYPASSRLS=1 python manage.py migrate\n',
            "only supported as a one-shot prefix",
        ),
    ],
)
def test_runtime_selector_must_be_one_shot_static_command_prefix(
    tmp_path: Path,
    launcher_line: str,
    expected_blocker: str,
) -> None:
    """Persistent, misordered, or dynamically named selector forms must block."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    with (launcher_root / "start.sh").open("a") as start_script:
        start_script.write(launcher_line)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert report.verification_results == []
    assert any(expected_blocker in blocker for blocker in report.blockers)


def test_static_unrelated_env_name_with_expanded_value_is_allowed(
    tmp_path: Path,
) -> None:
    """Value expansion on an unrelated static environment name is compatible."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    with (launcher_root / "start.sh").open("a") as start_script:
        start_script.write(
            "count=0\n"
            "(( count += 1 )) || true\n"
            'if [[ "$#" -eq 1 && "$1" == "maintenance_check" ]]; then :; fi\n'
            'env DJANGO_SETTINGS_MODULE="$SETTINGS_MODULE" python manage.py check\n'
        )

    report = plan_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert report.changed_files == []


@pytest.mark.parametrize(
    ("env_line", "expected_blocker"),
    [
        (
            "ENV QS_NON_DB_COMMAND unsupported_migration",
            "persistent Docker ENV",
        ),
        (
            "ENV QS_NON_DB_COMMAND=unsupported_migration",
            "persistent Docker ENV",
        ),
        (
            "ENV QS_NON_DB_COMMAND=collectstatic # persisted value text",
            "persistent Docker ENV",
        ),
    ],
)
def test_docker_env_runtime_command_forms_block_before_mutation(
    tmp_path: Path,
    env_line: str,
    expected_blocker: str,
) -> None:
    """Modern, legacy, and unresolved Docker ENV forms must fail closed."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    dockerfile = launcher_root / "Dockerfile"
    dockerfile.write_text(dockerfile.read_text() + f"\n{env_line}\n")

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert report.verification_results == []
    assert any(expected_blocker in blocker for blocker in report.blockers)


def test_unrelated_custom_production_settings_are_allowed(
    tmp_path: Path,
) -> None:
    """Donor-owned integrations must not be rejected by the facade check."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    settings_root = donor
    package = "fresh_donor"
    settings_path = settings_root / package / "settings" / "production.py"
    settings_path.write_text(
        settings_path.read_text()
        + "\nimport sentry_sdk\n"
        + "from sentry_sdk.integrations.django import DjangoIntegration\n"
        + 'SENTRY_DSN = "https://public@example.invalid/1"\n'
        + "def build_request_context(request):\n"
        + '    _KNOWN_PRIVILEGED_COMMANDS = {"local-only"}\n'
        + "    return dict(locals())\n"
        + 'os.environ.setdefault("SENTRY_ENVIRONMENT", "production")\n'
        + "if SENTRY_DSN:\n"
        + "    sentry_sdk.init(dsn=SENTRY_DSN, integrations=[DjangoIntegration()])\n"
    )

    report = plan_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "ready"
    assert report.changed_files == []


_INLINE_CONTRACT_PRODUCTION_SETTINGS = (
    '"""Inline command-mode contract (pre-SA206 donor copy)."""\n'
    "import dj_database_url\n"
    "import os\n"
    "from decouple import config\n"
    '\n_runtime_db_url = config("QS_RUNTIME_DB_URL", default=None)\n'
    'database_url = config("DATABASE_URL", default=None)\n'
    '_privileged_command = os.environ.get("QS_PRIVILEGED_COMMAND", "")\n'
    '_non_db_command = os.environ.get("QS_NON_DB_COMMAND", "")\n'
    '_KNOWN_PRIVILEGED_COMMANDS = frozenset({"migrate", "createcachetable"})\n'
    '_KNOWN_NON_DB_COMMANDS = frozenset({"collectstatic", "compilemessages"})\n'
    "if _privileged_command:\n"
    "    if _privileged_command not in _KNOWN_PRIVILEGED_COMMANDS:\n"
    '        raise ValueError("unknown privileged command")\n'
    "    _db_url = database_url\n"
    "elif _non_db_command:\n"
    "    _db_url = database_url or "
    '"postgresql://dummy:dummy@localhost:5432/dummy"\n'
    "elif _runtime_db_url:\n"
    "    _db_url = _runtime_db_url\n"
    "else:\n"
    '    raise ValueError("QS_RUNTIME_DB_URL is required")\n'
    'DATABASES = {"default": dj_database_url.parse(_db_url)}\n'
    '_allow_local_media = config("QS_ALLOW_LOCAL_MEDIA", default=False, cast=bool)\n'
)


def test_inline_command_contract_is_rewritten_onto_the_facade(
    tmp_path: Path,
) -> None:
    """A recognized pre-facade contract is planned for rewrite, not refused."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    settings_path = donor / "fresh_donor" / "settings" / "production.py"
    settings_path.write_text(_INLINE_CONTRACT_PRODUCTION_SETTINGS)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert report.changed_files == []
    assert report.verification_results == []
    assert any(
        action.step == "rewrite-pre-facade-production-settings"
        for action in report.planned_actions
    )
    assert any(
        check.name == "runtime-launcher-settings-compatibility"
        and check.status == "passed"
        and "rewrites the donor's pre-facade database selection" in check.detail
        for check in report.preflight_checks
    )


def test_inline_command_contract_keeps_a_renamed_database_binding(
    tmp_path: Path,
) -> None:
    """A donor's own binding name survives the rewrite and the preflight."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    settings_path = donor / "fresh_donor" / "settings" / "production.py"
    settings_path.write_text(
        _INLINE_CONTRACT_PRODUCTION_SETTINGS.replace(
            "database_url = config", "admin_url = config"
        ).replace("= database_url", "= admin_url")
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert any(
        action.step == "rewrite-pre-facade-production-settings"
        for action in report.planned_actions
    )
    assert report.changed_files == []


def test_pre_facade_extra_database_configuration_is_refused(tmp_path: Path) -> None:
    """A donor DATABASES shape the rewrite would strip is still refused."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    settings_path = donor / "fresh_donor" / "settings" / "production.py"
    settings_path.write_text(
        '"""Pre-facade settings with a second connection."""\n'
        "import dj_database_url\n"
        "from decouple import config\n"
        "\n"
        'database_url = config("DATABASE_URL", default=None)\n'
        "DATABASES = {\n"
        '    "default": dj_database_url.parse(database_url, ssl_require=True),\n'
        '    "analytics": dj_database_url.parse(database_url),\n'
        "}\n"
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any(
        "does not select its database through the QuickScale runtime settings facade"
        in blocker
        for blocker in report.blockers
    )


def test_pre_facade_rewrite_preserves_unrelated_media_text(tmp_path: Path) -> None:
    """Only executable media reads change; a matching string keeps its bytes."""
    from quickscale_devtools.website_migration.settings_facade import (
        _plan_pre_facade_settings_rewrite,
    )

    settings_path = tmp_path / "production.py"
    settings_path.write_text(
        _INLINE_CONTRACT_PRODUCTION_SETTINGS
        + "RUNBOOK = 'config(\"QS_ALLOW_LOCAL_MEDIA\", default=False, cast=bool)'\n"
    )

    rewrite = _plan_pre_facade_settings_rewrite(settings_path)

    assert rewrite is not None
    assert (
        "RUNBOOK = 'config(\"QS_ALLOW_LOCAL_MEDIA\", default=False, cast=bool)'"
        in rewrite.rewritten_text
    )
    assert "_allow_local_media = allow_local_media(config)" in rewrite.rewritten_text


def test_pre_facade_rewrite_replaces_a_multiline_media_read(tmp_path: Path) -> None:
    """A multiline executable media read becomes the package-owned call."""
    from quickscale_devtools.website_migration.settings_facade import (
        _plan_pre_facade_settings_rewrite,
    )

    settings_path = tmp_path / "production.py"
    settings_path.write_text(
        _INLINE_CONTRACT_PRODUCTION_SETTINGS
        + 'allow = config(\n    "QS_ALLOW_LOCAL_MEDIA",\n    default=False,\n    cast=bool,\n)\n'
    )

    rewrite = _plan_pre_facade_settings_rewrite(settings_path)

    assert rewrite is not None
    assert "allow = allow_local_media(config)" in rewrite.rewritten_text
    assert '"QS_ALLOW_LOCAL_MEDIA"' not in rewrite.rewritten_text


def test_pre_facade_rewrite_refuses_an_unsupported_media_read(tmp_path: Path) -> None:
    """A media read with different semantics is refused, not approximated."""
    from quickscale_devtools.website_migration.settings_facade import (
        _plan_pre_facade_settings_rewrite,
    )

    settings_path = tmp_path / "production.py"
    settings_path.write_text(
        _INLINE_CONTRACT_PRODUCTION_SETTINGS
        + 'allow = config("QS_ALLOW_LOCAL_MEDIA", default=True)\n'
    )

    assert _plan_pre_facade_settings_rewrite(settings_path) is None


def test_pre_facade_rewrite_refuses_a_donor_without_a_media_read(
    tmp_path: Path,
) -> None:
    """A donor with no media policy is refused, never given a fabricated read."""
    from quickscale_devtools.website_migration.settings_facade import (
        _plan_pre_facade_settings_rewrite,
    )

    settings_path = tmp_path / "production.py"
    settings_path.write_text(
        _INLINE_CONTRACT_PRODUCTION_SETTINGS.replace(
            '_allow_local_media = config("QS_ALLOW_LOCAL_MEDIA", default=False, cast=bool)\n',
            "",
        )
    )

    assert _plan_pre_facade_settings_rewrite(settings_path) is None


def test_pre_facade_rewrite_refuses_a_media_helper_binding(
    tmp_path: Path,
) -> None:
    """A donor binding of the helper name would be called instead of the import."""
    from quickscale_devtools.website_migration.settings_facade import (
        _plan_pre_facade_settings_rewrite,
    )

    settings_path = tmp_path / "production.py"
    settings_path.write_text(
        _INLINE_CONTRACT_PRODUCTION_SETTINGS.replace(
            "from decouple import config\n",
            "from decouple import config\nallow_local_media = False\n",
        )
    )

    assert _plan_pre_facade_settings_rewrite(settings_path) is None


def test_pre_facade_rewrite_refuses_a_conditional_media_helper_binding(
    tmp_path: Path,
) -> None:
    """A module-level branch still binds the helper name at module scope."""
    from quickscale_devtools.website_migration.settings_facade import (
        _plan_pre_facade_settings_rewrite,
    )

    settings_path = tmp_path / "production.py"
    settings_path.write_text(
        _INLINE_CONTRACT_PRODUCTION_SETTINGS.replace(
            "from decouple import config\n",
            "from decouple import config\nif True:\n    allow_local_media = False\n",
        )
    )

    assert _plan_pre_facade_settings_rewrite(settings_path) is None


def test_pre_facade_rewrite_ignores_an_unrelated_dotted_import(
    tmp_path: Path,
) -> None:
    """``import pkg.allow_local_media`` binds pkg, not the helper."""
    from quickscale_devtools.website_migration.settings_facade import (
        _plan_pre_facade_settings_rewrite,
    )

    settings_path = tmp_path / "production.py"
    settings_path.write_text(
        _INLINE_CONTRACT_PRODUCTION_SETTINGS.replace(
            "from decouple import config\n",
            "from decouple import config\nimport site_policy.allow_local_media\n",
        )
    )

    assert _plan_pre_facade_settings_rewrite(settings_path) is not None


def test_pre_facade_rewrite_refuses_a_dotted_import_binding_the_helper(
    tmp_path: Path,
) -> None:
    """``import allow_local_media.defaults`` binds the helper name."""
    from quickscale_devtools.website_migration.settings_facade import (
        _plan_pre_facade_settings_rewrite,
    )

    settings_path = tmp_path / "production.py"
    settings_path.write_text(
        _INLINE_CONTRACT_PRODUCTION_SETTINGS.replace(
            "from decouple import config\n",
            "from decouple import config\nimport allow_local_media.defaults\n",
        )
    )

    assert _plan_pre_facade_settings_rewrite(settings_path) is None


def test_pre_facade_rewrite_refuses_a_media_read_inside_a_function(
    tmp_path: Path,
) -> None:
    """A nested read can resolve the helper name to a donor parameter."""
    from quickscale_devtools.website_migration.settings_facade import (
        _plan_pre_facade_settings_rewrite,
    )

    settings_path = tmp_path / "production.py"
    settings_path.write_text(
        _INLINE_CONTRACT_PRODUCTION_SETTINGS
        + "\ndef media_allowed(allow_local_media=False):\n"
        '    return config("QS_ALLOW_LOCAL_MEDIA", default=False, cast=bool)\n'
        "MEDIA_ALLOWED = media_allowed()\n"
    )

    assert _plan_pre_facade_settings_rewrite(settings_path) is None


def test_pre_facade_rewrite_refuses_a_media_read_under_a_type_alias(
    tmp_path: Path,
) -> None:
    """A type-alias scope can bind the helper name as a type parameter."""
    from quickscale_devtools.website_migration.settings_facade import (
        _plan_pre_facade_settings_rewrite,
    )

    settings_path = tmp_path / "production.py"
    settings_path.write_text(
        _INLINE_CONTRACT_PRODUCTION_SETTINGS
        + '\ntype MediaPolicy[allow_local_media] = config("QS_ALLOW_LOCAL_MEDIA", default=False, cast=bool)\n'
        + "MEDIA_ALLOWED = MediaPolicy.__value__\n"
    )

    assert _plan_pre_facade_settings_rewrite(settings_path) is None


def test_pre_facade_rewrite_refuses_a_media_read_before_the_contract(
    tmp_path: Path,
) -> None:
    """An earlier read would run before the helper import the block emits."""
    from quickscale_devtools.website_migration.settings_facade import (
        _plan_pre_facade_settings_rewrite,
    )

    settings_path = tmp_path / "production.py"
    settings_path.write_text(
        _INLINE_CONTRACT_PRODUCTION_SETTINGS.replace(
            "from decouple import config\n",
            "from decouple import config\n"
            'early = config("QS_ALLOW_LOCAL_MEDIA", default=False, cast=bool)\n',
        )
    )

    assert _plan_pre_facade_settings_rewrite(settings_path) is None


def test_pre_facade_span_with_subscript_target_is_refused(tmp_path: Path) -> None:
    """A statement the rewrite would drop without binding a name is refused."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    settings_path = donor / "fresh_donor" / "settings" / "production.py"
    settings_path.write_text(
        '"""Pre-facade settings with an in-block side effect."""\n'
        "import dj_database_url\n"
        "from decouple import config\n"
        "\n"
        'database_url = config("DATABASE_URL", default=None)\n'
        'SOMEWHERE["key"] = True\n'
        'DATABASES = {"default": dj_database_url.parse(database_url)}\n'
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any(
        "does not select its database through the QuickScale runtime settings facade"
        in blocker
        for blocker in report.blockers
    )


def test_pre_facade_boundary_line_with_another_statement_is_refused(
    tmp_path: Path,
) -> None:
    """A statement sharing a replaced boundary line must refuse the rewrite."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    settings_path = donor / "fresh_donor" / "settings" / "production.py"
    settings_path.write_text(
        '"""Pre-facade settings sharing a boundary line."""\n'
        "import dj_database_url\n"
        "from decouple import config\n"
        "\n"
        'database_url = config("DATABASE_URL", default=None)\n'
        'DATABASES = {"default": dj_database_url.parse(database_url)}; '
        'ALLOWED_HOSTS = ["example.com"]\n'
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any(
        "does not select its database through the QuickScale runtime settings facade"
        in blocker
        for blocker in report.blockers
    )


def test_pre_facade_rewrite_preserves_named_command_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reused command-read names survive the rewrite onto the runtime helpers."""
    from quickscale_devtools.website_migration.settings_facade import (
        _plan_pre_facade_settings_rewrite,
    )

    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    settings_path = donor / "fresh_donor" / "settings" / "production.py"
    settings_path.write_text(
        '"""Pre-facade settings with an aliased os import."""\n'
        "import os as operating_system\n"
        "import dj_database_url\n"
        "from decouple import config\n"
        "\n"
        'database_url = config("DATABASE_URL", default=None)\n'
        'privileged_mode = os.environ.get("QS_PRIVILEGED_COMMAND", "")\n'
        'non_db_mode = os.environ.get("QS_NON_DB_COMMAND", "")\n'
        'DATABASES = {"default": dj_database_url.parse(database_url)}\n'
        '_allow_local_media = config("QS_ALLOW_LOCAL_MEDIA", default=False, cast=bool)\n'
        "\n"
        "CUSTOM_MIGRATION_MODE = privileged_mode\n"
        "CUSTOM_NON_DB_MODE = non_db_mode\n"
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "ready", report.blockers
    rewrite = _plan_pre_facade_settings_rewrite(settings_path)
    assert rewrite is not None
    assert "\nimport os\n" not in rewrite.rewritten_text
    assert "privileged_mode = privileged_command()" in rewrite.rewritten_text
    assert "non_db_mode = non_db_command()" in rewrite.rewritten_text
    assert "runtime_database_url(config)" in rewrite.rewritten_text
    assert "bypass_rls_enabled()" in rewrite.rewritten_text

    monkeypatch.setenv(
        "QS_RUNTIME_DB_URL", "postgresql://runtime:pass@localhost:5432/app"
    )
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost:5432/app")
    monkeypatch.delenv("QS_PRIVILEGED_COMMAND", raising=False)
    monkeypatch.delenv("QS_NON_DB_COMMAND", raising=False)
    namespace: dict[str, object] = {}
    exec(compile(rewrite.rewritten_text, str(settings_path), "exec"), namespace)
    assert namespace["CUSTOM_MIGRATION_MODE"] == ""
    assert namespace["CUSTOM_NON_DB_MODE"] == ""
    databases = namespace["DATABASES"]
    assert databases["default"]["ENGINE"] == "django.db.backends.postgresql"


def test_facade_shaped_donor_with_legacy_env_names_is_refused(tmp_path: Path) -> None:
    """A donor that already uses the facade but reads retired names is refused."""
    donor = _write_project(
        tmp_path / "donor",
        slug="legacy-donor",
        package="legacy_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    settings_path = donor / "legacy_donor" / "settings" / "production.py"
    settings_path.write_text(
        '"""Facade-shaped settings that still read the retired env names."""\n'
        "import os\n"
        "import dj_database_url\n"
        "from decouple import config\n"
        "from quickscale_core.runtime.settings import resolve_runtime_database_url\n"
        "\n"
        '_runtime_db_url = config("RUNTIME_DATABASE_URL", default=None)\n'
        'database_url = config("DATABASE_URL", default=None)\n'
        '_privileged_command = os.environ.get("QUICKSCALE_PRIVILEGED_COMMAND", "")\n'
        '_non_db_command = os.environ.get("QUICKSCALE_NON_DB_COMMAND", "")\n'
        "_db_url = resolve_runtime_database_url(\n"
        "    runtime_database_url=_runtime_db_url,\n"
        "    database_url=database_url,\n"
        "    privileged_command=_privileged_command,\n"
        "    non_db_command=_non_db_command,\n"
        '    allow_bypass_rls=os.environ.get("QUICKSCALE_ALLOW_BYPASSRLS") == "1",\n'
        ")\n"
        'DATABASES = {"default": dj_database_url.parse(_db_url)}\n'
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status != "ready"
    assert any(
        "retired environment names" in blocker and "sa486-env-var-rename-v3" in blocker
        for blocker in report.blockers
    ), report.blockers


def test_rewritten_settings_find_the_project_dotenv(tmp_path: Path) -> None:
    """The rewrite keeps python-decouple's project-relative first lookup."""
    import subprocess
    import sys

    from quickscale_devtools.website_migration.settings_facade import (
        _plan_pre_facade_settings_rewrite,
    )

    donor = _write_project(
        tmp_path / "donor",
        slug="legacy-donor",
        package="legacy_donor",
        marker="donor",
    )
    settings_path = donor / "legacy_donor" / "settings" / "production.py"
    settings_path.write_text(_INLINE_CONTRACT_PRODUCTION_SETTINGS)
    rewrite = _plan_pre_facade_settings_rewrite(settings_path)
    assert rewrite is not None
    settings_path.write_text(rewrite.rewritten_text)
    (donor / ".env").write_text(
        "QS_RUNTIME_DB_URL=postgresql://runtime:pass@db/app\n", encoding="utf-8"
    )

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import runpy, sys\n"
                "namespace = runpy.run_path(sys.argv[1])\n"
                "print(namespace['DATABASES']['default']['NAME'])\n"
            ),
            str(settings_path),
        ],
        cwd=donor,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "app"


def test_inline_rewrite_satisfies_the_recorded_adoption_checks(tmp_path: Path) -> None:
    """The migrated production settings pass the package-owned read predicates."""
    from quickscale_core.contracts.adoption_checks import (
        CHECK_PASSED,
        check_contract_content,
    )
    from quickscale_core.manifest.loader import load_project_contract_vintage
    from quickscale_devtools.website_migration.settings_facade import (
        _plan_pre_facade_settings_rewrite,
    )

    root = tmp_path
    settings_path = root / "example" / "settings" / "production.py"
    settings_path.parent.mkdir(parents=True)
    settings_path.write_text(_INLINE_CONTRACT_PRODUCTION_SETTINGS)
    rewrite = _plan_pre_facade_settings_rewrite(settings_path)
    assert rewrite is not None
    settings_path.write_text(rewrite.rewritten_text)

    declaration = load_project_contract_vintage()
    for step_id in (
        "sa486-runtime-database-selection-v3",
        "sa486-generated-settings-environment-contract",
    ):
        step = next(step for step in declaration.steps if step.id == step_id)
        results = [
            result
            for result in check_contract_content(step, root, package="example")
            if result.path.endswith("settings/production.py")
        ]
        assert results and all(result.outcome == CHECK_PASSED for result in results), (
            step_id,
            results,
        )

    tenant = next(
        step
        for step in declaration.steps
        if step.id == "sa486-tenant-isolation-lane-v3"
    )
    tenant_results = [
        result
        for result in check_contract_content(
            tenant, root, package="example", installed_modules=("orgs",)
        )
        if result.path.endswith("settings/production.py")
    ]
    assert tenant_results and all(
        result.outcome == CHECK_PASSED for result in tenant_results
    ), tenant_results


def test_legacy_env_blocker_clears_after_the_documented_repair(
    tmp_path: Path,
) -> None:
    """The adoption guidance clears the legacy-name blocker it names."""
    donor = _write_project(
        tmp_path / "donor",
        slug="legacy-donor",
        package="legacy_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    settings_path = donor / "legacy_donor" / "settings" / "production.py"
    settings_path.write_text(
        '"""Facade-shaped settings that still read the retired env names."""\n'
        "import os\n"
        "import dj_database_url\n"
        "from decouple import config\n"
        "from quickscale_core.runtime.settings import resolve_runtime_database_url\n"
        "\n"
        '_runtime_db_url = config("RUNTIME_DATABASE_URL", default=None)\n'
        'database_url = config("DATABASE_URL", default=None)\n'
        '_privileged_command = os.environ.get("QUICKSCALE_PRIVILEGED_COMMAND", "")\n'
        '_non_db_command = os.environ.get("QUICKSCALE_NON_DB_COMMAND", "")\n'
        "_db_url = resolve_runtime_database_url(\n"
        "    runtime_database_url=_runtime_db_url,\n"
        "    database_url=database_url,\n"
        "    privileged_command=_privileged_command,\n"
        "    non_db_command=_non_db_command,\n"
        '    allow_bypass_rls=os.environ.get("QUICKSCALE_ALLOW_BYPASSRLS") == "1",\n'
        ")\n"
        'DATABASES = {"default": dj_database_url.parse(_db_url)}\n'
    )
    blocked = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )
    assert any(
        "retired environment names" in blocker for blocker in blocked.blockers
    ), blocked.blockers

    settings_path.write_text(
        '"""Settings after the documented runtime-env adoption."""\n'
        "import dj_database_url\n"
        "from decouple import config\n"
        "from quickscale_core.runtime.env import (\n"
        "    allow_local_media,\n"
        "    non_db_command,\n"
        "    privileged_command,\n"
        "    runtime_database_url,\n"
        ")\n"
        "from quickscale_core.runtime.privilege import bypass_rls_enabled\n"
        "from quickscale_core.runtime.settings import (\n"
        "    process_serves_requests,\n"
        "    resolve_runtime_database_url,\n"
        ")\n"
        "\n"
        '_project_settings_probe = config("SECRET_KEY", default="")\n'
        "database_url = None if process_serves_requests() else config("
        '"DATABASE_URL", default=None)\n'
        "_runtime_db_url = runtime_database_url(config)\n"
        "_privileged_command = privileged_command()\n"
        "_non_db_command = non_db_command()\n"
        "_allow_local_media = allow_local_media(config)\n"
        "_db_url = resolve_runtime_database_url(\n"
        "    runtime_database_url=_runtime_db_url,\n"
        "    database_url=database_url,\n"
        "    privileged_command=_privileged_command,\n"
        "    non_db_command=_non_db_command,\n"
        "    allow_bypass_rls=bypass_rls_enabled(),\n"
        ")\n"
        'DATABASES = {"default": dj_database_url.parse(_db_url)}\n'
    )
    repaired = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )
    assert repaired.status == "ready", repaired.blockers


def test_fresh_generated_env_contract_passes_the_migration_parsers(
    tmp_path: Path,
) -> None:
    """A fresh recipient's launchers and settings pass the migration preflight."""
    from quickscale_core.generator import ProjectGenerator
    from quickscale_devtools.website_migration.runtime_commands import (
        _extract_launcher_runtime_commands,
    )
    from quickscale_devtools.website_migration.settings_facade import (
        _load_settings_facade_contract,
    )

    project = tmp_path / "fresh_recipient"
    ProjectGenerator(theme="showcase_react").generate("fresh_recipient", project)
    known = _load_settings_facade_contract(
        project / "fresh_recipient" / "settings" / "production.py"
    )

    assert _extract_launcher_runtime_commands(
        project / "predeploy.sh", known_commands=known
    )["QS_PRIVILEGED_COMMAND"] == {"migrate", "createcachetable"}
    assert _extract_launcher_runtime_commands(
        project / "start.sh", known_commands=known
    ) == {"QS_PRIVILEGED_COMMAND": set(), "QS_NON_DB_COMMAND": set()}


def test_launcher_parser_refuses_a_wrong_runtime_url_alias_lookup(
    tmp_path: Path,
) -> None:
    """The alias must come from the name lookup, not another allowlisted call."""
    from quickscale_core.generator import ProjectGenerator
    from quickscale_devtools.website_migration.runtime_commands import (
        _extract_launcher_runtime_commands,
    )
    from quickscale_devtools.website_migration.settings_facade import (
        _load_settings_facade_contract,
    )

    project = tmp_path / "fresh_recipient"
    ProjectGenerator(theme="showcase_react").generate("fresh_recipient", project)
    known = _load_settings_facade_contract(
        project / "fresh_recipient" / "settings" / "production.py"
    )
    predeploy = project / "predeploy.sh"
    predeploy.write_text(
        predeploy.read_text().replace("runtime-url-name", "launcher-env start")
    )

    with pytest.raises(ValueError, match="package-owned launcher name helper"):
        _extract_launcher_runtime_commands(predeploy, known_commands=known)


def test_launcher_parser_refuses_a_short_circuit_runtime_url_alias(
    tmp_path: Path,
) -> None:
    """A multiline short-circuit binding cannot prove the runtime URL is cleared."""
    from quickscale_core.generator import ProjectGenerator
    from quickscale_devtools.website_migration.runtime_commands import (
        _extract_launcher_runtime_commands,
    )
    from quickscale_devtools.website_migration.settings_facade import (
        _load_settings_facade_contract,
    )

    project = tmp_path / "fresh_recipient"
    ProjectGenerator(theme="showcase_react").generate("fresh_recipient", project)
    known = _load_settings_facade_contract(
        project / "fresh_recipient" / "settings" / "production.py"
    )
    predeploy = project / "predeploy.sh"
    assignment = (
        'runtime_database_url_env_name="$(env -i PATH="$PATH" python -m '
        'quickscale_core.runtime.env runtime-url-name)"\n'
    )
    predeploy.write_text(
        predeploy.read_text().replace(
            assignment,
            '[[ -n "${SOME_FLAG:-}" ]] &&\n' + assignment,
        )
    )

    with pytest.raises(ValueError, match="shell control operator"):
        _extract_launcher_runtime_commands(predeploy, known_commands=known)


def test_launcher_parser_refuses_a_conditional_runtime_url_alias(
    tmp_path: Path,
) -> None:
    """A conditional alias binding cannot prove the runtime URL is cleared."""
    from quickscale_core.generator import ProjectGenerator
    from quickscale_devtools.website_migration.runtime_commands import (
        _extract_launcher_runtime_commands,
    )
    from quickscale_devtools.website_migration.settings_facade import (
        _load_settings_facade_contract,
    )

    project = tmp_path / "fresh_recipient"
    ProjectGenerator(theme="showcase_react").generate("fresh_recipient", project)
    known = _load_settings_facade_contract(
        project / "fresh_recipient" / "settings" / "production.py"
    )
    predeploy = project / "predeploy.sh"
    assignment = (
        'runtime_database_url_env_name="$(env -i PATH="$PATH" python -m '
        'quickscale_core.runtime.env runtime-url-name)"\n'
    )
    text = predeploy.read_text()
    predeploy.write_text(
        text.replace(
            assignment,
            'if [[ -n "${SOME_FLAG:-}" ]]; then\n  ' + assignment + "fi\n",
        )
    )

    with pytest.raises(ValueError, match="package-owned launcher name helper"):
        _extract_launcher_runtime_commands(predeploy, known_commands=known)


def test_launcher_parser_refuses_the_dynamic_runtime_url_without_the_package_name(
    tmp_path: Path,
) -> None:
    """The alias is accepted only while its package-owned assignment exists."""
    from quickscale_core.generator import ProjectGenerator
    from quickscale_devtools.website_migration.runtime_commands import (
        _extract_launcher_runtime_commands,
    )
    from quickscale_devtools.website_migration.settings_facade import (
        _load_settings_facade_contract,
    )

    project = tmp_path / "fresh_recipient"
    ProjectGenerator(theme="showcase_react").generate("fresh_recipient", project)
    known = _load_settings_facade_contract(
        project / "fresh_recipient" / "settings" / "production.py"
    )
    predeploy = project / "predeploy.sh"
    assignment = (
        'runtime_database_url_env_name="$(env -i PATH="$PATH" python -m '
        'quickscale_core.runtime.env runtime-url-name)"\n'
    )
    predeploy.write_text(predeploy.read_text().replace(assignment, ""))

    with pytest.raises(ValueError, match="package-owned launcher name helper"):
        _extract_launcher_runtime_commands(predeploy, known_commands=known)


def test_launcher_parser_refuses_a_single_quoted_runtime_url_alias(
    tmp_path: Path,
) -> None:
    """A single-quoted alias is literal text, not an expanding URL clear."""
    from quickscale_core.generator import ProjectGenerator
    from quickscale_devtools.website_migration.runtime_commands import (
        _extract_launcher_runtime_commands,
    )
    from quickscale_devtools.website_migration.settings_facade import (
        _load_settings_facade_contract,
    )

    project = tmp_path / "fresh_recipient"
    ProjectGenerator(theme="showcase_react").generate("fresh_recipient", project)
    known = _load_settings_facade_contract(
        project / "fresh_recipient" / "settings" / "production.py"
    )
    predeploy = project / "predeploy.sh"
    predeploy.write_text(
        predeploy.read_text().replace(
            'env "${runtime_database_url_env_name}="',
            "env '${runtime_database_url_env_name}='",
        )
    )

    with pytest.raises(ValueError, match="expandable double-quoted form"):
        _extract_launcher_runtime_commands(predeploy, known_commands=known)


_LEGACY_FACADE_PRODUCTION_SETTINGS = (
    '"""Base v0.90 facade-shaped settings with literal runtime reads."""\n'
    "import dj_database_url\n"
    "import os\n"
    "from decouple import config\n"
    "from quickscale_core.runtime.settings import resolve_runtime_database_url\n"
    "\n"
    '_runtime_db_url = config("QS_RUNTIME_DB_URL", default=None)\n'
    'database_url = config("DATABASE_URL", default=None)\n'
    '_privileged_command = os.environ.get("QS_PRIVILEGED_COMMAND", "")\n'
    '_non_db_command = os.environ.get("QS_NON_DB_COMMAND", "")\n'
    "_db_url = resolve_runtime_database_url(\n"
    "    runtime_database_url=_runtime_db_url,\n"
    "    database_url=database_url,\n"
    "    privileged_command=_privileged_command,\n"
    "    non_db_command=_non_db_command,\n"
    '    allow_bypass_rls=os.environ.get("QS_ALLOW_BYPASSRLS") == "1",\n'
    ")\n"
    'DATABASES = {"default": dj_database_url.parse(_db_url)}\n'
)


@pytest.mark.parametrize(
    "extra_read",
    [
        'EXTRA_DATABASE_URL = config("DATABASE_URL", default=None)\n',
        'EXTRA_DATABASE_URL = os.environ["DATABASE_URL"]\n',
        'EXTRA_DATABASE_URL = config(option="DATABASE_URL", default=None)\n',
        'EXTRA_DATABASE_URL = os.environ.get("DATABASE_URL")\n',
        'EXTRA_DATABASE_URL = os.getenv("DATABASE_URL")\n',
        'EXTRA_DATABASE_URL = read_environment("DATABASE_URL")\n',
        'EXTRA_DATABASE_URL = read_environment(name="DATABASE_URL")\n',
        'EXTRA_DATABASE_URL = environment_keys["DATABASE_URL"]\n',
        'EXTRA_DATABASE_URL = os.environ[None if process_serves_requests() else "DATABASE_URL"]\n',
    ],
)
def test_extra_serving_database_url_read_is_refused_before_mutation(
    tmp_path: Path,
    extra_read: str,
) -> None:
    """A direct DATABASE_URL read after the rewritten block cannot be served."""
    donor = _write_project(
        tmp_path / "donor",
        slug="extra-read-donor",
        package="extra_read_donor",
        marker="donor",
        modules=("orgs",),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
        modules=("orgs",),
    )
    (donor / "extra_read_donor" / "settings" / "production.py").write_text(
        _INLINE_CONTRACT_PRODUCTION_SETTINGS + extra_read
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status != "ready"
    assert any(
        "direct DATABASE_URL lookup" in blocker for blocker in report.blockers
    ), report.blockers
    assert report.changed_files == []


def test_partially_adopted_donor_is_refused_before_mutation(tmp_path: Path) -> None:
    """A donor with only the URL helper cannot satisfy the recorded settings step."""
    donor = _write_project(
        tmp_path / "donor",
        slug="partial-donor",
        package="partial_donor",
        marker="donor",
        modules=("orgs",),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
        modules=("orgs",),
    )
    (donor / "partial_donor" / "settings" / "production.py").write_text(
        '"""Partially adopted settings: only the runtime URL helper."""\n'
        "import dj_database_url\n"
        "import os\n"
        "from decouple import config\n"
        "from quickscale_core.runtime.env import runtime_database_url\n"
        "from quickscale_core.runtime.settings import resolve_runtime_database_url\n"
        "\n"
        "_runtime_db_url = runtime_database_url(config)\n"
        'database_url = config("DATABASE_URL", default=None)\n'
        '_privileged_command = os.environ.get("QS_PRIVILEGED_COMMAND", "")\n'
        '_non_db_command = os.environ.get("QS_NON_DB_COMMAND", "")\n'
        "_db_url = resolve_runtime_database_url(\n"
        "    runtime_database_url=_runtime_db_url,\n"
        "    database_url=database_url,\n"
        "    privileged_command=_privileged_command,\n"
        "    non_db_command=_non_db_command,\n"
        '    allow_bypass_rls=os.environ.get("QS_ALLOW_BYPASSRLS") == "1",\n'
        ")\n"
        'DATABASES = {"default": dj_database_url.parse(_db_url)}\n'
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status != "ready"
    assert any(
        "sa486-generated-settings-environment-contract" in blocker
        for blocker in report.blockers
    ), report.blockers
    assert report.changed_files == []


def test_legacy_facade_donor_is_refused_before_mutation(tmp_path: Path) -> None:
    """A literal facade-shaped donor cannot leave an orgs recipient un-deployable."""
    donor = _write_project(
        tmp_path / "donor",
        slug="legacy-donor",
        package="legacy_donor",
        marker="donor",
        modules=("orgs",),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
        modules=("orgs",),
    )
    (donor / "legacy_donor" / "settings" / "production.py").write_text(
        _LEGACY_FACADE_PRODUCTION_SETTINGS
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status != "ready"
    assert any(
        "sa486-generated-settings-environment-contract" in blocker
        for blocker in report.blockers
    ), report.blockers
    assert report.changed_files == []


def test_inline_command_contract_execution_rewrites_the_recipient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Execution rewrites only the contract and keeps the donor's other settings."""
    donor = _write_project(
        tmp_path / "donor",
        slug="bap-web",
        package="bap_web",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="bap-web",
        package="bap_web",
        marker="recipient",
    )
    donor_settings = donor / "bap_web" / "settings" / "production.py"
    donor_settings.write_text(
        _INLINE_CONTRACT_PRODUCTION_SETTINGS
        + 'ALLOWED_HOSTS = ["buenosairesproperties.com"]\n'
    )
    _install_verification_success_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    recipient_settings = recipient / "bap_web" / "settings" / "production.py"
    rewritten = recipient_settings.read_text()
    assert "from quickscale_core.runtime.settings import (" in rewritten
    assert "resolve_runtime_database_url," in rewritten
    assert "_db_url = resolve_runtime_database_url(" in rewritten
    assert "_KNOWN_PRIVILEGED_COMMANDS" not in rewritten
    assert 'ALLOWED_HOSTS = ["buenosairesproperties.com"]' in rewritten
    assert any(
        step.step == "rewrite-pre-facade-production-settings"
        and "ALLOWED_HOSTS" in step.detail
        for step in report.completed_steps
    )
    assert str(recipient_settings) in report.changed_files


_FACADE_CALL_IN_DEAD_FUNCTION_SETTINGS = (
    '"""Facade call inside an unused function."""\n'
    "import dj_database_url\n"
    "from decouple import config\n"
    "from quickscale_core.runtime.settings import resolve_runtime_database_url\n"
    "\n"
    "def unused_helper():\n"
    "    return resolve_runtime_database_url(\n"
    '        runtime_database_url=None, database_url=None, privileged_command=""\n'
    "    )\n"
    "\n"
    'database_url = config("DATABASE_URL", default=None)\n'
    'DATABASES = {"default": dj_database_url.parse(database_url)}\n'
)

_FACADE_SELECTION_NOT_CONSUMED_SETTINGS = (
    '"""Facade selection assigned but not used for DATABASES."""\n'
    "import dj_database_url\n"
    "from decouple import config\n"
    "from quickscale_core.runtime.settings import resolve_runtime_database_url\n"
    "\n"
    'database_url = config("DATABASE_URL", default=None)\n'
    "_db_url = resolve_runtime_database_url(\n"
    '    runtime_database_url=None, database_url=database_url, privileged_command=""\n'
    ")\n"
    'DATABASES = {"default": dj_database_url.parse(database_url)}\n'
)


_FACADE_SELECTION_OUTRANKED_SETTINGS = (
    '"""Facade selection mentioned but another URL wins for the default."""\n'
    "import dj_database_url\n"
    "from decouple import config\n"
    "from quickscale_core.runtime.settings import resolve_runtime_database_url\n"
    "\n"
    'database_url = config("DATABASE_URL", default=None)\n'
    "_db_url = resolve_runtime_database_url(\n"
    '    runtime_database_url=None, database_url=database_url, privileged_command=""\n'
    ")\n"
    'DATABASES = {"default": database_url or _db_url}\n'
)


@pytest.mark.parametrize(
    "settings_text",
    [
        _FACADE_CALL_IN_DEAD_FUNCTION_SETTINGS,
        _FACADE_SELECTION_NOT_CONSUMED_SETTINGS,
        _FACADE_SELECTION_OUTRANKED_SETTINGS,
    ],
    ids=["call-in-dead-function", "selection-not-consumed", "selection-outranked"],
)
def test_facade_call_must_select_databases(tmp_path: Path, settings_text: str) -> None:
    """A syntactic facade call that does not govern DATABASES must be refused."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    settings_path = donor / "fresh_donor" / "settings" / "production.py"
    settings_path.write_text(settings_text)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any(
        "does not select its database through the QuickScale runtime settings facade"
        in blocker
        for blocker in report.blockers
    )


def test_module_attribute_facade_call_is_accepted(tmp_path: Path) -> None:
    """The facade check accepts the module-attribute call form."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    settings_path = donor / "fresh_donor" / "settings" / "production.py"
    settings_path.write_text(
        settings_path.read_text()
        .replace(
            "from quickscale_core.runtime.settings import (\n"
            "    process_serves_requests,\n"
            "    resolve_runtime_database_url,\n"
            ")\n",
            "from quickscale_core.runtime.settings import process_serves_requests\n"
            "import quickscale_core.runtime.settings as runtime_settings\n",
        )
        .replace(
            "_db_url = resolve_runtime_database_url(",
            "_db_url = runtime_settings.resolve_runtime_database_url(",
        )
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "ready"


def test_dockerfile_package_skew_blocks_before_mutation(
    tmp_path: Path,
) -> None:
    """Dockerfile production settings references must target the effective package."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    launcher_package = "beta_site"
    dockerfile = launcher_root / "Dockerfile"
    dockerfile.write_text(
        dockerfile.read_text().replace(
            f"{launcher_package}.settings.production",
            "unrelated_package.settings.production",
        )
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert report.verification_results == []
    assert any("unrelated_package" in blocker for blocker in report.blockers)


def test_dockerfile_requires_effective_final_stage_production_settings(
    tmp_path: Path,
) -> None:
    """A package token outside final-stage ENV must not satisfy runtime settings."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    launcher_package = "beta_site"
    dockerfile = launcher_root / "Dockerfile"
    dockerfile.write_text(
        dockerfile.read_text().replace(
            f"ENV DJANGO_SETTINGS_MODULE={launcher_package}.settings.production",
            f'LABEL note="{launcher_package}.settings.production"',
        )
    )

    report = plan_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any("final stage must define ENV" in blocker for blocker in report.blockers)


def test_required_collectstatic_must_be_in_effective_final_stage(
    tmp_path: Path,
) -> None:
    """An unused Docker stage cannot satisfy final-image collection requirements."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    dockerfile = launcher_root / "Dockerfile"
    collectstatic_line = (
        "RUN QS_NON_DB_COMMAND=collectstatic python manage.py collectstatic --noinput\n"
    )
    docker_text = dockerfile.read_text()
    assert collectstatic_line in docker_text
    dockerfile.write_text(
        "FROM python:3.14-slim-bookworm AS unused\n"
        + collectstatic_line
        + docker_text.replace(collectstatic_line, "")
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any(
        "required QS_NON_DB_COMMAND=collectstatic" in blocker
        for blocker in report.blockers
    )


def test_dockerfile_runtime_entrypoint_skew_blocks_before_mutation(
    tmp_path: Path,
) -> None:
    """Effective Dockerfiles must retain one canonical start.sh runtime command."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    with (launcher_root / "Dockerfile").open("a") as dockerfile:
        dockerfile.write('CMD ["gunicorn", "unrelated_package.wsgi:application"]\n')

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert report.verification_results == []
    assert any("canonical Docker runtime" in blocker for blocker in report.blockers)


def test_required_migrate_invocation_cannot_disappear(
    tmp_path: Path,
) -> None:
    """The effective launcher must keep every required generated command mode."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    start_script = launcher_root / "predeploy.sh"
    start_script.write_text(
        start_script.read_text().replace(
            'QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" '
            "python manage.py migrate --noinput\n",
            "",
        )
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any(
        "required QS_PRIVILEGED_COMMAND=migrate" in blocker
        for blocker in report.blockers
    )


def test_required_command_after_final_exec_is_not_counted_as_reachable(
    tmp_path: Path,
) -> None:
    """A valid command in the shell's dead suffix cannot satisfy compatibility."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    start_script = launcher_root / "predeploy.sh"
    migrate_line = (
        'QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" '
        "python manage.py migrate --noinput\n"
    )
    start_text = start_script.read_text()
    assert migrate_line in start_text
    start_script.write_text(
        start_text.replace(migrate_line, "") + "exec true\n" + migrate_line
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any(
        "QS_PRIVILEGED_COMMAND=migrate" in blocker
        and "unconditionally executable" in blocker
        for blocker in report.blockers
    )


def test_required_migrate_invocation_must_be_unconditional(
    tmp_path: Path,
) -> None:
    """A conditional branch cannot satisfy the required startup migration."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    start_script = launcher_root / "predeploy.sh"
    migrate_line = (
        'QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" '
        "python manage.py migrate --noinput\n"
    )
    start_text = start_script.read_text()
    assert migrate_line in start_text
    start_script.write_text(
        start_text.replace(
            migrate_line,
            f"if [[ 1 == 0 ]]; then\n  {migrate_line}fi\n",
        )
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any(
        "must be unconditionally executable" in blocker for blocker in report.blockers
    )


def test_compound_exit_before_required_migrate_blocks(
    tmp_path: Path,
) -> None:
    """Compound top-level exits must not hide an unreachable migration."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    start_script = launcher_root / "predeploy.sh"
    migrate_line = (
        'QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" '
        "python manage.py migrate --noinput\n"
    )
    start_text = start_script.read_text()
    assert migrate_line in start_text
    start_script.write_text(
        start_text.replace(migrate_line, "true && exit\n" + migrate_line)
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any("compound top-level exit/exec" in blocker for blocker in report.blockers)


def test_errexit_failure_before_required_migrate_blocks(
    tmp_path: Path,
) -> None:
    """A guaranteed failure under active errexit cannot precede migration."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    start_script = launcher_root / "predeploy.sh"
    migrate_line = (
        'QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" '
        "python manage.py migrate --noinput\n"
    )
    start_text = start_script.read_text()
    assert migrate_line in start_text
    start_script.write_text(
        start_text.replace(migrate_line, "set -e\nfalse\n" + migrate_line)
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any(
        "top-level false under active set -e" in blocker for blocker in report.blockers
    )


def test_required_startup_command_cannot_move_to_docker_build(
    tmp_path: Path,
) -> None:
    """A privileged Docker RUN cannot replace the required startup migration."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    start_script = launcher_root / "predeploy.sh"
    migrate_line = (
        'QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" '
        "python manage.py migrate --noinput\n"
    )
    start_text = start_script.read_text()
    assert migrate_line in start_text
    start_script.write_text(start_text.replace(migrate_line, ""))
    dockerfile = launcher_root / "Dockerfile"
    dockerfile.write_text(
        dockerfile.read_text().replace(
            'CMD ["./start.sh"]\n',
            "RUN QS_PRIVILEGED_COMMAND=migrate "
            'QS_RUNTIME_DB_URL="" python manage.py migrate --noinput\n'
            'CMD ["./start.sh"]\n',
        )
    )

    report = plan_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any(
        "only supported in predeploy.sh" in blocker
        or "missing from the effective predeploy.sh" in blocker
        for blocker in report.blockers
    )


def test_dead_launcher_package_references_do_not_create_runtime_skew(
    tmp_path: Path,
) -> None:
    """Package references after final exec are validated text, not runtime targets."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    with (launcher_root / "start.sh").open("a") as start_script:
        start_script.write("echo unrelated_package.wsgi:application\n")

    report = plan_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "ready"
    assert report.changed_files == []


def test_required_manage_command_without_selector_blocks_before_mutation(
    tmp_path: Path,
) -> None:
    """A required management command cannot run without its one-shot selector."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    start_script = launcher_root / "predeploy.sh"
    start_script.write_text(
        start_script.read_text().replace(
            'QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" '
            "python manage.py migrate --noinput",
            "python manage.py migrate --noinput",
        )
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any("required one-shot" in blocker for blocker in report.blockers)


def test_later_unguarded_manage_command_on_same_line_blocks_before_mutation(
    tmp_path: Path,
) -> None:
    """Every management-command invocation on a launcher line must be classified."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    with (launcher_root / "predeploy.sh").open("a") as start_script:
        start_script.write("python manage.py check && python manage.py migrate\n")

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any("python manage.py migrate" in blocker for blocker in report.blockers)


@pytest.mark.parametrize(
    "launcher_lines",
    [
        (
            'python -c "import subprocess; '
            "subprocess.run(['python', 'manage.py', 'migrate'])\"\n"
        ),
        (
            "python - <<'PY'\n"
            "import subprocess\n"
            'subprocess.run(["python", "manage.py", "migrate"])\n'
            "PY\n"
        ),
        (
            'python manage.py shell -c "import os; '
            "os.system('python manage.py migrate')\"\n"
        ),
        "python ./scripts/runtime_wrapper.py\n",
        "python manage.py shell < /tmp/runtime_payload.py\n",
    ],
)
def test_indirect_python_launcher_execution_blocks_before_mutation(
    tmp_path: Path,
    launcher_lines: str,
) -> None:
    """Executable Python payloads must not hide an unmarked manage.py process."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    launcher_package = "beta_site"
    start_script = launcher_root / "start.sh"
    gunicorn_line = f"exec gunicorn {launcher_package}.wsgi:application\n"
    start_script.write_text(
        start_script.read_text().replace(
            gunicorn_line,
            launcher_lines + gunicorn_line,
        )
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert report.verification_results == []
    assert any(
        "static" in blocker.lower() or "payload" in blocker.lower()
        for blocker in report.blockers
    )


@pytest.mark.parametrize(
    "docker_run",
    [
        (
            "RUN python -c \"import subprocess; subprocess.run(['python', "
            "'manage' + '.py', 'migrate'])\"\n"
        ),
        (
            'RUN python -c "import os; raise SystemExit('
            "os.system('python manage' + '.py migrate'))\"\n"
        ),
        ("RUN echo `python -c 'import os; os.system(\"python manage.py migrate\")'`\n"),
    ],
)
def test_indirect_docker_python_execution_blocks_before_mutation(
    tmp_path: Path,
    docker_run: str,
) -> None:
    """Docker build instructions must not hide an unmarked manage.py process."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    launcher_root = recipient
    dockerfile = launcher_root / "Dockerfile"
    dockerfile.write_text(
        dockerfile.read_text().replace(
            'CMD ["./start.sh"]\n', docker_run + 'CMD ["./start.sh"]\n'
        )
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert report.verification_results == []
    assert any("static" in blocker.lower() for blocker in report.blockers)


def test_python_package_identity_preserves_launcher_executables(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A valid package named python must not rewrite the Python executable."""
    donor = _write_project(
        tmp_path / "donor",
        slug="target-site",
        package="target_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="python",
        package="python",
        marker="recipient",
    )
    _install_verification_success_stub(monkeypatch)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    start_text = (recipient / "start.sh").read_text()
    predeploy_text = (recipient / "predeploy.sh").read_text()
    assert "python manage.py migrate" in predeploy_text
    assert "python manage.py createcachetable" in predeploy_text
    assert "target_site.wsgi:application" in start_text
    pyproject_text = (recipient / "pyproject.toml").read_text()
    assert 'python = "^3.14"' in pyproject_text
    assert 'python-decouple = "^3.8"' in pyproject_text
    compose_text = (recipient / "docker-compose.yml").read_text()
    assert "command: python manage.py runserver" in compose_text
    assert "command: target-site manage.py runserver" not in compose_text


def test_overlapping_identity_substitution_is_non_cascading(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A source slug inside its package must not rewrite replacement output."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site_v2",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta",
        package="beta_site",
        marker="recipient",
    )
    _install_verification_success_stub(monkeypatch)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready"
    start_script = (recipient / "start.sh").read_text()
    dockerfile = (recipient / "Dockerfile").read_text()
    assert "beta_site_v2.wsgi" in start_script
    assert "beta_site_v2.settings.production" in dockerfile
    assert "beta-site_site_v2" not in start_script + dockerfile


def test_home_e2e_heading_identity_rewrites_both_wordings() -> None:
    """The generated E2E heading keeps the recipient identity after migration."""
    from quickscale_core.utils.project_identity import ProjectIdentity
    from quickscale_devtools.website_migration.identity import (
        _replace_identity_text_for_path,
    )

    source = ProjectIdentity(slug="beta-site", package="beta_site")
    target = ProjectIdentity(slug="test80", package="test80")
    for heading in ("Welcome to beta-site", "Welcome to your beta-site dashboard"):
        text = (
            "await expect(page.getByRole('heading', "
            f"{{ name: '{heading}' }})).toBeVisible();\n"
        )
        rewritten = _replace_identity_text_for_path(
            text,
            relative_path="frontend/e2e/home.spec.ts",
            source=source,
            target=target,
        )
        assert "beta-site" not in rewritten
        assert "test80" in rewritten


def test_generated_seo_slug_slots_keep_fixed_prose() -> None:
    """A fixed SEO word equal to the slug is not rewritten as identity."""
    from quickscale_core.utils.project_identity import ProjectIdentity
    from quickscale_devtools.website_migration.identity import (
        _replace_identity_text_for_path,
    )

    source = ProjectIdentity(slug="starter", package="starter")
    target = ProjectIdentity(slug="donor", package="donor")
    views = (
        '        context["seo"] = build_seo(\n'
        '            "Welcome to starter",\n'
        '            description="The starter dashboard for starter.",\n'
        "        )\n"
    )
    rewritten = _replace_identity_text_for_path(
        views, relative_path="views.py", source=source, target=target
    )
    assert '"Welcome to donor"' in rewritten
    assert "The starter dashboard for donor." in rewritten
    assert "The donor dashboard" not in rewritten

    test_example = (
        '        assert b"<title>Welcome to starter</title>" in response.content\n'
    )
    rewritten = _replace_identity_text_for_path(
        test_example,
        relative_path="tests/test_example.py",
        source=source,
        target=target,
    )
    assert "<title>Welcome to donor</title>" in rewritten


def test_equal_source_slug_and_package_use_path_specific_identity_semantics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A one-word source identity must map slug and package contexts separately."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site_v2",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="test80",
        package="test80",
        marker="recipient",
    )
    _install_verification_success_stub(monkeypatch)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready"
    project_text = (recipient / "quickscale.yml").read_text()
    assert "slug: beta-site" in project_text
    assert "package: beta_site_v2" in project_text
    start_script = (recipient / "start.sh").read_text()
    dockerfile = (recipient / "Dockerfile").read_text()
    compose = (recipient / "docker-compose.yml").read_text()
    dashboard = (recipient / "templates" / "dashboard.html").read_text()
    assert "beta_site_v2.wsgi" in start_script
    assert "beta_site_v2.settings.production" in dockerfile
    assert "beta-site_backend" in compose
    assert "quickscale-backend:beta-site" in compose
    assert "com.quickscale.scope: beta-site" in compose
    assert "5432/beta_site_v2" in compose
    assert "beta_site_v2_app:beta_site_v2_app_password" in compose
    assert "Welcome to beta-site" in dashboard
    pyproject = (recipient / "pyproject.toml").read_text()
    assert 'name = "beta-site"' in pyproject
    assert 'packages = [{include = "beta_site_v2"}]' in pyproject
    assert 'DJANGO_SETTINGS_MODULE = "beta_site_v2.settings.local"' in pyproject
    package_root = recipient / "beta_site_v2"
    assert "ASGI config for beta-site project" in (package_root / "asgi.py").read_text()
    assert "beta_site_v2.settings.production" in (package_root / "asgi.py").read_text()
    base_text = (package_root / "settings" / "base.py").read_text()
    assert "Django base settings for beta-site project" in base_text
    assert 'QS_RUNTIME_DB_ROLE = "beta_site_v2_app"' in base_text
    local_text = (package_root / "settings" / "local.py").read_text()
    assert "Local development settings for beta-site" in local_text
    assert 'LOGGER = "beta_site_v2"' in local_text


def test_fresh_first_identity_fields_disambiguate_package_derived_slug_overlap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Structural fields distinguish a slug that equals a package-derived value."""
    donor = _write_project(
        tmp_path / "donor",
        slug="target-site",
        package="target_pkg",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="acme-frontend",
        package="acme",
        marker="recipient",
    )
    calls = _install_verification_success_stub(monkeypatch)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    assert calls
    assert not (recipient / "acme").exists()
    assert (recipient / "target_pkg").is_dir()
    assert 'name = "target-site"' in (recipient / "pyproject.toml").read_text()
    assert (
        '"name": "target_pkg-frontend"'
        in (recipient / "frontend" / "package.json").read_text()
    )
    compose_text = (recipient / "docker-compose.yml").read_text()
    assert "quickscale-backend:target-site" in compose_text
    assert "target_pkg_app:target_pkg_app_password" in compose_text


def test_malformed_authoritative_state_blocks_identity_before_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A malformed authoritative state file must block before identity writes."""
    donor = _write_project(
        tmp_path / "donor",
        slug="target-site",
        package="target_pkg",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="fresh-temp",
        package="fresh_temp",
        marker="recipient",
    )
    state_path = recipient / ".quickscale" / "state.yml"
    state_path.write_text("project: [not-a-mapping\n")
    calls = _install_verification_success_stub(monkeypatch)
    config_before = (recipient / "quickscale.yml").read_bytes()
    state_before = state_path.read_bytes()

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert (recipient / "quickscale.yml").read_bytes() == config_before
    assert state_path.read_bytes() == state_before
    assert (recipient / "fresh_temp").is_dir()
    assert not (recipient / "target_pkg").exists()
    assert any("state" in blocker.lower() for blocker in report.blockers)


def test_mismatched_authoritative_state_blocks_identity_before_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Well-formed state for another identity must block before identity writes."""
    donor = _write_project(
        tmp_path / "donor",
        slug="target-site",
        package="target_pkg",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="fresh-temp",
        package="fresh_temp",
        marker="recipient",
    )
    state_manager = StateManager(recipient)
    state = state_manager.load()
    assert state is not None
    state.project.slug = "stale-site"
    state.project.package = "stale_site"
    state_manager.save(state)
    calls = _install_verification_success_stub(monkeypatch)
    config_before = (recipient / "quickscale.yml").read_bytes()
    state_before = state_manager.state_file.read_bytes()

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert (recipient / "quickscale.yml").read_bytes() == config_before
    assert state_manager.state_file.read_bytes() == state_before
    assert (recipient / "fresh_temp").is_dir()
    assert not (recipient / "target_pkg").exists()
    assert any(
        "does not match the recipient identity" in blocker
        for blocker in report.blockers
    )


def test_matching_project_identity_still_validates_authoritative_state(
    tmp_path: Path,
) -> None:
    """Stale state must block even when donor and recipient identities already match."""
    donor = _write_project(
        tmp_path / "donor",
        slug="shared-site",
        package="shared_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="shared-site",
        package="shared_site",
        marker="recipient",
    )
    state_manager = StateManager(recipient)
    state = state_manager.load()
    assert state is not None
    state.project.slug = "stale-site"
    state.project.package = "stale_site"
    state_manager.save(state)

    report = plan_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any(
        "does not match the recipient identity" in blocker
        for blocker in report.blockers
    )


def test_identity_reconciliation_respects_authoritative_state_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A held state lock must stop fresh-first reconciliation before mutation."""
    donor = _write_project(
        tmp_path / "donor",
        slug="target-site",
        package="target_pkg",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="fresh-temp",
        package="fresh_temp",
        marker="recipient",
    )
    calls = _install_verification_success_stub(monkeypatch)
    config_before = (recipient / "quickscale.yml").read_bytes()
    state_path = recipient / ".quickscale" / "state.yml"
    state_before = state_path.read_bytes()
    lock = AdvisoryLock(recipient, operation="test-contention")

    with lock:
        report = run_website_migration(
            WebsiteMigrationInput(
                mode="fresh-first",
                donor=donor,
                recipient=recipient,
                dry_run=False,
            )
        )
        assert lock.lock_path.is_file()

    assert report.status == "blocked"
    assert report.phase == "fresh-first-partial"
    assert report.changed_files == []
    assert calls == []
    assert (recipient / "quickscale.yml").read_bytes() == config_before
    assert state_path.read_bytes() == state_before
    assert (recipient / "fresh_temp").is_dir()
    assert not (recipient / "target_pkg").exists()
    assert not lock.lock_path.exists()
    assert any("Advisory lock" in blocker for blocker in report.blockers)


def test_identity_reconciliation_records_package_rename_before_later_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A post-rename write failure must retain both sides of the rename in recovery data."""
    donor = _write_project(
        tmp_path / "donor",
        slug="target-site",
        package="target_pkg",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="fresh-temp",
        package="fresh_temp",
        marker="recipient",
    )
    source_package = recipient / "fresh_temp"
    target_package = recipient / "target_pkg"
    failing_path = target_package / "asgi.py"
    original_write_text = Path.write_text

    def fail_after_package_rename(
        path: Path, data: str, *args: object, **kwargs: object
    ) -> int:
        if path == failing_path:
            raise OSError("forced post-rename write failure")
        return original_write_text(path, data, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_after_package_rename)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert report.phase == "fresh-first-partial"
    assert not source_package.exists()
    assert target_package.is_dir()
    assert str(source_package) in report.changed_files
    assert str(target_package) in report.changed_files
    assert any(
        "forced post-rename write failure" in blocker for blocker in report.blockers
    )


def test_missing_effective_start_script_blocks_preflight(
    tmp_path: Path,
) -> None:
    """A missing effective start.sh must block instead of being silently skipped."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    missing_root = recipient
    (missing_root / "start.sh").unlink()

    report = plan_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert any("start.sh" in blocker for blocker in report.blockers)


def test_run_fresh_first_different_slug_executes_verification_and_preserves_boundaries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fresh-first execution should reconcile identity, copy donor content, and preserve recipient-managed files."""
    donor = _write_project(
        tmp_path / "donor",
        slug="experto-ai-web",
        package="experto_ai_web",
        marker="donor",
        modules=("auth", "blog", "social"),
        path_dependencies=(
            "quickscale-module-auth",
            "quickscale-module-blog",
            "quickscale-module-social",
        ),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="fresh-temp",
        package="fresh_temp",
        marker="recipient",
        modules=("auth", "blog"),
        path_dependencies=("quickscale-module-auth", "quickscale-module-blog"),
    )
    (recipient / "modules" / "social").mkdir(parents=True)

    donor_package_dir = donor / "experto_ai_web"
    recipient_package_dir = recipient / "fresh_temp"

    (donor / "frontend" / "src" / "App.tsx").write_text(
        "export default function App() { return 'donor-app'; }\n"
    )
    (recipient / "frontend" / "src" / "App.tsx").write_text(
        "export default function App() { return 'recipient-app'; }\n"
    )
    (donor / "frontend" / "src" / "pages" / "About.tsx").write_text(
        "export default 'donor-about';\n"
    )
    (donor / "frontend" / "src" / "pages" / "Dashboard.tsx").write_text(
        "export default 'donor-dashboard';\n"
    )
    (recipient / "frontend" / "src" / "pages" / "Dashboard.tsx").write_text(
        "export default 'recipient-dashboard';\n"
    )
    (donor / "frontend" / "src" / "components" / "layout" / "Nav.tsx").write_text(
        "export default 'donor-layout';\n"
    )
    (recipient / "frontend" / "src" / "components" / "layout" / "Nav.tsx").write_text(
        "export default 'recipient-layout';\n"
    )
    (donor / "frontend" / "src" / "components" / "ui" / "Button.tsx").write_text(
        "export default 'donor-ui';\n"
    )
    (recipient / "frontend" / "src" / "components" / "ui" / "Button.tsx").write_text(
        "export default 'recipient-ui';\n"
    )
    (donor / "frontend" / "src" / "assets").mkdir(parents=True, exist_ok=True)
    (recipient / "frontend" / "src" / "assets").mkdir(parents=True, exist_ok=True)
    (donor / "frontend" / "src" / "assets" / "logo.txt").write_text("donor-logo\n")
    (recipient / "frontend" / "src" / "assets" / "logo.txt").write_text(
        "recipient-logo\n"
    )

    (donor_package_dir / "urls.py").write_text("# donor-urls-marker\n")
    (donor_package_dir / "views.py").write_text("# donor-views-marker\n")
    (donor_package_dir / "context_processors.py").write_text(
        "# donor-context-processors-marker\n"
    )
    (donor_package_dir / "middleware.py").write_text("# donor-middleware-marker\n")
    (donor_package_dir / "sitemaps.py").write_text("# donor-sitemaps-marker\n")
    env_calls: list[tuple[tuple[str, ...], dict[str, str] | None]] = []
    model_inputs: list[tuple[tuple[str, ...], str | None]] = []
    ambient_venv = tmp_path / "ambient-venv"
    ambient_venv_bin = str(ambient_venv / "bin")
    monkeypatch.setenv("VIRTUAL_ENV", str(ambient_venv))
    monkeypatch.setenv("POETRY_ACTIVE", "1")
    monkeypatch.setenv("PATH", os.pathsep.join((ambient_venv_bin, "/usr/bin")))
    calls = _install_verification_success_stub(
        monkeypatch, env_calls, model_inputs=model_inputs
    )
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready"
    assert report.phase == "fresh-first-executed"
    assert report.identity_reconciliation_required is True
    _assert_verification_report(report, recipient, calls)

    poetry_envs = {
        command: env
        for command, env in env_calls
        if command
        in {
            ("poetry", "lock"),
            ("poetry", "install"),
            ("poetry", "run", "pytest"),
        }
    }
    assert set(poetry_envs) == {
        ("poetry", "lock"),
        ("poetry", "install"),
        ("poetry", "run", "pytest"),
    }
    for isolated_env in poetry_envs.values():
        assert isolated_env is not None
        assert "VIRTUAL_ENV" not in isolated_env
        assert "POETRY_ACTIVE" not in isolated_env
        assert ambient_venv_bin not in isolated_env["PATH"]
        assert isolated_env["POETRY_VIRTUALENVS_IN_PROJECT"] == "true"

    pytest_env = poetry_envs[("poetry", "run", "pytest")]
    assert pytest_env["QS_ALLOW_BYPASSRLS"] == "1"

    ambient_commands = {
        command
        for command, env in env_calls
        if command
        not in {
            ("poetry", "lock"),
            ("poetry", "install"),
            ("poetry", "run", "pytest"),
        }
        and command[:1] != ("docker",)
        and env is None
    }
    assert ambient_commands == {
        ("pnpm", "install", "--config.confirmModulesPurge=false"),
        ("pnpm", "build"),
        ("pnpm", "test"),
    }

    migrate_command = ("poetry", "run", "python", "manage.py", "migrate")
    service_envs = {
        command: env for command, env in env_calls if command == migrate_command
    }
    assert set(service_envs) == {migrate_command}
    manage_env = service_envs[migrate_command]
    assert manage_env is not None
    project_name = _compose_project_name_from_calls(calls)
    up_input = next(
        model_input
        for command, model_input in model_inputs
        if command == _compose_model_argv(project_name, "up", "-d", "db")
    )
    assert up_input is not None
    published_port = json.loads(up_input)["services"]["db"]["ports"][0]["published"]
    assert manage_env["DATABASE_URL"] == (
        f"postgresql://postgres:postgres@127.0.0.1:{published_port}/beta_site"
    )
    assert manage_env["QS_RUNTIME_DB_URL"] == ""
    assert manage_env["QS_PRIVILEGED_COMMAND"] == "migrate"

    new_package_dir = recipient / "experto_ai_web"
    assert new_package_dir.is_dir()
    assert not recipient_package_dir.exists()
    assert report.recipient is not None
    assert report.recipient.identity.slug == "experto-ai-web"
    assert report.recipient.identity.package == "experto_ai_web"

    quickscale_text = (recipient / "quickscale.yml").read_text()
    assert "slug: experto-ai-web" in quickscale_text
    assert "package: experto_ai_web" in quickscale_text
    reconciled_state = StateManager(recipient).load()
    assert reconciled_state is not None
    assert reconciled_state.project.slug == "experto-ai-web"
    assert reconciled_state.project.package == "experto_ai_web"
    assert set(reconciled_state.managed_files) == {
        "experto_ai_web/settings/modules.py",
        "experto_ai_web/urls_modules.py",
    }

    pyproject_text = (recipient / "pyproject.toml").read_text()
    assert 'name = "experto-ai-web"' in pyproject_text
    assert 'packages = [{include = "experto_ai_web"}]' in pyproject_text
    assert 'DJANGO_SETTINGS_MODULE = "experto_ai_web.settings.local"' in pyproject_text
    assert (
        'quickscale-module-social = {path = "./modules/social", develop = true}'
        in pyproject_text
    )

    manage_text = (recipient / "manage.py").read_text()
    assert "experto_ai_web.settings.local" in manage_text
    assert "recipient-manage-marker" in manage_text
    assert "donor-manage-marker" not in manage_text

    dockerfile_text = (recipient / "Dockerfile").read_text()
    assert "recipient-docker-marker" in dockerfile_text
    assert "experto_ai_web.settings.production" in dockerfile_text
    assert "fresh_temp.settings.production" not in dockerfile_text
    assert "donor-docker-marker" not in dockerfile_text

    compose_text = (recipient / "docker-compose.yml").read_text()
    assert "recipient-compose-marker" in compose_text
    assert "experto-ai-web_backend" in compose_text
    assert (
        "DATABASE_URL=postgresql://postgres:postgres@db:5432/experto_ai_web"
        in compose_text
    )
    assert "donor-compose-marker" not in compose_text

    dashboard_text = (recipient / "templates" / "dashboard.html").read_text()
    assert "Welcome to experto-ai-web" in dashboard_text

    start_sh_text = (recipient / "start.sh").read_text()
    assert "experto_ai_web.wsgi" in start_sh_text
    assert "fresh_temp.wsgi" not in start_sh_text

    base_text = (new_package_dir / "settings" / "base.py").read_text()
    assert "recipient-base-marker" in base_text
    assert "experto_ai_web.urls" in base_text
    assert "fresh_temp.urls" not in base_text
    assert "donor-base-marker" not in base_text

    local_text = (new_package_dir / "settings" / "local.py").read_text()
    assert "recipient-local-marker" in local_text
    assert 'LOGGER = "experto_ai_web"' in local_text
    assert 'LOGGER = "fresh_temp"' not in local_text
    assert "donor-local-marker" not in local_text

    assert (
        "recipient-modules-marker"
        in (new_package_dir / "settings" / "modules.py").read_text()
    )
    assert (
        "recipient-urls-modules-marker"
        in (new_package_dir / "urls_modules.py").read_text()
    )
    # A legacy recipient railway.json is left untouched for the operator's
    # deployment-contract action to delete.
    assert "recipient-railway-marker" in (recipient / "railway.json").read_text()

    assert "donor-app" in (recipient / "frontend" / "src" / "App.tsx").read_text()
    assert (
        "donor-about"
        in (recipient / "frontend" / "src" / "pages" / "About.tsx").read_text()
    )
    assert (
        "recipient-dashboard"
        in (recipient / "frontend" / "src" / "pages" / "Dashboard.tsx").read_text()
    )
    assert (
        "donor-layout"
        in (
            recipient / "frontend" / "src" / "components" / "layout" / "Nav.tsx"
        ).read_text()
    )
    assert (
        "recipient-ui"
        in (
            recipient / "frontend" / "src" / "components" / "ui" / "Button.tsx"
        ).read_text()
    )
    assert (
        "donor-logo"
        in (recipient / "frontend" / "src" / "assets" / "logo.txt").read_text()
    )

    assert "donor-urls-marker" in (new_package_dir / "urls.py").read_text()
    assert "donor-views-marker" in (new_package_dir / "views.py").read_text()
    assert (
        "donor-context-processors-marker"
        in (new_package_dir / "context_processors.py").read_text()
    )
    assert "donor-middleware-marker" in (new_package_dir / "middleware.py").read_text()
    assert "donor-sitemaps-marker" in (new_package_dir / "sitemaps.py").read_text()
    assert (
        "donor-production-marker"
        in (new_package_dir / "settings" / "production.py").read_text()
    )

    assert any(
        action.action == "run-local-smoke-checks"
        for action in report.pending_manual_actions
    )
    assert any(path.endswith("quickscale.yml") for path in report.changed_files)
    assert any(path.endswith(".quickscale/state.yml") for path in report.changed_files)
    assert any(path.endswith("frontend/src/App.tsx") for path in report.changed_files)


def test_run_fresh_first_same_slug_skips_identity_reconciliation_and_copies_only_allowed_surfaces(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fresh-first execution should skip identity reconciliation when slug/package already match."""
    donor = _write_project(
        tmp_path / "donor",
        slug="bap-web",
        package="bap_web",
        marker="donor",
        modules=("auth", "social"),
        path_dependencies=("quickscale-module-auth", "quickscale-module-social"),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="bap-web",
        package="bap_web",
        marker="recipient",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    (recipient / "modules" / "social").mkdir(parents=True)

    package_dir = recipient / "bap_web"
    donor_package_dir = donor / "bap_web"

    (donor / "frontend" / "src" / "App.tsx").write_text(
        "export default function App() { return 'donor-app'; }\n"
    )
    (donor / "frontend" / "src" / "pages" / "About.tsx").write_text(
        "export default 'donor-about';\n"
    )
    (recipient / "frontend" / "src" / "pages" / "Dashboard.tsx").write_text(
        "export default 'recipient-dashboard';\n"
    )
    (donor / "frontend" / "src" / "components" / "layout" / "Nav.tsx").write_text(
        "export default 'donor-layout';\n"
    )
    (recipient / "frontend" / "src" / "components" / "ui" / "Button.tsx").write_text(
        "export default 'recipient-ui';\n"
    )
    (donor / "frontend" / "src" / "assets").mkdir(parents=True, exist_ok=True)
    (donor / "frontend" / "src" / "assets" / "logo.txt").write_text("donor-logo\n")
    (recipient / "frontend" / "src" / "assets").mkdir(parents=True, exist_ok=True)
    (recipient / "frontend" / "src" / "assets" / "logo.txt").write_text(
        "recipient-logo\n"
    )

    (donor_package_dir / "urls.py").write_text("# donor-urls-marker\n")
    (donor_package_dir / "views.py").write_text("# donor-views-marker\n")
    (donor_package_dir / "context_processors.py").write_text(
        "# donor-context-processors-marker\n"
    )
    calls = _install_verification_success_stub(monkeypatch)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready"
    assert report.identity_reconciliation_required is False
    _assert_verification_report(report, recipient, calls)

    assert package_dir.is_dir()
    assert report.recipient is not None
    assert report.recipient.package_dir == package_dir

    quickscale_text = (recipient / "quickscale.yml").read_text()
    assert "slug: bap-web" in quickscale_text
    assert "package: bap_web" in quickscale_text

    pyproject_text = (recipient / "pyproject.toml").read_text()
    assert 'name = "bap-web"' in pyproject_text
    assert 'packages = [{include = "bap_web"}]' in pyproject_text
    assert (
        'quickscale-module-social = {path = "./modules/social", develop = true}'
        in pyproject_text
    )

    manage_text = (recipient / "manage.py").read_text()
    assert "recipient-manage-marker" in manage_text
    assert "donor-manage-marker" not in manage_text

    base_text = (package_dir / "settings" / "base.py").read_text()
    assert "recipient-base-marker" in base_text
    assert "donor-base-marker" not in base_text

    local_text = (package_dir / "settings" / "local.py").read_text()
    assert "recipient-local-marker" in local_text
    assert "donor-local-marker" not in local_text

    assert (
        "recipient-modules-marker"
        in (package_dir / "settings" / "modules.py").read_text()
    )
    assert (
        "recipient-urls-modules-marker" in (package_dir / "urls_modules.py").read_text()
    )
    # A legacy recipient railway.json is left untouched for the operator's
    # deployment-contract action to delete.
    assert "recipient-railway-marker" in (recipient / "railway.json").read_text()

    assert "donor-app" in (recipient / "frontend" / "src" / "App.tsx").read_text()
    assert (
        "donor-about"
        in (recipient / "frontend" / "src" / "pages" / "About.tsx").read_text()
    )
    assert (
        "recipient-dashboard"
        in (recipient / "frontend" / "src" / "pages" / "Dashboard.tsx").read_text()
    )
    assert (
        "donor-layout"
        in (
            recipient / "frontend" / "src" / "components" / "layout" / "Nav.tsx"
        ).read_text()
    )
    assert (
        "recipient-ui"
        in (
            recipient / "frontend" / "src" / "components" / "ui" / "Button.tsx"
        ).read_text()
    )
    assert (
        "donor-logo"
        in (recipient / "frontend" / "src" / "assets" / "logo.txt").read_text()
    )

    assert "donor-urls-marker" in (package_dir / "urls.py").read_text()
    assert "donor-views-marker" in (package_dir / "views.py").read_text()
    assert (
        "donor-context-processors-marker"
        in (package_dir / "context_processors.py").read_text()
    )
    assert (
        "donor-production-marker"
        in (package_dir / "settings" / "production.py").read_text()
    )

    assert "no reconciliation was required" in _find_step_detail(
        report, "identity-reconciliation"
    )
    assert any(
        action.action == "run-local-smoke-checks"
        for action in report.pending_manual_actions
    )


def test_run_website_migration_cli_writes_report_and_stdout_json(
    tmp_path: Path,
) -> None:
    """CLI execution should emit a readable summary, JSON, and an optional report file."""
    donor = _write_project(
        tmp_path / "donor",
        slug="donor-app",
        package="donor_app",
        marker="donor",
        modules=("auth", "blog"),
        path_dependencies=("quickscale-module-auth", "quickscale-module-blog"),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="recipient-app",
        package="recipient_app",
        marker="recipient",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    (recipient / "modules" / "blog").mkdir(parents=True)
    report_path = tmp_path / "artifacts" / "beta-report.json"
    stdout = io.StringIO()

    exit_code = run_website_migration_cli(
        [
            "fresh-first",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(report_path),
        ],
        stdout=stdout,
    )
    assert exit_code == 0
    output = stdout.getvalue()
    summary, json_payload = output.strip().split("\n\n", maxsplit=1)
    assert "Website migration summary" in summary
    assert "Runtime provenance:" in summary
    parsed_stdout_json = json.loads(json_payload)
    assert parsed_stdout_json["report_version"] == "1"
    assert parsed_stdout_json["mode"] == "fresh-first"
    assert parsed_stdout_json["runtime_provenance"] == {
        "settings_production": "donor",
        "start_sh": "recipient",
        "dockerfile": "recipient",
    }
    assert report_path.exists()
    parsed_file_json = json.loads(report_path.read_text())
    assert parsed_file_json["written_report_path"] == str(report_path.resolve())


# ---------------------------------------------------------------------------
# Helper-focused tests for the TOML rewrite helpers
# ---------------------------------------------------------------------------


_PYPROJECT_WITH_ARRAY_OF_TABLES = (
    "[tool.poetry]\n"
    'name = "demo"\n'
    'version = "0.1.0"\n'
    "packages = [{include = 'demo'}]\n"
    "\n"
    "[tool.poetry.dependencies]\n"
    'python = "^3.14"\n'
    "\n"
    "[[tool.poetry.dependencies.quickscale-module-extra]]\n"
    'name = "extra-source"\n'
    'url = "https://example.com/simple"\n'
    "\n"
    "[tool.poetry.group.dev.dependencies]\n"
    'pytest = "^9.0.0"\n'
    "\n"
    "[tool.pytest.ini_options]\n"
    'DJANGO_SETTINGS_MODULE = "demo.settings.local"\n'
)


def test_write_validated_toml_accepts_valid_content(tmp_path: Path) -> None:
    """The validator should accept TOML that round-trips through tomllib.loads."""
    target = tmp_path / "pyproject.toml"
    _write_validated_toml(target, _PYPROJECT_WITH_ARRAY_OF_TABLES)
    assert target.read_text() == _PYPROJECT_WITH_ARRAY_OF_TABLES


def test_write_validated_toml_rejects_invalid_content(tmp_path: Path) -> None:
    """The validator should refuse to write TOML that does not parse."""
    target = tmp_path / "pyproject.toml"
    invalid = "[tool.poetry.dependencies]\npython = ^3.14\n"  # missing quotes
    with pytest.raises(ValueError, match="invalid TOML"):
        _write_validated_toml(target, invalid)
    assert not target.exists()


def test_locate_toml_section_bounds_ignores_child_array_of_tables() -> None:
    """The end boundary should keep child [[parent.child]] headers in the body."""
    lines = _PYPROJECT_WITH_ARRAY_OF_TABLES.splitlines()
    start, end = _locate_toml_section_bounds(lines, "tool.poetry.dependencies")
    assert lines[start].strip() == "[tool.poetry.dependencies]"
    body = lines[start + 1 : end]
    # The [[array-of-tables]] header that is a strict child of the section
    # is still part of the section body and must not be the boundary.
    assert any(line.strip().startswith("[[") for line in body)
    assert lines[end].strip() == "[tool.poetry.group.dev.dependencies]"


def test_locate_toml_section_bounds_treats_nested_tables_as_same_section() -> None:
    """A nested-table header (foo.bar.child) must not end the foo.bar section."""
    document = (
        "[tool.poetry]\n"
        'name = "demo"\n'
        "\n"
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        "\n"
        "[tool.poetry.dependencies.sources]\n"
        'default = {url = "https://pypi.org/simple"}\n'
        "\n"
        "[tool.poetry.group.dev.dependencies]\n"
        'pytest = "^9.0.0"\n'
    )
    lines = document.splitlines()
    start, end = _locate_toml_section_bounds(lines, "tool.poetry.dependencies")
    body = lines[start + 1 : end]
    assert any(line.strip() == "[tool.poetry.dependencies.sources]" for line in body)
    assert lines[end].strip() == "[tool.poetry.group.dev.dependencies]"


def test_locate_toml_section_bounds_raises_when_section_missing() -> None:
    """A missing section header should raise a clear ValueError."""
    with pytest.raises(ValueError, match="Unable to locate"):
        _locate_toml_section_bounds(
            ["[tool.poetry]", 'name = "demo"'], "tool.poetry.dependencies"
        )


def test_locate_toml_section_bounds_terminates_at_sibling_array_of_tables() -> None:
    """A sibling [[...]] header must terminate the active section bounds.

    Unlike child array-of-tables (``[[parent.child]]``), a sibling
    array-of-tables such as ``[[tool.poetry.source]]`` is not part of the
    ``tool.poetry.dependencies`` section and must end the body scan.
    """
    document = (
        "[tool.poetry]\n"
        'name = "demo"\n'
        "\n"
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        "\n"
        "[[tool.poetry.source]]\n"
        'name = "private"\n'
        'url = "https://example.com/simple"\n'
        "\n"
        "[tool.poetry.group.dev.dependencies]\n"
        'pytest = "^9.0.0"\n'
    )
    lines = document.splitlines()
    start, end = _locate_toml_section_bounds(lines, "tool.poetry.dependencies")
    assert lines[start].strip() == "[tool.poetry.dependencies]"
    # The sibling [[tool.poetry.source]] must NOT be inside the body.
    body = lines[start + 1 : end]
    assert not any("[[tool.poetry.source]]" in line for line in body)
    assert lines[end].strip() == "[[tool.poetry.source]]"


def test_locate_toml_section_bounds_keeps_child_array_of_tables_in_body() -> None:
    """A child [[parent.child]] header must remain inside the section body."""
    document = (
        "[tool.poetry]\n"
        'name = "demo"\n'
        "\n"
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        "\n"
        "[[tool.poetry.dependencies.extra-source]]\n"
        'name = "extra"\n'
        'url = "https://example.com/simple"\n'
        "\n"
        "[tool.poetry.group.dev.dependencies]\n"
        'pytest = "^9.0.0"\n'
    )
    lines = document.splitlines()
    start, end = _locate_toml_section_bounds(lines, "tool.poetry.dependencies")
    body = lines[start + 1 : end]
    assert any("[[tool.poetry.dependencies.extra-source]]" in line for line in body)
    assert lines[end].strip() == "[tool.poetry.group.dev.dependencies]"


def test_insert_missing_path_dependencies_inserts_before_array_of_tables(
    tmp_path: Path,
) -> None:
    """Parent-table keys must be inserted before a child array-of-tables header."""
    target = tmp_path / "pyproject.toml"
    target.write_text(_PYPROJECT_WITH_ARRAY_OF_TABLES)

    changed = _insert_missing_path_dependencies(
        target,
        {
            "quickscale-module-blog": {
                "path": "./modules/blog",
                "develop": True,
            }
        },
    )

    assert changed is True
    updated = target.read_text()
    # The new path dependency is present and formatted as an inline table.
    assert "quickscale-module-blog" in updated
    assert '{path = "./modules/blog", develop = true}' in updated
    # The [[...]] array-of-tables that lived under the same section is still
    # there because insertion only adds lines.
    assert "[[tool.poetry.dependencies.quickscale-module-extra]]" in updated
    # Parent keys after a child header would bind to the child table instead.
    extra_idx = updated.index("[[tool.poetry.dependencies.quickscale-module-extra]]")
    new_dep_idx = updated.index("quickscale-module-blog")
    assert new_dep_idx < extra_idx
    import tomllib

    parsed = tomllib.loads(updated)
    assert parsed["tool"]["poetry"]["dependencies"]["quickscale-module-blog"] == {
        "path": "./modules/blog",
        "develop": True,
    }
    # Sibling sections remain after the rewritten body.
    assert "[tool.poetry.group.dev.dependencies]" in updated
    assert "[tool.pytest.ini_options]" in updated


def test_insert_missing_path_dependencies_inserts_before_nested_tables(
    tmp_path: Path,
) -> None:
    """Parent-table keys must be inserted before a nested child table."""
    document = (
        "[tool.poetry]\n"
        'name = "demo"\n'
        "\n"
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        "\n"
        "[tool.poetry.dependencies.sources]\n"
        'default = {url = "https://pypi.org/simple"}\n'
        "\n"
        "[tool.pytest.ini_options]\n"
        'DJANGO_SETTINGS_MODULE = "demo.settings.local"\n'
    )
    target = tmp_path / "pyproject.toml"
    target.write_text(document)

    changed = _insert_missing_path_dependencies(
        target,
        {
            "quickscale-module-blog": {
                "path": "./modules/blog",
                "develop": True,
            }
        },
    )

    assert changed is True
    updated = target.read_text()
    # The nested table declaration is still present (insertion only adds).
    assert "[tool.poetry.dependencies.sources]" in updated
    assert 'default = {url = "https://pypi.org/simple"}' in updated
    # The new entry must remain a key of the parent dependency table.
    new_dep_idx = updated.index("quickscale-module-blog")
    nested_idx = updated.index("[tool.poetry.dependencies.sources]")
    assert new_dep_idx < nested_idx
    import tomllib

    parsed = tomllib.loads(updated)
    assert parsed["tool"]["poetry"]["dependencies"]["quickscale-module-blog"] == {
        "path": "./modules/blog",
        "develop": True,
    }
    # The section that lives after the rewritten body is still intact.
    assert "[tool.pytest.ini_options]" in updated


def test_insert_missing_path_dependencies_returns_false_for_empty(
    tmp_path: Path,
) -> None:
    """An empty dependency map is a no-op and should not touch the file."""
    target = tmp_path / "pyproject.toml"
    target.write_text(_PYPROJECT_WITH_ARRAY_OF_TABLES)
    before = target.read_text()

    changed = _insert_missing_path_dependencies(target, {})

    assert changed is False
    assert target.read_text() == before


def test_insert_missing_path_dependencies_raises_when_section_missing(
    tmp_path: Path,
) -> None:
    """Missing [tool.poetry.dependencies] should raise a clear error."""
    target = tmp_path / "pyproject.toml"
    target.write_text("[tool.poetry]\nname = 'demo'\n")
    with pytest.raises(ValueError, match="Unable to locate"):
        _insert_missing_path_dependencies(
            target,
            {"quickscale-module-blog": {"path": "./modules/blog", "develop": True}},
        )


# Regression tests: recipient-only non-path dependency visibility and
# subprocess timeout hardening (Phase 3 roadmap items)
# ---------------------------------------------------------------------------


def test_verification_command_timeout_blocks_with_actionable_diagnostic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A hung verification command must fail the migration with a bounded timeout diagnostic.

    The fresh-first verification stack must record the timeout as a failure
    with a descriptive stderr, and the report must be blocked with a message
    that names the timed-out command and the remediation knob.
    """
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )

    original_run = subprocess.run

    def fake_run_with_verification_timeout(command, cwd=None, **kwargs):
        command_tuple = tuple(command)
        if command_tuple == ("poetry", "lock"):
            raise subprocess.TimeoutExpired(command, kwargs.get("timeout"))
        return original_run(command, cwd=cwd, **kwargs)

    monkeypatch.setattr(subprocess, "run", fake_run_with_verification_timeout)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert report.phase == "fresh-first-partial"

    # The timed-out verification command must appear as a failed result.
    timed_out_results = [
        result
        for result in report.verification_results
        if result.command == "poetry lock"
    ]
    assert len(timed_out_results) == 1
    assert timed_out_results[0].status == "failed"
    assert "timed out" in timed_out_results[0].stderr.lower()

    # The blocker must name the command and the remediation knob.
    assert any(
        "poetry lock" in blocker and "timed out" in blocker.lower()
        for blocker in report.blockers
    )
    assert any(
        "VERIFICATION_COMMAND_TIMEOUT_SECONDS" in blocker for blocker in report.blockers
    )


def test_verification_command_nonzero_exit_blocks_and_stops_stack(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A nonzero verification exit should be recorded and stop later commands."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        return subprocess.CompletedProcess(
            command_tuple,
            7,
            stdout="nonzero stdout",
            stderr="nonzero stderr",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert calls == [EXPECTED_VERIFICATION_SEQUENCE[0][0]]
    assert len(report.verification_results) == 1
    result = report.verification_results[0]
    assert result.command == "poetry lock"
    assert result.status == "failed"
    assert result.return_code == 7
    assert result.stdout == "nonzero stdout"
    assert result.stderr == "nonzero stderr"
    assert report.blockers == [
        "run-verification-stack failed: Verification command failed with exit code 7: poetry lock"
    ]


def test_verification_command_launch_oserror_blocks_and_stops_stack(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A verification launch OSError should be recorded and stop later commands."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        raise OSError("poetry executable missing")

    monkeypatch.setattr(subprocess, "run", fake_run)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert calls == [EXPECTED_VERIFICATION_SEQUENCE[0][0]]
    assert len(report.verification_results) == 1
    result = report.verification_results[0]
    assert result.command == "poetry lock"
    assert result.status == "failed"
    assert result.return_code is None
    assert result.stdout == ""
    assert result.stderr == "poetry executable missing"
    assert report.blockers == [
        "run-verification-stack failed: Verification command failed to start: poetry lock: poetry executable missing"
    ]


def test_verification_specs_mark_only_build_and_test_commands_as_pre_port() -> None:
    """Only the build and test surfaces depend on pre-port donor sources."""
    pre_port = [
        spec.display_command
        for spec in VERIFICATION_COMMAND_SPECS
        if spec.pre_port_surface
    ]
    blocking = [
        spec.display_command
        for spec in VERIFICATION_COMMAND_SPECS
        if not spec.pre_port_surface
    ]
    assert pre_port == ["pnpm build", "poetry run pytest", "pnpm test"]
    assert blocking == [
        "poetry lock",
        "poetry install",
        "pnpm install",
        "poetry run python manage.py migrate",
    ]


def test_pre_port_verification_failure_is_recorded_and_the_prompt_is_written(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failing build/test surface is recorded, not blocked, and the prompt names it."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, cwd=None, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if command_tuple == ("pnpm", "build"):
            return subprocess.CompletedProcess(
                command_tuple, 2, stdout="tsc stdout", stderr="TS2305 pre-port surface"
            )
        if command_tuple == ("poetry", "run", "pytest"):
            return subprocess.CompletedProcess(
                command_tuple, 1, stdout="coverage stdout", stderr="coverage gate"
            )
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        return subprocess.CompletedProcess(command_tuple, 0, stdout="stdout", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    assert report.phase == "fresh-first-executed"
    assert report.blockers == []
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    assert (
        "docker",
        "compose",
        "--project-name",
        project_name,
        "-f",
        "-",
        "down",
    ) in calls

    results = {result.command: result for result in report.verification_results}
    assert list(results) == [
        display for _argv, display, _cwd_suffix in EXPECTED_VERIFICATION_SEQUENCE
    ]
    recorded = results["pnpm build"]
    assert recorded.status == "failed"
    assert recorded.return_code == 2
    assert recorded.stdout == "tsc stdout"
    assert recorded.stderr == "TS2305 pre-port surface"
    assert recorded.pre_port_surface is True
    assert results["poetry run pytest"].status == "failed"
    assert results["poetry run pytest"].pre_port_surface is True
    # Every command after the recorded failures still ran.
    assert results["poetry run python manage.py migrate"].status == "passed"
    assert results["pnpm test"].status == "passed"

    actions = {action.action: action for action in report.pending_manual_actions}
    build_action = actions["resolve-pre-port-surface-pnpm-build"]
    assert build_action.paths == ["frontend"]
    assert "exit code 2" in build_action.detail
    assert "TS2305 pre-port surface" in build_action.detail
    assert build_action.rule
    pytest_action = actions["resolve-pre-port-surface-poetry-run-pytest"]
    assert pytest_action.paths == ["."]
    assert "exit code 1" in pytest_action.detail
    assert "coverage gate" in pytest_action.detail

    prompt_path = recipient / "MIGRATION_PROMPT.md"
    assert prompt_path.is_file()
    prompt = prompt_path.read_text()
    assert "`pnpm build` — failed" in prompt
    assert "`poetry run pytest` — failed" in prompt
    assert "resolve-pre-port-surface-pnpm-build" in prompt
    assert "resolve-pre-port-surface-poetry-run-pytest" in prompt

    verification_step = _find_step_detail(report, "run-verification-stack")
    assert "Recorded pre-port surface failures" in verification_step
    assert "pnpm build" in verification_step
    assert "poetry run pytest" in verification_step


def test_pre_port_verification_timeout_still_blocks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A hung pre-port command is an environment failure and still blocks."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )

    def fake_run(command, **kwargs):
        command_tuple = tuple(command)
        if command_tuple == ("pnpm", "build"):
            raise subprocess.TimeoutExpired(command, kwargs.get("timeout"))
        return subprocess.CompletedProcess(command_tuple, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert report.phase == "fresh-first-partial"
    assert any(
        "pnpm build" in blocker and "timed out" in blocker.lower()
        for blocker in report.blockers
    )
    assert not any(
        result.command == "poetry run python manage.py migrate"
        for result in report.verification_results
    )
    assert not (recipient / "MIGRATION_PROMPT.md").exists()


def test_recipient_services_database_unhealthy_blocks_and_cleans_up(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A database that never turns healthy blocks before the migration runs."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if (
            command_tuple[:2] == ("docker", "inspect")
            and command_tuple[3] == "{{.State.Health.Status}}"
        ):
            return subprocess.CompletedProcess(
                command_tuple, 0, stdout="starting", stderr=""
            )
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        return subprocess.CompletedProcess(command_tuple, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(
        "quickscale_devtools.website_migration.services.RECIPIENT_SERVICES_READY_TIMEOUT_SECONDS",
        0,
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert report.phase == "fresh-first-partial"
    assert any("did not become healthy" in blocker for blocker in report.blockers), (
        report.blockers
    )
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    assert _compose_model_argv(project_name, "up", "-d", "db") in calls
    assert (
        "docker",
        "compose",
        "--project-name",
        project_name,
        "-f",
        "-",
        "down",
    ) in calls
    assert not any(
        result.command == "poetry run python manage.py migrate"
        for result in report.verification_results
    )


def test_project_ci_test_environment_reads_the_test_job_and_falls_back_safely(
    tmp_path: Path,
) -> None:
    """The CI test-job env is the verification credential contract."""
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    assert project_ci_test_environment(recipient) == {}

    workflow_dir = recipient / ".github" / "workflows"
    workflow_dir.mkdir(parents=True)
    workflow_path = workflow_dir / "ci.yml"
    workflow_path.write_text("not: [valid")
    assert project_ci_test_environment(recipient) == {}

    workflow_path.write_text("jobs:\n  test:\n    env:\n      NOT_A_DICT: [1]\n")
    assert project_ci_test_environment(recipient) == {}

    workflow_path.write_text(
        "jobs:\n"
        "  test:\n"
        "    env:\n"
        "      POSTHOG_API_KEY: ph_test_ci\n"
        "      SOME_NUMBER: 7\n"
        "      NON_SCALAR: [a]\n"
        "  other:\n"
        "    env:\n"
        "      IGNORED: value\n"
    )
    assert project_ci_test_environment(recipient) == {
        "POSTHOG_API_KEY": "ph_test_ci",
        "SOME_NUMBER": "7",
    }


def test_project_ci_test_environment_reads_the_managed_file(tmp_path: Path) -> None:
    """The managed CI environment file is the current credential contract (SA286)."""
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    managed = recipient / ".github" / "quickscale-ci-env"
    managed.parent.mkdir(parents=True)
    managed.write_text(
        "# the managed file carries NAME=value lines\n"
        "\n"
        "POSTHOG_API_KEY=ph_test_ci\n"
        "QS_NOTIFICATIONS_WEBHOOK_SECRET=whsec_YWFhYWFhYWFhYWFhYWFhYQ==\n"
    )
    assert project_ci_test_environment(recipient) == {
        "POSTHOG_API_KEY": "ph_test_ci",
        "QS_NOTIFICATIONS_WEBHOOK_SECRET": "whsec_YWFhYWFhYWFhYWFhYWFhYQ==",
    }

    # A job-level declaration still wins on a name both sources carry.
    workflow_dir = recipient / ".github" / "workflows"
    workflow_dir.mkdir(parents=True)
    (workflow_dir / "ci.yml").write_text(
        "jobs:\n  test:\n    env:\n      POSTHOG_API_KEY: job_value\n"
    )
    assert project_ci_test_environment(recipient) == {
        "POSTHOG_API_KEY": "job_value",
        "QS_NOTIFICATIONS_WEBHOOK_SECRET": "whsec_YWFhYWFhYWFhYWFhYWFhYQ==",
    }

    # A missing or unreadable managed file declares nothing and is not an error.
    managed.unlink()
    assert project_ci_test_environment(recipient) == {"POSTHOG_API_KEY": "job_value"}


def test_project_declared_runtime_database_url_reads_env_example(
    tmp_path: Path,
) -> None:
    """The declared host runtime role URL is read from .env.example."""
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    assert project_declared_runtime_database_url(recipient) is None

    env_example = recipient / ".env.example"
    env_example.write_text("# QS_RUNTIME_DB_URL=postgresql://ignored@localhost/db\n")
    assert project_declared_runtime_database_url(recipient) is None

    env_example.write_text(
        "QS_RUNTIME_DB_URL=postgresql://first@localhost/db\n"
        "QS_RUNTIME_DB_URL='postgresql://quickscale_runtime:pw@localhost:5432/bap_web'\n"
    )
    assert (
        project_declared_runtime_database_url(recipient)
        == "postgresql://quickscale_runtime:pw@localhost:5432/bap_web"
    )

    env_example.write_text("QS_RUNTIME_DB_URL=\n")
    assert project_declared_runtime_database_url(recipient) is None


def test_verification_environment_inherits_the_projects_declarations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verification commands run with the project's declared CI and runtime role."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    workflow_dir = recipient / ".github" / "workflows"
    workflow_dir.mkdir(parents=True)
    (workflow_dir / "ci.yml").write_text(
        "jobs:\n"
        "  test:\n"
        "    env:\n"
        "      QS_NOTIFICATIONS_WEBHOOK_SECRET: whsec_test_ci\n"
        "      POSTHOG_API_KEY: ph_test_ci\n"
    )
    runtime_url = "postgresql://quickscale_runtime:pw@localhost:5432/beta_site"
    (recipient / ".env.example").write_text(
        f"# local development\nQS_RUNTIME_DB_URL={runtime_url}\n"
    )
    env_calls: list[tuple[tuple[str, ...], dict[str, str] | None]] = []
    _install_verification_success_stub(monkeypatch, env_calls)
    monkeypatch.setenv("POSTHOG_API_KEY", "operator-real-key")

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    by_command = {command: env for command, env in env_calls}
    pytest_env = by_command[("poetry", "run", "pytest")]
    assert pytest_env is not None
    assert pytest_env["QS_NOTIFICATIONS_WEBHOOK_SECRET"] == "whsec_test_ci"
    assert pytest_env["QS_RUNTIME_DB_URL"] == runtime_url
    # An operator-provided value always wins over the CI placeholder.
    assert pytest_env["POSTHOG_API_KEY"] == "operator-real-key"
    project_name = next(
        command[3]
        for command, _env in env_calls
        if command[:3] == ("docker", "compose", "--project-name")
    )
    compose_env = by_command[_compose_model_argv(project_name, "up", "-d", "db")]
    assert compose_env is not None
    assert compose_env["QS_NOTIFICATIONS_WEBHOOK_SECRET"] == "whsec_test_ci"
    assert compose_env["QS_RUNTIME_DB_URL"] == runtime_url
    assert compose_env["POSTHOG_API_KEY"] == "operator-real-key"


GENERATED_VIEWS_SOURCE = '''"""Views for beta-site.

Generated by QuickScale - https://github.com/Experto-AI/quickscale
"""

from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import render
from django.views.generic import TemplateView


#: The React SPA shell both the home routes and the managed module React shell
#: routes render.
react_shell_view = TemplateView.as_view(template_name="index.html")


@login_required
def orgs_react_shell_view(request: HttpRequest) -> HttpResponse:
    """Serve the org shell only for signed-in users."""
    return render(request, "index.html", {"csrf_token": get_token(request)})


def custom_404_view(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    """Custom 404 error handler."""
    return render(request, "404.html", {}, status=404)
'''

DONOR_VIEWS_SOURCE = '''"""Views for beta-site."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render


def custom_404_view(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    """Donor 404 handler."""
    return render(request, "404.html", {}, status=404)
'''


def test_append_missing_generated_symbols_keeps_scaffold_contract(
    tmp_path: Path,
) -> None:
    """A donor file keeps its symbols and gains the scaffold's missing ones."""
    destination = tmp_path / "views.py"
    destination.write_text(DONOR_VIEWS_SOURCE)

    appended = append_missing_generated_symbols(destination, GENERATED_VIEWS_SOURCE)

    assert appended == ["react_shell_view", "orgs_react_shell_view"]
    merged = destination.read_text()
    assert "Donor 404 handler." in merged
    assert (
        'react_shell_view = TemplateView.as_view(template_name="index.html")' in merged
    )
    assert "@login_required" in merged
    assert "def orgs_react_shell_view" in merged
    assert "from django.contrib.auth.decorators import login_required" in merged
    assert "from django.middleware.csrf import get_token" in merged
    assert "from django.views.generic import TemplateView" in merged
    # An import the donor already binds is not repeated.
    assert merged.count("from django.shortcuts import render") == 1
    # Re-running the merge is a no-op.
    assert append_missing_generated_symbols(destination, GENERATED_VIEWS_SOURCE) == []


def test_donor_django_file_copy_preserves_current_scaffold_symbols(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A donor views.py that replaces the scaffold keeps the wiring's symbols."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    donor_views = donor / "beta_site" / "views.py"
    donor_views.write_text(DONOR_VIEWS_SOURCE)
    recipient_views = recipient / "beta_site" / "views.py"
    recipient_views.write_text(GENERATED_VIEWS_SOURCE)
    # A donor-only package module referenced by the carried files is adopted;
    # a name the recipient already owns is never overwritten.
    (donor / "beta_site" / "public_listings.py").write_text(
        '"""Donor public listings helper."""\n\n\ndef enabled() -> bool:\n    return False\n'
    )
    (donor / "beta_site" / "shared_helper.py").write_text('"""Donor helper."""\n')
    (recipient / "beta_site" / "shared_helper.py").write_text(
        '"""Recipient helper."""\n'
    )
    _install_verification_success_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    merged = recipient_views.read_text()
    assert "Donor 404 handler." in merged
    assert "def orgs_react_shell_view" in merged
    assert (recipient / "beta_site" / "public_listings.py").is_file()
    assert (recipient / "beta_site" / "shared_helper.py").read_text() == (
        '"""Recipient helper."""\n'
    )
    detail = _find_step_detail(report, "copy-selected-django-files")
    assert "Copied donor-only package modules: public_listings.py" in detail
    assert "Preserved current-scaffold symbols" in detail
    assert "views.py (react_shell_view, orgs_react_shell_view)" in detail
    # The facade rewrite contract owns settings/production.py; urls.py stays the donor's.
    assert (
        "preserved by the website-migration carry"
        not in (recipient / "beta_site" / "settings" / "production.py").read_text()
    )
    assert (
        "preserved by the website-migration carry"
        not in (recipient / "beta_site" / "urls.py").read_text()
    )


def test_recipient_services_database_unhealthy_fails_fast(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unhealthy database blocks immediately instead of polling to the deadline."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if (
            command_tuple[:2] == ("docker", "inspect")
            and command_tuple[3] == "{{.State.Health.Status}}"
        ):
            return subprocess.CompletedProcess(
                command_tuple, 0, stdout="unhealthy", stderr=""
            )
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        return subprocess.CompletedProcess(command_tuple, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert report.phase == "fresh-first-partial"
    assert any(
        "reported an unhealthy state" in blocker for blocker in report.blockers
    ), report.blockers
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    assert (
        "docker",
        "compose",
        "--project-name",
        project_name,
        "-f",
        "-",
        "down",
    ) in calls


def test_recipient_services_start_failure_blocks_and_cleans_up(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed stack start should block before docker-backed verification."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if "up" in command_tuple and "db" in command_tuple:
            return subprocess.CompletedProcess(
                command_tuple, 1, stdout="", stderr="compose start failed"
            )
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        return subprocess.CompletedProcess(command_tuple, 0, stdout="true", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert report.phase == "fresh-first-partial"
    assert any(
        "docker compose up -d db" in blocker and "compose start failed" in blocker
        for blocker in report.blockers
    ), report.blockers
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    assert (
        "docker",
        "compose",
        "--project-name",
        project_name,
        "-f",
        "-",
        "down",
    ) in calls
    assert not any(
        result.command == "poetry run python manage.py migrate"
        for result in report.verification_results
    )
    stop_steps = {step.step: step.detail for step in report.completed_steps}
    assert (
        "Stopped the run-owned recipient Compose project"
        in stop_steps["stop-recipient-services"]
    )
    assert not _database_override_path(recipient, project_name).exists()


def test_recipient_services_stop_runs_when_a_verification_command_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed docker-backed command should still stop the started stack."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if command_tuple == ("poetry", "run", "python", "manage.py", "migrate"):
            return subprocess.CompletedProcess(
                command_tuple, 1, stdout="", stderr="migration failed"
            )
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        return subprocess.CompletedProcess(command_tuple, 0, stdout="true", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert any(
        "poetry run python manage.py migrate" in blocker for blocker in report.blockers
    )
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    assert (
        "docker",
        "compose",
        "--project-name",
        project_name,
        "-f",
        "-",
        "down",
    ) in calls
    completed_steps = {step.step for step in report.completed_steps}
    assert {
        "start-recipient-services",
        "stop-recipient-services",
    } <= completed_steps
    assert not any(
        result.command == "poetry run pytest" for result in report.verification_results
    )


def test_recipient_services_cleanup_failure_is_recorded_not_raised(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failing stop is reported without masking the verification blocker."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    stack_started = False

    def fake_run(command, **kwargs):
        nonlocal stack_started
        command_tuple = tuple(command)
        if stack_started and command_tuple[-1:] == ("down",):
            return subprocess.CompletedProcess(
                command_tuple, 1, stdout="", stderr="down failed"
            )
        if command_tuple[:1] == ("docker",):
            if "up" in command_tuple and "db" in command_tuple:
                stack_started = True
            return _docker_verification_result(command_tuple)
        if command_tuple == ("poetry", "run", "python", "manage.py", "migrate"):
            return subprocess.CompletedProcess(
                command_tuple, 1, stdout="", stderr="migration failed"
            )
        return subprocess.CompletedProcess(command_tuple, 0, stdout="true", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert any(
        "poetry run python manage.py migrate" in blocker for blocker in report.blockers
    ), report.blockers
    stop_steps = {
        step.step: step.detail
        for step in (*report.completed_steps, *report.skipped_steps)
        if step.step == "stop-recipient-services"
    }
    assert "stop-recipient-services" in stop_steps
    assert "down failed" in stop_steps["stop-recipient-services"]
    actions = {action.action for action in report.pending_manual_actions}
    assert {
        "clear-blockers-and-rerun",
        "complete-recipient-services-cleanup",
    } <= actions


def test_recipient_database_url_uses_the_run_reserved_loopback_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The migration environment connects through the run's reserved publication."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    env_calls: list[tuple[tuple[str, ...], dict[str, str] | None]] = []
    model_inputs: list[tuple[tuple[str, ...], str | None]] = []
    calls = _install_verification_success_stub(
        monkeypatch, env_calls, model_inputs=model_inputs
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    project_name = _compose_project_name_from_calls(calls)
    up_input = next(
        model_input
        for command, model_input in model_inputs
        if command == _compose_model_argv(project_name, "up", "-d", "db")
    )
    assert up_input is not None
    frozen = json.loads(up_input)
    assert len(frozen["services"]["db"]["ports"]) == 1
    published_port = frozen["services"]["db"]["ports"][0]["published"]
    assert frozen["services"]["db"]["ports"][0]["host_ip"] == "127.0.0.1"
    migrate_env = next(
        env
        for command, env in env_calls
        if command == ("poetry", "run", "python", "manage.py", "migrate")
    )
    assert migrate_env is not None
    assert migrate_env["DATABASE_URL"] == (
        f"postgresql://postgres:postgres@127.0.0.1:{published_port}/beta_site"
    )


def test_verification_removes_an_image_declared_anonymous_database_volume(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A volume the image declares and the model does not name is removed by the run."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    anonymous_volume = "qs-anonymous-database-volume"
    calls = _install_anonymous_volume_stub(
        monkeypatch, anonymous_volume=anonymous_volume
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    assert ("docker", "volume", "rm", anonymous_volume) in calls
    teardown = report.recipient_services_teardown
    assert teardown is not None
    assert "removed 1 image-declared database volume(s)" in teardown.detail
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    assert not _database_override_path(recipient, project_name).exists()


def test_verification_reports_an_unremovable_image_declared_anonymous_volume(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed anonymous-volume removal keeps the marker and reports the volume."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    anonymous_volume = "qs-anonymous-database-volume"
    calls = _install_anonymous_volume_stub(
        monkeypatch, anonymous_volume=anonymous_volume, removal_returncode=1
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    stop_detail = next(
        step.detail
        for step in (*report.completed_steps, *report.skipped_steps)
        if step.step == "stop-recipient-services"
    )
    assert anonymous_volume in stop_detail
    assert "could not be removed" in stop_detail
    cleanup = next(
        action
        for action in report.pending_manual_actions
        if action.action == "complete-recipient-services-cleanup"
    )
    assert stop_detail in cleanup.detail
    assert "image-declared" in cleanup.rule
    assert "report names as image-declared" in cleanup.rule
    assert "stop instead of guessing" in cleanup.rule
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    marker_path = _database_override_path(recipient, project_name)
    assert marker_path.is_file()
    marker_path.unlink()


def test_verification_reports_anonymous_volume_when_down_times_out(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A teardown timeout still reports the volumes captured before it began."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    anonymous_volume = "qs-anonymous-database-volume"
    calls = _install_anonymous_volume_stub(
        monkeypatch, anonymous_volume=anonymous_volume, down_timeout=True
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    teardown = report.recipient_services_teardown
    assert teardown is not None
    assert anonymous_volume in teardown.volumes_retained
    assert anonymous_volume in teardown.detail
    assert not any(
        command[:3] == ("docker", "volume", "rm") and command[-1] == anonymous_volume
        for command in calls
    )
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    marker_path = _database_override_path(recipient, project_name)
    assert marker_path.is_file()
    marker_path.unlink()


def test_verification_removes_anonymous_volume_after_a_failed_start(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A partially started container's image volume is captured and removed."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    anonymous_volume = "qs-anonymous-database-volume"
    calls = _install_anonymous_volume_stub(
        monkeypatch, anonymous_volume=anonymous_volume, up_returncode=1
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert any("up -d db" in blocker for blocker in report.blockers)
    assert ("docker", "volume", "rm", anonymous_volume) in calls
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    assert not _database_override_path(recipient, project_name).exists()


def test_verification_preserves_container_when_mount_type_is_malformed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unhashable mount Type is unproven evidence, not a lost census."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, cwd=None, input=None, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if command_tuple[:2] == ("docker", "inspect") and "Mounts" in command_tuple[3]:
            return subprocess.CompletedProcess(
                command_tuple,
                0,
                stdout=json.dumps([{"Type": {}, "Name": "anonymous"}]),
                stderr="",
            )
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        joined = " ".join(command_tuple)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout=f"stdout:{joined}", stderr=f"stderr:{joined}"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    assert _compose_model_argv(project_name, "down") not in calls
    teardown = report.recipient_services_teardown
    assert teardown is not None
    assert teardown.preserved_container is True
    assert teardown.marker_path is not None
    cleanup = next(
        action
        for action in report.pending_manual_actions
        if action.action == "complete-recipient-services-cleanup"
    )
    assert "record every volume" in cleanup.rule
    marker_path = _database_override_path(recipient, project_name)
    assert marker_path.is_file()
    marker_path.unlink()


def test_anonymous_database_volumes_exclude_model_named_volumes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The model's named volume is not mistaken for an image-declared volume."""
    project_name = "qs-website-verify-" + "f" * 32
    identity = VerificationComposeIdentity(
        project_name=project_name,
        project_dir=tmp_path,
        environment={},
        services={
            "db": VerificationComposeService(
                name="db", container_name=f"{project_name}_db"
            )
        },
        volumes={
            "postgres_data": VerificationComposeVolume(
                "postgres_data", f"{project_name}_postgres_data"
            )
        },
        config_json="{}",
    )
    run = RecipientServicesRun(
        project_name=project_name,
        environment={},
        identity=identity,
    )

    def fake_inspect(_run, _container, _inspect_format):
        return [
            {"Type": "volume", "Name": f"{project_name}_postgres_data"},
            {"Type": "volume", "Name": "anonymous-database-volume"},
            {
                "Type": "bind",
                "Source": str(tmp_path / "db" / "init.sql"),
                "Destination": "/docker-entrypoint-initdb.d/init.sql",
            },
        ]

    monkeypatch.setattr(
        "quickscale_devtools.website_migration.services._inspect_container",
        fake_inspect,
    )
    assert _anonymous_database_volumes(run) == (["anonymous-database-volume"], None)


@pytest.mark.parametrize(
    "mounts",
    [
        [{"Type": "volume"}],
        [{"Type": "volume", "Name": ""}],
        [{"Type": "volume", "Name": "anonymous"}, "not-a-mount"],
        [{"Name": "anonymous"}],
        [{"Type": 3, "Name": "anonymous"}],
        [{"Type": "npipe", "Name": "anonymous"}],
        [{"Type": {}, "Name": "anonymous"}],
        [{"Type": [], "Name": "anonymous"}],
    ],
)
def test_anonymous_database_volumes_refuse_malformed_mount_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mounts: list[object]
) -> None:
    """A malformed mount entry is unproven evidence, not a skipped volume."""
    project_name = "qs-website-verify-" + "a" * 32
    identity = VerificationComposeIdentity(
        project_name=project_name,
        project_dir=tmp_path,
        environment={},
        services={
            "db": VerificationComposeService(
                name="db", container_name=f"{project_name}_db"
            )
        },
        volumes={},
        config_json="{}",
    )
    run = RecipientServicesRun(
        project_name=project_name,
        environment={},
        identity=identity,
    )

    def fake_inspect(_run, _container, _inspect_format):
        return mounts

    monkeypatch.setattr(
        "quickscale_devtools.website_migration.services._inspect_container",
        fake_inspect,
    )
    names, error = _anonymous_database_volumes(run)
    assert names == []
    assert error is not None


def test_verification_cleanup_preserves_blocker_when_mount_inspection_times_out(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A mount-inspection timeout is unproven cleanup, not a replacement blocker."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, cwd=None, input=None, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if command_tuple[:2] == ("docker", "inspect") and "Mounts" in command_tuple[3]:
            raise subprocess.TimeoutExpired(command_tuple, 30)
        if command_tuple == ("poetry", "run", "python", "manage.py", "migrate"):
            return subprocess.CompletedProcess(
                command_tuple, 1, stdout="", stderr="migration failed"
            )
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        joined = " ".join(command_tuple)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout=f"stdout:{joined}", stderr=f"stderr:{joined}"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert any(
        "poetry run python manage.py migrate" in blocker for blocker in report.blockers
    ), report.blockers
    assert not any("timed out" in blocker for blocker in report.blockers)
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    assert _compose_model_argv(project_name, "down") not in calls
    stop_detail = next(
        step.detail
        for step in (*report.completed_steps, *report.skipped_steps)
        if step.step == "stop-recipient-services"
    )
    assert "could not inspect" in stop_detail
    assert "left the run-owned project and its database container" in stop_detail
    cleanup = next(
        action
        for action in report.pending_manual_actions
        if action.action == "complete-recipient-services-cleanup"
    )
    assert "record every volume" in cleanup.rule
    assert "model volume names" in cleanup.detail
    marker_path = _database_override_path(recipient, project_name)
    assert marker_path.is_file()
    marker_path.unlink()


def test_verification_retains_marker_when_label_inspection_times_out(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A container that may exist after a label-inspection failure keeps the marker."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, cwd=None, input=None, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if (
            command_tuple[:2] == ("docker", "inspect")
            and "Config.Labels" in command_tuple[3]
        ):
            raise subprocess.TimeoutExpired(command_tuple, 30)
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        joined = " ".join(command_tuple)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout=f"stdout:{joined}", stderr=f"stderr:{joined}"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert any(
        "Unable to inspect" in blocker or "timed out" in blocker.lower()
        for blocker in report.blockers
    ), report.blockers
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    assert _compose_model_argv(project_name, "down") not in calls
    stop_detail = next(
        step.detail
        for step in (*report.completed_steps, *report.skipped_steps)
        if step.step == "stop-recipient-services"
    )
    assert "left the run-owned project and its database container" in stop_detail
    cleanup = next(
        action
        for action in report.pending_manual_actions
        if action.action == "complete-recipient-services-cleanup"
    )
    assert "left the database container in place" in cleanup.rule
    assert "model volume names listed in the report" in cleanup.rule
    assert "only after it is gone" in cleanup.rule
    assert f"{project_name}_db" in cleanup.detail
    assert f"{project_name}_postgres_data" in cleanup.detail
    marker_path = _database_override_path(recipient, project_name)
    assert marker_path.is_file()
    marker_path.unlink()


def test_verification_compose_project_name_is_tool_owned_and_unique() -> None:
    """Every verification run gets its own Compose-safe, tool-owned project name."""
    first = verification_compose_project_name()
    second = verification_compose_project_name()
    assert first != second
    assert re.fullmatch(r"qs-website-verify-[0-9a-f]{32}", first)
    assert re.fullmatch(r"qs-website-verify-[0-9a-f]{32}", second)


def test_verification_compose_identity_uses_compose_config_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The resolver keeps Compose's own container and volume identities."""
    project_name = "qs-website-verify-" + "a" * 32
    calls: list[tuple[tuple[str, ...], dict[str, str] | None]] = []

    def fake_run(command, cwd=None, env=None, **kwargs):
        command_tuple = tuple(command)
        calls.append((command_tuple, env))
        return subprocess.CompletedProcess(
            command_tuple,
            0,
            stdout=json.dumps(
                {
                    "name": project_name,
                    "services": {
                        "db": {"container_name": "custom-db", "volumes": []},
                        "backend": {},
                    },
                    "volumes": {
                        "postgres_data": {"name": f"{project_name}_custom_pg"},
                        "media_volume": {},
                    },
                }
            ),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    identity = resolve_verification_compose_identity(
        tmp_path,
        project_name=project_name,
        compose_arguments=("-f", str(tmp_path / "docker-compose.yml")),
        environment={"COMPOSE_PROJECT_NAME": "inherited"},
    )

    assert identity.project_name == project_name
    assert identity.container_name("db") == "custom-db"
    assert identity.container_name("backend") is None
    assert identity.environment == {"COMPOSE_PROJECT_NAME": "inherited"}
    assert identity.volumes["postgres_data"].physical_name == (
        f"{project_name}_custom_pg"
    )
    assert identity.volumes["media_volume"].external is False
    assert (
        identity.volumes["media_volume"].physical_name == f"{project_name}_media_volume"
    )
    command, environment = calls[0]
    assert command[:4] == ("docker", "compose", "--project-name", project_name)
    assert command[-3:] == ("config", "--format", "json")
    assert environment == {"COMPOSE_PROJECT_NAME": "inherited"}


@pytest.mark.parametrize(
    ("payload", "expected_fragment"),
    [
        ("not-json", "did not return JSON"),
        (
            json.dumps(
                {
                    "name": "qs-website-verify-" + "b" * 32,
                    "services": {"db": {}},
                }
            ),
            "not the run-owned name",
        ),
        (
            json.dumps(
                {
                    "name": "qs-website-verify-" + "d" * 32,
                    "services": [],
                }
            ),
            "no services mapping",
        ),
    ],
)
def test_verification_compose_identity_refuses_unusable_models(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    payload: str,
    expected_fragment: str,
) -> None:
    """A mismatched or malformed Compose model is refused, never guessed."""

    def fake_run(command, cwd=None, env=None, **kwargs):
        return subprocess.CompletedProcess(tuple(command), 0, stdout=payload, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ValueError, match=expected_fragment):
        resolve_verification_compose_identity(
            tmp_path,
            project_name="qs-website-verify-" + "d" * 32,
            compose_arguments=("-f", str(tmp_path / "docker-compose.yml")),
            environment={},
        )


def test_verification_compose_model_freezes_optional_profile_dependencies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An omitted optional dependency and profile markers are removed for replay."""
    project_name = "qs-website-verify-" + "e" * 32
    payload = {
        "name": project_name,
        "services": {
            "db": {
                "container_name": f"{project_name}_db",
                "profiles": ["verification"],
                "depends_on": {
                    "setup": {"condition": "service_started", "required": False}
                },
                "volumes": [],
            }
        },
        "volumes": {},
    }

    def fake_run(command, cwd=None, env=None, **kwargs):
        return subprocess.CompletedProcess(
            tuple(command), 0, stdout=json.dumps(payload), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    identity = resolve_verification_compose_identity(
        tmp_path,
        project_name=project_name,
        compose_arguments=("-f", str(tmp_path / "docker-compose.yml")),
        environment={},
    )
    frozen = json.loads(identity.config_json)
    assert "profiles" not in frozen["services"]["db"]
    assert frozen["services"]["db"]["depends_on"] == {}
    assert "setup" not in identity.config_json


def test_verification_compose_model_refuses_a_required_omitted_dependency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A required dependency on an omitted service would not replay; refuse it."""
    project_name = "qs-website-verify-" + "f" * 32
    payload = {
        "name": project_name,
        "services": {
            "db": {
                "container_name": f"{project_name}_db",
                "depends_on": {
                    "setup": {"condition": "service_started", "required": True}
                },
                "volumes": [],
            }
        },
        "volumes": {},
    }

    def fake_run(command, cwd=None, env=None, **kwargs):
        return subprocess.CompletedProcess(
            tuple(command), 0, stdout=json.dumps(payload), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ValueError, match="non-replayable model"):
        resolve_verification_compose_identity(
            tmp_path,
            project_name=project_name,
            compose_arguments=("-f", str(tmp_path / "docker-compose.yml")),
            environment={},
        )


@pytest.mark.parametrize(
    ("volumes", "mounts", "expected_fragment"),
    [
        (
            {"postgres_data": {"external": True}},
            [],
            "refusing shared storage",
        ),
        (
            {"postgres_data": {"name": "site_postgres_data"}},
            [],
            "fixed name",
        ),
        (
            {
                "postgres_data": {
                    "driver_opts": {
                        "type": "none",
                        "o": "bind",
                        "device": "/var/lib/postgresql",
                    }
                }
            },
            [],
            "driver options",
        ),
        (
            {"postgres_data": {}},
            [{"type": "bind", "source": "/var/lib/postgresql", "target": "/var/lib"}],
            "outside the recipient",
        ),
        (
            {"postgres_data": {}},
            [{"type": "volume", "source": "foreign_volume", "target": "/var/lib"}],
            "not a project-scoped volume",
        ),
    ],
)
def test_verification_compose_identity_refuses_shared_storage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    volumes: dict[str, dict[str, object]],
    mounts: list[dict[str, object]],
    expected_fragment: str,
) -> None:
    """Storage this run cannot own is refused before the database starts."""
    project_name = "qs-website-verify-" + "a" * 32
    payload = {
        "name": project_name,
        "services": {
            "db": {
                "container_name": f"{project_name}_db",
                "volumes": mounts,
            }
        },
        "volumes": volumes,
    }

    def fake_run(command, cwd=None, env=None, **kwargs):
        return subprocess.CompletedProcess(
            tuple(command), 0, stdout=json.dumps(payload), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ValueError, match=expected_fragment):
        resolve_verification_compose_identity(
            tmp_path,
            project_name=project_name,
            compose_arguments=("-f", str(tmp_path / "docker-compose.yml")),
            environment={},
        )


@pytest.mark.parametrize("target", ["/var/lib/postgresql", "/var/lib/postgresql/data"])
def test_verification_compose_identity_refuses_persistent_database_bind_mounts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    """A bind outside the init-script directory could persist database files."""
    project_name = "qs-website-verify-" + "a" * 32
    payload = {
        "name": project_name,
        "services": {
            "db": {
                "container_name": f"{project_name}_db",
                "volumes": [
                    {
                        "type": "bind",
                        "source": str(tmp_path / "db-data"),
                        "target": target,
                    }
                ],
            }
        },
        "volumes": {},
    }

    def fake_run(command, cwd=None, env=None, **kwargs):
        return subprocess.CompletedProcess(
            tuple(command), 0, stdout=json.dumps(payload), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ValueError, match="persistent database storage"):
        resolve_verification_compose_identity(
            tmp_path,
            project_name=project_name,
            compose_arguments=("-f", str(tmp_path / "docker-compose.yml")),
            environment={},
        )


def test_verification_compose_identity_accepts_the_generated_init_script_mount(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The generated init-script bind and reserved loopback port resolve together."""
    project_name = "qs-website-verify-" + "b" * 32
    (tmp_path / "db").mkdir()
    init_script = tmp_path / "db" / "init.sql"
    init_script.write_text("-- init\n")
    payload = {
        "name": project_name,
        "services": {
            "db": {
                "container_name": f"{project_name}_db",
                "volumes": [
                    {
                        "type": "volume",
                        "source": "postgres_data",
                        "target": "/var/lib/postgresql",
                    },
                    {
                        "type": "bind",
                        "source": str(init_script),
                        "target": "/docker-entrypoint-initdb.d/init.sql",
                    },
                ],
                "ports": [
                    {
                        "mode": "ingress",
                        "host_ip": "127.0.0.1",
                        "target": 5432,
                        "published": "55000",
                        "protocol": "tcp",
                    }
                ],
            }
        },
        "volumes": {"postgres_data": {}},
    }

    def fake_run(command, cwd=None, env=None, **kwargs):
        return subprocess.CompletedProcess(
            tuple(command), 0, stdout=json.dumps(payload), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    identity = resolve_verification_compose_identity(
        tmp_path,
        project_name=project_name,
        compose_arguments=("-f", str(tmp_path / "docker-compose.yml")),
        environment={},
        database_port="55000",
    )
    assert identity.container_name("db") == f"{project_name}_db"
    assert identity.services["db"].ports[0].published == "55000"


def test_verification_compose_identity_refuses_an_init_script_directory_bind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A directory bind at the init-script path could hold database data."""
    project_name = "qs-website-verify-" + "c" * 32
    init_directory = tmp_path / "db"
    init_directory.mkdir()
    payload = {
        "name": project_name,
        "services": {
            "db": {
                "container_name": f"{project_name}_db",
                "volumes": [
                    {
                        "type": "bind",
                        "source": str(init_directory),
                        "target": "/docker-entrypoint-initdb.d",
                    }
                ],
            }
        },
        "volumes": {},
    }

    def fake_run(command, cwd=None, env=None, **kwargs):
        return subprocess.CompletedProcess(
            tuple(command), 0, stdout=json.dumps(payload), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ValueError, match="init-script directory"):
        resolve_verification_compose_identity(
            tmp_path,
            project_name=project_name,
            compose_arguments=("-f", str(tmp_path / "docker-compose.yml")),
            environment={},
        )


def test_verification_compose_identity_accepts_a_dynamic_non_database_port(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unrelated service may publish a dynamically assigned host port."""
    project_name = "qs-website-verify-" + "d" * 32
    payload = {
        "name": project_name,
        "services": {
            "db": {
                "container_name": f"{project_name}_db",
                "ports": [
                    {
                        "mode": "ingress",
                        "host_ip": "127.0.0.1",
                        "target": 5432,
                        "published": "55000",
                        "protocol": "tcp",
                    }
                ],
            },
            "backend": {
                "container_name": f"{project_name}_backend",
                "ports": [{"mode": "ingress", "target": 8000, "protocol": "tcp"}],
            },
        },
        "volumes": {},
    }

    def fake_run(command, cwd=None, env=None, **kwargs):
        return subprocess.CompletedProcess(
            tuple(command), 0, stdout=json.dumps(payload), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    identity = resolve_verification_compose_identity(
        tmp_path,
        project_name=project_name,
        compose_arguments=("-f", str(tmp_path / "docker-compose.yml")),
        environment={},
        database_port="55000",
    )
    assert identity.services["backend"].ports[0].published is None


@pytest.mark.parametrize(
    "ports",
    [
        [],
        [
            {
                "mode": "ingress",
                "host_ip": "0.0.0.0",
                "target": 5432,
                "published": "55000",
                "protocol": "tcp",
            }
        ],
        [{"mode": "ingress", "target": 5432, "published": "55000", "protocol": "tcp"}],
        [
            {
                "mode": "ingress",
                "host_ip": "127.0.0.1",
                "target": 5432,
                "published": "55001",
                "protocol": "tcp",
            }
        ],
        [
            {
                "mode": "ingress",
                "host_ip": "127.0.0.1",
                "target": 5432,
                "published": "55000",
                "protocol": "udp",
            }
        ],
        [
            {
                "mode": "ingress",
                "host_ip": "127.0.0.1",
                "target": 5432,
                "published": "55000",
                "protocol": "tcp",
            },
            {
                "mode": "ingress",
                "host_ip": "0.0.0.0",
                "target": 5432,
                "published": "55001",
                "protocol": "tcp",
            },
        ],
    ],
)
def test_verification_compose_identity_refuses_an_unreserved_database_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ports: list[dict[str, object]]
) -> None:
    """Only the single reserved loopback publication may reach the host."""
    project_name = "qs-website-verify-" + "c" * 32
    payload = {
        "name": project_name,
        "services": {
            "db": {
                "container_name": f"{project_name}_db",
                "ports": ports,
            }
        },
        "volumes": {},
    }

    def fake_run(command, cwd=None, env=None, **kwargs):
        return subprocess.CompletedProcess(
            tuple(command), 0, stdout=json.dumps(payload), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ValueError, match="reserved loopback binding"):
        resolve_verification_compose_identity(
            tmp_path,
            project_name=project_name,
            compose_arguments=("-f", str(tmp_path / "docker-compose.yml")),
            environment={},
            database_port="55000",
        )


def test_verification_compose_identity_refuses_an_anonymous_database_volume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unnamed volume has no owner this run can name or clean up."""
    project_name = "qs-website-verify-" + "d" * 32
    payload = {
        "name": project_name,
        "services": {
            "db": {
                "container_name": f"{project_name}_db",
                "volumes": [{"type": "volume", "target": "/var/lib/postgresql/data"}],
            }
        },
        "volumes": {},
    }

    def fake_run(command, cwd=None, env=None, **kwargs):
        return subprocess.CompletedProcess(
            tuple(command), 0, stdout=json.dumps(payload), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ValueError, match="anonymous volume"):
        resolve_verification_compose_identity(
            tmp_path,
            project_name=project_name,
            compose_arguments=("-f", str(tmp_path / "docker-compose.yml")),
            environment={},
        )


@pytest.mark.parametrize(
    ("host", "published", "accepted"),
    [
        ("127.0.0.1", "55555", True),
        ("0.0.0.0", "55555", False),
        (None, "55555", False),
        ("127.0.0.1", "55556", False),
    ],
)
def test_recipient_database_url_checks_the_reserved_loopback_binding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    host: str | None,
    published: str,
    accepted: bool,
) -> None:
    """The database URL uses the reserved binding and refuses any other publication."""
    project_name = "qs-website-verify-" + "e" * 32
    identity = VerificationComposeIdentity(
        project_name=project_name,
        project_dir=tmp_path,
        environment={},
        services={
            "db": VerificationComposeService(
                name="db", container_name=f"{project_name}_db"
            )
        },
        volumes={},
        config_json="{}",
    )
    run = RecipientServicesRun(
        project_name=project_name,
        environment={},
        identity=identity,
        database_port="55555",
    )

    def fake_inspect(_run, _container, inspect_format):
        if "Config.Env" in inspect_format:
            return ["POSTGRES_DB=app", "POSTGRES_USER=postgres"]
        assert "NetworkSettings.Ports" in inspect_format
        publication: dict[str, object] = {"HostPort": published}
        if host is not None:
            publication["HostIp"] = host
        return {"5432/tcp": [publication]}

    monkeypatch.setattr(
        "quickscale_devtools.website_migration.services._inspect_container",
        fake_inspect,
    )
    if accepted:
        assert _recipient_database_url(run) == (
            "postgresql://postgres@127.0.0.1:55555/app"
        )
    else:
        with pytest.raises(ValueError, match="reserved loopback binding"):
            _recipient_database_url(run)


def test_verification_volumes_use_the_run_docker_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Volume ownership calls address the same Docker endpoint as Compose."""
    project_name = "qs-website-verify-" + "b" * 32
    environment = {"DOCKER_HOST": "unix:///tmp/isolated-engine.sock"}
    identity = VerificationComposeIdentity(
        project_name=project_name,
        project_dir=tmp_path,
        environment=environment,
        services={},
        volumes={
            "postgres_data": VerificationComposeVolume(
                "postgres_data", f"{project_name}_postgres_data"
            )
        },
        config_json="{}",
    )
    environments: list[dict[str, str] | None] = []

    def fake_run(command, cwd=None, env=None, **kwargs):
        command_tuple = tuple(command)
        environments.append(env)
        if command_tuple[:3] == ("docker", "volume", "ls"):
            return subprocess.CompletedProcess(
                command_tuple,
                0,
                stdout=f"{project_name}_postgres_data\n",
                stderr="",
            )
        if command_tuple[:3] == ("docker", "volume", "inspect"):
            return subprocess.CompletedProcess(
                command_tuple,
                0,
                stdout=json.dumps(
                    {
                        "Name": f"{project_name}_postgres_data",
                        "Labels": {
                            "com.docker.compose.project": project_name,
                            "com.docker.compose.volume": "postgres_data",
                        },
                    }
                ),
                stderr="",
            )
        if command_tuple[:3] == ("docker", "volume", "rm"):
            return subprocess.CompletedProcess(command_tuple, 0, stdout="", stderr="")
        raise AssertionError(command_tuple)

    monkeypatch.setattr(subprocess, "run", fake_run)
    pairs = owned_verification_volumes(identity)
    assert pairs == [("postgres_data", f"{project_name}_postgres_data")]
    removed, failed = remove_owned_verification_volumes(identity, pairs)
    assert removed == [f"{project_name}_postgres_data"]
    assert failed == []
    assert environments and all(env == environment for env in environments)


def test_owned_verification_volumes_requires_exact_labels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only project-and-key-labelled volumes are selected and removed."""
    project_name = "qs-website-verify-" + "e" * 32
    identity = VerificationComposeIdentity(
        project_name=project_name,
        project_dir=tmp_path,
        environment={},
        services={},
        volumes={
            "postgres_data": VerificationComposeVolume(
                "postgres_data", f"{project_name}_postgres_data"
            ),
            "media_volume": VerificationComposeVolume(
                "media_volume", f"{project_name}_media_volume"
            ),
        },
        config_json="{}",
    )
    foreign_volume = "foreign_postgres_data"
    removals: list[str] = []

    def fake_run(command, cwd=None, **kwargs):
        command_tuple = tuple(command)
        if command_tuple[:3] == ("docker", "volume", "ls"):
            return subprocess.CompletedProcess(
                command_tuple,
                0,
                stdout="\n".join(
                    [
                        f"{project_name}_postgres_data",
                        f"{project_name}_media_volume",
                        foreign_volume,
                    ]
                ),
                stderr="",
            )
        if command_tuple[:3] == ("docker", "volume", "inspect"):
            volume_name = command_tuple[-1]
            if volume_name == foreign_volume:
                labels = {
                    "com.docker.compose.project": "another-checkout",
                    "com.docker.compose.volume": "postgres_data",
                }
            else:
                labels = {
                    "com.docker.compose.project": project_name,
                    "com.docker.compose.volume": volume_name.removeprefix(
                        f"{project_name}_"
                    ),
                }
            return subprocess.CompletedProcess(
                command_tuple,
                0,
                stdout=json.dumps({"Name": volume_name, "Labels": labels}),
                stderr="",
            )
        if command_tuple[:3] == ("docker", "volume", "rm"):
            removals.append(command_tuple[-1])
            return subprocess.CompletedProcess(command_tuple, 0, stdout="", stderr="")
        raise AssertionError(command_tuple)

    monkeypatch.setattr(subprocess, "run", fake_run)
    pairs = owned_verification_volumes(identity)
    assert pairs == [
        ("postgres_data", f"{project_name}_postgres_data"),
        ("media_volume", f"{project_name}_media_volume"),
    ]
    removed, failed = remove_owned_verification_volumes(identity, pairs)
    assert removed == [
        f"{project_name}_postgres_data",
        f"{project_name}_media_volume",
    ]
    assert failed == []
    assert foreign_volume not in removals


def test_owned_verification_volumes_refuses_conflicting_labels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A same-project volume with the wrong logical key is an ownership conflict."""
    project_name = "qs-website-verify-" + "c" * 32
    identity = VerificationComposeIdentity(
        project_name=project_name,
        project_dir=tmp_path,
        environment={},
        services={},
        volumes={
            "postgres_data": VerificationComposeVolume(
                "postgres_data", f"{project_name}_postgres_data"
            )
        },
        config_json="{}",
    )

    def fake_run(command, cwd=None, env=None, **kwargs):
        command_tuple = tuple(command)
        if command_tuple[:3] == ("docker", "volume", "ls"):
            return subprocess.CompletedProcess(
                command_tuple, 0, stdout=f"{project_name}_postgres_data\n", stderr=""
            )
        if command_tuple[:3] == ("docker", "volume", "inspect"):
            return subprocess.CompletedProcess(
                command_tuple,
                0,
                stdout=json.dumps(
                    {
                        "Name": f"{project_name}_postgres_data",
                        "Labels": {
                            "com.docker.compose.project": project_name,
                            "com.docker.compose.volume": "unexpected_volume",
                        },
                    }
                ),
                stderr="",
            )
        raise AssertionError(command_tuple)

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert owned_verification_volumes(identity) is None


def test_owned_verification_volumes_refuses_unreadable_ownership(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unreadable volume label refuses the whole removal set."""
    project_name = "qs-website-verify-" + "f" * 32
    identity = VerificationComposeIdentity(
        project_name=project_name,
        project_dir=tmp_path,
        environment={},
        services={},
        volumes={
            "postgres_data": VerificationComposeVolume(
                "postgres_data", f"{project_name}_postgres_data"
            )
        },
        config_json="{}",
    )

    def fake_run(command, cwd=None, **kwargs):
        command_tuple = tuple(command)
        if command_tuple[:3] == ("docker", "volume", "ls"):
            return subprocess.CompletedProcess(
                command_tuple,
                0,
                stdout=f"{project_name}_postgres_data\n",
                stderr="",
            )
        if command_tuple[:3] == ("docker", "volume", "inspect"):
            return subprocess.CompletedProcess(
                command_tuple, 1, stdout="", stderr="no such volume"
            )
        raise AssertionError(command_tuple)

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert owned_verification_volumes(identity) is None


def test_two_same_basename_checkouts_get_distinct_verification_projects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An inherited Compose project cannot make two same-basename runs share a stack."""
    donor = _write_project(
        tmp_path / "donor",
        slug="bap-web",
        package="bap_web",
        marker="donor",
    )
    left = _write_project(
        tmp_path / "left" / "site",
        slug="bap-web",
        package="bap_web",
        marker="left",
    )
    right = _write_project(
        tmp_path / "right" / "site",
        slug="bap-web",
        package="bap_web",
        marker="right",
    )
    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "shared-checkout")
    project_names: list[str] = []

    for recipient in (left, right):
        env_calls: list[tuple[tuple[str, ...], dict[str, str] | None]] = []
        model_inputs: list[tuple[tuple[str, ...], str | None]] = []
        calls = _install_verification_success_stub(
            monkeypatch,
            env_calls,
            model_inputs=model_inputs,
            foreign_volume="site_postgres_data",
        )
        report = run_website_migration(
            WebsiteMigrationInput(
                mode="fresh-first",
                donor=donor,
                recipient=recipient,
                dry_run=False,
            )
        )
        assert report.status == "ready", report.blockers
        project_name = _compose_project_name_from_calls(calls)
        assert re.fullmatch(r"qs-website-verify-[0-9a-f]{32}", project_name)
        project_names.append(project_name)

        config_environment = next(
            env
            for command, env in env_calls
            if command[:3] == ("docker", "compose", "--project-name")
            and "config" in command
        )
        assert config_environment is not None
        assert config_environment["COMPOSE_PROJECT_NAME"] == project_name
        assert config_environment["QS_RESOURCE_PREFIX"] == project_name

        up_command = _compose_model_argv(project_name, "up", "-d", "db")
        up_environment = next(
            env for command, env in env_calls if command == up_command
        )
        assert up_environment is not None
        assert up_environment["QS_RESOURCE_PREFIX"] == project_name
        assert "COMPOSE_PROJECT_NAME" not in up_environment
        down_command = _compose_model_argv(project_name, "down")
        down_input = next(
            model_input
            for command, model_input in model_inputs
            if command == down_command
        )
        assert down_input is not None
        assert f'"name": "{project_name}"' in down_input
        assert f"{project_name}_postgres_data" in down_input
        up_input = next(
            model_input
            for command, model_input in model_inputs
            if command == up_command
        )
        assert up_input is not None
        assert not any("--volumes" in command for command, _environment in env_calls)
        assert (
            "docker",
            "volume",
            "rm",
            "site_postgres_data",
        ) not in [command for command, _cwd in calls]

    assert project_names[0] != project_names[1]


def test_verification_compose_identity_validates_dependency_service_mounts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Services Compose can start with db are subject to the same storage checks."""
    project_name = "qs-website-verify-" + "a" * 32
    payload = {
        "name": project_name,
        "services": {
            "db": {
                "container_name": f"{project_name}_db",
                "volumes": [],
                "depends_on": {
                    "setup": {"condition": "service_started", "required": True}
                },
            },
            "setup": {
                "volumes": [
                    {
                        "type": "bind",
                        "source": "/var/lib/postgresql",
                        "target": "/var/lib",
                    }
                ]
            },
        },
        "volumes": {},
    }

    def fake_run(command, cwd=None, env=None, **kwargs):
        return subprocess.CompletedProcess(
            tuple(command), 0, stdout=json.dumps(payload), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ValueError, match="outside the recipient"):
        resolve_verification_compose_identity(
            tmp_path,
            project_name=project_name,
            compose_arguments=("-f", str(tmp_path / "docker-compose.yml")),
            environment={},
        )


def test_verification_compose_identity_accepts_a_project_local_dependency_mount(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A dependency service may bind a path inside the recipient."""
    project_name = "qs-website-verify-" + "b" * 32
    local_script = tmp_path / "db" / "init.sql"
    payload = {
        "name": project_name,
        "services": {
            "db": {
                "container_name": f"{project_name}_db",
                "volumes": [],
                "depends_on": {
                    "setup": {"condition": "service_started", "required": True}
                },
            },
            "setup": {
                "volumes": [
                    {
                        "type": "bind",
                        "source": str(local_script),
                        "target": "/docker-entrypoint-initdb.d/init.sql",
                    }
                ]
            },
        },
        "volumes": {},
    }

    def fake_run(command, cwd=None, env=None, **kwargs):
        return subprocess.CompletedProcess(
            tuple(command), 0, stdout=json.dumps(payload), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    identity = resolve_verification_compose_identity(
        tmp_path,
        project_name=project_name,
        compose_arguments=("-f", str(tmp_path / "docker-compose.yml")),
        environment={},
    )
    assert identity.container_name("db") == f"{project_name}_db"


@pytest.mark.parametrize("inherited_service", ["db", "setup"])
def test_verification_compose_identity_refuses_inherited_mounts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, inherited_service: str
) -> None:
    """A volumes_from reference can inherit another checkout's storage."""
    project_name = "qs-website-verify-" + "a" * 32
    services: dict[str, dict[str, object]] = {
        "db": {"container_name": f"{project_name}_db", "volumes": []},
    }
    if inherited_service == "db":
        services["db"]["volumes_from"] = ["other-checkout-db"]
    else:
        services["db"]["depends_on"] = {
            "setup": {"condition": "service_started", "required": True}
        }
        services["setup"] = {"volumes": [], "volumes_from": ["other-checkout-db"]}
    payload = {"name": project_name, "services": services, "volumes": {}}

    def fake_run(command, cwd=None, env=None, **kwargs):
        return subprocess.CompletedProcess(
            tuple(command), 0, stdout=json.dumps(payload), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ValueError, match="volumes_from"):
        resolve_verification_compose_identity(
            tmp_path,
            project_name=project_name,
            compose_arguments=("-f", str(tmp_path / "docker-compose.yml")),
            environment={},
        )


def test_verification_start_launch_failure_reports_nothing_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Compose launch failure before the child starts needs no teardown."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if command_tuple[:3] == ("docker", "compose", "--project-name"):
            if "up" in command_tuple and "db" in command_tuple:
                raise FileNotFoundError("docker executable missing")
            if command_tuple[-1:] == ("down",):
                raise AssertionError("down must not run when nothing started")
            return _docker_verification_result(command_tuple)
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        joined = " ".join(command_tuple)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout=f"stdout:{joined}", stderr=f"stderr:{joined}"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert any(
        "Docker Compose is required" in blocker for blocker in report.blockers
    ), report.blockers
    stop_steps = {step.step: step.detail for step in report.completed_steps}
    assert (
        "No run-owned Compose resources were started"
        in stop_steps["stop-recipient-services"]
    )
    actions = {action.action for action in report.pending_manual_actions}
    assert "complete-recipient-services-cleanup" not in actions
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    assert not _database_override_path(recipient, project_name).exists()
    assert not any(command[-1:] == ("down",) for command in calls)


@pytest.mark.parametrize("failure", ["list", "inspect", "remove"])
def test_verification_cleanup_volume_launch_error_preserves_the_blocker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    """A volume subprocess launch error is incomplete cleanup, not a new blocker."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if command_tuple == ("poetry", "run", "python", "manage.py", "migrate"):
            return subprocess.CompletedProcess(
                command_tuple, 7, stdout="", stderr="migration failed"
            )
        if command_tuple[:3] == ("docker", "volume", "ls"):
            if failure == "list":
                raise PermissionError("docker socket denied")
            return _docker_verification_result(command_tuple)
        if command_tuple[:3] == ("docker", "volume", "inspect"):
            if failure == "inspect":
                raise PermissionError("docker socket denied")
            return _docker_verification_result(command_tuple)
        if command_tuple[:3] == ("docker", "volume", "rm"):
            if failure == "remove":
                raise PermissionError("docker socket denied")
            return _docker_verification_result(command_tuple)
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        joined = " ".join(command_tuple)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout=f"stdout:{joined}", stderr=f"stderr:{joined}"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert any(
        "poetry run python manage.py migrate" in blocker for blocker in report.blockers
    ), report.blockers
    assert not any("permission" in blocker.lower() for blocker in report.blockers)
    stop_steps = {
        step.step: step.detail
        for step in (*report.completed_steps, *report.skipped_steps)
        if step.step == "stop-recipient-services"
    }
    assert "left" in stop_steps["stop-recipient-services"]
    actions = {action.action for action in report.pending_manual_actions}
    assert "complete-recipient-services-cleanup" in actions
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    override_path = _database_override_path(recipient, project_name)
    assert override_path.is_file()
    override_path.unlink()


def test_verification_start_post_launch_error_keeps_conservative_teardown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An ambiguous post-launch error still tears down and reports it."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if command_tuple[:3] == ("docker", "compose", "--project-name"):
            if "up" in command_tuple and "db" in command_tuple:
                raise OSError("communication failed after launch")
            return _docker_verification_result(command_tuple)
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        joined = " ".join(command_tuple)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout=f"stdout:{joined}", stderr=f"stderr:{joined}"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert any(
        "Docker Compose failed while starting" in blocker for blocker in report.blockers
    ), report.blockers
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    assert (
        "docker",
        "compose",
        "--project-name",
        project_name,
        "-f",
        "-",
        "down",
    ) in calls
    stop_steps = {
        step.step: step.detail
        for step in (*report.completed_steps, *report.skipped_steps)
        if step.step == "stop-recipient-services"
    }
    assert (
        "Stopped the run-owned recipient Compose project"
        in stop_steps["stop-recipient-services"]
    )
    assert not _database_override_path(recipient, project_name).exists()


def test_verification_marker_unlink_failure_reports_marker_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A launch refusal with a failed marker unlink asks only for marker removal."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if command_tuple[:3] == ("docker", "compose", "--project-name"):
            if "up" in command_tuple and "db" in command_tuple:
                raise FileNotFoundError("docker executable missing")
            if command_tuple[-1:] == ("down",):
                raise AssertionError("down must not run when nothing started")
            return _docker_verification_result(command_tuple)
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        joined = " ".join(command_tuple)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout=f"stdout:{joined}", stderr=f"stderr:{joined}"
        )

    original_unlink = Path.unlink

    def fail_marker_unlink(path: Path, *args: object, **kwargs: object) -> None:
        if path.name.endswith(".verification.yml"):
            raise PermissionError("marker denied")
        original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_marker_unlink)
    monkeypatch.setattr(subprocess, "run", fake_run)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert any(
        "Docker Compose is required" in blocker for blocker in report.blockers
    ), report.blockers
    actions = {action.action: action for action in report.pending_manual_actions}
    assert "remove-recipient-services-marker" in actions
    assert "complete-recipient-services-cleanup" not in actions
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    marker_path = _database_override_path(recipient, project_name)
    assert marker_path.is_file()
    marker_action = actions["remove-recipient-services-marker"]
    assert str(marker_path) in marker_action.detail
    assert "no Docker resource was started" in marker_action.detail
    assert not any(command[-1:] == ("down",) for command in calls)


def test_verification_marker_unlink_failure_after_successful_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A marker-only failure after a successful teardown reports that outcome."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls = _install_verification_success_stub(monkeypatch)
    original_unlink = Path.unlink

    def fail_marker_unlink(path: Path, *args: object, **kwargs: object) -> None:
        if path.name.endswith(".verification.yml"):
            raise PermissionError("marker denied")
        original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_marker_unlink)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    actions = {action.action: action for action in report.pending_manual_actions}
    marker_action = actions["remove-recipient-services-marker"]
    assert "Docker cleanup completed" in marker_action.detail
    project_name = _compose_project_name_from_calls(calls)
    assert _database_override_path(recipient, project_name).is_file()


def test_verification_resolution_failure_reports_nothing_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pre-start Compose refusal removes the marker and claims no cleanup work."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if command_tuple[:1] == ("docker",) and "config" in command_tuple:
            return subprocess.CompletedProcess(
                command_tuple, 1, stdout="", stderr="config failed"
            )
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        joined = " ".join(command_tuple)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout=f"stdout:{joined}", stderr=f"stderr:{joined}"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert any(
        "Could not resolve the verification Compose project" in blocker
        for blocker in report.blockers
    ), report.blockers
    stop_steps = {step.step: step.detail for step in report.completed_steps}
    assert (
        "No run-owned Compose resources were started"
        in stop_steps["stop-recipient-services"]
    )
    actions = {action.action for action in report.pending_manual_actions}
    assert "complete-recipient-services-cleanup" not in actions
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    assert not _database_override_path(recipient, project_name).exists()


def test_verification_override_marker_name_is_bounded(tmp_path: Path) -> None:
    """A long recipient basename cannot push the recovery marker past NAME_MAX."""
    recipient = tmp_path / ("r" * 200)
    recipient.mkdir()
    project_name = "qs-website-verify-" + "a" * 32
    override_path = _database_override_path(recipient, project_name)
    assert len(override_path.name.encode()) <= 255
    written_path, _port = _write_database_override(recipient, project_name)
    assert written_path == override_path
    assert written_path.is_file()
    assert project_name in written_path.name
    written_path.unlink()


def test_database_override_replaces_project_ports_with_the_reserved_loopback_binding(
    tmp_path: Path,
) -> None:
    """The override replaces project publications with one reserved loopback port."""
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    project_name = "qs-website-verify-" + "b" * 32
    override_path, port = _write_database_override(recipient, project_name)
    text = override_path.read_text()
    assert "ports: !override" in text
    assert f'"127.0.0.1:{port}:5432"' in text
    override_path.unlink()


def test_verification_cleanup_refuses_ambiguous_volume_ownership(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unreadable volume list leaves the stack's volumes in place."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        command_tuple = tuple(command)
        calls.append(command_tuple)
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(
                command_tuple,
                volume_list_returncode=1
                if command_tuple[:3] == ("docker", "volume", "ls")
                else 0,
            )
        joined = " ".join(command_tuple)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout=f"stdout:{joined}", stderr=f"stderr:{joined}"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    stop_steps = {
        step.step: step.detail
        for step in (*report.completed_steps, *report.skipped_steps)
        if step.step == "stop-recipient-services"
    }
    assert "could not prove" in stop_steps["stop-recipient-services"]
    actions = {action.action: action for action in report.pending_manual_actions}
    cleanup = actions["complete-recipient-services-cleanup"]
    assert stop_steps["stop-recipient-services"] in cleanup.detail
    assert cleanup.rule
    assert not any(command[:3] == ("docker", "volume", "rm") for command in calls)
    project_name = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    override_path = _database_override_path(recipient, project_name)
    assert override_path.is_file()
    assert project_name in override_path.name
    assert str(override_path) in stop_steps["stop-recipient-services"]
    override_path.unlink()


def test_verification_refuses_a_database_container_owned_by_another_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A container not labelled with the run-owned project blocks before migrate."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )

    def fake_run(command, **kwargs):
        command_tuple = tuple(command)
        if (
            command_tuple[:2] == ("docker", "inspect")
            and command_tuple[3] == "{{json .Config.Labels}}"
        ):
            return subprocess.CompletedProcess(
                command_tuple,
                0,
                stdout=json.dumps(
                    {
                        "com.docker.compose.project": "another-checkout",
                        "com.docker.compose.service": "db",
                    }
                ),
                stderr="",
            )
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        joined = " ".join(command_tuple)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout=f"stdout:{joined}", stderr=f"stderr:{joined}"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "blocked"
    assert any(
        "is not owned by verification project" in blocker for blocker in report.blockers
    ), report.blockers
    assert not any(
        result.command == "poetry run python manage.py migrate"
        for result in report.verification_results
    )


# ---------------------------------------------------------------------------
# CR-SA94-REV-B-001: Theme preflight blocks on retired/malformed sources
# ---------------------------------------------------------------------------


def _write_project_with_theme(
    root: Path,
    *,
    slug: str,
    package: str,
    marker: str,
    theme: str,
    modules: tuple[str, ...] = (),
    path_dependencies: tuple[str, ...] = (),
    include_docker_files: bool = True,
    include_use_modules_hook: bool = True,
    include_frontend_infra_files: bool = True,
) -> Path:
    """Create a full project skeleton (like ``_write_project``) and set the given theme."""
    root = _write_project(
        root,
        slug=slug,
        package=package,
        marker=marker,
        modules=modules,
        path_dependencies=path_dependencies,
        include_docker_files=include_docker_files,
        include_use_modules_hook=include_use_modules_hook,
        include_frontend_infra_files=include_frontend_infra_files,
    )
    # Override quickscale.yml with the desired theme
    modules_block = ""
    if modules:
        module_lines = "\n".join(f"  {module}: {{}}" for module in modules)
        modules_block = f"modules:\n{module_lines}\n"
    quickscale_content = (
        'version: "1"\n'
        "project:\n"
        f"  slug: {slug}\n"
        f"  package: {package}\n"
        f"  theme: {theme}\n"
        f"{modules_block}"
        "docker:\n"
        "  start: false\n"
        "  build: false\n"
    )
    (root / "quickscale.yml").write_text(quickscale_content)
    return root


def _write_malformed_config_project(root: Path, *, slug: str, package: str) -> Path:
    """Create a full project skeleton and replace quickscale.yml with malformed YAML."""
    root = _write_project(
        root,
        slug=slug,
        package=package,
        marker="malformed",
    )
    (root / "quickscale.yml").write_text("{invalid: yaml: unquoted: yes")
    return root


def _assert_theme_preflight_blocks(
    report,
    *,
    donor_label: str = "donor",
    recipient_label: str = "recipient",
) -> None:
    """Assert that theme preflight blocked the migration with correct check records."""
    assert report.status == "blocked"
    # Must not have loaded any snapshots
    assert report.donor is None, (
        f"donor snapshot must be None when theme preflight blocks, got {report.donor}"
    )
    assert report.recipient is None, (
        f"recipient snapshot must be None when theme preflight blocks, got {report.recipient}"
    )
    # Must have preflight checks for the failing side(s)
    donor_failed = any(
        check.name == f"{donor_label}-theme-preflight" and check.status == "failed"
        for check in report.preflight_checks
    )
    recipient_failed = any(
        check.name == f"{recipient_label}-theme-preflight" and check.status == "failed"
        for check in report.preflight_checks
    )
    assert donor_failed or recipient_failed, (
        "Expected at least one theme preflight check to fail"
    )
    # No changed files
    assert report.changed_files == [], (
        f"No files should be changed: {report.changed_files}"
    )
    assert report.verification_results == [], (
        f"No verification should have run: {report.verification_results}"
    )


class TestRetiredThemeBlocksFreshFirst:
    """Retired ``showcase_html`` theme must block fresh-first preflight."""

    def test_donor_retired_blocks_plan(self, tmp_path: Path) -> None:
        """Retired theme on donor blocks fresh-first planning."""
        donor = _write_project_with_theme(
            tmp_path / "donor",
            slug="donor-app",
            package="donor_app",
            marker="donor",
            theme="showcase_html",
        )
        recipient = _write_project(
            tmp_path / "recipient",
            slug="recipient-app",
            package="recipient_app",
            marker="recipient",
        )
        report = plan_website_migration(
            WebsiteMigrationInput(
                mode="fresh-first", donor=donor, recipient=recipient, dry_run=True
            )
        )
        _assert_theme_preflight_blocks(report, donor_label="donor")

    def test_recipient_retired_blocks_plan(self, tmp_path: Path) -> None:
        """Retired theme on recipient blocks fresh-first planning."""
        donor = _write_project(
            tmp_path / "donor", slug="donor-app", package="donor_app", marker="donor"
        )
        recipient = _write_project_with_theme(
            tmp_path / "recipient",
            slug="recipient-app",
            package="recipient_app",
            marker="recipient",
            theme="showcase_html",
        )
        report = plan_website_migration(
            WebsiteMigrationInput(
                mode="fresh-first", donor=donor, recipient=recipient, dry_run=True
            )
        )
        _assert_theme_preflight_blocks(report, donor_label="recipient")

    def test_both_retired_both_reported(self, tmp_path: Path) -> None:
        """Both projects with retired theme should produce both failure checks."""
        donor = _write_project_with_theme(
            tmp_path / "donor",
            slug="donor-app",
            package="donor_app",
            marker="donor",
            theme="showcase_html",
        )
        recipient = _write_project_with_theme(
            tmp_path / "recipient",
            slug="recipient-app",
            package="recipient_app",
            marker="recipient",
            theme="showcase_html",
        )
        report = plan_website_migration(
            WebsiteMigrationInput(
                mode="fresh-first", donor=donor, recipient=recipient, dry_run=True
            )
        )
        _assert_theme_preflight_blocks(report, donor_label="donor")
        # Both checks should be present
        donor_failed = any(
            check.name == "donor-theme-preflight" and check.status == "failed"
            for check in report.preflight_checks
        )
        recipient_failed = any(
            check.name == "recipient-theme-preflight" and check.status == "failed"
            for check in report.preflight_checks
        )
        assert donor_failed, "Donor theme preflight must also report failure"
        assert recipient_failed, "Recipient theme preflight must also report failure"

    def test_run_retired_donor_zero_side_effects(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Running migration with retired donor must block before any subprocess/mutation."""
        calls = _install_verification_success_stub(monkeypatch)
        donor = _write_project_with_theme(
            tmp_path / "donor",
            slug="donor-app",
            package="donor_app",
            marker="donor",
            theme="showcase_html",
        )
        recipient = _write_project(
            tmp_path / "recipient",
            slug="recipient-app",
            package="recipient_app",
            marker="recipient",
        )
        report = run_website_migration(
            WebsiteMigrationInput(
                mode="fresh-first", donor=donor, recipient=recipient, dry_run=False
            )
        )
        _assert_theme_preflight_blocks(report, donor_label="donor")
        # Verify zero subprocess calls
        assert calls == [], f"No subprocess calls should have been made: {calls}"


class TestMalformedConfigBlocksFreshFirst:
    """Malformed quickscale.yml must block fresh-first preflight."""

    def test_donor_malformed_blocks_plan(self, tmp_path: Path) -> None:
        """Malformed donor config blocks fresh-first planning."""
        donor = _write_malformed_config_project(
            tmp_path / "donor", slug="donor-app", package="donor_app"
        )
        recipient = _write_project(
            tmp_path / "recipient",
            slug="recipient-app",
            package="recipient_app",
            marker="recipient",
        )
        report = plan_website_migration(
            WebsiteMigrationInput(
                mode="fresh-first", donor=donor, recipient=recipient, dry_run=True
            )
        )
        _assert_theme_preflight_blocks(report, donor_label="donor")

    def test_recipient_malformed_blocks_plan(self, tmp_path: Path) -> None:
        """Malformed recipient config blocks fresh-first planning."""
        donor = _write_project(
            tmp_path / "donor", slug="donor-app", package="donor_app", marker="donor"
        )
        recipient = _write_malformed_config_project(
            tmp_path / "recipient", slug="recipient-app", package="recipient_app"
        )
        report = plan_website_migration(
            WebsiteMigrationInput(
                mode="fresh-first", donor=donor, recipient=recipient, dry_run=True
            )
        )
        _assert_theme_preflight_blocks(report, donor_label="recipient")

    def test_run_malformed_donor_zero_side_effects(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Running migration with malformed donor must block before any subprocess/mutation."""
        calls = _install_verification_success_stub(monkeypatch)
        donor = _write_malformed_config_project(
            tmp_path / "donor", slug="donor-app", package="donor_app"
        )
        recipient = _write_project(
            tmp_path / "recipient",
            slug="recipient-app",
            package="recipient_app",
            marker="recipient",
        )
        report = run_website_migration(
            WebsiteMigrationInput(
                mode="fresh-first", donor=donor, recipient=recipient, dry_run=False
            )
        )
        _assert_theme_preflight_blocks(report, donor_label="donor")
        assert calls == [], f"No subprocess calls should have been made: {calls}"


# SA62 regression: module-dependency-sync validated writer rejects invalid TOML
# ---------------------------------------------------------------------------


def test_module_dependency_sync_write_validated_toml_accepts_valid_content(
    tmp_path: Path,
) -> None:
    """The module-dependency-sync validated writer should accept valid TOML."""
    from quickscale_cli.utils._dependency_write import _write_validated_toml

    target = tmp_path / "pyproject.toml"
    valid_content = (
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        'quickscale-core = ">=0.86.0,<0.87.0"\n'
    )
    _write_validated_toml(target, valid_content)
    assert target.read_text() == valid_content


def test_module_dependency_sync_write_validated_toml_rejects_invalid_content(
    tmp_path: Path,
) -> None:
    """The module-dependency-sync validated writer must refuse to write TOML
    that does not parse, matching the sibling writers' existing test pattern.

    This is the regression guard for SA62: _patch_module_path_dependencies now
    routes through _write_validated_toml, so invalid splice output is rejected
    before touching disk — exactly like _append_dependency_entries and
    _update_dependency_entries.
    """
    from quickscale_cli.utils._dependency_io import DependencySyncError
    from quickscale_cli.utils._dependency_write import _write_validated_toml

    target = tmp_path / "pyproject.toml"
    # Unquoted version string is invalid TOML — same pattern as the existing
    # test_write_validated_toml_rejects_invalid_content sibling test.
    invalid = "[tool.poetry.dependencies]\npython = ^3.14\n"
    with pytest.raises(DependencySyncError, match="invalid TOML"):
        _write_validated_toml(target, invalid)
    assert not target.exists()


def test_patch_module_path_dependencies_replaces_path_with_version(
    tmp_path: Path,
) -> None:
    """SA62 regression: _patch_module_path_dependencies should replace non-existent
    path dependencies with the canonical lockstep pin when the splice produces
    valid TOML, exercising the validated-writer route."""
    from quickscale_cli.utils._dependency_write import _patch_module_path_dependencies
    from quickscale_core.generator.runtime_pins import QS_CORE_PIN

    project = tmp_path / "project"
    project.mkdir()
    module_dir = project / "modules" / "foo"
    module_dir.mkdir(parents=True)

    # Module pyproject.toml with a path dependency pointing to a non-existent
    # location — this triggers the patch check.
    (module_dir / "pyproject.toml").write_text(
        "[tool.poetry]\n"
        'name = "quickscale-module-foo"\n'
        'version = "0.1.0"\n'
        "\n"
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        'quickscale-core = {path = "../../nonexistent", develop = true}\n'
    )

    # The manifest lists the dependency name only (rule 39); the published
    # spec comes from the canonical lockstep pin.
    (module_dir / "module.yml").write_text(
        'name: "quickscale-module-foo"\n'
        'version: "0.1.0"\n'
        "dependencies:\n"
        '  - "quickscale-core"\n'
    )

    _patch_module_path_dependencies(project, {"foo": None})

    updated = (module_dir / "pyproject.toml").read_text()
    # The path-style entry must be replaced with the lockstep pin.
    assert f'quickscale-core = "{QS_CORE_PIN}"' in updated
    # The original path syntax must be gone.
    assert '{path = "../../nonexistent", develop = true}' not in updated
    # The rewritten TOML must still parse as valid TOML.
    import tomllib

    tomllib.loads(updated)


def test_patch_module_path_dependencies_rejects_invalid_splice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SA62 regression: _patch_module_path_dependencies must refuse to write
    TOML when the line-level splice produces invalid content, protecting
    against silent data corruption before target-file mutation.

    The patched published spec carries an embedded double-quote character
    that, after line-level splice, produces unparseable TOML.
    _write_validated_toml catches the malformed document and raises
    DependencySyncError before anything touches disk.
    """
    from quickscale_cli.utils import _dependency_write
    from quickscale_cli.utils._dependency_io import DependencySyncError

    project = tmp_path / "project"
    project.mkdir()
    module_dir = project / "modules" / "foo"
    module_dir.mkdir(parents=True)

    module_pyproject = (
        "[tool.poetry]\n"
        'name = "quickscale-module-foo"\n'
        'version = "0.1.0"\n'
        "\n"
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        'quickscale-core = {path = "../../nonexistent", develop = true}\n'
    )
    pyproject_path = module_dir / "pyproject.toml"
    pyproject_path.write_text(module_pyproject)

    (module_dir / "module.yml").write_text(
        'name: "quickscale-module-foo"\n'
        'version: "0.1.0"\n'
        "dependencies:\n"
        '  - "quickscale-core"\n'
    )

    # A spec with a double-quote character spliced as
    # ``quickscale-core = "">=0.86.0,<0.87.0"`` is invalid TOML (empty string
    # followed by garbage); the validated writer must refuse it.
    monkeypatch.setattr(
        _dependency_write,
        "_published_path_dependency_spec",
        lambda dep_name: '">=0.86.0,<0.87.0',
    )

    with pytest.raises(DependencySyncError, match="invalid TOML"):
        _dependency_write._patch_module_path_dependencies(project, {"foo": None})

    # The file must not have been modified.
    assert pyproject_path.read_text() == module_pyproject


# ---------------------------------------------------------------------------
# SA191: the completed run writes the recipient handoff prompt
# ---------------------------------------------------------------------------

_HANDOFF_PROMPT_SNAPSHOT_PATH = Path(__file__).parent / "fixtures" / "handoff_prompt.md"


def _write_handoff_prompt_fixture(tmp_path: Path) -> tuple[Path, Path]:
    """Create the same-slug donor/recipient pair used by the handoff prompt tests."""
    donor = _write_project(
        tmp_path / "donor",
        slug="bap-web",
        package="bap_web",
        marker="donor",
        modules=("auth", "social"),
        path_dependencies=("quickscale-module-auth", "quickscale-module-social"),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="bap-web",
        package="bap_web",
        marker="recipient",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    (recipient / "modules" / "social").mkdir(parents=True)

    donor_package_dir = donor / "bap_web"
    (donor / "frontend" / "src" / "App.tsx").write_text(
        "export default function App() { return 'donor-app'; }\n"
    )
    (donor / "frontend" / "src" / "pages" / "About.tsx").write_text(
        "export default 'donor-about';\n"
    )
    (donor / "frontend" / "src" / "components" / "layout" / "Nav.tsx").write_text(
        "export default 'donor-layout';\n"
    )
    (donor / "frontend" / "src" / "assets").mkdir(parents=True, exist_ok=True)
    (donor / "frontend" / "src" / "assets" / "logo.txt").write_text("donor-logo\n")
    (recipient / "frontend" / "src" / "assets").mkdir(parents=True, exist_ok=True)
    (recipient / "frontend" / "src" / "assets" / "logo.txt").write_text(
        "recipient-logo\n"
    )
    (donor_package_dir / "urls.py").write_text("# donor-urls-marker\n")
    (donor_package_dir / "views.py").write_text("# donor-views-marker\n")
    (donor_package_dir / "context_processors.py").write_text(
        "# donor-context-processors-marker\n"
    )
    return donor, recipient


def test_run_fresh_first_writes_handoff_prompt_matching_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The completed run writes a snapshot-stable handoff prompt into the recipient."""
    donor, recipient = _write_handoff_prompt_fixture(tmp_path)
    _install_verification_success_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    prompt_path = recipient / "MIGRATION_PROMPT.md"
    assert prompt_path.is_file()
    assert str(prompt_path) in report.changed_files
    assert any(step.step == "write-handoff-prompt" for step in report.completed_steps)

    actions = {action.action: action for action in report.pending_manual_actions}
    assert actions["run-local-smoke-checks"].paths == ["."]
    assert actions["set-module-env-vars"].paths == ["modules/auth"]
    assert all(action.rule for action in report.pending_manual_actions)
    assert "auto-deploy" in actions["create-pr-and-merge"].rule
    assert "quickscale deploy railway" in actions["deploy-and-verify"].detail
    assert "retain that evidence" in actions["deploy-and-verify"].detail
    adoption = actions["adopt-production-deployment-contract"]
    assert "Do not deploy from the throwaway recipient" in adoption.detail
    assert "deploy's confirmation" not in adoption.detail

    rendered = prompt_path.read_text()
    assert str(recipient) not in rendered
    normalized = rendered.replace(str(donor), "<DONOR>")
    assert normalized == _HANDOFF_PROMPT_SNAPSHOT_PATH.read_text()


def test_handoff_prompt_omits_module_divergence_action_when_module_content_matches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A completed run whose donor module content matches emits no triage action."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    _install_verification_success_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    classification = report.donor_file_classification
    assert classification is not None
    assert classification.module_edited == []
    assert all(
        action.action != "triage-module-divergences"
        for action in report.pending_manual_actions
    )


def test_module_divergence_action_allows_accepting_current_module_content(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cross-version module file is triaged, not forced into re-expression.

    Classification compares donor module bytes against the recipient's current
    module content, so an older copy of an unchanged upstream file classifies
    as a divergence; the emitted action must allow keeping the current content
    for exactly that case instead of assigning every path to re-expression.
    """
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
        modules=("auth",),
        path_dependencies=("quickscale-module-auth",),
    )
    (recipient / "modules" / "auth" / "README.md").write_text("auth module v2\n")
    _install_verification_success_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    classification = report.donor_file_classification
    assert classification is not None
    assert classification.module_edited == ["modules/auth/README.md"]
    actions = {action.action: action for action in report.pending_manual_actions}
    action = actions["triage-module-divergences"]
    assert action.paths == ["modules/auth/README.md"]
    assert "keep the current content" in action.detail
    assert "upstream or re-express" in action.rule


def test_handoff_prompt_requires_completed_execution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dry-run and partial runs must not write the recipient handoff prompt."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    prompt_path = recipient / "MIGRATION_PROMPT.md"

    dry_run_report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
        )
    )
    assert dry_run_report.status == "ready", dry_run_report.blockers
    assert not prompt_path.exists()

    def failing_verification(command, **kwargs):
        return subprocess.CompletedProcess(
            tuple(command), 1, stdout="nonzero stdout", stderr="nonzero stderr"
        )

    monkeypatch.setattr(subprocess, "run", failing_verification)
    partial_report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert partial_report.status == "blocked"
    assert partial_report.phase == "fresh-first-partial"
    assert not prompt_path.exists()
    assert any(
        step.step == "write-handoff-prompt" for step in partial_report.skipped_steps
    )


@pytest.mark.parametrize("link_kind", ["symlink", "hardlink"])
def test_handoff_prompt_write_does_not_reach_a_linked_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    link_kind: str,
) -> None:
    """An existing prompt link must be replaced, never written through."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    donor_target = donor / "frontend" / "notes.txt"
    donor_target.write_text("donor-owned\n")
    prompt_path = recipient / "MIGRATION_PROMPT.md"
    if link_kind == "symlink":
        prompt_path.symlink_to(donor_target)
    else:
        os.link(donor_target, prompt_path)

    _install_verification_success_stub(monkeypatch)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    assert donor_target.read_text() == "donor-owned\n"
    assert not prompt_path.is_symlink()
    assert prompt_path.stat().st_nlink == 1
    assert "## Remaining work" in prompt_path.read_text()


def test_handoff_prompt_never_claims_readiness_when_report_write_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed CLI report write must not leave the prompt claiming readiness."""
    donor = _write_project(
        tmp_path / "donor",
        slug="beta-site",
        package="beta_site",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    _install_verification_success_stub(monkeypatch)
    stdout = io.StringIO()
    report_directory = tmp_path / "report-directory"
    report_directory.mkdir()

    def fail_publication(*args: object, **kwargs: object) -> None:
        raise OSError("simulated publication failure")

    monkeypatch.setattr(
        report_rendering, "_publish_report_atomically", fail_publication
    )

    exit_code = run_website_migration_cli(
        [
            "fresh-first",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            # The admitted report path fails at publication, so the CLI fails
            # closed after the execution phase already wrote the recipient
            # prompt.
            "--report-path",
            str(report_directory / "report.json"),
        ],
        stdout=stdout,
    )

    assert exit_code == 1
    _summary, json_payload = stdout.getvalue().strip().split("\n\n", maxsplit=1)
    parsed = json.loads(json_payload)
    assert parsed["status"] == "blocked"
    assert any("Failed to write report" in blocker for blocker in parsed["blockers"])

    prompt_text = (recipient / "MIGRATION_PROMPT.md").read_text()
    assert "## Remaining work" in prompt_text
    assert "- Status: ready" not in prompt_text


def test_migrated_old_deployment_surfaces_report_the_contract_adoption(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A donor that predates the deployment contract gets a bounded adoption step."""
    donor = _write_project(
        tmp_path / "donor",
        slug="fresh-donor",
        package="fresh_donor",
        marker="donor",
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    # The donor predates the readiness view and the media guard; fresh-first
    # copies both donor files over the fresh scaffold's versions. The recipient
    # still carries a legacy railway.json that the deployment action must delete.
    (donor / "fresh_donor" / "urls.py").write_text(
        "from django.urls import path\n\nurlpatterns = []\n"
    )
    (recipient / "railway.json").write_text(
        json.dumps(
            {
                "deploy": {
                    "startCommand": "./start.sh",
                    "preDeployCommand": ["./predeploy.sh"],
                    "healthcheckPath": "/ready/",
                }
            },
            indent=2,
        )
        + "\n"
    )
    _install_verification_success_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=False,
        )
    )

    assert report.status == "ready", report.blockers
    action = next(
        pending
        for pending in report.pending_manual_actions
        if pending.action == "adopt-production-deployment-contract"
    )
    assert "the /ready/ route in urls.py" in action.detail
    assert "the production media refusal in settings/production.py" in action.detail
