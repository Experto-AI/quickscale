"""DRF serializers for CRM module models.

Serializers validate input, call one of the module's service functions, and
render the result.  The CRM writes, tenant-boundary rules, and organization-
scoped read helpers live in ``services.py``.
"""

from typing import Any

from rest_framework import serializers

from quickscale_modules_orgs.models import Organization

from . import services
from .models import Company, Contact, ContactNote, Deal, DealNote, Stage, Tag


def _request_org(serializer: serializers.Serializer) -> Organization | None:
    """Return the current organization for validation, or None without a request.

    Flat-route contract: resolves ``request.org`` (set by
    ``TenantMiddleware``).  No personal-org fallback is performed — callers
    must ensure ``request.org`` is set before invoking the serializer.
    Raises ``ValidationError`` when a request has no org context.
    """
    request = serializer.context.get("request")
    if request is None:
        return None

    organization = getattr(request, "org", None)
    if organization is not None:
        return organization

    raise serializers.ValidationError(
        "Organization context is required for this route.",
        code="org_required",
    )


def _require_request_org(serializer: serializers.Serializer) -> Organization:
    """Return the current organization for a write, refusing a missing context."""
    organization = _request_org(serializer)
    if organization is None:
        raise serializers.ValidationError(
            "Organization context is required for this route.",
            code="org_required",
        )
    return organization


def _read_org(serializer: serializers.Serializer) -> Organization | None:
    """Return the active organization for read scoping, or None without one."""
    request = serializer.context.get("request")
    if request is None:
        return None
    return getattr(request, "org", None)


def _update_org(serializer: serializers.Serializer, instance: Any) -> Organization:
    """Return the request organization for an update, or the instance's own org.

    Direct serializer use without a request keeps the legacy behavior: the
    row's own organization is the only organization the update can write.
    """
    organization = _request_org(serializer)
    if organization is not None:
        return organization
    return getattr(instance, "organization")


def _org_id(organization: Organization | None) -> Any:
    """Return an organization ID for a service call, or None without one."""
    return organization.id if organization is not None else None


class TagSerializer(serializers.ModelSerializer):
    """Serializer for Tag model"""

    class Meta:
        model = Tag
        fields = ["id", "name", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_name(self, value: str) -> str:
        """Reject duplicate tag names within the same org bucket.

        Updates check the instance's organization; creates use the active
        request organization.  The duplicate query itself lives in the
        module's service layer.
        """
        if self.instance is not None:
            organization_id = self.instance.organization_id
            exclude_id = self.instance.pk
        else:
            organization_id = _org_id(_request_org(self))
            exclude_id = None
        if organization_id is not None and services.tag_name_conflicts(
            organization_id=organization_id,
            name=value,
            exclude_id=exclude_id,
        ):
            raise serializers.ValidationError(
                "A tag with this name already exists.",
                code="unique",
            )
        return value

    def create(self, validated_data: dict[str, Any]) -> Tag:
        """Create the tag through the module's service layer."""
        return services.create_tag(
            organization=_require_request_org(self),
            name=validated_data["name"],
        )

    def update(self, instance: Tag, validated_data: dict[str, Any]) -> Tag:
        """Update the tag through the module's service layer."""
        return services.update_tag(
            organization=_update_org(self, instance),
            tag=instance,
            **validated_data,
        )


class CompanySerializer(serializers.ModelSerializer):
    """Serializer for Company model"""

    contact_count = serializers.SerializerMethodField()

    class Meta:
        model = Company
        fields = [
            "id",
            "name",
            "industry",
            "website",
            "contact_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_contact_count(self, obj: Company) -> int:
        """Return the number of contacts for this company, scoped to active org."""
        return services.company_contact_count(
            organization_id=_org_id(_read_org(self)),
            company=obj,
        )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Fail closed on org-scoped routes without org context."""
        _request_org(self)
        return attrs

    def create(self, validated_data: dict[str, Any]) -> Company:
        """Create the company through the module's service layer."""
        return services.create_company(
            organization=_require_request_org(self),
            **validated_data,
        )

    def update(self, instance: Company, validated_data: dict[str, Any]) -> Company:
        """Update the company through the module's service layer."""
        return services.update_company(
            organization=_update_org(self, instance),
            company=instance,
            **validated_data,
        )


class ContactNoteSerializer(serializers.ModelSerializer):
    """Serializer for ContactNote model"""

    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ContactNote
        fields = [
            "id",
            "contact",
            "created_by",
            "created_by_name",
            "text",
            "created_at",
        ]
        read_only_fields = ["id", "created_by", "created_at"]

    def get_created_by_name(self, obj: ContactNote) -> str:
        """Return the name of the user who created the note"""
        if obj.created_by:
            return str(obj.created_by)
        return ""

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Reject foreign-org parent contact on all create routes."""
        organization = _request_org(self)
        if organization is None:
            return attrs
        errors = services.note_parent_errors(
            organization_id=organization.id,
            parent=attrs.get("contact"),
            field="contact",
        )
        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def create(self, validated_data: dict[str, Any]) -> ContactNote:
        """Create the note through the module's service layer."""
        organization = _require_request_org(self)
        return services.create_contact_note(
            organization=organization,
            contact=validated_data["contact"],
            text=validated_data["text"],
            created_by=self.context["request"].user,
        )

    def update(
        self, instance: ContactNote, validated_data: dict[str, Any]
    ) -> ContactNote:
        """Update the note through the module's service layer."""
        return services.update_contact_note(
            organization=_update_org(self, instance),
            contact_note=instance,
            **validated_data,
        )


class ContactListSerializer(serializers.ModelSerializer):
    """Serializer for Contact list view (minimal fields)"""

    company_name = serializers.SerializerMethodField()
    tag_names = serializers.SerializerMethodField()

    class Meta:
        model = Contact
        fields = [
            "id",
            "first_name",
            "last_name",
            "full_name",
            "email",
            "phone",
            "title",
            "status",
            "company",
            "company_name",
            "tag_names",
            "last_contacted_at",
            "created_at",
        ]
        read_only_fields = ["id", "full_name", "created_at"]

    def get_company_name(self, obj: Contact) -> str:
        """Return the company name, omitting foreign-org companies on org-scoped routes.

        On org-scoped SaaS routes, if the contact's company belongs to a
        different organization, an empty string is returned to prevent
        leaking foreign-org metadata.  On solo routes, the company name
        is always returned.
        """
        company = obj.company
        if services.is_foreign_org_related(
            related_obj=company,
            organization_id=_org_id(_read_org(self)),
        ):
            return ""
        return company.name if company else ""

    def get_tag_names(self, obj: Contact) -> list[str]:
        """Return same-org tag names, using the prefetched cache when present."""
        return services.contact_tag_names(
            organization_id=_org_id(_read_org(self)),
            contact=obj,
        )


class ContactDetailSerializer(serializers.ModelSerializer):
    """Serializer for Contact detail view (full fields with nested data)"""

    company = CompanySerializer(read_only=True)
    company_id = serializers.PrimaryKeyRelatedField(
        queryset=Company.all_objects.all(),
        source="company",
        write_only=True,
    )
    tags = TagSerializer(many=True, read_only=True)
    tag_ids = serializers.PrimaryKeyRelatedField(
        queryset=Tag.all_objects.all(),
        source="tags",
        many=True,
        write_only=True,
        required=False,
    )
    notes = ContactNoteSerializer(many=True, read_only=True)
    deal_count = serializers.SerializerMethodField()

    class Meta:
        model = Contact
        fields = [
            "id",
            "first_name",
            "last_name",
            "full_name",
            "email",
            "phone",
            "title",
            "status",
            "last_contacted_at",
            "company",
            "company_id",
            "tags",
            "tag_ids",
            "notes",
            "deal_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "full_name", "created_at", "updated_at"]

    def get_deal_count(self, obj: Contact) -> int:
        """Return the number of deals for this contact, scoped to active org."""
        return services.contact_deal_count(
            organization_id=_org_id(_read_org(self)),
            contact=obj,
        )

    def to_representation(self, instance: Contact) -> dict[str, Any]:
        """Omit foreign-org related objects on org-scoped reads.

        On org-scoped SaaS routes, the nested ``company`` is set to ``None``
        and ``tags`` are filtered to only include same-org tags when the
        related objects belong to a different organization.  Solo routes
        preserve legacy unscoped behavior.
        """
        data = super().to_representation(instance)
        organization = _read_org(self)
        if organization is not None:
            if services.is_foreign_org_related(
                related_obj=instance.company,
                organization_id=organization.id,
            ):
                data["company"] = None
            data["tags"] = TagSerializer(
                services.same_org_tags(
                    organization_id=organization.id,
                    tags=instance.tags.all(),
                ),
                many=True,
            ).data
        return data

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Reject foreign-org related IDs on all create and update routes.

        When creating or updating, the related company and tags must belong
        to the same organization. Foreign-org references are rejected.  The
        active organization is resolved from ``request.org`` (set by
        middleware). No personal-org fallback is performed.
        """
        organization = _request_org(self)
        if organization is None:
            return attrs
        errors = services.contact_relation_errors(
            organization_id=organization.id,
            company=attrs.get("company"),
            tags=attrs.get("tags", ()),
        )
        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def create(self, validated_data: dict[str, Any]) -> Contact:
        """Create the contact through the module's service layer."""
        organization = _require_request_org(self)
        tags = validated_data.pop("tags", ())
        return services.create_contact(
            organization=organization,
            tags=tags,
            **validated_data,
        )

    def update(self, instance: Contact, validated_data: dict[str, Any]) -> Contact:
        """Update the contact through the module's service layer."""
        return services.update_contact(
            organization=_update_org(self, instance),
            contact=instance,
            **validated_data,
        )


class StageSerializer(serializers.ModelSerializer):
    """Serializer for Stage model"""

    deal_count = serializers.SerializerMethodField()

    class Meta:
        model = Stage
        fields = ["id", "name", "order", "deal_count"]
        read_only_fields = ["id"]

    def get_deal_count(self, obj: Stage) -> int:
        """Return the number of deals in this stage, scoped to the active org."""
        return services.stage_deal_count(
            organization_id=_org_id(_read_org(self)),
            stage=obj,
        )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Fail closed on org-scoped routes without org context."""
        _request_org(self)
        return attrs

    def create(self, validated_data: dict[str, Any]) -> Stage:
        """Create the stage through the module's service layer."""
        return services.create_stage(
            organization=_require_request_org(self),
            **validated_data,
        )

    def update(self, instance: Stage, validated_data: dict[str, Any]) -> Stage:
        """Update the stage through the module's service layer."""
        return services.update_stage(
            organization=_update_org(self, instance),
            stage=instance,
            **validated_data,
        )


class DealNoteSerializer(serializers.ModelSerializer):
    """Serializer for DealNote model"""

    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = DealNote
        fields = ["id", "deal", "created_by", "created_by_name", "text", "created_at"]
        read_only_fields = ["id", "created_by", "created_at"]

    def get_created_by_name(self, obj: DealNote) -> str:
        """Return the name of the user who created the note"""
        if obj.created_by:
            return str(obj.created_by)
        return ""

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Reject foreign-org parent deal on all create routes."""
        organization = _request_org(self)
        if organization is None:
            return attrs
        errors = services.note_parent_errors(
            organization_id=organization.id,
            parent=attrs.get("deal"),
            field="deal",
        )
        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def create(self, validated_data: dict[str, Any]) -> DealNote:
        """Create the note through the module's service layer."""
        organization = _require_request_org(self)
        return services.create_deal_note(
            organization=organization,
            deal=validated_data["deal"],
            text=validated_data["text"],
            created_by=self.context["request"].user,
        )

    def update(self, instance: DealNote, validated_data: dict[str, Any]) -> DealNote:
        """Update the note through the module's service layer."""
        return services.update_deal_note(
            organization=_update_org(self, instance),
            deal_note=instance,
            **validated_data,
        )


class DealListSerializer(serializers.ModelSerializer):
    """Serializer for Deal list view (minimal fields)"""

    contact_name = serializers.SerializerMethodField()
    company_name = serializers.SerializerMethodField()
    stage_name = serializers.SerializerMethodField()
    owner_name = serializers.SerializerMethodField()
    tag_names = serializers.SerializerMethodField()

    class Meta:
        model = Deal
        fields = [
            "id",
            "title",
            "contact",
            "contact_name",
            "company_name",
            "amount",
            "stage",
            "stage_name",
            "expected_close_date",
            "probability",
            "owner",
            "owner_name",
            "tag_names",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def get_contact_name(self, obj: Deal) -> str:
        """Return the contact name, omitting foreign-org contacts on org-scoped routes."""
        contact = obj.contact
        if services.is_foreign_org_related(
            related_obj=contact,
            organization_id=_org_id(_read_org(self)),
        ):
            return ""
        return contact.full_name if contact else ""

    def get_company_name(self, obj: Deal) -> str:
        """Return the company name, omitting foreign-org companies on org-scoped routes."""
        contact = obj.contact
        if contact is None:
            return ""
        company = contact.company
        if services.is_foreign_org_related(
            related_obj=company,
            organization_id=_org_id(_read_org(self)),
        ):
            return ""
        return company.name if company else ""

    def get_stage_name(self, obj: Deal) -> str:
        """Return the stage name, omitting foreign-org stages on org-scoped routes."""
        stage = obj.stage
        if services.is_foreign_org_related(
            related_obj=stage,
            organization_id=_org_id(_read_org(self)),
        ):
            return ""
        return stage.name if stage else ""

    def get_owner_name(self, obj: Deal) -> str:
        """Return the owner name, omitting owners outside the active organization."""
        return services.deal_owner_name(
            organization_id=_org_id(_read_org(self)),
            deal=obj,
        )

    def get_tag_names(self, obj: Deal) -> list[str]:
        """Return same-org tag names, using the prefetched cache when present."""
        return services.deal_tag_names(
            organization_id=_org_id(_read_org(self)),
            deal=obj,
        )


class DealDetailSerializer(serializers.ModelSerializer):
    """Serializer for Deal detail view (full fields with nested data)"""

    contact = ContactListSerializer(read_only=True)
    contact_id = serializers.PrimaryKeyRelatedField(
        queryset=Contact.all_objects.all(),
        source="contact",
        write_only=True,
    )
    stage = StageSerializer(read_only=True)
    stage_id = serializers.PrimaryKeyRelatedField(
        queryset=Stage.all_objects.all(),
        source="stage",
        write_only=True,
    )
    tags = TagSerializer(many=True, read_only=True)
    tag_ids = serializers.PrimaryKeyRelatedField(
        queryset=Tag.all_objects.all(),
        source="tags",
        many=True,
        write_only=True,
        required=False,
    )
    notes = DealNoteSerializer(many=True, read_only=True)

    class Meta:
        model = Deal
        fields = [
            "id",
            "title",
            "contact",
            "contact_id",
            "amount",
            "stage",
            "stage_id",
            "expected_close_date",
            "probability",
            "owner",
            "tags",
            "tag_ids",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def to_representation(self, instance: Deal) -> dict[str, Any]:
        """Omit foreign-org related objects on org-scoped reads.

        On org-scoped SaaS routes, the nested ``contact``, ``stage``, and
        ``tags`` are filtered to prevent leaking foreign-org metadata.
        Solo routes preserve legacy unscoped behavior.
        """
        data = super().to_representation(instance)
        organization = _read_org(self)
        if organization is not None:
            if services.is_foreign_org_related(
                related_obj=instance.contact,
                organization_id=organization.id,
            ):
                data["contact"] = None
            if services.is_foreign_org_related(
                related_obj=instance.stage,
                organization_id=organization.id,
            ):
                data["stage"] = None
            data["tags"] = TagSerializer(
                services.same_org_tags(
                    organization_id=organization.id,
                    tags=instance.tags.all(),
                ),
                many=True,
            ).data
        return data

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Reject foreign-org related IDs on all create and update routes.

        When creating or updating, the related contact, stage, owner, and tags
        must belong to the same organization. Foreign-org references are
        rejected. A submitted owner must be a current member of the active
        organization. The active organization is resolved from ``request.org``
        (set by middleware). No personal-org fallback is performed.
        """
        organization = _request_org(self)
        if organization is None:
            return attrs
        errors = services.deal_relation_errors(
            organization_id=organization.id,
            contact=attrs.get("contact"),
            stage=attrs.get("stage"),
            owner=attrs.get("owner"),
            tags=attrs.get("tags", ()),
        )
        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def create(self, validated_data: dict[str, Any]) -> Deal:
        """Create the deal through the module's service layer."""
        organization = _require_request_org(self)
        tags = validated_data.pop("tags", ())
        return services.create_deal(
            organization=organization,
            tags=tags,
            **validated_data,
        )

    def update(self, instance: Deal, validated_data: dict[str, Any]) -> Deal:
        """Update the deal through the module's service layer."""
        return services.update_deal(
            organization=_update_org(self, instance),
            deal=instance,
            **validated_data,
        )


class BulkUpdateStageSerializer(serializers.Serializer):
    """Serializer for bulk stage update action"""

    deal_ids = serializers.ListField(
        child=serializers.IntegerField(),
        min_length=1,
    )
    stage_id = serializers.PrimaryKeyRelatedField(queryset=Stage.all_objects.all())

    def validate_stage_id(self, value: Stage) -> Stage:
        """Reject non-owned stages.

        Flat-route contract: the target stage must belong to the
        active organization resolved from ``request.org`` (set by
        middleware).  No personal-org fallback is performed.
        """
        organization = _request_org(self)
        if organization is None:
            return value

        errors = services.deal_relation_errors(
            organization_id=organization.id,
            stage=value,
        )
        if errors:
            raise serializers.ValidationError(
                errors["stage_id"],
                code="foreign_org",
            )
        return value


class BulkMarkSerializer(serializers.Serializer):
    """Serializer for bulk mark as won/lost action"""

    deal_ids = serializers.ListField(
        child=serializers.IntegerField(),
        min_length=1,
    )
