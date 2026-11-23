"""Focused tests for the quickscale_backups_dr_adapter_call management command bridge.

Stdin transport coverage is also provided by the standalone tests at
``quickscale_cli/tests/commands/test_dr_adapter_call_standalone.py``.
This file requires a full Django app setup.  The circular-import blocker
(``quickscale_core.runtime`` → ``quickscale_modules_social.adapter`` during
Django app setup) has been resolved — both test suites can run cleanly.
"""

from __future__ import annotations

import json
import sys
from io import StringIO
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

from quickscale_modules_backups.management.commands.quickscale_backups_dr_adapter_call import (
    Command,
)


def test_dr_adapter_call_dispatches_registered_function_and_renders_json() -> None:
    stdout = StringIO()
    mock_adapter = MagicMock(
        return_value={
            "route_kind": "local-to-railway-develop",
            "snapshot_id": "snap-123",
            "status": "ready",
        }
    )

    with patch.dict(
        "quickscale_modules_backups.management.commands.quickscale_backups_dr_adapter_call.ADAPTER_FUNCTIONS",
        {"capture_snapshot": mock_adapter},
        clear=True,
    ):
        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            "--args-json",
            '{"snapshot_id": "snap-123", "dry_run": true}',
            stdout=stdout,
            stderr=StringIO(),
        )

    mock_adapter.assert_called_once_with(snapshot_id="snap-123", dry_run=True)
    assert json.loads(stdout.getvalue()) == {
        "route_kind": "local-to-railway-develop",
        "snapshot_id": "snap-123",
        "status": "ready",
    }


@pytest.mark.parametrize(
    ("args_json", "message"),
    [
        ("not-json", "--args-json must be valid JSON:"),
        ("[]", "--args-json must be a JSON object."),
    ],
)
def test_dr_adapter_call_rejects_invalid_args_json(
    args_json: str,
    message: str,
) -> None:
    with pytest.raises(CommandError, match=message):
        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            "--args-json",
            args_json,
            stdout=StringIO(),
            stderr=StringIO(),
        )


def test_dr_adapter_call_rejects_unknown_function() -> None:
    with patch.dict(
        "quickscale_modules_backups.management.commands.quickscale_backups_dr_adapter_call.ADAPTER_FUNCTIONS",
        {"capture_snapshot": MagicMock()},
        clear=True,
    ):
        with pytest.raises(
            CommandError,
            match="Unknown DR adapter function 'missing_function'. Available: capture_snapshot",
        ):
            call_command(
                "quickscale_backups_dr_adapter_call",
                "missing_function",
                "--args-json",
                "{}",
                stdout=StringIO(),
                stderr=StringIO(),
            )


def test_dr_adapter_call_returns_exit_code_one_for_adapter_failure(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with patch.dict(
        "quickscale_modules_backups.management.commands.quickscale_backups_dr_adapter_call.ADAPTER_FUNCTIONS",
        {"capture_snapshot": MagicMock(side_effect=RuntimeError("adapter exploded"))},
        clear=True,
    ):
        with pytest.raises(SystemExit) as exc_info:
            Command().run_from_argv(
                [
                    "manage.py",
                    "quickscale_backups_dr_adapter_call",
                    "capture_snapshot",
                    "--args-json",
                    "{}",
                ]
            )

    assert exc_info.value.code == 1
    captured = capsys.readouterr().err
    marker = "QS_SAFE_DR_ERROR/v1: "
    assert marker in captured
    payload = json.loads(captured.split(marker, 1)[1].strip())
    assert payload["message"] == (
        "DR adapter 'capture_snapshot' failed: Backup operation failed; raw "
        "diagnostics are withheld. Run the documented read-only checks for the "
        "diagnosis."
    )
    assert "adapter exploded" not in captured


# ============================================================================
# Operator restore gate
# ============================================================================


def test_dr_adapter_call_injects_the_restore_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The bridge reads the backups gate and passes it on the restore request."""
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    stdout = StringIO()
    mock_adapter = MagicMock(return_value={"status": "completed"})

    with patch.dict(
        "quickscale_modules_backups.management.commands.quickscale_backups_dr_adapter_call.ADAPTER_FUNCTIONS",
        {"execute_database_restore": mock_adapter},
        clear=True,
    ):
        call_command(
            "quickscale_backups_dr_adapter_call",
            "execute_database_restore",
            "--args-json",
            '{"snapshot_report": {"snapshot_id": "snap-1"}}',
            stdout=stdout,
            stderr=StringIO(),
        )

    mock_adapter.assert_called_once_with(
        snapshot_report={"snapshot_id": "snap-1"},
        allow_restore=True,
    )


@override_settings(DEBUG=False)
def test_dr_adapter_call_refuses_a_closed_restore_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("QS_BACKUPS_ALLOW_RESTORE", raising=False)

    with pytest.raises(CommandError, match="QS_BACKUPS_ALLOW_RESTORE=true"):
        call_command(
            "quickscale_backups_dr_adapter_call",
            "execute_database_restore",
            "--args-json",
            '{"snapshot_report": {"snapshot_id": "snap-1"}}',
            stdout=StringIO(),
            stderr=StringIO(),
        )


@override_settings(DEBUG=False)
def test_dr_adapter_call_ignores_caller_supplied_restore_permission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Caller JSON cannot open a closed operator gate."""
    monkeypatch.delenv("QS_BACKUPS_ALLOW_RESTORE", raising=False)
    mock_adapter = MagicMock(return_value={"status": "completed"})

    with patch.dict(
        "quickscale_modules_backups.management.commands.quickscale_backups_dr_adapter_call.ADAPTER_FUNCTIONS",
        {"execute_database_restore": mock_adapter},
        clear=True,
    ):
        with pytest.raises(CommandError, match="QS_BACKUPS_ALLOW_RESTORE=true"):
            call_command(
                "quickscale_backups_dr_adapter_call",
                "execute_database_restore",
                "--args-json",
                (
                    '{"snapshot_report": {"snapshot_id": "snap-1"}, '
                    '"allow_restore": true}'
                ),
                stdout=StringIO(),
                stderr=StringIO(),
            )

    mock_adapter.assert_not_called()


@override_settings(DEBUG=False)
def test_dr_adapter_call_overwrites_caller_restore_permission_with_the_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The environment decision replaces a caller-supplied restore value."""
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    mock_adapter = MagicMock(return_value={"status": "completed"})

    with patch.dict(
        "quickscale_modules_backups.management.commands.quickscale_backups_dr_adapter_call.ADAPTER_FUNCTIONS",
        {"restore_backup": mock_adapter},
        clear=True,
    ):
        call_command(
            "quickscale_backups_dr_adapter_call",
            "restore_backup",
            "--args-json",
            '{"confirmation": "backup.dump", "allow_restore": false}',
            stdout=StringIO(),
            stderr=StringIO(),
        )

    mock_adapter.assert_called_once_with(
        confirmation="backup.dump",
        allow_restore=True,
    )


@override_settings(DEBUG=False)
def test_dr_adapter_call_allows_a_dry_run_restore_with_a_closed_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A dry-run restore validates without destructive execution permission."""
    monkeypatch.delenv("QS_BACKUPS_ALLOW_RESTORE", raising=False)
    mock_adapter = MagicMock(return_value={"status": "ready"})

    with patch.dict(
        "quickscale_modules_backups.management.commands.quickscale_backups_dr_adapter_call.ADAPTER_FUNCTIONS",
        {"restore_backup": mock_adapter},
        clear=True,
    ):
        call_command(
            "quickscale_backups_dr_adapter_call",
            "restore_backup",
            "--args-json",
            '{"confirmation": "backup.dump", "dry_run": true}',
            stdout=StringIO(),
            stderr=StringIO(),
        )

    mock_adapter.assert_called_once_with(
        confirmation="backup.dump",
        dry_run=True,
        allow_restore=False,
    )


# ============================================================================
# stdin transport path
# ============================================================================


def test_dr_adapter_call_reads_json_from_stdin() -> None:
    """Valid JSON piped via stdin is parsed and dispatched to the adapter."""
    stdout = StringIO()
    mock_adapter = MagicMock(
        return_value={"snapshot_id": "snap-stdin", "status": "ready"},
    )
    stdin_payload = json.dumps({"snapshot_id": "snap-stdin", "dry_run": False})

    with (
        patch.dict(
            "quickscale_modules_backups.management.commands.quickscale_backups_dr_adapter_call."
            "ADAPTER_FUNCTIONS",
            {"capture_snapshot": mock_adapter},
            clear=True,
        ),
        patch.object(sys, "stdin", StringIO(stdin_payload)),
    ):
        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            stdout=stdout,
            stderr=StringIO(),
        )

    mock_adapter.assert_called_once_with(snapshot_id="snap-stdin", dry_run=False)
    assert json.loads(stdout.getvalue())["status"] == "ready"


def test_dr_adapter_call_stdin_empty_raises_command_error() -> None:
    """Empty stdin without --args-json raises CommandError."""
    with patch.object(sys, "stdin", StringIO("")):
        with pytest.raises(CommandError, match="No JSON input provided"):
            call_command(
                "quickscale_backups_dr_adapter_call",
                "capture_snapshot",
                stdout=StringIO(),
                stderr=StringIO(),
            )


def test_dr_adapter_call_stdin_whitespace_only_raises_command_error() -> None:
    """Whitespace-only stdin raises CommandError."""
    with patch.object(sys, "stdin", StringIO("   \n  \n  ")):
        with pytest.raises(CommandError, match="No JSON input provided"):
            call_command(
                "quickscale_backups_dr_adapter_call",
                "capture_snapshot",
                stdout=StringIO(),
                stderr=StringIO(),
            )


def test_dr_adapter_call_stdin_invalid_json_raises_command_error() -> None:
    """Invalid JSON on stdin raises CommandError."""
    with patch.object(sys, "stdin", StringIO("not-json")):
        with pytest.raises(CommandError, match="stdin input must be valid JSON"):
            call_command(
                "quickscale_backups_dr_adapter_call",
                "capture_snapshot",
                stdout=StringIO(),
                stderr=StringIO(),
            )


def test_dr_adapter_call_stdin_non_dict_raises_command_error() -> None:
    """Non-dict JSON on stdin raises CommandError."""
    with patch.object(sys, "stdin", StringIO("[1, 2, 3]")):
        with pytest.raises(CommandError, match="stdin input must be a JSON object"):
            call_command(
                "quickscale_backups_dr_adapter_call",
                "capture_snapshot",
                stdout=StringIO(),
                stderr=StringIO(),
            )


def test_dr_adapter_call_dry_run_reports_the_call_without_invoking_it() -> None:
    """``--dry-run`` prints the resolved call and leaves the adapter untouched."""
    stdout = StringIO()
    mock_adapter = MagicMock()

    with patch.dict(
        "quickscale_modules_backups.management.commands.quickscale_backups_dr_adapter_call.ADAPTER_FUNCTIONS",
        {"prune_backups": mock_adapter},
        clear=True,
    ):
        call_command(
            "quickscale_backups_dr_adapter_call",
            "prune_backups",
            "--args-json",
            '{"dry_run": true}',
            "--dry-run",
            stdout=stdout,
            stderr=StringIO(),
        )

    mock_adapter.assert_not_called()
    assert json.loads(stdout.getvalue()) == {
        "dry_run": True,
        "function": "prune_backups",
        "kwargs": {"dry_run": True},
    }


def test_dr_adapter_call_stdin_with_unknown_function() -> None:
    """Stdin transport with an unknown function name still errors."""
    with patch.dict(
        "quickscale_modules_backups.management.commands.quickscale_backups_dr_adapter_call."
        "ADAPTER_FUNCTIONS",
        {"capture_snapshot": MagicMock()},
        clear=True,
    ):
        with patch.object(sys, "stdin", StringIO("{}")):
            with pytest.raises(
                CommandError,
                match="Unknown DR adapter function 'missing_function'",
            ):
                call_command(
                    "quickscale_backups_dr_adapter_call",
                    "missing_function",
                    stdout=StringIO(),
                    stderr=StringIO(),
                )


def test_dr_adapter_call_runs_without_system_checks(monkeypatch) -> None:
    """The CLI recovery bridge must run while the replay-pending check is red."""
    called: list[dict] = []

    def fake_prune(**kwargs: object) -> dict[str, int]:
        called.append(dict(kwargs))
        return {"deleted_count": 0}

    from quickscale_modules_backups.management.commands import (
        quickscale_backups_dr_adapter_call as bridge,
    )

    monkeypatch.setitem(bridge.ADAPTER_FUNCTIONS, "prune_backups", fake_prune)

    def fail_check(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the DR bridge must not run system checks")

    monkeypatch.setattr(Command, "check", fail_check)

    Command().run_from_argv(
        [
            "manage.py",
            "quickscale_backups_dr_adapter_call",
            "prune_backups",
            "--args-json",
            '{"dry_run": true}',
        ]
    )

    assert called == [{"dry_run": True}]
