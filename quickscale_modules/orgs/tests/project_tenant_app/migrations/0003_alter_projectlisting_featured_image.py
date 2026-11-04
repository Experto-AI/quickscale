"""Follow the listings image field onto its owner-aware upload path."""

from __future__ import annotations

import quickscale_modules_listings.models
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("project_tenant_app", "0002_projectlisting_contact_email"),
    ]

    operations = [
        migrations.AlterField(
            model_name="projectlisting",
            name="featured_image",
            field=quickscale_modules_listings.models.ListingImageField(
                blank=True,
                help_text="Featured image for the listing",
                null=True,
                upload_to=quickscale_modules_listings.models.listing_featured_image_upload_to,
            ),
        ),
    ]
