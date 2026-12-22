"""Target matching and transaction-output recording for a resumed update."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from pathlib import Path
from typing import Any, Mapping

from quickscale_cli.commands._module_update_helpers import _MODULE_UPDATE_REMOTE
from quickscale_cli.commands._module_update_index import (
    _index_tree_status,
    _isolated_git_object_store,
    _tree_entry_map,
    _worktree_tree_status,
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
import quickscale_cli.utils._dependency_io as _dependency_io
import quickscale_core.utils.git_errors as _git_errors
import quickscale_core.utils.git_naming as _git_naming
from quickscale_core.contracts._adoption_sealed_installation import (
    SealedSealRejectedError,
    SealedSealUnreadableError,
    SealedTreeSide,
    prove_sealed_installation,
)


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

    ``proven`` holds only when both trees equal the seal apart from
    the enumerated exceptions; ``divergent_paths`` names the rest.
    ``seal_unreadable``/``local_unreadable`` keep the two unreadable
    classes apart (remote seal read vs local tree read), each with
    its own recovery and neither proving divergence.
    """

    module: str
    proven: bool
    divergent_paths: tuple[str, ...] = ()
    reason: str = ""
    seal_unreadable: bool = False
    local_unreadable: bool = False


def _prove_sealed_installation(
    project_path: Path,
    module_state: Any,
    *,
    remote: str,
    minimum_version: str | None = None,
) -> _SealedDeliveryProof:
    """Prove an installed module, isolating every Git object write.

    Isolation setup failures (for example a full temporary volume)
    are local evidence failures, never unexpected errors: the caller
    gets the documented repair-and-resume classification.
    """
    try:
        with _isolated_git_object_store(project_path):
            return _prove_sealed_installation_live(
                project_path,
                module_state,
                remote=remote,
                minimum_version=minimum_version,
            )
    except OSError as error:
        return _SealedDeliveryProof(
            str(module_state.name),
            False,
            reason=f"seal proof workspace could not be prepared: {error}",
            local_unreadable=True,
        )


def _prove_sealed_installation_live(
    project_path: Path,
    module_state: Any,
    *,
    remote: str,
    minimum_version: str | None = None,
) -> _SealedDeliveryProof:
    """Prove an installed module tree from its ModuleState receipt.

    Thin Git-evidence adapter over the core-owned receipt-to-verdict
    entry point: no journal participates, so the proof runs unchanged
    on a clean committed project after journal removal.
    """
    # Thin Git-evidence adapter over the core-owned receipt-to-verdict
    # entry point (`prove_sealed_installation` in
    # `quickscale_core.contracts._adoption_sealed_installation`): this function
    # only supplies seal, tree-side, install-evidence and ignored-path
    # evidence from the project repository; receipt validation, the
    # per-side classification and the verdict are core's.
    name = str(module_state.name)
    version = module_state.version
    commit_sha = module_state.commit_sha
    recorded_branch = getattr(module_state, "branch", None)
    try:
        canonical_branch = _git_naming.resolve_split_branch(name)
    except _git_errors.GitError as error:
        return _SealedDeliveryProof(
            name, False, reason=f"invalid split reference for {name}: {error}"
        )
    prefix = f"modules/{name}"
    install_prefix = prefix
    pyproject_rel = "pyproject.toml"
    install_path = _dependency_io.resolve_embedded_module_install_path(
        project_path, name
    )
    if install_path is not None:
        relative_install = install_path.relative_to(project_path / prefix)
        if relative_install.parts:
            install_prefix = f"{prefix}/{relative_install.as_posix()}"
            pyproject_rel = f"{relative_install.as_posix()}/pyproject.toml"

    def _entries(tree: str) -> dict[str, tuple[str, str]]:
        try:
            return _tree_entry_map(project_path, tree)
        except _module_update_journal._UpdateJournalError as error:
            raise OSError(str(error)) from error

    def _seal_entries() -> dict[str, tuple[str, str]]:
        try:
            seal_tree = _module_update_seal._sealed_tag_tree(
                project_path, remote, name, str(version), str(commit_sha)
            )
        except _module_update_seal._UpdateSealUnreadableError as error:
            raise SealedSealUnreadableError(str(error)) from error
        except _module_update_seal._UpdateSealError as error:
            raise SealedSealRejectedError(str(error)) from error
        return _entries(seal_tree)

    side_cache: dict[str, SealedTreeSide] = {}

    def _cached_side(
        key: str, acquire: Callable[[], tuple[str, str | None]]
    ) -> SealedTreeSide:
        if key not in side_cache:
            status, tree = acquire()
            side_cache[key] = SealedTreeSide(
                status, _entries(tree) if tree is not None else None
            )
        return side_cache[key]

    def _worktree_side() -> SealedTreeSide:
        return _cached_side(
            "worktree", lambda: _worktree_tree_status(project_path, prefix)
        )

    def _staged_side() -> SealedTreeSide:
        return _cached_side(
            "staged",
            lambda: _index_tree_status(
                project_path, _write_index_tree(project_path), prefix
            ),
        )

    def _install_evidence() -> tuple[
        tuple[str, str] | None, dict[str, dict[str, tuple[Path, ...]]]
    ]:
        installed_entries = [
            entry
            for side in (_worktree_side(), _staged_side())
            if side.entries and (entry := side.entries.get(pyproject_rel)) is not None
        ]
        return _module_update_seal._install_lineage_evidence(
            project_path,
            prefix,
            pyproject_rel,
            name,
            str(version),
            str(commit_sha),
            recorded_branch,
            installed_entries,
        )

    def _ignored_paths() -> tuple[str, ...]:
        try:
            return tuple(
                _module_update_ownership._ignored_files_under(project_path, prefix)
            )
        except _module_update_journal._UpdateJournalError as error:
            raise OSError(str(error)) from error

    try:
        core_proof = prove_sealed_installation(
            module=name,
            receipt_version=version,
            receipt_commit_sha=commit_sha,
            receipt_branch=recorded_branch,
            canonical_branch=canonical_branch,
            seal_entries_provider=_seal_entries,
            worktree_side_provider=_worktree_side,
            staged_side_provider=_staged_side,
            install_evidence_provider=_install_evidence,
            ignored_paths_provider=_ignored_paths,
            read_blob=lambda blob: _module_update_ownership._blob_bytes(
                project_path, blob
            ),
            project_path=project_path,
            pyproject_path=pyproject_rel,
            install_prefix=install_prefix,
            minimum_version=minimum_version,
        )
    except (
        _module_update_journal._UpdateJournalError,
        _git_errors.GitError,
        OSError,
    ) as error:
        return _SealedDeliveryProof(
            name, False, reason=str(error), local_unreadable=True
        )
    return _SealedDeliveryProof(
        core_proof.module,
        core_proof.proven,
        divergent_paths=core_proof.divergent_paths,
        reason=core_proof.reason,
        seal_unreadable=core_proof.seal_unreadable,
        local_unreadable=core_proof.local_unreadable,
    )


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
    and must carry the recorded target commit's tree; both final trees
    must equal it apart from the enumerated pin exceptions.  Every
    unreadable input stays unproven with its reason.
    """
    prefix = f"modules/{target.name}"
    try:
        seal_tree = _module_update_seal._sealed_tag_tree(
            project_path, remote, target.name, target.version, target.commit_sha
        )
    except _module_update_seal._UpdateSealUnreadableError as error:
        return _SealedDeliveryProof(
            target.name, False, reason=str(error), seal_unreadable=True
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
        worktree_status, worktree_tree = _worktree_tree_status(project_path, prefix)
        staged_status, staged_tree = _index_tree_status(
            project_path, _write_index_tree(project_path), prefix
        )
        if "unreadable" in (worktree_status, staged_status):
            return _SealedDeliveryProof(
                target.name,
                False,
                reason="the final module tree could not be read",
                local_unreadable=True,
            )
        seal_entries = _tree_entry_map(project_path, seal_tree)
        side_trees: tuple[str | None, str | None] = (worktree_tree, staged_tree)
        side_statuses = (worktree_status, staged_status)
        if any(
            status == "present"
            and tree is not None
            and _module_update_seal._differing_blob_unreadable(
                project_path, tree, seal_entries
            )
            for status, tree in zip(side_statuses, side_trees, strict=True)
        ):
            return _SealedDeliveryProof(
                target.name,
                False,
                reason="the final module tree could not be read",
                local_unreadable=True,
            )

        def _side_owned(status: str, tree: str | None) -> bool:
            if status == "absent":
                return not seal_entries
            if tree is None:
                return False
            return _module_update_ownership._tree_files_owned(
                project_path,
                tree,
                seal_tree,
                allowed,
                pyproject_relative,
                baseline_digest,
                baseline_bytes,
            )

        owned = (
            not ignored
            and _side_owned(worktree_status, worktree_tree)
            and _side_owned(staged_status, staged_tree)
        )
        if owned:
            return _SealedDeliveryProof(target.name, True)
        # Ignored-file paths already arrive project-relative; tree paths
        # are module-relative and gain the module prefix here.  A
        # readable absent side names every seal path, and neither
        # side's mismatches hide the other's.
        divergent_paths: set[str] = set(ignored)
        for status, tree in zip(side_statuses, side_trees, strict=True):
            if status in {"absent", "not_tree"}:
                divergent_paths.update(
                    f"{prefix}/{path}" for path in sorted(seal_entries)
                )
                if status == "not_tree":
                    divergent_paths.add(prefix)
                continue
            if tree is None:
                continue
            divergent_paths.update(
                f"{prefix}/{path}"
                for path in _seal_divergent_paths(
                    project_path,
                    tree,
                    seal_tree,
                    pyproject_relative,
                    pyproject_accepted=_pyproject_divergence_accepted(
                        project_path,
                        tree,
                        seal_tree,
                        allowed,
                        pyproject_relative,
                        baseline_digest,
                        baseline_bytes,
                    ),
                )
            )
        divergent = sorted(divergent_paths)
    except (
        _module_update_journal._UpdateJournalError,
        _git_errors.GitError,
        OSError,
    ) as error:
        return _SealedDeliveryProof(
            target.name, False, reason=str(error), local_unreadable=True
        )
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


def _seal_divergence_details(proofs: Iterable[_SealedDeliveryProof]) -> str:
    """Return one diagnostic clause per unproven seal proof."""
    return "; ".join(
        f"{proof.module} diverges from its sealed tree at "
        f"{', '.join(proof.divergent_paths)}"
        if proof.divergent_paths
        else f"{proof.module}: {proof.reason}"
        for proof in proofs
    )


def _resume_update_command(
    confirm_contract_adoption: bool, acknowledge_contract_vintage: bool = False
) -> str:
    """Return the retry command preserving the refused run's posture."""
    command = "quickscale update"
    if confirm_contract_adoption:
        command += " --confirm-contract-adoption"
    if acknowledge_contract_vintage:
        command += " --acknowledge-contract-vintage"
    return f"'{command}'"


def _confirmation_caveat(confirm_contract_adoption: bool) -> str:
    """Return the confirmation-posture sentence for a seal refusal."""
    if not confirm_contract_adoption:
        return ""
    return (
        " Confirmation still requires the declared witness, which the "
        "seal proof does not settle: a renamed witness refuses again "
        "under confirmation, and publishing on plain semantics is the "
        "explicit alternative."
    )


def _unreadable_proof_clause(
    proofs: Iterable[_SealedDeliveryProof],
    *,
    kind: str,
    same_transaction_resume: bool,
    confirm_contract_adoption: bool,
    acknowledge_contract_vintage: bool = False,
) -> str:
    """Return one recovery sentence for proofs that could not read evidence.

    *kind* is ``"seal"`` for a remote tag/tree read failure and
    ``"local"`` for a final-tree read failure.  When the surrounding
    recovery already prescribes resetting the transaction (established
    divergence or a lockstep repair), the clause aligns with that
    fresh-transaction path instead of prescribing a same-journal resume
    the same message elsewhere forbids.
    """
    details = _seal_divergence_details(proofs)
    command = _resume_update_command(
        confirm_contract_adoption, acknowledge_contract_vintage
    )
    if kind == "local":
        if same_transaction_resume:
            return (
                f" The final module tree could not be read locally "
                f"({details}): repair the local repository read (for "
                "example, free disk space or clear a stale index "
                f"lock), then re-run {command} to resume this same "
                "transaction; a local read failure proves no "
                "divergence and needs no reset."
            )
        return (
            f" The final module tree could not be read locally "
            f"({details}): repair the local repository read, then "
            "start the fresh transaction the recovery above "
            f"prescribes by re-running {command} with the original "
            "options once the repair above is committed and the "
            "local read is repaired."
        )
    if same_transaction_resume:
        return (
            f" Sealed-delivery proof unavailable: {details}. Restore "
            "access to the module remote so the seal tag and its tree "
            f"can be read, then re-run {command} to resume this same "
            "transaction; a proof-read failure does not diverge the "
            "pulled tree and needs no reset or fresh transaction."
        )
    return (
        f" Sealed-delivery proof unavailable: {details}. Restore "
        "access to the module remote, then start the fresh "
        "transaction the recovery above prescribes by re-running "
        f"{command} with the original options once the repair above "
        "is committed and access is restored; the lookup failure "
        "itself proves no divergence."
    )


def _seal_proof_appendix(
    proofs: Iterable[_SealedDeliveryProof],
    retry_after_unproven: bool,
    *,
    same_transaction_resume: bool = False,
    confirm_contract_adoption: bool = False,
    acknowledge_contract_vintage: bool = False,
) -> str:
    """Return the seal-proof recovery sentences for a finalize refusal.

    Established divergence keeps the corrected-candidate recovery; an
    unreadable seal instead directs restored access and a
    same-transaction resume, never a reset.
    """
    divergent = [
        proof
        for proof in proofs
        if not proof.proven and not proof.seal_unreadable and not proof.local_unreadable
    ]
    seal_unreadable = [
        proof for proof in proofs if not proof.proven and proof.seal_unreadable
    ]
    local_unreadable = [
        proof for proof in proofs if not proof.proven and proof.local_unreadable
    ]
    appendix = ""
    if divergent:
        appendix += (
            f" Sealed-delivery proof: {_seal_divergence_details(divergent)}. "
            "Publish a corrected sealed candidate upstream and re-seal "
            "it (recreate the seal tag before publication; ship a new "
            "version after the candidate version has published, with "
            "the matching CLI), or move the local customization into "
            "project-owned code outside the module tree; do not edit "
            "the pulled tree in place."
        )
        if retry_after_unproven:
            appendix += (
                " Then start a fresh update once the seal divergence is "
                "resolved: a same-version candidate re-sealed before "
                "publication verifies the corrected seal now, and only a "
                "new version shipped after publication starts with the "
                "matching CLI for the newly published candidate."
            )
    if seal_unreadable:
        appendix += _unreadable_proof_clause(
            seal_unreadable,
            kind="seal",
            same_transaction_resume=same_transaction_resume,
            confirm_contract_adoption=confirm_contract_adoption,
            acknowledge_contract_vintage=acknowledge_contract_vintage,
        )
    if local_unreadable:
        appendix += _unreadable_proof_clause(
            local_unreadable,
            kind="local",
            same_transaction_resume=same_transaction_resume,
            confirm_contract_adoption=confirm_contract_adoption,
            acknowledge_contract_vintage=acknowledge_contract_vintage,
        )
    return appendix


def _unreadable_module_failure_guidance(
    unproven: Iterable[_SealedDeliveryProof],
    tail: str,
    confirm_contract_adoption: bool,
    acknowledge_contract_vintage: bool = False,
) -> str:
    """Return recovery guidance when only unreadable evidence blocks proof.

    The module failures may be exactly what the proof settles once the
    evidence can be read, so the recovery is restoring the read and
    resuming the same transaction with the refused run's posture,
    never a reset.
    """
    proofs = list(unproven)
    actions = []
    if any(proof.seal_unreadable for proof in proofs):
        actions.append(
            "restore access to the module remote so the seal tag and "
            "its tree can be read"
        )
    if any(proof.local_unreadable for proof in proofs):
        actions.append(
            "repair the local repository read (for example, free disk "
            "space or clear a stale index lock)"
        )
    command = _resume_update_command(
        confirm_contract_adoption, acknowledge_contract_vintage
    )
    return (
        "To recover this interrupted update, "
        + " and ".join(actions)
        + f", then re-run {command} to resume this same transaction: "
        "the proof then settles the module failures the sealed tree "
        "carries or names the exact divergence. Until then the journal "
        f"stays retained and blocks apply, deploy and remove. {tail}"
        + _confirmation_caveat(confirm_contract_adoption)
    )


def _fresh_transaction_seal_appendix(
    seal_unreadable: Iterable[_SealedDeliveryProof],
    local_unreadable: Iterable[_SealedDeliveryProof],
    confirm_contract_adoption: bool,
    acknowledge_contract_vintage: bool = False,
) -> str:
    """Return unreadable-evidence clauses aligned to a fresh transaction."""
    appendix = ""
    seal_proofs = list(seal_unreadable)
    if seal_proofs:
        appendix += _unreadable_proof_clause(
            seal_proofs,
            kind="seal",
            same_transaction_resume=False,
            confirm_contract_adoption=confirm_contract_adoption,
            acknowledge_contract_vintage=acknowledge_contract_vintage,
        )
    local_proofs = list(local_unreadable)
    if local_proofs:
        appendix += _unreadable_proof_clause(
            local_proofs,
            kind="local",
            same_transaction_resume=False,
            confirm_contract_adoption=confirm_contract_adoption,
            acknowledge_contract_vintage=acknowledge_contract_vintage,
        )
    return appendix


def _unreadable_refusal_message(
    seal_unreadable: Iterable[_SealedDeliveryProof],
    local_unreadable: Iterable[_SealedDeliveryProof],
    confirm_contract_adoption: bool,
    acknowledge_contract_vintage: bool = False,
) -> str:
    """Return the post-gate refusal for proofs that could not read evidence.

    No established divergence exists, so the recovery in every clause is
    restoring the read and resuming the same transaction with the
    refused run's posture.
    """
    seal_proofs = list(seal_unreadable)
    local_proofs = list(local_unreadable)
    if seal_proofs and local_proofs:
        header = (
            "Cannot publish the updated module set: the "
            "sealed-delivery proof could not read the seal evidence "
            "or the final module tree."
        )
    elif seal_proofs:
        header = (
            "Cannot publish the updated module set: the "
            "sealed-delivery proof could not read the sealed tree."
        )
    else:
        header = (
            "Cannot publish the updated module set: the "
            "sealed-delivery proof could not read the final module "
            "tree locally."
        )
    clause = ""
    if seal_proofs:
        clause += _unreadable_proof_clause(
            seal_proofs,
            kind="seal",
            same_transaction_resume=True,
            confirm_contract_adoption=confirm_contract_adoption,
            acknowledge_contract_vintage=acknowledge_contract_vintage,
        )
    if local_proofs:
        clause += _unreadable_proof_clause(
            local_proofs,
            kind="local",
            same_transaction_resume=True,
            confirm_contract_adoption=confirm_contract_adoption,
            acknowledge_contract_vintage=acknowledge_contract_vintage,
        )
    return (
        header
        + clause
        + _confirmation_caveat(confirm_contract_adoption)
        + " The journal stays retained and blocks apply, deploy "
        "and remove until the proof passes or the operator "
        "reconciles manually."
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
