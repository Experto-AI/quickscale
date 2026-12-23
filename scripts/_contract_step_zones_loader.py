"""
Loader-step conversion for the contract-step ownership-zone report.

``contract_step_zones`` classifies raw declaration dicts; this sibling
converts one loader-parsed step (its typed content check and resolved
version keys) into the raw mapping shape that classification reads, so
the loader/schema vocabulary stays in one place beside the classifier
that consumes it.
"""

from __future__ import annotations

from typing import Any

_TARGET_SCALAR_FIELDS = (
    "contains",
    "sha256",
    "logging_handlers_require_filter",
    "manifest_enabled_setting",
    "manifest_dependency",
    "python_ast_contains",
    "toml_dependency",
    "toml_lockstep_dependency",
    "package_call",
    "managed_region",
    "managed_region_contains",
    "yaml_path",
    "yaml_equals",
)


def _loader_content_check(check: Any) -> dict[str, Any] | None:
    """Return one loader content check as the raw target mapping classification reads."""
    if check is None:
        return None
    targets: list[dict[str, Any]] = []
    for target in check.targets:
        entry: dict[str, Any] = {"path": target.path}
        if target.contains_any is not None:
            entry["contains_any"] = list(target.contains_any)
        for field in _TARGET_SCALAR_FIELDS:
            value = getattr(target, field, None)
            if value is not None:
                entry[field] = value
        if target.optional:
            entry["optional"] = True
        targets.append(entry)
    result: dict[str, Any] = {}
    if targets:
        result["targets"] = targets
    if check.requires_modules:
        result["requires_modules"] = list(check.requires_modules)
    return result


def _loader_step_dict(step: Any) -> dict[str, Any]:
    """
    Return one loader step as a raw step mapping for classification.

    Supersession travels as the loader's resolved ``supersedes_version_keys``
    so classification never re-resolves authored spellings itself.
    """
    entry: dict[str, Any] = {
        "id": step.id,
        "class": step.step_class,
        "minimum": step.minimum,
        "title": step.title,
        "adoption_steps": list(step.manual_adoption_steps),
    }
    check = _loader_content_check(step.content_check)
    if check is not None:
        entry["content_check"] = check
    if step.package_minimum:
        entry["package_minimum"] = step.package_minimum
    supersedes = step.supersedes_version_keys or step.supersedes
    if supersedes:
        entry["supersedes"] = list(supersedes)
    return entry
