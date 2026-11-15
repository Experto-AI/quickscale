"""Contract tests for the generated project's enforcing Content Security Policy.

The generated settings install Django's CSP middleware and send the design
system's policy as the enforcing ``Content-Security-Policy`` header; local
development keeps the same policy report-only for the Vite dev server's inline
preamble.  The only inline executable script on generated pages is the kit's
fixed pre-paint theme bootstrap: the shell emits it on pages without an SEO
head and ``qs_head`` emits it on SEO pages.  Its SHA-256 digest is the one hash
``script-src`` allows.  The retired SPA's runtime seam is gone; every page is a
Django template.
"""

from __future__ import annotations

import ast
import base64
import hashlib
import re
import shutil
from pathlib import Path

import pytest
from django.utils.csp import CSP, build_policy

from quickscale_core.generator import ProjectGenerator
from quickscale_ui.theme import (
    THEME_BOOTSTRAP_SCRIPT,
    theme_bootstrap_csp_sources,
    theme_bootstrap_hash,
)

SCRIPT_ELEMENT = re.compile(
    r"<script(?P<attrs>[^>]*)>(?P<body>.*?)</script>", re.DOTALL
)


@pytest.fixture(scope="module")
def generated_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Generate one showcase_react project for the CSP contract probes."""
    output = tmp_path_factory.mktemp("generated_csp") / "csp_project"
    ProjectGenerator(theme="showcase_react").generate("csp_project", output)
    return output


def _settings_source(project: Path) -> str:
    return (project / "csp_project" / "settings" / "base.py").read_text()


def _local_settings_source(project: Path) -> str:
    return (project / "csp_project" / "settings" / "local.py").read_text()


def _enforcing_policy(settings_source: str) -> dict[str, list[str]]:
    """Evaluate the generated ``SECURE_CSP`` dict literal."""
    marker = "SECURE_CSP = {"
    assert marker in settings_source
    body = settings_source.split(marker, 1)[1].split("\n}\n", 1)[0]
    expression = ast.parse("{" + body + "\n}", mode="eval")
    return eval(  # noqa: S307 - evaluates the generated settings' own dict literal
        compile(expression, "<generated-csp>", "eval"),
        {"CSP": CSP},
    )


def test_generated_settings_enforce_the_policy(generated_project: Path) -> None:
    """The middleware is registered and the base policy is enforcing."""
    settings_source = _settings_source(generated_project)

    assert '"django.middleware.csp.ContentSecurityPolicyMiddleware",' in settings_source
    assert "SECURE_CSP_REPORT_ONLY" not in settings_source
    assert "CSP_POLICY = SECURE_CSP" in settings_source

    policy = _enforcing_policy(settings_source)
    assert policy["default-src"] == [CSP.SELF]
    assert policy["style-src"] == [CSP.SELF, CSP.UNSAFE_INLINE]
    assert policy["frame-src"] == [
        CSP.SELF,
        "https://www.youtube.com",
        "https://www.tiktok.com",
    ]
    assert policy["object-src"] == [CSP.NONE]
    assert policy["base-uri"] == [CSP.SELF]
    assert policy["frame-ancestors"] == [CSP.NONE]

    rendered = build_policy(policy)
    assert "script-src 'self' 'sha256-" in rendered
    assert "style-src 'self' 'unsafe-inline'" in rendered


def test_local_development_keeps_the_policy_report_only(
    generated_project: Path,
) -> None:
    """DEBUG downgrades the same policy to Report-Only for the Vite preamble."""
    local_source = _local_settings_source(generated_project)

    assert "DEBUG = True" in local_source
    assert "SECURE_CSP_REPORT_ONLY = CSP_POLICY" in local_source
    assert "SECURE_CSP = {}" in local_source


def test_social_gallery_frames_are_allowed(generated_project: Path) -> None:
    """The shipped social gallery's provider frames survive enforcement."""
    policy = _enforcing_policy(_settings_source(generated_project))
    frame_src = policy["frame-src"]

    assert "https://www.youtube.com" in frame_src
    assert "https://www.tiktok.com" in frame_src

    embeds = (generated_project / "templates" / "social" / "embeds.html").read_text()
    assert 'src="{{ embed.embed_url }}"' in embeds


def test_an_injected_inline_script_has_no_allowed_hash(
    generated_project: Path,
) -> None:
    """The enforcing policy blocks every inline script but the bootstrap."""

    policy = _enforcing_policy(_settings_source(generated_project))
    script_src = policy["script-src"]

    assert script_src[0] == CSP.SELF
    assert len(script_src) == 2, (
        "script-src must name only 'self' and the one fixed bootstrap hash"
    )
    base_html = (generated_project / "templates" / "base.html").read_text()
    inline = [
        match
        for match in SCRIPT_ELEMENT.finditer(base_html)
        if "src=" not in match.group("attrs")
    ]
    body = inline[0].group("body")
    digest = base64.b64encode(hashlib.sha256(body.encode("utf-8")).digest()).decode()
    assert set(script_src[1:]) == {f"'sha256-{digest}'"}
    assert set(theme_bootstrap_csp_sources()) == {f"'sha256-{digest}'"}
    assert not any("'unsafe-inline'" in source for source in script_src)
    assert not any("'unsafe-eval'" in source for source in script_src)
    assert not any(source.startswith("'nonce-") for source in script_src)

    injected_body = "window.__injected = true"
    injected_digest = base64.b64encode(
        hashlib.sha256(injected_body.encode("utf-8")).digest()
    ).decode()
    assert f"'sha256-{injected_digest}'" not in script_src

    rendered = build_policy(policy)
    script_directive = rendered.split("script-src ", 1)[1].split(";", 1)[0]
    assert "'unsafe-inline'" not in script_directive
    assert "'unsafe-eval'" not in script_directive


def test_seo_head_bootstrap_hash_is_allowed(generated_project: Path) -> None:
    """SEO pages emit the kit bootstrap; its hash must be allowed too."""
    policy = _enforcing_policy(_settings_source(generated_project))

    assert set(theme_bootstrap_csp_sources()) <= set(policy["script-src"])


def test_base_shell_allows_its_only_inline_script_by_hash(
    generated_project: Path,
) -> None:
    """The shell's bootstrap is the kit's script and is allowed by its hash."""
    base_html = (generated_project / "templates" / "base.html").read_text()
    policy = _enforcing_policy(_settings_source(generated_project))

    inline = [
        match
        for match in SCRIPT_ELEMENT.finditer(base_html)
        if "src=" not in match.group("attrs")
    ]
    assert len(inline) == 1, "base.html must carry exactly one inline script"

    body = inline[0].group("body")
    digest = base64.b64encode(hashlib.sha256(body.encode("utf-8")).digest()).decode()
    assert body == THEME_BOOTSTRAP_SCRIPT
    assert policy["script-src"] == [CSP.SELF, f"'sha256-{digest}'"]
    assert theme_bootstrap_hash() == f"sha256-{digest}"
    assert (
        "'sha256-0HyFNArB96mwiI1WNhI+pC0W0FUeLqEPSJZCHJVO4Z4='"
        not in policy["script-src"]
    )

    assert "quickscale_ui/js/qs-csrf.js" in base_html
    assert "<style" not in base_html
    assert not re.search(r'\sstyle="', base_html)


def test_changed_shell_bootstrap_is_not_allowed(
    generated_project: Path,
) -> None:
    """Changing the fixed bootstrap text moves its digest out of the policy."""
    base_html = (generated_project / "templates" / "base.html").read_text()
    policy = _enforcing_policy(_settings_source(generated_project))
    inline = [
        match
        for match in SCRIPT_ELEMENT.finditer(base_html)
        if "src=" not in match.group("attrs")
    ]
    body = inline[0].group("body")
    mutated = body.replace('"qs-theme"', '"theme-storage"')
    assert mutated != body

    digest = base64.b64encode(hashlib.sha256(mutated.encode("utf-8")).digest()).decode()
    assert f"'sha256-{digest}'" not in policy["script-src"]


def test_generated_shell_loads_the_failure_detector(generated_project: Path) -> None:
    """Every generated page loads the kit script and mounts its report view."""
    source = (generated_project / "templates" / "base.html").read_text()
    assert "quickscale_ui/js/qs-errors.js" in source

    urls_source = (generated_project / "csp_project" / "urls.py").read_text()
    assert 'include("quickscale_ui.urls")' in urls_source


def test_server_shell_has_no_spa_seam(generated_project: Path) -> None:
    """The generated theme no longer ships the SPA document or its seam."""
    templates = generated_project / "templates"
    assert not (templates / "index.html").exists()

    html = "\n".join(path.read_text() for path in sorted(templates.rglob("*.html")))
    assert "quickscale_seam" not in html
    assert "seam_config_json" not in html
    assert "window.__QUICKSCALE__" not in html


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
            if (
                template_path.name == "base.html"
                and match.group("body") == THEME_BOOTSTRAP_SCRIPT
            ):
                continue  # the shell's copy of the hash-allowlisted kit bootstrap
            unexpected.append(str(template_path.relative_to(generated_project)))

    assert not unexpected, (
        "executable inline scripts without an allowlisted hash: "
        + ", ".join(unexpected)
    )


def _sa377b_step():
    from quickscale_core.manifest import load_project_contract_vintage

    return next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa377b-strict-csp-report-only-v2"
    )


def _sa377c_step():
    from quickscale_core.manifest import load_project_contract_vintage

    return next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa377c-strict-csp-enforcing"
    )


def _sa377c1_step():
    from quickscale_core.manifest import load_project_contract_vintage

    return next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa377c1-strict-csp-enforcing-alias"
    )


def _sa392b_step():
    from quickscale_core.manifest import load_project_contract_vintage

    return next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa392b-dark-mode-shell"
    )


def test_contract_step_witnesses_the_csp_shell(
    generated_project: Path, tmp_path: Path
) -> None:
    """The adoption proof covers the enforcing policy and the shell script."""
    from quickscale_core.contracts.adoption_checks import failed_content_checks

    step = _sa377b_step()
    project = tmp_path / "contract_project"
    shutil.copytree(generated_project, project)

    assert failed_content_checks((step,), project, package="csp_project") == ()

    base_path = project / "csp_project" / "settings" / "base.py"
    base_path.write_text(base_path.read_text().replace("SECURE_CSP", "CSP_DISABLED"))
    failures = failed_content_checks((step,), project, package="csp_project")

    assert [failure.path for failure in failures] == ["csp_project/settings/base.py"]


def test_contract_step_rejects_the_pre_change_shell(tmp_path: Path) -> None:
    """A project that omits the kit CSRF script cannot record the step."""
    from quickscale_core.contracts.adoption_checks import failed_content_checks

    project = tmp_path / "partial_project"
    package_settings = project / "csp_project" / "settings"
    (project / "templates").mkdir(parents=True)
    package_settings.mkdir(parents=True)

    (package_settings / "base.py").write_text("SECURE_CSP = {}\n", encoding="utf-8")
    (project / "templates" / "base.html").write_text(
        "<html><body>pre-change shell</body></html>\n", encoding="utf-8"
    )

    failures = failed_content_checks((_sa377b_step(),), project, package="csp_project")

    assert [failure.path for failure in failures] == ["templates/base.html"]


def test_enforcing_step_requires_the_enforcing_policy_and_dev_downgrade(
    generated_project: Path, tmp_path: Path
) -> None:
    """A project that keeps report-only base settings cannot record enforcement."""
    from quickscale_core.contracts.adoption_checks import failed_content_checks

    step = _sa377c_step()
    project = tmp_path / "enforcing_project"
    shutil.copytree(generated_project, project)
    base_path = project / "csp_project" / "settings" / "base.py"
    local_path = project / "csp_project" / "settings" / "local.py"

    assert failed_content_checks((step,), project, package="csp_project") == ()

    base_path.write_text(
        base_path.read_text().replace("SECURE_CSP = {", "SECURE_CSP_REPORT_ONLY = {", 1)
    )
    local_path.write_text(
        local_path.read_text().replace(
            "SECURE_CSP_REPORT_ONLY = CSP_POLICY  # noqa: F405\n", ""
        )
    )

    failures = failed_content_checks((step,), project, package="csp_project")

    assert [(failure.path, failure.reason) for failure in failures] == [
        ("csp_project/settings/base.py", "target does not contain the declared text"),
        (
            "csp_project/settings/local.py",
            "target does not contain the declared text",
        ),
    ]


def test_alias_step_requires_the_captured_policy(
    generated_project: Path, tmp_path: Path
) -> None:
    """A project that reassigns SECURE_CSP without the alias cannot record."""
    from quickscale_core.contracts.adoption_checks import failed_content_checks

    step = _sa377c1_step()
    project = tmp_path / "alias_project"
    shutil.copytree(generated_project, project)
    base_path = project / "csp_project" / "settings" / "base.py"
    local_path = project / "csp_project" / "settings" / "local.py"

    assert failed_content_checks((step,), project, package="csp_project") == ()

    base_path.write_text(base_path.read_text().replace("CSP_POLICY = SECURE_CSP\n", ""))
    local_path.write_text(
        local_path.read_text().replace(
            "SECURE_CSP_REPORT_ONLY = CSP_POLICY", "SECURE_CSP_REPORT_ONLY = SECURE_CSP"
        )
    )

    failures = failed_content_checks((step,), project, package="csp_project")

    assert [failure.path for failure in failures] == [
        "csp_project/settings/base.py",
        "csp_project/settings/local.py",
    ]


def test_dark_mode_step_witnesses_the_shell(
    generated_project: Path, tmp_path: Path
) -> None:
    """The adoption step covers the toggle and the single kit bootstrap."""
    from quickscale_core.contracts.adoption_checks import failed_content_checks

    step = _sa392b_step()
    project = tmp_path / "dark_mode_project"
    shutil.copytree(generated_project, project)

    assert failed_content_checks((step,), project, package="csp_project") == ()

    base_path = project / "templates" / "base.html"
    original_base = base_path.read_text()
    base_path.write_text(original_base.replace("{% qs_theme_toggle %}", ""))
    failures = failed_content_checks((step,), project, package="csp_project")
    assert [failure.path for failure in failures] == ["templates/base.html"]

    base_path.write_text(
        original_base.replace('const key = "qs-theme";', 'const key = "theme-storage";')
    )
    failures = failed_content_checks((step,), project, package="csp_project")
    assert [failure.path for failure in failures] == ["templates/base.html"]

    base_path.write_text(original_base)
    settings_path = project / "csp_project" / "settings" / "base.py"
    settings_path.write_text(
        settings_path.read_text().replace(
            "SHA-256 hash of the one fixed",
            "SHA-256 hashes of the two fixed",
        )
    )
    failures = failed_content_checks((step,), project, package="csp_project")
    assert [failure.path for failure in failures] == ["csp_project/settings/base.py"]
