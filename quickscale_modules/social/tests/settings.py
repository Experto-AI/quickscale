"""Django settings for QuickScale social module tests.

Uses PostgreSQL unconditionally.  Configure the connection via env vars:

* ``QS_SOCIAL_DB_NAME`` (default: ``test_quickscale_social``)
* ``QS_SOCIAL_DB_USER`` (default: ``quickscale_test_role``)
* ``QS_SOCIAL_DB_PASSWORD`` (default: ``""``)
* ``QS_SOCIAL_DB_HOST`` (default: ``localhost``)
* ``QS_SOCIAL_DB_PORT`` (default: ``5432``)
"""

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

SECRET_KEY = suite_secret_key("social")
DEBUG = True
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "quickscale_modules_orgs",
    "quickscale_modules_social",
    # The page templates render through the kit's ``qs_ui`` tags, so the
    # metadata shell fixture can load them.
    "quickscale_ui",
]

QS_ORGS_ENABLED = True
QS_ORGS_INVITE_RATE_LIMIT = "20/day"
QS_ORGS_PENDING_INVITATION_LIMIT = 50
QS_ORGS_ORGANIZATIONS_PER_PAGE = 50
QS_ORGS_MODE = "saas"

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

ROOT_URLCONF = "tests.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [str(Path(__file__).resolve().parent / "templates")],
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
    "default": suite_database("social", user="quickscale_test_role"),
}

USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "/static/"

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}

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
QS_SOCIAL_LINK_TREE_PATH = "/social"
QS_SOCIAL_EMBEDS_PATH = "/social/embeds"
QS_SOCIAL_INTEGRATION_BASE_PATH = "/_quickscale/social/"
QS_SOCIAL_INTEGRATION_EMBEDS_PATH = "/_quickscale/social/embeds/"

# Rule 3: the compiled option schema the generic startup check reads, derived
# from the module's own manifest so it can never drift from the declarations.
_MODULES_ROOT = Path(__file__).resolve().parents[3] / "quickscale_modules"
MODULE_SETTINGS_SCHEMA = module_settings_schema(_MODULES_ROOT, "social", "orgs")
