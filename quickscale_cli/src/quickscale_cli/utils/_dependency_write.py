"""TOML rewriting helpers for generated-project dependency syncing.
Implementation detail of :mod:`quickscale_cli.utils.module_dependency_sync`; that module re-exports every name defined here (Module Conventions rule 28), so existing import paths and test patch targets keep working.
"""

from __future__ import annotations

import os
import re
import tempfile
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any, Mapping


import quickscale_cli.utils._dependency_io as _dependency_io
import quickscale_core.contracts._adoption_sealed as _adoption_sealed
from quickscale_core.generator.runtime_pins import (
    LOCKSTEP_DISTRIBUTIONS,
    _lockstep_pin,
)
from quickscale_core.version import __version__ as CORE_VERSION


def _extract_version_tuple(spec: str) -> tuple[int, ...] | None:
    """Extract the first comparable version tuple from a Poetry version string."""
    match = _dependency_io._VERSION_PATTERN.search(spec)
    if match is None:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def _prefer_dependency_value(current: Any, candidate: Any) -> Any:
    """Prefer the highest comparable Poetry version string when conflicts appear."""
    if current == candidate:
        return current
    if not isinstance(current, str) or not isinstance(candidate, str):
        return current

    current_version = _extract_version_tuple(current)
    candidate_version = _extract_version_tuple(candidate)
    if current_version is None or candidate_version is None:
        return current
    return candidate if candidate_version > current_version else current


def _render_toml_literal(value: Any) -> str:
    """Serialize a limited TOML literal used for dependency entries."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_render_toml_literal(item) for item in value) + "]"
    if isinstance(value, dict):
        rendered_items = [
            f"{key} = {_render_toml_literal(item)}" for key, item in value.items()
        ]
        return "{" + ", ".join(rendered_items) + "}"
    raise _dependency_io.DependencySyncError(
        f"Unsupported TOML dependency value: {value!r}"
    )


def _write_validated_toml(
    path: Path,
    content: str,
    *,
    on_prepare: Callable[[Path, bytes], None] | None = None,
    on_publish: Callable[[Path, bytes], None] | None = None,
    stage_dir: Path | None = None,
) -> None:
    """Write TOML content only after validating the rewritten document.

    The validated document lands in a fresh temp file first and is moved over
    the target with ``os.replace``, so an interrupted write leaves the original
    file intact instead of truncating it.  ``stage_dir`` places that temp file
    under the owning transaction's staging root (it must be on the same
    filesystem as the target), and ``on_prepare`` records the intended image
    after the stage is written and immediately before the replacement.  The
    staging file takes the target's permission bits before the replacement, so
    a rewrite never changes who can read ``pyproject.toml``.
    """
    try:
        tomllib.loads(content)
    except tomllib.TOMLDecodeError as error:
        raise _dependency_io.DependencySyncError(
            f"Refusing to write invalid TOML to {path}: {error}"
        ) from error

    try:
        mode = path.stat().st_mode & 0o777
    except FileNotFoundError:
        mode = 0o644
    staging_parent = stage_dir if stage_dir is not None else path.parent
    staging_parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=staging_parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        temporary_path.chmod(mode)
        encoded = content.encode("utf-8")
        if on_prepare is not None:
            on_prepare(path, encoded)
        os.replace(temporary_path, path)
        if on_publish is not None:
            on_publish(path, encoded)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


def _append_dependency_entries(
    pyproject_path: Path,
    entries: list[tuple[str, Any]],
    *,
    on_prepare: Callable[[Path, bytes], None] | None = None,
    on_publish: Callable[[Path, bytes], None] | None = None,
    stage_dir: Path | None = None,
) -> None:
    """Append missing dependency entries to `[tool.poetry.dependencies]`."""
    if not entries:
        return

    original = pyproject_path.read_text()
    lines = original.splitlines()
    section_header = "[tool.poetry.dependencies]"
    section_start: int | None = None
    section_end = len(lines)

    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped == section_header:
            section_start = index
            continue
        if (
            section_start is not None
            and stripped.startswith("[")
            and stripped.endswith("]")
        ):
            section_end = index
            break

    if section_start is None:
        raise _dependency_io.DependencySyncError(
            f"Unable to locate [tool.poetry.dependencies] in {pyproject_path}"
        )

    insertion_index = section_end
    while (
        insertion_index > section_start + 1 and lines[insertion_index - 1].strip() == ""
    ):
        insertion_index -= 1

    rendered_entries = [
        f"{dependency_name} = {_render_toml_literal(dependency_value)}"
        for dependency_name, dependency_value in entries
    ]
    updated_lines = (
        lines[:insertion_index]
        + rendered_entries
        + lines[insertion_index:section_end]
        + lines[section_end:]
    )
    _write_validated_toml(
        pyproject_path,
        "\n".join(updated_lines) + "\n",
        on_prepare=on_prepare,
        on_publish=on_publish,
        stage_dir=stage_dir,
    )


def _update_dependency_entries(
    pyproject_path: Path,
    updates: dict[str, Any],
    *,
    on_prepare: Callable[[Path, bytes], None] | None = None,
    on_publish: Callable[[Path, bytes], None] | None = None,
    stage_dir: Path | None = None,
) -> None:
    """Replace existing dependency entries in pyproject.toml with new values.

    Used by the update-path repin mode to replace stale path-style or
    out-of-range version entries with the declared package spec.
    """
    if not updates:
        return

    original = pyproject_path.read_text()
    lines = original.splitlines()
    section_header = "[tool.poetry.dependencies]"
    section_start: int | None = None
    section_end = len(lines)

    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped == section_header:
            section_start = index
            continue
        if (
            section_start is not None
            and stripped.startswith("[")
            and stripped.endswith("]")
        ):
            section_end = index
            break

    if section_start is None:
        raise _dependency_io.DependencySyncError(
            f"Unable to locate [tool.poetry.dependencies] in {pyproject_path}"
        )

    updated_lines = list(lines)
    for dep_name, dep_value in updates.items():
        rendered = _render_toml_literal(dep_value)
        new_line = f"{dep_name} = {rendered}"
        found = False
        for i in range(section_start + 1, section_end):
            stripped = updated_lines[i].strip()
            if stripped.startswith(f"{dep_name} =") or stripped.startswith(
                f"{dep_name}="
            ):
                updated_lines[i] = new_line
                found = True
                break
        if not found:
            # Defensive fallback: append if the key is somehow missing from
            # the section (should not happen when repinning existing entries).
            updated_lines.insert(section_end, new_line)
            section_end += 1

    _write_validated_toml(
        pyproject_path,
        "\n".join(updated_lines) + "\n",
        on_prepare=on_prepare,
        on_publish=on_publish,
        stage_dir=stage_dir,
    )


def _dependency_path_within(
    project_path: Path,
    dependency_value: Any,
    target_root: Path,
) -> bool:
    """Return whether a dependency value points at *target_root* or below it."""
    dependency_path = _resolve_declared_dependency_path(project_path, dependency_value)
    if dependency_path is None:
        return False
    resolved_root = target_root.resolve()
    return dependency_path == resolved_root or resolved_root in dependency_path.parents


def _remove_dependency_entry_lines(
    lines: list[str],
    dependency_name: str,
) -> list[str] | None:
    """Remove an inline dependency assignment or its sub-table, when present.

    Returns ``None`` when the document carries no removable line even though
    its parsed dependency table names the key; the caller turns that into a
    fail-closed error instead of leaving a dangling declaration behind.
    """
    inline_keys = (f"{dependency_name} =", f"{dependency_name}=")
    subtable_headers = {
        f"[tool.poetry.dependencies.{dependency_name}]",
        f'[tool.poetry.dependencies."{dependency_name}"]',
        f"[tool.poetry.dependencies.'{dependency_name}']",
    }
    remaining: list[str] = []
    index = 0
    in_dependencies_table = False
    removed = False

    while index < len(lines):
        stripped = lines[index].strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_dependencies_table = stripped == "[tool.poetry.dependencies]"
            if stripped in subtable_headers:
                removed = True
                index += 1
                while index < len(lines):
                    candidate = lines[index].strip()
                    if candidate.startswith("[") and candidate.endswith("]"):
                        break
                    index += 1
                continue
        if in_dependencies_table and any(
            stripped.startswith(key) for key in inline_keys
        ):
            removed = True
            index += 1
            continue
        remaining.append(lines[index])
        index += 1

    return remaining if removed else None


def _remove_managed_module_path_dependency(
    project_path: Path,
    dependency_name: str | None,
    install_path: Path,
) -> bool:
    """Remove one module's managed path dependency from the project pyproject.

    With a resolved package name, the entry is pruned only when its key matches and its ``path`` resolves to the module's install path.  When the module tree is already absent, the former module root is the remaining identity, so a path at or below it is pruned.  A version pin, a wheel path, or a user replacement from another location is preserved.  Returns True when an entry was removed.
    """
    pyproject_path = project_path / "pyproject.toml"
    if not pyproject_path.exists():
        return False

    project_pyproject = _dependency_io._load_toml_file(pyproject_path)
    project_dependencies = _dependency_io._load_poetry_dependencies(
        pyproject_path, project_pyproject
    )
    if dependency_name is not None:
        candidates = [(dependency_name, project_dependencies.get(dependency_name))]
    else:
        candidates = list(project_dependencies.items())

    matching_names = [
        name
        for name, value in candidates
        if _dependency_path_within(project_path, value, install_path)
    ]
    if not matching_names:
        return False

    lines = pyproject_path.read_text(encoding="utf-8").splitlines()
    for name in matching_names:
        removed_lines = _remove_dependency_entry_lines(lines, name)
        if removed_lines is None:
            raise _dependency_io.DependencySyncError(
                f"Unable to locate the {name!r} dependency entry in "
                f"{pyproject_path}; remove it manually before removing the "
                "module."
            )
        lines = removed_lines
    _write_validated_toml(pyproject_path, "\n".join(lines) + "\n")
    return True


def _resolve_declared_dependency_path(
    install_path: Path, dep_value: Any
) -> Path | None:
    """Return the filesystem path a path-style dependency points at, if any."""
    if not isinstance(dep_value, dict) or "path" not in dep_value:
        return None
    dep_path = Path(dep_value["path"])
    if not dep_path.is_absolute():
        dep_path = (install_path / dep_path).resolve()
    return dep_path


def _is_existing_wheel_path_dependency(base_path: Path, dep_value: Any) -> bool:
    """Return whether a dependency already points at a wheel on disk.

    A generated project may resolve ``quickscale-core`` from a committed
    wheel (``{path = ".quickscale/wheels/...whl"}``) when the version is not
    on PyPI yet.  That is a deliberate local resolution: dependency sync must
    leave the line untouched rather than replace it with an index pin that
    cannot be resolved.
    """
    dep_path = _resolve_declared_dependency_path(base_path, dep_value)
    return (
        dep_path is not None
        and dep_path.is_file()
        and dep_path.suffix.lower() == ".whl"
    )


def _pinned_wheel_file(project_path: Path, dep_value: Any) -> Path | None:
    """Return the on-disk wheel a project dependency entry already pins, if any."""
    dep_path = _resolve_declared_dependency_path(project_path, dep_value)
    if (
        dep_path is not None
        and dep_path.is_file()
        and dep_path.suffix.lower() == ".whl"
    ):
        return dep_path
    return None


_WHEEL_VERSION_PATTERN = re.compile(
    r"^(?:(\d+)!)?(\d+(?:\.\d+)*)"
    r"(?:\.?(alpha|a|beta|b|rc|c|pre|preview)\.?(\d*))?"
    r"(?:\.post\.?(\d*))?"
    r"(?:\.dev\.?(\d*))?"
    r"(?:\+([0-9A-Za-z.]+))?$",
    re.IGNORECASE,
)

_PRE_RELEASE_RANKS = {
    "a": 1,
    "alpha": 1,
    "b": 2,
    "beta": 2,
    "rc": 3,
    "c": 3,
    "pre": 3,
    "preview": 3,
}


def _parse_wheel_version(
    raw: str,
) -> tuple[int, tuple[int, ...], tuple[int, int, int, int]] | None:
    """Parse a wheel version into a PEP 440-ordered comparable key.

    Returns ``(epoch, release, phase)`` where phase orders ``.devN`` before pre-releases (a < b < rc), the final release, then ``.postN``.  Forms outside the pattern — local-version labels and pre-release-plus-post combinations, whose ordering this parser does not implement — return ``None`` and never supersede a pin.
    """
    match = _WHEEL_VERSION_PATTERN.match(raw.strip())
    if match is None:
        return None
    epoch_text, release_text, pre_word, pre_num, post_num, dev_num, local_text = (
        match.groups()
    )
    if local_text is not None or (pre_word is not None and post_num is not None):
        return None
    epoch = int(epoch_text) if epoch_text else 0
    release = tuple(int(part) for part in release_text.split("."))
    has_dev = dev_num is not None
    if pre_word is not None:
        phase = (
            _PRE_RELEASE_RANKS[pre_word.lower()],
            int(pre_num or 0),
            -1 if has_dev else 0,
            int(dev_num or 0),
        )
    elif post_num is not None:
        phase = (5, int(post_num or 0), -1 if has_dev else 0, int(dev_num or 0))
    elif has_dev:
        phase = (0, 0, 0, int(dev_num or 0))
    else:
        phase = (4, 0, 0, 0)
    return (epoch, release, phase)


def _wheel_version_at_least(candidate_raw: str, current_raw: str) -> bool:
    """Return whether a candidate version orders at or after the pinned one."""
    candidate = _parse_wheel_version(candidate_raw)
    current = _parse_wheel_version(current_raw)
    if candidate is None or current is None:
        return False
    width = max(len(candidate[1]), len(current[1]))
    candidate_key = (
        candidate[0],
        candidate[1] + (0,) * (width - len(candidate[1])),
        candidate[2],
    )
    current_key = (
        current[0],
        current[1] + (0,) * (width - len(current[1])),
        current[2],
    )
    return candidate_key >= current_key


def _wheel_filename_version(filename: str) -> str | None:
    """Return the version component of a wheel filename, if it has the shape."""
    parts = filename.split("-")
    if len(parts) < 5 or not filename.lower().endswith(".whl"):
        return None
    return parts[1]


def _wheel_entry_version(dep_value: Any) -> str | None:
    """Return the raw version a wheel-path dependency entry names, if any."""
    if not isinstance(dep_value, dict):
        return None
    raw_path = dep_value.get("path")
    if not isinstance(raw_path, str):
        return None
    return _wheel_filename_version(Path(raw_path).name)


def _wheelhouse_candidates(dependency_name: str, wheelhouse: Path | None) -> list[Path]:
    """Return the wheelhouse wheels matching one distribution name."""
    if wheelhouse is None:
        return []
    normalized_name = re.sub(r"[-_.]+", "_", dependency_name).lower()
    return _dependency_io._find_local_wheel_candidates(wheelhouse, normalized_name)


def _superseding_candidate_wheel(
    dependency_name: str,
    dep_value: Any,
    wheelhouse: Path | None,
) -> Path | None:
    """Return the wheelhouse wheel that supersedes an existing wheel pin.

    A committed wheel pin is a deliberate local resolution, but a staged candidate wheel ordering at or after the pinned wheel (PEP 440) supersedes it: that is how an unpublished version upgrade reaches a wheel-pinned project.  An older candidate — a pre-release of the pinned final, for example — never downgrades an existing pin, a candidate naming the same file needs no repin, and unsupported version forms supersede nothing.  Ambiguous or missing candidates supersede nothing; the resolver raises for those where it applies.
    """
    current_raw = _wheel_entry_version(dep_value)
    if current_raw is None:
        return None
    candidates = _wheelhouse_candidates(dependency_name, wheelhouse)
    if len(candidates) != 1:
        return None
    candidate = candidates[0]
    if candidate.name == Path(str(dep_value.get("path", ""))).name:
        return None
    candidate_raw = _wheel_filename_version(candidate.name)
    if candidate_raw is None:
        return None
    if not _wheel_version_at_least(candidate_raw, current_raw):
        return None
    return candidate


def _accepted_candidate_wheel(
    dependency_name: str,
    pin_values: list[Any],
    wheelhouse: Path | None,
) -> Path | None:
    """Return the staged candidate accepted for every existing pin of a distribution.

    One artifact decision per distribution: the candidate must order at or after every pinned wheel (the pinned file itself reuses trivially).  Anything else — missing, ambiguous, older than some pin, or an unsupported version form — accepts nothing.
    """
    candidates = _wheelhouse_candidates(dependency_name, wheelhouse)
    if len(candidates) != 1:
        return None
    candidate = candidates[0]
    candidate_raw = _wheel_filename_version(candidate.name)
    if candidate_raw is None:
        return None
    for pin_value in pin_values:
        if candidate.name == Path(str(pin_value.get("path", ""))).name:
            continue
        pinned_raw = _wheel_entry_version(pin_value)
        if pinned_raw is None or not _wheel_version_at_least(candidate_raw, pinned_raw):
            return None
    return candidate


def _has_unresolvable_path_dependency(
    install_path: Path,
    module_poetry_deps: Mapping[str, Any],
) -> bool:
    """Return whether any declared path dependency points outside the tree."""
    for dep_value in module_poetry_deps.values():
        dep_path = _resolve_declared_dependency_path(install_path, dep_value)
        if dep_path is not None and not dep_path.exists():
            return True
    return False


#: Distributions shipped from this repository whose module pyproject entries point at sibling paths that do not exist inside a generated project. Their published replacement is the lockstep release spec derived from the running core version.
_LOCKSTEP_PATH_DEPENDENCIES: frozenset[str] = frozenset(LOCKSTEP_DISTRIBUTIONS)


def _wheel_pin_form_enabled() -> bool:
    """Return whether the sealed reader excuses the writer's wheel form."""
    return "wheel_pin" in _adoption_sealed.SEALED_MODULE_MANAGED_EXCEPTIONS


def _published_path_dependency_spec(dep_name: str) -> str | None:
    """Return the published spec for a monorepo path dependency (rule 39).

    Module manifests list dependency names only, and a path-style dependency (``quickscale-core`` or ``quickscale-ui``) is unresolvable inside a generated project, so its replacement spec is the bounded lockstep release spec derived from the running core version.  An unknown path dependency has no published spec.
    """
    if (
        dep_name in _LOCKSTEP_PATH_DEPENDENCIES
        and "lockstep_pin" in _adoption_sealed.SEALED_MODULE_MANAGED_EXCEPTIONS
    ):
        return _lockstep_pin(CORE_VERSION)
    return None


def _resolvable_path_override(
    project_path: Path,
    install_path: Path,
    dep_name: str,
    dep_value: Any,
    wheelhouse: Path | None,
    *,
    on_prepare: Callable[[Path, bytes], None] | None = None,
    on_publish: Callable[[Path, bytes], None] | None = None,
    stage_dir: Path | None = None,
    supersede_wheel_pins: bool,
    project_dependencies: Mapping[str, Any] | None,
    rejected_candidates: frozenset[str],
) -> Any:
    """Return the override for a resolvable path dependency, or ``None``.

    A resolvable path stays untouched unless repin mode allows a staged candidate wheel to supersede an existing wheel pin (a version upgrade reaching a wheel-pinned project through its module trees).  One artifact decision governs the distribution: when the project already pins a wheel the candidate does not supersede (same file, or older than the pinned wheel), reuse that artifact instead of copying over it — the root pin decision already declined the candidate.
    """
    candidate = (
        _superseding_candidate_wheel(dep_name, dep_value, wheelhouse)
        if supersede_wheel_pins
        else None
    )
    if candidate is None or dep_name in rejected_candidates:
        return None
    pinned_wheel = _pinned_wheel_file(
        project_path, (project_dependencies or {}).get(dep_name)
    )
    if pinned_wheel is not None and _wheel_pin_form_enabled():
        pinned_raw = _wheel_filename_version(pinned_wheel.name)
        candidate_raw = _wheel_filename_version(candidate.name)
        if (
            pinned_raw is not None
            and candidate_raw is not None
            and (
                candidate.name == pinned_wheel.name
                or not _wheel_version_at_least(candidate_raw, pinned_raw)
            )
        ):
            return {
                "path": Path(os.path.relpath(pinned_wheel, install_path)).as_posix()
            }
    local_wheel = _dependency_io._resolve_local_wheel_dependency(
        project_path,
        install_path,
        dep_name,
        wheelhouse,
        stage_dir=stage_dir,
        on_prepare=on_prepare,
        on_publish=on_publish,
    )
    if local_wheel is not None and _wheel_pin_form_enabled():
        return local_wheel
    return None


def _build_path_dependency_overrides(
    project_path: Path,
    install_path: Path,
    module_poetry_deps: Mapping[str, Any],
    wheelhouse: Path | None = None,
    *,
    on_prepare: Callable[[Path, bytes], None] | None = None,
    on_publish: Callable[[Path, bytes], None] | None = None,
    stage_dir: Path | None = None,
    supersede_wheel_pins: bool = False,
    project_dependencies: Mapping[str, Any] | None = None,
    rejected_candidates: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Build replacement values for unresolvable path dependencies."""
    overrides: dict[str, Any] = {}
    for dep_name, dep_value in module_poetry_deps.items():
        dep_path = _resolve_declared_dependency_path(install_path, dep_value)
        if dep_path is None:
            continue
        if dep_path.exists():
            override = _resolvable_path_override(
                project_path,
                install_path,
                dep_name,
                dep_value,
                wheelhouse,
                on_prepare=on_prepare,
                on_publish=on_publish,
                stage_dir=stage_dir,
                supersede_wheel_pins=supersede_wheel_pins,
                project_dependencies=project_dependencies,
                rejected_candidates=rejected_candidates,
            )
            if override is not None:
                overrides[dep_name] = override
            continue

        # An unresolvable module dependency reuses the wheel the project already pins when there is one: the project pin is the active artifact decision, so a candidate the root sync declined (older, same-name, or add-only mode) must never overwrite it here.
        pinned_wheel = _pinned_wheel_file(
            project_path, (project_dependencies or {}).get(dep_name)
        )
        if pinned_wheel is not None and _wheel_pin_form_enabled():
            overrides[dep_name] = {
                "path": Path(os.path.relpath(pinned_wheel, install_path)).as_posix()
            }
            continue

        if dep_name not in rejected_candidates:
            local_wheel = _dependency_io._resolve_local_wheel_dependency(
                project_path,
                install_path,
                dep_name,
                wheelhouse,
                stage_dir=stage_dir,
                on_prepare=on_prepare,
                on_publish=on_publish,
            )
            if local_wheel is not None and _wheel_pin_form_enabled():
                overrides[dep_name] = local_wheel
                continue

        spec = _published_path_dependency_spec(dep_name)
        if spec:
            overrides[dep_name] = spec
    return overrides


def _rewrite_dependency_lines(raw_toml: str, overrides: Mapping[str, Any]) -> str:
    """Rewrite matching dependency assignment lines with override values."""
    result_lines: list[str] = []
    for line in raw_toml.splitlines():
        stripped = line.strip()
        matched = False
        for dep_name, spec in overrides.items():
            if stripped.startswith(f"{dep_name} =") or stripped.startswith(
                f"{dep_name}="
            ):
                indent = line[: len(line) - len(line.lstrip())]
                if isinstance(spec, str):
                    rendered_spec = f'"{spec}"'
                else:
                    rendered_spec = _render_toml_literal(spec)
                result_lines.append(f"{indent}{dep_name} = {rendered_spec}")
                matched = True
                break
        if not matched:
            result_lines.append(line)
    return "\n".join(result_lines) + "\n"


def _patch_module_path_dependencies(
    project_path: Path,
    module_options_by_name: Mapping[str, Mapping[str, Any] | None],
    wheelhouse: Path | None = None,
    *,
    on_prepare: Callable[[Path, bytes], None] | None = None,
    on_publish: Callable[[Path, bytes], None] | None = None,
    stage_dir: Path | None = None,
    supersede_wheel_pins: bool = False,
    rejected_candidates: frozenset[str] = frozenset(),
) -> None:
    """Replace unresolvable path deps in embedded module pyproject.toml files.

    When a module's pyproject.toml declares a dependency via a path (e.g.
    ``quickscale-core = {path = "../../quickscale_core", develop = true}``)
    and that path does not exist inside the generated project tree, replace
    it with the dependency's published spec — the lockstep ``quickscale-core``
    or ``quickscale-ui`` pin — or a local wheel so that ``poetry lock`` can
    resolve it.
    """
    project_pyproject_path = project_path / "pyproject.toml"
    current_project_dependencies: Mapping[str, Any] = {}
    if project_pyproject_path.exists():
        current_project_dependencies = _dependency_io._load_poetry_dependencies(
            project_pyproject_path,
            _dependency_io._load_toml_file(project_pyproject_path),
        )
    for module_name in sorted(module_options_by_name):
        install_path = _dependency_io.resolve_embedded_module_install_path(
            project_path, module_name
        )
        if install_path is None:
            continue
        module_pyproject_path = install_path / "pyproject.toml"
        module_pyproject = _dependency_io._load_toml_file(module_pyproject_path)
        module_poetry_deps = _dependency_io._load_poetry_dependencies(
            module_pyproject_path, module_pyproject
        )

        if not _has_unresolvable_path_dependency(
            install_path, module_poetry_deps
        ) and not (
            supersede_wheel_pins
            and any(
                _superseding_candidate_wheel(dep_name, dep_value, wheelhouse)
                is not None
                for dep_name, dep_value in module_poetry_deps.items()
            )
        ):
            continue

        raw_toml = module_pyproject_path.read_text(encoding="utf-8")
        overrides = _build_path_dependency_overrides(
            project_path,
            install_path,
            module_poetry_deps,
            wheelhouse,
            stage_dir=stage_dir,
            on_prepare=on_prepare,
            on_publish=on_publish,
            supersede_wheel_pins=supersede_wheel_pins,
            project_dependencies=current_project_dependencies,
            rejected_candidates=rejected_candidates,
        )
        if overrides:
            _write_validated_toml(
                module_pyproject_path,
                _rewrite_dependency_lines(raw_toml, overrides),
                on_prepare=on_prepare,
                on_publish=on_publish,
                stage_dir=stage_dir,
            )
