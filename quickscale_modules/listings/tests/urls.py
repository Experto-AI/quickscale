"""URL configuration for listings module tests"""

from django.urls import include, path

from tests._views import (
    ConcreteListingDetailView,
    ConcreteListingListView,
    ConcreteListingSitemapView,
)

urlpatterns = [
    path("listings/", include("quickscale_modules_listings.urls")),
    # Custom URLs for concrete model testing
    path("concrete/", ConcreteListingListView.as_view(), name="concrete_listing_list"),
    path(
        "owner's-properties/",
        ConcreteListingListView.as_view(),
        name="apostrophe_listing_list",
    ),
    path(
        "concrete/sitemap.xml",
        ConcreteListingSitemapView.as_view(),
        name="concrete_listing_sitemap",
    ),
    path(
        "concrete/<slug:slug>/",
        ConcreteListingDetailView.as_view(),
        name="concrete_listing_detail",
    ),
]
