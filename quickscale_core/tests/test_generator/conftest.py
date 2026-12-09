"""Shared fixtures for the generator template tests."""

from pathlib import Path
import pytest
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from quickscale_core.generator.runtime_database import runtime_db_template_context
from quickscale_core.generator.serving_strip_env import (
    serving_strip_env_template_context,
)
from quickscale_core.generator.runtime_pins import (
    DJANGO_CI_MATRIX_VERSION,
    DJANGO_CONSTRAINT,
    POSTGRES_DOCKER_TAG,
    POSTGRES_PATCH_VERSION,
    POSTGRES_VERSION,
    PYTHON_CONSTRAINT,
    PYTHON_DOCKER_TAG,
    PYTHON_PATCH_VERSION,
    PYTHON_VERSION,
    QS_CORE_PIN,
    QS_UI_PIN,
)
from quickscale_core.runtime._env_retirement import LOCAL_SETTINGS_FILENAMES

from ._template_test_support import _module_block_context


@pytest.fixture
def template_dir() -> Path:
    """Locate and return the templates directory path."""
    import quickscale_core

    core_dir = Path(quickscale_core.__file__).resolve().parent
    templates_dir = core_dir / "generator" / "templates"
    assert templates_dir.exists(), f"Templates directory not found: {templates_dir}"
    return templates_dir


@pytest.fixture
def jinja_env(template_dir: Path) -> Environment:
    """Create a Jinja2 environment that mirrors the generator's strict contract.

    Made the generator fail closed on undefined context keys, so the test
    double renders under the same ``StrictUndefined`` contract instead of
    silently substituting empty text.
    """
    return Environment(
        loader=FileSystemLoader(str(template_dir)),
        undefined=StrictUndefined,
    )


@pytest.fixture
def test_context() -> dict[str, object]:
    """Provide sample context data for template rendering tests.

    Includes generated-project runtime pins imported from the
    ``runtime_pins`` module to keep tests aligned with the single
    source of truth.
    """
    return {
        "project_name": "testproject",
        "package_name": "testproject",
        "theme": "showcase_react",
        "python_version": PYTHON_VERSION,
        "python_patch_version": PYTHON_PATCH_VERSION,
        "python_constraint": PYTHON_CONSTRAINT,
        "python_docker_tag": PYTHON_DOCKER_TAG,
        "django_constraint": DJANGO_CONSTRAINT,
        "django_ci_version": DJANGO_CI_MATRIX_VERSION,
        "postgres_version": POSTGRES_VERSION,
        "postgres_patch_version": POSTGRES_PATCH_VERSION,
        "postgres_docker_tag": POSTGRES_DOCKER_TAG,
        "quickscale_core_pin": QS_CORE_PIN,
        "quickscale_ui_pin": QS_UI_PIN,
        "local_settings_filenames": LOCAL_SETTINGS_FILENAMES,
        **runtime_db_template_context("testproject"),
        **serving_strip_env_template_context(),
        "selected_modules": None,
        **_module_block_context(None),
    }


@pytest.fixture(scope="module")
def repo_root() -> Path:
    """Return the repository root by navigating up from quickscale_core."""
    import quickscale_core

    core_init = Path(quickscale_core.__file__).resolve()
    # quickscale_core/src/quickscale_core/__init__.py -> parents[3] = repo root
    return core_init.parents[3]
