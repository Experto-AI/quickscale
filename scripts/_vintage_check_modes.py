"""
Content-check mode validation for the project-contract vintage gate.

This sibling owns why one declared check target is invalid — its mode count
and each mode's value shape — so :mod:`_vintage_classes` stays below the
repository file-size ceiling and names no mode-shape rule of its own.  The
shapes mirror the packaged declaration loader so the gate and the runtime
refuse the same declarations without importing each other.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Mapping

from _vintage_declaration import DECLARATION_PATH
from _vintage_manifest import DeclaredStep, Violation

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")

_SINGLE_MODE_FIELDS = (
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


def _declared_check_modes_problem(raw_target: dict) -> str | None:
    """Return why the target does not declare exactly one check mode."""
    yaml_mode = raw_target.get("yaml_path") is not None or raw_target.get("yaml_equals") is not None
    region_mode = (
        raw_target.get("managed_region") is not None
        or raw_target.get("managed_region_contains") is not None
    )
    declared_modes = (
        sum(raw_target.get(field) is not None for field in _SINGLE_MODE_FIELDS)
        + int(yaml_mode)
        + int(region_mode)
    )
    if declared_modes != 1:
        return (
            "declares a content/hash target with exactly one of "
            "contains/contains_any/sha256/logging_handlers_require_filter/"
            "manifest_enabled_setting/manifest_dependency/python_ast_contains/"
            "toml_dependency/toml_lockstep_dependency/package_call/the "
            "managed_region+managed_region_contains pair/the "
            "yaml_path+yaml_equals pair required"
        )
    return None


def _managed_region_mode_problem(raw_target: dict) -> str | None:
    """Return why the managed-region mode is malformed, or ``None``."""
    title = raw_target.get("managed_region")
    contains = raw_target.get("managed_region_contains")
    if title is None and contains is None:
        return None
    if not isinstance(title, str) or not title or not isinstance(contains, str) or not contains:
        return (
            "declares a content/hash target whose managed_region and "
            "managed_region_contains must be declared together as "
            "non-empty strings"
        )
    if title.strip() != title or "\n" in title or "\r" in title:
        return (
            "declares a content/hash target whose managed_region must be "
            "a single-line region title without surrounding whitespace"
        )
    # Split only on LF after CRLF normalization, matching the runtime
    # predicate: a bare CR must not manufacture a comment line here.
    declared_lines = contains.replace("\r\n", "\n").split("\n")
    if not any(line.strip() for line in declared_lines):
        return (
            "declares a content/hash target whose managed_region_contains "
            "must declare at least one non-blank line"
        )
    if any(line.strip().startswith("#") for line in declared_lines if line.strip()):
        return (
            "declares a content/hash target whose managed_region_contains "
            "must declare live lines only; a comment line can never "
            "satisfy the region"
        )
    return None


_PACKAGE_CALL_MODULES = (
    "quickscale_core.runtime.settings",
    "quickscale_ui.settings",
)
_PACKAGE_CALL_TEMPLATE_LIBRARY = "qs_ui"


def _package_call_shape_problem(value: object) -> str | None:
    """Return why *value* is not a ``package_call`` name, or ``None``."""
    if not isinstance(value, str) or not value:
        return "must be a non-empty string"
    library_prefix = f"{_PACKAGE_CALL_TEMPLATE_LIBRARY}."
    if value.startswith(library_prefix):
        if value.removeprefix(library_prefix).isidentifier():
            return None
    else:
        for module in _PACKAGE_CALL_MODULES:
            prefix = f"{module}."
            if value.startswith(prefix) and value.removeprefix(prefix).isidentifier():
                return None
    return (
        "must name a facade symbol as '<module>.<symbol>' for one of "
        f"{', '.join(_PACKAGE_CALL_MODULES)} or a template tag as "
        f"'{_PACKAGE_CALL_TEMPLATE_LIBRARY}.<tag>'"
    )


def _package_call_mode_problem(raw_target: dict) -> str | None:
    """Return why a ``package_call`` value is malformed, or ``None``."""
    value = raw_target.get("package_call")
    if value is None:
        return None
    problem = _package_call_shape_problem(value)
    if problem is not None:
        return f"declares a content/hash target whose package_call {problem}"
    return None


def _yaml_check_mode_problem(raw_target: dict) -> str | None:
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
        return "declares a content/hash target whose yaml_path/yaml_equals pair is incomplete"
    if any(not segment or segment.strip() != segment for segment in yaml_path.split(".")):
        return "declares a content/hash target with a malformed yaml_path"
    return None


_MODE_EMPTY_MESSAGES = {
    "contains": "declares a content/hash target with an empty contains value",
    "logging_handlers_require_filter": (
        "declares a content/hash target with an empty logging filter name"
    ),
    "manifest_enabled_setting": (
        "declares a content/hash target with an empty manifest enabled setting"
    ),
    "manifest_dependency": ("declares a content/hash target with an empty manifest dependency"),
    "toml_dependency": "declares a content/hash target with an empty TOML dependency",
    "toml_lockstep_dependency": (
        "declares a content/hash target with an empty TOML lockstep dependency"
    ),
    "python_ast_contains": "declares a content/hash target with an empty Python AST check",
}


def _mode_empty_string_problem(raw_target: dict) -> str | None:
    for field, message in _MODE_EMPTY_MESSAGES.items():
        value = raw_target.get(field)
        if value is not None and (not isinstance(value, str) or not value):
            return message
    return None


def _python_ast_mode_problem(raw_target: dict) -> str | None:
    python_check = raw_target.get("python_ast_contains")
    if python_check is None:
        return None
    try:
        ast.parse(python_check)
    except SyntaxError as error:
        return (
            "declares a content/hash target whose python_ast_contains is not "
            f"valid Python: {error.msg}"
        )
    return None


def _contains_any_mode_problem(raw_target: dict) -> str | None:
    """Return why a ``contains_any`` value is malformed, or ``None``."""
    value = raw_target.get("contains_any")
    if value is None:
        return None
    if (
        not isinstance(value, list)
        or not value
        or any(not isinstance(entry, str) or not entry for entry in value)
    ):
        return "declares a content/hash target with an empty contains_any value"
    return None


def _check_mode_value_problem(raw_target: dict) -> str | None:
    """Return why a declared mode's value is malformed, or ``None``."""
    contains_any_problem = _contains_any_mode_problem(raw_target)
    if contains_any_problem is not None:
        return contains_any_problem
    empty_mode_problem = _mode_empty_string_problem(raw_target)
    if empty_mode_problem is not None:
        return empty_mode_problem
    sha256 = raw_target.get("sha256")
    if sha256 is not None and (not isinstance(sha256, str) or not _SHA256_RE.match(sha256)):
        return "declares a content/hash target with an invalid sha256 digest"
    python_problem = _python_ast_mode_problem(raw_target)
    if python_problem is not None:
        return python_problem
    package_call_problem = _package_call_mode_problem(raw_target)
    if package_call_problem is not None:
        return package_call_problem
    region_problem = _managed_region_mode_problem(raw_target)
    if region_problem is not None:
        return region_problem
    return _yaml_check_mode_problem(raw_target)


def _sealed_target_module(raw_target: dict) -> str | None:
    """
    Return the module a modaless sealed-module target names, or ``None``.

    A sealed target declares no mode at all: its path under
    ``modules/<module>/`` plus the check's ``requires_modules`` naming
    exactly that module and no ``optional`` marker are the whole
    declaration, mirroring the runtime reader's sealed dispatch.
    """
    if any(raw_target.get(field) is not None for field in _SINGLE_MODE_FIELDS):
        return None
    if raw_target.get("yaml_path") is not None or raw_target.get("yaml_equals") is not None:
        return None
    if (
        raw_target.get("managed_region") is not None
        or raw_target.get("managed_region_contains") is not None
    ):
        return None
    path = raw_target.get("path")
    if not isinstance(path, str):
        return None
    parts = path.split("/")
    if len(parts) >= 3 and parts[:1] == ["modules"] and parts[1]:
        return parts[1]
    return None


def _sealed_shape_problem(raw_target: dict, requires_modules: object, module: str) -> str | None:
    """Return why a modaless sealed-module target is malformed, or ``None``."""
    optional = raw_target.get("optional", False)
    if not isinstance(optional, bool):
        return "declares a sealed-module target whose optional must be a boolean"
    if optional:
        return "declares a sealed-module target that must not be optional"
    if not isinstance(requires_modules, (list, tuple)) or list(requires_modules) != [module]:
        return f"declares a sealed-module target that must require exactly module {module!r}"
    return None


def _content_check_target_problem(
    raw_target: object, requires_modules: object = None
) -> str | None:
    """
    Return why one declared check target is invalid, or ``None``.

    When *requires_modules* is omitted, a single-target check carries it
    on the check mapping itself; a ``targets`` list caller passes the
    check-level value so a modaless sealed target can be adjudicated.
    A well-formed sealed target counts as the target's one mode; every
    other zero-mode target keeps the exactly-one refusal.
    """
    if not isinstance(raw_target, dict):
        return "declares a malformed content/hash target (must be a mapping)"
    path = raw_target.get("path")
    if not isinstance(path, str) or not path:
        return "declares a content/hash target with no path"
    if any(segment in {"", ".", ".."} for segment in path.split("/")):
        return "declares a content/hash target with a malformed path"
    if requires_modules is None:
        requires_modules = raw_target.get("requires_modules", [])
    mode_problem = _declared_check_modes_problem(raw_target)
    if mode_problem is not None:
        module = _sealed_target_module(raw_target)
        if module is None:
            return mode_problem
        shape_problem = _sealed_shape_problem(raw_target, requires_modules, module)
        if shape_problem is not None:
            return shape_problem
    if not isinstance(raw_target.get("optional", False), bool):
        return "declares a content/hash target whose optional must be a boolean"
    return _check_mode_value_problem(raw_target)


#: Single-target keys a check cannot also declare beside a ``targets`` list.
_SINGLE_TARGET_KEYS = (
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


def _supplied_content_check_problem(raw_check: object) -> str | None:
    """
    Return why a supplied content/hash check is malformed, or ``None``.

    The check-level shape mirrors the step-class rule in
    :mod:`_vintage_classes`: one target or a non-empty ``targets`` list,
    never both, with well-shaped module applicability, and every target
    validated by the mode shapes above.  An absent check never reaches
    this helper's callers: whether a fresh manual step must supply one is
    a class obligation, while a supplied target must be well shaped at
    every compared revision.
    """
    if not isinstance(raw_check, dict):
        return "declares a malformed content/hash check (must be a mapping)"
    requires_modules = raw_check.get("requires_modules", [])
    if not isinstance(requires_modules, list) or any(
        not isinstance(module, str) or not module for module in requires_modules
    ):
        return "declares a content/hash check whose requires_modules is not a list of module names"
    if "targets" not in raw_check:
        return _content_check_target_problem(raw_check, requires_modules)
    if any(key in raw_check for key in _SINGLE_TARGET_KEYS):
        return "declares a content/hash check that mixes one target with a targets list"
    raw_targets = raw_check.get("targets")
    if not isinstance(raw_targets, list) or not raw_targets:
        return "declares a content/hash check whose targets is not a non-empty list"
    for raw_target in raw_targets:
        problem = _content_check_target_problem(raw_target, requires_modules)
        if problem is not None:
            return problem
    return None


def _raw_check_targets(raw_check: object) -> list[dict]:
    """Return the raw target mappings one supplied check declares."""
    if not isinstance(raw_check, dict):
        return []
    if "targets" in raw_check:
        raw_targets = raw_check.get("targets")
        if not isinstance(raw_targets, list):
            return []
        return [target for target in raw_targets if isinstance(target, dict)]
    return [raw_check]


def _declares_any_mode(raw_target: dict) -> bool:
    """Return whether *raw_target* declares any check mode."""
    return (
        any(raw_target.get(field) is not None for field in _SINGLE_MODE_FIELDS)
        or raw_target.get("yaml_path") is not None
        or raw_target.get("yaml_equals") is not None
        or raw_target.get("managed_region") is not None
        or raw_target.get("managed_region_contains") is not None
    )


def _marked_embedded_evidence_problems(step: DeclaredStep) -> list[str]:
    """
    Return fresh-only refusals for one marked step's embedded targets.

    A step declared under the structured-evidence contract proves an
    embedded ``modules/<module>/`` target with sealed-module proof,
    never with declared text evidence over the embedded source.  The
    modaless sealed shape declares no mode and stays admissible;
    unmarked steps keep their historical readings however they read the
    embedded tree.
    """
    # Only manual steps take adoption evidence from a content check, so
    # the fresh-only embedded-evidence rule scopes to them exactly as
    # the runtime reader scopes its evaluation; a marked non-manual
    # step's supplied check is shape-checked above and otherwise
    # carries no adoption verdict on either side.
    if step.structured_evidence is not True or step.step_class != "manual":
        return []
    problems: list[str] = []
    for raw_target in _raw_check_targets(step.content_check):
        path = raw_target.get("path")
        if not isinstance(path, str):
            continue
        parts = path.split("/")
        if (
            len(parts) >= 3
            and parts[:1] == ["modules"]
            and parts[1]
            and _declares_any_mode(raw_target)
        ):
            problems.append(
                f"step {step.id} is marked 'structured_evidence' but declares "
                f"text evidence on an embedded module target {path!r}; marked "
                "steps prove embedded targets with sealed-module proof"
            )
    return problems


def _step_check_shape_violations(
    *,
    commit: str,
    subject: str,
    steps: Mapping[str, DeclaredStep],
) -> list[Violation]:
    """
    Return shape violations for every supplied check among ``steps``.

    The one-mode and value-shape rule covers every compared step,
    independent of new-id eligibility and marker eligibility, so an
    existing id carrying a zero- or multiple-mode target refuses exactly
    as a newly declared one does.  A step supplying no check declares no
    target and stays with the fresh-step class rules.  The marked-step
    embedded-evidence refusal rides the same universal pass, so a marked
    legacy form refuses in range and staged modes alike, inherited
    declarations included.
    """
    violations: list[Violation] = []
    for step_id in sorted(steps):
        step = steps[step_id]
        raw_check = step.content_check
        if raw_check is not None:
            problem = _supplied_content_check_problem(raw_check)
            if problem is not None:
                violations.append(
                    Violation(
                        commit,
                        subject,
                        (DECLARATION_PATH,),
                        reason=f"step {step_id} {problem}",
                    )
                )
        for reason in _marked_embedded_evidence_problems(step):
            violations.append(Violation(commit, subject, (DECLARATION_PATH,), reason=reason))
    return violations
