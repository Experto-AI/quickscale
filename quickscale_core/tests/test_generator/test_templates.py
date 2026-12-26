"""Tests for QuickScale project template rendering and validation."""

import ast
import pytest
from jinja2 import Environment, StrictUndefined, UndefinedError

from ._template_test_support import _render_template


def test_generated_views_render_the_theme_pages(
    jinja_env: Environment, test_context: dict[str, str]
) -> None:
    """The generated views render the Django theme pages, not an SPA shell."""
    views = _render_template(
        jinja_env,
        "project_name/views.py.j2",
        test_context,
    )

    assert 'template_name="dashboard.html"' in views
    assert 'template_name="profile.html"' in views
    assert 'template_name="settings.html"' in views
    assert "from quickscale_core.runtime import absolute_public_url, build_seo" in views
    assert 'canonical=absolute_public_url("/", self.request)' in views
    assert "react_shell_view" not in views
    assert "get_token" not in views


def test_django_duplicate_csrf_cookie_uses_last_value() -> None:
    """Pin the server parser semantics mirrored by the generated TypeScript helper."""
    from django.http import parse_cookie

    first_token = "a" * 32
    second_token = "b" * 32
    cookies = parse_cookie(f"csrftoken={first_token}; csrftoken={second_token}")

    assert cookies["csrftoken"] == second_token


def test_django_malformed_csrf_cookie_preserves_percent_literal() -> None:
    """Pin Django's preservation of malformed percent-encoded cookie values."""
    from django.http import parse_cookie

    malformed_token = "%E0%A4%A"
    cookies = parse_cookie(f"csrftoken={malformed_token}")

    assert cookies["csrftoken"] == malformed_token


def test_django_duplicate_csrf_cookie_uses_last_malformed_value() -> None:
    """Pin final duplicate selection before the client attempts decoding."""
    from django.http import parse_cookie

    valid_token = "b" * 32
    malformed_token = "%E0%A4%A"
    cookies = parse_cookie(f"csrftoken={valid_token}; csrftoken={malformed_token}")

    assert cookies["csrftoken"] == malformed_token


class TestTemplateLoading:
    """Verify all project templates can be loaded by Jinja2."""

    def test_manage_py_loads(self, jinja_env: Environment) -> None:
        """Test manage.py template loads without errors."""
        template = jinja_env.get_template("manage.py.j2")
        assert template is not None

    def test_readme_loads(self, jinja_env: Environment) -> None:
        """Test generated README template loads without errors."""
        template = jinja_env.get_template("README.md.j2")
        assert template is not None

    def test_project_init_loads(self, jinja_env: Environment) -> None:
        """Test project __init__.py template loads without errors."""
        template = jinja_env.get_template("project_name/__init__.py.j2")
        assert template is not None

    def test_settings_init_loads(self, jinja_env: Environment) -> None:
        """Test settings __init__.py template loads without errors."""
        template = jinja_env.get_template("project_name/settings/__init__.py.j2")
        assert template is not None

    def test_settings_base_loads(self, jinja_env: Environment) -> None:
        """Test base settings template loads without errors."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        assert template is not None

    def test_settings_local_loads(self, jinja_env: Environment) -> None:
        """Test local settings template loads without errors."""
        template = jinja_env.get_template("project_name/settings/local.py.j2")
        assert template is not None

    def test_settings_production_loads(self, jinja_env: Environment) -> None:
        """Test production settings template loads without errors."""
        template = jinja_env.get_template("project_name/settings/production.py.j2")
        assert template is not None

    def test_urls_loads(self, jinja_env: Environment) -> None:
        """Test URL configuration template loads without errors."""
        template = jinja_env.get_template("project_name/urls.py.j2")
        assert template is not None

    def test_wsgi_loads(self, jinja_env: Environment) -> None:
        """Test WSGI configuration template loads without errors."""
        template = jinja_env.get_template("project_name/wsgi.py.j2")
        assert template is not None

    def test_asgi_loads(self, jinja_env: Environment) -> None:
        """Test ASGI configuration template loads without errors."""
        template = jinja_env.get_template("project_name/asgi.py.j2")
        assert template is not None


class TestTemplateRendering:
    """Verify templates render correctly with sample context data."""

    def test_manage_py_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test manage.py renders with project name and shebang."""
        template = jinja_env.get_template("manage.py.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "testproject" in output
        assert "#!/usr/bin/env python" in output

    def test_settings_base_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test base settings renders with project name."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert output is not None
        assert "testproject" in output

    def test_settings_base_installs_the_ui_kit(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Generated settings must install the kit app for the ``qs_ui`` tags."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        installed_apps = output.split("INSTALLED_APPS = [", 1)[1].split("]", 1)[0]
        assert "*KIT_APPS" in installed_apps
        assert (
            "from quickscale_ui.settings import "
            "KIT_APPS, KIT_MIDDLEWARE, kit_csp_script_sources"
        ) in output

    def test_settings_base_declares_the_canonical_site_origin(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Generated settings read the origin live and order the middleware."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        assert "    site_base_url,\n" in output
        assert "QS_SITE_BASE_URL = site_base_url(config)" in output
        middleware = output.split("MIDDLEWARE = [", 1)[1].split("]", 1)[0]
        security = middleware.index("django.middleware.security.SecurityMiddleware")
        canonical = middleware.index(
            "quickscale_core.runtime.settings.CanonicalHostMiddleware"
        )
        csp = middleware.index("django.middleware.csp.ContentSecurityPolicyMiddleware")
        whitenoise = middleware.index("whitenoise.middleware.WhiteNoiseMiddleware")
        assert security < canonical < csp < whitenoise

    def test_env_example_documents_the_canonical_site_origin(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The example environment carries the blank-by-default origin."""
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)

        assert "QS_SITE_BASE_URL=\n" in output

    def test_settings_local_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test local settings renders with project name."""
        template = jinja_env.get_template("project_name/settings/local.py.j2")
        output = template.render(test_context)
        assert output is not None
        assert "testproject" in output

    def test_settings_production_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test production settings renders with project name."""
        template = jinja_env.get_template("project_name/settings/production.py.j2")
        output = template.render(test_context)
        assert output is not None
        assert "testproject" in output

    def test_urls_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test URL configuration renders with project name."""
        template = jinja_env.get_template("project_name/urls.py.j2")
        output = template.render(test_context)
        assert output is not None
        assert "testproject" in output

    def test_urls_optional_debug_toolbar_import(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Optional debug toolbar import should not require package install."""
        template = jinja_env.get_template("project_name/urls.py.j2")
        output = template.render(test_context)
        assert 'importlib.import_module("debug_toolbar")' in output
        assert "except ImportError" in output

    def test_react_urls_have_no_spa_catch_all(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The generated URLconf lets Django 404 an undeclared URL."""
        template = jinja_env.get_template("project_name/urls.py.j2")
        output = template.render({**test_context, "theme": "showcase_react"})

        assert 'path("", include("testproject.urls_modules")),' in output
        assert 're_path(r".*", react_shell_view)' not in output
        assert "react_shell_view" not in output
        # The public-entry comment is top-level (not under the DEBUG block).
        public_entry_comment = next(
            line
            for line in output.splitlines()
            if "Unmatched URLs return Django's real 404" in line
        )
        assert public_entry_comment.startswith("#")

    def test_wsgi_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test WSGI configuration renders with project name."""
        template = jinja_env.get_template("project_name/wsgi.py.j2")
        output = template.render(test_context)
        assert output is not None
        assert "testproject" in output

    def test_asgi_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test ASGI configuration renders with project name."""
        template = jinja_env.get_template("project_name/asgi.py.j2")
        output = template.render(test_context)
        assert output is not None
        assert "testproject" in output


class TestPythonSyntaxValidity:
    """Verify rendered Python templates produce syntactically valid code."""

    def test_manage_py_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test rendered manage.py produces valid Python syntax."""
        template = jinja_env.get_template("manage.py.j2")
        output = template.render(test_context)
        ast.parse(output)

    def test_settings_base_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test rendered base settings produces valid Python syntax."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        ast.parse(output)

    def test_settings_local_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test rendered local settings produces valid Python syntax."""
        template = jinja_env.get_template("project_name/settings/local.py.j2")
        output = template.render(test_context)
        ast.parse(output)

    def test_settings_production_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test rendered production settings produces valid Python syntax."""
        template = jinja_env.get_template("project_name/settings/production.py.j2")
        output = template.render(test_context)
        ast.parse(output)

    def test_urls_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test rendered URL configuration produces valid Python syntax."""
        template = jinja_env.get_template("project_name/urls.py.j2")
        output = template.render(test_context)
        ast.parse(output)

    def test_wsgi_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test rendered WSGI configuration produces valid Python syntax."""
        template = jinja_env.get_template("project_name/wsgi.py.j2")
        output = template.render(test_context)
        ast.parse(output)

    def test_asgi_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test rendered ASGI configuration produces valid Python syntax."""
        template = jinja_env.get_template("project_name/asgi.py.j2")
        output = template.render(test_context)
        ast.parse(output)


class TestRequiredVariables:
    """Verify templates correctly use required context variables."""

    def test_project_name_in_manage_py(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test project_name variable is correctly rendered in manage.py settings path."""
        template = jinja_env.get_template("manage.py.j2")
        output = template.render(test_context)
        assert "testproject.settings" in output

    def test_project_name_in_settings(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test project_name variable is correctly rendered in base settings."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "testproject" in output

    def test_project_name_in_wsgi(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test project_name variable is correctly rendered in WSGI settings path."""
        template = jinja_env.get_template("project_name/wsgi.py.j2")
        output = template.render(test_context)
        assert "testproject.settings" in output

    def test_project_name_in_asgi(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test project_name variable is correctly rendered in ASGI settings path."""
        template = jinja_env.get_template("project_name/asgi.py.j2")
        output = template.render(test_context)
        assert "testproject.settings" in output


# TestHTMLTemplateStructure and TestCSSTemplateStructure removed.
# These classes tested templates from the retired showcase_html theme
# (base.html.j2, index.html.j2, style.css.j2).


class TestMissingVariableErrors:
    """Verify the generator fails closed on undefined context keys."""

    def test_generator_environment_uses_strict_undefined(self) -> None:
        """The generator's Jinja environment rejects undefined keys."""
        from quickscale_core.generator import ProjectGenerator

        generator = ProjectGenerator(theme="showcase_react")
        assert generator.env.undefined is StrictUndefined

    def test_missing_context_key_raises_undefined_error(self) -> None:
        """Rendering a shipped template without a required key fails loudly."""
        from quickscale_core.generator import ProjectGenerator

        generator = ProjectGenerator(theme="showcase_react")
        template = generator.env.get_template("README.md.j2")
        with pytest.raises(UndefinedError, match="project_name"):
            template.render({})
