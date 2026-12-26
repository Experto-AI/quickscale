"""Generated production deployment contract.

The generated project's production topology is an artifact, not prose:
Railway is the supported production path, schema work runs in ``predeploy.sh``
before the deployment starts, readiness and liveness are separate probes, and
production serving refuses container-local media unless an explicit
development flag permits it.
"""

from __future__ import annotations

from collections.abc import Callable
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

import quickscale_core
from quickscale_core.generator.runtime_database import runtime_db_template_context
from quickscale_core.generator.runtime_pins import (
    DJANGO_CI_MATRIX_VERSION,
    DJANGO_CONSTRAINT,
    POSTGRES_PATCH_VERSION,
    POSTGRES_VERSION,
    PYTHON_CONSTRAINT,
    PYTHON_DOCKER_TAG,
    PYTHON_PATCH_VERSION,
    PYTHON_VERSION,
    QS_CORE_PIN,
    QS_UI_PIN,
)
from quickscale_core.runtime.privilege import PRIVILEGED_COMMANDS
from quickscale_core.runtime.settings import retired_env_var_replacements

_TEMPLATE_DIR = (
    Path(quickscale_core.__file__).resolve().parent / "generator" / "templates"
)


def _render(template_name: str, **overrides: object) -> str:
    """Render one generated-project template with the generator's sample context."""
    from quickscale_core.generator.generator import railway_partial_name
    from quickscale_core.manifest import load_project_contract_vintage

    environment = Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        keep_trailing_newline=True,
    )
    context: dict[str, object] = {
        "railway_settings": load_project_contract_vintage().railway,
        "railway_partial": railway_partial_name("testproject"),
        "project_name": "testproject",
        "package_name": "testproject",
        "theme": "showcase_react",
        "python_version": PYTHON_VERSION,
        "python_patch_version": PYTHON_PATCH_VERSION,
        "python_constraint": PYTHON_CONSTRAINT,
        "python_docker_tag": PYTHON_DOCKER_TAG,
        "django_constraint": DJANGO_CONSTRAINT,
        "django_ci_version": DJANGO_CI_MATRIX_VERSION,
        "postgres_version": POSTGRES_VERSION,
        "postgres_patch_version": POSTGRES_PATCH_VERSION,
        "quickscale_core_pin": QS_CORE_PIN,
        "quickscale_ui_pin": QS_UI_PIN,
        **runtime_db_template_context("testproject"),
        "selected_modules": None,
    }
    context.update(overrides)
    from quickscale_core.generator.project_blocks import (
        render_project_block_content,
    )

    _blocks = render_project_block_content([], package_name="testproject")
    context.update(
        {
            "compose_frontend_install": _blocks.compose_frontend_install,
            "dockerfile_frontend_install": _blocks.dockerfile_frontend_install,
            "dockerfile_frontend_build_output": (
                _blocks.dockerfile_frontend_build_output
            ),
        }
    )
    return environment.get_template(template_name).render(context)


def test_project_contract_carries_the_railway_settings() -> None:
    """The contract is the one source of the generated IaC settings."""
    from quickscale_core.manifest import load_project_contract_vintage

    railway = load_project_contract_vintage().railway

    assert railway is not None
    assert railway.start_command == "./start.sh"
    assert railway.pre_deploy_command == ("./predeploy.sh",)
    assert railway.healthcheck_path == "/ready/"
    assert railway.healthcheck_timeout == 100
    assert railway.restart_policy_type == "ON_FAILURE"
    assert railway.restart_policy_max_retries == 10


def test_railway_config_template_is_retired() -> None:
    """No generated Config File may override the IaC-applied settings."""
    assert not (_TEMPLATE_DIR / "railway.json.j2").exists()


def test_generated_railway_iac_declares_the_contract_settings(tmp_path: Path) -> None:
    """The rendered ``.railway/railway.py`` reproduces the contract values."""
    import ast

    rendered = _render(".railway/railway.py.j2")

    # The emitted file evicts any cached ``railway_sdk`` module before
    # importing, so inject the fake SDK as a real module on ``sys.path``
    # rather than only in ``sys.modules``.
    stub_dir = tmp_path / "sdk"
    stub_dir.mkdir()
    (stub_dir / "railway_sdk.py").write_text(
        "captured = {}\n"
        "class _FakeService:\n"
        "    def __init__(self, name, **config):\n"
        "        captured['service'] = (name, config)\n"
        "service = _FakeService\n"
        "def define_railway(fn):\n"
        "    return fn\n"
        "def project(name, **config):\n"
        "    captured['project'] = (name, config)\n"
        "    return {'name': name, **config}\n",
        encoding="utf-8",
    )
    namespace: dict[str, object] = {}
    original = sys.modules.get("railway_sdk")
    sys.modules.pop("railway_sdk", None)
    sys.path.insert(0, str(stub_dir))
    try:
        exec(compile(ast.parse(rendered), ".railway/railway.py", "exec"), namespace)
        captured = sys.modules["railway_sdk"].captured  # type: ignore[attr-defined]
    finally:
        sys.path.remove(str(stub_dir))
        sys.modules.pop("railway_sdk", None)
        if original is not None:
            sys.modules["railway_sdk"] = original

    assert namespace["PARTIAL"] == "testproject"
    main = namespace["main"]
    assert callable(main)
    main()  # type: ignore[operator]

    service_name, service_config = captured["service"]  # type: ignore[misc]
    assert service_name == "testproject"
    assert service_config["start"] == "./start.sh"
    assert service_config["preDeployCommand"] == ["./predeploy.sh"]
    assert service_config["healthcheck"] == "/ready/"
    assert service_config["healthcheckTimeout"] == 100
    assert service_config["deploy"] == {
        "healthcheckType": "HTTP",
        "restartPolicyType": "ON_FAILURE",
        "restartPolicyMaxRetries": 10,
    }
    project_name, project_config = captured["project"]  # type: ignore[misc]
    assert project_name == "testproject"
    assert project_config["variables"] == {"managed": False}


def test_railway_partial_name_stays_within_railway_limit() -> None:
    """Railway caps partial names at 64 characters; long slugs hash-shorten."""
    from quickscale_core.generator.generator import railway_partial_name

    assert railway_partial_name("a" * 64) == "a" * 64
    shortened = railway_partial_name("a" * 65)
    assert len(shortened) == 64
    assert shortened.startswith("a" * 55 + "-")
    assert shortened == railway_partial_name("a" * 65)
    # Distinct long slugs sharing the kept prefix still diverge.
    assert railway_partial_name("a" * 65) != railway_partial_name("a" * 64 + "b")


def test_generated_railway_iac_imports_the_sdk_past_a_shadowing_package(
    tmp_path: Path,
) -> None:
    """A project package named ``railway_sdk`` cannot shadow the installed SDK.

    Railway evaluates the file with ``python3 -c`` at the project root, which
    puts the root first on ``sys.path``; the emitted file removes it before
    importing, so the stub SDK on PYTHONPATH wins over the shadow package.
    """
    project = tmp_path / "railway_sdk"
    (project / ".railway").mkdir(parents=True)
    (project / ".railway" / "railway.py").write_text(
        _render(".railway/railway.py.j2", project_name="railway_sdk"),
        encoding="utf-8",
    )
    (project / "railway_sdk").mkdir()
    (project / "railway_sdk" / "__init__.py").write_text(
        '"""A generated Django package with the SDK name."""\n', encoding="utf-8"
    )
    sdk_dir = tmp_path / "sdk"
    sdk_dir.mkdir()
    (sdk_dir / "railway_sdk.py").write_text(
        "def define_railway(fn):\n"
        "    return fn\n"
        "def service(name, **config):\n"
        "    print('SDK-OK', name)\n"
        "    return {'name': name}\n"
        "def project(name, **config):\n"
        "    return {'name': name, **config}\n",
        encoding="utf-8",
    )
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(sdk_dir)
    # Replay Railway 5.78.0's evaluator order: its context probe imports
    # ``railway_sdk`` (caching the shadow package) before loading this file.
    script = (
        "try:\n"
        "    from railway_sdk import create_railway_context\n"
        "except Exception:\n"
        "    pass\n"
        "exec(open('.railway/railway.py').read())\n"
        "main()\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=project,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "SDK-OK railway_sdk" in result.stdout


def test_generated_railway_iac_passes_the_generated_lint(tmp_path: Path) -> None:
    """The emitted file passes the generated project's own Ruff checks.

    The generated ``scripts/lint.sh`` runs ``ruff check .`` and the format
    check over the project, which discovers ``.railway/railway.py``.
    """
    iac_dir = tmp_path / ".railway"
    iac_dir.mkdir()
    iac_file = iac_dir / "railway.py"
    iac_file.write_text(_render(".railway/railway.py.j2"), encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        _render("pyproject.toml.j2"), encoding="utf-8"
    )

    for args in (["check"], ["format", "--check"]):
        result = subprocess.run(
            [sys.executable, "-m", "ruff", *args, ".railway/railway.py"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert result.returncode == 0, result.stdout + result.stderr


def test_start_sh_leaves_schema_work_to_the_pre_deploy_script() -> None:
    """The serving launcher never mutates the schema at boot."""
    output = _render("start.sh.j2")

    assert "python manage.py migrate" not in output
    assert "python manage.py createcachetable" not in output
    assert "QS_PRIVILEGED_COMMAND" not in output
    assert "predeploy.sh" in output


def test_predeploy_runs_the_serving_preflight_before_schema_work() -> None:
    """Every serving refusal is reported once, after the role and before migrate.

    The preflight runs under ``set -e`` with no privileged-command selector, so
    the settings take serving mode and its non-zero exit stops the script
    before any schema change.
    """
    output = _render("predeploy.sh.j2")

    role_index = output.index("Runtime database role")
    preflight_index = output.index("from quickscale_core.runtime.preflight import main")
    migrate_index = output.index("python manage.py migrate")
    assert role_index < preflight_index < migrate_index
    assert "set -e" in output[:role_index]

    block = output[output.index("Serving preflight") : output.index("Step 4/5")]
    assert "python - <<'PY'" in block
    assert "raise SystemExit(main([]))" in block
    assert "QS_PRIVILEGED_COMMAND" not in block
    assert "QS_NON_DB_COMMAND" not in block


def test_predeploy_runs_migrate_then_cache_table_as_privileged_commands() -> None:
    """The pre-deploy script owns both schema commands and their order."""
    output = _render("predeploy.sh.j2")

    migrate_index = output.index("python manage.py migrate")
    cache_index = output.index("python manage.py createcachetable")
    assert migrate_index < cache_index

    migrate_line = next(
        line for line in output.splitlines() if "python manage.py migrate" in line
    )
    assert "QS_PRIVILEGED_COMMAND=migrate" in migrate_line
    assert '"${runtime_database_url_env_name}="' in migrate_line

    cache_line = next(
        line
        for line in output.splitlines()
        if "python manage.py createcachetable" in line
    )
    assert "QS_PRIVILEGED_COMMAND=createcachetable" in cache_line
    assert '"${runtime_database_url_env_name}="' in cache_line
    assert "QS_RUNTIME_DB_URL" not in output

    # The cache prerequisite is the effective CACHES selection, which Django's
    # createcachetable reads; the launcher keeps no second Redis condition.
    assert "REDIS_URL" not in output
    assert "createcachetable reads the CACHES setting" in output


def test_dockerfile_keeps_liveness_and_delegates_readiness_to_railway() -> None:
    """Docker probes liveness; Railway gates the deployment on readiness."""
    dockerfile = _render("Dockerfile.j2")

    assert "/healthcheck/" in dockerfile
    assert "chmod +x /app/start.sh /app/predeploy.sh" in dockerfile
    assert 'CMD ["./start.sh"]' in dockerfile


def test_production_settings_exempt_both_probes() -> None:
    """Both probe paths bypass the HTTPS redirect used by monitors."""
    production = _render("project_name/settings/production.py.j2")

    assert 'SECURE_REDIRECT_EXEMPT = [r"^healthcheck/$", r"^ready/$"]' in production
    assert "require_production_media_backend(" in production
    assert "allow_local_media=allow_local_media(config)" in production
    assert "QS_ALLOW_LOCAL_MEDIA" not in production


def test_production_settings_retire_the_file_journal_setting() -> None:
    """Fresh projects carry no journal location and name the database history."""
    production = _render("project_name/settings/production.py.j2")

    assert "QS_PURGE_AUTHORITY_DIRECTORY = " not in production
    assert "QS_ALLOW_LOCAL_PURGE_AUTHORITY = " not in production
    assert "Purge history lives in the database" in production


def _execute_email_block(
    production: str,
    *,
    module_settings: dict[str, str] | None = None,
    environ: dict[str, str] | None = None,
) -> dict[str, object]:
    """Execute the rendered email block as the generated settings module would."""
    block = production.split("# Email configuration", 1)[1].split("# Static files", 1)[
        0
    ]
    block += production.split("# ADMINS - receive error emails", 1)[1]
    namespace: dict[str, object] = dict(module_settings or {})

    def config(
        key: str,
        default: object = "",
        cast: Callable[[object], object] | None = None,
    ) -> object:
        value = (environ or {}).get(key, default)
        return cast(value) if cast is not None else value

    namespace["config"] = config
    exec(block, namespace)
    return namespace


def test_production_settings_never_invent_a_project_email_domain() -> None:
    """Error-mail fallbacks never use an undelegated <project>.com address."""
    for selected_modules in (None, [], ["notifications"]):
        production = _render(
            "project_name/settings/production.py.j2",
            selected_modules=selected_modules,
        )

        assert "@testproject.com" not in production
        assert "testproject.com" not in production


def test_production_settings_follow_a_module_supplied_sender() -> None:
    """A sender projected by an installed module feeds every error-mail fallback.

    The sender arrives through the composed module settings, so a module added
    after generation updates the fallbacks without regenerating the project.
    """
    production = _render("project_name/settings/production.py.j2")
    namespace = _execute_email_block(
        production,
        module_settings={"DEFAULT_FROM_EMAIL": "ops@bap-web.example"},
    )

    assert namespace["DEFAULT_FROM_EMAIL"] == "ops@bap-web.example"
    assert namespace["ADMINS"] == [("Admin", "ops@bap-web.example")]


def test_production_settings_require_admin_email_without_a_sender() -> None:
    """Without a configured sender, error mail needs an explicit ADMIN_EMAIL."""
    production = _render("project_name/settings/production.py.j2")

    empty = _execute_email_block(production)
    assert empty["DEFAULT_FROM_EMAIL"] == "webmaster@localhost"
    assert empty["SERVER_EMAIL"] == "root@localhost"
    assert empty["ADMINS"] == []

    configured = _execute_email_block(
        production,
        environ={"ADMIN_EMAIL": "owner@example.com"},
    )
    assert configured["ADMINS"] == [("Admin", "owner@example.com")]


def test_readiness_checks_the_database_and_pending_migrations() -> None:
    """Readiness is not a second liveness probe."""
    urls = _render("project_name/urls.py.j2")

    assert "def readiness(" in urls
    assert "MigrationExecutor(connection)" in urls
    assert "pending_plan" in urls
    assert 'path("ready/", readiness, name="readiness")' in urls
    # Liveness stays DB-free.
    healthcheck_body = urls.split("def healthcheck(", 1)[1].split("def readiness(", 1)[
        0
    ]
    assert "connections" not in healthcheck_body
    assert "MigrationExecutor" not in healthcheck_body


def test_readiness_shares_the_database_cache_prerequisite() -> None:
    """Readiness fails closed on the table the pre-deploy step bootstraps."""
    urls = _render("project_name/urls.py.j2")
    production = _render("project_name/settings/production.py.j2")

    assert (
        "from quickscale_core.runtime.settings import database_cache_table_missing"
        in urls
    )
    assert "database_cache_table_missing(" in urls
    assert "database_cache_table_missing(connection, settings.CACHES)" in urls
    assert "if pending_plan or cache_table_missing:" in urls

    # The readiness helper reads the same database cache selection the
    # production settings install.
    assert '"BACKEND": "django.core.cache.backends.db.DatabaseCache"' in production
    assert '"LOCATION": "django_cache_table"' in production


def test_adoption_step_requires_the_cache_command(tmp_path: Path) -> None:
    """The adoption witness rejects a cache step without the privileged command."""
    from quickscale_core.contracts.adoption_checks import (
        CHECK_FAILED,
        CHECK_PASSED,
        check_contract_content,
    )
    from quickscale_core.manifest.loader import load_project_contract_vintage

    project = tmp_path / "project"
    (project / "testproject").mkdir(parents=True)
    (project / "testproject/urls.py").write_text(
        _render("project_name/urls.py.j2"), encoding="utf-8"
    )
    predeploy = _render("predeploy.sh.j2")
    (project / "predeploy.sh").write_text(predeploy, encoding="utf-8")

    declaration = load_project_contract_vintage()
    step = next(
        step
        for step in declaration.steps
        if step.id == "sa495-readiness-cache-bootstrap"
    )
    results = check_contract_content(step, project, package="testproject")
    assert results and all(result.outcome == CHECK_PASSED for result in results), (
        results
    )

    command_line = (
        "QS_PRIVILEGED_COMMAND=createcachetable env "
        '"${runtime_database_url_env_name}=" python manage.py createcachetable'
    )
    assert command_line in predeploy
    partial = tmp_path / "partial"
    (partial / "testproject").mkdir(parents=True)
    (partial / "testproject/urls.py").write_text(
        _render("project_name/urls.py.j2"), encoding="utf-8"
    )
    (partial / "predeploy.sh").write_text(
        predeploy.replace(command_line + "\n", ""), encoding="utf-8"
    )
    partial_results = check_contract_content(step, partial, package="testproject")
    assert any(result.outcome == CHECK_FAILED for result in partial_results), (
        partial_results
    )


def test_generated_readiness_reports_the_cache_bootstrap_state(
    tmp_path: Path,
) -> None:
    """The generated endpoint answers 503 until the selected cache table exists."""
    project_name = "readiness_contract_project"
    package_dir = tmp_path / project_name
    package_dir.mkdir()
    (package_dir / "__init__.py").write_text("", encoding="utf-8")
    (package_dir / "urls_modules.py").write_text("urlpatterns = []\n", encoding="utf-8")
    (package_dir / "views.py").write_text(
        "from django.http import HttpResponse\n\n\n"
        "def home_view(request):\n"
        "    return HttpResponse('home')\n\n\n"
        "def profile_view(request):\n"
        "    return HttpResponse('profile')\n\n\n"
        "def settings_view(request):\n"
        "    return HttpResponse('settings')\n\n\n"
        "def custom_404_view(request, exception=None):\n"
        "    return HttpResponse('missing', status=404)\n\n\n"
        "def custom_500_view(request):\n"
        "    return HttpResponse('error', status=500)\n",
        encoding="utf-8",
    )
    (package_dir / "urls.py").write_text(
        _render(
            "project_name/urls.py.j2",
            project_name=project_name,
            package_name=project_name,
        ),
        encoding="utf-8",
    )
    database = tmp_path / "readiness.sqlite3"
    (tmp_path / "readiness_settings.py").write_text(
        "SECRET_KEY = 'readiness-contract-secret'\n"
        "DEBUG = False\n"
        "ALLOWED_HOSTS = ['testserver']\n"
        f"ROOT_URLCONF = '{project_name}.urls'\n"
        "INSTALLED_APPS = [\n"
        "    'django.contrib.admin',\n"
        "    'django.contrib.auth',\n"
        "    'django.contrib.contenttypes',\n"
        "    'django.contrib.sessions',\n"
        "    'django.contrib.messages',\n"
        "    'quickscale_ui',\n"
        "]\n"
        "MIDDLEWARE = []\n"
        "DATABASES = {\n"
        "    'default': {\n"
        "        'ENGINE': 'django.db.backends.sqlite3',\n"
        f"        'NAME': '{database}',\n"
        "    }\n"
        "}\n"
        "CACHES = {\n"
        "    'default': {\n"
        "        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',\n"
        "        'LOCATION': 'django_cache_table',\n"
        "    }\n"
        "}\n"
        "USE_TZ = True\n"
        "DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'\n"
        "TEMPLATES = [\n"
        "    {\n"
        "        'BACKEND': 'django.template.backends.django.DjangoTemplates',\n"
        "        'APP_DIRS': True,\n"
        "    }\n"
        "]\n",
        encoding="utf-8",
    )
    script = textwrap.dedent(
        """
        import django
        from django.conf import settings

        django.setup()

        from django.core.management import call_command
        from django.db import connection
        from django.test import Client, override_settings
        from django.test.utils import CaptureQueriesContext

        call_command("migrate", verbosity=0, interactive=False, run_syncdb=True)
        client = Client()

        with CaptureQueriesContext(connection) as queries:
            liveness = client.get("/healthcheck/")
        assert liveness.status_code == 200, liveness.content
        assert queries.captured_queries == [], queries.captured_queries

        missing = client.get("/ready/")
        assert missing.status_code == 503, missing.content
        assert missing.content == b"NOT READY"

        call_command("createcachetable", verbosity=0)
        healthy = client.get("/ready/")
        assert healthy.status_code == 200, healthy.content
        assert healthy.content == b"OK"

        with connection.cursor() as cursor:
            cursor.execute("DROP TABLE django_cache_table")
        absent = client.get("/ready/")
        assert absent.status_code == 503, absent.content

        with override_settings(
            CACHES={
                "default": {
                    "BACKEND": (
                        "django.core.cache.backends.redis.RedisCache"
                    ),
                    "LOCATION": "redis://localhost:6379/0",
                }
            }
        ):
            redis_ready = client.get("/ready/")
        assert redis_ready.status_code == 200, redis_ready.content

        assert client.get("/healthcheck/").status_code == 200
        """
    )
    environment = dict(os.environ)
    environment["DJANGO_SETTINGS_MODULE"] = "readiness_settings"
    core_src = str(Path(quickscale_core.__file__).resolve().parents[1])
    environment["PYTHONPATH"] = os.pathsep.join(
        [str(tmp_path), core_src, environment.get("PYTHONPATH", "")]
    ).rstrip(os.pathsep)
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_rendered_project_test_example_covers_readiness() -> None:
    """A fresh project's own suite pins the readiness response."""
    example = _render("tests/test_example.py.j2")

    assert 'client.get("/ready/")' in example
    assert 'client.get("/healthcheck/")' in example


def test_generated_project_names_one_production_path() -> None:
    """README and OPERATIONS state Railway-only production and the probes."""
    readme = _render("README.md.j2")
    operations = _render("OPERATIONS.md.j2")

    assert "Railway is the supported production path." in readme
    assert "Self-hosted production Compose is not a supported path" in readme
    assert "production serving refuses container-local" in readme.lower()
    assert "predeploy.sh" in readme
    assert "/ready/" in operations
    assert "/healthcheck/" in operations
    assert "predeploy.sh" in operations


def _generate_project(tmp_path: Path) -> tuple[str, Path]:
    """Generate a fresh project without the network-bound lock step."""
    from quickscale_core.generator import ProjectGenerator

    project_name = "deploy_contract_project"
    project_path = tmp_path / project_name
    ProjectGenerator(theme="showcase_react").generate(project_name, project_path)
    (project_path / "logs").mkdir(exist_ok=True)
    return project_name, project_path


def _boot_environment(project_name: str, **overrides: str) -> dict[str, str]:
    """Build a production boot environment with no ambient command modes."""
    environment = dict(os.environ)
    for variable in retired_env_var_replacements(environment):
        environment.pop(variable, None)
    for variable in (
        "PYTHONPATH",
        "MYPYPATH",
        "PWD",
        "OLDPWD",
        "DJANGO_SETTINGS_MODULE",
        "QS_PRIVILEGED_COMMAND",
        "QS_NON_DB_COMMAND",
        "QS_ALLOW_BYPASSRLS",
        "QS_ALLOW_LOCAL_MEDIA",
        "QS_ALLOW_LOCAL_PURGE_AUTHORITY",
        "QS_PURGE_AUTHORITY_DIRECTORY",
        "REDIS_URL",
    ):
        environment.pop(variable, None)
    environment.update(
        {
            "ALLOWED_HOSTS": "localhost,127.0.0.1",
            "DATABASE_URL": "postgresql://user:pass@localhost:5432/app",
            "QS_RUNTIME_DB_URL": "postgresql://runtime:pass@localhost:5432/app",
            "SECRET_KEY": "deploy-contract-secret-0123456789abcdefghijklmnopqrstuvwxyz",
            "DJANGO_SETTINGS_MODULE": f"{project_name}.settings.production",
            **overrides,
        }
    )
    return environment


def _boot(
    project_path: Path, environment: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "manage.py", "check"],
        cwd=project_path,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_generated_deployment_refuses_local_media_without_the_flag(
    tmp_path: Path,
) -> None:
    """A production serving boot fails hard on container-local media."""
    project_name, project_path = _generate_project(tmp_path)

    refused = _boot(project_path, _boot_environment(project_name))
    assert refused.returncode != 0, refused.stdout + refused.stderr
    assert "FileSystemStorage" in refused.stdout + refused.stderr

    allowed = _boot(
        project_path,
        _boot_environment(project_name, QS_ALLOW_LOCAL_MEDIA="1"),
    )
    assert allowed.returncode == 0, allowed.stdout + allowed.stderr


def test_generated_deployment_refuses_a_retired_env_name(
    tmp_path: Path,
) -> None:
    """A leftover QUICKSCALE_* name fails settings load with its replacement."""
    project_name, project_path = _generate_project(tmp_path)

    refused = _boot(
        project_path,
        _boot_environment(
            project_name,
            QUICKSCALE_ENVIRONMENT="production",
            QS_ALLOW_LOCAL_MEDIA="1",
        ),
    )
    output = refused.stdout + refused.stderr
    assert refused.returncode != 0, output
    assert "QUICKSCALE_ENVIRONMENT" in output
    assert "QS_ENVIRONMENT" in output

    accepted = _boot(
        project_path,
        _boot_environment(
            project_name,
            QS_ENVIRONMENT="production",
            QS_ALLOW_LOCAL_MEDIA="1",
        ),
    )
    assert accepted.returncode == 0, accepted.stdout + accepted.stderr


def test_generated_deployment_refuses_a_retired_env_name_in_the_dotenv_file(
    tmp_path: Path,
) -> None:
    """A stale .env entry is visible to the settings-load refusal."""
    project_name, project_path = _generate_project(tmp_path)
    (project_path / ".env").write_text(
        "QUICKSCALE_ENVIRONMENT=production\n", encoding="utf-8"
    )

    refused = _boot(
        project_path,
        _boot_environment(project_name, QS_ALLOW_LOCAL_MEDIA="1"),
    )
    output = refused.stdout + refused.stderr
    assert refused.returncode != 0, output
    assert "QUICKSCALE_ENVIRONMENT" in output
    assert "QS_ENVIRONMENT" in output


def test_generated_deployment_refuses_the_retired_purge_journal_variables(
    tmp_path: Path,
) -> None:
    """A leftover journal location fails settings load and names the variable."""
    project_name, project_path = _generate_project(tmp_path)

    refused = _boot(
        project_path,
        _boot_environment(
            project_name,
            QS_ALLOW_LOCAL_MEDIA="1",
            QS_PURGE_AUTHORITY_DIRECTORY="/data/quickscale/purge-authority",
        ),
    )
    output = refused.stdout + refused.stderr
    assert refused.returncode != 0, output
    assert "QS_PURGE_AUTHORITY_DIRECTORY" in output
    assert "purge history lives in the database" in output.lower()

    local_refused = _boot(
        project_path,
        _boot_environment(
            project_name,
            QS_ALLOW_LOCAL_MEDIA="1",
            QS_ALLOW_LOCAL_PURGE_AUTHORITY="1",
        ),
    )
    local_output = local_refused.stdout + local_refused.stderr
    assert local_refused.returncode != 0, local_output
    assert "QS_ALLOW_LOCAL_PURGE_AUTHORITY" in local_output


def test_generated_deployment_bootstrap_modes_are_exempt_from_the_media_guard(
    tmp_path: Path,
) -> None:
    """Pre-deploy and image-build modes never serve, so local media is fine."""
    project_name, project_path = _generate_project(tmp_path)

    predeploy = _boot(
        project_path,
        _boot_environment(
            project_name,
            QS_PRIVILEGED_COMMAND="migrate",
            QS_RUNTIME_DB_URL="",
        ),
    )
    assert predeploy.returncode == 0, predeploy.stdout + predeploy.stderr

    build = _boot(
        project_path,
        _boot_environment(project_name, QS_NON_DB_COMMAND="collectstatic"),
    )
    assert build.returncode == 0, build.stdout + build.stderr


def test_predeploy_rejects_argv_modes(tmp_path: Path) -> None:
    """The pre-deploy launcher exposes no command modes through argv."""
    rendered = _render("predeploy.sh.j2")
    launcher = tmp_path / "predeploy.sh"
    launcher.write_text(rendered)

    result = subprocess.run(
        ["bash", str(launcher), "some_unsupported_command"],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr == (
        "ERROR: unsupported predeploy.sh command: some_unsupported_command\n"
    )


def test_launchers_name_the_runtime_privileged_set() -> None:
    """The pre-deploy launcher selects exactly the runtime-owned command set."""
    predeploy = _render("predeploy.sh.j2")
    start_sh = _render("start.sh.j2")

    observed = frozenset(re.findall(r"QS_PRIVILEGED_COMMAND=([a-z_]+)", predeploy))

    assert observed == PRIVILEGED_COMMANDS
    assert "QS_PRIVILEGED_COMMAND" not in start_sh
    assert "QS_RUNTIME_DB_URL" not in predeploy
    assert "QS_RUNTIME_DB_URL" not in start_sh


def test_start_sh_marks_the_serving_process() -> None:
    """The web launcher declares the serving scope before it execs Gunicorn."""
    start_sh = _render("start.sh.j2")
    marker = "export QS_SERVING_PROCESS=1"

    assert marker in {line.strip() for line in start_sh.splitlines()}
    assert start_sh.index(marker) < start_sh.index("exec gunicorn")
    assert "QS_SERVING_PROCESS" not in _render("predeploy.sh.j2")


def test_start_sh_rejects_argv_modes(tmp_path: Path) -> None:
    """The serving launcher exposes no command modes through argv."""
    rendered = _render("start.sh.j2")
    launcher = tmp_path / "start.sh"
    launcher.write_text(rendered)

    result = subprocess.run(
        ["bash", str(launcher), "some_unsupported_command"],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr == (
        "ERROR: unsupported start.sh command: some_unsupported_command\n"
    )


def test_start_sh_loads_the_generated_gunicorn_config() -> None:
    """The launcher loads the generated access policy after the WSGI target."""
    start_sh = _render("start.sh.j2")
    config = _render("gunicorn.conf.py.j2")

    assert "gunicorn testproject.wsgi:application" in start_sh
    assert "--config ./gunicorn.conf.py" in start_sh
    assert start_sh.index("gunicorn testproject.wsgi:application") < start_sh.index(
        "--config ./gunicorn.conf.py"
    )
    assert "from quickscale_core.runtime.settings import JsonFormatter" in config
    assert "handler.setFormatter(JsonFormatter())" in config
    format_line = next(
        line for line in config.splitlines() if line.startswith("access_log_format =")
    )
    for atom in ("%(r)s", "%(q)s", "%(f)s", "%(a)s"):
        assert atom not in format_line


def test_start_sh_refuses_a_gunicorn_logging_override(tmp_path: Path) -> None:
    """A service-level logging override cannot replace the generated policy."""
    launcher = tmp_path / "start.sh"
    launcher.write_text(_render("start.sh.j2"))
    for override in (
        "--access-logformat %(r)s",
        "--access-logfo %(r)s",
        "--logger-class custom.Logger",
        "--logger-cl custom.Logger",
        "--logger custom.Logger",
        "--logg custom.Logger",
        "--logge custom.Logger",
        "--log-config custom.ini",
        "--log-co custom.ini",
        "--log-c custom.ini",
    ):
        result = subprocess.run(
            ["bash", str(launcher)],
            check=False,
            capture_output=True,
            text=True,
            env={**os.environ, "GUNICORN_CMD_ARGS": override},
        )

        assert result.returncode == 2
        assert "GUNICORN_CMD_ARGS" in result.stderr


def test_start_sh_logging_guard_uses_token_boundaries() -> None:
    """The guard refuses whole option tokens and leaves unrelated values alone."""
    start_sh = _render("start.sh.j2")
    assert "*[[:space:]]--logg*" in start_sh
    assert "*--logger*" not in start_sh
    guard_line = next(
        line
        for line in start_sh.splitlines()
        if line.startswith("if [[") and "GUNICORN_CMD_ARGS" in line
    )
    script = f"{guard_line}\n  echo refused\nelse\n  echo accepted\nfi\n"

    refused = subprocess.run(
        ["bash", "-c", script],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "GUNICORN_CMD_ARGS": "--logg custom.Logger"},
    )
    assert refused.returncode == 0
    assert "refused" in refused.stdout

    accepted = subprocess.run(
        ["bash", "-c", script],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "GUNICORN_CMD_ARGS": "--name=web--logger"},
    )
    assert accepted.returncode == 0
    assert "accepted" in accepted.stdout


def test_generated_project_boots_with_the_canonical_origin_on_off_and_invalid(
    tmp_path: Path,
) -> None:
    """Generated settings accept the origin on and off, and refuse it invalid."""
    project_name, project_path = _generate_project(tmp_path)

    enabled = _boot(
        project_path,
        _boot_environment(
            project_name,
            QS_ALLOW_LOCAL_MEDIA="1",
            QS_SITE_BASE_URL="https://Example.com:443/",
        ),
    )
    assert enabled.returncode == 0, enabled.stdout + enabled.stderr

    disabled = _boot(
        project_path,
        _boot_environment(
            project_name,
            QS_ALLOW_LOCAL_MEDIA="1",
            QS_SITE_BASE_URL="",
        ),
    )
    assert disabled.returncode == 0, disabled.stdout + disabled.stderr

    refused = _boot(
        project_path,
        _boot_environment(
            project_name,
            QS_ALLOW_LOCAL_MEDIA="1",
            QS_SITE_BASE_URL="https://example.com/path",
        ),
    )
    assert refused.returncode != 0, refused.stdout + refused.stderr
    assert "QS_SITE_BASE_URL" in refused.stdout + refused.stderr
