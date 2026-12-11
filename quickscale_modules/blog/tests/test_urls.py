"""Tests for blog URLs (single flat URL tree, T1.6)."""

from contextlib import contextmanager
from importlib import reload

import pytest
from django.urls import NoReverseMatch, clear_url_caches, reverse, set_urlconf


@contextmanager
def _reloaded_blog_test_urlconf():
    from . import urls as test_urls
    from quickscale_modules_blog import urls as blog_urls

    clear_url_caches()
    set_urlconf(None)
    reload(blog_urls)
    reload(test_urls)
    try:
        yield
    finally:
        clear_url_caches()
        set_urlconf(None)
        reload(blog_urls)
        reload(test_urls)


class TestBlogUrls:
    """Tests for blog URL configuration"""

    def test_post_list_url(self):
        """Test post list URL resolves correctly"""
        url = reverse("quickscale_blog:post_list")
        assert url == "/blog/"

    def test_post_detail_url(self):
        """Test post detail URL resolves correctly"""
        url = reverse("quickscale_blog:post_detail", args=["test-slug"])
        assert url == "/blog/post/test-slug/"

    def test_publish_api_url(self):
        """Test publish API URL resolves correctly"""
        url = reverse("quickscale_blog:api_publish_post")
        assert url == "/blog/api/publish/"

    def test_media_api_url(self):
        """Test media upload API URL resolves correctly"""
        url = reverse("quickscale_blog:api_upload_media")
        assert url == "/blog/api/media/"

    def test_category_list_url(self):
        """Test category list URL resolves correctly"""
        url = reverse("quickscale_blog:category_list", args=["tech"])
        assert url == "/blog/category/tech/"

    def test_tag_list_url(self):
        """Test tag list URL resolves correctly"""
        url = reverse("quickscale_blog:tag_list", args=["python"])
        assert url == "/blog/tag/python/"

    def test_feed_url(self, settings):
        """Test RSS feed URL resolves correctly when enabled.

        Rule 3: the feed gate reads the validated boolean directly.
        ``QS_BLOG_RSS_ENABLED`` is required and typed; the ``None``/unset
        case and the old string spellings are refused by startup validation
        in ``AppConfig.ready()``, covered by ``test_apps.py``.
        """
        settings.QS_BLOG_RSS_ENABLED = True

        with _reloaded_blog_test_urlconf():
            url = reverse("quickscale_blog:feed")
            assert url == "/blog/feed/"

    def test_feed_url_omitted_when_rss_disabled(self, settings):
        """Test RSS feed URL is omitted from the URLconf when disabled."""
        settings.QS_BLOG_RSS_ENABLED = False

        with _reloaded_blog_test_urlconf():
            with pytest.raises(NoReverseMatch):
                reverse("quickscale_blog:feed")
