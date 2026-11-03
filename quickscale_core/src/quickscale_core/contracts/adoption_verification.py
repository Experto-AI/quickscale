"""Content-check verification for generated-project contract adoption (SA336c).

The helpers here decide which unadopted manual checks a writing command may
defer until after its deterministic write, and which ones must refuse before
mutation.  They combine the core contract declaration, the managed-file path
set, and the region renderer, so the CLI adoption facade stays small and names
no verification mechanism of its own.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

from quickscale_core.contracts.adoption_checks import (
    ContentCheckResult,
    failed_content_checks,
)
from quickscale_core.generator.project_blocks import (
    REGION_MARKERS_PRESENT,
    REGIONS,
    inspect_project_block_regions,
    render_project_block_content,
)
from quickscale_core.manifest import ProjectContractStep
from quickscale_core.project_state_hashes import resolve_managed_file_paths
from quickscale_core.schema.state_schema import QuickScaleState


def rewritten_region_texts(
    state: QuickScaleState,
    *,
    module_names: Iterable[str] | None = None,
) -> dict[tuple[str, str], str]:
    """Return the region body text an apply/update sync writes per region.

    The region sync replaces only the marker-delimited bodies; the lines
    around them stay user-owned.  Rendering the same content the sync will
    write lets the preflight defer a check only when the pending write can
    actually satisfy it.  *module_names* covers the configured set an apply is
    adding before it is recorded in state.
    """
    names = sorted(
        set(module_names) if module_names is not None else set(state.modules)
    )
    options = {
        name: dict(module.options) if isinstance(module.options, Mapping) else {}
        for name, module in state.modules.items()
        if name in names
    }
    content = render_project_block_content(
        names,
        options,
        package_name=state.project.package,
    )
    return {
        (region.relative_path, region.title): getattr(
            content, region.content_attribute, ""
        )
        for region in REGIONS
    }


def present_region_markers(project_path: Path) -> frozenset[tuple[str, str]]:
    """Return the regions whose marker pair the sync can refresh."""
    return frozenset(
        (inspection.relative_path, inspection.title)
        for inspection in inspect_project_block_regions(project_path)
        if inspection.state == REGION_MARKERS_PRESENT
    )


def check_is_deterministically_written(
    failure: ContentCheckResult,
    step: ProjectContractStep,
    *,
    managed_paths: frozenset[str],
    rendered_regions: Mapping[tuple[str, str], str],
    present_regions: frozenset[tuple[str, str]],
) -> bool:
    """Return whether the pending apply/update write can satisfy *failure*.

    An embedded module's source is installed by the update, a managed file is
    rewritten wholesale, and a region check is deferred only while its text
    falls inside a region body whose marker pair exists and the sync therefore
    refreshes.  A check on the user-owned lines around a region, or on a
    region whose markers are absent, is not deferred: the pending write cannot
    install it, so the preflight must refuse before mutation.
    """
    if failure.path.startswith("modules/"):
        return True
    if failure.path in managed_paths:
        return True
    check = step.content_check
    if check is None or check.contains is None:
        return False
    return any(
        region.relative_path == failure.path
        and (region.relative_path, region.title) in present_regions
        and check.contains in rendered_regions[(region.relative_path, region.title)]
        for region in REGIONS
    )


def manual_content_failures(
    state: QuickScaleState,
    project_steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    writes_managed_files: bool,
    include_unadopted: bool,
    region_modules: Iterable[str] | None = None,
) -> tuple[ContentCheckResult, ...]:
    """Return the content checks a command boundary must refuse.

    An adopted step whose check declares ``requires_modules`` is always
    verified: a module-scoped safety contract can be absent while its id is
    recorded (SA336c).  Unadopted checks are returned only with
    *include_unadopted*, so a non-confirming run keeps the vintage-gap
    message instead of a content-check message.

    *writes_managed_files* drops an **unadopted** failure whose target the
    calling apply or update run is about to rewrite; the recorder verifies
    those after the deterministic write.  An unadopted check on an embedded
    module's own source (``modules/...``) is dropped for the same reason: an
    update installs that source after the preflight, and the recorder verifies
    it once the pull has landed, whether or not the step is recorded.  An
    adopted module-scoped check on a managed file or region is never dropped:
    the command's write cannot be assumed to restore it.
    """
    steps = tuple(project_steps)
    adopted = set(state.project.adopted_contract_steps or ())
    failures = failed_content_checks(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=adopted,
        include_adopted_module_checks=True,
    )
    if not include_unadopted:
        failures = tuple(failure for failure in failures if failure.step_id in adopted)
    if writes_managed_files and failures:
        steps_by_id = {step.id: step for step in steps}
        managed_paths = frozenset(
            resolve_managed_file_paths(state.project.package, project_path)
        )
        rendered_regions = rewritten_region_texts(state, module_names=region_modules)
        present_regions = present_region_markers(project_path)
        failures = tuple(
            failure
            for failure in failures
            if not failure.path.startswith("modules/")
            and (
                failure.step_id in adopted
                or not check_is_deterministically_written(
                    failure,
                    steps_by_id[failure.step_id],
                    managed_paths=managed_paths,
                    rendered_regions=rendered_regions,
                    present_regions=present_regions,
                )
            )
        )
    return failures
