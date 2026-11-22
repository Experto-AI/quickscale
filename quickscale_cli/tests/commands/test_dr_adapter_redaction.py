"""The routed DR error surface keeps subject values out of the CLI message."""

from __future__ import annotations

from subprocess import CompletedProcess
from unittest.mock import patch

import click
import pytest

from quickscale_cli.commands._dr_adapter import _call_adapter

_LONG_FAILED_MIGRATION = (
    "CommandError: DR adapter 'execute_database_restore' failed: "
    "Post-restore forward migration failed for target db (exit 1). Output:\n"
    "Traceback (most recent call last):\n"
    + "".join(
        f'  File "task_{index}.py", line {index}, in step\n' for index in range(300)
    )
    + 'django.db.utils.IntegrityError: duplicate key value violates unique constraint "auth_user_username_key"\n'
    "DETAIL: Key (username)=(rowan) already exists.\n"
    'Command was: ALTER TABLE auth_user ADD CONSTRAINT "auth_user_username_key" UNIQUE (username);\n'
)


def test_call_adapter_redacts_subject_values_from_child_stderr() -> None:
    """A post-restore diagnostic reaches the CLI without its account values."""
    raw = (
        "CommandError: DR adapter 'execute_database_restore' failed: "
        "Post-restore forward migration failed for target db. "
        "DETAIL: Key (username)=(rowan) already exists. "
        "Contact rowan@example.com. "
        'COPY quickscale_auth_user, line 1, column last_name: "Recoverable"'
    )
    completed = CompletedProcess(args=[], returncode=1, stdout="", stderr=raw)

    with (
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
        with pytest.raises(click.ClickException) as caught:
            _call_adapter("execute_database_restore")

    message = str(caught.value)
    assert "Post-restore forward migration failed" in message
    assert "rowan" not in message
    assert "Recoverable" not in message


def test_call_adapter_redacts_a_long_failed_migration() -> None:
    """The routed error keeps the stage and constraint, not the frames or values."""
    completed = CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr=_LONG_FAILED_MIGRATION,
    )

    with (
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
        with pytest.raises(click.ClickException) as caught:
            _call_adapter("execute_database_restore")

    message = str(caught.value)
    assert "Post-restore forward migration failed" in message
    assert "Traceback" not in message
    assert "rowan" not in message


def test_call_adapter_preserves_missing_container_guidance() -> None:
    """Docker transport failure is classified before diagnostic redaction."""
    completed = CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr="Error response from daemon: No such container: backend",
    )

    with (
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
        with pytest.raises(click.ClickException) as caught:
            _call_adapter("build_database_plan")

    message = str(caught.value)
    assert "Backend container is not running" in message
    assert "quickscale up" in message
