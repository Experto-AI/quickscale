"""Tests for theme system functionality"""

from pathlib import Path

import pytest

from quickscale_core.generator import ProjectGenerator
from quickscale_core.generator.generator import (
    REACT_THEME_SHARED_DJANGO_TEMPLATES,
)


def _template_root() -> Path:
    """Return the installed generator's template root."""
    import quickscale_core

    return Path(quickscale_core.__file__).parent / "generator" / "templates"


def _shadowed_root_templates(template_dir: Path) -> list[str]:
    """Return root templates whose emitted path a ``common/`` copy already claims.

    Root templates under ``project_name/`` and ``github/`` emit to the package
    and workflow directories, so a same-named ``common/`` copy is not a shadow.
    """
    common_dir = template_dir / "common"
    shadowed: list[str] = []
    for path in sorted(template_dir.rglob("*.j2")):
        rel = path.relative_to(template_dir)
        if rel.parts[0] in {"themes", "common", "project_name", "github"}:
            continue
        if (common_dir / rel).is_file():
            shadowed.append(str(rel))
    return shadowed


def _admin_emit_path(source: str) -> str:
    """Return the emitted project path for a shared admin source."""
    return str(Path(source).relative_to("common").with_suffix(""))


def _assert_admin_sources_resolve(template_root: Path) -> None:
    """Assert the mapping prefers a theme copy, then the common source."""
    from quickscale_core.generator import get_generator_emission_mapping

    mapping = get_generator_emission_mapping(template_root, theme="showcase_react")
    for source in REACT_THEME_SHARED_DJANGO_TEMPLATES:
        relative = Path(source).relative_to("common")
        theme_source = Path("themes/showcase_react") / relative
        expected = (
            str(theme_source) if (template_root / theme_source).is_file() else source
        )
        assert mapping[_admin_emit_path(source)] == expected


def _assert_admin_source_layout(template_root: Path) -> None:
    """Assert the common sources exist and no root copy shadows them."""
    for source in REACT_THEME_SHARED_DJANGO_TEMPLATES:
        assert (template_root / source).is_file(), source

    root_admin_dir = template_root / "templates" / "admin"
    assert not (root_admin_dir / "index.html.j2").exists()
    assert not (root_admin_dir / "app_index.html.j2").exists()


class TestThemeInitialization:
    """Test theme parameter initialization"""

    def test_default_theme(self, tmp_path: Path) -> None:
        """Generator should use showcase_react as default theme"""
        generator = ProjectGenerator()
        assert generator.theme == "showcase_react"

    def test_invalid_theme_name(self, tmp_path: Path) -> None:
        """Generator should reject invalid theme names"""
        with pytest.raises(ValueError, match="Invalid theme 'invalid_theme'"):
            ProjectGenerator(theme="invalid_theme")

    def test_available_themes_list(self, tmp_path: Path) -> None:
        """Error message should list available themes (only showcase_react remains)"""
        with pytest.raises(ValueError, match="Available themes"):
            ProjectGenerator(theme="nonexistent")

    def test_showcase_html_is_rejected(self) -> None:
        """showcase_html should be rejected as a retired theme."""
        with pytest.raises(ValueError, match="showcase_html"):
            ProjectGenerator(theme="showcase_html")


class TestThemeValidation:
    """Test theme directory validation"""

    def test_htmx_theme_is_not_supported(self) -> None:
        """showcase_htmx should be rejected as an unsupported theme."""
        with pytest.raises(ValueError, match="showcase_htmx"):
            ProjectGenerator(theme="showcase_htmx")

    def test_react_theme_directory_exists(self) -> None:
        """showcase_react theme directory should exist"""
        generator = ProjectGenerator(theme="showcase_react")
        theme_dir = generator.template_dir / "themes" / "showcase_react"
        assert theme_dir.exists()


class TestThemeTemplateResolution:
    """Test theme-specific template path resolution"""

    def test_common_template_fallback(self, tmp_path: Path) -> None:
        """_get_theme_template_path should fall back to common templates"""
        template_dir = tmp_path / "templates"
        (template_dir / "themes" / "showcase_react").mkdir(parents=True)
        common_dir = template_dir / "common" / "templates" / "admin"
        common_dir.mkdir(parents=True)
        (common_dir / "index.html.j2").write_text("common")

        generator = ProjectGenerator(theme="showcase_react", template_dir=template_dir)
        path = generator._get_theme_template_path("templates/admin/index.html.j2")
        assert path == "common/templates/admin/index.html.j2"


class TestProjectGenerationWithTheme:
    """Test complete project generation with themes"""

    def test_generate_with_default_theme(self, tmp_path: Path) -> None:
        """Generate project with default theme"""
        generator = ProjectGenerator()
        project_name = "testproject"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        # Verify the build-time frontend and Django templates exist
        assert (output_path / "frontend" / "package.json").exists()
        assert (output_path / "frontend" / "vite.config.ts").exists()
        assert (output_path / "frontend" / "src" / "analytics.ts").exists()
        assert (output_path / "templates" / "base.html").exists()
        assert (output_path / "templates" / "dashboard.html").exists()
        assert not (output_path / "templates" / "index.html").exists()

        # Verify backend files exist
        assert (output_path / "manage.py").exists()
        assert (output_path / "pyproject.toml").exists()

    def test_generate_with_react_theme(self, tmp_path: Path) -> None:
        """Generate project with showcase_react theme"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "testproject_react"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        # Verify the build-time frontend structure
        assert (output_path / "frontend" / "package.json").exists()
        assert (output_path / "frontend" / "vite.config.ts").exists()
        assert (output_path / "frontend" / "src" / "index.css").exists()
        assert (output_path / "frontend" / "src" / "alpine.ts").exists()
        assert not (output_path / "frontend" / "src" / "App.tsx").exists()

        # Verify the Django-rendered theme pages exist
        assert (output_path / "templates" / "dashboard.html").exists()
        assert not (output_path / "templates" / "index.html").exists()

        # Verify base.html exists (required by auth module and error pages)
        assert (output_path / "templates" / "base.html").exists()
        base_html = (output_path / "templates" / "base.html").read_text()
        assert "<!doctype html>" in base_html.lower() or "<!DOCTYPE html>" in base_html
        assert "{% block content %}" in base_html
        assert "{% block extra_css %}" in base_html
        assert "{% block extra_js %}" in base_html
        assert "{% block title %}" in base_html

        # Check Dockerfile has node parts
        dockerfile = (output_path / "Dockerfile").read_text()
        assert "FROM node:24.22.1-slim as frontend-builder" in dockerfile
        assert "pnpm run build" in dockerfile

    def test_generated_makefile_respects_frontend_presence(
        self,
        tmp_path: Path,
    ) -> None:
        """Generated Makefile should include frontend targets for React theme."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "testproject_react"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        makefile = (output_path / "Makefile").read_text()

        assert (output_path / "frontend" / "package.json").exists()
        assert "cd frontend && pnpm test:coverage;" in makefile

    def test_react_theme_vite_config_has_consistent_filenames(
        self, tmp_path: Path
    ) -> None:
        """Vite config should use consistent filenames for Django compatibility"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "testproject_react"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        vite_config = (output_path / "frontend" / "vite.config.ts").read_text()
        # Check for consistent filename config (no hashes)
        assert "entryFileNames: 'assets/[name].js'" in vite_config
        assert "assetFileNames: 'assets/[name].[ext]'" in vite_config

    def test_react_theme_production_settings_override_static_storage(
        self, tmp_path: Path
    ) -> None:
        """React theme should disable manifest URL rewriting for staticfiles storage."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "testproject_react"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        production_settings = (
            output_path / project_name / "settings" / "production.py"
        ).read_text()
        assert 'STORAGES["staticfiles"]' in production_settings
        assert "whitenoise.storage.CompressedStaticFilesStorage" in production_settings


class TestBackwardCompatibility:
    """Test backward compatibility with existing code"""

    def test_generator_without_theme_parameter(self, tmp_path: Path) -> None:
        """Generator should work without theme parameter (backward compatible)"""
        # Old code: ProjectGenerator()
        generator = ProjectGenerator()
        project_name = "testproject"
        output_path = tmp_path / project_name

        # Should generate successfully with default theme
        generator.generate(project_name, output_path)
        assert output_path.exists()


class TestReactThemeBuildCompatibility:
    """Test React theme TypeScript/build compatibility.

    These tests verify that the generated React frontend can be built
    without TypeScript errors, ensuring production deployments succeed.
    """

    def test_react_theme_no_unused_imports(self, tmp_path: Path) -> None:
        """Verify React theme files have no unused imports.

        This is a critical test because unused imports cause TypeScript
        compilation to fail with noUnusedLocals: true, which breaks
        Docker builds.

        Regression test for: Button import in Sidebar.tsx causing build failure.
        """
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "testproject_react"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        # Check the emitted TypeScript modules for unused imports
        tsx_files = [
            "frontend/src/alpine.ts",
            "frontend/src/analytics.ts",
        ]

        for tsx_file in tsx_files:
            filepath = output_path / tsx_file
            if filepath.exists():
                content = filepath.read_text()
                # Check each import statement
                import_lines = [
                    line
                    for line in content.split("\n")
                    if line.strip().startswith("import")
                ]
                for import_line in import_lines:
                    # Extract imported names
                    if "{" in import_line and "}" in import_line:
                        imports_part = import_line.split("{")[1].split("}")[0]
                        imports = [i.strip() for i in imports_part.split(",")]
                        for imported_name in imports:
                            # Clean up 'as' aliases
                            clean_name = imported_name.split(" as ")[0].strip()
                            if clean_name:
                                # Check if the imported name is actually used in the file
                                # (excluding the import line itself)
                                content_without_imports = "\n".join(
                                    line
                                    for line in content.split("\n")
                                    if not line.strip().startswith("import")
                                )
                                # Simple check: name should appear somewhere in the file
                                assert clean_name in content_without_imports, (
                                    f"Unused import '{clean_name}' in {tsx_file}. "
                                    f"This will cause TypeScript build to fail."
                                )

    def test_react_theme_dockerfile_correct_paths(self, tmp_path: Path) -> None:
        """Verify Dockerfile copies frontend assets correctly.

        The Dockerfile must copy built assets with correct ownership
        to avoid permission errors during collectstatic, and it must carry
        Vite's build manifest: django-vite reads it at runtime to resolve each
        page's island entry to its built filename.
        """
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "testproject_react"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        dockerfile = (output_path / "Dockerfile").read_text()

        # Should have --chown for frontend assets
        assert "--chown=django:django" in dockerfile
        # The whole build output (assets, .vite manifest, and every
        # frontend/public file) rides one copy owned by django.
        assert (
            "COPY --from=frontend-builder --chown=django:django "
            "/app/static/frontend /app/static/frontend" in dockerfile
        )
        assert "/app/static/frontend/.vite" in dockerfile

        # Should NOT copy index.html to templates (we generate Django template)
        assert "index.html /app/templates/index.html" not in dockerfile


class TestSelectedModulesFrontendLayer:
    """``selected_modules`` no longer filters the build-time frontend layer."""

    LAYER_FILES: tuple[str, ...] = (
        "src/index.css",
        "src/alpine.ts",
        "src/analytics.ts",
    )

    def test_default_selected_modules_emits_the_layer(self, tmp_path: Path) -> None:
        """The default generation carries the stylesheet, Alpine and analytics."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_default_layer"
        generator.generate("react_default_layer", output_path)

        for rel_path in self.LAYER_FILES:
            assert (output_path / "frontend" / rel_path).exists(), rel_path

    def test_empty_selected_modules_emits_the_layer(self, tmp_path: Path) -> None:
        """An empty selection still emits the build-time frontend layer."""
        generator = ProjectGenerator(theme="showcase_react", selected_modules=[])
        output_path = tmp_path / "react_empty_layer"
        generator.generate("react_empty_layer", output_path)

        for rel_path in self.LAYER_FILES:
            assert (output_path / "frontend" / rel_path).exists(), rel_path

        # No SPA page or seam file is ever emitted.
        for retired in (
            "src/App.tsx",
            "src/main.tsx",
            "src/renderQuickScaleRoot.tsx",
            "src/quickscaleSeam.d.ts",
            "src/pages/Dashboard.tsx",
            "src/test/App.test.tsx",
        ):
            assert not (output_path / "frontend" / retired).exists(), retired

    def test_partial_selected_modules_emits_the_layer(self, tmp_path: Path) -> None:
        """A partial selection still emits the same frontend layer."""
        generator = ProjectGenerator(
            theme="showcase_react", selected_modules=["blog", "crm"]
        )
        output_path = tmp_path / "react_blog_crm_layer"
        generator.generate("react_blog_crm_layer", output_path)

        for rel_path in self.LAYER_FILES:
            assert (output_path / "frontend" / rel_path).exists(), rel_path

    def test_layer_bytes_are_identical_across_selections(self, tmp_path: Path) -> None:
        """Selection does not change the stylesheet, Alpine or analytics bytes."""
        selections = [
            (None, "default"),
            ([], "empty"),
            (["blog", "crm"], "partial"),
        ]
        variants: dict[str, dict[str, bytes]] = {}

        for selected_modules, label in selections:
            gen = ProjectGenerator(
                theme="showcase_react", selected_modules=selected_modules
            )
            out = tmp_path / f"react_layer_bytes_{label}"
            gen.generate(f"react_layer_bytes_{label}", out)
            variants[label] = {
                rel_path: (out / "frontend" / rel_path).read_bytes()
                for rel_path in self.LAYER_FILES
            }

        baseline = variants["default"]
        for label, files in variants.items():
            for rel_path in self.LAYER_FILES:
                assert files[rel_path] == baseline[rel_path], (label, rel_path)


class TestSharedAdminTemplates:
    """The admin overrides have one source under ``common/``."""

    def test_emission_mapping_resolves_the_admin_overrides(self) -> None:
        """Theme precedence wins, otherwise the mapping falls back to common/."""
        _assert_admin_sources_resolve(_template_root())

    def test_react_missing_shared_template_not_in_mapping(self, tmp_path: Path) -> None:
        """A missing template file simply won't appear in the emission mapping.

        With the mapping-driven approach, templates are discovered via
        filesystem enumeration, not hardcoded lists, so a missing file is
        simply absent from the mapping and never rendered.
        """
        from quickscale_core.generator import get_generator_emission_mapping

        mapping = get_generator_emission_mapping(
            _template_root(), theme="showcase_react"
        )

        # A nonexistent template path is simply absent from the mapping
        assert "templates/admin/nonexistent_template.html" not in mapping

    def test_react_theme_renders_shared_admin_overrides(self, tmp_path: Path) -> None:
        """Admin index and app_index templates should render from common/."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_admin_shared"
        generator.generate("react_admin_shared", output_path)

        for source in REACT_THEME_SHARED_DJANGO_TEMPLATES:
            output_rel = Path(_admin_emit_path(source))
            assert (output_path / output_rel).exists(), (
                f"Expected shared Django template {source} to render to "
                f"{output_rel} for theme showcase_react."
            )

    def test_shared_admin_templates_live_in_common_templates_dir(self) -> None:
        """The admin overrides fall back to the shared ``common/`` tree."""
        _assert_admin_source_layout(_template_root())

    def test_source_assertions_accept_an_intentional_theme_override(
        self, tmp_path: Path
    ) -> None:
        """The same source assertions pass when a theme override exists."""
        template_root = tmp_path / "templates"
        common_admin = template_root / "common" / "templates" / "admin"
        theme_admin = (
            template_root / "themes" / "showcase_react" / "templates" / "admin"
        )
        common_admin.mkdir(parents=True)
        theme_admin.mkdir(parents=True)
        for name in ("index.html.j2", "app_index.html.j2"):
            (common_admin / name).write_text("common")
            (theme_admin / name).write_text("theme")

        _assert_admin_sources_resolve(template_root)
        _assert_admin_source_layout(template_root)

    def test_no_root_template_is_shadowed_by_a_common_copy(self) -> None:
        """No root template may duplicate a common template's emitted path."""
        assert _shadowed_root_templates(_template_root()) == []

    def test_shadowing_guard_rejects_root_copy_and_accepts_theme_override(
        self, tmp_path: Path
    ) -> None:
        """The structural guard rejects a shadowed root copy only."""
        common_admin = tmp_path / "common" / "templates" / "admin"
        root_admin = tmp_path / "templates" / "admin"
        common_admin.mkdir(parents=True)
        root_admin.mkdir(parents=True)
        for name in ("index.html.j2", "app_index.html.j2"):
            (common_admin / name).write_text("winner")
            (root_admin / name).write_text("shadowed")

        assert _shadowed_root_templates(tmp_path) == [
            "templates/admin/app_index.html.j2",
            "templates/admin/index.html.j2",
        ]

        # A theme-specific copy is an intentional override, not a shadow.
        theme_admin = tmp_path / "themes" / "showcase_react" / "templates" / "admin"
        theme_admin.mkdir(parents=True)
        for name in ("index.html.j2", "app_index.html.j2"):
            (theme_admin / name).write_text("override")
        assert _shadowed_root_templates(tmp_path) == [
            "templates/admin/app_index.html.j2",
            "templates/admin/index.html.j2",
        ]

        # Removing the shadows clears the violation; a root-only template is fine.
        (root_admin / "index.html.j2").unlink()
        (root_admin / "app_index.html.j2").unlink()
        (root_admin / "solo.html.j2").write_text("root only")
        assert _shadowed_root_templates(tmp_path) == []

    def test_admin_override_is_module_owned(self, tmp_path: Path) -> None:
        """Generated admin templates name no module; a module owns the block."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "react_admin_content"
        generator.generate("react_admin_content", output_path)

        admin_index = (output_path / "templates" / "admin" / "index.html").read_text()
        app_index = (output_path / "templates" / "admin" / "app_index.html").read_text()

        for template in (admin_index, app_index):
            assert "module_admin_shortcut" in template
            assert "quickscale_admin" in template
            assert "quickscale_backups" not in template
            assert "Open backup ops" not in template
            assert "Create backup now" not in template
        assert '{% module_admin_shortcut app.app_label "index" %}' in admin_index
        assert '{% module_admin_shortcut app_label "app_index" %}' in app_index
