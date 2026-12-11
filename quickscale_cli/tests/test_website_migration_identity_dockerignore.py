"""Fresh-first identity reconciliation keeps fixed ``.dockerignore`` components."""

from __future__ import annotations

from pathlib import Path

import quickscale_core
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from quickscale_core.runtime._env_retirement import LOCAL_SETTINGS_FILENAMES
from quickscale_core.utils.project_identity import ProjectIdentity
from quickscale_devtools.website_migration.identity import (
    _replace_identity_text_for_path,
)

_TEMPLATE_DIR = (
    Path(quickscale_core.__file__).resolve().parent / "generator" / "templates"
)


def _render_dockerignore(package_name: str) -> str:
    """Render the shipped ignore template the way a fresh scaffold does."""
    environment = Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        keep_trailing_newline=True,
        undefined=StrictUndefined,
    )
    return environment.get_template(".dockerignore.j2").render(
        package_name=package_name,
        local_settings_filenames=LOCAL_SETTINGS_FILENAMES,
    )


def _rewrite(text: str, *, source: ProjectIdentity, target: ProjectIdentity) -> str:
    return _replace_identity_text_for_path(
        text,
        relative_path=".dockerignore",
        source=source,
        target=target,
    )


def test_dockerignore_rewrites_only_the_leading_package_component() -> None:
    """A package named ``settings`` must not rewrite the fixed path components."""
    text = (
        "settings.ini\n"
        "settings/settings.ini\n"
        "settings/settings/settings.ini\n"
        ".env\n"
        "settings/.env\n"
        "settings/settings/.env\n"
    )

    rewritten = _rewrite(
        text,
        source=ProjectIdentity(slug="settings", package="settings"),
        target=ProjectIdentity(slug="site", package="site"),
    )

    assert rewritten == (
        "settings.ini\n"
        "site/settings.ini\n"
        "site/settings/settings.ini\n"
        ".env\n"
        "site/.env\n"
        "site/settings/.env\n"
    )


def test_dockerignore_rewrites_the_scaffold_package() -> None:
    """A scaffold package name is replaced on each generated exclusion line."""
    text = "beta_site/.env\nbeta_site/settings/.env\n"

    rewritten = _rewrite(
        text,
        source=ProjectIdentity(slug="beta-site", package="beta_site"),
        target=ProjectIdentity(slug="site", package="site"),
    )

    assert rewritten == "site/.env\nsite/settings/.env\n"


def test_dockerignore_keeps_unrelated_lines() -> None:
    """A line without the source package keeps its fixed path components."""
    text = ".quickscale/backups/\nsettings.ini\nsettings/settings.ini\n"

    rewritten = _rewrite(
        text,
        source=ProjectIdentity(slug="beta-site", package="beta_site"),
        target=ProjectIdentity(slug="site", package="site"),
    )

    assert rewritten == text


def test_migrated_dockerignore_matches_a_fresh_target_render() -> None:
    """A colliding package name reconciles to the fresh target's exclusions."""
    source = ProjectIdentity(slug="settings", package="settings")
    target = ProjectIdentity(slug="site", package="site")

    migrated = _rewrite(
        _render_dockerignore(source.package), source=source, target=target
    )

    assert migrated == _render_dockerignore(target.package)
