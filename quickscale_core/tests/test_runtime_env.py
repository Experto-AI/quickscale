"""Contract tests for the generated launchers' and settings' env owner.

``quickscale_core.runtime.env`` owns every QuickScale environment name a
generated launcher or settings module reads, so a rename is a package change.
The tests pin the names, the decouple-backed readers, the launcher report and
the Django-free import the launchers rely on.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable

import pytest

from quickscale_core.runtime.env import (
    PREDEPLOY_LAUNCHER_ENV_VARS,
    SITE_BASE_URL_ENV_VAR,
    START_LAUNCHER_ENV_VARS,
    allow_local_media,
    frontend_host_port,
    frontend_origin,
    launcher_env_vars,
    main,
    non_db_command,
    privileged_command,
    runtime_database_role,
    runtime_database_url,
)


class RecordingReader:
    """A ``python-decouple`` ``config`` stand-in that records each lookup."""

    def __init__(self, values: dict[str, object] | None = None) -> None:
        self.values = values or {}
        self.calls: list[tuple[str, object, Callable[[object], object] | None]] = []

    def __call__(
        self,
        key: str,
        default: object = None,
        cast: Callable[[object], object] | None = None,
    ) -> object:
        self.calls.append((key, default, cast))
        value = self.values.get(key, default)
        return cast(value) if cast is not None else value


def test_runtime_database_url_reads_the_package_owned_name() -> None:
    reader = RecordingReader({"QS_RUNTIME_DB_URL": "postgresql://runtime/db"})

    assert runtime_database_url(reader) == "postgresql://runtime/db"
    assert reader.calls == [("QS_RUNTIME_DB_URL", None, None)]


def test_runtime_database_url_defaults_to_none() -> None:
    assert runtime_database_url(RecordingReader()) is None


def test_runtime_database_role_keeps_the_generated_default() -> None:
    reader = RecordingReader()

    assert runtime_database_role(reader, "quickscale_runtime") == "quickscale_runtime"
    assert reader.calls == [("QS_RUNTIME_DB_ROLE", "quickscale_runtime", None)]


def test_allow_local_media_casts_the_allowance() -> None:
    reader = RecordingReader({"QS_ALLOW_LOCAL_MEDIA": "1"})

    assert allow_local_media(reader) is True
    assert reader.calls == [("QS_ALLOW_LOCAL_MEDIA", False, bool)]


def test_site_base_url_env_var_is_the_package_owned_name() -> None:
    assert SITE_BASE_URL_ENV_VAR == "QS_SITE_BASE_URL"


def test_frontend_values_keep_the_documented_defaults() -> None:
    reader = RecordingReader()

    assert frontend_host_port(reader) == "5173"
    assert frontend_origin(reader) == ""
    assert [call[0] for call in reader.calls] == [
        "QS_FRONTEND_HOST_PORT",
        "QS_FRONTEND_ORIGIN",
    ]


def test_command_selectors_come_from_the_privilege_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")
    monkeypatch.delenv("QS_NON_DB_COMMAND", raising=False)

    assert privileged_command() == "migrate"
    assert non_db_command() == ""

    monkeypatch.delenv("QS_PRIVILEGED_COMMAND")
    monkeypatch.setenv("QS_NON_DB_COMMAND", "collectstatic")

    assert privileged_command() == ""
    assert non_db_command() == "collectstatic"


def test_launcher_env_vars_pin_each_launcher() -> None:
    assert launcher_env_vars("start") == START_LAUNCHER_ENV_VARS
    assert launcher_env_vars("predeploy") == PREDEPLOY_LAUNCHER_ENV_VARS
    assert "QS_RUNTIME_DB_URL" in launcher_env_vars("start")
    assert "QS_RUNTIME_DB_URL" not in launcher_env_vars("predeploy")


def test_launcher_env_vars_reject_an_unknown_launcher() -> None:
    with pytest.raises(ValueError, match="Unknown generated launcher 'worker'"):
        launcher_env_vars("worker")


def test_cli_prints_the_launcher_names(capsys: pytest.CaptureFixture[str]) -> None:
    """The launcher asks this entry point for the package-owned name list."""
    assert main(["launcher-env", "start"]) == 0
    assert capsys.readouterr().out.strip() == " ".join(START_LAUNCHER_ENV_VARS)

    assert main(["launcher-env", "predeploy"]) == 0
    assert capsys.readouterr().out.strip() == " ".join(PREDEPLOY_LAUNCHER_ENV_VARS)


def test_cli_prints_the_runtime_url_name(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["runtime-url-name"]) == 0
    assert capsys.readouterr().out.strip() == "QS_RUNTIME_DB_URL"


def test_cli_rejects_an_unknown_launcher(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["launcher-env", "worker"]) == 2
    assert "Unknown generated launcher 'worker'" in capsys.readouterr().err


def test_cli_rejects_usage(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["worker"]) == 2
    assert "usage: python -m quickscale_core.runtime.env" in capsys.readouterr().err


def test_runtime_env_import_stays_django_free() -> None:
    """A generated launcher calls this module before settings are importable."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys\n"
                "import quickscale_core.runtime.env\n"
                "print('django.conf' in sys.modules)\n"
            ),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert result.stdout.strip() == "False"
