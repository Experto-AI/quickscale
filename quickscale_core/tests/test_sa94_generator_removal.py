"""SA94 Phase 3/4: showcase_html theme removal verification.

This test file validates:
- React generation with no modules emits correct frontend output and no HTML-only artifacts.
- React generation with social module preserves TemplateView routes for /social and /social/embeds.
- The generator no longer accepts ``showcase_html`` as a valid theme.
- ``_THEME_DEST_MAP`` no longer contains a ``showcase_html`` entry.
- Generated views.py contains no HTML-only ``social_link_tree_view`` / ``social_embeds_view``.
- The runtime URLconf uses ``TemplateView`` (not function views) for social routes, and the
  generated urls.py includes that managed URLconf.
- Retired-theme sentinel fails before tempfile creation, file writes/copies,
  cleanup deletion, or Poetry subprocess execution (SA94 Phase 4).
"""

from pathlib import Path
from unittest.mock import patch

import pytest

from quickscale_core.generator.emission_mapping import _THEME_DEST_MAP
from quickscale_core.generator.generator import ProjectGenerator

_RUNTIME_URLCONF = (
    Path(__file__).resolve().parents[2]
    / "quickscale_core"
    / "src"
    / "quickscale_core"
    / "runtime"
    / "urls.py"
)


class TestShowcaseHtmlRemoval:
    """Verify the generator has fully removed the showcase_html theme."""

    def test_showcase_html_not_in_theme_dest_map(self) -> None:
        """``_THEME_DEST_MAP`` must not contain a ``showcase_html`` entry."""
        assert "showcase_html" not in _THEME_DEST_MAP

    def test_showcase_html_rejected_by_generator(self) -> None:
        """``ProjectGenerator`` must reject ``showcase_html`` as a retired theme."""
        with pytest.raises(ValueError, match="showcase_html"):
            ProjectGenerator(theme="showcase_html")

    def test_showcase_html_theme_dir_does_not_exist(self) -> None:
        """The ``showcase_html`` theme directory must be deleted."""
        generator = ProjectGenerator(theme="showcase_react")
        theme_dir = generator.template_dir / "themes" / "showcase_html"
        assert not theme_dir.exists()

    # ------------------------------------------------------------------
    # SA94 Phase 4: Retired-theme sentinel — failure BEFORE side effects
    # ------------------------------------------------------------------

    def test_rejected_theme_fails_before_tempfile_creation(self) -> None:
        """A retired theme must not reach tempfile.mkdtemp in generate()."""
        # showcase_html is rejected at __init__, so generate() is
        # never reached. If someone bypasses __init__ validation,
        # the sentinel in generate() catches it before mkdtemp.
        with pytest.raises(ValueError, match="showcase_html"):
            ProjectGenerator(theme="showcase_html")

    def test_generate_sentinel_rejects_retired_theme(self, tmp_path: Path) -> None:
        """``generate()`` must reject retired themes before tempfile creation."""
        generator = ProjectGenerator(theme="showcase_react")
        with patch(
            "quickscale_core.generator.generator.tempfile.mkdtemp",
        ) as mock_mkdtemp:
            with patch.object(generator, "theme", "showcase_html"):
                with pytest.raises(ValueError, match="Invalid theme"):
                    generator.generate("testproj", tmp_path / "testproj")
            mock_mkdtemp.assert_not_called()

    def test_generate_sentinel_rejects_before_shutil_copy(self, tmp_path: Path) -> None:
        """``generate()`` must reject before any shutil operations."""
        generator = ProjectGenerator(theme="showcase_react")
        with patch(
            "quickscale_core.generator.generator.shutil.move",
        ) as mock_move:
            with patch(
                "quickscale_core.generator.generator.shutil.copy2",
            ) as mock_copy2:
                with patch.object(generator, "theme", "showcase_html"):
                    with pytest.raises(ValueError, match="Invalid theme"):
                        generator.generate("testproj", tmp_path / "testproj")
                mock_move.assert_not_called()
                mock_copy2.assert_not_called()

    def test_generate_sentinel_rejects_before_poetry_subprocess(
        self, tmp_path: Path
    ) -> None:
        """``generate()`` must reject before any subprocess invocation."""
        generator = ProjectGenerator(theme="showcase_react")
        with patch(
            "quickscale_core.generator.generator.subprocess.run",
        ) as mock_run:
            with patch.object(generator, "theme", "showcase_html"):
                with pytest.raises(ValueError, match="Invalid theme"):
                    generator.generate("testproj", tmp_path / "testproj")
            mock_run.assert_not_called()


class TestReactNoModulesGeneration:
    """React theme generation with no modules selected.

    Verifies the generated project has the expected React frontend and
    no HTML-only scaffolding.
    """

    PROJECT_NAME = "react_no_modules"

    @pytest.fixture(autouse=True)
    def _generate(self, tmp_path: Path) -> None:
        generator = ProjectGenerator(theme="showcase_react", selected_modules=[])
        self._output_path = tmp_path / self.PROJECT_NAME
        generator.generate(self.PROJECT_NAME, self._output_path)

    @property
    def output_path(self) -> Path:
        return self._output_path

    # --- Frontend output exists ---
    def test_frontend_structure_exists(self) -> None:
        """The build-time frontend assets and the Django theme pages exist."""
        assert (self.output_path / "frontend" / "package.json").exists()
        assert (self.output_path / "frontend" / "vite.config.ts").exists()
        assert (self.output_path / "frontend" / "src" / "index.css").exists()
        assert (self.output_path / "frontend" / "src" / "alpine.ts").exists()
        assert (self.output_path / "frontend" / "src" / "analytics.ts").exists()
        assert not (self.output_path / "frontend" / "src" / "main.tsx").exists()
        assert not (self.output_path / "frontend" / "src" / "App.tsx").exists()

    def test_django_templates_exist(self) -> None:
        """Core Django templates should be present."""
        assert (self.output_path / "templates" / "dashboard.html").exists()
        assert (self.output_path / "templates" / "profile.html").exists()
        assert (self.output_path / "templates" / "settings.html").exists()
        assert (self.output_path / "templates" / "base.html").exists()
        assert (self.output_path / "templates" / "404.html").exists()
        assert (self.output_path / "templates" / "500.html").exists()
        assert not (self.output_path / "templates" / "index.html").exists()

    # --- HTML-root assets/components do NOT exist ---
    def test_no_components_directory_in_templates(self) -> None:
        """No ``templates/components/`` should be generated (HTML-only)."""
        assert not (self.output_path / "templates" / "components").exists()

    def test_no_root_static_assets(self) -> None:
        """No root ``static/`` directory should be generated (HTML-only)."""
        assert not (self.output_path / "static" / "css" / "style.css").exists()
        assert not (self.output_path / "static" / "images" / "favicon.svg").exists()

    # --- HTML-only views/bindings are absent ---
    def test_views_no_html_social_functions(self) -> None:
        """Generated views.py must not contain HTML-only social view functions."""
        views_py = (self.output_path / self.PROJECT_NAME / "views.py").read_text()
        assert "social_link_tree_view" not in views_py
        assert "social_embeds_view" not in views_py

    def test_urls_uses_template_view_for_social(self) -> None:
        """The runtime URLconf uses ``TemplateView`` for social routes, not function views."""
        urls_py = (self.output_path / self.PROJECT_NAME / "urls.py").read_text()
        runtime_urls = _RUNTIME_URLCONF.read_text()
        # Must use TemplateView for social routes
        assert (
            'TemplateView.as_view(template_name="social/link_tree.html")'
            in runtime_urls
        )
        assert (
            'TemplateView.as_view(template_name="social/embeds.html")' in runtime_urls
        )
        # The user-owned urls.py includes the managed URLconf and defines no
        # function view for the public pages.
        assert 'path("", include(' in urls_py
        assert "social_link_tree_view" not in urls_py
        assert "social_embeds_view" not in urls_py

    def test_urls_has_server_page_routes_without_spa_catch_all(self) -> None:
        """Generated urls.py declares the theme pages and no SPA catch-all."""
        urls_py = (self.output_path / self.PROJECT_NAME / "urls.py").read_text()
        views_py = (self.output_path / self.PROJECT_NAME / "views.py").read_text()
        assert 'template_name="dashboard.html"' in views_py
        assert "react_shell_view" not in views_py
        assert f'path("", include("{self.PROJECT_NAME}.urls_modules")),' in urls_py
        assert "react_shell_urlpatterns" not in urls_py
        # The declared shell routes live in urls_modules; an undeclared URL
        # returns Django's real 404 instead of the SPA document.
        assert 're_path(r".*", react_shell_view)' not in urls_py
        assert "react_shell_view" not in urls_py
        assert "Unmatched URLs return Django's real 404" in urls_py

    def test_full_project_structure(self) -> None:
        """Basic generated project structure should be intact."""
        assert (self.output_path / "manage.py").exists()
        assert (self.output_path / "Makefile").exists()
        assert (self.output_path / "pyproject.toml").exists()
        assert (self.output_path / "README.md").exists()


class TestReactSocialGeneration:
    """React theme generation with social module selected.

    Verifies that the social routes are correctly generated as TemplateView routes.
    """

    PROJECT_NAME = "react_with_social"

    @pytest.fixture(autouse=True)
    def _generate(self, tmp_path: Path) -> None:
        generator = ProjectGenerator(
            theme="showcase_react", selected_modules=["social"]
        )
        self._output_path = tmp_path / self.PROJECT_NAME
        generator.generate(self.PROJECT_NAME, self._output_path)

    @property
    def output_path(self) -> Path:
        return self._output_path

    def test_social_routes_preserved(self) -> None:
        """Social routes must be present and use TemplateView."""
        urls_py = (self.output_path / self.PROJECT_NAME / "urls.py").read_text()
        runtime_urls = _RUNTIME_URLCONF.read_text()
        assert 'r"^social/?$"' in runtime_urls
        assert 'r"^social/embeds/?$"' in runtime_urls
        assert (
            'TemplateView.as_view(template_name="social/link_tree.html")'
            in runtime_urls
        )
        assert (
            'TemplateView.as_view(template_name="social/embeds.html")' in runtime_urls
        )
        # No function view imports for social
        assert "social_link_tree_view" not in urls_py
        assert "social_embeds_view" not in urls_py

    def test_social_templates_exist(self) -> None:
        """Social Django template wrappers must exist."""
        assert (self.output_path / "templates" / "social" / "link_tree.html").exists()
        assert (self.output_path / "templates" / "social" / "embeds.html").exists()

    def test_social_react_pages_are_retired(self) -> None:
        """The social surfaces are server-rendered; no React pages ship."""
        frontend = self.output_path / "frontend"
        assert not (
            frontend / "src" / "pages" / "SocialLinkTreePublicPage.tsx"
        ).exists()
        assert not (frontend / "src" / "pages" / "SocialEmbedsPublicPage.tsx").exists()

    def test_views_no_html_social_functions(self) -> None:
        """Generated views.py must not contain HTML-only social view functions."""
        views_py = (self.output_path / self.PROJECT_NAME / "views.py").read_text()
        assert "social_link_tree_view" not in views_py
        assert "social_embeds_view" not in views_py

    def test_no_html_components(self) -> None:
        """No HTML-only components directory should be generated."""
        assert not (self.output_path / "templates" / "components").exists()
