"""Contract tests for the kit v1 interactive and app widgets."""

from __future__ import annotations

import re

import pytest
from django.template import Context, Template, TemplateSyntaxError


def render(source: str, **context: object) -> str:
    """Render one template fragment with the given context."""
    return Template(source).render(Context(context))


def test_dialog_renders_the_modal_contract() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_dialog id="invite" trigger="Invite" title="Invite a teammate" '
        'description="They get an email." %}'
        "{% qs_dialog_body %}Body{% endqs_dialog_body %}"
        "{% qs_dialog_footer %}Actions{% endqs_dialog_footer %}"
        "{% endqs_dialog %}"
    )
    assert 'data-qs-dialog="invite"' in html
    assert 'x-data="qsDialog"' in html
    assert 'aria-haspopup="dialog"' in html
    assert 'aria-controls="invite"' in html
    assert 'id="invite-title">Invite a teammate</h2>' in html
    assert 'aria-describedby="invite-description"' in html
    assert 'class="qs-dialog-body">Body</div>' in html
    assert 'class="qs-dialog-footer">Actions</div>' in html
    assert 'aria-label="Close"' in html
    assert 'data-state="closed"' in html
    assert "<dialog" in html


def test_dialog_generates_unique_ids_and_accepts_trigger_variants() -> None:
    html = render(
        "{% load qs_ui %}"
        "{% qs_dialog trigger='A' title='A' %}{% endqs_dialog %}"
        "{% qs_dialog trigger='B' title='B' trigger_variant='primary' %}"
        "{% endqs_dialog %}"
    )
    ids = re.findall(r'aria-controls="([^"]+)"', html)
    assert len(ids) == 2
    assert len(set(ids)) == 2
    assert "qs-btn-primary qs-dialog-trigger" in html


def test_dialog_refuses_missing_contract_fields() -> None:
    with pytest.raises(TemplateSyntaxError, match="trigger is required"):
        render("{% load qs_ui %}{% qs_dialog title='T' %}{% endqs_dialog %}")
    with pytest.raises(TemplateSyntaxError, match="title is required"):
        render("{% load qs_ui %}{% qs_dialog trigger='Open' %}{% endqs_dialog %}")
    with pytest.raises(TemplateSyntaxError, match="unknown variant"):
        render(
            "{% load qs_ui %}"
            "{% qs_dialog trigger='Open' title='T' trigger_variant='brand' %}"
            "{% endqs_dialog %}"
        )
    with pytest.raises(TemplateSyntaxError, match="invalid id"):
        render(
            "{% load qs_ui %}"
            "{% qs_dialog id='bad id' trigger='Open' title='T' %}"
            "{% endqs_dialog %}"
        )


def test_tabs_render_the_apg_contract_and_selected_state() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_tabs id="settings" %}'
        '{% qs_tabs_list label="Settings" %}'
        '{% qs_tabs_trigger for_id="settings" target="general" selected=True %}'
        "General{% endqs_tabs_trigger %}"
        '{% qs_tabs_trigger for_id="settings" target="billing" %}Billing'
        "{% endqs_tabs_trigger %}"
        "{% endqs_tabs_list %}"
        '{% qs_tabs_content for_id="settings" target="general" selected=True %}'
        "General panel{% endqs_tabs_content %}"
        '{% qs_tabs_content for_id="settings" target="billing" %}Billing panel'
        "{% endqs_tabs_content %}"
        "{% endqs_tabs %}"
    )
    assert 'x-data="qsTabs"' in html
    assert 'role="tablist" aria-label="Settings"' in html
    assert 'id="settings-general-tab"' in html
    assert 'aria-controls="settings-general-panel"' in html
    assert 'aria-selected="true"' in html
    assert 'data-state="active"' in html
    assert 'tabindex="0"' in html
    assert 'aria-selected="false"' in html
    assert 'data-state="inactive"' in html
    assert 'tabindex="-1"' in html
    assert 'id="settings-billing-panel"' in html
    assert 'aria-labelledby="settings-billing-tab"' in html
    assert " hidden" in html


def test_tabs_refuse_missing_or_unsafe_identifiers() -> None:
    with pytest.raises(TemplateSyntaxError, match="id is required"):
        render("{% load qs_ui %}{% qs_tabs %}{% endqs_tabs %}")
    with pytest.raises(TemplateSyntaxError, match="for_id is required"):
        render(
            "{% load qs_ui %}{% qs_tabs_trigger target='general' %}General"
            "{% endqs_tabs_trigger %}"
        )
    with pytest.raises(TemplateSyntaxError, match="target is required"):
        render(
            "{% load qs_ui %}{% qs_tabs_content for_id='settings' %}Panel"
            "{% endqs_tabs_content %}"
        )
    with pytest.raises(TemplateSyntaxError, match="invalid id"):
        render("{% load qs_ui %}{% qs_tabs id='bad id' %}{% endqs_tabs %}")


def test_toast_region_and_toast_render_their_live_contract() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_toast_region label="Alerts" %}'
        '{% qs_toast id="saved" title="Saved" description="Changes are live." '
        'role="alert" duration=0 %}Action{% endqs_toast %}'
        "{% endqs_toast_region %}"
    )
    assert 'class="qs-toast-region" role="region" aria-label="Alerts"' in html
    assert 'id="saved"' in html
    assert 'role="alert"' in html
    assert 'data-state="open"' in html
    assert 'data-qs-duration="0"' in html
    assert 'x-data="qsToast"' in html
    assert 'class="qs-toast-title">Saved</div>' in html
    assert 'class="qs-toast-description">Changes are live.</div>' in html
    assert 'aria-label="Dismiss"' in html
    assert "Action" in html


def test_toast_refuses_bad_roles_and_durations() -> None:
    with pytest.raises(TemplateSyntaxError, match="title is required"):
        render("{% load qs_ui %}{% qs_toast %}{% endqs_toast %}")
    with pytest.raises(TemplateSyntaxError, match="unknown role"):
        render(
            "{% load qs_ui %}{% qs_toast title='Saved' role='banner' %}"
            "{% endqs_toast %}"
        )
    with pytest.raises(TemplateSyntaxError, match="must not be negative"):
        render(
            "{% load qs_ui %}{% qs_toast title='Saved' duration=-1 %}{% endqs_toast %}"
        )


def test_table_renders_the_container_sections_and_selected_row() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_table caption="Invoices" %}'
        "{% qs_table_header %}{% qs_table_row %}"
        "{% qs_table_head %}Invoice{% endqs_table_head %}"
        "{% endqs_table_row %}{% endqs_table_header %}"
        "{% qs_table_body %}{% qs_table_row selected=True %}"
        "{% qs_table_cell colspan=2 %}Acme{% endqs_table_cell %}"
        "{% endqs_table_row %}{% endqs_table_body %}"
        "{% qs_table_footer %}{% qs_table_row %}"
        "{% qs_table_cell %}Total{% endqs_table_cell %}"
        "{% endqs_table_row %}{% endqs_table_footer %}"
        "{% endqs_table %}"
    )
    assert 'class="qs-table-wrap"' in html
    assert '<table class="qs-table">' in html
    assert '<caption class="qs-table-caption">Invoices</caption>' in html
    assert '<thead class="qs-table-header">' in html
    assert '<tbody class="qs-table-body">' in html
    assert '<tfoot class="qs-table-footer">' in html
    assert '<tr class="qs-table-row" data-state="selected">' in html
    assert '<th class="qs-table-head" scope="col">Invoice</th>' in html
    assert '<td class="qs-table-cell" colspan="2">Acme</td>' in html


def test_table_refuses_invalid_scope_and_spans() -> None:
    with pytest.raises(TemplateSyntaxError, match="unknown scope"):
        render(
            "{% load qs_ui %}{% qs_table_head scope='column' %}Name"
            "{% endqs_table_head %}"
        )
    with pytest.raises(TemplateSyntaxError, match="must be positive"):
        render(
            "{% load qs_ui %}{% qs_table_cell colspan=0 %}Name{% endqs_table_cell %}"
        )


def test_empty_state_renders_its_parts_and_requires_content() -> None:
    html = render(
        "{% load qs_ui %}"
        "{% qs_empty %}"
        "{% qs_empty_icon %}<svg></svg>{% endqs_empty_icon %}"
        "{% qs_empty_title %}No projects yet{% endqs_empty_title %}"
        "{% qs_empty_description %}Create one.{% endqs_empty_description %}"
        "{% qs_empty_actions %}Actions{% endqs_empty_actions %}"
        "{% endqs_empty %}"
    )
    assert '<div class="qs-empty">' in html
    assert '<div class="qs-empty-icon" aria-hidden="true">' in html
    assert '<p class="qs-empty-title">No projects yet</p>' in html
    assert '<p class="qs-empty-description">Create one.</p>' in html
    assert '<div class="qs-empty-actions">Actions</div>' in html

    with pytest.raises(TemplateSyntaxError, match="content is required"):
        render("{% load qs_ui %}{% qs_empty_title %} {% endqs_empty_title %}")


def test_loading_renders_a_status_and_opts_into_the_htmx_hook() -> None:
    html = render("{% load qs_ui %}{% qs_loading %}")

    assert 'class="qs-loading"' in html
    assert 'role="status"' in html
    assert 'class="qs-loading-spinner"' in html
    assert ">Loading</span>" in html

    htmx = render("{% load qs_ui %}{% qs_loading htmx=True label='Fetching' %}")

    assert 'class="qs-loading htmx-indicator"' in htmx
    assert ">Fetching</span>" in htmx


def test_avatar_renders_the_image_and_the_initials_fallback() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_avatar src="/ada.png" alt="Ada Lovelace" initials="AL" %}'
        '{% qs_avatar initials="GH" label="Grace Hopper" %}'
    )

    assert (
        'class="qs-avatar" data-state="loaded" role="img" aria-label="Ada Lovelace"'
        in html
    )
    assert '<img class="qs-avatar-image" src="/ada.png" alt=""' in html
    assert 'class="qs-avatar-fallback"' in html
    assert 'data-state="fallback" role="img" aria-label="Grace Hopper"' in html
    assert 'aria-hidden="true">GH</span>' in html


def test_avatar_alt_supplies_the_accessible_name_in_both_states() -> None:
    html = render(
        "{% load qs_ui %}"
        "{% qs_avatar src='/missing.png' alt='Grace Hopper' initials='GH' %}"
    )

    assert 'role="img" aria-label="Grace Hopper"' in html
    assert 'alt=""' in html


def test_avatar_refuses_a_missing_name_or_initials() -> None:
    with pytest.raises(TemplateSyntaxError, match="initials is required"):
        render("{% load qs_ui %}{% qs_avatar src='/ada.png' alt='Ada' %}")
    with pytest.raises(TemplateSyntaxError, match="alt or label is required"):
        render("{% load qs_ui %}{% qs_avatar src='/ada.png' initials='AL' %}")


def test_breadcrumb_renders_the_landmark_and_current_page() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_breadcrumb label="You are here" %}'
        '{% qs_breadcrumb_link href="/" %}Home{% endqs_breadcrumb_link %}'
        "{% qs_breadcrumb_separator %}"
        "{% qs_breadcrumb_page %}Settings{% endqs_breadcrumb_page %}"
        "{% endqs_breadcrumb %}"
    )
    assert '<nav class="qs-breadcrumb" aria-label="You are here">' in html
    assert '<ol class="qs-breadcrumb-list">' in html
    assert '<a class="qs-breadcrumb-link" href="/">Home</a>' in html
    assert (
        'class="qs-breadcrumb-separator" role="presentation" aria-hidden="true"' in html
    )
    assert 'class="qs-breadcrumb-page" aria-current="page">Settings' in html


def test_breadcrumb_link_requires_a_destination() -> None:
    with pytest.raises(TemplateSyntaxError, match="href is required"):
        render(
            "{% load qs_ui %}{% qs_breadcrumb_link %}Home{% endqs_breadcrumb_link %}"
        )


def test_widgets_escape_untrusted_text_and_forward_validated_attributes() -> None:
    html = render(
        "{% load qs_ui %}"
        '{% qs_dialog id="invite" trigger=trigger title=title attrs="hx-get=/x" %}'
        "{% endqs_dialog %}"
        "{% qs_toast title=title description=description %}{% endqs_toast %}"
        "{% qs_empty_title %}{{ title }}{% endqs_empty_title %}",
        trigger="<script>",
        title="<script>",
        description="<script>",
    )
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert 'hx-get="/x"' in html


def test_widgets_reject_attributes_outside_the_pass_through_contract() -> None:
    with pytest.raises(TemplateSyntaxError, match="unsupported attribute"):
        render(
            "{% load qs_ui %}{% qs_empty attrs=attrs %}{% endqs_empty %}",
            attrs='onclick="alert(1)"',
        )
