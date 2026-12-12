"""Behavior tests for the pre-tag release check, against stub tools."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent


def _executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, timeout=30)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    for name in ("release_tag_check.sh", "check_commit_testimony.py", "_git_refs.py"):
        shutil.copy2(SCRIPTS / name, scripts / name)
    (root / "VERSION").write_text("1.2.3\n", encoding="utf-8")
    (root / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    _executable(scripts / "version_tool.sh", '#!/bin/sh\nexit "${STUB_VERSION:-0}"\n')
    (scripts / "check_module_seals.py").write_text(
        'import os\nraise SystemExit(int(os.environ.get("STUB_SEALS", "0")))\n', encoding="utf-8"
    )
    (scripts / "check_index_projects.py").write_text(
        'import os\nraise SystemExit(int(os.environ.get("STUB_PROJECTS", "0")))\n',
        encoding="utf-8",
    )
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "Test")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "core.hooksPath", "/dev/null")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "v1: seed")
    _git(root, "commit", "-qm", "v1: release", "--allow-empty")
    return root


def _run(repo: Path, **stubs: str) -> subprocess.CompletedProcess[str]:
    bin_dir = repo.parent / "bin"
    bin_dir.mkdir(exist_ok=True)
    _executable(bin_dir / "gh", '#!/bin/sh\necho "${STUB_CI-completed/success}"\n')
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "PYTHON": sys.executable,
        **stubs,
    }
    return subprocess.run(
        [str(repo / "scripts" / "release_tag_check.sh")],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_ready_commit_passes_and_no_tag_is_created(repo: Path) -> None:
    result = _run(repo)

    assert result.returncode == 0, result.stderr
    assert "ready to tag" in result.stdout
    tags = subprocess.run(["git", "tag"], cwd=repo, capture_output=True, text=True, check=True)
    assert tags.stdout == ""


@pytest.mark.parametrize(
    ("stubs", "failure"),
    [
        ({"STUB_CI": "completed/failure"}, "Green hosted CI run"),
        ({"STUB_CI": "in_progress/"}, "Green hosted CI run"),
        ({"STUB_CI": ""}, "Green hosted CI run"),
        ({"STUB_VERSION": "1"}, "Version metadata"),
        ({"STUB_SEALS": "1"}, "Module seals"),
        ({"STUB_PROJECTS": "1"}, "Projects exist on TestPyPI and PyPI"),
    ],
)
def test_each_failed_check_blocks_the_tag(repo: Path, stubs: dict[str, str], failure: str) -> None:
    result = _run(repo, **stubs)

    assert result.returncode == 1
    assert f"- {failure}" in result.stderr


def test_dirty_tree_blocks_the_tag(repo: Path) -> None:
    (repo / "extra.txt").write_text("x\n", encoding="utf-8")

    result = _run(repo)

    assert result.returncode == 1
    assert "- Clean working tree" in result.stderr


def test_moved_tag_regression_is_caught(repo: Path) -> None:
    """The 0.90.0 failure: a resolver that trusts a tag event's ``before``."""
    helper = repo / "scripts" / "_git_refs.py"
    text = helper.read_text(encoding="utf-8")
    assert text.count('startswith("refs/tags/")') == 1
    helper.write_text(
        text.replace('startswith("refs/tags/")', 'startswith("never/")'), encoding="utf-8"
    )
    _git(repo, "commit", "-qam", "v1: regress")

    result = _run(repo)

    assert result.returncode == 1
    assert "- Commit testimony, moved-tag event" in result.stderr
    assert "- Commit testimony, new-tag event" not in result.stderr
