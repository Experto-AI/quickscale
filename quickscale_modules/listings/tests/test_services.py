"""Tests for listings' public service surface (Module Conventions rules 4, 23)."""

from __future__ import annotations

import inspect
import logging
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.test import override_settings

from quickscale_modules_listings import services
from quickscale_modules_listings.exceptions import (
    ListingPublishConflictError,
    ListingPublishError,
    ListingPublishValidationError,
    ListingsError,
)
from quickscale_modules_listings.models import Listing

#: Exactly the names rule 23 makes the module's public service surface.
SERVICE_SURFACE = [
    "ListingsError",
    "create_published_listing_from_payload",
    "is_enabled",
]


def test_services_publishes_exactly_the_declared_surface() -> None:
    """``__all__`` is the module's public surface, and nothing else is public."""
    assert services.__all__ == SERVICE_SURFACE
    for name in SERVICE_SURFACE:
        assert hasattr(services, name), f"{name} is missing from services.py"


def test_services_reexports_the_module_error_base() -> None:
    """Rule 10: ``services.py`` re-exports the one ``ListingsError`` base."""
    assert services.ListingsError is ListingsError


def test_publish_service_takes_one_subject_then_keyword_only() -> None:
    """Rule 23: at most one leading subject; every other argument is keyword-only."""
    parameters = list(
        inspect.signature(
            services.create_published_listing_from_payload
        ).parameters.values()
    )

    assert parameters[0].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert all(
        parameter.kind is inspect.Parameter.KEYWORD_ONLY for parameter in parameters[1:]
    )
    organization = next(
        parameter for parameter in parameters if parameter.name == "organization"
    )
    assert organization.kind is inspect.Parameter.KEYWORD_ONLY
    assert organization.default is inspect.Parameter.empty


def test_publish_service_requires_an_explicit_organization() -> None:
    """Rule 23: omitting the organization is a TypeError, never a System-org write."""
    with pytest.raises(TypeError):
        services.create_published_listing_from_payload(
            {"title": "Sea View Flat", "description": "Two rooms"}
        )


@pytest.mark.django_db
class TestCreatePublishedListingFromPayload:
    """The publish operation answers through the module's own error classes."""

    def test_creates_a_published_listing_scoped_to_the_organization(
        self,
        org,
    ) -> None:
        from quickscale_modules_orgs.current_org import org_scope

        with org_scope(org):
            listing = services.create_published_listing_from_payload(
                {
                    "title": "Sea View Flat",
                    "description": "Two rooms",
                    "price": "250.00",
                },
                organization=org,
            )

        assert listing.slug == "sea-view-flat"
        assert listing.status == Listing.Status.PUBLISHED
        assert listing.price == Decimal("250.00")
        assert listing.organization == org

    def test_invalid_payload_raises_the_module_validation_error(
        self,
        org,
    ) -> None:
        with pytest.raises(ListingPublishValidationError) as error:
            services.create_published_listing_from_payload(
                {},
                organization=org,
            )

        assert error.value.errors == {
            "title": "This field is required",
            "description": "This field is required",
        }

    def test_title_at_the_model_bound_creates_a_listing(
        self,
        org,
    ) -> None:
        from quickscale_modules_orgs.current_org import org_scope

        title_max_length = Listing._meta.get_field("title").max_length
        slug_max_length = Listing._meta.get_field("slug").max_length
        title = "a" * title_max_length

        with org_scope(org):
            listing = services.create_published_listing_from_payload(
                {"title": title, "description": "Body text"},
                organization=org,
            )

        assert listing.title == title
        assert len(listing.slug) == title_max_length
        assert len(listing.slug) <= slug_max_length

    def test_title_over_the_model_bound_raises_the_module_validation_error(
        self,
        org,
    ) -> None:
        title_max_length = Listing._meta.get_field("title").max_length

        with pytest.raises(ListingPublishValidationError) as error:
            services.create_published_listing_from_payload(
                {
                    "title": "a" * (title_max_length + 1),
                    "description": "Body text",
                },
                organization=org,
            )

        assert error.value.errors == {
            "title": f"Must be {title_max_length} characters or fewer"
        }

    def test_location_at_the_model_bound_creates_a_listing(
        self,
        org,
    ) -> None:
        from quickscale_modules_orgs.current_org import org_scope

        location_max_length = Listing._meta.get_field("location").max_length
        location = "a" * location_max_length

        with org_scope(org):
            listing = services.create_published_listing_from_payload(
                {
                    "title": "Bounded Location",
                    "description": "Body text",
                    "location": location,
                },
                organization=org,
            )

        assert listing.location == location

    def test_location_over_the_model_bound_raises_the_module_validation_error(
        self,
        org,
    ) -> None:
        location_max_length = Listing._meta.get_field("location").max_length

        with pytest.raises(ListingPublishValidationError) as error:
            services.create_published_listing_from_payload(
                {
                    "title": "Bounded Location",
                    "description": "Body text",
                    "location": "a" * (location_max_length + 1),
                },
                organization=org,
            )

        assert error.value.errors == {
            "location": f"Must be {location_max_length} characters or fewer"
        }

    def test_generated_slug_over_the_model_bound_raises_the_module_validation_error(
        self,
        org,
    ) -> None:
        slug_max_length = Listing._meta.get_field("slug").max_length
        generated_slug = "x" * (slug_max_length + 1)

        with patch.object(
            services,
            "slugify",
            side_effect=["valid-title", generated_slug],
        ):
            with pytest.raises(ListingPublishValidationError) as error:
                services.create_published_listing_from_payload(
                    {"title": "Valid Title", "description": "Body text"},
                    organization=org,
                )

        assert error.value.errors == {
            "title": (f"Must generate a slug of {slug_max_length} characters or fewer")
        }

    def test_duplicate_slug_raises_the_module_conflict_error(
        self,
        org,
    ) -> None:
        from quickscale_modules_orgs.current_org import org_scope

        with org_scope(org):
            services.create_published_listing_from_payload(
                {"title": "Same Title", "description": "Body text"},
                organization=org,
            )

            with pytest.raises(ListingPublishConflictError):
                services.create_published_listing_from_payload(
                    {"title": "Same Title", "description": "Body text"},
                    organization=org,
                )

    def test_unexpected_integrity_error_raises_the_module_error(
        self,
        org,
    ) -> None:
        from django.db import IntegrityError as DjangoIntegrityError

        from quickscale_modules_orgs.current_org import org_scope

        with org_scope(org):
            with patch.object(
                Listing.objects,
                "create",
                side_effect=DjangoIntegrityError("unexpected"),
            ):
                with pytest.raises(ListingPublishError):
                    services.create_published_listing_from_payload(
                        {"title": "Broken Write", "description": "Body text"},
                        organization=org,
                    )

    @pytest.mark.parametrize("price", ["NaN", "Infinity", "-Infinity"])
    def test_non_finite_price_raises_the_module_validation_error(
        self,
        org,
        price,
    ) -> None:
        with pytest.raises(ListingPublishValidationError) as error:
            services.create_published_listing_from_payload(
                {
                    "title": "Price Test",
                    "description": "Body text",
                    "price": price,
                },
                organization=org,
            )

        assert error.value.errors == {"price": "Must be a finite number"}

    @pytest.mark.parametrize("price", ["-5", "99999999999.99"])
    def test_out_of_range_price_raises_a_price_field_error(
        self,
        org,
        price,
    ) -> None:
        with pytest.raises(ListingPublishValidationError) as error:
            services.create_published_listing_from_payload(
                {
                    "title": "Price Test",
                    "description": "Body text",
                    "price": price,
                },
                organization=org,
            )

        assert error.value.errors == {"price": "Must be between 0 and 9999999999.99"}

    def test_price_at_the_model_bound_creates_a_listing(
        self,
        org,
    ) -> None:
        from quickscale_modules_orgs.current_org import org_scope

        with org_scope(org):
            listing = services.create_published_listing_from_payload(
                {
                    "title": "Maximum Price",
                    "description": "Body text",
                    "price": "9999999999.99",
                },
                organization=org,
            )

        assert listing.price == Decimal("9999999999.99")

    def test_data_error_naming_the_price_column_raises_the_price_field_error(
        self,
        org,
    ) -> None:
        from django.db import DataError as DjangoDataError

        from quickscale_modules_orgs.current_org import org_scope

        with org_scope(org):
            with patch.object(
                Listing.objects,
                "create",
                side_effect=DjangoDataError('column "price" is out of range'),
            ):
                with pytest.raises(ListingPublishValidationError) as error:
                    services.create_published_listing_from_payload(
                        {
                            "title": "Broken Write",
                            "description": "Body text",
                            "price": "1.00",
                        },
                        organization=org,
                    )

        assert error.value.errors == {"price": "Must be between 0 and 9999999999.99"}

    @pytest.mark.parametrize(
        "payload",
        [
            {"title": "Broken Write", "description": "Body text"},
            {"title": "Broken Write", "description": "Body text", "price": "1.00"},
        ],
        ids=["without-price", "with-in-range-price"],
    )
    def test_other_data_error_raises_the_module_error_with_an_accurate_log(
        self,
        org,
        payload,
        caplog,
    ) -> None:
        """A DataError the price cannot explain is not reported as a price error."""
        from django.db import DataError as DjangoDataError

        from quickscale_modules_orgs.current_org import org_scope

        with (
            org_scope(org),
            caplog.at_level(logging.ERROR, logger=services.__name__),
            patch.object(
                Listing.objects,
                "create",
                side_effect=DjangoDataError(
                    "value too long for type character varying(200)"
                ),
            ),
        ):
            with pytest.raises(ListingPublishError):
                services.create_published_listing_from_payload(
                    payload,
                    organization=org,
                )

        assert "Unexpected database error while publishing listing" in caplog.text
        assert "rejected the listing price" not in caplog.text

    def test_conflict_race_inside_a_transaction_raises_the_module_conflict_error(
        self,
        org,
    ) -> None:
        """A real unique violation inside org_scope stays a ListingsError."""
        from quickscale_modules_orgs.current_org import org_scope

        with org_scope(org):
            Listing.objects.create(
                title="Race Winner",
                slug="race-title",
                description="Body text",
                status=Listing.Status.PUBLISHED,
                organization=org,
            )
            missed = Listing.objects.none()
            conflict = Listing.objects.filter(slug="race-title", organization=org)

            with patch.object(
                Listing.objects,
                "filter",
                side_effect=[missed, conflict],
            ):
                with pytest.raises(ListingPublishConflictError):
                    services.create_published_listing_from_payload(
                        {"title": "Race Title", "description": "Body text"},
                        organization=org,
                    )

            # The savepoint rollback left the surrounding transaction usable.
            assert Listing.objects.filter(organization=org).exists()


def test_is_enabled_reads_the_module_enabled_setting() -> None:
    """Rule 1: ``is_enabled()`` reports ``QS_LISTINGS_ENABLED`` both ways."""
    with override_settings(QS_LISTINGS_ENABLED=True):
        assert services.is_enabled() is True
    with override_settings(QS_LISTINGS_ENABLED=False):
        assert services.is_enabled() is False
