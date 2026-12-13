"""Analytics request-policy conformance for Forms public submissions.

Both public submit routes — the server-rendered form page and the JSON
adapter — must apply the analytics owner's configured exclusions to the
same actor: a signed-in staff submitter is excluded when staff exclusion
is configured, a signed-in non-staff submitter captures under their stable
identity, and an anonymous submitter captures under an anonymous identity,
whatever the route. Only the final ``capture_event`` is mocked; the
distinct-ID and enablement policy runs for real, and actors sign in through
the session (``force_login``) because DRF-only test authentication would
mask an adapter that drops the session actor.
"""

import logging
from unittest.mock import Mock

import pytest
from django.core.cache import cache
from django.urls import reverse

from quickscale_modules_forms.models import FormSubmission
from quickscale_modules_orgs._constants import ACTIVE_ORG_SESSION_KEY

_ANALYTICS_POLICY_SETTINGS = {
    "QS_ANALYTICS_ENABLED": True,
    "QS_ANALYTICS_PROVIDER": "posthog",
    "QS_ANALYTICS_POSTHOG_API_KEY_ENV_VAR": "POSTHOG_API_KEY",
    "QS_ANALYTICS_POSTHOG_HOST_ENV_VAR": "POSTHOG_HOST",
    "QS_ANALYTICS_POSTHOG_HOST": "https://us.i.posthog.com",
    "QS_ANALYTICS_EXCLUDE_DEBUG": False,
    "QS_ANALYTICS_EXCLUDE_STAFF": True,
    "QS_ANALYTICS_ANONYMOUS_BY_DEFAULT": False,
    "QS_ANALYTICS_POSTHOG_API_KEY": "test-posthog-key",
    "QS_ANALYTICS_POSTHOG_HOST_OVERRIDE": "",
}

_PAYLOAD = {"full_name": "Alice", "email": "alice@example.com"}


@pytest.fixture(autouse=True)
def clear_forms_test_cache():
    """Keep the shared submission throttle isolated between tests."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def analytics_policy_settings(settings):
    """Give the Forms suite the full analytics snapshot the policy reads."""
    for name, value in _ANALYTICS_POLICY_SETTINGS.items():
        setattr(settings, name, value)


@pytest.fixture
def capture_event(monkeypatch):
    """Mock only the capture endpoint; exclusion policy stays real."""
    mock_capture = Mock()
    monkeypatch.setattr(
        "quickscale_modules_analytics.services.capture_event",
        mock_capture,
    )
    return mock_capture


def _login(http_client, user):
    """Sign in through the session with an active org, as a browser user has.

    Without an active org the tenant middleware redirects signed-in
    requests before the public view runs, and a non-member active org is
    refused; so the actor's own membership org becomes active. The public
    form itself resolves the System org regardless of the session's
    active org.
    """
    from quickscale_modules_orgs.models import (
        OrgRole,
        Organization,
        OrganizationMembership,
    )

    organization, _ = Organization.objects.get_or_create(
        slug=f"actor-{user.username}",
        defaults={"name": "Actor Org"},
    )
    OrganizationMembership.objects.get_or_create(
        user=user,
        organization=organization,
        defaults={"role": OrgRole.MEMBER},
    )
    http_client.force_login(user)
    session = http_client.session
    session[ACTIVE_ORG_SESSION_KEY] = str(organization.pk)
    session.save()


def _submit_json(api_client, form):
    url = reverse("quickscale_forms:form_submit", kwargs={"slug": form.slug})
    return api_client.post(url, data=_PAYLOAD, format="json")


def _submit_html(client, form):
    url = reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})
    return client.post(url, _PAYLOAD)


def _assert_persisted(form):
    from quickscale_modules_orgs.current_org import org_scope

    with org_scope(form.organization):
        assert FormSubmission.all_objects.filter(form=form).count() == 1


@pytest.mark.django_db
class TestExcludedStaffActor:
    """Configured staff exclusion holds on both submit routes."""

    def test_json_submit_by_excluded_staff_captures_nothing(
        self,
        api_client,
        form,
        form_field,
        email_field,
        staff_user,
        capture_event,
        django_capture_on_commit_callbacks,
    ):
        _login(api_client, staff_user)
        with django_capture_on_commit_callbacks(execute=True):
            response = _submit_json(api_client, form)

        assert response.status_code == 201
        capture_event.assert_not_called()
        _assert_persisted(form)

    def test_html_submit_by_excluded_staff_captures_nothing(
        self,
        client,
        form,
        form_field,
        email_field,
        staff_user,
        capture_event,
        django_capture_on_commit_callbacks,
    ):
        _login(client, staff_user)
        with django_capture_on_commit_callbacks(execute=True):
            response = _submit_html(client, form)

        assert response.status_code == 303
        capture_event.assert_not_called()
        _assert_persisted(form)


@pytest.mark.django_db
class TestEligibleSignedInActor:
    """A signed-in non-staff submitter captures under their stable identity."""

    def test_json_submit_by_signed_in_user_captures_their_identity(
        self,
        api_client,
        form,
        form_field,
        email_field,
        user,
        capture_event,
        django_capture_on_commit_callbacks,
    ):
        _login(api_client, user)
        with django_capture_on_commit_callbacks(execute=True):
            response = _submit_json(api_client, form)

        assert response.status_code == 201
        capture_event.assert_called_once_with(
            distinct_id=str(user.pk),
            event="quickscale_forms_submitted",
            properties={
                "form_slug": form.slug,
                "module": "forms",
                "form_id": str(form.pk),
                "form_name": form.title,
            },
        )

    def test_html_submit_by_signed_in_user_captures_their_identity(
        self,
        client,
        form,
        form_field,
        email_field,
        user,
        capture_event,
        django_capture_on_commit_callbacks,
    ):
        _login(client, user)
        with django_capture_on_commit_callbacks(execute=True):
            response = _submit_html(client, form)

        assert response.status_code == 303
        capture_event.assert_called_once_with(
            distinct_id=str(user.pk),
            event="quickscale_forms_submitted",
            properties={
                "form_slug": form.slug,
                "module": "forms",
                "form_id": str(form.pk),
                "form_name": form.title,
            },
        )


@pytest.mark.django_db
class TestSessionActorLookupFailure:
    """An unreadable session actor skips capture instead of looking anonymous."""

    def test_staff_submit_skips_capture_when_actor_lookup_fails(
        self,
        api_client,
        form,
        form_field,
        email_field,
        staff_user,
        capture_event,
        monkeypatch,
        caplog,
        django_capture_on_commit_callbacks,
    ):
        monkeypatch.setattr(
            "quickscale_modules_forms.services.get_user",
            Mock(
                side_effect=RuntimeError(
                    "session store unavailable for SECRET-ACTOR-NAME"
                )
            ),
        )
        _login(api_client, staff_user)
        with (
            caplog.at_level(logging.WARNING, logger="quickscale_modules_forms.views"),
            django_capture_on_commit_callbacks(execute=True),
        ):
            response = _submit_json(api_client, form)

        assert response.status_code == 201
        capture_event.assert_not_called()
        assert "skipping analytics capture" in caplog.text
        assert "SECRET-ACTOR-NAME" not in caplog.text
        _assert_persisted(form)


@pytest.mark.django_db
class TestAnonymousActor:
    """Anonymous public submission stays public and captures anonymously."""

    def test_json_submit_anonymously_captures_an_anonymous_identity(
        self,
        api_client,
        form,
        form_field,
        email_field,
        capture_event,
        django_capture_on_commit_callbacks,
    ):
        with django_capture_on_commit_callbacks(execute=True):
            response = _submit_json(api_client, form)

        assert response.status_code == 201
        capture_event.assert_called_once()
        distinct_id = capture_event.call_args.kwargs["distinct_id"]
        assert distinct_id.startswith("anonymous:")

    def test_html_submit_anonymously_captures_an_anonymous_identity(
        self,
        client,
        form,
        form_field,
        email_field,
        capture_event,
        django_capture_on_commit_callbacks,
    ):
        with django_capture_on_commit_callbacks(execute=True):
            response = _submit_html(client, form)

        assert response.status_code == 303
        capture_event.assert_called_once()
        distinct_id = capture_event.call_args.kwargs["distinct_id"]
        assert distinct_id.startswith("anonymous:")
