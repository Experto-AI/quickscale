"""Contract tests for the analytics module's manifest-owned configuration.

The analytics option defaults, normalization, and validation are declared in
``quickscale_modules/analytics/module.yml`` and enforced through the shared
manifest engine; its CLI configurator is the one generic manifest-driven
configurator.  These tests pin that contract and the operator-facing
behaviour it produces.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from quickscale_cli.commands.module_config import MODULE_CONFIGURATOR_REGISTRY
from quickscale_core.contracts.resolvers import (
    load_module_manifest_with_fallback,
    resolve_manifest_module_options,
)
from quickscale_core.manifest.option_validation import (
    collect_option_validation_issues,
    validate_module_options,
)

_EXPECTED_DEFAULTS: dict[str, object] = {
    "enabled": True,
    "provider": "posthog",
    "posthog_api_key_env_var": "POSTHOG_API_KEY",
    "posthog_host": "",
    "exclude_debug": True,
    "exclude_staff": False,
    "anonymous_by_default": True,
}


def _manifest():
    return load_module_manifest_with_fallback("analytics")


# ===========================================================================
# 1. Validation engine behaviour
# ===========================================================================


class TestAnalyticsValidation:
    """The shared engine enforces the manifest's declared constraints."""

    def test_defaults_require_a_host_when_enabled(self) -> None:
        """Enabled defaults carry no host, so validation refuses them loudly."""
        issues = collect_option_validation_issues(_manifest(), {})
        assert any(
            issue.option_name == "posthog_host" and "required" in issue.message
            for issue in issues
        )
        assert validate_module_options(_manifest(), {"enabled": False}) == []

    def test_unknown_provider_is_refused(self) -> None:
        issues = collect_option_validation_issues(_manifest(), {"provider": "segment"})
        assert any(
            issue.option_name == "provider" and "posthog" in issue.message
            for issue in issues
        )

    @pytest.mark.parametrize(
        "bad_value", ["ops-posthog-api-key", "1INVALID", "posthog api key"]
    )
    def test_invalid_env_var_names_are_refused(self, bad_value: str) -> None:
        for option_name in ("posthog_api_key_env_var",):
            issues = collect_option_validation_issues(
                _manifest(), {option_name: bad_value}
            )
            assert any(
                issue.option_name == option_name
                and "must match pattern" in issue.message
                for issue in issues
            )

    def test_blank_env_var_names_are_accepted(self) -> None:
        assert (
            validate_module_options(
                _manifest(),
                {"enabled": False, "posthog_api_key_env_var": ""},
            )
            == []
        )

    @pytest.mark.parametrize(
        "bad_value",
        [
            "https:///missing-host",
            "not a url",
            "https://example.com/path",
            "https://example.com:0",
            "https://example.com:65536",
            "https://app.posthog.com",
            "https://eu.posthog.com",
            "https://us.posthog.com",
            "https://us-assets.posthog.com",
            "https://eu-assets.posthog.com",
            "https://APP.PostHog.com",
            "https://Eu.Posthog.Com:443",
            "https://US.Posthog.Com",
            "https://eu.i.posthog.com:8443",
            "eu.i.posthog.com:8443",
            "https://eu-assets.i.posthog.com",
            "https://us-assets.i.posthog.com:443",
            "https://app.i.posthog.com",
            "http://eu.i.posthog.com",
            "http://us.i.posthog.com:80",
            "https://[::1]:8000",
            "https://[123]",
            "https://" + "a" * 64 + ".example.com",
            "https://" + "a" * 57 + ".i.posthog.com",
            "https://a.b.i.posthog.com",
            "https://ſ.example.com",
        ],
    )
    def test_invalid_hosts_are_refused(self, bad_value: str) -> None:
        issues = collect_option_validation_issues(
            _manifest(), {"posthog_host": bad_value}
        )
        assert any(
            issue.option_name == "posthog_host"
            and "must match pattern" in issue.message
            for issue in issues
        )

    def test_blank_host_is_required_only_when_enabled(self) -> None:
        """Blank is the unset sentinel: refused enabled, accepted disabled."""
        issues = collect_option_validation_issues(_manifest(), {"posthog_host": ""})
        assert any(
            issue.option_name == "posthog_host" and "required" in issue.message
            for issue in issues
        )
        assert (
            validate_module_options(_manifest(), {"enabled": False, "posthog_host": ""})
            == []
        )

    def test_blank_host_is_not_required_when_debug_excluded_at_startup(self) -> None:
        """Unknown DEBUG (plan) stays strict; a DEBUG runtime is exempt."""
        plan_issues = collect_option_validation_issues(
            _manifest(), {"posthog_host": ""}
        )
        assert any(
            issue.option_name == "posthog_host" and "required" in issue.message
            for issue in plan_issues
        )
        debug_issues = collect_option_validation_issues(
            _manifest(), {"posthog_host": ""}, debug=True
        )
        assert not any(issue.option_name == "posthog_host" for issue in debug_issues)
        live_issues = collect_option_validation_issues(
            _manifest(), {"posthog_host": ""}, debug=False
        )
        assert any(
            issue.option_name == "posthog_host" and "required" in issue.message
            for issue in live_issues
        )

    @pytest.mark.parametrize(
        "good_value",
        [
            "http://localhost:8000",
            "eu.i.posthog.com",
            "//eu.i.posthog.com",
            "https://" + "a" * 56 + ".i.posthog.com",
            "https://EU.I.POSTHOG.COM",
            "https://eu.i.posthog.com:443",
            "eu.i.posthog.com:443",
            "https://ap.i.posthog.com:8443",
        ],
    )
    def test_supported_host_forms_are_accepted(self, good_value: str) -> None:
        assert validate_module_options(_manifest(), {"posthog_host": good_value}) == []

    @pytest.mark.parametrize("bad_value", ["yes", 1, 0])
    def test_non_boolean_flags_are_refused(self, bad_value: object) -> None:
        for option_name in (
            "enabled",
            "exclude_debug",
            "exclude_staff",
            "anonymous_by_default",
        ):
            issues = collect_option_validation_issues(
                _manifest(),
                {option_name: bad_value},
                supplied={option_name: bad_value},
            )
            assert any(
                issue.option_name == option_name and "boolean" in issue.message
                for issue in issues
            )

    def test_multiple_issues_are_collected(self) -> None:
        issues = collect_option_validation_issues(
            _manifest(),
            {
                "provider": "segment",
                "enabled": "yes",
                "posthog_api_key_env_var": "bad-name",
            },
            supplied={
                "provider": "segment",
                "enabled": "yes",
                "posthog_api_key_env_var": "bad-name",
            },
        )
        assert len(issues) >= 3


# ===========================================================================
# 2. Generic resolver behaviour
# ===========================================================================


class TestAnalyticsResolution:
    """The generic manifest resolver returns the manifest's canonical values."""

    def test_defaults_match_the_manifest(self) -> None:
        assert resolve_manifest_module_options("analytics") == _EXPECTED_DEFAULTS

    def test_overrides_replace_defaults(self) -> None:
        resolved = resolve_manifest_module_options("analytics", {"exclude_staff": True})
        expected = dict(_EXPECTED_DEFAULTS)
        expected["exclude_staff"] = True
        assert resolved == expected

    def test_provider_is_canonicalized(self) -> None:
        resolved = resolve_manifest_module_options(
            "analytics", {"provider": " PostHog "}
        )
        assert resolved["provider"] == "posthog"

    def test_env_var_names_are_stripped(self) -> None:
        resolved = resolve_manifest_module_options(
            "analytics",
            {"posthog_api_key_env_var": " CUSTOM_KEY "},
        )
        assert resolved["posthog_api_key_env_var"] == "CUSTOM_KEY"

    def test_host_is_canonicalized(self) -> None:
        """A bare or slashed host resolves to the absolute form."""
        resolved = resolve_manifest_module_options(
            "analytics", {"posthog_host": " eu.i.posthog.com/ "}
        )
        assert resolved["posthog_host"] == "https://eu.i.posthog.com"


# ===========================================================================
# 3. CLI configurator behaviour
# ===========================================================================


class TestAnalyticsConfigurator:
    """The CLI configurator's prompts and defaults come from the manifest."""

    def test_defaults_factory_reads_the_manifest(self) -> None:
        entry = MODULE_CONFIGURATOR_REGISTRY["analytics"]
        assert entry.get_defaults() == _EXPECTED_DEFAULTS

    def test_non_interactive_configuration_uses_manifest_defaults(self) -> None:
        entry = MODULE_CONFIGURATOR_REGISTRY["analytics"]
        expected = dict(_EXPECTED_DEFAULTS)
        expected["enabled"] = False
        assert (
            entry.configure(non_interactive=True, existing_config={"enabled": False})
            == expected
        )

    def test_existing_declared_values_are_kept(self) -> None:
        entry = MODULE_CONFIGURATOR_REGISTRY["analytics"]
        config = entry.configure(
            non_interactive=True,
            existing_config={"enabled": False, "exclude_staff": True},
        )
        assert config["enabled"] is False
        assert config["exclude_staff"] is True
        assert config["provider"] == "posthog"

    def test_undeclared_existing_keys_are_dropped(self) -> None:
        entry = MODULE_CONFIGURATOR_REGISTRY["analytics"]
        config = entry.configure(
            non_interactive=True,
            existing_config={"retired_key": "value", "enabled": False},
        )
        assert "retired_key" not in config
        expected = dict(_EXPECTED_DEFAULTS)
        expected["enabled"] = False
        assert config == expected

    def test_existing_values_are_returned_in_canonical_form(self) -> None:
        entry = MODULE_CONFIGURATOR_REGISTRY["analytics"]
        config = entry.configure(
            non_interactive=True,
            existing_config={
                "provider": " POSTHOG ",
                "posthog_api_key_env_var": "  CUSTOM_KEY  ",
                "posthog_host": "https://eu.i.posthog.com",
            },
        )
        assert config["provider"] == "posthog"
        assert config["posthog_api_key_env_var"] == "CUSTOM_KEY"

    @patch("quickscale_cli.commands.module_config.click.prompt")
    @patch("quickscale_cli.commands.module_config.click.confirm")
    def test_interactive_values_are_returned_in_canonical_form(
        self, mock_confirm, mock_prompt
    ) -> None:
        """A padded interactive answer is stored in its canonical form."""
        mock_confirm.side_effect = [True, True, False, True]
        mock_prompt.side_effect = [
            "POSTHOG",
            "  CUSTOM_KEY  ",
            " eu.i.posthog.com/ ",
        ]

        entry = MODULE_CONFIGURATOR_REGISTRY["analytics"]
        config = entry.configure(non_interactive=False)

        assert config["provider"] == "posthog"
        assert config["posthog_api_key_env_var"] == "CUSTOM_KEY"
        assert config["posthog_host"] == "https://eu.i.posthog.com"
        assert config["exclude_staff"] is False


class TestAnalyticsPlanApplyHostRefusal:
    """Manifest validation refuses a blank host at plan/apply and wiring."""

    def test_enabled_blank_host_is_refused(self) -> None:
        from quickscale_cli.commands.apply_support import module_option_issues

        issues = module_option_issues("analytics", {})
        assert any("posthog_host" in issue for issue in issues)

    def test_enabled_configured_host_passes(self) -> None:
        from quickscale_cli.commands.apply_support import module_option_issues

        assert (
            module_option_issues(
                "analytics", {"posthog_host": "https://eu.i.posthog.com"}
            )
            == []
        )

    def test_disabled_blank_host_passes(self) -> None:
        from quickscale_cli.commands.apply_support import module_option_issues

        assert module_option_issues("analytics", {"enabled": False}) == []

    def test_public_apply_refuses_blank_host_before_any_write(self, tmp_path) -> None:
        """Public apply refuses a hostless enabled block and writes nothing."""
        from click.testing import CliRunner

        from quickscale_cli.commands.apply_command import apply

        project = tmp_path / "myapp"
        settings_dir = project / "myapp" / "settings"
        settings_dir.mkdir(parents=True)
        modules_py = settings_dir / "modules.py"
        modules_py.write_text("# sentinel\n")
        config_path = project / "quickscale.yml"
        config_text = (
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  analytics:\n"
            "    enabled: true\n"
            "docker:\n"
            "  start: false\n"
        )
        config_path.write_text(config_text)

        result = CliRunner().invoke(apply, [str(config_path)])

        assert result.exit_code == 1
        assert "posthog_host" in result.output
        assert config_path.read_text() == config_text
        assert modules_py.read_text() == "# sentinel\n"

    def test_bundled_only_plan_and_apply_refuse_blank_host(
        self, tmp_path, monkeypatch
    ) -> None:
        """With source discovery unavailable, bundled manifests still refuse."""
        from pathlib import Path as _Path

        from click.testing import CliRunner

        import quickscale_core.contracts.module_discovery as _discovery
        from quickscale_cli.commands.apply_command import apply
        from quickscale_cli.commands.plan_command import plan

        monkeypatch.setattr(
            _discovery,
            "_monorepo_modules_base_path",
            lambda: _Path("/nonexistent/quickscale_modules"),
        )
        runner = CliRunner()

        with runner.isolated_filesystem():
            plan_result = runner.invoke(plan, ["myapp"], input="\n1\n1\ny\ny\nn\ny\n")
            assert plan_result.exit_code == 1
            assert "posthog_host" in plan_result.output
            assert not _Path("myapp/quickscale.yml").exists()

        project = tmp_path / "myapp"
        settings_dir = project / "myapp" / "settings"
        settings_dir.mkdir(parents=True)
        modules_py = settings_dir / "modules.py"
        modules_py.write_text("# sentinel\n")
        config_path = project / "quickscale.yml"
        config_text = (
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  analytics:\n"
            "    enabled: true\n"
            "docker:\n"
            "  start: false\n"
        )
        config_path.write_text(config_text)

        apply_result = runner.invoke(apply, [str(config_path)])

        assert apply_result.exit_code == 1
        assert "posthog_host" in apply_result.output
        assert config_path.read_text() == config_text
        assert modules_py.read_text() == "# sentinel\n"
        assert not (project / ".quickscale" / "state.yml").exists()
        assert not (project / ".quickscale" / "apply-recovery.yml").exists()
