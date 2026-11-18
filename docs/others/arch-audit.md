Audited: 68d55acb62c451a7e372ee5e50e086adf34cefd2 (v90) · 2026-11-17 · working tree clean · prompt: deep-architectural-audit v12 · run: complete

## Orientation summary

QuickScale is a Python 3.14/Django 6 code generator, CLI and runtime library. It has twelve first-party modules embedded into generated projects by git subtree. It also ships four lockstep distributions: `quickscale-core`, `quickscale-cli`, `quickscale` and `quickscale-ui`, the UI kit with its partials, the `qs_ui` tags, the stylesheet, htmx helpers, CSP reporting and caching. Generated projects are Django/PostgreSQL 18 apps rendered on kit partials with per-page islands and a strict CSP. They are documented as one Railway service plus PostgreSQL. There are two deployment realities: (A) the maintainer/release toolchain and (B) the generated application. Persistence is local YAML generator state in reality A. In reality B it is PostgreSQL rows, local/S3 media, private backups, the purge-authority journal and, since SA442, a target-database lifecycle advisory lock. Configuration axes are unchanged since the prior pass. This is a single-maintainer repository delivered as three parallel AI tracks. This pass is **SA427**, the human-launched re-audit after wave A (SA407–SA426). **Growth direction:** SA400, then SA428 (fixes from this audit), then SA395/SA396, which migrate the SPA-era sites experto-ai-web and bap-web onto the kit. After that comes the unscheduled migration release (the `qs_` label and package renames). Scope: a fix-regression audit of every wave-A remediation, re-verification of every prior ID, and new structural commitments introduced by the delta. Leaf business logic is sampled.

This pass is a v12 re-run. Four parallel lens workers did the enumeration: contract/kit, redaction/gates, state/trust/recovery, and lifecycle/extension/measurements. The §0 gates, steelmen, ranking and every status were decided centrally. The main agent re-read each ranked anchor itself, so no separate cold verifier ran. Scratch ledgers live outside the repository.

### Snapshot and evidence basis

HEAD is the commit in the header line above. The working tree was clean at start and at the final check, and no untracked input was read. The only repository write is this deliverable; the prior file's SHA-256 was `a89cc3d9558b134a6da86428f48e5f30b39d19256dbce4d44d0705bfc33f6a7c`. No tests, generators, installs, migrations, services or network calls were run.

### Declared architecture

Unchanged from the prior pass (see git history), with three wave-A additions:
- the kit owns its page-shell wiring through `qs_shell_head`, `qs_shell_banner` and `qs_shell_scripts` and the `quickscale_ui.settings` exports;
- one workspace-package roster in `scripts/gate_registry.json` feeds the gates;
- a completed purge writes its history row in the target database, and a restore or media sync reads it (SA444b).

### Quality scenarios

| Stimulus | Boundary | Required response / measure | Source · competing quality |
|---|---|---|---|
| Kit release changes shell wiring | Existing project's user-owned `base.html` and settings | No hand edit for behavior inside an existing slot; hand-edit target unknown | SA415 · ownership versus upgrade reach |
| Migrate an SPA-era site onto the kit | User-owned theme, renamed env vars, interrupted update | The site serves and stays isolated; no leftover variable is silently ignored | SA395/SA396 · speed versus safety |
| Redeploy, or restore from another host, after a purge | Database purge history, lifecycle lease | The purged organization stays absent, or the restore refuses; RPO/RTO unknown | SA339/SA444b/SA442 · erasure continuity versus availability |
| Rename or add a distribution (N2+) | Gates, CI lanes, release stations | Every gate and release station follows without hand edits | SA425 · gate breadth versus pipeline cost |

### Boundary map (changes since the prior pass only)

| Edge | Kind | Invariant owner | Assumption |
|---|---|---|---|
| Kit ↔ user-owned shell | build/config | the kit, for behavior inside its three slots | A new slot still needs a manual step (SA417) |
| Purge, restore, media sync ↔ lifecycle lock | shared state | `dr_engine/_lock.py`, a PostgreSQL session advisory lock on the target database (SA442) | Two host spellings of one database take one lock; a transaction-mode pooler is unsupported |
| Production settings ↔ purge history | config | `register_purge_history_table`; generated settings refuse the retired journal names | The history table is excluded from every dump, and media sync requires its effects completion (Finding 2 resolved) |
| Workspace roster → gates | build | `scripts/workspace_packages.py`; closed-world under `make ci` | Release stations do not read it (Finding 1) |
| Client report → sink → logs | authority/effect | `reporting.py` allowlist and throttle; core `RedactionFilter` | Three copies of the redaction policy |

**Critical path.** `quickscale update` resumes after an interruption. SA411 moved the journal to v2 (closed keys; v1 is still read) with an `outputs` digest map derived from `_update_tracking_paths`. A v1 journal read by the newer CLI therefore has empty outputs, and the resume is refused as unowned. It fails closed and needs a manual cleanup. `remove` refuses while a journal is open. The seal and guard are unchanged.

**Failure branch.** A purge runs in the Railway container against a declared `QS_PURGE_AUTHORITY_DIRECTORY` that has no volume behind it. A redeploy then drops the journal and the lease. A later capture refuses, because recovery points exist and the store is missing; it no longer silently recreates the store. A restore through `quickscale dr` runs in the operator's local container with `DEBUG=True`, where the location refusal is inert, and reads the local journal. It remains fail-closed only while the live tombstone exists.

### Measurements and history

Filter: no merges; commits touching more than 30 files dropped; docs, CHANGELOG, roadmap, lockfiles, `__pycache__` and tests excluded from churn. History is one author identity.
- **Delta** `ce5933b7..HEAD`: 35 non-merge commits and 27 merges.
  - 15 of the 35 commits (43%) touch no product code.
  - 33 of 35 edit `roadmap.md`.
  - All 17 merges with a non-trivial resolution resolved `roadmap.md`, and 16 of them resolved CHANGELOG.
  - One merge (`17106cca`) hand-resolved `project_contract.yml` across SA417 and SA424.
- **Contract ledger:** 119 → **126** top-level steps and 239 → 252 adoption steps. By class: manual 91, informational 22, package 10, managed 3. 37 reissued IDs (35 `-v2`, 2 `-v3`) and 3 `prose_only` markers.
- **Exception lists:**
  - `security_suppressions.json` grew from 3 to **25** entries. 20 of the new ones are line-pinned Bandit findings in `quickscale_ui` added by SA425, and SA417 re-pinned them.
  - Secret-scan suppressions went from 15 to 18.
  - The SA90 hash fixture was re-pinned in 5 commits.
  - `RULE_7_ALLOWED_TEMPLATE_MOUNTS` is unchanged at 16.
  - `RETAINED_CLOSED_TICKETS` is deleted (it held 223 entries).
- **Fan-in:** `quickscale_core.runtime` has 78 importers outside core, the same count at both ends of the delta (the prior pass counted 75 with a different method). `quickscale_ui` went from 54 to 59. The runtime grew from 3,428 to 3,832 lines (`purge_authority.py` +211, `settings.py` +191).
- **Churn leaders in the delta:**
  - `_module_update_ownership.py` (+542, new);
  - `reporting.py` (+312);
  - `_module_update_helpers.py`;
  - `_vintage_identity.py`;
  - `project_contract.yml`.
- **Census:**
  - 22 tenant models;
  - 16 frozen module migrations;
  - 3 filesystem lock owners (the lease reuses the backup lock);
  - 3 tenant M2M through tables, all still unprotected;
  - 19 top-level manifest keys;
  - 1 Extension class.

**Delta classification:**
- 21 closeout commits (SA407–SA426 plus SA411 and SA417), each verified against its roadmap slice;
- 12 roadmap-only housekeeping commits;
- 2 audit-doc commits (`e04fab97`, `3b3ab136`).

The only unlabeled-behavioral item is the merge `17106cca` contract resolution; it was read and is behavior-preserving. SA416 (`bfa5a566`) changed CSRF emission and public-cache behavior in the kit with no contract step. That is by design for lockstep package behavior; see the watchlist entry `package-proof-reads-core-pin-only`.

### Coverage and residual risk

**Read in full:**
- `_vintage_identity.py`;
- `_shell.py` and the shell partials;
- `quickscale_ui/settings.py`;
- `base.html.j2`;
- `runtime/purge_authority.py`;
- the lease section of `_lock.py`;
- the `_purge_barrier.py` store creation;
- the journal parser and `_module_update_target.py`;
- the SA411 remove diff;
- `workspace_packages.py` roster checks;
- the consistency test.

**Sampled:**
- the vintage gate modules;
- `_module_update_ownership.py`;
- `reporting.py` and `qs-errors.js`;
- the release stations;
- `tenancy.py` and `checks.py`;
- `current_org.py`;
- `cache.py`;
- the 45 module logger call sites.

**Skipped:** the seal and guard bodies (unchanged), the SA409 internals, and the test bodies.

The `frontend-interaction-a11y` unit was sampled again; this is its second sampled run, justified in the next paragraph.

Kit semantics and keyboard/focus behavior were not reviewed again. The delta touched no interaction partial apart from the shell fragments, which were read in full. A third sampled run must examine it fully.

`active: I, II, III, IV, V, VI, VII, VIII, IX, X, XI, XII, XIII, XV, XVI, XVIII, XIX, XX, XXI · inert: none · unassessed: XIV (no volume change in delta), XVII live economics, live recovery evidence · archetypes: generator, CLI, library, trusted module host, monorepo, generated tenant service, server-rendered frontend (interaction sampled) · finding lenses: I, II, X, XIII, XV, XVI, XVIII.`

Out-of-repo unknowns:
- where operators run purge, backup and restore;
- whether a Railway volume backs `QS_PURGE_AUTHORITY_DIRECTORY`;
- whether any live project installs the backups engine;
- the env vars present on the two sites;
- PyPI environment protections.

Source establishes mechanisms, not incident frequency.

## Enforcement census

| Invariant | Where enforced | Kind | Trend since last pass |
|---|---|---|---|
| Option shape and startup values | resolver, schema, AppConfig checks (12 of 12) | structural | Stable |
| Retired settings and wiring fields refused | `retired_settings` E004; `_RETIRED_WIRING_FIELDS` (`spa_routes`) | structural | +1 retired list; `frontend_resources` still parsed with no consumer |
| Retired env vars refused | ENV rename map at settings load; the refusal names the `QS_*` replacement (`sa434-retired-env-refusal`) | structural | **SA434: was convention** |
| Module imports only the runtime facade | layer/import checks | gated, closed-world | Stable |
| Shared-namespace prefixes | module-conventions rules | gated | Stable |
| Kit ↔ shell wiring | kit tags and settings exports; `FORM_RENDERER` and `DJANGO_VITE` still literal in user settings | structural within the 3 slots | **SA415: was convention** |
| Package-step proof | reads the `quickscale-core` pin only (`adoption_checks.py:376`) | gated, core pin only | New watchlist |
| Gate coverage of package roots | workspace roster; closed-world under `make ci` | gated, closed | **SA425: was convention** |
| Release-station distribution lists | 9 stations, 11 hand-listed sites | convention | **Unchanged (Finding 1)** |
| Bandit suppressions | line-pinned JSON | gated, per line | 3 → 25 (Finding 1) |
| Tenant scope and row equality | TenantManager, forced RLS, composite FKs, role guard | structural, 22 models | Stable |
| Tenant M2M through rows | derived classification; W008 warning; `KNOWN_UNPROTECTED_TENANT_M2M` pin (3) | gated detection, no database protection | Detection added (Finding 3) |
| CSRF | middleware; htmx meta from `qs_shell_head`, omitted on public-cache pages | structural | SA416 |
| Logging and reporting redaction | `RedactionFilter` and `JsonFormatter`; redacting admin-mail handler; report allowlist, per-request cap and throttle | structural (3 policy copies, no parity test) | **SA413: was absent** |
| Database purge history | history table excluded from dumps; restore replay; media effects proof | structural, database-backed | SA444b (Finding 2 resolved) |
| Purge / restore / media-sync exclusion | target-database PostgreSQL advisory lock over a direct session (SA442) | structural, cross-host | SA442; pooler caveat remains |
| Applied state and resume intent | StateManager; intent digest | structural | Stable |
| Update content and resume ownership | seal, journal v2 with output digests, guard; remove refuses an open journal | structural | Strengthened (SA411) |
| Adopted step identity | per-step semantic digest; reissue or `prose_only` | gated per step | SA412; marker is sticky (watchlist) |
| Closed-ticket acknowledgement | roadmap checkbox, parsed | structural, derived | SA426 |

## Summary table

| Rank | ID | Title | Horizon | Conf. | Size | Reversibility |
|---|---|---|---|---|---|---|
| 1 | `package-roster-hand-enumerated` | Release stations still hand-list distributions | now | High | S | two-way door |
| 2 | `media-ownership-unmodeled` | Recovery authority lives on whichever host runs it | 6–18 months | High | M | one-way door |
| 3 | `tenant-m2m-through-unprotected` | Tenant M2M through tables are unscoped | 6–18 months | High | L | one-way door |

Ranks 1 and 2 tie at 6. Both have High confidence and Linear compounding, so the horizon decides: now beats 6–18 months.

Problem statements:
1. SA425 derived the gate roots, but the 9 release stations still restate the distribution set by hand, and kit Bandit findings are suppressed by line number. The next rename or new distribution edits every release station, and a miss is silent.
2. The purge journal's durability is a path heuristic. The lifecycle lease is now a target-database advisory lock (SA442), but the journal still lives on whichever host's filesystem runs the command, and `quickscale dr` runs in a different place from a container purge.
3. Three tenant-to-tenant M2M through tables still have no organization column, RLS or same-org constraint. They are now detected, not protected.

## Machine-readable index

```yaml
schema: arch-audit/v12
audited: 68d55acb62c451a7e372ee5e50e086adf34cefd2
snapshot_basis: "68d55acb62c451a7e372ee5e50e086adf34cefd2 (v90); working tree clean; no untracked inputs read; deliverable excluded"
run: complete
continuation:
  units:
    - {id: delta-measure, state: complete, runs_sampled: 0, last_basis: 68d55acb62c451a7e372ee5e50e086adf34cefd2}
    - {id: frontend-kit, state: complete, runs_sampled: 0, last_basis: 68d55acb62c451a7e372ee5e50e086adf34cefd2}
    - {id: extension-config, state: complete, runs_sampled: 0, last_basis: 68d55acb62c451a7e372ee5e50e086adf34cefd2}
    - {id: state-trust-recovery, state: complete, runs_sampled: 0, last_basis: 68d55acb62c451a7e372ee5e50e086adf34cefd2}
    - {id: gates-build-release, state: complete, runs_sampled: 0, last_basis: 68d55acb62c451a7e372ee5e50e086adf34cefd2}
    - {id: lifecycle-recheck, state: complete, runs_sampled: 0, last_basis: 68d55acb62c451a7e372ee5e50e086adf34cefd2}
    - {id: change-cost-probe, state: complete, runs_sampled: 0, last_basis: 68d55acb62c451a7e372ee5e50e086adf34cefd2}
    - {id: fix-regression-audit, state: complete, runs_sampled: 0, last_basis: 68d55acb62c451a7e372ee5e50e086adf34cefd2}
    - {id: frontend-interaction-a11y, state: sampled, runs_sampled: 2, last_basis: 68d55acb62c451a7e372ee5e50e086adf34cefd2,
       note: "delta touched only shell fragments (read in full); a third sampled run must examine kit partial semantics fully"}
items:
  - {id: package-roster-hand-enumerated, status: resolved, rank: 1, title: "Release stations still hand-list distributions", lenses: [XIII, XV], horizon: now, confidence: High, size: S, reversibility: two-way door, depends_on: [], amplifies: [], anchors: [.github/workflows/publish.yml, scripts/check_release_published.py, scripts/install_global.sh, scripts/security_suppressions.json, scripts/workspace_packages.py], first_seen: 2026-11-15, last_verified: 2026-11-17}
  - {id: media-ownership-unmodeled, status: resolved, rank: 2, title: "Recovery authority lives on whichever host runs it", lenses: [I, IV, X, XVI, XVIII], horizon: 6-18 months, confidence: High, size: M, reversibility: one-way door, depends_on: [], amplifies: [], anchors: [quickscale_core/src/quickscale_core/runtime/purge_authority.py, quickscale_core/src/quickscale_core/dr_engine/_lock.py, quickscale_cli/src/quickscale_cli/commands/_dr_adapter.py, quickscale_core/src/quickscale_core/generator/templates/railway.json.j2], first_seen: 2026-11-02, last_verified: 2026-11-18}
  - {id: tenant-m2m-through-unprotected, status: open, rank: 3, title: "Tenant M2M through tables are unscoped", lenses: [I, II], horizon: 6-18 months, confidence: High, size: L, reversibility: one-way door, depends_on: [], amplifies: [], anchors: [quickscale_modules/orgs/src/quickscale_modules_orgs/tenancy.py, quickscale_modules/orgs/tests/_tenant_table_registry.py, quickscale_modules/crm/src/quickscale_modules_crm/models.py, quickscale_modules/blog/src/quickscale_modules_blog/models.py], first_seen: 2026-11-15, last_verified: 2026-11-17}
  - {id: production-local-media-flag, status: accepted, title: "Recorded local ephemeral production-media exception", last_verified: 2026-11-17}
  - {id: shell-slot-set-open, status: watchlist, last_verified: 2026-11-17}
  - {id: prose-only-marker-sticky, status: watchlist, last_verified: 2026-11-17}
  - {id: redaction-policy-three-copies, status: watchlist, last_verified: 2026-11-17}
  - {id: package-proof-reads-core-pin-only, status: watchlist, last_verified: 2026-11-17}
  - {id: adoption-ledger-per-commit, status: watchlist, last_verified: 2026-11-17}
  - {id: managed-output-set-hand-enumerated, status: watchlist, last_verified: 2026-11-17}
  - {id: extension-mechanism-plurality, status: watchlist, last_verified: 2026-11-17}
  - {id: env-retirement-no-generic-refusal, status: resolved, last_verified: 2026-11-17}
  - {id: migration-release-unlisted-label-state, status: watchlist, last_verified: 2026-11-17}
  - {id: core-holds-module-vocabulary, status: watchlist, last_verified: 2026-11-17}
  - {id: manifest-dsl-vocabulary-growth, status: watchlist, last_verified: 2026-11-17}
  - {id: session-advisory-lock-pooling, status: watchlist, last_verified: 2026-11-17}
  - {id: modules-english-only, status: watchlist, last_verified: 2026-11-17}
  - {id: two-filesystem-lock-implementations, status: watchlist, last_verified: 2026-11-17}
  - {id: ci-provisioning-hand-pins, status: watchlist, last_verified: 2026-11-17}
  - {id: trigger-inputs-legacy-name, status: watchlist, last_verified: 2026-11-17}
  - {id: subscription-status-single-writer, status: watchlist, last_verified: 2026-11-17}
  - {id: release-gate-version-blind, status: watchlist, last_verified: 2026-11-17}
  - {id: node-pin-duplication, status: watchlist, last_verified: 2026-11-17}
  - {id: tenant-removal-coverage, status: watchlist, last_verified: 2026-11-17}
  - {id: admin-tenant-authority, status: watchlist, last_verified: 2026-11-17}
  - {id: generator-autoescape-off, status: watchlist, last_verified: 2026-11-17}
  - {id: cli-prompt-guard-hand-list, status: watchlist, last_verified: 2026-11-17}
  - {id: postgres-image-pin-duplication, status: watchlist, last_verified: 2026-11-17}
  - {id: extension-setting-environment, status: watchlist, last_verified: 2026-11-17}
  - {id: package-step-pin-not-self-satisfying, status: watchlist, last_verified: 2026-11-17}
  - {id: test-settings-default-copies, status: watchlist, last_verified: 2026-11-17}
  - {id: public-page-contract-unenforced, status: watchlist, last_verified: 2026-11-17}
  - {id: restore-outcome-not-durable, status: watchlist, last_verified: 2026-11-17}
  - {id: recovery-point-cross-store, status: watchlist, last_verified: 2026-11-17}
  - {id: recovery-deletion-no-shared-exclusion, status: watchlist, last_verified: 2026-11-17}
  - {id: media-row-lifecycle-unowned, status: watchlist, last_verified: 2026-11-17}
  - {id: tenant-fk-equality-advisory, status: watchlist, last_verified: 2026-11-17}
  - {id: session-org-get-mutation, status: watchlist, last_verified: 2026-11-17}
  - {id: social-theme-template-coupling, status: watchlist, last_verified: 2026-11-17}
  - {id: kit-form-markup-two-sources, status: watchlist, last_verified: 2026-11-17}
  - {id: csp-module-templates-unguarded, status: watchlist, last_verified: 2026-11-17}
  - {id: never-public-prefix-table-drift, status: watchlist, last_verified: 2026-11-17}
  - {id: island-tri-contract-unlinked, status: watchlist, last_verified: 2026-11-17}
  - {id: island-consumer-path-hand-synced, status: watchlist, last_verified: 2026-11-17}
  - {id: dynamic-outputs-escape-vintage-watch, status: watchlist, last_verified: 2026-11-17}
  - {id: ui-contract-not-kit-surface-bound, status: watchlist, last_verified: 2026-11-17}
```

## Ranked findings

### Finding 1: Release stations still hand-list distributions

**ID:** `package-roster-hand-enumerated` · **Status:** resolved (SA431). It was marked resolved by SA425, reopened by this pass for the release stations, and closed by SA429–SA431: the stations read the roster and the kit's Bandit suppressions are keyed by file and test ID.

**Rank rationale:** Medium blast radius (2) × High likelihood (3) = **6**, Linear. Release breakage stays inside the toolchain. The trigger is on the roadmap: the N2+ package renames, and any fifth distribution.

**Horizon & trigger:** **now.** The trigger is the next distribution rename or addition. **Confidence:** High; every station was grepped and the anchors re-read. **Context dependence:** wrong-regardless, in the release toolchain.

**Problem:** The shipped-distribution set now has one owner for the gates (the workspace roster). The release path still restates it at every station. SA425 also replaced the kit's missing Bandit coverage with line-pinned suppressions, a new hand-synced list.

**Evidence (newly established this pass):**
- The roster is closed-world for gates: `scripts/workspace_packages.py` runs under `make ci` (`Makefile:1480`).
- These release stations do not read the roster:
  - `.github/workflows/publish.yml:294` `PACKAGES=("quickscale_core" "quickscale_ui" "quickscale_cli" "quickscale")`;
  - `publish.yml:259` codecov file list;
  - `scripts/check_release_published.py:43`;
  - `prepare_publish.py`, `publish.sh`, `_installed_wheel_venv.sh`;
  - `install_global.sh:316-321`, a per-package build block;
  - `ci.yml` codecov and lane flags;
  - `e2e.yml`.

  That is 11 hand-listed sites across 9 stations. SA425 itself added `--ui` by hand at 6 lane and codecov sites.
- `scripts/security_suppressions.json` went from 3 to 25 entries; 20 are line-pinned `quickscale_ui` Bandit findings (SA425), and SA417 re-pinned them.
- The roster glob `quickscale*/pyproject.toml` excludes `quickscale_modules`, which are enumerated separately.

**Counter-evidence:** Searched for a release-side consumer of the roster and a parity test between the roster and the publish lists: none found. `check_release_published.py` verifies what is on PyPI against its own list, not against the roster. The gate half of the prior finding is genuinely removed: lint, type, unit, coverage, CSRF, Bandit and the version tool all derive their roots.

**Fix-regression audit:**
- (i) The mechanism is removed for gates and survives at the release stations.
- (ii) Sound decisions are preserved.
- (iii) A new per-line suppression list was minted. Line pins move with every edit to a kit file, so they churn.

**Why it compounds:** Growth variable = distributions × release stations, plus the kit lines carrying suppressions. N2+ renames every distribution (`qs_*`). Each rename edits 11 sites, and a miss either publishes nothing or verifies the wrong set. Each kit edit near a suppressed line re-pins.

**Detection signal:**
- a published release missing one distribution;
- `check_release_published` passing while the roster has a fifth entry;
- suppression-only commits in `security_suppressions.json`.

**Steelman:** Release workflows are YAML and shell; deriving lists there costs indirection, and they change rarely. Line pins make each accepted Bandit finding explicit. But the roster already exists as JSON, and the rename release is scheduled. Do not fix if no distribution is renamed or added before the release toolchain is replaced.

**Correct shape:** Every release station derives its distribution list from the roster. Suppressions are keyed by rule plus symbol or file, not line number, or the code is fixed.

**Do-nothing cost:** The N2+ rename becomes an 11-site hand edit with silent misses, and each kit edit near a suppressed line costs a re-pin.

**Options:**
1. **Roster export (S, preferred).** Make `workspace_packages.py` print the list as shell or JSON, and have publish, CI and install read it. Add a test that every release station's list equals the roster. Two-way door.
2. **Parity test only (S).** Leave the lists in place and fail CI when any of them differs from the roster. Cheaper, but it keeps the copies (the §0 copy-pair rule).
3. **Accept until the rename release (S).** Revoke this acceptance when N2 is scheduled.

**Recommendation:** Option 1, plus rewriting the kit suppressions as file-plus-test-ID entries.
- **Size:** S.
- **Reversibility:** two-way door.
- **Guard:** the roster check fails when a release station holds a literal distribution list.
- **Acceptance check:** removing `quickscale-ui` from the roster changes what publish builds, with no other edit.
- **First step:** a `workspace_packages.py --format=shell` export consumed by `publish.yml:294`.

### Finding 2: Recovery authority lives on whichever host runs it

**ID:** `media-ownership-unmodeled` · **Status:** resolved (SA444b). SA410, SA437, SA442, SA443a, SA443b and SA444b advanced it, and SA408 relocated part of it.

**Resolution (SA444b):** the file journal, its location check and the `QS_PURGE_AUTHORITY_DIRECTORY` deployment requirement are retired. The target-database purge-history table is the sole authority: every dump excludes it, a capture carries its rows, a restore re-applies the union, and a media sync also requires the database-recorded effects completion. A live tombstone with no history refuses both recovery paths.

**Rank rationale:** High blast radius (3) × Medium likelihood (2) = **6**, Linear. It can recreate a purged organization after a redeploy or a second operator's restore. The lifecycle lease is now database-backed (SA442), so a concurrent purge and restore no longer run on two hosts; the journal remains host-local. The trigger needs a real erasure on a backups-enabled Railway project.

**Horizon & trigger:** **6–18 months.** The trigger is the first real erasure on a deployed project with the backups engine, or a second operator host. **Confidence:** High for the mechanism; whether a Railway volume is mounted is unknown. **Context dependence:** wrong-for-now, in the generated application.

**Problem:** Purge authority and its journal live on the filesystem of whichever process runs the command. The mutual-exclusion lease is now a PostgreSQL advisory lock on the target database (SA442). Production still accepts the journal location by path shape, not by durability, and the operator's `quickscale dr` path still reads a different host's journal from a Railway-container purge.

**Evidence (re-verified this pass):**
- `runtime/purge_authority.py:50-52,57-89`: production refuses a relative path, a path under `BASE_DIR`, or one under `/tmp`, `/var/tmp` or `/dev/shm`. It never checks for a mount or volume. `railway.json.j2` and `Dockerfile.j2` still declare no volume.
- The refusal runs only when `DEBUG` is off. `quickscale dr` still `docker exec`s into the local backend container, which runs `settings.local` with `DEBUG=True` (`_dr_adapter.py`), and so reads `BASE_DIR/.quickscale/backups/purge-authority`. The split is now documented as an operator obligation (`railway-operations.md:24-27`), not enforced.
- SA442 lock: `dr_engine/_lock.py` takes a PostgreSQL session advisory lock on the target database over a direct `QS_BACKUPS_DB_URL`/`DATABASE_URL` session, keyed by the database name. A purge on one host blocks a restore on another, two host spellings of one database take one lock, and an old-path file lease still blocks during the transition. A transaction-mode pooler cannot carry a session advisory lock.
- Removed: `_journal_lock` no longer recreates a missing store. Only `ensure_purge_authority_store` creates one, and only when no recovery point is retained.

**Counter-evidence:** Searched for a mount check, a volume declaration and a `DEBUG`-independent journal refusal: none found. The lifecycle lock is database-backed (SA442); restore stays fail-closed after journal loss while the live tombstone exists (`purge_barrier.py`), and a purge-barrier recheck runs inside the lock. Whether operators always run everything from one checkout is out of repository; it caps the likelihood for the journal.

**Fix-regression audit:**
- (i) Silent recreation is removed (good). Durability is relocated from "under `BASE_DIR`" to "absolute, outside `BASE_DIR`", a heuristic.
- (ii) Fail-closed restore and module-owned executors are preserved.
- (iii) SA442 replaced SA408's host-local lifecycle lease with a target-database advisory lock. The journal still shares the original host assumption; `restore-lock-local-host` is resolved, while `recovery-state-host-local` remains for the journal.

**Why it compounds:** Growth variable = completed purges × recovery points × execution locations (container, `railway run`, `quickscale dr` local container, a second operator). The journal and barrier still inherit the "one host" assumption; the lease no longer does (SA442).

**Detection signal:**
- `BackupConfigurationError` naming a lost journal after a redeploy;
- a purge and a restore on one database that do not exclude each other because the lock connection is missing or pooled;
- purge IDs present in the container journal but absent locally.

**Steelman:** The documented operating model is a single operator running DR from one checkout with persistent disk. In that reality the journal and backups share a durable filesystem, the lease is database-backed, and SA410 refuses the obviously ephemeral paths. That holds only while the model is enforced. Nothing enforces it under `DEBUG` for the journal, and the path rule accepts unmounted container paths.

**Correct shape:** Purge intent lives in one store that every execution location reaches, that survives redeploys, and whose identity is the target database, not a host path; the lifecycle exclusion already is a target-database advisory lock (SA442). Where the journal cannot be guaranteed, the command refuses regardless of `DEBUG`.

**Do-nothing cost:**
- The first Railway project with backups and a real purge risks a split history or a capture refusal after a redeploy.
- The journal remains the host-local safeguard; the lease no longer adds one.

**Options:**
1. **Database-scoped lease plus target-bound journal (M, preferred; the lease half is delivered by SA442).**
   - The lease is now a PostgreSQL advisory lock keyed by the database identity (SA442).
   - Store purge intent beside the backup artifacts, which every capture and restore already reads, or in a dedicated non-restored schema.
   - Removes the host assumption for both.
2. **Mount verification (S–M).** Require the declared directory to be a distinct mount (st_dev differs from `BASE_DIR`'s) and apply the refusal regardless of `DEBUG` whenever the target database is remote. This stays host-local, but it is honest about it.
3. **Accept the single-checkout operating model (S).** Refuse purge inside any container that detects `RAILWAY_*` env vars, and document the model. Revoke on the first real erasure or a second operator.

**Recommendation:** Resolved by SA444b. The lease half of option 1 was delivered by SA442 and the journal half by the database purge history; the mount-check option is no longer needed.
- **Size:** M.
- **Reversibility:** one-way door once real purges depend on the store.
- **Guard:** the database history is excluded from every dump, and a media sync refuses an unproven effects completion.
- **Acceptance check:** a purge writes its database history row, a restore re-applies it, a media sync refuses an unproven effects completion, and no file journal is read as authority.
- **First step:** none; the file journal is retired.

### Finding 3: Tenant M2M through tables are unscoped

**ID:** `tenant-m2m-through-unprotected` · **Status:** open, unchanged since the SA421 check slice. Anchors were re-verified.

**Rank rationale:** Medium (2) × Medium (2) = **4**, Steep.

**Horizon & trigger:** 6–18 months, at the migration release or a new tenant M2M. **Confidence:** High. **Context dependence:** wrong-for-now, in the generated application.

**Problem:** `crm.Contact_tags`, `crm.Deal_tags` and `blog.Post_tags` carry no organization column, FORCE-RLS policy or same-org constraint. The rows are detected but not protected.

**Evidence:**
- `_tenant_table_registry.py:33` `KNOWN_UNPROTECTED_TENANT_M2M` pins the 3 tables.
- `tenancy.py` derives the classification from the relation endpoints.
- W008 is a warning only.
- The tree has 3 ManyToManyFields, all tenant-to-tenant.
- Explicit through models are not covered by the derivation.

**Counter-evidence:**
- Shipped writers validate same-org.
- Endpoint RLS hides foreign rows on reads.
- The derived gate fails on a new M2M.
- No delta changed the schema.

**Why it compounds:** Each new tenant relation either joins the pinned exception or must be protected. The migration release will append migrations onto frozen history.

**Steelman, Correct shape, Options and Recommendation:** unchanged from the prior pass (git history `ce5933b7:docs/others/arch-audit.md`, Finding 6). The preferred option is still an explicit through model with organization scope or a database same-org trigger, coordinated with the label-rename migration release.
- **Size:** L.
- **Reversibility:** one-way door.
- **Guard:** an isolated cross-org insert fails at the database.
- **First step:** decide between the explicit model and the trigger, and extend the derivation to explicit through models.

## Change-cost probe

| Target | Stations | Verdict |
|---|---|---|
| Add behavior inside an existing kit slot (SA416 CSRF meta) | `_shell.py`, a kit partial and kit tests; 0 project edits | **Exonerated** (SA415 works) |
| Add a new shell placement (SA417 banner) | a kit tag, `base.html.j2`, a manual contract step, a hand edit in every project | Watchlist `shell-slot-set-open` |
| SA395: migrate an SPA-era project onto the kit | `spa_routes` refusal → `quickscale update` → possible SA411 resume refusal → 45 steps at 0.90 (33 manual, 105 instructions; +81 if older) → env rename step (SA434 refuses a leftover `QUICKSCALE_ENVIRONMENT` at startup) → theme/settings | High but one-time; no new finding; the retired-name refusal is delivered |
| Remove htmx (after SA415) | 30 non-test files, about 25 code, across 4 packages | Down from 25+ including frozen settings; middleware now kit-owned; remaining stations are in-repo |
| Rename distributions (N2) | 11 release sites plus roster plus pyproject files | **Finding 1 evidence** |

## Fix order and interactions

- Finding 1 must land before the N2 rename.
- Finding 2 is resolved by SA444b; the database purge history replaces the journal and no mount-check work remains.
- Finding 3 lands with the migration release; coordinate with `migration-release-unlisted-label-state`.
- All three are independent of each other.

## Sound load-bearing decisions

1. **The kit owns its shell slots** (SA415). Behavior inside `qs_shell_head` and `qs_shell_scripts` reaches projects through the lockstep pin with no edit, and SA416 proved it.
2. **Per-step contract identity** (SA412). A semantic digest is checked on ordinary commits, merge resolutions and the staged index; 37 reissues show the gate binding in practice.
3. **Fail-closed, versioned update resume** (SA411). The journal v2 has closed keys and output digests derived from `_update_tracking_paths` (no new hand list); `remove` refuses an open journal; the seal and guard are untouched.
4. **Structural redaction** (SA413). One filter on every production handler and an allowlisted, throttled report sink.
5. **Marker-derived tenancy with forced RLS** (22 models), and one refusal barrier, now rechecked inside the lease.

## Accepted commitments

- **`production-local-media-flag`**: the `QS_ALLOW_LOCAL_MEDIA` containment is intact. Revocation trigger (a first real upload or a second media-bearing project): **not evidenced in the repository; SA395 makes experto-ai-web the second project, so this is unverified**.

## Watchlist

New this pass:
- **`shell-slot-set-open`**: SA415 covers behavior inside the head, banner and scripts slots. A new placement needed a new tag and a manual step (SA417, `sa417-view-as-banner`). `FORM_RENDERER` (`base.py.j2:200`) and `DJANGO_VITE` (`:289`) are still literal in user settings, and the bootstrap has two emitters, `qs_head` and `qs_shell_head`, keyed on `seo` in both kit and user template. This fails the "compounding" gate because page slots are naturally few. Trigger: a second new-slot manual step, or a kit change to the form renderer or Vite config.
- **`prose-only-marker-sticky`**: the `prose_only` marker is excluded from the digest and never cleared, so later prose edits pass unreviewed. Also, 22 steps without a `content_check` treat any rewrite as prose. Trigger: a semantic change shipped under a `prose_only` step.
- **`redaction-policy-three-copies`**: the redaction patterns live in core Python, `reporting.py` and `qs-errors.js` with no parity test, and the LOGGING dict is copied across three settings templates. `extra=` fields are not redacted. Trigger: a pattern added in one copy only, or a log call passing PII via `extra`.
- **`package-proof-reads-core-pin-only`**: package-step proof reads the `quickscale-core` pin only (`adoption_checks.py:376`). Lockstep makes this equivalent today. Trigger: the kit and core version independently, or a project pins them differently.

Carried, with this pass's evaluations:
- **Contract and kit**
  - `adoption-ledger-per-commit`: **growth noted, trigger not fired.** Steps went 119 → 126 plus 37 reissues, and SA424 minted an informational step for a docstring-only change. No released intermediate step was reverted.
  - `ui-contract-not-kit-surface-bound`: **fired.** `sa388-ui-kit-lockstep-v2` now exists, still checked against `*KIT_APPS` and not the kit surface. It stays below the cut, since one consumer's check is ticket-sized.
  - `dynamic-outputs-escape-vintage-watch`, `kit-form-markup-two-sources`, `csp-module-templates-unguarded`, `package-step-pin-not-self-satisfying`: not fired.
- **Module and configuration**
  - `managed-output-set-hand-enumerated`: **improved**, 6 → 5 sites (SA411 moved one onto `_update_tracking_paths`); not fired.
  - `manifest-dsl-vocabulary-growth`: not fired. There are still 19 keys; `frontend_resources` is parsed with no consumer, which is a cleanup ticket.
  - `extension-mechanism-plurality`: not fired. SA410 added a `register_purge_authority_check()` registration copied into two `apps.py` files; SA444b retired it with the file journal.
  - `env-retirement-no-generic-refusal`: **resolved 2026-11-17** (SA434). Generated settings call the ENV rename-map refusal at load and name the `QS_*` replacement for a leftover `QUICKSCALE_*` or unprefixed `RUNTIME_*` name in the environment or `.env`; `DATABASE_URL` stays the platform-provided exception.
  - Not fired: `core-holds-module-vocabulary`, `migration-release-unlisted-label-state`, `modules-english-only`, `extension-setting-environment`, `test-settings-default-copies`, `public-page-contract-unenforced`, `social-theme-template-coupling`, `island-tri-contract-unlinked`, `island-consumer-path-hand-synced`, `never-public-prefix-table-drift`, `generator-autoescape-off`.
- **Gates and platform**
  - `release-gate-version-blind`: not fired (0.90.0 everywhere).
  - `trigger-inputs-legacy-name`: not fired.
  - `node-pin-duplication`: not fired (24.22.1).
  - `postgres-image-pin-duplication`: not fired (18.6).
  - `ci-provisioning-hand-pins`: not fired (12).
  - `cli-prompt-guard-hand-list`: not fired.
- **Recovery and authority**
  - `recovery-deletion-no-shared-exclusion`: **lease half resolved by SA442**; the history half moved to the database in SA444b.
  - `restore-lock-local-host`: **resolved by SA442**; the purge/restore/media-sync lease is now a target-database advisory lock, so the restore lock is no longer container-local.
  - `two-filesystem-lock-implementations`: 3 owners (the lease reuses the backup lock).
  - Not fired: `restore-outcome-not-durable`, `recovery-point-cross-store`, `session-advisory-lock-pooling`, `media-row-lifecycle-unowned`, `tenant-fk-equality-advisory`, `session-org-get-mutation`, `subscription-status-single-writer`, `tenant-removal-coverage`, `admin-tenant-authority`.

## Rejected candidates

- `ui-package-outside-vintage-watch` (tech-audit smell): kit behavior reaching projects through the lockstep pin without an adoption step is the intended runtime-facade model after SA415, not an unbound contract. The residual is `package-proof-reads-core-pin-only`.
- `sa413-redaction-incomplete`: the mechanism is structural; the copies are on the watchlist.
- `sa411-update-ownership-oracle`: 542 lines, but fail-closed, derived from the tracking paths, and versioned; its one inline exception (preserved module `pyproject.toml` pin) has a flat cost.
- `htmx-csrf-public-cache-403`: htmx POSTs from publicly cacheable pages get no token and fail with 403. This is a ticket; tech hand-off.
- `kit-names-orgs-app`: `_shell.py` names `quickscale_modules_orgs` and its partial path. That is vocabulary inversion in one tag, guarded by `apps.is_installed`; it is a coherence item.
- `process-ledger-roadmap-merges`: 17 of 17 resolved merges touch the roadmap. That is the deliberate cold-start coordination surface, and the pin restatement is gone.

## Questions that would change the ranking

- Resolved (SA444b): the journal volume question no longer affects the ranking; the database purge history replaced the file journal.
- Is the N2 distribution rename scheduled before the release toolchain changes? "Not before 1.0" demotes Finding 1 to 6–18 months.
- Does experto-ai-web store uploads (`production-local-media-flag`)?

## Red flags (out of scope — fix now)

None. The nearest item is htmx POSTs on public-cache pages; ticket-sized.

## Coherence hand-offs

- `frontend_resources` is still parsed and declared by 5 manifests with no consumer, and `project_contract.yml:377` still cites `spa_routes`.
- The database purge-history table is registered through one core registrar; the retired journal consumer registrar is removed from both `apps.py` files.
- The kit shell tag names the orgs app and its partial path; other cross-module shell needs should follow one registration pattern.
- The LOGGING dict is copied across the base, local and production settings templates.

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

### SA427 re-audit — 2026-11-17, 68d55acb (v12, clean tree)

- 2026-11-17 — `contract-step-identity-unbound`: **resolved, verified** (SA412). Fix-regression passed: semantic digest on commit, merge and staged paths; `step_identity_since` is one fixed boundary; 37 reissues. Residual minted: `prose-only-marker-sticky` (watchlist).
- 2026-11-17 — `kit-runtime-in-user-owned-files`: **resolved, verified** (SA415). Behavior inside the three kit slots ships with the pin (SA416 proved it with 0 project edits). Residual: `shell-slot-set-open` (watchlist; SA417 needed a new manual step for a new slot; `FORM_RENDERER`/`DJANGO_VITE` still literal).
- 2026-11-17 — `log-redaction-absent`: **resolved** (SA413). Redaction filter on every production handler; report allowlist, per-request cap, throttle; 45 module log sites census-clean. The prior document's "open" status is corrected. Residual: `redaction-policy-three-copies` (watchlist).
- 2026-11-17 — `package-roster-hand-enumerated`: **regressed / reopened, narrowed** (fix relocated). SA425 removed the mechanism for gates; 11 release-station sites across 9 stations still hand-list distributions, and SA425 minted 20 line-pinned kit Bandit suppressions (3 → 25). Rank 1.
- 2026-11-17 — `package-roster-hand-enumerated`: **partially advanced** (SA429). `scripts/workspace_packages.py` exports the coordinated-release list as shell or JSON from each roster entry's `release_order`; the publish workflow, published-release check, publish helper, publish script and installed-wheel provisioner read it, and a roster test rejects a literal list at a migrated station. `ci.yml`, `e2e.yml` and `install_global.sh` stay on the pending list for SA430, and the line-pinned kit suppressions wait for SA431, so the finding remains open.
- 2026-11-17 — `package-roster-hand-enumerated`: **advanced** (SA430). The hosted CI lanes and codecov list, the E2E wheelhouse and the global install build read the roster export; the roster guard's pending list is empty, leaving only the line-pinned kit suppressions (SA431) open.
- 2026-11-17 — `package-roster-hand-enumerated`: **resolved** (SA431). The `quickscale_ui` Bandit suppressions are keyed by file and Bandit test ID with a canonical file-scope fingerprint, the checker refuses a line-pinned kit entry, and a shifted kit line needs no re-pin. The release-station lists already read the roster export (SA429, SA430), so Finding 1 closes.
- 2026-11-17 — `process-ledgers-hand-synced`: **resolved, verified** (SA426). `RETAINED_CLOSED_TICKETS` deleted, count pins derived. Roadmap remains the shared coordination file (33/35 commits, 17/17 resolved merges) by design; rejected as a separate candidate.
- 2026-11-17 — `media-ownership-unmodeled`: **still-open** (SA410 partial; SA408 relocated). Silent store recreation removed; durability is now a path heuristic with no mount check, inert under DEBUG in the `quickscale dr` path; SA408's lease is a host-local file. Title retitled "Recovery authority lives on whichever host runs it". Rank 2.
- 2026-11-17 — `tenant-m2m-through-unprotected`: **still-open** (3 tables, detection only). Rank 3.
- 2026-11-17 — `production-local-media-flag`: **accepted, carried** (trigger unverified; SA395 approaching).
- 2026-11-17 — `orgs-kit-dependency`: resolved remains verified (SA422).
- 2026-11-17 — historical resolved IDs (`generated-contract-adoption-unverified`, `cli-headless-gap`, `apply-resume-unbound-intent`, `generated-file-ownership-unmodeled`, `generated-deploy-topology-unmodeled`, `backup-restore-incoherent`, `apply-state-dual-owner`, `module-upgrade-no-reconciler`, `vendored-module-edits-undetected`, `tenant-admin-default-org`): **remain resolved**; SA411 strengthened the update seam (journal v2, closed keys) without touching seal/guard.
- 2026-11-17 — watchlist: all 42 prior items carried with evaluations; `ui-contract-not-kit-surface-bound` trigger fired (stays below cut); `recovery-deletion-no-shared-exclusion` partially addressed (same-host) with the cross-host remainder folded into `media-ownership-unmodeled`; `managed-output-set-hand-enumerated` improved 6 → 5 sites. New: `shell-slot-set-open`, `prose-only-marker-sticky`, `redaction-policy-three-copies`, `package-proof-reads-core-pin-only`. Retired: none.
- 2026-11-17 — prior red flags: none; none now. Prior questions: no operator answers supplied; carried in revised form.
- 2026-11-17 — reconciliation counts: prior live **3 open + 4 resolved-pending-verification** → **4 resolved verified** (contract identity, kit wiring, log redaction, process ledgers), **1 regressed** (package roster, narrowed), **2 still-open**, **0 new findings**; 1 accepted carried; 42 watchlist carried + 4 new; 0 red flags. Ranked total: **3**.
- 2026-11-17 — `env-retirement-no-generic-refusal`: **resolved** (SA434). Generated settings call `require_no_retired_env_vars(BASE_DIR)` from the runtime settings facade; the ENV rename map rewrites `QUICKSCALE_*` to `QS_*` and a QuickScale-owned `_DATABASE_` name to `_DB_`, with an explicit entry only for the backups URL family, whose two old spellings merge into one current name, and the unprefixed runtime-role names derived by the same prefix and marker rules. A leftover name in the environment or the project `.env` fails settings load and names its replacement; `DATABASE_URL` stays exempt, and a retired module setting stays with its module's own check.
- 2026-11-17 — `media-ownership-unmodeled`: **partially advanced** (SA437, in-place restore). A database restore reads the target's registered database purge history before `pg_restore` and re-applies every recorded purge through its owning module's registered re-applier inside the same lifecycle lease; a purge with no database history, a pending intent, or an unreadable history still refuses. Media sync keeps its refusal, and the lease remains host-local (SA442) with backup-carried history (SA443) and the file-journal retirement (SA444) still open, so the finding remains open.
- 2026-11-18 — `media-ownership-unmodeled`: **partially advanced** (SA442, database advisory lock). The purge/restore/media-sync exclusion is now a PostgreSQL session advisory lock on the target database, acquired over the direct privileged connection; a purge on one host blocks a restore on another, two host spellings of one database take one lock, and a file lease from an earlier release still blocks during the transition. `restore-lock-local-host` is resolved by the same change. The file purge journal remains, so the finding stays open for SA444.
- 2026-11-18 — `media-ownership-unmodeled`: **partially advanced** (SA443a, capture-carried history). A capture reads the source database's registered purge history and stores every record with a non-secret source database identity in the artifact metadata; an unreadable history refuses the capture, and an artifact that records no capture-time state refuses reuse instead of being relabeled with resume-time values. The cross-database restore union (SA443b) and the file-journal retirement (SA444) remain open, so the finding remains open.
- 2026-11-18 — `media-ownership-unmodeled`: **partially advanced** (SA443b, cross-database restore union). A restore into a different database reads the target's, the artifact's and the source database's current purge history over a declared read-only source connection and re-applies the union; an unreachable, unreadable or unresolvable source history refuses before the target is replaced. The file-journal retirement (SA444a/b) remains open, so the finding remains open.
- 2026-11-18 — `media-ownership-unmodeled`: **resolved** (SA444b). The file journal, its location check and `QS_PURGE_AUTHORITY_DIRECTORY`/`QS_ALLOW_LOCAL_PURGE_AUTHORITY` are retired; the generated settings refuse either retired name at startup, and an existing journal imports once through `quickscale_orgs_import_journal_history --directory`. The database purge-history table is the sole authority for restore and media sync, including a recorded file-effects completion, and the private legacy reader serves only the import. Ranked total: **1 open**.
