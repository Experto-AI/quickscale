"""Reporting of ambiguous verification volume ownership."""

import json
import subprocess
from pathlib import Path

import pytest

from quickscale_devtools.website_migration import (
    WebsiteMigrationInput,
    run_website_migration,
)
from test_website_migration import _docker_verification_result, _write_project


def test_conflicting_volume_label_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cleanup report identifies the conflicting volume without deleting it."""
    donor = _write_project(
        tmp_path / "donor", slug="beta-site", package="beta_site", marker="donor"
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        argv = tuple(command)
        calls.append(argv)
        result = _docker_verification_result(argv)
        if argv[:3] == ("docker", "volume", "inspect"):
            payload = json.loads(result.stdout)
            payload["Labels"]["com.docker.compose.volume"] = "unexpected"
            result.stdout = json.dumps(payload)
        return result

    monkeypatch.setattr(subprocess, "run", fake_run)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first", donor=donor, recipient=recipient, dry_run=False
        )
    )
    assert report.status == "ready", report.blockers
    stop = next(
        step for step in report.skipped_steps if step.step == "stop-recipient-services"
    )
    action = next(
        action
        for action in report.pending_manual_actions
        if action.action == "complete-recipient-services-cleanup"
    )
    project = next(
        argv[3] for argv in calls if argv[:3] == ("docker", "compose", "--project-name")
    )
    for detail in (stop.detail, action.detail):
        assert f"{project}_postgres_data" in detail
        assert "postgres_data" in detail and "unexpected" in detail
    assert report.status == "ready"
    assert not any(argv[:3] == ("docker", "volume", "rm") for argv in calls)
    assert list(tmp_path.glob(".qs-website-verify-*.verification.yml"))


@pytest.mark.parametrize("changed_label", ["project", "volume"])
def test_late_volume_label_change_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, changed_label: str
) -> None:
    """Reinspection refuses a replacement and reports both ownership labels."""
    donor = _write_project(
        tmp_path / "donor", slug="beta-site", package="beta_site", marker="donor"
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    calls: list[tuple[str, ...]] = []
    inspections = 0

    def fake_run(command, **kwargs):
        nonlocal inspections
        argv = tuple(command)
        calls.append(argv)
        result = _docker_verification_result(argv, volume_keys=("postgres_data",))
        if argv[:3] == ("docker", "volume", "inspect"):
            inspections += 1
            if inspections == 2:
                payload = json.loads(result.stdout)
                payload["Labels"][f"com.docker.compose.{changed_label}"] = "replacement"
                result.stdout = json.dumps(payload)
        return result

    monkeypatch.setattr(subprocess, "run", fake_run)
    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )
    assert report.status == "ready", report.blockers
    stop = next(s for s in report.skipped_steps if s.step == "stop-recipient-services")
    action = next(
        a
        for a in report.pending_manual_actions
        if a.action == "complete-recipient-services-cleanup"
    )
    project = next(
        a[3] for a in calls if a[:3] == ("docker", "compose", "--project-name")
    )
    observed_project = "replacement" if changed_label == "project" else project
    observed_key = "replacement" if changed_label == "volume" else "postgres_data"
    for detail in (stop.detail, action.detail):
        assert f"{project}_postgres_data" in detail
        assert f"expected project={project!r}, logical key='postgres_data'" in detail
        assert (
            f"observed project={observed_project!r}, logical key={observed_key!r}"
            in detail
        )
    assert inspections == 2
    assert not any(a[:3] == ("docker", "volume", "rm") for a in calls)
