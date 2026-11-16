"""Reusable current-organization helpers for request-scoped org access.

This module provides a small, explicit contract for reading and writing the
current organization on a Django request.  ``request.org`` remains the
back-compat carrier so that existing callers (including the billing module)
continue to work unchanged.

The ``require_current_org`` accessor is the strict fail-closed entry point:
it raises :class:`CurrentOrgError` when no organization context is available
instead of silently returning ``None``.

``ContextVar``-backed helpers (``set_current_org_id``,
``get_current_org_id``, ``reset_current_org_id``) so that tenant-scoped
managers can auto-filter without a ``request`` reference.

The connection-layer execute wrapper primes the
PostgreSQL GUC ``app.current_org_id`` from the ContextVar on the live
cursor before tenant SQL executes.  The ContextVar seam and the wrapper stay
in ``_current_org_priming``; this facade re-exports their public names and
keeps private names on the module that defines them (Module Conventions
rule 28).  The request-scoped scopes, the request/session accessors, the
canonical client-IP resolver, and the operator-access context manager stay on
this module, so the ``_get_operator_access``, ``_set_operator_access``,
``logger``, and ``set_db_current_org_id`` patch seams keep resolving.
"""

from __future__ import annotations

import contextlib
import logging
import uuid
from collections.abc import Iterator
from contextvars import ContextVar as ContextVar
from typing import Any

import quickscale_modules_orgs._current_org_priming as _priming

from quickscale_modules_orgs._current_org_priming import (
    get_current_org_id as get_current_org_id,
    install_priming_wrapper as install_priming_wrapper,
    reset_current_org_id as reset_current_org_id,
    set_current_org_id as set_current_org_id,
)
from quickscale_modules_orgs.exceptions import CurrentOrgError

logger = logging.getLogger(__name__)


def set_current_org(request: Any, org: Any) -> None:
    """Attach *org* to *request* as the active org for this cycle."""
    request.org = org


def get_current_org(request: Any) -> Any | None:
    """Return the active organization on *request*, or ``None`` if unset."""
    return getattr(request, "org", None)


def clear_current_org(request: Any) -> None:
    """Remove any active organization from *request*."""
    request.org = None


def require_current_org(request: Any) -> Any:
    """Return the active organization or raise :class:`CurrentOrgError`.

    This is the strict fail-closed accessor.  Callers that must have an
    organization context should prefer this over :func:`get_current_org`
    so that missing context is an explicit error rather than a silent
    ``None``.
    """
    organization = get_current_org(request)
    if organization is None:
        raise CurrentOrgError(
            "No current organization context available for this request."
        )
    return organization


# ---------------------------------------------------------------------------
# shared SET LOCAL helper for non-middleware callers
# ---------------------------------------------------------------------------


def _set_db_current_org_id(org_id: uuid.UUID | str) -> None:
    """Set PostgreSQL ``app.current_org_id`` for the active transaction scope.

    Non-middleware callers (e.g. generated social managed views) should call
    this inside a ``transaction.atomic()`` block alongside
    :func:`set_current_org_id`.

    Uses the shipped NULLIF-guarded contract documented in ``organizations.md``:
      ``NULLIF(current_setting('app.current_org_id', true), '')::uuid``

    Does nothing when the database backend is not PostgreSQL.
    This is the same ``SET LOCAL`` primitive used by
    :class:`~.middleware.TenantMiddleware` in its request lifecycle.
    """
    from django.db import connection

    if connection.vendor != "postgresql":
        return
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL app.current_org_id = %s", [str(org_id)])
    finally:
        _priming._clear_priming_memo(connection)


def reset_db_current_org_id() -> None:
    """Reset PostgreSQL ``app.current_org_id`` to the default (cleared).

    After calling this, ``current_setting('app.current_org_id', true)``
    returns the GUC default (``''`` on this PostgreSQL version), which the
    RLS policy converts to ``NULL::uuid`` via
    ``NULLIF(current_setting(...), '')::uuid`` — the "no org" fail-closed state.

    Must be called inside an active ``transaction.atomic()`` block because
    ``RESET`` (like ``SET LOCAL``) is transaction-scoped.
    Does nothing when the database backend is not PostgreSQL.
    """
    from django.db import connection

    if connection.vendor != "postgresql":
        return
    try:
        with connection.cursor() as cursor:
            cursor.execute("RESET app.current_org_id")
    finally:
        _priming._clear_priming_memo(connection)


# ---------------------------------------------------------------------------
# combined helper for non-middleware callers
# ---------------------------------------------------------------------------


def _set_current_org_for_context(*, org_id: uuid.UUID) -> None:
    """Set both the ContextVar and ``SET LOCAL app.current_org_id``.

    .. deprecated::
       Prefer :func:`org_scope` for new code.  This helper is retained
       for management-command callers that need the raw ContextVar+GUC
       pair without the ``transaction.atomic()`` wrapper.

    Non-middleware callers (management commands, background tasks, or any
    code outside the request cycle) should call this inside a
    ``transaction.atomic()`` block to establish consistent org context for
    both Python-level tenant-scoped managers and database-level row security.

    Combines :func:`set_current_org_id` and :func:`_set_db_current_org_id`
    so callers do not need to remember both calls.

    Example::

        with transaction.atomic():
            _set_current_org_for_context(org_id=organization.pk)
            # ... tenant-scoped queries and DB SET LOCAL are in sync ...
    """
    set_current_org_id(org_id)
    set_db_current_org_id(org_id)


# ---------------------------------------------------------------------------
# Phase 2 — request-scoped _tenant_context (no atomic wrapper)
# ---------------------------------------------------------------------------


def _restore_current_org_id(prior: uuid.UUID | None) -> None:
    """Restore the DB GUC after a _tenant_context() scope exits.

    Issues ``SET LOCAL`` (transaction-scoped) to restore *prior* or to clear
    the GUC to its default (empty string) when *prior* was ``None``.  Using
    ``SET LOCAL`` instead of ``RESET`` avoids session-level side effects that
    can leak across test transactions.
    """
    from django.db import connection

    if connection.vendor != "postgresql":
        return
    try:
        with connection.cursor() as cursor:
            if prior is None:
                cursor.execute("SET LOCAL app.current_org_id = ''")
            else:
                cursor.execute("SET LOCAL app.current_org_id = %s", [str(prior)])
    finally:
        _priming._clear_priming_memo(connection)


@contextlib.contextmanager
def org_scope_restored() -> Iterator[None]:
    """Restore the tenant context captured on entry when the caller's scope exits.

    Enter this **before** establishing a caller-managed org scope: the caller
    sets the ContextVar (for tenant-scoped managers and the GUC priming
    wrapper) and manages its own ``transaction.atomic()`` boundaries.  On
    exit the prior ContextVar is restored and, on PostgreSQL inside an active
    transaction, the prior ``app.current_org_id`` GUC and the per-transaction
    priming memo are restored too.  ``SET LOCAL`` is transaction-scoped, so
    without that restore the caller's org would leak to later no-context
    queries in the same outer transaction (fail-closed contract).

    This is the seam modules use for their own write scopes; it keeps the
    GUC, priming-memo, and vendor details on the module that owns them.  For
    a scope that also opens the transaction, use :func:`org_scope`.

    Cleanup is failure-safe: the Python ContextVar is restored in an outer
    ``finally``, and the database GUC is restored only while the live
    transaction can accept SQL.  When the scope's body raises, a skipped or
    failed cleanup is logged and the original exception is preserved.
    """
    prior = get_current_org_id()
    try:
        try:
            yield
        except BaseException:
            set_current_org_id(prior)
            _restore_tenant_context_after_error(prior)
            raise
        else:
            set_current_org_id(prior)
            if _scope_transaction_usable():
                _restore_current_org_id(prior)
    finally:
        set_current_org_id(prior)


@contextlib.contextmanager
def _tenant_context(org_id: uuid.UUID | None) -> Iterator[None]:
    """Request-scoped activation: set ContextVar + DB ``app.current_org_id``.

    Unlike :func:`org_scope`, this does **not** wrap in
    ``transaction.atomic()`` — the caller is responsible for managing
    database transaction boundaries.  An active transaction is required
    for the ``SET LOCAL`` commands to succeed.

    Intended for request-scoped callers (admin views, endpoints) that
    already manage their own transaction lifecycle or run inside a
    middleware atomic block.

    On entry:
    * Captures the prior ContextVar value.
    * Sets the ContextVar to *org_id* (or ``None`` for fail-closed).
    * Issues ``SET LOCAL app.current_org_id`` (or ``RESET`` when *org_id*
      is ``None``) so that FORCE RLS on PostgreSQL allows or denies queries.

    On exit: restores the prior ContextVar **and** the prior DB GUC
    so that nested ``_tenant_context()`` use never leaves the DB
    ``app.current_org_id`` desynchronized from the Python-level scope.

    Cleanup is failure-safe: the Python ContextVar is restored in an outer
    ``finally``, and database state is restored only while the live
    transaction can accept SQL.  When the scope's body raises, a skipped or
    failed cleanup is logged and the original exception is preserved.

    Examples
    --------
    Inside an admin view with explicit transaction management::

        with transaction.atomic():
            with _tenant_context(org_id):
                # ... queries run with ContextVar and DB GUC set ...

    Inside middleware (which wraps the entire request in ``org_scope``
    or an equivalent atomic block)::

        with _tenant_context(organization.pk):
            response = self.get_response(request)
    """
    prior = get_current_org_id()
    if org_id is None:
        try:
            try:
                set_current_org_id(None)
                reset_db_current_org_id()
                yield
            except BaseException:
                set_current_org_id(prior)
                _restore_tenant_context_after_error(prior, fail_closed_scope=True)
                raise
            else:
                set_current_org_id(prior)
                # Restore the DB GUC so nested _tenant_context() stays in sync.
                if _scope_transaction_usable():
                    if prior is None:
                        reset_db_current_org_id()
                    else:
                        set_db_current_org_id(prior)
        finally:
            set_current_org_id(prior)
        return

    set_current_org_id(org_id)
    try:
        try:
            set_db_current_org_id(org_id)
            yield
        except BaseException:
            set_current_org_id(prior)
            _restore_tenant_context_after_error(prior)
            raise
        else:
            set_current_org_id(prior)
            # Restore the DB GUC so nested _tenant_context() stays in sync.
            # Use SET LOCAL with DEFAULT when prior was None so we reset the
            # transaction-scoped GUC without affecting the session default
            # (regression: RESET is session-scoped and can
            # interact unexpectedly with connection-level state).
            if _scope_transaction_usable():
                _restore_current_org_id(prior)
    finally:
        set_current_org_id(prior)


# ---------------------------------------------------------------------------
# unified org_scope context manager
# ---------------------------------------------------------------------------


def _scope_transaction_usable() -> bool:
    """Return whether the live transaction can accept tenant cleanup SQL."""
    from django.db import connection

    return (
        connection.vendor == "postgresql"
        and connection.in_atomic_block
        and not connection.needs_rollback
        and not connection.closed_in_transaction
    )


def _restore_tenant_context_after_error(
    prior: uuid.UUID | None,
    *,
    fail_closed_scope: bool = False,
) -> None:
    """Restore the tenant GUC after a scope error without replacing that error.

    The cleanup SQL runs only while the live transaction can accept it.  A
    skipped or failed cleanup is logged: the rollback clears the
    transaction-scoped GUC anyway, and the caller's original exception must
    be the one that surfaces.

    ``fail_closed_scope`` keeps :func:`_tenant_context`'s ``org_id=None``
    branch on the same ``RESET``/restore primitive it uses on a normal exit.
    """
    if not _scope_transaction_usable():
        logger.warning(
            "Tenant context database cleanup skipped after an org scope error "
            "because the transaction is no longer usable; the original error "
            "is preserved."
        )
        return
    try:
        if fail_closed_scope:
            if prior is None:
                reset_db_current_org_id()
            else:
                set_db_current_org_id(prior)
        else:
            _restore_current_org_id(prior)
    except Exception:
        logger.warning(
            "Tenant context database restore failed after an org scope "
            "error; the original error is preserved."
        )


@contextlib.contextmanager
def org_scope(organization: Any) -> Iterator[None]:
    """Set ContextVar + DB ``app.current_org_id`` for the active execution context.

    This is the **preferred, unified entry point** for entering org scope
    from middleware and module-level callers.  On entry it sets the ContextVar
    and opens a ``transaction.atomic()`` block that wraps ``SET LOCAL
    app.current_org_id`` so that RLS-protected tables see the expected tenant
    context.

    On exit it restores both the prior ContextVar value and the prior DB-side
    ``app.current_org_id`` so tenant context never leaks across call
    boundaries, even under nested ``org_scope`` use (fail-closed
    contract).

    Cleanup is failure-safe: the Python ContextVar reset lives in an outer
    ``finally`` covering setup, the body, cleanup and transaction exit.
    Activation follows savepoint creation and cleanup clears the ContextVar
    first, so rollback cannot re-establish the departing tenant.

    Parameters
    ----------
    organization : object or None
        A Django model instance with a ``pk`` attribute (typically
        ``Organization``), or ``None`` to clear the ContextVar and reset
        the DB setting (fail-closed — RLS queries return zero rows).

    Yields
    ------
    None
    """
    prior = get_current_org_id()
    from django.db import transaction

    try:
        try:
            with transaction.atomic():
                # Activate inside the savepoint so rollback restores the prior GUC.
                set_current_org_id(None if organization is None else organization.pk)
                try:
                    if organization is None:
                        reset_db_current_org_id()
                    else:
                        set_db_current_org_id(organization.pk)
                    yield
                finally:
                    # Clear the context before cleanup SQL so the priming
                    # wrapper cannot re-establish the departing tenant.
                    set_current_org_id(None)
                _restore_current_org_id(prior)
                set_current_org_id(prior)
        except BaseException:
            # The inner atomic has rolled back, so a usable outer transaction
            # can accept cleanup again; the savepoint protects it if cleanup
            # fails, and a failing cleanup must never replace the error.
            if _scope_transaction_usable():
                try:
                    with transaction.atomic():
                        _restore_current_org_id(prior)
                except Exception:
                    logger.warning(
                        "Tenant context database restore failed after an org "
                        "scope error; the original error is preserved."
                    )
            raise
    finally:
        set_current_org_id(prior)


# ---------------------------------------------------------------------------
# shared canonical client-IP resolver for module/runtime code
# ---------------------------------------------------------------------------
# Provides the importable live runtime resolver ``get_client_ip(request)`` for
# forms and other module callers.  Generated settings supply
# ``USE_X_FORWARDED_FOR``/``TRUSTED_PROXY_COUNT`` for this resolver and DRF
# ``NUM_PROXIES``. Fresh projects normalize XFF in project middleware before
# both paths; this resolver consumes the uppercase proxy settings dynamically
# and still fails closed when called without that boundary.
#
# Semantics:
# * When ``USE_X_FORWARDED_FOR`` is truthy and ``TRUSTED_PROXY_COUNT > 0``,
#   resolve the real client IP from the ``X-Forwarded-For`` chain (counting
#   ``-TRUSTED_PROXY_COUNT`` from the right, matching DRF NUM_PROXIES).
# * Otherwise fall back to ``request.META.get("REMOTE_ADDR", "")``.
# * A chain shorter than the declared proxy count also falls back to
#   REMOTE_ADDR (fail-closed — never trust a potentially spoofed leftmost
#   address).
# ---------------------------------------------------------------------------


def _trusted_proxy_settings() -> tuple[bool, int]:
    """Read and validate the trusted-proxy settings, failing loud when absent."""
    from django.conf import settings
    from django.core.exceptions import ImproperlyConfigured

    try:
        use_xff = settings.USE_X_FORWARDED_FOR
    except AttributeError as exc:
        raise ImproperlyConfigured("USE_X_FORWARDED_FOR setting is required.") from exc

    if not isinstance(use_xff, bool):
        raise ImproperlyConfigured(
            f"USE_X_FORWARDED_FOR must be a bool, got {use_xff!r}"
        )

    try:
        proxy_count = settings.TRUSTED_PROXY_COUNT
    except AttributeError as exc:
        raise ImproperlyConfigured("TRUSTED_PROXY_COUNT setting is required.") from exc

    if isinstance(proxy_count, bool) or not isinstance(proxy_count, int):
        raise ImproperlyConfigured(
            f"TRUSTED_PROXY_COUNT must be a non-negative integer, got {proxy_count!r}"
        )
    if proxy_count < 0:
        raise ImproperlyConfigured(
            f"TRUSTED_PROXY_COUNT must be a non-negative integer, got {proxy_count}"
        )
    return use_xff, proxy_count


def _forwarded_client_ip(request: object, proxy_count: int) -> str:
    """Resolve the client IP from the X-Forwarded-For chain, counting from the right."""
    x_forwarded_for: str = (
        request.META.get("HTTP_X_FORWARDED_FOR", "")  # type: ignore[attr-defined]
    ).strip()
    if not x_forwarded_for:
        return request.META.get("REMOTE_ADDR", "")  # type: ignore[attr-defined]

    ips = [ip.strip() for ip in x_forwarded_for.split(",") if ip.strip()]
    if len(ips) >= proxy_count:
        return ips[-proxy_count]

    return request.META.get("REMOTE_ADDR", "")  # type: ignore[attr-defined]


def get_client_ip(request: object) -> str:
    """Return the canonical client IP address for *request*.

    When ``USE_X_FORWARDED_FOR`` is enabled and a positive
    ``TRUSTED_PROXY_COUNT`` is configured, resolves the real
    client IP from the ``X-Forwarded-For`` header chain.

    In all other cases — including the default configuration of
    ``USE_X_FORWARDED_FOR=False`` and/or ``TRUSTED_PROXY_COUNT=0`` —
    returns ``request.META.get("REMOTE_ADDR", "")``, preserving
    single-host behaviour with no configuration change.

    Raises ``ImproperlyConfigured`` when either trusted-proxy setting is
    missing or invalid instead of silently defaulting.
    """
    use_xff, proxy_count = _trusted_proxy_settings()
    if not use_xff or proxy_count <= 0:
        return request.META.get("REMOTE_ADDR", "")  # type: ignore[attr-defined]
    return _forwarded_client_ip(request, proxy_count)


class ClientIPThrottleMixin:
    """Provide the canonical client identity hook for request throttles.

    The mixin intentionally has no framework dependency.  A framework-specific
    throttle can combine it with its own throttle base class while keeping
    client-IP selection and fail-loud proxy-setting validation in this module.
    """

    def get_ident(self, request: object) -> str:
        """Return the client identity selected by :func:`get_client_ip`."""
        return get_client_ip(request)


# ---------------------------------------------------------------------------
# operator_access context manager
# ---------------------------------------------------------------------------
# Superuser-gated, audit-logged context manager for cross-tenant reads.
# Temporarily sets the PostgreSQL GUC ``app.operator_access`` to ``'on'``
# so FORCE RLS policies allow queries matching any ``organization_id``.
# ---------------------------------------------------------------------------

_OPERATOR_ACCESS_GUC = "app.operator_access"
"""PostgreSQL GUC that signals operator-access mode to RLS policies."""


def _get_operator_access() -> str:
    """Return the current ``app.operator_access`` GUC value.

    Returns ``''`` (empty string) on non-PostgreSQL databases or when
    the GUC is at its default (unset) value.

    Raises :class:`django.core.exceptions.ImproperlyConfigured` when
    called on PostgreSQL outside an active ``transaction.atomic()``
    block, because ``current_setting`` reads would see session-level
    state rather than transaction-scoped GUC values.

    Used by :func:`operator_access` to save/restore the prior GUC for
    nesting safety.
    """
    from django.core.exceptions import ImproperlyConfigured
    from django.db import connection

    if connection.vendor != "postgresql":
        return ""
    if not connection.in_atomic_block:
        raise ImproperlyConfigured(
            "app.operator_access GUC cannot be read outside an "
            "active transaction.atomic() block on PostgreSQL."
        )
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT COALESCE(NULLIF(current_setting(%s, true), ''), '')",
            [_OPERATOR_ACCESS_GUC],
        )
        (result,) = cursor.fetchone()
        return result


def _set_operator_access(value: str) -> None:
    """Set the ``app.operator_access`` GUC via ``SET LOCAL``.

    Transaction-scoped — must be called inside an active
    ``transaction.atomic()`` block.

    Raises :class:`django.core.exceptions.ImproperlyConfigured` when
    called on PostgreSQL outside an active ``transaction.atomic()``
    block, because ``SET LOCAL`` would be a silent no-op.

    No-op on non-PostgreSQL databases.

    Args:
        value: ``'on'`` or ``''`` (empty string to clear).
    """
    from django.core.exceptions import ImproperlyConfigured
    from django.db import connection

    if connection.vendor != "postgresql":
        return
    if not connection.in_atomic_block:
        raise ImproperlyConfigured(
            "app.operator_access GUC cannot be set outside an "
            "active transaction.atomic() block on PostgreSQL."
        )
    with connection.cursor() as cursor:
        cursor.execute(f"SET LOCAL {_OPERATOR_ACCESS_GUC} = %s", [value])


@contextlib.contextmanager
def _audited_cross_tenant_read(
    *,
    reason: str,
    audit_extra: dict[str, object] | None = None,
) -> Iterator[None]:
    """Activate and audit the read-only cross-tenant RLS selector.

    ``audit_extra`` carries the identity the caller entered through —
    ``user_id`` for :func:`operator_access`, ``command`` for
    :func:`operator_access_for_command` — so both the activation and the
    deactivation line record it beside the reason (decisions rule 24).
    The internal account-removal seam passes neither.
    """
    extra: dict[str, object] = {"reason": reason, **(audit_extra or {})}
    prior = _get_operator_access()
    _set_operator_access("on")
    logger.info(
        "operator_access activated",
        extra=extra,
    )
    try:
        yield
    finally:
        _set_operator_access(prior)
        logger.info(
            "operator_access deactivated",
            extra=extra,
        )


@contextlib.contextmanager
def operator_access(*, user: object, reason: str) -> Iterator[None]:
    """Platform-operator-gated, audit-logged context manager for cross-tenant reads.

    Temporarily sets the PostgreSQL GUC ``app.operator_access`` to
    ``'on'`` via ``SET LOCAL`` so that FORCE RLS policies allow queries
    matching **any** ``organization_id`` (see the OR clause added
    to ``_tenancy_rls._FORCE_RLS_FORWARD_SQL`` ``_select`` sub-policy).

    The elevation is **transaction-scoped**: ``SET LOCAL`` applies only
    within the current database transaction and is automatically reset
    on transaction end.  Callers must be inside an active
    ``transaction.atomic()`` block.

    **Nesting-safe**: saves the prior ``app.operator_access`` GUC value
    on entry and restores it on exit, so nested ``operator_access()``
    use correctly preserves the outer scope.

    **Operator-gated:** the context manager itself checks
    ``is_platform_operator(user)`` (the one helper, Module Conventions
    rule 44) and refuses a non-operator, with a ``WARNING`` audit log
    line, before the GUC is touched.  View callers pass
    ``request.user``; management commands, which have no request user,
    enter through :func:`operator_access_for_command` instead.

    **Audit-logged:** activation, deactivation, and refusal are recorded
    via stdlib logging with structured ``extra`` fields — ``reason``
    plus the operator's ``user_id`` — under decisions rule 24.

    Usage::

        from quickscale_modules_orgs.current_org import operator_access

        with transaction.atomic():
            with operator_access(user=request.user, reason="Support ticket #12345"):
                rows = MyModel.all_objects.filter(...)

    Args:
        user: The authenticated user seeking cross-tenant read access;
            must satisfy ``is_platform_operator`` (typically
            ``request.user``).
        reason: Human-readable explanation of why operator access is
            needed.  Logged at ``INFO`` level for audit review (e.g.
            ``"Support ticket #12345 — investigate billing discrepancy"``).

    Yields:
        None

    Raises:
        PermissionDenied: *user* is not a platform operator.  The
            refusal is logged before the exception is raised, and the
            ``app.operator_access`` GUC is never changed.
    """
    from django.core.exceptions import PermissionDenied

    from .permissions import is_platform_operator

    if not is_platform_operator(user):
        logger.warning(
            "operator_access refused for non-operator user",
            extra={"reason": reason, "user_id": getattr(user, "pk", None)},
        )
        raise PermissionDenied(
            "Operator access requires a platform operator (authenticated superuser)."
        )
    with _audited_cross_tenant_read(
        reason=reason,
        audit_extra={"user_id": getattr(user, "pk", None)},
    ):
        yield


@contextlib.contextmanager
def _command_audited_read_scope(*, command: str, reason: str) -> Iterator[None]:
    """Activate the audited cross-tenant read scope for a command caller.

    The one body behind :func:`operator_access_for_command` and orgs'
    ``command_operator_read_scope`` capability hook, so both record the same
    ``command`` and ``reason`` audit fields.  It stays private: the public
    command-only entry remains the one rule 44 allows outside
    ``management/commands/``.
    """
    with _audited_cross_tenant_read(
        reason=reason,
        audit_extra={"command": command},
    ):
        yield


@contextlib.contextmanager
def operator_access_for_command(*, command: str, reason: str) -> Iterator[None]:
    """Command-only variant of :func:`operator_access` for management commands.

    Management commands have no request user to check, so they enter the
    audited cross-tenant read scope through this variant instead: its
    activation and deactivation log lines carry the ``command`` name plus
    the ``reason`` as structured ``extra`` fields (decisions rule 24).
    It is importable only from ``management/commands/``; the
    module-conventions harness (rule 44) refuses a reference to it in
    module source elsewhere.

    Transaction scope, nesting safety, and the read-only SELECT-policy
    contract are identical to :func:`operator_access`.

    Usage::

        from django.db import transaction

        from quickscale_modules_orgs.current_org import operator_access_for_command

        with transaction.atomic():
            with operator_access_for_command(
                command="quickscale_forms_seed_presets",
                reason="lookup existing preset slugs",
            ):
                rows = MyModel.all_objects.filter(...)

    Args:
        command: The management command's name, recorded in the audit
            log lines.
        reason: Human-readable explanation of why operator access is
            needed.

    Yields:
        None
    """
    with _command_audited_read_scope(command=command, reason=reason):
        yield


def _model_user_reference_attnames(
    model: Any,
    user_model: Any,
) -> tuple[str, ...]:
    """Return nullable FK attnames on *model* that reference *user_model*."""
    return tuple(
        field.attname
        for field in model._meta.concrete_fields
        if field.is_relation and field.null and field.related_model is user_model
    )


def account_deletion_user_reference_organization_ids(
    user_id: Any,
    *,
    included_app_labels: frozenset[str] | None = None,
    excluded_app_labels: frozenset[str] = frozenset(),
) -> set[Any]:
    """Return tenant orgs that retain nullable provenance for one user.

    Account removal must reconcile provider state that stays attributed to the
    person in organizations they have left, so it needs a cross-tenant read.
    The generic ``operator_access`` context is reserved for explicitly
    authorized operator callers because it yields an unrestricted read scope;
    this narrow seam validates the installed tenant/user relation shape and
    returns only matching ``organization_id`` values.  The removal then locks
    and reconciles those organizations under each one's ordinary write scope;
    the seam itself nulls nothing.

    Discovery executes one indexed query per matching tenant model, rather
    than one query per model for every organization in the deployment. Its
    query count is therefore independent of the total tenant count.
    """
    if included_app_labels is not None and included_app_labels & excluded_app_labels:
        raise ValueError("Included and excluded app labels must not overlap.")

    from django.contrib.auth import get_user_model
    from django.db import transaction
    from django.db.models import Q

    from .tenancy import get_tenant_models

    user_model = get_user_model()
    organization_ids: set[Any] = set()
    with transaction.atomic():
        with _audited_cross_tenant_read(reason="account removal provenance discovery"):
            for model in get_tenant_models():
                app_label = model._meta.app_label
                if (
                    included_app_labels is not None
                    and app_label not in included_app_labels
                ):
                    continue
                if app_label in excluded_app_labels:
                    continue

                field_attnames = _model_user_reference_attnames(model, user_model)
                if not field_attnames:
                    continue

                reference_filter = Q(**{field_attnames[0]: user_id})
                for field_attname in field_attnames[1:]:
                    reference_filter |= Q(**{field_attname: user_id})
                organization_ids.update(
                    model.all_objects.filter(  # type: ignore[attr-defined]
                        reference_filter
                    )
                    .values_list("organization_id", flat=True)
                    .distinct()
                )
    return organization_ids


# ---------------------------------------------------------------------------
# Compatibility aliases (retained after hard-fail gate)
# ---------------------------------------------------------------------------
# These compatibility aliases are retained even though the lint gate
# now hard-fails on new external use.  The aliases exist for backward
# compatibility with management-command and test code that references them
# through the orgs-internal exemption. None-path hardening was
# deferred (see roadmap.md) — the aliases confirm
# that no semantic change was made to the None-context wrapper path in this
# release.
# ---------------------------------------------------------------------------

set_db_current_org_id = _set_db_current_org_id
"""Compatibility alias — prefer :func:`org_scope` for new code."""

set_current_org_for_context = _set_current_org_for_context
"""Compatibility alias — prefer :func:`org_scope` for new code."""

tenant_context = _tenant_context
"""Compatibility alias — prefer :func:`org_scope` for new code."""
