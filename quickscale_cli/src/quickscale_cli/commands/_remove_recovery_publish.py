"""Publication of precomputed outputs for ``quickscale remove`` recovery.

Implementation detail of :mod:`quickscale_cli.commands._remove_recovery`.
Relocation support, resumable publication and the precompute orchestration
live beside the lifecycle surface in their own module, so the hub module
stays below the source-size gate.
"""

from __future__ import annotations

import os
import secrets
import shutil
from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from quickscale_cli.commands import _remove_recovery_digest as _digest
from quickscale_cli.commands import _remove_recovery_record as _record
from quickscale_cli.commands import _remove_recovery_store as _store
from quickscale_cli.commands._remove_recovery_record import (
    _ABSENT,
    PREIMAGE_DIRECTORY,
    PUBLICATION_DIRECTORY,
    PUBLICATION_STATES,
    RemovalPreimage,
    RemovalRecord,
    RemovalRecoveryError,
)
from quickscale_core.generator.analytics_assets import (
    READER_MANAGED_RELATIVE_PATHS,
    READER_OVERRIDES_RELATIVE_PATH,
)

_PRECOMPUTE_HEAVY_NAMES = frozenset(
    {
        ".git",
        ".venv",
        "__pycache__",
        "node_modules",
        "htmlcov",
        ".pytest_cache",
        "static",
        "media",
        "dist",
        "build",
        "frontend",
    }
)


def relocate_internal_symlinks(copy_root: Path, project_root: Path) -> None:
    """Point every internal symlink at the copy's own referent.

    A project can link ``.env`` to a project-local ``.env.local`` with an
    absolute or parent-relative target.  Leaving that link in the copy would
    let the renderer write through it into the live checkout; resolving the
    live link and pointing the copy at the copied referent keeps every write
    inside the copy.
    """
    resolved_root = Path(project_root).resolve()
    for entry in sorted(copy_root.rglob("*")):
        if not entry.is_symlink():
            continue
        relative_entry = entry.relative_to(copy_root)
        live_entry = resolved_root / relative_entry
        try:
            resolved_live = live_entry.resolve()
            relative = resolved_live.relative_to(resolved_root)
        except OSError, ValueError:
            continue
        copy_target = copy_root / relative
        # An omitted referent (build output, the recovery store) becomes a
        # dangling link inside the copy: a writer fails there instead of
        # reaching the live checkout, and untouched links do not block removal.
        entry.unlink()
        os.symlink(os.path.relpath(copy_target, entry.parent), entry)


def _project_relative_referent(link: Path, root: Path) -> str | None:
    """Return a symlink's referent as a root-relative path, when inside it."""
    try:
        resolved = link.resolve(strict=True)
    except OSError:
        return None
    try:
        return resolved.relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return None


def _precompute_ignore(project_path: Path) -> Callable[[str, list[str]], set[str]]:
    """Ignore build output and store debris, but keep applied state and wheels."""
    state_root = (Path(project_path) / ".quickscale").resolve()

    def ignore(directory: str, names: list[str]) -> set[str]:
        base = Path(directory)
        ignored = {name for name in names if name in _PRECOMPUTE_HEAVY_NAMES}
        try:
            is_state_root = base.resolve() == state_root
        except OSError:
            is_state_root = False
        if is_state_root:
            # Keep only applied state; every other child is transient recovery
            # data, a local backup cache or a lock.
            ignored.update(
                name for name in names if name not in {"state.yml", "config.yml"}
            )
        return ignored

    return ignore


def set_publication(
    project_path: Path,
    record: RemovalRecord,
    publication: str | None,
) -> RemovalRecord:
    """Record one publication sub-state without changing the phase."""
    if publication is not None and publication not in PUBLICATION_STATES:
        raise RemovalRecoveryError(
            f"Unsupported removal publication state: {publication!r}"
        )
    return _record._save(project_path, replace(record, publication=publication))


def set_publication_paths(
    project_path: Path,
    record: RemovalRecord,
    *,
    publication_path: str | None,
    staged_directory: str | None,
    discarded_directory: str | None,
) -> RemovalRecord:
    """Record the live path and the store paths of an in-flight directory swap."""
    return _record._save(
        project_path,
        replace(
            record,
            publication_path=publication_path,
            staged_directory=staged_directory,
            discarded_directory=discarded_directory,
        ),
    )


def publish_file(
    project_path: Path,
    record: RemovalRecord,
    relative: str,
    source: Path,
) -> RemovalRecord:
    """Record and atomically publish one file or symbolic link."""
    token = _digest.digest_path(source)
    record = _record.record_output(project_path, record, relative, token)
    live = Path(project_path) / relative
    live.parent.mkdir(parents=True, exist_ok=True)
    publication_root = Path(project_path) / PUBLICATION_DIRECTORY
    publication_root.mkdir(parents=True, exist_ok=True)
    temp = publication_root / f"{secrets.token_hex(8)}-file"
    try:
        _store._copy_preimage(source, temp)
        os.replace(temp, live)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    if _digest.digest_path(live) != token:
        raise RemovalRecoveryError(
            f"The published file {live} does not match the recorded digest."
        )
    return record


def publish_absent(
    project_path: Path,
    record: RemovalRecord,
    relative: str,
) -> RemovalRecord:
    """Record the intended absence and remove the live path atomically.

    A directory is renamed into the store before removal, so a hard kill never
    leaves a half-deleted managed directory at the live path.
    """
    record = _record.record_output(project_path, record, relative, _ABSENT)
    live = Path(project_path) / relative
    if not os.path.lexists(live):
        return record
    if _store._is_real_directory(live):
        publication_root = Path(project_path) / PUBLICATION_DIRECTORY
        publication_root.mkdir(parents=True, exist_ok=True)
        discarded = publication_root / f"{secrets.token_hex(8)}-discarded"
        try:
            os.replace(live, discarded)
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to remove the managed directory {live}: {error}"
            ) from error
        try:
            _store._remove_owned_entry(discarded)
        except RemovalRecoveryError:
            # The store cleanup retries it; the live path is already absent.
            pass
        return record
    _store._remove_owned_entry(live)
    return record


def _swap_directory(
    project_path: Path,
    record: RemovalRecord,
    relative: str,
    staged: Path,
    discarded: Path,
    final_digest: str,
) -> RemovalRecord:
    """Record and complete a directory swap from a verified staged tree."""
    record = _record.record_output(project_path, record, relative, final_digest)
    record = set_publication_paths(
        project_path,
        record,
        publication_path=relative,
        staged_directory=staged.relative_to(project_path).as_posix(),
        discarded_directory=discarded.relative_to(project_path).as_posix(),
    )
    record = set_publication(project_path, record, "staging")
    live = Path(project_path) / relative
    try:
        live.parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(live):
            os.replace(live, discarded)
        record = set_publication(project_path, record, "swapped")
        os.replace(staged, live)
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to publish the managed directory {live}: {error}"
        ) from error
    record = set_publication(project_path, record, "published")
    if os.path.lexists(discarded):
        try:
            _store._remove_owned_entry(discarded)
        except RemovalRecoveryError:
            pass
    return _finish_publication(project_path, record)


def publish_directory(
    project_path: Path,
    record: RemovalRecord,
    relative: str,
    source: Path,
) -> RemovalRecord:
    """Publish a staged directory through a recorded, resumable swap."""
    final_digest = _digest.digest_path(source)
    if final_digest == _ABSENT:
        raise RemovalRecoveryError(
            f"The staged managed directory for {relative!r} is missing."
        )
    publication_root = Path(project_path) / PUBLICATION_DIRECTORY
    publication_root.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(8)
    staged = publication_root / f"{token}-staged"
    discarded = publication_root / f"{token}-discarded"
    try:
        shutil.copytree(source, staged, symlinks=True)
    except (OSError, shutil.Error) as error:
        raise RemovalRecoveryError(
            f"Failed to stage the managed directory {relative!r}: {error}"
        ) from error
    if _digest.digest_path(staged) != final_digest:
        raise RemovalRecoveryError(
            f"The staged managed directory {staged} does not match its digest."
        )
    return _swap_directory(
        project_path, record, relative, staged, discarded, final_digest
    )


def _finish_publication(
    project_path: Path,
    record: RemovalRecord,
) -> RemovalRecord:
    """Clear a completed directory swap from the record."""
    record = replace(
        record,
        publication_path=None,
        staged_directory=None,
        discarded_directory=None,
    )
    return _record._save(project_path, replace(record, publication=None))


def complete_pending_publication(
    project_path: Path,
    record: RemovalRecord,
) -> RemovalRecord:
    """Finish or discard a directory swap recorded before an interruption."""
    if (
        record.publication_path is None
        and record.staged_directory is None
        and record.discarded_directory is None
    ):
        return record
    if (
        record.publication_path is None
        or record.staged_directory is None
        or record.discarded_directory is None
    ):
        raise RemovalRecoveryError(
            "The removal record carries an incomplete publication state."
        )
    live = Path(project_path) / record.publication_path
    staged = Path(project_path) / record.staged_directory
    discarded = Path(project_path) / record.discarded_directory
    outputs = record.outputs.get(record.publication_path, ())
    expected_absent = outputs == (_ABSENT,)
    live_exists = os.path.lexists(live)
    staged_exists = os.path.lexists(staged)
    discarded_exists = os.path.lexists(discarded)
    if staged_exists:
        live.parent.mkdir(parents=True, exist_ok=True)
        if live_exists:
            if discarded_exists:
                raise RemovalRecoveryError(
                    "The interrupted managed-directory swap has both its live "
                    "path and a discarded tree; reconcile them manually."
                )
            live_digest = _digest.digest_path(live)
            allowed = set(outputs) | {
                preimage.digest
                for preimage in record.preimages
                if preimage.path == record.publication_path
            }
            if live_digest not in allowed:
                raise RemovalRecoveryError(
                    f"The interrupted managed-directory swap found unrecorded "
                    f"bytes at {record.publication_path!r}; no tree was moved."
                )
            os.replace(live, discarded)
        os.replace(staged, live)
        live_exists = True
    if not live_exists and not expected_absent:
        raise RemovalRecoveryError(
            f"The interrupted managed-directory publication for "
            f"{record.publication_path!r} lost both its live and staged trees."
        )
    if discarded_exists:
        _store._remove_owned_entry(discarded)
    if outputs and _digest.digest_path(live) not in outputs:
        raise RemovalRecoveryError(
            f"The published managed directory {record.publication_path!r} does "
            "not match its recorded digest."
        )
    return _finish_publication(project_path, record)


def add_preimage(
    project_path: Path,
    record: RemovalRecord,
    relative: str,
    *,
    label_prefix: str = "linked",
) -> RemovalRecord:
    """Record and stage one additional path discovered at publication time.

    A target can be an internal symlink whose referent is not in the static
    target list; publishing the referent needs its own preimage so compensation
    and the classifier can prove its bytes.
    """
    relative = _record._safe_relative(relative)
    if any(preimage.path == relative for preimage in record.preimages):
        return record
    live = Path(project_path) / relative
    token = _digest.digest_path(live)
    label = f"{label_prefix}-{secrets.token_hex(4)}"
    while any(preimage.label == label for preimage in record.preimages):
        label = f"{label_prefix}-{secrets.token_hex(4)}"
    preimage = RemovalPreimage(
        label=label,
        path=relative,
        kind="copy",
        existed=token != _ABSENT,
        is_dir=_store._is_real_directory(live),
        digest=token,
    )
    if preimage.existed:
        staged = Path(project_path) / PREIMAGE_DIRECTORY / preimage.label
        staged.parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(staged):
            _store._remove_owned_entry(staged)
        try:
            _store._copy_preimage(live, staged)
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to stage the linked preimage {live}: {error}"
            ) from error
        if _digest.digest_path(staged) != token:
            raise RemovalRecoveryError(
                f"The staged linked preimage {staged} does not match its digest."
            )
    return _record._save(
        project_path,
        replace(record, preimages=(*record.preimages, preimage)),
    )


def _validate_target_symlinks(
    project_path: Path,
    targets: Sequence[tuple[str, str, str]],
) -> None:
    """Refuse a target symlink whose referent is outside the project."""
    root = Path(project_path).resolve()
    for _label, relative, _kind in targets:
        live = Path(project_path) / relative
        if not live.is_symlink():
            continue
        try:
            referent = live.resolve()
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to resolve the removal target {live}: {error}"
            ) from error
        try:
            referent.relative_to(root)
        except ValueError as error:
            raise RemovalRecoveryError(
                f"The removal target {relative!r} is a symlink to {referent}, "
                "which is outside the project. Point it inside the project or "
                "replace it with a regular file before removal."
            ) from error


def _seed_analytics_inputs(copy_root: Path, project_root: Path) -> None:
    """Seed live analytics inputs the heavy frontend exclusion omits.

    Regeneration in the copy is refusal-safe for the managed analytics
    pair and shim: absent inputs would be created at candidate bytes and
    then published over live custom files (and the user-owned overrides
    file would be recreated over operator content). Seeding the live
    regular files lets the copy render see the same bytes a direct
    regeneration would refuse, so publication leaves them untouched.
    """
    for relative in (*READER_MANAGED_RELATIVE_PATHS, READER_OVERRIDES_RELATIVE_PATH):
        live = Path(project_root) / relative
        staged = Path(copy_root) / relative
        if live.is_symlink():
            # Preserve the link and its project-local referent so the copy
            # renders through the same custom bytes; relocation afterwards
            # repoints internal links at the copy's own referent.
            try:
                referent = live.resolve(strict=False)
                referent_relative = referent.relative_to(Path(project_root).resolve())
            except OSError, ValueError:
                continue
            copy_referent = Path(copy_root) / referent_relative
            if referent.is_file() and not copy_referent.exists():
                copy_referent.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(referent, copy_referent)
            staged.parent.mkdir(parents=True, exist_ok=True)
            if not os.path.lexists(staged):
                os.symlink(os.readlink(live), staged)
        elif live.is_file():
            staged.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(live, staged)


def precompute_and_publish(
    project_path: Path,
    record: RemovalRecord,
    targets: Sequence[tuple[str, str, str]],
    *,
    apply: Callable[[Path], None],
) -> RemovalRecord:
    """Render/rewrite on an isolated copy, then record and publish the result.

    The copy carries applied state, the package and the embedded modules but
    not VCS data, build output or the recovery store.  Every target digest is
    recorded before any live replacement, so a fresh invocation can recognize
    the transaction's own output at each publication boundary.
    """
    _validate_target_symlinks(project_path, targets)
    with TemporaryDirectory(prefix="quickscale-remove-precompute-") as temp_dir:
        copy = Path(temp_dir) / "project"
        try:
            shutil.copytree(
                project_path,
                copy,
                ignore=_precompute_ignore(project_path),
                symlinks=True,
            )
        except (OSError, shutil.Error) as error:
            raise RemovalRecoveryError(
                f"Failed to prepare the removal precomputation copy: {error}"
            ) from error
        _seed_analytics_inputs(copy, project_path)
        relocate_internal_symlinks(copy, project_path)
        apply(copy)
        planned = [
            (relative, _digest.digest_path(copy / relative))
            for _label, relative, _kind in targets
        ]
        for relative, token in planned:
            record = _record.record_output(project_path, record, relative, token)
        for relative, token in planned:
            source = copy / relative
            live = Path(project_path) / relative
            if source.is_symlink() and live.is_symlink():
                live_referent = _project_relative_referent(live, project_path)
                copy_referent_relative = _project_relative_referent(source, copy)
                if copy_referent_relative is not None and (
                    live_referent is None or live_referent == copy_referent_relative
                ):
                    # A dangling live link (live_referent is None) whose
                    # referent the isolated render created publishes that
                    # referent below, so success never strands a managed
                    # file behind a link to an absent reader.
                    # The renderer writes through the copied link; publish a
                    # changed referent, but keep the live link text intact.
                    live_referent = live_referent or copy_referent_relative
                    copy_referent = copy / live_referent
                    live_referent_path = Path(project_path) / live_referent
                    if _digest.digest_path(copy_referent) != _digest.digest_path(
                        live_referent_path
                    ):
                        record = add_preimage(project_path, record, live_referent)
                        record = _record.record_output(
                            project_path,
                            record,
                            live_referent,
                            _digest.digest_path(copy_referent),
                        )
                        token = _digest.digest_path(copy_referent)
                        if token == _ABSENT:
                            record = publish_absent(project_path, record, live_referent)
                        elif _store._is_real_directory(copy_referent):
                            record = publish_directory(
                                project_path,
                                record,
                                live_referent,
                                copy_referent,
                            )
                        else:
                            record = publish_file(
                                project_path,
                                record,
                                live_referent,
                                copy_referent,
                            )
                    record = _record.record_output(
                        project_path,
                        record,
                        relative,
                        _digest.digest_path(live),
                    )
                    if token != _ABSENT and not live.exists():
                        raise RemovalRecoveryError(
                            f"The managed symlink {relative!r} still does not "
                            "resolve after publishing its referent: the link "
                            "target path is not traversable from the live "
                            "location. Replace the link with a regular file "
                            "or restore a traversable referent path, then "
                            "retry the removal."
                        )
                    continue
            if token == _ABSENT:
                record = publish_absent(project_path, record, relative)
            elif _store._is_real_directory(source):
                record = publish_directory(project_path, record, relative, source)
            else:
                record = publish_file(project_path, record, relative, source)
    return record


def record_output_paths(
    project_path: Path,
    record: RemovalRecord,
    relatives: Iterable[str],
) -> RemovalRecord:
    """Record each live path's current digest (or recorded absence)."""
    updated = record
    for relative in relatives:
        updated = _record.record_output(
            project_path,
            updated,
            relative,
            _digest.digest_path(Path(project_path) / relative),
        )
    return updated
