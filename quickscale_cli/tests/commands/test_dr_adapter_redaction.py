"""The routed DR error surface keeps subject values out of the CLI message."""

from __future__ import annotations

import json
import subprocess
import sys
from subprocess import CompletedProcess
from unittest.mock import patch

import click
import pytest

from quickscale_cli.commands._dr_adapter import (
    _PostReplacementAdapterFailure,
    _UnconfirmedAdapterOutcome,
    _call_adapter,
)
from quickscale_core.runtime import SAFE_DR_ERROR_MARKER


def _frame(message: str) -> str:
    return SAFE_DR_ERROR_MARKER + json.dumps({"message": message})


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


def test_call_adapter_preserves_a_classified_bridge_failure() -> None:
    """The CLI renders the bridge's classified safe stage without subject values."""
    raw = "CommandError: " + _frame(
        "DR adapter 'execute_database_restore' failed: "
        "Post-restore forward migration failed for target db (exit 1); "
        "raw diagnostics are withheld."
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
    assert "(exit 1)" in message
    assert "for target db" in message
    assert "rowan" not in message
    assert "Recoverable" not in message


def test_call_adapter_preserves_a_classified_check_payload() -> None:
    """A classified multi-line check payload is not line-filtered again."""
    safe = (
        "DR adapter 'execute_database_restore' failed: "
        "Post-restore system check failed for target db.\n"
        "accounts.Profile.email: (fields.E120) see the documented read-only "
        "check output for the reason."
    )
    completed = CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr=f"CommandError: {_frame(safe)}",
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
    assert (
        "accounts.Profile.email: (fields.E120) see the documented read-only check output"
        in message
    )
    assert "field is too long" not in message
    assert "shorten the field" not in message


def test_call_adapter_withholds_a_malformed_or_mixed_frame() -> None:
    """A frame must be the complete response, not a substring."""
    for stderr in (
        f"CommandError: {SAFE_DR_ERROR_MARKER}not-json",
        f"CommandError: {_frame('safe payload')}\nraw child detail",
    ):
        completed = CompletedProcess(
            args=[],
            returncode=1,
            stdout="",
            stderr=stderr,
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
        assert "raw diagnostics are withheld" in message
        assert "safe payload" not in message
        assert "raw child detail" not in message

    malformed = (
        f"CommandError: {SAFE_DR_ERROR_MARKER}not-json\n"
        "the migration job is not running"
    )
    completed = CompletedProcess(args=[], returncode=1, stdout="", stderr=malformed)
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

    assert "raw diagnostics are withheld" in str(caught.value)
    assert "Backend container is not running" not in str(caught.value)


def test_call_adapter_withholds_cross_stream_output() -> None:
    """A valid stderr frame is not rendered when stdout also carries text."""
    completed = CompletedProcess(
        args=[],
        returncode=1,
        stdout="unrelated output",
        stderr=f"CommandError: {_frame('safe payload')}",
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

    assert "raw diagnostics are withheld" in str(caught.value)
    assert "safe payload" not in str(caught.value)


def test_call_adapter_withholds_a_frame_with_extra_fields() -> None:
    """The v1 frame schema is exactly one message field."""
    frame = SAFE_DR_ERROR_MARKER + json.dumps(
        {"message": "safe payload", "extra": "unexpected"}
    )
    completed = CompletedProcess(args=[], returncode=1, stdout="", stderr=frame)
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

    assert "raw diagnostics are withheld" in str(caught.value)
    assert "safe payload" not in str(caught.value)


def test_call_adapter_does_not_treat_embedded_docker_text_as_transport() -> None:
    """A Docker-like line inside a larger response is not transport evidence."""
    completed = CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr=(
            "migration log: Error response from daemon: No such container-like text"
        ),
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

    assert "raw diagnostics are withheld" in str(caught.value)
    assert "Backend container is not running" not in str(caught.value)


def test_call_adapter_withholds_a_duplicate_frame_member() -> None:
    """A duplicate JSON member is malformed, not last-wins."""
    frame = SAFE_DR_ERROR_MARKER + '{"message": "first", "message": "second"}'
    completed = CompletedProcess(args=[], returncode=1, stdout="", stderr=frame)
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

    assert "raw diagnostics are withheld" in str(caught.value)
    assert "second" not in str(caught.value)


def test_call_adapter_recognizes_the_stopped_container_transport() -> None:
    """The lower-case stopped-container diagnostic is a complete Docker response."""
    completed = CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr="Error response from daemon: container abc123 is not running",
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

    assert "Backend container is not running" in str(caught.value)


def test_call_adapter_rejects_a_suffixed_container_response() -> None:
    """A container error with appended same-line text is not a complete response."""
    completed = CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr=(
            "Error response from daemon: No such container: backend "
            "migration diagnostics"
        ),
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

    assert "raw diagnostics are withheld" in str(caught.value)
    assert "Backend container is not running" not in str(caught.value)


def test_cli_adapter_imports_without_django() -> None:
    """The CLI transport marker must not load the Django-backed runtime facade."""
    script = (
        "import sys\n"
        "class BlockDjango:\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        "        if fullname == 'django' or fullname.startswith('django.'):\n"
        "            raise ModuleNotFoundError('django blocked')\n"
        "        return None\n"
        "sys.meta_path.insert(0, BlockDjango())\n"
        "import quickscale_cli.commands._dr_adapter\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_call_adapter_keeps_a_frame_that_mentions_a_stopped_container() -> None:
    """A valid frame is not overridden by Docker error classification."""
    safe = "DR adapter 'execute_database_restore' failed: the backend is not running."
    completed = CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr=f"CommandError: {_frame(safe)}",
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

    assert str(caught.value) == safe


def test_call_adapter_withholds_unmarked_child_output() -> None:
    """An unclassified child response is withheld whole, never prefix-filtered."""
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
    assert "raw diagnostics are withheld" in message
    assert "Post-restore forward migration failed" not in message
    assert "Traceback" not in message
    assert "DETAIL:" not in message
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


_UNSAFE_SOURCE_IDENTITIES = (
    "postgresql://backup:plain-s3cr3t@prod.example/app",
    "postgresql://backup:pa'ss-s3cr3t@prod.example/app",
)


@pytest.mark.parametrize("credential_url", _UNSAFE_SOURCE_IDENTITIES)
def test_call_adapter_withholds_an_unmarked_credential_url_whole(
    credential_url: str,
) -> None:
    """An unmarked child line carrying a credential URL is withheld whole."""
    completed = CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr=(
            "CommandError: DR adapter 'build_database_plan' failed: could not "
            f"read {credential_url}"
        ),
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
    assert "raw diagnostics are withheld" in message
    for fragment in ("postgresql://", "s3cr3t", "prod.example/app", "backup:"):
        assert fragment not in message


def test_call_adapter_renders_a_withheld_identity_frame() -> None:
    """The bridge's marked message keeps its withheld identity marker."""
    safe = (
        "DR adapter 'build_database_plan' failed: Restore blocked because the "
        "backup artifact was captured from a different database than this "
        "restore targets, and one identity cannot be shown safely "
        "(identity withheld)."
    )
    completed = CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr=f"CommandError: {_frame(safe)}",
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

    assert "identity withheld" in str(caught.value)
    assert "postgresql://" not in str(caught.value)


def test_call_adapter_lost_database_response_is_unconfirmed_outcome() -> None:
    """An unframed database-restore bridge death reads as a lost outcome.

    The child may have replaced the database and died before its
    response arrived, so the failure must be distinguishable from a
    framed pre-effect refusal at the CLI surface.
    """
    completed = CompletedProcess(args=[], returncode=-15, stdout="", stderr="Killed")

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
        with pytest.raises(_UnconfirmedAdapterOutcome):
            _call_adapter("execute_database_restore")
        with pytest.raises(click.ClickException) as caught:
            _call_adapter("capture_snapshot")

    assert not isinstance(caught.value, _UnconfirmedAdapterOutcome)
    assert "raw diagnostics are withheld" in str(caught.value)

    unreadable = CompletedProcess(
        args=[], returncode=0, stdout="startup noise\nnot json", stderr=""
    )
    with (
        patch(
            "quickscale_cli.commands._dr_adapter.subprocess.run",
            return_value=unreadable,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._project_manager"
            ".get_backend_container_name",
            return_value="backend",
        ),
    ):
        with pytest.raises(_UnconfirmedAdapterOutcome):
            _call_adapter("execute_database_restore")
        with pytest.raises(click.ClickException) as caught_zero:
            _call_adapter("capture_snapshot")

    assert not isinstance(caught_zero.value, _UnconfirmedAdapterOutcome)
    assert "invalid JSON" in str(caught_zero.value)

    empty = CompletedProcess(args=[], returncode=0, stdout="{}", stderr="")
    with (
        patch(
            "quickscale_cli.commands._dr_adapter.subprocess.run",
            return_value=empty,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._project_manager"
            ".get_backend_container_name",
            return_value="backend",
        ),
    ):
        with pytest.raises(_UnconfirmedAdapterOutcome):
            _call_adapter("execute_database_restore")
        assert _call_adapter("capture_snapshot") == {}


def test_call_adapter_framed_post_replacement_failure_is_unconfirmed() -> None:
    """A framed post-replacement migration failure carries completed effects.

    The forward migration runs after pg_restore replaced the database,
    so its authored failure is do-not-rerun evidence, unlike a framed
    pre-effect refusal which stays an ordinary retryable failure.
    """
    raw = "CommandError: " + _frame(
        "DR adapter 'execute_database_restore' failed: "
        "Post-restore forward migration failed for target db (exit 1); "
        "raw diagnostics are withheld."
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
        with pytest.raises(_PostReplacementAdapterFailure) as caught:
            _call_adapter("execute_database_restore")

    assert "Post-restore forward migration failed" in str(caught.value)


def test_call_adapter_framed_uncertain_and_pre_effect_classification() -> None:
    """pg_restore failure is uncertain; a pre-effect refusal stays retryable."""
    cases = [
        (
            "Database restore failed for target db from recovery point snap: "
            "connection dropped",
            _UnconfirmedAdapterOutcome,
        ),
        (
            "Unable to launch the post-restore forward migration for target db; "
            "check the runtime's Python and PostgreSQL tooling.",
            _PostReplacementAdapterFailure,
        ),
        (
            "Restore blocked because the catalog snapshot is not ready to restore.",
            click.ClickException,
        ),
    ]
    for core_message, expected_type in cases:
        raw = "CommandError: " + _frame(
            f"DR adapter 'execute_database_restore' failed: {core_message}"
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
            pytest.raises(expected_type) as caught,
        ):
            _call_adapter("execute_database_restore")
        if expected_type is click.ClickException:
            assert not isinstance(
                caught.value,
                (_UnconfirmedAdapterOutcome, _PostReplacementAdapterFailure),
            )
