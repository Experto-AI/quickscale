"""Organization-media purge executor for listings.

Listings declares its organization-owned featured images through a
``DELETE_FILE`` removal obligation.  The purge boundary runs this app-owned
hook after the row transaction commits, so a failed object delete fails the
command and a re-run heals it through the purge tombstone; the hook is
idempotent and never touches a row.
"""

from __future__ import annotations

from typing import Any

from quickscale_modules_listings import _storage


def delete_organization_media(organization_id: Any) -> None:
    """Delete every object under the organization's listings media prefix."""
    _storage.deletion_services().delete_organization_media(
        organization_id,
        module_name="listings",
    )
