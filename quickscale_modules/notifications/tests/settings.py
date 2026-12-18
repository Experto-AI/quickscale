"""Django settings for QuickScale notifications module tests."""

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

SECRET_KEY = suite_secret_key("notifications")

# The rule 35 startup checks run while Django populates the app registry,
# before the test conftest loads, so the projected secret settings must be
# populated here.  Apply renders these from the environment; the suite sets
# them directly, as storage's suite does.
DEBUG = True
ALLOWED_HOSTS = ["*"]

# Required by quickscale_modules_orgs; saas is the correct mode for
# orgs-dependent module test suites (forms, blog, listings, crm, social).
QS_ORGS_ENABLED = True
QS_ORGS_INVITE_RATE_LIMIT = "20/day"
QS_ORGS_PENDING_INVITATION_LIMIT = 50
QS_ORGS_ORGANIZATIONS_PER_PAGE = 50
QS_ORGS_MODE = "saas"

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "django_filters",
    "quickscale_modules_orgs",
    "quickscale_modules_forms",
    "quickscale_modules_notifications",
]

# required forms settings; forms AppConfig.ready() will fail
# startup otherwise.
QS_FORMS_ENABLED = True
QS_FORMS_API_ENABLED = True
QS_FORMS_RATE_LIMIT = "5/hour"
QS_FORMS_SPAM_PROTECTION_ENABLED = True
QS_FORMS_SIGNED_TIME_TOKEN_ENABLED = False
QS_FORMS_SIGNED_TIME_TOKEN_MIN_AGE_SECONDS = 3
QS_FORMS_SIGNED_TIME_TOKEN_MAX_AGE_SECONDS = 3600
QS_FORMS_SUBMISSIONS_PER_PAGE = 25
QS_FORMS_PER_PAGE = 25
QS_FORMS_RETENTION_DAYS = 365

# forms requires analytics (rule 5); the capture path asks the required
# module's is_enabled() directly, so its switch is defined here even though
# the suite never wires analytics' app or URLs.
QS_ANALYTICS_ENABLED = False

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "tests.urls"

REST_FRAMEWORK = {
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "quickscale_forms_submit": "5/hour",
    },
    # The generated settings install the shared rule 9 handler; the module
    # suite mirrors it so error responses assert the shipped shape.
    "EXCEPTION_HANDLER": "quickscale_core.runtime.conventions.exception_handler",
}

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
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

# The fixed test database name (instead of the default
# test_test_quickscale_notifications), together with reuse_db in conftest.py,
# avoids ownership/duplicate-database failures on rerun under a restricted role.
DATABASES = {
    "default": suite_database(
        "notifications", test_database_name="qs_notifications_test"
    ),
}

USE_TZ = True
TIME_ZONE = "UTC"
USE_X_FORWARDED_FOR = False
TRUSTED_PROXY_COUNT = 0
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "/static/"

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
DEFAULT_FROM_EMAIL = "default@example.com"

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}

QS_NOTIFICATIONS_ENABLED = True
QS_NOTIFICATIONS_EXTENSION = (
    "quickscale_modules_notifications.extension.NotificationsExtension"
)
QS_NOTIFICATIONS_PROVIDER = "resend"
QS_NOTIFICATIONS_SENDER_NAME = "QuickScale"
QS_NOTIFICATIONS_SENDER_EMAIL = "noreply@quickscale.example"
QS_NOTIFICATIONS_REPLY_TO_EMAIL = "support@example.com"
QS_NOTIFICATIONS_RESEND_DOMAIN = "mg.example.com"
QS_NOTIFICATIONS_RESEND_API_KEY_ENV_VAR = "RESEND_API_KEY"
QS_NOTIFICATIONS_WEBHOOK_SECRET_ENV_VAR = "QS_NOTIFICATIONS_WEBHOOK_SECRET"
QS_NOTIFICATIONS_RESEND_API_KEY = "test-resend-api-key"
# Synthetic, non-secret fixture for the Svix-shaped webhook signing secret:
# base64 of sixteen literal "a" bytes. The human-readable variant previously
# here (base64 of "test-webhook-secret") tripped the gate's generic-api-key
# entropy rule as a false positive.
QS_NOTIFICATIONS_WEBHOOK_SECRET = "whsec_YWFhYWFhYWFhYWFhYWFhYQ=="
QS_NOTIFICATIONS_DEFAULT_TAGS = ["quickscale", "transactional"]
QS_NOTIFICATIONS_ALLOWED_TAGS = [
    "quickscale",
    "transactional",
    "notifications",
    "auth",
    "forms",
    "ops",
    "testing",
]
QS_NOTIFICATIONS_WEBHOOK_TTL_SECONDS = 300

_MODULES_ROOT = Path(__file__).resolve().parents[3] / "quickscale_modules"
MODULE_SETTINGS_SCHEMA = module_settings_schema(
    _MODULES_ROOT, "notifications", "orgs", "forms"
)
