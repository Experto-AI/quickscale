"""QuickScale organizations module checks.

Rule 10: every check is a function here.  ``AppConfig.ready()`` passes the
configuration and invariant checks below to
``quickscale_core.runtime.register_module_checks``, which runs them eagerly
(so ``runserver``, ``migrate``, and a WSGI server all refuse to start when an
error-level check fails) and registers them as ``quickscale_orgs`` system
checks.

The declared options (``QS_ORGS_MODE`` and its type/choices) are validated
by rule 3's generic settings check, registered from ``ready()`` before these.

The checks:

1. ``check_rls_role`` — the always-on BYPASSRLS/SUPERUSER
   boot guard, with its two narrow exemptions (a sanctioned privileged
   command, or the ``QS_ALLOW_BYPASSRLS=1`` escape hatch).
2. ``check_tenant_isolation`` — warns when tenant models lack
   ``organization_id`` or the exact FORCE-RLS policy contract.
3. ``check_model_classification`` — warns when a concrete project
   model has no marker-derived tenant classification.
4. ``check_tenant_manager_inheritance`` — errors when a model
   carries a ``TenantManager`` without inheriting ``TenantModel``, because
   inheritance is the only tenant marker.
5. ``check_provider_id_conformance`` — errors when a tenant model's
   non-relational ``*_id`` field is neither covered by a declared
   refuse-or-reconcile obligation nor classified by the model's own
   ``provider_id_classification`` declaration.
6. ``check_removal_obligation_discharge`` — errors when a declared
   obligation demands an action its removal boundary has no shared-coordinator
   route for, because only a boundary that bypasses the coordinator could
   discharge it.
7. ``check_personal_data_declarations`` — warns when a project-owned
   model's personal-data candidate field has no declared treatment or reasoned
   exclusion, or when a declared treatment's app contributes no anonymization
   handler.
8. ``check_tenant_reference_equality`` — warns when a foreign key
   between tenant models has no composite ``(fk, organization_id)`` constraint
   and no recorded ``tenant_reference_exemptions`` entry.
9. ``check_tenant_m2m_through_tables`` — warns when an auto-created ManyToMany
   through table relates two tenant models and therefore carries no
   ``organization`` column or FORCE-RLS policy; the tenant-table conformance
   gate records reviewed deferrals and fails a new one.
10. ``check_purge_history_reconciled`` — errors while a database restore's
   recorded purge re-application is pending (including its restore-level
   marker when no purge row was known), or while a live organization has a
   completed purge-history row; warns (W009) when that state cannot be
   inspected.  It is registered as a system check only: it reads live database
   state, the table may not exist before its migrations, and the restore and
   reconciliation commands that clear the marker must run while the check is
   red.
11. ``check_saas_staff_implies_superuser`` — errors when a SaaS-mode database
   holds a non-superuser account carrying ``is_staff``; warns (W010) when the
   auth user table cannot be inspected.  It is registered as a system check
   only: it reads live database state and the auth table may not exist before
   its migrations.

Module Conventions rule 28: the AST helpers that compare live constants and
follow a boundary implementation's entry path live in ``_checks_structure``
and are called there, while the registered checks, the privileged-command
declaration (pinned by ``quickscale_core.tests.test_privileged_command_contract``),
the RLS boot guard's ``os.environ`` reads (rule 35), and the
``_boundary_implementations`` patch seam stay on this module.

The isolation, classification, personal-data, tenant-reference equality and
through-table checks use the same marker-based discovery as the management
command.  They emit ``WARNING`` level messages so they do not block startup in development or
pre-migration states.  Use the management command for a pass/fail exit code in
CI.  They stay registered through ``@register`` rather than the eager runner:
``check_tenant_isolation`` and ``check_tenant_reference_equality`` read live
PostgreSQL catalog state, so they cannot run from ``ready()`` in processes that
must start without a database (and none of them may block a startup, being
warning-only).

``check_purge_history_reconciled`` and
``check_saas_staff_implies_superuser`` are the error-level checks that stay off
the eager runner.  It reads the preserved purge-history table and the live
organization table, both of which may not exist before migrations, and the
restore command that clears its marker must be able to run while it is red.  It
still blocks ``migrate`` (the generated pre-deploy bootstrap) and ``manage.py
check``, which is the deploy gate it exists to hold.

Django runs system checks before ``migrate`` applies anything, when a newly
generated module's tenant tables and their RLS policies or composite foreign
keys do not exist yet.  W004 and W007 therefore skip a model whose app has an
unapplied migration or whose table is absent (``_tenancy_schema``); a migrated
table that violates either contract still warns.

The RLS boot guard is the one deliberate exception to running no database
query from ``ready()``: every process, including a WSGI server that never runs
Django system checks, must refuse to start under BYPASSRLS or SUPERUSER, so
``check_rls_role`` reads ``pg_roles`` eagerly.  Django's generic
app-initialization warning is silenced around that single read, and the guard's
docstring records why the access stays in app initialization.

The role, stray-manager, provider-ID, and discharge checks run eagerly
through the helper.  The provider-ID and discharge checks are ``ERROR``
messages: they read model
and app declarations only, so they cannot depend on migration or database
state, and the states they reject are exactly the ones that would let
``quickscale_orgs_purge_organization`` delete provider-backed rows without refusal or
reconciliation.  They fail ``manage.py check`` and ``migrate`` until the
declaration is corrected.
"""

from __future__ import annotations

import ast as ast
import importlib as importlib
import inspect as inspect
import os
import warnings
from collections.abc import Iterator as Iterator

from django.apps import apps
from django.core.checks import CheckMessage, Error, Warning, register
from django.db import connection

import quickscale_modules_orgs._checks_structure as _checks_structure
import quickscale_modules_orgs._personal_data as _personal_data
import quickscale_modules_orgs._tenancy_references as _tenancy_references
from quickscale_modules_orgs._tenancy_schema import (
    models_awaiting_schema as _models_awaiting_schema,
)

from quickscale_modules_orgs.removal import (
    ORGANIZATION_MODEL_LABEL as ORGANIZATION_MODEL_LABEL,
    REMOVAL_BOUNDARY_IMPLEMENTATIONS_ATTRIBUTE as REMOVAL_BOUNDARY_IMPLEMENTATIONS_ATTRIBUTE,
    ExternalProviderField as ExternalProviderField,
    OrganizationRemovalObligation as OrganizationRemovalObligation,
    RemovalAction as RemovalAction,
    RemovalBoundary,
    coordinator_discharge_actions as coordinator_discharge_actions,
    external_provider_obligation_mismatches,
    organization_removal_obligations,
    removal_boundary_implementations,
)
from quickscale_modules_orgs.tenancy import (
    _is_implicit_m2m_through,
    check_tenant_model_isolation,
    get_tenant_m2m_through_models,
    get_tenant_models,
    get_unclassified_concrete_models,
    has_organization_id_field as has_organization_id_field,
)


# Module-guard declaration of the sanctioned privileged DB commands.
# Keep it aligned with the independent fail-closed declarations in the production
# settings validator, CLI producer, and generated start.sh launcher; none is a SSOT.
_PRIVILEGED_COMMANDS: frozenset[str] = frozenset({"migrate", "createcachetable"})


def _is_privileged_command() -> bool:
    """Return ``True`` when ``QS_PRIVILEGED_COMMAND`` is set to a
    sanctioned privileged DB command.

    Sanctioned values (``migrate`` and ``createcachetable``) are exempt from
    the BYPASSRLS/SUPERUSER boot guard because the generated ``start.sh``
    sets this env var alongside ``QS_RUNTIME_DB_URL=""`` so that
    database DDL/DML runs under the superuser ``DATABASE_URL`` with
    ``BYPASSRLS`` (and thus also ``SUPERUSER``).  All other management
    commands and non-manage.py startup (gunicorn, WSGI) must still fail
    closed — running with BYPASSRLS or SUPERUSER on a runtime server is
    catastrophic for RLS enforcement.

    ``_PRIVILEGED_COMMANDS`` is the module guard's declaration, one of four
    independent fail-closed declarations in this contract.  The other three
    are the generated production-settings validator, the CLI producer, and
    the generated ``start.sh`` launcher.  If the env var is set to an
    unrecognised value the guard still fails closed (return ``False``) — it
    is not a catch-all escape hatch.

    replaces the old ``sys.argv`` inspection with the
    explicit env-var contract set by the generated ``start.sh`` and
    ``Dockerfile`` launchers.

    widened from a ``== "migrate"`` check to a
    membership test against ``_PRIVILEGED_COMMANDS`` so that
    ``createcachetable`` (and future sanctioned values) also skip the
    boot guard without requiring the ``QS_ALLOW_BYPASSRLS=1``
    escape hatch.

    For the separate ``QS_ALLOW_BYPASSRLS=1`` escape
    hatch see ``check_rls_role``.
    """
    return os.environ.get("QS_PRIVILEGED_COMMAND") in _PRIVILEGED_COMMANDS


def check_rls_role(
    _app_configs: object = None,
    **kwargs: object,
) -> list[CheckMessage]:
    """Verify the connected PostgreSQL role does not have BYPASSRLS or SUPERUSER.

    The guard is always active (regardless of ``QS_ORGS_MODE``
    or ``DEBUG``) with two narrow exemptions:

    1. ``QS_PRIVILEGED_COMMAND`` set to a sanctioned value
       (``migrate`` or ``createcachetable``) — see
       :func:`_is_privileged_command`.
    2. ``QS_ALLOW_BYPASSRLS=1`` env-var escape hatch — for
       intentional single-tenant/development use, never runtime serving.

    This module guard declares its sanctioned command set in
    ``_PRIVILEGED_COMMANDS`` and checks it via ``_is_privileged_command()``;
    the production-settings validator, CLI producer, and generated launcher
    carry independent fail-closed declarations of the same contract.

    The ``pg_roles`` read necessarily runs from ``ready()``: the guard must
    stop a gunicorn or other WSGI process that never executes Django's system
    checks, and no later hook is guaranteed before it serves.  Django's generic
    ``RuntimeWarning`` about database access during app initialization is
    therefore expected and actionable for nobody, so it is suppressed around
    this one query; the check itself stays eager.

    No-op on SQLite (non-PostgreSQL).
    """
    # ---- Escape hatch --------------------------------------------------
    # Explicit non-serving opt-in for single-tenant/development environments.
    if os.environ.get("QS_ALLOW_BYPASSRLS") == "1":
        return []

    # ---- Privileged command exemption ----------------------------------
    if _is_privileged_command():
        return []

    if connection.vendor != "postgresql":
        return []

    with warnings.catch_warnings():
        # Failure to boot under a privileged role is the failure this check
        # exists to prevent, so the eager read stays; Django's generic warning
        # about any eager read has no operator action here.
        warnings.filterwarnings(
            "ignore",
            message="Accessing the database during app initialization.*",
            category=RuntimeWarning,
        )
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT rolbypassrls, rolsuper FROM pg_roles "
                "WHERE rolname = current_user"
            )
            row = cursor.fetchone()
        if row is not None and (row[0] or row[1]):
            return [
                Error(
                    "The connected PostgreSQL role has BYPASSRLS and/or SUPERUSER privilege. "
                    "PostgreSQL Row-Level Security policies are silently "
                    "disabled for roles with BYPASSRLS or SUPERUSER. "
                    "Use a restricted role created with NOSUPERUSER and NOBYPASSRLS "
                    "as documented in the operations guide.",
                    id="quickscale_orgs.E004",
                )
            ]
    return []


@register("quickscale_orgs")
def check_tenant_isolation(_app_configs: object = None, **kwargs: object) -> list:
    """Discover tenant models and warn if any lack isolation.

    This is a startup system check that runs in all environments.  It
    reports ``WARNING`` level messages, which are visible in ``manage.py
    check`` output and Django startup logs but do not block startup.  W004 is
    skipped for a model whose table or app migrations are not applied yet,
    because ``migrate`` runs system checks before it installs them; W003 is
    metadata-only and still reports.

    Returns:
        A list of ``CheckMessage`` instances.
    """
    messages: list = []

    try:
        models = get_tenant_models()
    except Exception as exc:
        messages.append(
            Warning(
                f"Failed to discover tenant models: {exc}",
                hint="Ensure Django apps are fully loaded before this check runs.",
                id="quickscale_orgs.W001",
            )
        )
        return messages

    if not models:
        messages.append(
            Warning(
                "No tenant models discovered by marker detection. "
                "If tenant isolation is expected, ensure at least one "
                "model inherits TenantModel.",
                hint="See quickscale_modules_orgs.tenancy.get_tenant_models()",
                id="quickscale_orgs.W002",
            )
        )
        return messages

    awaiting_schema: frozenset[str] | None = None
    for model in models:
        result = check_tenant_model_isolation(model)
        if not result["has_organization_id"]:
            messages.append(
                Warning(
                    f"Tenant model {result['app_label']}.{result['model_name']} "
                    f"is missing an 'organization_id' field.",
                    hint=(
                        "Inherit TenantModel, directly or through a module's "
                        "abstract base, so the model carries the tenant contract."
                    ),
                    id="quickscale_orgs.W003",
                )
            )
        if result["has_force_rls"] is False:
            if awaiting_schema is None:
                awaiting_schema = _models_awaiting_schema(models)
            model_label = f"{result['app_label']}.{str(result['model_name']).lower()}"
            if model_label in awaiting_schema:
                continue
            messages.append(
                Warning(
                    f"Tenant model {result['app_label']}.{result['model_name']} "
                    f"(table {result['db_table']}) does not match the "
                    "FORCE RLS policy contract.",
                    hint=(
                        "Remove any extra or misnamed policies, then run the "
                        "module's enable_rls migration or restore the canonical "
                        "pair with "
                        "quickscale_modules_orgs.tenancy.apply_force_rls()."
                    ),
                    id="quickscale_orgs.W004",
                )
            )

    return messages


# ---------------------------------------------------------------------------
# Default-deny classification system check
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Tenant-to-tenant ManyToMany through-table check
# ---------------------------------------------------------------------------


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
    except Exception as exc:
        return [
            Warning(
                f"Failed to derive tenant-to-tenant ManyToMany through tables: {exc}",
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


# ---------------------------------------------------------------------------
# Personal-data declaration coverage check
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Tenant-reference equality check
# ---------------------------------------------------------------------------


@register("quickscale_orgs")
def check_tenant_reference_equality(
    _app_configs: object = None, **kwargs: object
) -> list:
    """Warn on tenant-to-tenant foreign keys without equality enforcement.

    Walks the marker-derived tenant models, derives every foreign key that
    points at another tenant model, and reports each reference that neither
    carries a composite ``(fk, organization_id)`` constraint to the parent's
    ``(target column, organization_id)`` pair in PostgreSQL nor is covered by
    a reasoned ``tenant_reference_exemptions`` entry on the child model.
    Reports an unreadable exemption declaration and an exemption that names no
    tenant-to-tenant foreign key as well.

    The reference set is derived from model metadata at check time, so a
    project-owned foreign key is covered without editing vendored module
    source, and a new reference cannot escape the check by being left off a
    hand-maintained list.  References whose child or parent model awaits its
    schema are skipped, because the catalog cannot judge a migration that has
    not been applied yet; a migrated reference without the constraint still
    warns.

    Returns:
        A list of ``Warning`` instances, one per uncovered reference.
    """
    try:
        tenant_models = get_tenant_models()
        awaiting_schema = _models_awaiting_schema(tenant_models)
        gaps = _tenancy_references.tenant_reference_equality_gaps(
            tenant_models,
            pending_labels=awaiting_schema,
        )
    except Exception as exc:
        return [
            Warning(
                f"Failed to read the tenant-reference equality state: {exc}",
                hint="Ensure Django apps are fully loaded before this check runs.",
                id="quickscale_orgs.W007",
            )
        ]

    hint = (
        "Give every foreign key between tenant models a composite "
        "(fk_column, organization_id) constraint to the parent's "
        "(target column, organization_id) pair — add one in the child's "
        "migration with quickscale_modules_orgs.tenancy."
        "add_parent_unique_constraint() and add_composite_child_fk() — or "
        "record a reasoned 'tenant_reference_exemptions' entry on the child "
        "model."
    )
    return [Warning(gap, hint=hint, id="quickscale_orgs.W007") for gap in gaps]


# ---------------------------------------------------------------------------
# Stray tenant-manager check
# ---------------------------------------------------------------------------
# This check is run eagerly from ``ready()`` through the shared
# ``register_module_checks`` helper (Module Conventions rule 10), so every
# process refuses to start — including a WSGI server, which never runs Django
# system checks. The helper registers it as a system check too.


def check_tenant_manager_inheritance(
    _app_configs: object = None, **kwargs: object
) -> list:
    """Error when a model carries a ``TenantManager`` without ``TenantModel``.

    Inheritance is the only tenant marker: runtime classification and
    FORCE-RLS refresh answer by inheritance alone, so the manager-only form
    would leave a model half-enrolled. A stray manager therefore fails
    startup in every process instead of being ignored.

    Returns:
        A list of ``Error`` instances, one per model with a stray manager.
    """
    from quickscale_modules_orgs.managers import TenantManager
    from quickscale_modules_orgs.models import TenantModel

    messages: list = []
    for model in apps.get_models():
        if model._meta.abstract or model._meta.proxy:
            continue
        try:
            inherits_tenant_model = issubclass(model, TenantModel)
        except TypeError:
            inherits_tenant_model = False
        if inherits_tenant_model:
            continue
        if any(isinstance(manager, TenantManager) for manager in model._meta.managers):
            messages.append(
                Error(
                    f"Model {model._meta.app_label}.{model.__name__} declares a "
                    "TenantManager but does not inherit TenantModel.",
                    hint=(
                        "Inherit TenantModel directly or through a module's "
                        "abstract base (for example AbstractListing or "
                        "BaseSocialItem); the tenant contract lives on the base."
                    ),
                    id="quickscale_orgs.E003",
                )
            )
    return messages


# ---------------------------------------------------------------------------
# Provider-ID removal-conformance system check
# ---------------------------------------------------------------------------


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
        mismatches = external_provider_obligation_mismatches(tenant_models)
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


# ---------------------------------------------------------------------------
# Removal-obligation discharge system check
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Durable purge replay-pending check
# ---------------------------------------------------------------------------


def _format_organization_ids(organization_ids: tuple[object, ...]) -> str:
    """Return a bounded comma-separated organization list for a check message."""
    shown = ", ".join(str(item) for item in organization_ids[:10])
    remaining = len(organization_ids) - 10
    if remaining <= 0:
        return shown
    return f"{shown} and {remaining} more"


@register("quickscale_orgs")
def check_purge_history_reconciled(
    _app_configs: object = None, **kwargs: object
) -> list:
    """Error while a restore's purge re-application is pending or a purged org is live.

    A database restore records a durable replay-pending marker in the preserved
    purge-history table before ``pg_restore`` (a restore-level row under the nil
    organization UUID, plus a flag on every known purge row) and clears it only
    after every recorded purge is re-applied.  A process death, a failed
    forward migration or a failed source re-read leaves the marker set, and the
    restored database may serve an organization whose purge it predates.  The
    second condition catches the same state when no marker exists: a live
    organization and a completed purge-history row for it must never coexist.

    The check stays registered through ``@register`` rather than the eager
    runner because it reads live database state, the table or its new column
    may not exist before this app's migrations, and the restore and
    reconciliation commands that clear the marker must run while the check is
    red.  It still fails ``manage.py check`` and the ``migrate`` command the
    generated pre-deploy bootstrap runs, at ERROR level.

    Returns:
        A list of ``Error`` instances while a replay is pending or a purged
        organization is live, and ``Warning`` instances when the state cannot
        be inspected.
    """
    from quickscale_modules_orgs._purge_history import (
        REPLAY_PENDING_ORGANIZATION_ID,
    )
    from quickscale_modules_orgs.models import (
        Organization,
        OrganizationPurgeHistory,
    )

    table_name = OrganizationPurgeHistory._meta.db_table
    try:
        present_tables = connection.introspection.table_names()
    except Exception as exc:
        return [
            Warning(
                f"Failed to inspect {table_name} for a pending purge replay: {exc}",
                hint="Ensure the database is reachable before this check runs.",
                id="quickscale_orgs.W009",
            )
        ]
    if table_name not in present_tables:
        return []

    try:
        with connection.cursor() as cursor:
            columns = {
                column.name
                for column in connection.introspection.get_table_description(
                    cursor,
                    table_name,
                )
            }
    except Exception as exc:
        return [
            Warning(
                f"Failed to inspect {table_name}'s columns: {exc}",
                hint="Ensure the database is reachable before this check runs.",
                id="quickscale_orgs.W009",
            )
        ]

    messages: list = []
    replay_marker_pending = False
    if "replay_pending" in columns:
        try:
            pending = tuple(
                OrganizationPurgeHistory.objects.filter(replay_pending=True)
                .order_by("organization_id")
                .values_list("organization_id", flat=True)
            )
        except Exception as exc:
            return [
                Warning(
                    f"Failed to read {table_name}'s replay-pending marker: {exc}",
                    hint="Ensure the database is reachable before this check runs.",
                    id="quickscale_orgs.W009",
                )
            ]
        if pending:
            replay_marker_pending = True
            message = (
                "A database restore left its recorded purge re-application pending"
            )
            pending_organizations = tuple(
                organization_id
                for organization_id in pending
                if organization_id != REPLAY_PENDING_ORGANIZATION_ID
            )
            if pending_organizations:
                message += " for organization(s): " + _format_organization_ids(
                    pending_organizations
                )
            message += (
                ". The restored database may serve a purged organization. "
                "Run quickscale_orgs_reconcile_restore to inspect the attempt. "
                "Retry the restore only when its report names the retry as the next "
                "step: a fully successful retry supersedes earlier attempts that "
                "finished as `committed` or `unknown` and started before it, while "
                "an unfinished attempt, a late-skewed attempt, a lost lease or a "
                "competing restore keeps the evidence and the marker. Otherwise let "
                "the command clear a proved rollback, or keep the deploy blocked and "
                "escalate. Do not delete the marker by hand."
            )
            messages.append(
                Error(
                    message,
                    hint=(
                        "Run quickscale_orgs_reconcile_restore for the attempt "
                        "evidence and its blockers. A fully successful retry against "
                        "the same target supersedes earlier attempts that started "
                        "before it; the command clears only when the latest attempt "
                        "is a proved rollback and every earlier attempt is resolved. "
                        "Otherwise keep the deploy blocked and escalate. Do not "
                        "delete the marker by hand."
                    ),
                    id="quickscale_orgs.E005",
                )
            )

    try:
        live = tuple(
            Organization.objects.filter(
                pk__in=OrganizationPurgeHistory.objects.exclude(
                    organization_id=REPLAY_PENDING_ORGANIZATION_ID
                ).values("organization_id")
            )
            .order_by("pk")
            .values_list("pk", flat=True)
        )
    except Exception as exc:
        messages.append(
            Warning(
                f"Failed to compare the purge history with live organizations: {exc}",
                hint="Ensure the database is reachable before this check runs.",
                id="quickscale_orgs.W009",
            )
        )
        return messages
    if live:
        if replay_marker_pending:
            next_step = (
                "run quickscale_orgs_reconcile_restore and follow its next-step guidance "
                "before deploying or serving"
            )
            hint = (
                "Run quickscale_orgs_reconcile_restore for the attempt evidence "
                "and its next step. Do not delete the history row by hand."
            )
        else:
            next_step = (
                "keep the deploy blocked and escalate the purge-history "
                "inconsistency; there is no replay marker to reconcile"
            )
            hint = (
                "Keep the deploy blocked and escalate the purge-history "
                "inconsistency. Do not delete the history row by hand."
            )
        messages.append(
            Error(
                "Organization(s) "
                + _format_organization_ids(live)
                + " are live while a completed purge-history row records their "
                "purge. A restore or an interrupted purge left a purged "
                f"organization live; {next_step}.",
                hint=hint,
                id="quickscale_orgs.E006",
            )
        )
    return messages


# ---------------------------------------------------------------------------
# SaaS owner-only staff check
# ---------------------------------------------------------------------------


@register("quickscale_orgs")
def check_saas_staff_implies_superuser(
    _app_configs: object = None, **kwargs: object
) -> list:
    """Error when a non-superuser account carries ``is_staff`` in SaaS mode.

    Django admin is the platform-owner surface.  In SaaS mode only an
    authenticated superuser may use it, so every staff account must also be a
    superuser; a tenant or delegated account with ``is_staff`` contradicts the
    owner-only policy and could otherwise reach the tenant-admin surface.

    The check stays registered through ``@register`` rather than the eager
    runner because it reads the auth user table, which may not exist before
    migrations.  It still fails ``manage.py check`` and the pre-deploy
    ``migrate`` at ERROR level.  A database that cannot be inspected emits
    W010 rather than blocking startup.  It reads the default database, which
    is the shipped single-database contract; a project that routes the auth
    user model to another database alias must extend the check.

    Returns:
        A list of ``Error`` instances, one naming every non-superuser staff
        account, and a ``Warning`` when the state cannot be inspected.
    """
    from django.conf import settings
    from django.contrib.auth import get_user_model
    from django.core.exceptions import ImproperlyConfigured

    if settings.QS_ORGS_MODE != "saas":
        return []

    try:
        user_model = get_user_model()
    except ImproperlyConfigured, LookupError:
        return []

    field_names = {field.name for field in user_model._meta.fields}
    if "is_staff" not in field_names or "is_superuser" not in field_names:
        return []

    table_name = user_model._meta.db_table
    try:
        present_tables = connection.introspection.table_names()
    except Exception as exc:
        return [
            Warning(
                f"Failed to inspect the auth user table for non-superuser staff: {exc}",
                hint="Ensure the database is reachable before this check runs.",
                id="quickscale_orgs.W010",
            )
        ]
    if table_name not in present_tables:
        return []

    staff = user_model.objects.filter(is_staff=True, is_superuser=False)
    try:
        staff_count = staff.count()
        staff_ids = tuple(staff.order_by("pk").values_list("pk", flat=True)[:10])
    except Exception as exc:
        return [
            Warning(
                f"Failed to read {table_name} for non-superuser staff accounts: {exc}",
                hint="Ensure the auth user table is migrated and reachable.",
                id="quickscale_orgs.W010",
            )
        ]
    if not staff_count:
        return []

    shown = ", ".join(str(pk) for pk in staff_ids)
    remaining = staff_count - len(staff_ids)
    if remaining > 0:
        shown += f" and {remaining} more"
    return [
        Error(
            f"SaaS mode has {staff_count} non-superuser staff account(s) "
            f"(pk: {shown}). Only the platform owner (an authenticated "
            "superuser) may use Django admin in SaaS mode.",
            hint=(
                "Grant is_superuser to the platform owner account, or clear "
                "is_staff from every account that is not the platform owner. "
                "Organization-scoped administration uses /orgs/<slug>/settings/, "
                "not Django admin."
            ),
            id="quickscale_orgs.E007",
        )
    ]
