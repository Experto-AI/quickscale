"""Auto-discovering guard-pairing check over the DR engine's connection callers.

The coherence finding ``dr-backup-connection-guard-pairing`` requires every
production caller to resolve the privileged connection through the one guarded
entry point instead of choosing its own guards.  This check walks the real
``dr_engine`` package, so a new call site is discovered rather than listed, and
it rejects the pre-fix restore form as a control.
"""

from __future__ import annotations

import ast
from pathlib import Path

_DR_ENGINE_DIRECTORY = (
    Path(__file__).resolve().parents[1] / "src" / "quickscale_core" / "dr_engine"
)
_CONNECTION_MODULE = _DR_ENGINE_DIRECTORY / "_connection.py"
_BARE_RESOLVER = "_resolve_backup_connection"
_GUARDED_RESOLVER = "resolve_guarded_backup_connection"
_CREDENTIAL_SCOPE_GUARD = "_require_maintenance_scope"
_IDENTITY_GUARD = "_ensure_backup_connection_matches_default_database"
_PRIVILEGE_GUARD = "_ensure_backup_connection_is_privileged"


def _call_name(node: ast.AST) -> str | None:
    """Return the final name of a called function, ignoring its module prefix."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _resolver_findings(source: str) -> list[str]:
    """Return every resolver call that bypasses the guarded entry point."""
    findings: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        name = _call_name(node.func)
        if name == _BARE_RESOLVER:
            findings.append(f"line {node.lineno}: bare resolver call")
        elif name == _GUARDED_RESOLVER and not any(
            keyword.arg == "operation" for keyword in node.keywords
        ):
            findings.append(f"line {node.lineno}: guarded resolver without operation")
    return findings


def _guarded_operations(source: str) -> set[str]:
    """Return the literal operations every guarded call in *source* declares."""
    operations: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        if _call_name(node.func) != _GUARDED_RESOLVER:
            continue
        for keyword in node.keywords:
            if keyword.arg == "operation" and isinstance(keyword.value, ast.Constant):
                operations.add(str(keyword.value.value))
    return operations


def test_dr_engine_resolves_only_through_the_guarded_entry_point() -> None:
    """Every production caller uses the entry point that applies both guards."""
    findings: list[str] = []
    operations: set[str] = set()
    for source_path in sorted(_DR_ENGINE_DIRECTORY.glob("*.py")):
        if source_path == _CONNECTION_MODULE:
            continue
        source = source_path.read_text(encoding="utf-8")
        findings.extend(
            f"{source_path.name}: {finding}" for finding in _resolver_findings(source)
        )
        operations |= _guarded_operations(source)

    assert findings == []
    assert {"capture", "restore"} <= operations


def test_guard_definition_applies_every_guard() -> None:
    """The entry point calls the credential-scope, identity and privilege guards."""
    tree = ast.parse(_CONNECTION_MODULE.read_text(encoding="utf-8"))
    guard = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == _GUARDED_RESOLVER
    )
    calls = [node for node in ast.walk(guard) if isinstance(node, ast.Call)]
    called_names = {_call_name(node.func) for node in calls}

    assert _CREDENTIAL_SCOPE_GUARD in called_names
    assert _IDENTITY_GUARD in called_names
    assert _PRIVILEGE_GUARD in called_names

    scope_line = next(
        node.lineno
        for node in calls
        if _call_name(node.func) == _CREDENTIAL_SCOPE_GUARD
    )
    resolver_line = next(
        node.lineno for node in calls if _call_name(node.func) == _BARE_RESOLVER
    )
    assert scope_line < resolver_line


def test_guard_rejects_the_pre_fix_restore_form() -> None:
    """The old restore call, which applied only the privilege guard, is refused."""
    source = """
def _execute_restore_for_resolved_source(default_connection_settings):
    backup_connection = _connection._resolve_backup_connection(
        default_connection_settings
    )
"""

    assert _resolver_findings(source) == ["line 3: bare resolver call"]


def test_guard_accepts_capture_and_dry_run_restore_forms() -> None:
    """The guarded entry point is accepted, including a dry-run restore."""
    source = """
def capture(default_settings):
    return _connection.resolve_guarded_backup_connection(
        default_settings,
        operation="capture",
    )


def restore(default_settings, dry_run):
    return _connection.resolve_guarded_backup_connection(
        default_settings,
        operation="restore",
        verify_role=not dry_run,
    )
"""

    assert _resolver_findings(source) == []
    assert _guarded_operations(source) == {"capture", "restore"}
