"""End-to-end restore drills for the versioned backup recovery point.

These tests need a PostgreSQL 18 server reachable as the ``postgres``
superuser over the integration harness's trust connection.  They create
scratch databases so the restore never touches the suite's own database.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg2
import pytest
from psycopg2 import sql

from django.db import connections

from quickscale_core.dr_engine import _restore
from quickscale_core.dr_engine._connection import ResolvedBackupConnection
from quickscale_core.dr_engine._primitives import _build_pg_restore_command
from quickscale_core.generator.runtime_database import (
    render_runtime_db_grant_statements,
)


_MODULE_ROOT = Path(__file__).resolve().parents[1]
_REPO_ROOT = Path(__file__).resolve().parents[3]

_PROJECT_APP = {
    "__init__.py": "",
    "apps.py": (
        "from django.apps import AppConfig\n\n\n"
        "class ProjectAppConfig(AppConfig):\n"
        '    name = "projectapp"\n'
    ),
    "models.py": (
        "from django.db import models\n\n\n"
        "class ProjectNote(models.Model):\n"
        "    title = models.CharField(max_length=100)\n"
        "    body = models.CharField(max_length=200, blank=True, null=True)\n"
    ),
    "migrations/__init__.py": "",
    "migrations/0001_initial.py": (
        "from django.db import migrations, models\n\n\n"
        "class Migration(migrations.Migration):\n"
        "    initial = True\n\n"
        "    dependencies = []\n\n"
        "    operations = [\n"
        "        migrations.CreateModel(\n"
        '            name="ProjectNote",\n'
        "            fields=[\n"
        '                ("id", models.BigAutoField(auto_created=True, '
        'primary_key=True, serialize=False, verbose_name="ID")),\n'
        '                ("title", models.CharField(max_length=100)),\n'
        "            ],\n"
        "        ),\n"
        "    ]\n"
    ),
    "migrations/0002_projectnote_body.py": (
        "from django.db import migrations, models\n\n\n"
        "class Migration(migrations.Migration):\n"
        '    dependencies = [("projectapp", "0001_initial")]\n\n'
        "    operations = [\n"
        "        migrations.AddField(\n"
        '            model_name="projectnote",\n'
        '            name="body",\n'
        "            field=models.CharField(blank=True, max_length=200, null=True),\n"
        "        ),\n"
        "    ]\n"
    ),
}

_SQUASH_APP = {
    "__init__.py": "",
    "apps.py": (
        "from django.apps import AppConfig\n\n\n"
        "class SquashAppConfig(AppConfig):\n"
        '    name = "squashapp"\n'
    ),
    "models.py": (
        "from django.db import models\n\n\n"
        "class SquashNote(models.Model):\n"
        "    title = models.CharField(max_length=100)\n"
        "    body = models.CharField(max_length=200, blank=True, null=True)\n"
    ),
    "migrations/__init__.py": "",
    "migrations/0001_initial.py": (
        "from django.db import migrations, models\n\n\n"
        "class Migration(migrations.Migration):\n"
        "    initial = True\n\n"
        "    dependencies = []\n\n"
        "    operations = [\n"
        "        migrations.CreateModel(\n"
        '            name="SquashNote",\n'
        "            fields=[\n"
        '                ("id", models.BigAutoField(auto_created=True, '
        'primary_key=True, serialize=False, verbose_name="ID")),\n'
        '                ("title", models.CharField(max_length=100)),\n'
        "            ],\n"
        "        ),\n"
        "    ]\n"
    ),
    "migrations/0002_add_body.py": (
        "from django.db import migrations, models\n\n\n"
        "class Migration(migrations.Migration):\n"
        '    dependencies = [("squashapp", "0001_initial")]\n\n'
        "    operations = [\n"
        "        migrations.AddField(\n"
        '            model_name="squashnote",\n'
        '            name="body",\n'
        "            field=models.CharField(blank=True, max_length=200, null=True),\n"
        "        ),\n"
        "    ]\n"
    ),
}

_SQUASH_MIGRATION = (
    "from django.db import migrations, models\n\n\n"
    "class Migration(migrations.Migration):\n"
    "    replaces = [\n"
    '        ("squashapp", "0001_initial"),\n'
    '        ("squashapp", "0002_add_body"),\n'
    "    ]\n\n"
    "    operations = [\n"
    "        migrations.CreateModel(\n"
    '            name="SquashNote",\n'
    "            fields=[\n"
    '                ("id", models.BigAutoField(auto_created=True, '
    'primary_key=True, serialize=False, verbose_name="ID")),\n'
    '                ("title", models.CharField(max_length=100)),\n'
    '                ("body", models.CharField(blank=True, max_length=200, null=True)),\n'
    "            ],\n"
    "        ),\n"
    "    ]\n"
)

_DRILL_SETTINGS = '''"""Production-shaped settings for the restore drill."""

import os

import dj_database_url

from tests.settings import *  # noqa: F401, F403

DEBUG = False
BASE_DIR = os.environ["_QS_DRILL_BASE_DIR"]
MEDIA_ROOT = os.environ["_QS_DRILL_MEDIA_ROOT"]
QS_BACKUPS_LOCAL_DIRECTORY = os.environ["_QS_DRILL_BACKUP_DIRECTORY"]
INSTALLED_APPS = [*INSTALLED_APPS, "projectapp", "squashapp"]
DATABASES = {
    "default": dj_database_url.parse(
        os.environ["_QS_DRILL_DB_URL"],
        conn_max_age=0,
        conn_health_checks=False,
    ),
}
os.environ.pop("QS_BACKUPS_DB_URL", None)
os.environ.pop("QUICKSCALE_BACKUP_DATABASE_URL", None)
os.environ.pop("QS_BACKUP_DATABASE_URL", None)
'''

_FORWARD_RESTORE_SETTINGS = '''"""Production-shaped settings for role-separated forward restore."""

import os

import dj_database_url

from quickscale_core.runtime.settings import resolve_runtime_database_url

from tests.settings import *  # noqa: F401, F403

DEBUG = False
BASE_DIR = os.environ["_QS_DRILL_BASE_DIR"]
QS_BACKUPS_LOCAL_DIRECTORY = os.environ["_QS_DRILL_BACKUP_DIRECTORY"]
INSTALLED_APPS = [*INSTALLED_APPS, "projectapp"]
os.environ.pop("QS_BACKUPS_DB_URL", None)
os.environ.pop("QUICKSCALE_BACKUP_DATABASE_URL", None)
os.environ.pop("QS_BACKUP_DATABASE_URL", None)

_database_url = resolve_runtime_database_url(
    runtime_database_url=os.environ.get("QS_RUNTIME_DB_URL"),
    database_url=os.environ.get("DATABASE_URL"),
    privileged_command=os.environ.get("QS_PRIVILEGED_COMMAND", ""),
)
DATABASES = {
    "default": dj_database_url.parse(
        _database_url,
        conn_max_age=0,
        conn_health_checks=False,
    ),
}
'''

_MAINTENANCE_DRILL_SETTINGS = '''"""Production-shaped settings for the M5 maintenance drill."""

import os
from pathlib import Path

import dj_database_url

from quickscale_core.runtime.settings import resolve_runtime_database_url
from quickscale_core.testing.settings import module_settings_schema

from tests.settings import *  # noqa: F401, F403

DEBUG = False
BASE_DIR = Path(os.environ["_QS_DRILL_BASE_DIR"])
MEDIA_ROOT = Path(os.environ["_QS_DRILL_MEDIA_ROOT"])
QS_BACKUPS_LOCAL_DIRECTORY = os.environ["_QS_DRILL_BACKUP_DIRECTORY"]
INSTALLED_APPS = [*INSTALLED_APPS, "quickscale_modules_orgs", "projectapp"]
QS_ORGS_ENABLED = True
QS_ORGS_MODE = "solo"
QS_ORGS_INVITE_RATE_LIMIT = "20/day"
QS_ORGS_PENDING_INVITATION_LIMIT = 50
QS_ORGS_ORGANIZATIONS_PER_PAGE = 50
MODULE_SETTINGS_SCHEMA = {
    **MODULE_SETTINGS_SCHEMA,
    **module_settings_schema(
        Path(os.environ["_QS_DRILL_MODULES_ROOT"]), "orgs"
    ),
}
_database_url = resolve_runtime_database_url(
    runtime_database_url=os.environ.get("QS_RUNTIME_DB_URL"),
    database_url=os.environ.get("DATABASE_URL"),
    privileged_command=os.environ.get("QS_PRIVILEGED_COMMAND", ""),
)
DATABASES = {
    "default": dj_database_url.parse(
        _database_url,
        conn_max_age=0,
        conn_health_checks=False,
    ),
}
'''

_FORWARD_PROJECT_MIGRATION_0002 = (
    "from django.db import migrations, models\n\n\n"
    "class Migration(migrations.Migration):\n"
    '    dependencies = [("projectapp", "0001_initial")]\n\n'
    "    operations = [\n"
    "        migrations.AddField(\n"
    '            model_name="projectnote",\n'
    '            name="body",\n'
    "            field=models.CharField(blank=True, max_length=200, null=True),\n"
    "        ),\n"
    "    ]\n"
)

_FORWARD_PROJECT_TARGET_ONLY_MIGRATION = (
    "from django.db import migrations, models\n\n\n"
    "class Migration(migrations.Migration):\n"
    '    dependencies = [("projectapp", "0001_initial")]\n\n'
    "    operations = [\n"
    "        migrations.CreateModel(\n"
    '            name="ProjectTag",\n'
    "            fields=[\n"
    '                ("id", models.BigAutoField(auto_created=True, '
    'primary_key=True, serialize=False, verbose_name="ID")),\n'
    '                ("label", models.CharField(max_length=100)),\n'
    "            ],\n"
    "        ),\n"
    "    ]\n"
)

_FORWARD_PROJECT_FAILING_MIGRATION = (
    "from django.db import migrations\n\n\n"
    "def _fail(apps, schema_editor):\n"
    '    raise RuntimeError("forward migration exploded")\n\n\n'
    "class Migration(migrations.Migration):\n"
    '    dependencies = [("projectapp", "0001_initial")]\n\n'
    "    operations = [migrations.RunPython(_fail, migrations.RunPython.noop)]\n"
)

_FORWARD_PROJECT_APP_CONFIG = """import os
from pathlib import Path

from django.apps import AppConfig
from django.core.checks import register
from django.db import connection


@register()
def _record_check_role(app_configs, **kwargs):
    role_file = os.environ.get("_QS_CHECK_ROLE_FILE", "")
    if not role_file:
        return []
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT current_user, role.rolsuper, role.rolbypassrls "
            "FROM pg_roles AS role WHERE role.rolname = current_user"
        )
        row = cursor.fetchone()
    with Path(role_file).open("a", encoding="utf-8") as handle:
        handle.write("|".join(str(value) for value in row) + "\\n")
    return []


class ProjectAppConfig(AppConfig):
    name = "projectapp"
"""


def _connection_parameters() -> dict[str, str]:
    settings_dict = connections["default"].settings_dict
    return {
        "host": str(settings_dict.get("HOST") or "localhost"),
        "port": str(settings_dict.get("PORT") or "5432"),
    }


def _admin_connection(database: str = "postgres") -> Any:
    parameters = _connection_parameters()
    connection = psycopg2.connect(
        host=parameters["host"],
        port=parameters["port"],
        user="postgres",
        dbname=database,
    )
    connection.autocommit = True
    return connection


def _database_url(database: str) -> str:
    parameters = _connection_parameters()
    return f"postgresql://postgres@{parameters['host']}:{parameters['port']}/{database}"


def _runtime_database_url(database: str, role: str) -> str:
    parameters = _connection_parameters()
    return f"postgresql://{role}@{parameters['host']}:{parameters['port']}/{database}"


def _restore_connection_settings(database: str) -> dict[str, str]:
    parameters = _connection_parameters()
    return {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": parameters["host"],
        "PORT": parameters["port"],
        "USER": "postgres",
        "NAME": database,
        "PASSWORD": "",
    }


def _create_database(admin: Any, database: str) -> None:
    with admin.cursor() as cursor:
        cursor.execute(
            sql.SQL("CREATE DATABASE {} OWNER postgres").format(
                sql.Identifier(database)
            )
        )


def _drop_database(admin: Any, database: str) -> None:
    with admin.cursor() as cursor:
        cursor.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                sql.Identifier(database)
            )
        )


@pytest.fixture
def drill_environment(
    tmp_path: Path,
) -> Iterator[dict[str, Any]]:
    """Create the scratch database, project app, media root, and settings."""
    suffix = uuid.uuid4().hex[:12]
    database_name = f"qs_restore_drill_{suffix}"
    admin = _admin_connection()
    _create_database(admin, database_name)

    try:
        base_dir = tmp_path / "project"
        backup_directory = tmp_path / "private-backups"
        media_root = tmp_path / "media"
        settings_directory = tmp_path / "drill-settings"
        base_dir.mkdir()
        media_root.mkdir()
        settings_directory.mkdir()
        for app_name, app_files in (
            ("projectapp", _PROJECT_APP),
            ("squashapp", _SQUASH_APP),
        ):
            for relative_path, content in app_files.items():
                target = base_dir / app_name / relative_path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
        (settings_directory / "production_drill_settings.py").write_text(
            _DRILL_SETTINGS,
            encoding="utf-8",
        )

        environment = _drill_environment(
            base_dir=base_dir,
            database_url=_database_url(database_name),
            backup_directory=backup_directory,
            media_root=media_root,
            settings_directory=settings_directory,
        )
        migrated = _run_django(["migrate", "--noinput"], environment=environment)
        assert migrated.returncode == 0, migrated.stdout + migrated.stderr
        _seed_project_note(_database_url(database_name), title="captured note")

        yield {
            "database": database_name,
            "database_url": _database_url(database_name),
            "base_dir": base_dir,
            "backup_directory": backup_directory,
            "media_root": media_root,
            "settings_directory": settings_directory,
            "environment": environment,
        }
    finally:
        _drop_database(admin, database_name)
        admin.close()


@pytest.fixture
def two_scratch_databases() -> Iterator[dict[str, str]]:
    """Create a source and target scratch database for the aborted drill."""
    suffix = uuid.uuid4().hex[:12]
    source_name = f"qs_restore_source_{suffix}"
    target_name = f"qs_restore_target_{suffix}"
    admin = _admin_connection()
    _create_database(admin, source_name)
    _create_database(admin, target_name)
    try:
        yield {
            "source": source_name,
            "source_url": _database_url(source_name),
            "target": target_name,
            "target_url": _database_url(target_name),
        }
    finally:
        _drop_database(admin, target_name)
        _drop_database(admin, source_name)
        admin.close()


def _replacement_project_environment(
    tmp_path: Path,
    *,
    migrate_target: bool,
) -> Iterator[dict[str, Any]]:
    """Create a captured source catalog beside a separate replacement target."""
    suffix = uuid.uuid4().hex[:12]
    source_name = f"qs_replacement_source_{suffix}"
    target_name = f"qs_replacement_target_{suffix}"
    admin = _admin_connection()
    _create_database(admin, source_name)
    _create_database(admin, target_name)

    try:
        base_dir = tmp_path / "replacement-project"
        backup_directory = tmp_path / "replacement-backups"
        media_root = tmp_path / "replacement-media"
        settings_directory = tmp_path / "replacement-settings"
        base_dir.mkdir()
        media_root.mkdir()
        settings_directory.mkdir()
        for app_name, app_files in (
            ("projectapp", _PROJECT_APP),
            ("squashapp", _SQUASH_APP),
        ):
            for relative_path, content in app_files.items():
                target = base_dir / app_name / relative_path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
        (settings_directory / "production_drill_settings.py").write_text(
            _DRILL_SETTINGS,
            encoding="utf-8",
        )

        source_url = _database_url(source_name)
        target_url = _database_url(target_name)
        source_environment = _drill_environment(
            base_dir=base_dir,
            database_url=source_url,
            backup_directory=backup_directory,
            media_root=media_root,
            settings_directory=settings_directory,
        )
        target_environment = _drill_environment(
            base_dir=base_dir,
            database_url=target_url,
            backup_directory=backup_directory,
            media_root=media_root,
            settings_directory=settings_directory,
        )
        environments = [source_environment]
        if migrate_target:
            environments.append(target_environment)
        for environment in environments:
            migrated = _run_django(["migrate", "--noinput"], environment=environment)
            assert migrated.returncode == 0, migrated.stdout + migrated.stderr
        _seed_project_note(source_url, title="captured note")

        yield {
            "source": source_name,
            "source_url": source_url,
            "source_environment": source_environment,
            "target": target_name,
            "target_url": target_url,
            "target_environment": target_environment,
        }
    finally:
        _drop_database(admin, target_name)
        _drop_database(admin, source_name)
        admin.close()


@pytest.fixture
def replacement_target_environment(tmp_path: Path) -> Iterator[dict[str, Any]]:
    """Create a captured source catalog beside a separate, empty migrated target."""
    yield from _replacement_project_environment(tmp_path, migrate_target=True)


@pytest.fixture
def schema_empty_target_environment(tmp_path: Path) -> Iterator[dict[str, Any]]:
    """Create a captured source catalog beside a genuinely schema-empty target."""
    yield from _replacement_project_environment(tmp_path, migrate_target=False)


def _forward_restore_environment(
    *,
    base_dir: Path,
    database_url: str,
    runtime_url: str,
    backup_directory: Path,
    settings_directory: Path,
    check_role_file: Path,
) -> dict[str, str]:
    environment = os.environ.copy()
    environment["DJANGO_SETTINGS_MODULE"] = "forward_restore_settings"
    environment["_QS_DRILL_BASE_DIR"] = str(base_dir)
    environment["_QS_DRILL_BACKUP_DIRECTORY"] = str(backup_directory)
    environment["_QS_CHECK_ROLE_FILE"] = str(check_role_file)
    environment["QS_BACKUPS_ALLOW_RESTORE"] = "true"
    environment["DATABASE_URL"] = database_url
    environment["QS_RUNTIME_DB_URL"] = runtime_url
    environment.pop("QS_BACKUPS_DB_URL", None)
    environment.pop("QUICKSCALE_BACKUP_DATABASE_URL", None)
    environment.pop("QS_BACKUP_DATABASE_URL", None)
    environment.pop("QS_PRIVILEGED_COMMAND", None)
    python_paths = [
        str(settings_directory),
        str(base_dir),
        str(_MODULE_ROOT),
        str(_MODULE_ROOT / "src"),
        str(_REPO_ROOT),
        str(_REPO_ROOT / "quickscale_core" / "src"),
    ]
    existing_python_path = environment.get("PYTHONPATH", "")
    if existing_python_path:
        python_paths.append(existing_python_path)
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    return environment


def _privileged_environment(environment: dict[str, str]) -> dict[str, str]:
    privileged = dict(environment)
    privileged["QS_PRIVILEGED_COMMAND"] = "migrate"
    privileged["QS_RUNTIME_DB_URL"] = ""
    return privileged


@pytest.fixture
def forward_restore_environment(tmp_path: Path) -> Iterator[dict[str, Any]]:
    """Create a scratch target with a restricted role and a 0001 project."""
    suffix = uuid.uuid4().hex[:12]
    database_name = f"qs_forward_restore_{suffix}"
    role_name = f"qs_forward_runtime_{suffix}"
    admin = _admin_connection()
    _create_database(admin, database_name)
    try:
        with admin.cursor() as cursor:
            cursor.execute(
                sql.SQL(
                    "CREATE ROLE {} WITH LOGIN NOSUPERUSER NOBYPASSRLS "
                    "NOCREATEDB NOCREATEROLE"
                ).format(sql.Identifier(role_name))
            )
            cursor.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    sql.Identifier(database_name),
                    sql.Identifier(role_name),
                )
            )
        database_connection = _admin_connection(database_name)
        try:
            with database_connection.cursor() as cursor:
                for statement in render_runtime_db_grant_statements(
                    role=role_name,
                    database=database_name,
                ):
                    cursor.execute(statement)
        finally:
            database_connection.close()

        base_dir = tmp_path / "forward-project"
        backup_directory = tmp_path / "forward-backups"
        settings_directory = tmp_path / "forward-settings"
        base_dir.mkdir()
        backup_directory.mkdir()
        settings_directory.mkdir()
        (settings_directory / "forward_restore_settings.py").write_text(
            _FORWARD_RESTORE_SETTINGS,
            encoding="utf-8",
        )
        project_app = dict(_PROJECT_APP)
        project_app.pop("migrations/0002_projectnote_body.py")
        for relative_path, content in project_app.items():
            target = base_dir / "projectapp" / relative_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        (base_dir / "projectapp" / "apps.py").write_text(
            _FORWARD_PROJECT_APP_CONFIG,
            encoding="utf-8",
        )

        database_url = _database_url(database_name)
        runtime_url = _runtime_database_url(database_name, role=role_name)
        check_role_file = tmp_path / "check-roles.log"
        environment = _forward_restore_environment(
            base_dir=base_dir,
            database_url=database_url,
            runtime_url=runtime_url,
            backup_directory=backup_directory,
            settings_directory=settings_directory,
            check_role_file=check_role_file,
        )
        migrated = _run_django(
            ["migrate", "--noinput"],
            environment=_privileged_environment(environment),
        )
        assert migrated.returncode == 0, migrated.stdout + migrated.stderr

        yield {
            "database": database_name,
            "database_url": database_url,
            "runtime_role": role_name,
            "runtime_url": runtime_url,
            "base_dir": base_dir,
            "backup_directory": backup_directory,
            "environment": environment,
            "check_role_file": check_role_file,
            "migration_0002_path": (
                base_dir / "projectapp" / "migrations" / "0002_projectnote_body.py"
            ),
        }
    finally:
        _drop_database(admin, database_name)
        with admin.cursor() as cursor:
            cursor.execute(
                sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role_name))
            )
        admin.close()


def _maintenance_drill_environment(
    *,
    base_dir: Path,
    database_url: str,
    runtime_url: str,
    backup_directory: Path,
    media_root: Path,
    settings_directory: Path,
) -> dict[str, str]:
    """Return the operator-job environment for the M5 maintenance drill."""
    environment = os.environ.copy()
    environment["DJANGO_SETTINGS_MODULE"] = "maintenance_drill_settings"
    environment["_QS_DRILL_BASE_DIR"] = str(base_dir)
    environment["_QS_DRILL_BACKUP_DIRECTORY"] = str(backup_directory)
    environment["_QS_DRILL_MEDIA_ROOT"] = str(media_root)
    environment["_QS_DRILL_MODULES_ROOT"] = str(_REPO_ROOT / "quickscale_modules")
    environment["QS_BACKUPS_ALLOW_RESTORE"] = "true"
    environment["QS_MAINTENANCE_JOB"] = "maintenance-drill"
    environment["DATABASE_URL"] = database_url
    environment["QS_RUNTIME_DB_URL"] = runtime_url
    environment["QS_BACKUPS_DB_URL"] = database_url
    environment.pop("QS_PRIVILEGED_COMMAND", None)
    environment.pop("QS_SERVING_PROCESS", None)
    environment.pop("QUICKSCALE_BACKUP_DATABASE_URL", None)
    environment.pop("QS_BACKUP_DATABASE_URL", None)
    python_paths = [
        str(settings_directory),
        str(base_dir),
        str(_MODULE_ROOT),
        str(_MODULE_ROOT / "src"),
        str(_REPO_ROOT),
        str(_REPO_ROOT / "quickscale_core" / "src"),
        str(_REPO_ROOT / "quickscale_modules" / "orgs" / "src"),
    ]
    existing_python_path = environment.get("PYTHONPATH", "")
    if existing_python_path:
        python_paths.append(existing_python_path)
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    return environment


@pytest.fixture
def maintenance_drill_environment(tmp_path: Path) -> Iterator[dict[str, Any]]:
    """Create a scratch target with a restricted runtime role and orgs installed."""
    suffix = uuid.uuid4().hex[:12]
    database_name = f"qs_maintenance_drill_{suffix}"
    role_name = f"qs_maintenance_runtime_{suffix}"
    admin = _admin_connection()
    _create_database(admin, database_name)
    try:
        with admin.cursor() as cursor:
            cursor.execute(
                sql.SQL(
                    "CREATE ROLE {} WITH LOGIN NOSUPERUSER NOBYPASSRLS "
                    "NOCREATEDB NOCREATEROLE"
                ).format(sql.Identifier(role_name))
            )
            cursor.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    sql.Identifier(database_name),
                    sql.Identifier(role_name),
                )
            )
        database_connection = _admin_connection(database_name)
        try:
            with database_connection.cursor() as cursor:
                for statement in render_runtime_db_grant_statements(
                    role=role_name,
                    database=database_name,
                ):
                    cursor.execute(statement)
        finally:
            database_connection.close()

        base_dir = tmp_path / "maintenance-project"
        backup_directory = tmp_path / "maintenance-backups"
        media_root = tmp_path / "maintenance-media"
        settings_directory = tmp_path / "maintenance-settings"
        for directory in (base_dir, media_root, settings_directory):
            directory.mkdir()
        for relative_path, content in _PROJECT_APP.items():
            target = base_dir / "projectapp" / relative_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        (settings_directory / "maintenance_drill_settings.py").write_text(
            _MAINTENANCE_DRILL_SETTINGS,
            encoding="utf-8",
        )

        database_url = _database_url(database_name)
        runtime_url = _runtime_database_url(database_name, role=role_name)
        environment = _maintenance_drill_environment(
            base_dir=base_dir,
            database_url=database_url,
            runtime_url=runtime_url,
            backup_directory=backup_directory,
            media_root=media_root,
            settings_directory=settings_directory,
        )
        migrated = _run_django(
            ["migrate", "--noinput"],
            environment=_privileged_environment(environment),
        )
        assert migrated.returncode == 0, migrated.stdout + migrated.stderr
        _seed_project_note(database_url, title="captured note")

        yield {
            "database": database_name,
            "database_url": database_url,
            "runtime_role": role_name,
            "runtime_url": runtime_url,
            "base_dir": base_dir,
            "backup_directory": backup_directory,
            "media_root": media_root,
            "environment": environment,
        }
    finally:
        _drop_database(admin, database_name)
        with admin.cursor() as cursor:
            cursor.execute(
                sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role_name))
            )
        admin.close()


def _drill_environment(
    *,
    base_dir: Path,
    database_url: str,
    backup_directory: Path,
    media_root: Path,
    settings_directory: Path,
) -> dict[str, str]:
    environment = os.environ.copy()
    environment["DJANGO_SETTINGS_MODULE"] = "production_drill_settings"
    environment["_QS_DRILL_DB_URL"] = database_url
    environment["_QS_DRILL_BASE_DIR"] = str(base_dir)
    environment["_QS_DRILL_BACKUP_DIRECTORY"] = str(backup_directory)
    environment["_QS_DRILL_MEDIA_ROOT"] = str(media_root)
    environment["QS_BACKUPS_ALLOW_RESTORE"] = "true"
    environment.pop("QS_BACKUPS_DB_URL", None)
    environment.pop("QUICKSCALE_BACKUP_DATABASE_URL", None)
    environment.pop("QS_BACKUP_DATABASE_URL", None)
    environment.pop("QS_RUNTIME_DB_URL", None)
    environment.pop("QS_PRIVILEGED_COMMAND", None)
    environment.pop("DATABASE_URL", None)
    python_paths = [
        str(settings_directory),
        str(base_dir),
        str(_MODULE_ROOT),
        str(_MODULE_ROOT / "src"),
        str(_REPO_ROOT),
    ]
    existing_python_path = environment.get("PYTHONPATH", "")
    if existing_python_path:
        python_paths.append(existing_python_path)
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    return environment


def _run_django(
    arguments: list[str],
    *,
    environment: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed argv list in a test
        [sys.executable, "-m", "django", *arguments],
        cwd=_MODULE_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )


def _seed_project_note(database_url: str, *, title: str) -> None:
    connection = psycopg2.connect(database_url)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO projectapp_projectnote (title) VALUES (%s)",
                (title,),
            )
    finally:
        connection.close()


def _project_note_titles(database_url: str) -> list[str]:
    connection = psycopg2.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT title FROM projectapp_projectnote ORDER BY id")
            return [str(row[0]) for row in cursor.fetchall()]
    finally:
        connection.close()


def _drop_project_table(database_url: str) -> None:
    connection = psycopg2.connect(database_url)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute("DROP TABLE projectapp_projectnote")
    finally:
        connection.close()


def _table_exists(database_url: str, table: str) -> bool:
    connection = psycopg2.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass(%s)", (table,))
            return cursor.fetchone()[0] is not None
    finally:
        connection.close()


def _snapshot_count(database_url: str) -> int:
    connection = psycopg2.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM quickscale_backups_backupsnapshot")
            return int(cursor.fetchone()[0])
    finally:
        connection.close()


def _public_relation_count(database_url: str) -> int:
    """Count application relations in the target's public schema."""
    connection = psycopg2.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM pg_class AS relation "
                "JOIN pg_namespace AS namespace "
                "ON namespace.oid = relation.relnamespace "
                "WHERE namespace.nspname = 'public' "
                "AND relation.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')"
            )
            return int(cursor.fetchone()[0])
    finally:
        connection.close()


def _migration_recorded(database_url: str, app: str, name: str) -> bool:
    connection = psycopg2.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM django_migrations WHERE app = %s AND name = %s",
                (app, name),
            )
            return cursor.fetchone() is not None
    finally:
        connection.close()


def _write_media_files(media_root: Path) -> dict[str, bytes]:
    files = {
        "blog/uploads/hero.png": b"hero-bytes",
        "avatars/user one.png": b"avatar-bytes",
    }
    for relative_path, content in files.items():
        target = media_root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return files


def _read_snapshot_report(created: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    assert created.returncode == 0, created.stdout + created.stderr
    report = json.loads(created.stdout)
    assert report["status"] == "ready"
    return report


def test_drill_restores_database_media_and_project_schema(
    drill_environment: dict[str, Any],
) -> None:
    """Capture then restore the database, media set, and project-owned schema."""
    media_root = drill_environment["media_root"]
    captured_files = _write_media_files(media_root)
    environment = drill_environment["environment"]

    created = _run_django(
        ["quickscale_backups_create", "--json"],
        environment=environment,
    )
    report = _read_snapshot_report(created)
    snapshot_id = str(report["snapshot_id"])
    artifact = report["authoritative_dump"]
    assert artifact["backup_format"] == "pg_dump_custom"

    snapshot_root = Path(artifact["local_path"]).parents[1]
    media_manifest = json.loads(
        (snapshot_root / "media-sync-manifest.json").read_text(encoding="utf-8")
    )
    assert media_manifest["manifest_version"] == 2
    assert media_manifest["capture"]["status"] == "captured"
    assert media_manifest["capture"]["file_count"] == len(captured_files)
    captured_inventory = {
        entry["relative_path"]: entry for entry in media_manifest["inventory"]
    }
    assert set(captured_inventory) == set(captured_files)
    for relative_path in captured_files:
        assert (snapshot_root / "media" / relative_path).read_bytes() == (
            captured_files[relative_path]
        )

    _drop_project_table(drill_environment["database_url"])
    for relative_path in captured_files:
        (media_root / relative_path).unlink()
    assert (
        _table_exists(drill_environment["database_url"], "projectapp_projectnote")
        is False
    )

    restored = _run_django(
        [
            "quickscale_backups_restore",
            str(artifact["artifact_id"]),
            "--confirm",
            artifact["filename"],
        ],
        environment=environment,
    )
    assert restored.returncode == 0, restored.stdout + restored.stderr

    assert _project_note_titles(drill_environment["database_url"]) == ["captured note"]

    synced = _run_django(
        [
            "quickscale_backups_sync_media",
            snapshot_id,
            "--target-runtime-json",
            json.dumps(
                {
                    "QS_STORAGE_BACKEND": "local",
                    "MEDIA_ROOT": str(media_root),
                }
            ),
            "--json",
        ],
        environment=environment,
    )
    assert synced.returncode == 0, synced.stdout + synced.stderr
    sync_report = json.loads(synced.stdout)
    assert sync_report["status"] == "completed"
    assert sync_report["source"] == "snapshot"
    assert sync_report["copied_count"] == len(captured_files)
    for relative_path, content in captured_files.items():
        assert (media_root / relative_path).read_bytes() == content


def test_empty_target_drill_reports_the_restored_capture_window(
    replacement_target_environment: dict[str, Any],
) -> None:
    """A replacement target with no catalog restores and names the restored capture."""
    source_environment = replacement_target_environment["source_environment"]
    target_environment = replacement_target_environment["target_environment"]
    target_url = replacement_target_environment["target_url"]

    report = _read_snapshot_report(
        _run_django(
            ["quickscale_backups_create", "--json"],
            environment=source_environment,
        )
    )
    artifact = report["authoritative_dump"]
    print(
        "RESTORE_DRILL_EVIDENCE",
        json.dumps(
            {
                "drill": "source-lost-empty-target",
                "snapshot_id": report["snapshot_id"],
                "artifact_id": artifact["artifact_id"],
                "filename": artifact["filename"],
                "checksum_sha256": artifact["checksum_sha256"],
                "capture_started_at": artifact["capture_started_at"],
                "target": target_url.rsplit("@", 1)[-1],
                "source": replacement_target_environment["source"],
                "migration_hashes": artifact["migration_hashes"],
            },
            sort_keys=True,
        ),
    )
    assert _snapshot_count(target_url) == 0

    restored = _execute_database_restore_via_adapter(
        report,
        environment=target_environment,
        arguments={
            "allow_restore": True,
            "source_lost_confirmation": replacement_target_environment["source"],
        },
    )

    assert restored.returncode == 0, restored.stdout + restored.stderr
    payload = json.loads(restored.stdout)
    assert payload["status"] == "completed"
    source_lost_warning = next(
        warning
        for warning in payload["warnings"]
        if warning["code"] == "source_lost_purges_not_reapplied"
    )
    assert source_lost_warning["details"]["window_basis"] == "restored_capture"
    assert (
        source_lost_warning["details"]["window_start"]
        == report["authoritative_dump"]["capture_started_at"]
    )
    assert "restored capture" in source_lost_warning["message"]
    assert _snapshot_count(target_url) == 1
    assert _project_note_titles(target_url) == ["captured note"]


def test_source_lost_restore_refuses_a_genuinely_schema_empty_target(
    schema_empty_target_environment: dict[str, Any],
) -> None:
    """A zero-relation replacement target is rejected with no public relations left."""
    source_environment = schema_empty_target_environment["source_environment"]
    target_environment = schema_empty_target_environment["target_environment"]
    target_url = schema_empty_target_environment["target_url"]

    report = _read_snapshot_report(
        _run_django(
            ["quickscale_backups_create", "--json"],
            environment=source_environment,
        )
    )
    assert _public_relation_count(target_url) == 0

    restored = _execute_database_restore_via_adapter(
        report,
        environment=target_environment,
        arguments={
            "allow_restore": True,
            "source_lost_confirmation": schema_empty_target_environment["source"],
        },
    )

    combined = restored.stdout + restored.stderr
    assert restored.returncode != 0, combined
    assert "raw diagnostics are withheld" in combined
    assert _public_relation_count(target_url) == 0


_CAPTURE_ROW_COLUMNS = (
    "filename",
    "checksum_sha256",
    "size_bytes",
    "storage_target",
    "backup_format",
    "restore_scope",
    "database_engine",
    "database_name",
    "database_server_major",
    "dump_client_major",
    "metadata_json",
    "trigger",
)


def _capture_row(database_url: str, artifact_id: int) -> dict[str, Any]:
    """Read one real capture's artifact row from the source catalog."""
    connection = psycopg2.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT "
                + ", ".join(_CAPTURE_ROW_COLUMNS)
                + " FROM quickscale_backups_backupartifact WHERE id = %s",
                (artifact_id,),
            )
            row = cursor.fetchone()
    finally:
        connection.close()
    assert row is not None
    return dict(zip(_CAPTURE_ROW_COLUMNS, row, strict=True))


def _artifact_rows(database_url: str) -> list[tuple[Any, ...]]:
    """Return the catalog's artifact rows for a before/after comparison."""
    connection = psycopg2.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, filename, checksum_sha256, size_bytes, backup_format, "
                "metadata_json::text FROM quickscale_backups_backupartifact "
                "ORDER BY id"
            )
            return [tuple(row) for row in cursor.fetchall()]
    finally:
        connection.close()


def _snapshot_artifact_links(database_url: str) -> list[tuple[str, int | None]]:
    """Return each restored snapshot row and its linked artifact key."""
    connection = psycopg2.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT snapshot_id, authoritative_dump_id "
                "FROM quickscale_backups_backupsnapshot ORDER BY snapshot_id"
            )
            return [(str(row[0]), row[1]) for row in cursor.fetchall()]
    finally:
        connection.close()


def _install_artifact(
    environment: dict[str, str],
    *,
    pk: int,
    row: dict[str, Any],
    archive: Path,
) -> None:
    """Install one trusted artifact row in the target catalog."""
    payload = {**row, "pk": pk, "local_path": str(archive)}
    script = (
        "import json, os; "
        "from quickscale_modules_backups.models import BackupArtifact; "
        "payload = json.loads(os.environ['_QS_DRILL_ARTIFACT']); "
        "BackupArtifact.objects.update_or_create("
        "pk=payload['pk'], defaults={key: payload[key] for key in payload "
        "if key not in {'pk'}}); "
        "print('artifact installed')"
    )
    installed = _run_django(
        ["shell", "-c", script],
        environment={
            **environment,
            "_QS_DRILL_ARTIFACT": json.dumps(payload),
        },
    )
    assert installed.returncode == 0, installed.stdout + installed.stderr


def _restore_capture_via_cli(
    environment: dict[str, str],
    *,
    artifact_id: int,
    confirmation: str,
    source_database: str,
) -> subprocess.CompletedProcess[str]:
    """Run the artifact-backed restore command against the target database."""
    return _run_django(
        [
            "quickscale_backups_restore",
            str(artifact_id),
            "--confirm",
            confirmation,
            "--source-lost",
            source_database,
        ],
        environment=environment,
    )


def test_restore_refuses_an_archive_catalog_identity_collision(
    replacement_target_environment: dict[str, Any],
) -> None:
    """A divergent catalog row at the artifact key refuses before pg_restore."""
    source_url = replacement_target_environment["source_url"]
    target_url = replacement_target_environment["target_url"]
    source_environment = replacement_target_environment["source_environment"]
    target_environment = replacement_target_environment["target_environment"]
    source_database = replacement_target_environment["source"]

    first = _read_snapshot_report(
        _run_django(
            ["quickscale_backups_create", "--json"],
            environment=source_environment,
        )
    )
    second = _read_snapshot_report(
        _run_django(
            ["quickscale_backups_create", "--json"],
            environment=source_environment,
        )
    )
    first_row = _capture_row(
        source_url,
        int(first["authoritative_dump"]["artifact_id"]),
    )
    second_row = _capture_row(
        source_url,
        int(second["authoritative_dump"]["artifact_id"]),
    )
    second_archive = Path(second["authoritative_dump"]["local_path"])
    assert first_row["filename"] != second_row["filename"]

    _seed_project_note(target_url, title="target-only note")
    _install_artifact(
        target_environment,
        pk=1,
        row=second_row,
        archive=second_archive,
    )
    before_rows = _artifact_rows(target_url)
    before_notes = _project_note_titles(target_url)

    refused = _restore_capture_via_cli(
        target_environment,
        artifact_id=1,
        confirmation=second_row["filename"],
        source_database=source_database,
    )

    assert refused.returncode != 0
    output = refused.stdout + refused.stderr
    assert "different capture" in output
    assert "unrelated catalog row" in output
    assert _artifact_rows(target_url) == before_rows
    assert _project_note_titles(target_url) == before_notes

    first_archive = Path(first["authoritative_dump"]["local_path"])
    _install_artifact(
        target_environment,
        pk=1,
        row=first_row,
        archive=first_archive,
    )
    matched_retry = _restore_capture_via_cli(
        target_environment,
        artifact_id=1,
        confirmation=first_row["filename"],
        source_database=source_database,
    )

    assert matched_retry.returncode == 0, matched_retry.stdout + matched_retry.stderr
    assert _project_note_titles(target_url) == ["captured note"]
    matched_rows = _artifact_rows(target_url)
    assert [row[1] for row in matched_rows] == [first_row["filename"]]
    matched_links = _snapshot_artifact_links(target_url)
    assert len(matched_links) == 1
    assert matched_links[0][0] == first["snapshot_id"]
    assert matched_links[0][1] == matched_rows[0][0]

    repeated = _restore_capture_via_cli(
        target_environment,
        artifact_id=1,
        confirmation=first_row["filename"],
        source_database=source_database,
    )

    assert repeated.returncode == 0, repeated.stdout + repeated.stderr
    repeated_rows = _artifact_rows(target_url)
    assert [row[1] for row in repeated_rows] == [first_row["filename"]]
    repeated_links = _snapshot_artifact_links(target_url)
    assert len(repeated_links) == 1
    assert repeated_links[0][0] == first["snapshot_id"]
    assert repeated_links[0][1] == repeated_rows[0][0]

    third = _read_snapshot_report(
        _run_django(
            ["quickscale_backups_create", "--json"],
            environment=source_environment,
        )
    )
    third_row = _capture_row(
        source_url,
        int(third["authoritative_dump"]["artifact_id"]),
    )
    third_archive = Path(third["authoritative_dump"]["local_path"])
    _install_artifact(
        target_environment,
        pk=3,
        row=third_row,
        archive=third_archive,
    )
    inserted = _restore_capture_via_cli(
        target_environment,
        artifact_id=3,
        confirmation=third_row["filename"],
        source_database=source_database,
    )

    assert inserted.returncode == 0, inserted.stdout + inserted.stderr
    final_rows = _artifact_rows(target_url)
    assert {row[0] for row in final_rows} == {1, 2, 3}
    assert third_row["filename"] in {row[1] for row in final_rows}


def test_capture_refuses_an_unapplied_project_migration(
    drill_environment: dict[str, Any],
) -> None:
    """An installed but unapplied migration blocks capture before the dump."""
    environment = drill_environment["environment"]

    unapplied = _run_django(
        ["migrate", "projectapp", "0001"],
        environment=environment,
    )
    assert unapplied.returncode == 0, unapplied.stdout + unapplied.stderr

    refused = _run_django(
        ["quickscale_backups_create", "--json"],
        environment=environment,
    )
    assert refused.returncode != 0
    refusal_output = refused.stdout + refused.stderr
    assert "unapplied migrations" in refusal_output
    assert "projectapp.0002_projectnote_body" in refusal_output
    assert "quickscale manage migrate" in refusal_output
    snapshots_directory = drill_environment["backup_directory"] / "snapshots"
    assert not snapshots_directory.exists() or not any(snapshots_directory.iterdir())

    applied = _run_django(
        ["migrate", "projectapp", "0002"],
        environment=environment,
    )
    assert applied.returncode == 0, applied.stdout + applied.stderr

    created = _run_django(
        ["quickscale_backups_create", "--json"],
        environment=environment,
    )
    report = _read_snapshot_report(created)
    assert report["status"] == "ready"


def test_capture_resolves_a_squashed_replacement_migration(
    drill_environment: dict[str, Any],
) -> None:
    """A squash is judged at its graph position, not by its file name."""
    environment = drill_environment["environment"]
    squash_migration = (
        drill_environment["base_dir"]
        / "squashapp"
        / "migrations"
        / "0003_squashed_0001_0002.py"
    )

    unapplied = _run_django(
        ["migrate", "squashapp", "0001"],
        environment=environment,
    )
    assert unapplied.returncode == 0, unapplied.stdout + unapplied.stderr
    squash_migration.write_text(_SQUASH_MIGRATION, encoding="utf-8")

    refused = _run_django(
        ["quickscale_backups_create", "--json"],
        environment=environment,
    )
    assert refused.returncode != 0
    refusal_output = refused.stdout + refused.stderr
    assert "unapplied migrations" in refusal_output
    assert "squashapp.0002_add_body" in refusal_output

    # Reapply the replaced migration without the squash file so the recorder
    # cannot learn about the squash, then install the squash and capture.  The
    # real loader marks an unrecorded squash applied when every replaced
    # migration is already applied.
    squash_migration.unlink()
    applied = _run_django(
        ["migrate", "squashapp", "0002"],
        environment=environment,
    )
    assert applied.returncode == 0, applied.stdout + applied.stderr
    squash_migration.write_text(_SQUASH_MIGRATION, encoding="utf-8")
    assert (
        _migration_recorded(
            drill_environment["database_url"],
            "squashapp",
            "0003_squashed_0001_0002",
        )
        is False
    )

    created = _run_django(
        ["quickscale_backups_create", "--json"],
        environment=environment,
    )
    report = _read_snapshot_report(created)
    assert report["status"] == "ready"


def test_aborted_restore_leaves_the_target_database_unchanged(
    two_scratch_databases: dict[str, str],
    tmp_path: Path,
) -> None:
    """A restore that fails mid-transaction leaves no partially restored tables."""
    source_url = two_scratch_databases["source_url"]
    target_url = two_scratch_databases["target_url"]

    source = psycopg2.connect(source_url)
    source.autocommit = True
    try:
        with source.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE restore_probe_early (id integer PRIMARY KEY, "
                "payload text NOT NULL)"
            )
            cursor.execute("INSERT INTO restore_probe_early VALUES (1, 'captured')")
            cursor.execute("CREATE TABLE restore_probe_marker (id integer PRIMARY KEY)")
    finally:
        source.close()

    dump_path = tmp_path / "restore-drill.dump"
    dumped = subprocess.run(  # noqa: S603 - fixed argv list in a test
        [
            "pg_dump",
            "--format=c",
            "--file",
            str(dump_path),
            source_url,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert dumped.returncode == 0, dumped.stderr

    target = psycopg2.connect(target_url)
    target.autocommit = True
    try:
        with target.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE pre_restore_sentinel (id integer PRIMARY KEY, "
                "payload text NOT NULL)"
            )
            cursor.execute("INSERT INTO pre_restore_sentinel VALUES (1, 'untouched')")
            cursor.execute(
                "CREATE FUNCTION qs_fail_restore() RETURNS event_trigger "
                "LANGUAGE plpgsql AS $$ "
                "DECLARE command record; "
                "BEGIN "
                "FOR command IN SELECT * FROM pg_event_trigger_ddl_commands() LOOP "
                "IF command.command_tag = 'CREATE TABLE' "
                "AND command.object_identity LIKE '%restore_probe_marker%' THEN "
                "RAISE EXCEPTION 'simulated restore failure'; "
                "END IF; "
                "END LOOP; "
                "END; "
                "$$"
            )
            cursor.execute(
                "CREATE EVENT TRIGGER qs_fail_restore ON ddl_command_end "
                "EXECUTE FUNCTION qs_fail_restore()"
            )
    finally:
        target.close()

    command, command_environment = _build_pg_restore_command(
        dump_path,
        _restore_connection_settings(two_scratch_databases["target"]),
    )
    restored = subprocess.run(  # noqa: S603 - fixed argv list in a test
        command,
        env={**os.environ, **(command_environment or {})},
        capture_output=True,
        text=True,
        check=False,
    )

    assert "--single-transaction" in command
    assert restored.returncode != 0
    assert "simulated restore failure" in restored.stderr
    assert _table_exists(target_url, "restore_probe_early") is False
    assert _table_exists(target_url, "restore_probe_marker") is False
    connection = psycopg2.connect(target_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT payload FROM pre_restore_sentinel")
            assert cursor.fetchall() == [("untouched",)]
    finally:
        connection.close()


def test_killed_restore_rolls_back_the_target_database(
    two_scratch_databases: dict[str, str],
    tmp_path: Path,
) -> None:
    """A SIGKILLed pg_restore leaves the target's previous state intact."""
    source_url = two_scratch_databases["source_url"]
    target_url = two_scratch_databases["target_url"]
    target_name = two_scratch_databases["target"]

    source = psycopg2.connect(source_url)
    source.autocommit = True
    try:
        with source.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE restore_probe_early (id integer PRIMARY KEY, "
                "payload text NOT NULL)"
            )
            cursor.execute("INSERT INTO restore_probe_early VALUES (1, 'captured')")
            cursor.execute("CREATE TABLE restore_probe_marker (id integer PRIMARY KEY)")
    finally:
        source.close()

    dump_path = tmp_path / "restore-kill-drill.dump"
    dumped = subprocess.run(  # noqa: S603 - fixed argv list in a test
        ["pg_dump", "--format=c", "--file", str(dump_path), source_url],
        capture_output=True,
        text=True,
        check=False,
    )
    assert dumped.returncode == 0, dumped.stderr

    target = psycopg2.connect(target_url)
    target.autocommit = True
    try:
        with target.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE pre_restore_sentinel (id integer PRIMARY KEY, "
                "payload text NOT NULL)"
            )
            cursor.execute("INSERT INTO pre_restore_sentinel VALUES (1, 'untouched')")
            cursor.execute(
                "CREATE FUNCTION qs_slow_restore() RETURNS event_trigger "
                "LANGUAGE plpgsql AS $$ "
                "DECLARE command record; "
                "BEGIN "
                "FOR command IN SELECT * FROM pg_event_trigger_ddl_commands() LOOP "
                "IF command.command_tag = 'CREATE TABLE' "
                "AND command.object_identity LIKE '%restore_probe_marker%' THEN "
                "PERFORM pg_sleep(5); "
                "END IF; "
                "END LOOP; "
                "END; "
                "$$"
            )
            cursor.execute(
                "CREATE EVENT TRIGGER qs_slow_restore ON ddl_command_end "
                "EXECUTE FUNCTION qs_slow_restore()"
            )
    finally:
        target.close()

    command, command_environment = _build_pg_restore_command(
        dump_path,
        _restore_connection_settings(target_name),
    )
    environment = {
        **os.environ,
        **(command_environment or {}),
        "PGAPPNAME": "qs-kill-drill",
    }
    restore = subprocess.Popen(  # noqa: S603 - fixed argv list in a test
        command,
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_for_sleeping_restore(target_name)
        restore.kill()
    finally:
        restore.wait(timeout=30)

    assert restore.returncode != 0
    _wait_until_table_missing(target_url, "restore_probe_early")
    assert _table_exists(target_url, "restore_probe_early") is False
    assert _table_exists(target_url, "restore_probe_marker") is False
    connection = psycopg2.connect(target_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT payload FROM pre_restore_sentinel")
            assert cursor.fetchall() == [("untouched",)]
    finally:
        connection.close()


def _wait_for_sleeping_restore(database: str) -> None:
    """Wait until the restore backend is inside the marker trigger's sleep."""
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        connection = _admin_connection("postgres")
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT 1 FROM pg_stat_activity "
                    "WHERE datname = %s AND application_name = %s "
                    "AND wait_event = 'PgSleep'",
                    (database, "qs-kill-drill"),
                )
                if cursor.fetchone() is not None:
                    return
        finally:
            connection.close()
        time.sleep(0.05)
    raise AssertionError("the restore never reached the sleep marker")


def _wait_until_table_missing(database_url: str, table: str) -> None:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if _table_exists(database_url, table) is False:
            return
        time.sleep(0.1)
    raise AssertionError(f"table '{table}' survived the killed restore")


def _forward_restore_report(environment: dict[str, str]) -> dict[str, Any]:
    created = _run_django(
        ["quickscale_backups_create", "--json"],
        environment=environment,
    )
    return _read_snapshot_report(created)


def _execute_database_restore_via_adapter(
    report: dict[str, Any],
    *,
    environment: dict[str, str],
    arguments: dict[str, Any] | None = None,
) -> subprocess.CompletedProcess[str]:
    payload: dict[str, Any] = {"snapshot_report": report}
    if arguments:
        payload.update(arguments)
    return _run_django(
        [
            "quickscale_backups_dr_adapter_call",
            "execute_database_restore",
            "--args-json",
            json.dumps(payload),
        ],
        environment=environment,
    )


def test_forward_restore_migrates_under_privileged_role_then_checks_serving_role(
    forward_restore_environment: dict[str, Any],
) -> None:
    """Restore a 0001 snapshot, apply 0002 as the privileged role, then check."""
    environment = forward_restore_environment["environment"]
    database_url = forward_restore_environment["database_url"]
    runtime_url = forward_restore_environment["runtime_url"]
    runtime_role = forward_restore_environment["runtime_role"]

    report = _forward_restore_report(environment)
    forward_restore_environment["migration_0002_path"].write_text(
        _FORWARD_PROJECT_MIGRATION_0002,
        encoding="utf-8",
    )

    restored = _execute_database_restore_via_adapter(report, environment=environment)
    assert restored.returncode == 0, restored.stdout + restored.stderr
    payload = json.loads(restored.stdout)
    assert payload["status"] == "completed"
    assert payload["migrate_message"] == "Post-restore forward migration completed."
    assert payload["check_message"]

    check_roles = (
        forward_restore_environment["check_role_file"]
        .read_text(encoding="utf-8")
        .splitlines()
    )
    assert check_roles
    assert check_roles[-1] == f"{runtime_role}|False|False"
    assert any(line.startswith("postgres|True|") for line in check_roles)

    connection = psycopg2.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'projectapp_projectnote'"
            )
            assert "body" in {row[0] for row in cursor.fetchall()}
            cursor.execute(
                "SELECT relowner::regrole::text FROM pg_class "
                "WHERE relname = 'projectapp_projectnote'"
            )
            owner = cursor.fetchone()[0]
            cursor.execute(
                "SELECT 1 FROM django_migrations "
                "WHERE app = 'projectapp' AND name = '0002_projectnote_body'"
            )
            assert cursor.fetchone() is not None
    finally:
        connection.close()
    assert owner == "postgres"

    runtime_connection = psycopg2.connect(runtime_url)
    runtime_connection.autocommit = True
    try:
        with runtime_connection.cursor() as cursor:
            cursor.execute(
                "SELECT current_user, role.rolsuper, role.rolbypassrls "
                "FROM pg_roles AS role WHERE role.rolname = current_user"
            )
            current_user, is_superuser, can_bypass_rls = cursor.fetchone()
            assert str(current_user) == runtime_role
            assert is_superuser is False
            assert can_bypass_rls is False
            with pytest.raises(psycopg2.errors.InsufficientPrivilege):
                cursor.execute(
                    "ALTER TABLE projectapp_projectnote ADD COLUMN forbidden integer"
                )
    finally:
        runtime_connection.close()

    linked_pk, linked_filename, linked_checksum = _snapshot_dump_link(
        database_url, str(report["snapshot_id"])
    )
    assert linked_pk is not None
    assert linked_filename == report["authoritative_dump"]["filename"]
    assert linked_checksum == report["authoritative_dump"]["checksum_sha256"]

    appended = _record_verification_via_adapter(
        snapshot_id=str(report["snapshot_id"]),
        environment=environment,
        payload={
            "status": "completed",
            "snapshot_id": str(report["snapshot_id"]),
            "route": "local-to-railway-develop",
            "source": {
                "environment": "local",
                "service": None,
                "railway_environment": None,
                "endpoint": None,
            },
            "target": {
                "environment": "railway-develop",
                "service": "drill-target",
                "railway_environment": "develop",
                "endpoint": {
                    "project_id": "drill-project",
                    "service_id": "drill-service",
                    "environment_id": "drill-environment",
                },
            },
            "database": {"status": "completed"},
            "media": {"status": "skipped"},
            "env_vars": {"status": "skipped"},
        },
    )
    assert appended.returncode == 0, appended.stdout + appended.stderr
    verification_report = json.loads(appended.stdout)
    verification_payload = verification_report["sidecar_payloads"][
        "promotion-verification.json"
    ]
    assert len(verification_payload["reports"]) == 1
    assert verification_payload["reports"][0]["phase"] == "execute"

    # The stored receipt is identity-valid for a reachable routed CLI
    # context (explicit target service/environment selectors plus the
    # resolved endpoint identity): proving it here is what lets a later
    # resume skip the completed replacement without re-dispatching it.
    from unittest.mock import patch as _mock_patch

    from quickscale_cli.commands import _dr_context as cli_dr_context
    from quickscale_cli.commands import _dr_report as cli_dr_report
    from quickscale_cli.commands import dr_commands as cli_dr_commands
    from quickscale_core.utils.project_identity import ProjectIdentity

    latest_record = verification_payload["reports"][0]
    routed_context = cli_dr_context.DisasterRecoveryContext(
        route=cli_dr_context._DR_ROUTES["local-to-railway-develop"],
        identity=ProjectIdentity(slug="drill", package="drill"),
        source_service=None,
        target_service="drill-target",
        source_railway_environment=None,
        target_railway_environment="develop",
        source_runtime_variables={},
        target_runtime_variables={},
        source_endpoint=None,
        target_endpoint={
            "project_id": "drill-project",
            "service_id": "drill-service",
            "environment_id": "drill-environment",
        },
    )
    cli_dr_report._require_execute_record_identity(
        routed_context,
        latest_record,
        snapshot_id=str(report["snapshot_id"]),
    )
    assert (
        cli_dr_report._resolve_execute_surface_selection(
            latest_execute_record=latest_record,
            database=False,
            media=False,
            env_vars=False,
            resume=True,
        )
        == ()
    )
    resume_payload = cli_dr_report._latest_execute_surface_payloads(latest_record)
    with _mock_patch.object(
        cli_dr_commands,
        "_execute_one_surface",
        side_effect=AssertionError("database replacement dispatched on resume"),
    ):
        dispatch_failure = cli_dr_commands._execute_selected_surfaces(
            routed_context,
            snapshot_id=str(report["snapshot_id"]),
            snapshot_report={},
            selected_surfaces=("database",),
            latest_execute_record=latest_record,
            env_sync_plan={},
            resume=True,
            execute_payload=dict(resume_payload),
            source_lost_confirmation=None,
        )
    assert dispatch_failure is False

    serving_check = _run_django(
        [
            "shell",
            "-c",
            (
                "from django.db import connection; "
                "cursor = connection.cursor(); "
                "cursor.execute('SELECT current_user, role.rolsuper, role.rolbypassrls "
                "FROM pg_roles AS role WHERE role.rolname = current_user'); "
                "row = cursor.fetchone(); "
                "print('QS_RUNTIME_ROLE=' + '|'.join(str(value) for value in row))"
            ),
        ],
        environment=environment,
    )
    assert serving_check.returncode == 0, serving_check.stdout + serving_check.stderr
    assert f"QS_RUNTIME_ROLE={runtime_role}|False|False" in serving_check.stdout


def _record_verification_via_adapter(
    *,
    snapshot_id: str,
    environment: dict[str, str],
    payload: dict[str, Any],
    status: str = "completed",
) -> subprocess.CompletedProcess[str]:
    return _run_django(
        [
            "quickscale_backups_dr_adapter_call",
            "record_verification",
            "--args-json",
            json.dumps(
                {
                    "snapshot_id": snapshot_id,
                    "route": "local-to-railway-develop",
                    "phase": "execute",
                    "status": status,
                    "payload": payload,
                }
            ),
        ],
        environment=environment,
    )


def _snapshot_dump_link(
    database_url: str, snapshot_id: str
) -> tuple[int | None, str | None, str | None]:
    """Return (dump pk, filename, checksum) for one restored snapshot row."""
    connection = psycopg2.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT s.authoritative_dump_id, a.filename, a.checksum_sha256 "
                "FROM quickscale_backups_backupsnapshot s "
                "LEFT JOIN quickscale_backups_backupartifact a "
                "ON a.id = s.authoritative_dump_id "
                "WHERE s.snapshot_id = %s",
                (snapshot_id,),
            )
            row = cursor.fetchone()
            assert row is not None
            return row[0], row[1], row[2]
    finally:
        connection.close()


_FAIL_RELINK_SITECUSTOMIZE = """\
import os

if os.environ.get("_QS_DRILL_FAIL_RELINK"):
    from quickscale_core.dr_engine import _restore
    from quickscale_core.dr_engine._errors import BackupError

    def _fail_relink(*_args: object, **_kwargs: object) -> None:
        raise BackupError("simulated checked relink failure")

    _restore._persist_restore_artifact_metadata = _fail_relink
"""


def _with_fail_relink_site(
    environment: dict[str, str], tmp_path: Path
) -> dict[str, str]:
    directory = tmp_path / "fail-relink-site"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "sitecustomize.py").write_text(
        _FAIL_RELINK_SITECUSTOMIZE, encoding="utf-8"
    )
    child = dict(environment)
    python_paths = [str(directory)]
    if child.get("PYTHONPATH"):
        python_paths.append(child["PYTHONPATH"])
    child["PYTHONPATH"] = os.pathsep.join(python_paths)
    child["_QS_DRILL_FAIL_RELINK"] = "1"
    return child


def test_routed_restore_relink_failure_reports_completed_and_stops_for_reconciliation(
    drill_environment: dict[str, Any],
    tmp_path: Path,
) -> None:
    """A failed checked relink after replacement is completed-with-warning evidence.

    The routed adapter restore replaces the database, then the injected
    relink failure must surface as a completed restore carrying
    ``restore_relink_failed`` (never a retryable failure): the captured
    data is back, the snapshot stays present but unlinked, the
    verification append refuses with manual-reconciliation guidance,
    and a repeat execute refuses instead of blindly replacing again.
    """
    environment = drill_environment["environment"]
    database_url = drill_environment["database_url"]

    created = _run_django(
        ["quickscale_backups_create", "--json"], environment=environment
    )
    report = _read_snapshot_report(created)
    snapshot_id = str(report["snapshot_id"])
    _seed_project_note(database_url, title="post-capture note")
    pinned = _run_django(
        [
            "quickscale_backups_pin",
            snapshot_id,
            "--hours",
            "24",
            "--reason",
            "relink drill rollback point",
            "--json",
        ],
        environment=environment,
    )
    assert pinned.returncode == 0, pinned.stdout + pinned.stderr
    assert json.loads(pinned.stdout)["rollback_pin"]["active"] is True

    restored = _execute_database_restore_via_adapter(
        report,
        environment=_with_fail_relink_site(environment, tmp_path),
    )

    assert restored.returncode == 0, restored.stdout + restored.stderr
    payload = json.loads(restored.stdout)
    assert payload["status"] == "completed"
    warning_codes = [warning["code"] for warning in payload["warnings"]]
    assert "restore_relink_failed" in warning_codes
    relink_warning = next(
        warning
        for warning in payload["warnings"]
        if warning["code"] == "restore_relink_failed"
    )
    assert "Do not re-run the restore." in relink_warning["message"]
    assert "quickscale_orgs_reconcile_restore" in relink_warning["message"]
    assert _project_note_titles(database_url) == ["captured note"]
    dump_pk, _filename, _checksum = _snapshot_dump_link(database_url, snapshot_id)
    assert dump_pk is None
    pin_connection = psycopg2.connect(database_url)
    try:
        with pin_connection.cursor() as cursor:
            cursor.execute(
                "SELECT rollback_pin_expires_at IS NOT NULL "
                "FROM quickscale_backups_backupsnapshot WHERE snapshot_id = %s",
                (snapshot_id,),
            )
            assert cursor.fetchone()[0] is True
    finally:
        pin_connection.close()

    append = _record_verification_via_adapter(
        snapshot_id=snapshot_id,
        environment=environment,
        payload={"status": "completed"},
    )
    assert append.returncode != 0
    append_output = append.stdout + append.stderr
    assert "does not have an authoritative dump" in append_output or (
        "has not produced a database dump yet" in append_output
    )
    assert "quickscale_orgs_reconcile_restore" in append_output

    repeated = _execute_database_restore_via_adapter(report, environment=environment)
    assert repeated.returncode != 0
    assert _project_note_titles(database_url) == ["captured note"]


_FAIL_CHECK_SITECUSTOMIZE = """\
import os

if os.environ.get("_QS_DRILL_FAIL_CHECK"):
    from quickscale_core.dr_engine import adapter as _adapter
    from quickscale_core.dr_engine.primitives import BackupStageError

    def _fail_check(*_args: object, **_kwargs: object) -> str:
        raise BackupStageError("simulated post-restore check failure")

    _adapter._run_post_restore_check = _fail_check
"""

_PAUSE_RELINK_SITECUSTOMIZE = """\
import os
import time
from pathlib import Path

_marker = os.environ.get("_QS_DRILL_PAUSE_RELINK_MARKER", "")
if _marker:
    from quickscale_core.dr_engine import _restore

    def _paused_persist(*_args: object, **_kwargs: object) -> None:
        Path(_marker).write_text("paused", encoding="utf-8")
        time.sleep(120)

    _restore._persist_restore_artifact_metadata = _paused_persist
"""


def _with_sitecustomize_source(
    environment: dict[str, str],
    tmp_path: Path,
    *,
    tag: str,
    source: str,
    extra_env: dict[str, str],
) -> dict[str, str]:
    directory = tmp_path / f"sitecustomize-{tag}"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "sitecustomize.py").write_text(source, encoding="utf-8")
    child = dict(environment)
    python_paths = [str(directory)]
    if child.get("PYTHONPATH"):
        python_paths.append(child["PYTHONPATH"])
    child["PYTHONPATH"] = os.pathsep.join(python_paths)
    child.update(extra_env)
    return child


def test_routed_restore_post_check_failure_keeps_completed_receipt(
    drill_environment: dict[str, Any],
    tmp_path: Path,
) -> None:
    """A failed post-restore check keeps the completed surface and receipt.

    The replacement and relink complete, the injected system check
    fails, and the routed payload stays completed with a
    ``post_restore_check_failed`` warning; the verification append
    then records exactly one readable completion.
    """
    environment = drill_environment["environment"]
    database_url = drill_environment["database_url"]

    created = _run_django(
        ["quickscale_backups_create", "--json"], environment=environment
    )
    report = _read_snapshot_report(created)
    _seed_project_note(database_url, title="post-capture note")

    restored = _execute_database_restore_via_adapter(
        report,
        environment=_with_sitecustomize_source(
            environment,
            tmp_path,
            tag="fail-check",
            source=_FAIL_CHECK_SITECUSTOMIZE,
            extra_env={"_QS_DRILL_FAIL_CHECK": "1"},
        ),
    )

    assert restored.returncode == 0, restored.stdout + restored.stderr
    payload = json.loads(restored.stdout)
    assert payload["status"] == "completed"
    assert "post_restore_check_failed" in [
        warning["code"] for warning in payload["warnings"]
    ]
    assert _project_note_titles(database_url) == ["captured note"]
    dump_pk, _filename, _checksum = _snapshot_dump_link(
        database_url, str(report["snapshot_id"])
    )
    assert dump_pk is not None

    # Assemble the execute receipt the CLI would store for this real
    # adapter result: aggregate partial, database surface completed
    # carrying the check warning.
    execute_payload = {
        "status": "partial",
        "snapshot_id": str(report["snapshot_id"]),
        "route": "local-to-railway-develop",
        "source": {
            "environment": "local",
            "service": None,
            "railway_environment": None,
            "endpoint": None,
        },
        "target": {
            "environment": "railway-develop",
            "service": "drill-target",
            "railway_environment": "develop",
            "endpoint": {
                "project_id": "drill-project",
                "service_id": "drill-service",
                "environment_id": "drill-environment",
            },
        },
        "database": payload,
        "media": {"status": "skipped"},
        "env_vars": {"status": "skipped"},
    }
    appended = _record_verification_via_adapter(
        snapshot_id=str(report["snapshot_id"]),
        environment=environment,
        payload=execute_payload,
        status="partial",
    )
    assert appended.returncode == 0, appended.stdout + appended.stderr
    verification_report = json.loads(appended.stdout)
    verification_payload = verification_report["sidecar_payloads"][
        "promotion-verification.json"
    ]
    assert len(verification_payload["reports"]) == 1
    stored_record = verification_payload["reports"][0]
    assert stored_record["status"] == "partial"
    assert stored_record["payload"]["status"] == "partial"
    stored_database = stored_record["payload"]["database"]
    assert stored_database["status"] == "completed"
    assert "post_restore_check_failed" in [
        warning["code"] for warning in stored_database["warnings"]
    ]

    from quickscale_cli.commands import _dr_report as cli_dr_report

    assert (
        cli_dr_report._resolve_execute_surface_selection(
            latest_execute_record=stored_record,
            database=False,
            media=False,
            env_vars=False,
            resume=True,
        )
        == ()
    )


_FAIL_APPEND_SITECUSTOMIZE = """\
import os

if os.environ.get("_QS_DRILL_FAIL_APPEND"):
    from quickscale_core.dr_engine import _sidecar
    from quickscale_core.dr_engine._errors import BackupError

    def _fail_append(*_args: object, **_kwargs: object) -> None:
        raise BackupError("simulated verification append failure")

    _sidecar._persist_snapshot_sidecar_payload = _fail_append
"""


def test_routed_restore_append_failure_after_relink_leaves_stale_receipt(
    drill_environment: dict[str, Any],
    tmp_path: Path,
) -> None:
    """A failed append after a proved relink leaves only the stale receipt.

    An earlier real receipt stands latest after the failing append;
    the linked restored dump's timestamp proves that receipt predates
    the replacement, so resume refuses it instead of replacing again.
    """
    environment = drill_environment["environment"]
    database_url = drill_environment["database_url"]

    created = _run_django(
        ["quickscale_backups_create", "--json"], environment=environment
    )
    report = _read_snapshot_report(created)
    snapshot_id = str(report["snapshot_id"])

    prior = _record_verification_via_adapter(
        snapshot_id=snapshot_id,
        environment=environment,
        payload={
            "status": "failed",
            "database": {"status": "failed", "error": "earlier attempt"},
        },
        status="failed",
    )
    assert prior.returncode == 0, prior.stdout + prior.stderr

    restored = _execute_database_restore_via_adapter(report, environment=environment)
    assert restored.returncode == 0, restored.stdout + restored.stderr
    dump_pk, _filename, _checksum = _snapshot_dump_link(database_url, snapshot_id)
    assert dump_pk is not None

    failed_append = _record_verification_via_adapter(
        snapshot_id=snapshot_id,
        environment=_with_sitecustomize_source(
            environment,
            tmp_path,
            tag="fail-append",
            source=_FAIL_APPEND_SITECUSTOMIZE,
            extra_env={"_QS_DRILL_FAIL_APPEND": "1"},
        ),
        payload={"status": "completed"},
    )
    assert failed_append.returncode != 0

    fetched = _run_django(
        [
            "quickscale_backups_dr_adapter_call",
            "fetch_snapshot_report",
            "--args-json",
            json.dumps(
                {
                    "snapshot_id": snapshot_id,
                    "sidecar_payloads": ["promotion-verification.json"],
                }
            ),
        ],
        environment=environment,
    )
    assert fetched.returncode == 0, fetched.stdout + fetched.stderr
    fresh_report = json.loads(fetched.stdout)
    verification_payload = fresh_report["sidecar_payloads"][
        "promotion-verification.json"
    ]
    assert len(verification_payload["reports"]) == 1

    from quickscale_cli.commands import _dr_report as cli_dr_report

    latest_record = cli_dr_report._latest_route_phase_record(
        fresh_report,
        route="local-to-railway-develop",
        phase="execute",
    )
    assert latest_record is not None
    assert cli_dr_report._stale_database_receipt(latest_record, fresh_report) is True


def test_routed_restore_killed_at_relink_stops_for_reconciliation(
    drill_environment: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Killing the routed restore after replacement leaves manual evidence.

    The child is paused inside the checked relink (after pg_restore
    and replay finalization), then killed: the captured data is back,
    the snapshot stays present but unlinked, the verification append
    refuses with reconciliation guidance, and a repeat execute refuses
    instead of replacing again.
    """
    environment = drill_environment["environment"]
    database_url = drill_environment["database_url"]
    marker = tmp_path / "relink-paused.marker"
    pause_environment = _with_sitecustomize_source(
        environment,
        tmp_path,
        tag="pause-relink",
        source=_PAUSE_RELINK_SITECUSTOMIZE,
        extra_env={"_QS_DRILL_PAUSE_RELINK_MARKER": str(marker)},
    )

    created = _run_django(
        ["quickscale_backups_create", "--json"], environment=environment
    )
    report = _read_snapshot_report(created)
    snapshot_id = str(report["snapshot_id"])
    _seed_project_note(database_url, title="post-capture note")

    process = subprocess.Popen(  # noqa: S603 - fixed argv list in a test
        [
            sys.executable,
            "-m",
            "django",
            "quickscale_backups_dr_adapter_call",
            "execute_database_restore",
            "--args-json",
            json.dumps({"snapshot_report": report}),
        ],
        cwd=_MODULE_ROOT,
        env=pause_environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 120
        while not marker.exists():
            if process.poll() is not None:
                stdout, stderr = process.communicate()
                raise AssertionError(
                    "restore exited before the relink pause: "
                    f"rc={process.returncode} {stdout} {stderr}"
                )
            if time.monotonic() >= deadline:
                raise AssertionError("restore never reached the relink pause")
            time.sleep(0.1)
        process.kill()
        process.wait(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=30)

    assert _project_note_titles(database_url) == ["captured note"]
    dump_pk, _filename, _checksum = _snapshot_dump_link(database_url, snapshot_id)
    assert dump_pk is None

    append = _record_verification_via_adapter(
        snapshot_id=snapshot_id,
        environment=environment,
        payload={"status": "completed"},
    )
    assert append.returncode != 0
    append_output = append.stdout + append.stderr
    assert "quickscale_orgs_reconcile_restore" in append_output

    repeated = _execute_database_restore_via_adapter(report, environment=environment)
    assert repeated.returncode != 0
    assert _project_note_titles(database_url) == ["captured note"]


def test_routed_restore_replays_recorded_purge_in_disposable_drill(
    maintenance_drill_environment: dict[str, Any],
) -> None:
    """A routed restore re-applies a purge recorded after its recovery point.

    The organization exists in the capture; purging it afterwards
    records history only in the live catalog.  The routed adapter
    restore rewinds to the capture (organization present again), then
    purge replay removes it and finalizes the attempt evidence, and
    one verification append records the completion.
    """
    environment = maintenance_drill_environment["environment"]
    database_url = maintenance_drill_environment["database_url"]
    privileged = _privileged_environment(environment)

    seeded = _run_django(
        [
            "shell",
            "-c",
            "from quickscale_modules_orgs.models import Organization; "
            "org = Organization.objects.create(name='Replay Org', slug='replay-org'); "
            "print(org.pk)",
        ],
        environment=privileged,
    )
    assert seeded.returncode == 0, seeded.stdout + seeded.stderr
    organization_id = seeded.stdout.strip().splitlines()[-1].strip()

    report = _maintenance_capture(environment)

    purged = _run_django(
        [
            "quickscale_orgs_purge_organization",
            "--organization-id",
            organization_id,
            "--confirm",
            organization_id,
        ],
        environment=privileged,
    )
    assert purged.returncode == 0, purged.stdout + purged.stderr

    restored = _execute_database_restore_via_adapter(report, environment=environment)
    assert restored.returncode == 0, restored.stdout + restored.stderr
    payload = json.loads(restored.stdout)
    assert payload["status"] == "completed"
    assert _project_note_titles(database_url) == ["captured note"]

    connection = psycopg2.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM quickscale_orgs_organization WHERE id = %s",
                (organization_id,),
            )
            assert int(cursor.fetchone()[0]) == 0
            cursor.execute(
                "SELECT count(*) FROM quickscale_orgs_organizationpurgehistory "
                "WHERE organization_id = %s AND NOT replay_pending",
                (organization_id,),
            )
            assert int(cursor.fetchone()[0]) == 1
    finally:
        connection.close()

    assert "purge_history_reapplied" in [
        warning["code"] for warning in payload["warnings"]
    ]
    evidence = _restore_evidence(database_url)
    assert evidence["pending"] == 0

    appended = _record_verification_via_adapter(
        snapshot_id=str(report["snapshot_id"]),
        environment=environment,
        payload={"status": "completed"},
    )
    assert appended.returncode == 0, appended.stdout + appended.stderr


def test_forward_restore_allows_an_empty_database_and_restores(
    two_scratch_databases: dict[str, str],
    tmp_path: Path,
) -> None:
    """The forward preflight allows a zero-object target and pg_restore fills it."""
    source_url = two_scratch_databases["source_url"]
    target_url = two_scratch_databases["target_url"]
    target_name = two_scratch_databases["target"]

    source = psycopg2.connect(source_url)
    source.autocommit = True
    try:
        with source.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE restore_probe (id integer PRIMARY KEY, payload text)"
            )
            cursor.execute("INSERT INTO restore_probe VALUES (1, 'captured')")
    finally:
        source.close()

    dump_path = tmp_path / "empty-target-drill.dump"
    dumped = subprocess.run(  # noqa: S603 - fixed argv list in a test
        ["pg_dump", "--format=c", "--file", str(dump_path), source_url],
        capture_output=True,
        text=True,
        check=False,
    )
    assert dumped.returncode == 0, dumped.stderr

    settings = _restore_connection_settings(target_name)
    _restore._require_forward_restore_target_compatible(
        archive_path=dump_path,
        backup_format="pg_dump_custom",
        connection=ResolvedBackupConnection(
            settings=settings,
            url=None,
            source="test",
        ),
        current_engine=str(settings["ENGINE"]),
        allow_forward=True,
    )
    command, command_environment = _build_pg_restore_command(dump_path, settings)
    restored = subprocess.run(  # noqa: S603 - fixed argv list in a test
        command,
        env={**os.environ, **(command_environment or {})},
        capture_output=True,
        text=True,
        check=False,
    )
    assert restored.returncode == 0, restored.stderr
    assert _table_exists(target_url, "restore_probe") is True


def test_forward_restore_refuses_a_target_only_migrated_table(
    forward_restore_environment: dict[str, Any],
) -> None:
    """A newer applied migration on the target refuses before pg_restore."""
    environment = forward_restore_environment["environment"]
    database_url = forward_restore_environment["database_url"]

    report = _forward_restore_report(environment)
    forward_restore_environment["migration_0002_path"].write_text(
        _FORWARD_PROJECT_TARGET_ONLY_MIGRATION,
        encoding="utf-8",
    )
    applied = _run_django(
        ["migrate", "--noinput"],
        environment=_privileged_environment(environment),
    )
    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert _migration_recorded(database_url, "projectapp", "0002_projectnote_body")
    assert _table_exists(database_url, "projectapp_projecttag") is True

    connection = psycopg2.connect(database_url)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO projectapp_projectnote (title) VALUES (%s)",
                ("target-only sentinel",),
            )
    finally:
        connection.close()

    refused = _execute_database_restore_via_adapter(report, environment=environment)

    assert refused.returncode != 0
    output = refused.stdout + refused.stderr
    assert "in-place forward-restore target is not compatible" in output
    assert "projectapp_projecttag" in output
    assert _table_exists(database_url, "projectapp_projecttag") is True
    assert _migration_recorded(database_url, "projectapp", "0002_projectnote_body")
    assert _project_note_titles(database_url) == ["target-only sentinel"]

    connection = psycopg2.connect(database_url)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute("DROP TABLE projectapp_projecttag")
            cursor.execute(
                "DELETE FROM django_migrations "
                "WHERE app = 'projectapp' AND name = '0002_projectnote_body'"
            )
    finally:
        connection.close()

    retried = _execute_database_restore_via_adapter(report, environment=environment)

    assert retried.returncode == 0, retried.stdout + retried.stderr
    payload = json.loads(retried.stdout)
    assert payload["status"] == "completed"
    assert payload["migrate_message"] == "Post-restore forward migration completed."
    assert _table_exists(database_url, "projectapp_projecttag") is True
    assert _migration_recorded(database_url, "projectapp", "0002_projectnote_body")


def test_forward_restore_migration_failure_preserves_target_and_output(
    forward_restore_environment: dict[str, Any],
) -> None:
    """A failing forward migration reports completed-with-warning evidence."""
    environment = forward_restore_environment["environment"]
    database_url = forward_restore_environment["database_url"]
    database_name = forward_restore_environment["database"]
    parameters = _connection_parameters()

    report = _forward_restore_report(environment)
    forward_restore_environment["migration_0002_path"].write_text(
        _FORWARD_PROJECT_FAILING_MIGRATION,
        encoding="utf-8",
    )

    failed = _execute_database_restore_via_adapter(report, environment=environment)

    assert failed.returncode == 0, failed.stdout + failed.stderr
    payload = json.loads(failed.stdout)
    assert payload["status"] == "completed"
    warning_messages = [warning["message"] for warning in payload["warnings"]]
    assert "restore_post_replacement_failed" in [
        warning["code"] for warning in payload["warnings"]
    ]
    output = "\n".join(warning_messages)
    assert "Post-restore forward migration failed" in output
    assert f"{parameters['host']}:{parameters['port']}/{database_name}" in output
    assert "raw diagnostics are withheld" in output
    assert "forward migration exploded" not in output
    assert "forward migration exploded" not in failed.stdout + failed.stderr
    assert _table_exists(database_url, "projectapp_projectnote") is True
    assert (
        _migration_recorded(database_url, "projectapp", "0002_projectnote_body")
        is False
    )


_RESTORE_PROBE_APP = "quickscale_restore_probe"


def _maintenance_capture(environment: dict[str, str]) -> dict[str, Any]:
    """Capture one recovery point through the maintenance drill's settings."""
    return _read_snapshot_report(
        _run_django(
            ["quickscale_backups_create", "--json"],
            environment=environment,
        )
    )


def _restore_evidence(database_url: str) -> dict[str, Any]:
    """Read the replay marker, attempt chain and commit probe from the target."""
    connection = psycopg2.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM quickscale_orgs_organizationpurgehistory "
                "WHERE replay_pending"
            )
            pending = int(cursor.fetchone()[0])
            cursor.execute(
                "SELECT attempt_id::text, outcome FROM "
                "quickscale_orgs_organizationrestoreattempt "
                "ORDER BY started_at DESC, attempt_id DESC"
            )
            attempts = [(str(row[0]), str(row[1])) for row in cursor.fetchall()]
            cursor.execute(
                "SELECT count(*) FROM django_migrations WHERE app = %s",
                (_RESTORE_PROBE_APP,),
            )
            probes = int(cursor.fetchone()[0])
    finally:
        connection.close()
    return {"pending": pending, "attempts": attempts, "probes": probes}


def _install_maintenance_failure_trigger(database_url: str) -> None:
    """Fail the restore when pg_restore recreates the project-owned table."""
    connection = psycopg2.connect(database_url)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "CREATE FUNCTION qs_maintenance_drill_fail() RETURNS event_trigger "
                "LANGUAGE plpgsql AS $$ "
                "DECLARE command record; "
                "BEGIN "
                "FOR command IN SELECT * FROM pg_event_trigger_ddl_commands() LOOP "
                "IF command.command_tag = 'CREATE TABLE' "
                "AND command.object_identity LIKE '%projectapp_projectnote%' THEN "
                "RAISE EXCEPTION 'simulated maintenance drill failure'; "
                "END IF; "
                "END LOOP; "
                "END; "
                "$$"
            )
            cursor.execute(
                "CREATE EVENT TRIGGER qs_maintenance_drill_fail ON ddl_command_end "
                "EXECUTE FUNCTION qs_maintenance_drill_fail()"
            )
    finally:
        connection.close()


def test_maintenance_drill_finalizes_and_resumes_on_a_disposable_target(
    maintenance_drill_environment: dict[str, Any],
) -> None:
    """The full restore finalizer clears the marker and retires its attempt."""
    environment = maintenance_drill_environment["environment"]
    database_url = maintenance_drill_environment["database_url"]

    report = _maintenance_capture(environment)
    artifact = report["authoritative_dump"]
    snapshot_id = str(report["snapshot_id"])
    print(
        "RESTORE_DRILL_EVIDENCE",
        json.dumps(
            {
                "drill": "in-place-maintenance",
                "snapshot_id": snapshot_id,
                "artifact_id": artifact["artifact_id"],
                "filename": artifact["filename"],
                "checksum_sha256": artifact["checksum_sha256"],
                "capture_started_at": artifact["capture_started_at"],
                "target": database_url.rsplit("@", 1)[-1],
                "migration_hashes": artifact["migration_hashes"],
            },
            sort_keys=True,
        ),
    )

    pinned = _run_django(
        [
            "quickscale_backups_pin",
            snapshot_id,
            "--hours",
            "24",
            "--reason",
            "maintenance drill rollback point",
            "--json",
        ],
        environment=environment,
    )
    assert pinned.returncode == 0, pinned.stdout + pinned.stderr
    assert json.loads(pinned.stdout)["rollback_pin"]["active"] is True

    _drop_project_table(database_url)
    restored = _run_django(
        [
            "quickscale_backups_restore",
            str(artifact["artifact_id"]),
            "--confirm",
            artifact["filename"],
        ],
        environment=environment,
    )
    assert restored.returncode == 0, restored.stdout + restored.stderr
    assert _project_note_titles(database_url) == ["captured note"]
    evidence = _restore_evidence(database_url)
    assert evidence["pending"] == 0
    assert evidence["attempts"] == []

    reconciled = _run_django(
        ["quickscale_orgs_reconcile_restore"],
        environment=environment,
    )
    assert reconciled.returncode == 0, reconciled.stdout + reconciled.stderr
    assert "Replay marker: none" in reconciled.stdout

    checked = _run_django(["check"], environment=environment)
    assert checked.returncode == 0, checked.stdout + checked.stderr


def test_maintenance_drill_completes_a_rollback_and_reconciles(
    maintenance_drill_environment: dict[str, Any],
) -> None:
    """A failed restore leaves a proved rollback the operator can clear."""
    environment = maintenance_drill_environment["environment"]
    database_url = maintenance_drill_environment["database_url"]

    report = _maintenance_capture(environment)
    artifact = report["authoritative_dump"]
    print(
        "RESTORE_DRILL_EVIDENCE",
        json.dumps(
            {
                "drill": "in-place-rollback",
                "snapshot_id": str(report["snapshot_id"]),
                "artifact_id": artifact["artifact_id"],
                "filename": artifact["filename"],
                "checksum_sha256": artifact["checksum_sha256"],
                "capture_started_at": artifact["capture_started_at"],
                "target": database_url.rsplit("@", 1)[-1],
                "migration_hashes": artifact["migration_hashes"],
            },
            sort_keys=True,
        ),
    )
    _seed_project_note(database_url, title="target-only note")
    _install_maintenance_failure_trigger(database_url)

    failed = _run_django(
        [
            "quickscale_backups_restore",
            str(artifact["artifact_id"]),
            "--confirm",
            artifact["filename"],
        ],
        environment=environment,
    )
    assert failed.returncode != 0
    output = failed.stdout + failed.stderr
    assert "Database restore failed for target" in output
    assert "from recovery point" in output
    assert (
        "Command failed: pg_restore (exit 1); raw diagnostics are withheld." in output
    )
    assert "simulated maintenance drill failure" not in output
    assert _project_note_titles(database_url) == ["captured note", "target-only note"]

    evidence = _restore_evidence(database_url)
    assert evidence["pending"] >= 1
    assert evidence["probes"] == 1
    assert [outcome for _, outcome in evidence["attempts"]] == ["rolled_back"]
    attempt_id = evidence["attempts"][0][0]

    inspected = _run_django(
        ["quickscale_orgs_reconcile_restore"],
        environment=environment,
    )
    assert inspected.returncode == 0, inspected.stdout + inspected.stderr
    assert "Replay marker: PENDING" in inspected.stdout
    assert "Commit probe: present" in inspected.stdout
    assert "Safe to clear: yes" in inspected.stdout
    assert (
        "Run: manage.py quickscale_orgs_reconcile_restore --clear "
        f"--attempt-id {attempt_id}"
    ) in inspected.stdout.splitlines()

    cleared = _run_django(
        [
            "quickscale_orgs_reconcile_restore",
            "--clear",
            "--attempt-id",
            attempt_id,
        ],
        environment=environment,
    )
    assert cleared.returncode == 0, cleared.stdout + cleared.stderr
    assert "were cleared" in cleared.stdout
    assert _restore_evidence(database_url) == {
        "pending": 0,
        "attempts": [],
        "probes": 0,
    }
    assert _project_note_titles(database_url) == ["captured note", "target-only note"]

    checked = _run_django(["check"], environment=environment)
    assert checked.returncode == 0, checked.stdout + checked.stderr
