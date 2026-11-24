"""Module configuration management for QuickScale projects."""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from quickscale_core.utils.regular_file import read_regular_bytes


class ConfigError(Exception):
    """Raised when ``.quickscale/config.yml`` cannot be parsed or loaded.

    Used as the local error type for the legacy module-tracking file so that
    callers can distinguish configuration problems from generic I/O or YAML
    errors. The unified :class:`quickscale_core.project_state.ProjectStateManager`
    boundary normalizes :class:`ConfigError` into
    :class:`quickscale_core.schema.state_schema.StateError` for CLI surfaces.
    """


def normalize_installed_version(version: str | None) -> str | None:
    """Normalize stored module versions to the embedded manifest form."""
    if version is None:
        return None

    normalized = version.strip()
    if not normalized:
        return None

    if (
        normalized[:1].lower() == "v"
        and len(normalized) > 1
        and normalized[1].isdigit()
    ):
        return normalized[1:]

    return normalized


@dataclass
class ModuleInfo:
    """Information about an installed module"""

    prefix: str
    branch: str
    installed_version: str
    installed_at: str

    def __post_init__(self) -> None:
        normalized = normalize_installed_version(self.installed_version)
        if normalized is not None:
            self.installed_version = normalized

    def to_dict(self) -> dict:
        """Convert to dictionary for YAML serialization"""
        return {
            "prefix": self.prefix,
            "branch": self.branch,
            "installed_version": normalize_installed_version(self.installed_version)
            or self.installed_version,
            "installed_at": self.installed_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ModuleInfo":
        """Create from dictionary loaded from YAML"""
        return cls(
            prefix=data["prefix"],
            branch=data["branch"],
            installed_version=(
                normalize_installed_version(data["installed_version"])
                or data["installed_version"]
            ),
            installed_at=data["installed_at"],
        )


@dataclass
class ModuleConfig:
    """QuickScale module configuration"""

    default_remote: str
    modules: dict[str, ModuleInfo] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Convert to dictionary for YAML serialization"""
        return {
            "default_remote": self.default_remote,
            "modules": {name: info.to_dict() for name, info in self.modules.items()},
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ModuleConfig":
        """Create from dictionary loaded from YAML"""
        modules = {
            name: ModuleInfo.from_dict(info)
            for name, info in data.get("modules", {}).items()
        }
        return cls(default_remote=data["default_remote"], modules=modules)


def get_config_path(project_path: Path | None = None) -> Path:
    """Get the path to the module configuration file"""
    base_path = project_path or Path.cwd()
    return base_path / ".quickscale" / "config.yml"


def load_config(project_path: Path | None = None) -> ModuleConfig:
    """Load module configuration from YAML file.

    Returns the default empty :class:`ModuleConfig` when the file does not
    exist.

    Raises:
        ConfigError: If the file exists but cannot be parsed as YAML,
            or if the YAML structure is not a valid module configuration
            (missing required keys, wrong type, etc.).
        OSError: For I/O or permission errors reading the file. Left to
            propagate unchanged so that callers can distinguish filesystem
            errors from configuration errors.
    """
    config_path = get_config_path(project_path)

    payload = read_regular_bytes(config_path)
    if payload is None:
        # Return default config if file doesn't exist
        return ModuleConfig(
            default_remote="https://github.com/Experto-AI/quickscale.git"
        )

    return load_config_bytes(payload, source=config_path)


def load_config_bytes(
    payload: bytes,
    *,
    source: str | Path = "config.yml",
) -> ModuleConfig:
    """Parse module configuration from already-read bytes."""
    try:
        data = yaml.safe_load(payload.decode("utf-8"))
    except yaml.YAMLError as error:
        raise ConfigError(f"Failed to parse {source}: {error}") from error

    try:
        return ModuleConfig.from_dict(data)
    except (KeyError, TypeError, AttributeError) as error:
        raise ConfigError(
            f"Failed to parse {source}: invalid config structure — {error}"
        ) from error


def save_config(config: ModuleConfig, project_path: Path | None = None) -> None:
    """Save module configuration to YAML file"""
    config_path = get_config_path(project_path)

    # Create .quickscale directory if it doesn't exist
    config_path.parent.mkdir(parents=True, exist_ok=True)

    with open(config_path, "w") as f:
        yaml.dump(config.to_dict(), f, default_flow_style=False, sort_keys=False)


def add_module(
    module_name: str,
    prefix: str,
    branch: str,
    version: str,
    project_path: Path | None = None,
) -> None:
    """Add a module to the configuration"""
    config = load_config(project_path)

    config.modules[module_name] = ModuleInfo(
        prefix=prefix,
        branch=branch,
        installed_version=normalize_installed_version(version) or version,
        installed_at=datetime.now().strftime("%Y-%m-%d"),
    )

    save_config(config, project_path)


def remove_module(module_name: str, project_path: Path | None = None) -> None:
    """Remove a module from the configuration"""
    config = load_config(project_path)

    if module_name in config.modules:
        del config.modules[module_name]
        save_config(config, project_path)


def update_module_version(
    module_name: str, version: str, project_path: Path | None = None
) -> None:
    """Update the installed version of a module"""
    config = load_config(project_path)
    normalized_version = normalize_installed_version(version) or version

    if module_name in config.modules:
        config.modules[module_name].installed_version = normalized_version
        save_config(config, project_path)
