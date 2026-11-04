"""Database-backed media fixture for the storage inventory report tests."""

from django.db import models
from markdownx.models import MarkdownxField


class InventoryMedia(models.Model):
    """One row whose file fields can reference media keys."""

    image = models.ImageField(upload_to="fixtures/images/", blank=True, null=True)
    document = models.FileField(upload_to="fixtures/documents/", blank=True)
    content = MarkdownxField(blank=True, default="")
    description = models.TextField(blank=True, default="")

    class Meta:
        app_label = "tests"
        verbose_name = "Inventory media"
        verbose_name_plural = "Inventory media"
