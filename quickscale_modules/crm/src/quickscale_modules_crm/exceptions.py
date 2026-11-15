"""CRM module exceptions.

Every CRM exception derives from :class:`CrmError`, so the module's error
surface has one base.  An API-facing subclass declares its HTTP status and
stable code on the class; the one QuickScale exception handler in
``quickscale_core.runtime`` renders it (Module Conventions rules 9 and 10).
"""

from __future__ import annotations

__all__ = ["CrmConflictError", "CrmError"]


class CrmError(Exception):
    """Base error for CRM module operations."""


class CrmConflictError(CrmError):
    """A CRM write refused because a row still references its target.

    ``delete_record`` raises this instead of leaking Django's
    ``ProtectedError``, so the shared handler answers ``409`` in rule 9's
    error shape.
    """

    status_code = 409
    default_code = "crm_conflict"
