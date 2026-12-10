"""URL configuration for the QuickScale UI kit tests."""

from __future__ import annotations

from django.urls import include, path

from tests import views

urlpatterns = [
    path("", include("quickscale_ui.urls")),
    path("htmx-page/", views.page, name="htmx-page"),
    path("htmx-fragment/", views.fragment_url, name="htmx-fragment"),
    path("htmx-invalid-form/", views.invalid_form, name="htmx-invalid-form"),
    path("htmx-messages/", views.message_response, name="htmx-messages"),
    path("htmx-messages-page/", views.messages_page, name="htmx-messages-page"),
    path("htmx-no-content/", views.no_content, name="htmx-no-content"),
    path("htmx-redirect/", views.redirect_response, name="htmx-redirect"),
    path("htmx-denied/", views.denied, name="htmx-denied"),
    path("htmx-protected/", views.protected, name="htmx-protected"),
    path("htmx-server-error/", views.server_error, name="htmx-server-error"),
    path("csrf-page/", views.csrf_page, name="csrf-page"),
    path("csrf-post/", views.csrf_post, name="csrf-post"),
    path("generated-shell/", views.generated_shell, name="generated-shell"),
    path("login/", views.login, name="login"),
]
