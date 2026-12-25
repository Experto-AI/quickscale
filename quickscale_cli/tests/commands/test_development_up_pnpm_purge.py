"""Launch-model preparation for the frontend service's pnpm install.

A host-installed frontend `node_modules` bind-mounted into the frontend
container records the host pnpm store, while the container's own store
differs, so pnpm purges and reinstalls it — and aborts with
ERR_PNPM_ABORTED_REMOVE_MODULES_DIR_NO_TTY when no TTY confirms the
removal. The launch carries `CI=true` in the frozen model's frontend
environment (pnpm's own confirmation signal) so existing projects start
without editing their Compose file.
"""

import json
from unittest.mock import Mock, patch

from quickscale_cli.commands._development_up import (
    _run_docker_compose_up,
    _with_frontend_pnpm_purge_confirmation,
)

_OLD_FRONTEND_COMMAND = [
    "sh",
    "-c",
    "corepack pnpm install --no-frozen-lockfile --config.fetch-retries=5"
    " && corepack pnpm run build && corepack pnpm run dev --host 0.0.0.0",
]


def _model(frontend: dict) -> dict:
    return {
        "name": "carau-web",
        "services": {
            "frontend": frontend,
            "backend": {"environment": {"PORT": "8000"}},
        },
    }


def _old_frontend() -> dict:
    return {
        "command": list(_OLD_FRONTEND_COMMAND),
        "environment": {"HOME": "/tmp", "QS_FRONTEND_HOST_PORT": "5173"},
    }


class TestFrontendPnpmPurgeConfirmation:
    """The frozen launch model confirms the purge without touching the project."""

    def test_old_compose_command_gains_ci_in_the_launch_model(self):
        """A pre-existing scaffold's model gains CI=true; its command is kept."""
        prepared = json.loads(
            _with_frontend_pnpm_purge_confirmation(json.dumps(_model(_old_frontend())))
        )

        frontend = prepared["services"]["frontend"]
        assert frontend["environment"] == {
            "HOME": "/tmp",
            "QS_FRONTEND_HOST_PORT": "5173",
            "CI": "true",
        }
        assert frontend["command"] == _OLD_FRONTEND_COMMAND
        assert prepared["services"]["backend"] == {"environment": {"PORT": "8000"}}

    def test_existing_ci_entry_keeps_the_model_unchanged(self):
        """A project that already sets CI keeps its value and its exact model."""
        frontend = _old_frontend()
        frontend["environment"]["CI"] = "false"
        model_json = json.dumps(_model(frontend))

        assert _with_frontend_pnpm_purge_confirmation(model_json) == model_json

    def test_command_with_purge_flag_keeps_the_model_unchanged(self):
        """A command already confirming the purge needs no environment entry."""
        frontend = _old_frontend()
        frontend["command"] = [
            "sh",
            "-c",
            "corepack pnpm install --config.confirm-modules-purge=false"
            " && corepack pnpm run dev --host 0.0.0.0",
        ]
        model_json = json.dumps(_model(frontend))

        assert _with_frontend_pnpm_purge_confirmation(model_json) == model_json

    def test_command_merely_naming_the_setting_still_gains_ci(self):
        """Echoing the setting name is not a flag; the override still applies."""
        frontend = _old_frontend()
        frontend["command"] = [
            "sh",
            "-c",
            "echo No confirm-modules-purge setting supplied"
            " && corepack pnpm install --no-frozen-lockfile",
        ]

        prepared = json.loads(
            _with_frontend_pnpm_purge_confirmation(json.dumps(_model(frontend)))
        )

        assert prepared["services"]["frontend"]["environment"]["CI"] == "true"

    def test_missing_frontend_environment_gains_a_ci_only_environment(self):
        """A frontend service without environment gets exactly the CI entry."""
        frontend = _old_frontend()
        del frontend["environment"]

        prepared = json.loads(
            _with_frontend_pnpm_purge_confirmation(json.dumps(_model(frontend)))
        )

        assert prepared["services"]["frontend"]["environment"] == {"CI": "true"}

    def test_list_environment_gains_a_ci_entry(self):
        """A list-form environment keeps its entries and gains CI=true."""
        frontend = _old_frontend()
        frontend["environment"] = ["HOME=/tmp"]

        prepared = json.loads(
            _with_frontend_pnpm_purge_confirmation(json.dumps(_model(frontend)))
        )

        assert prepared["services"]["frontend"]["environment"] == [
            "HOME=/tmp",
            "CI=true",
        ]

    def test_model_without_frontend_service_is_unchanged(self):
        """A Compose model with no frontend service is returned byte-identical."""
        model_json = json.dumps({"services": {"backend": {"image": "backend"}}})

        assert _with_frontend_pnpm_purge_confirmation(model_json) == model_json

    def test_unparseable_model_is_returned_unchanged(self):
        """An invalid model stays Compose's error to report, not this helper's."""
        assert _with_frontend_pnpm_purge_confirmation("not json") == "not json"

    def test_supplementary_unicode_survives_serialization(self):
        """A supplementary-plane value stays literal for Compose's YAML parser."""
        frontend = _old_frontend()
        frontend["environment"]["QS_FRONTEND_ORIGIN"] = "https://𠮷.example"
        model_json = json.dumps(_model(frontend))

        prepared = _with_frontend_pnpm_purge_confirmation(model_json)

        assert "𠮷" in prepared
        environment = json.loads(prepared)["services"]["frontend"]["environment"]
        assert environment["QS_FRONTEND_ORIGIN"] == "https://𠮷.example"
        assert environment["CI"] == "true"

    @patch("quickscale_cli.commands._development_up.subprocess.run")
    def test_compose_up_feeds_the_prepared_model_on_stdin(self, mock_run, monkeypatch):
        """`quickscale up` launches the prepared model, not the raw resolved one."""
        monkeypatch.delenv("QS_VERIFY_COMPOSE_PROJECT", raising=False)
        mock_run.return_value = Mock(returncode=0)
        model_json = json.dumps(_model(_old_frontend()))

        _run_docker_compose_up(
            ["docker", "compose"],
            build=False,
            no_cache=False,
            config_json=model_json,
        )

        launched = json.loads(mock_run.call_args.kwargs["input"])
        assert launched["services"]["frontend"]["environment"]["CI"] == "true"
        assert launched["services"]["frontend"]["command"] == _OLD_FRONTEND_COMMAND
