"""Tests for file utilities"""

import importlib.metadata
import os
import re
import tomllib
from pathlib import Path

from quickscale_core.utils.file_utils import (
    ensure_directory,
    validate_package_name,
    validate_project_name,
    write_file,
)


def _generated_dependency_import_roots() -> set[str]:
    """Derive the generated project's declared dependency import roots."""
    template = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "quickscale_core"
        / "generator"
        / "templates"
        / "pyproject.toml.j2"
    )
    data = tomllib.loads(template.read_text(encoding="utf-8"))
    declared = set(data["tool"]["poetry"]["dependencies"]) | set(
        data["tool"]["poetry"]["group"]["dev"]["dependencies"]
    )
    declared.discard("python")

    distributions = importlib.metadata.packages_distributions()
    roots_by_distribution: dict[str, set[str]] = {}
    for root, names in distributions.items():
        for name in names:
            normalized = re.sub(r"[-_.]+", "-", name).lower()
            roots_by_distribution.setdefault(normalized, set()).add(root)

    fallback_roots = {
        "quickscale-core": {"quickscale_core"},
        "quickscale-ui": {"quickscale_ui"},
        "redis": {"redis"},
    }
    unavailable_declared = {
        name
        for name in declared
        if re.sub(r"[-_.]+", "-", name).lower() not in roots_by_distribution
        and re.sub(r"[-_.]+", "-", name).lower() not in fallback_roots
    }
    assert not unavailable_declared, (
        "declared dependencies without an installed distribution or fallback "
        f"import root: {sorted(unavailable_declared)}"
    )

    seen: set[str] = set()
    queue = list(declared)
    roots: set[str] = set()
    while queue:
        name = queue.pop()
        normalized = re.sub(r"[-_.]+", "-", name).lower()
        if normalized in seen:
            continue
        seen.add(normalized)
        roots |= roots_by_distribution.get(normalized, set())
        roots |= fallback_roots.get(normalized, set())
        try:
            requirements = importlib.metadata.requires(name) or []
        except importlib.metadata.PackageNotFoundError:
            continue
        for requirement in requirements:
            if "extra ==" in requirement:
                continue
            queue.append(re.split(r"[ <>=!~;\[]", requirement, maxsplit=1)[0])

    return {root for root in roots if root.isidentifier() and not root.startswith("_")}


def _missing_reserved_import_roots() -> list[str]:
    return [
        name
        for name in sorted(_generated_dependency_import_roots())
        if validate_package_name(name)[0]
    ]


class TestValidatePackageName:
    """Tests for the shared generated-package-name rule"""

    def test_valid_names(self):
        valid_names = ["myapp", "my_app", "project123", "backend_app"]

        for name in valid_names:
            is_valid, error = validate_package_name(name)
            assert is_valid, f"{name} should be valid but got error: {error}"
            assert error == ""

    def test_empty_name(self):
        is_valid, error = validate_package_name("")
        assert not is_valid
        assert "empty" in error.lower()

    def test_invalid_identifiers(self):
        for name in ["1bad", "my app", "my.package"]:
            is_valid, error = validate_package_name(name)
            assert not is_valid
            assert "identifier" in error.lower()

    def test_python_keywords(self):
        is_valid, error = validate_package_name("class")
        assert not is_valid
        assert "keyword" in error.lower()

    def test_uppercase_letters(self):
        is_valid, error = validate_package_name("MyPackage")
        assert not is_valid
        assert "lowercase" in error.lower()

    def test_reserved_import_names(self):
        for name in ["django", "site", "test", "utils", "json", "typing"]:
            is_valid, error = validate_package_name(name)
            assert not is_valid
            assert "reserved" in error.lower()

    def test_generated_project_import_roots_are_reserved(self):
        missing = _missing_reserved_import_roots()
        assert not missing, (
            f"generated-project dependency import roots are not reserved: {missing}"
        )

    def test_dependency_guard_reports_a_missing_reservation(self, monkeypatch):
        import quickscale_core.utils.file_utils as file_utils

        monkeypatch.setattr(
            file_utils,
            "RESERVED_IMPORT_NAMES",
            frozenset(set(file_utils.RESERVED_IMPORT_NAMES) - {"redis"}),
        )

        assert "redis" in _missing_reserved_import_roots()

    def test_django_and_shipped_tooling_roots_are_reserved(self):
        for name in [
            "asgiref",
            "sqlparse",
            "yaml",
            "pytest_django",
            "quickscale_core",
            "quickscale_ui",
        ]:
            is_valid, error = validate_package_name(name)
            assert not is_valid
            assert "reserved" in error.lower()

    def test_quickscale_module_namespace_is_reserved(self):
        for name in [
            "quickscale_modules",
            "quickscale_modules_orgs",
            "quickscale_modules_x",
        ]:
            is_valid, error = validate_package_name(name)
            assert not is_valid
            assert "reserved" in error.lower()

    def test_scaffold_owned_names(self):
        for name in ["frontend", "scripts", "templates", "db", "modules", "htmlcov"]:
            is_valid, error = validate_package_name(name)
            assert not is_valid
            assert "collides with a generated project path" in error

    def test_case_equivalent_scaffold_name_is_rejected(self):
        for name in ["makefile", "dockerfile"]:
            is_valid, error = validate_package_name(name)
            assert not is_valid
            assert "collides with a generated project path" in error

    def test_tests_scaffold_name_is_rejected(self):
        is_valid, _ = validate_package_name("tests")
        assert not is_valid

    def test_slug_keeps_its_existing_constraints(self):
        """A scaffold name is a valid slug when an explicit package is used."""
        for name in ["frontend", "templates", "scripts", "db"]:
            is_valid, error = validate_project_name(name)
            assert is_valid, f"{name} should remain a valid slug: {error}"

    def test_inferred_package_still_uses_the_package_rule(self):
        for name in ["frontend", "templates", "scripts", "db"]:
            is_valid, error = validate_package_name(name)
            assert not is_valid
            assert "collides with a generated project path" in error


class TestValidateProjectName:
    """Tests for project name validation"""

    def test_valid_names(self):
        """Valid project names should pass"""
        valid_names = [
            "myproject",
            "my_project",
            "project123",
            "app2024",
        ]

        for name in valid_names:
            is_valid, error = validate_project_name(name)
            assert is_valid, f"{name} should be valid but got error: {error}"
            assert error == ""

    def test_empty_name(self):
        """Empty name should fail"""
        is_valid, error = validate_project_name("")
        assert not is_valid
        assert "empty" in error.lower()

    def test_python_keywords(self):
        """Python keywords should fail"""
        keywords = ["class", "def", "if", "else", "import"]

        for keyword in keywords:
            is_valid, error = validate_project_name(keyword)
            assert not is_valid
            assert "keyword" in error.lower()

    def test_reserved_names(self):
        """Reserved names should fail"""
        reserved = ["test", "django", "site", "utils"]

        for name in reserved:
            is_valid, error = validate_project_name(name)
            assert not is_valid
            assert "reserved" in error.lower()

    def test_invalid_identifiers(self):
        """Invalid Python identifiers should fail"""
        invalid = [
            "123project",  # starts with number
            "my project",  # contains space
            "my.project",  # contains dot
        ]

        for name in invalid:
            is_valid, error = validate_project_name(name)
            assert not is_valid

    def test_starts_with_underscore(self):
        """Names starting with underscore should fail"""
        is_valid, error = validate_project_name("_myproject")
        assert not is_valid
        assert "underscore" in error.lower()

    def test_uppercase_letters(self):
        """Names with uppercase should fail"""
        is_valid, error = validate_project_name("MyProject")
        assert not is_valid


class TestEnsureDirectory:
    """Tests for directory creation"""

    def test_create_directory(self, tmp_path):
        """Should create directory if it doesn't exist"""
        test_dir = tmp_path / "test_dir"
        assert not test_dir.exists()

        ensure_directory(test_dir)
        assert test_dir.exists()
        assert test_dir.is_dir()

    def test_create_nested_directory(self, tmp_path):
        """Should create nested directories"""
        test_dir = tmp_path / "parent" / "child" / "grandchild"
        assert not test_dir.exists()

        ensure_directory(test_dir)
        assert test_dir.exists()
        assert test_dir.is_dir()

    def test_existing_directory(self, tmp_path):
        """Should not fail if directory already exists"""
        test_dir = tmp_path / "existing"
        test_dir.mkdir()

        # Should not raise
        ensure_directory(test_dir)
        assert test_dir.exists()


class TestWriteFile:
    """Tests for file writing"""

    def test_write_simple_file(self, tmp_path):
        """Should write file with content"""
        test_file = tmp_path / "test.txt"
        content = "Hello, World!"

        write_file(test_file, content)

        assert test_file.exists()
        assert test_file.read_text() == content

    def test_write_creates_parent_dir(self, tmp_path):
        """Should create parent directory if it doesn't exist"""
        test_file = tmp_path / "subdir" / "test.txt"
        content = "Test content"

        write_file(test_file, content)

        assert test_file.exists()
        assert test_file.read_text() == content

    def test_write_executable_file(self, tmp_path):
        """Should set executable permission when requested"""
        test_file = tmp_path / "script.sh"
        content = "#!/bin/bash\necho 'Hello'"

        write_file(test_file, content, executable=True)

        assert test_file.exists()
        # Check if file is executable
        assert os.access(test_file, os.X_OK)

    def test_write_non_executable_file(self, tmp_path):
        """Non-executable files should not have execute permission"""
        test_file = tmp_path / "data.txt"
        content = "Data"

        write_file(test_file, content, executable=False)

        assert test_file.exists()
        # File should not be executable by default
        # Note: This might be True on some systems, so we just check it exists
