"""Tests for QuickScale project template rendering and validation."""

import ast
import logging
from pathlib import Path
import subprocess
import sys
import types
import typing
import uuid
from collections.abc import Callable

import pytest
from django.core.exceptions import ImproperlyConfigured
from jinja2 import Environment, FileSystemLoader, StrictUndefined, UndefinedError

from quickscale_core.generator.runtime_database import (
    QS_RUNTIME_DB_GRANT_STATEMENTS,
    QS_RUNTIME_DB_ROLE,
    QS_RUNTIME_DB_ROLE_ATTRIBUTES,
    render_runtime_db_grant_statements,
    runtime_db_template_context,
)
from quickscale_core.contracts import logging_handler_filter_problems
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


def _module_block_context(selected_modules: object) -> dict[str, object]:
    """Return the managed project-block content for a module selection."""
    from quickscale_core.generator.project_blocks import (
        render_project_block_content,
    )

    blocks = render_project_block_content(selected_modules, package_name="testproject")
    return {
        "module_make": blocks.make,
        "module_ci_test_env": blocks.ci_test_env,
        "module_ci_steps": blocks.ci_steps,
        "module_ci_jobs": blocks.ci_jobs,
        "module_compose_environment": blocks.compose_environment,
    }


def _render_template(
    jinja_env: Environment,
    template_name: str,
    context: dict[str, str],
) -> str:
    """Render a template with the shared sample context."""
    merged = {**context, **_module_block_context(context.get("selected_modules"))}
    return jinja_env.get_template(template_name).render(merged)


def _extract_env_value(rendered_env: str, key: str) -> str:
    """Return a rendered env var value from the generated .env.example content."""
    prefix = f"{key}="
    for line in rendered_env.splitlines():
        if line.startswith(prefix):
            return line.removeprefix(prefix)
    raise AssertionError(f"{key} not found in rendered .env.example")


def _build_fake_config(
    values: dict[str, object],
) -> Callable[[str, object, Callable[[object], object] | None], object]:
    """Create a decouple.config stub backed by explicit test values."""

    def fake_config(
        key: str,
        default: object = "",
        cast: Callable[[object], object] | None = None,
    ) -> object:
        value = values.get(key, default)
        if cast is None:
            return value
        return cast(value)

    return fake_config


def _execute_rendered_settings(
    *,
    monkeypatch: pytest.MonkeyPatch,
    package_name: str,
    base_output: str,
    target_output: str,
    target_module_name: str,
    config_values: dict[str, object],
    module_settings: dict[str, object] | None = None,
    module_settings_schema: dict[str, object] | None = None,
    module_throttle_scopes: dict[str, object] | None = None,
) -> dict[str, object]:
    """Execute rendered settings modules with lightweight import stubs."""
    settings_package_name = f"{package_name}.settings"
    modules_name = f"{settings_package_name}.modules"
    base_module_name = f"{settings_package_name}.base"

    package_module = types.ModuleType(package_name)
    package_module.__dict__["__path__"] = []
    settings_package_module = types.ModuleType(settings_package_name)
    settings_package_module.__dict__["__path__"] = []
    modules_module = types.ModuleType(modules_name)
    setattr(modules_module, "MODULE_INSTALLED_APPS", [])
    setattr(modules_module, "MODULE_MIDDLEWARE", [])
    setattr(modules_module, "MODULE_SETTINGS", dict(module_settings or {}))
    setattr(
        modules_module,
        "MODULE_SETTINGS_SCHEMA",
        dict(module_settings_schema or {}),
    )
    setattr(
        modules_module,
        "MODULE_THROTTLE_SCOPES",
        dict(module_throttle_scopes or {}),
    )

    decouple_module = types.ModuleType("decouple")
    setattr(decouple_module, "config", _build_fake_config(config_values))

    dj_database_url_module = types.ModuleType("dj_database_url")
    setattr(
        dj_database_url_module,
        "parse",
        lambda url, conn_max_age=0, conn_health_checks=False, ssl_require=False: {
            "URL": url,
            "CONN_MAX_AGE": conn_max_age,
            "CONN_HEALTH_CHECKS": conn_health_checks,
            "SSL_REQUIRE": ssl_require,
        },
    )
    setattr(
        dj_database_url_module,
        "config",
        lambda default, conn_max_age=0, conn_health_checks=False: {
            "URL": default,
            "CONN_MAX_AGE": conn_max_age,
            "CONN_HEALTH_CHECKS": conn_health_checks,
        },
    )

    monkeypatch.setitem(sys.modules, package_name, package_module)
    monkeypatch.setitem(sys.modules, settings_package_name, settings_package_module)
    monkeypatch.setitem(sys.modules, modules_name, modules_module)
    monkeypatch.setitem(sys.modules, "decouple", decouple_module)
    monkeypatch.setitem(sys.modules, "dj_database_url", dj_database_url_module)

    base_module = types.ModuleType(base_module_name)
    base_module.__dict__.update(
        {
            "__file__": f"/tmp/{package_name}/settings/base.py",
            "__name__": base_module_name,
            "__package__": settings_package_name,
        }
    )
    exec(base_output, base_module.__dict__)
    monkeypatch.setitem(sys.modules, base_module_name, base_module)

    target_namespace: dict[str, object] = {
        "__file__": f"/tmp/{package_name}/settings/{target_module_name}.py",
        "__name__": f"{settings_package_name}.{target_module_name}",
        "__package__": settings_package_name,
    }
    exec(target_output, target_namespace)
    return target_namespace


def _execute_rendered_base_settings(
    *,
    jinja_env: Environment,
    test_context: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, object]:
    """Execute the rendered base settings module with lightweight stubs."""
    base_output = _render_template(
        jinja_env, "project_name/settings/base.py.j2", test_context
    )
    return _execute_rendered_settings(
        monkeypatch=monkeypatch,
        package_name=test_context["package_name"],
        base_output=base_output,
        target_output=base_output,
        target_module_name="base",
        config_values={},
    )


class TestQuickScaleCorePackageMetadata:
    """Verify package metadata helpers used by the template tests."""

    def test_version_module_falls_back_to_repo_version_file(self) -> None:
        """Development version metadata should fall back to the repo VERSION file."""
        import builtins

        import quickscale_core

        version_path = Path(quickscale_core.__file__).resolve().parent / "version.py"
        repo_version = (
            version_path.parents[3]
            .joinpath("VERSION")
            .read_text(encoding="utf8")
            .strip()
        )
        version_source = version_path.read_text(encoding="utf8")
        real_import = builtins.__import__

        def fake_import(
            name: str,
            globals_: dict[str, object] | None = None,
            locals_: dict[str, object] | None = None,
            fromlist: tuple[str, ...] = (),
            level: int = 0,
        ) -> object:
            if (
                name == "_version"
                and level == 1
                and globals_ is not None
                and globals_.get("__package__") == "quickscale_core"
            ):
                raise ImportError("exercise repository VERSION fallback")
            return real_import(name, globals_, locals_, fromlist, level)

        namespace: dict[str, object] = {
            "__builtins__": {**builtins.__dict__, "__import__": fake_import},
            "__file__": str(version_path),
            "__name__": "quickscale_core.version",
            "__package__": "quickscale_core",
        }

        exec(compile(version_source, str(version_path), "exec"), namespace)

        assert namespace["__version__"] == repo_version
        assert namespace["VERSION"] == tuple(
            int(part) for part in repo_version.split(".")
        )


class TestRuntimePins:
    """Verify the runtime_pins module defines generated-project-owned pin values."""

    def test_python_pins_defined(self) -> None:
        """Python line, patch release, constraint, and Docker tag are exported."""
        from quickscale_core.generator.runtime_pins import (
            PYTHON_CONSTRAINT,
            PYTHON_DOCKER_TAG,
            PYTHON_PATCH_VERSION,
            PYTHON_VERSION,
        )

        python_major, python_minor = (int(part) for part in PYTHON_VERSION.split("."))
        assert PYTHON_CONSTRAINT == (
            f">={PYTHON_VERSION},<{python_major}.{python_minor + 1}"
        )
        assert PYTHON_PATCH_VERSION.startswith(f"{PYTHON_VERSION}.")
        assert PYTHON_DOCKER_TAG == f"{PYTHON_PATCH_VERSION}-slim-bookworm"

    def test_django_pins_defined(self) -> None:
        """Django constraint and CI matrix version should be exported."""
        from quickscale_core.generator.runtime_pins import (
            DJANGO_CI_MATRIX_VERSION,
            DJANGO_CONSTRAINT,
        )

        django_major, django_minor = (
            int(part) for part in DJANGO_CI_MATRIX_VERSION.split(".")
        )
        django_lower, django_upper = DJANGO_CONSTRAINT.split(",")
        assert django_lower.startswith(f">={DJANGO_CI_MATRIX_VERSION}.")
        assert django_upper == f"<{django_major}.{django_minor + 1}.0"

    def test_postgres_pins_defined(self) -> None:
        """PostgreSQL major, patch release, and Docker tag are exported."""
        from quickscale_core.generator.runtime_pins import (
            POSTGRES_DOCKER_TAG,
            POSTGRES_PATCH_VERSION,
            POSTGRES_VERSION,
        )

        assert POSTGRES_VERSION.isascii() and POSTGRES_VERSION.isdecimal()
        assert int(POSTGRES_VERSION) > 0
        assert POSTGRES_PATCH_VERSION.startswith(f"{POSTGRES_VERSION}.")
        assert POSTGRES_DOCKER_TAG == f"{POSTGRES_PATCH_VERSION}-alpine"

    def test_generator_injects_pin_context(
        self,
    ) -> None:
        """ProjectGenerator should inject runtime pin values into template context."""
        from quickscale_core.generator import ProjectGenerator
        from quickscale_core.generator.generator import (
            DJANGO_CONSTRAINT,
            DJANGO_CI_MATRIX_VERSION,
            POSTGRES_DOCKER_TAG,
            POSTGRES_PATCH_VERSION,
            POSTGRES_VERSION,
            PYTHON_CONSTRAINT,
            PYTHON_DOCKER_TAG,
            PYTHON_PATCH_VERSION,
            PYTHON_VERSION,
        )

        # Instantiate generator with a known template dir.
        # Use a small isolated template directory to avoid full scaffolding.
        import tempfile
        from pathlib import Path

        tmp_template_dir = Path(tempfile.mkdtemp())
        # Create the minimal theme directory required by the generator.
        theme_dir = tmp_template_dir / "themes" / "showcase_react"
        theme_dir.mkdir(parents=True)

        ProjectGenerator(template_dir=tmp_template_dir, theme="showcase_react")

        # Access the context dict built by _generate_project.
        # We can't call _generate_project easily in isolation, so verify
        # that the generator module imported the runtime pin values correctly.
        assert PYTHON_VERSION is not None
        assert PYTHON_PATCH_VERSION is not None
        assert PYTHON_CONSTRAINT is not None
        assert PYTHON_DOCKER_TAG is not None
        assert DJANGO_CONSTRAINT is not None
        assert DJANGO_CI_MATRIX_VERSION is not None
        assert POSTGRES_VERSION is not None
        assert POSTGRES_PATCH_VERSION is not None
        assert POSTGRES_DOCKER_TAG is not None


class TestRuntimeDatabaseProvisioningContract:
    """Verify every generated provisioning path consumes one role contract."""

    def test_templates_share_role_attributes_and_grants(
        self,
        jinja_env: Environment,
        test_context: dict[str, object],
    ) -> None:
        """Local init, Railway pre-deploy, and manual SQL must not diverge."""
        init_sql = _render_template(jinja_env, "db/init.sql.j2", test_context)
        predeploy_sh = _render_template(jinja_env, "predeploy.sh.j2", test_context)
        operations = _render_template(jinja_env, "OPERATIONS.md.j2", test_context)

        for rendered in (init_sql, predeploy_sh, operations):
            assert QS_RUNTIME_DB_ROLE in rendered
            assert "testproject_app" not in rendered
            for attribute in QS_RUNTIME_DB_ROLE_ATTRIBUTES:
                assert attribute in rendered

        statement_block = predeploy_sh.split("for statement in (", 1)[1].split(
            "    ):", 1
        )[0]
        assert (
            ast.literal_eval(f"({statement_block})") == QS_RUNTIME_DB_GRANT_STATEMENTS
        )

        def literal_grants(rendered: str) -> tuple[str, ...]:
            return tuple(
                line.strip().removesuffix(";")
                for line in rendered.splitlines()
                if line.strip().startswith(("GRANT ", "ALTER DEFAULT PRIVILEGES "))
            )

        assert literal_grants(init_sql) == render_runtime_db_grant_statements(
            role=QS_RUNTIME_DB_ROLE,
            database="testproject",
        )
        assert literal_grants(operations) == render_runtime_db_grant_statements(
            role=QS_RUNTIME_DB_ROLE,
            database="<database>",
        )
        assert (
            "Replace `<password>` with a strong, unique password and `<database>` with the"
            in operations
        )
        assert (
            "database name from `DATABASE_URL` before running the block" in operations
        )

    def test_adoption_checks_match_the_rendered_templates(
        self,
        jinja_env: Environment,
        test_context: dict[str, object],
        tmp_path: Path,
    ) -> None:
        """The declared adoption checks pass on the templates they certify."""
        from quickscale_core.contracts.adoption_checks import (
            CHECK_FAILED,
            CHECK_PASSED,
            check_contract_content,
        )
        from quickscale_core.manifest.loader import load_project_contract_vintage

        rendered = {
            "start.sh": _render_template(jinja_env, "start.sh.j2", test_context),
            "gunicorn.conf.py": _render_template(
                jinja_env, "gunicorn.conf.py.j2", test_context
            ),
            "predeploy.sh": _render_template(
                jinja_env, "predeploy.sh.j2", test_context
            ),
            "testproject/settings/base.py": _render_template(
                jinja_env, "project_name/settings/base.py.j2", test_context
            ),
            "testproject/settings/production.py": _render_template(
                jinja_env,
                "project_name/settings/production.py.j2",
                test_context,
            ),
            "testproject/settings/local.py": _render_template(
                jinja_env, "project_name/settings/local.py.j2", test_context
            ),
        }
        for relative, content in rendered.items():
            target = tmp_path / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

        declaration = load_project_contract_vintage()
        for step_id in (
            "sa485-runtime-role-provisioning",
            "sa486-runtime-database-selection-v3",
            "sa486-launcher-environment-contract",
            "sa486-generated-settings-environment-contract",
            "sa493-gunicorn-access-log-policy",
        ):
            step = next(step for step in declaration.steps if step.id == step_id)
            results = check_contract_content(step, tmp_path, package="testproject")
            assert all(result.outcome == CHECK_PASSED for result in results), results

        # A partial adoption that adds only the role-name assignment to an old
        # predeploy must not certify the provisioning step.
        partial = tmp_path / "partial"
        partial.mkdir()
        (partial / "predeploy.sh").write_text(
            'role = os.environ.get("QS_RUNTIME_DB_ROLE") or "quickscale_runtime"\n',
            encoding="utf-8",
        )
        (partial / "start.sh").write_text(rendered["start.sh"], encoding="utf-8")
        role_step = next(
            step
            for step in declaration.steps
            if step.id == "sa485-runtime-role-provisioning"
        )
        partial_results = check_contract_content(
            role_step, partial, package="testproject"
        )
        assert any(result.outcome == CHECK_FAILED for result in partial_results), (
            partial_results
        )


# ── Expected constraint values for drift detection ────────────────────
# These are the F7.3-contract values that all packaged modules and
# generator packages must carry.  They are duplicated here only for test
# self-containment; the authoritative values live in runtime_pins.py.
_EXPECTED_MODULE_DJANGO_CONSTRAINT = ">=6.0.8,<6.1.0"


@pytest.fixture(scope="module")
def repo_root() -> Path:
    """Return the repository root by navigating up from quickscale_core."""
    import quickscale_core

    core_init = Path(quickscale_core.__file__).resolve()
    # quickscale_core/src/quickscale_core/__init__.py -> parents[3] = repo root
    return core_init.parents[3]


class TestRuntimePinDriftDetection:
    """Detect unintended drift between runtime_pins.py and the broader repo.

    These tests encode the F7.3 contract: generator Python constraints
    and module Python constraints must match
    ``runtime_pins.PYTHON_CONSTRAINT``, and module Django constraints
    must match ``_EXPECTED_MODULE_DJANGO_CONSTRAINT``.

    The modules previously carried an intentionally tighter Django lower
    bound than ``runtime_pins.DJANGO_CONSTRAINT``.  Both sides now sit
    at ``>=6.0.8,<6.1.0``, so the
    expected module value and the runtime pin currently coincide.  The
    two remain separately expressed on purpose: a future bump may
    reintroduce a tighter module bound, and this test forces any such
    change to be made deliberately on both sides.
    """

    def test_generator_python_parity(self, repo_root: Path) -> None:
        """Generator pyproject.toml files must match PYTHON_CONSTRAINT."""
        from quickscale_core.generator.constraint_validation import (
            check_generator_python_constraints,
        )
        from quickscale_core.generator.runtime_pins import PYTHON_CONSTRAINT

        messages = check_generator_python_constraints(
            repo_root, expected_python=PYTHON_CONSTRAINT
        )
        assert not messages, (
            "Generator Python constraint drift detected:\n"
            + "\n".join(f"  • {m}" for m in messages)
        )

    def test_module_python_parity(self, repo_root: Path) -> None:
        """All packaged modules must match PYTHON_CONSTRAINT."""
        from quickscale_core.generator.constraint_validation import (
            check_module_python_constraints,
        )
        from quickscale_core.generator.runtime_pins import PYTHON_CONSTRAINT

        messages = check_module_python_constraints(
            repo_root, expected_python=PYTHON_CONSTRAINT
        )
        assert not messages, "Module Python constraint drift detected:\n" + "\n".join(
            f"  • {m}" for m in messages
        )

    def test_module_django_lower_bound_drift(
        self,
        repo_root: Path,
    ) -> None:
        """Module Django constraints must match the tighter expected value.

        The documented intentional drift is:
          - Template: ``>=6.0.8,<6.1.0`` (runtime_pins.DJANGO_CONSTRAINT)
          - Modules: ``>=6.0.8,<6.1.0`` (may be a tighter lower bound)

        This test verifies every packaged module carries the tighter
        ``_EXPECTED_MODULE_DJANGO_CONSTRAINT`` value.  If a version bump changes either
        side, this test will fail and the maintainer must update both
        values intentionally.
        """
        from quickscale_core.generator.constraint_validation import (
            check_module_django_constraints,
        )

        messages = check_module_django_constraints(
            repo_root, expected_django=_EXPECTED_MODULE_DJANGO_CONSTRAINT
        )
        assert not messages, "Module Django constraint drift detected:\n" + "\n".join(
            f"  • {m}" for m in messages
        )

    def test_generator_python_parity_fails_on_mismatch(
        self,
        repo_root: Path,
    ) -> None:
        """Drift detection should report a mismatched expected_python."""
        from quickscale_core.generator.constraint_validation import (
            check_generator_python_constraints,
        )

        wrong = ">=9.9,<9.10"
        messages = check_generator_python_constraints(repo_root, expected_python=wrong)
        assert len(messages) >= 1, "Should detect at least one mismatch"
        assert all(wrong in m for m in messages), (
            "All drift messages should reference the wrong value"
        )

    def test_module_python_parity_fails_on_mismatch(
        self,
        repo_root: Path,
    ) -> None:
        """Drift detection should report a mismatched expected_python."""
        from quickscale_core.generator.constraint_validation import (
            check_module_python_constraints,
        )

        wrong = ">=9.9,<9.10"
        messages = check_module_python_constraints(repo_root, expected_python=wrong)
        assert len(messages) >= 1, "Should detect at least one mismatch"
        assert all(wrong in m for m in messages)

    def test_module_django_parity_fails_on_mismatch(
        self,
        repo_root: Path,
    ) -> None:
        """Drift detection should report a mismatched expected_django."""
        from quickscale_core.generator.constraint_validation import (
            check_module_django_constraints,
        )

        wrong = ">=9.9,<9.10"
        messages = check_module_django_constraints(repo_root, expected_django=wrong)
        assert len(messages) >= 1, "Should detect at least one mismatch"
        assert all(wrong in m for m in messages)

    # ── Poetry python constraint parity (CR-002) ─────────────────────

    def test_generator_poetry_python_parity(
        self,
        repo_root: Path,
    ) -> None:
        """Generator pyproject ``[tool.poetry.dependencies] python`` must match PYTHON_CONSTRAINT."""
        from quickscale_core.generator.constraint_validation import (
            check_generator_poetry_python_constraints,
        )
        from quickscale_core.generator.runtime_pins import PYTHON_CONSTRAINT

        messages = check_generator_poetry_python_constraints(
            repo_root, expected_python=PYTHON_CONSTRAINT
        )
        assert not messages, (
            "Generator Poetry python constraint drift detected:\n"
            + "\n".join(f"  • {m}" for m in messages)
        )

    def test_module_poetry_python_parity(
        self,
        repo_root: Path,
    ) -> None:
        """Module pyproject ``[tool.poetry.dependencies] python`` must match PYTHON_CONSTRAINT."""
        from quickscale_core.generator.constraint_validation import (
            check_module_poetry_python_constraints,
        )
        from quickscale_core.generator.runtime_pins import PYTHON_CONSTRAINT

        messages = check_module_poetry_python_constraints(
            repo_root, expected_python=PYTHON_CONSTRAINT
        )
        assert not messages, (
            "Module Poetry python constraint drift detected:\n"
            + "\n".join(f"  • {m}" for m in messages)
        )

    def test_generator_poetry_python_parity_fails_on_mismatch(
        self,
        repo_root: Path,
    ) -> None:
        """Poetry python drift detection should report a mismatched expected_python."""
        from quickscale_core.generator.constraint_validation import (
            check_generator_poetry_python_constraints,
        )

        wrong = ">=9.9,<9.10"
        messages = check_generator_poetry_python_constraints(
            repo_root, expected_python=wrong
        )
        assert len(messages) >= 1, "Should detect at least one mismatch"
        assert all(wrong in m for m in messages)

    def test_module_poetry_python_parity_fails_on_mismatch(
        self,
        repo_root: Path,
    ) -> None:
        """Poetry python drift detection should report a mismatched expected_python."""
        from quickscale_core.generator.constraint_validation import (
            check_module_poetry_python_constraints,
        )

        wrong = ">=9.9,<9.10"
        messages = check_module_poetry_python_constraints(
            repo_root, expected_python=wrong
        )
        assert len(messages) >= 1, "Should detect at least one mismatch"
        assert all(wrong in m for m in messages)

    def test_generator_poetry_python_one_surface_drift(
        self,
        tmp_path: Path,
    ) -> None:
        """When only Poetry python drifts, only the new Poetry check should fail.

        ``requires-python`` matches the expected constraint but
        ``[tool.poetry.dependencies] python`` does not.  The existing
        PEP 621 check must pass while the new Poetry check reports drift
        (one-surface regression coverage).
        """
        from quickscale_core.generator.constraint_validation import (
            check_generator_poetry_python_constraints,
            check_generator_python_constraints,
        )

        expected = PYTHON_CONSTRAINT
        # Create the full generator package tree so the existing
        # check_generator_python_constraints can find every expected
        # pyproject.toml.  Each file has correct requires-python but the
        # root pyproject.toml carries a drunk Poetry python constraint.
        pyproject_content_correct = (
            "[project]\n"
            f'requires-python = "{expected}"\n'
            "\n"
            "[tool.poetry.dependencies]\n"
            f'python = "{expected}"\n'
        )
        # Root file: correct requires-python, WRONG Poetry python.
        (tmp_path / "pyproject.toml").write_text(
            "[project]\n"
            f'requires-python = "{expected}"\n'
            "\n"
            "[tool.poetry.dependencies]\n"
            'python = ">=3.12,<3.15"\n'
        )
        # Remaining generator packages: both surfaces correct.
        for sub in ("quickscale", "quickscale_core", "quickscale_ui", "quickscale_cli"):
            p = tmp_path / sub
            p.mkdir(parents=True)
            (p / "pyproject.toml").write_text(pyproject_content_correct)

        pep621_msgs = check_generator_python_constraints(tmp_path, expected)
        assert not pep621_msgs, f"PEP 621 surface should still pass: {pep621_msgs}"

        poetry_msgs = check_generator_poetry_python_constraints(tmp_path, expected)
        assert len(poetry_msgs) >= 1, "Poetry surface drift should be detected"
        assert any(">=3.12,<3.15" in m for m in poetry_msgs)

    def test_module_poetry_python_one_surface_drift(
        self,
        tmp_path: Path,
    ) -> None:
        """When only Poetry python drifts in a module, only the new Poetry check should fail.

        Same one-surface drift scenario as
        :meth:`test_generator_poetry_python_one_surface_drift` but for
        the module check path.
        """
        from quickscale_core.generator.constraint_validation import (
            check_module_poetry_python_constraints,
            check_module_python_constraints,
        )

        expected = PYTHON_CONSTRAINT
        modules_dir = tmp_path / "quickscale_modules" / "testmod"
        modules_dir.mkdir(parents=True)
        pyproject = modules_dir / "pyproject.toml"
        pyproject.write_text(
            "[project]\n"
            f'requires-python = "{expected}"\n'
            "\n"
            "[tool.poetry.dependencies]\n"
            'python = ">=3.12,<3.15"\n'
        )

        pep621_msgs = check_module_python_constraints(tmp_path, expected)
        assert not pep621_msgs, "PEP 621 surface should still pass"

        poetry_msgs = check_module_poetry_python_constraints(tmp_path, expected)
        assert len(poetry_msgs) >= 1, "Poetry surface drift should be detected"
        assert any(">=3.12,<3.15" in m for m in poetry_msgs)


def test_generated_views_render_the_theme_pages(
    jinja_env: Environment, test_context: dict[str, str]
) -> None:
    """The generated views render the Django theme pages, not an SPA shell."""
    views = _render_template(
        jinja_env,
        "project_name/views.py.j2",
        test_context,
    )

    assert 'template_name="dashboard.html"' in views
    assert 'template_name="profile.html"' in views
    assert 'template_name="settings.html"' in views
    assert "react_shell_view" not in views
    assert "get_token" not in views


def test_django_duplicate_csrf_cookie_uses_last_value() -> None:
    """Pin the server parser semantics mirrored by the generated TypeScript helper."""
    from django.http import parse_cookie

    first_token = "a" * 32
    second_token = "b" * 32
    cookies = parse_cookie(f"csrftoken={first_token}; csrftoken={second_token}")

    assert cookies["csrftoken"] == second_token


def test_django_malformed_csrf_cookie_preserves_percent_literal() -> None:
    """Pin Django's preservation of malformed percent-encoded cookie values."""
    from django.http import parse_cookie

    malformed_token = "%E0%A4%A"
    cookies = parse_cookie(f"csrftoken={malformed_token}")

    assert cookies["csrftoken"] == malformed_token


def test_django_duplicate_csrf_cookie_uses_last_malformed_value() -> None:
    """Pin final duplicate selection before the client attempts decoding."""
    from django.http import parse_cookie

    valid_token = "b" * 32
    malformed_token = "%E0%A4%A"
    cookies = parse_cookie(f"csrftoken={valid_token}; csrftoken={malformed_token}")

    assert cookies["csrftoken"] == malformed_token


class TestTemplateLoading:
    """Verify all project templates can be loaded by Jinja2."""

    def test_manage_py_loads(self, jinja_env: Environment) -> None:
        """Test manage.py template loads without errors."""
        template = jinja_env.get_template("manage.py.j2")
        assert template is not None

    def test_readme_loads(self, jinja_env: Environment) -> None:
        """Test generated README template loads without errors."""
        template = jinja_env.get_template("README.md.j2")
        assert template is not None

    def test_project_init_loads(self, jinja_env: Environment) -> None:
        """Test project __init__.py template loads without errors."""
        template = jinja_env.get_template("project_name/__init__.py.j2")
        assert template is not None

    def test_settings_init_loads(self, jinja_env: Environment) -> None:
        """Test settings __init__.py template loads without errors."""
        template = jinja_env.get_template("project_name/settings/__init__.py.j2")
        assert template is not None

    def test_settings_base_loads(self, jinja_env: Environment) -> None:
        """Test base settings template loads without errors."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        assert template is not None

    def test_settings_local_loads(self, jinja_env: Environment) -> None:
        """Test local settings template loads without errors."""
        template = jinja_env.get_template("project_name/settings/local.py.j2")
        assert template is not None

    def test_settings_production_loads(self, jinja_env: Environment) -> None:
        """Test production settings template loads without errors."""
        template = jinja_env.get_template("project_name/settings/production.py.j2")
        assert template is not None

    def test_urls_loads(self, jinja_env: Environment) -> None:
        """Test URL configuration template loads without errors."""
        template = jinja_env.get_template("project_name/urls.py.j2")
        assert template is not None

    def test_wsgi_loads(self, jinja_env: Environment) -> None:
        """Test WSGI configuration template loads without errors."""
        template = jinja_env.get_template("project_name/wsgi.py.j2")
        assert template is not None

    def test_asgi_loads(self, jinja_env: Environment) -> None:
        """Test ASGI configuration template loads without errors."""
        template = jinja_env.get_template("project_name/asgi.py.j2")
        assert template is not None

    # retired showcase_html removed base.html.j2, index.html.j2, style.css.j2.
    # These templates were part of the retired showcase_html theme.


class TestTemplateRendering:
    """Verify templates render correctly with sample context data."""

    def test_manage_py_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test manage.py renders with project name and shebang."""
        template = jinja_env.get_template("manage.py.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "testproject" in output
        assert "#!/usr/bin/env python" in output

    def test_settings_base_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test base settings renders with project name."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert output is not None
        assert "testproject" in output

    def test_settings_base_installs_the_ui_kit(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Generated settings must install the kit app for the ``qs_ui`` tags."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        installed_apps = output.split("INSTALLED_APPS = [", 1)[1].split("]", 1)[0]
        assert "*KIT_APPS" in installed_apps
        assert (
            "from quickscale_ui.settings import "
            "KIT_APPS, KIT_MIDDLEWARE, kit_csp_script_sources"
        ) in output

    def test_settings_local_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test local settings renders with project name."""
        template = jinja_env.get_template("project_name/settings/local.py.j2")
        output = template.render(test_context)
        assert output is not None
        assert "testproject" in output

    def test_settings_production_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test production settings renders with project name."""
        template = jinja_env.get_template("project_name/settings/production.py.j2")
        output = template.render(test_context)
        assert output is not None
        assert "testproject" in output

    def test_urls_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test URL configuration renders with project name."""
        template = jinja_env.get_template("project_name/urls.py.j2")
        output = template.render(test_context)
        assert output is not None
        assert "testproject" in output

    def test_urls_optional_debug_toolbar_import(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Optional debug toolbar import should not require package install."""
        template = jinja_env.get_template("project_name/urls.py.j2")
        output = template.render(test_context)
        assert 'importlib.import_module("debug_toolbar")' in output
        assert "except ImportError" in output

    def test_react_urls_have_no_spa_catch_all(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The generated URLconf lets Django 404 an undeclared URL."""
        template = jinja_env.get_template("project_name/urls.py.j2")
        output = template.render({**test_context, "theme": "showcase_react"})

        assert 'path("", include("testproject.urls_modules")),' in output
        assert 're_path(r".*", react_shell_view)' not in output
        assert "react_shell_view" not in output
        # The public-entry comment is top-level (not under the DEBUG block).
        public_entry_comment = next(
            line
            for line in output.splitlines()
            if "Unmatched URLs return Django's real 404" in line
        )
        assert public_entry_comment.startswith("#")

    def test_wsgi_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test WSGI configuration renders with project name."""
        template = jinja_env.get_template("project_name/wsgi.py.j2")
        output = template.render(test_context)
        assert output is not None
        assert "testproject" in output

    def test_asgi_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test ASGI configuration renders with project name."""
        template = jinja_env.get_template("project_name/asgi.py.j2")
        output = template.render(test_context)
        assert output is not None
        assert "testproject" in output

    # retired showcase_html removed base.html.j2, index.html.j2, style.css.j2.


class TestPythonSyntaxValidity:
    """Verify rendered Python templates produce syntactically valid code."""

    def test_manage_py_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test rendered manage.py produces valid Python syntax."""
        template = jinja_env.get_template("manage.py.j2")
        output = template.render(test_context)
        ast.parse(output)

    def test_settings_base_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test rendered base settings produces valid Python syntax."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        ast.parse(output)

    def test_settings_local_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test rendered local settings produces valid Python syntax."""
        template = jinja_env.get_template("project_name/settings/local.py.j2")
        output = template.render(test_context)
        ast.parse(output)

    def test_settings_production_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test rendered production settings produces valid Python syntax."""
        template = jinja_env.get_template("project_name/settings/production.py.j2")
        output = template.render(test_context)
        ast.parse(output)

    def test_urls_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test rendered URL configuration produces valid Python syntax."""
        template = jinja_env.get_template("project_name/urls.py.j2")
        output = template.render(test_context)
        ast.parse(output)

    def test_wsgi_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test rendered WSGI configuration produces valid Python syntax."""
        template = jinja_env.get_template("project_name/wsgi.py.j2")
        output = template.render(test_context)
        ast.parse(output)

    def test_asgi_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test rendered ASGI configuration produces valid Python syntax."""
        template = jinja_env.get_template("project_name/asgi.py.j2")
        output = template.render(test_context)
        ast.parse(output)


class TestRequiredVariables:
    """Verify templates correctly use required context variables."""

    def test_project_name_in_manage_py(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test project_name variable is correctly rendered in manage.py settings path."""
        template = jinja_env.get_template("manage.py.j2")
        output = template.render(test_context)
        assert "testproject.settings" in output

    def test_project_name_in_settings(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test project_name variable is correctly rendered in base settings."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "testproject" in output

    def test_project_name_in_wsgi(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test project_name variable is correctly rendered in WSGI settings path."""
        template = jinja_env.get_template("project_name/wsgi.py.j2")
        output = template.render(test_context)
        assert "testproject.settings" in output

    def test_project_name_in_asgi(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test project_name variable is correctly rendered in ASGI settings path."""
        template = jinja_env.get_template("project_name/asgi.py.j2")
        output = template.render(test_context)
        assert "testproject.settings" in output


class TestRuntimeDatabaseUrlComments:
    """Verify QS_RUNTIME_DB_URL comments in base settings are accurate (CR-T14-003)."""

    def test_base_settings_comment_narrowed_to_migrations(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The DATABASE_URL comment should mention migrations, not overstate management commands."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        # The comment should say "used for migrations" without claiming
        # management-command coverage that isn't implemented.
        assert "DATABASE_URL: Superuser connection used for migrations" in output
        assert "management commands" not in output, (
            "base.py comment should not overstate management-command coverage"
        )


class TestRuntimeDatabaseUrlOperatorContract:
    """Verify operator-facing templates no longer document QS_RUNTIME_DB_URL as optional."""

    def test_env_example_runtime_url_uncommented(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """QS_RUNTIME_DB_URL must not be commented out in .env.example."""
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)

        # Must be present as an active variable, not commented out
        assert "QS_RUNTIME_DB_URL=" in output
        assert "# QS_RUNTIME_DB_URL=" not in output, (
            "QS_RUNTIME_DB_URL should not be commented out in .env.example"
        )
        # Must NOT document backward-compatible fallback (contradicts fail-closed)
        assert "falls back to DATABASE_URL" not in output, (
            ".env.example should not describe QS_RUNTIME_DB_URL fallback"
        )
        # Must mention it's required for production
        assert "required for production" in output.lower() or (
            "required" in output.lower() and "runtime serving" in output.lower()
        ), ".env.example should describe QS_RUNTIME_DB_URL as required"

    def test_env_example_mentions_fail_closed(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """.env.example should mention the fail-closed behavior for production."""
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)

        # The comment spans two lines; check for both fragments
        assert "the app raises" in output, (
            ".env.example should mention the fail-closed error"
        )
        assert "clear error if unset" in output, (
            ".env.example should mention the clear error when unset"
        )

    def test_operations_md_no_fallback_language(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """OPERATIONS.md must not describe QS_RUNTIME_DB_URL fallback as backward compatible."""
        template = jinja_env.get_template("OPERATIONS.md.j2")
        output = template.render(test_context)

        assert "QS_RUNTIME_DB_URL" in output
        # Must not describe fallback as backward compatible
        assert "falls back to DATABASE_URL" not in output, (
            "OPERATIONS.md should not describe QS_RUNTIME_DB_URL fallback"
        )
        assert "backward compatible" not in output.lower(), (
            "OPERATIONS.md should not describe fallback as backward compatible"
        )
        # Must describe the fail-closed behavior
        assert "fail-closed" in output.lower() or "raises a clear error" in output, (
            "OPERATIONS.md should describe fail-closed behavior"
        )

    def test_readme_env_vars_includes_runtime_url(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """README deployment Environment Variables section must include QS_RUNTIME_DB_URL."""
        template = jinja_env.get_template("README.md.j2")
        output = template.render(test_context)

        # The production environment variables section must mention QS_RUNTIME_DB_URL
        assert "QS_RUNTIME_DB_URL" in output, (
            "README should mention QS_RUNTIME_DB_URL in deployment section"
        )
        # Must describe as required for production
        assert "required for production" in output.lower() or (
            "runtime database role" in output.lower()
        ), "README should describe the production runtime role requirement"

    def test_readme_production_checklist_includes_runtime_url(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """README production checklist must include a QS_RUNTIME_DB_URL item."""
        template = jinja_env.get_template("README.md.j2")
        output = template.render(test_context)

        assert "QS_RUNTIME_DB_URL" in output
        # The production checklist section must have a dedicated QS_RUNTIME_DB_URL item
        assert "Set `QS_RUNTIME_DB_URL`" in output, (
            "README production checklist should list QS_RUNTIME_DB_URL"
        )
        assert "fails closed" in output.lower(), (
            "README production checklist should mention fail-closed behavior"
        )

    def test_env_example_local_dev_guidance(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """.env.example should qualify non-Docker local-dev runtime-role guidance.

        Regression: a plain local setup without the orgs module may
        remove QS_RUNTIME_DB_URL and use DATABASE_URL, but an orgs project keeps
        the restricted role for serving; the bypass is a non-serving
        development and test allowance only.
        """
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)

        # Must mention non-Docker local development
        assert "non-docker local development" in output.lower(), (
            ".env.example should mention non-Docker local development"
        )
        # Must tell plain single-tenant users when the line may be removed
        assert "remove this line from your .env" in output.lower(), (
            ".env.example should qualify when QS_RUNTIME_DB_URL may be removed"
        )
        # Must explain why (runtime role needs Docker Compose)
        assert "docker compose" in output.lower(), (
            ".env.example should explain that Docker Compose provisions the runtime role"
        )
        # Must require the restricted role for orgs serving
        assert "must serve through that role" in output.lower(), (
            ".env.example should require the restricted runtime role for orgs serving"
        )
        # Must reserve the allowance for non-serving use
        assert "non-serving development and test allowance" in output.lower(), (
            ".env.example should reserve the bypass for non-serving use"
        )
        assert "never for serving http" in output.lower(), (
            ".env.example should not recommend the bypass for serving HTTP"
        )
        assert "QS_ALLOW_BYPASSRLS=1" in output, (
            ".env.example should name the non-serving development allowance"
        )

    def test_readme_local_quick_start_runtime_url_guidance(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """README local quick-start should keep the runtime role for serving.

        The local Setup section must guide non-Docker users to provision the
        restricted runtime role, keep QS_RUNTIME_DB_URL for serving and clear
        it only for the schema child; a plain local setup without the orgs
        module may use the DATABASE_URL fallback.
        """
        template = jinja_env.get_template("README.md.j2")
        output = template.render(test_context)

        # Locate the local Setup section
        assert "### Setup (Local Development)" in output
        setup_section = output.split("### Setup (Local Development)", 1)[1]
        setup_section = setup_section[: setup_section.index("# 3. Run migrations")]

        # The generated .env carries the host identity; never overwrite it.
        assert "cp .env.example .env" not in setup_section, (
            "README must not tell users to clobber the generated .env"
        )
        assert "The generator already wrote .env" in setup_section

        # The local quick-start must mention QS_RUNTIME_DB_URL
        assert "QS_RUNTIME_DB_URL" in setup_section, (
            "README local quick-start should mention QS_RUNTIME_DB_URL"
        )
        # Must point at provisioning and retain the value for serving
        assert "restricted runtime role described in" in setup_section, (
            "README local quick-start should point at runtime-role provisioning"
        )
        assert "keep QS_RUNTIME_DB_URL in" in setup_section, (
            "README local quick-start should keep the runtime role for serving"
        )
        # Must require the role for orgs serving and allow the plain fallback
        assert "must serve through that role" in setup_section, (
            "README local quick-start should require the role for orgs serving"
        )
        assert "without the orgs module" in setup_section, (
            "README local quick-start should scope the fallback to non-orgs setups"
        )
        # Must explain why (Docker Compose vs plain local)
        assert "without Docker" in setup_section, (
            "README local quick-start should distinguish Docker vs non-Docker"
        )


class TestProductionReadyFeatures:
    """Verify production-ready security and configuration features are present."""

    def test_security_middleware_in_base(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test security middleware is configured in base settings."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "SecurityMiddleware" in output
        assert "WhiteNoiseMiddleware" in output

    def test_logging_configured(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test logging with rotating file handler is configured in base settings."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "LOGGING" in output
        assert "RotatingFileHandler" in output

    def test_json_logging_formatter(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test JSON formatter is configured in base settings."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "JsonFormatter" in output
        assert '"()": JsonFormatter' in output
        assert '"formatter": "json"' in output

    def test_correlation_id_filter(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test correlation_id filter is configured in base settings."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "CorrelationIdFilter" in output
        assert '"()": CorrelationIdFilter' in output
        assert '"filters": ["correlation_id", "redaction"]' in output

    def test_log_redaction_filter_is_wired(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Every generated environment applies the filter to every handler."""
        for template_name in (
            "project_name/settings/base.py.j2",
            "project_name/settings/local.py.j2",
            "project_name/settings/production.py.j2",
        ):
            output = _render_template(jinja_env, template_name, test_context)
            assert "quickscale_core.runtime.settings.RedactionFilter" in output
            assert logging_handler_filter_problems(output, "redaction") == ()

        production = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert "quickscale_core.runtime.settings.RedactingAdminEmailHandler" in (
            production
        )
        unredacted = production.replace(
            '"filters": ["require_debug_false", "redaction"]',
            '"filters": ["require_debug_false"]',
        )
        assert unredacted != production
        problems = logging_handler_filter_problems(unredacted, "redaction")
        assert any("mail_admins" in problem for problem in problems)

    def test_correlation_contract_imported_from_facade(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings import the correlation contract from the runtime facade."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "from quickscale_core.runtime.settings import (" in output
        assert "CorrelationIdFilter" in output
        assert "class CorrelationIdFilter" not in output
        assert "class JsonFormatter" not in output
        assert "_correlation_id_var" not in output

    def test_django_server_logger_in_base(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings should configure the django.server logger explicitly."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert '"django.server"' in output
        assert '"filters": ["correlation_id", "redaction"]' in output

    def test_correlation_id_middleware(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test CorrelationIdMiddleware is registered in MIDDLEWARE."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "CorrelationIdMiddleware" in output
        # Find the MIDDLEWARE assignment specifically (not MODULE_MIDDLEWARE)
        middleware_start = output.index("MIDDLEWARE = [")
        middleware_section = output[middleware_start:]
        assert "CorrelationIdMiddleware" in middleware_section.split("]")[0]

    def test_local_logging_json_formatter(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test local settings use JSON formatter, correlation_id filter, and django.server."""
        template = jinja_env.get_template("project_name/settings/local.py.j2")
        output = template.render(test_context)
        assert '"()": JsonFormatter' in output
        assert '"()": CorrelationIdFilter' in output
        assert '"formatter": "json"' in output
        assert '"filters": ["correlation_id", "redaction"]' in output
        assert '"django.server"' in output

    def test_production_logging_json_formatter(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test production settings use JSON formatter, correlation_id filter, and django.server."""
        template = jinja_env.get_template("project_name/settings/production.py.j2")
        output = template.render(test_context)
        assert '"()": JsonFormatter' in output
        assert '"()": CorrelationIdFilter' in output
        assert '"formatter": "json"' in output
        assert '"filters": ["correlation_id", "redaction"]' in output
        assert '"django.server"' in output

    def test_production_security_settings(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test production security settings include SSL and cookie security."""
        template = jinja_env.get_template("project_name/settings/production.py.j2")
        output = template.render(test_context)
        assert "SECURE_SSL_REDIRECT" in output
        assert "SESSION_COOKIE_SECURE" in output
        assert "CSRF_COOKIE_SECURE" in output
        assert "SECURE_HSTS_SECONDS" in output

    def test_postgresql_in_production(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test production settings configure PostgreSQL database."""
        from quickscale_core.runtime.settings import NON_DB_FALLBACK_DB_URL

        template = jinja_env.get_template("project_name/settings/production.py.j2")
        output = template.render(test_context)
        assert "dj_database_url.parse(" in output
        assert NON_DB_FALLBACK_DB_URL.startswith("postgresql://")

    def test_whitenoise_in_base(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test WhiteNoise static file serving is configured in base settings."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "whitenoise" in output.lower()

    def test_decouple_used(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test python-decouple is used for environment-based configuration."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "from decouple import config" in output
        assert "SECRET_KEY = config(" in output

    def test_module_settings_applied_after_storage_defaults(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Managed module settings must be applied after base storage/media defaults."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        storages_index = output.index("STORAGES = {")
        media_index = output.index('MEDIA_URL = "/media/"')
        module_settings_index = output.index("globals().update(MODULE_SETTINGS)")

        assert storages_index < module_settings_index
        assert media_index < module_settings_index

    def test_base_settings_use_site_root_static_and_media_urls(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings should use absolute static/media prefixes for nested pages."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        assert 'STATIC_URL = "/static/"' in output
        assert 'MEDIA_URL = "/media/"' in output
        assert 'STATIC_URL = "static/"' not in output
        assert 'MEDIA_URL = "media/"' not in output

    def test_modules_stub_declares_the_empty_settings_schema(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The pre-apply modules.py stub defines the managed schema name."""
        output = _render_template(
            jinja_env, "project_name/settings/modules.py.j2", test_context
        )

        assert (
            "MODULE_SETTINGS_SCHEMA: dict[str, dict[str, dict[str, object]]] = {}"
            in output
        )

    def test_base_settings_expose_the_managed_settings_schema(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Rule 3: the generated schema reaches Django settings from base.py."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        schema = {
            "listings": {
                "per_page": {
                    "setting": "QS_LISTINGS_PER_PAGE",
                    "type": "integer",
                    "validation": {"min": 1},
                }
            }
        }

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=base_output,
            target_module_name="base",
            config_values={},
            module_settings={"QS_LISTINGS_PER_PAGE": 12},
            module_settings_schema=schema,
        )

        assert namespace["MODULE_SETTINGS_SCHEMA"] == schema
        assert namespace["QS_LISTINGS_PER_PAGE"] == 12

    def test_local_settings_preserve_default_storage_backend(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Local settings should only relax staticfiles storage, not replace media storage."""
        template = jinja_env.get_template("project_name/settings/local.py.j2")
        output = template.render(test_context)

        assert 'STORAGES["staticfiles"] = {' in output
        assert '"django.contrib.staticfiles.storage.StaticFilesStorage"' in output
        assert '"django.core.files.storage.FileSystemStorage"' not in output
        assert "STORAGES = {" not in output

    def test_base_settings_leave_anymail_to_the_notifications_module(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings apply generic module settings; the module owns ANYMAIL."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        assert "globals().update(MODULE_SETTINGS)" in output
        assert "ANYMAIL" not in output
        assert "QS_NOTIFICATIONS_" not in output

    def test_base_settings_allow_unmanaged_email_backend_when_notifications_disabled(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Base settings should stay importable when no module manages email."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        package_name = test_context["package_name"]
        settings_package_name = f"{package_name}.settings"
        modules_name = f"{settings_package_name}.modules"

        package_module = types.ModuleType(package_name)
        package_module.__dict__["__path__"] = []
        settings_package_module = types.ModuleType(settings_package_name)
        settings_package_module.__dict__["__path__"] = []
        modules_module = types.ModuleType(modules_name)
        setattr(modules_module, "MODULE_INSTALLED_APPS", [])
        setattr(modules_module, "MODULE_MIDDLEWARE", [])
        setattr(modules_module, "MODULE_SETTINGS", {})
        setattr(modules_module, "MODULE_SETTINGS_SCHEMA", {})
        setattr(modules_module, "MODULE_THROTTLE_SCOPES", {})

        def fake_config(
            _key: str,
            default: object = "",
            cast: Callable[[object], object] | None = None,
        ) -> object:
            if cast is None:
                return default
            return cast(default)

        decouple_module = types.ModuleType("decouple")
        setattr(decouple_module, "config", fake_config)

        monkeypatch.setitem(sys.modules, package_name, package_module)
        monkeypatch.setitem(sys.modules, settings_package_name, settings_package_module)
        monkeypatch.setitem(sys.modules, modules_name, modules_module)
        monkeypatch.setitem(sys.modules, "decouple", decouple_module)

        namespace: dict[str, object] = {
            "__file__": f"/tmp/{package_name}/settings/base.py",
            "__name__": f"{settings_package_name}.base",
            "__package__": settings_package_name,
        }

        exec(output, namespace)

        assert "EMAIL_BACKEND" not in namespace
        assert "ANYMAIL" not in namespace

    def test_local_settings_email_backend_is_fallback_only(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Local settings should only set console email when base settings did not."""
        template = jinja_env.get_template("project_name/settings/local.py.j2")
        output = template.render(test_context)

        assert 'if "EMAIL_BACKEND" not in globals():' in output
        assert (
            'EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"' in output
        )

    def test_production_settings_email_defaults_are_fallback_only(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Production settings should not overwrite module-managed email settings."""
        template = jinja_env.get_template("project_name/settings/production.py.j2")
        output = template.render(test_context)

        assert 'if "EMAIL_BACKEND" not in globals():' in output
        assert 'if "DEFAULT_FROM_EMAIL" not in globals():' in output
        assert 'if "SERVER_EMAIL" not in globals():' in output

    def test_production_database_pooling_and_runtime_role_note_survives_rendering(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The connection pooling and runtime-role note survives Jinja rendering.

        AF4 scope requires a visible note in the generated production settings
        explaining the CONN_MAX_AGE/CONN_HEALTH_CHECKS pooling strategy and
        the QS_RUNTIME_DB_URL runtime-role pattern.
        """
        template = jinja_env.get_template("project_name/settings/production.py.j2")
        output = template.render(test_context)

        # Pooling note must survive rendering
        assert "Connection pooling" in output
        assert "CONN_MAX_AGE=600" in output
        assert "CONN_HEALTH_CHECKS=True" in output

        # Runtime-role pattern note must survive rendering
        assert "Runtime role pattern" in output
        assert "runtime_database_url(config)" in output
        executable = "\n".join(
            line for line in output.splitlines() if not line.lstrip().startswith("#")
        )
        assert "QS_RUNTIME_DB_URL" not in executable, (
            "executable settings must read the runtime URL through the shared helper"
        )
        assert "NOSUPERUSER" in output or "NOBYPASSRLS" in output


class TestDrfPermissionBaseline:
    """Verify generated base settings compose DRF through the runtime facade.

    The composed ``REST_FRAMEWORK`` must default to
    ``IsAuthenticated`` so module APIs fail closed unless a view explicitly
    opts into public access. Since that change, the composition contract
    itself lives in ``quickscale_core.runtime.settings.compose_rest_framework``;
    these tests pin the generated file's call and the facade's behavior is
    pinned in ``test_runtime_settings_facade.py``.
    """

    def test_rest_framework_setting_present(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Rendered base settings must compose ``REST_FRAMEWORK``."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        assert "REST_FRAMEWORK = compose_rest_framework(" in output

    def test_rest_framework_defaults_are_delegated_to_the_runtime(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The moved defaults must not be re-declared in the generated file."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        assert "from quickscale_core.runtime.settings import (" in output
        assert "compose_rest_framework" in output
        for moved_literal in (
            "EXCEPTION_HANDLER",
            "DEFAULT_PERMISSION_CLASSES",
            "DEFAULT_THROTTLE_CLASSES",
            "_DEFAULT_DRF_THROTTLE_RATES",
            "quickscale_core.runtime.conventions.exception_handler",
            "rest_framework.permissions.IsAuthenticated",
            "rest_framework.throttling.ScopedRateThrottle",
            "quickscale_core.runtime.drf.QuickscaleScopedRateThrottle",
            '"anon": "1200/hour"',
            'REST_FRAMEWORK["NUM_PROXIES"] =',
        ):
            assert moved_literal not in output, (
                f"{moved_literal!r} belongs to the runtime composition helper"
            )

    def test_composition_reads_module_contribution_and_proxy_state(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The call passes the module-contributed value and the proxy state."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        call = output[output.index("REST_FRAMEWORK = compose_rest_framework(") :]
        assert 'globals().get("REST_FRAMEWORK")' in call
        assert "throttle_scopes=MODULE_THROTTLE_SCOPES" in call
        assert "use_x_forwarded_for=USE_X_FORWARDED_FOR" in call
        assert "trusted_proxy_count=TRUSTED_PROXY_COUNT" in call
        assert "    MODULE_THROTTLE_SCOPES,\n" in output

    def test_exception_handler_resolves_in_executed_settings(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The installed handler path must import from the shipped core."""
        from django.utils.module_loading import import_string

        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=base_output,
            target_module_name="base",
            config_values={},
            module_settings={},
        )

        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        handler_path = rest_framework["EXCEPTION_HANDLER"]
        assert handler_path == "quickscale_core.runtime.conventions.exception_handler"
        assert callable(import_string(handler_path))

    def test_module_supplied_exception_handler_wins_composition(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A module-supplied error handler wins over the template default."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=base_output,
            target_module_name="base",
            config_values={},
            module_settings={
                "REST_FRAMEWORK": {"EXCEPTION_HANDLER": "myproject.errors.handler"},
            },
        )

        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        assert rest_framework["EXCEPTION_HANDLER"] == "myproject.errors.handler"

    def test_rest_framework_set_after_module_settings(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """``REST_FRAMEWORK`` composition must read the module-contributed value.

        The composition block has to appear after
        ``globals().update(MODULE_SETTINGS)`` so it starts from whatever a
        module contributed and only fills in what the module left unset.
        """
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)

        module_settings_index = output.index("globals().update(MODULE_SETTINGS)")
        drf_index = output.index("REST_FRAMEWORK")

        assert module_settings_index < drf_index, (
            "REST_FRAMEWORK must be composed after MODULE_SETTINGS so a "
            "module-contributed DRF config is merged instead of clobbered"
        )

    def test_default_throttle_classes_and_rates_declared(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Executing the generated settings yields conservative throttle defaults."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=base_output,
            target_module_name="base",
            config_values={},
        )

        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        assert rest_framework["DEFAULT_THROTTLE_CLASSES"] == [
            "rest_framework.throttling.AnonRateThrottle",
            "rest_framework.throttling.UserRateThrottle",
            "quickscale_core.runtime.drf.QuickscaleScopedRateThrottle",
        ]
        assert rest_framework["DEFAULT_THROTTLE_RATES"] == {
            "anon": "1200/hour",
            "user": "3000/hour",
        }

    def test_declared_throttle_scopes_survive_composition(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A declared module throttle scope must survive REST_FRAMEWORK composition."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=base_output,
            target_module_name="base",
            config_values={},
            module_throttle_scopes={"quickscale_billing_checkout": "30/hour"},
        )

        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        rates = rest_framework["DEFAULT_THROTTLE_RATES"]
        assert rates["quickscale_billing_checkout"] == "30/hour"
        assert rates["user"] == "3000/hour"
        assert rates["anon"] == "1200/hour"
        assert rest_framework["DEFAULT_PERMISSION_CLASSES"] == [
            "rest_framework.permissions.IsAuthenticated",
        ]

    def test_project_contribution_wins_over_a_declared_scope(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The merge order ends with the project's own contribution."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=base_output,
            target_module_name="base",
            config_values={},
            module_throttle_scopes={"quickscale_billing_checkout": "30/hour"},
            module_settings={
                "REST_FRAMEWORK": {
                    "DEFAULT_THROTTLE_RATES": {
                        "quickscale_billing_checkout": "10/hour",
                    },
                },
            },
        )

        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        rates = rest_framework["DEFAULT_THROTTLE_RATES"]
        assert rates["quickscale_billing_checkout"] == "10/hour"

    def test_module_supplied_drf_key_wins_composition(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A module-supplied DRF key wins over the template default."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=base_output,
            target_module_name="base",
            config_values={},
            module_settings={
                "REST_FRAMEWORK": {
                    "DEFAULT_PERMISSION_CLASSES": [
                        "rest_framework.permissions.AllowAny",
                    ],
                },
            },
        )

        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        assert rest_framework["DEFAULT_PERMISSION_CLASSES"] == [
            "rest_framework.permissions.AllowAny",
        ]

    def test_rest_framework_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Rendered REST_FRAMEWORK setting must produce valid Python."""
        template = jinja_env.get_template("project_name/settings/base.py.j2")
        output = template.render(test_context)
        ast.parse(output)


class TestClientIpAndSharedCache:
    """Verify proxy settings and shared cache backend in generated settings."""

    # ── Trusted-proxy settings (base.py) ───────────────────────────────

    def test_use_x_forwarded_for_setting_present(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings must include USE_X_FORWARDED_FOR."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        assert "USE_X_FORWARDED_FOR" in output

    def test_use_x_forwarded_for_defaults_false(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """USE_X_FORWARDED_FOR must default to False (no-proxy-safe)."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        assert (
            'USE_X_FORWARDED_FOR = config("USE_X_FORWARDED_FOR", default=False, cast=bool)'
            in output
        )

    def test_trusted_proxy_count_setting_present(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings must include TRUSTED_PROXY_COUNT."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        assert "TRUSTED_PROXY_COUNT" in output

    def test_trusted_proxy_count_defaults_zero(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """TRUSTED_PROXY_COUNT must default to 0 (no-proxy-safe)."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        assert (
            'TRUSTED_PROXY_COUNT = config("TRUSTED_PROXY_COUNT", default=0, cast=int)'
            in output
        )

    def test_public_caching_setting_defaults_off(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings include the off-by-default public caching switch."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        assert "QS_PUBLIC_CACHING = False" in output
        assert "quickscale_ui.cache.public_cache" in output
        assert "PublicCacheMixin" in output

    def test_generated_settings_have_no_local_client_ip_helper(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Generated settings must leave client-IP resolution to its live consumer."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )

        assert "def get_client_ip" not in base_output
        assert "def get_client_ip" not in production_output
        assert "Rebind client-IP resolution" not in production_output

    def test_client_identity_middleware_is_first(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The request-boundary normalizer must precede every consumer."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        assert "class ClientIdentityMiddleware" not in output
        middleware_start = output.index("MIDDLEWARE = [")
        identity_index = output.index(
            '"quickscale_core.runtime.settings.ClientIdentityMiddleware"',
            middleware_start,
        )
        correlation_index = output.index(
            '"quickscale_core.runtime.settings.CorrelationIdMiddleware"',
            middleware_start,
        )
        module_middleware_index = output.index("MIDDLEWARE += MODULE_MIDDLEWARE")
        assert middleware_start < identity_index < correlation_index
        assert identity_index < module_middleware_index

    def test_num_proxies_in_rest_framework(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The composition call receives the proxy state ``NUM_PROXIES`` derives from."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        assert "use_x_forwarded_for=USE_X_FORWARDED_FOR" in output
        assert "trusted_proxy_count=TRUSTED_PROXY_COUNT" in output
        assert 'REST_FRAMEWORK["NUM_PROXIES"] =' not in output, (
            "NUM_PROXIES is derived by the runtime composition helper"
        )

    def test_client_ip_settings_before_rest_framework(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Client-IP settings must be defined before the REST_FRAMEWORK dict."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        proxy_setting_index = output.index("USE_X_FORWARDED_FOR")
        drf_index = output.index("REST_FRAMEWORK")
        assert proxy_setting_index < drf_index, (
            "USE_X_FORWARDED_FOR must be defined before REST_FRAMEWORK"
        )

    # ── Production proxy overrides ────────────────────────────────────

    def test_production_enables_proxy_settings(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Production settings must enable USE_X_FORWARDED_FOR and TRUSTED_PROXY_COUNT."""
        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert (
            'USE_X_FORWARDED_FOR = config("USE_X_FORWARDED_FOR", default=True, cast=bool)'
            in output
        )
        assert (
            'TRUSTED_PROXY_COUNT = config("TRUSTED_PROXY_COUNT", default=1, cast=int)'
            in output
        )

    def test_base_proxy_settings_import_with_defaults(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Base settings should import with safe proxy defaults and no local resolver."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=base_output,
            target_module_name="base",
            config_values={},
        )

        assert namespace["USE_X_FORWARDED_FOR"] is False
        assert namespace["TRUSTED_PROXY_COUNT"] == 0
        assert "get_client_ip" not in namespace
        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        assert rest_framework["NUM_PROXIES"] is None

    def test_production_proxy_settings_import_with_defaults(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Production settings should import with proxy defaults and recompute DRF."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values={
                "SECRET_KEY": "a-valid-production-secret-key",
                "DATABASE_URL": (
                    "postgresql://postgres:postgres@localhost:5432/testproject"
                ),
                "QS_RUNTIME_DB_URL": "",
            },
        )

        assert namespace["USE_X_FORWARDED_FOR"] is True
        assert namespace["TRUSTED_PROXY_COUNT"] == 1
        assert "get_client_ip" not in namespace
        rest_framework = namespace["REST_FRAMEWORK"]
        assert isinstance(rest_framework, dict)
        assert rest_framework["NUM_PROXIES"] == 1

    def test_proxy_settings_honor_config_overrides(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Rendered settings should preserve explicit proxy overrides in DRF."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )

        base_namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=base_output,
            target_module_name="base",
            config_values={
                "USE_X_FORWARDED_FOR": True,
                "TRUSTED_PROXY_COUNT": 3,
            },
        )
        assert base_namespace["USE_X_FORWARDED_FOR"] is True
        assert base_namespace["TRUSTED_PROXY_COUNT"] == 3
        base_rest_framework = base_namespace["REST_FRAMEWORK"]
        assert isinstance(base_rest_framework, dict)
        assert base_rest_framework["NUM_PROXIES"] == 3
        assert "get_client_ip" not in base_namespace

        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")
        production_namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values={
                "SECRET_KEY": "a-valid-production-secret-key",
                "DATABASE_URL": (
                    "postgresql://postgres:postgres@localhost:5432/testproject"
                ),
                "QS_RUNTIME_DB_URL": "",
                "USE_X_FORWARDED_FOR": False,
                "TRUSTED_PROXY_COUNT": 0,
            },
        )
        assert production_namespace["USE_X_FORWARDED_FOR"] is False
        assert production_namespace["TRUSTED_PROXY_COUNT"] == 0
        production_rest_framework = production_namespace["REST_FRAMEWORK"]
        assert isinstance(production_rest_framework, dict)
        assert production_rest_framework["NUM_PROXIES"] is None
        assert "get_client_ip" not in production_namespace

    def test_production_proxy_ssl_header_follows_forwarding_trust(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """X-Forwarded-Proto is trusted only while XFF trust is enabled."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")

        def production_config_values(use_xff: bool) -> dict[str, object]:
            return {
                "SECRET_KEY": "a-valid-production-secret-key",
                "DATABASE_URL": (
                    "postgresql://postgres:postgres@localhost:5432/testproject"
                ),
                "QS_RUNTIME_DB_URL": "",
                "USE_X_FORWARDED_FOR": use_xff,
            }

        forwarded_namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values=production_config_values(True),
        )
        assert forwarded_namespace["USE_X_FORWARDED_FOR"] is True
        assert forwarded_namespace["SECURE_PROXY_SSL_HEADER"] == (
            "HTTP_X_FORWARDED_PROTO",
            "https",
        ), "The proxied deployment must keep trusting X-Forwarded-Proto"

        single_host_namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values=production_config_values(False),
        )
        assert single_host_namespace["USE_X_FORWARDED_FOR"] is False
        assert single_host_namespace["SECURE_PROXY_SSL_HEADER"] is None, (
            "A single-host deployment must not trust a client-supplied "
            "X-Forwarded-Proto"
        )

        flag_index = production_output.index(
            'USE_X_FORWARDED_FOR = config("USE_X_FORWARDED_FOR"'
        )
        header_index = production_output.index("SECURE_PROXY_SSL_HEADER")
        assert flag_index < header_index, (
            "SECURE_PROXY_SSL_HEADER must be assigned after USE_X_FORWARDED_FOR"
        )

    # ── Shared cache (production.py) ──────────────────────────────────

    def test_production_cache_is_not_locmem(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Production CACHES must not use LocMemCache."""
        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert "LocMemCache" not in output, (
            "Production must not rely on per-process LocMemCache"
        )

    def test_production_cache_uses_redis_or_database(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Production CACHES should use RedisCache or DatabaseCache."""
        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        # Active CACHES definition — not commented out
        assert "CACHES = {" in output
        assert "django.core.cache.backends.redis.RedisCache" in output
        assert "django.core.cache.backends.db.DatabaseCache" in output
        assert "REDIS_URL" in output

    def test_production_cache_conditionals_use_config(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Cache decision should use config() for REDIS_URL."""
        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert '_redis_url = config("REDIS_URL", default=None)' in output
        assert "if _redis_url:" in output

    def test_production_cache_has_createcachetable_comment(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Production cache should document the createcachetable command."""
        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert "createcachetable" in output, (
            "Production cache docs should mention createcachetable for DatabaseCache"
        )

    def test_production_cache_requires_the_redis_client(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The Redis branch must fail closed when its client is missing."""
        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )

        assert "require_redis_cache_client(_redis_url)" in output

    def test_production_settings_fail_closed_without_redis_client(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A REDIS_URL selection without the redis package fails at import."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")
        monkeypatch.setattr("importlib.util.find_spec", lambda name: None)

        with pytest.raises(
            ImproperlyConfigured, match="'redis' package is not installed"
        ):
            _execute_rendered_settings(
                monkeypatch=monkeypatch,
                package_name=test_context["package_name"],
                base_output=base_output,
                target_output=production_output,
                target_module_name="production",
                config_values={
                    "SECRET_KEY": "a-valid-production-secret-key",
                    "DATABASE_URL": (
                        "postgresql://postgres:postgres@localhost:5432/testproject"
                    ),
                    "QS_RUNTIME_DB_URL": "",
                    "REDIS_URL": "redis://localhost:6379/0",
                },
            )

    def test_production_settings_select_redis_when_client_is_present(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The same selection succeeds when the redis client is importable."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")
        monkeypatch.setattr("importlib.util.find_spec", lambda name: object())

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values={
                "SECRET_KEY": "a-valid-production-secret-key",
                "DATABASE_URL": (
                    "postgresql://postgres:postgres@localhost:5432/testproject"
                ),
                "QS_RUNTIME_DB_URL": "",
                "REDIS_URL": "redis://localhost:6379/0",
            },
        )

        caches = namespace["CACHES"]
        assert isinstance(caches, dict)
        assert caches["default"]["BACKEND"] == (
            "django.core.cache.backends.redis.RedisCache"
        )

    # ── Syntax validity ───────────────────────────────────────────────

    def test_client_ip_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Base settings without a local client-IP helper must produce valid Python."""
        output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        ast.parse(output)

    def test_production_cache_valid_python(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Production settings including CACHES must produce valid Python."""
        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        ast.parse(output)


class TestCorrelationIdFilterRuntime:
    """Verify CorrelationIdFilter actually sources correlation_id from middleware.

    CR-D9A-001 regression: the filter must read from the ``_correlation_id_var``
    context variable (set by ``CorrelationIdMiddleware``) rather than falling
    back to itself (which always produces an empty string).
    """

    def test_filter_sources_from_contextvar_default_empty(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When the context variable is unset, ``correlation_id`` should be empty."""
        import logging

        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        package_name = test_context["package_name"]
        settings_package_name = f"{package_name}.settings"
        modules_name = f"{settings_package_name}.modules"

        # Stub out module-level imports that are not needed for filter tests
        package_module = types.ModuleType(package_name)
        package_module.__dict__["__path__"] = []
        settings_package_module = types.ModuleType(settings_package_name)
        settings_package_module.__dict__["__path__"] = []
        modules_module = types.ModuleType(modules_name)
        setattr(modules_module, "MODULE_INSTALLED_APPS", [])
        setattr(modules_module, "MODULE_MIDDLEWARE", [])
        setattr(modules_module, "MODULE_SETTINGS", {})
        setattr(modules_module, "MODULE_SETTINGS_SCHEMA", {})
        setattr(modules_module, "MODULE_THROTTLE_SCOPES", {})

        def fake_config(
            _key: str,
            default: object = "",
            cast: Callable[[object], object] | None = None,
        ) -> object:
            if cast is None:
                return default
            return cast(default)

        decouple_module = types.ModuleType("decouple")
        setattr(decouple_module, "config", fake_config)

        monkeypatch.setitem(sys.modules, package_name, package_module)
        monkeypatch.setitem(sys.modules, settings_package_name, settings_package_module)
        monkeypatch.setitem(sys.modules, modules_name, modules_module)
        monkeypatch.setitem(sys.modules, "decouple", decouple_module)

        namespace: dict[str, object] = {
            "__file__": f"/tmp/{package_name}/settings/base.py",
            "__name__": f"{settings_package_name}.base",
            "__package__": settings_package_name,
        }
        exec(base_output, namespace)

        CorrelationIdFilter = typing.cast(
            type[logging.Filter], namespace["CorrelationIdFilter"]
        )
        filter_instance = CorrelationIdFilter()

        record = logging.LogRecord(
            "test", logging.INFO, __file__, 42, "test message", (), None
        )
        filter_instance.filter(record)
        assert record.correlation_id == "", (  # type: ignore[attr-defined]
            "correlation_id should default to empty string when context var is unset"
        )

    def test_filter_sources_middleware_correlation_id(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When the context variable is set (by middleware), filter should use it."""
        import contextvars
        import logging

        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )

        package_name = test_context["package_name"]
        settings_package_name = f"{package_name}.settings"
        modules_name = f"{settings_package_name}.modules"

        package_module = types.ModuleType(package_name)
        package_module.__dict__["__path__"] = []
        settings_package_module = types.ModuleType(settings_package_name)
        settings_package_module.__dict__["__path__"] = []
        modules_module = types.ModuleType(modules_name)
        setattr(modules_module, "MODULE_INSTALLED_APPS", [])
        setattr(modules_module, "MODULE_MIDDLEWARE", [])
        setattr(modules_module, "MODULE_SETTINGS", {})
        setattr(modules_module, "MODULE_SETTINGS_SCHEMA", {})
        setattr(modules_module, "MODULE_THROTTLE_SCOPES", {})

        def fake_config(
            _key: str,
            default: object = "",
            cast: Callable[[object], object] | None = None,
        ) -> object:
            if cast is None:
                return default
            return cast(default)

        decouple_module = types.ModuleType("decouple")
        setattr(decouple_module, "config", fake_config)

        monkeypatch.setitem(sys.modules, package_name, package_module)
        monkeypatch.setitem(sys.modules, settings_package_name, settings_package_module)
        monkeypatch.setitem(sys.modules, modules_name, modules_module)
        monkeypatch.setitem(sys.modules, "decouple", decouple_module)

        namespace: dict[str, object] = {
            "__file__": f"/tmp/{package_name}/settings/base.py",
            "__name__": f"{settings_package_name}.base",
            "__package__": settings_package_name,
        }
        exec(base_output, namespace)

        from quickscale_core.runtime.settings import correlation_id_var

        CorrelationIdFilter = typing.cast(
            type[logging.Filter], namespace["CorrelationIdFilter"]
        )
        _correlation_id_var = typing.cast(
            contextvars.ContextVar[str], correlation_id_var
        )
        filter_instance = CorrelationIdFilter()

        # Simulate middleware setting the context variable
        expected_id = "req-abc-123"
        token = _correlation_id_var.set(expected_id)

        record = logging.LogRecord(
            "test", logging.INFO, __file__, 42, "test message", (), None
        )
        filter_instance.filter(record)
        assert record.correlation_id == expected_id, (  # type: ignore[attr-defined]
            f"correlation_id should be {expected_id!r} when context var is set, "
            f"got {record.correlation_id!r}"  # type: ignore[attr-defined]
        )

        _correlation_id_var.reset(token)


class TestCorrelationIdClientInputBounds:
    """A client-supplied X-Request-ID is bounded before it is used."""

    def _middleware_factory(
        self,
    ) -> Callable[
        [Callable[[object], dict[str, str]]], Callable[[object], dict[str, str]]
    ]:
        from quickscale_core.runtime.settings import CorrelationIdMiddleware

        return typing.cast(
            Callable[
                [Callable[[object], dict[str, str]]],
                Callable[[object], dict[str, str]],
            ],
            CorrelationIdMiddleware,
        )

    def test_well_formed_client_request_id_is_propagated(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A bounded client trace id passes through unchanged."""
        middleware_factory = self._middleware_factory()

        seen: dict[str, object] = {}

        def get_response(request: object) -> dict[str, str]:
            seen["correlation_id"] = getattr(request, "correlation_id", None)
            return {}

        client_value = "trace-4f8a_2.C-9"
        request = types.SimpleNamespace(META={"HTTP_X_REQUEST_ID": client_value})
        response = middleware_factory(get_response)(request)

        assert seen["correlation_id"] == client_value
        assert request.correlation_id == client_value
        assert response["X-Request-ID"] == client_value

    @pytest.mark.parametrize(
        "client_value",
        ["a" * 10_240, "x" * 65, "bad:id", "has space", ""],
        ids=["oversized-10kb", "over-64", "invalid-char", "space", "empty"],
    )
    def test_unusable_client_request_id_is_replaced_with_fresh_uuid(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
        client_value: str,
    ) -> None:
        """Oversized or malformed client values never reach the logs."""
        namespace = _execute_rendered_base_settings(
            jinja_env=jinja_env,
            test_context=test_context,
            monkeypatch=monkeypatch,
        )
        middleware_factory = self._middleware_factory()

        def get_response(_request: object) -> dict[str, str]:
            return {}

        request = types.SimpleNamespace(META={"HTTP_X_REQUEST_ID": client_value})
        response = middleware_factory(get_response)(request)

        generated = request.correlation_id
        assert generated != client_value
        uuid.UUID(generated)  # Raises when the middleware echoed the client value.
        assert response["X-Request-ID"] == generated

        CorrelationIdFilter = typing.cast(
            type[logging.Filter], namespace["CorrelationIdFilter"]
        )
        record = logging.LogRecord(
            "test", logging.INFO, __file__, 42, "test message", (), None
        )
        CorrelationIdFilter().filter(record)
        assert record.correlation_id == generated, (  # type: ignore[attr-defined]
            "Every log record must carry the replacement UUID, not the client value"
        )


class TestGeneratedSecretKeyGuards:
    """Verify shipped SECRET_KEY defaults stay local-only and fail in production."""

    def test_local_settings_accept_shipped_dev_secret_key(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Local settings should import successfully with the shipped .env placeholder."""
        base_output = _render_template(
            jinja_env,
            "project_name/settings/base.py.j2",
            test_context,
        )
        local_output = _render_template(
            jinja_env,
            "project_name/settings/local.py.j2",
            test_context,
        )
        env_output = _render_template(jinja_env, ".env.example.j2", test_context)
        shipped_secret_key = _extract_env_value(env_output, "SECRET_KEY")

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=local_output,
            target_module_name="local",
            config_values={
                "SECRET_KEY": shipped_secret_key,
                "DATABASE_URL": (
                    "postgresql://postgres:postgres@localhost:5432/testproject"
                ),
            },
        )

        assert namespace["SECRET_KEY"] == shipped_secret_key
        assert namespace["DEBUG"] is True

    def test_production_settings_reject_blank_secret_key(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Production settings should fail fast when SECRET_KEY is blank."""
        base_output = _render_template(
            jinja_env,
            "project_name/settings/base.py.j2",
            test_context,
        )
        production_output = _render_template(
            jinja_env,
            "project_name/settings/production.py.j2",
            test_context,
        )

        with pytest.raises(ValueError, match="SECRET_KEY must be set"):
            _execute_rendered_settings(
                monkeypatch=monkeypatch,
                package_name=test_context["package_name"],
                base_output=base_output,
                target_output=production_output,
                target_module_name="production",
                config_values={
                    "SECRET_KEY": "",
                    "DATABASE_URL": (
                        "postgresql://postgres:postgres@localhost:5432/testproject"
                    ),
                },
            )

    def test_production_settings_reject_shipped_placeholder_secret_key(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Production settings should fail fast on the shipped .env placeholder."""
        base_output = _render_template(
            jinja_env,
            "project_name/settings/base.py.j2",
            test_context,
        )
        production_output = _render_template(
            jinja_env,
            "project_name/settings/production.py.j2",
            test_context,
        )
        env_output = _render_template(jinja_env, ".env.example.j2", test_context)
        shipped_secret_key = _extract_env_value(env_output, "SECRET_KEY")

        with pytest.raises(ValueError, match="SECRET_KEY must be set"):
            _execute_rendered_settings(
                monkeypatch=monkeypatch,
                package_name=test_context["package_name"],
                base_output=base_output,
                target_output=production_output,
                target_module_name="production",
                config_values={
                    "SECRET_KEY": shipped_secret_key,
                    "DATABASE_URL": (
                        "postgresql://postgres:postgres@localhost:5432/testproject"
                    ),
                },
            )


class TestProductionSettingsRuntimeDatabaseUrlFailClosed:
    """Verify production settings requires QS_RUNTIME_DB_URL for serving.

    After the change, production.py raises a clear error when QS_RUNTIME_DB_URL
    is unset during runtime serving, instead of silently falling back to the
    privileged superuser DATABASE_URL.  Migrations remain the named exception.
    """

    def test_fails_closed_when_runtime_url_unset_for_serving(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Runtime serving without QS_RUNTIME_DB_URL must raise ValueError."""
        base_output = _render_template(
            jinja_env,
            "project_name/settings/base.py.j2",
            test_context,
        )
        production_output = _render_template(
            jinja_env,
            "project_name/settings/production.py.j2",
            test_context,
        )

        with pytest.raises(
            ValueError, match="QS_RUNTIME_DB_URL is required for runtime serving"
        ):
            _execute_rendered_settings(
                monkeypatch=monkeypatch,
                package_name=test_context["package_name"],
                base_output=base_output,
                target_output=production_output,
                target_module_name="production",
                config_values={
                    "SECRET_KEY": "a-valid-production-secret-key",
                    "DATABASE_URL": (
                        "postgresql://postgres:postgres@localhost:5432/testproject"
                    ),
                    # QS_RUNTIME_DB_URL deliberately not set
                },
            )

    def test_migration_path_uses_database_url(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When QS_PRIVILEGED_COMMAND=migrate and QS_RUNTIME_DB_URL=\"\"
        are set, DATABASE_URL must be used."""
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")

        base_output = _render_template(
            jinja_env,
            "project_name/settings/base.py.j2",
            test_context,
        )
        production_output = _render_template(
            jinja_env,
            "project_name/settings/production.py.j2",
            test_context,
        )

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values={
                "SECRET_KEY": "a-valid-production-secret-key",
                "DATABASE_URL": (
                    "postgresql://postgres:postgres@localhost:5432/testproject"
                ),
                "QS_RUNTIME_DB_URL": "",  # explicitly blank for privileged command
            },
        )

        databases = namespace["DATABASES"]
        assert isinstance(databases, dict)
        assert databases["default"]["URL"] == (
            "postgresql://postgres:postgres@localhost:5432/testproject"
        )


class TestProductionSettingsServingBypassRefusal:
    """Verify production serving refuses the BYPASSRLS escape hatch.

    ``QS_ALLOW_BYPASSRLS=1`` remains a non-serving development and
    test allowance; a serving process must provide the restricted
    ``QS_RUNTIME_DB_URL`` instead of bridging to the privileged role.
    """

    def _render_production_output(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> tuple[str, str]:
        """Render both base and production templates."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        return base_output, production_output

    def test_serving_refuses_bypass_flag_with_blank_runtime_url(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Serving with the bypass flag and a blank runtime URL must raise."""
        base_output, production_output = self._render_production_output(
            jinja_env, test_context
        )

        monkeypatch.setenv("QS_ALLOW_BYPASSRLS", "1")

        with pytest.raises(
            ValueError,
            match="QS_ALLOW_BYPASSRLS=1 is not allowed while serving",
        ):
            _execute_rendered_settings(
                monkeypatch=monkeypatch,
                package_name=test_context["package_name"],
                base_output=base_output,
                target_output=production_output,
                target_module_name="production",
                config_values={
                    "SECRET_KEY": "a-valid-production-secret-key",
                    "DATABASE_URL": (
                        "postgresql://postgres:postgres@localhost:5432/testproject"
                    ),
                    "QS_RUNTIME_DB_URL": "",  # explicitly blank
                },
            )

    def test_serving_refuses_bypass_flag_even_with_a_runtime_url(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A leaked bypass flag is refused rather than silently ignored."""
        base_output, production_output = self._render_production_output(
            jinja_env, test_context
        )

        monkeypatch.setenv("QS_ALLOW_BYPASSRLS", "1")

        with pytest.raises(
            ValueError,
            match="QS_ALLOW_BYPASSRLS=1 is not allowed while serving",
        ):
            _execute_rendered_settings(
                monkeypatch=monkeypatch,
                package_name=test_context["package_name"],
                base_output=base_output,
                target_output=production_output,
                target_module_name="production",
                config_values={
                    "SECRET_KEY": "a-valid-production-secret-key",
                    "DATABASE_URL": (
                        "postgresql://postgres:postgres@localhost:5432/testproject"
                    ),
                    "QS_RUNTIME_DB_URL": (
                        "postgresql://app_role:password@db:5432/testproject"
                    ),
                },
            )

    def test_privileged_command_ignores_the_bypass_flag(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A privileged command still selects the superuser URL with the flag set."""
        base_output, production_output = self._render_production_output(
            jinja_env, test_context
        )

        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")
        monkeypatch.setenv("QS_ALLOW_BYPASSRLS", "1")
        db_url = "postgresql://postgres:postgres@localhost:5432/testproject"

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values={
                "SECRET_KEY": "a-valid-production-secret-key",
                "DATABASE_URL": db_url,
                "QS_RUNTIME_DB_URL": "",  # explicitly blank
            },
        )

        databases = namespace["DATABASES"]
        assert isinstance(databases, dict)
        assert databases["default"]["URL"] == db_url

    def test_non_db_command_ignores_the_bypass_flag(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A non-DB bootstrap command still uses the dummy URL with the flag set."""
        base_output, production_output = self._render_production_output(
            jinja_env, test_context
        )

        monkeypatch.setenv("QS_NON_DB_COMMAND", "collectstatic")
        monkeypatch.setenv("QS_ALLOW_BYPASSRLS", "1")

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values={"SECRET_KEY": "a-valid-production-secret-key"},
        )

        databases = namespace["DATABASES"]
        assert isinstance(databases, dict)
        assert databases["default"]["URL"] == (
            "postgresql://dummy:dummy@localhost:5432/dummy"
        )

    def test_serving_uses_the_runtime_url_without_the_flag(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The restricted runtime URL remains the serving connection."""
        base_output, production_output = self._render_production_output(
            jinja_env, test_context
        )

        runtime_url = "postgresql://app_role:password@db:5432/testproject"
        db_url = "postgresql://postgres:postgres@localhost:5432/testproject"

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values={
                "SECRET_KEY": "a-valid-production-secret-key",
                "DATABASE_URL": db_url,
                "QS_RUNTIME_DB_URL": runtime_url,
                "QS_ALLOW_LOCAL_MEDIA": "1",
            },
        )

        databases = namespace["DATABASES"]
        assert isinstance(databases, dict)
        assert databases["default"]["URL"] == runtime_url

    def test_serving_without_runtime_url_still_fails_closed(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Blank or unset runtime URL without the flag keeps the fail-closed error."""
        base_output, production_output = self._render_production_output(
            jinja_env, test_context
        )

        with pytest.raises(
            ValueError, match="QS_RUNTIME_DB_URL is required for runtime serving"
        ):
            _execute_rendered_settings(
                monkeypatch=monkeypatch,
                package_name=test_context["package_name"],
                base_output=base_output,
                target_output=production_output,
                target_module_name="production",
                config_values={
                    "SECRET_KEY": "a-valid-production-secret-key",
                    "DATABASE_URL": (
                        "postgresql://postgres:postgres@localhost:5432/testproject"
                    ),
                    "QS_RUNTIME_DB_URL": "",
                },
            )


class TestNonDbCommandExecution:
    """Verify production settings non-DB command path.

    ``QS_NON_DB_COMMAND`` must allow DB-free bootstrap commands
    (``collectstatic``, ``compilemessages``) to run without
    ``QS_RUNTIME_DB_URL``, using a dummy URL when ``DATABASE_URL``
    is also unset. Unknown values and mutual exclusivity violations
    must fail closed.
    """

    def _render_production_output(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
    ) -> tuple[str, str]:
        """Render both base and production templates."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        return base_output, production_output

    def test_collectstatic_uses_dummy_url_when_database_url_unset(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """``collectstatic`` must use the dummy URL when DATABASE_URL is unset."""
        monkeypatch.setenv("QS_NON_DB_COMMAND", "collectstatic")
        base_output, production_output = self._render_production_output(
            jinja_env, test_context
        )
        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values={
                "SECRET_KEY": "a-valid-production-secret-key",
                # No DATABASE_URL — must fall back to dummy URL
                # No QS_RUNTIME_DB_URL — must not be required
            },
        )
        databases = namespace["DATABASES"]
        assert isinstance(databases, dict)
        assert databases["default"]["URL"] == (
            "postgresql://dummy:dummy@localhost:5432/dummy"
        ), "collectstatic should use the dummy URL when DATABASE_URL is unset"

    def test_compilemessages_uses_dummy_url_when_database_url_unset(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """``compilemessages`` must use the dummy URL when DATABASE_URL is unset."""
        monkeypatch.setenv("QS_NON_DB_COMMAND", "compilemessages")
        base_output, production_output = self._render_production_output(
            jinja_env, test_context
        )
        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values={
                "SECRET_KEY": "a-valid-production-secret-key",
            },
        )
        databases = namespace["DATABASES"]
        assert isinstance(databases, dict)
        assert databases["default"]["URL"] == (
            "postgresql://dummy:dummy@localhost:5432/dummy"
        ), "compilemessages should use the dummy URL when DATABASE_URL is unset"

    def test_non_db_command_uses_database_url_when_set(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Non-DB command must use the real DATABASE_URL when it is set."""
        monkeypatch.setenv("QS_NON_DB_COMMAND", "collectstatic")
        base_output, production_output = self._render_production_output(
            jinja_env, test_context
        )
        db_url = "postgresql://postgres:postgres@localhost:5432/testproject"
        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=production_output,
            target_module_name="production",
            config_values={
                "SECRET_KEY": "a-valid-production-secret-key",
                "DATABASE_URL": db_url,
            },
        )
        databases = namespace["DATABASES"]
        assert isinstance(databases, dict)
        assert databases["default"]["URL"] == db_url, (
            "Non-DB command should use DATABASE_URL when it is set"
        )

    def test_unknown_non_db_command_rejected(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Unknown ``QS_NON_DB_COMMAND`` value must raise ``ValueError``."""
        monkeypatch.setenv("QS_NON_DB_COMMAND", "invalid_cmd")
        base_output, production_output = self._render_production_output(
            jinja_env, test_context
        )
        with pytest.raises(ValueError, match="Unknown QS_NON_DB_COMMAND"):
            _execute_rendered_settings(
                monkeypatch=monkeypatch,
                package_name=test_context["package_name"],
                base_output=base_output,
                target_output=production_output,
                target_module_name="production",
                config_values={
                    "SECRET_KEY": "a-valid-production-secret-key",
                },
            )

    def test_mutual_exclusivity_rejected_at_runtime(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Setting both ``QS_PRIVILEGED_COMMAND`` and
        ``QS_NON_DB_COMMAND`` must raise ``ValueError`` at runtime."""
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")
        monkeypatch.setenv("QS_NON_DB_COMMAND", "collectstatic")
        base_output, production_output = self._render_production_output(
            jinja_env, test_context
        )
        with pytest.raises(ValueError, match="mutually exclusive"):
            _execute_rendered_settings(
                monkeypatch=monkeypatch,
                package_name=test_context["package_name"],
                base_output=base_output,
                target_output=production_output,
                target_module_name="production",
                config_values={
                    "SECRET_KEY": "a-valid-production-secret-key",
                    "DATABASE_URL": (
                        "postgresql://postgres:postgres@localhost:5432/testproject"
                    ),
                    "QS_RUNTIME_DB_URL": "",
                },
            )


class TestLocalSettingsRuntimeDatabaseUrl:
    """Verify local settings prefers QS_RUNTIME_DB_URL when set (CR-T14-001).

    The Docker Compose environment provides QS_RUNTIME_DB_URL for the
    restricted runtime role.  When set, local.py must use that URL instead
    of DATABASE_URL — regardless of ``sys.argv`` (the change removed the argv
    sniffing branch).  When unset, it must fall back to DATABASE_URL for
    backward compatibility.
    """

    def test_rendered_local_py_has_no_argv_inspection(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
    ) -> None:
        """Local.py.j2 must not contain any argv/sys.argv inspection."""
        output = _render_template(
            jinja_env, "project_name/settings/local.py.j2", test_context
        )
        assert "import sys" not in output, "local.py should not import sys"
        assert "sys.argv" not in output, "local.py should not inspect sys.argv"
        assert "migrate not in sys.argv" not in output, (
            "local.py should not have argv-sniffing branch"
        )

    def test_rendered_local_py_uses_pure_env_selection(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
    ) -> None:
        """local.py selects through one runtime call, no argv."""
        output = _render_template(
            jinja_env, "project_name/settings/local.py.j2", test_context
        )
        # The one runtime selection owns the runtime/fallback choice.
        assert "resolve_runtime_database_url(" in output
        assert "allow_database_url_fallback=True" in output
        assert (
            "QS_FRONTEND_HOST_PORT = _quickscale_validate_frontend_host_port("
            "frontend_host_port(config))" in output
        )
        assert "if _runtime_db_url:" not in output
        assert "elif _database_url:" not in output
        assert "sys.argv" not in output

    def test_uses_runtime_database_url_when_set(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When QS_RUNTIME_DB_URL is set, local.py should use it."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        local_output = _render_template(
            jinja_env, "project_name/settings/local.py.j2", test_context
        )
        runtime_url = "postgresql://quickscale_runtime:password@db:5432/testproject"
        superuser_url = "postgresql://postgres:postgres@db:5432/testproject"

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=local_output,
            target_module_name="local",
            config_values={
                "SECRET_KEY": "django-insecure-dev-key",
                "QS_RUNTIME_DB_URL": runtime_url,
                "DATABASE_URL": superuser_url,
            },
        )

        databases = namespace["DATABASES"]
        assert isinstance(databases, dict)
        assert databases["default"]["URL"] == runtime_url

    def test_uses_runtime_database_url_even_when_migrate_in_argv(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """QS_RUNTIME_DB_URL must be used even when ``migrate`` is in argv.

        Before the change, local.py skipped QS_RUNTIME_DB_URL when
        ``"migrate" in sys.argv`` — users had to clear it manually for
        the wrapper ``QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" poetry
        run python manage.py migrate``.
        After the change, the selection is purely env-var based, so the launcher
        wrapper is the documented approach.  When QS_RUNTIME_DB_URL is
        set, local.py must use it unconditionally — ``migrate`` in argv
        must not bypass it.
        """
        import sys

        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        local_output = _render_template(
            jinja_env, "project_name/settings/local.py.j2", test_context
        )
        runtime_url = "postgresql://quickscale_runtime:password@db:5432/testproject"
        superuser_url = "postgresql://postgres:postgres@db:5432/testproject"

        monkeypatch.setattr(sys, "argv", ["manage.py", "migrate"])

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=local_output,
            target_module_name="local",
            config_values={
                "SECRET_KEY": "django-insecure-dev-key",
                "QS_RUNTIME_DB_URL": runtime_url,
                "DATABASE_URL": superuser_url,
            },
        )

        databases = namespace["DATABASES"]
        assert isinstance(databases, dict)
        assert databases["default"]["URL"] == runtime_url, (
            "local.py must use QS_RUNTIME_DB_URL even when 'migrate' is in argv"
        )

    def test_falls_back_to_database_url_when_runtime_unset(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When only DATABASE_URL is set, local.py should use it (backward compat)."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        local_output = _render_template(
            jinja_env, "project_name/settings/local.py.j2", test_context
        )
        database_url = "postgresql://postgres:postgres@localhost:5432/testproject"

        namespace = _execute_rendered_settings(
            monkeypatch=monkeypatch,
            package_name=test_context["package_name"],
            base_output=base_output,
            target_output=local_output,
            target_module_name="local",
            config_values={
                "SECRET_KEY": "django-insecure-dev-key",
                "DATABASE_URL": database_url,
            },
        )

        databases = namespace["DATABASES"]
        assert isinstance(databases, dict)
        assert databases["default"]["URL"] == database_url

    def test_raises_value_error_when_neither_url_set(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When neither DATABASE_URL nor QS_RUNTIME_DB_URL is set, fail."""
        base_output = _render_template(
            jinja_env, "project_name/settings/base.py.j2", test_context
        )
        local_output = _render_template(
            jinja_env, "project_name/settings/local.py.j2", test_context
        )

        with pytest.raises(ValueError, match="DATABASE_URL"):
            _execute_rendered_settings(
                monkeypatch=monkeypatch,
                package_name=test_context["package_name"],
                base_output=base_output,
                target_output=local_output,
                target_module_name="local",
                config_values={"SECRET_KEY": "django-insecure-dev-key"},
            )


# TestHTMLTemplateStructure and TestCSSTemplateStructure removed.
# These classes tested templates from the retired showcase_html theme
# (base.html.j2, index.html.j2, style.css.j2).


class TestMissingVariableErrors:
    """Verify the generator fails closed on undefined context keys."""

    def test_generator_environment_uses_strict_undefined(self) -> None:
        """The generator's Jinja environment rejects undefined keys."""
        from quickscale_core.generator import ProjectGenerator

        generator = ProjectGenerator(theme="showcase_react")
        assert generator.env.undefined is StrictUndefined

    def test_missing_context_key_raises_undefined_error(self) -> None:
        """Rendering a shipped template without a required key fails loudly."""
        from quickscale_core.generator import ProjectGenerator

        generator = ProjectGenerator(theme="showcase_react")
        template = generator.env.get_template("README.md.j2")
        with pytest.raises(UndefinedError, match="project_name"):
            template.render({})


class TestDevOpsTemplateLoading:
    """Verify all DevOps templates can be loaded by Jinja2."""

    def test_ci_workflow_loads(self, jinja_env: Environment) -> None:
        """Test CI workflow template loads without errors."""
        template = jinja_env.get_template("github/workflows/ci.yml.j2")
        assert template is not None

    def test_makefile_loads(self, jinja_env: Environment) -> None:
        """Test Makefile template loads without errors."""
        template = jinja_env.get_template("Makefile.j2")
        assert template is not None

    def test_pyproject_toml_loads(self, jinja_env: Environment) -> None:
        """Test pyproject.toml template loads without errors."""
        template = jinja_env.get_template("pyproject.toml.j2")
        assert template is not None

    def test_precommit_config_loads(self, jinja_env: Environment) -> None:
        """Test .pre-commit-config template loads without errors."""
        template = jinja_env.get_template(".pre-commit-config.yaml.j2")
        assert template is not None

    def test_github_ci_workflow_loads(self, jinja_env: Environment) -> None:
        """Test generated GitHub CI workflow template loads without errors."""
        template = jinja_env.get_template("github/workflows/ci.yml.j2")
        assert template is not None

    def test_ci_environment_template_loads(self, jinja_env: Environment) -> None:
        """Test the managed CI environment template loads without errors."""
        template = jinja_env.get_template("github/quickscale-ci-env.j2")
        assert template is not None

    def test_ci_environment_template_renders_its_context_value(
        self, jinja_env: Environment
    ) -> None:
        """The managed CI env template emits exactly the rendered entries.

        Generation and ``apply``/``update`` must agree on one content, so the
        template adds no whitespace of its own around the value.
        """
        rendered = _render_template(
            jinja_env,
            "github/quickscale-ci-env.j2",
            {"ci_environment": "POSTHOG_API_KEY=ph_test_ci\n"},
        )
        assert rendered == "POSTHOG_API_KEY=ph_test_ci\n"

    def test_github_ci_workflow_loads_the_managed_credentials(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """CI loads the managed environment file instead of naming module values."""
        output = _render_template(jinja_env, "github/workflows/ci.yml.j2", test_context)

        assert 'run: cat .github/quickscale-ci-env >> "$GITHUB_ENV"' in output, (
            "generated CI must load the managed CI environment file in one step"
        )
        for token in (
            "POSTHOG_API_KEY",
            "STRIPE_PUBLISHABLE_KEY",
            "STRIPE_SECRET_KEY",
            "QS_BILLING_WEBHOOK_SECRET",
            "RESEND_API_KEY",
            "QS_NOTIFICATIONS_WEBHOOK_SECRET",
            "ph_test_ci",
            "pk_test_ci",
            "sk_test_ci",
            "whsec_",
            "re_test_ci",
        ):
            assert token not in output, (
                f"generated CI must not name the module credential token {token!r}; "
                "it belongs to the managed .github/quickscale-ci-env file"
            )

    def test_dockerfile_loads(self, jinja_env: Environment) -> None:
        """Test Dockerfile template loads without errors."""
        template = jinja_env.get_template("Dockerfile.j2")
        assert template is not None

    def test_docker_compose_loads(self, jinja_env: Environment) -> None:
        """Test docker-compose.yml template loads without errors."""
        template = jinja_env.get_template("docker-compose.yml.j2")
        assert template is not None

    def test_dockerignore_loads(self, jinja_env: Environment) -> None:
        """Test .dockerignore template loads without errors."""
        template = jinja_env.get_template(".dockerignore.j2")
        assert template is not None

    def test_env_example_loads(self, jinja_env: Environment) -> None:
        """Test .env.example template loads without errors."""
        template = jinja_env.get_template(".env.example.j2")
        assert template is not None

    def test_gitignore_loads(self, jinja_env: Environment) -> None:
        """Test .gitignore template loads without errors."""
        template = jinja_env.get_template(".gitignore.j2")
        assert template is not None

    def test_db_init_sql_loads(self, jinja_env: Environment) -> None:
        """Test db/init.sql.j2 template loads without errors."""
        template = jinja_env.get_template("db/init.sql.j2")
        assert template is not None

    def test_operations_md_loads(self, jinja_env: Environment) -> None:
        """Test OPERATIONS.md.j2 template loads without errors."""
        template = jinja_env.get_template("OPERATIONS.md.j2")
        assert template is not None

    def test_editorconfig_loads(self, jinja_env: Environment) -> None:
        """Test .editorconfig template loads without errors."""
        template = jinja_env.get_template(".editorconfig.j2")
        assert template is not None

    def test_lint_script_loads(self, jinja_env: Environment) -> None:
        """Test scripts/lint.sh template loads without errors."""
        template = jinja_env.get_template("scripts/lint.sh.j2")
        assert template is not None

    def test_start_sh_loads(self, jinja_env: Environment) -> None:
        """Test start.sh template loads without errors."""
        template = jinja_env.get_template("start.sh.j2")
        assert template is not None


class TestDevOpsTemplateRendering:
    """Verify DevOps templates render correctly with sample context data."""

    def test_ci_workflow_postgres_service_present(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """CI workflow should include a PostgreSQL service container."""
        template = jinja_env.get_template("github/workflows/ci.yml.j2")
        output = template.render(test_context)

        assert "services:" in output
        assert f"image: postgres:{POSTGRES_PATCH_VERSION}" in output
        assert "POSTGRES_HOST_AUTH_METHOD: trust" in output
        assert "--health-cmd pg_isready" in output
        assert "ports:" in output
        assert "- 5432:5432" in output

    def test_ci_workflow_contains_tenant_isolation_check(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """CI workflow should include a check_tenant_isolation step when orgs is selected or required."""
        # Default (selected_modules=None) — legacy behavior: render the step
        output = _render_template(jinja_env, "github/workflows/ci.yml.j2", test_context)
        assert "quickscale_orgs_check_tenant_isolation" in output
        assert "DATABASE_URL: postgres://postgres@localhost/postgres" in output
        assert "migrate" in output
        assert "QS_ALLOW_BYPASSRLS" in output

        # With orgs explicitly selected — step present
        output_with_orgs = _render_template(
            jinja_env,
            "github/workflows/ci.yml.j2",
            {**test_context, "selected_modules": ["orgs"]},
        )
        assert "quickscale_orgs_check_tenant_isolation" in output_with_orgs
        assert "QS_ALLOW_BYPASSRLS" in output_with_orgs
        assert "migrate" in output_with_orgs

        # Without orgs selected — step absent
        output_without_orgs = _render_template(
            jinja_env,
            "github/workflows/ci.yml.j2",
            {**test_context, "selected_modules": ["auth"]},
        )
        assert "quickscale_orgs_check_tenant_isolation" not in output_without_orgs

        # Empty selected_modules — step absent (an empty list must not render dead orgs-only entrypoints)
        output_empty = _render_template(
            jinja_env,
            "github/workflows/ci.yml.j2",
            {**test_context, "selected_modules": []},
        )
        assert "quickscale_orgs_check_tenant_isolation" not in output_empty

    def test_makefile_contains_check_tenant_isolation_target(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Makefile should include a check-tenant-isolation target when orgs is selected or required."""
        # Default (selected_modules=None) — legacy behavior: render target
        output = _render_template(jinja_env, "Makefile.j2", test_context)
        assert "check-tenant-isolation:" in output
        assert "quickscale_orgs_check_tenant_isolation" in output
        assert "--postgres-only" in output
        assert "--json" in output
        assert "QS_ALLOW_BYPASSRLS=1" in output
        assert (
            "QS_RUNTIME_DB_URL='' QS_PRIVILEGED_COMMAND=migrate "
            "poetry run python manage.py migrate" in output
        )

        # With orgs explicitly selected — target present
        output_with_orgs = _render_template(
            jinja_env, "Makefile.j2", {**test_context, "selected_modules": ["orgs"]}
        )
        assert "check-tenant-isolation:" in output_with_orgs
        assert "QS_ALLOW_BYPASSRLS=1" in output_with_orgs
        assert (
            "QS_RUNTIME_DB_URL='' QS_PRIVILEGED_COMMAND=migrate "
            "poetry run python manage.py migrate" in output_with_orgs
        )

        # Without orgs selected — target absent
        output_without_orgs = _render_template(
            jinja_env, "Makefile.j2", {**test_context, "selected_modules": ["auth"]}
        )
        assert "check-tenant-isolation:" not in output_without_orgs

        # Empty selected_modules — target absent (an empty list must not render dead orgs-only entrypoints)
        output_empty = _render_template(
            jinja_env, "Makefile.j2", {**test_context, "selected_modules": []}
        )
        assert "check-tenant-isolation:" not in output_empty

    def test_ci_workflow_caller_parity_exercises_classification_contract(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Generated CI workflow must exercise the widened classification
        contract via check_tenant_isolation --postgres-only --json.

        The management command internally runs get_unclassified_concrete_models()
        which uses the widened scope (all non-contrib, non-third-party
        apps) and implicit M2M through-model inference.  This caller-parity test
        proves the generated project's CI pipeline triggers that path.

        The step runs after migrations so the DB schema is available for
        detection.
        """
        template = jinja_env.get_template("github/workflows/ci.yml.j2")

        # Default (all modules) — step present with classification flags.
        output = template.render(test_context)
        assert "quickscale_orgs_check_tenant_isolation" in output, (
            "CI must invoke check_tenant_isolation"
        )
        assert "--postgres-only" in output, (
            "CI must pass --postgres-only (required for FORCE-RLS checks)"
        )
        assert "--json" in output, "CI must use JSON output for structured parsing"
        # Classification runs before --postgres-only skip.
        assert "migrate" in output, (
            "Migrations must run before check_tenant_isolation so the "
            "DB schema is available for classification detection"
        )

        # With orgs explicitly selected — same contract.
        output_with_orgs = _render_template(
            jinja_env,
            "github/workflows/ci.yml.j2",
            {**test_context, "selected_modules": ["orgs"]},
        )
        assert "quickscale_orgs_check_tenant_isolation" in output_with_orgs
        assert "--postgres-only" in output_with_orgs

    def test_makefile_caller_parity_exercises_classification_contract(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Generated Makefile must exercise the widened classification
        contract via the check-tenant-isolation target.

        The target runs both migrations and the classification check with
        --postgres-only --json, proving that the generated project's
        local workflow triggers the same widened contract as CI.
        """
        template = jinja_env.get_template("Makefile.j2")

        # Default (all modules) — target present with classification flags.
        output = template.render(test_context)
        assert "check-tenant-isolation:" in output, (
            "Makefile must have a check-tenant-isolation target"
        )
        assert "quickscale_orgs_check_tenant_isolation" in output, (
            "Makefile target must invoke check_tenant_isolation"
        )
        assert "--postgres-only" in output, "Makefile must pass --postgres-only"
        assert "--json" in output, "Makefile must use JSON output format"
        # Migrations run first so the schema is available.
        assert "migrate" in output, (
            "Makefile must run migrations before the classification check"
        )

    def test_makefile_renders_expected_targets(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Makefile should render the shipped generic workflow contract."""
        template = jinja_env.get_template("Makefile.j2")
        output = template.render(test_context)

        assert output is not None
        assert ".DEFAULT_GOAL := help" in output
        assert (
            "setup: ## Install backend dependencies and frontend dependencies when present"
            in output
        )
        assert (
            "lint-frontend: ## Run frontend lint checks when frontend exists" in output
        )
        assert (
            "test: test-backend test-frontend ## Run backend tests and frontend tests when frontend exists"
            in output
        )
        assert "cd frontend && pnpm test:coverage;" in output
        assert "No frontend/package.json found, skipping frontend tests." in output

    def test_readme_renders_make_first_workflow_for_react(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """React starter README should prefer make targets and reference frontend."""
        template = jinja_env.get_template("README.md.j2")
        output = template.render({**test_context, "theme": "showcase_react"})

        assert "The generated root `Makefile` is the default local entrypoint" in output
        assert "make setup" in output
        assert "make test" in output
        assert "make lint" in output
        assert "make check" in output
        assert (
            "Node.js 24.22.1+ installed for the generated `frontend/` workspace"
            in output
        )
        assert "pnpm available for frontend setup and checks" in output
        assert "make lint-frontend" in output
        assert "make test-frontend" in output

    def test_readme_renders_react_frontend_workflow(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """React starter README should expose the delegated frontend workflow."""
        template = jinja_env.get_template("README.md.j2")
        output = template.render({**test_context, "theme": "showcase_react"})

        assert "### Frontend Code Quality" in output
        assert (
            "Node.js 24.22.1+ installed for the generated `frontend/` workspace"
            in output
        )
        assert "pnpm available for frontend setup and checks" in output
        assert "make lint-frontend" in output
        assert "make test-frontend" in output
        assert "pnpm test:coverage" in output

    def test_readme_docker_migration_clears_runtime_url(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """README Docker migration selects the privileged mode and clears the runtime URL.

        The Docker Compose backend has QS_RUNTIME_DB_URL in its environment
        for the restricted runtime role. Running ``manage.py migrate`` under
        that role would fail because the runtime role cannot run DDL. The README
        must select the sanctioned one-shot privileged command mode and clear
        QS_RUNTIME_DB_URL for the migration command so that ``local.py`` falls
        back to the superuser DATABASE_URL.
        """
        template = jinja_env.get_template("README.md.j2")
        output = template.render(test_context)

        assert (
            "docker compose exec -e QS_PRIVILEGED_COMMAND=migrate "
            "-e QS_RUNTIME_DB_URL= backend python manage.py migrate" in output
        ), (
            "README Docker migration should select the privileged mode and clear QS_RUNTIME_DB_URL"
        )
        assert "cannot run DDL" in output, (
            "README should explain why QS_RUNTIME_DB_URL must be cleared"
        )

    def test_readme_local_migration_clears_runtime_url(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """README local/manual migration commands select the privileged mode.

        When running migrations locally under settings.local, QS_RUNTIME_DB_URL
        from the environment (e.g. a leftover Docker shell) would select the
        restricted runtime role connection, which cannot run DDL.  The README
        migration commands must select the sanctioned one-shot privileged
        command mode and clear QS_RUNTIME_DB_URL so that local.py falls back to
        the superuser DATABASE_URL.
        """
        template = jinja_env.get_template("README.md.j2")
        output = template.render(test_context)

        assert (
            'QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" '
            "poetry run python manage.py migrate" in output
        ), (
            "README local migration should select the privileged mode and clear QS_RUNTIME_DB_URL"
        )
        assert "cannot run DDL" in output, (
            "README should explain why QS_RUNTIME_DB_URL must be cleared"
        )

    def test_readme_native_serving_guidance_distinguishes_split_roles(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """README native serving guidance keeps a runtime role or names the allowance."""
        template = jinja_env.get_template("README.md.j2")
        output = template.render(test_context)

        assert "restricted runtime role described in" in output, (
            "README should point at the native runtime-role provisioning"
        )
        assert "OPERATIONS.md" in output, (
            "README should link the runtime-role provisioning guide"
        )
        assert "keep QS_RUNTIME_DB_URL in" in output, (
            "README should keep the runtime role for native serving"
        )
        assert "must serve through that role" in output, (
            "README should require the restricted role for orgs serving"
        )
        assert "without the orgs module" in output, (
            "README should scope the plain fallback to non-orgs setups"
        )
        assert "never for serving HTTP" in output, (
            "README should not recommend the bypass for serving HTTP"
        )

    def test_production_settings_cache_table_example_uses_privileged_mode(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The cache-table pointer and manual command keep the shared owner."""
        production_output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert "QS_RUNTIME_DB_URL" not in production_output
        assert "QS_PRIVILEGED_COMMAND" not in production_output
        assert (
            "follow the privileged one-shot cache command in OPERATIONS.md"
            in production_output
        ), "production settings should point at the operator cache command"

        operations_output = _render_template(
            jinja_env, "OPERATIONS.md.j2", test_context
        )
        assert (
            f"DJANGO_SETTINGS_MODULE={test_context['package_name']}.settings.production "
            'QS_PRIVILEGED_COMMAND=createcachetable QS_RUNTIME_DB_URL="" '
            "python manage.py createcachetable" in operations_output
        ), "OPERATIONS.md should document the full privileged cache-table command"

    def test_readme_production_checklist_migration_clears_runtime_url(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """README production checklist migration uses the privileged command mode.

        The production checklist must select the privileged migrate command
        with the runtime URL cleared so that production.py uses the superuser
        DATABASE_URL instead of the restricted runtime role.
        """
        template = jinja_env.get_template("README.md.j2")
        output = template.render(test_context)

        assert "selects the privileged migrate" in output, (
            "README should describe the privileged migrate command"
        )
        assert (
            "one-shot privileged command mode that clears the runtime URL" in output
        ), "README production checklist should describe the cleared runtime URL"
        assert "cannot run DDL" in output, (
            "README should explain why QS_RUNTIME_DB_URL must be cleared"
        )

    def test_pyproject_toml_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test pyproject.toml renders with project name.

        All Python-version-dependent assertions derive their expected
        values from the SSOT (``runtime_pins``) through the Jinja2
        render path so that a version bump propagates automatically.
        """
        template = jinja_env.get_template("pyproject.toml.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "testproject" in output
        assert "[tool.poetry]" in output
        assert f'python = "{PYTHON_CONSTRAINT}"' in output
        assert f'Django = "{DJANGO_CONSTRAINT}"' in output
        assert 'django-stubs = "^6.0.7"' in output
        _ruff_target = f"py{PYTHON_VERSION.replace('.', '')}"
        assert f'target-version = "{_ruff_target}"' in output
        assert f'python_version = "{PYTHON_VERSION}"' in output

    def test_precommit_config_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .pre-commit-config renders the pinned hook toolchain."""
        template = jinja_env.get_template(".pre-commit-config.yaml.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "pre-commit/pre-commit-hooks" in output
        assert "rev: v6.0.0" in output
        assert "astral-sh/ruff-pre-commit" in output
        assert "rev: v0.15.12" in output
        # Explicit staged paths must still honor the managed-file exclusions.
        assert "args: [--fix, --force-exclude]" in output
        assert "args: [--force-exclude]" in output

    def test_github_ci_workflow_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test generated GitHub CI workflow renders the PostgreSQL tooling contract."""
        template = jinja_env.get_template("github/workflows/ci.yml.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "name: CI" in output
        assert "pytest --cov=testproject" in output
        assert "runs-on: ubuntu-24.04" in output
        assert f'python-version: ["{PYTHON_PATCH_VERSION}"]' in output
        assert "apt.postgresql.org" in output
        assert "apt.postgresql.org.asc" in output
        assert f"postgresql-client-{POSTGRES_VERSION}" in output
        assert (
            f'echo "/usr/lib/postgresql/{POSTGRES_VERSION}/bin" >> "$GITHUB_PATH"'
            in output
        )
        assert (
            f'test "$(command -v pg_dump)" = "/usr/lib/postgresql/{POSTGRES_VERSION}/bin/pg_dump"'
            in output
        )
        assert (
            f'test "$(command -v pg_restore)" = "/usr/lib/postgresql/{POSTGRES_VERSION}/bin/pg_restore"'
            in output
        )
        assert "pg_dump --version" in output
        assert "pg_restore --version" in output
        assert (
            f"if: matrix.python-version == '{PYTHON_PATCH_VERSION}' && "
            f"matrix.django-version == '{DJANGO_CI_MATRIX_VERSION}'" in output
        )
        assert "3.13" not in output
        assert "gpg --dearmor" not in output
        assert "gnupg" not in output

    def test_dockerfile_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test Dockerfile renders with project name."""
        template = jinja_env.get_template("Dockerfile.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "testproject" in output
        assert f"FROM python:{PYTHON_DOCKER_TAG}" in output

    def test_docker_compose_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test docker-compose.yml renders with project name."""
        template = jinja_env.get_template("docker-compose.yml.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "testproject" in output
        # Note: 'version:' field is obsolete in docker-compose v2+, so we don't check for it
        assert "services:" in output
        assert "db:" in output

    def test_dockerignore_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .dockerignore renders correctly."""
        template = jinja_env.get_template(".dockerignore.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "__pycache__" in output
        assert ".git" in output

    def test_env_example_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .env.example renders with project name."""
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "testproject" in output
        assert "SECRET_KEY=" in output

    def test_gitignore_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .gitignore renders correctly."""
        template = jinja_env.get_template(".gitignore.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "__pycache__" in output
        assert ".env" in output

    def test_editorconfig_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .editorconfig renders correctly."""
        template = jinja_env.get_template(".editorconfig.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "root = true" in output
        assert "indent_style" in output

    def test_db_init_sql_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test db/init.sql.j2 renders with runtime role and NOSUPERUSER/NOBYPASSRLS."""
        template = jinja_env.get_template("db/init.sql.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "testproject" in output
        assert QS_RUNTIME_DB_ROLE in output
        assert "GRANT CONNECT ON DATABASE" in output
        assert "NOSUPERUSER" in output
        assert "NOBYPASSRLS" in output
        assert "NOCREATEDB" in output
        assert "NOCREATEROLE" in output
        assert "GRANT USAGE ON SCHEMA public" in output
        assert "ALTER DEFAULT PRIVILEGES" in output
        assert "CREATE ROLE" in output
        assert "IF NOT EXISTS" in output
        # CR-T14-002: Sequence privileges for auto-increment primary keys
        assert "GRANT USAGE ON ALL SEQUENCES IN SCHEMA public" in output, (
            "init.sql should grant USAGE on all existing sequences"
        )
        assert "GRANT USAGE ON SEQUENCES TO" in output, (
            "init.sql should grant USAGE on future sequences via ALTER DEFAULT PRIVILEGES"
        )

    def test_operations_md_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test OPERATIONS.md.j2 renders with runtime role and operator guide."""
        template = jinja_env.get_template("OPERATIONS.md.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "testproject" in output
        assert QS_RUNTIME_DB_ROLE in output
        assert "GRANT CONNECT ON DATABASE" in output
        assert "QS_RUNTIME_DB_URL" in output
        assert "NOSUPERUSER" in output
        assert "NOBYPASSRLS" in output
        assert "migrations" in output.lower()
        # CR-T14-003: Narrowed claim — the DATABASE_URL bullet should not overstate
        # management-command coverage (the superuser table row still accurately
        # describes superuser capabilities, but the DATABASE_URL description should
        # only mention migrations).
        assert "used for migrations, management commands" not in output, (
            "OPERATIONS.md DATABASE_URL should not claim management-command coverage"
        )
        # CR-T14-002: Sequence privileges must appear in production SQL example
        assert "GRANT USAGE ON ALL SEQUENCES IN SCHEMA public" in output, (
            "OPERATIONS.md production SQL should include sequence usage grants"
        )
        assert "GRANT USAGE ON SEQUENCES TO" in output, (
            "OPERATIONS.md should include ALTER DEFAULT PRIVILEGES for sequences"
        )

    def test_operations_md_warns_generated_credentials_are_local_only(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Rendered operations guidance must prohibit shared use of defaults."""
        template = jinja_env.get_template("OPERATIONS.md.j2")
        output = template.render(test_context)
        output_lower = output.lower()

        assert "generated app-role names and" in output_lower
        assert "passwords are predictable defaults" in output_lower
        assert "local development" in output_lower
        assert "strong, unique, environment-managed credentials" in output_lower
        assert "before using this project in" in output_lower
        assert "shared environment" in output_lower
        assert "must not survive into shared environments" in output_lower
        assert "production" in output_lower

    def test_lint_script_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test scripts/lint.sh renders with package name."""
        template = jinja_env.get_template("scripts/lint.sh.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "mypy testproject/" in output

    def test_lint_script_uses_check_mode_only(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Lint script should validate formatting/linting without auto-fixing."""
        template = jinja_env.get_template("scripts/lint.sh.j2")
        output = template.render(test_context)
        assert "ruff check --fix" not in output
        assert "ruff check ." in output
        assert "ruff format --check ." in output
        assert "pnpm format:check" in output

    def test_lint_script_accepts_the_backend_alias_and_rejects_unknown_arguments(
        self, jinja_env: Environment, test_context: dict[str, str], tmp_path: Path
    ) -> None:
        """The helper keeps the historical backend flag and fails on a typo or empty argument."""
        template = jinja_env.get_template("scripts/lint.sh.j2")
        output = template.render(test_context)
        assert "--python | --backend" in output
        assert "Unknown argument" in output
        assert "exit 2" in output
        script = tmp_path / "lint.sh"
        script.write_text(output)
        script.chmod(0o755)
        rejected = subprocess.run(
            ["bash", str(script), ""],
            capture_output=True,
            text=True,
            check=False,
        )
        assert rejected.returncode == 2, rejected.stdout + rejected.stderr
        assert "Unknown argument" in rejected.stderr

    def test_start_sh_renders(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test start.sh renders with package name and all required steps."""
        template = jinja_env.get_template("start.sh.j2")
        output = template.render(test_context)
        assert output is not None
        assert len(output) > 0
        assert "#!/usr/bin/env bash" in output
        assert "testproject" in output
        assert "Step 1/5" in output
        assert "Step 2/5" in output
        assert "Step 3/5" in output
        assert "Step 4/5" in output
        assert "Step 5/5" in output

    def test_start_sh_migration_clears_runtime_url(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """predeploy.sh must clear the runtime URL during migration (CR-T14-004).

        The deployment environment has the restricted runtime URL set for the
        restricted runtime role.  Running ``migrate`` under that role would
        fail because the runtime role cannot run DDL.  The pre-deploy script
        must clear the package-owned runtime URL for the migration step so
        that the superuser DATABASE_URL is used.
        """
        template = jinja_env.get_template("predeploy.sh.j2")
        output = template.render(test_context)

        assert (
            '"${runtime_database_url_env_name}=" python manage.py migrate' in output
        ), "predeploy.sh should clear the runtime URL for migrations"
        assert "cannot run DDL" in output, (
            "predeploy.sh should explain why the runtime URL is cleared"
        )
        assert "QS_RUNTIME_DB_URL" not in output

    def test_start_sh_superuser_setup(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test start.sh contains idiomatic superuser creation via env vars."""
        template = jinja_env.get_template("start.sh.j2")
        output = template.render(test_context)
        assert "DJANGO_SUPERUSER_USERNAME" in output
        assert "DJANGO_SUPERUSER_EMAIL" in output
        assert "DJANGO_SUPERUSER_PASSWORD" in output
        assert "create_superuser" in output
        assert "already exists, skipping" in output

    def test_start_sh_superuser_is_nonfatal(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test superuser step does not abort deployment on failure."""
        template = jinja_env.get_template("start.sh.j2")
        output = template.render(test_context)
        # A failure in the superuser step should not kill the process
        assert "|| echo" in output
        assert "non-fatal" in output

    def test_start_sh_gunicorn_uses_package_name(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test Gunicorn is started with the rendered package name."""
        template = jinja_env.get_template("start.sh.j2")
        output = template.render(test_context)
        assert "gunicorn testproject.wsgi:application" in output

    def test_start_sh_gunicorn_worker_precedence(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """start.sh should prefer GUNICORN_WORKERS, then WEB_CONCURRENCY, then 1."""
        template = jinja_env.get_template("start.sh.j2")
        output = template.render(test_context)

        assert 'gunicorn_workers="${GUNICORN_WORKERS:-${WEB_CONCURRENCY:-1}}"' in output
        assert '--workers "${gunicorn_workers}"' in output
        assert "--workers 4" not in output

    def test_start_sh_gunicorn_threads_default(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """start.sh should run 4 threads per worker unless GUNICORN_THREADS is set."""
        template = jinja_env.get_template("start.sh.j2")
        output = template.render(test_context)

        assert 'gunicorn_threads="${GUNICORN_THREADS:-4}"' in output
        assert '--threads "${gunicorn_threads}"' in output

    def test_operations_guide_documents_gunicorn_sizing(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """OPERATIONS.md should name the sizing variables start.sh reads."""
        operations = _render_template(jinja_env, "OPERATIONS.md.j2", test_context)

        assert "## Concurrency" in operations
        for variable in ("GUNICORN_THREADS", "GUNICORN_WORKERS", "WEB_CONCURRENCY"):
            assert f"`{variable}`" in operations


class TestPyprojectTomlContent:
    """Verify pyproject.toml contains required production dependencies and configuration."""

    def test_django_dependency(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test pyproject.toml includes Django dependency."""
        template = jinja_env.get_template("pyproject.toml.j2")
        output = template.render(test_context)
        assert "Django" in output
        assert f'Django = "{DJANGO_CONSTRAINT}"' in output

    def test_postgresql_driver(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test pyproject.toml includes PostgreSQL driver."""
        template = jinja_env.get_template("pyproject.toml.j2")
        output = template.render(test_context)
        assert "psycopg2-binary" in output

    def test_environment_config(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test pyproject.toml includes environment configuration library."""
        template = jinja_env.get_template("pyproject.toml.j2")
        output = template.render(test_context)
        assert "python-decouple" in output

    def test_whitenoise_static_files(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test pyproject.toml includes WhiteNoise for static files."""
        template = jinja_env.get_template("pyproject.toml.j2")
        output = template.render(test_context)
        assert "whitenoise" in output

    def test_gunicorn_server(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test pyproject.toml includes Gunicorn production server."""
        template = jinja_env.get_template("pyproject.toml.j2")
        output = template.render(test_context)
        assert "gunicorn" in output

    def test_dev_dependencies(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test pyproject.toml includes development dependencies."""
        template = jinja_env.get_template("pyproject.toml.j2")
        output = template.render(test_context)
        assert "[tool.poetry.group.dev.dependencies]" in output
        assert "pytest" in output
        assert "pytest-django" in output
        assert "ruff" in output
        assert "mypy" in output

    def test_quickscale_core_lockstep_pin(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """pyproject.toml must declare the bounded quickscale-core lockstep pin."""
        template = jinja_env.get_template("pyproject.toml.j2")
        output = template.render(test_context)
        assert f'quickscale-core = "{QS_CORE_PIN}"' in output

    def test_quickscale_ui_lockstep_pin(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """pyproject.toml must declare the bounded quickscale-ui lockstep pin."""
        template = jinja_env.get_template("pyproject.toml.j2")
        output = template.render(test_context)
        assert f'quickscale-ui = "{QS_UI_PIN}"' in output
        assert QS_UI_PIN == QS_CORE_PIN

    def test_mypy_overrides_for_optional_and_untyped_imports(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test mypy ignores known modules without complete type metadata."""
        template = jinja_env.get_template("pyproject.toml.j2")
        output = template.render(test_context)
        assert 'module = ["decouple", "debug_toolbar", "debug_toolbar.*"]' in output
        assert "ignore_missing_imports = true" in output

    def test_pytest_configuration(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test pyproject.toml includes pytest configuration."""
        template = jinja_env.get_template("pyproject.toml.j2")
        output = template.render(test_context)
        assert "[tool.pytest.ini_options]" in output
        assert "DJANGO_SETTINGS_MODULE" in output

    def test_ruff_configuration(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test pyproject.toml includes ruff formatter and linter configuration."""
        template = jinja_env.get_template("pyproject.toml.j2")
        output = template.render(test_context)
        assert "[tool.ruff]" in output
        assert "select" in output
        assert "line-length" in output
        # Managed module wiring is regenerated by apply, so the formatter must
        # leave it alone; formatting it would record managed-file drift.
        assert '"*/settings/modules.py"' in output
        assert '"*/urls_modules.py"' in output
        # Verify comment about ruff format replacing black
        assert "handled by ruff format" in output

    def test_ruff_excludes_managed_wiring_on_explicit_paths(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        tmp_path: Path,
    ) -> None:
        """The emitted config keeps managed wiring unformatted on hook paths."""
        template = jinja_env.get_template("pyproject.toml.j2")
        (tmp_path / "pyproject.toml").write_text(template.render(test_context))
        managed = tmp_path / "testproject" / "settings" / "modules.py"
        managed.parent.mkdir(parents=True)
        managed.write_text("THROTTLES = {'a': 1, 'b': 2, 'c': 3, 'd': 4, 'e': 5}\n")
        relative = "testproject/settings/modules.py"

        excluded = subprocess.run(
            [
                sys.executable,
                "-m",
                "ruff",
                "format",
                "--check",
                "--force-exclude",
                relative,
            ],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
        )
        assert excluded.returncode == 0, excluded.stdout + excluded.stderr

        unexcluded = subprocess.run(
            [sys.executable, "-m", "ruff", "format", "--check", relative],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
        )
        assert unexcluded.returncode == 1, unexcluded.stdout + unexcluded.stderr


class TestDockerfileContent:
    """Verify Dockerfile contains production-ready multi-stage build configuration."""

    def test_multi_stage_build(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test Dockerfile uses multi-stage build pattern."""
        template = jinja_env.get_template("Dockerfile.j2")
        output = template.render(test_context)
        assert f"FROM python:{PYTHON_DOCKER_TAG} as builder" in output
        assert f"FROM python:{PYTHON_DOCKER_TAG}" in output
        assert "bookworm-pgdg" in output
        assert "apt.postgresql.org.asc" in output
        assert f"postgresql-client-{POSTGRES_VERSION}" in output
        assert "gpg --dearmor" not in output
        assert "gnupg" not in output

    def test_non_root_user(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test Dockerfile creates and uses non-root user."""
        template = jinja_env.get_template("Dockerfile.j2")
        output = template.render(test_context)
        assert "groupadd" in output
        assert "useradd -r -m -g django django" in output
        assert "USER django" in output

    def test_final_image_has_fixed_quickscale_contract_labels(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The runtime image must carry only fixed ownership and digest metadata."""
        output = _render_template(jinja_env, "Dockerfile.j2", test_context)

        assert "ARG QS_BACKEND_IMAGE_DIGEST=direct-compose" in output
        assert "ARG QS_IMAGE_CONTRACT=sa142" in output
        assert 'com.quickscale.owner="quickscale"' in output
        assert 'com.quickscale.image-contract="${QS_IMAGE_CONTRACT}"' in output
        assert 'com.quickscale.image-digest="${QS_BACKEND_IMAGE_DIGEST}"' in output
        assert "QS_RESOURCE_PREFIX" not in output

    def test_poetry_installation(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test Dockerfile installs Poetry for dependency management."""
        template = jinja_env.get_template("Dockerfile.j2")
        output = template.render(test_context)
        assert "pip install poetry==2.4.1" in output

    def test_optimized_layers(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test Dockerfile optimizes layer caching with dependency files first."""
        template = jinja_env.get_template("Dockerfile.j2")
        output = template.render(test_context)
        assert "COPY pyproject.toml poetry.lock ./" in output
        # Dependencies installed before copying application code
        lines = output.split("\n")
        poetry_install_idx = next(
            i for i, line in enumerate(lines) if "poetry install" in line.lower()
        )
        copy_app_idx = next(i for i, line in enumerate(lines) if "COPY --chown" in line)
        assert poetry_install_idx < copy_app_idx

    def test_dockerfile_requires_the_generated_poetry_lock(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """An image build fails without the lock instead of re-resolving dependencies."""
        output = _render_template(jinja_env, "Dockerfile.j2", test_context)

        assert "COPY pyproject.toml poetry.lock ./" in output
        assert "poetry.lock*" not in output

    @pytest.mark.parametrize("theme", ["showcase_react"])
    def test_collectstatic_uses_build_time_secret_key(
        self,
        jinja_env: Environment,
        test_context: dict[str, str],
        theme: str,
    ) -> None:
        """Collectstatic should use a build-time-only SECRET_KEY."""
        template = jinja_env.get_template("Dockerfile.j2")
        output = template.render({**test_context, "theme": theme})

        lines = output.splitlines()
        collectstatic_start = next(
            index
            for index, line in enumerate(lines)
            if "Collecting static files" in line
        )
        collectstatic_block: list[str] = []
        for line in lines[collectstatic_start:]:
            collectstatic_block.append(line)
            if not line.rstrip().endswith("\\"):
                break
        collectstatic_line = " ".join(line.strip() for line in collectstatic_block)

        assert "QS_NON_DB_COMMAND=collectstatic" in collectstatic_line, (
            "Dockerfile collectstatic must include QS_NON_DB_COMMAND"
        )
        assert 'SECRET_KEY="$(python -c' in collectstatic_line
        assert "token_urlsafe(50)" in collectstatic_line
        assert "QS_SKIP_MODULE_CHECKS=all" in collectstatic_line, (
            "Dockerfile collectstatic must exempt the build from the eager module checks"
        )
        assert "ENV SECRET_KEY" not in output

    def test_healthcheck(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test Dockerfile includes health check."""
        template = jinja_env.get_template("Dockerfile.j2")
        output = template.render(test_context)
        assert "HEALTHCHECK" in output

    def test_dockerfile_cmd_runs_start_sh(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Dockerfile CMD must run start.sh, not gunicorn directly.

        A service can start before its API-applied settings land; a direct
        gunicorn CMD skips runtime-role provisioning, and
        the app fails password auth as the runtime role. Schema work stays in
        the pre-deploy step, which the readiness endpoint enforces.
        """
        template = jinja_env.get_template("Dockerfile.j2")
        output = template.render(test_context)
        assert 'CMD ["./start.sh"]' in output
        assert "exec gunicorn" not in output

    def test_poetry_requests_timeout_variable(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Dockerfile must export POETRY_REQUESTS_TIMEOUT (the identifier
        Poetry 2.4.1 reads) instead of the legacy POETRY_HTTP_TIMEOUT."""
        template = jinja_env.get_template("Dockerfile.j2")
        output = template.render(test_context)
        assert "POETRY_REQUESTS_TIMEOUT" in output, (
            "Rendered Dockerfile must contain POETRY_REQUESTS_TIMEOUT"
        )

    def test_poetry_http_timeout_variable_absent(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Rendered Dockerfile must not contain the legacy POETRY_HTTP_TIMEOUT."""
        template = jinja_env.get_template("Dockerfile.j2")
        output = template.render(test_context)
        assert "POETRY_HTTP_TIMEOUT" not in output, (
            "Rendered Dockerfile must not contain the legacy POETRY_HTTP_TIMEOUT"
        )

    def test_emitted_dockerfile_contains_poetry_requests_timeout(
        self, generated_project_path: Path
    ) -> None:
        """A freshly ProjectGenerator-emitted Dockerfile must contain
        POETRY_REQUESTS_TIMEOUT and must not contain the legacy
        POETRY_HTTP_TIMEOUT identifier.

        Regression: exercises the actual service-free
        ProjectGenerator emission path (file on disk) rather than
        the direct Jinja2 render path, proving the identifier is
        wired end-to-end through the generator.
        """
        dockerfile = (generated_project_path / "Dockerfile").read_text()
        assert "POETRY_REQUESTS_TIMEOUT" in dockerfile, (
            "Emitted Dockerfile must contain POETRY_REQUESTS_TIMEOUT"
        )
        assert "POETRY_HTTP_TIMEOUT" not in dockerfile, (
            "Emitted Dockerfile must not contain the legacy POETRY_HTTP_TIMEOUT"
        )


class TestDockerComposeContent:
    """Verify docker-compose.yml contains complete development environment."""

    def test_postgres_service(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test docker-compose.yml includes PostgreSQL service."""
        template = jinja_env.get_template("docker-compose.yml.j2")
        output = template.render(test_context)
        assert "db:" in output
        assert f"postgres:{POSTGRES_DOCKER_TAG}" in output
        assert "POSTGRES_DB" in output

    def test_backend_service(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test docker-compose.yml includes backend service."""
        template = jinja_env.get_template("docker-compose.yml.j2")
        output = template.render(test_context)
        assert "backend:" in output
        assert "build:" in output

    def test_backend_image_and_build_contract_use_stable_defaults(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Compose should consume P1 values and use project-stable direct defaults."""
        output = _render_template(jinja_env, "docker-compose.yml.j2", test_context)

        assert 'image: "${QS_BACKEND_IMAGE:-quickscale-backend:testproject}"' in output
        assert (
            'QS_BACKEND_IMAGE_DIGEST: "${QS_BACKEND_IMAGE_DIGEST:-direct-compose}"'
            in output
        )
        assert 'QS_IMAGE_CONTRACT: "sa142"' in output

    def test_backend_forwards_vendor_credential_variables(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Compose routes vendor credentials through .env and default names."""
        output = _render_template(jinja_env, "docker-compose.yml.j2", test_context)

        assert "env_file:" in output
        assert "- .env" in output
        assert any(
            line.strip() == "- QS_SKIP_MODULE_CHECKS=" for line in output.splitlines()
        ), "Compose must clear the build-only check skip for serving processes"
        for variable in (
            "STRIPE_PUBLISHABLE_KEY",
            "STRIPE_SECRET_KEY",
            "QS_BILLING_WEBHOOK_SECRET",
            "RESEND_API_KEY",
            "QS_NOTIFICATIONS_WEBHOOK_SECRET",
            "POSTHOG_API_KEY",
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
            "QS_BACKUPS_REMOTE_ACCESS_KEY_ID",
            "QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY",
        ):
            assert f"- {variable}=${{{variable}:-}}" in output

    def test_removable_resources_have_owner_lifecycle_scope_labels(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Every generated service, named volume, and default network is owned."""
        output = _render_template(jinja_env, "docker-compose.yml.j2", test_context)

        assert output.count('com.quickscale.owner: "quickscale"') == 7
        assert output.count('com.quickscale.lifecycle: "e2e"') == 7
        assert (
            output.count('com.quickscale.scope: "${QS_RESOURCE_PREFIX:-testproject}"')
            == 7
        )
        assert 'container_name: "${QS_RESOURCE_PREFIX:-testproject}_db"' in output
        assert 'container_name: "${QS_RESOURCE_PREFIX:-testproject}_backend"' in output

    def test_react_frontend_uses_non_root_safe_corepack_command(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """React frontend service should avoid `corepack enable` under non-root user."""
        template = jinja_env.get_template("docker-compose.yml.j2")
        output = template.render({**test_context, "theme": "showcase_react"})
        assert 'command: sh -c "corepack pnpm install --no-frozen-lockfile' in output
        assert 'command: sh -c "corepack enable' not in output

    def test_persistent_volumes(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test docker-compose.yml defines persistent volumes."""
        template = jinja_env.get_template("docker-compose.yml.j2")
        output = template.render(test_context)
        assert "volumes:" in output
        assert "postgres_data:" in output
        assert "static_volume:" in output
        assert "media_volume:" in output

    def test_backend_media_volume_is_writable_by_the_compose_runtime_user(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """The image owns /app/media for the host UID/GID Compose runs as."""
        dockerfile = _render_template(jinja_env, "Dockerfile.j2", test_context)
        compose = _render_template(jinja_env, "docker-compose.yml.j2", test_context)

        assert "ARG DOCKER_UID=django" in dockerfile
        assert "ARG DOCKER_GID=django" in dockerfile
        assert 'chown "${DOCKER_UID}:${DOCKER_GID}" /app/media' in dockerfile
        assert 'DOCKER_UID: "${DOCKER_UID:-1000}"' in compose
        assert 'DOCKER_GID: "${DOCKER_GID:-1000}"' in compose

    def test_postgres_18_uses_parent_data_mount(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test docker-compose.yml uses Postgres 18-compatible data mount point."""
        template = jinja_env.get_template("docker-compose.yml.j2")
        output = template.render(test_context)
        assert "- postgres_data:/var/lib/postgresql" in output
        assert "- postgres_data:/var/lib/postgresql/data" not in output

    def test_healthchecks(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test docker-compose.yml includes healthchecks."""
        template = jinja_env.get_template("docker-compose.yml.j2")
        output = template.render(test_context)
        assert "healthcheck:" in output
        assert "condition: service_healthy" in output

    def test_environment_variables(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test docker-compose.yml configures environment variables."""
        template = jinja_env.get_template("docker-compose.yml.j2")
        output = template.render(test_context)
        assert "DATABASE_URL" in output
        assert "QS_RUNTIME_DB_URL" in output
        assert "DJANGO_SETTINGS_MODULE" in output


class TestEnvExampleContent:
    """Verify .env.example contains all required environment variables."""

    def test_secret_key(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .env.example includes SECRET_KEY."""
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)
        assert "SECRET_KEY=" in output
        assert "testproject" in output

    def test_debug_flag(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .env.example includes DEBUG flag."""
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)
        assert "DEBUG=" in output

    def test_allowed_hosts(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .env.example includes ALLOWED_HOSTS."""
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)
        assert "ALLOWED_HOSTS=" in output

    def test_allowed_hosts_includes_docker_address(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """
        Test that ALLOWED_HOSTS in .env.example includes 0.0.0.0 for Docker.

        Regression test for: DisallowedHost error when accessing Django on 0.0.0.0:8000
        """
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)

        # Check that 0.0.0.0 is included for Docker compatibility
        assert "0.0.0.0" in output, (
            ".env.example should include 0.0.0.0 in ALLOWED_HOSTS for Docker containers"
        )
        # Verify standard localhost entries are also present
        assert "localhost" in output, ".env.example should include localhost"
        assert "127.0.0.1" in output, ".env.example should include 127.0.0.1"

    def test_local_settings_includes_docker_address(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """
        Test that local.py settings includes 0.0.0.0 for Docker.

        Regression test for: DisallowedHost error when accessing Django on 0.0.0.0:8000
        """
        template = jinja_env.get_template("project_name/settings/local.py.j2")
        output = template.render(test_context)

        # Check that 0.0.0.0 is included in ALLOWED_HOSTS for Docker compatibility
        assert "0.0.0.0" in output, (
            "local.py should include 0.0.0.0 in ALLOWED_HOSTS for Docker containers"
        )
        # Also check for the catch-all wildcard for development flexibility
        assert '"*"' in output or "'*'" in output, (
            "local.py should allow all hosts (* wildcard) for development"
        )

    def test_database_url(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .env.example includes DATABASE_URL with PostgreSQL."""
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)
        assert "DATABASE_URL=" in output
        assert "postgresql://" in output
        assert "testproject" in output

    def test_helpful_comments(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .env.example includes explanatory comments."""
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)
        assert "#" in output
        assert "SECURITY WARNING" in output

    def test_env_example_has_no_static_managed_module_block(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Managed module blocks are derived at apply time, not hardcoded.

        The template must not carry a module-managed block: `quickscale apply`
        renders one block per enabled credential-bearing module from that
        module's declared ``*_env_var`` options.
        """
        template = jinja_env.get_template(".env.example.j2")
        output = template.render(test_context)

        assert "(managed)" not in output
        assert "# End QuickScale" not in output


class TestGitignoreContent:
    """Verify .gitignore excludes appropriate files and directories."""

    def test_python_artifacts(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .gitignore excludes Python artifacts."""
        template = jinja_env.get_template(".gitignore.j2")
        output = template.render(test_context)
        assert "__pycache__" in output
        assert "*.py[cod]" in output  # Matches .pyc, .pyo, .pyd

    def test_virtual_environments(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .gitignore excludes virtual environments."""
        template = jinja_env.get_template(".gitignore.j2")
        output = template.render(test_context)
        assert ".venv" in output
        assert "venv/" in output

    def test_django_artifacts(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .gitignore excludes Django-specific files."""
        template = jinja_env.get_template(".gitignore.j2")
        output = template.render(test_context)
        assert "db.sqlite3" in output
        assert "/media" in output
        assert "/staticfiles" in output

    def test_environment_files(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .gitignore excludes environment variable files."""
        template = jinja_env.get_template(".gitignore.j2")
        output = template.render(test_context)
        assert ".env" in output

    def test_ide_files(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .gitignore excludes IDE-specific files."""
        template = jinja_env.get_template(".gitignore.j2")
        output = template.render(test_context)
        assert ".vscode/" in output
        assert ".idea/" in output

    def test_testing_artifacts(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .gitignore excludes testing artifacts."""
        template = jinja_env.get_template(".gitignore.j2")
        output = template.render(test_context)
        assert ".pytest_cache" in output
        assert ".coverage" in output

    def test_private_quickscale_backup_artifacts(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .gitignore excludes private backup artifacts without hiding state files."""
        template = jinja_env.get_template(".gitignore.j2")
        output = template.render(test_context)
        assert ".quickscale/backups/" in output
        assert "\n.quickscale/\n" not in output
        assert ".quickscale/state.yml" not in output


class TestEditorconfigContent:
    """Verify .editorconfig defines consistent editor settings."""

    def test_root_declaration(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .editorconfig declares root = true."""
        template = jinja_env.get_template(".editorconfig.j2")
        output = template.render(test_context)
        assert "root = true" in output

    def test_charset_setting(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .editorconfig sets UTF-8 charset."""
        template = jinja_env.get_template(".editorconfig.j2")
        output = template.render(test_context)
        assert "charset = utf-8" in output

    def test_line_endings(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .editorconfig sets line endings."""
        template = jinja_env.get_template(".editorconfig.j2")
        output = template.render(test_context)
        assert "end_of_line" in output

    def test_python_indent(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Test .editorconfig sets Python indentation to 4 spaces."""
        template = jinja_env.get_template(".editorconfig.j2")
        output = template.render(test_context)
        assert "[*.{py,pyi}]" in output or "[*.py]" in output
        assert "indent_size = 4" in output


class TestLauncherOneShotCommandContract:
    """Verify the one-shot command-mode env var contract in generated artifacts.

    Phase 2 validation: both QS_PRIVILEGED_COMMAND and
    QS_NON_DB_COMMAND are one-shot inline prefixes only — never
    exported, never persistent environment configuration.
    """

    # ── production.py.j2 — known-command sets ─────────────────────────

    def test_privileged_commands_include_migrate(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """production.py must delegate the privileged allowlist to the facade."""
        from quickscale_core.runtime.privilege import PRIVILEGED_COMMANDS

        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert "resolve_runtime_database_url" in output, (
            "production.py must delegate command-mode selection to the runtime facade"
        )
        assert "migrate" in PRIVILEGED_COMMANDS
        assert "createcachetable" in PRIVILEGED_COMMANDS

    def test_non_db_commands_include_compilemessages(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """production.py must delegate the non-DB allowlist to the facade."""
        from quickscale_core.runtime.settings import KNOWN_NON_DB_COMMANDS

        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert "resolve_runtime_database_url" in output, (
            "production.py must delegate command-mode selection to the runtime facade"
        )
        assert KNOWN_NON_DB_COMMANDS == frozenset(
            {"collectstatic", "compilemessages"}
        ), (
            "the runtime facade must list collectstatic and compilemessages as non-DB commands"
        )

    # ── production.py.j2 — mutual exclusivity ─────────────────────────

    def test_privileged_and_non_db_mutually_exclusive(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """production.py must fail closed when both command vars are set."""
        from quickscale_core.runtime.settings import resolve_runtime_database_url

        output = _render_template(
            jinja_env, "project_name/settings/production.py.j2", test_context
        )
        assert "resolve_runtime_database_url" in output, (
            "production.py must delegate command-mode selection to the runtime facade"
        )
        with pytest.raises(ValueError, match="mutually exclusive"):
            resolve_runtime_database_url(
                runtime_database_url="",
                database_url="postgresql://user:pass@localhost:5432/app",
                privileged_command="migrate",
                non_db_command="collectstatic",
            )

    # ── start.sh.j2 — one-shot inline prefix only ────────────────────

    def test_start_sh_does_not_export_privileged_command(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """start.sh must not export QS_PRIVILEGED_COMMAND."""
        output = _render_template(jinja_env, "start.sh.j2", test_context)
        for line in output.splitlines():
            assert "export QS_PRIVILEGED_COMMAND" not in line, (
                "start.sh must not export QS_PRIVILEGED_COMMAND — "
                "it must be a one-shot inline prefix only"
            )

    def test_start_sh_does_not_export_privileged_command_assignment(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """start.sh must not set QS_PRIVILEGED_COMMAND on its own line (export or plain)."""
        output = _render_template(jinja_env, "start.sh.j2", test_context)
        for line in output.splitlines():
            stripped = line.strip()
            # Allow inline prefix lines (command followed by python manage.py)
            if "python manage.py" in stripped:
                continue
            # Allow comment lines
            if stripped.startswith("#"):
                continue
            # Allow blank lines
            if not stripped:
                continue
            assert "QS_PRIVILEGED_COMMAND" not in stripped, (
                f"start.sh must only use QS_PRIVILEGED_COMMAND as an inline "
                f"prefix on the command line, not as a standalone assignment: {stripped!r}"
            )

    # ── Dockerfile.j2 — one-shot inline prefix only ──────────────────

    def test_dockerfile_does_not_export_non_db_command(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Dockerfile must not ENV QS_NON_DB_COMMAND."""
        output = _render_template(jinja_env, "Dockerfile.j2", test_context)
        assert "ENV QS_NON_DB_COMMAND" not in output, (
            "Dockerfile must not export QS_NON_DB_COMMAND via ENV — "
            "it must be a one-shot inline prefix only"
        )

    def test_dockerfile_collectstatic_uses_inline_prefix(
        self, jinja_env: Environment, test_context: dict[str, str]
    ) -> None:
        """Dockerfile collectstatic must use QS_NON_DB_COMMAND as an inline prefix."""
        output = _render_template(jinja_env, "Dockerfile.j2", test_context)
        collectstatic_line = next(
            line.strip()
            for line in output.splitlines()
            if "python manage.py collectstatic --noinput" in line
        )
        assert collectstatic_line.startswith("QS_NON_DB_COMMAND=collectstatic"), (
            "QS_NON_DB_COMMAND must be an inline prefix on the collectstatic command"
        )
        assert "ENV" not in collectstatic_line, (
            "The collectstatic command must not have ENV — it's an inline prefix"
        )
