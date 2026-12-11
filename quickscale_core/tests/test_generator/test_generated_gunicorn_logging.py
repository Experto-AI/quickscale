"""The generated Gunicorn config routes access output through the shared log policy."""

from __future__ import annotations

from contextlib import contextmanager, redirect_stdout
from datetime import timedelta
import io
import json
import logging
from pathlib import Path
import runpy
from types import SimpleNamespace
from typing import Any

from jinja2 import Environment, FileSystemLoader

import quickscale_core
from quickscale_core.runtime.settings import JsonFormatter

_TEMPLATE_DIR = (
    Path(quickscale_core.__file__).resolve().parent / "generator" / "templates"
)
_ACCESS_FORMAT = "%(m)s %(U)s %(s)s %(b)s %(L)s %(h)s"
_TOKEN = "2f6e6f2e-7f0a-4e0a-8a3e-1c2b3d4e5f60"


def _render(tmp_path: Path) -> dict[str, Any]:
    """Render the generated config and execute it the way Gunicorn loads it."""
    environment = Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        keep_trailing_newline=True,
    )
    content = environment.get_template("gunicorn.conf.py.j2").render()
    config_path = tmp_path / "gunicorn.conf.py"
    config_path.write_text(content, encoding="utf-8")
    return runpy.run_path(str(config_path))


def _config(access_log_format: str) -> SimpleNamespace:
    """Return the subset of Gunicorn's config object ``Logger.setup`` reads."""
    return SimpleNamespace(
        access_log_format=access_log_format,
        accesslog="-",
        capture_output=False,
        disable_redirect_access_to_syslog=True,
        errorlog="-",
        group=0,
        logconfig=None,
        logconfig_dict=None,
        logconfig_json=None,
        loglevel="info",
        proc_name="test",
        syslog=False,
        user=0,
    )


@contextmanager
def _isolated_gunicorn_loggers() -> Any:
    """Snapshot Gunicorn logger state and restore it, even on failure."""
    loggers = [
        logging.getLogger("gunicorn.access"),
        logging.getLogger("gunicorn.error"),
    ]
    state = [
        (logger, list(logger.handlers), logger.level, logger.propagate, logger.disabled)
        for logger in loggers
    ]
    try:
        for logger in loggers:
            logger.handlers = []
        yield
    finally:
        for logger, handlers, level, propagate, disabled in state:
            logger.handlers = handlers
            logger.setLevel(level)
            logger.propagate = propagate
            logger.disabled = disabled


class _Response:
    """Minimal response surface Gunicorn's access atoms read."""

    status = "200 OK"
    sent = 0
    headers: dict[str, str] = {}


class _Request:
    """Minimal request surface Gunicorn's access atoms read."""

    headers: dict[str, str] = {}


def _environ() -> dict[str, str]:
    """Return a request environment carrying sensitive target material."""
    return {
        "REMOTE_ADDR": "203.0.113.7",
        "REQUEST_METHOD": "GET",
        "RAW_URI": f"/accounts/confirm/{_TOKEN}/?token=secret",
        "PATH_INFO": f"/accounts/confirm/{_TOKEN}/",
        "QUERY_STRING": "token=secret",
        "SERVER_PROTOCOL": "HTTP/1.1",
        "HTTP_REFERER": "https://app.example/private/referrer",
    }


def test_access_output_uses_the_shared_json_policy(tmp_path: Path) -> None:
    """An access record is JSON, keeps bounded route data and leaks no target."""
    namespace = _render(tmp_path)
    assert namespace["access_log_format"] == _ACCESS_FORMAT

    output = io.StringIO()
    with _isolated_gunicorn_loggers(), redirect_stdout(output):
        access_logger = namespace["logger_class"](_config(_ACCESS_FORMAT))
        access_logger.access(
            _Response(),
            _Request(),
            _environ(),
            timedelta(microseconds=1234),
        )

    line = output.getvalue().strip()
    payload = json.loads(line)

    assert set(payload) == {
        "correlation_id",
        "level",
        "logger",
        "message",
        "module",
        "timestamp",
    }
    assert payload["level"] == "INFO"
    assert payload["logger"] == "gunicorn.access"
    assert payload["message"] == (
        "GET /accounts/confirm/<redacted>/ 200 0 0.001234 203.0.113.7"
    )

    # The token-shaped path segment, query string, email-address shape and
    # referrer never reach the emitted line.
    assert _TOKEN not in line
    assert "secret" not in line
    assert "referrer" not in line
    assert "app.example" not in line


def test_access_output_redacts_every_supported_uuid_form(tmp_path: Path) -> None:
    """A UUID is redacted even when every hex character is one class only."""
    namespace = _render(tmp_path)
    tokens = (
        "12345678-1234-4234-8234-123456789012",
        "12345678123442348234123456789012",
        "deadbeef-dead-beef-dead-beefdeadbeef",
    )
    for token in tokens:
        output = io.StringIO()
        environ = {
            **_environ(),
            "PATH_INFO": f"/identifiers/{token}/",
            "RAW_URI": f"/identifiers/{token}/",
        }
        with _isolated_gunicorn_loggers(), redirect_stdout(output):
            access_logger = namespace["logger_class"](_config(_ACCESS_FORMAT))
            access_logger.access(
                _Response(), _Request(), environ, timedelta(microseconds=1)
            )
        line = output.getvalue()
        assert token not in line
        assert "/identifiers/<redacted>/" in line


def test_every_access_sink_receives_the_shared_formatter(tmp_path: Path) -> None:
    """A handler attached before setup is rebound to the shared formatter."""
    namespace = _render(tmp_path)
    extra_output = io.StringIO()
    extra_handler = logging.StreamHandler(extra_output)
    with _isolated_gunicorn_loggers():
        logging.getLogger("gunicorn.access").addHandler(extra_handler)
        with redirect_stdout(io.StringIO()):
            namespace["logger_class"](_config(_ACCESS_FORMAT))
        assert isinstance(extra_handler.formatter, JsonFormatter)
