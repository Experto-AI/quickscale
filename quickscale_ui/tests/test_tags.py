"""Contract tests for the ``qs_ui`` template tag library."""

from __future__ import annotations

import pytest
from django.template import Context, Template, TemplateSyntaxError

from quickscale_ui.templatetags.qs_ui import (
    BADGE_VARIANTS,
    BUTTON_SIZES,
    BUTTON_VARIANTS,
)


def render(source: str, **context: object) -> str:
    """Render one template fragment with the given context."""
    return Template(source).render(Context(context))


@pytest.mark.parametrize("variant", BUTTON_VARIANTS)
def test_button_renders_each_variant(variant: str) -> None:
    html = render(
        "{% load qs_ui %}{% qs_button variant=variant %}Save{% endqs_button %}",
        variant=variant,
    )
    assert f'class="qs-btn qs-btn-{variant}"' in html
    assert html.startswith("<button")
    assert ">Save</button>" in html


@pytest.mark.parametrize("size", BUTTON_SIZES)
def test_button_renders_each_size(size: str) -> None:
    html = render(
        "{% load qs_ui %}{% qs_button size=size %}Save{% endqs_button %}",
        size=size,
    )
    if size == "default":
        assert "qs-btn-default" not in html
    else:
        assert f"qs-btn-{size}" in html


def test_button_renders_an_anchor_with_href() -> None:
    html = render('{% load qs_ui %}{% qs_button href="/docs" %}Docs{% endqs_button %}')
    assert html.startswith('<a class="qs-btn qs-btn-primary" href="/docs">')
    assert ">Docs</a>" in html


def test_button_disabled_renders_native_and_aria_state() -> None:
    html = render("{% load qs_ui %}{% qs_button disabled=True %}Save{% endqs_button %}")
    assert " disabled" in html
    assert 'aria-disabled="true"' in html


def test_button_refuses_disabled_link() -> None:
    with pytest.raises(TemplateSyntaxError, match="disabled is not supported"):
        render(
            '{% load qs_ui %}{% qs_button href="/docs" disabled=True %}'
            "Docs{% endqs_button %}"
        )


def test_button_refuses_unknown_variant_and_size() -> None:
    with pytest.raises(TemplateSyntaxError, match="unknown variant"):
        render('{% load qs_ui %}{% qs_button variant="brand" %}Save{% endqs_button %}')
    with pytest.raises(TemplateSyntaxError, match="unknown size"):
        render('{% load qs_ui %}{% qs_button size="xl" %}Save{% endqs_button %}')


def test_button_passes_through_hx_and_x_attributes() -> None:
    html = render(
        "{% load qs_ui %}{% qs_button attrs=attrs %}Save{% endqs_button %}",
        attrs='hx-get="/items?q=1" hx-target="#items" x-bind:class="open"',
    )
    assert 'hx-get="/items?q=1"' in html
    assert 'hx-target="#items"' in html
    assert 'x-bind:class="open"' in html


def test_button_escapes_attribute_values() -> None:
    html = render(
        "{% load qs_ui %}{% qs_button attrs=attrs %}Save{% endqs_button %}",
        attrs='hx-get="/x?q=<script>"',
    )
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_button_refuses_attributes_outside_the_pass_through_contract() -> None:
    with pytest.raises(TemplateSyntaxError, match="unsupported attribute"):
        render(
            "{% load qs_ui %}{% qs_button attrs=attrs %}Save{% endqs_button %}",
            attrs='onclick="alert(1)"',
        )
    with pytest.raises(TemplateSyntaxError, match="expected name=value"):
        render(
            "{% load qs_ui %}{% qs_button attrs=attrs %}Save{% endqs_button %}",
            attrs="hx-get",
        )


@pytest.mark.parametrize("variant", BADGE_VARIANTS)
def test_badge_renders_each_variant(variant: str) -> None:
    html = render(
        "{% load qs_ui %}{% qs_badge variant=variant %}New{% endqs_badge %}",
        variant=variant,
    )
    assert f'class="qs-badge qs-badge-{variant}"' in html
    assert html.startswith("<span")
    assert ">New</span>" in html


def test_card_renders_nested_parts_in_order() -> None:
    html = render(
        "{% load qs_ui %}{% qs_card %}"
        "{% qs_card_header %}{% qs_card_title %}Title{% endqs_card_title %}"
        "{% qs_card_description %}Description{% endqs_card_description %}"
        "{% endqs_card_header %}"
        "{% qs_card_content %}Body{% endqs_card_content %}"
        "{% qs_card_footer %}Footer{% endqs_card_footer %}"
        "{% endqs_card %}"
    )
    positions = [
        html.index("qs-card"),
        html.index("qs-card-header"),
        html.index("qs-card-title"),
        html.index("qs-card-description"),
        html.index("qs-card-content"),
        html.index("qs-card-footer"),
    ]
    assert positions == sorted(positions)
    assert html.count("<div") == 6
    assert html.count("</div>") == 6


def test_dropdown_renders_the_menu_button_aria_contract() -> None:
    html = render(
        '{% load qs_ui %}{% qs_dropdown id="actions" label="Actions" %}'
        "{% qs_dropdown_item %}Profile{% endqs_dropdown_item %}"
        "{% endqs_dropdown %}"
    )
    assert 'aria-haspopup="menu"' in html
    assert 'aria-expanded="false"' in html
    assert 'aria-controls="actions-menu"' in html
    assert 'id="actions-trigger"' in html
    assert 'id="actions-menu"' in html
    assert 'role="menu"' in html
    assert 'aria-labelledby="actions-trigger"' in html
    assert 'data-state="closed"' in html
    assert 'role="menuitem"' in html
    assert 'tabindex="-1"' in html
    assert 'x-data="qsDropdown"' in html


def test_dropdown_items_render_buttons_and_links() -> None:
    html = render(
        '{% load qs_ui %}{% qs_dropdown id="actions" %}'
        "{% qs_dropdown_item %}Profile{% endqs_dropdown_item %}"
        '{% qs_dropdown_item href="/billing" %}Billing{% endqs_dropdown_item %}'
        "{% endqs_dropdown %}"
    )
    assert '<button class="qs-dropdown-item"' in html
    assert '<a class="qs-dropdown-item" role="menuitem" tabindex="-1"' in html
    assert 'href="/billing"' in html


def test_dropdown_disabled_link_renders_a_disabled_menu_item() -> None:
    html = render(
        '{% load qs_ui %}{% qs_dropdown id="actions" %}'
        '{% qs_dropdown_item href="/billing" disabled=True %}Billing'
        "{% endqs_dropdown_item %}{% endqs_dropdown %}"
    )
    assert '<span class="qs-dropdown-item" role="menuitem" tabindex="-1"' in html
    assert 'href="/billing"' not in html
    assert 'aria-disabled="true"' in html
    assert 'data-disabled="true"' in html


def test_dropdown_disabled_item_keeps_radix_disabled_attributes() -> None:
    html = render(
        '{% load qs_ui %}{% qs_dropdown id="actions" %}'
        "{% qs_dropdown_item disabled=True %}Invite only"
        "{% endqs_dropdown_item %}{% endqs_dropdown %}"
    )
    assert 'data-disabled="true"' in html
    assert 'aria-disabled="true"' in html
    assert "@click" not in html.split("qs-dropdown-item", 1)[1]


def test_dropdown_generates_unique_ids_when_omitted() -> None:
    html = render(
        "{% load qs_ui %}{% qs_dropdown %}one{% endqs_dropdown %}"
        "{% qs_dropdown %}two{% endqs_dropdown %}"
    )
    ids = [line for line in html.split() if line.startswith("id=")]
    assert len({value for value in ids if "menu" in value or "trigger" in value}) == 4


def test_dropdown_refuses_an_invalid_id() -> None:
    with pytest.raises(TemplateSyntaxError, match="invalid id"):
        render('{% load qs_ui %}{% qs_dropdown id="bad id" %}x{% endqs_dropdown %}')


def test_dropdown_refuses_unknown_alignment() -> None:
    with pytest.raises(TemplateSyntaxError, match="unknown align"):
        render('{% load qs_ui %}{% qs_dropdown align="center" %}x{% endqs_dropdown %}')
