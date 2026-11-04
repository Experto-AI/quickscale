# Architecture Audit — Open Findings

Audited: `9b337c332e0548509925ff3e37705691e1f09068` (v90) · 2026-11-03 · working tree clean at audit
start · prompt: deep-architectural-audit v11

Snapshot basis: HEAD `9b337c33` (v90); no uncommitted or untracked inputs were present or read. The
only post-snapshot change is this deliverable. `VERSION` and both package `_version.py` files are
`0.90.0`. The prior pass audited `1edc52934fa89f4b43e7b85325f4417cab7fc951` (2026-11-02); the delta
`1edc5293..9b337c33` is **28 commits (17 non-merge, 15 first-parent)**. A `git status --porcelain`
recheck at delivery shows only `docs/others/arch-audit.md`.

Cite a finding only by its slug ID; section numbers are not stable. Resolved findings and prior full
text are in git history (`git log -- docs/others/arch-audit.md`).

## Orientation summary

QuickScale is a **code generator plus runtime library and module workspace**: a Python 3.14/Django 6
CLI (`quickscale_cli`), Jinja templates in `quickscale_core`, twelve first-party Django modules
vendored into each project by git subtree, and a versioned `quickscale_core.runtime` facade behind a
minor-range lockstep pin. Generated projects use PostgreSQL 18, Poetry, Docker, Railway, and the
single `showcase_react` theme. Generator state is YAML under `.quickscale/`. Deployment realities:
**(A) the maintainer repo and release toolchain** and **(B) generated projects**; `bap-web` is the
live generated project (Railway; still on local production media with
`QUICKSCALE_ALLOW_LOCAL_MEDIA=1` and no documented real uploads). The configuration space is twelve
optional modules, one theme, SaaS/single-tenant orgs mode, local/S3 media, local/remote backups,
console/Resend notifications, and Railway as the supported production path (Compose is local
development). Data handled includes personal data (emails, IP/user agent), tenant business data,
Stripe identifiers, and private backup artifacts; `decisions.md` claims a "GDPR-capable"
organization purge. One maintainer authored essentially all changes (`git shortlog -sn HEAD` reports
one author); 3,916 non-merge commits landed in the last twelve months (the history includes
synthetic subtree-split replays, so per-file churn is inflated). Growth direction (roadmap): 0.90.0
ships the post-cutover fixes (SA334), the non-interactive CLI (SA335), and the first two slices of
contract-adoption verification (SA336 a/b); **SA336 (c) verified manual adoption and the tenant lane,
and SA336 (d) the acceptance probe, are still owed**. SA338/SA339 (owner-aware media deletion and DR
inventory reconciliation) are optional and gated on the first real upload or erasure. The property
portal is deferred. Stated-vs-actual gaps are the subject of the findings: the contract ledger's
target is zero while it is **72 steps and rising**; **70 of 72 steps still require the bulk adoption
flag**; the new `content_check` declaration has no reader; the generated tenant-isolation lane can
be recorded adopted while absent; media has no owner or deletion path.

**Declared architecture (from `docs/technical/decisions.md`, `migration_upgrade_path.md`,
`module_architecture.md`, `plan-apply-system.md`, `module_conventions.md`, and the generated
templates):**

- `quickscale.yml` is desired state; `.quickscale/state.yml` is the sole authoritative applied-state
  store; apply is declarative, incremental, idempotent, and serialized by an advisory lock.
- Every change to a generated-project contract is declared once in
  `data/project_contract.yml` with a new adoption-step id; `apply`, `update`, and `deploy railway`
  refuse until the project records the id. The step count target is **zero**
  (`migration_upgrade_path.md` § Count to watch).
- SA336 adds each step's ownership class: `managed` and `region` are written and recorded by
  `apply`/`update`; `manual` and `informational` still need `--confirm-contract-adoption`; a new
  `manual` step must declare a content/hash check.
- Module wiring reaches a project only through managed files and `quickscale_core.runtime`;
  module-declared `project_blocks` render into marker-paired regions in user-owned root files.
- Module configuration, throttle scopes, frontend resources, operations text, and project blocks are
  declared once in `module.yml`; the manifest is the module's one home.
- Modules distribute as split branches and immutable `splits/<module>-module/<version>` tags; update
  is one journaled module-set transaction that proves the branch carries the seal.
- Tenant isolation is structural: FORCE RLS on 22 tenant tables, a NOSUPERUSER/NOBYPASSRLS runtime
  role, an eager boot guard, and a generated two-organization isolation lane under the restricted role.
- Media is durable in production: production serving refuses container-local `FileSystemStorage`
  unless `QUICKSCALE_ALLOW_LOCAL_MEDIA=1`; backups capture the database and the media set.
- `quickscale_core.runtime` is the public module-facing facade; private modules do not import their
  own facade (split-facade gate). `gate_registry.json` is the only gate list; Make/CI/docs/publish are
  generated from it (25 gates).
- `plan`, `apply`, `update`, and `remove` expose one `--yes`/`--non-interactive` option and one
  exit-code contract (0 success, 1 cancelled/failed, 2 usage). `deploy railway` remains an
  operator-prompted command.
- The generated-project automation gate executes a fresh project's rendered CI test, migrate, and
  healthcheck commands in hosted CI and in the publish preflight (SA337).

**Quality scenarios.**

| # | Stimulus · conditions | Affected boundary | Required response | Measure / source | Competing quality |
|---|---|---|---|---|---|
| Q1 | SA336 changes an emitted template or public runtime module while a project is live | generator → existing project | the project reaches the new contract without a hand-edit, or a content-verified manual step | steps per release (target zero; **72 today; 70 non-mechanical**) and the tenant-lane check; source: `migration_upgrade_path.md` § Count to watch | template freedom vs upgradability |
| Q2 | `quickscale update` runs while a split branch has moved and the process dies between pulls | split branch → project git/state | project remains buildable and state matches content | recovery time and drift after crash; no declared target; source: update-journal design | update freshness vs reproducibility |
| Q3 | A project-owned tenant view or endpoint ships | generated CI → tenant data | the generated suite catches a missing org filter under the runtime role | isolation regressions caught by the two-organization lane; source: `decisions.md` § Multi-tenant SaaS Architecture | starter simplicity vs isolation proof |
| Q4 | An organization is purged, or a media-bearing tenant is restored from backup | media store → PostgreSQL, S3/local, backup | the purge removes the tenant's media; a restore does not resurrect it | orphan count and restore re-application; no SLO; source: `decisions.md` § Backup artifact and the media finding | deletion completeness vs retention |
| Q5 | A hard crash occurs after apply checkpoint 4, or a deploy runs with an outstanding contract step | apply/deploy → state, managed files | rerun converges; a missed step fails closed | state fields and step ids preserved; no declared target; source: state/ledger design | recovery speed vs state simplicity |
| Q6 | A package-only runtime fix ships (no project-owned file changes) | installed `quickscale-core` → generated state | the project records it without a hand edit, or the lockstep pin proves the version | informational step count and apply/update refusal; source: SA336 class design and `project_contract.yml` | adoption proof vs operator convenience |

**Boundary map (consequential edges on the selected paths).**

| Component / store | Edge kind | Owner of the invariant | Version / failure assumption |
|---|---|---|---|
| `project_contract.yml` → `contract_vintage.py` → `state.yml.adopted_contract_steps` | call / shared state | CLI contract vintage | a step is membership + class; `content_check` is not read |
| `content_check` declaration → loader/gate only | declaration | `_vintage_classes.py` | shape-only; no project content is consulted |
| `project_blocks` → module `module.yml` → marker regions in Makefile/CI/Compose | build / shared state | `project_blocks.py` + manifest | missing markers leave the file untouched and only warn |
| managed/region write → `applied_mechanical_step_classes` → `record_*_adoption` | call / shared state | `contract_vintage.py` | only 2 managed steps exist; no `region` step is declared |
| module `frontend_resources` → managed `quickscaleSeam.hooks.ts` → theme pages | build | manifest + emission mapping | generated hook; closed-world test |
| generated boot → `predeploy.sh` → `start.sh` → gunicorn | call / privilege | runtime settings facade + launchers | four fail-closed declarations, gated by `test_privileged_command_contract.py` |
| generated request → `ClientIdentityMiddleware` → RLS GUC → module views | call / trust boundary | orgs + runtime settings | RLS only under runtime role; the generated lane is the evidence |
| upload fields → storage backend (local/S3) → media inventory → snapshot | shared state / external effect | modules + `dr_engine` | no owner segment, no delete path |
| org purge → tenant rows + removal obligations → cache, provider IDs | shared state / external effect | `orgs` removal coordinator | media is not an obligation |
| `quickscale update` → journal → split pulls → one `state.yml` write | call / VCS | CLI + `module_update_journal` | journal pending blocks apply/deploy |
| `quickscale --yes` → `interaction.confirm/prompt_value` → command outcome | call | CLI interaction helper | four commands; deploy still calls Click directly |
| `gate_registry.json` → `gates.mk`, CI, docs, publish, hosted PostgreSQL | build | gate registry + projection | 25 gates; new `postgres_profile` projection |
| fresh generated project → rendered CI test/migrate/healthcheck → hosted/publish gate | build / execution | `check_generated_project_automation.py` | executes rendered commands; tenant lane is E2E territory |

**Critical-path walkthrough and lifecycle transition.**

*Contract adoption path.* `quickscale apply` loads `state.yml`, enforces the declared step ids with
`allow_mechanical_steps=True`, then regenerates managed wiring and the project-block regions; the
mechanical classes (managed/region) are recorded after the write. A confirmed run instead records
every declared id. The failure branch is the point: the region sync writes only marker regions that
already exist, and an existing file without a pair keeps its bytes (`project_blocks.py:631-682`);
`module_wiring_manager.py:379-390` warns. A confirmed apply/update/deploy then records the ids it did
not apply (`contract_vintage.py:322-358`, `:428-457`, `:483-500`). A kill after adoption but before the
next write leaves state ahead of the files. The tenant lane is a manual step; a bulk confirmation can
record `sa318`/`sa320c` with no lane.

*Lifecycle transition.* A 0.89.0 → 0.90.0 update stamps the version-bearing files, publishes the
split tags, updates the module set under the journal, regenerates managed wiring, and records the
mechanical steps; manual and informational steps stay behind until the flag. Code at N must read state
written by N−1: the desired-state schema stays `"1"`, `managed_regions` is optional and ignored by an
older CLI, and the adopted-step union preserves ids an older CLI does not declare. In-flight work:
generated requests during a rolling deploy see `predeploy.sh` migrate first; queued work is external
cron. Restore is the other branch: the version 2 snapshot captures media, the restore holds the
host-local lease, and the purge does not delete media objects, so a restore can resurrect them. No
claim of a safe two-version upgrade or a real media purge rests on a tested exercise; both are
residual risk.

**Measurements** (filter: `--since="12 months ago"`, no merges, commits touching ≤30 files,
excluding `vendor/`, `node_modules/`, `dist/`, `build/`, `generated/`, `htmlcov/`, `.venv/`, lockfiles,
`CHANGELOG`, caches; synthetic subtree-split replays inflate per-file counts). 3,916 non-merge
commits in twelve months. Delta since the prior audit: **28 commits (17 non-merge)**. Classification:
closeout (SA334.1/.2/.3/.4/.5, SA335, SA336 a/b, SA337 a/b, SA277 b, SA333), release/housekeeping
(0.90.0 bumps, roadmap, CHANGELOG, docs), and **no unlabeled-behavioral commit identified** — every
source behavior change carries an `SAnnn` subject; `docs: clean the v90 roadmap queue` and
`docs: add naming conventions` are documentation. The merge workflow is worktree merges into `v90`;
the delta is viewed first-parent for release shape. Key censuses: twelve modules;
`AUTHORITATIVE_MODULE_COUNT = 12`; **72 project adoption steps / 124 nested adoption sub-steps**
(68/120 at `1edc5293`); classes **55 manual, 15 informational, 2 managed, 0 region**; **0 steps
declare a `content_check`**; 25 registry gates with a deliberate `EXPECTED_GATE_COUNT` pin; 14 exact
secret-scan suppressions; 22 enrolled tenant models; four apps declare `removal_obligations` (orgs,
blog, billing, auth), while notifications anonymizes without an org obligation; four stored media
fields plus Markdownx editor uploads; the top churn files over twelve months are
`docs/technical/roadmap.md` (1,636), `pyproject.toml` (319), module `module.yml` files (302),
generated project `README.md` (294), `docs/technical/decisions.md` (255), generated tests (222/200),
`docs/others/arch-audit.md` (194), `docs/others/tech-audit.md` (186), and
`quickscale_cli/.../apply_command.py` (74). Delta co-change is dominated by docs/tests and
src/tests pairs; no hidden cross-module pair reached the ≥5-shared / ≥0.5-degree threshold.
Ownership is a single author; the load-bearing seams have no second reader.

**Correction to the prior count.** The prior report's 68 steps / 131 sub-steps and
`migration_upgrade_path.md`'s 72 steps / 135 sub-steps do not match the declaration. A direct count
of `project_contract.yml` at HEAD gives **72 top-level steps and 124 nested `adoption_steps`
entries** (`grep -c '^  - id:'` = 72; `grep -c '^      - "'` = 124). The four module-manifest
vintages add four more (128); reaching 135 requires seven entries from some other source. The step
trend (68 → 72) is unaffected; the docs should correct the nested count or name the counting method.

**Coverage and residual risk.** Read in full: the contract declaration and loader, the
class/derivation gate, `contract_vintage.py`, apply/update/deploy adoption paths,
`project_blocks.py` region inspection/sync, `project_state_hashes.py` region drift,
`_status_diagnostics.py` / `_status_display.py`, the CLI interaction helper and non-interactive
tests, the E2E and publish workflows, the gate registry/parity projections, and the media
storage/blog/listings/orgs/purge/backup anchors. Sampled: all twelve module surfaces, the theme,
release scripts, and the deploy prompt sites. Skipped: full test bodies, live Railway configuration,
actual media inventory, the `deploy railway` internals beyond its prompts, and the untested live
two-version update. Lens activation: `active: I, II, III, IV, V, VI, VII, VIII, IX, X, XI, XII, XIII,
XV, XVI, XVII, XVIII, XIX, XX, XXI · inert: XIV (no growing hot path with a structural volume
assumption beyond the media finding) · unassessed: none (runtime and out-of-repo facts are named
below) · archetypes: code generator, CLI, library, plugin host, and the generated service`. Findings
produced by I, II, IV, V, VII, XV, XVI, XVIII, XIX, XX, XXI. Out-of-repo and unverified: `bap-web`'s
actual media inventory, its Railway volume/backup settings, whether any automation other than the
E2E and release path depends on the CLI prompt order, whether any unattended job runs
`quickscale deploy railway`, and whether real uploads exist. Runtime confirmation is needed for: a
two-version update, an org purge with media, a cross-host restore, and the live project's actual
adopted-step state. The report's silence does not clear those.

## Enforcement census

| Invariant | Where enforced | Kind | Trend since prior pass |
|---|---|---|---|
| Module wiring only in managed files | `test_emission_closed_world.py` over `get_generator_emission_mapping` | gated, closed-world | stable |
| Generated-file change declares a new step id | `check_project_contract_vintage.py` over emitted templates and public runtime | gated, closed-world for a new id | **strengthened** (SA336a class derivation) |
| Project actually adopted a declared step | `state.yml.adopted_contract_steps` membership; operator `--confirm-contract-adoption` | convention | **partially strengthened, still open**: 72 steps; 70 non-mechanical; `content_check` unread |
| Step class matches the changed destination | `_vintage_classes.py` derives `managed`/`region`/`manual`/`informational` from the emission mapping | gated, closed-world for new steps | **new**; approximations are test-pinned |
| Manual step declares a content/hash check | `_step_class_violations` shape check | gated, shape-only | **new but inert**: no runtime reader and 0 declared checks |
| Managed-file drift | `project_state_hashes.py` resolves `quickscale_managed/*`, seam, CI env, operations page | structural | stable |
| Managed-region drift | `detect_managed_region_drift`; body hash record in `state.yml` | structural/gated | **strengthened** (SA336b); missing markers are diagnostic, not fatal |
| Tenant RLS on shipped tables | FORCE RLS migrations, boot guard, restricted-role integration gate | structural in modules | 22/22 enrolled |
| Generated-project tenant isolation evidence | generated two-organization lane under the restricted role | gated in fresh projects; convention in upgrades | **still weakened**: `sa318` is manual; the lane can be recorded absent |
| Tenant removal obligations | app-declared `removal_obligations`; coordinator | convention | 4 of 12 apps declare; media absent |
| Media ownership/deletion | new keys carry an `org/`/`user/` segment via storage's builder; no deletion path | convention (partial) | **partial, improved**: SA338(a) owner-aware keys; purge/inventory absent |
| Module version lockstep | manifest assertion + `version_tool.sh` | gated | stable |
| Embedded module content identity | tag at embed; sealed-tag tree verified at update | gated | stable |
| Module migrations frozen | migration-content identity in update/restore | gated | stable |
| Apply/update state single-writer | `StateManager` + update journal + advisory locks | structural | strengthened |
| Production migration/media durability | `predeploy.sh`; `/ready/`; local-media refusal | gated | closed (SA321) |
| DR recovery point | version 2 snapshot; captured media; restore lease | gated | closed (SA322); lease is host-local |
| Privileged-command contract | `test_privileged_command_contract.py` over four code stations + launchers | gated, closed-world | stable |
| Gate inventory | `gate_registry.json` SSOT; generated Make/CI/docs/publish; `EXPECTED_GATE_COUNT` | gated, derived | **strengthened** (SA337 hosted/publish projection) |
| Secret-scan suppressions | exact fingerprints, owner, expiry, unused-fail | gated, closed-world | stable (14) |
| Module settings declared once | module-conventions rules 3/12; manifest schema | gated | stable |
| CLI non-interactive contract | shared `--yes` option, `interaction` helper, exit codes, AST prompt guard | structural for the four commands; gated over a hand list | **new** (SA335); deploy still prompts |
| Generated-project automation execution | `check_generated_project_automation.py` in hosted CI and publish preflight | gated | **new** (SA337) |
| Module catalog/count | `AUTHORITATIVE_MODULE_COUNT` + consistency tests | gated, hand edit | stable (12) |

## Summary table

| Rank | ID | Title | Horizon | Conf. | Size | Rev. | Problem |
|---|---|---|---|---|---|---|---|
| 1 | `generated-contract-adoption-unverified` | Generated-project contracts are still adopted by flag, not by content | now | High | M | two-way | SA336 a/b made only 2 managed steps deterministic; 55 manual and 15 informational steps (70/72) are still bulk-confirmed, the new `content_check` is never read, and the tenant lane can be recorded absent. |
| 2 | `media-ownership-unmodeled` | Uploaded media has no owner or deletion path | 6–18 months | High | M | two-way | New upload keys carry an org/user segment (SA338 a), but row/tenant deletion still has no cleanup; org purge leaves files the backup then captures. |

## Machine-readable index

```yaml
schema: arch-audit/v11
audited: 9b337c332e0548509925ff3e37705691e1f09068
snapshot_basis: "9b337c33 (v90), clean worktree at audit start; no uncommitted or untracked inputs read; only post-snapshot change is this deliverable; prior audited 1edc5293"
items:
  - {id: generated-contract-adoption-unverified, status: open, rank: 1,
     title: "Generated-project contracts are still adopted by flag, not by content",
     lenses: [V, VII, XV, XIX, XX], horizon: now, confidence: High, size: M,
     reversibility: two-way door, depends_on: [], amplifies: [media-ownership-unmodeled],
     anchors: [quickscale_core/src/quickscale_core/data/project_contract.yml,
               quickscale_cli/src/quickscale_cli/commands/contract_vintage.py,
               quickscale_cli/src/quickscale_cli/commands/deployment_commands.py,
               quickscale_cli/src/quickscale_cli/commands/_context.py,
               quickscale_core/src/quickscale_core/generator/project_blocks.py,
               scripts/_vintage_classes.py,
               quickscale_modules/orgs/module.yml],
     first_seen: 2026-11-02, last_verified: 2026-11-03}
  - {id: media-ownership-unmodeled, status: open, rank: 2,
     title: "Uploaded media has no owner or deletion path",
     lenses: [I, IV, XVI, XVIII, XXI], horizon: 6-18 months, confidence: High, size: M,
     reversibility: two-way door, depends_on: [generated-contract-adoption-unverified], amplifies: [],
     anchors: [quickscale_modules/storage/src/quickscale_modules_storage/_helpers.py,
               quickscale_modules/blog/src/quickscale_modules_blog/models.py,
               quickscale_modules/listings/src/quickscale_modules_listings/models.py,
               quickscale_modules/orgs/src/quickscale_modules_orgs/apps.py,
               quickscale_core/src/quickscale_core/dr_engine/_media.py],
     first_seen: 2026-11-02, last_verified: 2026-11-03}
  - {id: production-local-media-flag, status: accepted,
     title: "bap-web production media is local and ephemeral",
     containment: "generated production serving refuses local media without the explicit flag; the roadmap records the operator decision",
     revocation_trigger: "first real upload, or a second project with media",
     first_seen: 2026-11-02, last_verified: 2026-11-03}
  - {id: core-holds-module-vocabulary, status: watchlist}
  - {id: manifest-dsl-vocabulary-growth, status: watchlist}
  - {id: session-advisory-lock-pooling, status: watchlist}
  - {id: modules-english-only, status: watchlist}
  - {id: two-filesystem-lock-implementations, status: watchlist}
  - {id: ci-provisioning-hand-pins, status: watchlist}
  - {id: trigger-inputs-legacy-name, status: watchlist}
  - {id: subscription-status-single-writer, status: watchlist}
  - {id: release-gate-version-blind, status: watchlist}
  - {id: node-pin-duplication, status: watchlist}
  - {id: tenant-removal-coverage, status: watchlist}
  - {id: admin-tenant-authority, status: watchlist}
  - {id: seam-unversioned, status: watchlist}
  - {id: generator-autoescape-off, status: watchlist}
  - {id: restore-lock-local-host, status: watchlist}
  - {id: cli-prompt-guard-hand-list, status: watchlist}
  - {id: postgres-image-pin-duplication, status: watchlist}
```

## Ranked findings

### Finding 1: Generated-project contracts are still adopted by flag, not by content

- **ID:** `generated-contract-adoption-unverified`
- **Rank rationale:** High × High, steep. It crosses the generator ↔ project upgrade boundary and the
  generated tenant-isolation evidence path; SA336 a/b are partial, the next release (SA336 c/d) is
  explicitly scheduled, and the step count went 58 → 61 → 68 → **72** (four new steps in the delta)
  against a declared target of zero. The trigger is already firing: 70 of 72 steps still use the
  bulk flag.
- **Horizon & trigger:** `now` — the next project upgrade or release that adds a manual/informational
  step; the first time an operator runs `--confirm-contract-adoption` without editing the named
  files; the first time `sa318`/`sa320c` is recorded while the tenant-isolation job is absent.
- **Confidence:** High — the declaration, class derivation, gate, adoption recorder, apply/update
  paths, region sync, status diagnostics, and the roadmap acceptance were read; the census was
  enumerated; no content verifier exists.
- **Context dependence:** `wrong-for-now` (dimension: number of live generated projects and whether a
  security/tenant manual step must reach one). Lives in deployment reality (B); the current live
  project is freshly generated, so the cost is maintainer/operator-side today and becomes urgent on
  the next in-place upgrade, a second project, or a tenant-lane fix that must not be skipped.
- **Problem:** The project contract is an ID-membership ledger with a bulk confirmation flag. SA336
  a/b make only the `managed` class deterministic; 55 `manual` and 15 `informational` steps (70 of
  72) are still recorded without checking the project's content, the new `content_check` field is
  parsed but never evaluated, and the tenant-isolation lane remains a manual step that the bulk flag
  can record absent.
- **Evidence:**
  - `quickscale_core/src/quickscale_core/data/project_contract.yml:52` declares
    `step_classes_since: "0.90.0"`; the declaration has **72 steps / 124 nested adoption entries**
    (`:54` onward). Class census: **55 `manual` (including `sa318-generated-tenant-isolation-lane`
    at `:504-509` and `sa320c-project-blocks` at `:529-540`), 15 `informational`, 2 `managed`
    (`sa276-managed-seam-types` at `:358-363`, `sa276-seam-manifest-rendering` at `:372-377`), 0
    `region`**. `grep -n "content_check"` matches only the header comment (`:39-40`); **no step
    declares a check**.
  - The gate checks shape, not adoption: `scripts/_vintage_classes.py:305-377` validates that a new
    `manual` step declares a well-formed `content_check` (`:357-367`) and that the class matches the
    changed destination (`:369-377`), but it never opens the target file. The positive fixture
    `scripts/test_check_project_contract_vintage.py:1648-1670` passes a declaration with a check and
    no project content; the loader parses the check at
    `quickscale_core/src/quickscale_core/manifest/loader_sections.py:599-650` and
    `manifest/schema.py:175-189`. No CLI, status, or state code reads `step.content_check`
    (`grep -rn content_check quickscale_cli quickscale_core/src` finds only the loader/schema).
  - The bulk recorder is unchanged: `quickscale_cli/src/quickscale_cli/commands/contract_vintage.py:322-358`
    `apply_contract_adoption` selects **every** declared project step id when `step_classes is None`
    (`:340-350`) and unions them into `adopted_contract_steps` (`:356-358`); `:428-457`
    `record_contract_adoption` saves that state with no file/content check. `:483-500`
    `record_confirmed_adoption` is the deploy path and does the same. `deployment_commands.py:113-133`
    passes `acknowledged=acknowledge_contract_vintage or confirm_contract_adoption` and records after
    the uncommitted-changes check; it never regenerates or verifies.
  - The deterministic path is narrow: `contract_vintage.py:192-196` filters blocking steps only for
    `applied_mechanical_classes`; `applied_mechanical_step_classes` (`:278-300`) returns
    `MECHANICAL_CONTRACT_STEP_CLASSES` when every region file is present or absent, and only
    `{"managed"}` when a region pair is missing/malformed. With **no `region` step declared and only
    2 `managed` steps**, 70/72 declarations never take this path.
  - Missing markers are a warning, not a failure: `project_blocks.py:631-682`
    `sync_project_block_regions` returns `missing_markers` and skips the file;
    `module_wiring_manager.py:379-390` prints a yellow warning. A confirmed adoption then records
    every id, including a region step the sync did not write (`_context.py:599-634`,
    `:661-690`).
  - The tenant lane remains self-asserted: `sa318` (`project_contract.yml:504-511`) is `manual`; its
    adoption text requires `tests/test_tenant_isolation.py` and the CI tenant-isolation job
    (`:509-510`). A project can run `quickscale deploy railway --confirm-contract-adoption` (or
    `apply`/`update` with the flag) and record `sa318`/`sa320c` with no lane. The new region drift
    diagnostic (`quickscale_core/src/quickscale_core/project_state_hashes.py:147-260`,
    `_status_diagnostics.py:157-180`) reports the missing marker pair, but it is advisory; it does
    not block adoption.
  - The team's own acceptance states the gap: `docs/technical/roadmap.md:162-170` says SA336(c) must
    make every manual step carry a verifiable content/hash check, make `record_contract_adoption`
    refuse an unchanged target, and stop `--confirm-contract-adoption` bulk-adopting unchecked steps;
    `migration_upgrade_path.md:52-57` says SA336(c)-(d) still owe the verified manual adoption and
    the acceptance probe.
  - Census trend: 58 steps (2026-10-23) → 61 (2026-10-29) → 68 (2026-11-02 audit) → **72** at HEAD;
    four new steps in the delta (`sa333-react-theme-advisories`, `sa334a-request-only-shell-routes`,
    `sa334-5-generated-email-fallback`, `sa334b-read-only-admin-union`). Two of the four are
    `informational` package-only fixes that still block apply/update until confirmed.
- **Counter-evidence:** searched for a runtime reader of `content_check` (none); searched
  `record_contract_adoption`, `record_confirmed_adoption`, `enforce_contract_vintage`, and
  `deployment_commands` for a content/hash comparison (none); read `_vintage_classes.py` and its
  fixtures (shape and class only); read `sync_project_block_regions` and `module_wiring_manager`
  (missing markers warn and skip); read `detect_managed_region_drift` and the status display (drift is
  reported but does not block). The partial fixes are real: `apply`/`update` do regenerate managed
  wiring, record managed/region hashes, and record the 2 managed steps without the flag; the official
  gate fails a new manual step with no check; `status` reports region drift. The RLS boot guard still
  fails closed even if the lane is absent, so the sharp edge is the *isolation evidence*, not runtime
  isolation. The roadmap records the remaining work, which is why this is still `open`, not `accepted`.
- **Why it compounds:** growth variable = **manual/informational steps × live projects**. Every new
  emitted contract change mints a step; 70 of 72 still require the same bulk flag; every new project
  repeats the operator confirmation; a security/tenant manual step can be confirmed without its file
  changing; the new `content_check` station adds a second place to keep honest without a consumer.
  Built on top: the contract-vintage gate, the `project_blocks` region sync, the SA318 tenant lane,
  the SA338 media migration (which must not ship as another self-asserted step), and the SA277
  two-stage upgrade path.
- **Detection signal:** step count per release (72; target zero); `quickscale status` shows "x/72
  satisfied" followed by `--confirm-contract-adoption` with no file edits; a project whose `ci.yml`
  has no tenant-isolation job while state records `sa318`/`sa320c`; a manual step recorded while its
  named target is unchanged; the absence of any test that `content_check` refuses an unchanged
  target.
- **Steelman:** user-owned generated files are the customization point; auto-rewriting them would
  destroy user edits; a manual step plus an explicit operator confirmation is the safe boundary. SA336
  a/b correctly make the managed class deterministic, add the region machinery, and require a check
  for new manual steps. The tenant lane is CI evidence, not the RLS itself; the boot guard fails
  closed.
  This holds while one fresh project is regenerated per release and the operator performs each step.
  A second long-lived project, or a security/tenant fix that must reach an existing project without
  regeneration, revokes it.
- **Correct shape:** a project's recorded contract is a **claim about its files and installed
  version**, verified at the point of adoption. Mechanical steps are recorded only after the write
  that covers them; manual steps carry and evaluate a target check (contains/hash) and cannot be
  recorded unchanged; informational/package-only steps are recorded from the lockstep pin or not
  minted at all; the tenant-isolation lane is applied mechanically or its absence fails the contract.
  A bulk acknowledgement may proceed for one invocation but must not advance the recorded ledger.
- **Do-nothing cost:** every release adds steps; every project's operator hand-adopts 70/72; a
  self-asserted adoption can skip the tenant lane or a security fix; the content check is dead
  metadata; the next project doubles the operator cost; the ledger is already 72 steps against a
  zero target and grew by four in one day.
- **Options:**
  1. **Verified per-step adoption plus auto-recorded informational steps (SA336c).** Add a content
     check to every manual step, evaluate it in `record_contract_adoption` (and the deploy path),
     refuse an unchanged/missing target, and record informational steps from the installed
     `quickscale-core` lockstep pin instead of the flag. M, two-way, incremental per class; removes
     the mechanism for manual and informational steps. Spends operator convenience for a hard
     guarantee.
  2. **Narrow the ledger.** Only runtime-affecting emitted files mint steps; test/docs/CI-pin/lockfile
     changes are not steps (or are auto-recorded); reclassify/retire superseded manual steps and add
     checks to the rest. S/M, two-way; cuts the count and the operator tax but does not verify the
     remaining manual steps by itself. Spends the gate's broad safety net.
  3. **Accept and document the ledger.** Keep the bulk flag with a step cap, a status region-drift
     warning, and a pre-update checklist. S, two-way; does not remove the mechanism and leaves the
     tenant lane self-asserted. Spends the guarantee.
- **Recommendation:** option 1, with option 2's informational auto-record. **Size:** M (the class
  split and gate exist; the check evaluator and 55 declaration updates are the work).
  **Reversibility:** two-way door (new checks and adoption semantics; recorded state remains).
  **Guard:** the vintage gate fails a new manual step without a well-formed content check (already);
  add a CLI test that `--confirm-contract-adoption` refuses an unchanged target and that an adopted
  `sa318` without the tenant-isolation job is rejected; `status` reports region drift. **Acceptance
  check:** a one-line runtime change (SA334.1's shell route is the probe) reaches an existing project
  through apply/update with no manual edit, or a manual step fails when the file is unchanged; an
  adopted `sa318` without the lane is rejected. Source-checkable; a live two-version update remains
  an isolated experiment. **First step:** add the content checks to `sa318`/`sa320c` and evaluate
  `content_check` in `record_contract_adoption` before the state write.

### Finding 2: Uploaded media has no owner or deletion path

- **ID:** `media-ownership-unmodeled`
- **Rank rationale:** Medium × Medium, steep. It crosses the tenant/org deletion boundary and the
  recovery point: four stored media fields, a purge that deletes rows only, and a backup that captures
  orphans. The live project has no documented real uploads, but the modules ship the path; the
  roadmap schedules SA338/SA339 only when an upload or erasure starts.
- **Horizon & trigger:** `6–18 months` — the first real upload in `bap-web` or a project using
  blog/listings media, the first org purge or erasure on a project with uploads, or the roadmap's
  "stays in force until the first real upload" (`roadmap.md:127-128`).
- **Confidence:** High on the mechanism (fields, paths, purge, obligations, backup read); Medium on
  live impact because no live upload inventory is documented.
- **Post-snapshot progress (2026-11-04):** SA338 (a) landed owner-aware new keys
  (`org/<uuid>/` or `user/<id>/`) for `BlogMediaAsset.file`, `Post.featured_image`,
  `AuthorProfile.avatar`, `Listing.featured_image`, and Markdownx uploads, with new blog/listings
  migrations and a closed-world `FileField` conformance gate; old keys remain readable. The
  finding stays open for SA338 (b) (purge `DELETE_FILE` obligation) and SA339 (inventory,
  durable purge record, restore re-application). The evidence below describes the snapshot at
  `9b337c33`.
- **Context dependence:** `wrong-for-now` (dimensions: real upload volume and an erasure/retention
  obligation). Lives in deployment reality (B); a recorded erasure obligation or real uploads would
  make it urgent.
- **Problem:** Media objects are stored under module/year keys with no organization/user segment, and
  row/tenant deletion has no generic file cleanup; org purge deletes the database rows but leaves the
  media, and the backup then captures those orphans.
- **Evidence:**
  - `quickscale_modules/storage/src/quickscale_modules_storage/_helpers.py:277-299`
    `build_upload_path` takes no organization/user and returns
    `f"{module_segment}/{kind_segment}/{timestamp:%Y/%m}/{name}{extension}"`.
    `_backends.py`'s `UniqueKeyS3Storage` adds only a random stem token; it encodes collision
    resistance, not ownership.
  - `quickscale_modules/blog/src/quickscale_modules_blog/models.py:153-173` routes
    `BlogMediaAsset.file` through `build_upload_path("blog", ...)`;
    `:283-291` makes the row a `TenantModel` with `organization` and `uploaded_by`, but the key
    carries neither. `Post.featured_image` is a fixed `upload_to="blog/images/"` (`:344-349`);
    `AuthorProfile.avatar` is `blog/avatars/` (`:263-268`). `listings/models.py:43-48` uses
    `upload_to="listings/images/"`; `AbstractListing` is tenant-owned.
  - Deletion: `blog/apps.py:34-47` declares only `BLOG_PERSONAL_DATA` with `purge_action=SKIP`; the
    docstring says "The person's posts and uploaded media belong to the organization and stay
    attributed to the disabled account." `Post.featured_image` and `BlogMediaAsset.file` are explicit
    personal-data exclusions ("Organization-owned ... retained as-is", `apps.py:136-147`). The avatar
    is the one deletion path (`apps.py:103-109`, `_anonymization.py:47-55,67`).
  - `orgs/apps.py:73-116` declares four obligations (`OWNED_TENANT_ROWS` DELETE,
    `OWNED_PERSONAL_DATA` DELETE/ANONYMIZE, `CACHE_STATE` INVALIDATE, `PURGE_TOMBSTONE` RECORD);
    `_removal_types.py:21-30` has no file-delete action. The purge deletes rows only
    (`_purge_support.py:182-203`); no `storage.delete`, no media enumeration.
  - The backup captures everything: `_sidecar.py:118-132` walks every file under `MEDIA_ROOT`;
    `_media.py:67-95` copies every inventoried object. `storage/_helpers.py:218-250` lists every S3
    object under the prefix, with no database join. Orphaned objects are therefore in the recovery
    point.
  - The docs claim a "GDPR-capable" teardown (`decisions.md:727`) but name no media cleanup; the
    roadmap's SA338/SA339 (`roadmap.md:122-145,178-188`) are optional and gated on the first
    upload/erasure.
  - Census: four stored fields (`BlogMediaAsset.file`, `Post.featured_image`, `AuthorProfile.avatar`,
    `Listing.featured_image`) plus Markdownx editor uploads under `markdownx/`; only the avatar has a
    row/owner deletion path. The one other `storage.delete` is the blog thumbnail overwrite before
    regeneration (`models.py:464-466`), not row/tenant cleanup. No `post_delete` file cleanup, no
    media purge obligation, and no S3 lifecycle policy exists.
- **Counter-evidence:** `UniqueKeyS3Storage` prevents same-key overwrite (SA311), and the avatar is
  deleted on account anonymization; the blog thumbnail overwrite also deletes a stale thumbnail
  (`models.py:464-466`). `BlogMediaAsset` is a tenant row, so ownership exists at the row level even
  though the key and deletion path do not. The backup media capture is a recovery strength. Searched
  for a cleanup job, `post_delete`, S3 lifecycle, and a media obligation; found none. The claim is
  narrowed accordingly: account removal retains organization media by design; it is not an accidental
  omission for the avatar.
- **Why it compounds:** growth variable = **upload fields × tenants/rows**. Each new media field
  inherits the unowned key and the no-delete path; each org purge leaves more objects; the backup and
  restore carry the orphans; local/S3 cost tracks total lifetime, not active data; an erasure request
  would miss them. Built on: blog media, listings images, storage backends, the org purge, and the
  version 2 backup capture.
- **Detection signal:** `list_s3_compatible_media_inventory` returns keys with no DB row; object count
  stays flat after an org purge; a purge report deletes rows while the bucket retains objects; a
  restore re-materializes deleted media; a subject/tenant erasure request.
- **Steelman:** media is organization data, retained after account anonymization by design; the org
  purge is a rare operator action; the bucket is private and the cost is small; the backup captures
  media; no real uploads exist yet. This holds while media volume is small, no erasure obligation is
  recorded, and the live project keeps local media with no uploads. The first real upload, a tenant
  erasure, or a second media-bearing project revokes it.
- **Correct shape:** every stored media object has an owner (org/user) and a storage key that carries
  or maps to it; row/tenant deletion has one cleanup path; the purge discharges it; the backup/restore
  either excludes deleted media or re-applies the deletion. Media is an entity with a lifecycle, not a
  filename.
- **Do-nothing cost:** orphaned objects accumulate; a tenant purge or erasure is incomplete; the
  backup/restore resurrects deleted media; storage cost tracks lifetime; a future media field adds
  another uninstrumented path.
- **Options:**
  1. **Media-asset owner/key model plus a purge obligation (SA338).** Add a media-asset record (or
     extend `BlogMediaAsset`) with org/user and storage key; the key builder takes the owner; a
     `post_delete`/purge obligation deletes the object; an inventory reconciles orphans. M, two-way
     (new migration; backfill; old keys remain until reconciled). Spends a schema migration and a
     purge hook.
  2. **Tenant-prefixed storage backend plus a cleanup job.** Wrap the backend to prefix keys with the
     org; a periodic inventory job deletes unreferenced keys; the purge calls it. M, two-way; less
     model change; eventual cleanup. Spends immediate deletion.
  3. **Accept and document** media retention. Containment: a documented retention policy, a purge
     checklist, an S3 lifecycle rule; revocation: first real upload or erasure. S, two-way; does not
     remove orphans.
- **Recommendation:** option 1; `BlogMediaAsset` is the seed. Extend the key builder with the org
  segment and add a purge `DELETE_FILE` action for the three org-owned fields, plus a one-time
  inventory/backfill. **Size:** M. **Reversibility:** two-way door (new writes become owned; old keys
  remain until reconciled). **Guard:** a conformance test that every `FileField` uses the owner-aware
  path and every tenant model with media declares a purge obligation; a purge test asserts the object
  is gone. **Acceptance check:** an org purge leaves no object under its prefix; a backup/restore plus
  purge re-deletes; an inventory shows no orphan for a purged org. Source-checkable; a live S3 drill
  is an isolated experiment. **First step:** add the owner segment to `build_upload_path` and the
  media purge obligation for `BlogMediaAsset`/`Post.featured_image`/`Listing.featured_image`.

## Change-cost probe

**Probe A — SA334.1's request-only React shell route (landed in the delta; the SA336(d) acceptance
probe).** Stations: `quickscale_core/runtime/urls.py` (public runtime), `project_contract.yml` (new
step `sa334a-request-only-shell-routes`, `informational`), the existing project's adoption, docs, and
tests. The change is a one-line non-capturing group plus an audit; the contract gate forced a new
step, and the step is `informational`, so an existing project still needs
`--confirm-contract-adoption` even though the fix is inside the package. Verdict: **finding evidence
for `generated-contract-adoption-unverified`** — a package-only fix minted another bulk-confirmed step
instead of reaching the project deterministically.

**Probe B — SA334.5's generated error-mail fallback (landed in the delta).** Stations:
`settings/production.py.j2` (user-owned), `project_contract.yml` (new step
`sa334-5-generated-email-fallback`, `manual`), docs, tests, and the project's hand edit. The step
declares no content check, and a project can record it without the file changing. Verdict:
**finding evidence** — a user-owned settings change still requires a hand-adopted, unverified step.

**Probe C — add a module-declared environment variable (control).** Stations: `module.yml` only;
apply regenerates the managed `.env.example` include and the CI environment from the manifest. One
station; the env-example conformance test holds it. Verdict: **exonerated** — the manifest-driven
rendering works; this is the ownership model the contract finding should extend to informational
steps.

**Probe D — the SA337 hosted PostgreSQL projection (control).** Stations: `gate_registry.json`
(`postgres_profile`), `_sync_ci_gate_postgres.py`, `sync_ci_gate_jobs.py`, `provision_ci_postgres.sh`,
the generated CI/publish workflows, and the gate-parity tests. The registry is the SSOT; the
projection and the hosted job are parity-tested; the helper consumes the same profile. Verdict:
**exonerated** — the new gate binding is derived, not a hand-synced station (the `postgres:18.6`
literal duplication is carried on the watchlist).

## Fix order and interactions

- **`generated-contract-adoption-unverified` first (M).** It is the gate for every other generated
  project change: SA336(c) adds the verified manual checks and the tenant lane, and SA336(d) proves
  the one-line runtime change. It does not depend on the media work.
- **`media-ownership-unmodeled` after the contract fix (M).** The SA338 migration and purge obligation
  must ship as a deterministic or verified step, not another self-asserted one. The contract finding
  **amplifies** its cost: every existing project would otherwise hand-adopt another unverified step.
- The accepted `production-local-media-flag` is independent of the media-ownership fix: it covers
  durability, not deletion. The first real upload fires its revocation trigger and raises the media
  finding.
- The contract and media fixes both touch the tenant boundary and the backup; coordinate the purge
  obligation with the DR media capture so a restore does not resurrect deleted objects.
- The resolved `cli-headless-gap` is a prerequisite that already landed; its new watchlist items
  (`cli-prompt-guard-hand-list`, `postgres-image-pin-duplication`) are independent.

## Sound load-bearing decisions

1. **Closed-world emission mapping and vintage gate.** `get_generator_emission_mapping` derives the
   watched template set, and `check_project_contract_vintage.py` fails a missing step. SA336a extends
   this with class derivation; the gate is right; this finding is about what adoption *means*, not
   about removing the gate. Keep the derivation and the closed-world property.
2. **Tag-pinned module embed and the journaled update transaction.** Embed resolves an immutable
   `splits/<module>-module/<version>` tag; update proves the branch tree equals the seal before the
   first pull, records the module set in `.quickscale/update-journal.yml`, writes state once, and
   resumes after a hard interruption. Keep the tag identity and the one-set transaction.
3. **RLS is structural in the shipped modules.** 22/22 tenant models carry FORCE RLS, the
   `TenantManager` pair, and composite tenant-equality FKs; the runtime-role boot guard fails closed;
   the repository integration gate runs under `NOSUPERUSER NOBYPASSRLS`. The generated
   two-organization lane is the evidence; the finding is its adoption, not the RLS.
4. **The manifest is the module's one home.** Settings, throttle scopes, frontend resources, project
   blocks, and operations text are declared once and rendered from the manifest; module-conventions
   rules 3/12/30/32/37 and the closed-world test hold it. Do not reintroduce module branches in core.
5. **State, recovery, and CLI outcome writes are atomic and fail hard.** `StateManager`,
   `LedgerManager`, the update journal, and the lock release checks are sound; SA336b adds the
   managed-region body hash to the same state capture; the version 2 backup snapshot, captured media,
   and restore lease are the recovery contract. The SA335 shared `--yes`/exit-code contract and the
   AST prompt guard are the right shape for the four automated commands. Keep the fail-closed
   direction when the contract and media fixes migrate state.

## Accepted commitments

- **`production-local-media-flag`** — `bap-web` production stores media on local disk
  (`QUICKSCALE_ALLOW_LOCAL_MEDIA=1`; ephemeral across redeploys; no documented real uploads). The team
  recorded the operator decision in `roadmap.md:127-128` ("stays in force until the first real
  upload"). Containment: the
  generated production serving guard refuses local media without the explicit flag; the storage module
  can be configured with S3. Revocation trigger: the first real upload, or a second project with
  media. This pass: **not fired** (no real uploads documented). This does not cover
  `media-ownership-unmodeled`, which is about deletion/orphans, not durability.

## Watchlist

**Carried from the prior pass — all re-evaluated at `9b337c33`.**

| ID | Concern | Trigger | This pass |
|---|---|---|---|
| `core-holds-module-vocabulary` | Core/CLI name module-specific vocabulary | 13th module, or a new module-named apply step | not fired: 12 modules; `AUTHORITATIVE_MODULE_COUNT = 12`; four module-named steps remain. |
| `manifest-dsl-vocabulary-growth` | DSL gains a keyword per module need | a keyword added for one module | not fired: `project_blocks` and `frontend_resources` remain generic; no new module-manifest keyword in the delta. |
| `session-advisory-lock-pooling` | Billing mutex is a session advisory lock | pooled `DATABASE_URL` | not fired: still `pg_advisory_lock`; no pooler in generated settings. |
| `modules-english-only` | Module pages are English-only | SA153/154 needs a Spanish module page | not fired: no `gettext`/`trans` in module source; SA153 deferred. |
| `two-filesystem-lock-implementations` | `advisory_lock.py` and `dr_engine/_lock.py` | a third implementation | not fired: exactly two; billing's lock is DB-level. |
| `ci-provisioning-hand-pins` | Hand-pinned CI residue | 13th module | not fired: 12 modules; `provision_ci_postgres.sh:95` hard-asserts `== 12`. |
| `trigger-inputs-legacy-name` | Legacy name of the E2E allowlist | a gate skipped on it | not fired: feeds only the E2E allowlist; schema-validated; no skip path. |
| `subscription-status-single-writer` | One module writes subscription status | second provider or an outside writer | not fired: Stripe-only; writes remain in billing. |
| `release-gate-version-blind` | `version_tool.sh check` omits the two `_version.py`; TestPyPI is `continue-on-error` | the next release where `_version.py` and `VERSION` diverge, or a TestPyPI-only failure | not fired: `VERSION` and both `_version.py` are `0.90.0`; `publish.yml` still has `continue-on-error` at `:244`/`:357`. |
| `node-pin-duplication` | Node/pnpm literals in six generated files | the next bump edits fewer than all six | not fired: the six stations still agree on Node 24.22.1 / pnpm 11.18.0. |
| `tenant-removal-coverage` | Purge/removal does not cover every store | first erasure/export request or a compliance commitment | not fired: four apps declare; notifications anonymizes without an org obligation; billing covers webhook payloads; no erasure request. The media portion is Finding 2; the remainder stays here. |
| `admin-tenant-authority` | `TenantModelAdmin` takes a request-supplied org selector; staff can edit memberships | any non-superuser staff account | not fired: docs still require superusers; no such account. The tenant-admin default-org fix landed; the authority premise is unchanged. |
| `seam-unversioned` | `window.__QUICKSCALE__` has no version; the validator is user-owned | first frontend/core skew failure | not fired: no version key; no skew incident recorded. |
| `generator-autoescape-off` | The generator's Jinja `Environment` disables autoescape for every template, including HTML | a generated template renders an unvalidated user or module field into HTML | not fired: no live injection sink; project-name/package values are validated; module fields are first-party. |
| `restore-lock-local-host` | `_restore_advisory_lock` is a host-local file lock | a second app instance, a multi-host restore, or a documented cross-host recovery path | not fired: the live deployment is a single Railway instance; the documented restore runs in the app container. |

**New this pass.**

| ID | Concern | Why it does not qualify yet | Trigger |
|---|---|---|---|
| `cli-prompt-guard-hand-list` | `test_cli_non_interactive.py:41-56` checks a hand list of 15 prompt-owning modules; `module_config.py` (`:73-97`) and `_deploy_steps.py` (`:27-154`) still call Click prompts directly | `module_config.py` takes the non-interactive branch correctly, and `deploy` is an operator command with no automation consumer; the current code is not defective | a new prompt in an unlisted module, or a new command module added without the list |
| `postgres-image-pin-duplication` | `postgres:18.6` is hand-pinned in `provision_ci_postgres.sh:496-499`, `_sync_ci_gate_postgres.py:22,36`, and the generated workflows; the parity test pins the workflow service but not the helper | all stations agree at 18.6; the gate-parity test holds the generated service | the next PostgreSQL bump edits fewer than all stations, or a hosted gate runs a different image than the helper provisions |

## Rejected candidates

- **`privileged-command-contract-ssot`** — killed: `test_privileged_command_contract.py` is a
  closed-world gate over the four code stations and the launchers; the independent declarations are a
  deliberate fail-closed contract, not silent drift.
- **`gate-registry-hand-enumerated`** — killed: `gate_registry.json` is the SSOT, `EXPECTED_GATE_COUNT
  = 25` is a deliberate hand pin, and Make/CI/docs/publish are generated and parity-tested.
- **`secret-scan-suppressions-growth`** — killed: exact finding fingerprints, owner, rationale, expiry,
  and unused-entry failure; not a path or rule allowlist.
- **`org-authorization-scattered`** — killed: `user_has_org_role`, `require_org_role`, `HasOrgRole`,
  `role_outranks_actor`, and the last-owner model/receiver are the shared seam; the coherence audit
  found the module surfaces consistent. The remaining per-view owner decisions are policy, not missing
  enforcement.
- **`managed-regions-not-hash-tracked`** — **no longer a candidate** (SA336b added the region hash):
  `record_managed_region_hashes` records the marker-delimited body and `status` reports drift. The
  adoption-verification gap that survives is Finding 1, not a region-hash gap.
- **`module-update-transaction-god`** — killed: a coherent journaled transaction with private
  guard/io/journal/seal helpers and tests; the prior `module-upgrade-no-reconciler` is resolved.
- **`tenant-admin-default-org`** — fixed 2026-11-02: a platform operator with no resolved organization
  defaults to the System organization (or the sole non-personal organization) and sees an
  "organization not selected" notice; non-operators stay fail-closed.
- **`notifications-webhook-unmatched`, `email-fallback-domain`** — resolved: bounded defects, not
  boundary changes. The React shell and read-only admin siblings are resolved too.
- **`media-local-production`** — accepted commitment, not a finding: the team recorded the ephemeral
  local-media exception and its revocation trigger.
- **`contract-step-gate-overbroad` / `tenant-isolation-lane-skip`** — manifestations of
  `generated-contract-adoption-unverified`, not separate roots. `managed-regions-not-hash-tracked` was
  folded here and is now fixed; the tenant-lane skip remains the sharp edge of Finding 1.
- **`cli-exit-code-inconsistency`** — resolved by SA335 (shared `--yes`/exit-code contract); the
  remaining prompt-guard hand list is the watchlist item above.
- **`deploy-railway-prompt-bound`** — rejected for now: `deploy railway` still has seven direct
  `click.confirm` sites (`_deploy_steps.py:27-154`) and no `--yes`, but it is an operator command with
  no CI automation consumer; the four automated commands are covered. A CI or release job running
  `quickscale deploy railway` unattended would revive it.
- **`vintage-class-constant-copies`** — killed: `_vintage_classes.py` keeps literal managed/region
  path sets so the gate runs without importing the package, and
  `scripts/test_check_project_contract_vintage.py:1828-1842` pins them to the authoritative constants;
  a drift is a test failure.
- **`managed-region-missing-file-record`** — killed: a project that deliberately removes a user-owned
  root file is treated as not carrying that region; the sync reports existing files with missing
  markers, and no live project depends on a missing-file region record.
- **`module-catalog-hand-list`** — watchlist via `core-holds-module-vocabulary` and
  `ci-provisioning-hand-pins`; the 13th-module trigger has not fired.
- **`backup-restore-incoherent`** — resolved by SA322; re-verified.

## Questions that would change the ranking

- **Will a second long-lived generated project be supported before 1.0?** Yes → Finding 1's operator
  cost doubles and the one-fresh-project containment is gone; Finding 2 rises with a second
  media-bearing project. No → both keep their current horizon.
- **Will SA336(c) land the verified manual adoption and tenant lane in the next release?** Yes →
  Finding 1 drops to the watchlist or resolves; no → it stays rank 1 and the next release adds more
  bulk-confirmed steps.
- **Will real uploads start in `bap-web` or another project before the media fix?** Yes → Finding 2
  moves to `now` and the local-media accepted commitment is revoked; no → it stays at 6–18 months.

## Red flags (out of scope — fix now)

None found in this pass. No committed live credential, unauthenticated admin surface, obvious
injection path, or imminent data-loss path was identified beyond the structural findings above. The
new hosted PostgreSQL service uses `POSTGRES_HOST_AUTH_METHOD: trust` in ephemeral CI only, not in a
served environment; the secret scan's 14 suppressions are reviewed placeholders with expiry.

## Coherence hand-offs

- `TenantModelAdmin`'s request-supplied org selector (`orgs/admin.py:184-191`, used by
  `_resolve_active_org_id` at `:213-246`; the class is at `:353`) differs from the content-route
  session authority; the coherence audit may want to check whether all tenant-model admins
  consistently use the selector or should share the content-route permission contract. This is the
  watchlist item `admin-tenant-authority`, not a §0 finding here.
- CLI prompt routing is not uniform: `plan`, `apply`, `update`, and `remove` use the shared
  `interaction` helper, while `module_config.py` (`:73-97`) and `_deploy_steps.py` (`:27-154`) call
  `click.confirm`/`click.prompt` directly. The current `module_config.py` branch is non-interactive
  aware, and `deploy` is an operator command; the coherence audit may want to check the sibling
  command surfaces for a shared prompt contract.
- `ReadOnlyAdminMixin.get_readonly_fields` now returns the union of model fields, declared
  `readonly_fields`, and `_extra_readonly_fields`; the notifications message change view and all
  eight subscribers are covered by change-view conformance tests (coherence item 2 resolved).

## Reconciliation log

- 2026-11-03 — `generated-contract-adoption-unverified`: **still-open**. SA336 a/b are a partial fix:
  classes and deterministic managed/region writes landed, but 70/72 steps remain non-mechanical, 0
  steps declare a `content_check`, no runtime reads it, and `sa318`/`sa320c` remain bulk-confirmable.
  The fix relocated the compounding into the `content_check` declaration (shape-only) and the
  `applied_mechanical_step_classes` gate; the new station is cited in Finding 1. Step count 68 → 72;
  classes 55/15/2/0.
- 2026-11-03 — `cli-headless-gap`: **resolved** (SA335). One shared `--yes`/`--non-interactive`
  option, one `interaction` helper and 0/1/2 exit-code contract, E2E uses `--yes`, and the AST prompt
  guard covers the four commands. Fix-regression audit: mechanism removed, interactive default and
  `remove --force` preserved, no new structural commitment beyond the watchlist prompt-guard list.
- 2026-11-03 — `media-ownership-unmodeled`: **still-open**. No media code changed in the delta;
  SA338/SA339 are scheduled but not landed; no real uploads documented; the accepted local-media flag
  still holds the durability exception.
- 2026-11-04 — `media-ownership-unmodeled`: **partially resolved** (SA338 a). New keys carry an
  org/user segment, all five media routes use storage's owner-aware builders, and a closed-world
  `FileField` conformance gate covers the shipped modules; old keys stay readable. Still open:
  SA338 (b) purge `DELETE_FILE` obligation and SA339 inventory, durable purge record, and restore.
- 2026-11-03 — `production-local-media-flag`: **carried** (revocation trigger not fired; no real
  uploads; no second media-bearing project).
- 2026-11-03 — watchlist: all 15 prior items carried with trigger evaluations; new
  `cli-prompt-guard-hand-list` and `postgres-image-pin-duplication`; `deploy-railway-prompt-bound`
  rejected (no automation consumer) with a revival trigger.
- 2026-11-03 — prior `Questions`: answered/updated — no second project; SA336(c) is the next Track 3
  slice; no real uploads; the backups engine is not installed on the live project (bap-web uses
  Railway recovery and local media); no erasure/export obligation is recorded.
- 2026-11-03 — prior `Red flags`: none existed; none found now.
- 2026-11-03 — roadmap rank labels: `roadmap.md:124,180` still call `media-ownership-unmodeled`
  "rank 3"; with `cli-headless-gap` resolved this pass, the current rank is **2**. The roadmap should
  update the label when it next reconciles the audits.
- 2026-11-03 — **count correction**: the prior audit's 68/131 and `migration_upgrade_path.md`'s 72/135
  are not reproducible from `project_contract.yml`; the measured HEAD count is **72 steps / 124
  nested adoption entries**. The step trend is unchanged; the docs should correct the nested count or
  name the counting method.
- 2026-11-03 — earlier resolved IDs (`generated-file-ownership-unmodeled`,
  `generated-deploy-topology-unmodeled`, `backup-restore-incoherent`, `apply-state-dual-owner`,
  `module-upgrade-no-reconciler`, `vendored-module-edits-undetected`, `tenant-admin-default-org`, and
  the rest of the prior report's log) remain resolved; no regression observed in the delta. The prior
  report's full log is in git history (`git show 1edc5293:docs/others/arch-audit.md`).
- 2026-11-03 — reconciliation counts: prior open findings **3**; resolved this pass **1**
  (`cli-headless-gap`); still-open **2**; regressed **0**; new findings **0**; accepted **1** carried;
  watchlist **15 carried + 2 new**; red flags **0**.
