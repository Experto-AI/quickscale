# Project Migration Procedure (Authoritative)

> **Related docs**: [decisions.md](./decisions.md) | [generated_file_ownership.md](./generated_file_ownership.md) | [publish_procedure.md](./publish_procedure.md) | [railway-operations.md](../deployment/railway-operations.md)

This procedure moves any QuickScale-generated project onto a newer QuickScale release. It is
generic: site names appear only as examples, and every migration follows the same route choice,
phases, slicing rules and edge-case handling. What one migration did — its revisions, commands,
results and review state — stays in its git history, the project's `CUTOVER.md` and its roadmap
ticket, never here. What a migration taught goes in [Lessons learned](#6-lessons-learned) once it
changes a step. [decisions.md](./decisions.md) remains the tie-breaker.

Terms: the **donor** is the existing project, which stays in its own folder and changes only as
§1 allows; the **recipient** is a fresh project generated from the candidate in a sibling folder
(`~/code/<site>-v<release>`, for example `~/code/bap-web-v0.90`) that receives the migration on
every route except Maintenance. `<release>` is the target minor (`0.90`); the migration branch
uses the full version (`migrate/v0.90.0`). The **candidate** is the QuickScale revision, wheels
and sealed module refs the migration targets. The **swap** ([below](#swap--after-phase-4)) renames the
approved recipient into the donor's folder and keeps the donor as a backup.

## 1. Binding rules

- **Always a fresh recipient.** Every migration (Tool and Port routes) MUST build a new project
  from the candidate in its own folder and carry the donor's project-owned code into it. The donor
  is otherwise left as it is: only Phase 1 adoption commits, Phase 2 evidence copies and, on the
  Tool route, Phase 2's reconciliation touch it. A migration MUST NOT be done in place on a
  branch of the donor's checkout.
- **Swap, then upkeep.** Once Phase 4 is approved, the recipient replaces the donor in the
  donor's folder through the [swap](#swap--after-phase-4), and from then on it is the site's
  checkout. The site MUST stay updatable from upstream: after the swap, `quickscale update` and
  `quickscale apply` work on it, and later module-only releases follow the
  [Maintenance route](#maintenance-route) in place until the next migration.
- **Two stages, one path.** The `website_migration` maintainer tool MUST perform the deterministic
  work: classification, identity reconciliation, file copies, project-owned app carry, dependency
  merges, the design port and the local verification stack. It MUST write every unresolved gap
  into the recipient's `MIGRATION_PROMPT.md` (action slug, detail, paths, governing rule). The
  prompt-driven port MUST close only what the tool reports it could not.
- **The prompt is versioned in QuickScale.** `MIGRATION_PROMPT.md` MUST name its format version
  (`HANDOFF_PROMPT_VERSION`, owned by `quickscale_devtools/.../handoff_prompt.py`; golden snapshot
  `quickscale_cli/tests/fixtures/handoff_prompt.md`). The repository keeps no recipient copies;
  `MIGRATION_PROMPT.md` and the project's `CUTOVER.md` live in the recipient.
- **Module divergence is a triage, not a verdict.** The emitted module list compares donor module
  content with the candidate's, so it holds both stale copies the candidate supersedes and real
  local edits. Each real edit MUST be upstreamed to the module or re-expressed in project-owned
  code.
- **Boundary rule.** A gap that recurs across migrations MUST move into code: a `tool fix`, a
  `procedure step` (here) or an `upstream to module` change. A one-off MUST stay in the prompt as
  a `project decision`.
- **Fix in QuickScale, not in the project.** A fault in generated or managed output MUST be fixed
  in QuickScale with its test; the project changes only project-owned code
  ([ownership rules](generated_file_ownership.md#rules)). A QuickScale fix during a migration
  MUST rerun the candidate's release gates.
- **Measure, do not trust.** A local checkout is not deployed state, and a written claim is not a
  current measurement. Every phase MUST re-measure what it depends on.
- **Operator gates.** Every push, tag push, deploy, platform setting change, restore, deletion and
  package upload is a human action. Agents prepare, rehearse on local fixtures and record; they
  MUST NOT act on live services ([external verification scope](decisions.md#beta-site-external-verification-scope)).
- **MUST NOT copy** `.git`, `media/`, `.env`, `poetry.lock`, secrets or an unfinished recovery ledger
  between projects or into a fixture. The swap joins the donor's history by fetching and merging
  it into the recipient's own repository, never by copying or moving a `.git` folder.
- **Preserve before reconcile.** Before discarding, replacing or reconciling any state file,
  ledger, embedded module tree or data, keep a byte-for-byte copy as evidence and name it in the
  ticket. The only recoverable copy MUST NOT be deleted.
- **Revocation trigger.** A second long-lived project or a template security fix MUST revoke the
  two-stage split: the prompt stage is written for one port at a time, and a security fix MUST ship
  in code the generator and the tool control, not in a prompt a port can skip.

## 2. Choose the route

Measure the donor first ([Phase 0](#phase-0--intake)), then take the first route that matches:

1. **Maintenance** — the donor is already on the previous release and only module code or the
   module set changes: `quickscale update` / `quickscale apply` on a branch of the project
   ([Maintenance route](#maintenance-route)). This is the normal upkeep of a migrated site, not a
   migration: the generated foundation does not change, so no recipient is built.
2. **Tool** — the donor's generator version is inside the supported source window
   (`quickscale_devtools/src/quickscale_devtools/website_migration/source_versions.py`: the running
   release and the two preceding minors) **and** the tool's preflight accepts it:
   `make website-migrate-iterate`, which generates the fresh recipient from the donor's
   `quickscale.yml` and migrates into it (or `make website-migrate-fresh` into a recipient
   already generated with `quickscale plan` and `quickscale apply`).
3. **Donor adoption, then Tool** — inside the window but the preflight refuses (for example a
   Tailwind 3 design layer, retired environment names, package-owned settings read by the project,
   an unrecognized settings shape): adopt the named steps in the donor first
   ([Phase 1](#phase-1--donor-adoption)), then take the Tool route.
4. **Port** — older than the window (no `quickscale-core`/UI pin, an old Python constraint, no
   `predeploy.sh`, …): the prompt-driven port into a fresh recipient generated from the candidate
   with `quickscale plan` and `quickscale apply`, starting with state reconciliation
   ([Phase 2](#phase-2--state-reconciliation-and-apply)).

Every route except Maintenance ends Phase 4 with the [swap](#swap--after-phase-4).

Data cleanup (deleting demo or obsolete records) is never part of a route: it is its own operator
phase ([Phase 6](#phase-6--data-cleanup)). Each release bump extends the source window, drops the
oldest minor, and `make check-website-migration-smoke` proves the new window before release.

## 3. Phases

Each phase is one delivery slice ([§4](#4-slicing-review-and-tickets)). A phase lists its entry
condition, the work, the evidence that closes it, how to resume after an interruption, and who
acts.

### Phase 0 — Intake

**Entry:** a target candidate exists (unpublished: the stamped revision, local wheels and sealed
refs from the [publish procedure](publish_procedure.md) Phases 1–5; published: the released
packages).
**Do:** record, from the files and not from memory:

- the donor revision and working-tree state, and the revision **production actually runs**; a
  local `main` that differs from production is a decision for the maintainer before any work;
- the generator version, Python constraint, `quickscale-core`/UI pins and theme;
- `quickscale.yml`, `.quickscale/state.yml`, `pyproject.toml` and `poetry.lock` module sets and
  versions, and every disagreement between them; any `.quickscale/apply-recovery.yml`;
- embedded module trees and their divergence from the candidate;
- project-owned apps beside `manage.py` and their migrations (data and `RunSQL`/`RunPython`);
- project-owned overrides of packaged templates, clients that call module endpoints, and
  commands that rewrite module data (seeders, importers);
- launchers (`start.sh`, `predeploy.sh`), `Dockerfile`, deploy configuration (`railway.json`,
  `railway.toml`), health and readiness paths;
- environment variable names the project reads, including retired names;
- the project's own test, browser and CI setup, and which commands write to a database;
- data cleanup needs.

**Exit:** the route (§2) and the phase list for this migration are written in its ticket, with
every disagreement above either resolved or carried as a named stop.
**Re-run:** read-only; repeat freely. **Who:** agent.

### Phase 1 — Donor adoption

**Entry:** Tool route; the preflight refused the donor and named the adoption steps.
**Do:** adopt exactly the named steps in the donor's own repository and nothing else, then rerun
the preflight with `DRY_RUN=1`.
**Exit:** the preflight accepts the donor and the donor's own checks pass. Merge then.
**Re-run:** the preflight is read-only; adoption commits are ordinary donor commits.
**Who:** agent; any deploy of the adopted donor is an operator gate.

### Phase 2 — State reconciliation and apply

**Entry:** Port route, or any route whose intake found recovery ledgers, unapplied embedded trees
or disagreeing module sets.
**Where:** on the Tool route, steps 1–2 run in the donor so the tool reads a consistent donor. On
the Port route the donor is read-only: preserve its ledgers and trees as evidence, then generate
the recipient (`quickscale plan` with the donor's identity and the expanded module set, then
`quickscale apply` from the candidate's sealed refs) and run steps 3–4 there.
**Do:**

1. Preserve the evidence (§1), then reconcile an unfinished or intent-less recovery ledger through
   the reviewed `quickscale apply --discard-recovery` path. A ledger is not applied-state proof.
2. Remove an embedded module tree that was never applied (after preserving it) so the candidate
   apply re-embeds it from its sealed tag.
3. Expand the desired module set to the candidate's required modules.
4. Apply from the candidate's sealed refs (the default version-tag path; see
   [sealed tags](#sealed-tags-and---split-ref)), adopting dependency floors and generated ignores
   the apply asks for, and resuming with the recorded intent.

**Exit:** `quickscale status` shows the expected modules at the candidate version with no drift;
installed wheel hashes and applied module commits equal the candidate's; migrations, `migrate
--check` and `manage.py check` pass on a fresh local database; new module routes answer as
documented. An unflagged apply may still stop at the contract-vintage gate: those adoption steps
are Phase 3 work.
**Re-run:** `quickscale apply` resumes its recorded intent; never reconcile twice without a fresh
copy of the ledger. **Who:** agent, on local fixtures only.

### Phase 3 — Tool run or port

**Tool route.**

- `make website-migrate-fresh DONOR=<abs> RECIPIENT=<abs>` runs the fresh-first workflow end to
  end into a recipient already generated from the candidate (`quickscale plan` +
  `quickscale apply`); `DRY_RUN=1` plans without mutating. `DONOR` and `RECIPIENT` are
  always explicit.
- `make website-migrate-iterate DONOR=<abs> RECIPIENT=<abs>` regenerates the recipient from the
  donor's `quickscale.yml` and runs one iteration. Rerunning the same command recovers an
  interrupted promotion journal first, after the publication check in
  [partial-run continuation](#partial-run-continuation-agent): a recipient carrying the journal's
  published ownership marker, or matching the staged identity, is preserved and never rerun.
  `BASELINE=1` migrates an existing clean applied recipient
  in place as a reviewable diff.
- Before publication: `make install`, a **local-only** version tag (never push it — a pushed
  version tag starts publication), `make publish-modules`, then apply with
  `--split-refs-from-branches`. Export
  `QS_LOCAL_WHEELHOUSE="$(readlink -f ~/.local/share/quickscale/current)/quickscale_wheels"` so
  the unreleased core pin resolves. After sealing, drop the branch overrides and use the sealed
  refs; after publication, repin to the released packages.
- Write the run report outside the recipient and the promotion paths
  (`REPORT=/abs/path/migration-report.json`, passed to the tool as `--report-path`); the tool
  refuses a destination inside them.
- The recipient is never hand-edited between iterations: each gap goes to the
  [gap ledger](#gap-ledger), is fixed in QuickScale, and the next iteration picks the fix up.
  After a fix in the tool, generator, theme or CLI run `make install`; after a module fix also
  commit, re-point the local tag and `make publish-modules`.
- A partial run resumes from its report (`completed_steps`, `skipped_steps`, `changed_files`,
  `pending_manual_actions`), never by rerunning earlier mutations; an iterate journal recovers
  first, applying the publication check in item 3. Only a run that completed its verification
  stack writes `MIGRATION_PROMPT.md`, so work its remaining items as the port below when the
  current run wrote it.
- A project-app gap (a data migration with a cross-app dependency, or a model-less app whose
  carried migration operations cannot be reproduced) is a donor preflight blocker: run the tool
  from a classified donor copy without that app, or take the port route, then carry the app by
  hand with its migration and registration recorded in the ticket. The refusal is the tool's
  boundary; never edit the donor or the recipient between iterations.
- Keep the managed `<pkg>/settings/modules.py` and `<pkg>/urls_modules.py` outside the project's
  lint and format hooks, with pre-commit `--force-exclude`, so a formatter cannot turn managed
  wiring into managed-file drift.

**Effective runtime sources.** The compatibility preflight preserves donor precedence; the
fresh-first workflow takes each runtime source from this owner:

| Mode | `settings/production.py` | `start.sh` | `Dockerfile` |
|---|---|---|---|
| Fresh-first | donor | recipient | recipient |

<a id="fresh-first-file-classification"></a>
**Fresh-first file classification.** Before any mutation the tool classifies every donor file —
generated-untouched, generated-customized, project-owned, module-edited or build artifact — and a
donor file that matches no class blocks the run and is named in the report. The frontend rows
that name `App.tsx`, `main.tsx`, `pages/`, `hooks/useModules.ts` or components describe legacy
donors that still carry the React SPA: the current `showcase_react` theme emits Django templates
and the generated `frontend/src/components/kit/` (preserved through migration), and none of the
retired SPA client files, so a fresh recipient has none of those retired files and a legacy
donor's copies last only until the port replaces them. What happens to each file during the
fresh-first workflow:

| File / directory | Disposition (DONOR=existing project) |
|-----------------|--------------------------------------|
| `Dockerfile` | keep RECIPIENT's (already correct) |
| `start.sh` | keep RECIPIENT's, fixing package refs during identity reconciliation; it strips the superuser and dedicated backup database URLs and runs no schema work |
| `predeploy.sh` | keep RECIPIENT's; it provisions the runtime role and owns migrations and the cache table as Railway's pre-deploy command |
| `docker-compose.yml` | keep RECIPIENT's |
| `.pre-commit-config.yaml` | keep RECIPIENT's |
| `frontend/vite.config.ts`, `tsconfig*.json` | keep RECIPIENT's |
| `frontend/src/hooks/useModules.ts` | keep RECIPIENT's (legacy SPA donor only) — project-agnostic (no baked identity; runtime from `window.__QUICKSCALE__`) |
| `frontend/src/main.tsx` | keep RECIPIENT's (legacy SPA donor only; byte-identical only among projects from the same theme version, and customized copies must be compared and reviewed — parity is not proven) |
| `pyproject.toml` | keep RECIPIENT's; add any missing path deps from donor |
| `frontend/package.json` | keep RECIPIENT's identity and scripts; merge donor-only `dependencies`/`devDependencies` and report every version conflict, keeping the recipient's version |
| `quickscale.yml` | keep RECIPIENT's (already has target modules) |
| `.quickscale/state.yml` | keep RECIPIENT's authoritative state; reconcile project identity and package-prefixed managed-file keys under the state lock |
| `<pkg>/settings/modules.py` | auto-generated — keep RECIPIENT's |
| `<pkg>/urls_modules.py` | auto-generated — keep RECIPIENT's |
| `railway.json` / `railway.toml` | delete from RECIPIENT — `quickscale deploy railway` refuses a root legacy file, applies the contract's settings through the API and clears the Config File path before the platform cutoff stops reading it; see the [Railway service settings guide](../deployment/railway-config-as-code.md) |
| `modules/` | already embedded in RECIPIENT — keep |
| `frontend/src/App.tsx` | copy from donor (custom routing; legacy SPA donor only); the port replaces it with project templates |
| `frontend/src/pages/` (custom) | copy pages only in DONOR (legacy SPA donor; Home, About, etc.) |
| `frontend/src/pages/` (scaffold) | keep RECIPIENT's (legacy SPA donor; the current theme has no scaffold page files to preserve) |
| `frontend/src/components/` (custom) | copy from donor (legacy SPA donor: home/, layout/, shared/, seo/, properties/) |
| `frontend/src/components/ui/` | keep RECIPIENT's when present (legacy SPA donor) |
| `frontend/src/components/` (new modules) | copy from donor when present (legacy SPA donor; every donor component directory except `kit` and `ui` is copied over the recipient) |
| `frontend/src/assets/`, `data/`, `types/`, `stores/` | copy from donor |
| `<pkg>/urls.py`, `views.py`, `middleware.py`, `sitemaps.py`, `context_processors.py` | copy from donor |
| `<pkg>/settings/production.py` | copy from donor |
| `<pkg>/settings/base.py`, `local.py` | keep RECIPIENT's |
| `<project app>/` (beside `manage.py`) | detect, copy from donor without `migrations/`, register in `<pkg>/settings/base.py`, mount its `urls.py` in `<pkg>/urls.py`, regenerate migrations before `migrate` |
| `media/`, `.env`, `poetry.lock` | never copy; the recipient's `.env` receives identity-only reconciliation for local verification and stays untracked through the swap |

<a id="partial-run-continuation-agent"></a>
**Partial-run continuation (agent).** When the maintainer tool is only partially implemented or stops
before local verification completes:

1. Read this procedure, the current [v0.89.0 release note](../releases/release-v0.89.0.md), and the
   historical [v0.81.0 tooling note](../releases/release-v0.81.0.md) before changing the automation
   behavior.
2. Treat the provided `DONOR` and `RECIPIENT` values as authoritative rather than inferring roles
   from directory names.
3. For an iterate run that stopped with a promotion journal, compare the journal's recorded
   recipient identity, staged identity and ownership token with the recipient before rerunning.
   Rerun the same iterate command only on positive evidence the publication rename did not occur:
   the staged project is still at its recorded path, the recipient still matches the recorded
   previous identity, and no published ownership marker matches the token. Journal recovery then
   restores the previous recipient or finishes the recorded cleanup, and regeneration begins. A
   recipient that carries the journal's published ownership marker, or whose stable identity
   equals the journal's staged identity, is the published tree even when the journal still says
   `prepared`: preserve it and finish the carry, never rerun. Resume from the last completed
   deterministic step in the tool's report — and from `MIGRATION_PROMPT.md` in the recipient after
   a completed run — for a fresh-first run, or for an iterate run already past the promotion
   boundary with no journal, instead of rerunning earlier destructive steps.
4. The tool owns the fresh-first phase order; resume from its report instead of re-deriving the
   phases, after any journal-backed iterate retry has completed.
5. If a step would require guessing about module adoption, deploy timing, or secrets, stop, record
   the skipped work in `skipped_steps`, and leave the operator follow-up in
   `pending_manual_actions`.
6. The minimum handoff payload for partial automation is `mode`, `completed_steps`,
   `skipped_steps`, `changed_files`, and `pending_manual_actions`.

**Post-promotion interruption.** A run interrupted after promotion, before it wrote its report or
`MIGRATION_PROMPT.md`, is recovered by comparing the promotion journal with the recipient before
any retry. The journal records the recipient identity, the staged identity and the ownership
token. A recipient that carries the journal-recorded published ownership marker, or whose stable
identity equals the journal's staged identity, is the published tree even when the journal still
says `prepared`, because the rename happens before the `published` journal write: preserve it and
finish the carry, never rerun the iterate command, which settles the journal and then regenerates
and promotes another tree. A journal-backed rerun applies only on positive evidence that the
rename did not occur: the staged project is still at its recorded path, the recipient still
matches the recorded previous identity, and no published marker matches the token. A surviving
report is evidence, not authority to run its rerun action: use it to continue from its last
completed step, but preserve the recipient and do not execute a rerun action when publication is
proved or ambiguous. When no journal or report
survives, identify the recipient independently: `quickscale status` verifies the candidate
modules, and a comparison of the donor's tracked files with the recipient's working tree names
missing carries after excluding build artifacts and the deliberately uncarried files. Finish the
carry idempotently from the donor and the recorded one-off adaptations, then run the project
checks. Any other or ambiguous state is a stop: preserve the recipient and the journal and
escalate. Status proves the applied candidate state, not which attempt published. When no
recipient survives, rebuild from a classified donor copy and verify the wheel hashes and sealed
commits before accepting it.

**Port route.** In the recipient Phase 2 generated, carry the donor's project-owned code over
(the [file classification](#fresh-first-file-classification) table names what is copied and what
the recipient keeps) until an unflagged `quickscale apply` reports "Configuration matches applied
state", then port that code to the candidate's shapes: design layer, module client routes,
launchers and readiness, test settings, CI and Compose managed regions, deploy configuration. Re-express real module edits
in project-owned code. Remove `railway.json`/`railway.toml`.

**Exit:** the project's own checks pass against the exact candidate pins and refs; the contract
reports every step satisfied. **Who:** agent.

### Phase 4 — Local proof

**Entry:** Phase 3 closed. **Do:** prove on a fresh local database and, where the project keeps
one, its retained local volume:

- `make check` (or the project's equivalent) and its browser checks, run only on local fixtures;
- migrations from empty and from the retained volume; `migrate --check`; `manage.py check`;
- every module endpoint a project-owned client calls (for example a contact form POST);
- every module whose behavior a project override, seeder or setting can mask: effective form
  definitions after seeding, Analytics eligibility with tracking off and on, effective Auth routes
  and rendered metadata;
- the production launcher shape: `predeploy.sh` then `start.sh` serving `/ready/` and
  `/healthcheck/` through the restricted runtime database URL;
- `make prod-local` when the generated project carries it: it builds the production image,
  rehearses the pre-deploy and serving steps against a disposable database and requires `/ready/`
  200. Run it before every deploy attempt and apply its downstream-site re-entry note to bring a
  QuickScale fix into the site;
- the Compose stack on non-default ports;
- the project's own routes and admin sections;
- browser parity with the live site (below), once the pages are in their final shape.

**Browser parity with the live site.** A Playwright harness in the project's browser-test tree
compares the local Django-served stack with the production site and writes a summary of every
difference it finds. Copy the harness from the last migration whose harness reviewed clean
instead of writing a new one. Building the first one is a slice of its own (§4). The harness:

- reads the live menu and footer to build the reference page list, and fails when that list
  changes, so the list and the ticket are updated together;
- captures full-page screenshots of each page, local and live, at one desktop and one mobile
  viewport, and compares them pixel by pixel. The difference must stay within a stated share of
  the page area (1% at a 0.1 per-pixel threshold unless the ticket says otherwise). Regions whose
  content changes with the data (listings, prices, counts, dates) are masked by selector;
- compares the visible text, the menu labels and targets, the form fields, and the computed
  fonts, colors, spacing and heights of the header, footer, links, buttons and form controls;
- asserts the local page logs no console errors and serves every internal link and image it
  references;
- treats the live site as read-only: GET requests only, with no form submission, login or other
  write against production.

Pages that change on purpose (a page that now redirects, one hidden behind a setting, or content
moved to a module) are listed in the ticket as expected differences, each with its reason and the
check that replaces the pixel comparison. They are never masked silently. The agent runs the
harness, fixes every unexpected difference in project-owned code (or in QuickScale with its test
when the kit or a module causes it) and reruns it. Each difference it cannot or must not fix
goes to the maintainer, who decides to fix or accept it; record each accepted one as a
`project decision` in the gap ledger, or in the ticket on the port route.

**Exit:** each item has a command and a result in the ticket, and the parity summary shows no
unexpected difference left open. **Who:** agent, including the parity run. The maintainer only
decides the differences the agent hands back.

### Swap — after Phase 4

**Entry:** Phase 4 closed and the maintainer has approved it (every handed-back parity
difference decided). **Do (agent, local only):**

1. Stop the donor's and the recipient's local stacks (`docker compose down`, no `-v`), and confirm
   both working trees are clean and the recipient's work is committed.
2. Rename the donor folder to the backup name `~/code/<site>-pre-v<release>` (for example
   `~/code/bap-web-pre-v0.90`). The backup keeps its own `.git`, `.env` and `media/` untouched;
   it is the code rollback point, and nothing deletes it before the next migration.
3. Rename the recipient folder to the donor's original name (`~/code/<site>`).
4. Join the histories in the recipient's own repository, which holds the
   `git-subtree-dir`/`git-subtree-split` commits `quickscale update` and `apply` use to prove each
   module's installed version (moving the donor's `.git` in would lose them). Fetch from the
   backup folder, not from GitHub, so donor commits that were never pushed (Phase 1 adoption,
   earlier in-place work) are kept: `git remote add donor ~/code/<site>-pre-v<release>`,
   `git fetch donor`, create the migration branch `migrate/v<version>` at the recipient's head,
   then `git merge -s ours --allow-unrelated-histories donor/<ref>`, where `<ref>` is the donor
   branch the recipient was built from. It must contain the site's GitHub default branch
   (`git merge-base --is-ancestor`); stop if it does not. The merge keeps the recipient's files
   exactly and makes the old history its ancestor, so the pull request diff against the default
   branch is the whole migration. Then set `origin` to the backup's `origin` URL and remove the
   `donor` remote. Never push the recipient without this merge: its history would share no
   ancestor with the site's.
5. Rebuild the project's environments: the rename invalidates the virtualenv's absolute entry
   points and pnpm's virtual-store paths, so run `poetry env remove --all && poetry install` and a
   clean `CI=true pnpm install`; neither changes tracked content.
6. Rerun `make check` in the renamed folder. The folder name now matches the donor's, so Docker
   Compose reuses the donor's project name and local database volume: rerun migrations on it, or
   remove only that volume after confirming the backup holds nothing still needed.
7. Prove upstream updates still work: `quickscale status` shows the candidate versions with no
   drift, then run `quickscale update` and confirm it (its only prompt comes before the checks).
   With every module already at the candidate it must pass the local-change, provenance and seal
   checks without a refusal and leave the working tree clean; review any commit it makes. A
   refusal is a stop: fix the history or the tool, never the module tree by hand.

**Exit:** `~/code/<site>` is the recipient on `migrate/v<version>` with the donor's history
merged, its checks green, and `quickscale update` passing; `~/code/<site>-pre-v<release>` is the
untouched donor. **Re-run:** each step checks its own result first (folder names, remote, merge
ancestry); to undo before Phase 5, rename the two folders back. **Who:** agent; the push is
Phase 5.

### Phase 5 — Gated deploy and revert

**Entry:** the swap closed; the maintainer has rehearsed code and data rollback on a
non-production environment. **Do (maintainer):** from the swapped `~/code/<site>` checkout, push
the migration branch, whose diff carries the verified additions, changes and intended deletions
(for example, a root `railway.json`/`railway.toml` stays deleted). Open it as a pull request, get
its review and approval, set the environment the candidate needs (runtime role password and URL,
module keys, storage backend, removal of retired names), and disable the platform's auto-deploy
so the merge does not deploy. An existing service keeps whatever start, pre-deploy and healthcheck
settings were last stored for it, and a push that auto-deploys skips the command that replaces
them: the first deploy to every existing service goes through `quickscale deploy railway`, which
also targets the environment the Railway CLI is linked to, so link it (`railway environment
<name>`) and check the readback's environment ID. Before the first production deploy, list the
production database's `django_migrations` apps and rehearse `migrate` against a copy of it: a
develop database that started empty cannot show a migration history recorded under older app
labels. Configure live email delivery before the first hosted deploy, and set the `django_site`
domain on a fresh database. Before the first deploy to any service, the develop service
included, set every enabled module's vendor credential on that service; a module that requires
another (Forms requires Analytics) needs the required module's key even when its feature stays
off. Adopt the serving-preflight launcher step with a wheel that ships
`quickscale_core.runtime.preflight` and run `quickscale deploy railway` from the fixed CLI that
carries the pre-upload credential refusal; rehearse the production image with `make prod-local`
before every attempt, and let `quickscale deploy railway` name every gap before the upload. Merge the
approved branch, deploy from a clean checkout of that
merged revision with `quickscale deploy railway`; when it prompts for a Config File clear, record
the printed pre-clear path and verified project/environment/service IDs before authorizing the
clear; after it finishes, record the final readback (same-instance IDs, the applied settings, and
the Config File value, including an explicit `None` when no path existed); confirm the running
revision, served pages, login and the agreed journeys; record the tested revert and the data
recovery point.
**Exit:** the maintainer's record in the project's `CUTOVER.md` and the migration ticket.
**Who:** operator only.

### Phase 6 — Data cleanup

**Entry:** a cleanup was named at intake. **Do (maintainer):** approve exact record identifiers and
their cascades, prove recovery from a named artifact on a disposable target, delete the approved
records. **Exit:** the approved records are absent and a named unrelated set is unchanged.
**Who:** operator only.

### Phase 7 — Record and close

Close the migration ticket with the revision, candidate identity, evidence and open leads, keep
live evidence in the project's `CUTOVER.md`, lift any recurring gap into a tool fix, procedure
step or module change (§1 boundary rule), and add a lesson to §6 when the migration changed this
procedure.

### Maintenance route

On a branch of the project: `quickscale update` (module code) or add the module to
`quickscale.yml` and `quickscale apply` (new module); `quickscale manage migrate`; run the
project's tests; set any new module environment variables (see
[module environment](#module-environment-variables)); merge, then deploy through the operator gate.
Fresh current-theme generations render every selected module's pages through Django templates;
verify the module's pages and routes resolve rather than looking for client-side files.

## 4. Slicing, review and tickets

- **One phase, one slice.** A migration ticket lists its phases as slices (a1, a2, b, …). Each
  slice merges when its review is clean; a later slice never holds an earlier one for a
  cumulative review. The roadmap's slice size (about five production files) applies to QuickScale
  fixes; a project port is larger by nature, so split it by phase and by surface (state,
  design, launchers, tests) instead of by file count.
- **A review covers its own slice's delta**, not the cumulative migration range.
- **A port slice does not invent infrastructure.** New test fixtures, database guards, CI jobs or
  scripts are their own slice with their own acceptance. Once one migration has a reviewed shape,
  the next copies it.
- **State the threat model before delivery.** Every migration slice that runs commands against a
  database or a deploy states one line:
  `Threat model: interruption at any step, then a re-run of <slice>; actors are <the slice's
  commands, the project's make targets, hosted CI, …>; out of scope are <caller shells that
  override .env, concurrent local runs, …>.` A review scenario whose actor is not named is a known
  limit, not a blocker; adding an actor is a user decision recorded in the ticket.
- **Review convergence.** A ticket that ends two delivery cycles without a clean round stops for
  the user's keep/defer/drop triage (roadmap rule). Record the triage in the ticket.
  The kept findings get one more cycle; if it also ends unclean, the ticket stops for triage again.
- **Ticket shape.** Scope (route, phases as slices, threat model) · Files · Acceptance per slice ·
  Dependencies (each slice after the previous) · Sizing · Gate (the project's own checks; a
  QuickScale fix reruns the candidate gates).

## 5. Edge cases and variations

Each entry gives the symptom, the handling, and who owns the fix (**QS** = QuickScale code with a
test; **project** = project-owned code; **operator** = a gated human action).

### Source and preflight

- **Donor older than the source window.** Port route (§2). Owner: project.
- **In-window donor refused by preflight.** The refusal names the adoption steps (design layer,
  environment renames, settings reads); do Phase 1. Owner: project.
- **Pre-facade `settings/production.py`.** A recognized inline database/command-selection block
  is rewritten by the tool onto `quickscale_core.runtime.settings.resolve_runtime_database_url`,
  with the media guard read through `allow_local_media(config)`. An unrecognized shape, an extra
  direct `DATABASE_URL` read, or a facade-shaped file still reading literals is refused: adopt the
  facade by hand in the donor. Owner: project.
- **Unsupported launcher forms.** Computed or continued `QS_PRIVILEGED_COMMAND` /
  `QS_NON_DB_COMMAND` values, Docker `ENV` assignments of them, privileged commands that do not
  clear the runtime URL, unguarded `manage.py` calls, or more than one `CMD ["./start.sh"]` are
  refused before mutation. Owner: project.
- **Production revision differs from the local donor.** Stop at intake; the maintainer chooses
  the donor revision. Owner: operator.

### State and apply

- **Intent-less or unfinished `apply-recovery.yml`.** Preserve it, then reconcile through
  `--discard-recovery`. If the ledger predates the loadable format, reconcile a compatibility copy
  and keep the original as evidence. Owner: project, with the copy in the ticket.
- **Module tree embedded but absent from applied state.** It is not applied; preserve and remove
  it so the candidate apply re-embeds it from its sealed tag. Owner: project.
- **Apply refused for an untracked `.quickscale/state.lock`.** Adopt the generated
  `.quickscale/*.lock` ignore. Owner: project.
- **Apply stops at `poetry lock` on old dependency floors.** Adopt the candidate's floors and
  resume; the recorded intent and completed embeds are reused. Owner: project.
- **Unflagged apply refused at the contract-vintage gate.** The project has unadopted contract
  steps; adopt them (Phase 3) and close with an unflagged apply. Owner: project.
- **<a id="sealed-tags-and---split-ref"></a>Sealed tags and `--split-ref`.** `--split-ref`
  resolves remote branches only and refuses a sealed `splits/<module>-module/<version>` tag;
  consume sealed tags through the default version-tag path. Owner: QS (documentation lead).
- **A failed first apply leaves `.quickscale/state.lock` and a Compose `.pending` marker** and the
  retry refuses re-attachment. Keep the evidence, record the startup failure, and escalate. Owner:
  QS (pending lead).
- **Real local edits inside embedded modules.** Re-express in project-owned code or upstream to
  the module; never keep a divergent embedded copy. Owner: project or QS.
- **Promoted but reportless interruption.** Compare the journal's recorded recipient identity,
  staged identity and ownership token with the recipient before any retry. A recipient carrying
  the journal's published ownership marker, or matching the journal's staged identity, is the
  published tree even under a `prepared` journal: preserve it and finish the carry, never rerun
  the iterating tool, which settles the journal and regenerates and promotes another tree. A
  journal-backed rerun applies only on positive evidence the rename did not occur: the staged
  project is still at its recorded path, the recipient still matches the recorded previous
  identity, and no published marker matches the token. A surviving report is evidence, not
  authority to run its rerun action. Only
  when no journal or report survives does the recipient itself identify the state — status
  verifies the candidate modules and a donor-file comparison names missing carries after excluding
  artifacts and deliberately uncarried files — for an idempotent carry and the project checks.
  Any other or ambiguous state stops and preserves the recipient and journal; status proves the
  applied state, not which attempt published. When no recipient survives, rebuild from a
  classified donor copy and verify the wheel hashes and sealed commits before accepting it.
  Owner: project (the reviewed recovery shape).

### Port and configuration

- **Project-owned overrides mask a module fix.** A custom client posting to an old module route,
  overridden module templates, or a seeder that rewrites module data (for example form
  definitions) can hide the candidate's behavior. Prove the effective behavior in Phase 4, not the
  module's own tests. Owner: project.
- **Overlapping URL includes.** A direct third-party include (for example allauth) before the
  module's URLs owns overlapping paths; verify the effective routes after the port. Owner:
  project.
- **A project app the tool cannot carry.** A data migration with a cross-app dependency, or a
  model-less app whose carried migration operations cannot be reproduced, blocks donor preflight;
  run the tool from a classified donor copy without that app, or take the port route, then carry
  the app by hand with its migration and registration recorded in the ticket. Owner: project
  (tool support is a recorded lead).
- **Module coupling in production.** A module that requires another enabled (for example Forms
  requiring Analytics) needs that module's production keys even when its feature stays off.
  Owner: operator.
- **Module enablement.** A module's `enabled` switch is a `quickscale.yml` change plus apply and
  redeploy; it is not an environment variable. Owner: project.
- **Old test settings.** SQLite test settings cannot run module PostgreSQL migration SQL; adopt
  the candidate's PostgreSQL test settings. Owner: project.
- **Retained local database volume.** Apply the generated `db/init.sql` to the existing volume and
  verify the Compose database healthcheck. Owner: project.
- **`.env` versus shell precedence.** Make targets that source `.env` with `set -a` give `.env`
  precedence; Docker Compose gives the shell precedence. Derive a value once (for example the
  database host port) and pass it to every phase, or state that caller shells overriding `.env`
  are out of scope. Owner: project.
- **Runtime URL leaking into privileged or test commands.** Host-run commands read
  `QS_RUNTIME_DB_URL` from `.env` through decouple. Every migrate, seed, test and test-server
  command must clear it explicitly, including servers a test runner starts as child processes.
  Owner: project.
- **Writable browser checks.** Browser tests that write data must run against a disposable
  database the setup proves is disposable, and every entry point (full, scoped, direct and CI)
  must share one fixture: a direct invocation is refused, and the test server binds the verified
  `DATABASE_URL` and clears any inherited `QS_RUNTIME_DB_URL`. The reviewed v0.90 shape uses an
  `*_e2e` database name, a fixture guard on the seed path, fixed fixture ports and positive
  identification of only its own stale listeners. Owner: project (copy a reviewed shape, §4).
- **Deploy configuration as code.** Remove `railway.json`/`railway.toml`;
  `quickscale deploy railway` applies the contract's settings through the API and clears the
  Config File path. Owner: project + operator.
- **Restore without Backups.** With no Backups module selected there is no supported restore
  route; stop until the operator chooses one. Owner: operator.
- **Restore target without the runtime role.** A fresh restore target has no runtime role;
  `predeploy.sh` needs `QS_RUNTIME_DB_PASSWORD` to create or update it. Set it before the drill.
  Owner: operator.

### Host environment

- **Donor and recipient share container names.** Both generated stacks name their containers
  from the same site prefix (`QS_RESOURCE_PREFIX`, defaulting to the slug), so run only one of
  the two local stacks at a time. Their volumes differ while the folder names differ, because
  Compose names the project after the folder; the swap's folder rename hands the recipient the
  donor's volume.
- **Docker Compose older than 2.24.4.** The verification run's `!override` port publication
  needs 2.24.4 or later; check `docker compose version`.
- **Docker Hub IPv6 pulls fail** (`network is unreachable`) on hosts without an IPv6 route;
  pull over IPv4.
- **Host-run tests need a PostgreSQL 18 service and a database-creating role.** Host-run
  `poetry run pytest` reads the recipient `.env`, needs a PostgreSQL 18 service on
  `localhost:5432`, and runs with the generated `make test-backend` allowance. Export
  `QS_RUNTIME_DB_URL=` so the test database is created through the superuser `DATABASE_URL`, with
  `QS_ALLOW_BYPASSRLS=1` as `make test-backend` sets it.

### Troubleshooting

- `quickscale apply` reports "module already embedded": the module is in `modules/` but missing
  from `quickscale.yml`; add it and rerun apply.
- `quickscale update` reports conflicts in `modules/<name>/`: local edits exist; stash or commit,
  and contribute them with `quickscale push --module <name>`.
- The frontend build fails after the tool's copies: a copied file imports something the recipient
  lacks; copy only that file from the donor.
- `tomli_w` is missing: `pip install tomli-w`, or sync the `pyproject.toml` path dependencies by
  hand (add the donor's missing path dependencies whose targets exist, keep the recipient's other
  versions and pytest block).
- A module page returns 404 in production: confirm `quickscale apply` regenerated
  `urls_modules.py`, then redeploy.
- A new module's admin section is missing after deploy: migrations did not run; check the
  pre-deploy logs.
- The Dockerfile's PostgreSQL client step fails: the base image must be the explicit
  `-bookworm` variant.
- The `django-markdownx` import fails at startup: the blog module requires it; confirm the fresh
  scaffold includes it before rerunning `poetry lock && poetry install`.
- A formatter rewrote `settings/modules.py` or `urls_modules.py` into managed-file drift: exclude
  both from the project's Ruff and format configuration and pass `--force-exclude` in pre-commit.
- The deploy refuses with a missing vendor credential: set it on the service, the develop service
  included, before retrying; the refusal names every gap.

### Module environment variables

Set before the first migrated deploy, for the modules the project selects:

- **storage** — the S3/R2 variables in [Railway operations](../deployment/railway-operations.md#media-storage-on-railway).
- **notifications** — `RESEND_API_KEY` and `QS_NOTIFICATIONS_WEBHOOK_SECRET` (one per
  environment); delete old `EMAIL_*` and `DEFAULT_FROM_EMAIL`; remove a rehearsal environment's
  Resend endpoint once production is live.
- **analytics** — a non-empty PostHog key wherever another enabled module requires Analytics.
- **backups** — none for local backups; remote targets through the BackupPolicy admin.
- **social** — none; configure links and embeds in the admin.

## 6. Lessons learned

One entry per lesson, newest first: the lesson, its evidence (the migration it came from), and the step
it changed. A lesson that changes no step stays a pending lead in the roadmap instead.

- **2026-12-07 — Production's migration history can predate the module labels.** The first
  experto production deploy failed in pre-deploy with `InconsistentMigrationHistory`
  (`account.0001_initial` before `quickscale_auth.0001_initial`): the pre-0.88 database recorded
  `quickscale_modules_auth`, `_blog` and `_forms`, while develop had started empty and passed. The
  site's data was small, so it was exported and the schema rebuilt. Changed: Phase 5 inspects the
  production `django_migrations` apps and rehearses `migrate` on a production copy; checklist.
  (found in the v0.90 experto-ai-web migration)

- **2026-12-07 — An existing service keeps its stored settings until the deploy command runs.**
  A develop push auto-deployed without `quickscale deploy railway` and returned 502 because the
  service still had an old manual `startCommand=./predeploy.sh`; production read the deleted
  `railway.json` and stored empty settings, with a `main` trigger. The deploy command ran first
  and the branch was pushed after it. Changed: Phase 5 first deploy per service, linked
  environment check; checklist. (found in the v0.90 experto-ai-web migration)

- **2026-12-07 — Hosted logs need live email delivery.** With the console email backend, Django's
  error reports and every notification went to stdout and hit Railway's 500 logs/sec limit on
  develop. QuickScale stopped sending error mail through the console backend; the site configured
  Resend in `quickscale.yml` and applied it. Changed: Phase 5 environment. (found in the v0.90
  experto-ai-web migration)

- **2026-12-07 — A fresh database serves `example.com` URLs.** Django's `sites` migration seeds
  `example.com`, which the sitemap and allauth mail use; the old experto database had the same
  value. Changed: Phase 5 sets the `django_site` domain, then restarts to clear the per-process
  Site cache. (found in the v0.90 experto-ai-web migration)

- **2026-12-07 — The v0.90 site lessons become one checklist.** The experto port, its follow-up
  and the candidate rehearsal taught checks that lived in migration records; every insight now
  sits in one checklist with the phase that applies it. Changed: §9 experto-ai-web lessons
  checklist; the phases and edge cases its items name. (found in the v0.90 migrations)

- **2026-12-07 — Deploy readiness precedes the first upload.** A develop-service deploy
  crash-looped on an empty Analytics key: the deploy now refuses before the upload and names
  every missing vendor credential, the generated pre-deploy runs the core serving preflight, and
  `make prod-local` rehearses the production image locally. Changed: Phase 4 production-image
  rehearsal; Phase 5 environment and preflight; §5 troubleshooting. (found in the v0.90
  experto-ai-web migration)

- **2026-12-06 — The swap's folder rename invalidates dependency paths.** The renamed recipient
  needed a rebuilt Poetry environment and a clean pnpm install because the virtualenv and pnpm's
  virtual store hold absolute paths; `quickscale update` then committed only state timestamps.
  Changed: the swap step that rebuilds the environments. (found in the v0.90 experto-ai-web
  migration)

- **2026-12-05 — A promoted recipient is recovered from its own state.** A reportless interruption
  after promotion was identified from status and a donor-file comparison, then finished with an
  idempotent carry and the project checks; rerunning the iterating tool would have regenerated the
  recipient. Changed: Phase 3 post-promotion interruption; §5. (found in the v0.90
  experto-ai-web migration)

- **2026-12-05 — The tool refuses some project apps.** A data migration with a cross-app
  dependency and an app with no models are refused, so the app is carried by hand with its
  migration and registration recorded. Changed: Phase 3; §5. (found in the v0.90 experto-ai-web
  migration)

- **2026-12-05 — Managed wiring stays out of project formatters.** A project lint run can format
  the generated `settings/modules.py` and `urls_modules.py` into managed-file drift; the generated
  project excludes both from Ruff and passes `--force-exclude` in pre-commit. Changed: Phase 3;
  §5 troubleshooting. (found in the v0.90 experto-ai-web migration)

- **2026-12-05 — Project-owned navigation can bypass module enablement.** The experto port's
  navigation and SPA flags hard-coded a module's links regardless of its `enabled` switch; module
  state comes from `enabled_modules`, never `INSTALLED_APPS`. Changed: §5; §9. (found in the v0.90
  experto-ai-web migration)

- **2026-12-05 — A shared token is not a shared look.** The port kept its marketing SPA with its
  own header and footer, so shared design tokens did not produce one look; every public page moves
  to the kit templates. Changed: Phase 4 parity; §9. (found in the v0.90 experto-ai-web migration)

- **2026-12-05 — Migrate into a fresh recipient, then swap folders.** One port ran in place on a
  branch of the site's checkout while the tool route built a fresh project, so the two routes
  ended in different shapes and the in-place port had no clean rollback folder. Moving the
  donor's `.git` into a fresh project would also drop the subtree commits `quickscale update`
  reads to prove module versions. Changed: §1 always a fresh recipient; the swap after Phase 4
  (backup folder, histories merged from the backup, update check); Phase 5 deploys from the swapped checkout.
  (user decision, from the v0.90 experto-ai-web migration)

- **2026-12-05 — A manual visual check stalls the delivery queue.** A port left the comparison
  with the live site to the maintainer as screenshot pairs, which blocked every later slice until
  a person reviewed them. An earlier tool-route migration had already run the same comparison as
  an automated Playwright harness. Changed: Phase 4 browser parity with the live site, run by the
  agent; the maintainer decides only the differences it hands back. (found in the v0.90 migrations)
- **2026-12-04 — An oversized port slice never converged.** One port slice of 12 commits and 182
  files, reviewed as one cumulative range, ended two cycles without a clean round. Changed: §4
  one phase per slice, review the slice's own delta. (found in the v0.90 experto-ai-web migration)
- **2026-12-04 — Infrastructure invented inside a port feeds the review loop.** All four final
  blockers were in a browser-test database guard the port built on its own, and each fix drew a
  finding about the fix. Changed: §4 a port slice does not invent infrastructure; §5 writable
  browser checks. (found in the v0.90 experto-ai-web migration)
- **2026-12-04 — Unstated actors let review widen scope each round.** Findings about caller
  shells and direct invocations blocked because no threat model bounded them. Changed: §4 state
  the threat model before delivery. (found in the v0.90 experto-ai-web migration; same pattern in the v0.90 candidate quality check's 2026-11-30 triage)
- **2026-12-04 — A recovery ledger is not applied state.** An intent-less ledger and an embedded
  but unapplied module tree disagreed with state, lock and manifest. Changed: Phase 2 preserve,
  reconcile, re-embed from sealed tags. (found in the v0.90 experto-ai-web migration)
- **2026-11 — The local donor is not production.** A site's local `main` carried changes
  production did not run. Changed: Phase 0 records the production revision. (found in the v0.90
  intake)
- **2026-10 — Recurring gaps belong in code.** The first tool-route iterations' recurring gaps
  (pre-facade settings, carried migration operations, CI/runtime environment inheritance, carried
  symbols, package-root modules) became tool behavior; one-off surfaces stayed in the prompt.
  Changed: §1 boundary rule.

## 7. Migration records

A migration's working record lives in its own git history, the project's `CUTOVER.md` (live
evidence) and its roadmap ticket (candidate revision, wheels, seals, deploy evidence and open
leads). Completed records are not kept in the repository: their lessons go to §6 and §9, and their
still-needed handoff facts go to the owning ticket. The gap ledger below is used while a tool-route
migration runs; closed rows are deleted and their evidence lives in git history.

### Gap ledger

A tool-route migration lists every gap an iteration finds in its record; a row closes only on the
evidence it names, and the final iteration runs with every row closed. Closed rows are deleted;
their evidence lives in git history.

| ID | Found in iteration | Gap | Kind | Resolution | Evidence | Status |
|---|---|---|---|---|---|---|

- **ID** — `G-NNN`, never reused within the record.
- **Kind** — `tool fix`, `procedure step`, `project decision` or `upstream to module`.
- **Evidence** — a test, commit or iteration whose check shows the gap gone. A masked screenshot
  region or an adapted or excluded donor test is a `project decision` that says why.

## 8. Count to watch

The adoption steps a project must take per release, measured from
`quickscale_core/src/quickscale_core/data/project_contract.yml` (top-level `steps` and their
nested `adoption_steps`), are the work the tool and this procedure have not absorbed. The measured
count was **186 steps / 343 sub-steps** on 2026-12-04 (the v0.90 candidate). The target is zero:
each recurring manual step becomes tool behavior or a generated default. Record the count, its date and the counting method
with each release.


## 9. Checklists

### Initial catch-up checklist

```
[ ] DONOR (~/code/<site>) and RECIPIENT (~/code/<site>-v<release>) paths confirmed
[ ] Fresh recipient generated from the candidate; the donor stays read-only
[ ] Local smoke-test completed — existing pages intact and new module pages work
[ ] Browser parity harness run against the live site; every unexpected difference fixed, every remaining one accepted by the maintainer and recorded
[ ] Phase 4 approved by the maintainer
[ ] Swap done: donor renamed to ~/code/<site>-pre-v<release> (untouched backup); recipient renamed to ~/code/<site>; donor history fetched from the backup and merged with `-s ours --allow-unrelated-histories` on migrate/v<version>; origin set to the site's repository; make check green
[ ] After the swap, `quickscale status` shows no drift and `quickscale update` passes its local-change, provenance and seal checks with a clean tree
[ ] Module env vars set in Railway (storage, notifications if added)
[ ] When the deploy prompts for a Config File clear, recorded the printed pre-clear path and verified project/environment/service IDs before authorizing it
[ ] Migration branch reviewed and approved; merged with auto-deploy disabled; the deploy ran from a clean checkout of the merged revision through the operator-gated `quickscale deploy railway` and was confirmed
[ ] Recorded the final deploy readback: same-instance IDs, the applied settings, and the Config File value (`None` when no path existed)
[ ] Migrations visible in Railway logs
[ ] Production smoke-test passed
```

### Experto-ai-web lessons checklist

Apply this checklist during Phase 3 and later phases, and mark each item applied or not applicable
with the reason.

```
[ ] Module state comes from `enabled_modules`, never `INSTALLED_APPS`: project-owned navigation, SPA configuration flags and sitemaps can hard-code a module's links and ignore its `enabled` switch (Phase 3 port; Phase 4 parity).
[ ] Every public page renders as a Django template on the kit under one project-owned header and footer; a shared design token is not a shared look, and a retained marketing SPA with its own header and footer does not qualify (Phase 3; Phase 4 parity; experto's prompt-driven port kept a marketing SPA, bap-web plans none).
[ ] Browser parity with the live site ran before the deploy, because the local proof checks behavior only, and every unexpected difference is fixed or accepted by the maintainer (Phase 4).
[ ] A project selecting Forms has a non-empty PostHog key in production, because Forms requires Analytics enabled at this candidate (Phase 4; Phase 5 environment review).
[ ] A module's `enabled` switch is a `quickscale.yml` change plus apply and redeploy, not an environment variable (Phase 3; Maintenance route).
[ ] Sealed module tags use the default version-tag path; `--split-ref` resolves remote branches only and refuses a sealed tag (§5 sealed tags).
[ ] One host-port value reaches every phase: a shell export wins for Compose while `.env` wins for host make targets; derive the value once or record caller shells as out of scope (§5 `.env` precedence; Phase 4).
[ ] Writable browser checks use one reviewed disposable-database fixture for every entry point (full, scoped, direct and CI): an `*_e2e` database, a fixture guard on the seed path, fixed fixture ports, the Django child bound to the verified `DATABASE_URL` with any inherited `QS_RUNTIME_DB_URL` cleared, and positive identification of only its own stale listeners (Phase 4; §5 writable browser checks).
[ ] Every migration builds a fresh recipient and ends with the swap; no in-place port (§1; swap).
[ ] Before the first deploy to any Railway service, the develop service included, every enabled module's vendor credential is set on that service; adopt the serving-preflight launcher step with a wheel that ships `quickscale_core.runtime.preflight` and run `quickscale deploy railway` from the CLI that carries the pre-upload credential refusal, so it names every gap before the upload (Phase 5).
[ ] `make prod-local` built the production image and required `/ready/` 200 before each deploy attempt, and its downstream-site re-entry note brought any QuickScale fix into the site (Phase 4; Phase 5).
[ ] A fresh restore target has `QS_RUNTIME_DB_PASSWORD` so `predeploy.sh` can create or update the runtime role (§5 restore target; Phase 4).
[ ] A project app the tool refuses (a data migration with a cross-app dependency, or a model-less app whose carried migration operations cannot be reproduced) blocks donor preflight: the tool runs from a classified donor copy without that app, or the port route runs, and the app is carried by hand with its migration and registration recorded (Phase 3; §5).
[ ] The project's lint and format hooks exclude the managed `settings/modules.py` and `urls_modules.py` and pass `--force-exclude`, so formatting cannot turn managed wiring into drift (Phase 3; §5 troubleshooting).
[ ] A tool run interrupted after promotion compares the journal's recorded recipient identity, staged identity and ownership token with the recipient before any retry: a recipient carrying the journal's published ownership marker, or matching the journal's staged identity, is the published tree even under a `prepared` journal and is preserved and finished by hand, never rerun; a journal-backed rerun applies only on positive evidence the rename did not occur (the staged project is still at its recorded path, the recipient still matches the recorded previous identity, and no published marker matches the token); a surviving report is evidence, not authority to run its rerun action; no journal or report means independent recipient identification; any other or ambiguous state stops and preserves the evidence; status proves the applied state, not which attempt published; and a rebuild when no recipient survives starts from a classified donor copy with the wheel hashes and sealed commits verified (Phase 3 post-promotion interruption).
[ ] The swap's folder rename rebuilds the project's dependency environments (a clean Poetry environment and pnpm install), because virtualenv entry points and pnpm's virtual store hold absolute paths (swap).
[ ] Before the first production deploy, the production `django_migrations` apps were listed and `migrate` rehearsed on a production copy; a history under older app labels (pre-0.88 `quickscale_modules_<name>`) needs a planned route (data carry or fresh schema) before cutover, because an empty develop database cannot reveal it (Phase 5).
[ ] The first deploy to every existing Railway service ran through `quickscale deploy railway` with the CLI linked to that environment and the readback's environment ID checked; the branch was pushed only after, or with auto-deploy off (Phase 5).
[ ] Live email delivery was configured before the first hosted deploy, and the `django_site` domain set on a fresh database (Phase 5).
[ ] The recipient keeps the donor's test suite shape; generated scaffold tests absent from the donor are recorded and reconciled rather than silently dropped (Phase 4; §4).
```
### Ongoing maintenance checklist

```
[ ] Branch created
[ ] quickscale update ran (for module code updates)
[ ] quickscale apply ran (for new module additions)
[ ] quickscale manage migrate ran
[ ] The installed modules' pages and routes resolve through the project's Django templates; the retired SPA client files are absent by design, so do not reconcile them as missing
[ ] pytest passes; pnpm test passes
[ ] Env vars set in Railway for any new modules
[ ] Merged to main; Railway deployment confirmed
```
