"""
Content/hash check parsing for the packaged project-contract declaration.

Split from :mod:`quickscale_core.manifest.loader_sections` so that file
stays below the repository's file-size ceiling; the loader imports these
helpers from this defining module, and nothing here imports the loader.
"""

from __future__ import annotations

import ast
import re
from typing import Any

from quickscale_core.manifest.loader_errors import ManifestError
from quickscale_core.manifest.schema import ContentCheckTarget, ContractContentCheck

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")

#: Keys one content-check target may declare (`requires_modules` is read at
#: check level; a per-target spelling is tolerated and ignored, as before).
_TARGET_KEYS = frozenset(
    {
        "contains",
        "contains_any",
        "logging_handlers_require_filter",
        "manifest_dependency",
        "manifest_enabled_setting",
        "optional",
        "path",
        "python_ast_contains",
        "requires_modules",
        "sha256",
        "toml_dependency",
        "toml_lockstep_dependency",
        "yaml_equals",
        "yaml_path",
    }
)
#: Keys one whole content check may declare.
_CHECK_KEYS = _TARGET_KEYS | {"targets"}


def _refuse_unknown_keys(
    raw: dict[str, Any], allowed: frozenset[str], label: str
) -> None:
    """Refuse keys outside the check vocabulary instead of dropping them."""
    unknown = sorted(str(key) for key in raw if key not in allowed)
    if unknown:
        raise ManifestError(f"'{label}' declares unknown keys: {', '.join(unknown)}")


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
            "contains_any",
            "sha256",
            "logging_handlers_require_filter",
            "manifest_enabled_setting",
            "manifest_dependency",
            "python_ast_contains",
            "toml_dependency",
            "toml_lockstep_dependency",
        )
    ) + int(yaml_mode)
    if declared_modes != 1:
        return (
            f"'{label}' must declare exactly one of 'contains', 'contains_any', "
            "'sha256', 'logging_handlers_require_filter', "
            "'manifest_enabled_setting', "
            "'manifest_dependency', 'python_ast_contains', 'toml_dependency', "
            "'toml_lockstep_dependency', or the 'yaml_path'/'yaml_equals' pair"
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


_NON_EMPTY_STRING_MODES = (
    "contains",
    "logging_handlers_require_filter",
    "manifest_enabled_setting",
    "manifest_dependency",
    "toml_dependency",
    "toml_lockstep_dependency",
)


def _non_empty_mode_string_problem(
    raw_target: dict[str, Any], field: str, label: str
) -> str | None:
    value = raw_target.get(field)
    if value is not None and (not isinstance(value, str) or not value):
        return f"'{label}.{field}' must be a non-empty string"
    return None


def _python_mode_problem(raw_target: dict[str, Any], label: str) -> str | None:
    python_check = raw_target.get("python_ast_contains")
    if python_check is None:
        return None
    if not isinstance(python_check, str) or not python_check:
        return f"'{label}.python_ast_contains' must be a non-empty string"
    try:
        ast.parse(python_check)
    except SyntaxError as error:
        return f"'{label}.python_ast_contains' must be valid Python source: {error.msg}"
    return None


def _contains_any_problem(raw_target: dict[str, Any], label: str) -> str | None:
    """Return why a ``contains_any`` value is malformed, or ``None``."""
    value = raw_target.get("contains_any")
    if value is None:
        return None
    if (
        not isinstance(value, list)
        or not value
        or any(not isinstance(entry, str) or not entry for entry in value)
    ):
        return f"'{label}.contains_any' must be a non-empty list of non-empty strings"
    return None


def _mode_value_problem(raw_target: dict[str, Any], label: str) -> str | None:
    """Return why a declared mode's value is malformed, or ``None``."""
    contains_any_problem = _contains_any_problem(raw_target, label)
    if contains_any_problem is not None:
        return contains_any_problem
    for field in _NON_EMPTY_STRING_MODES:
        problem = _non_empty_mode_string_problem(raw_target, field, label)
        if problem is not None:
            return problem
    sha256 = raw_target.get("sha256")
    if sha256 is not None and (
        not isinstance(sha256, str) or not _SHA256_RE.match(sha256)
    ):
        return f"'{label}.sha256' must be a 64-character hex digest"
    python_problem = _python_mode_problem(raw_target, label)
    if python_problem is not None:
        return python_problem
    return _yaml_mode_problem(raw_target, label)


def _parse_contract_content_target(raw_target: Any, label: str) -> ContentCheckTarget:
    """Parse one content/hash check target, refusing an ambiguous shape."""
    if not isinstance(raw_target, dict):
        raise ManifestError(f"'{label}' must be a mapping")
    _refuse_unknown_keys(raw_target, _TARGET_KEYS, label)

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
    contains_any = raw_target.get("contains_any")
    return ContentCheckTarget(
        path=path,
        contains=raw_target.get("contains"),
        contains_any=tuple(contains_any) if contains_any is not None else None,
        sha256=raw_target.get("sha256"),
        logging_handlers_require_filter=raw_target.get(
            "logging_handlers_require_filter"
        ),
        manifest_enabled_setting=raw_target.get("manifest_enabled_setting"),
        manifest_dependency=raw_target.get("manifest_dependency"),
        python_ast_contains=raw_target.get("python_ast_contains"),
        toml_dependency=raw_target.get("toml_dependency"),
        toml_lockstep_dependency=raw_target.get("toml_lockstep_dependency"),
        yaml_path=raw_target.get("yaml_path"),
        yaml_equals=raw_target.get("yaml_equals"),
        optional=optional,
    )


def _parse_contract_content_check(
    raw_check: Any, label: str
) -> ContractContentCheck | None:
    """Parse a step's optional content/hash check.

    A check declares either one target with ``path`` plus exactly one of
    ``contains``, ``contains_any``, ``sha256``,
    ``logging_handlers_require_filter``, ``manifest_enabled_setting``,
    ``manifest_dependency``, ``python_ast_contains``, ``toml_dependency``,
    ``toml_lockstep_dependency`` and the ``yaml_path``/``yaml_equals`` pair,
    or a non-empty ``targets`` list of
    such targets.  The forms are mutually exclusive, so a check never mixes a
    single path with a target list.  A malformed check fails closed instead of
    being dropped.  ``requires_modules`` optionally limits the whole check to
    projects that install every named module.
    """
    if raw_check is None:
        return None
    if not isinstance(raw_check, dict):
        raise ManifestError(f"'{label}.content_check' must be a mapping")
    _refuse_unknown_keys(raw_check, _CHECK_KEYS, f"{label}.content_check")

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
                "contains_any",
                "sha256",
                "logging_handlers_require_filter",
                "manifest_enabled_setting",
                "manifest_dependency",
                "python_ast_contains",
                "toml_dependency",
                "toml_lockstep_dependency",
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
                    "contains_any": raw_check.get("contains_any"),
                    "sha256": raw_check.get("sha256"),
                    "logging_handlers_require_filter": raw_check.get(
                        "logging_handlers_require_filter"
                    ),
                    "manifest_enabled_setting": raw_check.get(
                        "manifest_enabled_setting"
                    ),
                    "manifest_dependency": raw_check.get("manifest_dependency"),
                    "python_ast_contains": raw_check.get("python_ast_contains"),
                    "toml_dependency": raw_check.get("toml_dependency"),
                    "toml_lockstep_dependency": raw_check.get(
                        "toml_lockstep_dependency"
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
