"""Browser proof that untouched optional form fields submit as empty strings.

The generated React form renderer seeds every field with ``''``.  A
non-required field left untouched must still submit: the forms API accepts a
blank optional value and stores it as ``''``.  This fixture drives the real
generated React shell in Chromium against a generated Django project, submits
a form with only its required field filled, and inspects the POST body the
browser actually sent.

Runs under ``@pytest.mark.e2e`` because it generates, installs, migrates and
serves a project, and therefore runs from ``make test-e2e`` rather than the
unit lane.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import textwrap
from pathlib import Path
from typing import Any

import pytest
import yaml

from quickscale_core.utils.poetry_env import build_isolated_poetry_env
from test_generated_project_runtime import (
    REPO_ROOT,
    _copytree_for_generated_project_smoke,
    _find_free_port,
    _install_project_dependencies,
    _run_migrations,
    _start_dev_server,
    _stop_server,
    _local_lockstep_wheel,
    _wait_for_server,
    _write_postgres_test_settings,
)

pytestmark = pytest.mark.e2e

FORM_SLUG = "optional-fields"
SUCCESS_MESSAGE = "Thanks from the optional-field fixture."

SEED_FORM_SCRIPT = textwrap.dedent(
    f"""
    from quickscale_modules_forms.models import Form, FormField
    from quickscale_modules_orgs.current_org import org_scope
    from quickscale_modules_orgs.models import Organization

    system_org = Organization.objects.get_system_org()
    with org_scope(system_org):
        form = Form.objects.create(
            organization=system_org,
            title="Optional fields",
            slug="{FORM_SLUG}",
            success_message="{SUCCESS_MESSAGE}",
        )
        fields = [
            ("full_name", "text", "Full name", True, 1, {{}}),
            ("email", "email", "Email", False, 2, {{}}),
            ("website", "url", "Website", False, 3, {{}}),
            ("code", "text", "Code", False, 4, {{"min_length": 2, "regex": "^[a-z]+$"}}),
        ]
        for name, field_type, label, required, order, rules in fields:
            FormField.objects.create(
                form=form,
                organization=system_org,
                name=name,
                field_type=field_type,
                label=label,
                required=required,
                order=order,
                validation_rules=rules,
            )
    print("seeded")
    """
)


def _build_frontend(project_path: Path) -> None:
    """Install and build the generated React frontend once."""
    frontend_path = project_path / "frontend"
    for command in (
        ["pnpm", "install", "--frozen-lockfile"],
        ["pnpm", "build"],
    ):
        result = subprocess.run(
            command,
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=600,
        )
        assert result.returncode == 0, (
            f"{' '.join(command)} failed in the generated frontend:\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )


def _seed_form(project_path: Path, project_name: str) -> None:
    """Create the required-plus-optional form through Django's ORM."""
    result = subprocess.run(
        ["poetry", "run", "python", "manage.py", "shell", "-c", SEED_FORM_SCRIPT],
        cwd=project_path,
        capture_output=True,
        text=True,
        timeout=120,
        env=build_isolated_poetry_env(
            {
                "DJANGO_SETTINGS_MODULE": f"{project_name}.settings.test_smoke",
                "QS_ALLOW_BYPASSRLS": "1",
            }
        ),
    )
    assert result.returncode == 0, (
        "Seeding the blank-optional form failed:\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )


def _submitted_payload(
    page: Any,
    base_url: str,
) -> dict[str, Any]:
    """Fill only the required field and capture the API request the browser sends."""
    page.goto(f"{base_url}/forms/{FORM_SLUG}/", wait_until="domcontentloaded")
    page.get_by_label("Full name").wait_for(timeout=30_000)
    page.get_by_label("Full name").fill("Alice")
    with page.expect_response(
        lambda response: (
            f"/forms/api/{FORM_SLUG}/submit/" in response.url
            and response.request.method == "POST"
        ),
        timeout=30_000,
    ) as response_info:
        page.get_by_role("button", name="Submit").click()
    response = response_info.value
    assert response.status in (200, 201), (
        f"Form submit failed with HTTP {response.status}: {response.text()}"
    )
    return json.loads(response.request.post_data or "{}")


def test_untouched_optional_fields_submit_from_the_browser(
    tmp_path: Path,
    postgres_url: str,
    playwright: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Empty optional email/URL/min-length/regex fields reach the API in Chromium."""
    from quickscale_cli.commands.module_config import (
        default_module_config_from_manifest,
    )
    from quickscale_cli.utils._dependency_sync_ops import (
        sync_project_module_dependencies,
    )
    from quickscale_cli.utils.module_wiring_manager import regenerate_managed_wiring
    from quickscale_core.generator import ProjectGenerator

    try:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
    except Exception as exc:  # pragma: no cover - environment guard
        pytest.skip(f"Playwright browser is unavailable: {exc}")

    project_name = "runtime_forms_blank_optional"
    project_path = tmp_path / project_name
    ProjectGenerator(theme="showcase_react").generate(project_name, project_path)

    module_config = {
        name: default_module_config_from_manifest(name)
        for name in ("auth", "orgs", "notifications", "analytics", "forms")
    }
    for module_name in module_config:
        _copytree_for_generated_project_smoke(
            REPO_ROOT / "quickscale_modules" / module_name,
            project_path / "modules" / module_name,
        )
    (project_path / "quickscale.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": project_name,
                    "package": project_name,
                    "theme": "showcase_react",
                },
                "docker": {"start": False},
                "modules": {
                    name: dict(options) for name, options in module_config.items()
                },
            },
            sort_keys=False,
        )
    )

    # The embedded modules declare the unpublished quickscale-ui kit, so the
    # sync must resolve both lockstep pins from the local wheels, exactly as a
    # development install does.
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    for package in ("quickscale_core", "quickscale_ui"):
        wheel = _local_lockstep_wheel(package)
        shutil.copy2(wheel, wheelhouse / wheel.name)
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    sync_project_module_dependencies(project_path, module_config)
    wiring_ok, wiring_message = regenerate_managed_wiring(project_path)
    assert wiring_ok, f"regenerate_managed_wiring failed: {wiring_message}"

    _install_project_dependencies(project_path)
    _write_postgres_test_settings(project_path, project_name, postgres_url)
    settings_path = project_path / project_name / "settings" / "test_smoke.py"
    # Serve the built React assets from STATICFILES_DIRS without collectstatic.
    settings_path.write_text(
        settings_path.read_text(encoding="utf-8") + "\nDEBUG = True\n"
    )

    vendor_environment = {
        "QS_ALLOW_BYPASSRLS": "1",
        "POSTHOG_API_KEY": "ph_test_blank_optional",
        "QS_NOTIFICATIONS_WEBHOOK_SECRET": ("whsec_YWFhYWFhYWFhYWFhYWFhYQ=="),
    }
    previous_environment = {key: os.environ.get(key) for key in vendor_environment}
    os.environ.update(vendor_environment)
    server_process: subprocess.Popen[str] | None = None
    page = None
    try:
        _run_migrations(project_path, project_name)
        _seed_form(project_path, project_name)
        _build_frontend(project_path)

        server_port = _find_free_port()
        server_process = _start_dev_server(project_path, project_name, server_port)
        _wait_for_server(
            f"http://localhost:{server_port}",
            timeout=30,
            server_process=server_process,
        )

        page = browser.new_page()
        base_url = f"http://localhost:{server_port}"
        payload = _submitted_payload(page, base_url)

        assert payload == {
            "full_name": "Alice",
            "email": "",
            "website": "",
            "code": "",
            "_hp_name": "",
        }, f"the browser submitted {payload!r} instead of blank optional values"
        page.get_by_text(SUCCESS_MESSAGE).wait_for(timeout=15_000)
    finally:
        if page is not None:
            page.close()
        browser.close()
        if server_process is not None:
            _stop_server(server_process)
        for key, previous in previous_environment.items():
            if previous is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = previous
