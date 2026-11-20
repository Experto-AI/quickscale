"""Contract tests for the serving-process maintenance-credential boundary.

The generated serving launcher declares ``QS_SERVING_PROCESS=1`` for the web
worker; an explicitly scoped operator job declares ``QS_MAINTENANCE_JOB``.  The
DR resolver and the backups admin dispatch consume this one decision before
they read a credential source.
"""

from __future__ import annotations

import pytest

from quickscale_core.runtime.privilege import (
    MAINTENANCE_JOB_ENV_VAR,
    SERVING_PROCESS_ENV_VAR,
    MaintenanceCredentialError,
    maintenance_credentials_available,
    maintenance_job_selected,
    mark_maintenance_job,
    require_maintenance_credentials,
    serving_process_selected,
)


@pytest.fixture(autouse=True)
def _clear_credential_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep each test's scope independent of the caller's environment."""
    # ``delenv`` records no undo for an absent key, so set an empty value: it
    # records the caller's original value and restores it after direct writes.
    for name in (SERVING_PROCESS_ENV_VAR, MAINTENANCE_JOB_ENV_VAR):
        monkeypatch.setenv(name, "")


class TestCredentialScope:
    def test_an_ordinary_process_has_maintenance_credentials(self) -> None:
        assert serving_process_selected() is False
        assert maintenance_job_selected() is False
        assert maintenance_credentials_available() is True

    @pytest.mark.parametrize("value", ["1"])
    def test_the_serving_selector_removes_maintenance_credentials(
        self,
        monkeypatch: pytest.MonkeyPatch,
        value: str,
    ) -> None:
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, value)

        assert serving_process_selected() is True
        assert maintenance_credentials_available() is False

    @pytest.mark.parametrize("value", ["", "0", "true", "yes"])
    def test_an_unsupported_serving_value_is_not_the_serving_selector(
        self,
        monkeypatch: pytest.MonkeyPatch,
        value: str,
    ) -> None:
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, value)

        assert serving_process_selected() is False
        assert maintenance_credentials_available() is True

    def test_a_job_label_does_not_override_the_serving_selector(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")
        monkeypatch.setenv(MAINTENANCE_JOB_ENV_VAR, "restore")

        assert maintenance_job_selected() is True
        assert maintenance_credentials_available() is False

    @pytest.mark.parametrize("value", ["", "   "])
    def test_a_blank_job_name_is_not_a_scope(
        self,
        monkeypatch: pytest.MonkeyPatch,
        value: str,
    ) -> None:
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")
        monkeypatch.setenv(MAINTENANCE_JOB_ENV_VAR, value)

        assert maintenance_job_selected() is False
        assert maintenance_credentials_available() is False

    def test_mark_maintenance_job_labels_this_process(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        mark_maintenance_job("backups-create")

        assert maintenance_job_selected() is True
        assert maintenance_credentials_available() is True

    def test_mark_maintenance_job_does_not_override_the_serving_selector(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")
        mark_maintenance_job("backups-create")

        assert maintenance_credentials_available() is False
        with pytest.raises(MaintenanceCredentialError, match="serving web service"):
            require_maintenance_credentials("Backup capture")

    @pytest.mark.parametrize("job", ["", "   "])
    def test_mark_maintenance_job_requires_a_name(self, job: str) -> None:
        with pytest.raises(ValueError, match="non-empty scope name"):
            mark_maintenance_job(job)


class TestRequireMaintenanceCredentials:
    def test_an_operator_process_passes(self) -> None:
        require_maintenance_credentials("Backup capture")

    def test_the_serving_process_is_refused_with_guidance(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")

        with pytest.raises(MaintenanceCredentialError) as failure:
            require_maintenance_credentials("Backup restore")

        message = str(failure.value)
        assert "Backup restore" in message
        assert "serving web service" in message
        assert MAINTENANCE_JOB_ENV_VAR in message

    def test_a_job_label_does_not_pass_inside_the_serving_environment(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")
        monkeypatch.setenv(MAINTENANCE_JOB_ENV_VAR, "restore")

        with pytest.raises(MaintenanceCredentialError, match="serving web service"):
            require_maintenance_credentials("Backup restore")
