"""Migration contract tests for the orgs module.

The module ships one consolidated ``0001_initial`` (clean-break history) and
the appended purge-history migrations; these tests prove the chain reproduces
today's models and installs the module's tables.
"""

from __future__ import annotations

import pytest
from django.apps import apps as django_apps
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader
from django.db.models import Model

from quickscale_modules_orgs._purge_history import (
    _PURGE_HISTORY_MIGRATIONS,
    prepare_organization_purge_history_restore,
)
from quickscale_modules_orgs.models import (
    OrganizationPurgeHistory,
    OrganizationRestoreAttempt,
)

pytestmark = [
    pytest.mark.bypass_rls,
    pytest.mark.django_db(transaction=True),
]

APP_LABEL = "quickscale_orgs"
MIG_LATEST = (APP_LABEL, "0005_organizationrestoreattempt")


def _shipped_models() -> list[type[Model]]:
    """Return the module's shipped models, excluding test-only models."""
    return [
        model
        for model in django_apps.get_app_config(APP_LABEL).get_models()
        if "tests" not in model.__module__.split(".")
    ]


def test_module_ships_the_initial_and_purge_history_migrations() -> None:
    """The clean-break initial is followed only by the appended history."""
    loader = MigrationLoader(connection=connection, ignore_no_migrations=True)
    names = sorted(
        name for (app_label, name) in loader.disk_migrations if app_label == APP_LABEL
    )
    assert names == [
        "0001_initial",
        "0002_organizationpurgehistory",
        "0003_organizationpurgehistory_effects_completed_at",
        "0004_organizationpurgehistory_replay_pending",
        "0005_organizationrestoreattempt",
    ]


def test_latest_migration_reproduces_the_current_models() -> None:
    """Every model's fields, table, ordering, constraints, and indexes match."""
    executor = MigrationExecutor(connection)
    executor.migrate([MIG_LATEST])
    historical_apps = executor.loader.project_state([MIG_LATEST]).apps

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


def test_prepare_leaves_a_column_migration_unrecorded_without_its_column() -> None:
    """The forward migration adds a column the preserved table does not have."""
    from django.db import connection
    from django.db.migrations.recorder import MigrationRecorder

    app_label, migration_name = _PURGE_HISTORY_MIGRATIONS[-1]
    recorder = MigrationRecorder.Migration.objects
    recorder.filter(app=app_label, name=migration_name).delete()

    table_name = OrganizationPurgeHistory._meta.db_table
    with connection.cursor() as cursor:
        cursor.execute(f'ALTER TABLE "{table_name}" DROP COLUMN "replay_pending"')
    try:
        prepare_organization_purge_history_restore()

        assert not recorder.filter(app=app_label, name=migration_name).exists()
    finally:
        # ``django_db(transaction=True)`` does not roll back this DDL, so put
        # the column and the recorder row back for the rest of the suite.
        with connection.cursor() as cursor:
            cursor.execute(
                f'ALTER TABLE "{table_name}" '
                'ADD COLUMN IF NOT EXISTS "replay_pending" '
                "boolean NOT NULL DEFAULT false"
            )
        recorder.get_or_create(app=app_label, name=migration_name)


def test_prepare_reconciles_the_attempt_table_migration() -> None:
    """The dump-excluded attempt table and its recorder row agree both ways."""
    from unittest.mock import patch

    from django.db.migrations.recorder import MigrationRecorder

    app_label, migration_name = "quickscale_orgs", "0005_organizationrestoreattempt"
    recorder = MigrationRecorder.Migration.objects
    attempt_table = OrganizationRestoreAttempt._meta.db_table
    recorder.get_or_create(app=app_label, name=migration_name)
    present_tables = connection.introspection.table_names()
    with patch.object(
        connection.introspection,
        "table_names",
        return_value=[name for name in present_tables if name != attempt_table],
    ):
        prepare_organization_purge_history_restore()

    assert not recorder.filter(app=app_label, name=migration_name).exists()

    prepare_organization_purge_history_restore()

    assert recorder.filter(app=app_label, name=migration_name).exists()
