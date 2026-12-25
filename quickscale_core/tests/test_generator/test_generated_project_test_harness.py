"""Focused regressions for the generated project's test entrypoints."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from jinja2 import Environment, FileSystemLoader

import quickscale_core
from quickscale_core.generator.runtime_database import runtime_db_template_context
from quickscale_core.manifest.loader import load_project_contract_vintage
from quickscale_core.generator.runtime_pins import (
    DJANGO_CI_MATRIX_VERSION,
    DJANGO_CONSTRAINT,
    POSTGRES_PATCH_VERSION,
    POSTGRES_VERSION,
    PYTHON_CONSTRAINT,
    PYTHON_PATCH_VERSION,
    PYTHON_VERSION,
    QS_CORE_PIN,
    QS_UI_PIN,
)


def _render(template_name: str, **overrides: object) -> str:
    """Render one generated-project template with the generator's sample context."""
    core_dir = Path(quickscale_core.__file__).resolve().parent
    environment = Environment(
        loader=FileSystemLoader(str(core_dir / "generator" / "templates"))
    )
    context: dict[str, object] = {
        "project_name": "testproject",
        "package_name": "testproject",
        "theme": "showcase_react",
        "python_version": PYTHON_VERSION,
        "python_patch_version": PYTHON_PATCH_VERSION,
        "python_constraint": PYTHON_CONSTRAINT,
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
    from quickscale_core.generator.project_blocks import render_project_block_content

    blocks = render_project_block_content(
        context.get("selected_modules"), package_name="testproject"
    )
    context.update(
        {
            "module_make": blocks.make,
            "module_ci_test_env": blocks.ci_test_env,
            "module_ci_steps": blocks.ci_steps,
            "module_ci_jobs": blocks.ci_jobs,
            "module_compose_environment": blocks.compose_environment,
            "compose_frontend_install": blocks.compose_frontend_install,
            "dockerfile_frontend_install": blocks.dockerfile_frontend_install,
            "dockerfile_frontend_build_output": blocks.dockerfile_frontend_build_output,
        }
    )
    return environment.get_template(template_name).render(context)


def _ci_step(output: str, name: str, next_name: str) -> str:
    """Return the rendered CI step between two step names."""
    return output.split(name, 1)[1].split(next_name, 1)[0]


def test_pytest_configuration_collects_only_project_tests() -> None:
    """The generated suite must not collect the embedded modules' own tests."""
    output = _render("pyproject.toml.j2")

    assert 'testpaths = ["tests"]' in output


def test_makefile_test_target_allows_the_test_database_role() -> None:
    """A project with orgs needs the BYPASSRLS test escape hatch on `make test`."""
    output = _render("Makefile.j2", selected_modules=["auth", "orgs"])

    assert "QS_TEST_ENV := QS_ALLOW_BYPASSRLS=1" in output
    assert "$(QS_TEST_ENV) poetry run pytest" in output

    output_without_orgs = _render("Makefile.j2", selected_modules=["auth"])

    assert "QS_ALLOW_BYPASSRLS" not in output_without_orgs
    # The generic recipe still runs; the managed variable expands to nothing.
    assert "$(QS_TEST_ENV) poetry run pytest" in output_without_orgs


def test_tenant_isolation_target_migration_uses_the_privileged_command() -> None:
    """The target's prerequisite migration needs the sanctioned orgs exemption."""
    output = _render("Makefile.j2", selected_modules=["auth", "orgs"])

    assert (
        "QS_RUNTIME_DB_URL='' QS_PRIVILEGED_COMMAND=migrate "
        "poetry run python manage.py migrate" in output
    )


def test_readme_direct_pytest_commands_allow_the_test_database_role() -> None:
    """A direct pytest command must carry the same test-only allowance."""
    output = _render("README.md.j2")

    assert "QS_ALLOW_BYPASSRLS=1 poetry run pytest" in output


def test_ci_test_and_migration_steps_allow_the_test_database_role() -> None:
    """The generated CI must pass the same escape hatch its test role needs."""
    output = _render("github/workflows/ci.yml.j2", selected_modules=["auth", "orgs"])

    test_step = _ci_step(output, "Run tests with coverage", "Upload coverage")
    assert "pytest --cov=testproject" in test_step
    assert 'QS_ALLOW_BYPASSRLS: "1"' in test_step

    migration_step = _ci_step(output, "Run migrations", "Run tenant isolation")
    assert 'QS_ALLOW_BYPASSRLS: "1"' in migration_step

    output_without_orgs = _render(
        "github/workflows/ci.yml.j2", selected_modules=["auth"]
    )
    test_step_without_orgs = _ci_step(
        output_without_orgs, "Run tests with coverage", "Upload coverage"
    )
    assert "QS_ALLOW_BYPASSRLS" not in test_step_without_orgs
    assert "Run migrations" not in output_without_orgs


def test_ci_frontend_job_has_no_job_level_guard() -> None:
    """GitHub rejects hashFiles at job scope, so the job must run unconditionally."""
    output = _render("github/workflows/ci.yml.j2")

    assert "frontend-lint:" in output
    assert "if: ${{ hashFiles('frontend/package.json')" not in output
    job_header = output.split("  frontend-lint:", 1)[1].split("    steps:", 1)[0]
    assert "if:" not in job_header
    for command in ("pnpm lint", "pnpm type-check", "pnpm test:coverage"):
        assert command in output.split("  frontend-lint:", 1)[1]


def test_makefile_tenant_isolation_target_requires_the_runtime_role() -> None:
    """The behavioural isolation target runs only with a required runtime role."""
    output = _render("Makefile.j2", selected_modules=["auth", "orgs"])

    assert "test-tenant-isolation:" in output
    assert (
        "QS_REQUIRE_TENANT_ISOLATION=1 poetry run pytest "
        "tests/test_tenant_isolation.py -m tenant_isolation -o addopts=" in output
    )

    output_without_orgs = _render("Makefile.j2", selected_modules=["auth"])

    assert "test-tenant-isolation:" not in output_without_orgs


def test_ci_e2e_job_runs_the_generated_playwright_checks() -> None:
    """The generated workflow runs the browser checks on a migrated database."""
    output = _render("github/workflows/ci.yml.j2")

    assert "\n  e2e:\n" in output
    job = output.split("\n  e2e:\n", 1)[1].split(
        "\n  # QuickScale module CI jobs (managed)", 1
    )[0]
    assert "DATABASE_URL: postgres://postgres@localhost/postgres" in job
    for command in (
        "poetry run python manage.py migrate --noinput",
        "pnpm build",
        "pnpm exec playwright install --with-deps chromium",
        "pnpm test:e2e --project=chromium",
    ):
        assert command in job
    assert "http://127.0.0.1:8000/healthcheck/" in job
    assert "http://127.0.0.1:5173/static/frontend/src/index.css" in job
    assert 'QS_ALLOW_BYPASSRLS: "1"' in job


def test_ci_e2e_job_runs_the_generated_lighthouse_lane() -> None:
    """The generated workflow audits the step-5 public pages and keeps reports."""
    output = _render("github/workflows/ci.yml.j2")
    job = output.split("\n  e2e:\n", 1)[1].split(
        "\n  # QuickScale module CI jobs (managed)", 1
    )[0]

    assert job.index("pnpm test:e2e --project=chromium") < job.index(
        "node e2e/lighthouse-pages.mjs"
    )
    assert (
        "node e2e/lighthouse-pages.mjs > "
        '"$RUNNER_TEMP/quickscale-lighthouse-paths.txt"' in job
    )
    assert "pnpm dlx @lhci/cli@0.16.1 autorun --config=./e2e/lighthouserc.cjs" in job
    assert "CHROME_PATH" in job
    assert job.index("autorun --config=./e2e/lighthouserc.cjs") < job.index(
        "node e2e/lighthouse-ttfb.cjs"
    )
    assert "if: always()" in job
    assert "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9" in job
    assert "name: lighthouse-performance-reports" in job
    assert "path: frontend/node_modules/.cache/lighthouseci" in job


def test_generated_lighthouse_lane_uses_median_public_page_budgets() -> None:
    """The lane reuses the step-5 list and warns on the median of three runs."""
    core_dir = Path(quickscale_core.__file__).resolve().parent
    e2e_dir = core_dir / "generator" / "templates" / "themes" / "showcase_react" / "e2e"

    page_list = (e2e_dir / "lighthouse-pages.mjs").read_text()
    assert "from './public-pages.ts'" in page_list
    assert "PUBLIC_PAGES" in page_list
    assert "parseModuleFlags" in page_list
    assert "qs-modules" in page_list
    assert "console.log(path)" in page_list

    config = (e2e_dir / "lighthouserc.cjs").read_text()
    assert "numberOfRuns: 3" in config
    assert config.count("aggregationMethod: 'median'") == 3
    for audit, budget in (
        ("largest-contentful-paint", "2500"),
        ("cumulative-layout-shift", "0.1"),
        ("total-blocking-time", "200"),
    ):
        assert f"'{audit}': [" in config, audit
        assert f"maxNumericValue: {budget}" in config, audit
    assert "'server-response-time': [" not in config
    assert "outputDir: './node_modules/.cache/lighthouseci'" in config

    ttfb = (e2e_dir / "lighthouse-ttfb.cjs").read_text()
    assert "'server-response-time'" in ttfb
    assert "BUDGET_MS = 800" in ttfb
    assert "median(runs)" in ttfb


def test_lighthouse_adoption_step_names_every_generated_lane_file() -> None:
    """An existing project's adoption instructions list every lane file it copies."""
    declaration = load_project_contract_vintage()
    steps = {step.id: step for step in declaration.steps}
    adoption = "\n".join(
        steps["sa401b-generated-lighthouse-budgets"].manual_adoption_steps
    )

    for path in (
        ".github/workflows/ci.yml",
        "frontend/e2e/lighthouse-pages.mjs",
        "frontend/e2e/lighthouserc.cjs",
        "frontend/e2e/lighthouse-ttfb.cjs",
    ):
        assert path in adoption, path


def test_ci_tenant_isolation_lane_provisions_and_runs_the_restricted_role() -> None:
    """The generated lane migrates once, creates the role, then runs the suite."""
    output = _render("github/workflows/ci.yml.j2", selected_modules=["auth", "orgs"])

    assert "  tenant-isolation:" in output
    job = output.split("  tenant-isolation:", 1)[1].split("  frontend-lint:", 1)[0]
    assert (
        "CREATE ROLE quickscale_test_runtime LOGIN CREATEDB NOSUPERUSER "
        "NOBYPASSRLS NOCREATEROLE;" in job
    )
    assert "ALTER ROLE quickscale_test_runtime" in job
    assert (
        "QS_RUNTIME_DB_URL: postgres://quickscale_test_runtime@localhost:5432/postgres"
        in job
    )
    assert "make test-tenant-isolation" in job
    assert "QS_ALLOW_BYPASSRLS" not in job
    assert (
        job.index("Run migrations once")
        < job.index("Create restricted runtime role")
        < job.index("Run two-organization isolation test")
    )

    migration_step = _ci_step(
        job, "Run migrations once", "Create restricted runtime role"
    )
    assert 'QS_RUNTIME_DB_URL: ""' in migration_step
    assert "QS_PRIVILEGED_COMMAND: migrate" in migration_step

    output_without_orgs = _render(
        "github/workflows/ci.yml.j2", selected_modules=["auth"]
    )

    assert "tenant-isolation:" not in output_without_orgs


def test_generated_tenant_isolation_test_fails_when_the_role_is_absent() -> None:
    """The rendered suite fails, rather than skips, in the required lane."""
    output = _render("tests/test_tenant_isolation.py.j2")

    compile(output, "tests/test_tenant_isolation.py", "exec")
    assert "pytest.fail(" in output
    assert "The lane must fail, not skip" in output
    assert (
        "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
        in output
    )
    assert "user=request.user, organization=organization" in output
    assert "organization=organization" in output
    assert 'create(name="Org A", slug="org-a")' in output
    assert 'create(name="Org B", slug="org-b")' in output


def test_generated_conftest_registers_and_deselects_the_isolation_marker() -> None:
    """The generated harness keeps the lane out of the ordinary test run."""
    output = _render("tests/conftest.py.j2")

    compile(output, "tests/conftest.py", "exec")
    assert "pytest_collection_modifyitems" in output
    assert "tenant_isolation" in output
    assert "QS_REQUIRE_TENANT_ISOLATION" in output


def test_generated_performance_budget_suite_covers_the_public_pages() -> None:
    """The generated suite checks assets and SQL caps on the step-5 pages."""
    output = _render("tests/test_performance_budgets.py.j2")

    namespace: dict[str, Any] = {}
    exec(compile(output, "tests/test_performance_budgets.py", "exec"), namespace)
    assert set(namespace["PUBLIC_PATHS"]) == set(namespace["MAX_QUERIES"])
    assert all(isinstance(cap, int) for cap in namespace["MAX_QUERIES"].values())
    for path in (
        "/social/",
        "/social/embeds/",
        "/billing/pricing/",
        "/blog/",
        "/listings/",
        "/listings/?status=published",
        "/accounts/login/",
    ):
        assert f'"{path}"' in output
    assert "django_assert_max_num_queries" in output
    assert "MAX_QUERIES" in output
    assert "Resolver404" in output


def test_generated_performance_budget_allowlist_rejects_seeded_assets() -> None:
    """A seeded extra script or stylesheet fails the generated asset check."""
    output = _render("tests/test_performance_budgets.py.j2")
    namespace: dict[str, Any] = {}
    exec(compile(output, "tests/test_performance_budgets.py", "exec"), namespace)
    asset_violations = cast(Any, namespace["asset_violations"])

    shell = (
        '<script src="/static/django_htmx/htmx-2.min.js"></script>'
        '<script src="/static/frontend/assets/alpine.js"></script>'
        '<script src="/static/frontend/assets/analytics.js"></script>'
        '<script src="/static/quickscale_ui/js/qs-ui.js"></script>'
        '<link rel="stylesheet" href="/static/frontend/assets/index.css">'
    )
    assert (
        asset_violations(shell, debug=False, frontend_origin="http://localhost:5173")
        == []
    )

    seeded_script = (
        shell + '<script src="/static/frontend/assets/seeded-extra.js"></script>'
    )
    assert asset_violations(
        seeded_script, debug=False, frontend_origin="http://localhost:5173"
    ) == [
        "script '/static/frontend/assets/seeded-extra.js' is not in the "
        "public-page allowlist"
    ]

    seeded_stylesheet = (
        shell + '<link rel="stylesheet" href="https://cdn.example.com/seeded.css">'
    )
    violations = asset_violations(
        seeded_stylesheet, debug=False, frontend_origin="http://localhost:5173"
    )
    assert violations and "cdn.example.com" in violations[0]

    seeded_chunk = '<script src="/static/quickscale_ui/js/vendor-chunk.js"></script>'
    assert asset_violations(
        seeded_chunk, debug=False, frontend_origin="http://localhost:5173"
    )

    seeded_single_quotes = (
        "<script SRC='/static/frontend/assets/seeded-single.js'></script>"
    )
    assert asset_violations(
        seeded_single_quotes, debug=False, frontend_origin="http://localhost:5173"
    )

    seeded_unquoted = "<script src=/static/frontend/assets/seeded-unquoted.js></script>"
    assert asset_violations(
        seeded_unquoted, debug=False, frontend_origin="http://localhost:5173"
    )


def test_generated_public_caching_suite_covers_the_acceptance() -> None:
    """The generated suite checks both caching states and the private paths."""
    output = _render("tests/test_public_caching.py.j2")

    compile(output, "tests/test_public_caching.py", "exec")
    assert "QS_PUBLIC_CACHING=True" in output
    assert "QS_PUBLIC_CACHING=False" in output
    for path in (
        "/social/",
        "/social/embeds/",
        "/billing/pricing/",
        "/blog/",
        "/listings/",
        "/listings/?status=published",
    ):
        assert f'"{path}"' in output
    assert "/accounts/login/" in output
    assert "SESSION_COOKIE_NAME" in output
    assert "force_login" in output
    assert "PUBLIC_CACHE_CONTROL" in output
    assert "PRIVATE_CACHE_CONTROL" in output
    assert '"Set-Cookie" not in response' in output
    assert "assert not response.cookies" in output
    assert "_is_marked" in output
    assert "PublicCacheMixin" in output


def test_generated_public_caching_skips_the_unmarked_social_fallback() -> None:
    """A resolved theme fallback is not treated as a marked module page."""
    output = _render("tests/test_public_caching.py.j2")

    namespace: dict[str, Any] = {}
    exec(compile(output, "tests/test_public_caching.py", "exec"), namespace)
    is_marked = cast(Any, namespace["_is_marked"])
    public_cache_mixin = cast(Any, namespace["PublicCacheMixin"])

    class MarkedView(public_cache_mixin):
        pass

    class FallbackView:
        pass

    namespace["resolve"] = lambda path: SimpleNamespace(
        func=SimpleNamespace(view_class=FallbackView)
    )
    assert is_marked("/social/") is False

    namespace["resolve"] = lambda path: SimpleNamespace(
        func=SimpleNamespace(view_class=MarkedView)
    )
    assert is_marked("/social/") is True

    def missing(path: str) -> Any:
        raise namespace["Resolver404"]("missing")

    namespace["resolve"] = missing
    assert is_marked("/social/") is False


def test_generated_performance_budget_accepts_the_development_stylesheet() -> None:
    """The DEBUG shell's cross-origin Vite stylesheet is the one allowed origin."""
    output = _render("tests/test_performance_budgets.py.j2")
    namespace: dict[str, Any] = {}
    exec(compile(output, "tests/test_performance_budgets.py", "exec"), namespace)
    asset_violations = cast(Any, namespace["asset_violations"])

    stylesheet = (
        '<link rel="stylesheet" '
        'href="http://localhost:5173/static/frontend/src/index.css">'
    )
    assert (
        asset_violations(
            stylesheet, debug=True, frontend_origin="http://localhost:5173"
        )
        == []
    )
    assert asset_violations(
        stylesheet, debug=False, frontend_origin="http://localhost:5173"
    )
    assert asset_violations(
        stylesheet, debug=True, frontend_origin="http://127.0.0.1:5173"
    )


def test_generated_performance_budget_accounts_for_the_orgs_marker_query() -> None:
    """Orgs-enabled budgets allow the guard's one read; no-orgs budgets stay exact."""
    output = _render("tests/test_performance_budgets.py.j2")
    namespace: dict[str, Any] = {}
    exec(compile(output, "tests/test_performance_budgets.py", "exec"), namespace)
    assert namespace["MAX_QUERIES"]["/accounts/login/"] == 0

    budgets_seen: list[int] = []

    @contextmanager
    def fake_assert_max_num_queries(budget: int) -> Iterator[None]:
        budgets_seen.append(budget)
        yield

    class _Client:
        def get(self, _path: str) -> SimpleNamespace:
            return SimpleNamespace(status_code=200)

    namespace["resolve"] = lambda _path: object()
    query_budget_test = cast(Any, namespace["test_public_page_query_budget"])
    for module_middleware, expected in (
        (["quickscale_modules_orgs.middleware.RestoreMaintenanceMiddleware"], 1),
        ([], 0),
    ):
        namespace["settings"] = SimpleNamespace(MODULE_MIDDLEWARE=module_middleware)
        budgets_seen.clear()
        query_budget_test(_Client(), fake_assert_max_num_queries, "/accounts/login/")
        assert budgets_seen == [expected]
