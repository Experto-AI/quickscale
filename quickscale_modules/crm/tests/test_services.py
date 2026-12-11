"""Service-level tests for CRM bootstrap helper (F11.7 Phase 1).

Proves:
  (a) First call seeds exactly one org-local default set.
  (b) Second call is a no-op (idempotent).
  (c) Simulated re-entry after optimistic precheck but before locked
      recheck still no-ops without duplicate stage creation.
  (d) NULL-organization legacy stages do not satisfy the bootstrap rule.
  (e) Cross-org isolation: one org's stages do not satisfy another's.
"""

from decimal import Decimal
from unittest import mock

import pytest

from django.db import connection, transaction
from django.test import override_settings

from quickscale_modules_crm import services
from quickscale_modules_crm.exceptions import CrmConflictError, CrmError
from quickscale_modules_crm.models import Company, Contact, Deal, Stage, Tag
from quickscale_modules_crm.services import (
    DEFAULT_STAGE_BLUEPRINT,
    ensure_org_default_stages,
)
from quickscale_modules_orgs.current_org import (
    get_current_org_id,
    org_scope,
    reset_current_org_id,
    set_current_org_id,
)
from quickscale_modules_orgs.models import Organization


@pytest.mark.django_db
class TestEnsureOrgDefaultStages:
    """Service-level proofs for the serialized CRM bootstrap helper."""

    def test_first_call_seeds_exactly_four_org_local_stages(self, org_a) -> None:
        """(a) First call seeds exactly one org-local default set."""
        assert Stage.all_objects.filter(organization=org_a).count() == 0

        result = ensure_org_default_stages(org_a)

        assert len(result) == 4
        # Prime the org context so RLS allows the read-back query
        # (GUC is now cleared on exit — must re-prime).
        set_current_org_id(org_a.pk)
        assert Stage.all_objects.filter(organization=org_a).count() == 4
        reset_current_org_id()

        # Verify the canonical blueprint names and ordering.
        seeded = sorted(result, key=lambda s: s.order)
        expected_names = [name for name, _ in DEFAULT_STAGE_BLUEPRINT]
        assert [s.name for s in seeded] == expected_names
        assert [s.order for s in seeded] == [
            order for _, order in DEFAULT_STAGE_BLUEPRINT
        ]

        # Verify terminal_semantic is NOT set.
        for stage in seeded:
            assert stage.terminal_semantic is None

    def test_second_call_is_noop(self, org_a) -> None:
        """(b) Second call does not create duplicate stages."""
        first_result = ensure_org_default_stages(org_a)
        first_pks = {s.pk for s in first_result}
        assert len(first_pks) == 4

        second_result = ensure_org_default_stages(org_a)
        second_pks = {s.pk for s in second_result}

        # Same stages returned, no new rows created.
        assert first_pks == second_pks
        set_current_org_id(org_a.pk)
        assert Stage.all_objects.filter(organization=org_a).count() == 4
        reset_current_org_id()

    def test_reentry_after_optimistic_precheck_does_not_duplicate(self, org_a) -> None:
        """(c) If stages appear between precheck and lock, under-lock recheck
        prevents duplicate creation.

        Simulates the race by patching ``_has_org_stages`` to return False
        on the first call (optimistic precheck) and True on the second call
        (under-lock recheck), while the database already contains stages.
        """
        # Seed stages first (simulating another thread already seeded).
        ensure_org_default_stages(org_a)
        set_current_org_id(org_a.pk)
        assert Stage.all_objects.filter(organization=org_a).count() == 4
        reset_current_org_id()

        # Simulate: optimistic precheck sees 0, under-lock recheck sees 4.
        with mock.patch(
            "quickscale_modules_crm._bootstrap._has_org_stages",
            side_effect=[False, True],
        ):
            result = ensure_org_default_stages(org_a)

        # Still exactly 4 stages — no duplicates created.
        set_current_org_id(org_a.pk)
        assert Stage.all_objects.filter(organization=org_a).count() == 4
        reset_current_org_id()
        assert len(result) == 4

    def test_cross_org_stages_do_not_satisfy_bootstrap(self, org_a, org_b) -> None:
        """(d) Another org's stages must not prevent seeding for org_a.

        Post-0006 contract: NULL-org stages no longer exist.  This test
        proves that org_b's stages do not satisfy org_a's bootstrap rule
        (same isolation principle as the original null-org proof).
        """
        # Seed org_b first.
        ensure_org_default_stages(org_b)
        set_current_org_id(org_b.pk)
        assert Stage.all_objects.filter(organization=org_b).count() == 4
        reset_current_org_id()
        # Org_a should still have zero stages.
        assert Stage.all_objects.filter(organization=org_a).count() == 0

        # Bootstrap should seed org_a's stages independently.
        result = ensure_org_default_stages(org_a)

        assert len(result) == 4
        set_current_org_id(org_a.pk)
        assert Stage.all_objects.filter(organization=org_a).count() == 4
        reset_current_org_id()
        # Org_b's stages still exist untouched — query under org_b context
        # because FORCE RLS requires app.current_org_id to match.
        set_current_org_id(org_b.pk)
        assert Stage.all_objects.filter(organization=org_b).count() == 4
        reset_current_org_id()

    def test_cross_org_isolation(self, org_a, org_b) -> None:
        """(e) One org's stages do not satisfy another org's bootstrap."""
        ensure_org_default_stages(org_a)
        set_current_org_id(org_a.pk)
        assert Stage.all_objects.filter(organization=org_a).count() == 4
        reset_current_org_id()
        assert Stage.all_objects.filter(organization=org_b).count() == 0

        # Org B should still get its own stages seeded.
        result_b = ensure_org_default_stages(org_b)
        assert len(result_b) == 4
        set_current_org_id(org_b.pk)
        assert Stage.all_objects.filter(organization=org_b).count() == 4
        reset_current_org_id()

        # Org A's count unchanged — query under org_a context for RLS.
        set_current_org_id(org_a.pk)
        assert Stage.all_objects.filter(organization=org_a).count() == 4
        reset_current_org_id()

    def test_does_not_write_terminal_semantic(self, org_a) -> None:
        """Bootstrap must never set terminal_semantic on seeded stages."""
        ensure_org_default_stages(org_a)

        set_current_org_id(org_a.pk)
        stages = Stage.all_objects.filter(organization=org_a)
        assert stages.count() == 4
        assert all(s.terminal_semantic is None for s in stages)
        reset_current_org_id()


@pytest.mark.django_db
def test_seeds_without_ambient_org_context() -> None:
    """Regression test: seeding works when no tenant context is set.

    Under a restricted (NOBYPASSRLS) database role, FORCE RLS policies
    require ``app.current_org_id`` to match the organization being written.
    The ``_seed_default_stages`` helper now wraps its writes in
    ``org_scope(organization)``, so callers (including the
    ``organization_created`` signal receiver) do not need to prime the
    ContextVar beforehand.

    This test verifies the scenario with ``reset_current_org_id()`` —
    simulating the signal path from orgs code where ``create_personal_for``
    dispatches ``organization_created`` without explicit tenant context.
    """
    from quickscale_modules_orgs.current_org import reset_current_org_id
    from quickscale_modules_orgs.models import Organization

    reset_current_org_id()  # Ensure no ambient org context.

    org = Organization.objects.create(name="Seeding Test Org", slug="seeding-test-org")

    # Seeding must succeed without ambient context.
    result = ensure_org_default_stages(org)
    assert len(result) == 4
    names = sorted(s.name for s in result)
    assert names == ["Closed-Lost", "Closed-Won", "Negotiation", "Prospecting"]

    # Verify stages are associated with the correct org.
    set_current_org_id(org.pk)
    db_stages = Stage.all_objects.filter(organization=org)
    assert db_stages.count() == 4
    reset_current_org_id()


@pytest.mark.django_db
def test_organization_created_receiver_calls_ensure_org_default_stages(
    org_a, django_capture_on_commit_callbacks
) -> None:
    """The CRM receiver for organization_created schedules the seed on commit.

    Establishes the signal/receiver seam: firing the signal from orgs must
    schedule exactly the ``ensure_org_default_stages`` call the old
    ``crm_bootstrap.maybe_seed_crm_default_stages`` used to make, and the
    scheduled call must fire when the write commits (rule 21).
    """
    # Ensure the receiver is connected by importing the receivers module.
    # (In production this happens via QuickscaleCrmConfig.ready().)
    import quickscale_modules_crm.receivers  # noqa: F401

    from quickscale_modules_orgs.models import Organization
    from quickscale_modules_orgs.signals import organization_created

    with (
        mock.patch(
            "quickscale_modules_crm.receivers.ensure_org_default_stages"
        ) as mock_ensure,
        django_capture_on_commit_callbacks(execute=True),
    ):
        organization_created.send(sender=Organization, organization=org_a)

    mock_ensure.assert_called_once_with(org_a)


@pytest.mark.django_db(transaction=True)
def test_rolled_back_organization_creation_seeds_no_stages() -> None:
    """Rule 21: the receiver seeds stages only after the creation commits."""
    import quickscale_modules_crm.receivers  # noqa: F401
    from quickscale_modules_orgs.models import Organization
    from quickscale_modules_orgs.signals import organization_created

    class _Rollback(Exception):
        pass

    with mock.patch(
        "quickscale_modules_crm.receivers.ensure_org_default_stages"
    ) as mock_ensure:
        with pytest.raises(_Rollback):
            with transaction.atomic():
                rolled_back = Organization.objects.create(
                    name="Rolled Back Org", slug="rolled-back-org"
                )
                organization_created.send(sender=Organization, organization=rolled_back)
                raise _Rollback

        # Inline seeding would have invoked the mock before the rollback.
        mock_ensure.assert_not_called()

        # Positive control: a committed send schedules exactly one seed.
        committed = Organization.objects.create(
            name="Committed Org", slug="committed-org"
        )
        organization_created.send(sender=Organization, organization=committed)
        mock_ensure.assert_called_once_with(committed)


@pytest.mark.django_db(transaction=True)
def test_ensure_org_default_stages_restores_db_guc_in_outer_transaction(org_a) -> None:
    """Regression: DB-side GUC must be restored on exit when
    called inside an outer transaction, so that subsequent no-context queries
    in the same transaction fail closed instead of inheriting the seeded org.

    Steps:
      1. Enter an outer ``transaction.atomic()``.
      2. Call ``ensure_org_default_stages(org_a)`` with zero ambient org
         context (ContextVar is None — the autouse fixture resets it).
      3. After the function returns, verify the DB GUC
         ``app.current_org_id`` is empty — not org_a's UUID.
      4. Verify the ContextVar is also restored to None.
    """
    if connection.vendor != "postgresql":
        pytest.skip("DB-side GUC restoration requires PostgreSQL")

    # Confirm baseline: no ambient org context.
    assert get_current_org_id() is None, "Test precondition: ContextVar must be None"

    with transaction.atomic():
        # Call ensure_org_default_stages — it primes ContextVar + DB GUC
        # for org_a internally, then should restore both on exit.
        result = ensure_org_default_stages(org_a)
        assert len(result) == 4

        # After the function returns, the ContextVar must be restored to None.
        assert get_current_org_id() is None, (
            "ContextVar must be restored to None after ensure_org_default_stages exits"
        )

        # The DB GUC must also be cleared.  current_setting(..., true)
        # returns '' (empty string) when the GUC is at its default, or
        # the org UUID string if the fix were missing.
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_setting('app.current_org_id', true)")
            (guc_value,) = cursor.fetchone()

    assert guc_value == "", (
        f"DB GUC app.current_org_id must be empty after "
        f"ensure_org_default_stages exits inside an outer transaction, "
        f"got {guc_value!r}. "
        "Without the restore fix the transaction-scoped SET LOCAL "
        "from the execute wrapper persists, leaking the seeded org "
        "UUID to subsequent no-context queries in the same transaction."
    )


def test_services_publishes_exactly_the_declared_surface() -> None:
    """Rule 23: ``__all__`` is the module's declared public service surface."""
    assert services.__all__ == [
        "CrmError",
        "DEFAULT_STAGE_BLUEPRINT",
        "company_contact_count",
        "contact_deal_count",
        "contact_relation_errors",
        "contact_tag_names",
        "create_company",
        "create_contact",
        "create_contact_note",
        "create_deal",
        "create_deal_note",
        "create_stage",
        "create_tag",
        "deal_owner_name",
        "deal_relation_errors",
        "deal_tag_names",
        "delete_record",
        "ensure_org_default_stages",
        "is_enabled",
        "is_foreign_org_related",
        "mark_deals_lost",
        "mark_deals_won",
        "note_parent_errors",
        "same_org_tags",
        "stage_deal_count",
        "tag_name_conflicts",
        "update_company",
        "update_contact",
        "update_contact_note",
        "update_deal",
        "update_deal_note",
        "update_deal_stages",
        "update_stage",
        "update_tag",
    ]
    for name in services.__all__:
        assert hasattr(services, name)


@pytest.mark.django_db
def test_missing_organization_raises_module_error(org_a) -> None:
    """Rule 23: the bootstrap answers a vanished organization through CrmError."""
    Organization.objects.filter(pk=org_a.pk).delete()

    with pytest.raises(CrmError, match="no longer exists"):
        ensure_org_default_stages(org_a)


def test_is_enabled_reads_the_module_enabled_setting() -> None:
    """Rule 1: ``is_enabled()`` reports ``QS_CRM_ENABLED`` both ways."""
    with override_settings(QS_CRM_ENABLED=True):
        assert services.is_enabled() is True
    with override_settings(QS_CRM_ENABLED=False):
        assert services.is_enabled() is False


def _company(organization: Organization, *, name: str = "Acme Corp") -> Company:
    """Create a company inside the caller's tenant scope."""
    return Company.objects.create(name=name, organization=organization)


def _contact(
    organization: Organization, company: Company, *, email: str = "contact@example.com"
) -> Contact:
    """Create a contact inside the caller's tenant scope."""
    return Contact.objects.create(
        first_name="Ada",
        last_name="Lovelace",
        email=email,
        company=company,
        organization=organization,
    )


def _stage(
    organization: Organization, *, name: str = "Prospecting", order: int = 1
) -> Stage:
    """Create a pipeline stage inside the caller's tenant scope."""
    return Stage.objects.create(name=name, order=order, organization=organization)


def _deal(
    organization: Organization,
    contact: Contact,
    stage: Stage,
    *,
    title: str = "Deal",
) -> Deal:
    """Create a deal inside the caller's tenant scope."""
    return Deal.objects.create(
        title=title,
        contact=contact,
        stage=stage,
        organization=organization,
    )


@pytest.mark.django_db
class TestCRMServiceWrites:
    """The moved write rules stamp the given organization and related objects."""

    def test_create_tag_stamps_the_organization(self, org_a) -> None:
        with org_scope(org_a):
            tag = services.create_tag(organization=org_a, name="VIP")

            assert tag.organization_id == org_a.pk
            assert Tag.all_objects.filter(pk=tag.pk, organization=org_a).exists()

    def test_update_tag_renames_and_refuses_a_foreign_organization(
        self, org_a, org_b
    ) -> None:
        with org_scope(org_a):
            tag = services.create_tag(organization=org_a, name="Old")

            updated = services.update_tag(organization=org_a, tag=tag, name="New")

            assert updated.pk == tag.pk
            assert updated.name == "New"

        with org_scope(org_b), pytest.raises(CrmError, match="does not belong"):
            services.update_tag(organization=org_b, tag=tag, name="Renamed")

    def test_create_tag_refuses_a_duplicate_name(self, org_a) -> None:
        with org_scope(org_a):
            services.create_tag(organization=org_a, name="VIP")

            with pytest.raises(CrmError, match="already exists"):
                services.create_tag(organization=org_a, name="VIP")

    def test_update_tag_refuses_a_duplicate_name_and_allows_self(self, org_a) -> None:
        with org_scope(org_a):
            first = services.create_tag(organization=org_a, name="VIP")
            second = services.create_tag(organization=org_a, name="Hot Lead")

            with pytest.raises(CrmError, match="already exists"):
                services.update_tag(organization=org_a, tag=second, name="VIP")

            assert (
                services.update_tag(organization=org_a, tag=first, name="VIP").name
                == "VIP"
            )

    def test_delete_record_removes_a_same_org_row_and_refuses_foreign(
        self, org_a, org_b
    ) -> None:
        with org_scope(org_a):
            tag = services.create_tag(organization=org_a, name="Removable")
            services.delete_record(organization=org_a, record=tag)
            assert not Tag.all_objects.filter(pk=tag.pk).exists()

        with org_scope(org_a):
            kept_tag = services.create_tag(organization=org_a, name="Kept")
        with org_scope(org_b), pytest.raises(CrmError, match="does not belong"):
            services.delete_record(organization=org_b, record=kept_tag)

    def test_delete_record_refuses_a_protected_reference(self, org_a) -> None:
        """A protected delete raises the declared 409 conflict class."""
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            stage = _stage(org_a)
            deal = _deal(org_a, contact, stage)

            with pytest.raises(CrmConflictError, match="still referenced") as refused:
                services.delete_record(organization=org_a, record=stage)

            assert refused.value.status_code == 409
            assert refused.value.default_code == "crm_conflict"
            assert Deal.all_objects.filter(pk=deal.pk).exists()
            assert Stage.all_objects.filter(pk=stage.pk).exists()

    def test_create_and_update_company(self, org_a) -> None:
        with org_scope(org_a):
            company = services.create_company(
                organization=org_a,
                name="Acme",
                industry="Software",
                website="https://acme.example.com",
            )
            assert company.organization_id == org_a.pk

            updated = services.update_company(
                organization=org_a,
                company=company,
                industry="Hardware",
                website="https://hardware.example.com",
            )

            assert updated.industry == "Hardware"
            assert updated.website == "https://hardware.example.com"

    def test_create_contact_stamps_the_organization_and_tags(self, org_a) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            tag = services.create_tag(organization=org_a, name="Hot Lead")

            contact = services.create_contact(
                organization=org_a,
                company=company,
                first_name="Ada",
                last_name="Lovelace",
                email="ada@example.com",
                tags=[tag],
            )

            assert contact.organization_id == org_a.pk
            assert list(contact.tags.all()) == [tag]

    def test_update_contact_replaces_scalars_and_tags(self, org_a) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            original_tag = services.create_tag(organization=org_a, name="Original")
            replacement_tag = services.create_tag(
                organization=org_a, name="Replacement"
            )
            contact = services.create_contact(
                organization=org_a,
                company=company,
                first_name="Ada",
                last_name="Lovelace",
                email="ada@example.com",
                tags=[original_tag],
            )

            updated = services.update_contact(
                organization=org_a,
                contact=contact,
                title="CTO",
                tags=[replacement_tag],
            )

            assert updated.title == "CTO"
            assert list(updated.tags.all()) == [replacement_tag]

    def test_stale_contact_edit_keeps_a_newer_note_timestamp(
        self, org_a, org_a_admin
    ) -> None:
        """A stale phone edit writes only that field, never an older recency."""
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            assert contact.last_contacted_at is None

            services.create_contact_note(
                organization=org_a,
                contact=contact,
                text="Followed up",
                created_by=org_a_admin,
            )
            newer = Contact.all_objects.get(pk=contact.pk).last_contacted_at
            assert newer is not None
            assert contact.last_contacted_at is None

            updated = services.update_contact(
                organization=org_a,
                contact=contact,
                phone="+1-555-0100",
                last_contacted_at=contact.last_contacted_at,
            )

            stored = Contact.all_objects.get(pk=contact.pk)
            assert stored.phone == "+1-555-0100"
            assert stored.last_contacted_at == newer
            assert updated.last_contacted_at == newer

    def test_failed_tag_write_leaves_the_contact_row_unchanged(self, org_a) -> None:
        """The row and tags commit together, so a failed tag write saves no row."""
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            tag = services.create_tag(organization=org_a, name="Hot")
            manager_class = Contact.tags.related_manager_cls

            with (
                mock.patch.object(
                    manager_class,
                    "set",
                    side_effect=RuntimeError("tag write failed"),
                ),
                pytest.raises(RuntimeError, match="tag write failed"),
            ):
                services.update_contact(
                    organization=org_a,
                    contact=contact,
                    title="CTO",
                    tags=[tag],
                )

            stored = Contact.all_objects.get(pk=contact.pk)
            assert stored.title == ""

    def test_create_contact_note_sets_author_and_advances_recency(
        self, org_a, org_a_admin
    ) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)

            note = services.create_contact_note(
                organization=org_a,
                contact=contact,
                text="Discussed pricing",
                created_by=org_a_admin,
            )

            assert note.organization_id == org_a.pk
            assert note.created_by == org_a_admin
            contact.refresh_from_db()
            assert contact.last_contacted_at is not None

    def test_update_contact_note_changes_text(self, org_a, org_a_admin) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            note = services.create_contact_note(
                organization=org_a,
                contact=contact,
                text="First",
                created_by=org_a_admin,
            )

            updated = services.update_contact_note(
                organization=org_a,
                contact_note=note,
                text="Second",
            )

            assert updated.text == "Second"

    def test_create_and_update_stage(self, org_a) -> None:
        with org_scope(org_a):
            stage = services.create_stage(organization=org_a, name="Proposal", order=2)
            assert stage.organization_id == org_a.pk
            assert stage.terminal_semantic is None

            updated = services.update_stage(
                organization=org_a, stage=stage, name="Negotiation", order=3
            )

            assert updated.name == "Negotiation"
            assert updated.order == 3

    def test_create_deal_sets_relations_and_tags(self, org_a, org_a_admin) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            stage = _stage(org_a)
            tag = services.create_tag(organization=org_a, name="Hot")

            deal = services.create_deal(
                organization=org_a,
                title="Big Deal",
                contact=contact,
                stage=stage,
                amount=Decimal("1000.00"),
                owner=org_a_admin,
                tags=[tag],
            )

            assert deal.organization_id == org_a.pk
            assert deal.contact == contact
            assert deal.stage == stage
            assert deal.owner == org_a_admin
            assert list(deal.tags.all()) == [tag]

    def test_update_deal_changes_scalar_and_related_fields(self, org_a) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            stage = _stage(org_a)
            next_stage = _stage(org_a, name="Negotiation", order=2)
            tag = services.create_tag(organization=org_a, name="Hot")
            deal = services.create_deal(
                organization=org_a,
                title="Original Deal",
                contact=contact,
                stage=stage,
                amount=Decimal("1000.00"),
                probability=50,
            )

            updated = services.update_deal(
                organization=org_a,
                deal=deal,
                title="Renamed Deal",
                stage=next_stage,
                probability=90,
                tags=[tag],
            )

            assert updated.title == "Renamed Deal"
            assert updated.stage == next_stage
            assert updated.probability == 90
            assert list(updated.tags.all()) == [tag]

    def test_stale_deal_edit_keeps_a_bulk_stage_move(self, org_a) -> None:
        """A stale title edit does not write back the pre-move stage."""
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            stage = _stage(org_a)
            moved_to = _stage(org_a, name="Negotiation", order=2)
            deal = _deal(org_a, contact, stage)

            assert (
                services.update_deal_stages(
                    organization=org_a,
                    deal_ids=[deal.pk],
                    stage=moved_to,
                )
                == 1
            )
            assert Deal.all_objects.get(pk=deal.pk).stage == moved_to

            updated = services.update_deal(
                organization=org_a,
                deal=deal,
                title="Renamed",
                stage=stage,
                probability=50,
            )

            stored = Deal.all_objects.get(pk=deal.pk)
            assert stored.title == "Renamed"
            assert stored.stage == moved_to
            assert updated.stage == moved_to

    def test_failed_tag_write_leaves_the_deal_row_unchanged(self, org_a) -> None:
        """The row and tags commit together, so a failed tag write saves no row."""
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            stage = _stage(org_a)
            deal = _deal(org_a, contact, stage)
            tag = services.create_tag(organization=org_a, name="Hot")
            manager_class = Deal.tags.related_manager_cls

            with (
                mock.patch.object(
                    manager_class,
                    "set",
                    side_effect=RuntimeError("tag write failed"),
                ),
                pytest.raises(RuntimeError, match="tag write failed"),
            ):
                services.update_deal(
                    organization=org_a,
                    deal=deal,
                    title="Renamed",
                    tags=[tag],
                )

            stored = Deal.all_objects.get(pk=deal.pk)
            assert stored.title == "Deal"

    def test_create_deal_note_sets_author(self, org_a, org_a_admin) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            stage = _stage(org_a)
            deal = _deal(org_a, contact, stage)

            note = services.create_deal_note(
                organization=org_a,
                deal=deal,
                text="Follow up",
                created_by=org_a_admin,
            )

            assert note.organization_id == org_a.pk
            assert note.created_by == org_a_admin
            assert note.deal == deal

    def test_update_deal_note_changes_text(self, org_a, org_a_admin) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            stage = _stage(org_a)
            deal = _deal(org_a, contact, stage)
            note = services.create_deal_note(
                organization=org_a,
                deal=deal,
                text="First",
                created_by=org_a_admin,
            )

            updated = services.update_deal_note(
                organization=org_a,
                deal_note=note,
                text="Second",
            )

            assert updated.text == "Second"


@pytest.mark.django_db
class TestCRMServiceValidation:
    """The moved tenant-boundary questions return the API's field error keys."""

    def test_tag_name_conflicts_is_org_scoped_and_excludes_self(
        self, org_a, org_b
    ) -> None:
        with org_scope(org_a):
            tag = services.create_tag(organization=org_a, name="VIP")

            assert services.tag_name_conflicts(organization_id=org_a.pk, name="VIP")
            assert not services.tag_name_conflicts(
                organization_id=org_a.pk,
                name="VIP",
                exclude_id=tag.pk,
            )
            assert not services.tag_name_conflicts(
                organization_id=org_b.pk,
                name="VIP",
            )

    def test_contact_relation_errors_report_foreign_company_and_tags(
        self, org_a, org_b
    ) -> None:
        with org_scope(org_a):
            company_a = _company(org_a)
            tag_a = services.create_tag(organization=org_a, name="Own")
        with org_scope(org_b):
            company_b = _company(org_b, name="Foreign")
            tag_b = services.create_tag(organization=org_b, name="Foreign")

        errors = services.contact_relation_errors(
            organization_id=org_a.pk,
            company=company_b,
            tags=[tag_b],
        )

        assert errors == {
            "company_id": "The specified company does not belong to this organization.",
            "tag_ids": (
                "One or more specified tags do not belong to this organization."
            ),
        }
        assert (
            services.contact_relation_errors(
                organization_id=org_a.pk,
                company=company_a,
                tags=[tag_a],
            )
            == {}
        )

    def test_deal_relation_errors_report_foreign_relations(
        self, org_a, org_b, org_a_admin, org_b_admin
    ) -> None:
        with org_scope(org_a):
            company_a = _company(org_a)
            contact_a = _contact(org_a, company_a)
            stage_a = _stage(org_a)
            tag_a = services.create_tag(organization=org_a, name="Own")
        with org_scope(org_b):
            company_b = _company(org_b, name="Foreign")
            contact_b = _contact(org_b, company_b)
            stage_b = _stage(org_b, name="Foreign")
            tag_b = services.create_tag(organization=org_b, name="Foreign")

        with org_scope(org_a):
            errors = services.deal_relation_errors(
                organization_id=org_a.pk,
                contact=contact_b,
                stage=stage_b,
                owner=org_b_admin,
                tags=[tag_b],
            )
            assert set(errors) == {"contact_id", "stage_id", "owner", "tag_ids"}

            assert (
                services.deal_relation_errors(
                    organization_id=org_a.pk,
                    contact=contact_a,
                    stage=stage_a,
                    owner=org_a_admin,
                    tags=[tag_a],
                )
                == {}
            )

    def test_note_parent_errors_report_a_foreign_parent(self, org_a, org_b) -> None:
        with org_scope(org_a):
            company_a = _company(org_a)
            contact_a = _contact(org_a, company_a)
        with org_scope(org_b):
            company_b = _company(org_b, name="Foreign")
            contact_b = _contact(org_b, company_b)

        assert (
            services.note_parent_errors(
                organization_id=org_a.pk,
                parent=contact_a,
                field="contact",
            )
            == {}
        )
        assert services.note_parent_errors(
            organization_id=org_a.pk,
            parent=contact_b,
            field="contact",
        ) == {"contact": "The specified contact does not belong to this organization."}


@pytest.mark.django_db
class TestCRMServiceReads:
    """The moved read helpers keep the organization boundary and annotations."""

    def test_company_contact_count_uses_annotation_and_org_scope(
        self, org_a, org_b
    ) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            _contact(org_a, company, email="first@example.com")
            _contact(org_a, company, email="second@example.com")

            assert (
                services.company_contact_count(
                    organization_id=org_a.pk,
                    company=company,
                )
                == 2
            )

            company.contact_count = 7
            assert (
                services.company_contact_count(
                    organization_id=org_a.pk,
                    company=company,
                )
                == 7
            )
            del company.contact_count

        with org_scope(org_b):
            foreign_company = _company(org_b, name="Foreign")
            _contact(org_b, foreign_company)

        with org_scope(org_a):
            assert (
                services.company_contact_count(
                    organization_id=org_a.pk,
                    company=foreign_company,
                )
                == 0
            )

    def test_contact_and_stage_deal_counts_are_org_scoped(self, org_a, org_b) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            stage = _stage(org_a)
            _deal(org_a, contact, stage)

            assert (
                services.contact_deal_count(
                    organization_id=org_a.pk,
                    contact=contact,
                )
                == 1
            )
            assert (
                services.stage_deal_count(
                    organization_id=org_a.pk,
                    stage=stage,
                )
                == 1
            )
            assert (
                services.contact_deal_count(
                    organization_id=org_b.pk,
                    contact=contact,
                )
                == 0
            )
            assert (
                services.stage_deal_count(
                    organization_id=org_b.pk,
                    stage=stage,
                )
                == 0
            )

    def test_tag_names_are_org_scoped(self, org_a, org_b) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            stage = _stage(org_a)
            deal = _deal(org_a, contact, stage)
            own_tag = services.create_tag(organization=org_a, name="Own")
        with org_scope(org_b):
            foreign_tag = services.create_tag(organization=org_b, name="Foreign")

        contact.tags.add(own_tag, foreign_tag)
        deal.tags.add(own_tag, foreign_tag)

        with org_scope(org_a):
            assert services.contact_tag_names(
                organization_id=org_a.pk,
                contact=contact,
            ) == ["Own"]
            assert services.deal_tag_names(
                organization_id=org_a.pk,
                deal=deal,
            ) == ["Own"]

    def test_deal_owner_name_hides_non_members(
        self, org_a, org_a_admin, org_b_admin
    ) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            stage = _stage(org_a)
            deal = services.create_deal(
                organization=org_a,
                title="Owned Deal",
                contact=contact,
                stage=stage,
                owner=org_a_admin,
            )

            assert services.deal_owner_name(organization_id=org_a.pk, deal=deal) == str(
                org_a_admin
            )

            deal.owner = org_b_admin
            assert services.deal_owner_name(organization_id=org_a.pk, deal=deal) == ""

            deal.owner = org_a_admin
            deal.owner_is_member = False
            assert services.deal_owner_name(organization_id=org_a.pk, deal=deal) == ""

    def test_is_foreign_org_related_and_same_org_tags(self, org_a, org_b) -> None:
        with org_scope(org_a):
            own_tag = services.create_tag(organization=org_a, name="Own")
        with org_scope(org_b):
            foreign_tag = services.create_tag(organization=org_b, name="Foreign")

        assert (
            services.is_foreign_org_related(
                related_obj=own_tag,
                organization_id=org_a.pk,
            )
            is False
        )
        assert (
            services.is_foreign_org_related(
                related_obj=foreign_tag,
                organization_id=org_a.pk,
            )
            is True
        )
        assert (
            services.is_foreign_org_related(
                related_obj=foreign_tag,
                organization_id=None,
            )
            is False
        )
        assert services.same_org_tags(
            organization_id=org_a.pk,
            tags=[own_tag, foreign_tag],
        ) == [own_tag]


@pytest.mark.django_db
class TestCRMBulkDealServices:
    """The moved bulk deal transitions stay organization-scoped."""

    def test_update_deal_stages_scopes_to_the_organization(self, org_a, org_b) -> None:
        with org_scope(org_a):
            company_a = _company(org_a)
            contact_a = _contact(org_a, company_a)
            stage_a = _stage(org_a)
            target_stage = services.create_stage(
                organization=org_a, name="Negotiation", order=2
            )
            deal_a = _deal(org_a, contact_a, stage_a)
        with org_scope(org_b):
            company_b = _company(org_b, name="Foreign")
            contact_b = _contact(org_b, company_b)
            stage_b = _stage(org_b)
            deal_b = _deal(org_b, contact_b, stage_b)

        with org_scope(org_a):
            updated = services.update_deal_stages(
                organization=org_a,
                deal_ids=[deal_a.pk, deal_b.pk],
                stage=target_stage,
            )

            assert updated == 1
            deal_a.refresh_from_db()
            assert deal_a.stage == target_stage

        with org_scope(org_b):
            deal_b.refresh_from_db()
            assert deal_b.stage == stage_b

    def test_mark_deals_won_uses_the_same_org_terminal_stage(self, org_a) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            open_stage = _stage(org_a)
            won_stage = Stage.objects.create(
                name="Deal Signed",
                order=9,
                terminal_semantic=Stage.TerminalSemantic.WON,
                organization=org_a,
            )
            deal = _deal(org_a, contact, open_stage)

            updated = services.mark_deals_won(
                organization=org_a,
                deal_ids=[deal.pk],
            )

            assert updated == 1
            deal.refresh_from_db()
            assert deal.stage == won_stage
            assert deal.probability == 100

    def test_stale_deal_edit_keeps_a_terminal_move(self, org_a) -> None:
        """A stale title edit keeps the terminal stage and its probability."""
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            open_stage = _stage(org_a)
            won_stage = Stage.objects.create(
                name="Deal Signed",
                order=9,
                terminal_semantic=Stage.TerminalSemantic.WON,
                organization=org_a,
            )
            deal = _deal(org_a, contact, open_stage)

            assert (
                services.mark_deals_won(
                    organization=org_a,
                    deal_ids=[deal.pk],
                )
                == 1
            )

            updated = services.update_deal(
                organization=org_a,
                deal=deal,
                title="Renamed",
                stage=open_stage,
                probability=50,
            )

            stored = Deal.all_objects.get(pk=deal.pk)
            assert stored.title == "Renamed"
            assert stored.stage == won_stage
            assert stored.probability == 100
            assert updated.stage == won_stage
            assert updated.probability == 100

    def test_changed_transition_after_a_bulk_move_is_a_conflict(self, org_a) -> None:
        """A stage/probability edit refuses when the stored transition moved."""
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            open_stage = _stage(org_a)
            next_stage = _stage(org_a, name="Negotiation", order=2)
            won_stage = Stage.objects.create(
                name="Deal Signed",
                order=9,
                terminal_semantic=Stage.TerminalSemantic.WON,
                organization=org_a,
            )
            deal = _deal(org_a, contact, open_stage)

            assert (
                services.mark_deals_won(
                    organization=org_a,
                    deal_ids=[deal.pk],
                )
                == 1
            )

            with pytest.raises(
                CrmConflictError, match="changed since it was loaded"
            ) as refused:
                services.update_deal(
                    organization=org_a,
                    deal=deal,
                    title="Renamed",
                    stage=next_stage,
                    probability=90,
                )

            assert refused.value.status_code == 409
            stored = Deal.all_objects.get(pk=deal.pk)
            assert stored.title == "Deal"
            assert stored.stage == won_stage
            assert stored.probability == 100

    def test_mark_deals_lost_uses_the_same_org_terminal_stage(self, org_a) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            open_stage = _stage(org_a)
            lost_stage = Stage.objects.create(
                name="No Decision",
                order=10,
                terminal_semantic=Stage.TerminalSemantic.LOST,
                organization=org_a,
            )
            deal = _deal(org_a, contact, open_stage)

            updated = services.mark_deals_lost(
                organization=org_a,
                deal_ids=[deal.pk],
            )

            assert updated == 1
            deal.refresh_from_db()
            assert deal.stage == lost_stage
            assert deal.probability == 0

    def test_mark_deals_won_without_a_target_stage_is_a_noop(self, org_a) -> None:
        with org_scope(org_a):
            company = _company(org_a)
            contact = _contact(org_a, company)
            open_stage = _stage(org_a)
            deal = _deal(org_a, contact, open_stage)

            updated = services.mark_deals_won(
                organization=org_a,
                deal_ids=[deal.pk],
            )

            assert updated == 0
            deal.refresh_from_db()
            assert deal.stage == open_stage
