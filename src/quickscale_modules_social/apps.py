"""Django app configuration for QuickScale social."""

from collections.abc import Callable

from django.apps import AppConfig

from quickscale_core.runtime import register_module_settings_check


class QuickscaleSocialConfig(AppConfig):
    """Configuration for the QuickScale social module."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "quickscale_modules_social"
    label = "quickscale_social"
    verbose_name = "QuickScale Social"

    def organization_cache_invalidation_hooks(
        self,
    ) -> tuple[Callable[[object], None], ...]:
        """Declare social's organization-cache invalidation hook (rule 4).

        The purge boundary collects every installed app's declared hook through
        the shared core helper, so social deletes its bare and organization
        partitions under the partition locks that serialize with fills.  Social
        does not declare the generic ``organization_cache_keys`` capability:
        that unlocked clear would race its locked hook on ``DatabaseCache`` rows.
        """
        from quickscale_modules_social import services

        return (services.invalidate_organization_cache,)

    def ready(self) -> None:
        """Register rule 3's generic settings check for this module."""
        register_module_settings_check(self, "social")
