"""Recorded-evidence refusal guidance for the journaled module update.

Implementation detail of
:mod:`quickscale_cli.commands._module_update_finalize`; that module
re-exports the two entry points defined here
(``_finalize_refusal_guidance`` and ``_interrupted_update_reset_restore``)
so existing import paths keep working.
The guidance picks one ordered recovery per refusal shape and appends
the seal-proof appendix, except the all-unreadable shape, which returns
the unreadable-module guidance directly.
"""

from __future__ import annotations

from dataclasses import dataclass

from quickscale_cli.commands._contract_vintage_reporting import _RecordedEvidenceError
from quickscale_cli.commands._module_update_target import (
    _SealedDeliveryProof,
    _seal_proof_appendix,
    _unreadable_module_failure_guidance,
)
from quickscale_cli.commands._recorded_evidence import _partition_seal_read_failures


def _interrupted_update_reset_restore() -> str:
    """Return the manual sequence that returns tracked files to the baseline.

    The sequence preserves pre-existing ignored files such as ``.env``
    even when an attempt rewrote them, and removes only files the attempt
    itself created that the baseline commit lacks.
    """
    return (
        "git reset --mixed <pre_update_head> (the commit recorded in "
        ".quickscale/update-journal.yml), git restore --staged "
        "--worktree -- . to return every tracked file to that "
        "baseline, remove the journal, .quickscale/update-staging/ "
        "and any file the attempt itself created that the baseline "
        "commit lacks (preserve pre-existing ignored files such as "
        ".env, even if the attempt rewrote them)"
    )


@dataclass(frozen=True)
class _RefusalGuidanceTexts:
    """The shared recovery phrases one refusal guidance assembles."""

    reset_restore: str
    tail: str
    manual: str
    manual_no_retry: str
    host_pin_repair: str
    sealed: str
    sealed_sentence: str


def _refusal_guidance_texts() -> _RefusalGuidanceTexts:
    """Build the shared recovery phrases for one refusal guidance."""
    reset_restore = _interrupted_update_reset_restore()
    tail = (
        "Editing tracked files while the journal is pending is "
        "refused by resume ownership, so a plain retry over an "
        "uncommitted fix refuses again."
    )
    manual_ack = (
        "(acknowledgement does not bypass the repaired lockstep "
        "refusal, but retains its bypass for other gaps the "
        "original run admitted)"
    )
    manual = (
        f"reconcile manually: {reset_restore}, commit the tracked "
        "fix, then re-run 'quickscale update' with the same options "
        f"as the refused run {manual_ack}. {tail}"
    )
    manual_no_retry = (
        f"reconcile manually: {reset_restore}, commit the tracked "
        f"fix {manual_ack}. {tail}"
    )
    host_pin_repair = (
        "repair the host pin in the tracked host files, outside "
        f"the pulled module tree, and commit that tracked fix {manual_ack}"
    )
    sealed = (
        "failures naming targets under modules/ belong to the sealed "
        "candidate: do not edit or commit the pulled module tree — "
        "publish a corrected sealed candidate upstream and re-seal "
        "it first (recreate the seal tag before publication; ship a "
        "new version after the candidate version has published, "
        "with the matching CLI)"
    )
    return _RefusalGuidanceTexts(
        reset_restore=reset_restore,
        tail=tail,
        manual=manual,
        manual_no_retry=manual_no_retry,
        host_pin_repair=host_pin_repair,
        sealed=sealed,
        sealed_sentence=sealed[:1].upper() + sealed[1:],
    )


def _sealed_module_guidance(
    texts: _RefusalGuidanceTexts,
    unproven: list[_SealedDeliveryProof],
    *,
    divergent_unproven: list[_SealedDeliveryProof],
    lockstep_failures: bool,
    confirm_contract_adoption: bool,
    acknowledge_contract_vintage: bool,
) -> tuple[str, bool, bool]:
    """Return guidance when every failed target sits in a sealed module tree."""
    # Every failed target sits in a sealed module tree: a local edit
    # committed there is drift the next update refuses, so recovery is
    # a corrected candidate, never a tracked fix.
    if divergent_unproven:
        # The appended divergence resolution must land before any
        # retry: a corrected seal alone does not remove a surviving
        # local customization, so no retry is offered until after
        # that append.
        guidance = (
            f"To recover this interrupted update, {texts.sealed}; then "
            f"reconcile manually: {texts.reset_restore}. Until then "
            "the journal stays retained and blocks apply, deploy and "
            f"remove. {texts.tail}"
        )
        return guidance, True, False
    if unproven:
        # Every proof failure is unreadable evidence, not established
        # divergence: the module failures may be exactly what the proof
        # settles once the evidence can be read, so the recovery is
        # restoring the read and resuming, never a reset.
        guidance = _unreadable_module_failure_guidance(
            unproven,
            texts.tail,
            confirm_contract_adoption,
            acknowledge_contract_vintage,
        )
        return guidance, False, True
    guidance = (
        f"To recover this interrupted update, {texts.sealed}; then "
        f"reconcile manually: {texts.reset_restore}; then re-run "
        "'quickscale update' with the same options as the refused "
        "run once the corrected candidate is sealed. Until then "
        "the journal stays retained and blocks apply, deploy and "
        f"remove. {texts.tail}"
    )
    if not lockstep_failures:
        guidance += (
            " An acknowledged resume publishes the recorded set "
            "with these gaps outstanding where acknowledgement "
            "applies."
        )
    return guidance, False, False


def _remaining_refusal_guidance(
    texts: _RefusalGuidanceTexts,
    *,
    lockstep_failures: bool,
    has_module_failures: bool,
    has_unproven: bool,
    has_recorded_reads: bool,
) -> tuple[str, bool]:
    """Return guidance for lockstep and ordinary recorded-evidence refusals."""
    if lockstep_failures:
        # Acknowledgement never bypasses a recorded lockstep refusal,
        # so offering it here would send the operator into the same
        # refusal; only the manual path recovers a lockstep gap.
        if has_module_failures:
            # Mixed refusal: one ordered recovery.  The lockstep half
            # is repaired in the tracked host files and the module
            # half only upstream, so no retry with the refused run's
            # options may be prescribed before both repairs land; the
            # fresh update is the first retry the message offers, on
            # the matching CLI only for a new version published after
            # the candidate.  When the seal independently diverges,
            # even that fresh retry waits for the appended divergence
            # resolution.
            guidance = (
                "To recover this interrupted update, reconcile "
                f"manually: {texts.reset_restore}; {texts.host_pin_repair}. "
                f"{texts.tail} {texts.sealed_sentence}."
            )
            if has_unproven:
                return guidance, True
            return (
                guidance
                + (
                    " Then start a fresh update once the host repair "
                    "and the corrected seal are ready: a same-version "
                    "candidate re-sealed before publication verifies "
                    "the corrected seal now, and only a new version "
                    "shipped after publication starts with the matching "
                    "CLI for the newly published candidate."
                ),
                False,
            )
        if has_unproven:
            # The appended seal-divergence resolution must land before
            # any retry: the manual retry alone would re-pull the
            # divergent tree and refuse again.
            guidance = (
                "To recover this interrupted update, reconcile "
                f"manually: {texts.reset_restore}; {texts.host_pin_repair}. "
                f"{texts.tail}"
            )
            return guidance, True
        return f"To recover this interrupted update, {texts.manual}", False
    if has_unproven or has_recorded_reads:
        # An acknowledged resume would refuse on the unproven seal
        # proof below, so offering it here would loop; the manual
        # path plus the seal recovery text is the offer, with no
        # retry prescribed until the divergence resolves.
        guidance = f"To recover this interrupted update, {texts.manual_no_retry}"
        retry_after_unproven = True
    else:
        guidance = (
            "To recover this interrupted update, either resume with "  # noqa: S608 - operator diagnostic text, not SQL
            "'quickscale update --acknowledge-contract-vintage' to "
            "publish the recorded module set with this gap outstanding "
            f"(status keeps naming it), or {texts.manual}"
        )
        retry_after_unproven = False
    if has_module_failures:
        guidance += f" {texts.sealed_sentence}."
    return guidance, retry_after_unproven


def _finalize_refusal_guidance(
    error: _RecordedEvidenceError,
    proofs: tuple[_SealedDeliveryProof, ...],
    confirm_contract_adoption: bool = False,
    acknowledge_contract_vintage: bool = False,
) -> str:
    """Return the ordered recovery guidance for a recorded-evidence refusal."""
    texts = _refusal_guidance_texts()
    failures, recorded_reads = _partition_seal_read_failures(error.failures)
    module_failures = [
        failure
        for failure in failures
        if failure.path == "modules" or failure.path.startswith("modules/")
    ]
    unproven = [proof for proof in proofs if not proof.proven]
    divergent_unproven = [
        proof
        for proof in unproven
        if not proof.seal_unreadable and not proof.local_unreadable
    ]
    if recorded_reads and not failures and not divergent_unproven:
        return _unreadable_module_failure_guidance(
            (*unproven, *recorded_reads),
            texts.tail,
            confirm_contract_adoption,
            acknowledge_contract_vintage,
        )
    retry_after_unproven = False
    same_transaction_resume = False
    if module_failures and len(module_failures) == len(failures):
        guidance, retry_after_unproven, same_transaction_resume = (
            _sealed_module_guidance(
                texts,
                unproven,
                divergent_unproven=divergent_unproven,
                lockstep_failures=bool(error.lockstep_failures),
                confirm_contract_adoption=confirm_contract_adoption,
                acknowledge_contract_vintage=acknowledge_contract_vintage,
            )
        )
    else:
        guidance, retry_after_unproven = _remaining_refusal_guidance(
            texts,
            lockstep_failures=bool(error.lockstep_failures),
            has_module_failures=bool(module_failures),
            has_unproven=bool(unproven),
            has_recorded_reads=bool(recorded_reads),
        )
    guidance += _seal_proof_appendix(
        (*proofs, *recorded_reads),
        retry_after_unproven,
        same_transaction_resume=same_transaction_resume,
        confirm_contract_adoption=confirm_contract_adoption,
        acknowledge_contract_vintage=acknowledge_contract_vintage,
    )
    return guidance
