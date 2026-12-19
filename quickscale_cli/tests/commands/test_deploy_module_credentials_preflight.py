"""The Railway deploy refuses a service the serving process could not boot on.

An enabled module whose vendor credential is empty fails its startup check,
and production serving refuses container-local media. On Railway both
surface only as a pre-deploy crash loop, one module per failed build, so the
deploy names every gap, with the command that closes it, before any upload.
"""

from __future__ import annotations

import click
import pytest

from quickscale_cli.commands._deploy_service_config import (
    _module_credential_variables,
    _refuse_unbootable_service_configuration,
)
from quickscale_cli.utils._railway_api import RailwayLink

_S3_STORAGE = {"backend": "s3", "public_base_url": "https://media.example.com"}

_LINK = RailwayLink(
    project_id="project-id",
    environment_id="environment-id",
    environment_name="production",
    environment_is_fork=False,
    service_id="service-id",
    service_name="myapp",
)


class TestModuleCredentialVariables:
    def test_enabled_modules_name_their_declared_credentials(self) -> None:
        required = _module_credential_variables(
            {"analytics": {}, "notifications": {}, "blog": {}}
        )

        assert ("analytics", "POSTHOG_API_KEY") in required
        assert ("notifications", "RESEND_API_KEY") in required
        assert all(module != "blog" for module, _variable in required)

    def test_a_disabled_module_needs_no_credential(self) -> None:
        assert _module_credential_variables({"analytics": {"enabled": False}}) == []

    def test_a_renamed_env_var_option_is_followed(self) -> None:
        required = _module_credential_variables(
            {"analytics": {"posthog_api_key_env_var": "EXPERTO_POSTHOG_KEY"}}
        )

        assert required == [("analytics", "EXPERTO_POSTHOG_KEY")]


class TestRefuseUnbootableServiceConfiguration:
    def test_names_every_missing_credential_at_once(self) -> None:
        with pytest.raises(click.ClickException) as excinfo:
            _refuse_unbootable_service_configuration(
                "myapp",
                {"analytics": {}, "notifications": {}, "storage": _S3_STORAGE},
                {"RESEND_API_KEY": "re_live"},
                link=_LINK,
            )

        message = excinfo.value.message
        assert "POSTHOG_API_KEY (analytics)" in message
        assert "QS_NOTIFICATIONS_WEBHOOK_SECRET (notifications)" in message
        assert "RESEND_API_KEY (" not in message
        assert (
            "railway variable set POSTHOG_API_KEY --stdin --project project-id "
            "--environment environment-id --service service-id --skip-deploys"
            in message
        )
        assert "re_live" not in message

    def test_a_blank_value_counts_as_missing(self) -> None:
        with pytest.raises(click.ClickException, match="POSTHOG_API_KEY"):
            _refuse_unbootable_service_configuration(
                "myapp",
                {"analytics": {}, "storage": _S3_STORAGE},
                {"POSTHOG_API_KEY": "  "},
                link=_LINK,
            )

    def test_local_media_needs_the_allowance(self) -> None:
        with pytest.raises(click.ClickException, match="QS_ALLOW_LOCAL_MEDIA=1"):
            _refuse_unbootable_service_configuration(
                "myapp", {"storage": {"backend": "local"}}, {}, link=_LINK
            )

    def test_a_project_without_storage_serves_local_media(self) -> None:
        with pytest.raises(click.ClickException, match="container-local storage"):
            _refuse_unbootable_service_configuration("myapp", {}, {}, link=_LINK)

    @pytest.mark.parametrize("value", ["1", "True", "yes", "on"])
    def test_the_allowance_accepts_settings_true_values(self, value: str) -> None:
        _refuse_unbootable_service_configuration(
            "myapp",
            {"storage": {"backend": "local"}},
            {"QS_ALLOW_LOCAL_MEDIA": value},
            link=_LINK,
        )

    def test_a_bootable_service_passes(self) -> None:
        _refuse_unbootable_service_configuration(
            "myapp",
            {"analytics": {}, "storage": _S3_STORAGE},
            {"POSTHOG_API_KEY": "phc_live"},
            link=_LINK,
        )
