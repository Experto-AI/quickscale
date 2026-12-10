"""Tests for the module-declared serving-strip environment list."""

from __future__ import annotations

from pathlib import Path

import pytest

import quickscale_core.contracts.module_discovery as module_discovery
from quickscale_core.contracts.module_discovery import set_modules_base_path
from quickscale_core.generator.serving_strip_env import (
    CORE_SERVING_STRIP_ENV_VARS,
    serving_strip_env_names,
    serving_strip_env_template_context,
)

_EXPECTED_NAMES = (
    "DATABASE_URL",
    "DATABASE_PUBLIC_URL",
    "QS_BACKUPS_DB_URL",
    "QS_BACKUPS_SOURCE_DB_URL",
)


def test_names_include_the_platform_urls_and_the_backups_declaration() -> None:
    """The shipped set contributes backups' two maintenance connections."""
    assert serving_strip_env_names() == _EXPECTED_NAMES


def test_a_module_without_the_declaration_contributes_no_name() -> None:
    """A module that declares no serving-strip names leaves the core URLs."""
    assert serving_strip_env_names(["analytics"]) == CORE_SERVING_STRIP_ENV_VARS
    assert serving_strip_env_names([]) == CORE_SERVING_STRIP_ENV_VARS


def test_context_commands_render_the_unset_block() -> None:
    """The launcher block is one unset command per declared name."""
    context = serving_strip_env_template_context()

    assert context["serving_strip_env_commands"] == (
        "unset DATABASE_URL\n"
        "unset DATABASE_PUBLIC_URL\n"
        "unset QS_BACKUPS_DB_URL\n"
        "unset QS_BACKUPS_SOURCE_DB_URL"
    )


def test_context_display_lists_only_the_module_declared_names() -> None:
    """The guides name the module-owned names after the core platform URLs."""
    context = serving_strip_env_template_context()

    assert context["serving_strip_env_display"] == (
        "`QS_BACKUPS_DB_URL` and `QS_BACKUPS_SOURCE_DB_URL`"
    )


def test_selection_is_deduplicated_and_deterministic() -> None:
    """A repeated module name contributes its declaration once."""
    assert serving_strip_env_names(["backups", "backups"]) == _EXPECTED_NAMES


def test_embedded_manifest_override_does_not_hide_release_declarations(
    tmp_path: Path,
) -> None:
    """A project's embedded subset never hides a shipped declaration."""
    (tmp_path / "analytics").mkdir()
    set_modules_base_path(tmp_path)
    try:
        assert serving_strip_env_names() == _EXPECTED_NAMES
    finally:
        set_modules_base_path(None)


def test_incomplete_release_inventory_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A manifest-less release directory fails instead of losing its strip."""
    modules = tmp_path / "quickscale_modules"
    (modules / "backups").mkdir(parents=True)
    monkeypatch.setattr(
        module_discovery, "_monorepo_modules_base_path", lambda: modules
    )

    with pytest.raises(
        module_discovery.ImproperlyConfigured, match="backups is missing module.yml"
    ):
        serving_strip_env_names()
