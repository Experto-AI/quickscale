"""Real capture bridge failure reaches the public CLI JSON renderer."""

from __future__ import annotations

import json
import subprocess
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from quickscale_core.runtime import SAFE_DR_ERROR_MARKER
from quickscale_modules_backups.models import BackupPolicy


@pytest.mark.django_db
def test_failed_capture_bridge_delivers_report_to_cli_json(
    backup_policy: BackupPolicy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    click_testing = pytest.importorskip("click.testing")
    dr_module = pytest.importorskip("quickscale_cli.commands.dr_commands")
    dr_context = pytest.importorskip("quickscale_cli.commands._dr_context")
    dr_adapter = pytest.importorskip("quickscale_cli.commands._dr_adapter")

    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])

    def failing_dump(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise OSError("pg_dump generic sentinel")

    monkeypatch.setattr(
        "quickscale_core.dr_engine._metadata._create_database_dump",
        failing_dump,
    )
    stdout = StringIO()

    with pytest.raises(CommandError) as caught:
        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            args_json="{}",
            stdout=stdout,
            stderr=StringIO(),
        )

    assert stdout.getvalue() == ""
    frame = str(caught.value)
    assert frame.startswith(SAFE_DR_ERROR_MARKER)
    frame_payload = json.loads(frame[len(SAFE_DR_ERROR_MARKER) :])
    report = frame_payload["report"]
    assert report["capture_outcome"] == "failed"
    assert report["snapshot_id"]
    assert "before a readable database dump was retained" in report["capture_failure"]
    assert "pg_dump generic sentinel" not in frame

    completed = subprocess.CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr=f"CommandError: {frame}",
    )
    context = SimpleNamespace(
        route=SimpleNamespace(label="local-to-railway-develop"),
        source_service=None,
    )

    with (
        patch.object(dr_adapter.subprocess, "run", return_value=completed),
        patch.object(
            dr_adapter._project_manager,
            "get_backend_container_name",
            return_value="backend",
        ),
        patch.object(dr_context, "_build_context", return_value=context),
    ):
        result = click_testing.CliRunner().invoke(
            dr_module.dr,
            ["capture", "--route", "local-to-railway-develop", "--json"],
        )

    assert result.exit_code == 1
    rendered = json.loads(result.output)
    assert rendered["route"] == "local-to-railway-develop"
    assert rendered["snapshot"]["capture_outcome"] == "failed"
    assert rendered["snapshot"]["snapshot_id"] == report["snapshot_id"]
    assert (
        "before a readable database dump was retained"
        in rendered["snapshot"]["capture_failure"]
    )
    assert "pg_dump generic sentinel" not in result.output


@pytest.mark.django_db
def test_initial_snapshot_insert_failure_is_safe_on_both_surfaces(
    backup_policy: BackupPolicy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from django.db import OperationalError

    click_testing = pytest.importorskip("click.testing")
    dr_module = pytest.importorskip("quickscale_cli.commands.dr_commands")
    dr_context = pytest.importorskip("quickscale_cli.commands._dr_context")
    dr_adapter = pytest.importorskip("quickscale_cli.commands._dr_adapter")
    from quickscale_core.dr_engine import _capture as capture_module

    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])

    def failing_snapshot_insert(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise OperationalError("snapshot-insert-sentinel")

    monkeypatch.setattr(
        capture_module._persistence,
        "create_snapshot",
        failing_snapshot_insert,
    )
    stdout = StringIO()
    with pytest.raises(CommandError) as management_failure:
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )
    assert stdout.getvalue() == ""
    assert "initial snapshot catalog write failed" in str(management_failure.value)
    assert "snapshot-insert-sentinel" not in str(management_failure.value)

    with pytest.raises(CommandError) as bridge_failure:
        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            args_json="{}",
            stdout=StringIO(),
            stderr=StringIO(),
        )
    frame = str(bridge_failure.value)
    assert frame.startswith(SAFE_DR_ERROR_MARKER)
    assert "initial snapshot catalog write failed" in frame
    assert "snapshot-insert-sentinel" not in frame

    completed = subprocess.CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr=f"CommandError: {frame}",
    )
    context = SimpleNamespace(
        route=SimpleNamespace(label="local-to-railway-develop"),
        source_service=None,
    )
    with (
        patch.object(dr_adapter.subprocess, "run", return_value=completed),
        patch.object(
            dr_adapter._project_manager,
            "get_backend_container_name",
            return_value="backend",
        ),
        patch.object(dr_context, "_build_context", return_value=context),
    ):
        result = click_testing.CliRunner().invoke(
            dr_module.dr,
            ["capture", "--route", "local-to-railway-develop", "--json"],
        )
    assert result.exit_code == 1
    assert "initial snapshot catalog write failed" in result.output
    assert "snapshot-insert-sentinel" not in result.output
