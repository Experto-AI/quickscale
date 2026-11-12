"""Contract tests for the shell's non-executable runtime-seam data block.

``templates/index.html`` renders ``window.__QUICKSCALE__`` through
``{% seam_config_json %}``.  The tag emits Django's ``json_script`` block, so
the seam is data rather than executable inline script and the theme's static
reader can hydrate the global before validation.
"""

from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest
from django.utils.safestring import SafeString

from quickscale_core.runtime import seam_tags

CONFIG_BLOCK = re.compile(
    r'<script id="(?P<id>[^"]+)" type="application/json">(?P<body>.*?)</script>',
    re.DOTALL,
)


@pytest.fixture
def seam_stub(monkeypatch: pytest.MonkeyPatch) -> None:
    """Resolve the seam from fixed data instead of the live settings/URLconf."""
    monkeypatch.setattr(
        seam_tags, "django_settings", SimpleNamespace(QS_ORGS_MODE="saas")
    )
    monkeypatch.setattr(
        seam_tags.seam,
        "seam_module_flags",
        lambda settings: {"blog": True, "social": False},
    )
    monkeypatch.setattr(
        seam_tags.seam,
        "seam_module_paths",
        lambda settings, reverse: {"blog": "/blog/", "social": "/social/"},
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


def _config(html: str) -> dict[str, object]:
    match = CONFIG_BLOCK.search(html)
    assert match is not None, "the tag must emit the quickscale-config data block"
    assert match.group("id") == seam_tags.SEAM_CONFIG_ELEMENT_ID
    return json.loads(match.group("body"))


def test_tag_is_registered_with_the_quickscale_seam_library() -> None:
    assert "seam_config_json" in seam_tags.register.tags


def test_tag_emits_the_full_seam_as_json_data(seam_stub: None) -> None:
    """Every seam member is present with the values the resolver returned."""
    html = seam_tags.seam_config_json(
        {"request": SimpleNamespace(org=SimpleNamespace(slug="acme"))},
        project_name="probe",
    )

    assert isinstance(html, SafeString)
    assert _config(html) == {
        "projectName": "probe",
        "modules": {"blog": True, "social": False},
        "owner": {"mode": "saas", "currentOrgSlug": "acme"},
        "modulePaths": {"blog": "/blog/", "social": "/social/"},
        "moduleApiPaths": {"orgs": "/orgs/api/"},
        "moduleDocumentPaths": {"blogIndex": "/blog/"},
    }


def test_tag_defaults_a_missing_request_to_no_current_org(seam_stub: None) -> None:
    config = _config(seam_tags.seam_config_json({}, project_name="probe"))

    assert config["owner"] == {"mode": "saas", "currentOrgSlug": None}


def test_tag_reports_solo_mode_when_the_project_is_not_saas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        seam_tags, "django_settings", SimpleNamespace(QS_ORGS_MODE="solo")
    )
    monkeypatch.setattr(seam_tags.seam, "seam_module_flags", lambda settings: {})
    monkeypatch.setattr(seam_tags.seam, "seam_module_paths", lambda s, r: {})
    monkeypatch.setattr(seam_tags.seam, "seam_module_api_paths", lambda s, r: {})
    monkeypatch.setattr(seam_tags.seam, "seam_module_document_paths", lambda s, r: {})

    config = _config(seam_tags.seam_config_json({}, project_name="probe"))

    assert config["owner"] == {"mode": "solo", "currentOrgSlug": None}


def test_tag_escapes_a_project_name_that_closes_the_script_element(
    seam_stub: None,
) -> None:
    payload = "</script><script>alert(1)</script>"

    html = seam_tags.seam_config_json({}, project_name=payload)

    assert payload not in html
    assert "</script><script>" not in html
    assert _config(html)["projectName"] == payload
