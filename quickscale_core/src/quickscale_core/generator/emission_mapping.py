"""Authoritative theme-to-emitted-path emission mapping.

The template mapping lists every file generation renders from the template
tree, and the theme helpers classify a template's ownership. Both production
generation and the SA66 conformance gate consume it, so a new or renamed
template joins the gate without a second edit.

The dynamic-output owner map names the files the generator writes from data
instead of a template: the lockfile, the island registry, and the family of
one Vite shim per declared island. Generation skips the exact dynamic entries
as template sources and writes the shim family separately, and the
website-migration classifier consumes the same entries so a data-driven
output is never mistaken for a project-owned file (SA498).

This module is generated-code-free: it reads the template tree and returns
paths. Its only QuickScale dependencies are the managed island path constants,
so the vintage gate can execute it against any revision's archived tree.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PurePosixPath

from quickscale_core.generator.island_entries import (
    ISLAND_ENTRIES_RELATIVE_PATH,
    ISLAND_SHIM_DIRECTORY,
)

# ---------------------------------------------------------------------------
# Theme-to-emitted-path routing (consumed by SA66 conformance gate)
# ---------------------------------------------------------------------------

#: Theme prefix -> emitted-project directory mapping.
#: Keys are the directory name under ``themes/``; values are the destination
#: directory in the generated project.
_THEME_DEST_MAP: dict[str, str] = {
    "showcase_react": "frontend",
}

#: Subdirectory re-mappings within a theme's tree.
#: Keys are source subdirectory patterns; values are the complete emitted
#: path relative to the project root (ignoring the theme's root destination,
#: since these subdirectories map to well-known project directories rather
#: than being nested under the theme's root prefix).
_THEME_SUBDIR_MAP: dict[str, str] = {
    "templates": "templates",
    "static": "static",
    "public": "frontend/public",
    "src": "frontend/src",
    "e2e": "frontend/e2e",
}


def _resolve_theme_emitted_path(template_rel: Path) -> str | None:
    """Map a theme template path to its emitted project-relative path.

    Returns ``None`` for theme files that are not directly emitted as
    project files (e.g. non-Jinja2 artifacts only used at scaffold time,
    or the theme README which the generator explicitly skips).
    """
    # template_rel looks like themes/showcase_react/vite.config.ts (no .j2)
    parts = template_rel.parts
    if len(parts) < 3:
        return None
    theme_name = parts[1]
    rest = Path(*parts[2:])

    dest_prefix = _THEME_DEST_MAP.get(theme_name)
    if dest_prefix is None:
        return None

    # Check for a known subdirectory mapping.
    # The subdirectory map gives the COMPLETE emitted paths relative to the
    # project root, so the theme prefix is ignored for these entries --
    # the subdir might map to a totally different location (e.g. theme
    # templates/ goes to project templates/, not frontend/templates/).
    first_segment = rest.parts[0] if rest.parts else ""
    if first_segment in _THEME_SUBDIR_MAP:
        sub_dest = _THEME_SUBDIR_MAP[first_segment]
        suffix = Path(*rest.parts[1:])
        return str(Path(sub_dest) / suffix)

    # Files at the theme root (package.json.j2, tsconfig.json.j2, etc.)
    dest_segments = [seg for seg in [dest_prefix] if seg]
    return str(Path(*dest_segments) / rest)


def _theme_non_jinja_emitted_paths(
    template_root: Path, theme: str = "showcase_react"
) -> dict[str, str]:
    """Return ``{emitted_path: template_root_rel_path}`` for non-Jinja theme files
    that the generator copies as-is.

    Only the ``showcase_react`` theme emits non-Jinja files (TypeScript source
    files, PNG icons, etc.).
    """
    result: dict[str, str] = {}
    # Only the React theme has non-Jinja files that are emitted as project
    # artifacts.  Other themes only carry repo-tracking placeholders.
    if theme != "showcase_react":
        return result
    theme_dir = template_root / "themes" / theme
    if not theme_dir.is_dir():
        return result
    dest_prefix = _THEME_DEST_MAP.get(theme, "")
    for theme_path in sorted(theme_dir.rglob("*")):
        if not theme_path.is_file():
            continue
        # Only include non-Jinja files
        if theme_path.suffix == ".j2":
            continue
        # The generator explicitly skips the theme README
        if theme_path.name == "README.md" and theme_path.parent == theme_dir:
            continue
        rel = theme_path.relative_to(theme_dir)
        first_segment = rel.parts[0] if rel.parts else ""
        if first_segment in _THEME_SUBDIR_MAP:
            sub_dest = _THEME_SUBDIR_MAP[first_segment]
            suffix = Path(*rel.parts[1:])
            emitted = str(Path(sub_dest) / suffix)
        else:
            dest_segments = [seg for seg in [dest_prefix] if seg]
            emitted = str(Path(*dest_segments) / rel)
        # Store the template-root-relative path (includes theme name)
        result[emitted] = f"themes/{theme}/{rel}"
    return result


def _claim_emitted_destination(
    mapping: dict[str, str], emitted: str, stem: str, *, allow_idempotent: bool = False
) -> bool:
    """Record one emitted destination; False when an idempotent entry exists."""
    existing = mapping.get(emitted)
    if existing is None:
        mapping[emitted] = stem
        return True
    if allow_idempotent and existing == stem:
        return False
    raise ValueError(
        f"Duplicate emitted destination {emitted!r}: '{existing}' and '{stem}'"
    )


def _theme_jinja_mapping_entries(
    template_root: Path, theme: str
) -> Iterator[tuple[str, str]]:
    """Yield (emitted path, template stem) for the requested theme's templates."""
    for template_path in sorted(template_root.rglob("*.j2")):
        rel = template_path.relative_to(template_root)
        stem = str(rel)
        name_without_suffix = stem[:-3] if stem.endswith(".j2") else stem
        rel_no_j2 = Path(name_without_suffix)
        parts = rel_no_j2.parts

        if parts[0] != "themes":
            continue
        # Skip templates from non-matching themes
        if len(parts) < 3 or parts[1] != theme:
            continue
        emitted = _resolve_theme_emitted_path(rel_no_j2)
        if emitted is not None:
            yield emitted, stem


def _common_jinja_mapping_entries(template_root: Path) -> Iterator[tuple[str, str]]:
    """Yield (emitted path, template stem) for ``common/`` templates."""
    for template_path in sorted(template_root.rglob("*.j2")):
        rel = template_path.relative_to(template_root)
        stem = str(rel)
        name_without_suffix = stem[:-3] if stem.endswith(".j2") else stem
        parts = Path(name_without_suffix).parts
        if parts[0] != "common":
            continue
        yield str(Path(*parts[1:])), stem


def _root_jinja_emitted_path(
    parts: tuple[str, ...], name_without_suffix: str, package_name: str
) -> str:
    """Return the emitted path of a project_name/, github/, or root template."""
    if parts[0] == "project_name":
        return str(Path(package_name) / Path(*parts[1:]))
    if parts[0] == "github":
        return str(Path(".github") / Path(*parts[1:]))
    return name_without_suffix


def _remaining_jinja_mapping_entries(
    template_root: Path, package_name: str
) -> Iterator[tuple[str, str, tuple[str, ...]]]:
    """Yield (emitted path, template stem, parts) for the remaining templates."""
    for template_path in sorted(template_root.rglob("*.j2")):
        rel = template_path.relative_to(template_root)
        stem = str(rel)
        name_without_suffix = stem[:-3] if stem.endswith(".j2") else stem
        parts = Path(name_without_suffix).parts
        # Skip theme and common — handled in passes 1 and 2
        if parts[0] in ("themes", "common"):
            continue
        yield (
            _root_jinja_emitted_path(parts, name_without_suffix, package_name),
            stem,
            parts,
        )


def _claim_common_entry(
    mapping: dict[str, str],
    theme_claimed: set[str],
    common_claimed: set[str],
    emitted: str,
    stem: str,
) -> None:
    """Claim one common template destination unless a theme already owns it."""
    if emitted in theme_claimed:
        return
    if _claim_emitted_destination(mapping, emitted, stem, allow_idempotent=True):
        common_claimed.add(emitted)


def _claim_remaining_entry(
    mapping: dict[str, str],
    theme_claimed: set[str],
    common_claimed: set[str],
    emitted: str,
    stem: str,
    parts: tuple[str, ...],
) -> None:
    """Claim one remaining template destination under the priority rules."""
    if emitted in theme_claimed:
        return
    # Root-level templates defer to common/ when they map to the same
    # emitted project path; a shadowed root copy never wins.
    if parts[0] not in ("project_name", "github") and emitted in common_claimed:
        return
    _claim_emitted_destination(mapping, emitted, stem, allow_idempotent=True)


# ---------------------------------------------------------------------------
# Dynamic output ownership (consumed by generation and website migration)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DynamicEmissionOwner:
    """One generator-owned output whose file names the template tree cannot list.

    An empty ``suffix`` names one exact emitted file.  A non-empty suffix
    names a managed family: the owning step rewrites the whole directory, so
    every file with that suffix directly under ``path`` is its output and the
    file name itself is data (a declared island tag, for example).
    """

    path: str
    suffix: str
    owner: str
    description: str

    def contains(self, relative_path: str) -> bool:
        """Return whether *relative_path* belongs to this dynamic output."""
        if not self.suffix:
            return relative_path == self.path
        candidate = PurePosixPath(relative_path)
        return candidate.parent == PurePosixPath(self.path) and candidate.name.endswith(
            self.suffix
        )


#: Every dynamically generated output and the generator step that owns it.
#: Generation skips these as template sources; the website-migration
#: classifier consumes the same entries, so a generated shim is classified as
#: generated output instead of falling through to the project-owned root
#: fallback.  One map answers "does generation own this path?" for both.
DYNAMIC_EMISSION_OUTPUTS: tuple[DynamicEmissionOwner, ...] = (
    DynamicEmissionOwner(
        path="poetry.lock",
        suffix="",
        owner="_generate_poetry_lock()",
        description="generated by _generate_poetry_lock()",
    ),
    DynamicEmissionOwner(
        path=ISLAND_ENTRIES_RELATIVE_PATH,
        suffix="",
        owner="sync_island_files()",
        description="generated from each selected module's islands",
    ),
    DynamicEmissionOwner(
        path=ISLAND_SHIM_DIRECTORY,
        suffix=".ts",
        owner="sync_island_files()",
        description="one managed Vite shim per declared island",
    ),
)


def dynamic_emission_owner(relative_path: str) -> DynamicEmissionOwner | None:
    """Return the dynamic output owning *relative_path*, or ``None``."""
    for output in DYNAMIC_EMISSION_OUTPUTS:
        if output.contains(relative_path):
            return output
    return None


def is_dynamic_emission_output(relative_path: str) -> bool:
    """Return whether *relative_path* is a generator-owned dynamic output."""
    return dynamic_emission_owner(relative_path) is not None


def get_generator_emission_mapping(
    template_root: Path,
    *,
    theme: str = "showcase_react",
    package_name: str = "{package}",
    selected_modules: list[str] | None = None,
) -> dict[str, str]:
    """Return ``{emitted_path: template_rel_path}`` for every file the
    generator emits for a given theme and module selection.

    This is the authoritative emission mapping consumed by both production
    generation and the SA66 conformance gate.  Template paths use
    ``{package}`` or ``package_name`` as a placeholder for the generated
    project's Python package name.

    The returned mapping holds exact paths only.  Data-driven output families
    (one Vite shim per declared island) cannot be enumerated from the template
    tree; :func:`dynamic_emission_owner` is their inventory and the
    website-migration classifier consumes it.

    Priority order for conflicting emitted destinations:
        1. Theme-specific templates (always win)
        2. Common templates (only if not claimed by theme)
        3. ``project_name``, ``github``, and root-level templates (only if
           not claimed by theme or common)

    Args:
    ----
        template_root: Path to the generator's templates directory.
        theme: Theme name to use for resolution (default ``showcase_react``).
        package_name: Python package name placeholder.  For conformance
            mapping use the default ``{package}``; for production use the
            actual package name.
        selected_modules: Optional list of selected module names.  After
            SA105, this no longer filters frontend source files — all
            module files are always emitted as dormant entries.  It is
            retained for non-frontend surfaces (e.g. Django settings
            wiring).

    Returns:
    -------
        dict mapping each emitted project-relative path to the source
        template's relative path within the template tree.

    Raises:
    ------
        ValueError: If two different source templates map to the same
            emitted destination.

    """
    mapping: dict[str, str] = {}
    theme_claimed: set[str] = set()
    common_claimed: set[str] = set()

    # ------------------------------------------------------------------
    # Pass 1: Theme-specific .j2 templates (highest priority)
    # ------------------------------------------------------------------
    for emitted, stem in _theme_jinja_mapping_entries(template_root, theme):
        if _claim_emitted_destination(mapping, emitted, stem):
            theme_claimed.add(emitted)

    # ------------------------------------------------------------------
    # Pass 2: Common templates (lower priority than theme, higher than root)
    # ------------------------------------------------------------------
    for emitted, stem in _common_jinja_mapping_entries(template_root):
        _claim_common_entry(mapping, theme_claimed, common_claimed, emitted, stem)

    # ------------------------------------------------------------------
    # Pass 3: All remaining .j2 templates (project_name, github, root-level)
    # ------------------------------------------------------------------
    for emitted, stem, parts in _remaining_jinja_mapping_entries(
        template_root, package_name
    ):
        _claim_remaining_entry(
            mapping, theme_claimed, common_claimed, emitted, stem, parts
        )

    # ------------------------------------------------------------------
    # Pass 4: Non-Jinja theme files copied as-is
    # ------------------------------------------------------------------
    for emitted_path, template_rel in _theme_non_jinja_emitted_paths(
        template_root, theme=theme
    ).items():
        _claim_emitted_destination(mapping, emitted_path, template_rel)

    # ------------------------------------------------------------------
    # Pass 5: Dynamically generated exact outputs (families are owned by
    # ``DYNAMIC_EMISSION_OUTPUTS`` but are not single template paths)
    # ------------------------------------------------------------------
    for output in DYNAMIC_EMISSION_OUTPUTS:
        if not output.suffix:
            mapping[output.path] = f"<dynamic: {output.description}>"

    return mapping


#: Sentinel package name used to separate the package's own output tree from
#: the scaffold-owned destinations when deriving the package-name rule.
_PACKAGE_NAME_PLACEHOLDER = "__quickscale_package__"


def _installed_template_root() -> Path:
    """Return the template directory shipped with the installed core package."""
    import quickscale_core

    return Path(quickscale_core.__file__).parent / "generator" / "templates"


#: Django settings create these project-root directories at runtime; a
#: package with the same name would share (or be deleted through) that path.
_RUNTIME_ROOT_PATTERN = re.compile(r'BASE_DIR\s*/\s*"([a-z][a-z0-9_]*)"')

#: Generated ignore files exclude these root directories, so a package there
#: would be omitted from Git and the Docker build context.
_IGNORE_ROOT_PATTERN = re.compile(r"^/?(?![.*!])([a-z][a-z0-9_]*)/?\s*$", re.MULTILINE)

#: Roots owned by the CLI rather than the generator template tree.
_CLI_OWNED_ROOT_NAMES = frozenset({"modules"})


def _scaffold_runtime_root_names(template_root: Path) -> frozenset[str]:
    names: set[str] = set()
    for template_path in template_root.rglob("*.j2"):
        names.update(
            _RUNTIME_ROOT_PATTERN.findall(
                template_path.read_text(encoding="utf-8", errors="ignore")
            )
        )
    return frozenset(names)


def _scaffold_ignored_root_names(template_root: Path) -> frozenset[str]:
    names: set[str] = set()
    for ignore_name in (".gitignore.j2", ".dockerignore.j2"):
        ignore_path = template_root / ignore_name
        if not ignore_path.is_file():
            continue
        names.update(
            _IGNORE_ROOT_PATTERN.findall(
                ignore_path.read_text(encoding="utf-8", errors="ignore")
            )
        )
    return frozenset(names)


def _derive_scaffold_owned_top_level_names(
    template_root: Path,
    theme: str,
) -> frozenset[str]:
    mapping = get_generator_emission_mapping(
        template_root,
        theme=theme,
        package_name=_PACKAGE_NAME_PLACEHOLDER,
    )
    emitted_names = {
        Path(emitted).parts[0]
        for emitted in mapping
        if Path(emitted).parts[0] != _PACKAGE_NAME_PLACEHOLDER
    }
    return frozenset(
        emitted_names
        | set(_scaffold_runtime_root_names(template_root))
        | set(_scaffold_ignored_root_names(template_root))
        | _CLI_OWNED_ROOT_NAMES
    )


@lru_cache(maxsize=1)
def _installed_scaffold_owned_top_level_names(
    theme: str = "showcase_react",
) -> frozenset[str]:
    """Cache only the installed scaffold, whose template tree is immutable."""
    return _derive_scaffold_owned_top_level_names(_installed_template_root(), theme)


def scaffold_owned_top_level_names(
    template_root: Path | None = None,
    theme: str = "showcase_react",
) -> frozenset[str]:
    """Return top-level generated paths a project package must not claim.

    A package named after one of these destinations shares the scaffold's
    output namespace; ``tests`` even collides on ``tests/__init__.py``.  The
    set is derived from the authoritative emission map with a sentinel package
    name, so adding, renaming or removing a scaffold root updates it without a
    second literal list.

    The installed template tree is immutable and cached.  An explicit
    ``template_root`` is re-derived on every call, so a mutable custom tree
    cannot be served from a stale reservation set.
    """
    if template_root is None:
        return _installed_scaffold_owned_top_level_names(theme)
    return _derive_scaffold_owned_top_level_names(template_root, theme)
