"""Organizations module exceptions.

Every organizations exception derives from :class:`OrgsError`, so the
module's error surface has one base.  ``current_org.py`` re-exports
``CurrentOrgError`` for the callers that import it from the current-org
contract module; ``services.py`` re-exports every class here that a caller
may catch.
"""

from __future__ import annotations

__all__ = [
    "CurrentOrgError",
    "InvitationNotFoundError",
    "InvitationThrottledError",
    "MembershipNotFoundError",
    "OrgsError",
    "OrgsValidationError",
    "RequestBodyTooLargeError",
]


class OrgsError(Exception):
    """Base error for organizations module operations."""


class CurrentOrgError(OrgsError):
    """Raised when strict org access is required but no org context is set."""


class OrgsValidationError(OrgsError):
    """A service refused the submitted values, with field-shaped messages.

    The HTML and JSON adapters render ``errors`` through their own response
    shapes; the error never reaches a client as an unshaped server error.
    """

    status_code = 400
    default_code = "validation_error"

    def __init__(
        self,
        errors: dict[str, list[str]],
        message: str = "Invalid input.",
    ) -> None:
        super().__init__(message)
        self.errors = errors

    def first_message(self, *, fallback: str) -> str:
        """Return the first field message, or *fallback* when none is set."""
        for messages in self.errors.values():
            if messages:
                return messages[0]
        return fallback


class InvitationNotFoundError(OrgsError):
    """The requested pending invitation does not exist for this organization."""

    status_code = 404
    default_code = "not_found"


class MembershipNotFoundError(OrgsError):
    """The requested membership does not exist for this organization."""

    status_code = 404
    default_code = "not_found"


class InvitationThrottledError(OrgsError):
    """The invitation write was rolled back because its throttle refused it."""

    status_code = 429
    default_code = "throttled"


class RequestBodyTooLargeError(OrgsError):
    """A supplied request body exceeded the shared in-memory request limit."""

    status_code = 413
    default_code = "request_too_large"
    default_detail = "Request body too large."
