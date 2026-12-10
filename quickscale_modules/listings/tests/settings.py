"""Django settings for listings module tests"""

from pathlib import Path

from quickscale_core.testing.settings import (
    module_settings_schema,
    suite_database,
    suite_secret_key,
)

BASE_DIR = Path(__file__).resolve().parent.parent
SHARED_TEST_TEMPLATES = (
    Path(__file__).resolve().parents[3] / "tests_shared" / "templates"
)

# BYPASSRLS escape hatch removed from settings.py AND conftest.py.
# No module test code automatically primes QS_ALLOW_BYPASSRLS.
# NOBYPASSRLS is the default for module test suites. Mark individual
# tests that need BYPASSRLS with @pytest.mark.bypass_rls.
# Set QS_ALLOW_BYPASSRLS=1 in the shell to include bypass_rls tests.

SECRET_KEY = suite_secret_key("listings")

DEBUG = True

ALLOWED_HOSTS: list[str] = []

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "django_filters",
    "markdownx",
    "quickscale_modules_orgs",
    "quickscale_modules_storage",
    "quickscale_modules_listings",
    # Listings page templates render through the kit's ``qs_ui`` tags, so the
    # kit app (its tag library and partials) must be installed in the suite.
    "quickscale_ui",
    "tests.listing_app.apps.ListingAppConfig",  # ConcreteListing fixture app
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    # The listings views serve htmx filter fragments through the kit helpers,
    # which read ``request.htmx``; the kit middleware attaches messages and
    # turns login redirects and 403s into htmx answers.
    "django_htmx.middleware.HtmxMiddleware",
    "quickscale_ui.middleware.QuickScaleHtmxMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "quickscale_modules_orgs.middleware.TenantMiddleware",
]

# SaaS mode for org-scoped route testing
QS_ORGS_ENABLED = True
QS_ORGS_INVITE_RATE_LIMIT = "20/day"
QS_ORGS_PENDING_INVITATION_LIMIT = 50
QS_ORGS_ORGANIZATIONS_PER_PAGE = 50
QS_ORGS_MODE = "saas"

ROOT_URLCONF = "tests.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [SHARED_TEST_TEMPLATES],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# Database
DATABASES = {
    "default": suite_database("listings", user="quickscale_test_role"),
}

# Static files
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Media files
MEDIA_URL = "/media/"
MEDIA_URL_SUFFIX = ""
MEDIA_ROOT = BASE_DIR / "tests" / "media"

# Default primary key field type
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

USE_TZ = True

# Logging settings required when tests configure this module as default settings
LOGGING_CONFIG = None
LOGGING: dict[str, object] = {}

# Listings module settings
QS_LISTINGS_ENABLED = True
QS_LISTINGS_PER_PAGE = 12
QS_LISTINGS_API_RATE_LIMIT = "5/hour"

# Rule 3: storage's declared settings, so installing it here satisfies both
# its generic settings check and the rule 35 vendor check.
QS_STORAGE_ENABLED = True
QS_STORAGE_BACKEND = "local"
QS_STORAGE_PUBLIC_BASE_URL = ""
AWS_STORAGE_BUCKET_NAME = ""
AWS_S3_ENDPOINT_URL = ""
AWS_S3_REGION_NAME = ""
QS_STORAGE_ACCESS_KEY_ID_ENV_VAR = "AWS_ACCESS_KEY_ID"
QS_STORAGE_SECRET_ACCESS_KEY_ENV_VAR = "AWS_SECRET_ACCESS_KEY"
AWS_DEFAULT_ACL = ""
AWS_QUERYSTRING_AUTH = False
AWS_ACCESS_KEY_ID = ""
AWS_SECRET_ACCESS_KEY = ""

# Rule 3: the compiled option schema the generic startup check reads.  The
# test settings generate it from the module's own manifest, the form rule 3
# allows, so it can never drift from the declared options.
_MODULES_ROOT = Path(__file__).resolve().parents[3] / "quickscale_modules"
MODULE_SETTINGS_SCHEMA = module_settings_schema(
    _MODULES_ROOT, "listings", "orgs", "storage"
)

# DRF configuration mirroring the generated settings: session authentication
# only, the composed JSON renderer and parser defaults (rule 9), the one
# QuickScale error shape, core's default throttle classes (the publish view
# attaches its rate by scope alone, rule 32), and the publish scope rate the
# module wiring contributes (Module Conventions rules 9 and 32).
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
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "quickscale_core.runtime.drf.QuickscaleScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "1200/hour",
        "user": "3000/hour",
        "quickscale_listings_api": "5/hour",
    },
    "EXCEPTION_HANDLER": "quickscale_core.runtime.conventions.exception_handler",
}

# Markdownx settings (the shared mount and its globals belong to storage,
# rule 41; the value mirrors what storage's adapter writes)
MARKDOWNX_MARKDOWN_EXTENSIONS = [
    "markdown.extensions.fenced_code",
    "markdown.extensions.tables",
    "markdown.extensions.toc",
]
MARKDOWNX_MEDIA_PATH = "markdownx/"
