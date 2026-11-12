"""Contract tests for the generated project's report-only Content Security Policy.

The generated settings install Django's CSP middleware and send the design
system's policy as ``Content-Security-Policy-Report-Only``.  The only inline
executable script on a generated page is the shell's dark-mode bootstrap, and
its SHA-256 digest is the one hash ``script-src`` allows.  The SPA runtime seam
travels in a non-executable JSON data block instead of an inline assignment.
"""

from __future__ import annotations

import ast
import base64
import hashlib
import json
import re
import shutil
import sys
import types
from pathlib import Path

import pytest
from django.utils.csp import CSP, build_policy

from quickscale_core.generator import ProjectGenerator

SCRIPT_ELEMENT = re.compile(
    r"<script(?P<attrs>[^>]*)>(?P<body>.*?)</script>", re.DOTALL
)
CONFIG_BLOCK = re.compile(
    r'<script id="quickscale-config" type="application/json">(?P<body>.*?)</script>',
    re.DOTALL,
)


@pytest.fixture(scope="module")
def generated_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Generate one showcase_react project for the CSP contract probes."""
    output = tmp_path_factory.mktemp("generated_csp") / "csp_project"
    ProjectGenerator(theme="showcase_react").generate("csp_project", output)
    return output


def _settings_source(project: Path) -> str:
    return (project / "csp_project" / "settings" / "base.py").read_text()


def _report_only_policy(settings_source: str) -> dict[str, list[str]]:
    """Evaluate the generated ``SECURE_CSP_REPORT_ONLY`` dict literal."""
    marker = "SECURE_CSP_REPORT_ONLY = {"
    assert marker in settings_source
    body = settings_source.split(marker, 1)[1].split("\n}\n", 1)[0]
    expression = ast.parse("{" + body + "\n}", mode="eval")
    return eval(  # noqa: S307 - evaluates the generated settings' own dict literal
        compile(expression, "<generated-csp>", "eval"),
        {"CSP": CSP},
    )


def test_generated_settings_install_the_report_only_policy(
    generated_project: Path,
) -> None:
    """The middleware is registered and the policy is report-only, not enforcing."""
    settings_source = _settings_source(generated_project)

    assert '"django.middleware.csp.ContentSecurityPolicyMiddleware",' in settings_source
    assert "SECURE_CSP = {" not in settings_source

    policy = _report_only_policy(settings_source)
    assert policy["default-src"] == [CSP.SELF]
    assert policy["style-src"] == [CSP.SELF, CSP.UNSAFE_INLINE]
    assert policy["object-src"] == [CSP.NONE]
    assert policy["base-uri"] == [CSP.SELF]
    assert policy["frame-ancestors"] == [CSP.NONE]

    rendered = build_policy(policy)
    assert "script-src 'self' 'sha256-" in rendered
    assert "style-src 'self' 'unsafe-inline'" in rendered


def test_base_shell_allows_its_only_inline_script_by_hash(
    generated_project: Path,
) -> None:
    """The dark-mode bootstrap is the one inline script and its digest is allowed."""
    base_html = (generated_project / "templates" / "base.html").read_text()
    policy = _report_only_policy(_settings_source(generated_project))

    inline = [
        match
        for match in SCRIPT_ELEMENT.finditer(base_html)
        if "src=" not in match.group("attrs")
    ]
    assert len(inline) == 1, "base.html must carry exactly one inline script"

    body = inline[0].group("body")
    digest = base64.b64encode(hashlib.sha256(body.encode("utf-8")).digest()).decode()
    assert f"'sha256-{digest}'" in policy["script-src"]

    assert "quickscale_ui/js/qs-csrf.js" in base_html
    assert "<style" not in base_html
    assert not re.search(r'\sstyle="', base_html)


def test_spa_shell_has_no_inline_script(generated_project: Path) -> None:
    """The shell renders its runtime seam as data, not as an inline script."""
    index_html = (generated_project / "templates" / "index.html").read_text()

    assert "window.__QUICKSCALE__ = {" not in index_html
    assert '{% seam_config_json project_name="csp_project" %}' in index_html
    assert "{% load static quickscale_seam %}" in index_html

    # The emitted template's own script elements are external; the seam tag
    # renders a non-executable <script type="application/json"> block at
    # request time.
    for match in SCRIPT_ELEMENT.finditer(index_html):
        assert "src=" in match.group("attrs")

    assert "{% seam_module_flags %}" not in index_html
    assert "{% seam_module_paths %}" not in index_html
    # Older contract checks still verify the seam's vocabulary; the comment
    # names the parts the tag resolves.
    for marker in (
        "window.__QUICKSCALE__",
        "settings.QS_ORGS_MODE",
        "seam_module_flags",
        "seam_module_paths",
        "moduleApiPaths",
    ):
        assert marker in index_html


def test_only_the_hashed_bootstrap_uses_an_inline_script(
    generated_project: Path,
) -> None:
    """No generated template adds an executable inline script without a hash."""
    allowed_non_executable_types = (
        'type="application/json"',
        'type="application/ld+json"',
    )
    unexpected: list[str] = []

    for template_path in sorted((generated_project / "templates").rglob("*.html")):
        source = template_path.read_text()
        for match in SCRIPT_ELEMENT.finditer(source):
            attributes = match.group("attrs")
            if "src=" in attributes:
                continue
            if any(marker in attributes for marker in allowed_non_executable_types):
                continue
            if template_path.name == "base.html" and "theme-storage" in match.group(
                "body"
            ):
                continue  # the one hash-allowlisted bootstrap
            unexpected.append(str(template_path.relative_to(generated_project)))

    assert not unexpected, (
        "executable inline scripts without an allowlisted hash: "
        + ", ".join(unexpected)
    )


def test_emitted_spa_shell_compiles_and_renders_with_django(
    generated_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The emitted shell is a valid Django template and renders JSON, not script."""
    from django.conf import settings as django_settings
    from django.template import Context, Engine, Library

    if not django_settings.configured:
        django_settings.configure(
            DEBUG=False,
            SECRET_KEY="quickscale-test-key",
            USE_I18N=False,
            USE_TZ=False,
        )

    static_tags = Library()

    @static_tags.simple_tag
    def static(path: str) -> str:
        return f"/static/{path}"

    static_module = types.ModuleType("_quickscale_csp_static_tags")
    static_module.register = static_tags
    monkeypatch.setitem(sys.modules, static_module.__name__, static_module)

    from quickscale_core.runtime import seam_tags

    monkeypatch.setattr(
        seam_tags, "django_settings", types.SimpleNamespace(QS_ORGS_MODE="solo")
    )
    monkeypatch.setattr(
        seam_tags.seam, "seam_module_flags", lambda settings: {"blog": True}
    )
    monkeypatch.setattr(
        seam_tags.seam,
        "seam_module_paths",
        lambda settings, reverse: {"blog": "/blog/"},
    )
    monkeypatch.setattr(
        seam_tags.seam,
        "seam_module_api_paths",
        lambda settings, reverse: {"orgs": "/orgs/api/"},
    )
    monkeypatch.setattr(
        seam_tags.seam,
        "seam_module_document_paths",
        lambda settings, reverse: {"blogIndex": "/blog/"},
    )

    engine = Engine(
        dirs=[str(generated_project / "templates")],
        libraries={
            "static": static_module.__name__,
            "quickscale_seam": "quickscale_core.runtime.seam_tags",
        },
    )
    rendered = engine.get_template("index.html").render(
        Context({"settings": types.SimpleNamespace(DEBUG=False), "request": None})
    )

    for leaked in ("{% raw %}", "{% endraw %}", "{#", "The runtime seam below"):
        assert leaked not in rendered
    assert 'src="/static/frontend/assets/index.js"' in rendered

    config_match = CONFIG_BLOCK.search(rendered)
    assert config_match is not None
    assert json.loads(config_match.group("body"))["projectName"] == "csp_project"

    executable_inline = [
        match
        for match in SCRIPT_ELEMENT.finditer(rendered)
        if "src=" not in match.group("attrs")
        and 'type="application/json"' not in match.group("attrs")
    ]
    assert executable_inline == []


def _sa377b_step():
    from quickscale_core.manifest import load_project_contract_vintage

    return next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa377b-strict-csp-report-only"
    )


def test_contract_step_witnesses_the_spa_transport(
    generated_project: Path, tmp_path: Path
) -> None:
    """The adoption proof covers the settings, shell, JSON producer and reader."""
    from quickscale_core.contracts.adoption_checks import failed_content_checks

    step = _sa377b_step()
    project = tmp_path / "contract_project"
    shutil.copytree(generated_project, project)

    assert failed_content_checks((step,), project, package="csp_project") == ()

    (project / "frontend" / "src" / "lib" / "quickScaleConfig.ts").unlink()
    failures = failed_content_checks((step,), project, package="csp_project")

    assert [failure.path for failure in failures] == [
        "frontend/src/lib/quickScaleConfig.ts"
    ]


def test_contract_step_rejects_the_pre_change_shell(tmp_path: Path) -> None:
    """A project that keeps the inline assignment cannot record the step."""
    from quickscale_core.contracts.adoption_checks import failed_content_checks

    project = tmp_path / "partial_project"
    package_settings = project / "csp_project" / "settings"
    (project / "templates").mkdir(parents=True)
    (project / "frontend" / "src" / "lib").mkdir(parents=True)
    package_settings.mkdir(parents=True)

    (package_settings / "base.py").write_text(
        "SECURE_CSP_REPORT_ONLY = {}\n", encoding="utf-8"
    )
    (project / "templates" / "base.html").write_text(
        '<script src="/static/quickscale_ui/js/qs-csrf.js"></script>\n',
        encoding="utf-8",
    )
    (project / "templates" / "index.html").write_text(
        "<script>window.__QUICKSCALE__ = {}</script>\n", encoding="utf-8"
    )
    (project / "frontend" / "src" / "lib" / "quickScaleConfig.ts").write_text(
        "export const SEAM_CONFIG_ELEMENT_ID = 'quickscale-config'\n",
        encoding="utf-8",
    )
    (project / "frontend" / "src" / "main.tsx").write_text(
        "hydrateQuickScaleConfig()\n", encoding="utf-8"
    )

    failures = failed_content_checks((_sa377b_step(),), project, package="csp_project")

    assert [failure.path for failure in failures] == ["templates/index.html"]
