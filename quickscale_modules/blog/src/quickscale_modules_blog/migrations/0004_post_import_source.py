"""Add an optional organization-scoped identity for imported Blog posts."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("quickscale_blog", "0003_post_slug_history")]

    operations = [
        migrations.AddField(
            model_name="post",
            name="source",
            field=models.CharField(blank=True, editable=False, max_length=64),
        ),
        migrations.AddField(
            model_name="post",
            name="source_id",
            field=models.CharField(
                blank=True, editable=False, max_length=255, null=True
            ),
        ),
        migrations.AddConstraint(
            model_name="post",
            constraint=models.UniqueConstraint(
                condition=models.Q(source_id__isnull=False),
                fields=("organization", "source", "source_id"),
                name="quickscale_blog_post_source_id_organization_unique",
            ),
        ),
    ]
