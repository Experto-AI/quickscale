# Architecture Audit — Open Findings

Audited: `1edc52934fa89f4b43e7b85325f4417cab7fc951` (v90) · 2026-11-02 · working tree clean ·
prompt: deep-architectural-audit v11

Snapshot basis: HEAD `1edc5293` (v90); no uncommitted or untracked inputs were present or read. The
only post-snapshot change is this deliverable. `VERSION` and both package `_version.py` files are
`0.90.0`. The prior pass audited `82ff3e7d` (2026-10-23, v89); the delta `82ff3e7d..1edc5293` is
192 commits (153 non-merge). A `git status --porcelain` recheck at delivery shows only
`docs/others/arch-audit.md`.

Cite a finding only by its slug ID; section numbers are not stable. Resolved findings and prior full
text are in git history (`git log -- docs/others/arch-audit.md`).

## Orientation summary

QuickScale is a **code generator plus runtime library and module workspace**: a Python 3.14/Django 6
CLI (`quickscale_cli`), Jinja templates in `quickscale_core`, twelve first-party Django modules
vendored into each project by git subtree, and a versioned `quickscale_core.runtime` facade behind a
minor-range lockstep pin. Generated projects use PostgreSQL 18, Poetry, Docker, Railway, and the
single `showcase_react` theme. Generator state is YAML under `.quickscale/`. Deployment realities:
**(A) the maintainer repo and release toolchain** and **(B) generated projects**; `bap-web` is live on
Railway at 0.89.0, freshly cut over, with production media on local disk
(`QUICKSCALE_ALLOW_LOCAL_MEDIA=1`) and no documented real uploads; 0.90.0 is the new release. The
configuration space is twelve optional modules, one theme, SaaS/single-tenant orgs mode, local/S3
media, local/remote backups, console/Resend notifications, and Railway as the supported production
path (Compose is local development). Data
handled includes personal data (emails, IP/user agent), tenant business data, Stripe identifiers, and
private backup artifacts; `decisions.md` claims a "GDPR-capable" organization purge. One maintainer
authored essentially all changes; 3,912 non-merge commits landed in the last twelve months (the
history includes synthetic subtree-split replays, so per-file churn is inflated). Growth direction
(roadmap): SA334 lands the post-cutover
fixes (tenant admin, notifications, React shell route), SA277 (b) confirms the two-stage upgrade path;
the property portal is deferred. Stated-vs-actual gaps are the subject of the findings: the contract
ledger's target is zero while it is 68 and rising; the generated tenant-isolation lane can be recorded
adopted while absent; media has no owner or deletion path; the CLI's automation contract is keystrokes.

**Declared architecture (from `docs/technical/decisions.md`, `migration_upgrade_path.md`,
`module_architecture.md`, `plan-apply-system.md`, `module_conventions.md`, and the generated
templates):**

- `quickscale.yml` is desired state; `.quickscale/state.yml` is the sole authoritative applied-state
  store; apply is declarative, incremental, idempotent, and serialized by an advisory lock.
- Every change to a generated-project contract is declared once in
  `data/project_contract.yml` with a new adoption-step id; `apply`, `update`, and `deploy railway`
  refuse until the project records the id. The step count target is **zero** (`migration_upgrade_path.md`
  § Count to watch).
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
  own facade (split-facade gate). `gate_registry.json` is the only gate list; Make/CI/docs are
  generated from it.

**Quality scenarios.**

| # | Stimulus · conditions | Affected boundary | Required response | Measure / source | Competing quality |
|---|---|---|---|---|---|
| Q1 | SA334 changes an emitted template or public runtime module while a project is live | generator → existing project | the project reaches the new contract without a hand-edit, or a content-verified manual step | steps per release (target zero; 68 today) and the tenant-lane check; source: `migration_upgrade_path.md` § Count to watch | template freedom vs upgradability |
| Q2 | `quickscale update` runs while a split branch has moved and the process dies between pulls | split branch → project git/state | project remains buildable and state matches content | recovery time and drift after crash; no declared target; source: update-journal design | update freshness vs reproducibility |
| Q3 | A project-owned tenant view or endpoint ships | generated CI → tenant data | the generated suite catches a missing org filter under the runtime role | isolation regressions caught by the two-organization lane; source: `decisions.md` § Multi-tenant SaaS Architecture | starter simplicity vs isolation proof |
| Q4 | An organization is purged, or a media-bearing tenant is restored from backup | media store → PostgreSQL, S3/local, backup | the purge removes the tenant's media; a restore does not resurrect it | orphan count and restore re-application; no SLO; source: `decisions.md` § Backup artifact and the media finding | deletion completeness vs retention |
| Q5 | A hard crash occurs after apply checkpoint 4, or a deploy runs with an outstanding contract step | apply/deploy → state, managed files | rerun converges; a missed step fails closed | state fields and step ids preserved; no declared target; source: state/ledger design | recovery speed vs state simplicity |

**Boundary map (consequential edges on the selected paths).**

| Component / store | Edge kind | Owner of the invariant | Version / failure assumption |
|---|---|---|---|
| `project_contract.yml` → `contract_vintage.py` → `state.yml.adopted_contract_steps` | call / shared state | CLI contract vintage | a new step id is membership; no content check |
| `project_blocks` → module `module.yml` → marker regions in Makefile/CI/Compose | build / shared state | `project_blocks.py` + manifest | missing markers leave the file untouched |
| module `frontend_resources` → managed `quickscaleSeam.hooks.ts` → theme pages | build | manifest + emission mapping | generated hook; closed-world test |
| generated boot → `predeploy.sh` → `start.sh` → gunicorn | call / privilege | runtime settings facade + launchers | four fail-closed declarations, gated by `test_privileged_command_contract.py` |
| generated request → `ClientIdentityMiddleware` → RLS GUC → module views | call / trust boundary | orgs + runtime settings | RLS only under runtime role; generated lane is the evidence |
| upload fields → storage backend (local/S3) → media inventory → snapshot | shared state / external effect | modules + `dr_engine` | no owner segment, no delete path |
| org purge → tenant rows + removal obligations → cache, provider IDs | shared state / external effect | `orgs` removal coordinator | media is not an obligation |
| `quickscale update` → journal → split pulls → one `state.yml` write | call / VCS | CLI + `module_update_journal` | journal pending blocks apply/deploy |
| `gate_registry.json` → `gates.mk`, CI, docs, local runner | build | gate registry | `EXPECTED_GATE_COUNT = 25` |

**Critical-path walkthrough and lifecycle transition.**

*Contract adoption path.* `quickscale apply` loads `state.yml`, enforces the declared step ids, then
regenerates managed wiring and the project-block regions; `update` pulls the sealed module set under
a journal; `deploy railway` enforces the shipped manifests and, with
`--confirm-contract-adoption`, records every declared id. The failure branch is the point: the
regeneration writes only QuickScale-managed files and marker regions that already exist; a user-owned
file without markers keeps its bytes, while `record_contract_adoption` unions every declared id into
state. A kill after adoption but before deploy leaves the state ahead of the files; a project can
record the tenant-isolation lane's step with no lane. The prior pass's F1 closed the module-resource
part of this seam with managed hooks; the remaining template/marker part is this finding.

*Lifecycle transition.* A 0.89.0 → 0.90.0 update stamps the version-bearing files, publishes the
split tags, updates the module set under the journal, regenerates managed wiring, and records the
current declaration's ids. Code at N must read state written by N−1: the desired-state schema stays
`"1"`, applied state carries the release version plus per-module versions, and contract ids union
forward. The step ledger is monotonic: the current declaration has 68 steps, all `minimum: 0.89.0`,
and the newest include test-only and CI-only changes. In-flight work: generated requests during a
rolling deploy see `predeploy.sh` migrate first; queued work is external cron. Restore is the other
branch: the version 2 snapshot captures media, the restore holds the dedicated lease, and the purge
does not delete media objects. No claim of a safe two-version upgrade or a real media purge rests on a
tested exercise; both are residual risk.

**Measurements** (filter: `--since="12 months ago"`, no merges, commits touching ≤30 files,
excluding `vendor/`, `node_modules/`, `dist/`, `build/`, `generated/`, `htmlcov/`, `.venv/`, lockfiles,
`CHANGELOG`, caches; synthetic subtree-split replays inflate per-file counts). 3,912 non-merge commits
in twelve months; delta since the prior audit: 192 commits (153 non-merge). Classification: closeout
(SA315–SA328, SA331–SA332) plus the SA329/SA330 cutover and release work, release/housekeeping
(0.89.0/0.90.0 bumps, roadmap, docs), and **no unlabeled-behavioral commit identified** — every source
behavior change carries an `SAnnn` subject;
the `v0.89.0` release commits are version/release-note/CI-pin changes. Key censuses: twelve modules;
`AUTHORITATIVE_MODULE_COUNT = 12`; 68 project adoption steps and 131 adoption sub-steps (58 on
2026-10-23, 61 at the 2026-10-29 audit); 25 registry gates with a deliberate `EXPECTED_GATE_COUNT`
pin; 14 exact secret-scan suppressions; 22 enrolled tenant models; four apps declare
`removal_obligations` (orgs, blog, billing, auth), while notifications anonymizes without an org
obligation;
four stored media fields plus Markdownx editor uploads; the top source-churn files are `module.yml`
(all modules), `apply_command.py` (94 changes), `project_contract.yml` (67),
`module_config.py` (57), `.github/workflows/ci.yml` (53), and `module_commands.py` (53). Co-change is
dominated by docs/tests and src/tests pairs; no hidden cross-module pair reached the ≥5-shared /
≥0.5-degree threshold. Ownership is a single author; the load-bearing seams have no second reader.

**Coverage and residual risk.** Read in full: the contract declaration, `contract_vintage.py`,
apply/update/deploy adoption paths, `project_blocks.py`, `check_project_contract_vintage.py`, the
module-manifest schema/settings rules, orgs tenancy/removal/purge, media upload/storage/blog/listings,
`dr_engine` media/restore, the gate registry, secret-scan suppressions, status diagnostics, and the
prior audits. Sampled: all twelve module surfaces, the theme, release scripts, generated CI templates.
Skipped: full test bodies, live Railway configuration, actual media inventory, and the untested
two-version rollback. Lens activation: `active: I, II, III, IV, V, VI, VII, VIII, IX, X, XI, XII, XIII, XV, XVI, XVII, XVIII, XIX, XX, XXI · inert: XIV (no growing hot path with a structural volume assumption beyond the finding-3 media growth) · unassessed: none (runtime and out-of-repo facts are named in the residual risk) · archetypes: code generator, CLI, library, plugin host, and the generated service`. Findings produced by I, II, IV, V, VII, XV, XVI, XVIII, XIX, XX, XXI. Out-of-repo and unverified: `bap-web`'s actual media inventory, its Railway volume/backup settings, whether any automation other than the E2E workflow depends on the CLI keystroke order, and whether real uploads exist. Runtime confirmation is needed for: a two-version update, an org purge with media, a cross-host restore, and the generated project's actual adopted-step state. The report's silence does not clear those.

## Enforcement census

| Invariant | Where enforced | Kind | Trend since prior pass |
|---|---|---|---|
| Module wiring only in managed files | `test_emission_closed_world.py` over `get_generator_emission_mapping` | gated, closed-world | stable |
| Generated-file change declares a new step id | `check_project_contract_vintage.py` over emitted templates and public runtime | gated, closed-world for a new id | **strengthened** (runtime watch since 0.89.0) |
| Project actually adopted a declared step | `state.yml.adopted_contract_steps` membership; operator `--confirm-contract-adoption` | convention | **weakened**: 68 steps; no content check |
| Managed-file drift | `project_state_hashes.py` resolves `quickscale_managed/*`, seam, CI env, operations page | structural | **gap**: project-block regions not hashed |
| Tenant RLS on shipped tables | FORCE RLS migrations, boot guard, restricted-role integration gate | structural in modules | 22/22 enrolled |
| Generated-project tenant isolation evidence | generated two-organization lane under the restricted role | gated in fresh projects; convention in upgrades | **weakened**: lane can be absent while `sa318`/`sa320c` is recorded |
| Tenant removal obligations | app-declared `removal_obligations`; coordinator | convention | 4 of 12 apps declare; media absent |
| Media ownership/deletion | none; upload paths carry no org/user segment | convention (absent) | **gap** |
| Module version lockstep | manifest assertion + `version_tool.sh` | gated | stable |
| Embedded module content identity | tag at embed; sealed-tag tree verified at update | gated | stable |
| Module migrations frozen | migration-content identity in update/restore | gated | stable |
| Apply/update state single-writer | `StateManager` + update journal + advisory locks | structural | strengthened |
| Production migration/media durability | `predeploy.sh`; `/ready/`; local-media refusal | gated | closed (SA321) |
| DR recovery point | version 2 snapshot; captured media; restore lease | gated | closed (SA322); lease is host-local |
| Privileged-command contract | `test_privileged_command_contract.py` over three code stations + launchers | gated, closed-world | stable |
| Gate inventory | `gate_registry.json` SSOT; generated Make/CI/docs; `EXPECTED_GATE_COUNT` | gated, derived | stable |
| Secret-scan suppressions | exact fingerprints, owner, expiry, unused-fail | gated, closed-world | new (SA326) |
| Module settings declared once | module-conventions rules 3/12; manifest schema | gated | strengthened (SA325) |
| CLI non-interactive contract | partial per-command flags; no shared `--yes`/outcome policy | convention (absent) | **gap**: E2E pipes keystrokes |
| Module catalog/count | `AUTHORITATIVE_MODULE_COUNT` + consistency tests | gated, hand edit | stable (12) |

## Summary table

| Rank | ID | Title | Horizon | Conf. | Size | Rev. | Problem |
|---|---|---|---|---|---|---|---|
| 1 | `generated-contract-adoption-unverified` | Generated-project contracts are adopted by flag, not by content | now | High | M | two-way | Every emitted change mints a step, and apply/update/deploy accept a bulk adoption flag without checking the file changed; the tenant-isolation lane can be skipped. |
| 2 | `cli-headless-gap` | CLI automation is TTY-bound | now | High | S | two-way | Apply/update/remove prompt per command; CI pipes a hand-synced keystroke sequence, and cancellation/exit codes differ per command. |
| 3 | `media-ownership-unmodeled` | Uploaded media has no owner or deletion path | 6–18 months | High | M | two-way | Media keys carry no org/user segment, and row/tenant deletion has no cleanup; org purge leaves files that the backup then captures. |

## Machine-readable index

```yaml
schema: arch-audit/v11
audited: 1edc52934fa89f4b43e7b85325f4417cab7fc951
snapshot_basis: "1edc5293 (v90), clean worktree; no uncommitted or untracked inputs read; only post-snapshot change is this deliverable"
items:
  - {id: generated-contract-adoption-unverified, status: open, rank: 1,
     title: "Generated-project contracts are adopted by flag, not by content",
     lenses: [V, VII, XV, XIX, XX], horizon: now, confidence: High, size: M,
     reversibility: two-way door, depends_on: [cli-headless-gap], amplifies: [media-ownership-unmodeled],
     anchors: [quickscale_core/src/quickscale_core/data/project_contract.yml,
               quickscale_cli/src/quickscale_cli/commands/contract_vintage.py,
               quickscale_cli/src/quickscale_cli/commands/deployment_commands.py,
               quickscale_core/src/quickscale_core/generator/project_blocks.py,
               quickscale_modules/orgs/module.yml],
     first_seen: 2026-11-02, last_verified: 2026-11-02}
  - {id: cli-headless-gap, status: open, rank: 2,
     title: "CLI automation is TTY-bound",
     lenses: [VII, XIX, XX], horizon: now, confidence: High, size: S,
     reversibility: two-way door, depends_on: [], amplifies: [],
     anchors: [quickscale_cli/src/quickscale_cli/commands/apply_support.py,
               quickscale_cli/src/quickscale_cli/commands/_module_update.py,
               .github/workflows/e2e.yml],
     first_seen: 2026-10-23, last_verified: 2026-11-02}
  - {id: media-ownership-unmodeled, status: open, rank: 3,
     title: "Uploaded media has no owner or deletion path",
     lenses: [I, IV, XVI, XVIII, XXI], horizon: 6–18 months, confidence: High, size: M,
     reversibility: two-way door, depends_on: [generated-contract-adoption-unverified], amplifies: [],
     anchors: [quickscale_modules/storage/src/quickscale_modules_storage/_helpers.py,
               quickscale_modules/blog/src/quickscale_modules_blog/models.py,
               quickscale_modules/listings/src/quickscale_modules_listings/models.py,
               quickscale_modules/orgs/src/quickscale_modules_orgs/apps.py,
               quickscale_core/src/quickscale_core/dr_engine/_media.py],
     first_seen: 2026-11-02, last_verified: 2026-11-02}
  - {id: production-local-media-flag, status: accepted,
     title: "bap-web production media is local and ephemeral",
     containment: "generated production serving refuses local media without the explicit flag; the roadmap records the operator decision",
     revocation_trigger: "first real upload, or a second project with media",
     first_seen: 2026-11-02, last_verified: 2026-11-02}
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
```

## Ranked findings

### Finding 1: Generated-project contracts are adopted by flag, not by content

- **ID:** `generated-contract-adoption-unverified`
- **Rank rationale:** High × High, steep. It crosses the generator ↔ project upgrade boundary and the
  generated tenant-isolation evidence path; the next release (SA334) changes emitted files and
  will mint more steps; the project step count went 58 → 61 → 68 and the declared target is zero.
- **Horizon & trigger:** `now` — SA334 adds a step, or the first existing project adopts 0.90.0
  without adding the project-block markers. A second long-lived project revokes the one-project
  containment.
- **Confidence:** High — the declaration, gate, enforcement, adoption recorder, and region sync were
  read; the step counts were enumerated; no content verifier was found.
- **Context dependence:** `wrong-for-now` (dimension: number of live generated projects and whether an
  existing project is updated in place). Lives in deployment reality (B); the current live project is
  freshly generated, so the cost is maintainer-side today and operator-side on the next in-place
  upgrade or second project.
- **Problem:** The generated-project contract is an ID-membership ledger: every emitted template or
  public-runtime change must mint a new step, and apply/update/deploy accept a bulk adoption flag
  without checking that the user-owned file changed, so a project can pass while missing the change —
  including the generated tenant-isolation lane.
- **Evidence:**
  - `quickscale_core/src/quickscale_core/data/project_contract.yml:32` declares **68 steps** and 131
    nested adoption sub-steps. The last ten include CI-only and test-only entries:
    `release-2026-10-29-action-pins:466` ("generated-project behavior is unchanged; this is a
    supply-chain pin refresh"), `release-2026-11-01-ci-env-quoting:472` ("generated-project behavior
    is unchanged"), and `release-2026-11-01-tenant-isolation-unittest-skip:478` ("Pytest behavior is
    unchanged"); `sa300b-generated-home-e2e:375` is an older test-only step ("Test-only: no project
    runtime behavior changes"). `migration_upgrade_path.md:50` records 58 steps on 2026-10-23 (61 at
    the 2026-10-29 audit); the target is zero (`:48-50`) and SA277 (b) re-counts.
  - Enforcement is ID-only: `contract_vintage.py:93-118` marks a project behind only when
    `step.id not in adopted` or `vintage.id not in adopted`; `:177-183` returns on the
    acknowledgement flag; `:249-296` records the bulk union:
    `dict.fromkeys([*(state.project.adopted_contract_steps or ()), *declared_steps])`; `:316-341`
    saves it. No file, hash, or content is consulted.
  - `deployment_commands.py:113-133` enforces the shipped vintage and records adoption after the
    uncommitted-changes check; it does not regenerate any generated file. `_steps.py:101-147` and
    `_context.py:587-611` regenerate managed wiring before recording on the apply path, but only the
    managed files and existing marker regions.
  - The gate checks membership, not the property that matters: `check_project_contract_vintage.py:24-33`
    requires a new step id for each watched template/runtime change; `:464-490` and
    `_vintage_manifest.py:407-411` implement a set difference. The gate is real and closed-world for
    a missing step, but it never inspects the user-owned file named in the step.
  - The marker regions are not hash-tracked: `project_state_hashes.py:61-67` lists only the seam
    declaration, key manifest, seam hooks, CI environment file, and operations page;
    `resolve_managed_file_paths:80-101` adds package wiring and `quickscale_managed/` but not
    Makefile, `.github/workflows/ci.yml`, or `docker-compose.yml`. `_status_diagnostics.py:236-281`
    reports `managed_file_drift` and the ID-based `contract_vintage`; there is no region-drift field.
  - Missing markers deliberately leave the file untouched: `project_blocks.py:20-24` ("A project
    generated before this contract has no markers, so the sync leaves it untouched");
    `sync_project_block_regions:500-536` skips a file or an absent pair and raises only on a
    half-present pair (`:472-486`). `orgs/module.yml:135-164` declares the `project_blocks` region;
    its `ci_jobs` includes the `tenant-isolation` job. The generated template carries the matching
    marker at `templates/github/workflows/ci.yml.j2:164-165`.
  - Consequence: a pre-SA320 `ci.yml` with no markers keeps no tenant-isolation job while
    `sa318-generated-tenant-isolation-lane` and `sa320c-project-blocks` can be recorded. The prior
    pass's F1 "correct shape" already required "adoption verified against the file's actual
    content/hash, not a bulk flag" (prior report, finding 1); that part did not land.
- **Counter-evidence:** searched for content/hash verification, region-drift status, and any
  `website_migration` adoption recorder; none exists. Apply/update do regenerate managed wiring and
  `quickscale_managed/*`, and the hash guard covers those files; `quickscale status` reports step-id
  gaps and managed-file drift; the contract gate is real. All of these enforce *membership* or
  *managed-file* state, not the user-owned file or the marker region. The tenant lane is a CI/test
  gate, not the RLS itself; the RLS boot guard still fails closed.
- **Why it compounds:** growth variable = **declared adoption steps × live projects**. Every emitted
  change mints a step (58 → 61 → 68 in ten days); every project must adopt every step; the operator
  can confirm without the change; the tenant-isolation lane is the sharp edge. Built on top: the
  contract-vintage gate in `apply`/`update`/`deploy`, the `project_blocks` regions, SA277's two-stage
  path, and SA334's next fixes. The step count is already a maintainer tax with one project.
- **Detection signal:** step count per release (68; target zero); `quickscale status` shows
  "x/68 satisfied" followed by `--confirm-contract-adoption` with no file edits; a project whose
  `ci.yml` has no `tenant-isolation` job while state records `sa318`/`sa320c`; an apply/update refusal
  naming outstanding steps; an admin template failing because the `quickscale_admin` library was
  never added while `sa320c` is "adopted."
- **Steelman:** user-owned generated files are the customization point; auto-rewriting them would
  destroy user edits; a step ledger is the safe way to tell operators; the operator is trusted, and
  the current live project is freshly generated with all markers. This holds while one fresh project
  is regenerated per release and the operator performs each step. A second long-lived project, or a
  security/tenant fix that must reach an existing project without regeneration, revokes it.
- **Correct shape:** generated-project upgrades are deterministic where the target is managed or
  marker-paired (apply/update writes it), and every remaining manual step carries a verifiable
  content/hash check; the tenant-isolation lane is applied mechanically or its absence fails the
  contract. The gate checks the property that matters (the project has the change), not just an id.
- **Do-nothing cost:** every release adds steps; every project's operator hand-adopts them; a
  self-asserted adoption can skip the tenant-isolation lane or a security fix; the next project
  doubles the operator cost; the ledger is already 68 steps against a zero target.
- **Options:**
  1. **Deterministic upgrade + verified adoption.** Classify emitted files by ownership: managed/
     regenerable (apply/update writes), marker regions (sync), user-owned presentation (manual, with a
     content/hash check). M/L, two-way, incremental per class; removes the mechanism for the first two
     classes. Spends template freedom only for presentation.
  2. **Narrow the step gate and verify the rest.** Only runtime-affecting emitted files mint steps;
     test/docs/CI-pin changes are informational; every remaining step carries a content check. S/M,
     two-way; cuts the count but does not make the upgrade deterministic. Spends the gate's broad
     safety net.
  3. **Accept and document** the ledger with SA277's two-stage path and a step-count cap. Containment:
     a step-count trend gate, a status warning for region drift, a pre-update checklist; revocation:
     a second project or a security/tenant fix. S, two-way; does not remove the mechanism.
- **Recommendation:** option 1, with option 2's classification and a content/hash guard. **Size:** M
  (the tooling and managed/marker seams exist; the class split and check are the work). **Reversibility:**
  two-way door (the upgrade tooling can be reverted; the recorded ledger data remains). **Guard:** the
  contract gate fails a new manual step that declares no content/hash verification, a generated-project
  test asserts an adopted step's target content, and `status` reports project-block region drift.
  **Acceptance check:** a one-line runtime/CI change (SA334's shell route is the probe) reaches an
  existing project through apply/update with no manual edit, or a manual step fails the contract when
  the file is unchanged; an adopted `sa318` step without the tenant-isolation job is rejected. This is
  source-checkable; a live two-version update needs an isolated experiment. **First step:** add the
  step class (mechanically applied vs manual) to the declaration and make `apply`/`update` apply the
  managed and marker classes.

### Finding 2: CLI automation is TTY-bound

- **ID:** `cli-headless-gap`
- **Rank rationale:** Medium × High, linear. The trigger fired: the E2E workflow already pipes a
  hand-synced keystroke sequence into `quickscale plan`/`apply`; apply/update/remove still prompt, and
  each new prompt edits the automation.
- **Horizon & trigger:** `now` — `.github/workflows/e2e.yml:171,173` pipes
  `printf '\n1\n\ny\ny\nn\ny\n'` and `printf 'y\ny\n'` into the CLI. The trigger in the prior watchlist
  ("a deployment or CI workflow needs to run apply/update unattended") has fired.
- **Confidence:** High — the prompts and the CI workaround were read; the partial non-interactive
  flags were checked.
- **Context dependence:** `wrong-for-now` (dimension: automation consumers). The interactive default
  is reasonable for humans; the CLI is the product's primary automation surface for the E2E, release
  re-entry, and the SA277 upgrade path.
- **Problem:** The CLI has no single non-interactive/outcome contract: apply, update, remove, and plan
  prompt per command, cancellation and exit codes differ, and automation must reproduce a keystroke
  sequence.
- **Evidence:**
  - `apply_support.py:192-199`: `show_docker_output = click.confirm(...)` and
    `if not click.confirm("\n❓ Proceed with apply?", default=True): ... raise click.Abort()`.
  - `_module_update.py:1415,1438`: "Continue with update?" prompts on both the resume and normal
    paths, and the cancelled path echoes and returns (`:1415-1417`) while apply raises
    `click.Abort` (`apply_support.py:197-199`). `remove_command.py:639` and `_finalize.py:522` add
    more confirms; the `plan` wizard is fully interactive.
  - The E2E workaround: `.github/workflows/e2e.yml:171` pipes a seven-answer sequence into
    `quickscale plan`, and `:173` pipes `y\ny\n` into `quickscale apply --no-docker`. A new prompt
    before either changes the sequence.
  - Partial flags exist (`--no-docker`, `--no-modules`, `--confirm-contract-adoption`,
    `--acknowledge-contract-vintage`, `module_config.py:43` non-interactive defaults), but no general
    `--yes`/`--non-interactive` and no shared outcome taxonomy. The prior audit recorded the
    cancellation/exit-code divergence as a ticket because no consumer existed; the consumer now exists.
- **Counter-evidence:** searched for `--yes`, `non-interactive`, and automation flags; found the
  partial flags and the `_embedding.py:41` non-interactive embed path, but not the main apply/update
  confirmation or a shared cancellation contract. The E2E works today only because the prompt order is
  stable.
- **Why it compounds:** growth variable = **prompts × automation consumers**. Each new prompt or
  command edits the keystroke script; a default flip silently answers the wrong question; a new prompt
  can hang the CI; the SA277 upgrade automation and release re-entry need unattended runs. Built on:
  the E2E workflow, the release pipeline, and the future two-stage upgrade tooling.
- **Detection signal:** the `printf` sequences in `e2e.yml`; a CLI change that adds a prompt; a CI job
  hanging or aborting on a prompt; divergent exit codes for cancel/error.
- **Steelman:** the interactive wizard is the declared product default; humans run apply; the E2E is a
  test harness and can pipe; adding `--yes` per command is easy. This holds while the repo's E2E is
  the only consumer and the prompt order is stable. A second automation consumer, or the upgrade path,
  revokes it.
- **Correct shape:** one non-interactive mode and one outcome/exit-code contract shared by all
  commands; prompts are skipped with declared defaults; automation uses the flag, not keystrokes.
- **Do-nothing cost:** every new prompt edits the E2E and any automation; a silent default change makes
  the CI answer the wrong question; the upgrade path is blocked or brittle.
- **Options:**
  1. **Global `--yes`/`--non-interactive` plus one exit-code policy.** A shared Click option; prompts
     use declared defaults; one cancellation taxonomy; the E2E uses the flag. S, two-way; removes the
     keystroke sync. Spends the interactive default's simplicity (the prompt still exists).
  2. **Machine-readable plan/apply protocol.** `--json` plan plus `--apply-plan` with no prompts and
     stable exit codes; the E2E and upgrade path use the plan. M, two-way; more work; removes TTY
     dependence. Spends CLI surface.
  3. **Accept and document** the keystroke sequence for the E2E only. Containment: an E2E test that
     asserts the prompt order; revocation: a second automation consumer or a prompt change. S; weak.
- **Recommendation:** option 1 first, option 2 for the upgrade path. **Size:** S. **Reversibility:**
  two-way door. **Guard:** a CLI test runs `apply --yes`/`update --yes` with stdin closed and asserts
  no prompt plus a stable exit code; the E2E removes the `printf` and uses the flag. **Acceptance
  check:** the E2E workflow runs `quickscale apply --yes` with no keystrokes; a new prompt cannot
  change the automation. **First step:** add the shared `--yes` option and route `click.confirm`
  through one helper.

### Finding 3: Uploaded media has no owner or deletion path

- **ID:** `media-ownership-unmodeled`
- **Rank rationale:** Medium × Medium, steep. It crosses the tenant/org deletion boundary and the
  recovery point: four stored media fields, a purge that deletes rows only, and a backup that captures
  orphans. The live project has no documented real uploads, but the modules ship the path.
- **Horizon & trigger:** `6–18 months` — the first real upload in `bap-web` or a project using
  blog/listings media, the first org purge or erasure on a project with uploads, or the roadmap's
  "revisit when real uploads start."
- **Confidence:** High on the mechanism (fields, paths, purge, obligations, backup read); Medium on
  live impact because no live upload inventory is documented.
- **Context dependence:** `wrong-for-now` (dimensions: real upload volume and an erasure/retention
  obligation). Lives in deployment reality (B); a recorded erasure obligation or real uploads would
  make it urgent.
- **Problem:** Media objects are stored under module/year keys with no organization/user segment, and
  row/tenant deletion has no generic file cleanup; org purge deletes the database rows but leaves the
  media, and the backup then captures those orphans.
- **Evidence:**
  - `storage/_helpers.py:277-299` `build_upload_path` takes no organization/user and returns
    `f"{module_segment}/{kind_segment}/{timestamp:%Y/%m}/{name}{extension}"`.
    `_backends.py:18-50` `UniqueKeyS3Storage` adds only a random stem token; it encodes collision
    resistance, not ownership.
  - `blog/models.py:153-173` routes `BlogMediaAsset.file` through `build_upload_path("blog", ...)`;
    `:283-291` makes the row a `TenantModel` with `organization` and `uploaded_by`, but the key carries
    neither. `Post.featured_image` is a fixed `upload_to="blog/images/"` (`:344-349`);
    `AuthorProfile.avatar` is `blog/avatars/` (`:263-268`). `listings/models.py:43-48` uses
    `upload_to="listings/images/"`; `AbstractListing` is tenant-owned (`:11`).
  - Deletion: `blog/apps.py:34-47` declares only `BLOG_PERSONAL_DATA` with `purge_action=SKIP`; the
    docstring says "The person's posts and uploaded media belong to the organization and stay
    attributed to the disabled account." `Post.featured_image` and `BlogMediaAsset.file` are explicit
    personal-data exclusions ("Organization-owned ... retained as-is", `apps.py:136-147`). The avatar
    is the one deletion path (`apps.py:103-109`, `_anonymization.py:47-55,67`).
  - `orgs/apps.py:73-116` declares four obligations (`OWNED_TENANT_ROWS` DELETE, `OWNED_PERSONAL_DATA`
    DELETE/ANONYMIZE, `CACHE_STATE` INVALIDATE, `PURGE_TOMBSTONE` RECORD); `_removal_types.py:21-30`
    has no file-delete action. The purge deletes rows only (`purge_organization.py:398-417`;
    `_purge_support.py:182-203`); no `storage.delete`, no media enumeration.
  - The backup captures everything: `_sidecar.py:118-132` walks every file under `MEDIA_ROOT`;
    `_media.py:67-95` copies every inventoried object. `storage/_helpers.py:218-250` lists every S3
    object under the prefix, with no database join. Orphaned objects are therefore in the recovery
    point.
  - The docs claim a "GDPR-capable" teardown (`decisions.md:727`) but name no media cleanup; the tech
    audit's structural smell is explicit (`tech-audit.md:1171-1174`, `:1251`).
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
  1. **Media-asset owner/key model plus a purge obligation.** Add a media-asset record (or extend
     `BlogMediaAsset`) with org/user and storage key; the key builder takes the owner; a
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

**Probe A — SA334 fixes the React shell route's positional argument (next core change).** Stations:
`quickscale_core/runtime/urls.py` (public runtime), `project_contract.yml` (new step),
`quickscale_core/generator/module_wiring.py` if the `spa_routes` audit finds more, the generated
project's adoption, `bap-web`'s update, docs, and tests. The change is a one-line non-capturing group
plus an audit; the contract gate forces a new step and the project must adopt it. Verdict: **finding
evidence for `generated-contract-adoption-unverified`.**

**Probe B — the generated theme lock refresh that cleared the Dependabot advisories.** Stations: the theme
`package.json`/`pnpm-lock.yaml`, `project_contract.yml` (new step), `bap-web`'s lock refresh,
generated-project tests, docs. Verdict: **finding
evidence** — a lock-only release change mints another step.

**Probe C — add a module-declared environment variable (control).** Stations: `module.yml` only; apply
regenerates the managed `.env.example` include and the CI environment from the manifest. One station;
the env-example conformance test holds it. Verdict: **exonerated** — the manifest-driven rendering
works; this is the ownership model the contract finding should extend to emitted files.

## Fix order and interactions

- **`cli-headless-gap` first (S).** It is the small enabler for the deterministic upgrade path: the
  E2E and SA277/website_migration need an unattended apply/update. It does not depend on the others.
- **`generated-contract-adoption-unverified` (M) next.** Use the non-interactive CLI in the upgrade
  tooling; classify emitted files, apply the managed/marker classes, and add the content/hash check for
  manual steps. This **unlocks** the media fix: a media-asset migration and purge obligation should
  ship through a deterministic step, not another self-asserted one.
- **`media-ownership-unmodeled` (M) after the contract fix.** The new keys and the purge obligation
  need a schema migration, a backfill, and an upgrade path; the contract finding currently amplifies
  its cost (every existing project would otherwise hand-adopt another step).
- The accepted `production-local-media-flag` is independent of the media-ownership fix: it covers
  durability, not deletion. The first real upload fires its revocation trigger and raises the media
  finding.
- The contract and media fixes both touch the tenant boundary and the backup; coordinate the purge
  obligation with the DR media capture so a restore does not resurrect deleted objects.

## Sound load-bearing decisions

1. **Closed-world emission mapping and vintage gate.** `get_generator_emission_mapping` derives the
   watched template set, and `check_project_contract_vintage.py` fails a missing step. The gate is
   right; this finding is about what adoption *means*, not about removing the gate. Keep the
   derivation and the closed-world property.
2. **Tag-pinned module embed and the journaled update transaction.** Embed resolves an immutable
   `splits/<module>-module/<version>` tag; update proves the branch tree equals the seal before the first pull,
   records the module set in `.quickscale/update-journal.yml`, writes state once, and resumes after a
   hard interruption. Keep the tag identity and the one-set transaction.
3. **RLS is structural in the shipped modules.** 22/22 tenant models carry FORCE RLS, the
   `TenantManager` pair, and composite tenant-equality FKs; the runtime-role boot guard fails closed;
   the repository integration gate runs under `NOSUPERUSER NOBYPASSRLS`. The generated two-organization
   lane is the evidence; the finding is its adoption, not the RLS.
4. **The manifest is the module's one home.** Settings, throttle scopes, frontend resources, project
   blocks, and operations text are declared once and rendered from the manifest; module-conventions
   rules 3/12/30/32/37 and the closed-world test hold it. Do not reintroduce module branches in core.
5. **State and recovery writes are atomic and fail hard.** `StateManager`, `LedgerManager`, the update
   journal, and the lock release checks are sound; the version 2 backup snapshot, captured media, and
   restore lease are the recovery contract. Keep the fail-closed direction when the contract and media
   fixes migrate state.

## Accepted commitments

- **`production-local-media-flag`** — `bap-web` production stores media on local disk
  (`QUICKSCALE_ALLOW_LOCAL_MEDIA=1`; ephemeral across redeploys; no documented real uploads). The team
  recorded the operator decision in `roadmap.md:104` ("revisit when real uploads start"). Containment:
  the generated production serving guard refuses local media without the explicit flag; the storage
  module can be configured with S3. Revocation trigger: the first real upload, or a second project with
  media. This pass: **not fired** (no real uploads documented). This does not cover
  `media-ownership-unmodeled`, which is about deletion/orphans, not durability.

## Watchlist

**Carried from the prior pass — all re-evaluated at `1edc5293`.**

| ID | Concern | Trigger | This pass |
|---|---|---|---|
| `core-holds-module-vocabulary` | Core/CLI name module-specific vocabulary | 13th module, or a new module-named apply step | not fired: 12 modules; `AUTHORITATIVE_MODULE_COUNT = 12`; four module-named steps remain. |
| `manifest-dsl-vocabulary-growth` | DSL gains a keyword per module need | a keyword added for one module | not fired: `project_blocks` and `frontend_resources` are generic (used by 6 and 5 modules); 14 → 16 top-level keys. |
| `session-advisory-lock-pooling` | Billing mutex is a session advisory lock | pooled `DATABASE_URL` | not fired: still `pg_advisory_lock` (`_locks.py:41,70`); no pooler in generated settings. |
| `modules-english-only` | Module pages are English-only | SA153/154 needs a Spanish module page | not fired: no `gettext`/`trans` in module source; SA153 deferred. |
| `two-filesystem-lock-implementations` | `advisory_lock.py` and `dr_engine/_lock.py` | a third implementation | not fired: exactly two; billing's lock is DB-level. |
| `ci-provisioning-hand-pins` | Hand-pinned CI residue | 13th module | not fired: 12 modules; `provision_ci_postgres.sh:95` hard-asserts `== 12`. |
| `trigger-inputs-legacy-name` | Legacy name of the E2E allowlist | a gate skipped on it | not fired: feeds only the E2E allowlist; schema-validated; no skip path. |
| `subscription-status-single-writer` | One module writes subscription status | second provider or an outside writer | not fired: Stripe-only; writes remain in billing. |
| `release-gate-version-blind` | `version_tool.sh check` omits the two `_version.py`; TestPyPI is `continue-on-error` | the next release where `_version.py` and `VERSION` diverge, or a TestPyPI-only failure | not fired: `version_tool.sh check` still does not read `_version.py` (`:316`); `publish.yml:353` still `continue-on-error`; both are `0.90.0`. |
| `node-pin-duplication` | Node/pnpm literals in six generated files | the next bump edits fewer than all six | not fired: all six agree on Node 24.22.1 / pnpm 11.18.0. |
| `tenant-removal-coverage` | Purge/removal does not cover every store | first erasure/export request or a compliance commitment | not fired: four apps declare; notifications anonymizes without an org obligation; billing now covers webhook payloads (`billing/apps.py:124`); no erasure request. **Media portion promoted to `media-ownership-unmodeled`; the remainder (notifications, backup artifacts, analytics) stays here.** |
| `admin-tenant-authority` | `TenantModelAdmin` takes a request-supplied org selector; staff can edit memberships | any non-superuser staff account | not fired: docs still require superusers; no such account. The tenant-admin default-org fix landed; the authority premise is unchanged. |
| `seam-unversioned` | `window.__QUICKSCALE__` has no version; the validator is user-owned | first frontend/core skew failure | not fired: no version key; no skew incident recorded. |

**New, below the cut.**

| ID | Concern | Why it does not qualify yet | Trigger |
|---|---|---|---|
| `generator-autoescape-off` | The generator's Jinja `Environment` disables autoescape for every template, including HTML (`generator.py:399`); it is safe only while every rendered value is validated | no live injection sink; project-name/package values are validated; module fields are first-party | a generated template renders an unvalidated user or module field into HTML |
| `restore-lock-local-host` | `_restore_advisory_lock` is a host-local `/tmp` file lock keyed to the database identity (`_restore.py:62-80`, `_lock.py:84-105`); two restores from different hosts do not contend | the live deployment is a single Railway instance and the documented restore runs in the app container | a second app instance, a multi-host restore, or a documented cross-host recovery path |

## Rejected candidates

- **`privileged-command-contract-ssot`** — killed: `test_privileged_command_contract.py` is a
  closed-world gate over the three code stations and the launchers; the four independent declarations
  are a deliberate fail-closed contract, not silent drift.
- **`gate-registry-hand-enumerated`** — killed: `gate_registry.json` is the SSOT, `EXPECTED_GATE_COUNT
  = 25` is a deliberate hand pin, and Make/CI/docs are generated and parity-tested.
- **`secret-scan-suppressions-growth`** — killed: exact finding fingerprints, owner, rationale, expiry,
  and unused-entry failure; not a path or rule allowlist.
- **`org-authorization-scattered`** — killed: `user_has_org_role`, `require_org_role`, `HasOrgRole`,
  `role_outranks_actor`, and the last-owner model/receiver are the shared seam; the coherence audit
  found the module surfaces consistent. The remaining per-view owner decisions are policy, not missing
  enforcement.
- **`managed-regions-not-hash-tracked`** — folded into `generated-contract-adoption-unverified`; the
  region is the finding's evidence, and a separate watchlist item would double-count the root.
- **`module-update-transaction-god`** — killed: a coherent journaled transaction with private
  guard/io/journal/seal helpers and tests; the prior `module-upgrade-no-reconciler` is resolved.
- **`tenant-admin-default-org`** — fixed 2026-11-02: a platform operator with no resolved
  organization defaults to the System organization (or the sole non-personal organization) and sees
  an "organization not selected" notice; non-operators stay fail-closed. The `admin-tenant-authority`
  watchlist remains.
- **`notifications-webhook-unmatched`, `email-fallback-domain`** — resolved: bounded defects, not
  boundary changes. The React shell and read-only admin siblings are resolved too.
- **`media-local-production`** — accepted commitment, not a finding: the team recorded the ephemeral
  local-media exception and its revocation trigger.
- **`contract-step-gate-overbroad` / `tenant-isolation-lane-skip`** — manifestations of
  `generated-contract-adoption-unverified`, not separate roots.
- **`restore-lock-local-host`** — watchlist, not a finding: the single-instance deployment makes it a
  residual risk until a second instance or cross-host restore.
- **`generator-autoescape-off`** — watchlist, not a finding: no live sink; the trigger is a new
  unvalidated HTML-rendered field.
- **`sa332-credential-retirement`** — operational: the old Railway variables and database are retired;
  no current code or repository credential finding.
- **`cli-exit-code-inconsistency`** — absorbed into the promoted `cli-headless-gap`; the automation
  consumer now exists.
- **`module-catalog-hand-list`** — watchlist via `core-holds-module-vocabulary` and
  `ci-provisioning-hand-pins`; the 13th-module trigger has not fired.
- **`backup-restore-incoherent`** — resolved by SA322; re-verified.

## Questions that would change the ranking

- **Will a second long-lived generated project be supported before 1.0?** Yes → the contract ledger's
  operator cost doubles and the one-fresh-project containment is gone; both the contract and media
  findings rise. No → the ledger remains a maintainer tax.
- **Will SA277 (b) ship the deterministic upgrade path, and will SA334 add steps?** If the path
  lands and the count falls, the contract finding drops to a watchlist; if the next release adds steps
  without the path, it stays rank 1.
- **Will real uploads start in `bap-web` or another project before the media fix?** Yes → the media
  finding moves to `now` and the local-media accepted commitment is revoked; the purge/orphan risk is
  live. No → it stays at 6–18 months.

## Red flags (out of scope — fix now)

None found in this pass. No committed live credential, unauthenticated admin surface, obvious injection
path, or imminent data-loss path was identified beyond the structural findings above. The old Railway
variables and database are retired; the secret scan's 14 suppressions are reviewed placeholders with
expiry. The generated theme's Dependabot advisories are cleared.

## Coherence hand-offs

- `TenantModelAdmin`'s request-supplied org selector (`orgs/admin.py:231`) differs from the
  content-route session authority; the coherence audit may want to check whether all tenant-model
  admins consistently use the selector or should share the content-route permission contract. This is
  the watchlist item `admin-tenant-authority`, not a §0 finding here.
- `ReadOnlyAdminMixin.get_readonly_fields` now returns the union of model fields, declared
  `readonly_fields`, and `_extra_readonly_fields`; the notifications message change view and all
  eight subscribers are covered by change-view conformance tests (coherence item 2 resolved).

## Reconciliation log

- 2026-10-23 — `generated-file-ownership-unmodeled`: **still-open**. Mechanism unchanged; project
  steps 53 → **58**; theme resource subpaths/types remain (5 source files + 2 templates); no
  `quickscaleSeam.hooks.*`; SA277 a3 only versions the handoff prompt; SA153 (j) not landed.
- 2026-10-23 — `core-holds-module-vocabulary`: carried (trigger not fired: 12 modules; count and
  catalog still hand-declared).
- 2026-10-23 — `manifest-dsl-vocabulary-growth`: carried (no new keyword in the delta).
- 2026-10-23 — `session-advisory-lock-pooling`: carried (no pooler; `pg_advisory_lock` unchanged).
- 2026-10-23 — `modules-english-only`: carried (no i18n in module source; SA154 inventory-only).
- 2026-10-23 — `two-filesystem-lock-implementations`: carried (still two; DR mtime heuristic folded
  into `backup-restore-incoherent`).
- 2026-10-23 — `ci-provisioning-hand-pins`: carried (12 modules; hard count assertion remains).
- 2026-10-23 — `trigger-inputs-legacy-name`: carried (verified in depth; no gate skip).
- 2026-10-23 — `subscription-status-single-writer`: carried (one module/Stripe; prior "one writer"
  anchor corrected to six assignment sites in five billing files).
- 2026-10-23 — `vendored-module-edits-undetected`: **resolved** (SA305: update refuses a changed or
  unverifiable tree; `status` reports it; re-verified, no regression).
- 2026-10-23 — prior `Sound load-bearing decisions` (4): all re-verified; closed-world emission,
  vintage-template derivation, six-path drift hashes, and SA286 manifest CI/ops rendering still hold.
- 2026-10-23 — prior `Rejected candidates` (`cca2eac9` existing-recipient path): still holds; the
  recipient is validated against slug/package/theme/resolved modules.
- 2026-10-23 — prior `Red flags`: none existed; none found now.
- 2026-10-23 — prior `Accepted commitments`: none existed; none recorded then.
- 2026-10-24 — SA318 closed `generated-isolation-unverified`: generated CI provisions a
  `NOSUPERUSER/NOBYPASSRLS` role and runs the two-organization isolation template, and production
  serving refuses `QUICKSCALE_ALLOW_BYPASSRLS=1`.
- 2026-10-24 — SA316 closed `contract-vintage-boundary-blind`: the vintage gate watches
  `quickscale_core.runtime`'s public modules, and every `quickscale_managed` output is hash-tracked.
- 2026-10-24 — `apply-state-dual-owner`: **resolved** by SA317; the recovery ledger stores the resume
  pointer and diagnostic progress only; `state.yml` is the single applied-state owner.
- 2026-10-24 — `module-upgrade-no-reconciler`: **resolved** by SA319; the update verifies the sealed
  tag and canonical branch tree for the whole set before the first pull, records the journal, applies
  one state write, and resumes after a hard interruption.
- 2026-10-25 — `backup-restore-incoherent`: **resolved** by SA322; the version 2 artifact captures
  media, enforces project/module migration identity at restore, and serializes restores.
- 2026-10-26 — `generated-file-ownership-unmodeled`: **resolved** by SA320 (c). The remaining
  core-template module branches move onto module declarations: a generic admin tag, managed
  Makefile/CI/Compose regions rendered from each manifest's `project_blocks`, and the notifications
  adapter's own `ANYMAIL`. Rule 37 catches a single-name template branch or module-prefixed constant,
  and rule 30 reads the core templates; both ship fixture controls.
- 2026-10-29 — `generated-deploy-topology-unmodeled`: **resolved** by SA321. `predeploy.sh` owns
  `migrate` and `createcachetable`; `start.sh` only provisions the runtime role and serves; `/ready/`
  gates the deployment; production serving refuses local media without the flag.
- 2026-10-23 — prior `Questions`: second live project still hypothetical; answer unchanged at that
  pass.
- 2026-11-02 — `generated-file-ownership-unmodeled`: **resolved** (SA320 (c); re-verified 2026-11-02).
  The module branches moved; the managed-hook and marker-region mechanisms are present and the
  closed-world test controls them. The successor ledger problem is reported as the new
  `generated-contract-adoption-unverified`, not a regression of this ID.
- 2026-11-02 — `generated-deploy-topology-unmodeled`: **resolved** (SA321; re-verified 2026-11-02).
  `predeploy.sh` is Railway's `deploy.preDeployCommand` (`railway.json.j2:9`), `/ready/` is the gate,
  and the media refusal is in the runtime facade.
- 2026-11-02 — `backup-restore-incoherent`: **resolved** (SA322; re-verified 2026-11-02). The restore
  lease is held (`_restore.py:313`) and the captured media set is restored (`_media.py:67`); the
  host-local lease is carried as `restore-lock-local-host` in the watchlist.
- 2026-11-02 — `core-holds-module-vocabulary`: carried (trigger not fired: 12 modules; four
  module-named steps).
- 2026-11-02 — `manifest-dsl-vocabulary-growth`: carried (the new `project_blocks` and
  `frontend_resources` are generic across six/five modules; no per-module keyword).
- 2026-11-02 — `session-advisory-lock-pooling`: carried (no pooler; `pg_advisory_lock` unchanged).
- 2026-11-02 — `modules-english-only`: carried (no module i18n; SA153 deferred).
- 2026-11-02 — `two-filesystem-lock-implementations`: carried (still two; billing's lock is DB-level).
- 2026-11-02 — `ci-provisioning-hand-pins`: carried (12 modules; `provision_ci_postgres.sh:95` hard
  assertion).
- 2026-11-02 — `trigger-inputs-legacy-name`: carried (E2E allowlist only; schema-validated).
- 2026-11-02 — `subscription-status-single-writer`: carried (Stripe-only; writes remain in billing).
- 2026-11-02 — `release-gate-version-blind`: carried (the trigger has not fired; `_version.py` and
  `VERSION` agree at 0.90.0; TestPyPI remains `continue-on-error`).
- 2026-11-02 — `node-pin-duplication`: carried (all six stations agree on Node 24.22.1 / pnpm 11.18.0).
- 2026-11-02 — `tenant-removal-coverage`: carried, narrowed. The media portion is promoted to
  `media-ownership-unmodeled`; the remaining stores (notifications, backup artifacts, analytics) stay
  on the watchlist, while billing now covers webhook payloads; no erasure/export request or compliance
  commitment is recorded.
- 2026-11-02 — `admin-tenant-authority`: carried (no non-superuser staff account; docs superuser-only;
  the tenant-admin default-org fix landed).
- 2026-11-02 — `seam-unversioned`: carried (no version key; user-owned validator; no skew incident).
- 2026-11-02 — `cli-headless-gap`: **promoted** (trigger fired: `.github/workflows/e2e.yml:171,173`
  pipes keystroke sequences into `quickscale plan`/`apply`; `apply_support.py:197` and
  `_module_update.py:1415,1438` still prompt). Now Finding 2.
- 2026-11-02 — `generated-contract-adoption-unverified`: **new finding** (68 steps; ID-only
  enforcement; bulk adoption; marker regions skipped; tenant-isolation lane can be absent).
- 2026-11-02 — `media-ownership-unmodeled`: **new finding** (four media fields; no owner segment; no
  delete path; purge leaves objects; backup captures them).
- 2026-11-02 — `production-local-media-flag`: **accepted** (the roadmap operator decision; the
  production guard and the "revisit when real uploads start" revocation trigger).
- 2026-11-02 — new watchlist: `generator-autoescape-off`, `restore-lock-local-host`.
- 2026-11-02 — prior `Questions`: answered — no second project; Compose is local-development only
  (Railway is the production path); SA153 is deferred; the backups engine is not installed on the live
  project (bap-web uses Railway recovery and local media); no erasure/export obligation is recorded.
- 2026-11-02 — prior `Red flags`: none existed; none found now.
- 2026-11-02 — prior `Accepted commitments`: none existed; one accepted now
  (`production-local-media-flag`).
- 2026-11-02 — reconciliation counts: prior open findings **0** (all previously resolved); resolved
  this pass **0** (re-verified); regressed **0**; new findings **2**; promoted **1**; open **3**; prior
  watchlist carried **14** (13 carried, 1 promoted); new watchlist **2**; accepted **1**.
- 2026-11-02 — `ReadOnlyAdminMixin` declared-`readonly_fields` gap: **resolved** (the shared
  mixin returns the union, core covers the merge, and the notifications and billing suites open
  every subscriber's change view).
- 2026-11-02 — `tenant-admin-default-org`: **fixed** (the superuser-only tenant admin defaults to
  System or the sole non-personal organization with an "organization not selected" notice;
  non-operators stay fail-closed; `admin-tenant-authority` remains carried).
