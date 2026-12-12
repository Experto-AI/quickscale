#!/usr/bin/env python3
"""
Hard-fail AST lint gate for the three privatized org-context primitives.

Scans ``quickscale_modules/*/src/`` (excluding orgs itself) for imports of
the three underscored primitives (``_tenant_context``,
``_set_current_org_for_context``, ``_set_db_current_org_id``) and their
compatibility aliases (``tenant_context``, ``set_current_org_for_context``,
``set_db_current_org_id``) from ``quickscale_modules_orgs.current_org``.

Two module-object forms are rejected as well: the re-export
``from quickscale_modules_orgs import current_org`` (the import itself is a
violation), and every attribute use of a privatized primitive through a bound
``current_org`` module object — ``import quickscale_modules_orgs.current_org``
or ``import quickscale_modules_orgs`` followed by
``<binding>.current_org._tenant_context``.  A re-export that names no
primitive still defeats the import-only check, so the form is refused rather
than resolved.

This gate **fails CI** (exit 1) when any violation is found.  All the earlier org-context migrations
migrations are complete — any new direct external import of a privatized
primitive will hard-fail.

``org_scope`` and all other ``current_org`` symbols are exempt — they are
the permanent public API.

Exit codes:
    0 — no violations found
    1 — one or more violations detected (hard-fail)
    2 — a configuration or filesystem error
"""

from __future__ import annotations

import ast
import os
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

REPO_ROOT_ENV: str = "REPO_ROOT"
_DEFAULT_REPO_ROOT: Path = Path(os.environ.get(REPO_ROOT_ENV, os.getcwd())).resolve()

MODULES_DIR_RELATIVE: Path = Path("quickscale_modules")
CORE_DIR_RELATIVE: Path = Path("quickscale_core")

# The three privatized primitives (private underscored names + compat aliases).
# These are the symbols the gate warns on.  All other symbols from
# quickscale_modules_orgs.current_org (notably org_scope) are exempt.
PRIVATIZED_PRIMITIVES: frozenset[str] = frozenset(
    {
        # Private underscored names (direct use)
        "_tenant_context",
        "_set_current_org_for_context",
        "_set_db_current_org_id",
        # Compatibility aliases (old public names, kept for the earlier org-context migrations)
        "tenant_context",
        "set_current_org_for_context",
        "set_db_current_org_id",
    }
)

# Module names that are exempt from the lint gate.
# The orgs module itself may use these primitives internally.
EXEMPT_MODULES: frozenset[str] = frozenset({"orgs"})


# ---------------------------------------------------------------------------
# AST visitor: collect imports of the privatized primitives
# ---------------------------------------------------------------------------


class _OrgContextPrimitivesVisitor(ast.NodeVisitor):
    """Collect imports and attribute uses of the privatized org-context primitives."""

    def __init__(self) -> None:
        super().__init__()
        # List of (lineno, description) for each flagged import or attribute use
        self.violations: list[tuple[int, str]] = []
        # Local names bound to the ``quickscale_modules_orgs.current_org`` module.
        self.current_org_modules: set[str] = set()
        # Local names bound to the ``quickscale_modules_orgs`` package.
        self.orgs_packages: set[str] = set()

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name == "quickscale_modules_orgs.current_org":
                # A module-object binding cannot be judged at the import line;
                # ``visit_Attribute`` flags every privatized primitive reached
                # through this name.  ``import a.b`` binds ``a`` unless it is
                # aliased.
                if alias.asname:
                    self.current_org_modules.add(alias.asname)
                else:
                    self.orgs_packages.add("quickscale_modules_orgs")
                continue
            if alias.name == "quickscale_modules_orgs":
                self.orgs_packages.add(alias.asname or "quickscale_modules_orgs")
                continue
            if alias.name.startswith("quickscale_modules_orgs.current_org."):
                suffix = alias.name.removeprefix("quickscale_modules_orgs.current_org.")
                if suffix in PRIVATIZED_PRIMITIVES:
                    self.violations.append((node.lineno, alias.name))

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module is None:
            return
        if node.module == "quickscale_modules_orgs":
            # The re-export form hides the module object behind a plain name, so
            # the import itself is refused even when only an exempt symbol is
            # named later.
            for alias in node.names:
                if alias.name == "current_org":
                    self.violations.append((node.lineno, f"from {node.module} import {alias.name}"))
            return
        if node.module != "quickscale_modules_orgs.current_org":
            return

        for alias in node.names:
            name = alias.name
            if name in PRIVATIZED_PRIMITIVES:
                self.violations.append((node.lineno, f"from {node.module} import {name}"))

    def visit_Attribute(self, node: ast.Attribute) -> None:
        """Flag a privatized primitive reached through a bound module object."""
        if node.attr in PRIVATIZED_PRIMITIVES:
            if isinstance(node.value, ast.Name) and node.value.id in self.current_org_modules:
                self.violations.append((node.lineno, f"{node.value.id}.{node.attr}"))
            elif (
                isinstance(node.value, ast.Attribute)
                and node.value.attr == "current_org"
                and isinstance(node.value.value, ast.Name)
                and node.value.value.id in self.orgs_packages
            ):
                base = node.value.value.id
                self.violations.append((node.lineno, f"{base}.current_org.{node.attr}"))
        self.generic_visit(node)


def _check_module_source(source_dir: Path) -> dict[Path, list[tuple[int, str]]]:
    """
    Scan *source_dir* for imports of the privatized org-context primitives.

    Returns a mapping from file path to list of ``(lineno, import_statement)``
    tuples for every flagged import found.
    """
    results: dict[Path, list[tuple[int, str]]] = {}
    for py_file in sorted(source_dir.rglob("*.py")):
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
        except SyntaxError:
            # Skip files with syntax errors (unlikely in a healthy repo)
            continue
        visitor = _OrgContextPrimitivesVisitor()
        visitor.visit(tree)
        if visitor.violations:
            results[py_file] = visitor.violations
    return results


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    """Run the org-context primitives lint gate; exit 0 on clean, 1 on violations."""
    if argv is None:
        argv = sys.argv[1:]

    repo_root = _DEFAULT_REPO_ROOT
    if argv:
        repo_root = Path(argv[0]).resolve()

    modules_root = (repo_root / MODULES_DIR_RELATIVE).resolve()
    core_src_root = (repo_root / CORE_DIR_RELATIVE / "src").resolve()

    if not modules_root.is_dir():
        print(f"ERROR: Modules directory not found: {modules_root}", file=sys.stderr)
        return 2

    all_violations: list[tuple[str, Path, int, str]] = []

    # ---- Scan quickscale_modules/*/src/ -----------------------------------
    for mod_dir in sorted(modules_root.iterdir()):
        if not mod_dir.is_dir():
            continue

        mod_name = mod_dir.name

        # Skip exempt modules (orgs uses its own primitives internally)
        if mod_name in EXEMPT_MODULES:
            continue

        src_dir = mod_dir / "src"
        if not src_dir.is_dir():
            continue

        violations_by_file = _check_module_source(src_dir)

        if not violations_by_file:
            continue

        _header_printed = False
        for py_file, violations in sorted(violations_by_file.items()):
            rel_path = py_file.relative_to(src_dir)
            for lineno, import_stmt in violations:
                if not _header_printed:
                    print(f"[{mod_name}] Direct use of privatized org-context primitive(s):")
                    _header_printed = True
                print(f"  {rel_path}:{lineno}  {import_stmt}")
                all_violations.append((mod_name, rel_path, lineno, import_stmt))

    # ---- Scan quickscale_core/src/ as well ----------------
    # The core package owns the social managed-view generator and other
    # repo-owned emitters.  Scanning here catches any future direct Python-level
    # imports of the privatized primitives from core code.  Template-string
    # usages inside generated-file renderers are not AST-detectable; those
    # must be resolved by migrating the generator to emit org_scope instead
    # (done in an earlier org-context follow-up).
    if core_src_root.is_dir():
        core_violations = _check_module_source(core_src_root)
        if core_violations:
            _header_printed = False
            for py_file, violations in sorted(core_violations.items()):
                rel_path = py_file.relative_to(core_src_root)
                for lineno, import_stmt in violations:
                    if not _header_printed:
                        print(
                            "[quickscale_core] Direct use of privatized org-context primitive(s):"
                        )
                        _header_printed = True
                    print(f"  {rel_path}:{lineno}  {import_stmt}")
                    all_violations.append(("quickscale_core", rel_path, lineno, import_stmt))

    total = len(all_violations)
    if total == 0:
        print(
            "No direct external use of privatized org-context primitives found — "
            "all module imports respect the org-context primitives gate hard-fail gate."
        )
    else:
        print(
            f"\n❌ {total} direct use(s) of privatized org-context primitive(s) found "
            f"(hard-fail after the org-context primitives gate).\n"
            f"All earlier org-context migrations are complete — any new direct external import\n"
            f"of a privatized primitive now fails CI.\n"
            f"Primitives flagged: {', '.join(sorted(PRIVATIZED_PRIMITIVES))}\n"
            f"Exempt modules: {', '.join(sorted(EXEMPT_MODULES))}\n"
            f"`org_scope` and other public symbols are never flagged."
        )

    # Hard-fail after the org-context primitives gate: exit 1 when violations exist, 0 on clean
    return 1 if total > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
