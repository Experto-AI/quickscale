"""URLconf for the social module's public pages.

The manifest mounts this URLconf at ``social/`` through its
``pre_home_url_includes`` projection, ahead of the theme's inactive fallback
routes (Module Conventions rule 41).  The flat names the theme seam reverses
(``social-link-tree`` and ``social-embeds``) stay on the runtime URLconf's
fallback routes; the module's own names are namespaced per rule 7.
"""

from __future__ import annotations

from django.urls import path

from .views import SocialEmbedsPageView, SocialLinkTreePageView

app_name = "quickscale_social"

urlpatterns = [
    path("", SocialLinkTreePageView.as_view(), name="link_tree"),
    path("embeds/", SocialEmbedsPageView.as_view(), name="embeds"),
]
