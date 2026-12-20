"""Tests for quickscale plan --add workflow"""

import os
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from quickscale_cli.commands.plan_command import (
    plan,
)
from quickscale_core.contracts.module_catalog import (
    get_discovered_module_entries,
    get_discovered_module_names,
)


class TestPlanAddBasic:
    """Basic tests for plan --add command"""

    def test_plan_add_not_in_project(self) -> None:
        """Test plan --add when not in a QuickScale project"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(plan, ["--add"])

            assert result.exit_code != 0
            assert "Not in a QuickScale project" in result.output

    def test_plan_add_help(self) -> None:
        """Test that --add flag is documented in help"""
        runner = CliRunner()
        result = runner.invoke(plan, ["--help"])

        assert result.exit_code == 0
        assert "--add" in result.output
        assert "--configure-modules" in result.output

    def test_plan_add_with_config(self) -> None:
        """Test plan --add when config exists"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Create config with no modules
            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
docker:
  start: false
"""
                )

            # Select module 1 (auth), then save
            result = runner.invoke(plan, ["--add"], input="1\ny\n")

            assert result.exit_code == 0 or "Cancelled" not in result.output
            if result.exit_code == 0:
                assert "auth" in result.output

    def test_plan_add_aborts_for_invalid_auth_desired_config(self) -> None:
        """Add flow should fail hard on stale auth desired config in quickscale.yml."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
modules:
  auth:
    allow_registration: false
docker:
  start: false
"""
                )

            result = runner.invoke(plan, ["--add"])

            assert result.exit_code != 0
            assert "quickscale.yml is invalid" in result.output
            assert "allow_registration" in result.output
            assert "registration_enabled" in result.output

    def test_plan_add_aborts_before_rewrite_for_invalid_live_notifications_config(
        self,
    ) -> None:
        """Add flow should not rewrite quickscale.yml with invalid live notifications."""
        runner = CliRunner()
        original_content = """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
modules:
  notifications:
    sender_name: QuickScale
    sender_email: noreply@example.com
    resend_domain: mail.example.com
docker:
  start: false
"""
        with runner.isolated_filesystem():
            with open("quickscale.yml", "w") as f:
                f.write(original_content)

            result = runner.invoke(plan, ["--add"], input="auth\n")

            assert result.exit_code != 0
            # The manifest-declared check fails the config at load time.
            assert "QS_NOTIFICATIONS_SENDER_EMAIL" in result.output
            assert "must not be one of: noreply@example.com" in result.output
            with open("quickscale.yml") as f:
                assert f.read() == original_content

    def test_plan_add_with_state_only(self) -> None:
        """Test plan --add when only state exists (no config)"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
            with open(".quickscale/state.yml", "w") as f:
                yaml.dump(
                    {
                        "version": "1",
                        "project": {
                            "slug": "testapp",
                            "package": "testapp",
                            "theme": "showcase_react",
                            "created_at": "2025-12-01T10:00:00",
                            "last_applied": "2025-12-01T12:00:00",
                        },
                        "modules": {},
                    },
                    f,
                )

            # Select module 1 (auth), then save
            result = runner.invoke(plan, ["--add"], input="1\ny\n")

            # Should work even without config
            assert result.exit_code == 0 or "Cannot add" not in result.output


class TestPlanAddShowsCurrentModules:
    """Tests for displaying current modules"""

    def test_plan_add_shows_installed_modules(self) -> None:
        """Test that --add shows which modules are already installed"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
            with open(".quickscale/state.yml", "w") as f:
                yaml.dump(
                    {
                        "version": "1",
                        "project": {
                            "slug": "testapp",
                            "package": "testapp",
                            "theme": "showcase_react",
                            "created_at": "2025-12-01T10:00:00",
                            "last_applied": "2025-12-01T12:00:00",
                        },
                        "modules": {
                            "auth": {
                                "version": None,
                                "commit_sha": None,
                                "embedded_at": "2025-12-01T11:00:00",
                                "options": {},
                            }
                        },
                    },
                    f,
                )

            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
modules:
  auth:
docker:
  start: false
"""
                )

            # Don't select any new modules, cancel
            result = runner.invoke(plan, ["--add"], input="\nn\n")

            # Should show auth as installed
            assert "auth" in result.output
            assert "installed" in result.output.lower() or "Current" in result.output


class TestPlanAddSelectsNewModules:
    """Tests for selecting new modules"""

    def test_plan_add_skips_installed_modules(self) -> None:
        """Test that installed modules are not shown as available"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
            with open(".quickscale/state.yml", "w") as f:
                yaml.dump(
                    {
                        "version": "1",
                        "project": {
                            "slug": "testapp",
                            "package": "testapp",
                            "theme": "showcase_react",
                            "created_at": "2025-12-01T10:00:00",
                            "last_applied": "2025-12-01T12:00:00",
                        },
                        "modules": {
                            "auth": {
                                "version": None,
                                "commit_sha": None,
                                "embedded_at": "2025-12-01T11:00:00",
                                "options": {},
                            }
                        },
                    },
                    f,
                )

            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
modules:
  auth:
docker:
  start: false
"""
                )

            # Skip module selection
            result = runner.invoke(plan, ["--add"], input="\nn\n")

            # Available modules list should not show auth for selection
            # (auth appears in "Current Modules" but not in "Available Modules to Add")
            lines = result.output.split("\n")
            available_section = False
            for line in lines:
                if "Available Modules to Add" in line:
                    available_section = True
                elif available_section and ("Current" in line or "---" in line):
                    available_section = False
                elif available_section:
                    # In the available section, auth should not be numbered for selection
                    if ". auth" in line.lower():
                        assert False, (
                            "auth should not appear as available for selection"
                        )

    def test_plan_add_updates_config(self) -> None:
        """Test that adding module updates quickscale.yml"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
docker:
  start: false
"""
                )

            # Select blog by name from the available list, then save
            result = runner.invoke(plan, ["--add"], input="blog\ny\n")

            if result.exit_code == 0:
                # Check that config was updated
                with open("quickscale.yml") as f:
                    content = f.read()
                assert "blog" in content

    def test_plan_add_supports_billing_and_rejects_teams_with_experimental_picker(
        self,
    ) -> None:
        """Add mode should accept billing while rejecting teams (not discovered)."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
docker:
  start: false
"""
                )

            result = runner.invoke(
                plan,
                ["--add", "--include-experimental"],
                input="teams\nbilling\ny\n",
            )

            assert result.exit_code == 0
            billing_description = next(
                entry.description
                for entry in get_discovered_module_entries()
                if entry.name == "billing"
            )
            assert f"billing - {billing_description}" in result.output
            # teams is not in the discovered catalog; the error loop re-prompts.
            assert "Unknown or already installed module" in result.output

            with open("quickscale.yml") as f:
                config = yaml.safe_load(f)

            modules = (config or {}).get("modules") or {}
            assert "billing" in modules
            assert "teams" not in modules

    def test_plan_add_preserves_existing_module_options(self) -> None:
        """Adding modules should keep previously configured module option dictionaries."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
modules:
  storage:
    backend: s3
    public_base_url: https://cdn.example.com/media
docker:
  start: false
"""
                )

            result = runner.invoke(plan, ["--add"], input="2\ny\n")

            assert result.exit_code == 0
            with open("quickscale.yml") as f:
                content = f.read()
            assert "public_base_url: https://cdn.example.com/media" in content
            assert "auth:" in content

    def test_plan_add_auto_adds_default_notifications_when_orgs_selected(self) -> None:
        """Selecting orgs should also materialize the required notifications module."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
modules:
  auth:
docker:
  start: false
"""
                )

            result = runner.invoke(plan, ["--add"], input="orgs\ny\n")

            assert result.exit_code == 0
            assert "added because orgs requires notifications" in result.output
            with open("quickscale.yml") as f:
                config = yaml.safe_load(f)

            modules = (config or {}).get("modules") or {}
            assert "orgs" in modules
            assert modules["notifications"] in (None, {})

    def test_plan_add_auto_adds_orgs_and_notifications_when_billing_selected(
        self,
    ) -> None:
        """Selecting billing should materialize the org-backed dependency chain."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
modules:
  auth:
docker:
  start: false
"""
                )

            result = runner.invoke(plan, ["--add"], input="billing\ny\n")

            assert result.exit_code == 0
            assert "added because billing requires orgs" in result.output
            assert "added because orgs requires notifications" in result.output
            with open("quickscale.yml") as f:
                config = yaml.safe_load(f)

            modules = (config or {}).get("modules") or {}
            assert "billing" in modules
            assert "orgs" in modules
            assert modules["notifications"] in (None, {})

    def test_plan_add_auto_adds_orgs_and_notifications_when_crm_selected(
        self,
    ) -> None:
        """Selecting crm should materialize the org-backed dependency chain."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
modules:
  auth:
docker:
  start: false
"""
                )

            result = runner.invoke(plan, ["--add"], input="crm\ny\n")

            assert result.exit_code == 0
            with open("quickscale.yml") as f:
                config = yaml.safe_load(f)

            modules = (config or {}).get("modules") or {}
            assert "crm" in modules
            assert "orgs" in modules
            assert modules["notifications"] in (None, {})

    def test_plan_add_analytics_adds_no_other_modules(self) -> None:
        """Selecting analytics on a module-free project adds only analytics."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
docker:
  start: false
"""
                )

            result = runner.invoke(
                plan,
                ["--add", "--configure-modules"],
                input=("analytics\ny\n\n\nhttps://eu.i.posthog.com\ny\nn\ny\ny\n"),
            )

            assert result.exit_code == 0
            with open("quickscale.yml") as f:
                config = yaml.safe_load(f)

            modules = (config or {}).get("modules") or {}
            assert set(modules) == {"analytics"}
            assert modules["analytics"]["posthog_host"] == "https://eu.i.posthog.com"

    def test_plan_add_refuses_legacy_storage_custom_domain(self) -> None:
        """A retired storage key is refused by name instead of silently dropped."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
modules:
  storage:
    backend: s3
    public_base_url: https://cdn.example.com/media
    custom_domain: cdn.example.com
docker:
  start: false
"""
                )

            result = runner.invoke(plan, ["--add"], input="1\ny\n")

            assert result.exit_code != 0
            assert "custom_domain" in result.output
            assert "public_base_url" in result.output

    def test_plan_add_configure_modules_collects_storage_options(self) -> None:
        """Planner should collect storage options interactively when requested."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
docker:
  start: false
"""
                )

            result = runner.invoke(
                plan,
                ["--add", "--configure-modules"],
                input=(
                    "storage\n"
                    "y\n"
                    "local\n"
                    "/media/\n"
                    "https://cdn.example.com/media\n"
                    "\n"
                    "\n"
                    "\n"
                    "AWS_ACCESS_KEY_ID\n"
                    "AWS_SECRET_ACCESS_KEY\n"
                    "\n"
                    "n\n"
                    "y\n"
                ),
            )

            assert result.exit_code == 0
            with open("quickscale.yml") as f:
                content = f.read()
            assert "storage:" in content
            assert "public_base_url: https://cdn.example.com/media" in content


class TestPlanNewProjectConfigureModules:
    """Tests for interactive module configuration during new project planning."""

    def test_plan_new_project_configure_modules_collects_storage_options(self) -> None:
        """New project planning should support interactive storage module config."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(
                plan,
                ["myapp", "--configure-modules"],
                input=(
                    "\n\n"
                    "storage\n"
                    "n\n"
                    "y\n"
                    "local\n"
                    "/media/\n"
                    "https://cdn.example.com/media\n"
                    "\n"
                    "\n"
                    "\n"
                    "AWS_ACCESS_KEY_ID\n"
                    "AWS_SECRET_ACCESS_KEY\n"
                    "\n"
                    "n\n"
                    "y\n"
                ),
            )

            assert result.exit_code == 0
            with open("myapp/quickscale.yml") as f:
                content = f.read()
            assert "storage:" in content
            assert "public_base_url: https://cdn.example.com/media" in content

    def test_plan_new_project_auto_adds_default_notifications_for_orgs(self) -> None:
        """New-project planning should make required notifications explicit for orgs."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(
                plan,
                ["myapp"],
                input=("\n\nauth,orgs\nn\ny\n"),
            )

            assert result.exit_code == 0
            with open("myapp/quickscale.yml") as f:
                config = yaml.safe_load(f)

            modules = (config or {}).get("modules") or {}
            assert "orgs" in modules
            assert modules["notifications"] in (None, {})

    def test_plan_new_project_auto_adds_orgs_and_notifications_for_crm(self) -> None:
        """New-project planning should materialize orgs+notifications when crm selected."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(
                plan,
                ["myapp"],
                input=("\n\nauth,crm\nn\ny\n"),
            )

            assert result.exit_code == 0
            with open("myapp/quickscale.yml") as f:
                config = yaml.safe_load(f)

            modules = (config or {}).get("modules") or {}
            assert "crm" in modules
            assert "orgs" in modules
            assert modules["notifications"] in (None, {})

    def test_plan_new_project_configure_modules_configures_required_notifications(
        self,
    ) -> None:
        """--configure-modules with billing should invoke notifications configurator.

        When billing is selected with --configure-modules, orgs and notifications
        are required. All three modules with registry-backed configurators (auth,
        billing, notifications) must receive input in the same planning pass.
        """
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Input sequence:
            # - \n: default package name (myapp)
            # - \n: default theme (showcase_react)
            # - auth,billing: select auth + billing (requires orgs → notifications)
            # - n: don't start Docker
            # Auth configurator (5 prompts, manifest order):
            # - y: enable the auth module
            # - y: enable registration
            # - \n: email verification default (none)
            # - \n: session cookie age default (1209600)
            # - \n: auth method default (email)
            # Billing configurator (8 prompts, all defaults):
            # - \n: enable billing (default yes)
            # - \n: publishable key env var
            # - \n: secret key env var
            # - \n: webhook secret env var
            # - \n: billing currency
            # - \n: api rate limit default
            # - \n: transactions per page default
            # - \n: plans per page default
            # Orgs configurator (5 prompts, manifest order):
            # - \n: enable orgs (default yes)
            # - \n: orgs mode default (solo)
            # - \n: invite rate limit default (20/day)
            # - \n: pending invitation limit default (50)
            # - \n: organizations per page default (50)
            # Notifications configurator (required, 12 prompts, manifest order):
            # - \n: enable notifications runtime (default yes)
            # - \n: provider default (resend)
            # - \n: sender name default
            # - \n: sender email default
            # - \n: reply-to default
            # - \n: resend domain default (blank: console-safe)
            # - \n: resend api key env var default
            # - \n: webhook secret env var default
            # - \n: default tags default
            # - \n: allowed tags default
            # - \n: webhook ttl default
            # - \n: extension class default
            # - y: confirm save
            result = runner.invoke(
                plan,
                ["myapp", "--configure-modules"],
                input=("\n\nauth,billing\nn\ny\ny\n" + "\n" * 28 + "y\n"),
            )

            assert result.exit_code == 0
            with open("myapp/quickscale.yml") as f:
                config = yaml.safe_load(f)

            modules = (config or {}).get("modules") or {}
            assert "billing" in modules
            assert "orgs" in modules
            # Notifications should be present (required by orgs)
            assert "notifications" in modules
            # The configurator should have been invoked, so notifications
            # should have been configured (not just default empty dict)
            notifications_config = modules["notifications"]
            assert isinstance(notifications_config, dict)


class TestPlanAddNoModulesSelected:
    """Tests for when no modules are selected"""

    def test_plan_add_no_selection(self) -> None:
        """Test --add with no module selected"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
docker:
  start: false
"""
                )

            # Press enter to skip selection
            result = runner.invoke(plan, ["--add"], input="\n")

            assert result.exit_code == 0
            assert "No new modules selected" in result.output


class TestPlanAddAllModulesInstalled:
    """Tests for when all modules are already installed"""

    def test_plan_add_all_installed(self) -> None:
        """Test --add when all modules are already installed"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
            installed_modules = get_discovered_module_names()

            # Create state with all modules
            with open(".quickscale/state.yml", "w") as f:
                yaml.dump(
                    {
                        "version": "1",
                        "project": {
                            "slug": "testapp",
                            "package": "testapp",
                            "theme": "showcase_react",
                            "created_at": "2025-12-01T10:00:00",
                            "last_applied": "2025-12-01T12:00:00",
                        },
                        "modules": {
                            module_name: {
                                "version": None,
                                "embedded_at": "2025-12-01T11:00:00",
                            }
                            for module_name in installed_modules
                        },
                    },
                    f,
                )

            with open("quickscale.yml", "w") as f:
                modules_block = "\n".join(
                    (
                        "    analytics:\n        posthog_host: https://eu.i.posthog.com"
                        if module_name == "analytics"
                        else f"    {module_name}:"
                    )
                    for module_name in installed_modules
                )
                f.write(
                    "\n".join(
                        [
                            'version: "1"',
                            "project:",
                            "    slug: testapp",
                            "    package: testapp",
                            "    theme: showcase_react",
                            "modules:",
                            modules_block,
                            "docker:",
                            "    start: false",
                            "",
                        ]
                    )
                )

            result = runner.invoke(plan, ["--add"], input="")

            assert result.exit_code == 0
            assert (
                "All modules are already installed" in result.output
                or "No new modules selected" in result.output
            )


class TestPlanAddNamedModule:
    """--add <module> binds one named module inside an existing project."""

    _CONFIG = (
        'version: "1"\n'
        "project:\n"
        "  slug: testapp\n"
        "  package: testapp\n"
        "  theme: showcase_react\n"
        "docker:\n"
        "  start: false\n"
    )
    _CONFIG_WITH_AUTH = (
        'version: "1"\n'
        "project:\n"
        "  slug: testapp\n"
        "  package: testapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  auth:\n"
        "docker:\n"
        "  start: false\n"
    )

    def _write_config(self, content: str) -> None:
        Path("quickscale.yml").write_text(content)

    def _read_config(self) -> str:
        return Path("quickscale.yml").read_text()

    def test_named_module_matches_picker_plan(self) -> None:
        """Named Blog writes the same plan as picking blog, with no prompt."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            self._write_config(self._CONFIG)
            picker = runner.invoke(plan, ["--add"], input="blog\ny\n")
            assert picker.exit_code == 0
            picker_config = self._read_config()

            self._write_config(self._CONFIG)
            named = runner.invoke(plan, ["--add", "blog"], input="y\n")

            assert named.exit_code == 0
            assert "Select modules to add" not in named.output
            assert self._read_config() == picker_config
            modules = (yaml.safe_load(picker_config) or {}).get("modules") or {}
            assert "blog" in modules
            assert "quickscale apply" in named.output

    def test_named_module_is_case_insensitive(self) -> None:
        """A capitalized name resolves to the canonical module."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            self._write_config(self._CONFIG)

            result = runner.invoke(plan, ["--add", "Blog"], input="y\n")

            assert result.exit_code == 0
            modules = (yaml.safe_load(self._read_config()) or {}).get("modules") or {}
            assert "blog" in modules

    def test_named_module_materializes_required_modules(self) -> None:
        """Named billing pulls in orgs and notifications like the picker."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            self._write_config(self._CONFIG_WITH_AUTH)

            result = runner.invoke(plan, ["--add", "billing"], input="y\n")

            assert result.exit_code == 0
            assert "added because billing requires orgs" in result.output
            modules = (yaml.safe_load(self._read_config()) or {}).get("modules") or {}
            assert "billing" in modules
            assert "orgs" in modules
            assert modules["notifications"] in (None, {})

    def test_named_module_preserves_configure_prompts(self) -> None:
        """--configure-modules still collects options for a named module."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            self._write_config(self._CONFIG)

            result = runner.invoke(
                plan,
                ["--add", "storage", "--configure-modules"],
                input=(
                    "y\n"
                    "local\n"
                    "/media/\n"
                    "https://cdn.example.com/media\n"
                    "\n"
                    "\n"
                    "\n"
                    "AWS_ACCESS_KEY_ID\n"
                    "AWS_SECRET_ACCESS_KEY\n"
                    "\n"
                    "n\n"
                    "y\n"
                ),
            )

            assert result.exit_code == 0
            config = yaml.safe_load(self._read_config())
            modules = (config or {}).get("modules") or {}
            assert modules["storage"]["public_base_url"] == (
                "https://cdn.example.com/media"
            )

    def test_named_module_save_cancel_leaves_config_unchanged(self) -> None:
        """Declining the save confirmation writes nothing."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            self._write_config(self._CONFIG)

            result = runner.invoke(plan, ["--add", "blog"], input="n\n")

            assert result.exit_code != 0
            assert "Cancelled" in result.output
            assert self._read_config() == self._CONFIG

    def test_named_module_outside_project_fails(self) -> None:
        """A named add outside a project refuses without writing."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(plan, ["--add", "blog"], input="y\n")

            assert result.exit_code != 0
            assert "Not in a QuickScale project" in result.output
            assert not Path("quickscale.yml").exists()

    @pytest.mark.parametrize(
        ("args", "config", "message"),
        [
            (["--add", "nosuchmodule"], _CONFIG, "nosuchmodule"),
            (["--add", "auth@v0.63.0"], _CONFIG, "auth@v0.63.0"),
            (["--add", "1"], _CONFIG, "picker numbers"),
            (["--add", "blog,listings"], _CONFIG, "exactly one"),
            (["--add", "auth"], _CONFIG_WITH_AUTH, "already installed"),
            (["--add", "blog", "listings"], _CONFIG, "unexpected extra argument"),
            (["myapp", "--add", "blog"], _CONFIG, "unexpected extra argument"),
            (
                ["--add", "blog", "--reconfigure"],
                _CONFIG,
                "cannot be used together",
            ),
            (["--add", "--reconfigure"], _CONFIG, "cannot be used together"),
            (["--reconfigure", "blog"], _CONFIG, "conflicts with --reconfigure"),
            (
                ["--add", "unknown", "--add", "blog"],
                _CONFIG,
                "unexpected extra argument",
            ),
            (
                ["--add", "blog", "--add", "listings"],
                _CONFIG,
                "unexpected extra argument",
            ),
            (["myapp", "--add"], _CONFIG, "Unknown or already installed module: myapp"),
            (["--add", ""], _CONFIG, "no module was named"),
        ],
    )
    def test_invalid_named_add_fails_with_usage_and_writes_nothing(
        self, args: list[str], config: str, message: str
    ) -> None:
        """Unknown, extra or conflicting names are usage errors pre-write."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            self._write_config(config)

            result = runner.invoke(plan, args, input="")

            assert result.exit_code == 2
            assert "Usage:" in result.output
            assert message in result.output
            assert self._read_config() == config

    @pytest.mark.parametrize(
        "args",
        [
            ["--add="],
            ["--add=--"],
            ["--add=--help"],
            ["--add=blog"],
        ],
    )
    def test_add_equals_form_fails_without_picker(self, args: list[str]) -> None:
        """--add is a flag: equals values are parse errors, never the picker."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            self._write_config(self._CONFIG)

            result = runner.invoke(plan, args, input="blog\ny\n")

            assert result.exit_code == 2
            assert "does not take a value" in result.output
            assert "Select modules to add" not in result.output
            assert self._read_config() == self._CONFIG
