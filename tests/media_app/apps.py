"""Django application configuration for the storage inventory fixture app."""

from django.apps import AppConfig


class MediaAppConfig(AppConfig):
    """Register the inventory fixture model under the ``tests`` label."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "tests.media_app"
    label = "tests"
