"""Browser proof that the generated Playwright checks catch real regressions.

Generates a fresh ``showcase_react`` project with the auth, billing,
notifications, orgs and social modules embedded, builds its frontend, migrates
an empty PostgreSQL database, and serves it under the Django development server
and the Vite stylesheet server.  The generated ``pnpm test:e2e`` suite must
pass there; then each generated check is seeded with one fault and must fail:

* JS-off content: the installed social module's empty-state title moves behind
  client-side JavaScript.
* JS-off links: an installed module page's content link becomes JS-inserted.
* JS-on: a page raises an uncaught exception.
* assets: a stylesheet URL returns 404.

The suite also proves the runtime module gating: with billing enabled the
generated checks visit ``/billing/pricing/``; with billing disabled they skip
it without requesting the unmounted URL.

Runs under ``@pytest.mark.e2e`` because it generates, embeds modules, installs,
migrates and serves a project plus a Node toolchain, so it runs from
``make test-e2e`` rather than the unit lane.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import time
import urllib.request

import pytest
import yaml

from quickscale_core.utils.poetry_env import build_isolated_poetry_env
from test_e2e_full_workflow import _is_network_failure
from test_generated_project_runtime import (
    REPO_ROOT,
    _copytree_for_generated_project_smoke,
    _install_project_dependencies,
    _local_lockstep_wheel,
    _run_migrations,
    _write_postgres_test_settings,
)

pytestmark = pytest.mark.e2e

PLAYWRIGHT_SPEC = "e2e/public-pages.spec.ts"
JS_OFF_GREP = "without JavaScript"
LINK_GREP = "keeps its links in the HTML"
JS_ON_GREP = "raises no page or console errors"
ASSET_GREP = "loads every script and stylesheet"
AUTH_LINK_GREP = "/accounts/login/ keeps its links in the HTML"
BILLING_GREP = "/billing/pricing/"

MODULE_NAMES = ("auth", "billing", "notifications", "orgs", "social")

SOCIAL_EMPTY_MARKER = '{% translate "Ready for the first link" %}'
SOCIAL_EMPTY_SEED = (
    '<span id="seeded-js-only"></span>\n'
    "  <script>\n"
    "    document.getElementById('seeded-js-only').textContent =\n"
    "      'Ready for the first link';\n"
    "  </script>"
)
AUTH_LINK = (
    '<a class="underline underline-offset-4" '
    "href=\"{% url 'account_signup' %}\">Create one now</a>"
)
AUTH_LINK_JS_ONLY_SEED = (
    '<span id="seeded-auth-link"></span>\n'
    "  <script>\n"
    "    document.getElementById('seeded-auth-link').innerHTML =\n"
    "      '<a href=\"/accounts/signup/\">Create one now</a>';\n"
    "  </script>"
)
JS_ON_SEED = "<script>throw new Error('seeded uncaught exception');</script></body>"
ASSET_SEED = (
    '<link rel="stylesheet" href="/static/frontend/assets/seeded-missing.css" /></head>'
)


def _run(
    command: list[str],
    *,
    cwd: Path,
    timeout: int,
    environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=environment,
    )


def _embed_modules(project_path: Path, project_name: str) -> dict[str, dict]:
    """Embed the shipped modules through the CLI wiring path."""
    from quickscale_cli.commands.module_config import (
        default_module_config_from_manifest,
    )
    from quickscale_cli.utils._dependency_sync_ops import (
        sync_project_module_dependencies,
    )
    from quickscale_cli.utils.module_wiring_manager import regenerate_managed_wiring

    module_config = {
        name: default_module_config_from_manifest(name) for name in MODULE_NAMES
    }
    for name in MODULE_NAMES:
        _copytree_for_generated_project_smoke(
            REPO_ROOT / "quickscale_modules" / name,
            project_path / "modules" / name,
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
    sync_project_module_dependencies(project_path, module_config)
    wiring_ok, wiring_message = regenerate_managed_wiring(project_path)
    assert wiring_ok, f"regenerate_managed_wiring failed: {wiring_message}"
    return module_config


def _set_module_enabled(project_path: Path, module_name: str, enabled: bool) -> None:
    """Toggle one embedded module in the desired state and rewire the project."""
    from quickscale_cli.utils.module_wiring_manager import regenerate_managed_wiring

    config_path = project_path / "quickscale.yml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["modules"][module_name]["enabled"] = enabled
    config_path.write_text(yaml.safe_dump(config, sort_keys=False))
    wiring_ok, wiring_message = regenerate_managed_wiring(project_path)
    assert wiring_ok, f"regenerate_managed_wiring failed: {wiring_message}"


def _install_node_toolchain(frontend_path: Path) -> None:
    """Install the generated frontend, build it, and fetch Chromium."""
    for command in (
        ["pnpm", "install", "--frozen-lockfile"],
        ["pnpm", "build"],
        ["pnpm", "exec", "playwright", "install", "chromium"],
    ):
        result = _run(command, cwd=frontend_path, timeout=900)
        output = f"{result.stdout}\n{result.stderr}"
        if result.returncode != 0 and (
            _is_network_failure(output) or "cdn.playwright.dev" in output
        ):
            pytest.skip(f"package or browser download is unavailable: {command[0]}")
        assert result.returncode == 0, (
            f"{' '.join(command)} failed in the generated frontend:\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )


def _start_process(
    command: list[str], *, cwd: Path, environment: dict[str, str]
) -> subprocess.Popen[str]:
    """Start one long-lived server in its own process group."""
    return subprocess.Popen(
        command,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=environment,
        start_new_session=True,
    )


def _stop_process(process: subprocess.Popen[str] | None) -> None:
    if process is None or process.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGTERM)
        process.wait(timeout=10)
    except ProcessLookupError, subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=5)


def _wait_for_http(
    url: str,
    *,
    timeout: float = 60.0,
    process: subprocess.Popen[str] | None = None,
) -> None:
    """Wait until *url* answers 200, failing fast when its server exits."""
    deadline = time.monotonic() + timeout
    last_error: Exception | str | None = None
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            output = process.stdout.read() if process.stdout is not None else ""
            pytest.fail(f"server for {url} exited before serving:\n{output}")
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
                last_error = f"HTTP {response.status}"
        except OSError as exc:
            last_error = exc
        time.sleep(0.5)
    pytest.fail(f"{url} did not answer 200 within {timeout}s: {last_error}")


def _served_text(url: str) -> str:
    """Return the HTML the server currently renders at *url*."""
    with urllib.request.urlopen(url, timeout=10) as response:
        return response.read().decode("utf-8")


def _start_django(
    project_path: Path,
    *,
    port: int,
    environment: dict[str, str],
) -> subprocess.Popen[str]:
    """Start Django and wait for its DB-free healthcheck."""
    process = _start_process(
        [
            "poetry",
            "run",
            "python",
            "manage.py",
            "runserver",
            str(port),
            "--noreload",
        ],
        cwd=project_path,
        environment=environment,
    )
    _wait_for_http(f"http://127.0.0.1:{port}/healthcheck/", process=process)
    return process


def _restart_django(
    process: subprocess.Popen[str],
    project_path: Path,
    *,
    port: int,
    environment: dict[str, str],
) -> subprocess.Popen[str]:
    """Restart Django so a seeded template or settings change is served.

    The generated settings use Django's cached template loader, so a rendered
    template is not re-read after the first request.
    """
    _stop_process(process)
    return _start_django(project_path, port=port, environment=environment)


def _run_playwright(
    frontend_path: Path, base_url: str, *arguments: str
) -> subprocess.CompletedProcess[str]:
    """Run the generated suite against *base_url* without CI retries."""
    environment = {key: value for key, value in os.environ.items() if key != "CI"}
    environment["PLAYWRIGHT_BASE_URL"] = base_url
    return _run(
        ["pnpm", "test:e2e", PLAYWRIGHT_SPEC, *arguments],
        cwd=frontend_path,
        timeout=600,
        environment=environment,
    )


def _run_grep(
    frontend_path: Path, base_url: str, pattern: str
) -> subprocess.CompletedProcess[str]:
    return _run_playwright(
        frontend_path,
        base_url,
        "--project=chromium",
        "--grep",
        pattern,
    )


def _seed(path: Path, old: str, new: str) -> str:
    """Replace one fragment and return the original file content for restore."""
    content = path.read_text(encoding="utf-8")
    assert old in content, f"seed anchor is missing from {path}"
    path.write_text(content.replace(old, new, 1), encoding="utf-8")
    return content


def test_generated_playwright_checks_pass_fresh_and_fail_on_seeded_faults(
    tmp_path: Path,
    postgres_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each generated check passes on a fresh project and fails on its fault."""
    from quickscale_core.generator import ProjectGenerator

    monkeypatch.setenv("QS_ALLOW_BYPASSRLS", "1")
    monkeypatch.setenv(
        "QS_NOTIFICATIONS_WEBHOOK_SECRET", "whsec_YWFhYWFhYWFhYWFhYWFhYQ=="
    )
    monkeypatch.setenv("STRIPE_PUBLISHABLE_KEY", "pk_test_public_e2e")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_public_e2e")
    monkeypatch.setenv("QS_BILLING_WEBHOOK_SECRET", "whsec_YWFhYWFhYWFhYWFhYWFhYQ==")

    project_name = "runtime_public_e2e"
    project_path = tmp_path / project_name
    ProjectGenerator(
        theme="showcase_react", selected_modules=list(MODULE_NAMES)
    ).generate(project_name, project_path)

    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    for package in ("quickscale_core", "quickscale_ui"):
        wheel = _local_lockstep_wheel(package)
        shutil.copy2(wheel, wheelhouse / wheel.name)
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))

    _embed_modules(project_path, project_name)
    _install_project_dependencies(project_path)
    _write_postgres_test_settings(project_path, project_name, postgres_url)
    vite_port = _free_port()
    settings_path = project_path / project_name / "settings" / "test_smoke.py"
    # Serve the built React assets from STATICFILES_DIRS without collectstatic,
    # and point the template at the Vite instance this test starts.
    settings_path.write_text(
        settings_path.read_text(encoding="utf-8")
        + f'\nDEBUG = True\nQS_FRONTEND_ORIGIN = "http://127.0.0.1:{vite_port}"\n'
    )

    frontend_path = project_path / "frontend"
    _install_node_toolchain(frontend_path)

    django_environment = build_isolated_poetry_env(
        {
            "DJANGO_SETTINGS_MODULE": f"{project_name}.settings.test_smoke",
            "QS_ALLOW_BYPASSRLS": "1",
        }
    )
    vite_environment = {
        **os.environ,
        "QS_FRONTEND_HOST_PORT": str(vite_port),
        "QS_FRONTEND_ORIGIN": f"http://127.0.0.1:{vite_port}",
    }

    django_process: subprocess.Popen[str] | None = None
    vite_process: subprocess.Popen[str] | None = None
    try:
        _run_migrations(project_path, project_name)

        django_port = _free_port()
        while django_port == vite_port:
            django_port = _free_port()
        django_process = _start_django(
            project_path, port=django_port, environment=django_environment
        )
        vite_process = _start_process(
            ["pnpm", "dev", "--host", "127.0.0.1", "--port", str(vite_port)],
            cwd=frontend_path,
            environment=vite_environment,
        )
        _wait_for_http(
            f"http://127.0.0.1:{vite_port}/static/frontend/src/index.css",
            process=vite_process,
        )
        base_url = f"http://127.0.0.1:{django_port}"

        fresh = _run_playwright(frontend_path, base_url, "--project=chromium")
        assert fresh.returncode == 0, (
            "the generated suite failed on a fresh project:\n"
            f"stdout: {fresh.stdout}\nstderr: {fresh.stderr}"
        )

        # F-001 control: the installed-social empty state renders no heading,
        # yet the generated suite must accept it.
        social_html = _served_text(f"{base_url}/social/")
        assert "Ready for the first link" in social_html
        assert "<h1" not in social_html
        assert "Welcome back" in _served_text(f"{base_url}/accounts/login/")
        assert "Choose a billing plan" in _served_text(f"{base_url}/billing/pricing/")

        base_template = project_path / "templates" / "base.html"
        link_tree_template = project_path / "templates" / "social" / "link_tree.html"
        auth_login_template = (
            project_path
            / "modules"
            / "auth"
            / "src"
            / "quickscale_modules_auth"
            / "templates"
            / "quickscale_auth"
            / "account"
            / "login.html"
        )

        original = _seed(link_tree_template, SOCIAL_EMPTY_MARKER, SOCIAL_EMPTY_SEED)
        try:
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )
            assert "seeded-js-only" in _served_text(f"{base_url}/social/")
            seeded = _run_grep(frontend_path, base_url, JS_OFF_GREP)
            assert seeded.returncode != 0, (
                "the JS-off content check passed while the installed social "
                "module's empty-state content was behind client-side JavaScript"
            )
        finally:
            link_tree_template.write_text(original, encoding="utf-8")
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )

        # An intact installed-module content link must pass the link check.
        assert "accounts/signup" in _served_text(f"{base_url}/accounts/login/")
        intact = _run_grep(frontend_path, base_url, AUTH_LINK_GREP)
        assert intact.returncode == 0, (
            "the enabled auth module page did not run the generated link check:\n"
            f"stdout: {intact.stdout}\nstderr: {intact.stderr}"
        )
        assert "passed" in intact.stdout, (
            "no auth-module link test executed:\n" + intact.stdout
        )

        # Moving that content link behind JavaScript must fail the link check.
        original = _seed(auth_login_template, AUTH_LINK, AUTH_LINK_JS_ONLY_SEED)
        try:
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )
            seeded = _run_grep(frontend_path, base_url, AUTH_LINK_GREP)
            assert seeded.returncode != 0, (
                "the link check passed while an installed module page's content "
                "link was added only by client-side JavaScript"
            )
        finally:
            auth_login_template.write_text(original, encoding="utf-8")
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )

        original = _seed(base_template, "</body>", JS_ON_SEED)
        try:
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )
            seeded = _run_grep(frontend_path, base_url, JS_ON_GREP)
            assert seeded.returncode != 0, (
                "the JS-on check passed while a page raised an uncaught exception"
            )
        finally:
            base_template.write_text(original, encoding="utf-8")
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )

        original = _seed(base_template, "</head>", ASSET_SEED)
        try:
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )
            seeded = _run_grep(frontend_path, base_url, ASSET_GREP)
            assert seeded.returncode != 0, (
                "the asset check passed while a stylesheet URL returned 404"
            )
        finally:
            base_template.write_text(original, encoding="utf-8")
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )

        restored = _run_playwright(frontend_path, base_url, "--project=chromium")
        assert restored.returncode == 0, (
            "the generated suite failed after the seeded faults were restored:\n"
            f"stdout: {restored.stdout}\nstderr: {restored.stderr}"
        )

        # F-003 control: an installed-but-disabled inventory module is skipped,
        # not requested as an unmounted URL.
        _set_module_enabled(project_path, "billing", False)
        django_process = _restart_django(
            django_process,
            project_path,
            port=django_port,
            environment=django_environment,
        )
        skipped = _run_grep(frontend_path, base_url, BILLING_GREP)
        assert skipped.returncode == 0, (
            "the disabled billing module's page tests failed instead of skipping:\n"
            f"stdout: {skipped.stdout}\nstderr: {skipped.stderr}"
        )
        assert "skipped" in skipped.stdout, (
            "the disabled billing module's page tests did not report a skip:\n"
            + skipped.stdout
        )
        assert "passed" not in skipped.stdout, (
            "a disabled billing module page test executed:\n" + skipped.stdout
        )
    finally:
        _stop_process(vite_process)
        _stop_process(django_process)


def _free_port() -> int:
    """Return a free loopback port for the Django development server."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        return int(sock.getsockname()[1])
