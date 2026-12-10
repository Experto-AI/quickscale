"""Tests for the auth template contract.

The account pages extend the project shell through the flat module base and
render through the ``qs_ui`` kit partials; allauth's forms render through the
shipped QuickScale form renderer.  The module ships no stylesheet.
"""

import re
from pathlib import Path

import pytest
from django.urls import reverse

import quickscale_modules_auth

MODULE_PATH = Path(quickscale_modules_auth.__file__).parent
BASE_TEMPLATE = MODULE_PATH / "templates" / "quickscale_auth" / "base.html"
CHILD_DIR = MODULE_PATH / "templates" / "quickscale_auth" / "account"
STATIC_DIR = MODULE_PATH / "static" / "quickscale_auth"
CHILD_TEMPLATES = (
    "account_delete.html",
    "account_inactive.html",
    "email.html",
    "email_confirm.html",
    "login.html",
    "logout.html",
    "password_change.html",
    "password_reset_done.html",
    "password_reset_from_key_done.html",
    "password_reset_from_key.html",
    "password_reset.html",
    "password_set.html",
    "profile_edit.html",
    "profile.html",
    "signup.html",
    "signup_closed.html",
    "verification_sent.html",
    "verified_email_required.html",
)
FORM_PAGES = (
    "email.html",
    "login.html",
    "signup.html",
    "profile_edit.html",
    "password_change.html",
    "password_reset.html",
    "password_reset_from_key.html",
    "password_set.html",
)


class TestBaseTemplateInheritance:
    """The module base extends the project shell instead of owning a document."""

    def test_base_extends_the_project_shell(self):
        content = BASE_TEMPLATE.read_text()
        assert '{% extends "base.html" %}' in content

    def test_base_is_not_a_standalone_document(self):
        content = BASE_TEMPLATE.read_text().lower()
        for tag in ("<!doctype", "<html", "<head>", "<body", "<footer"):
            assert tag not in content, f"{tag} must come from base.html, not auth"

    def test_base_ships_no_module_stylesheet(self):
        content = BASE_TEMPLATE.read_text()
        assert "auth.css" not in content
        assert "{% block extra_css %}" not in content

    def test_base_wraps_child_block_in_a_tailwind_layout(self):
        content = BASE_TEMPLATE.read_text()
        assert 'class="mx-auto w-full max-w-2xl space-y-6"' in content

    def test_base_loads_the_auth_script_after_the_shell(self):
        content = BASE_TEMPLATE.read_text()
        assert "{% block extra_js %}" in content
        assert "{{ block.super }}" in content
        assert "quickscale_auth/js/auth.js" in content

    def test_base_has_no_inline_style_block(self):
        assert "<style" not in BASE_TEMPLATE.read_text().lower()


class TestChildTemplates:
    """Child templates target the module content block and the kit."""

    def test_children_use_the_module_content_block(self):
        for name in CHILD_TEMPLATES:
            content = (CHILD_DIR / name).read_text()
            assert '{% extends "quickscale_auth/base.html" %}' in content, name
            assert "{% block auth_content %}" in content, name
            assert "{% block content %}" not in content, name

    def test_children_load_the_kit_library(self):
        for name in CHILD_TEMPLATES:
            content = (CHILD_DIR / name).read_text()
            assert "{% load qs_ui %}" in content, name

    def test_children_render_through_the_kit_card(self):
        for name in CHILD_TEMPLATES:
            content = (CHILD_DIR / name).read_text()
            assert "{% qs_card %}" in content, name
            assert "{% endqs_card %}" in content, name

    def test_form_pages_render_fields_through_the_form_renderer(self):
        for name in FORM_PAGES:
            content = (CHILD_DIR / name).read_text()
            assert "{{ form }}" in content, name
            assert "{% for field in form %}" not in content, name

    def test_children_use_kit_tags_not_module_component_classes(self):
        for name in CHILD_TEMPLATES:
            content = (CHILD_DIR / name).read_text()
            for component_markup in (
                'class="btn',
                'class="form-group',
                'class="auth-form-container',
                'class="auth-login',
            ):
                assert component_markup not in content, (name, component_markup)


class TestStaticAssets:
    """The module ships no stylesheet; only the auth script remains."""

    def test_module_ships_no_stylesheet(self):
        assert not list(STATIC_DIR.rglob("*.css"))

    def test_module_keeps_the_auth_script(self):
        assert (STATIC_DIR / "js" / "auth.js").is_file()

    def test_auth_script_keeps_token_backed_strength_utilities(self):
        content = (STATIC_DIR / "js" / "auth.js").read_text()
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", content)
        assert ".style.color" not in content
        for utility in ("text-destructive", "text-accent-foreground", "text-primary"):
            assert utility in content, utility


@pytest.mark.django_db
class TestRenderedPages:
    """Rendered pages inherit the shell and use the kit's markup."""

    def test_profile_renders_through_the_kit_inside_the_shell(
        self, authenticated_client
    ):
        response = authenticated_client.get(reverse("quickscale_auth:profile"))
        content = response.content.decode()

        assert response.status_code == 200
        assert 'class="site-nav"' in content
        assert 'class="qs-card"' in content
        assert 'class="qs-btn ' in content
        assert "quickscale_auth/css/auth.css" not in content

    def test_login_renders_fields_through_the_form_renderer(self, anonymous_client):
        response = anonymous_client.get(reverse("account_login"))
        content = response.content.decode()

        assert response.status_code == 200
        assert 'data-auth-view="login"' in content
        assert 'class="qs-field"' in content
        assert 'class="qs-input"' in content
        assert "auth-form-container" not in content
        assert "quickscale_auth/css/auth.css" not in content

    def test_invalid_login_renders_the_kit_error_alert(self, anonymous_client):
        response = anonymous_client.post(
            reverse("account_login"),
            {"login": "", "password": ""},
        )
        content = response.content.decode()

        assert response.status_code == 200
        assert 'class="qs-alert qs-alert-error"' in content

    def test_email_page_renders_management_actions_on_the_kit(
        self, authenticated_client, user
    ):
        from allauth.account.models import EmailAddress

        EmailAddress.objects.create(
            user=user,
            email="second@example.com",
            verified=False,
            primary=False,
        )
        response = authenticated_client.get(reverse("account_email"))
        content = response.content.decode()

        assert response.status_code == 200
        assert 'class="qs-card"' in content
        assert 'class="qs-badge' in content
        assert 'name="action_primary"' in content
        assert 'name="action_send"' in content
        assert 'name="action_remove"' in content
        assert 'name="action_add"' in content
        assert 'class="qs-field"' in content
        assert "Menu:" not in content

    def test_email_confirmation_renders_through_the_kit(self, client, user):
        from allauth.account.models import EmailAddress, EmailConfirmationHMAC

        address = EmailAddress.objects.create(
            user=user,
            email=user.email,
            verified=False,
            primary=True,
        )
        response = client.get(
            reverse("account_confirm_email", args=[EmailConfirmationHMAC(address).key])
        )
        content = response.content.decode()

        assert response.status_code == 200
        assert 'class="qs-card"' in content
        assert 'class="qs-btn ' in content
        assert "Menu:" not in content

    def test_verification_sent_renders_through_the_kit(self, anonymous_client):
        response = anonymous_client.get(reverse("account_email_verification_sent"))
        content = response.content.decode()

        assert response.status_code == 200
        assert 'class="qs-card"' in content
        assert "Verify Your Email Address" in content

    def test_password_set_and_signup_closed_render_through_the_kit(self, user):
        from allauth.account.forms import SetPasswordForm
        from django.template.loader import render_to_string

        password_set = render_to_string(
            "account/password_set.html", {"form": SetPasswordForm(user)}
        )
        assert 'class="qs-card"' in password_set
        assert 'class="qs-field"' in password_set

        signup_closed = render_to_string("account/signup_closed.html")
        assert 'class="qs-card"' in signup_closed
        assert "Sign Up Closed" in signup_closed

    def test_password_reset_from_key_invalid_link_renders_the_kit_warning(self, client):
        url = reverse("account_reset_password_from_key", args=["1", "invalid-token"])
        response = client.get(url)
        content = response.content.decode()

        assert response.status_code == 200
        assert 'class="qs-alert qs-alert-warning"' in content
        assert "invalid" in content.lower()
        assert 'name="password1"' not in content

    def test_verified_email_required_renders_through_the_kit(self):
        from django.template.loader import render_to_string

        content = render_to_string("account/verified_email_required.html")
        assert 'class="qs-card"' in content
        assert "verify ownership of your email address" in content

    def test_logout_confirmation_preserves_the_next_destination(
        self, authenticated_client
    ):
        url = reverse("account_logout") + "?next=/goodbye/"
        page = authenticated_client.get(url)
        assert page.status_code == 200

        form_tag = re.search(r"<form[^>]*method=\"post\"[^>]*>", page.content.decode())
        assert form_tag is not None
        assert "action=" not in form_tag.group(0)

        response = authenticated_client.post(url)
        assert response.status_code == 302
        assert response.url == "/goodbye/"
