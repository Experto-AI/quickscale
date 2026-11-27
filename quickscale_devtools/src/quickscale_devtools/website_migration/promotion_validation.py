"""State validation for an in-flight iterate promotion journal."""

from .promotion_filesystem import (
    _STAGE_MARKER,
    _owner_marker_matches,
    _published_marker_matches,
    _stable_identity,
)
from .promotion_journal import PromotionJournal
import os
import stat
from pathlib import Path


def _validate_initializing_state(journal: PromotionJournal, journal_path: Path) -> None:
    """Refuse a journal whose initialization is no longer the recorded state."""
    if journal.retained.exists() or journal.retained.is_symlink():
        raise ValueError(
            "Refusing to discard a staged initialization: the retained directory "
            f"{journal.retained} exists, but the journal at {journal_path} records "
            "that no recipient move started."
        )
    if _stable_identity(journal.recipient) != journal.recipient_identity:
        raise ValueError(
            "Refusing to discard a staged initialization: the recipient changed "
            f"after the journal at {journal_path} recorded it; inspect both "
            "before retrying."
        )


def _is_stage_marker_temporary(entry: Path) -> bool:
    """Return whether an entry is this tool's unfinished stage-marker write."""
    return (
        entry.name.startswith(f".{_STAGE_MARKER}.")
        and entry.name.endswith(".tmp")
        and entry.is_file()
        and not entry.is_symlink()
    )


def _marker_temporary_carries_token(entry: Path, token: str) -> bool:
    """Return whether a marker temporary's bytes could be our interrupted write."""
    if not _is_stage_marker_temporary(entry):
        return False
    try:
        content = entry.read_bytes()
    except OSError:
        return False
    return (token.encode("utf-8") + b"\n").startswith(content)


def _validate_creation_directory(
    directory: Path, journal_path: Path, label: str
) -> bool:
    """Validate one token-owned directory in its pre-identity window.

    The tool creates the directory, records its identity and only then writes
    its content or ownership marker. Before that identity exists, an empty
    directory is indistinguishable from an unrelated one, so it is preserved
    with the journal instead of being adopted and deleted. Returns True only
    for an identity-matched directory; the caller handles that branch.
    """
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise ValueError(
            f"Refusing to discard the {label} {directory}: it is not a directory; "
            f"the journal at {journal_path} is preserved."
        )
    if not directory.exists():
        return False
    entries = list(directory.iterdir())
    if not entries:
        raise ValueError(
            f"Refusing to discard the {label} {directory}: it is empty and no "
            f"identity is recorded in {journal_path}; the journal is preserved."
        )
    raise ValueError(
        f"Refusing to discard the {label} {directory}: it holds content without a "
        f"recorded identity; the journal at {journal_path} is preserved."
    )


def _validate_temporary_run(
    directory: Path,
    token: str,
    journal_path: Path,
    *,
    expected_run_identity: tuple[int, int] | None = None,
) -> None:
    """Validate the temporary run directory's writer-produced creation states.

    The tool creates the ``.run-<token>`` spelling empty, writes exactly one
    marker temporary, and renames that file to the final marker before renaming
    the directory to ``run``. An interrupted marker write therefore leaves the
    temporary spelling empty or holding exactly one temporary file; the final
    ``run`` spelling always carries its marker when it exists. Anything else -
    an empty ``run``, a second temporary, both spellings, or unrelated content
    - is a foreign tree and is preserved together with the journal. A recorded
    run identity is enforced at either spelling before cleanup.
    """
    if not (directory.exists() or directory.is_symlink()):
        return
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(
            f"Refusing to discard the staged run directory {directory}: it is not "
            f"a directory; the journal at {journal_path} is preserved."
        )
    if (
        expected_run_identity is not None
        and _stable_identity(directory) != expected_run_identity
    ):
        raise ValueError(
            f"Refusing to discard the staged run directory {directory}: it no "
            f"longer matches the run identity recorded in {journal_path}; the "
            "journal is preserved."
        )
    entries = list(directory.iterdir())
    if not entries:
        if directory.name == "run" and expected_run_identity is None:
            raise ValueError(
                f"Refusing to discard the staged run directory {directory}: the "
                "run spelling cannot be empty without its recorded identity "
                f"because its ownership marker is written before the directory "
                f"appears; the journal at {journal_path} is preserved."
            )
        return
    names = {entry.name for entry in entries}
    if names == {_STAGE_MARKER}:
        if _owner_marker_matches(directory, _STAGE_MARKER, token) is not True:
            raise ValueError(
                f"Refusing to discard the staged run directory {directory}: it "
                f"does not carry the ownership marker recorded in {journal_path}."
            )
        return
    if len(entries) == 1 and _marker_temporary_carries_token(entries[0], token):
        return
    if any(_is_stage_marker_temporary(entry) for entry in entries):
        raise ValueError(
            f"Refusing to discard the staged run directory {directory}: it holds "
            f"more than one marker temporary or additional content; the journal at "
            f"{journal_path} is preserved."
        )
    raise ValueError(
        f"Refusing to discard the staged run directory {directory}: it holds "
        f"unexpected content; the journal at {journal_path} is preserved."
    )


def _validate_temporary_stage(
    temporary_stage: Path,
    token: str,
    journal_path: Path,
    *,
    require_run: bool,
    expected_run_identity: tuple[int, int] | None = None,
) -> None:
    """Validate a token-named directory that holds the staging run being built.

    Before the creation identity is recorded, only an empty ``.new`` temporary
    root is writer-producible (``require_run`` is false for it). Once the root
    is renamed to the creation spelling it always holds the run, either under
    ``.run-<token>`` or at ``run``; an empty ``run`` is never written.
    """
    if temporary_stage.is_symlink() or not temporary_stage.is_dir():
        raise ValueError(
            f"Refusing to discard the staging creation directory {temporary_stage}: "
            f"it is not a directory; the journal at {journal_path} is preserved."
        )
    names = {entry.name for entry in temporary_stage.iterdir()}
    if not names:
        if require_run:
            raise ValueError(
                f"Refusing to discard the staging creation directory "
                f"{temporary_stage}: it is empty and no identity is recorded in "
                f"{journal_path}; the journal is preserved."
            )
        return
    allowed = {"run", f".run-{token}"}
    if len(names) > 1 or not names <= allowed:
        raise ValueError(
            "Refusing to discard the staging creation directory "
            f"{temporary_stage}: it holds unexpected content "
            f"({', '.join(sorted(names))}); the journal at {journal_path} is "
            "preserved."
        )
    _validate_temporary_run(
        temporary_stage / next(iter(names)),
        token,
        journal_path,
        expected_run_identity=expected_run_identity,
    )


def _validate_creation_paths(
    outer_stage_dir: Path,
    creation_paths: list[Path],
    token: str,
    journal_path: Path,
    expected_stage_identity: tuple[int, int] | None,
    expected_creation_identity: tuple[int, int] | None,
    expected_run_identity: tuple[int, int] | None,
) -> bool:
    """Validate a token-named creation path; return True when one exists.

    A recorded creation identity must match the surviving spelling before any
    content is considered. The empty-only pre-identity corner belongs to the
    ``.new`` temporary root; the creation spelling always holds its run when it
    first appears. An identity-matched empty creation root is a recovery-produced
    state left by a previous marker-last deletion, not a replacement.
    """
    if not creation_paths:
        return False
    if expected_stage_identity is not None:
        raise ValueError(
            "Refusing to remove the staging directory "
            f"{outer_stage_dir}: its token-named creation path "
            f"{creation_paths[0]} exists after the identity was recorded in "
            f"{journal_path}; the journal is preserved."
        )
    if outer_stage_dir.exists() or outer_stage_dir.is_symlink():
        raise ValueError(
            "Refusing to remove the staged run directory: both the staging "
            f"directory {outer_stage_dir} and its creation path "
            f"{creation_paths[0]} exist; the journal at {journal_path} is "
            "preserved."
        )
    if len(creation_paths) > 1:
        raise ValueError(
            "Refusing to remove the staged run directory: both token-named "
            f"creation paths {creation_paths[0]} and {creation_paths[1]} "
            f"exist; the journal at {journal_path} is preserved."
        )
    creation_dir = outer_stage_dir.parent / f".{outer_stage_dir.name}.init-{token}"
    if expected_creation_identity is not None:
        if _stable_identity(creation_paths[0]) != expected_creation_identity:
            raise ValueError(
                "Refusing to remove the staging creation directory "
                f"{creation_paths[0]}: it no longer matches the identity recorded "
                f"in {journal_path}; the journal is preserved."
            )
        if not any(creation_paths[0].iterdir()):
            # Recovery can empty the identity-matched creation root after a
            # previous marker-last deletion. An empty replacement never matches
            # the recorded identity, so the identity check above already
            # refused it.
            return True
    elif any(creation_paths[0].iterdir()):
        raise ValueError(
            "Refusing to remove the staging creation directory "
            f"{creation_paths[0]}: it holds content but no creation-root identity "
            f"is recorded in {journal_path}; the journal is preserved."
        )
    else:
        raise ValueError(
            "Refusing to remove the staging creation directory "
            f"{creation_paths[0]}: it is empty and no creation-root identity is "
            f"recorded in {journal_path}; the journal is preserved."
        )
    _validate_temporary_stage(
        creation_paths[0],
        token,
        journal_path,
        require_run=creation_paths[0] == creation_dir,
        expected_run_identity=expected_run_identity,
    )
    return True


def _validate_stage_identity(
    outer_stage_dir: Path,
    entries: set[str],
    journal_path: Path,
    expected_stage_identity: tuple[int, int] | None,
    expected_creation_identity: tuple[int, int] | None,
) -> None:
    """Validate a present stage directory's identity or creation-root identity."""
    if expected_stage_identity is not None:
        if _stable_identity(outer_stage_dir) != expected_stage_identity:
            raise ValueError(
                f"Refusing to remove the staging directory {outer_stage_dir}: it no "
                f"longer matches the identity recorded in {journal_path}; the "
                "journal is preserved."
            )
        return
    if not entries:
        raise ValueError(
            "Refusing to remove the staging directory "
            f"{outer_stage_dir}: it is empty and no identity is recorded in "
            f"{journal_path}; the journal is preserved."
        )
    if expected_creation_identity is None:
        raise ValueError(
            "Refusing to remove the staging directory "
            f"{outer_stage_dir}: it holds content but no creation-root identity is "
            f"recorded in {journal_path}; the journal is preserved."
        )
    if _stable_identity(outer_stage_dir) != expected_creation_identity:
        raise ValueError(
            f"Refusing to remove the staging directory {outer_stage_dir}: it no "
            "longer matches the creation-root identity recorded in "
            f"{journal_path} before the stage identity was written; the journal "
            "is preserved."
        )


def _validate_outer_stage(
    run_dir: Path,
    token: str,
    journal_path: Path,
    *,
    allow_temporary_run: bool,
    expected_stage_identity: tuple[int, int] | None,
    expected_creation_identity: tuple[int, int] | None = None,
    expected_run_identity: tuple[int, int] | None = None,
) -> None:
    """Validate the outer staging directory and its allowed entry names.

    A recorded stage identity is checked whether or not the directory holds
    entries, so a replacement is refused before any cleanup. Until the stage
    identity is recorded, a present stage is accepted only when its rename-stable
    identity still matches the recorded creation root, because the writer
    renames that root into place; an empty directory is never a written state.
    The token-named creation path shows the run too, so it is validated at the
    same identity and naming boundary.
    """
    outer_stage_dir = run_dir.parent
    creation_dir = outer_stage_dir.parent / f".{outer_stage_dir.name}.init-{token}"
    temporary_root = (
        outer_stage_dir.parent / f".{outer_stage_dir.name}.init-{token}.new"
    )
    temporary_run = outer_stage_dir / f".run-{token}"
    if outer_stage_dir.is_symlink() or (
        outer_stage_dir.exists() and not outer_stage_dir.is_dir()
    ):
        raise ValueError(
            "Refusing to remove the staged run directory: the staging path "
            f"{outer_stage_dir} is not a directory; the journal at {journal_path} "
            "is preserved."
        )
    creation_paths = [
        path
        for path in (creation_dir, temporary_root)
        if path.exists() or path.is_symlink()
    ]
    if _validate_creation_paths(
        outer_stage_dir,
        creation_paths,
        token,
        journal_path,
        expected_stage_identity,
        expected_creation_identity,
        expected_run_identity,
    ):
        return
    if not outer_stage_dir.exists():
        return
    entries = {entry.name for entry in outer_stage_dir.iterdir()}
    allowed = {run_dir.name}
    if allow_temporary_run:
        allowed.add(temporary_run.name)
    unexpected = sorted(entries - allowed)
    if unexpected:
        raise ValueError(
            "Refusing to remove the staged run directory: the staging "
            f"directory {outer_stage_dir} holds unexpected content "
            f"({', '.join(unexpected)}); the journal at {journal_path} is "
            "preserved."
        )
    if (
        allow_temporary_run
        and run_dir.name in entries
        and temporary_run.name in entries
    ):
        raise ValueError(
            "Refusing to remove the staged run directory: the staging "
            f"directory {outer_stage_dir} holds both the run directory and its "
            f"marker temporary; the journal at {journal_path} is preserved."
        )
    _validate_stage_identity(
        outer_stage_dir,
        entries,
        journal_path,
        expected_stage_identity,
        expected_creation_identity,
    )
    if allow_temporary_run:
        _validate_temporary_run(
            temporary_run,
            token,
            journal_path,
            expected_run_identity=expected_run_identity,
        )


def _validate_empty_run_identity(
    run_dir: Path,
    journal_path: Path,
    expected_run_identity: tuple[int, int] | None,
) -> None:
    """Require the recorded identity for an empty run directory."""
    if expected_run_identity is None:
        raise ValueError(
            f"Refusing to remove the empty staged run directory {run_dir}: no "
            f"directory identity is recorded in {journal_path}; the journal is "
            "preserved."
        )
    if _stable_identity(run_dir) != expected_run_identity:
        raise ValueError(
            f"Refusing to remove the staged run directory {run_dir}: it no "
            f"longer matches the identity recorded in {journal_path}; the "
            "journal is preserved."
        )


def _validate_run_cleanup_entries(
    run_dir: Path,
    token: str,
    journal_path: Path,
    *,
    allow_staged_entries: bool,
    expected_run_identity: tuple[int, int] | None,
) -> None:
    """Validate the marked run directory's entries before deletion."""
    if (
        expected_run_identity is not None
        and _stable_identity(run_dir) != expected_run_identity
    ):
        raise ValueError(
            f"Refusing to remove the staged run directory {run_dir}: it no longer "
            f"matches the identity recorded in {journal_path}; the journal is "
            "preserved."
        )
    entries = {entry.name for entry in run_dir.iterdir()}
    if not entries:
        _validate_empty_run_identity(run_dir, journal_path, expected_run_identity)
        return
    marker_state = _owner_marker_matches(run_dir, _STAGE_MARKER, token)
    if marker_state is False:
        raise ValueError(
            f"Refusing to remove the staged run directory {run_dir}: it carries a "
            f"different ownership marker; the journal at {journal_path} is "
            "preserved."
        )
    if marker_state is None:
        raise ValueError(
            f"Refusing to remove the staged run directory {run_dir}: it does not "
            f"carry the ownership marker recorded in {journal_path}; the journal "
            "is preserved."
        )
    if not allow_staged_entries:
        unexpected = sorted(entries - {_STAGE_MARKER})
        if unexpected:
            raise ValueError(
                f"Refusing to remove the staged run directory {run_dir}: it holds "
                f"unexpected content ({', '.join(unexpected)}); the journal at "
                f"{journal_path} is preserved."
            )


def _validate_stage_cleanup_boundary(
    run_dir: Path,
    token: str,
    journal_path: Path,
    *,
    allow_staged_entries: bool,
    allow_temporary_run: bool = False,
    expected_run_identity: tuple[int, int] | None = None,
    expected_stage_identity: tuple[int, int] | None = None,
    expected_creation_identity: tuple[int, int] | None = None,
) -> None:
    """Validate the outer stage and token-owned run directory before deletion.

    Every destructive recovery step and every journal advance calls this first,
    so a foreign run marker, a duplicate temporary or an unexpected outer-stage
    entry is refused while the journal and both trees stay in place. Callers
    that are still discarding a staged project pass ``allow_staged_entries``;
    post-publication cleanup accepts only the final marker or an empty run
    directory. ``allow_temporary_run`` is reserved for initialization, where the
    marker write or the directory rename may have stopped before ``run``
    appeared; every later phase refuses that initialization-only directory.
    """
    _validate_outer_stage(
        run_dir,
        token,
        journal_path,
        allow_temporary_run=allow_temporary_run,
        expected_stage_identity=expected_stage_identity,
        expected_creation_identity=expected_creation_identity,
        expected_run_identity=expected_run_identity,
    )
    if not (run_dir.exists() or run_dir.is_symlink()):
        return
    if run_dir.is_symlink() or not run_dir.is_dir():
        raise ValueError(
            f"Refusing to remove the staged run directory {run_dir}: it is not a "
            f"directory; the journal at {journal_path} is preserved."
        )
    _validate_run_cleanup_entries(
        run_dir,
        token,
        journal_path,
        allow_staged_entries=allow_staged_entries,
        expected_run_identity=expected_run_identity,
    )


def _validate_staged_project_state(
    journal: PromotionJournal, journal_path: Path
) -> None:
    """Validate the journal-recorded staged project itself."""
    project = journal.stage_project
    if not (project.exists() or project.is_symlink()):
        return
    if project.is_symlink() or not project.is_dir():
        raise ValueError(
            f"Refusing to discard the staged project {project}: it is not a "
            f"directory; the journal at {journal_path} is preserved."
        )
    if any(project.iterdir()) and journal.staged_identity is None:
        raise ValueError(
            f"Refusing to discard the staged project {project}: it holds "
            f"content without a recorded identity in {journal_path}."
        )
    if (
        journal.staged_identity is not None
        and _stable_identity(project) != journal.staged_identity
    ):
        raise ValueError(
            f"Refusing to discard the staged project {project}: it no longer "
            f"matches the identity recorded in {journal_path}."
        )
    if _published_marker_matches(project, journal.token) is False:
        raise ValueError(
            f"Refusing to discard the staged project {project}: it carries a "
            "different published ownership marker; the journal at "
            f"{journal_path} is preserved."
        )


def _validate_staged_scratch_root(
    run_dir: Path,
    journal: PromotionJournal,
    journal_path: Path,
    scratch_name: str,
) -> None:
    """Validate the token-owned apply scratch root before deletion."""
    scratch_path = run_dir / scratch_name
    if journal.scratch_identity is not None:
        if _stable_identity(scratch_path) != journal.scratch_identity:
            raise ValueError(
                f"Refusing to discard the staged apply scratch root {scratch_path}: "
                f"it no longer matches the identity recorded in {journal_path}; the "
                "journal is preserved."
            )
        marker_state = _owner_marker_matches(scratch_path, _STAGE_MARKER, journal.token)
        if marker_state is True:
            return
        entries = list(scratch_path.iterdir())
        if not entries:
            return
        if len(entries) == 1 and _marker_temporary_carries_token(
            entries[0], journal.token
        ):
            return
        raise ValueError(
            f"Refusing to discard the staged apply scratch root {scratch_path}: it "
            f"does not carry the ownership marker recorded in {journal_path}; the "
            "journal is preserved."
        )
    _validate_creation_directory(
        scratch_path,
        journal_path,
        "staged apply scratch root",
    )


def _validate_stage_initialization(
    journal: PromotionJournal, journal_path: Path
) -> None:
    """Validate the journal's token-marked run directory and recorded project."""
    run_dir = journal.stage_project.parent
    _validate_stage_cleanup_boundary(
        run_dir,
        journal.token,
        journal_path,
        allow_staged_entries=True,
        allow_temporary_run=True,
        expected_run_identity=journal.run_identity,
        expected_stage_identity=journal.stage_identity,
        expected_creation_identity=journal.creation_identity,
    )
    _validate_staged_project_state(journal, journal_path)
    if not run_dir.is_dir():
        return
    run_entries = {entry.name for entry in run_dir.iterdir()}
    run_entries.discard(_STAGE_MARKER)
    scratch_name = f".scratch-{journal.token}"
    allowed_entries = {scratch_name}
    project = journal.stage_project
    if project.exists() or project.is_symlink():
        allowed_entries.add(project.name)
    unexpected = sorted(run_entries - allowed_entries)
    if unexpected:
        raise ValueError(
            f"Refusing to discard the staged run directory {run_dir}: it holds "
            f"unexpected content ({', '.join(unexpected)}); the journal at "
            f"{journal_path} is preserved."
        )
    if scratch_name in run_entries:
        _validate_staged_scratch_root(run_dir, journal, journal_path, scratch_name)


def _validate_discarding_state(journal: PromotionJournal, journal_path: Path) -> None:
    """Refuse a discard journal whose recipient or retained state is unexpected."""
    if journal.retained.exists() or journal.retained.is_symlink():
        raise ValueError(
            "Refusing to finish the staged-project discard: the retained directory "
            f"{journal.retained} exists, but the journal at {journal_path} records "
            "that the prior-recipient cleanup completed."
        )
    current_identity = _stable_identity(journal.recipient)
    if current_identity != journal.discard_identity:
        raise ValueError(
            "Refusing to finish the staged-project discard: "
            f"{journal.recipient} is not the exact recipient state recorded when "
            f"the discard began in {journal_path}."
        )
    if (
        journal.recipient.exists() or journal.recipient.is_symlink()
    ) and _published_marker_matches(journal.recipient, journal.token) is False:
        raise ValueError(
            "Refusing to finish the staged-project discard: "
            f"{journal.recipient} carries a different published ownership marker "
            f"from the one recorded in {journal_path}."
        )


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


def _input_path_traversal(
    input_path: Path,
    promotion_targets: list[tuple[Path, str]],
    *,
    reserved_names: tuple[str, ...] = (),
    creation_prefix: str = "",
    promotion_parent: Path | None = None,
) -> str | None:
    """Return the promotion path label an input's raw component walk hits.

    The walk keeps the original components, descends through directory links
    and checks every literal and resolved prefix before lexical normalization,
    so a `recipient/..` or `via -> recipient/..` hop is not hidden. A repeated
    link is a loop only when the same remaining path is walked again; the same
    link reached with a different remainder is followed, so a chain that
    traverses a promotion path after reusing a directory link is still refused.
    ``reserved_names`` matches exact writer-produced names and
    ``creation_prefix`` matches a token-named creation root (optionally its
    ``.new`` spelling), but only directly inside ``promotion_parent``, so a
    creation root is refused before its token is read from the journal without
    reserving an unrelated ancestor with the same basename. A walk that cannot
    complete fails closed.
    """

    def _same_parent(parent: Path) -> bool:
        if promotion_parent is None:
            return True
        try:
            return parent.resolve() == promotion_parent.resolve()
        except OSError:
            return False

    def _reserved_name(name: str, parent: Path) -> bool:
        if not _same_parent(parent):
            return False
        if name in reserved_names:
            return True
        if not creation_prefix or not name.startswith(creation_prefix):
            return False
        token = name[len(creation_prefix) :]
        if token.endswith(".new"):
            token = token[: -len(".new")]
        return len(token) == 32 and all(
            character in "0123456789abcdef" for character in token
        )

    if not input_path.is_absolute():
        input_path = Path.cwd() / input_path
    current = Path(input_path.anchor)
    pending = list(input_path.parts[1:])
    visited: set[tuple[tuple[int, int], tuple[str, ...]]] = set()
    linked = 0
    while pending:
        part = pending.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            current = current.parent
            continue
        next_path = current / part
        if _reserved_name(next_path.name, next_path.parent):
            return "promotion-owned path"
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
        state = (identity, tuple(pending))
        if state in visited:
            raise ValueError(
                f"the input path link chain loops at {next_path}; refusing to "
                "trust an unverified path"
            )
        if linked > 64:
            raise ValueError(
                "the input path link chain exceeds 64 symbolic links at "
                f"{next_path}; refusing to trust an unverified path"
            )
        visited.add(state)
        try:
            raw_target = os.readlink(next_path)
        except OSError as exc:
            raise ValueError(
                f"the input path link at {next_path} could not be read: {exc}"
            ) from exc
        target = Path(raw_target)
        if not target.is_absolute():
            target = next_path.parent / target
        if not target.parts:
            raise ValueError(f"the input path link at {next_path} has an empty target")
        prefix = Path(target.parts[0])
        for target_part in target.parts[1:]:
            prefix = prefix / target_part
            if _reserved_name(prefix.name, prefix.parent):
                return "promotion-owned path"
            hit = _prefix_hits_promotion(prefix, promotion_targets)
            if hit is not None:
                return hit
        current = Path(target.parts[0])
        pending = list(target.parts[1:]) + pending
    return None
