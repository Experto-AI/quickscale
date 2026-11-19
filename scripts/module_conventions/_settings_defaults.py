"""
Rule 3's option-default and conditional-fallback mechanics.

Implementation detail of :mod:`scripts.module_conventions.rules_settings`;
that module owns rule 3's orchestration and re-exports the reads module's
names.  This sibling owns the manifest-default clauses: a default constant, a
function default, an ``or`` fallback, and a None-guarded conditional fallback
that repeats an option's declared default are all second homes.

**Covered forms.**

- A ``*DEFAULT*`` constant, a function default, or an ``or`` fallback whose
  literal repeats one of the module manifest's declared defaults.
- A ``x if configured is not None else <literal>`` fallback (either guard
  polarity) whose configured branch reads the matching option from a receiver
  annotated with the module's snapshot class, a receiver bound from a getter
  the module's ``_settings.py`` defines, or the option's declared Django
  setting through a real ``django.conf`` import.

**Known limits.**  Provenance is resolved per file and per simple binding, not
by a full lexical scope table.  A parameter or local that shadows an imported
``settings`` name or a snapshot getter is still attributed to the import it
shadows (a false positive), and a receiver rebound after a ``for`` or
comprehension target keeps its snapshot attribution.  A comprehension target
also suppresses attribution in the enclosing scope (a conservative false
negative).  No module in the repository uses these shapes at the audit and
delivery basis, and Rule 3's requirement names none of them; if a real case
appears, replace this walk with a ``symtable``-backed scope resolver rather
than adding another spelling to the matcher.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Mapping

from scripts.module_conventions.core import (
    Module,
    _attribute_chain,
    _body_nodes,
    _bound_names,
    _parse,
)


def _django_settings_bindings(tree: ast.Module) -> tuple[set[str], set[tuple[str, ...]]]:
    """
    Return names actually bound to Django settings by an import in *tree*.

    The shared ``_settings_bindings`` helper starts from the bare name
    ``settings`` so the established read scan stays lenient; the new coercion
    and conditional-default clauses need a real import as provenance, so they
    use this strict map instead.
    """
    names: set[str] = set()
    modules: set[tuple[str, ...]] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "django.conf":
            for alias in node.names:
                if alias.name == "settings":
                    names.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module == "django":
            for alias in node.names:
                if alias.name == "conf":
                    modules.add((alias.asname or alias.name,))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "django.conf":
                    modules.add((alias.asname,) if alias.asname else ("django", "conf"))
    return names, modules


def _strict_settings_receiver(
    node: ast.expr, names: set[str], modules: set[tuple[str, ...]]
) -> bool:
    """Return whether *node* is a real Django settings import receiver."""
    if isinstance(node, ast.Name):
        return node.id in names
    if isinstance(node, ast.Attribute) and node.attr == "settings":
        chain = _attribute_chain(node.value)
        return chain is not None and chain in modules
    return False


_DEFAULT_NAME = re.compile(r"(?i)default")

#: Scalar defaults, the values a code literal can repeat.  ``bool``/``int``
#: compare by exact type first so ``True`` does not match ``1``.
_SCALAR_DEFAULT_TYPES = (str, int, float, bool)

#: Marker for a node that is not a literal value this scan can compare.
_NOT_LITERAL = object()


def _literal_value(node: ast.AST) -> object:
    """Return a literal node's value, or :data:`_NOT_LITERAL`."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        values = []
        for element in node.elts:
            value = _literal_value(element)
            if value is _NOT_LITERAL:
                return _NOT_LITERAL
            values.append(value)
        return values
    return _NOT_LITERAL


def _option_defaults(module: Module) -> dict[str, object]:
    """Return every manifest option's declared default value."""
    defaults: dict[str, object] = {}
    config = module.manifest.get("config")
    if isinstance(config, Mapping):
        for kind in ("mutable", "immutable"):
            options = config.get(kind)
            if not isinstance(options, Mapping):
                continue
            for key, option in options.items():
                if not isinstance(key, str) or not isinstance(option, Mapping):
                    continue
                if "default" in option:
                    defaults[key] = option["default"]
    return defaults


def _matching_option_keys(value: object, defaults: Mapping[str, object]) -> list[str]:
    """Return the option keys whose declared default *value* repeats."""
    if isinstance(value, list):
        return [
            key
            for key, default in defaults.items()
            if isinstance(default, list) and value == default
        ]
    if not isinstance(value, _SCALAR_DEFAULT_TYPES):
        return []
    if isinstance(value, str) and not value:
        # A blank string is a common neutral, not an identifying default.
        return []
    return [
        key
        for key, default in defaults.items()
        if type(value) is type(default) and value == default
    ]


def _constant_default_violations(
    module: Module, rel: str, tree: ast.Module, defaults: Mapping[str, object]
) -> list[str]:
    """Rule 3: a ``*DEFAULT*`` constant repeats a manifest default."""
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
        else:
            continue
        value = _literal_value(node.value)
        if value is _NOT_LITERAL:
            continue
        for target in targets:
            if not isinstance(target, ast.Name) or not _DEFAULT_NAME.search(target.id):
                continue
            for key in _matching_option_keys(value, defaults):
                violations.append(
                    f"rule 3: {module.name}: {rel}:{node.lineno} defines default "
                    f"constant {target.id!r} for option {key!r}"
                )
    return violations


def _literal_default_violations(
    module: Module, rel: str, tree: ast.Module, defaults: Mapping[str, object]
) -> list[str]:
    """Rule 3: a function default or ``or`` fallback repeats a string default."""
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            arguments = node.args
            for default in [*arguments.defaults, *arguments.kw_defaults]:
                if not isinstance(default, ast.Constant) or not isinstance(default.value, str):
                    continue
                for key in _matching_option_keys(default.value, defaults):
                    violations.append(
                        f"rule 3: {module.name}: {rel}:{default.lineno} writes a "
                        f"code default for option {key!r}"
                    )
        elif isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
            for operand in node.values[1:]:
                if not isinstance(operand, ast.Constant) or not isinstance(operand.value, str):
                    continue
                for key in _matching_option_keys(operand.value, defaults):
                    violations.append(
                        f"rule 3: {module.name}: {rel}:{operand.lineno} writes a "
                        f"code default for option {key!r}"
                    )
    return violations


def _expression_chain(node: ast.expr) -> tuple[str | None, list[str]]:
    """Return an expression's base name and its attribute names, outermost first."""
    attributes: list[str] = []
    while isinstance(node, ast.Attribute):
        attributes.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        return node.id, attributes
    return None, attributes


def _same_value(left: ast.expr, branch: ast.expr) -> bool:
    """
    Return whether *left* names the holder *branch* reads from.

    The comparison walks names and attribute chains iteratively, so a deeply
    nested expression cannot exhaust the recursion limit.  A base name names
    every attribute read from it, and a shorter attribute chain names a prefix
    of a longer one.
    """
    left_base, left_attributes = _expression_chain(left)
    branch_base, branch_attributes = _expression_chain(branch)
    if left_base is None or branch_base is None or left_base != branch_base:
        return False
    if not left_attributes:
        return True
    return branch_attributes[-len(left_attributes) :] == left_attributes


def _conditional_default_branches(
    test: ast.expr, body: ast.expr, orelse: ast.expr
) -> tuple[ast.expr, ast.expr] | None:
    """
    Return the fallback literal and configured branch of a None guard.

    The guard is ``x.field if x is not None else <fallback>`` or the mirrored
    ``<fallback> if x is None else x.field``; the polarity selects which branch
    is the fallback, so a literal on the presence branch is not a code default.
    """
    if not isinstance(test, ast.Compare) or len(test.ops) != 1:
        return None
    if len(test.comparators) != 1:
        return None
    comparator = test.comparators[0]
    if not isinstance(comparator, ast.Constant) or comparator.value is not None:
        return None
    if isinstance(test.ops[0], ast.IsNot):
        configured, fallback = body, orelse
    elif isinstance(test.ops[0], ast.Is):
        configured, fallback = orelse, body
    else:
        return None
    if not _same_value(test.left, configured):
        return None
    return fallback, configured


def _option_setting_map(module: Module) -> dict[str, str]:
    """Return each option key that declares a ``django_setting`` to its name."""
    settings_by_option: dict[str, str] = {}
    config = module.manifest.get("config")
    if isinstance(config, Mapping):
        for kind in ("mutable", "immutable"):
            options = config.get(kind)
            if not isinstance(options, Mapping):
                continue
            for key, option in options.items():
                if not isinstance(key, str) or not isinstance(option, Mapping):
                    continue
                setting = option.get("django_setting")
                if isinstance(setting, str):
                    settings_by_option[key] = setting
    return settings_by_option


def _snapshot_type_names(module: Module) -> set[str]:
    """Return the module's settings-snapshot class names (rule 42)."""
    names: set[str] = set()
    for rel, text in module.files.items():
        if not rel.endswith(".py") or rel.startswith("migrations/"):
            continue
        for node in ast.walk(_parse(text)):
            if not isinstance(node, ast.ClassDef):
                continue
            if node.name.endswith("SettingsSnapshot") or any(
                isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                and item.name == "from_settings"
                for item in node.body
            ):
                names.add(node.name)
    return names


def _snapshot_getter_names(module: Module) -> set[str]:
    """Return the getter names the module's private ``_settings.py`` defines."""
    source = module.files.get("_settings.py")
    if source is None:
        return set()
    return {
        node.name
        for node in ast.walk(_parse(source))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _snapshot_receivers(
    scope: ast.AST,
    snapshot_names: set[str],
    snapshot_getters: set[str],
) -> set[str]:
    """
    Return names *scope* binds to a settings snapshot.

    A parameter or annotated assignment whose annotation names a snapshot
    class is evidence the receiver reads configuration; so is a name bound
    from a getter the module's own ``_settings.py`` defines.  A plain local
    name, or a same-named method on an unrelated object, offers no such
    evidence.
    """
    receivers: set[str] = set()
    if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
        arguments = [
            *scope.args.posonlyargs,
            *scope.args.args,
            *scope.args.kwonlyargs,
        ]
        if scope.args.vararg is not None:
            arguments.append(scope.args.vararg)
        if scope.args.kwarg is not None:
            arguments.append(scope.args.kwarg)
        for argument in arguments:
            if argument.annotation is None:
                continue
            if _annotation_names(argument.annotation) & snapshot_names:
                receivers.add(argument.arg)
    body = scope.body if hasattr(scope, "body") else []
    for node in _body_nodes(body):
        if isinstance(node, ast.Assign):
            targets = node.targets
            value = node.value
            annotation = None
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
            value = node.value
            annotation = node.annotation
        else:
            continue
        if annotation is not None and _annotation_names(annotation) & snapshot_names:
            for target in targets:
                receivers |= _bound_names(target)
            continue
        if not isinstance(value, ast.Call) or not isinstance(value.func, ast.Name):
            continue
        if value.func.id not in snapshot_getters:
            continue
        for target in targets:
            receivers |= _bound_names(target)
    return receivers


def _annotation_names(annotation: ast.expr) -> set[str]:
    """Return the names an annotation expression mentions."""
    return {node.id for node in ast.walk(annotation) if isinstance(node, ast.Name)}


def _branch_reads_option(
    branch: ast.expr,
    option: str,
    settings_by_option: Mapping[str, str],
    names: set[str],
    modules: set[tuple[str, ...]],
    snapshot_receivers: set[str],
) -> bool:
    """
    Return whether *branch* names the configured value of *option*.

    A snapshot attribute carries the option key (``runtime_settings.cdn_url``)
    only when the receiver is a settings snapshot; a direct settings read
    carries the option's ``django_setting`` name.  A same-named attribute on an
    unrelated receiver is not evidence of this option's value.
    """
    if not isinstance(branch, ast.Attribute):
        return False
    if (
        branch.attr == option
        and isinstance(branch.value, ast.Name)
        and branch.value.id in snapshot_receivers
    ):
        return True
    setting = settings_by_option.get(option)
    return (
        setting is not None
        and branch.attr == setting
        and _strict_settings_receiver(branch.value, names, modules)
    )


def _conditional_default_violations(
    module: Module,
    rel: str,
    tree: ast.Module,
    defaults: Mapping[str, object],
    settings_by_option: Mapping[str, str],
    snapshot_names: set[str],
    snapshot_getters: set[str],
) -> list[str]:
    """
    Rule 3: a conditional fallback never repeats a manifest default.

    ``x if configured is not None else "list"`` gives the option's declared
    default a second home and reports a value the project never configured
    (coherence ``settings-reader-coercion-defaults``).  The configured branch
    must read that option from a settings snapshot or a declared Django
    setting; an unrelated receiver that happens to fall back to the same
    literal is not a copy of this option's default.
    """
    violations: list[str] = []
    names, modules = _django_settings_bindings(tree)
    scopes: list[ast.AST] = [tree]
    scopes.extend(
        node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    )
    for scope in scopes:
        body = scope.body if hasattr(scope, "body") else []
        snapshot_receivers = _snapshot_receivers(scope, snapshot_names, snapshot_getters)
        for node in _body_nodes(body):
            if not isinstance(node, ast.IfExp):
                continue
            pair = _conditional_default_branches(node.test, node.body, node.orelse)
            if pair is None:
                continue
            literal, branch = pair
            keys = _matching_option_keys(_literal_value(literal), defaults)
            if not keys:
                continue
            for key in keys:
                if not _branch_reads_option(
                    branch,
                    key,
                    settings_by_option,
                    names,
                    modules,
                    snapshot_receivers,
                ):
                    continue
                violations.append(
                    f"rule 3: {module.name}: {rel}:{literal.lineno} writes a "
                    f"code default for option {key!r}"
                )
    return violations


def _duplicated_default_violations(module: Module) -> list[str]:
    """Rule 3: the manifest is the only home of an option's default value."""
    defaults = _option_defaults(module)
    if not defaults:
        return []
    settings_by_option = _option_setting_map(module)
    snapshot_names = _snapshot_type_names(module)
    snapshot_getters = _snapshot_getter_names(module)
    violations: list[str] = []
    for rel, text in module.files.items():
        if not rel.endswith(".py") or rel.startswith("migrations/"):
            continue
        tree = _parse(text)
        violations.extend(_constant_default_violations(module, rel, tree, defaults))
        violations.extend(_literal_default_violations(module, rel, tree, defaults))
        violations.extend(
            _conditional_default_violations(
                module,
                rel,
                tree,
                defaults,
                settings_by_option,
                snapshot_names,
                snapshot_getters,
            )
        )
    return violations
