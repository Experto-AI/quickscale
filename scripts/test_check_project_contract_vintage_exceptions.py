"""Reviewed commit-level range exceptions for the project-contract vintage gate."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER = REPO_ROOT / "scripts" / "check_project_contract_vintage.py"
LEDGER = REPO_ROOT / "scripts" / "project_contract_vintage_exceptions.json"
SETTINGS_TEMPLATE = (
    "quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2"
)
DECLARATION = "quickscale_core/src/quickscale_core/data/project_contract.yml"
_BASE_DECLARATION = "runtime_watch_since: '0.89.0'\nsteps: []\n"


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    hooks = repo.parent / f"{repo.name}-empty-hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={hooks}",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "tag.gpgsign=false",
            *args,
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )


def _commit(repo: Path, message: str, files: dict[str, str]) -> str:
    for relative, content in files.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", message)
    return _git(repo, "rev-parse", "HEAD").stdout.strip()


def _failing_repository(tmp_path: Path) -> tuple[Path, str, str]:
    """Build a repository whose second commit is a contract violation."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {"README.md": "initial\n", DECLARATION: _BASE_DECLARATION},
    )
    failing = _commit(repo, "tweak the settings template", {SETTINGS_TEMPLATE: "changed\n"})
    return repo, base, failing


def _write_document(tmp_path: Path, document: object) -> Path:
    path = tmp_path / "exceptions.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _write_exceptions(tmp_path: Path, entries: list[dict[str, str]]) -> Path:
    return _write_document(tmp_path, {"schema_version": 1, "exceptions": entries})


def _run(repo: Path, *args: str, exceptions: Path) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    for name in (
        "GITHUB_BASE_REF",
        "GITHUB_EVENT_PATH",
        "PROJECT_VINTAGE_BASE_REF",
        "PROJECT_VINTAGE_EXCEPTIONS",
    ):
        env.pop(name, None)
    env["PROJECT_VINTAGE_EXCEPTIONS"] = str(exceptions)
    return subprocess.run(
        [sys.executable, str(CHECKER), *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_named_commit_exception_exempts_its_violation(tmp_path: Path) -> None:
    repo, base, failing = _failing_repository(tmp_path)
    exceptions = _write_exceptions(
        tmp_path,
        [
            {
                "commit": failing,
                "reason": "superseded WIP checkpoint",
                "decision_ref": "restore-diagnostics-wip-range-exception",
            }
        ],
    )

    result = _run(repo, "--base-ref", base, exceptions=exceptions)

    assert result.returncode == 0, result.stderr
    assert failing[:12] in result.stdout
    assert "superseded WIP checkpoint" in result.stdout


def test_without_the_exception_the_commit_fails(tmp_path: Path) -> None:
    repo, base, failing = _failing_repository(tmp_path)
    exceptions = _write_exceptions(tmp_path, [])

    result = _run(repo, "--base-ref", base, exceptions=exceptions)

    assert result.returncode == 1
    assert failing[:12] in result.stderr
    assert "Traceback" not in result.stderr


def test_exception_for_another_commit_does_not_exempt(tmp_path: Path) -> None:
    repo, base, failing = _failing_repository(tmp_path)
    exceptions = _write_exceptions(
        tmp_path,
        [
            {
                "commit": base,
                "reason": "a different commit",
                "decision_ref": "restore-diagnostics-wip-range-exception",
            }
        ],
    )

    result = _run(repo, "--base-ref", base, exceptions=exceptions)

    assert result.returncode == 1
    assert failing[:12] in result.stderr


@pytest.mark.parametrize(
    "document",
    [
        {"schema_version": 2, "exceptions": []},
        {"schema_version": 1},
        {
            "schema_version": 1,
            "exceptions": [{"commit": "abc", "reason": "r", "decision_ref": "d"}],
        },
        {
            "schema_version": 1,
            "exceptions": [
                {
                    "commit": "a" * 40,
                    "reason": "r",
                    "decision_ref": "d",
                    "untracked": "field",
                }
            ],
        },
        {
            "schema_version": 1,
            "exceptions": [{"commit": "a" * 40, "reason": " ", "decision_ref": "d"}],
        },
        {
            "schema_version": 1,
            "exceptions": [
                {"commit": "a" * 40, "reason": "r", "decision_ref": "d"},
                {"commit": "a" * 40, "reason": "r", "decision_ref": "d"},
            ],
        },
    ],
)
def test_malformed_ledger_fails_closed(tmp_path: Path, document: object) -> None:
    repo, base, _ = _failing_repository(tmp_path)
    exceptions = _write_document(tmp_path, document)

    result = _run(repo, "--base-ref", base, exceptions=exceptions)

    assert result.returncode == 2
    assert "ERROR: [PROJECT_CONTRACT_VINTAGE]" in result.stderr
    assert "Traceback" not in result.stderr


def test_unreadable_ledger_fails_closed(tmp_path: Path) -> None:
    repo, base, _ = _failing_repository(tmp_path)
    malformed = tmp_path / "exceptions.json"
    malformed.write_text("not json", encoding="utf-8")

    result = _run(repo, "--base-ref", base, exceptions=malformed)

    assert result.returncode == 2
    assert "not valid JSON" in result.stderr


def _is_shallow_repository() -> bool:
    return (
        subprocess.run(
            ["git", "rev-parse", "--is-shallow-repository"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        ).stdout.strip()
        == "true"
    )


def test_repository_ledger_names_a_reachable_commit() -> None:
    """The checked-in exception stays bound to real, merged history."""
    if _is_shallow_repository():
        pytest.skip(
            "a shallow checkout cannot prove the historical exception is reachable; "
            "the full-history vintage gate validates it"
        )
    document = json.loads(LEDGER.read_text(encoding="utf-8"))

    assert document["schema_version"] == 1
    for entry in document["exceptions"]:
        commit = entry["commit"]
        assert (
            subprocess.run(
                ["git", "cat-file", "-e", f"{commit}^{{commit}}"],
                cwd=REPO_ROOT,
                capture_output=True,
                timeout=30,
                check=False,
            ).returncode
            == 0
        )
        assert (
            subprocess.run(
                ["git", "merge-base", "--is-ancestor", commit, "HEAD"],
                cwd=REPO_ROOT,
                capture_output=True,
                timeout=30,
                check=False,
            ).returncode
            == 0
        )
