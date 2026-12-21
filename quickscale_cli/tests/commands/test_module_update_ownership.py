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
from quickscale_cli.commands import _module_update_finalize as _module_update_finalize
from quickscale_cli.commands import _module_update_io as _module_update_io
from quickscale_cli.commands import _module_update_journal as journal
from quickscale_cli.commands import _module_update_ownership as ownership
from quickscale_cli.commands import contract_vintage as _contract_vintage
import quickscale_cli.commands._contract_vintage_support as _vintage_support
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
