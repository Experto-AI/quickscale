"""Contract tests for the canonical site origin and www redirect.

The optional ``QS_SITE_BASE_URL`` origin is validated by
``site_base_url`` in the runtime settings facade, joined into public URLs
by ``absolute_public_url`` from ``quickscale_core.runtime``, and enforced
by ``CanonicalHostMiddleware`` after ``SecurityMiddleware``. An empty
setting changes nothing.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import traceback
import types
from collections.abc import Callable, Iterator
from pathlib import Path
from urllib.parse import urlsplit

import django
import pytest
import yaml
from django.conf import settings as django_settings
from django.core.exceptions import DisallowedHost, ImproperlyConfigured
from django.http import HttpResponse
from django.test import Client, RequestFactory, override_settings
from django.urls import path

from quickscale_core.contracts._adoption_package_call import package_call_problem
from quickscale_core.contracts.adoption_checks import (
    CHECK_FAILED,
    CHECK_PASSED,
    check_contract_content,
)
from quickscale_core.manifest import load_project_contract_vintage
from quickscale_core.runtime import absolute_public_url
from quickscale_core.runtime import settings as facade
from quickscale_core.runtime._public_url import (
    CanonicalHostMiddleware,
    site_base_url,
)
from quickscale_core.runtime.env import SITE_BASE_URL_ENV_VAR

if not django_settings.configured:
    django_settings.configure(
        INSTALLED_APPS=[
            "django.contrib.contenttypes",
            "django.contrib.staticfiles",
        ],
        DATABASES={},
        SECRET_KEY="test-public-url",
        ALLOWED_HOSTS=["*"],
        USE_TZ=True,
    )
django.setup()


class RecordingConfig:
    """A ``python-decouple`` ``config`` stand-in recording each lookup."""

    def __init__(self, values: dict[str, object] | None = None) -> None:
        self.values = values or {}
        self.calls: list[tuple[str, object, Callable[[object], object] | None]] = []

    def __call__(
        self,
        key: str,
        default: object = None,
        cast: Callable[[object], object] | None = None,
    ) -> object:
        self.calls.append((key, default, cast))
        value = self.values.get(key, default)
        return cast(value) if cast is not None else value


class Downstream:
    """The downstream app double: records the call, answers 200."""

    def __init__(self) -> None:
        self.called = False

    def __call__(self, request: object) -> HttpResponse:
        self.called = True
        return HttpResponse("downstream")


@pytest.fixture
def downstream() -> Downstream:
    return Downstream()


@pytest.fixture(autouse=True)
def _allow_test_hosts() -> Iterator[None]:
    # Host validation is part of the behavior under test; tests that pin a
    # disallowed host override this inside their own override_settings.
    with override_settings(ALLOWED_HOSTS=["*"]):
        yield


def _request(
    factory: RequestFactory,
    target: str,
    host: str,
    method: str = "GET",
    **extra: object,
) -> object:
    builder = getattr(factory, method.lower())
    return builder(target, HTTP_HOST=host, secure=True, **extra)


# ---------------------------------------------------------------------------
# site_base_url: reading, normalization, refusal
# ---------------------------------------------------------------------------


def test_env_name_is_the_package_owned_qs_name() -> None:
    assert SITE_BASE_URL_ENV_VAR == "QS_SITE_BASE_URL"


@pytest.mark.parametrize(
    ("configured", "expected"),
    [
        ("", ""),
        ("https://example.com", "https://example.com"),
        ("https://example.com/", "https://example.com"),
        ("HTTPS://Example.COM:443/", "https://example.com"),
        ("http://example.com:80", "http://example.com"),
        ("http://example.com:8080/", "http://example.com:8080"),
        ("https://www.example.com", "https://www.example.com"),
        ("https://127.0.0.1:8000", "https://127.0.0.1:8000"),
        (" https://example.com ", "https://example.com"),
    ],
)
def test_site_base_url_normalizes_valid_origins(configured: str, expected: str) -> None:
    config = RecordingConfig({"QS_SITE_BASE_URL": configured})

    assert site_base_url(config) == expected
    assert config.calls == [("QS_SITE_BASE_URL", "", None)]


def test_site_base_url_keeps_the_caller_default() -> None:
    config = RecordingConfig()

    assert site_base_url(config, default="https://Example.com/") == (
        "https://example.com"
    )
    assert config.calls == [("QS_SITE_BASE_URL", "https://Example.com/", None)]


@pytest.mark.parametrize(
    "configured",
    [
        "example.com",
        "//example.com",
        "ftp://example.com",
        "https://example.com/path",
        "https://example.com//",
        "https://example.com?page=1",
        "https://example.com#fragment",
        "https://user@example.com",
        "https://user:secret@example.com",
        "https://example.com:0",
        "https://example.com:99999",
        "https://example.com:notaport",
        "https://exa mple.com",
        "https://exam_ple.com",
        "https://example..com",
        "https://example.com\\path",
        "https://",
    ],
)
def test_site_base_url_refuses_non_origins(configured: str) -> None:
    with pytest.raises(ImproperlyConfigured, match="QS_SITE_BASE_URL"):
        site_base_url(RecordingConfig({"QS_SITE_BASE_URL": configured}))


def test_site_base_url_refuses_a_non_string_value() -> None:
    with pytest.raises(ImproperlyConfigured, match="QS_SITE_BASE_URL"):
        site_base_url(RecordingConfig({"QS_SITE_BASE_URL": 42}))


def test_site_base_url_refusal_never_echoes_credentials() -> None:
    with pytest.raises(ImproperlyConfigured) as excinfo:
        site_base_url(
            RecordingConfig(
                {"QS_SITE_BASE_URL": "https://user:s3cr3t-value@example.com"}
            )
        )

    message = str(excinfo.value)
    assert "s3cr3t-value" not in message
    assert "https://user" not in message


def test_site_base_url_traceback_never_echoes_credentials() -> None:
    # A full-width colon before the port makes urlsplit raise with the raw
    # netloc in its message; the chained cause must not reach a traceback.
    # The value is built dynamically so this frame's own source line cannot
    # carry the assembled secret into the formatted output.
    secret = "s3cr3t" + "-value"
    configured = f"https://user:{secret}@example.com：8080"
    try:
        site_base_url(RecordingConfig({"QS_SITE_BASE_URL": configured}))
    except ImproperlyConfigured as exc:
        formatted = "".join(traceback.format_exception(exc))
    else:
        raise AssertionError("site_base_url accepted a credentialed origin")

    assert "QS_SITE_BASE_URL" in formatted
    assert secret not in formatted


def test_facade_exports_the_canonical_origin_surface() -> None:
    assert "site_base_url" in facade.__all__
    assert "CanonicalHostMiddleware" in facade.__all__
    assert facade.site_base_url is site_base_url
    assert facade.CanonicalHostMiddleware is CanonicalHostMiddleware


# ---------------------------------------------------------------------------
# absolute_public_url
# ---------------------------------------------------------------------------


@override_settings(QS_SITE_BASE_URL="https://example.com")
def test_absolute_public_url_joins_relative_locations_to_the_origin() -> None:
    assert (
        absolute_public_url("/blog/post/?page=2")
        == "https://example.com/blog/post/?page=2"
    )
    assert absolute_public_url("blog/post") == "https://example.com/blog/post"
    assert absolute_public_url("") == ""


@override_settings(QS_SITE_BASE_URL="https://example.com")
def test_absolute_public_url_leaves_absolute_urls_unchanged() -> None:
    assert (
        absolute_public_url("https://cdn.example.com/image.png")
        == "https://cdn.example.com/image.png"
    )
    assert (
        absolute_public_url("//cdn.example.com/image.png")
        == "//cdn.example.com/image.png"
    )
    assert absolute_public_url("mailto:a@example.com") == "mailto:a@example.com"


@override_settings(QS_SITE_BASE_URL="https://example.com")
def test_absolute_public_url_keeps_backslash_paths_on_the_origin() -> None:
    assert absolute_public_url("\\evil.example/x") == (
        "https://example.com/evil.example/x"
    )
    assert absolute_public_url("/\\evil.example/x") == (
        "https://example.com/evil.example/x"
    )


@override_settings(QS_SITE_BASE_URL="")
def test_absolute_public_url_uses_the_request_without_the_setting() -> None:
    request = RequestFactory().get("/current/", HTTP_HOST="testserver")

    assert absolute_public_url("/blog/", request) == "http://testserver/blog/"
    assert (
        absolute_public_url("https://cdn.example.com/a.png", request)
        == "https://cdn.example.com/a.png"
    )
    assert (
        absolute_public_url("//cdn.example.com/image.png", request)
        == "http://cdn.example.com/image.png"
    )
    assert absolute_public_url("", request) == "http://testserver/current/"
    assert absolute_public_url("/blog/") == "/blog/"
    assert absolute_public_url("") == ""


@override_settings(QS_SITE_BASE_URL="not an origin")
def test_absolute_public_url_refuses_an_invalid_setting() -> None:
    with pytest.raises(ImproperlyConfigured, match="QS_SITE_BASE_URL"):
        absolute_public_url("/blog/")


def test_absolute_public_url_refuses_a_non_string_location() -> None:
    with pytest.raises(TypeError):
        absolute_public_url(Path("/blog/"))  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# CanonicalHostMiddleware (direct calls)
# ---------------------------------------------------------------------------


@override_settings(QS_SITE_BASE_URL="https://example.com")
def test_middleware_redirects_www_to_the_bare_origin(
    downstream: Downstream,
) -> None:
    request = _request(RequestFactory(), "/blog/post/?page=2", "www.example.com")

    response = CanonicalHostMiddleware(downstream)(request)

    assert downstream.called is False
    assert response.status_code == 301
    assert response["Location"] == "https://example.com/blog/post/?page=2"
    assert response["Cache-Control"] == "max-age=3600"


@override_settings(QS_SITE_BASE_URL="https://example.com")
def test_middleware_ignores_host_case_and_port(downstream: Downstream) -> None:
    request = _request(RequestFactory(), "/x/", "WWW.Example.COM:8443")

    response = CanonicalHostMiddleware(downstream)(request)

    assert response.status_code == 301
    assert response["Location"] == "https://example.com/x/"


@override_settings(QS_SITE_BASE_URL="https://example.com")
def test_middleware_redirects_head_like_get(downstream: Downstream) -> None:
    request = _request(RequestFactory(), "/x/", "www.example.com", method="HEAD")

    response = CanonicalHostMiddleware(downstream)(request)

    assert response.status_code == 301
    assert response["Location"] == "https://example.com/x/"


@override_settings(QS_SITE_BASE_URL="https://www.example.com")
def test_middleware_redirects_the_bare_host_to_a_www_origin(
    downstream: Downstream,
) -> None:
    request = _request(RequestFactory(), "/x/", "example.com")

    response = CanonicalHostMiddleware(downstream)(request)

    assert response.status_code == 301
    assert response["Location"] == "https://www.example.com/x/"


@override_settings(QS_SITE_BASE_URL="https://example.com")
@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH"])
def test_middleware_passes_other_methods_through(
    downstream: Downstream, method: str
) -> None:
    request = _request(RequestFactory(), "/webhook/", "www.example.com", method=method)

    response = CanonicalHostMiddleware(downstream)(request)

    assert downstream.called is True
    assert response.status_code == 200


@override_settings(QS_SITE_BASE_URL="https://example.com")
@pytest.mark.parametrize(
    "host",
    [
        "example.com",
        "evil.example",
        "sub.example.com",
        "localhost",
        "127.0.0.1",
        "app.up.railway.app",
        "healthcheck.railway.app",
    ],
)
def test_middleware_passes_non_counterpart_hosts_through(
    downstream: Downstream, host: str
) -> None:
    request = _request(RequestFactory(), "/x/", host)

    response = CanonicalHostMiddleware(downstream)(request)

    assert downstream.called is True
    assert response.status_code == 200


@override_settings(QS_SITE_BASE_URL="https://127.0.0.1:8000")
def test_middleware_never_redirects_for_an_ip_origin(downstream: Downstream) -> None:
    request = _request(RequestFactory(), "/x/", "www.127.0.0.1")

    response = CanonicalHostMiddleware(downstream)(request)

    assert downstream.called is True
    assert response.status_code == 200


@override_settings(QS_SITE_BASE_URL="https://example.com")
@pytest.mark.parametrize("probe", ["/ready/", "/healthcheck/"])
def test_middleware_passes_probe_paths_on_the_counterpart(
    downstream: Downstream, probe: str
) -> None:
    request = _request(RequestFactory(), probe, "www.example.com")

    response = CanonicalHostMiddleware(downstream)(request)

    assert downstream.called is True
    assert response.status_code == 200


@override_settings(QS_SITE_BASE_URL="https://example.com")
@pytest.mark.parametrize(
    ("path_info", "expected_path"),
    [
        ("//evil.example/x", "//evil.example/x"),
        ("\\evil.example\\x", "/%5Cevil.example%5Cx"),
        ("/\\evil.example/x", "/%5Cevil.example/x"),
    ],
)
def test_middleware_never_builds_an_off_site_target(
    downstream: Downstream, path_info: str, expected_path: str
) -> None:
    request = _request(RequestFactory(), "/x/", "www.example.com")
    request.path_info = path_info  # type: ignore[attr-defined]
    request.path = path_info  # type: ignore[attr-defined]
    request.META["PATH_INFO"] = path_info  # type: ignore[attr-defined]

    response = CanonicalHostMiddleware(downstream)(request)

    assert response.status_code == 301
    assert urlsplit(response["Location"]).netloc == "example.com"
    assert response["Location"] == f"https://example.com{expected_path}"


@override_settings(QS_SITE_BASE_URL="https://example.com")
def test_middleware_preserves_encoded_path_delimiters(
    downstream: Downstream,
) -> None:
    request = _request(
        RequestFactory(),
        "/files/guide%3Fv2%23draft?lang=en",
        "www.example.com",
    )

    response = CanonicalHostMiddleware(downstream)(request)

    assert response.status_code == 301
    assert (
        response["Location"] == "https://example.com/files/guide%3Fv2%23draft?lang=en"
    )


@override_settings(QS_SITE_BASE_URL="https://example.com")
def test_middleware_preserves_a_duplicate_leading_slash_path(
    downstream: Downstream,
) -> None:
    # An encoded %2F after the leading slash decodes to a second slash in
    # path_info; the redirect keeps the path Django reports, on the
    # configured authority.
    request = _request(
        RequestFactory(),
        "/%2Fguides/start/?edition=2",
        "www.example.com",
    )

    response = CanonicalHostMiddleware(downstream)(request)

    assert response.status_code == 301
    assert response["Location"] == "https://example.com//guides/start/?edition=2"


@override_settings(QS_SITE_BASE_URL="")
def test_middleware_is_inert_without_the_setting(downstream: Downstream) -> None:
    request = _request(RequestFactory(), "/x/", "www.example.com")

    response = CanonicalHostMiddleware(downstream)(request)

    assert downstream.called is True
    assert response.status_code == 200


@override_settings(
    QS_SITE_BASE_URL="https://example.com", ALLOWED_HOSTS=["example.com"]
)
def test_middleware_raises_for_a_disallowed_host(downstream: Downstream) -> None:
    # Raising DisallowedHost is Django's existing 400 path; passing the
    # request downstream would let WhiteNoise serve it before validation.
    request = _request(RequestFactory(), "/x/", "evil.example")

    with pytest.raises(DisallowedHost):
        CanonicalHostMiddleware(downstream)(request)

    assert downstream.called is False


@override_settings(
    QS_SITE_BASE_URL="https://example.com", ALLOWED_HOSTS=["example.com"]
)
def test_middleware_raises_for_a_disallowed_www_counterpart(
    downstream: Downstream,
) -> None:
    request = _request(RequestFactory(), "/x/", "www.example.com")

    with pytest.raises(DisallowedHost):
        CanonicalHostMiddleware(downstream)(request)

    assert downstream.called is False


@override_settings(
    QS_SITE_BASE_URL="https://www.example.com", ALLOWED_HOSTS=["www.example.com"]
)
def test_middleware_raises_for_a_disallowed_bare_counterpart(
    downstream: Downstream,
) -> None:
    request = _request(RequestFactory(), "/x/", "example.com")

    with pytest.raises(DisallowedHost):
        CanonicalHostMiddleware(downstream)(request)

    assert downstream.called is False


@override_settings(QS_SITE_BASE_URL="not an origin")
def test_middleware_refuses_an_invalid_setting(downstream: Downstream) -> None:
    request = _request(RequestFactory(), "/x/", "www.example.com")

    with pytest.raises(ImproperlyConfigured, match="QS_SITE_BASE_URL"):
        CanonicalHostMiddleware(downstream)(request)


# ---------------------------------------------------------------------------
# The shipped chain: Security HSTS, static through WhiteNoise, probes, 400
# ---------------------------------------------------------------------------


@pytest.fixture
def chain_urls(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    module = types.ModuleType("canonical_chain_urls")
    module.urlpatterns = [  # type: ignore[attr-defined]
        path("", lambda request: HttpResponse("home")),
        path("ready/", lambda request: HttpResponse("ready")),
        path("healthcheck/", lambda request: HttpResponse("ok")),
    ]
    monkeypatch.setitem(sys.modules, "canonical_chain_urls", module)
    return "canonical_chain_urls"


def _chain_client() -> Client:
    return Client(raise_request_exception=False)


@override_settings(
    QS_SITE_BASE_URL="https://example.com",
    ALLOWED_HOSTS=["example.com", "www.example.com", "testserver"],
    MIDDLEWARE=[
        "django.middleware.security.SecurityMiddleware",
        "quickscale_core.runtime.settings.CanonicalHostMiddleware",
        "django.middleware.common.CommonMiddleware",
    ],
    ROOT_URLCONF="canonical_chain_urls",
    SECURE_SSL_REDIRECT=False,
    SECURE_HSTS_SECONDS=3600,
    SECURE_HSTS_INCLUDE_SUBDOMAINS=True,
    APPEND_SLASH=False,
)
def test_chain_redirect_carries_hsts_and_probes_pass(
    chain_urls: str,
) -> None:
    client = _chain_client()

    redirect = client.get("/", HTTP_HOST="www.example.com", secure=True)
    assert redirect.status_code == 301
    assert redirect["Location"] == "https://example.com/"
    assert "max-age=3600" in redirect["Strict-Transport-Security"]

    assert client.get("/", HTTP_HOST="example.com", secure=True).status_code == 200
    assert (
        client.get("/ready/", HTTP_HOST="www.example.com", secure=True).status_code
        == 200
    )
    assert (
        client.get(
            "/healthcheck/", HTTP_HOST="www.example.com", secure=True
        ).status_code
        == 200
    )

    # A host outside ALLOWED_HOSTS is refused by CanonicalHostMiddleware's
    # own DisallowedHost raise (Django's existing 400), not redirected.
    refused = client.get("/", HTTP_HOST="evil.example", secure=True)
    assert refused.status_code == 400


def test_chain_disallowed_counterpart_reaches_400_in_both_directions(
    chain_urls: str,
) -> None:
    middleware = [
        "django.middleware.security.SecurityMiddleware",
        "quickscale_core.runtime.settings.CanonicalHostMiddleware",
        "django.middleware.common.CommonMiddleware",
    ]
    with override_settings(
        QS_SITE_BASE_URL="https://example.com",
        ALLOWED_HOSTS=["example.com"],
        MIDDLEWARE=middleware,
        ROOT_URLCONF="canonical_chain_urls",
        SECURE_SSL_REDIRECT=False,
        APPEND_SLASH=False,
    ):
        client = _chain_client()
        refused = client.get("/", HTTP_HOST="www.example.com", secure=True)
        assert refused.status_code == 400
        assert client.get("/", HTTP_HOST="example.com", secure=True).status_code == 200

    with override_settings(
        QS_SITE_BASE_URL="https://www.example.com",
        ALLOWED_HOSTS=["www.example.com"],
        MIDDLEWARE=middleware,
        ROOT_URLCONF="canonical_chain_urls",
        SECURE_SSL_REDIRECT=False,
        APPEND_SLASH=False,
    ):
        client = _chain_client()
        refused = client.get("/", HTTP_HOST="example.com", secure=True)
        assert refused.status_code == 400
        assert (
            client.get("/", HTTP_HOST="www.example.com", secure=True).status_code == 200
        )

    with override_settings(
        QS_SITE_BASE_URL="https://www.example.com",
        ALLOWED_HOSTS=["example.com", "www.example.com"],
        MIDDLEWARE=middleware,
        ROOT_URLCONF="canonical_chain_urls",
        SECURE_SSL_REDIRECT=False,
        APPEND_SLASH=False,
    ):
        client = _chain_client()
        redirected = client.get("/", HTTP_HOST="example.com", secure=True)
        assert redirected.status_code == 301
        assert redirected["Location"] == "https://www.example.com/"


def test_chain_serves_static_on_the_canonical_host_only(tmp_path: Path) -> None:
    """WhiteNoise serves on the canonical host only, in isolated settings.

    The subprocess carries its own Django configuration with the staticfiles
    app installed, so the control cannot skip based on which test module
    configured Django first in the suite process.
    """
    pytest.importorskip("whitenoise")
    (tmp_path / "hello.txt").write_text("static-body", encoding="utf-8")
    script = textwrap.dedent(
        """
        import os
        import sys
        import types

        from django.conf import settings as django_settings

        urls_module = types.ModuleType("chain_static_urls")
        from django.http import HttpResponse
        from django.urls import path

        urls_module.urlpatterns = [path("", lambda request: HttpResponse("home"))]
        sys.modules["chain_static_urls"] = urls_module
        django_settings.configure(
            INSTALLED_APPS=[
                "django.contrib.contenttypes",
                "django.contrib.auth",
                "django.contrib.sessions",
                "django.contrib.messages",
                "django.contrib.staticfiles",
                "django_htmx",
                "quickscale_ui",
            ],
            DATABASES={},
            SECRET_KEY="chain-static",
            USE_TZ=True,
            ALLOWED_HOSTS=["example.com", "www.example.com"],
            STATIC_ROOT=os.environ["QS_CHAIN_STATIC_ROOT"],
            STATIC_URL="/static/",
            QS_SITE_BASE_URL="https://example.com",
            SECURE_SSL_REDIRECT=False,
            APPEND_SLASH=False,
            SECURE_CSP={"default-src": ["'self'"]},
            WHITENOISE_USE_FINDERS=False,
            USE_X_FORWARDED_FOR=False,
            TRUSTED_PROXY_COUNT=0,
            # The generated project's middleware order, with the kit pair
            # that ``*KIT_MIDDLEWARE`` expands to in generated settings.
            MIDDLEWARE=[
                "quickscale_core.runtime.settings.ClientIdentityMiddleware",
                "quickscale_core.runtime.settings.CorrelationIdMiddleware",
                "django.middleware.security.SecurityMiddleware",
                "quickscale_core.runtime.settings.CanonicalHostMiddleware",
                "django.middleware.csp.ContentSecurityPolicyMiddleware",
                "whitenoise.middleware.WhiteNoiseMiddleware",
                "django.contrib.sessions.middleware.SessionMiddleware",
                "django.middleware.common.CommonMiddleware",
                "django.middleware.csrf.CsrfViewMiddleware",
                "django.contrib.auth.middleware.AuthenticationMiddleware",
                "django.contrib.messages.middleware.MessageMiddleware",
                "django_htmx.middleware.HtmxMiddleware",
                "quickscale_ui.middleware.QuickScaleHtmxMiddleware",
                "django.middleware.clickjacking.XFrameOptionsMiddleware",
            ],
            ROOT_URLCONF="chain_static_urls",
        )
        import django

        django.setup()
        from django.test import Client

        client = Client(raise_request_exception=False)
        served = client.get("/static/hello.txt", HTTP_HOST="example.com", secure=True)
        body = (
            b"".join(served.streaming_content)
            if hasattr(served, "streaming_content")
            else served.content
        )
        print("SERVED", served.status_code, body.decode())
        redirected = client.get(
            "/static/hello.txt", HTTP_HOST="www.example.com", secure=True
        )
        print("REDIRECTED", redirected.status_code, redirected["Location"])
        redirected_head = client.head(
            "/static/hello.txt", HTTP_HOST="www.example.com", secure=True
        )
        print("REDIRECTED_HEAD", redirected_head.status_code, redirected_head["Location"])
        redirected_page = client.get("/", HTTP_HOST="www.example.com", secure=True)
        print("PAGE_REDIRECTED", redirected_page.status_code, redirected_page["Location"])
        redirected_page_head = client.head("/", HTTP_HOST="www.example.com", secure=True)
        print(
            "PAGE_REDIRECTED_HEAD",
            redirected_page_head.status_code,
            redirected_page_head["Location"],
        )
        from django.test import override_settings as _override_settings

        with _override_settings(ALLOWED_HOSTS=["example.com"]):
            refused_client = Client(raise_request_exception=False)
            refused = refused_client.get(
                "/static/hello.txt", HTTP_HOST="www.example.com", secure=True
            )
            print("DISALLOWED_STATIC", refused.status_code)
            refused_page = refused_client.get(
                "/", HTTP_HOST="www.example.com", secure=True
            )
            print("DISALLOWED_PAGE", refused_page.status_code)
            refused_page_head = refused_client.head(
                "/", HTTP_HOST="www.example.com", secure=True
            )
            print("DISALLOWED_PAGE_HEAD", refused_page_head.status_code)
            refused_static_head = refused_client.head(
                "/static/hello.txt", HTTP_HOST="www.example.com", secure=True
            )
            print("DISALLOWED_STATIC_HEAD", refused_static_head.status_code)
        with _override_settings(
            QS_SITE_BASE_URL="https://www.example.com",
            ALLOWED_HOSTS=["example.com", "www.example.com"],
        ):
            reverse_client = Client(raise_request_exception=False)
            reverse = reverse_client.get(
                "/static/hello.txt", HTTP_HOST="example.com", secure=True
            )
            print("REVERSE_REDIRECTED", reverse.status_code, reverse["Location"])
            reverse_head = reverse_client.head(
                "/static/hello.txt", HTTP_HOST="example.com", secure=True
            )
            print(
                "REVERSE_REDIRECTED_HEAD",
                reverse_head.status_code,
                reverse_head["Location"],
            )
            reverse_page = reverse_client.get(
                "/", HTTP_HOST="example.com", secure=True
            )
            print(
                "REVERSE_PAGE_REDIRECTED",
                reverse_page.status_code,
                reverse_page["Location"],
            )
            reverse_page_head = reverse_client.head(
                "/", HTTP_HOST="example.com", secure=True
            )
            print(
                "REVERSE_PAGE_REDIRECTED_HEAD",
                reverse_page_head.status_code,
                reverse_page_head["Location"],
            )
        with _override_settings(
            QS_SITE_BASE_URL="https://www.example.com",
            ALLOWED_HOSTS=["www.example.com"],
        ):
            refused_client = Client(raise_request_exception=False)
            refused = refused_client.get(
                "/static/hello.txt", HTTP_HOST="example.com", secure=True
            )
            print("REVERSE_DISALLOWED_STATIC", refused.status_code)
            refused_page = refused_client.get(
                "/", HTTP_HOST="example.com", secure=True
            )
            print("REVERSE_DISALLOWED_PAGE", refused_page.status_code)
            refused_page_head = refused_client.head(
                "/", HTTP_HOST="example.com", secure=True
            )
            print("REVERSE_DISALLOWED_PAGE_HEAD", refused_page_head.status_code)
            refused_static_head = refused_client.head(
                "/static/hello.txt", HTTP_HOST="example.com", secure=True
            )
            print("REVERSE_DISALLOWED_STATIC_HEAD", refused_static_head.status_code)
        """
    )
    src_path = str(Path(__file__).resolve().parents[1] / "src")
    environment = {
        **os.environ,
        "QS_CHAIN_STATIC_ROOT": str(tmp_path),
        "PYTHONPATH": src_path
        + (
            os.pathsep + os.environ["PYTHONPATH"]
            if os.environ.get("PYTHONPATH")
            else ""
        ),
    }
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        env=environment,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    output_lines = result.stdout.splitlines()
    assert "SERVED 200 static-body" in output_lines
    assert "REDIRECTED 301 https://example.com/static/hello.txt" in output_lines
    assert "REDIRECTED_HEAD 301 https://example.com/static/hello.txt" in output_lines
    assert "PAGE_REDIRECTED 301 https://example.com/" in output_lines
    assert "PAGE_REDIRECTED_HEAD 301 https://example.com/" in output_lines
    assert "DISALLOWED_STATIC 400" in output_lines
    assert "DISALLOWED_STATIC_HEAD 400" in output_lines
    assert "DISALLOWED_PAGE 400" in output_lines
    assert "DISALLOWED_PAGE_HEAD 400" in output_lines
    assert (
        "REVERSE_REDIRECTED 301 https://www.example.com/static/hello.txt"
        in output_lines
    )
    assert (
        "REVERSE_REDIRECTED_HEAD 301 https://www.example.com/static/hello.txt"
        in output_lines
    )
    assert "REVERSE_PAGE_REDIRECTED 301 https://www.example.com/" in output_lines
    assert "REVERSE_PAGE_REDIRECTED_HEAD 301 https://www.example.com/" in output_lines
    assert "REVERSE_DISALLOWED_STATIC 400" in output_lines
    assert "REVERSE_DISALLOWED_STATIC_HEAD 400" in output_lines
    assert "REVERSE_DISALLOWED_PAGE 400" in output_lines
    assert "REVERSE_DISALLOWED_PAGE_HEAD 400" in output_lines


@override_settings(
    QS_SITE_BASE_URL="",
    ALLOWED_HOSTS=["example.com", "www.example.com", "testserver"],
    MIDDLEWARE=[
        "quickscale_core.runtime.settings.CanonicalHostMiddleware",
    ],
    ROOT_URLCONF="canonical_chain_urls",
    APPEND_SLASH=False,
)
def test_chain_without_the_setting_serves_every_host(chain_urls: str) -> None:
    client = _chain_client()

    assert client.get("/", HTTP_HOST="www.example.com").status_code == 200


# ---------------------------------------------------------------------------
# The shipped adoption step: pending on an older project, satisfied live
# ---------------------------------------------------------------------------


def _shipped_canonical_step() -> dict:
    declaration = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "quickscale_core"
        / "data"
        / "contract_steps"
        / "0.91.0.yml"
    )
    steps = yaml.safe_load(declaration.read_text(encoding="utf-8"))["steps"]
    matches = [s for s in steps if s["id"] == "canonical-site-origin-adoption"]
    assert len(matches) == 1
    return matches[0]


def test_shipped_adoption_step_declares_the_facade_call() -> None:
    step = _shipped_canonical_step()
    declaration = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "quickscale_core"
        / "data"
        / "contract_steps"
        / "0.91.0.yml"
    )
    orders = [
        s["order"]
        for s in yaml.safe_load(declaration.read_text(encoding="utf-8"))["steps"]
    ]

    assert step["order"] == max(orders) == 308
    assert step["class"] == "manual"
    assert step["structured_evidence"] is True
    assert step["minimum"] == "0.91.0"
    assert step["content_check"] == {
        "path": "{package}/settings/base.py",
        "package_call": "quickscale_core.runtime.settings.site_base_url",
    }
    adoption_text = "\n".join(step["adoption_steps"])
    assert "QS_SITE_BASE_URL = site_base_url(config)" in adoption_text
    assert '"quickscale_core.runtime.settings.CanonicalHostMiddleware"' in adoption_text
    assert '"django.middleware.security.SecurityMiddleware"' in adoption_text
    assert "ALLOWED_HOSTS" in adoption_text
    assert "webhook" in adoption_text
    assert "OAuth callback" in adoption_text
    assert "redirecting counterpart" in adoption_text
    assert (
        "both the configured origin hostname and its redirecting counterpart"
        in adoption_text
    )
    assert "HTTPS redirect" in adoption_text
    assert "{package}/views.py" in adoption_text
    assert 'absolute_public_url("/", self.request)' in adoption_text


def _loaded_canonical_step() -> object:
    declaration = load_project_contract_vintage()
    return next(
        step
        for step in declaration.steps
        if step.id == "canonical-site-origin-adoption"
    )


def _loaded_step_outcome(step: object, project_path: Path) -> str:
    results = check_contract_content(
        step,  # type: ignore[arg-type]
        project_path,
        package="example",
        installed_modules=(),
    )
    assert len(results) == 1
    return results[0].outcome


def test_adoption_step_is_pending_on_an_older_project(tmp_path: Path) -> None:
    """The loaded shipped step fails against a project without the live call."""
    target = tmp_path / "example" / "settings" / "base.py"
    target.parent.mkdir(parents=True)
    target.write_text("ALLOWED_HOSTS = []\n", encoding="utf-8")

    outcome = _loaded_step_outcome(_loaded_canonical_step(), tmp_path)

    assert outcome == CHECK_FAILED


def test_adoption_step_is_satisfied_by_the_live_call(tmp_path: Path) -> None:
    """The loaded shipped step verifies once the facade call is live."""
    target = tmp_path / "example" / "settings" / "base.py"
    target.parent.mkdir(parents=True)
    target.write_text(
        "from quickscale_core.runtime.settings import site_base_url\n"
        "QS_SITE_BASE_URL = site_base_url(config)\n",
        encoding="utf-8",
    )

    outcome = _loaded_step_outcome(_loaded_canonical_step(), tmp_path)

    assert outcome == CHECK_PASSED


@pytest.mark.parametrize(
    "source",
    [
        "# QS_SITE_BASE_URL = site_base_url(config)\n",
        "from quickscale_core.runtime.settings import site_base_url\n"
        "if False:\n    QS_SITE_BASE_URL = site_base_url(config)\n",
    ],
)
def test_adoption_step_rejects_comment_and_dead_branch(source: str) -> None:
    declared = _shipped_canonical_step()["content_check"]["package_call"]

    assert package_call_problem(source, declared) is not None
