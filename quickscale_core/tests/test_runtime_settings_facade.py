"""Contract tests for the versioned runtime settings facade.

The facade is the single declaration of the executable contracts that
generated projects used to inline in their settings files.  These tests hold
the facade itself in place: the privileged-command allowlists, the
proxy-trust derivation, the correlation-ID middleware/filter pair, the
production SECRET_KEY guard, and the launcher command-mode selection.
"""

from __future__ import annotations

import contextvars
import logging
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import time
import types
import uuid

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.utils.log import AdminEmailHandler

from quickscale_core.runtime import settings as facade
from quickscale_core.runtime.privilege import PRIVILEGED_COMMANDS


class TestFacadePublicSurface:
    """The facade exposes every moved contract symbol."""

    def test_public_symbols_are_exported(self) -> None:
        expected = {
            "ClientIdentityMiddleware",
            "CorrelationIdFilter",
            "CorrelationIdMiddleware",
            "JsonFormatter",
            "KNOWN_NON_DB_COMMANDS",
            "KNOWN_PRIVILEGED_COMMANDS",
            "NON_DB_FALLBACK_DB_URL",
            "PRIVILEGED_COMMANDS",
            "RedactingAdminEmailHandler",
            "RedactionFilter",
            "compose_rest_framework",
            "correlation_id_var",
            "database_cache_table_missing",
            "media_csp_img_sources",
            "num_proxies_for",
            "process_serves_requests",
            "redact_sensitive_text",
            "require_no_retired_env_vars",
            "require_production_media_backend",
            "require_production_secret_key",
            "require_redis_cache_client",
            "resolve_runtime_database_url",
            "retired_env_var_replacements",
            "secure_proxy_ssl_header",
            "validated_proxy_settings",
        }
        assert expected <= set(facade.__all__)
        for symbol in expected:
            assert getattr(facade, symbol) is not None

    def test_privileged_and_non_db_allowlists(self) -> None:
        assert facade.PRIVILEGED_COMMANDS is PRIVILEGED_COMMANDS
        assert facade.KNOWN_PRIVILEGED_COMMANDS is PRIVILEGED_COMMANDS
        assert facade.KNOWN_NON_DB_COMMANDS == frozenset(
            {"collectstatic", "compilemessages"}
        )

    def test_correlation_context_variable_is_a_contextvar(self) -> None:
        assert isinstance(facade.correlation_id_var, contextvars.ContextVar)
        assert facade.correlation_id_var.name == "correlation_id"

    def test_redaction_sentinels_keep_their_facade_bindings(self) -> None:
        """Direct importers of the module-level sentinels keep working."""
        assert facade.REDACTED == "<redacted>"
        assert facade.REDACTED_EMAIL == "<email>"


class TestRedisCacheClientGuard:
    """The Redis cache selection fails closed without its client."""

    def test_redis_url_without_client_fails_closed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(facade.importlib.util, "find_spec", lambda name: None)

        with pytest.raises(
            ImproperlyConfigured, match="'redis' package is not installed"
        ):
            facade.require_redis_cache_client("redis://localhost:6379/0")

    def test_redis_url_with_client_passes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(facade.importlib.util, "find_spec", lambda name: object())

        facade.require_redis_cache_client("redis://localhost:6379/0")

    def test_no_redis_url_does_not_probe_the_client(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        probed: list[str] = []
        monkeypatch.setattr(
            facade.importlib.util, "find_spec", lambda name: probed.append(name)
        )

        facade.require_redis_cache_client(None)

        assert probed == []


class TestDatabaseCacheBootstrapPrerequisite:
    """Readiness and the pre-deploy step read the effective cache backend."""

    @staticmethod
    def _connection(*tables: str) -> types.SimpleNamespace:
        return types.SimpleNamespace(
            introspection=types.SimpleNamespace(table_names=lambda: list(tables))
        )

    def test_missing_database_cache_table_is_reported(self) -> None:
        assert (
            facade.database_cache_table_missing(
                self._connection("django_session"),
                {
                    "default": {
                        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
                        "LOCATION": "django_cache_table",
                    }
                },
            )
            is True
        )

    def test_present_database_cache_table_is_ready(self) -> None:
        assert (
            facade.database_cache_table_missing(
                self._connection("django_cache_table"),
                {
                    "default": {
                        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
                        "LOCATION": "django_cache_table",
                    }
                },
            )
            is False
        )

    def test_redis_backend_needs_no_cache_table(self) -> None:
        assert (
            facade.database_cache_table_missing(
                self._connection(),
                {
                    "default": {
                        "BACKEND": "django.core.cache.backends.redis.RedisCache",
                        "LOCATION": "redis://localhost:6379/0",
                    }
                },
            )
            is False
        )

    def test_locmem_backend_needs_no_cache_table(self) -> None:
        assert (
            facade.database_cache_table_missing(
                self._connection(),
                {
                    "default": {
                        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                    }
                },
            )
            is False
        )

    def test_database_cache_without_a_location_fails_closed(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="LOCATION"):
            facade.database_cache_table_missing(
                self._connection(),
                {
                    "default": {
                        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
                    }
                },
            )

    def test_unimportable_backend_fails_closed(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="unimportable backend"):
            facade.database_cache_table_missing(
                self._connection(),
                {"default": {"BACKEND": "missing_cache_backend.Cache"}},
            )


class TestProductionMediaBackendGuard:
    """Serving production traffic refuses container-local media."""

    def test_serving_refuses_filesystem_storage(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="FileSystemStorage"):
            facade.require_production_media_backend(
                {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}},
                allow_local_media=False,
                serving=True,
            )

    def test_serving_refuses_a_filesystem_subclass(self) -> None:
        from django.core.files.storage import FileSystemStorage

        class ProjectLocalStorage(FileSystemStorage):
            """A project subclass inherits the container-local loss path."""

        with pytest.raises(ImproperlyConfigured, match="FileSystemStorage"):
            facade.require_production_media_backend(
                {"default": {"BACKEND": ProjectLocalStorage}},
                allow_local_media=False,
                serving=True,
            )

    def test_explicit_dev_flag_allows_local_media(self) -> None:
        facade.require_production_media_backend(
            {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}},
            allow_local_media=True,
            serving=True,
        )

    def test_bootstrap_command_is_exempt(self) -> None:
        facade.require_production_media_backend(
            {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}},
            allow_local_media=False,
            serving=False,
        )

    def test_object_storage_passes(self) -> None:
        facade.require_production_media_backend(
            {"default": {"BACKEND": "django.core.files.storage.InMemoryStorage"}},
            allow_local_media=False,
            serving=True,
        )

    def test_missing_backend_fails_closed(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="must declare a BACKEND"):
            facade.require_production_media_backend(
                {"default": {}},
                allow_local_media=False,
                serving=True,
            )


class TestMediaCspImageSources:
    """The generated image policy derives exact media origins."""

    def test_relative_media_url_contributes_nothing(self) -> None:
        assert facade.media_csp_img_sources(media_url="/media/") == ()

    def test_absolute_media_url_contributes_its_origin(self) -> None:
        assert facade.media_csp_img_sources(
            media_url="https://media.example.com/uploads/"
        ) == ("https://media.example.com",)

    def test_public_base_url_precedes_and_deduplicates(self) -> None:
        assert facade.media_csp_img_sources(
            media_url="https://media.example.com/media/",
            public_media_url="https://cdn.example.com/media",
        ) == ("https://cdn.example.com", "https://media.example.com")
        assert facade.media_csp_img_sources(
            media_url="https://cdn.example.com/other/",
            public_media_url="https://cdn.example.com/media",
        ) == ("https://cdn.example.com",)

    def test_origin_keeps_a_non_default_port_and_drops_suffixes(self) -> None:
        assert facade.media_csp_img_sources(
            media_url="https://user:secret@media.example.com:8443/media/?token=x#frag"
        ) == ("https://media.example.com:8443",)

    @pytest.mark.parametrize(
        "value",
        [
            "ftp://media.example.com/media/",
            "//media.example.com/media/",
            "media/",
            "",
            None,
        ],
    )
    def test_non_http_and_relative_values_are_ignored(self, value: object) -> None:
        assert facade.media_csp_img_sources(media_url=value) == ()

    def test_ipv6_literal_is_refused(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="IPv6"):
            facade.media_csp_img_sources(
                public_media_url="https://[2001:db8::1]:8443/media/"
            )

    def test_invalid_port_is_refused(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="invalid port"):
            facade.media_csp_img_sources(
                public_media_url="https://cdn.example.com:65536/media/"
            )

    def test_invalid_media_url_fallback_is_ignored(self) -> None:
        assert (
            facade.media_csp_img_sources(
                media_url="https://cdn.example.com:65536/media/"
            )
            == ()
        )
        assert (
            facade.media_csp_img_sources(media_url="https://*.example.com/media/") == ()
        )

    @pytest.mark.parametrize(
        "value",
        [
            "https://*.example.com/media/",
            "https://media..example.com/uploads/",
            "https://exa_mple.com/media/",
            "https://bad host/media/",
        ],
    )
    def test_wildcard_and_malformed_hosts_are_refused(self, value: str) -> None:
        with pytest.raises(ImproperlyConfigured, match="exact DNS hostname"):
            facade.media_csp_img_sources(public_media_url=value)


class TestRetiredEnvVarRefusal:
    """The ENV rename map refuses a leftover name and names its replacement."""

    @pytest.mark.parametrize(
        ("retired", "replacement"),
        [
            ("QUICKSCALE_ENVIRONMENT", "QS_ENVIRONMENT"),
            ("QUICKSCALE_DEBUG", "QS_DEBUG"),
            ("QUICKSCALE_ALLOW_BYPASSRLS", "QS_ALLOW_BYPASSRLS"),
            ("QUICKSCALE_LISTINGS_PER_PAGE", "QS_LISTINGS_PER_PAGE"),
            ("QUICKSCALE_BACKUPS_ALLOW_RESTORE", "QS_BACKUPS_ALLOW_RESTORE"),
            ("QUICKSCALE_BACKUP_DATABASE_URL", "QS_BACKUPS_DB_URL"),
            ("QS_BACKUP_DATABASE_URL", "QS_BACKUPS_DB_URL"),
            ("RUNTIME_DATABASE_URL", "QS_RUNTIME_DB_URL"),
            ("RUNTIME_DB_ROLE", "QS_RUNTIME_DB_ROLE"),
            ("RUNTIME_DB_PASSWORD", "QS_RUNTIME_DB_PASSWORD"),
            ("QUICKSCALE_FOO_DATABASE_URL", "QS_FOO_DB_URL"),
            ("QS_FOO_DATABASE_URL", "QS_FOO_DB_URL"),
        ],
    )
    def test_retired_name_maps_to_its_replacement(
        self, retired: str, replacement: str
    ) -> None:
        assert facade.retired_env_var_replacements({retired: "value"}) == {
            retired: replacement
        }

        with pytest.raises(ImproperlyConfigured, match=replacement):
            facade.require_no_retired_env_vars(environ={retired: "value"})

    @pytest.mark.parametrize(
        "name",
        [
            "DATABASE_URL",
            "DEBUG",
            "QS_ENVIRONMENT",
            "QS_RUNTIME_DB_URL",
            "QS_BACKUPS_DB_URL",
            "QS_ORGS_MODE",
            "SECRET_KEY",
        ],
    )
    def test_current_and_platform_names_pass(self, name: str) -> None:
        assert facade.retired_env_var_replacements({name: "value"}) == {}
        facade.require_no_retired_env_vars(environ={name: "value"})

    def test_names_every_leftover_at_once(self) -> None:
        with pytest.raises(ImproperlyConfigured) as excinfo:
            facade.require_no_retired_env_vars(
                environ={
                    "QUICKSCALE_ENVIRONMENT": "production",
                    "RUNTIME_DATABASE_URL": "postgresql://db/app",
                }
            )

        message = str(excinfo.value)
        assert "QUICKSCALE_ENVIRONMENT" in message
        assert "QS_ENVIRONMENT" in message
        assert "RUNTIME_DATABASE_URL" in message
        assert "QS_RUNTIME_DB_URL" in message

    @pytest.mark.parametrize("value", ["", "   "])
    def test_empty_value_is_still_refused(self, value: str) -> None:
        assert facade.retired_env_var_replacements(
            {"QUICKSCALE_ENVIRONMENT": value}
        ) == {"QUICKSCALE_ENVIRONMENT": "QS_ENVIRONMENT"}

        with pytest.raises(ImproperlyConfigured, match="QS_ENVIRONMENT"):
            facade.require_no_retired_env_vars(
                environ={"QUICKSCALE_ENVIRONMENT": value}
            )

    @pytest.mark.parametrize(
        "name",
        [
            "QS_PURGE_AUTHORITY_DIRECTORY",
            "QS_ALLOW_LOCAL_PURGE_AUTHORITY",
        ],
    )
    def test_retired_purge_journal_name_is_refused_without_replacement(
        self, name: str
    ) -> None:
        assert facade.retired_env_var_replacements({name: "value"}) == {}

        with pytest.raises(ImproperlyConfigured) as excinfo:
            facade.require_no_retired_env_vars(environ={name: "value"})

        message = str(excinfo.value)
        assert name in message
        assert "purge history lives in the database" in message.lower()

    def test_dotenv_leftover_is_refused(self, tmp_path: Path) -> None:
        (tmp_path / ".env").write_text(
            "QUICKSCALE_ENVIRONMENT=production\n", encoding="utf-8"
        )

        assert facade.retired_env_var_replacements({}, base_dir=tmp_path) == {
            "QUICKSCALE_ENVIRONMENT": "QS_ENVIRONMENT"
        }
        with pytest.raises(ImproperlyConfigured, match="QS_ENVIRONMENT"):
            facade.require_no_retired_env_vars(tmp_path, environ={})

    def test_empty_dotenv_entry_is_refused(self, tmp_path: Path) -> None:
        (tmp_path / ".env").write_text("QUICKSCALE_ENVIRONMENT=\n", encoding="utf-8")

        assert facade.retired_env_var_replacements({}, base_dir=tmp_path) == {
            "QUICKSCALE_ENVIRONMENT": "QS_ENVIRONMENT"
        }

    def test_current_dotenv_names_pass(self, tmp_path: Path) -> None:
        (tmp_path / ".env").write_text(
            "QS_ENVIRONMENT=production\n"
            "DATABASE_URL=postgresql://db/app\n"
            "QS_RUNTIME_DB_URL=postgresql://runtime:pass@db/app\n",
            encoding="utf-8",
        )

        facade.require_no_retired_env_vars(tmp_path, environ={})


class TestProxyTrustDerivation:
    """The proxy-trust derivation is shared by every consumer."""

    def test_num_proxies_follows_forwarding_trust(self) -> None:
        assert facade.num_proxies_for(True, 3) == 3
        assert facade.num_proxies_for(False, 3) is None
        assert facade.num_proxies_for(True, 0) == 0

    def test_secure_proxy_ssl_header_follows_forwarding_trust(self) -> None:
        assert facade.secure_proxy_ssl_header(True) == (
            "HTTP_X_FORWARDED_PROTO",
            "https",
        )
        assert facade.secure_proxy_ssl_header(False) is None

    def test_validated_proxy_settings_accepts_valid_values(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            facade,
            "settings",
            types.SimpleNamespace(USE_X_FORWARDED_FOR=True, TRUSTED_PROXY_COUNT=2),
        )
        assert facade.validated_proxy_settings() == (True, 2)

    @pytest.mark.parametrize(
        ("use_xff", "proxy_count"),
        [(None, 1), ("yes", 1), (True, None), (True, "1"), (True, -1), (True, True)],
    )
    def test_validated_proxy_settings_fails_loud(
        self,
        monkeypatch: pytest.MonkeyPatch,
        use_xff: object,
        proxy_count: object,
    ) -> None:
        from django.core.exceptions import ImproperlyConfigured

        monkeypatch.setattr(
            facade,
            "settings",
            types.SimpleNamespace(
                USE_X_FORWARDED_FOR=use_xff, TRUSTED_PROXY_COUNT=proxy_count
            ),
        )
        with pytest.raises(ImproperlyConfigured):
            facade.validated_proxy_settings()

    def test_client_identity_middleware_normalizes_and_fails_closed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            facade,
            "settings",
            types.SimpleNamespace(USE_X_FORWARDED_FOR=True, TRUSTED_PROXY_COUNT=2),
        )
        request = types.SimpleNamespace(
            META={"HTTP_X_FORWARDED_FOR": "attacker, client, proxy"}
        )
        seen: list[object] = []

        def get_response(normalized_request: object) -> object:
            seen.append(normalized_request)
            return "response"

        assert facade.ClientIdentityMiddleware(get_response)(request) == "response"
        assert request.META["HTTP_X_FORWARDED_FOR"] == "attacker, client, proxy"
        assert seen == [request]

        short_chain = types.SimpleNamespace(META={"HTTP_X_FORWARDED_FOR": "attacker"})
        facade.ClientIdentityMiddleware(get_response)(short_chain)
        assert "HTTP_X_FORWARDED_FOR" not in short_chain.META


class TestRestFrameworkComposition:
    """The generated project's DRF composition ships in the facade."""

    def test_defaults_fail_closed(self) -> None:
        """With no module contribution the composed defaults stay fail-closed."""
        composed = facade.compose_rest_framework(
            use_x_forwarded_for=False, trusted_proxy_count=0
        )

        assert composed["EXCEPTION_HANDLER"] == (
            "quickscale_core.runtime.conventions.exception_handler"
        )
        assert composed["DEFAULT_AUTHENTICATION_CLASSES"] == [
            "quickscale_core.runtime.drf.QuickscaleSessionAuthentication",
        ]
        assert composed["DEFAULT_PERMISSION_CLASSES"] == [
            "rest_framework.permissions.IsAuthenticated",
        ]
        assert composed["DEFAULT_RENDERER_CLASSES"] == [
            "rest_framework.renderers.JSONRenderer",
        ]
        assert composed["DEFAULT_PARSER_CLASSES"] == [
            "rest_framework.parsers.JSONParser",
        ]
        assert composed["DEFAULT_THROTTLE_CLASSES"] == [
            "rest_framework.throttling.AnonRateThrottle",
            "rest_framework.throttling.UserRateThrottle",
            "quickscale_core.runtime.drf.QuickscaleScopedRateThrottle",
        ]
        assert composed["DEFAULT_THROTTLE_RATES"] == {
            "anon": "1200/hour",
            "user": "3000/hour",
        }
        assert composed["NUM_PROXIES"] is None

    def test_module_contribution_wins_on_every_key(self) -> None:
        """A module-contributed key wins; unset keys keep the defaults."""
        contribution: dict[str, object] = {
            "EXCEPTION_HANDLER": "myproject.errors.handler",
            "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
            "DEFAULT_RENDERER_CLASSES": [
                "rest_framework.renderers.BrowsableAPIRenderer",
            ],
            "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.FormParser"],
            "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
            "DEFAULT_THROTTLE_RATES": {"quickscale_billing_checkout": "30/hour"},
            "PAGE_SIZE": 25,
        }

        composed = facade.compose_rest_framework(
            contribution, use_x_forwarded_for=True, trusted_proxy_count=2
        )

        assert composed["EXCEPTION_HANDLER"] == "myproject.errors.handler"
        assert composed["DEFAULT_PERMISSION_CLASSES"] == [
            "rest_framework.permissions.AllowAny",
        ]
        assert composed["DEFAULT_RENDERER_CLASSES"] == [
            "rest_framework.renderers.BrowsableAPIRenderer",
        ]
        assert composed["DEFAULT_PARSER_CLASSES"] == [
            "rest_framework.parsers.FormParser",
        ]
        assert composed["DEFAULT_THROTTLE_CLASSES"] == [
            "rest_framework.throttling.AnonRateThrottle",
        ]
        assert composed["DEFAULT_THROTTLE_RATES"] == {
            "anon": "1200/hour",
            "user": "3000/hour",
            "quickscale_billing_checkout": "30/hour",
        }
        assert composed["PAGE_SIZE"] == 25
        assert composed["NUM_PROXIES"] == 2

    def test_input_contribution_is_not_mutated(self) -> None:
        """Composition copies the module contribution instead of editing it."""
        contribution: dict[str, object] = {
            "DEFAULT_THROTTLE_RATES": {"quickscale_billing_checkout": "30/hour"},
        }

        facade.compose_rest_framework(
            contribution, use_x_forwarded_for=False, trusted_proxy_count=0
        )

        assert contribution == {
            "DEFAULT_THROTTLE_RATES": {"quickscale_billing_checkout": "30/hour"},
        }

    def test_defaults_are_not_shared_between_calls(self) -> None:
        """Callers cannot corrupt the shipped default lists."""
        first = facade.compose_rest_framework(
            use_x_forwarded_for=False, trusted_proxy_count=0
        )
        first_permissions = first["DEFAULT_PERMISSION_CLASSES"]
        assert isinstance(first_permissions, list)
        first_permissions.append("rest_framework.permissions.AllowAny")
        first_parsers = first["DEFAULT_PARSER_CLASSES"]
        assert isinstance(first_parsers, list)
        first_parsers.append("rest_framework.parsers.FormParser")

        second = facade.compose_rest_framework(
            use_x_forwarded_for=False, trusted_proxy_count=0
        )
        assert second["DEFAULT_PERMISSION_CLASSES"] == [
            "rest_framework.permissions.IsAuthenticated",
        ]
        assert second["DEFAULT_PARSER_CLASSES"] == [
            "rest_framework.parsers.JSONParser",
        ]

    def test_non_mapping_throttle_rates_fail_loudly(self) -> None:
        """A malformed module contribution is refused, not silently dropped."""
        with pytest.raises(TypeError, match="DEFAULT_THROTTLE_RATES"):
            facade.compose_rest_framework(
                {"DEFAULT_THROTTLE_RATES": "30/hour"},
                use_x_forwarded_for=False,
                trusted_proxy_count=0,
            )

    def test_declared_scopes_merge_between_defaults_and_contributions(self) -> None:
        """Declared scopes win over the defaults; a project's own rate still wins."""
        composed = facade.compose_rest_framework(
            {"DEFAULT_THROTTLE_RATES": {"quickscale_forms_submit": "1/hour"}},
            throttle_scopes={
                "anon": "10/hour",
                "quickscale_forms_submit": "20/minute",
                "quickscale_billing_checkout": "30/hour",
            },
            use_x_forwarded_for=False,
            trusted_proxy_count=0,
        )

        assert composed["DEFAULT_THROTTLE_RATES"] == {
            "anon": "10/hour",
            "user": "3000/hour",
            "quickscale_billing_checkout": "30/hour",
            "quickscale_forms_submit": "1/hour",
        }

    def test_non_mapping_declared_scopes_fail_loudly(self) -> None:
        """A malformed declared-scope map is refused, not silently dropped."""
        with pytest.raises(TypeError, match="declared throttle scopes"):
            facade.compose_rest_framework(
                throttle_scopes=["quickscale_billing_checkout"],
                use_x_forwarded_for=False,
                trusted_proxy_count=0,
            )

    def test_declared_scopes_do_not_mutate_the_caller_map(self) -> None:
        """Composition copies the declared scopes instead of editing them."""
        declared = {"quickscale_billing_checkout": "30/hour"}

        composed = facade.compose_rest_framework(
            throttle_scopes=declared,
            use_x_forwarded_for=False,
            trusted_proxy_count=0,
        )

        assert declared == {"quickscale_billing_checkout": "30/hour"}
        rates = composed["DEFAULT_THROTTLE_RATES"]
        assert isinstance(rates, dict)
        rates["quickscale_billing_checkout"] = "1/minute"
        assert declared["quickscale_billing_checkout"] == "30/hour"


class TestCorrelationIdContract:
    """The correlation middleware, filter, and formatter share one context var."""

    def test_middleware_stamps_request_and_response(self) -> None:
        request = types.SimpleNamespace(META={"HTTP_X_REQUEST_ID": "trace-1"})
        response: dict[str, str] = {}
        middleware = facade.CorrelationIdMiddleware(lambda _request: response)

        token = facade.correlation_id_var.set("")
        try:
            assert middleware(request) is response
            assert request.correlation_id == "trace-1"
            assert response["X-Request-ID"] == "trace-1"
            assert facade.correlation_id_var.get() == "trace-1"
        finally:
            facade.correlation_id_var.reset(token)

    @pytest.mark.parametrize("client_value", ["a" * 10_240, "x" * 65, "bad:id", ""])
    def test_middleware_replaces_unusable_client_values(
        self, client_value: str
    ) -> None:
        request = types.SimpleNamespace(META={"HTTP_X_REQUEST_ID": client_value})
        response: dict[str, str] = {}
        token = facade.correlation_id_var.set("")
        try:
            facade.CorrelationIdMiddleware(lambda _request: response)(request)

            generated = request.correlation_id
            assert generated != client_value
            uuid.UUID(generated)
            assert response["X-Request-ID"] == generated
        finally:
            facade.correlation_id_var.reset(token)

    def test_filter_reads_the_shared_context_variable(self) -> None:
        token = facade.correlation_id_var.set("req-abc")
        try:
            record = logging.LogRecord(
                "test", logging.INFO, __file__, 1, "message", (), None
            )
            assert facade.CorrelationIdFilter().filter(record) is True
            assert record.correlation_id == "req-abc"  # type: ignore[attr-defined]
        finally:
            facade.correlation_id_var.reset(token)

    def test_json_formatter_emits_correlation_id(self) -> None:
        token = facade.correlation_id_var.set("req-json")
        try:
            record = logging.LogRecord(
                "test", logging.INFO, __file__, 1, "message", (), None
            )
            facade.CorrelationIdFilter().filter(record)
            rendered = facade.JsonFormatter().format(record)
            assert '"correlation_id": "req-json"' in rendered
            assert '"message": "message"' in rendered
        finally:
            facade.correlation_id_var.reset(token)


class TestLogRedaction:
    """One policy redacts token, query and email shapes at the log boundary."""

    sample = "abcd-abcd-abcd-abcd-0000"

    def test_redacts_a_reset_url_query_and_token(self) -> None:
        text = (
            "reset https://app.example.com/accounts/password/reset/key/"
            f"{self.sample}/?next=/invitations/{self.sample}/accept/"
        )
        redacted = facade.redact_sensitive_text(text)
        assert self.sample not in redacted
        assert "next=" not in redacted
        assert "app.example.com" not in redacted
        assert "/accounts/password/reset/key/<redacted>/" in redacted
        assert redacted.endswith("?<redacted>")

    def test_redacts_email_and_query_secret_in_one_url(self) -> None:
        text = (
            "https://app.example.com/reset/?email=person@example.com&token=shortsecret"
        )
        redacted = facade.redact_sensitive_text(text)
        assert redacted == "/reset/?<redacted>"
        assert "person@example.com" not in redacted
        assert "shortsecret" not in redacted
        assert "app.example.com" not in redacted

    def test_malformed_url_is_redacted_without_an_error(self) -> None:
        assert facade.redact_sensitive_text("see https://[ now") == "see <redacted> now"

    def test_redacts_a_bare_token_path_and_query(self) -> None:
        redacted = facade.redact_sensitive_text(
            f"see /invitations/{self.sample}/accept/?token={self.sample}"
        )
        assert self.sample not in redacted
        assert redacted == "see /invitations/<redacted>/accept/?<redacted>"

    def test_redacts_a_bare_token_path_without_a_query(self) -> None:
        redacted = facade.redact_sensitive_text(
            f"see /accounts/password/reset/key/{self.sample}/ now"
        )
        assert self.sample not in redacted
        assert redacted == "see /accounts/password/reset/key/<redacted>/ now"

    def test_redacts_uuid_tokens_regardless_of_hex_case_mix(self) -> None:
        """A UUID is a token even when every hex character is one class."""
        tokens = (
            "12345678-1234-4234-8234-123456789012",
            "12345678123442348234123456789012",
            "deadbeef-dead-beef-dead-beefdeadbeef",
        )
        for token in tokens:
            redacted = facade.redact_sensitive_text(f"see /identifiers/{token}/ now")
            assert token not in redacted
            assert redacted == "see /identifiers/<redacted>/ now"

    def test_redacts_email_addresses(self) -> None:
        assert facade.redact_sensitive_text("mail person@example.com now") == (
            "mail <email> now"
        )

    def test_redacts_an_address_that_follows_punctuation(self) -> None:
        """A local part after punctuation is still one complete address."""
        assert (
            facade.redact_sensitive_text("x,victor@example.com and (a.b@ex.io)")
            == "x,<email> and (<email>)"
        )

    def test_redacts_a_follow_on_address_after_a_match(self) -> None:
        """A match ending inside the next local run keeps that address masked."""
        assert facade.redact_sensitive_text("a@b.com9@c.com") == "<email><email>"

    def test_redacts_a_long_line_with_an_at_sign_without_quadratic_work(self) -> None:
        """An ``@`` on a long child line must not trigger whole-text backtracking."""
        text = "a" * 160_000 + "@"
        started = time.perf_counter()
        redacted = facade.redact_sensitive_text(text)
        elapsed = time.perf_counter() - started
        assert elapsed < 2.0
        assert redacted == text

    def test_redacts_an_address_with_a_long_local_run(self) -> None:
        """The whole local run is masked, not only its final characters."""
        text = "a" * 160_000 + "person@example.com"
        assert facade.redact_sensitive_text(text) == "<email>"

    def test_leaves_ordinary_fields_alone(self) -> None:
        message = "submission #12 for form 'Contact' from 127.0.0.1"
        assert facade.redact_sensitive_text(message) == message

    def test_is_idempotent(self) -> None:
        once = facade.redact_sensitive_text(
            f"https://host/{self.sample}/?x=1 person@example.com"
        )
        assert facade.redact_sensitive_text(once) == once

    def test_redacts_a_long_single_line_without_quadratic_work(self) -> None:
        """A long child diagnostic must not stall the redaction scan."""
        text = "ab12" * (128 * 1024 // 4)
        started = time.perf_counter()
        redacted = facade.redact_sensitive_text(text)
        assert time.perf_counter() - started < 2.0
        assert redacted == "<redacted>"

    def test_filter_rewrites_the_record_message_and_args(self) -> None:
        record = logging.LogRecord(
            "test",
            logging.WARNING,
            __file__,
            1,
            "invitation %s for %s",
            (f"/invitations/{self.sample}/accept/", "person@example.com"),
            None,
        )
        assert facade.RedactionFilter().filter(record) is True
        assert self.sample not in record.getMessage()
        assert "person@example.com" not in record.getMessage()
        assert record.args == ()

    def test_json_formatter_redacts_message_and_traceback(self) -> None:
        try:
            raise ValueError(f"bad reset /invitations/{self.sample}/accept/")
        except ValueError:
            exc_info = sys.exc_info()
        record = logging.LogRecord(
            "test",
            logging.ERROR,
            __file__,
            1,
            f"invitation /invitations/{self.sample}/accept/ for person@example.com",
            (),
            exc_info,
        )
        rendered = facade.JsonFormatter().format(record)
        assert self.sample not in rendered
        assert "person@example.com" not in rendered
        assert "<redacted>" in rendered
        assert "<email>" in rendered


class TestAdminEmailRedaction:
    """The error-mail handler redacts the subject, body and HTML it sends."""

    sample = "abcd-abcd-abcd-abcd-0000"

    def _handler_with_capture(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> tuple[facade.RedactingAdminEmailHandler, dict[str, object]]:
        captured: dict[str, object] = {}

        def fake_send_mail(self, subject, message, *args, **kwargs):
            captured["subject"] = subject
            captured["message"] = message
            captured["html"] = kwargs.get("html_message")

        monkeypatch.setattr(AdminEmailHandler, "send_mail", fake_send_mail)
        return object.__new__(facade.RedactingAdminEmailHandler), captured

    def test_send_mail_redacts_each_part(self, monkeypatch: pytest.MonkeyPatch) -> None:
        handler, captured = self._handler_with_capture(monkeypatch)
        handler.send_mail(
            f"error /reset/key/{self.sample}/",
            (
                "body person@example.com https://app.example.com/reset/"
                "?token=shortsecret"
            ),
            fail_silently=True,
            html_message=f"<p>{self.sample} person@example.com</p>",
        )
        rendered = " ".join(str(value) for value in captured.values())
        assert self.sample not in rendered
        assert "shortsecret" not in rendered
        assert "person@example.com" not in rendered
        assert "app.example.com" not in rendered

    def test_emit_sanitizes_the_request_before_the_reporter(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: dict[str, object] = {}

        def fake_emit(self, record):
            seen["GET"] = dict(record.request.GET)
            seen["POST"] = dict(record.request.POST)
            seen["QUERY_STRING"] = record.request.META["QUERY_STRING"]
            seen["path_info"] = record.request.path_info

        monkeypatch.setattr(AdminEmailHandler, "emit", fake_emit)
        handler = object.__new__(facade.RedactingAdminEmailHandler)
        request = types.SimpleNamespace(
            GET={"token": "shortsecret"},
            POST={"email": "person@example.com"},
            META={
                "QUERY_STRING": "token=shortsecret",
                "PATH_INFO": f"/reset/key/{self.sample}/",
                "HTTP_REFERER": "https://app.example.com/?token=shortsecret",
            },
            COOKIES={},
            FILES={},
            path="/",
            path_info=f"/reset/key/{self.sample}/",
        )
        record = logging.LogRecord(
            "django.request", logging.ERROR, __file__, 1, "error", (), None
        )
        record.request = request
        handler.emit(record)

        assert seen["GET"] == {"token": "<redacted>"}
        assert seen["POST"] == {"email": "<redacted>"}
        assert seen["QUERY_STRING"] == "<redacted>"
        assert self.sample not in str(seen["path_info"])
        assert record.request is request

    def test_emit_sends_redacted_mail_end_to_end(self) -> None:
        """The real handler and reporter emit no secret in text or HTML mail."""
        root = Path(__file__).parents[2]
        script = textwrap.dedent(
            """
                import logging
                import types

                from django.conf import settings

                settings.configure(
                    DEBUG=False,
                    SECRET_KEY="test-secret",
                    ALLOWED_HOSTS=["testserver"],
                    ADMINS=[("Admin", "admin@example.com")],
                    DEFAULT_FROM_EMAIL="root@example.com",
                    SERVER_EMAIL="root@example.com",
                    EMAIL_BACKEND=(
                        "django.core.mail.backends.locmem.EmailBackend"
                    ),
                )

                import django

                django.setup()

                from django.core import mail
                from django.test import RequestFactory

                from quickscale_core.runtime.settings import (
                    JsonFormatter,
                    RedactingAdminEmailHandler,
                    RedactionFilter,
                )

                handler = RedactingAdminEmailHandler()
                handler.include_html = True
                handler.addFilter(RedactionFilter())
                handler.setFormatter(JsonFormatter())
                request = RequestFactory().get("/reset/?token=shortsecret")
                request.resolver_match = types.SimpleNamespace(
                    _func_path="tests.view"
                )
                sample = "__SAMPLE__"
                record = logging.LogRecord(
                    "django.request",
                    logging.ERROR,
                    "test",
                    1,
                    f"error /reset/key/{sample}/ for person@example.com",
                    (),
                    None,
                )
                record.request = request
                handler.handle(record)

                assert len(mail.outbox) == 1, mail.outbox
                body = mail.outbox[0].body
                html = mail.outbox[0].alternatives[0][0]
                for text in (body, html):
                    assert "shortsecret" not in text, text
                    assert sample not in text, text
                    assert "person@example.com" not in text, text
                """
        ).replace("__SAMPLE__", self.sample)
        env = dict(os.environ)
        env.pop("DJANGO_SETTINGS_MODULE", None)
        core_src = str(root / "quickscale_core" / "src")
        env["PYTHONPATH"] = os.pathsep.join(
            [core_src, env.get("PYTHONPATH", "")]
        ).rstrip(os.pathsep)
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    @pytest.mark.parametrize(
        ("backend", "sends"),
        [
            ("django.core.mail.backends.console.EmailBackend", False),
            ("django.core.mail.backends.locmem.EmailBackend", True),
            ("anymail.backends.resend.EmailBackend", True),
        ],
    )
    def test_emit_skips_only_the_console_backend(
        self, monkeypatch: pytest.MonkeyPatch, backend: str, sends: bool
    ) -> None:
        """A console 'mail' would print the whole error report to stdout."""
        calls: list[logging.LogRecord] = []
        monkeypatch.setattr(
            AdminEmailHandler,
            "emit",
            lambda self, record: calls.append(record),
        )
        handler = object.__new__(facade.RedactingAdminEmailHandler)
        handler.email_backend = backend
        record = logging.LogRecord(
            "django.request", logging.ERROR, __file__, 1, "error", (), None
        )
        handler.emit(record)
        assert calls == ([record] if sends else [])

    def test_console_backend_prints_no_error_report_end_to_end(self) -> None:
        """Under the console backend a request error writes nothing to stdout."""
        root = Path(__file__).parents[2]
        script = textwrap.dedent(
            """
                import logging
                import types

                from django.conf import settings

                settings.configure(
                    DEBUG=False,
                    SECRET_KEY="test-secret",
                    ALLOWED_HOSTS=["testserver"],
                    ADMINS=[("Admin", "admin@example.com")],
                    DEFAULT_FROM_EMAIL="root@example.com",
                    SERVER_EMAIL="root@example.com",
                    EMAIL_BACKEND=(
                        "django.core.mail.backends.console.EmailBackend"
                    ),
                )

                import django

                django.setup()

                from django.test import RequestFactory

                from quickscale_core.runtime.settings import (
                    RedactingAdminEmailHandler,
                )

                handler = RedactingAdminEmailHandler()
                handler.include_html = True
                request = RequestFactory().get("/admin/")
                request.resolver_match = types.SimpleNamespace(
                    _func_path="tests.view"
                )
                try:
                    raise RuntimeError("boom")
                except RuntimeError:
                    import sys

                    exc_info = sys.exc_info()
                record = logging.LogRecord(
                    "django.request",
                    logging.ERROR,
                    "test",
                    1,
                    "Internal Server Error: /admin/",
                    (),
                    exc_info,
                )
                record.request = request
                handler.handle(record)
                """
        )
        env = dict(os.environ)
        env.pop("DJANGO_SETTINGS_MODULE", None)
        core_src = str(root / "quickscale_core" / "src")
        env["PYTHONPATH"] = os.pathsep.join(
            [core_src, env.get("PYTHONPATH", "")]
        ).rstrip(os.pathsep)
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert result.stdout == "", result.stdout


class TestSecretKeyGuard:
    """The production SECRET_KEY guard rejects blank and shipped values."""

    def test_accepts_a_real_secret(self) -> None:
        assert facade.require_production_secret_key("  real-secret  ") == "real-secret"

    @pytest.mark.parametrize(
        "value", ["", "   ", "django-insecure-change-this-in-production"]
    )
    def test_rejects_blank_and_shipped_placeholder(self, value: object) -> None:
        with pytest.raises(ValueError, match="SECRET_KEY must be set"):
            facade.require_production_secret_key(value)


class TestRuntimeDatabaseSelection:
    """The launcher command-mode selection keeps its fail-closed contract."""

    def test_privileged_command_selects_superuser_url(self) -> None:
        assert (
            facade.resolve_runtime_database_url(
                runtime_database_url="",
                database_url="postgresql://super:secret@db:5432/app",
                privileged_command="migrate",
            )
            == "postgresql://super:secret@db:5432/app"
        )

    def test_non_db_command_falls_back_to_dummy_url(self) -> None:
        assert (
            facade.resolve_runtime_database_url(
                runtime_database_url=None,
                database_url=None,
                non_db_command="collectstatic",
            )
            == facade.NON_DB_FALLBACK_DB_URL
        )

    def test_runtime_url_is_selected_for_serving(self) -> None:
        assert (
            facade.resolve_runtime_database_url(
                runtime_database_url="postgresql://runtime:secret@db:5432/app",
                database_url="postgresql://super:secret@db:5432/app",
            )
            == "postgresql://runtime:secret@db:5432/app"
        )

    def test_bypass_flag_is_refused_while_serving(self) -> None:
        with pytest.raises(
            ValueError,
            match="QS_ALLOW_BYPASSRLS=1 is not allowed while serving",
        ):
            facade.resolve_runtime_database_url(
                runtime_database_url="",
                database_url="postgresql://super:secret@db:5432/app",
                allow_bypass_rls=True,
            )

    def test_bypass_flag_is_refused_even_with_a_runtime_url(self) -> None:
        with pytest.raises(
            ValueError,
            match="QS_ALLOW_BYPASSRLS=1 is not allowed while serving",
        ):
            facade.resolve_runtime_database_url(
                runtime_database_url="postgresql://runtime:secret@db:5432/app",
                database_url="postgresql://super:secret@db:5432/app",
                allow_bypass_rls=True,
            )

    def test_privileged_command_ignores_the_bypass_flag(self) -> None:
        assert (
            facade.resolve_runtime_database_url(
                runtime_database_url="",
                database_url="postgresql://super:secret@db:5432/app",
                privileged_command="migrate",
                allow_bypass_rls=True,
            )
            == "postgresql://super:secret@db:5432/app"
        )

    def test_runtime_serving_fails_closed_without_runtime_url(self) -> None:
        with pytest.raises(ValueError, match="QS_RUNTIME_DB_URL is required"):
            facade.resolve_runtime_database_url(
                runtime_database_url=None,
                database_url="postgresql://super:secret@db:5432/app",
            )

    def test_command_modes_are_mutually_exclusive(self) -> None:
        with pytest.raises(ValueError, match="mutually exclusive"):
            facade.resolve_runtime_database_url(
                runtime_database_url="",
                database_url="postgresql://super:secret@db:5432/app",
                privileged_command="migrate",
                non_db_command="collectstatic",
            )

    @pytest.mark.parametrize(
        ("privileged_command", "non_db_command", "expected"),
        [
            ("dropdb", "", "Unknown QS_PRIVILEGED_COMMAND"),
            ("", "shell", "Unknown QS_NON_DB_COMMAND"),
        ],
    )
    def test_unknown_commands_fail_closed(
        self, privileged_command: str, non_db_command: str, expected: str
    ) -> None:
        with pytest.raises(ValueError, match=expected):
            facade.resolve_runtime_database_url(
                runtime_database_url="",
                database_url="postgresql://super:secret@db:5432/app",
                privileged_command=privileged_command,
                non_db_command=non_db_command,
            )

    def test_privileged_command_requires_blank_runtime_url(self) -> None:
        with pytest.raises(ValueError, match="must be explicitly blank"):
            facade.resolve_runtime_database_url(
                runtime_database_url="postgresql://runtime:secret@db:5432/app",
                database_url="postgresql://super:secret@db:5432/app",
                privileged_command="migrate",
            )

    def test_privileged_command_requires_superuser_url(self) -> None:
        with pytest.raises(ValueError, match="DATABASE_URL is required for privileged"):
            facade.resolve_runtime_database_url(
                runtime_database_url="",
                database_url=None,
                privileged_command="migrate",
            )

    def test_local_fallback_prefers_the_runtime_url(self) -> None:
        assert (
            facade.resolve_runtime_database_url(
                runtime_database_url="postgresql://runtime:secret@db:5432/app",
                database_url="postgresql://super:secret@db:5432/app",
                allow_database_url_fallback=True,
            )
            == "postgresql://runtime:secret@db:5432/app"
        )

    def test_local_fallback_uses_the_database_url(self) -> None:
        assert (
            facade.resolve_runtime_database_url(
                runtime_database_url=None,
                database_url="postgresql://super:secret@db:5432/app",
                allow_database_url_fallback=True,
            )
            == "postgresql://super:secret@db:5432/app"
        )

    def test_local_fallback_fails_closed_without_any_url(self) -> None:
        with pytest.raises(
            ValueError, match=r"DATABASE_URL \(or QS_RUNTIME_DB_URL\) is required"
        ):
            facade.resolve_runtime_database_url(
                runtime_database_url=None,
                database_url=None,
                allow_database_url_fallback=True,
            )

    def test_local_fallback_never_bridges_the_bypass_flag(self) -> None:
        with pytest.raises(
            ValueError,
            match="QS_ALLOW_BYPASSRLS=1 is not allowed while serving",
        ):
            facade.resolve_runtime_database_url(
                runtime_database_url="postgresql://runtime:secret@db:5432/app",
                database_url="postgresql://super:secret@db:5432/app",
                allow_bypass_rls=True,
                allow_database_url_fallback=True,
            )


class TestProcessServingClassification:
    """The media guard and the database selection share one mode decision."""

    @pytest.fixture(autouse=True)
    def _clear_command_modes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for name in (
            "QS_PRIVILEGED_COMMAND",
            "QS_NON_DB_COMMAND",
            "QS_ALLOW_BYPASSRLS",
        ):
            monkeypatch.delenv(name, raising=False)

    def test_an_ordinary_process_serves(self) -> None:
        assert facade.process_serves_requests() is True

    def test_a_privileged_command_never_serves(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")

        assert facade.process_serves_requests() is False

    def test_a_non_db_command_never_serves(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("QS_NON_DB_COMMAND", "collectstatic")

        assert facade.process_serves_requests() is False

    def test_the_bypass_flag_alone_is_still_a_serving_process(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("QS_ALLOW_BYPASSRLS", "1")

        assert facade.process_serves_requests() is True

    def test_an_unrecognised_privileged_command_is_still_a_bootstrap_mode(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The database resolver raises on the value; the guard stays non-serving."""
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "shell")

        assert facade.process_serves_requests() is False

    def test_a_non_db_command_stays_non_serving_with_the_bypass_flag(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("QS_NON_DB_COMMAND", "collectstatic")
        monkeypatch.setenv("QS_ALLOW_BYPASSRLS", "1")

        assert facade.process_serves_requests() is False

    def test_a_sanctioned_command_wins_over_the_bypass_flag(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")
        monkeypatch.setenv("QS_ALLOW_BYPASSRLS", "1")

        assert facade.process_serves_requests() is False
