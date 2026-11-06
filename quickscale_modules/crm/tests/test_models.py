"""Unit tests for CRM module models"""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest import mock

import pytest
from django.db import IntegrityError

from quickscale_modules_crm.models import (
    Company,
    Contact,
    ContactNote,
    Deal,
    DealNote,
    Stage,
    Tag,
)
from quickscale_modules_orgs.current_org import org_scope


@pytest.mark.django_db
class TestTagModel:
    """Tests for Tag model"""

    def test_create_tag(self, org_a):
        """Test creating a tag"""
        with org_scope(org_a):
            tag = Tag.all_objects.create(name="VIP", organization=org_a)
        assert tag.name == "VIP"
        assert str(tag) == "VIP"
        assert tag.created_at is not None

    def test_tag_unique_name(self, org_a):
        """Test that tag names are unique within the same owner bucket."""
        from django.db import transaction

        # Successful setup inside org_scope.
        with org_scope(org_a):
            Tag.all_objects.create(name="VIP", organization=org_a)

        # Expected failing write inside nested transaction.atomic()
        # savepoint so the outer scope remains usable.
        with pytest.raises(IntegrityError):
            with org_scope(org_a):
                with transaction.atomic():
                    Tag.all_objects.create(name="VIP", organization=org_a)

    def test_tag_unique_name_field_is_no_longer_field_level_unique(self):
        """Tag.name is no longer field-level unique; uniqueness is via constraint."""
        field = Tag._meta.get_field("name")
        assert field.unique is False

    def test_tag_owner_bucket_constraint_exists(self):
        """Tag keeps the per-organization constraint and no NULL-owner bucket."""
        constraint_names = [c.name for c in Tag._meta.constraints]
        assert "quickscale_crm_tag_name_organization_unique" in constraint_names
        assert "quickscale_crm_tag_name_null_unique" not in constraint_names

    def test_tag_same_name_different_orgs_allowed(self, org_a, org_b):
        """Same tag name is allowed across different organizations."""
        with org_scope(org_a):
            tag_a = Tag.all_objects.create(name="VIP", organization=org_a)
        with org_scope(org_b):
            tag_b = Tag.all_objects.create(name="VIP", organization=org_b)
        assert tag_a.pk != tag_b.pk

    def test_tag_duplicate_name_same_org_blocked(self, org_a):
        """Duplicate tag name within the same org is blocked at DB level."""
        from django.db import transaction

        with org_scope(org_a):
            Tag.all_objects.create(name="VIP", organization=org_a)

        with pytest.raises(IntegrityError):
            with org_scope(org_a):
                with transaction.atomic():
                    Tag.all_objects.create(name="VIP", organization=org_a)


@pytest.mark.django_db
class TestCompanyModel:
    """Tests for Company model"""

    def test_create_company(self, org_a):
        """Test creating a company"""
        with org_scope(org_a):
            company = Company.all_objects.create(
                name="Acme Corp",
                industry="Technology",
                website="https://acme.com",
                organization=org_a,
            )
        assert company.name == "Acme Corp"
        assert company.industry == "Technology"
        assert str(company) == "Acme Corp"

    def test_company_contacts_relationship(self, company, contact):
        """Test company has contacts"""
        assert contact in company.contacts.all()
        assert company.contacts.count() == 1


@pytest.mark.django_db
class TestContactModel:
    """Tests for Contact model"""

    def test_create_contact(self, company):
        """Test creating a contact"""
        with org_scope(company.organization):
            contact = Contact.all_objects.create(
                first_name="Jane",
                last_name="Smith",
                email="jane@example.com",
                phone="+1234567890",
                company=company,
                organization=company.organization,
            )
        assert contact.full_name == "Jane Smith"
        assert str(contact) == "Jane Smith"

    def test_contact_default_status(self, company):
        """Test contact default status is 'new'"""
        with org_scope(company.organization):
            contact = Contact.all_objects.create(
                first_name="Test",
                last_name="User",
                email="test@example.com",
                company=company,
                organization=company.organization,
            )
        assert contact.status == "new"

    def test_contact_tags(self, contact, tag):
        """Test contact can have tags"""
        contact.tags.add(tag)
        assert tag in contact.tags.all()
        assert contact in tag.contacts.all()


@pytest.mark.django_db
class TestStageModel:
    """Tests for Stage model"""

    def test_create_stage(self, org_a):
        """Test creating a stage"""
        with org_scope(org_a):
            stage = Stage.all_objects.create(
                name="Negotiation", order=2, organization=org_a
            )
        assert stage.name == "Negotiation"
        assert stage.order == 2
        assert str(stage) == "Negotiation"

    def test_stage_ordering(self, org_a):
        """Test stages are ordered by order field"""
        Stage.all_objects.filter(organization=org_a).delete()
        with org_scope(org_a):
            stage3 = Stage.all_objects.create(name="C", order=3, organization=org_a)
            stage1 = Stage.all_objects.create(name="A", order=1, organization=org_a)
            stage2 = Stage.all_objects.create(name="B", order=2, organization=org_a)
            stages = list(Stage.all_objects.filter(organization=org_a))
        assert stages == [stage1, stage2, stage3]

    def test_stage_terminal_semantic_defaults_to_null_and_stays_hidden(self, org_a):
        """Stage terminal semantics should stay nullable and non-editable by default."""
        with org_scope(org_a):
            stage = Stage.all_objects.create(
                name="Qualified", order=2, organization=org_a
            )
        field = Stage._meta.get_field("terminal_semantic")

        assert stage.terminal_semantic is None
        assert field.null is True
        assert field.blank is True
        assert field.editable is False
        assert field.unique is False
        assert list(field.choices) == Stage.TerminalSemantic.choices

    def test_stage_terminal_semantic_must_be_unique_when_present(self, org_a):
        """Only one stage per terminal semantic should be allowed per org."""
        from django.db import transaction

        Stage.all_objects.filter(organization=org_a).delete()

        with org_scope(org_a):
            Stage.all_objects.create(
                name="Closed-Won",
                order=3,
                terminal_semantic=Stage.TerminalSemantic.WON,
                organization=org_a,
            )
            Stage.all_objects.create(name="Negotiation", order=2, organization=org_a)

        with pytest.raises(IntegrityError):
            with org_scope(org_a):
                with transaction.atomic():
                    Stage.all_objects.create(
                        name="Deal Signed",
                        order=9,
                        terminal_semantic=Stage.TerminalSemantic.WON,
                        organization=org_a,
                    )

    def test_stage_terminal_semantic_constraints_exist(self):
        """Stage keeps the per-organization constraint and no NULL-owner bucket."""
        constraint_names = [c.name for c in Stage._meta.constraints]
        assert (
            "quickscale_crm_stage_terminal_semantic_organization_unique"
            in constraint_names
        )
        assert (
            "quickscale_crm_stage_terminal_semantic_null_unique" not in constraint_names
        )

    def test_stage_same_terminal_semantic_different_orgs_allowed(self, org_a, org_b):
        """Same terminal semantic is allowed across different organizations."""
        Stage.all_objects.filter(organization=org_a).delete()
        Stage.all_objects.filter(organization=org_b).delete()

        with org_scope(org_a):
            stage_a = Stage.all_objects.create(
                name="Closed-Won",
                order=3,
                terminal_semantic=Stage.TerminalSemantic.WON,
                organization=org_a,
            )
        with org_scope(org_b):
            stage_b = Stage.all_objects.create(
                name="Deal Signed",
                order=9,
                terminal_semantic=Stage.TerminalSemantic.WON,
                organization=org_b,
            )
        assert stage_a.pk != stage_b.pk


@pytest.mark.django_db
class TestDealModel:
    """Tests for Deal model"""

    def test_create_deal(self, contact, stage, user):
        """Test creating a deal"""
        with org_scope(contact.organization):
            deal = Deal.all_objects.create(
                title="Enterprise Deal",
                contact=contact,
                amount=Decimal("50000.00"),
                stage=stage,
                probability=75,
                owner=user,
                organization=contact.organization,
            )
        assert deal.title == "Enterprise Deal"
        assert deal.amount == Decimal("50000.00")
        assert str(deal) == "Enterprise Deal"

    def test_deal_company_property(self, deal, company):
        """Test deal company property returns contact's company"""
        assert deal.company == company

    def test_deal_default_probability(self, contact, stage):
        """Test deal default probability is 50"""
        with org_scope(contact.organization):
            deal = Deal.all_objects.create(
                title="Test Deal",
                contact=contact,
                stage=stage,
                organization=contact.organization,
            )
        assert deal.probability == 50

    def test_deal_tags(self, deal, tag):
        """Test deal can have tags"""
        deal.tags.add(tag)
        assert tag in deal.tags.all()
        assert deal in tag.deals.all()


@pytest.mark.django_db
class TestContactNoteModel:
    """Tests for ContactNote model"""

    def test_create_contact_note(self, contact, user):
        """Test creating a contact note"""
        with org_scope(contact.organization):
            note = ContactNote.objects.create(
                contact=contact,
                created_by=user,
                text="Discussed pricing",
                organization=contact.organization,
            )
        assert note.text == "Discussed pricing"
        assert note.contact == contact
        assert note.created_by == user
        assert note.organization_id == contact.organization_id

    def test_contact_notes_relationship(self, contact_note, contact):
        """Test contact has notes"""
        assert contact_note in contact.notes.all()

    def test_contact_note_advances_recency_monotonically(self, contact, user):
        """A first note sets recency and a later note advances it."""
        earlier = datetime(2026, 1, 1, 12, 0, tzinfo=dt_timezone.utc)
        later = earlier + timedelta(hours=1)

        with org_scope(contact.organization):
            assert contact.last_contacted_at is None
            with mock.patch("django.utils.timezone.now", return_value=earlier):
                ContactNote.objects.create(
                    contact=contact,
                    created_by=user,
                    text="First note",
                    organization=contact.organization,
                )
            contact.refresh_from_db()
            assert contact.last_contacted_at == earlier

            with mock.patch("django.utils.timezone.now", return_value=later):
                ContactNote.objects.create(
                    contact=contact,
                    created_by=user,
                    text="Second note",
                    organization=contact.organization,
                )
            contact.refresh_from_db()

        assert contact.last_contacted_at == later

    def test_interleaved_earlier_note_does_not_regress_recency(self, contact, user):
        """A delayed earlier note leaves a newer note's recency in place.

        Replays A(t1) → B(t2) → delayed A: the newer note is created while the
        earlier note is between its insert and its contact-timestamp update, so
        the earlier note's conditional update must not overwrite t2 with t1.
        """
        earlier = datetime(2026, 1, 1, 12, 0, tzinfo=dt_timezone.utc)
        later = earlier + timedelta(hours=1)
        real_filter = Contact.all_objects.filter
        injected: list[bool] = []

        def _interleave_newer_note(*args, **kwargs):
            if not injected:
                injected.append(True)
                with mock.patch("django.utils.timezone.now", return_value=later):
                    ContactNote.all_objects.create(
                        contact=contact,
                        created_by=user,
                        text="Later note",
                        organization=contact.organization,
                    )
            return real_filter(*args, **kwargs)

        with org_scope(contact.organization):
            with mock.patch("django.utils.timezone.now", return_value=earlier):
                with mock.patch.object(
                    Contact.all_objects, "filter", side_effect=_interleave_newer_note
                ):
                    older_note = ContactNote.all_objects.create(
                        contact=contact,
                        created_by=user,
                        text="Earlier note",
                        organization=contact.organization,
                    )

            assert injected == [True]
            assert older_note.created_at == earlier
            contact.refresh_from_db()

        assert contact.last_contacted_at == later

    def test_editing_contact_note_leaves_recency_unchanged(self, contact_note, contact):
        """Editing an existing note does not touch the contact's recency."""
        newer = datetime(2026, 2, 1, 12, 0, tzinfo=dt_timezone.utc)

        with org_scope(contact.organization):
            Contact.all_objects.filter(pk=contact.pk).update(last_contacted_at=newer)
            contact_note.text = "Updated text"
            contact_note.save(update_fields=["text"])
            contact.refresh_from_db()
            contact_note.refresh_from_db()

        assert contact.last_contacted_at == newer
        assert contact_note.text == "Updated text"


@pytest.mark.django_db
class TestDealNoteModel:
    """Tests for DealNote model"""

    def test_create_deal_note(self, deal, user):
        """Test creating a deal note"""
        with org_scope(deal.organization):
            note = DealNote.objects.create(
                deal=deal,
                created_by=user,
                text="Follow up required",
                organization=deal.organization,
            )
        assert note.text == "Follow up required"
        assert note.deal == deal
        assert note.created_by == user
        assert note.organization_id == deal.organization_id

    def test_deal_notes_relationship(self, deal_note, deal):
        """Test deal has notes"""
        assert deal_note in deal.notes.all()
