# QuickScale Development Roadmap

> Related docs: [Architecture audit](../others/arch-audit.md) | [Technical audit](../others/tech-audit.md) | [Coherence audit](../others/coherence-audit.md) | [Architecture](module_architecture.md) | [Technical guide](development.md) | [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)
>
> Findings basis: the audits of `e885a1077edcad4d4b931eca9f422d1fdddd8f0e` (2026-11-04), schemas
> `arch-audit/v11`, `tech-audit/v6`, `coherence-audit/v2` (no `run` field; treated as complete).
> 0.89.0 closed the previous schedule; this schedule addresses the new findings only.
>
> Open work only. Closed work is one line in the CHANGELOG; evidence for each finding lives in the audits.

## Goal and finish line

1. The env-var rename ships (SA372, SA373); naming slices N2+ stay out of scope.
2. Milestone M2 (after SA370, not part of v0.90): design-system steps 4–8 and 10 — kit partials,
   base, CSP, htmx, SEO head and module templates (SA375–SA385). Steps 11–14 stay out of scope.
3. SA339 production activation stays a watch until the first real upload or erasure.
4. Every open audit finding is a Tier 1/2 task below or a retained watch with a trigger.

**Invariants kept:** frozen module migration history (schema changes append migrations); immutable
backups; the server's string form-payload contract; the recorded one-organization/no-ordinary-switcher
SaaS policy; existing operator gates; user-owned theme edits preserved through adoption guidance.

**Not implied:** no release date, new schema conversion, live purge authority cutover or supported scale
commitment. Earlier verification (0.89.0 closeout) is history, not evidence for these fixes. Audit
references identify source findings, not evidence that their proposed checks have passed.

## Rules

- **Sizing.** Apply the Adaptive [operator guide](../../../adaptive/docs/guides/operator-guide.md#planning-and-implementation)
  and its [canonical task classification](../../../adaptive/agents/Adaptive.agent.md#task-classification).
  - **Tier 1:** one low-risk concern within context fit (~10,000 lines read, ~2,000 lines changed /
    20 edit sites, five coupled elements). Medium risk excludes Tier 1.
  - **Tier 2-fast:** known targets, settled choices, explicit acceptance and credible checks with no
    environment-sensitive prerequisites.
  - **Tier 2-full:** bounded discovery and planning are needed (callers, failure paths,
    PostgreSQL/browser/Docker integration). Most queued work is here. This is not permission for an
    incompatible transition.
  - **No Tier 3 is queued.** Ticket umbrellas with multiple slices are not executable tasks; dispatch
    one listed slice at a time. Tests, docs and generated output belong to the behavior they deliver.
- **Risk stop rule.** Splitting cannot lower a named high risk by itself. Discovery precedes mutation
  if the failure boundary is uncertain. Each slice must establish contained consequences, a reversible
  change and credible verification before editing. A newly established serious data-loss,
  authorization or uncertain disruptive-transition risk stops that slice for further decomposition;
  never relabel it Tier 2 or execute a Tier 3 remainder.
- **Never authorized by a ticket:** blind destructive conversion, rewriting frozen migration history,
  live purge/replay cutover, automatic history backfill, generic orphan deletion, or deletion of the
  only recoverable copy of data. Cleanup may delete only what it can prove it owns.
- **Slice size.** About 5 production files / 2 large modules. Each task names its files. Two tasks
  that share a production file run one after the other, even on different tracks.
- **Execution model.** Each task goes to an AI session that starts from a cold context. Sessions
  measure state instead of trusting this file. The human approves operator gates only: every push,
  tag push, Railway change, restore, deletion and PyPI upload. The queue authorizes implementation
  planning; production operations keep their existing gates.
- **Closeout.** Run the owning change/task gates in [validation policy](validation_policy.md#validation-tiers)
  during work; generator/contract changes also satisfy its release/E2E triggers. Run the release gate
  (`make ci` or `make ci-e2e`, then `make release-gate`) once at release close, and on any task that
  touches shared build, CI or test infrastructure. A task's tests, docs, operator/user guidance, guard
  updates, audit reconciliation and one CHANGELOG line are part of that task.

## Decisions locked

| Topic | Source | Choice |
|---|---|---|
| SaaS organization cardinality and selection | coherence `saas-organization-creation-cardinality`, `saas-workspace-selection-policy` | Follow the existing one-organization/no-ordinary-switcher decision. Storage stays future-capable; existing memberships are preserved. A multi-organization redesign is a new product decision. |
| Apply resume intent | arch `apply-resume-unbound-intent` | Bounded immutable-intent option, not a per-step workflow engine. Changed/unidentified intent refuses; never auto-reset uncertain effects. |
| Purge authority | arch `media-ownership-unmodeled` | Additive preparation and isolated validation only. Production replay/cutover is unscheduled; see the SA339 activation watch. |
| Terminal outcomes | coherence `deploy-cancellation-exit-code`, `command-failure-exit-contract` | Terminal declines and operational errors exit nonzero; completed/no-op exits 0; usage errors 2. |
| Naming scope this release | [naming plan](../planning/naming-conventions.md) | v0.90 ships the env-var rename (SA372, SA373). Package and label slices N2–N8 wait for the migration release. |
| Migration freeze (MIG) | naming plan § migration freeze | Re-freeze at the migration release: one new `0001_initial` per module under its `qs_` label; downstream sites move by a tested operator script or backup and restore. No edits to frozen files. |
| Env-var naming (ENV) | naming plan G3, G4 | (1) Every QuickScale-defined variable uses `QS_`; `QUICKSCALE_*` is retired. (2) Database names use `_DB_`, never `_DATABASE_` (URLs are `*_DB_URL`). (3) Module variables are `QS_<MODULE>_*`, module name as in its package. (4) Only platform-provided names are exempt; today only `DATABASE_URL`. No fallback reads of old names. Repo-internal names (tooling env vars, shell and private constants) use `_QS_*` (2026-11-07). |

**Global constraints:** every changed emitted or runtime contract is assessed against the vintage gate,
with required adoption steps in its owning task, preserving user edits and lockstep consumers. Do not
infer that every module-only change needs an emitted-file step. Close a linked coherence gap with both
rejecting and accepting controls; do not mark historical unverified items resolved because these pass.

**Seams kept:** `OrgCreateForm.save` as the shared creation boundary; the existing session-writing view
for organization selection; `dr_engine` internals behind a module-neutral port; module-owned idempotent
purge executors; Compose as the owner of its project's containers.

## Schedule and parallel execution

The scheduling table owns each ticket's track, dependencies and release requirement. Task bodies own
scope, sizing, write ownership and acceptance.

<a id="scheduling-table"></a>

| Ticket | Delivery | Track | Depends on | Release requirement |
|---|---|---|---|---|
| SA372 | Core, CLI, deploy and backups env-var rename | 3 | — | Required |
| SA373 | Module settings env-var rename | 2 | — | Required |
| SA370 | Verify and document the combined release | 1 | SA372, SA373 | Required |
| SA375 | M2: kit partials and variant sync | 1 | — | Optional |
| SA376 | M2: new `base.html`, form renderer, `qs_icon` | 1 | SA370, SA375 | Optional |
| SA377 | M2: strict CSP, Alpine CSP build, htmx CSRF script | 1 | SA376 | Optional |
| SA378 | M2: htmx rulebook on `django-htmx` | 1 | SA377 | Optional |
| SA379 | M2: P10 failure detection and Playwright checks | 1 | SA378 | Optional |
| SA380 | M2: SEO head, sitemaps, real 404s | 3 | SA376 | Optional |
| SA381 | M2: blog on kit partials | 2 | SA379, SA380 | Optional |
| SA382 | M2: listings on kit partials | 3 | SA379, SA380 | Optional |
| SA383 | M2: auth on kit partials | 2 | SA381 | Optional |
| SA384 | M2: remaining module templates | 3 | SA382 | Optional |
| SA385 | M2: verify and document the milestone | 1 | SA383, SA384 | Optional |

A dash means independent of every other row. Table order adds no implicit edges.

Track N maps to worktree **wt-trackN**, checked out at `../quickscale-wt-trackN`. Integration goes into
`v90`.

```text
         P (v0.90)                       Q (M2 base) / R (M2 modules)
Track 1: SA375 (a) ─► (b) ─► SA370 ◄┐ ─► SA376 ─► SA377 ─► SA378 ─► SA379 ─► … ─► SA385
Track 2: SA373 ✓ (a) ─► ✓ (b) ─► (c) ┤      R: SA381 ─► SA383 ───────────────────────┘
Track 3: SA372 (a) ─► (b) ─► (c) ──┘     Q: SA380 (after SA376) ─► R: SA382 ─► SA384 ─┘
Next ready work: SA375 (a) (Track 1), SA373 (c) (Track 2) and SA372 (a) (Track 3), in parallel
```

Arrows show queue order. Only the tables' dependencies require a predecessor to complete and merge.
Waves are a preferred capacity schedule, not a global barrier. If a task blocks, skip its dependents
and continue with ready independent work on that track. Mark landed tasks with ✓.

### Track board

**Track queues.**

| Track | Queue (in order) | Depends on (cross-track) | Blocks | Shared files / conflict notes |
|---|---|---|---|---|
| 1 | SA375 (a) → (b) → SA370 → SA376 → SA377 → SA378 → SA379 → SA385 | SA370 ← v0.90 tickets; SA385 ← SA383, SA384 | SA380–SA384 | Owns roadmap/CHANGELOG/audits at closeouts; M2: `quickscale_ui`, theme `base.html.j2`, settings templates |
| 2 | SA373 ✓ (a) → ✓ (b) → (c) → SA381 → SA383 | SA381 ← SA379, SA380 | SA372 (c), SA370, SA385 | Module packages, READMEs, `module.yml`; SA373 (a) also edits theme templates (`base.html.j2`, social) |
| 3 | SA372 (a) → (b) → (c) → SA380 → SA382 → SA384 | SA372 (c) ← SA373; SA380 ← SA376; SA382 ← SA379 | SA370, SA381, SA385 | Generator env templates, CI, conventions scripts; merge after SA373 on shared generator templates. SA380 edits blog/listings sitemaps before SA381/SA382 |

**Track states.**

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA375 (a) | yes: no dependencies | yes | `quickscale_ui` suite, axe and keyboard checks | after review, serialized queue; yields to SA370 once SA372 and SA373 merge | — |
| 2 | SA373 (c) | yes: SA373 (b) met | yes | module suites, conventions check | after review, serialized queue | — |
| 3 | SA372 (a) | yes | yes | generated deploy posture and fresh generate+boot | after review, serialized queue | — |

Column meanings:
- **Can start:** every dependency is merged and the track has no active delivery.
- **Ready for handoff:** the task body is complete enough to give a cold session: scope, files,
  acceptance and Tier.
- **Can finish:** which checks must pass before the task counts as delivered.
- **Can merge:** reviewed, focused checks green, and its turn in the serialized queue.

These are scheduling states, not claims that checks passed. Recompute them after each merge.

### Audit integration — tiering, tracks and batches

| Task | Audit finding(s) / gap | Tier | Track | Depends on | Wave |
|---|---|---|---|---|---|
| SA372 (a) | ENV: core/CLI/deploy names, `RUNTIME_*` | 2-full | 3 | — | P |
| SA372 (b) | ENV: backups/DR names, `QS_BACKUPS_DB_URL` merge | 2-full | 3 | SA372 (a) | P |
| SA372 (c) | ENV: checker enforces rules 1–4 | 2-fast | 3 | SA372 (b), SA373 | P |
| SA373 (a–c) | ENV: module `QS_<MODULE>_*` settings | 2-full | 2 | — | P |
| SA370 | release closeout; audit status reconciliation | 2-full | 1 | SA372, SA373 | P |
| SA375 (a–b) | design system step 4: partials, P7, P8 | 2-full | 1 | — | P |
| SA376 | step 4: `base.html`, form renderer, icons | 2-full | 1 | SA370, SA375 | Q |
| SA377 | step 4: strict CSP (§ 4) | 2-full | 1 | SA376 | Q |
| SA378 | step 4: htmx rulebook (§ 7) | 2-full | 1 | SA377 | Q |
| SA379 | step 4: P10 detection | 2-full | 1 | SA378 | Q |
| SA380 (a–c) | step 5: SEO head and public entry | 2-full | 3 | SA376 | Q |
| SA381 | step 6: blog | 2-fast | 2 | SA379, SA380 | R |
| SA382 | step 7: listings | 2-full | 3 | SA379, SA380 | R |
| SA383 | step 8: auth | 2-full | 2 | SA381 | R |
| SA384 (a–d) | step 10: remaining module templates | 2-full | 3 | SA382 | R |
| SA385 | M2 closeout | 2-full | 1 | SA383, SA384 | R |

SA372 (a) and (b) and SA373 own disjoint names. SA372 (c) turns enforcement on only after every
rename has landed. SA370 consumes all v0.90 work. SA375 writes only `quickscale_ui/`, which
no rename touches, so it runs during v0.90; the rest of M2 starts from the closed release. SA376
consumes SA375's partials. SA377 and SA378 both edit `base.html` and settings, so they serialize;
SA379 checks what SA377 and SA378 emit. SA380 needs the new `base.html` for `qs_head`. Module steps
need the partials, htmx rules and the JS-off URL list (SA379) and `qs_head` (SA380). SA381 → SA383
and SA382 → SA384 serialize per track only for capacity. SA385 consumes M2. These are the complete task dependencies.

### Ownership and merge coordination

- Track 1 owns: release closeouts (SA370, SA385); M2 `quickscale_ui`, theme base templates and
  generated settings (SA375–SA379).
- Track 2 owns: module packages' settings reads, READMEs and `module.yml` env declarations (SA373);
  M2 blog and auth templates (SA381, SA383).
- Track 3 owns: `scripts/module_conventions/`, `module_conventions.md`, core/CLI/deploy env reads,
  generator env templates, CI workflows and the backups module (SA372); M2 SEO head, sitemaps,
  listings and the remaining module templates (SA380, SA382, SA384).
- One active delivery per track. Reviewed merges into `v90` go one at a time.
- **Conflict surface:** this roadmap, CHANGELOG, audits, `project_contract.yml`, `decisions.md`,
  `module_conventions.md`, `migration_upgrade_path.md`, `.github/workflows/`, convention/gate tests and
  generated-project locks. Shared documentation, contract-vintage and release bookkeeping serialize at
  merge even when implementation files are disjoint. The closeout task SA370 owns shared guides,
  CHANGELOG, audit status, this roadmap and generated docs.
- Parallel work requires disjoint write ownership and isolated mutable resources. PostgreSQL/browser/
  Docker checks use distinct databases, Compose projects and ports, or serialize the resource.
  Docker-heavy work follows the [execution policy](validation_policy.md#candidate-review-and-integration).
  Run shared integration and release checks after the join.

### Resuming a track

Before using this file's next-task state, check the branch, its divergence from `v90`, staged and
untracked changes, and any merge in progress. Preserve existing work: commit an explicit reviewed file
list as a labeled WIP checkpoint; never `git add .`, auto-drop a stash or reset/checkout destructively.
Merge `v90` into the track checkout and resolve there. Recheck prerequisites and write ownership, run
the roadmap consistency suite and the task's focused checks. Merge only the reviewed delivery through
the serialized queue, then update the track states.

## Work

Paths are starting points, not permission for unbounded changes. Each implementation plan names its
exact tests before mutation. The acceptance checks below are required future evidence, not recorded
passes. Every task includes its regression tests, relevant guards, user/operator guidance, audit
reconciliation and one CHANGELOG line on delivery. Close a task with `[x]` and collapse it to its title;
a finding closes after its last slice, not its first.

### Track 1 — Generated frontend, guidance and org API

- [x] **SA363 — Spike the own UI kit widgets against shadcn.**

- [x] **SA365 — Move the theme to Tailwind 4 with generated template scanning.**

- [x] **SA367 — Write the kit component classes.**

- [ ] **SA370 — Verify and document the combined release. Tier 2-full; Track 1.**
  **Scope:** release gate, audit status reconciliation, CHANGELOG, roadmap. **Files:** CHANGELOG,
  audits, this roadmap. **Acceptance:** `make ci` or `make ci-e2e`, then `make release-gate` green.
  **Dependencies:** SA372, SA373. why → release closeout

#### Milestone M2 — kit and base (design system steps 4–5)

Plan: [shared-design-system.md](../planning/shared-design-system.md) §§ 4, 5, 7. Every M2 task
assesses the vintage gate and ships adoption steps for user-owned theme files.

- [ ] **SA375 — Build the kit partials. Tier 2-full; Track 1.**
  **Scope:** template tags on the SA367 classes, copying the spike pattern; layout classes
  (`.qs-header`, `.qs-footer`, `.qs-main`); P7 variant sync test and P8 `QS_UI_EXTRA_VARIANTS`.
  (a) ✓ button, badge, card, alert, input, select, textarea, checkbox, radio, pagination, header,
  footer, flash messages. (b) dialog, dropdown, tabs, toast (Alpine + Radix state attributes),
  table, empty state, loading indicator, avatar, breadcrumb. No page uses them yet.
  **Files:** `quickscale_ui/src/quickscale_ui/templatetags/`, `quickscale_ui/src/quickscale_ui/templates/qs_ui/`, `quickscale_ui/src/quickscale_ui/static/quickscale_ui/`, managed
  `frontend/src/quickscaleUi.css` source, `quickscale_ui/tests/`.
  **Acceptance:** each partial renders with only kit classes; the sync test fails on a missing or
  extra variant and accepts a declared extra; widgets pass their APG keyboard pattern and axe AA.
  **Dependencies:** none; runs beside v0.90. If it merges before SA370, the unused partials ship in
  v0.90 with one CHANGELOG line. **Sizing:** one repeated pattern; widgets split into (b).
  why → design system step 4

- [ ] **SA376 — Ship the new `base.html`, form renderer and `qs_icon`. Tier 2-full; Track 1.**
  **Scope:** `base.html` with named blocks and project-owned nav, no module slots, header/main/alert
  partials instead of the inline `<style>`; `FORM_RENDERER` field templates on the partials (allauth
  included); `{% qs_icon %}` with Lucide SVGs vendored from `lucide-static`. SPA pages unchanged.
  **Files:** `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/templates/base.html.j2`, generated settings template, `quickscale_ui/src/quickscale_ui/templates/django/forms/`,
  `quickscale_ui/src/quickscale_ui/icons/`, generator tests, `project_contract.yml`.
  **Acceptance:** fresh generate+boot; `{{ form }}` renders styled; an existing project gets a
  manual adoption step that keeps its edits. **Dependencies:** SA370, SA375.
  **Sizing:** user-owned file transition, isolated from CSP and htmx. why → design system step 4

- [ ] **SA377 — Turn on the strict CSP. Tier 2-full; Track 1.**
  **Scope:** the § 4 strict CSP, the `@alpinejs/csp` build, and the kit script that copies the CSRF
  cookie into htmx's `X-CSRFToken`. Discovery first lists every inline script and style on
  generated pages, the SPA shell included; one it cannot remove stops the slice.
  **Files:** generated settings template, `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/templates/base.html.j2`, `quickscale_ui/src/quickscale_ui/static/quickscale_ui/js/`,
  theme `package.json`, CSP tests.
  **Acceptance:** generated pages, the SPA shell and admin load with zero CSP violations; an injected
  inline script is blocked; an htmx POST passes CSRF. **Dependencies:** SA376.
  **Sizing:** behavior change across every page, so alone. why → design system step 4

- [ ] **SA378 — Implement the htmx rulebook. Tier 2-full; Track 1.**
  **Scope:** § 7 rules on `django-htmx`: response helpers, messages and login-redirect middleware,
  the `#qs-messages` out-of-band region, fragment-URL redirect, `responseHandling` config, one test
  helper. **Files:** `quickscale_ui/src/quickscale_ui/htmx.py`, `quickscale_ui/src/quickscale_ui/middleware.py`, `quickscale_ui/src/quickscale_ui/static/quickscale_ui/js/`,
  `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/templates/base.html.j2`, tests.
  **Acceptance:** one test per rule, each with a rejecting control (a 403 out-of-band message shows,
  an expired session redirects the full page, a fragment URL opened directly returns the page).
  **Dependencies:** SA377. **Sizing:** settled rule text, one owner. why → design system step 4

- [ ] **SA379 — Detect JS failures (P10). Tier 2-full; Track 1.**
  **Scope:** global htmx error handler, JS-error and CSP-violation reporting (`report-to`), island
  mount-failure state, `data-qs-ready`, and four Playwright checks: JS-off public URL list, JS-on
  errors, CSP violations, asset URLs return 200. **Files:** `quickscale_ui/src/quickscale_ui/static/quickscale_ui/js/`, CSP report
  view, `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/e2e/`, `ci.yml.j2`. **Acceptance:** each check fails on a seeded fault and passes on a
  fresh project; release gate green (CI touched). **Dependencies:** SA378.
  **Sizing:** CI infrastructure, so release gate. why → design system step 4

- [ ] **SA380 — Fill the head and serve real 404s. Tier 2-full; Track 3.**
  **Scope:** (a) `qs_head` with the `seo` context (title, description, Open Graph, canonical, JSON-LD),
  `noindex` and canonical on filtered views, blog `sitemap.xml` next to listings. (b) The SPA catch-all
  narrows to the declared shell routes, so an unmatched URL returns 404; unpublished objects 404/410,
  renamed slugs 301. (c) `quickscale check` fails on overlapping module URL prefixes.
  **Files:** `quickscale_ui/src/quickscale_ui/templatetags/`, blog/listings `sitemaps.py` and views, generated `urls.py` template,
  `quickscale_cli` check, tests.
  **Acceptance:** (a) head fields per route; (b) every shell route still serves the SPA and a random URL
  returns 404; (c) overlap rejected, disjoint accepted. **Dependencies:** SA376.
  **Sizing:** (b) changes routing for every page, so it is its own slice. why → design system step 5

#### Milestone M2 — module templates (steps 6–8, 10)

Each step moves module templates onto kit partials, deletes the module CSS, adds its public URLs
to the SA379 JS-off list and assesses the module's vintage gate.

- [ ] **SA381 — Move the blog onto kit partials. Tier 2-fast; Track 2.**
  **Scope:** step 6: templates on partials, delete `blog.css`, prose styles only, htmx pagination and
  tag filters, `BlogPosting` JSON-LD. **Files:** `quickscale_modules/blog/src/quickscale_modules_blog/`
  templates, static, views; tests. **Acceptance:** blog integration suite; JS-off pages complete; no
  module CSS. **Dependencies:** SA379, SA380. **Sizing:** one module, set pattern.
  why → design system step 6

- [ ] **SA382 — Move listings onto kit partials. Tier 2-full; Track 3.**
  **Scope:** step 7: index with htmx filters and `hx-push-url`, detail with JSON-LD, gallery via
  Alpine and `<dialog>`; delete `listings.css`. **Files:** `quickscale_modules/listings/src/`
  templates, static, views; tests. **Acceptance:** listings integration; filter URLs work JS-off; Back
  after a pushed URL returns the full page; gallery passes axe and keyboard. **Dependencies:** SA379,
  SA380. **Sizing:** history and gallery behavior need discovery. why → design system step 7

- [ ] **SA383 — Move auth onto kit partials. Tier 2-full; Track 2.**
  **Scope:** step 8: allauth templates on partials and the SA376 form renderer; delete `auth.css`.
  **Files:** `quickscale_modules/auth/src/quickscale_modules_auth/templates/`, static; tests.
  **Acceptance:** login, signup, reset, verify and MFA flows pass JS-off and JS-on; auth integration.
  **Dependencies:** SA381. **Sizing:** many allauth templates, one pattern; flows need browser checks.
  why → design system step 8

- [ ] **SA384 — Move the remaining module templates. Tier 2-full; Track 3.**
  **Scope:** step 10. (a) billing pricing, dashboard and checkout results; delete `billing.css`.
  (b) CRM templates; delete `crm.css`. (c) forms `form_page.html` and the error pages. (d) social link
  tree and embeds rendered in templates instead of a React surface.
  **Files:** per slice, the module's templates/static/tests; (d) `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/templates/social/`.
  **Acceptance:** each module's integration suite; no module CSS left; error pages render with the
  kit. **Dependencies:** SA382. **Sizing:** one slice per module. why → design system step 10

- [ ] **SA385 — Verify and document milestone M2. Tier 2-full; Track 1.**
  **Scope:** release gate, design-system plan status, CHANGELOG, roadmap. **Files:** CHANGELOG, this
  roadmap, `shared-design-system.md`. **Acceptance:** `make ci-e2e`, then `make release-gate` green.
  **Dependencies:** SA383, SA384. why → milestone closeout

### Track 2 — Module service and model behavior

- [x] **SA364 — Move crm, forms and orgs logic into services.**

- [ ] **SA373 — Rename module settings to `QS_<MODULE>_*`. Tier 2-full; Track 2.**
  **Scope:** every `QUICKSCALE_<MODULE>_*` setting and env var outside backups becomes `QS_<MODULE>_*`
  (ENV rules 1–3), with readers, `module.yml` declarations, generated `.env` examples, docs and test
  fixtures in the same slice; no fallback read. Slices: (a) ✓ billing, social, notifications; (b) ✓ analytics,
  storage, crm, forms; (c) blog, listings, orgs, auth and the demo/test fixtures. Packages and labels
  keep their names (N2–N8).
  **Files:** per slice, the modules' `settings`/`apps.py` readers, `module.yml`, READMEs, tests.
  **Acceptance:** `git grep 'QUICKSCALE_<MODULE>_'` for the slice's modules is empty; module integration
  suites and `make check-module-conventions` pass; a leftover old name is not read; vintage gate assessed.
  **Dependencies:** none.
  **Sizing:** mechanical, many edit sites, no data change. why → naming ENV

### Track 3 — Lifecycle, DR and CLI contracts

- [x] **SA369 — Decompose the `qs` naming migration.**

- [x] **SA371 — Make the convention guards stem-agnostic.**

- [x] **SA374 — Move repo tooling env vars off `QS_`.**

- [ ] **SA372 — Rename core, CLI, deploy and backups env vars. Tier 2-full; Track 3.**
  **Scope:** ENV rules 1–4, no fallback reads. (a) `RUNTIME_DATABASE_URL` → `QS_RUNTIME_DB_URL`,
  `RUNTIME_DB_ROLE`/`_PASSWORD` → `QS_RUNTIME_DB_*`,
  `QUICKSCALE_NON_DB_COMMAND` → `QS_NON_DB_COMMAND`, every other core/CLI/generated `QUICKSCALE_*`
  (swept, not listed) and the matching constants (`DATABASE_NAMES`, `DATABASE_MODULES`,
  `NON_DB_FALLBACK_DATABASE_URL`, `*_ENV_VAR`), across `runtime/settings.py`, `dr_engine`, the CLI deploy
  producer, `start.sh`/`predeploy.sh`, generator env templates and CI. (b) `QUICKSCALE_BACKUPS_*` →
  `QS_BACKUPS_*`; `QS_BACKUP_DATABASE_URL` and `QUICKSCALE_BACKUP_DATABASE_URL` merge into
  `QS_BACKUPS_DB_URL` with a fail-hard read; `_SNAPSHOT_DATABASE_DIRECTORY_NAME`. (c) the conventions
  checker enforces rules 1–4 with `DATABASE_URL` as the only exception, rejects a `_QS_` read in
  shipped `src/` and a `QS_` read in tooling, plus accept/reject controls.
  **Files:** as listed per slice; their tests and docs.
  **Acceptance:** (a) ships a per-environment list of Railway variables to re-set; generated
  deploy posture and fresh generate+boot pass. (b) backups integration and a restore drill pass.
  (c) `git grep -E 'QUICKSCALE_[A-Z]|RUNTIME_(DATABASE_URL|DB_)|_DATABASE_URL'` finds only
  `DATABASE_URL` and history docs; `make check QUIET=1` passes; vintage gate assessed with adoption steps.
  **Dependencies:** (c) after SA373.
  **Sizing:** mechanical rename split by owner; the Railway update is an operator gate at release.
  why → naming ENV

## Out of scope for this release

<a id="out-of-scope"></a>
<a id="deferred-property-portal"></a>

The property portal chain resumes on top of the deployed `bap-web` when that project resumes; re-add
it to the scheduling table then. Before it starts, settle the extension surface under the
[extension contract](module-extension.md): no public API in `listings` and no generic property behavior
in generated projects.

| Task | Scope | Depends on |
|---|---|---|
| SA153 (j) | Close search → detail → inquiry gaps on `buenosairesproperties.com` over a project-owned JSON read API; test organization isolation under the restricted role and extension declarations, with module data through managed hooks (Tier 2-full). Acceptance: served documents, sitemap/robots, journey with isolation, `manage.py check`. | bap-web resumption |
| SA153 (f) | Deploy and re-prove the journey on the live site with operator approval and a tested deploy-revert path (Tier 2-full). | SA153 (j) |
| SA154 | Tier 1 inventory (property pages are templates): translations, maps, saved searches, profiles, syndication, media, paid placement, cross-links or full-text search only for a concrete consumer; otherwise drop. | SA153 |
| Templates-first design system | Steps 4–8 and 10 are M2 (SA375–SA385); later steps wait on decision batches D3 (P11, before step 11), D4 (P12–P13, before step 12) and D5 (P14–P15, before step 14). Naming slices: table below. Plan: [shared-design-system.md](../planning/shared-design-system.md) § 5. | Step 4; batches D3–D5 |
| Headless theme | [headless-theme.md](../planning/headless-theme.md) MVP after the design-system release. Needs a headless decision batch first: API framework (DRF vs django-ninja), theme switching on existing projects, story ID. | design-system release; headless decision batch |
| bap-web follow-ups | Project-owned, not QuickScale tickets: omit the static `/properties/` sitemap entry while listings are disabled (serves not-found with HTTP 200); delete the 12 demo production listings (operator-gated). | bap-web owner |

**Naming migration slices (reviewed; unscheduled).** MIG and ENV are decided (see Decisions locked);
The env renames in N9, N13, N14 and each module slice are SA372/SA373. Unchanged: product packages,
the `quickscale` CLI, `quickscale.yml`, distribution names, the `quickscale_modules/` workspace, `QS_SKIP_POETRY_LOCK`, `__QS_ENV__`; SPA retirement and `frontend_resources` stay with steps 11–14.

| Slice | Scope and files | Depends on | Tier | Rollback and checks |
|---|---|---|---|---|
| N2 | `orgs` + `auth` packages: `pyproject.toml`, `src/qs_orgs/` + `src/qs_auth/`, 8 importing modules (58 files), 6 frozen migration imports, manifest copies, `runtime/seam.py`, `manifest/entry_point.py`, `module_wiring.py`, `migration_hashes.py`. | MIG | 2-full | Revert; `check-module-core-imports`, `check-core-compat`, orgs/auth integration. |
| N3 | `orgs` + `auth` labels: tables, constraints, `django_migrations`, content types, permissions, tenancy refs, `AUTH_USER_MODEL`, user table, template/static/tag/command surfaces, namespaces, manifests, label-derived keys, 6 frozen `dependencies`; RLS policy names stay. | N2, MIG | 2-full | Pre-release backup restore (no live downgrade); migration topology, RLS conformance, orgs/auth integration; downstream table counts and catalog parity. |
| N4 | `analytics` + `storage`: package, label, tag library, command, `app_name`, templates, settings, keys; no migrations or RLS. | N3 | 2-full | Revert; both module integration suites, conventions; downstream table counts. |
| N5 | `notifications` + `backups`: package, label, tables, constraints, `django_migrations`, content types, permissions, commands, templates, manifests, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, conventions; downstream table counts and catalog parity. |
| N6 | `blog` + `listings`: package, label, constraints, 4 migrations, RLS targets, `django_migrations`, content types, permissions, templates/static, namespaces, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, `pg_policies` 22/44 parity, downstream parity. |
| N7 | `crm` + `forms`: package, label, constraints, 3 migrations, composite FKs, RLS targets, `django_migrations`, content types, permissions, commands, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, composite-FK/RLS conformance, downstream parity. |
| N8 | `billing` + `social`: package, label, constraints, 3 migrations, RLS targets, `django_migrations`, content types, permissions, provider keys, templates, settings. | N3 | 2-full | Pre-release backup restore; module integration, RLS conformance, downstream parity. |
| N11 | Theme identity switch, one atomic green slice: `config_schema.py`, `theme_validation.py`, `generator.py`, `git mv themes/showcase_react themes/standard`, 6 Jinja theme gates, ~10 CLI labels/messages, contract/adoption step, and every affected test/gate pin. | — | 2-full | Revert; theme/generator/CLI tests, generated posture/automation, `check-project-contract-vintage`, existing-project apply with adoption. |
| N12 | Theme docs and remaining gate pins: 22 docs, script registries and suppressions, non-blocking test pins; `git grep showcase_react` intentional only. | N11 | 2-full | Revert; core/CLI suites, `make ci-e2e`. |
| N13 | Backup archives: restore maps or refuses pre-rename table names. | N3–N8 | 2-full | Refusal keeps the old restore path; backups integration, restore drill, downstream archive probe. |
| N15 | Downstream bap-web/experto-ai-web: env rename, leftover-variable refusal, schema/table migration, backup and restore, republish/reseal, operator-gated. | N2–N13 | 2-full | Redeploy the previous revision and restore the pre-release backup; served pages, login, tenant isolation, row counts, `make release-check-module-seals`, `make release-gate`. |

No slice migrates or deletes durable records, except the reviewed naming slices' table renames on the two
accepted downstream sites ([naming-conventions.md](../planning/naming-conventions.md), accepted 2026-11-07);
every data-migration slice names a backup-based rollback and downstream parity check.

<a id="deferred-constraints-and-references"></a>

## Deferred and monitored

| Watch item | Track on promotion | Trigger and disposition |
|---|---|---|
| SA339 production activation (arch `media-ownership-unmodeled`) | 1–3 | First real upload/erasure requiring restore-surviving purge authority. First establish legacy history and retention authority, media identity, fail-closed coverage of every restore entry and a tested recovery path; then decompose into Tier 1/2 tasks or keep out of scope. Until then, refuse recovery that cannot prove recorded purges survive. |

**Audit-side watches** (not scheduled until their triggers fire): the
[architecture](../others/arch-audit.md), [technical](../others/tech-audit.md) and
[coherence](../others/coherence-audit.md) audits own deferred findings, watch notes and growth triggers.

**Coverage limits:** standing scope rules, presence contracts and resource safeguards live in
[decisions](decisions.md) and [validation policy](validation_policy.md#candidate-review-and-integration).
The closeout task does not turn audit coverage limits into blanket closure claims.

## References

- Audits: [architecture](../others/arch-audit.md), [technical](../others/tech-audit.md), [coherence](../others/coherence-audit.md)
- [Adaptive operator guide](../../../adaptive/docs/guides/operator-guide.md)
- [Decisions](decisions.md), [Validation policy](validation_policy.md), [Module extension](module-extension.md)

Changes to this schedule must pass
`poetry run pytest quickscale_core/tests/test_roadmap_consistency.py -q -o addopts= --no-cov`.
