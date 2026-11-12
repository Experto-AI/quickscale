"""Contract tests for the ``qs_head`` SEO tag."""

from __future__ import annotations

import pytest
from django.template import Context, Template, TemplateSyntaxError
from django.test import override_settings


def render(source: str, **context: object) -> str:
    """Render one template fragment with the given context."""
    return Template(source).render(Context(context))


def seo_context(**overrides: object) -> dict[str, object]:
    """Return a complete SEO context object with test values."""
    seo: dict[str, object] = {
        "title": "A post",
        "description": "What the post is about",
        "canonical": "https://example.com/blog/a-post/",
        "image": "https://example.com/media/a-post.png",
        "json_ld": {"@type": "BlogPosting", "headline": "A post"},
        "noindex": False,
        "og_type": "article",
    }
    seo.update(overrides)
    return seo


def test_head_renders_every_seo_field() -> None:
    html = render("{% load qs_ui %}{% qs_head %}", seo=seo_context())

    assert "<title>A post</title>" in html
    assert '<meta name="description" content="What the post is about">' in html
    assert '<link rel="canonical" href="https://example.com/blog/a-post/">' in html
    assert '<meta property="og:type" content="article">' in html
    assert '<meta property="og:title" content="A post">' in html
    assert '<meta property="og:description" content="What the post is about">' in html
    assert '<meta property="og:url" content="https://example.com/blog/a-post/">' in html
    assert (
        '<meta property="og:image" content="https://example.com/media/a-post.png">'
        in html
    )
    assert '<script type="application/ld+json">' in html
    assert '"@type":"BlogPosting"' in html


def test_head_omits_optional_tags_when_empty() -> None:
    html = render(
        "{% load qs_ui %}{% qs_head %}",
        seo=seo_context(
            description="",
            canonical="",
            image="",
            json_ld=None,
        ),
    )

    assert 'name="description"' not in html
    assert 'rel="canonical"' not in html
    assert "og:image" not in html
    assert "application/ld+json" not in html
    assert '<meta property="og:type" content="article">' in html


def test_head_marks_noindex_pages() -> None:
    html = render(
        "{% load qs_ui %}{% qs_head %}",
        seo=seo_context(noindex=True),
    )

    assert '<meta name="robots" content="noindex">' in html


def test_head_escapes_text_and_attribute_values() -> None:
    html = render(
        "{% load qs_ui %}{% qs_head %}",
        seo=seo_context(
            title='<script>alert("x")</script>',
            description='A "quoted" description',
            canonical="https://example.com/?a=1&b=2",
        ),
    )

    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in html
    assert "&quot;quoted&quot;" in html
    assert "a=1&amp;b=2" in html
    assert "<script>alert" not in html


def test_head_escapes_json_ld_markup_delimiters() -> None:
    html = render(
        "{% load qs_ui %}{% qs_head %}",
        seo=seo_context(
            json_ld={
                "@type": "BlogPosting",
                "headline": "A </script><script>alert(1)</script>",
            }
        ),
    )

    # The JSON-LD payload is escaped and the head also emits the theme
    # bootstrap script, so only those two closing tags may appear.
    assert html.count("</script>") == 2
    assert "\\u003c/script\\u003e\\u003cscript\\u003ealert(1)" in html


def test_head_refuses_a_missing_seo_object() -> None:
    with pytest.raises(TemplateSyntaxError, match="seo context object is required"):
        render("{% load qs_ui %}{% qs_head %}")


def test_head_refuses_a_non_mapping_seo_object() -> None:
    with pytest.raises(TemplateSyntaxError, match="seo must be a mapping"):
        render("{% load qs_ui %}{% qs_head %}", seo="not-a-mapping")


def test_head_refuses_a_missing_title_on_an_indexable_page() -> None:
    with pytest.raises(TemplateSyntaxError, match="seo.title is required"):
        render("{% load qs_ui %}{% qs_head %}", seo=seo_context(title=""))


def test_head_refuses_invalid_json_ld() -> None:
    with pytest.raises(TemplateSyntaxError, match="json_ld must be a mapping"):
        render(
            "{% load qs_ui %}{% qs_head %}",
            seo=seo_context(json_ld="not-an-object"),
        )


@override_settings(DEBUG=False)
def test_head_refuses_a_missing_seo_object_outside_debug() -> None:
    with pytest.raises(TemplateSyntaxError, match="seo context object is required"):
        render("{% load qs_ui %}{% qs_head %}")


def test_head_noindex_page_without_title_skips_the_title_tag() -> None:
    html = render(
        "{% load qs_ui %}{% qs_head %}",
        seo=seo_context(title="", noindex=True),
    )

    assert '<meta name="robots" content="noindex">' in html
    assert "<title>" not in html
