#!/usr/bin/env python3
"""
Private sibling: validate the workspace-package roster in ``gate_registry.json``.

The roster is the one distribution list every gate derives its package roots
from (SA425).  This module owns its structural contract; ``workspace_packages``
owns the gate semantics, version surfaces and generated Make include.  Keeping
the schema check here leaves the registry facade inside the file-size limit and
follows the split-facade seams used by the rest of the registry tooling.
"""

from __future__ import annotations

import re
from typing import Any

from _gate_registry_metadata import SchemaValidationError

_PACKAGE_KEYS = frozenset(
    {
        "name",
        "distribution",
        "release_order",
        "section",
        "source",
        "tests",
        "version_file",
        "version_style",
        "excluded_from",
    }
)
_PACKAGES_KEYS = frozenset({"description", "roots"})
_PATH_RE = re.compile(r"^[a-z0-9][a-z0-9_./-]*$")
_SECTION_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_VERSION_STYLES = frozenset({"embedded", "dunder"})


def _require_string(value: Any, path: str) -> str:
    """Return *value* when it is a non-empty string, else raise the schema error."""
    if not isinstance(value, str) or not value:
        raise SchemaValidationError("registry", path, "must be a non-empty string")
    return value


def _require_path(value: Any, path: str) -> str:
    """Return a repository-relative path string with no traversal or glob."""
    text = _require_string(value, path)
    if text.startswith("/") or ".." in text.split("/") or not _PATH_RE.fullmatch(text):
        raise SchemaValidationError(
            "registry", path, f"must be a canonical repository-relative path: {text!r}"
        )
    return text


def _validate_optional_path(value: Any, path: str) -> None:
    """Accept ``null`` or a canonical repository-relative path."""
    if value is not None:
        _require_path(value, path)


def _validate_entry(entry: Any, index: int, seen: dict[str, str]) -> None:
    """Validate one roster entry and record its unique names."""
    path = f"packages.roots.{index}"
    if not isinstance(entry, dict):
        raise SchemaValidationError("registry", path, "must be a JSON object")
    unknown = set(entry) - _PACKAGE_KEYS
    if unknown:
        raise SchemaValidationError(
            "registry", path, f"unknown key(s): {', '.join(sorted(unknown))}"
        )
    missing = _PACKAGE_KEYS - set(entry)
    if missing:
        raise SchemaValidationError(
            "registry", path, f"missing required key(s): {', '.join(sorted(missing))}"
        )

    name = _require_string(entry["name"], f"{path}.name")
    distribution = _require_string(entry["distribution"], f"{path}.distribution")
    section = _require_string(entry["section"], f"{path}.section")
    if not _SECTION_RE.fullmatch(section):
        raise SchemaValidationError(
            "registry", f"{path}.section", f"must be a make-safe section name: {section!r}"
        )
    source = _require_path(entry["source"], f"{path}.source")
    _validate_optional_path(entry["tests"], f"{path}.tests")
    _validate_optional_path(entry["version_file"], f"{path}.version_file")

    style = entry["version_style"]
    if entry["version_file"] is None:
        if style is not None:
            raise SchemaValidationError(
                "registry",
                f"{path}.version_style",
                "must be null when version_file is null",
            )
    elif style not in _VERSION_STYLES:
        raise SchemaValidationError(
            "registry",
            f"{path}.version_style",
            f"must be one of {', '.join(sorted(_VERSION_STYLES))} when version_file is set",
        )

    release_order = entry["release_order"]
    if release_order is not None and (
        not isinstance(release_order, int) or isinstance(release_order, bool) or release_order < 1
    ):
        raise SchemaValidationError(
            "registry",
            f"{path}.release_order",
            "must be null (not published) or a positive non-boolean integer",
        )

    excluded = entry["excluded_from"]
    if not isinstance(excluded, dict):
        raise SchemaValidationError("registry", f"{path}.excluded_from", "must be an object")
    for gate, reason in excluded.items():
        _require_string(gate, f"{path}.excluded_from key")
        _require_string(reason, f"{path}.excluded_from.{gate}")

    for label, value in (
        ("name", name),
        ("distribution", distribution),
        ("section", section),
        ("source", source),
    ):
        previous = seen.get(f"{label}:{value}")
        if previous is not None:
            raise SchemaValidationError(
                "registry",
                path,
                f"duplicate {label} {value!r} (also at {previous})",
            )
        seen[f"{label}:{value}"] = path


def _validate_packages(data: dict[str, Any]) -> None:
    """Validate the optional top-level ``packages`` roster."""
    packages = data.get("packages")
    if packages is None:
        return
    if not isinstance(packages, dict):
        raise SchemaValidationError("registry", "packages", "must be a JSON object")
    unknown = set(packages) - _PACKAGES_KEYS
    if unknown:
        raise SchemaValidationError(
            "registry", "packages", f"unknown key(s): {', '.join(sorted(unknown))}"
        )
    missing = _PACKAGES_KEYS - set(packages)
    if missing:
        raise SchemaValidationError(
            "registry", "packages", f"missing required key(s): {', '.join(sorted(missing))}"
        )
    _require_string(packages["description"], "packages.description")
    roots = packages["roots"]
    if not isinstance(roots, list) or not roots:
        raise SchemaValidationError("registry", "packages.roots", "must be a non-empty list")
    seen: dict[str, str] = {}
    seen_orders: dict[int, str] = {}
    for index, entry in enumerate(roots):
        _validate_entry(entry, index, seen)
        order = entry["release_order"]
        if order is None:
            continue
        previous = seen_orders.get(order)
        if previous is not None:
            raise SchemaValidationError(
                "registry",
                f"packages.roots.{index}.release_order",
                f"duplicate release_order {order} (also at {previous})",
            )
        seen_orders[order] = f"packages.roots.{index}"
