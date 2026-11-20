"""Core organization models for the QuickScale organizations module."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from .managers import OrganizationManager, TenantManager
from .tenancy import tenant_org_fk


class OrgRole(models.TextChoices):
    """Role choices for organization membership and invitations."""

    VIEWER = "viewer", "Viewer"
    MEMBER = "member", "Member"
    ADMIN = "admin", "Admin"
    OWNER = "owner", "Owner"


INVITABLE_ORG_ROLE_CHOICES = tuple(
    (role.value, str(role.label)) for role in OrgRole if role != OrgRole.OWNER
)


class Organization(models.Model):
    """An organization that owns tenant-scoped resources.

    Control-plane model: the tenant definition table itself is not
    tenant-scoped.
    """

    tenant_excluded = "Control-plane model: tenant definition table, not tenant-scoped."

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=150, unique=True)
    is_personal = models.BooleanField(default=False)
    is_system = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = OrganizationManager()

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["is_system"],
                condition=models.Q(is_system=True),
                name="quickscale_orgs_organization_is_system_unique",
            ),
        ]

    def clean(self) -> None:
        """Validate reserved singleton invariants for the System org."""
        super().clean()
        from ._constants import RESERVED_ORG_SLUGS, SYSTEM_ORG_SLUG

        errors: dict[str, str] = {}

        # is_system must not be null.
        if self.is_system is None:
            errors["is_system"] = "is_system must not be null."

        # The module's URL space owns /orgs/api/ and /orgs/new/.
        if self.slug in RESERVED_ORG_SLUGS:
            errors["slug"] = (
                f"The slug '{self.slug}' is reserved for the module's URL space."
            )

        # slug="__system__" implies is_system=True.
        if self.slug == SYSTEM_ORG_SLUG and self.is_system is not True:
            errors["slug"] = (
                f"The slug '{SYSTEM_ORG_SLUG}' is reserved for the System org."
            )

        # is_system=True implies slug="__system__".
        if self.is_system is True and self.slug != SYSTEM_ORG_SLUG:
            errors["is_system"] = (
                f"A system organization must use the reserved slug '{SYSTEM_ORG_SLUG}'."
            )

        # is_system=True implies is_personal=False.
        if self.is_system is True and self.is_personal is True:
            errors["is_personal"] = (
                "The System org must not be a personal organization."
            )

        if errors:
            raise ValidationError(errors)

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class OrganizationMembership(models.Model):
    """A user's membership and role within an organization.

    Control-plane model: membership tracks the user-org relationship;
    it is not tenant-scoped data.
    """

    tenant_excluded = (
        "Control-plane model: membership tracks the user-org "
        "relationship; it is not tenant-scoped data."
    )

    LAST_OWNER_DEMOTION_MESSAGE = "You cannot demote the last owner."
    LAST_OWNER_REMOVAL_MESSAGE = "You cannot remove the last owner."
    OWNER_MUTATION_MESSAGE = "Only an owner can change or remove another owner."

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quickscale_orgs_organization_memberships",
    )
    organization = models.ForeignKey(
        "quickscale_orgs.Organization",
        on_delete=models.CASCADE,
        related_name="quickscale_orgs_memberships",
    )
    role = models.CharField(
        max_length=20,
        choices=OrgRole.choices,
        default=OrgRole.MEMBER,
    )
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="quickscale_orgs_invited_organization_memberships",
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    if TYPE_CHECKING:
        # FK attname; unset until the organization is assigned.
        organization_id: uuid.UUID | None

        # Django's choices accessor for ``role``.
        def get_role_display(self) -> str: ...

    class Meta:
        ordering = ["organization_id", "user_id"]
        constraints = [
            models.UniqueConstraint(
                fields=("user", "organization"),
                name="quickscale_orgs_organizationmembership_user_organization_unique",
            ),
        ]

    @classmethod
    def _has_other_owner(
        cls,
        *,
        organization_id: uuid.UUID | None,
        exclude_pk: int | None,
    ) -> bool:
        if organization_id is None:
            return False

        return (
            cls.objects.filter(
                organization_id=organization_id,
                role=OrgRole.OWNER,
            )
            .exclude(pk=exclude_pk)
            .exists()
        )

    @classmethod
    def is_last_owner_with_members(
        cls,
        *,
        user: Any,
        organization: Organization,
    ) -> bool:
        """Return True if *user* is the sole owner of *organization* and
        *organization* has other members beyond *user*.

        When True, the user cannot be removed (via membership deletion,
        account deletion, or demotion below owner) without stranding
        the other members ownerless.

        This is the canonical last-owner check, consolidating the
        semantics that were previously duplicated across
        ``AccountDeleteView._get_blocking_orgs_for_deletion``,
        ``MemberListView``, and ``OrgApiMemberRemoveView``.
        """
        if not cls.objects.filter(
            user=user,
            organization=organization,
            role=OrgRole.OWNER,
        ).exists():
            return False

        other_owners_exist = (
            cls.objects.filter(
                organization=organization,
                role=OrgRole.OWNER,
            )
            .exclude(user=user)
            .exists()
        )
        if other_owners_exist:
            return False

        other_members_exist = (
            cls.objects.filter(
                organization=organization,
            )
            .exclude(user=user)
            .exists()
        )

        return other_members_exist

    def _persisted_owner_state(
        self,
        *,
        for_update: bool = False,
    ) -> tuple[uuid.UUID | None, str | None]:
        if self.pk is None:
            return None, None

        queryset = type(self).objects.all()
        if for_update:
            queryset = queryset.select_for_update()

        state = (
            queryset.filter(pk=self.pk)
            .values(
                "organization_id",
                "role",
            )
            .first()
        )
        if state is None:
            return None, None

        return state["organization_id"], state["role"]

    def _validate_last_owner_invariant(
        self,
        *,
        previous_organization_id: uuid.UUID | None,
        previous_role: str | None,
    ) -> None:
        if previous_role != OrgRole.OWNER:
            return

        if (
            self.organization_id == previous_organization_id
            and self.role == OrgRole.OWNER
        ):
            return

        if not type(self)._has_other_owner(
            organization_id=previous_organization_id,
            exclude_pk=self.pk,
        ):
            raise ValidationError({"role": self.LAST_OWNER_DEMOTION_MESSAGE})

    def save(self, *args: Any, **kwargs: Any) -> None:
        with transaction.atomic():
            # 1. Lock org rows FIRST (normalized lock order — prevents
            #    deadlock with AccountDeleteView which locks org rows
            #    before user.delete() cascades to memberships).
            lock_ids: set[uuid.UUID] = set()
            if self.organization_id is not None:
                lock_ids.add(self.organization_id)
            if self.pk is not None:
                previous_organization_id, _ = self._persisted_owner_state(
                    for_update=False,
                )
                if previous_organization_id is not None:
                    lock_ids.add(previous_organization_id)
            if lock_ids:
                list(
                    Organization.objects.select_for_update()
                    .filter(pk__in=lock_ids)
                    .order_by("pk")
                )

            # 2. Lock membership row and read authoritative state.
            previous_organization_id, previous_role = self._persisted_owner_state(
                for_update=True,
            )

            # 3. If the persisted org differs from what we locked, lock it.
            if (
                previous_organization_id is not None
                and previous_organization_id not in lock_ids
            ):
                Organization.objects.select_for_update().get(
                    pk=previous_organization_id,
                )

            self._validate_last_owner_invariant(
                previous_organization_id=previous_organization_id,
                previous_role=previous_role,
            )
            super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        with transaction.atomic():
            # 1. Lock org rows FIRST (normalized lock order — prevents
            #    deadlock with AccountDeleteView which locks org rows
            #    before user.delete() cascades to memberships).
            initial_org_id: uuid.UUID | None = self.organization_id
            if initial_org_id is not None:
                Organization.objects.select_for_update().get(pk=initial_org_id)

            # 2. Lock membership row and read authoritative persisted state.
            persisted_organization_id, persisted_role = self._persisted_owner_state(
                for_update=True,
            )
            organization_id = (
                persisted_organization_id
                if persisted_organization_id is not None
                else initial_org_id
            )

            # 3. If the persisted org differs and wasn't locked in step 1,
            #    lock it now.
            if organization_id is not None and organization_id != initial_org_id:
                Organization.objects.select_for_update().get(pk=organization_id)

            org: Organization | None = None
            if organization_id is not None:
                org = Organization.objects.get(pk=organization_id)

            if (
                persisted_role == OrgRole.OWNER
                and org is not None
                and type(self).is_last_owner_with_members(
                    user=self.user,
                    organization=org,
                )
            ):
                raise ValidationError(self.LAST_OWNER_REMOVAL_MESSAGE)

            return super().delete(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.user} @ {self.organization} ({self.get_role_display()})"


class OrganizationInvitation(models.Model):
    """An invitation for a user to join an organization.

    Control-plane model: pending invitations are tenancy-infrastructure
    records, not tenant-scoped data.
    """

    tenant_excluded = (
        "Control-plane model: pending invitations are tenancy-infrastructure records."
    )

    INVALID_OWNER_ROLE_MESSAGE = (
        "Owner invitations are not supported because ownership transfer is not "
        "implemented."
    )
    DUPLICATE_ACTIVE_INVITATION_MESSAGE = "This email already has a pending invitation."

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "quickscale_orgs.Organization",
        on_delete=models.CASCADE,
        related_name="quickscale_orgs_invitations",
    )
    email = models.EmailField()
    role = models.CharField(
        max_length=20,
        choices=OrgRole.choices,
        default=OrgRole.MEMBER,
    )
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quickscale_orgs_sent_organization_invitations",
    )
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)

    if TYPE_CHECKING:
        # FK attname; unset until the organization is assigned.
        organization_id: uuid.UUID | None

    class Meta:
        ordering = ["email"]

    @classmethod
    def supported_role_choices(
        cls,
        *,
        include_unsupported_owner: bool = False,
    ) -> tuple[tuple[str, str], ...]:
        """Return admin-safe invitation role choices."""

        if not include_unsupported_owner:
            return INVITABLE_ORG_ROLE_CHOICES
        return INVITABLE_ORG_ROLE_CHOICES + (
            (OrgRole.OWNER, f"{OrgRole.OWNER.label} (unsupported)"),
        )

    @staticmethod
    def normalize_email(value: str) -> str:
        """Return the canonical persisted email representation."""

        return str(value).strip().lower()

    def _has_active_duplicate(self, *, now: datetime) -> bool:
        if (
            self.organization_id is None
            or not self.email
            or self.accepted_at is not None
            or self.expires_at <= now
        ):
            return False

        return (
            type(self)
            .objects.filter(
                organization_id=self.organization_id,
                email__iexact=self.email,
                accepted_at__isnull=True,
                expires_at__gt=now,
            )
            .exclude(pk=self.pk)
            .exists()
        )

    def clean(self) -> None:
        super().clean()
        if self.email:
            self.email = self.normalize_email(self.email)

        errors: dict[str, str] = {}
        if self.role == OrgRole.OWNER:
            errors["role"] = self.INVALID_OWNER_ROLE_MESSAGE

        if self._has_active_duplicate(now=timezone.now()):
            errors["email"] = self.DUPLICATE_ACTIVE_INVITATION_MESSAGE

        if errors:
            raise ValidationError(errors)

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.email:
            self.email = self.normalize_email(self.email)
        with transaction.atomic():
            if self.organization_id is not None:
                Organization.objects.select_for_update().get(pk=self.organization_id)
            self.full_clean()
            super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.email} -> {self.organization}"


class OrganizationTombstone(models.Model):
    """Record of a purged (permanently deleted) organization.

    This is the authoritative rerun guard: when an organization no longer
    exists in the live ``Organization`` table, a matching row here means
    the purge already happened.  Re-runs return no-op success instead of
    erroring.

    The payload stays minimal per CR-PR-only the deleted org's
    UUID, the purge timestamp, and strictly necessary operator metadata.
    Slug and name are explicitly excluded.

    Control-plane model: purge-tracking records are tenancy-infrastructure,
    not tenant-owned data.
    """

    tenant_excluded = (
        "Control-plane model: purge-tracking records are "
        "tenancy-infrastructure, not tenant-owned data."
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization_id = models.UUIDField(
        unique=True,
        verbose_name="purged organization UUID",
        help_text="The UUID of the purged organization (not a FK — the org row is gone).",
    )
    purged_at = models.DateTimeField(auto_now_add=True)
    purged_by_user_id = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="purged by user ID",
        help_text="Operator identifier who triggered the purge, if known.",
    )
    reason = models.TextField(
        blank=True,
        default="",
        help_text="Optional human-readable reason for the purge.",
    )

    class Meta:
        ordering = ["-purged_at"]

    def __str__(self) -> str:
        return f"Tombstone for org {self.organization_id} (purged {self.purged_at:%Y-%m-%d %H:%M:%S})"


class OrganizationPurgeHistory(models.Model):
    """Durable database record of one completed organization purge.

    Written in the same transaction as the purge and excluded from every DR
    database dump so a restore never overwrites it.  The row carries the
    organization identity, the purge ID the purge command records, and the purge
    completion time recovery points are compared with.  ``effects_completed_at``
    records when the purge's deferred file deletion completed; it stays null
    while the effects are outstanding, so a media sync cannot treat a capture
    between the purge and the retry as free of purged objects.  The organization
    reference is a plain UUID, not a foreign key, because the organization row
    is gone.

    ``replay_pending`` is set on the known rows and on one reserved
    restore-level row (the nil organization UUID) immediately before a database
    restore replaces the database and cleared only after every recorded purge
    is re-applied.  The reserved row exists even when no purge row is known, so
    a purge first discovered after ``pg_restore`` still has a durable pending
    state.  A restore that stops in between leaves the marker set, and the orgs
    system check blocks a deploy until a retry clears it.

    Control-plane model: purge-history records are tenancy-infrastructure, not
    tenant-owned data.
    """

    tenant_excluded = (
        "Control-plane model: purge-history records are tenancy-infrastructure, "
        "not tenant-owned data."
    )

    purge_id = models.UUIDField(
        unique=True,
        editable=False,
        verbose_name="purge ID",
        help_text="The purge-authority intent ID this completed purge recorded.",
    )
    organization_id = models.UUIDField(
        unique=True,
        verbose_name="purged organization UUID",
        help_text="The UUID of the purged organization (not a FK — the org row is gone).",
    )
    completed_at = models.DateTimeField(
        help_text="When the purge's database transaction completed.",
    )
    effects_completed_at = models.DateTimeField(
        blank=True,
        null=True,
        help_text="When the purge's deferred file effects completed; null while unproven.",
    )
    replay_pending = models.BooleanField(
        default=False,
        help_text=(
            "Set before pg_restore and cleared after the recorded purges are "
            "re-applied; a set value blocks deploy until a retry clears it."
        ),
    )

    class Meta:
        ordering = ["-completed_at"]

    def __str__(self) -> str:
        return (
            f"Purge {self.purge_id} for org {self.organization_id} "
            f"({self.completed_at:%Y-%m-%d %H:%M:%S})"
        )


class OrganizationRestoreAttempt(models.Model):
    """Additive evidence for one destructive restore attempt.

    The DR engine records one row before ``pg_restore`` and updates it when a
    later step fails.  A target-database commit probe identifies whether the
    archive's single transaction committed; the outcome is the evidence an
    operator's reconciliation action reads.  The table is excluded from every
    DR dump so ``pg_restore`` never replaces it, and the rows form the retry
    chain for the current marker: a later attempt never erases an earlier
    unresolved one; a fully successful retry records a finished ``committed`` or
    ``unknown`` attempt ``superseded``, and the marker clearer removes the
    completing and resolved rows.

    Control-plane model: restore-attempt evidence is DR infrastructure, not
    tenant-owned data.
    """

    tenant_excluded = (
        "Control-plane model: restore-attempt evidence is DR infrastructure, "
        "not tenant-owned data."
    )

    attempt_id = models.UUIDField(primary_key=True, editable=False)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(blank=True, null=True)
    source = models.CharField(max_length=512, blank=True, default="")
    target_database = models.CharField(max_length=255, blank=True, default="")
    cross_database = models.BooleanField(default=False)
    forward = models.BooleanField(default=False)
    probe_supported = models.BooleanField(default=False)
    probe_name = models.CharField(max_length=255, blank=True, default="")
    outcome = models.CharField(max_length=32, blank=True, default="")
    detail = models.TextField(blank=True, default="")
    probe_found = models.BooleanField(blank=True, null=True)
    legacy_marker = models.BooleanField(default=False)
    history = models.JSONField(blank=True, default=list)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self) -> str:
        return f"Restore attempt {self.attempt_id} ({self.outcome or 'unknown'})"


#: One constant per value ``OrganizationRestoreAttempt.outcome`` can hold.  The
#: column stays a plain ``CharField`` until the migration release, so these are
#: the only owner of the vocabulary and every writer derives from them.
RESTORE_ATTEMPT_OUTCOME_PREPARING = "preparing"
RESTORE_ATTEMPT_OUTCOME_STARTED = "started"
RESTORE_ATTEMPT_OUTCOME_ROLLED_BACK = "rolled_back"
RESTORE_ATTEMPT_OUTCOME_COMMITTED = "committed"
RESTORE_ATTEMPT_OUTCOME_UNKNOWN = "unknown"
RESTORE_ATTEMPT_OUTCOME_NOT_STARTED = "not_started"
RESTORE_ATTEMPT_OUTCOME_COMPLETED = "completed"
RESTORE_ATTEMPT_OUTCOME_SUPERSEDED = "superseded"

#: Every value ``OrganizationRestoreAttempt.outcome`` can hold.
RESTORE_ATTEMPT_OUTCOMES: frozenset[str] = frozenset(
    {
        RESTORE_ATTEMPT_OUTCOME_PREPARING,
        RESTORE_ATTEMPT_OUTCOME_STARTED,
        RESTORE_ATTEMPT_OUTCOME_ROLLED_BACK,
        RESTORE_ATTEMPT_OUTCOME_COMMITTED,
        RESTORE_ATTEMPT_OUTCOME_UNKNOWN,
        RESTORE_ATTEMPT_OUTCOME_NOT_STARTED,
        RESTORE_ATTEMPT_OUTCOME_COMPLETED,
        RESTORE_ATTEMPT_OUTCOME_SUPERSEDED,
    }
)

#: Outcomes that discharge an earlier attempt's recovery obligation.
#: ``superseded`` is historical evidence: the completing restore proved its own
#: replay under the lease and the earlier attempt finished as ``committed`` or
#: ``unknown`` before it.
#: ``committed``, ``unknown``, ``preparing`` and ``started`` stay unresolved
#: until a restore supersedes them or an operator proves the rollback.
RESOLVED_RESTORE_ATTEMPT_OUTCOMES: frozenset[str] = frozenset(
    {
        RESTORE_ATTEMPT_OUTCOME_ROLLED_BACK,
        RESTORE_ATTEMPT_OUTCOME_COMPLETED,
        RESTORE_ATTEMPT_OUTCOME_NOT_STARTED,
        RESTORE_ATTEMPT_OUTCOME_SUPERSEDED,
    }
)

#: Outcomes a later evidence writer must never overwrite.  A finisher that
#: arrives after another restore completed or superseded this attempt loses
#: the write at the database boundary instead of reviving the obligation.
TERMINAL_RESTORE_ATTEMPT_OUTCOMES: frozenset[str] = frozenset(
    {
        RESTORE_ATTEMPT_OUTCOME_COMPLETED,
        RESTORE_ATTEMPT_OUTCOME_SUPERSEDED,
    }
)


class TenantModel(models.Model):
    """Abstract base for tenant-scoped models.

    Default manager (``objects``) auto-filters by the current organization
    context.  Use ``all_objects`` for unfiltered operator-style access.
    """

    organization = tenant_org_fk(
        related_name="%(app_label)s_%(class)s_set",
    )

    objects = TenantManager()
    all_objects = TenantManager(super_scope=True)

    class Meta:
        abstract = True
        base_manager_name = "all_objects"


def _normalized_update_fields(
    update_fields: set[str] | list[str] | tuple[str, ...] | None,
) -> set[str] | None:
    """Return the caller's ``update_fields`` as a mutable set, or ``None``."""
    return None if update_fields is None else set(update_fields)


def _previous_publication_row(
    instance: Any, update_fields: set[str] | None
) -> dict[str, Any] | None:
    """Return the stored slug and publication timestamp for an existing row."""
    if instance.pk is None:
        return None
    if not (
        update_fields is None or "slug" in update_fields or not instance.ever_published
    ):
        return None
    return (
        type(instance)
        .all_objects.filter(pk=instance.pk)
        .values("slug", "published_at")
        .first()
    )


def _append_previous_slug(
    instance: Any, previous_slug: str | None, update_fields: set[str] | None
) -> None:
    """Keep the stored slug in ``slug_history`` when the slug is being written.

    A partial save that does not write ``slug`` must not record the in-memory
    slug of an unsaved title as a history entry.
    """
    if update_fields is not None and "slug" not in update_fields:
        return
    if not previous_slug or previous_slug == instance.slug:
        return
    history = list(instance.slug_history or [])
    if previous_slug in history:
        return
    history.append(previous_slug)
    instance.slug_history = history
    if update_fields is not None:
        update_fields.add("slug_history")


def _apply_publication_markers(
    instance: Any,
    previous_published_at: datetime | None,
    update_fields: set[str] | None,
    published_value: str,
) -> None:
    """Set the first-publish timestamp and the durable publication marker."""
    if instance.status == published_value:
        if not instance.published_at:
            instance.published_at = timezone.now()
            if update_fields is not None:
                update_fields.add("published_at")
        if not instance.ever_published:
            instance.ever_published = True
            if update_fields is not None:
                update_fields.add("ever_published")

    # A pre-marker row carries its publication timestamp but not the marker.
    if not instance.ever_published and (
        instance.published_at is not None or previous_published_at is not None
    ):
        instance.ever_published = True
        if update_fields is not None:
            update_fields.add("ever_published")


def prepare_publication_state(
    instance: Any,
    update_fields: set[str] | list[str] | tuple[str, ...] | None,
    *,
    published_value: str,
) -> set[str] | None:
    """Apply shared slug-history and publication bookkeeping before a save.

    Tenant content models (blog posts, listings) keep every previous slug for
    a permanent redirect and record the first publish once.  The instance must
    expose ``pk``, ``slug``, ``slug_history``, ``status``, ``published_at``,
    ``ever_published``, and an ``all_objects`` manager.  Returns the normalized
    ``update_fields`` set, or ``None`` when the caller did not pass one.
    """
    normalized = _normalized_update_fields(update_fields)
    previous = _previous_publication_row(instance, normalized)
    previous_slug = previous["slug"] if previous else None
    previous_published_at = previous["published_at"] if previous else None
    _append_previous_slug(instance, previous_slug, normalized)
    _apply_publication_markers(
        instance, previous_published_at, normalized, published_value
    )
    return normalized
