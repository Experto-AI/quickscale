"""Real-PostgreSQL acceptance for carried project-app migration history.

A donor app whose initial migration depends on an older module migration, that
carries a ``RunPython`` data step, and that gained a later field change is
applied to a database, carried byte for byte into a recipient by the website
migration copy, and migrated there with only a generated delta: no
inconsistent-history refusal, no re-run of the carried data operation, a
schema equal to a fresh install's, and a clean ``makemigrations --check``.

The module is marked ``integration`` and ``e2e``: the database-free unit
lanes deselect it by the integration marker, and the combined lanes that
select by ``not e2e`` (the coverage phase, ``make test``) deselect it by the
e2e marker, because it needs a Docker daemon no combined lane guarantees.
Under its named invocation (``-m integration``) the session fixture fails —
never skips — when Docker, PostgreSQL, or ``pg_dump`` is unavailable.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.e2e]


@pytest.fixture(scope="session")
def docker_compose_file() -> Path:
    """Provide the shared PostgreSQL compose file for pytest-docker."""
    return (
        Path(__file__).resolve().parents[2]
        / "quickscale_core"
        / "tests"
        / "docker-compose.test.yml"
    )


@pytest.fixture(scope="session")
def postgres_service(docker_ip, docker_services):
    """Ensure the PostgreSQL service is up, failing when it cannot start."""
    pg_dump = shutil.which("pg_dump")
    assert pg_dump is not None, "pg_dump is required for the schema comparison"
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
        "pg_dump": pg_dump,
    }


def _database_url(service: dict, name: str) -> str:
    """Return a connection URL for one uniquely named database."""
    return (
        f"postgresql://{service['user']}:{service['password']}"
        f"@{service['host']}:{service['port']}/{name}"
    )


@pytest.fixture()
def donor_and_fresh_urls(postgres_service):
    """Create unique donor and fresh databases and drop them after the test."""
    import psycopg2

    suffix = uuid.uuid4().hex[:10]
    names = {"donor": f"qs_carry_donor_{suffix}", "fresh": f"qs_carry_fresh_{suffix}"}
    conn = psycopg2.connect(
        host=postgres_service["host"],
        port=postgres_service["port"],
        user=postgres_service["user"],
        password=postgres_service["password"],
        dbname="postgres",
    )
    conn.autocommit = True
    with conn.cursor() as cur:
        for name in names.values():
            cur.execute(f'CREATE DATABASE "{name}"')
    yield {role: _database_url(postgres_service, name) for role, name in names.items()}
    with conn.cursor() as cur:
        for name in names.values():
            cur.execute(
                "SELECT pg_terminate_backend(pg_stat_activity.pid) "
                "FROM pg_stat_activity WHERE pg_stat_activity.datname = %s "
                "AND pid <> pg_backend_pid()",
                (name,),
            )
            cur.execute(f'DROP DATABASE IF EXISTS "{name}"')
    conn.close()


def _migration_text(*, dependencies: str, operations: str, prefix: str = "") -> str:
    """Render one migration module in the donor fixture."""
    header = prefix.rstrip("\n") + "\n\n\n" if prefix else ""
    return (
        "from django.db import migrations\n"
        "from django.db import models\n"
        "\n"
        f"{header}"
        "class Migration(migrations.Migration):\n"
        f"    dependencies = {dependencies}\n"
        f"    {operations}\n"
    )


def _donor_migrations() -> dict[str, str]:
    """Return the donor history: module-rooted initial, data step, later field."""
    return {
        "0001_initial.py": _migration_text(
            dependencies='[("quickscale_orgs", "0001_initial")]',
            operations=(
                "operations = [\n"
                "        migrations.CreateModel(\n"
                "            name='Property',\n"
                "            fields=[\n"
                "                ('id', models.BigAutoField(primary_key=True)),\n"
                "                ('slug', models.CharField(max_length=200)),\n"
                "            ],\n"
                "        ),\n"
                "    ]"
            ),
        ),
        "0002_backfill.py": _migration_text(
            dependencies='[("properties", "0001_initial")]',
            operations="operations = [migrations.RunPython(backfill)]",
            prefix=(
                "def backfill(apps, schema_editor):\n"
                "    property_model = apps.get_model('properties', 'Property')\n"
                "    for row in property_model.objects.all():\n"
                "        if not row.slug.startswith('bf-'):\n"
                "            row.slug = 'bf-' + row.slug\n"
                "            row.save(update_fields=['slug'])\n"
            ),
        ),
        "0003_featured.py": _migration_text(
            dependencies='[("properties", "0002_backfill")]',
            operations=(
                "operations = [\n"
                "        migrations.AddField(\n"
                "            model_name='property',\n"
                "            name='featured_image',\n"
                "            field=models.CharField(blank=True, max_length=200, null=True),\n"
                "        ),\n"
                "    ]"
            ),
        ),
    }


_MODEL_TEXT = (
    "from django.db import models\n"
    "\n"
    "\n"
    "class Property(models.Model):\n"
    "    slug = models.CharField(max_length=200)\n"
    "    featured_image = models.CharField(max_length=200, null=True, blank=True)\n"
    "    ever_published = models.BooleanField(default=False)\n"
)


def _write_embedded_orgs(root: Path, *, newer: bool = False) -> None:
    """Write the embedded module app the donor history depends on.

    With ``newer`` the recipient ships a second module migration the donor
    database never applied, plus the model field it adds: the carried
    project initial must keep its edge on the older module leaf while the
    newer leaf applies during the recipient migration.
    """
    package = root / "modules" / "orgs" / "src" / "quickscale_orgs"
    (package / "migrations").mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "apps.py").write_text(
        "from django.apps import AppConfig\n"
        "\n"
        "\n"
        "class OrgsConfig(AppConfig):\n"
        "    default_auto_field = 'django.db.models.BigAutoField'\n"
        "    name = 'quickscale_orgs'\n"
    )
    org_code_field = (
        "    code = models.CharField(max_length=50, default='')\n" if newer else ""
    )
    (package / "models.py").write_text(
        "from django.db import models\n"
        "\n"
        "\n"
        "class Org(models.Model):\n"
        "    name = models.CharField(max_length=200)\n"
        f"{org_code_field}"
    )
    (package / "migrations" / "__init__.py").write_text("")
    (package / "migrations" / "0001_initial.py").write_text(
        _migration_text(
            dependencies="[]",
            operations=(
                "operations = [\n"
                "        migrations.CreateModel(\n"
                "            name='Org',\n"
                "            fields=[\n"
                "                ('id', models.BigAutoField(primary_key=True)),\n"
                "                ('name', models.CharField(max_length=200)),\n"
                "            ],\n"
                "        ),\n"
                "    ]"
            ),
        )
    )

    if newer:
        (package / "migrations" / "0002_add_code.py").write_text(
            _migration_text(
                dependencies='[("quickscale_orgs", "0001_initial")]',
                operations=(
                    "operations = [\n"
                    "        migrations.AddField(\n"
                    "            model_name='org',\n"
                    "            name='code',\n"
                    "            field=models.CharField(default='', max_length=50),\n"
                    "        ),\n"
                    "    ]"
                ),
            )
        )


def _write_project(
    root: Path, *, with_donor_migrations: bool, orgs_newer: bool = False
) -> None:
    """Write a minimal Django project; the donor variant carries its history."""
    app = root / "properties"
    (app / "migrations").mkdir(parents=True)
    (app / "__init__.py").write_text("")
    (app / "migrations" / "__init__.py").write_text("")
    (app / "models.py").write_text(_MODEL_TEXT)
    if with_donor_migrations:
        for name, text in _donor_migrations().items():
            (app / "migrations" / name).write_text(text)
    _write_embedded_orgs(root, newer=orgs_newer)
    settings_package = root / "beta_site" / "settings"
    settings_package.mkdir(parents=True)
    (root / "beta_site" / "__init__.py").write_text("")
    (settings_package / "__init__.py").write_text("")
    (settings_package / "base.py").write_text(
        "SECRET_KEY = 'test'\n"
        "INSTALLED_APPS = [\n"
        "    'django.contrib.contenttypes',\n"
        "    'django.contrib.auth',\n"
        "    'quickscale_orgs',\n"
        "    'properties',\n"
        "]\n"
        "DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'\n"
        "USE_TZ = True\n"
    )
    (root / "manage.py").write_text(
        "import os\n"
        "import sys\n"
        "from django.core.management import execute_from_command_line\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mini_settings')\n"
        "    execute_from_command_line(sys.argv)\n"
    )
    (root / "mini_settings.py").write_text(
        "import os\n"
        "from urllib.parse import urlparse\n"
        "\n"
        "from beta_site.settings.base import (\n"
        "    DEFAULT_AUTO_FIELD,\n"
        "    INSTALLED_APPS,\n"
        "    SECRET_KEY,\n"
        "    USE_TZ,\n"
        ")\n"
        "\n"
        "_url = urlparse(os.environ['QS_TEST_DATABASE_URL'])\n"
        "DATABASES = {\n"
        "    'default': {\n"
        "        'ENGINE': 'django.db.backends.postgresql',\n"
        "        'NAME': _url.path[1:],\n"
        "        'USER': _url.username,\n"
        "        'PASSWORD': _url.password,\n"
        "        'HOST': _url.hostname,\n"
        "        'PORT': _url.port,\n"
        "    }\n"
        "}\n"
    )


def _run_manage(
    root: Path, database_url: str, *args: str
) -> subprocess.CompletedProcess:
    """Run one real manage.py command against the given database."""
    env = dict(os.environ)
    env["QS_TEST_DATABASE_URL"] = database_url
    path_entries = [str(root)]
    path_entries.extend(
        str(src_dir)
        for src_dir in sorted(root.glob("modules/*/src"))
        if src_dir.is_dir()
    )
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = os.pathsep.join(
        [*path_entries, existing] if existing else path_entries
    )
    result = subprocess.run(
        [sys.executable, "manage.py", *args],
        cwd=root,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result


def _query_row(database_url: str, columns: tuple[str, ...]) -> tuple:
    """Return the seeded row's values for the given columns."""
    import psycopg2

    conn = psycopg2.connect(database_url)
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {', '.join(columns)} "
                "FROM properties_property ORDER BY id LIMIT 1"
            )
            row = cur.fetchone()
    finally:
        conn.close()
    assert row is not None
    return row


def _query_slug(database_url: str) -> tuple[str, object, object]:
    """Return the seeded row's (slug, featured_image, ever_published)."""
    row = _query_row(database_url, ("slug", "featured_image", "ever_published"))
    return row[0], row[1], row[2]


def _normalized_schema(pg_dump: str, database_url: str) -> list[str]:
    """Return a pg_dump schema reduced to sorted significant lines."""
    result = subprocess.run(
        [pg_dump, "--schema-only", "--no-owner", "--no-privileges", database_url],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    lines = []
    for line in result.stdout.splitlines():
        stripped = line.strip()
        if (
            not stripped
            or stripped.startswith("--")
            or stripped.startswith("\\restrict")
            or stripped.startswith("\\unrestrict")
        ):
            continue
        lines.append(stripped)
    return sorted(lines)


def test_carried_donor_history_migrates_on_the_recipient_with_only_a_delta(
    tmp_path: Path,
    donor_and_fresh_urls: dict,
    postgres_service: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The donor database follows its history onto the recipient, delta only."""
    import psycopg2

    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
    )

    donor_url = donor_and_fresh_urls["donor"]
    fresh_url = donor_and_fresh_urls["fresh"]
    donor_root = tmp_path / "donor-project"
    recipient_root = tmp_path / "recipient-project"
    donor_root.mkdir()
    recipient_root.mkdir()
    _write_project(donor_root, with_donor_migrations=True)
    _write_project(recipient_root, with_donor_migrations=False, orgs_newer=True)

    # The shipped recipient-bound loader shells out through `poetry run`;
    # this synthetic project has no Poetry project of its own, so a PATH
    # shim translates that one invocation to this interpreter (the same
    # shim shape the website-migration smoke gate uses) and the loader
    # really runs Django instead of silently falling back to the static
    # inventory.
    shim_dir = tmp_path / "poetry-shim"
    shim_dir.mkdir()
    shim = shim_dir / "poetry"
    shim.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "run" ]; then shift; fi\n'
        'if [ "$1" = "python" ]; then shift; fi\n'
        'for d in "$PWD"/modules/*/src; do\n'
        '  if [ -d "$d" ]; then PYTHONPATH="$d:$PYTHONPATH"; fi\n'
        "done\n"
        'PYTHONPATH="$PWD:$PYTHONPATH"\n'
        f"export PYTHONPATH QS_TEST_DATABASE_URL={shlex.quote(donor_url)}\n"
        f'exec "{sys.executable}" "$@"\n'
    )
    shim.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("QS_TEST_DATABASE_URL", donor_url)

    _run_manage(donor_root, donor_url, "migrate", "properties", "0001_initial")
    conn = psycopg2.connect(donor_url)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO properties_property (slug) VALUES (%s)",
            ("p1",),
        )
    conn.close()
    _run_manage(donor_root, donor_url, "migrate", "properties")
    assert _query_row(donor_url, ("slug",))[0] == "bf-p1"
    conn = psycopg2.connect(donor_url)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("UPDATE properties_property SET slug = %s", ("manual",))
    conn.close()

    _copy_project_app(
        SimpleNamespace(path=donor_root),
        SimpleNamespace(path=recipient_root),
        "properties",
    )
    donor_migrations = _donor_migrations()
    for name, text in donor_migrations.items():
        assert (
            recipient_root / "properties" / "migrations" / name
        ).read_bytes() == text.encode()

    # The shipped recipient-bound enforcement resolves the embedded-module
    # edge, and refuses it when the module leaves the recipient's settings.
    # The shipped loader script itself runs against the recipient's real
    # Django app registry and migration loader.
    from quickscale_devtools.website_migration.execution_verification import (
        _RECIPIENT_INVENTORY_SCRIPT,
        _enforce_recipient_bound_edges,
        _recipient_inventory_from_loader,
    )

    report_like = SimpleNamespace(
        donor=SimpleNamespace(
            path=donor_root,
            project_apps=("properties",),
            identity=SimpleNamespace(package="beta_site"),
        ),
        recipient=SimpleNamespace(
            path=recipient_root, package_dir=recipient_root / "beta_site"
        ),
    )
    base_path = recipient_root / "beta_site" / "settings" / "base.py"
    original_base = base_path.read_text()
    base_path.write_text(original_base.replace("    'quickscale_orgs',\n", ""))
    with pytest.raises(ValueError, match="quickscale_orgs"):
        _enforce_recipient_bound_edges(report_like, None)  # type: ignore[arg-type]
    base_path.write_text(original_base)
    _enforce_recipient_bound_edges(report_like, None)  # type: ignore[arg-type]
    loader_inventory = _recipient_inventory_from_loader(report_like, None)  # type: ignore[arg-type]
    assert isinstance(loader_inventory, tuple), loader_inventory
    loader_apps, loader_auth_user_model, loader_dotted = loader_inventory
    assert loader_apps["quickscale_orgs"] == {"0001_initial", "0002_add_code"}
    assert loader_apps["properties"] == {
        "0001_initial",
        "0002_backfill",
        "0003_featured",
    }
    assert loader_auth_user_model == "auth.User"
    assert loader_dotted["AUTH_USER_MODEL"] == "auth.User"
    loader_result = _run_manage(
        recipient_root, donor_url, "shell", "-c", _RECIPIENT_INVENTORY_SCRIPT
    )
    assert "QS_INVENTORY=" in loader_result.stdout
    assert "quickscale_orgs" in loader_result.stdout

    _run_manage(recipient_root, donor_url, "makemigrations", "properties")
    recipient_names = {
        path.name
        for path in (recipient_root / "properties" / "migrations").glob("*.py")
    }
    deltas = sorted(recipient_names - set(donor_migrations) - {"__init__.py"})
    assert len(deltas) == 1
    assert deltas[0].startswith("0004_")
    delta_text = (recipient_root / "properties" / "migrations" / deltas[0]).read_text()
    assert "('properties', '0003_featured')" in delta_text
    _run_manage(
        recipient_root,
        donor_url,
        "makemigrations",
        "properties",
        "--check",
        "--dry-run",
    )

    result = _run_manage(recipient_root, donor_url, "migrate")
    assert "InconsistentMigrationHistory" not in result.stdout + result.stderr
    slug, featured_image, ever_published = _query_slug(donor_url)
    assert slug == "manual"
    assert featured_image is None
    assert ever_published is False

    # The newer module migration the donor database never applied and the
    # generated project delta both applied; the carried initial kept its
    # edge on the older module leaf (byte equality above), so no history
    # was rewritten to reach them.
    conn = psycopg2.connect(donor_url)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT app, name FROM django_migrations "
                "WHERE app IN ('quickscale_orgs', 'properties')"
            )
            applied = set(cur.fetchall())
    finally:
        conn.close()
    assert ("quickscale_orgs", "0002_add_code") in applied
    assert ("properties", deltas[0].removesuffix(".py")) in applied

    _run_manage(recipient_root, fresh_url, "migrate")
    assert _normalized_schema(postgres_service["pg_dump"], donor_url) == (
        _normalized_schema(postgres_service["pg_dump"], fresh_url)
    )
