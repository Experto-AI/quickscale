"""Forms module exceptions.

Every Forms exception derives from :class:`FormsError`, so the module's error
surface has one base (Module Conventions rule 10).
"""

from __future__ import annotations

__all__ = [
    "FormNotFoundError",
    "FormsError",
    "FormsValidationError",
]


class FormsError(Exception):
    """Base error for Forms module operations."""


class FormsValidationError(FormsError):
    """A submitted payload failed the form's field validation.

    Carries the field-to-messages mapping the API adapter renders through
    the shared error shape.  The adapter catches this error; it never
    reaches a client as an unshaped server error.
    """

    def __init__(self, errors: dict[str, list[str]]) -> None:
        super().__init__("Invalid input.")
        self.errors = errors


class FormNotFoundError(FormsError):
    """The requested form, or submission, is not visible to this request."""

    status_code = 404
    default_code = "not_found"
