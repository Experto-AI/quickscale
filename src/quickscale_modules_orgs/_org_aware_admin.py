"""Shared org-aware admin surface for tenant modules.

blog and crm admins both need the same operator safeguards on top of
``TenantModelAdmin``: organization required on add, read-only on change, and
related FK/M2M selections constrained to the row's own organization.  The
factory and mixin below are the one copy of that behavior; modules import them
from the ``quickscale_modules_orgs.admin`` facade instead of each carrying a
private duplicate.
"""

from __future__ import annotations

from typing import Any

from django import forms
from django.core.exceptions import ValidationError


def make_same_org_validated_form(
    base_form_class: type[forms.ModelForm],
    org_related_fields: list[str],
) -> type[forms.ModelForm]:
    """Return a form subclass that validates same-org membership for related fields.

    The returned form's ``clean()`` checks that all FK and M2M values in
    ``org_related_fields`` belong to the same organization as the row's
    ``organization`` field (add forms) or the instance's current
    ``organization_id`` (change forms).  A related value without an
    organization is refused: tenant-scoped relations are NOT NULL.
    """

    class SameOrgValidatedForm(base_form_class):  # type: ignore[misc, valid-type]
        def clean(self) -> dict[str, Any]:
            cleaned_data = super().clean()

            # Determine org_id from cleaned_data (add) or instance (change).
            org = cleaned_data.get("organization")
            if org is not None:
                org_id = org.pk if hasattr(org, "pk") else org
            elif (
                self.instance is not None
                and self.instance.pk is not None
                and hasattr(self.instance, "organization_id")
            ):
                org_id = self.instance.organization_id
            else:
                org_id = None

            if org_id is not None:
                for field_name in org_related_fields:
                    values = cleaned_data.get(field_name)
                    if not values:
                        continue
                    # FK fields return a single model instance; M2M fields
                    # return a list/QuerySet of instances.
                    if hasattr(values, "_meta"):
                        # Single FK value.
                        related_org_id = getattr(values, "organization_id", None)
                        if related_org_id != org_id:
                            raise ValidationError(
                                {
                                    field_name: (
                                        f"{field_name} must belong to the "
                                        "same organization."
                                    )
                                }
                            )
                    else:
                        # M2M iterable of values.
                        for val in values:
                            related_org_id = getattr(val, "organization_id", None)
                            if related_org_id != org_id:
                                raise ValidationError(
                                    {
                                        field_name: (
                                            f"All {field_name} must belong "
                                            "to the same organization."
                                        )
                                    }
                                )

            return cleaned_data  # type: ignore[no-any-return]

    SameOrgValidatedForm.__name__ = f"{base_form_class.__name__}SameOrgValidated"
    return SameOrgValidatedForm


class OrgAwareAdminMixin:
    """Mixin adding same-org validation and organization field handling.

    Used together with :class:`TenantModelAdmin`, which provides org-scoped
    querysets and view wrappers.  Subclasses list the FK/M2M field names that
    carry an ``organization_id`` in ``_org_related_fields``; the mixin then:

    - **Add forms**: makes ``organization`` required so the operator must
      choose one when creating a new row.
    - **Change forms**: shows ``organization`` read-only so the operator can
      see which org owns the row but cannot reassign it.
    - **Same-org related validation**: rejects related selections whose
      organization differs from the row's organization — at form level for
      FKs and M2M values, and again in ``save_model`` for FK values.
    """

    # Subclasses list FK/M2M field names that carry an ``organization_id``
    # and must be validated for same-org membership.
    _org_related_fields: list[str] = []

    def get_form(
        self,
        request: Any,
        obj: Any | None = None,
        change: bool | None = None,
        **kwargs: Any,
    ) -> type[forms.ModelForm]:
        is_change = change if change is not None else obj is not None
        form_class = super().get_form(request, obj, change=change, **kwargs)  # type: ignore[misc]

        # Wrap in a same-org validated form when there are related fields.
        if self._org_related_fields:
            form_class = make_same_org_validated_form(
                form_class, list(self._org_related_fields)
            )

        if not is_change:
            # Add form: ensure organization is present and required.
            if "organization" in form_class.base_fields:
                form_class.base_fields["organization"].required = True

        return form_class  # type: ignore[no-any-return]

    def get_readonly_fields(self, request: Any, obj: Any | None = None) -> list[str]:
        """Show organization read-only on change forms."""
        readonly = list(super().get_readonly_fields(request, obj))  # type: ignore[misc]
        if obj is not None and "organization" not in readonly:
            readonly.append("organization")
        return readonly

    def get_exclude(self, request: Any, obj: Any | None = None) -> list[str] | None:
        """Include organization in the form on both add and change."""
        excludes = list(super().get_exclude(request, obj) or [])  # type: ignore[misc]
        excludes = [f for f in excludes if f != "organization"]
        return excludes or None

    def get_fieldsets(self, request: Any, obj: Any | None = None) -> list[Any]:
        """Ensure organization appears in the fieldsets."""
        fieldsets = super().get_fieldsets(request, obj)  # type: ignore[misc]
        all_fields: list[str] = []
        for _, options in fieldsets:
            all_fields.extend(options.get("fields", ()))
        if "organization" not in all_fields:
            first_name, first_opts = fieldsets[0]
            first_opts = dict(first_opts)
            first_opts["fields"] = ("organization",) + tuple(
                first_opts.get("fields", ())
            )
            fieldsets = [(first_name, first_opts)] + list(fieldsets[1:])
        return fieldsets  # type: ignore[no-any-return]

    def save_model(self, request: Any, obj: Any, form: Any, change: bool) -> None:
        """Validate cross-org FK selections before saving.

        M2M fields require a PK and are handled in the form's ``clean()`` hook.
        """
        org_id = getattr(obj, "organization_id", None)
        if org_id is not None:
            opts = obj._meta
            m2m_field_names = {f.name for f in opts.many_to_many}
            for field_name in self._org_related_fields:
                if field_name in m2m_field_names:
                    continue
                value = getattr(obj, field_name, None)
                if value is None:
                    continue
                related_org_id = getattr(value, "organization_id", None)
                if related_org_id != org_id:
                    raise ValidationError(
                        f"{field_name} must belong to the same organization."
                    )
        super().save_model(request, obj, form, change)  # type: ignore[misc]
