#!/usr/bin/env python3
"""
Private sibling: the hosted PostgreSQL projection for ``sync_ci_gate_jobs``.

A hosted gate whose registry metadata names a ``postgres_profile`` executes
database work, so the generator renders the same PostgreSQL 18 service block
and ``hosted-setup`` step the repository's other hosted stations declare.  The
facade imports these names; the projection and CLI siblings import the
defining names directly.
"""

from __future__ import annotations

from typing import Any

from _sync_ci_gate_core import GeneratorError

#: The service a profile-bearing hosted gate declares.  It matches the other
#: service-backed workflow stations: the helper's hosted-setup provisions its
#: databases into this server.
_POSTGRES_SERVICE: dict[str, Any] = {
    "image": "postgres:18.6",
    "env": {"POSTGRES_HOST_AUTH_METHOD": "trust"},
    "options": (
        "--health-cmd pg_isready --health-interval 10s --health-timeout 5s --health-retries 5"
    ),
    "ports": ["5432:5432"],
}


def _render_postgres_service() -> str:
    """Return the service block a profile-bearing hosted gate declares."""
    return (
        "    services:\n"
        "      postgres:\n"
        "        image: postgres:18.6\n"
        "        env:\n"
        "          POSTGRES_HOST_AUTH_METHOD: trust\n"
        "        options: >-\n"
        "          --health-cmd pg_isready\n"
        "          --health-interval 10s\n"
        "          --health-timeout 5s\n"
        "          --health-retries 5\n"
        "        ports:\n"
        "          - 5432:5432\n"
    )


def _validate_provision_step(step: dict[str, Any], job_id: str, profile: str) -> None:
    """Require the exact hosted PostgreSQL provisioning step."""
    # A plain YAML scalar carries no trailing newline; the existing hosted
    # stations declare their provisioning command the same way.
    expected = {
        "name": f"Provision hosted PostgreSQL {profile} profile",
        "run": f"scripts/provision_ci_postgres.sh hosted-setup --profile {profile}",
    }
    if step != expected:
        raise GeneratorError(f"ci.yml: jobs.{job_id} PostgreSQL provisioning step drifted")


def _validate_postgres_service(job: dict[str, Any], job_id: str, profile: str | None) -> None:
    """Require the service-backed job shape to match its registry profile."""
    if profile is None:
        if "services" in job:
            raise GeneratorError(
                f"ci.yml: jobs.{job_id} declares a service with no hosted postgres_profile"
            )
        return
    services = job.get("services")
    if not isinstance(services, dict) or services != {"postgres": _POSTGRES_SERVICE}:
        raise GeneratorError(f"ci.yml: jobs.{job_id} PostgreSQL service drifted")
