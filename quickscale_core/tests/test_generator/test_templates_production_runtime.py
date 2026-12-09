"""Production runtime-settings tests for QuickScale generator templates."""

import pytest
from jinja2 import Environment

from ._template_test_support import _execute_rendered_settings, _render_template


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
