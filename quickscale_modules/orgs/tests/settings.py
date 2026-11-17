"""Django settings for QuickScale organizations module tests.

Uses PostgreSQL unconditionally.  Configure the connection via env vars:

* ``QS_ORGS_DB_NAME`` (default: ``test_quickscale_orgs``)
* ``QS_ORGS_DB_USER`` (default: ``postgres``)
* ``QS_ORGS_DB_PASSWORD`` (default: ``""``)
* ``QS_ORGS_DB_HOST`` (default: ``localhost``)
* ``QS_ORGS_DB_PORT`` (default: ``5432``)
"""

import os
import tempfile
from pathlib import Path

from quickscale_core.testing.settings import (
    module_settings_schema,
    suite_database,
    suite_secret_key,
)

_MODULES_ROOT = Path(__file__).resolve().parents[3] / "quickscale_modules"

# BYPASSRLS escape hatch removed from settings.py AND conftest.py.
# No module test code automatically primes QS_ALLOW_BYPASSRLS.
# NOBYPASSRLS is the default for module test suites. Mark individual
# tests that need BYPASSRLS with @pytest.mark.bypass_rls.
# Set QS_ALLOW_BYPASSRLS=1 in the shell to include bypass_rls tests.

SECRET_KEY = suite_secret_key("orgs")
DEBUG = True
# The journal-location guard treats DEBUG=False as production; the suite
# exercises command paths, not a deployment, so it uses the development flag.
os.environ.setdefault("QS_ALLOW_LOCAL_PURGE_AUTHORITY", "1")
ALLOWED_HOSTS = ["*"]
BASE_DIR = Path(tempfile.mkdtemp(prefix="qs_orgs_test_state_"))

# This suite installs billing and notifications enabled; their rule 35
# startup checks need the Stripe and Resend webhook secrets to resolve and the
# notifications webhook secret to be Svix-shaped.
os.environ.setdefault("STRIPE_SECRET_KEY", "sk_test_orgs_suite")
os.environ.setdefault("QS_BILLING_WEBHOOK_SECRET", "whsec_orgs_suite")
os.environ.setdefault(
    "QS_NOTIFICATIONS_WEBHOOK_SECRET",
    "whsec_YWFhYWFhYWFhYWFhYWFhYQ==",
)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "django.contrib.sites",
    "allauth",
    "allauth.account",
    "quickscale_modules_auth",
    "quickscale_modules_orgs",
    "quickscale_modules_analytics",
    "quickscale_modules_billing",
    # The billing pricing page the orgs create flow follows renders through
    # the kit's ``qs_ui`` tags, so the kit app must be installed here too.
    "quickscale_ui",
    "quickscale_modules_social",
    "quickscale_modules_forms",
    "quickscale_modules_listings",
    "quickscale_modules_blog",
    "quickscale_modules_crm",
    "quickscale_modules_backups",
    "quickscale_modules_notifications",
    "tests.project_tenant_app.apps.ProjectTenantAppConfig",
    "tests.provider_id_app.apps.ProviderIdAppConfig",
    "tests.media_obligation_app.apps.MediaObligationAppConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "quickscale_modules_orgs.middleware.TenantMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    # The suite renders blog, listings and CRM pages through the kit's htmx
    # helpers, which read ``request.htmx``; the kit middleware attaches
    # messages and turns login redirects and 403s into htmx answers.
    "django_htmx.middleware.HtmxMiddleware",
    "quickscale_ui.middleware.QuickScaleHtmxMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "tests.urls"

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
    "default": suite_database("orgs"),
}

USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "/static/"
SITE_ID = 1
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_ALLOW_REGISTRATION = True
ACCOUNT_ADAPTER = "quickscale_modules_auth.allauth_adapter.QuickscaleAccountAdapter"
AUTH_USER_MODEL = "quickscale_auth.User"
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
LOGIN_REDIRECT_URL = "/"
QS_ORGS_ENABLED = True
QS_ORGS_MODE = "solo"
QS_ORGS_INVITE_RATE_LIMIT = "20/day"
QS_ORGS_PENDING_INVITATION_LIMIT = 50
QS_ORGS_ORGANIZATIONS_PER_PAGE = 50
USE_X_FORWARDED_FOR = False
TRUSTED_PROXY_COUNT = 0

# DRF configuration mirroring the generated settings: session authentication
# only, the composed JSON renderer and parser defaults (rule 9), and the one
# QuickScale error shape.
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
    ],
    # The orgs wiring contributes the invitation throttle scopes (rule 32).
    "DEFAULT_THROTTLE_RATES": {
        "quickscale_orgs_invite": "20/day",
        "quickscale_orgs_invite_organization": "20/day",
    },
    "EXCEPTION_HANDLER": "quickscale_core.runtime.conventions.exception_handler",
}

# Rule 3: every declared setting of the installed modules, so each module's
# generic startup check runs against a complete stub.
# auth
QS_AUTH_ENABLED = True
SESSION_COOKIE_AGE = 1209600
# billing
QS_BILLING_ENABLED = True
QS_BILLING_PUBLISHABLE_KEY_ENV_VAR = "STRIPE_PUBLISHABLE_KEY"
QS_BILLING_SECRET_KEY_ENV_VAR = "STRIPE_SECRET_KEY"
QS_BILLING_WEBHOOK_SECRET_ENV_VAR = "QS_BILLING_WEBHOOK_SECRET"
QS_BILLING_PUBLISHABLE_KEY = "pk_test_orgs_suite"
QS_BILLING_SECRET_KEY = "sk_test_orgs_suite"
QS_BILLING_WEBHOOK_SECRET = "whsec_orgs_suite"
QS_BILLING_CURRENCY = "usd"
QS_BILLING_API_RATE_LIMIT = "30/hour"
QS_BILLING_TRANSACTIONS_PER_PAGE = 25
QS_BILLING_PLANS_PER_PAGE = 25
# social
QS_SOCIAL_ENABLED = True
QS_SOCIAL_LINK_TREE_ENABLED = True
QS_SOCIAL_LAYOUT_VARIANT = "list"
QS_SOCIAL_EMBEDS_ENABLED = True
QS_SOCIAL_PROVIDER_ALLOWLIST = [
    "facebook",
    "instagram",
    "linkedin",
    "tiktok",
    "x",
    "youtube",
]
QS_SOCIAL_CACHE_TTL_SECONDS = 300
QS_SOCIAL_LINKS_PER_PAGE = 24
QS_SOCIAL_EMBEDS_PER_PAGE = 12
# forms
QS_FORMS_ENABLED = True
QS_FORMS_API_ENABLED = True
QS_FORMS_RATE_LIMIT = "5/hour"
QS_FORMS_SPAM_PROTECTION_ENABLED = True
QS_FORMS_SUBMISSIONS_PER_PAGE = 25
QS_FORMS_PER_PAGE = 25
QS_FORMS_RETENTION_DAYS = 365
# listings
QS_LISTINGS_ENABLED = True
QS_LISTINGS_PER_PAGE = 12
QS_LISTINGS_API_RATE_LIMIT = "5/hour"
# blog
QS_BLOG_ENABLED = True
# blog requires storage (rule 5); its seam asks the required module's
# is_enabled() directly, so the switch is defined here even though this suite
# never wires storage's app or URLs.  The backend selection is still declared
# because the purge's media deletion asks storage's service where the uploads
# were written.
QS_STORAGE_ENABLED = False
QS_STORAGE_BACKEND = "local"
MEDIA_ROOT = Path(tempfile.mkdtemp(prefix="qs_orgs_test_media_"))
QS_BLOG_RSS_ENABLED = True
QS_BLOG_API_RATE_LIMIT = "5/hour"
QS_BLOG_POSTS_PER_PAGE = 10
QS_BLOG_API_UPLOAD_MAX_BYTES = 10 * 1024 * 1024
QS_BLOG_API_UPLOAD_MAX_WIDTH = 4096
QS_BLOG_API_UPLOAD_MAX_HEIGHT = 4096
QS_BLOG_API_ALLOWED_IMAGE_FORMATS = ["PNG", "JPEG", "WEBP", "GIF"]
# crm
QS_CRM_ENABLED = True
QS_CRM_API_ENABLED = True
QS_CRM_DEALS_PER_PAGE = 25
QS_CRM_CONTACTS_PER_PAGE = 50
QS_CRM_TAGS_PER_PAGE = 50
QS_CRM_COMPANIES_PER_PAGE = 50
QS_CRM_STAGES_PER_PAGE = 50
QS_CRM_CONTACT_NOTES_PER_PAGE = 50
QS_CRM_DEAL_NOTES_PER_PAGE = 50
# analytics — the debug-banner discovery test renders its org-scoped page.
QS_ANALYTICS_ENABLED = True
QS_ANALYTICS_PROVIDER = "posthog"
QS_ANALYTICS_POSTHOG_API_KEY_ENV_VAR = "POSTHOG_API_KEY"
QS_ANALYTICS_POSTHOG_HOST_ENV_VAR = "POSTHOG_HOST"
QS_ANALYTICS_POSTHOG_HOST = "https://us.i.posthog.com"
QS_ANALYTICS_EXCLUDE_DEBUG = True
QS_ANALYTICS_EXCLUDE_STAFF = False
QS_ANALYTICS_ANONYMOUS_BY_DEFAULT = True
QS_ANALYTICS_POSTHOG_API_KEY = ""
QS_ANALYTICS_POSTHOG_HOST_OVERRIDE = ""
# backups
QS_BACKUPS_ENABLED = True
QS_BACKUPS_RETENTION_DAYS = 14
QS_BACKUPS_NAMING_PREFIX = "db"
QS_BACKUPS_TARGET_MODE = "local"
QS_BACKUPS_LOCAL_DIRECTORY = ".quickscale/backups"
QS_BACKUPS_REMOTE_BUCKET_NAME = ""
QS_BACKUPS_REMOTE_PREFIX = "backups/private"
QS_BACKUPS_REMOTE_ENDPOINT_URL = ""
QS_BACKUPS_REMOTE_REGION_NAME = ""
QS_BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR = "QS_BACKUPS_REMOTE_ACCESS_KEY_ID"
QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR = "QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY"
QS_BACKUPS_AUTOMATION_ENABLED = False
QS_BACKUPS_SCHEDULE = "0 2 * * *"
# notifications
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
MEDIA_URL = "/media/"

MODULE_SETTINGS_SCHEMA = module_settings_schema(
    _MODULES_ROOT,
    "auth",
    "orgs",
    "analytics",
    "billing",
    "social",
    "forms",
    "listings",
    "blog",
    "crm",
    "backups",
    "notifications",
)
