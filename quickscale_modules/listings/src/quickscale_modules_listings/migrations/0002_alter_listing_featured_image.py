"""Route the listing image through its owner-aware upload path."""

from __future__ import annotations

import quickscale_modules_listings.models
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("quickscale_listings", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="listing",
            name="featured_image",
            field=quickscale_modules_listings.models.ListingImageField(
                blank=True,
                help_text="Featured image for the listing",
                null=True,
                upload_to=quickscale_modules_listings.models.listing_featured_image_upload_to,
            ),
        ),
    ]
