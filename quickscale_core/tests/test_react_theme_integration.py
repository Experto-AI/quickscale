"""Integration tests for React theme (showcase_react)

These tests verify the complete React theme generation workflow including:
- Frontend file structure
- Package.json configuration
- TypeScript configuration
- shadcn/ui setup
- Build compatibility
"""

import json
import re
import sys
import types
from pathlib import Path

import pytest

from quickscale_core.generator import ProjectGenerator
from quickscale_core.generator.runtime_pins import POSTGRES_VERSION
from quickscale_core.runtime.seam import seam_module_flags, seam_modules
from quickscale_core.runtime.seo import build_seo


@pytest.mark.integration
class TestReactThemeGeneration:
    """Test complete React theme project generation"""

    def test_react_theme_generates_complete_frontend_structure(self, tmp_path):
        """React theme should generate complete frontend structure"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_integration_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        frontend_path = output_path / "frontend"

        # Core frontend files
        assert (frontend_path / "package.json").exists()
        assert (frontend_path / "pnpm-workspace.yaml").exists()
        assert (frontend_path / "vite.config.ts").exists()
        assert (frontend_path / "tsconfig.json").exists()
        assert not (frontend_path / "tailwind.config.js").exists()
        assert not (frontend_path / "postcss.config.js").exists()
        assert (frontend_path / "components.json").exists()
        assert (frontend_path / ".prettierrc").exists()

        # Source structure
        assert (frontend_path / "src" / "main.tsx").exists()
        assert (frontend_path / "src" / "App.tsx").exists()
        assert (frontend_path / "src" / "index.css").exists()

        # Project-owned design layer (SA214 slice d, Tailwind 4 in SA365)
        assert (frontend_path / "design" / "tokens.css").exists()
        assert not (frontend_path / "design" / "tailwind.preset.js").exists()
        assert (frontend_path / "design" / "fonts").is_dir()
        assert (frontend_path / "design" / "brand").is_dir()
        assert (frontend_path / "src" / "posthog-js.d.ts").exists()
        assert (frontend_path / "src" / "hooks" / "useOrgNavigation.ts").exists()
        assert (frontend_path / "src" / "hooks" / "useOrgs.ts").exists()
        assert (frontend_path / "src" / "hooks" / "usePublicSocialSurface.ts").exists()
        assert (
            frontend_path / "src" / "components" / "social" / "PublicSocialShell.tsx"
        ).exists()
        assert (
            frontend_path / "src" / "components" / "orgs" / "OrgSwitcher.tsx"
        ).exists()
        assert (
            frontend_path / "src" / "components" / "orgs" / "OrgStatePanel.tsx"
        ).exists()
        assert (
            frontend_path / "src" / "pages" / "SocialLinkTreePublicPage.tsx"
        ).exists()
        assert (frontend_path / "src" / "pages" / "SocialEmbedsPublicPage.tsx").exists()
        assert (frontend_path / "src" / "pages" / "orgs" / "OrgListPage.tsx").exists()
        assert (frontend_path / "src" / "pages" / "orgs" / "OrgCreatePage.tsx").exists()
        assert (frontend_path / "src" / "pages" / "orgs" / "OrgLayout.tsx").exists()
        assert (
            frontend_path / "src" / "pages" / "orgs" / "OrgDashboardPage.tsx"
        ).exists()
        assert (
            frontend_path / "src" / "pages" / "orgs" / "OrgMembersPage.tsx"
        ).exists()
        assert (
            frontend_path / "src" / "pages" / "orgs" / "OrgSettingsPage.tsx"
        ).exists()
        assert (frontend_path / "src" / "test" / "PublicSocialPages.test.tsx").exists()

        # Components directory
        assert (frontend_path / "src" / "components").is_dir()

        # shadcn/ui lib utilities
        assert (frontend_path / "src" / "lib" / "analytics.ts").exists()
        assert (frontend_path / "src" / "lib" / "utils.ts").exists()

    def test_react_theme_social_embeds_use_backend_owned_preview_metadata(
        self, tmp_path
    ):
        """Generated social embed pages should consume backend-owned preview fields."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_social_embed_contract"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        social_hook = (
            output_path / "frontend" / "src" / "hooks" / "usePublicSocialSurface.ts"
        ).read_text()
        embeds_page = (
            output_path / "frontend" / "src" / "pages" / "SocialEmbedsPublicPage.tsx"
        ).read_text()

        assert "resolution_status" in social_hook
        assert "embed_url" in social_hook
        assert "thumbnail_url" in social_hook
        assert "function extractYouTubeVideoId" not in embeds_page
        assert "function extractTikTokVideoId" not in embeds_page
        assert "record.embed_url" in embeds_page
        assert "record.resolution_error" in embeds_page

    def test_react_theme_social_hook_uses_strict_safe_payload_narrowing(self, tmp_path):
        """Generated social hook should avoid unsafe recasts after narrowing payloads."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_social_type_guard_contract"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        social_hook = (
            output_path / "frontend" / "src" / "hooks" / "usePublicSocialSurface.ts"
        ).read_text()

        social_embed_guard = social_hook.split("function isSocialEmbedRecord", 1)[
            1
        ].split("\nfunction hasBasePayload", 1)[0]
        link_tree_guard = social_hook.split("function isLinkTreePayload", 1)[1].split(
            "\nfunction isEmbedsPayload", 1
        )[0]
        embeds_guard = social_hook.split("function isEmbedsPayload", 1)[1].split(
            "\nasync function fetchPublicSocialPayload", 1
        )[0]

        assert "as Record<string, unknown>" not in social_embed_guard
        assert "'resolution_status' in value" in social_embed_guard
        assert "as Record<string, unknown>" not in link_tree_guard
        assert "'links' in value" in link_tree_guard
        assert "as Record<string, unknown>" not in embeds_guard
        assert "'embeds' in value" in embeds_guard

    def test_react_theme_prettier_config_matches_templates(self, tmp_path):
        """Prettier config should match generated React source style."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_prettier_config_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        with open(output_path / "frontend" / ".prettierrc") as f:
            config = json.load(f)

        assert config["semi"] is False
        assert config["singleQuote"] is True

    def test_react_theme_package_json_has_required_dependencies(self, tmp_path):
        """Package.json should have all required dependencies"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_deps_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        package_json_path = output_path / "frontend" / "package.json"
        assert package_json_path.exists()

        with open(package_json_path) as f:
            package = json.load(f)

        package_manager = package.get("packageManager", "")
        assert re.fullmatch(r"pnpm@11\.\d+\.\d+", package_manager)

        # Core React dependencies
        deps = package.get("dependencies", {})
        assert "react" in deps
        assert "react-dom" in deps
        assert "react-router-dom" in deps

        # The kit's Alpine widgets need the CSP build under the strict CSP.
        assert "@alpinejs/csp" in deps

        # State management
        assert "@tanstack/react-query" in deps
        assert "zustand" in deps
        assert "posthog-js" in deps

        # UI dependencies (shadcn/ui stack)
        assert "class-variance-authority" in deps
        assert "clsx" in deps
        assert "tailwind-merge" in deps
        assert "lucide-react" in deps

        # Forms
        assert "react-hook-form" in deps
        assert "@hookform/resolvers" in deps
        assert "zod" in deps

        # Animation
        assert "motion" in deps

        # Dev dependencies
        dev_deps = package.get("devDependencies", {})
        assert "typescript" in dev_deps
        assert "vite" in dev_deps
        assert "@vitejs/plugin-react" in dev_deps
        assert "vitest" in dev_deps
        assert "@playwright/test" in dev_deps
        # The generated gallery check scans the open dialog with axe.
        assert "@axe-core/playwright" in dev_deps
        assert "tailwindcss" in dev_deps
        assert re.fullmatch(r"\^24\.\d+\.\d+", dev_deps["@types/node"])
        assert re.fullmatch(r"\^6\.\d+\.\d+", dev_deps["@vitejs/plugin-react"])
        assert re.fullmatch(r"\^6\.\d+\.\d+", dev_deps["typescript"])
        assert re.fullmatch(r"\^8\.\d+\.\d+", dev_deps["vite"])

    def test_react_theme_pnpm_workspace_allows_reviewed_build_scripts(self, tmp_path):
        """pnpm workspace config should allow the reviewed dependency build scripts."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_pnpm_workspace_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        pnpm_workspace = (output_path / "frontend" / "pnpm-workspace.yaml").read_text()

        assert "allowBuilds:" in pnpm_workspace
        assert "core-js: true" in pnpm_workspace
        assert "protobufjs: true" in pnpm_workspace

    def test_react_theme_vite_config_correct(self, tmp_path):
        """Vite config should have correct settings for Django integration"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_vite_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        vite_config = (output_path / "frontend" / "vite.config.ts").read_text()

        # Should use React plugin
        assert "@vitejs/plugin-react" in vite_config
        assert "react()" in vite_config

        # Should have build output configured for Django
        assert "outDir" in vite_config or "build" in vite_config

        # Should have consistent filenames for Django static files
        assert "entryFileNames" in vite_config
        assert "assetFileNames" in vite_config
        assert "manualChunks" in vite_config
        assert "react-vendor" in vite_config
        assert "analytics" in vite_config
        assert "'/_quickscale'" in vite_config
        assert "'/social'" in vite_config

        # Tailwind 4 compiles through the Vite plugin (SA365)
        assert "@tailwindcss/vite" in vite_config
        assert "tailwindcss()" in vite_config

    def test_react_theme_tailwind4_design_layer(self, tmp_path):
        """The design layer is the Tailwind 4 entry with oklch tokens (SA365)."""
        generator = ProjectGenerator(
            theme="showcase_react", selected_modules=["blog", "crm"]
        )
        project_name = "react_tailwind4_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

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
        """TypeScript config should have correct settings"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_ts_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        tsconfig_path = output_path / "frontend" / "tsconfig.json"
        assert tsconfig_path.exists()

        content = tsconfig_path.read_text()

        # Should have strict mode enabled
        assert '"strict": true' in content or '"strict":true' in content

        # Should have JSX support
        assert '"jsx"' in content
        assert "react" in content.lower()

        # Should have path aliases
        assert '"paths"' in content or '"baseUrl"' in content
        assert '"baseUrl"' not in content
        # Module island entries live outside the frontend workspace, so the
        # React and React DOM declarations must resolve from the frontend's
        # node_modules; without these paths, tsc -b fails on the blog island.
        assert '"react": ["./node_modules/@types/react"]' in content
        assert '"react-dom": ["./node_modules/@types/react-dom"]' in content

    def test_react_theme_shadcn_components_json_correct(self, tmp_path):
        """components.json should have correct shadcn/ui configuration"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_shadcn_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        components_json_path = output_path / "frontend" / "components.json"
        assert components_json_path.exists()

        with open(components_json_path) as f:
            components = json.load(f)

        # Should have style configured
        assert "style" in components

        # Should have aliases configured
        assert "aliases" in components

    def test_react_theme_django_template_configured(self, tmp_path):
        """Django template should be configured to serve React app"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_django_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        # Check Django template exists
        index_html = output_path / "templates" / "index.html"
        assert index_html.exists()

        content = index_html.read_text()

        # Should use Django static tags and the runtime seam library
        assert "{% load static quickscale_seam %}" in content

        # Should reference built frontend assets
        assert "static" in content
        assert "frontend" in content

    def test_react_theme_dockerfile_includes_frontend_build(self, tmp_path):
        """Dockerfile should include frontend build stage"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_docker_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        dockerfile = (output_path / "Dockerfile").read_text()

        # Should have node build stage
        assert "node" in dockerfile.lower()

        # Should build frontend with canonical package manager
        assert "pnpm" in dockerfile
        assert re.search(r"RUN\\s+npm\\s", dockerfile) is None
        assert "pnpm-workspace.yaml" in dockerfile
        assert dockerfile.index("pnpm-workspace.yaml") < dockerfile.index(
            "pnpm install"
        )

        # Should copy built assets
        assert "staticfiles" in dockerfile or "static" in dockerfile
        assert f"postgresql-client-{POSTGRES_VERSION}" in dockerfile
        assert "apt.postgresql.org" in dockerfile
        assert "apt.postgresql.org.asc" in dockerfile
        assert "gpg --dearmor" not in dockerfile
        assert "gnupg" not in dockerfile

    def test_react_theme_scripts_configured(self, tmp_path):
        """Package.json scripts should be properly configured"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_scripts_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        with open(output_path / "frontend" / "package.json") as f:
            package = json.load(f)

        scripts = package.get("scripts", {})

        # Essential scripts
        assert "dev" in scripts
        assert "build" in scripts
        assert "test" in scripts
        assert "lint" in scripts

        # Dev script should use vite
        assert "vite" in scripts["dev"]

        # Build script should include TypeScript check
        assert "tsc" in scripts["build"] or "typescript" in scripts["build"]

    def test_react_theme_generates_org_shell_components_and_hooks(self, tmp_path):
        """The React starter should ship the org-aware SaaS shell artifacts."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_org_shell"
        generator.generate("react_org_shell", output_path)

        use_org_navigation = (
            output_path / "frontend" / "src" / "hooks" / "useOrgNavigation.ts"
        ).read_text()
        use_orgs = (
            output_path / "frontend" / "src" / "hooks" / "useOrgs.ts"
        ).read_text()
        sidebar = (
            output_path / "frontend" / "src" / "components" / "layout" / "Sidebar.tsx"
        ).read_text()
        app_tsx = (output_path / "frontend" / "src" / "App.tsx").read_text()
        org_layout = (
            output_path / "frontend" / "src" / "pages" / "orgs" / "OrgLayout.tsx"
        ).read_text()
        org_create = (
            output_path / "frontend" / "src" / "pages" / "orgs" / "OrgCreatePage.tsx"
        ).read_text()
        org_dashboard = (
            output_path / "frontend" / "src" / "pages" / "orgs" / "OrgDashboardPage.tsx"
        ).read_text()
        org_members = (
            output_path / "frontend" / "src" / "pages" / "orgs" / "OrgMembersPage.tsx"
        ).read_text()
        org_switcher = (
            output_path / "frontend" / "src" / "components" / "orgs" / "OrgSwitcher.tsx"
        ).read_text()
        org_list = (
            output_path / "frontend" / "src" / "pages" / "orgs" / "OrgListPage.tsx"
        ).read_text()
        seam_hooks = (
            output_path / "frontend" / "src" / "quickscaleSeam.hooks.ts"
        ).read_text()

        # SA320: the org payload types and resource paths live in the managed
        # hook file, and the page hook calls their builders.
        assert "ORGS_RESOURCE_PATHS" in use_orgs
        assert "BILLING_RESOURCE_PATHS" in use_orgs
        assert "buildBillingApiPath" in use_orgs
        # Rule 41: the billing base comes from the seam, never a literal.
        assert "moduleApiPaths.billing" in use_orgs
        assert "/billing/api" not in use_orgs
        assert "export interface OrgSummary" in seam_hooks
        assert "next_url: string" in seam_hooks
        assert "billing_pricing_url: string | null" in seam_hooks
        assert "member_count?: number" in seam_hooks
        assert "export const ORGS_RESOURCE_PATHS" in seam_hooks
        assert "export const BILLING_RESOURCE_PATHS" in seam_hooks
        assert "detail: (orgSlug: string | number)" in seam_hooks
        assert "ORGS_RESOURCE_PATHS.detail(orgSlug)" in use_orgs
        # The org API's response envelopes are generated too: no inline
        # response type literal remains in the user-owned hook.
        assert "apiRequest<{" not in use_orgs
        assert "OrgInvitationResponse" in use_orgs
        assert "OrgMemberResponse" in use_orgs
        assert "OrgMemberRemovedResponse" in use_orgs
        assert "OrgInvitationRevokedResponse" in use_orgs
        assert "export interface OrgMemberRemovedResponse" in seam_hooks
        use_form_schema = (
            output_path / "frontend" / "src" / "hooks" / "useFormSchema.ts"
        ).read_text()
        assert "schema: (slug: string | number)" in seam_hooks
        assert "FORMS_RESOURCE_PATHS.schema(slug)" in use_form_schema
        assert (
            "export function useOrgBilling(orgSlug: string, enabled = true)" in use_orgs
        )
        assert "const billingEnabled = enabled && Boolean(orgSlug)" in use_orgs
        assert "buildOrgPath" in use_org_navigation
        assert "OrgSwitcher" in sidebar
        assert "useOrgNavigation" in sidebar
        # The ordinary SaaS surfaces expose no switcher or
        # second-organization create control.  Opening a workspace is a
        # document navigation through the session-writing select route.
        assert "SelectTrigger" not in org_switcher
        assert "useNavigate" not in org_switcher
        assert "Create your first organization" in org_switcher
        assert "buildOrgSelectPath" in org_list
        assert "href={buildOrgSelectPath(organization.slug)}" in org_list
        assert "Create organization" not in org_list
        assert 'path="/orgs"' in app_tsx
        assert 'path="/orgs/new"' in app_tsx
        assert 'path="/orgs/:orgSlug"' in app_tsx
        assert "LegacySaasRedirect" in app_tsx
        assert "Access denied" in org_layout
        assert "window.location.assign(response.next_url)" in org_create
        assert "organization.member_count" in org_dashboard
        assert (
            "organization.role_label ?? (actor.is_owner_like ? 'Owner-like access' : null)"
            in org_dashboard
        )
        # D1 Option B: billing entry points removed from org dashboard SPA
        assert "const modules = useModules()" not in org_dashboard
        assert "billingEnabled" not in org_dashboard
        assert "useOrgBilling" not in org_dashboard
        assert "final owner cannot be removed or demoted" in org_members.lower()

    def test_react_theme_shell_routes_ship_in_the_runtime_urlconf(self, tmp_path):
        """The host shell reservations render from the runtime URLconf.

        The tenancy-mode orgs reservations and the forms shallow reservations
        stay host-rendered (rule 41's stated exceptions), but they ship in
        ``quickscale_core.runtime.urls`` instead of the user-owned urls.py, and
        the generated urls.py includes the managed URLconf with one line.
        """
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_org_shell_routes"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        urls_py = (output_path / project_name / "urls.py").read_text()
        views_py = (output_path / project_name / "views.py").read_text()
        runtime_urls_path = (
            Path(__file__).resolve().parents[2]
            / "quickscale_core"
            / "src"
            / "quickscale_core"
            / "runtime"
            / "urls.py"
        )
        runtime_urls = runtime_urls_path.read_text()

        assert (
            'react_shell_view = TemplateView.as_view(template_name="index.html")'
            in views_py
        )
        assert "@login_required" in views_py
        assert (
            "def orgs_react_shell_view(request: HttpRequest) -> HttpResponse:"
            in views_py
        )
        assert "from django.middleware.csrf import get_token" in views_py
        assert (
            'return render(request, "index.html", {"csrf_token": get_token(request)})'
            in views_py
        )
        assert 'path("", include("react_org_shell_routes.urls_modules")),' in urls_py
        assert 'path("", react_shell_view, name="home")' in runtime_urls
        assert 're_path(r"^orgs/?$", orgs_shell_view)' in runtime_urls
        assert 're_path(r"^orgs/new/?$", orgs_shell_view)' in runtime_urls
        # The org JSON API at /orgs/api/ must bypass the shell and reach Django.
        assert (
            're_path(r"^orgs/(?!api(?:/|$))[^/]+/?$", orgs_shell_view)' in runtime_urls
        )
        # T1.20: CRM is flat-only — not in org-scoped shell routes.
        assert (
            'r"^orgs/(?!api(?:/|$))[^/]+/(?:blog|listings|members|settings)/?$"'
            in runtime_urls
        )
        assert (
            'r"^orgs/[^/]+/(blog|listings|crm|members|settings)/?$"' not in runtime_urls
        )
        # SA235 (rule 41): the CRM React shell route is manifest-declared and
        # rendered from the managed wiring after the module's own includes.
        assert 're_path(r"^crm/?$"' not in runtime_urls
        assert 'name="crm-shell"' not in runtime_urls
        assert 'r"^(?:profile|settings)/?$"' in runtime_urls
        assert 'r"^(?:profile|blog|listings|settings)/?$"' not in runtime_urls
        # Forms keeps its shallow host reservation: its module entrypoint
        # renders only a mount-point div (rule 41 exception).
        assert 'r"^forms/[^/]+/?$"' in runtime_urls
        # T1.7: forms routes are flat — no org-scoped forms patterns.
        assert 'r"^orgs/[^/]+/forms/?$"' not in runtime_urls
        assert 'r"^orgs/[^/]+/forms/[^/]+/?$"' not in runtime_urls
        assert 'r"^orgs/[^/]+/billing/"' not in runtime_urls
        assert 'r"^orgs/invitations/"' not in runtime_urls
        # The runtime owns the ordering: shell routes, pre-home, social,
        # post-home, then the manifest-declared React shell routes.
        compose_body = runtime_urls.split("def compose_managed_urlpatterns", 1)[1]
        assert compose_body.index("*_shell_urlpatterns(") < compose_body.index(
            "*pre_home,"
        )
        assert compose_body.index("*pre_home,") < compose_body.index(
            "*_social_urlpatterns(),"
        )
        assert compose_body.index("*_social_urlpatterns(),") < compose_body.index(
            "*post_home,"
        )
        assert compose_body.index("*post_home,") < compose_body.index("*spa,")

    def test_orgs_api_paths_bypass_the_react_shell(self, tmp_path):
        """Every /orgs/api/... path falls through the shell to the module include."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_orgs_api_bypass"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        runtime_urls_path = (
            Path(__file__).resolve().parents[2]
            / "quickscale_core"
            / "src"
            / "quickscale_core"
            / "runtime"
            / "urls.py"
        )
        runtime_urls = runtime_urls_path.read_text()
        shell_patterns = [
            re.compile(pattern)
            for pattern in re.findall(r'r"(\^orgs[^"]*)"', runtime_urls)
        ]
        assert len(shell_patterns) >= 4

        # Django matches re_path patterns against the path without its leading
        # slash, so the probe paths below use the same form.
        api_paths = [
            "orgs/api/",
            "orgs/api",
            "orgs/api/acme/",
            "orgs/api/acme/settings/",
            "orgs/api/blog/",
            "orgs/api/listings/",
            "orgs/api/members/",
            "orgs/api/settings/",
        ]
        for path in api_paths:
            assert not any(pattern.match(path) for pattern in shell_patterns), path

        shell_paths = ["orgs/acme/", "orgs/acme/members/", "orgs/acme/settings/"]
        for path in shell_paths:
            assert any(pattern.match(path) for pattern in shell_patterns), path

    def test_react_theme_analytics_support_stays_dormant_and_frontend_only(
        self, tmp_path
    ):
        """Dormant analytics starter support should live in frontend assets only."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_analytics_starter_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        main_source = (output_path / "frontend" / "src" / "main.tsx").read_text()
        analytics_source = (
            output_path / "frontend" / "src" / "lib" / "analytics.ts"
        ).read_text()
        app_source = (output_path / "frontend" / "src" / "App.tsx").read_text()
        django_index = (output_path / "templates" / "index.html").read_text()

        assert "initializeAnalytics()" in main_source
        assert "VITE_POSTHOG_KEY" in analytics_source
        assert "VITE_POSTHOG_HOST" in analytics_source
        assert "your-posthog-key" in analytics_source
        assert "capture_pageview: 'history_change'" in analytics_source
        assert "export function trackSocialLinkClick" in analytics_source
        assert "social_link_click" in analytics_source
        assert "trackSocialLinkClick" not in app_source
        assert "posthog" not in django_index.lower()
        assert "VITE_POSTHOG_KEY" not in django_index

    def test_react_theme_social_click_tracking_stays_on_generated_public_pages(
        self, tmp_path
    ):
        """Social click capture should stay limited to QuickScale-owned public pages."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_social_click_tracking_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        link_tree_page = (
            output_path / "frontend" / "src" / "pages" / "SocialLinkTreePublicPage.tsx"
        ).read_text()
        embeds_page = (
            output_path / "frontend" / "src" / "pages" / "SocialEmbedsPublicPage.tsx"
        ).read_text()
        app_source = (output_path / "frontend" / "src" / "App.tsx").read_text()

        assert "trackSocialLinkClick" in link_tree_page
        assert "surface: 'link_tree'" in link_tree_page
        assert "trackSocialLinkClick" in embeds_page
        assert "surface: 'embeds'" in embeds_page
        assert "trackSocialLinkClick" not in app_source


@pytest.mark.integration
class TestReactThemeRadixUIComponents:
    """Test Radix UI component dependencies"""

    def test_radix_ui_components_included(self, tmp_path):
        """Required Radix UI components should be in dependencies"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_radix_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        with open(output_path / "frontend" / "package.json") as f:
            package = json.load(f)

        deps = package.get("dependencies", {})

        # Essential Radix UI primitives for shadcn/ui
        radix_components = [
            "@radix-ui/react-slot",
            "@radix-ui/react-dialog",
            "@radix-ui/react-dropdown-menu",
            "@radix-ui/react-label",
            "@radix-ui/react-tabs",
            "@radix-ui/react-toast",
            "@radix-ui/react-tooltip",
        ]

        for component in radix_components:
            assert component in deps, f"Missing Radix UI component: {component}"


@pytest.mark.integration
class TestReactThemeTestingSetup:
    """Test testing infrastructure for React theme"""

    def test_vitest_configured(self, tmp_path):
        """Vitest should be properly configured"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_vitest_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        frontend_path = output_path / "frontend"

        # Vitest should be in dev dependencies
        with open(frontend_path / "package.json") as f:
            package = json.load(f)

        dev_deps = package.get("devDependencies", {})
        assert "vitest" in dev_deps
        assert "@vitest/coverage-v8" in dev_deps

        # Testing library should be present
        assert "@testing-library/react" in dev_deps
        assert "@testing-library/jest-dom" in dev_deps

    def test_playwright_configured(self, tmp_path):
        """Playwright should be configured for E2E tests"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_playwright_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        with open(output_path / "frontend" / "package.json") as f:
            package = json.load(f)

        dev_deps = package.get("devDependencies", {})
        assert "@playwright/test" in dev_deps

        # Test script should exist
        scripts = package.get("scripts", {})
        assert "test:e2e" in scripts

    def test_generated_home_e2e_spec_matches_the_dashboard(self, tmp_path):
        """The generated home spec asserts the current dashboard and Django origin.

        The starter's E2E target is the Django-served document (the runtime
        seam), not the Vite dev server, and the heading assertion must follow
        Dashboard.tsx instead of the retired copy.
        """
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_home_e2e_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        spec = (output_path / "frontend" / "e2e" / "home.spec.ts").read_text()
        assert f"Welcome to {project_name}" in spec
        assert "Welcome to your" not in spec

        config = (output_path / "frontend" / "playwright.config.ts").read_text()
        assert "http://127.0.0.1:8000" in config
        assert "webServer" not in config

    def test_generated_public_page_e2e_checks_cover_the_p10_browser_checks(
        self, tmp_path
    ):
        """The generated harness carries every P10 browser check (SA379 b, c)."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_public_e2e_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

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
        # The blog index lists both states a migrated project can serve, so a
        # data-free database exercises its empty state (SA381 d).
        assert "content: ['Blog posts', 'No blog posts available.']" in public_pages
        assert "BROWSER_PATHS = ['/', ...PUBLIC_PAGES.map" in public_pages

        spec = (e2e_path / "public-pages.spec.ts").read_text()
        assert "javaScriptEnabled: false" in spec
        assert "__QUICKSCALE__" in spec
        assert "missing the ${publicPage.module} seam flag" in spec
        assert "moduleFlags[page.module] === true" in spec
        assert "page.on('pageerror'" in spec
        assert "message.type() === 'error'" in spec
        assert "mainLinkHrefs" in spec
        assert "serverLinks.includes(href)" in spec
        assert "script[src]" in spec
        assert 'link[rel="stylesheet"][href]' in spec
        assert "page.request.get(url)" in spec
        # SA379 (c): the JS-on checks wait for the kit readiness marker and
        # fail on a policy violation outside the development asset server.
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
        # Reports and traces stay inside the gitignored dependency tree so a
        # local run cannot leave the working tree dirty.
        assert "node_modules/.cache/playwright-report" in config
        assert "node_modules/.cache/playwright-results" in config
        # The config reads the project's root .env so a local run resolves the
        # same development origin Django and Vite use.
        assert "loadEnv" in config
        assert "applyRootEnvironment" in config

    def test_generated_listings_browser_checks_cover_back_and_gallery(self, tmp_path):
        """The generated listings checks cover Back, axe and keyboard (SA382 c2)."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_listings_e2e_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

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
        """The shell loads htmx, Alpine and the kit widget modules (SA382 c2)."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_widget_runtime"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        base_html = (output_path / "templates" / "base.html").read_text()
        for script in (
            "django_htmx/htmx-2.min.js",
            "frontend/assets/alpine.js",
            "quickscale_ui/js/qs-htmx.js",
            "quickscale_ui/js/qs-ui.js",
            "quickscale_ui/js/qs-boot.js",
        ):
            assert script in base_html, f"the shell does not load {script}"

        settings_py = (output_path / project_name / "settings" / "base.py").read_text()
        assert '"django_htmx"' in settings_py

        vite_config = (output_path / "frontend" / "vite.config.ts").read_text()
        assert "src/alpine.ts" in vite_config
        assert (output_path / "frontend" / "src" / "alpine.ts").exists()
        assert (
            "declare module '@alpinejs/csp'"
            in (output_path / "frontend" / "src" / "vite-env.d.ts").read_text()
        )

    def test_generated_shell_wires_the_failure_detection(self, tmp_path):
        """Both shells load the kit script and the URLconf mounts its view."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_failure_detection_wiring"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        for template_name in ("base.html", "index.html"):
            template = (output_path / "templates" / template_name).read_text()
            assert "quickscale_ui/js/qs-errors.js" in template, template_name

        urls_py = (output_path / project_name / "urls.py").read_text()
        assert 'include("quickscale_ui.urls")' in urls_py

    def test_generated_auth_flow_e2e_checks_cover_both_javascript_modes(self, tmp_path):
        """The generated harness drives the kit account flows (SA383 c)."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_auth_flow_e2e_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        spec_path = output_path / "frontend" / "e2e" / "auth-flows.spec.ts"
        assert spec_path.exists(), "the generated account flow suite is missing"
        spec = spec_path.read_text()

        # Both modes drive the same kit forms, so a script-dependent field or
        # redirect fails with JavaScript disabled as well as enabled.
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

        # The invalid-token states always run; a harness that can mint a token
        # provides these paths so the completing flows run in the browser too.
        assert "QS_E2E_AUTH_RESET_PATH${mode.envSuffix}" in spec
        assert "QS_E2E_AUTH_CONFIRM_PATH${mode.envSuffix}" in spec
        assert "no seeded password-reset link was provided" in spec
        assert "no seeded email-confirmation link was provided" in spec
        assert "an invalid reset link renders the kit warning" in spec
        assert "an invalid confirmation link renders the invalid state" in spec
        assert "moduleFlags.auth !== true" in spec
        assert "__QUICKSCALE__" in spec
        assert "test.info().project.name !== 'chromium'" in spec
        assert "test.only" not in spec


@pytest.mark.integration
class TestReactThemeBaseTemplate:
    """Test base.html template for React theme

    The React theme needs a base.html Django template for server-rendered
    pages (auth module pages, error pages). This prevents TemplateDoesNotExist
    errors when allauth or error handlers render Django templates.
    """

    def test_react_theme_generates_base_html(self, tmp_path):
        """React theme should generate base.html for server-rendered pages"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_base_html_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        base_html = output_path / "templates" / "base.html"
        assert base_html.exists(), (
            "React theme must generate templates/base.html for auth module "
            "and error page compatibility"
        )

    def test_react_base_html_has_required_blocks(self, tmp_path):
        """base.html should provide blocks expected by auth module"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_blocks_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        content = (output_path / "templates" / "base.html").read_text()

        # Auth module base.html extends "base.html" and expects these blocks
        required_blocks = ["title", "extra_css", "content", "extra_js"]
        for block in required_blocks:
            assert f"{{% block {block} %}}" in content, (
                f"base.html missing '{{% block {block} %}}' — "
                f"required by auth module templates"
            )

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
                    "settings": types.SimpleNamespace(
                        DEBUG=False, QS_FRONTEND_ORIGIN=""
                    ),
                }
            )
        )

        assert "qs-header-nav" in rendered
        assert ">App</a>" in rendered
        assert ">Account</a>" in rendered
        assert "qs-main" in rendered

    def test_react_base_html_renders_the_page_seo_head(self, tmp_path, monkeypatch):
        """base.html renders the page's seo object through {% qs_head %} (SA380 e).

        A page that supplies ``seo`` gets the full head: title, description,
        canonical URL, Open Graph fields and JSON-LD.  A page that does not,
        such as the 404/500 pages or the social fallbacks, keeps the plain
        title block instead of failing on the missing object.
        """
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
            Context({"messages": [], "settings": settings, "seo": seo})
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
            Context({"messages": [], "settings": settings})
        )

        assert f"<title>{project_name}</title>" in fallback
        assert "application/ld+json" not in fallback
        assert 'name="description"' not in fallback

    def test_react_base_html_is_valid_html(self, tmp_path):
        """base.html should be a valid standalone HTML document"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_html_valid_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        content = (output_path / "templates" / "base.html").read_text()

        assert "<!doctype html>" in content.lower() or "<!DOCTYPE html>" in content
        assert "<html" in content
        assert "</html>" in content
        assert "<head>" in content or "<head " in content
        assert "</head>" in content
        assert "<body>" in content or "<body " in content
        assert "</body>" in content

    def test_react_base_html_has_static_tag(self, tmp_path):
        """base.html should use Django static template tag"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_static_tag_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        content = (output_path / "templates" / "base.html").read_text()
        assert "{% load static qs_ui %}" in content

    def test_react_base_html_has_messages_support(self, tmp_path):
        """base.html should display Django messages through the kit region."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_messages_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        content = (output_path / "templates" / "base.html").read_text()
        assert "{% load static qs_ui %}" in content
        assert "{% qs_messages %}" in content
        assert "qs-shell-alert" not in content

    def test_react_base_settings_configure_the_kit_form_renderer(self, tmp_path):
        """Generated settings should render forms through the kit renderer."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_form_renderer_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        content = (output_path / project_name / "settings" / "base.py").read_text()
        assert 'FORM_RENDERER = "quickscale_ui.forms.QuickScaleFormRenderer"' in content

    def test_react_base_html_has_back_to_app_link(self, tmp_path):
        """base.html should have navigation back to React app"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_nav_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        content = (output_path / "templates" / "base.html").read_text()
        # Should have a link back to the root (React SPA)
        assert 'href="/"' in content

    def test_error_pages_compatible_with_react_base_html(self, tmp_path):
        """404 and 500 error pages should work with React theme base.html"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_errors_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        # Both error pages extend base.html
        for error_page in ["404.html", "500.html"]:
            error_path = output_path / "templates" / error_page
            assert error_path.exists(), f"{error_page} should exist"
            content = error_path.read_text()
            assert '{% extends "base.html" %}' in content
            assert "{% block content %}" in content

        # Verify base.html exists so the extends chain works
        assert (output_path / "templates" / "base.html").exists()

    def test_generated_settings_registers_installed_modules_context_processor(
        self, tmp_path
    ):
        """Generated settings/base.py must register the project-owned installed_modules
        context processor so that module URLs resolve in the index.html template.

        Without this entry, modules is undefined in the Django template context.

        The context processor must be the project-owned one (not quickscale_core),
        because quickscale_core is not a runtime dependency of the generated project.
        """
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_context_proc_test"
        output_path = tmp_path / project_name
        generator.generate(project_name, output_path)

        # settings/base.py lives inside the project package subdirectory
        base_py = (output_path / project_name / "settings" / "base.py").read_text()

        assert f"{project_name}.context_processors.installed_modules" in base_py, (
            f"settings/base.py must include {project_name}.context_processors.installed_modules "
            "in TEMPLATES context_processors so that module URLs resolve in index.html"
        )
        assert "quickscale_core.context_processors" not in base_py, (
            "settings/base.py must not reference quickscale_core context processors — "
            "quickscale_core is the generator tool and is not available in deployed projects"
        )

    def test_generated_context_processors_resolve_billing_by_route_name(self, tmp_path):
        """Billing URLs come from the module's named routes, not path literals (rule 41)."""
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

        # The user-owned file names no module and no module route: it delegates
        # to the versioned runtime resolver.
        assert "installed_module_context(request)" in source
        for token in (
            "/billing/",
            "/orgs/",
            "QS_BILLING_ENABLED",
            "quickscale_billing:",
        ):
            assert token not in source
        # The runtime resolves the module's named routes and gates on its
        # enabled setting.
        assert "reverse(route_name)" in runtime_urls
        assert '"quickscale_billing:pricing_page"' in runtime_urls
        assert '"quickscale_billing:dashboard"' in runtime_urls
        assert "module_enabled_setting(module)" in runtime_urls


@pytest.mark.integration
class TestReactThemeAuthUrls:
    """Test that React theme auth links match Django auth URL patterns

    The React ProfilePage contains hardcoded <a href> links to Django-served
    auth pages. These must exactly match the URL patterns defined in the auth
    module's urls.py and django-allauth, otherwise users get 404 errors.

    Regression test for: /accounts/account-delete/ vs /accounts/account/delete/
    """

    # URLs from django-allauth mounted at /accounts/
    ALLAUTH_URLS = {
        "/accounts/login/",
        "/accounts/signup/",
        "/accounts/password/change/",
        "/accounts/password/reset/",
    }

    # Custom auth module URLs (from quickscale_modules_auth/urls.py)
    CUSTOM_AUTH_URLS = {
        "/accounts/profile/",
        "/accounts/profile/edit/",
        "/accounts/account/delete/",
    }

    VALID_AUTH_URLS = ALLAUTH_URLS | CUSTOM_AUTH_URLS

    def test_profile_page_auth_urls_are_valid(self, tmp_path):
        """All hardcoded auth URLs in ProfilePage must match Django URL patterns"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_auth_urls_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        profile_page = output_path / "frontend" / "src" / "pages" / "ProfilePage.tsx"
        assert profile_page.exists(), "ProfilePage.tsx should be generated"

        content = profile_page.read_text()

        # Extract all /accounts/ hrefs from the generated file
        hrefs = re.findall(r'href="(/accounts/[^"]+)"', content)
        assert len(hrefs) > 0, "ProfilePage should contain auth links"

        for href in hrefs:
            assert href in self.VALID_AUTH_URLS, (
                f"ProfilePage contains invalid auth URL: {href}\n"
                f"Valid URLs are: {sorted(self.VALID_AUTH_URLS)}"
            )

    def test_account_delete_url_uses_slash_separator(self, tmp_path):
        """Account delete URL must use /account/delete/ not /account-delete/"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_delete_url_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        profile_page = output_path / "frontend" / "src" / "pages" / "ProfilePage.tsx"
        content = profile_page.read_text()

        # The correct URL pattern from auth module urls.py
        assert "/accounts/account/delete/" in content, (
            "ProfilePage must link to /accounts/account/delete/ "
            "(matching auth module URL pattern)"
        )

        # The incorrect hyphenated form must NOT be present
        assert "/accounts/account-delete/" not in content, (
            "ProfilePage must NOT use /accounts/account-delete/ — "
            "the correct URL is /accounts/account/delete/"
        )

    def test_all_expected_auth_links_present(self, tmp_path):
        """ProfilePage should contain links to all essential auth pages"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "react_auth_links_test"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        profile_page = output_path / "frontend" / "src" / "pages" / "ProfilePage.tsx"
        content = profile_page.read_text()

        expected_urls = [
            "/accounts/login/",
            "/accounts/signup/",
            "/accounts/profile/",
            "/accounts/password/change/",
            "/accounts/password/reset/",
            "/accounts/account/delete/",
        ]

        for url in expected_urls:
            assert url in content, f"ProfilePage missing expected auth link: {url}"


def _kit_template_dir() -> Path:
    """Return the installed kit's template directory."""
    import quickscale_ui

    return Path(quickscale_ui.__file__).resolve().parent / "templates"


def _patch_kit_partial_rendering(monkeypatch) -> None:
    """Render kit partials through a local engine instead of a Django backend.

    The generated-project tests configure a bare Django settings object without
    ``INSTALLED_APPS`` or ``TEMPLATES``.  A real project resolves ``qs_ui``
    partials through the default engine; here a local engine over the kit's
    template directory does the same so the shell can be rendered hermetically.
    """
    from django.template import Context, Engine

    from quickscale_ui.templatetags import _core

    engine = Engine(
        dirs=[str(_kit_template_dir())],
        libraries={"qs_ui": "quickscale_ui.templatetags.qs_ui"},
    )

    def render_to_string(template_name, context=None, request=None, using=None):
        return engine.get_template(template_name).render(Context(context or {}))

    monkeypatch.setattr(_core, "render_to_string", render_to_string)


def _seam_urlconf() -> types.ModuleType:
    """A minimal URLconf resolving the seam's named routes for renders."""
    from django.urls import include, path

    def _view(request):
        return None

    urlconf = types.ModuleType("_quickscale_seam_test_urls")
    urlconf.urlpatterns = [
        path("", _view, name="home"),
        path("crm", _view, name="quickscale_crm_shell"),
        path("social", _view, name="social-link-tree"),
        path("social/embeds", _view, name="social-embeds"),
        path(
            "analytics/",
            include(([path("", _view, name="dashboard")], "quickscale_analytics")),
        ),
    ]
    return urlconf


@pytest.mark.integration
class TestReactThemeModuleActivationMatrix:
    """Validate React module activation behavior for none/some/all selections."""

    APP_BACKED_MODULES = [
        "auth",
        "blog",
        "listings",
        "crm",
        "forms",
        "storage",
        "backups",
        "notifications",
        "billing",
    ]

    @staticmethod
    def _extract_named_imports(source: str, module: str) -> set[str]:
        """Extract named imports for a module from generated TypeScript source."""
        match = re.search(
            rf"import\s*\{{(?P<body>.*?)\}}\s*from\s*'{re.escape(module)}'",
            source,
            re.DOTALL,
        )
        assert match is not None, f"Missing import from {module}"
        return {
            imported_name.strip()
            for imported_name in match.group("body").split(",")
            if imported_name.strip()
        }

    @staticmethod
    def _assert_no_hardcoded_billing_paths(source: str) -> None:
        """Billing navigation should flow through shared module path config."""
        for hardcoded_path in ("/billing/pricing/", "/billing/dashboard/"):
            assert hardcoded_path not in source

    @staticmethod
    def _resolved_flags(installed_apps: list[str]) -> dict[str, bool]:
        """Resolve the runtime seam flags for an installed-app set.

        Rule 31: the flags resolve in the ``quickscale_seam`` runtime tag from
        the shipped inventory and the live settings, so the activation matrix
        is a resolution property, not emitted template text.  Every shipped
        module's enabled setting is on here, leaving ``INSTALLED_APPS`` to
        drive each flag.
        """
        settings_obj = types.SimpleNamespace(
            INSTALLED_APPS=list(installed_apps),
            **{module.enabled_setting: True for module in seam_modules()},
        )
        return seam_module_flags(settings_obj)

    def test_index_template_renders_the_runtime_seam_tags(self, tmp_path):
        """The generated index renders the seam through runtime tags, not per-module lines."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_module_matrix"
        generator.generate("react_module_matrix", output_path)

        index_html = (output_path / "templates" / "index.html").read_text()
        assert "{% load static quickscale_seam %}" in index_html
        assert '{% seam_config_json project_name="react_module_matrix" %}' in index_html
        # SA377 (b): the seam is one JSON data block, not an inline assignment.
        assert "window.__QUICKSCALE__ = {" not in index_html
        assert "{% seam_module_flags %}" not in index_html
        assert "{% seam_module_paths %}" not in index_html
        assert "{% seam_module_document_paths %}" not in index_html
        # Rule 31: neither an activation test nor a per-module key stays in the
        # emitted file; the runtime tag owns both.
        assert "INSTALLED_APPS" not in index_html
        for module in self.APP_BACKED_MODULES:
            assert f"{module}:" not in index_html
        assert "teams:" not in index_html

    @pytest.mark.parametrize(
        ("installed_apps", "expected_true"),
        [
            ([], set()),  # none
            (  # some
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
            (  # all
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
        """The runtime seam flags follow the installed-and-enabled rule."""
        resolved_flags = self._resolved_flags(installed_apps)
        expected_flags = {module: module in expected_true for module in resolved_flags}

        assert resolved_flags == expected_flags

    def test_index_template_resolves_the_social_seam_at_runtime(self, tmp_path):
        """The generated index exposes social through the runtime seam, not literal lines."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_social_activation"
        generator.generate("react_social_activation", output_path)

        index_html = (output_path / "templates" / "index.html").read_text()

        # Rule 31: the activation condition and the {% url %}-based paths live
        # in the runtime tag library; the emitted template names neither.
        assert (
            '{% seam_config_json project_name="react_social_activation" %}'
            in index_html
        )
        assert "quickscale_modules_social" not in index_html
        assert "social-link-tree" not in index_html
        assert "social-embeds" not in index_html

    def test_index_template_module_paths_render_the_runtime_tag(self, tmp_path):
        """Rule 31: modulePaths renders the runtime tag, never a mount literal."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_seam_paths"
        generator.generate("react_seam_paths", output_path)

        index_html = (output_path / "templates" / "index.html").read_text()

        assert '{% seam_config_json project_name="react_seam_paths" %}' in index_html
        for mount_literal in (
            '"/crm/"',
            '"/analytics/"',
            '"/social"',
            '"/social/embeds"',
        ):
            assert mount_literal not in index_html, (
                f"modulePaths must not carry the mount literal {mount_literal}"
            )

        urls_py = (output_path / "react_seam_paths" / "urls.py").read_text()
        assert 'path("", include("react_seam_paths.urls_modules")),' in urls_py

    def test_react_theme_billing_window_config_flag(self, tmp_path):
        """Billing is a runtime module flag, never a module path."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_billing_window_config"
        generator.generate("react_billing_window_config", output_path)

        index_html = (output_path / "templates" / "index.html").read_text()

        # Rule 31: the flags render through the runtime tag; the emitted file
        # carries no literal per-module key, and billing has no modulePaths
        # entry (D1 Option B: removed until the session-sync contract exists).
        assert (
            '{% seam_config_json project_name="react_billing_window_config" %}'
            in index_html
        )
        assert "billing:" not in index_html
        assert "/billing/dashboard/" not in index_html

    def test_react_theme_billing_test_fixtures_no_module_path(self, tmp_path):
        """Generated test fixtures must not include modulePaths.billing (D1-REV-001)."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_billing_test_fixtures"
        generator.generate("react_billing_test_fixtures", output_path)

        app_test = (
            output_path / "frontend" / "src" / "test" / "App.test.tsx"
        ).read_text()
        social_test = (
            output_path / "frontend" / "src" / "test" / "PublicSocialPages.test.tsx"
        ).read_text()

        # D1 Option B: modulePaths.billing removed from the QuickScaleModulePaths contract
        assert "billing: '/billing/pricing/'" not in app_test
        assert "billing: '/billing/pricing/'" not in social_test
        # SA276: the module flags derive from the generated key manifest, so
        # neither fixture lists the billing flag.
        assert "from '@/test/seamFixtures'" in app_test
        assert "from '@/test/seamFixtures'" in social_test
        assert "billing:" not in app_test
        assert "billing:" not in social_test

    def test_react_theme_billing_dashboard_card(self, tmp_path):
        """Generated React dashboard should not surface a billing card (D1 Option B)."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_billing_dashboard_card"
        generator.generate("react_billing_dashboard_card", output_path)

        dashboard = (
            output_path / "frontend" / "src" / "pages" / "Dashboard.tsx"
        ).read_text()

        # D1 Option B: billing card removed until session-sync contract exists
        assert "key: 'billing'" not in dashboard
        assert "name: 'Billing'" not in dashboard
        assert "_modulePaths.billing" not in dashboard
        # buildModuleInfo still exists for remaining modules
        assert "buildModuleInfo(" in dashboard
        assert "_modulePaths as unknown as Record<string, string>" in dashboard
        self._assert_no_hardcoded_billing_paths(dashboard)

    def test_react_theme_billing_sidebar_nav_entry(self, tmp_path):
        """Generated React sidebar should not include a billing nav entry (D1 Option B)."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_billing_sidebar_nav"
        generator.generate("react_billing_sidebar_nav", output_path)

        sidebar = (
            output_path / "frontend" / "src" / "components" / "layout" / "Sidebar.tsx"
        ).read_text()

        # D1 Option B: billing nav entry removed until session-sync contract exists
        assert "name: 'Billing'" not in sidebar
        assert "billingPath" not in sidebar
        assert "CreditCard" not in sidebar
        self._assert_no_hardcoded_billing_paths(sidebar)

    def test_react_theme_billing_no_spa_route(self, tmp_path):
        """Generated React router should not claim a starter-owned billing route."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_billing_no_spa_route"
        generator.generate("react_billing_no_spa_route", output_path)

        app_tsx = (output_path / "frontend" / "src" / "App.tsx").read_text()

        assert "BillingPage" not in app_tsx
        assert 'path="/billing"' not in app_tsx
        assert 'path="/billing/pricing"' not in app_tsx
        assert 'path="/billing/dashboard"' not in app_tsx

    def test_react_theme_billing_modules_hook_interface(self, tmp_path):
        """Generated seam declaration exposes billing's flag and API base, never a module path (D1 Option B)."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_billing_modules_hook"
        generator.generate("react_billing_modules_hook", output_path)

        declaration = (
            output_path / "frontend" / "src" / "quickscaleSeam.d.ts"
        ).read_text()
        use_modules = (
            output_path / "frontend" / "src" / "hooks" / "useModules.ts"
        ).read_text()
        modules_interface = declaration.split(
            "export interface QuickScaleModules {", 1
        )[1].split(
            "\n}\n\nexport interface QuickScaleModulePaths",
            1,
        )[0]
        module_paths_interface = declaration.split(
            "export interface QuickScaleModulePaths {", 1
        )[1].split("\n}\n\nexport interface QuickScaleModuleApiPaths", 1)[0]
        module_api_paths_interface = declaration.split(
            "export interface QuickScaleModuleApiPaths {", 1
        )[1]
        owner_interface = use_modules.split("interface QuickScaleOwnerConfig {", 1)[
            1
        ].split("\n}\n\nexport type PublicSocialSurface", 1)[0]

        assert "billing: boolean" in modules_interface
        # D1 Option B: billing path removed from module paths until session-sync contract exists
        assert "billing: string" not in module_paths_interface
        # Rule 41: the seam's moduleApiPaths carries the billing API base.
        assert "billing: string" in module_api_paths_interface
        assert "mode: QuickScaleOwnerMode" in owner_interface
        assert "currentOrgSlug: string | null" in owner_interface
        # SA276: the hook imports the declaration's types instead of naming
        # modules; module-flag defaults are resolved at runtime, not emitted
        # as constants.
        assert "from '@/quickscaleSeam'" in use_modules

    def test_react_theme_storage_module_appears_in_frontend_config_and_dashboard(
        self, tmp_path
    ):
        """Generated React theme should expose storage in module config and dashboard UI."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_storage_visibility"
        generator.generate("react_storage_visibility", output_path)

        declaration = (
            output_path / "frontend" / "src" / "quickscaleSeam.d.ts"
        ).read_text()
        dashboard = (
            output_path / "frontend" / "src" / "pages" / "Dashboard.tsx"
        ).read_text()

        assert "storage: boolean" in declaration
        assert "key: 'storage'" in dashboard
        assert "name: 'Storage'" in dashboard
        assert "href: '/settings'" in dashboard

    def test_react_theme_operational_modules_appear_in_config_and_navigation(
        self, tmp_path
    ):
        """Generated React theme should expose admin-backed and social modules in the UI."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_operational_modules"
        generator.generate("react_operational_modules", output_path)

        use_modules = (
            output_path / "frontend" / "src" / "hooks" / "useModules.ts"
        ).read_text()
        declaration = (
            output_path / "frontend" / "src" / "quickscaleSeam.d.ts"
        ).read_text()
        index_html = (output_path / "templates" / "index.html").read_text()
        dashboard = (
            output_path / "frontend" / "src" / "pages" / "Dashboard.tsx"
        ).read_text()
        sidebar = (
            output_path / "frontend" / "src" / "components" / "layout" / "Sidebar.tsx"
        ).read_text()
        app_tsx = (output_path / "frontend" / "src" / "App.tsx").read_text()
        crm_page = (
            output_path / "frontend" / "src" / "pages" / "CrmPage.tsx"
        ).read_text()
        seam_hooks = (
            output_path / "frontend" / "src" / "quickscaleSeam.hooks.ts"
        ).read_text()
        settings_page = (
            output_path / "frontend" / "src" / "pages" / "SettingsPage.tsx"
        ).read_text()
        normalized_crm_page = " ".join(crm_page.split())

        assert "backups: boolean" in declaration
        assert "notifications: boolean" in declaration
        assert "billing: boolean" in declaration
        assert "social: boolean" in declaration
        assert "teams: boolean" not in declaration
        assert "modulePaths" in use_modules
        assert "owner:" in use_modules
        assert "crm: string" in declaration
        # SA276: the hook imports the declaration's types; module-path default
        # values are not emitted as constants.
        assert "from '@/quickscaleSeam'" in use_modules
        # D1 Option B: billing path removed from module paths until session-sync contract exists
        module_paths_interface = declaration.split(
            "export interface QuickScaleModulePaths {", 1
        )[1].split("\n}\n\nexport interface QuickScaleModuleApiPaths", 1)[0]
        assert "billing: string" not in module_paths_interface
        # Rule 41: the seam's moduleApiPaths carries the billing API base.
        module_api_paths_interface = declaration.split(
            "export interface QuickScaleModuleApiPaths {", 1
        )[1]
        assert "billing: string" in module_api_paths_interface
        assert "social: string" in declaration
        assert "QuickScaleOwnerMode" in use_modules
        assert (
            '{% seam_config_json project_name="react_operational_modules" %}'
            in index_html
        )
        assert "window.__QUICKSCALE__ = {" not in index_html

        assert "key: 'backups'" in dashboard
        assert "name: 'Backups'" in dashboard
        assert "href: '/admin/quickscale_backups/backuppolicy/'" in dashboard
        assert "key: 'notifications'" in dashboard
        assert "name: 'Notifications'" in dashboard
        assert "href: '/admin/quickscale_notifications/'" in dashboard
        assert "key: 'social'" in dashboard
        assert "name: 'Social'" in dashboard
        assert "_modulePaths.social" in dashboard
        # D1 Option B: billing dashboard card removed
        assert "key: 'billing'" not in dashboard
        assert "name: 'Billing'" not in dashboard
        assert "_modulePaths.billing" not in dashboard
        assert "_modulePaths.crm" in dashboard
        assert "actionLabel: 'Open workspace'" in dashboard
        assert "key: 'teams'" not in dashboard
        assert "reloadDocument={mod.reloadDocument}" in dashboard
        assert "lg:grid-cols-4" in dashboard

        assert "OrgSwitcher" in sidebar
        assert "useOrgNavigation" in sidebar
        assert "name: 'Organizations'" in sidebar
        assert "name: 'Members'" in sidebar
        assert "href: appPaths.crm" in sidebar
        assert "name: 'Social'" in sidebar
        assert "modulePaths.social" in sidebar
        # D1 Option B: billing sidebar nav entry removed
        assert "name: 'Billing'" not in sidebar
        assert "billingPath" not in sidebar
        assert "name: 'Teams'" not in sidebar
        assert "name: 'Notifications'" not in sidebar
        assert "name: 'Backups'" not in sidebar
        assert "reloadDocument={item.reloadDocument}" in sidebar

        assert "const ownerMode = useOwnerMode()" in app_tsx
        assert 'path="/orgs"' in app_tsx
        assert 'path="/orgs/new"' in app_tsx
        assert 'path="/orgs/:orgSlug"' in app_tsx
        assert "OrgLayout" in app_tsx
        assert "OrgDashboardPage" in app_tsx
        assert "OrgMembersPage" in app_tsx
        assert "OrgSettingsPage" in app_tsx
        assert "LegacySaasRedirect" in app_tsx
        assert "CRM Workspace" in crm_page
        assert "useOrgNavigation" in crm_page
        assert "appPaths.crm" in crm_page
        assert "documentPaths.crmApiBase" in crm_page
        assert "The Django dashboard at" in normalized_crm_page
        assert "documentPaths.crmDashboard" in crm_page
        assert "remains staff-only." not in normalized_crm_page
        assert "is available to organization viewers." in normalized_crm_page
        assert "CRM Dashboard" in crm_page
        # SA320: the CRM resource contract lives in the managed hook file, not
        # in the user-owned page.
        assert "from '@/quickscaleSeam.hooks'" in crm_page
        assert "CRM_RESOURCE_PATHS" in crm_page
        assert "interface CrmStats" not in crm_page
        assert "export interface CrmStats" in seam_hooks
        assert "export const CRM_RESOURCE_PATHS" in seam_hooks
        assert "stats: 'stats/'" in seam_hooks
        assert "contacts: number" in seam_hooks

        assert "Storage & CDN" in settings_page
        assert "No admin config surface" in settings_page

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

        # The runtime URLconf keeps the theme's inactive fallback for an absent
        # or switched-off module; the module's manifest mounts its page views
        # ahead of it (covered by the social module's own tests).
        assert social_route in runtime_urls
        assert embeds_route in runtime_urls
        # The user-owned urls.py ships no catch-all: the managed URLconf's
        # declared routes are the whole public entry. The shell's navigation
        # is project-owned and carries no module slot.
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
        """Public social pages should render static asset URLs from site root."""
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

        engine = Engine(
            dirs=[str(output_path / "templates"), str(_kit_template_dir())],
            libraries={
                "i18n": "django.templatetags.i18n",
                "static": static_module.__name__,
                "quickscale_seam": "quickscale_core.runtime.seam_tags",
                "qs_ui": "quickscale_ui.templatetags.qs_ui",
            },
        )
        _patch_kit_partial_rendering(monkeypatch)

        rendered = engine.get_template("social/embeds.html").render(
            Context(
                {
                    "messages": [],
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
        """Rule 1 (D3): a switched-off module leaves both public pages on the
        inactive branch, and an enabled module renders its payload without a
        React mount."""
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

        engine = Engine(
            dirs=[str(output_path / "templates"), str(_kit_template_dir())],
            libraries={
                "i18n": "django.templatetags.i18n",
                "static": static_module.__name__,
                "quickscale_seam": "quickscale_core.runtime.seam_tags",
                "qs_ui": "quickscale_ui.templatetags.qs_ui",
            },
        )
        _patch_kit_partial_rendering(monkeypatch)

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

    def test_react_routes_cover_all_module_navigation_targets(self, tmp_path):
        """React router should include routes for every module link exposed by the UI."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_route_matrix"
        generator.generate("react_route_matrix", output_path)

        app_tsx = (output_path / "frontend" / "src" / "App.tsx").read_text()

        # Rule 31: module page routes take their paths from the seam.
        for module_route in (
            "{modules.blog && <Route path={modulePaths.blog}",
            "{modules.listings && <Route path={modulePaths.listings}",
            "{modules.crm && <Route path={modulePaths.crm}",
        ):
            assert module_route in app_tsx, f"Missing seam-backed route: {module_route}"
        for path in ["/profile", "/orgs", "/orgs/new"]:
            assert f'path="{path}"' in app_tsx, f"Missing route for {path}"
        for nested_path in [
            'path="/orgs/:orgSlug"',
            'path="members"',
            'path="settings"',
        ]:
            assert nested_path in app_tsx, f"Missing route for {nested_path}"
        # The saas workspace mounts blog and listings under the org route
        # through the module's own seam path, so the nested members stay
        # derived too.
        assert (
            "{modules.blog && <Route path={orgModuleRoute(modulePaths.blog)}" in app_tsx
        )
        assert (
            "{modules.listings && <Route path={orgModuleRoute(modulePaths.listings)}"
            in app_tsx
        )
        # T1.20: CRM is flat-only — not nested under orgs.
        assert 'path="/crm"' not in app_tsx
        assert 'path="crm"' not in app_tsx
        assert 'path="/forms/:slug"' in app_tsx
        assert "LegacySaasRedirect" in app_tsx
        assert 'path="/crm-workspace"' not in app_tsx
        assert 'path="/billing"' not in app_tsx
        assert 'path="/teams"' not in app_tsx

    def test_react_theme_does_not_generate_billing_and_teams_pages(self, tmp_path):
        """Billing/Teams starter pages should stay absent until those modules ship."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_module_pages"
        generator.generate("react_module_pages", output_path)

        assert not (
            output_path / "frontend" / "src" / "pages" / "BillingPage.tsx"
        ).exists()
        assert not (
            output_path / "frontend" / "src" / "pages" / "TeamsPage.tsx"
        ).exists()

    def test_react_theme_emits_dormant_optional_page_files(self, tmp_path):
        """After SA105, optional page files are always emitted as dormant files."""
        generator = ProjectGenerator(theme="showcase_react", selected_modules=["blog"])
        output_path = tmp_path / "react_optional_dormant"
        generator.generate("react_optional_dormant", output_path)

        pages_dir = output_path / "frontend" / "src" / "pages"

        # All module pages are always emitted (dormant files)
        assert (pages_dir / "BlogPage.tsx").exists()
        for dormant in (
            "CrmPage.tsx",
            "FormsPage.tsx",
            "ListingsPage.tsx",
            "SocialLinkTreePublicPage.tsx",
            "SocialEmbedsPublicPage.tsx",
        ):
            assert (pages_dir / dormant).exists(), (
                f"{dormant} should be emitted as a dormant file after SA105."
            )

        # Forms-related components and hooks are also always emitted as dormant
        assert (
            output_path
            / "frontend"
            / "src"
            / "components"
            / "forms"
            / "FormRenderer.tsx"
        ).exists()
        assert (
            output_path / "frontend" / "src" / "hooks" / "useFormSchema.ts"
        ).exists()

    def test_react_theme_empty_selected_modules_keeps_core_and_dormant_pages(
        self, tmp_path
    ):
        """After SA105, even with no modules selected, all pages are emitted (core + dormant)."""
        generator = ProjectGenerator(theme="showcase_react", selected_modules=[])
        output_path = tmp_path / "react_empty_modules"
        generator.generate("react_empty_modules", output_path)

        pages_dir = output_path / "frontend" / "src" / "pages"
        for core_page in (
            "Dashboard.tsx",
            "SettingsPage.tsx",
            "ProfilePage.tsx",
            "NotFound.tsx",
        ):
            assert (pages_dir / core_page).exists(), (
                f"Core page {core_page} should be present even without modules."
            )

        # Optional module pages are also emitted as dormant files after SA105.
        for dormant in (
            "BlogPage.tsx",
            "CrmPage.tsx",
            "FormsPage.tsx",
            "ListingsPage.tsx",
            "SocialLinkTreePublicPage.tsx",
            "SocialEmbedsPublicPage.tsx",
        ):
            assert (pages_dir / dormant).exists()
