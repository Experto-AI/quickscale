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

from quickscale_core.manifest._package_call import package_call_shape_problem
from quickscale_core.manifest.loader_errors import ManifestError
from quickscale_core.manifest.schema import ContentCheckTarget, ContractContentCheck

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _sealed_module_path(path: object) -> bool:
    """Return whether *path* names a file under ``modules/<module>/``."""
    parts = path.split("/") if isinstance(path, str) else []
    return len(parts) >= 3 and parts[:1] == ["modules"] and bool(parts[1])


def _declared_mode_count(raw_target: dict[str, Any]) -> int:
    """Return how many check modes *raw_target* declares (pairs count once)."""
    yaml_mode = (
        raw_target.get("yaml_path") is not None
        or raw_target.get("yaml_equals") is not None
    )
    region_mode = (
        raw_target.get("managed_region") is not None
        or raw_target.get("managed_region_contains") is not None
    )
    return (
        sum(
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
                "package_call",
            )
        )
        + int(yaml_mode)
        + int(region_mode)
    )


def _declared_mode_problem(raw_target: dict[str, Any], label: str) -> str | None:
    """Return why the target does not declare exactly one check mode."""
    declared_modes = _declared_mode_count(raw_target)
    if declared_modes == 1:
        return None
    if declared_modes == 0 and _sealed_module_path(raw_target.get("path")):
        # A modaless target under modules/<module>/ is the sealed-module
        # declaration; its complete shape (exactly its module required,
        # never optional) is validated in _parse_contract_content_target.
        # Every other zero-mode target stays malformed.
        return None
    return (
        f"'{label}' must declare exactly one of 'contains', 'contains_any', "
        "'sha256', 'logging_handlers_require_filter', "
        "'manifest_enabled_setting', "
        "'manifest_dependency', 'python_ast_contains', 'toml_dependency', "
        "'toml_lockstep_dependency', 'package_call', the "
        "'managed_region'/'managed_region_contains' pair, the "
        "'yaml_path'/'yaml_equals' pair, or a modaless sealed-module "
        "target under 'modules/<module>/'"
    )


def _managed_region_mode_problem(raw_target: dict[str, Any], label: str) -> str | None:
    """Return why the managed-region mode is malformed, or ``None``."""
    title = raw_target.get("managed_region")
    contains = raw_target.get("managed_region_contains")
    if title is None and contains is None:
        return None
    if (
        not isinstance(title, str)
        or not title
        or not isinstance(contains, str)
        or not contains
    ):
        return (
            f"'{label}' must declare 'managed_region' and "
            "'managed_region_contains' together as non-empty strings"
        )
    if title.strip() != title or "\n" in title or "\r" in title:
        return (
            f"'{label}.managed_region' must be a single-line region title "
            "without surrounding whitespace"
        )
    # Split only on LF after CRLF normalization, matching the runtime
    # predicate: a bare CR must not manufacture a comment line here.
    declared_lines = contains.replace("\r\n", "\n").split("\n")
    if not any(line.strip() for line in declared_lines):
        return (
            f"'{label}.managed_region_contains' must declare at least one "
            "non-blank line"
        )
    if any(line.strip().startswith("#") for line in declared_lines if line.strip()):
        return (
            f"'{label}.managed_region_contains' must declare live lines "
            "only; a comment line can never satisfy the region"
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


def _package_call_problem(raw_target: dict[str, Any], label: str) -> str | None:
    """Return why a ``package_call`` value is malformed, or ``None``."""
    value = raw_target.get("package_call")
    if value is None:
        return None
    problem = package_call_shape_problem(value)
    if problem is not None:
        return f"'{label}.package_call' {problem}"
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
    package_call_problem = _package_call_problem(raw_target, label)
    if package_call_problem is not None:
        return package_call_problem
    region_problem = _managed_region_mode_problem(raw_target, label)
    if region_problem is not None:
        return region_problem
    return _yaml_mode_problem(raw_target, label)


def _parse_contract_content_target(
    raw_target: Any,
    label: str,
    requires_modules: tuple[str, ...] = (),
) -> ContentCheckTarget:
    """Parse one content/hash check target, refusing an ambiguous shape."""
    if not isinstance(raw_target, dict):
        raise ManifestError(f"'{label}' must be a mapping")

    path = raw_target.get("path")
    if not isinstance(path, str) or not path:
        raise ManifestError(f"'{label}.path' must be a non-empty string")
    if any(segment in {"", ".", ".."} for segment in path.split("/")):
        raise ManifestError(
            f"'{label}.path' must not contain empty, '.' or '..' segments"
        )

    mode_problem = _declared_mode_problem(raw_target, label)
    if mode_problem is not None:
        raise ManifestError(mode_problem)
    value_problem = _mode_value_problem(raw_target, label)
    if value_problem is not None:
        raise ManifestError(value_problem)

    optional = raw_target.get("optional", False)
    if not isinstance(optional, bool):
        raise ManifestError(f"'{label}.optional' must be a boolean")
    if _declared_mode_count(raw_target) == 0:
        # The modaless sealed-module shape: exactly its path module
        # required, never optional, mirroring the gate and the reader.
        module = path.split("/")[1]
        if optional:
            raise ManifestError(
                f"'{label}' is a sealed-module target and must not be optional"
            )
        if requires_modules != (module,):
            raise ManifestError(
                f"'{label}' is a sealed-module target and must require "
                f"exactly module {module!r}"
            )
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
        package_call=raw_target.get("package_call"),
        managed_region=raw_target.get("managed_region"),
        managed_region_contains=raw_target.get("managed_region_contains"),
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
    ``toml_lockstep_dependency``, ``package_call``, the
    ``managed_region``/``managed_region_contains`` pair and the
    ``yaml_path``/``yaml_equals`` pair, or a modaless sealed-module target
    under ``modules/<module>/`` (its path plus the check's
    ``requires_modules`` naming exactly that module are the whole advised
    shape; the loader refuses a malformed sealed shape here, as the gate and reader do),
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
                "package_call",
                "managed_region",
                "managed_region_contains",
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
                    raw_target,
                    f"{label}.content_check.targets[{index}]",
                    tuple(requires_modules),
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
                    "package_call": raw_check.get("package_call"),
                    "managed_region": raw_check.get("managed_region"),
                    "managed_region_contains": raw_check.get("managed_region_contains"),
                    "yaml_path": raw_check.get("yaml_path"),
                    "yaml_equals": raw_check.get("yaml_equals"),
                    "optional": raw_check.get("optional", False),
                },
                f"{label}.content_check",
                tuple(requires_modules),
            ),
        ),
        requires_modules=tuple(requires_modules),
    )
