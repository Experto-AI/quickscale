Audited: ce5933b7aeed799ebd6537a134d9c277a1c4f6dc (v90) · 2026-11-15 · working tree clean · prompt: deep-architectural-audit v12 · run: complete

## Orientation summary

QuickScale is a Python 3.14/Django 6 code generator, CLI and runtime library with twelve first-party modules embedded into generated projects by git subtree, and since this pass a fourth lockstep distribution, `quickscale-ui` (the UI kit: template partials, the `qs_ui` tag library, the stamped kit stylesheet, htmx helpers, CSP reporting, the public caching helper). Generated projects are Django/PostgreSQL 18 apps, documented as one Railway app service plus PostgreSQL with Docker development. Since the previous pass the generated React SPA was retired (SA390): the theme now renders on Django templates and kit partials, with per-page module islands (SA391), dark mode, a strict CSP, htmx fragments and generated Playwright/Lighthouse checks. Every QuickScale environment variable and setting was renamed to `QS_` with no fallback reads; modules declare `extension_surfaces` and notifications ships the first `<Module>Extension` class. Deployment realities: (A) the maintainer/release toolchain; (B) the generated application. Persistence: local YAML generator state; PostgreSQL rows, local/S3 media, private backup artifacts and the purge-authority journal in the generated app. Configuration axes: twelve selectable modules, solo/SaaS, local/S3 media, local/remote backups, console/Resend delivery, runtime/operator roles; the theme axis now has one legal value. This is a single-maintainer repository run as parallel AI-delivered tracks. **Growth direction:** SA399–SA400, then migrating the two real sites experto-ai-web and bap-web (SA395, SA396) from the SPA theme onto the kit, then v0.90; afterwards an unscheduled migration release that re-freezes module migrations under `qs_` labels. Scope: the generator-to-project upgrade path, the new kit/island frontend, the extension and configuration model, the gate/release toolchain, and re-verification of the recovery and tenancy seams. Leaf business logic and the full frontend interaction layer are sampled.

This pass is a re-run in v12 mode. Enumeration was delegated to six parallel lens workers (delta and measurements; frontend kit; extension and configuration; state, trust and recovery; gates, build and release; lifecycle recheck) and two cold verifiers; the four finding gates, the steelmen, ranking and every status were decided centrally. Scratch ledgers live outside the repository and are not committed evidence.

**Merged with a parallel pass.** A separate agent ran its own v12 pass on the same commit and wrote this file during this pass's investigation. That report has been merged here: its three findings this pass did not have (`contract-step-identity-unbound`, `log-redaction-absent`, `tenant-m2m-through-unprotected`) were spot-verified by the main agent against current source and are ranked; its `station-inventory-open-world` is the same root as `package-roster-hand-enumerated`; its watchlist items are carried below. Where the two passes disagreed, this report keeps its own judgment: `media-ownership-unmodeled` stays open (the parallel pass resolved it), `purge-authority-lifecycle-gap`, `dr-route-transport-unbound` and `recovery-state-host-local` are merged into it rather than ranked separately, `seam-unversioned` is retired, and the `manifest-dsl-vocabulary-growth` trigger is recorded as fired. Content taken from the parallel pass's findings keeps its own anchors and numbers; line numbers were spot-checked, not all re-derived.

### Snapshot and evidence basis

HEAD above; the working tree was clean at start and at the final check; no untracked input was read. The only repository write is this deliverable (pre-write SHA-256 of the prior file: `da4b4d3135a9f454f3ef919e34f50396ce1ecb504ac355f767222bacab5b4419`). No tests, generators, installs, migrations, services, network calls or recovery experiments were run. Measurement scripts read git and files only. Every ranked-finding anchor was reopened in this pass by a cold verifier, and the main agent re-read the key anchors itself.

### Declared architecture

The load-bearing rules, from README, `decisions.md`, `generated_file_ownership.md`, `module_conventions.md` (51 numbered rules), `module-extension.md`, `migration_upgrade_path.md`, the design-system and naming planning documents, and the roadmap's locked decisions:

- `quickscale.yml` is desired state; `.quickscale/state.yml` is the sole applied-state owner; a recovery ledger bound to a canonical intent digest records progress, and mutating commands serialize under the state lock.
- Themes and root project files are user-owned scaffolding; managed regions and managed files are regenerated; upgradable behavior belongs behind the versioned runtime facade and lockstep packages. Every change to emitted templates or the public runtime ships with a classified adoption step (manual steps carry a content check).
- Modules own options, manifests, islands, capabilities and contributions. Module code imports only `quickscale_core.runtime`. Shared namespaces are prefix-checked. The extension model has four surfaces (settings, templates, base classes, one `<Module>Extension` behavior class) with no hook registry; only notifications has migrated.
- Organization isolation uses marker-derived tenant models, scoped managers, forced RLS, a restricted runtime role and an eager role guard.
- Purge is explicit and ordered, records intent in an independent journal before deleting anything, and restore refuses any recovery point it cannot reconcile; production replay is unscheduled.
- A derived gate registry feeds Make, local CI, hosted CI and publish.

No incident export or numeric SLO/RPO/RTO was supplied. The pain record is source and history: per-commit contract steps, gate-pin repair commits (`1d9049de`), and the SA390 retro-edit of 34 earlier adoption targets to `optional`.

### Quality scenarios

| Stimulus | Boundary | Required response / measure | Source · competing quality |
|---|---|---|---|
| A kit release changes shell wiring (scripts, CSP, middleware) | Existing project, user-owned `base.html` and `settings/base.py` | Upgrade without silent breakage; preserve user edits. Target number of hand edits per release: unknown. | Ownership doc, contract gate · ownership versus automatic upgrade reach |
| Migrate an SPA-era site (bap-web, experto-ai-web) onto the kit | User-owned theme, renamed env vars | Site serves, logs in and stays isolated. No leftover variable is silently ignored. | Roadmap SA395/SA396 · migration speed versus safety |
| Restore an older backup after a completed purge, or redeploy the app between purge and restore | DB, media, purge-authority journal, container filesystem | The purged organization stays absent or the restore refuses; backup capture keeps working. RPO/RTO unknown. | SA339; DR source · erasure continuity versus recovery availability |
| Add a new distribution or package root | Gates, CI lanes, release stations | Lint, type, unit, security and version gates cover it without hand edits. | SA388 · gate breadth versus pipeline cost |

### Boundary map and walkthroughs

| Edge | Kind | Invariant owner | Assumption |
|---|---|---|---|
| CLI → resolver → apply (16 steps) → state/ledger | call, shared files | intent gate (`_steps.py:108`), StateManager | Same-intent resume only; atomic replace |
| Update → git subtree → wiring → state | network, build | seal, journal, guard (after the SA362 split) | Exact targets survive interruption |
| Kit package (`quickscale_ui`) ↔ user-owned shell/settings | build/config, public contract | **nobody**: the kit owns `THEME_BOOTSTRAP_SCRIPT`; the project owns copies of its text, its CSP hash and the wiring | Copies stay byte-identical (Finding 2) |
| Module manifest `islands:` → managed registry/shims → user-owned Vite build | build | manifest (single source) | Vite manifest present at render; no startup check |
| Request → tenant middleware → scoped ORM/RLS | authority | managers, RLS, role guard | Unchanged; 22 tenant models |
| Purge → journal (`BASE_DIR/.quickscale/...`) → row transaction → media executors | authority, effect | purge-authority port | **The journal's filesystem must outlive redeploys and match where restore runs** (Finding 5) |
| `quickscale dr` → `docker exec` in the operator's **local** backend container | administrative | DR engine and preflight | The journal read is the operator checkout's (bind mount) |
| Gate registry → Make/CI/publish; package roots per gate | build/trust | each gate's own root list | Roots are hand-listed (Finding 4) |

**Normal path.** `quickscale apply` still has 16 steps. Kit and island outputs are written inside step 3 (`module_wiring_manager.py:345-426`), the kit pin is set by dependency sync, and `pnpm build` runs only in the Docker frontend stage. **Failure branch.** A crash mid-step-3 leaves partially written managed files. The same-intent resume re-renders them deterministically, and no new external effect was added. The render inputs do not include the tool version, but `quickscale check` detects a kit-stamp mismatch afterwards. The lost-acknowledgement behavior of the Railway deploy is unchanged. **Lifecycle transition.** An `update` of an SPA-era project is refused before the pull, with a list of the adoption steps. A per-run flag lets the operator proceed. Adoption records every informational step automatically, plus every manual step whose content check passes against the final files (`contract_vintage.py:326-367`), so a project brought to the final 0.90 templates records the intermediate steps on its own. **Recovery transition.** Restore and media sync pass a refusal-only preflight at all 12 in-repo entry points (`_restore.py:313`, `_media.py:675`). It stays fail-closed after journal loss only while the live database still holds the tombstone (`purge_barrier.py:204-224,311-340`).

### Measurements and history

Filter: no merges; synthetic subtree-split commits dropped (0 in this delta); commits touching more than 30 files dropped; lockfiles, generated, vendored, `__pycache__`, CHANGELOG, roadmap, audit and docs text excluded from source churn; tests excluded from churn but counted separately. Fix-subject density is unreliable for the delta because the `SAnnn — verb` subject convention hides fixes (6 matches). Ownership is one author identity; reviewer participation cannot be inferred.

- **Delta:** `e885a107..HEAD` is 210 non-merge commits and 123 merges.
- **Product share:** 47% of delta commits touch product source (36% over 12 months).
- **Coordination files:** `roadmap.md` is edited by 168 of 210 commits and has non-empty merge resolutions in 78 merges (38 of 60 first-parent).
- **Size growth:** package tests +28.8k lines against product source +8.3k; `scripts/` +3.8k to 109k lines (module-conventions alone 41k); `quickscale_ui` new at about 5.1k lines and 300 tracked files.
- **Contract ledger** (YAML-parsed): 72 steps / 135 nested adoption steps → **119 / 239 in 11 days**; manual 55 → 87, informational 13 → 20, package 2 → 9, managed 2 → 3. Of the 47 added steps, 29 are frontend-kit steps. All 33 template-touching commits also edited the contract, and 11 of the 11 commits touching `base.html.j2` did.
- **Fan-in × churn:** `quickscale_core.runtime` has 75 external importers (74 from modules) and 54 commits in 12 months, while the facade's size holds (3,484 → 3,428 lines). `quickscale_ui` gained 55 importers within 11 days.
- **Co-change:** blog/listings 44 shared commits, degree 0.75, no import between them (an expected sibling seam). `website_migration` file lists co-changed with the contract in 9 of 9 commits.
- **Pins and exception lists:** `RETAINED_CLOSED_TICKETS` 165 → 223, edited by 58 commits. The SA90 output-hash fixture changed in 37 commits. `RULE_7_ALLOWED_TEMPLATE_MOUNTS` 2 → 16 is the only exception list with real growth (20 flat, 4 shrank, security suppressions 11 → 3). The gate registry went 25 → 26.
- **Census:** theme files 105 → 45 (2 managed, 1 identity-reconciled, 42 user-owned); 22 tenant models (unchanged); 16 CLI commands; 16 apply steps; 16 frozen module migrations (from 14); 3 filesystem lock owners.

**Correction.** The previous report's "75 / 138; 55/13/2/5" does not reproduce from `project_contract.yml` at `e885a107`, which parses to **72 / 135; 55/13/2/2**. The prior figure probably counted that pass's dirty inputs. The trend above uses the committed file.

**Re-run delta classification** (from diffs, by file bucket and subject; the 126 closeout diffs were bucket-classified, not read line by line): **126 closeout, 9 closeout-doc, 72 housekeeping** (44 roadmap-only, 1 rename-only), **3 unlabeled-behavioral non-merge commits plus 1 merge**:
- `25074c40` ("docs:") adds `SKIP_STEPS_COVERED_BY_CI_E2E=1` to `make release-gate`. It skips the integration, typecheck, e2e and quality lanes on a manual claim about which bytes ci-e2e ran.
- `49275b43` ("docs —") changes the gate tiers in `adaptive.intake.yml`.
- `6d6f1f86` (no ticket) adds the core capability `operator_read_scope_providers` and moves storage's media inventory onto it.
- Merge `861d5d57` contains purge-record atomic publication and provisional-sidecar handling that appears in neither parent.

20 of the 123 merges hand-resolved product or script files; `06ee9ed6` refactored the purge plan inside a merge, and it was checked to be behavior-preserving. None of this implies missing review.

### Coverage and residual risk

Read in full or in their load-bearing ranges:
- the apply intent gate and ledger, and the update seal, journal and guard;
- `contract_vintage.py` and the vintage gate;
- `islands.py`, `kit_styles.py`, the theme `base.html.j2` and settings templates, `generated_file_ownership.md`;
- `runtime/extensions.py` and the notifications extension;
- the purge-authority port, journal and barrier, `_capture.py`, `_restore.py`, `_media.py`;
- `quickscale_ui/cache.py` and `reporting.py`;
- the generated deploy templates;
- the gate registry, `ui_snapshots.sh`, `e2e.yml` and the `publish.yml` jobs.

Sampled: the 12 manifests, module services and public views, about 35 gate scripts, the `qs_ui` tags, the CLI commands and the migration tooling. Skipped: the rule 1–50 detector internals, the security-gate internals, the full quickscale_ui and module test bodies, and the full interaction/accessibility semantics of the kit.

`active: I, II, III, IV, V, VI, VII, VIII, IX, X, XI, XII, XIII, XIV, XV, XVI, XVII, XVIII, XIX, XX, XXI · inert: none at generic level · unassessed: XVII live economics, live recovery evidence · archetypes: generator, CLI, library, trusted in-process module host, monorepo, generated tenant service, server-rendered frontend (interaction/accessibility block sampled only) · finding lenses: III, V, VII, XIII, XV, XVI, XVIII, XIX, XX.` ML, streaming, firmware and agentic blocks do not apply.

Out-of-repo unknowns:
- where operators actually run purge, backup and restore in production (container versus local `railway run` versus `quickscale dr`);
- whether any live project installs the backups engine;
- Railway volumes, replicas and pooler;
- the env variables present on the two sites before migration;
- PyPI environment protections.

Source establishes mechanisms, not incident frequency or legal obligations. Silence here is not a clean bill for unread runtime cells.

## Enforcement census

| Invariant | Where enforced | Kind | Trend since last pass |
|---|---|---|---|
| Option shape and startup values | resolver → schema → AppConfig check, 12/12 | structural | Stable |
| Retired settings refused | generic `retired_settings` E004, 12/12 | structural | **New, sound** |
| Retired env vars refused | 5 names refused explicitly; `ALLOW_*` default off; `QS_ENVIRONMENT`/`QS_DEBUG` fall back silently | convention, per name | New gap (watchlist) |
| Module imports only the runtime facade | layer/import checks | gated, closed-world | Stable |
| Shared-namespace prefixes | module-conventions rules (labels, tables, templates, static, tags, commands, cache/session keys, env, island tags) | gated; URL mounts collision-only | Broadened |
| Island registry | manifest → managed registry/shims; `quickscale check` refuses duplicates | structural | **New, sound** |
| Kit ↔ project shell/CSP agreement | none in project; repo tests and user-owned Playwright only | convention | **New gap (Finding 2)** |
| Kit version agreement | stylesheet stamp checked by `quickscale check` in the CLI's interpreter | gated, vacuous when the CLI lacks `quickscale-ui` | New, partial |
| Gate coverage of package roots | per-gate hand lists; `check_quality.sh` discovers roots (release gate only) | convention | **New gap (Finding 4)** |
| Tenant scope / row equality | TenantManager, forced RLS, composite FKs, role guard | structural, 22 models | Stable; new public views use the public-read mixin |
| CSRF | middleware; module CSRF-exempt gate (modules only) | structural + gated, open for the kit | Kit endpoint outside the gate |
| Purge history survives restore and redeploy | journal on the app filesystem; refusal-only preflight at 12 entries; tombstone cross-check | structural refusal, but the store's failure domain is convention | Relocated (Finding 5) |
| Applied state / resume intent | StateManager; intent digest before step 1 | structural | Stable |
| Update content/set identity | seal, journal, guard | structural | Preserved after the SA362 split |
| Contract adoption | classified steps, content checks, pin proof, auto-record of passing checks | gated, closed inventory | Grew 72 → 119 steps |
| Release/gate membership | registry-derived Make/CI/publish | gated, closed | 25 → 26 |
| Closed-ticket acknowledgement | roadmap `[x]` checkbox, parsed by the consistency test | structural | derived (Finding 7, resolved) |
| Service-layer writes | convention: view ORM writes ~25 → 0; 12/12 `services.py` with `__all__` | convention, followed | **New, sound** |
| Adopted step identity | vintage gate: per-step semantic digest (class, check, targets, optionality, package minimum) with an explicit `prose_only` marker; module manifests enforce per-step identity | gated per step | SA412 reissued the 31 checks SA390 rewrote under old IDs (Finding 1, resolved) |
| Logging/reporting redaction | correlation-id filter only; no scrubber | absent | Unauthenticated report sink and forms recipient log (Finding 3) |
| Tenant M2M relation rows | derived endpoint classification; reviewed deferrals; writers validate same-org | convention + conformance gate | 3 through tables still outside RLS (Finding 6) |

## Summary table

| Rank | ID | Title | Horizon | Conf. | Size | Reversibility |
|---|---|---|---|---|---|---|
| 1 | `contract-step-identity-unbound` | Adopted step IDs do not identify their evidence — resolved by SA412 (retained for the SA427 re-audit) | now | High | M | one-way door |
| 2 | `kit-runtime-in-user-owned-files` | Kit wiring is frozen into user-owned files | now | High | M | two-way door |
| 3 | `log-redaction-absent` | No redaction at the reporting/logging boundary | now | High | M | two-way door |
| 4 | `package-roster-hand-enumerated` | Gates hand-list package roots — resolved by SA425 (retained for the SA427 re-audit) | now | High | S | two-way door |
| 5 | `media-ownership-unmodeled` | Deletion authority has no durable home | 6–18 months | High | M | one-way door |
| 6 | `tenant-m2m-through-unprotected` | Tenant M2M through tables are unscoped | 6–18 months | High | L | one-way door |
| 7 | `process-ledgers-hand-synced` | Every ticket edits shared hand ledgers — resolved by SA426 (retained for the SA427 re-audit) | now | Medium | S | two-way door |

Ranks 1, 2, 4 and 7 are resolved by SA412, SA415, SA425 and SA426 and retained for the SA427 re-audit; ranks 3–5 tie at 6: Steep before Linear, then now before 6–18 months.

Problem statements:
1. A contract edit can rewrite an adopted step's check under its old ID; the vintage gate only requires some new ID per commit, while module manifests already enforce per-step identity. Resolved by SA412; see Finding 1.
2. The kit's executable shell wiring and the copies of its text and CSP hash live in files the project owns, so kit changes reach existing projects only by hand. Resolved by SA415; see Finding 2.
3. The unauthenticated client-report sink logs full token-bearing URLs and arbitrary fields, and the forms queue path logs recipient addresses; no structural redaction exists.
4. Each gate and lane names the package roots it covers, so a new distribution ships outside lint, type, unit, security and version gates.
5. The independent purge journal sits on a filesystem that redeploys discard and that restore may not read.
6. Three tenant-to-tenant ManyToMany through tables carry no organization column, RLS or composite equality and are excluded from the tenant contract.
7. Ticket closure must be re-acknowledged in a test pin and in shared prose files that every parallel track edits. Resolved by SA426; see Finding 7.

## Machine-readable index

```yaml
schema: arch-audit/v12
audited: ce5933b7aeed799ebd6537a134d9c277a1c4f6dc
snapshot_basis: "ce5933b7aeed799ebd6537a134d9c277a1c4f6dc (v90); working tree clean; no untracked inputs read; deliverable excluded"
run: complete
continuation:
  units:
    - {id: delta-measure, state: complete, runs_sampled: 0, last_basis: ce5933b7aeed799ebd6537a134d9c277a1c4f6dc}
    - {id: frontend-kit, state: complete, runs_sampled: 0, last_basis: ce5933b7aeed799ebd6537a134d9c277a1c4f6dc}
    - {id: extension-config, state: complete, runs_sampled: 0, last_basis: ce5933b7aeed799ebd6537a134d9c277a1c4f6dc}
    - {id: state-trust-recovery, state: complete, runs_sampled: 0, last_basis: ce5933b7aeed799ebd6537a134d9c277a1c4f6dc}
    - {id: gates-build-release, state: complete, runs_sampled: 0, last_basis: ce5933b7aeed799ebd6537a134d9c277a1c4f6dc}
    - {id: lifecycle-recheck, state: complete, runs_sampled: 0, last_basis: ce5933b7aeed799ebd6537a134d9c277a1c4f6dc}
    - {id: change-cost-probe, state: complete, runs_sampled: 0, last_basis: ce5933b7aeed799ebd6537a134d9c277a1c4f6dc}
    - {id: fix-regression-audit, state: complete, runs_sampled: 0, last_basis: ce5933b7aeed799ebd6537a134d9c277a1c4f6dc}
    - {id: frontend-interaction-a11y, state: sampled, runs_sampled: 1, last_basis: ce5933b7aeed799ebd6537a134d9c277a1c4f6dc,
       note: "kit partial semantics and keyboard/focus behavior not reviewed; Playwright failure checks read only"}
items:
  - {id: contract-step-identity-unbound, status: resolved, rank: 1, title: "Adopted step IDs do not identify their evidence", lenses: [V, VII, XV, XIX], horizon: now, confidence: High, size: M, reversibility: one-way door, depends_on: [], amplifies: [kit-runtime-in-user-owned-files], anchors: [scripts/check_project_contract_vintage.py, scripts/_vintage_classes.py, scripts/_vintage_manifest.py, quickscale_core/src/quickscale_core/data/project_contract.yml], first_seen: 2026-11-15, last_verified: 2026-11-15}
  - {id: kit-runtime-in-user-owned-files, status: resolved, rank: 2, title: "Kit wiring is frozen into user-owned files", lenses: [III, V, VII, XIX], horizon: now, confidence: High, size: M, reversibility: two-way door, depends_on: [], amplifies: [], anchors: [quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/templates/base.html.j2, quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2, quickscale_ui/src/quickscale_ui/theme.py, quickscale_ui/src/quickscale_ui/settings.py, quickscale_ui/src/quickscale_ui/templatetags/_shell.py], first_seen: 2026-11-15, last_verified: 2026-11-17}
  - {id: log-redaction-absent, status: open, rank: 3, title: "No redaction at the reporting/logging boundary", lenses: [VI, XI, XVIII], horizon: now, confidence: High, size: M, reversibility: two-way door, depends_on: [], amplifies: [], anchors: [quickscale_ui/src/quickscale_ui/reporting.py, quickscale_ui/src/quickscale_ui/static/quickscale_ui/js/qs-errors.js, quickscale_modules/forms/src/quickscale_modules_forms/_email.py, quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2], first_seen: 2026-11-15, last_verified: 2026-11-15}
  - {id: package-roster-hand-enumerated, status: resolved, rank: 4, title: "Gates hand-list package roots", lenses: [XIII, XV], horizon: now, confidence: High, size: S, reversibility: two-way door, depends_on: [], amplifies: [kit-runtime-in-user-owned-files], anchors: [Makefile, scripts/_security_gates_bandit.py, scripts/check_csrf_exempt_gate.py, scripts/version_tool.sh, quickscale_cli/src/quickscale_cli/commands/check_command.py], first_seen: 2026-11-15, last_verified: 2026-11-15}
  - {id: media-ownership-unmodeled, status: open, rank: 5, title: "Deletion authority has no durable home", lenses: [I, IV, XVI, XVIII, XIX], horizon: 6-18 months, confidence: High, size: M, reversibility: one-way door, depends_on: [], amplifies: [], anchors: [quickscale_core/src/quickscale_core/purge_authority.py, quickscale_core/src/quickscale_core/dr_engine/_purge_barrier.py, quickscale_core/src/quickscale_core/dr_engine/_capture.py, quickscale_core/src/quickscale_core/_purge_authority_journal.py, quickscale_core/src/quickscale_core/generator/templates/.dockerignore.j2], first_seen: 2026-11-02, last_verified: 2026-11-15}
  - {id: tenant-m2m-through-unprotected, status: open, rank: 6, title: "Tenant M2M through tables are unscoped", lenses: [I, II], horizon: 6-18 months, confidence: High, size: L, reversibility: one-way door, depends_on: [], amplifies: [], anchors: [quickscale_modules/orgs/src/quickscale_modules_orgs/tenancy.py, quickscale_modules/orgs/tests/_tenant_table_registry.py, quickscale_modules/crm/src/quickscale_modules_crm/models.py, quickscale_modules/blog/src/quickscale_modules_blog/models.py], first_seen: 2026-11-15, last_verified: 2026-11-15}
  - {id: process-ledgers-hand-synced, status: resolved, rank: 7, title: "Every ticket edits shared hand ledgers", lenses: [XV, XX], horizon: now, confidence: Medium, size: S, reversibility: two-way door, depends_on: [], amplifies: [], anchors: [quickscale_core/tests/test_roadmap_consistency.py, docs/technical/roadmap.md], first_seen: 2026-11-15, last_verified: 2026-11-15}
  - {id: production-local-media-flag, status: accepted, title: "Recorded local ephemeral production-media exception", last_verified: 2026-11-15}
  - {id: adoption-ledger-per-commit, status: watchlist, title: "Adoption steps are minted per commit and never compacted", last_verified: 2026-11-15}
  - {id: managed-output-set-hand-enumerated, status: watchlist, title: "Managed-output set restated at six update/remove sites", last_verified: 2026-11-15}
  - {id: extension-mechanism-plurality, status: watchlist, title: "Extension class beside four older behavior mechanisms", last_verified: 2026-11-15}
  - {id: env-retirement-no-generic-refusal, status: watchlist, title: "Retired env vars have per-name outcomes", last_verified: 2026-11-15}
  - {id: migration-release-unlisted-label-state, status: watchlist, title: "Label rename touches persisted values not in the N-slices", last_verified: 2026-11-15}
  - {id: core-holds-module-vocabulary, status: watchlist, last_verified: 2026-11-15}
  - {id: manifest-dsl-vocabulary-growth, status: watchlist, last_verified: 2026-11-15}
  - {id: session-advisory-lock-pooling, status: watchlist, last_verified: 2026-11-15}
  - {id: modules-english-only, status: watchlist, last_verified: 2026-11-15}
  - {id: two-filesystem-lock-implementations, status: watchlist, last_verified: 2026-11-15}
  - {id: ci-provisioning-hand-pins, status: watchlist, last_verified: 2026-11-15}
  - {id: trigger-inputs-legacy-name, status: watchlist, last_verified: 2026-11-15}
  - {id: subscription-status-single-writer, status: watchlist, last_verified: 2026-11-15}
  - {id: release-gate-version-blind, status: watchlist, last_verified: 2026-11-15}
  - {id: node-pin-duplication, status: watchlist, last_verified: 2026-11-15}
  - {id: tenant-removal-coverage, status: watchlist, last_verified: 2026-11-15}
  - {id: admin-tenant-authority, status: watchlist, last_verified: 2026-11-15}
  - {id: generator-autoescape-off, status: watchlist, last_verified: 2026-11-15}
  - {id: restore-lock-local-host, status: watchlist, last_verified: 2026-11-15}
  - {id: cli-prompt-guard-hand-list, status: watchlist, last_verified: 2026-11-15}
  - {id: postgres-image-pin-duplication, status: watchlist, last_verified: 2026-11-15}
  - {id: orgs-kit-dependency, status: resolved, last_verified: 2026-11-17}
  - {id: extension-setting-environment, status: watchlist, last_verified: 2026-11-15}
  - {id: package-step-pin-not-self-satisfying, status: watchlist, last_verified: 2026-11-15}
  - {id: test-settings-default-copies, status: watchlist, last_verified: 2026-11-15}
  - {id: public-page-contract-unenforced, status: watchlist, last_verified: 2026-11-15}
  - {id: restore-outcome-not-durable, status: watchlist, last_verified: 2026-11-15}
  - {id: recovery-point-cross-store, status: watchlist, last_verified: 2026-11-15}
  - {id: recovery-deletion-no-shared-exclusion, status: watchlist, last_verified: 2026-11-15}
  - {id: media-row-lifecycle-unowned, status: watchlist, last_verified: 2026-11-15}
  - {id: tenant-fk-equality-advisory, status: watchlist, last_verified: 2026-11-15}
  - {id: session-org-get-mutation, status: watchlist, last_verified: 2026-11-15}
  - {id: social-theme-template-coupling, status: watchlist, last_verified: 2026-11-15}
  - {id: kit-form-markup-two-sources, status: watchlist, last_verified: 2026-11-15}
  - {id: csp-module-templates-unguarded, status: watchlist, last_verified: 2026-11-15}
  - {id: never-public-prefix-table-drift, status: watchlist, last_verified: 2026-11-15}
  - {id: island-tri-contract-unlinked, status: watchlist, last_verified: 2026-11-15}
  - {id: island-consumer-path-hand-synced, status: watchlist, last_verified: 2026-11-15}
  - {id: dynamic-outputs-escape-vintage-watch, status: watchlist, last_verified: 2026-11-15}
  - {id: ui-contract-not-kit-surface-bound, status: watchlist, last_verified: 2026-11-15}
```

## Ranked findings

### Finding 1: Adopted step IDs do not identify their evidence

**ID:** `contract-step-identity-unbound` · **Status:** resolved (SA412; new in this pass, from the merged parallel pass and spot-verified by the main agent)

**Rank rationale:** High blast radius (3) × High likelihood (3) = **9**, Steep. It crosses the generated-project upgrade contract and is already firing: SA390 changed 31 adopted steps' checks under their existing IDs while adding one new ID. Every project's recorded adoption is a claim the gate cannot revalidate. Confidence High: the gate and its counts were read and reproduced in a scratch clone.

**Horizon & trigger:** **now**; any contract edit that changes an existing step's class, check, target set, or optionality, or a project applying/upgrading with recorded step IDs. **Confidence:** High (gate read; `1638d66a^..1638d66a` exits 0; declaration-only rewrite reproduced). **Context dependence:** wrong-regardless for the supported upgrade contract; maintainer/release toolchain and generated application.

**Problem:** A project step ID is not bound to the evidence it certified; the vintage gate enforces only that a commit declares *some* new ID, not that each changed step keeps its identity.

**Evidence (all re-opened this pass):**

- `quickscale_core/src/quickscale_core/data/project_contract.yml:22` states the rule: “A changed contract gets a new step id.”
- `scripts/check_project_contract_vintage.py:591–617`, `_contract_change_violation`, returns `None` when the declaration changed and `_declares_new_step(commit)` is true; a declaration-only edit returns early at `:599–600` and passes. The tests pin that behavior: `scripts/test_check_project_contract_vintage.py:1292–1303`, `test_declaration_only_change_passes`.
- `scripts/_vintage_classes.py:364–478` iterates only `new_ids` (`:392–402`); existing step bodies are never compared.
- The module-manifest path has the stronger rule: `scripts/_vintage_manifest.py:294–298` fails “step text changed without a new id” when a parent carries the same ID. The project path is the outlier.
- `quickscale_cli/src/quickscale_cli/commands/_state.py:224–232` records every declared step ID for a fresh generation; `contract_vintage.py`/`_contract_vintage_support.py` treat recorded IDs as adopted.
- Census: 119 top-level steps at HEAD versus 72 at `e885a107`; SA390 (`1638d66a`) added exactly one ID (`sa390-spa-retirement`), changed 31 existing steps' `content_check`, added 34 `optional: true` flags across 28 steps, and removed 3 targets from `sa377b-strict-csp-report-only` under its old ID. A scratch declaration-only rewrite of an adopted check passed the gate with exit 0.

**Counter-evidence:** Searched the gate, vintage CLI, `status`, `adoption_checks`, and apply/update support. `quickscale status` re-verifies adopted manual checks and reports a now-failing one; apply/update refuse a failing adopted check only when it declares `requires_modules` (`adoption_checks.py:280–318`, `_contract_vintage_support.py:323–349`). No mechanism compares an existing step's body with its prior body, and a relaxed check, an `optional` flip, a class change to `informational`, or a target removal never fails. The prior SA336 fix makes checks executable; it did not make their identity stable.

**Why it compounds:** Growth variable = declared contract steps and their edits. The population grew 72 → 119 in one release, with 47 new steps and 239 adoption instructions; each new generated-app feature adds steps, and each release can rewrite adopted checks. Every project carries a recorded set that may name evidence it never performed. The next repair or audit must reconstruct which check was current at adoption time, and fixing a project later requires a migration the gate did not demand.

**Detection signal:** A commit that changes an existing step's `class`/`content_check`/targets without a new ID; a project whose recorded ID's current check has a different semantic digest; a `status` report of a failing adopted check that is not module-scoped; a fresh project recording a step whose target is retired. Instrument the vintage gate to print rewritten IDs and require an explicit migration path.

**Steelman:** A new step is meant to describe the whole delta, and re-verification catches a check that now fails; declaration-only prose edits are harmless. That is a real mitigation, but the gate cannot distinguish prose from a check rewrite, the new step's prose is not linked to the edits, and a relaxed/optional/informational rewrite never fails. The manifest path proves a stronger per-step invariant is implementable without a workflow engine.

**Correct shape:** Every change to a step's class, check, targets, or removal semantics either gets a new ID or is proven not to change what an adopting project must do; a recorded ID identifies the exact evidence it certified. Prose-only edits may stay on the same ID only through an explicit, non-semantic field.

**Do-nothing cost:** Each release can silently rewrite adopted checks. Projects can claim adoption of work they never did; a migration may be skipped; incident/audit reconstruction grows with every step. The 47-step v0.90 jump is the measured rate.

**Options:**

1. **Per-step identity gate (M, preferred).** Apply the manifest rule to project steps: a semantic body change without a new ID fails; a prose-only edit uses an explicit `prose_only` marker or a separate field. Incremental; existing IDs stay stable. Risks: author friction; a `prose_only` escape must be reviewed. Spends convenience for trustworthy adoption.
2. **Immutable step digests plus versioned additions (M).** Store a canonical digest per step; any change appends a new versioned step; adoption records the digest. Stronger evidence, larger migration and state-schema change.
3. **Status-only audit (S–M).** Keep the per-commit rule and add a `status` report of rewritten adopted checks with a manual review. Contained, but the guarantee remains operator-owned.

**Recommendation:** Option 1 fits the existing manifest identity precedent and the project's fail-hard posture. **Size:** M (gate plus project-step bodies and tests). **Reversibility:** **one-way door** once projects record reissued IDs; verify the SA390 range and a fresh project before closing. **Guard:** the vintage gate fails on any semantic change to an existing step without a new ID; a discovery test runs a synthetic declaration-only rewrite. **Acceptance check:** source replay of `1638d66a^..1638d66a` shows the rewritten IDs (or a deliberate reissue), a synthetic declaration-only check rewrite fails, and a fresh project records only live IDs. **First step:** compute and compare a semantic body digest for existing steps in `_contract_change_violation`, before adding the escape marker.

**Resolution (SA412, 2026-11-15):** the gate now compares a semantic digest — class, content check with every target and its optionality, and a package step's minimum pin — for every existing step on an ordinary commit, a merge resolution, and the staged index; a changed evidence body keeps its id only when the step is reissued, and a prose edit keeps it only with the step's explicit `prose_only: true` reviewed marker. The rule is bounded by `step_identity_since`, so history reviewed under the earlier rules stays exempt. Replaying `1638d66a^..1638d66a` with the digest proved the 31 existing steps SA390 rewrote in place (28 `optional` flags, two rewritten checks, and three removed targets); each is reissued with a `-v2` id in the current declaration, so a fresh project records the live ids and an adopting project re-verifies the evidence its recorded id names. Tests pin a synthetic declaration-only rewrite failing, a marker-carrying prose edit passing, the pre-boundary exemption, the staged and merge-resolution paths, and the reissued-id set. This closes the finding; the SA427 re-audit remains the independent verification.

### Finding 2: Kit wiring is frozen into user-owned files

**ID:** `kit-runtime-in-user-owned-files` · **Status:** resolved (SA415; new in this pass).

**Rank rationale:** High blast radius (3) × High likelihood (3) = **9**, Steep. The whole generated frontend of every existing project depends on it. The trigger is on the roadmap now (SA395/SA396 migrate the two real sites). The kit-step population grew from 0 to 29 contract steps (22 manual) in 11 days.

**Horizon & trigger:** **now**: the two site migrations, then every kit release after them. **Confidence:** High. The mechanism was read; counts were YAML-parsed and cold-verified; no project-side enforcer was found. **Context dependence:** wrong-for-now. It matters because there are existing long-lived projects (the second project arrives in SA395). It lives in the generated application.

**Problem:** The kit's executable shell wiring is emitted into files the project owns, as literal copies of kit internals: the theme-bootstrap script text, its CSP hash, kit script tags, apps, the middleware chain, `FORM_RENDERER` and django-vite. The kit package therefore cannot change its own runtime contract without a hand edit in every existing project.

**Evidence (re-verified this pass):**
- `themes/showcase_react/templates/base.html.j2:17-38` inlines `THEME_BOOTSTRAP_SCRIPT` with the instruction "keep this text byte-identical so one CSP hash covers both". The kit script tag follows at `:40`. The source of truth is `quickscale_ui/src/quickscale_ui/theme.py:29-59`.
- `project_name/settings/base.py.j2:79-91` hard-codes the bootstrap's `sha256-…` hash; the comment at `:79-85` claims the text "never changes". Further kit wiring: `INSTALLED_APPS` at `:129-144` (quickscale_ui, django_htmx, django_vite), the htmx middleware at `:163-164`, and `FORM_RENDERER` at `:201`.
- Ownership: `generated_file_ownership.md:161-164` lists `settings/base.py` as user-owned, and `:297` puts `templates/base.html` in category U3, user-owned. The only managed region in `base.py` covers module wiring, not the kit.
- Census: 47 contract steps were added (72 → 119). 13 of them name `templates/base.html` and 15 name `settings/base.py`. 11 of the 11 non-merge commits touching `base.html.j2` also edited `project_contract.yml`. The hash list was edited in 3 commits (`03471d9f`, `ecbf6875`, `02ad2f52`) with 2 distinct values, and each edit was a manual step.
- The same pattern appears in neighboring frozen copies:
  - the module public-page list (paths, content markers, query caps) is restated in three user-owned generated files (`e2e/public-pages.ts`, `tests/test_performance_budgets.py.j2`, `tests/test_public_caching.py.j2`), which grew the rule-7 waiver list from 2 to 16 entries;
  - the kit React components and `_defineIsland` are user-owned theme files that module islands import by alias;
  - the name and default of `QS_ALLOW_LOCAL_MEDIA` sit in the frozen `production.py`, while its validation lives in the upgradable runtime.

**Counter-evidence:**
- **Searched for:** managed regions in the shell and settings, a project-side hash or bootstrap comparison, kit tags that emit the bootstrap, and runtime settings helpers.
- **Found:**
  - `quickscale_ui.theme.theme_bootstrap_csp_sources()` (`theme.py:57`) exists, but no generated template calls it.
  - The `sa392b` content check matches comment text, not the hash.
  - The generated Playwright suite (`e2e/public-pages.spec.ts:123,344-384`) catches CSP violations at runtime, but it is itself user-owned and needs a browser run.
  - Changes behind dotted paths (middleware or renderer implementations) ship as `package` steps with no edit: 7 were added and 9 exist. So the claim covers changes to the wiring or the copies, not every kit change.
  - Auto-recording of passing manual steps means a project brought to the final templates records the intermediate steps by itself (see the watchlist entry `adoption-ledger-per-commit`). That reduces the cost to one merge per release, but not to zero.
  - **Settles:** nothing makes the kit the owner of its own wiring.

**Why it compounds:** The growth variable is changes to the kit's shell-facing contract multiplied by the number of existing projects. Each new kit script, CSP source, middleware, app or island convention adds a manual step that every project must merge into files it may have customized. Removing htmx (probe below) takes 25 or more stations and is a one-way door, because frozen settings reference the kit middleware. Already built on top: 42 user-owned theme files, every module page through the one flat base template, island loading, CSP enforcement, and the two sites about to migrate.

**Detection signal:** CSP violation reports at `quickscale_ui.reporting` naming the bootstrap hash after a kit upgrade; `quickscale check` stamp mismatches; manual contract steps per release that name `base.html` or `settings/base.py` (29 in the current cycle). No supplied incident.

**Steelman:** User-owned shells and settings are a deliberate product promise: projects own their files, and the vintage gate guarantees a documented step for every change. Inline bootstrap text avoids one tag call before first paint. That justifies owning the *layout*, not hard-coding kit internals: a tag can emit the same fixed script and the settings can import the hash list. **Do not fix** if the kit's shell contract is frozen after 0.90; the evidence in this delta points the other way.

**Correct shape:** Anything the kit can change ships in the kit. User-owned files reference the kit through stable names (a tag, an imported settings fragment, a middleware list constant), never through copies of its text, hashes or ordered internals.

**Do-nothing cost:** Each kit release costs a hand merge of the shell and settings in each existing project. A missed CSP hash breaks first paint under the enforcing policy. Divergent projects (the two sites) fall further behind with every release, and kit removals stay impossible.

**Options:**
1. **Kit-owned shell fragments (M, preferred).** A `{% qs_shell_head %}` / `{% qs_shell_scripts %}` tag pair emits the bootstrap and kit script tags. Settings gain a kit import (`from quickscale_ui.settings import KIT_APPS, KIT_MIDDLEWARE, kit_csp_script_sources`) used by one-line references in `base.py`. Lands incrementally: the new template references the fragments; existing projects adopt with one final manual step, after which kit changes become `package` steps. It spends some visual explicitness in user files. It is two-way, because projects can still inline if they choose. On the failure path, a missing kit import fails at startup rather than at first paint.
2. **Managed regions inside `base.html` and `settings/base.py` (M).** Put the kit wiring between markers that apply/update regenerate, reusing the SA320 region machinery. User edits outside the markers survive. This keeps the files' shape but extends regeneration into the two most-customized files, and region drift becomes a new adoption class.
3. **Accept and document (S).** Declare the kit's shell contract frozen per minor version and batch every shell change into one release step. The compounding stays, contained by release cadence. Revoke on the first kit shell change after 0.90.

**Recommendation:** Option 1. It reuses the existing runtime-facade principle (behavior in a lockstep package, stable names in user files) and needs no new gate. The existing `package` step class then covers future changes. Do it before SA395 so the two site migrations adopt the final shape once. **Size:** M. **Reversibility:** two-way door.

**Guard:** None new. The existing vintage gate classifies future kit changes as `package` once user files hold only references. The generated Playwright CSP check stays as the runtime signal.

**Acceptance check:** From source: no generated template contains the bootstrap text or a hash literal, and settings import kit lists. Proposed isolated test (not run): change `THEME_BOOTSTRAP_SCRIPT` in the kit, run the generated suite against an unchanged project, and get no CSP violation and no manual step required.

**First step:** Add the kit tag that renders the bootstrap and the kit script tags, and make `base.html.j2` call it.

**Resolution (SA415, 2026-11-17):** `quickscale_ui` now owns the page-shell wiring. `{% qs_shell_head %}` renders the fixed pre-paint bootstrap on pages without an SEO head (an SEO page keeps the byte-identical script from `{% qs_head %}`) and the kit failure detector; `{% qs_shell_scripts %}` renders the kit module tags; and `quickscale_ui.settings` exports `KIT_APPS`, `KIT_MIDDLEWARE` and `kit_csp_script_sources()`. The generated `templates/base.html` and `<package>/settings/base.py` reference those names, so a kit release changes its own shell through the lockstep pin and future kit changes are `package` steps. A new manual contract step, `sa415-kit-shell-fragments`, adopts the references in existing projects and reports an edited wiring block instead of overwriting it; the earlier steps whose content checks the moved literals invalidated are reissued under new ids. The generated-project tests prove a fresh project renders the shell with the one allowed bootstrap hash and no copied hash literal; the SA427 re-audit remains the independent verification.

### Finding 3: No redaction at the reporting/logging boundary

**ID:** `log-redaction-absent` · **Status:** open (new; from the merged parallel pass, spot-verified by the main agent)

**Rank rationale:** High blast radius (3) × Medium likelihood (2) = **6**, Steep. A token or PII leak crosses a trust boundary; the report endpoint is shipped and production-reachable, and the forms queue path logs recipient addresses on every notification. Confidence High: the data flow and logging config were read end to end.

**Horizon & trigger:** **now**; any JavaScript error/CSP violation on a token-bearing page, or a form notification. **Confidence:** High for the data flow; Medium for live exposure (log retention/error-tracker wiring is operator-dependent). **Context dependence:** wrong-regardless in the generated application; every page loads the reporter.

**Problem:** The system has no structural redaction or field classification at the logging/reporting boundary, so untrusted client reports and form logs carry bearer tokens and personal data into persistent logs.

**Evidence:**

- `quickscale_ui/src/quickscale_ui/static/quickscale_ui/js/qs-errors.js:36–47` sends `url: window.location.href`, plus message, source, stack, target, and user-agent; `stack` is length-capped but not redacted.
- `quickscale_ui/src/quickscale_ui/reporting.py:25–26,38–40,77–80` is `@csrf_exempt` + `@require_POST`, caps the body at 64 KiB, then logs every report at WARNING; the normalizer requires only `kind`, so arbitrary fields pass through. The 64 KiB cap permits thousands of report entries.
- `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/templates/base.html.j2:40` loads the reporter on every page; `generator/templates/project_name/urls.py.j2:67–70` includes the kit URLconf unconditionally, before the DEBUG-only block.
- Auth pages extend the theme base (`quickscale_modules/auth/src/quickscale_modules_auth/templates/quickscale_auth/base.html:1`); password reset/confirm URLs and org invitation accept URLs (`quickscale_modules/orgs/src/quickscale_modules_orgs/urls.py:37–41`) carry tokens in the path; the invitation page is login-required, so the token also rides in `?next=`.
- `quickscale_modules/forms/src/quickscale_modules_forms/_email.py:126–131` logs the full recipient list on the queue path. `generator/templates/project_name/settings/base.py.j2:343–377` has only a correlation-id filter; production's root logger is console at INFO, with no scrubber. `runtime/redaction.py` is account-anonymization, not a logging filter.

**Counter-evidence:** The CSRF exemption is intentional and defensible (browser reports carry no token); the view is stateless, size/content-type capped, and returns `no-store`; reset/invitation tokens are single-use and time-limited; Django/gunicorn access logs already record token-bearing paths; no error tracker is wired by default. These bound likelihood but not the seam: the endpoint accepts and logs arbitrary fields, the client sends the full URL, the forms log is unconditional, and every new report field/log site inherits the absence.

**Why it compounds:** Growth variable = pages, report fields, and log sites. Every generated page loads the reporter; every module form notification logs recipients; every new reporting field is another unreviewed path. A single logging boundary with no classification means the leak surface grows with product surface.

**Detection signal:** Scan logs for reset/confirm/invitation token patterns and email addresses; alert on `/csp-report/` volume or report count per request; a redaction fixture in tests; error-tracker retention review.

**Steelman:** Tokens are single-use and short-lived; logs are operator-only; the report is sent only on failure, not every page load; a redaction filter is small and additive. But the data class is known, the endpoint is unauthenticated, the forms log leaks on the success path, and the absence is structural rather than one missed field.

**Correct shape:** A logging/reporting policy layer classifies sensitive fields and redacts at the boundary; the client sends a minimized, allowlisted payload (no full href); the server caps rate/report count; form logs use identifiers, not recipient addresses. Redaction is structural, not per-callsite discipline.

**Do-nothing cost:** Tokens and personal data accumulate in console/file logs; incident response must rotate credentials and assess exposure; retention/compliance reviews grow. A future error-tracker attachment widens the same leak.

**Options:**

1. **Central redaction filter plus report schema (M, preferred).** Define an allowlist of report fields; strip token/query/path segments; redact email addresses; add a rate limit and per-request report cap. Covers the report sink and forms log through one policy.
2. **Client minimization plus endpoint allowlist (M).** Send no URL (or only a path template), allowlist fields server-side, and log counts/status for forms. Smaller server surface, but leaves other log sites to convention.
3. **Accept with access controls and retention (S–M).** Restrict log access, shorten retention, document the risk. Reversible but not a guarantee.

**Recommendation:** Option 1; it is the smallest structural seam that covers every log site the kit and forms own. **Size:** M. **Reversibility:** **two-way door** for the redaction policy; the data already logged is one-way. **Guard:** a test feeds token-bearing URLs, stacks, and email addresses through the reporter and forms logger and asserts they are absent; a report-schema test rejects unknown fields. **Acceptance check:** source shows one redaction policy applied at the formatter/report boundary; a fixture with a reset/invitation URL and recipient address produces redacted output; the endpoint is rate-limited. **First step:** define the allowlist/redaction contract and apply it in `reporting.py` and the JSON formatter before changing the client.

### Finding 4: Gates hand-list package roots

**ID:** `package-roster-hand-enumerated` · **Status:** resolved by SA425 (retained for the SA427 re-audit). The parallel pass's `station-inventory-open-world` (gate-registry and published-package inventory open-world) is the same root and is merged here.

**Rank rationale:** Medium blast radius (2) × High likelihood (3) = **6**, Linear. It already fired: the fourth distribution shipped outside most gates. Package renames (naming N2+) will touch the same lists.

**Horizon & trigger:** **now**: `quickscale-ui` (SA388), and next the `qs_*` package renames. **Confidence:** High. Every station was read and cold-verified. **Context dependence:** wrong-regardless. It lives in the release toolchain.

**Problem:** Each gate, lane and release station names the package roots it covers. The set of shipped distributions has no single owner, so a new distribution is ungated until someone remembers each list.

**Evidence (re-verified):**
- No CI or Make lane runs most of `quickscale_ui/tests`. `make test`/`test-unit`/`test-integration` (`Makefile:486-584`) have core, cli and modules sections only; CI runs `make test-unit SECTION="core cli"` (`ci.yml:856`, `publish.yml:249`). Only 3 of 23 test files run, through `make ui-snapshots` (`ui_snapshots.sh:123-126`). The full suite runs only in the manual `publish.sh:226`.
- Outside: `lint`/`typecheck` roots (`Makefile:837,933`); Bandit roots (`_security_gates_bandit.py:74-82`); the CSRF-exempt gate scans `quickscale_modules/*/src` only (`check_csrf_exempt_gate.py:5,612`), so the kit's `csp_report` exemption (`reporting.py:38`, legitimately exempt) is unrecorded; coverage `KNOWN_PACKAGES` (`check_coverage_policy.py:47`); SA117 version inventory (`sa117_scope.json:20-24`); `version_tool.sh:21` `_version.py` list. `quickscale_ui/__init__.py:8` hard-codes `__version__ = "0.90.0"` and nothing bumps or checks it.
- The kit-stamp check reads `quickscale-ui` from the CLI's own interpreter (`check_command.py:40-50`) and skips silently when it is absent (`:64-66`). `quickscale-cli` and `quickscale` do not depend on `quickscale-ui`, so for a PyPI-installed CLI the check is vacuous.
- The distribution list is restated in 11 or more release stations (`publish.yml:294`, `check_release_published.py:41-46`, `prepare_publish.py:85,108`, `publish.sh:31`, `_installed_wheel_venv.sh:716`, `install_global.sh:317`, `Makefile:1526`, `e2e.yml:65-68,186`, `gate_registry.json:1014-1017`, …).

**Counter-evidence:** Discovery-based coverage exists: `check_quality.sh` `discover_python_modules` (`:135-154`) finds the ui root, but runs only in the release gate (`Makefile:1473`). The `version_tool` pyproject glob covers the version in `pyproject.toml`; pre-commit Ruff runs on staged files; Trivy covers it through the root lock; the snapshot lane covers the rendering. These cover some properties, not the unit suite, types, security scan or CSRF exemptions.

**Why it compounds:** The growth variable is distributions and package roots multiplied by root-listing stations (about 10 gates plus 11 or more release stations). The fourth distribution arrived in this delta. N2+ will rename packages (`qs_orgs`, `qs_auth`, …), and each rename edits every list. A miss is silent: an absent root is not a failing gate. Already built on top: 55 importers of `quickscale_ui` and its 2.8k lines of unrun unit tests.

**Detection signal:** a kit regression reaching a generated project that its own unit test would have caught; a stale `quickscale_ui.__version__` at 0.91.

**Steelman:** Hand lists make each gate's scope explicit and keep lanes fast. The kit's riskiest surfaces (rendering, snapshots) are covered by the snapshot lane. That holds for lane selection, not for silent omission of a whole distribution.

**Correct shape:** The set of shipped distributions and their roots is declared once (it already is implicitly: `quickscale*/pyproject.toml` and the publish list), and every gate derives its roots from it. A gate may exclude a root only by naming it.

**Do-nothing cost:** Every new or renamed package costs about 20 hand edits, with misses discovered late. The kit's unit suite stays unrun on every commit.

**Options:**
1. **Derive roots from the one distribution list (S, preferred).** Make lanes, Bandit, CSRF, coverage and the version tool read the publish distribution list, or the `quickscale*/pyproject.toml` glob that `version_tool` already uses. Add `ui` as a Make section. This removes hand lists rather than adding a gate. Two-way door.
2. **Treat quickscale_ui as part of core for gating (S).** Fold its tests into the core lane. Cheaper, but it re-couples a separately published distribution.
3. **Accept with the manual publish suite as the only unit run (S).** Revoke on the first kit unit regression reaching main.

**Recommendation:** Option 1. Also make `quickscale check` read the kit version from the project environment, or make the CLI depend on `quickscale-ui`. **Size:** S. **Reversibility:** two-way door. **Guard:** the derivation itself; no new gate. **Acceptance check:** removing a root from the derived list requires a named exclusion, and the CI log shows the ui unit suite running. **First step:** add a `ui` section to `make test-unit` and include it in CI's `SECTION`.

### Finding 5: Deletion authority has no durable home

**ID:** `media-ownership-unmodeled` · **Status:** open. The original ID is retained; this pass applies the fix-regression rule.

**Rank rationale:** High blast radius (3) × Medium likelihood (2) = **6**, Linear. It can recreate a purged organization, or silently stop backup capture. Real erasure, the backups engine and redeploys must coexist, and live use is unverified.

**Horizon & trigger:** **6–18 months**: the first real erasure on a project that installs the backups engine and redeploys. **Confidence:** High for the source mechanism; the production operating location is unknown. **Context dependence:** wrong-for-now, in the generated application.

**Problem:** The independent purge record that SA339 added lives under `BASE_DIR/.quickscale/backups/purge-authority/`. In the deployed reality that path is either a filesystem every redeploy discards, or a different machine from the one restore reads. Deletion authority is still not independent of the domains that routine operations rewind.

**Evidence (re-verified):**
- Location: `purge_authority.py:6`. `.dockerignore.j2:68` excludes `.quickscale/backups/`. `Dockerfile.j2` and `railway.json.j2` declare no volume, and `railway-operations.md:187` says to treat Railway disk as ephemeral.
- Capture: `_capture.py:598` calls `_ensure_purge_authority_store` (`_purge_barrier.py:79-112`). It raises when the store is missing and recovery points exist; database snapshot rows are checked first (`_capture.py:544-557`). In a redeployed container, every later capture refuses.
- `_journal_lock` (`_purge_authority_journal.py:90-98`) recreates the directory unconditionally. A purge after the store is lost therefore makes it look present again and lifts the capture refusal while earlier history is gone.
- `quickscale dr` runs the engine with `docker exec` in the operator's local backend container (`_dr_adapter.py:33-41`), where Compose bind-mounts the checkout (`docker-compose.yml.j2:51,82`). A purge run in the Railway container writes a journal that DR never reads. No document says where to run `quickscale_orgs_purge_organization` in production.
- Unchanged from the prior pass: the tombstone is in the restored database (`models.py:473-518`, `_purge_support.py:282-372`); there is a refusal-only preflight at all 12 restore and sync entry points; production replay exists only in `testing/purge_replay.py`.

**Counter-evidence:** Restore stays fail-closed after journal loss: a missing store raises (`_purge_barrier.py:64-68,205-209`), and a live tombstone without journal history blocks older recovery points (`purge_barrier.py:204-224,311-340`). That protection lasts only while the live database keeps the tombstone. The accepted local-media containment (`runtime/settings.py:368-411`) shows the pattern of refusing container-local storage in production; no equivalent exists for the journal. Whether operators run purge and backup locally (persistent disk) is an out-of-repo question, and it caps how likely a split is, not the mechanism.

**Merged evidence from the parallel pass** (kept inside this finding rather than as separate findings, per this report's judgment): (a) `purge-authority-lifecycle-gap` — a purge whose row transaction rolls back after the intent write leaves a pending intent that blocks every restore and media sync until a later purge of the same organization succeeds, and a pre-upgrade project with retained recovery points cannot adopt a store; (b) `dr-route-transport-unbound` — `quickscale dr --database` always runs in the local backend container while the report names a remote route (`_dr_adapter.py:21-66,153-162`), which is why the journal DR reads is the operator checkout's; (c) `recovery-state-host-local` — backups and purge authority default to `.quickscale/backups`. All three are manifestations of the same missing durable home and are reconciled here.

**Fix-regression audit:** SA339 b1–c2 removed the "history only inside the restored DB" mechanism in the local and Compose reality, and it preserved fail-closed restore. In the documented production reality it *relocated* the authority to another rewindable domain, and it minted a new availability failure (capture refusal after redeploy) plus a silent re-creation path. The finding stays open with the new station cited.

**Why it compounds:** The growth variable is completed purges, multiplied by retained recovery points, multiplied by the execution locations (container, `railway run`, `quickscale dr`) that can hold a journal. Each purge adds history whose survival depends on where it was written. Each redeploy resets the container copy.

**Detection signal:** `BackupConfigurationError: Could not establish the durable purge-authority store` after a redeploy; a journal directory created by a purge with no earlier history; purge IDs present in one environment's journal and absent from the one restore reads.

**Steelman:** Purge, backup and restore are operator commands, plausibly always run from the operator checkout, where the journal persists alongside the backups. In that case the container path is never used. That holds only if it is enforced. Nothing refuses a container-local journal, and the CLI hints at running commands in the service (`_deploy_service_config.py:331`).

**Correct shape:** Purge intent is recorded in one store that every execution location writes and every restore reads, that survives redeploys, and whose absence is never recreated silently. Where that cannot be guaranteed, purge refuses.

**Do-nothing cost:** For the first project to install backups on Railway, backups stop after the first redeploy, or purge history splits across machines. Each real purge adds an unreconciled fact.

**Options:**
1. **Refuse ephemeral or unbound journal locations (S–M, preferred).** Mirror the local-media guard: in production settings, refuse purge and backup unless the journal path is on a declared persistent location (a volume or the backup storage target). Make `_journal_lock` stop creating a missing store when history may exist. This removes the silent paths without new infrastructure. Two-way door.
2. **Move the journal to the backup storage target (M).** Write intent records alongside the backup artifacts (local or S3), which every capture and restore already reads. This needs an atomic append protocol on object storage. It is a one-way retention commitment.
3. **Accept with operator containment (S).** Document "run purge, backup and restore only from the operator checkout" and refuse those commands when `RAILWAY_*` is detected. Revoke on the first real erasure.

**Recommendation:** Option 1 now. It is contained and matches the existing local-media guard. Option 2 belongs with SA339 production activation. **Size:** M overall. **Reversibility:** one-way door once real purges depend on the journal. Before the first real erasure, verify that the store's location, retention and the replay path are the same one restore reads. **Guard:** the production settings refusal, which reuses the existing check style. **Acceptance check:** from source, purge refuses in the container without a declared persistent journal, and capture never meets a silently recreated store. Proposed isolated test (not run): purge, then redeploy (drop the directory), then capture and restore, with the result a refusal naming the lost history. **First step:** remove the unconditional `mkdir` from `_journal_lock` for an existing project with recovery points.

### Finding 6: Tenant M2M through tables are unscoped

**ID:** `tenant-m2m-through-unprotected` · **Status:** open (new; from the merged parallel pass, spot-verified by the main agent)

**Rank rationale:** Medium blast radius (2) × Medium likelihood (2) = **4**, Steep. The through rows are tenant-to-tenant relations with no org column, RLS, or composite equality; shipped writers validate, but the database does not. Confidence High for the mechanism, Medium for impact.

**Horizon & trigger:** **6–18 months**; a new tenant M2M relation, a project-owned tenant model with an M2M, or a writer that adds a foreign tag/object directly. **Confidence:** High (classification and tests read); impact mitigated by shipped writers. **Context dependence:** wrong-for-now when tenant M2M/project-owned models are used; generated application.

**Problem:** Three implicit tenant-to-tenant ManyToMany through tables are recorded as known-unprotected `PENDING_REMEDIATION` deferrals (SA421), so the relation rows have no organization column, FORCE RLS, or composite equality.

**Evidence:**

- `quickscale_modules/orgs/src/quickscale_modules_orgs/tenancy.py` derives auto-created through tables whose two endpoints are tenant models and reports them as `PENDING_REMEDIATION` with a shared deferral reason; other auto-created through tables remain `EXCLUDED_REVIEWED`.
- `quickscale_modules/orgs/tests/_tenant_table_registry.py` pins `crm.Contact_tags`, `crm.Deal_tags`, and `blog.Post_tags` as the reviewed `PENDING_REMEDIATION` deferrals; `test_tenant_table_conformance.py` derives the tenant-to-tenant set from the endpoints, requires it to equal that reviewed set, and fails a new through table (SA421).
- `quickscale_modules/blog/src/quickscale_modules_blog/models.py:474` and `quickscale_modules/crm/src/quickscale_modules_crm/models.py:105,198` define the M2M fields. Migrations create plain through tables with only the two FKs and no org column/constraint.
- `quickscale_modules/crm/tests/test_services.py:877–898` deliberately adds `own_tag` and `foreign_tag` in one call and then expects reads under the current org to filter the foreign tag. The row exists.
- `quickscale_modules/orgs/src/quickscale_modules_orgs/_tenancy_references.py:155–189` derives composite equality from `ForeignKey` fields only; `checks.py:432–481` W007 cannot see M2M through relations. `docs/technical/decisions.md:726` requires every tenant-owned child/detail table to denormalize `organization_id` and use direct FORCE-RLS.

**Counter-evidence:** The through row carries only two FK identifiers; every shipped writer validates same-org (CRM services/serializers/admin, blog services/admin); endpoint RLS/tenant managers hide foreign relations on normal reads; the deferral is deliberate and documented, and the derived conformance gate bounds it (SA421). The risk is an integrity/existence-oracle/cascade path, not a straightforward read leak. The declared child-table rule can be argued not to cover an association table; that is the ambiguity the finding asks to settle.

**Why it compounds:** Growth variable = tenant-to-tenant M2M relations. Each new relation adds another unprotected table; the derived gate now fails a new one until it is protected or explicitly reviewed, so the pattern cannot grow silently. Purge/delete ordering and composite-FK guarantees do not see the through rows.

**Detection signal:** A through row whose endpoint `organization_id`s differ; a new tenant M2M through table in the registry; a cross-org cascade/protect or a foreign relation surviving purge. A metadata check can derive all implicit through tables between tenant models and flag any without org scope.

**Steelman:** The relation is low-confidentiality (two IDs), shipped writers validate, and the exclusion is reviewed; the current code does not expose a cross-tenant read. That is real. But the database invariant is absent, the test itself creates the cross-org row, and every new M2M repeats it. The correct fix may be a DB constraint rather than a schema rewrite.

**Correct shape:** Every tenant-to-tenant relation table either carries the organization scope (explicit through model with `organization_id`, composite FKs, RLS) or is protected by an enforced same-org constraint/trigger; the classification derives from the relation endpoints, not a hand exclusion.

**Do-nothing cost:** Cross-org through rows can accumulate; purge and cascade behavior can cross tenants; a new M2M is now detected by the derived gate, but the database invariant stays absent until the migration release. The isolation claim (“22 enrolled models + marker-derived project models”) is weaker than the documented child-table rule.

**Options:**

1. **Explicit through models with org scope and RLS (L, preferred).** Replace auto-created through tables with explicit models carrying `organization_id`, composite FKs, and the two-policy RLS; append migrations (never edit frozen ones).
2. **Database same-org constraint/trigger (M).** Keep the auto-created table and enforce that both endpoints’ organization_ids match on insert/update; a conformance test derives every tenant M2M.
3. **Remove tenant M2M fields (S–M).** Model the relation through an explicit tenant-owned entity if the product can accept the shape; avoids the generic mechanism.

**Recommendation:** Option 1 if the relation is durable domain data; Option 2 if schema churn is the larger risk. Either way, derive the through-table classification from the endpoints instead of an exclusion. **Size:** L. **Reversibility:** **one-way door** (schema/data migration on frozen history; append, never rewrite). **Guard:** a conformance test that every implicit or explicit tenant-to-tenant relation is org-scoped or constraint-protected; a cross-org insert fails at the database. **Acceptance check:** source/migration shows the through tables protected; an isolated cross-org add is refused; normal same-org writes and reads still work. **First step:** decide explicit through model vs trigger, then add one derived check that lists all tenant M2M through tables.

**Check slice (SA421, 2026-11-16):** the derived classification landed without a schema change. `tenancy.py` derives every auto-created ManyToMany through table between tenant models from its `ManyToManyField` endpoints, reports those tables as `PENDING_REMEDIATION` with a shared deferral reason instead of the old blanket `EXCLUDED_REVIEWED`, and exposes the derived gap set. The conformance gate pins the three reviewed deferrals and fails a new tenant M2M; the `quickscale_orgs.W008` system check lists each derived table. That closes the detection half only: the tables still carry no organization column, FORCE-RLS policy or same-org constraint, so the finding remains open for the migration release.

### Finding 7: Every ticket edits shared hand ledgers

**ID:** `process-ledgers-hand-synced` · **Status:** resolved (SA426; new in this pass).

**Rank rationale:** Low blast radius (1) × High likelihood (3) = **3**, Linear. No product behavior breaks, but every ticket pays it, and it is the measured majority of non-product activity.

**Horizon & trigger:** **now**: every ticket and every track sync. **Confidence:** Medium. The mechanism and counts were verified; how much of the delivery time it costs is inferred. **Context dependence:** wrong-for-now, for the parallel-track AI delivery model on the maintainer toolchain.

**Problem:** Ticket status is held in hand-edited shared files (`roadmap.md` prose and tables, CHANGELOG, the `RETAINED_CLOSED_TICKETS` test pin, literal count pins in gate tests) that every parallel track must edit and merge, instead of being derived from one source.

**Evidence (re-verified):** `test_roadmap_consistency.py:13` `RETAINED_CLOSED_TICKETS` grew 165 → 223 entries (+58, 0 removed); 58 of 211 non-merge commits edit it. `:280` asserts that every `[x]` ticket parsed from roadmap.md (`:279`) is in the set, so the set restates what the test already parses. `roadmap.md` was edited by 168 of 210 commits and had non-empty merge resolutions in 78 merges. 44 commits were roadmap-only. Literal pins: `== 96` module settings at 3 stations, and `1d9049de` exists only to fix a missed one. The SA90 output-hash fixture changed in 37 of 211 commits. Contract steps are minted per commit (watchlist `adoption-ledger-per-commit`).

**Counter-evidence:** The roadmap consistency test is structural (it pins the DAG, tables and IDs), and that part is valuable for cold-start sessions. Exception lists mostly shrink. The gate registry is derived. Only the closed-ticket set and the count literals are pure restatement.

**Why it compounds:** The growth variable is tickets multiplied by tracks. Each ticket appends to the pin and the shared prose; each extra track multiplies merge resolutions. The pin never shrinks.

**Detection signal:** the share of commits touching no product source (53% in this delta) and the number of merges resolving `roadmap.md`.

**Steelman:** The pin forces a deliberate acknowledgement when a ticket closes, and the shared roadmap is the coordination surface for AI sessions with no memory. A deliberate step is cheap for one ticket. Its value does not depend on restating the closed set in a second file.

**Correct shape:** Closed-ticket status has one source (the roadmap checkbox or the CHANGELOG line), and tests derive from it. Counts are derived from the code they count.

**Do-nothing cost:** About one in four commits stays pin-only or ledger-only, and track merges keep hand-resolving the roadmap.

**Options:** (1) **Delete the closed-ticket pin and the count literals (S, preferred):** derive them from the parsed roadmap and the manifests. Two-way door, and nothing is added. (2) Per-track roadmap fragments merged at integration (S–M): fewer conflicts, but a new assembly step. (3) Accept: keep it as the deliberate cost of the cold-start model.

**Recommendation:** Option 1, consistent with the maintainer's stated preference to remove pins rather than add apparatus. **Size:** S. **Reversibility:** two-way door. **Guard:** none; the existing consistency test keeps its structural checks. **Acceptance check:** closing a ticket changes only the roadmap checkbox and one CHANGELOG line. **First step:** replace `RETAINED_CLOSED_TICKETS` with the parsed checked set.

**Resolution (SA426, 2026-11-16):** `RETAINED_CLOSED_TICKETS` is removed; closed ticket state now comes from the roadmap's own checked entries, and the CHANGELOG remains the release history (its entry rules carry no ticket IDs, so no second ID ledger is derived). The three literal module-settings totals are replaced by sums read from each shipped `module.yml`'s `config.mutable` declarations, so adding a setting needs no gate edit. Every structural check in the consistency test — canonical schedule, unique IDs, open/closed coverage, dependency DAG, the required-prerequisite rule and the synthetic invalid-shape controls — still runs; a closing ticket now edits only its roadmap state and one CHANGELOG line, with no test pin or count literal to update. This closes the finding; the SA427 re-audit remains the independent verification.

## Change-cost probe

Paper probes only; the stations are authoring points.

| Target | Stations | Verdict |
|---|---|---|
| Change the kit's theme bootstrap or add a kit script | `quickscale_ui/theme.py` → kit tests → `base.html.j2` copy → `settings/base.py.j2` hash → contract manual step → hand edit in every project | **Finding 2 evidence** |
| Add an interactive island to a module page | `module.yml` `islands:` → island source → page template tag → (new kit React component: user-owned theme file plus a contract step) | Happy path is 6 stations and sound; the kit-component branch is Finding 2 |
| Add a kit partial used by two modules and the theme | partial, tags, CSS, snapshots, module templates, theme template, contract step (12–14) | Partially Finding 2; snapshot gates hold the copies |
| Remove htmx | kit helpers, middleware, 2 modules, frozen settings in every project, npm deps, docs (25+) | One-way door through Finding 2 |
| Add a 13th module with a page, an island and an env var | ≥10 stations; the island and env var need only `module.yml`; public-page lists in 3 generated files plus repo tests | Hand family folded into Finding 2; the module count pin is watched |
| Give billing an Extension class | 0 core edits, ~6 module-local stations, ~5 hand pins (setting count ×3, plan prompt, adapter snapshot, test settings) | Core exonerated; pins are Finding 7 |
| Add a mutable option that changes emitted output | `module.yml` plus module behavior; the resolver, schema and intent digest derive it | Exonerated |
| Add a new distribution (`quickscale-ui`, done) | about 10 gate root lists plus 11 or more release stations; most gate lists missed | **Finding 4 evidence** |

**Fix-regression audit:**
- **SA347 (apply intent):** the mechanism is removed and the digest covers the new inputs (theme, islands via manifest version, the `QS_<MODULE>_EXTENSION` option). Not covered: the render-tool version, which `quickscale check` detects.
- **SA339 b1–c2:** relocated in the production reality (Finding 5); sound in the local reality.
- **SA390 (SPA retirement):** removed the seam vocabulary from core (seam literals 14 → 1, rule-37 allowlist 40 → 35). It left subtraction residue: `frontend_resources` in 5 manifests with a 368-line parser and no consumer, the `spa_routes` vocabulary declared by 0 manifests, a dead Vite proxy list, and 17 of 22 npm runtime dependencies unused. These are cleanup tickets, not a new commitment.
- **SA362 (update split):** preserved the seal, journal and guard.

## Fix order and interactions

- **Finding 1 before or together with Finding 2.** Moving kit wiring into package references (Finding 2) rewrites many adopted base/settings checks; with per-step identity (Finding 1) in place, that migration must reissue IDs instead of silently relaxing them. Finding 1 amplifies Finding 2.
- **Finding 2 before SA395/SA396.** The sites should adopt the kit-owned shell once, not twice.
- **Finding 3 is independent and small.** It touches `quickscale_ui/reporting.py` and the JSON formatter; land it before the sites go live on the kit reporter.
- **Finding 6 is independent.** It needs appended migrations (never edits to frozen ones); coordinate with the unscheduled migration release (`migration-release-unlisted-label-state`) so the through tables are not migrated twice.
- **Finding 4 is independent and cheap.** It amplifies Finding 2, because the kit's unit suite is the first line of defense for the kit-owned fragments that Finding 2 would add.
- **Finding 5 is independent.** Its option 1 must preserve fail-closed restore and module-owned idempotent executors.
- **Finding 7 is independent** and reduces the merge cost of all the others.

None of the fixes conflicts with another.

## Sound load-bearing decisions

1. **Manifest-owned islands and options.** `module.yml` `islands:` is the single source of the registry, shims, Tailwind sources and hashes (`module_wiring_manager.py:345-371`). `quickscale check` refuses duplicates. New options flow through the resolver, schema and intent digest with no extra stations.
2. **Fail-closed, intent-bound apply and update.** The intent gate runs before any effect (`intent.py:201-340`, `_steps.py:108`). `state.yml` has a single owner with atomic writes. The update seal, journal and guard survived the SA362 split (`_module_update_seal.py:75-167`, `_module_update_journal.py:65-238`).
3. **Marker-derived tenancy with forced RLS.** 22 models; new public views and sitemaps go through the public-read mixin. The SA402 cache helper is opt-in and private by default, and authenticated responses are never public. CSP uses a fixed hash, so cached pages cannot replay a nonce.
4. **Generic retirement and runtime facade.** `retired_settings` E004 covers 12 of 12 modules, and `get_extension` needs no core edits per module. Module code depends only on `quickscale_core.runtime`, whose size held while 74 module importers grew.
5. **One refusal barrier in front of destructive recovery.** It sits in front of all 12 restore and sync entries and discovers purge obligations with no hand list. Keep it when Finding 5 is fixed.

## Accepted commitments

- **`production-local-media-flag`**: containment re-verified after the rename as `QS_ALLOW_LOCAL_MEDIA` (`runtime/settings.py:368-411`, generated production settings), with no fallback to the old name. Revocation trigger (first real upload or second media-bearing project): **not evidenced in repository; the live trigger is unverified**. SA395 makes experto-ai-web a second project; whether it stores media is a question for the team.

## Watchlist

New near-findings:
- **`adoption-ledger-per-commit`**: the vintage gate requires a fresh step per non-merge commit (`check_project_contract_vintage.py:25-31,591-617,652-716`) and nothing compacts steps (119 steps; the CSP chain `sa377b → sa377c → sa377c1 → sa379c → sa392b` adds then removes a hash). It fails the "compounding" gate for projects: fresh projects pre-record every step (`_state.py:228`), and passing manual checks auto-record. The cost is maintainer authoring and prose volume (the doc says 80/146 at `migration_upgrade_path.md:58`). Trigger: a released (not in-cycle) intermediate step that requires an action later reverted.
- **`managed-output-set-hand-enumerated`**: the managed-output set is spelled out at 6 update/remove sites (`_module_update_io.py:216-225,401-410,469-475,523-527`, `_module_update_helpers.py:194-200`, `remove_command.py:232-240,312-320`). SA391 caught its sixth site only in review (`603945ec`). Trigger: a managed output missed at one site reaching main.
- **`extension-mechanism-plurality`**: the Extension class coexists with AppConfig capabilities (12 → 13), provider options (4 modules), dotted settings and `mailer=`. `extension_surfaces` names none of these, and its only consumer is rule 52. This is a deliberate staged migration (decision of 2026-11-14). Trigger: a second module migrates while keeping a parallel mechanism for the same behavior.
- **`env-retirement-no-generic-refusal`**: settings have generic E004 but env vars have per-name outcomes. A leftover `QUICKSCALE_ENVIRONMENT=production` silently becomes `local` for backup naming and provenance; the planned leftover refusal (N15) comes after the release that ships the rename. It fails the "compounding" gate (the population is fixed). Trigger: **SA395/SA396 migrate sites with old variables**. Treat it as a ticket inside those tasks.
- **`migration-release-unlisted-label-state`**: the label rename must transform 16 frozen migrations, RLS-bearing `0001`s in 6 modules, project template overrides, archives (N13), and label-stemmed persisted values that no N-slice lists (`NotificationMessage.template_key`, session/cache keys, PostHog event names). Trigger: scheduling N2/N3.

Carried, with this pass's evaluations:
- **Module and configuration growth**
  - `core-holds-module-vocabulary`: not fired (seam literals 14 → 1, allowlist 40 → 35; no new core module branches).
  - `manifest-dsl-vocabulary-growth`: **fired**. `islands` serves blog only with about 466 core lines, and top-level keys went 16 → 19. It still fails the "load-bearing" and "compounding" gates as a finding: the island DSL is generic and sound, and the actual cost is dead vocabulary (`frontend_resources`, `spa_routes`) left by the SPA retirement, which is a deletion ticket. New trigger: a manifest key whose only consumer is a gate.
  - `ci-provisioning-hand-pins`: not fired (`== 12`).
  - `modules-english-only`: not fired. Translation markers appear in only 2 of 126 touched templates, which is a coherence note.
  - `subscription-status-single-writer`: not fired (the same 10 billing files).
- **Gate and platform copies**
  - `release-gate-version-blind`: not fired. Stations agree at 0.90.0; TestPyPI is still `continue-on-error` (`publish.yml:377`). The new unmanaged station `quickscale_ui/__init__.py` belongs to Finding 4.
  - `trigger-inputs-legacy-name`: not fired. `SKIP_STEPS_COVERED_BY_CI_E2E` (from the unlabeled `25074c40`) is a manual flag, not `trigger_inputs`, but it is an unrecorded claim about which bytes ci-e2e ran on. Trigger: the release gate skipping lanes on an automatic signal.
  - `node-pin-duplication`: not fired (all 15 files agree; Node is still needed for islands).
  - `postgres-image-pin-duplication`: not fired (11 files on 18.6).
  - `cli-prompt-guard-hand-list`: not fired (discovery). `module_config.py` has 5 raw prompts outside the automated roots.
- **Work ownership and topology**
  - `two-filesystem-lock-implementations`: 3 owners, no fourth; the disposition holds.
  - `restore-lock-local-host`: not fired (no replicas configured).
  - `session-advisory-lock-pooling`: not fired (`conn_max_age=600`, no pooler).
- **Authority and lifecycle**
  - `tenant-removal-coverage`: 5 obligation owners and 5 anonymize handlers, unchanged; trigger unverified.
  - `admin-tenant-authority`: `orgs/admin.py` unchanged; trigger unverified.
- **Rendering**
  - `generator-autoescape-off`: not fired (HTML templates 10 → 12, only `project_name` interpolated).

Carried from the parallel pass (its trigger evaluations, not independently re-derived except where noted):
- `orgs-kit-dependency`: **resolved 2026-11-17** (SA422). orgs declares `quickscale-ui` in `module.yml` and `pyproject.toml`, and rule 39's template scan refuses a module that loads `qs_ui` without the declaration.
- `extension-setting-environment`: the worked example puts `QS_NOTIFICATIONS_EXTENSION` in `settings/local.py`, which production never loads. Trigger: a real project follows the example or a second extension ships.
- `package-step-pin-not-self-satisfying`: package proof reads a pin that apply does not advance for no-module projects. Trigger: a no-module upgrade or a patch-release package step.
- `test-settings-default-copies`: 87 of 96 defaults are repeated in tests. Trigger: a manifest default changes without a test failure.
- `public-page-contract-unenforced` (qualifies, below the cut): 3 of 9 marked views lack `seo`; the hand-maintained public-page lists are folded into Finding 2. Trigger: a new public page or a crawl regression.
- `restore-outcome-not-durable`: the admin restore spawn ordering is not a durable delivery protocol. Trigger: a hard crash between `pg_restore` and the post-steps, or a runbook needing resumable restore state.
- `recovery-point-cross-store`: the DB dump precedes media capture and `dr execute` can apply one surface. Trigger: a media-bearing recovery treated as coherent without both surfaces.
- `recovery-deletion-no-shared-exclusion`: recovery and purge share no lease or effect-boundary recheck. Trigger: a concurrent purge and restore, or a second operator/host.
- `media-row-lifecycle-unowned`: ordinary row update/delete/replacement and user editor uploads orphan objects. Trigger: a real media delete/update or a storage-cost review.
- `tenant-fk-equality-advisory`: project-owned tenant-to-tenant FKs are W007 warning-only and not in generated CI. Trigger: a project-owned tenant FK or a cross-org write.
- `session-org-get-mutation`: GET paths write the active/debug org session. Trigger: an authenticated cross-site top-level GET, or org selection becoming security-sensitive.
- `social-theme-template-coupling`: social views render theme-owned templates (same root as this pass's `social-module-ui-in-theme-templates`). Trigger: a second theme or a module-only install.
- `kit-form-markup-two-sources`: kit tag partials and the Django form renderer duplicate control markup. Trigger: structural/ARIA drift or a new widget.
- Below the cut: `csp-module-templates-unguarded` (no inline module script today), `never-public-prefix-table-drift` (unmarked default is private), `island-tri-contract-unlinked` and `island-consumer-path-hand-synced` (one island; a second triggers), `dynamic-outputs-escape-vintage-watch` (the island registry can change without a contract step), `ui-contract-not-kit-surface-bound` (no `v2` yet; matches this pass's `kit-surface-versioned-for-modules-only`, folded into Finding 2).

Retired this pass: `seam-unversioned` (obsolete: the SPA seam is deleted, and island props travel in the same response).

## Rejected candidates

- `apply-intent-omits-render-version`: `quickscale check`'s kit-stamp refusal detects the residual.
- `bootstrap-csp-hash-skew`, `kit-surface-versioned-for-modules-only`, `module-public-pages-restated-in-user-tests`, `kit-react-half-frozen-in-theme`, `theme-content-gates-mutating-commands`: manifestations folded into Finding 2.
- `contract-ledger-never-retires` / `contract-step-per-template-byte`: re-located to the watchlist (`adoption-ledger-per-commit`) after cold verification showed the auto-record of final-state checks.
- `pending-intent-no-terminal-for-abandon` / parallel pass's `purge-authority-lifecycle-gap`: not ranked separately; merged into Finding 5 as a manifestation (it fails closed and shares the missing-durable-home root).
- `dr-database-route-unbound` / parallel pass's `dr-route-transport-unbound` (tech lead): the `--database` route still always `docker exec`s locally. Not ranked: one adapter seam with a flat cost; it is the operating assumption behind Finding 5's split-filesystem evidence and otherwise a technical ticket. The parallel pass ranked it 6–18 months, Medium × High; this report keeps the rejection.
- Notification once-only dispatch (tech lead): the recorded best-effort policy (`decisions.md:685`) holds, and SA405 changed only the backend lookup. Reopen it on a durable-delivery requirement.
- `spa-retirement-residue`: dead code, flat cost. Delete it as cleanup tickets (`frontend_resources` parser, `spa_routes`, Vite proxy, unused npm dependencies, stale "React" prompt text).
- `theme-axis-vestigial`, `kit-stylesheet-copy-pair`, `kit-cache-helper-holds-route-vocabulary`, `social-module-ui-in-theme-templates`, `website-migration-generated-file-lists`, stale rule-31 citations: bounded tickets or coherence items, with no compounding root beyond Finding 2 or 4.
- SA402 cache scope, sitemaps/JSON-LD, htmx CSRF: killed by the private default, the public-read mixin and the CSRF middleware.
- From the parallel pass: contract "vacuous adoption" (24 dead IDs, 34 optional targets) is a manifestation of Finding 1; `region-class-unused-and-unverified` (0/119 instances) is a one-step cleanup; managed output collision has one current producer; procedural tenant isolation and privileged-command policy copies stay killed.

## Questions that would change the ranking

- Where do operators run purge, backup and restore in production, and does any live project install the backups engine? "Always from the operator checkout, never installed in the app" would demote Finding 5's likelihood; "in the Railway service" would move it to now.
- Will the kit's shell contract (bootstrap, script set, middleware) keep changing after 0.90? "Frozen" would allow accepting Finding 2 under option 3.
- Does experto-ai-web store uploaded media (revocation of `production-local-media-flag`)?
- Is an adopted step ID meant to certify the exact check text at adoption, or "the current intent of that step"? The second reading would demote Finding 1 to a documentation decision.
- Is any log sink (error tracker, retained platform logs) attached to generated projects? A retained sink raises Finding 3's likelihood to High.
- Are billing pricing and social pages intended as SEO content pages (`public-page-contract-unenforced`)? Does a non-superuser staff account hold tenant-model admin permissions (`admin-tenant-authority`)?

## Red flags (out of scope — fix now)

None. This is not a credential scan or a runtime exposure assessment. The nearest items are the silent `QS_ENVIRONMENT` fallback for leftover old variables during the site migrations (watchlist `env-retirement-no-generic-refusal`) and the vacuous kit-stamp check (Finding 4). Both are ticket-sized.

## Coherence hand-offs

- `extension_surfaces`: `base_classes` declared by blog and crm without an abstract model; settings and base_classes are checked only by a README regex; no check that the `QS_<MODULE>_EXTENSION` option exists.
- Stale rule-31 citations: 11 code citations, including the registry's DELEGATED entry for rule 41.
- The theme axis has one legal value but 9 generator branches and the plan prompt still offer a choice ("React + TypeScript + shadcn/ui").
- `orgs` now declares the `quickscale-ui` dependency its seven `qs_ui` templates need (resolved 2026-11-17 by SA422).
- The notifications provider swap covers only the send call; the stored `provider_name` and webhook ingestion stay Resend-bound.
- From the parallel pass: module tests import sibling private names in 41 sites across 12 module pairs; three modules included `orgs`' private `_debug_banner.html` partial (the kit shell now renders the banner once; SA417); form controls have three renderings with only CSS class equality gated; `ui_contract: v1` is declared by every module but not derived from the kit surface.

## Reconciliation log


The historical entries below preserve the prior v11 audit trail. Their old counts, dates, and interim statuses are superseded by the dated current-pass entries afterward; they are not current-state assertions. The prior full text remains in git history.

- 2026-11-03 — `generated-contract-adoption-unverified`: **still-open**. SA336 a/b are a partial fix: classes and deterministic managed/region writes landed, but 70/72 steps remain non-mechanical, 0 steps declare a `content_check`, no runtime reads it, and `sa318`/`sa320c` remain bulk-confirmable. The fix relocated the compounding into the `content_check` declaration (shape-only) and the `applied_mechanical_step_classes` gate. Step count 68 → 72; classes 55/15/2/0.
- 2026-11-04 — `generated-contract-adoption-unverified`: **partially resolved** (SA336 c1, c3). All 55 manual steps declare a check that adoption evaluates, and the tenant lane is refused when absent. Still open: informational auto-record, per-step flag behavior, region refresh, and the probe.
- 2026-11-04 — `generated-contract-adoption-unverified`: **partial further** (SA336 c2). The two package-only steps (`sa334a`, `sa334b`) are classified `package` and record from the project's installed `quickscale-core` lockstep pin with no flag on apply/update; the other 13 informational steps change project files and still need the confirmation. Still open: per-step flag behavior, region refresh, and the probe (SA336 c4, d).
- 2026-11-04 — `generated-contract-adoption-unverified`: **mechanism resolved, probe open** (SA336 c4). `apply`/`update` record every verified manual step and every informational step with no flag; the confirmation records only passing steps, may proceed for one invocation, and names each failing target; a no-delta `apply` refreshes a present managed region whose body drifted or has no recorded hash. Remaining: the acceptance probe (SA336 d).
- 2026-11-04 — `generated-contract-adoption-unverified`: **resolved** (SA336 d). The acceptance probe in `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py` runs the real `quickscale update` path with no `--confirm-contract-adoption` against an existing project pinned to 0.90.0: it records `sa334a-request-only-shell-routes` from the pin, leaves the managed URLconf and the user-owned views byte-identical, and resolves `/settings/`, `/profile/`, and the org-scoped shell paths through a project-owned request-only view. The control shows the retired 0.89.0 capturing pattern raises `TypeError`, and an unchanged manual target still blocks a plain run unrecorded. A live two-version update remains an isolated experiment; the step count and class census are unchanged. Finding count **1**; roadmap rank for the media finding is now **1**.
- 2026-11-03 — `cli-headless-gap`: **resolved** (SA335). One shared `--yes`/`--non-interactive` option, one `interaction` helper and 0/1/2 exit-code contract, E2E uses `--yes`, and the AST prompt guard covers the four commands. Fix-regression audit: mechanism removed, interactive default and `remove --force` preserved, no new structural commitment beyond the watchlist prompt-guard list.
- 2026-11-03 — `media-ownership-unmodeled`: **still-open**. No media code changed in the delta; SA338/SA339 are scheduled but not landed; no real uploads documented; the accepted local-media flag still holds the durability exception.
- 2026-11-04 — `media-ownership-unmodeled`: **partially resolved** (SA338 a). New keys carry an org/user segment, all five media routes use storage's owner-aware builders, and a closed-world `FileField` conformance gate covers the shipped modules; old keys stay readable. Still open: SA338 (b) purge `DELETE_FILE` obligation and SA339 inventory, durable purge record, and restore.
- 2026-11-04 — `media-ownership-unmodeled`: **partially resolved** (SA338 b). Blog and listings declare a `DELETE_FILE` purge obligation and delete their owner-scoped objects after the row transaction commits; a failed object delete fails the command and is retried through the purge tombstone, and a conformance gate fails a tenant media model whose app declares no obligation. Still open: row/tenant deletion outside the purge, SA339 durable purge record, and restore.
- 2026-11-04 — `media-ownership-unmodeled`: **partially resolved** (SA339 a). The read-only `quickscale_storage_media_inventory` report lists local and S3-compatible keys with no file-field or text-field reference and pre-owner keys; it deletes nothing. Still open: SA339 (b) durable purge record and SA339 (c) restore re-application.
- 2026-11-03 — `production-local-media-flag`: **carried** (revocation trigger not fired; no real uploads; no second media-bearing project).
- 2026-11-03 — watchlist: all 15 prior items carried with trigger evaluations; new `cli-prompt-guard-hand-list` and `postgres-image-pin-duplication`; `deploy-railway-prompt-bound` rejected (no automation consumer) with a revival trigger.
- 2026-11-03 — prior `Questions`: answered/updated — no second project; SA336(c) is the next Track 3 slice; no real uploads; the backups engine is not installed on the live project (bap-web uses Railway recovery and local media); no erasure/export obligation is recorded.
- 2026-11-03 — prior `Red flags`: none existed; none found now.
- 2026-11-03 — roadmap rank labels: the roadmap still called `media-ownership-unmodeled` "rank 3"; with `cli-headless-gap` resolved this pass, the rank was **2**. The 2026-11-04 log entry below records the next re-rank to **1** after the contract finding resolved.
- 2026-11-03 — **count correction**: the prior audit's 68/131 and `migration_upgrade_path.md`'s 72/135 are not reproducible from `project_contract.yml`; the measured HEAD count is **72 steps / 124 nested adoption entries**. The step trend is unchanged; the docs should correct the nested count or name the counting method.
- 2026-11-03 — earlier resolved IDs (`generated-file-ownership-unmodeled`, `generated-deploy-topology-unmodeled`, `backup-restore-incoherent`, `apply-state-dual-owner`, `module-upgrade-no-reconciler`, `vendored-module-edits-undetected`, `tenant-admin-default-org`, and the rest of the prior report's log) remain resolved; no regression observed in the delta. The prior report's full log is in git history (`git show 1edc5293:docs/others/arch-audit.md`).
- 2026-11-03 — reconciliation counts: prior open findings **3**; resolved this pass **1** (`cli-headless-gap`); still-open **2**; regressed **0**; new findings **0**; accepted **1** carried; watchlist **15 carried + 2 new**; red flags **0**.

### Prior independent pass — 2026-11-04, e885a107 plus fingerprinted inputs

- 2026-11-04 — `media-ownership-unmodeled`: **still-open**. Fresh review independently confirms restored-away purge authority. SA338 owner keys/executors and SA339 inventory remove the live-purge gaps; history outside the restored DB and mandatory restore reconciliation remain absent. Original ID retained; unscheduled generic row-orphan deletion is scoped to the removal watch.
- 2026-11-04 — `media-ownership-unmodeled`: **partially advanced** (SA339 b groundwork). The b1 store and b2 purge writer are implemented: a provisional record under `.quickscale/backups/purge-records/` is written inside the top-level purge transaction and marked committed at the commit boundary, survives a pre-purge database restore, and refuses a failed write, caller-owned outer transaction or disabled autocommit. Restore still neither reads nor replays the record, so the finding stays open for (c1)/(c2); the slice checkboxes remain open pending the re-plan's prerequisites and contract review.
- 2026-11-04 — `apply-resume-unbound-intent`: **new open**. Changed desired intent reuses an old ordinal prefix; cold-verified across all 16 steps. Existing mutable-option drift can be repaired by another apply; no permanent-hidden-drift claim.
- 2026-11-04 — `generated-contract-adoption-unverified`: **resolved remains verified** (`02b80146`, `c9a564d1`, `0a679d2b`, `d24481a2`, `e885a107`). Read current checks and acceptance tests; no test executed. Mechanism removed rather than moved: pin-proven and content-proven steps record independently, failing manual checks cannot become adoption, and deterministic region repair preserves outside edits.
- 2026-11-04 — `cli-headless-gap`: **resolved remains verified** (SA335, `d126962f`). Shared option/helper and guarded four-command flow remain; hand-list limitation retains its separate watch ID.
- 2026-11-04 — `production-local-media-flag`: **accepted remains carried**. Prior operator testimony retained; source containment verified; no revocation event evidenced, but live first-upload/second-project trigger unverified. Former roadmap acceptance quotation is absent; no replacement decision invented.
- 2026-11-04 — `core-holds-module-vocabulary`: **carried** (trigger not fired: twelve modules and no new module-named apply step; flat six-provider social exception remains).
- 2026-11-04 — `manifest-dsl-vocabulary-growth`: **carried** (single-module keyword trigger not fired; generic adoption vocabulary did grow and serves multiple modules).
- 2026-11-04 — `session-advisory-lock-pooling`: **carried** (source has no transaction-mode pooler; actual pooler/affinity trigger unverified; ordinary session pooling alone does not fire it).
- 2026-11-04 — `modules-english-only`: **carried** (Spanish module-page trigger not fired; portal deferred and explicit English-only policy unchanged).
- 2026-11-04 — `two-filesystem-lock-implementations`: **carried** (third-implementation trigger not fired; exactly two source implementations verified).
- 2026-11-04 — `ci-provisioning-hand-pins`: **carried** (thirteenth-module trigger not fired; helper count pin remains twelve).
- 2026-11-04 — `trigger-inputs-legacy-name`: **carried** (gate-skip trigger not fired; only E2E allowlist/schema/projection consumers found).
- 2026-11-04 — `subscription-status-single-writer`: **carried** (second provider/source writer trigger not fired; external direct writers unverified).
- 2026-11-04 — `release-gate-version-blind`: **carried** (version mismatch trigger not fired at 0.90.0; TestPyPI-only failure trigger unverified; Codecov allowance is not TestPyPI).
- 2026-11-04 — `node-pin-duplication`: **carried** (incomplete-bump trigger not fired; six template/document stations agree).
- 2026-11-04 — `tenant-removal-coverage`: **carried** (request/obligation trigger unverified; five obligation owners and current avatar callback limit recorded).
- 2026-11-04 — `admin-tenant-authority`: **carried** (live trigger unverified; narrowed to delegated staff with relevant admin permissions, not every staff account).
- 2026-11-04 — `seam-unversioned`: **carried** (no skew incident supplied; live trigger unverified).
- 2026-11-04 — `generator-autoescape-off`: **carried** (unvalidated HTML-input trigger not fired on inspected paths; validated slug supplies checked HTML context).
- 2026-11-04 — `restore-lock-local-host`: **carried** (cross-host/second-instance trigger unverified; source lock remains container-local).
- 2026-11-04 — `cli-prompt-guard-hand-list`: **carried** (new-unlisted-prompt trigger not fired in delta; fifteen files hand-listed and operator exceptions remain).
- 2026-11-04 — `postgres-image-pin-duplication`: **carried** (drift/incomplete-bump trigger not fired; current stations agree on PostgreSQL 18.6).
- 2026-11-04 — `generated-file-ownership-unmodeled`: **resolved remains verified** (SA320 module-owned project blocks/managed outputs, generic admin hook and derived region contract still present; fixing history retained in earlier reports).
- 2026-11-04 — `generated-deploy-topology-unmodeled`: **resolved remains verified** (SA321 predeploy schema work, DB readiness and serving media guard preserved; fixing history retained in earlier reports).
- 2026-11-04 — `backup-restore-incoherent`: **resolved remains verified** (SA322 captured bytes/checksums, version/migration compatibility and same-host restore exclusion preserved; deletion-history continuity is the separately retained media root; fixing history retained in earlier reports).
- 2026-11-04 — `apply-state-dual-owner`: **resolved remains verified** (SA317 state.yml remains sole applied-state owner; new intent finding does not justify duplicating it; fixing history retained in earlier reports).
- 2026-11-04 — `module-upgrade-no-reconciler`: **resolved remains verified** (SA319 recorded exact target set and resumable single finalization preserved; fixing history retained in earlier reports).
- 2026-11-04 — `vendored-module-edits-undetected`: **resolved remains verified** (SA305 recorded-tree comparison, unverifiable-provenance refusal and explicit override preserved; fixing history retained in earlier reports).
- 2026-11-04 — `tenant-admin-default-org`: **resolved remains verified** (operator-only System/sole-org fallback and unresolved non-operator refusal remain; delegated-authority premise kept on watchlist; fixing history retained in earlier reports).
- 2026-11-04 — prior red flags: **none to reconcile; none identified now**. No supplied credential-scan or runtime evidence was invented.
- 2026-11-04 — previous questions: no new operator answers supplied; deployment assertions from prior prose remain dated testimony. Restore-aware deletion remains optional in current roadmap until real upload/erasure; no new schedule or external obligation inferred.
- 2026-11-04 — evidence corrections: actual YAML counts are 68/131 at `1edc5293`, 72/135 at `9b337c33` and HEAD; 124 was quote-sensitive undercount. Old assertions of no second reader are withdrawn: author counts cannot show review. Prior header was stale relative to retrospectively edited closeout prose. Current header/index/fingerprints identify this pass.
- 2026-11-04 — reconciliation counts against previous live state: **1 still-open / 0 newly resolved / 0 regressed / 1 new**; previously resolved contract/CLI and seven named historical mechanisms reverified; **1 accepted carried / 17 watchlist carried / 0 retired / 0 red flags**. Ranked total: 2.
- 2026-11-06 — `apply-resume-unbound-intent`: **resolved** (SA347 b). `quickscale apply` binds the canonical desired/execution digest to a fresh recovery ledger before step 1 and refuses a changed, legacy, or newer-format intent before embedding, provenance repair, skipping, or finalization; `--discard-recovery` is the explicit reviewed fresh-plan path and rolls back no local or remote effect. The enforcement row, summary and index are updated from source and the new gate/recovery tests, not an independent re-audit. Ranked total: **1**.
- 2026-11-06 — `cli-prompt-guard-hand-list`: **advanced** (SA359). The prompt scan walks every shipped CLI source and its reachable imports from the four automated command roots, and a synthetic new-import case proves a direct prompt is rejected without a file-list edit; the enforcement-row, index and watchlist prose are updated from source and tests, not an independent re-audit. Raw operator push/deploy prompts remain outside the automated roots; trigger not fired. Ranked total: **1**.
- 2026-11-06 — `media-ownership-unmodeled`: **partially advanced** (SA339 b1). The module-neutral purge-authority port and append-only intent journal land with isolated fixtures for pending, terminal, retry, idempotent repeated writes, corrupt/unavailable storage, and legacy v1 read-through. The orgs purge writer still writes the existing v1 record until b2, and restore still neither reads nor replays either history (c1/c2), so the finding stays open.
- 2026-11-06 — `media-ownership-unmodeled`: **partially advanced** (SA339 b2). The orgs purge writer records an approved intent in the append-only purge-authority journal before any destructive row delete and appends its terminal outcome at the commit boundary; a failed intent write refuses the purge before deletion, a crash leaves pending intent evidence, and a failed terminal mark may leave the intent pending or visible but not durably confirmed; the tombstone retry records and completes a new intent and retries the outstanding effects. The legacy v1 records stay readable and are no longer written. Restore still neither reads nor replays either history (c1/c2), so the finding stays open.
- 2026-11-06 — `media-ownership-unmodeled`: **partially advanced** (SA339 c1). The DR restore preflight reads the purge-authority journal, both legacy readers, the installed apps' `DELETE_FILE` obligations and live purge tombstones before a destructive restore or media sync. It refuses an unreadable or missing authority, a pending or provisional intent, a live purge with no independent record, or a recovery point at or before a completed purge, and reports a dry-run plan scoped to each affected organization's `org/<uuid-hex>/` prefix with every other organization excluded; no replay or deletion executor runs. A media sync also requires a durable file-effects completion before the recovery point, so a terminal alone does not clear a capture made before a failed delete's retry. The first capture creates the store only when no recovery point is retained, so a lost store stays a refusal. Replay acceptance (c2) remains, so the finding stays open.
- 2026-11-07 — `media-ownership-unmodeled`: **partially advanced** (SA339 c2). An isolated, disposable-fixture backup → purge → guarded restore/media-sync scenario proves a pre-purge recovery point refuses before any destructive step while a post-purge capture passes; the installed apps' module-owned idempotent `DELETE_FILE` executors run through the purge-authority port in test fixtures only. A newly installed app's obligation joins discovery without a hand-list; a crash mid-replay leaves the intent pending and a later terminal reconciles it; unavailable history refuses; unrelated organizations' rows and media survive. Production replay and cutover remain disabled, so the finding stays open.
- 2026-11-06 — `two-filesystem-lock-implementations`: **trigger fired** (SA339 b2). The purge-authority journal adds a third first-party filesystem lock owner for one organization's append publication. Disposition: retain three purpose-specific locks (state mutations, backup/restore exclusion, journal publication); a fourth implementation or a shared-abstraction need reopens consolidation. The 2026-11-04 entry remains historical.
- 2026-11-11 — v0.90 release reconciliation: no ranked, accepted or watchlist item changes status. `media-ownership-unmodeled` remains open with production replay disabled under the SA339 activation watch; `production-local-media-flag` remains accepted; the three-lock watch retains its recorded disposition. The release's env-var rename is reflected in the `backups-restore-gate-env-coupling` rejection, now naming `QS_BACKUPS_ALLOW_RESTORE`; resolved mechanisms were not re-audited and no new finding is asserted.

### Parallel pass — 2026-11-15, ce5933b7 (separate agent; merged by the pass below)

- 2026-11-15 — `media-ownership-unmodeled`: **resolved** (SA339 b1/b2/c1/c2; `f5f96b41`, `00de0d1d`, `cd1dd259` and the b1 port). The original mechanism — the only durable purge authority living inside the database an older restore rewinds — is removed: the intent journal is outside the database, restore and media sync run a refusal-only preflight before any destructive step/lock, and a pre-purge recovery point is refused. The purge retry/tombstone path remains idempotent. The fix minted a new lifecycle gap (no abort/adoption transition), reported as `purge-authority-lifecycle-gap`; production replay remains an activation watch, not a correctness requirement. Prior sound decisions (ordered purge, provider guards, captured-byte checks, media executors) preserved.
- 2026-11-15 — `apply-resume-unbound-intent`: **resolved remains verified** (SA347b). Canonical intent is bound before step 1 and changed/unidentified intent is refused before effects; no regression observed in the delta.
- 2026-11-15 — `generated-contract-adoption-unverified`: **resolved remains verified** (SA336). Content/pin proofs execute, failing manual checks cannot become adoption, and managed regions repair deterministically. The new `contract-step-identity-unbound` finding is a separate identity/evidence invariant; it does not reopen the SA336 verification mechanism.
- 2026-11-15 — `cli-headless-gap`: **resolved remains verified** (SA335/SA359). The shared option/helper and discovered-source prompt scan remain; the hand-list limitation is still `cli-prompt-guard-hand-list` (trigger not fired).
- 2026-11-15 — historical resolved IDs: `generated-file-ownership-unmodeled`, `generated-deploy-topology-unmodeled`, `backup-restore-incoherent`, `apply-state-dual-owner`, `module-upgrade-no-reconciler`, `vendored-module-edits-undetected`, `tenant-admin-default-org`, and the earlier mechanisms listed in the prior log **remain resolved**; the v0.90 delta did not regress them. No fresh acceptance-probe was run for them.
- 2026-11-15 — `production-local-media-flag`: **accepted remains carried**. Source containment reverified; no revocation event evidenced; live first-upload/second-project trigger unverified. The new DR/purge findings do not accept it.
- 2026-11-15 — **new findings:** `contract-step-identity-unbound`, `log-redaction-absent`, `station-inventory-open-world`, `dr-route-transport-unbound`, `purge-authority-lifecycle-gap`, `tenant-m2m-through-unprotected`. All six passed the four §0 gates, a steelman, and cold verification.
- 2026-11-15 — **watchlist:** all 17 prior IDs carried with this pass's trigger evaluations (see Watchlist); 17 new IDs added: 11 primary (`public-page-contract-unenforced`, `media-row-lifecycle-unowned`, `extension-setting-environment`, `restore-outcome-not-durable`, `recovery-state-host-local`, `tenant-fk-equality-advisory`, `social-theme-template-coupling`, `kit-form-markup-two-sources`, `orgs-kit-dependency`, `recovery-point-cross-store`, `recovery-deletion-no-shared-exclusion`) and six below-cut (`csp-module-templates-unguarded`, `never-public-prefix-table-drift`, `island-tri-contract-unlinked`, `island-consumer-path-hand-synced`, `dynamic-outputs-escape-vintage-watch`, `ui-contract-not-kit-surface-bound`). No prior watch item was silently dropped.
- 2026-11-15 — prior accepted commitments: **1 carried** (no revocation); prior red flags: **none**; prior questions: no new operator answers, prior testimony remains dated.
- 2026-11-15 — reconciliation counts: prior live state **1 open** (`media-ownership-unmodeled`) → **1 resolved** this pass; **6 new findings**; **0 regressed**; **1 accepted carried**; **17 prior watchlist carried + 17 new**; **0 red flags**. Ranked total: **6**.
- 2026-11-15 — evidence corrections: the current YAML census is **119 top-level steps / 239 adoption instructions** (87 manual, 20 informational, 9 package, 3 managed); the prior 72-step figure was the `e885a107` snapshot. SA390's one-new-ID commit changed 31 existing checks and added 34 optional flags, not 21. The `v12` prompt's `snapshot_basis` is HEAD plus no dirty inputs; prior reports' header/closeout prose was not used as revision identity.

### Merged current pass — 2026-11-15, ce5933b7 (v12, clean tree)

The entries below supersede the parallel pass's statuses where they differ.

- 2026-11-15 — `media-ownership-unmodeled`: **still-open (fix relocated)**; the parallel pass's **resolved** status is overruled. SA339 b1–c2 put the independent journal at `BASE_DIR/.quickscale/backups/purge-authority/`, which is excluded from the image, has no volume on Railway, is recreated silently by `_journal_lock`, and is not the filesystem `quickscale dr` reads. Restore stays fail-closed while the live tombstone exists. Title narrowed to "Deletion authority has no durable home". Rank 3.
- 2026-11-15 — `contract-step-identity-unbound`: **new open** (rank 1; from the parallel pass, gate early-return and manifest-path contrast spot-verified).
- 2026-11-15 — `kit-runtime-in-user-owned-files`: **new open** (rank 2).
- 2026-11-15 — `log-redaction-absent`: **new open** (rank 3; from the parallel pass, reporter `href` and WARNING log plus forms recipient log spot-verified).
- 2026-11-15 — `package-roster-hand-enumerated`: **new open** (rank 4).
- 2026-11-16 — `package-roster-hand-enumerated`: **resolved by SA425**. One workspace-package roster in `scripts/gate_registry.json` now feeds the Make lanes, Bandit, the CSRF-exempt gate, coverage, the version tool and `quickscale check`; a removed root needs a named exclusion and the generated Make include is checked for currency.
- 2026-11-15 — `tenant-m2m-through-unprotected`: **new open** (rank 6; from the parallel pass, `EXCLUDED_REVIEWED` reason and the three pinned through tables spot-verified).
- 2026-11-15 — `process-ledgers-hand-synced`: **new open** (rank 7).
- 2026-11-15 — `station-inventory-open-world`: **superseded** (by `package-roster-hand-enumerated`; same root).
- 2026-11-15 — `purge-authority-lifecycle-gap`, `dr-route-transport-unbound`, `recovery-state-host-local`: **superseded** (merged into `media-ownership-unmodeled` as manifestations; `dr-route-transport-unbound` is not ranked).
- 2026-11-15 — `apply-resume-unbound-intent`: **resolved remains verified** (intent gate `_steps.py:108`; digest covers the new inputs; render-tool version residual detected by `quickscale check`).
- 2026-11-15 — `generated-contract-adoption-unverified`, `cli-headless-gap`, `generated-file-ownership-unmodeled`, `generated-deploy-topology-unmodeled`, `backup-restore-incoherent`, `apply-state-dual-owner`, `module-upgrade-no-reconciler` (after the SA362 split), `vendored-module-edits-undetected`, `tenant-admin-default-org`: **resolved remain verified**; no regression found.
- 2026-11-15 — `production-local-media-flag`: **accepted, carried** (containment holds as `QS_ALLOW_LOCAL_MEDIA`; live trigger unverified).
- 2026-11-15 — `seam-unversioned`: **retired** (SPA seam deleted by SA390; the parallel pass's carry is overruled).
- 2026-11-15 — `manifest-dsl-vocabulary-growth`: **trigger fired, carried** (the parallel pass's "not fired" is overruled) (`islands` serves one module; still fails the load-bearing/compounding gates; new trigger recorded).
- 2026-11-15 — `core-holds-module-vocabulary`, `session-advisory-lock-pooling`, `modules-english-only`, `two-filesystem-lock-implementations`, `ci-provisioning-hand-pins`, `trigger-inputs-legacy-name`, `subscription-status-single-writer`, `release-gate-version-blind`, `node-pin-duplication`, `tenant-removal-coverage`, `admin-tenant-authority`, `generator-autoescape-off`, `restore-lock-local-host`, `cli-prompt-guard-hand-list`, `postgres-image-pin-duplication`: **carried** (triggers not fired or unverified; evaluations in the Watchlist).
- 2026-11-15 — new watchlist: `adoption-ledger-per-commit`, `managed-output-set-hand-enumerated`, `extension-mechanism-plurality`, `env-retirement-no-generic-refusal`, `migration-release-unlisted-label-state`; plus 19 carried from the parallel pass (listed in the Watchlist; `recovery-state-host-local` merged into Finding 5).
- 2026-11-15 — prior red flags: none; none now. Prior questions: no operator answers supplied; carried in revised form.
- 2026-11-15 — evidence correction: contract counts at `e885a107` are 72/135 (55/13/2/2), not 75/138 (55/13/2/5).
- 2026-11-15 — reconciliation counts (merged): **1 still-open / 0 resolved / 0 regressed / 6 new**; 4 parallel-pass IDs superseded; 1 accepted carried; 16 prior watchlist carried + 24 new; 1 retired; 0 red flags. Ranked total: **7** (the cap).
- 2026-11-15 — `contract-step-identity-unbound`: **resolved** (SA412). The vintage gate now compares each existing step's semantic digest (class, content check with targets and optionality, package minimum) on ordinary commits, merge resolutions and the staged index; a changed evidence body needs a new id, a prose edit needs the explicit `prose_only: true` marker, and the rule applies from `step_identity_since` so earlier history stays exempt. The `1638d66a^..1638d66a` replay proved 31 silently rewritten steps (28 `optional` flips, two rewritten checks, three removed targets), all reissued with `-v2` ids; synthetic declaration-only rewrite, marker, boundary, staged, merge and reissued-id tests pin the behavior. Independent verification remains with SA427. Ranked total: **6 open** plus one resolved retained for the re-audit.
- 2026-11-16 — `process-ledgers-hand-synced`: **resolved** (SA426). `RETAINED_CLOSED_TICKETS` is removed and the closed set derives from the roadmap's checked entries; the three `== 96` module-setting pins derive from each shipped `module.yml`'s mutable settings declarations. Structural schedule/DAG/ID checks and the synthetic controls remain; a closing ticket adds no test-pin or count-literal edit and records one CHANGELOG line. Ranked total: **5 open** plus two resolved retained for the re-audit.
- 2026-11-17 — `orgs-kit-dependency`: **resolved** (SA422). orgs declares `quickscale-ui` in its manifest and Poetry dependency table; rule 39 scans a module's template tree for the `qs_ui` tag library and requires the dependency, with controls rejecting the old orgs shape and accepting the six peers. The focused module-conventions suite and live-tree check pass.
- 2026-11-16 — `tenant-m2m-through-unprotected`: **check slice landed** (SA421). Auto-created ManyToMany through tables between tenant models are derived from their relation endpoints and reported as `PENDING_REMEDIATION`; the conformance gate pins `crm.Contact_tags`, `crm.Deal_tags` and `blog.Post_tags` as the reviewed deferrals and fails a new tenant M2M, and `quickscale_orgs.W008` lists the derived tables. Database protection stays deferred to the migration release, so the finding remains open. Ranked total: **5 open** plus two resolved retained for the re-audit.
- 2026-11-17 — `media-ownership-unmodeled`: **partially advanced** (SA410, option 1). Production serving now requires `QS_PURGE_AUTHORITY_DIRECTORY` to name an absolute journal directory outside the application checkout; purge, capture, restore and media sync refuse an undeclared or container-local location, a normal system check reports it, and the adapter never recreates a missing store. The store is created only when no recovery point exists, so a lost journal refuses while naming the lost history. Production replay/cutover and the execution-location split (`quickscale dr` in the local backend container versus a Railway journal) stay in the SA339 watch, so the finding remains open. Ranked total: **5 open** plus two resolved retained for the re-audit.
