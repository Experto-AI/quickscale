"""
Content/hash check parsing for the packaged project-contract declaration.

Split from :mod:`quickscale_core.manifest.loader_sections` so that file
stays below the repository's file-size ceiling; the loader imports these
helpers from this defining module, and nothing here imports the loader.
"""

from __future__ import annotations

import re
from typing import Any

from quickscale_core.manifest.loader_errors import ManifestError
from quickscale_core.manifest.schema import ContentCheckTarget, ContractContentCheck

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _declared_mode_problem(raw_target: dict[str, Any], label: str) -> str | None:
    """Return why the target does not declare exactly one check mode."""
    yaml_mode = (
        raw_target.get("yaml_path") is not None
        or raw_target.get("yaml_equals") is not None
    )
    declared_modes = sum(
        raw_target.get(field) is not None
        for field in (
            "contains",
            "sha256",
            "logging_handlers_require_filter",
            "manifest_enabled_setting",
        )
    ) + int(yaml_mode)
    if declared_modes != 1:
        return (
            f"'{label}' must declare exactly one of 'contains', 'sha256', "
            "'logging_handlers_require_filter', 'manifest_enabled_setting' or "
            "the 'yaml_path'/'yaml_equals' pair"
        )
    return None


def _yaml_mode_problem(raw_target: dict[str, Any], label: str) -> str | None:
    """Return why the YAML value mode is malformed, or ``None``."""
    yaml_path = raw_target.get("yaml_path")
    yaml_equals = raw_target.get("yaml_equals")
    if yaml_path is None and yaml_equals is None:
        return None
    if (
        not isinstance(yaml_path, str)
        or not yaml_path
        or not isinstance(yaml_equals, str)
        or not yaml_equals
    ):
        return (
            f"'{label}' must declare 'yaml_path' and 'yaml_equals' together "
            "as non-empty strings"
        )
    if any(
        not segment or segment.strip() != segment for segment in yaml_path.split(".")
    ):
        return (
            f"'{label}.yaml_path' must be a dot-separated mapping path with "
            "non-empty segments"
        )
    return None


def _mode_value_problem(raw_target: dict[str, Any], label: str) -> str | None:
    """Return why a declared mode's value is malformed, or ``None``."""
    contains = raw_target.get("contains")
    if contains is not None and (not isinstance(contains, str) or not contains):
        return f"'{label}.contains' must be a non-empty string"
    sha256 = raw_target.get("sha256")
    if sha256 is not None and (
        not isinstance(sha256, str) or not _SHA256_RE.match(sha256)
    ):
        return f"'{label}.sha256' must be a 64-character hex digest"
    required_filter = raw_target.get("logging_handlers_require_filter")
    if required_filter is not None and (
        not isinstance(required_filter, str) or not required_filter
    ):
        return f"'{label}.logging_handlers_require_filter' must be a non-empty string"
    enabled_setting = raw_target.get("manifest_enabled_setting")
    if enabled_setting is not None and (
        not isinstance(enabled_setting, str) or not enabled_setting
    ):
        return f"'{label}.manifest_enabled_setting' must be a non-empty string"
    return _yaml_mode_problem(raw_target, label)


def _parse_contract_content_target(raw_target: Any, label: str) -> ContentCheckTarget:
    """Parse one content/hash check target, refusing an ambiguous shape."""
    if not isinstance(raw_target, dict):
        raise ManifestError(f"'{label}' must be a mapping")

    path = raw_target.get("path")
    if not isinstance(path, str) or not path:
        raise ManifestError(f"'{label}.path' must be a non-empty string")

    mode_problem = _declared_mode_problem(raw_target, label)
    if mode_problem is not None:
        raise ManifestError(mode_problem)
    value_problem = _mode_value_problem(raw_target, label)
    if value_problem is not None:
        raise ManifestError(value_problem)

    optional = raw_target.get("optional", False)
    if not isinstance(optional, bool):
        raise ManifestError(f"'{label}.optional' must be a boolean")
    return ContentCheckTarget(
        path=path,
        contains=raw_target.get("contains"),
        sha256=raw_target.get("sha256"),
        logging_handlers_require_filter=raw_target.get(
            "logging_handlers_require_filter"
        ),
        manifest_enabled_setting=raw_target.get("manifest_enabled_setting"),
        yaml_path=raw_target.get("yaml_path"),
        yaml_equals=raw_target.get("yaml_equals"),
        optional=optional,
    )


def _parse_contract_content_check(
    raw_check: Any, label: str
) -> ContractContentCheck | None:
    """Parse a step's optional content/hash check.

    A check declares either one target with ``path`` plus exactly one of
    ``contains``, ``sha256``, ``logging_handlers_require_filter``,
    ``manifest_enabled_setting`` and the ``yaml_path``/``yaml_equals`` pair,
    or a non-empty ``targets`` list of such targets.  The forms are mutually
    exclusive, so a check never mixes a single path with a target list.  A
    malformed check fails closed instead of being dropped.
    ``requires_modules`` optionally limits the whole check to projects that
    install every named module.
    """
    if raw_check is None:
        return None
    if not isinstance(raw_check, dict):
        raise ManifestError(f"'{label}.content_check' must be a mapping")

    requires_modules = raw_check.get("requires_modules", [])
    if not isinstance(requires_modules, list) or any(
        not isinstance(module, str) or not module for module in requires_modules
    ):
        raise ManifestError(
            f"'{label}.content_check.requires_modules' must be a list of "
            "non-empty module names"
        )

    if "targets" in raw_check:
        if any(
            key in raw_check
            for key in (
                "path",
                "contains",
                "sha256",
                "logging_handlers_require_filter",
                "manifest_enabled_setting",
                "yaml_path",
                "yaml_equals",
            )
        ):
            raise ManifestError(
                f"'{label}.content_check' must declare either one target "
                "with 'path' or a 'targets' list, not both"
            )
        raw_targets = raw_check.get("targets")
        if not isinstance(raw_targets, list) or not raw_targets:
            raise ManifestError(
                f"'{label}.content_check.targets' must be a non-empty list"
            )
        return ContractContentCheck(
            targets=tuple(
                _parse_contract_content_target(
                    raw_target, f"{label}.content_check.targets[{index}]"
                )
                for index, raw_target in enumerate(raw_targets)
            ),
            requires_modules=tuple(requires_modules),
        )

    return ContractContentCheck(
        targets=(
            _parse_contract_content_target(
                {
                    "path": raw_check.get("path"),
                    "contains": raw_check.get("contains"),
                    "sha256": raw_check.get("sha256"),
                    "logging_handlers_require_filter": raw_check.get(
                        "logging_handlers_require_filter"
                    ),
                    "manifest_enabled_setting": raw_check.get(
                        "manifest_enabled_setting"
                    ),
                    "yaml_path": raw_check.get("yaml_path"),
                    "yaml_equals": raw_check.get("yaml_equals"),
                    "optional": raw_check.get("optional", False),
                },
                f"{label}.content_check",
            ),
        ),
        requires_modules=tuple(requires_modules),
    )
