# QuickScale Organizations Module

Foundational multi-tenant data model for organization records, memberships, invitations, and
shared tenant ownership, giving later phases a stable base for Solo/SaaS runtime modes,
PostgreSQL row-level security, and org-scoped billing.

## Overview

- **Models**: `Organization`, `OrganizationMembership`, `OrganizationInvitation`,
  `OrganizationTombstone`, `OrganizationPurgeHistory`, and the abstract `TenantModel` base that
  every organization-scoped model inherits.
- **Runtime modes**: `solo` (single-tenant; each user gets a personal organization
  automatically) and `saas` (explicit organizations with a selected active organization).
- **Tenant scoping**: `TenantManager` filters by the current organization and fails closed when
  no organization context is set; `all_objects` is the operator super-scope.
- **URL surfaces**: a flat, prefix-less URLconf with organization pages, debug VIEW-AS routes,
  and a DRF JSON organization/membership API that answers the shared
  `{"error": {"code", "message", "fields"}}` error shape.
- **Removal machinery**: organization purge and account deletion discharge declared removal
  obligations through one shared coordinator.
- `orgs` requires `auth`; QuickScale does not support a standalone orgs install.

## Configuration

The module declares the option below in `module.yml`; `quickscale plan` and `quickscale apply`
write it to the generated settings, and `quickscale.yml` carries the desired value.

| Option | Type | Default | Django setting | Description |
|--------|------|---------|----------------|-------------|
| `enabled` | boolean | `true` | `QS_ORGS_ENABLED` | Mount the module's organization pages and API. Off keeps the app, its data, the tenant middleware, and the admin installed but mounts none of its organization URLs in either mode; an installed module that lists `orgs` in `required_modules` (auth, billing, blog, crm, listings, social) makes `apply` refuse the switch. |
| `mode` | string | `solo` | `QS_ORGS_MODE` | Organization runtime mode: `solo` or `saas`. |
| `invite_rate_limit` | string | `20/day` | `QS_ORGS_INVITE_RATE_LIMIT` | Throttle rate for organization invitation sends, per sender and per organization, through the `quickscale_orgs_invite` and `quickscale_orgs_invite_organization` DRF scopes. Format: `<count>/<period>`. |
| `pending_invitation_limit` | integer | `50` | `QS_ORGS_PENDING_INVITATION_LIMIT` | Maximum active pending invitations one organization may hold; further invitations are refused until older ones are revoked or expire. |
| `organizations_per_page` | integer | `50` | `QS_ORGS_ORGANIZATIONS_PER_PAGE` | Number of organizations per page in the organization list API. |

Both invite paths (the HTML members surface and the JSON API) are throttled through two scopes
fed by `invite_rate_limit`: the sender bucket does not reset on revoke and re-invite and spans
every organization, and the organization bucket aggregates every sender of one organization, so
neither adding admins nor creating organizations multiplies the budget. Both buckets are charged
only after the invitation passes its role and eligibility checks and only when both allow, so an
attempt refused by the role gate, validation, the pending cap, the duplicate guard, or either
throttle spends neither budget; a throttle refusal rolls the invitation back, so no invitation
and no email result. The per-organization pending cap is enforced under the organization row
lock, and the invitation email's sender-chosen text (organization and inviter names) is bounded
by its stored fields and rendered escaped. A notification failure after the invitation commits — a
refused send or a provider dispatch failure persisted on the notification message — is
best-effort: the invitation stays, the failure is logged, the JSON response reports
`"notification_status": "failed"`, and the HTML members page warns the inviter; any other sender
error stays visible.

In `solo` mode the module creates and serves each user's personal organization; the
organization API and the leaf organization pages answer `404`. In `saas` mode organizations are
explicit, the middleware resolves the active organization from the session, and the API and
organization pages are served. The module's manifest mounts it at `orgs/`: in solo mode before the
project's home route, in saas mode after it.

## Public surface

### Models and managers

- `Organization`, `OrganizationMembership`, `OrganizationInvitation`,
  `OrganizationTombstone`, and `OrganizationPurgeHistory`.
- `TenantModel`, the abstract base that owns the `organization` foreign key, the
  `objects` / `all_objects` `TenantManager` pair, and `base_manager_name`.
- `TenantManager` fails closed (`none()`) when no organization is in context;
  `OrganizationManager` provides the System-organization helpers.

### Permissions

`permissions.py` publishes the role guards and the request-organization resolver used by
org-scoped views and APIs:

- `user_has_org_role(user, organization, min_role)`.
- `is_platform_operator(user)`, the one platform-operator check: an authenticated superuser, the
  account class allowed to act across organizations. Every module calls it instead of reading
  `is_superuser` (rule 44).
- `require_org_role(min_role)`, an HTML page gate for function views: it returns an empty `403`
  response directly (the project's error page handler is not invoked), so a JSON endpoint uses
  `HasOrgRole` instead.
- `OrgRoleMixin`, a class-based-view mixin with a configurable `min_org_role`.
- `HasOrgRole(min_role)`, the DRF permission class for JSON endpoints; it resolves the request's
  organization the same way and delegates to `user_has_org_role`, refusing a request with no
  organization context. A platform operator passes as the operator path
  (`is_platform_operator`), matching `user_has_org_role`.
- `resolve_request_org(request, route_kwargs)`, which returns the request's organization from
  the active context or the routed `org_slug`.

Per-action minimums: organization reads (the organization API detail, the dashboard, and the document
selection route) require the `viewer` role; member, settings, and invitation management require the
`admin` role.

### Tenancy helpers

`tenancy.py` publishes the migration and runtime helpers tenant modules use:
`tenant_org_fk()`, `apply_force_rls()`, `revert_force_rls()`, `refresh_force_rls_policies()`,
`get_tenant_models()`, and `get_tenant_m2m_through_models()`. The module also installs the
always-on RLS boot guard through its `checks.py`; a tenant-to-tenant ManyToMany through table is
derived from its endpoints rather than a hand exclusion, and `tenant_m2m_through_gaps()` is the
reviewed-deferral filter behind the tenant-table conformance gate. The shipped-module parity
registry `TENANT_TABLE_REGISTRY` is test-owned (Module Conventions rule 34).

### Current organization

`current_org.py` publishes the execution-context surface:

- `org_scope()` and the `operator_access(user=…, reason=…)` context manager, which verifies the
  platform operator itself and refuses — with an audit log line — a user for whom
  `is_platform_operator` is false, before the elevation.
- `operator_access_for_command(command=…, reason=…)`, the command-only variant that records the
  command and its reason in the audit log; it is importable only from `management/commands/`
  (rule 44).
- `get_current_org()` / `get_current_org_id()` / `set_current_org_id()`.
- `get_client_ip()` and `ClientIPThrottleMixin`, used by module throttles.

### Other public surfaces

- `sanitization.py` publishes `sanitize_href()` and `sanitize_rendered_html()`; blog and
  listings render user-authored links through them.
- `public_context.py` publishes `PublicSystemOrgReadMixin` for public reads that resolve the
  System organization, and `PublicReadPresentationMixin` for a public page that reads no
  tenant-scoped row.
- `views.py` publishes `OrgApiBaseView`, the sanctioned organization-role JSON API base: a DRF
  `APIView` with session authentication (CSRF enforced), `min_org_role` access gating, and
  JSON-only parsing and rendering through the composed `REST_FRAMEWORK` defaults, so every org
  API error answers the one QuickScale shape and anonymous callers keep their `401` challenge.
  Bodyless actions (member removal and invitation revoke) accept an absent body and validate any
  supplied body through that same policy before they mutate.
- `signals.py` sends `organization_created` when an organization is created.
- `middleware.py` installs `TenantMiddleware`, which resolves `request.org` per request,
  redirects users without an active organization in saas mode, and skips the org-management
  paths.
- Template tags: `{% load quickscale_orgs_debug %}` exposes the superuser-only
  `debug_as_active` tag for VIEW-AS sessions.
- Admin: `OrganizationAdmin` (with its VIEW-AS entry points), `OrganizationMembershipAdmin`,
  and `OrganizationInvitationAdmin`, plus the reusable `TenantModelAdmin` base other modules
  register their tenant models on and the shared org-aware admin surface
  (`OrgAwareAdminMixin`, `make_same_org_validated_form`) blog and CRM use for
  organization-required-on-add, read-only-on-change, and same-org related validation.
- `removal.py` publishes the removal contract: `RemovalAction`, `RemovalBoundary`,
  `RemovalCoordinator`, `OrganizationRemovalObligation`, and `ExternalProviderField`, with the
  declaration helpers each owning app uses.
- `apps.py` declares orgs' own capabilities (Module Conventions rule 4): the organization-aware
  post-login and post-signup redirect hooks auth's allauth adapter collects, the
  `quickscale_orgs:cache-state` obligation executor, which clears the organization-scoped cache
  keys installed modules declare through `organization_cache_keys`, and the
  `operator_read_scope_providers` provider a management command enters through
  `command_operator_read_scope` when it must read every tenant's rows; a switched-off module
  refuses the scope.
- `services.py` is the module's public service surface (Module Conventions rules 4 and 23): it
  owns the organization, membership, invitation, and settings rules and writes behind the HTML
  pages and the JSON API, including the invitation acceptance transaction and its post-commit
  email. The views and forms validate input and render or serialize its results.

### Services

`services.py` publishes the operations behind the pages and API: `create_organization`,
`user_organizations`, `organization_members`, `pending_invitations`, `change_member_role`,
`remove_member`, `create_invitation`, `revoke_invitation`, `accept_invitation`, and
`update_organization_settings`, plus the permission helpers `acting_membership`,
`is_owner_like`, and `can_manage_member`. A service that cannot do what it was asked raises the
module's `OrgsError` surface.

## URLs

The module's mount (`orgs/`) lives only in the manifest's `url_includes` wiring projection, and
every route name is snake_case under the `quickscale_orgs` namespace. The `api` and `new` slugs
are reserved for the module's URL space: creating or renaming an organization to either is
refused.

| Route name | Path | Purpose |
|------------|------|---------|
| `quickscale_orgs:index` | `orgs/` | Organization list (saas only) |
| `quickscale_orgs:new` | `orgs/new/` | Create an organization (saas only) |
| `quickscale_orgs:invitation_accept` | `orgs/invitations/<uuid:token>/accept/` | Accept an invitation |
| `quickscale_orgs:detail` | `orgs/<slug>/` | Organization dashboard (saas only) |
| `quickscale_orgs:select` | `orgs/<slug>/select/` | Record the session's active organization and redirect (saas only) |
| `quickscale_orgs:members` | `orgs/<slug>/members/` | Member list (saas only) |
| `quickscale_orgs:members_invite` | `orgs/<slug>/members/invite/` | Invite a member (saas only) |
| `quickscale_orgs:members_invitation_revoke` | `orgs/<slug>/members/invitations/<uuid>/revoke/` | Revoke an invitation (saas only) |
| `quickscale_orgs:settings` | `orgs/<slug>/settings/` | Organization settings (saas only) |
| `quickscale_orgs:debug_view_as` | `orgs/<slug>/debug/view-as/` | Superuser VIEW-AS entry |
| `quickscale_orgs:debug_exit` | `orgs/<slug>/debug/exit/` | Exit VIEW-AS |
| `quickscale_orgs:debug_exit_root` | `orgs/debug/exit/` | Exit VIEW-AS from the root |
| `quickscale_orgs:api_list_create` | `orgs/api/` | Paged organization list/create API (saas only) |
| `quickscale_orgs:api_detail` | `orgs/api/<slug>/` | Organization detail API (saas only) |
| `quickscale_orgs:api_members` | `orgs/api/<slug>/members/` | Member list API (saas only) |
| `quickscale_orgs:api_members_invite` | `orgs/api/<slug>/members/invite/` | Invite API (saas only) |
| `quickscale_orgs:api_members_role` | `orgs/api/<slug>/members/<int>/role/` | Change a member role (saas only) |
| `quickscale_orgs:api_members_remove` | `orgs/api/<slug>/members/<int>/remove/` | Remove a member (saas only) |
| `quickscale_orgs:api_members_invitation_revoke` | `orgs/api/<slug>/members/invitations/<uuid>/revoke/` | Revoke an invitation (saas only) |
| `quickscale_orgs:api_settings` | `orgs/api/<slug>/settings/` | Organization settings API (saas only) |

## Management commands

- `quickscale_orgs_create_site_org` — create the site's organization once from `<slug> <name>`
  for a deploy step. A rerun with the same arguments is a no-op; the command fails when the
  slug already exists under a different name or is reserved (`api`, `new`, `__system__`), and it
  runs under the restricted runtime role.
- `quickscale_orgs_purge_organization` — purge an organization and all owned rows across all
  modules. Use `--organization-id <uuid>` for destructive execution and `--slug <slug>` for a
  non-destructive preflight; a destructive run also requires `--confirm <slug or uuid>` matching
  the organization's slug or UUID, and `--force` overrides the reserved-organization guard
  (`__system__` and personal organizations). Destructive execution and `--dry-run` are refused
  while a current Stripe-backed subscription, a pending subscription checkout, or a
  preparing/open one-time purchase checkout exists.
- `quickscale_orgs_import_journal_history` — import the terminal purges a legacy file purge journal
  records into `OrganizationPurgeHistory` so a project can retire the journal. Pass
  `--directory <journal path>` to name the journal explicitly. The journal is read-only; a missing
  or unreadable journal, a pending intent with no terminal intent recorded after it, or another
  lifecycle operation running refuses with no rows written, a rerun adds nothing, and `--dry-run`
  reports the counts without writing.
- `quickscale_orgs_reconcile_restore` — inspect an interrupted restore's replay marker without
  writing state. It reports the marker, the recorded restore-attempt chain and outcomes, the
  target-database commit probe, the recorded purge history and the live-organization (E006)
  invariant. `--clear --attempt-id <uuid>` takes the shared lifecycle lease, rechecks the latest
  attempt and every earlier attempt in the chain, and clears the marker and probes only when the
  latest attempt is a proved rollback, every earlier attempt is resolved (`rolled_back`,
  `completed`, `not_started` or `superseded`) and the latest probe survives. An ambiguous or
  committed attempt, an unconfirmed or unreadable probe, a stale attempt, lease contention, a live
  purged organization or an unreconciled cross-database history refuses and preserves every purge
  record.
- `quickscale_orgs_promote_to_saas` — normalize every personal organization to a valid unique
  slug and print the required `QS_ORGS_MODE` SaaS setting change. `--dry-run` reports
  the slug changes without saving them.
- `quickscale_orgs_check_tenant_isolation` — discover tenant models by `TenantModel`
  inheritance across all installed apps and verify each has `organization_id` plus conformant
  FORCE RLS policies. `--postgres-only` skips the PostgreSQL-specific checks on non-PostgreSQL
  connections (the classification check still runs), and `--json` emits the structured report
  for automation.

## Operations

### Organization purge

`quickscale_orgs_purge_organization` refuses both destructive execution and `--dry-run` while
the organization has a current Stripe-backed subscription, a pending subscription checkout, or
a preparing/open one-time purchase checkout. Before opening the purge transaction it asks
billing to reconcile hosted checkouts with Stripe: a provider-confirmed expired session
becomes purgeable, a completed or open session remains blocked, and a reservation whose
creation outcome is unknown is looked up at Stripe by its stored reference and resolved — a
live session stays blocked, while an expired or absent one clears. A customer-search miss
inside Stripe's Search indexing lag, or while a customer-resolution attempt has no recorded
outcome, is not read as absence: a completed attempt's miss clears once the lag elapses, while
an attempt with no recorded outcome keeps blocking until a resolution completes. Dry-run
inspects provider
state without persisting it; destructive execution persists reconciliation before purge.
`quickscale_billing_reconcile_checkouts` runs the same reconciliation for rows accumulated
before the upgrade. Billing provider operations and purge share an organization-keyed
PostgreSQL advisory mutex; local billing writes separately lock the organization row, and
Stripe calls remain outside database transactions.

The command derives its tenant-row coverage and child-before-parent deletion order from
installed tenant-model and foreign-key metadata, with explicit overrides available for
relationships metadata cannot express. Each app declares the removal obligations it owns on its
own `AppConfig` — billing's provider state, orgs' tenant-row, social-cache, and tombstone
obligations — and both purge and account deletion discharge the discovered set through one
shared coordinator that fails closed when a boundary finishes without discharging a declared
obligation. A declared provider field refuses the purge while it carries a value unless the
declaring module marks that field boundary-guarded and decides liveness itself; an app-owned
stage (cache invalidation, provider reconciliation) runs the declaring app's own hook, and a
declaration without its executor hook fails the orgs system check. Account deletion reconciles
billing outside its database transaction and records the data-removal obligations deliberately
skipped when organization data is retained.

The purge also writes its history in the database. The same transaction that deletes the
organization's rows writes an `OrganizationPurgeHistory` row with the organization UUID, the purge
ID and the purge completion time; its table is excluded from every database dump, so a restore of
an older recovery point does not overwrite the live history. A failed history write rolls back the
deletion. A destructive purge must be a top-level transaction; the command refuses a caller-owned
outer transaction or disabled autocommit before any provider or destructive work. A tombstone heal
writes a missing history row for an older tombstone and keeps the original purge completion. The
retired file journal is never written; existing `.quickscale/backups/purge-records/` entries remain
readable as legacy terminal history. Media sync refuses a purge whose file-effects completion is
missing or later than the capture.

`quickscale_orgs_import_journal_history` moves a legacy journal's terminal purges into the database
history without changing the journal file, so a project can retire the journal after the import
records its history. Pass `--directory <journal path>` to name the journal explicitly. The command
takes the shared purge/restore/media-sync lease and refuses a missing or unreadable journal, a
pending intent with no terminal intent recorded after it, or another lifecycle operation running;
it writes no rows on a refusal, and a rerun adds nothing.

A database restore writes a restore-level replay-pending row into the preserved purge history
(plus a flag on every known row) immediately before `pg_restore`, even when no purge row is known,
and clears it only after every recorded purge is re-applied. If the restore stops in between — a
process death, a failed forward migration or an unreachable source on the re-read — the mark stays
set even when a fallback replay applied the purges already known, and the orgs system check reports
`quickscale_orgs.E005` from `manage.py check` and the pre-deploy `migrate` runs, blocking the deploy
until a resolved retry or the reconciliation command clears it. The same check reports `quickscale_orgs.E006` when a live organization
still has a completed purge-history row.

The restore also records additive per-attempt evidence and a target-database commit probe: a
migration-recorder row that the archive's `pg_restore --clean --single-transaction` replaces only
when it commits. A surviving probe proves an attempt did not commit, provided the archive's table
of contents carries the exact schema-qualified migration-recorder definition; otherwise the report
marks the probe unsupported and the marker stays; an unsupported probe blocks `--clear`, not
necessarily a full retry, so the report's next-step guidance decides whether to retry or escalate. The restore records the attempt as `rolled_back` only when the probe write completed
and the runner failure was handled; each retry is a separate attempt. A fully successful retry
under the lifecycle lease supersedes every earlier attempt that finished as `committed` or `unknown`
and started before it: it records those rows `superseded` by the completing attempt before clearing
the marker. An unfinished `started`/`preparing` attempt, a late-skewed attempt, a lost lease or a
competing restore keeps the earlier evidence and the marker; an unresolved copy keeps the
marker and deployment blocked until source identity is bound, so escalate it.
`quickscale_orgs_reconcile_restore` reports the marker and the attempt chain without writing state.
Its explicit `--clear --attempt-id` action takes the lifecycle lease and clears only when the latest
attempt is a terminal `rolled_back`, its probe survives, every earlier attempt in the chain is
resolved (`rolled_back`, `completed`, `not_started` or `superseded`), the recorded history is
unchanged and no live organization still has a purge row; an ambiguous or committed attempt, an
unconfirmed or unreadable probe, a stale attempt, a live purged organization or an unreconciled
cross-database history keeps the marker and every purge record. The
[Railway operations runbook](../../docs/deployment/railway-operations.md#interrupted-or-failed-restore)
records the failed-restore outcomes and the operator action.

### Tenant isolation

Run `quickscale_orgs_check_tenant_isolation` in CI or before a release: it fails when a tenant
model lacks `organization_id` or its FORCE RLS policies deviate from the tenant-write and
operator-read contract. The orgs RLS boot guard refuses a superuser or BYPASSRLS database
connection except for the guarded one-shot `migrate` command; serve under a restricted role
(NOSUPERUSER, NOBYPASSRLS).

### Mode changes

Promote a solo project to saas with `quickscale_orgs_promote_to_saas`, then set
`QS_ORGS_MODE` to `saas` as the command's output directs. Purging an organization is the
supported removal path; organization data cannot be silently dropped.

## Extending

### What QuickScale owns

The module package under `modules/orgs/` — models, migrations, managers, permissions, tenancy
helpers, current-organization context, removal machinery, admin, middleware, views, and
commands — its manifest options, and the managed wiring `quickscale apply` writes
(`<package>/settings/modules.py`, `<package>/urls_modules.py`).

### What the project owns

Organization, membership, and invitation data; `quickscale.yml` values for the options above; its
own tenant models and their migrations, views, serializers, admin registration, and templates;
and every project-owned app.

### Update-safe customizations

Change option values and override project templates or views. The tenant base, permissions,
current-org context, and removal helpers are imported from `quickscale_modules_orgs`; settings
and project code never copy them. Template overrides survive updates because QuickScale never
rewrites them.

### Structured extension points

A project-owned tenant model subclasses `TenantModel` (directly or through a module abstract
base), ships its own FORCE RLS migration through `apply_force_rls`, and classifies every
non-relational `*_id` field in `provider_id_classification` (`provider-backed` or
`not-provider-backed`). An app that owns organization-scoped data declares its removal
obligations on its `AppConfig`, and a module that owns organization-scoped cache state declares
its keys through `organization_cache_keys`, so purge and account deletion discharge them
without orgs naming the app. See
[module-extension.md](../../docs/technical/module-extension.md#project-owned-tenant-models).
The manifest's `settings` options configure the module, project overrides under
`templates/quickscale_orgs/` are the presentation surface, and `signals.organization_created` is
the documented signal.

### Upgrade expectations

Tier 1 permissions, context, and settings survive normal module updates; Tier 2 `TenantModel`
subclassing survives minor updates while this documented contract holds. The bodyless JSON
validation change is recorded as a new manual contract step; `quickscale update` records it after
the embedded module carries `validate_optional_json_payload`. Never edit
`modules/orgs/`: `quickscale update` refuses a local edit unless `--allow-local-changes`, and
managed wiring is regenerated.
