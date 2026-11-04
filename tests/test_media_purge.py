"""The organization purge deletes each declaring module's media objects.

The purge's row transaction commits before the object deletion runs, so a
failed delete is retried by the existing tombstone path instead of the purge
being rolled back.  These tests exercise the declared ``DELETE_FILE`` hooks
through the real management command and a local default storage.
"""

from __future__ import annotations

from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.test import override_settings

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
    assert attempts == ["blog", "blog", "listings"]


@pytest.mark.django_db(transaction=True)
def test_outer_transaction_rollback_keeps_the_media(tmp_path: Path) -> None:
    """A rollback cannot leave committed rows without their objects."""
    organization = Organization.objects.create(
        name="Media Rollback",
        slug="media-rollback",
    )
    blog_file = _write_media(tmp_path, organization, "blog/uploads/2026/03/a.png")

    with override_settings(STORAGES=_local_storage(tmp_path)):
        with pytest.raises(RuntimeError, match="outer rollback"):
            with transaction.atomic():
                call_command(
                    "quickscale_orgs_purge_organization",
                    organization_id=str(organization.pk),
                    confirm=str(organization.pk),
                    stdout=StringIO(),
                    stderr=StringIO(),
                    verbosity=0,
                )
                raise RuntimeError("outer rollback")

    assert blog_file.exists()
    assert Organization.objects.filter(pk=organization.pk).exists()


@pytest.mark.django_db(transaction=True)
def test_tombstone_retry_inside_an_outer_transaction_keeps_the_media(
    tmp_path: Path,
) -> None:
    """An uncommitted tombstone cannot let a retry delete before commit."""
    organization = Organization.objects.create(
        name="Media Retry Rollback",
        slug="media-retry-rollback",
    )
    blog_file = _write_media(tmp_path, organization, "blog/uploads/2026/03/a.png")

    with override_settings(STORAGES=_local_storage(tmp_path)):
        with pytest.raises(RuntimeError, match="outer rollback"):
            with transaction.atomic():
                call_command(
                    "quickscale_orgs_purge_organization",
                    organization_id=str(organization.pk),
                    confirm=str(organization.pk),
                    stdout=StringIO(),
                    stderr=StringIO(),
                    verbosity=0,
                )
                with pytest.raises(CommandError, match="already purged"):
                    call_command(
                        "quickscale_orgs_purge_organization",
                        organization_id=str(organization.pk),
                        confirm=str(organization.pk),
                        stdout=StringIO(),
                        stderr=StringIO(),
                        verbosity=0,
                    )
                raise RuntimeError("outer rollback")

    assert blog_file.exists()
    assert Organization.objects.filter(pk=organization.pk).exists()
