"""Direct regressions for publish-module inventory selection."""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

# The the gate-script split keeps each seam in the sibling that defines or resolves
# it: shared base names live in ``_publish_module_core``, git collaborators in
# ``_publish_module_git``, and the publish/status/seal/cli families in their
# own private siblings (decisions.md, Split-Facade Seams).
import _publish_module_core as core_module
import _publish_module_git as git_module
import _publish_module_publish as publish_module_impl
import _publish_module_seal as seal_module
import _publish_module_status as status_module
import pytest

import scripts.publish_module as publish_module
from quickscale_core.contracts import module_discovery


def _write_manifests(root: Path, names: list[str]) -> None:
    for name in names:
        module = root / name
        module.mkdir()
        (module / "module.yml").write_text(f"name: {name}\n")


def test_list_modules_rejects_unapproved_thirteenth(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An extra real manifest cannot silently expand the release inventory."""
    names = module_discovery.discover_bundled_module_names() + ["reports"]
    _write_manifests(tmp_path, names)

    original_base = module_discovery._modules_base_path
    try:
        module_discovery.set_modules_base_path(tmp_path)
        with pytest.raises(
            module_discovery.ImproperlyConfigured,
            match="outside the release inventory",
        ):
            publish_module._list_modules()
    finally:
        module_discovery.set_modules_base_path(original_base)


def test_list_modules_rejects_undeclared_active_module(tmp_path: Path) -> None:
    """A manifest in an undeclared directory cannot join the inventory."""
    (tmp_path / "teams").mkdir()
    (tmp_path / "teams" / "module.yml").write_text("name: teams\n")

    original_base = module_discovery._modules_base_path
    try:
        module_discovery.set_modules_base_path(tmp_path)
        with pytest.raises(
            module_discovery.ImproperlyConfigured,
            match="outside the release inventory",
        ):
            publish_module._list_modules()
    finally:
        module_discovery.set_modules_base_path(original_base)


def test_list_modules_fails_closed_when_authoritative_contract_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A missing inventory contract cannot fall back to directory names."""
    (tmp_path / "billing").mkdir()
    (tmp_path / "teams").mkdir()
    monkeypatch.setattr(core_module, "_REPO_ROOT", tmp_path)
    monkeypatch.setitem(sys.modules, "quickscale_core.contracts.module_discovery", None)

    with pytest.raises(ModuleNotFoundError):
        publish_module._list_modules()


# ---------------------------------------------------------------------------
# Direct single-module selector must require authoritative-inventory
# membership before release-authority checks, origin prompts, subtree split,
# or push.
# ---------------------------------------------------------------------------


def _patch_selector_surroundings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point the selector at *tmp_path* and neutralize git bootstrap calls."""
    monkeypatch.setattr(core_module, "_REPO_ROOT", tmp_path)
    monkeypatch.setattr(
        publish_module, "build_publication_git_runner", lambda git_executable: object()
    )
    monkeypatch.setattr(publish_module, "is_git_repo", lambda path, runner: True)


def _spy_post_guard_path(monkeypatch: pytest.MonkeyPatch, reached: list[str]) -> None:
    """Record any post-guard release/origin/prompt/mutation call that runs."""
    for name in (
        "_run_release_gates",
        "_confirm_uncommitted_changes",
        "_maybe_clean_subtree_cache",
        "_publish_module",
    ):
        monkeypatch.setattr(
            publish_module,
            name,
            lambda *args, _name=name, **kwargs: reached.append(_name),
        )


def test_direct_selector_rejects_unknown_module_before_prompts_or_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An unknown module fails before any release/prompt/split/push path."""
    base = tmp_path / "quickscale_modules"
    base.mkdir()
    _write_manifests(base, module_discovery.discover_bundled_module_names())
    _patch_selector_surroundings(tmp_path, monkeypatch)

    reached: list[str] = []
    _spy_post_guard_path(monkeypatch, reached)

    original_base = module_discovery._modules_base_path
    try:
        module_discovery.set_modules_base_path(base)
        monkeypatch.setattr(
            sys,
            "argv",
            ["publish_module.py", "teams", "--expected-remote-sha", "a" * 40],
        )
        with pytest.raises(SystemExit) as excinfo:
            publish_module.main()
        assert excinfo.value.code == 1
        assert reached == []
        out = capsys.readouterr().out
        assert "not in the authoritative shipped-module inventory" in out
        assert "teams" in out
    finally:
        module_discovery.set_modules_base_path(original_base)


def test_direct_selector_rejects_unapproved_thirteenth_before_prompts_or_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An unapproved thirteenth real module fails before mutation."""
    base = tmp_path / "quickscale_modules"
    base.mkdir()
    _write_manifests(base, module_discovery.discover_bundled_module_names() + ["reports"])
    _patch_selector_surroundings(tmp_path, monkeypatch)

    reached: list[str] = []
    _spy_post_guard_path(monkeypatch, reached)

    original_base = module_discovery._modules_base_path
    try:
        module_discovery.set_modules_base_path(base)
        monkeypatch.setattr(
            sys,
            "argv",
            ["publish_module.py", "reports", "--expected-remote-sha", "a" * 40],
        )
        with pytest.raises(SystemExit) as excinfo:
            publish_module.main()
        assert excinfo.value.code == 1
        assert reached == []
        out = capsys.readouterr().out
        assert "outside the release inventory" in out
    finally:
        module_discovery.set_modules_base_path(original_base)


def test_direct_selector_preserves_valid_authoritative_module_flow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A valid authoritative name proceeds past the guard unchanged."""
    names = module_discovery.discover_bundled_module_names()
    base = tmp_path / "quickscale_modules"
    base.mkdir()
    _write_manifests(base, names)
    _patch_selector_surroundings(tmp_path, monkeypatch)

    reached: list[str] = []
    monkeypatch.setattr(
        publish_module, "_run_release_gates", lambda runner: reached.append("gates")
    )
    monkeypatch.setattr(
        publish_module,
        "_confirm_uncommitted_changes",
        lambda runner: True,
    )
    monkeypatch.setattr(
        publish_module,
        "_maybe_clean_subtree_cache",
        lambda clean: reached.append("clean"),
    )
    monkeypatch.setattr(
        publish_module,
        "_publish_module",
        lambda module_name, **kwargs: reached.append("publish"),
    )

    original_base = module_discovery._modules_base_path
    try:
        module_discovery.set_modules_base_path(base)
        monkeypatch.setattr(
            sys,
            "argv",
            ["publish_module.py", names[0], "--expected-remote-sha", "a" * 40],
        )
        publish_module.main()
        assert reached == ["gates", "clean", "publish"]
    finally:
        module_discovery.set_modules_base_path(original_base)


def test_require_authoritative_module_rejects_unknown_name(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A name absent from a healthy inventory hits the generic rejection."""
    authoritative_names = [f"module_{index:02d}" for index in range(12)]
    monkeypatch.setattr(core_module, "_list_modules", lambda: authoritative_names)

    with pytest.raises(SystemExit) as excinfo:
        publish_module._require_authoritative_module("nonexistent")
    assert excinfo.value.code == 1
    out = capsys.readouterr().out
    assert "not in the authoritative shipped-module inventory" in out
    assert "nonexistent" in out
    for name in authoritative_names:
        assert f"  - {name}" in out


def test_release_gates_require_local_config_before_mutation(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The shared mutating preflight includes the repo-local config gate."""
    runner = object()
    calls: list[str] = []
    monkeypatch.setattr(
        publish_module_impl,
        "_check_release_authoritative",
        lambda _active_runner: calls.append("release"),
    )
    monkeypatch.setattr(
        git_module,
        "validate_publication_origin",
        lambda path, runner: calls.append("origin"),
    )

    def reject_missing_local_config(path: Path, *, runner: object) -> None:
        del path, runner
        calls.append("local-config")
        raise publish_module.GitError("missing repository-local publication config")

    monkeypatch.setattr(
        git_module,
        "validate_publication_local_config",
        reject_missing_local_config,
    )

    with pytest.raises(SystemExit) as excinfo:
        publish_module._run_release_gates(runner)

    assert excinfo.value.code == 1
    assert calls == ["release", "origin", "local-config"]
    assert "Publication preflight failed" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# the seal contract is deliberately tested against a scripted runner.
# These tests must not create refs or contact a remote.  The response ledger
# mirrors the check-then-act queue from the approved plan, so a production
# implementation cannot accidentally replace a reread with a cached value.
# ---------------------------------------------------------------------------


MODULE = "auth"
BRANCH = "splits/auth-module"
VERSION = "0.88.0"
PREVIOUS_VERSION = "0.87.0"
HEAD_SHA = "a" * 40
OTHER_SHA = "b" * 40
PREVIOUS_COMMIT = "c" * 40
TAG = f"{BRANCH}/{VERSION}"
PREVIOUS_TAG = f"{BRANCH}/{PREVIOUS_VERSION}"


@dataclass(frozen=True)
class _GitResponse:
    stdout: str = ""
    stderr: str = ""
    returncode: int = 0


class _ScriptedGitRunner:
    """CompletedProcess-compatible runner with an explicit call ledger."""

    def __init__(
        self,
        responses: list[_GitResponse],
        *,
        local_tag: str | None = None,
        runner_oserrors: dict[tuple[str, ...], list[str | None]] | None = None,
    ) -> None:
        self._responses = iter(responses)
        self.local_tag = local_tag
        self.runner_oserrors = {
            args: list(messages) for args, messages in (runner_oserrors or {}).items()
        }
        self.calls: list[tuple[tuple[str, ...], dict[str, object]]] = []

    def run(self, args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        call_args = tuple(args)
        self.calls.append((call_args, kwargs))
        fault_queue = self.runner_oserrors.get(call_args)
        if fault_queue:
            message = fault_queue.pop(0)
            if message is not None:
                raise OSError(message)
        try:
            response = next(self._responses)
        except StopIteration:
            local_ref = f"refs/tags/{TAG}"
            if tuple(args[:4]) == ("show-ref", "--verify", "--quiet", local_ref):
                response = _GitResponse(returncode=0 if self.local_tag else 1)
            elif tuple(args[:3]) == (
                "rev-parse",
                "--verify",
                f"{local_ref}^{{commit}}",
            ):
                response = _GitResponse(
                    stdout=self.local_tag or "", returncode=0 if self.local_tag else 1
                )
            else:
                response = _GitResponse()
        return subprocess.CompletedProcess(
            args=["git", *args],
            returncode=response.returncode,
            stdout=response.stdout,
            stderr=response.stderr,
        )


class _SealLedger:
    """Scripted Git helper responses and mutation/provenance assertions."""

    def __init__(
        self,
        *,
        branch_reads: tuple[str, str, str] = (HEAD_SHA, HEAD_SHA, HEAD_SHA),
        target_tag: str | None = None,
        post_push_tag: str = HEAD_SHA,
        previous_commit: str = PREVIOUS_COMMIT,
        previous_tree: str = "tree-stable",
        head_tree: str = "tree-stable",
        create_error: str | None = None,
        push_error: str | None = None,
        probe_error: str | None = None,
        probe_value: str | None = None,
        cleanup_error: str | None = None,
        local_tag: str | None = None,
        runner_oserrors: dict[tuple[str, ...], list[str | None]] | None = None,
    ) -> None:
        self.runner = _ScriptedGitRunner([], local_tag=local_tag, runner_oserrors=runner_oserrors)
        self.branch_reads = list(branch_reads)
        self.target_tag = target_tag
        self.local_tag = local_tag
        self.post_push_tag = post_push_tag
        self.previous_commit = previous_commit
        self.previous_tree = previous_tree
        self.head_tree = head_tree
        self.create_error = create_error
        self.push_error = push_error
        self.probe_error = probe_error
        self.probe_value = probe_value
        self.cleanup_error = cleanup_error
        self.push_attempted = False
        self.events: list[tuple[object, ...]] = []

    def resolve_remote_ref(
        self,
        remote: str,
        ref: str,
        path: Path | None = None,
        *,
        runner: object,
    ) -> str:
        assert runner is self.runner
        self.runner.run(["ls-remote", "--heads", remote, ref])
        self.events.append(("remote-ref", remote, ref))
        if ref == BRANCH:
            return self.branch_reads.pop(0)
        if ref == TAG:
            if self.push_attempted:
                if self.probe_error is not None:
                    raise publish_module.GitError(self.probe_error)
                if self.probe_value is not None:
                    return self.probe_value
            return self.target_tag if self.target_tag is not None else ""
        if ref == f"{TAG}^{{}}":
            return self.post_push_tag
        raise AssertionError(f"unexpected remote ref: {ref}")

    def get_local_tag_commit(
        self,
        tag: str,
        path: Path | None = None,
        *,
        runner: object,
    ) -> str | None:
        assert runner is self.runner
        self.events.append(("local-tag", tag))
        if tag == PREVIOUS_TAG:
            return self.previous_commit
        if tag == TAG:
            return self.local_tag
        raise AssertionError(f"unexpected local tag: {tag}")

    def get_tree_sha(
        self,
        commit: str,
        path: Path | None = None,
        *,
        runner: object,
    ) -> str:
        assert runner is self.runner
        self.runner.run(["rev-parse", f"{commit}^{{tree}}"])
        self.events.append(("tree", commit))
        if commit == PREVIOUS_COMMIT:
            return self.previous_tree
        if commit == HEAD_SHA:
            return self.head_tree
        raise AssertionError(f"unexpected tree lookup: {commit}")

    def create_annotated_tag(
        self,
        tag: str,
        commit: str,
        path: Path | None = None,
        *,
        runner: object,
    ) -> None:
        assert runner is self.runner
        self.runner.run(["tag", "--annotate", tag, commit, "--message", tag])
        self.events.append(("create-tag", tag, commit))
        if self.create_error is not None:
            raise publish_module.GitError(self.create_error)

    def push_tag(
        self,
        tag: str,
        remote: str = "origin",
        path: Path | None = None,
        *,
        refspec: str | None = None,
        runner: object,
    ) -> None:
        assert runner is self.runner
        self.push_attempted = True
        self.runner.run(["push", remote, refspec or f"{tag}:refs/tags/{tag}"])
        self.events.append(("push-tag", remote, tag, refspec))
        if self.push_error is not None:
            raise publish_module.GitError(self.push_error)

    def delete_local_tag(
        self,
        tag: str,
        path: Path | None = None,
        *,
        runner: object,
    ) -> None:
        assert runner is self.runner
        self.runner.run(["tag", "--delete", tag])
        self.events.append(("delete-tag", tag))
        if self.cleanup_error is not None:
            raise publish_module.GitError(self.cleanup_error)


def _install_seal_ledger(monkeypatch: pytest.MonkeyPatch, ledger: _SealLedger) -> None:
    """Install every Git seam through the trusted scripted runner."""
    monkeypatch.setattr(
        git_module,
        "resolve_remote_ref",
        ledger.resolve_remote_ref,
        raising=False,
    )
    monkeypatch.setattr(git_module, "get_tree_sha", ledger.get_tree_sha, raising=False)
    monkeypatch.setattr(
        git_module,
        "get_local_tag_commit",
        ledger.get_local_tag_commit,
        raising=False,
    )
    monkeypatch.setattr(
        git_module,
        "create_annotated_tag",
        ledger.create_annotated_tag,
        raising=False,
    )
    monkeypatch.setattr(git_module, "push_tag", ledger.push_tag, raising=False)
    monkeypatch.setattr(
        git_module,
        "delete_local_tag",
        ledger.delete_local_tag,
        raising=False,
    )
    monkeypatch.setattr(git_module, "resolve_split_branch", lambda name: BRANCH)
    monkeypatch.setattr(
        git_module,
        "resolve_module_path",
        lambda name: f"quickscale_modules/{name}",
    )


class TestSealLocalTagPrimitives:
    def _assert_call_ledger(
        self,
        runner: _ScriptedGitRunner,
        expected_args: list[tuple[str, ...]],
    ) -> None:
        assert [call[0] for call in runner.calls] == expected_args
        assert all(
            call[1]
            == {
                "cwd": core_module._REPO_ROOT,
                "capture_output": True,
                "text": True,
            }
            for call in runner.calls
        )

    def test_absent_tag_is_only_returned_for_show_ref_status_one(self) -> None:
        runner = _ScriptedGitRunner([_GitResponse(returncode=1, stdout="unexpected")])

        assert publish_module.get_local_tag_commit(TAG, runner=runner) is None

        self._assert_call_ledger(
            runner,
            [("show-ref", "--verify", "--quiet", f"refs/tags/{TAG}")],
        )

    @pytest.mark.parametrize(
        ("description", "ref_object", "commit"),
        [
            ("lightweight", HEAD_SHA, HEAD_SHA),
            ("annotated", "c" * 40, OTHER_SHA),
        ],
    )
    def test_present_tag_is_peeled_to_commit(
        self,
        description: str,
        ref_object: str,
        commit: str,
    ) -> None:
        del description
        runner = _ScriptedGitRunner(
            [
                _GitResponse(stdout=ref_object),
                _GitResponse(stdout=f"{commit}\n"),
            ]
        )

        assert publish_module.get_local_tag_commit(TAG, runner=runner) == commit

        self._assert_call_ledger(
            runner,
            [
                ("show-ref", "--verify", "--quiet", f"refs/tags/{TAG}"),
                ("rev-parse", "--verify", f"refs/tags/{TAG}^{{commit}}"),
            ],
        )

    @pytest.mark.parametrize(
        "responses",
        [
            [_GitResponse(returncode=2, stderr="show-ref failed")],
            [_GitResponse(), _GitResponse(returncode=1, stderr="rev-parse failed")],
            [_GitResponse(), _GitResponse(returncode=128, stderr="rev-parse failed")],
        ],
    )
    def test_operational_lookup_failures_raise(self, responses: list[_GitResponse]) -> None:
        runner = _ScriptedGitRunner(responses)

        with pytest.raises(publish_module.GitError):
            publish_module.get_local_tag_commit(TAG, runner=runner)

    def test_malformed_peeled_commit_raises(self) -> None:
        runner = _ScriptedGitRunner([_GitResponse(), _GitResponse(stdout="not-a-sha\n")])

        with pytest.raises(publish_module.GitError):
            publish_module.get_local_tag_commit(TAG, runner=runner)

    def test_runner_oserror_fails_closed(self) -> None:
        class _FailingRunner:
            def run(self, args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                raise OSError("git executable unavailable")

        with pytest.raises(publish_module.GitError):
            publish_module.get_local_tag_commit(TAG, runner=_FailingRunner())

    def test_annotated_creation_is_non_interactive_and_not_forced(self) -> None:
        runner = _ScriptedGitRunner([])

        publish_module.create_annotated_tag(TAG, HEAD_SHA, runner=runner)

        self._assert_call_ledger(
            runner,
            [("tag", "--annotate", TAG, HEAD_SHA, "--message", TAG)],
        )
        assert "--force" not in runner.calls[0][0]


class TestSealMechanics:
    def test_success_returns_structured_seal_outcome(self, monkeypatch: pytest.MonkeyPatch) -> None:
        ledger = _SealLedger()
        _install_seal_ledger(monkeypatch, ledger)

        outcome = publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)

        assert outcome == publish_module.SealOutcome(
            module=MODULE,
            version=VERSION,
            branch=BRANCH,
            tag=TAG,
            commit=HEAD_SHA,
            pushed=True,
        )

    def test_trusted_runner_propagates_and_reuses_previous_tree_commit(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(post_push_tag=PREVIOUS_COMMIT)
        _install_seal_ledger(monkeypatch, ledger)

        outcome = publish_module._seal_module(
            MODULE,
            VERSION,
            previous_version=PREVIOUS_VERSION,
            runner=ledger.runner,
        )

        assert outcome.commit == PREVIOUS_COMMIT
        assert ledger.events == [
            ("remote-ref", "origin", BRANCH),
            ("local-tag", PREVIOUS_TAG),
            ("tree", PREVIOUS_COMMIT),
            ("tree", HEAD_SHA),
            ("remote-ref", "origin", BRANCH),
            ("remote-ref", "origin", TAG),
            ("local-tag", TAG),
            ("create-tag", TAG, PREVIOUS_COMMIT),
            ("push-tag", "origin", TAG, f"{TAG}:refs/tags/{TAG}"),
            ("remote-ref", "origin", f"{TAG}^{{}}"),
            ("remote-ref", "origin", BRANCH),
        ]
        assert ledger.runner.calls
        assert all(call[1].get("shell") is None for call in ledger.runner.calls)

    def test_absent_target_tag_seals_selected_branch_commit(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(previous_tree="old-tree", head_tree="new-tree")
        _install_seal_ledger(monkeypatch, ledger)

        publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)

        assert ("create-tag", TAG, HEAD_SHA) in ledger.events
        assert sum(event[0] == "push-tag" for event in ledger.events) == 1

    def test_same_target_tag_is_idempotent_and_does_not_mutate(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(target_tag=HEAD_SHA)
        _install_seal_ledger(monkeypatch, ledger)

        publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)

        assert not any(
            event[0] in {"create-tag", "push-tag", "delete-tag"} for event in ledger.events
        )
        assert ("remote-ref", "origin", f"{TAG}^{{}}") not in ledger.events

    def test_cleanup_oserror_is_primary_when_no_operation_failed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A cleanup runner OSError is primary without an earlier Git error."""
        ledger = _SealLedger(
            runner_oserrors={("tag", "--delete", TAG): ["runner cleanup unavailable"]}
        )
        _install_seal_ledger(monkeypatch, ledger)

        original_resolve = ledger.resolve_remote_ref

        def stop_before_verification(
            remote: str,
            ref: str,
            path: Path | None = None,
            *,
            runner: object,
        ) -> str:
            value = original_resolve(remote, ref, path, runner=runner)
            if ref == f"{TAG}^{{}}":
                raise SystemExit("stop before verification")
            return value

        monkeypatch.setattr(git_module, "resolve_remote_ref", stop_before_verification)

        with pytest.raises(publish_module.SealError) as excinfo:
            publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)

        assert str(excinfo.value) == "runner cleanup unavailable"
        assert sum(call[0] == ("tag", "--delete", TAG) for call in ledger.runner.calls) == 1

    def test_conflicting_target_tag_fails_closed_without_moving_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(target_tag=OTHER_SHA)
        _install_seal_ledger(monkeypatch, ledger)

        try:
            result = publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)
        except publish_module.GitError, SystemExit:
            pass
        else:
            assert result is False
        assert not any(
            event[0] in {"create-tag", "push-tag", "delete-tag"} for event in ledger.events
        )

    def test_branch_move_between_precondition_and_push_is_reported_unsealed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(branch_reads=(HEAD_SHA, HEAD_SHA, OTHER_SHA))
        _install_seal_ledger(monkeypatch, ledger)

        try:
            result = publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)
        except publish_module.GitError, SystemExit:
            pass
        else:
            assert result is False
        assert ("create-tag", TAG, HEAD_SHA) in ledger.events
        assert ("push-tag", "origin", TAG, f"{TAG}:refs/tags/{TAG}") in ledger.events
        assert sum(event[0] == "delete-tag" for event in ledger.events) == 1

    def test_branch_move_at_immediate_precondition_stops_before_mutation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(branch_reads=(HEAD_SHA, OTHER_SHA, OTHER_SHA))
        _install_seal_ledger(monkeypatch, ledger)

        try:
            result = publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)
        except publish_module.GitError, SystemExit:
            pass
        else:
            assert result is False
        assert not any(event[0] in {"create-tag", "push-tag"} for event in ledger.events)

    def test_local_conflicting_tag_fails_closed_without_remote_mutation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(local_tag=OTHER_SHA)
        _install_seal_ledger(monkeypatch, ledger)

        try:
            result = publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)
        except publish_module.GitError, SystemExit:
            pass
        else:
            assert result is False
        assert not any(
            event[0] in {"create-tag", "push-tag", "delete-tag"} for event in ledger.events
        )

    def test_post_push_peeled_tag_mismatch_fails_closed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(post_push_tag=OTHER_SHA)
        _install_seal_ledger(monkeypatch, ledger)

        with pytest.raises((publish_module.GitError, SystemExit)):
            publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)
        assert ("push-tag", "origin", TAG, f"{TAG}:refs/tags/{TAG}") in ledger.events
        assert ("delete-tag", TAG) in ledger.events

    def test_push_failure_cleans_up_local_tag_and_stops(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(push_error="remote rejected tag")
        _install_seal_ledger(monkeypatch, ledger)

        with pytest.raises((publish_module.GitError, SystemExit)):
            publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)
        assert ("create-tag", TAG, HEAD_SHA) in ledger.events
        assert ("delete-tag", TAG) in ledger.events

    def test_create_failure_is_primary_and_cleanup_is_attempted(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(create_error="local tag creation failed")
        _install_seal_ledger(monkeypatch, ledger)

        with pytest.raises(publish_module.SealError) as excinfo:
            publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)

        assert "local tag creation failed" in str(excinfo.value)
        assert not any(event[0] == "push-tag" for event in ledger.events)
        assert sum(event[0] == "delete-tag" for event in ledger.events) == 1

    def test_create_failure_keeps_primary_when_cleanup_fails(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(
            create_error="local tag creation failed",
            cleanup_error="local tag deletion failed",
        )
        _install_seal_ledger(monkeypatch, ledger)

        with pytest.raises(publish_module.SealError) as excinfo:
            publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)

        assert str(excinfo.value).startswith("local tag creation failed")
        assert "local tag creation failed" in str(excinfo.value)
        assert "local cleanup also failed: local tag deletion failed" in str(excinfo.value)
        assert excinfo.value.cleanup_error == "local tag deletion failed"
        assert not any(event[0] == "push-tag" for event in ledger.events)
        assert sum(event[0] == "delete-tag" for event in ledger.events) == 1

    def test_push_failure_keeps_primary_when_remote_probe_fails(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(push_error="remote rejected tag", probe_error="probe unavailable")
        _install_seal_ledger(monkeypatch, ledger)

        with pytest.raises(publish_module.SealError) as excinfo:
            publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)

        assert "Tag push failed" in str(excinfo.value)
        assert "remote rejected tag" in str(excinfo.value)
        assert "remote tag probe failed: probe unavailable" in str(excinfo.value)
        assert excinfo.value.cleanup_error is None
        assert sum(event[0] == "delete-tag" for event in ledger.events) == 1

    @pytest.mark.parametrize(
        ("runner_oserrors", "push_error", "expected_message"),
        [
            pytest.param(
                {
                    ("tag", "--annotate", TAG, HEAD_SHA, "--message", TAG): [
                        "runner create unavailable"
                    ]
                },
                None,
                "runner create unavailable",
                id="creation",
            ),
            pytest.param(
                {("push", "origin", f"{TAG}:refs/tags/{TAG}"): ["runner push unavailable"]},
                None,
                "runner push unavailable",
                id="push",
            ),
            pytest.param(
                {
                    ("ls-remote", "--heads", "origin", TAG): [
                        None,
                        "runner probe unavailable",
                    ]
                },
                "remote rejected tag",
                "remote tag probe failed: runner probe unavailable",
                id="diagnostic-probe",
            ),
            pytest.param(
                {
                    ("ls-remote", "--heads", "origin", f"{TAG}^{{}}"): [
                        "runner peeled verification unavailable"
                    ]
                },
                None,
                "runner peeled verification unavailable",
                id="peeled-verification",
            ),
            pytest.param(
                {
                    ("ls-remote", "--heads", "origin", BRANCH): [
                        None,
                        None,
                        "runner branch verification unavailable",
                    ]
                },
                None,
                "runner branch verification unavailable",
                id="branch-verification",
            ),
        ],
    )
    def test_runner_oserror_matrix_preserves_cleanup_obligation(
        self,
        runner_oserrors: dict[tuple[str, ...], list[str | None]],
        push_error: str | None,
        expected_message: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Runner failures after tag absence always attempt local cleanup once."""
        ledger = _SealLedger(runner_oserrors=runner_oserrors, push_error=push_error)
        _install_seal_ledger(monkeypatch, ledger)

        with pytest.raises(publish_module.SealError) as excinfo:
            publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)

        assert expected_message in str(excinfo.value)
        assert sum(event[0] == "delete-tag" for event in ledger.events) == 1

    def test_runner_oserror_cleanup_failure_keeps_primary_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A deletion OSError is secondary to the post-verification failure."""
        ledger = _SealLedger(
            post_push_tag=OTHER_SHA,
            runner_oserrors={("tag", "--delete", TAG): ["runner cleanup unavailable"]},
        )
        _install_seal_ledger(monkeypatch, ledger)

        with pytest.raises(publish_module.SealError) as excinfo:
            publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)

        assert str(excinfo.value).startswith("Remote tag")
        assert "runner cleanup unavailable" in str(excinfo.value)
        assert excinfo.value.cleanup_error == "runner cleanup unavailable"
        assert sum(call[0] == ("tag", "--delete", TAG) for call in ledger.runner.calls) == 1

    def test_malformed_remote_probe_keeps_primary_and_cleans_up(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(push_error="remote rejected tag", probe_value="ambiguous")
        _install_seal_ledger(monkeypatch, ledger)

        with pytest.raises(publish_module.SealError) as excinfo:
            publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)

        assert "Tag push failed" in str(excinfo.value)
        assert "remote rejected tag" in str(excinfo.value)
        assert "Malformed remote tag probe" in str(excinfo.value)
        assert sum(event[0] == "delete-tag" for event in ledger.events) == 1

    def test_remote_conflict_after_push_failure_is_secondary_to_primary(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(push_error="remote rejected tag", probe_value=OTHER_SHA)
        _install_seal_ledger(monkeypatch, ledger)

        with pytest.raises(publish_module.SealError) as excinfo:
            publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)

        assert str(excinfo.value).startswith("Tag push failed")
        assert "remote rejected tag" in str(excinfo.value)
        assert "remote tag probe found conflicting commit" in str(excinfo.value)
        assert sum(event[0] == "delete-tag" for event in ledger.events) == 1

    def test_cleanup_failure_is_secondary_to_push_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger = _SealLedger(
            push_error="remote rejected tag",
            cleanup_error="local tag deletion failed",
        )
        _install_seal_ledger(monkeypatch, ledger)

        with pytest.raises(publish_module.SealError) as excinfo:
            publish_module._seal_module(MODULE, VERSION, runner=ledger.runner)

        assert str(excinfo.value).startswith("Tag push failed")
        assert "remote rejected tag" in str(excinfo.value)
        assert "local cleanup also failed: local tag deletion failed" in str(excinfo.value)
        assert excinfo.value.cleanup_error == "local tag deletion failed"
        assert sum(event[0] == "delete-tag" for event in ledger.events) == 1

    def test_batch_stops_on_first_failure_and_reports_cumulative_proof(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        calls: list[str] = []

        def fake_seal(
            module: str,
            version: str,
            *,
            previous_version: str | None = None,
            runner: object,
        ) -> None:
            calls.append(module)
            if module == "module_01":
                raise publish_module.GitError("planned failure")

        monkeypatch.setattr(seal_module, "_seal_module", fake_seal, raising=False)
        monkeypatch.setattr(
            core_module,
            "_list_modules",
            lambda: ["module_00", "module_01", "module_02"],
        )

        with pytest.raises((publish_module.GitError, SystemExit)):
            publish_module._seal_all(VERSION, runner=object())

        assert calls == ["module_00", "module_01"]
        assert "module_00" in capsys.readouterr().out


def _disable_split_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep status tests hermetic: splits are faked, never cached on disk."""
    monkeypatch.setattr(git_module, "resolve_head_commit", lambda runner: HEAD_SHA)
    monkeypatch.setattr(git_module, "resolve_split_cache_dir", lambda head_sha, runner: None)


def _patch_status_remote_batch(
    monkeypatch: pytest.MonkeyPatch,
    *,
    tags: dict[str, str],
    branches: dict[str, str],
    calls: list[list[str]] | None = None,
) -> None:
    """Replace the collector's single batched remote read with fixed maps."""

    def batch(
        version: str, modules: list[str], *, runner: object
    ) -> tuple[dict[str, str], dict[str, str]]:
        del version, runner
        if calls is not None:
            calls.append(list(modules))
        return tags, branches

    monkeypatch.setattr(git_module, "resolve_remote_seal_refs", batch)


def _patch_status_surroundings(monkeypatch: pytest.MonkeyPatch, names: list[str]) -> None:
    """Neutralize provenance/warning/inventory seams for one status pass."""
    monkeypatch.setattr(core_module, "_list_modules", lambda: names)
    monkeypatch.setattr(git_module, "_warn_uncommitted_changes", lambda runner: None)
    monkeypatch.setattr(
        status_module,
        "_show_provenance_diagnostics",
        lambda runner: True,
    )
    monkeypatch.setattr(
        git_module,
        "resolve_module_path",
        lambda module: f"quickscale_modules/{module}",
    )


class TestSealCliAndStatus:
    @pytest.mark.parametrize("action", ["--seal", "--seal-all"])
    def test_seal_dispatch_rejects_version_mismatch_before_release_path(
        self,
        action: str,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Binds both seal dispatches before gates or remote work."""
        (tmp_path / "VERSION").write_text("0.87.0\n")
        (tmp_path / "quickscale_modules").mkdir()
        _patch_selector_surroundings(tmp_path, monkeypatch)
        calls: list[str] = []
        monkeypatch.setattr(
            publish_module, "_run_release_gates", lambda runner: calls.append("gate")
        )
        monkeypatch.setattr(
            publish_module,
            "_require_authoritative_module",
            lambda module: calls.append("inventory"),
        )
        monkeypatch.setattr(publish_module, "_list_modules", lambda: ["auth"])
        monkeypatch.setattr(publish_module, "_confirm_uncommitted_changes", lambda runner: True)
        monkeypatch.setattr(
            publish_module, "_invoke_seal_module", lambda *args, **kwargs: calls.append("mutation")
        )
        monkeypatch.setattr(
            publish_module, "_seal_all", lambda *args, **kwargs: calls.append("mutation")
        )
        monkeypatch.setattr(
            sys,
            "argv",
            ["publish_module.py", "auth", action, "--version", VERSION]
            if action == "--seal"
            else ["publish_module.py", action, "--version", VERSION],
        )

        with pytest.raises(SystemExit) as excinfo:
            publish_module.main()

        assert excinfo.value.code == 1
        output = capsys.readouterr().out
        assert "requested 0.88.0" in output
        assert "repository VERSION 0.87.0" in output
        assert calls == []

    @pytest.mark.parametrize("action", ["--seal", "--seal-all"])
    def test_matching_seal_dispatch_reaches_existing_gate(
        self,
        action: str,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Does not bypass the existing release-authority gate sentinel."""
        (tmp_path / "VERSION").write_text(f"{VERSION}\n")
        (tmp_path / "quickscale_modules").mkdir()
        _patch_selector_surroundings(tmp_path, monkeypatch)
        calls: list[str] = []
        monkeypatch.setattr(
            publish_module, "_run_release_gates", lambda runner: calls.append("gate")
        )
        monkeypatch.setattr(publish_module, "_require_authoritative_module", lambda module: None)
        monkeypatch.setattr(publish_module, "_list_modules", lambda: ["auth"])
        monkeypatch.setattr(publish_module, "_confirm_uncommitted_changes", lambda runner: True)
        monkeypatch.setattr(
            publish_module, "_invoke_seal_module", lambda *args, **kwargs: calls.append("mutation")
        )
        monkeypatch.setattr(
            publish_module, "_seal_all", lambda *args, **kwargs: calls.append("mutation")
        )
        monkeypatch.setattr(publish_module, "_show_status", lambda *args, **kwargs: True)
        monkeypatch.setattr(
            sys,
            "argv",
            ["publish_module.py", "auth", action, "--version", VERSION]
            if action == "--seal"
            else ["publish_module.py", action, "--version", VERSION],
        )

        publish_module.main()

        assert calls[0] == "gate"

    def test_parser_exposes_seal_modes_and_version_contract(self) -> None:
        parser = publish_module._build_parser()
        args = parser.parse_args(
            [
                MODULE,
                "--seal",
                "--version",
                VERSION,
                "--previous-version",
                PREVIOUS_VERSION,
            ]
        )
        assert args.seal is True
        assert args.version == VERSION
        assert args.previous_version == PREVIOUS_VERSION

    def test_seal_cli_checks_release_authority_before_mutation(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "quickscale_modules").mkdir()
        (tmp_path / "VERSION").write_text(f"{VERSION}\n")
        runner = object()
        calls: list[str] = []
        monkeypatch.setattr(core_module, "_REPO_ROOT", tmp_path)
        monkeypatch.setattr(
            publish_module, "build_publication_git_runner", lambda executable: runner
        )
        monkeypatch.setattr(publish_module, "is_git_repo", lambda path, runner: True)
        monkeypatch.setattr(
            publish_module_impl,
            "_check_release_authoritative",
            lambda _active_runner: (_ for _ in ()).throw(
                publish_module.GitError("not authoritative")
            ),
        )
        monkeypatch.setattr(
            seal_module,
            "_seal_module",
            lambda *args, **kwargs: calls.append("seal"),
            raising=False,
        )
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "publish_module.py",
                MODULE,
                "--seal",
                "--version",
                VERSION,
            ],
        )

        with pytest.raises(SystemExit) as excinfo:
            publish_module.main()
        assert excinfo.value.code == 1
        assert calls == []

    def test_status_emits_twelve_sealed_version_rows(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        names = [f"module_{index:02d}" for index in range(12)]
        batch_calls: list[list[str]] = []
        _patch_status_surroundings(monkeypatch, names)
        _disable_split_cache(monkeypatch)
        _patch_status_remote_batch(
            monkeypatch,
            tags=dict.fromkeys(names, HEAD_SHA),
            branches=dict.fromkeys(names, HEAD_SHA),
            calls=batch_calls,
        )
        monkeypatch.setattr(
            git_module,
            "_get_local_split_sha",
            lambda path, runner: HEAD_SHA,
        )
        monkeypatch.setattr(
            git_module,
            "get_tree_sha",
            lambda commit, path=None, *, runner: "shared-tree",
        )

        publish_module._show_status(object(), version=VERSION)
        output = capsys.readouterr().out
        assert f"sealed@{VERSION}" in output
        assert all(name in output for name in names)
        # Branches and seal tags for the whole pass come from one batched read.
        assert batch_calls == [names]

    def test_status_offers_paste_ready_publish_command_with_observed_sha(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """
        An outdated module gets a live-observed 40-hex SHA, not the stale published one.

        A local or remote-tracking branch can be stale; pasting its SHA would
        satisfy the wrong lease.  The offered command must carry the live
        ``ls-remote`` value used to derive publication status.
        """
        stale_sha = "b" * 40
        _patch_status_surroundings(monkeypatch, ["auth"])
        _disable_split_cache(monkeypatch)
        _patch_status_remote_batch(
            monkeypatch,
            tags={"auth": ""},
            branches={"auth": HEAD_SHA},
        )
        monkeypatch.setattr(
            git_module,
            "_get_local_split_sha",
            lambda path, runner: stale_sha,
        )

        publish_module._show_status(object(), version=VERSION)
        output = capsys.readouterr().out

        assert f"make publish-module MODULE=auth EXPECTED_REMOTE_SHA={HEAD_SHA}" in output
        assert f"EXPECTED_REMOTE_SHA={stale_sha}" not in output

    def test_status_degrades_when_remote_branch_cannot_be_observed(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """No origin or no network is distinct from a confirmed absent branch."""
        _patch_status_surroundings(monkeypatch, ["auth"])
        _disable_split_cache(monkeypatch)

        def fail_batch(*args: object, **kwargs: object) -> tuple[dict[str, str], dict[str, str]]:
            raise git_module.GitError("origin unreachable")

        monkeypatch.setattr(git_module, "resolve_remote_seal_refs", fail_batch)
        monkeypatch.setattr(
            git_module,
            "_get_local_split_sha",
            lambda path, runner: HEAD_SHA,
        )
        monkeypatch.setattr(
            git_module,
            "_observe_remote_branch_sha",
            lambda module, runner: None,
        )

        def fail_tag_resolve(remote: str, ref: str, **kwargs: object) -> str:
            del remote, ref, kwargs
            raise git_module.GitError("origin unreachable")

        monkeypatch.setattr(git_module, "resolve_remote_ref", fail_tag_resolve)

        publish_module._show_status(object(), version=VERSION)
        output = capsys.readouterr().out

        assert "remote state unobservable" in output
        assert "Unobservable split branches: auth" in output
        assert "Unpublished split branches" not in output
        assert "could not observe" in output
        assert "Restore remote access" in output

    @pytest.mark.parametrize("is_authoritative", [True, False])
    def test_status_reports_confirmed_absence_without_unusable_publish_commands(
        self,
        is_authoritative: bool,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr(core_module, "_list_modules", lambda: ["auth"])
        monkeypatch.setattr(git_module, "_warn_uncommitted_changes", lambda runner: None)
        monkeypatch.setattr(
            status_module,
            "_show_provenance_diagnostics",
            lambda runner: is_authoritative,
        )
        monkeypatch.setattr(
            git_module,
            "resolve_module_path",
            lambda module: f"quickscale_modules/{module}",
        )
        _disable_split_cache(monkeypatch)
        _patch_status_remote_batch(
            monkeypatch,
            tags={"auth": ""},
            branches={"auth": ""},
        )
        monkeypatch.setattr(
            git_module,
            "_get_local_split_sha",
            lambda path, runner: HEAD_SHA,
        )

        publish_module._show_status(object(), version=VERSION)
        output = capsys.readouterr().out

        assert "unpublished (local" in output
        assert "remote branch now: absent" in output
        assert "confirmed absent branch is not publication authorization" in output
        assert "make publish-modules" not in output
        assert "EXPECTED_REMOTE_SHA=" not in output
        if not is_authoritative:
            assert "Tag HEAD to match VERSION" in output

    def test_status_accepts_lightweight_direct_target_fallback(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Status accepts a direct target when no peeled record exists."""
        calls: list[str] = []
        monkeypatch.setattr(git_module, "resolve_split_tag", lambda module, version: TAG)

        def resolve_direct_target(
            remote: str,
            ref: str,
            *,
            runner: publish_module.GitRunner,
        ) -> str:
            del remote, runner
            calls.append(ref)
            return HEAD_SHA

        monkeypatch.setattr(
            git_module,
            "resolve_remote_ref",
            resolve_direct_target,
        )
        monkeypatch.setattr(
            git_module,
            "get_tree_sha",
            lambda commit, path=None, *, runner: "shared-tree",
        )

        runner = publish_module.GitRunner(executable="git", env={})
        assert publish_module._get_module_seal_state(MODULE, VERSION, HEAD_SHA, runner) == (
            f"sealed@{VERSION}"
        )
        assert calls == [TAG]

    def test_seal_all_stops_without_calling_later_modules(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[str] = []
        monkeypatch.setattr(
            core_module,
            "_list_modules",
            lambda: ["module_00", "module_01", "module_02"],
        )

        def fake_seal(
            module: str,
            version: str,
            *,
            previous_version: str | None,
            runner: object,
        ) -> None:
            calls.append(module)
            if module == "module_01":
                raise publish_module.GitError("stop")

        monkeypatch.setattr(seal_module, "_seal_module", fake_seal, raising=False)
        with pytest.raises((publish_module.GitError, SystemExit)):
            publish_module._seal_all(VERSION, runner=object())
        assert calls == ["module_00", "module_01"]


class _CommitTypeRunner:
    """Thread-safe runner answering ``cat-file -t`` with a fixed object type."""

    def __init__(self, kind: str = "commit") -> None:
        self.kind = kind
        self.calls: list[tuple[str, ...]] = []
        self._lock = threading.Lock()

    def run(self, args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        del kwargs
        with self._lock:
            self.calls.append(tuple(args))
        return subprocess.CompletedProcess(
            args=["git", *args], returncode=0, stdout=f"{self.kind}\n", stderr=""
        )


class TestStatusParallelAndCache:
    """Status splits run concurrently; rows stay in frozen module order."""

    def test_splits_run_in_parallel_and_rows_keep_module_order(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        names = ["auth", "blog", "crm"]
        _patch_status_surroundings(monkeypatch, names)
        _disable_split_cache(monkeypatch)
        _patch_status_remote_batch(
            monkeypatch,
            tags=dict.fromkeys(names, ""),
            branches=dict.fromkeys(names, HEAD_SHA),
        )
        # A barrier proves overlap: a serial pass would time out on it.  The
        # reverse delays make later modules finish first.
        barrier = threading.Barrier(len(names))
        delays = {
            "quickscale_modules/auth": 0.3,
            "quickscale_modules/blog": 0.15,
            "quickscale_modules/crm": 0.0,
        }
        split_calls: list[str] = []

        def fake_split(path: str, runner: object) -> str:
            del runner
            barrier.wait(timeout=10)
            time.sleep(delays[path])
            split_calls.append(path)
            return HEAD_SHA

        monkeypatch.setattr(git_module, "_get_local_split_sha", fake_split)
        # Control the worker budget instead of depending on the host's CPUs.
        monkeypatch.setattr(os, "cpu_count", lambda: len(names))

        publish_module._show_status(object(), version=VERSION)

        output = capsys.readouterr().out
        assert sorted(split_calls) == sorted(delays)
        positions = [output.index(name) for name in names]
        assert positions == sorted(positions)

    def test_split_cache_reused_on_same_commit_and_missed_on_new_commit(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        names = ["auth", "blog"]
        _patch_status_surroundings(monkeypatch, names)
        _patch_status_remote_batch(
            monkeypatch,
            tags=dict.fromkeys(names, ""),
            branches={
                "auth": HEAD_SHA,
                "blog": OTHER_SHA,
            },
        )
        splits_by_path = {
            "quickscale_modules/auth": HEAD_SHA,
            "quickscale_modules/blog": OTHER_SHA,
        }
        trees_by_sha = {
            HEAD_SHA: "tree:quickscale_modules/auth",
            OTHER_SHA: "tree:quickscale_modules/blog",
        }
        split_calls: list[str] = []

        def fake_split(path: str, runner: object) -> str:
            del runner
            split_calls.append(path)
            return splits_by_path[path]

        monkeypatch.setattr(git_module, "_get_local_split_sha", fake_split)
        monkeypatch.setattr(
            git_module,
            "get_path_tree_sha",
            lambda path, *args, **kwargs: f"tree:{path}",
        )
        monkeypatch.setattr(
            git_module,
            "get_tree_sha",
            lambda commit, path=None, **kwargs: trees_by_sha[commit],
        )
        cache_root = tmp_path / "split-cache"
        head = {"sha": HEAD_SHA}
        monkeypatch.setattr(git_module, "resolve_head_commit", lambda runner: head["sha"])
        monkeypatch.setattr(
            git_module,
            "resolve_split_cache_dir",
            lambda head_sha, runner: cache_root / head_sha,
        )
        runner = _CommitTypeRunner()
        # An undecodable entry is a miss: the first pass recomputes and finishes.
        auth_cache_dir = cache_root / HEAD_SHA
        auth_cache_dir.mkdir(parents=True)
        (
            auth_cache_dir / git_module._split_cache_key(HEAD_SHA, "quickscale_modules/auth")
        ).write_bytes(b"\xff\xfe\n")

        publish_module._show_status(runner, version=VERSION)
        first_output = capsys.readouterr().out
        assert len(split_calls) == 2
        assert "up to date" in first_output

        # Same commit: verified cache entries replace every split.
        publish_module._show_status(runner, version=VERSION)
        second_output = capsys.readouterr().out
        assert len(split_calls) == 2
        assert "up to date" in second_output

        # A different source commit never reuses the previous commit's entries.
        head["sha"] = PREVIOUS_COMMIT
        publish_module._show_status(runner, version=VERSION)
        capsys.readouterr()
        assert len(split_calls) == 4

    def test_split_cache_rejects_corrupt_and_wrong_tree_entries(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        module_path = "quickscale_modules/auth"
        cache_file = cache_dir / git_module._split_cache_key(HEAD_SHA, module_path)
        trees_by_sha = {HEAD_SHA: "tree:quickscale_modules/auth", OTHER_SHA: "other-tree"}
        monkeypatch.setattr(
            git_module,
            "get_path_tree_sha",
            lambda path, *args, **kwargs: "tree:quickscale_modules/auth",
        )
        monkeypatch.setattr(
            git_module,
            "get_tree_sha",
            lambda commit, path=None, **kwargs: trees_by_sha[commit],
        )

        commit_runner = _CommitTypeRunner()

        cache_file.write_text("not-a-sha\n", encoding="utf-8")
        assert (
            git_module.read_cached_split_sha(cache_dir, HEAD_SHA, module_path, runner=commit_runner)
            is None
        )

        cache_file.write_bytes(b"\xff\xfe\n")
        assert (
            git_module.read_cached_split_sha(cache_dir, HEAD_SHA, module_path, runner=commit_runner)
            is None
        )

        cache_file.write_text(f"{OTHER_SHA}\n", encoding="utf-8")
        assert (
            git_module.read_cached_split_sha(cache_dir, HEAD_SHA, module_path, runner=commit_runner)
            is None
        )

        # A bare tree SHA equals its own tree but is not a split commit.
        cache_file.write_text(f"{HEAD_SHA}\n", encoding="utf-8")
        assert (
            git_module.read_cached_split_sha(
                cache_dir, HEAD_SHA, module_path, runner=_CommitTypeRunner("tree")
            )
            is None
        )
        assert (
            git_module.read_cached_split_sha(cache_dir, HEAD_SHA, module_path, runner=commit_runner)
            == HEAD_SHA
        )

    def test_resolve_head_commit_validates_runner_output(self) -> None:
        runner = _ScriptedGitRunner([_GitResponse(stdout=f"{HEAD_SHA}\n")])
        assert git_module.resolve_head_commit(runner) == HEAD_SHA
        assert runner.calls[0][0] == ("rev-parse", "HEAD")

        failing = _ScriptedGitRunner([_GitResponse(returncode=128, stderr="no HEAD")])
        with pytest.raises(git_module.GitError):
            git_module.resolve_head_commit(failing)

        ambiguous = _ScriptedGitRunner([_GitResponse(stdout=f"{HEAD_SHA}\n{OTHER_SHA}\n")])
        with pytest.raises(git_module.GitError):
            git_module.resolve_head_commit(ambiguous)

    def test_resolve_split_cache_dir_uses_git_common_dir(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(core_module, "_REPO_ROOT", tmp_path)

        relative = _ScriptedGitRunner([_GitResponse(stdout=".git\n")])
        assert git_module.resolve_split_cache_dir(HEAD_SHA, relative) == (
            tmp_path / ".git" / "quickscale-split-cache" / HEAD_SHA
        )
        assert relative.calls[0][0] == ("rev-parse", "--git-common-dir")

        common = tmp_path / "common"
        absolute = _ScriptedGitRunner([_GitResponse(stdout=f"{common}\n")])
        assert git_module.resolve_split_cache_dir(HEAD_SHA, absolute) == (
            common / "quickscale-split-cache" / HEAD_SHA
        )

        failing = _ScriptedGitRunner([_GitResponse(returncode=128, stderr="not a repo")])
        assert git_module.resolve_split_cache_dir(HEAD_SHA, failing) is None

        unused = _ScriptedGitRunner([])
        assert git_module.resolve_split_cache_dir("not-a-sha", unused) is None
        assert unused.calls == []


def _run_cli_with_bootstrap_sentinel(
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
) -> tuple[int, list[str], list[str]]:
    """Run ``main`` while making runner and inventory bootstrap observable."""
    bootstrap_calls: list[str] = []
    inventory_calls: list[str] = []

    def bootstrap_sentinel(git_executable: str | None) -> object:
        del git_executable
        bootstrap_calls.append("build_publication_git_runner")
        return object()

    def inventory_sentinel() -> list[str]:
        inventory_calls.append("_list_modules")
        return []

    monkeypatch.setattr(publish_module, "build_publication_git_runner", bootstrap_sentinel)
    monkeypatch.setattr(publish_module, "_list_modules", inventory_sentinel)
    monkeypatch.setattr(sys, "argv", ["publish_module.py", *argv])

    with pytest.raises(SystemExit) as excinfo:
        publish_module.main()
    code = excinfo.value.code
    assert isinstance(code, int)
    return code, bootstrap_calls, inventory_calls


def _run_direct_publish_with_path_sentinels(
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
) -> tuple[int, list[str]]:
    """Run a direct publish while observing every post-argument-validation seam."""
    reached: list[str] = []
    monkeypatch.setattr(
        publish_module,
        "build_publication_git_runner",
        lambda git_executable: reached.append("build_publication_git_runner"),
    )
    monkeypatch.setattr(publish_module, "_list_modules", lambda: reached.append("inventory"))
    for name in (
        "_run_release_gates",
        "_confirm_uncommitted_changes",
        "_maybe_clean_subtree_cache",
        "_publish_module",
    ):
        monkeypatch.setattr(
            publish_module,
            name,
            lambda *args, _name=name, **kwargs: reached.append(_name),
        )
    monkeypatch.setattr(sys, "argv", ["publish_module.py", *argv])

    with pytest.raises(SystemExit) as excinfo:
        publish_module.main()
    code = excinfo.value.code
    assert isinstance(code, int)
    return code, reached


class TestCliArgumentMatrix:
    @pytest.mark.parametrize(
        "argv",
        [
            [MODULE, "--expected-remote-sha", "ABSENT"],
            ["--expected-remote-sha", "ABSENT", MODULE],
            [MODULE, "--clean", "--expected-remote-sha", "ABSENT"],
            [MODULE, "--expected-remote-sha", "ABSENT", "--clean"],
            ["--clean", MODULE, "--expected-remote-sha", "ABSENT"],
            [MODULE, "--expected-remote-sha", "ABSENT", "--git-executable", "/usr/bin/git"],
            ["--git-executable", "/usr/bin/git", MODULE, "--expected-remote-sha", "ABSENT"],
            [
                MODULE,
                "--clean",
                "--git-executable",
                "/usr/bin/git",
                "--expected-remote-sha",
                "ABSENT",
            ],
        ],
    )
    def test_direct_publish_rejects_absent_before_all_bootstrap_and_mutation(
        self,
        argv: list[str],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """The exact-SHA contract rejects ABSENT before every publication seam."""
        code, reached = _run_direct_publish_with_path_sentinels(monkeypatch, argv)
        output = capsys.readouterr().out

        assert code == 1
        assert "Invalid --expected-remote-sha" in output
        assert "ABSENT" in output
        assert "Traceback" not in output
        assert reached == []

    @pytest.mark.parametrize(
        ("argv", "expected_message"),
        [
            (["--status", "--seal"], "not allowed with argument"),
            (["--status", "--seal-all"], "not allowed with argument"),
            (["--seal", "--seal-all"], "not allowed with argument"),
            (
                ["--publish-outdated", "--status"],
                "--publish-outdated is disabled in the publish contract",
            ),
            (
                ["--publish-outdated", "--seal", MODULE, "--version", VERSION],
                "--publish-outdated is disabled in the publish contract",
            ),
            (
                ["--publish-outdated", "--seal-all", "--version", VERSION],
                "--publish-outdated is disabled in the publish contract",
            ),
            (
                ["--publish-outdated", MODULE],
                "--publish-outdated is disabled in the publish contract",
            ),
            (
                ["--publish-outdated", "--clean"],
                "--publish-outdated is disabled in the publish contract",
            ),
            (
                ["--publish-outdated", "--version", VERSION],
                "--publish-outdated is disabled in the publish contract",
            ),
            (
                ["--publish-outdated", "--previous-version", PREVIOUS_VERSION],
                "--publish-outdated is disabled in the publish contract",
            ),
            (
                ["--publish-outdated", "--expected-remote-sha", "a" * 40],
                "--publish-outdated is disabled in the publish contract",
            ),
            (["--status", MODULE], "--status does not accept a module name"),
            (["--status", "--clean"], "--clean is only supported with publish actions"),
            (
                ["--status", "--expected-remote-sha", "a" * 40],
                "--expected-remote-sha is not supported with --status",
            ),
            (
                ["--status", "--previous-version", PREVIOUS_VERSION],
                "--previous-version is only supported with --seal or --seal-all",
            ),
            (["--seal", "--version", VERSION], "--seal requires a module name"),
            (
                [MODULE, "--seal", "--clean", "--version", VERSION],
                "--clean is only supported with publish actions",
            ),
            (
                [MODULE, "--seal", "--version", VERSION, "--expected-remote-sha", "a" * 40],
                "--expected-remote-sha is not supported with --seal",
            ),
            ([MODULE, "--seal"], "--seal requires --version VERSION"),
            (
                ["--seal-all", "--version", VERSION, MODULE],
                "--seal-all does not accept a module name",
            ),
            (["--seal-all"], "--seal-all requires --version VERSION"),
            (
                ["--seal-all", "--version", VERSION, "--clean"],
                "--clean is only supported with publish actions",
            ),
            (
                ["--seal-all", "--version", VERSION, "--expected-remote-sha", "a" * 40],
                "--expected-remote-sha is not supported with --seal-all",
            ),
            (["--clean"], "publish options require a module name"),
            (["--expected-remote-sha", "a" * 40], "publish options require a module name"),
            (
                ["--version", VERSION],
                "--version is only supported with --seal, --seal-all, or --status",
            ),
            (
                ["--previous-version", PREVIOUS_VERSION],
                "--previous-version is only supported with --seal or --seal-all",
            ),
            ([MODULE], "--expected-remote-sha is required for single-module publish"),
            ([MODULE, "--expected-remote-sha", "not-a-sha"], "Invalid --expected-remote-sha"),
        ],
    )
    def test_invalid_action_option_matrix_fails_before_bootstrap(
        self,
        argv: list[str],
        expected_message: str,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Every invalid action/option row is rejected before Git or inventory work."""
        code, bootstrap_calls, inventory_calls = _run_cli_with_bootstrap_sentinel(monkeypatch, argv)
        captured = capsys.readouterr()
        output = captured.out + captured.err

        assert code != 0
        assert expected_message in output
        assert bootstrap_calls == []
        assert inventory_calls == []

        if "--publish-outdated" in argv:
            assert "force-with-lease safety contract" in output
            assert "Traceback" not in output

    def test_publish_outdated_rejected_with_phase4_message(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """The retained regression proves disabled-action precedence and no bootstrap."""
        code, bootstrap_calls, inventory_calls = _run_cli_with_bootstrap_sentinel(
            monkeypatch,
            ["--publish-outdated", "--expected-remote-sha", "a" * 40],
        )
        output = capsys.readouterr().out

        assert code == 1
        assert "--publish-outdated is disabled in the publish contract" in output
        assert "force-with-lease safety contract" in output
        assert "Traceback" not in output
        assert bootstrap_calls == []
        assert inventory_calls == []


def _standalone_make_environment() -> dict[str, str]:
    """Return the environment without an outer Make's flags or target arguments."""
    inherited = {
        "MAKEFLAGS",
        "MFLAGS",
        "MAKELEVEL",
        "MAKEOVERRIDES",
        "GNUMAKEFLAGS",
        "MODULE",
        "VERSION",
        "EXPECTED_REMOTE_SHA",
    }
    return {key: value for key, value in os.environ.items() if key not in inherited}


class TestSealMakeInterfaces:
    @staticmethod
    def _make(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["make", "--no-print-directory", *args],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=False,
            env=_standalone_make_environment(),
        )

    @pytest.mark.parametrize(
        ("make_args", "expected_dispatch"),
        [
            (
                ["-n", "seal-module", "MODULE=auth", "VERSION=0.88.0", "PREVIOUS_VERSION=0.87.0"],
                "scripts/publish_module.sh auth --seal --version 0.88.0 --previous-version 0.87.0",
            ),
            (
                ["-n", "seal-modules", "VERSION=0.88.0", "PREVIOUS_VERSION=0.87.0"],
                "scripts/publish_module.sh --seal-all --version 0.88.0 --previous-version 0.87.0",
            ),
            (
                ["-n", "seal-status", "VERSION=0.88.0"],
                "scripts/publish_module.sh --status --version 0.88.0",
            ),
        ],
    )
    def test_make_seal_interfaces_use_actual_dry_run_dispatch(
        self,
        make_args: list[str],
        expected_dispatch: str,
    ) -> None:
        """GNU Make's expanded recipe is the caller-path oracle."""
        result = self._make(*make_args)
        assert result.returncode == 0, result.stderr
        assert expected_dispatch in result.stdout.splitlines()
        assert "git push --tags" not in result.stdout

    @pytest.mark.parametrize(
        ("make_args", "expected_message"),
        [
            (["seal-module"], "Error: MODULE is required"),
            (["seal-module", "MODULE=auth"], "Error: VERSION is required explicitly"),
            (["seal-modules"], "Error: VERSION is required explicitly"),
            (["seal-status"], "Error: VERSION is required explicitly"),
        ],
    )
    def test_make_seal_guards_fail_before_dispatch(
        self,
        make_args: list[str],
        expected_message: str,
    ) -> None:
        """Missing-variable calls run only their target guard, never the wrapper."""
        result = self._make(*make_args)
        output = result.stdout + result.stderr
        assert result.returncode != 0
        assert expected_message in output
        assert "scripts/publish_module.sh" not in output

    def test_make_harness_isolates_parent_make_arguments(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An outer Make's MODULE cannot satisfy the guards under test."""
        monkeypatch.setenv("MODULE", "blog")
        monkeypatch.setenv("MAKEFLAGS", " -- MODULE=blog")
        for make, target in (
            (self._make, "seal-module"),
            (TestPublishMakeInterfaces._make, "publish-module"),
        ):
            result = make(target)
            assert result.returncode != 0, target
            assert "Error: MODULE is required" in result.stdout + result.stderr, target

    def test_make_seal_safety_warning_remains_and_no_unsafe_push_is_dispatched(self) -> None:
        """The source warning remains while GNU Make emits no broad tag push."""
        makefile = Path(__file__).resolve().parents[1] / "Makefile"
        text = makefile.read_text()
        assert "Seal tags are deliberately narrower" in text
        assert "unsafe command could push the local core tag" in text

        result = self._make("-n", "seal-status", "VERSION=0.88.0")
        assert result.returncode == 0, result.stderr
        assert "git push --tags" not in result.stdout


class TestPublishMakeInterfaces:
    @staticmethod
    def _make(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        process_env = _standalone_make_environment()
        if env is not None:
            process_env.update(env)
        return subprocess.run(
            ["make", "--no-print-directory", *args],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=False,
            env=process_env,
        )

    def test_make_help_advertises_exact_sha_and_disabled_bulk_publish(self) -> None:
        result = self._make("help")
        output = result.stdout + result.stderr

        assert result.returncode == 0, result.stderr
        assert "make publish-module MODULE=<name> EXPECTED_REMOTE_SHA=<40-hex-remote-sha>" in output
        assert "EXPECTED_REMOTE_SHA=<sha|ABSENT>" not in output
        assert "40hex_or_ABSENT" not in output
        assert "publish-modules-outdated - [DISABLED legacy mode]" in output
        assert "recover confirmed absent branches" in output
        assert (
            "Requires repo-local credential.helper, user.name, and user.email; "
            "global/system Git config is ignored"
        ) in output

    def test_disabled_make_batch_distinguishes_outdated_from_absent(self) -> None:
        result = self._make("publish-modules-outdated")
        output = result.stdout + result.stderr

        assert result.returncode != 0
        assert "run make publish-module-status" in output
        assert "observed outdated branches" in output
        assert "recover confirmed absent branches" in output

    @pytest.mark.parametrize(
        ("make_args", "expected_message"),
        [
            (["publish-module"], "Error: MODULE is required"),
            (["publish-module", "MODULE=auth"], "Error: EXPECTED_REMOTE_SHA is required"),
        ],
    )
    def test_make_publish_guards_fail_before_wrapper_dispatch(
        self,
        make_args: list[str],
        expected_message: str,
    ) -> None:
        result = self._make(*make_args)
        output = result.stdout + result.stderr

        assert result.returncode != 0
        assert expected_message in output
        assert "scripts/publish_module.sh" not in output

    def test_make_publish_dry_run_expands_exact_sha_without_executing_wrapper(self) -> None:
        result = self._make(
            "-n",
            "publish-module",
            "MODULE=auth",
            f"EXPECTED_REMOTE_SHA={HEAD_SHA}",
        )

        assert result.returncode == 0, result.stderr
        assert (
            'scripts/publish_module.sh "$module" --expected-remote-sha "$expected_remote_sha"'
            in result.stdout
        )
        assert "ABSENT" not in result.stdout

    @pytest.mark.parametrize("variable", ["MODULE", "EXPECTED_REMOTE_SHA"])
    def test_make_publish_rejects_literal_make_function_without_execution(
        self,
        variable: str,
        tmp_path: Path,
    ) -> None:
        """Raw Make-function syntax stays inert until the recipe rejects it."""
        marker = tmp_path / "make-function-executed"
        payload = f"$(shell touch {marker})"
        make_args = [
            "publish-module",
            f"MODULE={'auth' if variable != 'MODULE' else payload}",
            f"EXPECTED_REMOTE_SHA={HEAD_SHA if variable != 'EXPECTED_REMOTE_SHA' else payload}",
        ]

        result = self._make(*make_args)
        output = result.stdout + result.stderr

        assert result.returncode != 0
        assert not marker.exists()
        assert "Traceback" not in output
        assert "scripts/publish_module.sh" not in output

    def test_make_publish_forwards_exact_module_and_sha_to_wrapper(self, tmp_path: Path) -> None:
        """A valid Make invocation reaches the shell wrapper with exact argv."""
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        argv_file = tmp_path / "wrapper-argv.txt"
        fake_poetry = bin_dir / "poetry"
        real_poetry = shutil.which("poetry")
        assert real_poetry is not None
        fake_poetry.write_text(
            "#!/bin/sh\n"
            'case "$3" in\n'
            "    */sync_ci_gate_jobs.py)\n"
            f'        exec {real_poetry} "$@"\n'
            "        ;;\n"
            "esac\n"
            'if [ "$1" = run ] && [ "$2" = python ]; then\n'
            '    case "$3" in\n'
            "        */publish_module.py)\n"
            "            shift 3\n"
            f"            printf '%s\\n' \"$@\" > {str(argv_file)!r}\n"
            "            exit 0\n"
            "            ;;\n"
            "    esac\n"
            "    shift 2\n"
            f'    exec {sys.executable} "$@"\n'
            "fi\n"
            "exit 0\n"
        )
        fake_poetry.chmod(0o755)

        result = self._make(
            "publish-module",
            "MODULE=auth",
            f"EXPECTED_REMOTE_SHA={HEAD_SHA}",
            env={"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"},
        )

        assert result.returncode == 0, result.stderr
        recorded = argv_file.read_text().splitlines()
        assert recorded == ["auth", "--expected-remote-sha", HEAD_SHA]

    @pytest.mark.parametrize(
        ("variable", "value"),
        [
            ("MODULE", "auth; touch {marker}"),
            ("EXPECTED_REMOTE_SHA", "a" * 39 + "; touch {marker}"),
        ],
    )
    def test_make_publish_rejects_hostile_values_without_shell_execution(
        self,
        variable: str,
        value: str,
        tmp_path: Path,
    ) -> None:
        """Make transports hostile data as one argv value before Python gates run."""
        marker = tmp_path / "injected-command-ran"
        value = value.format(marker=marker)
        make_args = [
            "publish-module",
            f"MODULE={'auth' if variable != 'MODULE' else value}",
            f"EXPECTED_REMOTE_SHA={HEAD_SHA if variable != 'EXPECTED_REMOTE_SHA' else value}",
        ]

        result = self._make(*make_args)
        output = result.stdout + result.stderr

        assert result.returncode != 0
        assert not marker.exists()
        assert "Traceback" not in output
        assert "scripts/publish_module.sh" not in output


class TestPublishFastForward:
    """Every leased split push also proves it advances the observed remote tip."""

    @staticmethod
    def _patch_publish(
        monkeypatch: pytest.MonkeyPatch,
        pushed: list[tuple[str, str, str]],
    ) -> None:
        monkeypatch.setattr(
            git_module,
            "resolve_module_path",
            lambda module: f"quickscale_modules/{module}",
        )
        monkeypatch.setattr(
            git_module,
            "resolve_split_branch",
            lambda module: f"splits/{module}-module",
        )
        monkeypatch.setattr(
            git_module,
            "run_git_subtree_split",
            lambda **kwargs: HEAD_SHA,
        )
        monkeypatch.setattr(
            git_module,
            "_get_local_split_sha",
            lambda path, runner: HEAD_SHA,
        )
        monkeypatch.setattr(
            git_module,
            "push_split_branch",
            lambda branch, *, expected_remote_sha, source_sha, **kwargs: pushed.append(
                (branch, expected_remote_sha, source_sha)
            ),
        )

    def test_fast_forward_republish_proceeds_after_ancestry_check(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pushed: list[tuple[str, str, str]] = []
        self._patch_publish(monkeypatch, pushed)
        runner = _ScriptedGitRunner([_GitResponse()])

        publish_module._publish_module(
            MODULE,
            expected_remote_sha=OTHER_SHA,
            runner=runner,
        )

        assert [call[0] for call in runner.calls] == [
            ("merge-base", "--is-ancestor", OTHER_SHA, HEAD_SHA)
        ]
        assert pushed == [(BRANCH, OTHER_SHA, HEAD_SHA)]

    def test_non_ancestor_refuses_before_push_and_names_module(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        pushed: list[tuple[str, str, str]] = []
        split: list[str] = []
        self._patch_publish(monkeypatch, pushed)
        monkeypatch.setattr(
            git_module,
            "run_git_subtree_split",
            lambda **kwargs: split.append("split") or HEAD_SHA,
        )
        runner = _ScriptedGitRunner([_GitResponse(returncode=1)])

        with pytest.raises(SystemExit) as excinfo:
            publish_module._publish_module(
                MODULE,
                expected_remote_sha=OTHER_SHA,
                runner=runner,
            )

        assert excinfo.value.code == 1
        assert pushed == []
        assert split == []
        output = capsys.readouterr().out
        assert MODULE in output
        assert "not an ancestor" in output
        assert "non-fast-forward overwrite" in output

    def test_unverifiable_ancestry_fails_closed_before_push(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        pushed: list[tuple[str, str, str]] = []
        self._patch_publish(monkeypatch, pushed)
        runner = _ScriptedGitRunner(
            [_GitResponse(returncode=128, stderr="shallow history cannot prove ancestry")]
        )

        with pytest.raises(SystemExit) as excinfo:
            publish_module._publish_module(
                MODULE,
                expected_remote_sha=OTHER_SHA,
                runner=runner,
            )

        assert excinfo.value.code == 1
        assert pushed == []
        output = capsys.readouterr().out
        assert "fetch the remote history and retry" in output
        assert "shallow history cannot prove ancestry" in output

    def test_split_identity_change_refuses_before_exact_object_push(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        pushed: list[tuple[str, str, str]] = []
        self._patch_publish(monkeypatch, pushed)
        changed_split_sha = "c" * 40
        monkeypatch.setattr(
            git_module,
            "run_git_subtree_split",
            lambda **kwargs: changed_split_sha,
        )

        with pytest.raises(SystemExit) as excinfo:
            publish_module._publish_module(
                MODULE,
                expected_remote_sha=OTHER_SHA,
                runner=_ScriptedGitRunner([_GitResponse()]),
            )

        assert excinfo.value.code == 1
        assert pushed == []
        output = capsys.readouterr().out
        assert MODULE in output
        assert "split identity changed after the ancestry check" in output

    def test_status_uses_live_remote_instead_of_matching_local_branch(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _patch_status_surroundings(monkeypatch, [MODULE])
        _disable_split_cache(monkeypatch)
        _patch_status_remote_batch(
            monkeypatch,
            tags={MODULE: ""},
            branches={MODULE: OTHER_SHA},
        )
        monkeypatch.setattr(
            git_module,
            "_get_local_split_sha",
            lambda path, runner: HEAD_SHA,
        )

        publish_module._show_status(object(), version=VERSION)

        output = capsys.readouterr().out
        assert "outdated (remote-live" in output
        assert HEAD_SHA[:12] in output
        assert OTHER_SHA[:12] in output
        assert "All module split branches are up to date" not in output


class TestPublishAll:
    """``--publish-all`` publishes serially, each module against its own fresh lease."""

    def _patch(
        self,
        monkeypatch: pytest.MonkeyPatch,
        *,
        local: dict[str, str],
        remote: dict[str, str],
    ) -> list[tuple[str, str]]:
        pushes: list[tuple[str, str]] = []
        monkeypatch.setattr(git_module, "resolve_module_path", lambda m: m)
        monkeypatch.setattr(git_module, "_get_local_split_sha", lambda path, runner: local[path])
        monkeypatch.setattr(
            git_module, "_observe_remote_branch_sha", lambda m, runner: remote.get(m, "")
        )

        def _fake_publish(module_name: str, *, expected_remote_sha: str, runner: object) -> None:
            pushes.append((module_name, expected_remote_sha))

        monkeypatch.setattr(publish_module_impl, "_publish_module", _fake_publish)
        monkeypatch.setattr(publish_module_impl, "_head_tree", lambda runner: "t" * 40)
        monkeypatch.setattr(core_module, "_read_repository_version", lambda: VERSION)
        return pushes

    def test_each_outdated_module_uses_its_own_observed_sha_and_up_to_date_is_skipped(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        pushes = self._patch(
            monkeypatch,
            local={"auth": "a" * 40, "blog": "b" * 40, "crm": "c" * 40},
            remote={"auth": "1" * 40, "blog": "b" * 40, "crm": "3" * 40},
        )

        publish_module._publish_all(object(), modules=["auth", "blog", "crm"])
        output = capsys.readouterr().out

        assert pushes == [("auth", "1" * 40), ("crm", "3" * 40)]
        assert "blog: up to date" in output
        assert f"git tag -f {VERSION}" in output

    def test_head_tree_change_mid_batch_stops_before_next_push(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        pushes = self._patch(
            monkeypatch,
            local={"auth": "a" * 40, "blog": "b" * 40},
            remote={"auth": "1" * 40, "blog": "2" * 40},
        )
        trees = iter(["t" * 40, "t" * 40, "u" * 40])
        monkeypatch.setattr(publish_module_impl, "_head_tree", lambda runner: next(trees))

        with pytest.raises(SystemExit) as excinfo:
            publish_module._publish_all(object(), modules=["auth", "blog"])

        assert excinfo.value.code == 1
        assert pushes == [("auth", "1" * 40)]
        assert "HEAD tree changed" in capsys.readouterr().out

    def test_absent_remote_branch_stops_the_batch_without_authorizing_a_push(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        pushes = self._patch(
            monkeypatch,
            local={"auth": "a" * 40, "blog": "b" * 40, "crm": "c" * 40},
            remote={"auth": "1" * 40, "crm": "3" * 40},
        )

        with pytest.raises(SystemExit) as excinfo:
            publish_module._publish_all(object(), modules=["auth", "blog", "crm"])
        output = capsys.readouterr().out

        assert excinfo.value.code == 1
        assert pushes == [("auth", "1" * 40)]
        assert "not authorization" in output
        assert f"git tag -f {VERSION}" in output

    def test_divergence_stops_before_any_later_module_push(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        local = {"auth": "a" * 40, "blog": "b" * 40, "crm": "c" * 40}
        remote = {"auth": "1" * 40, "blog": "2" * 40, "crm": "3" * 40}
        pushed: list[str] = []
        split: list[str] = []
        monkeypatch.setattr(git_module, "resolve_module_path", lambda module: module)
        monkeypatch.setattr(
            git_module,
            "resolve_split_branch",
            lambda module: f"splits/{module}-module",
        )
        monkeypatch.setattr(
            git_module,
            "_get_local_split_sha",
            lambda path, runner: local[path],
        )
        monkeypatch.setattr(
            git_module,
            "_observe_remote_branch_sha",
            lambda module, runner: remote[module],
        )

        def _split(**kwargs: object) -> str:
            prefix = kwargs["prefix"]
            assert isinstance(prefix, str)
            split.append(prefix)
            return local[prefix]

        monkeypatch.setattr(git_module, "run_git_subtree_split", _split)
        monkeypatch.setattr(
            git_module,
            "push_split_branch",
            lambda branch, **kwargs: pushed.append(branch),
        )
        monkeypatch.setattr(publish_module_impl, "_head_tree", lambda runner: "t" * 40)
        monkeypatch.setattr(core_module, "_read_repository_version", lambda: VERSION)
        runner = _ScriptedGitRunner([_GitResponse(returncode=0), _GitResponse(returncode=1)])

        with pytest.raises(SystemExit) as excinfo:
            publish_module._publish_all(runner, modules=["auth", "blog", "crm"])

        assert excinfo.value.code == 1
        assert split == ["auth"]
        assert pushed == ["splits/auth-module"]
        output = capsys.readouterr().out
        assert "blog" in output
        assert "non-fast-forward overwrite" in output
        assert "crm" not in output
        assert f"git tag -f {VERSION}" in output

    def test_first_divergence_stops_before_rejoin_or_push(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        split: list[str] = []
        pushed: list[str] = []
        monkeypatch.setattr(git_module, "resolve_module_path", lambda module: module)
        monkeypatch.setattr(
            git_module,
            "resolve_split_branch",
            lambda module: f"splits/{module}-module",
        )
        monkeypatch.setattr(
            git_module,
            "_get_local_split_sha",
            lambda path, runner: HEAD_SHA,
        )
        monkeypatch.setattr(
            git_module,
            "_observe_remote_branch_sha",
            lambda module, runner: OTHER_SHA,
        )
        monkeypatch.setattr(
            git_module,
            "run_git_subtree_split",
            lambda **kwargs: split.append("split") or HEAD_SHA,
        )
        monkeypatch.setattr(
            git_module,
            "push_split_branch",
            lambda branch, **kwargs: pushed.append(branch),
        )
        monkeypatch.setattr(publish_module_impl, "_head_tree", lambda runner: "t" * 40)
        monkeypatch.setattr(core_module, "_read_repository_version", lambda: VERSION)

        with pytest.raises(SystemExit) as excinfo:
            publish_module._publish_all(
                _ScriptedGitRunner([_GitResponse(returncode=1)]),
                modules=[MODULE, "blog"],
            )

        assert excinfo.value.code == 1
        assert split == []
        assert pushed == []
        output = capsys.readouterr().out
        assert MODULE in output
        assert "Published: none" in output
        assert f"git tag -f {VERSION}" not in output

    @pytest.mark.parametrize(
        ("argv", "expected_message"),
        [
            (["--publish-all", MODULE], "--publish-all does not accept a module name"),
            (
                ["--publish-all", "--expected-remote-sha", "a" * 40],
                "--expected-remote-sha is not supported with --publish-all",
            ),
            (
                ["--publish-all", "--version", VERSION],
                "--version is not supported with --publish-all",
            ),
            (["--publish-all", "--status"], "not allowed with argument"),
        ],
    )
    def test_invalid_options_fail_before_bootstrap(
        self,
        argv: list[str],
        expected_message: str,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code, bootstrap_calls, inventory_calls = _run_cli_with_bootstrap_sentinel(monkeypatch, argv)
        captured = capsys.readouterr()

        assert code != 0
        assert expected_message in captured.out + captured.err
        assert bootstrap_calls == []
        assert inventory_calls == []


# ---------------------------------------------------------------------------
# Structural and exact-diagnostic controls owned by this gate
# ---------------------------------------------------------------------------

#: ``(module, facet module name)`` for every private sibling; a sibling must
#: never import its own facade back.
SPLIT_SIBLINGS = {
    "_publish_module_cli": "publish_module",
    "_publish_module_core": "publish_module",
    "_publish_module_git": "publish_module",
    "_publish_module_publish": "publish_module",
    "_publish_module_seal": "publish_module",
    "_publish_module_status": "publish_module",
}

CLI_ERROR_CASES = (
    (["--status", MODULE], "--status does not accept a module name"),
    (["--status", "--clean"], "--clean is only supported with publish actions"),
    (
        ["--status", "--expected-remote-sha", "a" * 40],
        "--expected-remote-sha is not supported with --status",
    ),
    (
        ["--status", "--previous-version", "0.87.0"],
        "--previous-version is only supported with --seal or --seal-all",
    ),
    (["--seal", "--version", VERSION], "--seal requires a module name"),
    (["--seal", "--version", VERSION, "--clean"], "--seal requires a module name"),
    (
        [MODULE, "--seal", "--clean", "--version", VERSION],
        "--clean is only supported with publish actions",
    ),
    (
        [MODULE, "--seal", "--version", VERSION, "--expected-remote-sha", "a" * 40],
        "--expected-remote-sha is not supported with --seal",
    ),
    ([MODULE, "--seal"], "--seal requires --version VERSION"),
    (["--seal-all", "--version", VERSION, MODULE], "--seal-all does not accept a module name"),
    (["--seal-all"], "--seal-all requires --version VERSION"),
    (
        ["--seal-all", "--version", VERSION, "--clean"],
        "--clean is only supported with publish actions",
    ),
    (
        ["--seal-all", "--version", VERSION, "--expected-remote-sha", "a" * 40],
        "--expected-remote-sha is not supported with --seal-all",
    ),
    (["--publish-all", MODULE], "--publish-all does not accept a module name"),
    (
        ["--publish-all", "--expected-remote-sha", "a" * 40],
        "--expected-remote-sha is not supported with --publish-all",
    ),
    (["--publish-all", "--version", VERSION], "--version is not supported with --publish-all"),
    (["--clean"], "publish options require a module name"),
    (["--expected-remote-sha", "a" * 40], "publish options require a module name"),
    (["--version", VERSION], "--version is only supported with --seal, --seal-all, or --status"),
    (
        ["--previous-version", "0.87.0"],
        "--previous-version is only supported with --seal or --seal-all",
    ),
)

SINGLE_PUBLISH_ERROR_CASES = (
    (
        [MODULE],
        "\x1b[0;31m❌ --expected-remote-sha is required for single-module publish "
        "(use a freshly observed exact 40-hex remote SHA)\x1b[0m",
    ),
    (
        [MODULE, "--expected-remote-sha", "not-a-sha"],
        "\x1b[0;31m❌ Invalid --expected-remote-sha: expected_remote_sha must be exactly "
        "40 hex characters; got 9-char value\x1b[0m",
    ),
)


def test_split_siblings_never_import_their_facade() -> None:
    """Siblings reach collaborators through defining siblings, never the facade."""
    for module_name, facade in SPLIT_SIBLINGS.items():
        module = __import__(module_name)
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[-1] != facade, (module_name, node.lineno)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[-1] != facade, (module_name, node.lineno)


def _run_cli_validation(monkeypatch: pytest.MonkeyPatch, argv: list[str]) -> int:
    """Return the exit code for one in-process argument-validation run."""
    monkeypatch.setattr(sys, "argv", ["publish_module.py", *argv])
    parser = publish_module._build_parser()
    args = parser.parse_args()
    try:
        publish_module._validate_cli_args(parser, args)
    except SystemExit as exc:
        return int(exc.code or 0)
    return 0


@pytest.mark.parametrize(
    ("argv", "message"), CLI_ERROR_CASES, ids=[repr(c[0]) for c in CLI_ERROR_CASES]
)
def test_cli_rejections_keep_their_exact_messages(
    argv: list[str],
    message: str,
) -> None:
    """Every invalid combination keeps the real CLI's exact exit code and message."""
    script = Path(publish_module.__file__).resolve()
    result = subprocess.run(
        [sys.executable, str(script), *argv],
        cwd=str(script.parents[1]),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 2
    assert result.stderr.splitlines()[-1] == f"publish_module.py: error: {message}"


@pytest.mark.parametrize(
    ("argv", "message"),
    SINGLE_PUBLISH_ERROR_CASES,
    ids=["missing-sha", "malformed-sha"],
)
def test_single_publish_rejections_keep_their_exact_messages(
    argv: list[str],
    message: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The required and validated --expected-remote-sha diagnostics are exact."""
    code = _run_cli_validation(monkeypatch, argv)
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == f"{message}\n"


def test_publish_outdated_precedes_every_conflicting_option_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The disabled action stays parseable with otherwise conflicting options."""
    argv = [
        "--publish-outdated",
        "--status",
        "--clean",
        "--version",
        VERSION,
        "--previous-version",
        "0.87.0",
        "--expected-remote-sha",
        "a" * 40,
        MODULE,
    ]
    assert _run_cli_validation(monkeypatch, argv) == 0


def test_seal_version_mismatch_keeps_its_exact_message(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The version binding keeps its exact diagnostic."""
    monkeypatch.setattr(core_module, "_read_repository_version", lambda: "0.87.0")
    with pytest.raises(SystemExit) as excinfo:
        publish_module._validate_seal_version(VERSION)
    assert excinfo.value.code == 1
    assert capsys.readouterr().out == (
        "\x1b[0;31m❌ Seal version mismatch: requested 0.88.0, repository VERSION 0.87.0\x1b[0m\n"
    )


def test_authoritative_module_rejection_keeps_its_exact_diagnostic(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The inventory rejection keeps its exact wording and order."""
    monkeypatch.setattr(
        core_module,
        "_list_modules",
        lambda: [f"module_{index:02d}" for index in range(3)],
    )
    with pytest.raises(SystemExit) as excinfo:
        publish_module._require_authoritative_module("nonexistent")
    assert excinfo.value.code == 1
    assert capsys.readouterr().out == (
        "\x1b[0;31m❌ Module 'nonexistent' is not in the authoritative shipped-module "
        "inventory.\x1b[0m\n"
        "\n"
        "\x1b[0;34mℹ️  Available modules:\x1b[0m\n"
        "  - module_00\n"
        "  - module_01\n"
        "  - module_02\n"
    )


def _raiser(error: Exception) -> Callable[..., None]:
    def _raise(*args: object, **kwargs: object) -> None:
        del args, kwargs
        raise error

    return _raise


class _Probe:
    """Scripted remote resolver that distinguishes the initial read from the probe."""

    def __init__(self, *, probe_value: str | None = None, probe_error: str | None = None) -> None:
        self.push_attempted = False
        self.probe_value = probe_value
        self.probe_error = probe_error

    def resolve(self, remote: str, ref: str, path: Path | None = None, *, runner: object) -> str:
        del remote, path, runner
        if ref == "splits/auth-module":
            return HEAD_SHA
        if ref == "splits/auth-module/0.88.0":
            if self.push_attempted:
                if self.probe_error is not None:
                    raise git_module.GitError(self.probe_error)
                return self.probe_value or ""
            return ""
        raise AssertionError(f"unexpected ref {ref!r}")

    def push(self, *args: object, **kwargs: object) -> None:
        del args, kwargs
        self.push_attempted = True
        raise git_module.GitError("remote rejected tag")


def _install_seal_probe(
    monkeypatch: pytest.MonkeyPatch,
    probe: _Probe,
    *,
    push_seam: Callable[..., None] | None = None,
) -> None:
    monkeypatch.setattr(git_module, "resolve_split_branch", lambda module: "splits/auth-module")
    monkeypatch.setattr(
        git_module,
        "resolve_split_tag",
        lambda module, version: f"splits/auth-module/{version}",
    )
    monkeypatch.setattr(git_module, "resolve_remote_ref", probe.resolve)
    monkeypatch.setattr(
        git_module,
        "get_local_tag_commit",
        lambda tag, path=None, *, runner=None: None,
    )
    monkeypatch.setattr(git_module, "create_annotated_tag", lambda *args, **kwargs: None)
    monkeypatch.setattr(git_module, "push_tag", push_seam or probe.push)
    monkeypatch.setattr(git_module, "delete_local_tag", lambda *args, **kwargs: None)


def test_create_failure_with_cleanup_failure_composes_the_exact_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Primary error, then the cleanup suffix, exactly as before the split."""
    probe = _Probe()
    _install_seal_probe(monkeypatch, probe)
    monkeypatch.setattr(
        git_module,
        "create_annotated_tag",
        _raiser(git_module.GitError("local tag creation failed")),
    )
    monkeypatch.setattr(
        git_module,
        "delete_local_tag",
        _raiser(git_module.GitError("local tag deletion failed")),
    )

    with pytest.raises(publish_module.SealError) as excinfo:
        publish_module._seal_module(MODULE, VERSION, runner=object())

    assert str(excinfo.value) == (
        "local tag creation failed; local cleanup also failed: local tag deletion failed"
    )
    assert excinfo.value.cleanup_error == "local tag deletion failed"


def test_push_failure_with_conflicting_probe_composes_the_exact_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A conflicting remote probe stays a secondary suffix on the push failure."""
    probe = _Probe(probe_value=OTHER_SHA)
    _install_seal_probe(monkeypatch, probe)

    with pytest.raises(publish_module.SealError) as excinfo:
        publish_module._seal_module(MODULE, VERSION, runner=object())

    assert str(excinfo.value) == (
        "Tag push failed for 'splits/auth-module/0.88.0': remote rejected tag; "
        f"remote tag probe found conflicting commit {OTHER_SHA} != {HEAD_SHA}"
    )
    assert excinfo.value.cleanup_error is None


def test_push_failure_with_probe_error_composes_the_exact_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unreadable probe reports its own failure without masking the push error."""
    probe = _Probe(probe_error="probe unavailable")
    _install_seal_probe(monkeypatch, probe)

    with pytest.raises(publish_module.SealError) as excinfo:
        publish_module._seal_module(MODULE, VERSION, runner=object())

    assert str(excinfo.value) == (
        "Tag push failed for 'splits/auth-module/0.88.0': remote rejected tag; "
        "remote tag probe failed: probe unavailable"
    )


def test_push_failure_with_empty_probe_keeps_only_the_push_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty probe adds no suffix."""
    probe = _Probe()
    _install_seal_probe(monkeypatch, probe)

    with pytest.raises(publish_module.SealError) as excinfo:
        publish_module._seal_module(MODULE, VERSION, runner=object())

    assert str(excinfo.value) == (
        "Tag push failed for 'splits/auth-module/0.88.0': remote rejected tag"
    )
