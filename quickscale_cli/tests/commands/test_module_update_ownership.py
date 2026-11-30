"""Ownership checks for a resumed module update."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from quickscale_cli.commands import _module_update_ownership as ownership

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
