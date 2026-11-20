"""Audit-reference helpers shared by the orgs admin and VIEW-AS records."""

from __future__ import annotations


def organization_audit_ref(org_id: object) -> str:
    """Return a stable organization reference that survives log redaction.

    A full UUID or a token-shaped name or slug is replaced by the shipped
    redaction policy.  The first 18 characters of the UUID carry 16 hex
    digits, stay below the 20-character token threshold, and remain stable
    and non-secret; the full identifier stays in the structured extras for
    handlers that retain them.
    """
    return str(org_id)[:18]
