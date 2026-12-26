"""Ownership checks for a resumed module update."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import click
import pytest

from quickscale_cli.commands import _module_update
from quickscale_cli.commands import _contract_vintage_recording, _recorded_evidence
from quickscale_cli.commands import _module_update_finalize as _module_update_finalize
from quickscale_cli.commands import _module_update_io as _module_update_io
from quickscale_cli.commands import _module_update_journal as journal
from quickscale_cli.commands import _module_update_ownership as ownership
from quickscale_cli.commands import contract_vintage as _contract_vintage
import quickscale_cli.commands._contract_vintage_support as _vintage_support
import quickscale_cli.commands._module_update_seal as _module_update_seal
from quickscale_cli.commands._module_update_seal import _UpdateSealUnreadableError
from quickscale_core.utils.git_errors import GitError
from quickscale_cli.commands._module_update_target import (
    _SealedDeliveryProof,
    _prove_sealed_delivery,
    _prove_sealed_installation,
)
from quickscale_core.contracts._adoption_sealed import (
    SEALED_PROOF_ACKNOWLEDGEMENT_CLASS,
)
import quickscale_core.utils.git_tags as _git_tags
from quickscale_core.contracts._adoption_contains import (
    CHECK_FAILED,
    ContentCheckResult,
)
from quickscale_core.contracts._adoption_sealed import (
    without_sealed_delivery_failures,
)
from quickscale_core.manifest import (
    ContentCheckTarget,
    ContractContentCheck,
    ProjectContractStep,
)
from quickscale_core.project_state_manager import ProjectStateManager
from quickscale_core.schema.state_schema import (
    ModuleState,
    ProjectState,
    QuickScaleState,
    StateManager,
)

_PREFIX = "modules/backups"
_PATH_DEPENDENCY = 'quickscale-core = {path = "../../quickscale_core"}'


def _git(project: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    for command in (
        ("init", "-q"),
        ("config", "user.name", "Test User"),
        ("config", "user.email", "test@example.invalid"),
        # Fixture repositories stay quiescent: background maintenance
        # would create and remove transient files (its lock) while a
        # no-write snapshot enumerates the Git directory.
        ("config", "gc.auto", "0"),
        ("config", "maintenance.auto", "false"),
    ):
        _git(path, *command)


def _write_module(root: Path, *, pulled: str, core_dependency: str) -> None:
    (root / "module.yml").write_text('name: backups\nversion: "0.90.0"\n')
    (root / "pulled.py").write_text(pulled)
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "quickscale-module-backups"\n'
        f'version = "0.90.0"\nrequires-python = ">=3.14,<3.15"\n\n'
        f'[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        f"{core_dependency}\n"
    )


def _split_target(tmp_path: Path) -> str:
    split = tmp_path / "split"
    _init_repo(split)
    _write_module(split, pulled="# module content\n", core_dependency=_PATH_DEPENDENCY)
    _git(split, "add", "-A")
    _git(split, "commit", "-qm", "split module content")
    return _git(split, "rev-parse", "HEAD")


def _project_with_module(
    tmp_path: Path, *, pulled: str, core_dependency: str
) -> tuple[Path, Path, dict[str, str]]:
    project = tmp_path / "project"
    _init_repo(project)
    module = project / "modules" / "backups"
    module.mkdir(parents=True)
    _write_module(module, pulled=pulled, core_dependency=core_dependency)
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    baseline = _git(project, "rev-parse", "HEAD")
    target = _split_target(tmp_path)
    _git(project, "fetch", str(tmp_path / "split"), target)
    return project, module, {"baseline": baseline, "target": target}


def test_module_ownership_requires_a_recorded_dependency_rewrite(
    tmp_path: Path,
) -> None:
    """Only the digest the transaction recorded owns its pin rewrite."""
    project, module, shas = _project_with_module(
        tmp_path, pulled="# module content\n", core_dependency=_PATH_DEPENDENCY
    )
    target_tree = ownership._resolve_target_tree(project, "backups", shas["target"])
    assert target_tree is not None

    (module / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = "^0.90"\n'
    )
    assert not ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree
    )

    recorded = ownership._path_digest(module)
    assert ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree, (recorded,)
    )
    assert ownership._module_matches_target_tree_or_recorded(
        project, _PREFIX, shas["baseline"], target_tree, (recorded,)
    )

    (module / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = {path = "../../operator-core"}\n'
    )
    assert not ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree, (recorded,)
    )
    assert not ownership._module_matches_target_tree_or_recorded(
        project, _PREFIX, shas["baseline"], target_tree, (recorded,)
    )


def test_recorded_module_output_requires_a_proved_mode(tmp_path: Path) -> None:
    """A byte receipt owns the content, not an operator mode change."""
    project, module, shas = _project_with_module(
        tmp_path, pulled="# module content\n", core_dependency=_PATH_DEPENDENCY
    )
    target_tree = ownership._resolve_target_tree(project, "backups", shas["target"])
    assert target_tree is not None
    (module / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = "^0.90"\n'
    )
    recorded = ownership._path_digest(module)
    assert ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree, (recorded,)
    )

    (module / "pulled.py").chmod(0o755)

    assert not ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree, (recorded,)
    )


def test_module_target_accepts_a_baseline_preserved_dependency_pin(
    tmp_path: Path,
) -> None:
    """A real pull keeps the committed pin when the target re-declares a path."""
    project, module, shas = _project_with_module(
        tmp_path,
        pulled="# old content\n",
        core_dependency='quickscale-core = ">=0.90.0,<0.91.0"',
    )
    target_tree = ownership._resolve_target_tree(project, "backups", shas["target"])
    assert target_tree is not None

    (module / "pulled.py").write_text("# module content\n")
    _git(project, "add", "-A", "--", _PREFIX)
    _git(project, "commit", "-qm", "subtree pull")
    assert (
        'quickscale-core = ">=0.90.0,<0.91.0"'
        in (module / "pyproject.toml").read_text()
    )

    assert ownership._module_matches_target_tree_or_recorded(
        project, _PREFIX, shas["baseline"], target_tree
    )
    assert ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree
    )

    (module / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        'quickscale-core = {path = "../../operator-core"}\n'
    )
    _git(project, "add", "-A", "--", _PREFIX)
    _git(project, "commit", "-qm", "operator dependency edit")
    assert not ownership._module_matches_target_tree_or_recorded(
        project, _PREFIX, shas["baseline"], target_tree
    )


def test_tracking_path_accepts_a_recorded_intent(tmp_path: Path) -> None:
    """A pre-publication image is owned; an unrecorded edit is not."""
    project = tmp_path / "project"
    _init_repo(project)
    pyproject = project / "pyproject.toml"
    pyproject.write_text('[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n')
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            journal._ModuleUpdateTarget(
                "backups", "0.90.0", "splits/backups-module", "a" * 40
            ),
        ),
    )
    intended = '[tool.poetry.dependencies]\nquickscale-core = "^0.90"\n'
    pyproject.write_text(intended)
    journal._record_update_journal_intents(
        project, {"pyproject.toml": journal._digest_bytes(intended.encode())}
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    index_tree = ownership._write_index_tree(project)
    assert ownership._tracking_path_owned(
        project, recorded, "pyproject.toml", index_tree
    )

    pyproject.write_text('[tool.poetry.dependencies]\nrequests = "^2.32"\n')
    assert not ownership._tracking_path_owned(
        project, recorded, "pyproject.toml", index_tree
    )


def test_tracking_path_refuses_a_mode_only_change(tmp_path: Path) -> None:
    """A byte receipt does not own a staged or worktree executable-bit change."""
    project = tmp_path / "project"
    _init_repo(project)
    pyproject = project / "pyproject.toml"
    pyproject.write_text('[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n')
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            journal._ModuleUpdateTarget(
                "backups", "0.90.0", "splits/backups-module", "a" * 40
            ),
        ),
    )
    intended = '[tool.poetry.dependencies]\nquickscale-core = "^0.90"\n'
    pyproject.write_text(intended)
    journal._record_update_journal_intents(
        project, {"pyproject.toml": journal._digest_bytes(intended.encode())}
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    index_tree = ownership._write_index_tree(project)
    assert ownership._tracking_path_owned(
        project, recorded, "pyproject.toml", index_tree
    )

    pyproject.chmod(0o755)
    assert not ownership._tracking_path_owned(
        project, recorded, "pyproject.toml", index_tree
    )
    pyproject.chmod(0o644)
    pyproject.chmod(0o755)
    _git(project, "add", "pyproject.toml")
    pyproject.chmod(0o644)
    index_tree = ownership._write_index_tree(project)
    assert not ownership._tracking_path_owned(
        project, recorded, "pyproject.toml", index_tree
    )


def test_tracking_directory_refuses_a_staged_child_mode(tmp_path: Path) -> None:
    """A managed directory is proved by its worktree and index Git trees."""
    project = tmp_path / "project"
    _init_repo(project)
    managed = project / "managed"
    managed.mkdir()
    (managed / "child.txt").write_text("child\n")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            journal._ModuleUpdateTarget(
                "backups", "0.90.0", "splits/backups-module", "a" * 40
            ),
        ),
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    index_tree = ownership._write_index_tree(project)
    assert ownership._tracking_path_owned(project, recorded, "managed", index_tree)

    (managed / "child.txt").chmod(0o755)
    _git(project, "add", "managed/child.txt")
    (managed / "child.txt").chmod(0o644)
    index_tree = ownership._write_index_tree(project)

    assert not ownership._tracking_path_owned(project, recorded, "managed", index_tree)


def test_new_lockfile_refuses_an_executable_index(tmp_path: Path) -> None:
    """A newly published file takes the writers' 100644 image."""
    project = tmp_path / "project"
    _init_repo(project)
    (project / "pyproject.toml").write_text('[tool.poetry]\nname = "x"\n')
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            journal._ModuleUpdateTarget(
                "backups", "0.90.0", "splits/backups-module", "a" * 40
            ),
        ),
    )
    lock = project / "poetry.lock"
    lock.write_text("lock bytes\n")
    journal._record_update_journal_intents(
        project, {"poetry.lock": journal._digest_bytes(b"lock bytes\n")}
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    index_tree = ownership._write_index_tree(project)
    assert ownership._tracking_path_owned(project, recorded, "poetry.lock", index_tree)

    lock.chmod(0o755)
    _git(project, "add", "poetry.lock")
    lock.chmod(0o644)
    index_tree = ownership._write_index_tree(project)

    assert not ownership._tracking_path_owned(
        project, recorded, "poetry.lock", index_tree
    )


def test_baseline_executable_lockfile_preserved_mode_is_owned(
    tmp_path: Path,
) -> None:
    """A preserving publisher may keep the baseline executable lockfile mode."""
    project = tmp_path / "project"
    _init_repo(project)
    lock = project / "poetry.lock"
    lock.write_text("baseline lock\n")
    lock.chmod(0o755)
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            journal._ModuleUpdateTarget(
                "backups", "0.90.0", "splits/backups-module", "a" * 40
            ),
        ),
    )
    lock.write_text("refreshed lock\n")
    journal._record_update_journal_intents(
        project, {"poetry.lock": journal._digest_bytes(b"refreshed lock\n")}
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    index_tree = ownership._write_index_tree(project)

    assert ownership._tracking_path_owned(project, recorded, "poetry.lock", index_tree)

    lock.chmod(0o644)
    _git(project, "add", "poetry.lock")
    index_tree = ownership._write_index_tree(project)

    assert not ownership._tracking_path_owned(
        project, recorded, "poetry.lock", index_tree
    )


def test_state_writer_same_bytes_mode_change_is_owned(tmp_path: Path) -> None:
    """A state publication whose bytes are also the baseline is still owned."""
    project = tmp_path / "project"
    _init_repo(project)
    state_path = project / ".quickscale" / "state.yml"
    state_path.parent.mkdir()
    state_path.write_text("baseline\n")
    state_path.chmod(0o755)
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            journal._ModuleUpdateTarget(
                "backups", "0.90.0", "splits/backups-module", "a" * 40
            ),
        ),
    )
    intended = b"baseline\n"
    staged_state = state_path.parent / "state.tmp"
    staged_state.write_bytes(intended)
    staged_state.chmod(0o644)
    staged_state.replace(state_path)
    _module_update_finalize._record_update_journal_state_intent(
        project, journal._digest_bytes(intended)
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    index_tree = ownership._write_index_tree(project)

    assert ownership._tracking_path_owned(
        project, recorded, ".quickscale/state.yml", index_tree
    )


def test_pre_state_writer_staged_mode_refuses(tmp_path: Path) -> None:
    """A generic snapshot does not authorize the state writer's 100644 image."""
    project = tmp_path / "project"
    _init_repo(project)
    state_path = project / ".quickscale" / "state.yml"
    state_path.parent.mkdir()
    state_path.write_text("baseline\n")
    state_path.chmod(0o755)
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            journal._ModuleUpdateTarget(
                "backups", "0.90.0", "splits/backups-module", "a" * 40
            ),
        ),
    )
    journal._append_update_journal_outputs(
        project,
        {".quickscale/state.yml": journal._digest_bytes(b"baseline\n")},
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    assert recorded.state_intent is None

    state_path.chmod(0o644)
    _git(project, "add", "--", ".quickscale/state.yml")
    state_path.chmod(0o755)
    index_tree = ownership._write_index_tree(project)

    assert not ownership._tracking_path_owned(
        project, recorded, ".quickscale/state.yml", index_tree
    )


def test_state_writer_mode_change_is_owned(tmp_path: Path) -> None:
    """The state writer's 100644 replacement is its intended image."""
    project = tmp_path / "project"
    _init_repo(project)
    state_path = project / ".quickscale" / "state.yml"
    state_path.parent.mkdir()
    state_path.write_text("baseline\n")
    state_path.chmod(0o755)
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            journal._ModuleUpdateTarget(
                "backups", "0.90.0", "splits/backups-module", "a" * 40
            ),
        ),
    )
    intended = b"intended\n"
    staged_state = state_path.parent / "state.tmp"
    staged_state.write_bytes(intended)
    staged_state.chmod(0o644)
    staged_state.replace(state_path)
    _module_update_finalize._record_update_journal_state_intent(
        project, journal._digest_bytes(intended)
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    index_tree = ownership._write_index_tree(project)

    assert ownership._tracking_path_owned(
        project, recorded, ".quickscale/state.yml", index_tree
    )


def test_state_intent_does_not_own_a_copy_at_the_legacy_path(
    tmp_path: Path,
) -> None:
    """The state writer's image is owned only at the authoritative state path."""
    project = tmp_path / "project"
    _init_repo(project)
    state_path = project / ".quickscale" / "state.yml"
    state_path.parent.mkdir()
    state_path.write_text("baseline\n")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    head = _git(project, "rev-parse", "HEAD")
    journal._write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            journal._ModuleUpdateTarget(
                "backups", "0.90.0", "splits/backups-module", "a" * 40
            ),
        ),
    )
    intended = b"intended state\n"
    _module_update_finalize._record_update_journal_state_intent(
        project, journal._digest_bytes(intended)
    )
    copy = project / ".quickscale" / "config.yml"
    copy.write_bytes(intended)
    _git(project, "add", "--", ".quickscale/config.yml")
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    index_tree = ownership._write_index_tree(project)

    assert not ownership._tracking_path_owned(
        project, recorded, ".quickscale/config.yml", index_tree
    )
    assert ownership._tracking_path_owned(
        project, recorded, ".quickscale/state.yml", index_tree
    )


def test_intended_repin_with_post_pull_index_is_owned(tmp_path: Path) -> None:
    """A recorded repin may pair with the independently proved post-pull index."""
    project, module, shas = _project_with_module(
        tmp_path, pulled="# old content\n", core_dependency=_PATH_DEPENDENCY
    )
    target_tree = ownership._resolve_target_tree(project, "backups", shas["target"])
    assert target_tree is not None

    # The pull lands the target content in the worktree and index.
    (module / "pulled.py").write_text("# module content\n")
    (module / "pyproject.toml").write_text(
        "[project]\n"
        'name = "quickscale-module-backups"\n'
        'version = "0.90.0"\n'
        'requires-python = ">=3.14,<3.15"\n\n'
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        f"{_PATH_DEPENDENCY}\n"
    )
    _git(project, "add", "-A", "--", _PREFIX)

    # Dependency sync repins the module pyproject after the pull, before the
    # set's git add; the index still holds the post-pull target.
    repin = '[tool.poetry.dependencies]\nquickscale-core = "^0.90"\n'
    (module / "pyproject.toml").write_text(repin)
    intents = {
        f"{_PREFIX}/pyproject.toml": ownership._path_digest(module / "pyproject.toml")
    }

    assert ownership._module_matches_target_tree_or_recorded(
        project, _PREFIX, shas["baseline"], target_tree, (), intents
    )
    assert ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree, (), intents
    )
    assert not ownership._module_matches_target_tree_or_recorded(
        project, _PREFIX, shas["baseline"], target_tree
    )

    # A staged edit that is neither the baseline pin nor the recorded repin is
    # unowned even when the intent exists.
    (module / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = {path = "../../operator-core"}\n'
    )
    _git(project, "add", "--", f"{_PREFIX}/pyproject.toml")
    assert not ownership._module_matches_target_tree_or_recorded(
        project, _PREFIX, shas["baseline"], target_tree, (), intents
    )


def test_region_restore_refuses_a_staged_only_outside_change(
    tmp_path: Path,
) -> None:
    """Recovery stages the worktree, so a differing staged copy would be lost."""
    project = tmp_path / "project"
    _init_repo(project)
    makefile = project / "Makefile"
    baseline = (
        "USER := baseline\n"
        "# QuickScale module make targets (managed)\n"
        "QS := old\n"
        "# End QuickScale module make targets\n"
    )
    makefile.write_text(baseline)
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")

    makefile.write_text(
        baseline.replace("baseline", "operator-staged").replace(
            "QS := old", "QS := new"
        )
    )
    _git(project, "add", "Makefile")
    makefile.write_text(baseline.replace("QS := old", "QS := new"))
    assert not ownership._region_restore_safe(project, "Makefile")

    makefile.write_text(
        baseline.replace("baseline", "operator-both").replace("QS := old", "QS := new")
    )
    _git(project, "add", "Makefile")
    assert ownership._region_restore_safe(project, "Makefile")


def test_baseline_at_the_pinned_target_is_owned(tmp_path: Path) -> None:
    """A checkout already at the target with its pin is not an unpulled baseline."""
    project, module, shas = _project_with_module(
        tmp_path,
        pulled="# module content\n",
        core_dependency='quickscale-core = ">=0.90.0,<0.91.0"',
    )
    target_tree = ownership._resolve_target_tree(project, "backups", shas["target"])
    assert target_tree is not None
    # The baseline tree differs from the exact split tree only in the preserved
    # pin; it is already the target content.
    assert ownership._module_matches_target_tree_or_recorded(
        project, _PREFIX, shas["baseline"], target_tree
    )


def test_unpulled_target_with_an_added_dependency_is_not_owned(
    tmp_path: Path,
) -> None:
    """A target that adds a dependency is pulled, not accepted as the baseline."""
    project, module, shas = _project_with_module(
        tmp_path,
        pulled="# module content\n",
        core_dependency='quickscale-core = ">=0.90.0,<0.91.0"',
    )
    split = tmp_path / "split"
    _init_repo(split)
    (split / "module.yml").write_text('name: backups\nversion: "0.90.0"\n')
    (split / "pulled.py").write_text("# module content\n")
    (split / "pyproject.toml").write_text(
        f'[project]\nname = "quickscale-module-backups"\n'
        f'version = "0.90.0"\nrequires-python = ">=3.14,<3.15"\n\n'
        f'[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        f"{_PATH_DEPENDENCY}\n\n"
        '[tool.poetry.group.dev.dependencies]\nrequests = "^2.32"\n'
    )
    _git(split, "add", "-A")
    _git(split, "commit", "-qm", "target adds a dependency")
    target = _git(split, "rev-parse", "HEAD")
    _git(project, "fetch", str(split), target)
    target_tree = ownership._resolve_target_tree(project, "backups", target)
    assert target_tree is not None

    # The baseline and target differ only in the pyproject, but the target adds
    # a dependency: the unpulled baseline is not the target.
    assert not ownership._module_matches_target_tree_or_recorded(
        project, _PREFIX, shas["baseline"], target_tree
    )

    # A pull preserves the local pin; the target-with-pin image is owned.
    (module / "pyproject.toml").write_text(
        '[project]\nname = "quickscale-module-backups"\n'
        'version = "0.90.0"\nrequires-python = ">=3.14,<3.15"\n\n'
        '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        'quickscale-core = ">=0.90.0,<0.91.0"\n\n'
        '[tool.poetry.group.dev.dependencies]\nrequests = "^2.32"\n'
    )
    _git(project, "add", "-A", "--", _PREFIX)
    assert ownership._module_matches_target_tree_or_recorded(
        project, _PREFIX, shas["baseline"], target_tree
    )


def test_absent_module_requires_the_proved_index_image(tmp_path: Path) -> None:
    """An absent module is owned only when its index is the baseline or target."""
    project, module, shas = _project_with_module(
        tmp_path, pulled="# old content\n", core_dependency=_PATH_DEPENDENCY
    )
    target_tree = ownership._resolve_target_tree(project, "backups", shas["target"])
    assert target_tree is not None
    shutil.rmtree(module)

    assert ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree
    )

    _git(project, "rm", "-r", "--cached", "--quiet", "--", _PREFIX)
    blob = (
        subprocess.run(
            ["git", "hash-object", "-w", "--stdin"],
            cwd=project,
            input=b"foreign\n",
            check=True,
            capture_output=True,
        )
        .stdout.decode()
        .strip()
    )
    _git(
        project,
        "update-index",
        "--add",
        "--cacheinfo",
        f"100644,{blob},{_PREFIX}/foreign.txt",
    )

    assert not ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree
    )


def test_absent_module_refuses_a_mode_only_index_change(tmp_path: Path) -> None:
    """A mode-only staged change is not the baseline or the recorded target."""
    project, module, shas = _project_with_module(
        tmp_path, pulled="# old content\n", core_dependency=_PATH_DEPENDENCY
    )
    target_tree = ownership._resolve_target_tree(project, "backups", shas["target"])
    assert target_tree is not None
    shutil.rmtree(module)
    assert ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree
    )

    entry = _git(project, "ls-files", "-s", "--", f"{_PREFIX}/pulled.py")
    fields = entry.split(maxsplit=3)
    _git(
        project,
        "update-index",
        "--cacheinfo",
        f"100755,{fields[1]},{fields[3]}",
    )

    assert not ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree
    )


def test_absent_module_refuses_a_staged_bytecode_entry(tmp_path: Path) -> None:
    """An explicitly staged bytecode entry is not the baseline or target image."""
    project, module, shas = _project_with_module(
        tmp_path, pulled="# old content\n", core_dependency=_PATH_DEPENDENCY
    )
    target_tree = ownership._resolve_target_tree(project, "backups", shas["target"])
    assert target_tree is not None
    shutil.rmtree(module)
    assert ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree
    )

    foreign = project / _PREFIX / "foreign.pyc"
    foreign.parent.mkdir(parents=True, exist_ok=True)
    foreign.write_text("bytecode\n")
    _git(project, "add", "--", f"{_PREFIX}/foreign.pyc")

    assert not ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree
    )


def test_baseline_worktree_refuses_a_mode_only_change(tmp_path: Path) -> None:
    """A mode-only worktree change is not the pre-update baseline image."""
    project, module, shas = _project_with_module(
        tmp_path, pulled="# old content\n", core_dependency=_PATH_DEPENDENCY
    )
    target_tree = ownership._resolve_target_tree(project, "backups", shas["target"])
    assert target_tree is not None
    assert ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree
    )

    (module / "pulled.py").chmod(0o755)

    assert not ownership._module_matches_baseline_or_target(
        project, _PREFIX, shas["baseline"], target_tree
    )


def test_staged_only_pin_change_is_not_owned(tmp_path: Path) -> None:
    """A staged pin edit is operator work, not the preserved baseline image."""
    project, module, shas = _project_with_module(
        tmp_path,
        pulled="# module content\n",
        core_dependency='quickscale-core = ">=0.90.0,<0.91.0"',
    )
    target_tree = ownership._resolve_target_tree(project, "backups", shas["target"])
    assert target_tree is not None
    baseline_pin = (module / "pyproject.toml").read_text()
    (module / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = "^0.72"\n'
    )
    _git(project, "add", "--", f"{_PREFIX}/pyproject.toml")
    (module / "pyproject.toml").write_text(baseline_pin)

    assert not ownership._module_matches_target_tree_or_recorded(
        project, _PREFIX, shas["baseline"], target_tree
    )


def test_nested_module_pyproject_repin_is_owned(tmp_path: Path) -> None:
    """The intended repin is recognized at the writer's nested install path."""
    project = tmp_path / "project"
    _init_repo(project)
    module = project / "modules" / "backups"
    nested = module / "quickscale_modules" / "backups"
    nested.mkdir(parents=True)
    (module / "module.yml").write_text('name: backups\nversion: "0.90.0"\n')
    (module / "pulled.py").write_text("# module content\n")
    (nested / "pyproject.toml").write_text(
        '[project]\nname = "quickscale-module-backups"\n'
        'version = "0.90.0"\nrequires-python = ">=3.14,<3.15"\n\n'
        '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        'quickscale-core = ">=0.90.0,<0.91.0"\n'
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    baseline = _git(project, "rev-parse", "HEAD")

    split = tmp_path / "split"
    _init_repo(split)
    split_nested = split / "quickscale_modules" / "backups"
    split_nested.mkdir(parents=True)
    (split / "module.yml").write_text('name: backups\nversion: "0.90.0"\n')
    (split / "pulled.py").write_text("# module content\n")
    (split_nested / "pyproject.toml").write_text(
        '[project]\nname = "quickscale-module-backups"\n'
        'version = "0.90.0"\nrequires-python = ">=3.14,<3.15"\n\n'
        '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        f"{_PATH_DEPENDENCY}\n"
    )
    _git(split, "add", "-A")
    _git(split, "commit", "-qm", "split")
    target = _git(split, "rev-parse", "HEAD")
    _git(project, "fetch", str(split), target)
    target_tree = ownership._resolve_target_tree(project, "backups", target)
    assert target_tree is not None

    # Land the target tree in the worktree and index, then repin the nested pin.
    (nested / "pyproject.toml").write_text(
        '[project]\nname = "quickscale-module-backups"\n'
        'version = "0.90.0"\nrequires-python = ">=3.14,<3.15"\n\n'
        '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        f"{_PATH_DEPENDENCY}\n"
    )
    _git(project, "add", "-A", "--", _PREFIX)
    repin = '[tool.poetry.dependencies]\nquickscale-core = "^0.91"\n'
    (nested / "pyproject.toml").write_text(repin)
    intents = {
        f"{_PREFIX}/quickscale_modules/backups/pyproject.toml": (
            ownership._path_digest(nested / "pyproject.toml")
        )
    }
    assert ownership._module_matches_target_tree_or_recorded(
        project, _PREFIX, baseline, target_tree, (), intents
    )
    assert not ownership._module_matches_target_tree_or_recorded(
        project, _PREFIX, baseline, target_tree
    )

    (nested / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = {path = "../../operator-core"}\n'
    )
    _git(project, "add", "--", f"{_PREFIX}/quickscale_modules/backups/pyproject.toml")
    assert not ownership._module_matches_target_tree_or_recorded(
        project, _PREFIX, baseline, target_tree, (), intents
    )


def test_regenerated_bytecode_is_not_a_digest_input(tmp_path: Path) -> None:
    """Compiled Python files change across imports without operator edits."""
    assert ownership._is_digest_input(tmp_path / "module.pyc") is False
    assert ownership._is_digest_input(tmp_path / "module.pyo") is False
    assert ownership._is_digest_input(tmp_path / "__pycache__" / "module.pyc") is False
    assert ownership._is_digest_input(tmp_path / "module.py") is True


def test_path_digest_reports_an_entry_that_is_neither_file_nor_directory(
    tmp_path: Path,
) -> None:
    """A FIFO is not a file or directory and cannot be digested as one."""
    fifo = tmp_path / "stage-pipe"
    os.mkfifo(fifo)

    assert ownership._path_digest(fifo) == "other"


def test_region_restore_refuses_a_staged_file_missing_from_the_worktree(
    tmp_path: Path,
) -> None:
    """Staging a restore would recreate a file the operator deleted."""
    project = tmp_path / "project"
    _init_repo(project)
    makefile = project / "Makefile"
    makefile.write_text("USER := baseline\n", encoding="utf-8")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    makefile.write_text("USER := operator\n", encoding="utf-8")
    _git(project, "add", "Makefile")
    makefile.unlink()

    assert ownership._region_restore_safe(project, "Makefile") is False


def _fixture_package_step() -> ProjectContractStep:
    return ProjectContractStep(
        id="fixture-package",
        minimum="0.89.0",
        title="Temporary package step",
        step_class="package",
        manual_adoption_steps=["Update the QuickScale dependency to this release."],
        package_minimum="0.90.0",
    )


def _write_pin_state(
    project: Path, *, pin: str, version: str, ui_pin: str | None = None
) -> None:
    """Write the root pins, lock entries and fake interpreter the proof reads."""
    (project / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        f'quickscale-core = "{pin}"\n'
        f'quickscale-ui = "{ui_pin or pin}"\n',
        encoding="utf-8",
    )
    (project / "poetry.lock").write_text(
        "".join(
            f'[[package]]\nname = "{name}"\nversion = "{version}"\n'
            for name in ("quickscale-core", "quickscale-ui")
        ),
        encoding="utf-8",
    )
    bin_dir = project / ".venv" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "python"
    payload = json.dumps({"quickscale-core": version, "quickscale-ui": version})
    script.write_text(f"#!/bin/sh\nprintf \"%s\\n\" '{payload}'\n", encoding="utf-8")
    script.chmod(0o755)


def _finalize_scenario(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    satisfying: bool,
    step: ProjectContractStep | None = None,
    pin: str | None = None,
    ui_pin: str | None = None,
    version: str | None = None,
) -> tuple[Path, str, journal._ModuleUpdateTarget]:
    """A recorded step at the finalize seam, its pin proof either way."""
    project, _module, shas = _project_with_module(
        tmp_path, pulled="# old content\n", core_dependency=_PATH_DEPENDENCY
    )
    _write_pin_state(
        project,
        pin=pin or (">=0.90.0,<0.91.0" if satisfying else ">=0.89.0,<0.90.0"),
        ui_pin=ui_pin,
        version=version or ("0.90.0" if satisfying else "0.89.0"),
    )
    chosen_step = step or _fixture_package_step()
    state = QuickScaleState(
        version="1",
        project=ProjectState(
            slug="project",
            package="project",
            theme="showcase_react",
            project_contract="0.89.0",
            adopted_contract_steps=[chosen_step.id],
        ),
        modules={
            "backups": ModuleState(
                name="backups",
                version="0.89.0",
                commit_sha=shas["baseline"],
                prefix=_PREFIX,
                branch="splits/backups-module",
                installed_at="2026-01-01T00:00:00",
            )
        },
    )
    StateManager(project).save(state)
    _git(project, "add", "-A", "--", "pyproject.toml", "poetry.lock", ".quickscale")
    _git(project, "commit", "-qm", "pin baseline")
    head = _git(project, "rev-parse", "HEAD")
    target = journal._ModuleUpdateTarget(
        "backups", "0.91.0", "splits/backups-module", shas["target"]
    )
    journal._write_update_journal(project, pre_update_head=head, targets=(target,))

    monkeypatch.setattr(
        _contract_vintage, "load_declared_project_steps", lambda: (chosen_step,)
    )
    monkeypatch.setattr(
        _vintage_support, "load_declared_project_steps", lambda: (chosen_step,)
    )
    monkeypatch.setattr(
        _module_update_finalize, "load_declared_project_steps", lambda: (chosen_step,)
    )
    monkeypatch.setattr(
        "quickscale_cli.commands._module_embed._sync_module_dependencies",
        lambda *args, **kwargs: True,
    )
    monkeypatch.setattr(
        _module_update_io,
        "_prepare_update_lockfile",
        lambda *args, **kwargs: (True, b"lock\n"),
    )
    monkeypatch.setattr(
        _module_update_io, "_publish_update_bytes", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        _module_update, "_regenerate_update_wiring", lambda *a, **k: True
    )
    monkeypatch.setattr(
        _module_update_io, "_commit_module_update_set", lambda *a, **k: None
    )
    return project, head, target


def test_finalize_rejects_a_stale_recorded_package_proof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A plain finalize refuses before publication when a recorded proof broke.

    The dependency sync left the root pin below the recorded package
    step's floor, so the locked publication must not advance the module
    versions or clear the journal over the stale target.
    """
    project, head, target = _finalize_scenario(tmp_path, monkeypatch, satisfying=False)
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    with pytest.raises(click.ClickException, match="fixture-package"):
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=False
        )

    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def test_finalize_publishes_when_the_recorded_package_proof_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same recorded step publishes once its pin proof holds."""
    project, _head, target = _finalize_scenario(tmp_path, monkeypatch, satisfying=True)
    state = ProjectStateManager(project).load_state()
    assert state is not None

    outcome = _module_update_finalize._finalize_update_set(
        project, state, [target], confirm_contract_adoption=False
    )

    assert outcome.failed_modules == []
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.modules["backups"].version == "0.91.0"
    assert reloaded.modules["backups"].commit_sha == target.commit_sha


def test_finalize_acknowledgement_bypasses_a_stale_recorded_package_proof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Acknowledgement keeps its bypass for package gaps at publication."""
    project, _head, target = _finalize_scenario(tmp_path, monkeypatch, satisfying=False)
    state = ProjectStateManager(project).load_state()
    assert state is not None

    outcome = _module_update_finalize._finalize_update_set(
        project,
        state,
        [target],
        confirm_contract_adoption=False,
        acknowledge_contract_vintage=True,
    )

    assert outcome.failed_modules == []
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.modules["backups"].version == "0.91.0"


def _fixture_lockstep_step() -> ProjectContractStep:
    return ProjectContractStep(
        id="fixture-lockstep",
        minimum="0.89.0",
        title="Temporary lockstep step",
        step_class="manual",
        manual_adoption_steps=["Keep the UI pin in lockstep with core."],
        content_check=ContractContentCheck(
            targets=(
                ContentCheckTarget(
                    path="pyproject.toml", toml_lockstep_dependency="quickscale-ui"
                ),
            )
        ),
    )


def test_finalize_lockstep_refusal_offers_no_acknowledged_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A recorded lockstep gap is not bypassable, so guidance omits that offer.

    The core and UI pins no longer admit a shared version, so both the
    plain and the acknowledged finalize refuse; neither diagnostic may
    prescribe the acknowledged retry that would refuse again.
    """
    project, head, target = _finalize_scenario(
        tmp_path,
        monkeypatch,
        satisfying=False,
        step=_fixture_lockstep_step(),
        pin=">=0.91.0,<0.92.0",
        ui_pin=">=0.90.0,<0.91.0",
        version="0.91.0",
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    with pytest.raises(click.ClickException) as plain:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=False
        )
    plain_message = plain.value.format_message()
    assert "fixture-lockstep" in plain_message
    assert "--acknowledge-contract-vintage" not in plain_message
    assert "git reset --mixed <pre_update_head>" in plain_message
    assert "preserve pre-existing ignored files such as .env" in plain_message
    assert ".quickscale/update-staging/" in plain_message

    with pytest.raises(click.ClickException) as acknowledged:
        _module_update_finalize._finalize_update_set(
            project,
            state,
            [target],
            confirm_contract_adoption=False,
            acknowledge_contract_vintage=True,
        )
    assert "--acknowledge-contract-vintage" not in acknowledged.value.format_message()

    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def _fixture_module_step() -> ProjectContractStep:
    return ProjectContractStep(
        id="fixture-module-witness",
        minimum="0.89.0",
        title="Temporary module witness step",
        step_class="manual",
        manual_adoption_steps=["Adopt the module source marker."],
        content_check=ContractContentCheck(
            targets=(
                ContentCheckTarget(
                    path="modules/backups/services.py", contains="fixed marker"
                ),
            )
        ),
    )


def test_finalize_module_witness_refusal_directs_to_sealed_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A sealed-module witness gap is not a local tracked fix.

    Editing and committing the pulled module tree would be drift the
    next update refuses, so the plain diagnostic directs the correction
    to a re-sealed candidate; an acknowledged resume still publishes
    the recorded set with the content gap outstanding.
    """
    project, _head, target = _finalize_scenario(
        tmp_path,
        monkeypatch,
        satisfying=True,
        step=_fixture_module_step(),
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    with pytest.raises(click.ClickException) as plain:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=False
        )
    message = plain.value.format_message()
    assert "fixture-module-witness" in message
    assert "sealed candidate" in message
    assert "commit the tracked fix" not in message
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before

    outcome = _module_update_finalize._finalize_update_set(
        project,
        state,
        [target],
        confirm_contract_adoption=False,
        acknowledge_contract_vintage=True,
    )

    assert outcome.failed_modules == []
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.modules["backups"].version == "0.91.0"


# Captured at import, before the autouse seal stub replaces them: the
# sealed-delivery tests restore the real tag resolution they prove.
_REAL_RESOLVE_REMOTE_TAG = _git_tags.resolve_remote_tag


def _restore_real_tag_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    """Undo the autouse seal stub so tag lookup reaches the local remote."""
    monkeypatch.setattr(
        "quickscale_core.utils.git_tags.resolve_remote_tag",
        _REAL_RESOLVE_REMOTE_TAG,
    )


_CANDIDATE_SERVICES = "def typed_value(value):\n    return value\n"
_BASELINE_SERVICES = "def _typed_value_error(value):\n    return value\n"
_PATH_PIN = '{path = "../../quickscale_core"}'
_BASELINE_PIN = '">=0.90.0,<0.91.0"'


def _forms_pyproject(*, core_dependency: str, version: str = "0.91.0") -> str:
    """Return one Forms module pyproject with the given core pin form."""
    return (
        "[project]\n"
        'name = "quickscale-module-forms"\n'
        f'version = "{version}"\n'
        'requires-python = ">=3.14,<3.15"\n\n'
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        f"quickscale-core = {core_dependency}\n"
    )


def _forms_candidate_pyproject() -> str:
    """Return the sealed candidate pyproject, path pin and all."""
    return _forms_pyproject(core_dependency=_PATH_PIN)


def _write_forms_tree(
    root: Path,
    *,
    services: str,
    pyproject: str,
    version: str,
    legacy: bool = False,
) -> None:
    """Write one Forms module tree at *root*."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "module.yml").write_text(f'name: forms\nversion: "{version}"\n')
    (root / "services.py").write_text(services)
    (root / "pyproject.toml").write_text(pyproject)
    if legacy:
        (root / "legacy.py").write_text("# stale local remnant\n")


def _sealed_forms_remote(
    tmp_path: Path,
    *,
    branch_moves: bool = False,
    candidate_pyproject: str | None = None,
) -> tuple[Path, str, str]:
    """Build a bare split remote; return (remote, candidate sha, branch sha)."""
    split = tmp_path / "split-forms"
    _init_repo(split)
    _write_forms_tree(
        split,
        services=_CANDIDATE_SERVICES,
        pyproject=candidate_pyproject or _forms_candidate_pyproject(),
        version="0.91.0",
    )
    _git(split, "add", "-A")
    _git(split, "commit", "-qm", "sealed candidate")
    candidate = _git(split, "rev-parse", "HEAD")
    bare = tmp_path / "remote.git"
    _git(tmp_path, "init", "--bare", "-q", str(bare))
    _git(split, "tag", "-a", "splits/forms-module/0.91.0", "-m", "seal", candidate)
    _git(
        split,
        "push",
        "-q",
        str(bare),
        f"{candidate}:refs/heads/splits/forms-module",
        "refs/tags/splits/forms-module/0.91.0",
    )
    branch_sha = candidate
    if branch_moves:
        (split / "services.py").write_text("# moved branch content\n")
        _git(split, "add", "-A")
        _git(split, "commit", "-qm", "branch moved after sealing")
        branch_sha = _git(split, "rev-parse", "HEAD")
        _git(
            split,
            "push",
            "-q",
            str(bare),
            f"{branch_sha}:refs/heads/splits/forms-module",
        )
    return bare, candidate, branch_sha


def _sealed_forms_project(
    tmp_path: Path, bare: Path, recorded_sha: str
) -> tuple[Path, Path, journal._UpdateJournal]:
    """Build a project at the Forms baseline with a journaled sealed target."""
    project = tmp_path / "project"
    _init_repo(project)
    module = project / "modules" / "forms"
    _write_forms_tree(
        module,
        services=_BASELINE_SERVICES,
        pyproject=_forms_pyproject(core_dependency=_BASELINE_PIN, version="0.90.0"),
        version="0.90.0",
        legacy=True,
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline")
    head = _git(project, "rev-parse", "HEAD")
    _git(project, "fetch", "-q", str(bare), recorded_sha)
    journal._write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            journal._ModuleUpdateTarget(
                "forms", "0.91.0", "splits/forms-module", recorded_sha
            ),
        ),
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    return project, module, recorded


def _land_sealed_forms(
    project: Path,
    module: Path,
    *,
    services: str = _CANDIDATE_SERVICES,
    pyproject: str | None = None,
    keep_legacy: bool = False,
) -> None:
    """Land one final Forms image in the worktree and index."""
    _write_forms_tree(
        module,
        services=services,
        pyproject=pyproject or _forms_pyproject(core_dependency=_BASELINE_PIN),
        version="0.91.0",
        legacy=keep_legacy,
    )
    if not keep_legacy:
        (module / "legacy.py").unlink(missing_ok=True)
    _git(project, "add", "-A", "--", "modules/forms")


def test_sealed_delivery_proves_after_upstream_helper_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unchanged sealed result proves delivery despite the rename.

    The sealed candidate renamed the helper the recorded text witness
    names; the final tree still equals the seal apart from the preserved
    baseline lockstep pin, which is the one enumerated managed
    exception, so the proof passes.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    _land_sealed_forms(project, module)

    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_delivery_stays_pending_for_edited_module_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A local edit inside the sealed tree is divergence, not delivery."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    _land_sealed_forms(project, module, services=_CANDIDATE_SERVICES + "# local edit\n")

    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/services.py",)


def test_sealed_delivery_stays_pending_for_stale_local_merge_remnant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A baseline file the seal dropped survives a stale merge as pending."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    _land_sealed_forms(project, module, keep_legacy=True)

    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/legacy.py",)


def test_sealed_delivery_stays_pending_for_unknown_pyproject_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pyproject divergence beyond the lockstep pin is not enumerated."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    _land_sealed_forms(
        project,
        module,
        pyproject=_forms_pyproject(core_dependency=_BASELINE_PIN)
        + 'requests = "^2.32"\n',
    )

    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_delivery_names_ignored_file_and_rejected_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ignored files and a rejected pin image name their exact paths.

    The ignored entry already arrives project-relative, so the report
    carries it once-prefixed, beside the pyproject path its rejected pin
    divergence earns.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    (project / ".gitignore").write_text(".env\n")
    _git(project, "add", "-A", "--", ".gitignore")
    _git(project, "commit", "-qm", "ignore env files")
    _land_sealed_forms(
        project,
        module,
        pyproject=_forms_pyproject(core_dependency=_BASELINE_PIN)
        + 'requests = "^2.32"\n',
    )
    (module / ".env").write_text("SECRET=hidden\n")

    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == (
        "modules/forms/.env",
        "modules/forms/pyproject.toml",
    )


def test_sealed_delivery_proves_recorded_intent_repin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The journal's recorded intended repin is the other managed exception.

    Dependency sync planned this exact pin image before publishing it, so
    the journal intent owns the divergence from the sealed candidate.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    repin = _forms_pyproject(core_dependency='"^0.91"')
    journal._record_update_journal_intents(
        project,
        {"modules/forms/pyproject.toml": journal._digest_bytes(repin.encode())},
    )
    recorded = journal._load_update_journal(project)
    assert recorded is not None
    _land_sealed_forms(project, module, pyproject=repin)

    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_delivery_stays_pending_when_branch_moved_from_seal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A recorded target the seal tag no longer carries stays unproven."""
    _restore_real_tag_resolution(monkeypatch)
    bare, _candidate, branch_sha = _sealed_forms_remote(tmp_path, branch_moves=True)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, branch_sha)
    _land_sealed_forms(project, module)

    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert not proof.proven
    assert "sealed tag" in proof.reason


def test_sealed_delivery_filter_drops_only_proven_module_failures() -> None:
    """Only failures under a proven module settle; everything else stays."""
    proven_failure = ContentCheckResult(
        step_id="fixture-forms",
        path="modules/forms/services.py",
        outcome=CHECK_FAILED,
        reason="target does not contain the declared text",
    )
    host_failure = ContentCheckResult(
        step_id="fixture-forms",
        path="templates/forms/page.html",
        outcome=CHECK_FAILED,
        reason="target does not contain the declared text",
    )
    other_module_failure = ContentCheckResult(
        step_id="fixture-blog",
        path="modules/blog/views.py",
        outcome=CHECK_FAILED,
        reason="target does not contain the declared text",
    )

    kept = without_sealed_delivery_failures(
        (proven_failure, host_failure, other_module_failure), ("forms",)
    )

    assert kept == (host_failure, other_module_failure)
    assert without_sealed_delivery_failures((proven_failure,), ()) == (proven_failure,)


def test_sealed_delivery_lookup_failure_is_unreadable_not_divergent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A seal lookup failure is unreadable evidence, not divergence.

    The pulled tree may be the sealed candidate, but the tag lookup
    itself fails: the proof stays unproven with its reason and marks
    the seal unreadable, so finalization can direct a resume of the
    same transaction instead of a reset.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    _land_sealed_forms(project, module)

    def _fail_lookup(*_args: object, **_kwargs: object) -> str:
        raise _UpdateSealUnreadableError("sealed release tag lookup timed out")

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_seal._sealed_tag_tree", _fail_lookup
    )
    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert not proof.proven
    assert proof.seal_unreadable
    assert proof.divergent_paths == ()
    assert "timed out" in proof.reason


def test_finalize_unreadable_seal_resumes_same_transaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unreadable seal refuses toward resume, never toward reset.

    The recorded witness still verifies, but the tag lookup fails
    transiently: finalization refuses before publication while
    directing the operator to restore access and resume the same
    journal, with state bytes and HEAD unchanged.
    """
    project, head, target = _forms_finalize_scenario(
        tmp_path, monkeypatch, services=_BASELINE_SERVICES
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    def _fail_lookup(*_args: object, **_kwargs: object) -> str:
        raise _UpdateSealUnreadableError("sealed release tag lookup timed out")

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_seal._sealed_tag_tree", _fail_lookup
    )
    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=False
        )

    message = raised.value.format_message()
    assert "could not read the sealed tree" in message
    assert "resume this same transaction" in message
    assert "git reset --mixed" not in message
    assert "needs no reset or fresh transaction" in message
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def test_finalize_unreadable_seal_with_module_failure_resumes_same_transaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A renamed witness plus an unreadable seal still resumes, no reset.

    The recorded witness fails on the sealed candidate and the tag
    lookup fails transiently: the proof may settle the failure once
    the seal can be read, so the refusal directs restored access and
    a resume of the same journal rather than a reset.
    """
    project, head, target = _forms_finalize_scenario(
        tmp_path, monkeypatch, services=_CANDIDATE_SERVICES
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    def _fail_lookup(*_args: object, **_kwargs: object) -> str:
        raise _UpdateSealUnreadableError("sealed release tag lookup timed out")

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_seal._sealed_tag_tree", _fail_lookup
    )
    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=False
        )

    message = raised.value.format_message()
    assert "Sealed-delivery proof unavailable" in message
    assert "resume this same transaction" in message
    assert "git reset --mixed" not in message
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def _fixture_forms_step(minimum: str = "0.89.0") -> ProjectContractStep:
    return ProjectContractStep(
        id="fixture-forms-witness",
        minimum=minimum,
        title="Temporary Forms witness step",
        step_class="manual",
        manual_adoption_steps=["Adopt the sealed Forms helper."],
        content_check=ContractContentCheck(
            targets=(
                ContentCheckTarget(
                    path="modules/forms/services.py",
                    contains="_typed_value_error",
                ),
            )
        ),
    )


def _forms_finalize_scenario(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    services: str,
    sync_records_repin: bool = False,
    step_minimum: str = "0.89.0",
    project_contract: str = "0.89.0",
    also_lockstep: bool = False,
    package_gap: bool = False,
) -> tuple[Path, str, journal._ModuleUpdateTarget]:
    """A recorded Forms witness at the finalize seam over a sealed remote."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    _land_sealed_forms(project, module, services=services)
    if package_gap:
        _write_pin_state(project, pin=">=0.89.0,<0.90.0", version="0.89.0")
    elif also_lockstep:
        _write_pin_state(
            project,
            pin=">=0.91.0,<0.92.0",
            ui_pin=">=0.90.0,<0.91.0",
            version="0.91.0",
        )
    else:
        _write_pin_state(project, pin=">=0.90.0,<0.91.0", version="0.90.0")
    step = _fixture_forms_step(step_minimum)
    extra_steps = (_fixture_lockstep_step(),) if also_lockstep else ()
    if package_gap:
        extra_steps = (*extra_steps, _fixture_package_step())
    declared_steps = (step, *extra_steps)
    state = QuickScaleState(
        version="1",
        project=ProjectState(
            slug="project",
            package="project",
            theme="showcase_react",
            project_contract=project_contract,
            adopted_contract_steps=[item.id for item in declared_steps],
        ),
        modules={
            "forms": ModuleState(
                name="forms",
                version="0.90.0",
                commit_sha=recorded.pre_update_head,
                prefix="modules/forms",
                branch="splits/forms-module",
                installed_at="2026-01-01T00:00:00",
            )
        },
    )
    StateManager(project).save(state)
    _git(
        project,
        "add",
        "-A",
        "--",
        "pyproject.toml",
        "poetry.lock",
        ".quickscale",
        "modules/forms",
    )
    _git(project, "commit", "-qm", "pin baseline")
    head = _git(project, "rev-parse", "HEAD")
    # The journal still records the pre-update baseline the proof judges
    # its pin exception against; only its head moves to the pin baseline.
    journal._write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            journal._ModuleUpdateTarget(
                "forms", "0.91.0", "splits/forms-module", candidate
            ),
        ),
    )
    monkeypatch.setattr(_module_update, "_MODULE_UPDATE_REMOTE", str(bare))
    monkeypatch.setattr(
        _contract_vintage, "load_declared_project_steps", lambda: declared_steps
    )
    monkeypatch.setattr(
        _vintage_support, "load_declared_project_steps", lambda: declared_steps
    )
    if sync_records_repin:

        def _repin_sync(*args: object, **kwargs: object) -> bool:
            repin = _forms_pyproject(core_dependency='"^0.91"')
            path = Path(str(args[0])) / "modules/forms/pyproject.toml"
            on_prepare = kwargs.get("on_prepare")
            on_publish = kwargs.get("on_publish")
            if callable(on_prepare):
                on_prepare(path, repin.encode())
            path.write_text(repin)
            if callable(on_publish):
                on_publish(path, repin.encode())
            return True

        sync_double: object = _repin_sync
    else:
        sync_double = lambda *args, **kwargs: True  # noqa: E731
    monkeypatch.setattr(
        "quickscale_cli.commands._module_embed._sync_module_dependencies",
        sync_double,
    )
    monkeypatch.setattr(
        _module_update_io,
        "_prepare_update_lockfile",
        lambda *args, **kwargs: (True, b"lock\n"),
    )
    monkeypatch.setattr(
        _module_update_io, "_publish_update_bytes", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        _module_update, "_regenerate_update_wiring", lambda *a, **k: True
    )
    monkeypatch.setattr(
        _module_update_io, "_commit_module_update_set", lambda *a, **k: None
    )
    target = journal._ModuleUpdateTarget(
        "forms", "0.91.0", "splits/forms-module", candidate
    )
    return project, head, target


def test_finalize_sealed_forms_delivery_proves_after_helper_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A sealed Forms tree settles the renamed witness without a token write.

    The recorded witness names the pre-rename helper, so the text check
    fails on the sealed candidate; the delivery proof passes, finalization
    publishes, and the recorded token set is untouched by the proof.
    """
    project, _head, target = _forms_finalize_scenario(
        tmp_path, monkeypatch, services=_CANDIDATE_SERVICES
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    adopted_before = list(state.project.adopted_contract_steps or [])

    outcome = _module_update_finalize._finalize_update_set(
        project, state, [target], confirm_contract_adoption=False
    )

    assert outcome.failed_modules == []
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.modules["forms"].version == "0.91.0"
    assert reloaded.modules["forms"].commit_sha == target.commit_sha
    assert list(reloaded.project.adopted_contract_steps or []) == adopted_before
    # The proof excuses only the publication refusal: the still-failing
    # text witness keeps the completion scalar from advancing.
    assert not reloaded.project.contract_version


@pytest.mark.parametrize("reader", [_recorded_evidence, _contract_vintage_recording])
@pytest.mark.parametrize("failure", ["seal", "local"])
def test_finalize_recorded_sealed_read_failure_resumes_same_transaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reader, failure: str
) -> None:
    """A read failure after an intact transaction proof requires repair, not reset."""
    project, head, target = _forms_finalize_scenario(
        tmp_path, monkeypatch, services=_CANDIDATE_SERVICES
    )
    sealed = next(
        step
        for step in _module_update_finalize.load_declared_project_steps()
        if step.id == "forms-public-page-metadata-sealed"
    )
    for owner in (_contract_vintage, _vintage_support):
        monkeypatch.setattr(owner, "load_declared_project_steps", lambda: (sealed,))
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state.project.adopted_contract_steps = [sealed.id]
    state_path = project / ".quickscale" / "state.yml"
    state_before = state_path.read_bytes()
    for owner in (_recorded_evidence, _contract_vintage_recording):
        monkeypatch.setattr(
            owner,
            "_sealed_proof_provider",
            lambda *_args, **_kwargs: (
                lambda module, _minimum: _SealedDeliveryProof(module, True)
            ),
        )
    monkeypatch.setattr(
        reader,
        "_sealed_proof_provider",
        lambda *_args, **_kwargs: (
            lambda module, _minimum: _SealedDeliveryProof(
                module,
                False,
                reason="fixture: independent proof read failed",
                seal_unreadable=failure == "seal",
                local_unreadable=failure == "local",
            )
        ),
    )

    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=False
        )

    message = raised.value.format_message()
    assert sealed.id in message
    assert "fixture: independent proof read failed" in message
    assert "resume this same transaction" in message
    assert ("restore access to the module remote" in message) == (failure == "seal")
    assert ("repair the local repository read" in message) == (failure == "local")
    assert "re-seal" not in message
    assert "git reset" not in message
    assert state_path.read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


@pytest.mark.parametrize("mint_check", [1, 2], ids=["gate", "recorder"])
def test_finalize_confirmed_mint_seal_read_failure_preserves_confirmation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mint_check: int
) -> None:
    """A read failure specifically in either mint check keeps the same transaction."""
    project, head, target = _forms_finalize_scenario(
        tmp_path, monkeypatch, services=_CANDIDATE_SERVICES
    )
    sealed = next(
        step
        for step in _module_update_finalize.load_declared_project_steps()
        if step.id == "forms-public-page-metadata-sealed"
    )
    for owner in (_contract_vintage, _vintage_support):
        monkeypatch.setattr(owner, "load_declared_project_steps", lambda: (sealed,))
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state.project.adopted_contract_steps = [sealed.id]
    state.modules["backups"] = ModuleState(
        name="backups",
        version="0.91.0",
        commit_sha=target.commit_sha,
        prefix="modules/backups",
        branch="splits/backups-module",
        installed_at="2026-01-01T00:00:00",
    )
    for owner in (_recorded_evidence, _contract_vintage_recording):
        monkeypatch.setattr(
            owner,
            "_sealed_proof_provider",
            lambda *_args, **_kwargs: (
                lambda module, _minimum: _SealedDeliveryProof(module, True)
            ),
        )
    verify = _contract_vintage_recording._recorded_content_check_failures
    checks = 0

    def fail_one_read(*args, **kwargs):
        nonlocal checks
        checks += 1
        if checks == mint_check:
            kwargs["sealed_proof_provider"] = lambda module, _min: _SealedDeliveryProof(
                module,
                False,
                reason="fixture: mint seal read failed",
                seal_unreadable=True,
            )
        return verify(*args, **kwargs)

    monkeypatch.setattr(
        _contract_vintage_recording, "_recorded_content_check_failures", fail_one_read
    )
    state_path = project / ".quickscale" / "state.yml"
    state_before = state_path.read_bytes()
    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=True
        )

    message = raised.value.format_message()
    assert checks == mint_check
    assert sealed.id in message
    assert "fixture: mint seal read failed" in message
    assert "restore access to the module remote" in message
    assert "quickscale update --confirm-contract-adoption" in message
    assert "resume this same transaction" in message
    assert "re-seal" not in message and "git reset" not in message
    assert state_path.read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def test_finalize_unproven_sealed_forms_refuses_with_guidance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An edited sealed Forms tree refuses and names its divergence.

    The final tree carries a local edit past the sealed candidate, so no
    proof settles the witness: finalization refuses before publication
    with upstream/override guidance, state bytes unchanged, journal kept.
    """
    project, head, target = _forms_finalize_scenario(
        tmp_path,
        monkeypatch,
        services=_CANDIDATE_SERVICES + "# local edit\n",
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=False
        )

    message = raised.value.format_message()
    assert "fixture-forms-witness" in message
    assert "diverges from its sealed tree" in message
    assert "modules/forms/services.py" in message
    assert "project-owned code outside the module tree" in message
    # No acknowledged-resume publication offer: acknowledgement would
    # refuse on the same unproven seal proof.
    assert "An acknowledged resume publishes" not in message
    assert "either resume with" not in message
    assert "Restore every named target before retrying" not in message
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def test_finalize_lockstep_with_unreadable_seal_prescribes_one_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A lockstep refusal plus an unreadable seal share one recovery.

    The tag lookup fails transiently while a recorded lockstep pin
    refuses: the refusal prescribes the manual host-pin repair and
    aligns the seal clause to the fresh transaction that repair
    requires, never a same-journal resume the reset forbids.
    """
    project, head, target = _forms_finalize_scenario(
        tmp_path,
        monkeypatch,
        services=_BASELINE_SERVICES,
        also_lockstep=True,
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    def _fail_lookup(*_args: object, **_kwargs: object) -> str:
        raise GitError("sealed release tag lookup timed out")

    monkeypatch.setattr(
        "quickscale_core.utils.git_tags.resolve_remote_tag", _fail_lookup
    )
    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project,
            state,
            [target],
            confirm_contract_adoption=False,
            acknowledge_contract_vintage=True,
        )

    message = raised.value.format_message()
    assert "fixture-lockstep" in message
    assert "repair the host pin" in message
    assert "git reset --mixed" in message
    assert "resume this same transaction" not in message
    assert "fresh transaction the recovery above prescribes" in message
    assert "with the original options" in message
    assert message.index("repair the host pin") < message.index(
        "fresh transaction the recovery above prescribes"
    )
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def test_finalize_confirmed_unreadable_seal_preserves_confirmation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A confirming refusal keeps confirmation in its retry instruction.

    The recorded witness fails on the sealed rename and the tag lookup
    fails transiently: the recovery re-runs with the confirmation flag
    named, states the witness still binds confirmation, and offers
    plain publication only as the explicit alternative.
    """
    project, head, target = _forms_finalize_scenario(
        tmp_path, monkeypatch, services=_CANDIDATE_SERVICES
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    def _fail_lookup(*_args: object, **_kwargs: object) -> str:
        raise _UpdateSealUnreadableError("sealed release tag lookup timed out")

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_seal._sealed_tag_tree", _fail_lookup
    )
    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=True
        )

    message = raised.value.format_message()
    assert "--confirm-contract-adoption" in message
    assert "resume this same transaction" in message
    assert "still requires the declared witness" in message
    assert "plain semantics is the explicit alternative" in message
    assert "git reset --mixed" not in message
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def test_finalize_local_tree_read_failure_resumes_same_transaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A local final-tree read failure is not a remote seal failure.

    The seal resolves but the local worktree tree cannot be read: the
    refusal directs repairing the local read and resuming the same
    journal, never repairing the remote.
    """
    project, head, target = _forms_finalize_scenario(
        tmp_path, monkeypatch, services=_BASELINE_SERVICES
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_target._worktree_tree_status",
        lambda *_args, **_kwargs: ("unreadable", None),
    )
    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=False
        )

    message = raised.value.format_message()
    assert "could not read the final module tree locally" in message
    assert "Restore access to the module remote" not in message
    assert "resume this same transaction" in message
    assert "git reset --mixed" not in message
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def test_sealed_delivery_raised_local_failure_is_local_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A raised local inspection failure is unreadable, not divergence.

    The seal resolves, but inspecting ignored files locally raises:
    the proof stays unproven as a local read failure with no divergent
    paths, so recovery repairs the local read and resumes.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    _land_sealed_forms(project, module)

    def _fail_inspect(*_args: object, **_kwargs: object) -> list[str]:
        raise journal._UpdateJournalError("Cannot inspect ignored files")

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_ownership._ignored_files_under",
        _fail_inspect,
    )
    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert not proof.proven
    assert proof.local_unreadable
    assert not proof.seal_unreadable
    assert proof.divergent_paths == ()


def test_sealed_delivery_baseline_pin_read_failure_is_local_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A baseline-pin read failure is local evidence trouble, not divergence.

    The seal resolves and the installed pin image is correct, but
    reading the recorded baseline pin fails (a journal-classified read
    error, then a process-spawn failure): both stay unproven as local
    unreadable evidence so recovery repairs the local read and resumes
    the same transaction.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    _land_sealed_forms(project, module)

    def _fail_digest(*_args: object, **_kwargs: object) -> str:
        raise journal._UpdateJournalError(
            "Cannot read the recorded baseline of 'modules/forms/pyproject.toml'."
        )

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_ownership._commit_path_digest",
        _fail_digest,
    )
    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )
    assert not proof.proven
    assert proof.local_unreadable
    assert not proof.seal_unreadable
    assert proof.divergent_paths == ()

    def _fail_spawn(*_args: object, **_kwargs: object) -> str:
        raise BlockingIOError("Resource temporarily unavailable")

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_ownership._commit_path_digest",
        _fail_spawn,
    )
    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )
    assert not proof.proven
    assert proof.local_unreadable
    assert not proof.seal_unreadable
    assert proof.divergent_paths == ()


def test_sealed_delivery_unreadable_baseline_pin_blob_is_local_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A baseline pin blob Git cannot read is local evidence trouble.

    The tree entry exists but its loose blob object is gone, so
    ``git cat-file`` fails exactly as it would for a genuinely absent
    pin: the proof distinguishes the two by the tree listing and
    stays unproven as local unreadable instead of divergent.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    _land_sealed_forms(project, module)
    entry = _git(
        project,
        "ls-tree",
        recorded.pre_update_head,
        "--",
        "modules/forms/pyproject.toml",
    )
    blob_sha = entry.split()[2]
    object_path = project / ".git" / "objects" / blob_sha[:2] / blob_sha[2:]
    assert object_path.is_file()
    object_path.unlink()

    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert not proof.proven
    assert proof.local_unreadable
    assert not proof.seal_unreadable
    assert proof.divergent_paths == ()


def _object_store_snapshot(project: Path) -> tuple[str, ...]:
    """Return the sorted live object-store file list for *project*."""
    objects = project / ".git" / "objects"
    return tuple(
        sorted(
            str(path.relative_to(objects))
            for path in objects.rglob("*")
            if path.is_file()
        )
    )


def _git_dir_snapshot(
    project: Path,
) -> tuple[tuple[str, bool, int, int, int, int, str], ...]:
    """Return ``(path, is_dir, size, mtime_ns, ctime_ns, nlink, sha256)`` under `.git`."""
    import hashlib

    git_dir = project / ".git"
    rows: list[tuple[str, bool, int, int, int, int, str]] = []
    for path in sorted(git_dir.rglob("*")):
        try:
            stat = path.stat()
            digest = (
                hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""
            )
        except FileNotFoundError:
            # A transient Git file (such as a maintenance lock from a
            # repository this helper did not fixture) vanished between
            # enumeration and stat; it is not proof evidence.
            continue
        rows.append(
            (
                str(path.relative_to(git_dir)),
                path.is_dir(),
                stat.st_size,
                stat.st_mtime_ns,
                stat.st_ctime_ns,
                stat.st_nlink,
                digest,
            )
        )
    return tuple(rows)


def _committed_sealed_forms_project(
    tmp_path: Path,
    bare: Path,
    candidate: str,
    *,
    core_dependency: str = '">=0.91.0,<0.92.0"',
    fetch_candidate: bool = True,
) -> tuple[Path, Path]:
    """Build a clean committed project carrying the sealed Forms receipt.

    The module tree is the sealed candidate with the given core pin
    committed, a manual host file sits outside the module tree, and
    ``ModuleState`` records version/commit/branch.  No update journal
    exists at any point.
    """
    project = tmp_path / "project"
    _init_repo(project)
    module = project / "modules" / "forms"
    _write_forms_tree(
        module,
        services=_CANDIDATE_SERVICES,
        pyproject=_forms_pyproject(core_dependency=core_dependency),
        version="0.91.0",
    )
    host = project / "templates" / "forms" / "page.html"
    host.parent.mkdir(parents=True)
    host.write_text("custom host action\n")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "installed sealed forms")
    state = QuickScaleState(
        version="1",
        project=ProjectState(
            slug="project",
            package="project",
            theme="showcase_react",
        ),
        modules={
            "forms": ModuleState(
                name="forms",
                version="0.91.0",
                commit_sha=candidate,
                prefix="modules/forms",
                branch="splits/forms-module",
                installed_at="2026-01-01T00:00:00",
            )
        },
    )
    StateManager(project).save(state)
    _git(project, "add", "-A", "--", ".quickscale")
    _git(project, "commit", "-qm", "record seal receipt")
    if fetch_candidate:
        _git(project, "fetch", "-q", str(bare), candidate)
    return project, module


def test_sealed_installation_proves_without_journal_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A clean committed project proves from its receipt alone, write-free.

    No journal exists; the proof derives the seal from the persisted
    ``ModuleState`` receipt, leaves HEAD, state bytes, the live index
    and the manual host file byte-identical, and creates no journal.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    assert not journal._update_journal_path(project).exists()
    state = ProjectStateManager(project).load_state()
    assert state is not None
    head_before = _git(project, "rev-parse", "HEAD")
    state_before = (project / ".quickscale" / "state.yml").read_bytes()
    index_before = (project / ".git" / "index").read_bytes()
    host_before = (project / "templates" / "forms" / "page.html").read_bytes()

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert proof.proven
    assert proof.divergent_paths == ()
    assert _git(project, "rev-parse", "HEAD") == head_before
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert (project / ".git" / "index").read_bytes() == index_before
    assert (project / "templates" / "forms" / "page.html").read_bytes() == host_before
    assert not journal._update_journal_path(project).exists()


def test_sealed_installation_rejects_edit_after_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Freshness is re-proved on read: a post-install edit stays pending."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    state = ProjectStateManager(project).load_state()
    assert state is not None
    (module / "services.py").write_text(_CANDIDATE_SERVICES + "# post-install edit\n")
    objects_before = _object_store_snapshot(project)

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/services.py",)
    assert _object_store_snapshot(project) == objects_before


def test_sealed_installation_accepts_crlf_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A CRLF worktree over LF blobs still proves the sealed delivery.

    Gitattributes normalize the text files to LF when the worktree tree
    is read, so CRLF checkout bytes hash to the sealed LF blobs.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    (project / ".gitattributes").write_text(
        "*.py text eol=lf\n*.toml text eol=lf\n*.yml text eol=lf\n"
    )
    _git(project, "add", "-A", "--", ".gitattributes")
    _git(project, "commit", "-qm", "normalize text checkout")
    for relative in ("services.py", "pyproject.toml", "module.yml"):
        path = module / relative
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    state = ProjectStateManager(project).load_state()
    assert state is not None

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_rejects_genuinely_older_seal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A receipt below the required minimum is older, not edited.

    The installed tree is intact, but its seal version is genuinely
    older than the obligation minimum, so the proof stays unproven
    with that reason and no divergent path.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, _module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    state = ProjectStateManager(project).load_state()
    assert state is not None

    proof = _prove_sealed_installation(
        project,
        state.modules["forms"],
        remote=str(bare),
        minimum_version="0.92.0",
    )

    assert not proof.proven
    assert proof.divergent_paths == ()
    assert "older" in proof.reason


def test_sealed_installation_cold_clone_proves_without_git_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cold clean project fetches seal objects without touching `.git`.

    The split objects were never fetched into the project: the proof
    imports them into its isolated object store, creates no
    ``FETCH_HEAD``, and leaves the live object store unchanged.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, _module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, fetch_candidate=False
    )
    _git(project, "config", "core.splitIndex", "true")
    state = ProjectStateManager(project).load_state()
    assert state is not None
    objects_before = _object_store_snapshot(project)
    git_dir_before = _git_dir_snapshot(project)
    assert not (project / ".git" / "FETCH_HEAD").exists()

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert proof.proven
    assert proof.divergent_paths == ()
    assert _object_store_snapshot(project) == objects_before
    assert _git_dir_snapshot(project) == git_dir_before
    assert not (project / ".git" / "FETCH_HEAD").exists()


def test_sealed_installation_preserved_pin_passes_downgrade_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The installed pin image is preserved; an older pin diverges.

    A project whose install commit carries the previous release's pin
    in its committed module tree proves by that exact image.  Editing
    that pin down to the 0.89 line after install changes the image, so
    the proof refuses naming it.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency='">=0.90.0,<0.91.0"'
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )
    assert proof.proven

    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.89.0,<0.90.0"')
    )
    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_proves_writer_emitted_wheel_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The dependency writer's own wheel pin proves journal-free.

    The real path-dependency writer republishes the module pin as a
    wheel entry relative to the module install directory; committing
    that writer output and proving from the receipt alone must pass.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path,
        bare,
        candidate,
        core_dependency=_PATH_PIN,
    )
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"wheel")
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, wheelhouse)
    written = (module / "pyproject.toml").read_text()
    assert ".whl" in written
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale")
    _git(project, "commit", "-qm", "writer wheel pin")
    state = ProjectStateManager(project).load_state()
    assert state is not None

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_unrecorded_previous_pin_edit_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Editing a committed receipt pin to the previous release's pin diverges.

    The committed tree carries the receipt lockstep pin; rewriting only
    the worktree pin to the previous minor's pin matches neither the
    receipt form nor the install commit's exact image, so the proof
    refuses naming it, even though the staged tree still carries the
    receipt pin.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    state = ProjectStateManager(project).load_state()
    assert state is not None
    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.90.0,<0.91.0"')
    )

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_proves_writer_reused_root_wheel_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The writer's reuse of the project-pinned older wheel proves.

    The root pin already selects a committed 0.90.0 wheel; the real
    dependency writer replaces the seal's path dependency with that
    exact wheel, relative to the module.  Committing that writer
    output proves from the receipt plus root-pin evidence.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path,
        bare,
        candidate,
        core_dependency=_PATH_PIN,
    )
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    written = (module / "pyproject.toml").read_text()
    assert "quickscale_core-0.90.0" in written
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin")
    state = ProjectStateManager(project).load_state()
    assert state is not None

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_committed_pin_downgrade_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Committing a pin downgrade after install does not authorize it.

    The install commit recorded the receipt pin; a later commit that
    rewrites only the pin to the previous release's pin is judged
    against that historical image, not against the edited ``HEAD``.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.90.0,<0.91.0"')
    )
    _git(project, "add", "-A", "--", "modules/forms")
    _git(project, "commit", "-qm", "downgrade pin after install")
    state = ProjectStateManager(project).load_state()
    assert state is not None

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)

    # A later options-only state commit at the same receipt version
    # cannot retroactively authorize the downgrade: preservation is
    # bound to the oldest receipt commit, not the newest state commit.
    state.modules["forms"].options = {"enabled": False}
    StateManager(project).save(state)
    _git(project, "add", "-A", "--", ".quickscale")
    _git(project, "commit", "-qm", "options only state commit")
    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_missing_final_newline_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deleting the pyproject final newline is not a writer pin form."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    contents = (module / "pyproject.toml").read_bytes()
    assert contents.endswith(b"\n")
    (module / "pyproject.toml").write_bytes(contents.removesuffix(b"\n"))
    _git(project, "add", "-A", "--", "modules/forms")
    _git(project, "commit", "-qm", "drop final newline")
    state = ProjectStateManager(project).load_state()
    assert state is not None

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_proves_nested_install_layout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A nested install path proves at the writer's effective pyproject."""
    _restore_real_tag_resolution(monkeypatch)
    split = tmp_path / "split-forms"
    _init_repo(split)
    nested = split / "quickscale_modules" / "forms"
    nested.mkdir(parents=True)
    (split / "module.yml").write_text('name: forms\nversion: "0.91.0"\n')
    (split / "services.py").write_text(_CANDIDATE_SERVICES)
    (nested / "pyproject.toml").write_text(_forms_candidate_pyproject())
    _git(split, "add", "-A")
    _git(split, "commit", "-qm", "sealed candidate")
    candidate = _git(split, "rev-parse", "HEAD")
    bare = tmp_path / "remote.git"
    _git(tmp_path, "init", "--bare", "-q", str(bare))
    _git(split, "tag", "-a", "splits/forms-module/0.91.0", "-m", "seal", candidate)
    _git(
        split,
        "push",
        "-q",
        str(bare),
        f"{candidate}:refs/heads/splits/forms-module",
        "refs/tags/splits/forms-module/0.91.0",
    )
    project = tmp_path / "project"
    _init_repo(project)
    module = project / "modules" / "forms"
    installed_nested = module / "quickscale_modules" / "forms"
    installed_nested.mkdir(parents=True)
    (module / "module.yml").write_text('name: forms\nversion: "0.91.0"\n')
    (module / "services.py").write_text(_CANDIDATE_SERVICES)
    (installed_nested / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.91.0,<0.92.0"')
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "installed nested forms")
    state = QuickScaleState(
        version="1",
        project=ProjectState(slug="project", package="project", theme="showcase_react"),
        modules={
            "forms": ModuleState(
                name="forms",
                version="0.91.0",
                commit_sha=candidate,
                prefix="modules/forms",
                branch="splits/forms-module",
                installed_at="2026-01-01T00:00:00",
            )
        },
    )
    StateManager(project).save(state)
    _git(project, "add", "-A", "--", ".quickscale")
    _git(project, "commit", "-qm", "record seal receipt")
    _git(project, "fetch", "-q", str(bare), candidate)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    proof = _prove_sealed_installation(
        project, loaded.modules["forms"], remote=str(bare)
    )

    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_copy_failure_is_local_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A full temporary volume during isolation setup is local unreadable.

    The proof classifies workspace preparation failure as local
    evidence trouble with the repair-and-resume recovery class, never
    as an unexpected exception escaping the proof.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, _module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    state = ProjectStateManager(project).load_state()
    assert state is not None

    def _fail_copy(*_args: object, **_kwargs: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_index.shutil.copytree", _fail_copy
    )
    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert proof.local_unreadable
    assert not proof.seal_unreadable
    assert "workspace could not be prepared" in proof.reason


def test_sealed_installation_reseal_binds_current_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A same-version reseal binds preservation to the current receipt.

    The first install records the old seal's commit; the resealed
    install records the new commit at the same version.  The correct
    resealed image (new seal content, preserved pin) proves, while
    reverting only the pyproject to the old seal's image fails.
    """
    _restore_real_tag_resolution(monkeypatch)
    _bare_first, first, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, _bare_first, first, core_dependency='">=0.90.0,<0.91.0"'
    )
    split = tmp_path / "split-reseal"
    _init_repo(split)
    resealed_pyproject = _forms_candidate_pyproject() + 'requests = "^2.32"\n'
    _write_forms_tree(
        split,
        services=_CANDIDATE_SERVICES + "# resealed\n",
        pyproject=resealed_pyproject,
        version="0.91.0",
    )
    _git(split, "add", "-A")
    _git(split, "commit", "-qm", "resealed candidate")
    second = _git(split, "rev-parse", "HEAD")
    bare = tmp_path / "remote-reseal.git"
    _git(tmp_path, "init", "--bare", "-q", str(bare))
    _git(split, "tag", "-a", "splits/forms-module/0.91.0", "-m", "seal", second)
    _git(
        split,
        "push",
        "-q",
        str(bare),
        f"{second}:refs/heads/splits/forms-module",
        "refs/tags/splits/forms-module/0.91.0",
    )
    (module / "services.py").write_text(_CANDIDATE_SERVICES + "# resealed\n")
    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.90.0,<0.91.0"') + 'requests = "^2.32"\n'
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state.modules["forms"].commit_sha = second
    StateManager(project).save(state)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale")
    _git(project, "commit", "-qm", "resealed install")
    _git(project, "fetch", "-q", str(bare), second)

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )
    assert proof.proven

    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.90.0,<0.91.0"')
    )
    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )
    assert not proof.proven
    assert "modules/forms/pyproject.toml" in proof.divergent_paths


def test_sealed_installation_rejects_non_pin_edit_in_install_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An extra dependency in the first install image is not a pin form.

    The altered pyproject is itself the preserved entry (committed
    together with the first receipt state), so only the structural
    lockstep-only validation can reject it; exact-image matching
    alone would wrongly excuse it.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project = tmp_path / "project"
    _init_repo(project)
    module = project / "modules" / "forms"
    _write_forms_tree(
        module,
        services=_CANDIDATE_SERVICES,
        pyproject=_forms_pyproject(core_dependency='">=0.91.0,<0.92.0"')
        + 'requests = "^2.32"\n',
        version="0.91.0",
    )
    state = QuickScaleState(
        version="1",
        project=ProjectState(slug="project", package="project", theme="showcase_react"),
        modules={
            "forms": ModuleState(
                name="forms",
                version="0.91.0",
                commit_sha=candidate,
                prefix="modules/forms",
                branch="splits/forms-module",
                installed_at="2026-01-01T00:00:00",
            )
        },
    )
    StateManager(project).save(state)
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "install with extra dependency")
    _git(project, "fetch", "-q", str(bare), candidate)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    proof = _prove_sealed_installation(
        project, loaded.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_unreadable_history_is_local_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Losing the install state blob refuses as unreadable, never proves."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.90.0,<0.91.0"')
    )
    _git(project, "add", "-A", "--", "modules/forms")
    _git(project, "commit", "-qm", "downgrade pin after install")
    state = ProjectStateManager(project).load_state()
    assert state is not None
    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )
    assert not proof.proven

    commits = _git(
        project, "log", "--format=%H", "HEAD", "--", ".quickscale/state.yml"
    ).splitlines()
    install_commit = commits[-1]
    entry = _git(project, "ls-tree", install_commit, "--", ".quickscale/state.yml")
    blob_sha = entry.split()[2]
    object_path = project / ".git" / "objects" / blob_sha[:2] / blob_sha[2:]
    assert object_path.is_file()
    object_path.unlink()

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert proof.local_unreadable


def test_sealed_installation_staged_downgrade_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A downgrade left only in the index refuses despite a correct worktree."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.90.0,<0.91.0"')
    )
    _git(project, "add", "-A", "--", "modules/forms")
    _git(project, "commit", "-qm", "downgrade pin after install")
    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.91.0,<0.92.0"')
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert "modules/forms/pyproject.toml" in proof.divergent_paths


def test_sealed_installation_missing_module_is_divergence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A committed deletion of the module is divergence, not unreadable."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, _module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    _git(project, "rm", "-q", "-r", "modules/forms")
    _git(project, "commit", "-qm", "remove module files")
    state = ProjectStateManager(project).load_state()
    assert state is not None

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == (
        "modules/forms/module.yml",
        "modules/forms/pyproject.toml",
        "modules/forms/services.py",
    )

    # An empty directory left behind is the same readable absence.
    (project / "modules" / "forms").mkdir(parents=True)
    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == (
        "modules/forms/module.yml",
        "modules/forms/pyproject.toml",
        "modules/forms/services.py",
    )


def test_sealed_installation_remove_reinstall_binds_current_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A previous installation of the same release cannot authorize pins.

    The first install carries the previous release's pin; after a
    recorded removal, the same release is reinstalled with the receipt
    pin.  Editing the current pin back to the old value and committing
    it must fail, even though that image is preserved in history.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency='">=0.90.0,<0.91.0"'
    )
    _git(project, "rm", "-q", "-r", "modules/forms")
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state.modules = {}
    StateManager(project).save(state)
    _git(project, "add", "-A", "--", ".quickscale")
    _git(project, "commit", "-qm", "remove forms")
    _write_forms_tree(
        module,
        services=_CANDIDATE_SERVICES,
        pyproject=_forms_pyproject(core_dependency='">=0.91.0,<0.92.0"'),
        version="0.91.0",
    )
    state.modules["forms"] = ModuleState(
        name="forms",
        version="0.91.0",
        commit_sha=candidate,
        prefix="modules/forms",
        branch="splits/forms-module",
        installed_at="2026-01-01T00:00:00",
    )
    StateManager(project).save(state)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale")
    _git(project, "commit", "-qm", "reinstall forms")
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    proof = _prove_sealed_installation(
        project, loaded.modules["forms"], remote=str(bare)
    )
    assert proof.proven

    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.90.0,<0.91.0"')
    )
    _git(project, "add", "-A", "--", "modules/forms")
    _git(project, "commit", "-qm", "edit pin back to removed install value")
    proof = _prove_sealed_installation(
        project, loaded.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_unrelated_merge_cannot_authorize_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unrelated merge parent cannot become the install evidence.

    After a rejected post-install pin downgrade, merging an unrelated
    state-only branch (same receipt, different options) must not make
    the merge commit look like the installation: the first-parent
    lineage still binds preservation to the original install commit.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    install_commit = _git(project, "rev-parse", "HEAD")
    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.90.0,<0.91.0"')
    )
    _git(project, "add", "-A", "--", "modules/forms")
    _git(project, "commit", "-qm", "downgrade pin after install")
    state = ProjectStateManager(project).load_state()
    assert state is not None
    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )
    assert not proof.proven

    _git(project, "checkout", "-q", "-b", "unrelated-options", install_commit)
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].options = {"enabled": False}
    StateManager(project).save(branch_state)
    _git(project, "add", "-A", "--", ".quickscale")
    _git(project, "commit", "-qm", "unrelated options change")
    _git(project, "checkout", "-q", "-")
    _git(project, "merge", "-q", "--no-edit", "unrelated-options")

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_worktree_and_staged_deletion_is_divergence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Uncommitted deletions name the missing files on either side."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    state = ProjectStateManager(project).load_state()
    assert state is not None
    for relative in ("module.yml", "pyproject.toml", "services.py"):
        (module / relative).unlink()

    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert not proof.local_unreadable
    assert set(proof.divergent_paths) == {
        "modules/forms/module.yml",
        "modules/forms/pyproject.toml",
        "modules/forms/services.py",
    }

    # Restore the worktree; deleting only from the index is the same
    # readable absence on the staged side.
    _git(project, "checkout", "-q", "--", "modules/forms")
    _git(project, "rm", "-q", "-r", "--cached", "modules/forms")
    proof = _prove_sealed_installation(
        project, state.modules["forms"], remote=str(bare)
    )

    assert not proof.proven
    assert not proof.local_unreadable
    assert set(proof.divergent_paths) == {
        "modules/forms/module.yml",
        "modules/forms/pyproject.toml",
        "modules/forms/services.py",
    }


def _loaded_sealed_forms_module_state(project: Path) -> ModuleState:
    """Return the committed Forms receipt from *project*'s recorded state."""
    state = ProjectStateManager(project).load_state()
    assert state is not None
    return state.modules["forms"]


def test_sealed_installation_absent_side_names_other_side_mismatches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A readable-absent side does not hide the other side's mismatches.

    The worktree side deletes the whole module while the staged side
    still carries the module plus an extra staged file: the report
    names every seal path the absent side is missing and the extra
    path only the staged side carries.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    (module / "extra.py").write_text("# staged extra\n")
    _git(project, "add", "--", "modules/forms/extra.py")
    shutil.rmtree(module)

    proof = _prove_sealed_installation(
        project,
        _loaded_sealed_forms_module_state(project),
        remote=str(bare),
    )

    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == (
        "modules/forms/extra.py",
        "modules/forms/module.yml",
        "modules/forms/pyproject.toml",
        "modules/forms/services.py",
    )


def test_sealed_installation_unreadable_staged_subtree_is_local_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A staged subtree object Git cannot read is unreadable, not absent.

    The staged tree differs from the worktree tree, its cache-tree is
    populated, and its subtree object is then corrupted: the index
    still lists the subtree entry, but reading it fails, exactly as
    for a genuinely absent prefix at the ``cat-file`` boundary.  The
    proof distinguishes the two by the tree listing and stays local
    unreadable with no divergent paths.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    services = module / "services.py"
    original = services.read_text()
    services.write_text(original + "# staged edit\n")
    _git(project, "add", "--", "modules/forms/services.py")
    services.write_text(original)
    index_tree = _git(project, "write-tree")
    entry = _git(project, "ls-tree", index_tree, "--", "modules/forms")
    subtree_sha = entry.split()[2]
    object_path = project / ".git" / "objects" / subtree_sha[:2] / subtree_sha[2:]
    assert object_path.is_file()
    object_path.chmod(0o644)
    object_path.write_bytes(b"corrupt-not-zlib\n")

    proof = _prove_sealed_installation(
        project,
        _loaded_sealed_forms_module_state(project),
        remote=str(bare),
    )

    assert not proof.proven
    assert proof.local_unreadable
    assert not proof.seal_unreadable
    assert proof.divergent_paths == ()


def test_sealed_delivery_missing_module_is_divergence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A deleted final module tree is divergence in the journal-bound proof."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    _land_sealed_forms(project, module)
    _git(project, "rm", "-q", "-rf", "modules/forms")

    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == (
        "modules/forms/module.yml",
        "modules/forms/pyproject.toml",
        "modules/forms/services.py",
    )


def _merge_receipt_import_project(
    tmp_path: Path,
    bare: Path,
    candidate: str,
    *,
    core_dependency: str,
    edit_pin_after_install: bool,
) -> tuple[Path, Path]:
    """Build a project whose receipt arrives only through a merge.

    The fixture's first commit carries the module tree without a
    receipt; a side branch records the receipt there (the genuine
    installation) and optionally edits the pin afterwards, while the
    mainline advances without ever recording the receipt.  Merging
    the side branch imports the receipt into a history whose
    first-parent lineage never contained the installation.
    """
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=core_dependency
    )
    install_tip = _git(project, "rev-parse", "HEAD")
    pre_install = _git(project, "rev-parse", "HEAD~1")
    _git(project, "checkout", "-q", "-b", "receipt-branch", pre_install)
    _git(project, "checkout", "-q", install_tip, "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "record receipt on branch")
    if edit_pin_after_install:
        (module / "pyproject.toml").write_text(
            _forms_pyproject(core_dependency='">=0.89.0,<0.90.0"')
        )
        _git(project, "add", "--", "modules/forms/pyproject.toml")
        _git(project, "commit", "-qm", "edit pin after branch install")
    _git(project, "checkout", "-q", "-b", "mainline", pre_install)
    (project / "MAINLINE.txt").write_text("mainline only\n")
    _git(project, "add", "--", "MAINLINE.txt")
    _git(project, "commit", "-qm", "mainline advance")
    _git(project, "merge", "-q", "--no-edit", "receipt-branch")
    return project, module


def test_sealed_installation_merge_imported_pin_edit_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pin edited after a branch install is not authorized by its merge.

    The receipt reaches the mainline only by merging the branch that
    installed it and then edited the pin; preservation derives from
    the branch installation commit, so the edited pin diverges
    instead of becoming its own preserved evidence at the merge.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, _module = _merge_receipt_import_project(
        tmp_path,
        bare,
        candidate,
        core_dependency='">=0.90.0,<0.91.0"',
        edit_pin_after_install=True,
    )

    proof = _prove_sealed_installation(
        project,
        _loaded_sealed_forms_module_state(project),
        remote=str(bare),
    )

    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_merge_imported_genuine_install_proves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A genuine branch install merged in still proves by its exact image.

    The installed pin is the previous release's, which only the exact
    preserved-install-image form excuses: descending the importing
    merge to the branch installation commit keeps that genuine image
    proven instead of refusing every merge-imported receipt.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, _module = _merge_receipt_import_project(
        tmp_path,
        bare,
        candidate,
        core_dependency='">=0.90.0,<0.91.0"',
        edit_pin_after_install=False,
    )

    proof = _prove_sealed_installation(
        project,
        _loaded_sealed_forms_module_state(project),
        remote=str(bare),
    )

    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_merge_keeps_second_branch_installation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A merge keeping the second branch's record proves by that branch.

    Both branches install the same seal with different preserved pins
    and different recorded install times; merging with the second
    branch's state and image kept must bind preservation to the
    second branch's installation, not to parent order, and a later
    pin edit still fails.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency='">=0.90.0,<0.91.0"'
    )
    fixture_tip = _git(project, "rev-parse", "HEAD")
    pre_install = _git(project, "rev-parse", "HEAD~1")

    _git(project, "checkout", "-q", "-b", "install-one", pre_install)
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "install on first branch")

    _git(project, "checkout", "-q", "-b", "install-two", pre_install)
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].installed_at = "2026-01-02T00:00:00"
    StateManager(project).save(branch_state)
    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.89.0,<0.90.0"')
    )
    _git(
        project,
        "add",
        "--",
        "modules/forms/pyproject.toml",
        ".quickscale/state.yml",
    )
    _git(project, "commit", "-qm", "install on second branch")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven

    _git(project, "checkout", "-q", "install-one")
    _git(project, "merge", "-q", "--no-edit", "-X", "theirs", "install-two")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()

    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.88.0,<0.89.0"')
    )
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "edit pin after merge")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_linked_worktree_proves_without_live_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cold proof in a linked worktree writes no live Git metadata.

    The seal objects were never fetched locally and split-index is on:
    the proof fetches and stages only inside its isolated copies,
    leaving the common and per-worktree Git directories unchanged.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, _module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, fetch_candidate=False
    )
    _git(project, "config", "core.splitIndex", "true")
    linked = tmp_path / "linked-forms"
    _git(project, "worktree", "add", "-q", str(linked), "HEAD")
    objects_before = _object_store_snapshot(project)
    git_before = _git_dir_snapshot(project)

    proof = _prove_sealed_installation(
        linked, _loaded_sealed_forms_module_state(linked), remote=str(bare)
    )

    assert proof.proven
    assert _object_store_snapshot(project) == objects_before
    assert _git_dir_snapshot(project) == git_before


def test_sealed_installation_rejects_other_distribution_root_wheel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A root-reused wheel of another distribution is not a pin form."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    wheel_relative = ".quickscale/wheels/quickscale_ui-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    (module / "pyproject.toml").write_text(
        _forms_pyproject(
            core_dependency='{path = "../../.quickscale/wheels/'
            'quickscale_ui-0.90.0-py3-none-any.whl"}'
        )
    )
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "pin other distribution wheel")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_dependency_writer_refuses_other_distribution_reused_wheel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The writer reuses a root wheel only for its own distribution."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    wheel_relative = ".quickscale/wheels/quickscale_ui-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)

    assert "quickscale_ui" not in (module / "pyproject.toml").read_text()


def test_sealed_installation_both_absent_names_ignored_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A retained ignored file under a deleted module is named beside the seal."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    _git(project, "rm", "-q", "-r", "modules/forms")
    _git(project, "commit", "-qm", "remove module files")
    (project / ".gitignore").write_text(".env\n")
    module.mkdir(parents=True)
    (module / ".env").write_text("SECRET=hidden\n")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == (
        "modules/forms/.env",
        "modules/forms/module.yml",
        "modules/forms/pyproject.toml",
        "modules/forms/services.py",
    )


def test_sealed_installation_file_replacing_module_is_divergence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A readable file at the module prefix is divergence, not unreadable."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    shutil.rmtree(module)
    (project / "modules" / "forms").write_text("not a directory\n")
    _git(project, "add", "-A", "--", "modules/forms")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == (
        "modules/forms",
        "modules/forms/module.yml",
        "modules/forms/pyproject.toml",
        "modules/forms/services.py",
    )


def test_sealed_delivery_file_replacing_module_is_divergence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The journal-bound proof also names a readable file at the prefix."""
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    _land_sealed_forms(project, module)
    shutil.rmtree(module)
    (project / "modules" / "forms").write_text("not a directory\n")
    _git(project, "add", "-A", "--", "modules/forms")

    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == (
        "modules/forms",
        "modules/forms/module.yml",
        "modules/forms/pyproject.toml",
        "modules/forms/services.py",
    )


def test_sealed_installation_committed_crlf_without_attributes_proves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CRLF-committed module text proves against the LF seal without attributes.

    The project carries no text-normalization attributes and disables
    autocrlf, so Git itself keeps the CRLF blobs; line-ending-only
    equivalence still proves, while a genuine content edit on top of
    CRLF text still diverges.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    _git(project, "config", "core.autocrlf", "false")
    for relative in ("module.yml", "pyproject.toml", "services.py"):
        path = module / relative
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    _git(project, "add", "-A", "--", "modules/forms")
    _git(project, "commit", "-qm", "commit CRLF module text")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven

    services = module / "services.py"
    services.write_bytes(services.read_bytes() + b"# genuine edit\r\n")
    _git(project, "add", "--", "modules/forms/services.py")
    _git(project, "commit", "-qm", "edit CRLF services")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/services.py",)


def _hybrid_merge_project(
    tmp_path: Path,
    bare: Path,
    candidate: str,
    *,
    identity_branch: str,
) -> tuple[Path, Path]:
    """Build a merge keeping one branch's identity with the other's options/pin.

    Both branches install the same seal from a shared pre-install
    commit: ``install-one`` keeps the fixture pin and install time,
    ``install-two`` records a later install time, disabled options
    and an older preserved pin.  The hybrid merge takes its recorded
    state identity from *identity_branch*, the other branch's
    options, and ``install-two``'s pin image.
    """
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency='">=0.90.0,<0.91.0"'
    )
    fixture_tip = _git(project, "rev-parse", "HEAD")
    pre_install = _git(project, "rev-parse", "HEAD~1")
    _git(project, "checkout", "-q", "-b", "install-one", pre_install)
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "install on first branch")
    _git(project, "checkout", "-q", "-b", "install-two", pre_install)
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].installed_at = "2026-01-02T00:00:00"
    branch_state.modules["forms"].options = {"enabled": False}
    StateManager(project).save(branch_state)
    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.89.0,<0.90.0"')
    )
    _git(
        project,
        "add",
        "--",
        "modules/forms/pyproject.toml",
        ".quickscale/state.yml",
    )
    _git(project, "commit", "-qm", "install on second branch")

    _git(project, "checkout", "-q", "install-one")
    subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "merge", "--no-edit", "--no-commit", "install-two"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    _git(project, "checkout", "-q", "install-two", "--", "modules/forms/pyproject.toml")
    state_text = _git(project, "show", f"{identity_branch}:.quickscale/state.yml")
    state_path = project / ".quickscale" / "state.yml"
    state_path.write_text(state_text + "\n")
    merged_state = ProjectStateManager(project).load_state()
    assert merged_state is not None
    merged_state.modules["forms"].options = (
        {"enabled": False} if identity_branch == "install-one" else {}
    )
    StateManager(project).save(merged_state)
    _git(
        project,
        "add",
        "--",
        ".quickscale/state.yml",
        "modules/forms/pyproject.toml",
    )
    _git(project, "commit", "-qm", "hybrid merge")
    return project, module


def test_sealed_installation_merge_identity_rejects_other_branch_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A merge with the first installation's identity rejects the second's pin.

    The merged record keeps ``install-one``'s installation timestamps
    but takes ``install-two``'s options and pin: preservation binds
    to the identity's installation, so the other branch's pin image
    is a post-install edit, never its own evidence.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, _module = _hybrid_merge_project(
        tmp_path, bare, candidate, identity_branch="install-one"
    )

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_merge_identity_proves_own_branch_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A merge with the second installation's identity proves by that branch.

    The merged record keeps ``install-two``'s installation timestamps
    (with the first branch's options) and its pin image: preservation
    derives from ``install-two``'s introduction commit, whose exact
    image the merged tree carries.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, _module = _hybrid_merge_project(
        tmp_path, bare, candidate, identity_branch="install-two"
    )

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_ignored_file_replacing_module_is_divergence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An ignored readable file at the prefix is divergence, not unreadable.

    The staged tree stays intact while the worktree prefix becomes a
    regular file covered by ``.gitignore``: Git refuses to stage the
    ignored replacement, but the replacement is readable evidence of
    divergence naming the prefix and the missing seal paths.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    (project / ".gitignore").write_text("/modules/forms\n")
    shutil.rmtree(module)
    (project / "modules" / "forms").write_text("ignored replacement\n")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == (
        "modules/forms",
        "modules/forms/module.yml",
        "modules/forms/pyproject.toml",
        "modules/forms/services.py",
    )


def test_sealed_installation_preserved_pin_crlf_proves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A CRLF-only conversion of the preserved pin image still proves.

    The install carries the previous release's LF pin by the exact
    preserved-image form; converting only that pyproject to CRLF (no
    Git normalization configured) proves by equivalence to the
    historical image, while a changed pin value still diverges.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency='">=0.90.0,<0.91.0"'
    )
    _git(project, "config", "core.autocrlf", "false")
    pyproject = module / "pyproject.toml"
    pyproject.write_bytes(pyproject.read_bytes().replace(b"\n", b"\r\n"))
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "CRLF preserved pin")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven

    pyproject.write_bytes(
        _forms_pyproject(core_dependency='">=0.89.0,<0.90.0"')
        .encode()
        .replace(b"\n", b"\r\n")
    )
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "change CRLF pin value")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_lost_staged_blob_is_local_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A readable staged tree referencing a lost blob is local-unreadable.

    The staged ``services.py`` differs from the seal only by line
    endings, so equivalence needs its blob; with that loose object
    deleted the tree listing still proves an entry exists but the
    comparison cannot complete, which is a local read failure with
    no divergent paths, never a confirmed edit.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    services = module / "services.py"
    original = services.read_bytes()
    services.write_bytes(original.replace(b"\n", b"\r\n"))
    _git(project, "add", "--", "modules/forms/services.py")
    services.write_bytes(original)
    entry = _git(project, "ls-files", "-s", "--", "modules/forms/services.py")
    blob_sha = entry.split()[1]
    object_path = project / ".git" / "objects" / blob_sha[:2] / blob_sha[2:]
    assert object_path.is_file()
    object_path.unlink()

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert not proof.proven
    assert proof.local_unreadable
    assert not proof.seal_unreadable
    assert proof.divergent_paths == ()


def test_sealed_installation_unreadable_worktree_directory_is_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A permission-denied module directory is local-unreadable, never proven.

    ``git add`` exits 0 while warning it could not open the directory
    and retains the HEAD entries staged by ``read-tree``; the reader
    must treat that warning as a failed inspection instead of proving
    the retained tree.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    module.chmod(0o000)
    try:
        proof = _prove_sealed_installation(
            project, _loaded_sealed_forms_module_state(project), remote=str(bare)
        )
    finally:
        module.chmod(0o755)

    assert not proof.proven
    assert proof.local_unreadable
    assert proof.divergent_paths == ()


def test_sealed_installation_env_common_dir_stays_isolated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Caller ``GIT_COMMON_DIR``/``GIT_INDEX_FILE`` never redirect writes live.

    A cold proof (seal objects not fetched locally) under a caller
    environment pointing the common dir and index at the live
    repository still fetches only into scratch copies and leaves
    both live Git directories unchanged.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, _module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, fetch_candidate=False
    )
    monkeypatch.setenv("GIT_COMMON_DIR", str(project / ".git"))
    monkeypatch.setenv("GIT_INDEX_FILE", str(project / ".git" / "index"))
    objects_before = _object_store_snapshot(project)
    git_before = _git_dir_snapshot(project)

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert proof.proven
    assert _object_store_snapshot(project) == objects_before
    assert _git_dir_snapshot(project) == git_before


def test_sealed_installation_alternate_index_is_inspected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The staged side inspects the caller-selected index, copied to scratch.

    The default index and worktree match the seal, while the
    alternate index selected by ``GIT_INDEX_FILE`` stages an extra
    module file: the proof must name that staged extra instead of
    silently proving the default index, and must leave the alternate
    index file unchanged.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    alternate = tmp_path / "alternate-index"
    alt_env = {**os.environ, "GIT_INDEX_FILE": str(alternate)}

    def _alt_git(*args: str) -> str:
        return subprocess.run(
            ["git", *args],
            cwd=project,
            env=alt_env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    _alt_git("read-tree", "HEAD")
    (module / "extra.py").write_text("# staged extra\n")
    _alt_git("add", "--", "modules/forms/extra.py")
    (module / "extra.py").unlink()
    alternate_before = alternate.read_bytes()
    monkeypatch.setenv("GIT_INDEX_FILE", str(alternate))

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/extra.py",)
    assert alternate.read_bytes() == alternate_before


def test_sealed_installation_state_revert_restore_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A readable state deletion is a boundary, not unreadable history.

    Reverting the receipt commit (state file readably absent) and
    then recommitting the intact installation and receipt proves
    again, and a later worktree deletion still reports its missing
    seal paths instead of collapsing to local-unreadable.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency='">=0.90.0,<0.91.0"'
    )
    receipt_tip = _git(project, "rev-parse", "HEAD")
    _git(project, "revert", "--no-edit", "HEAD")
    _git(project, "checkout", "-q", receipt_tip, "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "restore receipt")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven

    for relative in ("module.yml", "pyproject.toml", "services.py"):
        (module / relative).unlink()
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == (
        "modules/forms/module.yml",
        "modules/forms/pyproject.toml",
        "modules/forms/services.py",
    )


def test_sealed_installation_lost_historical_subtree_is_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unreadable historical subtree is local-unreadable, not a pin edit.

    The installation commit's module subtree object is deleted while
    the current tree (now on the receipt pin form) stays readable:
    preserved-evidence lookup cannot read the historical subtree, so
    the proof refuses as local evidence trouble with no paths.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency='">=0.90.0,<0.91.0"'
    )
    introduction = _git(project, "rev-parse", "HEAD")
    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.91.0,<0.92.0"')
    )
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "repin to receipt form")
    entry = _git(project, "ls-tree", introduction, "--", "modules/forms")
    subtree_sha = entry.split()[2]
    object_path = project / ".git" / "objects" / subtree_sha[:2] / subtree_sha[2:]
    assert object_path.is_file()
    object_path.unlink()

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert not proof.proven
    assert proof.local_unreadable
    assert proof.divergent_paths == ()


def test_sealed_installation_merge_supplied_root_wheel_still_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A root pin arriving by merge cannot retroactively authorize a wheel pin.

    The post-install module pin to an older wheel refuses while no
    root pin selects it; merging a branch whose root pin selects
    that wheel does not supply writer-reuse evidence, because the
    root selection never happened on the installation lineage.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    install_tip = _git(project, "rev-parse", "HEAD")
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (module / "pyproject.toml").write_text(
        _forms_pyproject(
            core_dependency='{path = "../../.quickscale/wheels/'
            'quickscale_core-0.90.0-py3-none-any.whl"}'
        )
    )
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale")
    _git(project, "commit", "-qm", "post-install wheel pin")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)

    _git(project, "checkout", "-q", "-b", "rootpin", install_tip)
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "root wheel pin branch")
    _git(project, "checkout", "-q", "-")
    _git(project, "merge", "-q", "--no-edit", "rootpin")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)

    # An unrelated comment-only root edit after the merge supplies no
    # new evidence either: the pin was introduced before it.
    root_pyproject = project / "pyproject.toml"
    root_pyproject.write_text(root_pyproject.read_text() + "# unrelated\n")
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "comment root pyproject")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_edited_state_restore_still_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Restoring only the receipt after a downgrade earns no new preservation.

    The downgraded pin refuses, the receipt commit is reverted and
    only the original receipt is restored (module image unchanged):
    the absence is transparent to the original introduction, whose
    preserved pin the downgrade still does not match.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency='">=0.90.0,<0.91.0"'
    )
    receipt_tip = _git(project, "rev-parse", "HEAD")
    (module / "pyproject.toml").write_text(
        _forms_pyproject(core_dependency='">=0.89.0,<0.90.0"')
    )
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "downgrade pin after install")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven

    _git(project, "revert", "--no-edit", receipt_tip)
    _git(project, "checkout", "-q", receipt_tip, "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "restore receipt only")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_pin_line_comment_is_divergence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An inline comment on the lockstep assignment is not writer output.

    The reader substitutes the canonical writer assignment for the
    installed pin value, never the installed line itself, so a
    committed annotation on that line diverges by name.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(tmp_path, bare, candidate)
    annotated = _forms_pyproject(core_dependency='">=0.91.0,<0.92.0"').replace(
        'quickscale-core = ">=0.91.0,<0.92.0"\n',
        'quickscale-core = ">=0.91.0,<0.92.0"  # operator note\n',
    )
    (module / "pyproject.toml").write_text(annotated)
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "annotate pin line")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_delivery_lost_staged_blob_is_local_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A lost staged blob is local evidence trouble in the journal-bound proof.

    The staged ``services.py`` differs from the seal (CRLF form) and
    its loose blob object is deleted while the staged tree listing
    stays readable: the comparison cannot complete, so the verdict
    is local-unreadable with no divergent paths rather than a
    confirmed content mismatch bound for resealing.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    _land_sealed_forms(project, module)
    services = module / "services.py"
    original = services.read_bytes()
    services.write_bytes(original.replace(b"\n", b"\r\n"))
    _git(project, "add", "--", "modules/forms/services.py")
    services.write_bytes(original)
    entry = _git(project, "ls-files", "-s", "--", "modules/forms/services.py")
    blob_sha = entry.split()[1]
    object_path = project / ".git" / "objects" / blob_sha[:2] / blob_sha[2:]
    assert object_path.is_file()
    object_path.unlink()

    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert not proof.proven
    assert proof.local_unreadable
    assert not proof.seal_unreadable
    assert proof.divergent_paths == ()


def test_sealed_delivery_lost_staged_pin_blob_is_local_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A lost staged pyproject blob is local evidence trouble, not a rejected pin.

    The staged pin image differs from the seal (CRLF form), the
    index cache is warmed with ``write-tree`` so the staged tree
    stays listable, and the staged blob object is then deleted: the
    journal-bound proof cannot complete the pin comparison and
    reports local-unreadable instead of directing a reseal.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    _land_sealed_forms(project, module)
    pyproject = module / "pyproject.toml"
    original = pyproject.read_bytes()
    pyproject.write_bytes(original.replace(b"\n", b"\r\n"))
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    pyproject.write_bytes(original)
    _git(project, "write-tree")
    entry = _git(project, "ls-files", "-s", "--", "modules/forms/pyproject.toml")
    blob_sha = entry.split()[1]
    object_path = project / ".git" / "objects" / blob_sha[:2] / blob_sha[2:]
    assert object_path.is_file()
    object_path.unlink()

    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert not proof.proven
    assert proof.local_unreadable
    assert proof.divergent_paths == ()


def test_sealed_installation_cross_branch_wheel_pairing_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Merging the module-edit branch into the root-pin branch proves nothing.

    One branch edits the module pin to an older wheel (refusing on
    its own), the other selects that wheel only at the root; merging
    the module branch into the root branch must not combine the two
    branches' evidence into a proof, in either merge direction.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    install_tip = _git(project, "rev-parse", "HEAD")
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"

    _git(project, "checkout", "-q", "-b", "module-edit", install_tip)
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (module / "pyproject.toml").write_text(
        _forms_pyproject(
            core_dependency='{path = "../../.quickscale/wheels/'
            'quickscale_core-0.90.0-py3-none-any.whl"}'
        )
    )
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale")
    _git(project, "commit", "-qm", "module wheel pin edit")

    _git(project, "checkout", "-q", "-b", "root-pin", install_tip)
    wheel.parent.mkdir(parents=True, exist_ok=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    _git(project, "add", "-A", "--", "pyproject.toml", ".quickscale")
    _git(project, "commit", "-qm", "root wheel pin")
    _git(project, "merge", "-q", "--no-edit", "module-edit")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_merged_writer_reuse_proves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Genuine writer reuse merged unchanged from a receipt-sharing branch proves.

    The real writer emits the module wheel pin under the root pin on
    a branch sharing the installation receipt; merging that branch
    unchanged supplies the pin introduction on the supplying
    parent's lineage, and a later unrelated root comment changes
    nothing.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    install_tip = _git(project, "rev-parse", "HEAD")
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"

    _git(project, "checkout", "-q", "-b", "writer-branch", install_tip)
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    assert "quickscale_core-0.90.0" in (module / "pyproject.toml").read_text()
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin")

    _git(project, "checkout", "-q", "-b", "mainline", install_tip)
    (project / "MAINLINE.txt").write_text("mainline only\n")
    _git(project, "add", "--", "MAINLINE.txt")
    _git(project, "commit", "-qm", "mainline advance")
    _git(project, "merge", "-q", "--no-edit", "writer-branch")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()

    root_pyproject = project / "pyproject.toml"
    root_pyproject.write_text(root_pyproject.read_text() + "# later comment\n")
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "comment root pin")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven


def test_sealed_installation_cross_branch_wheel_pairing_reverse_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Merging the root-pin branch into the module-edit branch proves nothing.

    The reverse merge direction of the cross-branch pairing refusal:
    the module pin and the root selection still arrive from
    different branches, and neither parent carries both at its own
    pin introduction.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    install_tip = _git(project, "rev-parse", "HEAD")
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"

    _git(project, "checkout", "-q", "-b", "module-edit", install_tip)
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (module / "pyproject.toml").write_text(
        _forms_pyproject(
            core_dependency='{path = "../../.quickscale/wheels/'
            'quickscale_core-0.90.0-py3-none-any.whl"}'
        )
    )
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale")
    _git(project, "commit", "-qm", "module wheel pin edit")

    _git(project, "checkout", "-q", "-b", "root-pin", install_tip)
    wheel.parent.mkdir(parents=True, exist_ok=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    _git(project, "add", "-A", "--", "pyproject.toml", ".quickscale")
    _git(project, "commit", "-qm", "root wheel pin")

    _git(project, "checkout", "-q", "module-edit")
    _git(project, "merge", "-q", "--no-edit", "root-pin")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_retired_root_selection_before_pin_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A root selection retired before the pin introduction authorizes nothing.

    The root pin selects the wheel and is then retired before the
    module wheel pin is introduced, so the introduction commit's
    tree carries no root-wheel selection for the pin.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    _git(project, "add", "-A", "--", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "root wheel pin")

    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = ">=0.91.0,<0.92.0"\n'
    )
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "retire root wheel pin")

    (module / "pyproject.toml").write_text(
        _forms_pyproject(
            core_dependency='{path = "../../.quickscale/wheels/'
            'quickscale_core-0.90.0-py3-none-any.whl"}'
        )
    )
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "wheel pin after retirement")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_writer_output_from_crlf_input_proves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real writer output over a CRLF module pyproject proves journal-free.

    The installed seal-form pin is committed with CRLF endings and
    no Git normalization; the real writer emits LF lines plus one
    final newline for the reused root wheel, and that exact output
    proves.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    _git(project, "config", "core.autocrlf", "false")
    module_pyproject = module / "pyproject.toml"
    module_pyproject.write_bytes(module_pyproject.read_bytes().replace(b"\n", b"\r\n"))
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "commit CRLF seal pin")

    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    written = module_pyproject.read_bytes()
    assert b"quickscale_core-0.90.0" in written
    assert b"\r\n" not in written
    assert written.endswith(b"\n")
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_writer_output_after_trailing_seal_comment_proves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real writer output proves when the seal ends in a comment without LF.

    The sealed pyproject's last line is a comment with no final
    newline; the real writer terminates it, and that exact LF
    output under the reused root wheel proves.
    """
    _restore_real_tag_resolution(monkeypatch)
    seal_pyproject = _forms_pyproject(core_dependency=_PATH_PIN) + "# seal note"
    bare, candidate, _branch = _sealed_forms_remote(
        tmp_path, candidate_pyproject=seal_pyproject
    )
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    (module / "pyproject.toml").write_text(seal_pyproject)
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "seal trailing comment form")

    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    written = (module / "pyproject.toml").read_text()
    assert "quickscale_core-0.90.0" in written
    assert written.endswith("# seal note\n")
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert proof.proven
    assert proof.divergent_paths == ()


def test_dependency_writer_rewrite_without_pin_change_preserves_input() -> None:
    """A rewrite changing no pin line returns its input byte-for-byte.

    The shared whole-file reconstruction (final newline included)
    applies only when a pin line actually changes: an equal wheel
    override over CRLF input with no final newline is untouched,
    while a changed pin yields the canonical LF form.
    """
    from quickscale_cli.utils._dependency_write import (
        _rewrite_dependency_lines,
    )

    wheel_pin = "../../.quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    raw = (
        "[tool.poetry.dependencies]\r\n"
        f'quickscale-core = {{path = "{wheel_pin}"}}\r\n'
        "# seal note"
    )

    assert (
        _rewrite_dependency_lines(raw, {"quickscale-core": {"path": wheel_pin}}) == raw
    )
    assert _rewrite_dependency_lines(raw, {"quickscale-core": ">=0.91.0,<0.92.0"}) == (
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        "# seal note\n"
    )


_UI_PATH_PIN = '{path = "../../quickscale_ui"}'


def _both_pins_pyproject(core_dependency: str, ui_dependency: str) -> str:
    """Return a Forms pyproject carrying both lockstep pin assignments."""
    return (
        "[project]\n"
        'name = "quickscale-module-forms"\n'
        'version = "0.91.0"\n'
        'requires-python = ">=3.14,<3.15"\n\n'
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        f"quickscale-core = {core_dependency}\n"
        f"quickscale-ui = {ui_dependency}\n"
    )


def _both_pins_seal_and_install(
    tmp_path: Path,
) -> tuple[Path, str, Path, Path]:
    """Build a sealed remote and committed project with both path pins."""
    bare, candidate, _branch = _sealed_forms_remote(
        tmp_path,
        candidate_pyproject=_both_pins_pyproject(_PATH_PIN, _UI_PATH_PIN),
    )
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    (module / "pyproject.toml").write_text(
        _both_pins_pyproject(_PATH_PIN, _UI_PATH_PIN)
    )
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "install both path pins")
    return bare, candidate, project, module


def test_sealed_installation_ui_only_rewrite_keeps_core_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unrelated UI repin must not grant the unchanged core pin provenance.

    The cross-branch core wheel pairing refuses after the merge; the
    real writer then changes only the UI pin (the core wheel pin is
    already the reuse form), and the core pin must still refuse
    because its own introduction never happened under a root wheel.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, _candidate, project, module = _both_pins_seal_and_install(tmp_path)
    install_tip = _git(project, "rev-parse", "HEAD")
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    core_wheel_pin = (
        '{path = "../../.quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"}'
    )

    _git(project, "checkout", "-q", "-b", "module-edit", install_tip)
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (module / "pyproject.toml").write_text(
        _both_pins_pyproject(core_wheel_pin, _UI_PATH_PIN)
    )
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale")
    _git(project, "commit", "-qm", "module wheel pin edit")

    _git(project, "checkout", "-q", "-b", "root-pin", install_tip)
    wheel.parent.mkdir(parents=True, exist_ok=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    _git(project, "add", "-A", "--", "pyproject.toml", ".quickscale")
    _git(project, "commit", "-qm", "root wheel pin")
    _git(project, "merge", "-q", "--no-edit", "module-edit")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)

    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    written = (module / "pyproject.toml").read_text()
    assert "quickscale_core-0.90.0" in written
    assert "quickscale-ui =" in written
    assert _UI_PATH_PIN not in written
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer repins ui only")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_ui_repin_and_merge_keeps_core_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An independent UI supersede merged later keeps the core pin's provenance.

    Genuine reuse of both root wheels proves; the root core pin is
    then switched to an index spec and a receipt-sharing branch's
    writer supersedes only the module UI wheel.  Merging that
    branch unchanged still proves the untouched core pin by its
    own introduction under the root wheel.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, _candidate, project, module = _both_pins_seal_and_install(tmp_path)
    core_wheel = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    ui_wheel = ".quickscale/wheels/quickscale_ui-0.90.0-py3-none-any.whl"
    for relative in (core_wheel, ui_wheel):
        wheel = project / relative
        wheel.parent.mkdir(parents=True, exist_ok=True)
        wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        f'quickscale-core = {{path = "{core_wheel}"}}\n'
        f'quickscale-ui = {{path = "{ui_wheel}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused both wheels")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven

    (project / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        f'quickscale-ui = {{path = "{ui_wheel}"}}\n'
    )
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "switch root core to index pin")
    tip = _git(project, "rev-parse", "HEAD")

    _git(project, "checkout", "-q", "-b", "ui-branch", tip)
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / "quickscale_ui-0.91.0-py3-none-any.whl").write_bytes(b"new wheel")
    _patch_module_path_dependencies(
        project, {"forms": {}}, wheelhouse, supersede_wheel_pins=True
    )
    written = (module / "pyproject.toml").read_text()
    assert "quickscale_ui-0.91.0" in written
    assert "quickscale_core-0.90.0" in written
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale")
    _git(project, "commit", "-qm", "writer superseded ui wheel")

    _git(project, "checkout", "-q", "-b", "mainline", tip)
    (project / "MAINLINE.txt").write_text("mainline only\n")
    _git(project, "add", "--", "MAINLINE.txt")
    _git(project, "commit", "-qm", "mainline advance")
    _git(project, "merge", "-q", "--no-edit", "ui-branch")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_crlf_conversion_keeps_pin_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A CRLF-only module conversion after root retirement keeps provenance.

    Genuine root-wheel reuse proves; the root pin is then retired
    and the module pyproject is converted to CRLF only.  The pin
    value is unchanged, so its introduction evidence still proves
    by line-ending equivalence.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven

    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = ">=0.91.0,<0.92.0"\n'
    )
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "retire root wheel pin")
    _git(project, "config", "core.autocrlf", "false")
    module_pyproject = module / "pyproject.toml"
    module_pyproject.write_bytes(module_pyproject.read_bytes().replace(b"\n", b"\r\n"))
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "CRLF module pin form")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_uppercase_wheel_suffix_reuse_proves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A root-reused `.WHL` wheel pin proves like its lowercase spelling.

    The writer accepts wheel suffixes case-insensitively, so the
    sealed reader must accept the uppercase form it emits without
    relaxing distribution or lineage checks.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.WHL"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    assert "quickscale_core-0.90.0" in (module / "pyproject.toml").read_text()
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused uppercase wheel pin")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()


def test_merged_pin_document_preserves_unchanged_pin_bytes() -> None:
    """The conflict merge writer never reconstructs an unchanged pin.

    A baseline pin equal in parsed value but different in spacing
    keeps the target line byte-for-byte — including a missing
    final newline when nothing changes, and the original line in
    a mixed rewrite where the other pin changes.
    """
    from quickscale_cli.commands._module_update_conflict import (
        _merged_pin_document,
    )

    target = (
        "[tool.poetry.dependencies]\n"
        'quickscale-core={path = "../../quickscale_core"}\n'
        'quickscale-ui = ">=0.90.0,<0.91.0"\n'
        "# seal note"
    )
    same_baseline = (
        "[tool.poetry.dependencies]\n"
        'quickscale-core = {path = "../../quickscale_core"}\n'
        'quickscale-ui = ">=0.90.0,<0.91.0"\n'
    )
    assert _merged_pin_document(target, same_baseline) == target

    changed_baseline = (
        "[tool.poetry.dependencies]\n"
        'quickscale-core = {path = "../../quickscale_core"}\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n'
    )
    assert _merged_pin_document(target, changed_baseline) == (
        "[tool.poetry.dependencies]\n"
        'quickscale-core={path = "../../quickscale_core"}\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n'
        "# seal note\n"
    )


def test_sealed_installation_reintroduced_wheel_pin_proves_after_merge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the current uninterrupted pin occurrence introduces provenance.

    An obsolete wheel pin with no root selection is removed and the
    seal pin restored; the writer then reintroduces the same wheel
    value under a matching root selection on a receipt-sharing
    branch.  Merging that branch unchanged proves by the writer
    commit, never by the superseded occurrence across the
    intervening different pin.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (module / "pyproject.toml").write_text(
        _forms_pyproject(
            core_dependency='{path="../../.quickscale/wheels/'
            'quickscale_core-0.90.0-py3-none-any.whl"}'
        )
    )
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale")
    _git(project, "commit", "-qm", "obsolete wheel pin")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven

    (module / "pyproject.toml").write_text(_forms_pyproject(core_dependency=_PATH_PIN))
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "restore seal pin")
    tip = _git(project, "rev-parse", "HEAD")

    _git(project, "checkout", "-q", "-b", "writer-branch", tip)
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    assert "quickscale_core-0.90.0" in (module / "pyproject.toml").read_text()
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin")

    _git(project, "checkout", "-q", "-b", "mainline", tip)
    (project / "MAINLINE.txt").write_text("mainline only\n")
    _git(project, "add", "--", "MAINLINE.txt")
    _git(project, "commit", "-qm", "mainline advance")
    _git(project, "merge", "-q", "--no-edit", "writer-branch")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()


def test_crlf_pin_conflict_resolves_without_pin_change(tmp_path: Path) -> None:
    """A CRLF pin conflict with equal parsed pins resolves byte-for-byte.

    The baseline and target carry the same lockstep value with
    different spacing over CRLF; the resolver preserves the exact
    target bytes through Git reads and the shared rewrite, so the
    ownership expectation and the published image agree and the
    merge concludes.
    """
    from quickscale_cli.commands._module_update_conflict import (
        _resolve_module_pin_conflict,
    )

    def _crlf(pin_line: str) -> bytes:
        text = _forms_pyproject(core_dependency=_PATH_PIN).replace(
            f"quickscale-core = {_PATH_PIN}", pin_line
        )
        return text.encode().replace(b"\n", b"\r\n")

    ancestor = _crlf('quickscale-core = {path = "../../quickscale_core"}')
    baseline = _crlf('quickscale-core =  {path = "../../quickscale_core"}')
    target = _crlf('quickscale-core={path = "../../quickscale_core"}')

    split = tmp_path / "split"
    _init_repo(split)
    _write_forms_tree(
        split,
        services=_CANDIDATE_SERVICES,
        pyproject=target.decode("utf-8"),
        version="0.91.0",
    )
    _git(split, "add", "-A")
    _git(split, "commit", "-qm", "split target")
    target_sha = _git(split, "rev-parse", "HEAD")

    project = tmp_path / "project"
    _init_repo(project)
    _git(project, "config", "core.autocrlf", "false")
    module = project / "modules" / "forms"
    _write_forms_tree(
        module,
        services=_CANDIDATE_SERVICES,
        pyproject=baseline.decode("utf-8"),
        version="0.91.0",
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "baseline install")
    baseline_head = _git(project, "rev-parse", "HEAD")
    _git(project, "fetch", "-q", str(split), target_sha)

    def _hash(data: bytes) -> str:
        return (
            subprocess.run(
                ["git", "hash-object", "-w", "--stdin"],  # noqa: S603
                cwd=project,
                input=data,
                check=True,
                capture_output=True,
            )
            .stdout.decode()
            .strip()
        )

    conflict = "modules/forms/pyproject.toml"
    _git(project, "update-index", "--force-remove", "--", conflict)
    index_info = "".join(
        f"100644 {_hash(data)} {stage}\t{conflict}\n"
        for stage, data in ((1, ancestor), (2, baseline), (3, target))
    )
    subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "update-index", "--index-info"],
        cwd=project,
        input=index_info.encode(),
        check=True,
        capture_output=True,
    )
    lines = _forms_pyproject(core_dependency=_PATH_PIN).splitlines(keepends=True)
    pin_index = next(
        index for index, line in enumerate(lines) if "quickscale-core" in line
    )
    prefix = "".join(lines[:pin_index]).encode().replace(b"\n", b"\r\n")
    baseline_line = baseline.splitlines(keepends=True)[pin_index]
    target_line = target.splitlines(keepends=True)[pin_index]
    (module / "pyproject.toml").write_bytes(
        prefix
        + b"<<<<<<< HEAD\n"
        + baseline_line
        + b"=======\n"
        + target_line
        + b">>>>>>> theirs\n"
    )
    (project / ".git" / "MERGE_HEAD").write_text(target_sha + "\n")
    (project / ".git" / "MERGE_MSG").write_text("merge split target\n")

    result = _resolve_module_pin_conflict(
        project,
        "modules/forms",
        target_sha,
        baseline_head,
        abort_on_refusal=False,
    )

    assert result is True
    assert (module / "pyproject.toml").read_bytes() == target
    assert _git(project, "status", "--porcelain") == ""


def test_sealed_installation_merge_restored_retired_wheel_pin_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A merge restoring a retired pin no parent carries earns no evidence.

    Genuine wheel reuse proves, both pins are retired, and a merge
    whose parents both carry the replacement value restores only
    the old module pin in its resolution.  The current occurrence
    began at that merge with no supplying parent, so the older
    genuine occurrence across the intervening value cannot
    introduce it.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven

    (module / "pyproject.toml").write_text(_forms_pyproject(core_dependency=_PATH_PIN))
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "retire module wheel pin")
    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = ">=0.91.0,<0.92.0"\n'
    )
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "retire root wheel pin")
    tip = _git(project, "rev-parse", "HEAD")

    _git(project, "checkout", "-q", "-b", "side-branch", tip)
    (project / "SIDE.txt").write_text("side only\n")
    _git(project, "add", "--", "SIDE.txt")
    _git(project, "commit", "-qm", "side advance")
    _git(project, "checkout", "-q", "-")
    (project / "MAINLINE.txt").write_text("mainline only\n")
    _git(project, "add", "--", "MAINLINE.txt")
    _git(project, "commit", "-qm", "mainline advance")
    _git(project, "merge", "-q", "--no-commit", "--no-edit", "side-branch")
    (module / "pyproject.toml").write_text(
        _forms_pyproject(
            core_dependency='{path = "../../.quickscale/wheels/'
            'quickscale_core-0.90.0-py3-none-any.whl"}'
        )
    )
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "restore wheel pin in merge resolution")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)

    # Reselecting the wheel at the root still refuses: the current
    # occurrence began at the merge with no supplying parent.
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "reselect root wheel pin")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)

    # A later CRLF-only conversion changes no pin value and must
    # not manufacture an introduction either.
    _git(project, "config", "core.autocrlf", "false")
    module_pyproject = module / "pyproject.toml"
    module_pyproject.write_bytes(module_pyproject.read_bytes().replace(b"\n", b"\r\n"))
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "CRLF module pin form")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_receipt_switch_merge_restored_pin_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A receipt-switching merge restoring a pin neither parent carries refuses.

    Two branches record the same seal under distinct installation
    identities, neither carrying the wheel pin; their merge selects
    the second installation and restores the wheel pin only in
    resolution.  A later root reselection and a CRLF-only module
    conversion must not manufacture provenance for it.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    fixture_tip = _git(project, "rev-parse", "HEAD")
    pre_install = _git(project, "rev-parse", "HEAD~1")

    _git(project, "checkout", "-q", "-b", "install-one", pre_install)
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "install on first branch")

    _git(project, "checkout", "-q", "-b", "install-two", pre_install)
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].installed_at = "2026-01-02T00:00:00"
    StateManager(project).save(branch_state)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "install on second branch")

    _git(project, "checkout", "-q", "install-one")
    subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "merge", "--no-edit", "--no-commit", "install-two"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    state_text = _git(project, "show", "install-two:.quickscale/state.yml")
    (project / ".quickscale" / "state.yml").write_text(state_text + "\n")
    merged_state = ProjectStateManager(project).load_state()
    assert merged_state is not None
    merged_state.modules["forms"].options = {}
    StateManager(project).save(merged_state)
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True, exist_ok=True)
    wheel.write_bytes(b"pinned wheel")
    (module / "pyproject.toml").write_text(
        _forms_pyproject(
            core_dependency='{path = "../../.quickscale/wheels/'
            'quickscale_core-0.90.0-py3-none-any.whl"}'
        )
    )
    _git(
        project,
        "add",
        "--",
        ".quickscale/state.yml",
        "modules/forms/pyproject.toml",
        ".quickscale",
    )
    _git(project, "commit", "-qm", "merge restores wheel pin")

    def _assert_refused() -> None:
        proof = _prove_sealed_installation(
            project, _loaded_sealed_forms_module_state(project), remote=str(bare)
        )
        assert not proof.proven
        assert not proof.local_unreadable
        assert proof.divergent_paths == ("modules/forms/pyproject.toml",)

    _assert_refused()

    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "reselect root wheel pin")
    _assert_refused()

    _git(project, "config", "core.autocrlf", "false")
    module_pyproject = module / "pyproject.toml"
    module_pyproject.write_bytes(module_pyproject.read_bytes().replace(b"\n", b"\r\n"))
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "CRLF module pin form")
    _assert_refused()


def test_sealed_installation_nested_receipt_switch_merges_keep_wheel_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two successive receipt-switching merges keep genuine wheel provenance.

    Installation A runs the real writer; B already carries the
    identical wheel pin before its receipt, and merging A into B
    selecting A's identity proves.  Merging that result into C
    while retaining A's identity and pin unchanged still proves:
    descent through the outer boundary follows the inner
    receipt-selected lineage instead of flattening it.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    fixture_tip = _git(project, "rev-parse", "HEAD")
    pre_install = _git(project, "rev-parse", "HEAD~1")
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel_text = _forms_pyproject(
        core_dependency='{path = "../../.quickscale/wheels/'
        'quickscale_core-0.90.0-py3-none-any.whl"}'
    )

    def _resolve_state_to(branch: str) -> None:
        state_text = _git(project, "show", f"{branch}:.quickscale/state.yml")
        (project / ".quickscale" / "state.yml").write_text(state_text + "\n")
        merged_state = ProjectStateManager(project).load_state()
        assert merged_state is not None
        merged_state.modules["forms"].options = {}
        StateManager(project).save(merged_state)

    # Installation A runs the real writer under its root wheel pin.
    _git(project, "checkout", "-q", "-b", "install-a", fixture_tip)
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    assert (module / "pyproject.toml").read_text() == wheel_text
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin on a")

    # Installation B carries the identical wheel pin before its receipt.
    _git(project, "checkout", "-q", "-b", "install-b", pre_install)
    wheel.parent.mkdir(parents=True, exist_ok=True)
    wheel.write_bytes(b"pinned wheel")
    (module / "pyproject.toml").write_text(wheel_text)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale")
    _git(project, "commit", "-qm", "wheel pin before b receipt")
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].installed_at = "2026-01-02T00:00:00"
    StateManager(project).save(branch_state)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "record b receipt")

    # Installation C records a third identity over the seal pin form.
    _git(project, "checkout", "-q", "-b", "install-c", pre_install)
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].installed_at = "2026-01-03T00:00:00"
    StateManager(project).save(branch_state)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "record c receipt")

    # Inner merge: A into B, retaining A's identity and pin.
    _git(project, "checkout", "-q", "install-b")
    subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "merge", "--no-edit", "--no-commit", "install-a"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    _resolve_state_to("install-a")
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "merge a into b keeping a")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    inner_tip = _git(project, "rev-parse", "HEAD")

    # Outer merge: the inner result into C, retaining A unchanged.
    _git(project, "checkout", "-q", "install-c")
    subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "merge", "--no-edit", "--no-commit", inner_tip],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    _resolve_state_to("install-a")
    _git(project, "add", "-A", "--", ".quickscale", "modules/forms", "pyproject.toml")
    _git(project, "commit", "-qm", "merge inner result into c keeping a")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_crlf_merge_during_state_gap_keeps_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A CRLF merge inside a verified state gap keeps wheel provenance.

    Genuine wheel reuse proves; the state file is then temporarily
    removed on the first-parent branch, a CRLF-only branch merges
    during the gap, and the identical state is restored.  The
    outer lineage verifies the gap transparent by identity, so
    the merge descent must not discard the original introduction
    by restarting receipt discovery inside the gap.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    writer_tip = _git(project, "rev-parse", "HEAD")
    state_bytes = (project / ".quickscale" / "state.yml").read_bytes()

    _git(project, "checkout", "-q", "-b", "crlf-branch", writer_tip)
    _git(project, "config", "core.autocrlf", "false")
    module_pyproject = module / "pyproject.toml"
    module_pyproject.write_bytes(module_pyproject.read_bytes().replace(b"\n", b"\r\n"))
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "CRLF wheel pin form")

    _git(project, "checkout", "-q", "-")
    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "temporarily remove state")
    _git(project, "merge", "-q", "--no-edit", "crlf-branch")
    (project / ".quickscale" / "state.yml").write_bytes(state_bytes)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "restore state")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_side_supplier_inside_state_gap_keeps_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Provenance continues on the sole supplying side branch inside a gap.

    Genuine wheel reuse proves; state is then deleted, a side
    branch inside the gap CRLF-converts the pin, the mainline
    restores the source-path pin, and a merge keeping the side
    branch's pin is followed by the identical state restoration.
    Neither merge parent carries recorded state, yet the side
    parent solely supplies the pin, so its chain across the
    shared gap still introduces it.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    state_bytes = (project / ".quickscale" / "state.yml").read_bytes()

    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "temporarily remove state")
    _git(project, "checkout", "-q", "-b", "side-branch")
    _git(project, "config", "core.autocrlf", "false")
    module_pyproject = module / "pyproject.toml"
    module_pyproject.write_bytes(module_pyproject.read_bytes().replace(b"\n", b"\r\n"))
    side_bytes = module_pyproject.read_bytes()
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "CRLF wheel pin form on side branch")

    _git(project, "checkout", "-q", "-")
    (module / "pyproject.toml").write_text(_forms_pyproject(core_dependency=_PATH_PIN))
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "restore source pin on mainline")
    own_merge = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "merge", "--no-commit", "--no-edit", "side-branch"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    assert own_merge.returncode != 0
    module_pyproject.write_bytes(side_bytes)
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "merge keeping side branch pin")
    (project / ".quickscale" / "state.yml").write_bytes(state_bytes)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "restore state")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_distinct_identity_in_gap_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another installation's wheel evidence inside a gap proves nothing here.

    Mainline identity A is temporarily absent while a side branch
    records the same seal under identity B, legitimately reuses
    the root wheel under B, then removes its own state.  Merging
    that sole supplying side branch and restoring A must refuse:
    across the absence, B's candidate does not continue A's
    installation identity.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    fixture_tip = _git(project, "rev-parse", "HEAD")
    state_a_bytes = (project / ".quickscale" / "state.yml").read_bytes()
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"

    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "temporarily remove state")
    _git(project, "checkout", "-q", "-b", "side-branch")
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].installed_at = "2026-01-02T00:00:00"
    StateManager(project).save(branch_state)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "record b receipt in gap")

    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True, exist_ok=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin under b")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    side_bytes = (module / "pyproject.toml").read_bytes()
    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "remove b state")

    _git(project, "checkout", "-q", "-")
    (project / "MAINLINE.txt").write_text("mainline only\n")
    _git(project, "add", "--", "MAINLINE.txt")
    _git(project, "commit", "-qm", "mainline advance in gap")
    _git(project, "merge", "-q", "--no-edit", "side-branch")
    assert (module / "pyproject.toml").read_bytes() == side_bytes
    (project / ".quickscale" / "state.yml").write_bytes(state_a_bytes)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "restore a state")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_lost_historical_root_blob_is_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A lost historical root pyproject blob is local-unreadable, not divergence.

    Genuine writer reuse proves first; a later root-only comment
    commit stays intact, then the writer commit's root blob object
    is deleted: the pin-introduction root read cannot complete, so
    the proof directs local repair with no divergent paths.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin")
    writer_commit = _git(project, "rev-parse", "HEAD")
    root_pyproject = project / "pyproject.toml"
    root_pyproject.write_text(root_pyproject.read_text() + "# later comment\n")
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "comment root pin")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven

    entry = _git(project, "ls-tree", writer_commit, "--", "pyproject.toml")
    blob_sha = entry.split()[2]
    object_path = project / ".git" / "objects" / blob_sha[:2] / blob_sha[2:]
    assert object_path.is_file()
    object_path.unlink()

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )

    assert not proof.proven
    assert proof.local_unreadable
    assert proof.divergent_paths == ()


def test_sealed_proof_acknowledgement_class_is_never_bypassable() -> None:
    """The recorded acknowledgement class for seal failures never bypasses."""
    assert SEALED_PROOF_ACKNOWLEDGEMENT_CLASS == "never_bypassable"


def test_finalize_raised_local_failure_resumes_same_transaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A raised local read failure refuses toward local repair, not reset of the remote kind.

    The recorded witness still verifies and the seal resolves, but
    local inspection raises a filesystem error: finalization refuses
    before publication directing a local repair and a resume of the
    same journal, with the remote untouched by the prescription.
    """
    project, head, target = _forms_finalize_scenario(
        tmp_path, monkeypatch, services=_BASELINE_SERVICES
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    def _fail_inspect(*_args: object, **_kwargs: object) -> list[str]:
        raise OSError("No space left on device")

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_ownership._ignored_files_under",
        _fail_inspect,
    )
    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=False
        )

    message = raised.value.format_message()
    assert "could not read the final module tree locally" in message
    assert "No space left on device" in message
    assert "Restore access to the module remote" not in message
    assert "resume this same transaction" in message
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def test_finalize_acknowledged_unreadable_seal_repeats_acknowledgement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Acknowledgement is preserved for a package gap only it admits.

    The sealed Forms rename settles under the proof, but a stale
    recorded package proof is a gap only the acknowledged posture
    admits: the lookup-failure refusal repeats
    --acknowledge-contract-vintage, and once access is restored plain
    finalization refuses the package gap while the acknowledged retry
    the refusal prints publishes.
    """
    project, head, target = _forms_finalize_scenario(
        tmp_path,
        monkeypatch,
        services=_CANDIDATE_SERVICES,
        package_gap=True,
    )
    real_lookup = _module_update_seal._sealed_tag_tree

    def _fail_lookup(*_args: object, **_kwargs: object) -> str:
        raise _UpdateSealUnreadableError("sealed release tag lookup timed out")

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_seal._sealed_tag_tree", _fail_lookup
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()
    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project,
            state,
            [target],
            confirm_contract_adoption=False,
            acknowledge_contract_vintage=True,
        )
    message = raised.value.format_message()
    assert "--acknowledge-contract-vintage" in message
    assert "resume this same transaction" in message
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head

    # Access restored: plain finalization refuses the package gap
    # the seal cannot settle, while the acknowledged retry succeeds.
    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_seal._sealed_tag_tree", real_lookup
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    with pytest.raises(click.ClickException) as plain:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=False
        )
    assert "fixture-package" in plain.value.format_message()

    state = ProjectStateManager(project).load_state()
    assert state is not None
    outcome = _module_update_finalize._finalize_update_set(
        project,
        state,
        [target],
        confirm_contract_adoption=False,
        acknowledge_contract_vintage=True,
    )
    assert outcome.failed_modules == []
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.modules["forms"].version == "0.91.0"


def test_finalize_sealed_forms_repin_recorded_during_sync_proves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A repin dependency sync records during finalization is judged proven.

    The sync publishes a new Forms pin and records its intent in the
    journal after finalization loaded its snapshot; the proof reloads the
    durable journal, so the same-run repin is the enumerated exception
    while the index still holds the post-pull sealed image.
    """
    project, _head, target = _forms_finalize_scenario(
        tmp_path,
        monkeypatch,
        services=_CANDIDATE_SERVICES,
        sync_records_repin=True,
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None

    outcome = _module_update_finalize._finalize_update_set(
        project, state, [target], confirm_contract_adoption=False
    )

    assert outcome.failed_modules == []
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.modules["forms"].version == "0.91.0"


def test_finalize_divergent_forms_refuses_even_when_witness_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A diverged Forms tree stays pending even though the old witness passes.

    The final tree keeps the pre-rename helper, so the recorded text
    witness verifies; the seal proof still diverges, and finalization
    refuses naming the divergence instead of publishing sealed
    provenance for a tree the seal never carried.
    """
    project, head, target = _forms_finalize_scenario(
        tmp_path, monkeypatch, services=_BASELINE_SERVICES
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=False
        )

    message = raised.value.format_message()
    assert "did not prove the final module tree" in message
    assert "modules/forms/services.py" in message
    assert "project-owned code outside the module tree" in message
    assert "git reset --mixed <pre_update_head>" in message
    assert "preserve pre-existing ignored files such as .env" in message
    assert "fresh transaction" in message
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def test_finalize_confirmed_rename_refuses_at_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The seal proof never unlocks a confirmed recording.

    A confirming finalize over the renamed witness refuses at the gate
    exactly as it would without the proof, with every blocking witness
    named: no token is recorded or minted through evidence the declared
    check still fails, while the plain path above publishes on the
    proof alone.
    """
    project, head, target = _forms_finalize_scenario(
        tmp_path, monkeypatch, services=_CANDIDATE_SERVICES
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=True
        )

    message = raised.value.format_message()
    assert "fixture-forms-witness" in message
    assert "Restore every named target before retrying" not in message
    assert "git reset --mixed <pre_update_head>" in message
    assert "publish a corrected sealed candidate upstream" in message
    assert "ship a new version after the candidate version has published" in message
    assert "matching CLI" in message
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def test_finalize_acknowledged_divergent_forms_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Acknowledgement bypasses witness gaps, never divergent delivery.

    The final tree keeps the pre-rename helper so the legacy witness
    verifies, but the seal proof diverges: an acknowledged finalize must
    still refuse rather than publish sealed provenance for divergent
    bytes, leaving state untouched and the journal retained.
    """
    project, head, target = _forms_finalize_scenario(
        tmp_path, monkeypatch, services=_BASELINE_SERVICES
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project,
            state,
            [target],
            confirm_contract_adoption=False,
            acknowledge_contract_vintage=True,
        )

    message = raised.value.format_message()
    assert "did not prove the final module tree" in message
    assert "modules/forms/services.py" in message
    assert "ship a new version after the candidate version has published" in message
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def test_sealed_delivery_names_staged_bytecode_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An explicitly staged bytecode entry diverges and is named as such.

    The verdict and the divergent-path report use the same tree entries,
    so a staged foreign bytecode file is reported at its exact path
    instead of hiding behind a generic reason.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module, recorded = _sealed_forms_project(tmp_path, bare, candidate)
    _land_sealed_forms(project, module)
    (module / "foreign.pyc").write_text("bytecode\n")
    _git(project, "add", "--", "modules/forms/foreign.pyc")

    proof = _prove_sealed_delivery(
        project, recorded.targets[0], recorded, remote=str(bare)
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/foreign.pyc",)


def test_finalize_sealed_forms_at_floor_leaves_scalar_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A seal-excused publication never advances the completion scalar.

    The ledger sits at the direct-upgrade floor with the 0.91.0 Forms
    witness credited and broken by the sealed rename: plain finalization
    publishes on the proof, but the stored scalar and marker stay exactly
    as recorded instead of advancing through the failing witness.
    """
    project, _head, target = _forms_finalize_scenario(
        tmp_path,
        monkeypatch,
        services=_CANDIDATE_SERVICES,
        step_minimum="0.91.0",
        project_contract="0.90.0",
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    assert not state.project.contract_version

    outcome = _module_update_finalize._finalize_update_set(
        project, state, [target], confirm_contract_adoption=False
    )

    assert outcome.failed_modules == []
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    assert reloaded.modules["forms"].version == "0.91.0"
    assert not reloaded.project.contract_version
    assert reloaded.project.project_contract == "0.90.0"


def test_finalize_confirmed_reports_all_blocking_witnesses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A confirming refusal names every blocking witness, seal-proven or not.

    The sealed Forms rename is proven, but confirmation still requires
    the declared witness; combined with a recorded lockstep failure the
    gate must report both failures and one recovery, never hide the
    Forms witness behind the seal filter for the recorder to raise
    undisclosed on retry.
    """
    project, head, target = _forms_finalize_scenario(
        tmp_path,
        monkeypatch,
        services=_CANDIDATE_SERVICES,
        also_lockstep=True,
    )
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=True
        )

    message = raised.value.format_message()
    assert "fixture-forms-witness" in message
    assert "fixture-lockstep" in message
    assert "Restore every named target before retrying" not in message
    assert "git reset --mixed <pre_update_head>" in message
    # The lockstep half is a host-pin repair outside the pulled tree; the
    # Forms half belongs to a corrected sealed candidate, republished and
    # re-sealed (the seal tag may be recreated before publication, or a
    # new version shipped after it), then reached by a fresh update with
    # the matching CLI — never by editing the pulled module tree.
    assert "repair the host pin" in message
    # One ordered recovery: no retry with the refused run's options may
    # be prescribed before the host-pin repair and the corrected seal.
    # The fresh update starts once repair and seal are ready: a
    # same-version candidate re-sealed before publication verifies now,
    # and only the new-version route waits for publication and the
    # matching CLI.
    assert "then re-run 'quickscale update' with the same options" not in message
    assert (
        "start a fresh update once the host repair and the corrected seal are ready"
        in message
    )
    assert "same-version candidate re-sealed before publication" in message
    assert "verifies the corrected seal now" in message
    assert "matching CLI for the newly published candidate" in message
    assert "recreate the seal tag before publication" in message
    assert "ship a new version after the candidate version has published" in message
    assert "do not edit or commit the pulled module tree" in message
    assert message.index("repair the host pin") < message.index(
        "start a fresh update once the host repair"
    )
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def test_finalize_lockstep_and_unproven_seal_resolve_before_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A lockstep refusal plus a divergent seal resolve before any retry.

    The Forms text witness still passes, so no module failure masks the
    divergence: the acknowledged diagnostic must order the host-pin
    repair and the seal-divergence resolution before the first fresh
    retry, never the refused run's retry first.
    """
    project, head, target = _forms_finalize_scenario(
        tmp_path,
        monkeypatch,
        services=_BASELINE_SERVICES,
        also_lockstep=True,
    )
    customization = project / "modules/forms/customization.txt"
    customization.write_text("# local customization\n")
    _git(project, "add", "--", "modules/forms/customization.txt")
    state = ProjectStateManager(project).load_state()
    assert state is not None
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project,
            state,
            [target],
            confirm_contract_adoption=False,
            acknowledge_contract_vintage=True,
        )

    message = raised.value.format_message()
    assert "fixture-lockstep" in message
    assert "fixture-forms-witness" not in message
    assert "diverges from its sealed tree" in message
    assert "modules/forms/customization.txt" in message
    assert "repair the host pin" in message
    assert "then re-run 'quickscale update' with the same options" not in message
    assert "Sealed-delivery proof:" in message
    assert "Then start a fresh update once the seal divergence is resolved" in message
    assert "same-version candidate re-sealed before publication" in message
    assert "matching CLI for the newly published candidate" in message
    assert message.index("repair the host pin") < message.index(
        "Sealed-delivery proof:"
    )
    assert message.index("Sealed-delivery proof:") < message.index(
        "Then start a fresh update once the seal divergence is resolved"
    )
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def test_finalize_confirmed_lockstep_witness_and_divergence_resolve_before_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """All three failures resolve before any fresh retry is prescribed.

    The confirming run names the failed Forms witness and the lockstep
    refusal, and the seal proof independently diverges on a staged
    customization: the one recovery must order the host-pin repair,
    the sealed upstream correction and the divergence resolution
    before the first fresh retry.
    """
    project, head, target = _forms_finalize_scenario(
        tmp_path,
        monkeypatch,
        services=_CANDIDATE_SERVICES,
        also_lockstep=True,
    )
    customization = project / "modules/forms/customization.txt"
    customization.write_text("# local customization\n")
    _git(project, "add", "--", "modules/forms/customization.txt")
    state = ProjectStateManager(project).load_state()
    assert state is not None
    # An installed Backups module without its shipped vintage credit:
    # the shared header names it outstanding, retry imperative and all.
    state.modules["backups"] = ModuleState(
        name="backups",
        version="0.90.0",
        commit_sha=head,
        prefix="modules/backups",
        branch="splits/backups-module",
        installed_at="2026-01-01T00:00:00",
    )
    state_before = (project / ".quickscale" / "state.yml").read_bytes()

    with pytest.raises(click.ClickException) as raised:
        _module_update_finalize._finalize_update_set(
            project, state, [target], confirm_contract_adoption=True
        )

    message = raised.value.format_message()
    assert "fixture-forms-witness" in message
    assert "fixture-lockstep" in message
    assert "diverges from its sealed tree" in message
    assert "modules/forms/customization.txt" in message
    assert "repair the host pin" in message
    assert "then re-run 'quickscale update' with the same options" not in message
    # The shared outstanding-module details stay, but their generic
    # retry imperative must not precede the ordered recovery below.
    assert "Outstanding installed modules:" in message
    assert (
        "Complete every named step, then re-run with "
        "--confirm-contract-adoption" not in message
    )
    assert "do not edit or commit the pulled module tree" in message
    assert "Then start a fresh update once the seal divergence is resolved" in message
    assert "same-version candidate re-sealed before publication" in message
    assert "matching CLI for the newly published candidate" in message
    assert message.index("repair the host pin") < message.index(
        "Sealed-delivery proof:"
    )
    assert message.index("Sealed-delivery proof:") < message.index(
        "Then start a fresh update once the seal divergence is resolved"
    )
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert journal._update_journal_path(project).exists()
    assert _git(project, "rev-parse", "HEAD") == head


def test_sealed_installation_later_unrelated_root_edit_still_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A same-lineage root selection added after the pin introduces nothing.

    The module wheel pin is hand-written to an older wheel with no
    root selection (refusing on its own); a later unrelated commit
    on the same lineage then selects that wheel at the root.  The
    introduction commit's tree still carries no root selection, so
    the later edit cannot retroactively supply reuse evidence.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (module / "pyproject.toml").write_text(
        _forms_pyproject(
            core_dependency='{path = "../../.quickscale/wheels/'
            'quickscale_core-0.90.0-py3-none-any.whl"}'
        )
    )
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale")
    _git(project, "commit", "-qm", "post-install wheel pin")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)

    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "later unrelated root wheel pin")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_newline_only_edit_after_seal_comment_diverges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Adding only the final newline after a seal comment is not writer output.

    The sealed pyproject ends in a comment with no final newline and
    the pin is unchanged; the exact seal image proves, while the
    installed image differing only by that final newline diverges.
    """
    _restore_real_tag_resolution(monkeypatch)
    seal_pyproject = _forms_pyproject(core_dependency=_PATH_PIN) + "# seal note"
    bare, candidate, _branch = _sealed_forms_remote(
        tmp_path, candidate_pyproject=seal_pyproject
    )
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    (module / "pyproject.toml").write_text(seal_pyproject)
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "exact sealed pyproject")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()

    (module / "pyproject.toml").write_text(seal_pyproject + "\n")
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "newline only pyproject edit")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_distinct_identity_supplier_with_state_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another installation's supplying parent proves nothing across a gap.

    Mainline identity A is temporarily absent while a side branch
    records the same seal under identity B, legitimately reuses the
    root wheel under B, and keeps B's state at its tip.  Merging
    that sole supplying side branch while keeping A's absence at
    the merge, then restoring A, must refuse: the supplying origin
    is B's, not the selected installation A's.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    fixture_tip = _git(project, "rev-parse", "HEAD")
    state_a_bytes = (project / ".quickscale" / "state.yml").read_bytes()
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"

    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "temporarily remove state")
    _git(project, "checkout", "-q", "-b", "side-branch")
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].installed_at = "2026-01-02T00:00:00"
    StateManager(project).save(branch_state)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "record b receipt in gap")

    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True, exist_ok=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin under b")
    side_bytes = (module / "pyproject.toml").read_bytes()

    _git(project, "checkout", "-q", "-")
    (project / "MAINLINE.txt").write_text("mainline only\n")
    _git(project, "add", "--", "MAINLINE.txt")
    _git(project, "commit", "-qm", "mainline advance in gap")
    merge = subprocess.run(
        ["git", "merge", "--no-commit", "--no-edit", "side-branch"],
        cwd=project,
        check=False,
        capture_output=True,
        text=True,
    )
    assert merge.returncode == 0
    _git(project, "rm", "-q", "-f", ".quickscale/state.yml")
    (module / "pyproject.toml").write_bytes(side_bytes)
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "merge side pin keeping state gap")

    (project / ".quickscale" / "state.yml").write_bytes(state_a_bytes)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "restore a state")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_absent_supplier_merged_with_receipt_proves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An absent supplying parent proves when the merge restores its receipt.

    The real writer's root-wheel reuse proves on a branch sharing
    receipt A; that branch then temporarily loses its state, and a
    merge takes its unchanged pin while restoring the exact A
    receipt from mainline.  Continuity on the absent supplying
    parent verifies against the restored identity, so the genuine
    reuse still proves.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    install_tip = _git(project, "rev-parse", "HEAD")
    state_a_bytes = (project / ".quickscale" / "state.yml").read_bytes()
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"

    _git(project, "checkout", "-q", "-b", "writer-branch", install_tip)
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True, exist_ok=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    assert "quickscale_core-0.90.0" in (module / "pyproject.toml").read_text()
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven

    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "temporarily remove state on writer branch")

    _git(project, "checkout", "-q", "-b", "mainline", install_tip)
    (project / "MAINLINE.txt").write_text("mainline only\n")
    _git(project, "add", "--", "MAINLINE.txt")
    _git(project, "commit", "-qm", "mainline advance")
    merge = subprocess.run(
        ["git", "merge", "--no-commit", "--no-edit", "writer-branch"],
        cwd=project,
        check=False,
        capture_output=True,
        text=True,
    )
    assert merge.returncode == 0
    (project / ".quickscale" / "state.yml").write_bytes(state_a_bytes)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "merge writer pin restoring receipt")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()


def test_finalize_completed_update_then_journal_free_proof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A completed sealed update clears its journal and then proves journal-free.

    Finalization runs with the real set commit: the renamed Forms
    tree publishes, the journal clears, and the tracked tree is
    clean.  The persisted receipt alone then proves the same tree
    through the journal-free proof, writing nothing.
    """
    real_commit = _module_update_io._commit_module_update_set
    project, _head, target = _forms_finalize_scenario(
        tmp_path, monkeypatch, services=_CANDIDATE_SERVICES
    )
    monkeypatch.setattr(_module_update_io, "_commit_module_update_set", real_commit)
    monkeypatch.chdir(project)
    # The scenario fixture committed the journal file itself; a real
    # project's journal is never tracked, so unstage it (the file
    # stays for finalization) before the real set commit.
    _git(project, "rm", "-q", "--cached", ".quickscale/update-journal.yml")
    state = ProjectStateManager(project).load_state()
    assert state is not None

    outcome = _module_update_finalize._finalize_update_set(
        project, state, [target], confirm_contract_adoption=False
    )

    assert outcome.failed_modules == []
    assert not journal._update_journal_path(project).exists()
    assert _git(project, "status", "--porcelain", "--untracked-files=no") == ""
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    receipt = loaded.modules["forms"]
    assert receipt.version == "0.91.0"
    assert receipt.commit_sha == target.commit_sha
    head_before = _git(project, "rev-parse", "HEAD")
    state_before = (project / ".quickscale" / "state.yml").read_bytes()
    index_before = (project / ".git" / "index").read_bytes()

    proof = _prove_sealed_installation(
        project, receipt, remote=str(tmp_path / "remote.git")
    )

    assert proof.proven
    assert proof.divergent_paths == ()
    assert _git(project, "rev-parse", "HEAD") == head_before
    assert (project / ".quickscale" / "state.yml").read_bytes() == state_before
    assert (project / ".git" / "index").read_bytes() == index_before


def test_sealed_installation_absent_supplier_pre_gap_identity_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A supplying branch whose pre-gap identity differs proves nothing.

    The real writer's wheel pin is introduced under identity A on a
    side branch, the branch then records distinct installation B
    for the same seal without changing the pin, and its state is
    removed.  A merge takes the branch's pin while restoring A:
    the identity immediately before the supplier's gap is B, not
    the selected A, so the pin's A-origin cannot prove this receipt.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    install_tip = _git(project, "rev-parse", "HEAD")
    state_a_bytes = (project / ".quickscale" / "state.yml").read_bytes()
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"

    _git(project, "checkout", "-q", "-b", "writer-branch", install_tip)
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True, exist_ok=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin under a")
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].installed_at = "2026-01-02T00:00:00"
    StateManager(project).save(branch_state)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "record b receipt over same pin")

    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "temporarily remove state on writer branch")

    _git(project, "checkout", "-q", "-b", "mainline", install_tip)
    (project / "MAINLINE.txt").write_text("mainline only\n")
    _git(project, "add", "--", "MAINLINE.txt")
    _git(project, "commit", "-qm", "mainline advance")
    merge = subprocess.run(
        ["git", "merge", "--no-commit", "--no-edit", "writer-branch"],
        cwd=project,
        check=False,
        capture_output=True,
        text=True,
    )
    assert merge.returncode == 0
    (project / ".quickscale" / "state.yml").write_bytes(state_a_bytes)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "merge writer pin restoring receipt")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_nested_supplier_state_gap_keeps_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A nested receipt-switch supplier proves across its own state gap.

    Installation A runs the real writer; B already carries the
    identical wheel pin before its receipt, and merging A into B
    selecting A's identity proves.  That inner result then loses
    its state and supplies its unchanged pin to an outer merge
    into C retaining A: descent resumes the inner receipt-selected
    lineage below the gap, nested switch boundary included.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    fixture_tip = _git(project, "rev-parse", "HEAD")
    pre_install = _git(project, "rev-parse", "HEAD~1")
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    wheel_text = _forms_pyproject(
        core_dependency='{path = "../../.quickscale/wheels/'
        'quickscale_core-0.90.0-py3-none-any.whl"}'
    )

    def _resolve_state_to(branch: str) -> None:
        state_text = _git(project, "show", f"{branch}:.quickscale/state.yml")
        (project / ".quickscale" / "state.yml").write_text(state_text + "\n")
        merged_state = ProjectStateManager(project).load_state()
        assert merged_state is not None
        merged_state.modules["forms"].options = {}
        StateManager(project).save(merged_state)

    _git(project, "checkout", "-q", "-b", "install-a", fixture_tip)
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    assert (module / "pyproject.toml").read_text() == wheel_text
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin on a")

    _git(project, "checkout", "-q", "-b", "install-b", pre_install)
    wheel.parent.mkdir(parents=True, exist_ok=True)
    wheel.write_bytes(b"pinned wheel")
    (module / "pyproject.toml").write_text(wheel_text)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale")
    _git(project, "commit", "-qm", "wheel pin before b receipt")
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].installed_at = "2026-01-02T00:00:00"
    StateManager(project).save(branch_state)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "record b receipt")

    _git(project, "checkout", "-q", "-b", "install-c", pre_install)
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].installed_at = "2026-01-03T00:00:00"
    StateManager(project).save(branch_state)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "record c receipt")

    _git(project, "checkout", "-q", "install-b")
    subprocess.run(
        ["git", "merge", "--no-edit", "--no-commit", "install-a"],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    _resolve_state_to("install-a")
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "merge a into b keeping a")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven

    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "temporarily remove state on inner branch")
    inner_tip = _git(project, "rev-parse", "HEAD")

    _git(project, "checkout", "-q", "install-c")
    subprocess.run(
        ["git", "merge", "--no-edit", "--no-commit", inner_tip],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    _resolve_state_to("install-a")
    _git(project, "add", "-A", "--", ".quickscale", "modules/forms", "pyproject.toml")
    _git(project, "commit", "-qm", "merge inner result into c keeping a")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_state_only_restore_after_identity_gap_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A state-only A restoration over B's gap certifies none of B's pin.

    Installation A is removed, B records the same seal and its
    writer legitimately introduces the reused wheel pin, B's state
    is removed and its root selection retired, then the exact old
    A state is restored without touching the module.  The restored
    commit is no fresh installation: its preserved image is B's,
    so the proof must refuse.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    fixture_tip = _git(project, "rev-parse", "HEAD")
    state_a_bytes = (project / ".quickscale" / "state.yml").read_bytes()
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"

    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "temporarily remove state")
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].installed_at = "2026-01-02T00:00:00"
    StateManager(project).save(branch_state)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "record b receipt")

    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True, exist_ok=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin under b")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven

    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = ">=0.91.0,<0.92.0"\n'
    )
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "retire root wheel pin")
    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "temporarily remove b state")

    (project / ".quickscale" / "state.yml").write_bytes(state_a_bytes)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "restore a state")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_absent_parents_select_verified_supplier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Absent merge parents are chosen by verified identity, not order.

    The first parent last recorded B and lost its state; the
    second genuinely reused the wheel under A and then lost its
    state.  Their merge restores A and takes the second parent's
    unchanged pin: discovery must select the second parent's
    verified gap, not stop at the first parent's mismatched one.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    install_tip = _git(project, "rev-parse", "HEAD")
    state_a_bytes = (project / ".quickscale" / "state.yml").read_bytes()
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"

    _git(project, "checkout", "-q", "-b", "first-parent", install_tip)
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].installed_at = "2026-01-02T00:00:00"
    StateManager(project).save(branch_state)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "record b receipt on first parent")
    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "temporarily remove state on first parent")

    _git(project, "checkout", "-q", "-b", "writer-branch", install_tip)
    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True, exist_ok=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "temporarily remove state on writer branch")

    _git(project, "checkout", "-q", "first-parent")
    merge = subprocess.run(
        ["git", "merge", "--no-commit", "--no-edit", "writer-branch"],
        cwd=project,
        check=False,
        capture_output=True,
        text=True,
    )
    assert merge.returncode == 0
    (project / ".quickscale" / "state.yml").write_bytes(state_a_bytes)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "merge writer pin restoring receipt")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_restored_identity_on_merged_away_parent_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An identity reachable only via a merged-away parent is still a restoration.

    Identity A is installed on a side branch and merged into a
    mainline that keeps identity B.  B's writer legitimately
    introduces the reused wheel pin, B's root selection is retired
    and B's state removed, then the exact old A state from the
    side branch is restored without touching the module.  A's
    identity is recorded below the gap on the merged-away second
    parent, so the restoration is no fresh installation and B's
    pin proves nothing for A.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    fixture_tip = _git(project, "rev-parse", "HEAD")
    pre_install = _git(project, "rev-parse", "HEAD~1")
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"

    _git(project, "checkout", "-q", "-b", "a-branch", pre_install)
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "install a on branch")
    a_state_bytes = (
        _git(project, "show", "a-branch:.quickscale/state.yml").encode() + b"\n"
    )

    _git(project, "checkout", "-q", "-b", "mainline", pre_install)
    _git(project, "checkout", "-q", fixture_tip, "--", ".quickscale/state.yml")
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].installed_at = "2026-01-02T00:00:00"
    StateManager(project).save(branch_state)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "record b receipt")
    merge = subprocess.run(
        ["git", "merge", "--no-commit", "--no-edit", "a-branch"],
        cwd=project,
        check=False,
        capture_output=True,
        text=True,
    )
    assert merge.returncode != 0
    _git(project, "checkout", "-q", "--ours", "--", ".quickscale/state.yml")
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "merge a branch keeping b state")

    wheel = project / wheel_relative
    wheel.parent.mkdir(parents=True, exist_ok=True)
    wheel.write_bytes(b"pinned wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin under b")
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven

    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = ">=0.91.0,<0.92.0"\n'
    )
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "retire root wheel pin")
    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "temporarily remove b state")

    (project / ".quickscale" / "state.yml").write_bytes(a_state_bytes)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "restore a state")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_two_absent_suppliers_select_verified(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two absent pin suppliers are chosen by verified identity, not order.

    Both merge parents carry the same wheel pin value and have
    lost their state: the first recorded B and reused the wheel
    under B, the second genuinely reused it under A.  Their merge
    restores A and takes the unchanged pin, so descent must select
    the second parent's verified gap, not the first parent's.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    install_tip = _git(project, "rev-parse", "HEAD")
    state_a_bytes = (project / ".quickscale" / "state.yml").read_bytes()
    wheel_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"

    def _writer_reuse() -> bytes:
        wheel = project / wheel_relative
        wheel.parent.mkdir(parents=True, exist_ok=True)
        wheel.write_bytes(b"pinned wheel")
        (project / "pyproject.toml").write_text(
            f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{wheel_relative}"}}\n'
        )
        from quickscale_cli.utils._dependency_write import (
            _patch_module_path_dependencies,
        )

        _patch_module_path_dependencies(project, {"forms": {}}, None)
        written = (module / "pyproject.toml").read_bytes()
        _git(
            project,
            "add",
            "-A",
            "--",
            "modules/forms",
            ".quickscale",
            "pyproject.toml",
        )
        _git(project, "commit", "-qm", "writer reused wheel pin")
        return written

    _git(project, "checkout", "-q", "-b", "b-branch", install_tip)
    branch_state = ProjectStateManager(project).load_state()
    assert branch_state is not None
    branch_state.modules["forms"].installed_at = "2026-01-02T00:00:00"
    StateManager(project).save(branch_state)
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "record b receipt")
    _writer_reuse()
    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "temporarily remove state on b branch")

    _git(project, "checkout", "-q", "-b", "a-branch", install_tip)
    a_pin_bytes = _writer_reuse()
    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    _git(project, "rm", "-q", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "temporarily remove state on a branch")

    _git(project, "checkout", "-q", "b-branch")
    merge = subprocess.run(
        ["git", "merge", "--no-commit", "--no-edit", "a-branch"],
        cwd=project,
        check=False,
        capture_output=True,
        text=True,
    )
    assert merge.returncode == 0
    (module / "pyproject.toml").write_bytes(a_pin_bytes)
    (project / ".quickscale" / "state.yml").write_bytes(state_a_bytes)
    _git(
        project,
        "add",
        "--",
        "modules/forms/pyproject.toml",
        ".quickscale/state.yml",
    )
    _git(project, "commit", "-qm", "merge writer pin restoring receipt")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()


def test_sealed_installation_mixed_sides_wheel_evidence_is_per_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Root-wheel evidence for one pin value never excuses another value.

    An old wheel pin is introduced with no root selection, a root
    selection for it arrives later, a receipt-version wheel pin is
    introduced under that selection, the selection is retired, and
    the old pin is restored (clean proof refuses).  Staging the
    receipt-version pin while the worktree keeps the old pin must
    still refuse: the staged value's introduction evidence belongs
    to the staged value only.
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    old_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    new_relative = ".quickscale/wheels/quickscale_core-0.91.0-py3-none-any.whl"
    old_text = _forms_pyproject(
        core_dependency='{path = "../../.quickscale/wheels/'
        'quickscale_core-0.90.0-py3-none-any.whl"}'
    )
    new_text = _forms_pyproject(
        core_dependency='{path = "../../.quickscale/wheels/'
        'quickscale_core-0.91.0-py3-none-any.whl"}'
    )

    def _commit_pin(text: str, wheel_relative: str, message: str) -> None:
        wheel = project / wheel_relative
        wheel.parent.mkdir(parents=True, exist_ok=True)
        wheel.write_bytes(b"pinned wheel")
        (module / "pyproject.toml").write_text(text)
        _git(project, "add", "-A", "--", "modules/forms", ".quickscale")
        _git(project, "commit", "-qm", message)

    _commit_pin(old_text, old_relative, "old wheel pin without root selection")

    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{old_relative}"}}\n'
    )
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "root wheel pin")

    _commit_pin(new_text, new_relative, "receipt wheel pin under old root")

    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = ">=0.91.0,<0.92.0"\n'
    )
    _git(project, "add", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "retire root wheel pin")

    (module / "pyproject.toml").write_text(old_text)
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    _git(project, "commit", "-qm", "restore old wheel pin")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)

    (module / "pyproject.toml").write_text(new_text)
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    (module / "pyproject.toml").write_text(old_text)

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_sealed_installation_mixed_sides_each_value_with_own_evidence_proves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A worktree reused wheel and a staged receipt wheel each prove on own evidence.

    The real writer's old-wheel reuse is committed under a root
    selection of that wheel; the receipt-version wheel file is
    committed beside it.  Staging the receipt-version pin while
    the worktree keeps the reused old pin proves both sides: each
    side's value has its own evidence (root reuse for the old
    value, receipt form for the staged value).
    """
    _restore_real_tag_resolution(monkeypatch)
    bare, candidate, _branch = _sealed_forms_remote(tmp_path)
    project, module = _committed_sealed_forms_project(
        tmp_path, bare, candidate, core_dependency=_PATH_PIN
    )
    old_relative = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"
    new_relative = ".quickscale/wheels/quickscale_core-0.91.0-py3-none-any.whl"
    wheel = project / old_relative
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(b"pinned wheel")
    new_wheel = project / new_relative
    new_wheel.write_bytes(b"receipt wheel")
    (project / "pyproject.toml").write_text(
        f'[tool.poetry.dependencies]\nquickscale-core = {{path = "{old_relative}"}}\n'
    )
    from quickscale_cli.utils._dependency_write import (
        _patch_module_path_dependencies,
    )

    _patch_module_path_dependencies(project, {"forms": {}}, None)
    old_text = (module / "pyproject.toml").read_text()
    assert "quickscale_core-0.90.0" in old_text
    _git(project, "add", "-A", "--", "modules/forms", ".quickscale", "pyproject.toml")
    _git(project, "commit", "-qm", "writer reused wheel pin")

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven

    (module / "pyproject.toml").write_text(
        _forms_pyproject(
            core_dependency='{path = "../../.quickscale/wheels/'
            'quickscale_core-0.91.0-py3-none-any.whl"}'
        )
    )
    _git(project, "add", "--", "modules/forms/pyproject.toml")
    (module / "pyproject.toml").write_text(old_text)

    proof = _prove_sealed_installation(
        project, _loaded_sealed_forms_module_state(project), remote=str(bare)
    )
    assert proof.proven
    assert proof.divergent_paths == ()
