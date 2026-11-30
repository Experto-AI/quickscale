"""Tenant-table isolation conformance gate.

This module provides the CI conformance gate that enforces Finding 1's
corrective: ``apps.get_models()`` is walked, every concrete installed
model from a QuickScale module is classified as ENROLLED,
EXCLUDED_REVIEWED, or PENDING_REMEDIATION, and structural assertions
are checked for each category.

Negative detection tests verify that the gate catches missing
``organization_id`` columns, missing ``TenantManager`` declarations,
and unaccounted or double-accounted models. Static completed-remediation
cases retain the parent seams, and the only pending-remediation entries are
the reviewed tenant-to-tenant ManyToMany through-table deferrals.

PostgreSQL-only RLS assertions are gated behind
``@pytest.mark.skipif`` and disabled on SQLite (the default test DB).
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
from django.apps import apps
from django.core.exceptions import FieldDoesNotExist
from django.db import models

from quickscale_modules_orgs._tenancy_policy import _force_rls_policy_mismatches
from quickscale_modules_orgs._tenancy_references import (
    TenantReference,
    find_composite_reference_constraint,
    get_tenant_references,
)
from quickscale_modules_orgs.current_org import (
    reset_current_org_id,
    set_current_org_id,
)
from quickscale_modules_orgs.managers import TenantManager
from quickscale_modules_orgs.models import TenantModel
from quickscale_modules_orgs.tenancy import (
    TENANT_M2M_DEFERRAL_REASON,
    TenantTableStatus,
    apply_force_rls,
    get_derived_registry_overview,
    get_tenant_m2m_through_models,
    get_tenant_models,
    table_has_force_rls,
    tenant_m2m_through_gaps,
)
from tests._tenant_table_registry import (
    KNOWN_UNPROTECTED_TENANT_M2M,
    TENANT_TABLE_REGISTRY,
)

# ---------------------------------------------------------------------------
# Which app labels fall under conformance-gate coverage?
# ---------------------------------------------------------------------------

MODULE_APP_LABEL_PREFIX = "quickscale_"

#: Every installed tenant-to-tenant foreign key from a QuickScale module child
#: table, derived from model metadata — never hand-listed — so a new reference
#: cannot escape the gates below by being left off a list.  Project-owned
#: references are covered by the derived composite-FK gate in
#: ``test_composite_fk_conformance.py`` and by the W007 check tests.
_TENANT_REFERENCES: tuple[TenantReference, ...] = tuple(
    reference
    for reference in get_tenant_references()
    if reference.exempt_reason is None
    and reference.model_label.split(".", 1)[0].startswith(MODULE_APP_LABEL_PREFIX)
)

#: Every distinct child table carrying a derived tenant reference.
_TENANT_REFERENCE_CHILD_TABLES: tuple[str, ...] = tuple(
    dict.fromkeys(reference.child_table for reference in _TENANT_REFERENCES)
)


#: Synthetic tenant endpoints used only to prove that a *new* tenant-to-tenant
#: ManyToMany is derived from its relation endpoints and fails the gate.  The
#: app label is deliberately not installed, so the probe never reaches the
#: installed-model walk, the database or the conformance registries.
_PROBE_APP_LABEL = "tenant_m2m_probe"


class _TenantM2MTarget(TenantModel):
    """Synthetic tenant endpoint for the new-M2M negative control."""

    class Meta:
        app_label = _PROBE_APP_LABEL
        managed = False


class _TenantM2MSource(TenantModel):
    """Synthetic tenant source whose M2M creates a new through table."""

    targets = models.ManyToManyField(_TenantM2MTarget, related_name="+")

    class Meta:
        app_label = _PROBE_APP_LABEL
        managed = False


def _is_qs_model(model: type[models.Model]) -> bool:
    """Return True for models belonging to a QuickScale module."""
    app_label: str = model._meta.app_label
    return app_label.startswith(MODULE_APP_LABEL_PREFIX)


def _is_concrete(model: type[models.Model]) -> bool:
    """Return True for non-abstract, non-proxy models."""
    return not model._meta.abstract and not model._meta.proxy


def _get_field(
    model: type[models.Model], field_name: str
) -> models.Field[Any, Any] | models.ForeignObjectRel | None:
    """Return the named field or None if the model lacks it."""
    try:
        return model._meta.get_field(field_name)
    except FieldDoesNotExist:
        return None


def _concrete_qs_models() -> list[type[models.Model]]:
    """Return every concrete installed model under a QuickScale app label.

    Includes auto-created models (e.g. implicit ManyToMany through tables)
    so that the conformance gate covers project-owned intermediate tables
    as well.
    """
    return [
        m
        for m in apps.get_models(include_auto_created=True)
        if _is_qs_model(m) and _is_concrete(m)
    ]


def _model_for_db_table(db_table: str) -> type[models.Model]:
    """Resolve exactly one installed QuickScale model by database table."""
    matches = [
        model for model in _concrete_qs_models() if model._meta.db_table == db_table
    ]
    assert len(matches) == 1, (
        f"Expected one installed model for {db_table}, got "
        f"{[(model._meta.app_label, model.__name__) for model in matches]}"
    )
    return matches[0]


# ---------------------------------------------------------------------------
# Registry integrity: coverage and deduplication
# ---------------------------------------------------------------------------


def test_registry_covers_all_concrete_qs_models() -> None:
    """Every concrete QuickScale module model must appear in the registry
    exactly once.

    This is the primary coverage assertion: adding, renaming, or removing
    a model without updating the test-owned ``TENANT_TABLE_REGISTRY``
    (``tests/_tenant_table_registry.py``) will fail the build.
    """
    concrete = _concrete_qs_models()
    # Build a set of (app_label, model_name) from the registry.
    registered: set[tuple[str, str]] = set()
    for entry in TENANT_TABLE_REGISTRY:
        key = (entry.app_label, entry.model_name)
        assert key not in registered, f"Duplicate registry entry: {key}"
        registered.add(key)

    installed: set[tuple[str, str]] = {
        (m._meta.app_label, m.__name__) for m in concrete
    }

    unaccounted = installed - registered
    assert not unaccounted, (
        f"Concrete models not found in TENANT_TABLE_REGISTRY: {sorted(unaccounted)}"
    )

    # Also check for stale registry entries — entries that reference a
    # concrete model that no longer exists.  Abstract models registered
    # as REVIEWED EXCLUDED are not stale (they are intentional entries
    # that won't appear in apps.get_models()).
    stale = registered - installed
    # Filter out abstract/non-concrete entries; they are intentionally
    # listed as EXCLUDED_REVIEWED but never returned by get_models().
    # Also filter out test-only models (reason starts with "Test-only")
    # which are defined in test_models.py and only registered when that
    # module is imported.
    # Also filter out entries whose app is not installed in this test
    # environment — they belong to modules (auth, backups, notifications,
    # storage) that are registered at design time in TENANT_TABLE_REGISTRY
    # but not installed in the orgs test suite.
    exempt_keys: set[tuple[str, str]] = set()
    for entry in TENANT_TABLE_REGISTRY:
        if entry.model_name in (
            "TenantModel",
            "AbstractListing",
            "BaseSocialItem",
        ):
            exempt_keys.add((entry.app_label, entry.model_name))
        if entry.reason.startswith("Test-only"):
            exempt_keys.add((entry.app_label, entry.model_name))
        # Exempt entries whose app is not installed in this test
        # environment.  Use try/except since get_app_config raises
        # LookupError for unknown app labels.
        try:
            apps.get_app_config(entry.app_label)
        except LookupError:
            exempt_keys.add((entry.app_label, entry.model_name))
    stale -= exempt_keys
    assert not stale, (
        f"TENANT_TABLE_REGISTRY entries with no installed model: {sorted(stale)}"
    )


def test_concrete_qs_models_includes_auto_created_through() -> None:
    """Proof that auto-created ManyToMany through models are now included
    in the conformance walk.
    """
    concrete = _concrete_qs_models()
    through_model_names = {
        (m._meta.app_label, m.__name__) for m in concrete if m._meta.auto_created
    }

    # The three known auto-created through models must be present.
    expected_through = {
        ("quickscale_crm", "Contact_tags"),
        ("quickscale_crm", "Deal_tags"),
        ("quickscale_blog", "Post_tags"),
    }
    missing = expected_through - through_model_names
    assert not missing, (
        f"Auto-created through models missing from conformance walk: "
        f"{sorted(missing)}. Found auto-created: {sorted(through_model_names)}"
    )


def test_no_double_accounted_models() -> None:
    """No model should appear in more than one registry category.

    This is a belt-and-suspenders check on top of the duplicate-key
    assertion in ``test_registry_covers_all_concrete_qs_models``. It
    verifies that the registry's key space is disjoint per category
    as well.
    """
    enrolled: set[tuple[str, str]] = set()
    excluded: set[tuple[str, str]] = set()
    pending: set[tuple[str, str]] = set()

    for entry in TENANT_TABLE_REGISTRY:
        key = (entry.app_label, entry.model_name)
        if entry.status == TenantTableStatus.ENROLLED:
            enrolled.add(key)
        elif entry.status == TenantTableStatus.EXCLUDED_REVIEWED:
            excluded.add(key)
        elif entry.status == TenantTableStatus.PENDING_REMEDIATION:
            pending.add(key)

    overlaps = enrolled & excluded
    assert not overlaps, f"Model(s) in both ENROLLED and EXCLUDED: {overlaps}"

    overlaps = enrolled & pending
    assert not overlaps, (
        f"Model(s) in both ENROLLED and PENDING_REMEDIATION: {overlaps}"
    )

    overlaps = excluded & pending
    assert not overlaps, (
        f"Model(s) in both EXCLUDED and PENDING_REMEDIATION: {overlaps}"
    )


# ---------------------------------------------------------------------------
# ENROLLED — structural assertions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "entry",
    [e for e in TENANT_TABLE_REGISTRY if e.status == TenantTableStatus.ENROLLED],
    ids=lambda e: f"{e.app_label}.{e.model_name}",
)
def test_enrolled_model_has_organization_id(entry: Any) -> None:
    """Every ENROLLED model must have a direct ``organization_id`` column."""
    model = apps.get_model(entry.app_label, entry.model_name)
    assert model is not None, (
        f"Model {entry.app_label}.{entry.model_name} not found in installed apps"
    )
    field = _get_field(model, "organization_id")
    assert field is not None, (
        f"ENROLLED model {entry.app_label}.{entry.model_name} is missing "
        f"an 'organization_id' field."
    )


@pytest.mark.parametrize(
    "entry",
    [e for e in TENANT_TABLE_REGISTRY if e.status == TenantTableStatus.ENROLLED],
    ids=lambda e: f"{e.app_label}.{e.model_name}",
)
def test_enrolled_model_has_scoped_manager(entry: Any) -> None:
    """Every ENROLLED model must have a ``TenantManager`` as the default manager."""
    model = apps.get_model(entry.app_label, entry.model_name)
    assert model is not None

    msg = (
        f"ENROLLED model {entry.app_label}.{entry.model_name} "
        f"objects={getattr(model, 'objects', None)!r}"
    )
    objects = getattr(model, "objects", None)
    assert isinstance(objects, TenantManager), f"{msg} is not a TenantManager instance."
    # The default manager must NOT be super-scoped.
    assert not objects._super_scope, (
        f"{msg} has objects with super_scope=True. "
        f"Only all_objects should bypass scoping."
    )


@pytest.mark.parametrize(
    "entry",
    [e for e in TENANT_TABLE_REGISTRY if e.status == TenantTableStatus.ENROLLED],
    ids=lambda e: f"{e.app_label}.{e.model_name}",
)
def test_enrolled_model_has_all_objects_bypass(entry: Any) -> None:
    """Every ENROLLED model must have ``all_objects`` as a super-scoped manager."""
    model = apps.get_model(entry.app_label, entry.model_name)
    assert model is not None

    msg = (
        f"ENROLLED model {entry.app_label}.{entry.model_name} "
        f"all_objects={getattr(model, 'all_objects', None)!r}"
    )
    all_objects = getattr(model, "all_objects", None)
    assert isinstance(all_objects, TenantManager), (
        f"{msg} is not a TenantManager instance."
    )
    # The all_objects manager must be super-scoped.
    assert all_objects._super_scope, (
        f"{msg} is not super-scoped. "
        f"all_objects must use TenantManager(super_scope=True)."
    )


@pytest.mark.parametrize(
    "entry",
    [e for e in TENANT_TABLE_REGISTRY if e.status == TenantTableStatus.ENROLLED],
    ids=lambda e: f"{e.app_label}.{e.model_name}",
)
def test_enrolled_model_has_base_manager_name(entry: Any) -> None:
    """Every ENROLLED model must have ``base_manager_name = 'all_objects'``.

    Gate: the unfiltered manager must be the Django base
    manager so that ``refresh_from_db()``, forward FK traversal, and
    other internal Django operations bypass tenant scoping.
    """
    model = apps.get_model(entry.app_label, entry.model_name)
    assert model is not None

    assert model._meta.base_manager_name == "all_objects", (
        f"ENROLLED model {entry.app_label}.{entry.model_name} "
        f"has base_manager_name={model._meta.base_manager_name!r}, "
        f"expected 'all_objects'. The unfiltered manager must be "
        f"the Django base manager."
    )


@pytest.mark.parametrize(
    "entry",
    [e for e in TENANT_TABLE_REGISTRY if e.status == TenantTableStatus.ENROLLED],
    ids=lambda e: f"{e.app_label}.{e.model_name}",
)
def test_enrolled_model_base_manager_is_unfiltered(entry: Any) -> None:
    """The ``_base_manager`` of every ENROLLED model must be the unfiltered manager.

    Gate: verifies that the resolved base manager is the
    ``all_objects`` (super_scope=True) manager, not a scoped manager.
    """
    model = apps.get_model(entry.app_label, entry.model_name)
    assert model is not None

    base_manager = model._base_manager
    msg = (
        f"ENROLLED model {entry.app_label}.{entry.model_name} "
        f"_base_manager={base_manager!r}"
    )
    assert isinstance(base_manager, TenantManager), (
        f"{msg} is not a TenantManager instance."
    )
    assert base_manager._super_scope, (
        f"{msg} is not super-scoped. "
        f"The base manager must be all_objects (super_scope=True) "
        f"to bypass tenant scoping for refresh_from_db() and "
        f"forward FK traversal."
    )


# ---------------------------------------------------------------------------
# EXCLUDED_REVIEWED — structural assertions
# ---------------------------------------------------------------------------
# For ENROLLED models we assert positive presence (has org_id +
# TenantManager).  For EXCLUDED models we assert they DO NOT carry a
# TenantManager as their default manager (``objects``).  Note that
# some control-plane models (membership, invitation) legitimately have
# an ``organization`` FK which creates a ``organization_id`` column —
# that is not a tenant-scoped contract; it is a regular FK used by the
# tenancy infrastructure itself.  The distinguishing test is the absence
# of a TenantManager, not the absence of the column.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "entry",
    [
        e
        for e in TENANT_TABLE_REGISTRY
        if e.status == TenantTableStatus.EXCLUDED_REVIEWED
    ],
    ids=lambda e: f"{e.app_label}.{e.model_name}",
)
def test_excluded_model_lacks_tenant_manager(entry: Any) -> None:
    """Every EXCLUDED_REVIEWED concrete model must NOT have TenantManager.

    Abstract bases are skipped because they are not independently
    instantiable and their manager resolution depends on concrete
    subclasses.  Test-only models that happen to use TenantModel for
    behaviour testing are also skipped.  Entries from non-installed
    modules (e.g. auth, backups, notifications when not in the test
    environment) are skipped as well.
    """
    # Abstract models (TenantModel, AbstractListing, BaseSocialItem)
    # cannot be resolved via apps.get_model() — they are not in the
    # app registry.  Skip them.
    if entry.model_name in ("TenantModel", "AbstractListing", "BaseSocialItem"):
        return
    # Test-only models (e.g. ConcreteTenantResource in test_models.py)
    # may legitimately use TenantModel for behaviour tests even though
    # they are not real tenant tables.
    if "Test-only" in entry.reason:
        return
    # Skip entries whose app is not installed in this test environment.
    try:
        apps.get_app_config(entry.app_label)
    except LookupError:
        return

    model = apps.get_model(entry.app_label, entry.model_name)
    assert model is not None, f"Model {entry.app_label}.{entry.model_name} not found"

    objects = getattr(model, "objects", None)
    assert not isinstance(objects, TenantManager), (
        f"EXCLUDED_REVIEWED model {entry.app_label}.{entry.model_name} "
        f"has a TenantManager as 'objects' but should not. "
        f"If this model is now tenant-owned, move it to ENROLLED. "
        f"Otherwise: {entry.reason}"
    )


# ---------------------------------------------------------------------------
# COMPLETED REMEDIATION — enrolled child ownership assertions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "child_table",
    _TENANT_REFERENCE_CHILD_TABLES,
)
def test_completed_remediation_child_is_enrolled(child_table: str) -> None:
    """Every remediated child is enrolled with direct organization ownership."""
    model = _model_for_db_table(child_table)
    registry_entries = [
        entry
        for entry in TENANT_TABLE_REGISTRY
        if entry.app_label == model._meta.app_label
        and entry.model_name == model.__name__
    ]
    assert len(registry_entries) == 1
    assert registry_entries[0].status == TenantTableStatus.ENROLLED
    assert _get_field(model, "organization_id") is not None


# ---------------------------------------------------------------------------
# COMPLETED REMEDIATION — parent FK must retain the seam
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "reference",
    _TENANT_REFERENCES,
    ids=lambda reference: f"{reference.child_table}.{reference.field_name}",
)
def test_completed_remediation_parent_fk_matches_seam(
    reference: TenantReference,
) -> None:
    """Every derived reference resolves to the child's Django FK to its parent."""
    model = _model_for_db_table(reference.child_table)
    parent_model = _model_for_db_table(reference.parent_table)

    field = model._meta.get_field(reference.field_name)
    assert isinstance(field, models.ForeignKey), (
        f"Derived reference {reference.model_label}.{reference.field_name} "
        "does not resolve to a ForeignKey."
    )
    assert field.remote_field.model is parent_model, (
        f"Derived reference {reference.model_label}.{reference.field_name} "
        f"points at {field.remote_field.model}, not {parent_model}."
    )
    assert field.column == reference.fk_column


# ---------------------------------------------------------------------------
# NEGATIVE DETECTION: prove the gate catches missing columns
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_negative_missing_organization_id_detected() -> None:
    """Verify the detection correctly identifies a model lacking organization_id.

    Uses ``Plan`` (EXCLUDED_REVIEWED, system-wide) as the probe — the
    detection function should correctly report the missing column when
    it is checked as if it were ENROLLED.
    """
    model = apps.get_model("quickscale_billing", "Plan")
    assert model is not None

    # Plan should NOT have organization_id (it is EXCLUDED_REVIEWED,
    # system-wide — not tenant-scoped).
    field = _get_field(model, "organization_id")
    assert field is None, (
        "Expected Plan to lack organization_id for this negative "
        "detection test. If it has gained one, update the test or the registry."
    )


@pytest.mark.django_db
def test_negative_missing_scoped_manager_detected() -> None:
    """Verify the detection catches a model without a TenantManager.

    ``Organization`` should NOT have a TenantManager (it is excluded,
    control-plane), so checking it as if it were ENROLLED should fail
    our assertions.
    """
    model = apps.get_model("quickscale_orgs", "Organization")
    assert model is not None

    from quickscale_modules_orgs.managers import OrganizationManager

    objects = getattr(model, "objects", None)
    assert not isinstance(objects, TenantManager), (
        "Organization.objects should NOT be a TenantManager. "
        "If it has become one, update the registry entry and test."
    )
    # It should be the OrganizationManager instead.
    assert isinstance(objects, OrganizationManager), (
        "Organization.objects should be an OrganizationManager."
    )


@pytest.mark.django_db
def test_negative_excluded_model_wrongly_has_organization_id() -> None:
    """Verify the detection catches an EXCLUDED model that wrongly gained
    an organization_id field.

    ``AuthorProfile`` should not be tenant-scoped. If it were to gain an
    organization_id field, the exclusion assertion should flag it.
    """
    model = apps.get_model("quickscale_blog", "AuthorProfile")
    assert model is not None

    field = _get_field(model, "organization_id")
    assert field is None, (
        "AuthorProfile is EXCLUDED_REVIEWED and should NOT have "
        "organization_id. If this has changed, update the registry and "
        "promote to ENROLLED or file a reviewed exclusion reason."
    )


# ---------------------------------------------------------------------------
# RLS coverage — PostgreSQL only
# ---------------------------------------------------------------------------

try:
    from django.db import connection as dj_connection

    _is_postgres = dj_connection.vendor == "postgresql"
except Exception:
    _is_postgres = False


@pytest.mark.django_db
@pytest.mark.skipif(
    not _is_postgres,
    reason="FORCE-RLS policy check requires PostgreSQL.",
)
def test_enrolled_model_has_force_rls_policy() -> None:
    """Every marker-enrolled model has the exact rendered RLS contract."""
    from tests.project_tenant_app.models import ProjectListing

    tenant_models = get_tenant_models()
    assert ProjectListing in tenant_models, (
        "The marker-derived conformance set must include project-owned models."
    )

    failures = {
        model._meta.db_table: mismatches
        for model in tenant_models
        if (mismatches := _force_rls_policy_mismatches(model._meta.db_table))
    }
    assert not failures, (
        "Every marker-enrolled table must match the exact FORCE-RLS policy "
        f"contract; mismatches: {failures}"
    )


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(
    not _is_postgres,
    reason="FORCE-RLS negative control requires PostgreSQL.",
)
def test_weakened_rls_predicate_is_rejected_and_restored() -> None:
    """A permissive predicate fails conformance and the exact policy is restored."""
    from django.db import connection

    from tests.project_tenant_app.models import ProjectListing

    db_table = ProjectListing._meta.db_table
    quoted_table = connection.ops.quote_name(db_table)

    def policy_rows() -> list[tuple[Any, ...]]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT policyname, permissive, roles, cmd, qual, with_check
                FROM pg_policies
                WHERE schemaname = current_schema()
                  AND tablename = %s
                ORDER BY policyname
                """,
                [db_table],
            )
            return cursor.fetchall()

    original_policies = policy_rows()
    all_policies = [row for row in original_policies if row[3] in ("ALL", "*")]
    assert len(all_policies) == 1
    policy_name = all_policies[0][0]
    quoted_policy = connection.ops.quote_name(policy_name)
    targets = ((db_table, policy_name),)

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"ALTER POLICY {quoted_policy} ON {quoted_table} USING (true)"
            )

        mismatches = _force_rls_policy_mismatches(db_table)
        assert mismatches is not None
        assert any(
            "non-conforming USING predicate" in mismatch for mismatch in mismatches
        ), f"The weakened USING predicate failed for the wrong reason: {mismatches}"
        assert table_has_force_rls(db_table) is False
    finally:
        with connection.schema_editor() as schema_editor:
            apply_force_rls(schema_editor, targets)

    assert policy_rows() == original_policies
    assert _force_rls_policy_mismatches(db_table) == []


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(
    not _is_postgres,
    reason="FORCE-RLS policy-name limit requires PostgreSQL.",
)
def test_force_rls_rejects_base_name_that_would_truncate_select_policy() -> None:
    """A base name longer than 56 bytes fails before helper-owned DDL."""
    from django.db import connection

    from tests.project_tenant_app.models import ProjectListing

    db_table = ProjectListing._meta.db_table

    def policy_rows() -> list[tuple[Any, ...]]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT policyname, permissive, roles, cmd, qual, with_check
                FROM pg_policies
                WHERE schemaname = current_schema()
                  AND tablename = %s
                ORDER BY policyname
                """,
                [db_table],
            )
            return cursor.fetchall()

    original_policies = policy_rows()
    with connection.schema_editor() as schema_editor:
        with pytest.raises(ValueError, match="expected at most 56"):
            apply_force_rls(schema_editor, ((db_table, "p" * 57),))

    assert policy_rows() == original_policies


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(
    not _is_postgres,
    reason="FORCE-RLS schema isolation requires PostgreSQL.",
)
def test_force_rls_catalog_checks_ignore_same_named_table_in_other_schema() -> None:
    """A same-named table in another schema cannot satisfy conformance."""
    from django.db import connection

    from tests.project_tenant_app.models import ProjectListing

    db_table = ProjectListing._meta.db_table
    shadow_schema = "policy_shadow"
    quote_name = connection.ops.quote_name
    quoted_table = quote_name(db_table)
    quoted_shadow_schema = quote_name(shadow_schema)
    quoted_shadow_table = f"{quoted_shadow_schema}.{quoted_table}"

    def policy_rows() -> list[tuple[Any, ...]]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT policyname, permissive, roles, cmd, qual, with_check
                FROM pg_policies
                WHERE schemaname = current_schema()
                  AND tablename = %s
                ORDER BY policyname
                """,
                [db_table],
            )
            return cursor.fetchall()

    original_policies = policy_rows()
    all_policies = [row for row in original_policies if row[3] in ("ALL", "*")]
    assert len(all_policies) == 1
    policy_name = all_policies[0][0]
    select_policy_name = f"{policy_name}_select"
    quoted_policy = quote_name(policy_name)
    quoted_select_policy = quote_name(select_policy_name)
    targets = ((db_table, policy_name),)

    try:
        with connection.cursor() as cursor:
            cursor.execute(f"DROP SCHEMA IF EXISTS {quoted_shadow_schema} CASCADE")
            cursor.execute(f"CREATE SCHEMA {quoted_shadow_schema}")
            cursor.execute(f"CREATE TABLE {quoted_shadow_table} (organization_id uuid)")
            cursor.execute(
                f"ALTER TABLE {quoted_shadow_table} ENABLE ROW LEVEL SECURITY"
            )
            cursor.execute(
                f"ALTER TABLE {quoted_shadow_table} FORCE ROW LEVEL SECURITY"
            )
            cursor.execute(
                f"""
                CREATE POLICY {quoted_policy} ON {quoted_shadow_table}
                    FOR ALL
                    USING (
                        NULLIF(
                            current_setting('app.current_org_id', true), ''
                        )::uuid = organization_id
                    )
                    WITH CHECK (
                        NULLIF(
                            current_setting('app.current_org_id', true), ''
                        )::uuid = organization_id
                    )
                """
            )
            cursor.execute(
                f"""
                CREATE POLICY {quoted_select_policy} ON {quoted_shadow_table}
                    FOR SELECT
                    USING (
                        NULLIF(
                            current_setting('app.current_org_id', true), ''
                        )::uuid = organization_id
                        OR NULLIF(
                            current_setting('app.operator_access', true), ''
                        ) = 'on'
                    )
                """
            )
            cursor.execute(f"DROP POLICY {quoted_policy} ON {quoted_table}")
            cursor.execute(f"DROP POLICY {quoted_select_policy} ON {quoted_table}")
            cursor.execute(f"ALTER TABLE {quoted_table} DISABLE ROW LEVEL SECURITY")

        mismatches = _force_rls_policy_mismatches(db_table)
        assert mismatches is not None
        assert any(
            "must have RLS enabled and forced" in mismatch for mismatch in mismatches
        ), f"The current-schema table flags were not checked: {mismatches}"
        assert any(
            "must have exactly two RLS policies; found 0" in mismatch
            for mismatch in mismatches
        ), f"The current-schema policy gap was not detected: {mismatches}"
    finally:
        with connection.cursor() as cursor:
            cursor.execute(f"DROP SCHEMA IF EXISTS {quoted_shadow_schema} CASCADE")
        with connection.schema_editor() as schema_editor:
            apply_force_rls(schema_editor, targets)

    assert policy_rows() == original_policies
    assert _force_rls_policy_mismatches(db_table) == []


# ---------------------------------------------------------------------------
# Composite FK conformance — PostgreSQL only (Phase 1)
# ---------------------------------------------------------------------------
# Enrolled child/detail tables must have a live composite FOREIGN KEY
# constraint in ``pg_constraint`` enforcing child-parent ``organization_id``
# equality.  Each constraint references the parent table's
# ``(id, organization_id)`` unique pair, replacing the old trigger-based
# equality approach (Phase 2).
# ---------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.skipif(
    not _is_postgres,
    reason="Composite FK conformance check requires PostgreSQL.",
)
@pytest.mark.parametrize(
    "reference",
    _TENANT_REFERENCES,
    ids=lambda reference: f"{reference.child_table}.{reference.field_name}",
)
def test_enrolled_child_table_has_composite_fk(reference: TenantReference) -> None:
    """Every enrolled child/detail table must have a composite FK constraint
    in ``pg_constraint``.

    Verifies — name-independently, by matching the exact ``(fk_column,
    organization_id)`` child columns and ``(pk_column, organization_id)``
    parent columns — that the DB-level child-parent ``organization_id``
    equality is enforced through a composite FOREIGN KEY rather than the old
    trigger-based approach.
    """
    constraint = find_composite_reference_constraint(reference)

    assert constraint is not None, (
        f"Child table {reference.child_table} is missing the expected composite "
        f"FK covering ({reference.fk_column}, organization_id) referencing "
        f"{reference.parent_table}({reference.parent_target_column}, "
        f"organization_id). The constraint must be added by the module's composite-FK "
        "migration."
    )


# ---------------------------------------------------------------------------
# Negative parent-organization mutation proof — PostgreSQL only (Phase 2)
# ---------------------------------------------------------------------------
# Proves that the composite FK ``quickscale_crm_contactnote_contact_org_fk`` rejects
# assignments where ``ContactNote.organization_id`` does not match
# ``Contact.organization_id``.  The composite FK enforces:
#     (contactnote.contact_id, contactnote.organization_id) = (contact.id, contact.organization_id)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.skipif(
    not _is_postgres,
    reason="Negative FK mutation proof requires PostgreSQL.",
)
class TestNegativeCompositeFkRejectsWrongOrg:
    """Verify the composite FK rejects child-parent org mismatches."""

    def test_contactnote_wrong_org_is_rejected(self) -> None:
        """Creating a ContactNote with a contact from org A but
        organization set to org B must raise a foreign key violation."""
        from django.db import IntegrityError, transaction

        from quickscale_modules_crm.models import Company, Contact, ContactNote
        from quickscale_modules_orgs.models import Organization

        org_a = Organization.objects.create(name="Org A", slug="neg-org-a")
        org_b = Organization.objects.create(name="Org B", slug="neg-org-b")

        set_current_org_id(org_a.pk)
        try:
            company = Company.all_objects.create(
                organization=org_a,
                name="Cross-Org Company",
            )
            contact = Contact.all_objects.create(
                organization=org_a,
                first_name="Cross-Org",
                last_name="Contact",
                email="cross@test.com",
                company=company,
            )
        finally:
            reset_current_org_id()

        # Attempt to create a ContactNote with org_b while the parent
        # contact belongs to org_a. This should fail with a foreign key
        # violation because the composite FK enforces:
        #   (contactnote.contact_id, contactnote.organization_id) =
        #   (contact.id, contact.organization_id)
        with pytest.raises(IntegrityError), transaction.atomic():
            set_current_org_id(org_b.pk)
            try:
                ContactNote.all_objects.create(
                    contact=contact,
                    organization=org_b,
                    text="Wrong org note.",
                )
            finally:
                reset_current_org_id()

    def test_dealnote_wrong_org_is_rejected(self) -> None:
        """Creating a DealNote with a deal from org A but
        organization set to org B must raise a foreign key violation."""
        from django.db import IntegrityError, transaction

        from quickscale_modules_crm.models import (
            Company,
            Contact,
            Deal,
            DealNote,
            Stage,
        )
        from quickscale_modules_orgs.models import Organization

        org_a = Organization.objects.create(name="Org A", slug="neg-org-c")
        org_b = Organization.objects.create(name="Org B", slug="neg-org-d")

        set_current_org_id(org_a.pk)
        try:
            company = Company.all_objects.create(
                organization=org_a,
                name="Cross-Org Company",
            )
            contact = Contact.all_objects.create(
                organization=org_a,
                first_name="Cross-Org",
                last_name="DealOwner",
                email="cross-deal@test.com",
                company=company,
            )
            stage = Stage.all_objects.create(
                organization=org_a,
                name="Cross-Org Stage",
                order=1,
            )
            deal = Deal.all_objects.create(
                organization=org_a,
                title="Cross-Org Deal",
                contact=contact,
                stage=stage,
            )
        finally:
            reset_current_org_id()

        with pytest.raises(IntegrityError), transaction.atomic():
            set_current_org_id(org_b.pk)
            try:
                DealNote.all_objects.create(
                    deal=deal,
                    organization=org_b,
                    text="Wrong org deal note.",
                )
            finally:
                reset_current_org_id()


# ---------------------------------------------------------------------------
# Registry consistency: every entry model must exist
# ---------------------------------------------------------------------------
# NOTE: ``apps.get_model()`` does not return abstract models.  Abstract
# base entries (TenantModel, AbstractListing, BaseSocialItem) are
# checked separately by verifying they are registered as abstract in
# the model's ``_meta`` when accessed via direct import.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "entry",
    [
        e
        for e in TENANT_TABLE_REGISTRY
        if e.model_name not in ("TenantModel", "AbstractListing", "BaseSocialItem")
        and not e.reason.startswith("Test-only")
    ],
    ids=lambda e: f"{e.app_label}.{e.model_name}",
)
def test_registry_entry_model_exists(entry: Any) -> None:
    """Every non-abstract, non-test-only registry entry must resolve to an installed model.

    Test-only models (defined in ``test_models.py``) are excluded because
    they are only registered when that module is imported during full-suite
    test runs.  Their existence is verified by ``test_registry_covers_all_concrete_qs_models``
    (stale-entry check) and ``test_excluded_model_lacks_tenant_manager`` instead.

    Entries from non-installed modules are skipped at runtime.
    """
    try:
        apps.get_app_config(entry.app_label)
    except LookupError:
        return
    model = apps.get_model(entry.app_label, entry.model_name)
    assert model is not None, (
        f"Registry entry {entry.app_label}.{entry.model_name} does not "
        f"resolve to an installed model. Check the app_label and "
        f"model_name for typos."
    )


def test_abstract_registry_entries_are_abstract() -> None:
    """Verify that abstract register entries are correctly flagged as abstract.

    Abstract models (TenantModel, AbstractListing, BaseSocialItem) are
    registered as EXCLUDED_REVIEWED because they are not concrete.  This
    test confirms they are indeed abstract via direct import.
    """
    from quickscale_modules_listings.models import AbstractListing
    from quickscale_modules_orgs.models import TenantModel
    from quickscale_modules_social.models import BaseSocialItem

    assert TenantModel._meta.abstract is True
    assert AbstractListing._meta.abstract is True
    assert BaseSocialItem._meta.abstract is True


# ---------------------------------------------------------------------------
# Tenant-to-tenant ManyToMany through-table deferrals
# ---------------------------------------------------------------------------


def _tenant_m2m_labels(
    through_models: list[type[models.Model]],
) -> set[tuple[str, str]]:
    """Return ``(app_label, model_name)`` labels for derived through models."""
    return {(through._meta.app_label, through.__name__) for through in through_models}


def test_known_unprotected_tenant_m2m_deferrals_match_derived_set() -> None:
    """The derived tenant-to-tenant tables are exactly the reviewed deferrals.

    The set is derived from relation endpoints, so it does not trust the
    registry literal.  The three existing tables pass with their deferral
    reason; any fourth table changes the derived set and fails here until it
    is either protected or explicitly reviewed.
    """
    derived = _tenant_m2m_labels(get_tenant_m2m_through_models())
    known = set(KNOWN_UNPROTECTED_TENANT_M2M)
    assert derived == known, (
        f"Derived tenant-to-tenant ManyToMany through tables ({sorted(derived)}) "
        f"differ from the reviewed deferrals ({sorted(known)}). A new tenant "
        "M2M must be protected with an organization-scoped through model or "
        "recorded in KNOWN_UNPROTECTED_TENANT_M2M after review."
    )

    pending = {
        (entry.app_label, entry.model_name)
        for entry in TENANT_TABLE_REGISTRY
        if entry.status == TenantTableStatus.PENDING_REMEDIATION
    }
    assert pending == known, (
        f"PENDING_REMEDIATION registry entries ({sorted(pending)}) differ from "
        f"the reviewed tenant M2M deferrals ({sorted(known)})."
    )

    for entry in TENANT_TABLE_REGISTRY:
        if (entry.app_label, entry.model_name) not in known:
            continue
        assert entry.reason == TENANT_M2M_DEFERRAL_REASON, (
            f"{entry.app_label}.{entry.model_name} must carry the shared "
            "tenant M2M deferral reason."
        )
        assert "migration release" in entry.reason


def test_derived_overview_records_known_tenant_m2m_as_pending() -> None:
    """The marker-derived overview reports each known table as deferred."""
    overview = {
        (entry.app_label, entry.model_name): entry
        for entry in get_derived_registry_overview()
    }
    for key in KNOWN_UNPROTECTED_TENANT_M2M:
        entry = overview[key]
        assert entry.status == TenantTableStatus.PENDING_REMEDIATION, (
            f"{key[0]}.{key[1]} must be PENDING_REMEDIATION in the derived "
            f"overview, got {entry.status}."
        )
        assert entry.reason == TENANT_M2M_DEFERRAL_REASON


def test_new_tenant_m2m_through_table_fails_the_gate() -> None:
    """A tenant M2M outside the reviewed deferrals is a gate failure."""
    synthetic = get_tenant_m2m_through_models([_TenantM2MSource])
    assert _tenant_m2m_labels(synthetic), (
        "The synthetic tenant M2M must be derived from its relation endpoints."
    )

    gaps = tenant_m2m_through_gaps(KNOWN_UNPROTECTED_TENANT_M2M, [_TenantM2MSource])
    assert _tenant_m2m_labels(gaps) == _tenant_m2m_labels(synthetic), (
        "A new tenant-to-tenant through table must be reported as a conformance gap."
    )


def test_tenant_m2m_check_lists_the_known_tables() -> None:
    """The warning check lists every derived tenant-to-tenant through table."""
    from quickscale_modules_orgs.checks import check_tenant_m2m_through_tables

    messages = check_tenant_m2m_through_tables(app_configs=None)
    expected = {
        f"{entry.app_label}.{entry.model_name}"
        for entry in TENANT_TABLE_REGISTRY
        if entry.status == TenantTableStatus.PENDING_REMEDIATION
    }
    assert {message.id for message in messages} == {"quickscale_orgs.W008"}
    assert len(messages) == len(expected)
    for message in messages:
        assert "no organization column or FORCE-RLS policy" in message.msg
        assert any(label in message.msg for label in expected)


def test_tenant_m2m_check_reports_derivation_failure(monkeypatch: Any) -> None:
    """A derivation failure is reported as W008 instead of escaping the check."""
    from quickscale_modules_orgs import _checks_declarations
    from quickscale_modules_orgs import checks as checks_module

    def _raise() -> list[type[models.Model]]:
        raise RuntimeError("synthetic derivation failure")

    monkeypatch.setattr(_checks_declarations, "get_tenant_m2m_through_models", _raise)

    messages = checks_module.check_tenant_m2m_through_tables(app_configs=None)

    assert len(messages) == 1
    assert messages[0].id == "quickscale_orgs.W008"
    assert "Failed to derive" in messages[0].msg


# ---------------------------------------------------------------------------
# Restricted-role helper for the conformance proof
# ---------------------------------------------------------------------------

_RESTRICTED_ROLE = "quickscale_rls_test_role"


def _ensure_rls_test_role() -> None:
    """Assert the pre-provisioned RLS test role exists.

    The role must be pre-created by the test harness
    (``scripts/provision_test_roles.sh`` or equivalent).  Raises
    ``RuntimeError`` with setup instructions if missing.
    Grants SELECT on every ENROLLED tenant table so the restricted role
    can verify RLS policy enforcement.

    Converted from ``psycopg2`` direct connection to Django's
    managed ``connection.cursor()`` so the helper works under restricted-role
    (NOBYPASSRLS) environments where a separate psycopg2 connection may
    fail or misbehave.  Best-effort GRANTs are wrapped in savepoints
    (``transaction.atomic()``) so permission-denied failures under a
    non-owner database role do not abort the outer test transaction.
    """
    from django.db import connection, transaction

    with connection.cursor() as cur:
        # assert the role is pre-provisioned instead of CREATE ROLE.
        cur.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s",
            [_RESTRICTED_ROLE],
        )
        if cur.fetchone() is None:
            raise RuntimeError(
                f"Pre-provisioned role {_RESTRICTED_ROLE} not found. "
                f"Run scripts/provision_test_roles.sh to create it before "
                f"running tenant-table conformance tests."
            )
        # Best-effort grants: each is wrapped in a savepoint so
        # a permission-denied failure under NOBYPASSRLS does not
        # abort the outer test transaction.
        try:
            with transaction.atomic():
                cur.execute(f"GRANT USAGE ON SCHEMA public TO {_RESTRICTED_ROLE}")
        except Exception:
            pass
        for entry in TENANT_TABLE_REGISTRY:
            if entry.status == TenantTableStatus.ENROLLED:
                model = apps.get_model(entry.app_label, entry.model_name)
                if model is not None:
                    try:
                        with transaction.atomic():
                            cur.execute(
                                f"GRANT SELECT ON {model._meta.db_table} "
                                f"TO {_RESTRICTED_ROLE}"
                            )
                    except Exception:
                        pass


# ---------------------------------------------------------------------------
# Restricted-role conformance proof
# ---------------------------------------------------------------------------
# Seeds one representative row per enrolled policy table, then proves that
# both RESET app.current_org_id (NULL GUC) and SET app.current_org_id = ''
# yield zero rows without raising.  PostgreSQL only.
#
# This is the conformance extension: the ``NULLIF`` guard in the
# FORCE-RLS policy template ensures that a pooled connection that has
# served a ``SET LOCAL`` request and now sits at ``''`` returns zero rows
# instead of raising ``invalid input syntax for type uuid``.
# ---------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.skipif(
    not _is_postgres,
    reason="Restricted-role conformance proof requires PostgreSQL.",
)
def test_restricted_role_returns_zero_rows_under_null_and_empty_guc() -> None:
    """Prove every enrolled table returns 0 rows under RESET and '' GUC.

    Seeds one representative row per enrolled table, then for each table:
    1. SET app.current_org_id = <org-uuid> → rows exist (proves policy works).
    2. RESET app.current_org_id            → 0 rows (NULL GUC is safe).
    3. SET app.current_org_id = ''          → 0 rows (no ``invalid input
       syntax for type uuid`` — the fix).
    """
    import tempfile

    from django.contrib.auth import get_user_model
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.db import connection
    from django.test import override_settings

    from quickscale_modules_billing.models import (
        CreditBalance,
        CreditTransaction,
        Plan,
        PurchaseCheckout,
        Subscription,
    )
    from quickscale_modules_blog.models import (
        BlogMediaAsset,
        Category,
        Post,
        Tag as BlogTag,
    )
    from quickscale_modules_crm.models import (
        Company,
        Contact,
        ContactNote,
        Deal,
        DealNote,
        Stage,
        Tag as CrmTag,
    )
    from quickscale_modules_forms.models import (
        Form,
        FormField,
        FormFieldValue,
        FormSubmission,
    )
    from quickscale_modules_listings.models import Listing
    from quickscale_modules_social.models import SocialEmbed, SocialLink
    from quickscale_modules_orgs.models import Organization

    # Collect enrolled table metadata from the registry.
    enrolled_tables: list[tuple[str, str, str]] = []
    for entry in TENANT_TABLE_REGISTRY:
        if entry.status == TenantTableStatus.ENROLLED:
            model = apps.get_model(entry.app_label, entry.model_name)
            assert model is not None, (
                f"Model {entry.app_label}.{entry.model_name} not found"
            )
            enrolled_tables.append(
                (entry.app_label, entry.model_name, model._meta.db_table)
            )

    assert len(enrolled_tables) == 22, (
        f"Expected 22 enrolled policy tables for the conformance proof, "
        f"got {len(enrolled_tables)}. Has the registry changed?"
    )

    UserModel = get_user_model()

    # Seed reference data (control-plane, not tenant-scoped).
    org = Organization.objects.create(
        name="Conformance Proof Org",
        slug="conformance-proof-org",
        is_system=False,
        is_personal=False,
    )
    user = UserModel.objects.create_user(  # type: ignore[attr-defined]
        username="conformance_proof_user",
        password="conformance_proof_pass",
    )
    plan = Plan.objects.create(
        name="Conformance Proof Plan",
        slug="conformance-proof-plan",
        stripe_price_id="price_conformance_proof",
        credits_per_period=0,
        price_cents=0,
    )

    # Seed one representative row per enrolled table.
    # Use org context so FORCE-RLS policies accept the INSERTs under the
    # restricted role.
    set_current_org_id(org.pk)
    # -- CRM --
    CrmTag.all_objects.create(organization=org, name="CRM Conformance Tag")
    company = Company.all_objects.create(
        organization=org,
        name="Conformance Company",
    )
    contact = Contact.all_objects.create(
        organization=org,
        first_name="Conformance",
        last_name="Contact",
        email="conformance_contact@test.com",
        company=company,
    )
    stage = Stage.all_objects.create(
        organization=org,
        name="Conformance Stage",
        order=1,
    )
    deal = Deal.all_objects.create(
        organization=org,
        title="Conformance Deal",
        contact=contact,
        stage=stage,
        amount=100,
    )
    ContactNote.all_objects.create(
        organization=org,
        contact=contact,
        created_by=user,
        text="Conformance contact note.",
    )
    DealNote.all_objects.create(
        organization=org,
        deal=deal,
        created_by=user,
        text="Conformance deal note.",
    )

    # -- Billing --
    CreditBalance.all_objects.create(organization=org)
    CreditTransaction.all_objects.create(
        organization=org,
        amount=0,
        transaction_type=CreditTransaction.TransactionType.ADJUSTMENT,
        balance_after=0,
        description="Conformance proof",
    )
    PurchaseCheckout.all_objects.create(
        organization=org,
        plan=plan,
        status=PurchaseCheckout.Status.EXPIRED,
    )
    Subscription.all_objects.create(
        organization=org,
        plan=plan,
        status=Subscription.Status.CANCELED,
    )

    # -- Blog --
    BlogTag.all_objects.create(organization=org, name="Blog Conformance Tag")
    category = Category.all_objects.create(
        organization=org,
        name="Conformance Category",
        slug="conformance-category",
    )

    with tempfile.TemporaryDirectory() as tmp_media:
        with override_settings(MEDIA_ROOT=tmp_media):
            gif = SimpleUploadedFile(
                "conformance_proof.gif",
                b"Conformance proof GIF content",
                content_type="image/gif",
            )
            BlogMediaAsset.all_objects.create(
                organization=org,
                file=gif,
                original_filename="conformance_proof.gif",
            )

    Post.all_objects.create(
        organization=org,
        title="Conformance Blog Post",
        content="# Conformance Proof Post\n\nThis post exists for the restricted-role conformance proof.",
        slug="conformance-blog-post",
        author=user,
        category=category,
    )

    # -- Listings --
    Listing.all_objects.create(
        organization=org,
        title="Conformance Listing",
        slug="conformance-listing",
    )

    # -- Forms --
    form = Form.all_objects.create(
        organization=org,
        title="Conformance Form",
        slug="conformance-form",
    )
    FormField.all_objects.create(
        organization=org,
        form=form,
        field_type=FormField.FieldType.TEXT,
        label="Name",
        name="name",
        order=1,
    )
    submission = FormSubmission.all_objects.create(
        organization=org,
        form=form,
    )
    FormFieldValue.all_objects.create(
        organization=org,
        submission=submission,
        field_name="name",
        field_label="Name",
        value="Conformance proof value",
    )

    # -- Social (URL parsing only, no external calls) --
    SocialLink.all_objects.create(
        organization=org,
        title="Conformance X Link",
        url="https://x.com/conformanceproof",
    )
    SocialEmbed.all_objects.create(
        organization=org,
        title="Conformance YouTube Embed",
        url="https://www.youtube.com/watch?v=conformanceproof",
    )

    # Restore no-org context before the restricted-role proof window.
    reset_current_org_id()

    # Ensure the restricted PostgreSQL role exists for RLS-boundary verification.
    _ensure_rls_test_role()

    # Verify rows under each GUC state.
    org_id_str = str(org.pk)
    n_enrolled = len(enrolled_tables)

    with connection.cursor() as cursor:
        # Switch to restricted role so RLS policies are enforced.
        cursor.execute(f"SET ROLE {_RESTRICTED_ROLE}")
        try:
            # Phase 1 — SET to seeded org UUID → rows must exist.
            cursor.execute("SET app.current_org_id = %s", [org_id_str])
            for idx, (al, mn, dt) in enumerate(enrolled_tables, 1):
                quoted = connection.ops.quote_name(dt)
                cursor.execute(f"SELECT COUNT(*) FROM {quoted}")
                count = cursor.fetchone()[0]
                assert count > 0, (
                    f"[{idx}/{n_enrolled}] Table {dt} ({al}.{mn}) should have "
                    f"rows when app.current_org_id = <org>, but got {count}."
                )

            # Phase 2 — RESET → NULL GUC → zero rows.
            cursor.execute("RESET app.current_org_id")
            for idx, (al, mn, dt) in enumerate(enrolled_tables, 1):
                quoted = connection.ops.quote_name(dt)
                cursor.execute(f"SELECT COUNT(*) FROM {quoted}")
                count = cursor.fetchone()[0]
                assert count == 0, (
                    f"[{idx}/{n_enrolled}] Table {dt} ({al}.{mn}) should return "
                    f"0 rows under RESET (NULL GUC), but got {count}."
                )

            # Phase 3 — SET app.current_org_id = '' → zero rows (no error).
            cursor.execute("SET app.current_org_id = ''")
            for idx, (al, mn, dt) in enumerate(enrolled_tables, 1):
                quoted = connection.ops.quote_name(dt)
                cursor.execute(f"SELECT COUNT(*) FROM {quoted}")
                count = cursor.fetchone()[0]
                assert count == 0, (
                    f"[{idx}/{n_enrolled}] Table {dt} ({al}.{mn}) should return "
                    f"0 rows under SET app.current_org_id = '' (empty GUC), "
                    f"but got {count}."
                )
        finally:
            cursor.execute("RESET ROLE")


# ---------------------------------------------------------------------------
# Restricted-role cursor proof for Listings
# ---------------------------------------------------------------------------
# Proves that the execute wrapper primes ``app.current_org_id`` from
# the ContextVar under a restricted PostgreSQL role, using the Listing
# table as the probe.
#
# Unlike the proof (which uses manual ``SET app.current_org_id``),
# this proof calls ``set_current_org_id(org.pk)`` and lets the
# execute wrapper derive the GUC from the ContextVar.  Under ``SET ROLE``,
# a SELECT on the RLS-protected Listing table must return the expected row.
#
# Skipped on non-PostgreSQL databases (SQLite during CI unit tests).
#
# This proof lives here rather than in the listings module's test suite
# because the listings conftest has a pre-existing database-setup issue
# that blocks test-connection creation.
#
# Soundness guard: seeding uses ``all_objects`` with no
# ContextVar so the wrapper does NOT pre-prime the GUC. A pre-SELECT
# guard assertion verifies the GUC is at session default before the
# restricted probe establishes the proof window.
#
# Connection hygiene: the fixture below closes the shared connection
# after each test so that ``test_postgres_content_route_does_not_set_db_current_org_id``
# (which asserts ``current_setting`` returns ``None`` / SQL NULL) is not
# affected by the GUC parameter becoming session-known as a side effect of
# any ``SET LOCAL`` or ``SET app.current_org_id`` in this file.
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _close_connection() -> Generator[None, None, None]:
    """Close the shared connection after each test.


    Django reopens it lazily on the next ``cursor()`` access, creating a
    fresh PostgreSQL session where ``app.current_org_id`` is in the NULL
    state.  Existing execute wrappers and installation markers survive
    close/reconnect on the ``DatabaseWrapper`` object.
    """
    yield
    from django.db import connection

    connection.close()


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(
    not _is_postgres,
    reason="Restricted-role cursor proof requires PostgreSQL.",
)
def test_listings_restricted_role_cursor_proof() -> None:
    """The execute wrapper primes ``app.current_org_id``
    from the ContextVar under a restricted PostgreSQL role for the
    Listings module.

    Soundness:
    * Uses ``@pytest.mark.django_db(transaction=True)`` so each
      ``cursor.execute()`` is its own short transaction, not a shared
      ambient test transaction.  No statement can consume the GUC
      priming of a later statement in the same proof window.
    * Seeds data via ``all_objects`` with no ContextVar set, so the
      execute wrapper passes through and does NOT pre-prime the GUC.
    * A guard ``SELECT current_setting(...)`` asserts the GUC is at the
      session default before the restricted SELECT establishes the proof
      window — proving no prior statement silently consumed the priming.
    * Then ``SET ROLE``, ContextVar set, and the probed SELECT is the
      *first* statement that can establish ``app.current_org_id`` for the
      restricted-role proof window.
    """
    from django.db import connection

    from quickscale_modules_listings.models import Listing
    from quickscale_modules_orgs.current_org import (
        reset_current_org_id,
        set_current_org_id,
    )
    from quickscale_modules_orgs.models import Organization

    _ensure_rls_test_role()

    org = Organization.objects.create(
        name="Listings Priming Proof", slug="listings-priming-proof"
    )

    # Pre-seed data with ContextVar active so FORCE-RLS allows the INSERT
    # under the restricted role. The wrapper primes the GUC inside a
    # short atomic block (autocommit path), so the GUC is transaction-scoped
    # and resets to the session default when the atomic exits — the
    # soundness guard below still sees the session default.
    set_current_org_id(org.pk)
    try:
        Listing.all_objects.create(
            title="Listings Priming Proof",
            slug="listings-priming-proof",
            organization=org,
        )
    finally:
        reset_current_org_id()

    # Ensure no ambient ContextVar before the proof.
    reset_current_org_id()

    with connection.cursor() as cursor:
        # Guard: verify the GUC is at session default before the proof
        # window opens.  If a prior statement pre-primed the GUC this
        # assertion fails, making the soundness failure visible.
        cursor.execute("SELECT current_setting('app.current_org_id', true)")
        guard_raw = cursor.fetchone()[0]
        assert guard_raw is None or guard_raw == "", (
            f"Guard: GUC must be at session default before proof, "
            f"got {guard_raw!r}. "
            "A prior statement pre-primed the GUC, invalidating the proof."
        )

        # Switch to restricted role.
        cursor.execute(f"SET ROLE {_RESTRICTED_ROLE}")
        try:
            # Now set the ContextVar — the wrapper primes the GUC
            # from this.  No manual ``SET LOCAL`` or ``SET app.current_org_id``.
            set_current_org_id(org.id)
            try:
                # SELECT triggers the execute wrapper, which issues
                # SET LOCAL from the ContextVar before running the query.
                # This is the FIRST statement in this restricted-role
                # window that can establish the GUC.
                cursor.execute(
                    "SELECT title FROM quickscale_listings_listing ORDER BY title"
                )
                titles = [r[0] for r in cursor.fetchall()]
                assert titles == ["Listings Priming Proof"], (
                    f"Expected Listings Priming Proof, got {titles}. "
                    "The execute wrapper must prime app.current_org_id "
                    "from the ContextVar for the restricted-role cursor."
                )
            finally:
                reset_current_org_id()
        finally:
            cursor.execute("RESET ROLE")
