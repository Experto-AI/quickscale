"""Regression controls at the Blog model and admin filter boundaries."""

import pytest
from django.contrib.admin.sites import AdminSite
from django.core.exceptions import ValidationError
from django.test import RequestFactory

from quickscale_modules_blog.admin import MissingSlugFilter, PostAdmin
from quickscale_modules_blog.models import Post


@pytest.mark.django_db
def test_published_slug_rename_refuses_taken_slug(system_org, blog_org_scope):
    """A full save refuses the rename before it records any slug history."""
    with blog_org_scope(system_org):
        taken = Post.objects.create(
            title="Taken",
            content="Content",
            status=Post.Status.PUBLISHED,
            organization=system_org,
        )
        post = Post.objects.create(
            title="Original",
            content="Content",
            status=Post.Status.PUBLISHED,
            organization=system_org,
        )
        original_slug = post.slug
        post.slug = taken.slug

        with pytest.raises(ValidationError) as error:
            post.save()

        post.refresh_from_db()

    assert "already used" in error.value.message_dict["slug"][0]
    assert post.slug == original_slug
    assert post.slug_history == []


def test_missing_slug_filter_offers_repair_and_leaves_unfiltered_queries_alone():
    """Django sees the repair choice without filtering an unselected changelist."""
    request = RequestFactory().get("/admin/")
    model_admin = PostAdmin(Post, AdminSite())
    slug_filter = MissingSlugFilter(request, {}, Post, model_admin)
    queryset = Post.all_objects.all()

    assert slug_filter.lookup_choices == [
        ("unroutable", "Posts without a routable slug")
    ]
    assert slug_filter.queryset(request, queryset) is queryset
