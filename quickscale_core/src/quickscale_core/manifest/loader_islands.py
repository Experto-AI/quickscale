"""Manifest parsing for a module's island declarations (SA391).

A module declares each custom-element island in the top-level ``islands``
section: a list of ``{tag, entry}`` mappings.  The loader validates the
section's shape and the custom-element name, including the manifest-owned
``qs-<module>-`` prefix; the entry file is only checked against the installed
module by ``quickscale check``, so an embedded historical copy and a bundled
manifest stay readable where the file layout differs.

The manifest carries no per-island options: props travel on the element's
``data-qs-props`` attribute, one tag owns one Vite entry, and an unknown key is
an error rather than a silently inert declaration.  The declaration is the
manifest's source for the island's Vite entry.
"""

from __future__ import annotations

import re
from typing import Any

from quickscale_core.manifest.loader_errors import ManifestError
from quickscale_core.manifest.schema import IslandDeclaration

#: The keys one island declaration may carry.
_ISLAND_KEYS = frozenset({"tag", "entry"})

#: A custom-element name: lowercase ASCII, at least one hyphen, no uppercase.
#: The HTML parser only upgrades a lowercase hyphenated name to a custom
#: element, so any other spelling would render an inert unknown element.
_CUSTOM_ELEMENT_NAME = re.compile(r"[a-z][a-z0-9._-]*-[a-z0-9._-]*\Z")

#: Tokens a module-relative entry path never carries.
_ENTRY_FORBIDDEN_TOKENS = ("?", "#", "<", ">", "\\")


def _parse_island_tag(tag: Any, index: int, declared_name: str) -> str:
    """Validate one island's custom-element name and module prefix."""
    if not isinstance(tag, str) or not tag:
        raise ManifestError(
            f"islands[{index}].tag must be a non-empty custom-element name",
            declared_name,
        )
    if _CUSTOM_ELEMENT_NAME.fullmatch(tag) is None:
        raise ManifestError(
            f"islands[{index}].tag {tag!r} is not a custom-element name "
            "(lowercase ASCII containing a hyphen, e.g. 'qs-blog-plan-picker')",
            declared_name,
        )
    prefix = f"qs-{declared_name}-"
    if not tag.startswith(prefix):
        raise ManifestError(
            f"islands[{index}].tag {tag!r} must start with {prefix!r} "
            "(the manifest's module name)",
            declared_name,
        )
    if not tag[len(prefix) :]:
        raise ManifestError(
            f"islands[{index}].tag {tag!r} must name a purpose after {prefix!r}",
            declared_name,
        )
    return tag


def _parse_island_entry(entry: Any, index: int, declared_name: str) -> str:
    """Validate one island's module-relative entry file path."""
    if not isinstance(entry, str) or not entry:
        raise ManifestError(
            f"islands[{index}].entry must be a non-empty module-relative file path",
            declared_name,
        )
    if entry.startswith("/"):
        raise ManifestError(
            f"islands[{index}].entry must be a module-relative file path with "
            f"no leading slash (got {entry!r})",
            declared_name,
        )
    if any(token in entry for token in _ENTRY_FORBIDDEN_TOKENS):
        raise ManifestError(
            f"islands[{index}].entry must not carry a query string, fragment, "
            f"angle bracket, or backslash (got {entry!r})",
            declared_name,
        )
    segments = entry.split("/")
    if any(segment in {"", ".", ".."} for segment in segments):
        raise ManifestError(
            f"islands[{index}].entry must name one file below the module "
            f"directory, with no empty, '.' or '..' segment (got {entry!r})",
            declared_name,
        )
    return entry


def _parse_islands(
    data: dict[str, Any], declared_name: str
) -> tuple[IslandDeclaration, ...]:
    """Parse and validate the optional top-level ``islands`` section.

    Args:
        data: The full parsed YAML data dictionary.
        declared_name: The manifest's own declared ``name`` (required and
            validated before this section is parsed).  The tag prefix is
            checked against it, never against a caller-supplied diagnostic
            label, so a manifest read without one still validates ownership.

    Returns:
        The declared islands in declaration order, or an empty tuple when the
        section is absent.

    Raises:
        ManifestError: If the section is not a list, is empty, an entry is not
            a mapping, declares an unknown key, carries a malformed tag or
            entry, or repeats a tag.
    """
    raw_section = data.get("islands")
    if raw_section is None:
        return ()

    if not isinstance(raw_section, list):
        raise ManifestError("'islands' must be a list", declared_name)
    if not raw_section:
        raise ManifestError(
            "'islands' must declare at least one island",
            declared_name,
        )

    declarations: list[IslandDeclaration] = []
    seen_tags: set[str] = set()
    for index, entry in enumerate(raw_section):
        if not isinstance(entry, dict):
            raise ManifestError(
                f"islands[{index}] must be a mapping",
                declared_name,
            )
        unknown_keys = [key for key in entry if key not in _ISLAND_KEYS]
        if unknown_keys:
            allowed = ", ".join(sorted(_ISLAND_KEYS))
            raise ManifestError(
                f"islands[{index}] declares unknown key '{unknown_keys[0]}' "
                f"(allowed: {allowed})",
                declared_name,
            )
        tag = _parse_island_tag(entry.get("tag"), index, declared_name)
        if tag in seen_tags:
            raise ManifestError(
                f"islands declares duplicate tag '{tag}'",
                declared_name,
            )
        seen_tags.add(tag)
        declarations.append(
            IslandDeclaration(
                tag=tag,
                entry=_parse_island_entry(entry.get("entry"), index, declared_name),
            )
        )

    return tuple(declarations)


__all__ = ["_parse_islands"]
