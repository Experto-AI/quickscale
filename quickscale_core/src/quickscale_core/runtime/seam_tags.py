"""The ``quickscale_seam`` template-tag library (Module Conventions rule 31).

The generated project's ``settings/base.py`` registers this library through the
template engine's ``libraries`` option::

    "libraries": {
        "quickscale_seam": "quickscale_core.runtime.seam_tags",
    },

The theme's ``templates/index.html`` loads it and renders the seam as one
non-executable JSON data block with ``{% seam_config_json %}``, so the module
flags and paths resolve at request time from the live settings and shipped
inventory instead of being baked into the user-owned file at generation.  The
theme's static reader hydrates ``window.__QUICKSCALE__`` from that block.
:mod:`quickscale_core.runtime.seam` owns the resolution.
"""

from __future__ import annotations

from typing import Any

from django import template
from django.conf import settings as django_settings
from django.urls import reverse
from django.utils.html import json_script
from django.utils.safestring import mark_safe

from quickscale_core.runtime import seam

register = template.Library()

__all__ = [
    "build_seam_config",
    "seam_config_json",
    "seam_module_api_paths",
    "seam_module_document_paths",
    "seam_module_flags",
    "seam_module_paths",
]

#: The DOM id of the shell's non-executable seam data block.  The theme's
#: ``frontend/src/lib/quickScaleConfig.ts`` reads this id before validation.
SEAM_CONFIG_ELEMENT_ID = "quickscale-config"


def build_seam_config(
    *,
    project_name: str,
    request: Any = None,
    settings_obj: Any = django_settings,
) -> dict[str, Any]:
    """Return the ``window.__QUICKSCALE__`` object as plain JSON-safe data.

    The shell renders this through Django's ``json_script`` so the object is
    transported in a ``<script type="application/json">`` data block that the
    Content Security Policy does not treat as executable script.  Owner mode
    and the current organization come from the request, exactly as the retired
    inline assignment read them.
    """
    org = getattr(request, "org", None) if request is not None else None
    current_org_slug = getattr(org, "slug", None) if org is not None else None
    if not current_org_slug:
        current_org_slug = None
    owner_mode = (
        "saas" if getattr(settings_obj, "QS_ORGS_MODE", "solo") == "saas" else "solo"
    )
    return {
        "projectName": project_name,
        "modules": seam.seam_module_flags(settings_obj),
        "owner": {
            "mode": owner_mode,
            "currentOrgSlug": current_org_slug,
        },
        "modulePaths": seam.seam_module_paths(settings_obj, reverse),
        "moduleApiPaths": seam.seam_module_api_paths(settings_obj, reverse),
        "moduleDocumentPaths": seam.seam_module_document_paths(settings_obj, reverse),
    }


@register.simple_tag(takes_context=True)
def seam_config_json(context: Any, project_name: str = "") -> str:
    """Render the shell's seam as a ``<script type="application/json">`` block."""
    return json_script(
        build_seam_config(
            project_name=project_name,
            request=context.get("request"),
            settings_obj=django_settings,
        ),
        SEAM_CONFIG_ELEMENT_ID,
    )


@register.simple_tag
def seam_module_flags() -> str:
    """Render the ``window.__QUICKSCALE__.modules`` object body."""
    # The body is JavaScript source: module names from the shipped inventory
    # and boolean literals only, so the escaping a ``simple_tag`` would apply
    # to the surrounding punctuation must not run.
    return mark_safe(seam.render_module_flags(seam.seam_module_flags(django_settings)))  # noqa: S308


@register.simple_tag
def seam_module_paths() -> str:
    """Render the ``window.__QUICKSCALE__.modulePaths`` object body."""
    # The body is JavaScript source: quoted paths produced by ``reverse()``,
    # which the retired ``{% url %}`` tag also emitted unescaped here.
    return mark_safe(  # noqa: S308
        seam.render_module_paths(seam.seam_module_paths(django_settings, reverse))
    )


@register.simple_tag
def seam_module_api_paths() -> str:
    """Render the ``window.__QUICKSCALE__.moduleApiPaths`` object body."""
    # The body is JavaScript source: quoted paths produced by ``reverse()``,
    # which the retired ``{% url %}`` tag also emitted unescaped here.
    return mark_safe(  # noqa: S308
        seam.render_module_api_paths(
            seam.seam_module_api_paths(django_settings, reverse)
        )
    )


@register.simple_tag
def seam_module_document_paths() -> str:
    """Render the ``window.__QUICKSCALE__.moduleDocumentPaths`` object body."""
    # The body is JavaScript source: quoted paths produced by ``reverse()``,
    # which the retired ``{% url %}`` tag also emitted unescaped here.
    return mark_safe(  # noqa: S308
        seam.render_module_document_paths(
            seam.seam_module_document_paths(django_settings, reverse)
        )
    )
