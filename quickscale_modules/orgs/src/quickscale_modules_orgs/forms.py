"""Forms for the QuickScale organizations module management views."""

from __future__ import annotations

from typing import Any, cast

from django import forms
from django.utils.text import slugify

from . import services
from .models import (
    OrgRole,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
)


def _as_form_validation_error(
    error: services.OrgsValidationError,
) -> forms.ValidationError:
    """Return a form-level error carrying the service's field messages."""
    if set(error.errors) == {"non_field_errors"}:
        return forms.ValidationError(error.first_message(fallback="Invalid input."))
    return forms.ValidationError(error.errors)


class OrgCreateForm(forms.Form):
    """Create a new organization from a single display name input."""

    EXISTING_ORGANIZATION_ERROR = services.EXISTING_ORGANIZATION_ERROR
    UNAVAILABLE_ACCOUNT_ERROR = services.UNAVAILABLE_ACCOUNT_ERROR

    name = forms.CharField(max_length=255)

    def clean_name(self) -> str:
        """Validate and normalize the submitted organization name."""

        name = cast(str, self.cleaned_data["name"]).strip()
        if not name:
            raise forms.ValidationError("This field is required.")
        if not slugify(name):
            raise forms.ValidationError(
                "Enter a name that contains at least one letter or number."
            )
        return name

    def save(self, *, user: Any) -> Organization:
        """Persist the organization through the module service.

        ``OrgCreateForm.save`` stays the shared creation boundary; the service
        owns the locked transaction, the slug candidates, and the owner row.
        """

        name = cast(str, self.cleaned_data["name"])
        try:
            return services.create_organization(name=name, user=user)
        except services.OrgsValidationError as error:
            raise _as_form_validation_error(error) from error


class OrgSettingsForm(forms.ModelForm):
    """Update an organization's display name and slug."""

    class Meta:
        model = Organization
        fields = ["name", "slug"]

    def clean_name(self) -> str:
        """Normalize the submitted organization name."""

        name = cast(str, self.cleaned_data["name"]).strip()
        if not name:
            raise forms.ValidationError("This field is required.")
        return name

    def clean_slug(self) -> str:
        """Normalize the submitted slug and enforce uniqueness."""

        slug = cast(str, self.cleaned_data["slug"])
        try:
            return services.normalize_unique_slug(
                slug,
                exclude_org=self.instance,
            )
        except services.OrgsValidationError as error:
            raise forms.ValidationError(
                error.first_message(fallback="This slug is already in use.")
            ) from error

    def save(self, commit: bool = True) -> Organization:
        """Persist the validated settings through the module service."""
        if not commit:
            return super().save(commit=False)
        return services.update_organization_settings(
            organization=self.instance,
            name=cast(str, self.cleaned_data["name"]),
            slug=cast(str, self.cleaned_data["slug"]),
        )


class InviteForm(forms.Form):
    """Create a pending organization invitation with deterministic validation.

    Beyond the duplicate checks, the organization's active pending-invitation
    count is capped by ``QUICKSCALE_ORGS_PENDING_INVITATION_LIMIT``; the cap
    is enforced under the organization's row lock by the module service, so two
    concurrent sends cannot both pass it.
    """

    email = forms.EmailField()
    role = forms.ChoiceField(choices=OrgRole.choices)

    def __init__(
        self,
        *args: Any,
        organization: Organization,
        invited_by: Any,
        owner_like: bool,
        **kwargs: Any,
    ) -> None:
        self.organization = organization
        self.invited_by = invited_by
        super().__init__(*args, **kwargs)
        role_field = cast(forms.ChoiceField, self.fields["role"])
        role_field.choices = self.available_role_choices(owner_like=owner_like)
        self.initial.setdefault("role", OrgRole.MEMBER)

    @staticmethod
    def available_role_choices(*, owner_like: bool) -> list[tuple[str, str]]:
        """Return inviteable roles while keeping owner assignment out of the UI."""

        return [
            (str(value), str(label))
            for value, label in RoleChangeForm.available_role_choices(
                owner_like=owner_like
            )
            if value != OrgRole.OWNER
        ]

    def clean_email(self) -> str:
        """Reject current members and active duplicate invitations deterministically."""

        email = services.normalize_email(self.cleaned_data["email"])
        error_message = services.invitation_email_error(
            organization=self.organization,
            email=email,
        )
        if error_message is not None:
            raise forms.ValidationError(error_message)

        return email

    def clean_role(self) -> str:
        """Reject unsupported owner invitations even for tampered submissions."""

        role = cast(str, self.cleaned_data["role"])
        if role == OrgRole.OWNER:
            raise forms.ValidationError(
                "Ownership transfer is not available until a transfer flow exists."
            )
        return role

    def save(self) -> OrganizationInvitation:
        """Persist a normalized pending invitation for the target organization.

        The service owns the locked duplicate recheck, the pending cap, and the
        write transaction, so a concurrent pair of sends cannot both pass
        either guard.
        """

        try:
            return services.create_invitation(
                organization=self.organization,
                email=cast(str, self.cleaned_data["email"]),
                role=cast(str, self.cleaned_data["role"]),
                invited_by=self.invited_by,
            )
        except services.OrgsValidationError as error:
            raise _as_form_validation_error(error) from error


class RoleChangeForm(forms.Form):
    """Change an existing member's role while enforcing ownership guardrails."""

    role = forms.ChoiceField(choices=OrgRole.choices)

    def __init__(
        self,
        *args: Any,
        target_membership: OrganizationMembership,
        acting_membership: OrganizationMembership | None,
        acting_user_is_superuser: bool = False,
        **kwargs: Any,
    ) -> None:
        self.target_membership = target_membership
        self.acting_membership = acting_membership
        self.acting_user_is_superuser = acting_user_is_superuser
        self.owner_like = services.owner_like(
            membership=acting_membership,
            is_operator=acting_user_is_superuser,
        )
        super().__init__(*args, **kwargs)
        role_field = cast(forms.ChoiceField, self.fields["role"])
        role_field.choices = self.available_role_choices(owner_like=self.owner_like)
        self.initial.setdefault("role", target_membership.role)

    @staticmethod
    def available_role_choices(*, owner_like: bool) -> list[tuple[str, str]]:
        """Return the role options visible to the acting user."""

        if owner_like:
            return [(str(value), str(label)) for value, label in OrgRole.choices]
        return [
            (str(value), str(label))
            for value, label in OrgRole.choices
            if value != OrgRole.OWNER
        ]

    def clean_role(self) -> str:
        """Validate the role change through the module service."""

        role = cast(str, self.cleaned_data["role"])
        error = services.role_change_error(
            target_membership=self.target_membership,
            acting_membership=self.acting_membership,
            acting_user_is_superuser=self.acting_user_is_superuser,
            role=role,
        )
        if error is not None:
            raise forms.ValidationError(error)
        return role

    def save(self) -> OrganizationMembership:
        """Persist the validated role change through the module service."""
        try:
            return services.change_member_role(
                organization=self.target_membership.organization,
                membership=self.target_membership,
                role=cast(str, self.cleaned_data["role"]),
                acting_membership=self.acting_membership,
                acting_user_is_superuser=self.acting_user_is_superuser,
            )
        except services.OrgsValidationError as error:
            raise _as_form_validation_error(error) from error
