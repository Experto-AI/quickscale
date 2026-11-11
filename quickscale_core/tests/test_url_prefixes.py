"""Tests for declared module URL mounts and their overlap rule."""

from __future__ import annotations

from quickscale_core.manifest.schema import ModuleManifest
from quickscale_core.url_prefixes import (
    UrlPrefixOverlap,
    declared_url_includes,
    find_url_prefix_overlaps,
)


def _manifest(name: str, *projections: dict[str, object]) -> ModuleManifest:
    """Build a manifest carrying only the given wiring projections."""
    return ModuleManifest(
        name=name,
        version="0.90.0",
        wiring_projections=[dict(projection) for projection in projections],
    )


def _static(field: str, *pairs: tuple[str, str]) -> dict[str, object]:
    return {
        "wiring_field": field,
        "derivation_type": "static",
        "expression": {"value": [list(pair) for pair in pairs]},
    }


class TestDeclaredUrlIncludes:
    """A manifest's URL mounts are read from its wiring projections."""

    def test_static_url_includes_are_declared(self) -> None:
        manifest = _manifest(
            "blog",
            _static("url_includes", ("blog/", "quickscale_modules_blog.urls")),
        )

        assert declared_url_includes(manifest) == (
            ("blog/", "quickscale_modules_blog.urls"),
        )

    def test_pre_home_includes_come_first(self) -> None:
        manifest = _manifest(
            "orgs",
            _static("url_includes", ("orgs/", "quickscale_modules_orgs.urls")),
            _static("pre_home_url_includes", ("home/", "home.urls")),
        )

        assert declared_url_includes(manifest) == (
            ("home/", "home.urls"),
            ("orgs/", "quickscale_modules_orgs.urls"),
        )

    def test_every_conditional_branch_is_declared(self) -> None:
        manifest = _manifest(
            "orgs",
            {
                "wiring_field": "pre_home_url_includes",
                "derivation_type": "conditional",
                "source_options": ["mode"],
                "expression": {
                    "branches": {
                        "solo": [["orgs/", "quickscale_modules_orgs.urls"]],
                        "saas": [],
                    }
                },
            },
            {
                "wiring_field": "url_includes",
                "derivation_type": "conditional",
                "source_options": ["mode"],
                "expression": {
                    "branches": {
                        "solo": [],
                        "saas": [["orgs/", "quickscale_modules_orgs.urls"]],
                    }
                },
            },
        )

        assert declared_url_includes(manifest) == (
            ("orgs/", "quickscale_modules_orgs.urls"),
            ("orgs/", "quickscale_modules_orgs.urls"),
        )

    def test_a_projection_default_is_declared(self) -> None:
        manifest = _manifest(
            "blog",
            {
                "wiring_field": "url_includes",
                "derivation_type": "direct",
                "expression": {"option": "mount"},
                "default": [["blog/", "quickscale_modules_blog.urls"]],
            },
        )

        assert declared_url_includes(manifest) == (
            ("blog/", "quickscale_modules_blog.urls"),
        )

    def test_a_non_list_contribution_declares_nothing(self) -> None:
        manifest = _manifest(
            "blog",
            {
                "wiring_field": "url_includes",
                "derivation_type": "static",
                "expression": {"value": "not-a-list"},
            },
        )

        assert declared_url_includes(manifest) == ()

    def test_non_url_projections_are_ignored(self) -> None:
        manifest = _manifest(
            "blog",
            _static("apps", ("quickscale_modules_blog",)),
            {
                "wiring_field": "spa_routes",
                "derivation_type": "static",
                "expression": {"value": [["^blog/?$", "shell"]]},
            },
        )

        assert declared_url_includes(manifest) == ()

    def test_chained_targets_are_all_returned(self) -> None:
        manifest = _manifest(
            "auth",
            _static(
                "url_includes",
                ("accounts/", "allauth.urls"),
                ("accounts/", "quickscale_modules_auth.urls"),
            ),
        )

        assert declared_url_includes(manifest) == (
            ("accounts/", "allauth.urls"),
            ("accounts/", "quickscale_modules_auth.urls"),
        )


class TestFindUrlPrefixOverlaps:
    """Only two different modules can declare overlapping mounts."""

    def test_disjoint_prefixes_do_not_overlap(self) -> None:
        declared = {
            "blog": (("blog/", "blog.urls"),),
            "listings": (("listings/", "listings.urls"),),
        }

        assert find_url_prefix_overlaps(declared) == []

    def test_same_prefix_with_different_targets_overlaps(self) -> None:
        declared = {
            "blog": (("blog/", "blog.urls"),),
            "cms": (("blog/", "cms.urls"),),
        }

        overlaps = find_url_prefix_overlaps(declared)

        assert overlaps == [
            UrlPrefixOverlap("blog", "blog/", "cms", "blog/"),
        ]
        assert "both mount URL prefix 'blog/'" in overlaps[0].describe()

    def test_same_prefix_with_identical_targets_merges(self) -> None:
        declared = {
            "blog": (("blog/", "shared.urls"),),
            "cms": (("blog/", "shared.urls"),),
        }

        assert find_url_prefix_overlaps(declared) == []

    def test_a_duplicate_pair_merges_even_when_the_owner_chains(self) -> None:
        declared = {
            "alpha": (
                ("shared/", "vendor.urls"),
                ("shared/", "alpha.urls"),
            ),
            "beta": (("shared/", "vendor.urls"),),
        }

        assert find_url_prefix_overlaps(declared) == []

    def test_a_new_target_under_an_owned_prefix_still_overlaps(self) -> None:
        declared = {
            "alpha": (
                ("shared/", "vendor.urls"),
                ("shared/", "alpha.urls"),
            ),
            "gamma": (("shared/", "other.urls"),),
        }

        assert find_url_prefix_overlaps(declared) == [
            UrlPrefixOverlap("alpha", "shared/", "gamma", "shared/"),
        ]

    def test_nested_prefixes_overlap(self) -> None:
        declared = {
            "blog": (("blog/", "blog.urls"),),
            "archive": (("blog/archive/", "archive.urls"),),
        }

        assert find_url_prefix_overlaps(declared) == [
            UrlPrefixOverlap("archive", "blog/archive/", "blog", "blog/"),
        ]

    def test_nested_prefixes_overlap_in_both_directions(self) -> None:
        declared = {
            "outer": (("shop/", "outer.urls"),),
            "inner": (("shop/api/", "inner.urls"),),
        }

        overlaps = find_url_prefix_overlaps(declared)

        assert len(overlaps) == 1
        assert overlaps[0].describe() == (
            "modules 'inner' ('shop/api/') and 'outer' ('shop/') declare "
            "overlapping URL prefixes"
        )

    def test_a_module_own_mounts_never_overlap(self) -> None:
        declared = {
            "blog": (
                ("blog/", "blog.urls"),
                ("blog/archive/", "blog.archive_urls"),
            )
        }

        assert find_url_prefix_overlaps(declared) == []

    def test_root_mount_overlaps_every_other_mount(self) -> None:
        declared = {
            "root": (("", "root.urls"),),
            "blog": (("blog/", "blog.urls"),),
        }

        assert len(find_url_prefix_overlaps(declared)) == 1

    def test_result_order_is_deterministic(self) -> None:
        declared = {
            "zulu": (
                ("z/", "z.urls"),
                ("shared/", "z.join"),
            ),
            "alpha": (
                ("a/", "a.urls"),
                ("shared/", "a.join"),
            ),
            "mike": (("z/", "m.urls"),),
        }

        overlaps = find_url_prefix_overlaps(declared)

        assert [(row.first_module, row.second_module) for row in overlaps] == [
            ("alpha", "zulu"),
            ("mike", "zulu"),
        ]
        assert [row.first_prefix for row in overlaps] == ["shared/", "z/"]
