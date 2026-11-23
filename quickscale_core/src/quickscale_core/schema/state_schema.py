"""QuickScale State Schema

Dataclasses and operations for .quickscale/state.yml state tracking.
Implements Terraform-style state management for incremental applies.

Phase 2 (M2) extends the state schema with consolidated sub-sections for
module-tracking metadata (previously in ``config.yml``) and managed-file
drift/hash records (previously in ``file_hashes.yml``).  The new fields
are optional so that existing ``state.yml`` files without consolidated
sections continue to load unchanged.
"""

import os
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from quickscale_core.config import normalize_installed_version
from quickscale_core.contracts.module_options import sanitize_module_options
from quickscale_core.utils.regular_file import (
    ProjectInputError,
    read_regular_bytes,
)


class StateError(Exception):
    """State file operation error"""

    pass


class StateVerificationError(StateError):
    """Publication verification refused the staged state write."""


@dataclass
class ModuleState:
    """State tracking for an embedded module.

    Phase 2 adds optional tracking fields (``prefix``, ``branch``,
    ``installed_at``) that consolidate the module-tracking metadata
    previously stored only in ``.quickscale/config.yml``.  When these
    fields are present the state file is self-contained; when absent the
    unified :class:`~quickscale_core.project_state.ProjectStateManager`
    can read-through import from the legacy config file.
    """

    name: str
    version: str | None = None
    commit_sha: str | None = None
    embedded_at: str = field(default_factory=lambda: datetime.now().isoformat())
    options: dict[str, Any] = field(default_factory=dict)
    # Consolidated tracking fields (from legacy config.yml).
    prefix: str | None = None
    branch: str | None = None
    installed_at: str | None = None

    def __post_init__(self) -> None:
        self.version = normalize_installed_version(self.version)
        self.options = sanitize_module_options(self.name, self.options)

    @property
    def has_consolidated_tracking(self) -> bool:
        """Return True when the module carries full consolidated tracking."""
        return (
            self.prefix is not None
            and self.branch is not None
            and self.installed_at is not None
        )


@dataclass
class ManagedFileRecord:
    """Consolidated managed-file hash record stored inside ``state.yml``.

    This is the state-schema counterpart of
    :class:`~quickscale_core.project_state.ManagedFileHash`.  When the
    ``managed_files`` section is present in ``state.yml`` the separate
    ``file_hashes.yml`` ledger is no longer needed.

    Attributes:
        path: Repo-relative path of the managed file (forward slashes).
        hash: SHA-256 hex digest of the file contents at capture time.
        applied_at: ISO-8601 timestamp when the hash was recorded.

    """

    path: str
    hash: str
    applied_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> dict[str, str]:
        """Return a YAML-friendly dictionary representation."""
        return {
            "path": self.path,
            "hash": self.hash,
            "applied_at": self.applied_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ManagedFileRecord":
        """Build a :class:`ManagedFileRecord` from a YAML mapping."""
        return cls(
            path=str(data["path"]),
            hash=str(data["hash"]),
            applied_at=str(data.get("applied_at", datetime.now().isoformat())),
        )


@dataclass
class ManagedRegionRecord:
    """Hash of one marker-paired managed region's body in ``state.yml``.

    The surrounding file stays user-owned: only the bytes between a region's
    start and end markers are QuickScale-managed, so the record hashes that
    body instead of the whole file.  A local edit inside a region is drift;
    an edit to the user-authored lines around it is not.

    Attributes:
        path: Project-relative path of the region-bearing file.
        region: The region's declared title (its marker identity).
        hash: SHA-256 hex digest of the region body at capture time.
        applied_at: ISO-8601 timestamp when the hash was recorded.
    """

    path: str
    region: str
    hash: str
    applied_at: str = field(default_factory=lambda: datetime.now().isoformat())

    @property
    def key(self) -> str:
        """Return the stable mapping key for this region record."""
        return f"{self.path}::{self.region}"

    def to_dict(self) -> dict[str, str]:
        """Return a YAML-friendly dictionary representation."""
        return {
            "path": self.path,
            "region": self.region,
            "hash": self.hash,
            "applied_at": self.applied_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ManagedRegionRecord":
        """Build a :class:`ManagedRegionRecord` from a YAML mapping."""
        return cls(
            path=str(data["path"]),
            region=str(data["region"]),
            hash=str(data["hash"]),
            applied_at=str(data.get("applied_at", datetime.now().isoformat())),
        )


@dataclass
class ProjectState:
    """State tracking for the generated project.

    SA10.1 adds ``project_contract``: the QuickScale contract version that
    the project was generated (or last applied) against.  Absent on legacy
    state files — loaded as ``None`` for backward compatibility.

    SA207 adds ``adopted_contract_steps``: the ids of the generated-project
    contract steps this project has adopted.  A step that declares an id is
    satisfied only when its id is recorded here, so a project generated
    before the step existed cannot pass on a shared package version alone.
    Absent on older state files — loaded as ``None``.
    """

    slug: str
    package: str
    theme: str
    project_contract: str | None = None
    adopted_contract_steps: list[str] | None = None
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    last_applied: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class QuickScaleState:
    """Complete QuickScale applied state from .quickscale/state.yml.

    Phase 2 adds an optional ``managed_files`` mapping that consolidates
    the managed-file hash ledger into the authoritative state file.  SA336b
    adds ``managed_regions``: the hash of each marker-paired managed region's
    body, so ``quickscale status`` reports a local edit inside a region as
    region drift while leaving the user-authored lines around it alone.
    """

    version: str
    project: ProjectState
    modules: dict[str, ModuleState] = field(default_factory=dict)
    managed_files: dict[str, ManagedFileRecord] = field(default_factory=dict)
    managed_regions: dict[str, ManagedRegionRecord] = field(default_factory=dict)

    @property
    def has_consolidated_modules(self) -> bool:
        """Return True when every module carries consolidated tracking."""
        if not self.modules:
            return True  # vacuously — no modules to track
        return all(m.has_consolidated_tracking for m in self.modules.values())

    @property
    def has_consolidated_managed_files(self) -> bool:
        """Return True when the managed_files section is populated.

        An empty mapping with no legacy ``file_hashes.yml`` on disk is
        considered fully consolidated (there is nothing to import).
        """
        # The presence of the section (even empty) means consolidation
        # has happened.  Callers that need to distinguish "section absent"
        # from "section empty" should check the raw YAML instead.
        return True  # The field always exists; see ProjectStateManager for
        # the on-disk presence check.


def _adopted_contract_steps(
    project_data: dict[str, Any], message: str
) -> list[str] | None:
    """Return validated adopted-contract steps, or None when unset."""
    adopted_steps_raw = project_data.get("adopted_contract_steps")
    if adopted_steps_raw is None:
        return None
    if not isinstance(adopted_steps_raw, list) or any(
        not isinstance(step_id, str) or not step_id for step_id in adopted_steps_raw
    ):
        raise StateError(message)
    return list(adopted_steps_raw)


def _require_project_string(
    project_data: dict[str, Any], key: str, message: str
) -> str:
    """Return a required non-empty project string, or raise StateError."""
    value = project_data.get(key)
    if not isinstance(value, str) or not value:
        raise StateError(message)
    return value


def _parse_state_project(project_data: Any) -> ProjectState:
    """Validate and build the project section of a state file."""
    if not isinstance(project_data, dict):
        raise StateError("'project' in state file must be a mapping")

    if "name" in project_data and (
        "slug" not in project_data or "package" not in project_data
    ):
        raise StateError(
            "Legacy state schema detected (project.name). "
            "This version requires project.slug and project.package. "
            "Regenerate state by re-running 'quickscale apply' with a "
            "quickscale.yml that defines project.slug/project.package."
        )

    project_slug = _require_project_string(
        project_data, "slug", "State file project.slug must be a non-empty string"
    )
    project_package = _require_project_string(
        project_data, "package", "State file project.package must be a non-empty string"
    )
    project_theme = _require_project_string(
        project_data, "theme", "State file project.theme must be a non-empty string"
    )

    adopted_steps = _adopted_contract_steps(
        project_data,
        "State file project.adopted_contract_steps must be a list of non-empty strings",
    )

    return ProjectState(
        slug=project_slug,
        package=project_package,
        theme=project_theme,
        project_contract=project_data.get("project_contract"),
        adopted_contract_steps=adopted_steps,
        created_at=project_data.get("created_at", datetime.now().isoformat()),
        last_applied=project_data.get("last_applied", datetime.now().isoformat()),
    )


def _parse_state_modules(data: dict[str, Any]) -> dict[str, ModuleState]:
    """Validate and build the modules section of a state file."""
    modules_data = data.get("modules", {})
    if not isinstance(modules_data, dict):
        raise StateError("'modules' in state file must be a mapping")

    modules: dict[str, ModuleState] = {}
    for module_name, module_info in modules_data.items():
        if not isinstance(module_info, dict):
            raise StateError(f"Module '{module_name}' state must be a mapping")

        modules[module_name] = ModuleState(
            name=module_name,
            version=normalize_installed_version(module_info.get("version")),
            commit_sha=module_info.get("commit_sha"),
            embedded_at=module_info.get("embedded_at", datetime.now().isoformat()),
            options=sanitize_module_options(
                module_name,
                module_info.get("options") or {},
            ),
            # Phase 2 consolidated tracking fields (optional).
            prefix=module_info.get("prefix"),
            branch=module_info.get("branch"),
            installed_at=module_info.get("installed_at"),
        )
    return modules


def _state_managed_file_record(
    entry: Any, *, file_path: str | None = None
) -> ManagedFileRecord | None:
    """Return one validated managed-file record, or None when unusable."""
    if not isinstance(entry, dict):
        return None
    payload = entry if file_path is None else {**entry, "path": file_path}
    try:
        return ManagedFileRecord.from_dict(payload)
    except KeyError, TypeError, ValueError:
        return None


def _parse_state_managed_files(data: dict[str, Any]) -> dict[str, ManagedFileRecord]:
    """Validate and build the managed-files section of a state file."""
    managed_files: dict[str, ManagedFileRecord] = {}
    managed_files_data = data.get("managed_files")
    if isinstance(managed_files_data, list):
        for entry in managed_files_data:
            record = _state_managed_file_record(entry)
            if record is not None:
                managed_files[record.path] = record
    elif isinstance(managed_files_data, dict):
        for file_path, file_info in managed_files_data.items():
            record = _state_managed_file_record(file_info, file_path=file_path)
            if record is not None:
                managed_files[record.path] = record
    return managed_files


def _state_managed_region_record(
    entry: Any, *, key: str | None = None
) -> ManagedRegionRecord | None:
    """Return one validated managed-region record, or None when unusable."""
    if not isinstance(entry, dict):
        return None
    if key is not None:
        path, _, region = key.partition("::")
        if not path or not region:
            return None
        entry = {**entry, "path": path, "region": region}
    try:
        return ManagedRegionRecord.from_dict(entry)
    except KeyError, TypeError, ValueError:
        return None


def _parse_state_managed_regions(
    data: dict[str, Any],
) -> dict[str, ManagedRegionRecord]:
    """Validate and build the managed-regions section of a state file."""
    managed_regions: dict[str, ManagedRegionRecord] = {}
    managed_regions_data = data.get("managed_regions")
    if isinstance(managed_regions_data, list):
        for entry in managed_regions_data:
            record = _state_managed_region_record(entry)
            if record is not None:
                managed_regions[record.key] = record
    elif isinstance(managed_regions_data, dict):
        for key, entry in managed_regions_data.items():
            record = _state_managed_region_record(entry, key=str(key))
            if record is not None:
                managed_regions[record.key] = record
    return managed_regions


def build_state_payload(
    state: QuickScaleState,
    *,
    include_empty_modules: bool = True,
) -> dict[str, Any]:
    """Build the serialized applied-state mapping shared by the writers.

    ``StateManager.save`` writes this mapping to ``state.yml``, the sole
    applied-state owner; the recovery ledger carries only the resume pointer
    and diagnostic progress.  An explicit (even empty) ``modules`` key is the
    authoritative-state marker that stops legacy read-through import (SA207);
    ``include_empty_modules=False`` preserves the recovery ledger's historical
    omit-when-empty form.
    """
    project_data: dict[str, Any] = {
        "slug": state.project.slug,
        "package": state.project.package,
        "theme": state.project.theme,
        "project_contract": state.project.project_contract,
        "created_at": state.project.created_at,
        "last_applied": state.project.last_applied,
    }
    if state.project.adopted_contract_steps is not None:
        project_data["adopted_contract_steps"] = list(
            state.project.adopted_contract_steps
        )

    data: dict[str, Any] = {
        "version": state.version,
        "project": project_data,
    }

    if state.modules or include_empty_modules:
        data["modules"] = {
            name: {
                k: v
                for k, v in {
                    "version": normalize_installed_version(module.version),
                    "commit_sha": module.commit_sha,
                    "embedded_at": module.embedded_at,
                    "options": (
                        sanitize_module_options(name, module.options)
                        if module.options
                        else None
                    ),
                    "prefix": module.prefix,
                    "branch": module.branch,
                    "installed_at": module.installed_at,
                }.items()
                if v is not None
            }
            for name, module in state.modules.items()
        }

    if state.managed_files:
        data["managed_files"] = [
            record.to_dict() for record in state.managed_files.values()
        ]

    if state.managed_regions:
        data["managed_regions"] = [
            record.to_dict() for record in state.managed_regions.values()
        ]

    return data


def parse_state_document(data: Any) -> QuickScaleState:
    """Build a state object from an already-read YAML mapping.

    Callers that must read a recovery file once (so a path cannot be swapped
    between a validation open and a second open) use this shared parser
    instead of handing the path back to :meth:`StateManager.load`.

    Raises:
        StateError: When *data* is not a mapping or a section is malformed.
    """
    if not isinstance(data, dict):
        raise StateError("State file must be a YAML mapping")
    return QuickScaleState(
        version=data.get("version", "1"),
        project=_parse_state_project(data.get("project", {})),
        modules=_parse_state_modules(data),
        managed_files=_parse_state_managed_files(data),
        managed_regions=_parse_state_managed_regions(data),
    )


class StateManager:
    """Manages state file operations for QuickScale projects"""

    def __init__(self, project_path: Path):
        """Initialize StateManager for a project

        Args:
            project_path: Path to the project root directory

        """
        self.project_path = Path(project_path)
        self.state_dir = self.project_path / ".quickscale"
        self.state_file = self.state_dir / "state.yml"

    def load(self) -> QuickScaleState | None:
        """Load state from .quickscale/state.yml

        Returns:
            QuickScaleState object if state file exists, None otherwise

        Raises:
            StateError: If state file exists but cannot be parsed

        """
        try:
            payload = read_regular_bytes(self.state_file)
            if payload is None:
                return None
            data = yaml.safe_load(payload.decode("utf-8"))
            return parse_state_document(data)
        except yaml.YAMLError as e:
            raise StateError(f"Failed to parse state file: {e}") from e
        except ProjectInputError as e:
            raise StateError(f"Failed to load state: {e}") from e
        except Exception as e:
            raise StateError(f"Failed to load state: {e}") from e

    def save(
        self,
        state: QuickScaleState,
        *,
        payload: dict[str, Any] | None = None,
        verify: Callable[[], None] | None = None,
    ) -> bytes:
        """Save state to .quickscale/state.yml atomically.

        Args:
            state: QuickScaleState object to save.
            payload: The exact mapping to publish; defaults to the state's
                canonical payload.
            verify: Runs after the temporary file is staged and immediately
                before its atomic replacement; a refusal leaves state.yml
                untouched.

        Returns:
            The exact bytes published as state.yml.

        Raises:
            StateVerificationError: If *verify* refuses the publication.
            StateError: If state cannot be saved.
        """
        try:
            # Ensure .quickscale directory exists
            self.state_dir.mkdir(parents=True, exist_ok=True)

            data = payload if payload is not None else build_state_payload(state)

            # Stage the payload in an exclusively created, invocation-owned
            # file.  The mode argument is masked by the operator's umask and
            # any default ACL, exactly like a plain create; no later chmod may
            # widen it, and a shared state.tmp name cannot be another writer's.
            text = yaml.dump(data, default_flow_style=False, sort_keys=False)
            temp_file = None
            descriptor: int | None = None
            for _ in range(8):
                candidate = self.state_dir / (
                    f".{self.state_file.name}.{secrets.token_hex(8)}.tmp"
                )
                try:
                    descriptor = os.open(
                        candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666
                    )
                except FileExistsError:
                    continue
                temp_file = candidate
                break
            if descriptor is None or temp_file is None:
                raise StateError("Unable to stage state.yml: no unique temporary file")
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                    handle.write(text)
            except Exception:
                temp_file.unlink(missing_ok=True)
                raise

            if verify is not None:
                try:
                    verify()
                except Exception as error:
                    temp_file.unlink(missing_ok=True)
                    raise StateVerificationError(str(error)) from error

            try:
                # Atomic rename (POSIX guarantees atomicity)
                temp_file.replace(self.state_file)
            except Exception:
                temp_file.unlink(missing_ok=True)
                raise

            return text.encode("utf-8")

        except StateVerificationError:
            raise
        except Exception as e:
            raise StateError(f"Failed to save state: {e}") from e

    def flush_empty_consolidated_sections(self) -> None:
        """Rewrite state.yml with explicit empty consolidated sections.

        After a removal that empties ``modules`` or ``managed_files``,
        :meth:`save` omits those keys (they are empty collections).  Downstream
        readers use the *absence* of consolidated keys to decide whether
        legacy ``config.yml`` / ``file_hashes.yml`` should be read-through
        imported.  An empty-but-authoritative state file must therefore
        write explicit ``modules: {}`` / ``managed_files: []`` markers so
        that readers can distinguish "M2 has spoken — nothing tracked"
        from "pre-M2 state that never had consolidated sections."

        This is a no-op when the state file already contains explicit
        consolidated keys.
        """
        if not self.state_file.exists():
            return
        try:
            with open(self.state_file) as fh:
                data = yaml.safe_load(fh)
        except (yaml.YAMLError, OSError) as error:
            raise StateError(
                "Failed to read state file while flushing consolidated sections: "
                f"{error}"
            ) from error

        if not isinstance(data, dict):
            raise StateError(
                "State file must be a YAML mapping while flushing consolidated sections"
            )

        needs_write = False
        if "modules" not in data:
            data["modules"] = {}
            needs_write = True
        if "managed_files" not in data:
            data["managed_files"] = []
            needs_write = True

        if not needs_write:
            return

        temp_file = self.state_file.with_suffix(".tmp")
        try:
            with open(temp_file, "w") as fh:
                yaml.dump(data, fh, default_flow_style=False, sort_keys=False)
            temp_file.replace(self.state_file)
        except Exception:
            if temp_file.exists():
                temp_file.unlink()
            raise

    def update(self, state: QuickScaleState) -> None:
        """Update state file with new last_applied timestamp and save

        Args:
            state: QuickScaleState object to update and save

        """
        state.project.last_applied = datetime.now().isoformat()
        self.save(state)

    def verify_filesystem(self) -> dict[str, list[str]]:
        """Verify state matches filesystem and detect drift

        Returns:
            Dictionary with drift information:
            - 'orphaned_modules': Modules in filesystem but not in state
            - 'missing_modules': Modules in state but not in filesystem

        """
        state = self.load()
        if state is None:
            return {"orphaned_modules": [], "missing_modules": []}

        modules_dir = self.project_path / "modules"
        orphaned_modules = []
        missing_modules = []

        # Check for orphaned modules (in filesystem but not in state)
        if modules_dir.exists():
            for module_dir in modules_dir.iterdir():
                if module_dir.is_dir() and module_dir.name not in state.modules:
                    orphaned_modules.append(module_dir.name)

        # Check for missing modules (in state but not in filesystem)
        for module_name in state.modules.keys():
            module_path = modules_dir / module_name
            if not module_path.exists():
                missing_modules.append(module_name)

        return {
            "orphaned_modules": orphaned_modules,
            "missing_modules": missing_modules,
        }
