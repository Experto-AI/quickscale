from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("quickscale_orgs", "0004_organizationpurgehistory_replay_pending"),
    ]

    operations = [
        migrations.CreateModel(
            name="OrganizationRestoreAttempt",
            fields=[
                (
                    "attempt_id",
                    models.UUIDField(
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("started_at", models.DateTimeField()),
                ("finished_at", models.DateTimeField(blank=True, null=True)),
                (
                    "source",
                    models.CharField(blank=True, default="", max_length=512),
                ),
                (
                    "target_database",
                    models.CharField(blank=True, default="", max_length=255),
                ),
                ("cross_database", models.BooleanField(default=False)),
                ("forward", models.BooleanField(default=False)),
                ("probe_supported", models.BooleanField(default=False)),
                (
                    "probe_name",
                    models.CharField(blank=True, default="", max_length=255),
                ),
                (
                    "outcome",
                    models.CharField(blank=True, default="", max_length=32),
                ),
                ("detail", models.TextField(blank=True, default="")),
                ("probe_found", models.BooleanField(blank=True, null=True)),
                ("legacy_marker", models.BooleanField(default=False)),
                ("history", models.JSONField(blank=True, default=list)),
            ],
            options={
                "ordering": ["-started_at"],
            },
        ),
    ]
