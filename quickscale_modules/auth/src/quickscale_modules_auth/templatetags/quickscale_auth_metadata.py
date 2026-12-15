"""Template adapter from anonymous allauth pages to the kit page metadata policy.

django-allauth owns the views and context for sign-in, sign-up and account
recovery pages, so those templates cannot use the kit's view mixins.  The
module's top-level ``account/`` overrides call :func:`auth_utility_page_metadata`
before including the module page; the kit's ``{% qs_page_metadata %}`` policy
then reads the explicit noindex classification while the page's ``title``
block supplies its title.
"""

from __future__ import annotations

from django import template
from quickscale_ui.pages import NOINDEX_PAGE

register = template.Library()


@register.simple_tag(takes_context=True)
def auth_utility_page_metadata(context: template.Context) -> str:
    """Mark the current anonymous auth utility page as deliberately noindex."""
    context["page_classification"] = NOINDEX_PAGE
    return ""
