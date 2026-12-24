"""Client and PostgreSQL controls for the Blog import route."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

import pytest
from django.db import connection, connections
from django.test import Client
from django.urls import reverse

from quickscale_modules_blog.models import BlogMediaAsset, Category, Post, Tag
from quickscale_modules_orgs._constants import ACTIVE_ORG_SESSION_KEY
from quickscale_modules_orgs.models import OrgRole, OrganizationMembership


_IDENTITY = {"source": "Medium", "source_id": "an-external-id"}
_CREATE = _IDENTITY | {"title": "Imported Story", "content": "**Markdown** body"}
_DATE = "2016-05-04T03:02:01+02:00"


def _login(client, user, org):
    """Activate the user's selected SaaS organization on a real session."""
    client.force_login(user)
    session = client.session
    session[ACTIVE_ORG_SESSION_KEY] = str(org.pk)
    session.save()


def _send(client, payload):
    """Submit JSON through the shipped Blog URL configuration."""
    return client.post(
        reverse("quickscale_blog:api_import_post"),
        json.dumps(payload),
        content_type="application/json",
    )


@pytest.fixture
def member(client, org_a, org_a_admin):
    """Sign in as a member rather than an administrator."""
    OrganizationMembership.objects.filter(user=org_a_admin, organization=org_a).update(
        role=OrgRole.MEMBER
    )
    _login(client, org_a_admin, org_a)
    return client


@pytest.mark.django_db
def test_draft_date_and_alias_visibility_through_publication(
    client, system_org, user, settings, blog_org_scope
):
    """A date is preserved as data; only actual publication makes URLs public or gone."""
    settings.QS_ORGS_MODE = "solo"
    OrganizationMembership.objects.create(
        user=user, organization=system_org, role=OrgRole.MEMBER
    )
    _login(client, user, system_org)
    created = _send(client, _CREATE | {"published_at": _DATE})
    assert created.status_code == 201, created.content
    data = created.json()
    assert data["status"] == "draft"

    renamed = _send(client, _IDENTITY | {"slug": "renamed-story"})
    assert renamed.status_code == 200, renamed.content
    assert renamed.json()["id"] == data["id"]
    new_url = renamed.json()["url"]
    reader = Client()
    for url in (data["url"], new_url):
        assert reader.get(url).status_code == 404
    for route in ("post_list", "feed", "sitemap"):
        page = reader.get(reverse(f"quickscale_blog:{route}"))
        assert page.status_code == 200
        assert b"Imported Story" not in page.content
        assert new_url.encode() not in page.content
    with blog_org_scope(system_org):
        post = Post.objects.get(pk=data["id"])
        assert not post.ever_published
        assert post.slug_history == [data["slug"]]
        assert post.published_at == datetime(2016, 5, 4, 1, 2, 1, tzinfo=UTC)
        assert post.author_id == user.pk

    published = _send(client, _IDENTITY | {"status": "published"})
    assert published.status_code == 200, published.content
    assert (
        _send(client, _IDENTITY | {"title": "Revised Story"}).json()["status"]
        == "published"
    )
    with blog_org_scope(system_org):
        post.refresh_from_db()
        assert post.published_at == datetime(2016, 5, 4, 1, 2, 1, tzinfo=UTC)
        assert post.slug == "renamed-story"
        assert post.ever_published
        assert Post.objects.count() == 1
    assert reader.get(new_url).status_code == 200
    alias = reader.get(data["url"])
    assert alias.status_code == 301
    assert alias.headers["Location"] == new_url

    assert _send(client, _IDENTITY | {"status": "draft"}).status_code == 200
    for url in (data["url"], new_url):
        assert reader.get(url).status_code == 410


@pytest.mark.django_db
def test_omitted_excerpt_stays_unchanged_on_content_update(
    member, org_a, blog_org_scope
):
    """An omitted blank excerpt is preserved until the caller requests generation."""
    created = _send(member, _CREATE | {"content": "```"})
    assert created.status_code == 201, created.content
    update = _IDENTITY | {"content": "**Different content**"}
    preview = _send(member, update | {"dry_run": True}).json()
    assert preview["changed_fields"] == ["content"]
    assert _send(member, update).status_code == 200
    with blog_org_scope(org_a):
        assert Post.objects.get().excerpt == ""
    assert _send(member, _IDENTITY | {"excerpt": ""}).status_code == 200
    with blog_org_scope(org_a):
        assert Post.objects.get().excerpt == "Different content"


@pytest.mark.django_db
def test_preview_matches_actual_taxonomy_and_media_without_storage_writes(
    member, org_a, blog_org_scope, settings, tmp_path
):
    """Preview shares resolution with writes, including custom slugs and reused media."""
    payload = _CREATE | {"category": "Custom Topic", "tags": ["Custom Tag", "New Tag"]}
    with blog_org_scope(org_a):
        category = Category.objects.create(
            organization=org_a, name="Custom Topic", slug="manual-topic"
        )
        tag = Tag.objects.create(
            organization=org_a, name="Custom Tag", slug="manual-tag"
        )
        asset = BlogMediaAsset.objects.create(
            organization=org_a, file="upload.png", alt="Image description"
        )
    media = tmp_path / "upload.png"
    settings.MEDIA_ROOT = str(tmp_path)
    media.write_bytes(b"existing upload")
    payload["featured_image_id"] = asset.pk
    preview = _send(member, payload | {"dry_run": True})
    assert preview.status_code == 200, preview.content
    assert preview.json()["action"] == "create"
    assert preview.json()["id"] is None
    assert preview.json()["would_create"] == {"category": None, "tags": ["New Tag"]}
    assert {"category", "tags", "featured_image", "featured_image_alt"} <= set(
        preview.json()["changed_fields"]
    )
    with blog_org_scope(org_a):
        assert not Post.objects.exists()
        assert list(Category.objects.all()) == [category]
        assert list(Tag.objects.all()) == [tag]
    assert list(tmp_path.iterdir()) == [media]

    created = _send(member, payload)
    assert created.status_code == 201, created.content
    with blog_org_scope(org_a):
        post = Post.objects.get(pk=created.json()["id"])
        assert post.category_id == category.pk
        assert set(post.tags.values_list("name", "slug")) == {
            ("Custom Tag", "manual-tag"),
            ("New Tag", "new-tag"),
        }
        assert post.featured_image.name == asset.file.name
        assert post.featured_image_alt == asset.alt
        assert post.get_thumbnail_url().endswith("/upload.png")
        updated_at = post.updated_at
    assert list(tmp_path.iterdir()) == [media]
    assert media.read_bytes() == b"existing upload"
    again = _send(member, payload | {"dry_run": True}).json()
    assert (again["action"], again["changed_fields"]) == ("noop", [])
    assert _send(member, payload).status_code == 200
    with blog_org_scope(org_a):
        post.refresh_from_db()
        assert post.updated_at == updated_at
    cleared = _send(
        member, _IDENTITY | {"category": None, "tags": [], "featured_image_id": None}
    )
    assert cleared.status_code == 200, cleared.content
    with blog_org_scope(org_a):
        post.refresh_from_db()
        assert post.category_id is None and not post.tags.exists()
        assert not post.featured_image and not post.featured_image_alt
    assert media.read_bytes() == b"existing upload"


@pytest.mark.django_db
@pytest.mark.parametrize(("model", "field"), [(Category, "category"), (Tag, "tags")])
def test_crossed_taxonomy_refuses_preview_and_write(
    member, org_a, blog_org_scope, model, field
):
    """A name and its slug cannot silently choose between different rows."""
    with blog_org_scope(org_a):
        model.objects.create(
            organization=org_a, name="Exact Name", slug="different-slug"
        )
        model.objects.create(organization=org_a, name="Other Name", slug="exact-name")
    payload = _CREATE | {field: "Exact Name" if field == "category" else ["Exact Name"]}
    for dry_run in (True, False):
        response = _send(member, payload | {"dry_run": dry_run})
        assert response.status_code == 400
        assert field in response.json()["error"]["fields"]
    with blog_org_scope(org_a):
        assert not Post.objects.exists()


@pytest.mark.django_db
def test_new_tag_cannot_turn_an_existing_name_into_a_crossed_match(
    member, org_a, blog_org_scope
):
    """Resolving the entire tag set cannot make the same payload fail on retry."""
    with blog_org_scope(org_a):
        custom = Tag.objects.create(organization=org_a, name="Data", slug="custom")
    for dry_run in (True, False):
        response = _send(
            member, _CREATE | {"tags": ["Data", "data"], "dry_run": dry_run}
        )
        assert response.status_code == 400
        assert "tags" in response.json()["error"]["fields"]
    with blog_org_scope(org_a):
        assert list(Tag.objects.all()) == [custom]
        assert not Post.objects.exists()


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["draft", "published"])
@pytest.mark.parametrize("dry_run", [True, False])
def test_derived_slug_must_fit_the_model_field(member, status, dry_run):
    """Unicode expansion can produce a slug longer than the accepted title."""
    response = _send(
        member,
        _CREATE | {"title": "a" * 199 + "™", "status": status, "dry_run": dry_run},
    )
    assert response.status_code == 400
    assert "slug" in response.json()["error"]["fields"]


@pytest.mark.django_db
@pytest.mark.parametrize("timestamp", ["2016-05-04T03:02:01+02:78", "2016-5-4T3:2:1Z"])
@pytest.mark.parametrize("dry_run", [True, False])
def test_import_rejects_malformed_iso_dates(member, timestamp, dry_run):
    """Do not silently normalize invalid offset minutes or date components."""
    response = _send(member, _CREATE | {"published_at": timestamp, "dry_run": dry_run})
    assert response.status_code == 400
    assert "published_at" in response.json()["error"]["fields"]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "changes",
    [
        {"dry_run": "true"},
        {"status": "Published"},
        {"published_at": "2016-05-04"},
        {"published_at": "2016-05-04T03:02:01"},
        {"slug": "title/invalid"},
        {"source_id": " "},
        {"featured_image_id": True},
        {"extra": 1},
        {"tags": None},
        {"excerpt": None},
        {"content": " "},
    ],
)
def test_invalid_import_payload_uses_shared_envelope(member, changes):
    """Invalid types, identity, dates and slugs receive field-level errors."""
    response = _send(member, _CREATE | changes)
    assert response.status_code == 400, response.content
    assert response.json()["error"]["fields"].keys() == changes.keys()


@pytest.mark.django_db
def test_permissions_and_shared_throttle(client, org_a, org_a_admin):
    """A preview costs the same per-user budget, after session, CSRF and role checks."""
    assert _send(client, _CREATE).status_code in {401, 403}
    csrf_client = Client(enforce_csrf_checks=True)
    _login(csrf_client, org_a_admin, org_a)
    rejected = _send(csrf_client, _CREATE)
    assert rejected.status_code == 403
    assert "error" in rejected.json()
    _login(client, org_a_admin, org_a)
    membership = OrganizationMembership.objects.filter(
        user=org_a_admin, organization=org_a
    )
    membership.update(role=OrgRole.VIEWER)
    rejected = _send(client, _CREATE | {"dry_run": True})
    assert rejected.status_code == 403
    assert "error" in rejected.json()
    membership.update(role=OrgRole.MEMBER)

    from .test_api import blog_api_rate

    with blog_api_rate("1/hour"):
        assert _send(client, _CREATE | {"dry_run": True}).status_code == 200
        published = client.post(reverse("quickscale_blog:api_publish_post"), {})
        assert published.status_code == 429
        assert published.json()["error"]["code"] == "throttled"


@pytest.mark.django_db(transaction=True)
def test_identity_and_slug_conflicts_are_tenant_scoped(
    member, org_a, org_b, org_b_admin, blog_org_scope
):
    """A restricted role cannot see foreign images or update a foreign source record."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user")
        assert cursor.fetchone() == (False,)
    other = Client()
    _login(other, org_b_admin, org_b)
    foreign = _send(other, _CREATE)
    assert foreign.status_code == 201, foreign.content
    with blog_org_scope(org_b):
        asset = BlogMediaAsset.objects.create(organization=org_b, file="foreign.png")
    rejected = _send(member, _CREATE | {"featured_image_id": asset.pk})
    assert rejected.status_code == 400
    assert "featured_image_id" in rejected.json()["error"]["fields"]
    local = _send(member, _CREATE | {"category": "New Category", "tags": ["Own Tag"]})
    assert local.status_code == 201, local.content
    assert local.json()["id"] != foreign.json()["id"]
    conflict = _send(member, _CREATE | {"source_id": "different"})
    assert conflict.status_code == 409, conflict.content
    assert conflict.json()["error"]["code"] == "post_conflict"
    with blog_org_scope(org_a):
        post = Post.objects.get()
        assert post.pk == local.json()["id"]
        assert post.category.name == "New Category"
        assert post.tags.get().name == "Own Tag"


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("different_slugs", [False, True])
def test_concurrent_first_imports_retry_the_same_identity(
    org_a, org_a_admin, blog_org_scope, different_slugs
):
    """Two separate PostgreSQL sessions attempt inserts before either can commit."""
    barrier = Barrier(2, timeout=15)
    clients = [Client(), Client()]
    for client in clients:
        _login(client, org_a_admin, org_a)

    def submit(index):
        """Synchronize on the actual SQL write, not a fake ORM operation."""

        def meet_at_insert(execute, sql, params, many, context):
            if sql.startswith('INSERT INTO "quickscale_blog_post" '):
                barrier.wait()
            return execute(sql, params, many, context)

        try:
            with connection.execute_wrapper(meet_at_insert):
                response = _send(
                    clients[index],
                    _CREATE
                    | {
                        "slug": f"competing-{index if different_slugs else 0}",
                        "title": f"Competing {index}",
                    },
                )
                return response.status_code, response.json()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, range(2)))
    assert sorted(status for status, _ in results) == [200, 201], results
    assert results[0][1]["id"] == results[1][1]["id"]
    with blog_org_scope(org_a):
        assert Post.objects.count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("table", ["post", "category", "tag", "post_tags"])
def test_interrupted_import_rolls_back_and_can_retry(
    member, org_a, blog_org_scope, table
):
    """Abort after each actual insert; no partial post, taxonomy or link survives."""

    def interrupt(execute, sql, params, many, context):
        result = execute(sql, params, many, context)
        if sql.startswith(f'INSERT INTO "quickscale_blog_{table}" '):
            raise RuntimeError("interrupted import")
        return result

    payload = _CREATE | {"category": "New Category", "tags": ["New Tag"]}
    with (
        connection.execute_wrapper(interrupt),
        pytest.raises(RuntimeError, match="interrupted import"),
    ):
        _send(member, payload)
    with blog_org_scope(org_a):
        assert not Post.objects.exists()
        assert not Category.objects.exists()
        assert not Tag.objects.exists()
    retried = _send(member, payload)
    assert retried.status_code == 201, retried.content
    with blog_org_scope(org_a):
        post = Post.objects.get()
        assert post.category.name == "New Category"
        assert post.tags.get().name == "New Tag"
