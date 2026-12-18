"""Project-owned app detection, copy, registration, and URL mounting.

The donor's project-owned apps live beside ``manage.py`` as top-level Python
packages.  Fresh-first carries them into the recipient with their donor
migration files byte for byte when the donor app declares migrations, so a
database that applied the donor history follows the same graph; the
verification stack then adds only a delta migration for model changes. Apps
without donor migrations keep recipient-local regeneration. Registration and
URL mounting land in the recipient's user-owned ``settings/base.py`` and
``urls.py``; the managed wiring files are never touched.
"""

from .constants import (
    DONOR_ARTIFACT_DIR_COMPONENTS,
    DONOR_ARTIFACT_NAMES,
    DONOR_ARTIFACT_ROOT_DIRS,
    DONOR_ARTIFACT_SUFFIXES,
    DONOR_ENV_FILE_EXEMPT,
    DONOR_ENV_FILE_PREFIX,
    DONOR_RECOGNIZED_PROJECT_DIRS,
    INSTALLED_APPS_APPEND_SENTINEL,
)
from .model import (
    WebsiteMigrationReport,
    ProjectSnapshot,
    _record_changed_file,
    _remove_path,
)
from .project_apps_label import _class_named, _project_app_label
from .project_apps_migration_analysis import (
    _class_attribute_declaration,
    _migration_file_edges,
)
from ..handoff_prompt import _write_text_atomically
from collections.abc import Iterator
from pathlib import Path
import ast
import os
import shutil


PROJECT_APP_MARKERS: tuple[str, ...] = (
    "admin.py",
    "apps.py",
    "migrations",
    "models",
    "models.py",
    "serializers.py",
    "urls.py",
    "views.py",
)


def _is_project_app_directory(path: Path) -> bool:
    """Return whether a directory looks like a project-owned Django app."""
    if not path.is_dir() or path.is_symlink():
        return False
    if not (path / "__init__.py").is_file():
        return False
    return any((path / marker).exists() for marker in PROJECT_APP_MARKERS)


def _detect_project_owned_apps(
    project_path: Path, package_dir: Path
) -> tuple[str, ...]:
    """Return the sorted top-level app directory names of a project."""
    excluded = {
        package_dir.name,
        "modules",
        *DONOR_RECOGNIZED_PROJECT_DIRS,
        *DONOR_ARTIFACT_ROOT_DIRS,
        *DONOR_ARTIFACT_DIR_COMPONENTS,
    }
    app_names: list[str] = []
    try:
        children = sorted(project_path.iterdir(), key=lambda item: item.name)
    except OSError:
        return ()
    for child in children:
        if child.name in excluded or not child.is_dir() or child.is_symlink():
            continue
        if _is_project_app_directory(child):
            app_names.append(child.name)
    return tuple(app_names)


def _donor_app_registration(donor_path: Path, package: str, app_name: str) -> str:
    """Return the donor's INSTALLED_APPS entry for one project app.

    An explicit ``pkg.apps.Config`` selection is preserved verbatim so the
    recipient selects the same AppConfig (and label); a bare or undetectable
    registration falls back to the app directory name.
    """
    settings_path = donor_path / package / "settings" / "base.py"
    if not settings_path.is_file():
        return app_name
    try:
        entries = _installed_apps_entries(settings_path.read_text())
    except OSError, SyntaxError, ValueError:
        return app_name
    for entry in sorted(entries):
        if entry == app_name or entry.startswith(f"{app_name}."):
            return entry
    return app_name


def _model_declaration_files(app_dir: Path) -> list[Path]:
    """Return the Python files that can declare the app's models."""
    models_path = app_dir / "models.py"
    if models_path.is_file():
        return [models_path]
    models_package = app_dir / "models"
    if not models_package.is_dir():
        return []
    return sorted(path for path in models_package.rglob("*.py") if path.is_file())


def _dotted_base_name(node: ast.expr) -> str | None:
    """Return the dotted name of a class base expression, if it is named."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _dotted_base_name(node.value)
        return f"{prefix}.{node.attr}" if prefix is not None else None
    return None


_ABSTRACT_MODEL_BASE_NAMES: frozenset[str] = frozenset(
    {"AbstractBaseUser", "AbstractUser", "PermissionsMixin"}
)


def _project_app_has_models(app_dir: Path) -> bool:
    """Return whether an app declares a Django model class.

    A model is a class deriving from a ``Model``-suffixed base (``models.Model``,
    ``django.db.models.Model``), from a known abstract Django model base
    (``AbstractUser``, ``AbstractBaseUser``, ``PermissionsMixin``), or from
    another declared model class in the same app, resolved to a fixed point.
    Declaration files are scanned first; every other copied app module is
    scanned too, because Django discovers models through the app's models
    module, which commonly re-exports classes declared in sibling modules.
    A ``models.py`` holding only a docstring or other non-model code declares
    no models, so nothing can delta against its carried migrations.
    """
    classes: dict[str, ast.ClassDef] = {}
    declaration_files = _model_declaration_files(app_dir)
    scan_files = list(declaration_files)
    migrations_dir = app_dir / "migrations"
    for path in _iter_copied_app_python(app_dir):
        if path in scan_files or migrations_dir in path.parents:
            continue
        scan_files.append(path)
    for path in scan_files:
        try:
            tree = ast.parse(path.read_text(), filename=str(path))
        except OSError, SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                classes.setdefault(node.name, node)
    model_names: set[str] = set()
    changed = True
    while changed:
        changed = False
        for class_name, class_node in classes.items():
            if class_name in model_names:
                continue
            for base in class_node.bases:
                base_name = _dotted_base_name(base)
                if base_name is None:
                    continue
                last = base_name.rsplit(".", 1)[-1]
                if (
                    last == "Model"
                    or last.endswith("Model")
                    or last in _ABSTRACT_MODEL_BASE_NAMES
                    or base_name in model_names
                ):
                    model_names.add(class_name)
                    changed = True
                    break
    return bool(model_names)


def _project_app_migration_labels(donor: ProjectSnapshot) -> tuple[str, ...]:
    """Return the labels of project apps whose models need migrations."""
    return tuple(
        _project_app_label(
            donor.path / app_name,
            registration=_donor_app_registration(
                donor.path, donor.identity.package, app_name
            ),
        )
        for app_name in donor.project_apps
        if _project_app_has_models(donor.path / app_name)
    )


def _donor_migration_names(app_dir: Path) -> tuple[str, ...]:
    """Return the donor migration file names an app declares, in order."""
    migrations_dir = app_dir / "migrations"
    if not migrations_dir.is_dir():
        return ()
    return tuple(
        path.name
        for path in sorted(migrations_dir.glob("*.py"), key=lambda item: item.name)
        if path.name != "__init__.py"
    )


def _project_app_has_donor_migrations(app_dir: Path) -> bool:
    """Return whether an app declares at least one donor migration file."""
    return bool(_donor_migration_names(app_dir))


def _donor_migration_carry_inventory(donor: ProjectSnapshot) -> tuple[str, ...]:
    """Render each donor app's migration carry disposition for reports.

    Apps with donor migrations carry those files byte for byte; apps without
    them regenerate. Planning, execution, and the handoff prompt render this
    one inventory so every surface agrees on the regime.
    """
    lines: list[str] = []
    for app_name in donor.project_apps:
        names = _donor_migration_names(donor.path / app_name)
        if names:
            lines.append(f"{app_name}: carried donor migrations {', '.join(names)}")
        else:
            lines.append(f"{app_name}: no donor migrations (regenerated)")
    return tuple(lines)


def _project_app_copy_ignore(
    directory: str, names: list[str], *, app_root: Path | None = None
) -> set[str]:
    """Return child names never carried out of a donor app.

    The app root's own ``migrations`` directory is carried byte for byte with
    the app; a nested ``migrations`` directory below the root is never carried.
    The same traversal rules the classifier uses for never-carried artifacts
    apply inside an app subtree, including inside a carried ``migrations``
    directory.
    """
    is_app_root = app_root is not None and Path(directory) == app_root
    ignored: set[str] = set()
    for name in names:
        if name in DONOR_ARTIFACT_DIR_COMPONENTS:
            ignored.add(name)
        elif name == "migrations" and not is_app_root:
            ignored.add(name)
        elif name in DONOR_ARTIFACT_NAMES:
            ignored.add(name)
        elif name.startswith(DONOR_ENV_FILE_PREFIX) and name != DONOR_ENV_FILE_EXEMPT:
            ignored.add(name)
        elif name.endswith(DONOR_ARTIFACT_SUFFIXES):
            ignored.add(name)
    return ignored


def _copy_project_app(
    donor: ProjectSnapshot, recipient: ProjectSnapshot, app_name: str
) -> None:
    """Copy one donor app into the recipient, migrations included byte for byte."""
    source_dir = donor.path / app_name
    destination_dir = recipient.path / app_name
    _remove_path(destination_dir)
    shutil.copytree(
        source_dir,
        destination_dir,
        ignore=lambda directory, names: _project_app_copy_ignore(
            directory, names, app_root=source_dir
        ),
    )


def _installed_apps_entries(settings_text: str) -> set[str]:
    """Return the string entries of every INSTALLED_APPS list assignment."""
    tree = ast.parse(settings_text)
    entries: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            targets = [node.target]
        else:
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == "INSTALLED_APPS"
            for target in targets
        ):
            continue
        if not isinstance(node.value, ast.List):
            continue
        entries.update(
            element.value
            for element in node.value.elts
            if isinstance(element, ast.Constant) and isinstance(element.value, str)
        )
    return entries


def _installed_app_registration(settings_text: str, app_name: str) -> str | None:
    """Return the installed entry that registers an app, if any."""
    return next(
        (
            entry
            for entry in sorted(_installed_apps_entries(settings_text))
            if entry == app_name or entry.startswith(f"{app_name}.")
        ),
        None,
    )


def _app_already_registered(settings_text: str, app_name: str) -> bool:
    """Return whether an app name or its AppConfig path is already installed."""
    return _installed_app_registration(settings_text, app_name) is not None


def _render_registered_settings(
    settings_text: str, registrations: tuple[str, ...], settings_path: Path
) -> str:
    """Return settings text with the donor app registrations at the sentinel."""
    lines = settings_text.splitlines(keepends=True)
    sentinel_index: int | None = None
    indentation = "    "
    for index, line in enumerate(lines):
        if INSTALLED_APPS_APPEND_SENTINEL in line:
            sentinel_index = index
            leading = line[: len(line) - len(line.lstrip())]
            indentation = leading or indentation
            break
    if sentinel_index is None:
        raise ValueError(
            f"Recipient {settings_path} has no '{INSTALLED_APPS_APPEND_SENTINEL}' "
            "sentinel to register project-owned apps; regenerate the fresh scaffold."
        )
    registration_lines = [
        f'{indentation}"{registration}",\n' for registration in registrations
    ]
    return "".join(lines[:sentinel_index] + registration_lines + lines[sentinel_index:])


def _register_project_apps(report: WebsiteMigrationReport) -> str:
    """Append the donor's project apps to the recipient's INSTALLED_APPS."""
    if report.donor is None or report.recipient is None:
        raise ValueError("Donor and recipient snapshots are required before execution.")
    if not report.donor.project_apps:
        return "The donor has no project-owned apps to register."

    settings_path = report.recipient.package_dir / "settings" / "base.py"
    settings_text = settings_path.read_text()
    missing_apps = tuple(
        app_name
        for app_name in report.donor.project_apps
        if not _app_already_registered(settings_text, app_name)
    )
    if not missing_apps:
        return (
            "Every donor project-owned app was already present in the recipient "
            f"INSTALLED_APPS: {', '.join(report.donor.project_apps)}"
        )

    registrations = tuple(
        _donor_app_registration(
            report.donor.path, report.donor.identity.package, app_name
        )
        for app_name in missing_apps
    )
    updated = _render_registered_settings(settings_text, registrations, settings_path)
    _write_validated_python(settings_path, updated)
    _record_changed_file(report, settings_path)
    return (
        "Registered project-owned apps in the recipient INSTALLED_APPS: "
        f"{', '.join(registrations)}"
    )


def _write_validated_python(path: Path, content: str) -> None:
    """Atomically write Python content after the rewritten module compiles.

    Atomic replacement by directory entry means the write can neither follow a
    recipient symlink into the donor nor share an inode with a donor file.
    """
    try:
        compile(content, str(path), "exec")
    except SyntaxError as error:
        raise ValueError(
            f"Refusing to write invalid Python to {path}: {error}"
        ) from error
    _write_text_atomically(path, content)


def _app_urls_mounted(urls_text: str, app_name: str) -> bool:
    """Return whether the recipient's URLs already include the app's urls.

    The mount detector resolves the module's own ``include`` binding, so a
    mount emitted through an alias (``include as inc``) is recognized on a
    retry instead of being mounted a second time; the literal ``include``
    name stays accepted for texts whose helpers cannot be resolved.
    """
    candidates = {"include"}
    helpers = _urls_helper_names(urls_text)
    if helpers is not None:
        candidates.add(helpers[1])
    return any(
        f'{name}("{app_name}.urls")' in urls_text
        or f"{name}('{app_name}.urls')" in urls_text
        for name in candidates
    )


def _urls_helper_names(urls_text: str) -> tuple[str, str] | None:
    """Return the callable names for ``path`` and ``include``, or None.

    The bindings are resolved from the module's imports with Python syntax, so
    a bare ``from django.urls import path, include`` (including a parenthesized
    multiline form or aliases) and a qualified ``import django.urls`` are both
    rendered with the names the module actually binds.
    """
    try:
        tree = ast.parse(urls_text)
    except SyntaxError as exc:
        raise ValueError(f"Unable to parse recipient urls.py: {exc}") from exc
    bound: dict[str, str] = {}
    qualified: str | None = None
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "django.urls":
            for alias in node.names:
                if alias.name in {"path", "include"}:
                    bound[alias.name] = alias.asname or alias.name
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "django.urls":
                    qualified = alias.asname or alias.name
    path_name = bound.get("path") or (
        f"{qualified}.path" if qualified is not None else None
    )
    include_name = bound.get("include") or (
        f"{qualified}.include" if qualified is not None else None
    )
    if path_name is None or include_name is None:
        return None
    return path_name, include_name


def _render_mounted_urls(urls_text: str, app_names: tuple[str, ...]) -> str:
    """Return URLs text that resolves the app routes before every other route.

    The app patterns are rebound to the front of ``urlpatterns`` after the
    existing definition, so a generated or project-owned route can never
    shadow them and no assumption is made about where or how ``urlpatterns``
    was initialized.
    """
    helpers = _urls_helper_names(urls_text)
    if helpers is None:
        raise ValueError(
            "urls.py does not bind both 'path' and 'include' from django.urls "
            "(bare or qualified), so project-owned app URLs cannot be mounted "
            "automatically."
        )
    path_name, include_name = helpers
    rebind_lines = [
        f'urlpatterns = [{path_name}("{app_name}/", {include_name}("{app_name}.urls"))] '
        "+ list(urlpatterns)\n"
        for app_name in app_names
    ]
    separator = "" if urls_text.endswith("\n") else "\n"
    return urls_text + separator + "".join(rebind_lines)


def _mount_project_app_urls(report: WebsiteMigrationReport) -> str:
    """Ensure every donor app with urls.py is reachable from recipient URLs."""
    if report.donor is None or report.recipient is None:
        raise ValueError("Donor and recipient snapshots are required before execution.")

    apps_with_urls = [
        app_name
        for app_name in report.donor.project_apps
        if (report.donor.path / app_name / "urls.py").is_file()
    ]
    urls_path = report.recipient.package_dir / "urls.py"
    if not apps_with_urls:
        return "The donor has no project-owned app URLs to mount."

    urls_text = urls_path.read_text()
    mounted: list[str] = []
    missing: list[str] = []
    for app_name in apps_with_urls:
        if _app_urls_mounted(urls_text, app_name):
            mounted.append(app_name)
        else:
            missing.append(app_name)

    if missing:
        rendered_urls = _render_mounted_urls(urls_text, tuple(missing))
        _write_validated_python(urls_path, rendered_urls)
        _record_changed_file(report, urls_path)
    return (
        "Mounted project-owned app URLs in the recipient: "
        f"already present {mounted or '(none)'}; added {missing or '(none)'}."
    )


def _project_app_carried_files(app_dir: Path) -> list[Path]:
    """Return every file the app copy traversal carries out of a donor app."""
    carried: list[Path] = []
    for dir_path, dir_names, file_names in os.walk(app_dir):
        dir_names[:] = [
            name
            for name in sorted(dir_names)
            if not _project_app_copy_ignore(dir_path, [name], app_root=app_dir)
        ]
        for name in sorted(file_names):
            if _project_app_copy_ignore(dir_path, [name], app_root=app_dir):
                continue
            carried.append(Path(dir_path) / name)
    return carried


def _project_app_source_completeness_failures(
    donor_app_dir: Path, recipient_app_dir: Path
) -> list[str]:
    """Return why a recipient app's source is not the completed donor copy.

    Migration bytes alone never prove the copy finished: generation reads
    recipient model source, so a partial copy would generate from it.
    """
    failures: list[str] = []
    donor_files = _project_app_carried_files(donor_app_dir)
    for source in donor_files:
        relative = source.relative_to(donor_app_dir)
        target = recipient_app_dir / relative
        if not target.is_file():
            failures.append(
                f"{relative.as_posix()}: donor app file is missing from the "
                "recipient (the app copy did not finish)"
            )
        elif target.read_bytes() != source.read_bytes():
            failures.append(
                f"{relative.as_posix()}: recipient app file differs from "
                "the donor's (the app copy did not finish)"
            )
    # A completed wholesale replacement would remove recipient-only source;
    # leaving it lets stale files (a leftover ``models/`` package beside
    # the byte-identical ``models.py``) shadow the donor's and generate
    # from the wrong models. Migration files are governed by the migration
    # completeness proof instead, so they are not source here.
    if recipient_app_dir.is_symlink():
        failures.append(
            "app directory is a link to elsewhere "
            "(a completed copy carries regular files)"
        )
    donor_relatives = {source.relative_to(donor_app_dir) for source in donor_files}
    for dir_path, dir_names, file_names in os.walk(recipient_app_dir):
        dir_names[:] = [
            name
            for name in sorted(dir_names)
            if not _project_app_copy_ignore(
                dir_path, [name], app_root=recipient_app_dir
            )
        ]
        for name in [*dir_names, *sorted(file_names)]:
            if _project_app_copy_ignore(dir_path, [name], app_root=recipient_app_dir):
                continue
            candidate = Path(dir_path) / name
            relative = candidate.relative_to(recipient_app_dir)
            if candidate.is_symlink():
                failures.append(
                    f"{relative.as_posix()}: recipient app path is a link "
                    "(a completed copy carries regular files)"
                )
            elif (
                candidate.is_file()
                and relative not in donor_relatives
                and relative.parts[:1] != ("migrations",)
            ):
                failures.append(
                    f"{relative.as_posix()}: recipient-only app file shadows "
                    "the donor copy (a completed replacement would remove it)"
                )
    return failures


def _iter_copied_app_python(app_dir: Path) -> Iterator[Path]:
    """Yield the app's Python files that the copy traversal would carry.

    The walk prunes exactly the directories and names
    :func:`_project_app_copy_ignore` excludes, so Python inside never-carried
    artifact trees can never block the preflight while malformed carried app
    Python still does.
    """
    for candidate in _project_app_carried_files(app_dir):
        if candidate.suffix == ".py":
            yield candidate


def _migration_package_file_names(migrations_dir: Path) -> list[str]:
    """Return sorted migration file names, excluding the package marker."""
    if not migrations_dir.is_dir():
        return []
    return sorted(
        path.name for path in migrations_dir.glob("*.py") if path.name != "__init__.py"
    )


def _migration_package_all_file_names(migrations_dir: Path) -> list[str]:
    """Return sorted migration package file names, including the marker."""
    if not migrations_dir.is_dir():
        return []
    return sorted(path.name for path in migrations_dir.glob("*.py"))


def _completeness_byte_failures(
    donor_migrations: Path,
    recipient_migrations: Path,
    expected: list[str],
    actual: list[str],
    allowed_delta: str | None,
) -> list[str]:
    """Return missing, differing, and unexpected migration file failures."""
    failures: list[str] = []
    for name in expected:
        if name not in actual:
            failures.append(f"{name}: donor migration is missing from the recipient")
        elif (recipient_migrations / name).read_bytes() != (
            donor_migrations / name
        ).read_bytes():
            failures.append(f"{name}: recipient migration differs from the donor's")
    for name in actual:
        if name not in expected and name != allowed_delta:
            failures.append(f"{name}: unexpected recipient migration file")
    return failures


def _same_app_dependency_names(
    migrations_dir: Path, names: list[str], label: str
) -> tuple[set[str], list[str]]:
    """Return same-app literal dependency names and per-file parse failures."""
    referenced: set[str] = set()
    failures: list[str] = []
    for name in names:
        try:
            edges = _migration_file_edges(migrations_dir / name)
        except ValueError as exc:
            failures.append(str(exc))
            continue
        referenced.update(
            edge.migration_name
            for edge in edges
            if edge.kind == "literal"
            and edge.app_label == label
            and edge.migration_name is not None
        )
    return referenced, failures


_DATA_OPERATION_NAMES: frozenset[str] = frozenset(
    {
        "RunCode",
        "RunPython",
        "RunSQL",
        "SeparateDatabaseAndState",
        "SeparateStateAndDatabase",
    }
)


def _delta_operation_failures(delta_path: Path) -> list[str]:
    """Return failures proving the extra migration is a generated delta.

    ``makemigrations`` emits schema operations only, never data operations,
    so a lone extra carrying ``RunPython``/``RunSQL`` (or a dynamically built
    ``operations``) cannot be the generated delta a manual continuation may
    reuse; it refuses as an unproven extra instead of running at ``migrate``.
    """
    name = delta_path.name
    try:
        tree = ast.parse(delta_path.read_text(), filename=str(delta_path))
    except (OSError, SyntaxError) as exc:
        return [f"{name}: delta cannot be parsed to prove its operations ({exc})"]
    migration_class = _class_named(tree, "Migration")
    if migration_class is None:
        return [f"{name}: no Migration class proves the generated delta"]
    try:
        operations = _class_attribute_declaration(migration_class, "operations")
    except ValueError as exc:
        return [f"{name}: {exc}; cannot prove the generated delta"]
    if operations is None or not isinstance(operations, (ast.List, ast.Tuple)):
        return [
            f"{name}: delta operations are not a literal list; "
            "cannot prove the generated delta"
        ]
    failures: list[str] = []
    for element in operations.elts:
        operation_name: str | None = None
        if isinstance(element, ast.Call):
            if isinstance(element.func, ast.Attribute):
                operation_name = element.func.attr
            elif isinstance(element.func, ast.Name):
                operation_name = element.func.id
        if operation_name is None:
            failures.append(
                f"{name}: delta operation is not a named constructor; "
                "cannot prove the generated delta"
            )
        elif operation_name in _DATA_OPERATION_NAMES:
            failures.append(
                f"{name}: delta contains data operation {operation_name}, which "
                "makemigrations never generates; refusing the unproven extra "
                "migration"
            )
    return failures


def _delta_chain_failures(
    donor_migrations: Path,
    recipient_migrations: Path,
    expected: list[str],
    *,
    label: str,
    allowed_delta: str,
) -> list[str]:
    """Return failures proving the delta chains from a carried donor leaf."""
    referenced, failures = _same_app_dependency_names(donor_migrations, expected, label)
    leaves = {name.removesuffix(".py") for name in expected} - referenced
    chained, chain_failures = _same_app_dependency_names(
        recipient_migrations, [allowed_delta], label
    )
    failures.extend(chain_failures)
    failures.extend(_delta_operation_failures(recipient_migrations / allowed_delta))
    if leaves and not chain_failures and not (chained & leaves):
        failures.append(
            f"{allowed_delta}: delta does not chain from a carried "
            f"donor leaf ({', '.join(sorted(leaves))})"
        )
    return failures


def _project_app_migration_completeness_failures(
    donor_app_dir: Path,
    recipient_app_dir: Path,
    *,
    label: str,
    allowed_delta: str | None = None,
) -> list[str]:
    """Return why a recipient app's migrations do not yet prove the donor carry.

    Every donor migration file must exist in the recipient byte-identical, no
    unexpected migration file may be present, and the only permitted extra is
    the single generated ``allowed_delta`` migration file chained from a
    carried donor leaf whose operations carry no data operation
    ``makemigrations`` never generates. This is the check a manual
    continuation runs under the promotion lock before it proceeds to
    ``migrate``.
    """
    donor_migrations = donor_app_dir / "migrations"
    recipient_migrations = recipient_app_dir / "migrations"
    # The ``__init__.py`` package marker is byte-proved whenever the donor
    # declares one (Django treats a markerless migrations directory as
    # unmigrated, so a lost marker must refuse); a marker the donor never
    # declared is neither expected nor unexpected, since ``makemigrations``
    # itself creates one beside the delta it generated.
    donor_files = _migration_package_all_file_names(donor_migrations)
    recipient_files = _migration_package_all_file_names(recipient_migrations)
    expected = [name for name in donor_files if name != "__init__.py"]
    actual = [name for name in recipient_files if name != "__init__.py"]
    failures = [
        failure
        for failure in _completeness_byte_failures(
            donor_migrations,
            recipient_migrations,
            donor_files,
            recipient_files,
            allowed_delta,
        )
        if not (
            failure.startswith("__init__.py:")
            and "unexpected" in failure
            and "__init__.py" not in donor_files
        )
    ]
    if allowed_delta is not None:
        if allowed_delta not in actual:
            failures.append(f"{allowed_delta}: generated delta migration is missing")
        elif expected:
            failures.extend(
                _delta_chain_failures(
                    donor_migrations,
                    recipient_migrations,
                    expected,
                    label=label,
                    allowed_delta=allowed_delta,
                )
            )
    return failures
