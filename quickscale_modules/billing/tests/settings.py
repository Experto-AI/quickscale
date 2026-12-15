"""Django settings for QuickScale billing module tests."""

import os
from pathlib import Path

from quickscale_core.testing.settings import (
    module_settings_schema,
    suite_database,
    suite_secret_key,
)

# BYPASSRLS escape hatch removed from settings.py AND conftest.py.
# No module test code automatically primes QS_ALLOW_BYPASSRLS.
# NOBYPASSRLS is the default for module test suites. Mark individual
# tests that need BYPASSRLS with @pytest.mark.bypass_rls.
# Set QS_ALLOW_BYPASSRLS=1 in the shell to include bypass_rls tests.

SECRET_KEY = suite_secret_key("billing")
DEBUG = True
ALLOWED_HOSTS = ["*"]

# Billing is installed enabled in this suite; billing's rule 35 startup checks
# run while Django populates the app registry, before the test conftest loads,
# so the projected secret settings must be populated here.  Apply renders
# these from the environment variables the `_ENV_VAR` options name; the suite
# sets them directly, as notifications' suite does.
QS_BILLING_PUBLISHABLE_KEY = "pk_test_billing_suite"
QS_BILLING_SECRET_KEY = "sk_test_billing_suite"
QS_BILLING_WEBHOOK_SECRET = "whsec_billing_suite"

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "quickscale_modules_orgs",
    "quickscale_modules_billing",
    # Billing page templates render through the kit's ``qs_ui`` tags, so the
    # kit app (its tag library and partials) must be installed in the suite.
    "quickscale_ui",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

QS_ORGS_ENABLED = True
QS_ORGS_INVITE_RATE_LIMIT = "20/day"
QS_ORGS_PENDING_INVITATION_LIMIT = 50
QS_ORGS_ORGANIZATIONS_PER_PAGE = 50
QS_ORGS_MODE = "solo"
QS_BILLING_ENABLED = True
QS_BILLING_PUBLISHABLE_KEY_ENV_VAR = "STRIPE_PUBLISHABLE_KEY"
QS_BILLING_SECRET_KEY_ENV_VAR = "STRIPE_SECRET_KEY"
QS_BILLING_WEBHOOK_SECRET_ENV_VAR = "QS_BILLING_WEBHOOK_SECRET"
QS_BILLING_CURRENCY = "usd"
QS_BILLING_API_RATE_LIMIT = "30/hour"
QS_BILLING_TRANSACTIONS_PER_PAGE = 25
QS_BILLING_PLANS_PER_PAGE = 25

# Rule 3: the compiled option schema the generic startup check reads, derived
# from the module's own manifest so it can never drift from the declarations.
_MODULES_ROOT = Path(__file__).resolve().parents[3] / "quickscale_modules"
MODULE_SETTINGS_SCHEMA = module_settings_schema(_MODULES_ROOT, "billing", "orgs")

ROOT_URLCONF = "tests.urls"

# The generated settings install the shared rule 9 handler and compose the
# JSON renderer and parser defaults (rule 9); the module suite mirrors both so
# content-negotiation and parsing assert the shipped shape.
REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
    ],
    "EXCEPTION_HANDLER": "quickscale_core.runtime.conventions.exception_handler",
    # Mirror the generated settings' billing throttle scopes so the HTML
    # dashboard actions share the JSON endpoints' budget in this suite.
    "DEFAULT_THROTTLE_RATES": {
        "quickscale_billing_checkout": "30/hour",
        "quickscale_billing_portal": "30/hour",
    },
}

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [os.path.join(os.path.dirname(__file__), "templates")],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    }
]

DATABASES = {
    "default": suite_database("billing", user="quickscale_test_role"),
}

USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "/static/"
