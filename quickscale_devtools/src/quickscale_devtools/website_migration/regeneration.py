"""Regeneration for the iterate website-migration mode.

The iterate mode replaces the playbook's interactive ``plan`` + ``apply``
staging sequence with one deterministic step: read slug, package, theme, and
modules from the donor's ``quickscale.yml``, write the recipient's desired
state, run the shipped ``quickscale apply`` command from a staging directory
named after the slug, and promote the fully applied project to the recipient
path. The fresh-first workflow then runs against that regenerated recipient.

Promotion retains the previous recipient in a sibling directory until the
staged project is moved into place (the commit point). A failed final move
restores the retained copy, and a retry recognizes an interruption between
the moves (restore) or after publication (remove the superseded copy). The
promotion journal is written before the staged project exists and advances
through the initializing, applying, prepared, published and discarding phases;
its recorded paths, identities and ownership token are the ownership proof for
a staged, retained or published tree, together with the recorded
prior-recipient emptiness. Recovery does not re-read a possibly dangling
user-owned ``quickscale.yml`` to establish that proof, and an unjournaled
stage, empty or not, is refused instead of deleted.

With ``existing_recipient`` the regeneration is skipped: the recipient is a
baseline the operator already produced with ``quickscale plan`` + ``apply``,
checked against the donor-derived desired state and migrated in place.
"""

from .classification import _audit_donor_inventory
from .constants import (
    DRY_RUN_REASON,
    PHASE_BOUNDARY_REASON,
    REGENERATION_APPLY_ARGV,
    REGENERATION_APPLY_STDIN,
    REGENERATION_APPLY_TIMEOUT_SECONDS,
)
from .package_json_editing import _validate_donor_frontend_manifest
from .project_apps import _validate_donor_project_apps
from .design_layer import _validate_donor_design_sources
from .model import (
    WebsiteMigrationInput,
    WebsiteMigrationReport,
    PlannedAction,
    _append_blocker,
    _append_check,
    _append_completed_step,
    _append_parse_arguments_step,
    _append_skipped_step,
    _make_report,
    _shell_cwd,
)
from .preflight import (
    _validate_project_root,
    _validate_replaceable_recipient_shape,
)
from .promotion_paths import (
    _validate_iterate_distinct_paths,
    _validate_iterate_path_types,
    _validate_iterate_recipient_spelling,
)
from .promotion_filesystem import (
    _PUBLISHED_MARKER,
    _STAGE_MARKER,
    _remove_owned_tree,
    _remove_recipient_entry,
    _rename_path,
    _write_owner_marker,
)
from .promotion_journal import _write_promotion_journal
from .promotion_recovery import _recover_interrupted_promotion
from .recipient_promotion import (
    _directory_identity,
    _iterate_promotion_journal,
    _iterate_retained_dir,
    _iterate_stage_dir,
    _load_iterate_journal,
    _promote_iterate_recipient,
    _stable_identity,
    _validate_iterate_retained_root,
)
from pathlib import Path
from quickscale_core.manifest.required_modules import resolve_required_modules
from quickscale_core.schema.config_schema import (
    DockerConfig,
    ProjectConfig,
    QuickScaleConfig,
    generate_yaml,
    validate_config,
)
from collections.abc import Callable, Iterable
from contextvars import ContextVar
import os
import secrets
import subprocess
import tempfile
from typing import Literal


_APPLY_SCRATCH_ROOT: ContextVar[Path | None] = ContextVar(
    "quickscale_apply_scratch_root", default=None
)
_CONFIG_TEMP_PREFIX = ".quickscale.yml."
_CONFIG_TEMP_SUFFIX = ".tmp"


def _read_donor_config(donor: Path) -> QuickScaleConfig:
    """Read and validate the donor's desired-state file (read-only)."""
    return validate_config((donor / "quickscale.yml").read_text())


def _build_iterate_recipient_config(donor_config: QuickScaleConfig) -> QuickScaleConfig:
    """Build the regenerated recipient's desired state from the donor config."""
    return QuickScaleConfig(
        version=donor_config.version,
        project=ProjectConfig(
            slug=donor_config.project.slug,
            package=donor_config.project.package,
            theme=donor_config.project.theme,
        ),
        modules=donor_config.modules,
        docker=DockerConfig(start=False, build=False, create_superuser=False),
    )


def _stage_holds_quick_scale_project(stage_dir: Path) -> bool:
    """Return whether an existing stage directory holds a project of ours.

    Retained as a compatibility facade export; the journal-backed staging
    layout now owns this decision through its recorded identities.
    """
    if not stage_dir.is_dir():
        return True
    for child in stage_dir.iterdir():
        if child.is_dir() and (child / "quickscale.yml").is_file():
            return True
    return False


def _validate_iterate_recipient_root(
    report: WebsiteMigrationReport, *, path: Path, stable_parent: bool = True
) -> bool:
    """Validate the throwaway recipient path before any regeneration."""
    if not _validate_iterate_recipient_spelling(
        report, path=path, stable_parent=stable_parent
    ):
        return False

    if not _validate_replaceable_recipient_shape(
        report, path, require_proven_marker_only=True
    ):
        return False

    stage_dir = _iterate_stage_dir(path)
    if stage_dir.is_symlink():
        detail = f"Refusing to remove a symbolic-link staging path: {stage_dir}"
        _append_check(report, name="RECIPIENT-path", status="failed", detail=detail)
        _append_blocker(report, detail)
        return False

    if stage_dir.exists() and not stage_dir.is_dir():
        detail = f"Refusing to remove a non-directory staging path: {stage_dir}"
        _append_check(report, name="RECIPIENT-path", status="failed", detail=detail)
        _append_blocker(report, detail)
        return False

    journal_path = _iterate_promotion_journal(path)
    if (stage_dir.exists() or stage_dir.is_symlink()) and not journal_path.is_file():
        detail = (
            "Refusing an unowned staging directory: "
            f"{stage_dir} exists without a promotion journal. Inspect or remove it "
            "before retrying."
        )
        _append_check(report, name="RECIPIENT-path", status="failed", detail=detail)
        _append_blocker(report, detail)
        return False

    detail = f"RECIPIENT resolved to a replaceable absolute directory: {path}"
    _append_check(report, name="RECIPIENT-path", status="passed", detail=detail)
    return True


def _create_stage_run_dir(
    stage_dir: Path,
    run_dir: Path,
    token: str,
    *,
    record_creation_identity: "Callable[[tuple[int, int]], None]",
) -> tuple[tuple[int, int], tuple[int, int]]:
    """Create the token-marked run directory and return both owned identities.

    The creation root is created empty, its identity is journaled before the
    run exists, and only then are the run and its marker built inside it. The
    root is renamed into place together with the staging directory, so the
    staging path only ever appears with its ownership-marked run inside. A retry
    refuses an empty root without a recorded identity because a genuine
    pre-identity interruption and an unexpected empty replacement are
    indistinguishable; the root and journal are preserved for inspection.
    """
    creation_dir = stage_dir.parent / f".{stage_dir.name}.init-{token}"
    temporary_root = stage_dir.parent / f".{stage_dir.name}.init-{token}.new"
    for path, label in (
        (stage_dir, "staging directory"),
        (creation_dir, "staging creation directory"),
        (temporary_root, "staging creation temporary"),
    ):
        if path.exists() or path.is_symlink():
            raise ValueError(
                f"Refusing an unexpected {label} at {path}; the promotion journal "
                "records an initialization that owns no such directory."
            )
    try:
        temporary_root.mkdir()
        creation_identity = _stable_identity(temporary_root)
        if creation_identity is None:
            raise ValueError(
                f"Refusing a staging creation directory without an identity: "
                f"{temporary_root}"
            )
        record_creation_identity(creation_identity)
        temporary_run = temporary_root / f".run-{token}"
        temporary_run.mkdir()
        _write_owner_marker(temporary_run, _STAGE_MARKER, token)
        _rename_path(temporary_run, temporary_root / "run")
        _rename_path(temporary_root, creation_dir)
        _rename_path(creation_dir, stage_dir)
    except (OSError, ValueError) as exc:
        raise ValueError(
            f"Could not create the staged run directory beside {stage_dir}: {exc}"
        ) from exc
    stage_identity = _stable_identity(stage_dir)
    run_identity = _stable_identity(run_dir)
    if stage_identity is None or run_identity is None:
        raise ValueError(
            f"Refusing a staging directory without an identity: {stage_dir}"
        )
    return run_identity, stage_identity


def _write_iterate_recipient_config(
    config: QuickScaleConfig, config_path: Path
) -> None:
    """Validate and atomically write the regenerated recipient's desired state."""
    yaml_content = generate_yaml(config)
    validate_config(yaml_content)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=_CONFIG_TEMP_PREFIX,
            suffix=_CONFIG_TEMP_SUFFIX,
            dir=config_path.parent,
        )
    except OSError as exc:
        raise ValueError(
            f"Could not create the regenerated recipient config at {config_path}: {exc}"
        ) from exc
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o644)
            handle.write(yaml_content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, config_path)
    except OSError as exc:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise ValueError(
            f"Could not write the regenerated recipient config at {config_path}: {exc}"
        ) from exc


def _run_iterate_apply(project_dir: Path, *, lock_fd: int | None = None) -> None:
    """Run the shipped apply command non-interactively in the staging project.

    The promotion lock descriptor is inherited by the apply child so a
    parent-only termination cannot release the recipient while the child still
    mutates the stage.
    """
    child_environment = os.environ.copy()
    scratch_root = _APPLY_SCRATCH_ROOT.get()
    if scratch_root is not None:
        child_environment["TMPDIR"] = str(scratch_root)
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            list(REGENERATION_APPLY_ARGV),
            cwd=project_dir,
            input=REGENERATION_APPLY_STDIN,
            capture_output=True,
            text=True,
            check=False,
            timeout=REGENERATION_APPLY_TIMEOUT_SECONDS,
            pass_fds=(lock_fd,) if lock_fd is not None else (),
            env=child_environment,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(
            f"'{' '.join(REGENERATION_APPLY_ARGV)}' timed out after "
            f"{REGENERATION_APPLY_TIMEOUT_SECONDS}s in {project_dir}."
        ) from exc
    except OSError as exc:
        raise ValueError(
            f"'{' '.join(REGENERATION_APPLY_ARGV)}' failed to start in {project_dir}: {exc}. "
            "Install the CLI first with 'make install'."
        ) from exc

    if result.returncode != 0:
        stderr_tail = (result.stderr or "").strip()[-2000:]
        raise ValueError(
            f"'{' '.join(REGENERATION_APPLY_ARGV)}' failed with exit code "
            f"{result.returncode} in {project_dir}: {stderr_tail}"
        )


def _module_closure(modules: Iterable[str]) -> list[str]:
    """Return the module names plus their transitive required modules."""
    names = set(modules)
    return sorted(names | set(resolve_required_modules(names)))


def _validate_existing_recipient(
    report: WebsiteMigrationReport,
    donor_config: QuickScaleConfig,
    recipient: Path,
) -> None:
    """Check that an existing baseline recipient matches the donor-derived state.

    The baseline must be an applied QuickScale project whose slug, package,
    theme, and resolved module set equal what the regeneration would have
    written, so migrating it in place is equivalent to migrating a regenerated
    recipient. Modules compare after required-module resolution because
    ``quickscale plan`` writes the required modules into the baseline's
    ``quickscale.yml`` while the donor lists only its own.
    """
    config_path = recipient / "quickscale.yml"
    state_path = recipient / ".quickscale" / "state.yml"
    if not config_path.is_file() or not state_path.is_file():
        detail = (
            f"Existing RECIPIENT {recipient} must be an applied QuickScale project "
            "holding quickscale.yml and .quickscale/state.yml; create it with "
            "'quickscale plan' and 'quickscale apply' first."
        )
        _append_check(
            report, name="existing-recipient-baseline", status="failed", detail=detail
        )
        _append_blocker(report, detail)
        return

    try:
        recipient_config = validate_config(config_path.read_text())
        expected = _build_iterate_recipient_config(donor_config)
        expected_modules = _module_closure(expected.modules)
        recipient_modules = _module_closure(recipient_config.modules)
    except Exception as exc:
        detail = f"Failed to resolve the existing RECIPIENT desired state: {exc}"
        _append_check(
            report, name="existing-recipient-baseline", status="failed", detail=detail
        )
        _append_blocker(report, detail)
        return

    mismatches = [
        f"{field}: donor={want!r}, recipient={got!r}"
        for field, want, got in (
            ("slug", expected.project.slug, recipient_config.project.slug),
            ("package", expected.project.package, recipient_config.project.package),
            ("theme", expected.project.theme, recipient_config.project.theme),
            ("modules", expected_modules, recipient_modules),
        )
        if want != got
    ]
    if mismatches:
        detail = (
            "Existing RECIPIENT does not match the donor-derived desired state ("
            + "; ".join(mismatches)
            + "). Regenerate the baseline with the donor's modules."
        )
        _append_check(
            report, name="existing-recipient-baseline", status="failed", detail=detail
        )
        _append_blocker(report, detail)
        return

    _append_check(
        report,
        name="existing-recipient-baseline",
        status="passed",
        detail=(
            f"Existing RECIPIENT matches the donor-derived desired state "
            f"slug={expected.project.slug}, theme={expected.project.theme}, "
            f"modules={expected_modules or ['(none)']}; it is migrated in place."
        ),
    )


def _iterate_planned_actions(
    donor_config: QuickScaleConfig,
    donor: Path,
    recipient: Path,
    *,
    existing_recipient: bool = False,
) -> list[PlannedAction]:
    """Build the iterate planned action list."""
    stage_dir = _iterate_stage_dir(recipient)
    project_dir = stage_dir / "run" / donor_config.project.slug
    if existing_recipient:
        recipient_action = PlannedAction(
            step="use-existing-recipient",
            description=(
                "Keep the operator's plan + apply baseline as the recipient and migrate it "
                "in place; nothing is removed."
            ),
            targets=[str(recipient)],
        )
    else:
        recipient_action = PlannedAction(
            step="regenerate-recipient",
            description=(
                "Retain the previous recipient beside the destination, regenerate "
                "the recipient from the donor config through a staging directory "
                "named after the slug, and remove the retained copy only after "
                "promotion commits."
            ),
            targets=[
                str(recipient),
                str(project_dir),
                str(_iterate_retained_dir(recipient)),
            ],
            commands=[_shell_cwd(project_dir) + " ".join(REGENERATION_APPLY_ARGV)],
            destructive=True,
        )
    return [
        PlannedAction(
            step="read-donor-config",
            description=(
                "Read slug, package, theme, and modules from the donor's quickscale.yml "
                "to seed the regenerated recipient."
            ),
            targets=[str(donor / "quickscale.yml")],
        ),
        recipient_action,
        PlannedAction(
            step="run-fresh-first-migration",
            description=(
                "Run the fresh-first donor copy, identity reconciliation, verification "
                "stack, and handoff-prompt steps against the regenerated recipient."
            ),
            targets=[str(donor), str(recipient)],
        ),
    ]


def _execute_regenerate_recipient(
    report: WebsiteMigrationReport,
    inputs: WebsiteMigrationInput,
    *,
    lock_fd: int | None = None,
) -> None:
    """Regenerate the throwaway recipient from the donor config.

    The staged apply runs in the sibling staging directory and inherits the
    promotion lock. On success the previous recipient, when present, is retained
    beside the destination; the staged project is then moved into the recipient
    path and only after that move commits is the retained copy removed. A failed
    final move restores the previous recipient, so a regeneration failure leaves
    the last usable recipient in place.
    """
    donor_config = _read_donor_config(inputs.donor)
    recipient_config = _build_iterate_recipient_config(donor_config)
    stage_dir = _iterate_stage_dir(inputs.recipient)
    journal_path = _iterate_promotion_journal(inputs.recipient)
    retained_dir = _iterate_retained_dir(inputs.recipient)

    _recover_interrupted_promotion(report, recipient=inputs.recipient)
    recipient_identity = _directory_identity(inputs.recipient)
    previous_identity = None if recipient_identity is None else recipient_identity[:2]
    recipient_was_empty = recipient_identity is not None and not any(
        inputs.recipient.iterdir()
    )
    token = secrets.token_hex(16)
    run_dir = stage_dir / "run"
    project_dir = run_dir / recipient_config.project.slug
    _write_promotion_journal(
        journal_path,
        recipient=inputs.recipient,
        project_dir=project_dir,
        retained_dir=retained_dir,
        recipient_identity=previous_identity,
        recipient_was_empty=recipient_was_empty,
        staged_identity=None,
        token=token,
        phase="initializing",
    )
    creation_identity: tuple[int, int] | None = None

    def record_creation_identity(identity: tuple[int, int]) -> None:
        nonlocal creation_identity
        creation_identity = identity
        _write_promotion_journal(
            journal_path,
            recipient=inputs.recipient,
            project_dir=project_dir,
            retained_dir=retained_dir,
            recipient_identity=previous_identity,
            recipient_was_empty=recipient_was_empty,
            staged_identity=None,
            token=token,
            phase="initializing",
            creation_identity=identity,
        )

    run_identity, stage_identity = _create_stage_run_dir(
        stage_dir, run_dir, token, record_creation_identity=record_creation_identity
    )
    project_dir.mkdir(parents=True, exist_ok=True)
    staged_identity = _stable_identity(project_dir)
    if staged_identity is None:
        raise ValueError(
            f"Refusing to stage a project without a directory identity: {project_dir}"
        )
    _write_promotion_journal(
        journal_path,
        recipient=inputs.recipient,
        project_dir=project_dir,
        retained_dir=retained_dir,
        recipient_identity=previous_identity,
        recipient_was_empty=recipient_was_empty,
        staged_identity=staged_identity,
        run_identity=run_identity,
        stage_identity=stage_identity,
        creation_identity=creation_identity,
        token=token,
        phase="initializing",
    )
    _write_iterate_recipient_config(recipient_config, project_dir / "quickscale.yml")
    _write_promotion_journal(
        journal_path,
        recipient=inputs.recipient,
        project_dir=project_dir,
        retained_dir=retained_dir,
        recipient_identity=previous_identity,
        recipient_was_empty=recipient_was_empty,
        staged_identity=staged_identity,
        run_identity=run_identity,
        stage_identity=stage_identity,
        creation_identity=creation_identity,
        token=token,
        phase="applying",
    )
    _append_completed_step(
        report,
        step="write-recipient-config",
        detail=(
            f"Wrote donor-derived quickscale.yml to {project_dir / 'quickscale.yml'}."
        ),
    )

    scratch_root = run_dir / f".scratch-{token}"
    # The apply child recognizes this exact token-owned sibling name.
    try:
        scratch_root.mkdir()
    except OSError as exc:
        raise ValueError(
            f"Could not create the staged apply scratch root {scratch_root}: {exc}"
        ) from exc
    scratch_identity = _stable_identity(scratch_root)
    if scratch_identity is None:
        raise ValueError(
            f"Refusing a staged apply scratch root without an identity: {scratch_root}"
        )
    _write_promotion_journal(
        journal_path,
        recipient=inputs.recipient,
        project_dir=project_dir,
        retained_dir=retained_dir,
        recipient_identity=previous_identity,
        recipient_was_empty=recipient_was_empty,
        staged_identity=staged_identity,
        run_identity=run_identity,
        stage_identity=stage_identity,
        scratch_identity=scratch_identity,
        creation_identity=creation_identity,
        token=token,
        phase="applying",
    )
    _write_owner_marker(scratch_root, _STAGE_MARKER, token)
    scratch_token = _APPLY_SCRATCH_ROOT.set(scratch_root)
    try:
        _run_iterate_apply(project_dir, lock_fd=lock_fd)
    finally:
        _APPLY_SCRATCH_ROOT.reset(scratch_token)
    _remove_owned_tree(
        scratch_root,
        marker_name=_STAGE_MARKER,
        token=token,
        expected_identity=scratch_identity,
        label="staged apply scratch root",
    )
    # Remove the local environment while the staged project is still proven by
    # its journal identity, so publication never carries a cleanup entry whose
    # ownership a later retry would have to infer.
    _remove_recipient_entry(project_dir, staged_identity, ".venv", directory=True)
    _write_owner_marker(project_dir, _PUBLISHED_MARKER, token)
    _write_promotion_journal(
        journal_path,
        recipient=inputs.recipient,
        project_dir=project_dir,
        retained_dir=retained_dir,
        recipient_identity=previous_identity,
        recipient_was_empty=recipient_was_empty,
        staged_identity=staged_identity,
        run_identity=run_identity,
        stage_identity=stage_identity,
        scratch_identity=scratch_identity,
        creation_identity=creation_identity,
        token=token,
        phase="prepared",
    )

    _promote_iterate_recipient(
        recipient=inputs.recipient,
        project_dir=project_dir,
        stage_dir=run_dir,
        expected_identity=recipient_identity,
        report=report,
    )

    _append_completed_step(
        report,
        step="regenerate-recipient",
        detail=(
            "Regenerated the throwaway recipient from donor config "
            f"slug={recipient_config.project.slug}, "
            f"theme={recipient_config.project.theme}, "
            f"modules={sorted(recipient_config.modules) or ['(none)']}."
        ),
    )


def _validate_iterate_path_shapes(
    report: WebsiteMigrationReport, inputs: WebsiteMigrationInput
) -> None:
    """Validate immutable path shapes, safe before the admission lock."""
    donor_ok = _validate_project_root(report, label="DONOR", path=inputs.donor)
    recipient_ok = _validate_iterate_recipient_spelling(
        report, path=inputs.recipient, stable_parent=not inputs.existing_recipient
    )
    if recipient_ok:
        recipient_ok = _validate_replaceable_recipient_shape(
            report, inputs.recipient, require_proven_marker_only=False
        )
    if recipient_ok:
        recipient_ok = _validate_iterate_path_types(report, inputs)
    if donor_ok and recipient_ok:
        _validate_iterate_distinct_paths(
            report,
            inputs.donor,
            inputs.recipient,
            include_retained=not inputs.existing_recipient,
            read_journal_token=False,
        )


def _validate_iterate_paths(
    report: WebsiteMigrationReport, inputs: WebsiteMigrationInput
) -> None:
    """Validate donor, recipient, stage, retained paths and the journal."""
    donor_ok = _validate_project_root(report, label="DONOR", path=inputs.donor)
    try:
        recipient_ok = _validate_iterate_recipient_root(
            report, path=inputs.recipient, stable_parent=not inputs.existing_recipient
        )
    except OSError as exc:
        detail = f"Failed to inspect RECIPIENT path {inputs.recipient}: {exc}"
        _append_check(report, name="RECIPIENT-path", status="failed", detail=detail)
        _append_blocker(report, detail)
        recipient_ok = False
    distinct_ok = False
    journal_ok = True
    if inputs.existing_recipient and recipient_ok:
        journal_ok, _ = _load_iterate_journal(report, inputs.recipient)
    if donor_ok and recipient_ok and journal_ok:
        distinct_ok = _validate_iterate_distinct_paths(
            report,
            inputs.donor,
            inputs.recipient,
            include_retained=not inputs.existing_recipient,
        )
    if recipient_ok and distinct_ok and not inputs.existing_recipient:
        try:
            _validate_iterate_retained_root(report, recipient=inputs.recipient)
        except OSError as exc:
            detail = (
                "Failed to inspect the retained prior-recipient path for "
                f"{inputs.recipient}: {exc}"
            )
            _append_check(
                report, name="RECIPIENT-retained-path", status="failed", detail=detail
            )
            _append_blocker(report, detail)


def _preflight_iterate_paths(
    inputs: WebsiteMigrationInput,
) -> WebsiteMigrationReport | None:
    """Refuse invalid iterate paths before the admission lock is created.

    The lock file lives beside the recipient, so validating only under the lock
    would leave a promotion artifact even when the run is refused. The same
    checks run again under the lock before any mutation.
    """
    report = _make_report(inputs, phase="iterate-regeneration")
    _append_parse_arguments_step(report, inputs)
    _validate_iterate_path_shapes(report, inputs)
    if not report.blockers:
        return None
    report.status = "blocked"
    return report


def _plan_website_migration_iterate(
    inputs: WebsiteMigrationInput,
    *,
    execution_intent: Literal["plan", "run"],
) -> WebsiteMigrationReport:
    """Build the iterate report: donor config read and regeneration plan."""
    if inputs.dry_run:
        phase = "dry-run"
    elif execution_intent == "run":
        phase = "iterate-regeneration"
    else:
        phase = "planning-only"
    report = _make_report(inputs, phase=phase)
    _append_parse_arguments_step(report, inputs)
    _validate_iterate_paths(report, inputs)

    if not report.blockers:
        try:
            donor_config = _read_donor_config(inputs.donor)
        except Exception as exc:
            detail = f"Failed to read donor quickscale.yml: {exc}"
            _append_check(
                report, name="donor-config-load", status="failed", detail=detail
            )
            _append_blocker(report, detail)
        else:
            _append_check(
                report,
                name="donor-config-load",
                status="passed",
                detail=(
                    f"Read donor config slug={donor_config.project.slug}, "
                    f"package={donor_config.project.package}, "
                    f"theme={donor_config.project.theme}, "
                    f"modules={sorted(donor_config.modules) or ['(none)']}."
                ),
            )
            _audit_donor_inventory(
                report,
                donor_path=inputs.donor,
                package=donor_config.project.package,
                theme=donor_config.project.theme,
            )
            _validate_donor_frontend_manifest(report, donor_path=inputs.donor)
            _validate_donor_project_apps(
                report,
                donor_path=inputs.donor,
                package=donor_config.project.package,
            )
            _validate_donor_design_sources(
                report,
                donor_path=inputs.donor,
                package=donor_config.project.package,
                theme=donor_config.project.theme,
            )
            if inputs.existing_recipient:
                _validate_existing_recipient(report, donor_config, inputs.recipient)
            if not report.blockers:
                report.planned_actions = _iterate_planned_actions(
                    donor_config,
                    inputs.donor,
                    inputs.recipient,
                    existing_recipient=inputs.existing_recipient,
                )

    if inputs.dry_run or execution_intent == "plan":
        boundary_reason = DRY_RUN_REASON if inputs.dry_run else PHASE_BOUNDARY_REASON
        _append_skipped_step(
            report, step="regenerate-recipient", detail=boundary_reason
        )
        _append_skipped_step(
            report,
            step="execute-verification-subprocesses",
            detail=boundary_reason,
        )

    report.status = "blocked" if report.blockers else "ready"
    return report
