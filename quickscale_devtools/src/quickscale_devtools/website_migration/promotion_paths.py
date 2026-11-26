"""Reserved promotion paths and report-destination admission for iterate mode.

Iterate promotion owns a staging directory, a retained directory, a journal, a
lock and the ownership-marker names for every spelling of the recipient. A
report destination may not name any of those files, the recipient itself, or
live beneath one before its parents are created, and no promotion path may sit
inside the read-only donor.
"""

from .model import (
    WebsiteMigrationInput,
    WebsiteMigrationReport,
    _append_blocker,
    _append_check,
)
from .promotion_filesystem import (
    _PUBLISHED_MARKER,
    _RETAINED_MARKER,
    _STAGE_MARKER,
)
from .promotion_journal import _read_promotion_journal
from .promotion_staging import _quarantine_path
from .recipient_promotion import (
    _iterate_promotion_journal,
    _iterate_promotion_lock,
    _iterate_retained_dir,
    _iterate_stage_dir,
)
from ..report_rendering import _reserved_prefix_match, _reserved_report_path
import os
import stat
from pathlib import Path


def _reserved_promotion_paths(
    recipient: Path,
) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
    """Return the reserved promotion files and directories for every spelling."""
    files: list[Path] = []
    directories: list[Path] = []
    for candidate in (recipient, recipient.resolve()):
        directories.extend(
            [
                candidate,
                _iterate_stage_dir(candidate),
                _iterate_retained_dir(candidate),
            ]
        )
        files.extend(
            [
                _iterate_promotion_journal(candidate),
                _iterate_promotion_lock(candidate),
                candidate / _PUBLISHED_MARKER,
                _iterate_retained_dir(candidate) / _RETAINED_MARKER,
                candidate / _RETAINED_MARKER,
                _iterate_stage_dir(candidate) / "run" / _STAGE_MARKER,
            ]
        )
        journal_path = _iterate_promotion_journal(candidate)
        if journal_path.is_file():
            try:
                journal = _read_promotion_journal(
                    journal_path,
                    recipient=candidate,
                    retained_dir=_iterate_retained_dir(candidate),
                    stage_dir=_iterate_stage_dir(candidate),
                )
            except ValueError:
                pass
            else:
                stage_project = journal.stage_project
                quarantine = _quarantine_path(
                    stage_project.parent, stage_project.name, journal.token
                )
                files.extend(
                    [
                        _iterate_stage_dir(candidate)
                        / f".run-{journal.token}"
                        / _STAGE_MARKER,
                        stage_project / _PUBLISHED_MARKER,
                        quarantine / _PUBLISHED_MARKER,
                    ]
                )
    return tuple(dict.fromkeys(files)), tuple(dict.fromkeys(directories))


def _reject_donor_containment(
    reserved_files: tuple[Path, ...],
    reserved_dirs: tuple[Path, ...],
    donor: Path,
) -> None:
    """Refuse a promotion path that resolves inside the read-only donor."""
    for reserved in (*reserved_files, *reserved_dirs):
        if reserved.resolve().is_relative_to(donor):
            raise ValueError(
                "The promotion paths must be outside the DONOR: "
                f"{reserved} is inside {donor}"
            )


def _prefix_matches(candidate: Path, reserved: Path) -> bool:
    """Compare one walked prefix with a reserved path, including case aliases."""
    return (
        candidate == reserved
        or candidate.is_relative_to(reserved)
        or _reserved_prefix_match(candidate, reserved)
    )


def _reject_reserved_prefixes(
    candidate: Path,
    report_path: Path,
    *,
    reserved_files: tuple[Path, ...],
    admission_dirs: tuple[Path, ...],
) -> None:
    """Refuse one walked prefix that names or lives beneath a promotion path."""
    for reserved in reserved_files:
        if _prefix_matches(candidate, reserved):
            raise ValueError(
                "REPORT_PATH must not name a reserved promotion path or a path "
                f"beneath one: {report_path}"
            )
    for directory in admission_dirs:
        if _prefix_matches(candidate, directory):
            raise ValueError(
                f"REPORT_PATH must not name a promotion directory: {report_path}"
            )


_MAX_REPORT_PATH_SYMLINKS = 64


_MAX_DONOR_SYMLINKS = 10000


def _donor_symlink_targets(donor: Path) -> list[Path]:
    """Resolve every symlink reachable through the donor tree.

    The donor is read-only for the whole workflow, and the migration executor
    follows directory symlinks while copying component, utility, design and
    project-app trees. This scan therefore follows them too, so a link reached
    through a copied directory is a supported input and a report destination
    that aliases its target is refused. A directory identity guard stops link
    cycles, and an unexpectedly link-heavy donor fails closed.
    """
    targets: list[Path] = []
    visited: set[tuple[int, int]] = set()

    def scan(directory: Path) -> None:
        try:
            info = directory.stat()
        except OSError:
            return
        identity = (info.st_dev, info.st_ino)
        if identity in visited:
            return
        visited.add(identity)
        try:
            entries = list(os.scandir(directory))
        except OSError:
            return
        for entry in entries:
            path = Path(entry.path)
            try:
                entry_info = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if entry.is_symlink():
                try:
                    target = path.resolve()
                except OSError:
                    continue
                targets.append(target)
                if len(targets) > _MAX_DONOR_SYMLINKS:
                    raise ValueError(
                        "Could not verify the report destination against the DONOR: "
                        f"more than {_MAX_DONOR_SYMLINKS} symbolic links"
                    )
                if target.is_dir():
                    scan(target)
            elif stat.S_ISDIR(entry_info.st_mode):
                scan(path)

    scan(donor)
    return targets


def _normalized_anchor(path: Path) -> Path:
    """Normalize an equivalent filesystem root the way publication resolves it."""
    anchor = Path(path.anchor)
    if str(anchor).startswith("//"):
        # POSIX treats a double leading slash as an implementation-defined
        # root; Linux resolves it to "/", so admission must compare the same
        # destination publication later resolves.
        return Path("/")
    return anchor


def _walk_report_destination(
    report_path: Path,
    *,
    reserved_files: tuple[Path, ...],
    admission_dirs: tuple[Path, ...],
) -> Path:
    """Walk the destination's raw components and refuse a promotion-owned traversal.

    ``Path.resolve`` collapses the final destination and ``os.path.abspath``
    collapses ``..`` lexically before any symlink is followed, so neither can
    see every path the writer would walk. This walk follows the original
    components in order, resolves each symbolic link (relative targets
    included) and checks both the spelling and the filesystem location against
    the reserved promotion paths. A loop or an excessive link chain is
    diagnosed here instead of being silently truncated. The returned path is
    the fully resolved destination admitted for report publication.
    """
    if report_path.is_absolute():
        anchor = _normalized_anchor(report_path)
        physical = anchor
        lexical = anchor
        pending = list(report_path.parts[1:])
    else:
        physical = Path.cwd().resolve()
        lexical = physical
        pending = list(report_path.parts)
    _reject_reserved_prefixes(
        physical,
        report_path,
        reserved_files=reserved_files,
        admission_dirs=admission_dirs,
    )
    _reject_reserved_prefixes(
        lexical,
        report_path,
        reserved_files=reserved_files,
        admission_dirs=admission_dirs,
    )
    followed: set[tuple[tuple[int, int], tuple[str, ...]]] = set()
    followed_count = 0
    while pending:
        part = pending.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            physical = physical.parent
            lexical = lexical.parent
            _reject_reserved_prefixes(
                physical,
                report_path,
                reserved_files=reserved_files,
                admission_dirs=admission_dirs,
            )
            _reject_reserved_prefixes(
                lexical,
                report_path,
                reserved_files=reserved_files,
                admission_dirs=admission_dirs,
            )
            continue
        next_physical = physical / part
        next_lexical = lexical / part
        _reject_reserved_prefixes(
            next_physical,
            report_path,
            reserved_files=reserved_files,
            admission_dirs=admission_dirs,
        )
        _reject_reserved_prefixes(
            next_lexical,
            report_path,
            reserved_files=reserved_files,
            admission_dirs=admission_dirs,
        )
        try:
            info = os.lstat(next_physical)
        except OSError:
            physical = next_physical
            lexical = next_lexical
            continue
        if stat.S_ISLNK(info.st_mode):
            followed_count += 1
            identity = (info.st_dev, info.st_ino)
            state = (identity, tuple(pending))
            if state in followed:
                raise ValueError(
                    "REPORT_PATH contains a symbolic-link loop at "
                    f"{next_physical}: {report_path}"
                )
            if followed_count > _MAX_REPORT_PATH_SYMLINKS:
                raise ValueError(
                    "REPORT_PATH follows more than "
                    f"{_MAX_REPORT_PATH_SYMLINKS} symbolic links: {report_path}"
                )
            followed.add(state)
            target = os.readlink(next_physical)
            target_path = Path(target)
            if target_path.is_absolute():
                physical = _normalized_anchor(target_path)
                lexical = physical
                target_parts = target_path.parts[1:]
            else:
                physical = next_physical.parent
                lexical = next_lexical.parent
                target_parts = target_path.parts
            pending = list(target_parts) + pending
            continue
        if pending and not stat.S_ISDIR(info.st_mode):
            raise ValueError(
                "REPORT_PATH has a non-directory ancestor "
                f"{next_physical}: {report_path}"
            )
        physical = next_physical
        lexical = next_lexical
    _reject_reserved_prefixes(
        physical,
        report_path,
        reserved_files=reserved_files,
        admission_dirs=admission_dirs,
    )
    return physical


def _reject_reserved_file_aliases(
    destination: Path, report_path: Path, reserved_files: tuple[Path, ...]
) -> None:
    """Refuse a destination that is the same file as a reserved promotion path."""
    for reserved in reserved_files:
        reserved_path = reserved.resolve()
        if not (destination.exists() and reserved_path.exists()):
            continue
        try:
            if destination.samefile(reserved_path):
                raise ValueError(
                    "REPORT_PATH must not refer to the same file as a reserved "
                    f"promotion path: {report_path}"
                )
        except OSError as exc:
            raise ValueError(
                f"Could not verify the report path against {reserved_path}: {exc}"
            ) from exc


def _reject_donor_destination(inputs: WebsiteMigrationInput, destination: Path) -> None:
    """Refuse a destination that writes into or aliases a read-only donor input."""
    donor_resolved = inputs.donor.resolve()
    if destination == donor_resolved or destination.is_relative_to(donor_resolved):
        raise ValueError(
            f"REPORT_PATH must not write into the read-only DONOR: {inputs.report_path}"
        )
    for donor_target in _donor_symlink_targets(inputs.donor):
        if destination == donor_target or destination.is_relative_to(donor_target):
            raise ValueError(
                "REPORT_PATH must not alias a read-only DONOR input: "
                f"{inputs.report_path}"
            )
        if not (destination.exists() and donor_target.exists()):
            continue
        try:
            if destination.samefile(donor_target):
                raise ValueError(
                    "REPORT_PATH must not alias a read-only DONOR input: "
                    f"{inputs.report_path}"
                )
        except OSError as exc:
            raise ValueError(
                f"Could not verify the report path against {donor_target}: {exc}"
            ) from exc


def _reject_unusable_destination(
    inputs: WebsiteMigrationInput, destination: Path
) -> None:
    """Refuse a hard-linked file or an iterate destination that cannot hold a file."""
    if destination.is_file():
        try:
            destination_info = destination.stat()
        except OSError as exc:
            raise ValueError(
                f"Could not verify the report destination {destination}: {exc}"
            ) from exc
        if destination_info.st_nlink > 1:
            raise ValueError(
                "REPORT_PATH must not be a hard link to an existing file: "
                f"{inputs.report_path}"
            )
    if inputs.mode == "iterate" and destination.exists() and not destination.is_file():
        raise ValueError(
            f"REPORT_PATH must be a file path, not an existing directory: {inputs.report_path}"
        )


def _validate_report_path(inputs: WebsiteMigrationInput) -> Path | None:
    """Reserve the promotion paths and reject a lock inside the donor.

    The recipient itself is reserved at admission as well as at publication:
    a report written there could occupy the path a promotion publishes into,
    and publication refuses it after the mutation. The original components -
    including an input-level ``..`` and every relative symlink target - are
    walked too, so a destination that traverses a promotion-owned path is
    refused before the mutation in both the direct and the pending-recovery
    cases. The returned resolved destination is the one publication binds to;
    a destination that cannot be walked (a symlink loop) is refused here.
    """
    reserved_files, reserved_dirs = _reserved_promotion_paths(inputs.recipient)
    if not inputs.dry_run:
        _reject_donor_containment(reserved_files, reserved_dirs, inputs.donor.resolve())
    if inputs.report_path is None:
        return None
    try:
        reserved_match = _reserved_report_path(inputs.report_path, reserved_files)
    except OSError, RuntimeError:
        # The component walk below reports a loop with the path that caused it.
        reserved_match = None
    if reserved_match is not None:
        raise ValueError(
            "REPORT_PATH must not name a reserved promotion path or a path beneath "
            f"one: {inputs.report_path}"
        )
    destination = _walk_report_destination(
        inputs.report_path,
        reserved_files=reserved_files,
        admission_dirs=(*reserved_dirs, inputs.recipient),
    )
    _reject_reserved_file_aliases(destination, inputs.report_path, reserved_files)
    _reject_donor_destination(inputs, destination)
    _reject_unusable_destination(inputs, destination)
    return destination


def _prefix_hits_promotion(
    path: Path, promotion_targets: list[tuple[Path, str]]
) -> str | None:
    """Return the promotion label a literal or resolved path prefix reaches."""
    for promotion, label in promotion_targets:
        if path == promotion or path.is_relative_to(promotion):
            return label
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if resolved == promotion or resolved.is_relative_to(promotion):
            return label
    return None


def _donor_input_traversal(
    donor_input: Path, promotion_targets: list[tuple[Path, str]]
) -> str | None:
    """Return the promotion path label a donor input's raw component walk hits.

    The walk keeps the original components, descends through directory links
    and checks every literal and resolved prefix before lexical normalization,
    so a `recipient/..` or `via -> recipient/..` hop is not hidden.
    """
    if not donor_input.is_absolute():
        donor_input = Path.cwd() / donor_input
    current = Path(donor_input.anchor)
    pending = list(donor_input.parts[1:])
    visited: set[tuple[int, int]] = set()
    linked = 0
    while pending:
        part = pending.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            current = current.parent
            continue
        next_path = current / part
        hit = _prefix_hits_promotion(next_path, promotion_targets)
        if hit is not None:
            return hit
        try:
            info = os.lstat(next_path)
        except OSError:
            current = next_path
            continue
        if not stat.S_ISLNK(info.st_mode):
            current = next_path
            continue
        linked += 1
        identity = (info.st_dev, info.st_ino)
        if identity in visited or linked > 64:
            return None
        visited.add(identity)
        try:
            raw_target = os.readlink(next_path)
        except OSError:
            return None
        target = Path(raw_target)
        if not target.is_absolute():
            target = next_path.parent / target
        prefix = Path(target.parts[0]) if target.parts else target
        for target_part in target.parts[1:]:
            prefix = prefix / target_part
            hit = _prefix_hits_promotion(prefix, promotion_targets)
            if hit is not None:
                return hit
        current = Path(target.parts[0]) if target.parts else target
        pending = list(target.parts[1:]) + pending
    return None


def _validate_iterate_distinct_paths(
    report: WebsiteMigrationReport,
    donor: Path,
    recipient: Path,
    *,
    include_retained: bool = True,
) -> bool:
    """Validate that donor, recipient, stage, and retained paths are separate.

    The staging directory is removed recursively and the retained prior
    recipient is restored or removed during recovery, so the read-only donor
    must not live inside either (and neither may live inside the donor).
    ``include_retained`` is false for an in-place baseline run, which neither
    stages nor retains a recipient.
    """
    resolved_donor = donor.resolve()
    resolved_recipient = recipient.resolve()
    resolved_stage = _iterate_stage_dir(recipient).resolve()
    resolved_retained = _iterate_retained_dir(recipient).resolve()

    retained_pairs: tuple[tuple[Path, Path, str, str], ...] = ()
    if include_retained:
        retained_pairs = (
            (
                resolved_donor,
                resolved_retained,
                "DONOR",
                "retained prior-recipient directory",
            ),
            (
                resolved_recipient,
                resolved_retained,
                "RECIPIENT",
                "retained prior-recipient directory",
            ),
            (
                resolved_stage,
                resolved_retained,
                "staging directory",
                "retained prior-recipient directory",
            ),
        )
    pairs = (
        (resolved_donor, resolved_recipient, "DONOR", "RECIPIENT"),
        (resolved_donor, resolved_stage, "DONOR", "staging directory"),
        (resolved_recipient, resolved_stage, "RECIPIENT", "staging directory"),
        *retained_pairs,
    )
    for left, right, left_label, right_label in pairs:
        if left == right or left.is_relative_to(right) or right.is_relative_to(left):
            detail = (
                f"{left_label} and {right_label} must resolve to different, "
                f"non-overlapping directories: {left_label}={left}, "
                f"{right_label}={right}."
            )
            _append_check(report, name="distinct-paths", status="failed", detail=detail)
            _append_blocker(report, detail)
            return False

    promotion_targets = [
        (resolved_recipient, "RECIPIENT"),
        (resolved_stage, "staging directory"),
    ]
    if include_retained:
        promotion_targets.append(
            (resolved_retained, "retained prior-recipient directory")
        )
    for donor_name in ("quickscale.yml", "pyproject.toml"):
        donor_path = donor / donor_name
        try:
            donor_input = donor_path.resolve()
        except OSError:
            continue
        traversed = _donor_input_traversal(donor_path, promotion_targets)
        if traversed is not None:
            detail = (
                f"DONOR {donor_name} must not traverse the {traversed}: {donor_input}."
            )
            _append_check(report, name="distinct-paths", status="failed", detail=detail)
            _append_blocker(report, detail)
            return False
        for target, label in promotion_targets:
            if donor_input == target or donor_input.is_relative_to(target):
                detail = (
                    f"DONOR {donor_name} must not resolve inside the {label}: "
                    f"{donor_input}."
                )
                _append_check(
                    report, name="distinct-paths", status="failed", detail=detail
                )
                _append_blocker(report, detail)
                return False

    detail = (
        "DONOR, RECIPIENT, and the staging directory resolve to distinct, "
        f"non-overlapping directories: donor={resolved_donor}, "
        f"recipient={resolved_recipient}, stage={resolved_stage}."
    )
    if include_retained:
        detail = (
            "DONOR, RECIPIENT, the staging directory, and the retained "
            "prior-recipient directory resolve to distinct, non-overlapping "
            f"directories: donor={resolved_donor}, recipient={resolved_recipient}, "
            f"stage={resolved_stage}, retained={resolved_retained}."
        )
    _append_check(report, name="distinct-paths", status="passed", detail=detail)
    return True
