"""The organization purge deletes each declaring module's media objects.

The purge's row transaction commits before the object deletion runs, so a
failed delete is retried by the existing tombstone path instead of the purge
being rolled back.  These tests exercise the declared ``DELETE_FILE`` hooks
through the real management command and a local default storage.
"""

from __future__ import annotations

from datetime import timedelta
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.test import override_settings
from django.utils import timezone

from quickscale_core.dr_engine import _purge_barrier
from quickscale_modules_orgs.models import Organization, OrganizationTombstone
from quickscale_modules_storage import services as storage_services
from quickscale_modules_storage.exceptions import StorageError


def _local_storage(tmp_path: Path) -> dict[str, Any]:
    """Point Django's default storage at the test media root."""
    return {
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {"location": str(tmp_path)},
        }
    }


def _write_media(root: Path, organization: Organization, relative: str) -> Path:
    """Create one stored object under *organization*'s owner prefix."""
    path = root / "org" / organization.pk.hex / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"media")
    return path


@pytest.mark.django_db(transaction=True)
def test_purge_deletes_objects_under_the_organization_prefix(
    tmp_path: Path,
) -> None:
    """An org purge leaves no object under its prefix and keeps other orgs'."""
    organization = Organization.objects.create(
        name="Media Purge",
        slug="media-purge",
    )
    other = Organization.objects.create(
        name="Media Purge Neighbour",
        slug="media-purge-neighbour",
    )
    blog_file = _write_media(tmp_path, organization, "blog/uploads/2026/03/a.png")
    listing_file = _write_media(
        tmp_path,
        organization,
        "listings/images/2026/03/b.png",
    )
    other_file = _write_media(tmp_path, other, "blog/uploads/2026/03/c.png")

    with override_settings(STORAGES=_local_storage(tmp_path)):
        call_command(
            "quickscale_orgs_purge_organization",
            organization_id=str(organization.pk),
            confirm=str(organization.pk),
            stdout=StringIO(),
            stderr=StringIO(),
            verbosity=0,
        )

    assert not blog_file.exists()
    assert not listing_file.exists()
    assert list((tmp_path / "org" / organization.pk.hex).rglob("*")) == []
    assert other_file.exists()


@pytest.mark.django_db(transaction=True)
def test_failed_media_delete_is_retried_by_the_tombstone_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed object delete fails the command, and a re-run heals it."""
    organization = Organization.objects.create(
        name="Media Retry",
        slug="media-retry",
    )
    blog_file = _write_media(tmp_path, organization, "blog/uploads/2026/03/a.png")
    listing_file = _write_media(
        tmp_path,
        organization,
        "listings/images/2026/03/b.png",
    )
    attempts: list[str | None] = []
    real_delete = storage_services.delete_organization_media

    def flaky_delete(
        organization_id: object,
        *,
        module_name: str | None = None,
    ) -> int:
        attempts.append(module_name)
        if module_name == "blog" and attempts.count("blog") == 1:
            raise StorageError("provider unavailable")
        return real_delete(organization_id, module_name=module_name)

    monkeypatch.setattr(
        storage_services,
        "delete_organization_media",
        flaky_delete,
    )

    with override_settings(STORAGES=_local_storage(tmp_path)):
        with pytest.raises(CommandError, match="could not be deleted"):
            call_command(
                "quickscale_orgs_purge_organization",
                organization_id=str(organization.pk),
                confirm=str(organization.pk),
                stdout=StringIO(),
                stderr=StringIO(),
                verbosity=0,
            )

        assert blog_file.exists()
        assert listing_file.exists()
        assert OrganizationTombstone.objects.filter(
            organization_id=organization.pk
        ).exists()

        with pytest.raises(CommandError, match="already purged"):
            call_command(
                "quickscale_orgs_purge_organization",
                organization_id=str(organization.pk),
                confirm=str(organization.pk),
                stdout=StringIO(),
                stderr=StringIO(),
                verbosity=0,
            )

    assert not blog_file.exists()
    assert not listing_file.exists()
    # The suite-installed media-obligation app is discovered first by app
    # label; the first purge reaches it, then fails on blog.  The tombstone
    # retry repeats the app (idempotent), completes blog, then runs listings.
    assert attempts == ["obligation", "blog", "obligation", "blog", "listings"]


@pytest.mark.django_db(transaction=True)
def test_nested_purge_is_refused_and_keeps_the_media(tmp_path: Path) -> None:
    """A caller-owned outer transaction is refused before any deletion."""
    organization = Organization.objects.create(
        name="Media Nested Refusal",
        slug="media-nested-refusal",
    )
    blog_file = _write_media(tmp_path, organization, "blog/uploads/2026/03/a.png")

    with override_settings(STORAGES=_local_storage(tmp_path)):
        with pytest.raises(CommandError, match="outer transaction"):
            with transaction.atomic():
                call_command(
                    "quickscale_orgs_purge_organization",
                    organization_id=str(organization.pk),
                    confirm=str(organization.pk),
                    stdout=StringIO(),
                    stderr=StringIO(),
                    verbosity=0,
                )

    assert blog_file.exists()
    assert Organization.objects.filter(pk=organization.pk).exists()
    assert not OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_capture_between_a_failed_media_delete_and_its_retry_requires_replay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The purge stays restorable; its media still waits for the retried effects."""
    organization = Organization.objects.create(
        name="Barrier Retry",
        slug="barrier-retry",
    )
    blog_file = _write_media(tmp_path, organization, "blog/uploads/2026/03/a.png")
    real_delete = storage_services.delete_organization_media
    failed = {"value": False}

    def flaky_delete(
        organization_id: object,
        *,
        module_name: str | None = None,
    ) -> int:
        if module_name == "blog" and not failed["value"]:
            failed["value"] = True
            raise StorageError("provider unavailable")
        return real_delete(organization_id, module_name=module_name)

    monkeypatch.setattr(
        storage_services,
        "delete_organization_media",
        flaky_delete,
    )

    with override_settings(STORAGES=_local_storage(tmp_path), BASE_DIR=tmp_path):
        with pytest.raises(CommandError, match="could not be deleted"):
            call_command(
                "quickscale_orgs_purge_organization",
                organization_id=str(organization.pk),
                confirm=str(organization.pk),
                stdout=StringIO(),
                stderr=StringIO(),
                verbosity=0,
            )
        # This is the recovery point a scheduled capture would record while
        # the failed file effects are still outstanding.
        capture_point = timezone.now()

        with pytest.raises(CommandError, match="already purged"):
            call_command(
                "quickscale_orgs_purge_organization",
                organization_id=str(organization.pk),
                confirm=str(organization.pk),
                stdout=StringIO(),
                stderr=StringIO(),
                verbosity=0,
            )

        decision = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=capture_point,
        )
        media_decision = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=capture_point,
            require_effects_proof=True,
        )
        after_retry = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=timezone.now() + timedelta(seconds=1),
            require_effects_proof=True,
        )

    assert not blog_file.exists()
    assert decision.allowed
    assert decision.plan.organizations == ()
    assert not media_decision.allowed
    assert organization.pk in {
        item.organization_id for item in media_decision.plan.organizations
    }
    assert media_decision.plan.pending_organization_ids == ()
    assert after_retry.allowed
