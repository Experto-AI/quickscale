"""Field feedback contract: help, errors and required state reach the control.

Every visible configured field associates its help text and errors with
its control (or, for a choice group, its fieldset) through the same
stable IDs and ``aria-describedby``/``aria-invalid`` attributes the kit's
Django form renderer emits, and equivalent scalar controls expose
``required`` to the browser while the service keeps enforcing it.  The
optionless boolean checkbox is the one deliberate exception: an
unchecked box submits the valid scalar ``"false"``, so it never carries
native ``required``.  Hidden fields stay outside the contract.
"""

from __future__ import annotations

from html.parser import HTMLParser

import pytest
from django.core.cache import cache
from django.urls import reverse

from quickscale_modules_forms.models import FormField
from quickscale_modules_orgs.current_org import org_scope

pytestmark = pytest.mark.django_db

_CHOICE_OPTIONS = [
    {"value": "low", "label": "Low"},
    {"value": "high", "label": "High"},
]

# Visible field names carrying help text, and the control each one renders.
_MATRIX_NAMES = (
    "full_name",
    "bio",
    "plan",
    "frequency",
    "opt_choice",
    "subscribe",
    "company",
)


@pytest.fixture(autouse=True)
def clear_forms_test_cache():
    """Keep throttle-backed submissions isolated across tests."""
    cache.clear()
    yield
    cache.clear()


def _field(form, **kwargs):
    """Create one active field on *form* inside its organization scope."""
    defaults = {
        "form": form,
        "organization": form.organization,
        "field_type": FormField.FieldType.TEXT,
        "label": "Field",
        "name": "field",
        "required": True,
        "order": 1,
        "help_text": "Help for the field.",
    }
    defaults.update(kwargs)
    with org_scope(form.organization):
        return FormField.all_objects.create(**defaults)


def _matrix_fields(form):
    """One field of every visible kind, each required except *company*."""
    _field(form, label="Name", name="full_name", order=1)
    _field(
        form,
        field_type=FormField.FieldType.TEXTAREA,
        label="Bio",
        name="bio",
        order=2,
    )
    _field(
        form,
        field_type=FormField.FieldType.SELECT,
        label="Plan",
        name="plan",
        order=3,
        options=_CHOICE_OPTIONS,
    )
    _field(
        form,
        field_type=FormField.FieldType.RADIO,
        label="Frequency",
        name="frequency",
        order=4,
        options=_CHOICE_OPTIONS,
    )
    _field(
        form,
        field_type=FormField.FieldType.CHECKBOX,
        label="Option choice",
        name="opt_choice",
        order=5,
        options=_CHOICE_OPTIONS,
    )
    _field(
        form,
        field_type=FormField.FieldType.CHECKBOX,
        label="Subscribe",
        name="subscribe",
        order=6,
    )
    _field(
        form,
        label="Company",
        name="company",
        order=7,
        required=False,
    )
    _field(
        form,
        field_type=FormField.FieldType.HIDDEN,
        label="Token",
        name="token",
        order=8,
        required=False,
    )


class _TagCollector(HTMLParser):
    """Collect start tags with their attributes for DOM assertions."""

    def __init__(self) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []

    def handle_starttag(self, tag, attrs) -> None:
        self.tags.append((tag, dict(attrs)))


def _parse(content: str) -> list[tuple[str, dict[str, str | None]]]:
    collector = _TagCollector()
    collector.feed(content)
    return collector.tags


def _controls(tags, name: str) -> list[dict[str, str | None]]:
    return [
        attrs
        for tag, attrs in tags
        if tag in {"input", "select", "textarea"} and attrs.get("name") == name
    ]


def _by_id(tags, element_id: str) -> list[tuple[str, dict[str, str | None]]]:
    return [(tag, attrs) for tag, attrs in tags if attrs.get("id") == element_id]


def _describedby(attrs: dict[str, str | None]) -> list[str]:
    return (attrs.get("aria-describedby") or "").split()


def _page_url(form) -> str:
    return reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})


def _assert_labels_resolve(tags, names) -> None:
    """Each fixture label's ``for`` resolves to exactly its own control."""
    for name in names:
        labels = [
            attrs
            for tag, attrs in tags
            if tag == "label" and attrs.get("for") == f"id_{name}"
        ]
        assert len(labels) == 1, name
        targets = _by_id(tags, f"id_{name}")
        assert len(targets) == 1, name
        assert targets[0][1].get("name") == name, name


class TestRenderedFeedback:
    """The rendered matrix associates help/errors and exposes required."""

    def test_help_is_linked_to_every_visible_control_or_group(self, client, form):
        _matrix_fields(form)

        content = client.get(_page_url(form)).content.decode()
        tags = _parse(content)

        for name in _MATRIX_NAMES:
            help_tag = _by_id(tags, f"id_{name}_helptext")
            assert len(help_tag) == 1, name
            assert "qs-field-help" in (help_tag[0][1].get("class") or ""), name
        # The hidden field stays outside the relationship contract.
        assert _by_id(tags, "id_token_helptext") == []
        assert "Help for the field." in content

    def test_grouped_fields_carry_describedby_on_the_fieldset(self, client, form):
        _matrix_fields(form)

        tags = _parse(client.get(_page_url(form)).content.decode())

        for name in ("frequency", "opt_choice"):
            fieldsets = [
                attrs
                for tag, attrs in tags
                if tag == "fieldset"
                and attrs.get("aria-describedby") == f"id_{name}_helptext"
            ]
            assert len(fieldsets) == 1, name
        # Scalar controls and the boolean checkbox carry it themselves.
        for name in ("full_name", "bio", "plan", "subscribe", "company"):
            controls = _controls(tags, name)
            assert controls, name
            assert _describedby(controls[0]) == [f"id_{name}_helptext"], name

    def test_required_reaches_the_browser_on_equivalent_scalars(self, client, form):
        _matrix_fields(form)

        tags = _parse(client.get(_page_url(form)).content.decode())

        for name in ("full_name", "bio", "plan", "frequency", "opt_choice"):
            controls = _controls(tags, name)
            assert controls, name
            assert all("required" in control for control in controls), name
        # Unchecked submits the valid scalar "false": no native required.
        subscribe = _controls(tags, "subscribe")
        assert subscribe and all("required" not in c for c in subscribe)
        optional = _controls(tags, "company")
        assert optional and all("required" not in c for c in optional)

    def test_no_control_is_invalid_before_any_error(self, client, form):
        _matrix_fields(form)

        tags = _parse(client.get(_page_url(form)).content.decode())

        for name in _MATRIX_NAMES:
            for control in _controls(tags, name):
                assert "aria-invalid" not in control, name

    def test_controls_stay_native_and_labelled_for_keyboard_use(self, client, form):
        _matrix_fields(form)

        content = client.get(_page_url(form)).content.decode()
        tags = _parse(content)

        for name in _MATRIX_NAMES:
            for control in _controls(tags, name):
                assert "tabindex" not in control, name
        for name in ("full_name", "bio", "plan", "company"):
            assert f'for="id_{name}"' in content, name
        assert '<legend class="qs-label">Frequency</legend>' in content
        assert '<legend class="qs-label">Option choice</legend>' in content
        # The boolean checkbox keeps its wrapping-label accessible name.
        assert '<label class="qs-checkbox-field">' in content

    def test_errors_link_to_their_controls_and_groups(self, client, form):
        _matrix_fields(form)

        response = client.post(_page_url(form), {})
        assert response.status_code == 422
        content = response.content.decode()
        tags = _parse(content)

        errored = ("full_name", "bio", "plan", "frequency", "opt_choice")
        for name in errored:
            errors = _by_id(tags, f"id_{name}_error")
            assert len(errors) == 1, name
            error_attrs = errors[0][1]
            assert "qs-alert-error" in (error_attrs.get("class") or ""), name
            assert error_attrs.get("role") == "alert", name
        assert "qs-alert-destructive" not in content

        # Scalar and boolean controls name help then error and flag invalid;
        # the unchecked boolean submitted "false" and is valid, so it names
        # help only.
        for name in ("full_name", "bio", "plan"):
            control = _controls(tags, name)[0]
            assert _describedby(control) == [
                f"id_{name}_helptext",
                f"id_{name}_error",
            ], name
            assert control.get("aria-invalid") == "true", name
        subscribe = _controls(tags, "subscribe")[0]
        assert _describedby(subscribe) == ["id_subscribe_helptext"]
        assert "aria-invalid" not in subscribe

        # Groups name both on the fieldset; every radio flags invalid.
        for name in ("frequency", "opt_choice"):
            fieldsets = [
                attrs
                for tag, attrs in tags
                if tag == "fieldset"
                and attrs.get("aria-describedby")
                == f"id_{name}_helptext id_{name}_error"
            ]
            assert len(fieldsets) == 1, name
            radios = _controls(tags, name)
            assert radios and all(
                radio.get("aria-invalid") == "true" for radio in radios
            ), name

        # The optional field names help only and stays valid.
        company = _controls(tags, "company")[0]
        assert _describedby(company) == ["id_company_helptext"]
        assert "aria-invalid" not in company

    def test_boolean_checkbox_error_flags_the_control(self, client, form):
        _field(
            form,
            field_type=FormField.FieldType.CHECKBOX,
            label="Subscribe",
            name="subscribe",
        )

        response = client.post(
            _page_url(form), {"subscribe": ["true", "true", "false"]}
        )

        assert response.status_code == 422
        tags = _parse(response.content.decode())
        control = _controls(tags, "subscribe")[0]
        assert _describedby(control) == [
            "id_subscribe_helptext",
            "id_subscribe_error",
        ]
        assert control.get("aria-invalid") == "true"
        assert len(_by_id(tags, "id_subscribe_error")) == 1

    def test_required_is_still_enforced_by_the_service(self, client, form):
        """Browser required is additive; the server refuses an empty POST."""
        _matrix_fields(form)

        response = client.post(_page_url(form), {})

        assert response.status_code == 422
        content = response.content.decode()
        for name in ("full_name", "bio", "plan", "frequency", "opt_choice"):
            assert f'id="id_{name}_error"' in content, name

    def test_feedback_ids_never_collide_with_control_ids(self, client, form):
        """Field names borrowing a feedback suffix keep every id unique."""
        _field(form, label="Backup email", name="email_helptext", order=1)
        _field(form, label="Old email", name="email_error", order=2)
        _field(
            form,
            label="Email",
            name="email",
            order=3,
            help_text="Your email address.",
        )

        get_tags = _parse(client.get(_page_url(form)).content.decode())
        email_control = _controls(get_tags, "email")[0]
        tokens = _describedby(email_control)
        assert len(tokens) == 1
        # The token names the help element, never the sibling control that
        # owns id_email_helptext as its control id.
        sibling = _by_id(get_tags, "id_email_helptext")
        assert len(sibling) == 1 and sibling[0][0] == "input"
        target = _by_id(get_tags, tokens[0])
        assert len(target) == 1
        assert "qs-field-help" in (target[0][1].get("class") or "")
        _assert_labels_resolve(get_tags, ("email_helptext", "email_error", "email"))

        response = client.post(_page_url(form), {})
        assert response.status_code == 422
        tags = _parse(response.content.decode())
        _assert_labels_resolve(tags, ("email_helptext", "email_error", "email"))
        tokens = _describedby(_controls(tags, "email")[0])
        assert len(tokens) == 2
        for token in tokens:
            targets = _by_id(tags, token)
            assert len(targets) == 1, token
        help_target = _by_id(tags, tokens[0])[0][1]
        error_target = _by_id(tags, tokens[1])[0][1]
        assert "qs-field-help" in (help_target.get("class") or "")
        assert "qs-alert-error" in (error_target.get("class") or "")

    def test_every_declared_input_type_renders_its_control(self, client, form):
        """Email/url/tel/number/date share the text input's feedback wiring."""
        declared = [
            (FormField.FieldType.EMAIL, "email_addr", "email"),
            (FormField.FieldType.URL, "site", "url"),
            (FormField.FieldType.TEL, "phone", "tel"),
            (FormField.FieldType.NUMBER, "amount", "number"),
            (FormField.FieldType.DATE, "day", "date"),
        ]
        for order, (field_type, name, _input_type) in enumerate(declared, start=1):
            _field(form, field_type=field_type, label=name, name=name, order=order)

        tags = _parse(client.get(_page_url(form)).content.decode())
        for _field_type, name, input_type in declared:
            control = _controls(tags, name)[0]
            assert control.get("type") == input_type, name
            assert "required" in control, name
            assert _describedby(control) == [f"id_{name}_helptext"], name

        response = client.post(
            _page_url(form),
            {
                "email_addr": "not-an-email",
                "site": "not a url",
                "phone": "+1 (555) 010-2030",
                "amount": "abc",
                "day": "not-a-date",
            },
        )

        assert response.status_code == 422
        tags = _parse(response.content.decode())
        for name in ("email_addr", "site", "amount", "day"):
            control = _controls(tags, name)[0]
            assert control.get("aria-invalid") == "true", name
            assert _describedby(control) == [
                f"id_{name}_helptext",
                f"id_{name}_error",
            ], name
        phone = _controls(tags, "phone")[0]
        assert "aria-invalid" not in phone
        assert _describedby(phone) == ["id_phone_helptext"]
