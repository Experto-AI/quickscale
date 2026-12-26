# decisions.md

<!--
decisions.md — Authoritative Technical Policy Hub

WHAT THIS FILE IS: the repository-wide SSOT for rules, constraints, tie-breakers,
prohibitions, and technical document ownership. Every entry must be a statement
someone could *violate*.

WHAT BELONGS HERE: architectural decisions with their rationale; cross-cutting
implementation rules; explicit prohibitions; the document-ownership map.

WHAT DOES NOT: status reports and "current state" narrative (CHANGELOG.md);
workflow walkthroughs and examples (user_manual.md); timelines and open work
(roadmap.md); structure/spec detail owned by a narrow companion doc under
docs/technical/. If a statement can only become "out of date" rather than
"violated", it belongs in one of those.

TARGET AUDIENCE: Maintainers, core contributors, community package developers,
CI engineers.
-->

# Technical Decisions (Authoritative)

> **Related docs**: [Roadmap](roadmap.md) | [Glossary](../../GLOSSARY.md) | [Start Here](../../START_HERE.md)

**Purpose:** Repository-wide policy and tie-breaker hub for QuickScale architecture and development standards. Narrow companion docs under `docs/technical/` own the current implementation contract, validation policy, and structure references.

**Scope:** All first-party packages (core, CLI, themes, modules). Experto-AI and core contributors own these decisions.

**For what QuickScale currently ships** — CLI surface, feature matrix, runtime
pins, architecture boundaries — see
[implementation_contract.md](./implementation_contract.md). This file states the
rules that shipped surface must obey; it is not a description of it.

## Critical Rules

**Documentation Hierarchy:**
- ✅ decisions.md is authoritative and wins every conflict; [§ Document Responsibilities](#document-responsibilities) names the single owner of each other topic
- ✅ A change updates the owning document first, and decisions.md in the same change when policy, a tie-breaker or the ownership map changes
- ✅ Contributor engineering rules: `docs/contrib/rules.md`; stage guides: `docs/contrib/{plan,code,review,testing,debug}.md`
- ✅ `CHANGELOG.md` is the canonical release history index for all versions
- ✅ Release notes: `docs/releases/release-vX.XX.X.md` are the single public-facing release document for a version and may exist either as a clearly labeled release-prepared artifact before publish or as the linked note after tag/release publication
- ✅ Every public release note follows [publish_procedure.md §1.3.1](publish_procedure.md#131-release-note-format), including prepared artifacts awaiting manual publish
- ✅ Public release notes stay reader-facing and outcome-oriented; keep maintainer-only closeout detail in the release PR or active roadmap section instead of a second repository doc
- ✅ Unreleased or internal-only versions stay in `roadmap.md` and `CHANGELOG.md` until a maintainer intentionally prepares the single public release note for that version or publishes the tag/release
- ❌ Do not maintain separate implementation/review release docs or release-archive trees
- ❌ Never contradict decisions.md elsewhere

**Package README Policy:**
- ✅ First-party packages (`quickscale`, `quickscale_core`, `quickscale_cli`) MAY include a local `README.md`
- ✅ Package READMEs are informational context for package-specific installation and boundaries
- ✅ Root `README.md` and `docs/technical/decisions.md` remain authoritative when any wording differs
- ✅ `quickscale_modules/*` MUST have README.md (distributed as standalone)
- ❌ Never treat package README.md files as authoritative architecture, scope, or policy documents

## Architecture Decisions

### Module & Theme Architecture {#module-theme-architecture}

**Decision:** Modules and themes serve different purposes and use different
distribution mechanisms. Modules are ongoing runtime dependencies; themes are
one-time scaffolding.

<a id="integration-note-personal-toolkit-git-subtree"></a>
<a id="module-extraction-workflow"></a>

#### Modules — split-branch distribution

- ✅ Modules are developed on `main` in `quickscale_modules/`, published to mutable
  `splits/{module}-module` branches by the maintainer release tooling, sealed under
  identity-derived immutable version tags, and embedded by git subtree
- ✅ Users embed in an existing project via `quickscale plan --add [<module>]` —
  one named available module, or the interactive picker when the name is
  omitted — followed by a separate `quickscale apply`, and update via
  `quickscale update`
- ✅ **The default embed path consumes the immutable
  `splits/<module>-module/<version>` tag — never a moving branch or the
  working tree.** Split branches are producer-side publication artifacts; the
  identity-derived tag is the released module ref. This is why release
  ordering is mandatory; see §[Module Version Lockstep](release_gates_policy.md#module-version-lockstep)
  Rule 3.
- ✅ **An update proves the branch still carries the seal.** `quickscale update`
  resolves each module's `splits/<module>-module/<version>` tag for the running
  core and requires the canonical split branch tip to carry the same tree before
  the first pull; a missing tag or moved branch fails closed without mutating a
  module, and the update refreshes `poetry.lock` once after the set's dependency
  entries change. The release seal check fails when a published split branch tip
  no longer carries its tag's tree.
- ✅ **An update is one journaled module-set transaction.** `quickscale update`
  writes `.quickscale/update-journal.yml` with the pre-update commit, module
  targets, a durable phase (`prepared`, `mutating`, `finishing`, `committed`) and
  each tracked replacement's intended image before that replacement publishes; it writes
  `state.yml` once, commits the set once and clears only through that commit, a
  returned no-op or the resumed complete proof. Stages are transaction-owned under
  `.quickscale/update-staging/<transaction id>/`; a foreign stage, ambiguous
  bytes or a `committed` record whose proof fails keeps the journal. After a hard interruption the next update restores the
  transaction's tracking files to the recorded baseline, keeps every module
  already at its target, pulls the rest, and finalizes the set (clearing a stale
  `.quickscale/state.lock` first, as for any killed command), so it resumes to
  one coherent set instead of re-pulling an already merged split commit. The
  journal records each tracking file and module tree digest too; a resume refuses
  a commit or unrecorded change to a path it would restore, never overwriting
  later operator work.
  `quickscale apply`, `quickscale deploy railway` and `quickscale remove` refuse
  while the journal is pending. Apply and deploy repeat that check under the
  shared lock before any state write or remote dispatch, and deploy also refuses
  a pending apply ledger there; `quickscale update` refuses it under that lock.
- ✅ **A split tag becomes permanent at PyPI publication, not at push.** Before the
  core release for that version is published, `splits/<module>-module/<version>`
  has no external consumer, so a wrong tag is corrected by deleting it and
  resealing rather than by burning a version number. Seal → test → fix → delete
  the affected tags → reseal, until the release converges. Once the core tag is
  pushed and PyPI has the packages the version is permanent, and a defect is
  corrected by a new version. See §[Module Version Lockstep](release_gates_policy.md#module-version-lockstep) Rule 4 for
  the correction procedure; the pre-publication loop is the intended way to
  converge, not a failure path.
- ✅ Modules are runtime dependencies (in `INSTALLED_APPS`), theme-agnostic, and
  backend-weighted; users can contribute improvements back via
  `quickscale push --module <name>`
- ❌ Modules are never tightly coupled to a theme

Workflow examples: [user_manual.md §4.3](./user_manual.md#43-planapply-commands).
Branch and generated-project layouts:
[repository_layout.md](./repository_layout.md) and
[generated_project_structure.md](./generated_project_structure.md).

#### Themes — generator templates

- ✅ `showcase_react` (Django templates on the QuickScale UI kit, Tailwind 4,
  Alpine, htmx and React islands; TypeScript/pnpm build-time only) is the
  **sole** supported and configured theme; the plan/apply CLI offers no other
  theme selection
- ✅ Themes are copied once at generation time (Jinja2 rendering); the user owns
  the generated code completely
- ✅ Any desired/state/recovery reference to `showcase_html` — or any other
  non-React theme — MUST fail closed before operational side effects
- ✅ Module releases MAY extend managed backend/runtime surfaces in existing
  projects, but newly scaffolded theme-owned routes, navigation, registries, and
  page source are guaranteed only on fresh generation or explicit manual adoption
- ❌ No embed/update path for themes — apply performs no automatic rewrite of
  user-owned files
- ❌ Vertical themes (CRM and similar) are not part of the shipped generator
  surface until a release note and this file explicitly add them
- Transition: the templates-first migration release (§[Frontend Rendering Decisions](#frontend-rendering-decisions))
  is in progress: the SPA is retired, the island convention and dark mode landed, and the drift
  guard follows; the naming release then renames `showcase_react` to `standard` ("QuickScale UI").

Theme-owned fresh-generation scaffolding is enumerated in
[generated_project_structure.md §React Starter Output](./generated_project_structure.md#react-starter-output);
existing projects adopt equivalents manually; social transport stays theme-agnostic.

The approved frontend stack (2026-11-07, §[Frontend Rendering Decisions](#frontend-rendering-decisions)):
Django templates on `quickscale_ui`, Tailwind 4, htmx, Alpine.js (CSP build), django-vite, Vite, pnpm,
TypeScript, React 19+ and shadcn/ui inside islands only, Vitest, Playwright, ESLint + Prettier.
React Router, TanStack Query, Zustand, and React Hook Form + Zod left with the SPA. Shipped pins are in
[implementation_contract.md §Runtime Pins](./implementation_contract.md#runtime-pins-and-constraints).
Adding or swapping a frontend dependency requires a decision entry here.

#### Starter surface: billing and teams

- ✅ Generated starter output surfaces billing through its module-owned Django
  pages. QuickScale does not generate a starter-owned billing SPA page and does
  not rewrite existing project files to adopt billing
- ✅ Billing SPA entry points (dashboard cards, sidebar navigation,
  `modulePaths.billing`, org-dashboard links) are not restored: the SPA is retired,
  and billing keeps its Django pages
- ❌ Teams routes, flags, dashboard cards, and navigation stay excluded until
  teams ships as a valid public `quickscale plan` / `quickscale.yml` /
  `quickscale apply` selection

**Teams tie-breaker:** `teams` is not a shipped module and nothing is committed: no timeline,
kickoff date, or planning note. An [arch-audit.md](../others/arch-audit.md) finding keyed to a
"teams kickoff" is open-ended and deferred until a scheduling decision is recorded here; the rule
survives audit regeneration by trigger, not by finding ID.

#### Multi-org membership and org-switch

- ✅ Regular SaaS users belong to **exactly one** organization
- ✅ The server session (`ACTIVE_ORG_SESSION_KEY`) is the sole authority for org
  resolution for regular users
- ✅ VIEW-AS (superuser-only session override) is the sole path for operator
  org-scope debugging
- ❌ No org switcher in the user-facing UI
- ❌ No explicit-org API contract or session-sync endpoint — a client-side org
  parameter alongside a server-resolved session is a dual-authority defect

Future multi-org membership is not precluded, but requires revisiting this
decision and implementing the explicit-org API contract at that time.

Design detail: [organizations.md](./organizations.md). Isolation rules:
§[Multi-tenant SaaS Architecture](#multitenant-saas-architecture).

---

### Split-Facade Seams {#split-facade-seams}

**Rule:** A test's seam is the module that defines the name (or an injected collaborator),
never the re-export path. A private module (`_<name>.py`) imports the sibling modules that
define its collaborators and never imports a facade of its own distribution. A facade imports
its private siblings one way and re-exports public names only.

- ✅ `patch("<defining-module>.X")`; a private module resolves each collaborator at call time
  through the module that defines it, and a facade keeps its public import paths by
  re-exporting public names (`X as X`) from its private siblings.
- ❌ A `_<name>.py` module importing a facade of its own distribution — the CLI command and
  utility facades, `dr_engine`, and billing included; a private or incidental name in a
  facade's re-export block or in a facade-surface test's expected set.
- Enforcement: `scripts/check_split_facade_imports.py` (registered gate
  `check-split-facade-imports`) derives its scope from the layout — every package under a
  first-party distribution's `src/` tree carrying a `_*.py` module — and rejects a private
  module importing a facade module of its distribution, or a name that facade does not define
  itself; the CLI split facades (`quickscale_cli/tests/test_split_facade_surfaces.py`) and
  billing `services` (`test_services_facade_surface.py`) each carry a surface test that pins
  public names only.

---

<a id="frontend-rendering-decisions"></a>
### Frontend Rendering Decisions

Rewritten 2026-11-07: replaces the React-first split. Rationale and the options weighed:
[shared-design-system.md](../planning/shared-design-system.md). Component and island rules:
[design_system.md](design_system.md) (round 10: accessibility, scanning, island data, nav).
The retired React SPA pages were known gaps; the retirement removed them.

**Decision 1 — Templates first.** Every page, public and logged-in, is a Django template built
on the `quickscale_ui` kit. Interactivity climbs a ladder and stops at the first step that fits:
template; then htmx and Alpine.js; then a React island for one widget; then a screen island for a
region that is an app.

- ✅ A new page is a Django template view that calls module services
  (§[Module Implementation Requirements](module_architecture.md#module-implementation-checklist)).
- ✅ React runs only inside islands: custom elements in light DOM, loaded per page.
- ✅ Logged-in pages carry `noindex`; navigation is ordinary page loads, never `hx-boost`.
- ❌ A new React SPA page, a client-side router, or a SPA catch-all route.
- ❌ A second component source for templates beside `quickscale_ui`.

**Decision 2 — Public pages are complete HTML on the first response.** Django renders the full
page per request from live data: body, title, description, canonical link, Open Graph tags, and
JSON-LD, through one head partial. Sitemaps and `robots.txt` are Django views. Head data contract: [design_system.md](design_system.md#pages-and-seo).

- ✅ Content is correct in previews and crawls the moment it is published, with no rebuild.
- ✅ Unmatched URLs and unpublished objects return a real 404; a renamed slug returns a 301.
- ✅ Text meant to rank is rendered by the template, never only by an island.
- ❌ A build-time or runtime React render (Vite SSR, prerender, a Node process, or a headless
  browser); a committed content snapshot; a crawler-only document chosen by user-agent detection.

**Decision 3 — Server HTML is the page; JS fails loudly (2026-11-09).** Public pages carry
content, links and filter/pagination URLs in the server-rendered HTML; no page carries a no-JS
widget fallback. JavaScript failures are detected in CI and production instead. Rules:
[design_system.md](design_system.md#htmx).

- ✅ Every htmx response follows the one rulebook in `quickscale_ui`.
- ❌ A widget fallback, or an htmx or island error that fails silently.

**Options considered:**

| Option | Why not chosen |
|---|---|
| React SPA with a Django-filled head and crawler summary (the 2026 React-first decision) | The body is empty until JavaScript runs; Django and React pages drift apart in look |
| Prerender the React pages at build time | No database at build, so content is stale until a rebuild and redeploy |
| Runtime React SSR in a Node renderer | Adds a Node runtime to a Python-only deployment |
| Headless-browser or bot prerendering | A browser runtime or external service in production; serves crawlers a different document |
| React SPA kept for logged-in pages only | Two stacks and two headers |
| Django templates on one owned kit, React islands only (chosen) | Real HTML on every response, live data, one design source, no Node at runtime |

**Related docs:** [frontend.md](frontend.md) | [design_system.md](design_system.md) | [roadmap.md](./roadmap.md)

---

## Authoritative Policies

**Settings Inheritance:**
- ✅ Current generated projects: Standalone `settings.py` (no automatic inheritance from quickscale_core)
- ✅ Generated settings import the versioned `quickscale_core.runtime.settings` facade for executable runtime contracts — a library import, not settings inheritance
- ✅ Optional: Manual inheritance after git subtree embed (advanced users)
- ❌ NO automatic settings inheritance in generated projects

**Packaging (All QuickScale Packages):**
- ✅ Poetry package manager
- ✅ Root-level pyproject.toml + poetry.lock (required); per-module `poetry.lock` files are not supported (monorepo root is the single resolution source)
- ✅ src/ layout (prevents accidental imports)
- ✅ Use ./scripts/install_global.sh for Poetry-built user installs
- ❌ NO requirements.txt generation
- ❌ NO setup.py files
- ❌ NO direct system-Python pip install flows (`pip install --user`, `--break-system-packages`, etc.)

**Development Tools:**
- ✅ Ruff: Format + lint (replaces Black + Flake8)
- ✅ MyPy: Type checking (strict mode)
- ✅ pytest + pytest-django: Testing
- ✅ pytest-cov: Coverage reporting
- ❌ NO Black (use Ruff format)
- ❌ NO Flake8 (use Ruff check)

**Database Policy (Breaking):**
- ✅ PostgreSQL-only — dev, CI testing, and production; no exceptions
- ✅ `DATABASE_URL` is required for local DB configuration
- ❌ SQLite is prohibited for any purpose, **including test databases** — `django.db.backends.sqlite3` in any `tests/settings.py` is a policy violation
- ❌ `skipif(not postgres)` / `QUICKSCALE_TEST_DB` env-var guards on isolation tests are prohibited — isolation tests must run against PostgreSQL unconditionally; a job that cannot provision Postgres is misconfigured, not a valid reason to skip
- ❌ No backward compatibility layer, migration shim, or fallback mode for SQLite-based setups

**Validation and Automation Entry Points:** See [validation_policy.md](./validation_policy.md#repository-command-reference) for the authoritative repository command baseline and assistant guidance, and [§Validation Tiers](./validation_policy.md#validation-tiers) for which of those commands a given change owes.

**Security gate tooling:**
- ✅ Dependency vulnerability scanning uses Trivy v0.74.0 against the single
  committed root Poetry lockfile (which resolves core, CLI, and modules through
  path dependencies), including development dependencies
- ✅ Static security analysis uses Bandit 1.9.4 over maintained first-party Python
  source with the focused category contract and reviewed suppression ledger
- ✅ Native Trivy acquisition supports Linux x86_64/arm64 and macOS
  x86_64/arm64; Windows contributors use WSL. Every release asset is bound to
  the official v0.74.0 manifest SHA-256 before safe extraction
- ❌ A missing tool, unsupported native host, stale vulnerability database,
  checksum mismatch, unsafe archive, or malformed scanner result must fail the
  gate; security checks never silently skip

### Module-Specific Architecture Decisions {#module-specific-architecture}

#### Blog Module — Custom Django Implementation

**Decision:** The blog module is a custom Django implementation, not a wrapper
around an existing blogging package.

**Rejected (do not re-introduce):**
- ❌ **Wagtail** — a full CMS with 50+ dependencies; contradicts QuickScale's lightweight philosophy
- ❌ **django-blog-zinnia** — unmaintained (last release 2016), incompatible with Django 4.x+
- ❌ **Puput** — Wagtail-based, so it inherits Wagtail's complexity

**SEO (2026-11-07):** the blog's public pages provide their title, description, canonical
link, Open Graph tags, and `BlogPosting` JSON-LD through the shared head partial, as
§[Frontend Rendering Decisions](#frontend-rendering-decisions) Decision 2 requires.

**Scope boundary:** comments, related-posts algorithms, and scheduled publishing are
deliberately **out of scope** — users
reach for a third party (Disqus/Commento, django-celery-beat). Adding any of them
to the module requires a decision entry here.

---

#### Disaster Recovery Decisions

**Rule:** [decisions-recovery.md](decisions-recovery.md) owns the DR engine boundary, the backup
artifact format, the disaster recovery policy and interrupted restore recovery.
<a id="disaster-recovery-engine-boundary-contract-f5--m10"></a><a id="backup-artifact-format-f5--m10"></a>

---

## Document Responsibilities

This is the only document-ownership map. Every fact has one owner, and other documents link to
the owner instead of restating it. **A** = authoritative: rules are binding and are written as
MUST / MUST NOT (enforced by `quickscale_core/tests/test_doc_phrasing.py`).

| Document | Owns | |
|---|---|---|
| decisions.md | repo-wide policy, tie-breakers, prohibitions, this map | **A** |
| decisions-test-commons.md | test-commons ownership: org-context runtime helpers and cross-module test plumbing | **A** |
| decisions-recovery.md | DR engine boundary, backup artifact format, disaster recovery policy, interrupted restore recovery | **A** |
| decisions-tenancy.md | multi-tenant SaaS architecture, runtime-role RLS enforcement, isolation rules, VIEW-AS contract | **A** |
| decisions-upgrades.md | module migration freeze, ownership zones and contract seams, contract step identity, website migration path, beta-site verification scope | **A** |
| implementation_contract.md | shipped contract, feature matrix, CLI surface | **A** |
| module_architecture.md | plan/apply state rules, module config, manifest, derivation, wiring, implementation requirements, inventory and presence states | **A** |
| module_conventions.md | numbered module conventions (rules 1–53) | **A** |
| design_system.md | UI kit, template component rules, island rules | **A** |
| release_gates_policy.md | module version lockstep, gate coverage and budget, quality and file-size thresholds | **A** |
| validation_policy.md | validation entrypoints and tiers, candidate integration, coverage, E2E | **A** |
| generated_project_structure.md | generated-project layout, artifact placement, generation guardrails | **A** |
| repository_layout.md | maintainer-repo layout, naming/import matrix | **A** |
| module-extension.md | module extension contract, module-authoring checklist | **A** |
| generated_file_ownership.md | website-migration generated-file ownership rules and `INTENTIONALLY_UNMANAGED` inventory | **A** |
| project_migration_procedure.md | project migration procedure: binding rules, route choice, phases as steps, slicing and review, edge cases, gap ledger, checklist | **A** |
| publish_procedure.md | pre-publish gate, ordered release phases, release-note format, closeout attestation | **A** |
| ai_hydration_topology.md | `adaptive.rules.md` include graph and its change rules | **A** |
| GLOSSARY.md | terminology | **A** |
| docs/contrib/rules.md | contributor engineering rules | **A** |
| plan-apply-system.md | plan/apply schemas, state, execution order | |
| quality_tools.md | quality analyzers, threshold gate spec | |
| versioning.md | `VERSION` single source and propagation | |
| user_manual.md | CLI workflows and worked examples | |
| development.md | contributor environment and repository commands | |
| docker_workflows.md | Docker configuration and auto-start in generated projects | |
| docs/deployment/railway*.md | Railway deployment, operations, config as code, troubleshooting | |
| docs/overview/positioning.md | positioning, comparison, commercial use | |
| roadmap.md | open work; its scheduling table is canonical for tracks, dependencies, next actions. Completed work moves to CHANGELOG.md | |
| CHANGELOG.md | release history, one entry per version | |
| docs/releases/ | one public note per version | |
| docs/others/*-audit.md | open findings only; finding numbers are pass-local and MUST NOT be cited elsewhere | |
| ai_context.md | derived AI baseline; on conflict the owner above wins | |
| README.md | overview, quick start, package table; wins over package READMEs | |
| START_HERE.md, docs/index.md | navigation | |
| package and module README.md | package-local install and surface; never contradicts an **A** doc | |

**Split rule:** When decisions.md nears its line cap ([rules.md 8.7](../contrib/rules.md#8-documentation)), one self-contained domain cluster moves to a `decisions-<domain>.md` companion, registered **A** here and in `docs/index.md`. The moved heading stays as a stub that names the owner and keeps the original anchors. Cross-cutting rules (Critical Rules, core principles, Fail-Hard, Operating Scale, Prohibitions and this map) MUST stay in decisions.md.

**Rule:** Update the narrow owner first when changing its slice. Update decisions.md in the same change when the repository-wide ownership map, policy, or tie-breakers change.

Other documents link to the roadmap scheduling table instead of repeating queue counts, lane readiness, or dependency prose. Consistency tests validate structural
contracts such as task coverage, legal tracks, and valid dependencies; they must
not hardcode current-status narrative wording. Keep durable execution rules in
[validation_policy.md](validation_policy.md#candidate-review-and-integration),
and historical reviews and scheduling decisions in CHANGELOG.md.

### Release scope safeguards

- ❌ `quickscale_devtools` in the public publish package list; it is maintainer-internal.
- ✅ A watchlist finding is acted on only when its trigger fires, or by an explicitly scoped,
  trigger-independent ticket.
- ✅ New scope requires its own ticket; it never expands an existing delivery.

## Unit/Integration Gate Split

**Rule:** The test suite is split into two independent gates — a DB-free unit gate
and a PostgreSQL 18 integration gate.

- ✅ The unit gate (`make test-unit`) covers core + CLI + the UI kit only and
  requires no PostgreSQL and no special database role
- ✅ The integration gate (`make test-integration`) runs module suites against a
  restricted `NOBYPASSRLS NOSUPERUSER` role, in both `ci.yml` and `publish.yml`,
  with the RLS boot guard active — that restricted role *is* the tenant-isolation
  coverage. Each tenant module's `tests/settings.py` defaults to that role; `QS_<MODULE>_DB_USER` overrides it.
- ✅ `QS_ALLOW_BYPASSRLS=1` is set explicitly per-suite by a developer when
  a BYPASSRLS-dependent test needs it
- ✅ Known restricted-role failures are quarantined **individually against a
  ticket**; quarantined entries are excluded from the exit code and coverage mean
- ❌ No blanket `QS_ALLOW_BYPASSRLS=1` export on the unit path
- ❌ Non-quarantined module-suite regressions never pass the gate

Gate scopes, make targets, and role grants:
[validation_policy.md §Testing Standards](./validation_policy.md#testing-standards).
Which gate a given change owes is decided by tier, not by habit:
[validation_policy.md §Validation Tiers](./validation_policy.md#validation-tiers).

## Operational Decisions

**Core Principles:**
- ✅ Starting points over complete solutions (customize for business needs)
- ✅ Creation-time assembly (NO runtime dynamic loading)
- ✅ Standard Django architecture (app_label namespacing, standard migrations)
- ✅ Separate CLI package (independent release cadence from core)
- ✅ src/ layout (prevents import errors during testing/building)
- ✅ Direct imports (NO DI frameworks or service registries)
- ✅ Single providers at the product policy layer (Stripe payments, Resend email)
- ✅ Django email delivery for notifications uses `django-anymail` as the approved delivery layer with Resend as the current first-class provider
- ✅ Version pinning (predictable compatibility for Django foundations)
- ✅ **Fail hard** — every configuration error, missing dependency, and invalid runtime state raises an explicit exception; no silent fallbacks, no graceful degradation (see §fail-hard-principle below)

---

### Generated Production Deployment Contract {#generated-production-deployment-contract}

**Rule:** Railway is the sole supported production path unless an operator decision recorded here replaces it; the generated artifact (pre-deploy migrations, `/ready/` readiness, `/healthcheck/` liveness, media refusal) is in [Generated Project Structure](./generated_project_structure.md#generated-production-deployment-contract).

**Railway settings source:** The project contract's typed `railway` values are the one source of the service instance's start command, pre-deploy command, readiness path and timeout, and restart policy; fresh generations render them into the user-owned `.railway/railway.py` Python IaC file (one named partial, variables unmanaged), and `quickscale deploy railway` applies that file through `railway config plan`/`apply`, refuses any plan that destroys an undeclared resource, and only then deploys. Generated projects emit no `railway.json`/`railway.toml`, and a root legacy file is refused. **Retired contract step:** The declared `sa321-production-deploy-contract` step is removed; a project that recorded it keeps an inert id because the shipped checks iterate the currently declared steps, so an absent recorded id is neither drift nor a refusal and no deletion-based retirement is added; a replaced witness instead stays declared under its old id and is named by its successor's `supersedes` field.

### Launcher One-Shot Command-Env Contract {#launcher-one-shot-command-env-contract}

**Rule:** Generated project startup scripts
and settings use two mutually exclusive one-shot environment variables to
select the database connection and bootstrap mode. These variables are always
set as inline command prefixes — never as persistent environment configuration.

**Design:**

1. **``QS_PRIVILEGED_COMMAND``** — Privileged DB operations that
   require the superuser ``DATABASE_URL`` (``migrate`` and
   ``createcachetable``).
   The launcher sets this as an inline prefix *and* blanks
   ``QS_RUNTIME_DB_URL=""`` so the superuser role is used for schema
   changes (the runtime role has ``NOSUPERUSER``/``NOBYPASSRLS`` and cannot
   run DDL).

2. **``QS_NON_DB_COMMAND``** — DB-free bootstrap operations
   (``collectstatic``, ``compilemessages``) that do not need a live
   ``DATABASE_URL``. ``production.py`` supplies a dummy ``postgresql://``
   URL when ``DATABASE_URL`` is unset, keeping the process importable
   without a real database connection.

**Rules:**

- ✅ Both variables are one-shot inline prefixes only (e.g.,
  ``QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" python manage.py migrate``).
  They are never exported, never set in ``.env``, never written to
  ``docker-compose.yml`` ``environment:`` blocks, never documented as
  persistent configuration, and never checked into version control.
- ✅ They are mutually exclusive — the ``production.py`` seam raises
  ``ValueError`` if both are set simultaneously.
- ✅ ``QS_PRIVILEGED_COMMAND`` requires ``QS_RUNTIME_DB_URL=""``
  (explicitly blank); omitting it raises ``ValueError``.
- ✅ ``QS_NON_DB_COMMAND`` does not require a real ``DATABASE_URL``;
  a dummy URL is substituted when ``DATABASE_URL`` is absent.
- ✅ The default serving path (neither command var set) uses
  ``QS_RUNTIME_DB_URL`` when present, or raises ``ValueError`` (fail-closed).

**Implementation surface:**

| Variable | Values | Set by | Connection selected |
|---|---|---|---|
| ``QS_PRIVILEGED_COMMAND`` | ``migrate``, ``createcachetable`` | ``predeploy.sh`` / ``quickscale manage`` (inline prefix) | ``DATABASE_URL`` (superuser) |
| ``QS_NON_DB_COMMAND`` | ``collectstatic``, ``compilemessages`` | ``Dockerfile`` build step (inline prefix) | Dummy ``postgresql://`` URL |

The sanctioned privileged set is exactly the two Django built-ins above. The
runtime privilege module owns the set and the process-mode classification; the
settings facade, the organizations boot guard, the CLI and the migration tooling
import that owner, and the launcher names the commands it selects. The refusal
stays fail-closed at each enforcement point.

**Related:** [Fail-Hard Principle](#fail-hard-principle) (the mutual-exclusion
check and missing-arg validation follow fail-hard); [Multi-tenant SaaS
§RLS enforcement rule](#multitenant-saas-architecture) (the runtime role's
``NOSUPERUSER``/``NOBYPASSRLS`` is the reason privileged commands need the
superuser ``DATABASE_URL``).

---

### Runtime Settings Facade (Public API) {#runtime-settings-facade}

**Rule:** `quickscale_core.runtime.settings` is the public import
path for the executable runtime contracts shared by generated settings and
launchers. It exports the client-identity and correlation-id middleware, the
trusted-proxy derivation, the DRF composition, the
privileged-command/runtime-database selection, the production SECRET_KEY guard,
the structured-logging helpers, and the canonical-origin reader and
middleware. `quickscale_core.runtime` exports `absolute_public_url`.

**Why:** generated settings are user-owned and never upgraded; one facade ships every contract fix through the `quickscale-core` lockstep pin.

**Rules:**
- ✅ Generated `settings/base.py` and `settings/production.py` import the
  facade and keep only user configuration: `base.py` composes `REST_FRAMEWORK`
  through `compose_rest_framework()` instead of declaring DRF defaults inline.
- ✅ Every generated project declares the bounded `quickscale-core` lockstep
  pin (`>=X.Y.0,<X.(Y+1).0`) in its `pyproject.toml`, including zero-module
  projects.
- ✅ The runtime privilege module holds the one privileged-command set; the
  settings facade re-exports it as `KNOWN_PRIVILEGED_COMMANDS` in place of the
  retired template copy.
- ✅ The website-migration tool checks that effective settings select their
  database through `resolve_runtime_database_url`: it rewrites a recognized
  pre-facade block onto the facade and refuses an unrecognized inline copy of
  the contract.
- ❌ No generated settings module re-declares the contract inline.
- ✅ An empty `QS_SITE_BASE_URL` changes no URL and redirects nothing. A set
  value MUST be one HTTP(S) origin without a path, query, fragment, or
  credentials; `site_base_url(config, default="")` refuses every other value
  at settings import and normalizes one trailing slash, host case, and a
  default port.
- ✅ `CanonicalHostMiddleware` sits after `SecurityMiddleware` and before the
  CSP middleware and WhiteNoise. It redirects only the exact `www`
  counterpart of the configured origin, in both directions, on GET and HEAD
  with a 301 to the configured origin keeping path and query and
  `Cache-Control: max-age=3600`. In production, `SecurityMiddleware`'s HTTPS
  redirect runs first when `SECURE_SSL_REDIRECT` is on, so a plaintext
  counterpart request takes the same-host HTTPS redirect before the
  canonical redirect. It MUST NOT build the target from the Host
  header, and every other method, probe path, and host MUST pass through
  untouched, with a disallowed host reaching Django's existing 400.
- ✅ Functional URLs (billing returns and invitations) stay on the request
  host. Seeding the Sites row from `QS_SITE_BASE_URL` is deferred.

**Adoption:** existing projects adopt the facade through the declared
generated-project contract step. The canonical-origin step's proof is a live
`site_base_url` call through the facade (`package_call`); its text names the
middleware line and position and the home page canonical the proof cannot
see, and requires both hostnames (configured origin and redirecting
counterpart) in `ALLOWED_HOSTS` and only the redirecting counterpart off
webhook and OAuth callback URLs, with browser callbacks on the host holding
their session.

---

### ImproperlyConfigured Exception Identity {#improperlyconfigured-exception-identity}

**Decision:** QuickScale's shared contract layer
(``quickscale_core.contracts``) defines its own
:class:`~quickscale_core.contracts.module_discovery.ImproperlyConfigured`
exception, decoupled from Django's ``django.core.exceptions.ImproperlyConfigured``.

Two same-named ``ImproperlyConfigured`` classes coexist — one in the contracts
layer and one in Django's module-runtime layer. Catchers and raisers must choose
the correct import:

- **Contracts-layer catchers** (code in ``quickscale_core.contracts`` or
  code that catches exceptions from contract-layer APIs) import
  ``quickscale_core.contracts.module_discovery.ImproperlyConfigured``.
- **Django-runtime catchers** (generated-project settings, module
  ``AppConfig.ready()`` code, standard Django startup paths) import
  ``django.core.exceptions.ImproperlyConfigured``.

Importing the wrong class will silently fail to catch the intended exception,
causing an unhandled crash instead of graceful handling. This is a documented
identity-split — not a refactoring opportunity to consolidate into one shared
alias.

---

### Fail-Hard Principle {#fail-hard-principle}

**Rule:** Every configuration error, missing required dependency, or invalid runtime state must raise an explicit, descriptive exception immediately. Silent fallbacks, best-effort defaults, and graceful degradation are prohibited in the generator, CLI, and manifest stack.

**What this means concretely:**
- ✅ Raise `ImproperlyConfigured`, `ValueError`, `RuntimeError`, or `SystemExit` on invalid config — never substitute a default
- ✅ Raise immediately when a required adapter, path, or resource cannot be located — do not attempt to continue with a substitute
- ✅ Surface the root cause in the error message so the operator knows exactly what to fix
- ✅ Fail at startup / import time — not at first use — so configuration problems are visible immediately
- ❌ No `except Exception: pass` or `except ImportError: pass` in configuration, setup, or discovery paths
- ❌ No "best-effort defaults" when a required path or resource cannot be found
- ❌ No silent fallback chains (try A → try B → silently return something)
- ❌ No backward-compat shims or read-through legacy imports, unless explicitly documented below with a bounded exception and a sunset plan

**Scope:** Applies to the generator/CLI setup, manifest adapter resolution, module discovery, configuration loading, and Django app startup. Does **not** apply to domain logic inside generated projects (which are user-owned code) or to DR recovery orchestration (which is intentionally error-recovery context — fallback artifacts and remote restoration are by design).

**Global constraint that reinforces this:** No existing users, no migration path, no backward compatibility — every change is a clean break. The fail-hard principle is the runtime expression of this constraint: if something is misconfigured it must be fixed, not silently worked around.

**Documented exceptions** (each requires explicit justification in the code comment, a `# F-EXCEPTION: <tag>` label, and removal when the condition no longer applies):

| Tag | Location | Justification | Sunset |
|-----|----------|---------------|--------|
| F12.2 | `project_state.py:_read_through_import_legacy()` and `materialize_authoritative_state()`; `remove_command.py:_load_legacy_tracking()` and `_removal_targets()` (legacy `config.yml` / `file_hashes.yml` compatibility paths) | One-time compatibility window: projects predating the consolidated `state.yml` format may still depend on legacy `config.yml` / `file_hashes.yml` data while consolidated `state.yml` becomes authoritative. `project_state.py` logs-and-skips stale legacy import failures so consolidation is not blocked; `remove_command.py` still consults and snapshots legacy `config.yml` so rollback-safe module removal can preserve compatibility tracking during the same sunset window. Does NOT cover `_load_managed_file_records_for_drift()` — its legacy `file_hashes.yml` fallback is a drift-detection design choice, not a compatibility path. | Remove once the consolidated state format has been deployed for two full releases with no known pre-consolidation projects in active use. |

**Known violations:** tracked in [tech-audit.md](../others/tech-audit.md), the SSOT for found-not-yet-fixed fail-hard violations. Remediated findings are dropped from that file and closed out in CHANGELOG.md.

---

### Operating Scale {#operating-scale}

**Rule:** QuickScale is built for one owner or a small coordinated team per project. Interruption and concurrency hardening is sized to that model: one operator runs one lifecycle command (apply, update, remove, deploy, backup, prune, pin, restore, website migration) on a project at a time, and the project serves from one web service. A scenario outside the model is a documented known limit, not a defect.

**Still required:**
- ✅ Concurrency among end users of the web service: simultaneous requests, double submits, provider webhook retries, bots
- ✅ An interrupted command (Ctrl+C, crash, killed process, failed deploy) fails loudly and never silently corrupts or deletes the only recoverable copy of data; the next run detects the leftover state and continues, or refuses and names the manual recovery step
- ✅ Automation QuickScale enables by default (scheduled retention, cron jobs) is an actor; "suspend it before X" in operator guidance is a valid answer

**Out of scope (known limit, never a closure criterion or blocking review finding):**
- ❌ Two operators, or two lifecycle commands, running at the same time on one project
- ❌ Stale writers: a paused or killed process resuming after its lock or lease expired, rival appenders, a child process outliving its killed parent, out-of-order replicas
- ❌ Automatic resume, journals, fencing tokens or leases whose only purpose is letting an interrupted operator command continue itself; a refusal plus a manual step suffices
- ❌ Chained failures (interrupt, partial cleanup, interrupt again, then restore an older point)

Safeguards already shipped stay; the rule stops new ones justified only by an out-of-scope scenario. Data-loss invariants (immutable backups, never deleting the only recoverable copy) are unchanged.

**Revisit trigger:** a second web replica or background worker, operators outside the coordinated team (agency, client or support staff), or an incident the rule ruled out. Widening the model is a user decision recorded here.

**Applies to:** roadmap tickets and their Threat model lines, Adaptive plans and reviews, and the architecture, technical and coherence audits (a finding that needs an out-of-scope actor is scored unreachable and listed as a known limit).

---

### Database Access {#database-access}

**Rule:** Application and module code uses the Django ORM first, Django's `connection.cursor()` when the ORM is not enough, and never `psycopg2.connect()`.

- ✅ **Django ORM** — the default for every read and write.
- ✅ **`connection.cursor()`** — only when the ORM cannot express the operation (RLS policies, session settings, PostgreSQL locks, catalog queries) or a measured query is too slow. Pass values as query parameters, never by string interpolation. Migrations run their SQL through `schema_editor`.
- ❌ **`psycopg2.connect()`** in application or module runtime code.

**Why:** Django's connection carries the active transaction and the current-organization setting that RLS policies read. A separate connection has neither: under the restricted runtime role its tenant queries lose their organization scope, and under a role that bypasses RLS they reach every tenant's rows.

**Exceptions:** operations tooling that needs its own connection, database or role — currently core's `dr_engine` and the generated `predeploy.sh` — and tests that need a separate role or session. One named direct session remains in `dr_engine`: `_catalog_boundary._lease_reaches_same_catalog` opens a bounded autocommit, read-only session from the candidate catalog settings only to prove that an alias endpoint reaches the catalog whose maintenance lease is already held — it matches the held backend pid, advisory-lock key and private session marker in `pg_locks`/`pg_stat_activity` and fails closed (no lease reuse) on any error, within an enforced 10-second client-side deadline. the backups persistence provider's `owner_point_is_live` opens a bounded autocommit, read-only session (a 10-second client-side deadline) from the resolved source settings only to prove, under the held source lease, that the matching snapshot and its dump (or artifact and its linked snapshot) are still live in the owning catalog before a cross-catalog restore materializes shared storage; it fails closed on any error.

---

### JSON API Endpoint Base Contract {#json-api-endpoint-base-contract}

**Rule:** Every authed, state-changing JSON endpoint subclasses one of exactly two sanctioned bases. There is no third permanent option.

- ✅ **DRF baseline** (`rest_framework.views.APIView` with core's `QuickscaleSessionAuthentication` for automated CSRF enforcement; permission class per endpoint) — the default for any new JSON endpoint that does not need organization-role scoping. `IsAuthenticated` is the default for endpoints where all requests require an authenticated user; `AllowAny` marks only an explicitly public endpoint, and a view that needs the caller authenticated (or holding an organization role) declares that in `permission_classes`, never `AllowAny` plus a hand-written check (rule 19). Used by billing, CRM, and forms.
- ✅ **`OrgApiBaseView`** — for endpoints that need organization-role/membership scoping specifically. Chosen as a second sanctioned base rather than reimplementing org-role checks as a DRF permission class, because that logic is tenant-isolation-adjacent (see §multitenant-saas-architecture) and rewriting working, tested code for stylistic consistency alone carries regression risk for no user-visible benefit.
- ❌ A plain-`View` + `@csrf_exempt` + manual `_enforce_csrf()` idiom is not a third sanctioned option and is not grandfathered as legacy — this project removes workarounds rather than permanently tolerating them alongside the sanctioned shape.
- ✅ **Signature-verified webhooks** (Stripe, etc.) are a different trust class, exempt from this rule's authentication and CSRF requirements — the calling party cannot present a CSRF token. They are DRF `APIView`s without authentication, permission, or throttle classes (Module Conventions rule 26), which DRF does not CSRF-check; the signature is their authentication, rule 9's handler renders their errors, and the pairing gate (`scripts/check_csrf_exempt_gate.py`) carries no webhook helper.

**The back-office authorization change to this section has landed** (§[Module Conventions](module_conventions.md#module-conventions) rule 9):
`OrgApiBaseView` is a DRF `APIView`, so both bases are DRF views and the plain-`View` idiom is
gone from modules. The blog module's function-view exception below is retired: both blog API
endpoints are DRF views with session authentication only, and `BLOG_API_TOKENS` is removed.

**Retired exception — blog dual-auth function views:** the blog module's `upload_media_api` and
`publish_post_api` were function views paired with `authenticate_blog_api_request()` for
session-or-Bearer-token authentication. Both are now DRF views with session authentication only,
and `BLOG_API_TOKENS` is removed; the CSRF CI gate (`scripts/check_csrf_exempt_gate.py`) no longer
recognizes the retired helper. No new function-view endpoints may use this exception without explicit approval.

The CSRF CI gate continues to enforce the pairing requirement across all `csrf_exempt` callsites.
It rejects a class-level (dispatch) exemption outright, because one dispatch-level exemption covers
every verb; only a per-handler `method_decorator(csrf_exempt, name='<handler>')` whose handler calls `_enforce_csrf` is accepted.

**Related docs:** [roadmap.md](./roadmap.md) | [arch-audit.md](../others/arch-audit.md)

---

### Notifications Contract

- Authoritative notifications configuration lives in `quickscale.yml`, generated Django settings, and environment variables. Any `NotificationSettings` admin surface is a read-only operational snapshot only, with no secrets and no alternate mutable config path.
- `modules.notifications.sender_email` defaults to `noreply@example.com` as a local-development placeholder only.
- When `modules.notifications.resend_domain` is set, `quickscale apply` requires a non-placeholder sender email plus a valid `modules.notifications.resend_api_key_env_var` reference; apply fails hard instead of silently leaving live delivery on the console backend.
- Runtime backend selection stays on Django's console email backend until live Resend delivery is fully configured. If the live Resend backend is active anyway and the placeholder sender or resolved API key is still missing, queued deliveries fail explicitly rather than degrading silently.
- Delivery tracking is recipient-granular. A multi-recipient send fans out into one tracked provider send/message ID per recipient delivery record.
- **Post-commit sender failure policy.** A sender whose database write commits keeps that write when the send fails: it catches only `NotificationsError`, logs the failure without recipient PII, and surfaces it (a delivery status and, on the HTML surface, a warning); any other exception stays visible. Orgs' invitation flow is the first adopter; the recorded policy is best-effort (Q2).
- **Public forms exception.** Forms keep best-effort notification behavior and the existing
  `notification_status` values. The optional email tells the form's configured recipients
  that a new submission arrived. Public confirmation copy MUST make clear that the submission
  was saved and the submitter does not need to resubmit or wait for an email confirmation.
  Any explanation of notification status MUST identify whose email it refers to and MUST avoid
  promising delivery or a reply. Delivery failures remain available to operators through logs.
- Provider-visible tags/metadata are optional and limited to a tiny non-sensitive allowlist. Internal correlation identifiers stay local to QuickScale-owned records.

**Provider choice.** Resend is the only first-class sender, delivered through Django Anymail
on the standard Django email path, with app-owned templates and an app-owned dispatch record.
Direct Resend API integration is rejected (weaker portability, more provider code). Fallbacks, in order, if inbound email becomes required or cost-at-scale dominates: Postmark, then Amazon SES.

### Analytics Provider {#analytics-provider}

PostHog is the only approved analytics provider: zero cost floor, an official Django SDK,
SPA fit, and server-side capture. Settings are flat, and the backend exposes service-style
helpers. Existing projects adopt the frontend manually. Fallbacks, in order, if the free tier
disappears or a privacy-first/EU-only default becomes policy: Plausible, then Matomo
(self-hosted). Umami, Fathom and GA4 are not approved.

### Multi-tenant SaaS Architecture {#multitenant-saas-architecture}

**Rule:** [decisions-tenancy.md](decisions-tenancy.md) owns the single-deployment FORCE-RLS shape,
runtime-role enforcement, isolation rules, rejected tenancy alternatives and the VIEW-AS contract.

### Clean-Break Migration History {#migration-squash-decision}

**Rule:** [decisions-upgrades.md](decisions-upgrades.md#migration-squash-decision) owns the migration
freeze and its standing rules.

---

### Billing Contract

- Authoritative billing configuration lives in `quickscale.yml`, generated Django settings, and environment variables. Planner/apply may write env-var references into managed settings, but Stripe publishable keys, secret keys, and webhook secrets stay environment-only and never persist in QuickScale database rows.
- Billing requires auth-backed users at apply/runtime; QuickScale does not support a standalone billing install without the auth module.
- Billing ships module-owned Django routes for public pricing (`/billing/pricing/`) and the active-organization-owner dashboard (`/billing/dashboard/`). Fresh starter navigation has no Billing links; projects may add their own. QuickScale does not generate a starter-owned billing React page or rewrite existing project files to adopt billing automatically.
- `WebhookEvent` is the transport-level replay/idempotency gate for incoming billing webhooks.
- `debit_user` is the approved service API for credit consumption. Billing's published plan-feature gate (`require_org_feature`) answers errors through the one QuickScale exception handler (`401` anonymous, `402` with the stable `feature_not_available` code), and a repeated one-time Checkout reuses the organization's open reservation while its Stripe session is payable instead of creating a second payable session.

**Not part of the current contract:**
- ❌ Independent namespace-package distribution for published modules/themes
- ❌ Hook/event systems beyond the documented extension contract
- ❌ Advanced configuration layers beyond the shipped `quickscale.yml` + `.quickscale/state.yml` workflow

---

### Project Upgrade Contracts

**Rule:** [decisions-upgrades.md](decisions-upgrades.md) owns the generated-file ownership taxonomy,
ownership zones and contract seams, contract step identity, the website migration upgrade path
and the beta-site external verification scope.
<a id="generated-file-ownership-taxonomy"></a><a id="ownership-zones-and-contract-seams"></a><a id="contract-step-identity"></a><a id="website-migration-upgrade-path"></a><a id="beta-site-external-verification-scope"></a>

---

### Test-Commons Ownership Rule

**Rule:** The org-context runtime helper and cross-module test-plumbing boundary is owned by
[decisions-test-commons.md](decisions-test-commons.md).

---

<a id="rendered-link-sanitization-ownership"></a>
### Rendered-Link Sanitization Ownership

**Decision:** The orgs module owns the narrow shared rendered-link sanitization
seam used by the blog and listings modules. The public API is
`quickscale_modules_orgs.sanitization.sanitize_href` and
`quickscale_modules_orgs.sanitization.sanitize_rendered_html`. Blog calls
`sanitize_href` on parsed Markdown link and image destinations before
serialization; Listings imports the rendered-HTML helper directly. Consumers
do not define or re-export local aliases. Direct primitive tests live with the
orgs owner, while blog and listings retain their detail-view regression coverage.

This is a narrow existing-dependency/distribution exception: blog and listings
already depend on and distribute alongside orgs, so placing this security
primitive there avoids a second implementation without adding a new runtime
dependency or package. It is not a generic commons decision, and orgs must not
become a general-purpose utility bucket. New shared helpers still require a
separate ownership decision based on an existing dependency and a concrete
module boundary.

The shared helpers only check URL schemes; `sanitize_rendered_html` checks
double-quoted `href` attributes only. Blog's public renderer owns the separate
boundary that keeps authored HTML and event-handler attributes inert. Markdown
can still generate ordinary fenced-code IDs and classes.

### Frontend Theme Source De-Specialization {#frontend-theme-despecialization-dormant-files}

Applies to the build-time asset layer after the SPA retirement. The extension model is
`base.html` named blocks (`head_extra`, `header`, `nav`, `content`, `footer`, `scripts`), normal
template overriding, a project-owned nav template, and island `data-qs-props`
([design_system.md](design_system.md#templates)).

**Rule:** `frontend/src` must be project-agnostic and byte-identical across projects on the
same theme version. Facts reach pages through Django's server-rendered context and templates
— never baked into frontend source at generation time. Per-module server-rendered data is
not generation-time client config (revision 2026-12-17): the kit shell renders declared
public JSON blocks at request time (analytics' PostHog block while installed), which the
shipped bundle parses; a literal shell block/load tag was rejected (rule 37; pre-apply
compile), and a follow-up folds this into fragments.

**Module availability:** generation emits the stylesheet, Alpine runtime and analytics module unconditionally; the bundle initializes only from the server-rendered block while analytics is installed.

**Project identity** (name, etc.) is rendered by Django templates, not frontend source literals.
Jinja specialization is confined to Django-side templates and at most `package.json`.

Rejected: per-project source specialization plus an ownership-manifest overlay — it preserves
the per-file migration merge and a second hand-synced list.

---

## Prohibitions (Critical - DO NOT)

Prohibitions stated in their owning section (database, packaging, tools, fail-hard, wiring,
lockstep, tenant isolation) are not repeated here. The rest:

- ❌ Running `quickscale plan`/`quickscale apply` inside the QuickScale repository
- ❌ Route-slug-based org resolution for content routes (`/orgs/<slug>/crm/...`); content uses
  flat routes plus the session active org; the org-admin API keeps `/orgs/api/<slug>/`
- ❌ Connecting generated apps in saas/prod mode under a BYPASSRLS or SUPERUSER role
- ❌ Runtime dynamic `INSTALLED_APPS` modifications
- ❌ DI frameworks or service registries; `AppConfig`-declared capabilities and the listed core
  ports are the allowed forms ([module_conventions.md](module_conventions.md#module-conventions))
- ❌ Custom abstract provider interfaces or app-defined multi-provider contracts
- ❌ Custom database table naming (Django's `app_label` default only)
- ❌ Ad hoc or undocumented module HTTP APIs beyond the documented module routes and webhooks
- ❌ Unpinned versions in production
- ❌ Executable code or deep nesting in config files (pure, flat YAML only)
