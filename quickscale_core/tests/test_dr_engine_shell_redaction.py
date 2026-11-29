"""A failed child or attempt record cannot echo a restored row value."""

from __future__ import annotations

import sys
from pathlib import Path
from subprocess import CompletedProcess
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import patch

import pytest

from quickscale_core.dr_engine._purge_replay import finish_restore_attempt
from quickscale_core.dr_engine.adapter import _run_post_restore_migration
from quickscale_core.dr_engine._primitives import (
    RAW_DIAGNOSTIC_WITHHELD_MESSAGE,
    BackupError,
    BackupStageError,
    _run_shell_command,
)
from quickscale_core.runtime import (
    mark_safe_restore_detail,
)

_LONG_FAILED_MIGRATION = (
    "Post-restore forward migration failed for target db (exit 1). Output:\n"
    "Traceback (most recent call last):\n"
    + "".join(
        f'  File "task_{index}.py", line {index}, in step\n' for index in range(300)
    )
    + 'django.db.utils.IntegrityError: duplicate key value violates unique constraint "auth_user_username_key"\n'
    "DETAIL: Key (username)=(rowan) already exists.\n"
    'Command was: ALTER TABLE auth_user ADD CONSTRAINT "auth_user_username_key" UNIQUE (username);\n'
)


def test_failed_shell_command_redacts_row_values(tmp_path: Path) -> None:
    """The error keeps the diagnosis and drops the subject values."""
    script = tmp_path / "failing_child.py"
    script.write_text(
        "import sys\n"
        "sys.stderr.write('ERROR: duplicate key value violates unique constraint "
        '"auth_user_username_key"\\n\')\n'
        "sys.stderr.write('DETAIL: Key (username)=(rowan) already exists.\\n')\n"
        "sys.stderr.write('Contact rowan@example.com.\\n')\n"
        "raise SystemExit(1)\n",
        encoding="utf-8",
    )

    with pytest.raises(BackupError) as caught:
        _run_shell_command([sys.executable, str(script)])

    message = str(caught.value)
    assert isinstance(caught.value, BackupStageError)
    assert "Command failed:" in message
    assert "raw diagnostics are withheld" in message
    assert "DETAIL:" not in message
    assert "rowan" not in message


def test_stage_failure_stores_its_safe_summary() -> None:
    """The owner stores the trusted stage summary with its safe marker."""
    stage = BackupStageError(
        "Command failed: pg_restore (exit 1); raw diagnostics are withheld."
    )
    attempt = cast(Any, object())

    with patch(
        "quickscale_core.dr_engine._purge_replay._finish_restore_attempt"
    ) as finish:
        finish_restore_attempt(attempt, stage)

    stored = finish.call_args.args[1]
    assert stored == mark_safe_restore_detail(str(stage))
    assert stored.startswith("safe-restore-failure/v1: ")


def test_untrusted_failure_stores_the_fixed_withheld_detail() -> None:
    """An arbitrary exception's text never reaches the stored detail."""
    raw = (
        "Command failed: pg_restore --single-transaction :: "
        "DETAIL: Key (username)=(rowan) already exists. "
        "Contact rowan@example.com. "
        'COPY quickscale_auth_user, line 1, column last_name: "Recoverable"'
    )
    attempt = cast(Any, object())

    with patch(
        "quickscale_core.dr_engine._purge_replay._finish_restore_attempt"
    ) as finish:
        finish_restore_attempt(attempt, BackupError(raw))

    stored = finish.call_args.args[1]
    assert stored == mark_safe_restore_detail(RAW_DIAGNOSTIC_WITHHELD_MESSAGE)
    assert "Key (username)" not in stored
    assert "rowan" not in stored
    assert "Recoverable" not in stored


def test_realistic_failed_migration_is_redacted_through_persisted_detail() -> None:
    """A long migration failure keeps its stage and constraint, not its frames."""
    completed = CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr=_LONG_FAILED_MIGRATION,
    )

    with patch(
        "quickscale_core.dr_engine.adapter.subprocess.run",
        return_value=completed,
    ):
        with pytest.raises(BackupError) as caught:
            _run_post_restore_migration(
                SimpleNamespace(url=""),
                target_identity="db",
            )

    sanitized = str(caught.value)
    assert isinstance(caught.value, BackupStageError)
    assert "Post-restore forward migration failed" in sanitized
    assert "raw diagnostics are withheld" in sanitized
    assert "Traceback" not in sanitized
    assert 'File "' not in sanitized
    assert "rowan" not in sanitized
    assert len(sanitized) < 2000

    with patch(
        "quickscale_core.dr_engine._purge_replay._finish_restore_attempt"
    ) as finish:
        finish_restore_attempt(cast(Any, object()), caught.value)

    stored = finish.call_args.args[1]
    assert stored == mark_safe_restore_detail(sanitized)
    assert "Traceback" not in stored
    assert "rowan" not in stored
    assert len(stored) <= 2000
