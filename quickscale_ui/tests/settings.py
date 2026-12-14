"""Django settings for the QuickScale UI kit tests.

The kit's report-budget model is exercised by its own subprocess controls; the
DB-free unit suite never queries it.  The scratch spike project supplies the
template and static configuration the comparison page needs.  The browser
suite adds its own test page from this directory.  The form-renderer tests
load Django's auth and allauth apps so a real allauth form renders, the htmx
tests load the kit's middleware over django-htmx, and the CSRF tests enforce
Django's CSRF middleware.
"""

from __future__ import annotations

from pathlib import Path

import spike.settings as spike_settings
from spike.settings import *  # noqa: F403

TEST_TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
spike_settings.TEMPLATES[0]["DIRS"].insert(0, TEST_TEMPLATE_DIR)
spike_settings.TEMPLATES[0]["OPTIONS"]["context_processors"] = [
    "django.contrib.auth.context_processors.auth",
    "django.contrib.messages.context_processors.messages",
]

FORM_RENDERER = "quickscale_ui.forms.QuickScaleFormRenderer"
ROOT_URLCONF = "tests.urls"
LOGIN_URL = "/login/"

INSTALLED_APPS = [  # noqa: F405
    *INSTALLED_APPS,  # noqa: F405
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.sites",
    "allauth",
    "allauth.account",
]
SITE_ID = 1
AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend"]
MIDDLEWARE = [  # noqa: F405
    *MIDDLEWARE,  # noqa: F405
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "quickscale_ui.middleware.QuickScaleHtmxMiddleware",
    "allauth.account.middleware.AccountMiddleware",
]
