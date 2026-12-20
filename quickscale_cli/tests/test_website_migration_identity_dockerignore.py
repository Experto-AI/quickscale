"""Fresh-first identity reconciliation for generated identity-bearing files."""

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


def _rewrite_railway(
    text: str, *, source: ProjectIdentity, target: ProjectIdentity
) -> str:
    return _replace_identity_text_for_path(
        text,
        relative_path=".railway/railway.py",
        source=source,
        target=target,
    )


def test_railway_partial_rewrite_is_bounded_across_the_limit() -> None:
    """A short scaffold reconciled to a 65-character slug bounds ``PARTIAL``."""
    from quickscale_core.generator.generator import railway_partial_name

    target_slug = "a" * 65
    text = 'PARTIAL = "candidate"\nservice(\n    "candidate",\n'

    rewritten = _rewrite_railway(
        text,
        source=ProjectIdentity(slug="candidate", package="candidate"),
        target=ProjectIdentity(slug=target_slug, package=target_slug),
    )

    assert f'PARTIAL = "{railway_partial_name(target_slug)}"' in rewritten
    assert len(railway_partial_name(target_slug)) == 64
    # The service name argument keeps the full slug.
    assert f'"{target_slug}",' in rewritten


def test_railway_partial_rewrite_drops_a_stale_shortened_value() -> None:
    """A long-to-long rename derives the new partial instead of keeping the old."""
    from quickscale_core.generator.generator import railway_partial_name

    source_slug = "a" * 65
    target_slug = "b" * 65
    text = f'PARTIAL = "{railway_partial_name(source_slug)}"\n'

    rewritten = _rewrite_railway(
        text,
        source=ProjectIdentity(slug=source_slug, package=source_slug),
        target=ProjectIdentity(slug=target_slug, package=target_slug),
    )

    assert rewritten == f'PARTIAL = "{railway_partial_name(target_slug)}"\n'


def test_migrated_dockerignore_matches_a_fresh_target_render() -> None:
    """A colliding package name reconciles to the fresh target's exclusions."""
    source = ProjectIdentity(slug="settings", package="settings")
    target = ProjectIdentity(slug="site", package="site")

    migrated = _rewrite(
        _render_dockerignore(source.package), source=source, target=target
    )

    assert migrated == _render_dockerignore(target.package)
