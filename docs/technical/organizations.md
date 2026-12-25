# QuickScale Organizations Module: Design Document

> **Related docs**: [Roadmap](roadmap.md) | [Decisions](decisions.md) | [Railway Deployment](../deployment/railway.md)

## Purpose and Scope

The organizations module enables a QuickScale-generated app to be sold as a SaaS product to multiple paying clients. Each client is an **organization** — an isolated workspace with its own data, its own member roster, and its own role-based access control. The operator deploys a single Railway project, clients self-serve signup, subscribe, and invite their colleagues. This is the SaaS-parity milestone that completes the auth → billing → organizations foundation.

QuickScale supports two deployment modes — **Solo** and **SaaS** — resolved at runtime via a single settings flag. Both modes use the same schema and codebase. Solo mode is a constrained configuration of the organization system, not a separate architecture.

**Shipped surface**: org models and admin, Solo/SaaS runtime branching, request-scoped org resolution, RBAC guards, self-service org creation, the org dashboard, member management, org settings, invitations (send/revoke, and a slugless accept flow that redeems only on a matching normalized email), the org-billing bridge (`quickscale_orgs_promote_to_saas`, ORM-backed plan feature gating) and fresh `showcase_react` org pages. **22 enrolled tenant models** (CRM 7, Forms 4, Billing 4, Blog 4, Listings 1, Social 2) inherit `TenantModel`, carry a direct `organization_id` and the `TenantManager` pair, and ship the two-policy FORCE-RLS pair from `apply_force_rls()`; org and billing control-plane models (`Plan`, `WebhookEvent`, `BillingCustomer`), `AuthorProfile`, auth `User`, and backups/notifications operational models stay outside the tenant-table contract by design. Tenant classification is marker-derived; project-owned tenant models join by inheriting `TenantModel` and installing the same policy pair from their initial migration.

---

## Deployment Mode: Solo vs SaaS-Organizations

### Overview

QuickScale supports two first-class deployment modes, switchable at runtime without code regeneration:

| Aspect | Solo mode | SaaS-Organizations mode |
|---|---|---|
| Target use case | Personal tools, internal apps, indie developers | Multi-tenant SaaS sold to paying clients |
| Organizations per user | 1 (personal org, auto-created) | 1 |
| Org management UI | Hidden | Full (create, invite, settings, billing) |
| Org switcher | Not shown | Not shown (VIEW-AS only for superusers) |
| Invitations | Disabled | Enabled |
| URL structure | Flat module routes such as `/blog/`, `/crm/dashboard/`, `/listings/` and public `/forms/<slug>/` (no tenant slug in content routes) | Org-management pages under `/orgs/...`; content routes stay flat and resolve the session's active organization, and public form pages resolve the System organization |
| Billing scope | Per-org (the personal org is the billing owner) | Per-org (team billing contact) |
| Isolation today | `request.org` + ContextVar + FORCE-RLS on the enrolled tenant-table surface | `request.org` + ContextVar + FORCE-RLS on the enrolled tenant-table surface |
| PostgreSQL RLS | Active on all 22 enrolled tenant models; reviewed exclusions stay outside the tenant-table contract | Active on all 22 enrolled tenant models; reviewed exclusions stay outside the tenant-table contract |

### Why Runtime Instead of Generation Time

The natural comparison is SaaS Pegasus, which resolves solo vs SaaS at **generation time** — it generates different code depending on your choice, producing a clean output with no dead code. QuickScale could do the same.

However, runtime resolution is preferable for QuickScale because:

1. **Start solo, scale to SaaS**: The most common trajectory is a developer who starts with a personal tool, gains traction, and wants to offer it as a multi-tenant SaaS. With generation-time resolution, that requires regenerating the project and migrating data. With runtime resolution, it is a one-line settings change plus a management command.
2. **One schema, one codebase**: The organizations foundation keeps a single org abstraction, request context, and runtime branching model across Solo and SaaS. The shipped tenant-table surface already uses direct `organization_id` columns plus FORCE-RLS; reviewed exclusions stay out of that contract intentionally.
3. **Solo mode is a subset of SaaS mode**: Solo mode disables multi-org management — it does not require a different data model. An organization still exists; it just has one member and is never surfaced as a concept in the UI.

**The current tradeoff**: Solo mode already carries the same runtime org concepts as SaaS mode. That shared model is now fully hardened for the shipped enrolled tenant tables; the remaining distinction is contract scope, not a separate solo-only architecture.

### Runtime Switch

```python
# settings.py
QS_ORGS_MODE = "solo"  # or 'saas'
```

`TenantMiddleware` reads this setting and changes two behaviours:

- **URL resolution**: In solo mode, middleware auto-resolves the org from the user's personal org. In SaaS mode, the org is resolved from the **session** (`ACTIVE_ORG_SESSION_KEY`), set at signup/org-creation and stable for the session lifetime. The org-management pages live under `/orgs/...`; the shipped module content routes are flat and rely on `request.org` / the current-org ContextVar rather than URL kwargs.
- **Guard behaviour**: In solo mode, the post-signup guard auto-creates a personal org silently. In SaaS mode, it redirects the user to `/orgs/new/` to name their organization.

The orgs module now ships a single URL module mounted at `orgs/`. The deployment mode changes request behavior and the mount's placement (solo: before the project's home route; saas: after it), not which Django URL module is imported:

```python
urlpatterns += [path("orgs/", include("quickscale_modules_orgs.urls"))]
```

The same org views serve both modes. Org-management pages keep `org_slug` where needed (`/orgs/<slug>/...`), while tenant content routes do not use org-scoped URL kwargs. The active org is resolved from middleware-established context.

### Upgrade Path: Solo → SaaS

```bash
# 1. Change setting
QS_ORGS_MODE = 'saas'

# 2. Run once after deploy
python manage.py quickscale_orgs_promote_to_saas
```

`quickscale_orgs_promote_to_saas` ships as part of the org/billing bridge. It keeps existing personal organizations, fills blank personal-org slugs from the owner username, suffixes collisions deterministically, and prints the required `QS_ORGS_MODE = 'saas'` settings change instead of mutating settings files directly.

---

## Ownership Levels

The system has two distinct ownership tiers that must not be confused.

### Level 1: Platform Owner (Django Superuser)

The platform owner is the person or team who deploys and operates the QuickScale SaaS. They:

- Use `/admin/` as the primary operator surface, and in the shipped foundation slice can also access org-scoped runtime routes without membership as an application-layer operator path
- Hold `is_superuser=True` and `is_staff=True` in Django
- Are not represented by `OrganizationMembership`, even when using that shipped operator path
- Must not treat that shipped runtime access as proof of any future PostgreSQL RLS bypass; any DB-level operator access must still be designed explicitly
- Own the Stripe account that receives subscription payments from customers
- Deploy and upgrade the platform; enable or disable modules globally
- Are the only ones who can create or delete organizations via the admin panel in exceptional cases

The platform owner is **not** an organization member in the RBAC sense and does not appear in any `OrganizationMembership` record.

### Level 2: Organization Hierarchy (Customer Users)

Each customer workspace (organization) has its own internal hierarchy. Ordinary organization requests are isolated by org membership checks, routing, request-scoped org context, and PostgreSQL RLS on the shipped enrolled tenant-table surface.

```
Platform Owner (Django superuser)
└── /admin/ — operator surface, separate from org-scoped runtime
              ↓ operates
    QuickScale SaaS Platform
    (1 Railway: 1 app service + 1 PostgreSQL 18 service)
              ↓
    ┌─────────────────────┐   ┌─────────────────────┐
    │  Org: Acme Corp     │   │  Org: Widget Co      │  …N tenants
    │  slug: acme-corp    │   │  slug: widget-co     │
    └────────┬────────────┘   └──────────┬───────────┘
             │                           │
    alice@acme.com  OWNER       (same internal structure)
    bob@acme.com    ADMIN
    carol@acme.com  MEMBER
    dave@acme.com   VIEWER

Current request isolation:
    Acme Corp users       → org middleware + membership checks resolve Acme context
    Widget Co users       → org middleware + membership checks resolve Widget context
    Tenant ORM scoping    → `TenantManager` reads the current-org ContextVar and fails closed with `.none()` when unset
    Tenant DB hardening   → PostgreSQL FORCE RLS on all 22 enrolled models via `NULLIF(current_setting('app.current_org_id', true), '')::uuid`
```

### Capability Matrix

| Capability | Platform Owner | Org Owner | Org Admin | Org Member | Org Viewer |
|---|---|---|---|---|---|
| Access `/admin/` | ✅ | ❌ | ❌ | ❌ | ❌ |
| See all tenants' data | ✅ | ❌ | ❌ | ❌ | ❌ |
| Create / delete an org | ✅ (via admin) | ✅ (own org) | ❌ | ❌ | ❌ |
| Manage org billing | ✅ (via admin) | ✅ (own org) | ❌ | ❌ | ❌ |
| Invite org members | ✅ (via admin) | ✅ | ✅ | ❌ | ❌ |
| Remove org members | ✅ (via admin) | ✅ | ✅ | ❌ | ❌ |
| Change org settings | ✅ (via admin) | ✅ | ✅ | ❌ | ❌ |
| Transfer ownership | ✅ (via admin) | ✅ | ❌ | ❌ | ❌ |
| Use CRM / CMS / etc. | ✅ | ✅ | ✅ | ✅ | read-only |

In the current shipped foundation slice, that platform-owner `✅` for org-scoped runtime access comes from explicit application-layer superuser branches in org middleware and role guards. It is an operator path for today's runtime contract, not evidence that future PostgreSQL RLS policies would be bypassed automatically.

---

## Terminology

| Term | Definition |
|------|-----------|
| **Platform Owner** | The operator who deploys and runs the SaaS. Has Django `is_superuser`. Not an org member. |
| **Organization** | The paying client unit. Equivalent to "team", "workspace", or "tenant". |
| **Member** | An individual user who belongs to one organization; multi-organization membership remains a database-layer capability that the ordinary UI does not expose. |
| **Role** | The member's permission level within a specific organization. |
| **Org Owner** | The member who created the organization; the Stripe billing contact. |
| **Invitation** | A pending email-based request to join an organization before the recipient has a user account. |
| **Personal Org** | In Solo mode, the single organization auto-created for each user at signup. |

A user account is global (one email, one login). A user's role is org-scoped. Regular users belong to exactly one organization. The server session is the sole authority for org resolution — no org switcher in the user-facing UI. VIEW-AS (superuser-only) provides operator org-scope switching for debugging; see [decisions.md §Module & Theme Architecture](./decisions.md#module-theme-architecture).

---

## Tenancy Strategy: Shared Deployment + marker-derived PostgreSQL isolation

### Architecture

One Railway project: one application service and one PostgreSQL 18 service. All organizations share the same database and the same schema. `TenantMiddleware` resolves the active org, the execute-wrapper derives `app.current_org_id` from the current-org ContextVar, and marker-derived discovery identifies the installed concrete tenant models. The shipped module surface contains **22 ENROLLED models** across CRM, Forms, Billing, Blog, Listings, and Social; each enrolled table has a direct `organization_id` column and the exact two-policy FORCE-RLS pair rendered by `apply_force_rls()`. Reviewed exclusions (org control-plane models, billing control-plane models (`Plan`, `WebhookEvent`, `BillingCustomer`), `AuthorProfile`, abstract bases, test-only models, auth `User`, backups operational models, and notifications operational models) remain outside the tenant-table contract intentionally. The authoritative human-readable overview of the shipped tenant-table surface is the marker-based derived registry view (:func:`get_derived_registry_overview` in ``quickscale_modules_orgs.tenancy``). The derived view is purely marker-driven: every reviewed exclusion carries an explicit ``tenant_excluded`` class attribute, while an auto-created ManyToMany through table between tenant models is reported as ``PENDING_REMEDIATION`` — a known-unprotected deferral until the migration release adds an organization-scoped through model or a same-org constraint. The tenant-table conformance gate derives that tenant-to-tenant set from the relation endpoints and fails a new one. Runtime refresh binds each existing table to its unique live `FOR ALL` policy from `pg_policies` before changing RLS state, while conformance checks require that base policy and its matching `<base>_select` operator-read policy match the rendered predicates exactly. The literal ``TENANT_TABLE_REGISTRY`` is a test-owned shipped-module parity oracle; project-owned tenant models do not edit it.

```
Railway project
├── app service (Django + Gunicorn)
│   └── TenantMiddleware + execute_wrapper
│       → resolves request.org, sets the current-org ContextVar, primes `app.current_org_id`
└── postgres service (PostgreSQL 18)
    └── Active RLS — all ENROLLED tenant tables:
        USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
```

The `true` second argument to `current_setting` returns `NULL` instead of raising when the setting is absent, and the shipped policy template wraps it in `NULLIF(..., '')::uuid`. That makes an unguarded query fail closed with an empty set across the enrolled tenant-table surface.

### Why This Architecture

- **Cost**: 2 Railway services regardless of how many tenants exist. Railway bills by compute and memory, not by tenant count. At 100 tenants or 10 000, the bill changes only with actual usage.
- **Defence-in-depth (active on the shipped tenant-table surface)**: the middleware-set org context gives RLS a fail-closed database hook. All 22 enrolled tenant tables now enforce database-level isolation on top of application-layer guards.
- **Operational simplicity**: One backup covers all tenants. One migration covers all tenants. One deploy upgrades all tenants simultaneously.
- **Proven pattern**: Supabase, Stripe, and Slack all use shared-database isolation at scale. The shipped implementation in `quickscale_modules/orgs/` is the reference for isolation code; see the Supabase comparison below for the structural argument.

### Supabase Architecture Comparison

QuickScale's isolation model is structurally equivalent to Supabase's. Both are shared-schema PostgreSQL with FORCE RLS.

| Dimension | Supabase | QuickScale |
|---|---|---|
| Isolation unit | User (`auth.uid()`) or custom JWT claim | Organization (`app.current_org_id`) |
| Context carrier | JWT claim, injected per-transaction by PostgREST | PostgreSQL GUC, derived from ContextVar by execute_wrapper |
| Policy syntax | `USING (auth.uid() = user_id)` | `USING (organization_id = NULLIF(current_setting('app.current_org_id',true),'')::uuid)` |
| Admin bypass | `service_role` (BYPASSRLS) | No shipped runtime BYPASSRLS admin path; admin/debug stays on the restricted runtime role via explicit org selection / VIEW-AS |
| Debug impersonation | Dashboard "Impersonate User" button | VIEW-AS feature (shipped) |
| Policy tester | Dashboard UI | `isolation-conformance` CI job |
| Deployment | Supabase managed cloud | Self-hosted Railway (one app + one Postgres service) |

The primary engineering difference is injection mechanism: Supabase's PostgREST sets the GUC from JWT claims before every query (automatic); QuickScale's shipped execute-wrapper derives the GUC from the ContextVar at every transaction start (equivalent guarantee, different wiring).

QuickScale adds the Solo/SaaS deployment mode distinction that Supabase (as a per-project service) does not need to model.

### Known Constraints

- **Operator access must stay explicit**: the current admin/operator surface is outside the tenant-scoped runtime path. With RLS active on the enrolled tenant-table surface, operator access is implemented deliberately per the per-org runtime-role admin contract — explicit per-org selection via the session, authorized before it is used, and fail-closed when unresolved, with no `BYPASSRLS` or automatic cross-tenant bypass. In SaaS mode only the platform operator may select or retain an organization scope; outside SaaS an existing permitted staff path also requires membership in the selected organization. A platform operator with no resolved organization defaults to the System organization (or the sole non-personal organization) and sees an "organization not selected" notice; denied and stale selections stay fail-closed. Django `is_superuser` does not infer database-level access.
- **Noisy neighbour**: One tenant running expensive queries slows response times for others. Acceptable at MVP scale; address with `statement_timeout` and rate limiting later.
- **RLS debugging**: when PostgreSQL policies are active, policy failures are silent (rows vanish; no exception is raised). Debugging requires checking `pg_policies` and PostgreSQL logs, not just Django stack traces.
- **Migrations**: Migrations that add columns or change constraints on tenant tables run against all tenants at once. This is a feature (one migration), but large-table migrations need `CONCURRENTLY` indexes and zero-downtime patterns.
- **`SET LOCAL` vs `SET`**: `SET LOCAL` scopes the org context to the current transaction. `SET` (session-level) is needed for PgBouncer compatibility. Choose based on connection pooling setup; document this in the deployment guide.

---

## RBAC Design

### Role Hierarchy

Four roles in ascending permission order:

| Role | Can do |
|------|--------|
| `VIEWER` | Read org resources; cannot modify anything |
| `MEMBER` | Full read/write access to org resources |
| `ADMIN` | Member permissions + invite/remove members, manage org settings |
| `OWNER` | Admin permissions + delete org, transfer ownership, manage billing |

An organization has exactly one Owner at any time. Ownership can be transferred. An organization must always have an Owner — the last Owner cannot be demoted or removed.

### Why Not Django Groups

Django's permission groups are global — a user in the "Admin" group is an admin everywhere in the system. Org roles are org-scoped: the same user can be an Owner in one organization and a Viewer in another. An `OrganizationMembership` model with a `role` field is the correct primitive, not Django groups.

Django's `is_staff` and `is_superuser` flags continue to control access to the Django admin panel. They have no relationship to org roles.

> **Back-office authorization** ([module_conventions.md](module_conventions.md#module-conventions) rule 19): module
> back offices (blog, listings, crm, forms) stop checking `is_staff` / `IsAdminUser` and check the
> org role through this module's `permissions`, including a DRF `HasOrgRole(min_role)` that
> delegates to `user_has_org_role`. The four back offices now do this; Django admin keeps its
> `is_staff` / `is_superuser` gates, and the `operator_access` manager verifies the platform
> operator itself through `is_platform_operator` (rule 44) rather than reading `is_superuser`.

### Permission Checking Pattern

Views check org membership and minimum role via a decorator or mixin:

```python
# Conceptual — not final implementation
@require_org_role(min_role=OrgRole.ADMIN)
def org_settings(request, org_slug): ...
```

The decorator resolves the current organization from the URL (`org_slug`), looks up the `OrganizationMembership` for `request.user`, and returns HTTP 403 if the user is not a member or their role is below the minimum. The organization is also stored on `request.org` for downstream use.

```python
ROLE_HIERARCHY = {
    OrgRole.VIEWER: 0,
    OrgRole.MEMBER: 1,
    OrgRole.ADMIN: 2,
    OrgRole.OWNER: 3,
}
```

---

## Data Model

### Core Models

```
Organization
  id            UUID (PK, default uuid4)
  name          CharField(max_length=100)
  slug          SlugField(unique=True)              # URL identifier, e.g. "acme-corp"
  is_personal   BooleanField(default=False)         # True for Solo-mode auto-created orgs
  created_at    DateTimeField(auto_now_add)

OrganizationMembership
  id            BigAutoField (PK)
  user          FK → User (on_delete=CASCADE)
  organization  FK → Organization (on_delete=CASCADE)
  role          CharField(choices=OWNER|ADMIN|MEMBER|VIEWER)
  invited_by    FK → User (nullable, on_delete=SET_NULL)
  joined_at     DateTimeField(auto_now_add)

  class Meta:
      unique_together = [('user', 'organization')]
      # One org per regular user. The unique_together constraint prevents accidental
      # duplicates. Multi-org membership for a single user is possible at the DB level
      # but is not exposed in the regular UI — VIEW-AS handles operator debug needs.

OrganizationInvitation
  id            UUID (PK)
  organization  FK → Organization (on_delete=CASCADE)
  email         EmailField
  role          CharField(choices=ADMIN|MEMBER|VIEWER, default=MEMBER)
  invited_by    FK → User (on_delete=CASCADE)
  token         UUIDField(unique=True, default=uuid4)
  expires_at    DateTimeField
  accepted_at   DateTimeField(nullable)

  # A pending invitation is: accepted_at is None AND expires_at > now
```

### TenantModel Abstract Base

The organizations module ships a `TenantModel` abstract base class. Any module that stores tenant-scoped data inherits from it to get the canonical `organization` FK, the shared manager contract, and the base-manager wiring in one place.

```python
class TenantModel(models.Model):
    organization = tenant_org_fk(
        related_name="%(app_label)s_%(class)s_set",
    )

    objects = TenantManager()
    all_objects = TenantManager(super_scope=True)

    class Meta:
        abstract = True
        base_manager_name = "all_objects"
```

Inheritance is the only tenant marker ([module_conventions.md](module_conventions.md#module-conventions)
rule 13): every tenant-scoped model, in a module or a project, inherits `TenantModel` (directly or
through a module's abstract base such as `AbstractListing` or `BaseSocialItem`) with a `Meta` that
inherits the base's, and a `TenantManager` on a model that does not inherit `TenantModel` fails
startup through the `quickscale_orgs.E003` system check. The module's own tenant models no longer
declare the manager pair or a `related_name` override on `organization`; the base owns both.

The shipped repo-enrolled surface currently covers CRM, blog, forms, listings, billing, and social. Cross-module migration dependency ordering must be documented in the organizations release note when new tenant tables join the contract.

---

**Historical design note**: some headings below preserve rollout-era phase labels, but the current shipped contract already includes the org-billing bridge, enrolled-table PostgreSQL RLS, VIEW-AS, and Django org-management pages on the kit. Only sections explicitly labeled future-ready or deferred should be read as not-yet-shipped work.

---

## Billing Integration

### The Gap

The billing module binds subscriptions and credit balances to individual users:

```
Subscription.user  → FK → User
CreditBalance.user → FK → User
```

This is wrong for a team SaaS. Clients pay for their organization; individual members consume credits on behalf of the organization. The billing contact is the Org Owner, not an arbitrary user account.

### Resolution

Phase 6 now makes the organization the authoritative billing owner while retaining a narrow user-level provenance bridge for compatibility during the cutover:

```
Subscription.organization  → FK → Organization (authoritative owner)
Subscription.user          → nullable FK → User (provenance / compatibility only)
PurchaseCheckout.organization → FK → Organization (authoritative owner)
PurchaseCheckout.user      → nullable FK → User (purchase provenance only)
CreditBalance.organization → OneToOneField → Organization (authoritative balance owner)
CreditBalance.user         → nullable ForeignKey → User (provenance / compatibility only)
CreditTransaction.organization → FK → Organization (authoritative ledger scope)
CreditTransaction.user     → nullable FK → User (acting org member provenance / audit actor)
Plan.features             → JSONField(default=list) (sole entitlement source)
```

Every organization's Stripe customer identity lives in billing's `BillingCustomer` table: one row per organization, with the `stripe_customer_id` globally unique across organizations and a database constraint as the final concurrency backstop; cross-org reuse is rejected before assignment. The Org Owner's email is the Stripe billing email. When the Owner transfers ownership, the Stripe customer record stays with the organization (not the departing user).

Account removal disables and anonymizes the account in place: the user row is retained so billing and authored records keep their attribution, and the person's memberships are removed. The removal discovers the organizations holding the person's billing provider state through the narrow orgs-owned read-only seam (one indexed query per matching tenant model; no elevated scope exposed to the request), locks those organizations together with the person's member organizations, and requires each one's one-time purchase checkouts to be provider-terminal before the scrub — a checkout can stay attributed in an organization the person has left. Invitations are control-plane rows, so the invitation scrub matches the person's address globally without elevated scope — but only when allauth verifies that address; an unverified address selects nothing and the person's own keys scope the rest. No cross-tenant write scope is used and no reference is nulled.

Credit transactions stay attributed to the acting user (`CreditTransaction.user`) while debiting the authoritative organization balance; that user link survives account removal and nulls cleanly on operator hard delete, so the org ledger row remains intact.

The billing tenant tables (`Subscription`, `PurchaseCheckout`, `CreditBalance`, `CreditTransaction`) are part of the enrolled tenant-table surface and therefore follow the same `organization_id` + `TenantManager` + FORCE-RLS contract as the other shipped tenant-owned models. `PurchaseCheckout` makes preparing/open one-time Stripe Checkout state visible to account removal and organization purge so those destructive paths can reconcile or refuse it. `Plan`, `WebhookEvent`, and `BillingCustomer` remain reviewed exclusions because they are control-plane records — system-wide metadata or the organization's provider identity — not tenant-owned rows.

### Hybrid Billing Model: Credits + Feature Gates + Optional Seats

QuickScale currently combines the credit-pool model (QuickScale's core mechanic) with plan-level feature gating. Optional seat pricing remains future design work; the current Phase 6 contract does not yet ship `max_seats` or seat-addon Stripe prices.

**Credits** measure consumption — AI operations, API calls, or any metered action. Every plan includes a monthly credit allocation. Credits do not expire within the billing period and roll over at the operator's discretion.

**Feature gates** control which modules are available at each plan tier. This gives operators a tool to upsell without requiring a custom per-org flag system.

**Seat pricing** remains optional follow-on work. The design below stays as a future-ready reference, but the current shipped bridge does not yet expose seat fields or seat billing enforcement.

| Plan tier | Monthly credits | Modules included | Max seats (optional) |
|-----------|-----------------|-----------------|----------------------|
| Starter   | 500             | Blog, Forms | 3 |
| Growth    | 2 000           | All modules | 10 |
| Pro       | Unlimited       | All modules | Unlimited |

Seat limits and module gates are advisory — enforced in the UI and API, but not at the database layer. Hard enforcement (database constraints on membership count) is deferred.

### Plan Feature Gate Implementation

Feature gates are stored as a list of module keys on the `Plan` model:

```
Plan
  name            CharField
  stripe_price_id CharField
  credits_per_month  IntegerField (0 = unlimited)
  features        JSONField(default=list)   # e.g. ["blog", "forms", "crm", "listings"]
  max_seats       IntegerField (0 = unlimited)
  seat_price_id   CharField(blank=True)     # Stripe price for per-seat addon (optional)
```

Views check feature access via a decorator:

```python
from rest_framework.decorators import api_view
from rest_framework.response import Response

from quickscale_modules_billing.services import require_org_feature

@api_view(["GET"])
@require_org_feature("crm")
def crm_index(request):
    return Response(...)
```

This decorator resolves the current organization's active subscription through billing's ORM, selects its `Plan`, and checks `Plan.features` as the sole entitlement source. It raises billing's declared errors instead of building a response: an anonymous API caller gets HTTP 401, and an organization with no active subscription or without the feature key gets HTTP 402 with code `feature_not_available`; the shared QuickScale exception handler renders them, so the gate wraps an API view. It is published by `quickscale_modules_billing.services`; orgs must not name billing, a higher-layer module ([module_conventions.md](module_conventions.md#module-conventions) rule 34).

### Migration Path from User-Scoped Billing

The retired recovery command `migrate_billing_to_orgs` is deleted with its recovery documentation
and reviewed invocations ([module_conventions.md](module_conventions.md#module-conventions)
rule 17). Current installs cannot contain user-scoped billing rows: every supported install
requires organization ownership, so no supported deployment needs the repair. A historical
deployment that still holds nullable user-scoped billing rows has no recovery path on this
release; the command's 2026-09-16 retirement note already stated that current installs cannot
hold the shape it repaired.

---

## Customer Onboarding Flow

### SaaS Mode

Customers self-provision without platform owner intervention:

```
1. /accounts/signup/      → customer creates a global user account (django-allauth)
2. Redirect → /orgs/new/ → customer creates their organization (name, slug)
3. Stripe checkout        → customer subscribes to a plan
4. Redirect → /orgs/<slug>/  → org dashboard, ready to use
```

**Post-signup guard**: Authenticated users with no `OrganizationMembership` are redirected to `/orgs/new/` by `TenantMiddleware` for ordinary requests. The shipped carveout is the slugless invitation continuation path under `/orgs/invitations/<token>/accept/`, which stays reachable so a pending invite can resume after auth instead of being forced through org creation.

**First-creation invariant**: Ordinary organization creation through `POST /orgs/new/` and `POST /orgs/api/` succeeds only while the acting account has no organization membership. The shared `OrgCreateForm.save` boundary locks the acting user row, rechecks the membership set, and refuses a second creation with a shaped form error or JSON 4xx response; a refused create writes no organization or membership row and leaves the active-organization session key unchanged. Invitation acceptance, Django admin, `quickscale_orgs_create_site_org`, and Solo personal-org creation remain separate sanctioned paths and do not pass through this boundary.

### Solo Mode

```
1. /accounts/signup/  → customer creates a global user account (django-allauth)
2. TenantMiddleware auto-creates a personal Organization (is_personal=True, slug=username)
3. Redirect → /       → dashboard, ready to use (no org creation step shown)
```

The redirects live in `orgs` as post-login and post-signup hooks the module declares on its
`AppConfig`; `auth`'s single allauth adapter collects every installed module's declared hooks
and uses the first one that answers, so `orgs` never subclasses or imports the adapter:

```python
# quickscale_modules_orgs._redirects — declared by QuickscaleOrgsConfig
def post_login_redirect(request) -> str | None:
    if not request.user.is_authenticated:
        return None
    saas = is_saas_mode()
    has_membership = OrganizationMembership.objects.filter(user=request.user).exists()
    if not saas and not has_membership:
        Organization.objects.create_personal_for(request.user)
        return None  # the adapter's LOGIN_REDIRECT_URL applies
    if saas:
        pending = _pending_invitation_redirect_url(request)
        if pending is not None:
            return pending
        if not has_membership:
            return "/orgs/new/"
    return None
```

Wired via `ACCOUNT_ADAPTER = 'quickscale_modules_auth.allauth_adapter.QuickscaleAccountAdapter'` in auth's module settings.

---

## Invitation Flow

Invitations are active only in SaaS mode. In Solo mode the invitation views stay hidden behind HTTP 404.

1. An Admin or Owner opens the org members/admin surface and submits an invite form with an email address and role.
2. The system creates an `OrganizationInvitation` record with a UUID token and a 7-day expiry.
3. The notifications module renders and sends orgs' declared `quickscale_orgs.invitation` template with the public accept URL.
4. Accept URL: `GET /orgs/invitations/<token>/accept/`
    - The URL is intentionally slugless so invite redemption can continue before org membership resolution exists.
    - Unauthenticated visitors are redirected through auth and then resumed back into `AcceptInvitationView`.
    - Redemption happens in `AcceptInvitationView` after auth, and membership side effects run only when the signed-in email matches the invitation email after normalization.
    - New users can complete signup first; the same accept view resumes and redeems the invite after auth succeeds.
5. Expired or already-accepted tokens return HTTP 410 with a user-facing message.
6. Revoking an invitation deletes the `OrganizationInvitation` row; the token URL becomes HTTP 404. Revoke and acceptance serialize on the invitation row: when they overlap, at most one can succeed — if acceptance wins, the accepted row and the membership (newly created or already present) remain and the revoke returns 404; if revoke wins, the row is gone, acceptance returns 404, and no membership is created.
7. Ordinary SaaS no-membership traffic still goes to `/orgs/new/`; the public invitation accept path is the narrow bootstrap carveout for pending invite continuation.

Both invite paths (the HTML members surface and the JSON API) are throttled through two DRF
scopes fed by the `invite_rate_limit` option: `quickscale_orgs_invite` per sender (revoking and
re-inviting does not reset it, and it spans every organization) and
`quickscale_orgs_invite_organization` per target organization (every sender shares one budget).
Both buckets are charged only after the role and eligibility checks pass and only when both
allow, so an attempt refused by the role gate, validation, the pending cap, the duplicate guard,
or either throttle spends neither budget; a throttle refusal rolls the invitation back, so no
invitation and no email result. Each organization additionally caps its active pending
invitations at `pending_invitation_limit`, enforced under the organization row lock. The
invitation email's sender-chosen text (the organization and inviter names) is bounded by its
stored fields and rendered escaped.

### Focused Validation Notes

- Coverage stays focused on invite send/revoke, the slugless accept continuation path, auth redirect/resume behavior, normalized-email redemption guards, and Solo-mode 404 handling.
- This slice now sits on top of the shipped enrolled-table RLS surface and coexists with the Django org-management pages; neither changes the invitation contract itself.

---

## URL Structure

### SaaS Mode

Path routing (not subdomain). The org slug is part of the org-management surface; the shipped module content routes are now flat and resolve the active organization from `request.org` / the current-org ContextVar rather than from a content-route slug.

```
/orgs/                                     # List orgs the current user belongs to
/orgs/new/                                 # Create a new org + Stripe checkout
/orgs/<slug>/                              # Org dashboard
/orgs/<slug>/members/                      # Member list, role management, invite send/revoke
/orgs/invitations/<token>/accept/          # Public invitation accept / continuation
/orgs/<slug>/settings/                     # Org settings (name, slug)

# Module routes (all flat in the shipped server-rendered surface):
/blog/                                     # Blog index
/blog/post/<slug>/                         # Blog detail
/crm/dashboard/                            # CRM dashboard
/forms/<slug>/                             # Public form page (System organization)
/listings/                                 # Listings index
/billing/dashboard/                        # Authenticated billing dashboard
/billing/pricing/                          # Public pricing

**Note**: The billing module uses flat routes exclusively in both modes (`/billing/dashboard/`, `/billing/pricing/`, `/billing/api/...`). No org-scoped billing URL tree exists — the org is resolved from `request.org` (set by middleware from session or personal-org fallback), not from a URL slug.

**Note**: CRM, blog, listings and billing use flat server routes in the shipped contract and resolve the active organization from `request.org` / the current-org ContextVar, not from a URL slug. Public form pages are the exception: they resolve the System organization, and the slugless `/forms/` route returns 404.
```

### Solo Mode

```
/                      # Project home (the site root belongs to the project)
/blog/                 # Blog
/crm/                  # CRM
/forms/<slug>/         # Public form page (System organization)
/listings/             # Listings
/billing/pricing/      # Public pricing
/billing/dashboard/    # Authenticated billing dashboard
/account/settings/     # User settings
```

No org management pages are exposed in solo mode; the module's routes live under `/orgs/` and
answer 404 there, apart from the superuser VIEW-AS debug routes.

### Organization Pages

The organization module owns every organization page as a Django template on the QuickScale UI
kit. There is no client-side organization route tree.

#### SaaS mode

```
/orgs                   → organization list
/orgs/new               → create organization
/orgs/:slug/select      → records the active org session, then redirects to /orgs/:slug/
/orgs/:slug             → organization dashboard
/orgs/:slug/members     → member list, role changes, invite send/revoke
/orgs/:slug/settings    → organization settings
/crm/dashboard/         → flat CRM page (session resolves the active org)
/forms/:slug/           → public form page (System organization)
```

Content pages are flat: blog, listings, CRM and billing resolve the active organization from
`request.org` / the current-org ContextVar, never from a URL slug. Public form pages are the
exception: they resolve the System organization independently of the session's active org, so a
form URL names one published form. The slugless `/forms/` entrypoint returns 404. An organization page
requires a signed-in member; a non-member gets a 403 and an anonymous visitor is redirected to
login. The organization list offers no second-organization create action for a regular
single-membership user beyond `/orgs/new/`; opening a workspace is a full document navigation to
`/orgs/<slug>/select/`, which records the active organization in the server session. VIEW-AS
(superuser-only) provides the separate operator debug path; see
[decisions.md §Module & Theme Architecture](./decisions.md#module-theme-architecture).

#### Solo mode

```
/                       → dashboard
/blog/                  → blog index
/crm/dashboard/         → CRM dashboard
/forms/:slug/           → public form page (System organization)
/listings/              → listings index
```

No organization management pages are exposed in solo mode; the module's routes live under
`/orgs/` and answer 404 there, apart from the superuser VIEW-AS debug routes.

Like public form pages, public Blog pages and the sitemap select the System organization in
Solo even when middleware resolved a personal organization for a signed-in reader. See the
[tenant ownership rules](decisions-tenancy.md#multitenant-saas-architecture).

### Subdomain Routing (Future-Ready)

Subdomain routing (`acme.myapp.com`) is not in scope, but the architecture is designed to support it with no changes to views or models.

`TenantMiddleware` currently resolves the org from the session (`ACTIVE_ORG_SESSION_KEY`) in SaaS mode and from the authenticated user's personal org in Solo mode; the middleware carries no content-route slug fallback. To support subdomains, only the initial SaaS resolution step changes — instead of reading the session first, the middleware would read the subdomain from `request.get_host()`:

```python
# Current (session-based SaaS resolution):
org_id = request.session.get(ACTIVE_ORG_SESSION_KEY)

# Future (subdomain-based):
host = request.get_host()
slug = host.split(".")[0] if host.count(".") >= 2 else None
if slug:
    org = Organization.objects.get(slug=slug)
    # then set request.org and the current-org ContextVar as today
```

Everything downstream (`request.org`, the current-org ContextVar, permission checks, and any caller-managed RLS priming) is identical. DNS wildcard and NGINX configuration changes are documented in `docs/deployment/railway.md` when the feature is implemented.

---

## TenantMiddleware

The middleware uses **session-based org resolution** for SaaS mode and personal-org resolution for Solo mode. It populates `request.org` plus the current-org ContextVar, but it does **not** hold a request-long transaction or issue `SET LOCAL` directly.

The middleware carries no slug/fallback resolution paths for content routes: org-management URLs (`/orgs/...` and `/orgs/api/...`) bypass tenant resolution so the orgs views can own access control, while all other SaaS requests either resolve an active session org or fail closed.

Key behaviours (current):
- **SaaS mode + active session org** → resolves the org from the session key, validates membership, and sets `request.org` + the current-org ContextVar.
- **SaaS mode + no active session org** → redirects to `/orgs/` for non-exempt, non-org-management paths.
- **Solo mode** → resolves the personal org from the authenticated user's membership.
- **VIEW-AS debug override** → a superuser debug session org takes priority over the normal Solo/SaaS branch.
- **Org-management path bypass** → `/orgs/...` and `/orgs/api/...` requests owned by the orgs module bypass middleware tenant resolution so the views can own access control.

**Restore-maintenance guard**: `RestoreMaintenanceMiddleware` is registered immediately before `TenantMiddleware`. While a database restore's replay marker is pending — or its state cannot be read — it answers `503` with a maintenance page to every path it sees except `/healthcheck/` (the liveness bypass, which performs no marker read), `/ready/` included. It re-reads the marker with one existence query per ordinary request, so an already-running process stops serving restored state when a separate restore sets the marker and resumes on the next request after the marker clears. Restores run from the CLI or a one-off operator job, never through the web process (see the [Railway operations runbook](../deployment/railway-operations.md#interrupted-or-failed-restore)).

**Connection/RLS note**: DB-level `app.current_org_id` priming is now caller-managed (`tenant_context(...)`, `org_scope(...)`, `org_scope_restored()` for callers that manage their own transaction and set the ContextVar themselves, or the execute-wrapper path where applicable). When deployment topology requires session-level `SET` instead of transaction-local `SET LOCAL`, document that explicitly in `docs/deployment/railway.md`.

---

## Admin Panel Contract

The current organizations foundation keeps Django `/admin/` as the primary operator surface. With RLS now active on the enrolled tenant-table surface, the per-org runtime-role admin contract applies: org-aware admin flows operate through one authorized selector: explicit per-org request selection → session persistence → platform-operator default → fail-closed behavior under the app runtime role. The selector applies the owner-only boundary before it resolves scope: in SaaS mode only the platform operator (an authenticated superuser) may select or retain an organization; outside SaaS an existing permitted staff path must also hold a membership in the selected organization. VIEW-AS (superuser-only) takes precedence over both sources. A denied explicit selection fails closed without replacing the retained scope. A nonexistent or malformed retained selection is cleared; a valid SaaS workspace selection remains available to the tenant routes even while the admin refuses its use. Every successful switch and denied scope request is recorded with the actor, organization and request path. A superuser with no resolved organization defaults to the System organization when it exists, otherwise to the sole non-personal organization, and sees an "organization not selected" notice; a non-operator with no resolved organization stays fail-closed. No `BYPASSRLS` role or automatic cross-tenant operator bypass was introduced. Django superusers on the runtime-role connection see only the rows their selected or default org permits, matching the contract enforced for ordinary users.

**RLS note**: operator access is implemented deliberately per the per-org runtime-role contract. Do **not** assume Django `is_superuser` or `is_staff` automatically bypasses database policies — they do not, and no operator bypass policy was deployed.

**Operator expectation**: admin list views for org-aware models should expose an `organization` column and an `organization` list filter so the operator can focus on a specific client when needed. A fresh superuser session with no selection lists the System organization's rows (or the sole non-personal organization's) and shows an "organization not selected" notice rather than an empty changelist. Any later registry or admin-query-path change must re-verify those caller-parity paths before claiming all-tenant visibility.

**No tenant should ever have `is_staff=True`.** Organization-scoped administration happens through the org settings pages at `/orgs/<slug>/settings/`, not through Django admin. The `quickscale_orgs.E007` system check enforces this in SaaS mode: a non-superuser account carrying `is_staff` fails `manage.py check` and the pre-deploy `migrate`.

---

## Operator Debug Mode (View-As)

**Status: implemented.**

Supabase ships a dashboard "Impersonate User" button so operators can see the app exactly as a specific user sees it — essential for debugging silent RLS row-filtering. QuickScale now ships the equivalent "view app as this org" feature for Django superusers.

### How It Works

1. In Django Admin (`/admin/`), an operator uses the VIEW-AS entry point for an `Organization` row.
2. The action sets the session key `quickscale_orgs:debug_as_org_id` to the org's UUID and redirects to `/`.
3. `TenantMiddleware` detects the session key (superusers only) and resolves the org from it instead of the normal Solo/SaaS path.
4. A persistent debug banner renders at the top of every page:
   `⚠ DEBUG MODE — viewing as org "Acme Corp" [Exit debug mode]`
5. The operator uses the app normally; all RLS policies and tenant filters apply exactly as they would for an Acme Corp member — no BYPASSRLS.
6. Clicking "Exit debug mode" clears the session key and restores normal resolution.

### Security Properties

- Only `is_superuser=True` users can set the session key; the middleware ignores it for non-superusers.
- The debug session uses the same restricted runtime role (`NOBYPASSRLS`) as all other tenant paths — RLS remains fully enforced. The operator sees exactly what an Acme Corp member sees.
- Every debug activation is audit-logged: who activated it, which org, when, from which path.
- Depends on the shipped GUC/ContextVar wiring so the debug session sees the same restricted-role row set as an ordinary tenant request.

### Implementation Scope

| File | Change |
|---|---|
| `orgs/middleware.py` | Add `_resolve_debug_org()` called before Solo/SaaS path |
| `orgs/admin.py` | Add `view_as_org` and `exit_debug_mode` actions to `OrganizationAdmin` |
| `orgs/views.py` | Add `DebugAsOrgView`, `ExitDebugModeView` (superuser-only) |
| `orgs/urls.py` | Two new URL patterns for activate/exit |
| Kit page shell | `{% qs_shell_banner %}` renders the debug banner once on every page while a superuser VIEW-AS session is active; the tag is inert when orgs is not installed |

---

## Decisions

All open questions from the original design were resolved before implementation began.

| Question | Decision | Rationale |
|----------|----------|-----------|
| Multi-org membership? | **No** — regular SaaS users belong to exactly one org | Eliminates the dual-source-of-truth problem (session is sole authority); removes need for explicit-org API contract. Multi-org membership at the DB level is not precluded but is not exposed in the UI. VIEW-AS handles operator debug needs. |
| `Organization` model location? | **`quickscale_modules_orgs`** | Auth stays minimal and standalone; orgs depends on auth, not the reverse |
| Solo vs SaaS resolution? | **Runtime** — `QS_ORGS_MODE` setting | Start solo, scale to SaaS without code regeneration; one schema, one codebase |
| Billing migration path? | **Current installs require organization ownership** | The retired recovery command `migrate_billing_to_orgs` is deleted; no supported install holds the nullable shape it repaired |
| Admin panel isolation? | **Operator access is explicit, authorized and separate from tenant runtime** | The enrolled tenant-table surface now runs under the per-org runtime-role admin contract (authorized explicit per-org selection → session → operator default + notice → fail-closed for denied or stale selections); SaaS scope is owner-only, outside SaaS a non-operator needs membership, and no operator bypass or `BYPASSRLS` is deployed |
| Active org routing? | **Session-based in SaaS; personal-org resolution in Solo** | Org-management pages stay under `/orgs/...`; module routes are flat, with the System-scoped public exceptions listed in the [tenant ownership rules](decisions-tenancy.md#multitenant-saas-architecture). |
| Post-signup flow? | **SaaS: force `/orgs/new/`. Solo: auto-create personal org** | SaaS users must name their workspace; solo users should not see org concepts |
| Module access per plan? | **Feature gates + credits** | Credits for consumption metering; feature gates for upsell leverage; no per-org custom flags |
| Seat pricing? | **Optional, designed in** | Operator-configurable; enforced at UI/API layer; hard DB enforcement deferred |
| Subdomain routing? | **Future-ready** | Middleware decoupled from org source (session today); subdomain support swaps the session read for a host-based lookup, everything downstream unchanged |
| Org provisioning? | **Self-service** | Customer signs up, creates org, pays Stripe — no manual platform owner action required |

---

## Current Implementation Scope

This section records the current repository slice, not the eventual end-state design.

| Deliverable | Status |
|-------------|--------|
| `Organization`, `OrganizationMembership`, `OrganizationInvitation` models | ✅ implemented |
| Django admin registration for core org models | ✅ implemented |
| `TenantModel` abstract base class with `organization` FK | ✅ implemented |
| `QS_ORGS_MODE` setting with Solo / SaaS behaviour | ✅ implemented |
| `TenantMiddleware` (Solo/SaaS org resolution, `request.org`, `app.current_org_id`) | ✅ implemented |
| Middleware caller-parity coverage for bootstrap/exempt vs org-scoped paths | ✅ implemented |
| `require_org_role` decorator + `OrgRoleMixin` | ✅ implemented |
| Post-signup: auto-create personal org (Solo) or redirect to `/orgs/new/` (SaaS) | ✅ implemented |
| PostgreSQL RLS migration for downstream tenant tables | ✅ implemented for the shipped repo surface — 22 enrolled tenant models across CRM, Forms, Billing, Blog, Listings, and Social |
| PostgreSQL cross-org isolation test suite | ✅ implemented — restricted-role proofs plus the `isolation-conformance` CI job cover the enrolled tenant-table surface on PostgreSQL |
| Server-rendered self-service org creation, dashboard, members, settings, and import-compatible org URL surfaces | ✅ implemented |
| Server-rendered invitation flow: invite send/revoke on org admin surfaces, notifications registry-backed email, and slugless public accept continuation under `/orgs` | ✅ implemented |
| Org-authoritative billing bridge (organization ownership fields, canonical org billing routes, and flat compatibility shims) | ✅ implemented |
| `quickscale_orgs_promote_to_saas` management command | ✅ implemented |
| Interrupted-restore reconciliation (`quickscale_orgs_reconcile_restore`) | ✅ implemented — additive per-attempt evidence and a target-database commit probe distinguish a proved rollback from an ambiguous or committed restore; the read-only report names every blocker, and the lease-protected `--clear --attempt-id` action clears the replay marker only for a proved rollback. |
| Marker-derived organization purge and shared removal obligations | ✅ implemented — installed tenant models are FK-ordered child-before-parent; purge and account deletion discharge the removal obligations each app declares on its own `AppConfig` through one shared coordinator, and a provider-ID system check with per-model `provider_id_classification` refuses the purge while a provider-backed project value remains; the purge writes its database history row in the same transaction as the deletion, and the core exposes the restore/replay registry |
| Django org-management pages on the kit | ✅ implemented (`org_list.html`, `org_create.html`, `org_dashboard.html`, `members.html`, `settings.html`); the former React pages are retired |
| Subdomain routing | ❌ future-ready (middleware decoupled; DNS/NGINX config deferred) |
| Hard seat-count enforcement at DB layer | ❌ deferred |
| Per-tenant analytics | ❌ deferred |
| Operator debug mode: "view app as this org" (VIEW-AS) | ✅ implemented — superuser session-scoped impersonation with debug banner and audit trail |
| Cross-org admin tooling beyond VIEW-AS | ❌ deferred |

The organization purge writes its history row in the same transaction as the
deletion: organization UUID, purge ID and completion time. The history table is
excluded from every DR dump, so restoring a pre-purge dump leaves the record in
place for the restore preflight. The purge reaches the shared core surface
through `quickscale_core.runtime`; it names no `dr_engine` internal. A failed
history write rolls back the deletion. A tombstone heal writes a missing row for
an older tombstone and keeps the original purge completion. A destructive purge
must be a top-level transaction; the command refuses a caller-owned outer
transaction or disabled autocommit before any provider or destructive work. A
destructive purge also holds the project's target-database PostgreSQL advisory
lock for its whole operation — the same lock a database restore or media sync
takes over the direct backup connection — so the three operations exclude one
another across hosts and two host spellings of one database contend for the
same lock; a lease file from an earlier release still blocks during the
transition, and a refused operation reports that another lifecycle operation is
running and asks the operator to wait. The pre-authority
`.quickscale/backups/purge-records/` entries remain readable as legacy terminal
history; the command no longer writes them. `quickscale_orgs_import_journal_history`
reads a legacy file journal without changing it and records each terminal purge
in `OrganizationPurgeHistory`; it takes the shared purge/restore/media-sync
lease and refuses a missing or unreadable journal, a pending intent with no
terminal intent recorded after it, or another lifecycle operation running,
writing no rows on a refusal, and a rerun adds nothing. The retired
`QS_PURGE_AUTHORITY_DIRECTORY` and `QS_ALLOW_LOCAL_PURGE_AUTHORITY` names fail
the generated settings at startup.

The shared core exposes the database purge-history registry
(`register_purge_history_table`) so a module that owns a history table declares
its reader, re-applier, optional restore preparer, the paired replay-pending
marker hooks and the optional restore-attempt evidence hooks. Every dump excludes the registered table, and a restore re-applies
the union without core naming the owning module. Every registered table's marker
runs immediately before `pg_restore`, including when its history is empty, and
its clearer runs only after the re-application succeeds; a table with recorded
history that declares no marker hooks refuses the restore before the database is
replaced. The file purge journal and its module-neutral port are retired; only a
read-only legacy reader remains for the import command, and a future retention
decision must establish its own evidence across every retained recovery point.

A destructive database restore or media sync reconciles the recorded database
history before it runs. A database restore reads the target's table, the
restored artifact's captured history, every retained report's captured history
and, for a copy, the source database's current history, and after `pg_restore`
re-applies every recorded purge inside the same target-database advisory lock,
so a recovery point captured before a completed
purge restores without resurrecting the organization; a complete purge with no
history row refuses instead of being replayed. Immediately before `pg_restore`
the restore writes a restore-level replay-pending row and marks the known history
rows, then clears both only after every recorded purge is re-applied; a failure
after `pg_restore` leaves the marker set even when a fallback replay applied the
purges already known, so a process that stops between the steps leaves a durable
signal: the orgs system check reports
`quickscale_orgs.E005` from `manage.py check` and the pre-deploy `migrate`
runs, blocking the deploy until a resolved retry or the reconciliation
command clears it. The restore also records
additive per-attempt evidence in a dump-excluded table and a target-database
commit probe: a migration-recorder row that the archive's single transaction
replaces only when it commits, so a surviving probe from a recorded attempt
proves that attempt did not commit, provided the archive's table of contents
carries the exact schema-qualified migration-recorder definition; otherwise
the report marks the probe unsupported and the marker stays; an unsupported probe blocks
`--clear`, not necessarily a full retry, so the report's next-step guidance decides the action. Each
retry is a separate row. A fully successful retry under the lifecycle lease
supersedes every earlier attempt that finished as `committed` or `unknown` and
started before it: it records those rows `superseded` by the completing attempt
before clearing the marker. An unfinished attempt (the lease does not fence its
runner), a late-skewed attempt, a lost lease or a competing restore keeps the
earlier evidence and the marker; an unresolved cross-database attempt also
keeps the marker and deployment blocked until source identity is bound.
`quickscale_orgs_reconcile_restore` reports the marker and the chain without
writing state; its explicit `--clear --attempt-id` action clears only when the
latest attempt is a terminal `rolled_back`, every earlier attempt is resolved
(`rolled_back`, `completed`, `not_started` or `superseded`), the history is
unchanged and E006 is clear, under the lifecycle lease. An ambiguous or committed attempt, an unconfirmed or unreadable probe, a
stale attempt, lease contention, a live purged organization or an unreconciled
cross-database history refuses and preserves every purge record. The same check reports
`quickscale_orgs.E006` when a live organization still has a completed
purge-history row. The
[Railway operations runbook](../deployment/railway-operations.md#interrupted-or-failed-restore)
records the failed-restore outcomes and the operator action. Both paths refuse a live
`OrganizationTombstone` with no history row and an unreadable history. The
preflight emits a dry-run replay plan naming each affected organization's
`org/<organization-hex>/` media prefix and the discovered `DELETE_FILE`
obligations; the media path executes no deletion, while the restore path
re-applies the recorded purges. A media sync refuses a recovery point at or
before a completed purge or its recorded file-effects completion and does not
re-apply history; a row with no effects completion is unproven. A snapshot
captured after the latest completed purge and its effects completion passes the
preflight.

---

## Adopting Tenant Isolation in Existing Projects

Already-generated QuickScale projects that add the organizations module (or upgrade to a release that includes structural multi-tenant isolation) must adopt the shared `TenantManager` + ContextVar contract to maintain correct tenant scoping across all code paths.

### Dual-Manager Contract Summary

Every tenant-scoped model — one that inherits from `TenantModel`, directly or through a module's abstract base — ships two managers:

| Manager | Class | Purpose | Use in |
|---------|-------|---------|--------|
| `objects` | `TenantManager()` | Default manager; reads the current organization from the shared ContextVar and auto-filters querysets to that org. When no org context is set, it fails closed with `.none()`. | Views, services, tenant-facing request code, scoped background work |
| `all_objects` | `TenantManager(super_scope=True)` | Operator escape hatch; removes Python-side tenant auto-filtering. It does **not** by itself bypass PostgreSQL RLS. | Admin `get_queryset()`, audited commands, explicit operator/superuser paths |

The authoritative tenant-facing API is **ambient scoping**, not `.for_org(...)` chaining.

### Tenant-Scoped: ambient `TenantManager`

Use the default `objects` manager only after the current org has been established:

- **Views and services** — request-scoped paths rely on `TenantMiddleware` to resolve the org, set `request.org`, and populate the ContextVar that `TenantManager` reads:
  ```python
  def listing_index(request):
      posts = Post.objects.filter(published=True)
      ...
  ```
- **Manual shell / one-off queries** — establish org scope explicitly before using the default manager:
  ```python
  from quickscale_modules_orgs.current_org import org_scope
  from quickscale_modules_orgs.models import Organization

  org = Organization.objects.get(slug="acme-corp")
  with org_scope(org):
      posts = Post.objects.filter(published=True)
  ```

### Operator Path: `all_objects`

Use `Model.all_objects.all()` in:

- **Admin classes** — subclass `TenantModelAdmin` (from `quickscale_modules_orgs.admin`) instead of `admin.ModelAdmin` for tenant-scoped models. `TenantModelAdmin` resolves the active org from the VIEW-AS session, explicit request selection, or session persistence through one authorized selector: SaaS mode is owner-only, and outside SaaS a non-operator needs membership in the selected organization. A platform operator with no resolved org defaults to the System organization (or the sole non-personal organization) with an "organization not selected" notice, and a denied or stale selection fails closed. It automatically scopes `get_queryset` to that org via `_org_db_context`. All standard admin views (`changelist_view`, `add_view`, `change_view`, `delete_view`, `history_view`) are wrapped in `org_scope()` so the Python ContextVar and PostgreSQL GUC are set correctly for RLS. Add an `organization` column and list filter so the operator can focus on a specific client when needed.
- **Management commands** — cross-tenant commands should run under the command-only `operator_access_for_command(command=..., reason=...)` and use `all_objects` only when they truly need an unfiltered queryset:
  ```python
  from django.db import transaction

  with transaction.atomic():
      with operator_access_for_command(
          command="nightly-maintenance", reason="nightly maintenance"
      ):
          for form in Form.all_objects.all():
              ...
  ```
  Both command variant and `operator_access` require an active ``transaction.atomic()`` block because the underlying ``SET LOCAL`` is transaction-scoped. They **only grant cross-tenant read visibility** — the PostgreSQL RLS policy template splits operator elevation into a separate ``FOR SELECT`` sub-policy (``{policy_name}_select``), so write and delete operations remain scoped to the current organization even when operator access is active. Request paths pass `user=` to ``operator_access``, which verifies the platform operator itself through ``is_platform_operator`` (the one platform-operator helper in this module's ``permissions``) and refuses — with an audit log line — a user for whom the check is false, before the elevation; the command variant records the command and its reason in the audit log and is importable only from ``management/commands/`` (rule 44).
- **Operator/superuser shell work** — any ad-hoc query that legitimately needs the unfiltered ORM queryset, subject to the active DB-role / RLS contract.

### Adoption Steps

For a generated project that already exists and is adding structural isolation:

1. **Add `quickscale_modules_orgs` to `INSTALLED_APPS`** and run its migrations.
2. **Add `TenantMiddleware`** to the middleware stack and configure `QS_ORGS_MODE` (see [Deployment Mode](#deployment-mode-solo-vs-saas-organizations) above).
3. **Wire URL routing** — load org-scoped or solo URL patterns conditionally based on `QS_ORGS_MODE`.
4. **Inherit `TenantModel`** (directly or through a module's abstract base) on every tenant-scoped model. The base provides the `objects` / `all_objects` `TenantManager` pair; a `TenantManager` on a model that does not inherit `TenantModel` fails startup (see [TenantModel Abstract Base](#tenantmodel-abstract-base)).
5. **Backfill `organization_id`** on existing rows — the FK is required for new rows; existing rows may need a data migration to assign an org.
6. **Switch views and services** — remove `.for_org(...)` chaining and rely on middleware-established org context for request paths; for non-request paths, enter scope explicitly with `org_scope(...)` / `tenant_context(...)` / `set_current_org_for_context(...)` before using `objects`.
7. **Switch admin classes** — change parent class from `admin.ModelAdmin` to `TenantModelAdmin` (from `quickscale_modules_orgs.admin`). `TenantModelAdmin` auto-scopes querysets to the resolved org, applies the platform-operator default with its notice, and wraps all standard views in org context. Add an `organization` column and list filter for org-aware filtering.
8. **Switch management commands** — audited cross-tenant commands use `operator_access_for_command(command=..., reason=...)` and `all_objects`; tenant-scoped commands establish org scope explicitly before using the default manager.

### Async Jobs

QuickScale does not currently ship async job infrastructure for generated projects. When async jobs (Celery, Django Q, or similar) are added later, they must follow the same rule:

- **Tenant-scoped jobs** — enter org scope explicitly (`org_scope(...)`, `tenant_context(...)`, or an equivalent helper), then use the default `objects` manager.
- **Admin/operator jobs** — use `Model.all_objects.all()` when the job crosses org boundaries (e.g., a nightly maintenance task that touches every tenant's data), ideally under the same audited operator-access contract as management commands.

No async job path should use the default tenant manager without first establishing org context, and no operator path should rely on hidden bypass behavior.

---

## References

- [`quickscale_modules/orgs/src/quickscale_modules_orgs/tenancy.py`](../../quickscale_modules/orgs/src/quickscale_modules_orgs/tenancy.py) — shipped RLS and org-context implementation
- [`quickscale_modules/orgs/src/quickscale_modules_orgs/removal.py`](../../quickscale_modules/orgs/src/quickscale_modules_orgs/removal.py) — app-declared organization-removal obligations, the shared discharge coordinator, and provider-ID conformance
- [`quickscale_modules/orgs/src/quickscale_modules_orgs/management/commands/quickscale_orgs_purge_organization.py`](../../quickscale_modules/orgs/src/quickscale_modules_orgs/management/commands/quickscale_orgs_purge_organization.py) — marker-derived, FK-ordered destructive purge
- [`docs/deployment/railway.md`](../deployment/railway.md) — Railway deployment contract (connection pooling notes, future subdomain config)
- [`docs/technical/decisions.md`](decisions.md) — architecture decision log
- [`quickscale_modules/billing/`](../../quickscale_modules/billing/) — billing models to extend
- [`quickscale_modules/auth/`](../../quickscale_modules/auth/) — User model base
- [`quickscale_modules/orgs/README.md`](../../quickscale_modules/orgs/README.md) — module and purge operator documentation
