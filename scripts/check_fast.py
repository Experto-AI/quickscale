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
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import subprocess
import sys
import tempfile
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
    plan = plan_selection(changes, packages, candidates)
    print_plan(changes, plan)
    return run_plan(
        plan,
        make=os.environ.get("MAKE", "make"),
        quiet=os.environ.get("QUIET", ""),
    )


if __name__ == "__main__":
    raise SystemExit(main())
