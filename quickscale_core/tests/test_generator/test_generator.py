"""Tests for ProjectGenerator class"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from quickscale_core.generator import (
    ProjectGenerator,
    get_generator_emission_mapping,
)
from quickscale_core.generator.emission_mapping import (
    scaffold_owned_top_level_names,
)


class TestProjectGeneratorInit:
    """Tests for ProjectGenerator initialization"""

    def test_init_with_default_template_dir(self) -> None:
        """Should initialize with default template directory"""
        generator = ProjectGenerator(theme="showcase_react")

        assert generator.template_dir.exists()
        assert generator.template_dir.name == "templates"
        assert generator.env is not None

    def test_init_with_custom_template_dir(self, tmp_path: Path) -> None:
        """Should initialize with custom template directory"""
        custom_dir = tmp_path / "custom_templates"
        custom_dir.mkdir()

        # Create required themes directory structure
        themes_dir = custom_dir / "themes" / "showcase_react"
        themes_dir.mkdir(parents=True)

        generator = ProjectGenerator(template_dir=custom_dir, theme="showcase_react")

        assert generator.template_dir == custom_dir

    def test_init_with_nonexistent_dir(self, tmp_path: Path) -> None:
        """Should raise FileNotFoundError for nonexistent directory"""
        nonexistent = tmp_path / "nonexistent"

        with pytest.raises(FileNotFoundError, match="Template directory not found"):
            ProjectGenerator(template_dir=nonexistent)


class TestProjectGeneratorValidation:
    """Tests for project name validation in generator"""

    def test_generate_with_invalid_name(self, tmp_path: Path) -> None:
        """Should raise ValueError for invalid project name"""
        generator = ProjectGenerator(theme="showcase_react")

        with pytest.raises(ValueError, match="Invalid project name"):
            generator.generate("123invalid", tmp_path / "output")

    def test_generate_with_keyword_name(self, tmp_path: Path) -> None:
        """Should raise ValueError for Python keyword"""
        generator = ProjectGenerator(theme="showcase_react")

        with pytest.raises(ValueError, match="Invalid project name"):
            generator.generate("class", tmp_path / "output")

    def test_generate_with_reserved_name(self, tmp_path: Path) -> None:
        """Should raise ValueError for reserved name"""
        generator = ProjectGenerator(theme="showcase_react")

        with pytest.raises(ValueError, match="Invalid project name"):
            generator.generate("test", tmp_path / "output")


class TestProjectGeneratorPackageName:
    """The resolved package must pass the shared package-name rule."""

    @pytest.mark.parametrize(
        "package_name",
        [
            "django",
            "tests",
            "frontend",
            "scripts",
            "templates",
            "db",
            "json",
            "asgiref",
            "sqlparse",
            "yaml",
            "pytest_django",
            "staticfiles",
            "modules",
            "htmlcov",
            "makefile",
            "quickscale_core",
            "quickscale_ui",
            "quickscale_modules_orgs",
        ],
    )
    def test_generate_rejects_colliding_package_before_writing(
        self, tmp_path: Path, package_name: str
    ) -> None:
        generator = ProjectGenerator(theme="showcase_react")
        output = tmp_path / "output"

        with pytest.raises(ValueError, match="Invalid package name"):
            generator.generate("myapp", output, package_name=package_name)

        assert not output.exists()

    @pytest.mark.parametrize(
        ("project_slug", "package_name", "expected_package"),
        [
            ("plaindefault", None, "plaindefault"),
            ("my-app", "backend_app", "backend_app"),
            ("frontend", "backend_app", "backend_app"),
        ],
    )
    def test_generated_project_with_valid_package_passes_manage_check(
        self,
        tmp_path: Path,
        project_slug: str,
        package_name: str | None,
        expected_package: str,
    ) -> None:
        generator = ProjectGenerator(theme="showcase_react")
        output = tmp_path / project_slug
        generator.generate(project_slug, output, package_name=package_name)

        assert (output / expected_package / "__init__.py").is_file()
        if project_slug == "my-app":
            assert not (output / "my_app").exists()

        environment = {
            **os.environ,
            "DATABASE_URL": "postgresql://user:pass@localhost:5432/app",
            "QS_RUNTIME_DB_URL": "postgresql://runtime:pass@localhost:5432/app",
            "SECRET_KEY": "package-name-check-secret-0123456789abcdef",
        }
        # Exercise the launcher's emitted default rather than supplying it.
        environment.pop("DJANGO_SETTINGS_MODULE", None)
        result = subprocess.run(
            [sys.executable, "manage.py", "check"],
            cwd=output,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    def test_custom_template_collision_is_rejected_before_parent_creation(
        self, tmp_path: Path
    ) -> None:
        source = Path(ProjectGenerator(theme="showcase_react").template_dir)
        templates = tmp_path / "templates"
        shutil.copytree(source, templates)
        (templates / "customroot").mkdir()
        (templates / "customroot" / "__init__.py.j2").write_text("")
        output = tmp_path / "missing" / "project"

        generator = ProjectGenerator(template_dir=templates, theme="showcase_react")
        with pytest.raises(ValueError, match="Invalid package name"):
            generator.generate("myapp", output, package_name="customroot")

        assert not output.parent.exists()


class TestScaffoldOwnedNames:
    """Scaffold-owned package names follow the template tree being rendered."""

    def test_names_are_derived_from_the_supplied_template_tree(
        self, tmp_path: Path
    ) -> None:
        templates = tmp_path / "templates"
        (templates / "project_name").mkdir(parents=True)
        (templates / "project_name" / "__init__.py.j2").write_text("")
        (templates / "customroot").mkdir()
        (templates / "customroot" / "__init__.py.j2").write_text("")

        names = scaffold_owned_top_level_names(templates)

        assert "customroot" in names
        assert "tests" not in names

        (templates / "laterroot").mkdir()
        (templates / "laterroot" / "__init__.py.j2").write_text("")
        assert "laterroot" in scaffold_owned_top_level_names(templates)

    def test_runtime_owned_directories_are_derived_from_settings(
        self, tmp_path: Path
    ) -> None:
        templates = tmp_path / "templates"
        settings = templates / "project_name" / "settings"
        settings.mkdir(parents=True)
        (settings / "base.py.j2").write_text(
            'STATIC_ROOT = BASE_DIR / "staticfiles"\nMEDIA_ROOT = BASE_DIR / "media"\n'
        )
        (settings / "production.py.j2").write_text('LOG_DIR = BASE_DIR / "logs"\n')

        names = scaffold_owned_top_level_names(templates)

        assert {"staticfiles", "media", "logs"} <= names

    def test_installed_scaffold_owns_runtime_directories(self) -> None:
        names = scaffold_owned_top_level_names()

        assert {"static", "staticfiles", "media", "logs"} <= names


class TestProjectGeneratorPathChecks:
    """Tests for output path validation"""

    def test_generate_to_existing_path(self, tmp_path: Path) -> None:
        """Should raise FileExistsError if output path exists"""
        generator = ProjectGenerator(theme="showcase_react")
        existing_dir = tmp_path / "existing"
        existing_dir.mkdir()

        with pytest.raises(FileExistsError, match="Output path already exists"):
            generator.generate("myproject", existing_dir)

    def test_generate_to_unwritable_parent(self, tmp_path: Path) -> None:
        """Should raise PermissionError for unwritable parent directory"""
        generator = ProjectGenerator(theme="showcase_react")

        # Create a directory and make it read-only
        readonly_dir = tmp_path / "readonly"
        readonly_dir.mkdir()
        readonly_dir.chmod(0o444)

        try:
            with pytest.raises(PermissionError):
                generator.generate("myproject", readonly_dir / "output")
        finally:
            # Restore permissions for cleanup
            readonly_dir.chmod(0o755)

    def test_generate_creates_parent_directory(self, tmp_path: Path) -> None:
        """Should create parent directory if it does not exist"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "myproject"

        # Create a nested path where intermediate directories don't exist
        output_path = tmp_path / "level1" / "level2" / project_name

        # Parent directories should not exist yet
        assert not (tmp_path / "level1").exists()

        # Generate project - should create parent directories
        generator.generate(project_name, output_path)

        # Verify project was created
        assert output_path.exists()
        assert (output_path / "manage.py").exists()
        assert (tmp_path / "level1").exists()
        assert (tmp_path / "level1" / "level2").exists()


class TestProjectGeneratorGeneration:
    """Tests for successful project generation"""

    @pytest.mark.parametrize(
        ("theme", "project_name"),
        [
            ("showcase_react", "testproject_react"),
        ],
    )
    def test_generate_emits_root_makefile_for_supported_themes(
        self, tmp_path: Path, theme: str, project_name: str
    ) -> None:
        """React theme should always emit the generated root Makefile."""
        generator = ProjectGenerator(theme=theme)
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        makefile = output_path / "Makefile"
        assert makefile.exists()
        assert ".DEFAULT_GOAL := help" in makefile.read_text()

    def test_generate_creates_project_structure(
        self,
        tmp_path: Path,
        hermetic_poetry_lock: tuple[str, Path],
    ) -> None:
        """Should create complete project structure"""
        lock_content, invocation_log = hermetic_poetry_lock
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "testproject"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        # Check root files exist
        assert (output_path / "manage.py").exists()
        assert (output_path / "pyproject.toml").exists()
        assert (output_path / "poetry.lock").read_text() == lock_content
        assert invocation_log.read_text() == '["poetry", "lock"]\n'
        assert (output_path / ".gitignore").exists()
        assert (output_path / "Dockerfile").exists()
        assert (output_path / "docker-compose.yml").exists()

        # Check project package exists
        assert (output_path / project_name / "__init__.py").exists()
        assert (output_path / project_name / "urls.py").exists()
        assert (output_path / project_name / "wsgi.py").exists()
        assert (output_path / project_name / "asgi.py").exists()

        # Check settings package exists
        assert (output_path / project_name / "settings" / "__init__.py").exists()
        assert (output_path / project_name / "settings" / "base.py").exists()
        assert (output_path / project_name / "settings" / "local.py").exists()
        assert (output_path / project_name / "settings" / "production.py").exists()

        # Check templates exist (the theme emits the Django-rendered pages)
        assert (output_path / "templates" / "dashboard.html").exists()
        assert (output_path / "templates" / "profile.html").exists()
        assert (output_path / "templates" / "settings.html").exists()
        assert (output_path / "templates" / "base.html").exists()
        assert not (output_path / "templates" / "index.html").exists()
        # The frontend layer is build-time only now
        assert (output_path / "frontend" / "package.json").exists()
        assert (output_path / "frontend" / "src" / "analytics.ts").exists()

    def test_manage_py_is_executable(self, tmp_path: Path) -> None:
        """Should make manage.py executable"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "testproject"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        manage_py = output_path / "manage.py"
        assert os.access(manage_py, os.X_OK)

    def test_generated_files_contain_project_name(self, tmp_path: Path) -> None:
        """Generated files should contain the project name"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "myapp"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        # Check that project name appears in key files
        pyproject_content = (output_path / "pyproject.toml").read_text()
        assert f'name = "{project_name}"' in pyproject_content

        urls_content = (output_path / project_name / "urls.py").read_text()
        assert project_name in urls_content

    def test_generated_urls_modules_exports_placeholder_buckets(
        self, tmp_path: Path
    ) -> None:
        """Generated urls_modules.py should expose raw placeholder buckets."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "myapp"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        urls_modules_content = (
            output_path / project_name / "urls_modules.py"
        ).read_text()

        assert (
            "PRE_HOME_MODULE_URLPATTERNS: list[ManagedURLPattern] = []"
            in urls_modules_content
        )
        assert (
            "POST_HOME_MODULE_URLPATTERNS: list[ManagedURLPattern] = []"
            in urls_modules_content
        )
        assert "MODULE_URLPATTERNS: list[ManagedURLPattern] = (" in urls_modules_content
        assert (
            "PRE_HOME_MODULE_URLPATTERNS + POST_HOME_MODULE_URLPATTERNS"
            in urls_modules_content
        )
        # The stub is already the managed URLconf shape: the user-owned urls.py
        # includes it, and compose_managed_urlpatterns fixes the route order.
        assert (
            "from quickscale_core.runtime.urls import compose_managed_urlpatterns"
            in urls_modules_content
        )
        assert (
            "urlpatterns: list[ManagedURLPattern] = compose_managed_urlpatterns("
            in urls_modules_content
        )

    def test_generated_python_files_are_valid(self, tmp_path: Path) -> None:
        """Generated Python files should be syntactically valid"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "validproject"
        output_path = tmp_path / project_name

        generator.generate(project_name, output_path)

        # Try to compile Python files
        python_files = [
            output_path / "manage.py",
            output_path / project_name / "__init__.py",
            output_path / project_name / "urls.py",
            output_path / project_name / "urls_modules.py",
            output_path / project_name / "wsgi.py",
            output_path / project_name / "asgi.py",
            output_path / project_name / "settings" / "base.py",
            output_path / project_name / "settings" / "local.py",
            output_path / project_name / "settings" / "production.py",
        ]

        for py_file in python_files:
            # This will raise SyntaxError if file is invalid
            compile(py_file.read_text(), str(py_file), "exec")


class TestGeneratedProjectSettingsProxyMath:
    """Validate emitted settings files after full project generation.

    Regression: the inline proxy-math comment in the generated
    ``base.py`` must match the actual ``-TRUSTED_PROXY_COUNT`` indexing
    used by ``get_client_ip()``. This test verifies the fix survives
    a full project generation (regeneration-path validation).
    """

    def test_generated_base_settings_proxy_math_comment_corrected(
        self, generated_project_path: Path
    ) -> None:
        """The emitted base.py must contain the corrected proxy-math comment."""
        base_py = generated_project_path / "testproject" / "settings" / "base.py"
        assert base_py.exists(), "Generated base.py not found"

        content = base_py.read_text()

        # Must contain the corrected formula (Nth from the right)
        assert "-TRUSTED_PROXY_COUNT" in content, (
            "Generated base.py should reference -TRUSTED_PROXY_COUNT (not the old +1 formula)"
        )
        # Must NOT contain the stale +1 formula
        assert "-(TRUSTED_PROXY_COUNT + 1)" not in content, (
            "Generated base.py must not contain the old stale +1 proxy-math formula"
        )

    def test_generated_base_settings_valid_python(
        self, generated_project_path: Path
    ) -> None:
        """The emitted base.py must be syntactically valid Python."""
        base_py = generated_project_path / "testproject" / "settings" / "base.py"
        assert base_py.exists()
        compile(base_py.read_text(), str(base_py), "exec")

    def test_generated_settings_package_all_valid_python(
        self, generated_project_path: Path
    ) -> None:
        """All emitted settings files must be syntactically valid."""
        settings_dir = generated_project_path / "testproject" / "settings"
        for py_file in sorted(settings_dir.glob("*.py")):
            compile(py_file.read_text(), str(py_file), "exec")


class TestGeneratedProjectLauncherRegenerationEvidence:
    """Fresh regeneration evidence tests for launcher-contract behavior.

    Regression: verify that a fresh ``quickscale plan/apply``
    (simulated via ``ProjectGenerator``) emits the correct env pairs and
    bridge code in the generated project's ``predeploy.sh``, ``production.py``,
    and ``local.py``. Schema work lives in ``predeploy.sh``, not in the
    serving launcher.
    """

    def test_emitted_predeploy_sh_has_createcachetable_env_pair(
        self, generated_project_path: Path
    ) -> None:
        """The emitted predeploy.sh must carry the createcachetable env pair."""
        predeploy_sh = generated_project_path / "predeploy.sh"
        assert predeploy_sh.exists(), "Generated predeploy.sh not found"

        content = predeploy_sh.read_text()

        createcachetable_line = next(
            line
            for line in content.splitlines()
            if "python manage.py createcachetable" in line
        )
        assert "QS_PRIVILEGED_COMMAND=createcachetable" in createcachetable_line, (
            "predeploy.sh createcachetable must carry "
            "QS_PRIVILEGED_COMMAND=createcachetable"
        )
        assert '"${runtime_database_url_env_name}="' in createcachetable_line, (
            "predeploy.sh createcachetable must clear the package-owned runtime URL"
        )
        assert "QS_RUNTIME_DB_URL" not in content

        start_sh = (generated_project_path / "start.sh").read_text()
        assert "python manage.py createcachetable" not in start_sh
        assert "python manage.py migrate" not in start_sh

    def test_emitted_production_py_has_explicit_command_contract(
        self, generated_project_path: Path
    ) -> None:
        """The emitted production.py reads the command-mode contract through
        the runtime environment owner."""
        production_py = (
            generated_project_path / "testproject" / "settings" / "production.py"
        )
        assert production_py.exists(), "Generated production.py not found"

        content = production_py.read_text()

        # The command modes and the bypass flag come from the runtime owner.
        assert "privileged_command()" in content
        assert "non_db_command()" in content
        assert "bypass_rls_enabled()" in content
        assert "QS_PRIVILEGED_COMMAND" not in content
        assert "QS_NON_DB_COMMAND" not in content
        assert "QS_ALLOW_BYPASSRLS" not in content

        # Must NOT contain argv sniffing
        assert "sys.argv" not in content, "production.py must not inspect sys.argv"

    def test_emitted_launchers_and_settings_name_no_runtime_url(
        self, generated_project_path: Path
    ) -> None:
        """A rename touches the package, never a generated file."""
        for relative in (
            "start.sh",
            "predeploy.sh",
            "testproject/settings/base.py",
            "testproject/settings/local.py",
            "testproject/settings/production.py",
        ):
            content = (generated_project_path / relative).read_text()
            assert "QS_RUNTIME_DB_URL" not in content, relative

        start_sh = (generated_project_path / "start.sh").read_text()
        predeploy_sh = (generated_project_path / "predeploy.sh").read_text()
        production_py = (
            generated_project_path / "testproject" / "settings" / "production.py"
        ).read_text()

        assert "launcher-env start" in start_sh
        assert "launcher-env predeploy" in predeploy_sh
        assert "runtime_database_url(config)" in production_py

    def test_emitted_local_py_has_no_argv_inspection(
        self, generated_project_path: Path
    ) -> None:
        """The emitted local.py must not use argv sniffing."""
        local_py = generated_project_path / "testproject" / "settings" / "local.py"
        assert local_py.exists(), "Generated local.py not found"

        content = local_py.read_text()

        assert "import sys" not in content, "local.py should not import sys"
        assert "sys.argv" not in content, "local.py should not inspect sys.argv"

    def test_emitted_production_py_delegates_command_contract(
        self, generated_project_path: Path
    ) -> None:
        """The emitted production.py delegates the command-mode contract to
        the runtime settings facade."""
        from quickscale_core.runtime.settings import (
            KNOWN_NON_DB_COMMANDS,
            NON_DB_FALLBACK_DB_URL,
        )

        production_py = (
            generated_project_path / "testproject" / "settings" / "production.py"
        )
        assert production_py.exists(), "Generated production.py not found"

        content = production_py.read_text()

        assert "from quickscale_core.runtime.settings import (" in content, (
            "Generated production.py must import the runtime settings facade"
        )
        assert "resolve_runtime_database_url(" in content, (
            "Generated production.py must call the facade's database selection"
        )
        # The dummy URL fallback and the non-DB allowlist live in the facade
        assert NON_DB_FALLBACK_DB_URL == (
            "postgresql://dummy:dummy@localhost:5432/dummy"
        ), "The facade must keep the non-DB dummy URL fallback"
        assert "compilemessages" in KNOWN_NON_DB_COMMANDS, (
            "The facade must include compilemessages in known non-DB commands"
        )

    def test_emitted_production_py_valid_python(
        self, generated_project_path: Path
    ) -> None:
        """The emitted production.py must be syntactically valid Python."""
        production_py = (
            generated_project_path / "testproject" / "settings" / "production.py"
        )
        assert production_py.exists()
        compile(production_py.read_text(), str(production_py), "exec")


class TestProjectGeneratorAtomicCreation:
    """Tests for atomic project creation (rollback on failure)"""

    def test_rollback_on_template_error(self, tmp_path: Path) -> None:
        """Should clean up temp directory if template rendering fails"""
        # Create generator with nonexistent template
        generator = ProjectGenerator(theme="showcase_react")

        # Monkey-patch to force an error during generation
        original_method = generator._generate_project

        def failing_generate(*args: object, **kwargs: object) -> None:
            raise RuntimeError("Simulated template error")

        generator._generate_project = failing_generate  # type: ignore[method-assign]

        output_path = tmp_path / "failproject"

        with pytest.raises(RuntimeError, match="Failed to generate project"):
            generator.generate("validname", output_path)

        # Output path should not exist (rollback)
        assert not output_path.exists()

        # Restore original method
        generator._generate_project = original_method  # type: ignore[method-assign]


class TestProjectGeneratorMultipleProjects:
    """Tests for generating multiple projects"""

    def test_generate_multiple_projects(self, tmp_path: Path) -> None:
        """Should be able to generate multiple projects"""
        generator = ProjectGenerator(theme="showcase_react")

        projects = ["project1", "project2", "project3"]

        for project_name in projects:
            output_path = tmp_path / project_name
            generator.generate(project_name, output_path)

            assert output_path.exists()
            assert (output_path / "manage.py").exists()
            assert (output_path / project_name / "settings" / "base.py").exists()


class TestGeneratedProjectImageResourceContract:
    """Verify fresh generation emits the image/resource contract."""

    def test_generated_compose_consumes_identity_and_labels_resources(
        self, tmp_path: Path
    ) -> None:
        """Generated Compose keeps direct defaults and labels all removable objects."""
        output_path = tmp_path / "retention_project"
        ProjectGenerator(theme="showcase_react").generate(
            "retention_project", output_path
        )

        compose = (output_path / "docker-compose.yml").read_text()
        dockerfile = (output_path / "Dockerfile").read_text()

        assert (
            'image: "${QS_BACKEND_IMAGE:-quickscale-backend:retention_project}"'
            in compose
        )
        assert (
            'container_name: "${QS_RESOURCE_PREFIX:-retention_project}_backend"'
            in compose
        )
        assert (
            'container_name: "${QS_RESOURCE_PREFIX:-retention_project}_db"' in compose
        )
        assert (
            'container_name: "${QS_RESOURCE_PREFIX:-retention_project}_frontend"'
            in compose
        )
        assert compose.count('com.quickscale.owner: "quickscale"') == 7
        assert compose.count('com.quickscale.lifecycle: "e2e"') == 7
        assert compose.count("com.quickscale.scope:") == 7
        assert 'com.quickscale.owner="quickscale"' in dockerfile
        assert 'com.quickscale.image-contract="${QS_IMAGE_CONTRACT}"' in dockerfile
        assert 'com.quickscale.image-digest="${QS_BACKEND_IMAGE_DIGEST}"' in dockerfile


class TestProjectGeneratorThemeValidation:
    """Tests for theme validation and template path edge cases."""

    def test_init_raises_value_error_when_theme_dir_missing_in_custom_template_dir(
        self, tmp_path: Path
    ) -> None:
        """ValueError raised when custom template_dir has no theme subdirectory."""
        template_dir = tmp_path / "templates"
        template_dir.mkdir()

        with pytest.raises(ValueError, match="Theme directory not found"):
            ProjectGenerator(template_dir=template_dir, theme="showcase_react")

    def test_init_rejects_removed_htmx_theme(self, tmp_path: Path) -> None:
        """ValueError raised for removed showcase_htmx theme."""
        template_dir = tmp_path / "mytemplates"
        template_dir.mkdir()
        (template_dir / "themes" / "showcase_react").mkdir(parents=True)

        with pytest.raises(ValueError, match="Invalid theme 'showcase_htmx'"):
            ProjectGenerator(template_dir=template_dir, theme="showcase_htmx")

    def test_returns_theme_path_when_theme_template_exists(
        self, tmp_path: Path
    ) -> None:
        """Theme-specific template is preferred over common template."""
        template_dir = tmp_path / "templates"
        theme_dir = template_dir / "themes" / "showcase_react"
        theme_dir.mkdir(parents=True)
        (theme_dir / "mytemplate.html.j2").write_text("{{ project_name }}")

        generator = ProjectGenerator(template_dir=template_dir, theme="showcase_react")

        assert (
            generator._get_theme_template_path("mytemplate.html.j2")
            == "themes/showcase_react/mytemplate.html.j2"
        )

    def test_returns_common_path_when_only_common_template_exists(
        self, tmp_path: Path
    ) -> None:
        """Returns common/ path when theme template is absent but common exists."""
        template_dir = tmp_path / "templates"
        theme_dir = template_dir / "themes" / "showcase_react"
        theme_dir.mkdir(parents=True)
        common_dir = template_dir / "common"
        common_dir.mkdir()
        (common_dir / "fallback.html.j2").write_text("fallback content")

        generator = ProjectGenerator(template_dir=template_dir, theme="showcase_react")

        assert (
            generator._get_theme_template_path("fallback.html.j2")
            == "common/fallback.html.j2"
        )

    def test_raises_file_not_found_when_neither_theme_nor_common_exists(
        self, tmp_path: Path
    ) -> None:
        """Raises FileNotFoundError with attempted paths when template is missing."""
        template_dir = tmp_path / "templates"
        (template_dir / "themes" / "showcase_react").mkdir(parents=True)

        generator = ProjectGenerator(template_dir=template_dir, theme="showcase_react")

        with pytest.raises(
            FileNotFoundError,
            match="Template 'some_root_template.j2' not found for theme 'showcase_react'",
        ):
            generator._get_theme_template_path("some_root_template.j2")


class TestProjectGeneratorErrorPaths:
    """Tests for generate() and poetry lock error handling."""

    @pytest.fixture(autouse=True)
    def _exercise_real_poetry_lock(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Opt back into the real ``_generate_poetry_lock`` code path.

        The test lane sets ``QS_SKIP_POETRY_LOCK`` at conftest import so
        generation never shells out to Poetry. These tests deliberately
        exercise that method (with a mocked subprocess, so no real Poetry
        runs), so the skip must be cleared here.
        """
        monkeypatch.delenv("QS_SKIP_POETRY_LOCK", raising=False)

    def test_generate_raises_permission_error_when_ensure_directory_fails(
        self, tmp_path: Path
    ) -> None:
        """PermissionError raised when parent dir creation fails with OSError."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "nonexistent_parent" / "subdir" / "myproject"

        with patch(
            "quickscale_core.generator.generator.ensure_directory",
            side_effect=OSError("disk full"),
        ):
            with pytest.raises(PermissionError, match="Cannot create parent directory"):
                generator.generate("myproject", output_path)

    def test_generate_raises_permission_error_when_access_denied(
        self, tmp_path: Path
    ) -> None:
        """PermissionError raised via os.access check returning False."""
        generator = ProjectGenerator(theme="showcase_react")
        parent_dir = tmp_path / "existing_parent"
        parent_dir.mkdir()
        output_path = parent_dir / "myproject"

        with patch("os.access", return_value=False):
            with pytest.raises(PermissionError, match="not writable"):
                generator.generate("myproject", output_path)

    def test_generate_poetry_lock_raises_when_poetry_is_missing(
        self, tmp_path: Path
    ) -> None:
        """A missing poetry executable fails generation instead of warning."""
        generator = ProjectGenerator(theme="showcase_react")
        project_path = tmp_path / "fakeproject"
        project_path.mkdir()

        with patch("subprocess.run", side_effect=FileNotFoundError("poetry not found")):
            with pytest.raises(RuntimeError, match="Poetry was not found"):
                generator._generate_poetry_lock(project_path)

    def test_generate_poetry_lock_raises_on_timeout(self, tmp_path: Path) -> None:
        """A hung `poetry lock` fails generation instead of blocking or warning."""
        generator = ProjectGenerator(theme="showcase_react")
        project_path = tmp_path / "fakeproject"
        project_path.mkdir()

        with patch(
            "subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd=["poetry", "lock"], timeout=300),
        ):
            with pytest.raises(RuntimeError, match="timed out"):
                generator._generate_poetry_lock(project_path)

    def test_generate_poetry_lock_passes_timeout(self, tmp_path: Path) -> None:
        """The `poetry lock` subprocess must be bounded by a timeout."""
        generator = ProjectGenerator(theme="showcase_react")
        project_path = tmp_path / "fakeproject"
        project_path.mkdir()
        (project_path / "poetry.lock").write_text("locked\n", encoding="utf-8")

        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stderr = ""

        with patch("subprocess.run", return_value=mock_result) as mock_run:
            generator._generate_poetry_lock(project_path)

        assert mock_run.call_args.kwargs.get("timeout") is not None

    def test_generate_poetry_lock_uses_isolated_environment(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Generated-project Poetry lock must not inherit the ambient virtualenv."""
        generator = ProjectGenerator(theme="showcase_react")
        project_path = tmp_path / "fakeproject"
        project_path.mkdir()
        (project_path / "poetry.lock").write_text("locked\n", encoding="utf-8")
        ambient_venv = tmp_path / "ambient-venv"
        ambient_venv_bin = str(ambient_venv / "bin")
        monkeypatch.setenv("VIRTUAL_ENV", str(ambient_venv))
        monkeypatch.setenv("POETRY_ACTIVE", "1")
        monkeypatch.setenv("PATH", os.pathsep.join((ambient_venv_bin, "/usr/bin")))

        mock_result = MagicMock(returncode=0, stderr="")
        with patch("subprocess.run", return_value=mock_result) as mock_run:
            generator._generate_poetry_lock(project_path)

        isolated_env = mock_run.call_args.kwargs["env"]
        assert "VIRTUAL_ENV" not in isolated_env
        assert "POETRY_ACTIVE" not in isolated_env
        assert ambient_venv_bin not in isolated_env["PATH"]
        assert isolated_env["POETRY_VIRTUALENVS_IN_PROJECT"] == "true"

    def test_generate_poetry_lock_raises_on_nonzero_return_code(
        self, tmp_path: Path
    ) -> None:
        """A failed `poetry lock` fails generation and carries its diagnostics."""
        generator = ProjectGenerator(theme="showcase_react")
        project_path = tmp_path / "fakeproject"
        project_path.mkdir()

        mock_result = MagicMock()
        mock_result.returncode = 1
        mock_result.stderr = "some error output"
        mock_result.stdout = ""

        with patch("subprocess.run", return_value=mock_result):
            with pytest.raises(
                RuntimeError, match="`poetry lock` failed with exit code 1"
            ) as excinfo:
                generator._generate_poetry_lock(project_path)

        assert "some error output" in str(excinfo.value)

    def test_generate_removes_the_staged_project_when_poetry_lock_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A simulated lock failure exits nonzero and leaves no half-written project."""
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "myproject"
        staging = tmp_path / "staged"

        def _make_staging(**_: object) -> str:
            staging.mkdir()
            return str(staging)

        monkeypatch.setattr(
            "quickscale_core.generator.generator.tempfile.mkdtemp", _make_staging
        )
        failed = MagicMock(returncode=1, stderr="resolution failed", stdout="")

        with patch("subprocess.run", return_value=failed):
            with pytest.raises(RuntimeError, match="poetry lock"):
                generator.generate("myproject", output_path)

        assert not output_path.exists()
        assert not staging.exists()

    def test_generate_honors_the_skip_poetry_lock_probe(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The offline probe variable still generates a project without a lock."""
        monkeypatch.setenv("QS_SKIP_POETRY_LOCK", "1")
        generator = ProjectGenerator(theme="showcase_react")
        output_path = tmp_path / "myproject"

        with patch("subprocess.run") as mock_run:
            generator.generate("myproject", output_path)

        mock_run.assert_not_called()
        assert (output_path / "manage.py").exists()
        assert not (output_path / "poetry.lock").exists()

    def test_generate_poetry_lock_raises_when_it_writes_no_lock(
        self, tmp_path: Path
    ) -> None:
        """A zero exit without the lockfile still fails generation."""
        generator = ProjectGenerator(theme="showcase_react")
        project_path = tmp_path / "fakeproject"
        project_path.mkdir()

        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stderr = ""
        mock_result.stdout = ""

        with patch("subprocess.run", return_value=mock_result):
            with pytest.raises(RuntimeError, match="wrote no poetry.lock"):
                generator._generate_poetry_lock(project_path)

    def test_generate_poetry_lock_succeeds_silently(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """No output when poetry lock runs successfully."""
        generator = ProjectGenerator(theme="showcase_react")
        project_path = tmp_path / "fakeproject"
        project_path.mkdir()
        (project_path / "poetry.lock").write_text("locked\n", encoding="utf-8")

        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stderr = ""

        with patch("subprocess.run", return_value=mock_result):
            generator._generate_poetry_lock(project_path)

        captured = capsys.readouterr()
        assert captured.err == ""


class TestMappingDrivenGeneration:
    """Mapping-driven generation correctness.

    Verifies that ``get_generator_emission_mapping`` is the authoritative
    single source of truth and that production generation consumes it
    faithfully.
    """

    # Known executable files at emitted-project paths.
    # Note: start.sh is intentionally NOT included to preserve backward
    # compat (original file_mappings had start.sh executable=False).
    # predeploy.sh has no such history and is a directly runnable launcher.
    _EXECUTABLE_EMITTED = frozenset({"manage.py", "scripts/lint.sh", "predeploy.sh"})

    @staticmethod
    def _get_template_dir() -> Path:
        """Resolve the live template directory from a temporary generator."""
        import quickscale_core

        return Path(quickscale_core.__file__).parent / "generator" / "templates"

    # ------------------------------------------------------------------
    # Mapping correctness
    # ------------------------------------------------------------------

    def test_mapping_contains_poetry_lock(self) -> None:
        """The mapping should always include a poetry.lock entry."""
        mapping = get_generator_emission_mapping(
            self._get_template_dir(), theme="showcase_react"
        )
        assert "poetry.lock" in mapping
        assert "dynamic" in mapping["poetry.lock"]

    def test_mapping_no_duplicate_destinations(self) -> None:
        """The mapping must never contain duplicate emitted paths."""
        mapping = get_generator_emission_mapping(
            self._get_template_dir(), theme="showcase_react"
        )
        assert len(mapping) == len(set(mapping.keys())), (
            "Duplicate destinations in mapping for showcase_react"
        )

    def test_mapping_react_has_frontend_files(self) -> None:
        """React theme mapping must include frontend/ files."""
        react_map = get_generator_emission_mapping(
            self._get_template_dir(), theme="showcase_react"
        )
        assert any(k.startswith("frontend/") for k in react_map), (
            "React theme should include frontend/ files"
        )
        assert not any(k.startswith("static/") for k in react_map), (
            "React theme should not include static/ files"
        )
        assert not any("templates/components/" in k for k in react_map), (
            "React theme should not include templates/components/"
        )

    def test_mapping_shared_django_templates_present(self) -> None:
        """React theme must map shared Django templates (admin overrides)."""
        mapping = get_generator_emission_mapping(
            self._get_template_dir(), theme="showcase_react"
        )
        assert "templates/admin/index.html" in mapping, (
            "admin/index.html missing from showcase_react mapping"
        )
        assert "templates/admin/app_index.html" in mapping, (
            "admin/app_index.html missing from showcase_react mapping"
        )

    # ------------------------------------------------------------------
    # Since the change, selected_modules no longer filters frontend/src files;
    # all optional source files are always present as dormant entries.
    # selected_modules parameter is retained for non-frontend surfaces.
    # ------------------------------------------------------------------

    def test_selected_modules_does_not_filter_the_frontend_layer(self) -> None:
        """selected_modules never filters the build-time frontend files."""
        mapping = get_generator_emission_mapping(
            self._get_template_dir(),
            theme="showcase_react",
            selected_modules=[],
        )
        assert "frontend/src/index.css" in mapping
        assert "frontend/src/alpine.ts" in mapping
        assert "frontend/src/analytics.ts" in mapping
        assert "frontend/src/quickscaleSources.css" in mapping
        assert "frontend/src/quickscaleUi.css" in mapping
        # The retired SPA pages and seam files are gone.
        assert "frontend/src/App.tsx" not in mapping
        assert "frontend/src/main.tsx" not in mapping
        assert "frontend/src/pages/BlogPage.tsx" not in mapping
        assert "frontend/src/quickscaleSeam.d.ts" not in mapping

    # ------------------------------------------------------------------
    # Generated-tree completeness: every mapped file exists on disk
    # ------------------------------------------------------------------

    def test_generated_tree_matches_mapping_react(self, tmp_path: Path) -> None:
        """Generated React project must contain every file in the mapping."""
        template_dir = self._get_template_dir()
        project_name = "validname"
        mapping = get_generator_emission_mapping(
            template_dir,
            theme="showcase_react",
            package_name=project_name,
        )
        gen = ProjectGenerator(template_dir=template_dir, theme="showcase_react")
        output = tmp_path / "test_react_map"
        gen.generate(project_name, output)

        missing = [
            ep for ep in mapping if ep != "poetry.lock" and not (output / ep).exists()
        ]
        assert not missing, (
            f"React generated project missing {len(missing)} file(s): {missing[:10]}"
        )

    def test_generated_tree_matches_mapping_react_with_selection(
        self, tmp_path: Path
    ) -> None:
        """Generated React project with selected modules must match mapping."""
        template_dir = self._get_template_dir()
        project_name = "validname"
        selected = ["blog", "forms", "social"]
        mapping = get_generator_emission_mapping(
            template_dir,
            theme="showcase_react",
            package_name=project_name,
            selected_modules=selected,
        )
        gen = ProjectGenerator(
            template_dir=template_dir,
            theme="showcase_react",
            selected_modules=selected,
        )
        output = tmp_path / "test_react_sel_map"
        gen.generate(project_name, output)

        missing = [
            ep for ep in mapping if ep != "poetry.lock" and not (output / ep).exists()
        ]
        assert not missing, (
            f"React+selection generated project missing {len(missing)} "
            f"file(s): {missing[:10]}"
        )

    # ------------------------------------------------------------------
    # Executable modes
    # ------------------------------------------------------------------

    def test_executable_files_have_correct_mode(self, tmp_path: Path) -> None:
        """manage.py, scripts/lint.sh, and predeploy.sh must be executable.

        Note: start.sh is intentionally NOT executable — see
        ``_EXECUTABLE_EMITTED`` exclusion comment above.  This test
        reflects the actual production mode, not an aspirational
        docstring.
        """
        template_dir = self._get_template_dir()
        gen = ProjectGenerator(template_dir=template_dir, theme="showcase_react")
        output = tmp_path / "test_exec"
        gen.generate("validname", output)

        for emitted in self._EXECUTABLE_EMITTED:
            fpath = output / emitted
            assert fpath.exists(), f"{emitted} should exist"
            assert os.access(fpath, os.X_OK), f"{emitted} should be executable"

    def test_non_executable_files_not_executable(self, tmp_path: Path) -> None:
        """Non-executable mapped files must NOT have exec mode."""
        template_dir = self._get_template_dir()
        gen = ProjectGenerator(template_dir=template_dir, theme="showcase_react")
        output = tmp_path / "test_noexec"
        gen.generate("validname", output)

        non_exec_samples = (
            "Makefile",
            "pyproject.toml",
            "README.md",
        )
        for emitted in non_exec_samples:
            candidate = output / emitted
            if candidate.exists():
                assert not os.access(candidate, os.X_OK), (
                    f"{candidate} should NOT be executable"
                )
        # Also check a package file inside the project directory
        pkg_init = output / "validname" / "__init__.py"
        if pkg_init.exists():
            assert not os.access(pkg_init, os.X_OK), (
                f"{pkg_init} should NOT be executable"
            )

    # ------------------------------------------------------------------
    # Non-Jinja byte-preserving copy
    # ------------------------------------------------------------------

    def test_non_jinja_file_bytes_preserved(self, tmp_path: Path) -> None:
        """Non-Jinja theme files must be byte-identical (shutil.copy2)."""
        template_dir = self._get_template_dir()
        # Pick a representative non-Jinja source
        non_jinja_rel = "themes/showcase_react/src/analytics.ts"
        source_path = template_dir / non_jinja_rel
        assert source_path.exists(), f"Non-Jinja source not found: {source_path}"
        original = source_path.read_bytes()

        gen = ProjectGenerator(template_dir=template_dir, theme="showcase_react")
        output = tmp_path / "test_bytes"
        gen.generate("validname", output)

        emitted_path = output / "frontend" / "src" / "analytics.ts"
        assert emitted_path.exists(), "Emitted non-Jinja file not found"
        assert emitted_path.read_bytes() == original, (
            "Non-Jinja file must be byte-identical after generation"
        )

    # ------------------------------------------------------------------
    # Union mapping for the change (no duplicates, covers all themes)
    # ------------------------------------------------------------------

    def test_react_mapping_has_expected_files(self) -> None:
        """React theme mapping must contain expected files."""
        react_map = get_generator_emission_mapping(
            self._get_template_dir(), theme="showcase_react"
        )

        # Build-time frontend layer (the SPA is retired)
        assert "frontend/src/index.css" in react_map
        assert "frontend/src/alpine.ts" in react_map
        assert "frontend/src/analytics.ts" in react_map
        assert "frontend/src/App.tsx" not in react_map
        assert "frontend/src/main.tsx" not in react_map
        assert "frontend/src/quickscaleSeam.d.ts" not in react_map
        assert "frontend/package.json" in react_map

        # Project-owned design layer.
        assert "frontend/design/tokens.css" in react_map
        assert "frontend/design/tailwind.preset.js" not in react_map
        assert "frontend/design/fonts/README.md" in react_map
        assert "frontend/design/brand/README.md" in react_map

        # Managed UI kit component classes
        assert "frontend/src/quickscaleUi.css" in react_map

        # Shared files should be present
        assert "Makefile" in react_map

    def test_managed_project_files_are_emitted_verbatim(self, tmp_path: Path) -> None:
        """Generation emits the managed project files byte-for-byte.

        Their paths are the managed project paths the hash guard records, so
        generation and ``apply``/``update`` agree on one content and one
        location per file.
        """
        from quickscale_core.generator.analytics_assets import (
            READER_DECLARATION_RELATIVE_PATH,
            READER_IMPLEMENTATION_RELATIVE_PATH,
            READER_SHIM_RELATIVE_PATH,
            render_analytics_declaration,
            render_analytics_implementation,
            render_analytics_shim,
        )
        from quickscale_core.generator.ci_environment import (
            CI_ENVIRONMENT_RELATIVE_PATH,
        )
        from quickscale_core.generator.dev_proxy_routes import (
            DEV_PROXY_ROUTES_RELATIVE_PATH,
            render_dev_proxy_routes,
        )
        from quickscale_core.generator.island_entries import (
            ISLAND_ENTRIES_RELATIVE_PATH,
        )
        from quickscale_core.generator.kit_styles import (
            KIT_STYLES_RELATIVE_PATH,
            render_kit_styles,
        )
        from quickscale_core.generator.operations_page import (
            OPERATIONS_PAGE_RELATIVE_PATH,
        )
        from quickscale_core.generator.tailwind_sources import (
            TAILWIND_SOURCES_RELATIVE_PATH,
            render_tailwind_sources,
        )
        from quickscale_core.project_state_hashes import DEFAULT_MANAGED_PROJECT_PATHS

        mapping = get_generator_emission_mapping(
            self._get_template_dir(), theme="showcase_react"
        )
        assert CI_ENVIRONMENT_RELATIVE_PATH in mapping
        assert OPERATIONS_PAGE_RELATIVE_PATH in mapping
        assert TAILWIND_SOURCES_RELATIVE_PATH in mapping
        assert KIT_STYLES_RELATIVE_PATH in mapping
        assert DEV_PROXY_ROUTES_RELATIVE_PATH in mapping
        assert DEFAULT_MANAGED_PROJECT_PATHS == (
            CI_ENVIRONMENT_RELATIVE_PATH,
            OPERATIONS_PAGE_RELATIVE_PATH,
            TAILWIND_SOURCES_RELATIVE_PATH,
            KIT_STYLES_RELATIVE_PATH,
            ISLAND_ENTRIES_RELATIVE_PATH,
            DEV_PROXY_ROUTES_RELATIVE_PATH,
            READER_IMPLEMENTATION_RELATIVE_PATH,
            READER_DECLARATION_RELATIVE_PATH,
            READER_SHIM_RELATIVE_PATH,
        )

        gen = ProjectGenerator(theme="showcase_react")
        output = tmp_path / "managed_project_files"
        gen.generate("validname", output)

        emitted_sources = output / TAILWIND_SOURCES_RELATIVE_PATH
        assert emitted_sources.read_text() == render_tailwind_sources(None)
        emitted_routes = output / DEV_PROXY_ROUTES_RELATIVE_PATH
        assert emitted_routes.read_text() == render_dev_proxy_routes(None)
        emitted_kit_styles = output / KIT_STYLES_RELATIVE_PATH
        assert emitted_kit_styles.read_text() == render_kit_styles()
        emitted_analytics = output / READER_IMPLEMENTATION_RELATIVE_PATH
        assert emitted_analytics.read_text() == render_analytics_implementation()
        emitted_declaration = output / READER_DECLARATION_RELATIVE_PATH
        assert emitted_declaration.read_text() == render_analytics_declaration()
        emitted_shim = output / READER_SHIM_RELATIVE_PATH
        assert emitted_shim.read_text() == render_analytics_shim()
        overrides = output / "frontend/src/analyticsOverrides.ts"
        assert "export const analyticsInitOverrides" in overrides.read_text()
        entry = (output / "frontend" / "src" / "index.css").read_text()
        assert '@import "./quickscaleUi.css";' in entry

    def test_managed_dev_proxy_routes_follow_selected_modules(
        self, tmp_path: Path
    ) -> None:
        """The managed route list follows the selected manifests."""
        from quickscale_core.generator.dev_proxy_routes import (
            DEV_PROXY_ROUTES_RELATIVE_PATH,
            render_dev_proxy_routes,
        )

        gen = ProjectGenerator(
            theme="showcase_react", selected_modules=["blog", "forms", "social"]
        )
        output = tmp_path / "dev_proxy_routes"
        gen.generate("validname", output)

        emitted = (output / DEV_PROXY_ROUTES_RELATIVE_PATH).read_text()
        assert emitted == render_dev_proxy_routes(["blog", "forms", "social"])
        for route in ("/blog", "/forms", "/social", "/_quickscale/social"):
            assert f"  '{route}'," in emitted
        assert "/notifications" not in emitted

        vite_config = (output / "frontend" / "vite.config.ts").read_text()
        assert (
            "import { QS_DEV_PROXY_ROUTES } from './src/quickscaleRoutes'"
            in vite_config
        )
        assert "proxy: quickscaleDevProxy()" in vite_config
        assert "'/blog'" not in vite_config

    def test_managed_tailwind_sources_list_selected_modules(
        self, tmp_path: Path
    ) -> None:
        """The managed ``@source`` list names the selected embedded modules."""
        from quickscale_core.generator.tailwind_sources import (
            TAILWIND_SOURCES_RELATIVE_PATH,
            render_tailwind_sources,
        )

        gen = ProjectGenerator(
            theme="showcase_react", selected_modules=["crm", "blog", "blog"]
        )
        output = tmp_path / "tailwind_sources"
        gen.generate("validname", output)

        emitted = (output / TAILWIND_SOURCES_RELATIVE_PATH).read_text()
        from quickscale_core.generator.island_entries import (
            island_sources,
            load_declared_islands,
        )

        expected_sources = render_tailwind_sources(
            ["blog", "crm"],
            island_sources(load_declared_islands(["blog", "crm"])),
        )
        assert emitted == expected_sources
        assert '@source "../../modules/blog";' in emitted
        assert '@source "../../modules/crm";' in emitted
        assert '@source "../../modules/blog/islands/reading_progress.tsx";' in emitted
        # Two module folders plus the blog island's declared entry.
        assert emitted.count('@source "../../modules/') == 3

    def test_managed_ci_environment_file_is_emitted_verbatim(
        self, tmp_path: Path
    ) -> None:
        """Generation emits the managed CI environment file byte-for-byte.

        The emission renders from the shipped manifests' ``ci_env``
        declarations, the same content ``apply``/``update``/``remove``
        regenerate under the managed-file hash guard, so the generated
        workflow's one load step reads one content in every case.
        """
        from quickscale_core.generator.ci_environment import (
            CI_ENVIRONMENT_RELATIVE_PATH,
            ci_environment_entries,
            render_ci_environment,
        )

        gen = ProjectGenerator(theme="showcase_react")
        output = tmp_path / "ci_environment"
        gen.generate("validname", output)

        emitted = output / CI_ENVIRONMENT_RELATIVE_PATH
        assert emitted.read_text() == render_ci_environment(
            ci_environment_entries(None)
        )

        empty_output = tmp_path / "ci_environment_empty"
        ProjectGenerator(theme="showcase_react", selected_modules=[]).generate(
            "validname", empty_output
        )
        assert (empty_output / CI_ENVIRONMENT_RELATIVE_PATH).read_text() == ""

    def test_managed_ci_environment_file_is_tracked_by_git(
        self, tmp_path: Path
    ) -> None:
        """The generated ignore rules do not exclude the managed CI file.

        The generated workflow loads ``.github/quickscale-ci-env`` in one
        step, so the project's own ``.gitignore`` must not treat it as a local
        secret file: a fresh project committed with ``git add -A`` has to
        carry the file, or the first CI run fails on a missing file.
        """
        from quickscale_core.generator.ci_environment import (
            CI_ENVIRONMENT_RELATIVE_PATH,
        )

        gen = ProjectGenerator(theme="showcase_react")
        output = tmp_path / "ci_environment_tracked"
        gen.generate("validname", output)

        subprocess.run(["git", "init", "-q"], cwd=output, check=True)
        subprocess.run(["git", "add", "-A"], cwd=output, check=True)
        listed = subprocess.run(
            ["git", "ls-files", "--error-unmatch", CI_ENVIRONMENT_RELATIVE_PATH],
            cwd=output,
            check=True,
            capture_output=True,
            text=True,
        )
        assert listed.stdout.strip() == CI_ENVIRONMENT_RELATIVE_PATH

    def test_managed_operations_page_is_emitted_verbatim(self, tmp_path: Path) -> None:
        """Generation emits the managed operations page byte-for-byte.

        The page renders from the shipped manifests' ``operations``
        declarations, the same content ``apply``/``update``/``remove``
        regenerate under the managed-file hash guard, so the user-owned
        ``OPERATIONS.md`` link reads one content in every case.
        """
        from quickscale_core.generator.operations_page import (
            OPERATIONS_PAGE_RELATIVE_PATH,
            render_operations_page,
        )

        gen = ProjectGenerator(theme="showcase_react")
        output = tmp_path / "operations_page"
        gen.generate("validname", output)

        emitted = output / OPERATIONS_PAGE_RELATIVE_PATH
        assert emitted.read_text() == render_operations_page(None)

        empty_output = tmp_path / "operations_page_empty"
        ProjectGenerator(theme="showcase_react", selected_modules=[]).generate(
            "validname", empty_output
        )
        assert (empty_output / OPERATIONS_PAGE_RELATIVE_PATH).read_text() == (
            render_operations_page([])
        )

    def test_managed_operations_page_is_tracked_by_git(self, tmp_path: Path) -> None:
        """The generated ignore rules do not exclude the managed page.

        The user-owned ``OPERATIONS.md`` links ``quickscale-operations.md``,
        so the project's own ``.gitignore`` must not treat it as an artifact:
        a fresh project committed with ``git add -A`` has to carry the page,
        or the link dangles for anyone reading the repository.
        """
        from quickscale_core.generator.operations_page import (
            OPERATIONS_PAGE_RELATIVE_PATH,
        )

        gen = ProjectGenerator(theme="showcase_react")
        output = tmp_path / "operations_page_tracked"
        gen.generate("validname", output)

        subprocess.run(["git", "init", "-q"], cwd=output, check=True)
        subprocess.run(["git", "add", "-A"], cwd=output, check=True)
        listed = subprocess.run(
            ["git", "ls-files", "--error-unmatch", OPERATIONS_PAGE_RELATIVE_PATH],
            cwd=output,
            check=True,
            capture_output=True,
            text=True,
        )
        assert listed.stdout.strip() == OPERATIONS_PAGE_RELATIVE_PATH


class TestExactManifestParity:
    """Durable exact-manifest parity: every generated file's path, SHA-256
    content hash, and executable mode is pinned against a checked-in fixture.

    The fixture (``emission_manifests.json``) is built independently from
    current template generation, **not** derived from
    ``get_generator_emission_mapping`` or production output at test runtime.
    This means an omitted mapping entry will cause a test failure (the
    generated tree will contain a file the fixture does not expect, or the
    fixture expects a file the tree is missing), which the mapping-consumption
    tests cannot catch because they derive their expected set from the same
    mapping.

    ``poetry.lock`` is excluded from the fixture because it is a dynamically
    generated artifact whose content varies per environment.  All other emitted
    files are pinned.
    """

    _FIXTURE_PATH = Path(__file__).parents[1] / "fixtures" / "emission_manifests.json"

    _VARIANTS: dict[str, dict] = {
        "react_default": {
            "theme": "showcase_react",
            "selected_modules": None,
            "project_name": "testproject",
        },
        "react_empty": {
            "theme": "showcase_react",
            "selected_modules": [],
            "project_name": "testproject",
        },
        "react_selected": {
            "theme": "showcase_react",
            "selected_modules": ["blog", "forms", "social"],
            "project_name": "testproject",
        },
    }

    # Files that are inherently non-deterministic and excluded from
    # exact manifest comparison.
    _DYNAMIC_PATHS = frozenset({"poetry.lock"})

    _EXCLUDED_PREFIXES = (".venv/",)

    # Files whose *content* legitimately varies with the host running the
    # generator, and so cannot carry a pinned cross-machine hash. Each entry
    # must carry its own reviewable rationale. .env embeds DOCKER_UID/DOCKER_GID
    # from the invoking user (templates/.env.j2), which differs between a
    # developer box and a CI runner. Its presence and mode are still asserted;
    # only the hash is skipped.
    _HOST_DEPENDENT_PATHS: dict[str, str] = {
        ".env": (
            "Embeds DOCKER_UID/DOCKER_GID from the invoking host, which differs "
            "between developer machines and CI runners."
        ),
    }

    # A second exception requires an explicit rationale above. Do not add a
    # third hand-maintained exception until host dependence is derived from an
    # authoritative generator or template property.
    _MAX_HAND_MAINTAINED_HOST_DEPENDENCIES = 2

    @staticmethod
    def _canonical_mode(path: Path) -> str:
        """Return a umask-independent mode for *path*.

        The generator writes files without an explicit chmod, so the
        group/other bits it lands on are decided by the invoking process's
        umask (002 on a typical developer box, 022 on a CI runner). Pinning
        the raw mode would bind the fixture to one machine's umask. The
        property the generator actually controls is whether a file is
        executable, so normalize to that.
        """
        return "755" if os.stat(path).st_mode & 0o111 else "644"

    @staticmethod
    def _canonical_fixture_mode(mode: str) -> str:
        """Normalize a fixture-recorded mode the same way as _canonical_mode."""
        return "755" if int(mode, 8) & 0o111 else "644"

    # ------------------------------------------------------------------
    # Fixture validation
    # ------------------------------------------------------------------

    def test_fixture_is_valid_json(self) -> None:
        """The checked-in fixture must be parseable JSON."""
        assert self._FIXTURE_PATH.exists(), f"Fixture not found at {self._FIXTURE_PATH}"
        data = json.loads(self._FIXTURE_PATH.read_text())
        assert "_provenance" in data, "Fixture must include _provenance section"
        for var_key in self._VARIANTS:
            assert var_key in data, f"Fixture missing variant {var_key!r}"
            excluded = [
                path
                for path in data[var_key]
                if path.startswith(self._EXCLUDED_PREFIXES)
            ]
            assert not excluded, (
                f"Fixture variant {var_key!r} contains excluded paths: {excluded[:10]}"
            )

    def test_fixture_provenance_matches_variants(self) -> None:
        """The fixture's _provenance.variants must match this test's variant table."""
        data = json.loads(self._FIXTURE_PATH.read_text())
        prov = data.get("_provenance", {}).get("variants", {})
        for var_key, cfg in self._VARIANTS.items():
            pv = prov.get(var_key, {})
            assert pv.get("theme") == cfg["theme"], (
                f"Provenance theme mismatch for {var_key}"
            )
            assert pv.get("selected_modules") == cfg["selected_modules"], (
                f"Provenance selected_modules mismatch for {var_key}"
            )

    def test_host_dependent_exceptions_are_accountable_and_bounded(self) -> None:
        """Every host-dependent hash exemption has a rationale and policy cap."""
        assert self._HOST_DEPENDENT_PATHS, (
            "At least one host-dependent path is expected"
        )
        assert all(
            path.strip() and rationale.strip()
            for path, rationale in self._HOST_DEPENDENT_PATHS.items()
        ), "Every host-dependent path must have a nonblank rationale"
        assert len(self._HOST_DEPENDENT_PATHS) <= (
            self._MAX_HAND_MAINTAINED_HOST_DEPENDENCIES
        ), (
            "A third hand-maintained host-dependent exception requires "
            "authoritative generator/template derivation first"
        )

    # ------------------------------------------------------------------
    # Manifest parity per variant
    # ------------------------------------------------------------------

    @pytest.mark.parametrize("variant", list(_VARIANTS.keys()))
    def test_generated_tree_matches_manifest(
        self, tmp_path: Path, variant: str
    ) -> None:
        """For each variant, every emitted file (except poetry.lock) must
        match the checked-in manifest's path, SHA-256 hash, and mode."""
        cfg = self._VARIANTS[variant]
        fixture = json.loads(self._FIXTURE_PATH.read_text())
        expected = fixture.get(variant, {})
        assert expected, f"No manifest data for variant {variant!r}"

        generator = ProjectGenerator(
            theme=cfg["theme"],
            selected_modules=cfg.get("selected_modules"),
        )
        output = tmp_path / variant
        generator.generate(cfg["project_name"], output)

        actual: dict[str, dict] = {}
        for fpath in sorted(output.rglob("*")):
            if not fpath.is_file():
                continue
            rel = str(fpath.relative_to(output))
            if rel in self._DYNAMIC_PATHS:
                continue
            if rel.startswith(self._EXCLUDED_PREFIXES):
                continue
            content = fpath.read_bytes()
            actual[rel] = {
                "mode": self._canonical_mode(fpath),
                "sha256": hashlib.sha256(content).hexdigest(),
            }

        # Also exclude .venv/ entries from expected set
        expected = {
            k: v
            for k, v in expected.items()
            if not k.startswith(self._EXCLUDED_PREFIXES)
        }
        missing = set(expected.keys()) - set(actual.keys())
        extra = set(actual.keys()) - set(expected.keys())
        mismatch: list[str] = []

        for path, exp_entry in expected.items():
            if path not in actual:
                continue
            act = actual[path]
            exp_mode = self._canonical_fixture_mode(exp_entry["mode"])
            if act["mode"] != exp_mode:
                mismatch.append(f"{path}: mode expected {exp_mode}, got {act['mode']}")
            if path in self._HOST_DEPENDENT_PATHS:
                # Present and correctly-moded, but its bytes embed host
                # identity — see _HOST_DEPENDENT_PATHS.
                continue
            if act["sha256"] != exp_entry["sha256"]:
                mismatch.append(
                    f"{path}: sha256 expected {exp_entry['sha256']}, got {act['sha256']}"
                )

        # Build a single assertion message with all discrepancies
        errors: list[str] = []
        if missing:
            errors.append(
                f"Files in fixture but absent from generated tree ({len(missing)}):\n  "
                + "\n  ".join(sorted(missing)[:20])
            )
        if extra:
            errors.append(
                f"Files in generated tree but absent from fixture ({len(extra)}):\n  "
                + "\n  ".join(sorted(extra)[:20])
            )
        if mismatch:
            errors.append(
                f"Content/mode mismatches ({len(mismatch)}):\n  "
                + "\n  ".join(mismatch[:20])
            )

        assert not errors, (
            f"Variant {variant!r} manifest parity failure:\n" + "\n".join(errors)
        )

    # ------------------------------------------------------------------
    # Stability check: current run against itself
    # ------------------------------------------------------------------

    def test_zero_delta_regeneration_stable(self) -> None:
        """Generating the same variant twice must produce identical trees
        (no non-determinism beyond poetry.lock and .venv)."""
        import tempfile

        cfg = self._VARIANTS["react_default"]
        generator = ProjectGenerator(theme=cfg["theme"])

        def _capture(out_dir: Path) -> dict[str, str]:
            generator.generate(cfg["project_name"], out_dir)
            result: dict[str, str] = {}
            for fpath in sorted(out_dir.rglob("*")):
                if not fpath.is_file():
                    continue
                rel = str(fpath.relative_to(out_dir))
                if rel in self._DYNAMIC_PATHS:
                    continue
                if rel.startswith(self._EXCLUDED_PREFIXES):
                    continue
                result[rel] = hashlib.sha256(fpath.read_bytes()).hexdigest()
            return result

        base = Path(tempfile.mkdtemp())
        try:
            tree1 = _capture(base / "run1")
            tree2 = _capture(base / "run2")
            assert tree1 == tree2, (
                "Two successive generations of react_default produced different trees"
            )
        finally:
            import shutil

            shutil.rmtree(base, ignore_errors=True)
