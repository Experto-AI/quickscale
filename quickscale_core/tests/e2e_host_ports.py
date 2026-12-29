"""Shared app/frontend host-port selection for the E2E lanes.

Both the core full-workflow lane and the installed-wheel lifecycle lane
build a generated project whose Compose stack publishes an app port and a
frontend host port.  The runner may reserve a pair per xdist worker
through the ``_GW<n>``-suffixed variables, or one lane pair through
``_QS_E2E_APP_PORT``/``_QS_E2E_FRONTEND_PORT``; otherwise each port comes
from the caller's free-port finder and the pair always differs, so an
occupied generated-default frontend port (5173) cannot fail a lane that
never asked for it.
"""

from __future__ import annotations

import os
from collections.abc import Callable


def _reserved_port(prefix: str) -> str | None:
    """Return the runner's port for this xdist worker, failing closed when missing."""
    worker = os.environ.get("PYTEST_XDIST_WORKER", "gw0").upper()
    worker_port = os.environ.get(f"{prefix}_{worker}")
    if worker_port:
        return worker_port
    if any(key.startswith(f"{prefix}_GW") for key in os.environ):
        raise RuntimeError(
            f"no {prefix.lower()} reservation for pytest-xdist worker {worker.lower()!r}; "
            "the E2E runner allocated a different worker set"
        )
    return os.environ.get(prefix)


def _e2e_host_ports(find_free_port: Callable[[], int]) -> tuple[int, int]:
    """Return distinct parent-reserved app/frontend ports for one E2E lane."""
    app_port = int(_reserved_port("_QS_E2E_APP_PORT") or find_free_port())
    configured_frontend_port = _reserved_port("_QS_E2E_FRONTEND_PORT")
    frontend_port = int(configured_frontend_port or find_free_port())
    if configured_frontend_port and frontend_port == app_port:
        raise ValueError("_QS_E2E_FRONTEND_PORT must differ from _QS_E2E_APP_PORT")
    while frontend_port == app_port:
        frontend_port = find_free_port()
    return app_port, frontend_port
