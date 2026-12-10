"""The Railway deploy preflight refuses every retired environment name.

The startup guard refuses any present retired name in every Django process.
The deploy preflight reuses that map on the live Railway variable map, so a
deploy cannot mutate the service and then fail at predeploy.  These tests pin
both the rejection and the accepting control, and that no variable write
happens first.
"""

from __future__ import annotations

from unittest.mock import patch

import click
import pytest

from quickscale_cli.commands._deploy_service_config import (
    _configure_env_vars_step,
    _refuse_retired_service_variables,
)


class TestRefuseRetiredServiceVariables:
    """The preflight refuses the guard's names before any remote mutation."""

    def test_refuses_a_retired_module_name(self) -> None:
        with pytest.raises(click.ClickException, match="QUICKSCALE_BILLING_ENABLED"):
            _refuse_retired_service_variables({"QUICKSCALE_BILLING_ENABLED": "true"})

    def test_refuses_a_retired_core_name_beside_current_names(self) -> None:
        """A current name never excuses a leftover old name."""
        with pytest.raises(click.ClickException, match="QUICKSCALE_DEBUG"):
            _refuse_retired_service_variables(
                {
                    "QS_RUNTIME_DB_URL": "postgresql://runtime",
                    "QUICKSCALE_DEBUG": "1",
                }
            )

    def test_refuses_a_retired_name_the_old_check_did_not_know(self) -> None:
        with pytest.raises(click.ClickException, match="QUICKSCALE_ENVIRONMENT"):
            _refuse_retired_service_variables({"QUICKSCALE_ENVIRONMENT": "production"})

    def test_accepts_current_names(self) -> None:
        _refuse_retired_service_variables(
            {
                "DATABASE_URL": "postgresql://database",
                "QS_RUNTIME_DB_URL": "postgresql://runtime",
                "QS_RUNTIME_DB_PASSWORD": "secret",
                "QS_ORGS_MODE": "saas",
                "QS_BACKUPS_ENABLED": "true",
            }
        )

    def test_empty_service_passes(self) -> None:
        _refuse_retired_service_variables(None)
        _refuse_retired_service_variables({})

    def test_configure_env_vars_refuses_before_any_variable_write(self) -> None:
        with (
            patch(
                "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
            ) as batch_write,
            patch(
                "quickscale_cli.utils._railway_project.generate_django_secret_key",
                return_value="secret-key",
            ),
        ):
            with pytest.raises(click.ClickException, match="QUICKSCALE_ENVIRONMENT"):
                _configure_env_vars_step(
                    "myapp",
                    None,
                    "Postgres",
                    {"QUICKSCALE_ENVIRONMENT": "production"},
                )

        batch_write.assert_not_called()
