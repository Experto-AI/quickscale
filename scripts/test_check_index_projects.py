"""Tests for the pre-tag check that every released project exists on both indexes."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_index_projects
import check_release_published

NAMES = ("quickscale-core", "quickscale-ui", "quickscale-cli", "quickscale")


@pytest.fixture
def missing(monkeypatch: pytest.MonkeyPatch) -> set[tuple[str, str]]:
    """Mutable set of ``(index, distribution)`` pairs the fake indexes lack."""
    absent: set[tuple[str, str]] = set()
    by_url = {url: name for name, (url, _) in check_index_projects.INDEXES.items()}

    def fetch(distribution: str, index_url: str) -> dict[str, object]:
        if (by_url[index_url], distribution) in absent:
            return {"releases": {}}
        return {"releases": {"0.1.0": []}}

    monkeypatch.setattr(check_release_published, "fetch_index_payload", fetch)
    monkeypatch.setattr(check_release_published, "release_distributions", lambda _root: NAMES)
    monkeypatch.delenv("PENDING_PUBLISHERS", raising=False)
    return absent


def test_existing_projects_pass(missing: set[tuple[str, str]]) -> None:
    assert check_index_projects.main([]) == 0


def test_new_project_fails_until_its_own_publisher_is_confirmed(
    missing: set[tuple[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing.add(("pypi", "quickscale-ui"))

    assert check_index_projects.main([]) == 1
    assert 'PENDING_PUBLISHERS="pypi:quickscale-ui"' in capsys.readouterr().err
    monkeypatch.setenv("PENDING_PUBLISHERS", "testpypi:quickscale-ui")
    assert check_index_projects.main([]) == 1
    monkeypatch.setenv("PENDING_PUBLISHERS", "pypi:quickscale-ui")
    assert check_index_projects.main([]) == 0


def test_several_new_projects_cannot_be_confirmed_away(
    missing: set[tuple[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing.update({("testpypi", "quickscale-ui"), ("testpypi", "quickscale-cli")})
    monkeypatch.setenv("PENDING_PUBLISHERS", "testpypi:quickscale-ui testpypi:quickscale-cli")

    assert check_index_projects.main([]) == 1
    assert "Upload all but one manually" in capsys.readouterr().err


def test_unreadable_index_is_not_reported_as_a_missing_project(
    missing: set[tuple[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(distribution: str, index_url: str) -> dict[str, object]:
        raise check_release_published.IndexUnavailableError("down")

    monkeypatch.setattr(check_release_published, "fetch_index_payload", fail)

    assert check_index_projects.main([]) == 2
