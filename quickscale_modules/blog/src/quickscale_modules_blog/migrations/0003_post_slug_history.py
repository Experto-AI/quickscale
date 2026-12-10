"""Record post publication history and previous slugs for durable public URLs."""

from __future__ import annotations

from typing import Any

from django.db import migrations, models


def _backfill_ever_published(apps: Any, schema_editor: Any) -> None:
    """Mark rows that were already public when the marker was introduced."""
    del schema_editor
    post_model = apps.get_model("quickscale_blog", "Post")
    post_model.objects.filter(published_at__isnull=False).update(ever_published=True)
    post_model.objects.filter(status="published").update(ever_published=True)


class Migration(migrations.Migration):
    dependencies = [
        (
            "quickscale_blog",
            "0002_alter_authorprofile_avatar_alter_post_featured_image",
        ),
    ]

    operations = [
        migrations.AddField(
            model_name="post",
            name="ever_published",
            field=models.BooleanField(default=False, editable=False),
        ),
        migrations.AddField(
            model_name="post",
            name="slug_history",
            field=models.JSONField(default=list, editable=False),
        ),
        migrations.RunPython(
            code=_backfill_ever_published,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
