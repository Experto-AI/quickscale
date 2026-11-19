"""
Content/hash check parsing for the packaged project-contract declaration.

Split from :mod:`quickscale_core.manifest.loader_sections` (SA463) so that file
stays below the repository's file-size ceiling; the loader imports these
helpers from this defining module, and nothing here imports the loader.
"""

from __future__ import annotations

import re
from typing import Any

from quickscale_core.manifest.loader_errors import ManifestError
from quickscale_core.manifest.schema import ContentCheckTarget, ContractContentCheck

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _parse_contract_content_target(raw_target: Any, label: str) -> ContentCheckTarget:
    """Parse one content/hash check target, refusing an ambiguous shape."""
    if not isinstance(raw_target, dict):
        raise ManifestError(f"'{label}' must be a mapping")

    path = raw_target.get("path")
    if not isinstance(path, str) or not path:
        raise ManifestError(f"'{label}.path' must be a non-empty string")

    contains = raw_target.get("contains")
    sha256 = raw_target.get("sha256")
    required_filter = raw_target.get("logging_handlers_require_filter")
    enabled_setting = raw_target.get("manifest_enabled_setting")
    declared_modes = sum(
        mode is not None
        for mode in (contains, sha256, required_filter, enabled_setting)
    )
    if declared_modes != 1:
        raise ManifestError(
            f"'{label}' must declare exactly one of 'contains', 'sha256', "
            "'logging_handlers_require_filter' or 'manifest_enabled_setting'"
        )
    if contains is not None and (not isinstance(contains, str) or not contains):
        raise ManifestError(f"'{label}.contains' must be a non-empty string")
    if sha256 is not None and (
        not isinstance(sha256, str) or not _SHA256_RE.match(sha256)
    ):
        raise ManifestError(f"'{label}.sha256' must be a 64-character hex digest")
    if required_filter is not None and (
        not isinstance(required_filter, str) or not required_filter
    ):
        raise ManifestError(
            f"'{label}.logging_handlers_require_filter' must be a non-empty string"
        )
    if enabled_setting is not None and (
        not isinstance(enabled_setting, str) or not enabled_setting
    ):
        raise ManifestError(
            f"'{label}.manifest_enabled_setting' must be a non-empty string"
        )
    optional = raw_target.get("optional", False)
    if not isinstance(optional, bool):
        raise ManifestError(f"'{label}.optional' must be a boolean")
    return ContentCheckTarget(
        path=path,
        contains=contains,
        sha256=sha256,
        logging_handlers_require_filter=required_filter,
        manifest_enabled_setting=enabled_setting,
        optional=optional,
    )


def _parse_contract_content_check(
    raw_check: Any, label: str
) -> ContractContentCheck | None:
    """Parse a step's optional content/hash check.

    A check declares either one target with ``path`` plus exactly one of
    ``contains``, ``sha256``, ``logging_handlers_require_filter`` and
    ``manifest_enabled_setting`` (the original forms), or a non-empty
    ``targets`` list of such targets
    (SA336c1).  The forms are mutually exclusive, so a check never mixes a
    single path with a target list.  A malformed check fails closed instead
    of being dropped.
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
                    "optional": raw_check.get("optional", False),
                },
                f"{label}.content_check",
            ),
        ),
        requires_modules=tuple(requires_modules),
    )
