"""Control cases for the analytics module-convention rules."""

from __future__ import annotations

from dataclasses import replace

import pytest

from scripts import check_module_conventions as checker
from scripts.check_module_conventions import Module
from scripts.module_conventions import rules_analytics
from scripts.tests_module_conventions._support import (
    _corpus,
    _golden_module,
    _violations,
    _with_files,
)


def test_analytics_helper_control() -> None:
    analytics = Module(
        name="analytics",
        manifest={
            "name": "analytics",
            "config": {"mutable": {}, "immutable": {}},
            "dependencies": [],
        },
        files={
            "services.py": (
                "def capture_event(**kwargs):\n    return None\n\n"
                "def capture_pageview(**kwargs):\n    return None\n\n"
                "__all__ = ['capture_event', 'capture_pageview']\n"
            ),
        },
        root_files={},
        tests={},
    )
    assert _violations(checker.rule_22_analytics_events, analytics)


def test_analytics_event_name_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        views=(
            "from quickscale_modules_analytics.services import capture_event\n\n"
            "def index():\n    capture_event(distinct_id='x', event='form_submit')\n"
        ),
    )
    violations = _violations(checker.rule_22_analytics_events, broken)
    assert any("stem" in violation for violation in violations)


def test_keyword_event_constant_control() -> None:
    module = _golden_module()
    services = 'DEMO_CREATED_EVENT: Final[str] = "quickscale_demo_created"\n'
    views = (
        "from quickscale_modules_demo.services import DEMO_CREATED_EVENT\n"
        "from quickscale_modules_analytics.services import capture_event\n\n"
        "def index():\n"
        "    capture_event(distinct_id='x', event=DEMO_CREATED_EVENT)\n"
    )
    good = _with_files(module, **{"services.py": services, "views.py": views})
    assert _violations(checker.rule_22_analytics_events, good) == []
    bad = _with_files(
        module,
        **{
            "services.py": services.replace("quickscale_demo_created", "created"),
            "views.py": views,
        },
    )
    assert any(
        "stem" in violation for violation in _violations(checker.rule_22_analytics_events, bad)
    )


def test_session_key_attribute_read_is_reported() -> None:
    """Reading the session credential in module source violates rule 22."""
    module = _with_files(
        _golden_module(),
        **{
            "services.py": (
                '"""Demo service surface."""\n\n'
                '__all__ = ["demo_query"]\n\n\n'
                "def demo_query(*, session):\n"
                "    return f'session:{session.session_key}'\n"
            ),
        },
    )
    violations = _violations(checker.rule_22_analytics_events, module)
    assert any("session_key" in violation for violation in violations)


def test_session_key_getattr_read_is_reported() -> None:
    """The getattr spelling of the session credential read is reported too."""
    module = _with_files(
        _golden_module(),
        **{
            "services.py": (
                '"""Demo service surface."""\n\n'
                '__all__ = ["demo_query"]\n\n\n'
                "def demo_query(*, session):\n"
                "    return getattr(session, 'session_key', None)\n"
            ),
        },
    )
    violations = _violations(checker.rule_22_analytics_events, module)
    assert any("session_key" in violation for violation in violations)


def test_migration_session_key_read_is_reported() -> None:
    """A migration logging the session credential is reported like any module source."""
    module = _with_files(
        _golden_module(),
        **{
            "migrations/0001_initial.py": (
                '"""Demo migration."""\n\n'
                "def cleanup(apps, schema_editor):\n"
                "    session = object()\n"
                "    logger.info('Removing session %s', session.session_key)\n"
            ),
        },
    )
    violations = _violations(checker.rule_22_analytics_events, module)
    assert any("session_key" in violation for violation in violations)


def test_random_anonymous_id_passes_the_session_key_clause() -> None:
    """A session-stored random anonymous ID reads no credential and passes."""
    module = _with_files(
        _golden_module(),
        **{
            "services.py": (
                '"""Demo service surface."""\n\n'
                '__all__ = ["demo_query"]\n\n\n'
                "def demo_query(*, session):\n"
                "    anonymous_id = session.get('quickscale_demo:anonymous_id')\n"
                "    if not anonymous_id:\n"
                "        anonymous_id = 'generated'\n"
                "        session['quickscale_demo:anonymous_id'] = anonymous_id\n"
                "    return anonymous_id\n"
            ),
        },
    )
    assert _violations(checker.rule_22_analytics_events, module) == []


# The retired analytics split control's exact-diagnostic corpus now
# lives with the rule's own behavior tests.
ANALYTICS_GOOD_SERVICES = (
    "def capture_event(**kwargs):\n    return None\n\n__all__ = ['capture_event']\n"
)

SESSION_HEADER = '"""Demo service surface."""\n\n__all__ = ["demo_query"]\n\n\n'

TWO_MODULE_VIEWS = (
    "from quickscale_modules_analytics.services import capture_event\n\n"
    "def index(page):\n"
    "    page.session.session_key\n"
    "    capture_event(event='nope')\n"
)


def _analytics(services: str | None = ANALYTICS_GOOD_SERVICES) -> Module:
    """Build the analytics module; ``services=None`` removes services.py."""
    module = _golden_module("analytics")
    if services is None:
        return replace(
            module,
            files={key: value for key, value in module.files.items() if key != "services.py"},
        )
    return _with_files(module, services=services)


def _demo(**files: str) -> Module:
    return _with_files(_golden_module(), **files)


CASE_BUILDERS = {
    "clean": lambda: _corpus(_golden_module()),
    "surface_ok": lambda: _corpus(_analytics()),
    "surface_helpers": lambda: _corpus(
        _analytics(
            "def capture_event(**kwargs):\n    return None\n\n"
            "def capture_pageview(**kwargs):\n    return None\n\n"
            "__all__ = ['capture_event']\n"
        )
    ),
    "surface_exports": lambda: _corpus(
        _analytics(
            "def capture_event(**kwargs):\n    return None\n\n__all__ = ['capture_pageview']\n"
        )
    ),
    "surface_both": lambda: _corpus(
        _analytics(
            "def capture_event(**kwargs):\n    return None\n\n"
            "def capture_pageview(**kwargs):\n    return None\n\n"
            "__all__ = ['capture_pageview']\n"
        )
    ),
    "surface_no_services": lambda: _corpus(_analytics(None)),
    "session_attribute": lambda: _corpus(
        _demo(
            services=SESSION_HEADER
            + "def demo_query(*, session):\n"
            + "    return f'session:{session.session_key}'\n"
        )
    ),
    "session_getattr": lambda: _corpus(
        _demo(
            services=SESSION_HEADER
            + "def demo_query(*, session):\n"
            + "    return getattr(session, 'session_key', None)\n"
        )
    ),
    "session_docstring": lambda: _corpus(
        _demo(
            services=(
                '"""Demo service surface; never logs session_key."""\n\n'
                '__all__ = ["demo_query"]\n\n\n'
                "def demo_query():\n"
                "    return None\n"
            )
        )
    ),
    "session_name_and_string": lambda: _corpus(_demo(services='session_key = "session_key"\n')),
    "session_migration": lambda: _corpus(
        _demo(
            **{
                "migrations/0001_initial.py": (
                    '"""Demo migration."""\n\n'
                    "def cleanup(apps, schema_editor):\n"
                    "    session = object()\n"
                    "    logger.info('Removing session %s', session.session_key)\n"
                )
            }
        )
    ),
    "session_template_text": lambda: _corpus(
        _demo(**{"templates/quickscale_demo/base.html": "session_key\n"})
    ),
    "event_no_resolvable": lambda: _corpus(
        _demo(
            views="from quickscale_modules_analytics.services import capture_event\n\n"
            "def index():\n    capture_event(distinct_id='x')\n"
        )
    ),
    "event_name_unknown": lambda: _corpus(
        _demo(
            views="from quickscale_modules_analytics.services import capture_event\n\n"
            "def index():\n    capture_event(distinct_id='x', event=UNKNOWN_NAME)\n"
        )
    ),
    "event_stem_bad": lambda: _corpus(
        _demo(
            views="from quickscale_modules_analytics.services import capture_event\n\n"
            "def index():\n    capture_event(distinct_id='x', event='form_submit')\n"
        )
    ),
    "event_pageview": lambda: _corpus(
        _demo(
            views="from quickscale_modules_analytics.services import capture_event\n\n"
            "def index():\n    capture_event(distinct_id='x', event='$pageview')\n"
        )
    ),
    "event_constant_good": lambda: _corpus(
        _demo(
            services='DEMO_CREATED_EVENT: Final[str] = "quickscale_demo_created"\n',
            views=(
                "from quickscale_modules_demo.services import DEMO_CREATED_EVENT\n"
                "from quickscale_modules_analytics.services import capture_event\n\n"
                "def index():\n"
                "    capture_event(distinct_id='x', event=DEMO_CREATED_EVENT)\n"
            ),
        )
    ),
    "event_constant_bad": lambda: _corpus(
        _demo(
            services='DEMO_CREATED_EVENT: Final[str] = "created"\n',
            views=(
                "from quickscale_modules_demo.services import DEMO_CREATED_EVENT\n"
                "from quickscale_modules_analytics.services import capture_event\n\n"
                "def index():\n"
                "    capture_event(distinct_id='x', event=DEMO_CREATED_EVENT)\n"
            ),
        )
    ),
    "event_positional_good": lambda: _corpus(
        _demo(
            views="from quickscale_modules_analytics.services import capture_event\n\n"
            "def index():\n    capture_event('abc', 'quickscale_demo_x')\n"
        )
    ),
    "event_positional_bad": lambda: _corpus(
        _demo(
            views="from quickscale_modules_analytics.services import capture_event\n\n"
            "def index():\n    capture_event('abc', 'nope')\n"
        )
    ),
    "event_keyword_wins": lambda: _corpus(
        _demo(
            views="from quickscale_modules_analytics.services import capture_event\n\n"
            "def index():\n    capture_event('abc', 'nope', event='quickscale_demo_ok')\n"
        )
    ),
    "event_attribute_call": lambda: _corpus(
        _demo(
            views="from quickscale_modules import analytics\n\n"
            "def index():\n    analytics.capture_event(event='nope')\n"
        )
    ),
    "event_analytics_skipped": lambda: _corpus(
        _analytics(
            "def capture_event(**kwargs):\n    return None\n\n"
            "__all__ = ['capture_event']\n"
            "\n\ndef page():\n    capture_event(event='nope')\n"
        )
    ),
    "event_constant_cross_file": lambda: _corpus(
        _demo(
            **{
                "constants.py": 'DEMO_EVENT = "quickscale_demo_cross"\n',
                "views.py": (
                    "from quickscale_modules_demo.constants import DEMO_EVENT\n"
                    "from quickscale_modules_analytics.services import capture_event\n\n"
                    "def index():\n"
                    "    capture_event(distinct_id='x', event=DEMO_EVENT)\n"
                ),
            }
        )
    ),
    "event_two_modules_order": lambda: _corpus(
        _demo(views=TWO_MODULE_VIEWS),
        _with_files(_golden_module("blog"), views=TWO_MODULE_VIEWS),
    ),
}

#: (case, detector, expected findings) captured from the pre-split module; the
#: list is exact, so order, wording, and duplicate findings are all pinned.
EXACT_FINDINGS = (
    ("clean", "rule_22_analytics_events", ()),
    ("surface_ok", "rule_22_analytics_events", ()),
    (
        "surface_helpers",
        "rule_22_analytics_events",
        (
            "rule 22: analytics: capture helpers are ['capture_event', 'capture_pageview'], "
            "expected ['capture_event']",
        ),
    ),
    (
        "surface_exports",
        "rule_22_analytics_events",
        ("rule 22: analytics: capture_event is not in services.__all__",),
    ),
    (
        "surface_both",
        "rule_22_analytics_events",
        (
            "rule 22: analytics: capture helpers are ['capture_event', 'capture_pageview'], "
            "expected ['capture_event']",
            "rule 22: analytics: capture_event is not in services.__all__",
        ),
    ),
    ("surface_no_services", "rule_22_analytics_events", ()),
    (
        "session_attribute",
        "rule_22_analytics_events",
        (
            "rule 22: demo: services.py:7 uses session_key "
            "(a live session credential) in module source",
        ),
    ),
    (
        "session_getattr",
        "rule_22_analytics_events",
        (
            "rule 22: demo: services.py:7 uses session_key "
            "(a live session credential) in module source",
        ),
    ),
    ("session_docstring", "rule_22_analytics_events", ()),
    (
        "session_name_and_string",
        "rule_22_analytics_events",
        (
            "rule 22: demo: services.py:1 uses session_key "
            "(a live session credential) in module source",
            "rule 22: demo: services.py:1 uses session_key "
            "(a live session credential) in module source",
        ),
    ),
    (
        "session_migration",
        "rule_22_analytics_events",
        (
            "rule 22: demo: migrations/0001_initial.py:5 uses session_key "
            "(a live session credential) in module source",
        ),
    ),
    ("session_template_text", "rule_22_analytics_events", ()),
    (
        "event_no_resolvable",
        "rule_22_analytics_events",
        ("rule 22: demo: views.py calls capture_event with no resolvable event name",),
    ),
    (
        "event_name_unknown",
        "rule_22_analytics_events",
        ("rule 22: demo: views.py calls capture_event with no resolvable event name",),
    ),
    (
        "event_stem_bad",
        "rule_22_analytics_events",
        ("rule 22: demo: event 'form_submit' lacks the quickscale_demo_ stem",),
    ),
    ("event_pageview", "rule_22_analytics_events", ()),
    ("event_constant_good", "rule_22_analytics_events", ()),
    (
        "event_constant_bad",
        "rule_22_analytics_events",
        ("rule 22: demo: event 'created' lacks the quickscale_demo_ stem",),
    ),
    ("event_positional_good", "rule_22_analytics_events", ()),
    (
        "event_positional_bad",
        "rule_22_analytics_events",
        ("rule 22: demo: event 'nope' lacks the quickscale_demo_ stem",),
    ),
    ("event_keyword_wins", "rule_22_analytics_events", ()),
    (
        "event_attribute_call",
        "rule_22_analytics_events",
        ("rule 22: demo: event 'nope' lacks the quickscale_demo_ stem",),
    ),
    ("event_analytics_skipped", "rule_22_analytics_events", ()),
    ("event_constant_cross_file", "rule_22_analytics_events", ()),
    (
        "event_two_modules_order",
        "rule_22_analytics_events",
        (
            "rule 22: demo: views.py:4 uses session_key "
            "(a live session credential) in module source",
            "rule 22: blog: views.py:4 uses session_key "
            "(a live session credential) in module source",
            "rule 22: demo: event 'nope' lacks the quickscale_demo_ stem",
            "rule 22: blog: event 'nope' lacks the quickscale_blog_ stem",
        ),
    ),
)


@pytest.mark.parametrize(
    ("case", "detector", "expected"),
    EXACT_FINDINGS,
    ids=[f"{case}-{detector}" for case, detector, _ in EXACT_FINDINGS],
)
def test_detector_findings_are_exact_and_ordered(
    case: str, detector: str, expected: tuple[str, ...]
) -> None:
    assert getattr(rules_analytics, detector)(CASE_BUILDERS[case]()) == list(expected)
