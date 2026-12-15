"""Custom forms for authentication"""

from typing import Any

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordChangeForm as DjangoPasswordChangeForm
from django.core.exceptions import ValidationError

User = get_user_model()


class SignupForm(forms.Form):
    """Custom signup form for django-allauth integration

    WARNING: Do NOT inherit from allauth.account.forms.SignupForm directly.
    This causes a circular import because allauth loads this form during initialization
    before its own forms module is fully loaded.

    Instead, define form fields directly and let allauth handle the integration.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Add custom CSS classes for styling
        for field_name, field in self.fields.items():
            field.widget.attrs["class"] = "form-control"

    def signup(self, request: Any, user: Any) -> None:
        """Called by allauth after user creation"""
        # Add any custom post-signup logic here
        pass


class PasswordChangeForm(DjangoPasswordChangeForm):
    """Custom password change form with validation"""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Add custom CSS classes for styling
        for field_name, field in self.fields.items():
            field.widget.attrs["class"] = "form-control"


class ProfileUpdateForm(forms.ModelForm):
    """Form for updating user profile information.

    The account's email address is deliberately absent: django-allauth owns
    the address identity (``EmailAddress`` rows and verification), so an email
    change runs through its address-management page instead of writing
    ``User.email`` directly and leaving the old address usable for login and
    password reset.
    """

    class Meta:
        model = User
        fields = ["first_name", "last_name"]
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
        }

    def save(self, commit: bool = True) -> Any:
        """Persist only the declared profile fields on an active account.

        ``commit=False`` keeps the base form's unsaved-instance behavior.
        A committed write issues one update over the declared model fields,
        filtered to the instance's row while it is still active, so a stale
        instance cannot overwrite a concurrent password, email, username or
        deactivation change.  A missing or inactive row refuses with a
        non-field ``ValidationError`` and no row change; the instance is then
        refreshed from the stored row.
        """
        if not commit:
            return super().save(commit=False)
        write_fields = list(self.Meta.fields)
        values = {field: self.cleaned_data[field] for field in write_fields}
        updated = self._meta.model._default_manager.filter(
            pk=self.instance.pk,
            is_active=True,
        ).update(**values)
        if updated != 1:
            raise ValidationError(
                "This profile cannot be saved because the account is no longer active.",
                code="inactive_account",
            )
        self.instance.refresh_from_db()
        return self.instance
