"""Listings' seam into the storage module's public services (rule 4).

Listings declares ``storage`` in ``required_modules`` (rule 5), so the required
module is imported directly and asked only ``is_enabled()`` (rule 43); call
sites keep their own local fallback while storage is switched off, and never
read a storage setting.  The deletion seam is separate because a purge has to
delete the owner-scoped objects whether storage's public surface is on or off.
"""

from __future__ import annotations

from typing import Any


def storage_services() -> Any | None:
    """Return storage's public service module, or ``None`` while storage is off.

    The import stays lazy so listings stays importable without storage on the
    Python path, and the required module's ``is_enabled()`` is the only
    question (rule 43).  Call sites fall back to their own local behavior when
    this returns ``None``, and never read a storage setting.
    """
    import quickscale_modules_storage.services as services

    if not services.is_enabled():
        return None
    return services


def media_helpers() -> Any:
    """Return storage's pure media helpers regardless of enablement.

    The format and owner helpers read no setting, so the local fallback uses
    them even while storage is switched off; the import stays lazy so the
    module stays importable without storage on the Python path.
    """
    import quickscale_modules_storage.services as services

    return services


def deletion_services() -> Any:
    """Return storage's public service module for post-removal media cleanup.

    Unlike the read and upload paths, cleanup is not a public-URL question:
    the owner-scoped objects exist whether the module is switched on or off,
    and storage's service deletes from the project's default media storage or
    its selected cloud backend.  The import stays lazy like the seam above.
    """
    import quickscale_modules_storage.services as services

    return services
