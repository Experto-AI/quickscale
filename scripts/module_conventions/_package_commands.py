"""
Rule 17's management-command mechanics.

Implementation detail of :mod:`scripts.module_conventions.rules_package`; that
module re-exports every public name defined here, so existing import paths
keep working.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator, Mapping

from scripts.module_conventions._misc_checks import (
    _base_origin,
    _base_origins,
    _import_bindings,
)
from scripts.module_conventions.core import (
    _call_func_name,
    _keyword,
)

CONFIRM_COMMAND_KEYWORDS = ("purge", "restore")


def _command_flags(tree: ast.Module) -> dict[str, ast.Call]:
    """Map each ``add_argument`` option string to the call declaring it."""
    flags: dict[str, ast.Call] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_func_name(node) == "add_argument":
            for argument in node.args:
                if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                    flags.setdefault(argument.value, node)
    return flags


def _literal_strings(node: ast.expr | None) -> set[str]:
    """Return the string members of a literal list, tuple, or set."""
    if not isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return set()
    return {
        element.value
        for element in node.elts
        if isinstance(element, ast.Constant) and isinstance(element.value, str)
    }


def _constant_string(node: ast.expr | None) -> str | None:
    """Return a string literal's value, or None for anything else."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


#: Rule 17: the operation words that mark a command as one that deletes,
#: anonymizes, or overwrites data.  Destructiveness is keyed on the operation
#: a command calls, never on the command's own name: a command named
#: ``..._reset`` or ``..._wipe`` is refused when its code performs a
#: destructive operation, and a name-keyword command whose code performs none
#: is not.  The first word of the operation's name carries the verb —
#: ``delete_expired`` deletes, while ``select_for_update`` and ``bulk_update``
#: do not — so a synonym this list does not name stays open-world, the
#: detector's recorded boundary.  An operation resolved from a computed name
#: (the backups DR bridge's ``ADAPTER_FUNCTIONS.get(function_name)``) names no
#: operation at its call site, so the detector treats it as destructive by
#: construction instead of letting it escape the duty.  ``save`` and
#: ``update`` are the repository's overwrite verbs; a create-only command
#: that persists through a bare ``save()`` is over-refused, the fail-closed
#: direction.
DESTRUCTIVE_OPERATION_WORDS = (
    "anonymize",
    "delete",
    "overwrite",
    "promote",
    "prune",
    "purge",
    "reset",
    "restore",
    "save",
    "sync_media",
    "truncate",
    "update",
    "wipe",
)

#: Rule 17: the one scheduled-off refusal.  A command whose ``--trigger``
#: option exists calls this core helper before any other work, so the refusal
#: reads the same everywhere and no command module spells its own.
SCHEDULED_REFUSAL_HELPER = "require_scheduled_module_enabled"

#: Rule 17: the module that owns the one command base class and the one
#: expected-failure exception.  Both are matched by their resolved import
#: origin, so a same-named object from anywhere else — or an unimported name —
#: is a different object and is refused; an alias import of Django's own
#: passes.
DJANGO_COMMAND_MODULE = "django.core.management.base"

#: Rule 17: the one command base class.  A command module's ``Command`` class
#: subclasses Django's ``BaseCommand``; another base — or no ``Command`` class
#: at all — is refused.
COMMAND_BASE_NAME = "BaseCommand"

#: Rule 17: the one expected-failure exception.  A command reports a failure
#: by raising Django's ``CommandError``; raising anything else from a command
#: module is refused, the statically checkable reading of the clause.
COMMAND_ERROR_NAME = "CommandError"

#: Rule 17: a transaction opened in a public command module.  Database work
#: runs in ``transaction.atomic()`` in a service or command-support module,
#: never in the command module itself — read-only scopes included — so the
#: whole public file is scanned and any use of Django's ``atomic``/``Atomic``
#: (by import origin, aliases included) is refused wherever it hides,
#: helper functions, bare decorator references and attribute aliases
#: included.  A delegated scope imported from a sibling support module
#: opens its transaction outside the scanned file and stays accepted.  An
#: ``atomic`` use whose origin cannot be resolved is refused too, the
#: fail-closed direction ``_raise_findings`` takes; a same-named use
#: resolved to another module is a different object and stays accepted.
#: A computed receiver the resolver cannot name (``getattr``-, subscript-
#: or call-result-shaped) escapes the scan, the recorded boundary.
ATOMIC_NAMES = frozenset({"atomic", "Atomic"})
DJANGO_ATOMIC_ORIGINS = frozenset(
    {
        ("django.db.transaction", "atomic"),
        ("django.db.transaction", "Atomic"),
        ("django.db", "atomic"),
        ("django.db", "Atomic"),
    }
)

#: Rule 17: the one organization-selector spelling.  A command that selects a
#: single organization declares ``--organization-id`` and validates the value
#: as a UUID; any other ``--org``/``--organization`` spelling of that selector
#: — ``--organization``, ``--org``, or a slug selector such as
#: ``--organization-slug`` — is refused.  A bare ``--slug`` serves a
#: non-destructive preflight lookup only: a command that offers one also
#: declares ``--organization-id``, and an invocation passes either the selector
#: or the slug, never both (orgs' shape).  The ban is a spelling list, so a
#: synonym it does not name stays open-world.
ORGANIZATION_SELECTOR_FLAG = "--organization-id"


def _banned_organization_selector(flag: str) -> bool:
    """Return True when a declared flag is a refused organization-selector spelling."""
    if flag == ORGANIZATION_SELECTOR_FLAG:
        return False
    normalized = flag.lstrip("-").replace("_", "-")
    stem = "organization" if normalized.startswith("organization") else "org"
    return normalized == stem or normalized.startswith(f"{stem}-")


def _flag_findings(module_name: str, command: str, flags: dict[str, ast.Call]) -> list[str]:
    """Return the rule 17 findings for a command's declared flags."""
    violations: list[str] = []
    if "--format" in flags:
        violations.append(
            f"rule 17: {module_name}: {command} spells machine output --format; use --json"
        )
    if "--scheduled" in flags:
        violations.append(
            f"rule 17: {module_name}: {command} keeps the retired "
            "--scheduled alias; use --trigger scheduled"
        )
    trigger = flags.get("--trigger")
    if trigger is not None:
        choices = _literal_strings(_keyword(trigger, "choices"))
        if "manual" not in choices or "scheduled" not in choices:
            violations.append(
                f"rule 17: {module_name}: {command} --trigger must offer manual and scheduled"
            )
        if (
            _keyword(trigger, "default") is None
            or _constant_string(_keyword(trigger, "default")) != "manual"
        ):
            violations.append(f"rule 17: {module_name}: {command} --trigger must default to manual")
    action = command.removeprefix(f"quickscale_{module_name}_").removeprefix(f"qs_{module_name}_")
    # Reconciliation operates on the replay marker, not on tenant/database data.
    if (
        (module_name, action) != ("orgs", "reconcile_restore")
        and any(word in action.split("_") for word in CONFIRM_COMMAND_KEYWORDS)
        and "--confirm" not in flags
    ):
        violations.append(f"rule 17: {module_name}: {command} deletes data and takes no --confirm")
    for flag in sorted(flags):
        if _banned_organization_selector(flag):
            violations.append(
                f"rule 17: {module_name}: {command} spells an organization selector "
                f"{flag}; use --organization-id <uuid>"
            )
    if "--slug" in flags and ORGANIZATION_SELECTOR_FLAG not in flags:
        violations.append(
            f"rule 17: {module_name}: {command} offers --slug without "
            f"{ORGANIZATION_SELECTOR_FLAG}; a slug lookup is non-destructive preflight"
        )
    return violations


def _refuses_scheduled_runs(tree: ast.Module) -> bool:
    """Return whether a command calls the one scheduled-off refusal helper."""
    return any(
        isinstance(node, ast.Call) and _call_func_name(node) == SCHEDULED_REFUSAL_HELPER
        for node in ast.walk(tree)
    )


def _call_findings(module_name: str, command: str, tree: ast.Module) -> list[str]:
    """Return the print() and sys.exit() findings in a command's body."""
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_func_name(node) == "print":
            violations.append(f"rule 17: {module_name}: {command} calls print()")
        if (
            isinstance(node, ast.Call)
            and _call_func_name(node) == "exit"
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "sys"
        ):
            violations.append(f"rule 17: {module_name}: {command} calls sys.exit()")
    return violations


def _command_base_findings(
    module_name: str,
    command: str,
    tree: ast.Module,
    bindings: Mapping[str, tuple[str, str | None, bool]],
) -> list[str]:
    """Return rule 17's BaseCommand findings for one command module."""
    classes = [
        node for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and node.name == "Command"
    ]
    if not classes:
        return [
            f"rule 17: {module_name}: {command} defines no Command class; "
            "a command subclasses BaseCommand"
        ]
    if any(
        module_path == DJANGO_COMMAND_MODULE and name == COMMAND_BASE_NAME
        for node in classes
        for module_path, name in _base_origins(node, bindings)
    ):
        return []
    return [f"rule 17: {module_name}: {command} class Command does not subclass BaseCommand"]


def _raise_findings(
    module_name: str,
    command: str,
    tree: ast.Module,
    bindings: Mapping[str, tuple[str, str | None, bool]],
) -> list[str]:
    """
    Return rule 17's CommandError findings for one command module.

    A bare ``raise`` re-raises and stays accepted; every other raise must
    resolve to Django's ``CommandError`` by import origin, aliases included.
    Any other raise is refused — a caught exception re-raised by name and an
    internal raise later translated to ``CommandError`` included, because the
    clause is enforced syntactically.
    """
    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Raise) or node.exc is None:
            continue
        expression = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
        module_path, name = _base_origin(expression, bindings)
        if module_path == DJANGO_COMMAND_MODULE and name == COMMAND_ERROR_NAME:
            continue
        violations.append(
            f"rule 17: {module_name}: {command} raises "
            f"{name or 'an unresolved exception'}; commands report failures "
            f"through {DJANGO_COMMAND_MODULE}.{COMMAND_ERROR_NAME}"
        )
    return violations


def _is_atomic_open(
    node: ast.expr,
    bindings: Mapping[str, tuple[str, str | None, bool]],
) -> bool:
    """Return whether *node* resolves to Django's atomic object or no origin."""
    module_path, name = _base_origin(node, bindings)
    if name not in ATOMIC_NAMES:
        return False
    return (module_path, name) in DJANGO_ATOMIC_ORIGINS or module_path is None


def _atomic_aliases(
    tree: ast.Module,
    bindings: Mapping[str, tuple[str, str | None, bool]],
) -> set[str]:
    """Return local names bound to the atomic object in *tree*."""
    aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            value, targets = node.value, node.targets
        elif isinstance(node, ast.AnnAssign):
            value, targets = node.value, [node.target]
        else:
            continue
        if value is None or not _is_atomic_open(value, bindings):
            continue
        aliases.update(target.id for target in targets if isinstance(target, ast.Name))
    return aliases


def _atomic_candidate(
    node: ast.AST,
    call_funcs: set[int],
    aliases: set[str],
) -> ast.expr | None:
    """Return the atomic-use candidate *node* carries, or ``None``."""
    if isinstance(node, ast.Call):
        candidate = node.func
        if isinstance(candidate, ast.Name) and candidate.id in aliases:
            return None
        return candidate
    if (
        isinstance(node, (ast.Attribute, ast.Name))
        and isinstance(node.ctx, ast.Load)
        and id(node) not in call_funcs
        and not (isinstance(node, ast.Name) and node.id in aliases)
    ):
        return node
    return None


def _atomic_findings(
    module_name: str,
    command: str,
    tree: ast.Module,
    bindings: Mapping[str, tuple[str, str | None, bool]],
) -> list[str]:
    """
    Return rule 17's transaction-ownership findings for one command module.

    The whole public file is scanned, helpers included: any use of
    Django's ``atomic``/``Atomic`` by resolved import origin — a call, a
    bare decorator reference or an attribute alias — or a use whose
    origin cannot be resolved is refused.  A use resolved to another
    module's same-named object stays accepted, and a delegated scope
    carries no ``atomic`` use in this file at all.
    """
    violations: list[str] = []
    call_funcs = {id(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    # A local alias bound to the atomic object is reported once, at the
    # assignment; later uses of that alias are not separate findings.
    aliases = _atomic_aliases(tree, bindings)

    for node in ast.walk(tree):
        candidate = _atomic_candidate(node, call_funcs, aliases)
        if candidate is not None and _is_atomic_open(candidate, bindings):
            violations.append(
                f"rule 17: {module_name}: {command} opens transaction.atomic() "
                "in the command module; move it to a service or command-support module"
            )
    return violations


#: Rule 17: a call whose operation is selected at runtime.  The detector
#: cannot name the operation, so it is treated as destructive by construction
#: (fail-closed): ``ADAPTER_FUNCTIONS[operation](...)`` and
#: ``func = ADAPTER_FUNCTIONS.get(operation); func(...)`` both carry it.
COMPUTED_OPERATION_MARKER = "<computed>"


def _is_adapter_mapping(node: ast.expr) -> bool:
    """Return True when *node* names the DR adapter registry."""
    if isinstance(node, ast.Name):
        return node.id == "ADAPTER_FUNCTIONS" or node.id.endswith("_ADAPTER_FUNCTIONS")
    if isinstance(node, ast.Attribute):
        return node.attr == "ADAPTER_FUNCTIONS"
    return False


def _registry_key(func: ast.Subscript) -> str:
    """Return a literal registry key, or the computed-operation marker."""
    if isinstance(func.slice, ast.Constant) and isinstance(func.slice.value, str):
        return func.slice.value
    return COMPUTED_OPERATION_MARKER


def _mapping_get_key(node: ast.Call) -> str | None:
    """
    Return the operation ``MAPPING.get(...)`` selects, or None.

    Only the adapter registry's ``.get`` is resolved; a literal key names its
    operation, while a computed key carries the computed-operation marker.
    ``None`` means the call is not an adapter-registry lookup.
    """
    func = node.func
    if not (isinstance(func, ast.Attribute) and func.attr == "get"):
        return None
    if not _is_adapter_mapping(func.value):
        return None
    argument = node.args[0] if node.args else None
    if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
        return argument.value
    return COMPUTED_OPERATION_MARKER


def _callee_operation_name(node: ast.Call) -> str:
    """
    Return the operation name a call invokes, or an empty string.

    A call through the adapter registry names its operation in the registry
    key — ``ADAPTER_FUNCTIONS["prune_backups"](...)`` — so the key is the
    operation name rather than the mapping's uninformative attribute.  A key
    selected at runtime carries :data:`COMPUTED_OPERATION_MARKER`.
    """
    func = node.func
    if isinstance(func, ast.Subscript):
        key = _registry_key(func)
        if key == COMPUTED_OPERATION_MARKER and not _is_adapter_mapping(func.value):
            return ""
        return key
    if isinstance(func, ast.Call):
        key = _mapping_get_key(func)
        return key or ""
    return _call_func_name(node)


def _registry_bindings(tree: ast.Module) -> dict[str, str]:
    """Map local names assigned from an adapter-registry lookup to its operation."""
    bindings: dict[str, str] = {}
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        ):
            continue
        value = node.value
        if isinstance(value, ast.Call):
            key = _mapping_get_key(value)
            if key is not None:
                bindings[node.targets[0].id] = key
        elif isinstance(value, ast.Subscript) and _is_adapter_mapping(value.value):
            bindings[node.targets[0].id] = _registry_key(value)
    return bindings


def _is_destructive_operation(name: str) -> bool:
    """Return True when an operation name is destructive or computed."""
    if name == COMPUTED_OPERATION_MARKER:
        return True
    normalized = name.strip().lower().lstrip("_")
    return any(
        normalized == word or normalized.startswith(f"{word}_")
        for word in DESTRUCTIVE_OPERATION_WORDS
    )


def _destructive_call(node: ast.AST, bindings: Mapping[str, str]) -> bool:
    """Recognize existing destructive operations, including computed dispatch."""
    if not isinstance(node, ast.Call):
        return False
    if isinstance(node.func, ast.Name) and node.func.id in bindings:
        return _is_destructive_operation(bindings[node.func.id])
    return _is_destructive_operation(_callee_operation_name(node))


def _write_flag(flag: str) -> bool:
    """Recognize explicit write selectors independently of the callee's spelling."""
    name = flag.removeprefix("--").replace("-", "_")
    return flag.startswith("--") and (
        _is_destructive_operation(name) or name in {"apply", "clear", "execute", "write"}
    )


def _default_false_options(flags: Mapping[str, ast.Call]) -> set[str]:
    """Return explicit write-switch destinations that are off without the flag."""
    return {
        _constant_string(_keyword(call, "dest")) or flag[2:].replace("-", "_")
        for flag, call in flags.items()
        if _write_flag(flag)
        and _constant_string(_keyword(call, "action")) == "store_true"
        and (
            (default := _keyword(call, "default")) is None
            or isinstance(default, ast.Constant)
            and default.value is False
        )
    }


def _off_switch(node: ast.AST, options: str, destinations: set[str], aliases: set[str]) -> bool:
    """Recognize a false-by-default option lookup or its simple boolean alias."""
    if isinstance(node, ast.Name):
        return node.id in aliases
    if isinstance(node, ast.Subscript):
        return (
            isinstance(node.value, ast.Name)
            and node.value.id == options
            and _constant_string(node.slice) in destinations
        )
    if not isinstance(node, ast.Call):
        return False
    if (
        isinstance(node.func, ast.Name)
        and node.func.id == "bool"
        and len(node.args) == 1
        and not node.keywords
    ):
        return _off_switch(node.args[0], options, destinations, aliases)
    return (
        isinstance(node.func, ast.Attribute)
        and node.func.attr == "get"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == options
        and bool(node.args)
        and _constant_string(node.args[0]) in destinations
        and not node.keywords
    )


def _default_branch(stmt: ast.If, is_off: Callable[[ast.AST], bool]) -> list[ast.stmt] | None:
    """Return the selected arm of a supported default write guard, if known."""
    test = stmt.test
    if is_off(test) or (
        isinstance(test, ast.BoolOp)
        and isinstance(test.op, ast.And)
        and any(is_off(part) for part in test.values)
    ):
        return stmt.orelse
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not) and is_off(test.operand):
        return stmt.body
    return None


def _default_nodes(node: ast.AST, is_off: Callable[[ast.AST], bool]) -> Iterator[ast.AST]:
    """Walk the handler without branches requiring an enabled write flag."""
    yield node
    if isinstance(node, ast.If):
        yield from _default_nodes(node.test, is_off)
        branch = _default_branch(node, is_off)
        children = [*node.body, *node.orelse] if branch is None else branch
    else:
        children = list(ast.iter_child_nodes(node))
    for child in children:
        yield from _default_nodes(child, is_off)


def _stdout_write(node: ast.AST) -> bool:
    """Recognize the command's output channel, not a generic ``write`` call."""
    return isinstance(node, ast.Call) and ast.unparse(node.func) == "self.stdout.write"


def _definite_default_statements(
    statements: list[ast.stmt], is_off: Callable[[ast.AST], bool]
) -> Iterator[ast.stmt]:
    """Flatten only branches with a known default decision."""
    for stmt in statements:
        yield stmt
        if isinstance(stmt, ast.If):
            branch = _default_branch(stmt, is_off)
            if branch is not None:
                yield from _definite_default_statements(branch, is_off)


def _reports_successfully(statements: Iterator[ast.stmt], reports: set[str]) -> bool:
    """Require reporting before any known terminal exit, and reject a known raise."""
    reported = False
    for stmt in statements:
        if isinstance(stmt, ast.Raise):
            return False
        if isinstance(stmt, ast.Return):
            break
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            reported |= _stdout_write(stmt.value) or ast.unparse(stmt.value.func) in reports
    return reported


def _command_methods(tree: ast.Module) -> dict[str, ast.FunctionDef]:
    """Return the management command's methods by name."""
    return {
        stmt.name: stmt
        for cls in tree.body
        if isinstance(cls, ast.ClassDef) and cls.name == "Command"
        for stmt in cls.body
        if isinstance(stmt, ast.FunctionDef)
    }


def _preview_aliases(
    handle: ast.FunctionDef,
    aliases: set[str],
    is_off: Callable[[ast.AST], bool],
) -> None:
    """Collect simple boolean aliases of a false-by-default write switch."""
    for stmt in handle.body:
        if not isinstance(stmt, ast.Assign) or not is_off(stmt.value):
            continue
        aliases.update(
            target.id
            for target in stmt.targets
            if isinstance(target, ast.Name)
            and sum(
                isinstance(node, ast.Name)
                and isinstance(node.ctx, ast.Store)
                and node.id == target.id
                for node in ast.walk(handle)
            )
            == 1
        )


def _definite_stdout(method: ast.FunctionDef) -> bool:
    """Return whether a report helper writes before any known terminal exit."""
    for stmt in method.body:
        if isinstance(stmt, ast.Expr) and _stdout_write(stmt.value):
            return True
        if isinstance(stmt, (ast.Return, ast.Raise)):
            return False
        if isinstance(stmt, ast.If) and any(
            isinstance(node, (ast.Return, ast.Raise)) for node in ast.walk(stmt)
        ):
            return False
    return False


def _report_endpoints(methods: Mapping[str, ast.FunctionDef]) -> set[str]:
    """Return named report helpers that definitely write output."""
    return {
        f"self.{name}"
        for name, method in methods.items()
        if name != "handle" and _definite_stdout(method)
    }


def _has_default_preview(tree: ast.Module, destinations: set[str], writes: set[ast.AST]) -> bool:
    """
    Recognize a default report and no visible default write in a command handler.

    The bounded scan handles direct guards and false option forwarding to an
    equally named service keyword. Service semantics and report content are
    review requirements; the scanner does not execute either path.
    """
    methods = _command_methods(tree)
    handle = methods.get("handle")
    if not destinations or handle is None or handle.args.kwarg is None:
        return False
    options = handle.args.kwarg.arg
    aliases: set[str] = set()

    def is_off(node: ast.AST) -> bool:
        return _off_switch(node, options, destinations, aliases)

    _preview_aliases(handle, aliases, is_off)
    reports = _report_endpoints(methods)
    guarded = writes & set(ast.walk(handle))
    default = list(_default_nodes(handle, is_off))
    if writes - guarded or writes.intersection(default):
        return False
    forwarded = any(
        isinstance(node, ast.keyword) and node.arg in destinations and is_off(node.value)
        for node in default
    )
    return bool(forwarded or guarded) and _reports_successfully(
        _definite_default_statements(handle.body, is_off), reports
    )


def _command_findings(module_name: str, command: str, tree: ast.Module) -> list[str]:
    """
    Return one management command's rule 17 findings, in report order.

    Both declared write selectors and known destructive calls trigger the duty.
    """
    bindings = _import_bindings(tree)
    flags = _command_flags(tree)
    violations = _command_base_findings(module_name, command, tree, bindings)
    violations.extend(_flag_findings(module_name, command, flags))
    if "--trigger" in flags and not _refuses_scheduled_runs(tree):
        violations.append(
            f"rule 17: {module_name}: {command} --trigger must refuse scheduled "
            f"runs through {SCHEDULED_REFUSAL_HELPER}"
        )
    violations.extend(_call_findings(module_name, command, tree))
    violations.extend(_raise_findings(module_name, command, tree, bindings))
    violations.extend(_atomic_findings(module_name, command, tree, bindings))
    if "--dry-run" in flags:
        return violations
    registry = _registry_bindings(tree)
    writes = {node for node in ast.walk(tree) if _destructive_call(node, registry)}
    computed = any(
        isinstance(node, ast.Call)
        and (
            _callee_operation_name(node) == COMPUTED_OPERATION_MARKER
            or isinstance(node.func, ast.Name)
            and registry.get(node.func.id) == COMPUTED_OPERATION_MARKER
        )
        for node in writes
    )
    if computed or (
        (any(map(_write_flag, flags)) or writes)
        and not _has_default_preview(tree, _default_false_options(flags), writes)
    ):
        violations.append(f"rule 17: {module_name}: destructive {command} takes no --dry-run")
    return violations
