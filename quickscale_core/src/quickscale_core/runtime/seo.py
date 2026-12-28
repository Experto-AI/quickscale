"""The shared SEO context builder for public pages and sitemaps.

A public view passes a ``seo`` object to its template; :func:`build_seo` is
the one helper that builds it, and :func:`default_seo` is the noindex object
a logged-in page carries.  The ``qs_ui`` kit's ``{% qs_head %}`` tag reads the
object and emits the document-head tags, so views never write meta tags
themselves.

``canonical`` and ``image`` are URLs.  A model's optional ``get_seo()``
returns the same keys with a relative ``canonical``; the view and the sitemap
each turn it absolute through ``absolute_public_url``, because a model has no
host of its own — the incoming request is only the fallback when no canonical
site origin is configured.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, TypedDict

#: A JSON-LD block: one object or a list of objects.
JsonLd = Mapping[str, Any] | list[Mapping[str, Any]]


class Seo(TypedDict):
    """The document-head context read by ``{% qs_head %}``."""

    title: str
    description: str
    canonical: str
    image: str
    json_ld: JsonLd | None
    noindex: bool
    og_type: str


def build_seo(
    title: str,
    *,
    description: str = "",
    canonical: str = "",
    image: str = "",
    json_ld: JsonLd | None = None,
    noindex: bool = False,
    og_type: str = "website",
) -> Seo:
    """Build and validate one page's ``seo`` context object.

    Every text field is a string and ``noindex`` is a real boolean, so a
    caller cannot pass an object whose template truthiness silently differs
    from its intent.  ``json_ld`` is one JSON object or a list of objects;
    anything else is refused here instead of failing while the page renders.
    """
    text_fields = {
        "title": title,
        "description": description,
        "canonical": canonical,
        "image": image,
        "og_type": og_type,
    }
    for name, value in text_fields.items():
        if not isinstance(value, str):
            raise TypeError(f"seo.{name} must be a string")
    if not isinstance(noindex, bool):
        raise TypeError("seo.noindex must be a boolean")
    _validate_json_ld(json_ld)

    return {
        "title": title,
        "description": description,
        "canonical": canonical,
        "image": image,
        "json_ld": json_ld,
        "noindex": noindex,
        "og_type": og_type,
    }


def default_seo(title: str = "") -> Seo:
    """Return the noindex context a logged-in page carries."""
    return build_seo(title, noindex=True)


def _validate_json_ld(json_ld: JsonLd | None) -> None:
    """Refuse a JSON-LD value that cannot serialize as an object or list."""
    if json_ld is None:
        return
    if isinstance(json_ld, Mapping):
        serializable: Any = json_ld
    elif isinstance(json_ld, list) and all(
        isinstance(item, Mapping) for item in json_ld
    ):
        serializable = json_ld
    else:
        raise TypeError("seo.json_ld must be a mapping or a list of mappings")
    try:
        json.dumps(serializable)
    except (TypeError, ValueError) as exc:
        raise TypeError("seo.json_ld must be JSON-serializable") from exc
