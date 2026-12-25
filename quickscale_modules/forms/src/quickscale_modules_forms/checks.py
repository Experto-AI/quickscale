"""Startup checks for the QuickScale Forms module.

Rule 10: these functions are run from ``AppConfig.ready()`` through
``quickscale_core.runtime.register_module_checks``, so a failure refuses
``runserver``, ``migrate``, and ``manage.py check`` alike.

Rule 12: the declared options (presence, type, bounds) are validated by
the generic settings check, registered first from ``ready()``; this check
covers what options cannot express: the two signed-time-token age options
must form a positive-width window, or every submission on a
screening-enabled form would be stored as spam.
"""

from __future__ import annotations

from django.conf import settings
from django.core.checks import CheckMessage, Error

from quickscale_core.runtime import module_settings_are_supplied


def check_signed_time_token_age_window(
    _app_configs: object = None,
    **kwargs: object,
) -> list[CheckMessage]:
    """Fail startup when the signed-time-token age window has no width."""
    if not module_settings_are_supplied("forms"):
        # The generic settings check names the missing declared setting;
        # this check stays silent until the project is fully applied.
        return []
    if not settings.QS_FORMS_SIGNED_TIME_TOKEN_ENABLED:
        return []
    minimum = settings.QS_FORMS_SIGNED_TIME_TOKEN_MIN_AGE_SECONDS
    maximum = settings.QS_FORMS_SIGNED_TIME_TOKEN_MAX_AGE_SECONDS
    if minimum < maximum:
        return []
    return [
        Error(
            "QS_FORMS_SIGNED_TIME_TOKEN_MIN_AGE_SECONDS "
            f"({minimum}) must be lower than "
            "QS_FORMS_SIGNED_TIME_TOKEN_MAX_AGE_SECONDS "
            f"({maximum}), or no token age can pass and every submission "
            "would be stored as spam. Set "
            "signed_time_token_min_age_seconds below "
            "signed_time_token_max_age_seconds in quickscale.yml and "
            "re-apply.",
            id="quickscale_forms.E001",
        )
    ]
