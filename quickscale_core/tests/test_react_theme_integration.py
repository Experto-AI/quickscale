"""Integration tests for the generated starter theme (``showcase_react``).

retired the React SPA. The theme now emits Django templates on the
QuickScale UI kit plus a build-time stylesheet, Alpine runtime and analytics
module; the installed modules own their own server-rendered pages.
These tests pin the generated surface and keep the SPA from returning.
"""

import json
import re
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

import quickscale_ui

from quickscale_core.generator import ProjectGenerator
from quickscale_core.generator.runtime_pins import POSTGRES_VERSION
from quickscale_core.runtime.seam import seam_module_flags, seam_modules
from quickscale_core.runtime.seo import build_seo


def _run_frontend_command(
    command: list[str], *, cwd: Path, timeout: int
) -> subprocess.CompletedProcess[str]:
    """Run one generated-frontend command in its own directory."""
    return subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _is_node_network_failure(output: str) -> bool:
    """Detect common package-registry network failures."""
    lowered = output.lower()
    return any(
        marker in lowered
        for marker in (
            "eai_again",
            "econnrefused",
            "enotfound",
            "err_pnpm_meta_fetch_fail",
            "etimedout",
        )
    )


@pytest.mark.integration
class TestStarterThemeGeneration:
    """Test complete starter-theme project generation."""

    def test_theme_emits_server_rendered_pages(self, tmp_path):
        """The generated project carries the Django-rendered theme pages."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_server_pages"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        templates = output_path / "templates"
        for template_name in (
            "base.html",
            "dashboard.html",
            "profile.html",
            "settings.html",
        ):
            assert (templates / template_name).exists(), template_name
        assert not (templates / "index.html").exists()

        base = (templates / "base.html").read_text()
        assert "{% qs_header %}" in base
        assert "{% qs_messages %}" in base
        assert "{% qs_theme_toggle %}" in base
        assert "{% qs_header_actions %}" in base
        assert "{% qs_page_metadata %}" in base
        assert "{% qs_shell_head %}" in base
        assert "{% qs_shell_scripts %}" in base
        assert "{% qs_shell_banner %}" in base
        assert 'const key = "qs-theme";' not in base
        assert "theme-storage" not in base
        assert 'name="qs-modules"' in base
        assert "frontend/assets/analytics.js" in base
        # The SPA seam tag library is gone.
        assert "quickscale_seam" not in base
        assert "seam_config_json" not in base

        dashboard = (templates / "dashboard.html").read_text()
        assert '{% extends "base.html" %}' in dashboard
        assert "Welcome to" in dashboard
        assert "enabled_modules" in dashboard
        assert ">Profile<" not in dashboard

    def test_theme_no_longer_emits_the_spa(self, tmp_path):
        """The React shell, pages, components, hooks, tests and seam are gone."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_retired_spa"
        generator.generate("react_retired_spa", output_path)

        frontend = output_path / "frontend"
        for retired in (
            "index.html",
            "src/App.tsx",
            "src/main.tsx",
            "src/renderQuickScaleRoot.tsx",
            "src/quickscaleSeam.d.ts",
            "src/quickscaleSeam.keys.ts",
            "src/quickscaleSeam.hooks.ts",
            "src/pages/Dashboard.tsx",
            "src/components/layout/Sidebar.tsx",
            "src/hooks/useModules.ts",
            "src/lib/analytics.ts",
            "src/stores/themeStore.ts",
            "src/test/App.test.tsx",
        ):
            assert not (frontend / retired).exists(), retired

        assert (frontend / "src" / "index.css").exists()
        assert (frontend / "src" / "alpine.ts").exists()
        assert (frontend / "src" / "analytics.ts").exists()
        assert (frontend / "src" / "quickscaleAnalytics.ts").exists()
        assert (frontend / "src" / "posthog-js.d.ts").exists()
        assert (frontend / "src" / "analyticsOverrides.ts").exists()

    def test_react_theme_prettier_config_matches_templates(self, tmp_path):
        """Prettier config should match generated source style."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_prettier_config_test"
        generator.generate("react_prettier_config_test", output_path)

        config = json.loads((output_path / "frontend" / ".prettierrc").read_text())

        assert config["semi"] is False
        assert config["singleQuote"] is True

    def test_react_theme_package_json_has_required_dependencies(self, tmp_path):
        """Package.json keeps the island kit and analytics, drops the SPA stack."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_deps_test"
        generator.generate("react_deps_test", output_path)

        package = json.loads((output_path / "frontend" / "package.json").read_text())
        assert re.fullmatch(r"pnpm@11\.\d+\.\d+", package.get("packageManager", ""))

        deps = package.get("dependencies", {})
        # React remains for islands only; the SPA-only stack is gone.
        assert "react" in deps
        assert "react-dom" in deps
        for retired in (
            "react-router-dom",
            "@tanstack/react-query",
            "zustand",
            "react-hook-form",
            "@hookform/resolvers",
            "zod",
            "motion",
        ):
            assert retired not in deps, retired
        assert "@alpinejs/csp" in deps
        assert "posthog-js" in deps
        assert "class-variance-authority" in deps
        assert "clsx" in deps
        assert "tailwind-merge" in deps
        assert "lucide-react" in deps

        dev_deps = package.get("devDependencies", {})
        assert "typescript" in dev_deps
        assert "vite" in dev_deps
        assert "@vitejs/plugin-react" in dev_deps
        assert "vitest" in dev_deps
        assert "@playwright/test" in dev_deps
        assert "@axe-core/playwright" in dev_deps
        assert "tailwindcss" in dev_deps
        assert re.fullmatch(r"\^24\.\d+\.\d+", dev_deps["@types/node"])
        assert re.fullmatch(r"\^6\.\d+\.\d+", dev_deps["@vitejs/plugin-react"])
        assert re.fullmatch(r"\^6\.\d+\.\d+", dev_deps["typescript"])
        # The Vite floor admits no advisory-affected release, and the lock
        # resolves the fixed Vite/Rolldown pair it relies on.
        assert dev_deps["vite"] == "^8.3.7"
        lockfile = (output_path / "frontend" / "pnpm-lock.yaml").read_text()
        assert "specifier: ^8.3.7" in lockfile
        assert "vite@8.3.7" in lockfile
        assert "rolldown@1.2.19" in lockfile
        assert "vite@8.3.4" not in lockfile
        assert "rolldown@1.2.13" not in lockfile

    def test_react_theme_pnpm_workspace_allows_reviewed_build_scripts(self, tmp_path):
        """pnpm workspace config should allow the reviewed dependency build scripts."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_pnpm_workspace_test"
        generator.generate("react_pnpm_workspace_test", output_path)

        pnpm_workspace = (output_path / "frontend" / "pnpm-workspace.yaml").read_text()

        assert "allowBuilds:" in pnpm_workspace
        assert "core-js: true" in pnpm_workspace
        assert "protobufjs: true" in pnpm_workspace

    def test_react_theme_vite_config_correct(self, tmp_path):
        """Vite builds the stylesheet and runtime modules, not an SPA host."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_vite_test"
        generator.generate("react_vite_test", output_path)

        vite_config = (output_path / "frontend" / "vite.config.ts").read_text()

        assert "tailwindcss()" in vite_config
        assert "react()" in vite_config
        assert "outDir" in vite_config
        assert "entryFileNames" in vite_config
        assert "assetFileNames" in vite_config
        assert "index: path.resolve(__dirname, 'src/index.css')" in vite_config
        assert "alpine: path.resolve(__dirname, 'src/alpine.ts')" in vite_config
        assert "analytics: path.resolve(__dirname, 'src/analytics.ts')" in vite_config
        assert "index.html" not in vite_config
        assert "'/_quickscale'" in vite_config
        assert "QS_DEV_PROXY_ROUTES" in vite_config
        assert "'/social'" not in vite_config

    def test_react_theme_tailwind4_design_layer(self, tmp_path):
        """The design layer is the Tailwind 4 entry with oklch tokens."""
        generator = ProjectGenerator(
            theme="showcase_react", selected_modules=["blog", "crm"]
        )
        output_path = tmp_path / "react_tailwind4_test"
        generator.generate("react_tailwind4_test", output_path)

        frontend = output_path / "frontend"
        tokens = (frontend / "design" / "tokens.css").read_text()
        entry = (frontend / "src" / "index.css").read_text()
        shell = (output_path / "templates" / "base.html").read_text()
        sources = (frontend / "src" / "quickscaleSources.css").read_text()
        package = json.loads((frontend / "package.json").read_text())

        assert '@import "tailwindcss";' in tokens
        assert "@theme inline" in tokens
        assert "--color-background: var(--background);" in tokens
        assert "oklch(" in tokens
        assert "hsl(var(" not in tokens
        assert "@custom-variant dark" in tokens
        assert not (frontend / "design" / "tailwind.preset.js").exists()
        assert not (frontend / "tailwind.config.js").exists()

        assert '@import "../design/tokens.css";' in entry
        assert '@import "./quickscaleSources.css";' in entry

        assert '@source "../../templates";' in sources
        assert '@source "../../modules/blog";' in sources
        assert '@source "../../modules/crm";' in sources
        assert '@source "./islands";' in sources

        dev_deps = package["devDependencies"]
        assert dev_deps["tailwindcss"].startswith("^4.")
        assert dev_deps["@tailwindcss/vite"].startswith("^4.")
        assert "tailwindcss-animate" in dev_deps
        assert "autoprefixer" not in dev_deps
        assert "postcss" not in dev_deps

        assert "hsl(var(" not in shell
        assert "<style>" not in shell
        assert "{% qs_main %}" in shell

    def test_react_theme_ships_the_managed_island_registry_and_shims(self, tmp_path):
        """A declared module island gets a Vite entry and loads only on its page."""
        generator = ProjectGenerator(theme="showcase_react", selected_modules=["blog"])
        project_name = "react_island_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        frontend = output_path / "frontend"
        registry = (frontend / "src" / "quickscaleIslands.ts").read_text()
        shim_path = (
            frontend / "src" / "islands" / "quickscale" / "qs-blog-reading-progress.ts"
        )
        vite_config = (frontend / "vite.config.ts").read_text()
        sources = (frontend / "src" / "quickscaleSources.css").read_text()
        base_shell = (output_path / "templates" / "base.html").read_text()

        assert "qs-blog-reading-progress" in registry
        assert "src/islands/quickscale/qs-blog-reading-progress.ts" in registry
        assert shim_path.is_file()
        assert (
            "import '../../../../modules/blog/islands/reading_progress.tsx'"
            in shim_path.read_text()
        )
        assert "QS_ISLAND_ENTRIES" in vite_config
        assert "quickscale-island-dependencies" in vite_config
        assert "src/islands" in vite_config
        assert '@source "../../modules/blog/islands/reading_progress.tsx";' in sources
        assert "vite_asset" not in base_shell
        assert "quickscaleIslands" not in base_shell

    def test_react_theme_tsconfig_correct(self, tmp_path):
        """TypeScript config should have correct settings."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_ts_test"
        generator.generate("react_ts_test", output_path)

        content = (output_path / "frontend" / "tsconfig.json").read_text()

        assert '"strict": true' in content or '"strict":true' in content
        assert '"jsx"' in content
        assert "react" in content.lower()
        assert '"paths"' in content or '"baseUrl"' in content
        assert '"baseUrl"' not in content
        # Module island entries live outside the frontend workspace, so the
        # React and React DOM declarations must resolve from the frontend's
        # node_modules; without these paths, tsc -b fails on the blog island.
        assert '"react": ["./node_modules/@types/react"]' in content
        assert '"react-dom": ["./node_modules/@types/react-dom"]' in content

    def test_react_theme_shadcn_components_json_correct(self, tmp_path):
        """components.json should have correct shadcn/ui configuration."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_shadcn_test"
        generator.generate("react_shadcn_test", output_path)

        components = json.loads(
            (output_path / "frontend" / "components.json").read_text()
        )

        assert "style" in components
        assert "aliases" in components

    def test_react_theme_django_templates_configured(self, tmp_path):
        """The generated project renders the theme pages through Django."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_django_test"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        templates = output_path / "templates"
        dashboard = (templates / "dashboard.html").read_text()
        profile = (templates / "profile.html").read_text()
        settings_page = (templates / "settings.html").read_text()

        for content in (dashboard, profile, settings_page):
            assert '{% extends "base.html" %}' in content
            assert "{% load qs_ui %}" in content
        assert "{% qs_card %}" in dashboard
        assert "modules.auth" in profile
        assert "/accounts/" not in profile
        assert "enabled_modules" in settings_page
        assert "frontend/assets/index.js" not in dashboard + profile + settings_page

    def test_react_theme_dockerfile_includes_frontend_build(self, tmp_path):
        """Dockerfile should include the frontend asset build stage."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_docker_test"
        generator.generate("react_docker_test", output_path)

        dockerfile = (output_path / "Dockerfile").read_text()

        assert "node" in dockerfile.lower()
        assert "pnpm" in dockerfile
        assert re.search(r"RUN\s+npm\s", dockerfile) is None
        assert "pnpm-workspace.yaml" in dockerfile
        assert dockerfile.index("pnpm-workspace.yaml") < dockerfile.index(
            "pnpm install"
        )
        assert "staticfiles" in dockerfile or "static" in dockerfile
        assert f"postgresql-client-{POSTGRES_VERSION}" in dockerfile
        assert "apt.postgresql.org" in dockerfile
        assert "apt.postgresql.org.asc" in dockerfile
        assert "gpg --dearmor" not in dockerfile
        assert "gnupg" not in dockerfile

    def test_react_theme_scripts_configured(self, tmp_path):
        """Package.json scripts should be properly configured."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_scripts_test"
        generator.generate("react_scripts_test", output_path)

        package = json.loads((output_path / "frontend" / "package.json").read_text())
        scripts = package.get("scripts", {})

        for script in ("dev", "build", "test", "lint"):
            assert script in scripts
        assert "vite" in scripts["dev"]
        assert "tsc" in scripts["build"] or "typescript" in scripts["build"]

    def test_react_theme_routes_are_server_rendered(self, tmp_path):
        """The generated URLconf declares the theme pages and no SPA shell."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_server_routes"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        urls_py = (output_path / project_name / "urls.py").read_text()
        views_py = (output_path / project_name / "views.py").read_text()
        modules_py = (output_path / project_name / "urls_modules.py").read_text()
        runtime_urls = (
            Path(__file__).resolve().parents[2]
            / "quickscale_core"
            / "src"
            / "quickscale_core"
            / "runtime"
            / "urls.py"
        ).read_text()

        assert 'template_name="dashboard.html"' in views_py
        assert 'template_name="profile.html"' in views_py
        assert 'template_name="settings.html"' in views_py
        assert (
            "from quickscale_ui.pages import NoIndexPageMixin, PublicPageMixin"
            in views_py
        )
        assert "class HomeView(PublicPageMixin, TemplateView)" in views_py
        assert "class AppPageView(NoIndexPageMixin, TemplateView)" in views_py
        assert (
            "from quickscale_core.runtime import absolute_public_url, build_seo"
            in views_py
        )
        assert "build_seo(" in views_py
        assert (
            'home_view = HomeView.as_view(template_name="dashboard.html")' in views_py
        )
        assert "react_shell_view" not in views_py
        assert 'path("", views.home_view, name="home")' in urls_py
        assert 'path("profile/", views.profile_view, name="profile")' in urls_py
        assert 'path("settings/", views.settings_view, name="settings")' in urls_py
        assert "SPA_MODULE_URLPATTERNS" not in modules_py
        assert "react_shell_view" not in modules_py
        assert "compose_managed_urlpatterns(" in modules_py
        assert "spa=" not in modules_py

        compose_body = runtime_urls.split("def compose_managed_urlpatterns", 1)[1]
        assert "*pre_home," in compose_body
        assert "*_social_urlpatterns()," in compose_body
        assert "*post_home" in compose_body
        assert "_shell_urlpatterns(" not in runtime_urls
        assert 're_path(r"^(?:profile|settings)/?$"' not in runtime_urls

    def test_react_theme_analytics_reads_the_server_rendered_config_block(
        self, tmp_path
    ):
        """Analytics initializes from the JSON block the shell emits."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_analytics_starter_test"
        generator.generate("react_analytics_starter_test", output_path)

        analytics_source = (
            output_path / "frontend" / "src" / "quickscaleAnalytics.ts"
        ).read_text()
        shim_source = (output_path / "frontend" / "src" / "analytics.ts").read_text()
        overrides_source = (
            output_path / "frontend" / "src" / "analyticsOverrides.ts"
        ).read_text()
        base_html = (output_path / "templates" / "base.html").read_text()
        vite_env = (output_path / "frontend" / "src" / "vite-env.d.ts").read_text()

        assert "VITE_POSTHOG_KEY" not in analytics_source
        assert "VITE_POSTHOG_HOST" not in analytics_source
        assert "POSTHOG_DEFAULT_HOST" not in analytics_source
        assert "your-posthog-key" not in analytics_source
        assert "#quickscale-analytics" in analytics_source
        assert "JSON.parse" in analytics_source
        assert "defaults: '2026-08-30'" in analytics_source
        assert "capture_pageview: { path: true, search: true }" in analytics_source
        assert "export function initializeAnalytics" in analytics_source
        assert "from './quickscaleAnalytics'" in shim_source
        assert "from './analyticsOverrides'" in shim_source
        assert "initializeAnalytics(analyticsInitOverrides)" in shim_source
        assert "export const analyticsInitOverrides" in overrides_source
        assert "VITE_POSTHOG_KEY" not in vite_env
        assert "VITE_POSTHOG_HOST" not in vite_env
        assert "{% qs_public_config %}" in base_html
        assert "load quickscale_analytics" not in base_html
        assert "analytics_public_config_json" not in base_html
        assert "frontend/assets/analytics.js" in base_html
        assert "posthog.init" not in base_html
        assert base_html.count("frontend/assets/analytics.js") == 1

    def test_react_theme_shell_tag_is_unconditional_without_analytics(self, tmp_path):
        """The shell tag line is generation-invariant and names no module."""
        generator = ProjectGenerator(theme="showcase_react", selected_modules=[])
        output_path = tmp_path / "react_no_analytics_starter_test"
        generator.generate("react_no_analytics_starter_test", output_path)

        base_html = (output_path / "templates" / "base.html").read_text()

        assert "{% qs_public_config %}" in base_html
        assert "load quickscale_analytics" not in base_html
        assert "frontend/assets/analytics.js" in base_html
        assert base_html.count("frontend/assets/analytics.js") == 1

    def test_react_theme_no_stale_spa_source_imports(self, tmp_path):
        """No emitted frontend file imports a retired SPA module."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_no_stale_imports"
        generator.generate("react_no_stale_imports", output_path)

        for path in (output_path / "frontend" / "src").rglob("*"):
            if not path.is_file() or path.suffix not in {".ts", ".tsx", ".css"}:
                continue
            content = path.read_text()
            for needle in (
                "react-router-dom",
                "@tanstack/react-query",
                "zustand",
                "react-hook-form",
                "@/quickscaleSeam",
                "@/pages/",
                "@/components/forms/",
                "@/components/layout/",
                "@/components/orgs/",
                "@/components/social/",
                "@/components/ui/",
                "@/hooks/",
                "@/stores/",
                "@/lib/analytics",
                "@/lib/csrf",
                "@/lib/quickScaleConfig",
                "@/lib/validateQuickScaleSeam",
            ):
                assert needle not in content, f"{path}: {needle}"


@pytest.mark.integration
class TestStarterThemeDependencies:
    """Test the island kit dependencies."""

    def test_radix_ui_components_included(self, tmp_path):
        """Required Radix UI components should stay available to islands."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_radix_test"
        generator.generate("react_radix_test", output_path)

        package = json.loads((output_path / "frontend" / "package.json").read_text())
        deps = package.get("dependencies", {})

        for component in (
            "@radix-ui/react-slot",
            "@radix-ui/react-dialog",
            "@radix-ui/react-dropdown-menu",
            "@radix-ui/react-label",
            "@radix-ui/react-tabs",
            "@radix-ui/react-toast",
            "@radix-ui/react-tooltip",
        ):
            assert component in deps, f"Missing Radix UI component: {component}"


@pytest.mark.integration
class TestStarterThemeTestingSetup:
    """Test the generated testing infrastructure."""

    def test_vitest_configured(self, tmp_path):
        """Vitest collects both the island and kit component tests."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_vitest_test"
        generator.generate("react_vitest_test", output_path)

        package = json.loads((output_path / "frontend" / "package.json").read_text())
        dev_deps = package.get("devDependencies", {})
        assert "vitest" in dev_deps
        assert "@vitest/coverage-v8" in dev_deps
        assert "@testing-library/react" in dev_deps
        assert "@testing-library/jest-dom" in dev_deps

        vitest_config = (output_path / "frontend" / "vitest.config.ts").read_text()
        assert "src/islands/**/*.test" in vitest_config
        assert "src/test/**/*.test" in vitest_config
        assert "src/test/setup.ts" not in vitest_config

        test_dir = output_path / "frontend" / "src" / "test"
        assert sorted(path.name for path in test_dir.glob("*.test.tsx")) == [
            "islands.test.tsx",
            "kitComponents.test.tsx",
        ]

    def test_generated_vitest_lane_collects_and_runs_tests(self, tmp_path, monkeypatch):
        """A fresh project's coverage lane collects at least one test and passes."""
        if shutil.which("node") is None or shutil.which("pnpm") is None:
            pytest.skip("the generated frontend lane needs Node.js and pnpm")

        monkeypatch.setenv("QS_SKIP_POETRY_LOCK", "1")
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_vitest_lane_test"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        frontend = output_path / "frontend"
        installed = _run_frontend_command(
            ["pnpm", "install", "--frozen-lockfile", "--prefer-offline"],
            cwd=frontend,
            timeout=900,
        )
        install_output = f"{installed.stdout}\n{installed.stderr}"
        if installed.returncode != 0 and _is_node_network_failure(install_output):
            pytest.skip("the npm registry is unreachable in this environment")
        assert installed.returncode == 0, install_output

        coverage = _run_frontend_command(
            ["pnpm", "test:coverage"], cwd=frontend, timeout=300
        )
        coverage_output = f"{coverage.stdout}\n{coverage.stderr}"
        assert coverage.returncode == 0, coverage_output
        # CI may force colour (FORCE_COLOR), wrapping the summary in ANSI escapes.
        plain_output = re.sub(r"\x1b\[[0-9;]*m", "", coverage_output)
        assert "No test files found" not in plain_output, coverage_output
        collected = re.search(r"Tests\s+(\d+) passed", plain_output)
        assert collected is not None, coverage_output
        assert int(collected.group(1)) >= 1, coverage_output

    def test_playwright_configured(self, tmp_path):
        """Playwright is configured for browser checks."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_playwright_test"
        generator.generate("react_playwright_test", output_path)

        package = json.loads((output_path / "frontend" / "package.json").read_text())
        assert "@playwright/test" in package.get("devDependencies", {})
        assert "test:e2e" in package.get("scripts", {})

    def test_generated_home_e2e_spec_matches_the_dashboard(self, tmp_path):
        """The home spec asserts the Django-rendered dashboard."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_home_e2e_test"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        spec = (output_path / "frontend" / "e2e" / "home.spec.ts").read_text()
        assert f"Welcome to {project_name}" in spec
        assert "Welcome to your" not in spec
        assert "Dashboard.tsx" not in spec

        config = (output_path / "frontend" / "playwright.config.ts").read_text()
        assert "http://127.0.0.1:8000" in config
        assert "webServer" not in config

    def test_generated_public_page_e2e_checks_cover_the_p10_browser_checks(
        self, tmp_path
    ):
        """The generated harness carries every P10 browser check ( b, c)."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_public_e2e_test"
        generator.generate("react_public_e2e_test", output_path)

        e2e_path = output_path / "frontend" / "e2e"
        public_pages = (e2e_path / "public-pages.ts").read_text()
        assert "path: '/social/'" in public_pages
        assert "path: '/social/embeds/'" in public_pages
        for module_path, module_name in (
            ("/billing/pricing/", "billing"),
            ("/blog/", "blog"),
            ("/listings/", "listings"),
            ("/accounts/login/", "auth"),
        ):
            assert f"path: '{module_path}'" in public_pages
            assert f"module: '{module_name}'" in public_pages
        assert "content: ['Blog posts', 'No blog posts available.']" in public_pages
        assert "BROWSER_PATHS = ['/', ...PUBLIC_PAGES.map" in public_pages
        # The server-rendered shell publishes its module list in a meta tag.
        assert "qs-modules" in public_pages
        assert "meta[name='qs-modules']" in public_pages
        assert "readModuleFlags" in public_pages

        spec = (e2e_path / "public-pages.spec.ts").read_text()
        assert "javaScriptEnabled: false" in spec
        assert "__QUICKSCALE__" not in spec
        assert "readModuleFlagsFromShell" in spec
        assert "applies the stored preference before paint" in spec
        assert "follows the OS preference when no preference is stored" in spec
        assert "the header toggle persists the chosen mode" in spec
        assert "serves one inline bootstrap hash" in spec
        assert "data-qs-theme-toggle" in spec
        assert "missing the ${publicPage.module} module flag" in public_pages
        assert "moduleFlags[page.module] === true" in spec
        assert "page.on('pageerror'" in spec
        assert "message.type() === 'error'" in spec
        assert "mainLinkHrefs" in spec
        assert "serverLinks.includes(href)" in spec
        assert "script[src]" in spec
        assert 'link[rel="stylesheet"][href]' in spec
        assert "page.request.get(url)" in spec
        assert "securitypolicyviolation" in spec
        assert "data-qs-ready" in spec
        assert "marks the document ready" in spec
        assert "raises no CSP violations" in spec
        assert "content-security-policy-report-only" in spec.lower()
        assert "isDevelopmentAssetViolation" in spec
        assert "developmentAssetOrigin" in spec
        assert "applyRootEnvironment" in spec
        assert "QS_FRONTEND_ORIGIN" in public_pages
        assert "QS_FRONTEND_HOST_PORT" in public_pages

        config = (output_path / "frontend" / "playwright.config.ts").read_text()
        assert "node_modules/.cache/playwright-report" in config
        assert "node_modules/.cache/playwright-results" in config
        assert "loadEnv" in config
        assert "applyRootEnvironment" in config

    def test_generated_lighthouse_lane_audits_the_public_pages(self, tmp_path):
        """The generated Lighthouse lane follows the page list and warns on P15."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_lighthouse_test"
        generator.generate("react_lighthouse_test", output_path)

        e2e_path = output_path / "frontend" / "e2e"
        page_list = (e2e_path / "lighthouse-pages.mjs").read_text()
        assert "from './public-pages.ts'" in page_list
        assert "PUBLIC_PAGES" in page_list
        assert "parseModuleFlags" in page_list
        assert "qs-modules" in page_list

        config = (e2e_path / "lighthouserc.cjs").read_text()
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

        ttfb = (e2e_path / "lighthouse-ttfb.cjs").read_text()
        assert "'server-response-time'" in ttfb
        assert "BUDGET_MS = 800" in ttfb
        assert "median(runs)" in ttfb

    def test_generated_listings_browser_checks_cover_back_and_gallery(self, tmp_path):
        """The generated listings checks cover Back, axe and keyboard."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_listings_e2e_test"
        generator.generate("react_listings_e2e_test", output_path)

        e2e_path = output_path / "frontend" / "e2e"
        public_pages = (e2e_path / "public-pages.ts").read_text()
        assert "path: '/listings/?status=published'" in public_pages
        assert "content: ['Listings', 'No listings available.']" in public_pages

        spec = (e2e_path / "public-pages.spec.ts").read_text()
        assert "Back after a pushed listing filter returns the full page" in spec
        assert "HX-History-Restore-Request" in spec
        assert "'hx-request'" in spec
        assert "__qsFilterPushSeen" in spec
        assert "the listing gallery passes axe and keyboard" in spec
        assert "AxeBuilder" in spec
        assert "keyboard.press('Enter')" in spec
        assert "aria-haspopup" in spec

        package = json.loads((output_path / "frontend" / "package.json").read_text())
        assert "@axe-core/playwright" in package["devDependencies"]

    def test_generated_shell_loads_the_widget_runtime(self, tmp_path):
        """The shell loads htmx, Alpine, analytics and the kit widget modules."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_widget_runtime"
        generator.generate("react_widget_runtime", output_path)

        base_html = (output_path / "templates" / "base.html").read_text()
        for script in (
            "django_htmx/htmx-2.min.js",
            "frontend/assets/analytics.js",
            "frontend/assets/alpine.js",
        ):
            assert script in base_html, f"the shell does not load {script}"
        assert "{% qs_shell_scripts %}" in base_html

        shell_scripts = (
            Path(quickscale_ui.__file__).resolve().parent
            / "templates"
            / "qs_ui"
            / "shell_scripts.html"
        ).read_text()
        for script in (
            "quickscale_ui/js/qs-htmx.js",
            "quickscale_ui/js/qs-ui.js",
            "quickscale_ui/js/qs-boot.js",
        ):
            assert script in shell_scripts, f"the kit shell does not load {script}"

        settings_py = (
            output_path / "react_widget_runtime" / "settings" / "base.py"
        ).read_text()
        assert "*KIT_APPS" in settings_py

        vite_config = (output_path / "frontend" / "vite.config.ts").read_text()
        assert "src/alpine.ts" in vite_config
        assert (output_path / "frontend" / "src" / "alpine.ts").exists()
        assert (
            "declare module '@alpinejs/csp'"
            in (output_path / "frontend" / "src" / "vite-env.d.ts").read_text()
        )

    def test_generated_shell_wires_the_failure_detection(self, tmp_path):
        """The Django shell loads the kit script and the URLconf mounts its view."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_failure_detection_wiring"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        template = (output_path / "templates" / "base.html").read_text()
        assert "{% qs_shell_head %}" in template

        shell_head = (
            Path(quickscale_ui.__file__).resolve().parent
            / "templates"
            / "qs_ui"
            / "shell_head.html"
        ).read_text()
        assert "quickscale_ui/js/qs-errors.js" in shell_head

        urls_py = (output_path / project_name / "urls.py").read_text()
        assert 'include("quickscale_ui.urls")' in urls_py

    def test_generated_auth_flow_e2e_checks_cover_both_javascript_modes(self, tmp_path):
        """The generated harness drives the kit account flows."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_auth_flow_e2e_test"
        generator.generate("react_auth_flow_e2e_test", output_path)

        spec = (output_path / "frontend" / "e2e" / "auth-flows.spec.ts").read_text()

        assert "javaScriptEnabled: false" in spec
        assert "javaScriptEnabled: true" in spec
        assert "test.use({ javaScriptEnabled: mode.javaScriptEnabled })" in spec
        for route in (
            "/accounts/signup/",
            "/accounts/login/",
            "/accounts/logout/",
            "/accounts/profile/",
            "/accounts/password/reset/",
            "/accounts/password/reset/done/",
            "/accounts/confirm-email/",
        ):
            assert route in spec, f"the account suite does not cover {route}"

        assert "QS_E2E_AUTH_RESET_PATH${mode.envSuffix}" in spec
        assert "QS_E2E_AUTH_CONFIRM_PATH${mode.envSuffix}" in spec
        assert "no seeded password-reset link was provided" in spec
        assert "no seeded email-confirmation link was provided" in spec
        assert "an invalid reset link renders the kit warning" in spec
        assert "an invalid confirmation link renders the invalid state" in spec
        assert "moduleFlags.auth !== true" in spec
        assert "readModuleFlagsFromShell" in spec
        assert "__QUICKSCALE__" not in spec
        assert "test.info().project.name !== 'chromium'" in spec
        assert "test.only" not in spec


@pytest.mark.integration
class TestStarterThemeBaseTemplate:
    """Test the generated base.html shell."""

    def test_react_theme_generates_base_html(self, tmp_path):
        """The theme generates base.html for every server-rendered page."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_base_html_test"
        generator.generate("react_base_html_test", output_path)

        assert (output_path / "templates" / "base.html").exists()

    def test_react_base_html_has_required_blocks(self, tmp_path):
        """base.html provides the blocks module templates extend."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_blocks_test"
        generator.generate("react_blocks_test", output_path)

        content = (output_path / "templates" / "base.html").read_text()

        for block in ("title", "extra_css", "content", "extra_js"):
            assert f"{{% block {block} %}}" in content, block

    def test_react_base_nav_block_keeps_parent_navigation(self, tmp_path, monkeypatch):
        """An extending template keeps the shell's default nav with block.super."""
        from django.conf import settings as django_settings
        from django.template import Context, Engine, Library

        if not django_settings.configured:
            django_settings.configure(
                DEBUG=False,
                SECRET_KEY="quickscale-test-key",
                USE_I18N=False,
                USE_TZ=False,
            )

        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_nav_super_test"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        static_tags = Library()

        @static_tags.simple_tag
        def static(path):
            return f"/static/{path}"

        static_module = types.ModuleType("_quickscale_nav_static_tags")
        static_module.register = static_tags
        monkeypatch.setitem(sys.modules, static_module.__name__, static_module)
        _patch_kit_partial_rendering(monkeypatch)

        engine = Engine(
            dirs=[str(output_path / "templates"), str(_kit_template_dir())],
            libraries={
                "static": static_module.__name__,
                "qs_ui": "quickscale_ui.templatetags.qs_ui",
            },
        )
        child = engine.from_string(
            '{% extends "base.html" %}'
            "{% block nav %}{{ block.super }}"
            '<a href="/account">Account</a>{% endblock %}'
        )
        rendered = child.render(
            Context(
                {
                    "messages": [],
                    "enabled_modules": [],
                    "settings": types.SimpleNamespace(
                        DEBUG=False, QS_FRONTEND_ORIGIN=""
                    ),
                }
            )
        )

        assert "qs-header-nav" in rendered
        assert ">Home</a>" in rendered
        assert ">Profile</a>" in rendered
        assert ">Settings</a>" in rendered
        assert ">Account</a>" in rendered
        assert "qs-main" in rendered

    def test_react_base_html_renders_the_page_seo_head(self, tmp_path, monkeypatch):
        """base.html renders the page's seo object through {% qs_head %} ( e)."""
        from django.conf import settings as django_settings
        from django.template import Context, Engine, Library

        if not django_settings.configured:
            django_settings.configure(
                DEBUG=False,
                SECRET_KEY="quickscale-test-key",
                USE_I18N=False,
                USE_TZ=False,
            )

        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_seo_head_test"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        static_tags = Library()

        @static_tags.simple_tag
        def static(path):
            return f"/static/{path}"

        static_module = types.ModuleType("_quickscale_seo_static_tags")
        static_module.register = static_tags
        monkeypatch.setitem(sys.modules, static_module.__name__, static_module)
        _patch_kit_partial_rendering(monkeypatch)

        engine = Engine(
            dirs=[str(output_path / "templates"), str(_kit_template_dir())],
            libraries={
                "static": static_module.__name__,
                "qs_ui": "quickscale_ui.templatetags.qs_ui",
            },
        )
        settings = types.SimpleNamespace(DEBUG=False, QS_FRONTEND_ORIGIN="")
        seo = build_seo(
            "A post",
            description="What the post is about",
            canonical="https://example.com/blog/a-post/",
            image="https://example.com/media/a-post.png",
            json_ld={"@type": "BlogPosting", "headline": "A post"},
            og_type="article",
        )

        rendered = engine.get_template("base.html").render(
            Context(
                {
                    "messages": [],
                    "enabled_modules": [],
                    "settings": settings,
                    "seo": seo,
                }
            )
        )

        assert "<title>A post</title>" in rendered
        assert '<meta name="description" content="What the post is about">' in rendered
        assert (
            '<link rel="canonical" href="https://example.com/blog/a-post/">' in rendered
        )
        assert '<meta property="og:type" content="article">' in rendered
        assert '<meta property="og:title" content="A post">' in rendered
        assert (
            '<meta property="og:image" '
            'content="https://example.com/media/a-post.png">' in rendered
        )
        assert '<script type="application/ld+json">' in rendered
        assert '"@type":"BlogPosting"' in rendered
        assert rendered.count("<title>") == 1

        fallback = engine.get_template("base.html").render(
            Context(
                {
                    "messages": [],
                    "enabled_modules": [],
                    "settings": settings,
                }
            )
        )

        from quickscale_ui.theme import THEME_BOOTSTRAP_SCRIPT

        assert rendered.count(THEME_BOOTSTRAP_SCRIPT) == 1
        assert "data-qs-theme-toggle" in rendered
        assert fallback.count(THEME_BOOTSTRAP_SCRIPT) == 1
        assert "data-qs-theme-toggle" in fallback
        assert f"<title>{project_name}</title>" in fallback
        assert "application/ld+json" not in fallback
        assert 'name="description"' not in fallback
        assert '<meta name="robots" content="noindex">' in fallback

        from django.template import TemplateSyntaxError

        with pytest.raises(TemplateSyntaxError, match="public page must supply"):
            engine.get_template("base.html").render(
                Context(
                    {
                        "messages": [],
                        "enabled_modules": [],
                        "settings": settings,
                        "page_classification": "public",
                    }
                )
            )

        noindex = engine.get_template("base.html").render(
            Context(
                {
                    "messages": [],
                    "enabled_modules": [],
                    "settings": settings,
                    "page_classification": "noindex",
                }
            )
        )
        assert '<meta name="robots" content="noindex">' in noindex
        assert f"<title>{project_name}</title>" in noindex

        public = engine.get_template("base.html").render(
            Context(
                {
                    "messages": [],
                    "enabled_modules": [],
                    "settings": settings,
                    "page_classification": "public",
                    "seo": build_seo("A public page"),
                }
            )
        )
        assert "<title>A public page</title>" in public
        assert 'name="robots"' not in public
        assert (
            "{% qs_page_metadata %}"
            in (output_path / "templates" / "base.html").read_text()
        )

    def test_react_home_view_requires_its_metadata(self, tmp_path, monkeypatch):
        """The generated landing view is public and its page requires SEO."""
        import importlib.util

        from django.conf import settings as django_settings
        from django.template import Context, Engine, Library, TemplateSyntaxError
        from django.test import RequestFactory

        if not django_settings.configured:
            django_settings.configure(
                DEBUG=False,
                SECRET_KEY="quickscale-test-key",
                USE_I18N=False,
                USE_TZ=False,
            )
        monkeypatch.setattr(django_settings, "ALLOWED_HOSTS", ["localhost"])

        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_home_metadata_test"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        static_tags = Library()

        @static_tags.simple_tag
        def static(path):
            return f"/static/{path}"

        static_module = types.ModuleType("_quickscale_home_static_tags")
        static_module.register = static_tags
        monkeypatch.setitem(sys.modules, static_module.__name__, static_module)
        _patch_kit_partial_rendering(monkeypatch)

        engine = Engine(
            dirs=[str(output_path / "templates"), str(_kit_template_dir())],
            libraries={
                "static": static_module.__name__,
                "qs_ui": "quickscale_ui.templatetags.qs_ui",
            },
        )
        settings = types.SimpleNamespace(DEBUG=False, QS_FRONTEND_ORIGIN="")
        spec = importlib.util.spec_from_file_location(
            f"_qs_generated_views_{project_name}",
            output_path / project_name / "views.py",
        )
        assert spec is not None and spec.loader is not None
        views = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(views)

        view = views.HomeView()
        view.request = RequestFactory().get("/", HTTP_HOST="localhost")
        context = view.get_context_data()
        assert context["page_classification"] == "public"
        assert context["seo"]["title"] == f"Welcome to {project_name}"

        monkeypatch.setattr(views, "build_seo", lambda *args, **kwargs: None)
        context = view.get_context_data()
        with pytest.raises(TemplateSyntaxError, match="public page must supply"):
            engine.get_template("dashboard.html").render(
                Context(
                    {
                        "messages": [],
                        "enabled_modules": [],
                        "settings": settings,
                        "page_classification": context["page_classification"],
                        "seo": context["seo"],
                    }
                )
            )

    def test_react_base_html_is_valid_html(self, tmp_path):
        """base.html should be a valid standalone HTML document."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_html_valid_test"
        generator.generate("react_html_valid_test", output_path)

        content = (output_path / "templates" / "base.html").read_text()

        assert "<!doctype html>" in content.lower() or "<!DOCTYPE html>" in content
        assert "<html" in content
        assert "</html>" in content
        assert "<head>" in content or "<head " in content
        assert "</head>" in content
        assert "<body>" in content or "<body " in content
        assert "</body>" in content

    def test_react_base_html_has_static_tag(self, tmp_path):
        """base.html uses the Django static template tag."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_static_tag_test"
        generator.generate("react_static_tag_test", output_path)

        content = (output_path / "templates" / "base.html").read_text()
        assert "{% load static qs_ui %}" in content

    def test_react_base_html_has_messages_support(self, tmp_path):
        """base.html displays Django messages through the kit region."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_messages_test"
        generator.generate("react_messages_test", output_path)

        content = (output_path / "templates" / "base.html").read_text()
        assert "{% load static qs_ui %}" in content
        assert "{% qs_messages %}" in content
        assert "qs-shell-alert" not in content

    def test_react_base_settings_configure_the_kit_form_renderer(self, tmp_path):
        """Generated settings render forms through the kit renderer."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_form_renderer_test"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        content = (output_path / project_name / "settings" / "base.py").read_text()
        assert 'FORM_RENDERER = "quickscale_ui.forms.QuickScaleFormRenderer"' in content
        assert "quickscale_seam" not in content

    def test_react_base_settings_allow_only_the_kit_bootstrap_hash(self, tmp_path):
        """The shell policy imports the kit's one fixed CSP source."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_bootstrap_policy_test"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        content = (output_path / project_name / "settings" / "base.py").read_text()

        assert (
            "from quickscale_ui.settings import "
            "KIT_APPS, KIT_MIDDLEWARE, kit_csp_script_sources"
        ) in content
        assert "*kit_csp_script_sources()" in content
        assert content.count("'sha256-") == 0
        assert "sha256-b5c8La061YJUMY5VggDD33axZNPhK6jQaZR0Ljj1B2o=" not in content
        assert "0HyFNArB96mwiI1WNhI+pC0W0FUeLqEPSJZCHJVO4Z4=" not in content

    def test_react_base_html_has_project_navigation(self, tmp_path):
        """base.html carries the project-owned navigation links."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_nav_test"
        generator.generate("react_nav_test", output_path)

        content = (output_path / "templates" / "base.html").read_text()
        for href in (
            'href="/"',
            'href="/profile/"',
            'href="/settings/"',
            'href="/admin/"',
        ):
            assert href in content, href

    def test_error_pages_compatible_with_react_base_html(self, tmp_path):
        """404 and 500 error pages should work with the base shell."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_errors_test"
        generator.generate("react_errors_test", output_path)

        for error_page in ("404.html", "500.html"):
            error_path = output_path / "templates" / error_page
            assert error_path.exists(), f"{error_page} should exist"
            content = error_path.read_text()
            assert '{% extends "base.html" %}' in content
            assert "{% block content %}" in content

        assert (output_path / "templates" / "base.html").exists()

    def test_generated_settings_registers_installed_modules_context_processor(
        self, tmp_path
    ):
        """The project-owned context processor supplies the server module list."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_context_proc_test"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        base_py = (output_path / project_name / "settings" / "base.py").read_text()
        context_py = (output_path / project_name / "context_processors.py").read_text()

        assert f"{project_name}.context_processors.installed_modules" in base_py
        assert "quickscale_core.context_processors" not in base_py
        assert "seam_module_flags" in context_py
        assert "enabled_modules" in context_py

    def test_generated_context_processors_resolve_billing_by_route_name(self, tmp_path):
        """Billing URLs come from the module's named routes, not path literals."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_context_proc_billing"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        source = (output_path / project_name / "context_processors.py").read_text()
        runtime_urls = (
            Path(__file__).resolve().parents[2]
            / "quickscale_core"
            / "src"
            / "quickscale_core"
            / "runtime"
            / "urls.py"
        ).read_text()

        assert "installed_module_context(request)" in source
        for token in (
            "/billing/",
            "/orgs/",
            "QS_BILLING_ENABLED",
            "quickscale_billing:",
        ):
            assert token not in source
        assert "reverse(route_name)" in runtime_urls
        assert '"quickscale_billing:pricing_page"' in runtime_urls
        assert '"quickscale_billing:dashboard"' in runtime_urls
        assert "module_enabled_setting(module)" in runtime_urls


#: The starter Profile's resolved account destinations, in the resolver's
#: public shape, and the button label each card renders.
_ACCOUNT_LINKS = {
    "login": "/accounts/login/",
    "signup": "/accounts/signup/",
    "profile": "/accounts/profile/",
    "password_change": "/accounts/password/change/",
    "password_reset": "/accounts/password/reset/",
    "account_delete": "/accounts/account/delete/",
}
_ACCOUNT_LABELS = {
    "login": "Login",
    "signup": "Sign up",
    "profile": "View profile",
    "password_change": "Change password",
    "password_reset": "Reset",
    "account_delete": "Account settings",
}


def _load_generated_context_processor(output_path: Path, project_name: str):
    """Load a generated project's context processor from its emitted file."""
    import importlib.util

    path = output_path / project_name / "context_processors.py"
    spec = importlib.util.spec_from_file_location(
        f"_qs_generated_context_{project_name}", path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.integration
class TestStarterThemeAccountLinks:
    """The generated Profile emits only the account routes its project serves."""

    @staticmethod
    def _managed_urlconf_source(*, include_auth: bool) -> str:
        """Render the managed URLconf writer output for the requested state."""
        from quickscale_core.manifest import load_manifest_from_path
        from quickscale_core.module_wiring import (
            ModuleWiringSpec,
            render_urls_modules_py,
        )

        if not include_auth:
            return render_urls_modules_py({})
        repo_root = Path(__file__).resolve().parents[2]
        manifest = load_manifest_from_path(
            repo_root / "quickscale_modules" / "auth" / "module.yml"
        )

        def _includes(field: str) -> tuple[tuple[str, str], ...]:
            return tuple(
                tuple(item)
                for projection in manifest.wiring_projections
                if projection.get("wiring_field") == field
                for item in projection.get("expression", {}).get("value", [])
            )

        return render_urls_modules_py(
            {
                "auth": ModuleWiringSpec(
                    url_includes=_includes("url_includes"),
                    pre_home_url_includes=_includes("pre_home_url_includes"),
                )
            }
        )

    @staticmethod
    def _install_auth_targets(
        monkeypatch: pytest.MonkeyPatch,
        *,
        include_password_reset: bool = True,
    ) -> None:
        """Stand in for the Auth URLconf targets the generated project mounts.

        The managed URLconf names the real target modules; importing the real
        Auth app requires a generated project's managed settings, so this
        fixture provides URLconfs carrying the same route names.  The real
        modules' own suite pins their views and route names.
        """
        from django.urls import path

        def _view(request):
            return None

        account_patterns = [
            path("login/", _view, name="account_login"),
            path("signup/", _view, name="account_signup"),
            path("password/change/", _view, name="account_change_password"),
        ]
        if include_password_reset:
            account_patterns.append(
                path("password/reset/", _view, name="account_reset_password")
            )
        allauth_urls = types.ModuleType("allauth.urls")
        allauth_urls.urlpatterns = account_patterns  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "allauth.urls", allauth_urls)

        auth_urls = types.ModuleType("quickscale_modules_auth.urls")
        auth_urls.app_name = "quickscale_auth"  # type: ignore[attr-defined]
        auth_urls.urlpatterns = [  # type: ignore[attr-defined]
            path("profile/", _view, name="profile"),
            path("account/delete/", _view, name="account_delete"),
        ]
        monkeypatch.setitem(sys.modules, "quickscale_modules_auth.urls", auth_urls)

    @staticmethod
    def _load_generated_root_urlconf(
        output_path: Path,
        project_name: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> types.ModuleType:
        """Import the generated project's root URLconf and install it.

        The generated ``<package>/urls.py`` is the inclusion point that mounts
        ``<package>.urls_modules``.  The admin URL include is replaced with a
        minimal stand-in because the focused settings configure no admin app.
        """
        import importlib

        import django.contrib
        from django.urls import clear_url_caches, path, set_urlconf

        def _view(request):
            return None

        fake_admin = types.ModuleType("django.contrib.admin")
        fake_admin.site = types.SimpleNamespace(
            urls=([path("", _view, name="admin_index")], "admin", "admin")
        )
        monkeypatch.setitem(sys.modules, "django.contrib.admin", fake_admin)
        monkeypatch.setattr(django.contrib, "admin", fake_admin, raising=False)
        monkeypatch.syspath_prepend(str(output_path))
        importlib.invalidate_caches()
        importlib.import_module(project_name)
        urls_module = importlib.import_module(f"{project_name}.urls")
        set_urlconf(urls_module)
        clear_url_caches()
        return urls_module

    @staticmethod
    def _render_profile(
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        *,
        auth: str = "enabled",
        missing_route: str | None = None,
        managed_auth: bool | None = None,
    ) -> str:
        import uuid

        from django.conf import settings as django_settings
        from django.template import Context, Engine, Library
        from django.urls import clear_url_caches, set_urlconf

        if not django_settings.configured:
            django_settings.configure(
                DEBUG=False,
                SECRET_KEY="quickscale-test-key",
                USE_I18N=False,
                USE_TZ=False,
            )

        generator = ProjectGenerator(theme="showcase_react")
        project_name = f"react_account_links_{uuid.uuid4().hex[:8]}"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        include_auth = auth != "absent" if managed_auth is None else managed_auth
        (output_path / project_name / "urls_modules.py").write_text(
            TestStarterThemeAccountLinks._managed_urlconf_source(
                include_auth=include_auth
            ),
            encoding="utf-8",
        )

        installed_apps = list(getattr(django_settings, "INSTALLED_APPS", ()))
        if auth != "absent" and "quickscale_modules_auth" not in installed_apps:
            installed_apps.append("quickscale_modules_auth")
        monkeypatch.setattr(
            django_settings, "INSTALLED_APPS", installed_apps, raising=False
        )
        if auth == "absent":
            monkeypatch.delattr(django_settings, "QS_AUTH_ENABLED", raising=False)
        else:
            monkeypatch.setattr(
                django_settings, "QS_AUTH_ENABLED", auth == "enabled", raising=False
            )

        TestStarterThemeAccountLinks._install_auth_targets(
            monkeypatch,
            include_password_reset=missing_route != "password_reset",
        )
        TestStarterThemeAccountLinks._load_generated_root_urlconf(
            output_path, project_name, monkeypatch
        )

        try:
            context_processor = _load_generated_context_processor(
                output_path, project_name
            )
            request = types.SimpleNamespace(
                user=types.SimpleNamespace(is_authenticated=False)
            )
            page_context = context_processor.installed_modules(request)
        finally:
            set_urlconf(None)
            clear_url_caches()
            for name in list(sys.modules):
                if name == project_name or name.startswith(f"{project_name}."):
                    sys.modules.pop(name, None)

        static_tags = Library()

        @static_tags.simple_tag
        def static(path):
            return f"/static/{path}"

        static_module = types.ModuleType("_quickscale_account_static_tags")
        static_module.register = static_tags
        monkeypatch.setitem(sys.modules, static_module.__name__, static_module)
        _patch_kit_partial_rendering(monkeypatch)

        engine = Engine(
            dirs=[str(output_path / "templates"), str(_kit_template_dir())],
            libraries={
                "static": static_module.__name__,
                "qs_ui": "quickscale_ui.templatetags.qs_ui",
            },
        )
        page_context.update(
            {
                "messages": [],
                "settings": types.SimpleNamespace(DEBUG=False, QS_FRONTEND_ORIGIN=""),
            }
        )
        return engine.get_template("profile.html").render(Context(page_context))

    def test_profile_renders_every_enabled_account_link(self, tmp_path, monkeypatch):
        """The generated processor and enabled routes render all six links."""
        rendered = self._render_profile(tmp_path, monkeypatch)
        for key, path in _ACCOUNT_LINKS.items():
            assert f'href="{path}"' in rendered, (key, path)
            assert _ACCOUNT_LABELS[key] in rendered, key

    def test_profile_requires_the_managed_auth_include(self, tmp_path, monkeypatch):
        """An enabled Auth module without its managed include loses the links."""
        rendered = self._render_profile(tmp_path, monkeypatch, managed_auth=False)
        assert "/accounts/" not in rendered

    def test_profile_omits_every_account_link_without_auth(self, tmp_path, monkeypatch):
        """Without Auth, the generated processor emits no destination."""
        rendered = self._render_profile(tmp_path, monkeypatch, auth="absent")
        assert "/accounts/" not in rendered
        for label in _ACCOUNT_LABELS.values():
            assert f">{label}<" not in rendered, label

    def test_profile_omits_account_links_when_auth_is_switched_off(
        self, tmp_path, monkeypatch
    ):
        """An embedded but switched-off Auth module emits no destination."""
        rendered = self._render_profile(tmp_path, monkeypatch, auth="disabled")
        assert "/accounts/" not in rendered

    def test_profile_omits_only_the_unresolved_account_link(
        self, tmp_path, monkeypatch
    ):
        """One missing route removes only its own card."""
        rendered = self._render_profile(
            tmp_path, monkeypatch, missing_route="password_reset"
        )
        assert 'href="/accounts/password/reset/"' not in rendered
        assert ">Reset<" not in rendered
        for key, path in _ACCOUNT_LINKS.items():
            if key == "password_reset":
                continue
            assert f'href="{path}"' in rendered, (key, path)

    def test_profile_template_uses_the_shared_resolver(self, tmp_path):
        """The template source names no account path literal (rule 41)."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_account_links_source"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        profile = (output_path / "templates" / "profile.html").read_text()

        assert "modules.auth" in profile
        assert "/accounts/" not in profile


def _kit_template_dir() -> Path:
    """Return the installed kit's template directory."""
    import quickscale_ui

    return Path(quickscale_ui.__file__).resolve().parent / "templates"


def _patch_kit_partial_rendering(monkeypatch) -> None:
    """Render kit partials through a local engine instead of a Django backend."""
    from django.template import Context, Engine, Library

    from quickscale_ui.templatetags import _core

    static_tags = Library()

    @static_tags.simple_tag
    def static(path):
        return f"/static/{path}"

    static_module = types.ModuleType("_quickscale_kit_static_tags")
    static_module.register = static_tags
    monkeypatch.setitem(sys.modules, static_module.__name__, static_module)

    engine = Engine(
        dirs=[str(_kit_template_dir())],
        libraries={
            "qs_ui": "quickscale_ui.templatetags.qs_ui",
            "static": static_module.__name__,
        },
    )

    def render_to_string(template_name, context=None, request=None, using=None):
        return engine.get_template(template_name).render(Context(context or {}))

    monkeypatch.setattr(_core, "render_to_string", render_to_string)


@pytest.mark.integration
class TestStarterThemeModuleSurfaces:
    """Server-rendered module surfaces and the server-side module list."""

    @staticmethod
    def _resolved_flags(installed_apps: list[str]) -> dict[str, bool]:
        """Resolve the enabled module flags for an installed-app set."""
        settings_obj = types.SimpleNamespace(
            INSTALLED_APPS=list(installed_apps),
            **{module.enabled_setting: True for module in seam_modules()},
        )
        return seam_module_flags(settings_obj)

    @pytest.mark.parametrize(
        ("installed_apps", "expected_true"),
        [
            ([], set()),
            (
                [
                    "quickscale_modules_auth",
                    "quickscale_modules_blog",
                    "quickscale_modules_crm",
                    "quickscale_modules_storage",
                    "quickscale_modules_backups",
                    "quickscale_modules_billing",
                ],
                {"auth", "blog", "crm", "storage", "backups", "billing"},
            ),
            (
                [
                    "quickscale_modules_auth",
                    "quickscale_modules_blog",
                    "quickscale_modules_listings",
                    "quickscale_modules_crm",
                    "quickscale_modules_forms",
                    "quickscale_modules_storage",
                    "quickscale_modules_backups",
                    "quickscale_modules_notifications",
                    "quickscale_modules_billing",
                ],
                {
                    "auth",
                    "blog",
                    "listings",
                    "crm",
                    "forms",
                    "storage",
                    "backups",
                    "notifications",
                    "billing",
                },
            ),
        ],
    )
    def test_module_activation_matrix_none_some_all(
        self, installed_apps, expected_true
    ):
        """The enabled flags follow the installed-and-enabled rule."""
        resolved_flags = self._resolved_flags(installed_apps)
        expected_flags = {module: module in expected_true for module in resolved_flags}
        assert resolved_flags == expected_flags

    def test_react_theme_generates_generic_admin_app_index_region(self, tmp_path):
        """The app index renders any module-owned shortcut through the generic tag."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_backups_app_index"
        generator.generate("react_backups_app_index", output_path)

        app_index_template = (
            output_path / "templates" / "admin" / "app_index.html"
        ).read_text()

        assert "{% load quickscale_admin %}" in app_index_template
        assert '{% module_admin_shortcut app_label "app_index" %}' in app_index_template
        assert "quickscale_backups" not in app_index_template
        assert "Create backup now" not in app_index_template

    def test_react_theme_generates_generic_admin_index_region(self, tmp_path):
        """The admin root index renders each module-owned shortcut generically."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_backups_admin_index"
        generator.generate("react_backups_admin_index", output_path)

        admin_index_template = (
            output_path / "templates" / "admin" / "index.html"
        ).read_text()

        assert "{% load quickscale_admin %}" in admin_index_template
        assert (
            '{% module_admin_shortcut app.app_label "index" %}' in admin_index_template
        )
        assert "quickscale_backups" not in admin_index_template
        assert "Open backup ops" not in admin_index_template

    def test_react_theme_renders_public_social_pages_server_side(self, tmp_path):
        """The public social pages render the module payload, not a React surface."""
        project_name = "react_social_public_routes"
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        urls_py = (output_path / project_name / "urls.py").read_text()
        runtime_urls_path = (
            Path(__file__).resolve().parents[2]
            / "quickscale_core"
            / "src"
            / "quickscale_core"
            / "runtime"
            / "urls.py"
        )
        runtime_urls = runtime_urls_path.read_text()
        base_template = (output_path / "templates" / "base.html").read_text()
        link_tree_template = (
            output_path / "templates" / "social" / "link_tree.html"
        ).read_text()
        embeds_template = (
            output_path / "templates" / "social" / "embeds.html"
        ).read_text()

        social_route = (
            're_path(\n            r"^social/?$",\n'
            '            TemplateView.as_view(template_name="social/link_tree.html"),'
        )
        embeds_route = (
            're_path(\n            r"^social/embeds/?$",\n'
            '            TemplateView.as_view(template_name="social/embeds.html"),'
        )

        assert social_route in runtime_urls
        assert embeds_route in runtime_urls
        assert 'path("", include(' in urls_py
        assert 're_path(r".*", react_shell_view)' not in urls_py
        assert "{% qs_header %}" in base_template
        assert "settings.QS_SOCIAL" not in base_template

        for template, payload_key in (
            (link_tree_template, "social.links"),
            (embeds_template, "social.embeds"),
        ):
            assert '{% extends "base.html" %}' in template
            assert "{% load i18n qs_ui %}" in template
            assert '{% translate "' in template
            assert payload_key in template
            assert "settings.QS_SOCIAL_ENABLED" in template
            assert "Social module not active" in template
            assert "qs-social-card" in template
            assert 'id="root"' not in template
            assert "window.__QUICKSCALE__" not in template
            assert "publicPage" not in template
            assert "frontend/assets/index.js" not in template
            assert "quickscale_seam" not in template
        assert (
            "{% blocktranslate with title=embed.title %}{{ title }} embed"
            "{% endblocktranslate %}"
        ) in embeds_template

    def test_react_public_social_pages_render_site_root_static_asset_urls(
        self, tmp_path, monkeypatch
    ):
        """Public social pages render static asset URLs from the site root."""
        from django.conf import settings as django_settings
        from django.template import Context, Engine, Library

        project_name = "react_social_static_assets"
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        if not django_settings.configured:
            django_settings.configure(
                DEBUG=False,
                SECRET_KEY="quickscale-test-key",
                USE_I18N=False,
                USE_TZ=False,
            )

        static_tags = Library()

        @static_tags.simple_tag
        def static(path):
            return f"/static/{path}"

        static_module = types.ModuleType("_quickscale_test_static_tags")
        static_module.register = static_tags
        monkeypatch.setitem(sys.modules, static_module.__name__, static_module)
        _patch_kit_partial_rendering(monkeypatch)

        engine = Engine(
            dirs=[str(output_path / "templates"), str(_kit_template_dir())],
            libraries={
                "i18n": "django.templatetags.i18n",
                "static": static_module.__name__,
                "qs_ui": "quickscale_ui.templatetags.qs_ui",
            },
        )

        rendered = engine.get_template("social/embeds.html").render(
            Context(
                {
                    "messages": [],
                    "enabled_modules": [],
                    "settings": types.SimpleNamespace(
                        INSTALLED_APPS=["quickscale_modules_social"],
                        DEBUG=False,
                        QS_SOCIAL_ENABLED=True,
                        QS_SOCIAL_LINK_TREE_ENABLED=True,
                        QS_SOCIAL_EMBEDS_ENABLED=True,
                    ),
                    "social": {
                        "status": "enabled",
                        "total_embeds": 1,
                        "embeds": [
                            {
                                "title": "QuickScale launch video",
                                "description": "Launch announcement clip.",
                                "provider_display_name": "YouTube",
                                "url": "https://www.youtube.com/watch?v=abc123",
                                "embed_url": "https://www.youtube.com/embed/abc123",
                                "resolution_status": "resolved",
                                "resolution_error": None,
                                "display_order": 5,
                            }
                        ],
                    },
                }
            )
        )

        assert 'href="/static/frontend/assets/index.css"' in rendered
        assert 'href="/static/frontend/favicon.svg"' in rendered
        assert "https://www.youtube.com/embed/abc123" in rendered
        assert "QuickScale launch video" in rendered
        assert "frontend/assets/index.js" not in rendered
        assert "/social/static/" not in rendered

    def test_react_public_social_pages_render_server_side_when_social_disabled(
        self, tmp_path, monkeypatch
    ):
        """A switched-off module leaves both public pages on the inactive branch."""
        from django.conf import settings as django_settings
        from django.template import Context, Engine, Library

        project_name = "react_social_disabled_pages"
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        if not django_settings.configured:
            django_settings.configure(
                DEBUG=False,
                SECRET_KEY="quickscale-test-key",
                USE_I18N=False,
                USE_TZ=False,
            )

        static_tags = Library()

        @static_tags.simple_tag
        def static(path):
            return f"/static/{path}"

        static_module = types.ModuleType("_quickscale_test_static_tags_disabled")
        static_module.register = static_tags
        monkeypatch.setitem(sys.modules, static_module.__name__, static_module)
        _patch_kit_partial_rendering(monkeypatch)

        engine = Engine(
            dirs=[str(output_path / "templates"), str(_kit_template_dir())],
            libraries={
                "i18n": "django.templatetags.i18n",
                "static": static_module.__name__,
                "qs_ui": "quickscale_ui.templatetags.qs_ui",
            },
        )

        payloads = {
            "social/link_tree.html": {
                "status": "enabled",
                "total_links": 1,
                "layout_variant": "list",
                "links": [
                    {
                        "title": "QuickScale on LinkedIn",
                        "description": "Company updates.",
                        "provider_display_name": "LinkedIn",
                        "url": "https://www.linkedin.com/company/quickscale",
                        "source_url": "https://www.linkedin.com/company/quickscale",
                        "display_order": 10,
                    }
                ],
            },
            "social/embeds.html": {
                "status": "enabled",
                "total_embeds": 1,
                "embeds": [
                    {
                        "title": "QuickScale launch video",
                        "description": "Launch announcement clip.",
                        "provider_display_name": "YouTube",
                        "url": "https://www.youtube.com/watch?v=abc123",
                        "embed_url": "https://www.youtube.com/embed/abc123",
                        "resolution_status": "resolved",
                        "resolution_error": None,
                        "display_order": 5,
                    }
                ],
            },
        }
        markers = {
            "social/link_tree.html": "QuickScale on LinkedIn",
            "social/embeds.html": "QuickScale launch video",
        }

        for template_name, payload in payloads.items():
            disabled = engine.get_template(template_name).render(
                Context(
                    {
                        "messages": [],
                        "enabled_modules": [],
                        "settings": types.SimpleNamespace(
                            INSTALLED_APPS=["quickscale_modules_social"],
                            DEBUG=False,
                            QS_SOCIAL_ENABLED=False,
                            QS_SOCIAL_LINK_TREE_ENABLED=True,
                            QS_SOCIAL_EMBEDS_ENABLED=True,
                            QS_SOCIAL_LINK_TREE_PATH="/social",
                            QS_SOCIAL_EMBEDS_PATH="/social/embeds",
                            QS_SOCIAL_INTEGRATION_BASE_PATH="/_quickscale/social/",
                            QS_SOCIAL_INTEGRATION_EMBEDS_PATH=(
                                "/_quickscale/social/embeds/"
                            ),
                        ),
                    }
                )
            )
            assert "Social module not active" in disabled
            assert 'id="root"' not in disabled
            assert "window.__QUICKSCALE__" not in disabled
            assert "frontend/assets/index.js" not in disabled

            enabled = engine.get_template(template_name).render(
                Context(
                    {
                        "messages": [],
                        "enabled_modules": [],
                        "settings": types.SimpleNamespace(
                            INSTALLED_APPS=["quickscale_modules_social"],
                            DEBUG=False,
                            QS_SOCIAL_ENABLED=True,
                            QS_SOCIAL_LINK_TREE_ENABLED=True,
                            QS_SOCIAL_EMBEDS_ENABLED=True,
                            QS_SOCIAL_LINK_TREE_PATH="/social",
                            QS_SOCIAL_EMBEDS_PATH="/social/embeds",
                            QS_SOCIAL_INTEGRATION_BASE_PATH="/_quickscale/social/",
                            QS_SOCIAL_INTEGRATION_EMBEDS_PATH=(
                                "/_quickscale/social/embeds/"
                            ),
                        ),
                        "social": payload,
                    }
                )
            )
            assert markers[template_name] in enabled
            assert 'id="root"' not in enabled
            assert "window.__QUICKSCALE__" not in enabled
            assert "frontend/assets/index.js" not in enabled


class TestAnalyticsManagedReaderCutover:
    """Positive cutover: v0.90 declaration replaced, overrides survive."""

    def test_v090_declaration_replaced_and_custom_overrides_survive(self, tmp_path):
        from quickscale_core.generator.analytics_assets import (
            candidate_analytics_bytes,
            known_analytics_bytes,
            render_analytics_declaration,
            sync_analytics_assets,
        )

        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "analytics_cutover_test"
        generator.generate("analytics_cutover_test", output_path)
        src = output_path / "frontend" / "src"

        declaration = src / "posthog-js.d.ts"
        candidate = candidate_analytics_bytes()["frontend/src/posthog-js.d.ts"]
        v090 = next(
            payload
            for payload in known_analytics_bytes("frontend/src/posthog-js.d.ts")
            if payload != candidate
        )
        declaration.write_bytes(v090)
        overrides = src / "analyticsOverrides.ts"
        custom = overrides.read_text().replace("= {}", "= {\n  autocapture: false,\n}")
        overrides.write_text(custom)

        assert sync_analytics_assets(output_path) == ()

        assert declaration.read_text() == render_analytics_declaration()
        assert overrides.read_text() == custom

    def test_vite_entry_and_bundle_name_unchanged(self, tmp_path):
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "analytics_entry_test"
        generator.generate("analytics_entry_test", output_path)

        vite_config = (output_path / "frontend" / "vite.config.ts").read_text()
        base_html = (output_path / "templates" / "base.html").read_text()
        assert "analytics: path.resolve(__dirname, 'src/analytics.ts')" in vite_config
        assert "frontend/assets/analytics.js" in base_html

    def test_generation_without_analytics_still_emits_inert_shim_chain(self, tmp_path):
        generator = ProjectGenerator(theme="showcase_react", selected_modules=[])
        output_path = tmp_path / "analytics_inert_test"
        generator.generate("analytics_inert_test", output_path)
        src = output_path / "frontend" / "src"

        assert (src / "analytics.ts").exists()
        assert (src / "quickscaleAnalytics.ts").exists()
        assert (src / "posthog-js.d.ts").exists()
        assert "from './quickscaleAnalytics'" in (src / "analytics.ts").read_text()
