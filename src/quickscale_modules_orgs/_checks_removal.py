"""Provider-ID and removal-obligation system checks for the orgs module."""

from __future__ import annotations

from django.core.checks import Error

import quickscale_modules_orgs._checks_structure as _checks_structure
import quickscale_modules_orgs._removal_declarations as _removal_declarations
from quickscale_modules_orgs._removal_declarations import (
    organization_removal_obligations,
    removal_boundary_implementations,
)
from quickscale_modules_orgs._removal_provider_ids import (
    external_provider_obligation_mismatches,
)
from quickscale_modules_orgs._removal_types import RemovalBoundary
from quickscale_modules_orgs._tenancy_discovery import get_tenant_models


def check_provider_id_conformance(
    _app_configs: object = None, **kwargs: object
) -> list:
    """Error on tenant-model provider-ID fields that nothing classifies.

    Walks :func:`get_tenant_models` and reports every non-relational ``*_id``
    field that has no declared refuse-or-reconcile obligation and no
    ``provider_id_classification`` entry on its model.  A module declares its
    provider fields from its own ``AppConfig``; a project-owned model
    classifies its own fields without editing vendored ``orgs`` source.

    Returns:
        A list of ``Error`` instances, one per uncovered, stale, or malformed
        declaration.
    """
    try:
        tenant_models = get_tenant_models()
    except Exception as exc:
        return [
            Error(
                f"Failed to discover tenant models for provider-ID conformance: {exc}",
                hint="Ensure Django apps are fully loaded before this check runs.",
                id="quickscale_orgs.E001",
            )
        ]

    try:
        mismatches = external_provider_obligation_mismatches(
            tenant_models,
            obligations=_removal_declarations.organization_removal_obligations,
        )
    except (TypeError, ValueError, RuntimeError) as exc:
        return [
            Error(
                f"Failed to read the declared organization-removal obligations: {exc}",
                hint=(
                    "Declare each app's obligations as an AppConfig "
                    "'removal_obligations' tuple or method."
                ),
                id="quickscale_orgs.E001",
            )
        ]

    hint = (
        "Classify every non-relational *_id field on a tenant model in its "
        "provider_id_classification mapping: 'provider-backed' for an "
        "identifier of provider-held state (quickscale_orgs_purge_organization refuses while a "
        "row carries a value), or 'not-provider-backed' for a project-internal "
        "identifier the purge may delete with the row."
    )
    return [
        Error(mismatch, hint=hint, id="quickscale_orgs.E001") for mismatch in mismatches
    ]


# Boundary implementations that must route their stages through the shared
# coordinator are declared by each boundary's owner on its own ``AppConfig``
# as ``boundary -> (shipping app name, implementation module, entry function
# every removal path reaches)``.  A boundary whose shipping app is not
# installed has no implementation here.
def _boundary_implementations() -> dict[RemovalBoundary, tuple[str, str, str]]:
    """Return the removal boundary implementations declared by installed apps."""
    return removal_boundary_implementations()


def check_removal_obligation_discharge(
    _app_configs: object = None, **kwargs: object
) -> list:
    """Error when the coordinator contract cannot discharge a declaration.

    The check fails in four cases:

    1. A discovered obligation declares an action its boundary has no
       coordinator route for, because only a boundary that bypasses the shared
       coordinator could meet it.
    2. A boundary implementation does not route one of its stages through the
       coordinator, or never calls its completeness guard, so a skipped
       obligation would pass silently.
    3. An obligation declares provider reconciliation for account deletion
       while carrying provider fields no boundary guard reconciles, because
       the shared account-deletion stage reconciles only provider state its
       own adapters own.
    4. An obligation declares a provider field on a model no removal boundary
       can inspect for the organization — the model carries no
       ``organization_id`` and is not the organization row itself.

    Returns:
        A list of ``Error`` instances, one per unsupported declaration.
    """
    try:
        obligations = organization_removal_obligations()
    except (TypeError, ValueError, RuntimeError) as exc:
        return [
            Error(
                f"Failed to discover organization-removal obligations: {exc}",
                hint=(
                    "Declare each app's obligations as an AppConfig "
                    "'removal_obligations' tuple or method."
                ),
                id="quickscale_orgs.E002",
            )
        ]

    messages: list = []
    for obligation in obligations:
        messages.extend(_checks_structure._obligation_mismatch_messages(obligation))
    messages.extend(
        _checks_structure._boundary_wiring_messages(
            boundary_implementations=_boundary_implementations
        )
    )
    return messages
