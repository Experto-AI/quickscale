# QuickScale Development Roadmap

> Related docs: [Architecture audit](../others/arch-audit.md) | [Technical audit](../others/tech-audit.md) | [Coherence audit](../others/coherence-audit.md) | [Architecture](module_architecture.md) | [Technical guide](development.md) | [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)
>
> Findings basis: the audits of `e885a1077edcad4d4b931eca9f422d1fdddd8f0e` (2026-11-04). 0.89.0 closed
> the previous schedule; this schedule addresses the new findings only.
>
> Open work only. Closed work is one line in the CHANGELOG; evidence for each finding lives in the audits.

## Goal and finish line

1. The templates-first design system ([plan](../planning/shared-design-system.md)) is scheduled
   up to its next decision gate: step 4 after SA367 + SA368; naming slices after SA369.
2. SA339 production activation stays a watch until the first real upload or erasure.
3. Every open audit finding is a Tier 1/2 task below or a retained watch with a trigger.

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
| SA363 | Kit widget spike: our own kit against shadcn, axe and keyboard | 1 | — | Required |
| SA364 | Move crm, forms and orgs logic into services | 2 | — | Required |
| SA365 | Tailwind 4, `oklch()` tokens and generated template scanning | 1 | SA363 | Required |
| SA366 | Decision batch D1: design-system "decide now" items and text corrections | 1 | — | Required |
| SA367 | Kit component classes on the tokens | 1 | SA363, SA365 | Required |
| SA368 | Decision batch D2: kit and base decisions before step 4 | 1 | SA366 | Required |
| SA369 | Decompose the `qs` naming migration into contained slices | 3 | SA363, SA366 | Required |
| SA370 | Verify and document the combined release | 1 | SA363, SA364, SA365, SA366, SA367, SA368, SA369 | Required |

A dash means independent of every other row. Table order adds no implicit edges.

Track N maps to worktree **wt-trackN**, checked out at `../quickscale-wt-trackN`. Integration goes into
`v90`.

```text
         N                O                   P
Track 1: SA366 ─► SA363 ─► SA365 ─► SA368 ─► SA367 ─► SA370 (release close)
Track 2: SA364 (a) ─► SA364 (b) ─► SA364 (c)
Track 3:                  SA369
Next ready work: SA366 (Track 1) and SA364 (a) (Track 2), in parallel
```

Arrows show queue order. Only the tables' dependencies require a predecessor to complete and merge.
Waves are a preferred capacity schedule, not a global barrier. If a task blocks, skip its dependents
and continue with ready independent work on that track.
Mark landed tasks with ✓.

### Track board

**Track queues.**

| Track | Queue (in order) | Depends on (cross-track) | Blocks | Shared files / conflict notes |
|---|---|---|---|---|
| 1 | SA366 → SA363 → SA365 → SA368 → SA367 → SA370 | SA370 ← all tickets | SA369 | Generated theme `frontend/`, new `quickscale_ui` package; owns roadmap/CHANGELOG at closeout |
| 2 | SA364 (a) → (b) → (c) | — | — | crm, forms, orgs module services, views and serializers |
| 3 | SA369 | SA369 ← SA363, SA366 | SA370 | Writes only its slice plan |

**Track states.**

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA366 | yes: no dependencies | yes | after D1 is recorded | after review, serialized queue | — |
| 2 | SA364 (a) | yes: no dependencies | yes | module and API tests unchanged | after review, serialized queue | — |
| 3 | SA369 | no: waits on SA363, SA366 | yes | reviewed slice plan | — | SA363, SA366 |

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
| SA363 | design system M0: kit widget spike | 2-full | 1 | — | N |
| SA364 (a) | binding rule gap: crm serializers hold logic | 2-full | 2 | — | N |
| SA364 (b) | binding rule gap: forms views hold logic | 2-full | 2 | SA364 (a) | O |
| SA364 (c) | binding rule gap: orgs views hold logic | 2-full | 2 | SA364 (b) | P |
| SA365 | design system step 2: Tailwind 4 and `@source` scanning | 2-full | 1 | SA363 | O |
| SA366 | design system decisions D1: P1–P5, P16–P21 | 1 | 1 | — | N |
| SA367 | design system step 3: component classes | 2-full | 1 | SA363, SA365 | P |
| SA368 | design system decisions D2: P6–P10, htmx rulebook | 1 | 1 | SA366 | O |
| SA369 | design system step 0: naming migration decomposition | 2-full | 3 | SA363, SA366 | O |
| SA370 | release closeout; audit status reconciliation | 2-full | 1 | SA363, SA364, SA365, SA366, SA367, SA368, SA369 | P |

SA364 (services) is independent of the kit chain. SA363 sets the widget pattern SA365 and SA367
build on; SA366 fixes P1, P2 and P5 for SA363, SA365 and SA369; SA368 needs D1. SA369 waits for the
spike so a failed exit bar reopens the kit before renames are planned. These are the complete task dependencies.

### Ownership and merge coordination

- Track 1 owns: the generated theme, `quickscale_ui`, design-system docs and decision records.
- Track 2 owns: crm, forms and orgs services, views and serializers.
- Track 3 owns: the naming-migration slice plan.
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

- [x] **SA351 — Enforce publish membership for local and hosted gates.**

- [x] **SA352 — Preserve publication recovery files across retries and interrupts.**

- [x] **SA353 — Accept blank optional form fields.**

- [x] **SA358 — Correct module admission guidance and its review step.**

- [x] **SA349 — Paginate organizations and migrate every consumer together.**

- [x] **SA360 — Preserve whitespace in PostgreSQL child-process passwords.**

- [x] **SA361 — Verify and document the combined release.**

- [x] **SA362 — Clear the pre-existing quality-gate debt.**

- [ ] **SA363 — Spike the own UI kit widgets against shadcn. Tier 2-full.**
  **Scope:** milestone M0 of [shared-design-system.md](../planning/shared-design-system.md) § 5
  step 1. In a new `quickscale_ui` package, build button, card and badge as component classes and
  `qs_ui` template tags, plus one Alpine dropdown (`@alpinejs/csp` build, `@alpinejs/focus`) that
  expresses state through Radix's `data-state` / `aria-*` attributes. Runs on a scratch Tailwind 4
  setup; it does not change the generated theme. No generated output changes.
  **Files:** new `quickscale_ui/` package (classes CSS, tags, one widget script), a comparison page
  and its tests.
  **Acceptance:** each widget passes its WAI-ARIA Authoring Practices keyboard pattern and axe at
  WCAG 2.2 AA (proposal P1, provisional); states are styled by the same selectors as the shadcn
  counterpart; a written per-widget effort estimate for the remaining kit. A failed exit bar
  reopens the kit decision before SA365 or the naming migration.
  **Dependencies:** none.
  why → design system M0

- [ ] **SA365 — Move the theme to Tailwind 4 with generated template scanning. Tier 2-full.**
  **Scope:** step 2 of the plan doc: `tailwind.preset.js` becomes CSS `@theme`; `tokens.css` values
  convert from HSL triplets to `oklch()` mapped through `@theme inline`; the generator writes an
  `@source` list for project `templates/`, each embedded `modules/<name>/` and `src/islands/`
  (embedded modules only, proposal P2). The SPA keeps building unchanged.
  **Files:** `themes/showcase_react/` package, preset, tokens, CSS entry and Vite config templates;
  the generator code that renders them.
  **Acceptance:** a generated project builds with Tailwind 4; a utility written only in a project or
  embedded-module template is emitted; the SPA renders with the converted tokens; vintage gate
  assessed, with adoption guidance for existing projects (`frontend/design/` is project-owned).
  **Dependencies:** SA363.
  why → design system step 2

- [ ] **SA366 — Decision batch D1: design-system "decide now" items. Tier 1.**
  **Scope:** decide proposals P1–P5 and the text corrections P16–P21 of
  [shared-design-system.md](../planning/shared-design-system.md) § 7 with the owner. Approved items
  move to the decision log (round 10), alternatives to § 9; binding rules go to `decisions.md` and
  [design_system.md](design_system.md). No code. P1 makes the SA363 exit bar final; P2 confirms
  SA365's embedded-only scanning; P5 fixes the manifest schema SA369 plans against.
  **Files:** the plan doc, `decisions.md`, `design_system.md`; the headless doc if P5 changes it.
  **Acceptance:** every item P1–P5 and P16–P21 is decided or explicitly deferred with a trigger;
  no "proposed" item in § 7 "Decide now" remains.
  **Dependencies:** none. Decision gate for SA368 and SA369.
  why → design system § 7 open decisions

- [ ] **SA368 — Decision batch D2: kit and base decisions. Tier 1.**
  **Scope:** decide P6 (`seo_head` vs `qs_head`), P7 (variant sync test), P8 (project-variants
  hook), P9 (`qs_slot` list), P10 (progressive enhancement), and write the htmx rulebook rule text
  (plan doc § 7, "Decisions not described elsewhere"). Same recording rules as SA366.
  **Files:** the plan doc, `design_system.md`, `decisions.md`.
  **Acceptance:** step 4 can be planned with no open decision; the rulebook text is final.
  **Dependencies:** SA366. Decision gate for step 4 (scheduled after SA367 and SA368).
  why → design system § 7 open decisions

- [ ] **SA367 — Write the kit component classes. Tier 2-full.**
  **Scope:** step 3 of the plan doc: one component class file in `@layer components` on the tokens,
  from shadcn's `cva` strings (Basecoat MIT CSS may seed it), for the kit v1 set; states styled only
  through Radix attribute selectors (`data-[state=open]:`, `aria-*`), following the SA363 widget
  pattern. Rendered into the generated `frontend/` as a managed theme file with a version stamp,
  under the managed-file hash guard. No template uses it yet.
  **Files:** `quickscale_ui` CSS source, the theme emission code in `generator.py`, managed-file
  registration, their tests.
  **Acceptance:** a generated project builds and emits every class; the managed file is guarded and
  stamped; vintage gate assessed.
  **Dependencies:** SA363, SA365.
  why → design system step 3

- [ ] **SA370 — Verify and document the combined release. Tier 2-full; Track 1.**
  **Scope:** release gate, audit status reconciliation, CHANGELOG, roadmap. **Files:** CHANGELOG,
  audits, this roadmap. **Acceptance:** `make ci` or `make ci-e2e`, then `make release-gate` green.
  **Dependencies:** SA363–SA369. why → release closeout

### Track 2 — Module service and model behavior

- [x] **SA338 — Give uploaded media an owner and a purge deletion path.**

- [x] **SA344 — Dispatch background restore only after commit.**

- [x] **SA345 — Restore tenant context through database failures.**

- [x] **SA354 — Bound CRM list queries and preserve contact recency.**

- [x] **SA348 — Align SaaS creation and selection with the recorded policy.**

- [x] **SA355 — Validate blog and listing publication bounds.**

- [x] **SA356 — Keep social destinations and cached payloads current.**

- [ ] **SA364 — Move crm, forms and orgs logic into services. Tier 2-full per slice.**
  **Scope:** step 9 of the plan doc, the known gaps of the binding rule in
  [module_architecture.md](module_architecture.md#module-implementation-checklist): API views and
  serializers only validate input, call a service and render the result. Behavior-preserving; no
  API, URL or schema change.
  - [ ] (a) crm: business rules out of serializers into `services.py`.
  - [ ] (b) forms: business rules out of views into `services.py`.
  - [ ] (c) orgs: business rules out of views into `services.py`.
  **Files:** each module's `services.py`, the views or serializers it empties, and their tests; named
  per slice in planning.
  **Acceptance:** existing module and API tests pass unchanged; new service tests cover the moved
  rules; the module conventions check reports no logic in the slice's views or serializers.
  **Dependencies:** none; slices run in order on Track 2.
  why → binding rule gap (plan doc § 8)

### Track 3 — Lifecycle, DR and CLI contracts

- [ ] **SA369 — Decompose the `qs` naming migration. Tier 2-full (discovery only).**
  **Scope:** step 0 of the plan doc, per [naming-conventions.md](../planning/naming-conventions.md)
  "Release work". Inventory every rename (module packages and labels, tables, migration history,
  content types, permissions, RLS, settings and env vars, tooling, theme value `showcase_react` →
  `standard`) and split them into contained Tier 2 slices, each with its rollback path and checks.
  Table renames migrate durable records on two downstream sites: any slice that cannot prove a
  reversible path is flagged for further decomposition, never executed under this queue. No code
  change.
  **Files:** a slice plan added to this roadmap (out-of-scope table until reviewed).
  **Acceptance:** reviewed slice list with files, dependencies and tiers; the data-migration slices
  name their rollback and downstream verification.
  **Dependencies:** SA363 (a failed spike reopens the kit before renames are paid for), SA366 (P5).
  why → design system step 0 (M1)

- [x] **SA336 — Verify generated-project contract adoption by content and make managed/marker upgrades deterministic.**

- [x] **SA342 — Make backup migration identity describe the captured schema.**

- [x] **SA343 — Use the privileged migration launcher after forward restore.**

- [x] **SA346 — Remove embedded dependencies with rollback.**

- [x] **SA347 — Bind interrupted apply progress to immutable intent.**

- [x] **SA350 — Make terminal CLI and batch outcomes truthful.**

- [x] **SA357 — Allow Compose to reconcile its own running backend.**

- [x] **SA359 — Close automated-prompt and documentation discovery gaps.**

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
| Templates-first design system | Scheduled as SA363–SA369; the rest waits on decision batches D3 (P11, before step 11), D4 (P12–P13, before step 12) and D5 (P14–P15, before step 14), each scheduled when its milestone nears. Step 4 needs SA367 + SA368; naming slices need the reviewed SA369 plan. Plan: [shared-design-system.md](../planning/shared-design-system.md) § 5. | SA367, SA368, SA369; batches D3–D5 |
| Headless theme | [headless-theme.md](../planning/headless-theme.md) MVP after the design-system release. Needs a headless decision batch first: API framework (DRF vs django-ninja), theme switching on existing projects, story ID. | design-system release; headless decision batch |
| bap-web follow-ups | Project-owned, not QuickScale tickets: omit the static `/properties/` sitemap entry while listings are disabled (serves not-found with HTTP 200); delete the 12 demo production listings (operator-gated). | bap-web owner |

No slice migrates or deletes durable records. An irreversible transition stays outside the Tier 2 labels.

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
