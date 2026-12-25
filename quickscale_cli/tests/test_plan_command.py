"""Tests for quickscale plan command"""

import os
import shlex
import quickscale_cli.commands._plan_shared as _plan_shared
import quickscale_cli.commands._plan_new_project as _plan_new_project
import pathlib as _pathlib
from pathlib import Path
from unittest.mock import Mock

import click
import pytest
from click.testing import CliRunner

from quickscale_cli.commands.plan_command import (
    plan,
)
from quickscale_core.contracts.module_catalog import get_discovered_module_entries


class TestPlanCommandBasic:
    """Basic tests for plan command"""

    def test_plan_with_invalid_project_name(self):
        """Test plan command with invalid project name"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(plan, ["123invalid"])

            assert result.exit_code == 2
            assert "not a valid project slug" in result.output

    def test_plan_without_project_slug_aborts_with_usage(self):
        """A bare plan invocation names the missing slug and shows usage."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(plan, [])

            assert result.exit_code == 2
            assert "PROJECT_SLUG is required" in result.output
            assert "Usage examples" in result.output

    @pytest.mark.parametrize(
        ("package", "message"),
        [
            ("", "Package name cannot be empty"),
            ("1bad", "must be a valid Python identifier"),
            ("class", "Python keyword"),
            ("BadName", "must start with a lowercase letter"),
            ("django", "reserved package name"),
            ("tests", "reserved package name"),
            ("json", "reserved package name"),
            ("asgiref", "reserved package name"),
            ("sqlparse", "reserved package name"),
            ("yaml", "reserved package name"),
            ("pytest_django", "reserved package name"),
            ("staticfiles", "collides with a generated project path"),
            ("modules", "collides with a generated project path"),
            ("htmlcov", "collides with a generated project path"),
            ("makefile", "collides with a generated project path"),
            ("quickscale_core", "reserved package name"),
            ("quickscale_ui", "reserved package name"),
            ("quickscale_modules_orgs", "reserved package name"),
            ("frontend", "collides with a generated project path"),
        ],
    )
    def test_plan_rejects_invalid_explicit_package(self, package, message):
        """Each invalid --package value is refused before any prompting."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(plan, ["myapp", "--package", package])

            assert result.exit_code == 2
            assert message in result.output
            assert not os.path.exists("myapp/quickscale.yml")

    def test_plan_help(self):
        """Test plan command help output"""
        runner = CliRunner()
        result = runner.invoke(plan, ["--help"])

        assert result.exit_code == 0
        assert "Create or update a project configuration" in result.output
        assert "--output" in result.output
        assert "--add" in result.output
        assert "--reconfigure" in result.output

    def test_plan_help_shows_named_add_form(self):
        """Help names the one-module --add form beside the bare picker."""
        from quickscale_cli.main import cli

        runner = CliRunner()
        result = runner.invoke(cli, ["plan", "--help"], prog_name="quickscale")

        assert result.exit_code == 0
        assert "one module name" in " ".join(result.output.split())
        assert "quickscale plan --add blog" in result.output

    def test_plan_creates_directory_structure(self):
        """Test that plan creates the project directory with quickscale.yml"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Provide input: theme (1), modules (skip), docker start/build, create_superuser (n), save (y)
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\n1\n\ny\ny\nn\ny\n",
            )

            assert result.exit_code == 0
            assert os.path.exists("myapp/quickscale.yml")
            assert "Configuration saved" in result.output
            assert result.output.splitlines()[-1].strip() == (
                "cd ./myapp && quickscale apply"
            )

    @pytest.mark.parametrize(
        "output",
        [
            "custom/config.yml",
            "myapp/selected config.yml",
            "nested/myapp/quickscale.yml",
        ],
    )
    def test_plan_with_output_option(self, output):
        """Apply guidance names exactly the saved file as one shell argument."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(
                plan,
                ["myapp", "--output", output],
                input="\n1\n\ny\ny\nn\ny\n",
            )

            assert result.exit_code == 0
            assert Path(output).is_file()
            assert shlex.split(result.output.splitlines()[-1]) == [
                "quickscale",
                "apply",
                output,
            ]

    def test_plan_with_option_shaped_output_filename(self):
        """Apply guidance keeps an option-shaped filename positional."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(plan, ["myapp", "--output=-custom.yml", "--yes"])

            assert result.exit_code == 0
            assert Path("-custom.yml").is_file()
            assert shlex.split(result.output.splitlines()[-1]) == [
                "quickscale",
                "apply",
                "--",
                "-custom.yml",
            ]

    @pytest.mark.parametrize(
        ("mode", "answers"),
        [("--add", "auth\ny\n"), ("--reconfigure", "n\nn\ny\n")],
    )
    def test_existing_project_guidance_keeps_default(self, mode, answers, monkeypatch):
        """An existing project applies the canonical config in its own directory."""
        runner = CliRunner()
        with runner.isolated_filesystem(), monkeypatch.context() as cwd:
            assert runner.invoke(plan, ["myapp", "--yes"]).exit_code == 0
            cwd.chdir("myapp")
            result = runner.invoke(plan, [mode], input=answers)

            assert result.exit_code == 0
            assert Path("quickscale.yml").is_file()
            assert shlex.split(result.output.splitlines()[-1], comments=True) == [
                "quickscale",
                "apply",
            ]

    def test_plan_existing_file_no_overwrite(self):
        """Test plan command when file exists and user declines overwrite"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs("myapp", exist_ok=True)
            with open("myapp/quickscale.yml", "w") as f:
                f.write("existing content")

            result = runner.invoke(
                plan,
                ["myapp"],
                input="\nn\n",  # Default package, then don't overwrite
            )

            assert result.exit_code != 0
            assert "Aborted" in result.output

    def test_plan_existing_file_overwrite(self):
        """Test plan command when file exists and user confirms overwrite"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs("myapp", exist_ok=True)
            with open("myapp/quickscale.yml", "w") as f:
                f.write("existing content")

            # y (overwrite), 1 (theme), empty (no modules), y,y,n (docker), y (save)
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\ny\n1\n\ny\ny\nn\ny\n",
            )

            assert result.exit_code == 0
            assert os.path.exists("myapp/quickscale.yml")


class TestPlanThemeSelection:
    """Tests for theme selection in plan command"""

    def test_plan_selects_default_theme(self):
        """Test that pressing Enter selects default showcase_react theme"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Empty input for theme selection (default), no modules, docker defaults, save
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\n\n\ny\ny\nn\ny\n",
            )

            assert result.exit_code == 0
            assert "Django templates with declared React islands" in result.output
            assert "React + TypeScript + shadcn/ui" not in result.output

            with open("myapp/quickscale.yml") as f:
                content = f.read()
            assert "showcase_react" in content

    def test_plan_selects_theme_by_number(self):
        """Test selecting theme by number"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Select theme 1 (showcase_react), no modules, docker defaults, save
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\n1\n\ny\ny\nn\ny\n",
            )

            assert result.exit_code == 0

            with open("myapp/quickscale.yml") as f:
                content = f.read()
            assert "showcase_react" in content

    def test_plan_selects_theme_by_name(self):
        """Test selecting theme by name"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Select theme by name, no modules, docker defaults, save
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\nshowcase_react\n\ny\ny\nn\ny\n",
            )

            assert result.exit_code == 0

            with open("myapp/quickscale.yml") as f:
                content = f.read()
            assert "showcase_react" in content


class TestPlanModuleSelection:
    """Tests for module selection in plan command"""

    def test_plan_no_modules_selected(self):
        """Test plan with no modules selected"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Select default theme, empty modules, docker defaults, save
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\n1\n\ny\ny\nn\ny\n",
            )

            assert result.exit_code == 0

            with open("myapp/quickscale.yml") as f:
                content = f.read()
            # Should not have modules section or it should be empty
            assert (
                "modules:" not in content
                or "modules: {}" in content
                or "modules:\n" not in content
            )

    def test_plan_single_module_by_number(self):
        """Test selecting a single module by number"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Select theme 1, module 2 (auth — alpha-sorted), docker defaults, save
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\n1\n2\ny\ny\nn\ny\n",
            )

            assert result.exit_code == 0

            with open("myapp/quickscale.yml") as f:
                content = f.read()
            assert "auth:" in content

    def test_plan_analytics_without_host_is_refused(self):
        """Selecting analytics without a host refuses instead of writing defaults"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Theme 1, module 1 (analytics), docker defaults, save: enabled
            # analytics with no configured host is refused at plan time.
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\n1\n1\ny\ny\nn\ny\n",
            )

            assert result.exit_code == 1
            assert "posthog_host" in result.output
            assert not Path("myapp/quickscale.yml").exists()

    def test_plan_multiple_modules_by_numbers(self):
        """Test selecting multiple modules by comma-separated numbers"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Select theme 1, modules 2,3 (auth, backups — alpha-sorted), save
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\n1\n2,3\ny\ny\nn\ny\n",
            )

            assert result.exit_code == 0

            with open("myapp/quickscale.yml") as f:
                content = f.read()
            assert "auth:" in content
            assert "backups:" in content

    def test_deleted_teams_is_hidden_by_default(self):
        """Billing should be visible by default while the deleted teams module stays hidden."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\n1\n\ny\ny\nn\n",
            )

            billing_description = next(
                entry.description
                for entry in get_discovered_module_entries()
                if entry.name == "billing"
            )
            assert f"billing - {billing_description}" in result.output
            assert "teams - Multi-tenancy and team management" not in result.output

    def test_experimental_modules_visible_with_flag(self):
        """Discovered modules are all shipped; the deleted teams module stays hidden."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(
                plan,
                ["myapp", "--include-experimental"],
                input="\n1\n\ny\ny\nn\nn\n",
            )

            billing_description = next(
                entry.description
                for entry in get_discovered_module_entries()
                if entry.name == "billing"
            )
            assert f"billing - {billing_description}" in result.output
            # Deleted modules are not discovered and never visible.
            assert "teams" not in result.output

    def test_billing_can_be_selected_with_flag(self):
        """Billing should write into config when selected from the picker."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(
                plan,
                ["myapp", "--include-experimental"],
                input="\n1\nbilling\ny\ny\nn\ny\n",
            )

            assert result.exit_code == 0
            with open("myapp/quickscale.yml") as f:
                content = f.read()
            assert "billing:" in content

    def test_teams_cannot_be_selected_with_flag(self):
        """The deleted teams module is not in the discovered catalog and cannot be selected."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # "teams" is not a discovered module; the error loop re-prompts and
            # an empty selection falls through to no modules.
            result = runner.invoke(
                plan,
                ["myapp", "--include-experimental"],
                input="\n1\nteams\n\ny\ny\nn\ny\n",
            )

            assert result.exit_code == 0
            assert "Unknown module" in result.output
            with open("myapp/quickscale.yml") as f:
                content = f.read()
            assert "teams:" not in content


class TestPlanDockerConfiguration:
    """Tests for Docker configuration in plan command"""

    def test_plan_docker_both_enabled(self):
        """Test plan with Docker start and build enabled"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Select theme 1, no modules, docker start/build, create_superuser (n), save
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\n1\n\ny\ny\nn\ny\n",
            )

            assert result.exit_code == 0

            with open("myapp/quickscale.yml") as f:
                content = f.read()
            assert "start: true" in content
            assert "build: true" in content
            assert "create_superuser: false" in content

    def test_plan_docker_create_superuser_enabled(self):
        """Test plan with create_superuser enabled"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\n1\n\ny\ny\ny\ny\n",
            )

            assert result.exit_code == 0

            with open("myapp/quickscale.yml") as f:
                content = f.read()
            assert "create_superuser: true" in content

    def test_plan_docker_disabled(self):
        """Test plan with Docker disabled"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Select theme 1, no modules, docker start (n), save
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\n1\n\nn\ny\n",
            )

            assert result.exit_code == 0

            with open("myapp/quickscale.yml") as f:
                content = f.read()
            assert "start: false" in content


class TestPlanConfigPreview:
    """Tests for configuration preview in plan command"""

    def test_plan_shows_preview(self):
        """Test that plan shows configuration preview before saving"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\n1\n\ny\ny\nn\ny\n",
            )

            assert "Configuration Preview" in result.output
            assert "version:" in result.output
            assert "project:" in result.output

    def test_plan_cancel_after_preview(self):
        """Test canceling after seeing preview"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Select theme 1, no modules, docker defaults, DON'T save
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\n1\n\ny\ny\nn\nn\n",
            )

            assert result.exit_code != 0
            assert "Cancelled" in result.output
            assert not os.path.exists("myapp/quickscale.yml")


class TestPlanYamlValidation:
    """Tests for YAML output validation"""

    def test_plan_generates_valid_yaml(self):
        """Test that plan generates valid YAML that can be parsed"""
        from quickscale_core.schema.config_schema import validate_config

        runner = CliRunner()
        with runner.isolated_filesystem():
            # Theme 1 is showcase_react (default), module 2 is auth (alpha-sorted)
            result = runner.invoke(
                plan,
                ["myapp"],
                input="\n1\n2\ny\ny\nn\ny\n",
            )

            assert result.exit_code == 0

            with open("myapp/quickscale.yml") as f:
                content = f.read()

            # Should be valid config
            config = validate_config(content)
            assert config.project.slug == "myapp"
            assert config.project.theme == "showcase_react"
            assert "auth" in config.modules


class TestFacadePatchTargets:
    """The facade keeps patch targets effective across the split modules."""

    def test_patched_applied_modules_flows_through_collect(self, monkeypatch):
        """Patching the facade helper reaches callers in private modules."""
        monkeypatch.setattr(
            _plan_shared,
            "_get_applied_modules",
            lambda project_path: ["auth"],
        )

        assert _plan_shared._collect_existing_modules(Path("."), None) == ["auth"]

    def test_patched_package_validator_flows_through_resolver(self, monkeypatch):
        """Patching the facade validator reaches callers in private modules."""
        rejected: list[str] = []

        def reject(package_name: str) -> None:
            rejected.append(package_name)
            raise ValueError("rejected by patch")

        monkeypatch.setattr(_plan_new_project, "_validate_package_name", reject)

        with pytest.raises(click.BadParameter):
            _plan_new_project._resolve_project_package("myapp", "valid_package")

        assert rejected == ["valid_package"]

    def test_resolver_accepts_distinct_package_for_scaffold_slug(self):
        """The slug keeps its constraints; the resolved package is checked."""
        assert (
            _plan_new_project._resolve_project_package("frontend", "backend_app")
            == "backend_app"
        )

    def test_resolver_rejects_inferred_scaffold_package(self):
        """An omitted --package still checks the slug-derived default."""
        with pytest.raises(click.Abort):
            _plan_new_project._resolve_project_package(
                "frontend", None, non_interactive=True
            )

    def test_patched_path_cwd_flows_through_planner(self, monkeypatch, tmp_path):
        """Patching the facade Path binding reaches cwd access in private modules."""

        class PatchedPath(Path):
            @classmethod
            def cwd(cls):
                return tmp_path

        monkeypatch.setattr(_pathlib, "Path", PatchedPath)

        result = _plan_new_project._determine_output_path_for_plan("myapp", None)

        assert result == tmp_path / "myapp" / "quickscale.yml"

    def test_patched_path_construction_flows_through_planner(self, monkeypatch):
        """Patching the facade Path binding reaches construction in private modules."""
        sentinel = Path("/tmp/patched-output.yml")
        mock_path = Mock(return_value=sentinel)
        monkeypatch.setattr(_pathlib, "Path", mock_path)

        result = _plan_new_project._determine_output_path_for_plan(
            "myapp", "custom.yml"
        )

        mock_path.assert_called_once_with("custom.yml")
        assert result is sentinel
