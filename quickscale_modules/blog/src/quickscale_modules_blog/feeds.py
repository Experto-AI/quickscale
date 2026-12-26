"""RSS feed for QuickScale blog module

The single RSS feed scopes to System-org content (D2).
"""

from django.contrib.syndication.views import Feed
from django.utils.encoding import iri_to_uri
from django.utils.feedgenerator import Rss201rev2Feed

from quickscale_core.runtime import absolute_public_url

from .models import _ROUTABLE_SLUG_PATTERN, Post


class LatestPostsFeed(Feed):
    """RSS feed for latest published blog posts (System org, D2)."""

    feed_type = Rss201rev2Feed
    title = "Latest Blog Posts"
    description = "Latest posts from our blog"

    def link(self, obj: object) -> str:
        """Return the channel link on the configured origin when one is set.

        Without ``QS_SITE_BASE_URL`` the relative path stays relative, so the
        framework's Sites-row absolutization applies exactly as before.
        """
        del obj
        return absolute_public_url("/blog/")

    def get_feed(self, obj, request):  # type: ignore[no-untyped-def]
        """Build the feed, moving only the self link to the configured origin.

        The framework derives the self link from the serving request path
        and absolutizes it against the Sites row (or the request host); with
        ``QS_SITE_BASE_URL`` set that path joins the origin instead, and
        without it the framework value stands unchanged. Deriving from the
        request keeps a subclass mounted in place of the stock route working
        without the stock route's URL name.
        """
        feed = super().get_feed(obj, request)
        self_link = absolute_public_url(request.path)
        if self_link != request.path:
            feed.feed["feed_url"] = iri_to_uri(self_link)
        return feed

    def __call__(self, request, *args, **kwargs):  # type: ignore[no-untyped-def]
        """Wrap the feed in org context for RLS-safe execution.

        Primes both the Python ContextVar and the PostgreSQL GUC
        ``app.current_org_id`` to the System org so that tenant-scoped
        queries (items, tags, categories) execute correctly under
        restricted RLS roles.  Follows the same pattern as
        ``PublicSystemOrgReadMixin.dispatch()``.
        """
        from quickscale_modules_orgs.current_org import org_scope
        from quickscale_modules_orgs.models import Organization

        try:
            org = Organization.objects.get_system_org()
        except Exception:
            org = None

        with org_scope(org):
            return super().__call__(request, *args, **kwargs)

    def items(self):  # type: ignore[no-untyped-def]
        """Return the 20 most recent published System-org posts."""
        from quickscale_modules_orgs.models import Organization

        return (
            Post.all_objects.filter(
                status="published",
                organization=Organization.objects.get_system_org(),
                slug__regex=_ROUTABLE_SLUG_PATTERN,
            )
            .select_related("author", "category")
            .prefetch_related("tags")
            .order_by("-published_at")[:20]
        )

    def item_title(self, item: Post) -> str:
        """Return post title"""
        return item.title

    def item_description(self, item: Post) -> str:
        """Return post excerpt or full content"""
        return item.excerpt if item.excerpt else item.content[:500]

    def item_link(self, item: Post) -> str:
        """Return the post link on the configured origin when one is set.

        Without ``QS_SITE_BASE_URL`` the relative path stays relative, so the
        framework's Sites-row absolutization applies exactly as before; the
        item GUID defaults to this link and follows it either way.
        """
        return absolute_public_url(item.get_absolute_url())

    def item_pubdate(self, item):  # type: ignore[no-untyped-def]
        """Return post publication date"""
        return item.published_at

    def item_author_name(self, item: Post) -> str | None:
        """Return post author name"""
        if item.author is None:
            return None
        return item.author.get_full_name() or item.author.username

    def item_categories(self, item: Post) -> list[str]:
        """Return post categories and tags"""
        categories = []
        if item.category:
            categories.append(item.category.name)
        categories.extend([tag.name for tag in item.tags.all()])
        return categories
