"""Contract tests for the shared DRF helper classes (SA262).

The one session authentication class keeps a 401 challenge for anonymous
callers, so every module session API and the generated settings share the
same scheme instead of a per-module copy.  The one scoped throttle class is
the single attachment point for a view's ``throttle_scope``, keyed by the
authenticated user's pk or the canonical client IP.  The one list paginator
reads its size from the ``<THING>_PER_PAGE`` setting a subclass declares and
returns the bare list.  The combined facade serves all three lazily; these
tests hold that surface in place.

The throttle contract imports Django REST Framework's throttling module,
which reads ``api_settings`` at import, so these tests configure minimal
Django settings first — the same pattern the other runtime test modules use.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast
from unittest.mock import patch

import pytest
from django.conf import settings as django_settings
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings
from rest_framework.authentication import SessionAuthentication
from rest_framework.request import Request


@pytest.fixture(autouse=True)
def _configured_django() -> None:
    """Configure minimal Django settings before any DRF helper import."""
    if not django_settings.configured:
        django_settings.configure(
            DEBUG=False,
            SECRET_KEY="quickscale-test-key",
            REST_FRAMEWORK={
                "DEFAULT_THROTTLE_RATES": {"quickscale_demo_api": "5/hour"},
            },
            USE_I18N=False,
            USE_TZ=False,
        )


class TestQuickscaleSessionAuthentication:
    """The core session authentication class declares the 401 challenge."""

    def test_is_the_one_session_authentication_class(self) -> None:
        from quickscale_core.runtime import QuickscaleSessionAuthentication

        assert issubclass(QuickscaleSessionAuthentication, SessionAuthentication)

    def test_anonymous_challenge_is_401(self) -> None:
        from quickscale_core.runtime import QuickscaleSessionAuthentication

        scheme = QuickscaleSessionAuthentication()
        assert scheme.authenticate_header(cast(Request, None)) == "Session"

    def test_facade_serves_the_submodule_symbol(self) -> None:
        from quickscale_core.runtime import QuickscaleSessionAuthentication
        from quickscale_core.runtime import drf as drf_helpers

        assert (
            QuickscaleSessionAuthentication
            is drf_helpers.QuickscaleSessionAuthentication
        )


def _request(
    *,
    user: object = None,
    meta: dict[str, str] | None = None,
) -> Request:
    """Build a request stand-in carrying only the throttle-relevant fields."""
    return cast(Request, SimpleNamespace(user=user, META=meta or {}))


def _view(scope: str | None = "quickscale_demo_api") -> object:
    return SimpleNamespace(throttle_scope=scope)


class TestQuickscaleScopedRateThrottle:
    """The core scoped throttle is rule 32's one attachment point."""

    def test_is_the_scoped_throttle_class(self) -> None:
        from rest_framework.throttling import ScopedRateThrottle

        from quickscale_core.runtime import QuickscaleScopedRateThrottle

        assert issubclass(QuickscaleScopedRateThrottle, ScopedRateThrottle)

    def test_facade_serves_the_submodule_symbol(self) -> None:
        from quickscale_core.runtime import QuickscaleScopedRateThrottle
        from quickscale_core.runtime import drf as drf_helpers

        assert QuickscaleScopedRateThrottle is drf_helpers.QuickscaleScopedRateThrottle

    def test_view_without_a_scope_is_allowed_without_a_bucket(self) -> None:
        from quickscale_core.runtime import QuickscaleScopedRateThrottle

        throttle = QuickscaleScopedRateThrottle()
        request = _request(meta={"REMOTE_ADDR": "10.0.0.1"})
        assert throttle.allow_request(request, _view(scope=None)) is True

    def test_authenticated_user_identity_is_the_pk(self) -> None:
        from quickscale_core.runtime import QuickscaleScopedRateThrottle

        throttle = QuickscaleScopedRateThrottle()
        # ``allow_request`` stamps the scope on the instance before DRF reads
        # the cache key; set it here to exercise the keying directly.
        throttle.scope = "quickscale_demo_api"
        request = _request(
            user=SimpleNamespace(pk=17, is_authenticated=True),
            meta={"REMOTE_ADDR": "10.0.0.1"},
        )
        assert (
            throttle.get_cache_key(request, _view())
            == "throttle_quickscale_demo_api_17"
        )

    def test_anonymous_identity_is_the_canonical_forwarded_ip(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from quickscale_core.runtime import QuickscaleScopedRateThrottle
        from quickscale_core.runtime import drf as drf_helpers

        monkeypatch.setattr(drf_helpers, "validated_proxy_settings", lambda: (True, 2))
        throttle = QuickscaleScopedRateThrottle()
        request = _request(
            user=SimpleNamespace(pk=None, is_authenticated=False),
            meta={
                "HTTP_X_FORWARDED_FOR": "203.0.113.9, 10.0.0.1",
                "REMOTE_ADDR": "10.0.0.1",
            },
        )
        assert throttle.get_ident(request) == "203.0.113.9"

    def test_untrusted_forwarding_ignores_a_spoofed_header(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from quickscale_core.runtime import QuickscaleScopedRateThrottle
        from quickscale_core.runtime import drf as drf_helpers

        monkeypatch.setattr(drf_helpers, "validated_proxy_settings", lambda: (False, 1))
        throttle = QuickscaleScopedRateThrottle()
        request = _request(
            meta={
                "HTTP_X_FORWARDED_FOR": "198.51.100.1",
                "REMOTE_ADDR": "10.0.0.99",
            }
        )
        assert throttle.get_ident(request) == "10.0.0.99"

    def test_short_forwarded_chain_falls_back_to_remote_addr(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from quickscale_core.runtime import QuickscaleScopedRateThrottle
        from quickscale_core.runtime import drf as drf_helpers

        monkeypatch.setattr(drf_helpers, "validated_proxy_settings", lambda: (True, 2))
        throttle = QuickscaleScopedRateThrottle()
        request = _request(
            meta={
                "HTTP_X_FORWARDED_FOR": "203.0.113.50",
                "REMOTE_ADDR": "10.0.0.42",
            }
        )
        assert throttle.get_ident(request) == "10.0.0.42"

    def test_zero_trusted_proxies_fall_back_to_remote_addr(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from quickscale_core.runtime import QuickscaleScopedRateThrottle
        from quickscale_core.runtime import drf as drf_helpers

        monkeypatch.setattr(drf_helpers, "validated_proxy_settings", lambda: (True, 0))
        throttle = QuickscaleScopedRateThrottle()
        request = _request(
            meta={
                "HTTP_X_FORWARDED_FOR": "203.0.113.50",
                "REMOTE_ADDR": "10.0.0.42",
            }
        )
        assert throttle.get_ident(request) == "10.0.0.42"

    def test_proxy_settings_fail_loud_without_cache_mutation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from django.core.exceptions import ImproperlyConfigured

        from quickscale_core.runtime import QuickscaleScopedRateThrottle
        from quickscale_core.runtime import drf as drf_helpers

        def _fail_loud() -> tuple[bool, int]:
            raise ImproperlyConfigured("USE_X_FORWARDED_FOR setting is required.")

        monkeypatch.setattr(drf_helpers, "validated_proxy_settings", _fail_loud)
        throttle = QuickscaleScopedRateThrottle()
        request = _request(
            user=SimpleNamespace(pk=None, is_authenticated=False),
            meta={"REMOTE_ADDR": "10.0.0.1"},
        )

        with (
            patch.object(throttle.cache, "add") as cache_add,
            patch.object(throttle.cache, "incr") as cache_incr,
            patch.object(throttle.cache, "set") as cache_set,
        ):
            with pytest.raises(ImproperlyConfigured):
                throttle.allow_request(request, _view())

        cache_add.assert_not_called()
        cache_incr.assert_not_called()
        cache_set.assert_not_called()


def _demo_pagination_class() -> type:
    """Return a module-style paginator subclass (imported after configuration)."""
    from quickscale_core.runtime import PlainListPagination

    class _DemoPagination(PlainListPagination):
        page_size_setting = "QUICKSCALE_DEMO_PER_PAGE"

    return _DemoPagination


class TestPlainListPagination:
    """The core paginator reads its size from the declared setting (rule 9)."""

    def test_is_a_page_number_pagination_subclass(self) -> None:
        from rest_framework.pagination import PageNumberPagination

        from quickscale_core.runtime import PlainListPagination

        assert issubclass(PlainListPagination, PageNumberPagination)

    def test_facade_serves_the_submodule_symbol(self) -> None:
        from quickscale_core.runtime import PlainListPagination
        from quickscale_core.runtime import drf as drf_helpers

        assert PlainListPagination is drf_helpers.PlainListPagination

    @override_settings(QUICKSCALE_DEMO_PER_PAGE=7)
    def test_page_size_comes_from_the_declared_setting(self) -> None:
        paginator = _demo_pagination_class()()
        assert paginator.get_page_size(cast(Request, None)) == 7

    def test_no_declared_setting_fails_loud(self) -> None:
        from quickscale_core.runtime import PlainListPagination

        with pytest.raises(ImproperlyConfigured, match="page_size_setting"):
            PlainListPagination().get_page_size(cast(Request, None))

    def test_missing_setting_fails_loud(self) -> None:
        from quickscale_core.runtime import PlainListPagination

        class _Missing(PlainListPagination):
            page_size_setting = "QUICKSCALE_DEMO_MISSING_PER_PAGE"

        with pytest.raises(ImproperlyConfigured, match="QUICKSCALE_DEMO_MISSING"):
            _Missing().get_page_size(cast(Request, None))

    @pytest.mark.parametrize("invalid", [0, -3, 2.9, True, "many", "25", None])
    def test_invalid_setting_values_fail_loud(self, invalid: object) -> None:
        paginator = _demo_pagination_class()()
        with override_settings(QUICKSCALE_DEMO_PER_PAGE=invalid):
            with pytest.raises(ImproperlyConfigured, match="QUICKSCALE_DEMO"):
                paginator.get_page_size(cast(Request, None))

    def test_response_keeps_the_bare_list_shape(self) -> None:
        paginator = _demo_pagination_class()()
        response = paginator.get_paginated_response([{"id": 1}, {"id": 2}])
        assert response.data == [{"id": 1}, {"id": 2}]

    def test_client_cannot_override_the_page_size(self) -> None:
        from quickscale_core.runtime import PlainListPagination

        assert PlainListPagination.page_size_query_param is None

    @override_settings(QUICKSCALE_DEMO_PER_PAGE=2)
    def test_page_past_the_end_answers_the_empty_list(self) -> None:
        """Following pages terminates on an empty page, not a 404."""
        paginator = _demo_pagination_class()()
        request = cast(Request, SimpleNamespace(query_params={"page": "3"}))
        assert paginator.paginate_queryset([1, 2, 3], request) == []

    @override_settings(QUICKSCALE_DEMO_PER_PAGE=2)
    def test_pages_within_range_page_normally(self) -> None:
        first_page = _demo_pagination_class()().paginate_queryset(
            [1, 2, 3],
            cast(Request, SimpleNamespace(query_params={})),
        )
        last_page = _demo_pagination_class()().paginate_queryset(
            [1, 2, 3],
            cast(Request, SimpleNamespace(query_params={"page": "2"})),
        )
        assert first_page == [1, 2]
        assert last_page == [3]

    @override_settings(QUICKSCALE_DEMO_PER_PAGE=2)
    def test_below_range_page_still_fails_as_drf_answers_it(self) -> None:
        from rest_framework.exceptions import NotFound

        with pytest.raises(NotFound):
            _demo_pagination_class()().paginate_queryset(
                [1, 2, 3],
                cast(Request, SimpleNamespace(query_params={"page": "0"})),
            )


def _ordering_request(**params: str) -> Request:
    """Build a request stand-in carrying only the ordering query parameters."""
    return cast(Request, SimpleNamespace(query_params=params))


def _ordering_view(**attributes: object) -> object:
    """Build a view stand-in carrying only the ordering attributes."""
    return SimpleNamespace(**attributes)


class TestStableOrderingFilter:
    """Client ordering reuses DRF's validation and ends on a unique key."""

    def test_is_an_ordering_filter_subclass(self) -> None:
        from rest_framework.filters import OrderingFilter

        from quickscale_core.runtime import StableOrderingFilter

        assert issubclass(StableOrderingFilter, OrderingFilter)

    def test_facade_serves_the_submodule_symbol(self) -> None:
        from quickscale_core.runtime import StableOrderingFilter
        from quickscale_core.runtime import drf as drf_helpers

        assert StableOrderingFilter is drf_helpers.StableOrderingFilter

    def test_appends_pk_to_a_client_ordering(self) -> None:
        from quickscale_core.runtime import StableOrderingFilter

        ordering = StableOrderingFilter().get_ordering(
            _ordering_request(ordering="created_at"),
            object(),
            _ordering_view(ordering=["name"], ordering_fields=["name", "created_at"]),
        )

        assert ordering == ["created_at", "pk"]

    def test_appends_pk_to_a_multi_term_client_ordering(self) -> None:
        from quickscale_core.runtime import StableOrderingFilter

        ordering = StableOrderingFilter().get_ordering(
            _ordering_request(ordering="-created_at,name"),
            object(),
            _ordering_view(ordering=["name"], ordering_fields=["name", "created_at"]),
        )

        assert ordering == ["-created_at", "name", "pk"]

    def test_appends_pk_to_the_view_default(self) -> None:
        from quickscale_core.runtime import StableOrderingFilter

        ordering = StableOrderingFilter().get_ordering(
            _ordering_request(),
            object(),
            _ordering_view(ordering=["name"], ordering_fields=["name", "created_at"]),
        )

        assert ordering == ["name", "pk"]

    def test_keeps_a_pk_final_term(self) -> None:
        from quickscale_core.runtime import StableOrderingFilter

        ordering = StableOrderingFilter().get_ordering(
            _ordering_request(),
            object(),
            _ordering_view(
                ordering=["name", "pk"], ordering_fields=["name", "created_at"]
            ),
        )

        assert ordering == ["name", "pk"]

    def test_recognizes_the_model_primary_key_name(self) -> None:
        from quickscale_core.runtime import StableOrderingFilter

        queryset = SimpleNamespace(
            model=SimpleNamespace(_meta=SimpleNamespace(pk=SimpleNamespace(name="id")))
        )
        ordering = StableOrderingFilter().get_ordering(
            _ordering_request(ordering="id"),
            queryset,
            _ordering_view(ordering=["name"], ordering_fields=["name", "id"]),
        )

        assert ordering == ["id"]

    def test_does_not_trust_an_unrelated_id_field(self) -> None:
        from quickscale_core.runtime import StableOrderingFilter

        custom_primary_key = SimpleNamespace(
            model=SimpleNamespace(
                _meta=SimpleNamespace(pk=SimpleNamespace(name="uuid"))
            )
        )
        custom = StableOrderingFilter().get_ordering(
            _ordering_request(ordering="id"),
            custom_primary_key,
            _ordering_view(ordering=["name"], ordering_fields=["name", "id"]),
        )
        unknown_model = StableOrderingFilter().get_ordering(
            _ordering_request(ordering="id"),
            object(),
            _ordering_view(ordering=["name"], ordering_fields=["name", "id"]),
        )

        assert custom == ["id", "pk"]
        assert unknown_model == ["id", "pk"]

    def test_preserves_a_django_ordering_expression(self) -> None:
        from django.db.models import F

        from quickscale_core.runtime import StableOrderingFilter

        expression = F("created_at").asc()
        ordering = StableOrderingFilter().get_ordering(
            _ordering_request(),
            object(),
            _ordering_view(ordering=[expression]),
        )

        assert ordering[0] is expression
        assert ordering[-1] == "pk"

    def test_invalid_client_ordering_falls_back_to_the_default_then_pk(self) -> None:
        from quickscale_core.runtime import StableOrderingFilter

        ordering = StableOrderingFilter().get_ordering(
            _ordering_request(ordering="unknown"),
            object(),
            _ordering_view(ordering=["name"], ordering_fields=["name", "created_at"]),
        )

        assert ordering == ["name", "pk"]

    def test_no_ordering_answers_empty(self) -> None:
        from quickscale_core.runtime import StableOrderingFilter

        ordering = StableOrderingFilter().get_ordering(
            _ordering_request(),
            object(),
            _ordering_view(ordering_fields=["name"]),
        )

        assert ordering == []
