"""Formatting and adoption-result reporting for contract-vintage checks.

Split out of :mod:`quickscale_cli.commands._contract_vintage_support` so the
support helpers stay under the repository's file-size limit; the support
module re-exports these names for unchanged import paths.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

import click

from quickscale_core.contracts.adoption_checks import ContentCheckResult


ACKNOWLEDGE_CONTRACT_VINTAGE_OPTION = "--acknowledge-contract-vintage"
CONFIRM_CONTRACT_ADOPTION_OPTION = "--confirm-contract-adoption"


class _RecordedEvidenceError(click.ClickException):
    """Carry the evidence needed to choose recovery without parsing diagnostics."""

    def __init__(
        self,
        message: str,
        *,
        failures: tuple[ContentCheckResult, ...] = (),
        lockstep_failures: tuple[ContentCheckResult, ...] = (),
    ) -> None:
        super().__init__(message)
        self.failures = failures
        self.lockstep_failures = lockstep_failures


def _print_below_direct_upgrade_floor(
    project_contract: str,
    direct_upgrade_floor: str,
    operation: str,
) -> None:
    """Print the intermediate-path instruction for a pre-floor project."""
    click.secho(
        f"\n❌ Cannot run {operation}: project contract {project_contract} is "
        f"below the direct-upgrade floor {direct_upgrade_floor}.",
        fg="red",
        err=True,
        bold=True,
    )
    click.echo(
        "Direct upgrades are supported only from the migrated "
        f"{direct_upgrade_floor} baseline. Reach that baseline first: "
        f"adopt the {direct_upgrade_floor} release's generated-project "
        "contract steps with that release (see its release notes; if "
        "the canonical module splits have advanced past it, update "
        "through a local mirror reset to that release's sealed tags "
        "via a project git URL rewrite — see the user manual), "
        "or take the maintainer migration route for an older donor, then "
        "re-run this command to upgrade directly. No flag on this "
        f"release — plain, {ACKNOWLEDGE_CONTRACT_VINTAGE_OPTION}, or "
        f"{CONFIRM_CONTRACT_ADOPTION_OPTION} — carries a pre-baseline "
        "project into it directly.",
        err=True,
    )


def _failure_lines(failures: Sequence[ContentCheckResult]) -> list[str]:
    """Name each failing manual step and its target."""
    lines: list[str] = []
    for failure in failures:
        target = failure.path or "<unresolved target>"
        lines.append(f"  • {failure.step_id}: {target}")
        lines.append(f"    - {failure.reason}")
    return lines


def _format_content_check_failures(failures: Sequence[ContentCheckResult]) -> str:
    """Name every manual step whose target does not carry its declared change."""
    lines = [
        "Cannot record generated-project contract adoption: a step "
        "target or package proof does not carry the declared change.",
        *_failure_lines(failures),
        (
            "\nComplete every named adoption step, then retry. "
            f"{CONFIRM_CONTRACT_ADOPTION_OPTION} records only the steps whose "
            "check passes, proceeds for this invocation, and leaves these "
            f"steps unrecorded; {ACKNOWLEDGE_CONTRACT_VINTAGE_OPTION} also "
            "proceeds for one invocation without recording."
        ),
    ]
    return "\n".join(lines)


def _format_adopted_check_failures(failures: Sequence[ContentCheckResult]) -> str:
    """Name an already-recorded step whose safety check no longer verifies."""
    lines = [
        "Cannot continue: a recorded generated-project contract step no longer "
        "carries its declared safety contract.",
        *_failure_lines(failures),
        (
            "\nRestore every named target before retrying. A recorded step's "
            f"check is re-verified on every contract check; "
            f"{CONFIRM_CONTRACT_ADOPTION_OPTION} never records over a failing "
            "adopted check."
        ),
    ]
    return "\n".join(lines)


@dataclass(frozen=True)
class _OutstandingModule:
    """One installed module whose vintage this run did not record."""

    module: str
    vintage_id: str
    adoption_steps: tuple[str, ...] = ()


@dataclass(frozen=True)
class _ContractAdoption:
    """The in-memory adoption outcome, reported by the caller after its save."""

    target_contract: str | None
    adopted_steps: tuple[str, ...]
    recorded_steps: tuple[str, ...]
    already_recorded: bool
    automatic: bool = False
    outstanding_steps: tuple[str, ...] = ()
    outstanding_modules: tuple[_OutstandingModule, ...] = ()
    failed_checks: tuple[ContentCheckResult, ...] = ()
    marker_changed: bool = False
    scalar_changed: bool = False

    @property
    def complete(self) -> bool:
        """Return whether every declared project step is now recorded."""
        return not self.outstanding_steps


#: Gate note printed beside any adoption instruction that directs deleting
#: retired Railway variables; a released step's prose is immutable, so every
#: current rendering (admission, status text and JSON) carries the gate.
VARIABLE_REMOVAL_GATE_NOTE = (
    "STOP before deleting retired Railway variables: `variable delete` "
    "accepts no `--skip-deploys` and triggers a deployment, so remove each "
    "old name only at the separately gated step when that deployment is "
    "safe (see docs/deployment/railway.md)."
)


def _directs_railway_variable_removal(steps: Sequence[str], step_id: str = "") -> bool:
    """Return whether any adoption step directs deleting or removing variables.

    A step directs a Railway removal when one adoption string pairs a
    delete/remove verb with a Railway context (Railway itself or the
    deployment environment) and a variable object (the word variable, the
    old names, or a ``QS_``/``QUICKSCALE_`` environment name).  The two
    shipped steps whose delete/remove instructions name only local files
    or process-argument values are excluded by identity, verified against
    the shipped declaration.
    """
    if step_id in {"railway-python-service-settings", "gunicorn-threaded-default"}:
        return False
    for step in steps:
        lowered = step.lower()
        verb = any(
            word in lowered for word in ("delete", "deleting", "remove", "removing")
        )
        context = "railway" in lowered or "deployment environment" in lowered
        objective = (
            "variable" in lowered
            or "old names" in lowered
            or re.search(r"\b(?:QS|QUICKSCALE)_[A-Z0-9_]+", step) is not None
        )
        if verb and context and objective:
            return True
    return False


def _print_removal_gate_note(steps: Sequence[str], step_id: str = "") -> None:
    """Stop before deletion when a printed adoption step directs a variable delete."""
    if _directs_railway_variable_removal(steps, step_id) and not any(
        "STOP before deleting retired Railway variables" in step for step in steps
    ):
        click.echo(f"    - {VARIABLE_REMOVAL_GATE_NOTE}", err=True)


def _print_behind_steps(
    steps_behind: list[dict[str, object]],
    consumers_behind: list[dict[str, object]],
    operation: str,
) -> None:
    """Print the contract-vintage gap that blocks *operation*."""
    click.secho(
        f"\n❌ Cannot run {operation}: unadopted contract requirements remain.",
        fg="red",
        err=True,
        bold=True,
    )
    for entry in steps_behind:
        if entry.get("class") == "package":
            click.echo(
                f"  • generated project ({entry['id']}) requires quickscale-core"
                f" and quickscale-ui >= {entry['package_minimum']}",
                err=True,
            )
        else:
            click.echo(
                f"  • generated project ({entry['id']}) requires project_contract"
                f" >= {entry['minimum']}",
                err=True,
            )
        click.echo(f"    - {entry['title']}", err=True)
        adoption_steps = cast(list[str], entry["manual_adoption_steps"])
        for step in adoption_steps:
            click.echo(f"    - {step}", err=True)
        _print_removal_gate_note(adoption_steps, str(entry.get("id") or ""))
        for problem in cast(list[str], entry.get("proof_problems", [])):
            click.echo(f"    - {problem}", err=True)
    for entry in consumers_behind:
        detail = (
            f"adoption step {entry['id']} (introduced in {entry['minimum']})"
            " is not recorded"
            if entry.get("id")
            else f"requires project_contract >= {entry['minimum']}"
        )
        click.echo(f"  • {entry['module']} {detail}", err=True)
        adoption_steps = cast(list[str], entry["manual_adoption_steps"])
        for step in adoption_steps:
            click.echo(f"    - {step}", err=True)
        _print_removal_gate_note(adoption_steps, str(entry.get("id") or ""))
    click.echo(
        "\nComplete every adoption step before retrying. If those files are already "
        f"updated, re-run with {CONFIRM_CONTRACT_ADOPTION_OPTION} to record the "
        f"verified adoption in .quickscale/state.yml and proceed, or with "
        f"{ACKNOWLEDGE_CONTRACT_VINTAGE_OPTION} to acknowledge the compatibility "
        "boundary for this invocation only. A failing manual target stays "
        "unrecorded either way.",
        err=True,
    )


def _report_failed_checks(failures: Sequence[ContentCheckResult]) -> None:
    """Name each step that did not verify and stayed unrecorded."""
    click.secho(
        "⚠️  These steps did not verify:",
        fg="yellow",
        err=True,
    )
    for failure in failures:
        target = failure.path or "<unresolved target>"
        click.echo(f"  • {failure.step_id}: {target}", err=True)
        click.echo(f"    - {failure.reason}", err=True)


def _outstanding_module_lines(
    outstanding_modules: Sequence[_OutstandingModule],
) -> list[str]:
    """Name each installed module this run did not record, with its recovery."""
    if not outstanding_modules:
        return []
    lines = [
        "   Outstanding installed modules: "
        + ", ".join(
            f"{entry.module} ({entry.vintage_id})" for entry in outstanding_modules
        )
    ]
    for entry in outstanding_modules:
        for step in entry.adoption_steps:
            lines.append(f"    - {entry.module}: {step}")
    lines.append(
        "   Complete every named step, then re-run with "
        f"{CONFIRM_CONTRACT_ADOPTION_OPTION}; neither the recorded "
        "marker nor the scalar on its own records an installed module."
    )
    return lines


def report_contract_adoption(adoption: _ContractAdoption) -> str | None:
    """Print the outcome of an adoption applied to already-saved state."""
    if adoption.failed_checks:
        _report_failed_checks(adoption.failed_checks)

    if adoption.already_recorded:
        if adoption.automatic:
            return adoption.target_contract
        if adoption.complete and not adoption.outstanding_modules:
            click.secho(
                f"✅ Project contract already recorded as {adoption.target_contract}.",
                fg="green",
            )
            return adoption.target_contract
        click.secho(
            "ℹ️  No new generated-project contract steps verified; the project "
            "is still behind.",
            fg="yellow",
        )
        if adoption.outstanding_steps:
            click.echo(f"   Outstanding steps: {', '.join(adoption.outstanding_steps)}")
        for line in _outstanding_module_lines(adoption.outstanding_modules):
            click.echo(line)
        return adoption.target_contract

    if adoption.recorded_steps:
        click.secho(
            "✅ Recorded generated-project contract steps: "
            + ", ".join(adoption.recorded_steps),
            fg="green",
        )
    elif adoption.marker_changed and adoption.scalar_changed:
        click.secho(
            f"✅ Recorded project_contract as {adoption.target_contract} and the "
            "completion scalar.",
            fg="green",
        )
    elif adoption.marker_changed:
        click.secho(
            f"✅ Recorded project_contract as {adoption.target_contract}.",
            fg="green",
        )
    elif adoption.scalar_changed:
        click.secho(
            "✅ Recorded the project contract completion scalar.",
            fg="green",
        )
    else:
        click.secho(
            "✅ Recorded the project contract completion.",
            fg="green",
        )
    if adoption.outstanding_steps:
        click.echo(f"   Outstanding steps: {', '.join(adoption.outstanding_steps)}")
    for line in _outstanding_module_lines(adoption.outstanding_modules):
        click.echo(line)
    return adoption.target_contract
