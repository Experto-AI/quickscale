"""Django settings for testing Forms module"""

import os
import tempfile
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

SECRET_KEY = suite_secret_key("forms")
DEBUG = True
BASE_DIR = Path(tempfile.mkdtemp(prefix="qs_forms_test_state_"))

QS_ORGS_ENABLED = True
QS_ORGS_INVITE_RATE_LIMIT = "20/day"
QS_ORGS_PENDING_INVITATION_LIMIT = 50
QS_ORGS_ORGANIZATIONS_PER_PAGE = 50
QS_ORGS_MODE = "saas"

# The notifications webhook signing secret must resolve and be Svix-shaped
# because the suite installs notifications enabled; its rule 35 startup check
# refuses an empty or undecodable value.
os.environ.setdefault(
    "QS_NOTIFICATIONS_WEBHOOK_SECRET",
    "whsec_YWFhYWFhYWFhYWFhYWFhYQ==",
)

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.admin",
    "django.contrib.sessions",
    "django.contrib.messages",
    "rest_framework",
    "django_filters",
    "quickscale_modules_orgs",
    "quickscale_modules_forms",
    "quickscale_modules_notifications",
    # The public form page renders through the kit's ``qs_ui`` tags, so the
    # kit app (its tag library and partials) must be installed in the suite.
    "quickscale_ui",
]

# required settings; AppConfig.ready() will fail startup otherwise.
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

# Rule 3: the compiled option schema the generic startup check reads, derived
# from the module's own manifest so it can never drift from the declarations.
_MODULES_ROOT = Path(__file__).resolve().parents[3] / "quickscale_modules"
MODULE_SETTINGS_SCHEMA = module_settings_schema(
    _MODULES_ROOT, "forms", "notifications", "orgs"
)

# notifications (forms requires it; every declared value is a complete stub)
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

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "quickscale_modules_orgs.middleware.TenantMiddleware",
]

DATABASES = {
    "default": suite_database("forms", user="quickscale_test_role"),
}

ROOT_URLCONF = "tests.urls"

REST_FRAMEWORK = {
    "EXCEPTION_HANDLER": "quickscale_core.runtime.conventions.exception_handler",
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
    ],
    # Mirror the generated settings: core's default throttle classes (the
    # submit view attaches its rate by scope alone, rule 32).
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "quickscale_core.runtime.drf.QuickscaleScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "1200/hour",
        "user": "3000/hour",
        "quickscale_forms_submit": "5/hour",
    },
}

USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# trusted-proxy settings required by get_client_ip()
USE_X_FORWARDED_FOR = False
TRUSTED_PROXY_COUNT = 0

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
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
    },
]

DEFAULT_FROM_EMAIL = "noreply@example.com"
