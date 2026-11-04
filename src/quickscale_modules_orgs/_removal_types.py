"""Vocabulary and declaration records for organization-removal obligations.

``removal.py`` re-exports these names (Module Conventions rule 28); the
declaration aggregation and validation lives in ``_removal_declarations`` and
the provider-ID conformance walks in ``_removal_provider_ids``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum


class RemovalBoundary(Enum):
    """The two shipped boundaries that discharge org-related obligations."""

    PURGE = "purge"
    ANONYMIZE = "anonymize"


class RemovalAction(Enum):
    """How one boundary discharges an organization-removal obligation."""

    REFUSE = "refuse"
    RECONCILE = "reconcile"
    DELETE = "delete"
    DELETE_FILE = "delete-file"
    INVALIDATE = "invalidate"
    RECORD = "record"
    ANONYMIZE = "anonymize"
    SKIP = "skip"


@dataclass(frozen=True)
class ExternalProviderField:
    """One provider identifier covered by an obligation."""

    model_label: str
    field_name: str
    structured_keys: tuple[str, ...] = ()
    #: True when the declaring app's own boundary guard decides whether this
    #: field's state blocks removal; the obligation names those executor hooks
    #: in its ``boundary_guarded_hooks`` declaration.  False (the default)
    #: means the shared boundary guard refuses while the field carries a
    #: value, so the declaration is enforced without bespoke code.
    boundary_guarded: bool = False


@dataclass(frozen=True)
class BoundaryGuardedHooks:
    """AppConfig hooks an obligation's boundary-guarded fields declare.

    A declaration whose provider fields carry ``boundary_guarded=True`` names
    the executor hooks on the declaring app's ``AppConfig``, so the boundary
    runs the declaring module's own provider-state code:

    * ``guard`` (required): called inside the removal transaction with the
      organization and any provider-confirmed expired checkout id; returns an
      empty string when removal may proceed, else the refusal message.
    * ``reconcile``: called before the removal transaction; returns a
      provider-confirmed expired checkout id, or an empty string.
    * ``mutation_lock``: called to obtain the context manager the boundary
      holds across reconciliation and removal.
    """

    guard: str
    reconcile: str = ""
    mutation_lock: str = ""


@dataclass(frozen=True)
class OrganizationRemovalObligation:
    """One cross-domain responsibility at each removal boundary."""

    name: str
    purge_action: RemovalAction
    anonymize_action: RemovalAction
    anonymize_skip_reason: str = ""
    external_provider_fields: tuple[ExternalProviderField, ...] = ()
    boundary_guarded_hooks: BoundaryGuardedHooks | None = None
    #: The declaring app's executor for an app-owned purge stage whose work
    #: needs the app's own vocabulary (``DELETE_FILE`` today).  The callable
    #: travels inside the collected ``removal_obligations`` capability, so the
    #: purge runs exactly the executor the declaring app published instead of
    #: reading a hook attribute off every app config (rule 4).
    purge_executor: Callable[[object], None] | None = None

    def action_for(self, boundary: RemovalBoundary) -> RemovalAction:
        """Return the action declared for *boundary*."""
        if boundary is RemovalBoundary.PURGE:
            return self.purge_action
        return self.anonymize_action


#: orgs' own removal-obligation names.  Every declaring module defines its
#: own name under the `quickscale_<module>:<purpose>` stem (Module Conventions
#: rule 2/33), so orgs names no other module's vocabulary.
OWNED_TENANT_ROWS = "quickscale_orgs:tenant-rows"
OWNED_PERSONAL_DATA = "quickscale_orgs:personal-data"
CACHE_STATE = "quickscale_orgs:cache-state"
PURGE_TOMBSTONE = "quickscale_orgs:purge-tombstone"

#: Model-level ``provider_id_classification`` values. A model classifies
#: each of its non-relational ``*_id`` fields with one of these so a project-owned
#: app can declare its provider obligations without editing vendored orgs source.
PROVIDER_BACKED = "provider-backed"
NOT_PROVIDER_BACKED = "not-provider-backed"

_PROVIDER_ID_CLASSIFICATIONS: frozenset[str] = frozenset(
    {PROVIDER_BACKED, NOT_PROVIDER_BACKED}
)


#: AppConfig attribute through which an app declares its own removal
#: obligations: either a tuple, or a method returning a tuple, of
#: :class:`OrganizationRemovalObligation` entries.
REMOVAL_OBLIGATIONS_ATTRIBUTE: str = "removal_obligations"

#: Label of the organization row itself.  It carries provider state but no
#: ``organization_id``, so a declared refusal field on it is inspected on the
#: organization row instead of through an organization filter.
ORGANIZATION_MODEL_LABEL: str = "quickscale_orgs.organization"

#: The actions each removal boundary discharges through the shared coordinator.
#: ``SKIP`` is deliberately absent: a skipped obligation is recorded, never
#: executed.  ``check_removal_obligation_discharge`` (E002) fails when a
#: discovered obligation declares an action its boundary has no route for,
#: because only a boundary that bypasses the coordinator could satisfy it.
COORDINATOR_DISCHARGE_ACTIONS: dict[RemovalBoundary, frozenset[RemovalAction]] = {
    RemovalBoundary.PURGE: frozenset(
        {
            RemovalAction.REFUSE,
            RemovalAction.DELETE,
            RemovalAction.DELETE_FILE,
            RemovalAction.INVALIDATE,
            RemovalAction.RECORD,
        }
    ),
    RemovalBoundary.ANONYMIZE: frozenset(
        {RemovalAction.RECONCILE, RemovalAction.ANONYMIZE}
    ),
}

#: ``AppConfig`` hook each app-owned stage needs on the declaring app.  The
#: boundary calls the hook, so the declaring app owns the executor: a stage
#: whose hook is missing has nothing to run and the declaration is rejected.
#: ``REFUSE``, ``DELETE``, and ``RECORD`` are boundary-owned stages over
#: app-agnostic state (declared provider fields, tenant rows, the tombstone),
#: so they need no hook.  ``DELETE_FILE`` carries its executor on the
#: obligation's ``purge_executor`` field instead, because it deletes the
#: declaring module's owner-scoped objects and names exactly the prefix it
#: owns.
STAGE_EXECUTOR_HOOKS: dict[RemovalAction, str] = {
    RemovalAction.INVALIDATE: "invalidate_organization_cache",
    RemovalAction.RECONCILE: "reconcile_account_deletion_provider_state",
    RemovalAction.ANONYMIZE: "anonymize_account",
}

#: AppConfig attribute through which an app declares the removal boundary
#: implementations it ships: a mapping of :class:`RemovalBoundary` to
#: ``(shipping app name, implementation module path, entry function)``.
REMOVAL_BOUNDARY_IMPLEMENTATIONS_ATTRIBUTE: str = "removal_boundary_implementations"

#: AppConfig attribute through which a module declares the display prefix its
#: models take in removal summaries (for example ``"CRM"``).  A module that
#: declares none keeps Django's capitalized plural.
REMOVAL_LABEL_PREFIX_ATTRIBUTE: str = "removal_label_prefix"
