"""Test error page generation and custom error handlers.

This module ensures:
1. Error templates (404.html, 500.html) are generated
2. Error pages render on the QuickScale UI kit with no page stylesheet
3. Custom error handler views (views.py) are generated
4. Error handlers are configured in urls.py
5. Error pages avoid placeholder-module leakage while keeping current guidance
6. The 500 handler renders without a database-backed request context
"""

from pathlib import Path

import pytest
from django.conf import settings as django_settings
from django.template import Context, Engine, Library


class TestErrorPageGeneration:
    """Test that error page templates are generated correctly"""

    def test_404_template_generated(self, generated_project_path: Path) -> None:
        """Test that 404.html template is generated"""
        template_404 = generated_project_path / "templates" / "404.html"
        assert template_404.exists(), "404.html template should be generated"

    def test_500_template_generated(self, generated_project_path: Path) -> None:
        """Test that 500.html template is generated"""
        template_500 = generated_project_path / "templates" / "500.html"
        assert template_500.exists(), "500.html template should be generated"

    def test_404_template_content(self, generated_project_path: Path) -> None:
        """Test that 404.html contains expected content"""
        template_404 = generated_project_path / "templates" / "404.html"
        content = template_404.read_text()

        # Verify structure
        assert "404" in content, "Should display 404 error code"
        assert "Page Not Found" in content, "Should have user-friendly title"

        # Verify module hints are present
        assert "accounts/" in content, "Should detect auth module URLs"
        assert "billing/" in content, "Should surface billing helper guidance"
        assert "teams/" not in content, "Should not surface teams routes"

        # Verify installation instructions
        assert "quickscale.yml" in content, "Should reference the plan/apply config"
        assert "quickscale apply" in content, "Should provide apply guidance"
        assert "quickscale embed --module" not in content, (
            "Should not provide legacy embed commands"
        )

    def test_500_template_content(self, generated_project_path: Path) -> None:
        """Test that 500.html contains expected content"""
        template_500 = generated_project_path / "templates" / "500.html"
        content = template_500.read_text()

        # Verify structure
        assert "500" in content, "Should display 500 error code"
        assert "Server Error" in content, "Should have user-friendly title"
        assert "homepage" in content.lower(), "Should have link to homepage"


class TestErrorHandlerViews:
    """Test that custom error handler views are generated"""

    def test_views_file_generated(
        self, generated_project_path: Path, project_name: str
    ) -> None:
        """Test that views.py is generated"""
        views_file = generated_project_path / project_name / "views.py"
        assert views_file.exists(), "views.py should be generated"

    def test_views_contain_404_handler(
        self, generated_project_path: Path, project_name: str
    ) -> None:
        """Test that views.py contains custom 404 handler"""
        views_file = generated_project_path / project_name / "views.py"
        content = views_file.read_text()

        assert "def custom_404_view" in content, "Should have custom_404_view function"
        assert "request: HttpRequest" in content, "Should have proper type hints"
        assert "exception: Exception" in content, "Should accept exception parameter"
        assert "render(request, " in content and '"404.html"' in content, (
            "Should render 404.html"
        )
        assert "status=404" in content, "Should return 404 status code"
        assert "request_path" in content, "Should pass request path to template"

    def test_views_contain_500_handler(
        self, generated_project_path: Path, project_name: str
    ) -> None:
        """Test that views.py contains a database-free custom 500 handler"""
        views_file = generated_project_path / project_name / "views.py"
        content = views_file.read_text()

        assert "def custom_500_view" in content, "Should have custom_500_view function"
        assert '"500.html"' in content, "Should render 500.html"
        assert "HttpResponseServerError" in content, "Should return 500 status code"

        handler_body = content.split("def custom_500_view", 1)[1]
        assert "render(request, " not in handler_body, (
            "The 500 handler must not run the request context processors, which "
            "may touch the database or session that caused the error"
        )
        assert "render_to_string(" in handler_body, (
            "The 500 handler renders the template without the request context"
        )


class TestErrorHandlerConfiguration:
    """Test that error handlers are configured in urls.py"""

    def test_handler404_configured(
        self, generated_project_path: Path, project_name: str
    ) -> None:
        """Test that handler404 is configured in urls.py"""
        urls_file = generated_project_path / project_name / "urls.py"
        content = urls_file.read_text()

        assert "handler404" in content, "Should configure handler404"
        assert f'"{project_name}.views.custom_404_view"' in content, (
            "Should point to custom_404_view"
        )

    def test_handler500_configured(
        self, generated_project_path: Path, project_name: str
    ) -> None:
        """Test that handler500 is configured in urls.py"""
        urls_file = generated_project_path / project_name / "urls.py"
        content = urls_file.read_text()

        assert "handler500" in content, "Should configure handler500"
        assert f'"{project_name}.views.custom_500_view"' in content, (
            "Should point to custom_500_view"
        )

    # SA94: retired showcase_html removed the HTML-only debug 404 routes
    # (re_path for accounts/billing debug guidance).


class TestModuleInstallationHints:
    """Test that 404 page provides helpful module installation hints"""

    def test_auth_module_hint(self, generated_project_path: Path) -> None:
        """Test that 404 page detects auth module URLs and provides hints"""
        template_404 = generated_project_path / "templates" / "404.html"
        content = template_404.read_text()

        # Should detect /accounts/ URLs
        assert "accounts/" in content, "Should check for accounts/ in request path"
        assert "Looking for authentication" in content, (
            "Should provide auth-specific hint"
        )
        assert "quickscale.yml" in content, (
            "Should point auth guidance at the config file"
        )
        assert "quickscale apply" in content, (
            "Should keep auth guidance on the apply workflow"
        )

    def test_billing_module_hint(self, generated_project_path: Path) -> None:
        """Test that 404 page detects billing module URLs and provides hints."""
        template_404 = generated_project_path / "templates" / "404.html"
        content = template_404.read_text()

        assert "billing/" in content, "Should check for billing/ in request path"
        assert "Looking for billing" in content
        assert "auth" in content
        assert "/billing/pricing/" in content
        assert "/billing/dashboard/" in content
        assert "quickscale apply" in content

    def test_teams_hint_removed(self, generated_project_path: Path) -> None:
        """Test that teams guidance does not leak into 404 output."""
        template_404 = generated_project_path / "templates" / "404.html"
        content = template_404.read_text()

        assert "teams/" not in content, "Should not check for teams/ routes"
        assert "Teams Module" not in content, "Should not mention teams guidance"
        assert "quickscale embed --module" not in content, (
            "Should remove legacy embed guidance entirely"
        )

    def test_generic_404_guidance(self, generated_project_path: Path) -> None:
        """Test that 404 page provides generic guidance for other URLs"""
        template_404 = generated_project_path / "templates" / "404.html"
        content = template_404.read_text()

        # Should provide generic help for non-module URLs
        assert "Check the URL for typos" in content, "Should suggest checking for typos"
        assert "homepage" in content.lower(), "Should suggest returning to homepage"
        assert "quickscale.yml" in content, "Should reference the config workflow"
        assert "quickscale apply" in content, "Should reference apply"
        assert "urls.py" in content, "Should mention URL configuration"


class TestErrorPageKitMarkup:
    """Test that error pages render through the kit with no page stylesheet"""

    @pytest.mark.parametrize("template_name", ["404.html", "500.html"])
    def test_error_page_uses_kit_partials(
        self, generated_project_path: Path, template_name: str
    ) -> None:
        """Both error pages extend the shell and render kit components."""
        content = (generated_project_path / "templates" / template_name).read_text()

        assert '{% extends "base.html" %}' in content
        assert "{% load i18n qs_ui %}" in content, (
            "Error page copy is translatable and rendered through the kit"
        )
        assert "{% qs_card %}" in content, "Should render the message in a kit card"
        assert "{% endqs_card %}" in content
        assert "{% qs_button" in content, "Should render navigation as a kit button"
        assert "{% block content %}" in content

    @pytest.mark.parametrize("template_name", ["404.html", "500.html"])
    def test_error_page_has_no_page_css(
        self, generated_project_path: Path, template_name: str
    ) -> None:
        """The error pages ship no inline styles or inline script URLs."""
        content = (generated_project_path / "templates" / template_name).read_text()

        assert "<style>" not in content, "Should not carry an inline stylesheet"
        assert "style=" not in content, "Should not carry inline style attributes"
        assert "javascript:" not in content, (
            "Should not link javascript: URLs, which a strict CSP blocks"
        )

    def test_404_hints_render_as_alerts(self, generated_project_path: Path) -> None:
        """The module hints use the kit alert partials."""
        content = (generated_project_path / "templates" / "404.html").read_text()

        assert '{% qs_alert variant="warning" %}' in content
        assert "{% qs_alert_title %}" in content
        assert "{% qs_alert_description %}" in content

    def test_500_renders_as_an_error_alert(self, generated_project_path: Path) -> None:
        """The 500 page leads with the kit's error alert."""
        content = (generated_project_path / "templates" / "500.html").read_text()

        assert '{% qs_alert variant="error" %}' in content
        assert "{% qs_alert_title %}" in content
        assert "{% qs_alert_description %}" in content


class TestErrorPageRendering:
    """Render the generated pages through the kit to prove the markup resolves"""

    @pytest.fixture(autouse=True)
    def _configure_django(self) -> None:
        if not django_settings.configured:
            django_settings.configure(
                DEBUG=False,
                SECRET_KEY="quickscale-test-key",
                REST_FRAMEWORK={},
                USE_I18N=False,
                USE_TZ=False,
            )

    @pytest.fixture
    def render_page(self, generated_project_path: Path, monkeypatch):
        """Render one generated page with the kit's partials."""

        def render(template_name: str, context: dict[str, object] | None = None) -> str:
            import sys
            import types

            import quickscale_ui
            from quickscale_ui.templatetags import _core

            static_tags = Library()

            @static_tags.simple_tag
            def static(path: str) -> str:
                return f"/static/{path}"

            static_module = types.ModuleType("_quickscale_error_static_tags")
            static_module.register = static_tags
            monkeypatch.setitem(sys.modules, static_module.__name__, static_module)

            kit_templates = Path(quickscale_ui.__file__).resolve().parent / "templates"
            engine = Engine(
                dirs=[
                    str(generated_project_path / "templates"),
                    str(kit_templates),
                ],
                libraries={
                    "i18n": "django.templatetags.i18n",
                    "qs_ui": "quickscale_ui.templatetags.qs_ui",
                    "static": static_module.__name__,
                },
            )

            def render_to_string(template_name, context=None, request=None, using=None):
                return engine.get_template(template_name).render(Context(context or {}))

            monkeypatch.setattr(_core, "render_to_string", render_to_string)
            return engine.get_template(template_name).render(Context(context or {}))

        return render

    def test_404_renders_on_the_kit(self, render_page) -> None:
        """The generic 404 renders its card, guidance and homepage button."""
        rendered = render_page("404.html", {"request_path": "/missing/"})

        assert "qs-card" in rendered
        assert "qs-btn" in rendered
        assert "Page Not Found" in rendered
        assert "Check the URL for typos" in rendered

    def test_404_module_hint_renders_on_the_kit(self, render_page) -> None:
        """The auth hint renders through the kit's warning alert."""
        rendered = render_page("404.html", {"request_path": "/accounts/login/"})

        assert "Looking for authentication?" in rendered
        assert "qs-alert-warning" in rendered

    def test_500_renders_on_the_kit(self, render_page) -> None:
        """The 500 page renders its error alert and recovery card."""
        rendered = render_page("500.html")

        assert "qs-card" in rendered
        assert "qs-alert-error" in rendered
        assert "Server Error" in rendered
        assert "Try refreshing the page" in rendered
