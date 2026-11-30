"""Declaration and classification system checks for the orgs module."""

from __future__ import annotations

from django.core.checks import Warning, register

import quickscale_modules_orgs._personal_data as _personal_data
from quickscale_modules_orgs.tenancy import (
    _is_implicit_m2m_through,
    get_tenant_m2m_through_models,
    get_unclassified_concrete_models,
)


@register("quickscale_orgs")
def check_model_classification(_app_configs: object = None, **kwargs: object) -> list:
    """Warn about concrete project models without tenant markers.

    Every concrete model from a project-owned app must either declare the
    tenant manager/base-model contract or provide a reasoned
    ``tenant_excluded`` marker. Unclassified models emit
    ``quickscale_orgs.W005``.

    Returns:
        A list of ``CheckMessage`` instances.
    """
    messages: list = []

    try:
        unclassified = get_unclassified_concrete_models()
    except Exception as exc:
        messages.append(
            Warning(
                f"Failed to discover concrete project models: {exc}",
                hint="Ensure Django apps are fully loaded before this check runs.",
                id="quickscale_orgs.W005",
            )
        )
        return messages

    for model in unclassified:
        hint_parts: list[str] = [
            "Inherit TenantModel, directly or through a module's abstract "
            "base (for example AbstractListing or BaseSocialItem), so the "
            "model carries the tenant contract.",
        ]
        if not model._meta.auto_created:
            hint_parts.append(
                "Alternatively, add a reasoned 'tenant_excluded' class "
                "attribute to mark the model excluded."
            )
        # Auto-created M2M through models that reach this point could not
        # be classified by relation inference (the related models
        # themselves are unclassified).  Advise adding them manually.
        if _is_implicit_m2m_through(model):
            hint_parts.append(
                "Auto-created ManyToMany through model — ensure its "
                "project-owned related models declare their markers so "
                "relation inference can classify it automatically."
            )
        messages.append(
            Warning(
                f"Concrete project model {model._meta.app_label}.{model.__name__} "
                "is not classified by tenant markers.",
                hint=" ".join(hint_parts),
                id="quickscale_orgs.W005",
            )
        )

    return messages


@register("quickscale_orgs")
def check_tenant_m2m_through_tables(
    _app_configs: object = None, **kwargs: object
) -> list:
    """Warn about auto-created ManyToMany through tables between tenant models.

    The relation set is derived from each declaring model's
    ``ManyToManyField`` endpoints, so a project-owned or new through table is
    covered without editing vendored module source.  Every such table carries
    no ``organization`` column and no FORCE-RLS policy; the tenant-table
    conformance gate records the reviewed deferrals and fails a new one, while
    this warning keeps the known-unprotected pattern visible in ``manage.py
    check`` output.

    Returns:
        A list of ``Warning`` instances, one per derived tenant-to-tenant
        through table.
    """
    try:
        through_models = get_tenant_m2m_through_models()
    except Exception:
        return [
            Warning(
                "Failed to derive tenant-to-tenant ManyToMany through tables; "
                "run the documented read-only database checks.",
                hint="Ensure Django apps are fully loaded before this check runs.",
                id="quickscale_orgs.W008",
            )
        ]

    hint = (
        "Create an explicit through model carrying organization_id with "
        "FORCE RLS and a composite foreign key, or record the known-unprotected "
        "deferral in the tenant-table conformance registry until the migration "
        "release protects it; a new through table fails that gate."
    )
    return [
        Warning(
            f"Auto-created ManyToMany through table "
            f"{model._meta.app_label}.{model.__name__} relates tenant models "
            "but carries no organization column or FORCE-RLS policy.",
            hint=hint,
            id="quickscale_orgs.W008",
        )
        for model in through_models
    ]


@register("quickscale_orgs")
def check_personal_data_declarations(
    _app_configs: object = None, **kwargs: object
) -> list:
    """Warn about personal-data declaration gaps.

    Every concrete project-owned model's candidate field — a relation to
    ``AUTH_USER_MODEL``, an ``EmailField``, a ``GenericIPAddressField``, a file
    field, or free text on a model that references the user — must be declared
    with its treatment, or excluded with a reason, through the owning app's
    ``personal_data_declarations`` capability, and a treatment other than
    ``KEEP_LINK`` must be executed by that app's own ``anonymize_handlers``
    capability (Module Conventions rule 49).  Either kind of gap emits
    ``quickscale_orgs.W006``.

    Returns:
        A list of ``CheckMessage`` instances.
    """
    try:
        gaps = _personal_data.personal_data_coverage_gaps()
    except Exception as exc:
        return [
            Warning(
                f"Failed to read the declared personal-data treatments: {exc}",
                hint="Ensure Django apps are fully loaded before this check runs.",
                id="quickscale_orgs.W006",
            )
        ]

    return [
        Warning(
            f"Personal-data declaration gap: {gap}",
            hint=(
                "Declare the field's treatment, or an exclusion with a reason, "
                "in the owning app's 'personal_data_declarations' capability "
                "beside its anonymization handler; a treatment other than "
                "KEEP_LINK must also be executed by that app's "
                "'anonymize_handlers' capability (Module Conventions rule 49)."
            ),
            id="quickscale_orgs.W006",
        )
        for gap in gaps
    ]
