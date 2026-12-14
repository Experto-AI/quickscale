"""Tenant-isolation classification control for the kit's budget model."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path


_REPO_ROOT = Path(__file__).resolve().parents[2]
_MODULES_ROOT = _REPO_ROOT / "quickscale_modules"
_KIT_SOURCE = Path(__file__).resolve().parents[1] / "src"

_SCRIPT = """
import json
import os
from io import StringIO

import django

os.environ["DJANGO_SETTINGS_MODULE"] = "reporting_tenancy_settings"
django.setup()

from django.core.management import call_command
from django.core.management.base import CommandError
from quickscale_modules_orgs.tenancy import (
    get_unclassified_concrete_models,
    has_tenant_excluded_marker,
)
from quickscale_ui.models import ClientReportBudget

assert has_tenant_excluded_marker(ClientReportBudget)
assert ClientReportBudget not in get_unclassified_concrete_models()
output = StringIO()
call_command(
    "quickscale_orgs_check_tenant_isolation",
    "--postgres-only",
    "--json",
    stdout=output,
)
assert json.loads(output.getvalue())["status"] == "skip"

ClientReportBudget.tenant_excluded = None
assert ClientReportBudget in get_unclassified_concrete_models()
try:
    call_command(
        "quickscale_orgs_check_tenant_isolation",
        "--postgres-only",
        "--json",
        stdout=StringIO(),
    )
except CommandError:
    pass
else:
    raise AssertionError("an unclassified kit model must fail the tenant check")
print("tenant classification ok")
"""


def test_kit_budget_model_is_excluded_from_tenant_isolation(
    tmp_path: Path,
) -> None:
    (tmp_path / "reporting_tenancy_settings.py").write_text(
        textwrap.dedent(
            f"""
            from pathlib import Path

            from quickscale_core.testing.settings import module_settings_schema

            SECRET_KEY = "reporting-tenancy-test-secret"
            USE_TZ = True
            DATABASES = {{
                "default": {{
                    "ENGINE": "django.db.backends.sqlite3",
                    "NAME": ":memory:",
                }}
            }}
            INSTALLED_APPS = [
                "django.contrib.auth",
                "django.contrib.contenttypes",
                "quickscale_modules_orgs",
                "quickscale_ui",
            ]
            MIDDLEWARE = []
            ROOT_URLCONF = "quickscale_ui.urls"
            MODULES_ROOT = {str(_MODULES_ROOT)!r}
            MODULE_SETTINGS_SCHEMA = module_settings_schema(
                Path(MODULES_ROOT), "orgs"
            )
            QS_ORGS_ENABLED = True
            QS_ORGS_MODE = "solo"
            QS_ORGS_INVITE_RATE_LIMIT = "20/day"
            QS_ORGS_PENDING_INVITATION_LIMIT = 50
            QS_ORGS_ORGANIZATIONS_PER_PAGE = 50
            """
        ),
        encoding="utf-8",
    )
    environment = dict(os.environ)
    environment["DJANGO_SETTINGS_MODULE"] = "reporting_tenancy_settings"
    environment["PYTHONPATH"] = os.pathsep.join(
        [
            str(tmp_path),
            str(_KIT_SOURCE),
            str(_REPO_ROOT / "quickscale_core" / "src"),
            environment.get("PYTHONPATH", ""),
        ]
    ).rstrip(os.pathsep)
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [sys.executable, "-c", _SCRIPT],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        env=environment,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, (
        f"tenant classification control failed:\nstdout: {result.stdout}\n"
        f"stderr: {result.stderr}"
    )
