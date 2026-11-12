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
2. Milestone M2 (not part of v0.90): design-system steps 4–8 and 10 (plan § 5 M2) — kit partials,
   base, CSP, htmx, SEO head and module templates (SA375–SA385, SA388, SA389). Milestone M4 (steps 11–14:
   SPA retirement, islands, dark mode, drift guard) is queued as coarse tickets SA390–SA393 behind SA385;
   their bodies are filled out at M2 close.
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
- **Risk stop rule.** If discovery finds a serious data-loss, authorization or irreversible-transition
  risk, stop that mutation and split out bounded evidence or compatible work before rescheduling.
  Never relabel a high-risk change to fit this roadmap.
- **Never authorized by a ticket:** blind destructive conversion, rewriting frozen migration history,
  live purge/replay cutover, automatic history backfill, generic orphan deletion, or deletion of the
  only recoverable copy of data. Cleanup may delete only what it can prove it owns.
- **Slice size.** About 5 production files / 2 large modules. Each task names its files. Two tasks
  that share a production file run one after the other, even on different tracks.
- **Execution model.** Each task goes to an AI session that starts from a cold context. Sessions
  measure state instead of trusting this file. The human approves operator gates only: every push,
  tag push, Railway change, restore, deletion and PyPI upload.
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
| Naming scope this release | [naming plan](../planning/naming-conventions.md) | v0.90 ships the env-var rename (SA372, SA373). Package and label slices N2–N8 wait for the migration release and block nothing: M2 moves templates under current names, and the rename moves them again mechanically (2026-11-11). |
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
| SA377 | M2: strict CSP, Alpine CSP build, htmx CSRF script | 1 | — | Optional |
| SA378 | M2: htmx rulebook on `django-htmx` | 1 | SA377 | Optional |
| SA379 | M2: P10 failure detection and Playwright checks | 1 | SA378 | Optional |
| SA380 | M2: SEO head, sitemaps, real 404s | 2 | — | Optional |
| SA381 | M2: blog on kit partials | 2 | SA379, SA380 | Optional |
| SA382 | M2: listings on kit partials | 3 | SA377, SA379, SA380 | Optional |
| SA383 | M2: auth on kit partials | 2 | SA381 | Optional |
| SA384 | M2: remaining module templates | 3 | SA379, SA380 | Optional |
| SA385 | M2: verify and document the milestone | 1 | SA382, SA383, SA384 | Optional |
| SA390 | M4: retire the SPA (step 11) | 1 | SA385 | Optional |
| SA391 | M4: island convention (step 12) | 3 | SA385 | Optional |
| SA392 | M4: dark mode (step 13) | 1 | SA390 | Optional |
| SA393 | M4: drift guard (step 14) | 1 | SA391, SA392 | Optional |

A dash means independent of every other row. Table order adds no implicit edges.

Track N maps to worktree **wt-trackN**, checked out at `../quickscale-wt-trackN`. Integration goes into
`v90`.

```text
         Q (M2 base)                                              R (M2 modules)
Track 1: ✓SA376 ─► ✓SA377 (a) ─► SA379 (b) ─► SA377 (b) ─► (c) ─► SA378 (b) ─► SA379 (c) ─► SA385
Track 2: ✓SA381 (b) ─► ✓SA380 (d) ─► ✓SA384 (d) ─► SA380 (e) ─► SA381 (c) ─► SA383 (b) ──────────────┘
Track 3: ✓SA384 (c) ─► SA379 (a) ─► SA382 (c) ─► SA384 (e) ─────────────────────────────────────┘
Next ready work: SA379 (a) (Track 3), SA380 (e) (Track 2) in progress; SA379 (b) (Track 1);
SA377 (b) (Track 1) once SA380 (e) merges.
base.html order: SA380 (e) ─► SA377 (b) ─► (c) ─► SA378 (b)
M4 (after SA385): Track 1 SA390 ─► SA392 ─► SA393; Track 3 SA391 ──┘
```

Arrows show queue order. Only the tables' dependencies require a predecessor to complete and merge.
Waves are a preferred capacity schedule, not a global barrier. If a task blocks, skip its dependents
and continue with ready independent work on that track. Mark landed tasks with ✓.

### Track board

**Track queues.**

| Track | Queue (in order) | Depends on (cross-track) | Blocks | Shared files / conflict notes |
|---|---|---|---|---|
| 1 | SA379 (b) → SA377 (b) → (c) → SA378 (b) → SA379 (c) → SA385 | SA377 (b) ← SA380 (e); SA379 (c) ← SA379 (a); SA385 ← SA382–SA384 | SA381 (c), SA382 (c), SA383 (b), SA384 (e) | `base.html.j2`: SA380 (e) → SA377 (b) → (c) → SA378 (b); generated settings: SA377 (b) → (c) → SA378 (b); SA379 (b)/(c) write only the theme `e2e/` and `ci.yml.j2`; no Track 1 slice writes the kit JS SA379 (a) owns |
| 2 | SA380 (e) → SA381 (c) → SA383 (b) | SA381 (c) ← SA379 (b); SA383 (b) ← SA379 (b) | SA377 (b), SA382 (c), SA384 (e) | `qs_ui` templatetags with Track 1; SA380 (e) edits only the `<head>` title/meta region of `base.html.j2` |
| 3 | SA379 (a) → SA382 (c) → SA384 (e) | SA382 (c) ← SA379 (b), SA380 (e), SA377 (c); SA384 (e) ← SA379 (b), SA380 (e) | SA379 (c) | SA379 (a) owns the kit JS files it creates and `qs-htmx.js`; error pages extend `base.html`, so after SA380 (e) |

**Track states.**

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA379 (b), then SA377 (b) | yes (SA379 (b)) | yes | — | after review, serialized queue | SA377 (b): SA380 (e) merge |
| 2 | SA380 (e) | yes | yes | — | after review, serialized queue | — |
| 3 | SA379 (a) | yes | yes | in progress | after review, serialized queue | — |

SA380 (e), SA377 (b)–(c) and SA378 (b) all edit `base.html` (the last three also generated settings), so they
serialize in that order; SA380 (e) goes first because its dependencies (SA376 (b), SA380 (d)) have
landed. SA379 (b) needs none of them: it ships the browser-check harness on the current shell, so
module browser slices can start; SA379 (c) adds the CSP and htmx checks on what they emit. Slices with
browser checks, error pages or generated templates wait on SA379 and SA380 (e); SA379 (b) lists the
public URLs of modules already moved. SA385 consumes M2. Slice-level edges a ticket row cannot express
(SA380 (e) before SA377 (b); SA379 (a), SA377 (b) and SA378 (b) before SA379 (c); SA382 (c) after SA377 (c); SA381 (c), SA383 (b), SA384 (e) after SA379 (b)) live in the task bodies and
the track board. These are the complete task dependencies.

### Ownership and merge coordination

- Track 1 owns: the SA385 closeout; `quickscale_ui`, theme base templates, generated settings (SA376–SA378, SA379 (b)).
- Track 2 owns: SEO head, sitemaps, URL routing check (SA380); blog, auth and social templates (SA381, SA383, SA384 (d)).
- Track 3 owns: listings, billing, CRM and forms templates and error pages (SA382, SA384 (a)–(c), (e)); the SA379 (a) kit failure-detection library.
- One active delivery per track. Reviewed merges into `v90` go one at a time.
- **Conflict surface:** this roadmap, CHANGELOG, audits, `project_contract.yml`, `decisions.md`,
  `module_conventions.md`, `.github/workflows/`, convention/gate tests and generated-project locks
  serialize at merge. SA385 owns shared guides, CHANGELOG, audit status, this roadmap and generated docs at milestone close.
- Parallel work requires disjoint write ownership and isolated databases, Compose projects and ports
  ([execution policy](validation_policy.md#candidate-review-and-integration)). Run shared checks after the join.

### Resuming a track

Before using this file's next-task state, check the branch, its divergence from `v90`, staged and
untracked changes and any merge in progress. Preserve work: checkpoint an explicit file list; never
`git add .`, drop a stash or reset destructively.
Merge `v90` into the track checkout and resolve there. Recheck prerequisites and write ownership, run
the roadmap consistency suite and the task's focused checks. Merge only the reviewed delivery through
the serialized queue, then update the track states.

## Work

Paths are starting points, not permission for unbounded changes. Every task includes its regression
tests, relevant guards, user/operator guidance, audit reconciliation and one CHANGELOG line on delivery.
Close a task with `[x]`, collapse it to its title; a finding closes after its last slice, not its first.

### Track 1 — Generated frontend, guidance and org API

- [x] **SA363 — Spike the own UI kit widgets against shadcn.**

- [x] **SA365 — Move the theme to Tailwind 4 with generated template scanning.**

- [x] **SA367 — Write the kit component classes.**

- [x] **SA370 — Verify and document the combined release.**

#### Milestone M2 — kit and base (design system steps 4–5)

Plan: [shared-design-system.md](../planning/shared-design-system.md) §§ 4, 5, 7. Every M2 task
assesses the vintage gate and ships adoption steps for user-owned theme files.

- [x] **SA375 — Build the kit partials.**

- [x] **SA388 — Ship `quickscale-ui` as a lockstep distribution.**

- [x] **SA389 — Declare the kit version and stamp the kit stylesheet.**

- [x] **SA376 — Ship the new `base.html`, form renderer and `qs_icon`.**

- [ ] **SA377 — Turn on the strict CSP. Tier 2-full; Track 1.**
  **Scope:** (a) ✓ kit pieces only, no `base.html` or settings edit: the CSRF-cookie → `X-CSRFToken`
  kit script as a new file under `quickscale_ui/.../js/` and the `@alpinejs/csp` build in the theme
  `package.json`. (b) list every inline script and style on generated pages and the SPA shell, remove
  them, load the (a) pieces and send the § 4 policy as `Content-Security-Policy-Report-Only`; one
  inline it cannot remove stops the slice. (c) switch the header to enforcing, with the adoption step.
  **Files:** generated settings template, `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/templates/base.html.j2`, `quickscale_ui/src/quickscale_ui/static/quickscale_ui/js/`,
  theme `package.json`, CSP tests.
  **Acceptance:** (a) under the kit test settings an htmx POST passes CSRF via the kit script, with a
  rejecting control (no token → 403); the theme builds with the CSP Alpine build. (b) generated pages,
  SPA shell and admin report zero violations (the generated-project CSRF check rides SA378 (b)).
  (c) an injected inline script is blocked. **Dependencies:** (a) ✓; (b) SA380 (e) (shared `base.html`; the Report-Only header needs no
  report endpoint, so it no longer waits on SA379 (a)); (c) after (b). **Sizing:** (c) is the risky all-page transition, alone. why → design system step 4

- [ ] **SA378 — Implement the htmx rulebook. Tier 2-full; Track 1.**
  **Scope:** § 7 rules on `django-htmx`. (a) ✓ kit library. (b) generated projects add the
  middleware and `django-htmx`, and `base.html` gets the `#qs-messages` out-of-band region.
  **Files:** (b) `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/templates/base.html.j2`, generated settings template, generator tests.
  **Acceptance:** one test per rule, each with a rejecting control (a 403 out-of-band message shows,
  an expired session redirects the full page, a fragment URL opened directly returns the page) on a
  fresh generated project. **Dependencies:** (b) SA377. **Sizing:** settled rule text, one owner. why → design system step 4

- [ ] **SA379 — Detect JS failures (P10). Tier 2-full; (a) Track 3, (b) Track 1.**
  **Scope:** (a) library only, no generated file: global htmx error handler, JS-error and
  CSP-violation reporting (`report-to`) with its report view, island mount-failure state,
  `data-qs-ready`, tested under `quickscale_ui/tests/settings.py`. (b) the generated Playwright
  harness and three checks on the current shell: JS-off public URL list (modules already moved), JS-on
  page errors (`pageerror`/console), asset URLs return 200; CI runs them. (c) the CSP-violation check
  and the `data-qs-ready` wait, on the SA377 (b) header and SA378 (b) rules. **Files:** (a)
  `quickscale_ui/src/quickscale_ui/static/quickscale_ui/js/`, CSP report view, `quickscale_ui/tests/`.
  (b), (c) `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/e2e/`,
  `quickscale_core/src/quickscale_core/generator/templates/github/workflows/ci.yml.j2`, generator tests.
  **Acceptance:** (a) each handler and report path has a rejecting control under the kit test
  settings; (b), (c) each check fails on a seeded fault and passes on a fresh project; release gate
  green (CI touched). **Dependencies:** (a) none; (b) none; (c) SA379 (a), SA377 (b), SA378 (b).
  **Sizing:** CI infrastructure, so release gate. why → design system step 4

- [ ] **SA380 — Fill the head and serve real 404s. Tier 2-full; Track 2.**
  **Scope:** (a) ✓ `qs_head` library and sitemaps. (b) ✓ URL-prefix overlap check. (c) ✓ module
  404/410/301 and JSON-LD payloads. (d) ✓ the SPA catch-all narrows to the declared shell routes, so an
  unmatched URL returns 404. (e) `base.html` renders `qs_head` (title, description, Open Graph,
  canonical, JSON-LD).
  **Files:** (d) generated `urls.py` template, generator tests. (e) `base.html.j2`, generator tests.
  **Acceptance:** (d) every shell route still serves the SPA and a random URL returns 404 on a fresh
  generated project. (e) the head renders the page's `seo` including JSON-LD.
  **Dependencies:** (d) none (no `base.html` or settings edit); (e) SA376 (b), after (d); it goes
  before SA377 (b) on `base.html`.
  **Sizing:** (d) changes routing for every page, so it is its own slice. why → design system step 5

#### Milestone M2 — module templates (steps 6–8, 10)

Each step moves module templates onto kit partials, deletes the module CSS, adds its public URLs
to the SA379 JS-off list and assesses the module's vintage gate. Template strings a slice writes or
moves are marked with `{% translate %}` / `{% blocktranslate %}`; `LocaleMiddleware` stays off
(design-system § 7, round 15).

- [ ] **SA381 — Move the blog onto kit partials. Tier 2-fast; Track 2.**
  **Scope:** step 6. (a) ✓ templates on partials. (b) ✓ htmx fragments. (c) browser checks; add the public URLs to the SA379 JS-off list.
  **Files:** `quickscale_modules/blog/src/quickscale_modules_blog/`
  templates, static; tests. **Acceptance:** (c) JS-off pages complete; blog integration suite.
  **Dependencies:** (c) SA379 (b), SA380 (e).
  **Sizing:** one module, set pattern.
  why → design system step 6

- [ ] **SA382 — Move listings onto kit partials. Tier 2-full; Track 3.**
  **Scope:** step 7. (a) ✓ templates on partials. (b) ✓ htmx filter fragments. (c) gallery via Alpine and `<dialog>`, browser checks, public URLs in the SA379 list.
  **Files:** `quickscale_modules/listings/src/` templates, static; tests.
  **Acceptance:** listings integration; (c) Back after a pushed URL
  returns the full page; gallery passes axe and keyboard.
  **Dependencies:** (c) SA379 (b), SA380 (e), SA377 (c). **Sizing:** history and gallery behavior need discovery. why → design system step 7

- [ ] **SA383 — Move auth onto kit partials. Tier 2-full; Track 2.**
  **Scope:** step 8. (a) ✓ allauth templates on partials. (b) login, signup, reset, verify and MFA browser flows JS-off and JS-on on a generated
  project. **Files:** `quickscale_modules/auth/src/quickscale_modules_auth/templates/`, static; tests.
  **Acceptance:** (b) flows pass JS-off and JS-on. **Dependencies:** (b) SA379 (b), SA376 (b). **Sizing:** many allauth templates, one pattern; flows need browser checks.
  why → design system step 8

- [ ] **SA384 — Move the remaining module templates. Tier 2-full; Track 3.**
  **Scope:** step 10. (a) ✓ billing. (b) ✓ CRM. (c) ✓ forms. (d) ✓ Track 2: social link tree and embeds on kit partials instead of a React surface; their public URLs join the SA379 JS-off list (browser checks ride SA379 (b)). (e) error pages.
  **Files:** per slice, the module's templates/static/tests; (d) `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/templates/social/`.
  **Acceptance:** each module's integration suite; no module CSS left; error pages render with the
  kit. **Dependencies:** (d) none; it keeps the current `base.html` blocks and moves with the SA376 (b) adoption step. (e) SA379 (b), SA380 (e). **Sizing:** one slice per module.
  why → design system step 10

- [ ] **SA385 — Verify and document milestone M2. Tier 2-full; Track 1.**
  **Scope:** release gate, design-system plan status, CHANGELOG, roadmap. **Files:** CHANGELOG, this
  roadmap, `shared-design-system.md`. **Acceptance:** `make ci-e2e`, then `make release-gate` green.
  **Dependencies:** SA382, SA383, SA384, SA388, SA389. Also fills out the SA390–SA393 bodies from
  what M2 taught. why → milestone closeout

#### Milestone M4 — SPA retirement, islands, dark mode, drift guard (steps 11–14)

Coarse tickets (2026-11-11): scope, files, acceptance and sizing are written at M2 close (SA385).

- [ ] **SA390 — Retire the SPA. Tier 2-full; Track 1.**
  Scope: step 11. Dependencies: SA385.
- [ ] **SA391 — Ship the island convention. Tier 2-full; Track 3.**
  Scope: step 12. Dependencies: SA385.
- [ ] **SA392 — Add dark mode. Tier 2-full; Track 1.**
  Scope: step 13; shares `base.html` with
  SA390, so it follows it. Dependencies: SA390.
- [ ] **SA393 — Add the drift guard. Tier 2-full; Track 1.**
  Scope: step 14. Dependencies: SA391, SA392.

### Track 2 — Module service and model behavior

- [x] **SA386 — Split `qs_ui.py` under the large-file limit.**

- [x] **SA364 — Move crm, forms and orgs logic into services.**

- [x] **SA373 — Rename module settings to `QS_<MODULE>_*`.**

### Track 3 — Lifecycle, DR and CLI contracts

- [x] **SA387 — Bring the convention guards under CC 21.**

- [x] **SA369 — Decompose the `qs` naming migration.**

- [x] **SA371 — Make the convention guards stem-agnostic.**

- [x] **SA374 — Move repo tooling env vars off `QS_`.**

- [x] **SA372 — Rename core, CLI, deploy and backups env vars.**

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
| Templates-first design system | Steps 4–8 and 10 are M2 (SA375–SA385, SA388, SA389); steps 11–14 are M4 (SA390–SA393). Naming slices: table below. Plan: [shared-design-system.md](../planning/shared-design-system.md) § 5. | M2 (SA385) |
| Headless theme | [headless-theme.md](../planning/headless-theme.md) MVP after the design-system release. Needs a headless decision batch first: API framework (DRF vs django-ninja), story ID. DRF stays and theme switching is refused permanently (2026-11-11); scheduled only when a real project needs an API-only backend. | design-system release; a concrete consumer |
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
