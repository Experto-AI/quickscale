"""Focused regressions for the generated start.sh and predeploy.sh launchers."""

import os
import subprocess
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

import quickscale_core
from quickscale_core.generator.runtime_database import runtime_db_template_context
from quickscale_core.generator.serving_strip_env import (
    serving_strip_env_template_context,
)
from quickscale_core.runtime.env import START_LAUNCHER_ENV_VARS


def _render(template_name: str) -> str:
    """Render a generated launcher template with the minimal required context."""
    core_dir = Path(quickscale_core.__file__).resolve().parent
    template_dir = core_dir / "generator" / "templates"
    env = Environment(loader=FileSystemLoader(str(template_dir)))
    return env.get_template(template_name).render(
        {
            "package_name": "testproject",
            **runtime_db_template_context("testproject"),
            **serving_strip_env_template_context(),
        }
    )


def _render_start_sh() -> str:
    return _render("start.sh.j2")


def _render_predeploy_sh() -> str:
    return _render("predeploy.sh.j2")


def test_start_sh_logs_env_status_without_values() -> None:
    """The environment check must report presence without leaking secret values."""
    output = _render_start_sh()

    assert "env | grep" not in output
    assert (
        'env -i PATH="$PATH" python -m quickscale_core.runtime.env launcher-env start'
        in output
    )
    assert 'echo "${var_name}: set"' in output
    assert 'echo "${var_name}: MISSING"' in output
    assert "critical_vars=(" not in output
    assert "QS_RUNTIME_DB_URL" not in output


def test_launcher_name_lookup_survives_a_path_with_spaces(
    tmp_path: Path,
) -> None:
    """The lookup passes PATH as one argument even when it contains a space."""
    spaced_dir = tmp_path / "directory with space"
    spaced_dir.mkdir()
    environment = dict(os.environ)
    environment["PATH"] = f"{spaced_dir}:{environment['PATH']}"

    result = subprocess.run(
        [
            "bash",
            "-c",
            'env -i PATH="$PATH" python -m quickscale_core.runtime.env '
            "launcher-env start",
        ],
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == " ".join(START_LAUNCHER_ENV_VARS)


def test_start_sh_delegates_the_missing_var_warning_path() -> None:
    """The warning stays in the launcher, with its variable list from the package."""
    output = _render_start_sh()

    assert "for var_name in $critical_vars_output; do" in output
    assert "missing_critical_var=0" in output
    assert "missing_critical_var=1" in output
    assert 'echo "⚠️  Some variables may be missing"' in output


def test_start_sh_never_runs_schema_work() -> None:
    """Migrations and the cache table belong to the pre-deploy step."""
    output = _render_start_sh()

    assert "python manage.py migrate" not in output
    assert "python manage.py createcachetable" not in output
    assert "QS_PRIVILEGED_COMMAND" not in output
    assert "predeploy.sh" in output


def test_predeploy_runs_createcachetable_after_migrate() -> None:
    """The pre-deploy script applies migrations before creating the cache table."""
    output = _render_predeploy_sh()

    assert "createcachetable" in output, "predeploy.sh must include createcachetable"

    migrate_index = output.index("python manage.py migrate")
    createcachetable_index = output.index("python manage.py createcachetable")
    assert createcachetable_index > migrate_index, (
        "createcachetable must run after migrate"
    )

    createcachetable_line = next(
        line
        for line in output.splitlines()
        if "python manage.py createcachetable" in line
    )
    assert "QS_PRIVILEGED_COMMAND=createcachetable" in createcachetable_line
    assert '"${runtime_database_url_env_name}="' in createcachetable_line
    assert "QS_RUNTIME_DB_URL" not in output

    migrate_line = next(
        line for line in output.splitlines() if "python manage.py migrate" in line
    )
    assert "QS_PRIVILEGED_COMMAND=migrate" in migrate_line


def test_predeploy_createcachetable_follows_the_selected_cache_backend() -> None:
    """Django's createcachetable reads CACHES, so predeploy repeats no branch."""
    output = _render_predeploy_sh()

    assert "REDIS_URL" not in output
    assert "createcachetable reads the CACHES setting" in output
    assert output.count("python manage.py createcachetable") == 1


def test_predeploy_createcachetable_sets_privileged_command() -> None:
    """createcachetable selects the superuser URL through the facade contract."""
    output = _render_predeploy_sh()

    createcachetable_line = next(
        line
        for line in output.splitlines()
        if "python manage.py createcachetable" in line
    )
    assert "QS_PRIVILEGED_COMMAND=createcachetable" in createcachetable_line
    assert '"${runtime_database_url_env_name}="' in createcachetable_line


def test_predeploy_provisions_the_runtime_role_before_migrations() -> None:
    """The pre-deploy job owns runtime-role provisioning, before schema work."""
    output = _render_predeploy_sh()

    assert "QS_RUNTIME_DB_PASSWORD" in output
    assert "quickscale_runtime" in output
    assert "NOSUPERUSER/NOBYPASSRLS" in output
    assert "is the DATABASE_URL login" in output
    assert "is a superuser; refusing to repurpose it" in output
    assert output.index("QS_RUNTIME_DB_PASSWORD") < output.index(
        "python manage.py migrate"
    )


def test_start_sh_does_not_provision_the_runtime_role() -> None:
    """Serving never resolves the role password or connects as the superuser."""
    output = _render_start_sh()

    assert "QS_RUNTIME_DB_PASSWORD" not in output
    assert "psycopg2" not in output
    assert "CREATE ROLE" not in output


def test_predeploy_reads_the_runtime_url_name_from_the_package() -> None:
    """The launcher derives the runtime URL name from the runtime env owner."""
    output = _render_predeploy_sh()

    assert (
        'env -i PATH="$PATH" python -m quickscale_core.runtime.env runtime-url-name'
        in output
    )
    assert "QS_RUNTIME_DB_URL" not in output


def test_start_sh_strips_the_superuser_urls_before_the_server_starts() -> None:
    """The launcher leaves no superuser URL in the serving environment."""
    output = _render_start_sh()
    lines = output.splitlines()
    strip_index = next(
        index
        for index, line in enumerate(lines)
        if line.strip() == "unset DATABASE_URL"
    )

    assert [line.strip() for line in lines[strip_index : strip_index + 4]] == [
        "unset DATABASE_URL",
        "unset DATABASE_PUBLIC_URL",
        "unset QS_BACKUPS_DB_URL",
        "unset QS_BACKUPS_SOURCE_DB_URL",
    ]
    tail_after_strip = "\n".join(lines[strip_index + 4 :])
    assert "DATABASE_URL" not in tail_after_strip
    assert "DATABASE_PUBLIC_URL" not in tail_after_strip
    assert "QS_BACKUPS_DB_URL" not in tail_after_strip
    assert "QS_BACKUPS_SOURCE_DB_URL" not in tail_after_strip
    assert "unset QS_RUNTIME_DB_URL" not in output
    assert strip_index < next(
        index
        for index, line in enumerate(lines)
        if line.strip().startswith("exec gunicorn")
    )
    # The strip must precede the first Django settings import too, not just
    # the final Gunicorn exec.
    assert strip_index < next(
        index
        for index, line in enumerate(lines)
        if "from django.conf import settings" in line
    )
    assert strip_index < next(
        index for index, line in enumerate(lines) if "python manage.py shell" in line
    )
