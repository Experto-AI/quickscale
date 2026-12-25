#!/usr/bin/env python3
"""
Change-aware inner-loop check (``make check-fast``).

Collect the changed paths from the working tree, the index, the untracked
files and the commits since the merge base with the selected base ref, then:

* run lint, typecheck and the unit sections the changed paths touch; and
* run the registry gates whose ``trigger_inputs`` globs match a changed path.

A change to the gate registry, the ``Makefile``, ``scripts/gates.mk`` or any
path no rule places runs the full local check set.  A missing Git repository
or a detached HEAD also fails open to that full set.  This target is a
selection convenience; it does not replace ``make check``.

``--task`` (``make check-task``) reuses the same collection and classification
at task depth: one full unit run per touched section and one integration run
per touched module, with ``make check`` fallbacks as its docstring states.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import _git_refs
import workspace_packages
from _sync_ci_gate_core import _parse_registry

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REGISTRY = REPO_ROOT / "scripts" / "gate_registry.json"
RUN_CHECK_GATES = REPO_ROOT / "scripts" / "run_check_gates.sh"
FULL_SET_PATHS = frozenset(
    {
        "Makefile",
        "scripts/gate_registry.json",
        "scripts/gates.mk",
    }
)
UNIT_SECTIONS = frozenset({"core", "cli", "ui"})
LOCAL_CONTEXTS = frozenset({"local-serial", "local-parallel"})
MODULES_ROOT = "quickscale_modules"
MODULES_SECTION = "modules"


class CheckFastError(RuntimeError):
    """A deterministic input or Git failure."""


@dataclass(frozen=True)
class ChangeSet:
    """The changed paths and the base that selected them."""

    paths: tuple[str, ...]
    base_ref: str | None
    merge_base: str | None
    fail_open_reason: str | None


@dataclass(frozen=True)
class Plan:
    """The selected sections and gates for one change set."""

    sections: tuple[str, ...]
    selected_gates: tuple[str, ...]
    skipped_gates: tuple[tuple[str, str], ...]
    full_set: bool
    reason: str


@dataclass(frozen=True)
class TaskPlan:
    """The task-depth selection for one change set."""

    unit_sections: tuple[str, ...]
    modules: tuple[str, ...]
    check_sections: tuple[str, ...] | None  # None = unit runs; () = plain check
    check_module: str | None
    selected_gates: tuple[str, ...]
    skipped_gates: tuple[tuple[str, str], ...]
    reason: str


def _section_for_path(path: str, packages: tuple[workspace_packages.Package, ...]) -> str | None:
    # Package placement wins over the docs rule: a package-owned prose file
    # (for example quickscale_core/README.md) still runs that package's checks,
    # so a change near code cannot skip them by looking documentation-shaped.
    if path == MODULES_ROOT or path.startswith(f"{MODULES_ROOT}/"):
        return MODULES_SECTION
    for package in packages:
        if path == package.name or path.startswith(f"{package.name}/"):
            return package.section
    return None


def _is_docs_path(path: str) -> bool:
    return path == "docs" or path.startswith("docs/") or path.lower().endswith(".md")


def classify_paths(
    paths: tuple[str, ...], packages: tuple[workspace_packages.Package, ...]
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Return the touched sections, the docs-only paths and the unplaced paths."""
    sections: list[str] = []
    docs: list[str] = []
    unplaced: list[str] = []
    for path in paths:
        section = _section_for_path(path, packages)
        if section is not None:
            if section not in sections:
                sections.append(section)
        elif _is_docs_path(path):
            docs.append(path)
        else:
            unplaced.append(path)
    return tuple(sections), tuple(docs), tuple(unplaced)


_MODULE_SLUG = re.compile(r"[A-Za-z0-9_-]+")


def _detect_modules(paths: tuple[str, ...]) -> tuple[str, ...]:
    """
    Return the module names under ``quickscale_modules/<name>/`` in ``paths``.

    Classification collapses every module path to the single ``modules``
    section; task depth needs the name itself.  A bare modules-root file
    (two segments) names no module, and a non-slug segment can never be a
    ``MODULE=`` value for the integration runner.
    """
    modules: list[str] = []
    for path in paths:
        parts = path.split("/")
        if len(parts) < 3 or parts[0] != MODULES_ROOT:
            continue
        name = parts[1]
        if _MODULE_SLUG.fullmatch(name) and name not in modules:
            modules.append(name)
    return tuple(modules)


def _git_discovery_output(*args: str) -> str | None:
    """Run one Git discovery query, decoding paths with surrogateescape."""
    try:
        output = _git_refs.git_bytes(*args, error_cls=CheckFastError)
    except CheckFastError, OSError, subprocess.SubprocessError:
        return None
    return os.fsdecode(output)


def _current_branch() -> str | None:
    output = _git_discovery_output("symbolic-ref", "--quiet", "--short", "HEAD")
    if output is None:
        return None
    return output.strip() or None


def _main_worktree_branch() -> str | None:
    """Return the first worktree's checked-out branch, or None."""
    output = _git_discovery_output("worktree", "list", "--porcelain")
    if output is None:
        return None
    first_block = output.strip().split("\n\n", 1)[0]
    prefix = "branch refs/heads/"
    for line in first_block.splitlines():
        if line.startswith(prefix):
            return line[len(prefix) :]
    return None


def _select_base_ref(explicit: str | None) -> str | None:
    """Resolve the range base; None means the caller must fail open."""
    try:
        base = _git_refs.select_base_ref(
            explicit,
            env_var="CHECK_FAST_BASE_REF",
            error_cls=CheckFastError,
            fallback=None,
        )
    except CheckFastError, ValueError:
        return None
    if base is not None:
        return base
    current = _current_branch()
    main_branch = _main_worktree_branch()
    if main_branch and main_branch != current:
        return main_branch
    for candidate in ("origin/main", "main"):
        try:
            _git_refs.resolve_commit(candidate, CheckFastError)
        except CheckFastError:
            continue
        return candidate
    return None


def collect_changes(explicit_base: str | None = None) -> ChangeSet:
    """Collect changed paths; any Git failure becomes a fail-open reason."""
    if _current_branch() is None:
        return ChangeSet((), None, None, "detached HEAD or no Git repository")

    base_ref: str | None = explicit_base
    try:
        base_ref = _select_base_ref(explicit_base)
        if base_ref is None:
            return ChangeSet(
                (),
                None,
                None,
                "no base branch could be identified; set CHECK_FAST_BASE_REF",
            )
        base = _git_refs.resolve_commit(base_ref, CheckFastError)
        head = _git_refs.resolve_commit("HEAD", CheckFastError)
        merge_base = _git_refs.range_base(base, head, CheckFastError)
        paths = (
            *_git_refs.range_paths(merge_base, head, CheckFastError),
            *_git_refs.working_tree_paths(CheckFastError),
        )
    except (CheckFastError, OSError, subprocess.SubprocessError, ValueError) as exc:
        return ChangeSet((), base_ref, None, str(exc))
    unique = tuple(dict.fromkeys(path for path in paths if path))
    return ChangeSet(unique, base_ref, merge_base, None)


def _section_order(packages: tuple[workspace_packages.Package, ...]) -> tuple[str, ...]:
    return (*dict.fromkeys(package.section for package in packages), MODULES_SECTION)


def _ordered_sections(
    sections: tuple[str, ...], packages: tuple[workspace_packages.Package, ...]
) -> tuple[str, ...]:
    return tuple(section for section in _section_order(packages) if section in sections)


def _candidate_gates(gates: list[dict[str, Any]]) -> tuple[dict[str, Any], ...]:
    """Return the gates that declare a local execution context and a Make target."""
    return tuple(
        gate
        for gate in gates
        if isinstance(gate.get("bindings"), dict)
        and isinstance(gate["bindings"].get("make_target"), str)
        and LOCAL_CONTEXTS.intersection(gate.get("required_contexts") or ())
    )


def plan_selection(
    changes: ChangeSet,
    packages: tuple[workspace_packages.Package, ...],
    candidates: tuple[dict[str, Any], ...],
) -> Plan:
    """Build the section and gate selection for one change set."""
    all_sections = _section_order(packages)
    all_targets = tuple(gate["bindings"]["make_target"] for gate in candidates)

    if changes.fail_open_reason is not None:
        return Plan(all_sections, all_targets, (), True, changes.fail_open_reason)

    sections, _docs, unplaced = classify_paths(changes.paths, packages)
    full_paths = tuple(sorted(set(changes.paths) & FULL_SET_PATHS))
    if full_paths or unplaced:
        if full_paths:
            reason = f"shared gate path changed: {', '.join(full_paths)}"
        else:
            reason = f"unplaced path(s): {', '.join(sorted(unplaced))}"
        return Plan(all_sections, all_targets, (), True, reason)

    if not changes.paths:
        return Plan(
            (),
            (),
            tuple((target, "no changed paths") for target in all_targets),
            False,
            "no changed paths",
        )

    selected: list[str] = []
    skipped: list[tuple[str, str]] = []
    for gate in candidates:
        target = gate["bindings"]["make_target"]
        patterns = gate.get("trigger_inputs") or []
        if patterns and any(
            fnmatch.fnmatchcase(path, pattern) for path in changes.paths for pattern in patterns
        ):
            selected.append(target)
        else:
            reason = (
                "no trigger_inputs declared"
                if not patterns
                else "no changed path matches its trigger_inputs"
            )
            skipped.append((target, reason))
    return Plan(
        _ordered_sections(sections, packages),
        tuple(selected),
        tuple(skipped),
        False,
        "changed-path selection",
    )


def _explicit_sections(
    value: str | tuple[str, ...] | None,
) -> tuple[str, ...] | None:
    """Normalize an explicit sections value; ``None`` means detect instead."""
    if value is None:
        return None
    tokens = value.split() if isinstance(value, str) else tuple(value)
    sections = tuple("modules" if token == "module" else token for token in tokens if token)
    return sections or None


def _explicit_task_plan(
    sections_override: tuple[str, ...] | None,
    module_override: str | None,
    packages: tuple[workspace_packages.Package, ...],
    candidates: tuple[dict[str, Any], ...],
) -> TaskPlan:
    """Build the explicit selection, refusing unknown section names."""
    if sections_override is not None:
        unknown = [
            section for section in sections_override if section not in _section_order(packages)
        ]
        if unknown:
            raise ValueError(f"unknown section(s): {', '.join(unknown)}")
    unit_sections = tuple(
        section
        for section in _ordered_sections(sections_override or (), packages)
        if section in UNIT_SECTIONS
    )
    if module_override is not None:
        modules: tuple[str, ...] = (module_override,)
    elif sections_override and MODULES_SECTION in sections_override:
        # `SECTIONS=modules` without `MODULE=` is the all-modules scope.
        modules = ("",)
    else:
        modules = ()
    if not unit_sections and not modules:
        raise ValueError(
            "explicit selection selects no suites; name core/cli/ui and/or MODULE=<name>"
        )
    skipped = tuple(
        (str(gate["bindings"]["make_target"]), "explicit selection replaces detection")
        for gate in candidates
    )
    return TaskPlan(
        unit_sections, modules, None, None, (), skipped, "explicit SECTIONS/MODULE selection"
    )


def plan_task_selection(
    changes: ChangeSet,
    packages: tuple[workspace_packages.Package, ...],
    candidates: tuple[dict[str, Any], ...],
    *,
    explicit_sections: str | tuple[str, ...] | None = None,
    explicit_module: str | None = None,
) -> TaskPlan:
    """
    Build the task-depth selection, reusing :func:`plan_selection`.

    Explicit values replace detection; full-set and gate-trigger changes
    fall back to ``make check`` (plain or scoped respectively).
    """
    sections_override = _explicit_sections(explicit_sections)
    # Validate exactly as given: padded names must not become valid.
    module_override = explicit_module if explicit_module else None
    if module_override is not None and not _MODULE_SLUG.fullmatch(module_override):
        # Refuse non-slug selectors here so they can never be dispatched
        # or saved into a retry record as command text.
        raise ValueError(f"invalid module name: {module_override!r}")
    if sections_override is not None or module_override is not None:
        return _explicit_task_plan(sections_override, module_override, packages, candidates)

    base = plan_selection(changes, packages, candidates)
    modules = _detect_modules(changes.paths)
    unit_sections: tuple[str, ...] = ()
    check_sections: tuple[str, ...] | None = None
    check_module: str | None = None
    reason = base.reason
    if base.full_set:
        check_sections = ()
    elif base.selected_gates:
        check_sections = base.sections
        check_module = modules[0] if len(modules) == 1 else None
        reason = f"gate trigger_inputs matched: {', '.join(base.selected_gates)}"
    else:
        unit_sections = tuple(s for s in base.sections if s in UNIT_SECTIONS)
        if not unit_sections and not modules and base.sections:
            # Non-doc work with no task-depth suite: full check, not an
            # empty success.  Docs-only changes have no sections (no-op).
            check_sections = ()
            reason = f"no task-depth suite for section(s): {', '.join(base.sections)}"
    return TaskPlan(
        unit_sections,
        modules,
        check_sections,
        check_module,
        base.selected_gates,
        base.skipped_gates,
        reason,
    )


def _display_path(path: str) -> str:
    """Make a filesystem path printable even when it carries surrogate escapes."""
    return path.encode("utf-8", "backslashreplace").decode("utf-8")


def print_plan(changes: ChangeSet, plan: Plan, *, limit: int = 20) -> None:
    """Print the selected paths, sections and gates, plus every skipped gate."""
    print("make check-fast — change-aware inner-loop check")
    if changes.fail_open_reason is not None:
        print(f"⚠ full set: {_display_path(changes.fail_open_reason)}")
    else:
        base = _display_path(changes.base_ref or "<unresolved>")
        merge = (changes.merge_base or "")[:12]
        print(f"Base ref: {base} (merge base {merge})")
        print(f"Changed paths: {len(changes.paths)}")
        for path in changes.paths[:limit]:
            print(f"  {_display_path(path)}")
        if len(changes.paths) > limit:
            print(f"  … {len(changes.paths) - limit} more")
    if plan.full_set:
        print(f"Selection: full set — {_display_path(plan.reason)}")
    print("Sections: " + (", ".join(plan.sections) if plan.sections else "none"))
    print("Gates: " + (", ".join(plan.selected_gates) if plan.selected_gates else "none"))
    for target, reason in plan.skipped_gates:
        print(f"  skip {target}: {reason}")
    sys.stdout.flush()


def print_task_plan(changes: ChangeSet, plan: TaskPlan, *, limit: int = 20) -> None:
    """Print the task-depth selection and every skipped gate."""
    print("make check-task — task-depth check")
    if changes.fail_open_reason is not None:
        print(f"⚠ full set: {_display_path(changes.fail_open_reason)}")
    else:
        base = _display_path(changes.base_ref or "<unresolved>")
        merge = (changes.merge_base or "")[:12]
        print(f"Base ref: {base} (merge base {merge})")
        print(f"Changed paths: {len(changes.paths)}")
        for path in changes.paths[:limit]:
            print(f"  {_display_path(path)}")
        if len(changes.paths) > limit:
            print(f"  … {len(changes.paths) - limit} more")
    if plan.check_sections is None:
        print("Unit sections: " + (", ".join(plan.unit_sections) if plan.unit_sections else "none"))
    elif plan.check_sections:
        scoped = f"SECTIONS={' '.join(plan.check_sections)}"
        if plan.check_module:
            scoped += f" MODULE={plan.check_module}"
        print(f"Check: make check QUIET=1 {scoped} — {_display_path(plan.reason)}")
    else:
        print(f"Check: make check QUIET=1 — {_display_path(plan.reason)}")
    print(
        "Modules: "
        + (", ".join(module or "all" for module in plan.modules) if plan.modules else "none")
    )
    if plan.check_sections is not None:
        # `make check` dispatches the gates itself; no skip list here.
        print(f"Gates: dispatched by make check — {_display_path(plan.reason)}")
    else:
        print("Gates: " + (", ".join(plan.selected_gates) if plan.selected_gates else "none"))
        for target, reason in plan.skipped_gates:
            print(f"  skip {target}: {reason}")
    sys.stdout.flush()


def _run(
    command: list[str],
    *,
    environment: dict[str, str] | None = None,
    capture: bool = False,
) -> int:
    """Run one command; capture successful quiet output and replay failures."""
    if not capture:
        try:
            return subprocess.run(command, env=environment, check=False).returncode
        except OSError as exc:
            print(f"ERROR: [CHECK_FAST] cannot run {command[0]}: {exc}", file=sys.stderr)
            return 2
    with tempfile.TemporaryFile() as log:
        try:
            result = subprocess.run(
                command,
                env=environment,
                check=False,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        except OSError as exc:
            print(f"ERROR: [CHECK_FAST] cannot run {command[0]}: {exc}", file=sys.stderr)
            return 2
        if result.returncode != 0:
            log.seek(0)
            sys.stderr.write(log.read().decode("utf-8", "replace"))
        return result.returncode


def _merge_status(status: int, result: int) -> int:
    """Keep a nonzero lane result; a signal or usage error is a hard failure."""
    if result == 0:
        return status
    if result < 0 or result == 2:
        return 2
    return max(status, 1)


def run_plan(plan: Plan, *, make: str, quiet: str) -> int:
    """Run the planned sections and gates; return 0 only when all pass."""
    status = 0
    if plan.selected_gates:
        environment = os.environ.copy()
        environment["MAKE"] = make
        environment["QUIET"] = quiet
        status = _merge_status(
            status,
            _run([str(RUN_CHECK_GATES), *plan.selected_gates], environment=environment),
        )
    else:
        print("No repository gates selected.")

    if plan.sections:
        make_args = [make, "lint", "typecheck", f"SECTIONS={' '.join(plan.sections)}"]
        if quiet:
            make_args.append(f"QUIET={quiet}")
        status = _merge_status(status, _run(make_args, capture=bool(quiet)))
        unit_sections = [section for section in plan.sections if section in UNIT_SECTIONS]
        if unit_sections:
            unit_args = [make, "test-unit", f"SECTIONS={' '.join(unit_sections)}"]
            if quiet:
                unit_args.append(f"QUIET={quiet}")
            status = _merge_status(status, _run(unit_args, capture=bool(quiet)))
    else:
        print("No lint/typecheck/unit sections selected.")

    print(
        "Note: make check-fast does not replace `make check`; it may skip a gate "
        "whose inputs did not change."
    )
    return status


def _is_dry_run() -> bool:
    """Detect an outer ``make -n`` so the planner itself does not mutate."""
    flags = f"{os.environ.get('MAKEFLAGS', '')} {os.environ.get('MFLAGS', '')}".split()
    # Only the pre-`--` option segment counts, not assignment payloads.
    options = flags[: flags.index("--")] if "--" in flags else flags
    if "--dry-run" in options:
        return True
    for token in options:
        if "=" in token:
            continue
        for char in token.lstrip("-"):
            if char == "n":
                return True
            if char in "fIjloEWDU":
                break  # rest of this token is that option's argument
    return False


def _clear_module_failure_caches(modules: tuple[str, ...]) -> None:
    """Drop the selected modules' stale failure caches before they run."""
    for module in modules:
        cache = REPO_ROOT / MODULES_ROOT / module / ".pytest_cache" / "v" / "cache" / "lastfailed"
        try:
            cache.unlink(missing_ok=True)
        except OSError:
            pass


# Caller scoping variables a task child must never inherit, neutralized as
# explicit empty assignments so they override environment and MAKEFLAGS.
_CHILD_NEUTRAL_ARGS = ("K=", "ARGS=", "SECTION=", "ONLY=", "FROM=", "UNIT_COVERAGE_REPORT_ONLY=")


def _neutral_args(*, include_module: bool) -> list[str]:
    args = list(_CHILD_NEUTRAL_ARGS)
    if include_module:
        args.append("MODULE=")
    return args


def _record_task_failures(
    stage: str,
    started: float,
    failed_sections: tuple[str, ...] = (),
    failed_modules: tuple[str, ...] = (),
    *,
    always_fallback: bool = False,
) -> None:
    """Record one task run's failures as a single stage record."""
    temp_files: list[Path] = []

    def name_file(names: tuple[str, ...]) -> Path:
        handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False)
        path = Path(handle.name)
        temp_files.append(path)
        with handle:
            handle.write("".join(f"{name}\n" for name in names))
        return path

    try:
        args = [
            sys.executable,
            str(REPO_ROOT / "scripts" / "record_failures.py"),
            "record",
            "--stage",
            stage,
        ]
        if failed_sections:
            args += ["--failed-sections-file", str(name_file(failed_sections))]
        if failed_modules:
            args += ["--failed-modules-file", str(name_file(failed_modules))]
        if always_fallback:
            args.append("--always-fallback")
        args += ["--since", str(started)]
        subprocess.run(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        pass
    finally:
        for temp_file in temp_files:
            temp_file.unlink(missing_ok=True)


def _run_integration_modules(
    plan: TaskPlan,
    make: str,
    quiet: str,
    run: Callable[..., int],
) -> None:
    """Run every planned module suite and record their failures once."""
    # Bounded to this phase so earlier caches cannot attribute here.
    integration_started = time.time()
    named_modules = tuple(module for module in plan.modules if module)
    # Several named modules: disable the wildcard reset, clear up front.
    multi_named = len(plan.modules) > 1 and len(named_modules) == len(plan.modules)
    if multi_named and not _is_dry_run():
        _clear_module_failure_caches(named_modules)
    failed_modules: list[str] = []
    all_modules_failed = False
    for module in plan.modules:
        integration_args = [make, "test-integration", f"MODULE={module}"]
        if quiet:
            integration_args.append(f"QUIET={quiet}")
        integration_args.extend(_neutral_args(include_module=False))
        if multi_named:
            integration_args.append("RESET_FAILURE_CACHES=:")
        environment = os.environ.copy()
        environment["_QS_RETRY"] = "1"
        if run(integration_args, environment=environment) != 0:
            if module:
                failed_modules.append(module)
            else:
                all_modules_failed = True
    if all_modules_failed:
        _record_task_failures("integration", integration_started, always_fallback=True)
    elif failed_modules:
        _record_task_failures(
            "integration", integration_started, failed_modules=tuple(failed_modules)
        )


def run_task_plan(plan: TaskPlan, *, make: str, quiet: str) -> int:
    """Run the task-depth selection; return 0 only when every command passes."""
    status = 0
    ran = False
    started = time.time()
    dry_run = _is_dry_run()

    def run(args: list[str], *, environment: dict[str, str] | None = None) -> int:
        nonlocal status, ran
        ran = True
        if dry_run:
            # Display without spawning: nested makes run inline recipes.
            print(shlex.join(args))
            return 0
        result = _run(args, environment=environment, capture=bool(quiet))
        status = _merge_status(status, result)
        return result

    if plan.check_sections is not None:
        check_args = [make, "check", "QUIET=1"]
        if plan.check_sections:
            check_args.append(f"SECTIONS={' '.join(plan.check_sections)}")
        if plan.check_module:
            check_args.append(f"MODULE={plan.check_module}")
        check_args.extend(_neutral_args(include_module=plan.check_module is None))
        run(check_args)
    else:
        # One invocation per section, so every suite is attempted even when
        # an earlier one fails; recording is coalesced below.
        failed_sections: list[str] = []
        for section in plan.unit_sections:
            unit_args = [make, "test-unit", f"SECTIONS={section}"]
            if quiet:
                unit_args.append(f"QUIET={quiet}")
            unit_args.extend(_neutral_args(include_module=True))
            environment = os.environ.copy()
            environment["_QS_RETRY"] = "1"
            if run(unit_args, environment=environment) != 0:
                failed_sections.append(section)
        if failed_sections:
            _record_task_failures("unit", started, tuple(failed_sections))
    _run_integration_modules(plan, make, quiet, run)
    if not ran:
        print("No unit or integration sections selected.")
    return status


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument(
        "--base-ref",
        default=None,
        help=(
            "range base (default: CHECK_FAST_BASE_REF, the GitHub event, "
            "GITHUB_BASE_REF, the main worktree's branch, or origin/main/main)"
        ),
    )
    parser.add_argument(
        "--task",
        action="store_true",
        help="task-depth selection (make check-task) instead of the inner-loop selection",
    )
    parser.add_argument(
        "--sections",
        default=None,
        help="explicit sections for --task; replaces detection",
    )
    parser.add_argument(
        "--module",
        default=None,
        help="explicit module for --task; replaces detection",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        gates = _parse_registry(args.registry)
        packages = workspace_packages.load_packages(args.registry)
        candidates = _candidate_gates(gates)
    except (ValueError, OSError) as exc:
        print(f"ERROR: [CHECK_FAST] {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # pragma: no cover - last-resort fail-closed guard
        print(f"ERROR: [CHECK_FAST] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    changes = collect_changes(args.base_ref)
    if args.task:
        try:
            task_plan = plan_task_selection(
                changes,
                packages,
                candidates,
                explicit_sections=args.sections,
                explicit_module=args.module,
            )
        except ValueError as exc:
            print(f"ERROR: [CHECK_TASK] {exc}", file=sys.stderr)
            return 2
        print_task_plan(changes, task_plan)
        return run_task_plan(
            task_plan,
            make=os.environ.get("MAKE", "make"),
            quiet=os.environ.get("QUIET", ""),
        )
    plan = plan_selection(changes, packages, candidates)
    print_plan(changes, plan)
    return run_plan(
        plan,
        make=os.environ.get("MAKE", "make"),
        quiet=os.environ.get("QUIET", ""),
    )


if __name__ == "__main__":
    raise SystemExit(main())
