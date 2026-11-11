"""Django settings for testing CRM module"""

from pathlib import Path

from quickscale_core.testing.settings import (
    module_settings_schema,
    suite_database,
    suite_secret_key,
)

SHARED_TEST_TEMPLATES = (
    Path(__file__).resolve().parents[3] / "tests_shared" / "templates"
)

# BYPASSRLS escape hatch removed from settings.py AND conftest.py.
# No module test code automatically primes QS_ALLOW_BYPASSRLS.
# NOBYPASSRLS is the default for module test suites. Mark individual
# tests that need BYPASSRLS with @pytest.mark.bypass_rls.
# Set QS_ALLOW_BYPASSRLS=1 in the shell to include bypass_rls tests.

SECRET_KEY = suite_secret_key("crm")
DEBUG = True

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.admin",
    "django.contrib.sessions",
    "django.contrib.messages",
    "rest_framework",
    "django_filters",
    "quickscale_modules_orgs",
    "quickscale_modules_crm",
    # CRM page templates render through the kit's ``qs_ui`` tags, so the kit
    # app (its tag library and partials) must be installed in the suite.
    "quickscale_ui",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "quickscale_modules_orgs.middleware.TenantMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

DATABASES = {
    "default": suite_database("crm", user="quickscale_test_role"),
}

ROOT_URLCONF = "tests.urls"

REST_FRAMEWORK = {
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
    ],
}

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [SHARED_TEST_TEMPLATES],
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

USE_TZ = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

QS_ORGS_ENABLED = True
QS_ORGS_INVITE_RATE_LIMIT = "20/day"
QS_ORGS_PENDING_INVITATION_LIMIT = 50
QS_ORGS_ORGANIZATIONS_PER_PAGE = 50
QS_ORGS_MODE = "saas"

LOGIN_URL = "/accounts/login/"

# Required CRM settings (fail-hard: no silent defaults)
QS_CRM_ENABLED = True
QS_CRM_API_ENABLED = True
QS_CRM_DEALS_PER_PAGE = 25
QS_CRM_CONTACTS_PER_PAGE = 50
QS_CRM_TAGS_PER_PAGE = 50
QS_CRM_COMPANIES_PER_PAGE = 50
QS_CRM_STAGES_PER_PAGE = 50
QS_CRM_CONTACT_NOTES_PER_PAGE = 50
QS_CRM_DEAL_NOTES_PER_PAGE = 50

# Rule 3: the compiled option schema the generic startup check reads, derived
# from the module's own manifest so it can never drift from the declarations.
_MODULES_ROOT = Path(__file__).resolve().parents[3] / "quickscale_modules"
MODULE_SETTINGS_SCHEMA = module_settings_schema(_MODULES_ROOT, "crm", "orgs")
