"""Target matching and transaction-output recording for a resumed update."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from quickscale_cli.commands._module_update_helpers import _MODULE_UPDATE_REMOTE
from quickscale_cli.commands._module_update_index import (
    _index_tree_at,
    _tree_entry_map,
    _worktree_tree_at,
    _write_index_tree,
)
from quickscale_cli.commands._module_update_journal import (
    _ModuleUpdateTarget,
    _UpdateJournal,
)

import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._module_update_ownership as _module_update_ownership
import quickscale_cli.commands._module_update_seal as _module_update_seal
import quickscale_core.utils.git_errors as _git_errors


def _module_matches_target(
    project_path: Path,
    target: _ModuleUpdateTarget,
    recorded_digests: tuple[str, ...] = (),
    pre_update_head: str = "",
    remote: str = _MODULE_UPDATE_REMOTE,
    intents: Mapping[str, str] | None = None,
) -> bool | None:
    """Return whether the module tree is the target or a recorded image.

    The target tree is read from the split commit, or from the retained subtree
    squash commit when the split object was pruned.  Ownership then requires
    the exact target tree, a whole-tree digest the transaction recorded, a
    target with the baseline's module ``pyproject.toml`` dependency pin
    preserved, or the exact intended repin image recorded before it published.
    Returns ``None`` when no target tree is readable.
    """
    if intents is None:
        journal = _module_update_journal._load_update_journal(project_path)
        intents = journal.intents if journal is not None else {}
    target_tree = _module_update_ownership._resolve_target_tree(
        project_path, target.name, target.commit_sha
    )
    if target_tree is None:
        try:
            _module_update_seal._fetch_remote_commit(remote, target.commit_sha)
        except _git_errors.GitError:
            return None
        target_tree = _module_update_ownership._resolve_target_tree(
            project_path, target.name, target.commit_sha
        )
    if target_tree is None:
        return None
    return _module_update_ownership._module_matches_target_tree_or_recorded(
        project_path,
        f"modules/{target.name}",
        pre_update_head,
        target_tree,
        recorded_digests,
        intents,
    )


@dataclass(frozen=True)
class _SealedDeliveryProof:
    """Whether one final module tree is the sealed delivery.

    ``proven`` holds only when the worktree and staged trees both equal
    the sealed tree apart from the enumerated managed exceptions.
    ``divergent_paths`` names the project-relative paths outside those
    exceptions, sorted; it is empty when the proof stayed unproven for a
    seal or pin-image reason instead.  ``reason`` carries that reason.
    """

    module: str
    proven: bool
    divergent_paths: tuple[str, ...] = ()
    reason: str = ""


def _pyproject_divergence_accepted(
    project_path: Path,
    current_tree: str,
    seal_tree: str,
    allowed_digests: set[str],
    pyproject_relative: str,
    baseline_digest: str | None,
    baseline_bytes: bytes | None,
) -> bool:
    """Return whether *current_tree*'s pin image is an enumerated exception.

    Mirrors the ownership walker's pyproject branch: the current bytes are
    the sealed candidate with its baseline lockstep pin preserved, or the
    recorded intended repin image.  No divergence is accepted trivially.
    """
    current = _tree_entry_map(project_path, current_tree).get(pyproject_relative)
    seal = _tree_entry_map(project_path, seal_tree).get(pyproject_relative)
    if current == seal:
        return True
    if current is None or seal is None or current[0] != seal[0]:
        return False
    current_bytes = _module_update_ownership._blob_bytes(project_path, current[1])
    seal_bytes = _module_update_ownership._blob_bytes(project_path, seal[1])
    expected = (
        _module_update_ownership._target_with_baseline_pin(seal_bytes, baseline_bytes)
        if current_bytes is not None
        and seal_bytes is not None
        and baseline_bytes is not None
        else None
    )
    if current_bytes is not None and expected is not None and current_bytes == expected:
        return True
    digest = _module_update_ownership._blob_digest(project_path, current[1])
    return (
        digest is not None and digest in allowed_digests and digest != baseline_digest
    )


def _seal_divergent_paths(
    project_path: Path,
    current_tree: str,
    seal_tree: str,
    pyproject_relative: str,
    *,
    pyproject_accepted: bool,
) -> tuple[str, ...]:
    """Return module-relative paths where *current_tree* differs from the seal.

    Every difference is named — an edited file, a stale local merge
    remnant, a mode change, an explicitly staged bytecode entry — except
    a module ``pyproject.toml`` divergence the enumerated pin exceptions
    accept.  A rejected pin image is named like any other divergence.
    The comparison uses the same unfiltered tree entries as the
    ownership verdict, so the report never hides a path the verdict
    counted; ordinary ignored caches never enter either tree.
    """
    current = _tree_entry_map(project_path, current_tree)
    seal = _tree_entry_map(project_path, seal_tree)
    return tuple(
        path
        for path in sorted(set(current) | set(seal))
        if current.get(path) != seal.get(path)
        and not (path == pyproject_relative and pyproject_accepted)
    )


def _prove_sealed_delivery(
    project_path: Path,
    target: _ModuleUpdateTarget,
    journal: _UpdateJournal,
    *,
    remote: str,
) -> _SealedDeliveryProof:
    """Prove the final installed tree is the approved sealed delivery.

    The seal tree is re-resolved from the immutable split tag on *remote*
    and must carry the recorded target commit's tree.  The final worktree
    and staged module trees must then equal that seal tree apart from the
    enumerated managed exceptions: the module ``pyproject.toml`` lockstep
    pin as the baseline-preserved image or the journal's recorded intended
    repin, judged by the same ownership walker a resume uses.  Ignored
    files under the module prefix are divergence, not delivery.  Every
    unreadable input stays unproven with its reason; the proof writes
    nothing and records no adoption evidence.
    """
    prefix = f"modules/{target.name}"
    try:
        seal_tree = _module_update_seal._sealed_tag_tree(
            project_path, remote, target.name, target.version, target.commit_sha
        )
    except _module_update_seal._UpdateSealError as error:
        return _SealedDeliveryProof(target.name, False, reason=str(error))
    try:
        allowed, pyproject_relative, baseline_digest, baseline_bytes = (
            _module_update_ownership._module_pyproject_images(
                project_path, prefix, journal.pre_update_head, journal.intents
            )
        )
        ignored = tuple(
            _module_update_ownership._ignored_files_under(project_path, prefix)
        )
        worktree_tree = _worktree_tree_at(project_path, prefix)
        staged_tree = _index_tree_at(
            project_path, _write_index_tree(project_path), prefix
        )
        if worktree_tree is None or staged_tree is None:
            return _SealedDeliveryProof(
                target.name,
                False,
                reason="the final module tree could not be read",
            )
        owned = (
            not ignored
            and _module_update_ownership._tree_files_owned(
                project_path,
                worktree_tree,
                seal_tree,
                allowed,
                pyproject_relative,
                baseline_digest,
                baseline_bytes,
            )
            and _module_update_ownership._tree_files_owned(
                project_path,
                staged_tree,
                seal_tree,
                allowed,
                pyproject_relative,
                baseline_digest,
                baseline_bytes,
            )
        )
        if owned:
            return _SealedDeliveryProof(target.name, True)
        # Ignored-file paths already arrive project-relative; tree paths
        # are module-relative and gain the module prefix here.
        divergent = sorted(
            {
                *ignored,
                *(
                    f"{prefix}/{path}"
                    for path in _seal_divergent_paths(
                        project_path,
                        worktree_tree,
                        seal_tree,
                        pyproject_relative,
                        pyproject_accepted=_pyproject_divergence_accepted(
                            project_path,
                            worktree_tree,
                            seal_tree,
                            allowed,
                            pyproject_relative,
                            baseline_digest,
                            baseline_bytes,
                        ),
                    )
                ),
                *(
                    f"{prefix}/{path}"
                    for path in _seal_divergent_paths(
                        project_path,
                        staged_tree,
                        seal_tree,
                        pyproject_relative,
                        pyproject_accepted=_pyproject_divergence_accepted(
                            project_path,
                            staged_tree,
                            seal_tree,
                            allowed,
                            pyproject_relative,
                            baseline_digest,
                            baseline_bytes,
                        ),
                    )
                ),
            }
        )
    except _module_update_journal._UpdateJournalError as error:
        return _SealedDeliveryProof(target.name, False, reason=str(error))
    if divergent:
        return _SealedDeliveryProof(
            target.name,
            False,
            divergent_paths=tuple(divergent),
            reason="the final module tree diverges from the sealed tree",
        )
    return _SealedDeliveryProof(
        target.name,
        False,
        reason=(
            "the final module tree differs from the sealed tree in a way "
            "the enumerated managed exceptions do not cover"
        ),
    )


def _record_update_intent(project_path: Path, relative: str, content: bytes) -> None:
    """Record one planned image immediately before its tracked replacement."""
    _module_update_journal._record_update_journal_intents(
        project_path,
        {relative: _module_update_journal._digest_bytes(content)},
    )


def _record_update_outputs(
    project_path: Path,
    state: Any,
    targets: list[_ModuleUpdateTarget],
) -> None:
    """Record the tracking files and module trees the finalize rewrote.

    Module trees are recorded too: dependency sync rewrites a module
    ``pyproject.toml`` to a published pin, and that rewrite is the
    transaction's own output on a later resume.
    """
    _module_update_ownership._record_update_journal_outputs(
        project_path,
        [
            *_module_update_io._update_tracking_paths(state.project.package),
            *(f"modules/{target.name}" for target in targets),
        ],
    )
