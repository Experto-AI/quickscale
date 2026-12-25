"""Classify a scheduled module embed from local checkpoint evidence.

An apply can stop between a module's ``Add module`` checkpoint and the state
snapshot, or between generation and the first snapshot.  This module decides
whether an existing ``modules/<module>`` prefix is a completed QuickScale
embed that a retry can carry into applied state, or an interrupted state that
must refuse before any subtree operation.  It also proves the first-provision
retry admission from the intent-bearing recovery ledger and that evidence.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from quickscale_cli.utils.module_provenance import (
    _MODULE_PREFIX,
    _is_git_repository,
    _run_git,
    detect_module_content_drift,
    find_local_module_ref,
    verify_local_module_ref,
)

_ADD_MODULE_CHECKPOINT_PREFIX = "Add module: "


class EmbedCheckpointStatus(StrEnum):
    """Local completion state of one scheduled module embed."""

    ABSENT = "absent"
    COMPLETED = "completed"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class EmbedCheckpointState:
    """Classification of a scheduled module's local embed evidence.

    ``COMPLETED`` names the split commit a finished embed recorded; the
    prefix may then be carried into applied state without re-adding it.
    ``AMBIGUOUS`` means an existing module path cannot be proved a completed
    QuickScale embed, so a retry must refuse instead of guessing.
    ``checkpoint_commit_sha`` names the local ``Add module`` commit that
    proves the embed when ``COMPLETED``.
    """

    module: str
    status: EmbedCheckpointStatus
    commit_sha: str | None = None
    reason: str | None = None
    checkpoint_commit_sha: str | None = None


@dataclass(frozen=True)
class FirstProvisionVerification:
    """Verified completed embeds that admit a first-provision retry.

    Built only from local Git evidence on a project whose recovery ledger
    carries an intent but whose ``state.yml`` is missing.  ``module_shas``
    names each completed module and the split commit that proves it.
    """

    module_shas: Mapping[str, str]


def _find_add_module_checkpoint(project_path: Path, module_name: str) -> str | None:
    """Return HEAD's newest QuickScale ``Add module`` checkpoint commit.

    The checkpoint commit is the one QuickScale creates after a successful
    subtree add; its exact subject distinguishes it from a partial-module or
    subtree commit.
    """
    subject = f"{_ADD_MODULE_CHECKPOINT_PREFIX}{module_name}"
    log_result = _run_git(project_path, ["log", "--format=%H%x00%s", "HEAD"])
    if log_result.returncode != 0:
        return None
    for line in log_result.stdout.decode("utf-8", "replace").splitlines():
        commit, separator, recorded_subject = line.partition("\0")
        if separator and recorded_subject == subject:
            return commit
    return None


def _module_path_is_clean(project_path: Path, module_name: str) -> bool:
    """Return whether ``modules/<module>`` has no staged, unstaged or untracked entry."""
    prefix = f"{_MODULE_PREFIX}/{module_name}"
    status_result = _run_git(
        project_path,
        [
            "--literal-pathspecs",
            "status",
            "--porcelain",
            "--untracked-files=all",
            "--",
            prefix,
        ],
    )
    return status_result.returncode == 0 and not status_result.stdout.strip()


def _git_records_module_prefix(project_path: Path, module_name: str) -> bool:
    """Return whether the index or HEAD still records ``modules/<module>``.

    A missing working-tree directory with tracked entries is an uncommitted
    deletion: the prefix exists in Git, so treating it as absent would let a
    retry re-add over an interrupted cleanup.  Any unreadable query counts as
    recorded so the caller refuses rather than guessing.
    """
    prefix = f"{_MODULE_PREFIX}/{module_name}"
    index_result = _run_git(
        project_path,
        ["--literal-pathspecs", "ls-files", "-z", "--", prefix],
    )
    if index_result.returncode != 0 or index_result.stdout:
        return True
    head_result = _run_git(
        project_path,
        [
            "--literal-pathspecs",
            "ls-tree",
            "-r",
            "--name-only",
            "-z",
            "HEAD",
            "--",
            prefix,
        ],
    )
    if head_result.returncode != 0:
        return True
    return bool(head_result.stdout)


def _head_is_unborn(project_path: Path) -> bool:
    """Return whether HEAD names an uncreated branch.

    Git's own resolution is authoritative: a HEAD that resolves is never
    unborn, even in a linked worktree or through a packed branch ref.  An
    unresolvable symbolic ref whose target does not resolve is an unborn
    branch; any other failure is unreadable evidence and returns ``False``
    so the caller keeps its refusal.  A dangling symbolic-ref alias outside
    QuickScale's generated layout is not distinguished from an unborn branch.
    """
    head = _run_git(project_path, ["rev-parse", "--verify", "HEAD"])
    if head.returncode == 0:
        return False
    symbolic = _run_git(project_path, ["symbolic-ref", "-q", "HEAD"])
    if symbolic.returncode != 0:
        return False
    ref = symbolic.stdout.decode("utf-8", "replace").strip()
    if not ref:
        return False
    resolved = _run_git(project_path, ["rev-parse", "--verify", ref])
    return resolved.returncode != 0


def _module_names_from_paths(output: bytes) -> set[str]:
    """Return the module names in a NUL-delimited Git path listing."""
    names: set[str] = set()
    for path in output.decode("utf-8", "replace").split("\0"):
        parts = path.split("/")
        if (
            len(parts) >= 2
            and parts[0] == _MODULE_PREFIX
            and parts[1]
            and not parts[1].startswith(".")
        ):
            names.add(parts[1])
    return names


def tracked_module_names(project_path: Path) -> list[str] | None:
    """Return module names Git records under ``modules/`` in the index or HEAD.

    ``None`` means a Git census could not be read, so the caller refuses
    rather than treating unreadable evidence as an empty project.  A
    non-Git directory has no tracked evidence and returns an empty list; an
    unborn HEAD with a readable index is a successful census of that index,
    so a forced retry of a repository created before its first commit can
    still regenerate.
    """
    probe = _run_git(project_path, ["rev-parse", "--git-dir"])
    if probe.returncode != 0:
        if (project_path / ".git").exists():
            return None
        if b"not a git repository" in probe.stderr.lower():
            return []
        return None

    index_result = _run_git(
        project_path,
        ["--literal-pathspecs", "ls-files", "-z", "--", f"{_MODULE_PREFIX}/"],
    )
    if index_result.returncode != 0:
        return None
    names = _module_names_from_paths(index_result.stdout)

    head_result = _run_git(
        project_path,
        [
            "--literal-pathspecs",
            "ls-tree",
            "-r",
            "--name-only",
            "-z",
            "HEAD",
            "--",
            f"{_MODULE_PREFIX}/",
        ],
    )
    if head_result.returncode != 0:
        if not _head_is_unborn(project_path):
            return None
        return sorted(names)
    names.update(_module_names_from_paths(head_result.stdout))
    return sorted(names)


def _checkpoint_is_current_for_module(
    project_path: Path,
    module_name: str,
    checkpoint_commit: str,
) -> bool:
    """Return whether no later commit changed the module path after its checkpoint.

    A removed and re-added module keeps its old ``Add module`` commit in
    history, so the subject alone cannot prove the current prefix.  Requiring
    the checkpoint to be the last commit that touched ``modules/<module>``
    binds it to the import that produced the present prefix.
    """
    later_changes = _run_git(
        project_path,
        [
            "log",
            "--format=%H",
            f"{checkpoint_commit}..HEAD",
            "--",
            f"{_MODULE_PREFIX}/{module_name}",
        ],
    )
    if later_changes.returncode != 0:
        return False
    return not later_changes.stdout.strip()


def classify_embed_checkpoint(
    project_path: Path,
    module_name: str,
) -> EmbedCheckpointState:
    """Classify one scheduled module's local prefix before embedding.

    A prefix is ``COMPLETED`` only when a local ``Add module`` checkpoint
    exists, the module's newest local subtree trailer pair verifies, both the
    worktree and its recorded split tree agree, and no later commit changed
    the module path.  Any other existing prefix — a partial or failed embed,
    local edits, a tracked deletion, or missing evidence — is ``AMBIGUOUS``
    and must refuse before a subtree operation runs.
    """
    module_path = project_path / _MODULE_PREFIX / module_name
    if not module_path.exists():
        if _is_git_repository(project_path) and _git_records_module_prefix(
            project_path, module_name
        ):
            return EmbedCheckpointState(
                module=module_name,
                status=EmbedCheckpointStatus.AMBIGUOUS,
                reason=(
                    "the module directory is missing while Git still records "
                    "it, so the deletion is not proven intentional"
                ),
            )
        return EmbedCheckpointState(
            module=module_name, status=EmbedCheckpointStatus.ABSENT
        )
    if module_path.is_symlink() or not module_path.is_dir():
        return EmbedCheckpointState(
            module=module_name,
            status=EmbedCheckpointStatus.AMBIGUOUS,
            reason="the module path is not a plain directory",
        )
    if not _is_git_repository(project_path):
        return EmbedCheckpointState(
            module=module_name,
            status=EmbedCheckpointStatus.AMBIGUOUS,
            reason="the project is not a git repository",
        )
    if not _module_path_is_clean(project_path, module_name):
        return EmbedCheckpointState(
            module=module_name,
            status=EmbedCheckpointStatus.AMBIGUOUS,
            reason="the module path has staged, unstaged or untracked changes",
        )
    checkpoint_commit = _find_add_module_checkpoint(project_path, module_name)
    if checkpoint_commit is None:
        return EmbedCheckpointState(
            module=module_name,
            status=EmbedCheckpointStatus.AMBIGUOUS,
            reason=(
                f"no local '{_ADD_MODULE_CHECKPOINT_PREFIX}{module_name}' "
                "checkpoint records this embed"
            ),
        )
    commit_sha, refusal = find_local_module_ref(project_path, module_name)
    if commit_sha is None:
        return EmbedCheckpointState(
            module=module_name,
            status=EmbedCheckpointStatus.AMBIGUOUS,
            reason=refusal or "no local subtree evidence records this module",
        )
    if not verify_local_module_ref(project_path, module_name, commit_sha):
        return EmbedCheckpointState(
            module=module_name,
            status=EmbedCheckpointStatus.AMBIGUOUS,
            reason=(
                f"the local subtree ref {commit_sha[:12]} has no split object "
                "or matching trailer"
            ),
        )
    drift = detect_module_content_drift(project_path, module_name, commit_sha)
    if not drift.verifiable:
        return EmbedCheckpointState(
            module=module_name,
            status=EmbedCheckpointStatus.AMBIGUOUS,
            reason=drift.unverifiable_reason
            or "the module content cannot be compared with its checkpoint",
        )
    if drift.has_changes:
        changed = ", ".join(drift.changed_paths[:3])
        suffix = "…" if len(drift.changed_paths) > 3 else ""
        return EmbedCheckpointState(
            module=module_name,
            status=EmbedCheckpointStatus.AMBIGUOUS,
            reason=f"local edits inside {_MODULE_PREFIX}/{module_name}: {changed}{suffix}",
        )
    if not _checkpoint_is_current_for_module(
        project_path, module_name, checkpoint_commit
    ):
        return EmbedCheckpointState(
            module=module_name,
            status=EmbedCheckpointStatus.AMBIGUOUS,
            reason=(
                f"a later commit changed {_MODULE_PREFIX}/{module_name} after "
                f"its local '{_ADD_MODULE_CHECKPOINT_PREFIX}{module_name}' "
                "checkpoint"
            ),
        )
    return EmbedCheckpointState(
        module=module_name,
        status=EmbedCheckpointStatus.COMPLETED,
        commit_sha=commit_sha,
        checkpoint_commit_sha=checkpoint_commit,
    )


def verify_first_provision_embeds(
    project_path: Path,
    module_names: Iterable[str],
) -> FirstProvisionVerification | None:
    """Return the verified embeds that admit a first-provision retry.

    The target must be a Git repository with a commit (generation and its
    initial commit precede the intent binding), every desired module prefix
    must be absent or a completed embed, and no other module directory may
    exist.  Anything else returns ``None`` so the caller keeps the existing
    refusal rather than regenerating over unproven content.
    """
    if not _is_git_repository(project_path):
        return None
    head_result = _run_git(project_path, ["rev-parse", "--verify", "HEAD"])
    if head_result.returncode != 0:
        return None

    desired = list(dict.fromkeys(module_names))
    completed: dict[str, str] = {}
    for module_name in desired:
        state = classify_embed_checkpoint(project_path, module_name)
        if state.status is EmbedCheckpointStatus.AMBIGUOUS:
            return None
        if state.status is EmbedCheckpointStatus.COMPLETED:
            if state.commit_sha is None:
                return None
            completed[module_name] = state.commit_sha

    tracked = tracked_module_names(project_path)
    if tracked is None or set(tracked) - set(desired):
        return None
    modules_dir = project_path / _MODULE_PREFIX
    if modules_dir.is_dir():
        desired_set = set(desired)
        for entry in modules_dir.iterdir():
            if entry.name.startswith(".") or not entry.is_dir():
                continue
            if entry.name not in desired_set:
                return None
    return FirstProvisionVerification(module_shas=completed)


def first_provision_retry_verification(
    ctx: object,
) -> FirstProvisionVerification | None:
    """Return a context's verified first-provision retry, when it carries one."""
    value = getattr(ctx, "first_provision_retry", None)
    return value if isinstance(value, FirstProvisionVerification) else None


def first_provision_retry_verified(ctx: object) -> bool:
    """Return whether *ctx* carries a verified first-provision retry."""
    return first_provision_retry_verification(ctx) is not None
