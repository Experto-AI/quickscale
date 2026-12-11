"""Media-ownership conformance gates.

Every installed ``FileField``/``ImageField`` owned by a QuickScale module must
use an owner-aware upload path: a callable that, given an owner-bearing
instance, returns a key whose first segment is ``org/<id>`` or ``user/<id>``.
A fixed ``upload_to`` prefix, a callable that drops the owner, or a callable
that cannot resolve the instance's owner fails the gate, so a new media field
cannot ship unowned.

A tenant media model must also be covered by a ``DELETE_FILE`` purge
obligation declared by its app.  The owner prefix makes objects deletable;
the obligation is what makes the purge actually delete them, so a new
tenant-owned upload cannot ship with no deletion path.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

from django.apps import apps
from django.db import models

from quickscale_core.runtime import collect_capabilities
from quickscale_modules_orgs.removal import (
    OrganizationRemovalObligation,
    RemovalAction,
    RemovalBoundary,
)
from quickscale_modules_orgs.tenancy import has_organization_id_field

MODULE_APP_LABEL_PREFIX = "quickscale_"


class _FixedUploadField:
    """A pre-owner field shape: a static upload prefix, no owner."""

    name = "image"
    upload_to = "blog/images/"


class _UnownedUploadField:
    """A callable that builds a key without the instance's owner."""

    name = "image"

    @staticmethod
    def upload_to(instance: Any, filename: str) -> str:
        del instance
        return f"blog/images/{filename}"


class _UnresolvableOwnerField:
    """A callable that reads an owner the instance does not carry."""

    name = "image"

    @staticmethod
    def upload_to(instance: Any, filename: str) -> str:
        return f"org/{instance.organization.id}/blog/uploads/{filename}"


class _OwnedUploadField:
    """A conforming callable that carries the organization segment."""

    name = "image"

    @staticmethod
    def upload_to(instance: Any, filename: str) -> str:
        return f"org/{instance.organization_id.hex}/blog/uploads/{filename}"


def _owner_aware_violations(
    fields: list[tuple[str, Any]],
    owner_instance: SimpleNamespace,
) -> list[str]:
    """Return one message per media field whose key carries no valid owner."""
    violations: list[str] = []
    expected_segments = {
        f"org/{owner_instance.organization_id.hex}",
        f"user/{owner_instance.user_id}",
    }

    for label, field in fields:
        upload_to = getattr(field, "upload_to", None)
        if not callable(upload_to):
            violations.append(f"{label} uses a fixed upload_to ({upload_to!r})")
            continue

        try:
            path = upload_to(owner_instance, "photo.png")
        except (AttributeError, TypeError, ValueError) as error:
            violations.append(f"{label} cannot resolve an owner: {error}")
            continue

        segments = str(path).split("/")
        if len(segments) < 2 or segments[0] not in {"org", "user"}:
            violations.append(f"{label} returns an unowned key {path!r}")
            continue
        if f"{segments[0]}/{segments[1]}" not in expected_segments:
            violations.append(f"{label} returns the wrong owner segment {path!r}")

    return violations


def _module_media_fields() -> list[tuple[str, Any]]:
    """Return every media field on a concrete QuickScale module model."""
    fields: list[tuple[str, Any]] = []
    for model in apps.get_models(include_auto_created=True):
        if not model._meta.app_label.startswith(MODULE_APP_LABEL_PREFIX):
            continue
        if model._meta.abstract or model._meta.proxy:
            continue
        for field in model._meta.get_fields():
            if isinstance(field, models.FileField):
                fields.append((f"{model._meta.label}.{field.name}", field))
    return fields


def test_every_module_media_field_uses_the_owner_aware_path() -> None:
    """The closed-world gate: no shipped media field allocates an unowned key."""
    fields = _module_media_fields()
    assert fields, "the gate must see at least one module media field"

    owner_instance = SimpleNamespace(
        organization_id=uuid4(),
        user_id=424242,
    )

    assert _owner_aware_violations(fields, owner_instance) == []


def test_gate_flags_a_fixed_upload_to() -> None:
    """A static upload prefix is reported as unowned."""
    owner_instance = SimpleNamespace(organization_id=uuid4(), user_id=1)
    field = _FixedUploadField()

    violations = _owner_aware_violations(
        [("FakeModel.image", field)],
        owner_instance,
    )

    assert violations == ["FakeModel.image uses a fixed upload_to ('blog/images/')"]


def test_gate_flags_a_callable_that_drops_the_owner() -> None:
    """A callable without an owner segment is reported."""
    owner_instance = SimpleNamespace(organization_id=uuid4(), user_id=1)
    field = _UnownedUploadField()

    violations = _owner_aware_violations(
        [("FakeModel.image", field)],
        owner_instance,
    )

    assert violations == [
        "FakeModel.image returns an unowned key 'blog/images/photo.png'"
    ]


def test_gate_flags_a_callable_that_cannot_resolve_an_owner() -> None:
    """A callable reading a missing owner attribute is reported."""
    owner_instance = SimpleNamespace(organization_id=uuid4(), user_id=1)
    field = _UnresolvableOwnerField()

    violations = _owner_aware_violations(
        [("FakeModel.image", field)],
        owner_instance,
    )

    assert len(violations) == 1
    assert violations[0].startswith("FakeModel.image cannot resolve an owner:")


def test_gate_accepts_an_owner_aware_callable() -> None:
    """A callable that carries the owner segment passes (no false positive)."""
    owner_instance = SimpleNamespace(organization_id=uuid4(), user_id=1)
    field = _OwnedUploadField()

    assert _owner_aware_violations([("FakeModel.image", field)], owner_instance) == []


def _declared_delete_file_apps() -> set[str]:
    """Return the app labels declaring a ``DELETE_FILE`` purge obligation."""
    declared: set[str] = set()

    def _observe(app_config: Any, entries: tuple[object, ...]) -> None:
        for entry in entries:
            obligation = cast(OrganizationRemovalObligation, entry)
            if (
                obligation.action_for(RemovalBoundary.PURGE)
                is RemovalAction.DELETE_FILE
            ):
                declared.add(app_config.label)

    collect_capabilities("removal_obligations", on_declared=_observe)
    return declared


def _tenant_media_fields() -> list[tuple[str, str]]:
    """Return each shipped tenant media field's label and declaring app label.

    The gate covers QuickScale module apps.  A project app may extend a
    module's abstract model (a project listing inheriting ``AbstractListing``);
    that model's upload path still carries the module's segment, so the
    module's obligation already deletes its objects and the project app must
    not be asked for a second prefix it does not own.
    """
    fields: list[tuple[str, str]] = []
    for model in apps.get_models(include_auto_created=True):
        if not model._meta.app_label.startswith(MODULE_APP_LABEL_PREFIX):
            continue
        if model._meta.abstract or model._meta.proxy:
            continue
        if not has_organization_id_field(model):
            continue
        for field in model._meta.get_fields():
            if isinstance(field, models.FileField):
                fields.append(
                    (f"{model._meta.label}.{field.name}", model._meta.app_label)
                )
    return fields


def _uncovered_tenant_media(
    fields: list[tuple[str, str]],
    covered_apps: set[str],
) -> list[str]:
    """Return the tenant media fields whose app declares no purge obligation."""
    return [label for label, app_label in fields if app_label not in covered_apps]


def test_every_tenant_media_model_declares_a_delete_file_obligation() -> None:
    """The closed-world gate: no tenant-owned media ships without a purge path."""
    fields = _tenant_media_fields()
    assert fields, "the gate must see at least one tenant media field"

    assert _uncovered_tenant_media(fields, _declared_delete_file_apps()) == []


def test_gate_flags_a_tenant_media_model_with_no_obligation() -> None:
    """An app with no ``DELETE_FILE`` declaration leaves its media uncovered."""
    assert _uncovered_tenant_media(
        [("DemoTenant.image", "quickscale_demo")],
        set(),
    ) == ["DemoTenant.image"]


def test_gate_accepts_a_tenant_media_model_whose_app_declares_the_obligation() -> None:
    """A declaring app covers every tenant media field it owns."""
    assert (
        _uncovered_tenant_media(
            [("DemoTenant.image", "quickscale_demo")],
            {"quickscale_demo"},
        )
        == []
    )
