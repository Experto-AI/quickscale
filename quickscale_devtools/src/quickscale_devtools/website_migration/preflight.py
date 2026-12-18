"""Path, theme, and snapshot preflight validation."""

from .constants import (
    COMMON_REQUIRED_SPECS,
    FRESH_FIRST_IDENTITY_PACKAGE_FILES,
    FRESH_FIRST_IDENTITY_ROOT_FILES,
    FRESH_FIRST_PROTECTED_PACKAGE_FILES,
    FRESH_FIRST_PROTECTED_ROOT_FILES,
    FRESH_FIRST_REQUIRED_DONOR_PACKAGE_FILES,
    FRESH_FIRST_REQUIRED_RECIPIENT_PACKAGE_FILES,
    MODE_REQUIRED_SPECS,
    VERIFICATION_COMMAND_SPECS,
)
from .model import (
    WebsiteMigrationMode,
    WebsiteMigrationReport,
    PathKind,
    ProjectSnapshot,
    RequiredPathSpec,
    VerificationCommandSpec,
    _append_blocker,
    _append_check,
    _shell_cwd,
)
from .project_apps import _project_app_migration_labels
from .promotion_filesystem import _RETAINED_MARKER
from .promotion_recovery import _proven_marker_only_recipient
import os
from pathlib import Path
import stat
from quickscale_core.utils.git_errors import GitError
from quickscale_core.utils.git_repo import (
    has_git_repository,
    is_working_directory_clean,
)
from quickscale_core.utils.theme_validation import (
    SOLE_VALID_THEME,
    ThemeValidationError,
    validate_theme_preflight,
)


_open_directory = os.open
_stat_config_entry = os.stat
_list_directory = Path.iterdir


def _validate_project_root(
    report: WebsiteMigrationReport,
    *,
    label: str,
    path: Path,
) -> bool:
    """Validate that a project root is an existing absolute directory."""
    if not path.is_absolute():
        detail = f"{label} must be an absolute path: {path}"
        _append_check(report, name=f"{label}-path", status="failed", detail=detail)
        _append_blocker(report, detail)
        return False

    if not path.exists():
        detail = f"{label} does not exist: {path}"
        _append_check(report, name=f"{label}-path", status="failed", detail=detail)
        _append_blocker(report, detail)
        return False

    if not path.is_dir():
        detail = f"{label} must point to a directory: {path}"
        _append_check(report, name=f"{label}-path", status="failed", detail=detail)
        _append_blocker(report, detail)
        return False

    detail = f"{label} resolved to an absolute directory: {path}"
    _append_check(report, name=f"{label}-path", status="passed", detail=detail)
    return True


def _validate_distinct_paths(
    report: WebsiteMigrationReport, donor: Path, recipient: Path
) -> bool:
    """Validate that donor and recipient are separate, non-overlapping roots."""
    try:
        resolved_donor = donor.resolve(strict=True)
        resolved_recipient = recipient.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        detail = f"Unable to resolve DONOR and RECIPIENT filesystem identities: {exc}"
        _append_check(report, name="distinct-paths", status="failed", detail=detail)
        _append_blocker(report, detail)
        return False

    if (
        resolved_donor == resolved_recipient
        or resolved_donor.is_relative_to(resolved_recipient)
        or resolved_recipient.is_relative_to(resolved_donor)
    ):
        detail = (
            "DONOR and RECIPIENT must resolve to different, non-overlapping directories: "
            f"donor={resolved_donor}, recipient={resolved_recipient}."
        )
        _append_check(report, name="distinct-paths", status="failed", detail=detail)
        _append_blocker(report, detail)
        return False

    detail = (
        "DONOR and RECIPIENT resolve to distinct, non-overlapping directories: "
        f"donor={resolved_donor}, recipient={resolved_recipient}."
    )
    _append_check(report, name="distinct-paths", status="passed", detail=detail)
    return True


def _iter_required_specs(
    mode: WebsiteMigrationMode, role: str
) -> tuple[RequiredPathSpec, ...]:
    """Return the required path specs for a role and mode."""
    return COMMON_REQUIRED_SPECS[role] + MODE_REQUIRED_SPECS[mode][role]


def _validate_existing_path(
    report: WebsiteMigrationReport,
    *,
    check_name: str,
    candidate: Path,
    kind: PathKind,
    detail_label: str,
) -> bool:
    """Validate a concrete required file or directory path."""
    is_present = candidate.is_file() if kind == "file" else candidate.is_dir()
    if is_present:
        _append_check(
            report,
            name=check_name,
            status="passed",
            detail=f"Found required {kind} for {detail_label}: {candidate}",
        )
        return True

    detail = f"Missing required {kind} for {detail_label}: {candidate}."
    _append_check(report, name=check_name, status="failed", detail=detail)
    _append_blocker(report, detail)
    return False


def _validate_required_paths(
    report: WebsiteMigrationReport,
    *,
    role: str,
    project_path: Path,
    mode: WebsiteMigrationMode,
) -> bool:
    """Validate required files and directories for a project role."""
    passed = True
    for spec in _iter_required_specs(mode, role):
        candidate = project_path / spec.relative_path
        check_name = f"{role}-{spec.relative_path.replace('/', '-').replace('.', '_')}"
        if _validate_existing_path(
            report,
            check_name=check_name,
            candidate=candidate,
            kind=spec.kind,
            detail_label=f"{role} ({spec.description})",
        ):
            continue
        passed = False
    return passed


def _validate_theme_preflight_checks(
    report: WebsiteMigrationReport,
    *,
    donor_path: Path,
    recipient_path: Path,
) -> bool:
    """Validate theme preflight for both donor and recipient.

    Calls :func:`validate_theme_preflight` on both project roots before any
    identity loading, subprocess probes, or mutation steps.  Fails closed
    with explicit preflight check records and blockers when either project
    has a retired theme, malformed YAML, or missing ``project`` section.
    """
    passed = True

    for label, project_path in (("donor", donor_path), ("recipient", recipient_path)):
        try:
            validate_theme_preflight(project_path)
        except ThemeValidationError as exc:
            detail = str(exc)
            _append_check(
                report,
                name=f"{label}-theme-preflight",
                status="failed",
                detail=detail,
            )
            _append_blocker(report, f"{label} theme validation failed: {detail}")
            passed = False
        else:
            _append_check(
                report,
                name=f"{label}-theme-preflight",
                status="passed",
                detail=f"{label} theme preflight passed (sole supported theme: {SOLE_VALID_THEME}).",
            )

    return passed


def _validate_fresh_first_snapshot_paths(
    report: WebsiteMigrationReport,
    donor: ProjectSnapshot,
    recipient: ProjectSnapshot,
) -> bool:
    """Validate snapshot-dependent fresh-first files before mutation begins."""
    passed = True

    for relative_path in FRESH_FIRST_REQUIRED_DONOR_PACKAGE_FILES:
        if not _validate_existing_path(
            report,
            check_name=f"donor-package-{relative_path.replace('/', '-').replace('.', '_')}",
            candidate=donor.package_dir / relative_path,
            kind="file",
            detail_label=f"donor package file ({relative_path})",
        ):
            passed = False

    for relative_path in FRESH_FIRST_REQUIRED_RECIPIENT_PACKAGE_FILES:
        if not _validate_existing_path(
            report,
            check_name=f"recipient-package-{relative_path.replace('/', '-').replace('.', '_')}",
            candidate=recipient.package_dir / relative_path,
            kind="file",
            detail_label=f"recipient managed file ({relative_path})",
        ):
            passed = False

    return passed


def _blocked_due_to_missing_snapshots(report: WebsiteMigrationReport) -> bool:
    return report.donor is None or report.recipient is None


def _protected_recipient_paths(snapshot: ProjectSnapshot) -> list[Path]:
    paths = [
        snapshot.path / relative_path
        for relative_path in FRESH_FIRST_PROTECTED_ROOT_FILES
    ]
    paths.extend(
        snapshot.package_dir / relative_path
        for relative_path in FRESH_FIRST_PROTECTED_PACKAGE_FILES
    )
    return paths


def _fresh_first_identity_targets(snapshot: ProjectSnapshot) -> list[Path]:
    paths = [snapshot.config_path]
    state_path = snapshot.path / ".quickscale" / "state.yml"
    if state_path.is_file():
        paths.append(state_path)
    paths.extend(
        snapshot.path / relative_path
        for relative_path in FRESH_FIRST_IDENTITY_ROOT_FILES
    )
    paths.extend(
        snapshot.package_dir / relative_path
        for relative_path in FRESH_FIRST_IDENTITY_PACKAGE_FILES
    )
    return paths


def _verification_command_specs_for(
    donor: ProjectSnapshot | None,
) -> tuple[VerificationCommandSpec, ...]:
    """Return the verification stack, adding the app migration delta command.

    A donor with model-bearing project-owned apps adds one recipient-local
    fail-closed ``makemigrations`` command before ``migrate``; planning and
    execution share this builder so a dry-run plan matches the executed
    sequence. The command runs with stdin closed to ``DEVNULL`` so a
    manual-decision prompt fails instead of consuming terminal input.
    """
    specs = list(VERIFICATION_COMMAND_SPECS)
    if donor is None:
        return tuple(specs)
    labels = _project_app_migration_labels(donor)
    if not labels:
        return tuple(specs)

    insert_at = len(specs)
    for index, candidate in enumerate(specs):
        if candidate.requires_recipient_database:
            insert_at = index
            break
    specs.insert(
        insert_at,
        VerificationCommandSpec(
            display_command=(
                "poetry run python manage.py makemigrations " + " ".join(labels)
            ),
            argv=("poetry", "run", "python", "manage.py", "makemigrations", *labels),
            stdin_devnull=True,
        ),
    )
    return tuple(specs)


def _render_verification_commands(
    recipient_root: Path, *, donor: ProjectSnapshot | None = None
) -> list[str]:
    commands: list[str] = []
    for spec in _verification_command_specs_for(donor):
        working_dir = (
            recipient_root / spec.cwd_suffix
            if spec.cwd_suffix != "."
            else recipient_root
        )
        commands.append(_shell_cwd(working_dir) + spec.display_command)
    return commands


def _recipient_inspection_failure(
    report: WebsiteMigrationReport,
    path: Path,
    exc: OSError,
) -> bool:
    """Record a recipient inspection failure and return the refusal."""
    detail = f"Could not inspect RECIPIENT path {path}: {exc}"
    _append_check(report, name="RECIPIENT-path", status="failed", detail=detail)
    _append_blocker(report, detail)
    return False


def _validate_recipient_after_open(
    report: WebsiteMigrationReport,
    path: Path,
    entries: set[str],
    info: os.stat_result,
    descriptor: int,
    require_proven_marker_only: bool,
) -> bool:
    """Decide whether an opened recipient directory is safe to replace."""
    config_error: OSError | None = None
    try:
        config_info = _stat_config_entry(
            "quickscale.yml", dir_fd=descriptor, follow_symlinks=True
        )
    except FileNotFoundError:
        has_config = False
    except OSError as exc:
        has_config = False
        config_error = exc
    else:
        has_config = stat.S_ISREG(config_info.st_mode)
    if has_config:
        return True
    if entries == {_RETAINED_MARKER} and (
        not require_proven_marker_only or _proven_marker_only_recipient(path)
    ):
        return True
    # The descriptor anchors the enumerated tree, but a cooperating run can
    # replace or remove the path while this inspection runs. Confirm the
    # path still names the same directory before refusing; a missing or
    # different directory is a transition to revalidate under the lock.
    try:
        final_info = path.lstat()
    except FileNotFoundError:
        return True
    except OSError as exc:
        return _recipient_inspection_failure(report, path, exc)
    if (final_info.st_dev, final_info.st_ino) != (info.st_dev, info.st_ino):
        return True
    if config_error is not None:
        return _recipient_inspection_failure(report, path, config_error)
    # A retaining run can break an absolute config symlink's target while
    # the descriptor still anchors the directory, then restore it. Re-probe
    # once after the path identity is confirmed.
    try:
        config_info = _stat_config_entry(
            "quickscale.yml", dir_fd=descriptor, follow_symlinks=True
        )
    except FileNotFoundError:
        pass
    except OSError as exc:
        return _recipient_inspection_failure(report, path, exc)
    else:
        if stat.S_ISREG(config_info.st_mode):
            return True
    detail = (
        "Refusing to replace a non-QuickScale RECIPIENT directory: "
        f"{path} is non-empty and has no quickscale.yml."
    )
    _append_check(report, name="RECIPIENT-path", status="failed", detail=detail)
    _append_blocker(report, detail)
    return False


def _validate_replaceable_recipient_shape(
    report: WebsiteMigrationReport,
    path: Path,
    *,
    require_proven_marker_only: bool,
) -> bool:
    """Refuse a non-replaceable recipient before and under the admission lock."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return True
    except OSError as exc:
        return _recipient_inspection_failure(report, path, exc)
    if not stat.S_ISDIR(info.st_mode):
        return True
    try:
        entries = {entry.name for entry in _list_directory(path)}
    except FileNotFoundError:
        # The recipient can disappear between the type probe and enumeration
        # when a cooperating run moves it under the promotion lock. Defer to
        # the under-lock revalidation instead of treating the transition as a
        # permanent inspection failure.
        return True
    except OSError as exc:
        return _recipient_inspection_failure(report, path, exc)
    if not entries:
        return True
    try:
        descriptor = _open_directory(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        # The recipient disappeared after it was listed, for example when a
        # cooperating run retained it under the promotion lock. Defer to the
        # under-lock revalidation instead of refusing a transient absence.
        return True
    except OSError as exc:
        return _recipient_inspection_failure(report, path, exc)
    try:
        descriptor_info = os.fstat(descriptor)
        if (descriptor_info.st_dev, descriptor_info.st_ino) != (
            info.st_dev,
            info.st_ino,
        ):
            return True
        return _validate_recipient_after_open(
            report,
            path,
            entries,
            info,
            descriptor,
            require_proven_marker_only,
        )
    finally:
        os.close(descriptor)


def _existing_recipient_clean_tree_check(report: WebsiteMigrationReport) -> bool:
    """Refuse an in-place run when tracked recipient files are uncommitted.

    ``--existing-recipient`` preserves the baseline ``.git`` so the migration
    lands as a reviewable diff. A tracked working tree with uncommitted changes
    cannot keep that promise, so the run blocks before any mutation. Untracked,
    non-ignored files are allowed: they are not part of the baseline.
    """
    if report.recipient is None:
        raise ValueError("Recipient snapshot is unavailable.")

    recipient_path = report.recipient.path
    try:
        in_git_repository = has_git_repository(recipient_path)
    except GitError as exc:
        detail = (
            "Could not verify whether the existing RECIPIENT is a git "
            f"repository: {exc}. Install git or repair the repository before "
            "using --existing-recipient."
        )
        _append_check(
            report, name="existing-recipient-clean-tree", status="failed", detail=detail
        )
        _append_blocker(report, detail)
        return False

    if not in_git_repository:
        _append_check(
            report,
            name="existing-recipient-clean-tree",
            status="passed",
            detail=(
                "Recipient is not a git repository; there is no tracked "
                "baseline to protect."
            ),
        )
        return True

    try:
        clean = is_working_directory_clean(recipient_path, include_untracked=False)
    except GitError as exc:
        detail = (
            "Could not verify the existing RECIPIENT tracked working tree: "
            f"{exc}. Repair the Git repository or install git, then retry; "
            "unverified tracked state is never treated as clean."
        )
        _append_check(
            report, name="existing-recipient-clean-tree", status="failed", detail=detail
        )
        _append_blocker(report, detail)
        return False

    if clean:
        _append_check(
            report,
            name="existing-recipient-clean-tree",
            status="passed",
            detail="Recipient tracked working tree is clean.",
        )
        return True

    detail = (
        "Existing RECIPIENT has uncommitted tracked changes. If they are an "
        "interrupted migration run's writes, do not commit or discard them "
        "to bypass this guard: preserve the evidence and resume through the "
        "lock-held manual continuation. If they are your own baseline "
        "changes, commit or discard them before running with "
        "--existing-recipient so the migration stays a reviewable diff on "
        "the baseline commit."
    )
    _append_check(
        report, name="existing-recipient-clean-tree", status="failed", detail=detail
    )
    _append_blocker(report, detail)
    return False
