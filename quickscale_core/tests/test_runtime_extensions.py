"""Tests for the per-module extension-class helper.

The helper resolves a module's behavior class from its manifest default and
the project's ``QS_<MODULE>_EXTENSION`` setting, validates the subclass
contract, caches one instance per module, clears that cache when the setting
changes, and reports invalid configuration through the eagerly run and
registered system check.
"""

from __future__ import annotations

from collections.abc import Iterator
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType

import pytest
from django.conf import settings as django_settings
from django.core.checks import run_checks
from django.core.checks.registry import registry as check_registry
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings

from quickscale_core.manifest.loader import load_manifest
from quickscale_core.manifest.loader_errors import ManifestError
from quickscale_core.manifest.schema import ModuleManifest
from quickscale_core.runtime import extensions

_FAKE_MODULE = "quickscale_core_extension_fixtures"
_EXTENSION_CHECK_ID = "quickscale_extensions.E001"
_TEST_CHECK_TAG = "quickscale_extensions_test"


class DemoExtension:
    """The fake module's default extension class."""

    def __init__(self) -> None:
        self.source = "default"


class ProjectExtension(DemoExtension):
    """A project subclass that overrides the default behavior."""

    def __init__(self) -> None:
        self.source = "project"


class NotAnExtension:
    """A class that does not subclass the module's default."""


def _manifest(module: str, default_path: str) -> ModuleManifest:
    """Build a manifest declaring *module*'s extension option."""
    return load_manifest(
        f"name: {module}\n"
        "version: '0.90.0'\n"
        "config:\n"
        "  mutable:\n"
        "    extension:\n"
        "      type: string\n"
        f"      default: '{default_path}'\n"
        f"      django_setting: QS_{module.upper()}_EXTENSION\n"
        "      description: 'The module extension class.'\n"
        "      validation: {}\n",
        module,
    )


@pytest.fixture(autouse=True)
def extension_environment(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Configure Django, inject the fake class module, and reset the cache."""
    if not django_settings.configured:
        django_settings.configure(
            DEBUG=False,
            DATABASES={},
            INSTALLED_APPS=[],
            USE_I18N=False,
            USE_TZ=False,
        )
    fake = ModuleType(_FAKE_MODULE)
    fake.DemoExtension = DemoExtension
    fake.ProjectExtension = ProjectExtension
    fake.NotAnExtension = NotAnExtension
    monkeypatch.setitem(sys.modules, _FAKE_MODULE, fake)
    extensions._instances.clear()
    yield
    extensions._instances.clear()


@pytest.fixture(autouse=True)
def _restore_system_check_registry() -> Iterator[None]:
    """Restore Django's process-global check registry after each test."""
    registered = set(check_registry.registered_checks)
    yield
    check_registry.registered_checks.clear()
    check_registry.registered_checks.update(registered)


@pytest.fixture
def demo_manifest(monkeypatch: pytest.MonkeyPatch) -> ModuleManifest:
    """Point extension resolution at a manifest for the ``demo`` module."""
    manifest = _manifest("demo", f"{_FAKE_MODULE}.DemoExtension")
    monkeypatch.setattr(
        extensions, "load_module_manifest_with_fallback", lambda _name: manifest
    )
    return manifest


_DEMO_SCHEMA = {
    "demo": {
        "extension": {
            "setting": "QS_DEMO_EXTENSION",
            "type": "string",
            "validation": {},
        }
    }
}


class TestGetExtension:
    """The helper resolves, validates, and caches extension instances."""

    def test_default_class_resolves(self, demo_manifest: ModuleManifest) -> None:
        instance = extensions.get_extension("demo")

        assert type(instance) is DemoExtension
        assert instance.source == "default"

    def test_subclass_override_resolves(self, demo_manifest: ModuleManifest) -> None:
        with override_settings(QS_DEMO_EXTENSION=f"{_FAKE_MODULE}.ProjectExtension"):
            instance = extensions.get_extension("demo")

        assert type(instance) is ProjectExtension
        assert instance.source == "project"

    def test_caches_one_instance_per_module(
        self, demo_manifest: ModuleManifest
    ) -> None:
        assert extensions.get_extension("demo") is extensions.get_extension("demo")

    def test_caches_separately_per_module(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        manifests = {
            "alpha": _manifest("alpha", f"{_FAKE_MODULE}.DemoExtension"),
            "beta": _manifest("beta", f"{_FAKE_MODULE}.DemoExtension"),
        }
        monkeypatch.setattr(
            extensions,
            "load_module_manifest_with_fallback",
            manifests.__getitem__,
        )

        alpha = extensions.get_extension("alpha")
        beta = extensions.get_extension("beta")

        assert alpha is not beta

    def test_setting_changed_swaps_the_instance(
        self, demo_manifest: ModuleManifest
    ) -> None:
        default_instance = extensions.get_extension("demo")

        with override_settings(QS_DEMO_EXTENSION=f"{_FAKE_MODULE}.ProjectExtension"):
            project_instance = extensions.get_extension("demo")

        restored = extensions.get_extension("demo")

        assert type(project_instance) is ProjectExtension
        assert type(restored) is DemoExtension
        assert restored is not default_instance
        assert restored is not project_instance

    def test_bad_dotted_path_fails_loudly(self, demo_manifest: ModuleManifest) -> None:
        with override_settings(QS_DEMO_EXTENSION="missing.module.Extension"):
            with pytest.raises(ImproperlyConfigured, match="QS_DEMO_EXTENSION"):
                extensions.get_extension("demo")

    def test_non_subclass_fails_loudly(self, demo_manifest: ModuleManifest) -> None:
        with override_settings(QS_DEMO_EXTENSION=f"{_FAKE_MODULE}.NotAnExtension"):
            with pytest.raises(ImproperlyConfigured, match="subclass"):
                extensions.get_extension("demo")

    def test_non_string_setting_fails_loudly(
        self, demo_manifest: ModuleManifest
    ) -> None:
        with override_settings(QS_DEMO_EXTENSION=42):
            with pytest.raises(ImproperlyConfigured, match="dotted path string"):
                extensions.get_extension("demo")

    def test_bad_default_fails_even_with_a_valid_override(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        manifest = _manifest("demo", "missing.module.Extension")
        monkeypatch.setattr(
            extensions,
            "load_module_manifest_with_fallback",
            lambda _name: manifest,
        )

        with override_settings(QS_DEMO_EXTENSION=f"{_FAKE_MODULE}.ProjectExtension"):
            with pytest.raises(ImproperlyConfigured, match="missing.module.Extension"):
                extensions.get_extension("demo")

    def test_module_without_extension_declaration_fails_loudly(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        manifest = load_manifest("name: demo\nversion: '0.90.0'\n", "demo")
        monkeypatch.setattr(
            extensions,
            "load_module_manifest_with_fallback",
            lambda _name: manifest,
        )

        with pytest.raises(ImproperlyConfigured, match="QS_DEMO_EXTENSION"):
            extensions.get_extension("demo")

    @pytest.mark.parametrize("module", ["", "   ", None, 7])
    def test_invalid_module_name_is_refused(self, module: object) -> None:
        with pytest.raises(ValueError, match="module name"):
            extensions.get_extension(module)  # type: ignore[arg-type]


class _FakeAppConfig:
    """A stand-in for ``django.apps.AppConfig`` carrying only its label."""

    label = _TEST_CHECK_TAG


def _register_check() -> None:
    """Wire the extension check through the eager shared runner."""
    extensions.register_extension_check(_FakeAppConfig())


class TestExtensionSystemCheck:
    """Invalid configuration refuses eager startup and fails the system check."""

    def test_valid_configuration_registers_a_clean_check(
        self, demo_manifest: ModuleManifest
    ) -> None:
        _register_check()

        with override_settings(MODULE_SETTINGS_SCHEMA=_DEMO_SCHEMA):
            errors = run_checks(tags=[_TEST_CHECK_TAG])

        assert not [error for error in errors if error.id == _EXTENSION_CHECK_ID]

    def test_bad_dotted_path_fails_eager_startup(
        self, demo_manifest: ModuleManifest
    ) -> None:
        with override_settings(
            MODULE_SETTINGS_SCHEMA=_DEMO_SCHEMA,
            QS_DEMO_EXTENSION="missing.module.Extension",
        ):
            with pytest.raises(ImproperlyConfigured, match="missing.module.Extension"):
                _register_check()

    def test_non_subclass_fails_eager_startup(
        self, demo_manifest: ModuleManifest
    ) -> None:
        with override_settings(
            MODULE_SETTINGS_SCHEMA=_DEMO_SCHEMA,
            QS_DEMO_EXTENSION=f"{_FAKE_MODULE}.NotAnExtension",
        ):
            with pytest.raises(ImproperlyConfigured, match="subclass"):
                _register_check()

    def test_unimportable_default_fails_eager_startup(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        manifest = _manifest("demo", "missing.module.Extension")
        monkeypatch.setattr(
            extensions,
            "load_module_manifest_with_fallback",
            lambda _name: manifest,
        )

        with override_settings(MODULE_SETTINGS_SCHEMA=_DEMO_SCHEMA):
            with pytest.raises(ImproperlyConfigured, match="missing.module.Extension"):
                _register_check()

    def test_unreadable_manifest_fails_eager_startup(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _unreadable(_name: str) -> ModuleManifest:
            raise ManifestError("manifest is missing", "demo")

        monkeypatch.setattr(
            extensions, "load_module_manifest_with_fallback", _unreadable
        )

        with override_settings(MODULE_SETTINGS_SCHEMA=_DEMO_SCHEMA):
            with pytest.raises(ImproperlyConfigured, match="manifest is missing"):
                _register_check()

    def test_registered_check_reports_a_later_bad_setting(
        self, demo_manifest: ModuleManifest
    ) -> None:
        _register_check()

        with override_settings(
            MODULE_SETTINGS_SCHEMA=_DEMO_SCHEMA,
            QS_DEMO_EXTENSION="missing.module.Extension",
        ):
            errors = run_checks(tags=[_TEST_CHECK_TAG])

        messages = [error.msg for error in errors if error.id == _EXTENSION_CHECK_ID]
        assert any("missing.module.Extension" in message for message in messages)

    def test_modules_without_the_setting_are_skipped(
        self, demo_manifest: ModuleManifest
    ) -> None:
        schema = {
            "demo": {
                "other": {
                    "setting": "QS_DEMO_OTHER",
                    "type": "string",
                    "validation": {},
                }
            }
        }
        _register_check()

        with override_settings(MODULE_SETTINGS_SCHEMA=schema):
            errors = run_checks(tags=[_TEST_CHECK_TAG])

        assert not [error for error in errors if error.id == _EXTENSION_CHECK_ID]

    def test_missing_schema_checks_nothing(self, demo_manifest: ModuleManifest) -> None:
        _register_check()

        with override_settings(MODULE_SETTINGS_SCHEMA=None):
            errors = run_checks(tags=[_TEST_CHECK_TAG])

        assert not [error for error in errors if error.id == _EXTENSION_CHECK_ID]


class TestFreshProcessStartup:
    """A real ``django.setup()`` refuses a bad extension in a fresh process."""

    @pytest.mark.parametrize(
        ("configured_path", "expected_message"),
        [
            ("missing.module.Extension", "missing.module.Extension"),
            ("demo_app.extension.NotAnExtension", "subclass"),
        ],
    )
    def test_django_setup_refuses_an_invalid_extension(
        self,
        tmp_path: Path,
        configured_path: str,
        expected_message: str,
    ) -> None:
        app_dir = tmp_path / "demo_app"
        app_dir.mkdir()
        (app_dir / "__init__.py").write_text("", encoding="utf-8")
        (app_dir / "extension.py").write_text(
            "class DemoExtension:\n    pass\n\n\nclass NotAnExtension:\n    pass\n",
            encoding="utf-8",
        )
        (app_dir / "apps.py").write_text(
            "from django.apps import AppConfig\n"
            "\n"
            "from quickscale_core.runtime.extensions import register_extension_check\n"
            "\n"
            "\n"
            "class DemoConfig(AppConfig):\n"
            "    name = 'demo_app'\n"
            "\n"
            "    def ready(self) -> None:\n"
            "        register_extension_check(self)\n",
            encoding="utf-8",
        )
        manifest_yaml = (
            "name: demo\n"
            "version: '0.90.0'\n"
            "ui_contract: v1\n"
            "config:\n"
            "  mutable:\n"
            "    extension:\n"
            "      type: string\n"
            "      default: 'demo_app.extension.DemoExtension'\n"
            "      django_setting: QS_DEMO_EXTENSION\n"
            "      description: 'The module extension class.'\n"
            "      validation: {}\n"
        )
        core_src = Path(__file__).resolve().parents[1] / "src"
        code = (
            "import sys\n"
            f"sys.path.insert(0, {str(core_src)!r})\n"
            f"sys.path.insert(0, {str(tmp_path)!r})\n"
            "from quickscale_core.manifest.loader import load_manifest\n"
            "from quickscale_core.runtime import extensions\n"
            "extensions.load_module_manifest_with_fallback = (\n"
            f"    lambda name: load_manifest({manifest_yaml!r}, name)\n"
            ")\n"
            "from django.conf import settings\n"
            "settings.configure(\n"
            "    DEBUG=False,\n"
            "    SECRET_KEY='quickscale-startup-test',\n"
            "    INSTALLED_APPS=['demo_app'],\n"
            "    MODULE_SETTINGS_SCHEMA={\n"
            "        'demo': {\n"
            "            'extension': {\n"
            "                'setting': 'QS_DEMO_EXTENSION',\n"
            "                'type': 'string',\n"
            "                'validation': {},\n"
            "            }\n"
            "        }\n"
            "    },\n"
            f"    QS_DEMO_EXTENSION={configured_path!r},\n"
            "    USE_I18N=False,\n"
            "    USE_TZ=False,\n"
            ")\n"
            "import django\n"
            "django.setup()\n"
            "print('STARTUP SUCCEEDED')\n"
        )
        env = {
            key: value
            for key, value in os.environ.items()
            if key != "DJANGO_SETTINGS_MODULE"
        }
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
            check=False,
        )

        assert "STARTUP SUCCEEDED" not in result.stdout
        assert result.returncode != 0, result.stdout
        assert expected_message in result.stderr


class TestRuntimeFacade:
    """The combined runtime facade serves the helper lazily."""

    def test_facade_serves_get_extension(self) -> None:
        from quickscale_core import runtime

        assert runtime.get_extension is extensions.get_extension


def test_example_registration_delivers_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    """Repeated example registration connects one logical receiver."""
    import importlib.util
    from types import SimpleNamespace

    import django.contrib.auth
    from django.db.models import signals
    from django.dispatch import Signal

    path = (
        Path(__file__).resolve().parents[2]
        / "examples/client_extensions/backend_extensions.py"
    )
    copied = tmp_path / "backend_extensions.py"
    copied.write_bytes(path.read_bytes())
    spec = importlib.util.spec_from_file_location("client_extensions_example", copied)
    assert spec is not None and spec.loader is not None
    example = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(example)
    sender = type("ExampleUser", (), {})
    monkeypatch.setattr(django.contrib.auth, "get_user_model", lambda: sender)
    post_save = Signal()
    monkeypatch.setattr(signals, "post_save", post_save)
    example.register()
    example.register()
    with caplog.at_level("INFO", logger=example.__name__):
        post_save.send(sender=sender, instance=SimpleNamespace(pk=7), created=True)
    assert [record.message for record in caplog.records] == ["New user created: 7"]
