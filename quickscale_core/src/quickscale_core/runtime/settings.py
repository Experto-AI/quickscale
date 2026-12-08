"""Versioned settings facade for generated QuickScale projects.

This module is the single declaration of the executable runtime contracts that
generated projects used to inline in their user-owned ``settings/base.py`` and
``settings/production.py`` files.  Generated settings import these symbols and
keep only their user configuration, so a contract fix ships through the
``quickscale-core`` lockstep pin instead of reaching only freshly generated
projects.

Public API:

* :class:`ClientIdentityMiddleware` and :class:`CorrelationIdMiddleware` — the
  generated project's first-position middleware.
* :func:`validated_proxy_settings`, :func:`num_proxies_for`, and
  :func:`secure_proxy_ssl_header` — the trusted-proxy client-IP derivation
  shared by the middleware, the canonical client-IP resolver, and DRF's
  ``NUM_PROXIES`` throttle path.
* :func:`compose_rest_framework` — the generated project's ``REST_FRAMEWORK``
  composition: the fail-closed defaults (the one QuickScale error handler, the
  one session authentication class, the authenticated-only permission class,
  the JSON-only renderer and parser, and the throttle classes and rates), the
  manifest-declared module throttle scopes, the module-contributed keys, and
  the proxy-derived ``NUM_PROXIES``.
* :func:`require_production_secret_key` — the production SECRET_KEY guard.
* :func:`require_production_media_backend` — the production media guard:
  serving refuses container-local ``FileSystemStorage`` unless a flag permits it.
* :func:`require_redis_cache_client` — the production Redis-cache client guard.
* :func:`database_cache_table_missing` — the database-cache readiness prerequisite.
* :data:`PRIVILEGED_COMMANDS` (also :data:`KNOWN_PRIVILEGED_COMMANDS`),
  :data:`KNOWN_NON_DB_COMMANDS`, :func:`resolve_runtime_database_url`, and
  :func:`process_serves_requests` — the launcher one-shot command-mode
  contract, the one privileged/runtime database selection (production and
  local development both call it), and the serving classification the media
  guard shares with it.  The privileged set and the mode classification are
  owned by :mod:`quickscale_core.runtime.privilege`.
* :class:`CorrelationIdFilter` and :class:`JsonFormatter` — the structured
  logging helpers that consume the correlation context variable.
* :func:`redact_sensitive_text` and :class:`RedactionFilter` — the single
  logging redaction policy: token-shaped path segments, query strings and email
  addresses never reach a handler or the JSON formatter.
* :class:`RedactingAdminEmailHandler` — Django's error-mail handler with that
  policy applied to the final subject, text body and HTML body; it sends
  nothing while the console mail backend is active.
* :func:`retired_env_var_replacements` and
  :func:`require_no_retired_env_vars` — the ENV rename map and the generated
  settings' refusal of a leftover ``QUICKSCALE_*`` or unprefixed ``RUNTIME_*``
  environment name, naming the replacement the module manifest declares where
  one exists and otherwise the ``QS_*`` rewrite.  The map itself is
  Django-free so the CLI deploy preflight can reuse the same refusal.
The import path ``quickscale_core.runtime.settings`` is public API; existing
projects adopt it through a declared contract step.
"""

from __future__ import annotations

import contextvars
import importlib.util
import json
import logging
import os
import re
import uuid
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils.log import AdminEmailHandler

from quickscale_core.runtime._env_retirement import (
    ImproperlyConfigured as _RetiredEnvironmentError,
)
from quickscale_core.runtime._env_retirement import (
    require_no_retired_env_vars as _require_no_retired_env_vars,
)
from quickscale_core.runtime._env_retirement import (
    retired_env_var_replacements as retired_env_var_replacements,
)
from quickscale_core.runtime._media_csp import media_csp_img_sources
from quickscale_core.runtime.cache import database_cache_table_missing
from quickscale_core.runtime.privilege import (
    PRIVILEGED_COMMANDS,
    bootstrap_command_selected,
)

__all__ = [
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
    "SHIPPED_INSECURE_DEFAULT",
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
]

# ── Retired environment names ────────────────────────────────────────
#
# The map and refusal live in a Django-free sibling module so the CLI's
# deploy preflight reuses them.  Generated settings load through this facade
# and expect Django's configuration error, so the one call a generated
# project makes is translated here.


def require_no_retired_env_vars(
    base_dir: str | os.PathLike[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> None:
    """Refuse every leftover retired QuickScale environment name.

    ``BASE_DIR`` lets the check read the configuration file
    ``python-decouple`` reads for the project; the process environment is
    always checked, and *environ* overrides it for a caller that holds a
    variable map instead (the CLI's Railway preflight).  The refusal names
    each replacement declared by the ENV rename map or a module manifest.
    """
    try:
        _require_no_retired_env_vars(base_dir, environ=environ)
    except _RetiredEnvironmentError as exc:
        raise ImproperlyConfigured(str(exc)) from exc


# ── Trusted-proxy client-IP resolution ───────────────────────────────
#
# ``USE_X_FORWARDED_FOR`` and ``TRUSTED_PROXY_COUNT`` are user configuration in
# the generated settings.  The derivation below is the contract: the client IP
# is extracted at position ``-TRUSTED_PROXY_COUNT`` (the Nth entry from the
# right) in the ``X-Forwarded-For`` chain, and every consumer observes the same
# fail-closed forwarding state.

_FORWARDED_FOR_META_KEY = "HTTP_X_FORWARDED_FOR"


def validated_proxy_settings() -> tuple[bool, int]:
    """Return the fail-loud trusted-proxy configuration."""
    try:
        use_xff = settings.USE_X_FORWARDED_FOR
    except AttributeError as exc:
        raise ImproperlyConfigured("USE_X_FORWARDED_FOR setting is required.") from exc
    if not isinstance(use_xff, bool):
        raise ImproperlyConfigured(
            f"USE_X_FORWARDED_FOR must be a bool, got {use_xff!r}"
        )

    try:
        proxy_count = settings.TRUSTED_PROXY_COUNT
    except AttributeError as exc:
        raise ImproperlyConfigured("TRUSTED_PROXY_COUNT setting is required.") from exc
    if isinstance(proxy_count, bool) or not isinstance(proxy_count, int):
        raise ImproperlyConfigured(
            f"TRUSTED_PROXY_COUNT must be a non-negative integer, got {proxy_count!r}"
        )
    if proxy_count < 0:
        raise ImproperlyConfigured(
            f"TRUSTED_PROXY_COUNT must be a non-negative integer, got {proxy_count}"
        )

    return use_xff, proxy_count


def num_proxies_for(use_x_forwarded_for: bool, trusted_proxy_count: int) -> int | None:
    """Return DRF's right-indexed ``NUM_PROXIES`` value for the trust state."""
    return trusted_proxy_count if use_x_forwarded_for else None


def secure_proxy_ssl_header(use_x_forwarded_for: bool) -> tuple[str, str] | None:
    """Trust ``X-Forwarded-Proto`` only while forwarding trust is enabled."""
    return ("HTTP_X_FORWARDED_PROTO", "https") if use_x_forwarded_for else None


def normalize_client_ip_headers(request: object) -> None:
    """Normalize XFF once so canonical and ordinary DRF consumers agree."""
    use_xff, proxy_count = validated_proxy_settings()
    request_meta = getattr(request, "META", {})
    forwarded_for = request_meta.get(_FORWARDED_FOR_META_KEY)

    if not use_xff or proxy_count == 0 or not isinstance(forwarded_for, str):
        request_meta.pop(_FORWARDED_FOR_META_KEY, None)
        return

    forwarded_hops = [hop.strip() for hop in forwarded_for.split(",") if hop.strip()]
    if len(forwarded_hops) < proxy_count:
        request_meta.pop(_FORWARDED_FOR_META_KEY, None)
        return

    request_meta[_FORWARDED_FOR_META_KEY] = ", ".join(forwarded_hops)


class ClientIdentityMiddleware:
    """Establish the generated project's shared fail-closed identity seam."""

    def __init__(self, get_response: object) -> None:
        self.get_response = get_response

    def __call__(self, request: object) -> object:
        normalize_client_ip_headers(request)
        return self.get_response(request)  # type: ignore[operator]


# ── DRF composition ──────────────────────────────────────────────────
#
# The generated project's ``settings/base.py`` delegates its
# ``REST_FRAMEWORK`` composition here, so the contract follows the versioned
# ``quickscale-core`` lockstep pin instead of living in the user-owned file.
# The merged declared throttle scopes (rule 32) and any module-contributed
# keys (rule 30) win over every default below.

_DEFAULT_DRF_EXCEPTION_HANDLER = "quickscale_core.runtime.conventions.exception_handler"
# The composed defaults make a module API accept and answer JSON only, so a
# caller cannot depend on one module rendering the browsable HTML API or
# accepting a form-encoded body.  A view that must read a raw body (a signed
# webhook) reads ``request.body`` and needs no parser; a view that accepts a
# file upload keeps its own multipart parser policy.
_DEFAULT_DRF_RENDERER_CLASSES = ["rest_framework.renderers.JSONRenderer"]
_DEFAULT_DRF_PARSER_CLASSES = ["rest_framework.parsers.JSONParser"]
_DEFAULT_DRF_AUTHENTICATION_CLASSES = [
    "quickscale_core.runtime.drf.QuickscaleSessionAuthentication",
]
_DEFAULT_DRF_PERMISSION_CLASSES = ["rest_framework.permissions.IsAuthenticated"]
_DEFAULT_DRF_THROTTLE_CLASSES = [
    "rest_framework.throttling.AnonRateThrottle",
    "rest_framework.throttling.UserRateThrottle",
    "quickscale_core.runtime.drf.QuickscaleScopedRateThrottle",
]
# Conservative default rates an operator raises for their traffic profile:
# above interactive use and legitimate polling, below a runaway or abusive
# client.  A module that ships a tighter scope declares it in its manifest's
# ``throttle_scopes`` projection and it merges in without losing these.
_DEFAULT_DRF_THROTTLE_RATES: dict[str, str] = {
    "anon": "1200/hour",
    "user": "3000/hour",
}


def compose_rest_framework(
    contributed: Mapping[str, object] | None = None,
    *,
    throttle_scopes: Mapping[str, str] | None = None,
    use_x_forwarded_for: bool,
    trusted_proxy_count: int,
) -> dict[str, object]:
    """Compose the generated project's ``REST_FRAMEWORK`` setting.

    ``throttle_scopes`` is the merged ``scope -> rate`` map every installed
    module declared in its manifest (rule 32), rendered into the managed
    wiring as ``MODULE_THROTTLE_SCOPES``.  ``contributed`` is the value the
    managed wiring merged into ``MODULE_SETTINGS['REST_FRAMEWORK']``, plus
    anything a directly adopted project passes; a key it sets wins.  Module
    wiring reaches this helper only after ``collect_wiring`` admits
    ``DEFAULT_THROTTLE_RATES`` (rule 30), so in a generated project the only
    module-contributed key is a rate; a directly adopted project that passes
    other keys still wins.  The
    fail-closed defaults — the one QuickScale error handler, the JSON-only
    renderer and parser, the one session authentication class, the
    authenticated-only permission class, the
    anon/user classes and core's one scoped throttle class, and the
    conservative anon/user rates — fill in only what a module left unset, so
    a project with no modules still fails closed.  ``NUM_PROXIES`` is derived from the trusted-proxy state, so
    DRF and the canonical client-IP resolver cannot disagree.

    The rates merge in one pinned order: the conservative ``anon``/``user``
    defaults first, then the manifest-declared module scopes, then whatever
    ``contributed`` sets, so a project that overrides a declared scope's rate
    itself still wins.
    """
    rest_framework: dict[str, object] = dict(contributed or {})

    rest_framework.setdefault("EXCEPTION_HANDLER", _DEFAULT_DRF_EXCEPTION_HANDLER)
    rest_framework.setdefault(
        "DEFAULT_RENDERER_CLASSES", list(_DEFAULT_DRF_RENDERER_CLASSES)
    )
    rest_framework.setdefault(
        "DEFAULT_PARSER_CLASSES", list(_DEFAULT_DRF_PARSER_CLASSES)
    )
    rest_framework.setdefault(
        "DEFAULT_AUTHENTICATION_CLASSES", list(_DEFAULT_DRF_AUTHENTICATION_CLASSES)
    )
    rest_framework.setdefault(
        "DEFAULT_PERMISSION_CLASSES", list(_DEFAULT_DRF_PERMISSION_CLASSES)
    )
    rest_framework.setdefault(
        "DEFAULT_THROTTLE_CLASSES", list(_DEFAULT_DRF_THROTTLE_CLASSES)
    )

    declared_rates = throttle_scopes if throttle_scopes is not None else {}
    if not isinstance(declared_rates, Mapping):
        raise TypeError(
            "REST_FRAMEWORK declared throttle scopes must be a mapping, "
            f"got {type(declared_rates).__name__}"
        )
    contributed_rates = rest_framework.get("DEFAULT_THROTTLE_RATES", {})
    if not isinstance(contributed_rates, Mapping):
        raise TypeError(
            "REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'] must be a mapping, "
            f"got {type(contributed_rates).__name__}"
        )
    rest_framework["DEFAULT_THROTTLE_RATES"] = {
        **_DEFAULT_DRF_THROTTLE_RATES,
        **declared_rates,
        **contributed_rates,
    }

    rest_framework["NUM_PROXIES"] = num_proxies_for(
        use_x_forwarded_for, trusted_proxy_count
    )
    return rest_framework


# ── Structured logging and correlation ID support ────────────────────


# Context variable that bridges the middleware correlation_id to the
# logging filter without coupling the filter to Django internals or
# requiring thread-local cleanup.
correlation_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "correlation_id", default=""
)

# Bounded shape for a client-supplied ``X-Request-ID``.  Trace ids built from
# these characters pass through unchanged; anything longer or outside the
# character class is replaced by a generated UUID, so one oversized header
# cannot multiply the request's log footprint by its record count.
_CORRELATION_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class CorrelationIdFilter(logging.Filter):
    """Add a ``correlation_id`` attribute to every log record.

    The middleware (:class:`CorrelationIdMiddleware`) stamps each request
    with a ``correlation_id`` (from the ``X-Request-ID`` header or a new
    UUID) and stores it in the ``correlation_id_var`` context variable.
    This filter reads that per-request value into the record so that
    formatters (including :class:`JsonFormatter`) can emit it.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = correlation_id_var.get()
        return True


# ── Log redaction policy ─────────────────────────────────────────────
#
# One policy for every generated log line: email addresses, URL query strings
# and token-shaped path segments are replaced before the record reaches a
# handler.  The client-report endpoint accepts an allowlisted payload and
# applies the same path/token rules to it, so the report and the JSON formatter
# share one redaction policy rather than two conventions.

REDACTED = "<redacted>"
REDACTED_EMAIL = "<email>"

_EMAIL_ADDRESS_PATTERN = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_URL_PATTERN = re.compile(r"https?://[^\s<>\"']+")
_PATH_CHARS = r"[A-Za-z0-9_.~%\-@+]"
_PATH_PATTERN = re.compile(
    rf"(?<![\w])/{_PATH_CHARS}*(?:/{_PATH_CHARS}*)*(?:\?[^\s<>\"']*)?"
)
_TOKEN_SEGMENT_PATTERN = re.compile(r"[A-Za-z0-9_~\-]{20,}")
#: The lowercase hyphenated UUID is the shipped route form; compact and
#: uppercase UUIDs are broader coverage, and a UUID is a token even when
#: every hex character is one class.
_UUID_PATTERN = re.compile(
    r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|[0-9a-fA-F]{32}"
)


def _is_token_segment(segment: str) -> bool:
    """Return whether one path segment looks like a bearer/confirmation token."""
    return _UUID_PATTERN.fullmatch(segment) is not None or (
        _TOKEN_SEGMENT_PATTERN.fullmatch(segment) is not None
        and any(character.isdigit() for character in segment)
        and any(character.isalpha() for character in segment)
    )


def _redact_segment(segment: str) -> str:
    if _is_token_segment(segment):
        return REDACTED
    redacted = _EMAIL_ADDRESS_PATTERN.sub(REDACTED_EMAIL, segment)
    return _TOKEN_SEGMENT_PATTERN.sub(
        lambda match: REDACTED if _is_token_segment(match.group(0)) else match.group(0),
        redacted,
    )


def _redact_path(path: str) -> str:
    return "/".join(_redact_segment(segment) for segment in path.split("/"))


def _redact_url(match: re.Match[str]) -> str:
    try:
        url = urlsplit(match.group(0))
    except ValueError:
        return REDACTED
    query = f"?{REDACTED}" if url.query else ""
    return f"{_redact_path(url.path)}{query}"


def _redact_bare_path(match: re.Match[str]) -> str:
    value = match.group(0)
    path, separator, query = value.partition("?")
    redacted_path = _redact_path(path)
    if separator and query:
        return f"{redacted_path}?{REDACTED}"
    return redacted_path if redacted_path != path else value


def redact_sensitive_text(text: str) -> str:
    """Redact email and token shapes from free-form log text.

    Email addresses become ``<email>``.  A URL or bare path becomes its
    token-stripped path — scheme, host, fragment and every token-shaped path
    segment are removed — and a query string becomes ``?<redacted>``.  A
    confirmation or invitation link therefore never reaches a log destination.
    The function is idempotent: redacted markers match no rule.
    """
    redacted = _URL_PATTERN.sub(_redact_url, text)
    redacted = _PATH_PATTERN.sub(_redact_bare_path, redacted)
    redacted = _EMAIL_ADDRESS_PATTERN.sub(REDACTED_EMAIL, redacted)
    return _TOKEN_SEGMENT_PATTERN.sub(
        lambda match: REDACTED if _is_token_segment(match.group(0)) else match.group(0),
        redacted,
    )


class RedactionFilter(logging.Filter):
    """Redact token and email shapes from every record before formatting."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = redact_sensitive_text(message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


_META_REDACTED_KEYS = frozenset(
    {"HTTP_AUTHORIZATION", "HTTP_COOKIE", "QUERY_STRING", "RAW_URI", "REQUEST_URI"}
)


class _RedactedRequest:
    """A redacted view of the request Django's exception reporter renders.

    The reporter renders ``GET``, ``POST`` and ``META`` values after formatting
    the record, so a filter cannot reach them.  This proxy redacts every query,
    body value, raw query metadata and the request path; the path accessors
    keep Django's ``force_append_slash`` parameter but return the redacted path.
    """

    def __init__(self, request: Any) -> None:
        self._request = request
        self.GET = {key: REDACTED for key in getattr(request, "GET", {})}
        self.POST = {key: REDACTED for key in getattr(request, "POST", {})}
        self.META = {
            key: (
                REDACTED
                if key in _META_REDACTED_KEYS
                else redact_sensitive_text(str(value))
            )
            for key, value in getattr(request, "META", {}).items()
        }
        self.COOKIES = getattr(request, "COOKIES", {})
        self.FILES = getattr(request, "FILES", {})
        self.path = redact_sensitive_text(str(getattr(request, "path", "")))
        self.path_info = redact_sensitive_text(str(getattr(request, "path_info", "")))

    def get_full_path(self, force_append_slash: bool = False) -> str:
        del force_append_slash
        return self.path

    def get_full_path_info(self, force_append_slash: bool = False) -> str:
        del force_append_slash
        return self.path_info

    def __getattr__(self, name: str) -> Any:
        return getattr(self._request, name)


_CONSOLE_EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"


class RedactingAdminEmailHandler(AdminEmailHandler):
    """Error-mail handler applying the redaction policy to the final report.

    :class:`django.utils.log.AdminEmailHandler` appends the exception
    reporter's own traceback text and HTML after formatting the record, so a
    filter on the record cannot reach that content.  This handler hands the
    reporter a :class:`_RedactedRequest` and redacts the final subject, text
    body and HTML body before Django passes them to the mail backend.

    When the mail backend is Django's console backend (a project without live
    email delivery configured), the handler sends nothing: the console
    handler already logged the error and its traceback as one line, and the
    console "mail" would print the full multi-hundred-line error report to
    stdout, where a burst of errors exceeds a platform log-rate limit (Railway
    drops lines above 500 per second) and buries the useful line.
    """

    def _sends_to_console(self) -> bool:
        """Return whether this handler's mail would go to the console backend."""
        from django.conf import settings

        backend = getattr(self, "email_backend", None)
        if not backend and settings.configured:
            backend = getattr(settings, "EMAIL_BACKEND", None)
        return backend == _CONSOLE_EMAIL_BACKEND

    def emit(self, record: logging.LogRecord) -> None:
        if self._sends_to_console():
            return
        request = getattr(record, "request", None)
        if request is None:
            super().emit(record)
            return
        setattr(record, "request", _RedactedRequest(request))
        try:
            super().emit(record)
        finally:
            setattr(record, "request", request)

    def send_mail(self, subject: Any, message: Any, *args: Any, **kwargs: Any) -> None:
        html_message = kwargs.get("html_message")
        if isinstance(html_message, str):
            kwargs["html_message"] = redact_sensitive_text(html_message)
        super().send_mail(
            redact_sensitive_text(str(subject)),
            redact_sensitive_text(str(message)),
            *args,
            **kwargs,
        )


class JsonFormatter(logging.Formatter):
    """JSON log formatter with the shared redaction policy.

    Renders every log line as a single JSON object with ``timestamp``,
    ``level``, ``logger``, ``module``, ``message``, and
    ``correlation_id`` keys.  Exception tracebacks are included under an
    ``exception`` key when present.  Both the message and the traceback pass
    through :func:`redact_sensitive_text`, so a handler without
    :class:`RedactionFilter` still cannot emit a token, query string or email
    address.
    """

    def format(self, record: logging.LogRecord) -> str:
        log_data: dict[str, object] = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "module": record.module,
            "message": redact_sensitive_text(record.getMessage()),
            "correlation_id": getattr(record, "correlation_id", ""),
        }
        if record.exc_info and record.exc_info[0]:
            log_data["exception"] = redact_sensitive_text(
                self.formatException(record.exc_info)
            )
        return json.dumps(log_data, default=str)


class CorrelationIdMiddleware:
    """Ensure every request carries a traceable ``correlation_id``.

    Reads the ``X-Request-ID`` header when it matches
    ``_CORRELATION_ID_PATTERN`` (at most 64 characters drawn from
    ``[A-Za-z0-9._-]``), allowing front-end proxies or clients to propagate
    an existing ID.  Any other value — absent, oversized, or carrying
    characters outside that class — is discarded and a fresh UUID is
    generated instead, so client input cannot inflate the size of every log
    line the request emits.  The ID is exposed on ``request.correlation_id``
    and set as the ``X-Request-ID`` response header so downstream consumers
    can correlate requests end-to-end.
    """

    def __init__(self, get_response: object) -> None:
        self.get_response = get_response

    def __call__(self, request: object) -> object:
        client_request_id = getattr(request, "META", {}).get("HTTP_X_REQUEST_ID")
        if isinstance(client_request_id, str) and _CORRELATION_ID_PATTERN.fullmatch(
            client_request_id
        ):
            correlation_id = client_request_id
        else:
            correlation_id = str(uuid.uuid4())
        request.correlation_id = correlation_id  # type: ignore[attr-defined]
        correlation_id_var.set(correlation_id)
        response = self.get_response(request)  # type: ignore[operator]
        response["X-Request-ID"] = correlation_id
        return response


# ── Production SECRET_KEY guard ──────────────────────────────────────

# The deliberately insecure value the generator ships until the operator
# sets a real SECRET_KEY; named as a shipped default, not a credential.
SHIPPED_INSECURE_DEFAULT = "django-insecure-change-this-in-production"


def require_production_secret_key(secret_key: object) -> str:
    """Reject blank or shipped placeholder SECRET_KEY values in production."""
    normalized_secret_key = str(secret_key).strip()
    if not normalized_secret_key or normalized_secret_key == SHIPPED_INSECURE_DEFAULT:
        raise ValueError(
            "SECRET_KEY must be set to a non-empty, non-default value in "
            "production. Generate one with: "
            "python -c 'from django.core.management.utils import "
            "get_random_secret_key; print(get_random_secret_key())'"
        )
    return normalized_secret_key


# ── Production media backend guard ───────────────────────────────────


def process_serves_requests() -> bool:
    """Return whether this process serves traffic rather than bootstrapping.

    The media-durability guard and the database selection share the one
    privilege owner: a present privileged-command or non-database bootstrap
    selector means the process is a bootstrap command, so it never serves
    requests.
    """
    return not bootstrap_command_selected()


def require_production_media_backend(
    storage_backends: Mapping[str, object],
    *,
    allow_local_media: bool,
    serving: bool,
) -> None:
    """Reject container-local media while a production process serves traffic.

    ``docker-compose.yml`` is a local development stack; production serving
    must write uploads to durable object storage. The configured backend is
    resolved to a class, so a project subclass of ``FileSystemStorage`` is
    refused as well. Bootstrap command modes (migrations, ``collectstatic``)
    never serve requests and pass ``serving=False``.
    """
    if not serving or allow_local_media:
        return

    default_storage = storage_backends.get("default")
    backend = (
        default_storage.get("BACKEND") if isinstance(default_storage, Mapping) else None
    )
    if not backend:
        raise ImproperlyConfigured(
            "STORAGES['default'] must declare a BACKEND while serving production "
            "traffic."
        )

    from django.core.files.storage import FileSystemStorage
    from django.utils.module_loading import import_string

    try:
        backend_class = import_string(backend) if isinstance(backend, str) else backend
    except ImportError as exc:
        raise ImproperlyConfigured(
            f"STORAGES['default'] names an unimportable backend {backend!r}: {exc}"
        ) from exc

    if isinstance(backend_class, type) and issubclass(backend_class, FileSystemStorage):
        raise ImproperlyConfigured(
            "Production serving refuses django.core.files.storage.FileSystemStorage: "
            "container-local media is lost on every redeploy. Configure the storage "
            "module (S3) in quickscale.yml, or set QS_ALLOW_LOCAL_MEDIA=1 "
            "only for a development or test deployment that accepts the loss."
        )


# ── Production Redis-cache client guard ──────────────────────────────


def require_redis_cache_client(redis_url: str | None) -> None:
    """Reject a Redis cache selection whose client is not installed.

    Django's ``RedisCache`` backend imports the ``redis`` package on first
    use.  Generated projects declare that client, but a partially installed
    or hand-edited environment can still reach serving with it absent; every
    throttled request would then fail instead of the deployment failing at
    configuration time.
    """
    if not redis_url:
        return
    if importlib.util.find_spec("redis") is None:
        raise ImproperlyConfigured(
            "REDIS_URL is set, so production settings select Django's "
            "RedisCache, but the 'redis' package is not installed. Install "
            "the project dependencies (poetry install) or unset REDIS_URL to "
            "use the database-backed cache."
        )


# ── Launcher one-shot command-mode contract ──────────────────────────

#: Backward-compatible name for the one privileged-command set owned by
#: :mod:`quickscale_core.runtime.privilege`.
KNOWN_PRIVILEGED_COMMANDS = PRIVILEGED_COMMANDS
KNOWN_NON_DB_COMMANDS = frozenset({"collectstatic", "compilemessages"})
NON_DB_FALLBACK_DB_URL = "postgresql://dummy:dummy@localhost:5432/dummy"


def resolve_runtime_database_url(
    *,
    runtime_database_url: str | None,
    database_url: str | None,
    privileged_command: str = "",
    non_db_command: str = "",
    allow_bypass_rls: bool = False,
    allow_database_url_fallback: bool = False,
) -> str:
    """Select the database URL for the active launcher command mode.

    This is the one selection both generated settings modules call:
    production passes every command-mode input and fails closed while serving,
    and local development passes the two connection URLs with
    ``allow_database_url_fallback=True`` so a plain non-Docker checkout keeps
    its documented ``DATABASE_URL`` fallback.  ``QS_PRIVILEGED_COMMAND`` and
    ``QS_NON_DB_COMMAND`` are mutually exclusive; a privileged command
    requires an explicitly blank ``QS_RUNTIME_DB_URL`` and a superuser
    ``DATABASE_URL``; a non-DB bootstrap command may run without a database;
    runtime serving requires ``QS_RUNTIME_DB_URL`` and refuses
    ``QS_ALLOW_BYPASSRLS=1``.  The bypass flag stays a non-serving
    development and test allowance; it never bridges a serving process to the
    privileged role.
    """
    if privileged_command and non_db_command:
        raise ValueError(
            "Both QS_PRIVILEGED_COMMAND and QS_NON_DB_COMMAND "
            "are set. These modes are mutually exclusive. "
            "Set only one command-mode variable at a time."
        )

    if privileged_command:
        # Privileged DB command: validate and require superuser DATABASE_URL
        if privileged_command not in PRIVILEGED_COMMANDS:
            raise ValueError(
                f"Unknown QS_PRIVILEGED_COMMAND value {privileged_command!r}. "
                f"Supported values: {', '.join(sorted(PRIVILEGED_COMMANDS))}."
            )
        if runtime_database_url is None or runtime_database_url != "":
            raise ValueError(
                "QS_RUNTIME_DB_URL must be explicitly blank when "
                "QS_PRIVILEGED_COMMAND is set. "
                'Set QS_RUNTIME_DB_URL="" alongside the privileged command.'
            )
        if not database_url:
            raise ValueError(
                "DATABASE_URL is required for privileged database commands. "
                "Set DATABASE_URL to the superuser connection string."
            )
        return database_url

    if non_db_command:
        # Non-DB bootstrap command: validate, provide dummy URL if needed
        if non_db_command not in KNOWN_NON_DB_COMMANDS:
            raise ValueError(
                f"Unknown QS_NON_DB_COMMAND value {non_db_command!r}. "
                f"Supported values: {', '.join(sorted(KNOWN_NON_DB_COMMANDS))}."
            )
        return database_url or NON_DB_FALLBACK_DB_URL

    if allow_bypass_rls:
        # Serving never bridges to the privileged role: the flag is a
        # non-serving development and test allowance only.
        raise ValueError(
            "QS_ALLOW_BYPASSRLS=1 is not allowed while serving. "
            "Production serving requires QS_RUNTIME_DB_URL with the "
            "restricted NOSUPERUSER/NOBYPASSRLS runtime role connection string. "
            "Keep the bypass escape hatch for non-serving development and test "
            "commands only."
        )

    if runtime_database_url:
        return runtime_database_url

    if allow_database_url_fallback:
        # Local development: prefer the restricted role, but a plain checkout
        # that provisions no runtime role keeps working on DATABASE_URL.
        if database_url:
            return database_url
        raise ValueError(
            "DATABASE_URL (or QS_RUNTIME_DB_URL) is required in local settings. "
            "Set DATABASE_URL in your .env file before running manage.py commands."
        )

    # Runtime serving: fail closed — QS_RUNTIME_DB_URL is required
    raise ValueError(
        "QS_RUNTIME_DB_URL is required for runtime serving. "
        "The restricted NOSUPERUSER/NOBYPASSRLS database role connection "
        "string must be provided when serving requests. "
        "Set QS_RUNTIME_DB_URL in your environment to the runtime role's "
        "PostgreSQL connection string. "
        "For privileged commands, the pre-deploy bootstrap (predeploy.sh) "
        "sets QS_PRIVILEGED_COMMAND and clears "
        "QS_RUNTIME_DB_URL so the superuser DATABASE_URL is used instead."
    )
