"""Template helpers for the backups admin shortcuts."""

from __future__ import annotations

from django import template

from quickscale_core.runtime import maintenance_credentials_available

register = template.Library()


@register.simple_tag
def backup_maintenance_available() -> bool:
    """Return whether this process can dispatch a maintenance operation."""
    return maintenance_credentials_available()
