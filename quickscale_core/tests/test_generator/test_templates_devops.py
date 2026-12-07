"""DevOps template loading and rendering tests for QuickScale generator templates."""

from pathlib import Path
import subprocess
from jinja2 import Environment
from quickscale_core.generator.runtime_database import QS_RUNTIME_DB_ROLE
from quickscale_core.generator.runtime_pins import (
    DJANGO_CI_MATRIX_VERSION,
    DJANGO_CONSTRAINT,
    POSTGRES_PATCH_VERSION,
    POSTGRES_VERSION,
    PYTHON_CONSTRAINT,
    PYTHON_DOCKER_TAG,
    PYTHON_PATCH_VERSION,
    PYTHON_VERSION,
)

from ._template_test_support import _render_template


class TestDevOpsTemplateLoading:
    """Verify all DevOps templates can be loaded by Jinja2."""

    def test_ci_workflow_loads(self, jinja_env: Environment) -> None:
        """Test CI workflow template loads without errors."""
        template = jinja_env.get_template("github/workflows/ci.yml.j2")
        assert template is not None

    def test_makefile_loads(self, jinja_env: Environment) -> None:
        """Test Makefile template loads without errors."""
        template = jinja_env.get_template("Makefile.j2")
        assert template is not None

    def test_pyproject_toml_loads(self, jinja_env: Environment) -> None:
        """Test pyproject.toml template loads without errors."""
        template = jinja_env.get_template("pyproject.toml.j2")
        assert template is not None

    def test_precommit_config_loads(self, jinja_env: Environment) -> None:
        """Test .pre-commit-config template loads without errors."""
        template = jinja_env.get_template(".pre-commit-config.yaml.j2")
        assert template is not None

    def test_github_ci_workflow_loads(self, jinja_env: Environment) -> None:
        """Test generated GitHub CI workflow template loads without errors."""
        template = jinja_env.get_template("github/workflows/ci.yml.j2")
        assert template is not None

    def test_ci_environment_template_loads(self, jinja_env: Environment) -> None:
        """Test the managed CI environment template loads without errors."""
        template = jinja_env.get_template("github/quickscale-ci-env.j2")
        assert template is not None

    def test_ci_environment_template_renders_its_context_value(
        self, jinja_env: Environment
    ) -> None:
        """The managed CI env template emits exactly the rendered entries.

        Generation and ``apply``/``update`` must agree on one content, so the
        template adds no whitespace of its own around the value.
        """
        rendered = _render_template(
            jinja_env,
            "github/quickscale-ci-env.j2",
            {"ci_environment": "POSTHOG_API_KEY=ph_test_ci\n"},
        )
        assert rendered == "POSTHOG_API_KEY=ph_test_ci\n"

    def test_github_ci_workflow_loads_the_managed_credentials(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """CI loads the managed environment file instead of naming module values."""
        output = _render_template(jinja_env, "github/workflows/ci.yml.j2", test_context)

        assert 'run: cat .github/quickscale-ci-env >> "$GITHUB_ENV"' in output, (
            "generated CI must load the managed CI environment file in one step"
        )
        for token in (
            "POSTHOG_API_KEY",
            "STRIPE_PUBLISHABLE_KEY",
            "STRIPE_SECRET_KEY",
            "QS_BILLING_WEBHOOK_SECRET",
            "RESEND_API_KEY",
            "QS_NOTIFICATIONS_WEBHOOK_SECRET",
            "ph_test_ci",
            "pk_test_ci",
            "sk_test_ci",
            "whsec_",
            "re_test_ci",
        ):
            assert token not in output, (
                f"generated CI must not name the module credential token {token!r}; "
                "it belongs to the managed .github/quickscale-ci-env file"
            )

    def test_dockerfile_loads(self, jinja_env: Environment) -> None:
        """Test Dockerfile template loads without errors."""
        template = jinja_env.get_template("Dockerfile.j2")
        assert template is not None

    def test_docker_compose_loads(self, jinja_env: Environment) -> None:
        """Test docker-compose.yml template loads without errors."""
        template = jinja_env.get_template("docker-compose.yml.j2")
        assert template is not None

    def test_dockerignore_loads(self, jinja_env: Environment) -> None:
        """Test .dockerignore template loads without errors."""
        template = jinja_env.get_template(".dockerignore.j2")
        assert template is not None

    def test_env_example_loads(self, jinja_env: Environment) -> None:
        """Test .env.example template loads without errors."""
        template = jinja_env.get_template(".env.example.j2")
        assert template is not None

    def test_gitignore_loads(self, jinja_env: Environment) -> None:
        """Test .gitignore template loads without errors."""
        template = jinja_env.get_template(".gitignore.j2")
        assert template is not None

    def test_db_init_sql_loads(self, jinja_env: Environment) -> None:
        """Test db/init.sql.j2 template loads without errors."""
        template = jinja_env.get_template("db/init.sql.j2")
        assert template is not None

    def test_operations_md_loads(self, jinja_env: Environment) -> None:
        """Test OPERATIONS.md.j2 template loads without errors."""
        template = jinja_env.get_template("OPERATIONS.md.j2")
        assert template is not None

    def test_editorconfig_loads(self, jinja_env: Environment) -> None:
        """Test .editorconfig template loads without errors."""
        template = jinja_env.get_template(".editorconfig.j2")
        assert template is not None

    def test_lint_script_loads(self, jinja_env: Environment) -> None:
        """Test scripts/lint.sh template loads without errors."""
        template = jinja_env.get_template("scripts/lint.sh.j2")
        assert template is not None

    def test_start_sh_loads(self, jinja_env: Environment) -> None:
        """Test start.sh template loads without errors."""
        template = jinja_env.get_template("start.sh.j2")
        assert template is not None


class TestDevOpsTemplateRendering:
    """Verify DevOps templates render correctly with sample context data."""

    def test_ci_workflow_postgres_service_present(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """CI workflow should include a PostgreSQL service container."""
        template = jinja_env.get_template("github/workflows/ci.yml.j2")
        output = template.render(test_context)

        assert "services:" in output
        assert f"image: postgres:{POSTGRES_PATCH_VERSION}" in output
        assert "POSTGRES_HOST_AUTH_METHOD: trust" in output
        assert "--health-cmd pg_isready" in output
        assert "ports:" in output
        assert "- 5432:5432" in output

    def test_ci_workflow_contains_tenant_isolation_check(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """CI workflow should include a check_tenant_isolation step when orgs is selected or required."""
        # Default (selected_modules=None) — legacy behavior: render the step
        output = _render_template(jinja_env, "github/workflows/ci.yml.j2", test_context)
        assert "quickscale_orgs_check_tenant_isolation" in output
        assert "DATABASE_URL: postgres://postgres@localhost/postgres" in output
        assert "migrate" in output
        assert "QS_ALLOW_BYPASSRLS" in output

        # With orgs explicitly selected — step present
        output_with_orgs = _render_template(
            jinja_env,
            "github/workflows/ci.yml.j2",
            {**test_context, "selected_modules": ["orgs"]},
        )
        assert "quickscale_orgs_check_tenant_isolation" in output_with_orgs
        assert "QS_ALLOW_BYPASSRLS" in output_with_orgs
        assert "migrate" in output_with_orgs

        # Without orgs selected — step absent
        output_without_orgs = _render_template(
            jinja_env,
            "github/workflows/ci.yml.j2",
            {**test_context, "selected_modules": ["auth"]},
        )
        assert "quickscale_orgs_check_tenant_isolation" not in output_without_orgs

        # Empty selected_modules — step absent (an empty list must not render dead orgs-only entrypoints)
        output_empty = _render_template(
            jinja_env,
            "github/workflows/ci.yml.j2",
            {**test_context, "selected_modules": []},
        )
        assert "quickscale_orgs_check_tenant_isolation" not in output_empty

    def test_makefile_contains_check_tenant_isolation_target(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Makefile should include a check-tenant-isolation target when orgs is selected or required."""
        # Default (selected_modules=None) — legacy behavior: render target
        output = _render_template(jinja_env, "Makefile.j2", test_context)
        assert "check-tenant-isolation:" in output
        assert "quickscale_orgs_check_tenant_isolation" in output
        assert "--postgres-only" in output
        assert "--json" in output
        assert "QS_ALLOW_BYPASSRLS=1" in output
        assert (
            "QS_RUNTIME_DB_URL='' QS_PRIVILEGED_COMMAND=migrate "
            "poetry run python manage.py migrate" in output
        )

        # With orgs explicitly selected — target present
        output_with_orgs = _render_template(
            jinja_env, "Makefile.j2", {**test_context, "selected_modules": ["orgs"]}
        )
        assert "check-tenant-isolation:" in output_with_orgs
        assert "QS_ALLOW_BYPASSRLS=1" in output_with_orgs
        assert (
            "QS_RUNTIME_DB_URL='' QS_PRIVILEGED_COMMAND=migrate "
            "poetry run python manage.py migrate" in output_with_orgs
        )

        # Without orgs selected — target absent
        output_without_orgs = _render_template(
            jinja_env, "Makefile.j2", {**test_context, "selected_modules": ["auth"]}
        )
        assert "check-tenant-isolation:" not in output_without_orgs

        # Empty selected_modules — target absent (an empty list must not render dead orgs-only entrypoints)
        output_empty = _render_template(
            jinja_env, "Makefile.j2", {**test_context, "selected_modules": []}
        )
        assert "check-tenant-isolation:" not in output_empty

    def test_ci_workflow_caller_parity_exercises_classification_contract(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Generated CI workflow must exercise the widened classification
        contract via check_tenant_isolation --postgres-only --json.

        The management command internally runs get_unclassified_concrete_models()
        which uses the widened scope (all non-contrib, non-third-party
        apps) and implicit M2M through-model inference.  This caller-parity test
        proves the generated project's CI pipeline triggers that path.

        The step runs after migrations so the DB schema is available for
        detection.
        """
        template = jinja_env.get_template("github/workflows/ci.yml.j2")

        # Default (all modules) — step present with classification flags.
        output = template.render(test_context)
        assert "quickscale_orgs_check_tenant_isolation" in output, (
            "CI must invoke check_tenant_isolation"
        )
        assert "--postgres-only" in output, (
            "CI must pass --postgres-only (required for FORCE-RLS checks)"
        )
        assert "--json" in output, "CI must use JSON output for structured parsing"
        # Classification runs before --postgres-only skip.
        assert "migrate" in output, (
            "Migrations must run before check_tenant_isolation so the "
            "DB schema is available for classification detection"
        )

        # With orgs explicitly selected — same contract.
        output_with_orgs = _render_template(
            jinja_env,
            "github/workflows/ci.yml.j2",
            {**test_context, "selected_modules": ["orgs"]},
        )
        assert "quickscale_orgs_check_tenant_isolation" in output_with_orgs
        assert "--postgres-only" in output_with_orgs

    def test_makefile_caller_parity_exercises_classification_contract(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Generated Makefile must exercise the widened classification
        contract via the check-tenant-isolation target.

        The target runs both migrations and the classification check with
        --postgres-only --json, proving that the generated project's
        local workflow triggers the same widened contract as CI.
        """
        template = jinja_env.get_template("Makefile.j2")

        # Default (all modules) — target present with classification flags.
        output = template.render(test_context)
        assert "check-tenant-isolation:" in output, (
            "Makefile must have a check-tenant-isolation target"
        )
        assert "quickscale_orgs_check_tenant_isolation" in output, (
            "Makefile target must invoke check_tenant_isolation"
        )
        assert "--postgres-only" in output, "Makefile must pass --postgres-only"
        assert "--json" in output, "Makefile must use JSON output format"
        # Migrations run first so the schema is available.
        assert "migrate" in output, (
            "Makefile must run migrations before the classification check"
        )

    def test_makefile_renders_expected_targets(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Makefile should render the shipped generic workflow contract."""
        template = jinja_env.get_template("Makefile.j2")
        output = template.render(test_context)

        assert output is not None
        assert ".DEFAULT_GOAL := help" in output
        assert (
            "setup: ## Install backend dependencies and frontend dependencies when present"
            in output
        )
        assert (
            "lint-frontend: ## Run frontend lint checks when frontend exists" in output
        )
        assert (
            "test: test-backend test-frontend ## Run backend tests and frontend tests when frontend exists"
            in output
        )
        assert "cd frontend && pnpm test:coverage;" in output
        assert "No frontend/package.json found, skipping frontend tests." in output

    def test_readme_renders_make_first_workflow_for_react(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """React starter README should prefer make targets and reference frontend."""
        template = jinja_env.get_template("README.md.j2")
        output = template.render({**test_context, "theme": "showcase_react"})

        assert "The generated root `Makefile` is the default local entrypoint" in output
        assert "make setup" in output
        assert "make test" in output
        assert "make lint" in output
        assert "make check" in output
        assert (
            "Node.js 24.22.1+ installed for the generated `frontend/` workspace"
            in output
        )
        assert "pnpm available for frontend setup and checks" in output
        assert "make lint-frontend" in output
        assert "make test-frontend" in output

    def test_readme_renders_react_frontend_workflow(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """React starter README should expose the delegated frontend workflow."""
        template = jinja_env.get_template("README.md.j2")
        output = template.render({**test_context, "theme": "showcase_react"})

        assert "### Frontend Code Quality" in output
        assert (
            "Node.js 24.22.1+ installed for the generated `frontend/` workspace"
            in output
        )
        assert "pnpm available for frontend setup and checks" in output
        assert "make lint-frontend" in output
        assert "make test-frontend" in output
        assert "pnpm test:coverage" in output

    def test_readme_docker_migration_clears_runtime_url(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """README Docker migration selects the privileged mode and clears the runtime URL.

        The Docker Compose backend has QS_RUNTIME_DB_URL in its environment
        for the restricted runtime role. Running ``manage.py migrate`` under
        that role would fail because the runtime role cannot run DDL. The README
        must select the sanctioned one-shot privileged command mode and clear
        QS_RUNTIME_DB_URL for the migration command so that ``local.py`` falls
        back to the superuser DATABASE_URL.
        """
        template = jinja_env.get_template("README.md.j2")
        output = template.render(test_context)

        assert (
            "docker compose exec -e QS_PRIVILEGED_COMMAND=migrate "
            "-e QS_RUNTIME_DB_URL= backend python manage.py migrate" in output
        ), (
            "README Docker migration should select the privileged mode and clear QS_RUNTIME_DB_URL"
        )
        assert "cannot run DDL" in output, (
            "README should explain why QS_RUNTIME_DB_URL must be cleared"
        )

    def test_readme_local_migration_clears_runtime_url(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """README local/manual migration commands select the privileged mode.

        When running migrations locally under settings.local, QS_RUNTIME_DB_URL
        from the environment (e.g. a leftover Docker shell) would select the
        restricted runtime role connection, which cannot run DDL.  The README
        migration commands must select the sanctioned one-shot privileged
        command mode and clear QS_RUNTIME_DB_URL so that local.py falls back to
        the superuser DATABASE_URL.
        """
        template = jinja_env.get_template("README.md.j2")
        output = template.render(test_context)

        assert (
            'QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" '
            "poetry run python manage.py migrate" in output
        ), (
            "README local migration should select the privileged mode and clear QS_RUNTIME_DB_URL"
        )
        assert "cannot run DDL" in output, (
            "README should explain why QS_RUNTIME_DB_URL must be cleared"
        )

    def test_readme_native_serving_guidance_distinguishes_split_roles(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """README native serving guidance keeps a runtime role or names the allowance."""
        template = jinja_env.get_template("README.md.j2")
        output = template.render(test_context)

        assert "restricted runtime role described in" in output, (
            "README should point at the native runtime-role provisioning"
        )
        assert "OPERATIONS.md" in output, (
            "README should link the runtime-role provisioning guide"
        )
        assert "keep QS_RUNTIME_DB_URL in" in output, (
            "README should keep the runtime role for native serving"
        )
        assert "must serve through that role" in output, (
            "README should require the restricted role for orgs serving"
        )
        assert "without the orgs module" in output, (
            "README should scope the plain fallback to non-orgs setups"
        )
        assert "never for serving HTTP" in output, (
            "README should not recommend the bypass for serving HTTP"
        )

    def test_production_settings_cache_table_example_uses_privileged_mode(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The cache-table pointer and manual command keep the shared owner."""
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert "QS_RUNTIME_DB_URL" not in production_output
        assert "QS_PRIVILEGED_COMMAND" not in production_output
        assert (
            "follow the privileged one-shot cache command in OPERATIONS.md"
            in production_output
        ), "production settings should point at the operator cache command"

        operations_output = _render_template(
            jinja_env, "OPERATIONS.md.j2", test_context
        )
        assert (
            f"DJANGO_SETTINGS_MODULE={test_context['package_name']}.settings.production "
            'QS_PRIVILEGED_COMMAND=createcachetable QS_RUNTIME_DB_URL="" '
            "python manage.py createcachetable" in operations_output
        ), "OPERATIONS.md should document the full privileged cache-table command"

    def test_readme_production_checklist_migration_clears_runtime_url(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """README production checklist migration uses the privileged command mode.

        The production checklist must select the privileged migrate command
        with the runtime URL cleared so that production.py uses the superuser
        DATABASE_URL instead of the restricted runtime role.
        """
        template = jinja_env.get_template("README.md.j2")
        output = template.render(test_context)

        assert "selects the privileged migrate" in output, (
            "README should describe the privileged migrate command"
        )
        assert (
            "one-shot privileged command mode that clears the runtime URL" in output
        ), "README production checklist should describe the cleared runtime URL"
        assert "cannot run DDL" in output, (
            "README should explain why QS_RUNTIME_DB_URL must be cleared"
        )

    def test_pyproject_toml_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test pyproject.toml renders with project name.

        All Python-version-dependent assertions derive their expected
        values from the SSOT (``runtime_pins``) through the Jinja2
        render path so that a version bump propagates automatically.
        """
        template = jinja_env.get_template("pyproject.toml.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "testproject" in output
        assert "[tool.poetry]" in output
        assert f'python = "{PYTHON_CONSTRAINT}"' in output
        assert f'Django = "{DJANGO_CONSTRAINT}"' in output
        assert 'django-stubs = "^6.0.7"' in output
        _ruff_target = f"py{PYTHON_VERSION.replace('.', '')}"
        assert f'target-version = "{_ruff_target}"' in output
        assert f'python_version = "{PYTHON_VERSION}"' in output

    def test_precommit_config_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .pre-commit-config renders the pinned hook toolchain."""
        template = jinja_env.get_template(".pre-commit-config.yaml.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "pre-commit/pre-commit-hooks" in output
        assert "rev: v6.0.0" in output
        assert "astral-sh/ruff-pre-commit" in output
        assert "rev: v0.15.12" in output
        # Explicit staged paths must still honor the managed-file exclusions.
        assert "args: [--fix, --force-exclude]" in output
        assert "args: [--force-exclude]" in output

    def test_github_ci_workflow_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test generated GitHub CI workflow renders the PostgreSQL tooling contract."""
        template = jinja_env.get_template("github/workflows/ci.yml.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "name: CI" in output
        assert "pytest --cov=testproject" in output
        assert "runs-on: ubuntu-24.04" in output
        assert f'python-version: ["{PYTHON_PATCH_VERSION}"]' in output
        assert "apt.postgresql.org" in output
        assert "apt.postgresql.org.asc" in output
        assert f"postgresql-client-{POSTGRES_VERSION}" in output
        assert (
            f'echo "/usr/lib/postgresql/{POSTGRES_VERSION}/bin" >> "$GITHUB_PATH"'
            in output
        )
        assert (
            f'test "$(command -v pg_dump)" = "/usr/lib/postgresql/{POSTGRES_VERSION}/bin/pg_dump"'
            in output
        )
        assert (
            f'test "$(command -v pg_restore)" = "/usr/lib/postgresql/{POSTGRES_VERSION}/bin/pg_restore"'
            in output
        )
        assert "pg_dump --version" in output
        assert "pg_restore --version" in output
        assert (
            f"if: matrix.python-version == '{PYTHON_PATCH_VERSION}' && "
            f"matrix.django-version == '{DJANGO_CI_MATRIX_VERSION}'" in output
        )
        assert "3.13" not in output
        assert "gpg --dearmor" not in output
        assert "gnupg" not in output

    def test_dockerfile_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test Dockerfile renders with project name."""
        template = jinja_env.get_template("Dockerfile.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "testproject" in output
        assert f"FROM python:{PYTHON_DOCKER_TAG}" in output

    def test_docker_compose_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test docker-compose.yml renders with project name."""
        template = jinja_env.get_template("docker-compose.yml.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "testproject" in output
        # Note: 'version:' field is obsolete in docker-compose v2+, so we don't check for it
        assert "services:" in output
        assert "db:" in output

    def test_dockerignore_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .dockerignore renders correctly."""
        template = jinja_env.get_template(".dockerignore.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "__pycache__" in output
        assert ".git" in output

    def test_env_example_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .env.example renders with project name."""
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "testproject" in output
        assert "SECRET_KEY=" in output

    def test_gitignore_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .gitignore renders correctly."""
        template = jinja_env.get_template(".gitignore.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "__pycache__" in output
        assert ".env" in output

    def test_editorconfig_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .editorconfig renders correctly."""
        template = jinja_env.get_template(".editorconfig.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "root = true" in output
        assert "indent_style" in output

    def test_db_init_sql_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test db/init.sql.j2 renders with runtime role and NOSUPERUSER/NOBYPASSRLS."""
        template = jinja_env.get_template("db/init.sql.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "testproject" in output
        assert QS_RUNTIME_DB_ROLE in output
        assert "GRANT CONNECT ON DATABASE" in output
        assert "NOSUPERUSER" in output
        assert "NOBYPASSRLS" in output
        assert "NOCREATEDB" in output
        assert "NOCREATEROLE" in output
        assert "GRANT USAGE ON SCHEMA public" in output
        assert "ALTER DEFAULT PRIVILEGES" in output
        assert "CREATE ROLE" in output
        assert "IF NOT EXISTS" in output
        # CR-T14-002: Sequence privileges for auto-increment primary keys
        assert "GRANT USAGE ON ALL SEQUENCES IN SCHEMA public" in output, (
            "init.sql should grant USAGE on all existing sequences"
        )
        assert "GRANT USAGE ON SEQUENCES TO" in output, (
            "init.sql should grant USAGE on future sequences via ALTER DEFAULT PRIVILEGES"
        )

    def test_operations_md_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test OPERATIONS.md.j2 renders with runtime role and operator guide."""
        template = jinja_env.get_template("OPERATIONS.md.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "testproject" in output
        assert QS_RUNTIME_DB_ROLE in output
        assert "GRANT CONNECT ON DATABASE" in output
        assert "QS_RUNTIME_DB_URL" in output
        assert "NOSUPERUSER" in output
        assert "NOBYPASSRLS" in output
        assert "migrations" in output.lower()
        # CR-T14-003: Narrowed claim — the DATABASE_URL bullet should not overstate
        # management-command coverage (the superuser table row still accurately
        # describes superuser capabilities, but the DATABASE_URL description should
        # only mention migrations).
        assert "used for migrations, management commands" not in output, (
            "OPERATIONS.md DATABASE_URL should not claim management-command coverage"
        )
        # CR-T14-002: Sequence privileges must appear in production SQL example
        assert "GRANT USAGE ON ALL SEQUENCES IN SCHEMA public" in output, (
            "OPERATIONS.md production SQL should include sequence usage grants"
        )
        assert "GRANT USAGE ON SEQUENCES TO" in output, (
            "OPERATIONS.md should include ALTER DEFAULT PRIVILEGES for sequences"
        )

    def test_operations_md_warns_generated_credentials_are_local_only(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Rendered operations guidance must prohibit shared use of defaults."""
        template = jinja_env.get_template("OPERATIONS.md.j2")
        output = template.render(test_context)
        output_lower = output.lower()

        assert "generated app-role names and" in output_lower
        assert "passwords are predictable defaults" in output_lower
        assert "local development" in output_lower
        assert "strong, unique, environment-managed credentials" in output_lower
        assert "before using this project in" in output_lower
        assert "shared environment" in output_lower
        assert "must not survive into shared environments" in output_lower
        assert "production" in output_lower

    def test_lint_script_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test scripts/lint.sh renders with package name."""
        template = jinja_env.get_template("scripts/lint.sh.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "mypy testproject/" in output

    def test_lint_script_uses_check_mode_only(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Lint script should validate formatting/linting without auto-fixing."""
        template = jinja_env.get_template("scripts/lint.sh.j2")
        output = template.render(test_context)
        assert "ruff check --fix" not in output
        assert "ruff check ." in output
        assert "ruff format --check ." in output
        assert "pnpm format:check" in output

    def test_lint_script_accepts_the_backend_alias_and_rejects_unknown_arguments(
        self, jinja_env: Environment, test_context: dict[str, str], tmp_path: Path
    ) -> None:
        """The helper keeps the historical backend flag and fails on a typo or empty argument."""
        template = jinja_env.get_template("scripts/lint.sh.j2")
        output = template.render(test_context)
        assert "--python | --backend" in output
        assert "Unknown argument" in output
        assert "exit 2" in output
        script = tmp_path / "lint.sh"
        script.write_text(output)
        script.chmod(0o755)
        rejected = subprocess.run(
            ["bash", str(script), ""],
            capture_output=True,
            text=True,
            check=False,
        )
        assert rejected.returncode == 2, rejected.stdout + rejected.stderr
        assert "Unknown argument" in rejected.stderr

    def test_start_sh_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test start.sh renders with package name and all required steps."""
        template = jinja_env.get_template("start.sh.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "#!/usr/bin/env bash" in output
        assert "testproject" in output
        assert "Step 1/5" in output
        assert "Step 2/5" in output
        assert "Step 3/5" in output
        assert "Step 4/5" in output
        assert "Step 5/5" in output

    def test_start_sh_migration_clears_runtime_url(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """predeploy.sh must clear the runtime URL during migration (CR-T14-004).

        The deployment environment has the restricted runtime URL set for the
        restricted runtime role.  Running ``migrate`` under that role would
        fail because the runtime role cannot run DDL.  The pre-deploy script
        must clear the package-owned runtime URL for the migration step so
        that the superuser DATABASE_URL is used.
        """
        template = jinja_env.get_template("predeploy.sh.j2")
        output = template.render(test_context)

        assert (
            '"${runtime_database_url_env_name}=" python manage.py migrate' in output
        ), "predeploy.sh should clear the runtime URL for migrations"
        assert "cannot run DDL" in output, (
            "predeploy.sh should explain why the runtime URL is cleared"
        )
        assert "QS_RUNTIME_DB_URL" not in output

    def test_start_sh_superuser_setup(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test start.sh contains idiomatic superuser creation via env vars."""
        template = jinja_env.get_template("start.sh.j2")
        output = template.render(test_context)
        assert "DJANGO_SUPERUSER_USERNAME" in output
        assert "DJANGO_SUPERUSER_EMAIL" in output
        assert "DJANGO_SUPERUSER_PASSWORD" in output
        assert "create_superuser" in output
        assert "already exists, skipping" in output

    def test_start_sh_superuser_is_nonfatal(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test superuser step does not abort deployment on failure."""
        template = jinja_env.get_template("start.sh.j2")
        output = template.render(test_context)
        # A failure in the superuser step should not kill the process
        assert "|| echo" in output
        assert "non-fatal" in output

    def test_start_sh_gunicorn_uses_package_name(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test Gunicorn is started with the rendered package name."""
        template = jinja_env.get_template("start.sh.j2")
        output = template.render(test_context)
        assert "gunicorn testproject.wsgi:application" in output

    def test_start_sh_gunicorn_worker_precedence(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """start.sh should prefer GUNICORN_WORKERS, then WEB_CONCURRENCY, then 1."""
        template = jinja_env.get_template("start.sh.j2")
        output = template.render(test_context)

        assert 'gunicorn_workers="${GUNICORN_WORKERS:-${WEB_CONCURRENCY:-1}}"' in output
        assert '--workers "${gunicorn_workers}"' in output
        assert "--workers 4" not in output

    def test_start_sh_gunicorn_threads_default(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """start.sh should run 4 threads per worker unless GUNICORN_THREADS is set."""
        template = jinja_env.get_template("start.sh.j2")
        output = template.render(test_context)

        assert 'gunicorn_threads="${GUNICORN_THREADS:-4}"' in output
        assert '--threads "${gunicorn_threads}"' in output

    def test_operations_guide_documents_gunicorn_sizing(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """OPERATIONS.md should name the sizing variables start.sh reads."""
        operations = _render_template(jinja_env, "OPERATIONS.md.j2", test_context)

        assert "## Concurrency" in operations
        for variable in ("GUNICORN_THREADS", "GUNICORN_WORKERS", "WEB_CONCURRENCY"):
            assert f"`{variable}`" in operations
