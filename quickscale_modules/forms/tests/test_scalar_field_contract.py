"""Scalar field contract: exclusive choice, typed values, reserved names.

A field backed by a scalar answer offers exclusive selection and rejects
an over-cardinality submission instead of silently keeping one value;
invalid typed values are rejected by the common service both entry
points share; the honeypot's internal name is reserved at configuration
time.  Boolean checkbox and legacy stored-string shapes are unchanged.
"""

from __future__ import annotations

import os
import re

import pytest
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.http import QueryDict
from django.test import RequestFactory, override_settings
from django.urls import reverse

from quickscale_modules_forms import services
from quickscale_modules_forms.models import (
    HONEYPOT_FIELD_NAME,
    Form,
    FormField,
    FormFieldValue,
    FormSubmission,
)
from quickscale_modules_forms.serializers import FormSubmissionCreateSerializer
from quickscale_modules_orgs.current_org import org_scope
from quickscale_modules_orgs.models import Organization

pytestmark = pytest.mark.django_db

_CHOICE_OPTIONS = [
    {"value": "low", "label": "Low"},
    {"value": "high", "label": "High"},
]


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
    }
    defaults.update(kwargs)
    with org_scope(form.organization):
        return FormField.all_objects.create(**defaults)


def _choice_field(form, field_type=FormField.FieldType.CHECKBOX):
    return _field(
        form,
        field_type=field_type,
        label="Choice",
        name="choice",
        options=_CHOICE_OPTIONS,
    )


def _errors(form, data):
    with org_scope(form.organization):
        return services.submission_errors(form=form, data=data)


def _submission_count(form):
    with org_scope(form.organization):
        return FormSubmission.all_objects.filter(form=form).count()


def _latest_value(form, field_name):
    with org_scope(form.organization):
        row = (
            FormFieldValue.all_objects.filter(
                submission__form=form, field_name=field_name
            )
            .order_by("-pk")
            .first()
        )
    return None if row is None else row.value


class TestServiceMultipleValues:
    """Over-cardinality submissions are rejected, never collapsed."""

    @pytest.mark.parametrize(
        "field_type",
        [
            FormField.FieldType.SELECT,
            FormField.FieldType.RADIO,
            FormField.FieldType.CHECKBOX,
        ],
    )
    def test_choice_field_rejects_several_values(self, form, field_type):
        _choice_field(form, field_type=field_type)
        assert _errors(form, {"choice": ["low", "high"]}) == {
            "choice": ["Choose only one option."]
        }

    def test_choice_field_accepts_one_declared_value(self, form):
        _choice_field(form)
        assert _errors(form, {"choice": "low"}) == {}

    def test_text_field_rejects_several_values(self, form):
        _field(form, name="full_name")
        assert _errors(form, {"full_name": ["Ada", "Lovelace"]}) == {
            "full_name": ["This field must be text."]
        }

    def test_querydict_repeated_parameters_are_not_collapsed(self, form):
        _choice_field(form)
        data = QueryDict("choice=low&choice=high")
        assert _errors(form, data) == {"choice": ["Choose only one option."]}

    def test_serializer_path_rejects_repeated_parameters(self, form):
        _choice_field(form)
        serializer = FormSubmissionCreateSerializer(
            data=QueryDict("choice=low&choice=high"), context={"form": form}
        )
        with org_scope(form.organization):
            assert serializer.is_valid() is False
        assert serializer.errors["choice"] == ["Choose only one option."]

    def test_boolean_checkbox_list_is_rejected_on_the_json_shape(self, form):
        _field(
            form,
            field_type=FormField.FieldType.CHECKBOX,
            label="Subscribe",
            name="subscribe",
        )
        assert _errors(form, {"subscribe": ["true", "false"]}) == {
            "subscribe": ["This field must be text."]
        }


class TestServiceTypedValues:
    """Number, date and URL values are type-checked in the common service."""

    @pytest.mark.parametrize("value", ["42", "-3.5", "0", "1e3", ".5"])
    def test_number_accepts_numeric_strings(self, form, value):
        _field(form, field_type=FormField.FieldType.NUMBER, name="amount")
        assert _errors(form, {"amount": value}) == {}

    @pytest.mark.parametrize(
        "value",
        [
            "abc",
            "12a",
            "NaN",
            "Infinity",
            "1_000",
            "1,000",
            "--1",
            "1e999999999999999999999",
            "1e-999999999999999999999",
        ],
    )
    def test_number_rejects_non_numeric_strings(self, form, value):
        _field(form, field_type=FormField.FieldType.NUMBER, name="amount")
        assert _errors(form, {"amount": value}) == {"amount": ["Enter a number."]}

    def test_number_bounds_from_validation_rules(self, form):
        _field(
            form,
            field_type=FormField.FieldType.NUMBER,
            name="amount",
            validation_rules={"min": 2, "max": 10},
        )
        assert _errors(form, {"amount": "1"}) == {
            "amount": ["This field must be at least 2."]
        }
        assert _errors(form, {"amount": "11"}) == {
            "amount": ["This field must be at most 10."]
        }
        assert _errors(form, {"amount": "5"}) == {}

    @pytest.mark.parametrize("value", ["2026-12-13", "2024-02-29"])
    def test_date_accepts_iso_dates(self, form, value):
        _field(form, field_type=FormField.FieldType.DATE, name="day")
        assert _errors(form, {"day": value}) == {}

    @pytest.mark.parametrize(
        "value", ["2026-13-01", "2026-02-30", "13/12/2026", "not-a-date"]
    )
    def test_date_rejects_non_dates(self, form, value):
        _field(form, field_type=FormField.FieldType.DATE, name="day")
        assert _errors(form, {"day": value}) == {"day": ["Enter a valid date."]}

    def test_url_accepts_a_url(self, form):
        _field(form, field_type=FormField.FieldType.URL, name="site")
        assert _errors(form, {"site": "https://example.com/path?q=1"}) == {}

    @pytest.mark.parametrize("value", ["not a url", "example", "http://", "://x"])
    def test_url_rejects_non_urls(self, form, value):
        _field(form, field_type=FormField.FieldType.URL, name="site")
        assert _errors(form, {"site": value}) == {"site": ["Enter a valid URL."]}

    def test_tel_has_no_intrinsic_format_to_enforce(self, form):
        _field(form, field_type=FormField.FieldType.TEL, name="phone")
        assert _errors(form, {"phone": "+1 (555) 010-2030"}) == {}

    def test_empty_optional_typed_values_stay_accepted(self, form):
        _field(
            form,
            field_type=FormField.FieldType.NUMBER,
            name="amount",
            required=False,
        )
        _field(
            form,
            field_type=FormField.FieldType.URL,
            name="site",
            required=False,
            order=2,
        )
        assert _errors(form, {"amount": "", "site": ""}) == {}
        assert _errors(form, {}) == {}


class TestJsonEntryPoint:
    """The JSON adapter rejects over-cardinality and bad typed values."""

    def test_choice_list_is_a_400_and_writes_nothing(self, api_client, form):
        _choice_field(form)
        url = reverse("quickscale_forms:form_submit", kwargs={"slug": form.slug})

        response = api_client.post(url, data={"choice": ["low", "high"]}, format="json")

        assert response.status_code == 400
        assert response.data["error"]["fields"] == {
            "choice": ["Choose only one option."]
        }
        assert _submission_count(form) == 0

    def test_duplicate_json_members_are_a_400_and_write_nothing(self, api_client, form):
        """A raw body repeating a field is refused before the parser collapses it."""
        _choice_field(form)
        url = reverse("quickscale_forms:form_submit", kwargs={"slug": form.slug})

        response = api_client.post(
            url,
            data='{"choice": "low", "choice": "high"}',
            content_type="application/json",
        )

        assert response.status_code == 400
        assert response.data["error"]["fields"] == {
            "non_field_errors": ["Submit the field `choice` only once."]
        }
        assert _submission_count(form) == 0

    def test_duplicate_json_members_in_utf16_are_a_400_and_write_nothing(
        self, api_client, form
    ):
        """Duplicate refusal follows DRF's negotiated charset, not only UTF-8."""
        _choice_field(form)
        url = reverse("quickscale_forms:form_submit", kwargs={"slug": form.slug})
        body = '{"choice": "low", "choice": "high"}'.encode("utf-16")

        response = api_client.post(
            url, data=body, content_type="application/json; charset=utf-16"
        )

        assert response.status_code == 400
        assert response.data["error"]["fields"] == {
            "non_field_errors": ["Submit the field `choice` only once."]
        }
        assert _submission_count(form) == 0

    def test_duplicate_json_members_mixed_case_media_type_are_a_400(
        self, api_client, form
    ):
        """Media-type matching is case-insensitive, like DRF negotiation."""
        _choice_field(form)
        url = reverse("quickscale_forms:form_submit", kwargs={"slug": form.slug})
        body = '{"choice": "low", "choice": "high"}'.encode("utf-16")

        response = api_client.post(
            url, data=body, content_type="Application/JSON; charset=utf-16"
        )

        assert response.status_code == 400
        assert response.data["error"]["fields"] == {
            "non_field_errors": ["Submit the field `choice` only once."]
        }
        assert _submission_count(form) == 0

    def test_single_answer_mixed_case_media_type_is_stored(self, api_client, form):
        _choice_field(form)
        url = reverse("quickscale_forms:form_submit", kwargs={"slug": form.slug})
        body = '{"choice": "low"}'.encode("utf-16")

        response = api_client.post(
            url, data=body, content_type="Application/JSON; charset=utf-16"
        )

        assert response.status_code == 201
        assert _latest_value(form, "choice") == "low"

    def test_single_utf16_answer_is_stored(self, api_client, form):
        _choice_field(form)
        url = reverse("quickscale_forms:form_submit", kwargs={"slug": form.slug})
        body = '{"choice": "low"}'.encode("utf-16")

        response = api_client.post(
            url, data=body, content_type="application/json; charset=utf-16"
        )

        assert response.status_code == 201
        assert _latest_value(form, "choice") == "low"

    def test_out_of_range_exponent_is_a_400_and_writes_nothing(self, api_client, form):
        """A numeric string Decimal cannot represent is a field error, not a 500."""
        _field(form, field_type=FormField.FieldType.NUMBER, name="amount")
        url = reverse("quickscale_forms:form_submit", kwargs={"slug": form.slug})

        response = api_client.post(
            url, data={"amount": "1e999999999999999999999"}, format="json"
        )

        assert response.status_code == 400
        assert response.data["error"]["fields"] == {"amount": ["Enter a number."]}
        assert _submission_count(form) == 0

    def test_valid_date_and_url_are_stored_verbatim(self, api_client, form):
        _field(form, field_type=FormField.FieldType.DATE, name="day")
        _field(form, field_type=FormField.FieldType.URL, name="site", order=2)
        url = reverse("quickscale_forms:form_submit", kwargs={"slug": form.slug})

        response = api_client.post(
            url,
            data={"day": "2026-12-13", "site": "https://example.com/path?q=1"},
            format="json",
        )

        assert response.status_code == 201
        assert _latest_value(form, "day") == "2026-12-13"
        assert _latest_value(form, "site") == "https://example.com/path?q=1"

    def test_valid_choice_and_number_are_stored_as_strings(self, api_client, form):
        _choice_field(form)
        _field(form, field_type=FormField.FieldType.NUMBER, name="amount", order=2)
        url = reverse("quickscale_forms:form_submit", kwargs={"slug": form.slug})

        response = api_client.post(
            url, data={"choice": "low", "amount": "42"}, format="json"
        )

        assert response.status_code == 201
        assert _latest_value(form, "choice") == "low"
        assert _latest_value(form, "amount") == "42"

    @pytest.mark.parametrize(
        "field_type,name,value",
        [
            (FormField.FieldType.NUMBER, "amount", "abc"),
            (FormField.FieldType.DATE, "day", "not-a-date"),
            (FormField.FieldType.URL, "site", "not a url"),
        ],
    )
    def test_invalid_typed_value_is_a_400_and_writes_nothing(
        self, api_client, form, field_type, name, value
    ):
        _field(form, field_type=field_type, name=name)
        url = reverse("quickscale_forms:form_submit", kwargs={"slug": form.slug})

        response = api_client.post(url, data={name: value}, format="json")

        assert response.status_code == 400
        assert name in response.data["error"]["fields"]
        assert _submission_count(form) == 0


class TestHtmlEntryPoint:
    """The form page rejects repeats and bad types through the same service."""

    def _page_url(self, form):
        return reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})

    def test_repeated_choice_parameters_are_a_422_and_write_nothing(self, client, form):
        _choice_field(form)

        response = client.post(self._page_url(form), {"choice": ["low", "high"]})

        assert response.status_code == 422
        assert "Choose only one option." in response.content.decode()
        assert _submission_count(form) == 0

    def test_repeated_text_parameters_are_a_422_and_write_nothing(self, client, form):
        _field(form, name="full_name")

        response = client.post(self._page_url(form), {"full_name": ["Ada", "Lovelace"]})

        assert response.status_code == 422
        assert _submission_count(form) == 0

    def test_single_choice_value_through_html_is_stored(self, client, form):
        _choice_field(form)

        response = client.post(self._page_url(form), {"choice": "low"})

        assert response.status_code == 303
        assert _latest_value(form, "choice") == "low"

    def test_invalid_number_through_html_is_a_422(self, client, form):
        _field(form, field_type=FormField.FieldType.NUMBER, name="amount")

        response = client.post(self._page_url(form), {"amount": "abc"})

        assert response.status_code == 422
        assert "Enter a number." in response.content.decode()
        assert _submission_count(form) == 0

    def test_valid_number_through_html_is_stored_verbatim(self, client, form):
        _field(form, field_type=FormField.FieldType.NUMBER, name="amount")

        response = client.post(self._page_url(form), {"amount": "-3.5"})

        assert response.status_code == 303
        assert _latest_value(form, "amount") == "-3.5"

    def test_valid_date_and_url_through_html_are_stored_verbatim(self, client, form):
        _field(form, field_type=FormField.FieldType.DATE, name="day")
        _field(form, field_type=FormField.FieldType.URL, name="site", order=2)

        response = client.post(
            self._page_url(form),
            {"day": "2026-12-13", "site": "https://example.com/path?q=1"},
        )

        assert response.status_code == 303
        assert _latest_value(form, "day") == "2026-12-13"
        assert _latest_value(form, "site") == "https://example.com/path?q=1"

    @pytest.mark.parametrize(
        "field_type,name,value,message",
        [
            (FormField.FieldType.DATE, "day", "not-a-date", "Enter a valid date."),
            (FormField.FieldType.URL, "site", "not a url", "Enter a valid URL."),
        ],
    )
    def test_invalid_typed_value_through_html_is_a_422(
        self, client, form, field_type, name, value, message
    ):
        _field(form, field_type=field_type, name=name)

        response = client.post(self._page_url(form), {name: value})

        assert response.status_code == 422
        assert message in response.content.decode()
        assert _submission_count(form) == 0

    def test_repeated_boolean_shapes_other_than_the_shipped_pair_are_a_422(
        self, client, form
    ):
        _field(
            form,
            field_type=FormField.FieldType.CHECKBOX,
            label="Subscribe",
            name="subscribe",
        )

        response = client.post(
            self._page_url(form), {"subscribe": ["true", "true", "false"]}
        )

        assert response.status_code == 422
        assert _submission_count(form) == 0

    def test_existing_choice_snapshot_survives_a_new_submission(self, client, form):
        choice = _choice_field(form)
        with org_scope(form.organization):
            submission = FormSubmission.all_objects.create(
                form=form,
                organization=form.organization,
                ip_address="127.0.0.1",
                user_agent="TestBrowser/1.0",
            )
            FormFieldValue.all_objects.create(
                submission=submission,
                organization=submission.organization,
                field=choice,
                field_name="choice",
                field_label="Choice",
                value="low",
            )

        response = client.post(self._page_url(form), {"choice": "high"})

        assert response.status_code == 303
        with org_scope(form.organization):
            stored = list(
                FormFieldValue.all_objects.filter(
                    submission__form=form, field_name="choice"
                )
                .order_by("pk")
                .values_list("value", flat=True)
            )
        assert stored == ["low", "high"]

    def test_boolean_checkbox_pair_keeps_the_legacy_shape(self, client, form):
        """The checked-plus-hidden pair still stores the literal true/false."""
        _field(
            form,
            field_type=FormField.FieldType.CHECKBOX,
            label="Subscribe",
            name="subscribe",
        )

        checked = client.post(self._page_url(form), {"subscribe": ["true", "false"]})

        assert checked.status_code == 303
        assert _latest_value(form, "subscribe") == "true"

        unchecked = client.post(self._page_url(form), {"subscribe": "false"})

        assert unchecked.status_code == 303
        assert _latest_value(form, "subscribe") == "false"

    def test_legacy_checkbox_without_usable_options_stores_the_boolean_pair(
        self, client, form
    ):
        """An entry with no value cannot be submitted, so the field stays boolean."""
        _field(
            form,
            field_type=FormField.FieldType.CHECKBOX,
            label="Legacy",
            name="legacy",
            options=[{"label": "Incomplete"}],
        )

        checked = client.post(self._page_url(form), {"legacy": ["true", "false"]})
        assert checked.status_code == 303
        assert _latest_value(form, "legacy") == "true"

        unchecked = client.post(self._page_url(form), {"legacy": "false"})
        assert unchecked.status_code == 303
        assert _latest_value(form, "legacy") == "false"

    def test_option_backed_checkbox_renders_exclusive_controls(self, client, form):
        """Option-backed checkbox fields render radios; boolean stays checkbox."""
        _choice_field(form)
        _field(
            form,
            field_type=FormField.FieldType.CHECKBOX,
            label="Subscribe",
            name="subscribe",
            order=2,
        )

        content = client.get(self._page_url(form)).content.decode()

        assert content.count('type="radio" name="choice"') == 2
        assert 'type="checkbox" name="choice"' not in content
        assert 'type="checkbox" name="subscribe"' in content


class TestReservedHoneypotName:
    """The honeypot internal name is refused for newly configured fields."""

    def test_create_with_the_reserved_name_is_refused(self, form):
        with org_scope(form.organization), pytest.raises(ValidationError) as caught:
            FormField.all_objects.create(
                form=form,
                organization=form.organization,
                field_type=FormField.FieldType.TEXT,
                label="Trap",
                name=HONEYPOT_FIELD_NAME,
                required=False,
                order=1,
            )
        assert "reserved" in str(caught.value)

    def test_full_clean_refuses_the_reserved_name(self, form):
        field = FormField(
            form=form,
            organization=form.organization,
            field_type=FormField.FieldType.TEXT,
            label="Trap",
            name=HONEYPOT_FIELD_NAME,
            required=False,
            order=1,
        )
        with pytest.raises(ValidationError, match="reserved"):
            field.full_clean()

    def test_admin_inline_refuses_the_reserved_name(
        self, client, api_client, form, superuser
    ):
        """The actual admin inline formset rejects the name and writes nothing."""
        from django.contrib.admin.sites import AdminSite

        from quickscale_modules_forms.admin import FormAdmin

        request = RequestFactory().get("/admin/")
        request.user = superuser
        inline = FormAdmin.inlines[0](Form, AdminSite())
        formset_class = inline.get_formset(request)
        data = {
            "fields-TOTAL_FORMS": "1",
            "fields-INITIAL_FORMS": "0",
            "fields-MIN_NUM_FORMS": "0",
            "fields-MAX_NUM_FORMS": "1000",
            "fields-0-field_type": "text",
            "fields-0-label": "Trap",
            "fields-0-name": HONEYPOT_FIELD_NAME,
            "fields-0-order": "1",
        }
        with org_scope(form.organization):
            formset = formset_class(
                data, instance=form, queryset=FormField.all_objects.none()
            )
            assert formset.is_valid() is False
            assert "reserved" in str(formset.errors)
            assert (
                FormField.all_objects.filter(
                    form=form, name=HONEYPOT_FIELD_NAME
                ).count()
                == 0
            )

        schema = api_client.get(
            reverse("quickscale_forms:form_schema", kwargs={"slug": form.slug})
        )
        authored = [
            field["name"]
            for field in schema.data["fields"]
            if field["field_type"] != "hidden"
        ]
        assert HONEYPOT_FIELD_NAME not in authored

        page = client.get(
            reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})
        ).content.decode()
        assert page.count(f'name="{HONEYPOT_FIELD_NAME}"') == 1

    def test_legacy_collision_and_rename_through_both_routes(
        self, client, api_client, form
    ):
        """Rehearse the spam-on collision, then the rename remediation.

        The legacy field is inserted the way pre-reservation data
        arrived (``bulk_create`` bypasses ``save()``).  Before the
        rename its answer is lost on the page and read as spam on the
        JSON route; after renaming through the configuration owner both
        routes store the answer on a non-spam submission, and the old
        snapshot is unchanged.
        """
        with org_scope(form.organization):
            legacy = FormField(
                form=form,
                organization=form.organization,
                field_type=FormField.FieldType.TEXT,
                label="Legacy trap",
                name=HONEYPOT_FIELD_NAME,
                required=False,
                order=1,
            )
            FormField.all_objects.bulk_create([legacy])
            submission = FormSubmission.all_objects.create(
                form=form,
                organization=form.organization,
                ip_address="127.0.0.1",
                user_agent="TestBrowser/1.0",
            )
            FormFieldValue.all_objects.create(
                submission=submission,
                organization=submission.organization,
                field=legacy,
                field_name=HONEYPOT_FIELD_NAME,
                field_label="Legacy trap",
                value="stored before the reservation",
            )

        # Detection, rehearsed exactly as documented: one pass per
        # organization scope, because an unscoped query cannot see
        # other organizations' rows under row-level security.
        detected = []
        for org in Organization.objects.all():
            with org_scope(org):
                hits = list(
                    FormField.objects.filter(name=HONEYPOT_FIELD_NAME).values(
                        "form__slug", "label"
                    )
                )
                detected.extend((org.slug, hit) for hit in hits)
        assert detected == [
            (
                form.organization.slug,
                {"form__slug": form.slug, "label": "Legacy trap"},
            )
        ]

        def latest_is_spam():
            with org_scope(form.organization):
                latest = (
                    FormSubmission.all_objects.filter(form=form).order_by("-pk").first()
                )
            return latest.is_spam

        page_url = reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})
        submit_url = reverse("quickscale_forms:form_submit", kwargs={"slug": form.slug})

        # Collision, JSON route: the populated value is read as spam.
        rejected = api_client.post(
            submit_url, data={HONEYPOT_FIELD_NAME: "alice"}, format="json"
        )
        assert rejected.status_code == 201
        assert latest_is_spam() is True

        # Collision, page route: the honeypot input hides the answer.
        collided = client.post(page_url, {HONEYPOT_FIELD_NAME: ["alice", ""]})
        assert collided.status_code == 303
        assert _latest_value(form, HONEYPOT_FIELD_NAME) == ""
        assert latest_is_spam() is False

        # Remediation: rename the field through the configuration owner.
        with org_scope(form.organization):
            legacy.name = "nickname"
            legacy.save()
            assert FormField.objects.filter(name=HONEYPOT_FIELD_NAME).count() == 0

        fixed_page = client.post(page_url, {"nickname": "alice"})
        assert fixed_page.status_code == 303
        assert _latest_value(form, "nickname") == "alice"
        assert latest_is_spam() is False

        fixed_json = api_client.post(
            submit_url, data={"nickname": "bob"}, format="json"
        )
        assert fixed_json.status_code == 201
        assert _latest_value(form, "nickname") == "bob"
        assert latest_is_spam() is False

        with org_scope(form.organization):
            first_snapshot = (
                FormFieldValue.all_objects.filter(submission__form=form)
                .order_by("pk")
                .values_list("field_name", "value")
                .first()
            )
        assert first_snapshot == (
            HONEYPOT_FIELD_NAME,
            "stored before the reservation",
        )

    def test_legacy_reserved_field_keeps_its_stored_strings(self, form):
        """A definition predating the reservation still loads and stores.

        ``bulk_create`` stands in for a pre-existing row: it bypasses
        ``save()`` the way imported historical data does.  Its stored
        snapshots stay readable, and with spam protection off its
        submissions store their string value as before.
        """
        with org_scope(form.organization):
            legacy = FormField(
                form=form,
                organization=form.organization,
                field_type=FormField.FieldType.TEXT,
                label="Legacy trap",
                name=HONEYPOT_FIELD_NAME,
                required=False,
                order=1,
            )
            FormField.all_objects.bulk_create([legacy])
            submission = FormSubmission.all_objects.create(
                form=form,
                organization=form.organization,
                ip_address="127.0.0.1",
                user_agent="TestBrowser/1.0",
            )
            FormFieldValue.all_objects.create(
                submission=submission,
                organization=submission.organization,
                field=legacy,
                field_name=HONEYPOT_FIELD_NAME,
                field_label="Legacy trap",
                value="stored before the reservation",
            )

        assert _latest_value(form, HONEYPOT_FIELD_NAME) == (
            "stored before the reservation"
        )

        with override_settings(QS_FORMS_SPAM_PROTECTION_ENABLED=False):
            request = RequestFactory().post(
                f"/forms/{form.slug}/", {"_hp_name": "alice"}
            )
            services.submit_public_form(
                form=form, data={HONEYPOT_FIELD_NAME: "alice"}, request=request
            )

        assert _latest_value(form, HONEYPOT_FIELD_NAME) == "alice"


class TestAnswerableDefinitions:
    """Active required choices must admit an answer at the model owner."""

    @pytest.mark.parametrize(
        "field_type",
        [FormField.FieldType.SELECT, FormField.FieldType.RADIO],
    )
    @pytest.mark.parametrize(
        "options",
        [
            [],
            [{"label": "Low"}],
            [{"value": "", "label": "Low"}],
            [{"value": "   ", "label": "Low"}],
            [{"value": None, "label": "Low"}],
        ],
    )
    def test_active_required_choice_without_usable_option_is_refused(
        self, form, field_type, options
    ):
        with pytest.raises(ValidationError) as caught:
            _field(form, field_type=field_type, options=options)
        assert "non-blank value" in str(caught.value)

    def test_checkbox_declaring_only_blank_option_values_is_refused(self, form):
        """A blank-valued checkbox renders blank radios, not the boolean control."""
        with pytest.raises(ValidationError) as caught:
            _field(
                form,
                field_type=FormField.FieldType.CHECKBOX,
                options=[{"value": "", "label": "Low"}],
            )
        assert "non-blank value" in str(caught.value)

    def test_full_clean_refuses_unanswerable_required_radio(self, form):
        field = FormField(
            form=form,
            organization=form.organization,
            field_type=FormField.FieldType.RADIO,
            label="Topic",
            name="topic",
            required=True,
            order=1,
            options=[],
        )
        with pytest.raises(ValidationError) as caught:
            field.full_clean()
        assert "non-blank value" in str(caught.value)

    @pytest.mark.parametrize(
        "field_type,options,required,is_active",
        [
            (FormField.FieldType.SELECT, _CHOICE_OPTIONS, True, True),
            (FormField.FieldType.RADIO, _CHOICE_OPTIONS, True, True),
            (FormField.FieldType.SELECT, [], False, True),
            (FormField.FieldType.RADIO, [], True, False),
            (FormField.FieldType.CHECKBOX, [], True, True),
            (FormField.FieldType.CHECKBOX, [{"label": "Incomplete"}], True, True),
            (FormField.FieldType.CHECKBOX, _CHOICE_OPTIONS, True, True),
            (FormField.FieldType.HIDDEN, [], True, True),
            (FormField.FieldType.HIDDEN, [], False, True),
            (FormField.FieldType.TEXT, [], True, True),
        ],
    )
    def test_answerable_definition_is_accepted(
        self, form, field_type, options, required, is_active
    ):
        """Populated, optional, draft, boolean and host-hidden definitions save."""
        created = _field(
            form,
            field_type=field_type,
            options=options,
            required=required,
            is_active=is_active,
        )
        assert created.pk is not None


class TestStockPageAnswerableTypes:
    """Each of the eleven field types admits an answer through the stock page."""

    @pytest.mark.parametrize(
        "field_type,name,value,extra",
        [
            (FormField.FieldType.TEXT, "full_name", "Ada Lovelace", {}),
            (FormField.FieldType.EMAIL, "email", "ada@example.com", {}),
            (FormField.FieldType.TEXTAREA, "message", "Hello there", {}),
            (
                FormField.FieldType.SELECT,
                "topic",
                "low",
                {"options": _CHOICE_OPTIONS},
            ),
            (FormField.FieldType.CHECKBOX, "subscribe", "false", {}),
            (
                FormField.FieldType.RADIO,
                "topic",
                "high",
                {"options": _CHOICE_OPTIONS},
            ),
            (FormField.FieldType.NUMBER, "amount", "-3.5", {}),
            (FormField.FieldType.URL, "site", "https://example.com/path", {}),
            (FormField.FieldType.TEL, "phone", "+1 (555) 010-2030", {}),
            (FormField.FieldType.DATE, "day", "2026-12-13", {}),
        ],
    )
    def test_field_type_admits_an_answer_on_the_stock_page(
        self, client, form, field_type, name, value, extra
    ):
        _field(form, field_type=field_type, name=name, label=name, **extra)
        url = reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})

        assert f'name="{name}"' in client.get(url).content.decode()
        response = client.post(url, {name: value})

        assert response.status_code == 303
        assert _latest_value(form, name) == value

    def test_required_hidden_answers_only_to_a_host_supplied_value(
        self, api_client, client, form
    ):
        """The stock page renders hidden blank; a host client supplies the value."""
        _field(
            form,
            field_type=FormField.FieldType.HIDDEN,
            name="source",
            label="Source",
        )
        page_url = reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})

        blank = client.post(page_url, {"source": ""})

        assert blank.status_code == 422
        assert _submission_count(form) == 0

        submit_url = reverse("quickscale_forms:form_submit", kwargs={"slug": form.slug})
        response = api_client.post(
            submit_url, data={"source": "partner"}, format="json"
        )

        assert response.status_code == 201
        assert _latest_value(form, "source") == "partner"


def _input_tag(content: str, name: str) -> str:
    match = re.search(rf'<input[^>]*name="{name}"[^>]*>', content)
    assert match is not None, f"no input rendered for {name}"
    return match.group(0)


class TestNumberStepRendering:
    """Browser number controls allow the precision the service accepts."""

    def test_number_input_renders_step_any(self, client, form):
        _field(form, field_type=FormField.FieldType.NUMBER, name="amount")
        url = reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})

        content = client.get(url).content.decode()

        assert 'step="any"' in _input_tag(content, "amount")

    def test_text_input_renders_no_step(self, client, form):
        _field(form, name="full_name")
        url = reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})

        content = client.get(url).content.decode()

        assert "step=" not in _input_tag(content, "full_name")

    def test_integer_number_through_html_is_stored_verbatim(self, client, form):
        _field(form, field_type=FormField.FieldType.NUMBER, name="amount")
        url = reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})

        response = client.post(url, {"amount": "2"})

        assert response.status_code == 303
        assert _latest_value(form, "amount") == "2"

    @pytest.mark.parametrize(
        "value,message",
        [("-3.5", "at least 0"), ("10.5", "at most 10")],
    )
    def test_out_of_range_number_through_html_is_a_422(
        self, client, form, value, message
    ):
        _field(
            form,
            field_type=FormField.FieldType.NUMBER,
            name="amount",
            validation_rules={"min": 0, "max": 10},
        )
        url = reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})

        response = client.post(url, {"amount": value})

        assert response.status_code == 422
        assert message in response.content.decode()
        assert _submission_count(form) == 0


def _run_in_chromium(work):
    """Run *work(browser)* in Chromium and return its result.

    The sync Playwright driver keeps an event loop detectable on the
    thread that entered it, where Django refuses synchronous database
    access.  Callers therefore do all database work before and after
    this helper — never while Chromium is running — and assert on the
    returned observations instead.
    """
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        except Exception as exc:
            if os.environ.get("_QS_REQUIRE_BROWSER") == "1":
                pytest.fail(
                    f"Playwright browser is unavailable (_QS_REQUIRE_BROWSER=1): {exc}"
                )
            pytest.skip(f"Playwright browser is unavailable: {exc}")
        try:
            return work(browser)
        finally:
            browser.close()


@pytest.fixture
def live_forms_url():
    """Serve the suite URLconf over real HTTP on a thread for Chromium."""
    import threading
    from wsgiref.simple_server import make_server

    from django.core.handlers.wsgi import WSGIHandler

    server = make_server("127.0.0.1", 0, WSGIHandler())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with override_settings(ALLOWED_HOSTS=["testserver", "127.0.0.1", "localhost"]):
            yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.mark.django_db(transaction=True)
class TestBrowserNumberSubmission:
    """Real Chromium submits fractional and integer answers from blank."""

    def _page_url(self, form):
        return reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})

    def test_fraction_and_integer_submit_in_chromium(self, live_forms_url, form):
        _field(form, field_type=FormField.FieldType.NUMBER, name="amount")
        page_path = self._page_url(form)

        def drive(browser):
            page = browser.new_page()
            observed = []
            try:
                for value in ("-3.5", "2"):
                    page.goto(live_forms_url + page_path)
                    page.fill('input[name="amount"]', value)
                    step_mismatch = page.evaluate(
                        "() => document.querySelector('input[name=\"amount\"]').validity.stepMismatch"
                    )
                    page.locator('button[type="submit"]').click()
                    page.wait_for_load_state()
                    observed.append((value, step_mismatch, page.url))
            finally:
                page.close()
            return observed

        observed = _run_in_chromium(drive)

        assert [item[0] for item in observed] == ["-3.5", "2"]
        assert all(item[1] is False for item in observed)
        assert all("receipt=" in item[2] for item in observed)
        with org_scope(form.organization):
            stored = list(
                FormFieldValue.all_objects.filter(
                    submission__form=form, field_name="amount"
                )
                .order_by("pk")
                .values_list("value", flat=True)
            )
        assert stored == ["-3.5", "2"]

    def test_out_of_range_fraction_reaches_server_in_chromium(
        self, live_forms_url, form
    ):
        _field(
            form,
            field_type=FormField.FieldType.NUMBER,
            name="amount",
            validation_rules={"min": 0, "max": 10},
        )
        page_path = self._page_url(form)

        def drive(browser):
            page = browser.new_page()
            try:
                page.goto(live_forms_url + page_path)
                page.fill('input[name="amount"]', "-3.5")
                step_mismatch = page.evaluate(
                    "() => document.querySelector('input[name=\"amount\"]').validity.stepMismatch"
                )
                page.locator('button[type="submit"]').click()
                page.wait_for_load_state()
                return step_mismatch, page.content()
            finally:
                page.close()

        step_mismatch, content = _run_in_chromium(drive)

        assert step_mismatch is False
        assert "at least 0" in content
        assert _submission_count(form) == 0
