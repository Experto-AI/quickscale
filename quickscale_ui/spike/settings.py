"""Settings for the scratch UI kit comparison page.

The page renders the kit tags and the shadcn reference column.  It is a
spike artifact only: no generated project and no generated theme use it.
"""

from __future__ import annotations

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

SECRET_KEY = "quickscale-ui-spike-not-a-secret"  # noqa: S105 - scratch dev settings
DEBUG = True
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "quickscale_ui",
]

MIDDLEWARE = [
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "spike.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [],
        },
    }
]

STATIC_URL = "/static/"
STATICFILES_DIRS = [("spike", BASE_DIR / "dist")]
STATIC_ROOT = BASE_DIR / "staticfiles"

USE_TZ = True
