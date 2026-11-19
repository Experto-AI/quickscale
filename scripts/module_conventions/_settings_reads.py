"""
Rule 3's settings-read mechanics.

Implementation detail of :mod:`scripts.module_conventions.rules_settings`;
that module owns rule 3's orchestration and re-exports this module's names.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping

from scripts.module_conventions._settings_defaults import (
    _django_settings_bindings,
    _strict_settings_receiver,
)
from scripts.module_conventions.core import (
    Module,
    _body_nodes,
    _bound_names,
    _is_settings_receiver,
    _parse,
    _setting_name_module,
    _settings_attribute_reads,
    _settings_bindings,
    accepted_prefix,
    module_setting_prefixes,
)


def _option_settings(module: Module) -> set[str]:
    """Rule 3: the setting names the manifest's options declare."""
    settings: set[str] = set()
    config = module.manifest.get("config")
    if isinstance(config, Mapping):
        for kind in ("mutable", "immutable"):
            options = config.get(kind)
            if not isinstance(options, Mapping):
                continue
            for option in options.values():
                if not isinstance(option, Mapping):
                    continue
                setting = option.get("django_setting")
                if isinstance(setting, str):
                    settings.add(setting)
    return settings


def _manifest_declared_settings(module: Module) -> set[str]:
    """
    Rule 3: the settings the manifest declares for the module's runtime.

    An option's ``django_setting``; for an ``_env_var`` option also the
    ``_ENV_VAR`` projection core renders for it (the name minus its
    ``_ENV_VAR`` suffix); and every ``derivation.derived_settings``
    ``setting_key`` the manifest declares (SA263 — a computed setting such as
    analytics' ``QS_ANALYTICS_POSTHOG_HOST_OVERRIDE`` is manifest-owned
    runtime surface, not an undeclared read).
    """
    declared = _option_settings(module)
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
                if (
                    isinstance(setting, str)
                    and key.endswith("_env_var")
                    and setting.endswith("_ENV_VAR")
                ):
                    declared.add(setting[: -len("_ENV_VAR")])
    derivation = module.manifest.get("derivation")
    if isinstance(derivation, Mapping):
        bodies = [derivation]
        option_derivations = derivation.get("option_derivations")
        if isinstance(option_derivations, Mapping):
            bodies.extend(body for body in option_derivations.values() if isinstance(body, Mapping))
        for body in bodies:
            derived = body.get("derived_settings")
            if not isinstance(derived, list):
                continue
            for entry in derived:
                if isinstance(entry, Mapping) and isinstance(entry.get("setting_key"), str):
                    declared.add(entry["setting_key"])
    return declared


def _declared_settings(module: Module) -> set[str]:
    """
    Rule 3: manifest-declared settings plus the adapter's literal wiring.

    A setting a module's own ``adapter.py`` names (its post-hook, as analytics
    and billing project their secrets) is module-declared wiring too.
    """
    declared = _manifest_declared_settings(module)
    adapter = module.files.get("adapter.py")
    if adapter is not None:
        prefixes = module_setting_prefixes(module.name)
        for node in ast.walk(_parse(adapter)):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and accepted_prefix(node.value, prefixes) is not None
            ):
                declared.add(node.value)
    return declared


def _module_level_targets(statements: list[ast.stmt]) -> set[str]:
    """Return names assigned or imported at a settings module's top level."""
    names: set[str] = set()
    for node in statements:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
        for target in targets:
            names |= _bound_names(target)
        for alias in getattr(node, "names", []) or []:
            if isinstance(alias, ast.alias):
                names.add(alias.asname or alias.name.split(".")[0])
        for field in ("body", "orelse", "finalbody"):
            block = getattr(node, field, None)
            if isinstance(block, list):
                names |= _module_level_targets(block)
        for handler in getattr(node, "handlers", []) or []:
            names |= _module_level_targets(handler.body)
    return names


def _tests_settings_violations(module: Module) -> list[str]:
    """Rule 3: the module's ``tests/settings.py`` defines every option's setting."""
    tests_settings = module.tests.get("settings.py")
    if tests_settings is None:
        return []
    defined = _module_level_targets(_parse(tests_settings).body)
    violations: list[str] = []
    for setting in sorted(_option_settings(module)):
        if setting not in defined:
            violations.append(f"rule 3: {module.name}: tests/settings.py does not define {setting}")
    return violations


def _read_violations(module: Module, declared: set[str]) -> list[str]:
    """Rule 3: module code reads only declared settings, and never through getattr()."""
    violations: list[str] = []
    for rel, text in module.files.items():
        if not rel.endswith(".py") or rel.startswith("migrations/"):
            continue
        tree = _parse(text)
        names, modules = _settings_bindings(tree)
        for name, lineno in _settings_attribute_reads(tree):
            owner = _setting_name_module(name)
            if owner is not None and owner != module.name:
                violations.append(f"rule 3: {module.name}: {rel}:{lineno} reads {owner}'s {name}")
            elif name not in declared:
                violations.append(f"rule 3: {module.name}: {rel}:{lineno} reads undeclared {name}")
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if not isinstance(node.func, ast.Name) or node.func.id != "getattr":
                continue
            if node.args and _is_settings_receiver(node.args[0], names, modules):
                violations.append(
                    f"rule 3: {module.name}: {rel}:{node.lineno} reads settings through getattr()"
                )
        violations.extend(_coercion_violations(module, rel, tree, declared))
    return violations


def _assignment_binding(
    node: ast.AST,
) -> tuple[list[ast.expr], ast.expr] | None:
    """Return a simple assignment's targets and value, if the node is one."""
    if isinstance(node, ast.Assign):
        return node.targets, node.value
    if isinstance(node, ast.AnnAssign) and node.value is not None:
        return [node.target], node.value
    return None


def _declared_binding_value(
    value: ast.expr,
    declared: set[str],
    names: set[str],
    modules: set[tuple[str, ...]],
) -> tuple[str, str] | None:
    """Classify one binding value as a declared read or an alias reference."""
    if (
        isinstance(value, ast.Attribute)
        and value.attr in declared
        and _strict_settings_receiver(value.value, names, modules)
    ):
        return ("setting", value.attr)
    if isinstance(value, ast.Name):
        return ("alias", value.id)
    return None


def _other_binding_targets(node: ast.AST) -> list[ast.expr]:
    """Return targets another binding form assigns, so they stay non-settings."""
    if isinstance(node, (ast.For, ast.AsyncFor)):
        return [node.target]
    if isinstance(node, ast.comprehension):
        return [node.target]
    if isinstance(node, ast.withitem) and node.optional_vars is not None:
        return [node.optional_vars]
    if isinstance(node, ast.ExceptHandler) and node.name:
        return [ast.Name(id=node.name, ctx=ast.Store())]
    if isinstance(node, ast.NamedExpr):
        return [node.target]
    return []


def _record_bindings(
    bindings: dict[str, set[tuple[str, str] | None]],
    targets: list[ast.expr],
    direct: tuple[str, str] | None,
) -> None:
    """Record one binding of every name *targets* assigns."""
    for target in targets:
        for bound in _bound_names(target):
            bindings.setdefault(bound, set()).add(direct)


def _scope_alias_bindings(
    nodes: list[ast.AST],
    declared: set[str],
    names: set[str],
    modules: set[tuple[str, ...]],
) -> dict[str, set[tuple[str, str] | None]]:
    """Collect every simple binding each name receives in one scope."""
    bindings: dict[str, set[tuple[str, str] | None]] = {}
    for node in nodes:
        assignment = _assignment_binding(node)
        if assignment is not None:
            targets, value = assignment
            _record_bindings(
                bindings,
                targets,
                _declared_binding_value(value, declared, names, modules),
            )
        for target in _other_binding_targets(node):
            _record_bindings(bindings, [target], None)
    return bindings


def _resolved_alias(values: set[tuple[str, str] | None], aliases: Mapping[str, str]) -> str | None:
    """Return the one setting every binding resolves to, or ``None``."""
    resolved: set[str] = set()
    for value in values:
        if value is None:
            return None
        kind, target = value
        if kind == "setting":
            resolved.add(target)
        elif target in aliases:
            resolved.add(aliases[target])
        else:
            return None
    if not resolved:
        return None
    return sorted(resolved)[0]


def _scope_aliases(
    nodes: list[ast.AST],
    declared: set[str],
    names: set[str],
    modules: set[tuple[str, ...]],
) -> dict[str, str]:
    """
    Map each local name bound only from a declared settings read to its setting.

    The map follows simple ``NAME = settings.<declared>`` assignments plus
    chains of aliases within one scope.  A name any other assignment, loop or
    comprehension target rebinds is excluded, so a later ``isinstance()`` over
    unrelated data is not attributed to an earlier settings read.  The map only
    grows, so the fixpoint terminates.
    """
    bindings = _scope_alias_bindings(nodes, declared, names, modules)
    aliases: dict[str, str] = {}
    changed = True
    while changed:
        changed = False
        for bound, values in bindings.items():
            if bound in aliases:
                continue
            resolved = _resolved_alias(values, aliases)
            if resolved is None:
                continue
            aliases[bound] = resolved
            changed = True
    return aliases


def _is_declared_read(
    node: ast.expr,
    declared: set[str],
    names: set[str],
    modules: set[tuple[str, ...]],
) -> bool:
    """Return whether *node* is a direct read of a declared setting."""
    return (
        isinstance(node, ast.Attribute)
        and node.attr in declared
        and _strict_settings_receiver(node.value, names, modules)
    )


def _coercion_violations(
    module: Module,
    rel: str,
    tree: ast.Module,
    declared: set[str],
) -> list[str]:
    """
    Rule 3: a reader never re-inspects a validated setting's type at runtime.

    Startup validation fixes every declared setting's type, so an
    ``isinstance()`` branch over a declared read is a runtime coercion surface
    (coherence ``settings-reader-coercion-defaults``).  The read may reach the
    branch directly or through a local alias bound to it in the same scope.

    Covered forms: a real ``django.conf`` ``settings`` import (or qualified
    ``django.conf.settings``) read directly, and a local name whose every simple
    assignment binds such a read or an alias of one.  Known limits: a parameter
    or local that shadows the import is still attributed to it, comprehension
    targets suppress attribution in the enclosing scope, and the file-wide
    import inventory is not a lexical scope table.  No module in the repository
    uses those shapes, and Rule 3's requirement names none; a live case should
    move this walk to a ``symtable``-backed resolver.
    """
    violations: list[str] = []
    names, modules = _django_settings_bindings(tree)
    scopes = [tree.body]
    scopes.extend(
        node.body
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    )
    for scope in scopes:
        nodes = _body_nodes(scope)
        aliases = _scope_aliases(nodes, declared, names, modules)
        for node in nodes:
            if not isinstance(node, ast.Call):
                continue
            if not isinstance(node.func, ast.Name) or node.func.id != "isinstance":
                continue
            if not node.args or not isinstance(node.args[0], ast.expr):
                continue
            subject = node.args[0]
            setting: str | None = None
            if _is_declared_read(subject, declared, names, modules):
                setting = subject.attr
            elif isinstance(subject, ast.Name):
                setting = aliases.get(subject.id)
            if setting is None:
                continue
            violations.append(
                f"rule 3: {module.name}: {rel}:{node.lineno} coerces {setting} with isinstance()"
            )
    return violations


#: Rule 3's code-default clause: a module-source literal that repeats a
#: manifest option's default gives that default a second home.  Only a
#: constant named as a default or used as a default counts; the plain value
#: stays legal (``ANALYTICS_PROVIDER_POSTHOG = "posthog"`` is the provider's
#: identity, not the option's default).
