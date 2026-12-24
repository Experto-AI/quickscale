"""Managed generated-project regions for module-declared blocks.

The generated project's ``Makefile``, ``.github/workflows/ci.yml``,
``docker-compose.yml``, and ``Dockerfile`` are user-owned.  Each carries one or more
marker-paired managed regions; every installed module's ``project_blocks`` declaration
renders into the matching region, the Dockerfile's frontend regions and the Compose
frontend install render core-owned constant bodies.  Core therefore names no module,
and ``quickscale apply``/``update``/``remove`` refresh the regions from the installed
manifests without rewriting the user-owned lines around them.

Generation emits the same region content the CLI recomputes, so a fresh
project and an applied one agree byte for byte for the same module set and
options.

Regions are delimited by::

    # QuickScale module make targets (managed)
    ...
    # End QuickScale module make targets

The marker's leading whitespace is the region's indentation; rendered content is
indented to match.  A project generated before this contract has no markers, so the
sync leaves it untouched (the contract-vintage step documents the one-time adoption).
A file carrying only one of a pair fails explicitly instead of silently leaving a
half-written region.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from quickscale_core.contracts.module_catalog import MODULE_CATALOG
from quickscale_core.contracts.resolvers import (
    load_module_manifest_with_fallback,
    resolve_manifest_module_options,
)
from quickscale_core.generator.runtime_pins import (
    DJANGO_CI_MATRIX_VERSION,
    POSTGRES_PATCH_VERSION,
    POSTGRES_VERSION,
    PYTHON_PATCH_VERSION,
)

__all__ = [
    "CI_JOBS_REGION_TITLE",
    "CI_TEST_ENV_REGION_TITLE",
    "CI_STEPS_REGION_TITLE",
    "CI_WORKFLOW_RELATIVE_PATH",
    "COMPOSE_FRONTEND_INSTALL_REGION_TITLE",
    "COMPOSE_REGION_TITLE",
    "COMPOSE_RELATIVE_PATH",
    "DOCKERFILE_FRONTEND_BUILD_OUTPUT_REGION_TITLE",
    "DOCKERFILE_FRONTEND_INSTALL_REGION_TITLE",
    "DOCKERFILE_RELATIVE_PATH",
    "MAKEFILE_RELATIVE_PATH",
    "MAKE_REGION_TITLE",
    "PROJECT_BLOCK_TOKENS",
    "REGION_FILE_MISSING",
    "REGION_MARKERS_MALFORMED",
    "REGION_MARKERS_MISSING",
    "REGION_MARKERS_PRESENT",
    "ManagedRegion",
    "ManagedRegionInspection",
    "MissingRegionMarker",
    "ProjectBlockContent",
    "ProjectBlockRegionError",
    "ProjectBlockSyncResult",
    "REGIONS",
    "inspect_project_block_regions",
    "managed_region_paths",
    "region_body_from_text",
    "restore_managed_region_content",
    "strip_managed_region_content",
    "render_project_block_content",
    "sync_project_block_regions",
]

MAKEFILE_RELATIVE_PATH = "Makefile"
CI_WORKFLOW_RELATIVE_PATH = ".github/workflows/ci.yml"
COMPOSE_RELATIVE_PATH = "docker-compose.yml"
DOCKERFILE_RELATIVE_PATH = "Dockerfile"

MAKE_REGION_TITLE = "module make targets"
CI_TEST_ENV_REGION_TITLE = "module CI environment"
CI_STEPS_REGION_TITLE = "module CI steps"
CI_JOBS_REGION_TITLE = "module CI jobs"
COMPOSE_REGION_TITLE = "module environment"
COMPOSE_FRONTEND_INSTALL_REGION_TITLE = "frontend install"
DOCKERFILE_FRONTEND_INSTALL_REGION_TITLE = "frontend install"
DOCKERFILE_FRONTEND_BUILD_OUTPUT_REGION_TITLE = "frontend build output"

#: The core-owned Dockerfile frontend-install region body, verbatim.
_DOCKERFILE_FRONTEND_INSTALL_BODY = """\
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./frontend/
WORKDIR /app/frontend
# Install dependencies with retry logic for network resilience.
# Retry up to 3 times to handle transient registry.npmjs.org slowness/timeouts,
# mirroring the Python dependency step below. pnpm's own fetch timeout/retries
# are also raised so a single slow download does not fail the whole build.
# ``--frozen-lockfile`` requires the committed lockfile to exist and match
# package.json, so the image never resolves versions the project did not pin;
# the COPY above fails the build when the lockfile is missing.
#
# Each attempt is wrapped in `timeout` so a STALLED install (dead socket / hung
# connection that never returns) is killed and retried, instead of hanging the
# whole build forever — pnpm's per-request fetch-timeout does not cover a
# connection that stalls mid-stream, so the retry loop alone is insufficient.
# `--reporter=append-only` emits timestamped progress lines (buildkit logs have
# no TTY, so the default spinner prints almost nothing) — this lets you tell a
# stale build from a progressing one from the log alone.
RUN echo "📦 Installing frontend dependencies..." && \\
    for attempt in 1 2 3; do \\
        echo "  Attempt $attempt of 3 (started $(date -u +%H:%M:%SZ))..." && \\
        timeout 600 pnpm install --config.strict-dep-builds=false --frozen-lockfile \\
            --reporter=append-only \\
            --config.fetch-retries=5 && break; \\
        rc=$?; \\
        if [ $rc -eq 124 ]; then echo "  ⏱️ Attempt $attempt stalled and was killed after 600s"; fi; \\
        if [ $attempt -lt 3 ]; then \\
            echo "  ⚠️ Attempt $attempt failed (rc=$rc), retrying in 5 seconds..." && sleep 5; \\
        else \\
            echo "  ❌ All attempts failed (rc=$rc)" && exit 1; \\
        fi; \\
    done && \\
    echo "✅ Frontend dependencies installed"
"""

#: The core-owned Dockerfile frontend-build-output region body, verbatim.
_DOCKERFILE_FRONTEND_BUILD_OUTPUT_BODY = """\
# Copy the whole frontend build output to static/frontend/ (where STATICFILES_DIRS
# finds it), so every file Vite copies from frontend/public/ (images, icons, fonts,
# manifests) reaches collectstatic without a per-folder list. collectstatic will
# then copy it to staticfiles/ for WhiteNoise in production. The Vite manifest at
# /app/static/frontend/.vite/manifest.json rides along in the same copy: django-vite
# reads it at startup to resolve each page's island entry to its built filename.
RUN echo "📦 Copying frontend assets..."
COPY --from=frontend-builder --chown=django:django /app/static/frontend /app/static/frontend
RUN echo "✅ Frontend assets copied"
"""
#: The core-owned Compose frontend-install region body, verbatim.
_COMPOSE_FRONTEND_INSTALL_BODY = """\
# Use corepack without `enable` because this container runs as non-root.
# `corepack enable` writes to /usr/local/bin and fails with EACCES.
#
# Raise pnpm's fetch retry budget for the same network resilience the
# Dockerfile's frontend-builder stage documents: a single stalled registry
# request otherwise aborts the entire install, leaving `quickscale up`
# with a failed-to-start frontend on constrained links.
command: sh -c "corepack pnpm install --no-frozen-lockfile --config.fetch-retries=5 && corepack pnpm run build && corepack pnpm run dev --host 0.0.0.0"
"""

#: The project-context tokens a declared text block may carry.
PROJECT_BLOCK_TOKENS = frozenset(
    {
        "package_name",
        "postgres_version",
        "postgres_patch_version",
        "python_patch_version",
        "django_ci_version",
    }
)

_TOKEN = re.compile(r"\{([a-z][a-z0-9_]*)\}")


class ProjectBlockRegionError(RuntimeError):
    """A user-owned file carries an incomplete or malformed managed region."""


@dataclass(frozen=True)
class ProjectBlockContent:
    """The rendered content of each generated-project managed region."""

    make: str = ""
    ci_test_env: str = ""
    ci_steps: str = ""
    ci_jobs: str = ""
    compose_environment: str = ""
    compose_frontend_install: str = ""
    dockerfile_frontend_install: str = ""
    dockerfile_frontend_build_output: str = ""


@dataclass(frozen=True)
class ManagedRegion:
    """One marker-paired managed region in a generated user-owned file."""

    relative_path: str
    title: str
    content_attribute: str

    @property
    def start_marker(self) -> str:
        """The region's start marker text."""
        return f"# QuickScale {self.title} (managed)"

    @property
    def end_marker(self) -> str:
        """The region's end marker text."""
        return f"# End QuickScale {self.title}"


#: Every generated-project managed region, in the order a sync visits them.
REGIONS: tuple[ManagedRegion, ...] = (
    ManagedRegion(MAKEFILE_RELATIVE_PATH, MAKE_REGION_TITLE, "make"),
    ManagedRegion(CI_WORKFLOW_RELATIVE_PATH, CI_TEST_ENV_REGION_TITLE, "ci_test_env"),
    ManagedRegion(CI_WORKFLOW_RELATIVE_PATH, CI_STEPS_REGION_TITLE, "ci_steps"),
    ManagedRegion(CI_WORKFLOW_RELATIVE_PATH, CI_JOBS_REGION_TITLE, "ci_jobs"),
    ManagedRegion(COMPOSE_RELATIVE_PATH, COMPOSE_REGION_TITLE, "compose_environment"),
    ManagedRegion(
        COMPOSE_RELATIVE_PATH,
        COMPOSE_FRONTEND_INSTALL_REGION_TITLE,
        "compose_frontend_install",
    ),
    ManagedRegion(
        DOCKERFILE_RELATIVE_PATH,
        DOCKERFILE_FRONTEND_INSTALL_REGION_TITLE,
        "dockerfile_frontend_install",
    ),
    ManagedRegion(
        DOCKERFILE_RELATIVE_PATH,
        DOCKERFILE_FRONTEND_BUILD_OUTPUT_REGION_TITLE,
        "dockerfile_frontend_build_output",
    ),
)

#: A region-bearing file is absent from the project.
REGION_FILE_MISSING = "file_missing"
#: The file carries both markers of the pair, exactly once and in order.
REGION_MARKERS_PRESENT = "present"
#: The file carries neither marker of the pair.
REGION_MARKERS_MISSING = "markers_missing"
#: The file carries a half, duplicate, or out-of-order marker pair.
REGION_MARKERS_MALFORMED = "markers_malformed"


@dataclass(frozen=True)
class ManagedRegionInspection:
    """The marker-presence state of one managed region in a project file."""

    relative_path: str
    title: str
    state: str


@dataclass(frozen=True)
class MissingRegionMarker:
    """One existing file whose region marker pair is absent."""

    relative_path: str
    title: str


@dataclass(frozen=True)
class ProjectBlockSyncResult:
    """The outcome of one managed-region sync.

    Attributes:
        changed: Project-relative paths whose bytes the sync rewrote, sorted.
        missing_markers: Existing files that carry no marker pair for a
            region, in the fixed :data:`REGIONS` order.  Such a file is left
            untouched, so its region cannot be refreshed until the operator
            adds the pair.
    """

    changed: tuple[str, ...] = ()
    missing_markers: tuple[MissingRegionMarker, ...] = ()


def strip_managed_region_content(text: str) -> str:
    """Return *text* with each complete managed region's body removed.

    The marker lines stay, so two versions that differ only in managed region
    content compare equal while any change outside the markers or to the
    marker structure compares different.  This lets recovery distinguish a
    transaction-generated region change from an operator edit to the
    user-owned content around it.
    """
    updated = text
    for region in REGIONS:
        lines = updated.splitlines(keepends=True)
        starts = [
            index
            for index, line in enumerate(lines)
            if line.strip() == region.start_marker
        ]
        ends = [
            index
            for index, line in enumerate(lines)
            if line.strip() == region.end_marker
        ]
        if len(starts) != 1 or len(ends) != 1 or ends[0] <= starts[0]:
            continue
        updated = "".join(lines[: starts[0] + 1] + lines[ends[0] :])
    return updated


def restore_managed_region_content(current: str, baseline: str) -> str:
    """Return *current* with each managed region body replaced by *baseline*'s.

    Outside-region content in *current* is preserved, and the restored
    body lines take the current marker line's ending, so a CRLF file whose
    baseline blob is LF-normalized never gains mixed endings.  The two texts
    must carry the same complete marker pair for every region; a missing or
    malformed region in either side raises instead of guessing, so a caller
    can validate before mutating anything.

    Raises:
        ProjectBlockRegionError: When a region's marker pair is missing,
            duplicated, or out of order in either text.
    """
    updated = current
    for region in REGIONS:
        current_lines = updated.splitlines(keepends=True)
        baseline_lines = baseline.splitlines(keepends=True)
        current_starts = [
            index
            for index, line in enumerate(current_lines)
            if line.strip() == region.start_marker
        ]
        current_ends = [
            index
            for index, line in enumerate(current_lines)
            if line.strip() == region.end_marker
        ]
        baseline_starts = [
            index
            for index, line in enumerate(baseline_lines)
            if line.strip() == region.start_marker
        ]
        baseline_ends = [
            index
            for index, line in enumerate(baseline_lines)
            if line.strip() == region.end_marker
        ]
        if (
            not current_starts
            and not current_ends
            and not baseline_starts
            and not baseline_ends
        ):
            continue
        if (
            len(current_starts) != 1
            or len(current_ends) != 1
            or len(baseline_starts) != 1
            or len(baseline_ends) != 1
            or current_ends[0] <= current_starts[0]
            or baseline_ends[0] <= baseline_starts[0]
        ):
            raise ProjectBlockRegionError(
                f"managed region {region.title!r} is missing or malformed in the "
                "current or baseline file"
            )
        baseline_body = baseline_lines[baseline_starts[0] + 1 : baseline_ends[0]]
        ending = (
            _line_ending(current_lines[current_starts[0]])
            or _line_ending(baseline_lines[baseline_starts[0]])
            or "\n"
        )
        restored_body = [
            f"{line[: len(line) - len(_line_ending(line))]}{ending}"
            if _line_ending(line)
            else f"{line}{ending}"
            for line in baseline_body
        ]
        updated = "".join(
            current_lines[: current_starts[0] + 1]
            + restored_body
            + current_lines[current_ends[0] :]
        )
    return updated


def managed_region_paths() -> tuple[str, ...]:
    """Return the project-relative files that carry managed module regions."""
    return tuple(sorted({region.relative_path for region in REGIONS}))


def _selected_module_names(module_names: Iterable[str] | None) -> list[str]:
    """Return the selected module names in deterministic order."""
    if module_names is None:
        names = [entry.name for entry in MODULE_CATALOG]
    else:
        names = list(module_names)
    return sorted(dict.fromkeys(names))


def _context_tokens(package_name: str) -> dict[str, str]:
    """Return the project-context tokens a declared text block may use."""
    return {
        "package_name": package_name,
        "postgres_version": POSTGRES_VERSION,
        "postgres_patch_version": POSTGRES_PATCH_VERSION,
        "python_patch_version": PYTHON_PATCH_VERSION,
        "django_ci_version": DJANGO_CI_MATRIX_VERSION,
    }


def _substitute_tokens(
    text: str,
    tokens: Mapping[str, str],
    module_name: str,
) -> str:
    """Resolve ``{token}`` references in one module's declared text block.

    Only the project-context tokens documented on
    :class:`~quickscale_core.manifest.schema.ProjectBlocks` are known.  An
    unknown lowercase-brace token fails hard instead of leaking a literal
    placeholder into the generated workflow.

    Raises:
        ValueError: When the text references an unknown token.
    """
    pieces: list[str] = []
    cursor = 0
    for match in _TOKEN.finditer(text):
        # A shell or GitHub expression reference (``${name}``, ``${{ ... }}``)
        # is runtime syntax in the module's own block, not a project token.
        if match.start() > 0 and text[match.start() - 1] == "$":
            continue
        token = match.group(1)
        if token not in PROJECT_BLOCK_TOKENS:
            raise ValueError(
                f"{module_name}.project_blocks references unknown project token "
                f"{{{token}}}; allowed tokens: "
                f"{', '.join(sorted(PROJECT_BLOCK_TOKENS))}"
            )
        pieces.append(text[cursor : match.start()])
        pieces.append(tokens[token])
        cursor = match.end()
    pieces.append(text[cursor:])
    return "".join(pieces)


def _render_make(module_names: list[str]) -> str:
    """Render the managed Makefile region."""
    target_names: list[str] = []
    sections: list[str] = []
    test_env: dict[str, str] = {}
    seen_targets: dict[str, str] = {}
    for module_name in module_names:
        manifest = load_module_manifest_with_fallback(module_name)
        blocks = manifest.project_blocks
        if blocks is None:
            continue
        for target in blocks.make_targets:
            owner = seen_targets.get(target.name)
            if owner is not None:
                raise ValueError(
                    f"make target '{target.name}' is declared by both "
                    f"'{owner}' and '{module_name}'; rename one target"
                )
            seen_targets[target.name] = module_name
            target_names.append(target.name)
        if blocks.make_targets:
            lines = [f"# {module_name} module targets (managed)"]
            for target in blocks.make_targets:
                lines.append(f"{target.name}: ## {target.help}")
                lines.extend(f"\t{line}" for line in target.recipe)
                lines.append("")
            sections.append("\n".join(lines))
        for name, value in blocks.make_test_env.items():
            existing = test_env.get(name)
            if existing is not None and existing != value:
                raise ValueError(
                    f"make test environment variable {name!r} is declared with "
                    f"different values ({existing!r} and {value!r}) by "
                    f"module '{module_name}'"
                )
            test_env[name] = value
    if not target_names and not test_env:
        return ""
    lines = ["# Rendered from each installed module's project_blocks declaration."]
    lines.append(
        "QS_MODULE_PHONY := " + " ".join(target_names)
        if target_names
        else "QS_MODULE_PHONY :="
    )
    if test_env:
        lines.append(
            "QS_TEST_ENV := "
            + " ".join(f"{name}={value}" for name, value in sorted(test_env.items()))
        )
    if sections:
        lines.append("")
        lines.append("\n".join(sections).rstrip("\n"))
    return "\n".join(lines).rstrip("\n") + "\n"


def _render_ci_test_env(module_names: list[str]) -> str:
    """Render the test job's module-declared environment region."""
    entries: dict[str, str] = {}
    for module_name in module_names:
        manifest = load_module_manifest_with_fallback(module_name)
        blocks = manifest.project_blocks
        if blocks is None:
            continue
        for name, value in blocks.ci_test_env.items():
            existing = entries.get(name)
            if existing is not None and existing != value:
                raise ValueError(
                    f"CI test environment variable {name!r} is declared with "
                    f"different values ({existing!r} and {value!r}) by "
                    f"module '{module_name}'"
                )
            entries[name] = value
    if not entries:
        return ""
    return "".join(f'{name}: "{entries[name]}"\n' for name in sorted(entries))


def _render_text_blocks(
    module_names: list[str],
    attribute: str,
    label: str,
    tokens: Mapping[str, str],
) -> str:
    """Render one per-job/per-step CI text-block region."""
    sections: list[str] = []
    for module_name in module_names:
        manifest = load_module_manifest_with_fallback(module_name)
        blocks = manifest.project_blocks
        if blocks is None:
            continue
        text = getattr(blocks, attribute)
        if text is None:
            continue
        resolved = _substitute_tokens(text, tokens, module_name)
        sections.append(f"# {module_name} {label} (managed)\n{resolved.rstrip()}")
    if not sections:
        return ""
    return "\n".join(sections).rstrip("\n") + "\n"


def _render_compose(
    module_names: list[str],
    options: Mapping[str, Mapping[str, Any]],
) -> str:
    """Render the managed Compose backend-environment region."""
    lines: list[str] = []
    seen_names: set[str] = set()
    for module_name in module_names:
        manifest = load_module_manifest_with_fallback(module_name)
        blocks = manifest.project_blocks
        if blocks is None or not blocks.compose_env:
            continue
        resolved = resolve_manifest_module_options(
            module_name, options.get(module_name)
        )
        module_lines: list[str] = []
        for option_name in blocks.compose_env:
            env_name = str(resolved.get(option_name) or "").strip()
            if not env_name or env_name in seen_names:
                continue
            seen_names.add(env_name)
            module_lines.append(f"- {env_name}=${{{env_name}:-}}")
        if module_lines:
            lines.append(f"# {module_name} module environment (managed)")
            lines.extend(module_lines)
    if not lines:
        return ""
    return "\n".join(lines) + "\n"


def render_project_block_content(
    module_names: Iterable[str] | None,
    options: Mapping[str, Mapping[str, Any]] | None = None,
    *,
    package_name: str,
) -> ProjectBlockContent:
    """Render every generated-project managed region for one module set.

    Args:
        module_names: The installed module selection; ``None`` means the whole
            shipped set.
        options: Configured module options keyed by module name; a module
            absent from the mapping resolves against its declared defaults.
        package_name: The generated project's Python package name, substituted
            into ``{package_name}`` references in declared text blocks.

    Returns:
        One rendered block per managed region; a region with no contributing
        module is empty.
    """
    names = _selected_module_names(module_names)
    resolved_options = options or {}
    tokens = _context_tokens(package_name)
    return ProjectBlockContent(
        make=_render_make(names),
        ci_test_env=_render_ci_test_env(names),
        ci_steps=_render_text_blocks(names, "ci_steps", "module CI steps", tokens),
        ci_jobs=_render_text_blocks(names, "ci_jobs", "module CI jobs", tokens),
        compose_environment=_render_compose(names, resolved_options),
        compose_frontend_install=_COMPOSE_FRONTEND_INSTALL_BODY,
        dockerfile_frontend_install=_DOCKERFILE_FRONTEND_INSTALL_BODY,
        dockerfile_frontend_build_output=_DOCKERFILE_FRONTEND_BUILD_OUTPUT_BODY,
    )


def _indent_region(content: str, indent: str) -> list[str]:
    """Return region *content* lines prefixed with *indent* (blank lines stay blank)."""
    if not content:
        return []
    return [f"{indent}{line}" if line.strip() else "" for line in content.splitlines()]


def _marker_indexes(
    lines: list[str], region: ManagedRegion
) -> tuple[list[int], list[int]]:
    """Return the start and end marker line indexes for *region*."""
    start_indexes = [
        index for index, line in enumerate(lines) if line.strip() == region.start_marker
    ]
    end_indexes = [
        index for index, line in enumerate(lines) if line.strip() == region.end_marker
    ]
    return start_indexes, end_indexes


def _classify_region_markers(start_indexes: list[int], end_indexes: list[int]) -> str:
    """Classify one region's marker pair from its observed line indexes."""
    if not start_indexes and not end_indexes:
        return REGION_MARKERS_MISSING
    if (
        len(start_indexes) != 1
        or len(end_indexes) != 1
        or end_indexes[0] <= start_indexes[0]
    ):
        return REGION_MARKERS_MALFORMED
    return REGION_MARKERS_PRESENT


def _locate_region_pair(
    lines: list[str], region: ManagedRegion, relative_path: str
) -> tuple[int, int] | None:
    """Return a complete marker pair's indexes, or ``None`` when both are absent."""
    start_indexes, end_indexes = _marker_indexes(lines, region)
    state = _classify_region_markers(start_indexes, end_indexes)
    if state == REGION_MARKERS_MISSING:
        return None
    if state == REGION_MARKERS_MALFORMED:
        if len(start_indexes) != 1 or len(end_indexes) != 1:
            raise ProjectBlockRegionError(
                f"{relative_path} must carry exactly one '{region.start_marker}' and "
                f"one '{region.end_marker}' marker; found {len(start_indexes)} and "
                f"{len(end_indexes)}"
            )
        raise ProjectBlockRegionError(
            f"{relative_path} carries the '{region.end_marker}' marker before its "
            f"'{region.start_marker}' marker"
        )
    return start_indexes[0], end_indexes[0]


def inspect_project_block_regions(
    project_path: Path | str,
) -> list[ManagedRegionInspection]:
    """Report every managed region's marker-pair presence without raising.

    A file that is absent or that carries no marker pair is reported instead
    of refusing, so a read-only diagnostic can name the regions an existing
    project has not adopted yet.  A malformed pair is reported as
    ``markers_malformed``; the sync raises on the same shape.
    """
    base = Path(project_path)
    texts: dict[str, str | None] = {}
    inspections: list[ManagedRegionInspection] = []
    for region in REGIONS:
        if region.relative_path not in texts:
            path = base / region.relative_path
            texts[region.relative_path] = (
                path.read_text(encoding="utf-8") if path.is_file() else None
            )
        text = texts[region.relative_path]
        if text is None:
            state = REGION_FILE_MISSING
        else:
            start_indexes, end_indexes = _marker_indexes(text.splitlines(), region)
            state = _classify_region_markers(start_indexes, end_indexes)
        inspections.append(
            ManagedRegionInspection(
                relative_path=region.relative_path,
                title=region.title,
                state=state,
            )
        )
    return inspections


def region_body_from_text(text: str, region: ManagedRegion) -> str | None:
    """Return one region's body without its marker lines.

    Returns ``None`` when the file carries neither marker of the pair.  A
    half, duplicate, or out-of-order pair raises, matching the sync's
    refusal: a caller must not hash or compare an ambiguous region.
    """
    pair = _locate_region_pair(text.splitlines(), region, region.relative_path)
    if pair is None:
        return None
    lines = text.splitlines()
    return "\n".join(lines[pair[0] + 1 : pair[1]])


def _line_ending(line: str) -> str:
    """Return the line ending terminating *line*, or ``""`` when it has none."""
    if line.endswith("\r\n"):
        return "\r\n"
    if line.endswith(("\n", "\r")):
        return line[-1]
    return ""


def _splice_one_region(
    content: str,
    region: ManagedRegion,
    rendered: str,
    relative_path: str,
) -> tuple[str, bool]:
    """Splice one region into *content*, returning the new text and change flag.

    Lines are kept with their original terminators, so unchanged lines
    outside the markers keep their exact bytes (a CRLF file stays CRLF
    outside the region); the inserted body and marker lines take the start
    marker line's ending.
    """
    lines = content.splitlines(keepends=True)
    pair = _locate_region_pair(lines, region, relative_path)
    if pair is None:
        return content, False
    start_index, end_index = pair
    start_line = lines[start_index]
    indent = start_line[: len(start_line) - len(start_line.lstrip())]
    ending = _line_ending(start_line) or _line_ending(lines[end_index]) or "\n"
    body = [f"{line}{ending}" for line in _indent_region(rendered, indent)]
    updated = "".join([*lines[:start_index], start_line, *body, *lines[end_index:]])
    return updated, updated != content


def sync_project_block_regions(
    project_path: Path | str,
    content: ProjectBlockContent,
) -> ProjectBlockSyncResult:
    """Refresh every managed region in the generated project's root files.

    A missing file, or a file without the region's marker pair, is left
    untouched: projects generated before the region contract adopt it through
    the recorded contract step, and a project may legitimately have removed a
    user-owned root file.  A file that exists without a pair is reported in
    the result so a caller can surface the one-time adoption it still needs.
    A half-present marker pair fails explicitly.

    Args:
        project_path: Root of the generated project.
        content: The rendered region content.

    Returns:
        The changed project-relative paths and the existing files whose
        marker pairs are absent.

    Raises:
        ProjectBlockRegionError: When a marker pair is incomplete.
        OSError: When a present file cannot be read or written.
    """
    base = Path(project_path)
    changed: set[str] = set()
    missing: list[MissingRegionMarker] = []
    for region in REGIONS:
        path = base / region.relative_path
        if not path.is_file():
            continue
        # Decode the raw bytes so CRLF terminators survive the splice;
        # ``read_text`` would normalize them to LF before we could keep them.
        original = path.read_bytes().decode("utf-8")
        rendered = getattr(content, region.content_attribute)
        pair = _locate_region_pair(original.splitlines(), region, region.relative_path)
        if pair is None:
            missing.append(
                MissingRegionMarker(
                    relative_path=region.relative_path,
                    title=region.title,
                )
            )
            continue
        updated, did_change = _splice_one_region(
            original, region, rendered, region.relative_path
        )
        if did_change:
            path.write_bytes(updated.encode("utf-8"))
            changed.add(region.relative_path)
    return ProjectBlockSyncResult(
        changed=tuple(sorted(changed)),
        missing_markers=tuple(missing),
    )
