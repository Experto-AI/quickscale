from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("quickscale_orgs", "0002_organizationpurgehistory"),
    ]

    operations = [
        migrations.AddField(
            model_name="organizationpurgehistory",
            name="effects_completed_at",
            field=models.DateTimeField(
                blank=True,
                help_text=(
                    "When the purge's deferred file effects completed; null while "
                    "unproven."
                ),
                null=True,
            ),
        ),
    ]
