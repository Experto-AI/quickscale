"""Admin configuration for the QuickScale social module.

Social admin uses ``TenantModelAdmin`` (imported from
``quickscale_modules_orgs.admin``) for per-org scoping with both
ContextVar and DB-level ``app.current_org_id`` propagation.

Organization resolution follows a three-priority source order:
  1. **VIEW-AS debug session** — superuser override (resolved via
     ``quickscale_modules_orgs._debug.get_debug_as_org``).
  2. **Explicit request selection** — the ``organization`` POST field
     (add/change form submission) or the ``organization__id__exact`` GET
     parameter (changelist list filter).  The selection is authorized before
     it is persisted to ``ACTIVE_ORG_SESSION_KEY`` so subsequent requests
     remember the choice.
  3. **Session persistence** — ``ACTIVE_ORG_SESSION_KEY`` from a prior
     explicit selection, authorized again on every request; a nonexistent or
     malformed retained selection is cleared, while a valid SaaS workspace
     selection stays available to the tenant routes even when admin use is
     refused.

In SaaS mode only the platform operator may resolve an organization scope;
outside SaaS a non-operator must hold a membership in the selected
organization.  When those sources resolve no org, a platform operator falls
back to the System organization, or to the sole non-personal organization, and
sees an "organization not selected" notice.  A denied or stale selection keeps
the fail-closed behavior (empty result set).

``_org_db_context`` (shared from ``quickscale_modules_orgs.admin``) wraps
every admin view in ``org_scope()`` which internally handles both the
ContextVar and ``SET LOCAL app.current_org_id`` inside
``transaction.atomic()``, ensuring RLS-protected tables are visible.

The ``/admin/`` path remains exempt from ``TenantMiddleware``, so the
ContextVar and DB parameter are populated here rather than by middleware.
The shared runtime role is NOT granted an operator-bypass RLS policy.
"""

from __future__ import annotations

from typing import Any

from django.contrib import admin
from django.http import HttpRequest

from quickscale_modules_orgs.admin import TenantModelAdmin

from quickscale_modules_social.models import SocialEmbed, SocialLink


class _SocialCacheInvalidationAdmin(TenantModelAdmin):
    """Tenant admin that clears social cache partitions after a bulk delete.

    Django's ``delete_selected`` action deletes through ``delete_queryset``,
    which bypasses the model instance ``delete()`` hook.  Capture the affected
    organizations before their rows disappear, then purge those partitions
    through the model so the invalidation stays commit-aware and shared with
    the single-object path.
    """

    def delete_queryset(self, request: HttpRequest, queryset: Any) -> None:
        organization_ids = list(
            queryset.order_by().values_list("organization_id", flat=True).distinct()
        )
        super().delete_queryset(request, queryset)
        queryset.model.invalidate_cache_for_organizations(organization_ids)


# ---------------------------------------------------------------------------
# Registered admin classes
# ---------------------------------------------------------------------------


@admin.register(SocialLink)
class SocialLinkAdmin(_SocialCacheInvalidationAdmin):
    """Admin workflow for curated link-tree records (per-org scoped)."""

    list_display = [
        "title",
        "organization",
        "provider_name",
        "is_published",
        "display_order",
        "updated_at",
    ]
    list_filter = ["organization", "provider_name", "is_published"]
    search_fields = ["title", "description", "url", "normalized_url"]
    readonly_fields = ["normalized_url", "created_at", "updated_at"]
    ordering = ["display_order", "title", "pk"]

    fieldsets = [
        (
            "Link details",
            {
                "fields": [
                    "title",
                    "description",
                    "organization",
                    "provider_name",
                    "url",
                    "is_published",
                    "display_order",
                ]
            },
        ),
        (
            "Normalized record",
            {
                "fields": ["normalized_url", "created_at", "updated_at"],
                "classes": ["collapse"],
            },
        ),
    ]


@admin.register(SocialEmbed)
class SocialEmbedAdmin(_SocialCacheInvalidationAdmin):
    """Admin workflow for curated embed-capable records (per-org scoped)."""

    list_display = [
        "title",
        "organization",
        "provider_name",
        "resolution_status",
        "is_published",
        "display_order",
        "last_resolution_attempt_at",
        "updated_at",
    ]
    list_filter = ["organization", "provider_name", "resolution_status", "is_published"]
    search_fields = [
        "title",
        "description",
        "url",
        "normalized_url",
        "resolution_error",
        "resolved_embed_url",
    ]
    readonly_fields = [
        "resolution_status",
        "resolution_error",
        "last_resolution_attempt_at",
        "last_resolved_at",
        "normalized_url",
        "resolved_embed_url",
        "resolved_thumbnail_url",
        "resolved_width",
        "resolved_height",
        "resolved_thumbnail_width",
        "resolved_thumbnail_height",
        "created_at",
        "updated_at",
    ]
    ordering = ["display_order", "title", "pk"]

    fieldsets = [
        (
            "Embed details",
            {
                "fields": [
                    "title",
                    "description",
                    "organization",
                    "provider_name",
                    "url",
                    "is_published",
                    "display_order",
                ]
            },
        ),
        (
            "Resolution status",
            {
                "fields": [
                    "resolution_status",
                    "resolution_error",
                    "last_resolution_attempt_at",
                    "last_resolved_at",
                ]
            },
        ),
        (
            "Resolved metadata",
            {
                "fields": [
                    "normalized_url",
                    "resolved_embed_url",
                    "resolved_thumbnail_url",
                    "resolved_width",
                    "resolved_height",
                    "resolved_thumbnail_width",
                    "resolved_thumbnail_height",
                    "created_at",
                    "updated_at",
                ],
                "classes": ["collapse"],
            },
        ),
    ]
