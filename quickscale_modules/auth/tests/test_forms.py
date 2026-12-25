"""Tests for auth module forms"""

import pytest
from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from quickscale_modules_auth.forms import (
    PasswordChangeForm,
    ProfileUpdateForm,
    SignupForm,
)


@pytest.mark.django_db
class TestProfileUpdateForm:
    """Tests for ProfileUpdateForm"""

    def test_form_valid_data(self, user):
        """Test form with valid name data"""
        form = ProfileUpdateForm(
            {"first_name": "Updated", "last_name": "Name"},
            instance=user,
        )
        assert form.is_valid()
        updated = form.save()
        assert updated.first_name == "Updated"
        assert updated.last_name == "Name"

    def test_form_excludes_email(self, user):
        """The account address is owned by django-allauth's email flow."""
        form = ProfileUpdateForm(instance=user)
        assert "email" not in form.fields

    def test_form_ignores_a_submitted_email(self, user):
        """A submitted email cannot bypass the allauth address flow."""
        form = ProfileUpdateForm(
            {
                "first_name": "Test",
                "last_name": "User",
                "email": "replacement@example.com",
            },
            instance=user,
        )
        assert form.is_valid()
        updated = form.save()
        assert updated.email == user.email

    def test_declared_fields_are_the_write_set(self, user):
        """The committed save updates one row and only the declared columns."""
        User = get_user_model()
        assert list(ProfileUpdateForm.Meta.fields) == ["first_name", "last_name"]
        User.objects.filter(pk=user.pk).update(
            username="authoritative-user",
            email="authoritative@example.com",
            password="pbkdf2_sha256$authoritative",
            is_staff=True,
        )
        form = ProfileUpdateForm(
            {"first_name": "Updated", "last_name": "Name"},
            instance=user,
        )
        assert form.is_valid()
        with CaptureQueriesContext(connection) as captured:
            saved = form.save()
        updates = [
            query["sql"]
            for query in captured.captured_queries
            if query["sql"].lstrip().upper().startswith("UPDATE")
        ]
        assert len(updates) == 1
        set_clause = updates[0].split(" SET ", 1)[1].split(" WHERE ", 1)[0]
        declared_columns = {
            ProfileUpdateForm.Meta.model._meta.get_field(name).column
            for name in ProfileUpdateForm.Meta.fields
        }
        assignments = {
            assignment.split("=", 1)[0].strip().strip('"')
            for assignment in set_clause.split(",")
        }
        assert assignments == declared_columns
        assert saved.pk == user.pk
        assert saved.first_name == "Updated"
        assert saved.last_name == "Name"
        refreshed = User.objects.get(pk=user.pk)
        assert refreshed.first_name == "Updated"
        assert refreshed.last_name == "Name"
        assert refreshed.username == "authoritative-user"
        assert refreshed.email == "authoritative@example.com"
        assert refreshed.password == "pbkdf2_sha256$authoritative"
        assert refreshed.is_staff is True

    def test_commit_false_leaves_the_stored_row_unchanged(self, user):
        """commit=False keeps the base form's unsaved-instance behavior."""
        form = ProfileUpdateForm(
            {"first_name": "Unsaved", "last_name": "Name"},
            instance=user,
        )
        assert form.is_valid()
        instance = form.save(commit=False)
        assert instance is form.instance
        assert instance.first_name == "Unsaved"
        assert instance.last_name == "Name"
        stored = get_user_model().objects.get(pk=user.pk)
        assert stored.first_name == "Test"
        assert stored.last_name == "User"

    @pytest.mark.parametrize(
        ("column", "authoritative_value"),
        [
            ("password", "pbkdf2_sha256$authoritative"),
            ("email", "authoritative@example.com"),
            ("username", "authoritative-user"),
        ],
    )
    def test_stale_form_save_preserves_an_authoritative_change(
        self, user, column, authoritative_value
    ):
        """A stale instance writes only the declared name fields."""
        form = ProfileUpdateForm(
            {"first_name": "Updated", "last_name": "Name"},
            instance=user,
        )
        assert form.is_valid()
        get_user_model().objects.filter(pk=user.pk).update(
            **{column: authoritative_value}
        )
        saved = form.save()
        assert saved.first_name == "Updated"
        assert saved.last_name == "Name"
        assert getattr(saved, column) == authoritative_value
        stored = get_user_model().objects.get(pk=user.pk)
        assert getattr(stored, column) == authoritative_value

    def test_two_stale_form_saves_preserve_authoritative_changes(self, user):
        """Two saves from stale instances preserve the concurrent change."""
        User = get_user_model()
        stale_one = User.objects.get(pk=user.pk)
        stale_two = User.objects.get(pk=user.pk)
        first = ProfileUpdateForm(
            {"first_name": "First", "last_name": "Save"},
            instance=stale_one,
        )
        second = ProfileUpdateForm(
            {"first_name": "Second", "last_name": "Save"},
            instance=stale_two,
        )
        assert first.is_valid()
        assert second.is_valid()
        User.objects.filter(pk=user.pk).update(
            password="pbkdf2_sha256$authoritative",
            email="authoritative@example.com",
            username="authoritative-user",
        )
        first.save()
        second.save()
        stored = User.objects.get(pk=user.pk)
        assert stored.password == "pbkdf2_sha256$authoritative"
        assert stored.email == "authoritative@example.com"
        assert stored.username == "authoritative-user"
        assert stored.first_name == "Second"
        assert stored.last_name == "Save"

    def test_deactivated_row_refuses_without_a_write(self, user):
        """A row deactivated at the write boundary refuses with no change."""
        User = get_user_model()
        form = ProfileUpdateForm(
            {"first_name": "Updated", "last_name": "Name"},
            instance=user,
        )
        assert form.is_valid()
        User.objects.filter(pk=user.pk).update(is_active=False)
        with pytest.raises(ValidationError) as exc_info:
            form.save()
        assert exc_info.value.code == "inactive_account"
        stored = User.objects.get(pk=user.pk)
        assert stored.is_active is False
        assert stored.first_name == "Test"
        assert stored.last_name == "User"

    def test_anonymized_row_refuses_and_keeps_scrubbed_state(self, user):
        """A scrubbed account refuses with no write and keeps its scrub."""
        from quickscale_modules_auth._anonymization import anonymize_account

        User = get_user_model()
        form = ProfileUpdateForm(
            {"first_name": "Updated", "last_name": "Name"},
            instance=user,
        )
        assert form.is_valid()
        anonymize_account(
            user,
            original_email=user.email,
            original_name=user.get_full_name(),
            original_username=user.username,
            email_verified=True,
        )
        with pytest.raises(ValidationError):
            form.save()
        stored = User.objects.get(pk=user.pk)
        assert stored.first_name == ""
        assert stored.last_name == ""
        assert stored.username == f"deleted-{user.pk}"
        assert stored.email == f"deleted-{user.pk}@invalid"
        assert stored.is_active is False
        assert not stored.has_usable_password()

    def test_missing_row_refuses_and_creates_no_row(self, user):
        """A deleted row refuses instead of inserting a replacement."""
        User = get_user_model()
        form = ProfileUpdateForm(
            {"first_name": "Updated", "last_name": "Name"},
            instance=user,
        )
        assert form.is_valid()
        pk = user.pk
        User.objects.filter(pk=pk).delete()
        remaining = User.objects.count()
        with pytest.raises(ValidationError):
            form.save()
        assert not User.objects.filter(pk=pk).exists()
        assert User.objects.count() == remaining


@pytest.mark.django_db(transaction=True)
class TestProfileUpdateFormPersistenceBoundary:
    """PostgreSQL transaction controls for the profile write boundary."""

    @staticmethod
    def _create_user():
        return get_user_model().objects.create_user(
            username="profile-boundary",
            email="profile-boundary@example.com",
            password="ProfileBoundary123!",
            first_name="Test",
            last_name="User",
        )

    def test_aborted_transaction_rolls_back_and_resubmission_writes_names(self):
        """A rolled-back write leaves the row unchanged; a retry updates names."""
        User = get_user_model()
        user = self._create_user()
        form = ProfileUpdateForm(
            {"first_name": "Updated", "last_name": "Name"},
            instance=user,
        )
        assert form.is_valid()

        class _Abort(Exception):
            pass

        with pytest.raises(_Abort):
            with transaction.atomic():
                form.save()
                raise _Abort

        stored = User.objects.get(pk=user.pk)
        assert stored.first_name == "Test"
        assert stored.last_name == "User"

        User.objects.filter(pk=user.pk).update(
            password="pbkdf2_sha256$authoritative",
            email="authoritative@example.com",
            username="authoritative-user",
        )
        resubmitted = ProfileUpdateForm(
            {"first_name": "Updated", "last_name": "Name"},
            instance=stored,
        )
        assert resubmitted.is_valid()
        resubmitted.save()
        updated = User.objects.get(pk=user.pk)
        assert updated.first_name == "Updated"
        assert updated.last_name == "Name"
        assert updated.password == "pbkdf2_sha256$authoritative"
        assert updated.email == "authoritative@example.com"
        assert updated.username == "authoritative-user"

    def test_lost_response_resubmission_leaves_only_permitted_fields_changed(self):
        """A committed write whose response is lost keeps later changes intact."""
        User = get_user_model()
        user = self._create_user()
        stale = User.objects.get(pk=user.pk)
        first = ProfileUpdateForm(
            {"first_name": "Retry", "last_name": "Profile"},
            instance=user,
        )
        assert first.is_valid()
        first.save()

        User.objects.filter(pk=user.pk).update(
            password="pbkdf2_sha256$authoritative",
            email="authoritative@example.com",
            username="authoritative-user",
        )
        retry = ProfileUpdateForm(
            {"first_name": "Retry", "last_name": "Profile"},
            instance=stale,
        )
        assert retry.is_valid()
        retry.save()

        stored = User.objects.get(pk=user.pk)
        assert stored.first_name == "Retry"
        assert stored.last_name == "Profile"
        assert stored.password == "pbkdf2_sha256$authoritative"
        assert stored.email == "authoritative@example.com"
        assert stored.username == "authoritative-user"

    def test_resubmission_after_deactivation_makes_no_write(self):
        """A retry after deactivation leaves the stored row unchanged."""
        User = get_user_model()
        user = self._create_user()
        stale = User.objects.get(pk=user.pk)
        first = ProfileUpdateForm(
            {"first_name": "First", "last_name": "Save"},
            instance=user,
        )
        assert first.is_valid()
        first.save()

        User.objects.filter(pk=user.pk).update(is_active=False)
        retry = ProfileUpdateForm(
            {"first_name": "Retry", "last_name": "Write"},
            instance=stale,
        )
        assert retry.is_valid()
        with pytest.raises(ValidationError):
            retry.save()

        stored = User.objects.get(pk=user.pk)
        assert stored.is_active is False
        assert stored.first_name == "First"
        assert stored.last_name == "Save"


@pytest.mark.django_db
class TestSignupForm:
    """Tests for SignupForm"""

    def test_form_initialization(self):
        """Test form can be initialized without circular import"""
        # This test ensures no circular import occurs during form instantiation
        form = SignupForm()
        assert form is not None

    def test_form_has_signup_method(self):
        """Test form has required signup method for allauth integration"""
        form = SignupForm()
        assert hasattr(form, "signup")
        assert callable(form.signup)

    def test_signup_hook_accepts_the_allauth_call(self):
        """The post-signup hook is a no-op the allauth integration can call."""
        form = SignupForm()
        assert form.signup(None, None) is None

    def test_form_styles_every_declared_field(self):
        """A subclass's fields receive the shared form-control class."""

        class FieldedSignupForm(SignupForm):
            nickname = forms.CharField()

        form = FieldedSignupForm()
        assert form.fields["nickname"].widget.attrs["class"] == "form-control"


@pytest.mark.django_db
class TestPasswordChangeForm:
    """Tests for PasswordChangeForm"""

    def test_form_styles_every_field(self, user):
        """Every password field receives the shared form-control class."""
        form = PasswordChangeForm(user=user)
        assert form.fields
        assert all(
            field.widget.attrs["class"] == "form-control"
            for field in form.fields.values()
        )
