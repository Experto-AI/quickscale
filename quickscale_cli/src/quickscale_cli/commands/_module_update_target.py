"""Target matching and transaction-output recording for a resumed update."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from pathlib import Path
from typing import Any, Mapping

from quickscale_cli.commands._module_update_helpers import _MODULE_UPDATE_REMOTE
from quickscale_cli.commands._module_update_index import (
    _commit_tree_at,
    _index_tree_at,
    _isolated_git_object_store,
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
from quickscale_core.contracts._adoption_sealed import (
    compare_sealed_module_trees,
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

    ``proven`` holds only when the worktree and staged trees both equal
    the sealed tree apart from the enumerated managed exceptions.
    ``divergent_paths`` names the project-relative paths outside those
    exceptions, sorted; it is empty when the proof stayed unproven for a
    seal or pin-image reason instead.  ``reason`` carries that reason.
    ``seal_unreadable`` holds when the seal evidence itself could not be
    read from the remote (a tag lookup or fetch failed):
    the tree is not thereby proven divergent, and resuming the same
    transaction once the remote is readable may still prove delivery.
    ``local_unreadable`` holds when the final installed tree itself
    could not be read locally: repairing the local read and resuming
    the same transaction is the recovery, never a remote repair.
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

    The receipt is ``module_state``'s ``version``/``commit_sha``/``branch``
    as persisted by the last apply or update: the seal tag for that
    version must carry the recorded commit's tree, a recorded branch
    must be the canonical split branch (an absent branch derives the
    canonical one), and both the worktree and staged
    module trees must equal the seal tree apart from the core-owned
    enumerated managed exceptions (see
    ``SEALED_MODULE_MANAGED_EXCEPTIONS`` in
    ``quickscale_core.contracts._adoption_sealed``).  No journal,
    token write or host rewrite participates, so the proof runs
    unchanged on a clean committed project after the update journal is
    removed.  Ignored files under the module prefix are divergence, not
    delivery.  Every unreadable input stays unproven with its reason.
    """
    receipt = _module_update_seal._receipt_problem(module_state)
    if isinstance(receipt, str):
        return _SealedDeliveryProof(str(module_state.name), False, reason=receipt)
    name, version, commit_sha, recorded_branch = receipt
    try:
        seal_tree = _module_update_seal._sealed_tag_tree(
            project_path, remote, name, version, commit_sha
        )
    except _module_update_seal._UpdateSealUnreadableError as error:
        return _SealedDeliveryProof(
            name, False, reason=str(error), seal_unreadable=True
        )
    except _module_update_seal._UpdateSealError as error:
        return _SealedDeliveryProof(name, False, reason=str(error))
    prefix = f"modules/{name}"
    try:
        ignored = tuple(
            _module_update_ownership._ignored_files_under(project_path, prefix)
        )
        worktree_tree = _worktree_tree_at(project_path, prefix)
        index_tree = _write_index_tree(project_path)
        staged_tree = _index_tree_at(project_path, index_tree, prefix)
        seal_entries = _tree_entry_map(project_path, seal_tree)
        if worktree_tree is None or staged_tree is None:
            module_dir = project_path / prefix
            worktree_empty = not module_dir.exists() or not any(
                path.is_file() for path in module_dir.rglob("*")
            )
            staged_absent = index_tree is not None and (
                _commit_tree_at(project_path, index_tree, prefix) is None
            )
            if (worktree_tree is None and worktree_empty) or (
                staged_tree is None and staged_absent
            ):
                return _SealedDeliveryProof(
                    name,
                    False,
                    divergent_paths=tuple(
                        sorted(f"{prefix}/{path}" for path in seal_entries)
                    ),
                    reason="the installed module tree is missing from the project",
                )
            return _SealedDeliveryProof(
                name,
                False,
                reason="the final module tree could not be read",
                local_unreadable=True,
            )
        # Both trees judge against the same independent install
        # evidence: a downgrade committed into HEAD therefore cannot
        # authorize the staged tree it also occupies.
        pyproject_rel, install_prefix, install_preserved, head_root_wheels = (
            _module_update_seal._install_evidence(
                project_path, prefix, name, version, commit_sha, recorded_branch
            )
        )
        worktree_preserved = install_preserved
        staged_preserved = install_preserved
        evidence_by_tree = (
            (worktree_tree, worktree_preserved),
            (staged_tree, staged_preserved),
        )
        divergent: set[str] = set(ignored)
        unproven_reason = ""
        for installed_tree, preserved_entry in evidence_by_tree:
            root_wheel_paths = head_root_wheels
            core_proof = compare_sealed_module_trees(
                module=name,
                receipt_version=version,
                seal_entries=seal_entries,
                installed_entries=_tree_entry_map(project_path, installed_tree),
                read_blob=lambda blob: _module_update_ownership._blob_bytes(
                    project_path, blob
                ),
                project_path=project_path,
                minimum_version=minimum_version,
                preserved_entry=preserved_entry,
                root_wheel_paths=root_wheel_paths,
                pyproject_path=pyproject_rel,
                install_prefix=install_prefix,
            )
            if core_proof.local_unreadable:
                return _SealedDeliveryProof(
                    name, False, reason=core_proof.reason, local_unreadable=True
                )
            if core_proof.proven:
                continue
            unproven_reason = core_proof.reason
            divergent.update(f"{prefix}/{path}" for path in core_proof.divergent_paths)
    except (
        _module_update_journal._UpdateJournalError,
        _git_errors.GitError,
        OSError,
    ) as error:
        return _SealedDeliveryProof(
            name, False, reason=str(error), local_unreadable=True
        )
    if divergent:
        return _SealedDeliveryProof(
            name,
            False,
            divergent_paths=tuple(sorted(divergent)),
            reason="the final module tree diverges from the sealed tree",
        )
    if unproven_reason:
        return _SealedDeliveryProof(name, False, reason=unproven_reason)
    return _SealedDeliveryProof(name, True)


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
        worktree_tree = _worktree_tree_at(project_path, prefix)
        staged_tree = _index_tree_at(
            project_path, _write_index_tree(project_path), prefix
        )
        if worktree_tree is None or staged_tree is None:
            return _SealedDeliveryProof(
                target.name,
                False,
                reason="the final module tree could not be read",
                local_unreadable=True,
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
