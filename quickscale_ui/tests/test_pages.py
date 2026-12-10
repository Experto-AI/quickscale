"""Contract tests for the kit's page metadata classification helpers."""

from __future__ import annotations

from django.views.generic import TemplateView

from quickscale_ui.pages import (
    NOINDEX_PAGE,
    PUBLIC_PAGE,
    NoIndexPageMixin,
    PublicPageMixin,
)


class PublicPage(PublicPageMixin, TemplateView):
    """A public starter page used by the mixin tests."""


class NoIndexStarterPage(NoIndexPageMixin, TemplateView):
    """A noindex starter page used by the mixin tests."""


def test_public_page_mixin_adds_its_classification() -> None:
    """The public mixin supplies the classification the shell policy reads."""
    context = PublicPage().get_context_data()

    assert context["page_classification"] == PUBLIC_PAGE


def test_noindex_page_mixin_adds_its_classification() -> None:
    """The noindex mixin supplies the classification the shell policy reads."""
    context = NoIndexStarterPage().get_context_data()

    assert context["page_classification"] == NOINDEX_PAGE


def test_view_supplied_classification_wins_over_the_mixin() -> None:
    """A project view can pass its own classification directly."""
    context = PublicPage().get_context_data(page_classification=NOINDEX_PAGE)

    assert context["page_classification"] == NOINDEX_PAGE
