"""Donor and recipient preflight for project-owned app migration.

Donor-only validation blocks before any mutation when a donor app's carried
Python does not compile, a donor migration cannot be parsed or its dependency
edges cannot be classified statically, or a model-less app declares
migrations nothing can delta against. Recipient-bound proof runs during
execution, after the recipient is generated and donor apps are copied and
registered and before ``makemigrations``: it refuses any donor edge whose
target app or migration is absent from the recipient inventory.
"""

from .model import (
    WebsiteMigrationReport,
    _append_blocker,
    _append_check,
)
from .project_apps_label import _project_app_label
from .project_apps_migration_analysis import (
    MigrationDependencyEdge,
    _migration_file_edges,
)
from .project_apps_ops import (
    _app_already_registered,
    _app_urls_mounted,
    _detect_project_owned_apps,
    _donor_app_registration,
    _donor_migration_names,
    _installed_app_registration,
    _iter_copied_app_python,
    _project_app_has_donor_migrations,
    _project_app_has_models,
    _render_mounted_urls,
    _render_registered_settings,
)
from importlib.machinery import ModuleSpec
from pathlib import Path
import ast
import importlib.util


def _donor_project_app_failures(donor_path: Path, package: str) -> list[str]:
    """Return donor-side problems for every detected project-owned app."""
    failures: list[str] = []
    for app_name in _detect_project_owned_apps(donor_path, donor_path / package):
        app_dir = donor_path / app_name
        try:
            for python_path in _iter_copied_app_python(app_dir):
                compile(
                    python_path.read_text(),
                    str(python_path),
                    "exec",
                )
            # Resolve the label so an unprovable AppConfig fails closed here;
            # edge resolution itself is recipient-bound and needs no label.
            _project_app_label(
                app_dir,
                registration=_donor_app_registration(donor_path, package, app_name),
            )
        except (OSError, SyntaxError, ValueError) as exc:
            failures.append(f"{app_name}: {exc}")
            continue
        if _project_app_has_donor_migrations(app_dir) and not _project_app_has_models(
            app_dir
        ):
            failures.append(
                f"{app_name}: declares migrations but no models, so nothing "
                "can delta against its carried migrations"
            )
            continue
        migrations_dir = app_dir / "migrations"
        for migration_name in _donor_migration_names(app_dir):
            try:
                _migration_file_edges(migrations_dir / migration_name)
            except (OSError, ValueError) as exc:
                failures.append(f"{app_name}: {exc}")
    return failures


def _donor_carry_detail(donor_path: Path, package: str) -> str:
    """Render each detected app's donor migration carry disposition."""
    parts: list[str] = []
    for app_name in _detect_project_owned_apps(donor_path, donor_path / package):
        names = _donor_migration_names(donor_path / app_name)
        if names:
            parts.append(f"{app_name}: carried donor migrations {', '.join(names)}")
        else:
            parts.append(f"{app_name}: no donor migrations (regenerated)")
    return "; ".join(parts)


def _validate_donor_project_apps(
    report: WebsiteMigrationReport, *, donor_path: Path, package: str
) -> None:
    """Validate donor-side app inputs before any regeneration or mutation."""
    if report.blockers:
        return
    failures = _donor_project_app_failures(donor_path, package)
    if failures:
        detail = (
            "Donor project-owned app preflight failed: " + "; ".join(failures) + "."
        )
        _append_check(
            report, name="donor-project-owned-apps", status="failed", detail=detail
        )
        _append_blocker(report, detail)
        return
    _append_check(
        report,
        name="donor-project-owned-apps",
        status="passed",
        detail=(
            "Validated the donor's project-owned apps before regeneration: "
            "carried Python compiles. "
            f"Donor migration carry: {_donor_carry_detail(donor_path, package)}."
        ),
    )


def _recipient_registration_failures(
    report: WebsiteMigrationReport, settings_text: str
) -> list[str]:
    """Return recipient registrations whose label differs from the donor's.

    The copy replaces the recipient's app code with the donor's, so an existing
    recipient entry is resolved against the donor's ``apps.py``.  A recipient
    registration whose effective label differs from the donor's migration label
    would leave the verification stack running ``makemigrations <donor label>``
    against a registration Django resolves to another label, so it blocks.
    """
    if report.donor is None:
        return []
    failures: list[str] = []
    for app_name in report.donor.project_apps:
        entry = _installed_app_registration(settings_text, app_name)
        if entry is None:
            continue
        app_dir = report.donor.path / app_name
        try:
            donor_label = _project_app_label(
                app_dir,
                registration=_donor_app_registration(
                    report.donor.path, report.donor.identity.package, app_name
                ),
            )
            installed_label = _project_app_label(app_dir, registration=entry)
        except (OSError, SyntaxError, ValueError) as exc:
            failures.append(f"{app_name}: {exc}")
            continue
        if installed_label != donor_label:
            failures.append(
                f"{app_name}: the recipient already registers {entry!r}, whose "
                f"effective label {installed_label!r} differs from the donor's "
                f"migration label {donor_label!r}; reconcile the registration "
                "before migrating"
            )
    return failures


def _settings_candidate_paths(package_dir: Path) -> list[Path]:
    """Return the recipient settings files in composition order."""
    settings_dir = package_dir / "settings"
    candidates = [settings_dir / "base.py", settings_dir / "modules.py"]
    if settings_dir.is_dir():
        candidates.extend(
            sorted(path for path in settings_dir.glob("*.py") if path not in candidates)
        )
    elif (package_dir / "settings.py").is_file():
        candidates.append(package_dir / "settings.py")
    return [path for path in candidates if path.is_file()]


def _settings_texts(package_dir: Path) -> list[str]:
    """Return the readable recipient settings texts in composition order."""
    texts: list[str] = []
    for path in _settings_candidate_paths(package_dir):
        try:
            texts.append(path.read_text())
        except OSError:
            continue
    return texts


def _parse_settings(text: str) -> ast.Module | None:
    """Parse one settings text, or return None when it does not compile."""
    try:
        return ast.parse(text)
    except SyntaxError:
        return None


def _list_entry_values(
    value: ast.expr | None, texts: list[str], depth: int = 0
) -> list[str]:
    """Return string entries a settings list expression contributes.

    Covers literal lists/tuples of strings, starred or bare references to
    other settings names (resolved across the settings texts and, for
    imports, in the imported module), and ``+`` compositions. Every other
    form contributes nothing.
    """
    if value is None or depth > 4:
        return []
    if isinstance(value, (ast.List, ast.Tuple)):
        entries: list[str] = []
        for element in value.elts:
            if isinstance(element, ast.Constant) and isinstance(element.value, str):
                entries.append(element.value)
            elif isinstance(element, ast.Starred):
                entries.extend(_list_entry_values(element.value, texts, depth + 1))
            else:
                entries.extend(_list_entry_values(element, texts, depth + 1))
        return entries
    if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add):
        return _list_entry_values(value.left, texts, depth + 1) + (
            _list_entry_values(value.right, texts, depth + 1)
        )
    if isinstance(value, ast.Name):
        return _resolve_settings_name(value.id, texts, depth + 1)
    return []


def _safe_find_spec(module: str) -> ModuleSpec | None:
    """Return a module spec, or None when static discovery cannot prove it.

    ``find_spec`` raises (rather than returning None) for a missing parent
    package, so an inactive settings file naming an unimportable app must
    degrade to "unresolved" diagnostics instead of aborting discovery.
    """
    try:
        return importlib.util.find_spec(module)
    except ImportError, ValueError, AttributeError:
        return None


def _resolve_settings_name(name: str, texts: list[str], depth: int = 0) -> list[str]:
    """Return the entries a settings name resolves to across the texts.

    Assignments replace and augmentations extend, in file order. A name
    imported from another module resolves against that module's own top-level
    assignments when the module is importable in this environment.
    """
    if depth > 4:
        return []
    entries: list[str] = []
    for text in texts:
        tree = _parse_settings(text)
        if tree is None:
            continue
        for node in tree.body:
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name != name or (alias.asname or alias.name) != name:
                        continue
                    if node.module is None:
                        continue
                    spec = _safe_find_spec(node.module)
                    origin = getattr(spec, "origin", None)
                    if origin is None:
                        continue
                    try:
                        imported_text = Path(origin).read_text()
                    except OSError:
                        continue
                    entries.extend(
                        _resolve_settings_name(name, [imported_text], depth + 1)
                    )
                continue
            targets: list[ast.expr] = []
            operation = "assign"
            value: ast.expr | None = None
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
                value = node.value
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
                value = node.value
            elif isinstance(node, ast.AugAssign):
                targets = [node.target]
                value = node.value
                operation = "extend"
            else:
                continue
            if not any(
                isinstance(target, ast.Name) and target.id == name for target in targets
            ):
                continue
            resolved = _list_entry_values(value, texts, depth + 1)
            if operation == "extend":
                entries.extend(resolved)
            else:
                entries = resolved
    return entries


def _recipient_installed_app_entries(package_dir: Path) -> tuple[str, ...]:
    """Return the recipient's INSTALLED_APPS entries from its settings files.

    Resolves the generated composition forms: the literal
    ``INSTALLED_APPS`` list (including starred ``*KIT_APPS``), the
    ``MODULE_INSTALLED_APPS`` list from ``settings/modules.py``, and
    ``INSTALLED_APPS += MODULE_INSTALLED_APPS`` augmentations.
    """
    texts = _settings_texts(package_dir)
    entries: dict[str, None] = {}
    wanted = frozenset({"INSTALLED_APPS", "MODULE_INSTALLED_APPS"})
    for text in texts:
        tree = _parse_settings(text)
        if tree is None:
            continue
        for node in tree.body:
            targets: list[ast.expr] = []
            value: ast.expr | None = None
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
                value = node.value
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
                value = node.value
            elif isinstance(node, ast.AugAssign):
                targets = [node.target]
                value = node.value
            else:
                continue
            if not any(
                isinstance(target, ast.Name) and target.id in wanted
                for target in targets
            ):
                continue
            for entry in _list_entry_values(value, texts):
                entries[entry] = None
    return tuple(entries)


def _recipient_setting_string(package_dir: Path, name: str) -> str | None:
    """Return a recipient settings string value, or None when undeclared.

    Covers a direct assignment and a ``MODULE_SETTINGS`` dict entry, which
    the generated settings apply through ``globals().update(MODULE_SETTINGS)``
    after the direct assignments.
    """
    found: str | None = None
    for text in _settings_texts(package_dir):
        tree = _parse_settings(text)
        if tree is None:
            continue
        for node in tree.body:
            targets: list[ast.expr] = []
            value: ast.expr | None = None
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
                value = node.value
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
                value = node.value
            else:
                continue
            for target in targets:
                if isinstance(target, ast.Name) and target.id == name:
                    found = (
                        value.value
                        if isinstance(value, ast.Constant)
                        and isinstance(value.value, str)
                        else None
                    )
                elif (
                    isinstance(target, ast.Name)
                    and target.id == "MODULE_SETTINGS"
                    and isinstance(value, ast.Dict)
                ):
                    for key, dict_value in zip(value.keys, value.values, strict=True):
                        if isinstance(key, ast.Constant) and key.value == name:
                            found = (
                                dict_value.value
                                if isinstance(dict_value, ast.Constant)
                                and isinstance(dict_value.value, str)
                                else None
                            )
    return found


def _migration_names_in(package_dir: Path) -> tuple[str, ...]:
    """Return the migration file names declared by one app package directory."""
    migrations_dir = package_dir / "migrations"
    if not migrations_dir.is_dir():
        return ()
    return tuple(
        path.name
        for path in sorted(migrations_dir.glob("*.py"), key=lambda item: item.name)
        if path.name != "__init__.py"
    )


def _entry_package_labels(
    recipient_path: Path, entries: tuple[str, ...]
) -> dict[Path, str]:
    """Map installed-app package directories to their effective labels.

    Filesystem candidates under the recipient win; an entry with no recipient
    package (a Django contrib or third-party app) resolves through the import
    system instead.
    """
    roots = [recipient_path, recipient_path / "src"]
    modules_dir = recipient_path / "modules"
    if modules_dir.is_dir():
        for module_dir in sorted(modules_dir.iterdir(), key=lambda item: item.name):
            if module_dir.is_dir():
                roots.extend([module_dir / "src", module_dir])
    labels: dict[Path, str] = {}
    for entry in entries:
        parts = entry.split(".")
        resolved: Path | None = None
        for cut in range(len(parts), 0, -1):
            for root in roots:
                candidate = root.joinpath(*parts[:cut])
                if candidate.is_dir() and (
                    (candidate / "migrations").is_dir()
                    or (candidate / "apps.py").is_file()
                ):
                    resolved = candidate.resolve()
                    break
            if resolved is not None:
                break
        if resolved is None:
            for cut in range(len(parts), 0, -1):
                spec = _safe_find_spec(".".join(parts[:cut]))
                locations = getattr(spec, "submodule_search_locations", None)
                if locations:
                    resolved = Path(next(iter(locations))).resolve()
                    break
        if resolved is not None and resolved not in labels:
            # Only a capitalized final component names an AppConfig class; a
            # dotted package entry (``django.contrib.admin``) selects the
            # package's default config instead.
            registration = entry if entry.rsplit(".", 1)[-1][:1].isupper() else None
            labels[resolved] = _project_app_label(resolved, registration=registration)
    return labels


def _recipient_migration_inventory(
    recipient_path: Path, package_dir: Path
) -> dict[str, set[str]]:
    """Return migration names by app label for the recipient's installed apps.

    The inventory is entry-driven: only apps the recipient's effective
    settings composition installs contribute, resolved against the recipient
    filesystem first and the import system second. An installed app whose
    package resolves in neither place contributes no migrations, so edges to
    it refuse fail-closed rather than resolving against an uninstalled
    on-disk package.
    """
    entries = _recipient_installed_app_entries(package_dir)
    entry_labels = _entry_package_labels(recipient_path, entries)
    inventory: dict[str, set[str]] = {}
    for package_dir_found, label in entry_labels.items():
        inventory.setdefault(label, set()).update(
            name.removesuffix(".py") for name in _migration_names_in(package_dir_found)
        )
    return inventory


def _recipient_bound_migration_failures(
    report: WebsiteMigrationReport,
    *,
    inventory_override: dict[str, set[str]] | None = None,
    auth_user_model_override: str | None = None,
    swappable_settings_override: dict[str, str] | None = None,
) -> list[str]:
    """Return donor dependency edges that do not resolve in the recipient.

    Runs after donor apps are copied and registered, before ``makemigrations``.
    Literal edges resolve against the recipient migration inventory; a
    ``swappable_dependency`` edge resolves to its target app's first migration
    only when that app is installed in the recipient. The overrides carry the
    recipient-environment loader's graph, configured user model, and dotted
    settings from the active Django settings when the static inventory could
    not resolve an edge; a positive loader verdict's dotted settings are
    authoritative for every swappable setting, never the static scan across
    settings files the active settings do not compose.
    """
    if report.donor is None or report.recipient is None:
        return []
    if not any(
        _project_app_has_donor_migrations(report.donor.path / app_name)
        for app_name in report.donor.project_apps
    ):
        # No carried history means no edges or nodes to resolve, so no
        # inventory discovery runs at all: an inactive settings registration
        # the tool process cannot import must not veto initial generation.
        return []
    try:
        inventory = (
            inventory_override
            if inventory_override is not None
            else _recipient_migration_inventory(
                report.recipient.path, report.recipient.package_dir
            )
        )
    except (OSError, SyntaxError, ValueError, ImportError) as exc:
        return [f"cannot build the recipient migration inventory: {exc}"]
    failures: list[str] = []
    for app_name in report.donor.project_apps:
        failures.extend(
            _bound_app_failures(
                report,
                app_name,
                inventory=inventory,
                auth_user_model_override=auth_user_model_override,
                swappable_settings_override=swappable_settings_override,
            )
        )
    return failures


def _bound_app_failures(
    report: WebsiteMigrationReport,
    app_name: str,
    *,
    inventory: dict[str, set[str]],
    auth_user_model_override: str | None,
    swappable_settings_override: dict[str, str] | None = None,
) -> list[str]:
    """Return unresolved dependency failures for one donor app."""
    if report.donor is None or report.recipient is None:
        return []
    app_dir = report.donor.path / app_name
    if not _project_app_has_donor_migrations(app_dir):
        return []
    failures: list[str] = []
    # The carried donor migrations themselves must be visible to the
    # recipient inventory: an edge can resolve while the donor app's own
    # nodes are invisible (for example a markerless migrations package the
    # loader treats as unmigrated), and generating then would overwrite the
    # carried initial instead of appending a delta.
    label = _project_app_label(
        app_dir,
        registration=_donor_app_registration(
            report.donor.path, report.donor.identity.package, app_name
        ),
    )
    present = inventory.get(label, set())
    for migration_name in _donor_migration_names(app_dir):
        if migration_name.removesuffix(".py") not in present:
            failures.append(
                f"{app_name}/{migration_name}: carried donor migration is "
                f"absent from the recipient inventory for app {label!r}; the "
                "recipient loader does not see it, so generation would "
                "overwrite it instead of appending a delta"
            )
    for migration_name in _donor_migration_names(app_dir):
        migration_path = app_dir / "migrations" / migration_name
        try:
            edges = _migration_file_edges(migration_path)
        except (OSError, ValueError) as exc:
            failures.append(f"{app_name}: {exc}")
            continue
        for edge in edges:
            failure = _bound_edge_failure(
                report,
                edge,
                app_name=app_name,
                migration_name=migration_name,
                inventory=inventory,
                auth_user_model_override=auth_user_model_override,
                swappable_settings_override=swappable_settings_override,
            )
            if failure is not None:
                failures.append(failure)
    return failures


def _bound_edge_failure(
    report: WebsiteMigrationReport,
    edge: MigrationDependencyEdge,
    *,
    app_name: str,
    migration_name: str,
    inventory: dict[str, set[str]],
    auth_user_model_override: str | None,
    swappable_settings_override: dict[str, str] | None = None,
) -> str | None:
    """Return the failure for one unresolved edge, or None when it resolves."""
    prefix = f"{app_name}/{migration_name}"
    if edge.kind == "literal":
        # Django resolves the pseudo-names __first__/__latest__ against the
        # target app's graph, so a non-empty inventory satisfies them even
        # though no file carries those names.
        if edge.migration_name in ("__first__", "__latest__") and inventory.get(
            edge.app_label or ""
        ):
            return None
        if edge.migration_name in inventory.get(edge.app_label or "", set()):
            return None
        return (
            f"{prefix}: dependency ({edge.app_label!r}, {edge.migration_name!r}) "
            "does not resolve in the recipient migration inventory"
        )
    setting = edge.model_setting or ""
    target_label = _swappable_target_label(
        report,
        setting,
        auth_user_model_override=auth_user_model_override,
        swappable_settings_override=swappable_settings_override,
    )
    if target_label and inventory.get(target_label):
        return None
    return (
        f"{prefix}: swappable_dependency(settings.{setting}) target app "
        f"{target_label!r} is not installed in the recipient"
    )


def _swappable_target_label(
    report: WebsiteMigrationReport,
    setting: str,
    *,
    auth_user_model_override: str | None,
    swappable_settings_override: dict[str, str] | None = None,
) -> str | None:
    """Return the target app label a swappable edge resolves to, if configured.

    A positive loader verdict carries the active Django settings' dotted
    values, which are authoritative for every swappable setting: an absent
    setting refuses rather than falling back to a static scan across
    settings files the active settings never compose (an inactive
    ``production.py`` override must not veto the active graph). Without a
    loader verdict, the loader's ``auth_user_model`` governs
    ``AUTH_USER_MODEL`` and every other setting resolves from the
    recipient's settings text.
    """
    if report.recipient is None:
        return None
    configured: str | None
    if swappable_settings_override is not None:
        configured = swappable_settings_override.get(setting)
        if configured is None and setting == "AUTH_USER_MODEL":
            configured = auth_user_model_override
    elif setting == "AUTH_USER_MODEL" and auth_user_model_override is not None:
        configured = auth_user_model_override
    else:
        configured = _recipient_setting_string(report.recipient.package_dir, setting)
        if configured is None and setting == "AUTH_USER_MODEL":
            configured = "auth.User"
    if configured and "." in configured:
        return configured.split(".", 1)[0]
    return None


def _validate_project_app_targets(report: WebsiteMigrationReport) -> None:
    """Block before mutation when the app copy, register, or mount cannot run.

    Every donor app's carried Python is syntax-checked, donor migration
    dependency edges are classified statically, an existing recipient
    registration must select the same effective label as the donor's
    migration, and the registration and mount transformations are rendered and
    compiled against the recipient and donor inputs, so a malformed or
    unmountable app is named before any recipient file changes.
    """
    if report.blockers or report.donor is None or report.recipient is None:
        return
    apps = report.donor.project_apps
    if not apps:
        _append_check(
            report,
            name="fresh-first-project-owned-apps",
            status="passed",
            detail="The donor has no project-owned apps to migrate.",
        )
        return

    failures = _donor_project_app_failures(
        report.donor.path, report.donor.identity.package
    )
    try:
        settings_path = report.recipient.package_dir / "settings" / "base.py"
        settings_text = settings_path.read_text()
        failures.extend(_recipient_registration_failures(report, settings_text))
        missing_apps = tuple(
            app_name
            for app_name in apps
            if not _app_already_registered(settings_text, app_name)
        )
        if missing_apps:
            registrations = tuple(
                _donor_app_registration(
                    report.donor.path, report.donor.identity.package, app_name
                )
                for app_name in missing_apps
            )
            compile(
                _render_registered_settings(
                    settings_text, registrations, settings_path
                ),
                str(settings_path),
                "exec",
            )

        donor_urls_path = report.donor.package_dir / "urls.py"
        donor_urls_text = donor_urls_path.read_text()
        apps_to_insert = tuple(
            app_name
            for app_name in apps
            if (report.donor.path / app_name / "urls.py").is_file()
            and not _app_urls_mounted(donor_urls_text, app_name)
        )
        if apps_to_insert:
            compile(
                _render_mounted_urls(donor_urls_text, apps_to_insert),
                str(report.recipient.package_dir / "urls.py"),
                "exec",
            )
    except (OSError, SyntaxError, ValueError) as exc:
        failures.append(str(exc))

    if failures:
        detail = (
            "Project-owned app migration preflight failed: " + "; ".join(failures) + "."
        )
        _append_check(
            report,
            name="fresh-first-project-owned-apps",
            status="failed",
            detail=detail,
        )
        _append_blocker(report, detail)
        return

    _append_check(
        report,
        name="fresh-first-project-owned-apps",
        status="passed",
        detail=(
            f"Validated {len(apps)} project-owned app(s) for copy, registration, "
            f"URL mounting, and migration carry plus delta: {', '.join(apps)}. "
            f"Donor migration carry: {_donor_carry_detail(report.donor.path, report.donor.identity.package)}."
        ),
    )
