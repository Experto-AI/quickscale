"""Organization-media purge executor for blog.

Blog declares its organization-owned uploads through a ``DELETE_FILE``
removal obligation.  The purge boundary runs this app-owned hook after the row
transaction commits, so a failed object delete fails the command and a re-run
heals it through the purge tombstone; the hook is idempotent and never touches
a row.  Author avatars are user-owned and stay on the account-deletion path
(``_anonymization``).
"""

from __future__ import annotations

from typing import Any

from quickscale_modules_blog import _storage


def delete_organization_media(organization_id: Any) -> None:
    """Delete every object under the organization's blog media prefix."""
    _storage.deletion_services().delete_organization_media(
        organization_id,
        module_name="blog",
    )
