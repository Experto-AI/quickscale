"""Verification of generated-project contract adoption.

A ``manual`` project-contract step names user-owned generated files the
operator edits.  Its declared ``content_check`` says how a verifier can prove
that the project actually carries the change: each target path plus text it
must contain, its SHA-256 digest, a logging-filter coverage rule, the enabled
setting its module manifest declares, or a YAML mapping value.  A step
may name several targets, so a check that spans a lane — the tenant-isolation tests, the
Makefile target, the CI job, and the production settings — passes only when
every applicable target verifies.  The CLI adoption recorder evaluates these
checks before it records a step, so a project cannot claim a manual adoption
while a target is unchanged, missing, or absent.

A check may declare ``requires_modules``: it applies only while the project
installs every named module.  The orgs tenant-isolation lane uses this, so a
project without orgs is not asked to carry the lane while a project with orgs
must carry it.

A ``package`` step changes no project file: the fix ships inside
``quickscale-core``, so its proof is the project's declared lockstep pin.
:func:`declared_core_version` reads that pin and
:func:`package_step_satisfied` compares its floor with the step's declared
``package_minimum``.  A pin the reader cannot resolve proves nothing, so the
step stays unrecorded.
"""

from __future__ import annotations

import ast
import hashlib
import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from string import Formatter

from ._yaml_values import yaml_value_problem
from quickscale_core.utils.regular_file import (
    ProjectInputError,
    read_regular_bytes,
)
from quickscale_core.manifest.schema import (
    ContentCheckTarget,
    ContractContentCheck,
    ProjectContractStep,
)

#: Outcomes of one content check.
CHECK_PASSED = "passed"
CHECK_FAILED = "failed"
CHECK_NOT_APPLICABLE = "not_applicable"

_PACKAGE_PLACEHOLDER = "{package}"
_ALLOWED_PLACEHOLDERS = frozenset({"package"})


@dataclass(frozen=True)
class ContentCheckResult:
    """The outcome of applying one target of a step's content check.

    Attributes:
        step_id: The declared step the check belongs to.
        path: The project-relative target, or the declared path when it could
            not be resolved.
        outcome: :data:`CHECK_PASSED`, :data:`CHECK_FAILED`, or
            :data:`CHECK_NOT_APPLICABLE`.
        reason: Human-readable failure detail; empty when the check passed or
            did not apply.
        contains: The declared text the target must contain, after
            ``{package}`` substitution; ``None`` for a digest, logging-filter,
            enabled-setting or YAML-value target, or an unresolvable
            placeholder.  The preflight uses it to defer a failing region
            check only when the rendered region body actually carries the
            required text.
    """

    step_id: str
    path: str
    outcome: str
    reason: str = ""
    contains: str | None = None

    @property
    def passed(self) -> bool:
        """Return whether the check passed or does not apply."""
        return self.outcome != CHECK_FAILED

    @property
    def applicable(self) -> bool:
        """Return whether the project was required to carry the check."""
        return self.outcome != CHECK_NOT_APPLICABLE


def _expand_check_path(check_path: str, package: str | None) -> str | None:
    """Return the project-relative target, or ``None`` when it cannot resolve.

    ``{package}`` is the only supported placeholder.  Any other place is
    refused rather than silently compared as literal text.
    """
    placeholders = {
        field
        for _, field, _, _ in Formatter().parse(check_path)
        if field is not None and field != ""
    }
    if not placeholders <= _ALLOWED_PLACEHOLDERS:
        return None
    if _PACKAGE_PLACEHOLDER in check_path:
        if not isinstance(package, str) or not package:
            return None
        return check_path.replace(_PACKAGE_PLACEHOLDER, package)
    return check_path


def _expand_contains(contains: str | None, package: str | None) -> str | None:
    """Return the expected text with ``{package}`` substituted, or ``None``."""
    if contains is None:
        return None
    if _PACKAGE_PLACEHOLDER not in contains:
        return contains
    if not isinstance(package, str) or not package:
        return None
    return contains.replace(_PACKAGE_PLACEHOLDER, package)


def _literal_dict_items(
    node: ast.Dict, context: str
) -> tuple[dict[str, ast.expr], tuple[str, ...]]:
    """Return a dict literal's string-keyed entries and any unverifiable ones.

    A dict unpacking or a computed key can hide an entry the checker never
    sees, so each one is reported instead of skipped.
    """
    items: dict[str, ast.expr] = {}
    problems: list[str] = []
    for key, value in zip(node.keys, node.values):
        if key is None:
            problems.append(
                f"{context} unpacks a mapping; its entries cannot be verified"
            )
            continue
        if not isinstance(key, ast.Constant) or not isinstance(key.value, str):
            problems.append(
                f"{context} uses a non-literal key; its entries cannot be verified"
            )
            continue
        items[key.value] = value
    return items, tuple(problems)


def _logging_block_problems(block: ast.Dict, required_filter: str) -> tuple[str, ...]:
    """Return why one ``LOGGING`` dict literal lets a handler skip the filter."""
    problems: list[str] = []
    fields, field_problems = _literal_dict_items(block, "the LOGGING block")
    problems.extend(field_problems)

    handlers = fields.get("handlers")
    if handlers is None:
        return tuple(problems)
    if not isinstance(handlers, ast.Dict):
        problems.append("the LOGGING handlers value is not a dict literal")
        return tuple(problems)

    handler_entries, handler_problems = _literal_dict_items(
        handlers, "the handlers mapping"
    )
    problems.extend(handler_problems)
    for name, handler in handler_entries.items():
        if not isinstance(handler, ast.Dict):
            problems.append(f'handler "{name}" is not a dict literal')
            continue
        handler_fields, handler_field_problems = _literal_dict_items(
            handler, f'handler "{name}"'
        )
        problems.extend(handler_field_problems)

        filters = handler_fields.get("filters")
        if filters is None:
            problems.append(f'handler "{name}" declares no filters')
            continue
        if not isinstance(filters, ast.List):
            problems.append(f'handler "{name}" filters is not a list literal')
            continue
        names: list[str] = []
        verifiable = True
        for element in filters.elts:
            if not isinstance(element, ast.Constant) or not isinstance(
                element.value, str
            ):
                problems.append(
                    f'handler "{name}" filters has a non-literal entry; its '
                    "coverage cannot be verified"
                )
                verifiable = False
                break
            names.append(element.value)
        if verifiable and required_filter not in names:
            problems.append(
                f'handler "{name}" does not list the "{required_filter}" filter'
            )
    return tuple(problems)


def _collect_logging_assignments(
    tree: ast.Module,
) -> tuple[list[ast.Assign | ast.AnnAssign], str | None]:
    """Return the module-level ``LOGGING`` assignments, or an alias refusal."""
    assignments: list[ast.Assign | ast.AnnAssign] = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            binds_logging = any(
                isinstance(target, ast.Name) and target.id == "LOGGING"
                for target in node.targets
            )
            if not binds_logging:
                continue
            if len(node.targets) != 1:
                return (
                    [],
                    "LOGGING is assigned together with another name; the "
                    "effective handlers cannot be verified",
                )
            assignments.append(node)
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "LOGGING"
        ):
            assignments.append(node)
    return assignments, None


def _logging_reference_problem(
    tree: ast.Module,
    assignments: list[ast.Assign | ast.AnnAssign],
) -> str | None:
    """Return a refusal when ``LOGGING`` is referenced outside its assignments."""
    for node in tree.body:
        if any(node is assignment for assignment in assignments):
            continue
        if any(
            isinstance(child, ast.Name) and child.id == "LOGGING"
            for child in ast.walk(node)
        ):
            return (
                "LOGGING is referenced outside its assignment; the effective "
                "handlers cannot be verified"
            )
    return None


def logging_handler_filter_problems(
    source: str, required_filter: str
) -> tuple[str, ...]:
    """Return why any ``LOGGING`` handler in *source* may skip *required_filter*.

    Every module-level ``LOGGING`` assignment must be a dict literal whose
    ``handlers`` mapping is a dict literal and whose every handler's
    ``filters`` list names *required_filter*.  A reference to ``LOGGING``
    outside those assignments, an assignment that also binds another name (an
    alias that could mutate the mapping), a non-literal value, a dict
    unpacking, or a dynamic filter entry is unverifiable and fails closed:
    the check reports it rather than assuming the handler is covered.
    """
    if not required_filter:
        return ("no required logging filter is declared",)
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return (f"target is not valid Python: {error.msg}",)

    assignments, assignment_error = _collect_logging_assignments(tree)
    if assignment_error is not None:
        return (assignment_error,)
    if not assignments:
        return ("declares no module-level LOGGING block",)

    reference_problem = _logging_reference_problem(tree, assignments)
    if reference_problem is not None:
        return (reference_problem,)

    problems: list[str] = []
    for assignment in assignments:
        value = assignment.value
        if not isinstance(value, ast.Dict):
            problems.append("the LOGGING value is not a dict literal")
            continue
        problems.extend(_logging_block_problems(value, required_filter))
    return tuple(problems)


def _safe_project_target(project_path: Path, relative_path: str) -> Path | None:
    """Return the target under *project_path*, or ``None`` when it escapes it."""
    candidate = PurePosixPath(relative_path)
    if candidate.is_absolute():
        return None
    if any(part in {"", ".", ".."} for part in candidate.parts):
        return None
    if "\\" in relative_path:
        return None
    root = project_path.resolve()
    target = (root / Path(*candidate.parts)).resolve()
    if target != root and root not in target.parents:
        return None
    return target


def check_applies(
    check: ContractContentCheck, installed_modules: Iterable[str]
) -> bool:
    """Return whether *check* applies to a project with these modules."""
    if not check.requires_modules:
        return True
    return set(check.requires_modules) <= set(installed_modules)


def _manifest_enabled_setting_problem(
    manifest_path: Path,
    expected: str,
    *,
    content: bytes | None = None,
) -> str | None:
    """Return why a manifest's effective enabled setting differs, or ``None``."""
    from quickscale_core.manifest import ManifestError, load_manifest

    try:
        payload = content if content is not None else read_regular_bytes(manifest_path)
    except ProjectInputError as error:
        return f"target manifest could not be read: {error}"
    if payload is None:
        return "target manifest is missing"
    try:
        manifest = load_manifest(
            payload.decode("utf-8"),
            manifest_path.parent.name,
            require_vintage_id=False,
        )
        declared = manifest.get_django_settings_mapping()["enabled"]
    except (ManifestError, UnicodeDecodeError) as error:
        return f"target manifest is invalid: {error}"
    except KeyError:
        return "target manifest declares no enabled setting"
    if declared != expected:
        return (
            f"target manifest declares enabled setting {declared!r}, not {expected!r}"
        )
    return None


def _check_target(
    step: ProjectContractStep,
    target: ContentCheckTarget,
    project_path: Path,
    *,
    package: str | None,
) -> ContentCheckResult:
    """Apply one declared target to the project."""
    declared_path = target.path
    relative_path = _expand_check_path(declared_path, package)
    if relative_path is None:
        return ContentCheckResult(
            step_id=step.id,
            path=declared_path,
            outcome=CHECK_FAILED,
            reason="target path cannot be resolved for this project",
            contains=_expand_contains(target.contains, package),
        )

    resolved = _safe_project_target(project_path, relative_path)
    if resolved is None:
        return ContentCheckResult(
            step_id=step.id,
            path=declared_path,
            outcome=CHECK_FAILED,
            reason="target path leaves the project",
            contains=_expand_contains(target.contains, package),
        )

    contains = _expand_contains(target.contains, package)
    try:
        data = read_regular_bytes(resolved)
    except ProjectInputError as error:
        return ContentCheckResult(
            step_id=step.id,
            path=relative_path,
            outcome=CHECK_FAILED,
            reason=f"target could not be read: {error}",
            contains=contains,
        )
    if data is None:
        if target.optional:
            return ContentCheckResult(
                step_id=step.id,
                path=relative_path,
                outcome=CHECK_NOT_APPLICABLE,
                contains=contains,
            )
        return ContentCheckResult(
            step_id=step.id,
            path=relative_path,
            outcome=CHECK_FAILED,
            reason="target is missing",
            contains=contains,
        )

    if target.manifest_enabled_setting is not None:
        problem = _manifest_enabled_setting_problem(
            resolved, target.manifest_enabled_setting, content=data
        )
        if problem is not None:
            return ContentCheckResult(
                step_id=step.id,
                path=relative_path,
                outcome=CHECK_FAILED,
                reason=problem,
            )
        return ContentCheckResult(
            step_id=step.id, path=relative_path, outcome=CHECK_PASSED
        )

    if target.yaml_path is not None:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return ContentCheckResult(
                step_id=step.id,
                path=relative_path,
                outcome=CHECK_FAILED,
                reason="target is not valid UTF-8",
            )
        problem = yaml_value_problem(text, target.yaml_path, target.yaml_equals)
        if problem is not None:
            return ContentCheckResult(
                step_id=step.id,
                path=relative_path,
                outcome=CHECK_FAILED,
                reason=problem,
            )
        return ContentCheckResult(
            step_id=step.id, path=relative_path, outcome=CHECK_PASSED
        )

    if target.sha256 is not None:
        digest = hashlib.sha256(data).hexdigest()
        if digest != target.sha256.lower():
            return ContentCheckResult(
                step_id=step.id,
                path=relative_path,
                outcome=CHECK_FAILED,
                reason="target digest does not match the declared sha256",
            )
        return ContentCheckResult(
            step_id=step.id, path=relative_path, outcome=CHECK_PASSED
        )

    if target.logging_handlers_require_filter is not None:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return ContentCheckResult(
                step_id=step.id,
                path=relative_path,
                outcome=CHECK_FAILED,
                reason="target is not valid UTF-8",
            )
        problems = logging_handler_filter_problems(
            text, target.logging_handlers_require_filter
        )
        if problems:
            return ContentCheckResult(
                step_id=step.id,
                path=relative_path,
                outcome=CHECK_FAILED,
                reason="; ".join(problems),
            )

    if target.contains is not None:
        if contains is None:
            return ContentCheckResult(
                step_id=step.id,
                path=relative_path,
                outcome=CHECK_FAILED,
                reason="declared text cannot be resolved for this project",
            )
        text = data.decode("utf-8", errors="replace")
        # A user-owned file may be checked out with CRLF endings; normalize the
        # pair.  A bare CR is not a line separator to Docker or Git, so it must
        # not manufacture a rule boundary the file's readers do not see.
        text = text.replace("\r\n", "\n")
        if contains not in text:
            return ContentCheckResult(
                step_id=step.id,
                path=relative_path,
                outcome=CHECK_FAILED,
                reason="target does not contain the declared text",
                contains=contains,
            )

    return ContentCheckResult(
        step_id=step.id,
        path=relative_path,
        outcome=CHECK_PASSED,
        contains=contains,
    )


def check_contract_content(
    step: ProjectContractStep,
    project_path: Path,
    *,
    package: str | None,
    installed_modules: Iterable[str] = (),
) -> tuple[ContentCheckResult, ...]:
    """Evaluate every target of one step's content check against *project_path*.

    Returns one result per declared target, in declaration order, so a
    multi-target check reports each file that still fails.  A step without a
    check fails with one result, and a check whose ``requires_modules`` are
    not installed returns one not-applicable result instead of failing.  An
    ``optional`` target that is absent also returns not-applicable; a present
    optional target is checked like any other.
    """
    check = step.content_check
    if check is None or not check.targets:
        return (
            ContentCheckResult(
                step_id=step.id,
                path="",
                outcome=CHECK_FAILED,
                reason="declares no content/hash check",
            ),
        )

    if not check_applies(check, installed_modules):
        return (
            ContentCheckResult(
                step_id=step.id,
                path=check.targets[0].path,
                outcome=CHECK_NOT_APPLICABLE,
            ),
        )

    return tuple(
        _check_target(step, target, project_path, package=package)
        for target in check.targets
    )


def check_manual_step_contents(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    package: str | None,
    installed_modules: Iterable[str] = (),
    adopted_steps: Iterable[str] = (),
    include_adopted_module_checks: bool = False,
) -> tuple[ContentCheckResult, ...]:
    """Evaluate every unadopted manual step's content check.

    The adopted set is skipped: once a step is recorded, a later edit to its
    target is ordinary drift, not an adoption gap.  With
    *include_adopted_module_checks*, an adopted step whose check declares
    ``requires_modules`` is evaluated anyway: a module-scoped check guards a
    safety contract that can be absent while the id is recorded, such as the
    orgs tenant-isolation lane.  Informational and mechanical steps have no
    content check and are ignored.
    """
    adopted = set(adopted_steps)
    return tuple(
        result
        for step in steps
        if step.step_class == "manual"
        and (
            step.id not in adopted
            or (
                include_adopted_module_checks
                and step.content_check is not None
                and bool(step.content_check.requires_modules)
            )
        )
        for result in check_contract_content(
            step,
            project_path,
            package=package,
            installed_modules=installed_modules,
        )
    )


def failed_content_checks(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    package: str | None,
    installed_modules: Iterable[str] = (),
    adopted_steps: Iterable[str] = (),
    include_adopted_module_checks: bool = False,
) -> tuple[ContentCheckResult, ...]:
    """Return only the checks that failed for the project."""
    return tuple(
        result
        for result in check_manual_step_contents(
            steps,
            project_path,
            package=package,
            installed_modules=installed_modules,
            adopted_steps=adopted_steps,
            include_adopted_module_checks=include_adopted_module_checks,
        )
        if not result.passed
    )


def recorded_content_check_failures(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    package: str | None,
    installed_modules: Iterable[str] = (),
    adopted_steps: Iterable[str] = (),
) -> tuple[ContentCheckResult, ...]:
    """Return adopted manual steps whose content check no longer verifies.

    ``quickscale status`` uses this to report a recorded step whose targets
    changed after its adoption.  The step stays recorded; the
    report makes the drift visible instead of treating ledger membership as
    proof.  A check whose ``requires_modules`` are not installed does not
    apply and is not reported.
    """
    adopted = set(adopted_steps)
    return tuple(
        result
        for step in steps
        if step.step_class == "manual" and step.id in adopted
        for result in check_contract_content(
            step,
            project_path,
            package=package,
            installed_modules=installed_modules,
        )
        if not result.passed
    )


_CORE_DEPENDENCY_NAME = "quickscale-core"
_DEPENDENCY_VERSION_RE = re.compile(r"(\d+(?:\.\d+)*)")
_SOURCE_VERSION_RE = re.compile(r"""__version__\s*=\s*["']([^"']+)["']""")
_LOWER_BOUND_PREFIXES = (">=", ">", "==", "^", "~")


def _version_tuple(version: str) -> tuple[int, int, int] | None:
    """Parse a dotted version into a padded three-part tuple, or ``None``."""
    match = _DEPENDENCY_VERSION_RE.match(version.strip())
    if match is None:
        return None
    parts = [int(part) for part in match.group(1).split(".")]
    while len(parts) < 3:
        parts.append(0)
    return parts[0], parts[1], parts[2]


def _pin_floor(spec: str) -> str | None:
    """Return the lowest version a Poetry version string admits, or ``None``.

    Only a lower bound is a floor: ``>=0.90.0,<0.91.0``, ``^0.90.0``,
    ``~0.90``, and a bare ``0.90.0`` all floor at 0.90.0, while an upper bound
    alone or a wildcard proves nothing.  The highest lower bound wins, so a
    pin with several floors never understates the declared version.
    """
    floors: list[tuple[int, int, int]] = []
    for clause in spec.split(","):
        clause = clause.strip()
        if not clause or clause.startswith(("!=", "<")):
            continue
        if clause.startswith(_LOWER_BOUND_PREFIXES):
            match = _DEPENDENCY_VERSION_RE.search(clause)
        elif _DEPENDENCY_VERSION_RE.fullmatch(clause):
            match = _DEPENDENCY_VERSION_RE.fullmatch(clause)
        else:
            match = None
        if match is None:
            continue
        parsed = _version_tuple(match.group(1))
        if parsed is not None:
            floors.append(parsed)
    if not floors:
        return None
    floor = max(floors)
    return ".".join(str(part) for part in floor)


def _wheel_version(wheel_path: Path) -> str | None:
    """Return the version component of a wheel filename, or ``None``."""
    parts = wheel_path.name.split("-")
    if len(parts) < 2 or _version_tuple(parts[1]) is None:
        return None
    return parts[1]


def _source_version(source_path: Path) -> str | None:
    """Return a local ``quickscale_core`` source tree's version, or ``None``."""
    candidates = (
        source_path / "version.py",
        source_path / "_version.py",
        source_path / "quickscale_core" / "version.py",
        source_path / "quickscale_core" / "_version.py",
        source_path / "src" / "quickscale_core" / "version.py",
        source_path / "src" / "quickscale_core" / "_version.py",
    )
    for candidate in candidates:
        try:
            payload = read_regular_bytes(candidate)
        except ProjectInputError:
            continue
        if payload is None:
            continue
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError:
            continue
        match = _SOURCE_VERSION_RE.search(text)
        if match is not None:
            return match.group(1)
    return None


def declared_core_version(project_path: Path) -> str | None:
    """Return the project's declared ``quickscale-core`` pin floor.

    The generated project declares one bounded lockstep pin in
    ``pyproject.toml``.  A package-only step is proven by that pin: it names
    the installed ``quickscale-core`` release family with no project-file
    evidence to verify.  A local wheel or source path is read for its version.
    A missing, malformed, or floorless pin returns ``None``, so an
    unverifiable dependency never satisfies a package step.
    """
    pyproject_path = project_path / "pyproject.toml"
    try:
        payload = read_regular_bytes(pyproject_path)
    except ProjectInputError:
        return None
    if payload is None:
        return None
    try:
        data = tomllib.loads(payload.decode("utf-8"))
    except UnicodeDecodeError, tomllib.TOMLDecodeError:
        return None

    tool = data.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
    if not isinstance(dependencies, dict):
        return None

    declared = dependencies.get(_CORE_DEPENDENCY_NAME)
    if isinstance(declared, str):
        return _pin_floor(declared)
    if isinstance(declared, dict):
        path_value = declared.get("path")
        if not isinstance(path_value, str) or not path_value:
            return None
        dependency_path = Path(path_value)
        if not dependency_path.is_absolute():
            dependency_path = project_path / dependency_path
        if dependency_path.suffix.lower() == ".whl":
            return _wheel_version(dependency_path)
        return _source_version(dependency_path)
    return None


def package_step_satisfied(step: ProjectContractStep, project_path: Path) -> bool:
    """Return whether the installed pin carries a package-only step's change.

    A step of any other class is never satisfied by the pin, and a package
    step without a declared minimum proves nothing.
    """
    if step.step_class != "package" or step.package_minimum is None:
        return False
    declared = declared_core_version(project_path)
    declared_version = _version_tuple(declared) if declared is not None else None
    required_version = _version_tuple(step.package_minimum)
    if declared_version is None or required_version is None:
        return False
    return declared_version >= required_version


def satisfied_package_step_ids(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
) -> tuple[str, ...]:
    """Return the package-only steps the project's installed pin proves."""
    return tuple(
        step.id for step in steps if package_step_satisfied(step, project_path)
    )
