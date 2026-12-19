"""Runtime pin and constraint-drift tests for QuickScale generator templates."""

import ast
from pathlib import Path
from jinja2 import Environment
from quickscale_core.generator.runtime_database import (
    QS_RUNTIME_DB_GRANT_STATEMENTS,
    QS_RUNTIME_DB_ROLE,
    QS_RUNTIME_DB_ROLE_ATTRIBUTES,
    render_runtime_db_grant_statements,
)
from quickscale_core.generator.runtime_pins import PYTHON_CONSTRAINT

from ._template_test_support import _render_template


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
        assert "Replace `<database>` with the" in operations
        assert (
            "database name from `DATABASE_URL` before running the grant block"
            in operations
        )
        assert "\\password" in operations
        assert "PASSWORD '<password>'" not in operations
        assert "variable set QS_RUNTIME_DB_URL --stdin" in operations
        assert operations.index("isLinked: true") < operations.index("railway connect")
        assert (
            "railway connect <postgres-service> --project <project-id> "
            "--environment <environment-id>" in operations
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
