"""Contract tests for the blog module migrations.

The module ships one consolidated ``0001_initial`` (clean-break history) and
appends higher-numbered migrations for later schema changes; these tests prove
the chain reproduces today's models, installs the module's tables, and enrolls
every organization-scoped table in the exact FORCE-RLS policy pair.
"""

from __future__ import annotations

import pytest
from django.apps import apps as django_apps
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader
from django.db.models import Model

pytestmark = [
    pytest.mark.bypass_rls,
    pytest.mark.django_db(transaction=True),
]

APP_LABEL = "quickscale_blog"
PRE_IMPORT = (APP_LABEL, "0003_post_slug_history")
MIG_LEAF = (APP_LABEL, "0004_post_import_source")


def _shipped_models() -> list[type[Model]]:
    """Return the module's shipped models, excluding test-only models."""
    return [
        model
        for model in django_apps.get_app_config(APP_LABEL).get_models()
        if "tests" not in model.__module__.split(".")
    ]


def test_module_ships_the_frozen_initial_and_appended_migrations() -> None:
    """The chain keeps the frozen ``0001_initial`` and appends later migrations."""
    loader = MigrationLoader(connection=connection, ignore_no_migrations=True)
    names = sorted(
        name for (app_label, name) in loader.disk_migrations if app_label == APP_LABEL
    )
    assert names == [
        "0001_initial",
        "0002_alter_authorprofile_avatar_alter_post_featured_image",
        PRE_IMPORT[1],
        MIG_LEAF[1],
    ]


def test_latest_migration_reproduces_the_current_models() -> None:
    """Every model's fields, table, ordering, constraints, and indexes match."""
    executor = MigrationExecutor(connection)
    executor.migrate([MIG_LEAF])
    historical_apps = executor.loader.project_state([MIG_LEAF]).apps

    current_models = _shipped_models()
    assert current_models, "the module must expose at least one shipped model"

    historical_names = {
        model.__name__
        for model in historical_apps.get_models()
        if model._meta.app_label == APP_LABEL
    }
    assert historical_names == {model.__name__ for model in current_models}, (
        "the initial migration and the shipped models disagree on the model set"
    )

    for model in current_models:
        historical = historical_apps.get_model(APP_LABEL, model.__name__)
        assert historical is not None, (
            f"{model.__name__} missing from the initial state"
        )

        assert {field.name for field in historical._meta.local_fields} == {
            field.name for field in model._meta.local_fields
        }, f"{model.__name__} fields drift from the initial migration"
        for field in model._meta.local_fields:
            historical_field = historical._meta.get_field(field.name)
            assert historical_field.deconstruct() == field.deconstruct(), (
                f"{model.__name__}.{field.name} differs from the initial migration"
            )

        assert {field.name for field in historical._meta.local_many_to_many} == {
            field.name for field in model._meta.local_many_to_many
        }, f"{model.__name__} many-to-many fields drift from the initial migration"
        for field in model._meta.local_many_to_many:
            historical_field = historical._meta.get_field(field.name)
            assert historical_field.deconstruct() == field.deconstruct(), (
                f"{model.__name__}.{field.name} differs from the initial migration"
            )

        assert historical._meta.db_table == model._meta.db_table
        assert list(historical._meta.ordering or []) == list(model._meta.ordering or [])

        historical_constraints = {
            constraint.name: constraint for constraint in historical._meta.constraints
        }
        assert sorted(historical_constraints) == sorted(
            constraint.name for constraint in model._meta.constraints
        ), f"{model.__name__} constraints drift from the initial migration"
        for constraint in model._meta.constraints:
            assert (
                historical_constraints[constraint.name].deconstruct()
                == constraint.deconstruct()
            ), f"{model.__name__} constraint {constraint.name} differs"

        historical_indexes = {index.name: index for index in historical._meta.indexes}
        assert sorted(historical_indexes) == sorted(
            index.name for index in model._meta.indexes
        ), f"{model.__name__} indexes drift from the initial migration"
        for index in model._meta.indexes:
            assert (
                historical_indexes[index.name].deconstruct() == index.deconstruct()
            ), f"{model.__name__} index {index.name} differs"


def test_initial_produces_the_modules_tables() -> None:
    """Every current model's table exists in the test database."""
    expected = {model._meta.db_table for model in _shipped_models()}

    assert set(connection.introspection.table_names()) >= expected


def test_tenant_tables_carry_the_force_rls_contract() -> None:
    """Each organization-scoped table carries the canonical FORCE-RLS pair."""
    from quickscale_modules_orgs._tenancy_policy import _force_rls_policy_mismatches

    tenant_models = [
        model
        for model in _shipped_models()
        if any(field.name == "organization" for field in model._meta.local_fields)
    ]
    assert tenant_models, "the module must expose at least one tenant model"

    for model in tenant_models:
        mismatches = _force_rls_policy_mismatches(model._meta.db_table)
        assert mismatches == [], f"{model.__name__}: {mismatches}"


def test_post_category_composite_fk_clears_only_the_local_key() -> None:
    """The post→category composite FK clears only ``category_id`` on delete.

    Django's collector nulls the relation before deleting a row, so the
    database-level ``ON DELETE SET NULL (category_id)`` action is proven with
    a raw DELETE inside a rolled-back transaction: the post loses its category
    key while its ``organization_id`` stays intact.
    """
    from quickscale_modules_blog.models import Category, Post
    from quickscale_modules_orgs.current_org import org_scope
    from quickscale_modules_orgs.models import Organization

    with transaction.atomic():
        org = Organization.objects.create(
            name="Blog Set Null Org", slug="blog-set-null-org"
        )
        with org_scope(org):
            category = Category.objects.create(
                name="Set Null",
                slug="set-null",
                organization=org,
            )
            post = Post.objects.create(
                title="Set Null Post",
                slug="set-null-post",
                content="Composite FK proof.",
                category=category,
                organization=org,
            )

        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM quickscale_blog_category WHERE id = %s",
                [category.pk],
            )

        post.refresh_from_db()
        assert post.category_id is None
        assert post.organization_id == org.pk
        transaction.set_rollback(True)


def test_import_migration_preserves_legacy_rows_and_adds_conditional_identity(
    org_a, org_b
):
    """Only non-null source IDs collide within the same organization and source."""
    executor = MigrationExecutor(connection)
    executor.migrate([PRE_IMPORT])
    try:
        old_post = executor.loader.project_state([PRE_IMPORT]).apps.get_model(
            APP_LABEL, "Post"
        )
        first = old_post.objects.create(
            organization_id=org_a.pk,
            slug="legacy-one",
            title="Legacy",
            content="Original content",
            status="published",
            ever_published=True,
        )
        second = old_post.objects.create(
            organization_id=org_a.pk, slug="legacy-two", content="Other original"
        )
    finally:
        executor = MigrationExecutor(connection)
        executor.migrate([MIG_LEAF])

    posts = executor.loader.project_state([MIG_LEAF]).apps.get_model(APP_LABEL, "Post")
    original = posts.objects.get(pk=first.pk)
    assert (original.content, original.status, original.ever_published) == (
        "Original content",
        "published",
        True,
    )
    assert original.source == ""
    assert original.source_id is None
    assert posts.objects.get(pk=second.pk).source_id is None
    imports = {"source": "site", "source_id": "external"}
    posts.objects.create(organization_id=org_a.pk, slug="first-import", **imports)
    posts.objects.create(organization_id=org_b.pk, slug="first-import", **imports)
    posts.objects.create(
        organization_id=org_a.pk,
        slug="other-source",
        source="other",
        source_id="external",
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        posts.objects.create(organization_id=org_a.pk, slug="duplicate", **imports)
