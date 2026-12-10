"""Record listing publication history and previous slugs for durable public URLs."""

from __future__ import annotations

from typing import Any

from django.db import migrations, models


def _backfill_ever_published(apps: Any, schema_editor: Any) -> None:
    """Mark rows that were already public when the marker was introduced."""
    del schema_editor
    listing_model = apps.get_model("quickscale_listings", "Listing")
    listing_model.objects.filter(published_at__isnull=False).update(ever_published=True)
    listing_model.objects.filter(status="published").update(ever_published=True)


class Migration(migrations.Migration):
    dependencies = [
        ("quickscale_listings", "0002_alter_listing_featured_image"),
    ]

    operations = [
        migrations.AddField(
            model_name="listing",
            name="ever_published",
            field=models.BooleanField(default=False, editable=False),
        ),
        migrations.AddField(
            model_name="listing",
            name="slug_history",
            field=models.JSONField(default=list, editable=False),
        ),
        migrations.RunPython(
            code=_backfill_ever_published,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
