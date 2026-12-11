#!/usr/bin/env python3
"""
Synchronize registry-bound gates across every generated station.

The registry owns gate membership, gate order, hosted, publish, and local
display metadata, curated Make-target comments, hosted job IDs, Make targets,
publish gate membership, and each gate's generated Make recipe (``make_recipe``).
Only the marked hosted-job, consumer-``needs``, E2E path, and publish-only
gate-step regions are generated in ``verify.yml``/``e2e.yml`` (``publish.yml``
is validated against the publication allowlist, never generated), plus the fully
generated ``scripts/gates.mk`` include, the gate-roster table in
``docs/technical/validation_policy.md``, ``scripts/check_ci_locally.sh``'s
display arms, and the marked gate-help region of the ``Makefile`` help block;
all other workflow, document, script, and Makefile text remains byte-for-byte
untouched.

The catalog, shared loaders, and the E2E, publish, Make-include, docs,
local-arm, Makefile-help, and marked-region projections live in private
``_sync_ci_gate_*`` siblings (SA267, SA275b) and are re-exported here; this
facade keeps the action pins, the hosted-workflow projection they feed, and
the CLI.

A registry gate with a ``make_target`` must either carry a ``make_recipe`` or
be declared in ``HAND_OWNED_MAKE_TARGETS`` (the recipe is a large inline shell
program that cannot be expressed as a registry command list); generation
fails closed otherwise, and the include's per-target comments come from each
gate's registry-owned ``help`` field, falling back to the registry
description.

Exit codes:
    0 - clean (``--check``) or successfully written (``--write``)
    1 - generated text differs from the checked-in file (``--check``)
    2 - malformed input or an invariant violation
"""

from __future__ import annotations

import argparse
import os as os
import re as re
import sys
import tempfile as tempfile
from dataclasses import dataclass as dataclass
from pathlib import Path
from typing import Any

try:
    import yaml as yaml
except ImportError:  # pragma: no cover - Poetry supplies PyYAML
    yaml = None  # type: ignore[assignment]

try:
    from check_gate_parity import SchemaValidationError, _parse_json_strict, _validate_registry
except ImportError:  # pragma: no cover - direct script execution supplies scripts/ on sys.path
    SchemaValidationError = None  # type: ignore[assignment,misc]
    _parse_json_strict = None  # type: ignore[assignment]
    _validate_registry = None  # type: ignore[assignment]

from _sync_ci_gate_catalog import (
    DOCS_TABLE_BEGIN,
    DOCS_TABLE_END,
    E2E_PATHS_BEGIN,
    E2E_PATHS_END,
    EXPECTED_UNOWNED_JOB_IDS,
    FIXED_NEEDS,
    HAND_OWNED_MAKE_TARGETS,
    JOB_BEGIN,
    JOB_END,
    LOCAL_ARMS_BEGIN,
    LOCAL_ARMS_END,
    MAKEFILE_HELP_BEGIN,
    MAKEFILE_HELP_END,
    NEEDS_BEGIN,
    NEEDS_END,
    NEEDS_GATE_IDS,
    PUBLISH_BEGIN,
    PUBLISH_END,
    UNOWNED_JOB_IDS,
    UNOWNED_JOB_RATIONALES,
    VERIFY_UNOWNED_JOB_IDS,
)
from _sync_ci_gate_core import (
    DEFAULT_DOCS,
    DEFAULT_E2E_WORKFLOW,
    DEFAULT_LOCAL_SCRIPT,
    DEFAULT_MAKE_INCLUDE,
    DEFAULT_MAKEFILE,
    DEFAULT_PUBLISH_WORKFLOW,
    DEFAULT_REGISTRY,
    DEFAULT_VERIFY_WORKFLOW,
    DEFAULT_WORKFLOW,
    REPO_ROOT,
    GeneratorError,
    _any_marker_present,
    _atomic_write,
    _check_gate_targets,
    _expected_needs,
    _hosted_gates,
    _job_steps,
    _locate_hosted_job_headers,
    _locate_hosted_jobs,
    _parse_registry,
    _parse_workflow,
    _pins_same_action,
    _print_drift,
    _registry_bindings,
    _render_needs,
    _replace_marked_region,
    _step_matches,
    _sync_needs_markers,
    _top_level_job_headers,
    _validate_unowned_job_rationales,
    _validate_verify_unowned_job_rationales,
)
from _sync_ci_gate_docs import expected_docs_text, sync_docs_table
from _sync_ci_gate_e2e import (
    _expected_e2e_paths,
    expected_e2e_workflow_text,
    sync_e2e_workflow,
)
from _sync_ci_gate_help import (
    expected_local_arms_text,
    expected_makefile_help_text,
    sync_local_arms,
    sync_makefile_help,
)
from _sync_ci_gate_make import (
    MAKE_INCLUDE_HEADER,
    _generated_make_targets,
    _render_make_include,
    sync_make_include,
)
from _sync_ci_gate_postgres import (
    _render_postgres_service,
    _validate_postgres_service,
    _validate_provision_step,
)
from _sync_ci_gate_publish import (
    expected_publish_workflow_text,
    expected_verify_publish_workflow_text,
    sync_publish_workflow,
)
from _sync_ci_gate_regions import _validate_marked_regions

#: The names the facade publishes.  Every non-underscore pre-split definition
#: stays here so a wildcard import keeps the pre-split defined surface, and
#: the underscore-prefixed re-exports are listed so the facade's lint surface
#: and the explicit re-export block agree.  Per decisions.md § Split-Facade
#: Seams a facade re-exports public names only: incidental imported bindings
#: (``os``, ``yaml``, ``Path``, ...) stay module attributes but are
#: deliberately not part of the wildcard surface.
__all__ = [
    "CHECKOUT_COMMENT",
    "CHECKOUT_REF",
    "DEFAULT_DOCS",
    "DEFAULT_E2E_WORKFLOW",
    "DEFAULT_LOCAL_SCRIPT",
    "DEFAULT_MAKE_INCLUDE",
    "DEFAULT_MAKEFILE",
    "DEFAULT_PUBLISH_WORKFLOW",
    "DEFAULT_REGISTRY",
    "DEFAULT_VERIFY_WORKFLOW",
    "DEFAULT_WORKFLOW",
    "DOCS_TABLE_BEGIN",
    "DOCS_TABLE_END",
    "E2E_PATHS_BEGIN",
    "E2E_PATHS_END",
    "EXPECTED_UNOWNED_JOB_IDS",
    "FIXED_NEEDS",
    "GeneratorError",
    "HAND_OWNED_MAKE_TARGETS",
    "INSTALL_POETRY_COMMENT",
    "INSTALL_POETRY_REF",
    "JOB_BEGIN",
    "JOB_END",
    "LOCAL_ARMS_BEGIN",
    "LOCAL_ARMS_END",
    "MAKE_INCLUDE_HEADER",
    "MAKEFILE_HELP_BEGIN",
    "MAKEFILE_HELP_END",
    "NEEDS_BEGIN",
    "NEEDS_END",
    "NEEDS_GATE_IDS",
    "POETRY_VERSION",
    "PUBLISH_BEGIN",
    "PUBLISH_END",
    "REPO_ROOT",
    "SETUP_PYTHON_COMMENT",
    "SETUP_PYTHON_REF",
    "UNOWNED_JOB_IDS",
    "UNOWNED_JOB_RATIONALES",
    "VERIFY_UNOWNED_JOB_IDS",
    "_atomic_write",
    "_bootstrap_job_markers",
    "_expected_e2e_paths",
    "_generated_make_targets",
    "_parse_registry",
    "_parse_workflow",
    "_render_make_include",
    "expected_docs_text",
    "expected_e2e_workflow_text",
    "expected_local_arms_text",
    "expected_makefile_help_text",
    "expected_publish_workflow_text",
    "expected_verify_workflow_text",
    "expected_workflow_text",
    "main",
    "sync_docs_table",
    "sync_e2e_workflow",
    "sync_local_arms",
    "sync_make_include",
    "sync_makefile_help",
    "sync_publish_workflow",
    "sync_verify_workflow",
    "sync_workflow",
]

# SA202 pins every generated job's third-party action to a full commit SHA with
# the human-readable version in a trailing comment, and pins the Poetry release
# the action installs. The comments are YAML comments, so the parsed step value
# is the bare ref while the emitted text carries the version.
CHECKOUT_REF = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
CHECKOUT_COMMENT = "# v7.0.1"
SETUP_PYTHON_REF = "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0"
SETUP_PYTHON_COMMENT = "# v7.1.0"
INSTALL_POETRY_REF = "snok/install-poetry@a783c322200f0519c7926aa6faa857c4e23e9263"
INSTALL_POETRY_COMMENT = "# v1.4.2"
POETRY_VERSION = "2.4.1"


def _expected_action_refs() -> tuple[str, str, str]:
    """Return the pinned action refs in their emitted order."""
    return (CHECKOUT_REF, SETUP_PYTHON_REF, INSTALL_POETRY_REF)


def _resolve_hosted_locations(
    jobs: dict[str, Any],
    bindings: dict[str, tuple[str, str]],
    hosted_gates: list[dict[str, Any]],
    *,
    strict: bool,
    label: str = "verify.yml",
) -> dict[str, str]:
    """Locate the hosted jobs exactly (strict) or by display name (pre-edit)."""
    if strict:
        return {gate_id: bindings[gate_id][0] for gate_id in bindings}
    return _locate_hosted_jobs(jobs, hosted_gates, label, allow_missing=True)


def _validate_hosted_job_set(
    jobs: dict[str, Any], hosted_locations: dict[str, str], label: str = "verify.yml"
) -> None:
    unowned_ids = VERIFY_UNOWNED_JOB_IDS if label == "verify.yml" else UNOWNED_JOB_IDS
    expected_job_ids = unowned_ids | set(hosted_locations.values())
    actual_job_ids = frozenset(jobs)
    if actual_job_ids != expected_job_ids:
        raise GeneratorError(
            f"{label}: unsupported hosted job set: "
            f"expected {sorted(expected_job_ids)!r}, got {sorted(actual_job_ids)!r}"
        )


def _validate_job_step_uses(
    steps: list[dict[str, Any]], job_id: str, *, strict: bool, label: str = "verify.yml"
) -> None:
    expected_refs = _expected_action_refs()
    if strict:
        actual_uses = tuple(step.get("uses") for step in steps if "uses" in step)
        if actual_uses != expected_refs:
            raise GeneratorError(f"{label}: jobs.{job_id} action versions/ordering drifted")
        return
    # Pre-edit, an action pin one release behind the pinned refs is projected
    # by --write rather than rejected; the action identity and its pinned
    # shape must still hold, and post-generation validation requires the
    # facade's exact refs.
    for step, expected_ref in zip(steps, expected_refs):
        if not _pins_same_action(step.get("uses"), expected_ref):
            raise GeneratorError(f"{label}: jobs.{job_id} action versions/ordering drifted")


def _validate_job_step_values(
    steps: list[dict[str, Any]],
    job_id: str,
    spec: dict[str, Any],
    *,
    strict: bool,
    label: str = "verify.yml",
) -> None:
    expected_checkout: dict[str, Any] = {
        "name": "Checkout code",
        "uses": CHECKOUT_REF,
    }
    if spec.get("full_history"):
        expected_checkout["with"] = {"fetch-depth": "0"}
    if not _step_matches(steps[0], expected_checkout, strict=strict):
        raise GeneratorError(f"{label}: jobs.{job_id} checkout step drifted")
    if not _step_matches(
        steps[1],
        {
            "name": "Set up Python 3.14.9",
            "uses": SETUP_PYTHON_REF,
            "with": {"python-version": "3.14.9"},
        },
        strict=strict,
    ):
        raise GeneratorError(f"{label}: jobs.{job_id} Python setup step drifted")
    if not _step_matches(
        steps[2],
        {
            "name": "Install Poetry",
            "uses": INSTALL_POETRY_REF,
            "with": {
                "version": POETRY_VERSION,
                "virtualenvs-create": "true",
                "virtualenvs-in-project": "true",
            },
        },
        strict=strict,
    ):
        raise GeneratorError(f"{label}: jobs.{job_id} Poetry setup step drifted")
    if steps[3] != {"name": "Install dependencies", "run": "poetry install --with dev\n"}:
        raise GeneratorError(f"{label}: jobs.{job_id} dependency step drifted")


def _validate_job_check_step(
    steps: list[dict[str, Any]],
    job_id: str,
    check_step_name: str,
    make_target: str,
    *,
    index: int,
    strict: bool,
    label: str = "verify.yml",
) -> None:
    if steps[index].get("name") != check_step_name or "run" not in steps[index]:
        raise GeneratorError(f"{label}: jobs.{job_id} check step metadata drifted")
    if strict:
        # Owned field: post-generation it must equal the registry binding
        # exactly; pre-edit it may be stale so --write can project it.
        if steps[index].get("run") != f"make {make_target}\n":
            raise GeneratorError(f"{label}: jobs.{job_id} check command drifted")
    elif not isinstance(steps[index].get("run"), str):
        raise GeneratorError(f"{label}: jobs.{job_id} check command is not a string")


def _validate_hosted_jobs(
    jobs: dict[str, Any],
    hosted_locations: dict[str, str],
    bindings: dict[str, tuple[str, str]],
    hosted_gates: list[dict[str, Any]],
    *,
    strict: bool,
    label: str = "verify.yml",
) -> None:
    gate_by_id = {gate["id"]: gate for gate in hosted_gates}
    for gate_id in bindings:
        job_id = hosted_locations.get(gate_id)
        if job_id is None:
            if strict:
                raise GeneratorError(f"{label}: hosted job for {gate_id!r} is missing")
            continue
        job = jobs.get(job_id)
        if not isinstance(job, dict):
            raise GeneratorError(f"{label}: jobs.{job_id} must be a mapping")
        spec = gate_by_id[gate_id]["hosted"]
        make_target = bindings[gate_id][1]
        profile = spec.get("postgres_profile")
        if profile is not None and not isinstance(profile, str):
            raise GeneratorError(f"{label}: gate {gate_id!r} has an invalid postgres_profile")
        if job.get("name") != spec["display_name"] or job.get("runs-on") != "ubuntu-24.04":
            raise GeneratorError(f"{label}: jobs.{job_id} static display metadata drifted")
        steps = _job_steps(job, job_id)
        if strict:
            expected_steps = 6 if profile else 5
            if len(steps) != expected_steps:
                raise GeneratorError(
                    f"{label}: jobs.{job_id} must retain exactly {expected_steps} steps"
                )
            check_index = expected_steps - 1
            if profile is not None:
                _validate_provision_step(steps[4], job_id, profile)
            _validate_postgres_service(job, job_id, profile)
        else:
            # Pre-edit, a profile addition or removal is projected by --write,
            # so the owned provision step and service may still be stale.
            if len(steps) not in {5, 6}:
                raise GeneratorError(f"{label}: jobs.{job_id} must retain five or six steps")
            check_index = len(steps) - 1
        _validate_job_step_uses(steps, job_id, strict=strict, label=label)
        _validate_job_step_values(steps, job_id, spec, strict=strict, label=label)
        _validate_job_check_step(
            steps,
            job_id,
            spec["check_step_name"],
            make_target,
            index=check_index,
            strict=strict,
            label=label,
        )


def _validate_consumer_needs(
    jobs: dict[str, Any],
    hosted_locations: dict[str, str],
    gates: list[dict[str, Any]],
    *,
    strict: bool,
    label: str = "verify.yml",
) -> None:
    expected_needs = _expected_needs(gates)
    for consumer, expected in expected_needs.items():
        job = jobs.get(consumer)
        if not isinstance(job, dict):
            raise GeneratorError(f"{label}: jobs.{consumer} must be a mapping")
        actual = job.get("needs", [])
        if isinstance(actual, str):
            actual_tuple = (actual,)
        elif isinstance(actual, list) and all(isinstance(value, str) for value in actual):
            actual_tuple = tuple(actual)
        else:
            raise GeneratorError(f"{label}: jobs.{consumer}.needs must be a string/list of strings")
        if len(set(actual_tuple)) != len(actual_tuple):
            raise GeneratorError(f"{label}: jobs.{consumer}.needs contains a duplicate predecessor")
        if strict:
            # Owned field: post-generation the needs must match the registry
            # bindings exactly, in order.
            if actual_tuple != expected:
                raise GeneratorError(
                    f"{label}: jobs.{consumer}.needs drifted: expected {list(expected)!r}, "
                    f"got {list(actual_tuple)!r}"
                )
        elif set(actual_tuple) - (set(FIXED_NEEDS) | set(hosted_locations.values())):
            # Pre-edit the generated predecessors may be stale (registry ci_job
            # rename) but must still name real workflow jobs or fixed needs.
            raise GeneratorError(
                f"{label}: jobs.{consumer}.needs contains an unsupported predecessor"
            )


def _validate_workflow_projection(
    text: str, gates: list[dict[str, Any]], *, strict: bool = True, label: str = "verify.yml"
) -> dict[str, Any]:
    """
    Validate the workflow shape and all registry-bound static metadata.

    ``strict=True`` (post-generation) requires the registry's exact hosted job
    IDs, ``needs`` lists, and check commands.  ``strict=False`` (pre-edit)
    locates the hosted jobs by their registry-owned display names so a registry
    ``ci_job`` (F-005) or Make-target edit can be projected by ``--write``;
    static display and step metadata is validated identically in both modes
    except that a stale action pin is tolerated pre-edit, exactly like a stale
    ``needs`` list or check command, so ``--write`` can project a catalog
    refresh into the marked region.
    """
    workflow = _parse_workflow(text, label)
    jobs = workflow.get("jobs")
    if not isinstance(jobs, dict):
        raise GeneratorError(f"{label}: jobs must be a mapping")
    _validate_unowned_job_rationales()
    _validate_verify_unowned_job_rationales()
    hosted_gates = _hosted_gates(gates)
    bindings = _registry_bindings(gates)
    hosted_locations = _resolve_hosted_locations(
        jobs, bindings, hosted_gates, strict=strict, label=label
    )
    _validate_hosted_job_set(jobs, hosted_locations, label)
    _validate_hosted_jobs(
        jobs, hosted_locations, bindings, hosted_gates, strict=strict, label=label
    )
    _validate_consumer_needs(jobs, hosted_locations, gates, strict=strict, label=label)
    return workflow


def _render_job(gate: dict[str, Any], job_id: str, make_target: str) -> str:
    spec = gate["hosted"]
    profile = spec.get("postgres_profile")
    checkout = f"    - name: Checkout code\n      uses: {CHECKOUT_REF} {CHECKOUT_COMMENT}\n" + (
        "      with:\n        fetch-depth: 0\n" if spec.get("full_history") else ""
    )
    services = _render_postgres_service() if profile else ""
    provision = (
        f"    - name: Provision hosted PostgreSQL {profile} profile\n"
        "      run: scripts/provision_ci_postgres.sh hosted-setup --profile "
        f"{profile}\n"
        "\n"
        if profile
        else ""
    )
    return (
        f"  {job_id}:\n"
        f"    name: {spec['display_name']}\n"
        "    runs-on: ubuntu-24.04\n"
        f"{services}"
        "\n"
        "    steps:\n"
        f"{checkout}"
        "\n"
        "    - name: Set up Python 3.14.9\n"
        f"      uses: {SETUP_PYTHON_REF} {SETUP_PYTHON_COMMENT}\n"
        "      with:\n"
        '        python-version: "3.14.9"\n'
        "\n"
        "    - name: Install Poetry\n"
        f"      uses: {INSTALL_POETRY_REF} {INSTALL_POETRY_COMMENT}\n"
        "      with:\n"
        f"        version: {POETRY_VERSION}\n"
        "        virtualenvs-create: true\n"
        "        virtualenvs-in-project: true\n"
        "\n"
        "    - name: Install dependencies\n"
        "      run: |\n"
        "        poetry install --with dev\n"
        "\n"
        f"{provision}"
        f"    - name: {spec['check_step_name']}\n"
        "      run: |\n"
        f"        make {make_target}\n"
    )


def _render_jobs(gates: list[dict[str, Any]]) -> str:
    bindings = _registry_bindings(gates)
    gate_by_id = {gate["id"]: gate for gate in _hosted_gates(gates)}
    return "\n\n".join(
        _render_job(gate_by_id[gate_id], *bindings[gate_id]).rstrip("\n") for gate_id in bindings
    )


def _bootstrap_job_markers(lines: list[str], gates: list[dict[str, Any]]) -> list[str]:
    starts = _locate_hosted_job_headers(lines, _hosted_gates(gates), allow_missing=True)
    if not starts:
        raise GeneratorError("hosted job bootstrap: no registry-owned jobs were found")
    first = starts[0]
    last = starts[-1]
    next_header = next(
        (position for position, _ in _top_level_job_headers(lines) if position > last), len(lines)
    )
    end = next_header
    while end > last and not lines[end - 1].strip():
        end -= 1
    generated = _render_jobs(gates).splitlines(keepends=True)
    generated = [line if line.endswith("\n") else line + "\n" for line in generated]
    return lines[:first] + [JOB_BEGIN + "\n", *generated, JOB_END + "\n"] + lines[end:]


def expected_workflow_text(
    text: str, gates: list[dict[str, Any]], *, label: str = "verify.yml"
) -> str:
    """Return the deterministic hosted-projection workflow text for a registry."""
    _validate_workflow_projection(text, gates, strict=False, label=label)
    lines = text.splitlines(keepends=True)
    if _any_marker_present(lines):
        _validate_marked_regions(lines, gates, label)
    else:
        lines = _bootstrap_job_markers(lines, gates)
        lines = _sync_needs_markers(lines, gates, label)
    lines = _replace_marked_region(
        lines,
        JOB_BEGIN,
        JOB_END,
        [line + "\n" for line in _render_jobs(gates).splitlines()],
        "hosted job region",
    )
    for consumer in NEEDS_BEGIN:
        lines = _replace_marked_region(
            lines,
            NEEDS_BEGIN[consumer],
            NEEDS_END[consumer],
            [_render_needs(gates, consumer) + "\n"],
            f"needs region for {consumer}",
        )
    result = "".join(lines)
    _validate_workflow_projection(result, gates, strict=True, label=label)
    return result


def expected_verify_workflow_text(text: str, gates: list[dict[str, Any]]) -> str:
    """Return verify text with hosted and publish-only gate regions projected."""
    hosted = expected_workflow_text(text, gates, label="verify.yml")
    return expected_verify_publish_workflow_text(hosted, gates)


def sync_workflow(
    path: Path = DEFAULT_VERIFY_WORKFLOW, registry_path: Path = DEFAULT_REGISTRY
) -> tuple[bool, str]:
    """Compute expected verify content and return ``(drift, expected_text)``."""
    try:
        current = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise GeneratorError(f"cannot read workflow {path}: {exc}") from None
    gates = _parse_registry(registry_path)
    expected = expected_verify_workflow_text(current, gates)
    return current != expected, expected


sync_verify_workflow = sync_workflow


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    mode.add_argument(
        "--print-check-targets",
        action="store_true",
        help="print registry-bound check-* Make targets for parse-time Make derivation",
    )
    parser.add_argument(
        "--workflow",
        type=Path,
        default=None,
        help="verify workflow (explicitly selecting this preserves verify-only behavior)",
    )
    parser.add_argument("--e2e-workflow", type=Path, default=None)
    parser.add_argument(
        "--publish-workflow",
        type=Path,
        default=None,
        help="publish release workflow (validated against the publication allowlist)",
    )
    parser.add_argument(
        "--make-include",
        type=Path,
        default=None,
        help="generated Makefile include (explicit selection stays include-only)",
    )
    parser.add_argument(
        "--docs",
        type=Path,
        default=None,
        help="gate-roster table in docs/technical/validation_policy.md "
        "(explicit selection stays docs-only)",
    )
    parser.add_argument(
        "--local-script",
        type=Path,
        default=None,
        help="local CI runner whose gate display arms are generated "
        "(explicit selection stays local-script-only)",
    )
    parser.add_argument(
        "--makefile",
        type=Path,
        default=None,
        help="Makefile whose gate-help region is generated "
        "(explicit selection stays Makefile-only)",
    )
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    return parser.parse_args(argv)


def _selected_explicit_targets(args: argparse.Namespace) -> list[tuple[str, Path, bool, str]]:
    """Return the projections the caller selected explicitly; empty means all."""
    selected: list[tuple[str, Path, bool, str]] = []
    if args.workflow is not None:
        selected.append(("verify.yml", args.workflow, *sync_workflow(args.workflow, args.registry)))
    if args.e2e_workflow is not None:
        selected.append(
            ("e2e.yml", args.e2e_workflow, *sync_e2e_workflow(args.e2e_workflow, args.registry))
        )
    if args.publish_workflow is not None:
        selected.append(
            (
                "publish.yml",
                args.publish_workflow,
                *sync_publish_workflow(args.publish_workflow, args.registry),
            )
        )
    if args.make_include is not None:
        selected.append(
            (
                "scripts/gates.mk",
                args.make_include,
                *sync_make_include(args.make_include, args.registry),
            )
        )
    if args.docs is not None:
        selected.append(
            (
                "docs/technical/validation_policy.md",
                args.docs,
                *sync_docs_table(args.docs, args.registry),
            )
        )
    if args.local_script is not None:
        selected.append(
            (
                "scripts/check_ci_locally.sh",
                args.local_script,
                *sync_local_arms(args.local_script, args.registry),
            )
        )
    if args.makefile is not None:
        selected.append(
            (
                "Makefile",
                args.makefile,
                *sync_makefile_help(args.makefile, args.registry),
            )
        )
    return selected


def _default_targets(args: argparse.Namespace) -> list[tuple[str, Path, bool, str]]:
    """Return every default projection, in the pre-split selection order."""
    return [
        (
            "verify.yml",
            DEFAULT_VERIFY_WORKFLOW,
            *sync_workflow(DEFAULT_VERIFY_WORKFLOW, args.registry),
        ),
        ("e2e.yml", DEFAULT_E2E_WORKFLOW, *sync_e2e_workflow(DEFAULT_E2E_WORKFLOW, args.registry)),
        (
            "publish.yml",
            DEFAULT_PUBLISH_WORKFLOW,
            *sync_publish_workflow(DEFAULT_PUBLISH_WORKFLOW, args.registry),
        ),
        (
            "scripts/gates.mk",
            DEFAULT_MAKE_INCLUDE,
            *sync_make_include(DEFAULT_MAKE_INCLUDE, args.registry),
        ),
        (
            "docs/technical/validation_policy.md",
            DEFAULT_DOCS,
            *sync_docs_table(DEFAULT_DOCS, args.registry),
        ),
        (
            "scripts/check_ci_locally.sh",
            DEFAULT_LOCAL_SCRIPT,
            *sync_local_arms(DEFAULT_LOCAL_SCRIPT, args.registry),
        ),
        ("Makefile", DEFAULT_MAKEFILE, *sync_makefile_help(DEFAULT_MAKEFILE, args.registry)),
    ]


def _print_drifted_targets(drifted: list[tuple[str, Path, str]]) -> None:
    """Print one unified diff per drifted target, in selection order."""
    for label, path, expected in drifted:
        try:
            current = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            current = ""
        _print_drift(current, expected, label)


def _write_targets(selected: list[tuple[str, Path, bool, str]]) -> None:
    """Write every selected target whose on-disk text differs from the expected text."""
    for _label, path, _drift, expected in selected:
        try:
            current = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            current = None
        if current != expected:
            _atomic_write(path, expected)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        gates = _parse_registry(args.registry)
        if args.print_check_targets:
            print(_check_gate_targets(gates))
            return 0

        selected = _selected_explicit_targets(args)
        if not selected:
            selected = _default_targets(args)
        drifted = [(label, path, expected) for label, path, drift, expected in selected if drift]
        if not drifted and not args.write:
            return 0
        if args.check:
            _print_drifted_targets(drifted)
            return 1
        _write_targets(selected)
        return 0
    except (GeneratorError, OSError) as exc:
        print(f"ERROR: [CI_GATE_GENERATION] {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # pragma: no cover - last-resort fail-closed guard
        print(
            f"ERROR: [CI_GATE_GENERATION] {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
