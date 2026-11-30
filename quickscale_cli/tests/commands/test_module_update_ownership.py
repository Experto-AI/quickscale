"""Ownership checks for a resumed module update."""

from __future__ import annotations

import subprocess
from pathlib import Path

from quickscale_cli.commands import _module_update_journal as journal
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
