"""Public service surface for the QuickScale listings module.

Module Conventions rule 4: another module uses listings only through this
file, and rule 23: exactly ``__all__`` below is the module's public service
surface, public functions take keyword-only parameters after at most one
leading subject, and a service that cannot do what it was asked raises
:class:`ListingsError` (rule 10).

The publish operation takes its organization explicitly from the caller and
never resolves the ambient tenant context or the System organization on the
caller's behalf; it never reads another module's settings.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any, NoReturn

from django.conf import settings
from django.db import DatabaseError, DataError, transaction
from django.db.models import Field, Model
from django.utils.text import slugify

from .exceptions import (
    ListingPublishConflictError,
    ListingPublishError,
    ListingPublishValidationError,
    ListingsError,
)
from .models import Listing


def is_enabled() -> bool:
    """Return whether the module is enabled by ``QS_LISTINGS_ENABLED``.

    Rule 4: the question a caller asks before using an optional module;
    rule 3: the declared setting is read directly, with no default.
    """
    return bool(settings.QS_LISTINGS_ENABLED)


__all__ = [
    "ListingsError",
    "create_published_listing_from_payload",
    "is_enabled",
]

logger = logging.getLogger(__name__)


def _declared_max_length(model: type[Model], field_name: str) -> int | None:
    """Return a model field's declared maximum length, if it declares one."""
    max_length = getattr(model._meta.get_field(field_name), "max_length", None)
    return max_length if isinstance(max_length, int) else None


def _max_length_error(max_length: int) -> str:
    """Return the shared field error for a value above its model bound."""
    return f"Must be {max_length} characters or fewer"


def _generated_slug_error(
    slug: str,
    *,
    model: type[Model],
    field_name: str,
    source_field: str,
) -> dict[str, str] | None:
    """Return a field error when a generated slug exceeds its model bound."""
    max_length = _declared_max_length(model, field_name)
    if max_length is not None and len(slug) > max_length:
        return {
            source_field: (f"Must generate a slug of {max_length} characters or fewer")
        }
    return None


def _price_bounds(model: type[Model]) -> tuple[Decimal, Decimal]:
    """Return the inclusive range a model's decimal price column can store."""
    field = model._meta.get_field("price")
    max_digits = getattr(field, "max_digits", None)
    decimal_places = getattr(field, "decimal_places", None)
    if not isinstance(max_digits, int) or not isinstance(decimal_places, int):
        # A non-decimal column declares no finite range to enforce here; a
        # database rejection still surfaces through the write's DataError
        # handling as the module's publish error, not an unhandled exception.
        return Decimal(0), Decimal("Infinity")
    quantum = Decimal(1).scaleb(-decimal_places)
    return Decimal(0), Decimal(10) ** (max_digits - decimal_places) - quantum


def _price_range_message(bounds: tuple[Decimal, Decimal]) -> str:
    """Return the shared field error for a price outside its column's range."""
    minimum, maximum = bounds
    return f"Must be between {minimum} and {maximum}"


def _data_error_names_price_column(exc: DataError) -> bool:
    """Return whether a database error's message names the price column."""
    field = Listing._meta.get_field("price")
    column = (field.column if isinstance(field, Field) else None) or "price"
    return re.search(rf"\b{re.escape(column)}\b", str(exc), re.IGNORECASE) is not None


def _parse_price(price: Any, errors: dict[str, str]) -> Decimal | None:
    """Parse a payload price, recording a field error when it is invalid."""
    if isinstance(price, bool):
        errors["price"] = "Must be a number or numeric string"
        return None
    try:
        parsed_price = Decimal(str(price))
    except InvalidOperation, TypeError, ValueError:
        errors["price"] = "Must be a number or numeric string"
        return None
    if not parsed_price.is_finite():
        errors["price"] = "Must be a finite number"
        return None
    bounds = _price_bounds(Listing)
    if parsed_price < bounds[0] or parsed_price > bounds[1]:
        errors["price"] = _price_range_message(bounds)
        return None
    return parsed_price


def _validate_payload(
    payload: Mapping[str, Any],
    errors: dict[str, str],
) -> tuple[Any, Any, Any, Decimal | None]:
    """Validate payload fields, recording errors and returning the raw values."""
    title = payload.get("title")
    if not isinstance(title, str) or not title.strip():
        errors["title"] = "This field is required"
    elif not slugify(title.strip()):
        errors["title"] = "Must include at least one letter or number"
    else:
        title_max_length = _declared_max_length(Listing, "title")
        if title_max_length is not None and len(title.strip()) > title_max_length:
            errors["title"] = _max_length_error(title_max_length)

    description = payload.get("description")
    if not isinstance(description, str) or not description.strip():
        errors["description"] = "This field is required"

    location = payload.get("location")
    if location is not None and not isinstance(location, str):
        errors["location"] = "Must be a string"
    elif isinstance(location, str):
        location_max_length = _declared_max_length(Listing, "location")
        if (
            location_max_length is not None
            and len(location.strip()) > location_max_length
        ):
            errors["location"] = _max_length_error(location_max_length)

    price = payload.get("price")
    parsed_price = _parse_price(price, errors) if price is not None else None
    return title, description, location, parsed_price


def _raise_publish_data_error(exc: DataError, parsed_price: Decimal | None) -> NoReturn:
    """Translate a database price rejection into the module's publish error."""
    # Only a failure the payload's price explains is a field error: a
    # parsed price outside its column's bounds, or an error naming the
    # column. Every other DataError is an unexpected write failure, not a
    # price validation failure, so it must not be reported as one.
    bounds = _price_bounds(Listing)
    price_outside_bounds = parsed_price is not None and (
        parsed_price < bounds[0] or parsed_price > bounds[1]
    )
    if price_outside_bounds or _data_error_names_price_column(exc):
        logger.exception("Database rejected the listing price")
        raise ListingPublishValidationError(
            {"price": _price_range_message(bounds)}
        ) from exc
    logger.exception("Unexpected database error while publishing listing")
    raise ListingPublishError("Unable to publish listing") from exc


def _raise_publish_database_error(
    exc: DatabaseError,
    *,
    organization: Any,
    generated_slug: str,
) -> NoReturn:
    """Translate a database failure, rechecking the slug conflict first."""
    # The write ran in its own savepoint, so the conflict lookup below runs
    # on a usable transaction even when the caller is inside atomic().
    if Listing.objects.filter(organization=organization, slug=generated_slug).exists():
        raise ListingPublishConflictError(
            "Listing already exists for generated slug"
        ) from exc
    logger.exception("Unexpected database error while publishing listing")
    raise ListingPublishError("Unable to publish listing") from exc


def create_published_listing_from_payload(
    payload: Mapping[str, Any],
    *,
    organization: Any,
) -> Listing:
    """Create and return a published listing from validated API payload.

    The caller passes *organization* explicitly (rule 23): the service never
    resolves the ambient tenant context or the System organization, so a
    caller that omits the organization is refused rather than writing public
    content into the System org.
    """
    errors: dict[str, str] = {}
    title, description, location, parsed_price = _validate_payload(payload, errors)
    if errors:
        raise ListingPublishValidationError(errors)

    title_text = str(title).strip()
    description_text = str(description).strip()
    generated_slug = slugify(title_text)
    slug_error = _generated_slug_error(
        generated_slug,
        model=Listing,
        field_name="slug",
        source_field="title",
    )
    if slug_error is not None:
        raise ListingPublishValidationError(slug_error)

    if Listing.objects.filter(organization=organization, slug=generated_slug).exists():
        raise ListingPublishConflictError("Listing already exists for generated slug")

    try:
        with transaction.atomic():
            listing = Listing.objects.create(
                title=title_text,
                slug=generated_slug,
                description=description_text,
                location=location.strip() if isinstance(location, str) else "",
                price=parsed_price,
                status=Listing.Status.PUBLISHED,
                organization=organization,
            )
    except DataError as exc:
        _raise_publish_data_error(exc, parsed_price)
    except DatabaseError as exc:
        _raise_publish_database_error(
            exc,
            organization=organization,
            generated_slug=generated_slug,
        )

    return listing
