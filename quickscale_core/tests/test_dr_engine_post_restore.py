"""Direct controls for the post-restore migration and check steps."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from django.core.management.base import SystemCheckError
from django.db import models

from quickscale_core.dr_engine._adapter_post_restore import (
    _format_post_restore_check_message,
    _run_post_restore_check,
    _run_post_restore_migration,
    _safe_object_label,
)
from quickscale_core.dr_engine._safe_failures import BackupStageError


class _FakeConnection:
    def __init__(self, url: str = "") -> None:
        self.url = url


def test_migration_launch_failure_names_the_target() -> None:
    with (
        patch(
            "quickscale_core.dr_engine._adapter_post_restore.subprocess.run",
            side_effect=OSError("cannot exec"),
        ),
        pytest.raises(BackupStageError, match="Unable to launch") as exc_info,
    ):
        _run_post_restore_migration(
            _FakeConnection("postgres://example/db"),
            target_identity="engine host/db",
        )

    assert isinstance(exc_info.value.__cause__, OSError)


def test_unbound_field_has_no_safe_label() -> None:
    assert _safe_object_label(models.CharField()) == ""


def test_bound_field_label_uses_model_metadata_only() -> None:
    field = models.CharField()
    field.name = "username"
    field.model = type(
        "FakeUser",
        (),
        {"_meta": SimpleNamespace(app_label="auth", object_name="User")},
    )

    assert _safe_object_label(field) == "auth.User.username"


def _fake_model_class() -> type[Any]:
    class FakeModel:
        _meta = SimpleNamespace(app_label="core", object_name="Widget")

    return FakeModel


def test_model_instance_and_class_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_model = _fake_model_class()
    monkeypatch.setattr(models, "Model", fake_model)

    assert _safe_object_label(fake_model()) == "core.Widget"
    assert _safe_object_label(fake_model) == "core.Widget"


def test_non_model_objects_have_no_safe_label() -> None:
    assert _safe_object_label(object()) == ""
    assert _safe_object_label("anything") == ""
    assert _safe_object_label(None) == ""


def _issue(obj: Any, *, serious: bool = True, silenced: bool = False) -> Any:
    return SimpleNamespace(
        obj=obj,
        id="E001",
        is_serious=lambda: serious,
        is_silenced=lambda: silenced,
    )


def test_check_message_renders_only_the_safe_label_and_id() -> None:
    field = models.CharField()
    field.name = "slug"
    field.model = type(
        "FakePage",
        (),
        {"_meta": SimpleNamespace(app_label="blog", object_name="Post")},
    )

    message = _format_post_restore_check_message(_issue(field))

    assert message.startswith("blog.Post.slug: (E001) see the documented")
    assert "see the documented read-only check output for the reason." in message


def test_system_check_error_renders_serious_issues_structurally() -> None:
    field = models.CharField()
    field.name = "slug"
    field.model = type(
        "FakePage",
        (),
        {"_meta": SimpleNamespace(app_label="blog", object_name="Post")},
    )
    issues = [_issue(field), _issue(None, serious=False), _issue(None, silenced=True)]

    with (
        patch(
            "django.core.management.call_command",
            side_effect=SystemCheckError("rendered check text"),
        ),
        patch("django.core.checks.run_checks", return_value=issues),
        pytest.raises(BackupStageError) as exc_info,
    ):
        _run_post_restore_check(target_identity="engine host/db")

    message = str(exc_info.value)
    assert "Post-restore system check failed for target engine host/db." in message
    assert "blog.Post.slug: (E001)" in message
    assert "rendered check text" not in message


def test_system_check_error_without_serious_issues_renders_plain_message() -> None:
    with (
        patch(
            "django.core.management.call_command",
            side_effect=SystemCheckError("rendered check text"),
        ),
        patch(
            "django.core.checks.run_checks",
            return_value=[_issue(None, serious=False)],
        ),
        pytest.raises(BackupStageError) as exc_info,
    ):
        _run_post_restore_check(target_identity="engine host/db")

    assert str(exc_info.value) == (
        "Post-restore system check failed for target engine host/db."
    )


def test_system_check_rerun_failure_renders_plain_message() -> None:
    with (
        patch(
            "django.core.management.call_command",
            side_effect=SystemCheckError("rendered check text"),
        ),
        patch(
            "django.core.checks.run_checks",
            side_effect=RuntimeError("rerun exploded"),
        ),
        pytest.raises(BackupStageError) as exc_info,
    ):
        _run_post_restore_check(target_identity="engine host/db")

    assert str(exc_info.value) == (
        "Post-restore system check failed for target engine host/db."
    )
    assert "rerun exploded" not in str(exc_info.value)
