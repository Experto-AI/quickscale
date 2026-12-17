"""Static dependency classification for donor migration files.

Reads migration modules with Python's syntax tree to classify every
dependency edge without loading the donor graph as Django migrations. The
covered forms are exactly:

- a literal ``(app_label, migration_name)`` tuple (or list) of two string
  constants, same-app or cross-app; and
- ``migrations.swappable_dependency(settings.<MODEL>)`` (or the bare
  ``swappable_dependency(settings.<MODEL>)`` call form).

Every other dependency form — a name, a call, an f-string, a starred or
otherwise dynamic element — is refused for a manual carry. So is every
statically visible mutation of the declared ``dependencies`` after its
class-body assignment (subscript or attribute stores, deletions, and
mutating calls, inside or outside the class), and a ``Migration`` class
that does not derive from the standard ``migrations.Migration`` base,
because its effective dependency graph cannot be established statically.
Operation declarations are not inspected: donor migration files are
carried byte for byte, so the recipient's migration loader executes the
donor's own code.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal
import ast

from .project_apps_label import _class_named


DependencyEdgeKind = Literal["literal", "swappable"]


@dataclass(frozen=True)
class MigrationDependencyEdge:
    """One classified donor migration dependency edge.

    A ``literal`` edge carries its ``app_label`` and ``migration_name``. A
    ``swappable`` edge carries ``model_setting``: the settings attribute name
    (for example ``AUTH_USER_MODEL``) whose configured value names the target
    app when the recipient resolves the edge.
    """

    kind: DependencyEdgeKind
    app_label: str | None = None
    migration_name: str | None = None
    model_setting: str | None = None


def _class_attribute_declaration(node: ast.ClassDef, attribute: str) -> ast.expr | None:
    """Return the class body's value for an attribute, or None when absent.

    Raises when the attribute is declared more than once or through an
    augmented assignment, because its effective value cannot be established
    statically.
    """
    value: ast.expr | None = None
    declarations = 0
    for statement in node.body:
        if isinstance(statement, ast.AugAssign):
            if (
                isinstance(statement.target, ast.Name)
                and statement.target.id == attribute
            ):
                raise ValueError(f"{attribute} is built dynamically")
            continue
        if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
            continue
        targets = (
            statement.targets
            if isinstance(statement, ast.Assign)
            else [statement.target]
        )
        if not any(
            isinstance(target, ast.Name) and target.id == attribute
            for target in targets
        ):
            continue
        declarations += 1
        value = statement.value
    if declarations > 1:
        raise ValueError(f"{attribute} is declared more than once")
    return value


def _unsupported_dependency_form(donor_name: str) -> ValueError:
    """Return the refusal for a dependency form classification cannot cover."""
    return ValueError(
        f"{donor_name}: dependencies cannot be resolved statically; "
        "unsupported dynamic dependency form needs a manual carry"
    )


def _swappable_model_setting(element: ast.expr) -> str | None:
    """Return the settings attribute of a supported swappable call, else None."""
    if not isinstance(element, ast.Call) or element.keywords or len(element.args) != 1:
        return None
    func = element.func
    supported = (
        isinstance(func, ast.Attribute)
        and func.attr == "swappable_dependency"
        and isinstance(func.value, ast.Name)
        and func.value.id == "migrations"
    ) or (isinstance(func, ast.Name) and func.id == "swappable_dependency")
    if not supported:
        return None
    argument = element.args[0]
    if (
        isinstance(argument, ast.Attribute)
        and isinstance(argument.value, ast.Name)
        and argument.value.id == "settings"
    ):
        return argument.attr
    return None


_DEPENDENCY_MUTATING_METHODS = frozenset(
    {"append", "extend", "insert", "remove", "pop", "clear", "sort", "reverse"}
)


def _is_migration_dependencies_ref(node: ast.expr) -> bool:
    """Return whether an expression names ``Migration.dependencies``."""
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "dependencies"
        and isinstance(node.value, ast.Name)
        and node.value.id == "Migration"
    )


def _store_target_root(node: ast.expr) -> ast.expr:
    """Return the root object a store target ultimately writes through."""
    root = node
    while isinstance(root, (ast.Subscript, ast.Attribute)):
        root = root.value
    return root


def _flatten_targets(targets: list[ast.expr]) -> list[ast.expr]:
    """Return store targets with tuple/list unpacking targets flattened."""
    flattened: list[ast.expr] = []
    for target in targets:
        if isinstance(target, (ast.Tuple, ast.List)):
            flattened.extend(_flatten_targets(list(target.elts)))
        else:
            flattened.append(target)
    return flattened


def _raise_for_external_dependency_mutation(tree: ast.Module, donor_name: str) -> None:
    """Refuse writes to ``Migration.dependencies`` anywhere in the module.

    A post-class assignment, subscript store, deletion, or mutating call on
    ``Migration.dependencies`` changes the effective dependency graph after
    the class body ran, so the edges classified from the class body alone
    would silently miss the mutated edge. The same applies to a subscript
    store through the class-body ``dependencies`` name itself.
    """
    for node in ast.walk(tree):
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            targets = [node.target]
        elif isinstance(node, ast.Delete):
            targets = list(node.targets)
        for target in _flatten_targets(targets):
            if _is_migration_dependencies_ref(target):
                raise _unsupported_dependency_form(donor_name)
            if not isinstance(target, ast.Subscript):
                continue
            root = _store_target_root(target)
            if _is_migration_dependencies_ref(target.value) or (
                isinstance(root, ast.Name) and root.id == "dependencies"
            ):
                raise _unsupported_dependency_form(donor_name)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in _DEPENDENCY_MUTATING_METHODS
            and _is_migration_dependencies_ref(node.func.value)
        ):
            raise _unsupported_dependency_form(donor_name)


def _raise_for_nonstandard_migration_base(
    migration_class: ast.ClassDef, donor_name: str
) -> None:
    """Refuse a ``Migration`` class not deriving from the standard base.

    ``migrations.Migration`` (or a bare ``Migration`` import) contributes no
    dependencies of its own, so a class body without one declares none. Any
    other base could supply or override ``dependencies`` outside the class
    body, which static classification cannot see; ``object`` alongside the
    standard base is inert and stays supported.
    """
    standard = False
    for base in migration_class.bases:
        if isinstance(base, ast.Attribute) and base.attr == "Migration":
            standard = True
        elif isinstance(base, ast.Name) and base.id == "Migration":
            standard = True
        elif isinstance(base, ast.Name) and base.id == "object":
            continue
        else:
            raise _unsupported_dependency_form(donor_name)
    if not standard:
        raise _unsupported_dependency_form(donor_name)


def _raise_for_unsupported_dependency_construction(
    migration_class: ast.ClassDef, donor_name: str
) -> None:
    """Refuse statically visible dynamic construction of ``dependencies``."""
    direct = {
        id(statement)
        for statement in migration_class.body
        if isinstance(statement, (ast.Assign, ast.AnnAssign, ast.AugAssign))
    }
    for node in ast.walk(migration_class):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "dependencies"
            and node.func.attr in _DEPENDENCY_MUTATING_METHODS
        ):
            raise _unsupported_dependency_form(donor_name)
        if id(node) in direct:
            continue
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign, ast.Delete)):
            targets = (
                [node.target]
                if not isinstance(node, ast.Delete)
                else list(node.targets)
            )
        if any(
            isinstance(target, ast.Name) and target.id == "dependencies"
            for target in _flatten_targets(targets)
        ):
            raise _unsupported_dependency_form(donor_name)


def _classify_dependency_element(
    element: ast.expr, donor_name: str
) -> MigrationDependencyEdge:
    """Classify one dependency element, refusing unsupported forms."""
    model_setting = _swappable_model_setting(element)
    if model_setting is not None:
        return MigrationDependencyEdge(kind="swappable", model_setting=model_setting)
    if (
        isinstance(element, (ast.Tuple, ast.List))
        and len(element.elts) == 2
        and isinstance(element.elts[0], ast.Constant)
        and isinstance(element.elts[0].value, str)
        and isinstance(element.elts[1], ast.Constant)
        and isinstance(element.elts[1].value, str)
    ):
        return MigrationDependencyEdge(
            kind="literal",
            app_label=element.elts[0].value,
            migration_name=element.elts[1].value,
        )
    raise _unsupported_dependency_form(donor_name)


def _classify_migration_dependencies(
    migration_class: ast.ClassDef, *, donor_name: str
) -> tuple[MigrationDependencyEdge, ...]:
    """Classify every dependency edge of one Migration class.

    Raises when any edge is not a literal two-string tuple or a supported
    ``swappable_dependency(settings.<MODEL>)`` call, because such an edge
    cannot be resolved against the recipient inventory without loading the
    donor graph. A ``dependencies`` assignment, augmentation, or list
    mutation (``append``/``extend``/``insert`` and the like) anywhere in the
    class body beyond the single direct declaration is likewise unsupported:
    its effective value cannot be established statically.
    """
    _raise_for_nonstandard_migration_base(migration_class, donor_name)
    _raise_for_unsupported_dependency_construction(migration_class, donor_name)
    dependencies = _class_attribute_declaration(migration_class, "dependencies")
    if dependencies is None:
        return ()
    if not isinstance(dependencies, (ast.List, ast.Tuple)):
        raise _unsupported_dependency_form(donor_name)
    return tuple(
        _classify_dependency_element(element, donor_name)
        for element in dependencies.elts
    )


def _migration_file_edges(path: Path) -> tuple[MigrationDependencyEdge, ...]:
    """Return the classified dependency edges of one donor migration file.

    A module with no ``Migration`` class contributes no edges unless it
    declares ``operations``, which proves it intends to be a migration the
    tool cannot carry as written.
    """
    try:
        text = path.read_text()
    except OSError as exc:
        raise ValueError(f"{path.name}: unreadable migration ({exc})") from exc
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as exc:
        raise ValueError(f"{path.name}: unparseable migration ({exc})") from exc
    _raise_for_external_dependency_mutation(tree, path.name)
    migration_class = _class_named(tree, "Migration")
    if migration_class is None:
        declares_operations = any(
            isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "operations"
                for target in node.targets
            )
            for node in ast.walk(tree)
        )
        if declares_operations:
            raise ValueError(f"{path.name}: no Migration class declares its operations")
        return ()
    return _classify_migration_dependencies(migration_class, donor_name=path.name)
