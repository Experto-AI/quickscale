"""Recovery of a journal-recorded iterate recipient promotion.

A promotion journal records the owned paths, identities, token and whether the
previous recipient held any entry. This module resolves an interrupted run from
that record: it restores the retained previous recipient before the commit
point, finishes a partial retained cleanup after it, or clears a stale journal
from a fresh interruption. The staging directory is the only place a discarded
staged project is removed from, and only after the journal-recorded staged
project and its identity are verified. The retained ownership marker stays in
place until a restore rename succeeds and the restored identity is verified.
"""

from .model import (
    WebsiteMigrationReport,
    _append_completed_step,
    _remove_path,
)
from .promotion_filesystem import (
    _PUBLISHED_MARKER,
    _RETAINED_MARKER,
    _STAGE_MARKER,
    _owner_marker_matches,
    _remove_owned_tree,
    _remove_recipient_entry,
    _remove_retained_copy,
    _remove_retained_marker,
    _retained_marker_matches,
    _rename_path,
    _stable_identity,
    _verify_recipient_publication,
)
from .promotion_journal import (
    PromotionJournal,
    _read_promotion_journal,
    _write_promotion_journal,
)
from .promotion_staging import (
    _remove_staged_project,
    _validate_staged_project,
)
from .promotion_validation import (
    _validate_discarding_state,
    _validate_initializing_state,
    _validate_stage_cleanup_boundary,
    _validate_stage_initialization,
)
from .recipient_promotion import (
    _classify_promotion_state,
    _iterate_promotion_journal,
    _iterate_retained_dir,
    _iterate_stage_dir,
)
from pathlib import Path


def _clear_restored_marker(journal: PromotionJournal, journal_path: Path) -> None:
    """Remove a leftover retained marker from a restored previous recipient."""
    marker_state = _retained_marker_matches(journal.recipient, journal.token)
    if marker_state is False:
        raise ValueError(
            f"Refusing to clear the promotion journal at {journal_path}: "
            f"{journal.recipient} carries a different retained ownership marker; "
            "the journal is preserved."
        )
    if marker_state is not True:
        return
    try:
        _remove_retained_marker(journal.recipient)
    except OSError as exc:
        raise ValueError(
            "The previous recipient was restored, but its retained ownership "
            f"marker could not be removed: {exc}. The promotion journal at "
            f"{journal_path} is preserved; retry to finish."
        ) from exc


def _proven_marker_only_recipient(recipient: Path) -> bool:
    """Return whether a marker-only recipient is a journal-proven restore state."""
    if {entry.name for entry in recipient.iterdir()} != {_RETAINED_MARKER}:
        return False
    journal_path = _iterate_promotion_journal(recipient)
    if journal_path.is_symlink() or not journal_path.is_file():
        return False
    try:
        journal = _read_promotion_journal(
            journal_path,
            recipient=recipient,
            retained_dir=_iterate_retained_dir(recipient),
            stage_dir=_iterate_stage_dir(recipient),
        )
    except ValueError:
        return False
    if not journal.recipient_was_empty:
        return False
    if _stable_identity(recipient) != journal.recipient_identity:
        return False
    return _retained_marker_matches(recipient, journal.token) is True


def _restore_retained_recipient(journal: PromotionJournal, journal_path: Path) -> None:
    """Restore the retained previous recipient, clearing its marker last."""
    recipient = journal.recipient
    retained = journal.retained
    previous_identity = journal.recipient_identity
    if previous_identity is None:
        raise ValueError(
            "Refusing to restore a previous recipient the promotion journal never "
            f"recorded; the journal at {journal_path} is preserved."
        )
    try:
        _rename_path(retained, recipient)
    except (OSError, ValueError) as exc:
        raise ValueError(
            "The previous recipient could not be restored from the retained "
            f"directory {retained}, and its ownership marker is preserved: {exc}. "
            f"The promotion journal at {journal_path} is kept for the next retry."
        ) from exc
    if _stable_identity(recipient) != previous_identity:
        raise ValueError(
            "The previous recipient could not be restored: "
            f"{recipient} does not match the identity recorded in {journal_path}; "
            "the promotion journal is preserved. Inspect both before retrying."
        )
    marker_state = _retained_marker_matches(recipient, journal.token)
    if marker_state is False:
        raise ValueError(
            "The previous recipient could not be restored: the retained directory "
            "carries a different ownership marker from the one recorded in "
            f"{journal_path}; the promotion journal is preserved."
        )
    if marker_state is True:
        try:
            _remove_retained_marker(recipient)
        except OSError as exc:
            raise ValueError(
                "The previous recipient was restored, but its retained ownership "
                f"marker could not be removed: {exc}. The promotion journal at "
                f"{journal_path} is preserved; retry to finish."
            ) from exc


def _discard_temporary_stage(
    temporary_stage: Path,
    token: str,
    journal_path: Path,
    *,
    expected_run_identity: tuple[int, int] | None = None,
) -> None:
    """Remove the validated token-named staging creation directory.

    The journal-recorded run identity is applied to the temporary run spelling
    before its marker-last deletion, so a replacement is preserved with the
    journal instead of being treated as this tool's tree.
    """
    for run_name in ("run", f".run-{token}"):
        run = temporary_stage / run_name
        if not (run.exists() or run.is_symlink()):
            continue
        if (
            expected_run_identity is not None
            and _stable_identity(run) != expected_run_identity
        ):
            raise ValueError(
                "Refusing to discard the staging creation directory's run "
                f"directory {run}: it no longer matches the run identity recorded "
                f"in {journal_path}; the journal is preserved."
            )
        if _owner_marker_matches(run, _STAGE_MARKER, token) is True:
            identity = expected_run_identity
            if identity is None:
                identity = _stable_identity(run)
            if identity is None:
                raise ValueError(
                    "Refusing to discard the staging creation directory's run "
                    f"directory: {run} has no identity; the journal at "
                    f"{journal_path} is preserved."
                )
            _remove_owned_tree(
                run,
                marker_name=_STAGE_MARKER,
                token=token,
                expected_identity=identity,
                label="staged run directory",
            )
        else:
            for entry in list(run.iterdir()):
                entry.unlink()
            run.rmdir()
    temporary_stage.rmdir()


def _record_creation_run_identity(
    journal: PromotionJournal,
    journal_path: Path,
    creation_paths: list[Path],
) -> tuple[int, int] | None:
    """Record the creation-root run identity before its marker-last deletion.

    An interruption after the marker is unlinked but before the directory is
    removed leaves an empty ``run`` that only the recorded identity can prove.
    The identity is journaled before deletion so a retry resumes the deletion
    instead of refusing its own partial cleanup.
    """
    if journal.run_identity is not None:
        return journal.run_identity
    for creation_path in creation_paths:
        for run_name in ("run", f".run-{journal.token}"):
            run = creation_path / run_name
            if not (run.exists() or run.is_symlink()):
                continue
            if run.is_symlink() or not run.is_dir():
                continue
            marker_state = _owner_marker_matches(run, _STAGE_MARKER, journal.token)
            if marker_state is not True and not run_name.startswith(".run-"):
                # An empty markerless ``run`` is not writer-produced; validation
                # has already refused it as a replacement.
                continue
            identity = _stable_identity(run)
            if identity is None:
                raise ValueError(
                    "Refusing to discard the staging creation directory's run "
                    f"directory {run}: it has no usable identity."
                )
            _write_promotion_journal(
                journal_path,
                recipient=journal.recipient,
                project_dir=journal.stage_project,
                retained_dir=journal.retained,
                recipient_identity=journal.recipient_identity,
                recipient_was_empty=journal.recipient_was_empty,
                staged_identity=journal.staged_identity,
                run_identity=identity,
                stage_identity=journal.stage_identity,
                scratch_identity=journal.scratch_identity,
                creation_identity=journal.creation_identity,
                token=journal.token,
                phase=journal.phase,
            )
            return identity
    return None


def _discard_creation_paths(
    journal: PromotionJournal, journal_path: Path, outer_stage_dir: Path
) -> None:
    """Discard whichever token-named creation path a stage interruption left."""
    parent = outer_stage_dir.parent
    creation_paths = [
        path
        for path in (
            parent / f".{outer_stage_dir.name}.init-{journal.token}.new",
            parent / f".{outer_stage_dir.name}.init-{journal.token}",
        )
        if path.exists() or path.is_symlink()
    ]
    run_identity = _record_creation_run_identity(journal, journal_path, creation_paths)
    for creation_path in creation_paths:
        _discard_temporary_stage(
            creation_path,
            journal.token,
            journal_path,
            expected_run_identity=run_identity,
        )


def _record_recovery_identities(
    journal: PromotionJournal,
    journal_path: Path,
    run_dir: Path,
    outer_stage_dir: Path,
    creation_dir: Path,
) -> None:
    """Record the run, outer-stage and creation identities before deletion."""
    run_identity = journal.run_identity
    if run_identity is None and (run_dir.exists() or run_dir.is_symlink()):
        run_identity = _stable_identity(run_dir)
        if run_identity is None:
            raise ValueError(
                "Refusing to discard the journaled staged run directory: "
                f"{run_dir} has no usable identity."
            )
    stage_identity = journal.stage_identity
    if stage_identity is None and (
        outer_stage_dir.exists() or outer_stage_dir.is_symlink()
    ):
        stage_identity = _stable_identity(outer_stage_dir)
        if stage_identity is None:
            raise ValueError(
                "Refusing to discard the journaled staged project: "
                f"{outer_stage_dir} has no usable identity."
            )
    creation_identity = journal.creation_identity
    if (
        creation_identity is None
        and creation_dir.exists()
        and any(creation_dir.iterdir())
    ):
        creation_identity = _stable_identity(creation_dir)
        if creation_identity is None:
            raise ValueError(
                "Refusing to discard the staging creation directory: "
                f"{creation_dir} has no usable identity."
            )
    if (
        run_identity == journal.run_identity
        and stage_identity == journal.stage_identity
        and creation_identity == journal.creation_identity
    ):
        return
    _write_promotion_journal(
        journal_path,
        recipient=journal.recipient,
        project_dir=journal.stage_project,
        retained_dir=journal.retained,
        recipient_identity=journal.recipient_identity,
        recipient_was_empty=journal.recipient_was_empty,
        staged_identity=journal.staged_identity,
        run_identity=run_identity,
        stage_identity=stage_identity,
        scratch_identity=journal.scratch_identity,
        creation_identity=creation_identity,
        token=journal.token,
        phase=journal.phase,
    )


def _recover_stage_initialization(
    report: WebsiteMigrationReport,
    journal: PromotionJournal,
    journal_path: Path,
) -> None:
    """Discard a journaled stage that had not reached the prepared phase."""
    _validate_initializing_state(journal, journal_path)
    _validate_stage_initialization(journal, journal_path)
    run_dir = journal.stage_project.parent
    outer_stage_dir = run_dir.parent
    creation_dir = (
        outer_stage_dir.parent / f".{outer_stage_dir.name}.init-{journal.token}"
    )
    _record_recovery_identities(
        journal, journal_path, run_dir, outer_stage_dir, creation_dir
    )
    scratch_root = run_dir / f".scratch-{journal.token}"
    if scratch_root.exists() or scratch_root.is_symlink():
        scratch_identity = _stable_identity(scratch_root)
        if scratch_identity is None:
            raise ValueError(
                "Refusing to discard the staged apply scratch root: "
                f"{scratch_root} has no usable identity."
            )
        marker_state = _owner_marker_matches(scratch_root, _STAGE_MARKER, journal.token)
        if marker_state is True:
            _remove_owned_tree(
                scratch_root,
                marker_name=_STAGE_MARKER,
                token=journal.token,
                expected_identity=scratch_identity,
                label="staged apply scratch root",
            )
        else:
            for entry in list(scratch_root.iterdir()):
                _remove_path(entry)
            scratch_root.rmdir()
    _discard_creation_paths(journal, journal_path, outer_stage_dir)
    temporary_run = outer_stage_dir / f".run-{journal.token}"
    if temporary_run.exists() or temporary_run.is_symlink():
        if (
            journal.run_identity is not None
            and _stable_identity(temporary_run) != journal.run_identity
        ):
            raise ValueError(
                "Refusing to discard the staged run directory's temporary "
                f"spelling {temporary_run}: it no longer matches the run identity "
                f"recorded in {journal_path}; the journal is preserved."
            )
        _remove_path(temporary_run)
    if run_dir.exists() or run_dir.is_symlink():
        identity = _stable_identity(run_dir)
        if identity is None:
            raise ValueError(
                "Refusing to discard the journaled staged run directory: "
                f"{run_dir} changed while it was being removed."
            )
        _remove_owned_tree(
            run_dir,
            marker_name=_STAGE_MARKER,
            token=journal.token,
            expected_identity=identity,
            label="staged run directory",
        )
    if outer_stage_dir.exists() or outer_stage_dir.is_symlink():
        try:
            outer_stage_dir.rmdir()
        except OSError as exc:
            raise ValueError(
                "Refusing to discard the journaled staged project: "
                f"{outer_stage_dir} could not be removed as an empty directory: "
                f"{exc}; the journal is preserved."
            ) from exc
    _remove_path(journal_path)
    _append_completed_step(
        report,
        step="recover-stage-initialization",
        detail=(
            "Discarded the journaled staged project before it reached the "
            "prepared phase; the recipient was not touched."
        ),
    )


def _recover_interrupted_promotion(
    report: WebsiteMigrationReport, *, recipient: Path
) -> None:
    """Resolve a journal-recorded promotion left by an interrupted run."""
    journal_path = _iterate_promotion_journal(recipient)
    if not journal_path.exists() and not journal_path.is_symlink():
        return
    journal = _read_promotion_journal(
        journal_path,
        recipient=recipient,
        retained_dir=_iterate_retained_dir(recipient),
        stage_dir=_iterate_stage_dir(recipient),
    )
    if journal.phase in {"initializing", "applying"}:
        _recover_stage_initialization(report, journal, journal_path)
        return
    if journal.phase == "discarding":
        _validate_discarding_state(journal, journal_path)
        _validate_stage_cleanup_boundary(
            journal.stage_project.parent,
            journal.token,
            journal_path,
            allow_staged_entries=True,
            expected_run_identity=journal.run_identity,
            expected_stage_identity=journal.stage_identity,
        )
        if journal.staged_identity is None:
            raise ValueError(
                f"Refusing a discard journal without a staged project: {journal_path}"
            )
        _validate_staged_project(
            journal.stage_project,
            journal.staged_identity,
            journal.token,
            journal_path,
        )
        _remove_staged_project(journal, journal_path)
        _remove_path(journal_path)
        _append_completed_step(
            report,
            step="recover-interrupted-promotion",
            detail=(
                "Finished the journaled staged-project discard; the recipient and "
                "the retained prior-recipient cleanup remain as recorded."
            ),
        )
        return
    state = _classify_promotion_state(journal)
    if state.kind in {"inconsistent", "incomplete"}:
        raise ValueError(state.detail)
    if journal.staged_identity is None:
        raise ValueError(
            f"Refusing a promotion journal without a staged project: {journal_path}"
        )
    _validate_staged_project(
        journal.stage_project,
        journal.staged_identity,
        journal.token,
        journal_path,
    )
    if state.kind in {"restore", "stale", "restored"}:
        _validate_stage_cleanup_boundary(
            journal.stage_project.parent,
            journal.token,
            journal_path,
            allow_staged_entries=True,
            expected_run_identity=journal.run_identity,
            expected_stage_identity=journal.stage_identity,
        )
    if state.kind == "restore":
        _restore_retained_recipient(journal, journal_path)
    elif state.kind == "cleanup":
        _validate_stage_cleanup_boundary(
            journal.stage_project.parent,
            journal.token,
            journal_path,
            allow_staged_entries=False,
            expected_run_identity=journal.run_identity,
            expected_stage_identity=journal.stage_identity,
        )
        if journal.recipient_identity is None:
            raise ValueError(
                "Refusing to clean up the retained previous recipient: the "
                "promotion journal records no previous recipient identity."
            )
        _write_promotion_journal(
            journal_path,
            recipient=recipient,
            project_dir=journal.stage_project,
            retained_dir=journal.retained,
            recipient_identity=journal.recipient_identity,
            recipient_was_empty=journal.recipient_was_empty,
            staged_identity=journal.staged_identity,
            run_identity=journal.run_identity,
            stage_identity=journal.stage_identity,
            scratch_identity=journal.scratch_identity,
            token=journal.token,
            phase="published",
        )
        _verify_recipient_publication(
            recipient,
            journal.staged_identity,
            journal.token,
        )
        _remove_retained_copy(
            journal.retained,
            journal.token,
            journal.recipient_identity,
        )
        _remove_recipient_entry(
            recipient,
            journal.staged_identity,
            _PUBLISHED_MARKER,
            directory=False,
        )
    elif state.kind == "completed":
        _validate_stage_cleanup_boundary(
            journal.stage_project.parent,
            journal.token,
            journal_path,
            allow_staged_entries=False,
            expected_run_identity=journal.run_identity,
            expected_stage_identity=journal.stage_identity,
        )
        _remove_recipient_entry(
            recipient,
            journal.staged_identity,
            _PUBLISHED_MARKER,
            directory=False,
        )
    elif state.kind in {"stale", "restored"}:
        _clear_restored_marker(journal, journal_path)
    _validate_stage_cleanup_boundary(
        journal.stage_project.parent,
        journal.token,
        journal_path,
        allow_staged_entries=state.kind
        in {"restore", "stale", "restored", "fresh-stale"},
        expected_run_identity=journal.run_identity,
        expected_stage_identity=journal.stage_identity,
    )
    _write_promotion_journal(
        journal_path,
        recipient=recipient,
        project_dir=journal.stage_project,
        retained_dir=journal.retained,
        recipient_identity=journal.recipient_identity,
        recipient_was_empty=journal.recipient_was_empty,
        staged_identity=journal.staged_identity,
        run_identity=journal.run_identity,
        stage_identity=journal.stage_identity,
        scratch_identity=journal.scratch_identity,
        token=journal.token,
        phase="discarding",
        discard_identity=_stable_identity(recipient),
    )
    _remove_staged_project(journal, journal_path)
    _remove_path(journal_path)
    _append_completed_step(
        report, step="recover-interrupted-promotion", detail=state.detail
    )
