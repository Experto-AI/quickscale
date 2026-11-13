"""Follow the listings publication markers onto the project fixture."""

from __future__ import annotations

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("project_tenant_app", "0003_alter_projectlisting_featured_image"),
    ]

    operations = [
        migrations.AddField(
            model_name="projectlisting",
            name="ever_published",
            field=models.BooleanField(default=False, editable=False),
        ),
        migrations.AddField(
            model_name="projectlisting",
            name="slug_history",
            field=models.JSONField(default=list, editable=False),
        ),
    ]
