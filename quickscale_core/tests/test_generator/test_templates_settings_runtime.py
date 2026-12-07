"""Runtime settings, cache and proxy tests for QuickScale generator templates."""

import ast
import logging
import sys
import types
import typing
import uuid
from collections.abc import Callable
import pytest
from django.core.exceptions import ImproperlyConfigured
from jinja2 import Environment

from ._template_test_support import (
    _execute_rendered_base_settings,
    _execute_rendered_settings,
    _render_template,
)


class TestRuntimeDatabaseUrlComments:
    """Verify QS_RUNTIME_DB_URL comments in base settings are accurate (CR-T14-003)."""

    def test_base_settings_comment_narrowed_to_migrations(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The DATABASE_URL comment should mention migrations, not overstate management commands."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        # The comment should say "used for migrations" without claiming
        # management-command coverage that isn't implemented.
        assert "DATABASE_URL: Superuser connection used for migrations" in output
        assert "management commands" not in output, (
            "base.py comment should not overstate management-command coverage"
        )


class TestRuntimeDatabaseUrlOperatorContract:
    """Verify operator-facing templates no longer document QS_RUNTIME_DB_URL as optional."""

    def test_env_example_runtime_url_uncommented(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """QS_RUNTIME_DB_URL must not be commented out in .env.example."""
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)

        # Must be present as an active variable, not commented out
        assert "QS_RUNTIME_DB_URL=" in output
        assert "# QS_RUNTIME_DB_URL=" not in output, (
            "QS_RUNTIME_DB_URL should not be commented out in .env.example"
        )
        # Must NOT document backward-compatible fallback (contradicts fail-closed)
        assert "falls back to DATABASE_URL" not in output, (
            ".env.example should not describe QS_RUNTIME_DB_URL fallback"
        )
        # Must mention it's required for production
        assert "required for production" in output.lower() or (
            "required" in output.lower() and "runtime serving" in output.lower()
        ), ".env.example should describe QS_RUNTIME_DB_URL as required"

    def test_env_example_mentions_fail_closed(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """.env.example should mention the fail-closed behavior for production."""
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)

        # The comment spans two lines; check for both fragments
        assert "the app raises" in output, (
            ".env.example should mention the fail-closed error"
        )
        assert "clear error if unset" in output, (
            ".env.example should mention the clear error when unset"
        )

    def test_operations_md_no_fallback_language(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """OPERATIONS.md must not describe QS_RUNTIME_DB_URL fallback as backward compatible."""
        template = jinja_env.get_template("OPERATIONS.md.j2")
        output = template.render(test_context)

        assert "QS_RUNTIME_DB_URL" in output
        # Must not describe fallback as backward compatible
        assert "falls back to DATABASE_URL" not in output, (
            "OPERATIONS.md should not describe QS_RUNTIME_DB_URL fallback"
        )
        assert "backward compatible" not in output.lower(), (
            "OPERATIONS.md should not describe fallback as backward compatible"
        )
        # Must describe the fail-closed behavior
        assert "fail-closed" in output.lower() or "raises a clear error" in output, (
            "OPERATIONS.md should describe fail-closed behavior"
        )

    def test_readme_env_vars_includes_runtime_url(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """README deployment Environment Variables section must include QS_RUNTIME_DB_URL."""
        template = jinja_env.get_template("README.md.j2")
        output = template.render(test_context)

        # The production environment variables section must mention QS_RUNTIME_DB_URL
        assert "QS_RUNTIME_DB_URL" in output, (
            "README should mention QS_RUNTIME_DB_URL in deployment section"
        )
        # Must describe as required for production
        assert "required for production" in output.lower() or (
            "runtime database role" in output.lower()
        ), "README should describe the production runtime role requirement"

    def test_readme_production_checklist_includes_runtime_url(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """README production checklist must include a QS_RUNTIME_DB_URL item."""
        template = jinja_env.get_template("README.md.j2")
        output = template.render(test_context)

        assert "QS_RUNTIME_DB_URL" in output
        # The production checklist section must have a dedicated QS_RUNTIME_DB_URL item
        assert "Set `QS_RUNTIME_DB_URL`" in output, (
            "README production checklist should list QS_RUNTIME_DB_URL"
        )
        assert "fails closed" in output.lower(), (
            "README production checklist should mention fail-closed behavior"
        )

    def test_env_example_local_dev_guidance(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """.env.example should qualify non-Docker local-dev runtime-role guidance.

        Regression: a plain local setup without the orgs module may
        remove QS_RUNTIME_DB_URL and use DATABASE_URL, but an orgs project keeps
        the restricted role for serving; the bypass is a non-serving
        development and test allowance only.
        """
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)

        # Must mention non-Docker local development
        assert "non-docker local development" in output.lower(), (
            ".env.example should mention non-Docker local development"
        )
        # Must tell plain single-tenant users when the line may be removed
        assert "remove this line from your .env" in output.lower(), (
            ".env.example should qualify when QS_RUNTIME_DB_URL may be removed"
        )
        # Must explain why (runtime role needs Docker Compose)
        assert "docker compose" in output.lower(), (
            ".env.example should explain that Docker Compose provisions the runtime role"
        )
        # Must require the restricted role for orgs serving
        assert "must serve through that role" in output.lower(), (
            ".env.example should require the restricted runtime role for orgs serving"
        )
        # Must reserve the allowance for non-serving use
        assert "non-serving development and test allowance" in output.lower(), (
            ".env.example should reserve the bypass for non-serving use"
        )
        assert "never for serving http" in output.lower(), (
            ".env.example should not recommend the bypass for serving HTTP"
        )
        assert "QS_ALLOW_BYPASSRLS=1" in output, (
            ".env.example should name the non-serving development allowance"
        )

    def test_readme_local_quick_start_runtime_url_guidance(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """README local quick-start should keep the runtime role for serving.

        The local Setup section must guide non-Docker users to provision the
        restricted runtime role, keep QS_RUNTIME_DB_URL for serving and clear
        it only for the schema child; a plain local setup without the orgs
        module may use the DATABASE_URL fallback.
        """
        template = jinja_env.get_template("README.md.j2")
        output = template.render(test_context)

        # Locate the local Setup section
        assert "### Setup (Local Development)" in output
        setup_section = output.split("### Setup (Local Development)", 1)[1]
        setup_section = setup_section[: setup_section.index("# 3. Run migrations")]

        # The generated .env carries the host identity; never overwrite it.
        assert "cp .env.example .env" not in setup_section, (
            "README must not tell users to clobber the generated .env"
        )
        assert "The generator already wrote .env" in setup_section

        # The local quick-start must mention QS_RUNTIME_DB_URL
        assert "QS_RUNTIME_DB_URL" in setup_section, (
            "README local quick-start should mention QS_RUNTIME_DB_URL"
        )
        # Must point at provisioning and retain the value for serving
        assert "restricted runtime role described in" in setup_section, (
            "README local quick-start should point at runtime-role provisioning"
        )
        assert "keep QS_RUNTIME_DB_URL in" in setup_section, (
            "README local quick-start should keep the runtime role for serving"
        )
        # Must require the role for orgs serving and allow the plain fallback
        assert "must serve through that role" in setup_section, (
            "README local quick-start should require the role for orgs serving"
        )
        assert "without the orgs module" in setup_section, (
            "README local quick-start should scope the fallback to non-orgs setups"
        )
        # Must explain why (Docker Compose vs plain local)
        assert "without Docker" in setup_section, (
            "README local quick-start should distinguish Docker vs non-Docker"
        )


class TestClientIpAndSharedCache:
    """Verify proxy settings and shared cache backend in generated settings."""

    # ── Trusted-proxy settings (base.py) ───────────────────────────────

    def test_use_x_forwarded_for_setting_present(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings must include USE_X_FORWARDED_FOR."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        assert "USE_X_FORWARDED_FOR" in output

    def test_use_x_forwarded_for_defaults_false(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """USE_X_FORWARDED_FOR must default to False (no-proxy-safe)."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        assert (
            'USE_X_FORWARDED_FOR = config("USE_X_FORWARDED_FOR", default=False, cast=bool)'
            in output
        )

    def test_trusted_proxy_count_setting_present(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings must include TRUSTED_PROXY_COUNT."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        assert "TRUSTED_PROXY_COUNT" in output

    def test_trusted_proxy_count_defaults_zero(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """TRUSTED_PROXY_COUNT must default to 0 (no-proxy-safe)."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        assert (
            'TRUSTED_PROXY_COUNT = config("TRUSTED_PROXY_COUNT", default=0, cast=int)'
            in output
        )

    def test_public_caching_setting_defaults_off(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings include the off-by-default public caching switch."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        assert "QS_PUBLIC_CACHING = False" in output
        assert "quickscale_ui.cache.public_cache" in output
        assert "PublicCacheMixin" in output

    def test_generated_settings_have_no_local_client_ip_helper(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Generated settings must leave client-IP resolution to its live consumer."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )

        assert "def get_client_ip" not in base_output
        assert "def get_client_ip" not in production_output
        assert "Rebind client-IP resolution" not in production_output

    def test_client_identity_middleware_is_first(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The request-boundary normalizer must precede every consumer."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        assert "class ClientIdentityMiddleware" not in output
        middleware_start = output.index("MIDDLEWARE = [")
        identity_index = output.index(
            '"quickscale_core.runtime.settings.ClientIdentityMiddleware"',
            middleware_start,
        )
        correlation_index = output.index(
            '"quickscale_core.runtime.settings.CorrelationIdMiddleware"',
            middleware_start,
        )
        module_middleware_index = output.index("MIDDLEWARE += MODULE_MIDDLEWARE")
        assert middleware_start < identity_index < correlation_index
        assert identity_index < module_middleware_index

    def test_num_proxies_in_rest_framework(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The composition call receives the proxy state ``NUM_PROXIES`` derives from."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        assert "use_x_forwarded_for=USE_X_FORWARDED_FOR" in output
        assert "trusted_proxy_count=TRUSTED_PROXY_COUNT" in output
        assert 'REST_FRAMEWORK["NUM_PROXIES"] =' not in output, (
            "NUM_PROXIES is derived by the runtime composition helper"
        )

    def test_client_ip_settings_before_rest_framework(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Client-IP settings must be defined before the REST_FRAMEWORK dict."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        proxy_setting_index = output.index("USE_X_FORWARDED_FOR")
        drf_index = output.index("REST_FRAMEWORK")
        assert proxy_setting_index < drf_index, (
            "USE_X_FORWARDED_FOR must be defined before REST_FRAMEWORK"
        )

    # ── Production proxy overrides ────────────────────────────────────

    def test_production_enables_proxy_settings(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Production settings must enable USE_X_FORWARDED_FOR and TRUSTED_PROXY_COUNT."""
        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert (
            'USE_X_FORWARDED_FOR = config("USE_X_FORWARDED_FOR", default=True, cast=bool)'
            in output
        )
        assert (
            'TRUSTED_PROXY_COUNT = config("TRUSTED_PROXY_COUNT", default=1, cast=int)'
            in output
        )

    def test_base_proxy_settings_import_with_defaults(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Base settings should import with safe proxy defaults and no local resolver."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=base_output,
            target_module_name="base",
            config_values={},
        )

        assert namespace["USE_X_FORWARDED_FOR"] is False
        assert namespace["TRUSTED_PROXY_COUNT"] == 0
        assert "get_client_ip" not in namespace
        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        assert rest_framework["NUM_PROXIES"] is None

    def test_production_proxy_settings_import_with_defaults(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Production settings should import with proxy defaults and recompute DRF."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values={
                "SECRET_KEY": "a-valid-production-secret-key",
                "DATABASE_URL": (
                    "postgresql://postgres:postgres@localhost:5432/testproject"
                ),
                "QS_RUNTIME_DB_URL": "",
            },
        )

        assert namespace["USE_X_FORWARDED_FOR"] is True
        assert namespace["TRUSTED_PROXY_COUNT"] == 1
        assert "get_client_ip" not in namespace
        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        assert rest_framework["NUM_PROXIES"] == 1

    def test_proxy_settings_honor_config_overrides(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Rendered settings should preserve explicit proxy overrides in DRF."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )

        base_namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=base_output,
            target_module_name="base",
            config_values={
                "USE_X_FORWARDED_FOR": True,
                "TRUSTED_PROXY_COUNT": 3,
            },
        )
        assert base_namespace["USE_X_FORWARDED_FOR"] is True
        assert base_namespace["TRUSTED_PROXY_COUNT"] == 3
        base_rest_framework = base_namespace["REST_FRAMEWORK"]
        assert isinstance(base_rest_framework, dict)
        assert base_rest_framework["NUM_PROXIES"] == 3
        assert "get_client_ip" not in base_namespace

        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")
        production_namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values={
                "SECRET_KEY": "a-valid-production-secret-key",
                "DATABASE_URL": (
                    "postgresql://postgres:postgres@localhost:5432/testproject"
                ),
                "QS_RUNTIME_DB_URL": "",
                "USE_X_FORWARDED_FOR": False,
                "TRUSTED_PROXY_COUNT": 0,
            },
        )
        assert production_namespace["USE_X_FORWARDED_FOR"] is False
        assert production_namespace["TRUSTED_PROXY_COUNT"] == 0
        production_rest_framework = production_namespace["REST_FRAMEWORK"]
        assert isinstance(production_rest_framework, dict)
        assert production_rest_framework["NUM_PROXIES"] is None
        assert "get_client_ip" not in production_namespace

    def test_production_proxy_ssl_header_follows_forwarding_trust(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """X-Forwarded-Proto is trusted only while XFF trust is enabled."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")

        def production_config_values(use_xff: bool) -> dict[str, object]:
            return {
                "SECRET_KEY": "a-valid-production-secret-key",
                "DATABASE_URL": (
                    "postgresql://postgres:postgres@localhost:5432/testproject"
                ),
                "QS_RUNTIME_DB_URL": "",
                "USE_X_FORWARDED_FOR": use_xff,
            }

        forwarded_namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values=production_config_values(True),
        )
        assert forwarded_namespace["USE_X_FORWARDED_FOR"] is True
        assert forwarded_namespace["SECURE_PROXY_SSL_HEADER"] == (
            "HTTP_X_FORWARDED_PROTO",
            "https",
        ), "The proxied deployment must keep trusting X-Forwarded-Proto"

        single_host_namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values=production_config_values(False),
        )
        assert single_host_namespace["USE_X_FORWARDED_FOR"] is False
        assert single_host_namespace["SECURE_PROXY_SSL_HEADER"] is None, (
            "A single-host deployment must not trust a client-supplied "
            "X-Forwarded-Proto"
        )

        flag_index = production_output.index(
            'USE_X_FORWARDED_FOR = config("USE_X_FORWARDED_FOR"'
        )
        header_index = production_output.index("SECURE_PROXY_SSL_HEADER")
        assert flag_index < header_index, (
            "SECURE_PROXY_SSL_HEADER must be assigned after USE_X_FORWARDED_FOR"
        )

    # ── Shared cache (production.py) ──────────────────────────────────

    def test_production_cache_is_not_locmem(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Production CACHES must not use LocMemCache."""
        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert "LocMemCache" not in output, (
            "Production must not rely on per-process LocMemCache"
        )

    def test_production_cache_uses_redis_or_database(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Production CACHES should use RedisCache or DatabaseCache."""
        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        # Active CACHES definition — not commented out
        assert "CACHES = {" in output
        assert "django.core.cache.backends.redis.RedisCache" in output
        assert "django.core.cache.backends.db.DatabaseCache" in output
        assert "REDIS_URL" in output

    def test_production_cache_conditionals_use_config(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Cache decision should use config() for REDIS_URL."""
        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert '_redis_url = config("REDIS_URL", default=None)' in output
        assert "if _redis_url:" in output

    def test_production_cache_has_createcachetable_comment(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Production cache should document the createcachetable command."""
        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert "createcachetable" in output, (
            "Production cache docs should mention createcachetable for DatabaseCache"
        )

    def test_production_cache_requires_the_redis_client(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The Redis branch must fail closed when its client is missing."""
        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )

        assert "require_redis_cache_client(_redis_url)" in output

    def test_production_settings_fail_closed_without_redis_client(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A REDIS_URL selection without the redis package fails at import."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")
        monkeypatch.setattr("importlib.util.find_spec", lambda name: None)

        with pytest.raises(
            ImproperlyConfigured, match="'redis' package is not installed"
        ):
            _execute_rendered_settings(
                monkeypatch=monkeypatch,
                package_name=test_context["package_name"],
                base_output=base_output,
                target_output=production_output,
                target_module_name="production",
                config_values={
                    "SECRET_KEY": "a-valid-production-secret-key",
                    "DATABASE_URL": (
                        "postgresql://postgres:postgres@localhost:5432/testproject"
                    ),
                    "QS_RUNTIME_DB_URL": "",
                    "REDIS_URL": "redis://localhost:6379/0",
                },
            )

    def test_production_settings_select_redis_when_client_is_present(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The same selection succeeds when the redis client is importable."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")
        monkeypatch.setattr("importlib.util.find_spec", lambda name: object())

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values={
                "SECRET_KEY": "a-valid-production-secret-key",
                "DATABASE_URL": (
                    "postgresql://postgres:postgres@localhost:5432/testproject"
                ),
                "QS_RUNTIME_DB_URL": "",
                "REDIS_URL": "redis://localhost:6379/0",
            },
        )

        caches = namespace["CACHES"]
        assert isinstance(caches, dict)
        assert caches["default"]["BACKEND"] == (
            "django.core.cache.backends.redis.RedisCache"
        )

    # ── Syntax validity ───────────────────────────────────────────────

    def test_client_ip_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings without a local client-IP helper must produce valid Python."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        ast.parse(output)

    def test_production_cache_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Production settings including CACHES must produce valid Python."""
        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        ast.parse(output)


class TestCorrelationIdFilterRuntime:
    """Verify CorrelationIdFilter actually sources correlation_id from middleware.

    CR-D9A-001 regression: the filter must read from the ``_correlation_id_var``
    context variable (set by ``CorrelationIdMiddleware``) rather than falling
    back to itself (which always produces an empty string).
    """

    def test_filter_sources_from_contextvar_default_empty(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When the context variable is unset, ``correlation_id`` should be empty."""
        import logging

        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        package_name = test_context["package_name"]
        settings_package_name = f"{package_name}.settings"
        modules_name = f"{settings_package_name}.modules"

        # Stub out module-level imports that are not needed for filter tests
        package_module = types.ModuleType(package_name)
        package_module.__dict__["__path__"] = []
        settings_package_module = types.ModuleType(settings_package_name)
        settings_package_module.__dict__["__path__"] = []
        modules_module = types.ModuleType(modules_name)
        setattr(modules_module, "MODULE_INSTALLED_APPS", [])
        setattr(modules_module, "MODULE_MIDDLEWARE", [])
        setattr(modules_module, "MODULE_SETTINGS", {})
        setattr(modules_module, "MODULE_SETTINGS_SCHEMA", {})
        setattr(modules_module, "MODULE_THROTTLE_SCOPES", {})

        def fake_config(
            _key: str,
            default: object = "",
            cast: Callable[[object], object] | None = None,
        ) -> object:
            if cast is None:
                return default
            return cast(default)

        decouple_module = types.ModuleType("decouple")
        setattr(decouple_module, "config", fake_config)

        monkeypatch.setitem(sys.modules, package_name, package_module)
        monkeypatch.setitem(sys.modules, settings_package_name, settings_package_module)
        monkeypatch.setitem(sys.modules, modules_name, modules_module)
        monkeypatch.setitem(sys.modules, "decouple", decouple_module)

        namespace: dict[str, object] = {
            "__file__": f"/tmp/{package_name}/settings/base.py",
            "__name__": f"{settings_package_name}.base",
            "__package__": settings_package_name,
        }
        exec(base_output, namespace)

        CorrelationIdFilter = typing.cast(
            type[logging.Filter], namespace["CorrelationIdFilter"]
        )
        filter_instance = CorrelationIdFilter()

        record = logging.LogRecord(
            "test", logging.INFO, __file__, 42, "test message", (), None
        )
        filter_instance.filter(record)
        assert record.correlation_id == "", (  # type: ignore[attr-defined]
            "correlation_id should default to empty string when context var is unset"
        )

    def test_filter_sources_middleware_correlation_id(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When the context variable is set (by middleware), filter should use it."""
        import contextvars
        import logging

        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        package_name = test_context["package_name"]
        settings_package_name = f"{package_name}.settings"
        modules_name = f"{settings_package_name}.modules"

        package_module = types.ModuleType(package_name)
        package_module.__dict__["__path__"] = []
        settings_package_module = types.ModuleType(settings_package_name)
        settings_package_module.__dict__["__path__"] = []
        modules_module = types.ModuleType(modules_name)
        setattr(modules_module, "MODULE_INSTALLED_APPS", [])
        setattr(modules_module, "MODULE_MIDDLEWARE", [])
        setattr(modules_module, "MODULE_SETTINGS", {})
        setattr(modules_module, "MODULE_SETTINGS_SCHEMA", {})
        setattr(modules_module, "MODULE_THROTTLE_SCOPES", {})

        def fake_config(
            _key: str,
            default: object = "",
            cast: Callable[[object], object] | None = None,
        ) -> object:
            if cast is None:
                return default
            return cast(default)

        decouple_module = types.ModuleType("decouple")
        setattr(decouple_module, "config", fake_config)

        monkeypatch.setitem(sys.modules, package_name, package_module)
        monkeypatch.setitem(sys.modules, settings_package_name, settings_package_module)
        monkeypatch.setitem(sys.modules, modules_name, modules_module)
        monkeypatch.setitem(sys.modules, "decouple", decouple_module)

        namespace: dict[str, object] = {
            "__file__": f"/tmp/{package_name}/settings/base.py",
            "__name__": f"{settings_package_name}.base",
            "__package__": settings_package_name,
        }
        exec(base_output, namespace)

        from quickscale_core.runtime.settings import correlation_id_var

        CorrelationIdFilter = typing.cast(
            type[logging.Filter], namespace["CorrelationIdFilter"]
        )
        _correlation_id_var = typing.cast(
            contextvars.ContextVar[str], correlation_id_var
        )
        filter_instance = CorrelationIdFilter()

        # Simulate middleware setting the context variable
        expected_id = "req-abc-123"
        token = _correlation_id_var.set(expected_id)

        record = logging.LogRecord(
            "test", logging.INFO, __file__, 42, "test message", (), None
        )
        filter_instance.filter(record)
        assert record.correlation_id == expected_id, (  # type: ignore[attr-defined]
            f"correlation_id should be {expected_id!r} when context var is set, "
            f"got {record.correlation_id!r}"  # type: ignore[attr-defined]
        )

        _correlation_id_var.reset(token)


class TestCorrelationIdClientInputBounds:
    """A client-supplied X-Request-ID is bounded before it is used."""

    def _middleware_factory(
        self,
    ) -> Callable[
        [Callable[[object], dict[str, str]]], Callable[[object], dict[str, str]]
    ]:
        from quickscale_core.runtime.settings import CorrelationIdMiddleware

        return typing.cast(
            Callable[
                [Callable[[object], dict[str, str]]],
                Callable[[object], dict[str, str]],
            ],
            CorrelationIdMiddleware,
        )

    def test_well_formed_client_request_id_is_propagated(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A bounded client trace id passes through unchanged."""
        middleware_factory = self._middleware_factory()

        seen: dict[str, object] = {}

        def get_response(request: object) -> dict[str, str]:
            seen["correlation_id"] = getattr(request, "correlation_id", None)
            return {}

        client_value = "trace-4f8a_2.C-9"
        request = types.SimpleNamespace(META={"HTTP_X_REQUEST_ID": client_value})
        response = middleware_factory(get_response)(request)

        assert seen["correlation_id"] == client_value
        assert request.correlation_id == client_value
        assert response["X-Request-ID"] == client_value

    @pytest.mark.parametrize(
        "client_value",
        ["a" * 10_240, "x" * 65, "bad:id", "has space", ""],
        ids=["oversized-10kb", "over-64", "invalid-char", "space", "empty"],
    )
    def test_unusable_client_request_id_is_replaced_with_fresh_uuid(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
        client_value: str,
    ) -> None:
        """Oversized or malformed client values never reach the logs."""
        namespace = _execute_rendered_base_settings(
            jinja_env=jinja_env,
            test_context=test_context,
            monkeypatch=monkeypatch,
        )
        middleware_factory = self._middleware_factory()

        def get_response(_request: object) -> dict[str, str]:
            return {}

        request = types.SimpleNamespace(META={"HTTP_X_REQUEST_ID": client_value})
        response = middleware_factory(get_response)(request)

        generated = request.correlation_id
        assert generated != client_value
        uuid.UUID(generated)  # Raises when the middleware echoed the client value.
        assert response["X-Request-ID"] == generated

        CorrelationIdFilter = typing.cast(
            type[logging.Filter], namespace["CorrelationIdFilter"]
        )
        record = logging.LogRecord(
            "test", logging.INFO, __file__, 42, "test message", (), None
        )
        CorrelationIdFilter().filter(record)
        assert record.correlation_id == generated, (  # type: ignore[attr-defined]
            "Every log record must carry the replacement UUID, not the client value"
        )


class TestLocalSettingsRuntimeDatabaseUrl:
    """Verify local settings prefers QS_RUNTIME_DB_URL when set (CR-T14-001).

    The Docker Compose environment provides QS_RUNTIME_DB_URL for the
    restricted runtime role.  When set, local.py must use that URL instead
    of DATABASE_URL — regardless of ``sys.argv`` (the change removed the argv
    sniffing branch).  When unset, it must fall back to DATABASE_URL for
    backward compatibility.
    """

    def test_rendered_local_py_has_no_argv_inspection(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
    ) -> None:
        """Local.py.j2 must not contain any argv/sys.argv inspection."""
        output = _render_template(
            jinja_env, "project_name/settings/local.py.j2", test_context
        )
        assert "import sys" not in output, "local.py should not import sys"
        assert "sys.argv" not in output, "local.py should not inspect sys.argv"
        assert "migrate not in sys.argv" not in output, (
            "local.py should not have argv-sniffing branch"
        )

    def test_rendered_local_py_uses_pure_env_selection(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
    ) -> None:
        """local.py selects through one runtime call, no argv."""
        output = _render_template(
            jinja_env, "project_name/settings/local.py.j2", test_context
        )
        # The one runtime selection owns the runtime/fallback choice.
        assert "resolve_runtime_database_url(" in output
        assert "allow_database_url_fallback=True" in output
        assert (
            "QS_FRONTEND_HOST_PORT = _quickscale_validate_frontend_host_port("
            "frontend_host_port(config))" in output
        )
        assert "if _runtime_db_url:" not in output
        assert "elif _database_url:" not in output
        assert "sys.argv" not in output

    def test_uses_runtime_database_url_when_set(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When QS_RUNTIME_DB_URL is set, local.py should use it."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        local_output = _render_template(
            jinja_env, "project_name/settings/local.py.j2", test_context
        )
        runtime_url = "postgresql://quickscale_runtime:password@db:5432/testproject"
        superuser_url = "postgresql://postgres:postgres@db:5432/testproject"

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=local_output,
            target_module_name="local",
            config_values={
                "SECRET_KEY": "django-insecure-dev-key",
                "QS_RUNTIME_DB_URL": runtime_url,
                "DATABASE_URL": superuser_url,
            },
        )

        databases = namespace["DATABASES"]
        assert isinstance(databases, dict)
        assert databases["default"]["URL"] == runtime_url

    def test_uses_runtime_database_url_even_when_migrate_in_argv(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """QS_RUNTIME_DB_URL must be used even when ``migrate`` is in argv.

        Before the change, local.py skipped QS_RUNTIME_DB_URL when
        ``"migrate" in sys.argv`` — users had to clear it manually for
        the wrapper ``QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" poetry
        run python manage.py migrate``.
        After the change, the selection is purely env-var based, so the launcher
        wrapper is the documented approach.  When QS_RUNTIME_DB_URL is
        set, local.py must use it unconditionally — ``migrate`` in argv
        must not bypass it.
        """
        import sys

        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        local_output = _render_template(
            jinja_env, "project_name/settings/local.py.j2", test_context
        )
        runtime_url = "postgresql://quickscale_runtime:password@db:5432/testproject"
        superuser_url = "postgresql://postgres:postgres@db:5432/testproject"

        monkeypatch.setattr(sys, "argv", ["manage.py", "migrate"])

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=local_output,
            target_module_name="local",
            config_values={
                "SECRET_KEY": "django-insecure-dev-key",
                "QS_RUNTIME_DB_URL": runtime_url,
                "DATABASE_URL": superuser_url,
            },
        )

        databases = namespace["DATABASES"]
        assert isinstance(databases, dict)
        assert databases["default"]["URL"] == runtime_url, (
            "local.py must use QS_RUNTIME_DB_URL even when 'migrate' is in argv"
        )

    def test_falls_back_to_database_url_when_runtime_unset(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When only DATABASE_URL is set, local.py should use it (backward compat)."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        local_output = _render_template(
            jinja_env, "project_name/settings/local.py.j2", test_context
        )
        database_url = "postgresql://postgres:postgres@localhost:5432/testproject"

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=local_output,
            target_module_name="local",
            config_values={
                "SECRET_KEY": "django-insecure-dev-key",
                "DATABASE_URL": database_url,
            },
        )

        databases = namespace["DATABASES"]
        assert isinstance(databases, dict)
        assert databases["default"]["URL"] == database_url

    def test_raises_value_error_when_neither_url_set(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When neither DATABASE_URL nor QS_RUNTIME_DB_URL is set, fail."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        local_output = _render_template(
            jinja_env, "project_name/settings/local.py.j2", test_context
        )

        with pytest.raises(ValueError, match="DATABASE_URL"):
            _execute_rendered_settings(
                monkeypatch=monkeypatch,
                package_name=test_context["package_name"],
                base_output=base_output,
                target_output=local_output,
                target_module_name="local",
                config_values={"SECRET_KEY": "django-insecure-dev-key"},
            )
