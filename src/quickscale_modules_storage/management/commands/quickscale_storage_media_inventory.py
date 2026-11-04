"""Read-only inventory of the configured media backend's keys.

The report joins the backend's objects with the media names stored by every
installed model's ``FileField``/``ImageField`` and by the media URLs embedded
in its text fields, Markdown editor content included.  Text matching is
deliberately conservative: a backend key that appears anywhere in a model's
text counts as referenced, so an unrelated URL carrying the same path can hide
an orphan rather than inflate the report.  It lists two sets and writes nothing:

* keys with no database row — backend objects no installed model references;
* pre-owner keys — objects written before owner-scoped upload paths, whose
  first segment is not ``org/<id>`` or ``user/<id>``.

A project that hides tenant rows behind row-level security supplies an
audited cross-tenant SELECT scope through the ``operator_read_scope_providers``
capability, and the row references are read under it.  A project without such
a provider has no cross-tenant RLS to step around and reads directly; a
provider that cannot supply its scope fails the command instead of reporting
hidden rows as orphans.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from django.apps import apps
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, models

from quickscale_core.runtime import collect_capabilities
from quickscale_modules_storage import services
from quickscale_modules_storage._helpers import (
    is_owner_scoped_media_key,
    list_local_media_inventory,
)
from quickscale_modules_storage.exceptions import StorageError

_COMMAND_NAME = "quickscale_storage_media_inventory"
_SCOPE_REASON = "media inventory: read database row references"

#: Rule 4 capability an installed row-level-security provider declares.
_OPERATOR_READ_SCOPE_CAPABILITY = "operator_read_scope_providers"


def _normalize_media_name(value: Any) -> str:
    """Return one media name in the form both backend listings and rows share."""
    return str(value).strip().replace("\\", "/").lstrip("/")


def _referenced_media_paths() -> set[str]:
    """Return every media name stored by an installed model's file field.

    ``_base_manager`` is deliberate: a tenant model's default manager filters
    by the current organization, while its base manager is the unfiltered
    ``all_objects`` manager, so the report sees every row its read scope
    admits.  Models without a concrete file field are skipped without a query.
    """
    referenced: set[str] = set()
    for model in apps.get_models():
        if model._meta.proxy or not model._meta.managed:
            continue
        file_fields = [
            field
            for field in model._meta.concrete_fields
            if isinstance(field, models.FileField)
        ]
        if not file_fields:
            continue
        rows = model._base_manager.values_list(
            *[field.attname for field in file_fields]
        )
        for row in rows:
            for value in row:
                name = _normalize_media_name(value) if value else ""
                if name:
                    referenced.add(name)
    return referenced


def _embedded_media_texts() -> list[str]:
    """Return the string fields that can embed media URLs.

    Markdownx uploads have no owning file field: the editor stores the object
    and writes its URL into a model's text content.  Blog stores it in a
    ``MarkdownxField`` and listings' description is a plain ``TextField``, so
    every character/text field is read rather than one editor class; a value
    that contains a backend key keeps that object out of the orphan list.
    """
    texts: list[str] = []
    for model in apps.get_models():
        if model._meta.proxy or not model._meta.managed:
            continue
        text_fields = [
            field
            for field in model._meta.concrete_fields
            if isinstance(field, (models.CharField, models.TextField))
        ]
        if not text_fields:
            continue
        rows = model._base_manager.values_list(
            *[field.attname for field in text_fields]
        )
        for row in rows:
            for value in row:
                if value:
                    texts.append(str(value))
    return texts


@contextmanager
def _operator_read_scope() -> Iterator[None]:
    """Read tenant media rows under a supplied audited cross-tenant scope.

    A project without a provider has no cross-tenant RLS to step around and
    reads its rows directly.  A provider that is installed but cannot supply
    its scope fails the command instead of letting hidden rows look like
    orphans, and exactly one provider must declare the capability so two
    scopes can never be composed silently.
    """
    providers = collect_capabilities(_OPERATOR_READ_SCOPE_CAPABILITY)
    if not providers:
        yield
        return
    if len(providers) != 1:
        raise CommandError(
            "Exactly one installed app must supply the audited cross-tenant "
            f"read scope; {len(providers)} declared it."
        )
    provider = providers[0]
    hook = getattr(provider, "command_operator_read_scope", None)
    if not callable(hook):
        raise CommandError(
            "An installed cross-tenant read-scope provider exposes no usable "
            "'command_operator_read_scope' hook."
        )

    from django.db import transaction

    with transaction.atomic():
        with hook(command=_COMMAND_NAME, reason=_SCOPE_REASON):
            yield


def _inventory_source(selection: Any) -> dict[str, Any]:
    """Return the non-secret backend location the report names."""
    if selection.use_s3_compatible:
        return {
            "bucket_name": str(selection.options.get("bucket_name", "")),
            "endpoint_url": str(selection.options.get("endpoint_url", "")),
            "region_name": str(selection.options.get("region_name", "")),
        }
    return {"media_root": str(settings.MEDIA_ROOT)}


def _build_report(
    *,
    selection: Any,
    source: dict[str, Any],
    entries: list[dict[str, Any]],
    referenced_paths: set[str],
    embedded_texts: list[str],
) -> dict[str, Any]:
    """Classify one backend listing against the database references."""
    ordered_entries = sorted(
        entries,
        key=lambda entry: str(entry.get("relative_path", "")),
    )
    referenced = {_normalize_media_name(path) for path in referenced_paths}
    text_corpus = "\n".join(embedded_texts)

    def _is_referenced(entry: dict[str, Any]) -> bool:
        key = _normalize_media_name(entry.get("relative_path"))
        return bool(key) and (key in referenced or key in text_corpus)

    orphaned = [entry for entry in ordered_entries if not _is_referenced(entry)]
    pre_owner = [
        entry
        for entry in ordered_entries
        if not is_owner_scoped_media_key(str(entry.get("relative_path", "")))
    ]
    return {
        "backend": selection.backend,
        "source": source,
        "total_key_count": len(ordered_entries),
        "referenced_key_count": len(ordered_entries) - len(orphaned),
        "orphaned_keys": orphaned,
        "pre_owner_keys": pre_owner,
    }


class Command(BaseCommand):
    """Read-only report: media keys with no database row, and pre-owner keys."""

    help = (
        "List the configured media backend's objects that no installed model's "
        "file field or text content references, and keys written before "
        "owner-scoped uploads. It deletes nothing."
    )

    def add_arguments(self, parser: Any) -> None:
        """Add the structured-output flag."""
        parser.add_argument(
            "--json",
            action="store_true",
            dest="as_json",
            default=False,
            help="Emit the structured inventory report for automation.",
        )

    def _write_report(self, report: dict[str, Any]) -> None:
        """Write the human-readable inventory report."""
        self.stdout.write(self.style.SUCCESS("Media inventory"))
        self.stdout.write(f"Backend: {report['backend']}")
        source = report["source"]
        if "media_root" in source:
            self.stdout.write(f"Media root: {source['media_root']}")
        else:
            self.stdout.write(f"Bucket: {source['bucket_name']}")
        self.stdout.write(f"Keys: {report['total_key_count']}")
        self.stdout.write(f"Referenced keys: {report['referenced_key_count']}")
        self.stdout.write(
            self.style.WARNING(f"Orphaned keys: {len(report['orphaned_keys'])}")
        )
        for entry in report["orphaned_keys"]:
            self.stdout.write(
                f"  {entry['relative_path']} ({entry['size_bytes']} bytes)"
            )
        self.stdout.write(
            self.style.WARNING(f"Pre-owner keys: {len(report['pre_owner_keys'])}")
        )
        for entry in report["pre_owner_keys"]:
            self.stdout.write(
                f"  {entry['relative_path']} ({entry['size_bytes']} bytes)"
            )

    def handle(self, *args: Any, **options: Any) -> None:
        """Build the report without writing to the backend or the database."""
        del args
        try:
            selection = services.select_storage_backend(settings)
            if selection.use_s3_compatible:
                entries = services.list_s3_compatible_media_inventory(settings)
            else:
                entries = list_local_media_inventory(settings.MEDIA_ROOT)
            source = _inventory_source(selection)
            with _operator_read_scope():
                referenced_paths = _referenced_media_paths()
                embedded_texts = _embedded_media_texts()
        except (ImproperlyConfigured, StorageError, ValueError, DatabaseError) as exc:
            raise CommandError(str(exc)) from exc

        report = _build_report(
            selection=selection,
            source=source,
            entries=entries,
            referenced_paths=referenced_paths,
            embedded_texts=embedded_texts,
        )
        if options.get("as_json", False):
            self.stdout.write(json.dumps(report, indent=2, sort_keys=True))
            return
        self._write_report(report)
