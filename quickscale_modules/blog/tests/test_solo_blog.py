"""Solo Blog routes select public content without widening write authority."""

from io import BytesIO

import pytest
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.templatetags.static import static
from django.test import Client
from django.urls import reverse
from PIL import Image

from quickscale_modules_blog.models import BlogMediaAsset, Category, Post, Tag
from quickscale_modules_orgs._constants import (
    ACTIVE_ORG_SESSION_KEY,
    DEBUG_AS_ORG_SESSION_KEY,
)
from quickscale_modules_orgs.models import OrgRole, OrganizationMembership
from quickscale_ui.cache import PRIVATE_CACHE_CONTROL, PUBLIC_CACHE_CONTROL

pytestmark = pytest.mark.django_db


@pytest.fixture
def solo_blog(settings, system_org, user, blog_org_scope):
    """Provide public and personal posts with separate taxonomy."""
    settings.QS_ORGS_MODE = "solo"
    settings.QS_PUBLIC_CACHING = True
    personal = OrganizationMembership.objects.get(user=user).organization
    with blog_org_scope(personal):
        private_category = Category.objects.create(
            name="Personal", organization=personal
        )
        private_tag = Tag.objects.create(name="Personal", organization=personal)
        private = Post.objects.create(
            title="Personal Blog Post",
            content="Personal content",
            organization=personal,
            status=Post.Status.PUBLISHED,
            category=private_category,
        )
        private.tags.add(private_tag)
    with blog_org_scope(system_org):
        category = Category.objects.create(name="Public", organization=system_org)
        tag = Tag.objects.create(name="Public", organization=system_org)
        public = Post.objects.create(
            title="System Blog Post",
            content="Public content",
            organization=system_org,
            status=Post.Status.PUBLISHED,
            category=category,
        )
        public.tags.add(tag)
        draft = Post.objects.create(
            title="Draft Blog Post",
            slug="draft-blog-post",
            content="Unpublished content",
            organization=system_org,
            category=category,
        )
        draft.tags.add(tag)
        withdrawn = Post.objects.create(
            title="Withdrawn Blog Post",
            content="Withdrawn content",
            organization=system_org,
            status=Post.Status.PUBLISHED,
            category=category,
        )
        withdrawn.tags.add(tag)
        withdrawn.status = Post.Status.DRAFT
        withdrawn.save()
    return public, private, draft, withdrawn


@pytest.mark.parametrize(
    ("route", "slug", "cacheable"),
    [
        ("post_list", None, True),
        ("post_detail", "system-blog-post", True),
        ("category_list", "public", True),
        ("tag_list", "public", True),
        ("sitemap", None, False),
        ("feed", None, False),
    ],
)
def test_solo_public_blog_has_reader_parity(
    client, user, solo_blog, route, slug, cacheable
):
    """The actual HTTP surfaces read System content and hide private rows."""
    public, private, draft, withdrawn = solo_blog
    client.force_login(user)
    url = reverse(f"quickscale_blog:{route}", args=[slug] if slug else [])
    for reader in (Client(), client):
        response = reader.get(url)
        assert response.status_code == 200
        if route == "sitemap":
            assert public.get_absolute_url().encode() in response.content
            assert b"/category/personal/" not in response.content
            assert b"/tag/personal/" not in response.content
            for post in (private, draft, withdrawn):
                assert post.get_absolute_url().encode() not in response.content
        else:
            assert public.title.encode() in response.content
            for post in (private, draft, withdrawn):
                assert post.title.encode() not in response.content
        if cacheable:
            expected = (
                PRIVATE_CACHE_CONTROL if reader is client else PUBLIC_CACHE_CONTROL
            )
            assert response.headers["Cache-Control"] == expected


@pytest.mark.parametrize(("post_index", "status"), [(1, 404), (2, 404), (3, 410)])
def test_solo_blog_detail_keeps_nonpublic_status(
    client, user, solo_blog, post_index, status
):
    """Personal and draft URLs stay hidden; a withdrawn public post is gone."""
    client.force_login(user)
    assert client.get(solo_blog[post_index].get_absolute_url()).status_code == status


def test_solo_blog_reads_with_runtime_postgres_role(client, user, solo_blog):
    """A signed-in request sees System rows without privileged DB access."""
    assert connection.vendor == "postgresql"
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
        )
        assert cursor.fetchone() == (False, False)
    client.force_login(user)
    response = client.get(solo_blog[0].get_absolute_url())
    assert response.status_code == 200
    assert solo_blog[0].title.encode() in response.content


def test_saas_blog_keeps_active_personal_org_visible(client, settings, user, solo_blog):
    """A retained personal workspace is still the active Blog scope in SaaS."""
    settings.QS_ORGS_MODE = "saas"
    public, personal, _, _ = solo_blog
    client.force_login(user)
    session = client.session
    session[ACTIVE_ORG_SESSION_KEY] = str(personal.organization_id)
    session.save()

    url = reverse("quickscale_blog:post_list")
    signed_in = client.get(url)
    anonymous = Client().get(url)

    assert signed_in.status_code == anonymous.status_code == 200
    assert personal.title.encode() in signed_in.content
    assert public.title.encode() not in signed_in.content
    assert public.title.encode() in anonymous.content
    assert personal.title.encode() not in anonymous.content
    assert client.get(personal.get_absolute_url()).status_code == 200


@pytest.mark.parametrize("role", [None, OrgRole.VIEWER, OrgRole.MEMBER])
@pytest.mark.parametrize("upload", [False, True], ids=["publish", "upload"])
def test_solo_blog_api_checks_and_stamps_system_org(
    client, settings, user, system_org, blog_org_scope, role, upload
):
    """Both write endpoints enforce the role of the organization they stamp."""
    settings.QS_ORGS_MODE = "solo"
    personal = OrganizationMembership.objects.get(user=user).organization
    if role is not None:
        OrganizationMembership.objects.create(
            user=user, organization=system_org, role=role
        )
    client.force_login(user)
    if upload:
        image = BytesIO()
        Image.new("RGB", (20, 20)).save(image, format="PNG")
        response = client.post(
            reverse("quickscale_blog:api_upload_media"),
            {"file": SimpleUploadedFile("solo.png", image.getvalue(), "image/png")},
        )
        model = BlogMediaAsset
    else:
        response = client.post(
            reverse("quickscale_blog:api_publish_post"),
            {"title": "Solo Publish", "content": "Body"},
            content_type="application/json",
        )
        model = Post
    with blog_org_scope(personal):
        assert not model.objects.exists()
    with blog_org_scope(system_org):
        if role == OrgRole.MEMBER:
            assert response.status_code == 201, response.content
            assert (
                model.objects.get(pk=response.json()["id"]).organization == system_org
            )
        else:
            assert response.status_code == 403
            assert not model.objects.exists()


def test_solo_blog_admin_add_defaults_to_system(
    client, settings, superuser, system_org
):
    """An authorized operator sees System selected on the real add page."""
    settings.QS_ORGS_MODE = "solo"
    client.force_login(superuser)
    response = client.get(reverse("admin:quickscale_blog_post_add"))
    assert response.status_code == 200
    form = response.context["adminform"].form
    assert str(form["organization"].value()) == str(system_org.pk)


def test_solo_blog_admin_add_keeps_view_as_scope(
    client, settings, superuser, org_a, system_org, blog_org_scope
):
    """The debug organization remains locked through the rendered form and save."""
    settings.QS_ORGS_MODE = "solo"
    client.force_login(superuser)
    session = client.session
    session[DEBUG_AS_ORG_SESSION_KEY] = str(org_a.pk)
    session.save()
    url = reverse("admin:quickscale_blog_post_add")

    response = client.get(url, {"organization": str(system_org.pk)})
    assert response.status_code == 200
    organization = response.context["adminform"].form["organization"]
    assert organization.field.disabled
    assert str(organization.value()) == str(org_a.pk)

    response = client.post(
        url,
        {
            "title": "VIEW-AS Post",
            "slug": "view-as-post",
            "content": "Body",
            "status": Post.Status.DRAFT,
        },
    )
    assert response.status_code == 302
    with blog_org_scope(org_a):
        assert Post.objects.get(slug="view-as-post").organization == org_a


@pytest.mark.parametrize("target_org", ["own", "system"])
def test_solo_blog_admin_explicit_choice_is_authorized(
    client, settings, org_a_admin, org_a, system_org, blog_org_scope, target_org
):
    """The explicit permitted choice saves, and an unauthorized one is refused."""
    settings.QS_ORGS_MODE = "solo"
    org_a_admin.user_permissions.add(Permission.objects.get(codename="add_post"))
    client.force_login(org_a_admin)
    organization = org_a if target_org == "own" else system_org
    response = client.post(
        reverse("admin:quickscale_blog_post_add"),
        {
            "title": "Admin Post",
            "slug": "admin-post",
            "organization": str(organization.pk),
            "content": "Body",
            "status": Post.Status.DRAFT,
        },
    )
    with blog_org_scope(organization):
        if target_org == "own":
            assert response.status_code == 302
            assert Post.objects.get(slug="admin-post").organization == org_a
        else:
            assert response.status_code == 403
            assert not Post.objects.filter(slug="admin-post").exists()


def test_blog_detail_renders_table_inside_padded_prose_card(
    client, system_org, blog_org_scope
):
    """The detail page uses the shipped styling for both cards and a Markdown table."""
    with blog_org_scope(system_org):
        post = Post.objects.create(
            title="Table Post",
            organization=system_org,
            status=Post.Status.PUBLISHED,
            content="| Heading | Other |\n| --- | --- |\n| Value | Cell |",
            featured_image="table.png",
        )
    response = client.get(post.get_absolute_url())
    assert response.status_code == 200
    assert b"<table>" in response.content
    assert b"<td>Value</td>" in response.content
    assert b'class="blog-prose-featured"' in response.content
    assert b'class="blog-prose"' in response.content
    assert static("quickscale_blog/css/prose.css").encode() in response.content
