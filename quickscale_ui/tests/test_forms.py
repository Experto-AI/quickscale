"""Contract tests for the QuickScale form renderer."""

from __future__ import annotations

import pytest
from django import forms
from django.template import Context, Template
from django.test import override_settings

from quickscale_ui.forms import (
    QuickScaleFormRenderer,
    kit_control_class,
)


class DemoForm(forms.Form):
    """One field per control kind the kit styles."""

    name = forms.CharField(help_text="Your full name.")
    email = forms.EmailField()
    bio = forms.CharField(widget=forms.Textarea, required=False)
    plan = forms.ChoiceField(choices=[("free", "Free"), ("pro", "Pro")])
    terms = forms.BooleanField(label="I agree")
    tags = forms.MultipleChoiceField(
        choices=[("a", "A"), ("b", "B")],
        widget=forms.CheckboxSelectMultiple,
        required=False,
    )
    frequency = forms.ChoiceField(
        choices=[("d", "Daily"), ("w", "Weekly")],
        widget=forms.RadioSelect,
    )
    attachment = forms.FileField(required=False)


def render_form(form: forms.BaseForm, source: str = "{{ form }}") -> str:
    """Render a form through the configured kit renderer."""
    return Template(source).render(Context({"form": form}))


def test_the_configured_renderer_is_the_kit_renderer() -> None:
    assert isinstance(DemoForm().renderer, QuickScaleFormRenderer)


def test_form_renders_every_control_on_a_kit_class() -> None:
    html = render_form(DemoForm())
    assert 'class="qs-input"' in html
    assert 'class="qs-textarea"' in html
    assert 'class="qs-select"' in html
    assert 'class="qs-checkbox"' in html
    assert 'class="qs-radio"' in html
    assert 'type="file"' in html
    assert 'class="qs-field"' in html
    assert 'class="qs-label"' in html
    assert 'class="qs-checkbox-field"' in html
    assert 'class="qs-radio-field"' in html


def test_form_groups_a_field_with_its_label_and_help_text() -> None:
    html = render_form(DemoForm())
    assert '<label class="qs-label" for="id_name">Name</label>' in html
    assert (
        '<div class="qs-field-help" id="id_name_helptext">Your full name.</div>' in html
    )
    assert 'aria-describedby="id_name_helptext"' in html


def test_choice_fieldset_renders_the_group_legend() -> None:
    html = render_form(DemoForm())
    assert '<fieldset class="qs-field">' in html
    assert '<legend class="qs-label">Frequency</legend>' in html
    assert '<span class="qs-radio-indicator"' in html
    assert 'class="qs-radio-dot"' in html


def test_invalid_form_renders_kit_error_alerts() -> None:
    html = render_form(DemoForm(data={"name": ""}))
    assert 'class="qs-alert qs-alert-error"' in html
    assert 'role="alert"' in html
    assert 'id="id_name_error"' in html
    assert 'aria-invalid="true"' in html
    assert "This field is required." in html


def test_non_field_errors_render_at_the_top_of_the_form() -> None:
    class NonFieldForm(forms.Form):
        name = forms.CharField()

        def clean(self) -> dict[str, object]:
            raise forms.ValidationError("Form-level problem")

    html = render_form(NonFieldForm(data={"name": "ok"}))
    assert "Form-level problem" in html
    assert html.index("qs-alert-error") < html.index("qs-field")


def test_caller_supplied_widget_class_is_kept_after_the_kit_class() -> None:
    class ExtraClassForm(forms.Form):
        name = forms.CharField(widget=forms.TextInput(attrs={"class": "tracking-wide"}))

    html = render_form(ExtraClassForm())
    assert 'class="qs-input tracking-wide"' in html


def test_hidden_field_renders_without_a_kit_control() -> None:
    class HiddenForm(forms.Form):
        token = forms.CharField(widget=forms.HiddenInput)

    html = render_form(HiddenForm())
    assert 'type="hidden"' in html
    assert "qs-input" not in html


def test_split_datetime_styles_each_subwidget() -> None:
    class SplitForm(forms.Form):
        when = forms.SplitDateTimeField()

    html = render_form(SplitForm())
    assert html.count('class="qs-input"') == 2
    assert '<legend class="qs-label">When</legend>' in html


def test_select_date_styles_all_three_selects() -> None:
    class DateForm(forms.Form):
        born = forms.DateField(widget=forms.SelectDateWidget)

    html = render_form(DateForm())
    assert html.count('class="qs-select"') == 3


def test_kit_control_class_covers_the_widget_kinds() -> None:
    assert kit_control_class(forms.HiddenInput()) == ""
    assert kit_control_class(forms.CheckboxInput()) == "qs-checkbox"
    assert kit_control_class(forms.CheckboxSelectMultiple()) == "qs-checkbox"
    assert kit_control_class(forms.RadioSelect()) == "qs-radio"
    assert kit_control_class(forms.Select()) == "qs-select"
    assert kit_control_class(forms.Textarea()) == "qs-textarea"
    assert kit_control_class(forms.TextInput()) == "qs-input"
    assert kit_control_class(forms.SplitDateTimeWidget()) == "qs-input"
    assert kit_control_class(forms.SelectDateWidget()) == "qs-select"


def test_allauth_login_form_renders_on_the_kit_classes() -> None:
    from allauth.account.forms import LoginForm

    form = LoginForm()
    html = render_form(form, "{{ form.as_p }}")
    assert 'class="qs-input"' in html
    assert '<label class="qs-label" for="id_login">' in html
    assert 'type="password"' in html
    assert 'class="qs-checkbox"' in html
    assert 'class="qs-checkbox-field"' in html


def test_allauth_password_help_keeps_block_html_inside_its_container() -> None:
    from allauth.account.forms import SignupForm

    validators = [
        {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"}
    ]
    with override_settings(AUTH_PASSWORD_VALIDATORS=validators):
        html = render_form(SignupForm(), "{{ form.as_p }}")
    assert '<div class="qs-field-help" id="id_password1_helptext"><ul>' in html
    assert "</ul></div>" in html
    assert '<p class="qs-field-help"' not in html


def test_renderer_does_not_depend_on_the_project_template_engine() -> None:
    with override_settings(TEMPLATES=[]):
        html = DemoForm().render()
    assert 'class="qs-input"' in html


@pytest.mark.parametrize("variant", ["", "x"])
def test_p_and_div_form_templates_render_the_same_fields(variant: str) -> None:
    source = "{{ form }}" if not variant else "{{ form.as_p }}"
    html = render_form(DemoForm(), source)
    assert html.count('class="qs-field"') >= 5
    assert 'class="qs-label"' in html
