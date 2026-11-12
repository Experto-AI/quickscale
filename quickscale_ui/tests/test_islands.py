"""Contract tests for the ``qs_island`` custom-element tag (SA391)."""

from __future__ import annotations

import pytest
from django.template import Context, Template, TemplateSyntaxError


def render(source: str, **context: object) -> str:
    """Render one template fragment with the given context."""
    return Template(source).render(Context(context))


def test_renders_the_custom_element_with_json_props() -> None:
    html = render(
        '{% load qs_ui %}{% qs_island tag="qs-blog-plan-picker" props=props %}',
        props={"plan": "pro", "count": 2},
    )

    assert html.strip() == (
        '<qs-blog-plan-picker data-qs-props="{&quot;plan&quot;:&quot;pro&quot;,'
        '&quot;count&quot;:2}" x-ignore></qs-blog-plan-picker>'
    )


def test_omits_the_props_attribute_without_props() -> None:
    html = render('{% load qs_ui %}{% qs_island tag="qs-demo-widget" %}')

    assert html.strip() == "<qs-demo-widget x-ignore></qs-demo-widget>"


def test_renders_an_empty_props_mapping() -> None:
    html = render(
        '{% load qs_ui %}{% qs_island tag="qs-demo-widget" props=props %}',
        props={},
    )

    assert 'data-qs-props="{}"' in html


def test_escapes_props_so_they_cannot_leave_the_attribute() -> None:
    html = render(
        '{% load qs_ui %}{% qs_island tag="qs-demo-widget" props=props %}',
        props={"query": "</script><script>alert(1)</script>"},
    )

    assert "</script>" not in html
    assert "<script>" not in html
    assert "&lt;/script&gt;" in html


def test_passes_through_hx_and_x_attributes() -> None:
    html = render(
        '{% load qs_ui %}{% qs_island tag="qs-demo-widget" attrs=attrs %}',
        attrs="x-data=qsWidget hx-get=/islands/",
    )

    assert 'x-data="qsWidget"' in html
    assert 'hx-get="/islands/"' in html


@pytest.mark.parametrize("tag", ["", "demo", "QS-Demo"])
def test_refuses_a_name_the_browser_would_not_upgrade(tag: str) -> None:
    with pytest.raises(TemplateSyntaxError, match="custom-element name"):
        render("{% load qs_ui %}{% qs_island tag=tag %}", tag=tag)


def test_refuses_props_that_are_not_a_mapping() -> None:
    with pytest.raises(TemplateSyntaxError, match="mapping"):
        render(
            '{% load qs_ui %}{% qs_island tag="qs-demo-widget" props=props %}',
            props=["plan"],
        )


def test_refuses_props_that_are_not_json_serializable() -> None:
    with pytest.raises(TemplateSyntaxError, match="JSON-serializable"):
        render(
            '{% load qs_ui %}{% qs_island tag="qs-demo-widget" props=props %}',
            props={"callback": object()},
        )


def test_refuses_attributes_outside_the_pass_through_contract() -> None:
    with pytest.raises(TemplateSyntaxError, match="unsupported attribute"):
        render(
            '{% load qs_ui %}{% qs_island tag="qs-demo-widget" attrs=attrs %}',
            attrs='onclick="alert(1)"',
        )
