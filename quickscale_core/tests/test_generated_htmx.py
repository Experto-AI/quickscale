"""Contract tests for the generated project's htmx rulebook wiring.

The kit's rule tests live in ``quickscale_ui/tests/test_htmx.py``.  This file
proves the other half of the rulebook: a freshly generated ``showcase_react``
project declares ``django-htmx``, installs ``HtmxMiddleware`` followed by the
kit middleware after the session, authentication and messages middleware, and
renders the shell's single ``#qs-messages`` region.  One probe runs all seven
rules through that generated middleware stack and shell; one test per rule
asserts the observed facts, and every rule carries its rejecting control.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

from quickscale_core.generator import ProjectGenerator

HTMX_MIDDLEWARE = "django_htmx.middleware.HtmxMiddleware"
KIT_MIDDLEWARE = "quickscale_ui.middleware.QuickScaleHtmxMiddleware"
MESSAGES_MIDDLEWARE = "django.contrib.messages.middleware.MessageMiddleware"
AUTH_MIDDLEWARE = "django.contrib.auth.middleware.AuthenticationMiddleware"
XFRAME_MIDDLEWARE = "django.middleware.clickjacking.XFrameOptionsMiddleware"
HISTORY_VARY = "HX-Request, HX-History-Restore-Request"

_PROBE_TEMPLATES: dict[str, str] = {
    "probe/page.html": (
        "{% partialdef content %}<p>page</p>{% endpartialdef %}"
        "<html><body>{% partial content %}</body></html>"
    ),
    "probe/fragment.html": (
        "{% partialdef content %}<p>fragment</p>{% endpartialdef %}"
        "<html><body>{% partial content %}</body></html>"
    ),
    "probe/invalid.html": (
        "{% partialdef invalid %}<p>invalid</p>{% endpartialdef %}"
        "<html><body>{% partial invalid %}</body></html>"
    ),
    "probe/messages.html": (
        "{% load qs_ui %}<html><body>{% qs_messages %}</body></html>"
    ),
}

_PROBE = r'''
"""Exercise the seven htmx rules through the generated settings' middleware."""

import json
import os

import django

django.setup()

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import (
    HttpResponse,
    HttpResponseForbidden,
    HttpResponseServerError,
)
from django.template.loader import render_to_string
from django.test import Client
from django.urls import path

from quickscale_ui.htmx import fragment_response, htmx_redirect, invalid_form_response
from quickscale_ui.testing import htmx_request

settings.ALLOWED_HOSTS = [*settings.ALLOWED_HOSTS, "testserver"]
settings.LOGIN_URL = "/login/"
settings.ROOT_URLCONF = "__main__"
settings.DEBUG = False
settings.TEMPLATES[0]["DIRS"].insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")
)


def page(request):
    return fragment_response(request, "probe/page.html", partial="content")


def fragment_url(request):
    return fragment_response(
        request, "probe/fragment.html", partial="content", parent_url="/app/page/"
    )


def invalid_form(request):
    return invalid_form_response(request, "probe/invalid.html", partial="invalid")


def complete(request):
    return htmx_redirect("/app/page/")


def message_fragment(request):
    messages.add_message(request, messages.SUCCESS, "Saved.")
    return HttpResponse('<div id="row">row</div>')


def message_redirect(request):
    messages.add_message(request, messages.SUCCESS, "Saved.")
    return htmx_redirect("/app/page/")


def no_content(request):
    messages.add_message(request, messages.SUCCESS, "Saved.")
    return HttpResponse(status=204)


def messages_page(request):
    return HttpResponse(render_to_string("probe/messages.html", request=request))


@login_required
def protected(request):
    return HttpResponse("secret")


def denied(request):
    return HttpResponseForbidden("denied")


def server_error(request):
    return HttpResponseServerError("<html><body>server-error-marker</body></html>")


urlpatterns = [
    path("app/page/", page),
    path("app/fragment/", fragment_url),
    path("app/invalid/", invalid_form),
    path("app/complete/", complete),
    path("app/messages/", message_fragment),
    path("app/messages-redirect/", message_redirect),
    path("app/no-content/", no_content),
    path("app/messages-page/", messages_page),
    path("app/protected/", protected),
    path("app/denied/", denied),
    path("app/server-error/", server_error),
]


def body(response):
    return response.content.decode()


facts = {}
client = Client(raise_request_exception=False)

# Rule 1: a completing submit answers HX-Redirect, never Location/HX-Location.
response = htmx_request(client, "get", "/app/complete/")
facts["rule1"] = {
    "status": response.status_code,
    "hx_redirect": response.headers.get("HX-Redirect"),
    "location": response.headers.get("Location"),
    "hx_location": response.headers.get("HX-Location"),
}

# Rule 2: pending messages ride an htmx response as one OOB region, and are
# consumed; a redirect or bodyless response holds them for the next page.
client = Client(raise_request_exception=False)
response = htmx_request(client, "get", "/app/messages/")
page_html = body(response)
facts["rule2"] = {
    "fragment": {
        "status": response.status_code,
        "has_row": '<div id="row">row</div>' in page_html,
        "has_region": 'id="qs-messages"' in page_html,
        "has_oob": 'hx-swap-oob="innerHTML"' in page_html,
        "has_text": "Saved." in page_html,
        "vary": response.headers.get("Vary"),
    },
    "next_page_has_text": "Saved." in body(client.get("/app/messages-page/")),
}
client = Client(raise_request_exception=False)
response = htmx_request(client, "get", "/app/messages-redirect/")
facts["rule2"]["redirect"] = {
    "status": response.status_code,
    "has_region": "qs-messages" in body(response),
}
facts["rule2"]["redirect_next_page_has_text"] = (
    "Saved." in body(client.get("/app/messages-page/"))
)
client = Client(raise_request_exception=False)
response = htmx_request(client, "get", "/app/no-content/")
facts["rule2"]["no_content"] = {
    "status": response.status_code,
    "body_is_empty": response.content == b"",
}
facts["rule2"]["no_content_next_page_has_text"] = (
    "Saved." in body(client.get("/app/messages-page/"))
)

# Rule 3: an anonymous login redirect becomes HX-Redirect with ?next= from
# HX-Current-URL; a missing header is refused; a 403 keeps its target and
# announces permission out-of-band.
client = Client(raise_request_exception=False)
response = htmx_request(
    client, "get", "/app/protected/", current_url="http://testserver/app/page/"
)
facts["rule3"] = {
    "htmx_status": response.status_code,
    "htmx_redirect": response.headers.get("HX-Redirect"),
}
response = client.get("/app/protected/")
facts["rule3"].update(
    {
        "plain_status": response.status_code,
        "plain_location": response.headers.get("Location"),
        "plain_hx_redirect": response.headers.get("HX-Redirect"),
    }
)
response = htmx_request(client, "get", "/app/protected/")
facts["rule3"]["missing_current_url_status"] = response.status_code
facts["rule3"]["missing_current_url_names_header"] = "HX-Current-URL" in body(
    response
)
response = htmx_request(client, "get", "/app/denied/")
denied_html = body(response)
facts["rule3"].update(
    {
        "htmx_denied_status": response.status_code,
        "htmx_denied_reswap": response.headers.get("HX-Reswap"),
        "htmx_denied_has_oob": 'hx-swap-oob="innerHTML"' in denied_html,
        "htmx_denied_has_permission": "permission" in denied_html,
    }
)
response = client.get("/app/denied/")
facts["rule3"].update(
    {
        "plain_denied_status": response.status_code,
        "plain_denied_reswap": response.headers.get("HX-Reswap"),
        "plain_denied_has_region": "qs-messages" in body(response),
    }
)

# Rule 4: an invalid form re-renders the fragment with 422; a plain request
# gets the full page with the same status.
client = Client(raise_request_exception=False)
response = htmx_request(client, "get", "/app/invalid/")
facts["rule4"] = {
    "htmx_status": response.status_code,
    "htmx_body": body(response).strip(),
    "htmx_vary": response.headers.get("Vary"),
}
response = client.get("/app/invalid/")
facts["rule4"].update(
    {
        "plain_status": response.status_code,
        "plain_is_full_page": "<html" in body(response),
        "plain_has_partial": "<p>invalid</p>" in body(response),
    }
)

# Rule 5: a server error passes through without the htmx error controls.
client = Client(raise_request_exception=False)
response = htmx_request(client, "get", "/app/server-error/")
facts["rule5"] = {
    "status": response.status_code,
    "reswap": response.headers.get("HX-Reswap"),
    "body_has_marker": "server-error-marker" in body(response),
}

# Rule 6: the page URL serves the fragment to htmx, the full page to everyone
# else, and always the full page to a history-restore request.
client = Client(raise_request_exception=False)
response = htmx_request(client, "get", "/app/page/")
facts["rule6"] = {
    "htmx_body": body(response).strip(),
    "htmx_vary": response.headers.get("Vary"),
}
response = client.get("/app/page/")
facts["rule6"].update(
    {
        "plain_is_full_page": "<html" in body(response),
        "plain_has_partial": "<p>page</p>" in body(response),
        "plain_vary": response.headers.get("Vary"),
    }
)
response = htmx_request(client, "get", "/app/page/", history_restore=True)
facts["rule6"].update(
    {
        "history_status": response.status_code,
        "history_is_full_page": "<html" in body(response),
        "history_has_partial": "<p>page</p>" in body(response),
        "history_vary": response.headers.get("Vary"),
    }
)

# Rule 7: a fragment URL opened directly redirects to its parent page; an htmx
# request to it gets the fragment.
client = Client(raise_request_exception=False)
response = client.get("/app/fragment/")
facts["rule7"] = {
    "plain_status": response.status_code,
    "plain_location": response.headers.get("Location"),
}
response = htmx_request(client, "get", "/app/fragment/")
facts["rule7"]["htmx_body"] = body(response).strip()

print(json.dumps(facts))
'''


@pytest.fixture(scope="module")
def generated_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Generate one fresh showcase_react project for the wiring probes."""
    output = tmp_path_factory.mktemp("generated_htmx") / "htmx_project"
    ProjectGenerator(theme="showcase_react").generate("htmx_project", output)
    return output


def _middleware(generated_project: Path) -> list[str]:
    source = (generated_project / "htmx_project" / "settings" / "base.py").read_text()
    start = source.index("MIDDLEWARE = [")
    end = source.index("]", start) + 1
    return eval(  # noqa: S307 - evaluates the generated settings' own list literal
        source[start + len("MIDDLEWARE = ") : end],
        {"KIT_MIDDLEWARE": (HTMX_MIDDLEWARE, KIT_MIDDLEWARE)},
    )


def test_generated_pyproject_declares_django_htmx(generated_project: Path) -> None:
    """The generated project names the dependency its middleware imports."""
    pyproject = tomllib.loads((generated_project / "pyproject.toml").read_text())

    assert pyproject["tool"]["poetry"]["dependencies"]["django-htmx"] == "^1.29.0"


def test_generated_middleware_registers_the_htmx_pair_in_order(
    generated_project: Path,
) -> None:
    """Both htmx middlewares follow the session, auth and messages entries."""
    middleware = _middleware(generated_project)
    htmx_index = middleware.index(HTMX_MIDDLEWARE)

    assert middleware[htmx_index + 1] == KIT_MIDDLEWARE, (
        "QuickScaleHtmxMiddleware must directly follow HtmxMiddleware"
    )
    for prerequisite in (AUTH_MIDDLEWARE, MESSAGES_MIDDLEWARE):
        assert middleware.index(prerequisite) < htmx_index
    assert htmx_index < middleware.index(XFRAME_MIDDLEWARE)


def test_generated_shell_renders_the_single_messages_region(
    generated_project: Path,
) -> None:
    """The shell owns one #qs-messages region; views never write the OOB copy."""
    base_html = (generated_project / "templates" / "base.html").read_text()

    assert base_html.count("{% qs_messages %}") == 1
    assert "{% load static qs_ui %}" in base_html
    assert "hx-swap-oob" not in base_html


@pytest.fixture(scope="module")
def rule_facts(generated_project: Path) -> dict[str, Any]:
    """Run the seven-rule probe against the generated settings and shell."""
    probe_dir = generated_project.parent / "htmx_probe"
    template_dir = probe_dir / "templates" / "probe"
    template_dir.mkdir(parents=True)
    for name, content in _PROBE_TEMPLATES.items():
        (probe_dir / "templates" / name).write_text(content, encoding="utf-8")
    script = probe_dir / "probe.py"
    script.write_text(_PROBE, encoding="utf-8")

    env = os.environ.copy()
    env["DJANGO_SETTINGS_MODULE"] = "htmx_project.settings.base"
    python_path = [str(generated_project)]
    if env.get("PYTHONPATH"):
        python_path.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(python_path)
    (generated_project / "logs").mkdir(exist_ok=True)

    result = subprocess.run(
        [sys.executable, str(script)],
        cwd=probe_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_rule_1_completed_submit_answers_with_hx_redirect(
    rule_facts: dict[str, Any],
) -> None:
    """Rule 1: HX-Redirect for a completing submit, never a location swap."""
    facts = rule_facts["rule1"]

    assert facts["status"] == 204
    assert facts["hx_redirect"] == "/app/page/"
    assert facts["location"] is None
    assert facts["hx_location"] is None


def test_rule_2_pending_messages_swap_out_of_band(
    rule_facts: dict[str, Any],
) -> None:
    """Rule 2: pending messages attach as one OOB region and are consumed."""
    facts = rule_facts["rule2"]

    assert facts["fragment"]["status"] == 200
    assert facts["fragment"]["has_row"] is True
    assert facts["fragment"]["has_region"] is True
    assert facts["fragment"]["has_oob"] is True
    assert facts["fragment"]["has_text"] is True
    assert facts["fragment"]["vary"] == HISTORY_VARY
    assert facts["next_page_has_text"] is False


def test_rule_2_redirect_and_bodyless_responses_hold_messages(
    rule_facts: dict[str, Any],
) -> None:
    """Rule 2 rejecting controls: redirect/204 bodies carry no message; it waits."""
    facts = rule_facts["rule2"]

    assert facts["redirect"]["status"] == 204
    assert facts["redirect"]["has_region"] is False
    assert facts["redirect_next_page_has_text"] is True
    assert facts["no_content"]["status"] == 204
    assert facts["no_content"]["body_is_empty"] is True
    assert facts["no_content_next_page_has_text"] is True


def test_rule_3_expired_session_redirects_the_full_page(
    rule_facts: dict[str, Any],
) -> None:
    """Rule 3: an htmx login redirect becomes HX-Redirect with ?next=."""
    facts = rule_facts["rule3"]

    assert facts["htmx_status"] == 204
    assert facts["htmx_redirect"] == (
        "/login/?next=http%3A%2F%2Ftestserver%2Fapp%2Fpage%2F"
    )
    assert facts["plain_status"] == 302
    assert facts["plain_location"] == "/login/?next=/app/protected/"
    assert facts["plain_hx_redirect"] is None


def test_rule_3_missing_current_url_is_refused(rule_facts: dict[str, Any]) -> None:
    """Rule 3: without HX-Current-URL the middleware refuses to guess next."""
    facts = rule_facts["rule3"]

    assert facts["missing_current_url_status"] == 400
    assert facts["missing_current_url_names_header"] is True


def test_rule_3_403_keeps_the_target_and_announces_permission(
    rule_facts: dict[str, Any],
) -> None:
    """Rule 3: HX-Reswap: none plus an out-of-band permission message."""
    facts = rule_facts["rule3"]

    assert facts["htmx_denied_status"] == 403
    assert facts["htmx_denied_reswap"] == "none"
    assert facts["htmx_denied_has_oob"] is True
    assert facts["htmx_denied_has_permission"] is True
    assert facts["plain_denied_status"] == 403
    assert facts["plain_denied_reswap"] is None
    assert facts["plain_denied_has_region"] is False


def test_rule_4_invalid_form_re_renders_with_422(
    rule_facts: dict[str, Any],
) -> None:
    """Rule 4: an invalid htmx form answers 422 with the fragment."""
    facts = rule_facts["rule4"]

    assert facts["htmx_status"] == 422
    assert facts["htmx_body"] == "<p>invalid</p>"
    assert facts["htmx_vary"] == HISTORY_VARY
    assert facts["plain_status"] == 422
    assert facts["plain_is_full_page"] is True
    assert facts["plain_has_partial"] is True


def test_rule_5_server_error_has_no_htmx_error_controls(
    rule_facts: dict[str, Any],
) -> None:
    """Rule 5: a 5xx passes through to the global htmx error handler."""
    facts = rule_facts["rule5"]

    assert facts["status"] == 500
    assert facts["reswap"] is None
    assert facts["body_has_marker"] is True


def test_rule_6_fragments_serve_the_page_and_history_restore(
    rule_facts: dict[str, Any],
) -> None:
    """Rule 6: htmx gets the fragment, everyone else the full page."""
    facts = rule_facts["rule6"]

    assert facts["htmx_body"] == "<p>page</p>"
    assert facts["htmx_vary"] == HISTORY_VARY
    assert facts["plain_is_full_page"] is True
    assert facts["plain_has_partial"] is True
    assert facts["plain_vary"] == HISTORY_VARY
    assert facts["history_status"] == 200
    assert facts["history_is_full_page"] is True
    assert facts["history_has_partial"] is True
    assert facts["history_vary"] == HISTORY_VARY


def test_rule_7_fragment_url_opened_directly_returns_the_parent_page(
    rule_facts: dict[str, Any],
) -> None:
    """Rule 7: a non-htmx request to a fragment URL redirects to its page."""
    facts = rule_facts["rule7"]

    assert facts["plain_status"] == 302
    assert facts["plain_location"] == "/app/page/"
    assert facts["htmx_body"] == "<p>fragment</p>"


def _htmx_middleware_step():
    from quickscale_core.manifest import load_project_contract_vintage

    return next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa378b-htmx-middleware-v2"
    )


def test_contract_step_rejects_a_missing_middleware_entry(
    generated_project: Path, tmp_path: Path
) -> None:
    """The adoption proof requires the kit middleware pair."""
    import shutil

    from quickscale_core.contracts.adoption_checks import failed_content_checks

    project = tmp_path / "contract_project"
    shutil.copytree(generated_project, project)
    step = _htmx_middleware_step()

    assert failed_content_checks((step,), project, package="htmx_project") == ()

    settings_path = project / "htmx_project" / "settings" / "base.py"
    settings_path.write_text(
        settings_path.read_text().replace("    *KIT_MIDDLEWARE,\n", "", 1),
        encoding="utf-8",
    )
    failures = failed_content_checks((step,), project, package="htmx_project")

    assert [(failure.path, failure.reason) for failure in failures] == [
        ("htmx_project/settings/base.py", "target does not contain the declared text")
    ]
