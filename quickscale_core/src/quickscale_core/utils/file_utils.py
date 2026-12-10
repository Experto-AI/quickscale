"""File utilities for project generation"""

import keyword
import re
import sys
from pathlib import Path

# Reserved Django/Python project names that should not be used
RESERVED_NAMES = {
    # Python standard library
    "test",
    "tests",
    # Django core
    "django",
    "site",
    # Common package names that would conflict
    "utils",
    "common",
    "core",
}

# Import roots of the generated project's declared runtime and development
# dependencies (``generator/templates/pyproject.toml.j2``) and their installed
# transitive dependencies.  A package with one of these names shadows the
# dependency, Django subsystem or test runner the generated project imports.
# Standard-library names are checked separately from ``sys.stdlib_module_names``.
# ``test_file_utils`` recomputes this set from the installed metadata and fails
# when a declared dependency's import root is missing.
RESERVED_IMPORT_NAMES = frozenset(
    {
        "asgiref",
        "ast_serialize",
        "cfgv",
        "colorama",
        "coverage",
        "decouple",
        "distlib",
        "dj_database_url",
        "django_htmx",
        "django_stubs_ext",
        "django_vite",
        "factory",
        "faker",
        "filelock",
        "gunicorn",
        "identify",
        "iniconfig",
        "jinja2",
        "librt",
        "markupsafe",
        "mypy",
        "mypy_django_plugin",
        "mypy_extensions",
        "mypyc",
        "nodeenv",
        "packaging",
        "pathspec",
        "platformdirs",
        "pluggy",
        "pre_commit",
        "psycopg2",
        "py",
        "pygments",
        "pytest",
        "pytest_cov",
        "pytest_django",
        "python_discovery",
        "quickscale_core",
        "quickscale_ui",
        "redis",
        "ruff",
        "sqlparse",
        "typing_extensions",
        "virtualenv",
        "whitenoise",
        "yaml",
    }
)


def validate_package_name(
    name: str,
    *,
    template_root: Path | None = None,
    theme: str = "showcase_react",
) -> tuple[bool, str]:
    """Validate a generated project's Python package name.

    One rule serves ``quickscale plan``, ``quickscale.yml`` validation and
    direct generation.  The package must be a lowercase Python identifier that
    neither shadows a standard-library or generated-project import nor claims a
    top-level destination the generator scaffold emits (``tests``, for
    example, collides on ``tests/__init__.py``).  Scaffold destinations are
    derived from the authoritative emission map, so a template that adds,
    renames or removes a root output updates this rule without a second list.

    ``template_root`` and ``theme`` let direct generation judge the template
    tree it will actually render instead of the installed scaffold.

    Returns tuple of (is_valid, error_message).
    """
    if not name:
        return False, "Package name cannot be empty"

    if not name.isidentifier():
        return False, "Package name must be a valid Python identifier"

    if keyword.iskeyword(name):
        return False, f"'{name}' is a Python keyword and cannot be used"

    if not re.match(r"^[a-z][a-z0-9_]*$", name):
        return (
            False,
            "Package name must start with a lowercase letter and use only "
            "lowercase letters, numbers, and underscores",
        )

    if (
        name in RESERVED_NAMES
        or name in RESERVED_IMPORT_NAMES
        or name in sys.stdlib_module_names
        or name == "quickscale_modules"
        or name.startswith("quickscale_modules_")
    ):
        return False, f"'{name}' is a reserved package name"

    # Imported lazily: the schema validator imports this module, while the
    # emission mapper reads the manifest and template trees.
    from quickscale_core.generator.emission_mapping import (
        scaffold_owned_top_level_names,
    )

    scaffold_names = scaffold_owned_top_level_names(template_root, theme)
    if name in scaffold_names or name.casefold() in {
        scaffold_name.casefold() for scaffold_name in scaffold_names
    }:
        return (
            False,
            f"'{name}' collides with a generated project path of the same name",
        )

    return True, ""


def validate_project_name(name: str) -> tuple[bool, str]:
    """
    Validate that project name is a valid project name (hyphens allowed)

    Returns tuple of (is_valid, error_message)
    """
    if not name:
        return False, "Project name cannot be empty"

    # Convert hyphens to underscores for Python identifier check
    package_name = name.replace("-", "_")

    if not package_name.isidentifier():
        return False, f"'{name}' cannot be converted to a valid Python identifier"

    if keyword.iskeyword(package_name):
        return False, f"'{package_name}' is a Python keyword and cannot be used"

    if package_name.lower() in RESERVED_NAMES:
        return False, f"'{name}' results in reserved name '{package_name}'"

    if name.startswith("_") or name.startswith("-"):
        return False, "Project name cannot start with underscore or hyphen"

    # Check for common problematic patterns
    # Allow hyphens in the regex
    if not re.match(r"^[a-z][a-z0-9_-]*$", name):
        return (
            False,
            "Project name must start with lowercase letter and contain only "
            "lowercase letters, numbers, underscores, and hyphens",
        )

    return True, ""


def ensure_directory(path: Path) -> None:
    """Create directory if it doesn't exist"""
    path.mkdir(parents=True, exist_ok=True)


def write_file(path: Path, content: str, executable: bool = False) -> None:
    """Write content to file with optional executable permission"""
    # Ensure parent directory exists
    ensure_directory(path.parent)

    # Write file
    path.write_text(content)

    # Set executable permission if requested
    if executable:
        current_mode = path.stat().st_mode
        path.chmod(current_mode | 0o111)  # Add execute permission for all
