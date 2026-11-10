"""Django app configuration for the QuickScale UI kit."""

from django.apps import AppConfig


class QuickscaleUIConfig(AppConfig):
    """Configuration for the QuickScale UI kit app."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "quickscale_ui"
    verbose_name = "QuickScale UI"
