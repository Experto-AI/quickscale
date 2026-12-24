"""Verification of generated-project contract adoption.

A ``manual`` project-contract step names user-owned generated files.  Its
declared ``content_check`` proves the project carries the change through text,
digest, logging coverage, manifest setting/dependency, YAML value, AST-matched
Python, a live verified package call, a live managed-region body,
TOML Poetry dependency
(lockstep-checked when declared), or — for a
non-optional ``modules/<module>/`` target requiring exactly that module and
declaring no other mode — a sealed-module proof of the installed tree at or
above the step minimum.  A step may name several targets, and a lane-spanning
check passes only while every
applicable target verifies, so a project cannot claim an adoption while a
target is unchanged, missing or absent.

A check's ``requires_modules`` limits it to projects installing all named modules.

A ``package`` step changes no project file: :func:`package_step_satisfied`
proves it from the effective lockstep pin state (declared bounds, resolved
lock, installed metadata for core and UI); an unresolvable source proves nothing.
"""

from __future__ import annotations

import ast
import hashlib
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

from ._adoption_contains import (
    CHECK_FAILED,
    CHECK_NOT_APPLICABLE,
    CHECK_PASSED,
    ContentCheckResult,
    contains_result,
    declares_other_mode,
    expand_check_path,
    expand_contains,
    expand_contains_any,
    inapplicable_declaration_failures,
    managed_region_result,
    module_target_name,
    sealed_module_result,
    sealed_module_shape_failure,
    structured_policy_failures,
    structured_policy_problem,
)
from ._adoption_modes import SealedModuleProofProvider
from ._adoption_modes import python_ast_contains_problem
from ._adoption_package_call import package_call_problem
from ._adoption_modes import toml_dependency_problem
from ._adoption_modes import toml_lockstep_dependency_problem
from ._package_proof import (
    declared_core_version as declared_core_version,
    declared_package_step_satisfied as declared_package_step_satisfied,
    package_proof_problems_by_id as package_proof_problems_by_id,
    package_step_proof_problems as package_step_proof_problems,
    package_step_satisfied as package_step_satisfied,
    recorded_package_proof_problems as recorded_package_proof_problems,
    satisfied_declared_package_step_ids as satisfied_declared_package_step_ids,
    satisfied_package_step_ids as satisfied_package_step_ids,
)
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

    Unverifiable shapes (aliases, references, non-literals, dynamic entries)
    fail closed rather than assuming the handler is covered.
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
    # Judge the raw segments: PurePosixPath drops "." components and
    # collapses duplicate separators, which would let a "./modules/..."
    # target alias the embedded tree the gate and loader refuse to name.
    if any(part in {"", ".", ".."} for part in relative_path.split("/")):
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


def _manifest_dependency_problem(
    manifest_path: Path,
    expected: str,
    *,
    content: bytes | None = None,
) -> str | None:
    """Return why a manifest does not declare *expected*, or ``None``."""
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
    except (ManifestError, UnicodeDecodeError) as error:
        return f"target manifest is invalid: {error}"
    if expected not in manifest.dependencies:
        return f"target manifest does not declare the {expected!r} dependency"
    return None


def _mode_result(
    step_id: str,
    relative_path: str,
    *,
    problem: str | None,
    toml_dependency: str | None = None,
) -> ContentCheckResult | None:
    if problem is None:
        return ContentCheckResult(
            step_id=step_id,
            path=relative_path,
            outcome=CHECK_PASSED,
            toml_dependency=toml_dependency,
        )
    return ContentCheckResult(
        step_id=step_id,
        path=relative_path,
        outcome=CHECK_FAILED,
        reason=problem,
        toml_dependency=toml_dependency,
    )


def _manifest_target_result(
    step_id: str,
    target: ContentCheckTarget,
    data: bytes,
    resolved: Path,
    relative_path: str,
) -> ContentCheckResult | None:
    if target.manifest_enabled_setting is not None:
        return _mode_result(
            step_id,
            relative_path,
            problem=_manifest_enabled_setting_problem(
                resolved, target.manifest_enabled_setting, content=data
            ),
        )
    if target.manifest_dependency is not None:
        return _mode_result(
            step_id,
            relative_path,
            problem=_manifest_dependency_problem(
                resolved, target.manifest_dependency, content=data
            ),
        )
    return None


def _decoded_text(
    data: bytes, relative_path: str, step_id: str
) -> tuple[str | None, ContentCheckResult | None]:
    try:
        return data.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, ContentCheckResult(
            step_id=step_id,
            path=relative_path,
            outcome=CHECK_FAILED,
            reason="target is not valid UTF-8",
        )


def _structured_text_result(
    step_id: str,
    target: ContentCheckTarget,
    data: bytes,
    relative_path: str,
    required_release: str,
) -> ContentCheckResult | None:
    if (
        target.python_ast_contains is None
        and target.package_call is None
        and target.toml_dependency is None
        and target.toml_lockstep_dependency is None
        and target.yaml_path is None
    ):
        return None
    text, error = _decoded_text(data, relative_path, step_id)
    if error is not None:
        return error
    if target.python_ast_contains is not None:
        return _mode_result(
            step_id,
            relative_path,
            problem=python_ast_contains_problem(text or "", target.python_ast_contains),
        )
    if target.package_call is not None:
        return _mode_result(
            step_id,
            relative_path,
            problem=package_call_problem(text or "", target.package_call),
        )
    if target.toml_dependency is not None:
        return _mode_result(
            step_id,
            relative_path,
            problem=toml_dependency_problem(text or "", target.toml_dependency),
            toml_dependency=target.toml_dependency,
        )
    if target.toml_lockstep_dependency is not None:
        return _mode_result(
            step_id,
            relative_path,
            problem=toml_lockstep_dependency_problem(
                text or "",
                target.toml_lockstep_dependency,
                required_release=required_release,
            ),
            toml_dependency=target.toml_lockstep_dependency,
        )
    return _mode_result(
        step_id,
        relative_path,
        problem=yaml_value_problem(
            text or "", target.yaml_path or "", target.yaml_equals
        ),
    )


def _digest_or_logging_result(
    step_id: str,
    target: ContentCheckTarget,
    data: bytes,
    relative_path: str,
) -> ContentCheckResult | None:
    if target.sha256 is not None:
        digest = hashlib.sha256(data).hexdigest()
        return _mode_result(
            step_id,
            relative_path,
            problem=(
                None
                if digest == target.sha256.lower()
                else "target digest does not match the declared sha256"
            ),
        )
    if target.logging_handlers_require_filter is not None:
        text, error = _decoded_text(data, relative_path, step_id)
        if error is not None:
            return error
        problems = logging_handler_filter_problems(
            text or "", target.logging_handlers_require_filter
        )
        return _mode_result(
            step_id,
            relative_path,
            problem="; ".join(problems) if problems else None,
        )
    return None


def _check_target(
    step: ProjectContractStep,
    target: ContentCheckTarget,
    project_path: Path,
    *,
    package: str | None,
    sealed_proof_provider: SealedModuleProofProvider | None = None,
) -> ContentCheckResult:
    """Apply one declared target to the project."""
    declared_path = target.path
    contains = expand_contains(target.contains, package)
    contains_any = expand_contains_any(target.contains_any, package)
    relative_path = expand_check_path(declared_path, package)
    if relative_path is None:
        return ContentCheckResult(
            step_id=step.id,
            path=declared_path,
            outcome=CHECK_FAILED,
            reason="target path cannot be resolved for this project",
            contains=contains,
        )

    resolved = _safe_project_target(project_path, relative_path)
    if resolved is None:
        return ContentCheckResult(
            step_id=step.id,
            path=declared_path,
            outcome=CHECK_FAILED,
            reason="target path leaves the project",
            contains=contains,
        )

    policy_problem = structured_policy_problem(step, target, relative_path)
    if policy_problem is not None:
        return ContentCheckResult(
            step_id=step.id,
            path=declared_path,
            outcome=CHECK_FAILED,
            reason=policy_problem,
            contains=contains,
        )

    if (
        not declares_other_mode(target)
        and module_target_name(relative_path) is not None
    ):
        check = step.content_check
        return sealed_module_result(
            step.id,
            target,
            relative_path,
            required_modules=check.requires_modules if check is not None else (),
            minimum_version=step.minimum,
            prove=sealed_proof_provider,
        )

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

    for result in (
        _manifest_target_result(step.id, target, data, resolved, relative_path),
        _structured_text_result(step.id, target, data, relative_path, step.minimum),
        _digest_or_logging_result(step.id, target, data, relative_path),
        managed_region_result(step.id, target, data, relative_path, package),
        contains_result(step.id, target, data, relative_path, contains, contains_any),
    ):
        if result is not None:
            return result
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
    sealed_proof_provider: SealedModuleProofProvider | None = None,
) -> tuple[ContentCheckResult, ...]:
    """Evaluate every target of one step's content check against *project_path*.

    One result per declared target, in order; no check fails, an inapplicable
    or absent optional target is not-applicable.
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
        failures = inapplicable_declaration_failures(step, package=package)
        if failures:
            return failures
        return (
            ContentCheckResult(
                step_id=step.id,
                path=check.targets[0].path,
                outcome=CHECK_NOT_APPLICABLE,
            ),
        )

    return tuple(
        _check_target(
            step,
            target,
            project_path,
            package=package,
            sealed_proof_provider=sealed_proof_provider,
        )
        for target in check.targets
    )


def _adopted_module_target_results(
    step: ProjectContractStep,
    project_path: Path,
    *,
    package: str | None,
    installed_modules: frozenset[str],
    sealed_proof_provider: SealedModuleProofProvider | None = None,
) -> tuple[ContentCheckResult, ...]:
    """Evaluate only the module targets an adopted step names for installed modules."""
    check = step.content_check
    if check is None:
        return ()
    if check.requires_modules:
        return check_contract_content(
            step,
            project_path,
            package=package,
            installed_modules=installed_modules,
            sealed_proof_provider=sealed_proof_provider,
        )
    # No declared scope: installed module targets re-verify per target,
    # and a malformed sealed shape fails even when its module is absent,
    # without dropping any sibling target's own verdict.
    results: list[ContentCheckResult] = []
    for target in check.targets:
        if module_target_name(target.path) in installed_modules:
            results.append(
                _check_target(
                    step,
                    target,
                    project_path,
                    package=package,
                    sealed_proof_provider=sealed_proof_provider,
                )
            )
            continue
        # Policy refuses path-independently; sealed shape takes module targets only.
        policy_failures = structured_policy_failures(step, (target,), package=package)
        results.extend(policy_failures)
        if policy_failures:
            continue
        relative_path = expand_check_path(target.path, package)
        classify_path = relative_path if relative_path is not None else target.path
        if module_target_name(classify_path) is None:
            continue
        failure = sealed_module_shape_failure(
            step.id,
            target,
            classify_path,
            required_modules=check.requires_modules,
        )
        if failure is not None:
            results.append(failure)
    return tuple(results)


def check_manual_step_contents(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    package: str | None,
    installed_modules: Iterable[str] = (),
    adopted_steps: Iterable[str] = (),
    include_adopted_module_checks: bool = False,
    sealed_proof_provider: SealedModuleProofProvider | None = None,
) -> tuple[ContentCheckResult, ...]:
    """Evaluate unadopted manual checks and applicable adopted module targets."""
    adopted = set(adopted_steps)
    installed = frozenset(installed_modules)
    return tuple(
        result
        for step in steps
        if step.step_class == "manual"
        for result in (
            check_contract_content(
                step,
                project_path,
                package=package,
                installed_modules=installed,
                sealed_proof_provider=sealed_proof_provider,
            )
            if step.id not in adopted
            else (
                _adopted_module_target_results(
                    step,
                    project_path,
                    package=package,
                    installed_modules=installed,
                    sealed_proof_provider=sealed_proof_provider,
                )
                if include_adopted_module_checks
                else ()
            )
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
    sealed_proof_provider: SealedModuleProofProvider | None = None,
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
            sealed_proof_provider=sealed_proof_provider,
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
    sealed_proof_provider: SealedModuleProofProvider | None = None,
) -> tuple[ContentCheckResult, ...]:
    """Return adopted manual steps whose content check no longer verifies."""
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
            sealed_proof_provider=sealed_proof_provider,
        )
        if not result.passed
    )


def recorded_package_proof_failures(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    adopted_steps: Iterable[str] = (),
) -> tuple[ContentCheckResult, ...]:
    """Return adopted package steps whose effective pin proof no longer holds.

    ``quickscale status`` uses this to re-adjudicate a recorded package
    step against the project's current declared bounds, resolved lock
    entries, and installed distributions.  The step stays recorded; the
    report makes a downgrade or partial install visible instead of
    treating ledger membership as proof.
    """
    return tuple(
        ContentCheckResult(
            step_id=step_id,
            path="poetry.lock",
            outcome=CHECK_FAILED,
            reason="; ".join(problems),
        )
        for step_id, problems in recorded_package_proof_problems(
            steps,
            project_path,
            adopted_steps=adopted_steps,
        )
    )
