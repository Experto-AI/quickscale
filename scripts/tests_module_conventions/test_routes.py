"""Control cases for the routes module-convention rules."""

from __future__ import annotations

import copy
from dataclasses import replace

import pytest

from scripts import check_module_conventions as checker
from scripts.tests_module_conventions._support import (
    REPO_ROOT,
    _corpus,
    _golden_module,
    _violations,
    _webhook_module,
    _with_files,
    _with_mount,
)


def test_url_route_name_control() -> None:
    module = _golden_module()
    broken = _with_files(module, urls=module.files["urls.py"].replace("'index'", "'demo_list'"))
    violations = _violations(checker.rule_7_urls, broken)
    assert any("repeats the module" in violation for violation in violations)
    assert _violations(checker.rule_7_urls, module) == []


def test_url_mount_control() -> None:
    module = _golden_module()
    manifest = dict(module.manifest)
    manifest["derivation"] = {"wiring_projections": []}
    assert _violations(checker.rule_7_urls, replace(module, manifest=manifest))


def test_url_mount_accepts_a_pre_home_include() -> None:
    """A module's URLconf may be mounted ahead of the shell (rule 7)."""
    module = _golden_module()
    manifest = copy.deepcopy(module.manifest)
    for projection in manifest["derivation"]["wiring_projections"]:
        if projection.get("wiring_field") == "url_includes":
            projection["wiring_field"] = "pre_home_url_includes"
            projection["expression"]["value"] = [["demo/", "quickscale_modules_demo.urls"]]
            break
    assert _violations(checker.rule_7_urls, replace(module, manifest=manifest)) == []


def test_url_include_literal_control() -> None:
    module = _golden_module()
    broken_keyword = _with_files(
        module,
        adapter=(
            "def build():\n"
            "    return Wiring(url_includes=[['demo/', 'quickscale_modules_demo.urls']])\n"
        ),
    )
    assert any(
        "literal url_includes" in violation
        for violation in _violations(checker.rule_7_urls, broken_keyword)
    )
    broken_assignment = _with_files(
        module,
        adapter=(
            "def build():\n"
            "    url_includes = [['demo/', 'quickscale_modules_demo.urls']]\n"
            "    return url_includes\n"
        ),
    )
    assert any(
        "literal url_includes" in violation
        for violation in _violations(checker.rule_7_urls, broken_assignment)
    )
    broken_annotated = _with_files(
        module,
        adapter=(
            "def build():\n"
            "    url_includes: list = [['demo/', 'quickscale_modules_demo.urls']]\n"
            "    return url_includes\n"
        ),
    )
    assert any(
        "literal url_includes" in violation
        for violation in _violations(checker.rule_7_urls, broken_annotated)
    )
    empty_literals = _with_files(
        module,
        adapter=(
            "def build():\n"
            "    url_includes = ()\n"
            "    if not url_includes:\n"
            "        return Wiring(url_includes=[])\n"
            "    return url_includes\n"
        ),
    )
    assert _violations(checker.rule_7_urls, empty_literals) == []
    annotated_empty = _with_files(
        module,
        adapter=("def build():\n    url_includes: list = []\n    return url_includes\n"),
    )
    assert _violations(checker.rule_7_urls, annotated_empty) == []


def test_url_prefix_collision_control() -> None:
    """Rule 41: two modules mounting one prefix with different targets fail."""
    alpha = _with_mount(_golden_module("alpha"), "shared/")
    beta = _with_mount(_golden_module("beta"), "shared/")

    violations = checker.rule_7_urls(_corpus(alpha, beta))
    assert any(
        "both mount URL prefix 'shared/' with different targets" in violation
        for violation in violations
    )

    # The identical (prefix, target) pair from two modules is the
    # equal-contribution merge rule 30 sanctions and must stay allowed.
    def _add_shared_include(module, own_mount):
        manifest = copy.deepcopy(module.manifest)
        for projection in manifest["derivation"]["wiring_projections"]:
            if projection.get("wiring_field") == "url_includes":
                projection["expression"]["value"] = [
                    [own_mount, f"quickscale_modules_{module.name}.urls"],
                    ["shared/", "quickscale_shared.urls"],
                ]
        return replace(module, manifest=manifest)

    equal_targets = _corpus(
        _add_shared_include(_golden_module("alpha"), "alpha/"),
        _add_shared_include(_golden_module("beta"), "beta/"),
    )
    assert checker.rule_7_urls(equal_targets) == []
    assert (
        checker.rule_7_urls(
            _corpus(
                _with_mount(_golden_module("alpha"), "alpha/"),
                _with_mount(_golden_module("beta"), "beta/"),
            )
        )
        == []
    )

    # One module may chain several targets under one prefix (auth composes
    # ``accounts/`` that way).
    def _chain_same_prefix(module):
        manifest = copy.deepcopy(module.manifest)
        for projection in manifest["derivation"]["wiring_projections"]:
            if projection.get("wiring_field") == "url_includes":
                projection["expression"]["value"] = [
                    ["shared/", f"quickscale_modules_{module.name}.urls"],
                    ["shared/", "quickscale_shared.urls"],
                ]
        return replace(module, manifest=manifest)

    assert checker.rule_7_urls(_corpus(_chain_same_prefix(_golden_module("alpha")))) == []


def _with_url_includes(module, *pairs: tuple[str, str]):
    """Replace one module's manifest URL includes with *pairs*."""
    manifest = copy.deepcopy(module.manifest)
    for projection in manifest["derivation"]["wiring_projections"]:
        if projection.get("wiring_field") == "url_includes":
            projection["expression"]["value"] = [list(pair) for pair in pairs]
    return replace(module, manifest=manifest)


def _extra_urlconf(route: str, name: str) -> str:
    """Return a small module URLconf declaring one named route."""
    return (
        '"""Additional module routes."""\n\n'
        "from django.urls import path\n\n"
        "from . import views\n\n"
        "urlpatterns = [\n"
        f"    path({route!r}, views.IndexView.as_view(), name={name!r}),\n"
        "]\n"
    )


def test_nested_route_ownership_control() -> None:
    """Rule 41: shared prefixes accept distinct routes and reject duplicates."""
    chained = _with_url_includes(
        _with_files(
            _golden_module(),
            **{"profile_urls.py": _extra_urlconf("profile/", "profile")},
        ),
        ("accounts/", "quickscale_modules_demo.urls"),
        ("accounts/", "quickscale_modules_demo.profile_urls"),
    )
    assert checker.rule_7_urls(_corpus(chained)) == []

    duplicate_path = _with_url_includes(
        _with_files(
            _golden_module(),
            **{"extra_urls.py": _extra_urlconf("", "extra_index")},
        ),
        ("accounts/", "quickscale_modules_demo.urls"),
        ("accounts/", "quickscale_modules_demo.extra_urls"),
    )
    violations = checker.rule_7_urls(_corpus(duplicate_path))
    assert any(
        "duplicate route path 'accounts/'" in violation
        and "'extra_index'" in violation
        and "'index'" in violation
        for violation in violations
    )


def test_inline_include_route_ownership_control() -> None:
    """Rule 41: an inline include keeps its parent prefix while checking paths."""

    def _with_urls(urls: str):
        return _with_url_includes(
            _with_files(_golden_module(), urls=urls),
            ("accounts/", "quickscale_modules_demo.urls"),
        )

    header = (
        "from django.urls import include, path\n\n"
        "from . import views\n\n"
        'app_name = "quickscale_demo"\n\n'
        "urlpatterns = [\n"
    )
    duplicate = _with_urls(
        header
        + "    path('profile/', views.IndexView.as_view(), name='profile'),\n"
        + "    path('profile/', include([\n"
        + "        path('', views.IndexView.as_view(), name='nested_profile')\n"
        + "    ])),\n"
        + "]\n"
    )
    violations = checker.rule_7_urls(_corpus(duplicate))
    assert any(
        "duplicate route path 'accounts/profile/'" in violation and "'nested_profile'" in violation
        for violation in violations
    )
    distinct = _with_urls(
        header
        + "    path('edit/', views.IndexView.as_view(), name='edit'),\n"
        + "    path('profile/', include([\n"
        + "        path('edit/', views.IndexView.as_view(), name='profile_edit')\n"
        + "    ])),\n"
        + "]\n"
    )
    assert checker.rule_7_urls(_corpus(distinct)) == []
    tuple_duplicate = _with_urls(
        header
        + "    path('profile/', views.IndexView.as_view(), name='profile'),\n"
        + "    path('profile/', include((\n"
        + "        (path('', views.IndexView.as_view(), name='nested_tuple_profile'),),\n"
        + "        'quickscale_demo',\n"
        + "    ))),\n"
        + "]\n"
    )
    tuple_violations = checker.rule_7_urls(_corpus(tuple_duplicate))
    assert any(
        "duplicate route path 'accounts/profile/'" in violation
        and "'nested_tuple_profile'" in violation
        for violation in tuple_violations
    )
    tuple_distinct = _with_urls(
        header
        + "    path('edit/', views.IndexView.as_view(), name='edit'),\n"
        + "    path('profile/', include((\n"
        + "        (path('edit/', views.IndexView.as_view(), name='profile_edit_tuple'),),\n"
        + "        'quickscale_demo',\n"
        + "    ))),\n"
        + "]\n"
    )
    assert checker.rule_7_urls(_corpus(tuple_distinct)) == []


def test_nested_target_mount_ownership_control() -> None:
    """Rule 41: a module URLconf may not include a manifest target again."""
    nested = _with_url_includes(
        _with_files(
            _golden_module(),
            urls=(
                "from django.urls import include, path\n\n"
                "from . import views\n\n"
                'app_name = "quickscale_demo"\n\n'
                "urlpatterns = [\n"
                "    path('', include('vendor.urls')),\n"
                "    path('profile/', views.IndexView.as_view(), name='profile'),\n"
                "]\n"
            ),
        ),
        ("accounts/", "vendor.urls"),
        ("accounts/", "quickscale_modules_demo.urls"),
    )
    violations = checker.rule_7_urls(_corpus(nested))
    assert any(
        "URL mount 'accounts/' to target 'vendor.urls' is repeated" in violation
        for violation in violations
    )
    assert checker.rule_7_urls(_corpus(_golden_module())) == []


@pytest.mark.parametrize("targets", [("vendor.urls", "alpha.urls"), ("alpha.urls", "vendor.urls")])
@pytest.mark.parametrize("duplicate_index", [0, 1])
@pytest.mark.parametrize("chain_bucket", ["pre", "post", "split"])
@pytest.mark.parametrize("duplicate_bucket", ["pre", "post"])
def test_url_chain_duplicate_control(
    targets, duplicate_index, chain_bucket, duplicate_bucket
) -> None:
    """The harness admits every existing chain pair, never a new module's target."""
    from scripts.module_conventions.rules_routes import _url_prefix_collision_violations

    def module_with_buckets(name, pre, post):
        module = _golden_module(name)
        manifest = copy.deepcopy(module.manifest)
        manifest["derivation"]["wiring_projections"] = [
            {"wiring_field": field, "derivation_type": "static", "expression": {"value": pairs}}
            for field, pairs in (("pre_home_url_includes", pre), ("url_includes", post))
        ]
        return replace(module, manifest=manifest)

    pairs = [["shared/", target] for target in targets]
    pre = pairs if chain_bucket == "pre" else pairs[:1] if chain_bucket == "split" else []
    post = pairs if chain_bucket == "post" else pairs[1:] if chain_bucket == "split" else []
    alpha = module_with_buckets("alpha", pre, post)
    duplicate = [pairs[duplicate_index]]
    beta = module_with_buckets(
        "beta",
        duplicate if duplicate_bucket == "pre" else [],
        duplicate if duplicate_bucket == "post" else [],
    )
    assert _url_prefix_collision_violations(_corpus(alpha, beta)) == []
    gamma = module_with_buckets("gamma", [], [["shared/", "other.urls"]])
    assert _url_prefix_collision_violations(_corpus(alpha, beta, gamma)) == [
        "rule 7: modules 'alpha' and 'gamma' both mount URL prefix 'shared/' with different targets"
    ]


def test_dev_proxy_mount_literal_control() -> None:
    """Rule 7: a hand-listed module mount in the Vite config fails."""
    module = _golden_module()
    vite_config = "generator/templates/themes/showcase_react/vite.config.ts"

    literal = replace(
        _corpus(module),
        core_files={
            vite_config: ("const proxy = {\n  '/demo': { target: 'http://localhost:8000' },\n}\n")
        },
    )
    assert any(
        "module 'demo' mount '/demo' is written as a dev-proxy route literal" in violation
        for violation in checker.rule_7_urls(literal)
    )

    # A route-pattern spelling of the mount is still the mount written by
    # hand.
    route_pattern = replace(
        _corpus(module),
        core_files={vite_config: "proxy: { '^/demo/': {} }\n"},
    )
    assert any(
        "dev-proxy route literal" in violation for violation in checker.rule_7_urls(route_pattern)
    )

    # The derived config imports the managed list and keeps only core routes.
    derived = replace(
        _corpus(module),
        core_files={
            vite_config: (
                "import { QS_DEV_PROXY_ROUTES } from './src/quickscaleRoutes'\n"
                "const proxy = { '/admin': { target: 'http://localhost:8000' } }\n"
            )
        },
    )
    assert checker.rule_7_urls(derived) == []

    # A longer segment is not the module's mount.
    longer = replace(
        _corpus(module),
        core_files={vite_config: "const proxy = { '/demoroll': {} }\n"},
    )
    assert checker.rule_7_urls(longer) == []

    # A dotted sibling path is a distinct proxy key, not the mount.
    dotted = replace(
        _corpus(module),
        core_files={vite_config: "const proxy = { '/demo.v2': {} }\n"},
    )
    assert checker.rule_7_urls(dotted) == []
    assert checker.rule_7_urls(_corpus(module)) == []


def test_dev_proxy_default_only_mount_control() -> None:
    """Rule 7 sees a mount that only a projection's default declares."""
    module = _golden_module()
    manifest = copy.deepcopy(module.manifest)
    manifest["derivation"]["wiring_projections"] = [
        {
            "wiring_field": "url_includes",
            "derivation_type": "conditional",
            "expression": {"branches": {}},
            "default": [["demo/", "quickscale_modules_demo.urls"]],
        }
    ]
    vite_config = "generator/templates/themes/showcase_react/vite.config.ts"
    literal = replace(module, manifest=manifest)
    corpus_with_literal = replace(
        _corpus(literal),
        core_files={vite_config: "const proxy = { '/demo': {} }\n"},
    )
    assert any(
        "dev-proxy route literal" in violation
        for violation in checker.rule_7_urls(corpus_with_literal)
    )


def test_dev_proxy_option_scoped_mount_control() -> None:
    """Rule 7 sees an option mount with the loader's default static type."""
    module = _golden_module()
    manifest = copy.deepcopy(module.manifest)
    manifest["derivation"]["option_derivations"]["cdn_url"]["wiring_projections"] = [
        {
            "wiring_field": "url_includes",
            "expression": {"value": [["demo-preview/", "quickscale_modules_demo.urls"]]},
        }
    ]
    vite_config = "generator/templates/themes/showcase_react/vite.config.ts"
    literal = replace(module, manifest=manifest)
    corpus_with_literal = replace(
        _corpus(literal),
        core_files={vite_config: "const proxy = { '/demo-preview': {} }\n"},
    )
    assert any(
        "dev-proxy route literal" in violation
        for violation in checker.rule_7_urls(corpus_with_literal)
    )


def test_theme_api_literal_control() -> None:
    """Rule 41: a /<mount>/api literal in the theme TypeScript fails."""
    module = _golden_module()
    theme_file = "generator/templates/themes/showcase_react/src/hooks/useDemo.ts"

    literal = replace(
        _corpus(module),
        core_files={theme_file: "export const base = '/demo/api/'\n"},
    )
    assert any(
        "module 'demo' API path '/demo/api' is written as a literal" in violation
        for violation in checker.rule_7_urls(literal)
    )

    interpolated = replace(
        _corpus(module),
        core_files={theme_file: "const base = `/demo/api/${slug}`\n"},
    )
    assert any(
        "written as a literal" in violation for violation in checker.rule_7_urls(interpolated)
    )

    # A route-pattern spelling of the mount is still the mount written by
    # hand; prose and patterns both fail.
    route_pattern = replace(
        _corpus(module),
        core_files={theme_file: "const help = 'through `/demo/api/:slug/` only'\n"},
    )
    assert any(
        "written as a literal" in violation for violation in checker.rule_7_urls(route_pattern)
    )

    # The theme's own test files build fetch targets by hand.
    test_file = replace(
        _corpus(module),
        core_files={
            "generator/templates/themes/showcase_react/src/test/useDemo.test.ts": (
                "const base = '/demo/api/'\n"
            )
        },
    )
    assert checker.rule_7_urls(test_file) == []

    # A TS file outside the theme is not the theme's client.
    outside_theme = replace(
        _corpus(module),
        core_files={
            "generator/templates/project_name/static/app.ts": "const base = '/demo/api/'\n"
        },
    )
    assert checker.rule_7_urls(outside_theme) == []
    assert checker.rule_7_urls(_corpus(module)) == []


def test_apps_and_middleware_literal_control() -> None:
    """Wiring literals beyond url_includes fail rule 7 (proposal 18)."""
    module = _golden_module()
    literal_apps = _with_files(
        module,
        adapter=("def build():\n    return Wiring(apps=['quickscale_modules_demo'])\n"),
    )
    assert any(
        "literal apps" in violation for violation in _violations(checker.rule_7_urls, literal_apps)
    )
    literal_middleware = _with_files(
        module,
        adapter=(
            "def build():\n"
            "    middleware = ['demo.middleware.TenantMiddleware']\n"
            "    return Wiring(middleware=middleware)\n"
        ),
    )
    assert any(
        "declares a literal middleware" in violation
        for violation in _violations(checker.rule_7_urls, literal_middleware)
    )
    appended = _with_files(
        module,
        adapter=(
            "def build():\n"
            "    apps = []\n"
            "    apps.append('quickscale_modules_demo')\n"
            "    return Wiring(apps=apps)\n"
        ),
    )
    assert any(
        "appends a literal to apps" in violation
        for violation in _violations(checker.rule_7_urls, appended)
    )
    empty_literals = _with_files(
        module,
        adapter=("def build():\n    return Wiring(apps=(), middleware=())\n"),
    )
    assert _violations(checker.rule_7_urls, empty_literals) == []


def test_url_mount_template_literal_control() -> None:
    """A mount literal in a generator `.j2` file fails rule 7 (gap 13)."""
    module = _golden_module()
    template = replace(
        _corpus(module),
        core_files={
            "generator/templates/project_name/sample.j2": ('re_path(r"^demo/?$", demo_shell)\n')
        },
    )
    assert any(
        "mount 'demo/' is written as a literal" in violation
        for violation in checker.rule_7_urls(template)
    )
    outside_root = replace(
        _corpus(module),
        core_files={"generator/notes.j2": 're_path(r"^demo/?$", demo_shell)\n'},
    )
    assert checker.rule_7_urls(outside_root) == []
    assert checker.rule_7_urls(_corpus(module)) == []
    single_quoted = replace(
        _corpus(module),
        core_files={
            "generator/templates/project_name/sample.j2": ("re_path(r'^demo/?$', demo_shell)\n")
        },
    )
    assert any(
        "mount 'demo/' is written as a literal" in violation
        for violation in checker.rule_7_urls(single_quoted)
    )
    ordinary_string = replace(
        _corpus(module),
        core_files={
            "generator/templates/project_name/sample.j2": ('re_path("^demo/?$", demo_shell)\n')
        },
    )
    assert any(
        "mount 'demo/' is written as a literal" in violation
        for violation in checker.rule_7_urls(ordinary_string)
    )
    # A route whose path only shares the mount's prefix is not a copy of the
    # mount and must stay allowed.
    longer_prefix = replace(
        _corpus(module),
        core_files={
            "generator/templates/project_name/sample.j2": (
                're_path("^demographics/?$", demographics_shell)\n'
            )
        },
    )
    assert checker.rule_7_urls(longer_prefix) == []
    hyphenated_prefix = replace(
        _corpus(module),
        core_files={
            "generator/templates/project_name/sample.j2": (
                're_path("^demo-roll/?$", demo_roll_shell)\n'
                "re_path(r'^demo-roll/?$', demo_roll_shell)\n"
            )
        },
    )
    assert checker.rule_7_urls(hyphenated_prefix) == []
    html_literal = replace(
        _corpus(module),
        core_files={"generator/templates/project_name/sample.j2": '<a href="/demo/">Demo</a>\n'},
    )
    assert any(
        "mount 'demo/' is written as a literal" in violation
        for violation in checker.rule_7_urls(html_literal)
    )
    # A quoted path beneath the mount repeats the mount too.
    html_subpath_literal = replace(
        _corpus(module),
        core_files={
            "generator/templates/project_name/sample.j2": ('<a href="/demo/thanks/">Thanks</a>\n')
        },
    )
    assert any(
        "mount 'demo/' is written as a literal" in violation
        for violation in checker.rule_7_urls(html_subpath_literal)
    )
    quoted_longer_prefix = replace(
        _corpus(module),
        core_files={
            "generator/templates/project_name/sample.j2": (
                '<a href="/demographics/list/">Demographics</a>\n'
            )
        },
    )
    assert checker.rule_7_urls(quoted_longer_prefix) == []


def test_template_page_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        **{"templates/quickscale_demo/page.html": "<html><body>page</body></html>\n"},
    )
    violations = _violations(checker.rule_8_templates, broken)
    assert any("does not extend" in violation for violation in violations)
    assert any("emits <html>" in violation for violation in violations)
    assert _violations(checker.rule_8_templates, module) == []


def test_template_tag_library_stem_control() -> None:
    """Rule 8 requires a module template-tag library to carry the module stem."""
    module = _golden_module()
    library = _with_files(module, **{"templatetags/reports.py": "x = 1\n"})
    assert any(
        "template tag library 'reports' lacks the quickscale_demo stem" in violation
        for violation in _violations(checker.rule_8_templates, library)
    )


def test_json_api_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from django.http import JsonResponse\n\n\ndef index():\n    return JsonResponse({})\n"
        ),
    )
    assert _violations(checker.rule_9_http_apis, broken)


def test_error_body_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views='def index():\n    return {"error": {"code": "x", "message": "y"}}\n',
    )
    assert _violations(checker.rule_9_http_apis, broken)


def test_published_gate_error_shape_control() -> None:
    """Rule 9: a gate raises a declared error instead of returning a bare 402/403."""
    module = _golden_module()
    shaped_gate = (
        "from functools import wraps\n"
        "from rest_framework.exceptions import NotAuthenticated\n\n"
        "from quickscale_modules_demo.exceptions import DemoError\n\n\n"
        "def require_demo_gate():\n"
        "    def decorator(view_func):\n"
        "        @wraps(view_func)\n"
        "        def wrapped(request):\n"
        "            if not getattr(request, 'user', None):\n"
        "                raise NotAuthenticated()\n"
        "            raise DemoError('feature unavailable')\n"
        "        return wrapped\n"
        "    return decorator\n"
    )
    accepted = _with_files(module, **{"permissions.py": shaped_gate})
    assert _violations(checker.rule_9_http_apis, accepted) == []

    bare_gate = (
        "from functools import wraps\n"
        "from django.http import HttpResponse\n\n\n"
        "def require_demo_gate():\n"
        "    def decorator(view_func):\n"
        "        @wraps(view_func)\n"
        "        def wrapped(request):\n"
        "            return HttpResponse(status=402)\n"
        "        return wrapped\n"
        "    return decorator\n"
    )
    refused = _with_files(module, **{"permissions.py": bare_gate})
    assert any(
        "gate decorator require_demo_gate returns a bare HttpResponse" in violation
        for violation in _violations(checker.rule_9_http_apis, refused)
    )

    forbidden_gate = bare_gate.replace(
        "from django.http import HttpResponse",
        "from django.http import HttpResponseForbidden",
    ).replace("HttpResponse(status=402)", "HttpResponseForbidden()")
    refused_forbidden = _with_files(module, **{"permissions.py": forbidden_gate})
    assert any(
        "returns a bare HttpResponseForbidden" in violation
        for violation in _violations(checker.rule_9_http_apis, refused_forbidden)
    )

    computed_status_gate = bare_gate.replace("status=402", "status=HTTP_402")
    refused_computed = _with_files(module, **{"permissions.py": computed_status_gate})
    assert any(
        "returns a bare HttpResponse" in violation
        for violation in _violations(checker.rule_9_http_apis, refused_computed)
    )

    aliased_forbidden_gate = forbidden_gate.replace(
        "from django.http import HttpResponseForbidden",
        "from django.http import HttpResponseForbidden as Forbidden",
    ).replace("return HttpResponseForbidden()", "return Forbidden()")
    refused_aliased = _with_files(module, **{"permissions.py": aliased_forbidden_gate})
    assert any(
        "returns a bare HttpResponseForbidden" in violation
        for violation in _violations(checker.rule_9_http_apis, refused_aliased)
    )


def test_html_only_gate_exemption_control(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rule 9 sanctions a recorded HTML-only gate and rejects an unrecorded one."""
    module = _golden_module()
    bare_gate = (
        "from functools import wraps\n"
        "from django.http import HttpResponseForbidden\n\n\n"
        "def require_demo_gate():\n"
        "    def decorator(view_func):\n"
        "        @wraps(view_func)\n"
        "        def wrapped(request):\n"
        "            return HttpResponseForbidden()\n"
        "        return wrapped\n"
        "    return decorator\n"
    )
    recorded_gate = _with_files(module, **{"permissions.py": bare_gate})
    assert any(
        "gate decorator" in violation
        for violation in _violations(checker.rule_9_http_apis, recorded_gate)
    )
    monkeypatch.setattr(
        "scripts.module_conventions.rules_routes.HTML_ONLY_GATES",
        {("demo", "permissions.py", "require_demo_gate"): "HTML-only control gate"},
    )
    assert _violations(checker.rule_9_http_apis, recorded_gate) == []


def test_throttle_scope_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        **{
            "throttles.py": ("class DemoThrottle:\n    scope = 'demo_api'\n    rate = '5/hour'\n"),
        },
    )
    violations = _violations(checker.rule_32_throttles, broken)
    assert any("scope" in violation for violation in violations)
    assert any("DemoThrottle hard-codes a rate" in violation for violation in violations)
    assert any(
        "throttles.py writes a throttle rate literal '5/hour'" in violation
        for violation in violations
    )
    module_level_scope = _with_files(module, views="throttle_scope = 'demo_api'\n")
    assert any(
        "views.py throttle scope 'demo_api' lacks the quickscale_demo_ stem" in violation
        for violation in _violations(checker.rule_32_throttles, module_level_scope)
    )
    views_rate_literal = _with_files(module, views="rate = '5/hour'\n")
    assert any(
        "views.py writes a throttle rate literal '5/hour'" in violation
        for violation in _violations(checker.rule_32_throttles, views_rate_literal)
    )


def test_throttle_classes_closed_world_controls() -> None:
    """Rule 32: throttle_classes appears only empty, and only on a webhook."""
    module = _golden_module()
    assert _violations(checker.rule_32_throttles, module) == []

    class_registration = _with_files(
        module,
        views=(
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    throttle_classes = [DemoThrottle]\n"
            "    throttle_scope = 'quickscale_demo_api'\n"
        ),
    )
    assert any(
        "a throttle attaches through throttle_scope only" in violation
        for violation in _violations(checker.rule_32_throttles, class_registration)
    )

    empty_non_webhook = _with_files(
        module,
        views=(
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    throttle_classes = []\n"
        ),
    )
    assert any(
        "a throttle attaches through throttle_scope only" in violation
        for violation in _violations(checker.rule_32_throttles, empty_non_webhook)
    )

    module_level = _with_files(
        module,
        views="throttle_classes = []\n",
    )
    assert any(
        "outside a view class" in violation
        for violation in _violations(checker.rule_32_throttles, module_level)
    )

    webhook = _webhook_module("def handle(body, signature):\n    return None\n")
    assert not any(
        "throttle_classes" in violation
        for violation in _violations(checker.rule_32_throttles, webhook)
    )

    webhook_with_class = _with_files(
        webhook,
        views=webhook.files["views.py"].replace(
            "throttle_classes = []", "throttle_classes = [DemoThrottle]"
        ),
    )
    assert any(
        "declares a non-empty throttle_classes" in violation
        for violation in _violations(checker.rule_32_throttles, webhook_with_class)
    )

    as_view_override = _with_files(
        module,
        urls=module.files["urls.py"].replace(
            "views.IndexView.as_view()",
            "views.IndexView.as_view(throttle_classes=[])",
        ),
    )
    assert any(
        "as_view() supplies throttle_classes" in violation
        for violation in _violations(checker.rule_32_throttles, as_view_override)
    )

    webhook_as_view = _with_files(
        webhook,
        urls=webhook.files["urls.py"].replace(
            "views.IndexView.as_view()",
            "views.IndexView.as_view(throttle_classes=[])",
        ),
    )
    assert not any(
        "throttle_classes" in violation
        for violation in _violations(checker.rule_32_throttles, webhook_as_view)
    )


def test_template_assets_checked_without_pages() -> None:
    module = _golden_module()
    stripped = replace(
        module,
        files={
            key: value for key, value in module.files.items() if not key.startswith("templates/")
        }
        | {"static/demo/css/a.css": "body {}\n"},
    )
    assert any("root" in violation for violation in _violations(checker.rule_8_templates, stripped))


def test_page_must_fill_module_content_block() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        **{"templates/quickscale_demo/page.html": '{% extends "quickscale_demo/base.html" %}\n'},
    )
    assert any(
        "demo_content" in violation for violation in _violations(checker.rule_8_templates, broken)
    )


def test_page_may_not_extend_project_base_directly() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        **{
            "templates/quickscale_demo/page.html": (
                '{% extends "base.html" %}\n{% block demo_content %}{% endblock %}\n'
            )
        },
    )
    assert any(
        "does not extend" in violation
        for violation in _violations(checker.rule_8_templates, broken)
    )


def test_documentation_only_mentions_are_not_violations() -> None:
    module = _golden_module()
    documented = _with_files(
        module,
        views=(
            '"""Use DRF rather than JsonResponse, timezone.now() rather than '
            "datetime.now(), and never django.core.mail or send_mail here. "
            'Do not use gettext, RunSQL, or django.db.models.Index()."""\n'
        ),
    )
    assert _violations(checker.rule_9_http_apis, documented) == []
    assert _violations(checker.rule_14_model_basics, documented) == []
    assert _violations(checker.rule_20_email, documented) == []
    assert _violations(checker.rule_24_small_conventions, documented) == []
    assert _violations(checker.rule_32_throttles, documented) == []


def test_error_body_with_nonliteral_key_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "def index():\n    return {key: 1, 'error': {'code': 'invalid', 'message': 'bad'}}\n"
        ),
    )
    assert any(
        "error body" in violation for violation in _violations(checker.rule_9_http_apis, broken)
    )


def test_session_authentication_subclass_control() -> None:
    module = _golden_module()
    assert _violations(checker.rule_9_http_apis, module) == []
    broken = _with_files(
        module,
        views=(
            "from rest_framework.authentication import SessionAuthentication\n\n\n"
            "class DemoSessionAuthentication(SessionAuthentication):\n"
            "    def authenticate_header(self, request):\n"
            "        return 'Session'\n"
        ),
    )
    assert any(
        "SessionAuthentication subclass" in violation
        for violation in _violations(checker.rule_9_http_apis, broken)
    )


def test_authentication_classes_closed_world_controls() -> None:
    """Rule 9 admits core's class and the empty literal only."""
    module = _golden_module()
    drf_class = _with_files(
        module,
        views=(
            "from rest_framework.authentication import SessionAuthentication\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    authentication_classes = [SessionAuthentication]\n"
        ),
    )
    assert any(
        "names DRF's SessionAuthentication directly" in violation
        for violation in _violations(checker.rule_9_http_apis, drf_class)
    )
    qualified_drf_class = _with_files(
        module,
        views=(
            "import rest_framework.authentication\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    authentication_classes = "
            "[rest_framework.authentication.SessionAuthentication]\n"
        ),
    )
    assert any(
        "names DRF's SessionAuthentication directly" in violation
        for violation in _violations(checker.rule_9_http_apis, qualified_drf_class)
    )
    other_class = _with_files(
        module,
        views=(
            "from rest_framework.permissions import AllowAny\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    authentication_classes = [AllowAny]\n"
        ),
    )
    assert any(
        "not core's session authentication class" in violation
        for violation in _violations(checker.rule_9_http_apis, other_class)
    )
    core_class = _with_files(
        module,
        views=(
            "from quickscale_core.runtime import QuickscaleSessionAuthentication\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    authentication_classes = [QuickscaleSessionAuthentication]\n"
        ),
    )
    assert _violations(checker.rule_9_http_apis, core_class) == []
    aliased_core_namespace = _with_files(
        module,
        views=(
            "import quickscale_core.runtime as runtime\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    authentication_classes = [runtime.QuickscaleSessionAuthentication]\n"
        ),
    )
    assert _violations(checker.rule_9_http_apis, aliased_core_namespace) == []
    webhook_like = _with_files(
        module,
        views=(
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    authentication_classes = []\n"
        ),
    )
    assert _violations(checker.rule_9_http_apis, webhook_like) == []


def test_authorization_controls() -> None:
    module = _golden_module()
    assert _violations(checker.rule_19_authorization, module) == []
    staff = _with_files(module, views="def index(request, user):\n    return user.is_staff\n")
    assert any(
        "is_staff" in violation for violation in _violations(checker.rule_19_authorization, staff)
    )
    flag = _with_files(
        module,
        views='def index(request, user):\n    return getattr(user, "is_superuser", False)\n',
    )
    assert any(
        "is_superuser" in violation
        for violation in _violations(checker.rule_19_authorization, flag)
    )
    admin = _with_files(
        module,
        views=(
            "from rest_framework.permissions import IsAdminUser\n"
            "from rest_framework.views import APIView\n\n"
            "class IndexView(APIView):\n    permission_classes = [IsAdminUser]\n"
        ),
    )
    assert any(
        "IsAdminUser" in violation
        for violation in _violations(checker.rule_19_authorization, admin)
    )
    aliased_admin = _with_files(
        module,
        views=(
            "from rest_framework.permissions import IsAdminUser as AdminOnly\n"
            "from rest_framework.views import APIView\n\n"
            "class IndexView(APIView):\n    permission_classes = [AdminOnly]\n"
        ),
    )
    assert any(
        "IsAdminUser" in violation
        for violation in _violations(checker.rule_19_authorization, aliased_admin)
    )
    aliased_login = _with_files(
        module,
        views=(
            "from django.contrib.auth.views import redirect_to_login as login_redirect\n\n"
            "def index(request):\n    return login_redirect(request.get_full_path())\n"
        ),
    )
    assert any(
        "redirect_to_login" in violation
        for violation in _violations(checker.rule_19_authorization, aliased_login)
    )
    login = _with_files(
        module,
        views=(
            "from django.contrib.auth.views import redirect_to_login\n\n"
            "def index(request):\n    return redirect_to_login(request.get_full_path())\n"
        ),
    )
    assert any(
        "redirect_to_login" in violation
        for violation in _violations(checker.rule_19_authorization, login)
    )
    private_sibling = _with_files(
        module,
        **{
            "_view_invitation.py": (
                "from django.contrib.auth.views import redirect_to_login\n\n"
                "def index(request):\n"
                "    return redirect_to_login(request.get_full_path())\n"
            )
        },
    )
    assert any(
        "redirect_to_login" in violation
        for violation in _violations(checker.rule_19_authorization, private_sibling)
    )
    operator_outside_helper = _with_files(
        _golden_module("orgs"),
        **{
            "_view_context.py": (
                'def index(request, user):\n    return getattr(user, "is_superuser", False)\n'
            )
        },
    )
    assert any(
        "is_superuser" in violation
        for violation in _violations(checker.rule_19_authorization, operator_outside_helper)
    )
    suffix_sibling = _with_files(
        module,
        **{
            "_profile_views.py": (
                "from rest_framework.permissions import IsAdminUser\n"
                "from rest_framework.views import APIView\n\n"
                "class IndexView(APIView):\n    permission_classes = [IsAdminUser]\n"
            )
        },
    )
    assert any(
        "IsAdminUser" in violation
        for violation in _violations(checker.rule_19_authorization, suffix_sibling)
    )


def test_authorization_private_view_scan_controls() -> None:
    module = _golden_module()
    unscanned_class = _with_files(
        module,
        **{
            "_helpers.py": (
                "from rest_framework.permissions import IsAdminUser\n"
                "from rest_framework.views import APIView\n\n"
                "class ProfileAdminView(APIView):\n"
                "    permission_classes = [IsAdminUser]\n"
            )
        },
    )
    assert any(
        "IsAdminUser" in violation
        for violation in _violations(checker.rule_19_authorization, unscanned_class)
    )
    namespace_view = _with_files(
        module,
        **{
            "_handlers.py": (
                "import rest_framework.views as drf_views\n"
                "from rest_framework.permissions import IsAdminUser\n\n"
                "class ProfileAdminView(drf_views.APIView):\n"
                "    permission_classes = [IsAdminUser]\n"
            )
        },
    )
    assert any(
        "IsAdminUser" in violation
        for violation in _violations(checker.rule_19_authorization, namespace_view)
    )
    qualified_view = _with_files(
        module,
        **{
            "_handlers.py": (
                "import rest_framework.views\n"
                "from rest_framework.permissions import IsAdminUser\n\n"
                "class ProfileAdminView(rest_framework.views.APIView):\n"
                "    permission_classes = [IsAdminUser]\n"
            )
        },
    )
    assert any(
        "IsAdminUser" in violation
        for violation in _violations(checker.rule_19_authorization, qualified_view)
    )
    from_namespace_view = _with_files(
        module,
        **{
            "_handlers.py": (
                "from rest_framework import generics\n"
                "from rest_framework.permissions import IsAdminUser\n\n"
                "class ProfileAdminView(generics.ListAPIView):\n"
                "    permission_classes = [IsAdminUser]\n"
            )
        },
    )
    assert any(
        "IsAdminUser" in violation
        for violation in _violations(checker.rule_19_authorization, from_namespace_view)
    )
    django_namespace_view = _with_files(
        module,
        **{
            "_handlers.py": (
                "from django.views import generic\n\n"
                "class StaffOnlyPageView(generic.View):\n"
                '    allowed_flag = "is_staff"\n'
            )
        },
    )
    assert any(
        "is_staff" in violation
        for violation in _violations(checker.rule_19_authorization, django_namespace_view)
    )
    auth_namespace_view = _with_files(
        module,
        **{
            "_handlers.py": (
                "from django.contrib.auth import views\n\n"
                "class StaffOnlyLoginView(views.LoginView):\n"
                '    allowed_flag = "is_staff"\n'
            )
        },
    )
    assert any(
        "is_staff" in violation
        for violation in _violations(checker.rule_19_authorization, auth_namespace_view)
    )
    auth_view = _with_files(
        module,
        **{
            "_handlers.py": (
                "from django.contrib.auth.views import LoginView\n\n"
                "class StaffOnlyLoginView(LoginView):\n"
                '    allowed_flag = "is_staff"\n'
            )
        },
    )
    assert any(
        "is_staff" in violation
        for violation in _violations(checker.rule_19_authorization, auth_view)
    )
    unscanned_function = _with_files(
        module,
        **{
            "_handlers.py": (
                "from django.contrib.auth.views import redirect_to_login\n\n"
                "def index(request):\n"
                "    return redirect_to_login(request.get_full_path())\n"
            )
        },
    )
    assert any(
        "redirect_to_login" in violation
        for violation in _violations(checker.rule_19_authorization, unscanned_function)
    )
    non_view = _with_files(
        module,
        **{"_helpers.py": "def helper(user):\n    return user.is_staff\n"},
    )
    assert _violations(checker.rule_19_authorization, non_view) == []
    operator_helper = _with_files(
        _golden_module("orgs"),
        **{
            "permissions.py": (
                "def resolve_request_org(request, route_kwargs):\n"
                '    if getattr(request.user, "is_superuser", False):\n'
                "        return None\n"
                "    return route_kwargs\n"
            )
        },
    )
    assert _violations(checker.rule_19_authorization, operator_helper) == []
    traffic_filter = _with_files(
        _golden_module("analytics"),
        services=(
            "def _request_is_staff(request):\n"
            '    return bool(getattr(request.user, "is_staff", False))\n'
        ),
    )
    assert _violations(checker.rule_19_authorization, traffic_filter) == []
    documented = _with_files(
        module,
        views=('def index(request):\n    """redirect_to_login"""\n    return None\n'),
    )
    assert _violations(checker.rule_19_authorization, documented) == []


def test_authorization_view_class_guard_controls() -> None:
    module = _golden_module()
    unguarded_view = _with_files(
        module,
        views=(
            "from django.views.generic import TemplateView\n\n"
            "class MountPageView(TemplateView):\n"
            "    pass\n"
        ),
    )
    assert any(
        "declares no authorization guard" in violation
        for violation in _violations(checker.rule_19_authorization, unguarded_view)
    )
    guarded_views = _with_files(
        module,
        views=(
            "from django.contrib.auth.mixins import LoginRequiredMixin\n"
            "from django.views.generic import TemplateView\n"
            "from quickscale_modules_orgs.permissions import OrgRoleMixin\n"
            "from rest_framework.permissions import IsAuthenticated\n"
            "from rest_framework.views import APIView\n\n\n"
            "class DashboardPageView(LoginRequiredMixin, TemplateView):\n"
            "    pass\n\n\n"
            "class SecureAPIView(APIView):\n"
            "    permission_classes = [IsAuthenticated]\n\n\n"
            "class OrgPageView(OrgRoleMixin, TemplateView):\n"
            "    min_org_role = 'viewer'\n\n\n"
            "class DynamicAPIView(APIView):\n"
            "    def get_permissions(self):\n"
            "        return [IsAuthenticated()]\n"
        ),
    )
    assert _violations(checker.rule_19_authorization, guarded_views) == []
    inert_role_attribute = _with_files(
        module,
        views=(
            "from django.views.generic import TemplateView\n\n"
            "class InertRolePageView(TemplateView):\n"
            "    min_org_role = 'viewer'\n"
        ),
    )
    assert any(
        "declares no authorization guard" in violation
        for violation in _violations(checker.rule_19_authorization, inert_role_attribute)
    )
    inert_page_permission_classes = _with_files(
        module,
        views=(
            "from django.views.generic import TemplateView\n"
            "from rest_framework.permissions import IsAuthenticated\n\n"
            "class DashboardPageView(TemplateView):\n"
            "    permission_classes = [IsAuthenticated]\n"
        ),
    )
    assert any(
        "declares no authorization guard" in violation
        for violation in _violations(checker.rule_19_authorization, inert_page_permission_classes)
    )
    aliased_allow_any = _with_files(
        module,
        views=(
            "from rest_framework.permissions import AllowAny as PublicAccess\n"
            "from rest_framework.views import APIView\n\n"
            "class PublicAPIView(APIView):\n"
            "    permission_classes = [PublicAccess]\n\n"
            "    def get(self, request):\n"
            "        if not request.user.is_authenticated:\n"
            "            raise PermissionError\n"
            "        return None\n"
        ),
    )
    assert any(
        "reads request.user.is_authenticated" in violation
        for violation in _violations(checker.rule_19_authorization, aliased_allow_any)
    )
    wrapper_mixin_guard = _with_files(
        module,
        views=(
            "from django.contrib.auth.mixins import LoginRequiredMixin\n"
            "from django.views.generic import TemplateView\n\n"
            "class SecureMixin(LoginRequiredMixin):\n"
            "    pass\n\n"
            "class DashboardView(SecureMixin, TemplateView):\n"
            "    pass\n"
        ),
    )
    assert _violations(checker.rule_19_authorization, wrapper_mixin_guard) == []
    sibling_alias_isolation = _with_files(
        _with_files(
            module,
            views=(
                "from rest_framework.permissions import AllowAny as AccessPermission\n"
                "from rest_framework.views import APIView\n\n"
                "class PublicAPIView(APIView):\n"
                "    permission_classes = [AccessPermission]\n\n"
                "    def get(self, request):\n"
                "        if not request.user.is_authenticated:\n"
                "            raise PermissionError\n"
                "        return None\n"
            ),
        ),
        **{
            "_private_views.py": (
                "from rest_framework.permissions import IsAuthenticated as AccessPermission\n"
                "from rest_framework.views import APIView\n\n"
                "class PrivateAPIView(APIView):\n"
                "    permission_classes = [AccessPermission]\n"
            )
        },
    )
    assert any(
        "PublicAPIView" in violation
        for violation in _violations(checker.rule_19_authorization, sibling_alias_isolation)
    )
    inherited_handler = _with_files(
        module,
        views=(
            "from rest_framework.permissions import AllowAny, IsAuthenticated\n"
            "from rest_framework.views import APIView\n\n\n"
            "class BaseAPIView(APIView):\n"
            "    permission_classes = [IsAuthenticated]\n\n"
            "    def get(self, request):\n"
            "        if not request.user.is_authenticated:\n"
            "            raise PermissionError\n"
            "        return None\n\n\n"
            "class PublicAPIView(BaseAPIView):\n"
            "    permission_classes = [AllowAny]\n"
        ),
    )
    assert any(
        "PublicAPIView" in violation
        for violation in _violations(checker.rule_19_authorization, inherited_handler)
    )
    sibling_helper = _with_files(
        _with_files(
            module,
            views=(
                "from rest_framework.permissions import AllowAny\n"
                "from rest_framework.views import APIView\n\n"
                "from ._auth import require_authenticated\n\n\n"
                "class PublicAPIView(APIView):\n"
                "    permission_classes = [AllowAny]\n\n"
                "    def get(self, request):\n"
                "        require_authenticated(request)\n"
                "        return None\n"
            ),
        ),
        **{
            "_auth.py": (
                "def require_authenticated(request):\n"
                "    if not request.user.is_authenticated:\n"
                "        raise PermissionError\n"
            )
        },
    )
    assert any(
        "require_authenticated" in violation
        for violation in _violations(checker.rule_19_authorization, sibling_helper)
    )
    inherited_local_helper = _with_files(
        _with_files(
            module,
            views=(
                "from rest_framework.permissions import AllowAny\n"
                "from rest_framework.views import APIView\n\n"
                "from ._base import BaseAPIView\n\n\n"
                "class PublicAPIView(BaseAPIView):\n"
                "    permission_classes = [AllowAny]\n"
            ),
        ),
        **{
            "_base.py": (
                "from rest_framework.permissions import IsAuthenticated\n"
                "from rest_framework.views import APIView\n\n\n"
                "def _require_authenticated(request):\n"
                "    if not request.user.is_authenticated:\n"
                "        raise PermissionError\n\n\n"
                "class BaseAPIView(APIView):\n"
                "    permission_classes = [IsAuthenticated]\n\n"
                "    def get(self, request):\n"
                "        _require_authenticated(request)\n"
                "        return None\n"
            ),
        },
    )
    assert any(
        "_require_authenticated" in violation
        for violation in _violations(checker.rule_19_authorization, inherited_local_helper)
    )
    inherited_imported_helper = _with_files(
        _with_files(
            module,
            views=(
                "from rest_framework.permissions import AllowAny\n"
                "from rest_framework.views import APIView\n\n"
                "from ._base import BaseAPIView\n\n\n"
                "class PublicAPIView(BaseAPIView):\n"
                "    permission_classes = [AllowAny]\n"
            ),
        ),
        **{
            "_base.py": (
                "from rest_framework.permissions import IsAuthenticated\n"
                "from rest_framework.views import APIView\n\n"
                "from ._auth import require_authenticated\n\n\n"
                "class BaseAPIView(APIView):\n"
                "    permission_classes = [IsAuthenticated]\n\n"
                "    def get(self, request):\n"
                "        require_authenticated(request)\n"
                "        return None\n"
            ),
            "_auth.py": (
                "def require_authenticated(request):\n"
                "    if not request.user.is_authenticated:\n"
                "        raise PermissionError\n"
            ),
        },
    )
    assert any(
        "require_authenticated" in violation
        for violation in _violations(checker.rule_19_authorization, inherited_imported_helper)
    )


def test_authorization_dynamic_permission_controls() -> None:
    module = _golden_module()
    dynamic_allow_any = _with_files(
        module,
        views=(
            "from rest_framework.permissions import AllowAny\n"
            "from rest_framework.views import APIView\n\n"
            "class PublicAPIView(APIView):\n"
            "    def get_permissions(self):\n"
            "        return [AllowAny()]\n\n"
            "    def get(self, request):\n"
            "        if not request.user.is_authenticated:\n"
            "            raise PermissionError\n"
            "        return None\n"
        ),
    )
    assert any(
        "reads request.user.is_authenticated" in violation
        for violation in _violations(checker.rule_19_authorization, dynamic_allow_any)
    )
    unclassifiable_override = _with_files(
        module,
        views=(
            "from rest_framework.views import APIView\n\n"
            "class ComputedAPIView(APIView):\n"
            "    def get_permissions(self):\n"
            "        return [permission() for permission in self.permission_classes]\n"
        ),
    )
    assert any(
        "declares no authorization guard" in violation
        for violation in _violations(checker.rule_19_authorization, unclassifiable_override)
    )
    computed_override_with_local_declaration = _with_files(
        module,
        views=(
            "from rest_framework.permissions import AllowAny\n"
            "from rest_framework.views import APIView\n\n"
            "class ComputedAPIView(APIView):\n"
            "    permission_classes = [AllowAny]\n\n"
            "    def get_permissions(self):\n"
            "        return [permission() for permission in self.permission_classes]\n"
        ),
    )
    assert any(
        "declares no authorization guard" in violation
        for violation in _violations(
            checker.rule_19_authorization, computed_override_with_local_declaration
        )
    )
    computed_override_with_inherited_declaration = _with_files(
        module,
        views=(
            "from rest_framework.permissions import AllowAny\n"
            "from rest_framework.views import APIView\n\n\n"
            "class BaseAPIView(APIView):\n"
            "    permission_classes = [AllowAny]\n\n\n"
            "class ChildAPIView(BaseAPIView):\n"
            "    def get_permissions(self):\n"
            "        return [permission() for permission in self.permission_classes]\n"
        ),
    )
    assert any(
        "ChildAPIView" in violation
        for violation in _violations(
            checker.rule_19_authorization, computed_override_with_inherited_declaration
        )
    )
    undeclared_public_read_mixin = _with_files(
        module,
        views=(
            "from django.views.generic import TemplateView\n\n"
            "class DemoPublicReadMixin:\n"
            "    pass\n\n"
            "class PublicPageView(DemoPublicReadMixin, TemplateView):\n"
            "    pass\n"
        ),
    )
    assert any(
        "public-read mixin DemoPublicReadMixin neither inherits" in violation
        for violation in _violations(checker.rule_19_authorization, undeclared_public_read_mixin)
    )
    priming_public_read_mixin = _with_files(
        module,
        views=(
            "from django.views.generic import TemplateView\n"
            "from quickscale_modules_orgs.public_context import PublicSystemOrgReadMixin\n\n"
            "class DemoPublicReadMixin(PublicSystemOrgReadMixin):\n"
            "    pass\n\n"
            "class PublicPageView(DemoPublicReadMixin, TemplateView):\n"
            "    pass\n"
        ),
    )
    assert _violations(checker.rule_19_authorization, priming_public_read_mixin) == []
    wrapped_public_read_mixin = _with_files(
        module,
        views=(
            "from django.views.generic import TemplateView\n"
            "from quickscale_modules_orgs.public_context import PublicSystemOrgReadMixin\n\n"
            "class DemoPublicReadBase(PublicSystemOrgReadMixin):\n"
            "    pass\n\n"
            "class DemoPublicReadMixin(DemoPublicReadBase):\n"
            "    pass\n\n"
            "class PublicPageView(DemoPublicReadMixin, TemplateView):\n"
            "    pass\n"
        ),
    )
    assert _violations(checker.rule_19_authorization, wrapped_public_read_mixin) == []
    presentation_public_read_mixin = _with_files(
        module,
        views=(
            "from django.views.generic import TemplateView\n"
            "from quickscale_modules_orgs.public_context import PublicReadPresentationMixin\n\n"
            "class DemoPublicReadMixin(PublicReadPresentationMixin):\n"
            "    pass\n\n"
            "class PublicPageView(DemoPublicReadMixin, TemplateView):\n"
            "    pass\n"
        ),
    )
    assert _violations(checker.rule_19_authorization, presentation_public_read_mixin) == []
    public_catalog = _with_files(
        module,
        views=(
            "from rest_framework.permissions import AllowAny\n"
            "from rest_framework.views import APIView\n\n"
            "class CatalogAPIView(APIView):\n"
            "    permission_classes = [AllowAny]\n\n"
            "    def get(self, request):\n"
            "        return None\n"
        ),
    )
    assert _violations(checker.rule_19_authorization, public_catalog) == []
    allow_any_direct_read = _with_files(
        module,
        views=(
            "from rest_framework.permissions import AllowAny\n"
            "from rest_framework.views import APIView\n\n"
            "class PublicAPIView(APIView):\n"
            "    permission_classes = [AllowAny]\n\n"
            "    def get(self, request):\n"
            "        if not request.user.is_authenticated:\n"
            "            raise PermissionError\n"
            "        return None\n"
        ),
    )
    assert any(
        "reads request.user.is_authenticated" in violation
        for violation in _violations(checker.rule_19_authorization, allow_any_direct_read)
    )
    allow_any_helper_call = _with_files(
        module,
        views=(
            "from rest_framework.permissions import AllowAny\n"
            "from rest_framework.views import APIView\n\n\n"
            "def _require_authenticated(request):\n"
            "    if not request.user.is_authenticated:\n"
            "        raise PermissionError\n\n\n"
            "class CheckoutAPIView(APIView):\n"
            "    permission_classes = [AllowAny]\n\n"
            "    def post(self, request):\n"
            "        _require_authenticated(request)\n"
            "        return None\n"
        ),
    )
    assert any(
        "_require_authenticated" in violation
        for violation in _violations(checker.rule_19_authorization, allow_any_helper_call)
    )
    inherited_allow_any = _with_files(
        module,
        views=(
            "from rest_framework.permissions import AllowAny\n"
            "from rest_framework.views import APIView\n\n\n"
            "def _require_authenticated(request):\n"
            "    if not request.user.is_authenticated:\n"
            "        raise PermissionError\n\n\n"
            "class BillingAPIView(APIView):\n"
            "    permission_classes = [AllowAny]\n\n\n"
            "class CheckoutAPIView(BillingAPIView):\n"
            "    def post(self, request):\n"
            "        _require_authenticated(request)\n"
            "        return None\n"
        ),
    )
    assert any(
        "CheckoutAPIView" in violation
        for violation in _violations(checker.rule_19_authorization, inherited_allow_any)
    )
    guarded_read = _with_files(
        module,
        views=(
            "from rest_framework.permissions import IsAuthenticated\n"
            "from rest_framework.views import APIView\n\n"
            "class SecureAPIView(APIView):\n"
            "    permission_classes = [IsAuthenticated]\n\n"
            "    def get(self, request):\n"
            "        return request.user.is_authenticated\n"
        ),
    )
    assert _violations(checker.rule_19_authorization, guarded_read) == []


def test_template_folder_depth_control() -> None:
    module = _golden_module()
    for folder in ("demo", "reports"):
        nested = _with_files(
            module,
            **{
                f"templates/quickscale_demo/{folder}/page.html": (
                    '{% extends "quickscale_demo/base.html" %}\n'
                    "{% block demo_content %}{% endblock %}\n"
                )
            },
        )
        assert any(
            "is not flat under" in violation
            for violation in _violations(checker.rule_8_templates, nested)
        )


def test_admin_override_path_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        **{
            "admin.py": (
                "class WidgetAdmin:\n"
                "    change_list_template = 'quickscale_demo/admin/widget/change_list.html'\n"
            )
        },
    )
    assert any(
        "admin override" in violation for violation in _violations(checker.rule_8_templates, broken)
    )
    bare = _with_files(
        module,
        **{
            "admin.py": (
                "class WidgetAdmin:\n    change_list_template = 'admin/change_list.html'\n"
            )
        },
    )
    assert any(
        "admin override" in violation for violation in _violations(checker.rule_8_templates, bare)
    )


def test_pagination_closed_world_controls() -> None:
    """Rule 9 admits subclasses of core's one list paginator only."""
    module = _golden_module()
    assert _violations(checker.rule_9_http_apis, module) == []

    drf_subclass = _with_files(
        module,
        views=(
            "from rest_framework.pagination import PageNumberPagination\n\n\n"
            "class DemoPagination(PageNumberPagination):\n"
            "    page_size_query_param = None\n"
        ),
    )
    assert any(
        "outside core" in violation
        for violation in _violations(checker.rule_9_http_apis, drf_subclass)
    )

    core_subclass = _with_files(
        module,
        views=(
            "from quickscale_core.runtime import PlainListPagination\n\n\n"
            "class DemoPagination(PlainListPagination):\n"
            "    page_size_setting = 'QUICKSCALE_DEMO_PER_PAGE'\n"
        ),
    )
    assert _violations(checker.rule_9_http_apis, core_subclass) == []

    missing_setting = _with_files(
        module,
        views=(
            "from quickscale_core.runtime import PlainListPagination\n\n\n"
            "class DemoPagination(PlainListPagination):\n"
            "    page_size_query_param = None\n"
        ),
    )
    assert any(
        "must declare page_size_setting" in violation
        for violation in _violations(checker.rule_9_http_apis, missing_setting)
    )

    literal_page_size = _with_files(
        module,
        views=(
            "from quickscale_core.runtime import PlainListPagination\n\n\n"
            "class DemoPagination(PlainListPagination):\n"
            "    page_size = 25\n"
            "    page_size_setting = 'QUICKSCALE_DEMO_PER_PAGE'\n"
        ),
    )
    assert any(
        "literal page_size" in violation
        for violation in _violations(checker.rule_9_http_apis, literal_page_size)
    )

    names_a_drf_class = _with_files(
        module,
        views=(
            "from rest_framework.pagination import PageNumberPagination\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    pagination_class = PageNumberPagination\n"
        ),
    )
    assert any(
        "pagination_class must name a subclass" in violation
        for violation in _violations(checker.rule_9_http_apis, names_a_drf_class)
    )

    names_a_local_core_subclass = _with_files(
        module,
        views=(
            "from quickscale_core.runtime import PlainListPagination\n"
            "from rest_framework.views import APIView\n\n\n"
            "class DemoPagination(PlainListPagination):\n"
            "    page_size_setting = 'QUICKSCALE_DEMO_PER_PAGE'\n\n\n"
            "class IndexView(APIView):\n"
            "    pagination_class = DemoPagination\n"
        ),
    )
    assert _violations(checker.rule_9_http_apis, names_a_local_core_subclass) == []


def test_collection_role_discovery_controls() -> None:
    """Rule 9 discovers collections before validating a paginator (gap 37)."""
    module = _golden_module()
    assert _violations(checker.rule_9_http_apis, module) == []

    unpaginated_collection = _with_files(
        module,
        urls=module.files["urls.py"].replace(
            "path('', views.IndexView.as_view(), name='index')",
            "path('api/', views.IndexView.as_view(), name='api_list')",
        ),
        views=(
            "from rest_framework.response import Response\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    def get(self, request):\n"
            "        return Response({'items': []})\n"
        ),
    )
    assert any(
        "collection route 'api/'" in violation and "must paginate" in violation
        for violation in _violations(checker.rule_9_http_apis, unpaginated_collection)
    )

    paginated_collection = _with_files(
        unpaginated_collection,
        views=(
            "from quickscale_core.runtime import PlainListPagination\n"
            "from rest_framework.views import APIView\n\n\n"
            "class DemoPagination(PlainListPagination):\n"
            "    page_size_setting = 'QUICKSCALE_DEMO_PER_PAGE'\n\n\n"
            "class IndexView(APIView):\n"
            "    pagination_class = DemoPagination\n\n"
            "    def get(self, request):\n"
            "        paginator = self.pagination_class()\n"
            "        return paginator.get_paginated_response([])\n"
        ),
    )
    assert _violations(checker.rule_9_http_apis, paginated_collection) == []

    composite_document = _with_files(
        module,
        urls=module.files["urls.py"].replace(
            "path('', views.IndexView.as_view(), name='index')",
            "path('api/', views.IndexView.as_view(), name='api_document')",
        ),
        views=(
            "from rest_framework.response import Response\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    def get(self, request):\n"
            "        return Response({'items': [], 'total': 0})\n"
        ),
    )
    assert _violations(checker.rule_9_http_apis, composite_document) == []

    upload_endpoint = _with_files(
        module,
        urls=module.files["urls.py"].replace(
            "path('', views.IndexView.as_view(), name='index')",
            "path('api/upload/', views.IndexView.as_view(), name='api_upload')",
        ),
        views=(
            "from rest_framework.parsers import MultiPartParser\n"
            "from rest_framework.response import Response\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    parser_classes = [MultiPartParser]\n\n"
            "    def post(self, request):\n"
            "        return Response({'stored': True})\n"
        ),
    )
    assert _violations(checker.rule_9_http_apis, upload_endpoint) == []


def test_generic_list_view_without_pagination_fails() -> None:
    """A mounted DRF ListAPIView is a collection even with no declaration."""
    module = _golden_module()
    unpaginated = _with_files(
        module,
        urls=module.files["urls.py"].replace(
            "path('', views.IndexView.as_view(), name='index')",
            "path('api/widgets/', views.IndexView.as_view(), name='widget_list')",
        ),
        views=(
            "from rest_framework.generics import ListAPIView\n\n\n"
            "class IndexView(ListAPIView):\n"
            "    serializer_class = None\n"
        ),
    )
    assert any(
        "collection route 'api/widgets/'" in violation
        for violation in _violations(checker.rule_9_http_apis, unpaginated)
    )

    paginated = _with_files(
        unpaginated,
        views=(
            "from quickscale_core.runtime import PlainListPagination\n"
            "from rest_framework.generics import ListAPIView\n\n\n"
            "class DemoPagination(PlainListPagination):\n"
            "    page_size_setting = 'QUICKSCALE_DEMO_PER_PAGE'\n\n\n"
            "class IndexView(ListAPIView):\n"
            "    pagination_class = DemoPagination\n"
            "    serializer_class = None\n"
        ),
    )
    assert _violations(checker.rule_9_http_apis, paginated) == []


def test_router_list_route_without_pagination_fails() -> None:
    """A router-registered viewset serves a collection that must paginate."""
    module = _golden_module()
    unpaginated = _with_files(
        module,
        urls=(
            "from django.urls import include, path\n"
            "from rest_framework.routers import DefaultRouter\n\n"
            "from . import views\n\n"
            'app_name = "quickscale_demo"\n\n'
            "router = DefaultRouter()\n"
            'router.register(r"widgets", views.WidgetViewSet, basename="widget")\n\n'
            "urlpatterns = [path('api/', include(router.urls))]\n"
        ),
        views=(
            "from rest_framework.viewsets import ModelViewSet\n\n\n"
            "class WidgetViewSet(ModelViewSet):\n"
            "    queryset = []\n"
        ),
    )
    assert any(
        "WidgetViewSet" in violation and "must paginate" in violation
        for violation in _violations(checker.rule_9_http_apis, unpaginated)
    )


def test_router_get_action_collection_controls() -> None:
    """Rule 9 discovers router GET actions and pages them in the action (gap 77)."""
    module = _golden_module()
    urls = (
        "from django.urls import include, path\n"
        "from rest_framework.routers import DefaultRouter\n\n"
        "from . import views\n\n"
        'app_name = "quickscale_demo"\n\n'
        "router = DefaultRouter()\n"
        'router.register(r"widgets", views.WidgetViewSet, basename="widget")\n\n'
        "urlpatterns = [path('api/', include(router.urls))]\n"
    )
    unpaginated_envelope = (
        "from quickscale_core.runtime import PlainListPagination\n"
        "from rest_framework.decorators import action\n"
        "from rest_framework.response import Response\n"
        "from rest_framework.viewsets import ModelViewSet\n\n\n"
        "class DemoPagination(PlainListPagination):\n"
        "    page_size_setting = 'QUICKSCALE_DEMO_PER_PAGE'\n\n\n"
        "class WidgetViewSet(ModelViewSet):\n"
        "    queryset = []\n"
        "    pagination_class = DemoPagination\n\n"
        "    @action(detail=True, methods=['get'])\n"
        "    def notes(self, request, pk=None):\n"
        "        notes = Widget.objects.filter(owner=request.user).order_by("
        "'-created_at', 'pk')\n"
        "        return Response({'items': [item.name for item in notes]})\n"
    )

    def _module_with(views: str):
        return _with_files(module, urls=urls, views=views)

    ordered_unpaged = _module_with(unpaginated_envelope)
    assert any(
        "WidgetViewSet.notes" in violation and "must paginate" in violation
        for violation in _violations(checker.rule_9_http_apis, ordered_unpaged)
    )

    bare_list = _module_with(
        unpaginated_envelope.replace(
            "return Response({'items': [item.name for item in notes]})",
            "return Response([item.name for item in notes])",
        )
    )
    assert any(
        "WidgetViewSet.notes" in violation and "must paginate" in violation
        for violation in _violations(checker.rule_9_http_apis, bare_list)
    )

    serializer_envelope = _module_with(
        unpaginated_envelope.replace(
            "        return Response({'items': [item.name for item in notes]})\n",
            "        serializer = WidgetSerializer(notes, many=True)\n"
            "        return Response({'items': serializer.data})\n",
        )
    )
    assert any(
        "WidgetViewSet.notes" in violation and "must paginate" in violation
        for violation in _violations(checker.rule_9_http_apis, serializer_envelope)
    )

    unused_page = _module_with(
        unpaginated_envelope.replace(
            "        return Response({'items': [item.name for item in notes]})\n",
            "        paginator = DemoPagination()\n"
            "        page = paginator.paginate_queryset(notes, request, view=self)\n"
            "        return Response({'items': [item.name for item in notes]})\n",
        )
    )
    assert any(
        "WidgetViewSet.notes" in violation and "must paginate" in violation
        for violation in _violations(checker.rule_9_http_apis, unused_page)
    )

    paginated_action = _module_with(
        unpaginated_envelope.replace(
            "        return Response({'items': [item.name for item in notes]})\n",
            "        paginator = DemoPagination()\n"
            "        page = paginator.paginate_queryset(notes, request, view=self)\n"
            "        serializer = WidgetSerializer(page, many=True)\n"
            "        return paginator.get_paginated_response(serializer.data)\n",
        )
    )
    assert _violations(checker.rule_9_http_apis, paginated_action) == []

    paginated_envelope = _module_with(
        unpaginated_envelope.replace(
            "        return Response({'items': [item.name for item in notes]})\n",
            "        paginator = DemoPagination()\n"
            "        page = paginator.paginate_queryset(notes, request, view=self)\n"
            "        serializer = WidgetSerializer(page, many=True)\n"
            "        return Response({'items': serializer.data})\n",
        )
    )
    assert any(
        "WidgetViewSet.notes" in violation and "must paginate" in violation
        for violation in _violations(checker.rule_9_http_apis, paginated_envelope)
    )

    body_variable_envelope = _module_with(
        unpaginated_envelope.replace(
            "        return Response({'items': [item.name for item in notes]})\n",
            "        body = {'items': [item.name for item in notes]}\n"
            "        return Response(body)\n",
        )
    )
    assert any(
        "WidgetViewSet.notes" in violation and "must paginate" in violation
        for violation in _violations(checker.rule_9_http_apis, body_variable_envelope)
    )

    keyword_body_envelope = _module_with(
        unpaginated_envelope.replace(
            "        return Response({'items': [item.name for item in notes]})\n",
            "        return Response(data={'items': [item.name for item in notes]})\n",
        )
    )
    assert any(
        "WidgetViewSet.notes" in violation and "must paginate" in violation
        for violation in _violations(checker.rule_9_http_apis, keyword_body_envelope)
    )

    paginated_keyword_response = _module_with(
        unpaginated_envelope.replace(
            "        return Response({'items': [item.name for item in notes]})\n",
            "        paginator = DemoPagination()\n"
            "        page = paginator.paginate_queryset(notes, request, view=self)\n"
            "        serializer = WidgetSerializer(page, many=True)\n"
            "        return paginator.get_paginated_response(data=serializer.data)\n",
        )
    )
    assert _violations(checker.rule_9_http_apis, paginated_keyword_response) == []

    for helper_call in (
        "return paginator.get_paginated_response({'items': serializer.data})\n",
        "return paginator.get_paginated_response(data={'items': serializer.data})\n",
    ):
        envelope_via_helper = _module_with(
            unpaginated_envelope.replace(
                "        return Response({'items': [item.name for item in notes]})\n",
                "        paginator = DemoPagination()\n"
                "        page = paginator.paginate_queryset(notes, request, view=self)\n"
                "        serializer = WidgetSerializer(page, many=True)\n"
                f"        {helper_call}",
            )
        )
        assert any(
            "WidgetViewSet.notes" in violation and "must paginate" in violation
            for violation in _violations(checker.rule_9_http_apis, envelope_via_helper)
        )

    composite_document = _module_with(
        unpaginated_envelope.replace(
            "        return Response({'items': [item.name for item in notes]})\n",
            "        return Response({'items': [], 'total': 0, 'detail': {}})\n",
        )
    )
    assert _violations(checker.rule_9_http_apis, composite_document) == []

    post_only_action = _module_with(
        unpaginated_envelope.replace("methods=['get']", "methods=['post']")
    )
    assert _violations(checker.rule_9_http_apis, post_only_action) == []

    for helper_call in (
        "return Response({'items': page})\n",
        "return paginator.get_paginated_response({'items': page})\n",
        "return paginator.get_paginated_response(data={'items': page})\n",
    ):
        direct_page_envelope = _module_with(
            unpaginated_envelope.replace(
                "        return Response({'items': [item.name for item in notes]})\n",
                "        paginator = DemoPagination()\n"
                "        page = paginator.paginate_queryset(notes, request, view=self)\n"
                f"        {helper_call}",
            )
        )
        assert any(
            "WidgetViewSet.notes" in violation and "must paginate" in violation
            for violation in _violations(checker.rule_9_http_apis, direct_page_envelope)
        )

    bare_page = _module_with(
        unpaginated_envelope.replace(
            "        return Response({'items': [item.name for item in notes]})\n",
            "        paginator = DemoPagination()\n"
            "        page = paginator.paginate_queryset(notes, request, view=self)\n"
            "        return Response(page)\n",
        )
    )
    assert _violations(checker.rule_9_http_apis, bare_page) == []

    positional_post_action = _module_with(
        unpaginated_envelope.replace(
            "@action(detail=True, methods=['get'])", "@action(['post'], detail=True)"
        )
    )
    assert _violations(checker.rule_9_http_apis, positional_post_action) == []

    positional_get_action = _module_with(
        unpaginated_envelope.replace(
            "@action(detail=True, methods=['get'])", "@action(['get'], detail=True)"
        )
    )
    assert any(
        "WidgetViewSet.notes" in violation and "must paginate" in violation
        for violation in _violations(checker.rule_9_http_apis, positional_get_action)
    )


def test_rendered_managed_json_control(monkeypatch) -> None:
    """Rule 9 covers core-rendered managed views (render once, then parse)."""
    module = _golden_module()
    assert _violations(checker.rule_9_http_apis, module) == []

    from quickscale_core.manifest import social_manifest

    def _legacy_render(**_kwargs: object) -> str:
        return (
            "from django.http import JsonResponse\n"
            "from rest_framework.renderers import JSONRenderer\n"
            "from rest_framework.views import APIView\n\n\n"
            "class LegacyPayloadView(APIView):\n"
            "    renderer_classes = [JSONRenderer]\n\n\n"
            "def social_link_tree_payload(request):\n"
            "    return JsonResponse({'error': {'code': 'x'}})\n"
        )

    monkeypatch.setattr(social_manifest, "render_social_managed_views_module", _legacy_render)
    violations = _violations(checker.rule_9_http_apis, module)
    assert any("JsonResponse" in violation for violation in violations)
    assert any("error body" in violation for violation in violations)
    assert any(
        "managed social views (rendered) pins renderer_classes on LegacyPayloadView" in violation
        for violation in violations
    )


def test_content_policy_pin_controls() -> None:
    """Rule 9 bans per-view renderer/parser pins; a webhook and an upload keep theirs."""
    module = _golden_module()
    assert _violations(checker.rule_9_http_apis, module) == []

    pinned_parser = _with_files(
        module,
        views=(
            "from rest_framework.parsers import JSONParser\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    parser_classes = [JSONParser]\n"
        ),
    )
    assert any(
        "pins parser_classes on IndexView" in violation
        for violation in _violations(checker.rule_9_http_apis, pinned_parser)
    )

    pinned_renderer = _with_files(
        module,
        views=(
            "from rest_framework.renderers import JSONRenderer\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    renderer_classes = [JSONRenderer]\n"
        ),
    )
    assert any(
        "pins renderer_classes on IndexView" in violation
        for violation in _violations(checker.rule_9_http_apis, pinned_renderer)
    )

    non_literal = _with_files(
        module,
        views=(
            "from rest_framework.views import APIView\n\n"
            "PARSERS = ()\n\n\n"
            "class IndexView(APIView):\n"
            "    parser_classes = PARSERS\n"
        ),
    )
    assert any(
        "pins parser_classes on IndexView" in violation
        for violation in _violations(checker.rule_9_http_apis, non_literal)
    )

    upload = _with_files(
        module,
        views=(
            "from rest_framework.parsers import FormParser, MultiPartParser\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    parser_classes = [MultiPartParser, FormParser]\n"
        ),
    )
    assert _violations(checker.rule_9_http_apis, upload) == []

    aliased_upload = _with_files(
        module,
        views=(
            "from rest_framework import parsers\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    parser_classes = [parsers.MultiPartParser]\n"
        ),
    )
    assert _violations(checker.rule_9_http_apis, aliased_upload) == []

    form_only = _with_files(
        module,
        views=(
            "from rest_framework.parsers import FormParser\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    parser_classes = [FormParser]\n"
        ),
    )
    assert any(
        "pins parser_classes on IndexView" in violation
        for violation in _violations(checker.rule_9_http_apis, form_only)
    )

    mixed = _with_files(
        module,
        views=(
            "from rest_framework.parsers import JSONParser, MultiPartParser\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    parser_classes = [MultiPartParser, JSONParser]\n"
        ),
    )
    assert any(
        "pins parser_classes on IndexView" in violation
        for violation in _violations(checker.rule_9_http_apis, mixed)
    )

    as_view_override = _with_files(
        module,
        urls=(
            module.files["urls.py"]
            .replace(
                "from . import views",
                "from rest_framework.renderers import JSONRenderer\n\nfrom . import views",
            )
            .replace(
                "views.IndexView.as_view()",
                "views.IndexView.as_view(renderer_classes=[JSONRenderer])",
            )
        ),
    )
    assert any(
        "pins renderer_classes in an as_view() override on IndexView" in violation
        for violation in _violations(checker.rule_9_http_apis, as_view_override)
    )

    upload_as_view = _with_files(
        module,
        urls=(
            module.files["urls.py"]
            .replace(
                "from . import views",
                "from rest_framework.parsers import MultiPartParser\n\nfrom . import views",
            )
            .replace(
                "views.IndexView.as_view()",
                "views.IndexView.as_view(parser_classes=[MultiPartParser])",
            )
        ),
    )
    assert _violations(checker.rule_9_http_apis, upload_as_view) == []

    webhook = _with_files(
        module,
        urls=module.files["urls.py"].replace(
            "path('', views.IndexView.as_view(), name='index')",
            "path('webhooks/vendor/', views.IndexView.as_view(), name='vendor_webhook')",
        ),
        views=(
            "from rest_framework.parsers import JSONParser\n"
            "from rest_framework.views import APIView\n\n\n"
            "class IndexView(APIView):\n"
            "    parser_classes = [JSONParser]\n"
        ),
    )
    assert _violations(checker.rule_9_http_apis, webhook) == []


def test_composed_json_default_control(monkeypatch) -> None:
    """Rule 9 requires the composed REST_FRAMEWORK to carry both JSON defaults."""
    module = _golden_module()
    assert _violations(checker.rule_9_http_apis, module) == []

    import quickscale_core.runtime.settings as runtime_settings

    def _compose_without_json_defaults(
        contributed: object = None, **_kwargs: object
    ) -> dict[str, object]:
        return dict(contributed) if isinstance(contributed, dict) else {}

    monkeypatch.setattr(runtime_settings, "compose_rest_framework", _compose_without_json_defaults)
    violations = _violations(checker.rule_9_http_apis, module)
    assert any("JSON renderer default" in violation for violation in violations)
    assert any("JSON parser default" in violation for violation in violations)


def test_pagination_sibling_import_controls() -> None:
    """A paginator imported from a private sibling file resolves (rule 28)."""
    module = _golden_module()
    sibling_core = _with_files(
        module,
        **{
            "_pagination.py": (
                "from quickscale_core.runtime import PlainListPagination\n\n\n"
                "class DemoPagination(PlainListPagination):\n"
                "    page_size_setting = 'QUICKSCALE_DEMO_PER_PAGE'\n"
            ),
            "views.py": (
                "from rest_framework.views import APIView\n\n"
                "from ._pagination import DemoPagination\n\n\n"
                "class IndexView(APIView):\n"
                "    pagination_class = DemoPagination\n"
            ),
        },
    )
    assert _violations(checker.rule_9_http_apis, sibling_core) == []

    sibling_drf = _with_files(
        module,
        **{
            "_pagination.py": (
                "from rest_framework.pagination import PageNumberPagination\n\n\n"
                "class DemoPagination(PageNumberPagination):\n"
                "    page_size_query_param = None\n"
            ),
            "views.py": (
                "from rest_framework.views import APIView\n\n"
                "from ._pagination import DemoPagination\n\n\n"
                "class IndexView(APIView):\n"
                "    pagination_class = DemoPagination\n"
            ),
        },
    )
    violations = _violations(checker.rule_9_http_apis, sibling_drf)
    assert any("pagination_class must name a subclass" in violation for violation in violations)
    assert any("outside core" in violation for violation in violations)


def test_route_findings_keep_duplicates() -> None:
    """The route detectors report every finding, duplicates and order included."""
    module = _golden_module()
    doubled = _with_files(
        module,
        urls=module.files["urls.py"].replace(
            "urlpatterns = [path('', views.IndexView.as_view(), name='index')]",
            "urlpatterns = [\n"
            "    path('', views.IndexView.as_view(), name='demo_list'),\n"
            "    path('x/', views.IndexView.as_view(), name='demo_list'),\n"
            "]",
        ),
    )
    assert _violations(checker.rule_7_urls, doubled) == [
        "rule 7: demo: route name 'demo_list' in path name repeats the module",
        "rule 7: demo: route name 'demo_list' in path name repeats the module",
    ]


@pytest.mark.parametrize(
    "detector",
    [
        checker.rule_8_templates,
        checker.rule_9_http_apis,
        checker.rule_19_authorization,
        checker.rule_32_throttles,
    ],
)
def test_route_detectors_propagate_module_syntax_errors(detector) -> None:
    """A module file the detector parses still raises SyntaxError."""
    broken = _with_files(_golden_module(), views="def broken(:\n")
    with pytest.raises(SyntaxError):
        _violations(detector, broken)


def test_url_detector_propagates_urls_syntax_errors() -> None:
    """Rule 7 parses ``urls.py`` and its adapter and still fails closed."""
    for key in ("urls", "adapter"):
        broken = _with_files(_golden_module(), **{key: "def broken(:\n"})
        with pytest.raises(SyntaxError):
            _violations(checker.rule_7_urls, broken)


def test_rule_9_discovers_every_shipped_collection() -> None:
    """The shipped corpus discovers the twelve first-class collections (gap 37)."""
    from scripts.module_conventions import _routes_http_apis

    corpus = checker.load_corpus(REPO_ROOT)
    discovered: set[str] = set()
    for module in corpus.modules:
        classes, _view_names, bindings, _aliases = _routes_http_apis._view_class_index(module)
        assert _routes_http_apis._collection_route_violations(module) == []
        for _route, view_name, serves_list_route in _routes_http_apis._mounted_api_candidates(
            module
        ):
            if _routes_http_apis._view_is_a_collection(
                view_name, serves_list_route, classes, bindings
            ):
                discovered.add(view_name)

    assert {
        "PlanListView",
        "CreditTransactionListView",
        "TagViewSet",
        "CompanyViewSet",
        "ContactViewSet",
        "StageViewSet",
        "DealViewSet",
        "ContactNoteViewSet",
        "DealNoteViewSet",
        "AdminFormListAPIView",
        "AdminSubmissionListAPIView",
        "OrgApiListCreateView",
    } <= discovered


def test_explicit_viewset_list_action_is_discovered() -> None:
    """A path-mounted viewset list action is a collection even without a router."""
    module = _golden_module()
    list_route = _with_files(
        module,
        urls=module.files["urls.py"].replace(
            "path('', views.IndexView.as_view(), name='index')",
            "path('api/widgets/', views.WidgetViewSet.as_view({'get': 'list'}), "
            "name='widget_list')",
        ),
        views=(
            "from rest_framework import mixins, viewsets\n\n\n"
            "class WidgetViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):\n"
            "    queryset = []\n"
        ),
    )
    assert any(
        "collection route 'api/widgets/'" in violation
        for violation in _violations(checker.rule_9_http_apis, list_route)
    )

    retrieve_route = _with_files(
        module,
        urls=module.files["urls.py"].replace(
            "path('', views.IndexView.as_view(), name='index')",
            "path('api/widgets/current/', views.IndexView.as_view({'get': 'retrieve'}), "
            "name='widget_current')",
        ),
        views=(
            "from rest_framework import mixins, viewsets\n\n\n"
            "class IndexView(mixins.RetrieveModelMixin, viewsets.GenericViewSet):\n"
            "    queryset = []\n"
        ),
    )
    assert _violations(checker.rule_9_http_apis, retrieve_route) == []
