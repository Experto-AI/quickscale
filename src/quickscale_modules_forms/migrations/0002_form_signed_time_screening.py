"""Add the per-form signed time-token switch, off by default."""

from __future__ import annotations

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("quickscale_forms", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="form",
            name="signed_time_token_enabled",
            field=models.BooleanField(default=False),
        ),
    ]
