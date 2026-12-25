"""Drift and compatibility diagnostics for the status command.

Implementation detail of :mod:`quickscale_cli.commands.status_command`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import yaml

from quickscale_core.contracts.module_discovery import ModulePresenceRecord
from quickscale_core.manifest import ModuleManifest
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.schema.state_schema import (
    QuickScaleState,
    StateManager,
)


import quickscale_core.project_state_hashes as _project_state_hashes
from quickscale_cli.commands._contract_vintage_support import (
    check_contract_vintage,
    load_declared_project_steps,
    load_direct_upgrade_floor,
)
from quickscale_cli.commands.contract_vintage import (
    recorded_step_content_failures,
    recorded_step_package_proof_failures,
)
import quickscale_cli.commands._status_context as _status_context
import quickscale_core.config as _config
import quickscale_core.schema.state_schema as _state_schema
import quickscale_core.project_state_drift as _project_state_drift
import quickscale_core.contracts.module_discovery as _module_discovery
import quickscale_cli.utils.module_provenance as _module_provenance


def _state_file_has_consolidated_sections(state_dir: Path) -> bool:
    """Check whether ``state.yml`` on disk has consolidated sections.

    Returns True when the state file exists and contains the
    ``managed_files`` section, an explicit empty ``modules`` mapping, or
    modules with consolidated tracking fields
    (``prefix``/``branch``/``installed_at``) — the same authoritative-state
    markers ``ProjectStateManager`` uses.
    """
    state_file = state_dir / "state.yml"
    if not state_file.exists():
        return False
    try:
        with open(state_file) as handle:
            data = yaml.safe_load(handle) or {}
    except yaml.YAMLError, OSError:
        return False

    if not isinstance(data, dict):
        return False

    if "managed_files" in data:
        return True

    modules_data = data.get("modules")
    if modules_data is not None and isinstance(modules_data, dict) and not modules_data:
        # An explicit empty ``modules: {}`` key records "no modules tracked"
        # authoritatively; legacy config.yml must not be read through.
        return True

    if isinstance(modules_data, dict):
        for _name, info in modules_data.items():
            if isinstance(info, dict) and (
                "prefix" in info or "branch" in info or "installed_at" in info
            ):
                return True

    return False


def _legacy_files_present(state_dir: Path) -> list[str]:
    """Return legacy state files that are present on disk."""
    legacy_files: list[str] = []
    config_yml = state_dir / "config.yml"
    file_hashes_yml = state_dir / _project_state_hashes.FILE_HASHES_FILENAME
    if config_yml.exists():
        legacy_files.append("config.yml")
    if file_hashes_yml.exists():
        legacy_files.append(_project_state_hashes.FILE_HASHES_FILENAME)
    return legacy_files


def _module_tracking_diagnostics(
    state: QuickScaleState | None,
) -> tuple[int, int, list[str]]:
    """Return total, consolidated, and incomplete module tracking values."""
    modules = state.modules if state else {}
    needing_consolidation = [
        name for name, module in modules.items() if not module.has_consolidated_tracking
    ]
    total = len(modules)
    return total, total - len(needing_consolidation), sorted(needing_consolidation)


def _filesystem_drift_diagnostics(
    project_path: Path,
    state: QuickScaleState | None,
    state_manager: StateManager,
    presence_records: list[ModulePresenceRecord] | None,
) -> dict[str, list[str]]:
    """Return filesystem drift, including typed incomplete-module states."""
    modules = state.modules if state else {}
    fs_drift = state_manager.verify_filesystem()
    records = presence_records
    if records is None:
        records = _status_context._discover_project_module_presence(
            project_path, list(modules)
        )

    state_module_names = set(modules)
    incomplete = sorted(
        record.name
        for record in records
        if record.name in state_module_names
        and record.state is _module_discovery.ModulePresenceState.INCOMPLETE
    )
    missing = sorted(
        record.name
        for record in records
        if record.name in state_module_names
        and record.state is _module_discovery.ModulePresenceState.ABSENT
    )
    return {
        "orphaned_modules": sorted(fs_drift.get("orphaned_modules", [])),
        "missing_modules": missing,
        "incomplete_modules": incomplete,
    }


def _module_content_drift_diagnostics(
    project_path: Path,
    state: QuickScaleState | None,
) -> list[dict[str, object]]:
    """Return per-module edits against each module's recorded commit tree."""
    if state is None:
        return []
    return [
        {
            "module": drift.module,
            "commit_sha": drift.commit_sha,
            "changed_paths": list(drift.changed_paths),
            "unverifiable_reason": drift.unverifiable_reason,
        }
        for drift in (
            _module_provenance.detect_module_content_drift(
                project_path,
                name,
                module.commit_sha,
            )
            for name, module in sorted(state.modules.items())
        )
    ]


def _region_drift_diagnostics(
    project_path: Path,
    state: QuickScaleState | None,
) -> list[dict[str, object]]:
    """Return managed-region drift, including missing marker pairs.

    The region-bearing root files stay user-owned; only the body between a
    region's marker pair is QuickScale-managed.  The check therefore reports
    an absent or malformed marker pair (the sync cannot refresh it) and a
    body whose hash differs from the recorded one, while an edit outside the
    markers stays clean.
    """
    return [
        {
            "path": drift.relative_path,
            "region": drift.title,
            "state": drift.state,
        }
        for drift in _project_state_hashes.detect_managed_region_drift(
            project_path,
            state.managed_regions if state is not None else {},
        )
    ]


def _version_drift_diagnostics(
    project_state_manager: ProjectStateManager,
) -> list[dict[str, object]]:
    """Return serializable version drift diagnostics."""
    try:
        state = project_state_manager.load_state()
        config = project_state_manager.load_config()
    except (
        _config.ConfigError,
        _state_schema.StateError,
        OSError,
    ):
        state = None
        config = None

    return [
        {
            "module": warning.module,
            "state_version": warning.state_version,
            "config_version": warning.config_version,
        }
        for warning in _project_state_drift.check_version_drift(state, config)
    ]


def _compute_drift_diagnostics(
    project_path: Path,
    state: QuickScaleState | None,
    project_state_manager: ProjectStateManager,
    state_manager: StateManager,
    manifests: dict[str, ModuleManifest] | None = None,
    presence_records: list[ModulePresenceRecord] | None = None,
    contract_manifests: dict[str, ModuleManifest] | None = None,
) -> dict:
    """Compute M2 drift and compatibility diagnostics.

    Returns a dictionary suitable for both text display and JSON serialization.
    The diagnostics cover:

    * ``state_consolidated`` — whether ``state.yml`` on disk carries the
      consolidated sections (``managed_files`` or module tracking fields).
    * ``legacy_files_present`` — which legacy files exist on disk.
    * ``legacy_compat_active`` — whether read-through import from legacy
      files is active (consolidated sections absent and legacy files present).
    * ``module_tracking`` — per-module consolidated tracking status.
    * ``managed_files_consolidated`` — whether the ``managed_files`` section
      is populated in state.
    * ``filesystem_drift`` — orphaned, missing, and incomplete modules.
    * ``managed_file_drift`` — managed files that drifted since last apply.
    * ``region_drift`` — managed regions whose marker pair is absent or
      malformed, or whose body changed since the last capture.
    * ``module_content_drift`` — embedded module edits against each module's
      recorded ``commit_sha`` tree.
    * ``version_drift`` — version disagreements between state and config.
    * ``contract_vintage.content_check_failures`` — recorded manual steps
      whose declared content/hash check no longer verifies.
    * ``contract_vintage.package_proof_failures`` — recorded package steps
      whose current declared/locked/installed pin state no longer proves
      them.
    * ``template_overrides`` — project files that shadow an embedded module's
      template, and likely misplaced copies under a module's app label or
      package name.
    """
    state_dir = project_path / ".quickscale"
    consolidated_on_disk = _state_file_has_consolidated_sections(state_dir)

    # Check which legacy files exist on disk.
    legacy_files_present = _legacy_files_present(state_dir)

    legacy_compat_active = (not consolidated_on_disk) and bool(legacy_files_present)

    # Module tracking completeness.
    (
        module_tracking_total,
        module_tracking_consolidated,
        modules_needing_consolidation,
    ) = _module_tracking_diagnostics(state)

    # Filesystem drift (orphaned/missing/incomplete modules).
    filesystem_drift = _filesystem_drift_diagnostics(
        project_path,
        state,
        state_manager,
        presence_records,
    )

    # Managed files consolidation.
    managed_files_consolidated = bool(state and state.managed_files)

    # Managed file drift.
    managed_drift_records = project_state_manager.detect_managed_file_drift()
    managed_file_drift = [
        {"path": r.path, "expected_hash": r.hash} for r in managed_drift_records
    ]

    # Managed-region drift: marker presence plus body hashes.
    region_drift = _region_drift_diagnostics(project_path, state)

    # Embedded module content drift against each recorded commit_sha.
    module_content_drift = _module_content_drift_diagnostics(project_path, state)

    # Version drift between state and config.
    version_drift = _version_drift_diagnostics(project_state_manager)

    # Contract-vintage check.
    project_contract = state.project.project_contract if state else None
    vintage_manifests = (
        contract_manifests if contract_manifests is not None else manifests
    )
    declared_steps = load_declared_project_steps()
    contract_vintage = check_contract_vintage(
        project_contract,
        vintage_manifests,
        project_steps=declared_steps,
        adopted_steps=(
            state.project.adopted_contract_steps if state is not None else None
        ),
        direct_upgrade_floor=load_direct_upgrade_floor(),
    )
    content_check_failures = recorded_step_content_failures(state, project_path)
    failures_by_step: dict[str, list[dict[str, str]]] = {}
    for failure in content_check_failures:
        failures_by_step.setdefault(failure.step_id, []).append(
            {"path": failure.path, "reason": failure.reason}
        )
    contract_vintage["content_check_failures"] = [
        {"id": step_id, "targets": targets}
        for step_id, targets in failures_by_step.items()
    ]
    contract_vintage["content_check_failure_count"] = len(failures_by_step)
    package_proof_failures = recorded_step_package_proof_failures(state, project_path)
    package_failures_by_step: dict[str, list[dict[str, str]]] = {}
    for failure in package_proof_failures:
        package_failures_by_step.setdefault(failure.step_id, []).append(
            {"path": failure.path, "reason": failure.reason}
        )
    contract_vintage["package_proof_failures"] = [
        {"id": step_id, "targets": targets}
        for step_id, targets in package_failures_by_step.items()
    ]
    contract_vintage["package_proof_failure_count"] = len(package_failures_by_step)
    contract_vintage["has_state"] = state is not None

    return {
        "state_consolidated": consolidated_on_disk,
        "legacy_files_present": legacy_files_present,
        "legacy_compat_active": legacy_compat_active,
        "module_tracking": {
            "total": module_tracking_total,
            "consolidated": module_tracking_consolidated,
            "needs_consolidation": sorted(modules_needing_consolidation),
        },
        "managed_files_consolidated": managed_files_consolidated,
        "filesystem_drift": {
            "orphaned_modules": filesystem_drift["orphaned_modules"],
            "missing_modules": filesystem_drift["missing_modules"],
            "incomplete_modules": filesystem_drift["incomplete_modules"],
        },
        "managed_file_drift": managed_file_drift,
        "region_drift": region_drift,
        "module_content_drift": module_content_drift,
        "version_drift": version_drift,
        "contract_vintage": contract_vintage,
        "template_overrides": _template_override_diagnostics(project_path),
    }


_MODULES_DIRNAME = "modules"
_MODULE_MANIFEST_FILENAME = "module.yml"
_MODULE_SOURCE_DIRNAME = "src"
_MODULE_TEMPLATES_DIRNAME = "templates"
_PROJECT_TEMPLATES_DIRNAME = "templates"


def _run_read_only_git(
    project_path: Path, arguments: list[str]
) -> subprocess.CompletedProcess[bytes]:
    """Run one read-only Git command for the template-override freshness proof."""
    try:
        return subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", *arguments],  # noqa: S607 - PATH-resolved executable by design
            cwd=project_path,
            capture_output=True,
            check=False,
        )
    except OSError as error:
        return subprocess.CompletedProcess(
            args=arguments,
            returncode=127,
            stdout=b"",
            stderr=str(error).encode(),
        )


def _is_git_work_tree(project_path: Path) -> bool:
    """Return whether the project sits inside a Git work tree."""
    return _run_read_only_git(project_path, ["rev-parse", "--git-dir"]).returncode == 0


def _module_source_packages(module_path: Path) -> list[Path]:
    """Return one embedded module's source package directories."""
    source_directory = module_path / _MODULE_SOURCE_DIRNAME
    if not source_directory.is_dir():
        return []
    try:
        return sorted(path for path in source_directory.iterdir() if path.is_dir())
    except OSError:
        return []


def _module_template_files(module_path: Path) -> dict[str, Path]:
    """Map each module template path to its file under one embedded module."""
    templates: dict[str, Path] = {}
    for package_directory in _module_source_packages(module_path):
        templates_directory = package_directory / _MODULE_TEMPLATES_DIRNAME
        if not templates_directory.is_dir():
            continue
        try:
            template_files = sorted(
                path for path in templates_directory.rglob("*") if path.is_file()
            )
        except OSError:
            continue
        for template_file in template_files:
            relative = template_file.relative_to(templates_directory).as_posix()
            templates.setdefault(relative, template_file)
    return templates


def _git_blob(project_path: Path, revision: str, project_relative: str) -> bytes | None:
    """Return one committed file's blob, or ``None`` when Git cannot read it."""
    result = _run_read_only_git(
        project_path, ["show", f"{revision}:{project_relative}"]
    )
    return result.stdout if result.returncode == 0 else None


def _copy_birth_commit(project_path: Path, project_relative: str) -> str | None:
    """Return the newest commit that added the current copy path."""
    result = _run_read_only_git(
        project_path,
        ["log", "--format=%H", "--diff-filter=A", "--", project_relative],
    )
    if result.returncode != 0:
        return None
    commits = [
        line for line in result.stdout.decode("utf-8", "replace").splitlines() if line
    ]
    return commits[0] if commits else None


def _module_template_changed_since_copy(
    project_path: Path,
    project_relative: str,
    module_template: Path,
    *,
    git_available: bool,
) -> bool:
    """Return whether Git proves the module template changed after the copy.

    The baseline is the copy's newest add commit and the commits on the
    ancestry path from it to ``HEAD``: a side branch's unrelated history cannot
    decide the current copy's freshness, and a module-only commit that made the
    two files match is still considered.  The newest commit where the copy's
    blob equalled the module template's blob is the copy's last matching
    version; the copy is behind when the module changed after it.  A copy that
    never matched the module falls back to the module at the copy's birth
    commit.  Comparing committed blobs on both sides keeps line-ending
    conversion from a clean checkout out of the result.  A missing work tree,
    committed copy, history, or blob leaves the override listed without the
    mark instead of guessing.
    """
    if not git_available:
        return False
    try:
        if (project_path / project_relative).read_bytes() == (
            module_template.read_bytes()
        ):
            return False
    except OSError:
        return False

    try:
        module_relative = module_template.relative_to(project_path).as_posix()
    except ValueError:  # pragma: no cover - module templates sit under the project
        return False
    if _git_blob(project_path, "HEAD", project_relative) is None:
        # The override is not committed: there is no baseline to compare.
        return False
    current = _git_blob(project_path, "HEAD", module_relative)
    if current is None:
        return False

    birth = _copy_birth_commit(project_path, project_relative)
    if birth is None:
        return False
    lineage = _run_read_only_git(
        project_path,
        [
            "rev-list",
            "--topo-order",
            "--ancestry-path",
            f"{birth}..HEAD",
            "--",
            project_relative,
            module_relative,
        ],
    )
    if lineage.returncode != 0:
        return False
    candidates = [
        *[
            line
            for line in lineage.stdout.decode("utf-8", "replace").splitlines()
            if line
        ],
        birth,
    ]
    for commit in candidates:
        copy_blob = _git_blob(project_path, commit, project_relative)
        if copy_blob is None:
            continue
        module_blob = _git_blob(project_path, commit, module_relative)
        if module_blob is not None and copy_blob == module_blob:
            return module_blob != current
    birth_module = _git_blob(project_path, birth, module_relative)
    if birth_module is None:
        return False
    return birth_module != current


_APP_LABEL_PATTERN = re.compile(
    r"^\s*label\s*=\s*[\"']([A-Za-z_][A-Za-z0-9_]*)['\"]", re.MULTILINE
)
_QUICKSCALE_MODULE_PACKAGE_PREFIX = "quickscale_modules_"


def _derived_app_label(package_name: str) -> str:
    """Return the app label the package layout declares when apps.py is silent."""
    if package_name.startswith(_QUICKSCALE_MODULE_PACKAGE_PREFIX):
        suffix = package_name[len(_QUICKSCALE_MODULE_PACKAGE_PREFIX) :]
        return f"quickscale_{suffix}"
    return package_name


def _module_app_labels(module_path: Path) -> set[str]:
    """Return the module's Django app labels from apps.py, or its layout."""
    labels: set[str] = set()
    for package_directory in _module_source_packages(module_path):
        try:
            apps_source = (package_directory / "apps.py").read_text(encoding="utf-8")
        except OSError:
            apps_source = ""
        package_labels = set(_APP_LABEL_PATTERN.findall(apps_source))
        labels |= package_labels or {_derived_app_label(package_directory.name)}
    return labels


def _embedded_module_template_index(
    project_path: Path,
) -> tuple[dict[str, tuple[str, Path]], dict[str, set[str]], dict[str, set[str]]]:
    """Index embedded-module template paths, app labels, and package names."""
    module_templates: dict[str, tuple[str, Path]] = {}
    app_labels: dict[str, set[str]] = {}
    module_packages: dict[str, set[str]] = {}
    modules_directory = project_path / _MODULES_DIRNAME
    if not modules_directory.is_dir():
        return module_templates, app_labels, module_packages
    try:
        module_directories = sorted(
            path for path in modules_directory.iterdir() if path.is_dir()
        )
    except OSError:
        return module_templates, app_labels, module_packages
    for module_directory in module_directories:
        if not (module_directory / _MODULE_MANIFEST_FILENAME).is_file():
            continue
        module_name = module_directory.name
        for package_directory in _module_source_packages(module_directory):
            module_packages.setdefault(package_directory.name, set()).add(module_name)
        for label in _module_app_labels(module_directory):
            app_labels.setdefault(label, set()).add(module_name)
        for relative, template_file in _module_template_files(module_directory).items():
            module_templates.setdefault(relative, (module_name, template_file))
    return module_templates, app_labels, module_packages


def _template_entry_owners(
    template_relative: str,
    app_labels: dict[str, set[str]],
    module_packages: dict[str, set[str]],
) -> set[str]:
    """Return the modules whose app label or package matches a path segment."""
    first_segment = template_relative.split("/", 1)[0]
    return module_packages.get(first_segment, set()) | app_labels.get(
        first_segment, set()
    )


def _collect_project_template_entries(
    templates_directory: Path,
) -> tuple[list[str], list[str]]:
    """Return template-relative directory and file paths below one root.

    Linked directories are followed as Django follows them.  Cycle protection
    tracks the resolved directories on each traversal path, so a link back to
    an ancestor stops there while a second logical alias of the same directory
    is still walked under its own logical path.
    """
    directories: list[str] = []
    files: list[str] = []
    pending: list[tuple[Path, frozenset[Path]]] = [(templates_directory, frozenset())]
    while pending:
        directory, ancestors = pending.pop()
        try:
            resolved = directory.resolve()
        except OSError:
            continue
        if resolved in ancestors:
            continue
        child_ancestors = ancestors | {resolved}
        try:
            entries = sorted(directory.iterdir(), key=lambda path: path.name)
        except OSError:
            continue
        for entry in entries:
            relative = entry.relative_to(templates_directory).as_posix()
            if entry.is_dir():
                directories.append(relative)
                pending.append((entry, child_ancestors))
            elif entry.is_file():
                # A dangling link or a non-regular entry resolves to no file,
                # so Django would fall back to the module template.
                files.append(relative)
    return directories, files


def _template_override_entries(
    project_path: Path,
    files: list[str],
    module_templates: dict[str, tuple[str, Path]],
    *,
    git_available: bool,
) -> list[dict[str, object]]:
    """Return project files that exactly match a module template path."""
    overrides: list[dict[str, object]] = []
    for relative in sorted(files):
        module_entry = module_templates.get(relative)
        if module_entry is None:
            continue
        module_name, module_template = module_entry
        overrides.append(
            {
                "path": f"{_PROJECT_TEMPLATES_DIRNAME}/{relative}",
                "module": module_name,
                "differs": _module_template_changed_since_copy(
                    project_path,
                    f"{_PROJECT_TEMPLATES_DIRNAME}/{relative}",
                    module_template,
                    git_available=git_available,
                ),
            }
        )
    return overrides


def _misplaced_template_entries(
    directories: list[str],
    files: list[str],
    module_templates: dict[str, tuple[str, Path]],
    app_labels: dict[str, set[str]],
    module_packages: dict[str, set[str]],
) -> list[dict[str, object]]:
    """Return files and folders under a module path that shadow nothing."""
    override_paths = {relative for relative in files if relative in module_templates}
    misplaced: list[dict[str, object]] = []
    covered: list[str] = []
    for relative in sorted(directories, key=lambda path: path.count("/")):
        if any(relative.startswith(f"{parent}/") for parent in covered):
            continue
        owners = _template_entry_owners(relative, app_labels, module_packages)
        if not owners:
            continue
        if any(path.startswith(f"{relative}/") for path in override_paths):
            continue
        top_segment = relative.split("/", 1)[0]
        has_children = any(
            path.startswith(f"{relative}/") for path in [*directories, *files]
        )
        if top_segment not in module_packages and has_children:
            # A non-empty app-label folder is not itself the mistake; its
            # entries are classified below.
            continue
        misplaced.append(
            {
                "path": f"{_PROJECT_TEMPLATES_DIRNAME}/{relative}",
                "module": sorted(owners)[0],
                "directory": True,
            }
        )
        covered.append(relative)
    for relative in sorted(files):
        if any(relative.startswith(f"{parent}/") for parent in covered):
            continue
        if relative in override_paths:
            continue
        owners = _template_entry_owners(relative, app_labels, module_packages)
        if owners:
            misplaced.append(
                {
                    "path": f"{_PROJECT_TEMPLATES_DIRNAME}/{relative}",
                    "module": sorted(owners)[0],
                    "directory": False,
                }
            )
    misplaced.sort(key=lambda entry: str(entry["path"]))
    return misplaced


def _scan_project_template_overrides(
    project_path: Path,
    module_templates: dict[str, tuple[str, Path]],
    app_labels: dict[str, set[str]],
    module_packages: dict[str, set[str]],
    *,
    git_available: bool,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Classify every project template entry against the embedded modules."""
    templates_directory = project_path / _PROJECT_TEMPLATES_DIRNAME
    if not templates_directory.is_dir():
        return [], []
    directories, files = _collect_project_template_entries(templates_directory)
    overrides = _template_override_entries(
        project_path,
        files,
        module_templates,
        git_available=git_available,
    )
    misplaced = _misplaced_template_entries(
        directories,
        files,
        module_templates,
        app_labels,
        module_packages,
    )
    return overrides, misplaced


def _template_override_diagnostics(
    project_path: Path,
) -> dict[str, list[dict[str, object]]]:
    """List template overrides of embedded modules and likely misplaced copies.

    A project file under ``templates/`` overrides a module template when its
    path below ``templates/`` equals a file path below one of the embedded
    module package's own ``templates/`` directories.  A file or folder under a
    module's app label (read from the embedded ``apps.py``, or derived from its
    package layout) or Python package name that shadows no module template is
    reported as a likely misplaced override, including a folder that is empty
    and a module that ships no templates of its own.  The check is
    informational: it reads files and Git history only.  Linked files and
    directories under ``templates/`` are followed as Django follows them, with
    resolved-path tracking so a link cycle cannot hang the command.
    """
    module_templates, app_labels, module_packages = _embedded_module_template_index(
        project_path
    )
    if not app_labels and not module_packages:
        return {"overrides": [], "misplaced": []}
    overrides, misplaced = _scan_project_template_overrides(
        project_path,
        module_templates,
        app_labels,
        module_packages,
        git_available=_is_git_work_tree(project_path),
    )
    return {"overrides": overrides, "misplaced": misplaced}
