"""Contract tests for the kit v1 component tags."""

from __future__ import annotations

import re

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.template import Context, Engine, Template, TemplateSyntaxError
from django.test import override_settings

from quickscale_ui.templatetags.qs_ui import (
    ALERT_VARIANTS,
    COMPONENT_CONTRACTS,
    configured_extra_variants,
)


def render(source: str, **context: object) -> str:
    """Render one template fragment with the given context."""
    return Template(source).render(Context(context))


class FakeMessage:
    """Minimal message object for the flash-message region."""

    def __init__(self, tags: str, text: str = "Message") -> None:
        self.tags = tags
        self._text = text

    def __str__(self) -> str:
        return self._text


ALL_COMPONENTS = """
{% load qs_ui %}
{% qs_alert variant="info" %}{% qs_alert_title %}Title{% endqs_alert_title %}{% qs_alert_description %}Description{% endqs_alert_description %}{% endqs_alert %}
{% qs_island tag="qs-demo-kit" props=island_props %}
{% qs_icon "check" %}
{% qs_label for_id="id_field" %}Label{% endqs_label %}
{% qs_input id="id_field" name="field" %}
{% qs_textarea name="body" rows=2 %}Body{% endqs_textarea %}
{% qs_select name="choice" %}<option>One</option>{% endqs_select %}
{% qs_checkbox name="agree" %}Agree{% endqs_checkbox %}
{% qs_radio_group legend="Choice" %}{% qs_radio name="radio" value="one" %}One{% endqs_radio %}{% endqs_radio_group %}
{% qs_pagination %}{% qs_pagination_link href="?page=2" %}2{% endqs_pagination_link %}{% qs_pagination_ellipsis %}{% endqs_pagination %}
{% qs_header %}{% qs_header_brand %}Brand{% endqs_header_brand %}{% qs_header_nav %}{% qs_header_link href="/" %}Home{% endqs_header_link %}{% endqs_header_nav %}{% qs_header_actions %}Actions{% endqs_header_actions %}{% endqs_header %}
{% qs_main %}Main{% endqs_main %}
{% qs_footer %}Footer{% endqs_footer %}
{% qs_messages %}
{% qs_dialog id="kit-dialog" trigger="Open" title="Dialog" description="Details." %}
  {% qs_dialog_body %}Body{% endqs_dialog_body %}
  {% qs_dialog_footer %}Actions{% endqs_dialog_footer %}
{% endqs_dialog %}
{% qs_dropdown id="kit-dropdown" %}{% qs_dropdown_item %}Item{% endqs_dropdown_item %}{% endqs_dropdown %}
{% qs_tabs id="kit-tabs" %}
  {% qs_tabs_list label="Tabs" %}
    {% qs_tabs_trigger for_id="kit-tabs" target="one" selected=True %}One{% endqs_tabs_trigger %}
    {% qs_tabs_trigger for_id="kit-tabs" target="two" %}Two{% endqs_tabs_trigger %}
  {% endqs_tabs_list %}
  {% qs_tabs_content for_id="kit-tabs" target="one" selected=True %}One{% endqs_tabs_content %}
  {% qs_tabs_content for_id="kit-tabs" target="two" %}Two{% endqs_tabs_content %}
{% endqs_tabs %}
{% qs_toast_region %}
  {% qs_toast title="Saved" description="Done." duration=0 %}Action{% endqs_toast %}
{% endqs_toast_region %}
{% qs_table caption="Items" %}
  {% qs_table_header %}{% qs_table_row %}{% qs_table_head %}Name{% endqs_table_head %}{% endqs_table_row %}{% endqs_table_header %}
  {% qs_table_body %}{% qs_table_row selected=True %}{% qs_table_cell %}One{% endqs_table_cell %}{% endqs_table_row %}{% endqs_table_body %}
  {% qs_table_footer %}{% qs_table_row %}{% qs_table_cell %}Total{% endqs_table_cell %}{% endqs_table_row %}{% endqs_table_footer %}
{% endqs_table %}
{% qs_empty %}{% qs_empty_icon %}Icon{% endqs_empty_icon %}{% qs_empty_title %}Empty{% endqs_empty_title %}{% qs_empty_description %}Nothing yet.{% endqs_empty_description %}{% qs_empty_actions %}Actions{% endqs_empty_actions %}{% endqs_empty %}
{% qs_loading %}
{% qs_avatar initials="AL" %}
{% qs_breadcrumb %}
  {% qs_breadcrumb_link href="/" %}Home{% endqs_breadcrumb_link %}
  {% qs_breadcrumb_separator %}
  {% qs_breadcrumb_page %}Page{% endqs_breadcrumb_page %}
{% endqs_breadcrumb %}
{% qs_theme_toggle %}
"""


def test_every_partial_renders_only_kit_classes() -> None:
    html = render(
        ALL_COMPONENTS,
        messages=[FakeMessage("info")],
        island_props={"plan": "pro"},
    )
    class_values = re.findall(r'class="([^"]*)"', html)
    tokens = {token for value in class_values for token in value.split()}
    assert tokens
    assert all(token.startswith("qs-") for token in tokens), sorted(
        token for token in tokens if not token.startswith("qs-")
    )
    assert ' style="' not in html
    assert "onclick=" not in html


def test_component_contracts_cover_the_v1_set() -> None:
    components = {contract.component for contract in COMPONENT_CONTRACTS}
    assert {
        "alert",
        "avatar",
        "badge",
        "breadcrumb",
        "button",
        "card",
        "checkbox",
        "dialog",
        "dropdown",
        "empty",
        "footer",
        "header",
        "input",
        "label",
        "loading",
        "main",
        "messages",
        "pagination",
        "radio",
        "select",
        "table",
        "tabs",
        "textarea",
        "toast",
    } <= components


@pytest.mark.parametrize("variant", ALERT_VARIANTS)
def test_alert_renders_each_variant(variant: str) -> None:
    html = render(
        "{% load qs_ui %}{% qs_alert variant=variant %}Message{% endqs_alert %}",
        variant=variant,
    )
    assert f'class="qs-alert qs-alert-{variant}"' in html
    assert 'role="alert"' in html
    assert ">Message</div>" in html


def test_alert_role_none_omits_the_live_role() -> None:
    html = render('{% load qs_ui %}{% qs_alert role="none" %}Message{% endqs_alert %}')
    assert 'class="qs-alert qs-alert-default"' in html
    assert "role=" not in html


def test_alert_refuses_unknown_variant_and_role() -> None:
    with pytest.raises(TemplateSyntaxError, match="unknown variant"):
        render('{% load qs_ui %}{% qs_alert variant="brand" %}x{% endqs_alert %}')
    with pytest.raises(TemplateSyntaxError, match="unknown role"):
        render('{% load qs_ui %}{% qs_alert role="banner" %}x{% endqs_alert %}')


def test_alert_parts_forward_validated_attributes() -> None:
    html = render(
        "{% load qs_ui %}"
        "{% qs_alert_title attrs=attrs %}Title{% endqs_alert_title %}"
        "{% qs_alert_description attrs=attrs %}Body{% endqs_alert_description %}",
        attrs="x-show=visible hx-swap=outerHTML",
    )
    assert 'x-show="visible"' in html
    assert 'hx-swap="outerHTML"' in html


def test_label_binds_to_its_target() -> None:
    html = render(
        '{% load qs_ui %}{% qs_label for_id="id_email" %}Email{% endqs_label %}'
    )
    assert html.strip() == '<label class="qs-label" for="id_email">Email</label>'


def test_input_renders_the_native_attributes() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_input type="email" name="email" id="id_email" value="a@example.com" '
        'placeholder="you@example.com" autocomplete="email" required=True disabled=True '
        "readonly=True invalid=True maxlength=80 minlength=3 %}"
    )
    assert 'class="qs-input"' in html
    assert 'type="email"' in html
    assert 'name="email"' in html
    assert 'id="id_email"' in html
    assert 'value="a@example.com"' in html
    assert 'placeholder="you@example.com"' in html
    assert 'autocomplete="email"' in html
    assert " required" in html
    assert " disabled" in html
    assert " readonly" in html
    assert 'aria-invalid="true"' in html
    assert 'maxlength="80"' in html
    assert 'minlength="3"' in html


def test_input_preserves_zero_values_and_bounds() -> None:
    html = render(
        '{% load qs_ui %}{% qs_input type="number" name="quantity" value=0 min=0 max=0 %}'
    )
    assert 'value="0"' in html
    assert 'min="0"' in html
    assert 'max="0"' in html


def test_integer_attributes_preserve_zero() -> None:
    html = render(
        '{% load qs_ui %}{% qs_input name="x" maxlength=0 %}'
        '{% qs_textarea name="y" rows=0 %}{% endqs_textarea %}'
    )
    assert 'maxlength="0"' in html
    assert 'rows="0"' in html


def test_checkbox_and_radio_preserve_a_zero_value() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_checkbox name="choice" value=0 %}Zero{% endqs_checkbox %}'
        '{% qs_radio_group legend="Pick" %}'
        '{% qs_radio name="pick" value=0 %}Zero{% endqs_radio %}'
        "{% endqs_radio_group %}"
    )
    assert html.count('value="0"') == 2


def test_input_refuses_an_unknown_type() -> None:
    with pytest.raises(TemplateSyntaxError, match="unknown type"):
        render('{% load qs_ui %}{% qs_input type="submit" %}')


def test_input_refuses_a_value_on_a_file_input() -> None:
    with pytest.raises(TemplateSyntaxError, match="file input"):
        render('{% load qs_ui %}{% qs_input type="file" value="secret" %}')


def test_input_escapes_untrusted_values() -> None:
    html = render(
        "{% load qs_ui %}{% qs_input value=value placeholder=placeholder %}",
        value='"><script>',
        placeholder="<script>",
    )
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_textarea_renders_rows_and_content() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_textarea name="bio" id="id_bio" rows=4 cols=30 maxlength=200 '
        "required=True invalid=True %}Hello{% endqs_textarea %}"
    )
    assert 'class="qs-textarea"' in html
    assert 'name="bio"' in html
    assert 'id="id_bio"' in html
    assert 'rows="4"' in html
    assert 'cols="30"' in html
    assert 'maxlength="200"' in html
    assert " required" in html
    assert 'aria-invalid="true"' in html
    assert ">Hello</textarea>" in html


def test_select_renders_options_and_multiple() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_select name="plan" id="id_plan" multiple=True size=3 required=True %}'
        '<option value="free">Free</option><option value="pro">Pro</option>'
        "{% endqs_select %}"
    )
    assert 'class="qs-select"' in html
    assert 'name="plan"' in html
    assert 'id="id_plan"' in html
    assert " multiple" in html
    assert 'size="3"' in html
    assert " required" in html
    assert '<option value="free">Free</option>' in html


def test_select_renders_an_escaped_accessible_name() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_select name="role" aria_label="Role for "|add:member_name %}'
        "<option>Member</option>{% endqs_select %}",
        member_name="<Ada>",
    )
    assert 'aria-label="Role for &lt;Ada&gt;"' in html


def test_checkbox_renders_a_native_control_and_label() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_checkbox name="terms" id="id_terms" value="yes" checked=True required=True %}'
        "I agree{% endqs_checkbox %}"
    )
    assert '<label class="qs-checkbox-field">' in html
    assert '<span class="qs-checkbox-control">' in html
    assert 'class="qs-checkbox"' in html
    assert 'type="checkbox"' in html
    assert 'name="terms"' in html
    assert 'id="id_terms"' in html
    assert 'value="yes"' in html
    assert " checked" in html
    assert " required" in html
    assert 'class="qs-checkbox-indicator"' in html
    assert ">I agree</label>" in html


def test_checkbox_requires_label_content() -> None:
    with pytest.raises(TemplateSyntaxError, match="label content is required"):
        render('{% load qs_ui %}{% qs_checkbox name="terms" %} {% endqs_checkbox %}')


def test_radio_group_and_radio_render_the_fieldset_contract() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_radio_group legend="Frequency" %}'
        '{% qs_radio name="frequency" id="id_daily" value="daily" checked=True %}Daily'
        "{% endqs_radio %}"
        '{% qs_radio name="frequency" id="id_weekly" value="weekly" %}Weekly'
        "{% endqs_radio %}"
        "{% endqs_radio_group %}"
    )
    assert '<fieldset class="qs-radio-group">' in html
    assert '<legend class="qs-label">Frequency</legend>' in html
    assert 'class="qs-radio"' in html
    assert 'type="radio"' in html
    assert 'name="frequency"' in html
    assert 'id="id_daily"' in html
    assert " checked" in html
    assert 'class="qs-radio-indicator"' in html
    assert ">Daily</label>" in html


def test_radio_requires_a_name_and_label() -> None:
    with pytest.raises(TemplateSyntaxError, match="name is required"):
        render("{% load qs_ui %}{% qs_radio %}Daily{% endqs_radio %}")
    with pytest.raises(TemplateSyntaxError, match="label content is required"):
        render('{% load qs_ui %}{% qs_radio name="frequency" %} {% endqs_radio %}')


def test_radio_group_requires_a_legend() -> None:
    with pytest.raises(TemplateSyntaxError, match="legend is required"):
        render("{% load qs_ui %}{% qs_radio_group %}{% endqs_radio_group %}")


def test_scalar_controls_render_describedby_and_invalid_state() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_input name="name" id="id_name" invalid=True '
        'describedby="id_name_helptext id_name_error" %}'
        '{% qs_textarea name="bio" id="id_bio" invalid=True '
        'describedby="id_bio_error" %}Bio{% endqs_textarea %}'
        '{% qs_select name="plan" id="id_plan" invalid=True '
        'describedby="id_plan_error" %}<option>Free</option>{% endqs_select %}'
        '{% qs_checkbox name="terms" id="id_terms" invalid=True '
        'describedby="id_terms_error" %}Agree{% endqs_checkbox %}'
    )
    assert 'aria-describedby="id_name_helptext id_name_error"' in html
    assert 'aria-describedby="id_bio_error"' in html
    assert 'aria-describedby="id_plan_error"' in html
    assert 'aria-describedby="id_terms_error"' in html
    assert html.count('aria-invalid="true"') == 4


def test_radio_group_describes_the_fieldset_and_radios_flag_invalid() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_radio_group legend="Frequency" '
        'describedby="id_frequency_helptext id_frequency_error" %}'
        '{% qs_radio name="frequency" value="daily" invalid=True %}Daily'
        "{% endqs_radio %}"
        '{% qs_radio name="frequency" value="weekly" invalid=True %}Weekly'
        "{% endqs_radio %}"
        "{% endqs_radio_group %}"
    )
    assert (
        '<fieldset class="qs-radio-group" '
        'aria-describedby="id_frequency_helptext id_frequency_error">' in html
    )
    assert html.count('aria-invalid="true"') == 2


def test_describedby_refuses_anything_but_id_tokens() -> None:
    with pytest.raises(TemplateSyntaxError, match="invalid describedby"):
        render(
            "{% load qs_ui %}{% qs_input name=x describedby=bad %}",
            bad='id_x" onclick="alert(1)',
        )
    with pytest.raises(TemplateSyntaxError, match="invalid describedby"):
        render(
            "{% load qs_ui %}{% qs_input name=x describedby=bad %}",
            bad="1starts-with-digit",
        )


def test_field_help_and_errors_render_the_kit_contract() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_field_help id="id_name_helptext" %}Your full name.'
        "{% endqs_field_help %}"
        '{% qs_field_errors id="id_name_error" %}'
        "{% qs_alert_description %}This field is required."
        "{% endqs_alert_description %}"
        "{% endqs_field_errors %}"
    )
    assert (
        '<div class="qs-field-help" id="id_name_helptext">Your full name.</div>' in html
    )
    assert (
        '<div class="qs-alert qs-alert-error" role="alert" id="id_name_error">' in html
    )
    assert '<div class="qs-alert-description">This field is required.</div>' in html


def test_pagination_renders_links_current_and_disabled() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_pagination label="Articles" %}'
        '{% qs_pagination_link href="?page=1" %}1{% endqs_pagination_link %}'
        "{% qs_pagination_link current=True %}2{% endqs_pagination_link %}"
        '{% qs_pagination_link href="/next" disabled=True %}Next{% endqs_pagination_link %}'
        "{% qs_pagination_ellipsis %}"
        "{% endqs_pagination %}"
    )
    assert '<nav class="qs-pagination" aria-label="Articles">' in html
    assert '<a class="qs-pagination-link" href="?page=1">1</a>' in html
    assert '<span class="qs-pagination-link" aria-current="page">2</span>' in html
    assert '<span class="qs-pagination-link" aria-disabled="true">Next</span>' in html
    assert 'href="/next"' not in html
    assert 'aria-hidden="true">…</span>' in html


def test_pagination_link_requires_a_destination_state() -> None:
    with pytest.raises(
        TemplateSyntaxError, match="pass href, current=True or disabled=True"
    ):
        render("{% load qs_ui %}{% qs_pagination_link %}2{% endqs_pagination_link %}")


def test_header_renders_its_landmarks_and_current_link() -> None:
    html = render(
        "{% load qs_ui %}"
        "{% qs_header %}"
        '{% qs_header_brand href="/" %}Acme{% endqs_header_brand %}'
        '{% qs_header_nav label="Main" %}'
        '{% qs_header_link href="/blog" current=True %}Blog{% endqs_header_link %}'
        '{% qs_header_link href="/about" %}About{% endqs_header_link %}'
        "{% endqs_header_nav %}"
        "{% qs_header_actions %}Actions{% endqs_header_actions %}"
        "{% endqs_header %}"
    )
    assert '<header class="qs-header">' in html
    assert '<div class="qs-header-inner">' in html
    assert '<a class="qs-header-brand" href="/">Acme</a>' in html
    assert '<nav class="qs-header-nav" aria-label="Main">' in html
    assert 'aria-current="page"' in html
    assert '<div class="qs-header-actions">Actions</div>' in html


def test_header_brand_renders_a_span_without_a_link() -> None:
    html = render("{% load qs_ui %}{% qs_header_brand %}Acme{% endqs_header_brand %}")
    assert html.strip() == '<span class="qs-header-brand">Acme</span>'


def test_header_link_requires_an_href() -> None:
    with pytest.raises(TemplateSyntaxError, match="href is required"):
        render("{% load qs_ui %}{% qs_header_link %}Blog{% endqs_header_link %}")


def test_footer_and_main_render_landmarks() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_main id="main" %}Body{% endqs_main %}'
        "{% qs_footer %}Footer{% endqs_footer %}"
    )
    assert html.strip() == (
        '<main class="qs-main" id="main">Body</main>\n'
        '<footer class="qs-footer"><div class="qs-footer-inner">Footer</div></footer>'
    )


def test_messages_render_the_region_and_map_levels() -> None:
    html = render(
        "{% load qs_ui %}{% qs_messages %}",
        messages=[
            FakeMessage("error"),
            FakeMessage("warning"),
            FakeMessage("success"),
            FakeMessage("info"),
            FakeMessage("debug"),
            FakeMessage("custom"),
        ],
    )
    assert 'id="qs-messages"' in html
    assert 'class="qs-messages"' in html
    assert 'role="status"' in html
    assert 'aria-live="polite"' in html
    for variant in ("error", "warning", "success", "info", "default"):
        assert f"qs-alert-{variant}" in html
    assert 'role="alert"' not in html


def test_messages_escape_text_and_render_an_empty_region() -> None:
    html = render(
        "{% load qs_ui %}{% qs_messages %}",
        messages=[FakeMessage("info", "<script>")],
    )
    assert "&lt;script&gt;" in html
    assert "<script>" not in html

    empty = render("{% load qs_ui %}{% qs_messages %}")
    assert 'id="qs-messages"' in empty
    assert "qs-alert" not in empty


def test_new_tags_reject_attributes_outside_the_pass_through_contract() -> None:
    with pytest.raises(TemplateSyntaxError, match="unsupported attribute"):
        render(
            "{% load qs_ui %}{% qs_input attrs=attrs %}",
            attrs='onclick="alert(1)"',
        )
    with pytest.raises(TemplateSyntaxError, match="expected name=value"):
        render("{% load qs_ui %}{% qs_input attrs=attrs %}", attrs="hx-get")


@override_settings(QS_UI_EXTRA_VARIANTS={"button": ["brand"]})
def test_button_accepts_a_declared_extra_variant() -> None:
    html = render(
        '{% load qs_ui %}{% qs_button variant="brand" %}Save{% endqs_button %}'
    )
    assert 'class="qs-btn qs-btn-brand"' in html


@override_settings(QS_UI_EXTRA_VARIANTS={"badge": ["brand"]})
def test_badge_accepts_a_declared_extra_variant() -> None:
    html = render('{% load qs_ui %}{% qs_badge variant="brand" %}New{% endqs_badge %}')
    assert 'class="qs-badge qs-badge-brand"' in html


@override_settings(QS_UI_EXTRA_VARIANTS={"alert": ["brand"]})
def test_alert_accepts_a_declared_extra_variant() -> None:
    html = render('{% load qs_ui %}{% qs_alert variant="brand" %}x{% endqs_alert %}')
    assert 'class="qs-alert qs-alert-brand"' in html


@override_settings(QS_UI_EXTRA_VARIANTS={"button": ["brand"]})
def test_dropdown_trigger_accepts_a_declared_button_extra_variant() -> None:
    html = render(
        '{% load qs_ui %}{% qs_dropdown variant="brand" %}x{% endqs_dropdown %}'
    )
    assert "qs-btn-brand" in html


@override_settings(QS_UI_EXTRA_VARIANTS={"button": ["brand"]})
def test_configured_extra_variants_returns_the_declared_mapping() -> None:
    assert configured_extra_variants() == {"button": ("brand",)}


@override_settings(QS_UI_EXTRA_VARIANTS=["button"])
def test_extra_variants_refuse_a_non_mapping() -> None:
    with pytest.raises(ImproperlyConfigured, match="mapping"):
        render("{% load qs_ui %}{% qs_button %}Save{% endqs_button %}")


@override_settings(QS_UI_EXTRA_VARIANTS={"button": "brand"})
def test_extra_variants_refuse_a_bare_string() -> None:
    with pytest.raises(ImproperlyConfigured, match="sequence"):
        render("{% load qs_ui %}{% qs_button %}Save{% endqs_button %}")


@override_settings(QS_UI_EXTRA_VARIANTS={"button": ["Brand"]})
def test_extra_variants_refuse_an_invalid_class_suffix() -> None:
    with pytest.raises(ImproperlyConfigured, match="lowercase"):
        render("{% load qs_ui %}{% qs_button %}Save{% endqs_button %}")


@override_settings(QS_UI_EXTRA_VARIANTS={"button": ["sm"]})
def test_extra_variants_refuse_a_modifier_collision() -> None:
    with pytest.raises(ImproperlyConfigured, match="shadows"):
        render("{% load qs_ui %}{% qs_button %}Save{% endqs_button %}")


@override_settings(QS_UI_EXTRA_VARIANTS={"input": ["brand"]})
def test_extra_variants_refuse_a_component_without_variants() -> None:
    with pytest.raises(ImproperlyConfigured, match="no variant-bearing"):
        render("{% load qs_ui %}{% qs_button %}Save{% endqs_button %}")


@override_settings(QS_UI_EXTRA_VARIANTS={"missing": ["brand"]})
def test_extra_variants_refuse_an_unknown_component() -> None:
    with pytest.raises(ImproperlyConfigured, match="no variant-bearing"):
        render("{% load qs_ui %}{% qs_button %}Save{% endqs_button %}")


@override_settings(QS_UI_EXTRA_VARIANTS={"button": ["brand", "brand"]})
def test_extra_variants_refuse_a_duplicate() -> None:
    with pytest.raises(ImproperlyConfigured, match="duplicate"):
        render("{% load qs_ui %}{% qs_button %}Save{% endqs_button %}")


def test_layout_block_tags_keep_nested_blocks_visible_to_inheritance(tmp_path) -> None:
    """A block nested in qs_header/qs_main keeps block.super in a child template."""
    (tmp_path / "layout_parent.html").write_text(
        "{% load qs_ui %}"
        "{% qs_header %}{% block nav %}{% qs_header_nav %}"
        "default nav{% endqs_header_nav %}{% endblock %}{% endqs_header %}"
        "{% qs_main %}{% block content %}default content{% endblock %}{% endqs_main %}",
        encoding="utf-8",
    )
    (tmp_path / "layout_child.html").write_text(
        '{% extends "layout_parent.html" %}'
        "{% block nav %}{{ block.super }} child nav{% endblock %}"
        "{% block content %}{{ block.super }} child content{% endblock %}",
        encoding="utf-8",
    )

    engine = Engine(
        dirs=[str(tmp_path)],
        libraries={"qs_ui": "quickscale_ui.templatetags.qs_ui"},
    )
    rendered = engine.get_template("layout_child.html").render(Context({}))

    assert "qs-header-nav" in rendered
    assert "default nav" in rendered
    assert "child nav" in rendered
    assert "default content" in rendered
    assert "child content" in rendered
