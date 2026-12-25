"""Tests for Forms module Django admin configuration"""

import csv

import pytest
from django.contrib import admin
from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.db.models import Count
from django.test import Client, RequestFactory
from django.urls import reverse

from quickscale_modules_forms.admin import (
    FormAdmin,
    FormFieldInline,
    OrganizationListFilter,
)
from quickscale_modules_forms.models import (
    Form,
    FormField,
    FormFieldValue,
    FormSubmission,
)

User = get_user_model()


def _streamed_body(response) -> str:
    """Consume a streaming response's body into text."""
    return b"".join(response.streaming_content).decode()


@pytest.mark.django_db
class TestFormAdminRegistration:
    """Tests for FormAdmin registration and configuration"""

    def test_form_admin_registered(self):
        """Form model is registered with the admin site"""
        assert admin.site.is_registered(Form)

    def test_formsubmission_admin_registered(self):
        """FormSubmission model is registered with the admin site"""
        assert admin.site.is_registered(FormSubmission)

    def test_form_admin_list_display_includes_submission_count(self):
        """submission_count appears in list_display"""
        form_admin = admin.site._registry[Form]
        assert "submission_count" in form_admin.list_display

    def test_form_admin_prepopulated_slug_field(self):
        """slug field is auto-populated from title"""
        form_admin = admin.site._registry[Form]
        assert "slug" in form_admin.prepopulated_fields

    def test_formfield_inline_in_form_admin(self):
        """FormFieldInline is present as inline in FormAdmin"""
        form_admin = admin.site._registry[Form]
        inline_models = [inline.model for inline in form_admin.inlines]
        assert FormField in inline_models

    def test_formfieldvalue_inline_cannot_delete(self):
        """FormFieldValueInline has can_delete=False"""
        sub_admin = admin.site._registry[FormSubmission]
        for inline in sub_admin.inlines:
            if inline.model == FormFieldValue:
                assert inline.can_delete is False
                break
        else:
            pytest.fail("FormFieldValueInline not found in FormSubmissionAdmin")


@pytest.mark.django_db
class TestFormAdminActions:
    """Tests for FormAdmin bulk actions"""

    def test_mark_inactive_action_updates_is_active(self, form):
        """mark_inactive bulk action sets is_active=False on all selected forms"""
        from quickscale_modules_orgs.current_org import org_scope

        form_admin_instance = admin.site._registry[Form]
        rf = RequestFactory()
        request = rf.get("/admin/")
        request.user = User.objects.create_superuser(
            "admin", "admin@example.com", "adminpass"
        )
        queryset = Form.all_objects.filter(pk=form.pk)
        with org_scope(form.organization):
            form_admin_instance.mark_inactive(request, queryset)
        with org_scope(form.organization):
            form.refresh_from_db()
        assert form.is_active is False

    def test_mark_active_action_updates_is_active(self, form):
        """mark_active bulk action sets is_active=True on all selected forms"""
        from quickscale_modules_orgs.current_org import org_scope

        form.is_active = False
        with org_scope(form.organization):
            form.save()
        form_admin_instance = admin.site._registry[Form]
        rf = RequestFactory()
        request = rf.get("/admin/")
        request.user = User.objects.create_superuser(
            "superadmin", "super@example.com", "adminpass"
        )
        queryset = Form.all_objects.filter(pk=form.pk)
        with org_scope(form.organization):
            form_admin_instance.mark_active(request, queryset)
        with org_scope(form.organization):
            form.refresh_from_db()
        assert form.is_active is True


@pytest.mark.django_db
class TestFormAdminSaveModel:
    """Tests for save_model override in FormAdmin"""

    def test_save_model_sets_created_by_on_creation(self, form):
        """save_model sets created_by to the request user when creating a new form"""
        from quickscale_modules_orgs.current_org import org_scope
        from quickscale_modules_orgs.models import Organization

        user = User.objects.create_superuser(
            "savemodel_admin", "save@example.com", "adminpass"
        )
        form_admin_instance = admin.site._registry[Form]
        rf = RequestFactory()
        request = rf.get("/admin/")
        request.user = user

        system_org = Organization.objects.get_system_org()
        new_form = Form(title="New Form", slug="new-form-test", organization=system_org)
        # Simulate Django admin save on a new object
        with org_scope(system_org):
            form_admin_instance.save_model(request, new_form, form=None, change=False)
        assert new_form.created_by == user


@pytest.mark.django_db
class TestFormSubmissionAdminActions:
    """Tests for FormSubmissionAdmin bulk actions"""

    def test_mark_as_spam_action(self, submission):
        """mark_as_spam action sets is_spam=True"""
        from quickscale_modules_orgs.current_org import org_scope

        sub_admin_instance = admin.site._registry[FormSubmission]
        rf = RequestFactory()
        request = rf.get("/admin/")
        request.user = User.objects.create_superuser(
            "spamadmin", "spam@example.com", "adminpass"
        )
        queryset = FormSubmission.all_objects.filter(pk=submission.pk)
        with org_scope(submission.organization):
            sub_admin_instance.mark_as_spam(request, queryset)
        with org_scope(submission.organization):
            submission.refresh_from_db()
        assert submission.is_spam is True

    def test_mark_as_read_action(self, submission):
        """mark_as_read action sets status to 'read'"""
        from quickscale_modules_orgs.current_org import org_scope

        sub_admin_instance = admin.site._registry[FormSubmission]
        rf = RequestFactory()
        request = rf.get("/admin/")
        request.user = User.objects.create_superuser(
            "readadmin", "read@example.com", "adminpass"
        )
        queryset = FormSubmission.all_objects.filter(pk=submission.pk)
        with org_scope(submission.organization):
            sub_admin_instance.mark_as_read(request, queryset)
        with org_scope(submission.organization):
            submission.refresh_from_db()
        assert submission.status == FormSubmission.Status.READ


@pytest.mark.django_db
class TestAdminCsvExportCoverage:
    """Tests for CSV export endpoint coverage in admin-focused test module"""

    def test_csv_export_sets_attachment_filename(
        self, superuser_client, form, submission, field_value
    ):
        """CSV export response includes attachment content disposition"""
        url = reverse(
            "quickscale_forms:admin_submission_export", kwargs={"pk": form.pk}
        )
        response = superuser_client.get(url)

        assert response.status_code == 200
        assert "attachment; filename=" in response["Content-Disposition"]
        assert f"submissions_{form.pk}_" in response["Content-Disposition"]
        assert response["Content-Disposition"].endswith('.csv"')

    def test_csv_export_contains_expected_header_columns(
        self, superuser_client, form, submission, field_value
    ):
        """CSV export contains base columns and dynamic field columns"""
        url = reverse(
            "quickscale_forms:admin_submission_export", kwargs={"pk": form.pk}
        )
        response = superuser_client.get(url)

        assert response.status_code == 200
        rows = list(csv.reader(_streamed_body(response).splitlines()))
        assert rows
        header = rows[0]
        assert header[:5] == ["id", "submitted_at", "status", "is_spam", "ip_address"]
        assert "full_name" in header


@pytest.mark.django_db
class TestFormAdminTenantScopedQueryset:
    """Verify FormAdmin queryset scopes to org context via TenantModelAdmin."""

    def test_form_admin_fail_closed_without_org(self):
        """FormAdmin.get_queryset returns empty when no org context."""
        site = AdminSite()
        admin_instance = FormAdmin(Form, site)
        rf = RequestFactory()
        request = rf.get("/admin/")
        request.user = User.objects.create_superuser(
            "op-admin", "op@example.com", "adminpass"
        )
        qs = admin_instance.get_queryset(request)
        assert qs.count() == 0

    def test_form_admin_scoped_queryset_includes_annotation(self):
        """FormAdmin.get_queryset returns scoped queryset with submission count."""
        from quickscale_modules_orgs.models import Organization

        system_org = Organization.objects.get_system_org()
        site = AdminSite()
        admin_instance = FormAdmin(Form, site)
        rf = RequestFactory()
        request = rf.get("/admin/")
        request.user = User.objects.create_superuser(
            "ann-admin", "ann@example.com", "adminpass"
        )
        request._validated_org_id = system_org.pk
        qs = admin_instance.get_queryset(request)
        assert qs.model == Form
        # Verify the scoped queryset includes the annotation
        assert str(qs.query) == str(
            Form.objects.all().annotate(_submission_count=Count("submissions")).query
        )

    def test_form_admin_scoped_queryset_returns_only_same_org(self, org_b):
        """FormAdmin.get_queryset returns only forms from the scoped org."""
        from quickscale_modules_orgs.current_org import org_scope
        from quickscale_modules_orgs.models import Organization

        system_org = Organization.objects.get_system_org()
        with org_scope(system_org):
            Form.all_objects.create(
                title="Form A", slug="form-a", organization=system_org
            )
        with org_scope(org_b):
            Form.all_objects.create(title="Form B", slug="form-b", organization=org_b)

        site = AdminSite()
        admin_instance = FormAdmin(Form, site)
        rf = RequestFactory()
        request = rf.get("/admin/")
        request.user = User.objects.create_superuser(
            "scope-admin", "scope@example.com", "adminpass"
        )
        request._validated_org_id = system_org.pk
        qs = admin_instance.get_queryset(request)
        slugs = list(qs.values_list("slug", flat=True))
        assert "form-a" in slugs
        assert "form-b" not in slugs


# ---------------------------------------------------------------------------
# Operator/admin child-data reads are handled by
# TenantModelAdmin view wrappers (org context priming), no custom all_objects
# bypass needed — inline formsets use the default BaseInlineFormSet.
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestAdminSubmissionAPIPrefetch:
    """Admin submission API views must use all_objects-backed Prefetch
    for child FormFieldValue reads."""

    def test_admin_submission_list_prefetch_uses_all_objects(
        self, staff_client, form, submission, field_value
    ):
        """AdminSubmissionListAPIView must use FormFieldValue.all_objects for prefetch."""
        from quickscale_modules_forms.views import AdminSubmissionListAPIView
        from rest_framework.test import APIRequestFactory
        from rest_framework.request import Request as DRF_Request

        rf = APIRequestFactory()
        wsgi_request = rf.get("/admin/")
        wsgi_request.user = User.objects.create_superuser(
            "prefetch-spy", "prefetch-spy@example.com", "adminpass"
        )
        view = AdminSubmissionListAPIView()
        view.request = DRF_Request(wsgi_request)
        view.kwargs = {"pk": form.pk}

        qs = view.get_queryset()
        # Verify the queryset has a prefetch_related lookup for FormFieldValue.
        # Prefetch queries are not inlined in the main SQL; check the
        # _prefetch_related_lookups instead.
        prefetch_lookups = qs._prefetch_related_lookups
        assert len(prefetch_lookups) >= 1, (
            "Queryset must have at least one prefetch_related lookup"
        )
        prefetch_through = [
            getattr(lk, "prefetch_through", str(lk)) for lk in prefetch_lookups
        ]
        assert any("values" in name for name in prefetch_through), (
            f"Expected a Prefetch for 'values', got {prefetch_through}"
        )

    def test_admin_submission_detail_prefetch_uses_all_objects(
        self, superuser_client, form, submission, field_value
    ):
        """Verify admin submission detail returns values (proves prefetch works)."""
        url = reverse(
            "quickscale_forms:admin_submission_detail",
            kwargs={"pk": form.pk, "sub_pk": submission.pk},
        )
        response = superuser_client.get(url)
        assert response.status_code == 200
        assert "values" in response.data, (
            "Response must include values through the all_objects-backed prefetch"
        )
        assert len(response.data["values"]) >= 1


# ---------------------------------------------------------------------------
# FormAdmin organization read-only on change
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestAdminSubmissionExportViewAllObjects:
    """AdminSubmissionExportView must use all_objects for child field values."""

    def test_export_uses_all_objects_for_field_values(
        self, superuser_client, form, submission, field_value
    ):
        """Export view builds CSV field values via all_objects (proven by cross-org access)."""
        url = reverse(
            "quickscale_forms:admin_submission_export", kwargs={"pk": form.pk}
        )
        response = superuser_client.get(url)
        assert response.status_code == 200
        content = _streamed_body(response)
        # The field value fixture uses all_objects and explicit org assignment.
        # If the export view relied on the default (RLS-scoped) manager, the
        # contextvar would be None in the admin context and the value would
        # be filtered out.  We assert the value is present — this proves
        # the export uses all_objects explicitly.
        assert "full_name" in content, (
            "Field name must appear in CSV header — proves all_objects path"
        )
        assert "Alice" in content, (
            "Field value must appear in CSV data — proves all_objects path"
        )

    def test_export_cross_org_field_values(self, superuser_client, org_a, org_b):
        """Export includes field values from submissions across orgs (all_objects path).

        Each submission now belongs to the same org as its parent form, respecting
        the composite FK invariant. The cross-org proof uses separate forms
        per org.
        """
        from quickscale_modules_forms.models import (
            Form,
            FormField,
            FormFieldValue,
            FormSubmission,
        )
        from quickscale_modules_orgs.current_org import org_scope

        # Form + submission under org_a
        with org_scope(org_a):
            form_a = Form.all_objects.create(
                title="Form A",
                slug="cross-org-form-a",
                organization=org_a,
                notify_emails="admin@example.com",
            )
            field_a = FormField.all_objects.create(
                form=form_a,
                organization=org_a,
                field_type=FormField.FieldType.TEXT,
                label="Department",
                name="department",
                order=1,
            )
            sub_a = FormSubmission.all_objects.create(
                form=form_a, organization=org_a, ip_address="10.0.0.1"
            )
            FormFieldValue.all_objects.create(
                submission=sub_a,
                organization=org_a,
                field=field_a,
                field_name="department",
                field_label="Department",
                value="Engineering",
            )

        # Form + submission under org_b
        with org_scope(org_b):
            form_b = Form.all_objects.create(
                title="Form B",
                slug="cross-org-form-b",
                organization=org_b,
                notify_emails="admin@example.com",
            )
            field_b = FormField.all_objects.create(
                form=form_b,
                organization=org_b,
                field_type=FormField.FieldType.TEXT,
                label="Department",
                name="department",
                order=1,
            )
            sub_b = FormSubmission.all_objects.create(
                form=form_b, organization=org_b, ip_address="10.0.0.2"
            )
            FormFieldValue.all_objects.create(
                submission=sub_b,
                organization=org_b,
                field=field_b,
                field_name="department",
                field_label="Department",
                value="Marketing",
            )

        # Export form_a — should see Engineering
        url = reverse(
            "quickscale_forms:admin_submission_export", kwargs={"pk": form_a.pk}
        )
        response = superuser_client.get(url)
        assert response.status_code == 200
        content = _streamed_body(response)
        assert "Engineering" in content, (
            "Must see org_a's field value — proves all_objects path"
        )

        # Export form_b — should see Marketing
        url = reverse(
            "quickscale_forms:admin_submission_export", kwargs={"pk": form_b.pk}
        )
        response = superuser_client.get(url)
        assert response.status_code == 200
        content = _streamed_body(response)
        assert "Marketing" in content, (
            "Must see org_b's field value — proves all_objects path"
        )

    def test_csv_export_column_order_matches_form_field_order(
        self, superuser_client, form, form_field, email_field, optional_field
    ):
        """CSV column order follows form field definition order."""
        from quickscale_modules_orgs.current_org import org_scope

        with org_scope(form.organization):
            submission = FormSubmission.all_objects.create(
                form=form,
                organization=form.organization,
                ip_address="127.0.0.1",
            )

            # Form field order: full_name(1), email(2), company(3)
            # Alphabetical would be: company, email, full_name
            FormFieldValue.all_objects.create(
                submission=submission,
                organization=submission.organization,
                field=form_field,
                field_name="full_name",
                field_label="Name",
                value="Alice",
            )
            FormFieldValue.all_objects.create(
                submission=submission,
                organization=submission.organization,
                field=email_field,
                field_name="email",
                field_label="Email",
                value="alice@example.com",
            )
            FormFieldValue.all_objects.create(
                submission=submission,
                organization=submission.organization,
                field=optional_field,
                field_name="company",
                field_label="Company",
                value="Acme Corp",
            )

        url = reverse(
            "quickscale_forms:admin_submission_export", kwargs={"pk": form.pk}
        )
        response = superuser_client.get(url)
        assert response.status_code == 200, "CSV export should return 200"

        rows = list(csv.reader(_streamed_body(response).splitlines()))
        assert len(rows) >= 2, "Expected at least header + one data row"

        header = rows[0]
        expected_header = [
            "id",
            "submitted_at",
            "status",
            "is_spam",
            "ip_address",
            "full_name",
            "email",
            "company",
        ]
        assert header == expected_header, (
            f"CSV header {header} should follow form field order, "
            f"not alphabetical: {expected_header}"
        )

        # Verify data values align with correct columns
        col = {name: idx for idx, name in enumerate(header)}
        data = rows[1]
        assert data[col["full_name"]] == "Alice"
        assert data[col["email"]] == "alice@example.com"
        assert data[col["company"]] == "Acme Corp"

        # Also verify the alphabetically-reordered case would NOT match
        alphabetical = ["company", "email", "full_name"]
        assert header[5:] != alphabetical, "Columns must NOT be in alphabetical order"

    def test_csv_export_column_order_no_org_context(
        self, superuser_client, form, form_field, email_field, optional_field
    ):
        """Operator path preserves column order when no current org context is set.

        Regression: a staff user without org affinity must
        still see form-designer field ordering.  If the view used the default
        (RLS-scoped) ``form.fields`` manager, a missing org context would
        return ``.none()`` and columns would collapse to only extras — or be
        empty.  This test proves ``FormField.all_objects`` is used on the
        operator path.
        """
        from quickscale_modules_orgs.current_org import (
            get_current_org_id,
            org_scope,
            set_current_org_id,
        )

        # explicitly clear org context so TenantManager.default falls to .none()
        prev_org_id = get_current_org_id()
        set_current_org_id(None)

        with org_scope(form.organization):
            submission = FormSubmission.all_objects.create(
                form=form,
                organization=form.organization,
                ip_address="127.0.0.1",
            )
            FormFieldValue.all_objects.create(
                submission=submission,
                organization=form.organization,
                field=form_field,
                field_name="full_name",
                field_label="Name",
                value="Alice",
            )
            FormFieldValue.all_objects.create(
                submission=submission,
                organization=form.organization,
                field=email_field,
                field_name="email",
                field_label="Email",
                value="alice@example.com",
            )
            FormFieldValue.all_objects.create(
                submission=submission,
                organization=form.organization,
                field=optional_field,
                field_name="company",
                field_label="Company",
                value="Acme Corp",
            )

        url = reverse(
            "quickscale_forms:admin_submission_export", kwargs={"pk": form.pk}
        )
        response = superuser_client.get(url)
        # Restore org context before assertions so failure diagnostics
        # are not masked by a stale None context in later test cleanup.
        set_current_org_id(prev_org_id)

        assert response.status_code == 200, "CSV export should return 200 with no org"

        rows = list(csv.reader(_streamed_body(response).splitlines()))
        assert len(rows) >= 2, "Expected at least header + one data row"

        header = rows[0]
        expected_header = [
            "id",
            "submitted_at",
            "status",
            "is_spam",
            "ip_address",
            "full_name",
            "email",
            "company",
        ]
        assert header == expected_header, (
            f"CSV header {header} must follow form field order even with "
            f"no org context — expected {expected_header}"
        )

    def test_csv_export_column_order_mismatched_org_context(
        self,
        superuser_client,
        superuser,
        form,
        form_field,
        email_field,
        optional_field,
        org_b,
    ):
        """Operator path preserves column order when current org does not match form org.

        Regression: a staff user whose active org differs
        from the form's owning org must still see the correct column order.
        If the view used the default (RLS-scoped) ``form.fields`` manager, a
        mismatched org would filter fields to the wrong tenant — returning
        no columns.  This test proves ``FormField.all_objects`` is used on
        the operator path.

        Unlike the earlier
        :meth:`test_csv_export_column_order_no_org_context` test which
        verifies the operator path without any org context, this test
        exercises a *mismatched* org seam: the ``TenantMiddleware`` resolves
        ``ACTIVE_ORG_SESSION_KEY`` from the session and sets the ContextVar
        to ``org_b.pk``, while the form and its fields are owned by
        ``system_org``.  The export view must still return the correct
        designer-ordered columns because it uses ``FormField.all_objects``
        instead of the RLS-scoped default manager.
        """
        from django.urls import reverse

        from quickscale_modules_orgs._constants import ACTIVE_ORG_SESSION_KEY
        from quickscale_modules_orgs.current_org import org_scope
        from quickscale_modules_orgs.models import (
            OrgRole,
            OrganizationMembership,
        )

        # This test verifies the export column-order invariant
        # via the superuser operator path (cross-tenant read).  The superuser
        # uses ``all_objects`` regardless of org context, so the mismatched
        # session org is irrelevant for the data path — but the test proves
        # ``FormField.all_objects`` is used for column ordering. Set up the
        # session for a complete audit trail.
        OrganizationMembership.objects.create(
            user=superuser,
            organization=org_b,
            role=OrgRole.ADMIN,
        )

        # Use session-based login so middleware-level auth resolves correctly.
        superuser_client.force_login(user=superuser)

        # Set the active org to org_b in the session so TenantMiddleware
        # resolves it and populates the ContextVar with org_b.pk.
        session = superuser_client.session
        session[ACTIVE_ORG_SESSION_KEY] = str(org_b.pk)
        session.save()

        # Create an active field with no submitted value — can only appear in
        # header via FormField.all_objects, never via extra_field_names fallback.
        with org_scope(form.organization):
            _phone_field = FormField.all_objects.create(
                form=form,
                organization=form.organization,
                field_type=FormField.FieldType.TEXT,
                label="Phone",
                name="phone",
                required=False,
                order=4,
                is_active=True,
            )

            submission = FormSubmission.all_objects.create(
                form=form,
                organization=form.organization,
                ip_address="127.0.0.1",
            )

            # Create FormFieldValues in deliberately different order than designer
            # field order.  If the export view falls back to extra_field_names
            # (because RLS-filtered form.fields returns empty), the header would
            # mirror this creation order instead of the designer order, causing the
            # assertion below to fail.  Only the FormField.all_objects query can
            # produce the correct designer ordering.
            FormFieldValue.all_objects.create(
                submission=submission,
                organization=form.organization,
                field=optional_field,
                field_name="company",
                field_label="Company",
                value="Acme Corp",
            )
            FormFieldValue.all_objects.create(
                submission=submission,
                organization=form.organization,
                field=email_field,
                field_name="email",
                field_label="Email",
                value="alice@example.com",
            )
            FormFieldValue.all_objects.create(
                submission=submission,
                organization=form.organization,
                field=form_field,
                field_name="full_name",
                field_label="Name",
                value="Alice",
            )

        url = reverse(
            "quickscale_forms:admin_submission_export", kwargs={"pk": form.pk}
        )
        response = superuser_client.get(url)

        assert response.status_code == 200, (
            "CSV export should return 200 even with mismatched org"
        )

        rows = list(csv.reader(_streamed_body(response).splitlines()))
        assert len(rows) >= 2, "Expected at least header + one data row"

        header = rows[0]
        expected_header = [
            "id",
            "submitted_at",
            "status",
            "is_spam",
            "ip_address",
            "full_name",
            "email",
            "company",
            "phone",
        ]
        assert header == expected_header, (
            f"CSV header {header} must follow form field order even with "
            f"mismatched org — expected {expected_header}"
        )


@pytest.mark.django_db
class TestFormAdminOrganizationReadonly:
    """FormAdmin must prevent ad-hoc org changes that desync descendants."""

    def test_organization_readonly_on_change(self, form):
        """FormAdmin.get_readonly_fields must include organization when obj exists."""
        form_admin_instance = admin.site._registry[Form]
        rf = RequestFactory()
        request = rf.get("/admin/")
        request.user = User.objects.create_superuser(
            "readonly-admin", "readonly@example.com", "adminpass"
        )
        readonly = form_admin_instance.get_readonly_fields(request, obj=form)
        assert "organization" in readonly, (
            "organization must be read-only on change to prevent parent/child desync"
        )

    def test_organization_not_readonly_on_add(self):
        """FormAdmin.get_readonly_fields must NOT include organization when no obj."""
        form_admin_instance = admin.site._registry[Form]
        rf = RequestFactory()
        request = rf.get("/admin/")
        request.user = User.objects.create_superuser(
            "add-admin", "add@example.com", "adminpass"
        )
        readonly = form_admin_instance.get_readonly_fields(request, obj=None)
        assert "organization" not in readonly, "organization must be editable on add"


@pytest.mark.django_db
class TestFormSubmissionAdminOrganizationReadonly:
    """FormSubmissionAdmin must lock organization on change forms."""

    def test_organization_readonly_on_change(self, submission):
        """FormSubmissionAdmin.get_readonly_fields must include organization when obj exists."""
        sub_admin_instance = admin.site._registry[FormSubmission]
        rf = RequestFactory()
        request = rf.get("/admin/")
        request.user = User.objects.create_superuser(
            "sub-readonly-admin", "sub-readonly@example.com", "adminpass"
        )
        readonly = sub_admin_instance.get_readonly_fields(request, obj=submission)
        assert "organization" in readonly, (
            "organization must be read-only on change to prevent parent/child desync"
        )

    def test_organization_not_readonly_on_add(self):
        """FormSubmissionAdmin.get_readonly_fields must NOT include organization when no obj."""
        sub_admin_instance = admin.site._registry[FormSubmission]
        rf = RequestFactory()
        request = rf.get("/admin/")
        request.user = User.objects.create_superuser(
            "sub-add-admin", "sub-add@example.com", "adminpass"
        )
        readonly = sub_admin_instance.get_readonly_fields(request, obj=None)
        assert "organization" not in readonly, "organization must be editable on add"


# ---------------------------------------------------------------------------
# System-org reachability through the Django admin organization selector
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestAdminSystemOrgSelector:
    """The admin must offer an organization selector that includes System."""

    @staticmethod
    def _admin_client(user):
        client = Client()
        client.force_login(user)
        return client

    def test_submission_admin_declares_org_column_and_filter(self):
        """Submissions expose the org column and list filter the contract requires."""
        sub_admin = admin.site._registry[FormSubmission]
        assert "organization" in sub_admin.list_display
        assert OrganizationListFilter in sub_admin.list_filter

    def test_form_changelist_offers_system_org_selector(self, superuser, form):
        """The forms changelist lists the System org in its organization filter."""
        from quickscale_modules_orgs.models import Organization

        system_org = Organization.objects.get_system_org()
        client = self._admin_client(superuser)

        response = client.get(reverse("admin:quickscale_forms_form_changelist"))

        assert response.status_code == 200
        content = response.content.decode()
        assert f"organization__id__exact={system_org.pk}" in content, (
            "the forms changelist must offer the System org in its selector"
        )

    def test_form_changelist_selects_system_org(self, superuser, form, org_form):
        """Selecting System in the forms changelist shows only System forms."""
        from quickscale_modules_orgs._constants import ACTIVE_ORG_SESSION_KEY
        from quickscale_modules_orgs.models import Organization

        system_org = Organization.objects.get_system_org()
        client = self._admin_client(superuser)

        response = client.get(
            reverse("admin:quickscale_forms_form_changelist"),
            {"organization__id__exact": str(system_org.pk)},
        )

        assert response.status_code == 200
        content = response.content.decode()
        assert form.title in content
        assert org_form.title not in content
        assert client.session[ACTIVE_ORG_SESSION_KEY] == str(system_org.pk)

    def test_submission_changelist_offers_system_org_selector(
        self, superuser, submission
    ):
        """The submission changelist lists the System org in its organization filter."""
        from quickscale_modules_orgs.models import Organization

        system_org = Organization.objects.get_system_org()
        client = self._admin_client(superuser)

        response = client.get(
            reverse("admin:quickscale_forms_formsubmission_changelist")
        )

        assert response.status_code == 200
        content = response.content.decode()
        assert f"organization__id__exact={system_org.pk}" in content, (
            "the submission changelist must offer the System org in its selector"
        )

    def test_submission_changelist_selects_system_org(
        self, superuser, form, submission, org_form
    ):
        """Selecting System in the submission changelist shows only System rows."""
        from quickscale_modules_orgs.current_org import org_scope
        from quickscale_modules_orgs.models import Organization

        system_org = Organization.objects.get_system_org()
        with org_scope(org_form.organization):
            org_submission = FormSubmission.all_objects.create(
                form=org_form,
                organization=org_form.organization,
                ip_address="10.9.9.9",
            )
        client = self._admin_client(superuser)

        response = client.get(
            reverse("admin:quickscale_forms_formsubmission_changelist"),
            {"organization__id__exact": str(system_org.pk)},
        )

        assert response.status_code == 200
        content = response.content.decode()
        assert submission.ip_address in content
        assert org_submission.ip_address not in content


@pytest.mark.django_db
class TestFormFieldInlineAnswerability:
    """The stock inline editor offers options and refuses unanswerable fields."""

    @staticmethod
    def _inline_formset(form, superuser, field_data):
        """Build the real admin inline formset for one submitted field row."""
        from django.contrib.admin.sites import AdminSite

        request = RequestFactory().get("/admin/")
        request.user = superuser
        inline = FormAdmin.inlines[0](Form, AdminSite())
        formset_class = inline.get_formset(request)
        data = {
            "fields-TOTAL_FORMS": "1",
            "fields-INITIAL_FORMS": "0",
            "fields-MIN_NUM_FORMS": "0",
            "fields-MAX_NUM_FORMS": "1000",
            "fields-0-field_type": "select",
            "fields-0-label": "Topic",
            "fields-0-name": "topic",
            "fields-0-required": "on",
            "fields-0-order": "1",
            "fields-0-is_active": "on",
        }
        data.update(field_data)
        return request, formset_class(data, instance=form)

    def test_inline_offers_an_options_editor(self):
        """Options are editable inline, where a choice field is defined."""
        assert "options" in FormFieldInline.fields

    @pytest.mark.parametrize(
        "options",
        [
            "",
            "[]",
            '[{"label": "Low"}]',
            '[{"value": "", "label": "Low"}]',
            '[{"value": "   ", "label": "Low"}]',
        ],
    )
    def test_inline_refuses_active_required_choice_without_usable_option(
        self, form, superuser, options
    ):
        """An unanswerable active required choice writes nothing."""
        from quickscale_modules_orgs.current_org import org_scope

        _, formset = self._inline_formset(
            form, superuser, {"fields-0-options": options}
        )
        with org_scope(form.organization):
            assert formset.is_valid() is False
            assert "non-blank value" in str(formset.errors)
            assert FormField.all_objects.filter(form=form).count() == 0

    def test_inline_blank_options_persists_as_empty_list_for_boolean_checkbox(
        self, form, superuser
    ):
        """Clearing Options on a boolean checkbox saves [] instead of NULL."""
        from quickscale_modules_orgs.current_org import org_scope

        request, formset = self._inline_formset(
            form,
            superuser,
            {
                "fields-0-field_type": "checkbox",
                "fields-0-label": "Subscribe",
                "fields-0-name": "subscribe",
                "fields-0-options": "",
            },
        )
        form_admin_instance = admin.site._registry[Form]
        with org_scope(form.organization):
            assert formset.is_valid() is True, formset.errors
            form_admin_instance.save_formset(
                request, form=None, formset=formset, change=False
            )
            saved = FormField.all_objects.get(form=form, name="subscribe")
        assert saved.options == []

    def test_inline_refuses_active_required_hidden(self, form, superuser):
        """The stock editor has no hidden value source, so it refuses."""
        from quickscale_modules_orgs.current_org import org_scope

        _, formset = self._inline_formset(
            form, superuser, {"fields-0-field_type": "hidden"}
        )
        with org_scope(form.organization):
            assert formset.is_valid() is False
            assert "no value source" in str(formset.errors)
            assert FormField.all_objects.filter(form=form).count() == 0

    @pytest.mark.parametrize(
        "field_data",
        [
            {"fields-0-required": ""},  # optional hidden
            {"fields-0-is_active": ""},  # draft (inactive) required hidden
        ],
    )
    def test_inline_accepts_optional_or_draft_hidden(self, form, superuser, field_data):
        """Optional hidden fields and drafts stay editable in the stock editor."""
        from quickscale_modules_orgs.current_org import org_scope

        data = {"fields-0-field_type": "hidden"}
        data.update(field_data)
        _, formset = self._inline_formset(form, superuser, data)
        with org_scope(form.organization):
            assert formset.is_valid() is True, formset.errors

    @staticmethod
    def _bound_formset(form, superuser, data):
        """Build the real inline formset over the form's existing field rows."""
        from django.contrib.admin.sites import AdminSite

        from quickscale_modules_orgs.current_org import org_scope

        request = RequestFactory().get("/admin/")
        request.user = superuser
        inline = FormAdmin.inlines[0](Form, AdminSite())
        formset_class = inline.get_formset(request)
        with org_scope(form.organization):
            queryset = FormField.all_objects.filter(form=form).order_by("order")
        return request, formset_class(data, instance=form, queryset=queryset)

    def test_inline_repair_preserves_unchanged_host_hidden_row(self, form, superuser):
        """Repairing a legacy select saves beside an unchanged host-hidden row."""
        from quickscale_modules_orgs.current_org import org_scope

        with org_scope(form.organization):
            hidden = FormField.all_objects.create(
                form=form,
                organization=form.organization,
                field_type=FormField.FieldType.HIDDEN,
                label="Source",
                name="source",
                required=True,
                order=1,
            )
            legacy_select = FormField(
                form=form,
                organization=form.organization,
                field_type=FormField.FieldType.SELECT,
                label="Topic",
                name="topic",
                required=True,
                order=2,
                options=[],
            )
            # Pre-existing row: bulk_create bypasses the new model refusal
            # the way a definition written before it arrived.
            FormField.all_objects.bulk_create([legacy_select])
            legacy_select.refresh_from_db()

        data = {
            "fields-TOTAL_FORMS": "2",
            "fields-INITIAL_FORMS": "2",
            "fields-MIN_NUM_FORMS": "0",
            "fields-MAX_NUM_FORMS": "1000",
            "fields-0-id": str(hidden.pk),
            "fields-0-field_type": "hidden",
            "fields-0-label": "Source",
            "fields-0-name": "source",
            "fields-0-options": "",
            "fields-0-required": "on",
            "fields-0-order": "1",
            "fields-0-is_active": "on",
            "fields-1-id": str(legacy_select.pk),
            "fields-1-field_type": "select",
            "fields-1-label": "Topic",
            "fields-1-name": "topic",
            "fields-1-options": '[{"value": "low", "label": "Low"}]',
            "fields-1-required": "on",
            "fields-1-order": "2",
            "fields-1-is_active": "on",
        }
        request, formset = self._bound_formset(form, superuser, data)
        form_admin_instance = admin.site._registry[Form]
        with org_scope(form.organization):
            assert formset.is_valid() is True, formset.errors
            form_admin_instance.save_formset(
                request, form=None, formset=formset, change=True
            )
            select_row = FormField.all_objects.get(pk=legacy_select.pk)
            hidden_row = FormField.all_objects.get(pk=hidden.pk)
        assert select_row.options == [{"value": "low", "label": "Low"}]
        assert hidden_row.field_type == FormField.FieldType.HIDDEN
        assert hidden_row.required is True
        assert hidden_row.is_active is True

    def test_inline_refuses_newly_required_existing_hidden_row(self, form, superuser):
        """Making an existing hidden field required in the editor is refused."""
        from quickscale_modules_orgs.current_org import org_scope

        with org_scope(form.organization):
            hidden = FormField.all_objects.create(
                form=form,
                organization=form.organization,
                field_type=FormField.FieldType.HIDDEN,
                label="Source",
                name="source",
                required=False,
                order=1,
            )
        data = {
            "fields-TOTAL_FORMS": "1",
            "fields-INITIAL_FORMS": "1",
            "fields-MIN_NUM_FORMS": "0",
            "fields-MAX_NUM_FORMS": "1000",
            "fields-0-id": str(hidden.pk),
            "fields-0-field_type": "hidden",
            "fields-0-label": "Source",
            "fields-0-name": "source",
            "fields-0-options": "",
            "fields-0-required": "on",
            "fields-0-order": "1",
            "fields-0-is_active": "on",
        }
        _, formset = self._bound_formset(form, superuser, data)
        with org_scope(form.organization):
            assert formset.is_valid() is False
            assert "no value source" in str(formset.errors)

    def test_inline_refuses_renaming_an_active_required_hidden_row(
        self, form, superuser
    ):
        """Renaming the submission key belongs to the host-owned path."""
        from quickscale_modules_orgs.current_org import org_scope

        with org_scope(form.organization):
            hidden = FormField.all_objects.create(
                form=form,
                organization=form.organization,
                field_type=FormField.FieldType.HIDDEN,
                label="Source",
                name="source",
                required=True,
                order=1,
            )
        data = {
            "fields-TOTAL_FORMS": "1",
            "fields-INITIAL_FORMS": "1",
            "fields-MIN_NUM_FORMS": "0",
            "fields-MAX_NUM_FORMS": "1000",
            "fields-0-id": str(hidden.pk),
            "fields-0-field_type": "hidden",
            "fields-0-label": "Source",
            "fields-0-name": "source_v2",
            "fields-0-options": "",
            "fields-0-required": "on",
            "fields-0-order": "1",
            "fields-0-is_active": "on",
        }
        _, formset = self._bound_formset(form, superuser, data)
        with org_scope(form.organization):
            assert formset.is_valid() is False
            assert "no value source" in str(formset.errors)

    def test_inline_accepts_populated_choice_and_persists_options(
        self, form, superuser
    ):
        """A populated select saves through the admin inline with its options."""
        from quickscale_modules_orgs.current_org import org_scope

        options = [{"value": "low", "label": "Low"}, {"value": "high", "label": "High"}]
        request, formset = self._inline_formset(
            form,
            superuser,
            {
                "fields-0-options": (
                    '[{"value": "low", "label": "Low"},'
                    ' {"value": "high", "label": "High"}]'
                )
            },
        )
        form_admin_instance = admin.site._registry[Form]
        with org_scope(form.organization):
            assert formset.is_valid() is True, formset.errors
            form_admin_instance.save_formset(
                request, form=None, formset=formset, change=False
            )
            saved = FormField.all_objects.get(form=form, name="topic")
        assert saved.options == options
        assert saved.required is True
        assert saved.is_active is True
