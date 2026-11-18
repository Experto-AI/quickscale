"""Contract tests for the retired-env refusal and its manifest coupling.

The guard is the executable ENV rename map.  These tests pin the three seams
the guard reads: decouple's own configuration-file search (including the
``settings.ini`` precedence and the nearest-file rule), the module manifests'
``retired_settings`` rename maps, and the manifests' ``*_env_var`` patterns
that must refuse every name the guard refuses.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured as DjangoImproperlyConfigured

from quickscale_core.contracts.module_discovery import ImproperlyConfigured
from quickscale_core.manifest.loader import load_manifest_from_path
from quickscale_core.manifest.schema import ConfigOption
from quickscale_core.runtime import _env_retirement
from quickscale_core.runtime import settings as facade
from quickscale_core.runtime._env_retirement import (
    require_no_retired_env_vars,
    retired_env_var_replacements,
    retired_without_replacement_env_names,
)
from quickscale_core.schema.config_schema import ConfigValidationError, validate_config

_MANIFEST_ROOT = Path(__file__).resolve().parents[2] / "quickscale_modules"


@pytest.fixture(autouse=True)
def _fresh_module_rename_map() -> Iterator[None]:
    """Keep each test's manifest read independent of another test's patch."""
    _env_retirement._module_retired_settings.cache_clear()
    yield
    _env_retirement._module_retired_settings.cache_clear()


def _settings_project(tmp_path: Path, package: str = "myapp") -> Path:
    """Create the generated project's settings directory under *tmp_path*."""
    settings_directory = tmp_path / package / "settings"
    settings_directory.mkdir(parents=True)
    (settings_directory / "base.py").write_text("", encoding="utf-8")
    return settings_directory


class TestModuleRenameMaps:
    """A module manifest's rename map wins over the prefix rewrite."""

    def test_module_declared_rename_replaces_the_prefix_guess(self) -> None:
        assert retired_env_var_replacements({"QUICKSCALE_MODE": "saas"}) == {
            "QUICKSCALE_MODE": "QS_ORGS_MODE"
        }

        with pytest.raises(ImproperlyConfigured, match="QS_ORGS_MODE"):
            require_no_retired_env_vars(environ={"QUICKSCALE_MODE": "saas"})

    def test_current_module_setting_passes(self) -> None:
        assert retired_env_var_replacements({"QS_ORGS_MODE": "saas"}) == {}
        require_no_retired_env_vars(environ={"QS_ORGS_MODE": "saas"})

    def test_remove_only_setting_is_refused_with_its_manifest_message(self) -> None:
        name = "QUICKSCALE_STORAGE_PRIVATE_MEDIA_ENABLED"

        assert retired_env_var_replacements({name: "1"}) == {}
        assert retired_without_replacement_env_names({name: "1"}) == (name,)
        with pytest.raises(ImproperlyConfigured, match="private-media authorization"):
            require_no_retired_env_vars(environ={name: "1"})

    def test_the_facade_raises_djangos_configuration_error(self) -> None:
        with pytest.raises(DjangoImproperlyConfigured, match="QS_ORGS_MODE"):
            facade.require_no_retired_env_vars(environ={"QUICKSCALE_MODE": "saas"})


class TestDecoupleSearchPath:
    """The guard reads the file ``python-decouple`` reads, in its order."""

    def test_settings_ini_wins_over_dotenv(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _settings_project(tmp_path)
        monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "myapp.settings.base")
        (tmp_path / "settings.ini").write_text(
            "[settings]\nQUICKSCALE_ENVIRONMENT = production\n", encoding="utf-8"
        )
        (tmp_path / ".env").write_text("QS_ENVIRONMENT=production\n", encoding="utf-8")

        assert retired_env_var_replacements({}, base_dir=tmp_path) == {
            "QUICKSCALE_ENVIRONMENT": "QS_ENVIRONMENT"
        }

    def test_nearest_file_wins_over_a_parent(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        settings_directory = _settings_project(tmp_path)
        monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "myapp.settings.base")
        (settings_directory / ".env").write_text(
            "QUICKSCALE_DEBUG=1\n", encoding="utf-8"
        )
        (tmp_path / "settings.ini").write_text(
            "[settings]\nQUICKSCALE_ENVIRONMENT = production\n", encoding="utf-8"
        )

        assert retired_env_var_replacements({}, base_dir=tmp_path) == {
            "QUICKSCALE_DEBUG": "QS_DEBUG"
        }

    def test_dotenv_decouple_ignores_is_not_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _settings_project(tmp_path)
        monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "myapp.settings.base")
        (tmp_path / "settings.ini").write_text(
            "[settings]\nQS_ENVIRONMENT = production\n", encoding="utf-8"
        )
        (tmp_path / ".env").write_text("QUICKSCALE_DEBUG=1\n", encoding="utf-8")

        require_no_retired_env_vars(tmp_path, environ={})

    def test_a_readable_file_still_refuses(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _settings_project(tmp_path)
        monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "myapp.settings.base")
        (tmp_path / ".env").write_text(
            "QUICKSCALE_ENVIRONMENT=production\n", encoding="utf-8"
        )

        with pytest.raises(ImproperlyConfigured, match="QS_ENVIRONMENT"):
            require_no_retired_env_vars(tmp_path, environ={})

    def test_an_unrelated_ini_value_cannot_hide_a_retired_name(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ConfigParser interpolation must not turn the file read into a miss."""
        _settings_project(tmp_path)
        monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "myapp.settings.base")
        (tmp_path / "settings.ini").write_text(
            "[settings]\n"
            "QUICKSCALE_ENVIRONMENT = production\n"
            "QS_RUNTIME_DB_URL = postgresql://runtime:p%40ss@db/app\n",
            encoding="utf-8",
        )

        assert retired_env_var_replacements({}, base_dir=tmp_path) == {
            "QUICKSCALE_ENVIRONMENT": "QS_ENVIRONMENT"
        }

    def test_current_ini_values_with_a_percent_pass(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _settings_project(tmp_path)
        monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "myapp.settings.base")
        (tmp_path / "settings.ini").write_text(
            "[settings]\nQS_RUNTIME_DB_URL = postgresql://runtime:p%40ss@db/app\n",
            encoding="utf-8",
        )

        require_no_retired_env_vars(tmp_path, environ={})


class TestPlanRefusesRetiredShapedNames:
    """``plan`` refuses a custom environment-variable name the guard refuses."""

    @pytest.mark.parametrize(
        ("module", "option", "value"),
        [
            ("backups", "remote_access_key_id_env_var", "QUICKSCALE_S3_SECRET"),
            ("backups", "remote_secret_access_key_env_var", "QS_LEGACY_DATABASE_KEY"),
            ("backups", "remote_secret_access_key_env_var", "RUNTIME_DB_ROLE"),
            ("billing", "publishable_key_env_var", "QUICKSCALE_STRIPE_KEY"),
            ("notifications", "resend_api_key_env_var", "QUICKSCALE_RESEND_KEY"),
            ("storage", "secret_access_key_env_var", "QS_STORAGE_DATABASE_SECRET"),
            ("storage", "secret_access_key_env_var", "QS_PURGE_AUTHORITY_DIRECTORY"),
            ("analytics", "posthog_api_key_env_var", "QUICKSCALE_POSTHOG_KEY"),
        ],
    )
    def test_plan_refuses_the_name(self, module: str, option: str, value: str) -> None:
        config = (
            'version: "1"\nproject:\n  slug: myapp\n  package: myapp\n'
            f"modules:\n  {module}:\n    {option}: {value}\n"
        )

        with pytest.raises(ConfigValidationError, match=option):
            validate_config(config)

    def test_plan_accepts_a_genuinely_custom_name(self) -> None:
        config = validate_config(
            'version: "1"\nproject:\n  slug: myapp\n  package: myapp\n'
            "modules:\n  backups:\n"
            "    remote_access_key_id_env_var: CUSTOM_S3_ACCESS_KEY\n"
        )

        assert config.modules["backups"].options["remote_access_key_id_env_var"] == (
            "CUSTOM_S3_ACCESS_KEY"
        )


def _env_var_options() -> Iterator[tuple[str, ConfigOption]]:
    """Yield every shipped ``*_env_var`` option with its module's name."""
    manifest_paths = sorted(_MANIFEST_ROOT.glob("*/module.yml"))
    assert manifest_paths, f"no shipped manifests under {_MANIFEST_ROOT}"
    for manifest_path in manifest_paths:
        manifest = load_manifest_from_path(manifest_path)
        for option in {
            **manifest.mutable_options,
            **manifest.immutable_options,
        }.values():
            if option.name.endswith("_env_var"):
                yield manifest.name, option


class TestEnvVarPatternConformance:
    """Tooling-gap check: every ``*_env_var`` pattern excludes the guard's names."""

    def _guard_refused_names(self) -> tuple[str, ...]:
        """Return every name shape the startup guard refuses, plus examples."""
        names = {
            # One name for each refused shape: the retired prefix and the
            # database marker.
            "QUICKSCALE_SAMPLE_NAME",
            "QS_SAMPLE_DATABASE_URL",
            *_env_retirement._RETIRED_UNPREFIXED_ENV_NAMES,
            *_env_retirement._RETIRED_WITHOUT_REPLACEMENT_ENV_NAMES,
        }
        for name in names:
            assert retired_env_var_replacements(
                {name: "x"}
            ) or name in retired_without_replacement_env_names({name: "x"}), name
        return tuple(sorted(names))

    def test_every_env_var_pattern_refuses_what_the_guard_refuses(self) -> None:
        refused_names = self._guard_refused_names()
        checked = 0
        for module_name, option in _env_var_options():
            checked += 1
            pattern = option.validation.get("pattern")
            assert isinstance(pattern, str) and pattern, (module_name, option.name)

            for refused_name in refused_names:
                assert re.fullmatch(pattern, refused_name) is None, (
                    module_name,
                    option.name,
                    refused_name,
                )

            # Accepting controls: the declared default and an ordinary custom
            # name both pass, so the pattern cannot be satisfied by blanket
            # refusal.
            for accepted_name in (option.default, "CUSTOM_SAMPLE_NAME"):
                assert re.fullmatch(pattern, str(accepted_name)) is not None, (
                    module_name,
                    option.name,
                    accepted_name,
                )
        assert checked, "no *_env_var option was checked"

    def test_every_retired_setting_names_a_replacement_or_removal(self) -> None:
        """The guard reads the manifest prose; its one form is pinned here."""
        for manifest_path in sorted(_MANIFEST_ROOT.glob("*/module.yml")):
            manifest = load_manifest_from_path(manifest_path)
            for name, message in manifest.retired_settings.items():
                normalized = " ".join(str(message).split())
                assert (
                    re.search(r"Use\s+'([A-Z][A-Z0-9_]*)'\s+instead", normalized)
                    or "Remove the setting" in normalized
                ), (manifest.name, name, normalized)
