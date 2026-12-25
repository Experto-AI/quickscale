"""Acceptance tests for the optional signed submission time token.

The controls run through the shipped entry points: the public schema API
and server-rendered page hand out the token, and the public submit API and
page POST are where a missing, forged, other-form, too-young, or too-old
token is stored as spam behind the ordinary success response.
"""

from __future__ import annotations

import re

import pytest
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import override_settings
from django.urls import reverse

from quickscale_modules_forms import models as forms_models
from quickscale_modules_forms.checks import check_signed_time_token_age_window
from quickscale_modules_forms.models import (
    TIME_TOKEN_FIELD_NAME,
    Form,
    FormField,
    FormSubmission,
    issue_signed_time_token,
)
from quickscale_modules_orgs.current_org import org_scope

NOW = 1_700_000_000
VALID_PAYLOAD = {"full_name": "Alice", "email": "alice@example.com"}


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def _contact_fields(form_field, email_field):
    return form_field, email_field


def _now(monkeypatch: pytest.MonkeyPatch, epoch: float) -> None:
    monkeypatch.setattr(forms_models, "_now_seconds", lambda: epoch)


def _enable_token(form: Form, *, enabled: bool = True) -> Form:
    form.signed_time_token_enabled = enabled
    with org_scope(form.organization):
        form.save(update_fields=["signed_time_token_enabled"])
    return form


def _schema_url(form: Form) -> str:
    return reverse("quickscale_forms:form_schema", kwargs={"slug": form.slug})


def _submit_url(form: Form) -> str:
    return reverse("quickscale_forms:form_submit", kwargs={"slug": form.slug})


def _page_url(form: Form) -> str:
    return reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})


def _latest_submission(form: Form) -> FormSubmission:
    with org_scope(form.organization):
        submission = (
            FormSubmission.all_objects.filter(form=form).order_by("-pk").first()
        )
    assert submission is not None
    return submission


def _submit(api_client, form: Form, payload: dict) -> dict:
    response = api_client.post(_submit_url(form), payload, format="json")
    assert response.status_code == 201
    return response.json()


def _token_from_page(content: bytes) -> str:
    match = re.search(rb'name="_time_token" value="([^"]+)"', content)
    assert match is not None
    return match.group(1).decode()


@pytest.mark.django_db
class TestSignedTimeTokenGloballyOff:
    """The global switch off leaves every path unchanged."""

    @pytest.fixture(autouse=True)
    def _form_flag_on(self, form):
        return _enable_token(form)

    def test_schema_hands_out_no_token(self, api_client, form) -> None:
        response = api_client.get(_schema_url(form))
        assert response.status_code == 200
        assert "time_token" not in response.json()

    def test_page_hands_out_no_token(self, client, form) -> None:
        response = client.get(_page_url(form))
        assert response.status_code == 200
        assert b'name="_time_token"' not in response.content

    def test_submit_without_token_is_accepted(self, api_client, form) -> None:
        payload = _submit(api_client, form, dict(VALID_PAYLOAD))
        assert _latest_submission(form).is_spam is False
        assert "notification_status" in payload

    def test_token_key_is_an_unknown_field_when_screening_off(
        self, api_client, form
    ) -> None:
        response = api_client.post(
            _submit_url(form),
            {**VALID_PAYLOAD, TIME_TOKEN_FIELD_NAME: "forged"},
            format="json",
        )
        assert response.status_code == 400
        with org_scope(form.organization):
            assert not FormSubmission.all_objects.filter(form=form).exists()

    def test_page_post_with_stale_token_is_ignored_when_screening_off(
        self, client, form
    ) -> None:
        response = client.post(
            _page_url(form),
            {**VALID_PAYLOAD, TIME_TOKEN_FIELD_NAME: "stale"},
        )
        assert response.status_code in (302, 303)
        assert _latest_submission(form).is_spam is False

    def test_legacy_token_named_checkbox_keeps_its_answer(self, client, form) -> None:
        # A field defined before the reservation bypasses save()'s clean()
        # the way a pre-upgrade row exists in a migrated project.
        with org_scope(form.organization):
            FormField.all_objects.bulk_create(
                [
                    FormField(
                        form=form,
                        organization=form.organization,
                        field_type=FormField.FieldType.CHECKBOX,
                        label="Token",
                        name=TIME_TOKEN_FIELD_NAME,
                        required=False,
                        order=99,
                    )
                ]
            )
        response = client.post(
            _page_url(form),
            {
                **VALID_PAYLOAD,
                TIME_TOKEN_FIELD_NAME: ["true", "false"],
            },
        )
        assert response.status_code in (302, 303)
        submission = _latest_submission(form)
        assert submission.is_spam is False
        with org_scope(form.organization):
            values = {
                value.field_name: value.value for value in submission.values.all()
            }
        assert values[TIME_TOKEN_FIELD_NAME] == "true"


@pytest.mark.django_db
class TestSignedTimeTokenEnabled:
    """Global and per-form switches on: the window decides."""

    @pytest.fixture(autouse=True)
    def _global_switch_on(self):
        with override_settings(
            QS_FORMS_SIGNED_TIME_TOKEN_ENABLED=True,
            QS_FORMS_SIGNED_TIME_TOKEN_MIN_AGE_SECONDS=3,
            QS_FORMS_SIGNED_TIME_TOKEN_MAX_AGE_SECONDS=3600,
        ):
            yield

    @pytest.fixture(autouse=True)
    def _form_flag_on(self, form):
        return _enable_token(form)

    def test_schema_hands_out_a_token(self, api_client, form) -> None:
        response = api_client.get(_schema_url(form))
        assert response.status_code == 200
        token = response.json()["time_token"]
        assert isinstance(token, str) and token

    def test_page_hands_out_a_token(self, client, form) -> None:
        response = client.get(_page_url(form))
        assert response.status_code == 200
        assert _token_from_page(response.content)

    def test_valid_token_is_accepted(self, api_client, form, monkeypatch) -> None:
        _now(monkeypatch, NOW)
        token = issue_signed_time_token(form)
        _now(monkeypatch, NOW + 100)
        payload = _submit(
            api_client, form, {**VALID_PAYLOAD, TIME_TOKEN_FIELD_NAME: token}
        )
        submission = _latest_submission(form)
        assert submission.is_spam is False
        assert "notification_status" in payload
        with org_scope(form.organization):
            values = {
                value.field_name: value.value for value in submission.values.all()
            }
        assert values["full_name"] == "Alice"
        assert TIME_TOKEN_FIELD_NAME not in values

    def test_token_from_schema_is_accepted_in_window(
        self, api_client, form, monkeypatch
    ) -> None:
        _now(monkeypatch, NOW)
        schema = api_client.get(_schema_url(form)).json()
        _now(monkeypatch, NOW + 60)
        payload = _submit(
            api_client,
            form,
            {**VALID_PAYLOAD, TIME_TOKEN_FIELD_NAME: schema["time_token"]},
        )
        assert _latest_submission(form).is_spam is False
        assert "notification_status" in payload

    def test_missing_token_is_stored_as_spam(self, api_client, form) -> None:
        payload = _submit(api_client, form, dict(VALID_PAYLOAD))
        assert _latest_submission(form).is_spam is True
        assert set(payload) == {"message", "redirect_url"}

    @pytest.mark.parametrize(
        "make_token",
        [
            lambda form: "not-a-token",
            lambda form: issue_signed_time_token(form)[:-1] + "x",
        ],
        ids=["garbage", "tampered"],
    )
    def test_forged_token_is_stored_as_spam(
        self, api_client, form, monkeypatch, make_token
    ) -> None:
        _now(monkeypatch, NOW)
        forged = {**VALID_PAYLOAD, TIME_TOKEN_FIELD_NAME: make_token(form)}
        _now(monkeypatch, NOW + 100)
        payload = _submit(api_client, form, forged)
        assert _latest_submission(form).is_spam is True
        assert set(payload) == {"message", "redirect_url"}

    def test_other_form_token_is_stored_as_spam(
        self, api_client, form, monkeypatch
    ) -> None:
        with org_scope(form.organization):
            other = Form.all_objects.create(
                title="Other Contact",
                slug="other-contact",
                organization=form.organization,
                signed_time_token_enabled=True,
            )
        _now(monkeypatch, NOW)
        other_token = issue_signed_time_token(other)
        _now(monkeypatch, NOW + 100)
        _submit(
            api_client,
            form,
            {**VALID_PAYLOAD, TIME_TOKEN_FIELD_NAME: other_token},
        )
        assert _latest_submission(form).is_spam is True

    def test_other_organization_token_is_stored_as_spam(
        self, api_client, form, org_form, monkeypatch
    ) -> None:
        _now(monkeypatch, NOW)
        foreign_token = issue_signed_time_token(org_form)
        _now(monkeypatch, NOW + 100)
        _submit(
            api_client,
            form,
            {**VALID_PAYLOAD, TIME_TOKEN_FIELD_NAME: foreign_token},
        )
        assert _latest_submission(form).is_spam is True

    @pytest.mark.parametrize(
        "age_seconds, expected_is_spam",
        [
            (-100, True),
            (2, True),
            (3, False),
            (3600, False),
            (3601, True),
        ],
        ids=["future", "too-young", "at-minimum", "at-maximum", "too-old"],
    )
    def test_token_age_window(
        self, api_client, form, monkeypatch, age_seconds, expected_is_spam
    ) -> None:
        _now(monkeypatch, NOW)
        token = issue_signed_time_token(form)
        _now(monkeypatch, NOW + age_seconds)
        _submit(
            api_client,
            form,
            {**VALID_PAYLOAD, TIME_TOKEN_FIELD_NAME: token},
        )
        assert _latest_submission(form).is_spam is expected_is_spam

    def test_token_age_uses_elapsed_time(self, api_client, form, monkeypatch) -> None:
        _now(monkeypatch, NOW + 0.9)
        token = issue_signed_time_token(form)
        _now(monkeypatch, NOW + 3.0)
        _submit(
            api_client,
            form,
            {**VALID_PAYLOAD, TIME_TOKEN_FIELD_NAME: token},
        )
        assert _latest_submission(form).is_spam is True
        _now(monkeypatch, NOW + 3.9)
        _submit(
            api_client,
            form,
            {**VALID_PAYLOAD, TIME_TOKEN_FIELD_NAME: token},
        )
        assert _latest_submission(form).is_spam is False

    def test_per_form_flag_off_leaves_submissions_unchanged(
        self, api_client, form
    ) -> None:
        _enable_token(form, enabled=False)
        schema = api_client.get(_schema_url(form))
        assert schema.status_code == 200
        assert "time_token" not in schema.json()
        payload = _submit(api_client, form, dict(VALID_PAYLOAD))
        assert _latest_submission(form).is_spam is False
        assert "notification_status" in payload

    def test_page_post_with_hand_out_token_is_accepted(
        self, client, form, monkeypatch
    ) -> None:
        _now(monkeypatch, NOW)
        page = client.get(_page_url(form))
        token = _token_from_page(page.content)
        _now(monkeypatch, NOW + 100)
        response = client.post(
            _page_url(form),
            {**VALID_PAYLOAD, TIME_TOKEN_FIELD_NAME: token},
        )
        assert response.status_code in (302, 303)
        assert _latest_submission(form).is_spam is False

    def test_page_validation_rerender_preserves_the_issued_token(
        self, client, form, monkeypatch
    ) -> None:
        _now(monkeypatch, NOW)
        token = issue_signed_time_token(form)
        _now(monkeypatch, NOW + 100)
        rerender = client.post(
            _page_url(form),
            {"full_name": "Alice", TIME_TOKEN_FIELD_NAME: token},
        )
        assert rerender.status_code == 422
        assert _token_from_page(rerender.content) == token
        _now(monkeypatch, NOW + 101)
        response = client.post(
            _page_url(form),
            {**VALID_PAYLOAD, TIME_TOKEN_FIELD_NAME: token},
        )
        assert response.status_code in (302, 303)
        assert _latest_submission(form).is_spam is False

    def test_page_post_without_token_is_stored_as_spam(self, client, form) -> None:
        response = client.post(_page_url(form), dict(VALID_PAYLOAD))
        assert response.status_code in (302, 303)
        assert _latest_submission(form).is_spam is True


@pytest.mark.django_db
class TestSignedTimeTokenConfiguration:
    """The configuration owner reserves the token's internal name."""

    @pytest.mark.parametrize(
        "enabled,minimum,maximum,failed",
        [
            (True, 30, 10, True),
            (True, 3, 3600, False),
            (True, 10, 10, True),
            (False, 30, 10, False),
        ],
        ids=["inverted-enabled", "valid-window", "equal-bounds", "inverted-disabled"],
    )
    def test_age_window_startup_check(self, enabled, minimum, maximum, failed) -> None:
        with override_settings(
            QS_FORMS_SIGNED_TIME_TOKEN_ENABLED=enabled,
            QS_FORMS_SIGNED_TIME_TOKEN_MIN_AGE_SECONDS=minimum,
            QS_FORMS_SIGNED_TIME_TOKEN_MAX_AGE_SECONDS=maximum,
        ):
            messages = check_signed_time_token_age_window()
        assert bool(messages) is failed
        if failed:
            assert messages[0].id == "quickscale_forms.E001"

    def test_per_form_flag_defaults_to_false(self) -> None:
        form = Form(title="Draft", slug="draft")
        assert form.signed_time_token_enabled is False

    def test_field_named_for_the_token_is_refused(self, form) -> None:
        with org_scope(form.organization), pytest.raises(ValidationError):
            FormField.all_objects.create(
                form=form,
                organization=form.organization,
                field_type=FormField.FieldType.TEXT,
                label="Token",
                name=TIME_TOKEN_FIELD_NAME,
                required=False,
                order=99,
            )
