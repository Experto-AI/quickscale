"""Structured behavior checks for generated-project contract steps.

These modes read the target's executable structure instead of a raw substring:
``python_ast_contains`` parses Python statements with :mod:`ast` (comments and
formatting never satisfy it; it proves source structure, not whether the
matching statements execute or supply the effective runtime setting),
``toml_dependency`` reads the project's declared Poetry dependency table with
:mod:`tomllib`, and ``toml_lockstep_dependency`` additionally requires that
dependency's declared version range to overlap the declared ``quickscale-core``
pin and admit the step's minimum release.  A ``package_call`` target is
proved by the sibling :mod:`_adoption_package_call`.  A ``managed_region``
target is proved by the marker-paired region body named by its title carrying
the declared text as live (non-comment) lines.  A
``sealed_module`` target (a
non-optional ``modules/<module>/`` target requiring exactly that module and
declaring no other mode) is proved instead by a caller-supplied sealed-tree
proof whose seal version is at or above the step's minimum.  Malformed input
fails closed.
"""

from __future__ import annotations

import ast
import re
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol


_VERSION_NUMBER_RE = re.compile(r"\d+(?:\.\d+)*")
_COMPARATOR_PATTERN = re.compile(r"^(>=|<=|==|!=|>|<|=)?\s*(\d+(?:\.\d+)*)$")


@dataclass(frozen=True)
class _VersionRange:
    """A declared Poetry version range reduced to its bounds."""

    floor: tuple[int, ...] | None = None
    ceiling: tuple[int, ...] | None = None
    floor_inclusive: bool = True
    ceiling_inclusive: bool = True
    exclusions: frozenset[tuple[int, ...]] = frozenset()


# Public seam for sibling contract modules adjudicating effective
# versions against the declared ranges this module parses.
VersionRange = _VersionRange


def _import_aliases_match(
    target_aliases: list[ast.alias], declared_aliases: list[ast.alias]
) -> bool:
    pairs = [(alias.name, alias.asname) for alias in target_aliases]
    return all((alias.name, alias.asname) in pairs for alias in declared_aliases)


def _import_from_matches(target: ast.ImportFrom, declared: ast.ImportFrom) -> bool:
    if (target.module, target.level) != (declared.module, declared.level):
        return False
    return _import_aliases_match(target.names, declared.names)


def _field_matches(target_value: object, declared_value: object) -> bool:
    if isinstance(declared_value, list):
        if not isinstance(target_value, list):
            return False
        if all(isinstance(item, ast.AST) for item in declared_value):
            if not all(isinstance(item, ast.AST) for item in target_value):
                return False
            if all(isinstance(item, ast.stmt) for item in declared_value):
                return _statements_contiguous(target_value, declared_value)
            return _nodes_subsequence(target_value, declared_value)
        return target_value == declared_value
    if isinstance(declared_value, ast.AST):
        return isinstance(target_value, ast.AST) and _node_matches(
            target_value, declared_value
        )
    return target_value == declared_value


def _node_matches(target: ast.AST, declared: ast.AST) -> bool:
    """Return whether *target* satisfies the structurally declared node."""
    if type(target) is not type(declared):
        return False
    if isinstance(declared, ast.ImportFrom):
        return isinstance(target, ast.ImportFrom) and _import_from_matches(
            target, declared
        )
    if isinstance(declared, ast.Import):
        return isinstance(target, ast.Import) and _import_aliases_match(
            target.names, declared.names
        )
    if isinstance(declared, ast.alias):
        return (
            isinstance(target, ast.alias)
            and target.name == declared.name
            and target.asname == declared.asname
        )
    return all(
        _field_matches(getattr(target, field_name, None), declared_value)
        for field_name, declared_value in ast.iter_fields(declared)
    )


def _nodes_subsequence(
    target_nodes: Sequence[ast.AST], declared_nodes: Sequence[ast.AST]
) -> bool:
    """Return whether every declared node matches in order in *target_nodes*."""
    position = 0
    for declared in declared_nodes:
        while position < len(target_nodes) and not _node_matches(
            target_nodes[position], declared
        ):
            position += 1
        if position == len(target_nodes):
            return False
        position += 1
    return True


def _statements_contiguous(
    target_nodes: Sequence[ast.AST], declared_nodes: Sequence[ast.AST]
) -> bool:
    """Return whether the declared statements match one contiguous target slice."""
    if not declared_nodes:
        return True
    width = len(declared_nodes)
    for start in range(len(target_nodes) - width + 1):
        if all(
            _node_matches(target_nodes[start + offset], declared_nodes[offset])
            for offset in range(width)
        ):
            return True
    return False


def _statement_lists(tree: ast.Module) -> list[list[ast.stmt]]:
    """Return every statement-list body in *tree*."""
    lists: list[list[ast.stmt]] = []
    for node in ast.walk(tree):
        for _, value in ast.iter_fields(node):
            if (
                isinstance(value, list)
                and value
                and all(isinstance(item, ast.stmt) for item in value)
            ):
                lists.append(value)
    return lists


def python_ast_contains_problem(source: str, snippet: str) -> str | None:
    """Return why *source* lacks the declared Python statements, or ``None``.

    Both sides are parsed with :mod:`ast`.  Comments, whitespace and line
    endings never affect the result; the declared top-level statements must
    match an ordered subset of one statement list in the target (an import
    matches when its declared bindings are among the target's imports from the
    same module, and a list literal matches when its declared elements appear
    in order among the target's elements).  The witness proves source
    structure only; it does not evaluate whether matching statements run or
    supply the effective runtime setting.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return f"target is not valid Python: {error.msg}"
    try:
        declared_module = ast.parse(snippet)
    except SyntaxError as error:
        return f"declared Python check is invalid: {error.msg}"
    declared = declared_module.body
    if not declared:
        return "declared Python check is empty"
    for statements in _statement_lists(tree):
        if _nodes_subsequence(statements, declared):
            return None
    return "target does not contain the declared Python statements"


def _dependency_value_is_declared(value: object) -> bool:
    """Return whether a Poetry dependency entry carries a non-empty spec."""
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return any(
            isinstance(item, str) and bool(item.strip()) for item in value.values()
        )
    return False


def _poetry_dependencies_problem(
    source: str,
) -> tuple[dict[str, object] | None, str | None]:
    """Return the declared Poetry dependency table, or why it is unusable."""
    try:
        data = tomllib.loads(source)
    except tomllib.TOMLDecodeError as error:
        return None, f"target is not valid TOML: {error}"
    tool = data.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
    if not isinstance(dependencies, dict):
        return None, "target declares no [tool.poetry.dependencies] table"
    return dependencies, None


def _version_tuple(value: str) -> tuple[int, ...] | None:
    """Return the padded numeric version tuple, or ``None``."""
    text = value.strip()
    if _VERSION_NUMBER_RE.fullmatch(text) is None:
        return None
    parts = [int(part) for part in text.split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def _caret_ceiling(raw: str) -> tuple[int, ...] | None:
    version = _version_tuple(raw)
    if version is None:
        return None
    parts = [int(part) for part in raw.split(".")]
    while len(parts) < 3:
        parts.append(0)
    major, minor, patch = parts[0], parts[1], parts[2]
    if major > 0:
        return (major + 1, 0, 0)
    if minor > 0:
        return (0, minor + 1, 0)
    return (0, 0, patch + 1)


def _tilde_ceiling(raw: str) -> tuple[int, ...] | None:
    version = _version_tuple(raw)
    if version is None:
        return None
    parts = [int(part) for part in raw.split(".")]
    if len(parts) == 1:
        return (parts[0] + 1, 0, 0)
    while len(parts) < 3:
        parts.append(0)
    return (parts[0], parts[1] + 1, 0)


class _VersionBounds:
    """Bound accumulator for one declared version specification."""

    def __init__(self) -> None:
        self.floor: tuple[int, ...] | None = None
        self.ceiling: tuple[int, ...] | None = None
        self.floor_inclusive = True
        self.ceiling_inclusive = True

    def add_floor(self, version: tuple[int, ...], inclusive: bool) -> None:
        if self.floor is None or version > self.floor:
            self.floor, self.floor_inclusive = version, inclusive
        elif version == self.floor:
            self.floor_inclusive = self.floor_inclusive and inclusive

    def add_ceiling(self, version: tuple[int, ...], inclusive: bool) -> None:
        if self.ceiling is None or version < self.ceiling:
            self.ceiling, self.ceiling_inclusive = version, inclusive
        elif version == self.ceiling:
            self.ceiling_inclusive = self.ceiling_inclusive and inclusive


def _clause_bounds(
    clause: str, spec: str
) -> tuple[
    tuple[tuple[int, ...], bool] | None,
    tuple[tuple[int, ...], bool] | None,
    str | None,
]:
    """Return one clause's lower/upper bounds, or why it is unusable."""
    if clause.startswith(("^", "~")):
        raw_version = clause[1:]
        version = _version_tuple(raw_version)
        if version is None:
            return None, None, f"declares an invalid version in {spec!r}"
        bound = (
            _caret_ceiling(raw_version)
            if clause.startswith("^")
            else _tilde_ceiling(raw_version)
        )
        if bound is None:
            return None, None, f"declares an invalid version in {spec!r}"
        return (version, True), (bound, False), None
    if clause == "*":
        return None, None, f"declares an unbounded version specification {spec!r}"
    match = _COMPARATOR_PATTERN.match(clause)
    if match is None:
        return None, None, f"declares an unsupported version clause {clause!r}"
    operator, raw_version = match.groups()
    version = _version_tuple(raw_version)
    if version is None:
        return None, None, f"declares an invalid version clause {clause!r}"
    if operator in (None, "==", "="):
        return (version, True), (version, True), None
    if operator == ">=":
        return (version, True), None, None
    if operator == ">":
        return (version, False), None, None
    if operator == "<=":
        return None, (version, True), None
    if operator == "<":
        return None, (version, False), None
    return None, None, f"declares an unsupported exclusion clause {clause!r}"


def _parse_version_spec(spec: str) -> tuple[_VersionRange | None, str | None]:
    """Return the declared version range, or why the specification is unusable."""
    if not spec.strip():
        return None, "declares an empty version specification"
    bounds = _VersionBounds()
    exclusions: set[tuple[int, ...]] = set()
    for raw_clause in spec.split(","):
        clause = raw_clause.strip()
        if not clause:
            return None, f"declares a malformed version specification {spec!r}"
        if clause.startswith("!="):
            excluded = _version_tuple(clause[2:].strip())
            if excluded is None:
                return None, f"declares an invalid version in {spec!r}"
            exclusions.add(excluded)
            continue
        floor, ceiling, problem = _clause_bounds(clause, spec)
        if problem is not None:
            return None, problem
        if floor is not None:
            bounds.add_floor(*floor)
        if ceiling is not None:
            bounds.add_ceiling(*ceiling)
    if (
        bounds.floor is not None
        and bounds.ceiling is not None
        and (
            bounds.floor > bounds.ceiling
            or (
                bounds.floor == bounds.ceiling
                and not (bounds.floor_inclusive and bounds.ceiling_inclusive)
            )
        )
    ):
        return None, f"declares an empty version range {spec!r}"
    return _VersionRange(
        bounds.floor,
        bounds.ceiling,
        bounds.floor_inclusive,
        bounds.ceiling_inclusive,
        frozenset(exclusions),
    ), None


def _dependency_range(
    value: object,
) -> tuple[_VersionRange | None, str | None]:
    """Return the dependency entry's declared version range, or why it has none."""
    if isinstance(value, str):
        return _parse_version_spec(value)
    if isinstance(value, dict):
        version = value.get("version")
        if isinstance(version, str) and version.strip():
            return _parse_version_spec(version)
        path_value = value.get("path")
        if isinstance(path_value, str) and path_value.strip():
            path = Path(path_value)
            filename_parts = path.name.split("-")
            if path.suffix.lower() == ".whl" and len(filename_parts) >= 2:
                wheel_version = _version_tuple(filename_parts[1])
                if wheel_version is not None:
                    return (
                        _VersionRange(wheel_version, wheel_version, True, True),
                        None,
                    )
            return None, "declares a path dependency with no declared release version"
        return None, "declares a dependency without a usable version specification"
    return None, "declares a dependency without a usable version specification"


def _shared_candidate(
    first: _VersionRange,
    second: _VersionRange,
    minimum: tuple[int, ...] | None,
) -> tuple[tuple[int, ...], int]:
    """Return the lowest padded candidate version in both ranges' floors."""
    width = max(
        len(first.floor or ()),
        len(second.floor or ()),
        len(first.ceiling or ()),
        len(second.ceiling or ()),
        len(minimum or ()),
        3,
    )

    def _pad(value: tuple[int, ...]) -> tuple[int, ...]:
        return value + (0,) * (width - len(value))

    candidate = _pad(minimum) if minimum is not None else (0,) * width
    exclusive_floor = False
    for item in (first, second):
        if item.floor is None:
            continue
        floor = _pad(item.floor)
        if candidate < floor:
            candidate = floor
            exclusive_floor = not item.floor_inclusive
        elif candidate == floor and not item.floor_inclusive:
            exclusive_floor = True
    if exclusive_floor:
        candidate = candidate[:-1] + (candidate[-1] + 1,)
    excluded = {_pad(value) for value in first.exclusions} | {
        _pad(value) for value in second.exclusions
    }
    while candidate in excluded:
        candidate = candidate[:-1] + (candidate[-1] + 1,)
    return candidate, width


def _shared_range_has_version(
    first: _VersionRange,
    second: _VersionRange,
    minimum: tuple[int, ...] | None = None,
) -> bool:
    """Return whether a version in both ranges (honoring exclusions) qualifies.

    With *minimum*, the version must also be at or after it.  Excluded
    versions are skipped by bumping the candidate patch component, so a
    shared range whose only candidate versions are excluded does not
    count as overlapping or admitting.
    """
    candidate, width = _shared_candidate(first, second, minimum)

    def _pad(value: tuple[int, ...]) -> tuple[int, ...]:
        return value + (0,) * (width - len(value))

    for item in (first, second):
        if item.ceiling is None:
            continue
        ceiling = _pad(item.ceiling)
        if candidate > ceiling or (candidate == ceiling and not item.ceiling_inclusive):
            return False
    return True


def dependency_range(
    value: object,
) -> tuple[_VersionRange | None, str | None]:
    """Return the declared version range for one dependency entry.

    This is the public seam over :func:`_dependency_range` for sibling
    contract modules that adjudicate effective versions against the same
    declared bounds instead of re-parsing version specifications.
    """
    return _dependency_range(value)


def exact_version_range(version: str) -> _VersionRange | None:
    """Return the single-version range for *version*, or ``None``."""
    parsed = _version_tuple(version)
    if parsed is None:
        return None
    return _VersionRange(parsed, parsed, True, True)


def parsed_version_tuple(version: str) -> tuple[int, ...] | None:
    """Return *version* as a padded numeric tuple, or ``None``."""
    return _version_tuple(version)


def _padded_pair(
    first: tuple[int, ...], second: tuple[int, ...]
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    width = max(len(first), len(second), 3)
    return (
        first + (0,) * (width - len(first)),
        second + (0,) * (width - len(second)),
    )


def range_contains(version_range: _VersionRange, version: tuple[int, ...]) -> bool:
    """Return whether *version* lies inside *version_range*, bounds included."""
    for excluded in version_range.exclusions:
        expected, candidate = _padded_pair(excluded, version)
        if candidate == expected:
            return False
    if version_range.floor is not None:
        floor, candidate = _padded_pair(version_range.floor, version)
        if candidate < floor or (
            candidate == floor and not version_range.floor_inclusive
        ):
            return False
    if version_range.ceiling is not None:
        ceiling, candidate = _padded_pair(version_range.ceiling, version)
        if candidate > ceiling or (
            candidate == ceiling and not version_range.ceiling_inclusive
        ):
            return False
    return True


def range_admits_at_least(
    version_range: _VersionRange, minimum: tuple[int, ...]
) -> bool:
    """Return whether *version_range* contains a version at or after *minimum*."""
    width = max(len(version_range.floor or ()), len(minimum), 3)

    def _pad(value: tuple[int, ...]) -> tuple[int, ...]:
        return value + (0,) * (width - len(value))

    candidate = _pad(minimum)
    if version_range.floor is not None:
        floor = _pad(version_range.floor)
        if candidate < floor:
            candidate = floor
            if not version_range.floor_inclusive:
                candidate = candidate[:-1] + (candidate[-1] + 1,)
    excluded = {_pad(value) for value in version_range.exclusions}
    while candidate in excluded:
        candidate = candidate[:-1] + (candidate[-1] + 1,)
    if version_range.ceiling is None:
        return True
    ceiling = _pad(version_range.ceiling)
    if candidate < ceiling:
        return True
    if candidate > ceiling:
        return False
    return version_range.ceiling_inclusive


def toml_dependency_problem(source: str, dependency: str) -> str | None:
    """Return why *source* lacks *dependency* in Poetry dependencies, or ``None``.

    The target is parsed as TOML; the ``[tool.poetry.dependencies]`` table must
    declare *dependency* with a non-empty string or path/table specification.
    Comments and an empty or malformed table fail closed.
    """
    dependencies, problem = _poetry_dependencies_problem(source)
    if problem is not None or dependencies is None:
        return problem
    if dependency not in dependencies:
        return f"target does not declare the {dependency!r} dependency"
    if not _dependency_value_is_declared(dependencies[dependency]):
        return f"dependency {dependency!r} declares no usable specification"
    return None


def toml_lockstep_dependency_problem(
    source: str,
    dependency: str,
    *,
    required_release: str | None = None,
) -> str | None:
    """Return why *dependency* does not declare a lockstep pin with core.

    Both *dependency* and ``quickscale-core`` must be declared in the target's
    ``[tool.poetry.dependencies]`` table with usable declared version ranges
    (or a local wheel path whose filename carries the version).  Their
    declared ranges must overlap and, when *required_release* is given, admit
    a version at or after that release so a stale pin cannot pass as a
    lockstep adoption.  Malformed or versionless declarations fail closed.
    """
    dependencies, problem = _poetry_dependencies_problem(source)
    if problem is not None or dependencies is None:
        return problem
    if dependency not in dependencies:
        return f"target does not declare the {dependency!r} dependency"
    core_value = dependencies.get("quickscale-core")
    if core_value is None:
        return "target declares no 'quickscale-core' lockstep dependency"
    core_range, core_problem = _dependency_range(core_value)
    if core_problem is not None:
        return f"'quickscale-core' {core_problem}"
    if core_range is None:
        return "'quickscale-core' declares no usable version specification"
    dependency_range, dependency_problem = _dependency_range(dependencies[dependency])
    if dependency_problem is not None:
        return f"{dependency!r} {dependency_problem}"
    if dependency_range is None:
        return f"{dependency!r} declares no usable version specification"
    if not _shared_range_has_version(core_range, dependency_range):
        return (
            f"{dependency!r} declared pin does not overlap the project's "
            "'quickscale-core' pin"
        )
    if required_release is not None:
        release = _version_tuple(required_release)
        if release is None:
            return f"required release {required_release!r} is not a version"
        if not _shared_range_has_version(core_range, dependency_range, release):
            return (
                f"declared {dependency!r} and 'quickscale-core' pins do not "
                f"admit the required release {required_release!r}"
            )
    return None


class SealedModuleProofLike(Protocol):
    """The verdict shape a sealed-module proof provider returns.

    Both the core receipt-to-verdict proof and the CLI evidence adapter
    satisfy this shape; the reader adjudicates only these fields and
    never constructs seal evidence itself.
    """

    module: str
    proven: bool
    reason: str
    divergent_paths: tuple[str, ...]


#: A provider proving one module's installed tree against its seal at or
#: above an obligation minimum: ``(module, minimum_version) -> proof``.
SealedModuleProofProvider = Callable[[str, str], SealedModuleProofLike]
SealReadFailure = Literal["seal", "local"]


def _sealed_target_module(path: str) -> str | None:
    """Return the module a ``modules/<module>/...`` path names, or ``None``."""
    parts = path.split("/")
    if len(parts) >= 3 and parts[:1] == ["modules"] and parts[1]:
        return parts[1]
    return None


def sealed_module_shape_problem(
    *,
    path: str,
    required_modules: Sequence[str],
    optional: bool,
) -> str | None:
    """Return why a sealed-module target's shape is malformed, or ``None``.

    The target must name a path under ``modules/<module>/``, declare no
    ``optional`` marker, and be required by exactly that module.  Shape
    is independent of applicability and of any proof: a malformed shape
    fails even when the declared modules are absent from the project.
    """
    if optional:
        return "sealed_module target must not be optional"
    module = _sealed_target_module(path)
    if module is None:
        return "sealed_module target must name a path under modules/<module>/"
    if tuple(required_modules) != (module,):
        return f"sealed_module target requires exactly module {module!r}"
    return None


def sealed_module_problem(
    *,
    path: str,
    required_modules: Sequence[str],
    optional: bool,
    minimum_version: str,
    prove: SealedModuleProofProvider | None,
) -> tuple[str | None, SealReadFailure | None]:
    """Return the seal refusal and its read-failure class, if any.

    A malformed shape fails without consulting the proof.  A missing
    provider fails closed rather than passing on target text.  The
    provider proves the installed tree equals the seal tree apart from
    the closed managed exceptions at a seal version at or above
    *minimum_version*; a proof for another module, a stale or edited
    tree, an unknown exception, or a genuinely older intact seal all
    stay unproven.
    """
    shape_problem = sealed_module_shape_problem(
        path=path, required_modules=required_modules, optional=optional
    )
    if shape_problem is not None:
        return shape_problem, None
    module = _sealed_target_module(path)
    if module is None:
        return "sealed_module target must name a path under modules/<module>/", None
    if prove is None:
        return "sealed module proof is unavailable for this project", None
    try:
        proof = prove(module, minimum_version)
    except OSError as error:
        return f"sealed module proof could not be read: {error}", "local"
    if proof.module != module:
        return f"sealed proof covers module {proof.module!r}, not {module!r}", None
    if proof.proven:
        return None, None
    reason = proof.reason or "the installed module tree is not proved sealed"
    if proof.divergent_paths:
        return f"{reason}: {', '.join(proof.divergent_paths)}", None
    if getattr(proof, "seal_unreadable", False) is True:
        return reason, "seal"
    if getattr(proof, "local_unreadable", False) is True:
        return reason, "local"
    return reason, None


def managed_region_markers(title: str) -> tuple[str, str]:
    """Return the start and end marker texts for the region named *title*.

    The format is the canonical managed-region pair the generator splices
    (``generator.project_blocks.ManagedRegion``): a start marker
    ``# QuickScale <title> (managed)`` and its end marker.
    """
    return f"# QuickScale {title} (managed)", f"# End QuickScale {title}"


def managed_region_problem(source: str, title: str, expected: str) -> str | None:
    """Return why *source* lacks the declared live region text, or ``None``.

    The pair for *title* must appear as whole stripped lines exactly once
    and in order; a missing, half, duplicate or out-of-order pair fails
    closed.  Every non-blank line of *expected* must appear among the
    region body's live lines: a body line whose stripped form starts with
    ``#`` is a comment and never satisfies an obligation line, and text
    outside the markers never counts.  Lines outside the region, and any
    further body lines, are unconstrained, so custom surrounding code
    passes.  Comparison is per stripped line, so region indentation and
    CRLF or LF endings do not affect the result.
    """
    start_marker, end_marker = managed_region_markers(title)
    # Split only on LF: a bare CR is not a line separator to Docker or Git,
    # so it must not manufacture a live line out of a commented one.
    lines = source.replace("\r\n", "\n").split("\n")
    starts = [index for index, line in enumerate(lines) if line.strip() == start_marker]
    ends = [index for index, line in enumerate(lines) if line.strip() == end_marker]
    if not starts and not ends:
        return f"target carries no managed region {title!r}"
    if len(starts) != 1 or len(ends) != 1:
        return (
            f"target carries a malformed managed region {title!r}: "
            f"found {len(starts)} start and {len(ends)} end markers"
        )
    if ends[0] <= starts[0]:
        return f"target carries the end marker for managed region {title!r} before its start marker"
    expected_lines = [
        line.strip()
        for line in expected.replace("\r\n", "\n").split("\n")
        if line.strip()
    ]
    if not expected_lines:
        return "declared managed-region text is empty"
    live_lines = {
        line.strip()
        for line in lines[starts[0] + 1 : ends[0]]
        if line.strip() and not line.strip().startswith("#")
    }
    missing = [line for line in expected_lines if line not in live_lines]
    if missing:
        return (
            f"managed region {title!r} does not carry the declared live "
            f"text: {', '.join(repr(line) for line in missing)}"
        )
    return None
