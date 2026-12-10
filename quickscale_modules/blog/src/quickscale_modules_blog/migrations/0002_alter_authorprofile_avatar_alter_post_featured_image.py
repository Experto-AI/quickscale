"""Route blog image fields through their owner-aware upload paths."""

from __future__ import annotations

import quickscale_modules_blog.models
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("quickscale_blog", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="authorprofile",
            name="avatar",
            field=quickscale_modules_blog.models.BlogImageField(
                blank=True,
                help_text="Author profile picture",
                null=True,
                upload_to=quickscale_modules_blog.models.blog_avatar_upload_to,
            ),
        ),
        migrations.AlterField(
            model_name="post",
            name="featured_image",
            field=quickscale_modules_blog.models.BlogImageField(
                blank=True,
                help_text="Featured image for the post",
                null=True,
                upload_to=quickscale_modules_blog.models.blog_featured_image_upload_to,
            ),
        ),
    ]
