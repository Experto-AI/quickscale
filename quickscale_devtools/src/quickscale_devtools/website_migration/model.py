"""Report model and shared record helpers for website migration."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from quickscale_core.schema.config_schema import QuickScaleConfig
from quickscale_core.schema.state_schema import QuickScaleState
from quickscale_core.utils.project_identity import ProjectIdentity
from shlex import quote
from typing import Literal
import shutil


WebsiteMigrationMode = Literal["fresh-first", "iterate"]


CheckStatus = Literal["passed", "failed", "skipped"]


ReportStatus = Literal["ready", "blocked"]


PathKind = Literal["file", "dir"]


RuntimeFileSource = Literal["donor", "recipient"]


IdentityValueKind = Literal["package", "slug"]


DonorFileClass = Literal[
    "generated-untouched",
    "generated-customized",
    "project-owned",
    "module-edited",
    "build-artifact",
]


IdentityReplacement = tuple[str, str, IdentityValueKind]


@dataclass(frozen=True)
class RequiredPathSpec:
    """A required file or directory for a workflow."""

    relative_path: str
    kind: PathKind
    description: str


@dataclass(frozen=True)
class StepRecord:
    """A completed or skipped step recorded in the report."""

    step: str
    detail: str


@dataclass(frozen=True)
class RecipientServicesTeardown:
    """Structured outcome of one run-owned Compose teardown.

    ``networks_retained`` names the networks Docker still reports under the
    run's project after ``docker compose down``; ``volumes_retained`` records
    each volume failure with its physical name and ownership labels;
    ``ownership_unproven`` records a census Docker could not prove, and
    ``preserved_container`` records a container left in place for its
    unreadable mount evidence, and ``model_volume_names`` carries the
    frozen model's physical volume names for manual comparison.
    ``marker_path`` is the retained run marker when cleanup is incomplete, and
    ``marker_removal_failed`` records a marker that survived a completed or
    never-started teardown. ``detail`` is the human-readable report text.
    """

    resources_may_exist: bool
    detail: str = ""
    networks_retained: tuple[str, ...] = ()
    volumes_retained: tuple[str, ...] = ()
    docker_cleanup_failed: bool = False
    ownership_unproven: bool = False
    preserved_container: bool = False
    model_volume_names: tuple[str, ...] = ()
    marker_path: str | None = None
    marker_removal_failed: bool = False

    @property
    def completed(self) -> bool:
        """Return whether the teardown left nothing behind."""
        return (
            not self.docker_resources_may_remain
            and not self.marker_removal_failed
            and self.marker_path is None
        )

    @property
    def docker_resources_may_remain(self) -> bool:
        """Return whether Docker cleanup is incomplete or unproven."""
        return bool(
            self.networks_retained
            or self.volumes_retained
            or self.docker_cleanup_failed
            or self.ownership_unproven
        )


@dataclass(frozen=True)
class PreflightCheck:
    """A single preflight validation result."""

    name: str
    status: CheckStatus
    detail: str


@dataclass(frozen=True)
class PendingManualAction:
    """A manual follow-up action preserved in the report handoff.

    ``paths`` are recipient-relative locations the action touches (``.`` is the
    recipient root); the module-divergence action carries the donor-relative
    ``modules/<name>/...`` paths the port triages. ``rule`` is the constraint
    that governs how the action must be done.
    """

    action: str
    detail: str
    paths: list[str] = field(default_factory=list)
    rule: str = ""


@dataclass(frozen=True)
class PlannedAction:
    """A deterministic planned action for a later execution phase."""

    step: str
    description: str
    targets: list[str] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    destructive: bool = False
    requires_review: bool = False


@dataclass(frozen=True)
class DiffSummary:
    """A donor/recipient diff summary."""

    donor_only: list[str] = field(default_factory=list)
    recipient_only: list[str] = field(default_factory=list)
    shared: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class DonorFileClassification:
    """One migration class per donor file for the pre-mutation audit.

    ``build_artifacts`` records the top-most skipped artifact paths (a pruned
    directory stands for the tree beneath it, so dependency installs do not
    enumerate as files). ``unclassified`` holds every donor file no class
    matched; a non-empty list blocks the run before mutation.
    """

    generated_untouched: list[str] = field(default_factory=list)
    generated_customized: list[str] = field(default_factory=list)
    project_owned: list[str] = field(default_factory=list)
    module_edited: list[str] = field(default_factory=list)
    build_artifacts: list[str] = field(default_factory=list)
    unclassified: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class FrontendDependencyMerge:
    """Planned donor/recipient frontend dependency merge."""

    donor_only: list[str] = field(default_factory=list)
    recipient_only: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ProjectSnapshot:
    """Resolved project information used for planning and execution."""

    path: Path
    identity: ProjectIdentity
    config: QuickScaleConfig
    modules: list[str]
    pyproject_package: str
    path_dependencies: list[str]
    config_path: Path
    pyproject_path: Path
    package_dir: Path
    project_apps: tuple[str, ...] = ()


@dataclass(frozen=True)
class IdentityReconciliationPlan:
    """Fully validated fresh-first identity changes, rendered before mutation."""

    config_content: str
    source_package_dir: Path
    target_package_dir: Path
    file_updates: tuple[tuple[Path, str], ...]
    state: QuickScaleState | None


@dataclass(frozen=True)
class WebsiteMigrationInput:
    """Normalized CLI inputs for the website migration workflow."""

    mode: WebsiteMigrationMode
    donor: Path
    recipient: Path
    dry_run: bool = False
    report_path: Path | None = None
    existing_recipient: bool = False
    manual_continuation: bool = False


@dataclass(frozen=True)
class VerificationCommandSpec:
    """A verification subprocess definition.

    ``pre_port_surface`` marks a command whose success depends on donor
    application sources or tests that the migration prompt assigns to the
    manual port. A non-zero exit from such a command is recorded as a failed
    result plus a remaining manual action instead of blocking the run; setup,
    dependency-resolution, migration-regeneration, and migrate commands stay
    blocking. A timeout or launch failure blocks regardless of the flag.

    ``requires_recipient_database`` marks a command that needs the recipient's
    Compose database service running with a host publication before it starts.

    ``stdin_devnull`` marks the fail-closed ``makemigrations`` command: its
    stdin is ``subprocess.DEVNULL`` (never Django's ``--no-input``, whose
    non-interactive questioner silently answers manual decisions), so a
    prompt-inducing delta hits EOF and fails instead of consuming terminal
    input, and the child inherits the recipient promotion lock descriptor.
    """

    display_command: str
    argv: tuple[str, ...]
    cwd_suffix: str = "."
    pre_port_surface: bool = False
    requires_recipient_database: bool = False
    stdin_devnull: bool = False


@dataclass(frozen=True)
class VerificationCommandResult:
    """Captured output from a verification subprocess.

    ``pre_port_surface`` mirrors the command's spec so the report and the
    rendered handoff prompt can name a recorded failure as pre-port work
    without re-deriving the spec.
    """

    command: str
    cwd: str
    status: CheckStatus
    return_code: int | None
    stdout: str
    stderr: str
    pre_port_surface: bool = False


@dataclass(frozen=True)
class RuntimeFileProvenance:
    """Source project for each effective production runtime file."""

    settings_production: RuntimeFileSource
    start_sh: RuntimeFileSource
    dockerfile: RuntimeFileSource


@dataclass
class WebsiteMigrationReport:
    """Structured report for website migration runs."""

    report_version: str
    generated_at: str
    phase: str
    mode: WebsiteMigrationMode
    status: ReportStatus
    dry_run: bool
    donor_path: str
    recipient_path: str
    manual_continuation: bool = False
    donor: ProjectSnapshot | None = None
    recipient: ProjectSnapshot | None = None
    identity_reconciliation_required: bool = False
    module_diff: DiffSummary | None = None
    path_dependency_diff: DiffSummary | None = None
    frontend_dependency_merge: FrontendDependencyMerge | None = None
    donor_file_classification: DonorFileClassification | None = None
    runtime_provenance: RuntimeFileProvenance | None = None
    preflight_checks: list[PreflightCheck] = field(default_factory=list)
    planned_actions: list[PlannedAction] = field(default_factory=list)
    verification_results: list[VerificationCommandResult] = field(default_factory=list)
    recipient_services_teardown: RecipientServicesTeardown | None = None
    completed_steps: list[StepRecord] = field(default_factory=list)
    skipped_steps: list[StepRecord] = field(default_factory=list)
    changed_files: list[str] = field(default_factory=list)
    pending_manual_actions: list[PendingManualAction] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    written_report_path: str | None = None
    admitted_report_path: str | None = None


def _utc_now_iso() -> str:
    """Return a stable UTC ISO timestamp."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _shell_cwd(path: Path) -> str:
    """Return a shell-safe cwd prefix for readable command output."""
    return f"cd {quote(str(path))} && "


def _make_report(
    inputs: WebsiteMigrationInput, *, phase: str
) -> WebsiteMigrationReport:
    """Create an empty report shell for a run."""
    return WebsiteMigrationReport(
        report_version="1",
        generated_at=_utc_now_iso(),
        phase=phase,
        mode=inputs.mode,
        status="blocked",
        dry_run=inputs.dry_run,
        manual_continuation=inputs.manual_continuation,
        donor_path=str(inputs.donor),
        recipient_path=str(inputs.recipient),
    )


def _append_check(
    report: WebsiteMigrationReport,
    *,
    name: str,
    status: CheckStatus,
    detail: str,
) -> None:
    """Append a preflight check result to the report."""
    report.preflight_checks.append(
        PreflightCheck(name=name, status=status, detail=detail)
    )


def _append_blocker(report: WebsiteMigrationReport, message: str) -> None:
    """Append a blocker message if it is not already present."""
    if message not in report.blockers:
        report.blockers.append(message)


def _append_completed_step(
    report: WebsiteMigrationReport, *, step: str, detail: str
) -> None:
    """Append a completed step record."""
    report.completed_steps.append(StepRecord(step=step, detail=detail))


def _append_parse_arguments_step(
    report: WebsiteMigrationReport, inputs: WebsiteMigrationInput
) -> None:
    """Append the shared CLI-parsing step in its established shape."""
    _append_completed_step(
        report,
        step="parse-cli-arguments",
        detail=(
            "Parsed maintainer workflow arguments. Dry run requested."
            if inputs.dry_run
            else "Parsed maintainer workflow arguments."
        ),
    )


def _append_skipped_step(
    report: WebsiteMigrationReport, *, step: str, detail: str
) -> None:
    """Append a skipped step record."""
    report.skipped_steps.append(StepRecord(step=step, detail=detail))


def _record_changed_file(report: WebsiteMigrationReport, path: Path) -> None:
    """Record a changed recipient path once."""
    normalized = str(path)
    if normalized not in report.changed_files:
        report.changed_files.append(normalized)


def _remove_path(path: Path) -> None:
    """Remove a file or directory tree when it exists."""
    if not path.exists():
        return
    if path.is_dir():
        shutil.rmtree(path)
        return
    path.unlink()
