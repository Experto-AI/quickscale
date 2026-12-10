"""Tests for the shared SEO context builder."""

from __future__ import annotations

import pytest

from quickscale_core.runtime.seo import build_seo, default_seo


def test_build_seo_returns_the_full_context() -> None:
    seo = build_seo(
        "A post",
        description="What the post is about",
        canonical="https://example.com/blog/a-post/",
        image="https://example.com/media/a-post.png",
        json_ld={"@type": "BlogPosting", "headline": "A post"},
        og_type="article",
    )

    assert seo == {
        "title": "A post",
        "description": "What the post is about",
        "canonical": "https://example.com/blog/a-post/",
        "image": "https://example.com/media/a-post.png",
        "json_ld": {"@type": "BlogPosting", "headline": "A post"},
        "noindex": False,
        "og_type": "article",
    }


def test_build_seo_defaults() -> None:
    assert build_seo("Home") == {
        "title": "Home",
        "description": "",
        "canonical": "",
        "image": "",
        "json_ld": None,
        "noindex": False,
        "og_type": "website",
    }


def test_default_seo_is_noindex() -> None:
    seo = default_seo("Dashboard")

    assert seo["title"] == "Dashboard"
    assert seo["noindex"] is True


def test_build_seo_accepts_a_json_ld_list() -> None:
    seo = build_seo(
        "Home",
        json_ld=[{"@type": "WebSite"}, {"@type": "Organization"}],
    )

    assert len(seo["json_ld"]) == 2


def test_build_seo_refuses_a_non_string_title() -> None:
    with pytest.raises(TypeError, match=r"seo\.title must be a string"):
        build_seo(None)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("description", 1),
        ("canonical", []),
        ("image", object()),
        ("og_type", True),
    ],
)
def test_build_seo_refuses_non_string_text(field: str, value: object) -> None:
    with pytest.raises(TypeError, match=rf"seo\.{field} must be a string"):
        build_seo("Home", **{field: value})  # type: ignore[arg-type]


def test_build_seo_refuses_a_non_boolean_noindex() -> None:
    with pytest.raises(TypeError, match=r"seo\.noindex must be a boolean"):
        build_seo("Home", noindex="yes")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "json_ld",
    ["not-an-object", 1, ["not-an-object"], [{"@type": "Thing"}, "x"]],
)
def test_build_seo_refuses_invalid_json_ld(json_ld: object) -> None:
    with pytest.raises(TypeError, match=r"seo\.json_ld must be a mapping"):
        build_seo("Home", json_ld=json_ld)  # type: ignore[arg-type]


def test_build_seo_refuses_non_serializable_json_ld() -> None:
    with pytest.raises(TypeError, match=r"seo\.json_ld must be JSON-serializable"):
        build_seo("Home", json_ld={"@type": "Thing", "value": object()})
