"""Tests for the public check command surface."""

from __future__ import annotations

from pathlib import Path

import yaml
from click.testing import CliRunner

from quickscale_cli.commands.check_command import check
from quickscale_cli.main import cli
from quickscale_core.generator.kit_styles import render_kit_styles


def _project(project: Path) -> None:
    """Give the isolated directory the minimal QuickScale project markers."""
    (project / "quickscale.yml").write_text('version: "1"\n')


def _module(
    project: Path,
    name: str,
    *projections: dict[str, object],
    islands: list[dict[str, str]] | None = None,
    declared_name: str | None = None,
) -> Path:
    """Write one embedded module manifest under ``modules/<name>/``."""
    module_dir = project / "modules" / name
    module_dir.mkdir(parents=True)
    payload: dict[str, object] = {
        "name": declared_name or name,
        "version": "0.90.0",
        "derivation": {"wiring_projections": list(projections)},
    }
    if islands is not None:
        payload["islands"] = islands
    (module_dir / "module.yml").write_text(yaml.safe_dump(payload, sort_keys=False))
    return module_dir


def _url_include(prefix: str, target: str) -> dict[str, object]:
    return {
        "wiring_field": "url_includes",
        "derivation_type": "static",
        "expression": {"value": [[prefix, target]]},
    }


def _kit_stylesheet(project: Path, stamp_version: str) -> None:
    """Write the managed kit stylesheet with the requested version stamp."""
    path = project / "frontend" / "src" / "quickscaleUi.css"
    path.parent.mkdir(parents=True)
    path.write_text(render_kit_styles(stamp_version), encoding="utf-8")


def _fake_project_python(project: Path, version: str | None) -> None:
    """Install a fake project interpreter that reports *version*.

    ``None`` makes it behave like a project whose environment lacks the kit
    distribution (exit 3).
    """
    bin_dir = project / ".venv" / "bin"
    bin_dir.mkdir(parents=True)
    script = bin_dir / "python"
    if version is None:
        script.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
    else:
        script.write_text(f'#!/bin/sh\nprintf "%s\\n" "{version}"\n', encoding="utf-8")
    script.chmod(0o755)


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
        assert (
            "Check installed module wiring and the managed UI kit stylesheet"
            in result.output
        )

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


class TestCheckCommandIslands:
    """The check command validates island declarations across installed modules."""

    def _write_entry(self, module_dir: Path, entry: str) -> None:
        path = module_dir / entry
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("export {};\n")

    def test_valid_island_declaration_passes(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            module_dir = _module(
                project,
                "blog",
                islands=[{"tag": "qs-blog-feed", "entry": "islands/feed.tsx"}],
            )
            self._write_entry(module_dir, "islands/feed.tsx")

            result = runner.invoke(check, [])

            assert result.exit_code == 0
            assert "Checked 1 declared island" in result.output
            assert "tags are unique and entry files resolve" in result.output

    def test_missing_entry_file_is_rejected(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _module(
                project,
                "blog",
                islands=[{"tag": "qs-blog-feed", "entry": "islands/feed.tsx"}],
            )

            result = runner.invoke(check, [])

            assert result.exit_code == 1
            assert "Island entry file not found" in result.output
            assert "modules/blog/islands/feed.tsx" in result.output
            assert "tag 'qs-blog-feed'" in result.output

    def test_duplicate_tag_across_modules_is_rejected(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            first = _module(
                project,
                "blog-a",
                declared_name="blog",
                islands=[{"tag": "qs-blog-feed", "entry": "islands/feed.tsx"}],
            )
            second = _module(
                project,
                "blog-b",
                declared_name="blog",
                islands=[{"tag": "qs-blog-feed", "entry": "islands/feed.tsx"}],
            )
            self._write_entry(first, "islands/feed.tsx")
            self._write_entry(second, "islands/feed.tsx")

            result = runner.invoke(check, [])

            assert result.exit_code == 1
            assert "Module island tag conflict detected" in result.output
            assert (
                "modules 'blog-a' and 'blog-b' both declare island tag "
                "'qs-blog-feed'" in result.output
            )

    def test_tag_without_module_prefix_is_rejected_at_load(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _module(
                project,
                "blog",
                islands=[{"tag": "qs-crm-feed", "entry": "islands/feed.tsx"}],
            )

            result = runner.invoke(check, [])

            assert result.exit_code == 1
            assert "Installed module manifest error" in result.output
            assert "must start with 'qs-blog-'" in result.output

    def test_escaping_entry_is_rejected_at_load(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _module(
                project,
                "blog",
                islands=[{"tag": "qs-blog-feed", "entry": "../feed.tsx"}],
            )

            result = runner.invoke(check, [])

            assert result.exit_code == 1
            assert "Installed module manifest error" in result.output
            assert "no empty, '.' or '..' segment" in result.output


class TestCheckCommandKitStylesheet:
    """The second check rule compares the managed kit stamp with the project env."""

    def test_matching_stamp_passes(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _kit_stylesheet(project, "9.9.9")
            _fake_project_python(project, "9.9.9")

            result = runner.invoke(check, [])

            assert result.exit_code == 0
            assert "UI kit stylesheet stamp matches quickscale-ui v9.9.9" in (
                result.output
            )

    def test_project_environment_wins_over_the_cli_environment(self) -> None:
        """The stamp is compared with the project's kit, not the CLI's."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _kit_stylesheet(project, "9.9.9")
            _fake_project_python(project, "9.9.9")

            result = runner.invoke(check, [])

            assert result.exit_code == 0
            assert "v9.9.9" in result.output

    def test_stale_stamp_is_rejected(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _kit_stylesheet(project, "0.0.0-stale")
            _fake_project_python(project, "9.9.9")

            result = runner.invoke(check, [])

            assert result.exit_code == 1
            assert "managed UI kit stylesheet is out of date" in result.output
            assert "is stamped v0.0.0-stale" in result.output
            assert "installed quickscale-ui is v9.9.9" in result.output
            assert "quickscale apply" in result.output

    def test_unstamped_stylesheet_is_rejected(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            path = project / "frontend" / "src" / "quickscaleUi.css"
            path.parent.mkdir(parents=True)
            path.write_text("/* hand edited */\n", encoding="utf-8")
            _fake_project_python(project, "9.9.9")

            result = runner.invoke(check, [])

            assert result.exit_code == 1
            assert "carries no version stamp" in result.output

    def test_absent_stylesheet_is_skipped(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)

            result = runner.invoke(check, [])

            assert result.exit_code == 0
            assert "UI kit stylesheet stamp" not in result.output

    def test_missing_kit_distribution_is_skipped(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _kit_stylesheet(project, "0.0.0-any")
            _fake_project_python(project, None)

            result = runner.invoke(check, [])

            assert result.exit_code == 0
            assert "UI kit stylesheet stamp" not in result.output

    def test_poetry_lookup_ignores_an_ambient_virtualenv(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        """Poetry discovery scrubs the caller's active environment."""
        project = tmp_path / "project"
        project.mkdir()
        _project(project)
        _kit_stylesheet(project, "8.8.8")
        env_dir = tmp_path / "project-env"
        (env_dir / "bin").mkdir(parents=True)
        python = env_dir / "bin" / "python"
        python.write_text('#!/bin/sh\nprintf "%s\\n" "8.8.8"\n', encoding="utf-8")
        python.chmod(0o755)
        poetry = tmp_path / "poetry"
        poetry.write_text(
            "#!/bin/sh\n"
            'if [ -n "${VIRTUAL_ENV:-}" ] || [ -n "${POETRY_ACTIVE:-}" ] || '
            '[ -n "${PYTHONPATH:-}" ]; then exit 9; fi\n'
            f'printf "%s\\n" "{env_dir}"\n',
            encoding="utf-8",
        )
        poetry.chmod(0o755)
        import quickscale_cli.commands.check_command as check_command

        monkeypatch.setattr(check_command.shutil, "which", lambda _name: str(poetry))
        monkeypatch.setenv("VIRTUAL_ENV", "/ambient/venv")
        monkeypatch.setenv("POETRY_ACTIVE", "1")
        monkeypatch.setenv("PYTHONPATH", "/ambient/python")
        monkeypatch.chdir(project)

        result = CliRunner().invoke(check, [])

        assert result.exit_code == 0, result.output
        assert "v8.8.8" in result.output

    def test_broken_project_interpreter_is_reported(self) -> None:
        runner = CliRunner()
        with runner.isolated_filesystem():
            project = Path.cwd()
            _project(project)
            _kit_stylesheet(project, "9.9.9")
            bin_dir = project / ".venv" / "bin"
            bin_dir.mkdir(parents=True)
            script = bin_dir / "python"
            script.write_text("#!/bin/sh\necho broken >&2\nexit 4\n", encoding="utf-8")
            script.chmod(0o755)

            result = runner.invoke(check, [])

            assert result.exit_code == 1
            assert "Unable to query the project environment" in result.output
            assert "broken" in result.output
