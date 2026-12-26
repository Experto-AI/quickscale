"""Shared slug-history and publication bookkeeping for tenant content."""

from __future__ import annotations

from typing import Any, NamedTuple

from django.utils import timezone


def _normalized_update_fields(
    update_fields: set[str] | list[str] | tuple[str, ...] | None,
) -> set[str] | None:
    """Return the caller's ``update_fields`` as a mutable set, or ``None``."""
    return None if update_fields is None else set(update_fields)


def _previous_publication_row(
    instance: Any, update_fields: set[str] | None
) -> dict[str, Any] | None:
    """Return the stored slug, status and publication timestamp for a row."""
    if instance.pk is None:
        return None
    if not (
        update_fields is None
        or "slug" in update_fields
        or "status" not in update_fields
        or "published_at" not in update_fields
        or not instance.ever_published
    ):
        return None
    return (
        type(instance)
        .all_objects.filter(pk=instance.pk)
        .values("slug", "status", "published_at")
        .first()
    )


def _append_previous_slug(
    instance: Any, previous_slug: str | None, update_fields: set[str] | None
) -> None:
    """Keep the stored slug in ``slug_history`` when the slug is being written.

    A partial save that does not write ``slug`` must not record the in-memory
    slug of an unsaved title as a history entry.
    """
    if update_fields is not None and "slug" not in update_fields:
        return
    if not previous_slug or previous_slug == instance.slug:
        return
    history = list(instance.slug_history or [])
    if previous_slug in history:
        return
    history.append(previous_slug)
    instance.slug_history = history
    if update_fields is not None:
        update_fields.add("slug_history")


def _mark_ever_published(instance: Any, update_fields: set[str] | None) -> None:
    """Record the durable publication marker when it is not already present."""
    if instance.ever_published:
        return
    instance.ever_published = True
    if update_fields is not None:
        update_fields.add("ever_published")


def _infer_legacy_marker(
    instance: Any,
    previous_published_at: Any,
    update_fields: set[str] | None,
    published_at_written: bool,
) -> None:
    """Keep the marker for a legacy row whose timestamp is publication evidence."""
    staged_published_at = instance.published_at if published_at_written else None
    if staged_published_at is not None or previous_published_at is not None:
        _mark_ever_published(instance, update_fields)


class _PublicationObservation(NamedTuple):
    """Which observation wins for each field a save may write."""

    status_written: bool
    published_at_written: bool
    effective_status: Any
    effective_published_at: Any
    previous_published_at: Any


def _publication_observation(
    instance: Any,
    previous: dict[str, Any] | None,
    update_fields: set[str] | None,
) -> _PublicationObservation:
    """Resolve written fields against the persisted row, before any mutation."""
    status_written = update_fields is None or "status" in update_fields
    published_at_written = update_fields is None or "published_at" in update_fields
    previous_status = previous["status"] if previous else None
    previous_published_at = previous["published_at"] if previous else None
    effective_status = (
        instance.status if status_written or previous is None else previous_status
    )
    effective_published_at = (
        instance.published_at
        if published_at_written or previous is None
        else previous_published_at
    )
    return _PublicationObservation(
        status_written=status_written,
        published_at_written=published_at_written,
        effective_status=effective_status,
        effective_published_at=effective_published_at,
        previous_published_at=previous_published_at,
    )


def _apply_published_transition(
    instance: Any,
    observation: _PublicationObservation,
    update_fields: set[str] | None,
    published_value: str,
) -> None:
    """Stamp the first publication and record the marker for a published row."""
    if observation.effective_status != published_value:
        return
    if not observation.effective_published_at and (
        observation.status_written or instance.pk is None
    ):
        instance.published_at = timezone.now()
        if update_fields is not None:
            update_fields.add("published_at")
    _mark_ever_published(instance, update_fields)


def _apply_publication_markers(
    instance: Any,
    previous: dict[str, Any] | None,
    update_fields: set[str] | None,
    published_value: str,
    infer_publication_from_date: bool,
) -> None:
    """Set the first-publish timestamp and the durable publication marker.

    A save that does not write ``status`` decides from the persisted row: a
    status staged only in memory never publishes through that save, and a
    staged ``published_at`` the save does not write is not evidence of
    publication either. Only a save that writes ``status`` (or creates the
    row) stamps the first-publish timestamp.
    """
    observation = _publication_observation(instance, previous, update_fields)
    _apply_published_transition(instance, observation, update_fields, published_value)

    # A pre-marker row carries its publication timestamp but not the marker.
    # The persisted timestamp is evidence even when this save clears it; a
    # merely staged timestamp the save does not write is not.
    if infer_publication_from_date:
        _infer_legacy_marker(
            instance,
            observation.previous_published_at,
            update_fields,
            observation.published_at_written or previous is None,
        )


def prepare_publication_state(
    instance: Any,
    update_fields: set[str] | list[str] | tuple[str, ...] | None,
    *,
    published_value: str,
    infer_publication_from_date: bool = True,
) -> set[str] | None:
    """Apply shared slug-history and publication bookkeeping before a save.

    Tenant content models (blog posts, listings) keep every previous slug for
    a permanent redirect and record the first publish once.  A save whose
    ``update_fields`` omits ``status`` follows the persisted status, so a
    status staged only in memory records no publication. Disable date inference
    for rows that can carry an external publication date before going live here.
    The instance must
    expose ``pk``, ``slug``, ``slug_history``, ``status``, ``published_at``,
    ``ever_published``, and an ``all_objects`` manager.  Returns the normalized
    ``update_fields`` set, or ``None`` when the caller did not pass one.
    """
    normalized = _normalized_update_fields(update_fields)
    previous = _previous_publication_row(instance, normalized)
    previous_slug = previous["slug"] if previous else None
    _append_previous_slug(instance, previous_slug, normalized)
    _apply_publication_markers(
        instance, previous, normalized, published_value, infer_publication_from_date
    )
    return normalized
