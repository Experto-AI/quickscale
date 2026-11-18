from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("quickscale_orgs", "0003_organizationpurgehistory_effects_completed_at"),
    ]

    operations = [
        migrations.AddField(
            model_name="organizationpurgehistory",
            name="replay_pending",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Set before pg_restore and cleared after the recorded purges "
                    "are re-applied; a set value blocks deploy until a retry clears it."
                ),
            ),
        ),
    ]
