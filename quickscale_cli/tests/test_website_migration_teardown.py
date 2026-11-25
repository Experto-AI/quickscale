"""Structured teardown outcomes for website-migration verification."""

import subprocess
from pathlib import Path

import pytest

from quickscale_devtools.website_migration import (
    WebsiteMigrationInput,
    run_website_migration,
)
from quickscale_devtools.website_migration.model import (
    RecipientServicesTeardown,
    WebsiteMigrationReport,
)
from quickscale_devtools.website_migration.report_actions import _cleanup_actions
from test_website_migration import (
    _compose_project_name_from_calls,
    _docker_verification_result,
    _write_project,
)


def _write_pair(tmp_path: Path) -> tuple[Path, Path]:
    """Write one donor and recipient project pair."""
    donor = _write_project(
        tmp_path / "donor", slug="beta-site", package="beta_site", marker="donor"
    )
    recipient = _write_project(
        tmp_path / "recipient",
        slug="beta-site",
        package="beta_site",
        marker="recipient",
    )
    return donor, recipient


def test_run_owned_network_keeps_marker_and_reports_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A network Compose left behind keeps the marker and asks for cleanup."""
    donor, recipient = _write_pair(tmp_path)
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        argv = tuple(command)
        calls.append(argv)
        if argv[:3] == ("docker", "network", "ls"):
            project = next(
                token.removeprefix("label=com.docker.compose.project=")
                for token in argv
                if token.startswith("label=com.docker.compose.project=")
            )
            return subprocess.CompletedProcess(
                argv, 0, stdout=f"{project}_default\n", stderr=""
            )
        return _docker_verification_result(argv)

    monkeypatch.setattr(subprocess, "run", fake_run)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first", donor=donor, recipient=recipient, dry_run=False
        )
    )

    assert report.status == "ready", report.blockers
    project = _compose_project_name_from_calls(
        [(command, recipient) for command in calls]
    )
    teardown = report.recipient_services_teardown
    assert isinstance(teardown, RecipientServicesTeardown)
    assert teardown.completed is False
    assert teardown.networks_retained == (f"{project}_default",)
    assert teardown.marker_path is not None
    stop = next(
        step for step in report.skipped_steps if step.step == "stop-recipient-services"
    )
    action = next(
        action
        for action in report.pending_manual_actions
        if action.action == "complete-recipient-services-cleanup"
    )
    for detail in (stop.detail, action.detail):
        assert f"{project}_default" in detail
        assert "network" in detail
    assert "resolved network name for a network" in action.rule
    assert "leave that route out" in action.rule
    assert "does not block removing a network" in action.rule
    assert "cannot prove its own label and model identity, stop" in action.rule
    assert "remove-recipient-services-marker" not in {
        action.action for action in report.pending_manual_actions
    }
    marker_path = Path(teardown.marker_path)
    assert marker_path.is_file()
    assert list(tmp_path.glob(".qs-website-verify-*.verification.yml"))


def _report_with_teardown(
    teardown: RecipientServicesTeardown,
) -> WebsiteMigrationReport:
    """Return a minimal report carrying one structured teardown outcome."""
    return WebsiteMigrationReport(
        report_version="1",
        generated_at="",
        phase="run",
        mode="fresh-first",
        status="ready",
        dry_run=False,
        donor_path="",
        recipient_path="",
        recipient_services_teardown=teardown,
    )


def test_completion_comes_from_structured_fields_not_detail_text() -> None:
    """Completion and recovery selection do not depend on diagnostic text."""
    assert RecipientServicesTeardown(resources_may_exist=True).completed is True
    retained = RecipientServicesTeardown(
        resources_may_exist=True,
        networks_retained=("qs-website-verify-" + "a" * 32 + "_default",),
    )
    assert retained.completed is False
    marker_failed = RecipientServicesTeardown(
        resources_may_exist=True, marker_removal_failed=True
    )
    assert marker_failed.completed is False


def test_cleanup_action_selection_ignores_detail_text() -> None:
    """The same structured outcome selects the same action with any detail text."""
    for detail in ("", "the run marker could not be removed"):
        marker_report = _report_with_teardown(
            RecipientServicesTeardown(
                resources_may_exist=True,
                detail=detail,
                marker_removal_failed=True,
                marker_path="/tmp/run.verification.yml",
            )
        )
        assert [action.action for action in _cleanup_actions(marker_report)] == [
            "remove-recipient-services-marker"
        ]
        retained_report = _report_with_teardown(
            RecipientServicesTeardown(
                resources_may_exist=True,
                detail=detail,
                networks_retained=("qs-website-verify-" + "b" * 32 + "_default",),
            )
        )
        assert [action.action for action in _cleanup_actions(retained_report)] == [
            "complete-recipient-services-cleanup"
        ]


def test_marker_message_in_teardown_detail_does_not_select_marker_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A marker phrase in a failure detail cannot hide an incomplete Docker teardown."""
    donor, recipient = _write_pair(tmp_path)
    calls: list[tuple[str, ...]] = []

    def fake_run(command, **kwargs):
        argv = tuple(command)
        calls.append(argv)
        if argv[:3] == ("docker", "compose", "--project-name") and argv[-1:] == (
            "down",
        ):
            return subprocess.CompletedProcess(
                argv,
                1,
                stdout="",
                stderr=f"the run marker could not be removed: {recipient}",
            )
        if argv[:1] == ("docker",):
            return _docker_verification_result(argv)
        joined = " ".join(argv)
        return subprocess.CompletedProcess(
            argv, 0, stdout=f"stdout:{joined}", stderr=f"stderr:{joined}"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first", donor=donor, recipient=recipient, dry_run=False
        )
    )

    assert report.status == "ready", report.blockers
    teardown = report.recipient_services_teardown
    assert isinstance(teardown, RecipientServicesTeardown)
    assert teardown.docker_cleanup_failed is True
    assert teardown.marker_path is not None
    assert Path(teardown.marker_path).is_file()
    actions = {action.action for action in report.pending_manual_actions}
    assert "complete-recipient-services-cleanup" in actions
    assert "remove-recipient-services-marker" not in actions
