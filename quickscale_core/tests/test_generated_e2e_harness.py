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
* CSP: an unhashed inline script trips the policy violation check; a
  non-development cross-origin stylesheet and a script from the development
  origin also fail it, proving the exemption is not self-authorizing.
* readiness: removing the failure-detection module leaves `data-qs-ready` unset.
* account forms: a login form loses its CSRF token, so the browser flow fails.
* listings Back: htmx stops pushing the filtered results URL.
* listings gallery: a featured image loses its kit dialog trigger.
* island mount: the seeded blog post's reading-progress island must render,
  and removing its Vite entry makes the check fail.
* performance budgets: the generated pytest suite passes on the fresh public
  pages, then fails when a page carries an extra script or an extra query.
* Lighthouse page list: the generated list names every enabled public page and
  drops a module page after its module is disabled.
* public caching: the generated pytest suite passes with caching on and off,
  then fails when every response carries a public header.

The generated account suite runs with JavaScript disabled and enabled; the
harness mints one password-reset and one email-confirmation link per mode so
the browser completes those token-consuming flows instead of skipping them,
then disables the auth module and proves the suite skips rather than requesting
unmounted account URLs.

The suite also proves the runtime module gating: with billing enabled the
generated checks visit ``/billing/pricing/``; with billing disabled they skip
it without requesting the unmounted URL.

Runs under ``@pytest.mark.e2e`` because it generates, embeds modules, installs,
migrates and serves a project plus a Node toolchain, so it runs from
``make test-e2e`` rather than the unit lane.
"""

from __future__ import annotations

import json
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
AUTH_SPEC = "e2e/auth-flows.spec.ts"
ISLAND_SPEC = "e2e/island.spec.ts"
JS_OFF_GREP = "without JavaScript"
LINK_GREP = "keeps its links in the HTML"
JS_ON_GREP = "raises no page or console errors"
ASSET_GREP = "loads every script and stylesheet"
READY_GREP = "marks the document ready"
CSP_GREP = "raises no CSP violations"
AUTH_LINK_GREP = "/accounts/login/ keeps its links in the HTML"
AUTH_LOGIN_GREP = "logging in lands on the profile page"
BILLING_GREP = "/billing/pricing/"
BACK_GREP = "Back after a pushed listing filter returns the full page"
GALLERY_GREP = "the listing gallery passes axe and keyboard"
ISLAND_GREP = "the blog reading-progress island mounts"

MODULE_NAMES = (
    "auth",
    "billing",
    "blog",
    "listings",
    "notifications",
    "orgs",
    "social",
    "storage",
)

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
PERFORMANCE_ASSET_SEED = (
    '<script src="/static/frontend/assets/seeded-extra.js"></script></body>'
)


def _performance_query_seed(project_name: str) -> str:
    """Return a settings fragment that adds one SQL query to every request."""
    return (
        "\n\nclass SeededQueryMiddleware:\n"
        "    def __init__(self, get_response):\n"
        "        self.get_response = get_response\n"
        "\n"
        "    def __call__(self, request):\n"
        "        from django.db import connection\n"
        "\n"
        "        with connection.cursor() as cursor:\n"
        '            cursor.execute("SELECT 1")\n'
        "        return self.get_response(request)\n"
        "\n"
        "MIDDLEWARE = [\n"
        "    *MIDDLEWARE,\n"
        f'    "{project_name}.settings.local.SeededQueryMiddleware",\n'
        "]\n"
    )


def _public_cache_seed(project_name: str) -> str:
    """Return a settings fragment that marks every response public."""
    return (
        "\n\nclass SeededPublicCacheMiddleware:\n"
        "    def __init__(self, get_response):\n"
        "        self.get_response = get_response\n"
        "\n"
        "    def __call__(self, request):\n"
        "        response = self.get_response(request)\n"
        '        response["Cache-Control"] = "public, max-age=300"\n'
        "        return response\n"
        "\n"
        "MIDDLEWARE = [\n"
        "    *MIDDLEWARE,\n"
        f'    "{project_name}.settings.local.SeededPublicCacheMiddleware",\n'
        "]\n"
    )


CSP_SEED = "<script>window.__qsSeededInline = true;</script></body>"
CSP_FOREIGN_ORIGIN_SEED = (
    '<link rel="stylesheet" href="http://127.0.0.1:9/seeded.css" /></head>'
)
#: The kit-owned shell head is the project-level hook that loads the
#: failure-detection module; a page without it never marks the document ready,
#: so removing the tag seeds the same fault the retired explicit script line
#: used to.
SHELL_HEAD_TAG = "{% qs_shell_head %}"


def _csp_exempt_origin_script_seed(vite_port: int) -> str:
    """Return a script from the development origin the CSP check must reject."""
    return f'<script src="http://127.0.0.1:{vite_port}/seeded.js"></script></body>'


#: Marks the one JSON line the seed script prints, so Django's own output can
#: surround it without confusing the parser.
AUTH_SEED_MARKER = "QS_AUTH_SEED="

#: Creates one user per browser mode and prints the reset and confirmation
#: links allauth would have emailed. Each link is single-use, so the suite's
#: JavaScript-disabled and JavaScript-enabled runs read separate pairs.
AUTH_SEED_SCRIPT = f"""
import json

from allauth.account.forms import default_token_generator
from allauth.account.models import EmailAddress, EmailConfirmationHMAC
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils.http import int_to_base36

users = get_user_model().objects
links = {{}}
for key, username, email in (
    ("javascript_disabled", "e2e-auth-flow-disabled", "e2e-auth-flow-disabled@example.com"),
    ("javascript_enabled", "e2e-auth-flow-enabled", "e2e-auth-flow-enabled@example.com"),
):
    user = users.create_user(
        username=username,
        email=email,
        password="E2eAuthFlowSeed123!",
    )
    address = EmailAddress.objects.create(
        user=user,
        email=user.email,
        primary=True,
        verified=False,
    )
    links[key] = {{
        "reset": reverse(
            "account_reset_password_from_key",
            kwargs={{
                "uidb36": int_to_base36(user.pk),
                "key": default_token_generator.make_token(user),
            }},
        ),
        "confirm": reverse(
            "account_confirm_email",
            args=[EmailConfirmationHMAC(address).key],
        ),
    }}
print("{AUTH_SEED_MARKER}" + json.dumps(links))
"""

#: Marks the one JSON line the listing seed prints.
LISTING_SEED_MARKER = "QS_LISTING_SEED="

#: Creates the published listing the gallery check opens. The featured image
#: lives under MEDIA_ROOT so the DEBUG media view serves it, and the listing is
#: owned by the System org because anonymous readers see System content.
LISTING_SEED_SCRIPT = f"""
import base64
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from quickscale_modules_listings.models import Listing
from quickscale_modules_orgs.current_org import org_scope
from quickscale_modules_orgs.models import Organization

image = Path(settings.MEDIA_ROOT) / "listings" / "images" / "gallery.png"
image.parent.mkdir(parents=True, exist_ok=True)
image.write_bytes(
    base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9ZQmcAAAAASUVORK5CYII="
    )
)
organization = Organization.objects.get_system_org()
with org_scope(organization):
    listing = Listing.objects.create(
        title="Featured gallery listing",
        slug="featured-gallery-listing",
        description="A listing with a featured image.",
        price="125.00",
        location="Test City",
        status=Listing.Status.PUBLISHED,
        published_at=timezone.now(),
        featured_image_alt="Front of the gallery",
        featured_image="listings/images/gallery.png",
        organization=organization,
    )
print("{LISTING_SEED_MARKER}" + str(listing.pk))
"""

#: Marks the one JSON line the blog seed prints.
BLOG_SEED_MARKER = "QS_BLOG_SEED="

#: Creates the published post whose page loads the documented reading-progress
#: island. The post is owned by the System org because anonymous readers see
#: System content, so the browser check reaches it without a session.
BLOG_SEED_SCRIPT = f"""
from django.utils import timezone

from quickscale_modules_blog.models import Post
from quickscale_modules_orgs.current_org import org_scope
from quickscale_modules_orgs.models import Organization

organization = Organization.objects.get_system_org()
with org_scope(organization):
    post = Post.objects.create(
        title="Island check post",
        slug="island-check",
        content="The reading-progress island mounts on this post.",
        status=Post.Status.PUBLISHED,
        published_at=timezone.now(),
        organization=organization,
    )
print("{BLOG_SEED_MARKER}" + str(post.pk))
"""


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
    frontend_path: Path,
    base_url: str,
    *arguments: str,
    spec: str = PLAYWRIGHT_SPEC,
    extra_environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run one generated suite against *base_url*; retries only as *arguments* ask."""
    environment = {key: value for key, value in os.environ.items() if key != "CI"}
    environment["PLAYWRIGHT_BASE_URL"] = base_url
    if extra_environment is not None:
        environment.update(extra_environment)
    return _run(
        ["pnpm", "test:e2e", spec, *arguments],
        cwd=frontend_path,
        timeout=600,
        environment=environment,
    )


# A run that must pass on a healthy project takes one Playwright retry.  The
# hosted runner starts Docker containers for other xdist workers mid-suite, and
# each new bridge interface makes Chromium fail in-flight loads with
# ``net::ERR_NETWORK_CHANGED``, which the suites report as console errors.  A
# seeded-fault run keeps zero retries: its fault is deterministic, so a retry
# could not hide it, and the expected failure stays fast.
FRESH_RUN_RETRIES = "--retries=1"


def _run_grep(
    frontend_path: Path,
    base_url: str,
    pattern: str,
    *,
    spec: str = PLAYWRIGHT_SPEC,
    extra_environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return _run_playwright(
        frontend_path,
        base_url,
        "--project=chromium",
        "--grep",
        pattern,
        spec=spec,
        extra_environment=extra_environment,
    )


def _mint_auth_flow_paths(
    project_path: Path, *, environment: dict[str, str]
) -> dict[str, dict[str, str]]:
    """Create the seed users and return each mode's reset and confirmation links."""
    result = _run(
        ["poetry", "run", "python", "manage.py", "shell", "-c", AUTH_SEED_SCRIPT],
        cwd=project_path,
        timeout=120,
        environment=environment,
    )
    assert result.returncode == 0, (
        "minting the auth flow links failed:\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )
    for line in reversed(result.stdout.splitlines()):
        if line.startswith(AUTH_SEED_MARKER):
            return json.loads(line.removeprefix(AUTH_SEED_MARKER))
    raise AssertionError(
        "the auth seed script printed no link payload:\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )


def _seed_gallery_listing(project_path: Path, *, environment: dict[str, str]) -> None:
    """Create the published listing the gallery check opens."""
    result = _run(
        ["poetry", "run", "python", "manage.py", "shell", "-c", LISTING_SEED_SCRIPT],
        cwd=project_path,
        timeout=120,
        environment=environment,
    )
    assert result.returncode == 0, (
        "seeding the gallery listing failed:\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )
    assert LISTING_SEED_MARKER in result.stdout, (
        "the listing seed printed no primary key:\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )


def _seed_blog_post(project_path: Path, *, environment: dict[str, str]) -> None:
    """Create the published post whose page carries the island example."""
    result = _run(
        ["poetry", "run", "python", "manage.py", "shell", "-c", BLOG_SEED_SCRIPT],
        cwd=project_path,
        timeout=120,
        environment=environment,
    )
    assert result.returncode == 0, (
        "seeding the island-check post failed:\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )
    assert BLOG_SEED_MARKER in result.stdout, (
        "the blog seed printed no primary key:\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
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
    # The emitted CSP check exempts only the configured development origin,
    # so the Playwright process receives the same origin the project serves.
    monkeypatch.setenv("QS_FRONTEND_ORIGIN", f"http://127.0.0.1:{vite_port}")
    settings_path = project_path / project_name / "settings" / "test_smoke.py"
    # Serve the built React assets from STATICFILES_DIRS without collectstatic,
    # and point the template at the Vite instance this test starts.
    settings_path.write_text(
        settings_path.read_text(encoding="utf-8")
        + f'\nDEBUG = True\nQS_FRONTEND_ORIGIN = "http://127.0.0.1:{vite_port}"\n'
        "\n# DEBUG alone does not switch django-vite: base.py captured the value at\n"
        "# import time. Point the loader at this test's Vite server so the island\n"
        "# check exercises the external-source development resolver, not the built\n"
        "# manifest bundle.\n"
        "DJANGO_VITE = {\n"
        '    "default": {\n'
        '        "dev_mode": True,\n'
        '        "dev_server_protocol": "http",\n'
        '        "dev_server_host": "127.0.0.1",\n'
        f'        "dev_server_port": {vite_port},\n'
        '        "manifest_path": BASE_DIR / "static" / "frontend" / ".vite" / "manifest.json",  # noqa: F405\n'
        '        "static_url_prefix": "frontend",\n'
        "    }\n"
        "}\n"
        "\n# DEBUG templates load the Vite-served stylesheet from this cross-origin\n"
        "# server, so keep the generated policy report-only as settings.local does.\n"
        "SECURE_CSP_REPORT_ONLY = CSP_POLICY  # noqa: F405\n"
        "SECURE_CSP = {}\n"
        "\n# The account flow checks request a password reset; keep the mail in\n"
        "# process instead of the base settings' SMTP backend.\n"
        'EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"\n'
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
        _seed_gallery_listing(project_path, environment=django_environment)
        _seed_blog_post(project_path, environment=django_environment)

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

        fresh = _run_playwright(
            frontend_path, base_url, "--project=chromium", FRESH_RUN_RETRIES
        )
        assert fresh.returncode == 0, (
            "the generated suite failed on a fresh project:\n"
            f"stdout: {fresh.stdout}\nstderr: {fresh.stderr}"
        )

        lighthouse_paths = _run(
            ["node", "e2e/lighthouse-pages.mjs"],
            cwd=frontend_path,
            timeout=120,
            environment={**os.environ, "QS_LIGHTHOUSE_BASE_URL": base_url},
        )
        assert lighthouse_paths.returncode == 0, (
            "the generated Lighthouse page list failed on a fresh project:\n"
            f"stdout: {lighthouse_paths.stdout}\n"
            f"stderr: {lighthouse_paths.stderr}"
        )
        assert lighthouse_paths.stdout.splitlines() == [
            "/social/",
            "/social/embeds/",
            "/billing/pricing/",
            "/blog/",
            "/listings/",
            "/listings/?status=published",
            "/accounts/login/",
        ], (
            "the Lighthouse lane must audit every enabled step-5 public page:\n"
            + lighthouse_paths.stdout
        )

        # The TTFB budget reads the real server-response-time audit from the
        # raw reports and asserts the median, not the optimistic best run.
        lighthouse_reports = tmp_path / "lighthouse-reports"
        lighthouse_reports.mkdir()

        def _write_lighthouse_report(name: str, url: str, value: int) -> None:
            (lighthouse_reports / name).write_text(
                json.dumps(
                    {
                        "requestedUrl": url,
                        "audits": {"server-response-time": {"numericValue": value}},
                    }
                ),
                encoding="utf-8",
            )

        for index, value in enumerate((1200, 900, 700)):
            _write_lighthouse_report(
                f"over-budget-{index}.report.json",
                "http://example.test/over-budget/",
                value,
            )
        for index, value in enumerate((300, 100, 200)):
            _write_lighthouse_report(
                f"under-budget-{index}.report.json",
                "http://example.test/under-budget/",
                value,
            )
        ttfb = _run(
            ["node", "e2e/lighthouse-ttfb.cjs"],
            cwd=frontend_path,
            timeout=120,
            environment={
                **os.environ,
                "QS_LIGHTHOUSE_REPORTS": str(lighthouse_reports),
            },
        )
        assert ttfb.returncode == 0, (
            "the generated TTFB budget must warn without failing:\n"
            f"stdout: {ttfb.stdout}\nstderr: {ttfb.stderr}"
        )
        assert (
            "::warning::http://example.test/over-budget/ median TTFB 900 ms"
            in ttfb.stdout
        ), "the TTFB budget did not warn on the over-budget median:\n" + ttfb.stdout
        assert "http://example.test/under-budget/ median TTFB 200 ms" in ttfb.stdout
        assert "1 over the 800 ms TTFB budget" in ttfb.stdout

        empty_reports = tmp_path / "empty-lighthouse-reports"
        empty_reports.mkdir()
        missing_reports = _run(
            ["node", "e2e/lighthouse-ttfb.cjs"],
            cwd=frontend_path,
            timeout=120,
            environment={
                **os.environ,
                "QS_LIGHTHOUSE_REPORTS": str(empty_reports),
            },
        )
        assert missing_reports.returncode != 0, (
            "the TTFB budget passed without any Lighthouse report"
        )

        # The seeded listing and the filtered URL feed the new listings checks.
        back_fresh = _run_grep(frontend_path, base_url, BACK_GREP)
        assert back_fresh.returncode == 0, (
            "the generated listings Back check failed on a fresh project:\n"
            f"stdout: {back_fresh.stdout}\nstderr: {back_fresh.stderr}"
        )
        assert "passed" in back_fresh.stdout, (
            "no listings Back check executed:\n" + back_fresh.stdout
        )
        gallery_fresh = _run_grep(frontend_path, base_url, GALLERY_GREP)
        assert gallery_fresh.returncode == 0, (
            "the generated listing gallery check failed on a fresh project:\n"
            f"stdout: {gallery_fresh.stdout}\nstderr: {gallery_fresh.stderr}"
        )
        assert "passed" in gallery_fresh.stdout, (
            "no listing gallery check executed:\n" + gallery_fresh.stdout
        )

        # The seeded post's page loads the documented island through the Vite
        # development server. A raw CommonJS React file or a missing entry
        # leaves the custom element empty, so this check fails there.
        island_fresh = _run_grep(frontend_path, base_url, ISLAND_GREP, spec=ISLAND_SPEC)
        assert island_fresh.returncode == 0, (
            "the generated island mount check failed on a fresh project:\n"
            f"stdout: {island_fresh.stdout}\nstderr: {island_fresh.stderr}"
        )
        assert "passed" in island_fresh.stdout, (
            "no island mount check executed:\n" + island_fresh.stdout
        )
        assert "skipped" not in island_fresh.stdout, (
            "the island mount check skipped although the harness seeded its post:\n"
            + island_fresh.stdout
        )
        post_html = _served_text(f"{base_url}/blog/post/island-check/")
        assert (
            f"http://127.0.0.1:{vite_port}/static/frontend/src/islands/quickscale/"
            "qs-blog-reading-progress.ts" in post_html
        ), "the post page did not load the island from the Vite development server"
        assert "assets/island-qs-blog-reading-progress.js" not in post_html, (
            "the post page loaded the built island bundle instead of the "
            "development entry"
        )

        # F-001 control: the installed-social empty state renders no heading,
        # yet the generated suite must accept it.
        social_html = _served_text(f"{base_url}/social/")
        assert "Ready for the first link" in social_html
        assert "<h1" not in social_html
        assert "Welcome back" in _served_text(f"{base_url}/accounts/login/")
        assert "Choose a billing plan" in _served_text(f"{base_url}/billing/pricing/")

        # The account suite completes the kit forms with JavaScript disabled
        # and enabled. One seed user per mode supplies the reset and
        # confirmation tokens only Django can mint; each link is single-use,
        # so the enabled mode reads its own pair.
        auth_links = _mint_auth_flow_paths(project_path, environment=django_environment)
        auth_environment = {
            "QS_E2E_AUTH_RESET_PATH": auth_links["javascript_disabled"]["reset"],
            "QS_E2E_AUTH_CONFIRM_PATH": auth_links["javascript_disabled"]["confirm"],
            "QS_E2E_AUTH_RESET_PATH_JS_ON": auth_links["javascript_enabled"]["reset"],
            "QS_E2E_AUTH_CONFIRM_PATH_JS_ON": auth_links["javascript_enabled"][
                "confirm"
            ],
        }
        auth_fresh = _run_playwright(
            frontend_path,
            base_url,
            "--project=chromium",
            FRESH_RUN_RETRIES,
            spec=AUTH_SPEC,
            extra_environment=auth_environment,
        )
        assert auth_fresh.returncode == 0, (
            "the generated account suite failed on a fresh project:\n"
            f"stdout: {auth_fresh.stdout}\nstderr: {auth_fresh.stderr}"
        )
        assert " passed" in auth_fresh.stdout, (
            "no account flow test executed:\n" + auth_fresh.stdout
        )
        assert "skipped" not in auth_fresh.stdout, (
            "the account suite skipped a flow the harness seeded a link for:\n"
            + auth_fresh.stdout
        )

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
        listing_list_template = (
            project_path
            / "modules"
            / "listings"
            / "src"
            / "quickscale_modules_listings"
            / "templates"
            / "quickscale_listings"
            / "listing_list.html"
        )
        listing_detail_template = (
            project_path
            / "modules"
            / "listings"
            / "src"
            / "quickscale_modules_listings"
            / "templates"
            / "quickscale_listings"
            / "listing_detail.html"
        )
        blog_post_template = (
            project_path
            / "modules"
            / "blog"
            / "src"
            / "quickscale_modules_blog"
            / "templates"
            / "quickscale_blog"
            / "post_detail.html"
        )

        # The generated pytest budgets run against pytest-django's own empty
        # test database, so the seeded browser content cannot inflate a cap.
        performance_environment = build_isolated_poetry_env(
            {
                "DJANGO_SETTINGS_MODULE": f"{project_name}.settings.local",
                "DATABASE_URL": postgres_url,
                "QS_ALLOW_BYPASSRLS": "1",
                "QS_FRONTEND_ORIGIN": f"http://127.0.0.1:{vite_port}",
            }
        )
        performance_command = [
            "poetry",
            "run",
            "pytest",
            "tests/test_performance_budgets.py",
            "-o",
            "addopts=",
            "--no-cov",
            "-q",
        ]
        fresh_budgets = _run(
            performance_command,
            cwd=project_path,
            timeout=600,
            environment=performance_environment,
        )
        assert fresh_budgets.returncode == 0, (
            "the generated performance budgets failed on a fresh project:\n"
            f"stdout: {fresh_budgets.stdout}\nstderr: {fresh_budgets.stderr}"
        )
        assert " passed" in fresh_budgets.stdout, (
            "no generated performance budget test executed:\n" + fresh_budgets.stdout
        )

        original = _seed(base_template, "</body>", PERFORMANCE_ASSET_SEED)
        try:
            seeded = _run(
                [*performance_command, "-k", "assets"],
                cwd=project_path,
                timeout=600,
                environment=performance_environment,
            )
            assert seeded.returncode != 0, (
                "the asset budget passed while a public page carried an extra script"
            )
        finally:
            base_template.write_text(original, encoding="utf-8")

        local_settings = project_path / project_name / "settings" / "local.py"
        original_settings = local_settings.read_text(encoding="utf-8")
        local_settings.write_text(
            original_settings + _performance_query_seed(project_name),
            encoding="utf-8",
        )
        try:
            seeded = _run(
                [*performance_command, "-k", "query"],
                cwd=project_path,
                timeout=600,
                environment=performance_environment,
            )
            assert seeded.returncode != 0, (
                "the query budget passed while every page carried an extra query"
            )
        finally:
            local_settings.write_text(original_settings, encoding="utf-8")

        caching_command = [
            "poetry",
            "run",
            "pytest",
            "tests/test_public_caching.py",
            "-o",
            "addopts=",
            "--no-cov",
            "-q",
        ]
        fresh_caching = _run(
            caching_command,
            cwd=project_path,
            timeout=600,
            environment=performance_environment,
        )
        assert fresh_caching.returncode == 0, (
            "the generated public caching suite failed on a fresh project:\n"
            f"stdout: {fresh_caching.stdout}\nstderr: {fresh_caching.stderr}"
        )
        assert " passed" in fresh_caching.stdout, (
            "no generated public caching test executed:\n" + fresh_caching.stdout
        )

        local_settings = project_path / project_name / "settings" / "local.py"
        original_settings = local_settings.read_text(encoding="utf-8")
        local_settings.write_text(
            original_settings + _public_cache_seed(project_name),
            encoding="utf-8",
        )
        try:
            seeded = _run(
                [*caching_command, "-k", "unmarked"],
                cwd=project_path,
                timeout=600,
                environment=performance_environment,
            )
            assert seeded.returncode != 0, (
                "the unmarked-view caching check passed while every response "
                "carried a public header"
            )
        finally:
            local_settings.write_text(original_settings, encoding="utf-8")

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

        # A login form without its CSRF token must fail the browser flow.
        original = _seed(auth_login_template, "{% csrf_token %}", "")
        try:
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )
            seeded = _run_grep(
                frontend_path,
                base_url,
                AUTH_LOGIN_GREP,
                spec=AUTH_SPEC,
                extra_environment=auth_environment,
            )
            assert seeded.returncode != 0, (
                "the account suite passed while the login form carried no CSRF token"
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

        # An unhashed inline script must trip the CSP check. The shell's one
        # permitted inline script is the theme bootstrap; this seed is not it.
        original = _seed(base_template, "</body>", CSP_SEED)
        try:
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )
            assert "qsSeededInline" in _served_text(f"{base_url}/social/")
            seeded = _run_grep(frontend_path, base_url, CSP_GREP)
            assert seeded.returncode != 0, (
                "the CSP check passed while an unhashed inline script was injected"
            )
        finally:
            base_template.write_text(original, encoding="utf-8")
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )

        # A cross-origin stylesheet that is not the configured development
        # origin must trip the CSP check even though the shell itself loads
        # cross-origin styles in DEBUG.
        original = _seed(base_template, "</head>", CSP_FOREIGN_ORIGIN_SEED)
        try:
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )
            assert "127.0.0.1:9/seeded.css" in _served_text(f"{base_url}/social/")
            seeded = _run_grep(frontend_path, base_url, CSP_GREP)
            assert seeded.returncode != 0, (
                "the CSP check passed while a non-development cross-origin "
                "stylesheet was loaded"
            )
        finally:
            base_template.write_text(original, encoding="utf-8")
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )

        # A script from the development origin is not a development asset
        # load; the CSP check must not exempt it.
        original = _seed(
            base_template, "</body>", _csp_exempt_origin_script_seed(vite_port)
        )
        try:
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )
            assert "seeded.js" in _served_text(f"{base_url}/social/")
            seeded = _run_grep(frontend_path, base_url, CSP_GREP)
            assert seeded.returncode != 0, (
                "the CSP check passed while a script from the development origin "
                "was loaded"
            )
        finally:
            base_template.write_text(original, encoding="utf-8")
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )

        # A shell without the kit's failure-detection module never marks the
        # document ready, so the ready check must fail.
        original = _seed(base_template, SHELL_HEAD_TAG, "")
        try:
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )
            assert "quickscale_ui/js/qs-errors.js" not in _served_text(
                f"{base_url}/social/"
            )
            seeded = _run_grep(frontend_path, base_url, READY_GREP)
            assert seeded.returncode != 0, (
                "the ready check passed while the page never loaded the kit's "
                "failure-detection script"
            )
        finally:
            base_template.write_text(original, encoding="utf-8")
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )

        # A filter that no longer pushes its URL must fail the Back check: the
        # browser cannot reach the filtered history entry to restore.
        original = _seed(
            listing_list_template,
            'hx-push-url="true"',
            'hx-push-url="false"',
        )
        try:
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )
            seeded = _run_grep(frontend_path, base_url, BACK_GREP)
            assert seeded.returncode != 0, (
                "the listings Back check passed while htmx no longer pushed "
                "the filtered results URL"
            )
        finally:
            listing_list_template.write_text(original, encoding="utf-8")
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )

        # A featured image without its kit dialog trigger must fail the gallery
        # check instead of passing an axe scan of nothing.
        original = _seed(
            listing_detail_template,
            "{% qs_dialog trigger=view_image_label title=listing.title %}",
            "{% if False %}{% qs_dialog trigger=view_image_label title=listing.title %}",
        )
        _seed(
            listing_detail_template,
            "{% endqs_dialog %}",
            "{% endqs_dialog %}{% endif %}",
        )
        try:
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )
            seeded = _run_grep(frontend_path, base_url, GALLERY_GREP)
            assert seeded.returncode != 0, (
                "the listing gallery check passed while the featured image "
                "rendered without the kit dialog trigger"
            )
        finally:
            listing_detail_template.write_text(original, encoding="utf-8")
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )

        # A page that no longer loads the island entry must fail the mount
        # check instead of passing an empty custom element.
        original = _seed(
            blog_post_template,
            '{% vite_asset "src/islands/quickscale/qs-blog-reading-progress.ts" %}',
            "",
        )
        try:
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )
            seeded = _run_grep(frontend_path, base_url, ISLAND_GREP, spec=ISLAND_SPEC)
            assert seeded.returncode != 0, (
                "the island mount check passed while the post page loaded no "
                "island entry"
            )
        finally:
            blog_post_template.write_text(original, encoding="utf-8")
            django_process = _restart_django(
                django_process,
                project_path,
                port=django_port,
                environment=django_environment,
            )

        restored = _run_playwright(
            frontend_path, base_url, "--project=chromium", FRESH_RUN_RETRIES
        )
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

        # F-001 control: an installed-but-disabled auth module is skipped as a
        # whole, not requested as unmounted account URLs.
        _set_module_enabled(project_path, "auth", False)
        django_process = _restart_django(
            django_process,
            project_path,
            port=django_port,
            environment=django_environment,
        )
        skipped = _run_playwright(
            frontend_path,
            base_url,
            "--project=chromium",
            spec=AUTH_SPEC,
        )
        assert skipped.returncode == 0, (
            "the disabled auth module's flow tests failed instead of skipping:\n"
            f"stdout: {skipped.stdout}\nstderr: {skipped.stderr}"
        )
        assert "skipped" in skipped.stdout, (
            "the disabled auth module's flow tests did not report a skip:\n"
            + skipped.stdout
        )
        assert "passed" not in skipped.stdout, (
            "a disabled auth module flow test executed:\n" + skipped.stdout
        )

        # The Lighthouse lane follows the same module gating as the browser
        # suite: a disabled module's page is never put in the audit list.
        lighthouse_paths = _run(
            ["node", "e2e/lighthouse-pages.mjs"],
            cwd=frontend_path,
            timeout=120,
            environment={**os.environ, "QS_LIGHTHOUSE_BASE_URL": base_url},
        )
        assert lighthouse_paths.returncode == 0, (
            "the generated Lighthouse page list failed with disabled modules:\n"
            f"stdout: {lighthouse_paths.stdout}\n"
            f"stderr: {lighthouse_paths.stderr}"
        )
        listed_paths = lighthouse_paths.stdout.splitlines()
        assert "/billing/pricing/" not in listed_paths
        assert "/accounts/login/" not in listed_paths
        assert "/social/" in listed_paths
    finally:
        _stop_process(vite_process)
        _stop_process(django_process)


def _free_port() -> int:
    """Return a free loopback port for the Django development server."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        return int(sock.getsockname()[1])
