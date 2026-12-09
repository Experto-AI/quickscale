"""Production-settings and security tests for QuickScale generator templates."""

import ast
import sys
import types
from collections.abc import Callable
import pytest
from jinja2 import Environment
from quickscale_core.contracts import logging_handler_filter_problems

from ._template_test_support import (
    _execute_rendered_settings,
    _extract_env_value,
    _render_template,
)


class TestProductionReadyFeatures:
    """Verify production-ready security and configuration features are present."""

    def test_security_middleware_in_base(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test security middleware is configured in base settings."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "SecurityMiddleware" in output
        assert "WhiteNoiseMiddleware" in output

    def test_logging_configured(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test logging with rotating file handler is configured in base settings."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "LOGGING" in output
        assert "RotatingFileHandler" in output

    def test_json_logging_formatter(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test JSON formatter is configured in base settings."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "JsonFormatter" in output
        assert '"()": JsonFormatter' in output
        assert '"formatter": "json"' in output

    def test_correlation_id_filter(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test correlation_id filter is configured in base settings."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "CorrelationIdFilter" in output
        assert '"()": CorrelationIdFilter' in output
        assert '"filters": ["correlation_id", "redaction"]' in output

    def test_log_redaction_filter_is_wired(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Every generated environment applies the filter to every handler."""
        for template_name in (
            "project_name/settings/base.py.j2",
            "project_name/settings/local.py.j2",
            "project_name/settings/production.py.j2",
        ):
            output = _render_template(jinja_env, template_name, test_context)
            assert "quickscale_core.runtime.settings.RedactionFilter" in output
            assert logging_handler_filter_problems(output, "redaction") == ()

        production = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert "quickscale_core.runtime.settings.RedactingAdminEmailHandler" in (
            production
        )
        unredacted = production.replace(
            '"filters": ["require_debug_false", "redaction"]',
            '"filters": ["require_debug_false"]',
        )
        assert unredacted != production
        problems = logging_handler_filter_problems(unredacted, "redaction")
        assert any("mail_admins" in problem for problem in problems)

    def test_correlation_contract_imported_from_facade(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings import the correlation contract from the runtime facade."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "from quickscale_core.runtime.settings import (" in output
        assert "CorrelationIdFilter" in output
        assert "class CorrelationIdFilter" not in output
        assert "class JsonFormatter" not in output
        assert "_correlation_id_var" not in output

    def test_django_server_logger_in_base(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings should configure the django.server logger explicitly."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert '"django.server"' in output
        assert '"filters": ["correlation_id", "redaction"]' in output

    def test_correlation_id_middleware(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test CorrelationIdMiddleware is registered in MIDDLEWARE."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "CorrelationIdMiddleware" in output
        # Find the MIDDLEWARE assignment specifically (not MODULE_MIDDLEWARE)
        middleware_start = output.index("MIDDLEWARE = [")
        middleware_section = output[middleware_start:]
        assert "CorrelationIdMiddleware" in middleware_section.split("]")[0]

    def test_local_logging_json_formatter(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test local settings use JSON formatter, correlation_id filter, and django.server."""
        template = jinja_env.get_template("project_name/settings/local.py.j2")
        output = template.render(test_context)
        assert '"()": JsonFormatter' in output
        assert '"()": CorrelationIdFilter' in output
        assert '"formatter": "json"' in output
        assert '"filters": ["correlation_id", "redaction"]' in output
        assert '"django.server"' in output

    def test_production_logging_json_formatter(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test production settings use JSON formatter, correlation_id filter, and django.server."""
        template = jinja_env.get_template("project_name/settings/production.py.j2")
        output = template.render(test_context)
        assert '"()": JsonFormatter' in output
        assert '"()": CorrelationIdFilter' in output
        assert '"formatter": "json"' in output
        assert '"filters": ["correlation_id", "redaction"]' in output
        assert '"django.server"' in output

    def test_production_security_settings(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test production security settings include SSL and cookie security."""
        template = jinja_env.get_template("project_name/settings/production.py.j2")
        output = template.render(test_context)
        assert "SECURE_SSL_REDIRECT" in output
        assert "SESSION_COOKIE_SECURE" in output
        assert "CSRF_COOKIE_SECURE" in output
        assert "SECURE_HSTS_SECONDS" in output

    def test_postgresql_in_production(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test production settings configure PostgreSQL database."""
        from quickscale_core.runtime.settings import NON_DB_FALLBACK_DB_URL

        template = jinja_env.get_template("project_name/settings/production.py.j2")
        output = template.render(test_context)
        assert "dj_database_url.parse(" in output
        assert NON_DB_FALLBACK_DB_URL.startswith("postgresql://")

    def test_whitenoise_in_base(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test WhiteNoise static file serving is configured in base settings."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "whitenoise" in output.lower()

    def test_decouple_used(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test python-decouple is used for environment-based configuration."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "from decouple import config" in output
        assert "SECRET_KEY = config(" in output

    def test_module_settings_applied_after_storage_defaults(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Managed module settings must be applied after base storage/media defaults."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        storages_index = output.index("STORAGES = {")
        media_index = output.index('MEDIA_URL = "/media/"')
        module_settings_index = output.index("globals().update(MODULE_SETTINGS)")

        assert storages_index < module_settings_index
        assert media_index < module_settings_index

    def test_base_settings_use_site_root_static_and_media_urls(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings should use absolute static/media prefixes for nested pages."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        assert 'STATIC_URL = "/static/"' in output
        assert 'MEDIA_URL = "/media/"' in output
        assert 'STATIC_URL = "static/"' not in output
        assert 'MEDIA_URL = "media/"' not in output

    def test_modules_stub_declares_the_empty_settings_schema(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The pre-apply modules.py stub defines the managed schema name."""
        output = _render_template(
            jinja_env, "project_name/settings/modules.py.j2", test_context
        )

        assert (
            "MODULE_SETTINGS_SCHEMA: dict[str, dict[str, dict[str, object]]] = {}"
            in output
        )

    def test_base_settings_expose_the_managed_settings_schema(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Rule 3: the generated schema reaches Django settings from base.py."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        schema = {
            "listings": {
                "per_page": {
                    "setting": "QS_LISTINGS_PER_PAGE",
                    "type": "integer",
                    "validation": {"min": 1},
                }
            }
        }

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=base_output,
            target_module_name="base",
            config_values={},
            module_settings={"QS_LISTINGS_PER_PAGE": 12},
            module_settings_schema=schema,
        )

        assert namespace["MODULE_SETTINGS_SCHEMA"] == schema
        assert namespace["QS_LISTINGS_PER_PAGE"] == 12

    def test_local_settings_preserve_default_storage_backend(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Local settings should only relax staticfiles storage, not replace media storage."""
        template = jinja_env.get_template("project_name/settings/local.py.j2")
        output = template.render(test_context)

        assert 'STORAGES["staticfiles"] = {' in output
        assert '"django.contrib.staticfiles.storage.StaticFilesStorage"' in output
        assert '"django.core.files.storage.FileSystemStorage"' not in output
        assert "STORAGES = {" not in output

    def test_base_settings_leave_anymail_to_the_notifications_module(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings apply generic module settings; the module owns ANYMAIL."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        assert "globals().update(MODULE_SETTINGS)" in output
        assert "ANYMAIL" not in output
        assert "QS_NOTIFICATIONS_" not in output

    def test_base_settings_allow_unmanaged_email_backend_when_notifications_disabled(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Base settings should stay importable when no module manages email."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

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

        exec(output, namespace)

        assert "EMAIL_BACKEND" not in namespace
        assert "ANYMAIL" not in namespace

    def test_local_settings_email_backend_is_fallback_only(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Local settings should only set console email when base settings did not."""
        template = jinja_env.get_template("project_name/settings/local.py.j2")
        output = template.render(test_context)

        assert 'if "EMAIL_BACKEND" not in globals():' in output
        assert (
            'EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"' in output
        )

    def test_production_settings_email_defaults_are_fallback_only(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Production settings should not overwrite module-managed email settings."""
        template = jinja_env.get_template("project_name/settings/production.py.j2")
        output = template.render(test_context)

        assert 'if "EMAIL_BACKEND" not in globals():' in output
        assert 'if "DEFAULT_FROM_EMAIL" not in globals():' in output
        assert 'if "SERVER_EMAIL" not in globals():' in output

    def test_production_database_pooling_and_runtime_role_note_survives_rendering(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The connection pooling and runtime-role note survives Jinja rendering.

        AF4 scope requires a visible note in the generated production settings
        explaining the CONN_MAX_AGE/CONN_HEALTH_CHECKS pooling strategy and
        the QS_RUNTIME_DB_URL runtime-role pattern.
        """
        template = jinja_env.get_template("project_name/settings/production.py.j2")
        output = template.render(test_context)

        # Pooling note must survive rendering
        assert "Connection pooling" in output
        assert "CONN_MAX_AGE=600" in output
        assert "CONN_HEALTH_CHECKS=True" in output

        # Runtime-role pattern note must survive rendering
        assert "Runtime role pattern" in output
        assert "runtime_database_url(config)" in output
        executable = "\n".join(
            line for line in output.splitlines() if not line.lstrip().startswith("#")
        )
        assert "QS_RUNTIME_DB_URL" not in executable, (
            "executable settings must read the runtime URL through the shared helper"
        )
        assert "NOSUPERUSER" in output or "NOBYPASSRLS" in output


class TestDrfPermissionBaseline:
    """Verify generated base settings compose DRF through the runtime facade.

    The composed ``REST_FRAMEWORK`` must default to
    ``IsAuthenticated`` so module APIs fail closed unless a view explicitly
    opts into public access. Since that change, the composition contract
    itself lives in ``quickscale_core.runtime.settings.compose_rest_framework``;
    these tests pin the generated file's call and the facade's behavior is
    pinned in ``test_runtime_settings_facade.py``.
    """

    def test_rest_framework_setting_present(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Rendered base settings must compose ``REST_FRAMEWORK``."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "REST_FRAMEWORK = compose_rest_framework(" in output

    def test_rest_framework_defaults_are_delegated_to_the_runtime(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The moved defaults must not be re-declared in the generated file."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        assert "from quickscale_core.runtime.settings import (" in output
        assert "compose_rest_framework" in output
        for moved_literal in (
            "EXCEPTION_HANDLER",
            "DEFAULT_PERMISSION_CLASSES",
            "DEFAULT_THROTTLE_CLASSES",
            "_DEFAULT_DRF_THROTTLE_RATES",
            "quickscale_core.runtime.conventions.exception_handler",
            "rest_framework.permissions.IsAuthenticated",
            "rest_framework.throttling.ScopedRateThrottle",
            "quickscale_core.runtime.drf.QuickscaleScopedRateThrottle",
            '"anon": "1200/hour"',
            'REST_FRAMEWORK["NUM_PROXIES"] =',
        ):
            assert moved_literal not in output, (
                f"{moved_literal!r} belongs to the runtime composition helper"
            )

    def test_composition_reads_module_contribution_and_proxy_state(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The call passes the module-contributed value and the proxy state."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        call = output[output.index("REST_FRAMEWORK = compose_rest_framework(") :]
        assert 'globals().get("REST_FRAMEWORK")' in call
        assert "throttle_scopes=MODULE_THROTTLE_SCOPES" in call
        assert "use_x_forwarded_for=USE_X_FORWARDED_FOR" in call
        assert "trusted_proxy_count=TRUSTED_PROXY_COUNT" in call
        assert "    MODULE_THROTTLE_SCOPES,\n" in output

    def test_exception_handler_resolves_in_executed_settings(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The installed handler path must import from the shipped core."""
        from django.utils.module_loading import import_string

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
            module_settings={},
        )

        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        handler_path = rest_framework["EXCEPTION_HANDLER"]
        assert handler_path == "quickscale_core.runtime.conventions.exception_handler"
        assert callable(import_string(handler_path))

    def test_module_supplied_exception_handler_wins_composition(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A module-supplied error handler wins over the template default."""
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
            module_settings={
                "REST_FRAMEWORK": {"EXCEPTION_HANDLER": "myproject.errors.handler"},
            },
        )

        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        assert rest_framework["EXCEPTION_HANDLER"] == "myproject.errors.handler"

    def test_rest_framework_set_after_module_settings(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """``REST_FRAMEWORK`` composition must read the module-contributed value.

        The composition block has to appear after
        ``globals().update(MODULE_SETTINGS)`` so it starts from whatever a
        module contributed and only fills in what the module left unset.
        """
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        module_settings_index = output.index("globals().update(MODULE_SETTINGS)")
        drf_index = output.index("REST_FRAMEWORK")

        assert module_settings_index < drf_index, (
            "REST_FRAMEWORK must be composed after MODULE_SETTINGS so a "
            "module-contributed DRF config is merged instead of clobbered"
        )

    def test_default_throttle_classes_and_rates_declared(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Executing the generated settings yields conservative throttle defaults."""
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

        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        assert rest_framework["DEFAULT_THROTTLE_CLASSES"] == [
            "rest_framework.throttling.AnonRateThrottle",
            "rest_framework.throttling.UserRateThrottle",
            "quickscale_core.runtime.drf.QuickscaleScopedRateThrottle",
        ]
        assert rest_framework["DEFAULT_THROTTLE_RATES"] == {
            "anon": "1200/hour",
            "user": "3000/hour",
        }

    def test_declared_throttle_scopes_survive_composition(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A declared module throttle scope must survive REST_FRAMEWORK composition."""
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
            module_throttle_scopes={"quickscale_billing_checkout": "30/hour"},
        )

        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        rates = rest_framework["DEFAULT_THROTTLE_RATES"]
        assert rates["quickscale_billing_checkout"] == "30/hour"
        assert rates["user"] == "3000/hour"
        assert rates["anon"] == "1200/hour"
        assert rest_framework["DEFAULT_PERMISSION_CLASSES"] == [
            "rest_framework.permissions.IsAuthenticated",
        ]

    def test_project_contribution_wins_over_a_declared_scope(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The merge order ends with the project's own contribution."""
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
            module_throttle_scopes={"quickscale_billing_checkout": "30/hour"},
            module_settings={
                "REST_FRAMEWORK": {
                    "DEFAULT_THROTTLE_RATES": {
                        "quickscale_billing_checkout": "10/hour",
                    },
                },
            },
        )

        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        rates = rest_framework["DEFAULT_THROTTLE_RATES"]
        assert rates["quickscale_billing_checkout"] == "10/hour"

    def test_module_supplied_drf_key_wins_composition(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A module-supplied DRF key wins over the template default."""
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
            module_settings={
                "REST_FRAMEWORK": {
                    "DEFAULT_PERMISSION_CLASSES": [
                        "rest_framework.permissions.AllowAny",
                    ],
                },
            },
        )

        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        assert rest_framework["DEFAULT_PERMISSION_CLASSES"] == [
            "rest_framework.permissions.AllowAny",
        ]

    def test_rest_framework_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Rendered REST_FRAMEWORK setting must produce valid Python."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        ast.parse(output)


class TestGeneratedSecretKeyGuards:
    """Verify shipped SECRET_KEY defaults stay local-only and fail in production."""

    def test_local_settings_accept_shipped_dev_secret_key(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Local settings should import successfully with the shipped .env placeholder."""
        base_output = _render_template(
            jinja_env,
            "project_name/settings/base.py.j2",
            test_context,
        )
        local_output = _render_template(
            jinja_env,
            "project_name/settings/local.py.j2",
            test_context,
        )
        env_output = _render_template(jinja_env, ".env.example.j2", test_context)
        shipped_secret_key = _extract_env_value(env_output, "SECRET_KEY")

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=local_output,
            target_module_name="local",
            config_values={
                "SECRET_KEY": shipped_secret_key,
                "DATABASE_URL": (
                    "postgresql://postgres:postgres@localhost:5432/testproject"
                ),
            },
        )

        assert namespace["SECRET_KEY"] == shipped_secret_key
        assert namespace["DEBUG"] is True

    def test_production_settings_reject_blank_secret_key(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Production settings should fail fast when SECRET_KEY is blank."""
        base_output = _render_template(
            jinja_env,
            "project_name/settings/base.py.j2",
            test_context,
        )
        production_output = _render_template(
            jinja_env,
            "project_name/settings/production.py.j2",
            test_context,
        )

        with pytest.raises(ValueError, match="SECRET_KEY must be set"):
            _execute_rendered_settings(
                monkeypatch=monkeypatch,
                package_name=test_context["package_name"],
                base_output=base_output,
                target_output=production_output,
                target_module_name="production",
                config_values={
                    "SECRET_KEY": "",
                    "DATABASE_URL": (
                        "postgresql://postgres:postgres@localhost:5432/testproject"
                    ),
                },
            )

    def test_production_settings_reject_shipped_placeholder_secret_key(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Production settings should fail fast on the shipped .env placeholder."""
        base_output = _render_template(
            jinja_env,
            "project_name/settings/base.py.j2",
            test_context,
        )
        production_output = _render_template(
            jinja_env,
            "project_name/settings/production.py.j2",
            test_context,
        )
        env_output = _render_template(jinja_env, ".env.example.j2", test_context)
        shipped_secret_key = _extract_env_value(env_output, "SECRET_KEY")

        with pytest.raises(ValueError, match="SECRET_KEY must be set"):
            _execute_rendered_settings(
                monkeypatch=monkeypatch,
                package_name=test_context["package_name"],
                base_output=base_output,
                target_output=production_output,
                target_module_name="production",
                config_values={
                    "SECRET_KEY": shipped_secret_key,
                    "DATABASE_URL": (
                        "postgresql://postgres:postgres@localhost:5432/testproject"
                    ),
                },
            )
