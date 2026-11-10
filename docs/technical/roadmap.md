# QuickScale Development Roadmap

> Related docs: [Architecture audit](../others/arch-audit.md) | [Technical audit](../others/tech-audit.md) | [Coherence audit](../others/coherence-audit.md) | [Architecture](module_architecture.md) | [Technical guide](development.md) | [Decisions](decisions.md) | [Validation policy](validation_policy.md) | [Changelog](../../CHANGELOG.md)
>
> Findings basis: the audits of `e885a1077edcad4d4b931eca9f422d1fdddd8f0e` (2026-11-04), schemas
> `arch-audit/v11`, `tech-audit/v6`, `coherence-audit/v2` (no `run` field; treated as complete).
> 0.89.0 closed the previous schedule; this schedule addresses the new findings only.
>
> Open work only. Closed work is one line in the CHANGELOG; evidence for each finding lives in the audits.

## Goal and finish line

1. The templates-first design system ([plan](../planning/shared-design-system.md)) is scheduled
   through step 3 (SA365, SA367). The naming guards and env-var rename ship (SA371–SA373);
   step 4 and naming slices N2+ stay out of scope.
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
| Naming scope this release | [naming plan](../planning/naming-conventions.md) | v0.90 ships the guard harness (SA371) and the env-var rename (SA372, SA373). Package and label slices N2–N8 wait for the migration release. |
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
| SA365 | Tailwind 4, `oklch()` tokens and generated template scanning | 1 | — | Required |
| SA367 | Kit component classes on the tokens | 1 | SA365 | Required |
| SA371 | Stem-agnostic convention guard harness (naming N1) | 3 | — | Required |
| SA372 | Core, CLI, deploy and backups env-var rename | 3 | SA371, SA367 | Required |
| SA373 | Module settings env-var rename | 2 | SA371 | Required |
| SA374 | Repo tooling env vars to make variables or `_QS_*` (naming N10) | 3 | SA371 | Required |
| SA370 | Verify and document the combined release | 1 | SA365, SA367, SA371, SA372, SA373, SA374 | Required |

A dash means independent of every other row. Table order adds no implicit edges.

Track N maps to worktree **wt-trackN**, checked out at `../quickscale-wt-trackN`. Integration goes into
`v90`.

```text
         O                   P
Track 1: SA365 ─► SA367 ─► SA370 (release close)
Track 2:          SA373 (a) ─► (b) ─► (c) ──────┐
Track 3: SA371 ─► SA374 ─► SA372 (a) ─► (b) ────┴─► SA372 (c)
Next ready work: SA371 (Track 3); SA365 is in delivery on wt-track1
```

Arrows show queue order. Only the tables' dependencies require a predecessor to complete and merge.
Waves are a preferred capacity schedule, not a global barrier. If a task blocks, skip its dependents
and continue with ready independent work on that track.
Mark landed tasks with ✓.

### Track board

**Track queues.**

| Track | Queue (in order) | Depends on (cross-track) | Blocks | Shared files / conflict notes |
|---|---|---|---|---|
| 1 | SA365 (in delivery) → SA367 → SA370 | SA370 ← all tickets | SA372 | Generated theme `frontend/`, `quickscale_ui`; owns roadmap/CHANGELOG at closeout |
| 2 | SA373 (a) → (b) → (c) | SA373 ← SA371 | SA372 (c) | Module packages, READMEs, `module.yml` env declarations |
| 3 | SA371 → SA374 → SA372 (a) → (b) → (c) | SA372 (a) ← SA367; SA372 (c) ← SA373 | SA373 | Conventions scripts/doc first; then `generator.py` env templates after SA367 |

**Track states.**

| Track | Next ticket / slice | Can start | Ready for handoff | Can finish | Can merge | Blocked by |
|---|---|---|---|---|---|---|
| 1 | SA365 | no: active delivery in wt-track1 | yes | Tailwind 4 build, `@source` scanning and converted tokens verified | after review, serialized queue | — |
| 2 | SA373 (a) | no: waits on SA371 | yes | module suites, conventions check | after review, serialized queue | SA371 |
| 3 | SA371 | yes: no dependencies | yes | `make check-module-conventions`, `make check-gate-suites` | after review, serialized queue | — |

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
| SA365 | design system step 2: Tailwind 4 and `@source` scanning | 2-full | 1 | — | O |
| SA367 | design system step 3: component classes | 2-full | 1 | SA365 | P |
| SA371 | naming N1: stem-agnostic guards | 2-full | 3 | — | O |
| SA372 (a) | ENV: core/CLI/deploy names, `RUNTIME_*` | 2-full | 3 | SA371, SA367 | P |
| SA372 (b) | ENV: backups/DR names, `QS_BACKUPS_DB_URL` merge | 2-full | 3 | SA372 (a) | P |
| SA372 (c) | ENV: checker enforces rules 1–4 | 2-fast | 3 | SA372 (b), SA373, SA374 | P |
| SA374 | naming N10: tooling env vars | 2-fast | 3 | SA371 | O |
| SA373 (a–c) | ENV: module `QS_<MODULE>_*` settings | 2-full | 2 | SA371 | O–P |
| SA370 | release closeout; audit status reconciliation | 2-full | 1 | SA365, SA367, SA371–SA374 | P |

SA367 consumes SA365's Tailwind 4 build and tokens. SA371's guards accept either stem, so both renames
build on it. SA372 (a) edits generator env templates, so it follows SA367. SA374 frees the `QS_` namespace that tooling shares today. SA372 (c) turns enforcement on
only after every rename has landed. SA370 consumes all. These are the complete task dependencies.

### Ownership and merge coordination

- Track 1 owns: the generated theme, `quickscale_ui`, design-system docs and decision records.
- Track 2 owns: module packages' settings reads, READMEs and `module.yml` env declarations (SA373).
- Track 3 owns: `scripts/module_conventions/`, `module_conventions.md`, core/CLI/deploy env reads,
  generator env templates, CI workflows and the backups module (SA371, SA372).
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
  **Dependencies:** none.
  why → design system step 2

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
  **Dependencies:** SA365.
  why → design system step 3

- [ ] **SA370 — Verify and document the combined release. Tier 2-full; Track 1.**
  **Scope:** release gate, audit status reconciliation, CHANGELOG, roadmap. **Files:** CHANGELOG,
  audits, this roadmap. **Acceptance:** `make ci` or `make ci-e2e`, then `make release-gate` green.
  **Dependencies:** SA365, SA367. why → release closeout

### Track 2 — Module service and model behavior

- [x] **SA364 — Move crm, forms and orgs logic into services.**

- [ ] **SA373 — Rename module settings to `QS_<MODULE>_*`. Tier 2-full; Track 2.**
  **Scope:** every `QUICKSCALE_<MODULE>_*` setting and env var outside backups becomes `QS_<MODULE>_*`
  (ENV rules 1–3), with readers, `module.yml` declarations, generated `.env` examples, docs and test
  fixtures in the same slice; no fallback read. Slices: (a) billing, social, notifications; (b) analytics,
  storage, crm, forms; (c) blog, listings, orgs, auth and the demo/test fixtures. Packages and labels
  keep their names (N2–N8).
  **Files:** per slice, the modules' `settings`/`apps.py` readers, `module.yml`, READMEs, tests.
  **Acceptance:** `git grep 'QUICKSCALE_<MODULE>_'` for the slice's modules is empty; module integration
  suites and `make check-module-conventions` pass; a leftover old name is not read; vintage gate assessed.
  **Dependencies:** SA371. Serialize with SA367 if a slice touches generator files.
  **Sizing:** mechanical, many edit sites, no data change. why → naming ENV

### Track 3 — Lifecycle, DR and CLI contracts

- [x] **SA369 — Decompose the `qs` naming migration.**

- [ ] **SA371 — Make the convention guards stem-agnostic. Tier 2-full; Track 3.**
  **Scope:** naming slice N1: detectors accept `quickscale_` and `qs_` stems; docs state the target rules.
  **Files:** `scripts/module_conventions/`, `_sa117_lock_parse.py`, `module_conventions.md` rules 1/25/33,
  `repository_layout.md`. **Acceptance:** `make check-module-conventions` and `make check-gate-suites`
  pass with both stems; reject controls still fire. **Dependencies:** none. why → naming N1

- [ ] **SA374 — Move repo tooling env vars off `QS_`. Tier 2-fast; Track 3.**
  **Scope:** naming N10: make/linter knobs (`QS_JOBS`, `QS_CI_PARALLEL`, `QS_PYLINT_*`…) become make
  variables or `pyproject.toml` settings; other tooling names become `_QS_*` (`QS_E2E_*` → `_QS_E2E_*`,
  `QS_DRILL_DATABASE_URL` → `_QS_DRILL_DB_URL`, `QS_BACKUPS_DB_HOST` → `_QS_BACKUPS_DB_HOST`); drop the
  ticket number from `QS_SA142_TIMING_ACCEPTANCE`. `QS_SKIP_POETRY_LOCK` stays (product read).
  **Files:** `Makefile`, `scripts/`, `.github/workflows/`, test conftests, `gate_registry.json`, docs.
  **Acceptance:** `make check-gate-suites` and `make check QUIET=1` pass; `git grep` finds no `QS_` read
  in repo tooling except `QS_SKIP_POETRY_LOCK`. **Dependencies:** SA371. why → naming N10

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
  **Dependencies:** SA371; (a) after SA367; (c) after SA373 and SA374.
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
| Templates-first design system | Step 4 needs SA367; later steps wait on decision batches D3 (P11, before step 11), D4 (P12–P13, before step 12) and D5 (P14–P15, before step 14). Naming slices: table below. Plan: [shared-design-system.md](../planning/shared-design-system.md) § 5. | SA367; batches D3–D5 |
| Headless theme | [headless-theme.md](../planning/headless-theme.md) MVP after the design-system release. Needs a headless decision batch first: API framework (DRF vs django-ninja), theme switching on existing projects, story ID. | design-system release; headless decision batch |
| bap-web follow-ups | Project-owned, not QuickScale tickets: omit the static `/properties/` sitemap entry while listings are disabled (serves not-found with HTTP 200); delete the 12 demo production listings (operator-gated). | bap-web owner |

**Naming migration slices (reviewed; unscheduled).** MIG and ENV are decided (see Decisions locked);
N1 is SA371, N10 is SA374, and the env renames in N9, N13, N14 and each module slice are SA372/SA373. Unchanged: product packages,
the `quickscale` CLI, `quickscale.yml`, distribution names, the `quickscale_modules/` workspace, `QS_SKIP_POETRY_LOCK`, `__QS_ENV__`; SPA retirement and `frontend_resources` stay with steps 11–14.

| Slice | Scope and files | Depends on | Tier | Rollback and checks |
|---|---|---|---|---|
| N2 | `orgs` + `auth` packages: `pyproject.toml`, `src/qs_orgs/` + `src/qs_auth/`, 8 importing modules (58 files), 6 frozen migration imports, manifest copies, `runtime/seam.py`, `manifest/entry_point.py`, `module_wiring.py`, `migration_hashes.py`. | SA371, MIG | 2-full | Revert; `check-module-core-imports`, `check-core-compat`, orgs/auth integration. |
| N3 | `orgs` + `auth` labels: tables, constraints, `django_migrations`, content types, permissions, tenancy refs, `AUTH_USER_MODEL`, user table, template/static/tag/command surfaces, namespaces, manifests, label-derived keys, 6 frozen `dependencies`; RLS policy names stay. | N2, MIG | 2-full | Pre-release backup restore (no live downgrade); migration topology, RLS conformance, orgs/auth integration; downstream table counts and catalog parity. |
| N4 | `analytics` + `storage`: package, label, tag library, command, `app_name`, templates, settings, keys; no migrations or RLS. | N3 | 2-full | Revert; both module integration suites, conventions; downstream table counts. |
| N5 | `notifications` + `backups`: package, label, tables, constraints, `django_migrations`, content types, permissions, commands, templates, manifests, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, conventions; downstream table counts and catalog parity. |
| N6 | `blog` + `listings`: package, label, constraints, 4 migrations, RLS targets, `django_migrations`, content types, permissions, templates/static, namespaces, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, `pg_policies` 22/44 parity, downstream parity. |
| N7 | `crm` + `forms`: package, label, constraints, 3 migrations, composite FKs, RLS targets, `django_migrations`, content types, permissions, commands, settings, keys. | N3 | 2-full | Pre-release backup restore; module integration, composite-FK/RLS conformance, downstream parity. |
| N8 | `billing` + `social`: package, label, constraints, 3 migrations, RLS targets, `django_migrations`, content types, permissions, provider keys, templates, settings. | N3 | 2-full | Pre-release backup restore; module integration, RLS conformance, downstream parity. |
| N11 | Theme identity switch, one atomic green slice: `config_schema.py`, `theme_validation.py`, `generator.py`, `git mv themes/showcase_react themes/standard`, 6 Jinja theme gates, ~10 CLI labels/messages, contract/adoption step, and every affected test/gate pin; serialize with SA365. | SA371 | 2-full | Revert; theme/generator/CLI tests, generated posture/automation, `check-project-contract-vintage`, existing-project apply with adoption. |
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
