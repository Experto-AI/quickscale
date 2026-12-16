"""Analytics test settings with orgs installed beside analytics.

The default suite settings install no orgs app, proving the dashboard
guard works when orgs is absent. This variant adds orgs and its tenant
middleware back so the same dashboard tests also run with orgs
installed:

    scripts/provision_ci_postgres.sh run --profile restricted -- \\
        poetry run pytest quickscale_modules/analytics/tests/test_views.py \\
        --ds=tests.settings_with_orgs
"""

from copy import deepcopy

from quickscale_core.testing.settings import module_settings_schema

from tests import settings as base_settings

SHARED_TEST_TEMPLATES = base_settings.SHARED_TEST_TEMPLATES
SECRET_KEY = base_settings.SECRET_KEY
DEBUG = base_settings.DEBUG
ALLOWED_HOSTS = deepcopy(base_settings.ALLOWED_HOSTS)

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.admin",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "quickscale_modules_orgs",
    "quickscale_modules_analytics",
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

ROOT_URLCONF = "tests.urls_with_orgs"
TEMPLATES = deepcopy(base_settings.TEMPLATES)
DATABASES = deepcopy(base_settings.DATABASES)
USE_TZ = base_settings.USE_TZ
TIME_ZONE = base_settings.TIME_ZONE
DEFAULT_AUTO_FIELD = base_settings.DEFAULT_AUTO_FIELD
STATIC_URL = base_settings.STATIC_URL
LOGIN_URL = base_settings.LOGIN_URL

QS_ORGS_ENABLED = True
QS_ORGS_INVITE_RATE_LIMIT = "20/day"
QS_ORGS_PENDING_INVITATION_LIMIT = 50
QS_ORGS_ORGANIZATIONS_PER_PAGE = 50
QS_ORGS_MODE = "saas"

QS_ANALYTICS_ENABLED = base_settings.QS_ANALYTICS_ENABLED
QS_ANALYTICS_PROVIDER = base_settings.QS_ANALYTICS_PROVIDER
QS_ANALYTICS_POSTHOG_API_KEY_ENV_VAR = (
    base_settings.QS_ANALYTICS_POSTHOG_API_KEY_ENV_VAR
)
QS_ANALYTICS_POSTHOG_HOST_ENV_VAR = base_settings.QS_ANALYTICS_POSTHOG_HOST_ENV_VAR
QS_ANALYTICS_POSTHOG_HOST = base_settings.QS_ANALYTICS_POSTHOG_HOST
QS_ANALYTICS_EXCLUDE_DEBUG = base_settings.QS_ANALYTICS_EXCLUDE_DEBUG
QS_ANALYTICS_EXCLUDE_STAFF = base_settings.QS_ANALYTICS_EXCLUDE_STAFF
QS_ANALYTICS_ANONYMOUS_BY_DEFAULT = base_settings.QS_ANALYTICS_ANONYMOUS_BY_DEFAULT
QS_ANALYTICS_POSTHOG_API_KEY = base_settings.QS_ANALYTICS_POSTHOG_API_KEY
QS_ANALYTICS_POSTHOG_HOST_OVERRIDE = base_settings.QS_ANALYTICS_POSTHOG_HOST_OVERRIDE

MODULES_ROOT = base_settings.MODULES_ROOT
MODULE_SETTINGS_SCHEMA = module_settings_schema(MODULES_ROOT, "analytics", "orgs")
