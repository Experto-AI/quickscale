"""URL configuration for QuickScale blog module (single flat URL tree).

The module's mount lives in its manifest's ``url_includes`` entry
(``blog/``); this URLconf holds no prefix (Module Conventions rule 7).
"""

from django.conf import settings
from django.urls import path

from . import _sitemap, views
from .feeds import LatestPostsFeed

app_name = "quickscale_blog"


def _blog_rss_enabled() -> bool:
    """Return whether the blog RSS route should be exposed.

    Rule 3: the declared setting is read directly, with no coercion and no
    fallback.  The generic startup check registered in ``AppConfig.ready()``
    validates it against the manifest's boolean type and refuses a missing or
    non-boolean value before the URLconf loads.
    """
    return settings.QS_BLOG_RSS_ENABLED


urlpatterns = [
    path("", views.PostListView.as_view(), name="post_list"),
    path("sitemap.xml", _sitemap.BlogSitemapView.as_view(), name="sitemap"),
    path("post/<slug:slug>/", views.PostDetailView.as_view(), name="post_detail"),
    path("api/media/", views.MediaUploadAPIView.as_view(), name="api_upload_media"),
    path("api/publish/", views.PostPublishAPIView.as_view(), name="api_publish_post"),
    path("api/import/", views.PostImportAPIView.as_view(), name="api_import_post"),
    path(
        "category/<slug:slug>/",
        views.CategoryListView.as_view(),
        name="category_list",
    ),
    path("tag/<slug:slug>/", views.TagListView.as_view(), name="tag_list"),
]

if _blog_rss_enabled():
    urlpatterns.append(path("feed/", LatestPostsFeed(), name="feed"))
