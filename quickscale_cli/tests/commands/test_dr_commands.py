"""Tests for the public disaster-recovery command surface."""

import json
import quickscale_cli.commands._dr_adapter as _dr_adapter
import quickscale_cli.utils._railway_cli as _railway_cli
import quickscale_cli.commands._dr_report as _dr_report
import quickscale_cli.commands._dr_context as _dr_context
import quickscale_cli.commands._dr_env_sync as _dr_env_sync
import quickscale_cli.commands.dr_output as _dr_output
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import click
import pytest
from click.testing import CliRunner

from quickscale_cli.commands._dr_context import (
    DisasterRecoveryContext,
    DrRouteSpec,
)
from quickscale_cli.commands.dr_commands import (
    dr,
)
from quickscale_cli.utils.project_identity import ProjectIdentity
from quickscale_core.runtime import SAFE_DR_ERROR_MARKER


def _context(
    *,
    route: str = "local-to-railway-develop",
) -> DisasterRecoveryContext:
    route_specs = {
        "local-to-railway-develop": DrRouteSpec(
            label="local-to-railway-develop",
            source_kind="local",
            source_environment="local",
            target_kind="railway",
            target_environment="railway-develop",
        ),
        "railway-develop-to-railway-production": DrRouteSpec(
            label="railway-develop-to-railway-production",
            source_kind="railway",
            source_environment="railway-develop",
            target_kind="railway",
            target_environment="railway-production",
        ),
    }
    selected_route = route_specs[route]
    return DisasterRecoveryContext(
        route=selected_route,
        identity=ProjectIdentity(slug="myapp", package="myapp"),
        source_service=(
            "myapp-develop" if selected_route.source_kind == "railway" else None
        ),
        target_service="myapp-target",
        source_railway_environment=None,
        target_railway_environment=None,
        source_runtime_variables={"DEBUG": "False"},
        target_runtime_variables={"DEBUG": "False"},
    )


def test_capture_requires_source_service_for_railway_source_route() -> None:
    runner = CliRunner()

    with (
        patch("quickscale_cli.commands._dr_context._validate_project_and_docker"),
        patch(
            "quickscale_core.utils.project_identity.resolve_project_identity",
            return_value=ProjectIdentity(slug="myapp", package="myapp"),
        ),
    ):
        result = runner.invoke(
            dr,
            [
                "capture",
                "--route",
                "railway-develop-to-railway-production",
            ],
        )

    assert result.exit_code == 1
    assert "requires --source-service" in result.output


def test_plan_requires_target_service_for_railway_target_route() -> None:
    runner = CliRunner()

    with patch("quickscale_cli.commands._dr_context._validate_project_and_docker"):
        result = runner.invoke(
            dr,
            [
                "plan",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
            ],
        )

    assert result.exit_code == 1
    assert "requires --target-service" in result.output


def test_capture_local_route_outputs_snapshot_summary() -> None:
    runner = CliRunner()
    context = _context()

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._capture_snapshot_report",
            return_value={
                "snapshot_id": "snap-123",
                "source_environment": "local",
                "status": "ready",
                "capture_outcome": "full",
                "authoritative_dump": {"filename": "db.dump"},
            },
        ),
    ):
        result = runner.invoke(
            dr,
            ["capture", "--route", "local-to-railway-develop"],
        )

    assert result.exit_code == 0
    assert "Snapshot id: snap-123" in result.output
    assert "Snapshot status: ready" in result.output
    assert "Capture outcome: full" in result.output
    assert "Database artifact: db.dump" in result.output


def test_capture_outputs_json_snapshot_payload() -> None:
    runner = CliRunner()
    context = _context()

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._capture_snapshot_report",
            return_value={
                "snapshot_id": "snap-123",
                "source_environment": "local",
                "status": "ready",
                "capture_outcome": "full",
                "authoritative_dump": {"filename": "db.dump"},
            },
        ),
    ):
        result = runner.invoke(
            dr,
            ["capture", "--route", "local-to-railway-develop", "--json"],
        )

    assert result.exit_code == 0
    assert json.loads(result.output) == {
        "route": "local-to-railway-develop",
        "snapshot": {
            "snapshot_id": "snap-123",
            "source_environment": "local",
            "status": "ready",
            "capture_outcome": "full",
            "authoritative_dump": {"filename": "db.dump"},
        },
    }


def test_capture_resume_forwards_snapshot_id() -> None:
    runner = CliRunner()
    context = _context()

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._capture_snapshot_report",
            return_value={
                "snapshot_id": "snap-123",
                "source_environment": "local",
                "status": "ready",
                "capture_outcome": "full",
                "authoritative_dump": {"filename": "db.dump"},
            },
        ) as mocked_capture,
    ):
        result = runner.invoke(
            dr,
            [
                "capture",
                "--route",
                "local-to-railway-develop",
                "--resume",
                "snap-123",
            ],
        )

    assert result.exit_code == 0
    mocked_capture.assert_called_once_with(
        context,
        resume_snapshot_id="snap-123",
    )


def test_capture_dump_only_reports_failure_and_keeps_dump_details() -> None:
    runner = CliRunner()
    context = _context()
    report = {
        "snapshot_id": "snap-123",
        "source_environment": "local",
        "status": "failed",
        "capture_outcome": "dump-only",
        "capture_failure": (
            "media-sync-manifest.json failed; raw diagnostics are withheld. Run "
            "the documented read-only checks for the diagnosis."
        ),
        "failure_note": (
            "snapshot sidecar capture failed: media-sync-manifest.json: "
            "private-provider-sentinel"
        ),
        "children": {
            "database": {"status": "ready", "error": "nested-provider-sentinel"},
        },
        "authoritative_dump": {
            "filename": "db.dump",
            "artifact_id": 42,
            "local_path": "/tmp/db.dump",
        },
    }

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._capture_snapshot_report",
            return_value=report,
        ),
    ):
        result = runner.invoke(
            dr,
            ["capture", "--route", "local-to-railway-develop"],
        )

    assert result.exit_code == 1
    assert "Snapshot id: snap-123" in result.output
    assert "Snapshot status: failed" in result.output
    assert "Capture outcome: dump-only" in result.output
    assert "Database artifact: db.dump" in result.output
    assert (
        "Snapshot warning: media-sync-manifest.json failed; raw diagnostics are "
        "withheld. Run the documented read-only checks for the diagnosis."
        in result.output
    )
    assert "private-provider-sentinel" not in result.output
    assert "nested-provider-sentinel" not in result.output


def test_capture_dump_only_json_prints_payload_and_fails() -> None:
    runner = CliRunner()
    context = _context()
    report = {
        "snapshot_id": "snap-123",
        "source_environment": "local",
        "status": "failed",
        "capture_outcome": "dump-only",
        "capture_failure": (
            "snapshot capture did not complete; raw diagnostics are withheld."
        ),
        "failure_note": "raw json provider sentinel",
        "children": {
            "database": {"status": "ready", "error": "nested-json-sentinel"},
        },
        "full_backup": {
            "status": "incomplete",
            "completeness": {
                "status": "incomplete",
                "issues": ["raw completeness filename sentinel"],
            },
            "provenance": {
                "status": "inconsistent",
                "issues": ["raw provenance exception sentinel"],
            },
        },
        "authoritative_dump": {
            "filename": "db.dump",
            "artifact_id": 43,
            "local_path": "/tmp/db.dump",
        },
    }

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._capture_snapshot_report",
            return_value=report,
        ),
    ):
        result = runner.invoke(
            dr,
            ["capture", "--route", "local-to-railway-develop", "--json"],
        )

    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["route"] == "local-to-railway-develop"
    assert payload["snapshot"]["capture_outcome"] == "dump-only"
    assert payload["snapshot"]["authoritative_dump"] == report["authoritative_dump"]
    assert payload["snapshot"]["failure_note"] == (
        "snapshot capture did not complete; raw diagnostics are withheld."
    )
    assert payload["snapshot"]["children"]["database"]["error"] == (
        "raw diagnostics are withheld."
    )
    assert payload["snapshot"]["full_backup"]["completeness"]["issues"] == [
        "raw diagnostics are withheld (1 issue(s))"
    ]
    assert payload["snapshot"]["full_backup"]["provenance"]["issues"] == [
        "raw diagnostics are withheld (1 issue(s))"
    ]
    assert "raw json provider sentinel" not in result.output
    assert "nested-json-sentinel" not in result.output
    assert "raw completeness filename sentinel" not in result.output
    assert "raw provenance exception sentinel" not in result.output


def test_capture_failed_outcome_reports_dump_path_and_exits_nonzero() -> None:
    runner = CliRunner()
    context = _context()
    report = {
        "snapshot_id": "snap-failed",
        "source_environment": "local",
        "status": "failed",
        "capture_outcome": "failed",
        "capture_failure": (
            "database dump catalog write failed; raw diagnostics are withheld. "
            "Run the documented read-only checks for the diagnosis."
        ),
        "authoritative_dump": {
            "filename": "db.dump",
            "local_path": "/tmp/db.dump",
            "status": "unrecorded",
        },
    }

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._capture_snapshot_report",
            return_value=report,
        ),
    ):
        result = runner.invoke(
            dr,
            ["capture", "--route", "local-to-railway-develop"],
        )

    assert result.exit_code == 1
    assert "Snapshot id: snap-failed" in result.output
    assert "Capture outcome: failed" in result.output
    assert "Database artifact: db.dump" in result.output
    assert "Local path: /tmp/db.dump" in result.output
    assert "database dump catalog write failed" in result.output


def test_capture_full_outcome_with_post_capture_failure_exits_nonzero() -> None:
    runner = CliRunner()
    context = _context()
    report = {
        "snapshot_id": "snap-ready",
        "source_environment": "local",
        "status": "ready",
        "capture_outcome": "full",
        "capture_failure": (
            "snapshot capture state persistence failed; raw diagnostics are "
            "withheld. Run the documented read-only checks for the diagnosis."
        ),
        "authoritative_dump": {
            "filename": "db.dump",
            "artifact_id": 45,
            "local_path": "/tmp/db.dump",
        },
    }

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._capture_snapshot_report",
            return_value=report,
        ),
    ):
        result = runner.invoke(
            dr,
            ["capture", "--route", "local-to-railway-develop"],
        )

    assert result.exit_code == 1
    assert "Snapshot status: ready" in result.output
    assert "Capture outcome: full" in result.output
    assert "Snapshot warning: snapshot capture state persistence failed" in (
        result.output
    )


def test_capture_malformed_failure_frame_with_full_outcome_exits_nonzero() -> None:
    runner = CliRunner()
    context = _context()
    frame = SAFE_DR_ERROR_MARKER + json.dumps(
        {
            "message": "safe failure message",
            "report": {
                "capture_outcome": "full",
                "snapshot_id": "snap-malformed",
            },
        }
    )
    completed = Mock(
        returncode=1,
        stdout="",
        stderr=f"CommandError: {frame}",
    )

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter.subprocess.run",
            return_value=completed,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._project_manager"
            ".get_backend_container_name",
            return_value="backend",
        ),
    ):
        result = runner.invoke(
            dr,
            ["capture", "--route", "local-to-railway-develop", "--json"],
        )

    assert result.exit_code == 1
    assert "raw diagnostics are withheld" in result.output
    assert "snap-malformed" not in result.output


def test_plan_records_verification_and_shows_manual_actions() -> None:
    runner = CliRunner()
    context = _context()
    snapshot_report = {
        "snapshot_id": "snap-123",
        "sidecar_payloads": {
            "release-metadata.json": {"git_sha": "abc123", "app_version": "0.82.0"},
            "env-var-manifest.json": {
                "status": "ready",
                "names": ["DEBUG", "DATABASE_URL"],
            },
            "promotion-verification.json": {"reports": []},
        },
    }
    env_plan = {
        "status": "manual_required",
        "portable_candidates": ["DEBUG"],
        "portable_existing": [],
        "portable_conflicts": [],
        "manual_requirements": [{"name": "DATABASE_URL", "reason": "provider-owned"}],
        "ignored_count": 0,
    }

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._build_database_plan",
            return_value={
                "status": "ready",
                "message": "Restore validation completed successfully (dry run).",
            },
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._run_media_sync",
            return_value={"status": "ready", "planned_count": 3},
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value=env_plan,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._record_verification"
        ) as mocked_record,
    ):
        result = runner.invoke(
            dr,
            [
                "plan",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
            ],
        )

    assert result.exit_code == 0
    assert "Plan status: manual_required" in result.output
    assert "Manual actions:" in result.output
    assert "DATABASE_URL" in result.output
    mocked_record.assert_called_once()
    assert mocked_record.call_args.kwargs["phase"] == "plan"


def test_plan_outputs_json_payload() -> None:
    runner = CliRunner()
    context = _context()

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value={
                "snapshot_id": "snap-123",
                "sidecar_payloads": {
                    "release-metadata.json": {
                        "git_sha": "abc123",
                        "app_version": "0.82.0",
                    },
                },
            },
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._build_database_plan",
            return_value={
                "status": "ready",
                "message": "Restore validation completed successfully (dry run).",
            },
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._run_media_sync",
            return_value={"status": "ready", "planned_count": 2},
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "status": "ready",
                "portable_candidates": ["DEBUG"],
                "portable_existing": [],
                "portable_conflicts": [],
                "manual_requirements": [],
                "ignored_count": 0,
            },
        ),
        patch("quickscale_cli.commands._dr_adapter._record_verification"),
    ):
        result = runner.invoke(
            dr,
            [
                "plan",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-target",
                "--json",
            ],
        )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["status"] == "ready"
    assert payload["snapshot_id"] == "snap-123"
    assert payload["release_metadata"]["git_sha"] == "abc123"


def test_execute_runs_selected_surfaces_and_records_report() -> None:
    runner = CliRunner()
    context = _context()
    snapshot_report = {"snapshot_id": "snap-123", "sidecar_payloads": {}}

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "portable_candidates": ["DEBUG"],
                "manual_requirements": [],
                "portable_conflicts": [],
            },
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._execute_portable_env_sync",
            return_value={"status": "completed", "copied": ["DEBUG"], "failed": []},
        ) as mocked_env,
        patch(
            "quickscale_cli.commands._dr_adapter._execute_database_restore",
            return_value={
                "status": "completed",
                "restore_message": "Restore executed.",
            },
        ) as mocked_db,
        patch(
            "quickscale_cli.commands._dr_adapter._run_media_sync",
            return_value={"status": "completed", "copied_count": 3},
        ) as mocked_media,
        patch(
            "quickscale_cli.commands._dr_adapter._record_verification"
        ) as mocked_record,
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
                "--env-vars",
                "--database",
                "--media",
            ],
        )

    assert result.exit_code == 0
    assert "Execution status: completed" in result.output
    mocked_env.assert_called_once()
    mocked_db.assert_called_once()
    mocked_media.assert_called_once_with(
        context,
        snapshot_id="snap-123",
        dry_run=False,
    )
    mocked_record.assert_called_once()
    assert mocked_record.call_args.kwargs["phase"] == "execute"


def test_execute_records_partial_result_when_surface_fails() -> None:
    runner = CliRunner()
    context = _context()
    snapshot_report = {"snapshot_id": "snap-123", "sidecar_payloads": {}}

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "portable_candidates": ["DEBUG"],
                "manual_requirements": [],
                "portable_conflicts": [],
            },
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._execute_portable_env_sync",
            return_value={"status": "completed", "copied": ["DEBUG"], "failed": []},
        ) as mocked_env,
        patch(
            "quickscale_cli.commands._dr_adapter._execute_database_restore",
            side_effect=click.ClickException("restore exploded"),
        ) as mocked_db,
        patch("quickscale_cli.commands._dr_adapter._run_media_sync") as mocked_media,
        patch(
            "quickscale_cli.commands._dr_adapter._record_verification"
        ) as mocked_record,
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
                "--env-vars",
                "--database",
                "--media",
            ],
        )

    assert result.exit_code == 1
    assert "Execution status: partial" in result.output
    mocked_env.assert_called_once()
    mocked_db.assert_called_once()
    mocked_media.assert_not_called()
    mocked_record.assert_called_once()
    payload = mocked_record.call_args.kwargs["payload"]
    assert payload["status"] == "partial"
    assert payload["env_vars"]["status"] == "completed"
    assert payload["database"] == {
        "status": "failed",
        "error": "restore exploded",
        "error_type": "ClickException",
    }
    assert payload["media"] == {
        "status": "incomplete",
        "reason": "not attempted because an earlier selected surface failed",
    }


def test_execute_check_failed_completed_database_fails_run_but_resume_skips_it() -> (
    None
):
    """A finalized database with a failed post-check fails the run, not the surface.

    The saved database surface stays ``completed`` (the do-not-rerun
    evidence), so resume skips the destructive replacement and runs
    only the remaining media surface; the initial run still exits
    nonzero and does not attempt media.
    """
    from quickscale_cli.commands import dr_commands as _dr_commands

    runner = CliRunner()
    context = _context()
    snapshot_report = {"snapshot_id": "snap-123", "sidecar_payloads": {}}
    database_result = {
        "status": "completed",
        "restore_message": "Restore executed.",
        "check_message": "Post-restore system check failed; see warnings.",
        "warnings": [
            {
                "code": "post_restore_check_failed",
                "message": "The restore completed and the database was replaced...",
                "details": None,
            }
        ],
    }

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "portable_candidates": ["DEBUG"],
                "manual_requirements": [],
                "portable_conflicts": [],
            },
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._execute_database_restore",
            return_value=database_result,
        ) as mocked_db,
        patch("quickscale_cli.commands._dr_adapter._run_media_sync") as mocked_media,
        patch(
            "quickscale_cli.commands._dr_adapter._record_verification"
        ) as mocked_record,
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
                "--database",
                "--media",
            ],
        )

    assert result.exit_code == 1
    mocked_db.assert_called_once()
    mocked_media.assert_not_called()
    payload = mocked_record.call_args.kwargs["payload"]
    assert payload["status"] == "partial"
    assert payload["database"]["status"] == "completed"
    assert payload["database"]["warnings"][0]["code"] == "post_restore_check_failed"
    assert payload["media"]["status"] == "incomplete"

    resume_payload: dict[str, object] = {
        "database": payload["database"],
        "media": payload["media"],
    }
    with patch.object(
        _dr_commands,
        "_execute_one_surface",
        return_value={"status": "completed", "copied_count": 1},
    ) as mocked_surface:
        failure = _dr_commands._execute_selected_surfaces(
            context,
            snapshot_id="snap-123",
            snapshot_report=snapshot_report,
            selected_surfaces=("database", "media"),
            latest_execute_record={"payload": payload},
            env_sync_plan={},
            resume=True,
            execute_payload=resume_payload,
            source_lost_confirmation=None,
        )

    assert failure is False
    mocked_surface.assert_called_once()
    assert mocked_surface.call_args.args[1] == "media"
    assert resume_payload["database"] == database_result
    assert resume_payload["media"] == {"status": "completed", "copied_count": 1}

    second_resume_payload: dict[str, object] = dict(resume_payload)
    with patch.object(_dr_commands, "_execute_one_surface") as mocked_again:
        second_failure = _dr_commands._execute_selected_surfaces(
            context,
            snapshot_id="snap-123",
            snapshot_report=snapshot_report,
            selected_surfaces=("database", "media"),
            latest_execute_record={"payload": resume_payload},
            env_sync_plan={},
            resume=True,
            execute_payload=second_resume_payload,
            source_lost_confirmation=None,
        )

    assert second_failure is False
    mocked_again.assert_not_called()
    assert second_resume_payload["database"] == database_result


def test_execute_json_failure_returns_nonzero_and_persists_the_printed_payload() -> (
    None
):
    runner = CliRunner()
    context = _context()
    snapshot_report = {"snapshot_id": "snap-123", "sidecar_payloads": {}}

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "portable_candidates": ["DEBUG"],
                "manual_requirements": [],
                "portable_conflicts": [],
            },
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._execute_portable_env_sync",
            return_value={"status": "completed", "copied": ["DEBUG"], "failed": []},
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._execute_database_restore",
            side_effect=click.ClickException("restore exploded"),
        ),
        patch("quickscale_cli.commands._dr_adapter._run_media_sync") as mocked_media,
        patch(
            "quickscale_cli.commands._dr_adapter._record_verification"
        ) as mocked_record,
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
                "--env-vars",
                "--database",
                "--media",
                "--json",
            ],
        )

    assert result.exit_code == 1
    printed_payload = json.loads(result.output)
    assert printed_payload == mocked_record.call_args.kwargs["payload"]
    assert printed_payload["status"] == "partial"
    assert printed_payload["database"] == {
        "status": "failed",
        "error": "restore exploded",
        "error_type": "ClickException",
    }
    assert printed_payload["media"] == {
        "status": "incomplete",
        "reason": "not attempted because an earlier selected surface failed",
    }
    mocked_media.assert_not_called()


def test_execute_partial_surface_result_returns_failure() -> None:
    runner = CliRunner()
    context = _context()
    snapshot_report = {"snapshot_id": "snap-123", "sidecar_payloads": {}}

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "portable_candidates": ["DEBUG"],
                "manual_requirements": [],
                "portable_conflicts": [],
            },
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._execute_portable_env_sync",
            return_value={
                "status": "partial",
                "copied": ["DEBUG"],
                "failed": ["BLOG_THEME"],
                "manual_requirements": [],
                "portable_conflicts": [],
            },
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._execute_database_restore",
            return_value={
                "status": "completed",
                "restore_message": "Restore executed.",
            },
        ) as mocked_db,
        patch(
            "quickscale_cli.commands._dr_adapter._record_verification"
        ) as mocked_record,
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
                "--env-vars",
                "--database",
            ],
        )

    assert result.exit_code == 1
    assert "Execution status: partial" in result.output
    payload = mocked_record.call_args.kwargs["payload"]
    assert payload["status"] == "partial"
    assert payload["env_vars"]["status"] == "partial"
    assert payload["database"]["status"] == "completed"
    assert payload["media"] == {"status": "skipped"}
    mocked_db.assert_called_once()


def test_execute_unavailable_env_surface_returns_failure() -> None:
    runner = CliRunner()
    context = _context()
    snapshot_report = {"snapshot_id": "snap-123", "sidecar_payloads": {}}

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "status": "unavailable",
                "reason": "env-var sidecar payload was not requested or could not be parsed",
                "portable_candidates": [],
                "portable_conflicts": [],
                "portable_existing": [],
                "manual_requirements": [],
                "ignored_count": 0,
            },
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._load_source_live_variables"
        ) as mocked_live,
        patch(
            "quickscale_cli.commands._dr_adapter._record_verification"
        ) as mocked_record,
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
                "--env-vars",
            ],
        )

    assert result.exit_code == 1
    assert "Execution status: partial" in result.output
    payload = mocked_record.call_args.kwargs["payload"]
    assert payload["status"] == "partial"
    assert payload["env_vars"]["status"] == "failed"
    assert (
        payload["env_vars"]["error"]
        == "env-var sidecar payload was not requested or could not be parsed"
    )
    mocked_live.assert_not_called()


def test_execute_empty_env_surface_remains_successful() -> None:
    runner = CliRunner()
    context = _context()
    snapshot_report = {"snapshot_id": "snap-123", "sidecar_payloads": {}}

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "status": "ready",
                "portable_candidates": [],
                "portable_conflicts": [],
                "portable_existing": [],
                "manual_requirements": [],
                "ignored_count": 0,
            },
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._load_source_live_variables",
            return_value={},
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._record_verification"
        ) as mocked_record,
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
                "--env-vars",
            ],
        )

    assert result.exit_code == 0
    payload = mocked_record.call_args.kwargs["payload"]
    assert payload["status"] == "completed"
    assert payload["env_vars"]["status"] == "skipped"


def test_execute_resume_preserves_a_completed_surface_after_an_earlier_failure() -> (
    None
):
    runner = CliRunner()
    context = _context()
    snapshot_report = {
        "snapshot_id": "snap-123",
        "sidecar_payloads": {
            "promotion-verification.json": {
                "reports": [
                    {
                        "route": "local-to-railway-develop",
                        "phase": "execute",
                        "status": "partial",
                        "recorded_at": "2026-04-06T12:30:00+00:00",
                        "payload": {
                            "env_vars": {
                                "status": "partial",
                                "copied": [],
                                "failed": ["DEBUG"],
                                "manual_requirements": [],
                                "portable_conflicts": [],
                            },
                            "database": {
                                "status": "completed",
                                "restore_message": "Restore executed.",
                            },
                            "media": {"status": "completed", "copied_count": 3},
                        },
                    }
                ]
            }
        },
    }

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "portable_candidates": ["DEBUG"],
                "manual_requirements": [],
                "portable_conflicts": [],
            },
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._execute_portable_env_sync",
            side_effect=click.ClickException("env exploded"),
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._execute_database_restore"
        ) as mocked_db,
        patch("quickscale_cli.commands._dr_adapter._run_media_sync") as mocked_media,
        patch(
            "quickscale_cli.commands._dr_adapter._record_verification"
        ) as mocked_record,
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
                "--resume",
                "--env-vars",
                "--database",
            ],
        )

    assert result.exit_code == 1
    payload = mocked_record.call_args.kwargs["payload"]
    assert payload["env_vars"]["status"] == "failed"
    assert payload["database"] == {
        "status": "completed",
        "restore_message": "Restore executed.",
    }
    assert payload["media"] == {"status": "completed", "copied_count": 3}
    mocked_db.assert_not_called()
    mocked_media.assert_not_called()
    assert _dr_report._resolve_execute_surface_selection(
        latest_execute_record={"payload": payload},
        database=False,
        media=False,
        env_vars=False,
        resume=True,
    ) == ("env_vars",)


def test_execute_receipt_failure_returns_failure() -> None:
    runner = CliRunner()
    context = _context()
    snapshot_report = {"snapshot_id": "snap-123", "sidecar_payloads": {}}

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "portable_candidates": [],
                "manual_requirements": [],
                "portable_conflicts": [],
            },
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._execute_database_restore",
            return_value={
                "status": "completed",
                "restore_message": "Restore executed.",
            },
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._record_verification",
            side_effect=click.ClickException("receipt unavailable"),
        ),
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
                "--database",
            ],
        )

    assert result.exit_code == 1
    assert "receipt unavailable" in result.output


def test_execute_resume_skips_completed_surfaces_and_retries_remaining() -> None:
    runner = CliRunner()
    context = _context()
    snapshot_report = {
        "snapshot_id": "snap-123",
        "sidecar_payloads": {
            "promotion-verification.json": {
                "reports": [
                    {
                        "route": "local-to-railway-develop",
                        "phase": "execute",
                        "status": "partial",
                        "recorded_at": "2026-04-06T12:30:00+00:00",
                        "payload": {
                            "env_vars": {"status": "completed", "copied": ["DEBUG"]},
                            "database": {
                                "status": "failed",
                                "error": "restore exploded",
                            },
                            "media": {
                                "status": "incomplete",
                                "reason": "not attempted because an earlier selected surface failed",
                            },
                        },
                    }
                ]
            }
        },
    }

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "portable_candidates": ["DEBUG"],
                "manual_requirements": [],
                "portable_conflicts": [],
            },
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._execute_portable_env_sync"
        ) as mocked_env,
        patch(
            "quickscale_cli.commands._dr_adapter._execute_database_restore",
            return_value={
                "status": "completed",
                "restore_message": "Restore executed.",
            },
        ) as mocked_db,
        patch(
            "quickscale_cli.commands._dr_adapter._run_media_sync",
            return_value={"status": "completed", "copied_count": 3},
        ) as mocked_media,
        patch(
            "quickscale_cli.commands._dr_adapter._record_verification"
        ) as mocked_record,
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
                "--resume",
                "--env-vars",
                "--database",
                "--media",
            ],
        )

    assert result.exit_code == 0
    assert "Execution status: completed" in result.output
    mocked_env.assert_not_called()
    mocked_db.assert_called_once()
    mocked_media.assert_called_once_with(
        context,
        snapshot_id="snap-123",
        dry_run=False,
    )
    mocked_record.assert_called_once()
    payload = mocked_record.call_args.kwargs["payload"]
    assert payload["status"] == "completed"
    assert payload["env_vars"] == {"status": "completed", "copied": ["DEBUG"]}
    assert payload["database"]["status"] == "completed"
    assert payload["media"]["status"] == "completed"


def test_execute_bare_resume_preserves_completed_surfaces_from_prior_partial_execute() -> (
    None
):
    runner = CliRunner()
    context = _context()
    snapshot_report = {
        "snapshot_id": "snap-123",
        "sidecar_payloads": {
            "promotion-verification.json": {
                "reports": [
                    {
                        "route": "local-to-railway-develop",
                        "phase": "execute",
                        "status": "partial",
                        "recorded_at": "2026-04-06T12:30:00+00:00",
                        "payload": {
                            "env_vars": {
                                "status": "completed",
                                "copied": ["DEBUG"],
                                "failed": [],
                            },
                            "database": {
                                "status": "failed",
                                "error": "restore exploded",
                            },
                            "media": {
                                "status": "incomplete",
                                "reason": "not attempted because an earlier selected surface failed",
                            },
                        },
                    }
                ]
            }
        },
    }

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "portable_candidates": ["DEBUG"],
                "manual_requirements": [],
                "portable_conflicts": [],
            },
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._execute_portable_env_sync"
        ) as mocked_env,
        patch(
            "quickscale_cli.commands._dr_adapter._execute_database_restore",
            return_value={
                "status": "completed",
                "restore_message": "Restore executed.",
            },
        ) as mocked_db,
        patch(
            "quickscale_cli.commands._dr_adapter._run_media_sync",
            return_value={"status": "completed", "copied_count": 3},
        ) as mocked_media,
        patch(
            "quickscale_cli.commands._dr_adapter._record_verification"
        ) as mocked_record,
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
                "--resume",
            ],
        )

    assert result.exit_code == 0
    assert "Execution status: completed" in result.output
    mocked_env.assert_not_called()
    mocked_db.assert_called_once()
    mocked_media.assert_called_once_with(
        context,
        snapshot_id="snap-123",
        dry_run=False,
    )
    mocked_record.assert_called_once()
    payload = mocked_record.call_args.kwargs["payload"]
    assert payload["status"] == "completed"
    assert payload["env_vars"] == {
        "status": "completed",
        "copied": ["DEBUG"],
        "failed": [],
    }
    assert payload["database"]["status"] == "completed"
    assert payload["media"]["status"] == "completed"


def test_execute_resume_subset_retry_preserves_omitted_open_surfaces() -> None:
    runner = CliRunner()
    context = _context()
    snapshot_report = {
        "snapshot_id": "snap-123",
        "sidecar_payloads": {
            "promotion-verification.json": {
                "reports": [
                    {
                        "route": "local-to-railway-develop",
                        "phase": "execute",
                        "status": "partial",
                        "recorded_at": "2026-04-06T12:30:00+00:00",
                        "payload": {
                            "env_vars": {
                                "status": "manual_required",
                                "copied": [],
                                "failed": [],
                                "manual_requirements": [{"name": "DATABASE_URL"}],
                                "portable_conflicts": [],
                            },
                            "database": {
                                "status": "failed",
                                "error": "restore exploded",
                            },
                            "media": {
                                "status": "incomplete",
                                "reason": "not attempted because an earlier selected surface failed",
                            },
                        },
                    }
                ]
            }
        },
    }

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "portable_candidates": [],
                "manual_requirements": [{"name": "DATABASE_URL"}],
                "portable_conflicts": [],
            },
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._execute_portable_env_sync"
        ) as mocked_env,
        patch(
            "quickscale_cli.commands._dr_adapter._execute_database_restore",
            return_value={
                "status": "completed",
                "restore_message": "Restore executed.",
            },
        ) as mocked_db,
        patch("quickscale_cli.commands._dr_adapter._run_media_sync") as mocked_media,
        patch(
            "quickscale_cli.commands._dr_adapter._record_verification"
        ) as mocked_record,
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
                "--resume",
                "--database",
            ],
        )

    assert result.exit_code == 0
    assert "Execution status: partial" in result.output
    mocked_env.assert_not_called()
    mocked_db.assert_called_once()
    mocked_media.assert_not_called()
    mocked_record.assert_called_once()
    payload = mocked_record.call_args.kwargs["payload"]
    assert payload["status"] == "partial"
    assert payload["env_vars"] == {
        "status": "manual_required",
        "copied": [],
        "failed": [],
        "manual_requirements": [{"name": "DATABASE_URL"}],
        "portable_conflicts": [],
    }
    assert payload["database"]["status"] == "completed"
    assert payload["media"] == {
        "status": "incomplete",
        "reason": "not attempted because an earlier selected surface failed",
    }


def test_execute_forwards_the_source_lost_acknowledgement() -> None:
    runner = CliRunner()
    context = _context()
    snapshot_report = {"snapshot_id": "snap-123", "sidecar_payloads": {}}

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "portable_candidates": [],
                "manual_requirements": [],
                "portable_conflicts": [],
            },
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._execute_database_restore",
            return_value={"status": "completed"},
        ) as mocked_db,
        patch("quickscale_cli.commands._dr_adapter._record_verification"),
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
                "--database",
                "--source-lost",
                "production_db",
            ],
        )

    assert result.exit_code == 0
    mocked_db.assert_called_once_with(
        context,
        snapshot_report,
        source_lost_confirmation="production_db",
    )


def test_execute_source_lost_requires_the_database_surface() -> None:
    runner = CliRunner()
    context = _context()

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value={"snapshot_id": "snap-123", "sidecar_payloads": {}},
        ),
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-develop",
                "--media",
                "--source-lost",
                "production_db",
            ],
        )

    assert result.exit_code == 1
    assert "--source-lost requires the --database surface" in result.output


def test_execute_requires_at_least_one_selected_surface() -> None:
    runner = CliRunner()

    result = runner.invoke(
        dr,
        [
            "execute",
            "--route",
            "local-to-railway-develop",
            "--snapshot-id",
            "snap-123",
            "--target-service",
            "myapp-target",
        ],
    )

    assert result.exit_code == 1
    assert "Choose at least one operational surface" in result.output


def test_execute_outputs_json_partial_payload_and_records_rollback_pin() -> None:
    runner = CliRunner()
    context = _context()

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value={"snapshot_id": "snap-123", "sidecar_payloads": {}},
        ),
        patch(
            "quickscale_cli.commands._dr_env_sync._build_env_sync_plan",
            return_value={
                "portable_candidates": [],
                "manual_requirements": [{"name": "DATABASE_URL"}],
                "portable_conflicts": [],
            },
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._set_rollback_pin",
            return_value={
                "rollback_pin": {
                    "active": True,
                    "expires_at": "2026-04-06T18:00:00+00:00",
                    "reason": "pre-production cutover",
                }
            },
        ) as mocked_pin,
        patch(
            "quickscale_cli.commands._dr_env_sync._execute_portable_env_sync",
            return_value={
                "status": "manual_required",
                "copied": [],
                "failed": [],
                "manual_requirements": [{"name": "DATABASE_URL"}],
                "portable_conflicts": [],
            },
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._record_verification"
        ) as mocked_record,
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--target-service",
                "myapp-target",
                "--env-vars",
                "--rollback-pin-hours",
                "6",
                "--rollback-pin-reason",
                "pre-production cutover",
                "--json",
            ],
        )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["status"] == "partial"
    assert payload["rollback_pin"]["reason"] == "pre-production cutover"
    mocked_pin.assert_called_once()
    assert mocked_record.call_args.kwargs["status"] == "partial"


def test_execute_requires_rollback_pin_for_production_routes() -> None:
    runner = CliRunner()
    production_context = replace(
        _context(route="railway-develop-to-railway-production"),
        target_service="myapp-production",
    )

    with patch(
        "quickscale_cli.commands._dr_context._build_context",
        return_value=production_context,
    ):
        result = runner.invoke(
            dr,
            [
                "execute",
                "--route",
                "railway-develop-to-railway-production",
                "--snapshot-id",
                "snap-123",
                "--source-service",
                "myapp-develop",
                "--target-service",
                "myapp-production",
                "--database",
            ],
        )

    assert result.exit_code == 1
    assert "require --rollback-pin-hours and --rollback-pin-reason" in result.output


def test_report_outputs_json_route_report() -> None:
    runner = CliRunner()
    context = _context()

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value={
                "snapshot_id": "snap-123",
                "status": "ready",
                "source_environment": "local",
                "sidecar_payloads": {"promotion-verification.json": {"reports": []}},
            },
        ),
    ):
        result = runner.invoke(
            dr,
            [
                "report",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
                "--json",
            ],
        )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["route"] == "local-to-railway-develop"
    assert payload["latest_records"] == {}


def test_report_formats_latest_plan_and_execute_records() -> None:
    runner = CliRunner()
    context = _context()
    snapshot_report = {
        "snapshot_id": "snap-123",
        "status": "ready",
        "sidecar_payloads": {
            "promotion-verification.json": {
                "reports": [
                    {
                        "route": "local-to-railway-develop",
                        "phase": "plan",
                        "status": "manual_required",
                    },
                    {
                        "route": "local-to-railway-develop",
                        "phase": "execute",
                        "status": "completed",
                    },
                ]
            }
        },
    }

    with (
        patch(
            "quickscale_cli.commands._dr_context._build_context",
            return_value=context,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._fetch_snapshot_report",
            return_value=snapshot_report,
        ),
    ):
        result = runner.invoke(
            dr,
            [
                "report",
                "--route",
                "local-to-railway-develop",
                "--snapshot-id",
                "snap-123",
            ],
        )

    assert result.exit_code == 0
    assert "Plan status: manual_required" in result.output
    assert "Execute status: completed" in result.output


def test_resolve_project_identity_wraps_value_error() -> None:
    with patch(
        "quickscale_core.utils.project_identity.resolve_project_identity",
        side_effect=ValueError("missing quickscale.yml"),
    ):
        with pytest.raises(click.ClickException, match="missing quickscale.yml"):
            _dr_context._resolve_project_identity()


def test_fetch_railway_runtime_variables_raises_when_lookup_fails() -> None:
    with patch(
        "quickscale_cli.utils._railway_project.get_railway_variables",
        return_value=None,
    ):
        with pytest.raises(
            click.ClickException,
            match=r"Unable to load Railway variables for the target service 'myapp-production \(production\)'",
        ):
            _dr_context._fetch_railway_runtime_variables(
                service="myapp-production",
                railway_environment="production",
                role="target",
            )


def test_build_context_fetches_source_and_target_runtime_variables_for_railway_route() -> (
    None
):
    with (
        patch("quickscale_cli.commands._dr_context._validate_project_and_docker"),
        patch(
            "quickscale_cli.commands._dr_context._resolve_project_identity",
            return_value=ProjectIdentity(slug="myapp", package="myapp"),
        ),
        patch(
            "quickscale_cli.commands._dr_context._fetch_railway_runtime_variables",
            side_effect=[{"DEBUG": "false"}, {"DEBUG": "true"}],
        ) as mocked_fetch,
    ):
        context = _dr_context._build_context(
            "railway-develop-to-railway-production",
            source_service="myapp-develop",
            target_service="myapp-production",
            source_railway_environment="develop",
            target_railway_environment="production",
            include_target=True,
        )

    assert context.source_service == "myapp-develop"
    assert context.target_service == "myapp-production"
    assert context.source_runtime_variables == {"DEBUG": "false"}
    assert context.target_runtime_variables == {"DEBUG": "true"}
    assert mocked_fetch.call_args_list == [
        call(
            service="myapp-develop",
            railway_environment="develop",
            role="source",
        ),
        call(
            service="myapp-production",
            railway_environment="production",
            role="target",
        ),
    ]


def test_manage_wrappers_forward_expected_arguments() -> None:
    context = _context()

    with patch.object(
        _dr_adapter,
        "_call_adapter",
        return_value={"status": "ready"},
    ) as mocked_adapter:
        snapshot_report = _dr_adapter._fetch_snapshot_report(
            context,
            snapshot_id="snap-123",
            sidecar_payloads=(
                "promotion-verification.json",
                "release-metadata.json",
            ),
        )
        capture_report = _dr_adapter._capture_snapshot_report(context)
        verification_report = _dr_adapter._record_verification(
            context,
            snapshot_id="snap-123",
            phase="plan",
            status="ready",
            payload={"database": {"status": "ready"}},
        )
        pin_report = _dr_adapter._set_rollback_pin(
            context,
            snapshot_id="snap-123",
            hours=6,
            reason="release window",
        )

    assert snapshot_report == {"status": "ready"}
    assert capture_report == {"status": "ready"}
    assert verification_report == {"status": "ready"}
    assert pin_report == {"status": "ready"}
    assert mocked_adapter.call_args_list[0] == call(
        "fetch_snapshot_report",
        snapshot_id="snap-123",
        sidecar_payloads=[
            "promotion-verification.json",
            "release-metadata.json",
        ],
    )
    assert mocked_adapter.call_args_list[1] == call(
        "capture_snapshot",
        trigger="manual",
        resume_snapshot_id=None,
    )
    assert mocked_adapter.call_args_list[2] == call(
        "record_verification",
        snapshot_id="snap-123",
        route="local-to-railway-develop",
        phase="plan",
        status="ready",
        payload={"database": {"status": "ready"}},
    )
    assert mocked_adapter.call_args_list[3] == call(
        "set_rollback_pin",
        snapshot_id="snap-123",
        hours=6,
        reason="release window",
    )

    with patch.object(
        _dr_adapter,
        "_call_adapter",
        return_value={"status": "ready"},
    ) as mocked_adapter:
        result = _dr_adapter._run_media_sync(
            replace(context, target_runtime_variables={"MEDIA_ROOT": "/tmp/media"}),
            snapshot_id="snap-123",
            dry_run=True,
        )

    assert result == {"status": "ready"}
    mocked_adapter.assert_called_once_with(
        "sync_media",
        snapshot_id="snap-123",
        dry_run=True,
        target_runtime_settings={
            "MEDIA_ROOT": "/tmp/media",
            "ROUTE_KIND": "railway",
        },
    )


def test_build_database_plan_validates_restore_metadata_and_returns_restore_payload() -> (
    None
):
    context = _context()
    snapshot_report = {
        "snapshot_id": "snap-123",
        "confirmation_value": "db.dump",
        "authoritative_dump": {
            "local_path": "/tmp/db.dump",
            "restore_scope": "local_only",
            "restore_scope_label": "Local only",
        },
    }

    with patch.object(
        _dr_adapter,
        "_call_adapter",
        return_value={
            "status": "ready",
            "message": "Restore validation completed successfully (dry run).",
            "restore_file": "/tmp/db.dump",
            "confirmation_value": "db.dump",
            "restore_scope": "local_only",
            "restore_scope_label": "Local only",
        },
    ) as mocked_adapter:
        plan = _dr_adapter._build_database_plan(context, snapshot_report)

    assert plan == {
        "status": "ready",
        "message": "Restore validation completed successfully (dry run).",
        "restore_file": "/tmp/db.dump",
        "confirmation_value": "db.dump",
        "restore_scope": "local_only",
        "restore_scope_label": "Local only",
    }
    mocked_adapter.assert_called_once_with(
        "build_database_plan",
        snapshot_report=snapshot_report,
    )

    with patch.object(
        _dr_adapter,
        "_call_adapter",
        side_effect=click.ClickException(
            "Snapshot 'snap-123' is missing its authoritative restore file metadata."
        ),
    ):
        with pytest.raises(
            click.ClickException,
            match="missing its authoritative restore file metadata",
        ):
            _dr_adapter._build_database_plan(
                context,
                {
                    "snapshot_id": "snap-123",
                    "confirmation_value": "",
                    "authoritative_dump": {},
                },
            )


def test_load_source_live_variables_and_classify_env_var_cover_expected_cases() -> None:
    local_context = _context()

    with (
        patch(
            "quickscale_cli.utils.project_manager.get_backend_container_name",
            return_value="backend",
        ),
        patch(
            "subprocess.run",
            return_value=SimpleNamespace(
                returncode=0,
                stdout="DEBUG=true\nINVALID\nBLOG_THEME=midnight\nDATABASE_URL=postgres://db\n",
                stderr="",
            ),
        ),
    ):
        assert _dr_adapter._load_source_live_variables(local_context) == {
            "DEBUG": "true",
            "BLOG_THEME": "midnight",
            "DATABASE_URL": "postgres://db",
        }

    railway_context = replace(
        _context(route="railway-develop-to-railway-production"),
        source_runtime_variables={"DEBUG": "false"},
    )
    assert _dr_adapter._load_source_live_variables(railway_context) == {
        "DEBUG": "false"
    }
    assert _dr_env_sync._classify_env_var("") == ("ignored", "blank name")
    assert _dr_env_sync._classify_env_var("HOME") == (
        "ignored",
        "shell/runtime noise",
    )
    assert _dr_env_sync._classify_env_var("POETRY_CACHE_DIR") == (
        "ignored",
        "shell/runtime noise",
    )
    assert _dr_env_sync._classify_env_var("DATABASE_URL") == (
        "manual",
        "provider-owned or target-owned variable",
    )
    assert _dr_env_sync._classify_env_var("AWS_ACCESS_KEY_ID") == (
        "manual",
        "provider-owned or target-owned variable",
    )
    assert _dr_env_sync._classify_env_var("PUBLIC_BASE_URL") == (
        "manual",
        "sensitive or environment-specific variable",
    )
    assert _dr_env_sync._classify_env_var("DEBUG") == (
        "portable",
        "portable variable",
    )
    assert _dr_env_sync._classify_env_var("BLOG_THEME") == (
        "portable",
        "portable variable",
    )
    assert _dr_env_sync._classify_env_var("UNLISTED_VAR") == (
        "manual",
        "outside the conservative portable allowlist",
    )


def test_build_env_sync_plan_handles_unavailable_and_manual_required_states() -> None:
    context = _context()

    unavailable = _dr_env_sync._build_env_sync_plan(context, {"sidecar_payloads": {}})
    not_ready = _dr_env_sync._build_env_sync_plan(
        context,
        {
            "sidecar_payloads": {
                "env-var-manifest.json": {
                    "status": "failed",
                    "reason": "capture failed",
                }
            }
        },
    )

    with patch.object(
        _dr_adapter,
        "_load_source_live_variables",
        return_value={
            "DEBUG": "true",
            "BLOG_THEME": "midnight",
            "FORMS_SITE_NAME": "MyApp",
            "DATABASE_URL": "postgres://source",
        },
    ):
        env_sync_plan = _dr_env_sync._build_env_sync_plan(
            replace(
                context,
                target_runtime_variables={
                    "BLOG_THEME": "sunrise",
                    "FORMS_SITE_NAME": "MyApp",
                },
            ),
            {
                "sidecar_payloads": {
                    "env-var-manifest.json": {
                        "status": "ready",
                        "names": [
                            "HOME",
                            "DEBUG",
                            "BLOG_THEME",
                            "FORMS_SITE_NAME",
                            "DATABASE_URL",
                        ],
                    }
                }
            },
        )

    assert unavailable["status"] == "unavailable"
    assert unavailable["reason"] == (
        "env-var sidecar payload was not requested or could not be parsed"
    )
    assert not_ready["status"] == "unavailable"
    assert not_ready["reason"] == "capture failed"
    assert env_sync_plan == {
        "status": "manual_required",
        "portable_candidates": ["DEBUG"],
        "portable_existing": ["FORMS_SITE_NAME"],
        "portable_conflicts": [
            {
                "name": "BLOG_THEME",
                "reason": "target already defines a different value",
            }
        ],
        "manual_requirements": [
            {
                "name": "DATABASE_URL",
                "reason": "provider-owned or target-owned variable",
                "target_has_value": False,
            }
        ],
        "ignored_count": 1,
    }


def test_build_env_sync_plan_keeps_destructive_restore_gate_manual_only() -> None:
    context = _context()

    with patch.object(
        _dr_adapter,
        "_load_source_live_variables",
        return_value={"QS_BACKUPS_ALLOW_RESTORE": "true"},
    ):
        env_sync_plan = _dr_env_sync._build_env_sync_plan(
            context,
            {
                "sidecar_payloads": {
                    "env-var-manifest.json": {
                        "status": "ready",
                        "names": ["QS_BACKUPS_ALLOW_RESTORE"],
                    }
                }
            },
        )

    assert env_sync_plan == {
        "status": "manual_required",
        "portable_candidates": [],
        "portable_existing": [],
        "portable_conflicts": [],
        "manual_requirements": [
            {
                "name": "QS_BACKUPS_ALLOW_RESTORE",
                "reason": "destructive restore gate must be set manually",
                "target_has_value": False,
            }
        ],
        "ignored_count": 0,
    }


def test_build_plan_payload_and_execute_portable_env_sync_cover_manual_and_partial_outcomes() -> (
    None
):
    context = _context()
    plan_payload = _dr_report._build_plan_payload(
        context,
        {
            "snapshot_id": "snap-123",
            "sidecar_payloads": {
                "release-metadata.json": {
                    "app_version": "0.82.0",
                    "git_sha": "abc123",
                    "module_versions": {"backups": "0.77.0"},
                }
            },
        },
        database_plan={"status": "ready"},
        media_plan={"status": "ready"},
        env_sync_plan={
            "status": "manual_required",
            "portable_candidates": [],
            "portable_existing": [],
            "portable_conflicts": [{"name": "BLOG_THEME"}],
            "manual_requirements": [{"name": "DATABASE_URL"}],
            "ignored_count": 0,
        },
    )

    with patch.object(
        _dr_adapter,
        "_load_source_live_variables",
        return_value={},
    ):
        skipped_result = _dr_env_sync._execute_portable_env_sync(
            context,
            {
                "portable_candidates": [],
                "manual_requirements": [{"name": "DATABASE_URL"}],
                "portable_conflicts": [],
            },
        )

    with (
        patch.object(
            _dr_adapter,
            "_load_source_live_variables",
            return_value={"DEBUG": "true", "BLOG_THEME": "midnight"},
        ),
        patch.object(
            _railway_cli,
            "set_railway_variables_batch",
            return_value=(False, ["BLOG_THEME"]),
        ) as mocked_set,
    ):
        partial_result = _dr_env_sync._execute_portable_env_sync(
            context,
            {
                "portable_candidates": ["DEBUG", "BLOG_THEME"],
                "manual_requirements": [],
                "portable_conflicts": [],
            },
        )

    assert plan_payload["status"] == "manual_required"
    assert plan_payload["manual_actions"] == ["BLOG_THEME", "DATABASE_URL"]
    assert plan_payload["release_metadata"]["module_versions"] == {"backups": "0.77.0"}
    assert skipped_result == {
        "status": "manual_required",
        "copied": [],
        "failed": [],
        "manual_requirements": [{"name": "DATABASE_URL"}],
        "portable_conflicts": [],
    }
    assert partial_result == {
        "status": "partial",
        "copied": ["DEBUG"],
        "failed": ["BLOG_THEME"],
        "manual_requirements": [],
        "portable_conflicts": [],
    }
    mocked_set.assert_called_once_with(
        {"DEBUG": "true", "BLOG_THEME": "midnight"},
        service="myapp-target",
        environment=None,
    )


def test_execute_database_restore_runs_production_flow_and_missing_metadata_raises() -> (
    None
):
    production_context = replace(
        _context(route="railway-develop-to-railway-production"),
        target_service="myapp-production",
    )
    snapshot_report = {
        "snapshot_id": "snap-123",
        "confirmation_value": "db.dump",
        "authoritative_dump": {"local_path": "/tmp/db.dump"},
    }

    with patch.object(
        _dr_adapter,
        "_call_adapter",
        return_value={
            "status": "completed",
            "restore_message": "restore complete",
            "migrate_message": "migrate complete",
            "check_message": "check complete",
            "confirmation_value": "db.dump",
            "restore_file": "/tmp/db.dump",
        },
    ) as mocked_adapter:
        restore_result = _dr_adapter._execute_database_restore(
            production_context,
            snapshot_report,
        )

    assert restore_result == {
        "status": "completed",
        "restore_message": "restore complete",
        "migrate_message": "migrate complete",
        "check_message": "check complete",
        "confirmation_value": "db.dump",
        "restore_file": "/tmp/db.dump",
    }
    mocked_adapter.assert_called_once_with(
        "execute_database_restore",
        snapshot_report=snapshot_report,
        allow_production=True,
        source_lost_confirmation=None,
    )

    with patch.object(
        _dr_adapter,
        "_call_adapter",
        side_effect=click.ClickException(
            "Snapshot 'snap-123' is missing its authoritative restore file metadata."
        ),
    ):
        with pytest.raises(
            click.ClickException,
            match="missing its authoritative restore file metadata",
        ):
            _dr_adapter._execute_database_restore(
                production_context,
                {
                    "snapshot_id": "snap-123",
                    "confirmation_value": "",
                    "authoritative_dump": {},
                },
            )


def test_build_route_report_and_echo_helpers_render_optional_fields(
    capsys: pytest.CaptureFixture[str],
) -> None:
    context = replace(
        _context(route="railway-develop-to-railway-production"),
        source_service="myapp-develop",
    )
    route_report = _dr_report._build_route_report(
        {
            "snapshot_id": "snap-123",
            "status": "ready",
            "source_environment": "local",
            "sidecar_payloads": {
                "promotion-verification.json": {
                    "reports": [
                        {
                            "route": "local-to-railway-develop",
                            "phase": "plan",
                            "status": "manual_required",
                        },
                        {
                            "route": "other-route",
                            "phase": "plan",
                            "status": "ignored",
                        },
                        {
                            "route": "local-to-railway-develop",
                            "phase": "execute",
                            "status": "completed",
                        },
                        {
                            "route": "local-to-railway-develop",
                            "phase": "",
                            "status": "ignored",
                        },
                    ]
                }
            },
        },
        route="local-to-railway-develop",
    )

    _dr_output._echo_capture_summary(
        context,
        {
            "snapshot_id": "snap-123",
            "source_environment": "railway-develop",
            "status": "ready",
            "capture_outcome": "full",
            "authoritative_dump": {"filename": "db.dump"},
        },
    )
    _dr_output._echo_plan_summary(
        {
            "route": "local-to-railway-develop",
            "snapshot_id": "snap-123",
            "status": "ready",
            "database": {
                "status": "ready",
                "warnings": [
                    {
                        "code": "media_not_captured",
                        "message": "database only",
                    }
                ],
            },
            "media": {"status": "ready"},
            "env_vars": {"status": "ready"},
        }
    )
    _dr_output._echo_execute_summary(
        {
            "route": "local-to-railway-develop",
            "snapshot_id": "snap-123",
            "status": "partial",
            "rollback_pin": {"expires_at": "2026-04-06T18:00:00+00:00"},
            "env_vars": {"status": "manual_required"},
            "database": {
                "status": "skipped",
                "warnings": [
                    {
                        "code": "media_not_captured",
                        "message": "database only",
                    }
                ],
            },
            "media": {"status": "completed"},
        }
    )
    _dr_output._echo_report_summary(
        {
            "route": "local-to-railway-develop",
            "snapshot_id": "snap-123",
            "snapshot_status": "ready",
            "latest_records": {},
        }
    )

    captured = capsys.readouterr().out

    assert "Warning [media_not_captured]: database only" in captured
    assert route_report["verification_records"] == [
        {
            "route": "local-to-railway-develop",
            "phase": "plan",
            "status": "manual_required",
        },
        {
            "route": "local-to-railway-develop",
            "phase": "execute",
            "status": "completed",
        },
        {
            "route": "local-to-railway-develop",
            "phase": "",
            "status": "ignored",
        },
    ]
    assert route_report["latest_records"] == {
        "plan": {
            "route": "local-to-railway-develop",
            "phase": "plan",
            "status": "manual_required",
        },
        "execute": {
            "route": "local-to-railway-develop",
            "phase": "execute",
            "status": "completed",
        },
    }
    assert "Source service: myapp-develop" in captured
    assert "Capture outcome: full" in captured
    assert "Rollback pin expires at: 2026-04-06T18:00:00+00:00" in captured
    assert "No plan or execute records are stored for this route yet." in captured


def test_fetch_railway_runtime_variables_format_drift_converts_to_click_exception() -> (
    None
):
    """Test that ValueError from get_railway_variables becomes ClickException."""
    with patch(
        "quickscale_cli.utils._railway_project.get_railway_variables",
        side_effect=ValueError(
            "Railway CLI returned success but output format is unrecognized"
        ),
    ):
        with pytest.raises(
            click.ClickException,
            match="Railway CLI output format error for target service 'myapp-production'",
        ):
            _dr_context._fetch_railway_runtime_variables(
                service="myapp-production",
                railway_environment=None,
                role="target",
            )


def test_call_adapter_pipes_json_via_stdin_not_argv() -> None:
    """_call_adapter pipes JSON via stdin, not --args-json on argv.

    Regression: the docker exec command must NOT contain --args-json,
    and the JSON payload must be passed as ``input`` to subprocess.run.
    """
    with (
        patch(
            "quickscale_cli.utils.project_manager.get_backend_container_name",
            return_value="backend",
        ),
        patch(
            "subprocess.run",
        ) as mock_run,
    ):
        mock_run.return_value = Mock(
            returncode=0,
            stdout='{"status": "ok"}',
        )

        result = _dr_adapter._call_adapter(
            "test_func",
            secret_key="super-secret-value",
            db_url="postgres://user:pass@host/db",
        )

    assert result == {"status": "ok"}
    mock_run.assert_called_once()
    call_args, call_kwargs = mock_run.call_args

    # The command list must NOT contain --args-json
    cmd = call_args[0]
    assert "--args-json" not in cmd, (
        f"JSON payload must not appear on argv, but found --args-json in: {cmd}"
    )

    # docker exec must include -i for stdin forwarding
    assert "-i" in cmd, "docker exec must include -i for stdin transport"

    # The JSON payload must be passed via input kwarg
    assert "input" in call_kwargs, "JSON payload must be passed via stdin (input kwarg)"
    payload = json.loads(call_kwargs["input"])
    assert payload["secret_key"] == "super-secret-value"
    assert payload["db_url"] == "postgres://user:pass@host/db"


def test_call_adapter_withholds_database_urls_from_unclassified_failure_output() -> (
    None
):
    """An unclassified failing adapter output is withheld whole."""
    with (
        patch(
            "quickscale_cli.utils.project_manager.get_backend_container_name",
            return_value="backend",
        ),
        patch("subprocess.run") as mock_run,
    ):
        mock_run.return_value = Mock(
            returncode=1,
            stdout="",
            stderr=(
                "CommandError: DR adapter 'capture_snapshot' failed: "
                "QS_BACKUPS_DB_URL is not a valid PostgreSQL connection URL: "
                "postgresql://backup:s3cr3t-cli@db/app"
            ),
        )

        with pytest.raises(click.ClickException) as failure:
            _dr_adapter._call_adapter("capture_snapshot")

    message = str(failure.value)
    assert "s3cr3t-cli" not in message
    assert "postgresql://" not in message
    assert "raw diagnostics are withheld" in message


def test_fetch_railway_runtime_variables_unparsable_text_becomes_click_exception() -> (
    None
):
    """Test that text-fallback ValueError (non-empty unparsable output) becomes ClickException.

    Non-empty unparsable text output surfaces as a hard failure
    at the DR caller seam, not silent collapse to {}.
    """
    with patch(
        "quickscale_cli.utils._railway_project.get_railway_variables",
        side_effect=ValueError(
            "Railway CLI returned success with non-empty output but no "
            "KEY=VALUE pairs could be parsed."
        ),
    ):
        with pytest.raises(
            click.ClickException,
            match="Railway CLI output format error for target service 'myapp-production'",
        ):
            _dr_context._fetch_railway_runtime_variables(
                service="myapp-production",
                railway_environment=None,
                role="target",
            )


class TestFacadePatchTargets:
    """The facade keeps patch targets effective across the split modules."""

    def test_patched_adapter_flows_through_fetch_snapshot_report(self) -> None:
        """Patching the facade adapter bridge reaches the snapshot fetcher."""
        context = _context()

        with patch.object(
            _dr_adapter,
            "_call_adapter",
            return_value={"status": "ready"},
        ) as mocked_adapter:
            report = _dr_adapter._fetch_snapshot_report(
                context,
                snapshot_id="snap-123",
                sidecar_payloads=("env-var-manifest.json",),
            )

        assert report == {"status": "ready"}
        mocked_adapter.assert_called_once_with(
            "fetch_snapshot_report",
            snapshot_id="snap-123",
            sidecar_payloads=["env-var-manifest.json"],
        )

    def test_patched_live_variables_flow_through_env_sync_plan(self) -> None:
        """Patching the facade loader reaches the env-sync planner."""
        context = _context()

        with patch.object(
            _dr_adapter,
            "_load_source_live_variables",
            return_value={"BLOG_THEME": "midnight"},
        ):
            plan = _dr_env_sync._build_env_sync_plan(
                context,
                {
                    "sidecar_payloads": {
                        "env-var-manifest.json": {
                            "status": "ready",
                            "names": ["BLOG_THEME"],
                        }
                    }
                },
            )

        assert plan["portable_candidates"] == ["BLOG_THEME"]

    def test_patched_batch_setter_flows_through_execute_portable_env_sync(self) -> None:
        """Patching the facade batch setter reaches the portable env executor."""
        context = _context()

        with (
            patch.object(
                _dr_adapter,
                "_load_source_live_variables",
                return_value={"DEBUG": "true", "BLOG_THEME": "midnight"},
            ),
            patch.object(
                _railway_cli,
                "set_railway_variables_batch",
                return_value=(True, []),
            ) as mocked_set,
        ):
            result = _dr_env_sync._execute_portable_env_sync(
                context,
                {
                    "portable_candidates": ["DEBUG", "BLOG_THEME"],
                    "manual_requirements": [],
                    "portable_conflicts": [],
                },
            )

        assert result["status"] == "completed"
        assert result["copied"] == ["BLOG_THEME", "DEBUG"]
        mocked_set.assert_called_once_with(
            {"DEBUG": "true", "BLOG_THEME": "midnight"},
            service="myapp-target",
            environment=None,
        )

    def test_patched_route_builder_flows_through_latest_phase_record(self) -> None:
        """Patching the facade report builder reaches the phase lookup."""
        record = {"phase": "plan", "status": "ready"}

        with patch.object(
            _dr_report,
            "_build_route_report",
            return_value={"latest_records": {"plan": record}},
        ) as mocked_route_report:
            latest = _dr_report._latest_route_phase_record(
                {"snapshot_id": "snap-123"},
                route="local-to-railway-develop",
                phase="plan",
            )

        assert latest is record
        mocked_route_report.assert_called_once_with(
            {"snapshot_id": "snap-123"}, route="local-to-railway-develop"
        )

    def test_patched_route_table_flows_through_resolve_route(self) -> None:
        """Patching the facade route table reaches route resolution."""
        sentinel = object()

        with patch.object(_dr_context, "_DR_ROUTES", {"custom": sentinel}):
            assert _dr_context._resolve_route("custom") is sentinel

    def test_patched_execute_constants_flow_through_selection_and_status(self) -> None:
        """Patching the facade execute constants reaches selection and status checks."""
        with (
            patch.object(_dr_report, "_DR_EXECUTE_SURFACES", ("custom_surface",)),
            patch.object(_dr_report, "_DR_EXECUTE_RETRYABLE_STATUSES", {"custom"}),
        ):
            selected = _dr_report._resolve_execute_surface_selection(
                latest_execute_record={
                    "payload": {"custom_surface": {"status": "custom"}}
                },
                database=False,
                media=False,
                env_vars=False,
                resume=True,
            )
            follow_up = _dr_report._surface_result_requires_follow_up(
                {"status": "custom"}
            )

        assert selected == ("custom_surface",)
        assert follow_up is True
