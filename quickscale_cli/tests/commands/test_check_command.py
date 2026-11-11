"""Tests for the public check command surface."""

from __future__ import annotations

from pathlib import Path

import yaml
from click.testing import CliRunner

from quickscale_cli.commands.check_command import check
from quickscale_cli.main import cli


def _project(project: Path) -> None:
    """Give the isolated directory the minimal QuickScale project markers."""
    (project / "quickscale.yml").write_text('version: "1"\n')


def _module(
    project: Path,
    name: str,
    *projections: dict[str, object],
) -> None:
    """Write one embedded module manifest under ``modules/<name>/``."""
    module_dir = project / "modules" / name
    module_dir.mkdir(parents=True)
    (module_dir / "module.yml").write_text(
        yaml.safe_dump(
            {
                "name": name,
                "version": "0.90.0",
                "derivation": {"wiring_projections": list(projections)},
            },
            sort_keys=False,
        )
    )


def _url_include(prefix: str, target: str) -> dict[str, object]:
    return {
        "wiring_field": "url_includes",
        "derivation_type": "static",
        "expression": {"value": [[prefix, target]]},
    }


def _pre_home_url_include(prefix: str, target: str) -> dict[str, object]:
    return {
        "wiring_field": "pre_home_url_includes",
        "derivation_type": "static",
        "expression": {"value": [[prefix, target]]},
    }


class TestCheckCommandContext:
    """The command refuses a directory that is not a QuickScale project."""

    def test_not_in_project_directory(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(check, [])

            assert result.exit_code == 1
            assert "Not in a QuickScale project" in result.output
            assert "quickscale.yml" in result.output

    def test_help(self) -> None:
        runner = CliRunner()
        result = runner.invoke(check, ["--help"])

        assert result.exit_code == 0
        assert "Check the project's installed module wiring" in result.output

    def test_state_file_alone_is_a_project_marker(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            Path(".quickscale").mkdir()
            Path(".quickscale/state.yml").write_text('version: "1"\n')

            result = runner.invoke(check, [])

            assert result.exit_code == 0
            assert "No installed modules" in result.output

    def test_registered_at_the_cli_root(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            _project(Path.cwd())

            result = runner.invoke(cli, ["check"], prog_name="quickscale")

            assert result.exit_code == 0
            assert "No installed modules" in result.output


class TestCheckCommandUrlPrefixes:
    """The first check rule rejects overlapping module URL mounts."""

    def test_no_modules_passes(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            _project(Path.cwd())

            result = runner.invoke(check, [])

            assert result.exit_code == 0
            assert "No installed modules" in result.output

    def test_disjoint_prefixes_pass(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _module(project, "blog", _url_include("blog/", "blog.urls"))
            _module(project, "listings", _url_include("listings/", "listings.urls"))

            result = runner.invoke(check, [])

            assert result.exit_code == 0
            assert "Checked 2 installed modules" in result.output
            assert "URL prefixes do not overlap" in result.output

    def test_same_prefix_with_different_targets_is_rejected(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _module(project, "blog", _url_include("blog/", "blog.urls"))
            _module(project, "cms", _url_include("blog/", "cms.urls"))

            result = runner.invoke(check, [])

            assert result.exit_code == 1
            assert "Module URL prefix overlap detected" in result.output
            assert "modules 'blog' and 'cms'" in result.output
            assert "both mount URL prefix 'blog/'" in result.output

    def test_same_prefix_with_identical_targets_passes(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _module(project, "blog", _url_include("blog/", "shared.urls"))
            _module(project, "cms", _url_include("blog/", "shared.urls"))

            result = runner.invoke(check, [])

            assert result.exit_code == 0
            assert "URL prefixes do not overlap" in result.output

    def test_chain_plus_duplicate_pair_passes(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _module(
                project,
                "alpha",
                _url_include("shared/", "vendor.urls"),
                _url_include("shared/", "alpha.urls"),
            )
            _module(project, "beta", _url_include("shared/", "vendor.urls"))

            result = runner.invoke(check, [])

            assert result.exit_code == 0
            assert "URL prefixes do not overlap" in result.output

    def test_duplicate_pair_merges_across_buckets(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _module(
                project,
                "alpha",
                _pre_home_url_include("shared/", "vendor.urls"),
                _url_include("shared/", "alpha.urls"),
            )
            _module(project, "beta", _url_include("shared/", "vendor.urls"))

            result = runner.invoke(check, [])

            assert result.exit_code == 0
            assert "URL prefixes do not overlap" in result.output

    def test_nested_prefixes_are_rejected(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _module(project, "shop", _url_include("shop/", "shop.urls"))
            _module(project, "archive", _url_include("shop/archive/", "archive.urls"))

            result = runner.invoke(check, [])

            assert result.exit_code == 1
            assert "shop/" in result.output
            assert "shop/archive/" in result.output
            assert "overlapping URL prefixes" in result.output

    def test_one_module_may_chain_targets_under_one_prefix(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _module(
                project,
                "auth",
                {
                    "wiring_field": "url_includes",
                    "derivation_type": "static",
                    "expression": {
                        "value": [
                            ["accounts/", "allauth.urls"],
                            ["accounts/", "auth.urls"],
                        ]
                    },
                },
            )

            result = runner.invoke(check, [])

            assert result.exit_code == 0
            assert "URL prefixes do not overlap" in result.output

    def test_one_module_may_declare_one_prefix_in_both_buckets(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _module(
                project,
                "orgs",
                _pre_home_url_include("orgs/", "orgs.urls"),
                _url_include("orgs/", "orgs.urls"),
            )

            result = runner.invoke(check, [])

            assert result.exit_code == 0
            assert "URL prefixes do not overlap" in result.output

    def test_incomplete_module_directory_is_rejected(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            (project / "modules" / "broken").mkdir(parents=True)

            result = runner.invoke(check, [])

            assert result.exit_code == 1
            assert "Installed module manifest error" in result.output
            assert "module directory without module.yml" in result.output
            assert "'broken'" in result.output

    def test_invalid_manifest_is_rejected(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            module_dir = project / "modules" / "blog"
            module_dir.mkdir(parents=True)
            (module_dir / "module.yml").write_text("name: blog\n")

            result = runner.invoke(check, [])

            assert result.exit_code == 1
            assert "Installed module manifest error" in result.output
