"""QuickScale Auth module URL patterns.

The manifest mounts django-allauth's URLconf directly at ``accounts/`` and
then mounts this URLconf at the same prefix.  Direct allauth owns the account
routes (login, signup, password reset, email management); this URLconf owns
only QuickScale's own profile routes under the ``quickscale_auth`` namespace
(Module Conventions rule 41).  It must not include allauth or another manifest
target again, or the composed URLconf would give one effective path two
owners.
"""

from django.urls import path

from quickscale_modules_auth.views import (
    AccountDeleteView,
    ProfileUpdateView,
    ProfileView,
)

app_name = "quickscale_auth"

urlpatterns = [
    # QuickScale profile management routes under the quickscale_auth namespace.
    path("profile/", ProfileView.as_view(), name="profile"),
    path("profile/edit/", ProfileUpdateView.as_view(), name="profile_edit"),
    path("account/delete/", AccountDeleteView.as_view(), name="account_delete"),
]
