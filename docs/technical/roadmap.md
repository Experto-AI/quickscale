# QuickScale Development Roadmap

> Related docs: [Architecture audit](../others/arch-audit.md) | [Technical audit](../others/tech-audit.md) | [Coherence audit](../others/coherence-audit.md) | [Architecture](module_architecture.md) | [Technical guide](development.md) | [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)
>
> Findings basis: the audits of `e885a1077edcad4d4b931eca9f422d1fdddd8f0e` (2026-11-04), schemas
> `arch-audit/v11`, `tech-audit/v6`, `coherence-audit/v2` (prompt `deep-coherence-audit/v3`, at
> `6d6f1f86`); no `run` field. 0.89.0 closed the previous schedule; this schedule addresses the new findings only.
>
> Open work only. Closed work is one line in the CHANGELOG; evidence for each finding lives in the audits.

## Goal and finish line

1. The env-var rename ships; naming slices N2+ stay out of scope.
2. M4 (steps 13–14) and M5 (quality check, audits and their fixes, fresh base project, both site
   migrations) pass in order; then SA397 ships v0.90.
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
| v0.90 contents | user decision | One release: env-var rename, M2, M4 and M5. SA397 publishes it after the site migrations pass. |
| bap-web properties (2026-11-12) | design-system § 7 Open | Stays a project-owned app on the kit partials, not moved into `listings`. The property portal chain (SA153, SA154) stays out of scope. |
| Naming scope this release | [naming plan](../planning/naming-conventions.md), user decision | Package and label slices N2–N13 wait for the migration release after M5 and block nothing; the two sites get a second, mechanical pass for them (N15). |
| Migration freeze (MIG) | naming plan § migration freeze | Re-freeze at the migration release: one new `0001_initial` per module under its `qs_` label; downstream sites move by a tested operator script or backup and restore. No edits to frozen files. |
| Module extension model (2026-11-14) | [extension standardization](../planning/module-extension-standardization.md), user decision | Four surfaces: settings, templates, base classes, one behavior mechanism. Behavior goes through a per-module `<Module>Extension` class selected by `QS_<MODULE>_EXTENSION`; events go through post-commit signals; provider swaps are a `get_backend()` method. Each `module.yml` declares `extension_surfaces`. Only notifications migrates now; other modules migrate when a real project needs the extension point. No hook registry. |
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
| SA393 | M4: drift guard (step 14) | 1 | — | Required |
| SA401 | M4: performance budgets (P15) | 1 | SA393 | Required |
| SA402 | M4: public caching helper | 3 | — | Required |
| SA394 | M5: full quality check | 1 | SA401, SA402 | Required |
| SA398 | M5: human-launched arch/tech/coherence audits | 1 | SA394 | Required |
| SA399 | M5: schedule the audit findings | 1 | SA398 | Required |
| SA400 | M5: full quality check again and fresh base project | 1 | SA399 | Required |
| SA395 | M5: migrate experto-ai-web (step 15) | 1 | SA400 | Required |
| SA396 | M5: migrate bap-web (step 15) | 1 | SA395 | Required |
| SA397 | M5: release v0.90 | 1 | SA396 | Required |
| SA403 | Extension: declare `extension_surfaces` | 2 | — | Optional |
| SA404 | Extension: core `get_extension()` helper | 2 | — | Optional |
| SA405 | Extension: notifications extension class | 2 | SA403, SA404 | Optional |
| SA406 | Extension: four-surface contract doc | 2 | SA405 | Optional |

A dash means independent of every other row. Table order adds no implicit edges.

Track N maps to worktree **wt-trackN**, checked out at `../quickscale-wt-trackN`. Integration goes into
`v90`.

```text
         M4                                    M5
Track 1: SA393 (c2) ─► SA401 (b) ─► SA394 ─► SA398 (human) ─► SA399 ─► SA400 ─► SA395 ─► SA396 ─► SA397
Track 2: ✓ SA393 (c1) ─► SA403 ─► SA404 ─► SA405 ─► SA406   (optional for v0.90)
Track 3: SA401 (a) ─► SA402 ───────────┘
Next ready work: SA401 (a) (Track 3); SA393 (c2) (Track 1); SA403 (Track 2).
```

Arrows show queue order. Only the tables' dependencies require a predecessor to complete and merge.
Waves are a preferred capacity schedule, not a global barrier. If a task blocks, skip its dependents
and continue with ready independent work on that track. Mark landed tasks with ✓.

### Track board

**Track queues.**

| Track | Queue (in order) | Depends on (cross-track) | Blocks | Shared files / conflict notes |
|---|---|---|---|---|
| 1 | SA393 (c2) → SA401 (b) → SA394 → SA398 → SA399 → SA400 → SA395 → SA396 → SA397 | SA394 ← SA401 (a), SA402 (Track 3) | — | Owns theme `e2e/` (SA393 (c2), SA401 (b)) and `ci.yml.j2` (SA401 (b)); the SA392 shell/settings changes landed |
| 2 | SA403 → SA404 → SA405 → SA406 | — | — | Owns `quickscale_ui/tests/snapshots/` (SA393 (c1) landed); every `module.yml` and the new conventions check (SA403), `runtime/extensions.py` (SA404), notifications (SA405), `module-extension.md` (SA406). `module_conventions.md` and convention tests serialize at merge |
| 3 | SA401 (a) → SA402 | — | SA394 | Owns the generated pytest/conftest (SA401 (a), SA402), the `quickscale_ui` caching helper and generated settings (SA402); SA401 (a) and SA402 merge one after the other |

**Track states.**

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA393 (c2) | yes | yes | after the pinned visual lane and review | after review, serialized queue | — |
| 2 | SA403 | yes | yes | after the seeded mismatch controls fail | after review, serialized queue | — |
| 3 | SA401 (a) | yes | yes | after the seeded extra script and query fail | after review, serialized queue | — |

### Audit integration — tiering, tracks and batches

| Task | Audit finding(s) / gap | Tier | Track | Depends on | Wave |
|---|---|---|---|---|---|
| SA393 | design system step 14 | 2-full | 1: SA393 (c2) | — | M4 |
| SA401 | design system P15 (round 13) | (a) 2-fast; (b) 2-full | 3: SA401 (a); 1: SA401 (b) | (a) none; (b) SA393 | M4 |
| SA402 | design system § 4 "Caching" (round 13) | 2-full | 3 | after SA401 (a) on Track 3 (shared pytest setup) | M4 |
| SA394–SA400 | step 15; next audits | 1–2-full | 1 | serial chain | M5 |
| SA403 | extension standardization, rollout step 1 (option A) | 2-fast | 2 | — | optional |
| SA404 | extension standardization, rollout step 2 (option B helper) | 2-fast | 2 | — | optional |
| SA405 | extension standardization, rollout step 3 | 2-full | 2 | SA403, SA404 | optional |
| SA406 | extension standardization, rollout step 6 | 1 | 2 | SA405 | optional |

SA393 (c2) consumes the merged dark shell and the pinned visual lane.
SA401 (b) follows it because both write theme `e2e/`. SA401 (a) and SA402 need neither and run on
Track 3, one after the other, because both touch the generated pytest setup. SA394 joins all three.
M5 is serial. SA403 and SA404 are independent; SA405 consumes both (it declares
`extension_class` and calls `get_extension()`); SA406 documents the pattern SA405 validated. The
extension chain is optional: it joins nothing in M5, and what has not merged when SA394 starts
moves to the next release. These are the complete task dependencies.

### Ownership and merge coordination

- Track 1 owns: theme base templates, theme `e2e/`, `ci.yml.j2`; M4/M5 closeouts.
- Track 2 owns: `quickscale_ui/tests/snapshots/`, the snapshot-update command, pinned image (SA393 (c1) landed); every module's `module.yml` and the extension-surfaces check (SA403); `quickscale_core/runtime/extensions.py` (SA404); the notifications module (SA405); `module-extension.md` (SA406).
- Track 3 owns: generated pytest/conftest, generated settings, the `quickscale_ui` caching helper (SA401 (a), SA402).
- One active delivery per track. Reviewed merges into `v90` go one at a time.
- **Conflict surface:** this roadmap, CHANGELOG, audits, `project_contract.yml`, `decisions.md`,
  `module_conventions.md`, `.github/workflows/`, convention/gate tests and generated-project locks
  serialize at merge. SA397 owns shared guides, CHANGELOG, audit status, this roadmap and generated docs.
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

- [x] **SA377 — Turn on the strict CSP. Tier 2-full; Track 1.**

- [x] **SA378 — Implement the htmx rulebook. Tier 2-full; Track 1.**

- [x] **SA379 — Detect JS failures (P10). Tier 2-full; (a) Track 3, (b), (c) Track 1.**

- [x] **SA380 — Fill the head and serve real 404s. Tier 2-full; Track 2.**

#### Milestone M2 — module templates (steps 6–8, 10)

Each step moves module templates onto kit partials, deletes the module CSS, adds its public URLs
to the generated JS-off list and assesses the module's vintage gate. Template strings a slice writes or
moves are marked with `{% translate %}` / `{% blocktranslate %}`; `LocaleMiddleware` stays off
(design-system § 7, round 15).

- [x] **SA381 — Move the blog onto kit partials. Tier 2-fast; Track 2.**

- [x] **SA382 — Move listings onto kit partials. Tier 2-full; Track 3.**

- [x] **SA383 — Move auth onto kit partials. Tier 2-full; Track 2.**

- [x] **SA384 — Move the remaining module templates. Tier 2-full; Track 3.**

- [x] **SA385 — Verify and document milestone M2.**

#### Milestone M4 — SPA retirement, islands, dark mode, drift guard (steps 11–14)

- [x] **SA390 — Retire the SPA. Tier 2-full; Track 1.**

- [x] **SA391 — Ship the island convention.**
- [x] **SA392 — Add dark mode. Tier 2-full; Track 1.**

- [ ] **SA393 — Add the drift guard. (c1), (c2) Tier 2-full; (c1) Track 2, (c2) Track 1.**
  **Scope:** step 14; (a), (b), (c1) landed. (c2) generated-page PNGs, light and dark,
  and partial-vs-island parity for components an island reuses, on the (c1) lane.
  **Files:** (c2) theme `e2e/`. **Acceptance:** each reference fails on a seeded drift and
  regenerates only through the pinned image. **Dependencies:** none open. **Sizing:** one
  owner; references reviewed in the PR. why → design system step 14
- [ ] **SA401 — Add the performance budgets (P15). (a) Tier 2-fast, Track 3; (b) Tier 2-full, Track 1.**
  **Scope:** design-system § 7 "Performance budgets". (1) Blocking asset allowlist: each public
  page without islands loads only htmx, the Alpine CSP build, the kit script and the kit and
  project CSS. (2) Blocking per-page SQL query cap with `django_assert_max_num_queries`.
  (3) Lighthouse CI on the same pages, median of 3, warnings only (LCP ≤ 2.5 s, CLS ≤ 0.1,
  TBT ≤ 200 ms, TTFB ≤ 800 ms); CLS blocks once the SA393 (c2) pages are stable.
  **Slices:** (a) = (1)–(2) as pytest checks on rendered pages, outside theme `e2e/`; (b) = (3).
  **Files:** (a) generated pytest/conftest; (b) theme `e2e/`, `ci.yml.j2`. **Acceptance:** (a) a
  seeded extra script and a seeded extra query each fail; (b) Lighthouse reports on every listed
  page. **Dependencies:** (a) none; (b) SA393 (shares theme `e2e/`). **Sizing:** the `ci.yml.j2`
  touch in (b) runs the release gate. why → design system P15
- [ ] **SA402 — Add the public caching helper. Tier 2-full; Track 3.**
  **Scope:** design-system § 4 "Caching" (round 13), needed by the two site migrations. Project
  setting for public caching (off by default) plus a per-view public decorator/mixin; the helper
  forces `private, no-store` for authenticated or cookie-setting responses; public lifetime
  `max-age=300, stale-while-revalidate=86400`; CSRF-form pages, `/orgs/<slug>/` and the app area
  are never public. CDN purge stays out. **Files:** `quickscale_ui` caching helper, generated
  `settings/base.py.j2`, generated tests; module public views marked where cache-safe.
  **Acceptance:** with caching on, every public URL gives anonymous the public header and no
  `Set-Cookie`, logged-in gets `private`; an unmarked view and a seeded cookie never get public
  headers; with the setting off, no public header anywhere. **Dependencies:** none; runs after
  SA401 (a) on Track 3 (shared pytest setup), tests in new files where possible. **Sizing:** vintage-gate adoption for the settings change. why → design
  system § 4 "Caching"; SA395, SA396

#### Milestone M5 — real-world check (step 15)

The two website migrations are the last proof that everything works. Order: every task above
lands, then SA394, SA398, SA399, SA400, the two sites, the release. **Fix until pass:** a step is
never closed red and the next never starts on a red one. A fault found
in a site migration is fixed in QuickScale (with its test), not by a site-only workaround; the
site itself is fixed only for project-owned code. After a QuickScale fix during SA395 or SA396,
rerun the SA400 checks before continuing. Every push, deploy, restore and deletion is operator-gated.

- [ ] **SA394 — Run the full quality check. Tier 2-full; Track 1.**
  **Scope:** `make ci-e2e`, then `make release-gate`; fix and rerun until green. **Files:** whatever
  the failures name. **Acceptance:** both gates green on one commit. **Dependencies:** SA401, SA402.
  **Sizing:** fixes found by the gates; a fix outside Tier 2 becomes its own ticket. why → M5 gate
- [ ] **SA398 — Run the architecture, technical and coherence audits. Human-launched; Track 1.**
  **Scope:** the human launches the three audit prompts on the SA394-green commit; no AI session
  starts it. **Files:** `docs/others/{arch,tech,coherence}-audit.md`. **Acceptance:** three reports
  audited at the same commit. **Dependencies:** SA394. why → coverage limits below
- [ ] **SA399 — Schedule the audit findings. Tier 1; Track 1.**
  **Scope:** every open SA398 finding becomes a Tier 1/2 ticket or a watch with a trigger; SA400
  depends on those tickets. **Files:** this roadmap. **Acceptance:** FILL-IN CHECKLIST passes.
  **Dependencies:** SA398. why → goal 3
- [ ] **SA400 — Rerun the full quality check and build a fresh base project. Tier 2-full; Track 1.**
  **Scope:** both gates after the audit fixes; generate a project with every module and walk its
  public and logged-in pages JS-off and JS-on. **Files:** whatever the failures name.
  **Acceptance:** gates green and every page renders. **Dependencies:** SA399. why → M5 gate
- [ ] **SA395 — Migrate experto-ai-web. Tier 2-full; Track 1.**
  **Scope:** step 15, smallest site first. (a) port pages, logged-in screens and tokens to Tailwind 4
  locally, green. (b) operator-gated deploy after a tested deploy-revert drill. **Files:** the site
  repo; QuickScale fixes with their tests. **Acceptance:** served pages and login pass on the live
  site; revert restores the previous revision. **Dependencies:** SA400; (b) after (a).
  **Sizing:** the deploy is its own slice. why → design system step 15
- [ ] **SA396 — Migrate bap-web. Tier 2-full; Track 1.**
  **Scope:** step 15. (a) port search, gallery, contact questionnaire and logged-in screens locally;
  `properties` stays project-owned on the kit partials. (b) operator-gated deploy with a tested
  revert. (c) after a verified backup, drop the static `/properties/` sitemap entry and delete the
  12 demo listings (operator-gated). **Files:** the site repo; QuickScale fixes with their tests.
  **Acceptance:** as SA395; (c) row count drops by exactly 12 and the backup restores them.
  **Dependencies:** SA395; each slice after the previous. **Sizing:** deletion isolated in (c).
  why → design system step 15
- [ ] **SA397 — Release v0.90. Tier 2-full; Track 1.**
  **Scope:** when SA395, SA396 and SA400 are green on the final commit: `make release-gate`, merge
  `v90` into `main`, tag, publish, release notes. Tag push and PyPI upload are operator-gated.
  **Files:** CHANGELOG, `docs/releases/`, version pins. **Acceptance:** the tag's wheels install.
  **Dependencies:** SA396. why → goal 2

### Track 2 — Module service and model behavior

- [x] **SA386 — Split `qs_ui.py` under the large-file limit.**

- [x] **SA364 — Move crm, forms and orgs logic into services.**

- [x] **SA373 — Rename module settings to `QS_<MODULE>_*`.**

#### Module extension standardization

Plan: [module-extension-standardization.md](../planning/module-extension-standardization.md)
§ "Definitions of the new pieces". Optional for v0.90; nothing here blocks M5.

- [ ] **SA403 — Declare extension surfaces in every manifest. Tier 2-fast; Track 2.**
  **Scope:** rollout step 1 (option A). Add `extension_surfaces` to all 12 `module.yml` files from
  the closed vocabulary (`settings`, `templates`, `base_classes`, `extension_class`, `signals`;
  `settings` required), matching what each README's `## Extending` already says. Add a new Module
  Conventions rule and check: each value is named under the README's `### Structured extension
  points` (rule 38's headings stay fixed); `extension_class` ⇔ `extension.py` with
  `<Module>Extension`; `signals` ⇔ `signals.py` with a `Signal`; `templates` ⇔
  `templates/<app label>/`. No runtime behavior changes.
  **Files:** `quickscale_modules/*/module.yml`, `scripts/module_conventions/` (new check),
  `scripts/tests_module_conventions/test_extension_surfaces.py`, `docs/technical/module_conventions.md`,
  module READMEs only where a surface is not yet named.
  **Acceptance:** all 12 modules pass. Negative controls: an unknown value, a missing `settings`,
  `signals` without `signals.py`, and `signals.py` without the declaration each fail; positive
  control: orgs' `signals` declaration passes.
  **Dependencies:** independent of every other delivery.
  **Sizing:** manifest data plus one check; the 12 manifest edits are mechanical, so the slice-size
  limit applies to the check code. why → extension standardization, option A
- [ ] **SA404 — Add the core `get_extension()` helper. Tier 2-fast; Track 2.**
  **Scope:** rollout step 2. `get_extension(module)` reads `settings.QS_<MODULE>_EXTENSION`,
  imports it, requires a subclass of the module's default class, caches one instance per module,
  and clears the cache on `setting_changed`. A system check fails startup on a bad path or a
  non-subclass. No module uses it yet.
  **Files:** `quickscale_core/src/quickscale_core/runtime/extensions.py`, its checks registration,
  `quickscale_core/tests/test_runtime_extensions.py`.
  **Acceptance:** the default class resolves; an override subclass resolves; `override_settings`
  swaps the instance. Negative controls: a bad dotted path and a non-subclass each fail the system
  check.
  **Dependencies:** independent of every other delivery.
  **Sizing:** one new core module with no callers. why → extension standardization, option B
- [ ] **SA405 — Ship the notifications extension class. Tier 2-full; Track 2.**
  **Scope:** rollout step 3, the pilot. `NotificationsExtension` in `extension.py` with
  `get_backend()` (the provider swap, option E) and only the methods an existing caller needs;
  `QS_NOTIFICATIONS_EXTENSION` declared in `module.yml` with the module's class as default;
  notifications' delivery code calls `get_extension("notifications")`; the manifest adds
  `extension_class`; the README documents subclassing. Assess the vintage gate for the new
  setting; existing projects keep today's behavior with no edit.
  **Files:** `quickscale_modules/notifications/src/quickscale_modules_notifications/extension.py`,
  its delivery/services module, `module.yml`, `README.md`, notifications tests.
  **Acceptance:** with the default class, current notification tests pass unchanged; a test
  subclass overriding `get_backend()` receives the send; the SA403 check passes with
  `extension_class` declared and fails if `extension.py` is removed.
  **Dependencies:** consumes SA403's merged check and SA404's merged helper.
  **Sizing:** one module, a new setting and an unchanged default path; discovery of the backend
  call sites makes it 2-full. why → extension standardization, rollout step 3
- [ ] **SA406 — Rewrite the extension contract to the four-surface model. Tier 1; Track 2.**
  **Scope:** rollout step 6. `module-extension.md` lists settings, templates, base classes and the
  extension class (with signals as the event companion); service APIs become "public API", managed
  files leave the list; the signal naming and post-commit rule is written down; notifications is the
  worked example. Mark the planning doc's rollout steps 1–3 and 6 done.
  **Files:** `docs/technical/module-extension.md`,
  `docs/planning/module-extension-standardization.md`.
  **Acceptance:** README conformance and doc link checks pass; every surface in the doc maps to an
  `extension_surfaces` value.
  **Dependencies:** consumes SA405's merged pilot.
  **Sizing:** docs only. why → extension standardization, rollout step 6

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
| Template eject | `quickscale eject <module> <template>` copies a module template into the project and records its version and hash; `quickscale status` reports upstream drift (extension standardization, option G; Tier 2-full). | a project customizes module templates |
| Headless theme | [headless-theme.md](../planning/headless-theme.md) MVP after the design-system release. Needs a headless decision batch first: API framework (DRF vs django-ninja), story ID. DRF stays and theme switching is refused permanently (2026-11-11); scheduled only when a real project needs an API-only backend. | design-system release; a concrete consumer |

**Naming migration slices (reviewed; unscheduled).** MIG and ENV are decided (see Decisions locked);
The env renames in N9, N13, N14 and each module slice are SA372/SA373. Unchanged: product packages,
the `quickscale` CLI, `quickscale.yml`, distribution names, the `quickscale_modules/` workspace, `QS_SKIP_POETRY_LOCK`, `__QS_ENV__`.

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
| Per-module extension classes (extension standardization, rollout step 4) | 2 | A real project needs to change a module's behavior (auth, billing, storage, orgs, social, crm, blog, listings). Add that module's `<Module>Extension` with only the methods that project needs, following SA405; no speculative methods. |
| SA339 production activation (arch `media-ownership-unmodeled`) | 1–3 | First real upload/erasure requiring restore-surviving purge authority. First establish legacy history and retention authority, media identity, fail-closed coverage of every restore entry and a tested recovery path; then decompose into Tier 1/2 tasks or keep out of scope. Until then, refuse recovery that cannot prove recorded purges survive. |

**Audit-side watches** (not scheduled until their triggers fire): the
[architecture](../others/arch-audit.md), [technical](../others/tech-audit.md) and
[coherence](../others/coherence-audit.md) audits own deferred findings, watch notes and growth triggers.

**Coverage limits:** see [decisions](decisions.md) and [validation policy](validation_policy.md#candidate-review-and-integration).
Not `complete`: coherence `coverage` rows B–U marked `partial` (P, Q inert). Continuation: SA398 reruns all three audits.
The closeout task does not turn these into blanket closure claims.

## References

- Audits: [architecture](../others/arch-audit.md), [technical](../others/tech-audit.md), [coherence](../others/coherence-audit.md)
- [Adaptive operator guide](../../../adaptive/docs/guides/operator-guide.md)
- [Decisions](decisions.md), [Validation policy](validation_policy.md), [Module extension](module-extension.md)

Changes to this schedule must pass
`poetry run pytest quickscale_core/tests/test_roadmap_consistency.py -q -o addopts= --no-cov`.
