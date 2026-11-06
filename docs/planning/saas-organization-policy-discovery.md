# SaaS organization creation and selection: caller matrix and contract

Status: discovery record for SA348 (a). This file is not authoritative. The policy lives in
[decisions.md §Multi-org membership and org-switch](../technical/decisions.md#multi-org-membership-and-org-switch)
and [organizations.md](../technical/organizations.md); this record captures the current callers and
the contract that SA348 (b) and (c) implement. Census taken 2026-11-04 on `v90` at `2d1da40c`,
tracked files only. No runtime behavior, data, membership, or live database was changed.

## Recorded policy

- A regular SaaS user belongs to exactly one organization
  (`decisions.md:164`; `organizations.md:155`).
- The server session key `ACTIVE_ORG_SESSION_KEY`
  (`quickscale_orgs:active_org_id`, `_constants.py:6`) is the sole authority for ordinary org
  resolution (`decisions.md:165-166`; reader `middleware.py:182`).
- VIEW-AS is superuser-only and uses its own debug session key
  (`decisions.md:167-168`; `_debug.py`); it never creates a membership.
- Ordinary UI exposes no organization switcher (`decisions.md:169`), and no explicit-org API
  contract or session-sync endpoint exists (`decisions.md:170-171`).
- Multi-organization storage stays future-capable. Pair uniqueness is `(user, organization)` only
  (`models.py:155-160`); there is no global user-membership uniqueness constraint, and enabling
  multi-org UX requires a replacement decision and its full contract (`decisions.md:173-174`).
- Existing memberships are preserved: do not delete them, rewrite them, or add a global constraint
  (`roadmap.md:224-237`; `coherence-audit.md:1023`).

## Caller matrix

### Ordinary creation and membership acquisition

| Path | Entry surface | Code | Creates org | Adds membership | Existing-membership guard | Session effect | Tests |
|---|---|---|---|---|---|---|---|
| HTML create | `POST /orgs/new/` | `OrgCreateView.form_valid` → `OrgCreateForm.save` (`views.py:326-341`, `forms.py:102-129`) | Yes, `is_personal=False` | Yes, acting user as `OWNER` | None | Writes `ACTIVE_ORG_SESSION_KEY` (`views.py:337`) | `test_views.py:37-196`; `test_billing_pricing_handoff.py:70-171` |
| JSON create | `POST /orgs/api/` | `OrgApiListCreateView.post` → the same `OrgCreateForm.save` (`views.py:438-465`) | Yes | Yes, `OWNER` | None | Writes `ACTIVE_ORG_SESSION_KEY` (`views.py:454`) | `test_views.py:2006-2092`; `test_billing_pricing_handoff.py:97-196` |
| Invitation accept | `GET /orgs/invitations/<token>/accept/` | `OrgInvitationAcceptView.accept_authenticated_invitation` (`_view_invitation.py:123-165`) | No | Yes, invited role, `get_or_create` | Same-org repeat is a no-op; no check of membership in another org | None in the view; redirects to the org detail path | `test_views.py:855-1169` |
| Solo personal org | any authenticated solo request; post-login redirect | `create_personal_for` (`managers.py:240-247`, creation `:197-238`; `middleware.py:168-170`) | Yes, `is_personal=True` | Yes, `OWNER` | Only an existing **personal** membership; a non-personal member is not detected | None; middleware sets `request.org` | `test_models.py:42-63`; `test_middleware.py:38-78` |
| Solo post-signup redirect | allauth signup | `post_signup_redirect` (`_redirects.py:99-102`) | Yes, via the same manager | Yes | None; a brand-new account normally has no membership | None | `test_redirects.py:33-52` |
| SaaS login/signup redirects | allauth login/signup | `_redirects.py:70-82`, `:104-109` | No | No | Routes to a pending invitation or `/orgs/new/`; never creates | None | `test_redirects.py:56-101`, `:123-211` |

`OrgCreateForm.save` is the only shared ordinary creation boundary. Both creation transports call
it, and it creates the organization, the `OWNER` membership, and dispatches
`organization_created` inside one `transaction.atomic()` (`forms.py:107-129`). It retries a
slug collision by suffixing the slug (`forms.py:49-59`, `:107-118`), not by refusing creation. No
per-user lock exists, so two concurrent first creations can each commit.

### Operator and sanctioned paths

| Path | Code | Creates org | Adds membership | Cardinality guard | Notes |
|---|---|---|---|---|---|
| Django admin: organization add | `OrganizationAdmin` (`admin.py:47-55`) | Yes | No | n/a | No `organization_created` dispatch from this path |
| Django admin: membership add | `OrganizationMembershipAdmin` (`admin.py:140-148`) | No | Yes, any user/org pair | None | Default admin add; no dedicated test found |
| `quickscale_orgs_create_site_org` | `management/commands/quickscale_orgs_create_site_org.py:46-76`, `:113-128` | Yes, idempotent by slug | No | n/a | Dispatches `organization_created` on creation |
| `quickscale_orgs_promote_to_saas` | `management/commands/quickscale_orgs_promote_to_saas.py:101-170` | No | No | n/a | Normalizes invalid/blank personal-org slugs by default; `--dry-run` only reports |
| `quickscale_orgs_purge_organization` | `management/commands/quickscale_orgs_purge_organization.py:168-745` | No | No | n/a | Destructive purge only |
| VIEW-AS | `debug_views.py:28-63`; `admin.py:61-89` | No | No | n/a | Separate debug session key; superuser only |
| System org | `Organization.objects.get_system_org` (`managers.py:92-145`) | Yes, singleton | No | n/a | Internal public-content owner |

### Read surfaces that assume multiple memberships

- `OrgListView` lists every organization the user belongs to (`_view_org_management.py:331-338`).
- `GET /orgs/api/` returns one bare page of the acting user's memberships, sized by
  `QUICKSCALE_ORGS_ORGANIZATIONS_PER_PAGE`; a page past the end answers `[]` (SA349).
- The React `OrgSwitcher` and `OrgListPage` consume the bare array, following every page before
  rendering, and expose the ordinary selection surfaces (below).

## First-onboarding, error, and session contract

### First onboarding (must survive SA348 (b) and (c))

- A SaaS user with no membership is routed to `/orgs/new/` after login or signup, unless a pending
  invitation wins (`_redirects.py:76-82`, `:104-109`).
- The first creation through either transport produces exactly one organization and one `OWNER`
  membership, dispatches `organization_created`, writes the active-org session key, and hands off
  to the billing pricing path when one is declared, otherwise to the canonical org detail path
  (`views.py:332-341`, `:438-465`, `:167-172`).
- Invitation acceptance can establish a user's first membership and redirects to the invited org's
  detail path (`_view_invitation.py:147-165`).
- Solo mode auto-creates the personal org at login, signup, or the first authenticated request
  (`_redirects.py:70-74`, `:99-102`; `middleware.py:168-170`) and exposes no ordinary
  organization-management routes; superuser VIEW-AS debug routes remain available
  (`organizations.md:559-560`; `debug_views.py:28-98`).
- Admin membership add, `create_site_org`, and VIEW-AS remain explicit operator paths; they are not
  ordinary onboarding.

### Error contract

Current responses:

| Transport | Solo mode | Anonymous | Invalid payload | Invalid name | Slug collision | Success |
|---|---|---|---|---|---|---|
| HTML `OrgCreateView` | 404 | login redirect | n/a | 200 re-render with field error (`forms.py:90-100`) | silently suffixed (`forms.py:107-118`) | 302 |
| JSON `OrgApiListCreateView` | 404 | 401 `not_authenticated` (`_api_views.py:85-87`) | 400 `non_field_errors` (`_api_views.py:99-106`) | 400 field map (`views.py:448-449`) | silently suffixed | 201 `{organization, next_url, billing_pricing_url}` |
| Invitation accept | 404 | login redirect | n/a | n/a | n/a | 410 terminal states; 403 email mismatch (`_view_invitation.py:99-121`, `:140-145`) |

For SA348 (b), a refusal of a second ordinary creation must be an explicit shaped refusal on both
transports (an HTML field/non-field error and a JSON 4xx error), must add no organization or
membership row, and must leave the session unchanged. It must not reuse the slug-collision retry or
silently redirect as success. The first-creation responses above remain valid.

### Session authority

Ordinary writers:

- `OrgCreateView.form_valid` (`views.py:337`).
- `OrgApiListCreateView.post` (`views.py:454`).
- `OrgDashboardView.get` (`_view_org_management.py:361-372`).

Operator writers: admin changelist selection persists the key through
`_persist_org_to_session` (`admin.py:206`); VIEW-AS uses `DEBUG_AS_ORG_SESSION_KEY`, not the
ordinary key (`_debug.py`, `middleware.py`).

The ordinary React selection surfaces do not write the session. `OrgSwitcher` performs a SPA
`navigate(buildOrgPath(slug))` (`OrgSwitcher.tsx:52-55`) and `OrgListPage` uses SPA `<Link>`
elements (`OrgListPage.tsx:86-91`). The detail JSON endpoint reads the URL-selected org but never
writes the session (`_api_views.py:109-141`). The middleware therefore keeps resolving the previous
org for flat blog/listings/CRM content.

Discovery risk for SA348 (c): in a generated SaaS React project, `/orgs/<slug>/` is reserved by
the host shell before the orgs module include (`runtime/urls.py:80-86`; orgs declares its SaaS
include in `url_includes`, which is post-home, `module.yml:305-312`). A document navigation to that
path renders `orgs_react_shell_view`, not `OrgDashboardView`. The tech audit's proposed fix — full
document navigation through the existing session-writing view (`tech-audit.md:408-410`) —
therefore needs a reachable session-writing route in the generated theme, a change to the shell
route, or another explicitly authorized selection path. This is decided in SA348 (c); it is not
decided here.

Contract for any retained selection: use full document navigation through a route that actually
writes the session before flat module access, keep a first selection with no session working, and
never treat a client-side org parameter as authority.

## Existing multiple-membership disposition

No live database was inspected. The schema (`models.py:155-160`), the single schema-only initial
migration, and fixtures show that the storage layer permits multiple memberships per user and that
the code paths above can create them. No migration creates membership rows. The repository cannot
establish how many such rows exist in any deployment.

Disposition for the remaining slices:

- Preserve every existing membership; do not delete, rewrite, or migrate it
  (`roadmap.md:224-237`; `coherence-audit.md:1023`).
- Do not add a global user-membership uniqueness constraint; keep pair uniqueness
  (`models.py:155-160`; `coherence-audit.md:1019`).
- SA348 (b) refuses only new ordinary creations at the shared mutation boundary. It does not
  rewrite existing rows and does not add a data conversion.
- SA348 (c) must refuse clearly when an existing multi-membership user's selection cannot be
  resolved. It must never silently choose another tenant or rewrite memberships
  (`roadmap.md:246-247`).
- Enabling multi-org UX later requires a replacement decision and an explicit-org contract; the
  current decision does not authorize either.

## Focused regression plan

### SA348 (b) — first-creation invariant

Owning tests, named before mutation:

- `quickscale_modules/orgs/tests/test_views.py`: first create through the HTML transport and through
  `POST /orgs/api/`; existing-member second create through both transports; assert one
  organization and one membership after a first create, no new rows plus a shaped refusal after a
  second create, and an unchanged session.
- A concurrency control (new `TransactionTestCase` in the orgs suite, or the closest existing
  harness): two concurrent first creates settle to exactly one membership; a read-then-create check
  alone is insufficient because `OrgCreateForm.save` holds no per-user lock.
- `quickscale_modules/orgs/tests/test_billing_pricing_handoff.py`: first-create redirect/session
  behavior stays intact after the guard.
- `quickscale_modules/orgs/tests/test_views.py` invitation cases: first acceptance still works and
  same-org re-acceptance stays idempotent with the existing role; pin the cross-org decision rather
  than changing it silently.
- `quickscale_modules/orgs/tests/test_models.py`: pair uniqueness remains; no global uniqueness is
  introduced.
- `quickscale_modules/orgs/tests/test_redirects.py` and `test_middleware.py`: solo personal-org
  idempotency and the SaaS login/signup routing stay intact.
- `quickscale_modules/orgs/tests/test_admin.py` and `test_create_site_org_command.py`: sanctioned
  operator paths remain explicit and are either covered or deliberately recorded as exempt.

Validation: `make test-integration MODULE=orgs` (PostgreSQL, provisioned by the suite) plus the
owning focused pytest runs during development.

### SA348 (c) — policy-aligned UI and session authority

- Remove ordinary switch/create controls from both `OrgSwitcher`/`Sidebar` and `OrgListPage` while
  retaining first-onboarding creation and operator VIEW-AS.
- Update the tests that currently pin the opposite behavior:
  `showcase_react/src/test/orgComponents.test.tsx:144-163`,
  `showcase_react/src/test/orgListPage.test.tsx:72-104`,
  `quickscale_core/tests/test_react_theme_integration.py:444` and `:1436`, and
  `quickscale_modules/orgs/tests/test_middleware.py:1293-1319`.
- Add browser/session coverage crossing the retained authorized selection into flat
  blog/listings/CRM content, plus a first selection with no active session
  (`tech-audit.md:410`).
- The reachable session-writing route is `orgs/<slug>/select/` (`OrgSelectView`): it resolves
the route membership, writes `ACTIVE_ORG_SESSION_KEY` and redirects to the organization page, so a
full document navigation reaches the session writer despite the shell reservation. The generated
theme opens workspaces through it with a document anchor.
- Validate with the generated theme's `pnpm test` lane and the React theme integration tests.

### Documentation and release notes

- Reconcile `organizations.md:149` ("one or more organizations") with the recorded one-org policy.
- Keep the historical `release-v0.86.0.md:14` note as history; do not treat it as current policy.
- Add a release note for the second-creation refusal and the removed ordinary controls when the
  behaviors land.
- Keep the roadmap consistency suite green:
  `poetry run pytest quickscale_core/tests/test_roadmap_consistency.py -q -o addopts= --no-cov`.

## Open decisions and risks

1. **Reachable session writer in the generated SaaS theme.** Decided in SA348 (c): the shell route
   shadowing above is bypassed by the module-owned `orgs/<slug>/select/` route, which writes the
   session and redirects. The generated theme links to it with a full document navigation.
2. **Cross-org invitation acceptance.** An ordinary member can gain a second membership through an
   invitation (`_view_invitation.py:147-154`). SA348 (b) owns ordinary creation, not invitation
   policy. Leave acceptance unchanged and pin it with tests, or extend the refusal under an
   explicit follow-up; do not change it silently.
3. **Admin membership add.** Superuser admin can add an arbitrary membership without a cardinality
   guard (`admin.py:140-148`). Recorded policy keeps operator rules separate; decide whether this
   remains sanctioned and add coverage, or guard it explicitly.
4. **Solo personal org for a non-personal member.** `create_personal_for` checks only an existing
   personal membership (`managers.py:147-156`), so a mixed or migrated solo deployment can mint a
   second membership. This is a solo-mode edge, not the ordinary SaaS creation boundary.
5. **Existing multi-membership data.** No live census was performed; preservation rules above apply
   until an operator decision says otherwise.
6. **Release note obligation.** Refusing formerly accepted second creations is an observable
   behavior change and needs release-note wording when (b) lands.
