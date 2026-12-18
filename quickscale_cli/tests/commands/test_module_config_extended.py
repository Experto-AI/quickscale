"""Extended tests for `module_config.py`.

Covers CRM, listings apply, auth apply, and edge cases.
"""

import tomllib
import quickscale_cli.utils._dependency_io as _dependency_io
import quickscale_cli.utils._dependency_write as _dependency_write
import quickscale_cli.utils._dependency_sync_ops as _dependency_sync_ops
from pathlib import Path
from unittest.mock import patch

import click
import pytest

from quickscale_cli.commands.module_config import (
    MODULE_CONFIGURATOR_REGISTRY,
    configure_module_from_manifest,
)
from quickscale_core.contracts.resolvers import (
    load_module_manifest_with_fallback,
    resolve_manifest_module_options,
)
from quickscale_core.manifest.entry_point import (
    MANIFEST_ADAPTER_REGISTRY,
    build_manifest_wiring_spec,
    refresh_managed_adapters,
)
from quickscale_core.manifest.option_validation import validate_module_options
from quickscale_core.contracts.module_options import (
    SOCIAL_EMBEDS_PATH,
    SOCIAL_INTEGRATION_BASE_PATH,
    SOCIAL_INTEGRATION_EMBEDS_PATH,
    SOCIAL_LINK_TREE_PATH,
    STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION,
    STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION,
)
from quickscale_cli.utils._dependency_sync_ops import sync_project_module_dependencies
from quickscale_cli.utils._dependency_io import (
    DependencySyncError,
    ProjectDependencySyncResult,
    _extract_dependency_name,
    _load_poetry_dependencies,
    _load_project_name,
    _load_toml_file,
    resolve_embedded_module_install_path,
)
from quickscale_cli.utils._dependency_write import (
    _append_dependency_entries,
    _extract_version_tuple,
    _prefer_dependency_value,
    _render_toml_literal,
    _update_dependency_entries,
)
from quickscale_core.module_wiring import collect_throttle_scopes, collect_wiring
from quickscale_core.generator.runtime_pins import QS_CORE_PIN
from quickscale_core.version import __version__ as CORE_VERSION


def _build_specs(
    modules_options: dict[str, dict[str, object]],
    *,
    project_package: str | None = None,
) -> dict[str, object]:
    """Build a dict of ModuleWiringSpec via the manifest-driven entry point.

    Refreshes the managed-adapter registry on every call so that
    each invocation is self-contained regardless of prior suite
    mutations to ``MANIFEST_ADAPTER_REGISTRY``.
    """
    refresh_managed_adapters()
    return {
        name: build_manifest_wiring_spec(
            name, dict(options), project_package=project_package
        )
        for name, options in modules_options.items()
    }


# ============================================================================
# Helper to build a realistic project layout
# ============================================================================


def _make_project(tmp_path: Path, project_name: str = "myproject") -> Path:
    """Create a minimal QuickScale project structure for testing"""
    project = tmp_path / project_name
    project.mkdir()
    settings_dir = project / project_name / "settings"
    settings_dir.mkdir(parents=True)
    (settings_dir / "base.py").write_text("INSTALLED_APPS = []\nMIDDLEWARE = []\n")
    (project / project_name / "urls.py").write_text(
        "from django.urls import include, path\n"
        "urlpatterns = [\n"
        '    path("admin/", include("admin")),\n'
        "]\n"
    )
    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\npython = "^3.14"\nDjango = "^6.0"\n'
    )
    (project / "quickscale.yml").write_text(
        f'version: "1"\n'
        f"project:\n"
        f"  slug: {project_name}\n"
        f"  package: {project_name}\n"
        f"  theme: showcase_react\n"
        f"docker:\n"
        f"  start: false\n"
    )
    return project


def _write_module_package(
    project: Path,
    module_name: str,
    *,
    manifest_content: str,
    pyproject_content: str,
) -> None:
    """Create a minimal embedded module package for dependency-sync tests."""
    module_dir = project / "modules" / module_name
    module_dir.mkdir(parents=True, exist_ok=True)
    (module_dir / "module.yml").write_text(manifest_content)
    (module_dir / "pyproject.toml").write_text(pyproject_content)


def _read_source_manifest(module_name: str) -> str:
    """Load the repository manifest used by standalone wiring fixtures."""
    return (
        Path(__file__).resolve().parents[3]
        / "quickscale_modules"
        / module_name
        / "module.yml"
    ).read_text()


class TestSharedModuleDependencySync:
    """Tests for the shared CLI dependency-sync helper."""

    def test_sync_adds_module_path_and_manifest_backed_dependency(self, tmp_path):
        project = _make_project(tmp_path)
        _write_module_package(
            project,
            "auth",
            manifest_content=(
                'name: auth\nversion: "0.83.0"\ndependencies:\n  - django-allauth\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-auth"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'django-allauth = ">=65.14.1,<66.0.0"\n'
            ),
        )

        result = sync_project_module_dependencies(project, {"auth": {}})

        pyproject_content = (project / "pyproject.toml").read_text()
        assert result.added_package_dependencies == ["django-allauth"]
        assert result.added_path_dependencies == ["quickscale-module-auth"]
        assert 'django-allauth = ">=65.14.1,<66.0.0"' in pyproject_content
        assert (
            'quickscale-module-auth = {path = "./modules/auth", develop = true}'
            in pyproject_content
        )

    def test_sync_resolves_a_module_kit_path_dependency_to_the_lockstep_pin(
        self, tmp_path
    ):
        project = _make_project(tmp_path)
        _write_module_package(
            project,
            "listings",
            manifest_content=(
                'name: listings\nversion: "0.90.0"\ndependencies:\n'
                "  - quickscale-core\n  - quickscale-ui\n"
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-listings"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'quickscale-core = {path = "../../quickscale_core", develop = true}\n'
                'quickscale-ui = {path = "../../quickscale_ui", develop = true}\n'
            ),
        )

        sync_project_module_dependencies(project, {"listings": {}})

        major, minor, *_ = CORE_VERSION.split(".")
        expected_ui_pin = f">={CORE_VERSION},<{major}.{int(minor) + 1}.0"
        project_pyproject = (project / "pyproject.toml").read_text()
        module_pyproject = (
            project / "modules" / "listings" / "pyproject.toml"
        ).read_text()
        assert f'quickscale-ui = "{expected_ui_pin}"' in project_pyproject
        assert f'quickscale-ui = "{expected_ui_pin}"' in module_pyproject
        assert 'quickscale-ui = {path = "../../quickscale_ui"' not in module_pyproject

    def test_sync_adds_manifest_backed_stripe_dependency_for_billing(self, tmp_path):
        project = _make_project(tmp_path)
        _write_module_package(
            project,
            "billing",
            manifest_content=(
                'name: billing\nversion: "0.85.0"\ndependencies:\n  - stripe\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-billing"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'stripe = ">=15.0.0,<16.0.0"\n'
            ),
        )

        result = sync_project_module_dependencies(project, {"billing": {}})

        pyproject_content = (project / "pyproject.toml").read_text()
        assert result.added_package_dependencies == ["stripe"]
        assert result.added_path_dependencies == ["quickscale-module-billing"]
        assert 'stripe = ">=15.0.0,<16.0.0"' in pyproject_content
        assert (
            'quickscale-module-billing = {path = "./modules/billing", develop = true}'
            in pyproject_content
        )

    def test_sync_is_add_only_for_existing_project_dependency(self, tmp_path):
        project = _make_project(tmp_path)
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'Django = "^6.0"\n'
            'django-filter = "^99.0"\n'
        )
        _write_module_package(
            project,
            "listings",
            manifest_content=(
                'name: listings\nversion: "0.83.0"\ndependencies:\n  - django-filter\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-listings"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'django-filter = "^25.2"\n'
            ),
        )

        result = sync_project_module_dependencies(project, {"listings": {}})

        pyproject_content = (project / "pyproject.toml").read_text()
        assert result.added_package_dependencies == []
        assert result.added_path_dependencies == ["quickscale-module-listings"]
        assert 'django-filter = "^99.0"' in pyproject_content
        assert (
            'quickscale-module-listings = {path = "./modules/listings", develop = true}'
            in pyproject_content
        )

    def test_storage_local_sync_skips_cloud_packages(self, tmp_path):
        project = _make_project(tmp_path)
        _write_module_package(
            project,
            "storage",
            manifest_content=(
                "name: storage\n"
                'version: "0.83.0"\n'
                "dependencies:\n"
                "  - django-storages\n"
                "  - boto3\n"
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-storage"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'django-storages = "^1.14.4"\n'
                'boto3 = "^1.35.0"\n'
            ),
        )

        result = sync_project_module_dependencies(
            project,
            {"storage": {"backend": "local"}},
        )

        pyproject_content = (project / "pyproject.toml").read_text()
        assert result.added_package_dependencies == []
        assert result.added_path_dependencies == ["quickscale-module-storage"]
        assert "django-storages" not in pyproject_content
        assert "boto3" not in pyproject_content
        assert (
            'quickscale-module-storage = {path = "./modules/storage", develop = true}'
            in pyproject_content
        )

    def test_storage_cloud_sync_adds_cloud_packages(self, tmp_path):
        project = _make_project(tmp_path)
        _write_module_package(
            project,
            "storage",
            manifest_content=(
                "name: storage\n"
                'version: "0.83.0"\n'
                "dependencies:\n"
                "  - django-storages\n"
                "  - boto3\n"
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-storage"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'django-storages = "^1.14.4"\n'
                'boto3 = "^1.35.0"\n'
            ),
        )

        result = sync_project_module_dependencies(
            project,
            {"storage": {"backend": "s3"}},
        )

        pyproject_content = (project / "pyproject.toml").read_text()
        assert result.added_package_dependencies == ["boto3", "django-storages"]
        assert result.added_path_dependencies == ["quickscale-module-storage"]
        assert 'django-storages = "^1.14.4"' in pyproject_content
        assert 'boto3 = "^1.35.0"' in pyproject_content
        assert (
            'quickscale-module-storage = {path = "./modules/storage", develop = true, extras = ["cloud"]}'
            in pyproject_content
        )


class TestSharedModuleDependencySyncHelpers:
    """Focused coverage for pure dependency-sync helper branches."""

    def test_project_dependency_sync_result_changed_property(self):
        assert ProjectDependencySyncResult().changed is False
        assert (
            ProjectDependencySyncResult(
                added_path_dependencies=["quickscale-module-auth"]
            ).changed
            is True
        )
        assert (
            ProjectDependencySyncResult(
                added_package_dependencies=["django-allauth"]
            ).changed
            is True
        )
        assert (
            ProjectDependencySyncResult(
                updated_package_dependencies=["quickscale-core"]
            ).changed
            is True
        )

    def test_resolve_embedded_module_install_path_returns_none_when_module_missing(
        self,
        tmp_path,
    ):
        assert resolve_embedded_module_install_path(tmp_path, "auth") is None

    def test_load_toml_file_raises_for_invalid_toml(self, tmp_path):
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text("[tool.poetry\n")

        with pytest.raises(DependencySyncError, match="Invalid TOML"):
            _load_toml_file(pyproject)

    def test_module_metadata_helpers_raise_meaningful_errors(self, tmp_path):
        pyproject = tmp_path / "pyproject.toml"

        with pytest.raises(DependencySyncError, match=r"valid \[project\] table"):
            _load_project_name(pyproject, {"project": []}, "auth")

        with pytest.raises(
            DependencySyncError,
            match=r"missing \[project\]\.name",
        ):
            _load_project_name(pyproject, {"project": {}}, "auth")

        with pytest.raises(
            DependencySyncError,
            match=r"Unable to locate \[tool\.poetry\.dependencies\]",
        ):
            _load_poetry_dependencies(pyproject, {"tool": []})

        with pytest.raises(
            DependencySyncError,
            match=r"Unable to locate \[tool\.poetry\.dependencies\]",
        ):
            _load_poetry_dependencies(pyproject, {"tool": {"poetry": []}})

        with pytest.raises(
            DependencySyncError,
            match="must be a mapping",
        ):
            _load_poetry_dependencies(
                pyproject, {"tool": {"poetry": {"dependencies": []}}}
            )

        with pytest.raises(
            DependencySyncError, match="Unable to parse dependency name"
        ):
            _extract_dependency_name("!!!", "auth")

    def test_version_preference_and_toml_literal_helpers_cover_edge_cases(self):
        assert _extract_version_tuple("git+https://example.com/pkg") is None
        assert _prefer_dependency_value("^1.2.0", "^1.3.0") == "^1.3.0"
        assert _prefer_dependency_value("^1.3.0", "^1.2.0") == "^1.3.0"
        assert _prefer_dependency_value({"path": "./modules/auth"}, "^1.3.0") == {
            "path": "./modules/auth"
        }
        assert _render_toml_literal(True) == "true"
        assert _render_toml_literal(3) == "3"
        assert _render_toml_literal(1.5) == "1.5"
        assert _render_toml_literal(["auth", 2]) == '["auth", 2]'
        assert (
            _render_toml_literal({"path": "./modules/auth", "develop": True})
            == '{path = "./modules/auth", develop = true}'
        )

        with pytest.raises(
            DependencySyncError, match="Unsupported TOML dependency value"
        ):
            _render_toml_literal(object())

    def test_append_dependency_entries_rejects_invalid_rewritten_toml(self, tmp_path):
        pyproject = tmp_path / "pyproject.toml"
        original = '[tool.poetry.dependencies]\npython = "^3.14"\n'
        pyproject.write_text(original)

        with patch(
            "tomllib.loads",
            side_effect=tomllib.TOMLDecodeError("bad toml", original, 0),
        ):
            with pytest.raises(
                DependencySyncError, match="Refusing to write invalid TOML"
            ):
                _append_dependency_entries(pyproject, [("django-allauth", "^0.65.0")])

        assert pyproject.read_text() == original


class TestUnpublishedCoreWheelhouseRegression:
    """Regression: a local build must not pin an unpublished quickscale-core.

    Modules depend on the bounded ``quickscale-core`` lockstep spec.  When
    the running CLI is a locally built (not yet published) release, that
    constraint resolves to nothing on PyPI and ``quickscale apply`` dies at
    ``poetry lock`` with "which doesn't match any versions".
    ``scripts/install_global.sh`` stages the built core wheel at
    ``sys.prefix/quickscale_wheels`` so the sync resolves the local wheel
    instead.
    """

    BACKUPS_MANIFEST = (
        'name: backups\nversion: "0.87.0"\ndependencies:\n  - quickscale-core\n'
    )
    BACKUPS_PYPROJECT = (
        "[project]\n"
        'name = "quickscale-module-backups"\n\n'
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        'quickscale-core = {path = "../../quickscale_core", develop = true}\n'
    )

    def _write_backups(self, project: Path) -> None:
        _write_module_package(
            project,
            "backups",
            manifest_content=self.BACKUPS_MANIFEST,
            pyproject_content=self.BACKUPS_PYPROJECT,
        )

    def test_sync_pins_published_range_without_wheelhouse(self, tmp_path, monkeypatch):
        """Without any wheelhouse the canonical lockstep pin is used."""
        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        monkeypatch.setattr(
            "sys.prefix",
            str(tmp_path / "no-wheelhouse"),
        )
        project = _make_project(tmp_path)
        self._write_backups(project)

        sync_project_module_dependencies(project, {"backups": {}})

        assert (
            f'quickscale-core = "{QS_CORE_PIN}"'
            in (project / "pyproject.toml").read_text()
        )

    def test_sync_uses_wheelhouse_staged_beside_the_cli_install(
        self, tmp_path, monkeypatch
    ):
        """A wheelhouse at sys.prefix/quickscale_wheels replaces the PyPI pin."""
        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        install_prefix = tmp_path / "install-venv"
        wheelhouse = install_prefix / "quickscale_wheels"
        wheelhouse.mkdir(parents=True)
        (wheelhouse / "quickscale_core-0.87.0-py3-none-any.whl").write_bytes(b"wheel")
        monkeypatch.setattr(
            "sys.prefix",
            str(install_prefix),
        )

        project = _make_project(tmp_path)
        self._write_backups(project)

        sync_project_module_dependencies(project, {"backups": {}})

        project_pyproject = (project / "pyproject.toml").read_text()
        module_pyproject = (
            project / "modules" / "backups" / "pyproject.toml"
        ).read_text()

        assert f'quickscale-core = "{QS_CORE_PIN}"' not in project_pyproject
        assert "quickscale_core-0.87.0-py3-none-any.whl" in project_pyproject
        assert "quickscale_core-0.87.0-py3-none-any.whl" in module_pyproject
        assert (
            project
            / ".quickscale"
            / "wheels"
            / "quickscale_core-0.87.0-py3-none-any.whl"
        ).exists()

    def test_env_wheelhouse_still_wins_over_install_wheelhouse(
        self, tmp_path, monkeypatch
    ):
        """QS_LOCAL_WHEELHOUSE keeps priority for acceptance runs."""
        install_prefix = tmp_path / "install-venv"
        install_wheelhouse = install_prefix / "quickscale_wheels"
        install_wheelhouse.mkdir(parents=True)
        (install_wheelhouse / "quickscale_core-0.87.0-py3-none-any.whl").write_bytes(
            b"stale"
        )
        env_wheelhouse = tmp_path / "acceptance-wheels"
        env_wheelhouse.mkdir()
        (env_wheelhouse / "quickscale_core-0.87.1-py3-none-any.whl").write_bytes(b"new")

        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(env_wheelhouse))
        monkeypatch.setattr(
            "sys.prefix",
            str(install_prefix),
        )

        project = _make_project(tmp_path)
        self._write_backups(project)

        sync_project_module_dependencies(project, {"backups": {}})

        project_pyproject = (project / "pyproject.toml").read_text()
        assert "quickscale_core-0.87.1-py3-none-any.whl" in project_pyproject
        assert "quickscale_core-0.87.0-py3-none-any.whl" not in project_pyproject

    def test_explicit_wheelhouse_matches_normalized_distribution_name(
        self, tmp_path, monkeypatch
    ):
        """Wheel matching follows normalized, case-insensitive distribution names."""
        wheelhouse = tmp_path / "acceptance-wheels"
        wheelhouse.mkdir()
        wheel_name = "QUICKSCALE_CORE-0.87.1-1-py3-none-any.whl"
        (wheelhouse / wheel_name).write_bytes(b"wheel")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))

        project = _make_project(tmp_path)
        self._write_backups(project)

        sync_project_module_dependencies(project, {"backups": {}})

        project_pyproject = (project / "pyproject.toml").read_text()
        assert wheel_name in project_pyproject

    def test_explicit_wheelhouse_preserves_public_manifest_dependencies(
        self, tmp_path, monkeypatch
    ):
        """The local override applies only to the staged QuickScale distribution."""
        wheelhouse = tmp_path / "acceptance-wheels"
        wheelhouse.mkdir()
        wheel_name = "quickscale_core-0.87.1-py3-none-any.whl"
        (wheelhouse / wheel_name).write_bytes(b"wheel")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))

        project = _make_project(tmp_path)
        _write_module_package(
            project,
            "backups",
            manifest_content=(
                "name: backups\n"
                'version: "0.87.0"\n'
                "dependencies:\n"
                "  - django-storages\n"
                "  - boto3\n"
                "  - quickscale-core\n"
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-backups"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'django-storages = ">=1.14.6"\n'
                'boto3 = ">=1.43.58"\n'
                'quickscale-core = {path = "../../quickscale_core", develop = true}\n'
            ),
        )

        sync_project_module_dependencies(project, {"backups": {}})

        project_pyproject = (project / "pyproject.toml").read_text()
        module_pyproject = (
            project / "modules" / "backups" / "pyproject.toml"
        ).read_text()
        assert 'django-storages = ">=1.14.6"' in project_pyproject
        assert 'boto3 = ">=1.43.58"' in project_pyproject
        assert wheel_name in project_pyproject
        assert wheel_name in module_pyproject

    @pytest.mark.parametrize(
        "wheelhouse_value",
        ["", "relative/wheelhouse", "absolute-missing"],
    )
    def test_invalid_explicit_wheelhouse_fails_for_auth_only_selection(
        self, tmp_path, monkeypatch, wheelhouse_value
    ):
        """Explicit wheelhouse validation must not depend on local-core lookup."""
        explicit_value = (
            str(tmp_path / "missing-wheelhouse")
            if wheelhouse_value == "absolute-missing"
            else wheelhouse_value
        )
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", explicit_value)
        project = _make_project(tmp_path)
        _write_module_package(
            project,
            "auth",
            manifest_content=(
                'name: auth\nversion: "0.87.0"\ndependencies:\n  - django-allauth\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-auth"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'django-allauth = ">=65.14.1,<66.0.0"\n'
            ),
        )

        with pytest.raises(
            DependencySyncError,
            match=r"QS_LOCAL_WHEELHOUSE must name an absolute wheelhouse",
        ):
            sync_project_module_dependencies(project, {"auth": {}})

    def test_valid_explicit_wheelhouse_is_resolved_once_for_public_and_local_deps(
        self, tmp_path, monkeypatch
    ):
        """The boundary selection is reused by both dependency-sync lookups."""
        wheelhouse = tmp_path / "acceptance-wheels"
        wheelhouse.mkdir()
        wheel_name = "quickscale_core-0.87.1-py3-none-any.whl"
        (wheelhouse / wheel_name).write_bytes(b"wheel")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
        project = _make_project(tmp_path)
        self._write_backups(project)

        with patch(
            "quickscale_cli.utils._dependency_io._resolve_wheelhouse_dir",
            return_value=wheelhouse,
        ) as resolve_wheelhouse:
            sync_project_module_dependencies(project, {"backups": {}})

        resolve_wheelhouse.assert_called_once_with()

    def test_valid_explicit_wheelhouse_preserves_auth_manifest_fallback(
        self, tmp_path, monkeypatch
    ):
        """A valid override does not replace public auth dependency specs."""
        wheelhouse = tmp_path / "acceptance-wheels"
        wheelhouse.mkdir()
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
        project = _make_project(tmp_path)
        _write_module_package(
            project,
            "auth",
            manifest_content=(
                'name: auth\nversion: "0.87.0"\ndependencies:\n  - django-allauth\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-auth"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'django-allauth = ">=65.14.1,<66.0.0"\n'
            ),
        )

        sync_project_module_dependencies(project, {"auth": {}})

        project_pyproject = (project / "pyproject.toml").read_text()
        assert 'django-allauth = ">=65.14.1,<66.0.0"' in project_pyproject

    def test_malformed_explicit_wheelhouse_is_ignored_for_no_module_noop(
        self, tmp_path, monkeypatch
    ):
        """The intentional empty-selection no-op remains unchanged."""
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", "")

        result = sync_project_module_dependencies(tmp_path, {})

        assert result == ProjectDependencySyncResult()

    def test_empty_explicit_wheelhouse_is_rejected(self, tmp_path, monkeypatch):
        """A set-but-empty override is invalid rather than an implicit fallback."""
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", "")
        project = _make_project(tmp_path)
        self._write_backups(project)

        with pytest.raises(
            DependencySyncError,
            match=r"QS_LOCAL_WHEELHOUSE must name an absolute wheelhouse",
        ):
            sync_project_module_dependencies(project, {"backups": {}})

    def test_explicit_wheelhouse_without_matching_wheel_raises(
        self, tmp_path, monkeypatch
    ):
        """An explicit wheelhouse must not silently fall back to PyPI."""
        wheelhouse = tmp_path / "acceptance-wheels"
        wheelhouse.mkdir()
        (wheelhouse / "unrelated-1.0.0-py3-none-any.whl").write_bytes(b"wheel")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))

        project = _make_project(tmp_path)
        self._write_backups(project)

        with pytest.raises(
            DependencySyncError,
            match=(
                r"QS_LOCAL_WHEELHOUSE.*acceptance-wheels.*"
                r"quickscale_core-\*\.whl.*unrelated-1\.0\.0"
            ),
        ):
            sync_project_module_dependencies(project, {"backups": {}})

    def test_explicit_unmatched_wheelhouse_raises_for_module_path_patch(
        self, tmp_path, monkeypatch
    ):
        """The module-pyproject path-repair call path also fails hard."""
        wheelhouse = tmp_path / "acceptance-wheels"
        wheelhouse.mkdir()
        (wheelhouse / "unrelated-0.86.0-py3-none-any.whl").write_bytes(b"wheel")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))

        project = _make_project(tmp_path)
        _write_module_package(
            project,
            "backups",
            manifest_content=('name: backups\nversion: "0.87.0"\ndependencies: []\n'),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-backups"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'quickscale-core = {path = "../../quickscale_core", develop = true}\n'
            ),
        )

        with pytest.raises(
            DependencySyncError,
            match=(
                r"QS_LOCAL_WHEELHOUSE.*acceptance-wheels.*"
                r"quickscale_core-\*\.whl.*unrelated-0\.86\.0"
            ),
        ):
            sync_project_module_dependencies(project, {"backups": {}})


class TestAuthModuleConfig:
    """Tests for the auth configurator's manifest-backed defaults."""

    def test_auth_default_config_omits_legacy_social_providers(self):
        """New auth defaults should not emit the removed social provider surface."""
        config = MODULE_CONFIGURATOR_REGISTRY["auth"].get_defaults()

        assert "social_providers" not in config
        assert config["authentication_method"] == "email"

    def test_configure_auth_non_interactive_with_canonical_keys(self, capsys):
        """Canonical keys pass through non-interactive auth config."""
        config = MODULE_CONFIGURATOR_REGISTRY["auth"].configure(
            non_interactive=True,
            existing_config={
                "registration_enabled": False,
                "email_verification": "none",
                "authentication_method": "email",
            },
        )

        output = capsys.readouterr().out

        assert config["registration_enabled"] is False
        assert "Allow new user registration: False" in output

    def test_non_interactive_config_refuses_a_mapping_list_option(self):
        """A raw mapping is not a list spelling; the declared type still fails."""
        with pytest.raises(click.Abort):
            MODULE_CONFIGURATOR_REGISTRY["notifications"].configure(
                non_interactive=True,
                existing_config={
                    "allowed_tags": {"ops": True},
                    "default_tags": [],
                },
            )

    def test_non_interactive_config_accepts_a_comma_string_list_option(self):
        """A comma string is an accepted list spelling and loads canonical."""
        config = MODULE_CONFIGURATOR_REGISTRY["notifications"].configure(
            non_interactive=True,
            existing_config={
                "allowed_tags": "quickscale, transactional",
                "default_tags": "quickscale",
            },
        )

        assert config["allowed_tags"] == ["quickscale", "transactional"]
        assert config["default_tags"] == ["quickscale"]

    def test_interactive_config_does_not_launder_a_mapping_default(self):
        """Accepting every prompt never turns a stored mapping into a list."""

        def _prompt(_description, **kwargs):
            return kwargs.get("default", "")

        with (
            patch("click.prompt", side_effect=_prompt),
            patch("click.confirm", return_value=True),
        ):
            config = MODULE_CONFIGURATOR_REGISTRY["notifications"].configure(
                existing_config={
                    "allowed_tags": {
                        "quickscale": True,
                        "transactional": True,
                        "ops": True,
                    },
                    "default_tags": [],
                },
            )

        assert config["allowed_tags"] == [
            "quickscale",
            "transactional",
            "notifications",
            "auth",
            "forms",
            "ops",
            "testing",
        ]
        assert config["default_tags"] == ["quickscale", "transactional"]


class TestModuleWiringSpecs:
    """Regression tests for module wiring spec collisions"""

    def test_analytics_wiring_emits_flat_settings(self):
        """Analytics wiring should emit flat settings plus the analytics app."""
        specs = _build_specs(
            {
                "analytics": {
                    "posthog_api_key_env_var": "OPS_POSTHOG_API_KEY",
                    "posthog_host": "https://eu.i.posthog.com",
                    "exclude_staff": True,
                    "anonymous_by_default": False,
                }
            }
        )

        apps, _, settings, _ = collect_wiring(specs)

        assert "quickscale_modules_analytics" in apps
        assert settings["QS_ANALYTICS_ENABLED"] is True
        assert settings["QS_ANALYTICS_PROVIDER"] == "posthog"
        assert settings["QS_ANALYTICS_POSTHOG_API_KEY_ENV_VAR"] == "OPS_POSTHOG_API_KEY"
        assert settings["QS_ANALYTICS_POSTHOG_HOST"] == "https://eu.i.posthog.com"
        assert settings["QS_ANALYTICS_EXCLUDE_STAFF"] is True
        assert settings["QS_ANALYTICS_ANONYMOUS_BY_DEFAULT"] is False

    def test_analytics_wiring_disabled_keeps_app_and_omits_public_urls(self):
        """Rule 1 (D3): disabled analytics keeps the app and drops its public URLs."""
        specs = _build_specs({"analytics": {"enabled": False}})

        apps, _, settings, _ = collect_wiring(specs)

        assert "quickscale_modules_analytics" in apps
        assert specs["analytics"].url_includes == ()
        assert settings["QS_ANALYTICS_ENABLED"] is False
        assert settings["QS_ANALYTICS_POSTHOG_API_KEY"] == (
            "__QS_ENV__:POSTHOG_API_KEY"
        )

    def test_analytics_wiring_includes_module_owned_urls(self):
        """Analytics wiring should include the module-owned URL mount."""
        specs = _build_specs(
            {"analytics": {"posthog_host": "https://eu.i.posthog.com"}}
        )

        assert specs["analytics"].url_includes == (
            ("analytics/", "quickscale_modules_analytics.urls"),
        )

    def test_blog_and_listings_markdownx_media_path_comes_from_storage(self):
        """`MARKDOWNX_MEDIA_PATH` is storage's, stable with blog and listings."""
        specs = _build_specs(
            {
                "blog": {
                    "posts_per_page": 10,
                    "rss_enabled": True,
                    "api_rate_limit": "5/hour",
                },
                "listings": {"per_page": 12},
                "storage": {},
            }
        )
        _, _, settings, _ = collect_wiring(specs)

        assert settings["MARKDOWNX_MEDIA_PATH"] == "markdownx/"
        blog_spec = specs["blog"]
        listings_spec = specs["listings"]
        assert "MARKDOWNX_MEDIA_PATH" not in blog_spec.settings
        assert "MARKDOWNX_MEDIA_PATH" not in listings_spec.settings

    def test_listings_wiring_defers_markdownx_urls_to_storage(self):
        """Listings mounts only its own include; storage owns the editor mount."""
        specs = _build_specs({"listings": {"per_page": 12}})

        assert specs["listings"].url_includes == (
            ("listings/", "quickscale_modules_listings.urls"),
        )

    def test_blog_wiring_without_rss_keeps_only_its_own_mount(self):
        """Blog wiring drops the shared editor mount and keeps its own URLs."""
        specs = _build_specs(
            {
                "blog": {
                    "posts_per_page": 10,
                    "rss_enabled": False,
                    "api_rate_limit": "15/minute",
                }
            }
        )

        _, _, settings, urls = collect_wiring(specs)

        assert settings["QS_BLOG_RSS_ENABLED"] is False
        assert settings["QS_BLOG_API_RATE_LIMIT"] == "15/minute"
        assert ("blog/", "quickscale_modules_blog.urls") in urls
        assert ("markdownx/", "quickscale_modules_blog.markdownx_urls") not in urls

    def test_storage_wiring_local_keeps_filesystem_defaults(self):
        """Storage wiring should not force STORAGES override for local backend."""
        specs = _build_specs(
            {
                "storage": {
                    "backend": "local",
                    "media_url": "/media/",
                    "public_base_url": "",
                }
            }
        )

        _, _, settings, _ = collect_wiring(specs)

        assert settings["QS_STORAGE_BACKEND"] == "local"
        assert settings["MEDIA_URL"] == "/media/"
        assert "STORAGES" not in settings

    def test_storage_wiring_s3_sets_s3_backend(self):
        """Storage wiring should configure S3-compatible backend in cloud mode."""
        specs = _build_specs(
            {
                "storage": {
                    "backend": "s3",
                    "media_url": "/media/",
                    "public_base_url": "https://cdn.example.com/media",
                    "bucket_name": "assets",
                    "endpoint_url": "",
                    "region_name": "us-east-1",
                    STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION: "AWS_ACCESS_KEY_ID",
                    STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION: "AWS_SECRET_ACCESS_KEY",
                    "default_acl": "",
                    "querystring_auth": False,
                }
            }
        )

        _, _, settings, _ = collect_wiring(specs)

        assert settings["QS_STORAGE_BACKEND"] == "s3"
        assert (
            settings["STORAGES"]["default"]["BACKEND"]
            == "quickscale_modules_storage._backends.UniqueKeyS3Storage"
        )
        assert (
            settings["STORAGES"]["staticfiles"]["BACKEND"]
            == "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
        assert settings["QS_STORAGE_PUBLIC_BASE_URL"] == (
            "https://cdn.example.com/media"
        )
        assert settings["AWS_STORAGE_BUCKET_NAME"] == "assets"
        assert settings["AWS_QUERYSTRING_AUTH"] is False

    def test_storage_wiring_invalid_backend_raises_manifest_error(self):
        """Storage wiring must fail closed on invalid backends."""
        from quickscale_core.manifest.loader import ManifestError

        with pytest.raises(ManifestError, match="modules.storage.backend"):
            _build_specs(
                {
                    "storage": {
                        "backend": "invalid",
                        "media_url": "media",
                        "public_base_url": "",
                    }
                }
            )

    def test_storage_wiring_r2_sets_optional_provider_settings(self):
        """Storage wiring should emit __QS_ENV__ markers for credential options."""
        specs = _build_specs(
            {
                "storage": {
                    "backend": "r2",
                    "media_url": "https://cdn.example.com/",
                    "public_base_url": "https://cdn.example.com",
                    "bucket_name": "assets",
                    "endpoint_url": "https://account.r2.cloudflarestorage.com",
                    "region_name": "auto",
                    STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION: "AWS_MY_ACCESS_KEY_ID",
                    STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION: "AWS_MY_SECRET_ACCESS_KEY",
                    "default_acl": "public-read",
                    "querystring_auth": True,
                }
            }
        )

        _, _, settings, _ = collect_wiring(specs)

        assert settings["QS_STORAGE_BACKEND"] == "r2"
        assert settings["MEDIA_URL"] == "https://cdn.example.com/"
        assert settings["QS_STORAGE_PUBLIC_BASE_URL"] == "https://cdn.example.com"
        assert (
            settings["AWS_S3_ENDPOINT_URL"]
            == "https://account.r2.cloudflarestorage.com"
        )
        assert settings["AWS_S3_REGION_NAME"] == "auto"
        assert settings["AWS_ACCESS_KEY_ID"] == "__QS_ENV__:AWS_MY_ACCESS_KEY_ID"
        assert (
            settings["AWS_SECRET_ACCESS_KEY"] == "__QS_ENV__:AWS_MY_SECRET_ACCESS_KEY"
        )
        assert settings["AWS_DEFAULT_ACL"] == "public-read"
        assert settings["AWS_QUERYSTRING_AUTH"] is True

    def test_auth_wiring_supports_canonical_keys_and_username_mode(self):
        """Auth wiring passes canonical keys through to settings correctly."""
        specs = _build_specs(
            {
                "auth": {
                    "registration_enabled": False,
                    "authentication_method": "username",
                    "email_verification": "mandatory",
                }
            }
        )

        _, _, settings, urls = collect_wiring(specs)

        assert settings["ACCOUNT_ALLOW_REGISTRATION"] is False
        assert settings["ACCOUNT_LOGIN_METHODS"] == {"username"}
        assert settings["ACCOUNT_SIGNUP_FIELDS"] == [
            "username*",
            "password1*",
            "password2*",
        ]
        assert ("accounts/", "allauth.urls") in urls

    def test_auth_wiring_supports_both_authentication_mode(self):
        """Auth wiring should generate combined login/signup fields for both mode."""
        specs = _build_specs(
            {
                "auth": {
                    "registration_enabled": True,
                    "authentication_method": "both",
                    "email_verification": "optional",
                }
            }
        )

        _, _, settings, _ = collect_wiring(specs)

        assert settings["ACCOUNT_LOGIN_METHODS"] == {"email", "username"}
        assert settings["ACCOUNT_SIGNUP_FIELDS"] == [
            "email*",
            "username*",
            "password1*",
            "password2*",
        ]

    def test_forms_wiring_keeps_the_submit_throttle_rate_without_submissions_api(self):
        """The public submit throttle keeps its rate when the admin API is off."""
        specs = _build_specs(
            {
                "forms": {
                    "submissions_per_page": 15,
                    "spam_protection_enabled": False,
                    "rate_limit": "10/minute",
                    "retention_days": 14,
                    "api_enabled": False,
                }
            }
        )

        _, _, settings, _ = collect_wiring(specs)

        assert settings["QS_FORMS_SUBMISSIONS_PER_PAGE"] == 15
        assert settings["QS_FORMS_SPAM_PROTECTION_ENABLED"] is False
        assert settings["QS_FORMS_RATE_LIMIT"] == "10/minute"
        assert settings["QS_FORMS_RETENTION_DAYS"] == 14
        assert settings["QS_FORMS_API_ENABLED"] is False
        assert "REST_FRAMEWORK" not in settings
        assert collect_throttle_scopes(specs) == {
            "quickscale_forms_submit": "10/minute",
        }

    def test_crm_and_forms_wiring_do_not_collide_on_rest_framework(self):
        """CRM and forms wiring should keep distinct module-owned settings."""
        specs = _build_specs(
            {
                "crm": {
                    "api_enabled": True,
                    "deals_per_page": 10,
                    "contacts_per_page": 20,
                },
                "forms": {
                    "submissions_per_page": 15,
                    "spam_protection_enabled": True,
                    "rate_limit": "10/minute",
                    "retention_days": 14,
                    "api_enabled": True,
                },
            }
        )

        apps, _, settings, urls = collect_wiring(specs)

        assert "rest_framework" in apps
        assert "django_filters" in apps
        assert settings["QS_CRM_API_ENABLED"] is True
        assert settings["QS_CRM_DEALS_PER_PAGE"] == 10
        assert settings["QS_CRM_CONTACTS_PER_PAGE"] == 20
        assert settings["QS_FORMS_SUBMISSIONS_PER_PAGE"] == 15
        assert settings["QS_FORMS_API_ENABLED"] is True
        assert "REST_FRAMEWORK" not in settings
        assert collect_throttle_scopes(specs) == {
            "quickscale_forms_submit": "10/minute",
        }
        assert ("crm/", "quickscale_modules_crm.urls") in urls
        assert ("forms/", "quickscale_modules_forms.urls") in urls

    def test_manifest_entry_point_raises_for_unknown_modules(self):
        """Unknown modules should raise ManifestAdapterNotFound at the entry point."""
        from quickscale_core.manifest.entry_point import ManifestAdapterNotFound

        with pytest.raises(ManifestAdapterNotFound):
            build_manifest_wiring_spec("unknown", {})

        # Known modules still resolve successfully.
        storage_spec = build_manifest_wiring_spec("storage", {"backend": "local"})
        assert storage_spec is not None

    def test_social_wiring_creates_managed_backend_transport(self):
        """Social wiring should emit fixed-route settings and managed transport files."""
        specs = _build_specs(
            {
                "social": {
                    "layout_variant": "GRID",
                    "provider_allowlist": ["Twitter", "YouTube"],
                    "cache_ttl_seconds": 600,
                    "links_per_page": 18,
                    "embeds_per_page": 9,
                }
            },
            project_package="myproject",
        )

        _, _, settings, urls = collect_wiring(specs)
        social_spec = specs["social"]
        managed_social_views = social_spec.managed_files[
            "quickscale_managed/social_views.py"
        ]

        assert settings["QS_SOCIAL_LINK_TREE_PATH"] == SOCIAL_LINK_TREE_PATH
        assert settings["QS_SOCIAL_EMBEDS_PATH"] == SOCIAL_EMBEDS_PATH
        assert (
            settings["QS_SOCIAL_INTEGRATION_BASE_PATH"] == SOCIAL_INTEGRATION_BASE_PATH
        )
        assert (
            settings["QS_SOCIAL_INTEGRATION_EMBEDS_PATH"]
            == SOCIAL_INTEGRATION_EMBEDS_PATH
        )
        assert settings["QS_SOCIAL_PROVIDER_ALLOWLIST"] == ["x", "youtube"]
        assert settings["QS_SOCIAL_EMBED_PROVIDER_ALLOWLIST"] == ["youtube"]
        assert urls == [
            ("social/", "quickscale_modules_social.urls"),
            ("_quickscale/social/", "myproject.quickscale_managed.social_urls"),
        ]
        assert "quickscale_managed/__init__.py" in social_spec.managed_files
        assert "quickscale_managed/social_urls.py" in social_spec.managed_files
        assert "quickscale_managed/social_views.py" in social_spec.managed_files
        assert "quickscale_modules_social.services" in managed_social_views
        assert "build_social_link_tree_payload" in managed_social_views
        assert "build_social_embeds_payload" in managed_social_views
        assert "SocialLinkTreePayloadView" in managed_social_views
        assert "JsonResponse" not in managed_social_views

    def test_social_wiring_requires_project_package(self):
        """Social managed transport wiring should require the generated package name."""
        with pytest.raises(ValueError, match="project_package is required"):
            _build_specs({"social": {}})

    def test_build_specs_recovers_from_cleared_registry(self):
        """_build_specs() must recover when MANIFEST_ADAPTER_REGISTRY is
        cleared by a prior test.

        The internal ``refresh_managed_adapters()`` call should re-populate the *managed* adapter
        entries for all twelve module-owned adapters so that every ``_build_specs()``
        invocation using a managed module is self-contained regardless
        of prior suite mutations.
        """
        original = dict(MANIFEST_ADAPTER_REGISTRY)
        try:
            MANIFEST_ADAPTER_REGISTRY.clear()
            specs = _build_specs({"billing": {"enabled": True, "currency": "usd"}})
            apps, _, settings, _ = collect_wiring(specs)
            assert "quickscale_modules_billing" in apps
            assert settings["QS_BILLING_ENABLED"] is True
        finally:
            MANIFEST_ADAPTER_REGISTRY.clear()
            MANIFEST_ADAPTER_REGISTRY.update(original)


class TestFormsModuleConfig:
    """Tests for the forms module configurator (manifest-driven)."""

    def test_configure_forms_non_interactive_uses_defaults(self, capsys):
        entry = MODULE_CONFIGURATOR_REGISTRY["forms"]
        config = entry.configure(non_interactive=True)

        output = capsys.readouterr().out

        assert config == entry.get_defaults()
        assert "Using default forms module configuration" in output
        assert "Number of submissions shown per page in admin.: 25" in output

    @patch("quickscale_cli.commands.module_config.click.prompt")
    @patch("quickscale_cli.commands.module_config.click.confirm")
    def test_configure_forms_interactive(self, mock_confirm, mock_prompt):
        mock_confirm.side_effect = [False, False, False, False]
        mock_prompt.side_effect = [40, 25, 5, 7200, "10/minute", 30]

        config = MODULE_CONFIGURATOR_REGISTRY["forms"].configure(non_interactive=False)

        assert config == {
            "enabled": False,
            "submissions_per_page": 40,
            "per_page": 25,
            "spam_protection_enabled": False,
            "signed_time_token_enabled": False,
            "signed_time_token_min_age_seconds": 5,
            "signed_time_token_max_age_seconds": 7200,
            "rate_limit": "10/minute",
            "retention_days": 30,
            "api_enabled": False,
        }


class TestStorageModuleConfig:
    """Tests for storage module configurator registration and validation."""

    def test_storage_default_config_keys_match_manifest_contract_intent(self):
        config = MODULE_CONFIGURATOR_REGISTRY["storage"].get_defaults()
        assert config["backend"] == "local"
        assert config["media_url"] == "/media/"
        assert "custom_domain" not in config
        assert config["querystring_auth"] is False
        assert config[STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION] == "AWS_ACCESS_KEY_ID"
        assert (
            config[STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION] == "AWS_SECRET_ACCESS_KEY"
        )

    def test_storage_in_module_configurators(self):
        assert "storage" in MODULE_CONFIGURATOR_REGISTRY
        config = MODULE_CONFIGURATOR_REGISTRY["storage"].configure(non_interactive=True)
        assert config["backend"] == "local"

    def test_storage_local_defaults_are_valid(self):
        entry = MODULE_CONFIGURATOR_REGISTRY["storage"]
        assert (
            validate_module_options(
                load_module_manifest_with_fallback("storage"), entry.get_defaults()
            )
            == []
        )

    def test_storage_empty_mapping_resolves_to_defaults(self):
        assert (
            resolve_manifest_module_options("storage", {})
            == MODULE_CONFIGURATOR_REGISTRY["storage"].get_defaults()
        )

    def test_storage_cloud_backend_requires_credential_env_var_names(self):
        issues = validate_module_options(
            load_module_manifest_with_fallback("storage"),
            {
                "backend": "s3",
                STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION: "",
                STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION: "",
            },
        )

        assert any(STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION in issue for issue in issues)
        assert any(
            STORAGE_SECRET_ACCESS_KEY_ENV_VAR_OPTION in issue for issue in issues
        )

    def test_storage_rejects_literal_aws_access_key_id(self):
        issues = validate_module_options(
            load_module_manifest_with_fallback("storage"),
            {
                "backend": "s3",
                STORAGE_ACCESS_KEY_ID_ENV_VAR_OPTION: "AKIAFAKEACCESSKEY123",
            },
        )

        assert sum("must match pattern" in issue for issue in issues) == 1

    def test_storage_rejects_retired_raw_credentials(self):
        issues = validate_module_options(
            load_module_manifest_with_fallback("storage"),
            {"access_key_id": "raw-secret"},
        )

        assert any("access_key_id_env_var" in issue for issue in issues)

    @patch("quickscale_cli.commands.module_config.click.prompt")
    @patch("quickscale_cli.commands.module_config.click.confirm")
    def test_configure_storage_interactive_defaults(self, mock_confirm, mock_prompt):
        """Interactive prompts default to the manifest's declared values."""
        mock_confirm.side_effect = lambda message, **kwargs: kwargs.get("default")
        mock_prompt.side_effect = lambda message, **kwargs: kwargs.get("default")

        config = MODULE_CONFIGURATOR_REGISTRY["storage"].configure(
            non_interactive=False
        )

        assert config == MODULE_CONFIGURATOR_REGISTRY["storage"].get_defaults()


class TestAnalyticsModuleConfig:
    """Tests for analytics module configurator registration and wiring."""

    def test_analytics_default_config_keys_match_manifest_contract_intent(self):
        config = MODULE_CONFIGURATOR_REGISTRY["analytics"].get_defaults()

        assert config["enabled"] is True
        assert config["provider"] == "posthog"
        assert config["posthog_api_key_env_var"] == "POSTHOG_API_KEY"
        assert config["posthog_host"] == ""
        assert config["exclude_debug"] is True
        assert config["exclude_staff"] is False
        assert config["anonymous_by_default"] is True

    def test_analytics_in_module_configurators(self):
        assert "analytics" in MODULE_CONFIGURATOR_REGISTRY

        config = MODULE_CONFIGURATOR_REGISTRY["analytics"].configure(
            non_interactive=True,
            existing_config={"posthog_host": "https://eu.i.posthog.com"},
        )

        assert config["enabled"] is True
        assert config["provider"] == "posthog"
        assert config["posthog_host"] == "https://eu.i.posthog.com"
        assert config["anonymous_by_default"] is True

    @patch("quickscale_cli.commands.module_config.click.prompt")
    @patch("quickscale_cli.commands.module_config.click.confirm")
    def test_configure_analytics_interactive(self, mock_confirm, mock_prompt):
        """Interactive analytics configuration should normalize custom values."""
        mock_confirm.side_effect = [True, True, False, True]
        mock_prompt.side_effect = [
            "POSTHOG",
            "OPS_POSTHOG_API_KEY",
            "eu.i.posthog.com/",
        ]

        config = MODULE_CONFIGURATOR_REGISTRY["analytics"].configure(
            non_interactive=False
        )

        assert config["enabled"] is True
        assert config["provider"] == "posthog"
        assert config["posthog_api_key_env_var"] == "OPS_POSTHOG_API_KEY"
        assert config["posthog_host"] == "https://eu.i.posthog.com"
        assert config["exclude_debug"] is True
        assert config["exclude_staff"] is False
        assert config["anonymous_by_default"] is True


class TestBillingModuleConfig:
    """Tests for billing module configurator registration and normalization."""

    def test_billing_default_config_keys_match_manifest_contract_intent(self):
        config = MODULE_CONFIGURATOR_REGISTRY["billing"].get_defaults()

        assert config["enabled"] is True
        assert config["publishable_key_env_var"] == "STRIPE_PUBLISHABLE_KEY"
        assert config["secret_key_env_var"] == "STRIPE_SECRET_KEY"
        assert config["webhook_secret_env_var"] == "QS_BILLING_WEBHOOK_SECRET"
        assert config["currency"] == "usd"
        assert config["api_rate_limit"] == "30/hour"

    def test_billing_in_module_configurators(self):
        assert "billing" in MODULE_CONFIGURATOR_REGISTRY

        config = MODULE_CONFIGURATOR_REGISTRY["billing"].configure(non_interactive=True)

        assert config["enabled"] is True
        assert config["currency"] == "usd"

    @patch("quickscale_cli.commands.module_config.click.prompt")
    @patch("quickscale_cli.commands.module_config.click.confirm")
    def test_configure_billing_interactive_normalizes_values(
        self,
        mock_confirm,
        mock_prompt,
    ):
        mock_confirm.return_value = True
        mock_prompt.side_effect = [
            "  OPS_STRIPE_PUBLISHABLE_KEY  ",
            " OPS_STRIPE_SECRET_KEY ",
            "  OPS_BILLING_WEBHOOK_SECRET ",
            " EUR ",
            " 10/hour ",
            25,
            25,
        ]

        config = MODULE_CONFIGURATOR_REGISTRY["billing"].configure(
            non_interactive=False
        )

        assert config == {
            "enabled": True,
            "publishable_key_env_var": "OPS_STRIPE_PUBLISHABLE_KEY",
            "secret_key_env_var": "OPS_STRIPE_SECRET_KEY",
            "webhook_secret_env_var": "OPS_BILLING_WEBHOOK_SECRET",
            "currency": "eur",
            "api_rate_limit": "10/hour",
            "transactions_per_page": 25,
            "plans_per_page": 25,
        }


# ============================================================================
# Backups module configuration
# ============================================================================


class TestBackupsModuleConfig:
    """Tests for backups module configurator registration and validation."""

    def test_backups_default_config_keys_match_manifest_contract_intent(self):
        config = MODULE_CONFIGURATOR_REGISTRY["backups"].get_defaults()
        assert config["retention_days"] == 14
        assert config["naming_prefix"] == "db"
        assert config["target_mode"] == "local"
        assert (
            config["remote_access_key_id_env_var"] == "QS_BACKUPS_REMOTE_ACCESS_KEY_ID"
        )
        assert (
            config["remote_secret_access_key_env_var"]
            == "QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY"
        )
        assert config["automation_enabled"] is False

    def test_backups_in_module_configurators(self):
        assert "backups" in MODULE_CONFIGURATOR_REGISTRY
        config = MODULE_CONFIGURATOR_REGISTRY["backups"].configure(non_interactive=True)
        assert config["target_mode"] == "local"

    def test_backups_local_defaults_are_valid(self):
        entry = MODULE_CONFIGURATOR_REGISTRY["backups"]
        assert (
            validate_module_options(
                load_module_manifest_with_fallback("backups"), entry.get_defaults()
            )
            == []
        )

    def test_backups_empty_mapping_resolves_to_defaults(self):
        assert (
            resolve_manifest_module_options("backups", {})
            == MODULE_CONFIGURATOR_REGISTRY["backups"].get_defaults()
        )

    def test_backups_private_remote_requires_remote_fields(self):
        issues = validate_module_options(
            load_module_manifest_with_fallback("backups"),
            {"target_mode": "private_remote"},
        )

        assert any("remote_bucket_name" in issue for issue in issues)
        assert any("one of" in issue for issue in issues)

    def test_backups_rejects_invalid_env_var_names(self):
        issues = validate_module_options(
            load_module_manifest_with_fallback("backups"),
            {
                "target_mode": "private_remote",
                "remote_bucket_name": "private-bucket",
                "remote_region_name": "auto",
                "remote_access_key_id_env_var": "ops-backups-access-key-id",
                "remote_secret_access_key_env_var": "ops-backups-secret-access-key",
            },
        )

        assert sum("must match pattern" in issue for issue in issues) == 2
        assert any("remote_access_key_id_env_var" in issue for issue in issues)
        assert any("remote_secret_access_key_env_var" in issue for issue in issues)

    def test_backups_rejects_literal_aws_access_key_id(self):
        issues = validate_module_options(
            load_module_manifest_with_fallback("backups"),
            {
                "target_mode": "private_remote",
                "remote_bucket_name": "private-bucket",
                "remote_region_name": "auto",
                "remote_access_key_id_env_var": "AKIAIOSFODNN7EXAMPLE",
            },
        )

        assert any(
            "must match pattern" in issue and "AKIA" in issue for issue in issues
        )

    @patch("quickscale_cli.commands.module_config.click.prompt")
    @patch("quickscale_cli.commands.module_config.click.confirm")
    def test_configure_backups_interactive_local(self, mock_confirm, mock_prompt):
        mock_confirm.return_value = False
        mock_prompt.side_effect = [
            30,
            "ops",
            "local",
            ".private/backups",
            "",
            "backups/private",
            "",
            "",
            "OPS_ACCESS_KEY_ID",
            "OPS_SECRET_ACCESS_KEY",
            "0 2 * * *",
        ]

        config = MODULE_CONFIGURATOR_REGISTRY["backups"].configure(
            non_interactive=False
        )

        assert config["target_mode"] == "local"
        assert config["retention_days"] == 30
        assert config["naming_prefix"] == "ops"
        assert config["local_directory"] == ".private/backups"

    @patch("quickscale_cli.commands.module_config.click.prompt")
    @patch("quickscale_cli.commands.module_config.click.confirm")
    def test_configure_backups_interactive_private_remote(
        self,
        mock_confirm,
        mock_prompt,
    ):
        mock_confirm.return_value = True
        mock_prompt.side_effect = [
            14,
            "db",
            "private_remote",
            ".quickscale/backups",
            "private-bucket",
            "ops/backups",
            "https://account.r2.example.com",
            "auto",
            "OPS_BACKUPS_ACCESS_KEY_ID",
            "OPS_BACKUPS_SECRET_ACCESS_KEY",
            "0 3 * * *",
        ]

        config = MODULE_CONFIGURATOR_REGISTRY["backups"].configure(
            non_interactive=False
        )

        assert config["target_mode"] == "private_remote"
        assert config["remote_bucket_name"] == "private-bucket"
        assert config["remote_prefix"] == "ops/backups"
        assert config["remote_access_key_id_env_var"] == "OPS_BACKUPS_ACCESS_KEY_ID"
        assert (
            config["remote_secret_access_key_env_var"]
            == "OPS_BACKUPS_SECRET_ACCESS_KEY"
        )
        assert config["automation_enabled"] is True
        assert config["schedule"] == "0 3 * * *"

    def test_backups_wiring_sets_private_settings_without_public_urls(self):
        specs = _build_specs(
            {
                "backups": {
                    "retention_days": 14,
                    "naming_prefix": "db",
                    "target_mode": "private_remote",
                    "local_directory": ".quickscale/backups",
                    "remote_bucket_name": "private-bucket",
                    "remote_prefix": "ops/backups",
                    "remote_endpoint_url": "https://account.r2.example.com",
                    "remote_region_name": "auto",
                    "remote_access_key_id_env_var": "QS_BACKUPS_REMOTE_ACCESS_KEY_ID",
                    "remote_secret_access_key_env_var": "QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY",
                    "automation_enabled": True,
                    "schedule": "0 2 * * *",
                }
            }
        )

        _, _, settings, _ = collect_wiring(specs)

        assert settings["QS_BACKUPS_TARGET_MODE"] == "private_remote"
        assert settings["QS_BACKUPS_REMOTE_BUCKET_NAME"] == "private-bucket"
        assert settings["QS_BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR"] == (
            "QS_BACKUPS_REMOTE_ACCESS_KEY_ID"
        )
        assert settings["QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR"] == (
            "QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY"
        )
        assert "QS_STORAGE_PUBLIC_BASE_URL" not in settings
        assert "MEDIA_URL" not in settings


class TestNotificationsModuleConfig:
    """Tests for notifications module configurator registration and wiring."""

    def test_notifications_default_config_keys_match_manifest_contract_intent(self):
        config = MODULE_CONFIGURATOR_REGISTRY["notifications"].get_defaults()

        assert config["enabled"] is True
        assert config["sender_name"] == "QuickScale"
        assert config["sender_email"] == "noreply@example.com"
        assert config["resend_domain"] == ""
        assert config["resend_api_key_env_var"] == "RESEND_API_KEY"

    def test_notifications_in_module_configurators(self):
        assert "notifications" in MODULE_CONFIGURATOR_REGISTRY

        config = configure_module_from_manifest("notifications", non_interactive=True)

        assert config["enabled"] is True
        assert config["sender_email"] == "noreply@example.com"
        assert config["resend_domain"] == ""
        assert config["default_tags"] == ["quickscale", "transactional"]

    def test_configure_notifications_non_interactive_rejects_live_placeholder_sender(
        self,
    ):
        """Configurator should fail when existing config targets live Resend with the placeholder sender."""
        with pytest.raises(click.Abort):
            configure_module_from_manifest(
                "notifications",
                non_interactive=True,
                existing_config={
                    "enabled": True,
                    "sender_name": "QuickScale",
                    "sender_email": "noreply@example.com",
                    "resend_domain": "mg.example.com",
                },
            )

    def test_notifications_wiring_stays_console_safe_by_default(self):
        specs = _build_specs(
            {
                "notifications": {
                    "enabled": True,
                    "sender_name": "QuickScale",
                    "sender_email": "noreply@example.com",
                    "reply_to_email": "",
                    "resend_domain": "",
                    "resend_api_key_env_var": "RESEND_API_KEY",
                    "webhook_secret_env_var": "",
                    "default_tags": ["quickscale", "transactional"],
                    "allowed_tags": ["quickscale", "transactional", "ops"],
                    "webhook_ttl_seconds": 300,
                }
            }
        )

        apps, _, settings, urls = collect_wiring(specs)

        assert "rest_framework" in apps
        assert (
            settings["EMAIL_BACKEND"]
            == "django.core.mail.backends.console.EmailBackend"
        )
        assert settings["DEFAULT_FROM_EMAIL"] == "noreply@example.com"
        assert "QS_NOTIFICATIONS_ENABLED" in settings
        assert ("notifications/", "quickscale_modules_notifications.urls") in urls

    def test_notifications_wiring_live_delivery_owns_email_backend(self):
        specs = _build_specs(
            {
                "notifications": {
                    "enabled": True,
                    "sender_name": "Ops",
                    "sender_email": "ops@example.com",
                    "reply_to_email": "support@example.com",
                    "resend_domain": "mg.example.com",
                    "resend_api_key_env_var": "OPS_RESEND_API_KEY",
                    "webhook_secret_env_var": "OPS_NOTIFICATIONS_WEBHOOK_SECRET",
                    "default_tags": ["quickscale", "ops"],
                    "allowed_tags": ["quickscale", "ops", "transactional"],
                    "webhook_ttl_seconds": 600,
                }
            }
        )

        apps, _, settings, _ = collect_wiring(specs)

        assert "anymail" in apps
        assert settings["EMAIL_BACKEND"] == "anymail.backends.resend.EmailBackend"
        assert settings["QS_NOTIFICATIONS_RESEND_DOMAIN"] == "mg.example.com"
        assert (
            settings["QS_NOTIFICATIONS_RESEND_API_KEY_ENV_VAR"] == "OPS_RESEND_API_KEY"
        )

    def test_notifications_wiring_disabled_retains_email_settings(self):
        specs = _build_specs(
            {
                "notifications": {
                    "enabled": False,
                    "sender_name": "Ops",
                    "sender_email": "ops@example.com",
                }
            }
        )

        apps, _, settings, _ = collect_wiring(specs)

        assert "quickscale_modules_notifications" in apps
        # Rule 1 (D3): the settings surface is retained while off; delivery
        # is refused at the runtime service boundary instead.
        assert settings["EMAIL_BACKEND"] == (
            "django.core.mail.backends.console.EmailBackend"
        )
        assert settings["DEFAULT_FROM_EMAIL"] == "ops@example.com"


class TestConvertedConfiguratorListInput:
    """The generic configurator canonicalizes declared list values first."""

    def test_notifications_string_tag_lists_are_canonicalized(self):
        config = configure_module_from_manifest(
            "notifications",
            non_interactive=True,
            existing_config={"default_tags": "quickscale, transactional"},
        )
        assert config["default_tags"] == ["quickscale", "transactional"]

    def test_social_string_provider_allowlist_is_canonicalized(self):
        config = configure_module_from_manifest(
            "social",
            non_interactive=True,
            existing_config={"provider_allowlist": "youtube, twitter"},
        )
        assert config["provider_allowlist"] == ["youtube", "x"]

    @patch("quickscale_cli.commands.module_config.click.prompt")
    @patch("quickscale_cli.commands.module_config.click.confirm")
    def test_interactive_accepts_canonicalized_stored_list_defaults(
        self, mock_confirm, mock_prompt
    ):
        """Accepting every displayed default preserves the canonical lists."""
        mock_confirm.return_value = True
        mock_prompt.side_effect = lambda *args, **kwargs: kwargs.get("default", "")

        notifications = configure_module_from_manifest(
            "notifications",
            non_interactive=False,
            existing_config={"default_tags": "quickscale, transactional"},
        )
        assert notifications["default_tags"] == ["quickscale", "transactional"]

        social = configure_module_from_manifest(
            "social",
            non_interactive=False,
            existing_config={"provider_allowlist": "youtube, twitter"},
        )
        assert social["provider_allowlist"] == ["youtube", "x"]


class TestSocialModuleConfig:
    """Tests for social module configurator registration and wiring."""

    def test_social_default_config_keys_match_manifest_contract_intent(self):
        config = MODULE_CONFIGURATOR_REGISTRY["social"].get_defaults()

        assert config["link_tree_enabled"] is True
        assert config["layout_variant"] == "list"
        assert config["embeds_enabled"] is True
        assert config["provider_allowlist"] == [
            "facebook",
            "instagram",
            "linkedin",
            "tiktok",
            "x",
            "youtube",
        ]

    def test_social_in_module_configurators(self):
        assert "social" in MODULE_CONFIGURATOR_REGISTRY

        config = configure_module_from_manifest("social", non_interactive=True)

        assert config["link_tree_enabled"] is True
        assert config["embeds_enabled"] is True

    @patch("quickscale_cli.commands.module_config.click.prompt")
    @patch("quickscale_cli.commands.module_config.click.confirm")
    def test_configure_social_interactive_normalizes_provider_aliases(
        self,
        mock_confirm,
        mock_prompt,
    ):
        mock_confirm.side_effect = [True, True, True]
        mock_prompt.side_effect = ["cards", "Twitter, YouTube", 600, 18, 9]

        config = configure_module_from_manifest("social", non_interactive=False)

        assert config["layout_variant"] == "cards"
        assert config["provider_allowlist"] == ["x", "youtube"]
        assert config["cache_ttl_seconds"] == 600


# ============================================================================
# CRM module configuration
# ============================================================================


class TestCRMModuleConfig:
    """Tests for CRM module configuration functions (manifest-driven)"""

    def test_get_default_crm_config(self):
        """Test default CRM configuration"""
        config = MODULE_CONFIGURATOR_REGISTRY["crm"].get_defaults()
        assert config["api_enabled"] is False
        assert config["deals_per_page"] == 25
        assert config["contacts_per_page"] == 50
        assert "default_pipeline_stages" not in config

    def test_configure_crm_non_interactive(self):
        """Test non-interactive CRM configuration"""
        config = MODULE_CONFIGURATOR_REGISTRY["crm"].configure(non_interactive=True)
        assert config["api_enabled"] is False
        assert config["deals_per_page"] == 25
        assert config["contacts_per_page"] == 50

    def test_configure_crm_non_interactive_with_canonical_keys(self):
        """Canonical CRM keys pass through non-interactive config."""
        config = MODULE_CONFIGURATOR_REGISTRY["crm"].configure(
            non_interactive=True,
            existing_config={
                "deals_per_page": 30,
                "contacts_per_page": 100,
            },
        )

        assert config["deals_per_page"] == 30
        assert config["contacts_per_page"] == 100

    @patch("quickscale_cli.commands.module_config.click.prompt")
    @patch("quickscale_cli.commands.module_config.click.confirm")
    def test_configure_crm_interactive(self, mock_confirm, mock_prompt):
        """Test interactive CRM configuration"""
        mock_confirm.return_value = False
        mock_prompt.side_effect = [30, 100, 50, 50, 50, 50, 50]

        config = MODULE_CONFIGURATOR_REGISTRY["crm"].configure(non_interactive=False)
        assert config["api_enabled"] is False
        assert config["deals_per_page"] == 30
        assert config["contacts_per_page"] == 100
        assert config["tags_per_page"] == 50
        assert config["companies_per_page"] == 50
        assert config["stages_per_page"] == 50
        assert config["contact_notes_per_page"] == 50
        assert config["deal_notes_per_page"] == 50

    def test_crm_in_module_configurators(self):
        """Test CRM is registered in MODULE_CONFIGURATOR_REGISTRY"""
        assert "crm" in MODULE_CONFIGURATOR_REGISTRY
        entry = MODULE_CONFIGURATOR_REGISTRY["crm"]
        config = entry.configure(non_interactive=True)
        assert "api_enabled" in config


# repin_existing mode and _update_dependency_entries
# ============================================================================


class TestUpdateDependencyEntries:
    """Tests for the _update_dependency_entries helper."""

    def test_replaces_existing_key_in_section(self, tmp_path):
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'Django = "^6.0"\n'
            'quickscale-core = {path = "../quickscale-core", develop = true}\n'
        )

        _update_dependency_entries(
            pyproject,
            {"quickscale-core": ">=0.86.0,<0.87.0"},
        )

        content = pyproject.read_text()
        assert 'quickscale-core = ">=0.86.0,<0.87.0"' in content
        assert '{path = "../quickscale-core", develop = true}' not in content

    def test_preserves_other_entries(self, tmp_path):
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'Django = "^6.0"\n'
            'quickscale-core = {path = "../quickscale-core", develop = true}\n'
            'django-allauth = ">=0.63.0"\n'
        )

        _update_dependency_entries(
            pyproject,
            {"quickscale-core": ">=0.86.0,<0.87.0"},
        )

        content = pyproject.read_text()
        assert 'Django = "^6.0"' in content
        assert 'django-allauth = ">=0.63.0"' in content

    def test_appends_when_key_not_found(self, tmp_path):
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text('[tool.poetry.dependencies]\npython = "^3.14"\n')

        _update_dependency_entries(
            pyproject,
            {"missing-dep": ">=1.0.0"},
        )

        content = pyproject.read_text()
        assert 'missing-dep = ">=1.0.0"' in content

    def test_validates_toml_before_writing(self, tmp_path):
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text('[tool.poetry.dependencies]\npython = "^3.14"\n')

        with pytest.raises(
            DependencySyncError, match="Unsupported TOML dependency value"
        ):
            # Trigger rendering failure by having a non-serializable value
            _update_dependency_entries(
                pyproject,
                {"bad": object()},
            )

    def test_noop_on_empty_updates(self, tmp_path):
        pyproject = tmp_path / "pyproject.toml"
        original = '[tool.poetry.dependencies]\npython = "^3.14"\n'
        pyproject.write_text(original)

        _update_dependency_entries(pyproject, {})

        assert pyproject.read_text() == original

    def test_raises_when_section_missing(self, tmp_path):
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text("[tool.poetry]\n")

        with pytest.raises(DependencySyncError, match="Unable to locate"):
            _update_dependency_entries(pyproject, {"dep": "^1.0"})


class TestRepinExistingMode:
    """Tests for sync_project_module_dependencies with repin_existing=True."""

    def test_repin_replaces_path_style_entry_with_declared_range(self, tmp_path):
        """Existing path-style dependency should be replaced with the
        declared package spec when repin_existing=True."""
        project = _make_project(tmp_path)
        # Pre-populate pyproject.toml with a path-style quickscale-core entry
        # similar to what pre-change applies would have produced.
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'Django = "^6.0"\n'
            'quickscale-core = {path = "../quickscale-core", develop = true}\n'
        )
        _write_module_package(
            project,
            "backups",
            manifest_content=(
                'name: backups\nversion: "0.77.0"\ndependencies:\n  - quickscale-core\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-backups"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'quickscale-core = ">=0.86.0,<0.87.0"\n'
            ),
        )
        # Create a minimal manifest file for manifest loading
        (project / "modules" / "backups" / "module.yml").write_text(
            'name: backups\nversion: "0.77.0"\ndependencies:\n  - quickscale-core\n'
        )

        result = sync_project_module_dependencies(
            project,
            {"backups": {}},
            repin_existing=True,
        )

        pyproject_content = (project / "pyproject.toml").read_text()
        assert result.updated_package_dependencies == ["quickscale-core"]
        assert 'quickscale-core = ">=0.86.0,<0.87.0"' in pyproject_content
        assert '{path = "../quickscale-core", develop = true}' not in pyproject_content
        # Other entries preserved
        assert 'Django = "^6.0"' in pyproject_content

    def test_repin_preserves_an_existing_wheel_path_entry(self, tmp_path):
        """A committed local wheel stays the project's quickscale-core source."""
        project = _make_project(tmp_path)
        wheel_path = (
            project
            / ".quickscale"
            / "wheels"
            / "quickscale_core-0.89.0-py3-none-any.whl"
        )
        wheel_path.parent.mkdir(parents=True)
        wheel_path.write_bytes(b"wheel")
        original_entry = (
            'quickscale-core = {path = ".quickscale/wheels/'
            'quickscale_core-0.89.0-py3-none-any.whl"}'
        )
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'Django = "^6.0"\n'
            f"{original_entry}\n"
        )
        _write_module_package(
            project,
            "backups",
            manifest_content=(
                'name: backups\nversion: "0.77.0"\ndependencies:\n  - quickscale-core\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-backups"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'quickscale-core = ">=0.86.0,<0.87.0"\n'
            ),
        )
        (project / "modules" / "backups" / "module.yml").write_text(
            'name: backups\nversion: "0.77.0"\ndependencies:\n  - quickscale-core\n'
        )

        result = sync_project_module_dependencies(
            project,
            {"backups": {}},
            repin_existing=True,
        )

        pyproject_content = (project / "pyproject.toml").read_text()
        assert result.updated_package_dependencies == []
        assert original_entry in pyproject_content
        assert ">=0.86.0,<0.87.0" not in pyproject_content

    def test_repin_does_not_modify_already_correct_entry(self, tmp_path):
        """When the existing dependency already matches the declared spec,
        repin mode should not modify it."""
        project = _make_project(tmp_path)
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'Django = "^6.0"\n'
            'quickscale-core = ">=0.86.0,<0.87.0"\n'
        )
        _write_module_package(
            project,
            "backups",
            manifest_content=(
                'name: backups\nversion: "0.77.0"\ndependencies:\n  - quickscale-core\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-backups"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'quickscale-core = ">=0.86.0,<0.87.0"\n'
            ),
        )
        (project / "modules" / "backups" / "module.yml").write_text(
            'name: backups\nversion: "0.77.0"\ndependencies:\n  - quickscale-core\n'
        )

        result = sync_project_module_dependencies(
            project,
            {"backups": {}},
            repin_existing=True,
        )

        assert result.updated_package_dependencies == []
        # Entry unchanged
        pyproject_content = (project / "pyproject.toml").read_text()
        assert 'quickscale-core = ">=0.86.0,<0.87.0"' in pyproject_content

    def test_repin_also_adds_missing_entries(self, tmp_path):
        """Repin mode should still add truly missing dependencies alongside
        updating existing ones."""
        project = _make_project(tmp_path)
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'Django = "^6.0"\n'
            'quickscale-core = {path = "../quickscale-core", develop = true}\n'
        )
        _write_module_package(
            project,
            "backups",
            manifest_content=(
                "name: backups\n"
                'version: "0.77.0"\n'
                "dependencies:\n"
                "  - quickscale-core\n"
                "  - django-storages\n"
                "  - boto3\n"
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-backups"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'quickscale-core = ">=0.86.0,<0.87.0"\n'
                'django-storages = "^1.14.6"\n'
                'boto3 = "^1.40.46"\n'
            ),
        )
        (project / "modules" / "backups" / "module.yml").write_text(
            "name: backups\n"
            'version: "0.77.0"\n'
            "dependencies:\n"
            "  - quickscale-core\n"
            "  - django-storages\n"
            "  - boto3\n"
        )

        result = sync_project_module_dependencies(
            project,
            {"backups": {}},
            repin_existing=True,
        )

        # quickscale-core was repinned; django-storages and boto3 are new
        assert result.updated_package_dependencies == ["quickscale-core"]
        assert result.added_package_dependencies == ["boto3", "django-storages"]
        assert result.added_path_dependencies == ["quickscale-module-backups"]

        pyproject_content = (project / "pyproject.toml").read_text()
        assert 'quickscale-core = ">=0.86.0,<0.87.0"' in pyproject_content
        assert '{path = "../quickscale-core", develop = true}' not in pyproject_content
        assert 'django-storages = "^1.14.6"' in pyproject_content
        assert 'boto3 = "^1.40.46"' in pyproject_content

    def test_repin_raises_when_pyproject_missing_dependency_version(self, tmp_path):
        """Repin mode raises DependencySyncError when the module pyproject.toml
        is missing the version for a manifest dependency."""
        project = _make_project(tmp_path)
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'quickscale-core = ">=0.85.0,<0.86.0"\n'
        )
        _write_module_package(
            project,
            "backups",
            manifest_content=(
                'name: backups\nversion: "0.77.0"\ndependencies:\n  - quickscale-core\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-backups"\n\n'
                # Missing quickscale-core in [tool.poetry.dependencies]
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
            ),
        )
        (project / "modules" / "backups" / "module.yml").write_text(
            'name: backups\nversion: "0.77.0"\ndependencies:\n  - quickscale-core\n'
        )

        with pytest.raises(DependencySyncError, match="missing the Poetry dependency"):
            sync_project_module_dependencies(
                project,
                {"backups": {}},
                repin_existing=True,
            )

    def test_repin_raises_for_a_spec_less_dependency_table(self, tmp_path):
        """A table entry with no usable spec is refused, not guessed at."""
        project = _make_project(tmp_path)
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'quickscale-core = ">=0.85.0,<0.86.0"\n'
        )
        _write_module_package(
            project,
            "backups",
            manifest_content=(
                'name: backups\nversion: "0.77.0"\ndependencies:\n  - quickscale-core\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-backups"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                "quickscale-core = {}\n"
            ),
        )

        with pytest.raises(DependencySyncError, match="without a usable spec"):
            sync_project_module_dependencies(
                project,
                {"backups": {}},
                repin_existing=True,
            )

    def test_repin_raises_for_a_blank_version_spec(self, tmp_path):
        """A table whose version is blank is refused before any mutation."""
        project = _make_project(tmp_path)
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'quickscale-core = ">=0.85.0,<0.86.0"\n'
        )
        _write_module_package(
            project,
            "backups",
            manifest_content=(
                'name: backups\nversion: "0.77.0"\ndependencies:\n  - quickscale-core\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-backups"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'quickscale-core = {version = "  "}\n'
            ),
        )

        with pytest.raises(DependencySyncError, match="blank version spec"):
            sync_project_module_dependencies(
                project,
                {"backups": {}},
                repin_existing=True,
            )

    def test_repin_raises_for_a_blank_version_spec_with_path(self, tmp_path):
        """A blank version beside a path is refused, matching the gate."""
        project = _make_project(tmp_path)
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'quickscale-core = ">=0.85.0,<0.86.0"\n'
        )
        _write_module_package(
            project,
            "backups",
            manifest_content=(
                'name: backups\nversion: "0.77.0"\ndependencies:\n  - quickscale-core\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-backups"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'quickscale-core = {path = "../../quickscale_core", version = "  "}\n'
            ),
        )

        with pytest.raises(DependencySyncError, match="blank version spec"):
            sync_project_module_dependencies(
                project,
                {"backups": {}},
                repin_existing=True,
            )

    def test_sync_uses_the_full_release_floor_for_the_core_path(
        self, tmp_path, monkeypatch
    ):
        """A patch-release floor survives root sync and path repair."""
        monkeypatch.setattr(_dependency_write, "CORE_VERSION", "0.89.1")
        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        monkeypatch.setattr("sys.prefix", str(tmp_path / "no-wheelhouse"))
        project = _make_project(tmp_path)
        _write_module_package(
            project,
            "backups",
            manifest_content=(
                'name: backups\nversion: "0.89.1"\ndependencies:\n  - quickscale-core\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-backups"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'quickscale-core = {path = "../../quickscale_core", develop = true}\n'
            ),
        )

        sync_project_module_dependencies(project, {"backups": {}})

        assert (
            'quickscale-core = ">=0.89.1,<0.90.0"'
            in (project / "pyproject.toml").read_text()
        )
        assert (
            'quickscale-core = ">=0.89.1,<0.90.0"'
            in (project / "modules" / "backups" / "pyproject.toml").read_text()
        )

    def test_repin_with_options_skips_cloud_deps_for_local_storage(self, tmp_path):
        """Repin mode should respect module options (e.g., storage backend)."""
        project = _make_project(tmp_path)
        # Already has django-storages and boto3 from prior releases
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'Django = "^6.0"\n'
            'quickscale-module-storage = {path = "./modules/storage", develop = true}\n'
            'django-storages = {path = "../django-storages", develop = true}\n'
            'boto3 = {path = "../boto3", develop = true}\n'
        )
        _write_module_package(
            project,
            "storage",
            manifest_content=(
                "name: storage\n"
                'version: "0.83.0"\n'
                "dependencies:\n"
                "  - django-storages\n"
                "  - boto3\n"
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-storage"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'django-storages = "^1.14.4"\n'
                'boto3 = "^1.35.0"\n'
            ),
        )
        (project / "modules" / "storage" / "module.yml").write_text(
            "name: storage\n"
            'version: "0.83.0"\n'
            "dependencies:\n"
            "  - django-storages\n"
            "  - boto3\n"
        )

        # With local backend, cloud deps are skipped entirely — no update
        result = sync_project_module_dependencies(
            project,
            {"storage": {"backend": "local"}},
            repin_existing=True,
        )

        assert result.updated_package_dependencies == []
        assert result.added_package_dependencies == []
        # Path dependency for the module itself is still added if missing
        # (it already exists here, so nothing added)

    def test_repin_does_not_affect_add_only_default(self, tmp_path):
        """Default (repin_existing=False) must remain add-only for the
        apply path — existing entries are never repinned."""
        project = _make_project(tmp_path)
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'Django = "^6.0"\n'
            'quickscale-core = {path = "../quickscale-core", develop = true}\n'
        )
        _write_module_package(
            project,
            "backups",
            manifest_content=(
                'name: backups\nversion: "0.77.0"\ndependencies:\n  - quickscale-core\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-backups"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'quickscale-core = ">=0.86.0,<0.87.0"\n'
            ),
        )
        (project / "modules" / "backups" / "module.yml").write_text(
            'name: backups\nversion: "0.77.0"\ndependencies:\n  - quickscale-core\n'
        )

        # Default mode (repin_existing=False) — add-only
        result = sync_project_module_dependencies(
            project,
            {"backups": {}},
        )

        assert result.updated_package_dependencies == []
        # The path-style entry is preserved (add-only)
        pyproject_content = (project / "pyproject.toml").read_text()
        assert '{path = "../quickscale-core", develop = true}' in pyproject_content

    def test_repin_shared_dependency_uses_highest_floor_across_modules(
        self,
        tmp_path,
    ):
        """When multiple installed modules share a dependency, update-time
        repinning must use the highest compatible version floor across all
        modules, not just the last one processed."""
        project = _make_project(tmp_path)
        # Pre-populate project with path-style entries for the shared deps,
        # simulating applies from before the change.
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'Django = "^6.0"\n'
            'django-storages = {path = "../django-storages", develop = true}\n'
            'boto3 = {path = "../boto3", develop = true}\n'
        )

        # Backups module: higher minimum requirements for shared deps
        _write_module_package(
            project,
            "backups",
            manifest_content=(
                "name: backups\n"
                'version: "0.77.0"\n'
                "dependencies:\n"
                "  - django-storages\n"
                "  - boto3\n"
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-backups"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'django-storages = "^1.14.6"\n'
                'boto3 = "^1.40.46"\n'
            ),
        )
        (project / "modules" / "backups" / "module.yml").write_text(
            "name: backups\n"
            'version: "0.77.0"\n'
            "dependencies:\n"
            "  - django-storages\n"
            "  - boto3\n"
        )

        # Storage module: lower minimums, table-form pyproject entries
        # (like real storage pyproject.toml).  Cloud backend so shared
        # cloud deps are not skipped.
        _write_module_package(
            project,
            "storage",
            manifest_content=(
                "name: storage\n"
                'version: "0.76.0"\n'
                "dependencies:\n"
                "  - django-storages\n"
                "  - boto3\n"
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-storage"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                # Table-form entries trigger the non-string fallback
                'django-storages = {version = "^1.14.4", optional = true}\n'
                'boto3 = {version = "^1.35.0", optional = true}\n'
            ),
        )
        (project / "modules" / "storage" / "module.yml").write_text(
            "name: storage\n"
            'version: "0.76.0"\n'
            "dependencies:\n"
            "  - django-storages\n"
            "  - boto3\n"
        )

        # Run repin with both modules (cloud backend on storage so its
        # cloud deps participate in cross-module resolution).
        result = sync_project_module_dependencies(
            project,
            {"backups": {}, "storage": {"backend": "s3"}},
            repin_existing=True,
        )

        pyproject_content = (project / "pyproject.toml").read_text()

        # Both shared deps must be updated to the HIGHER floor (backups')
        assert "django-storages" in result.updated_package_dependencies
        assert "boto3" in result.updated_package_dependencies
        assert 'django-storages = "^1.14.6"' in pyproject_content
        assert 'boto3 = "^1.40.46"' in pyproject_content

        # Storage's lower table-form version must NOT win
        assert 'django-storages = ">=1.14.4"' not in pyproject_content
        assert 'boto3 = ">=1.35.0"' not in pyproject_content

        # Original path-style entries must be gone
        assert '{path = "../django-storages"' not in pyproject_content
        assert '{path = "../boto3"' not in pyproject_content

    def test_repin_shared_dependency_with_table_form_resolves_to_highest(
        self,
        tmp_path,
    ):
        """When storage (table-form pyproject deps) is the ONLY module,
        the table-form version should still produce a valid repin.  This
        confirms that single-module repin is unchanged and that the
        cross-module _prefer_dependency_value path accepts the resolved
        value correctly."""
        project = _make_project(tmp_path)
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = "^3.14"\n'
            'Django = "^6.0"\n'
            'django-storages = {path = "../django-storages", develop = true}\n'
        )
        _write_module_package(
            project,
            "storage",
            manifest_content=(
                'name: storage\nversion: "0.76.0"\ndependencies:\n  - django-storages\n'
            ),
            pyproject_content=(
                "[project]\n"
                'name = "quickscale-module-storage"\n\n'
                "[tool.poetry.dependencies]\n"
                'python = "^3.14"\n'
                'django-storages = {version = "^1.14.4", optional = true}\n'
            ),
        )
        (project / "modules" / "storage" / "module.yml").write_text(
            'name: storage\nversion: "0.76.0"\ndependencies:\n  - django-storages\n'
        )

        result = sync_project_module_dependencies(
            project,
            {"storage": {"backend": "s3"}},
            repin_existing=True,
        )

        assert "django-storages" in result.updated_package_dependencies
        pyproject_content = (project / "pyproject.toml").read_text()
        # The table-form entry's own version is the repin spec
        assert 'django-storages = "^1.14.4"' in pyproject_content


class TestFacadePatchTargets:
    """The facade keeps patch targets effective across the split modules."""

    def test_patched_wheelhouse_resolver_flows_through_sync(self, tmp_path) -> None:
        """Patching the facade wheelhouse resolver reaches dependency sync."""
        (tmp_path / "pyproject.toml").write_text("[tool.poetry.dependencies]\n")
        with patch.object(
            _dependency_io, "_resolve_wheelhouse_dir", return_value=None
        ) as resolver:
            result = _dependency_sync_ops.sync_project_module_dependencies(
                tmp_path, {"auth": {}}
            )

        resolver.assert_called_once_with()
        assert result.changed is False

    def test_patched_tomllib_flows_through_validated_write(self, tmp_path) -> None:
        """Patching the shared tomllib binding reaches TOML validation."""
        target = tmp_path / "out.toml"
        with patch("tomllib.loads", return_value={}) as loads:
            _dependency_write._write_validated_toml(target, "key = 1")

        loads.assert_called_once_with("key = 1")
        assert target.read_text() == "key = 1"

    def test_patched_sys_prefix_flows_through_wheelhouse_resolver(
        self, tmp_path, monkeypatch
    ) -> None:
        """Patching the shared sys prefix reaches wheelhouse resolution."""
        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        (tmp_path / "quickscale_wheels").mkdir()
        with patch("sys.prefix", str(tmp_path)):
            resolved = _dependency_io._resolve_wheelhouse_dir()

        assert resolved == tmp_path / "quickscale_wheels"

    def test_patched_entry_writer_flows_through_module_sync(self, tmp_path) -> None:
        """Patching the facade entry writer reaches the sync entry point."""
        (tmp_path / "pyproject.toml").write_text("[tool.poetry.dependencies]\n")
        with (
            patch.object(_dependency_io, "_resolve_wheelhouse_dir", return_value=None),
            patch.object(_dependency_write, "_append_dependency_entries") as appender,
        ):
            result = _dependency_sync_ops.sync_project_module_dependencies(
                tmp_path, {"auth": {}}
            )

        appender.assert_called_once_with(
            tmp_path / "pyproject.toml",
            [],
            on_prepare=None,
            on_publish=None,
            stage_dir=None,
        )
        assert result.changed is False

    def test_patched_published_spec_flows_through_path_dependency_patch(
        self, tmp_path
    ) -> None:
        """Patching the published-spec helper reaches path-dependency patching."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "pyproject.toml").write_text(
            "[project]\n"
            'name = "auth"\n'
            "\n"
            "[tool.poetry.dependencies]\n"
            'quickscale-core = { path = "../../missing", develop = true }\n'
        )
        with patch.object(
            _dependency_write,
            "_published_path_dependency_spec",
            return_value=QS_CORE_PIN,
        ) as spec_helper:
            _dependency_write._patch_module_path_dependencies(tmp_path, {"auth": {}})

        spec_helper.assert_called_once_with("quickscale-core")
        updated = (module_dir / "pyproject.toml").read_text()
        assert f'quickscale-core = "{QS_CORE_PIN}"' in updated
