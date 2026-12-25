"""Contract tests for the kit-owned page-shell fragments."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from django.http import HttpRequest, HttpResponse
from django.template import Context, RequestContext, Template, TemplateSyntaxError
from django.template.response import TemplateResponse
from django.test import RequestFactory, override_settings
from django.views.generic import TemplateView

from quickscale_ui.cache import PUBLIC_CACHE_CONTROL, PublicCacheMixin, public_cache
from quickscale_ui.settings import KIT_APPS, KIT_MIDDLEWARE, kit_csp_script_sources
from quickscale_ui.theme import (
    THEME_BOOTSTRAP_SCRIPT,
    theme_bootstrap_csp_sources,
)


def render(source: str, **context: object) -> str:
    """Render one template fragment with the given context."""
    return Template(source).render(Context(context))


def test_shell_head_emits_the_bootstrap_without_an_seo_head() -> None:
    """A page without an SEO head receives the fixed pre-paint bootstrap."""
    html = render("{% load qs_ui %}{% qs_shell_head %}")

    assert html.count(THEME_BOOTSTRAP_SCRIPT) == 1
    assert "quickscale_ui/js/qs-errors.js" in html


def test_shell_head_defers_to_qs_head_on_seo_pages() -> None:
    """An SEO page gets the same bootstrap from qs_head, never twice."""
    html = render("{% load qs_ui %}{% qs_shell_head %}", seo={"title": "A post"})

    assert THEME_BOOTSTRAP_SCRIPT not in html
    assert "quickscale_ui/js/qs-errors.js" in html


def test_shell_head_treats_an_empty_seo_mapping_as_no_seo() -> None:
    """The theme's ``{% if seo %}`` branch and the tag agree on emptiness."""
    html = render("{% load qs_ui %}{% qs_shell_head %}", seo={})

    assert html.count(THEME_BOOTSTRAP_SCRIPT) == 1


def test_page_metadata_marks_an_unclassified_page_noindex() -> None:
    """A page without a classification is explicitly excluded, never guessed."""
    html = render("{% load qs_ui %}{% qs_page_metadata %}")

    assert html == '<meta name="robots" content="noindex">'


def test_page_metadata_accepts_a_public_page_with_seo() -> None:
    """A public page with its SEO object adds no noindex tag."""
    html = render(
        "{% load qs_ui %}{% qs_page_metadata %}",
        page_classification="public",
        seo={"title": "A post"},
    )

    assert html == ""


def test_page_metadata_refuses_a_public_page_without_seo() -> None:
    """A required page fails instead of rendering a title-only document."""
    with pytest.raises(TemplateSyntaxError, match="public page must supply"):
        render("{% load qs_ui %}{% qs_page_metadata %}", page_classification="public")


def test_page_metadata_accepts_explicitly_noindex_pages() -> None:
    """A noindex page needs no SEO object and emits the explicit tag."""
    html = render(
        "{% load qs_ui %}{% qs_page_metadata %}", page_classification="noindex"
    )

    assert html == '<meta name="robots" content="noindex">'


def test_page_metadata_accepts_noindex_metadata() -> None:
    """A noindex page may carry the default noindex object instead."""
    html = render(
        "{% load qs_ui %}{% qs_page_metadata %}",
        page_classification="noindex",
        seo={"title": "", "noindex": True},
    )

    assert html == ""


def test_page_metadata_accepts_an_empty_seo_mapping_on_a_noindex_page() -> None:
    """An existing page's empty mapping takes the shell's missing-SEO branch."""
    html = render(
        "{% load qs_ui %}{% qs_page_metadata %}",
        page_classification="noindex",
        seo={},
    )

    assert html == '<meta name="robots" content="noindex">'


def test_page_metadata_accepts_useful_seo_without_a_classification() -> None:
    """The existing Blog and Listings SEO-only path remains indexable."""
    html = render("{% load qs_ui %}{% qs_page_metadata %}", seo={"title": "A post"})

    assert html == ""


def test_page_metadata_refuses_a_public_noindex_contradiction() -> None:
    """A public classification cannot carry a noindex SEO object."""
    with pytest.raises(TemplateSyntaxError, match="cannot carry a noindex"):
        render(
            "{% load qs_ui %}{% qs_page_metadata %}",
            page_classification="public",
            seo={"title": "A post", "noindex": True},
        )


def test_page_metadata_refuses_an_indexable_noindex_page() -> None:
    """A noindex classification cannot carry an indexable SEO object."""
    with pytest.raises(TemplateSyntaxError, match="must carry a noindex"):
        render(
            "{% load qs_ui %}{% qs_page_metadata %}",
            page_classification="noindex",
            seo={"title": "A post", "noindex": False},
        )


def test_page_metadata_refuses_an_unknown_classification() -> None:
    """An unknown classification is a template error, not a silent default."""
    with pytest.raises(TemplateSyntaxError, match="unknown page classification"):
        render("{% load qs_ui %}{% qs_page_metadata %}", page_classification="private")


def test_page_metadata_treats_an_empty_seo_mapping_as_missing() -> None:
    """The empty mapping is missing metadata for a required page."""
    with pytest.raises(TemplateSyntaxError, match="public page must supply"):
        render(
            "{% load qs_ui %}{% qs_page_metadata %}",
            page_classification="public",
            seo={},
        )

    html = render("{% load qs_ui %}{% qs_page_metadata %}", seo={})

    assert html == '<meta name="robots" content="noindex">'


def test_shell_scripts_emit_the_kit_modules_in_order() -> None:
    """The kit's four module tags keep the order the widgets require."""
    html = render("{% load qs_ui %}{% qs_shell_scripts %}")

    positions = [
        html.index(name)
        for name in ("qs-htmx.js", "qs-ui.js", "qs-boot.js", "qs-csrf.js")
    ]
    assert positions == sorted(positions)
    assert html.count("<script") == 4


def test_shell_scripts_use_the_static_url() -> None:
    """The shell resolves every kit script through Django's static storage."""
    html = render("{% load qs_ui %}{% qs_shell_scripts %}")

    assert 'src="/static/quickscale_ui/js/qs-htmx.js"' in html
    assert 'src="/static/quickscale_ui/js/qs-csrf.js"' in html


def test_shell_banner_is_inert_without_the_orgs_module(monkeypatch) -> None:
    """A real shell request without orgs loads no partial and renders nothing."""
    loader_calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(
        "quickscale_ui.templatetags._shell.render_to_string",
        lambda *args, **kwargs: loader_calls.append(args) or "",
    )

    html = render_with_request(
        "{% load qs_ui %}{% qs_shell_banner %}", anonymous_request()
    )

    assert html == ""
    assert loader_calls == []


def test_shell_banner_is_inert_without_a_request() -> None:
    """A fragment rendered outside a request has nothing to bind the banner to."""
    html = render("{% load qs_ui %}{% qs_shell_banner %}")

    assert html == ""


def test_public_config_renders_declared_blocks(monkeypatch) -> None:
    """Declared providers render one JSON block each; ``None`` skips."""
    seen: dict[str, str] = {}

    def collect(name: str):
        seen["name"] = name
        return (
            lambda request: ("demo-block", '{"enabled":true}'),
            lambda request: None,
        )

    monkeypatch.setattr("quickscale_core.runtime.collect_capabilities", collect)

    html = render("{% load qs_ui %}{% qs_public_config %}")

    assert seen["name"] == "public_config_blocks"
    assert html == (
        '<script type="application/json" id="demo-block">{"enabled":true}</script>'
    )


def test_public_config_rejects_duplicate_block_ids(monkeypatch) -> None:
    """Two providers claiming one block id fail instead of shadowing."""
    monkeypatch.setattr(
        "quickscale_core.runtime.collect_capabilities",
        lambda name: (
            lambda request: ("dup", "{}"),
            lambda request: ("dup", "{}"),
        ),
    )

    with pytest.raises(TemplateSyntaxError, match="duplicate block id 'dup'"):
        render("{% load qs_ui %}{% qs_public_config %}")


def test_public_config_rejects_malformed_provider_results(monkeypatch) -> None:
    """A provider not returning None or an id/payload pair fails loudly."""
    monkeypatch.setattr(
        "quickscale_core.runtime.collect_capabilities",
        lambda name: (lambda request: ("only-id",),),
    )

    with pytest.raises(TemplateSyntaxError, match="must return None or"):
        render("{% load qs_ui %}{% qs_public_config %}")


def test_public_config_is_inert_without_providers(monkeypatch) -> None:
    """No installed module declares a block: the shell renders nothing."""
    monkeypatch.setattr("quickscale_core.runtime.collect_capabilities", lambda name: ())

    assert render("{% load qs_ui %}{% qs_public_config %}") == ""


def test_kit_settings_export_the_shell_wiring() -> None:
    """The generated settings import these stable names, not copied internals."""
    assert KIT_APPS == ("quickscale_ui", "django_htmx", "django_vite")
    assert KIT_MIDDLEWARE == (
        "django_htmx.middleware.HtmxMiddleware",
        "quickscale_ui.middleware.QuickScaleHtmxMiddleware",
    )
    assert kit_csp_script_sources() == theme_bootstrap_csp_sources()


def render_with_request(source: str, request: HttpRequest, **context: object) -> str:
    """Render one fragment bound to a request context."""
    return Template(source).render(RequestContext(request, context))


def anonymous_request(path: str = "/blog/") -> HttpRequest:
    """Return the request shape Django's middleware chain leaves anonymous."""
    request = RequestFactory().get(path)
    request.user = SimpleNamespace(is_authenticated=False)
    request._messages = []
    return request


def test_shell_head_renders_the_csrf_meta_for_a_private_page() -> None:
    """A page the public-cache helper cannot cache carries the htmx token."""
    html = render_with_request(
        "{% load qs_ui %}{% qs_shell_head %}", anonymous_request()
    )

    assert 'name="csrf-token"' in html
    assert 'content=""' not in html


def test_shell_head_without_a_request_renders_no_token() -> None:
    """A fragment rendered outside a view has no request to bind a token to."""
    html = render("{% load qs_ui %}{% qs_shell_head %}")

    assert "csrf-token" not in html


@override_settings(QS_PUBLIC_CACHING=True)
def test_shell_head_omits_the_csrf_meta_on_a_public_cache_candidate() -> None:
    """A page a marked view may cache publicly carries no token."""
    request = anonymous_request()
    public_cache(lambda request: HttpResponse("page"))(request)

    html = render_with_request("{% load qs_ui %}{% qs_shell_head %}", request)

    assert "csrf-token" not in html


@override_settings(QS_PUBLIC_CACHING=True)
def test_shell_head_keeps_the_csrf_meta_for_an_authenticated_marked_page() -> None:
    """An authenticated response is never public, so it keeps the token."""
    request = anonymous_request()
    request.user = SimpleNamespace(is_authenticated=True)
    public_cache(lambda request: HttpResponse("page"))(request)

    html = render_with_request("{% load qs_ui %}{% qs_shell_head %}", request)

    assert 'name="csrf-token"' in html


@override_settings(QS_PUBLIC_CACHING=True)
def test_public_cacheable_shell_response_carries_no_token() -> None:
    """The helper's public header and the shell's token decision agree."""

    class PageView(PublicCacheMixin, TemplateView):
        template_name = "shell/page.html"

    response = PageView.as_view()(anonymous_request())
    assert isinstance(response, TemplateResponse)

    response.render()

    assert response["Cache-Control"] == PUBLIC_CACHE_CONTROL
    assert "csrf-token" not in response.content.decode()


def test_private_shell_response_renders_a_bound_token() -> None:
    """An unmarked shell page sends a token bound to its response cookie."""

    class PageView(TemplateView):
        template_name = "shell/page.html"

    request = anonymous_request()
    response = PageView.as_view()(request)
    assert isinstance(response, TemplateResponse)

    response.render()
    html = response.content.decode()

    assert 'name="csrf-token"' in html
    assert response.get("Cache-Control", "") == ""
    assert request.META["CSRF_COOKIE_NEEDS_UPDATE"] is True
