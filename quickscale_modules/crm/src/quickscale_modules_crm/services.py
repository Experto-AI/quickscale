"""CRM module service layer.

Every CRM write, the organization-scoped rules behind the API's validation and
display fields, and the bulk deal transitions live here.  API views and
serializers validate input, call one of these functions, and render its
result.

The tenant-local default pipeline-stage bootstrap is implemented in the
private ``_bootstrap`` module and re-exported here, so existing callers keep
the same surface.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from quickscale_modules_crm.exceptions import CrmConflictError, CrmError
from quickscale_modules_crm.models import (
    Company,
    Contact,
    ContactNote,
    Deal,
    DealNote,
    Stage,
    Tag,
)
from quickscale_modules_orgs.models import Organization, OrganizationMembership

from ._bootstrap import DEFAULT_STAGE_BLUEPRINT, ensure_org_default_stages


def is_enabled() -> bool:
    """Return whether the module is enabled by ``QS_CRM_ENABLED``.

    Rule 4: the question a caller asks before using an optional module;
    rule 3: the declared setting is read directly, with no default.
    """
    enabled: bool = settings.QS_CRM_ENABLED
    return enabled


__all__ = [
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

_TERMINAL_STAGE_DEFAULTS: dict[str, tuple[str, int]] = {
    Stage.TerminalSemantic.WON: ("Closed-Won", 3),
    Stage.TerminalSemantic.LOST: ("Closed-Lost", 4),
}

_TAG_WRITE_FIELDS = frozenset({"name"})

_COMPANY_WRITE_FIELDS = frozenset({"name", "industry", "website"})

_CONTACT_WRITE_FIELDS = frozenset(
    {
        "first_name",
        "last_name",
        "email",
        "phone",
        "title",
        "status",
        "last_contacted_at",
        "company",
    }
)

_STAGE_WRITE_FIELDS = frozenset({"name", "order"})

_DEAL_WRITE_FIELDS = frozenset(
    {
        "title",
        "contact",
        "amount",
        "stage",
        "expected_close_date",
        "probability",
        "owner",
    }
)

_TRANSITION_WRITE_FIELDS = frozenset({"stage", "probability"})

_CONTACT_NOTE_WRITE_FIELDS = frozenset({"contact", "text"})

_DEAL_NOTE_WRITE_FIELDS = frozenset({"deal", "text"})

_DUPLICATE_TAG_MESSAGE = "A tag with this name already exists."


def _organization_id(instance: Any) -> Any:
    """Return a tenant model's organization ID from its tenant FK column."""
    return getattr(instance, "organization_id", None)


def _require_same_org(*, organization: Organization, instance: Any, label: str) -> None:
    """Refuse a primary or related object owned by another organization."""
    if instance is None:
        raise CrmError(f"The {label} is required.")
    if _organization_id(instance) != organization.pk:
        raise CrmError(f"The {label} does not belong to this organization.")


def _require_same_org_tags(*, organization: Organization, tags: Iterable[Tag]) -> None:
    """Refuse tag references owned by another organization."""
    if any(_organization_id(tag) != organization.pk for tag in tags):
        raise CrmError("One or more tags do not belong to this organization.")


def _require_org_member(*, organization: Organization, user: Any) -> None:
    """Refuse an owner who holds no membership in the organization."""
    if not OrganizationMembership.objects.filter(
        organization=organization,
        user=user,
    ).exists():
        raise CrmError("The specified owner is not a member of this organization.")


def _apply_changes(
    *, instance: Any, allowed: frozenset[str], changes: dict[str, Any]
) -> dict[str, Any]:
    """Apply a validated field mapping, refusing undeclared write fields.

    Returns only the submitted fields whose value differs from the instance's
    loaded value.  A full update resubmits every field, including the stage or
    probability the caller loaded before an intervening bulk move; a submitted
    value equal to the loaded one is not a change request, so the caller can
    persist exactly the returned subset.
    """
    unsupported = sorted(set(changes) - allowed)
    if unsupported:
        raise CrmError(f"Unsupported field(s): {', '.join(unsupported)}.")
    changed: dict[str, Any] = {}
    for field, value in changes.items():
        if getattr(instance, field) != value:
            changed[field] = value
        setattr(instance, field, value)
    return changed


def _save_changes(*, instance: Any, changes: dict[str, Any]) -> None:
    """Persist only the fields this write changed, plus ``updated_at``.

    Saving every column would write back values the caller loaded before a
    concurrent write — a stale ``last_contacted_at`` after a note, or a stale
    ``stage``/``probability`` after a bulk stage move.  ``updated_at`` is
    explicit because ``auto_now`` fields advance only when listed in
    ``update_fields``.
    """
    instance.save(update_fields=[*changes, "updated_at"])


def tag_name_conflicts(
    *, organization_id: int | str, name: str, exclude_id: int | None = None
) -> bool:
    """Return whether *name* is already used by another tag in the organization.

    Uses ``all_objects`` to bypass TenantManager auto-scoping so the check
    queries the full table, filtered explicitly by ``organization_id``.
    """
    queryset = Tag.all_objects.filter(name=name, organization_id=organization_id)
    if exclude_id is not None:
        queryset = queryset.exclude(pk=exclude_id)
    return queryset.exists()


def contact_relation_errors(
    *,
    organization_id: int | str,
    company: Company | None = None,
    tags: Iterable[Tag] = (),
) -> dict[str, str]:
    """Return the foreign-organization errors for a contact's related objects."""
    errors: dict[str, str] = {}
    if company is not None and _organization_id(company) != organization_id:
        errors["company_id"] = (
            "The specified company does not belong to this organization."
        )
    if any(_organization_id(tag) != organization_id for tag in tags):
        errors["tag_ids"] = (
            "One or more specified tags do not belong to this organization."
        )
    return errors


def deal_relation_errors(
    *,
    organization_id: int | str,
    contact: Contact | None = None,
    stage: Stage | None = None,
    owner: Any = None,
    tags: Iterable[Tag] = (),
) -> dict[str, str]:
    """Return the foreign-organization errors for a deal's related objects."""
    errors: dict[str, str] = {}
    if contact is not None and _organization_id(contact) != organization_id:
        errors["contact_id"] = (
            "The specified contact does not belong to this organization."
        )
    if stage is not None and _organization_id(stage) != organization_id:
        errors["stage_id"] = "The specified stage does not belong to this organization."
    if (
        owner is not None
        and not OrganizationMembership.objects.filter(
            organization_id=organization_id,
            user=owner,
        ).exists()
    ):
        errors["owner"] = "The specified owner is not a member of this organization."
    if any(_organization_id(tag) != organization_id for tag in tags):
        errors["tag_ids"] = (
            "One or more specified tags do not belong to this organization."
        )
    return errors


def note_parent_errors(
    *,
    organization_id: int | str,
    parent: Contact | Deal | None,
    field: str,
) -> dict[str, str]:
    """Return the foreign-organization error for a note's parent object."""
    if parent is not None and _organization_id(parent) != organization_id:
        return {field: f"The specified {field} does not belong to this organization."}
    return {}


def is_foreign_org_related(
    *, related_obj: Any, organization_id: int | str | None
) -> bool:
    """Return whether a related object belongs to a different organization.

    Returns ``False`` when organization_id is ``None`` (no active org context).
    A related row whose organization differs — or is missing, which the NOT
    NULL tenant FK forbids — is foreign.
    """
    if organization_id is None or related_obj is None:
        return False
    return getattr(related_obj, "organization_id", None) != organization_id


def same_org_tags(
    *, organization_id: int | str | None, tags: Iterable[Tag]
) -> list[Tag]:
    """Return the tags that belong to the active organization, in input order."""
    return [
        tag
        for tag in tags
        if not is_foreign_org_related(related_obj=tag, organization_id=organization_id)
    ]


def company_contact_count(
    *, organization_id: int | str | None, company: Company
) -> int:
    """Return an organization-scoped contact count for *company*.

    Consumes the same-org annotation supplied by the list queryset; direct
    serializer use falls back to one explicitly scoped query.
    """
    annotated = getattr(company, "contact_count", None)
    if annotated is not None:
        return int(annotated)
    contacts = Contact.all_objects.filter(company=company)
    if organization_id is not None:
        contacts = contacts.filter(organization_id=organization_id)
    return contacts.count()


def contact_deal_count(*, organization_id: int | str | None, contact: Contact) -> int:
    """Return an organization-scoped deal count for *contact*.

    Consumes the same-org annotation supplied by the detail queryset; direct
    serializer use falls back to one explicitly scoped query.
    """
    annotated = getattr(contact, "deal_count", None)
    if annotated is not None:
        return int(annotated)
    deals = Deal.all_objects.filter(contact=contact)
    if organization_id is not None:
        deals = deals.filter(organization_id=organization_id)
    return deals.count()


def stage_deal_count(*, organization_id: int | str | None, stage: Stage) -> int:
    """Return an organization-scoped deal count for *stage*.

    Consumes the same-org annotation supplied by the list queryset; direct
    serializer use falls back to one explicitly scoped query.
    """
    annotated = getattr(stage, "deal_count", None)
    if annotated is not None:
        return int(annotated)
    deals = Deal.all_objects.filter(stage=stage)
    if organization_id is not None:
        deals = deals.filter(organization_id=organization_id)
    return deals.count()


def _tag_names(
    *, organization_id: int | str | None, obj: Any, relation: str
) -> list[str]:
    """Return same-org tag names, consuming the prefetch cache when present."""
    prefetched = getattr(obj, "_prefetched_objects_cache", {}).get("tags")
    if prefetched is not None:
        tags = prefetched
    else:
        tags = Tag.all_objects.filter(**{relation: obj})
        if organization_id is not None:
            tags = tags.filter(organization_id=organization_id)
    return [
        tag.name
        for tag in tags
        if organization_id is None or _organization_id(tag) == organization_id
    ]


def contact_tag_names(
    *, organization_id: int | str | None, contact: Contact
) -> list[str]:
    """Return a contact's same-organization tag names."""
    return _tag_names(organization_id=organization_id, obj=contact, relation="contacts")


def deal_tag_names(*, organization_id: int | str | None, deal: Deal) -> list[str]:
    """Return a deal's same-organization tag names."""
    return _tag_names(organization_id=organization_id, obj=deal, relation="deals")


def deal_owner_name(*, organization_id: int | str | None, deal: Deal) -> str:
    """Return a deal's owner name, hidden when the owner is outside the org.

    A user is foreign when they hold no membership in the active organization.
    The deal row keeps the owner reference (its FK is nullable and history is
    preserved), but the name is never serialized to a caller outside that
    owner's organization.
    """
    owner = deal.owner
    if owner is None:
        return ""
    if organization_id is not None:
        is_member = getattr(deal, "owner_is_member", None)
        if is_member is None:
            is_member = OrganizationMembership.objects.filter(
                organization_id=organization_id,
                user=owner,
            ).exists()
        if not is_member:
            return ""
    return str(owner)


def create_tag(*, organization: Organization, name: str) -> Tag:
    """Create a tag stamped with *organization*, refusing a duplicate name."""
    if tag_name_conflicts(organization_id=organization.pk, name=name):
        raise CrmError(_DUPLICATE_TAG_MESSAGE)
    try:
        with transaction.atomic():
            return Tag.objects.create(name=name, organization=organization)
    except IntegrityError as exc:
        raise CrmError(_DUPLICATE_TAG_MESSAGE) from exc


def update_tag(*, organization: Organization, tag: Tag, **changes: Any) -> Tag:
    """Update a tag that belongs to *organization*, refusing a duplicate name."""
    _require_same_org(organization=organization, instance=tag, label="tag")
    name = changes.get("name")
    if name is not None and tag_name_conflicts(
        organization_id=_organization_id(tag),
        name=name,
        exclude_id=tag.pk,
    ):
        raise CrmError(_DUPLICATE_TAG_MESSAGE)
    _apply_changes(instance=tag, allowed=_TAG_WRITE_FIELDS, changes=changes)
    try:
        with transaction.atomic():
            tag.save()
    except IntegrityError as exc:
        raise CrmError(_DUPLICATE_TAG_MESSAGE) from exc
    return tag


def delete_record(*, organization: Organization, record: Any) -> None:
    """Delete a CRM record that belongs to *organization*.

    A referenced record is refused through the module's declared conflict
    error (a 409 through the shared handler) instead of leaking Django's
    protected-deletion exception to the caller.
    """
    _require_same_org(organization=organization, instance=record, label="record")
    try:
        record.delete()
    except ProtectedError as exc:
        raise CrmConflictError(
            "The record is still referenced and cannot be deleted."
        ) from exc


def create_company(
    *,
    organization: Organization,
    name: str,
    industry: str = "",
    website: str = "",
) -> Company:
    """Create a company stamped with *organization*."""
    return Company.objects.create(
        name=name,
        industry=industry,
        website=website,
        organization=organization,
    )


def update_company(
    *, organization: Organization, company: Company, **changes: Any
) -> Company:
    """Update a company that belongs to *organization*."""
    _require_same_org(organization=organization, instance=company, label="company")
    _apply_changes(instance=company, allowed=_COMPANY_WRITE_FIELDS, changes=changes)
    company.save()
    return company


def create_contact(
    *,
    organization: Organization,
    company: Company,
    first_name: str,
    last_name: str,
    email: str,
    phone: str = "",
    title: str = "",
    status: str = Contact.Status.NEW,
    last_contacted_at: Any = None,
    tags: Sequence[Tag] = (),
) -> Contact:
    """Create a contact stamped with *organization* and its related tags."""
    _require_same_org(organization=organization, instance=company, label="company")
    _require_same_org_tags(organization=organization, tags=tags)
    contact = Contact.objects.create(
        first_name=first_name,
        last_name=last_name,
        email=email,
        phone=phone,
        title=title,
        status=status,
        last_contacted_at=last_contacted_at,
        company=company,
        organization=organization,
    )
    if tags:
        contact.tags.set(tags)
    return contact


def update_contact(
    *, organization: Organization, contact: Contact, **changes: Any
) -> Contact:
    """Update a contact that belongs to *organization* and its related tags.

    Only submitted values that differ from the loaded row are written, and the
    row and its tags commit together, so a stale edit cannot revert a newer
    note's ``last_contacted_at`` or leave a saved row behind a failed tag
    write.
    """
    _require_same_org(organization=organization, instance=contact, label="contact")
    tags = changes.pop("tags", None)
    company = changes.get("company")
    if company is not None:
        _require_same_org(organization=organization, instance=company, label="company")
    if tags is not None:
        _require_same_org_tags(organization=organization, tags=tags)
    changed = _apply_changes(
        instance=contact, allowed=_CONTACT_WRITE_FIELDS, changes=changes
    )
    with transaction.atomic():
        _save_changes(instance=contact, changes=changed)
        if tags is not None:
            contact.tags.set(tags)
    if set(changes) - set(changed):
        contact.refresh_from_db()
    return contact


def create_stage(*, organization: Organization, name: str, order: int = 0) -> Stage:
    """Create a pipeline stage stamped with *organization*."""
    return Stage.objects.create(name=name, order=order, organization=organization)


def update_stage(*, organization: Organization, stage: Stage, **changes: Any) -> Stage:
    """Update a stage that belongs to *organization*."""
    _require_same_org(organization=organization, instance=stage, label="stage")
    _apply_changes(instance=stage, allowed=_STAGE_WRITE_FIELDS, changes=changes)
    stage.save()
    return stage


def create_deal(
    *,
    organization: Organization,
    title: str,
    contact: Contact,
    stage: Stage,
    amount: Any = None,
    expected_close_date: Any = None,
    probability: int = 50,
    owner: Any = None,
    tags: Sequence[Tag] = (),
) -> Deal:
    """Create a deal stamped with *organization* and its related objects."""
    _require_same_org(organization=organization, instance=contact, label="contact")
    _require_same_org(organization=organization, instance=stage, label="stage")
    if owner is not None:
        _require_org_member(organization=organization, user=owner)
    _require_same_org_tags(organization=organization, tags=tags)
    deal = Deal.objects.create(
        title=title,
        contact=contact,
        amount=amount,
        stage=stage,
        expected_close_date=expected_close_date,
        probability=probability,
        owner=owner,
        organization=organization,
    )
    if tags:
        deal.tags.set(tags)
    return deal


def update_deal(*, organization: Organization, deal: Deal, **changes: Any) -> Deal:
    """Update a deal that belongs to *organization* and its related objects.

    Only submitted values that differ from the loaded row are written, so a
    stale edit or a full update resubmitting its stale ``stage``/``probability``
    cannot revert a bulk move.  A submitted stage or probability change is a
    conditional update against the loaded transition: when the stored value
    moved first, the whole write is refused with the module's 409 conflict
    error and nothing is saved.  The row and its tags commit together, so a
    failed tag write leaves no saved row behind.
    """
    _require_same_org(organization=organization, instance=deal, label="deal")
    tags = changes.pop("tags", None)
    contact = changes.get("contact")
    if contact is not None:
        _require_same_org(organization=organization, instance=contact, label="contact")
    stage = changes.get("stage")
    if stage is not None:
        _require_same_org(organization=organization, instance=stage, label="stage")
    owner = changes.get("owner")
    if owner is not None:
        _require_org_member(organization=organization, user=owner)
    if tags is not None:
        _require_same_org_tags(organization=organization, tags=tags)
    expected_stage_id = getattr(deal, "stage_id")
    expected_probability = deal.probability
    changed = _apply_changes(instance=deal, allowed=_DEAL_WRITE_FIELDS, changes=changes)
    transition = {
        field: changed[field] for field in _TRANSITION_WRITE_FIELDS if field in changed
    }
    row_changes = {
        field: value
        for field, value in changed.items()
        if field not in _TRANSITION_WRITE_FIELDS
    }
    with transaction.atomic():
        if row_changes or not transition:
            _save_changes(instance=deal, changes=row_changes)
        if transition:
            moved = Deal.all_objects.filter(
                pk=deal.pk,
                organization_id=_organization_id(deal),
                stage_id=expected_stage_id,
                probability=expected_probability,
            ).update(**transition, updated_at=timezone.now())
            if moved != 1:
                raise CrmConflictError(
                    "The deal changed since it was loaded; reload and retry."
                )
        if tags is not None:
            deal.tags.set(tags)
    if transition or set(changes) - set(changed):
        deal.refresh_from_db()
    return deal


def create_contact_note(
    *,
    organization: Organization,
    contact: Contact,
    text: str,
    created_by: Any,
) -> ContactNote:
    """Create a contact note stamped with *organization* and its author."""
    _require_same_org(organization=organization, instance=contact, label="contact")
    return ContactNote.objects.create(
        contact=contact,
        created_by=created_by,
        text=text,
        organization=organization,
    )


def update_contact_note(
    *, organization: Organization, contact_note: ContactNote, **changes: Any
) -> ContactNote:
    """Update a contact note that belongs to *organization*."""
    _require_same_org(
        organization=organization, instance=contact_note, label="contact note"
    )
    contact = changes.get("contact")
    if contact is not None:
        _require_same_org(organization=organization, instance=contact, label="contact")
    _apply_changes(
        instance=contact_note,
        allowed=_CONTACT_NOTE_WRITE_FIELDS,
        changes=changes,
    )
    contact_note.save()
    return contact_note


def create_deal_note(
    *,
    organization: Organization,
    deal: Deal,
    text: str,
    created_by: Any,
) -> DealNote:
    """Create a deal note stamped with *organization* and its author."""
    _require_same_org(organization=organization, instance=deal, label="deal")
    return DealNote.objects.create(
        deal=deal,
        created_by=created_by,
        text=text,
        organization=organization,
    )


def update_deal_note(
    *, organization: Organization, deal_note: DealNote, **changes: Any
) -> DealNote:
    """Update a deal note that belongs to *organization*."""
    _require_same_org(organization=organization, instance=deal_note, label="deal note")
    deal = changes.get("deal")
    if deal is not None:
        _require_same_org(organization=organization, instance=deal, label="deal")
    _apply_changes(
        instance=deal_note,
        allowed=_DEAL_NOTE_WRITE_FIELDS,
        changes=changes,
    )
    deal_note.save()
    return deal_note


def _deal_queryset(*, organization: Organization, deal_ids: Sequence[int]) -> Any:
    """Return the same-org deal queryset for a bulk action."""
    return Deal.all_objects.filter(
        organization_id=organization.pk,
        id__in=deal_ids,
    )


def update_deal_stages(
    *, organization: Organization, deal_ids: Sequence[int], stage: Stage
) -> int:
    """Move the organization's deals in *deal_ids* to *stage*."""
    _require_same_org(organization=organization, instance=stage, label="stage")
    return _deal_queryset(organization=organization, deal_ids=deal_ids).update(
        stage=stage
    )


def _resolve_terminal_stage(
    *, terminal_semantic: str, organization_id: Any
) -> Stage | None:
    """Return the terminal stage for a semantic, scoped to the active org.

    Phase 2 post-0006 contract — strictly same-org resolution:
    1. Prefer a same-org row with a matching ``terminal_semantic``.
    2. Fall back to a same-org row with the canonical stage name.
    3. Return ``None`` (safe no-op) when no same-org target exists.
    No NULL-owned or foreign-org fallback is used.
    """
    terminal_stage = (
        Stage.objects.filter(
            organization_id=organization_id,
            terminal_semantic=terminal_semantic,
        )
        .order_by("order", "id")
        .first()
    )
    if terminal_stage is not None:
        return terminal_stage

    stage_name = _TERMINAL_STAGE_DEFAULTS[terminal_semantic][0]
    return (
        Stage.objects.filter(
            organization_id=organization_id,
            name=stage_name,
        )
        .order_by("order", "id")
        .first()
    )


def mark_deals_won(*, organization: Organization, deal_ids: Sequence[int]) -> int:
    """Move the organization's deals in *deal_ids* to the won terminal stage."""
    won_stage = _resolve_terminal_stage(
        terminal_semantic=Stage.TerminalSemantic.WON,
        organization_id=organization.pk,
    )
    if won_stage is None:
        return 0
    return _deal_queryset(organization=organization, deal_ids=deal_ids).update(
        stage=won_stage,
        probability=100,
    )


def mark_deals_lost(*, organization: Organization, deal_ids: Sequence[int]) -> int:
    """Move the organization's deals in *deal_ids* to the lost terminal stage."""
    lost_stage = _resolve_terminal_stage(
        terminal_semantic=Stage.TerminalSemantic.LOST,
        organization_id=organization.pk,
    )
    if lost_stage is None:
        return 0
    return _deal_queryset(organization=organization, deal_ids=deal_ids).update(
        stage=lost_stage,
        probability=0,
    )
