"""Django app configuration for QuickScale organizations.

BYPASSRLS/SUPERUSER boot guard: raises
``ImproperlyConfigured`` at startup when connected as a PostgreSQL role
with the BYPASSRLS privilege and/or the SUPERUSER attribute.  The guard
has two narrow exemptions:

1. ``QS_PRIVILEGED_COMMAND`` set to a sanctioned privileged
   DB command (``migrate`` or ``createcachetable``) — launchers set
   this env var alongside ``QS_RUNTIME_DB_URL=""`` so DDL runs under
   the superuser ``DATABASE_URL`` with BYPASSRLS.
2. ``QS_ALLOW_BYPASSRLS=1`` env-var escape hatch — for
   intentional single-tenant/development use, never runtime serving.

All other startup paths (including ``manage.py runserver``,
gunicorn, and WSGI) remain fail-closed regardless of
``QS_ORGS_MODE`` or ``DEBUG``.

The priming seam installs the connection-layer GUC priming execute wrapper
on every Django ``DatabaseWrapper`` so that ``SET LOCAL app.current_org_id``
is derived from the ContextVar in the same transaction as tenant SQL.

The privileged-command exemption narrows to ``check_rls_role()``
alone; the priming install, the last-owner ``pre_delete`` backstop,
and the check registration run on every startup path.
"""

import contextlib

from collections.abc import Callable, Iterable, Iterator
from typing import Any, cast

from django.apps import AppConfig
from django.db.backends.signals import connection_created

from quickscale_core.runtime import (
    register_module_checks,
    register_module_settings_check,
)
from quickscale_modules_orgs.removal import (
    CACHE_STATE,
    OWNED_PERSONAL_DATA,
    OWNED_TENANT_ROWS,
    PURGE_TOMBSTONE,
    OrganizationRemovalObligation,
    RemovalAction,
    RemovalBoundary,
)


def _install_priming_on_connection(
    sender: object,
    connection: object,
    **kwargs: object,
) -> None:
    """Signal handler: install the priming wrapper on a new connection.

    Connected in ``QuickscaleOrgsConfig.ready()`` to
    ``django.db.backends.signals.connection_created`` so that every new
    ``DatabaseWrapper`` receives the execute wrapper automatically.
    """
    from quickscale_modules_orgs.current_org import install_priming_wrapper

    install_priming_wrapper(connection)


class QuickscaleOrgsConfig(AppConfig):
    """Configuration for the QuickScale organizations module."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "quickscale_modules_orgs"
    label = "quickscale_orgs"
    verbose_name = "QuickScale Organizations"

    def removal_obligations(self) -> tuple[OrganizationRemovalObligation, ...]:
        """Declare orgs' own organization-removal obligations.

        Every domain declares the obligations it owns from its own
        ``AppConfig``; ``orgs`` aggregates them for both removal boundaries.
        These four are orgs' own: the marker-derived tenant rows it deletes,
        the memberships and invitation addresses it anonymizes when the
        account is removed, the organization-scoped cache state those rows
        leave behind, and the purge tombstone it records.
        """
        return (
            OrganizationRemovalObligation(
                name=OWNED_TENANT_ROWS,
                purge_action=RemovalAction.DELETE,
                anonymize_action=RemovalAction.SKIP,
                anonymize_skip_reason=(
                    "Account deletion removes the person while retaining "
                    "organization data."
                ),
            ),
            OrganizationRemovalObligation(
                name=OWNED_PERSONAL_DATA,
                purge_action=RemovalAction.DELETE,
                anonymize_action=RemovalAction.ANONYMIZE,
            ),
            OrganizationRemovalObligation(
                name=CACHE_STATE,
                purge_action=RemovalAction.INVALIDATE,
                anonymize_action=RemovalAction.SKIP,
                anonymize_skip_reason=(
                    "Retained organization data keeps its organization-scoped "
                    "cache state."
                ),
            ),
            OrganizationRemovalObligation(
                name=PURGE_TOMBSTONE,
                purge_action=RemovalAction.RECORD,
                anonymize_action=RemovalAction.SKIP,
                anonymize_skip_reason=(
                    "No organization is removed, so account deletion writes no "
                    "purge tombstone."
                ),
            ),
        )

    def removal_boundary_implementations(
        self,
    ) -> dict[RemovalBoundary, tuple[str, str, str]]:
        """Declare orgs' purge boundary implementation (Module Conventions rule 34).

        Each removal boundary's owner declares where its implementation lives,
        so the discharge check holds no other module's label or module path.
        """
        return {
            RemovalBoundary.PURGE: (
                self.name,
                "quickscale_modules_orgs.management.commands."
                "quickscale_orgs_purge_organization",
                "Command.handle",
            ),
        }

    def post_login_redirect_hooks(self) -> tuple[Callable[[Any], str | None], ...]:
        """Declare orgs' post-login redirect hook (Module Conventions rule 4).

        Auth owns the single allauth adapter and collects every installed
        module's declared hooks, using the first URL one returns; orgs
        declares the organization-aware redirect here so it imports no part
        of auth.
        """
        from quickscale_modules_orgs._redirects import post_login_redirect

        return (post_login_redirect,)

    def post_signup_redirect_hooks(self) -> tuple[Callable[[Any], str | None], ...]:
        """Declare orgs' post-signup redirect hook (Module Conventions rule 4)."""
        from quickscale_modules_orgs._redirects import post_signup_redirect

        return (post_signup_redirect,)

    def notification_templates(self) -> dict[str, Any]:
        """Declare orgs' own invitation template (rules 4, 8, 20).

        The key is ``quickscale_orgs.invitation`` and the bodies live under
        the module's own ``templates/quickscale_orgs/email/``; notifications
        collects the declaration through the shared
        ``notification_templates`` capability, so orgs' key and bodies stay
        orgs' own.
        """
        from quickscale_modules_notifications.services import (
            NotificationTemplateDefinition,
        )

        return {
            "quickscale_orgs.invitation": NotificationTemplateDefinition(
                subject_template="quickscale_orgs/email/invitation_subject.txt",
                text_template="quickscale_orgs/email/invitation_body.txt",
                html_template="quickscale_orgs/email/invitation_body.html",
                required_context=frozenset(
                    {
                        "organization_name",
                        "invitee_email",
                        "inviter_name",
                        "role_display",
                        "accept_url",
                        "expires_at",
                    }
                ),
            ),
        }

    def organization_cache_invalidation_hooks(
        self,
    ) -> tuple[Callable[[object], None], ...]:
        """Declare orgs' organization-cache invalidation hook (Module Conventions rule 4).

        The purge boundary collects every installed app's declared hook
        through the shared core helper, so it runs each declaring app's own
        invalidation without reading a hook attribute off every app config.
        orgs' hook clears the keys installed modules declare through the
        ``organization_cache_keys`` capability.
        """
        return (self.invalidate_organization_cache,)

    def invalidate_organization_cache(self, organization_id: object) -> None:
        """Invalidate every installed app's declared organization-scoped keys.

        This is the executor for the ``cache-state`` obligation declared
        in :meth:`removal_obligations`: the purge boundary calls it after the
        organization's rows are deleted, and the tombstone retry path calls it
        to heal an invalidation that failed.  Each cache-owning module declares
        its own keys through the rule 4 ``organization_cache_keys`` capability,
        so orgs names no other module and clears exactly what its modules
        declare.
        """
        from django.core.cache import cache

        from quickscale_core.runtime import collect_capabilities

        keys: list[str] = []
        for declaration in collect_capabilities("organization_cache_keys"):
            cache_keys = cast("Callable[[object], Iterable[str]]", declaration)
            keys.extend(cache_keys(organization_id))
        if keys:
            cache.delete_many(keys)

    def anonymize_account(
        self,
        user: Any,
        original_email: str,
        original_name: str,
        original_username: str,
        *,
        email_verified: bool,
    ) -> None:
        """Scrub orgs' personal data as the ``quickscale_orgs:personal-data`` executor.

        The anonymize boundary runs this hook inside its anonymization
        transaction: the person leaves every organization and, when the
        boundary verified the address, their invitation addresses are
        scrubbed and pending ones withdrawn.  The pre-scrub identity
        arguments let handler order not matter.
        """
        from quickscale_modules_orgs import _anonymization

        _anonymization.anonymize_account(
            user,
            original_email,
            original_name,
            original_username,
            email_verified=email_verified,
        )

    def anonymize_handlers(self) -> tuple[Any, ...]:
        """Declare orgs' account-anonymization handler (rule 4).

        The anonymize boundary collects every installed app's declared handler
        through the shared core helper and runs them in one transaction; orgs
        declares its own app config as its handler.
        """
        return (self,)

    def operator_read_scope_providers(self) -> tuple[Any, ...]:
        """Declare orgs' audited cross-tenant read scope (rule 4).

        A management command that must read every tenant's rows collects this
        capability and enters the scope its provider supplies.  Orgs always
        declares itself, so an installed but switched-off module is refused by
        the hook instead of being read as a project with nothing hidden.
        """
        return (self,)

    @contextlib.contextmanager
    def command_operator_read_scope(
        self, *, command: str, reason: str
    ) -> Iterator[None]:
        """Enter orgs' audited cross-tenant SELECT scope for a command caller.

        The capability hook such a command enters.  A switched-off orgs module
        refuses the scope with a ``CommandError`` instead of letting the caller
        report RLS-hidden rows as if they did not exist.
        """
        from django.core.management.base import CommandError

        from quickscale_modules_orgs import services
        from quickscale_modules_orgs.current_org import _command_audited_read_scope

        if not services.is_enabled():
            raise CommandError(
                "The QuickScale orgs module is switched off, so the audited "
                "cross-tenant read scope is unavailable. Switch orgs on and retry."
            )
        with _command_audited_read_scope(command=command, reason=reason):
            yield

    def ready(self) -> None:
        # ---- Rule 10 — startup checks through the shared helper --------
        # The helper runs every check eagerly, so runserver, migrate, and a
        # WSGI server all refuse to start on an error-level failure, and it
        # registers the same callables as ``quickscale_orgs`` system checks
        # for ``manage.py check``.  Order matters: rule 3's generic check
        # validates QS_ORGS_MODE before the BYPASSRLS/SUPERUSER role guard.
        #
        # a privileged command exempts *only* the role check, inside
        # check_rls_role.  The installations below stay unconditional, so a
        # privileged ``migrate`` still gets the GUC priming wrapper and the
        # last-owner ``pre_delete`` backstop — the backstop is what fails a
        # data migration that would delete an organization's last owner.
        #
        # Late import: checks.py reads models through tenancy, so it must load
        # after the app registry is ready.  Importing the module also
        # registers the checks that stay off the eager runner as
        # ``quickscale_orgs`` system checks: the four warning-only checks
        # (tenant isolation, model classification, personal-data
        # declarations, and tenant-reference equality), the purge-history
        # check, and the error-level SaaS staff-implies-superuser check.  They
        # are not passed to the eager runner because they read live database or
        # catalog state and none of them may block startup before the database
        # is ready.
        from quickscale_modules_orgs.checks import (
            check_provider_id_conformance,
            check_removal_obligation_discharge,
            check_rls_role,
            check_tenant_manager_inheritance,
        )

        # Rule 3 first: the declared mode is validated (presence, choices)
        # and any retired setting name the manifest declares is refused
        # before the BYPASSRLS/SUPERUSER role guard reads it.
        register_module_settings_check(self, "orgs")
        register_module_checks(
            self,
            [
                check_rls_role,
                check_tenant_manager_inheritance,
                check_provider_id_conformance,
                check_removal_obligation_discharge,
            ],
        )

        # Declare the database purge-history table to the DR engine, so every
        # dump excludes it and a restore of an older recovery point cannot
        # overwrite the live history.  The same registration carries orgs' own
        # reader, re-applier and replay-pending marker hooks, so an in-place
        # restore replays the recorded purges after pg_restore and leaves an
        # interrupted replay detectable without the core naming this module's
        # table or its purge command.
        from quickscale_core.runtime import (
            register_dump_excluded_table,
            register_purge_history_table,
            register_recorded_purge_table,
        )
        from quickscale_modules_orgs._purge_history import (
            clear_organization_purge_replay_pending,
            mark_organization_purge_replay_pending,
            prepare_organization_purge_history_restore,
            read_organization_purge_history,
            reapply_organization_purges,
        )
        from quickscale_modules_orgs._restore_lease import (
            clear_organization_replay_on_lease,
            mark_organization_replay_on_lease,
        )
        from quickscale_modules_orgs._restore_reconciliation import (
            begin_restore_attempt,
            complete_restore_attempt,
            finish_restore_attempt,
        )
        from quickscale_modules_orgs.models import (
            OrganizationPurgeHistory,
            OrganizationRestoreAttempt,
            OrganizationTombstone,
        )

        register_purge_history_table(
            OrganizationPurgeHistory._meta.db_table,
            read=read_organization_purge_history,
            reapply=reapply_organization_purges,
            prepare_restore=prepare_organization_purge_history_restore,
            mark_replay_pending=mark_organization_purge_replay_pending,
            clear_replay_pending=clear_organization_purge_replay_pending,
            begin_restore_attempt=begin_restore_attempt,
            finish_restore_attempt=finish_restore_attempt,
            complete_restore_attempt=complete_restore_attempt,
            clear_on_lease=clear_organization_replay_on_lease,
            mark_on_lease=mark_organization_replay_on_lease,
        )
        register_recorded_purge_table(OrganizationTombstone._meta.db_table)
        # The attempt table is additive evidence, not purge authority: exclude
        # it from every dump so a restore never replaces the chain it is
        # reconciling, without requiring purge read/reapply hooks.
        register_dump_excluded_table(OrganizationRestoreAttempt._meta.db_table)

        # ---- GUC priming execute wrapper ------------------
        # Install on any connections already created (defensive — at
        # ready() time the connection pool is typically empty) and
        # connect the signal for all future connections.
        from django.db import connections
        from quickscale_modules_orgs.current_org import install_priming_wrapper

        for conn in connections.all():
            install_priming_wrapper(conn)
        connection_created.connect(_install_priming_on_connection)

        # ---- pre_delete receiver backstop for last-owner invariant -
        # Import receivers.py so its @receiver backstop connects, so that
        # cascade-driven membership deletions (e.g. user.delete()) also
        # enforce the last-owner invariant.
        #
        # connected without a sender so the receiver also fires for
        # the historical model class a data migration deletes through
        # (``apps.get_model()`` returns a different class); the receiver
        # filters on the model's app label and name.  A sender-free receiver
        # makes Django's fast-delete path unavailable for every model while
        # connected — accepted: the invariant must cover every deletion
        # path, and the cost is bounded to queryset deletes materialising
        # one model's rows at a time on operator paths (organization purge,
        # account deletion), which are not hot paths.
        import quickscale_modules_orgs.receivers  # noqa: F401
