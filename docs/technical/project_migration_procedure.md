# Project Migration Procedure (Authoritative)

> **Related docs**: [decisions.md](./decisions.md) | [generated_file_ownership.md](./generated_file_ownership.md) | [publish_procedure.md](./publish_procedure.md) | [railway-operations.md](../deployment/railway-operations.md)

Moves a QuickScale-generated project onto a newer QuickScale release. **MUST** marks a binding
rule; numbered lists run in order; every phase ends with its evidence in the migration ticket. A
migration's own record (revisions, commands, results) lives in its git history, the project's
`CUTOVER.md` and its roadmap ticket, never here. [decisions.md](./decisions.md) is the tie-breaker.

**Terms**

- **Donor** — the existing project, `~/code/<site>`. Changes only as §1 allows.
- **Recipient** — a fresh project generated from the candidate in `~/code/<site>-v<release>`
  (e.g. `~/code/bap-web-v0.90`). Receives the migration on every route except Maintenance.
- **Candidate** — the QuickScale revision, wheels and sealed module refs being targeted.
- **`<release>`** — the target minor (`0.90`). **`<version>`** — the full version, used in the
  branch name `migrate/v0.90.0`.
- **Swap** — after Phase 4, the recipient takes the donor's folder; the donor becomes the backup.

## 1. Binding rules

- **Always a fresh recipient.** Tool and Port routes MUST build a new project from the candidate
  and carry the donor's project-owned code into it. MUST NOT migrate in place on a branch of the
  donor. The donor only receives Phase 1 adoption commits, Phase 2 evidence copies and (Tool
  route) Phase 2 reconciliation.
- **Swap, then upkeep.** After Phase 4 approval the recipient replaces the donor through the
  [swap](#swap--after-phase-4). Afterwards `quickscale update` and `quickscale apply` MUST work on
  it, and module-only releases use the [Maintenance route](#maintenance-route) in place.
- **Tool first, prompt for the rest.** The `website_migration` tool MUST do the deterministic
  work: classification, identity reconciliation, file copies, project app carry, dependency
  merges, design port, local verification stack. It writes every unresolved gap into the
  recipient's `MIGRATION_PROMPT.md` (action slug, detail, paths, governing rule). The
  prompt-driven port closes only those gaps.
- **The prompt format is versioned.** `MIGRATION_PROMPT.md` MUST name `HANDOFF_PROMPT_VERSION`
  (owner `quickscale_devtools/.../handoff_prompt.py`; golden snapshot
  `quickscale_cli/tests/fixtures/handoff_prompt.md`). `MIGRATION_PROMPT.md` and `CUTOVER.md` live
  only in the recipient, never in this repository.
- **Triage module divergence.** The tool's divergence list holds both stale copies and real local
  edits. Each real edit MUST be upstreamed to the module or re-expressed in project-owned code.
  Never keep a divergent embedded copy.
- **Boundary rule: recurring gaps go into code.** A gap seen in more than one migration MUST
  become a `tool fix`, a `procedure step` or an `upstream to module` change. A one-off stays a
  `project decision`.
- **Fix QuickScale, not generated output.** A fault in generated or managed output MUST be fixed
  in QuickScale with a test, then the candidate's release gates rerun. The project changes only
  project-owned code ([ownership rules](generated_file_ownership.md#rules)).
- **Re-measure.** A local checkout is not deployed state, and a written claim is not a
  measurement. Every phase re-measures what it depends on.
- **Operator gates.** Push, tag push, deploy, platform setting change, restore, deletion and
  package upload are human actions. Agents prepare, rehearse on local fixtures and record; they
  MUST NOT act on live services
  ([external verification scope](decisions-upgrades.md#beta-site-external-verification-scope)).
- **Never copy** `.git`, `media/`, `.env`, `poetry.lock`, secrets or an unfinished recovery
  ledger between projects or into a fixture. Histories join only through the swap's fetch and
  merge.
- **Preserve before reconcile.** Before discarding, replacing or reconciling a state file,
  ledger, embedded module tree or data, keep a byte-for-byte copy and name it in the ticket. Never
  delete the only recoverable copy.
- **Revocation trigger.** A second long-lived project or a template security fix MUST end the
  two-stage split (tool, then prompt): security fixes ship in generator or tool code, never in a
  prompt a port can skip.
- **Lessons change steps.** When a migration teaches something, it MUST edit the step and the
  checklist here. The story goes in the commit and the ticket, not in this document. A lesson that changes
  no step is a roadmap lead.

## 2. Choose the route

Run [Phase 0](#phase-0--intake) first, then take the first match:

1. **Maintenance**: the donor is already on the previous release and only module code, the
   module set, or in-place PostHog adoption and Vite floor refresh (SDK refresh, analytics cutover, and Vite floor, including a zero-module project) changes. Follow the
   [Maintenance route](#maintenance-route). No recipient, no swap.
2. **Tool**: the donor's generator version is inside the source window
   (`quickscale_devtools/src/quickscale_devtools/website_migration/source_versions.py`: the
   running release and the two preceding minors) **and** the preflight accepts it. Run
   `make website-migrate-iterate` (it generates the recipient from the donor's `quickscale.yml`),
   or `make website-migrate-fresh` into a recipient already built with `quickscale plan` +
   `quickscale apply`.
3. **Donor adoption, then Tool**: inside the window, but the preflight refuses (Tailwind 3 design
   layer, retired environment names, package-owned settings read by the project, unrecognized
   settings shape). Do [Phase 1](#phase-1--donor-adoption), then the Tool route.
4. **Port**: older than the window (no `quickscale-core`/UI pin, old Python constraint, no
   `predeploy.sh`, …). Do [Phase 2](#phase-2--state-reconciliation-and-apply) in a fresh
   recipient, then the prompt-driven port.

Routes 2–4 end with the swap. Data cleanup is never part of a route
([Phase 6](#phase-6--data-cleanup)). Each release moves the source window forward one minor, and
`make check-website-migration-smoke` proves the new window before release.

## 3. Phases

Order: 0 Intake → 1 Donor adoption → 2 State reconciliation → 3 Tool run or port → 4 Local proof
→ Swap → 5 Deploy → 6 Data cleanup → 7 Close. Each phase is one delivery slice (§4).

### Phase 0 — Intake

**Who:** agent, read-only, repeatable.
**Entry:** a candidate exists. Unpublished: the stamped revision, local wheels and sealed refs from
[publish procedure](publish_procedure.md) Phases 1–5. Published: the released packages.

Record from the files, not from memory:

- donor revision and working-tree state, and the revision **production runs**. If local `main`
  differs from production, stop: the maintainer picks the donor revision;
- generator version, Python constraint, `quickscale-core`/UI pins, theme;
- module sets and versions in `quickscale.yml`, `.quickscale/state.yml`, `pyproject.toml` and
  `poetry.lock`, plus every disagreement; any `.quickscale/apply-recovery.yml`;
- embedded module trees and their divergence from the candidate;
- project apps beside `manage.py` and their migrations (data, `RunSQL`, `RunPython`);
- project overrides of packaged templates, clients that call module endpoints, commands that
  rewrite module data (seeders, importers);
- `start.sh`, `predeploy.sh`, `Dockerfile`, `railway.json`/`railway.toml`, health and readiness
  paths;
- environment variable names the project reads, including retired ones;
- the project's test, browser and CI setup, and which commands write to a database;
- data cleanup needs.

**Exit:** the route and the phase list are in the ticket; every disagreement is resolved or
recorded as a named stop.

### Phase 1 — Donor adoption

**Who:** agent; deploying the adopted donor is an operator gate.
**Entry:** Tool route; the preflight refused the donor and named the adoption steps.

1. Adopt exactly the named steps in the donor's repository, nothing else.
2. Rerun the preflight with `DRY_RUN=1`.

**Exit:** the preflight accepts and the donor's own checks pass. Merge.

### Phase 2 — State reconciliation and apply

**Who:** agent, local fixtures only.
**Entry:** Port route, or intake found recovery ledgers, unapplied embedded trees or disagreeing
module sets.
**Where:** Tool route: steps 1–2 in the donor, so the tool reads a consistent donor. Port route:
the donor is read-only. Preserve its ledgers and trees as evidence, generate the recipient
(`quickscale plan` with the donor's identity and the expanded module set, then `quickscale apply`
from the sealed refs) and run steps 3–4 there.

1. Preserve the evidence, then reconcile an unfinished or intent-less recovery ledger with
   `quickscale apply --discard-recovery`. A ledger is not proof of applied state. If the ledger
   predates the loadable format, reconcile a compatibility copy and keep the original.
2. An embedded module tree absent from applied state is not applied: preserve it, then remove it
   so the candidate apply re-embeds it from its sealed tag.
3. Expand the desired module set to the candidate's required modules.
4. Apply from the sealed refs through the default version-tag path (see
   [sealed tags](#sealed-tags-and---split-ref)). Adopt the dependency floors and generated ignores
   the apply asks for, then resume with the recorded intent.

**Exit:** `quickscale status` shows the expected modules at the candidate version with no drift;
installed wheel hashes and applied module commits equal the candidate's; migrations,
`migrate --check` and `manage.py check` pass on a fresh local database; new module routes answer.
If an unflagged apply stops at the contract-vintage gate, the adoption steps it names are Phase 3
work.
**Re-run:** `quickscale apply` resumes its recorded intent. Never reconcile a ledger twice
without a fresh copy of it.

### Phase 3 — Tool run or port

**Who:** agent.

#### Tool route

Commands. `DONOR` and `RECIPIENT` are always explicit absolute paths:

- `make website-migrate-fresh DONOR=<abs> RECIPIENT=<abs>` migrates into a recipient already built
  with `quickscale plan` + `quickscale apply`. `DRY_RUN=1` plans without mutating.
- `make website-migrate-iterate DONOR=<abs> RECIPIENT=<abs>` regenerates the recipient from the
  donor's `quickscale.yml` and runs one iteration. `BASELINE=1` migrates an existing clean applied
  recipient in place as a reviewable diff.
- Always pass `REPORT=/abs/path/migration-report.json` (the tool's `--report-path`), outside the
  recipient and the promotion paths. The tool refuses a path inside them.
- Before either command, reconcile the analytics host the current release requires: the
  iterate tool validates the donor's `quickscale.yml` before generating, so when analytics
  is enabled set `modules.analytics.posthog_host` there first (when it is disabled, remove
  an obsolete host the current manifest refuses or retain a valid one) and remove any
  `posthog_host_env_var` option (the retired YAML key refuses validation wherever it
  remains), then follow the `posthog-csp-from-configured-host` adoption step in
  `project_contract.yml` on the recipient. An enabled donor that relied on the retired
  `POSTHOG_HOST` environment override or the former US-host default fails that validation
  until its host is explicit and the retired key is gone.

Before the candidate is published:

1. `make install`.
2. `export QS_LOCAL_WHEELHOUSE="$(readlink -f ~/.local/share/quickscale/current)/quickscale_wheels"`
   so the unreleased core pin resolves in the steps below.
3. Create a **local-only** version tag. Never push it: a pushed version tag starts publication.
4. `make publish-modules`.
5. Apply with `--split-refs-from-branches`.

After sealing, drop the branch overrides and use the sealed refs. After publication, repin to the
released packages.

Iteration loop:

- Never hand-edit the recipient between iterations. Each gap goes to the
  [gap ledger](#6-gap-ledger), gets fixed in QuickScale, and the next iteration picks up the fix.
- After a tool, generator, theme or CLI fix, run `make install`. After a module fix, commit,
  re-point the local tag and run `make publish-modules`.
- An interrupted run: [recover an interrupted run](#partial-run-continuation-agent) and follow
  its cases; never rerun earlier mutations except the wholesale replay its same-command case admits.
- Only a run that completed its verification stack writes `MIGRATION_PROMPT.md`. Work its items
  as in the port route below.
- A project app the tool refuses (a donor migration it cannot carry safely, or a model delta
  needing a manual decision such as a rename or a non-null field without a default): run the
  tool from a classified donor copy without that app, or take the Port route, then carry the app
  by hand and record its carried migrations, any delta migration, registration and URL mount in
  the ticket. A cross-app dependency in a donor migration alone never refuses: a resolvable
  edge, including a swappable edge, carries with the file, while an edge that does not
  resolve in the recipient's migration inventory (including a swappable edge whose
  configured target app is not installed there) refuses before `makemigrations`.
- Keep the managed `<pkg>/settings/modules.py` and `<pkg>/urls_modules.py` out of the project's
  lint and format hooks, with pre-commit `--force-exclude`. Otherwise a formatter turns managed
  wiring into drift.

Runtime sources in the fresh-first workflow: `settings/production.py` comes from the donor;
`start.sh` and `Dockerfile` come from the recipient. The compatibility preflight keeps the donor's
precedence.

<a id="fresh-first-file-classification"></a>
#### File classification

Before any mutation the tool classifies every donor file as generated-untouched,
generated-customized, project-owned, module-edited or build artifact. A file that fits no class
blocks the run and is named in the report.

| File | Disposition |
|---|---|
| `Dockerfile`, `docker-compose.yml`, `.pre-commit-config.yaml` | keep recipient's |
| `start.sh` | keep recipient's; identity reconciliation fixes package refs. It strips the superuser and backup database URLs and runs no schema work |
| `predeploy.sh` | keep recipient's; it provisions the runtime role and runs migrations and the cache table (Railway pre-deploy command) |
| `frontend/vite.config.ts`, `tsconfig*.json`, `frontend/src/components/kit/` | keep recipient's |
| `quickscale.yml`, `modules/` | keep recipient's (already target modules) |
| `<pkg>/settings/modules.py`, `<pkg>/urls_modules.py` | keep recipient's (generated) |
| `<pkg>/settings/base.py`, `local.py` | keep recipient's |
| `.quickscale/state.yml` | keep recipient's; reconcile project identity and package-prefixed managed-file keys under the state lock |
| `pyproject.toml` | keep recipient's; add the donor's missing path deps |
| `frontend/package.json` | keep recipient's identity and scripts; merge donor-only deps; report each version conflict and keep the recipient's version |
| `<pkg>/urls.py`, `views.py`, `middleware.py`, `sitemaps.py`, `context_processors.py` | copy from donor |
| `<pkg>/settings/production.py` | copy from donor |
| `frontend/src/assets/`, `data/`, `types/`, `stores/` | copy from donor |
| `<project app>/` (beside `manage.py`) | copy from donor; when the donor app declares migrations, carry those files byte for byte (names, dependencies, operations) and let `makemigrations` add only a delta for model changes; apps without donor migrations keep regeneration; register in `settings/base.py`; mount its `urls.py` in `<pkg>/urls.py`; run `makemigrations` before `migrate` |
| `railway.json`, `railway.toml` | delete from recipient (see [Railway service settings](../deployment/railway-config-as-code.md)) |
| `media/`, `.env`, `poetry.lock` | never copy; the recipient's `.env` gets identity-only reconciliation for local verification and stays untracked |

Legacy React SPA donors only (the current theme emits Django templates and none of these files):
`frontend/src/hooks/useModules.ts`, `main.tsx`, scaffold pages and `components/ui/` keep the
recipient's copy when present. `App.tsx`, custom pages and custom component directories (all
except `kit` and `ui`) are copied from the donor, and the port then replaces them with project
templates. A customized `main.tsx` must be compared and reviewed by hand.

#### Port route

1. In the recipient Phase 2 generated, carry the donor's project-owned code (per the table) until
   an unflagged `quickscale apply` reports "Configuration matches applied state".
2. Port that code to the candidate's shapes: design layer, module client routes, launchers and
   readiness, test settings, CI, Compose and Dockerfile managed regions, deploy configuration.
3. Re-express real module edits in project-owned code.
4. Remove `railway.json`/`railway.toml`.

Port rules (both routes):

- Module state comes from `enabled_modules`, never `INSTALLED_APPS`. Navigation, SPA flags and
  sitemaps must not hard-code a disabled module's links.
- A module's `enabled` switch is a `quickscale.yml` change plus apply and redeploy, not an
  environment variable.
- Every public page is a Django template on the kit, under one project-owned header and footer.
  Keeping a marketing SPA with its own header and footer does not count, and neither does sharing
  design tokens with one.
- Keep the donor's test suite shape. Generated scaffold tests the donor lacks are recorded and
  reconciled, never silently dropped.
- Adopt the candidate's PostgreSQL test settings: SQLite cannot run module migration SQL.

**Exit:** the project's own checks pass against the exact candidate pins and refs; the contract
reports every step satisfied.

<a id="partial-run-continuation-agent"></a>
#### Recover an interrupted run

Use the given `DONOR` and `RECIPIENT` as authoritative; never infer roles from folder names. Never
rerun an earlier destructive step except the wholesale replay the cases below admit. The tool owns the phase order: resume from its report instead
of re-deriving phases.

1. **Promotion journal present (iterate run).** Compare the journal's recorded recipient identity,
   staged identity and ownership token with the recipient:
   - The recipient carries the journal's published ownership marker, **or** its stable identity
     equals the staged identity: this is the published tree, even if the journal says `prepared`
     (the rename happens before the `published` write). Preserve the tree and the journal and
     stop and escalate: no shipped guarded continuation accepts a journaled recipient today, so
     there is no executable lock-held path that may migrate it — do not hand-migrate it and
     never remove the journal to bypass the shipped continuation's refusal.
     **Never rerun iterate**: it would regenerate and promote another tree.
   - The staged project is still at its recorded path **and** the recipient matches the recorded
     previous identity **and** no published marker matches the token: rerun the same iterate
     command. Journal recovery restores or cleans up, then regenerates.
   - Anything else, or unclear: stop, preserve the recipient and the journal, escalate.
2. **Report present, no journal.** Resume from the report's last completed step
   (`completed_steps`, `skipped_steps`, `changed_files`, `pending_manual_actions`), and from
   `MIGRATION_PROMPT.md` after a completed run. A report is evidence, not permission to run its
   rerun action when publication is proved or unclear. For an in-place interrupted run whose
   bare retry refuses at the clean-tree guard (tracked writes landed), resume
   through the shipped manual continuation first: its lock-held source and migration
   completeness proofs are a prerequisite to any resumed verification or project checks, and
   the report's `changed_files` name the writes already made — preserve that evidence.
   An untracked-only interruption keeps the case 6 same-command retry instead.
3. **No journal, no report.** Identify the recipient from itself: `quickscale status` verifies the
   candidate modules (it proves applied state, not which attempt published), and a diff of the
   donor's tracked files against the recipient's working tree, excluding build artifacts and
   deliberately uncarried files, names the missing carries. Before finishing by hand or running
   project checks on an in-place recipient whose bare retry refuses (tracked writes landed),
   run the shipped manual continuation: its lock-held
   proofs refuse incomplete carries (missing or unproven migrations, unfinished app copies)
   that a diff alone may miss. An untracked-only interruption instead keeps the case 6
   same-command retry, which repairs the copy wholesale. Then finish the carry idempotently from the
   donor and the recorded one-off adaptations, then run the project checks.
4. **No recipient.** Rebuild from a classified donor copy; verify wheel hashes and sealed commits
   before accepting it.
5. **A step needs a guess** about module adoption, deploy timing or secrets: stop, list it in
   `skipped_steps`, and put the operator follow-up in `pending_manual_actions`.
6. **In-place (`BASELINE=1`) interruption on the fresh-first route.** The clean-tree guard
   decides:
   - Interruption during donor app copy that leaves only untracked output (tracked tree
     unchanged): the same command re-runs, recopies the partial app tree wholesale under the
     promotion lock, and proceeds. A delta written before the kill is discarded with that tree
     and regenerated on retry; donor migration bytes, the graph, and applied operations MUST
     NOT change.
   - Interruption that changed tracked files (registration writes): a bare same-command retry
     refuses before mutation at the clean-tree guard. The manual route is the only continuation.
   - Fresh-first (not `BASELINE=1`) interruption: donor app copies restart wholesale on retry;
     a kill during copy leaves only an unexecuted partial tree. Retry the same command; never
     hand-finish a fresh-first app tree. The promotion-journal stop rules in case 1 take
     precedence over wholesale retry whenever they classify the tree as published or unclear.
     A completed iterate publication whose journal has cleared likewise takes precedence over
     wholesale retry: never regenerate the published tree; complete any remaining carry only
     through the manual continuation when its completeness proofs pass, otherwise preserve the
     tree and escalate.
   A surviving `makemigrations` writer from a killed parent holds the promotion lock through
   its inherited descriptor: a tool retry waits at that lock until the writer terminates,
   then re-reads recipient state before it recopies. Manual continuation acquires the same lock
   before any carry mutation or verification and holds it through `migrate`.
   **Completeness proof for a manual continuation:** every expected donor migration file
   exists in the recipient byte-identical to the donor's, no unexpected migration file is
   present, and the only permitted extra is the single delta the continuation's own
   fail-closed `makemigrations` generates chained from the carried leaf. A migration file
   already present before that generation ran is unproven, however generated it looks:
   preserve it outside the migration graph first, then remove it and rerun the manual
   continuation so generation under the lock produces the proven delta — unless it
   carries hand-written operations or its authorship is unclear, in which case stop and
   escalate without removing anything, because generation cannot reconstruct it.
   Manual recovery also re-proves every donor app file byte-identical in the recipient (no
   missing, differing, linked, or recipient-only shadowing source) before generation.
   Manual recovery also proves
   the recipient models match the final migration graph: it completes any missing delta under
   the lock through the fail-closed `makemigrations` and requires `makemigrations --check`
   clean before `migrate`. Any ambiguous state stops: preserve the recipient and evidence,
   record `skipped_steps` and `pending_manual_actions`, and never force past the guard. Run
   the shipped continuation with
   `make website-migrate-continue DONOR=<abs> RECIPIENT=<abs> REPORT=/abs/path/report.json`:
   it acquires the promotion lock before the completeness proof, completes a missing delta
   through the fail-closed `makemigrations`, requires `makemigrations --check` clean, and
   holds the lock through the verification stack.

Minimum handoff payload: `mode`, `completed_steps`, `skipped_steps`, `changed_files`,
`pending_manual_actions`.

### Phase 4 — Local proof

**Who:** agent, including the parity run; the maintainer approves.
**Entry:** Phase 3 closed. Prove on a fresh local database and, where the project keeps one, its
retained local volume. Record a command and its result in the ticket for each item.

1. `make check` (or the project's equivalent, with the [host environment](#host-environment)
   exported) and its browser checks, on local fixtures only.
2. Migrations from empty and from the retained volume; `migrate --check`;
   `makemigrations --check`; `manage.py check`. For a project app with donor migrations the
   tool carries the donor's migration files byte for byte and `makemigrations` adds only the
   model-change delta, so the retained volume exercises the donor's applied history and a
   history mismatch fails here. An app without donor migrations keeps regeneration. Evidence
   belongs in the ticket.
3. Every module endpoint a project-owned client calls (e.g. the contact form POST).
4. Effective behavior wherever a project override, seeder or setting can mask a module: form
   definitions after seeding, Analytics eligibility with tracking off and on, effective Auth
   routes, rendered metadata.
   For enabled Analytics, prove the **browser** path, not only the server snapshot: a rendered
   page's server-rendered `quickscale-analytics` block carries the PostHog key and host the
   running server resolved — there is no build-time PostHog variable, so the production image
   needs none — and the enforcing CSP's `script-src` and `connect-src` allow that host and, for
   a US/EU cloud host, its `-assets` host. With analytics disabled, prove instead that no
   PostHog origins are projected and the block reports disabled.
5. The launcher shape: `predeploy.sh`, then `start.sh` serving `/ready/` and `/healthcheck/`
   through the restricted runtime database URL.
6. `make prod-local` where present: builds the production image, rehearses pre-deploy and serving
   against a disposable database, requires `/ready/` 200. Run it before every deploy attempt; its
   downstream-site re-entry note brings a QuickScale fix into the site.
7. The Compose stack on non-default ports.
8. The project's own routes and admin sections.
9. Browser parity with the live site (below), once pages are final.

#### Browser parity with the live site

The Playwright harness lives in the project's browser-test tree. Copy it from the last migration
whose harness reviewed clean (currently experto-ai-web `fec74c5`). Building the first one is its
own slice (§4).

The harness MUST:

- build the page list from the live menu and footer, and fail when that list changes (update the
  list and the ticket together);
- take full-page screenshots, local and live, at one desktop and one mobile viewport, and **fail**
  when the pixel difference exceeds 1% of the page area at a 0.1 per-pixel threshold (unless the
  ticket sets another bar), on every page and viewport. Mask data-driven regions (listings,
  prices, counts, dates) by selector;
- compare visible text, menu labels and targets, form fields, and computed fonts, colors, spacing
  and heights of the header, footer, links, buttons and form controls;
- assert no console errors locally, and that every internal link and image is served;
- treat live as read-only: GET only, no form submission, no login, no writes.

Expected differences:

- Only a whole page (it now redirects, is hidden behind a setting, or its content moved to a
  module) or a narrow masked region. List each in the ticket with its reason and the check that
  replaces the pixel comparison. Never mask silently.
- Never the site's look: "kit shell" or "kit components" is not an expected difference.
- A difference above the bar recorded only as an observation counts as open.

To meet the bar: templates keep the donor's structure and layout classes, and a CSS layer scoped
by a body class (marketing pages only) brings the kit header, main area and footer to the live
geometry: header height, container width, padding, typography, mobile menu.

Loop: run the harness, fix each unexpected difference in project-owned code (or in QuickScale
with a test when the kit or a module causes it), rerun. Hand any difference you cannot or must
not fix to the maintainer, who fixes or accepts it. Record each accepted one as a
`project decision` in the gap ledger (Port route: in the ticket).

**Exit:** every item has a command and a result; every page and viewport is within the bar or
masked by a reasoned region; no unexpected difference is open; the maintainer compared the
production image (served by a project-local target such as bap-web's `make prod-local-serve`;
the generated Makefile has none) with live, side by side in a browser, and
approved. A passing harness alone is not approval.

### Swap — after Phase 4

**Who:** agent, local only; the push is Phase 5.
**Entry:** Phase 4 approved, every handed-back difference decided.

1. Stop both local stacks (`docker compose down`, **no** `-v`). Confirm both working trees are
   clean and the recipient's work is committed.
2. Rename the donor folder to `~/code/<site>-pre-v<release>`. It keeps its `.git`, `.env` and
   `media/` untouched. It is the code rollback point; nothing deletes it before the next
   migration.
3. Rename the recipient folder to `~/code/<site>`.
4. Join histories **in the recipient's repository** (it holds the
   `git-subtree-dir`/`git-subtree-split` commits that `quickscale update` and `apply` use to prove
   module versions; a moved donor `.git` would lose them). Fetch from the backup folder, not
   GitHub, so unpushed donor commits survive:
   ```bash
   BACKUP=~/code/<site>-pre-v<release>
   git remote add donor "$BACKUP"
   git fetch donor
   git remote add origin "$(git -C "$BACKUP" remote get-url origin)"   # set-url if origin exists
   git fetch origin <default>              # read-only; <default> = the site's GitHub default branch
   git switch -c migrate/v<version>        # at the recipient's head
   # <ref> = the donor branch the recipient was built from; it MUST contain
   # GitHub's current default branch, else STOP:
   git merge-base --is-ancestor origin/<default> donor/<ref>
   git merge -s ours --allow-unrelated-histories donor/<ref>
   git remote remove donor
   ```
   The merge keeps the recipient's files and makes the old history an ancestor, so the PR diff
   is the whole migration. Never push the recipient without this merge.
5. Rebuild environments (the rename breaks absolute paths in the virtualenv and pnpm store):
   `poetry env remove --all && poetry install`, then a clean `CI=true pnpm install`.
6. Rerun `make check` with the host environment exported ([below](#host-environment)). Compose now
   reuses the donor's project name and database volume: rerun migrations on it, or remove only that
   volume after confirming the backup needs nothing in it.
7. Prove upstream updates work: `quickscale status` shows the candidate versions with no drift;
   `quickscale update` (confirm its one prompt) passes the local-change, provenance and seal checks
   and leaves the tree clean. Review any commit it makes. A refusal is a stop: fix the history or
   the tool, never the module tree by hand.

**Exit:** `~/code/<site>` is the recipient on `migrate/v<version>` with donor history merged,
checks green, `quickscale update` passing; `~/code/<site>-pre-v<release>` is the untouched donor.
**Undo** (before Phase 5): rename the two folders back. Each step checks its own result first
(folder names, remotes, merge ancestry).

### Phase 5 — Gated deploy and revert

**Who:** operator only.
**Entry:** the swap is closed; code and data rollback were rehearsed on a non-production
environment.

Prepare:

1. Before disabling auto-deploy — the first remote preparation mutation — reuse the
   standing baseline for every service that already has one on a restart; capture
   the same-target recovery baseline for every service only when a record does not
   exist yet for it and no mutation has happened on that target (otherwise stop and
   name the recovery step instead of recapturing — record the current state as a
   labelled verification snapshot and reconstruct the baseline from the
   dashboard/records before relying on it for rollback). A captured baseline
   carries the live settings readback fields,
   a SHA-256 digest per variable never the value, volume mounts, source and stored
   Config File path states, auto-deploy trigger state, and generated-domain
   state. Prove every existing value about to be overwritten or removed exactly
   restorable from a secured source, and inventory variable names and mounts
   against the expected set; stop on any unexpected or unproved entry or
   unprovable restore. Then disable the platform's auto-deploy on every service
   before any push. An existing service
   keeps its stored start, pre-deploy and healthcheck settings until `quickscale deploy railway`
   runs, and an auto-deployed push skips that command.
2. From `~/code/<site>`, push `migrate/v<version>` and open a PR. Its diff carries the intended
   deletions too (the root `railway.json`/`railway.toml` stays deleted). Get review and approval.
3. On **every** service, develop included, first link and prove that environment's intended
   target as in step 9 below (the `isLinked: true` entry of
   `railway environment list --json`, with the project, environment and service IDs
   recorded). Before the first write in this step, the step 1 baseline stands for
   this target; capture a record only when none exists yet for it and no
   mutation has happened on that target (otherwise stop and name the recovery
   step — record the current state as a labelled verification snapshot and
   reconstruct the baseline from the dashboard/records before relying on it
   for rollback; live settings
   readback fields, a SHA-256 digest per variable never the value, volume mounts,
   source and stored Config File path states, trigger and domain states), prove
   every value about to be overwritten exactly restorable from a secured source,
   and inventory the variable names and mounts against the expected set; stop on
   any unexpected or unproved entry or unprovable restore. Never write one environment's values while linked to another — then set,
   pinned to those proved IDs, every write with `--skip-deploys` so no preparatory write
   deploys before the rehearsal and IaC gate: the runtime role password and URL, every
   enabled module's vendor credentials (including a required module's key even when its
   feature is off, e.g. a PostHog key for Forms), the storage backend. Every secret value
   travels through `railway variable set <KEY> --stdin`, never a process argument. For the
   runtime role credential, load the value from its secured source into the shell and stop
   when it is absent, before writing `QS_RUNTIME_DB_URL` or applying IaC. STOP before any
   variable removal (retired names included): Railway 5.78 `variable delete` accepts no
   `--skip-deploys` and triggers a deployment of that service, so a removal is a separately
   gated operator action taken only when that triggered deployment is safe — never a
   preparatory no-deploy step. See
   [module environment variables](#module-environment-variables).
4. Configure live email delivery. The console backend writes every notification to stdout, which
   hits Railway's log rate limit.
5. For **every** deployed database (develop too), take a `pg_dump`, list its `django_migrations`
   apps and rehearse `predeploy.sh` on a local copy; the upgraded schema must equal a fresh
   install's (`pg_dump -s` diff empty). A history under older labels (pre-0.88
   `quickscale_modules_<name>`) needs a planned route (data carry or fresh schema) before cutover;
   a develop database that started empty cannot reveal it.
6. Adopt the serving-preflight launcher step with a wheel that ships
   `quickscale_core.runtime.preflight`; use a CLI that carries the pre-upload credential refusal.
7. Run `make prod-local` before every deploy attempt.

Deploy:

8. Merge the approved branch.
9. Before any deployment, link and prove the intended target — whether or not a Config File
   path is set: link the intended environment (`railway environment <name>`), install the
   Railway Python SDK in the deploy environment (`pip install railway-sdk`; the CLI evaluates
   the IaC file with it), and prove the active target: the `isLinked: true` entry of
   `railway environment list --json` is the intended environment (project status alone does
   not prove which environment is linked), `.railway/railway.py` exists, and no
   `.railway/railway.ts` sits beside it (the CLI discovers TypeScript first). Record the
   project ID (`railway status --json`), that linked environment's ID, and the app service ID.
   The recovery record and inventory from Prepare step 3 stand recorded for this
   target (settings readback fields, per-variable digests never values, volume
   mounts, source and stored Config File path states), captured before that step's
   first write. That first record per target stays unchanged as the rollback
   baseline; any later snapshot is labelled a verification snapshot with its
   capture point and never replaces it — capture a first record only when no
   mutation has happened on that target; otherwise stop and name the recovery
   step instead of treating a later snapshot as the baseline, and stop when
   live state differs from the baseline without a recorded reconciliation.
   Stop on any unexpected or unproved entry. Within
   Deploy, any clear or detachment runs before the deploy invocation, whose
   domain generation and variable writes precede its IaC apply, so the record
   precedes all of them. Only the clear that follows is conditional: when the service still carries a stored Config
   File path, record that path from the service settings, then — only after the deployment
   guide's inheritance-scope check proves every affected environment and the
   migration/handoff record contains recorded authorization for the selected
   environment and every affected inheritor (stop if any inheriting environment is
   unidentified or that recorded authorization is missing from the record), with
   every affected target's baseline captured or verified before confirming and
   verified again after any undo — run
   `railway config migrate cutover --service <app-service-name>` from the linked project directory
   and retain the `.railway/.cac-migration.json` snapshot it writes (the cutover prints names
   and paths, not the IDs). Archive each snapshot outside that fixed path
   as `<environment-id>-<app-service-id>.cac-migration.json` before cutting over another
   environment (the next cutover overwrites the fixed path); to undo, copy the archived snapshot for that environment back
   to `.railway/.cac-migration.json` before `railway config migrate undo`. If the service
   carries a GitHub source, detach it in the dashboard before step 10 and record the
   detachment in the migration/handoff record: the generated file omits `source` and the
   deploy refuses a plan that would clear it.
   `railway config plan` refuses a service whose path is set, so the deploy refuses at the
   plan step until the path is cleared; deleting the root files does not clear the stored path.
10. Before invoking `quickscale deploy railway` from a clean checkout of the merged
    revision, pass the service-settings guide's preview gate (Existing Services
    step 5): stop when the preview failed, is destructive or out of contract, or the
    target cannot be proved — the deploy's internal plan refusal runs after its
    variable writes. Then run it. It names
    every gap before the upload. Check that the printed project/environment/service IDs from
    its config step are the intended environment. Every existing service's first deploy goes
    through this command.
11. Record the verified settings evidence: the same-target live settings readback on
    the verified project/environment/service IDs, matched against the contract's typed
    `railway` values. The printed `railway config plan` output (no destroy line) and
    the `railway config apply --yes` output are apply evidence only and do not prove
    the settings are live; a mismatch or unreadable live settings means the settings
    are not verified.
12. On a fresh database, set the `django_site` domain (it starts as `example.com`), then restart
    to clear the per-process Site cache.
13. Confirm the running revision, migrations in the pre-deploy logs, served pages, login and the
    agreed journeys. Where Analytics is enabled, a served page's `quickscale-analytics` block
    and `Content-Security-Policy` name the PostHog host, the browser sends a capture request
    to it (`…i.posthog.com/e/` for a US/EU cloud host; the configured ingestion origin
    otherwise), and the event appears in the PostHog project's live events.
14. Record the tested revert and the data recovery point.

**Exit:** the record is in the project's `CUTOVER.md` and the ticket.

### Phase 6 — Data cleanup

**Who:** operator only. **Entry:** a cleanup was named at intake.

1. Approve exact record identifiers and their cascades.
2. Prove recovery from a named artifact on a disposable target.
3. Delete the approved records.

**Exit:** the approved records are absent and a named unrelated set is unchanged.

### Phase 7 — Record and close

1. Close the ticket with the revision, candidate identity, evidence and open leads.
2. Keep live evidence in the project's `CUTOVER.md`.
3. Turn each recurring gap into a tool fix, procedure step or module change (§1).
4. If the migration changed how a step is done, edit the step and the checklist here.

### Maintenance route

On a branch of the project:

0. Adopt every applicable prerequisite and commit them before updating. First, unconditionally
   and independent of any module, adopt the Railway IaC file locally: create
   `.railway/railway.py` when absent (the module-independent manual contract step
   `railway-python-service-settings`; fresh generations emit it) and install `railway-sdk` in
   the deploy environment — `quickscale update` and plain `quickscale apply` refuse the
   pending manual step before pulling, so this local adoption belongs in the same pre-update
   commit (the remote Config File clear stays operator-gated at deploy time, Phase 5 step 9).
   Record the offline parity comparison (measured declared values against the
   contract and the last recorded live readback, declaration-only fields recorded as
   such, with the competing-config inventory) in the project's
   `CUTOVER.md`; the recorded step's import-marker check MUST NOT stand in for that
   comparison. The comparison, its blockers and the patch rollback split live in the
   deployment guide's
   [offline rehearsal](../deployment/railway-config-as-code.md#offline-rehearsal-for-an-existing-service).
   Also adopt the canonical site origin settings witness in the same pre-update commit: in the project package's `settings/base.py`, import `site_base_url` from `quickscale_core.runtime.settings`, assign `QS_SITE_BASE_URL = site_base_url(config)` immediately after `ALLOWED_HOSTS`, and insert `"quickscale_core.runtime.settings.CanonicalHostMiddleware"` in `MIDDLEWARE` immediately after `SecurityMiddleware` and before the CSP middleware; the assignment is mandatory (the `canonical-site-origin-adoption` step refuses a plain update or apply while its live `site_base_url` call is absent), the value is optional (empty keeps request-host behavior; a set value is one HTTP(S) origin without a path, query, fragment, or credentials), and both the configured hostname and its redirecting counterpart stay in `ALLOWED_HOSTS`; build the home page canonical in the project package's `views.py` through `absolute_public_url("/", self.request)` imported from `quickscale_core.runtime`, exactly as fresh generation does.
   Also adopt every applicable PostHog frontend prerequisite: the `posthog-js` SDK refresh applies to every project: raise
   the floor in `frontend/package.json` to `^1.458.9`, run `pnpm update posthog-js` in `frontend/`, leaving
   `frontend/pnpm-lock.yaml` for the same clean-tree commit below. Independently of any module, adopt the `vite-8-3-7-security-floor` step in the same commit: raise the `vite` floor to `^8.3.7` in `frontend/package.json`, run `pnpm update vite@8.3.7` in `frontend/`, and leave `frontend/pnpm-lock.yaml` in that commit, and restart any running frontend dev server after recording so it serves the updated Vite. In every project, hand-create
   `frontend/src/analyticsOverrides.ts` from the shipped template with its `analyticsInitOverrides` export intact (move
   custom init options into it) and hand-adopt the shipped `frontend/src/analytics.ts` shim bytes exactly, with the
   `VITE_POSTHOG_*` declaration removal in `frontend/src/vite-env.d.ts`; a `frontend/src/posthog-js.d.ts` in a known shipped
   form may be left for the wiring replacement, which refuses unknown declaration bytes untouched and unrecorded. If the
   project has analytics installed or is adding it in this run (directly or as a dependency of another added module), also
   reconcile its configuration first: remove any `posthog_host_env_var` option from `quickscale.yml` wherever present (the
   retired key refuses validation even when analytics is disabled), set `modules.analytics.posthog_host` when analytics is
   enabled, and adopt the `posthog-csp-from-configured-host` step's settings composition and shell line (the raw sequence
   exactly as that step declares it in this window). Satisfy every other applicable non-deferable prerequisite in the same
   clean tree and commit the whole pre-run set before the recording command — `.railway/railway.py` created when absent, the
   Dockerfile whole-output copy only while its step is active for this candidate (conforming managed regions before
   admission once the build successors are active), pin proof current where plain `apply` requires it, and the
   `.dockerignore` removal-recovery exclusion (`merged-ignore-and-redaction- resolution`); embedded-module witnesses verify
   after the pull, user-owned witnesses block before it. `quickscale update` refuses before it pulls while any applicable
   prerequisite fails (a hostless enabled block included), and its guard permits the required-host cutover drift. After that
   recording run, rebuild the frontend bundle locally and commit it before deploying where the project deploys a host-built
   bundle; Docker- built projects build it at deploy instead, and an absent host bundle never blocks recording. The contract
   check proves the shell line, not that the bundle consumes it, so verify a served page's block and a capture after deploy.
   When analytics is disabled, remove an obsolete host the current manifest refuses (for example a path-bearing proxy URL)
   or retain a valid one; the settings composition, shell tag and reader edits still apply while the module is installed
   (the step follows installation, not enablement), and verification is instead no projected PostHog origins plus a served
   block reporting disabled.
1. `quickscale update` (module code). With no embedded modules and no module
   being added, plain `quickscale apply` records module-independent steps such
   as the SDK refresh — no module needs adding for that — once the project's
   `quickscale-core`/`quickscale-ui` bounds, resolved lock and installed
   environment already prove this release; a no-delta apply refuses pending
   package proof. Or add the module to `quickscale.yml` and run
   `quickscale apply` (new module; for a first Analytics install, step 0's edits
   for an installed-or-added Analytics come before this apply, so the unchanged
   frontend does not fail the installed module's steps. Where the project
   already embeds older modules, run the update above first to refresh them
   from the step-0 commit, then this apply: an apply that only adds a module
   leaves outstanding source checks on those older embeds in place and refuses
   at its post-write gate).
2. `quickscale manage migrate`.
3. Run the project's tests; check the modules' pages and routes resolve through Django templates
   (there are no client-side module files to look for).
4. Set any new module environment variables
   ([below](#module-environment-variables)): for each environment, first link and prove
   that environment's intended target as in step 5 below, capture the same-target
   recovery record and inventory variable names and mounts before the first write
   (the Phase 5 Prepare step 3 gate), stopping on any unexpected or unproved entry,
   then write that environment's
   values pinned to its proved project, environment and service IDs, every write with
   `--skip-deploys`. STOP before any variable removal: Railway 5.78 `variable delete`
   accepts no `--skip-deploys` and triggers a deployment of that environment, so a removal
   is a separately gated operator action taken only when that triggered deployment is safe.
5. Prove and retain the baseline before the merge can deploy, then deploy through
   the operator gate: first link and prove the intended project/environment/
   service for every affected target as in Phase 5 step 9 (the `isLinked`
   environment entry, its ID and the app service ID recorded); capture the
   immutable baseline record and inventory stop here for every affected target
   with no standing baseline (step 4 capture covers only the targets it wrote;
   reuse standing records, and stop when a target has no pre-mutation record —
   the first record per target, before any clear or deploy write; later
   snapshots never replace it); disable auto-deploy on every affected target;
   then merge; a stored Config File path cleared only when one is set; pass the
   preview gate (Phase 5 step 10) stopping on a failed, destructive,
   out-of-contract or unproved preview; then deploy.

## 4. Slicing, review and tickets

- **One phase, one slice.** The ticket lists phases as slices (a1, a2, b, …). Each merges when its
  review is clean; a later slice never holds an earlier one for a cumulative review. The roadmap's
  ~5-production-file slice size applies to QuickScale fixes; split a project port by phase and
  surface (state, design, launchers, tests) instead.
- **Review only the slice's own delta**, never the cumulative migration range.
- **A port slice does not invent infrastructure.** New fixtures, database guards, CI jobs or
  scripts are their own slice with their own acceptance. Once one migration has a reviewed shape,
  the next copies it.
- **State the threat model** for every slice that runs commands against a database or a deploy:
  `Threat model: interruption at any step, then a re-run of <slice>; actors are <commands, make
  targets, hosted CI, …>; out of scope are <caller shells that override .env, concurrent local
  runs, …>.` A review scenario with an unnamed actor is a known limit, not a blocker. Adding an
  actor is a user decision recorded in the ticket.
- **Review convergence.** Two delivery cycles without a clean round → stop for the user's
  keep/defer/drop triage, recorded in the ticket. Kept findings get one more cycle; unclean again
  → triage again.
- **Ticket shape:** Scope (route, phases as slices, threat model) · Files · Acceptance per slice ·
  Dependencies (each slice after the previous) · Sizing · Gate (the project's checks; a
  QuickScale fix reruns the candidate gates).

## 5. Edge cases

Format: symptom → handling (owner). **QS** = QuickScale code with a test; **project** =
project-owned code; **operator** = gated human action.

### Source and preflight

- Donor older than the source window → Port route (project).
- In-window donor refused by preflight → Phase 1 on the named steps (project).
- Pre-facade `settings/production.py` → the tool rewrites a recognized inline database/command
  block onto `quickscale_core.runtime.settings.resolve_runtime_database_url`, with the media guard
  through `allow_local_media(config)`. An unrecognized shape, an extra direct `DATABASE_URL` read
  or a facade-shaped file still reading literals is refused: adopt the facade by hand in the donor
  (project).
- Launcher refused (computed or continued `QS_PRIVILEGED_COMMAND`/`QS_NON_DB_COMMAND`, Docker
  `ENV` assignments of them, privileged commands that keep the runtime URL, unguarded `manage.py`
  calls, more than one `CMD ["./start.sh"]`) → fix the launcher in the donor (project).
- Production revision differs from local donor → stop at intake; maintainer picks (operator).

### State and apply

- Intent-less or unfinished `apply-recovery.yml` → Phase 2 step 1 (project).
- Module tree embedded but absent from applied state → Phase 2 step 2 (project).
- Apply refused for an untracked `.quickscale/state.lock` → adopt the generated
  `.quickscale/*.lock` ignore (project).
- Apply stops at `poetry lock` on old floors → adopt the candidate's floors and resume; the
  recorded intent and completed embeds are reused (project).
- Unflagged apply refused at the contract-vintage gate → adopt the named contract steps in
  Phase 3, close with an unflagged apply (project).
- <a id="sealed-tags-and---split-ref"></a>`--split-ref` refuses a sealed
  `splits/<module>-module/<version>` tag → it resolves remote branches only; consume sealed tags
  through the default version-tag path (QS).
- Failed first apply leaves `.quickscale/state.lock` and a Compose `.pending` marker, and the
  retry refuses → keep the evidence, record the startup failure, escalate (QS).
- Real local edits inside embedded modules → upstream or re-express in project code (project/QS).
- Interrupted tool run → [recover an interrupted run](#partial-run-continuation-agent) (project).

### Port and configuration

- Project overrides mask a module fix (custom client posting to an old module route, overridden
  module templates, a seeder rewriting form definitions) → prove effective behavior in Phase 4,
  not with the module's tests (project).
- A direct third-party include (e.g. allauth) before the module's URLs owns overlapping paths →
  verify effective routes after the port (project).
- Project app the tool refuses (uncarryable donor migration or manual-decision delta) → Phase 3
  tool route, project app item (project).
- Module coupling (Forms requires Analytics) → set the required module's production keys even
  with its feature off (operator).
- Retained local database volume → apply the generated `db/init.sql` to it and verify the Compose
  database healthcheck (project).
- `.env` vs shell precedence: make targets sourcing `.env` with `set -a` let `.env` win; Docker
  Compose lets the shell win → derive a value (e.g. the DB host port) once and pass it to every
  phase, or state caller shells as out of scope (project).
- Runtime URL leaking into privileged or test commands: host commands read `QS_RUNTIME_DB_URL`
  from `.env` → every migrate, seed, test and test-server command clears it explicitly, including
  servers a test runner starts as child processes (project).
- Writable browser checks → one disposable-database fixture for every entry point (full, scoped,
  direct, CI): a direct invocation is refused; the test server binds the verified `DATABASE_URL`
  and clears inherited `QS_RUNTIME_DB_URL`. Reviewed shape: an `*_e2e` database, a fixture guard on
  the seed path, fixed fixture ports, killing only its own positively identified stale listeners.
  Copy it (project).
- Deploy configuration as code → remove `railway.json`/`railway.toml`; adopt `.railway/railway.py`,
  clear a stored Config File path only through the guarded cutover in Phase 5 step 9 (link and
  prove the intended environment first, record IDs/path, `--service` selector, archive the
  snapshot), and `quickscale deploy railway` applies the contract's settings through
  `railway config plan`/`apply` (project + operator).
- No Backups module selected → no supported restore route; stop until the operator picks one
  (operator).
- Restore target without the runtime role → set `QS_RUNTIME_DB_PASSWORD` before the drill so
  `predeploy.sh` can create it (operator).

### Host environment

- Donor and recipient share container names (`QS_RESOURCE_PREFIX`, default the slug) → run only
  one local stack at a time. Volumes differ while folder names differ; the swap hands the
  recipient the donor's volume.
- Docker Compose older than 2.24.4 → the verification run's `!override` port publication fails;
  check `docker compose version`.
- Docker Hub pulls fail with `network is unreachable` on hosts without IPv6 → pull over IPv4.
- Host-run `poetry run pytest` or `make check` → needs PostgreSQL 18 on `localhost:5432` and the
  recipient `.env` exported into the process environment: the generated settings read vendor
  secrets from `os.environ`, and `make check`'s mypy step boots the apps. Export
  `QS_RUNTIME_DB_URL=` so the test DB is created through the superuser `DATABASE_URL`, and
  `QS_ALLOW_BYPASSRLS=1` as `make test-backend` sets it.

### Troubleshooting

- `quickscale apply`: "module already embedded" → the module is in `modules/` but not in
  `quickscale.yml`; add it, rerun apply.
- `quickscale update`: conflicts in `modules/<name>/` → local edits; stash or commit, contribute
  with `quickscale push --module <name>`.
- Frontend build fails after the tool's copies → a copied file imports something the recipient
  lacks; copy only that file from the donor.
- `tomli_w` missing → `pip install tomli-w`, or sync `pyproject.toml` path deps by hand (add the
  donor's missing path deps whose targets exist; keep the recipient's other versions and pytest
  block).
- Module page 404 in production → confirm `quickscale apply` regenerated `urls_modules.py`,
  redeploy.
- New module admin section missing after deploy → migrations did not run; check pre-deploy logs.
- Dockerfile PostgreSQL client step fails → use the explicit `-bookworm` base image.
- Images or other `frontend/public/` files 404 in production while styles load → the
  Dockerfile still carries the old per-folder COPY list from the frontend stage; adopt the
  `frontend-whole-output-region` step: insert the `# QuickScale frontend build output (managed)`
  marker pair around the copy block, replace the per-folder lines inside the markers with the
  single whole-output `COPY --from=frontend-builder` line for `/app/static/frontend` (the
  conforming rendered region body), keep custom lines outside the markers, commit, then run
  `quickscale update` (or `quickscale apply`) from a clean tree and rebuild. The superseded
  `frontend-whole-output-copy` step reads the line without markers for historical projects, but
  the active successor requires the live line inside the region, so a markerless or
  outside-marker COPY refuses at preflight. A hand-added per-folder line for the missing folder
  serves that folder until adoption.
- `django-markdownx` import fails at startup → the blog module needs it; confirm the scaffold
  includes it, then `poetry lock && poetry install`.
- Formatter rewrote `settings/modules.py` or `urls_modules.py` → exclude both from Ruff/format,
  `--force-exclude` in pre-commit.
- Deploy refuses with a missing vendor credential → set it on that service (develop included);
  the refusal names every gap.

### Module environment variables

Set before the first migrated deploy, for the selected modules:

- **storage** — the S3/R2 variables in
  [Railway operations](../deployment/railway-operations.md#media-storage-on-railway).
- **notifications** — `RESEND_API_KEY` and `QS_NOTIFICATIONS_WEBHOOK_SECRET` (one per
  environment), each written with `--skip-deploys`. STOP before removing retired Railway
  variable names: old `EMAIL_*` and `DEFAULT_FROM_EMAIL` are Railway variables, and Railway
  5.78 `variable delete` accepts no `--skip-deploys` and triggers a deployment of that
  environment — remove them only as a separately gated operator action once that triggered
  deployment is safe, never as a preparatory write. A rehearsal environment's Resend webhook
  endpoint is a Resend registration, not a Railway variable: remove it in Resend only once
  production is live.
- **analytics** — a non-empty `POSTHOG_API_KEY` wherever another enabled module requires
  Analytics, and `modules.analytics.posthog_host` in `quickscale.yml` matching the PostHog
  project's region (`https://eu.i.posthog.com` for an EU project). Browser analytics reads
  the server-rendered config block, so no build-time PostHog variable exists. The host is
  not an environment variable and has no fallback: an enabled blank host refuses
  plan/apply, live startup refuses a blank or unmappable host, and changing region is a
  `quickscale.yml` edit, an apply and a deploy. The key is a runtime variable: changing it
  needs a restart, not a rebuild.
- **backups** — none for local backups; remote targets through the BackupPolicy admin.
- **social** — none; configure links and embeds in the admin.

## 6. Gap ledger

A tool-route migration lists every gap an iteration finds in its record. A row closes only on the
evidence it names; the final iteration runs with every row closed. Closed rows are deleted; their
evidence lives in git history.

| ID | Found in iteration | Gap | Kind | Resolution | Evidence | Status |
|---|---|---|---|---|---|---|

- **ID** — `G-NNN`, never reused within the record.
- **Kind** — `tool fix`, `procedure step`, `project decision` or `upstream to module`.
- **Evidence** — a test, commit or iteration whose check shows the gap gone. A masked screenshot
  region or an adapted or excluded donor test is a `project decision` that says why.

## 7. Count to watch

The adoption steps a project must take per release — top-level `steps` and their nested
`adoption_steps` in the `data/contract_steps/<release>.yml` release files beside
`quickscale_core/src/quickscale_core/data/project_contract.yml` — are the work
the tool has not absorbed. Target: zero. Each release replaces the value below with its count,
date and counting method.

Last count: **193 steps / 359 sub-steps** on 2026-12-08 (entries under `steps`, plus the items in
each step's `adoption_steps` list).

## 8. Checklist

Copy into the migration ticket; mark each item done or N/A with the reason.

```
Phase 0 — Intake
[ ] DONOR (~/code/<site>) and RECIPIENT (~/code/<site>-v<release>) confirmed; roles never inferred from folder names
[ ] Production revision recorded; local main == production, or the maintainer chose the donor revision
[ ] Route and phase list in the ticket; every disagreement resolved or a named stop

Phase 2–3 — Build the recipient
[ ] Fresh recipient generated from the candidate; donor untouched except allowed adoption/evidence commits
[ ] Recovery ledgers and embedded trees preserved byte-for-byte before reconciling
[ ] Sealed tags consumed through the default version-tag path (not --split-ref)
[ ] Managed settings/modules.py and urls_modules.py excluded from lint/format, --force-exclude in pre-commit
[ ] Refused project apps (uncarryable donor migration or manual-decision delta) carried by hand; carried migrations, delta, registration and URL mount recorded
[ ] Module state read from enabled_modules, never INSTALLED_APPS (nav, flags, sitemaps)
[ ] Every public page is a Django template on the kit under one project header/footer; no marketing SPA
[ ] Donor test suite shape kept; missing scaffold tests recorded and reconciled
[ ] Interrupted runs recovered per "Recover an interrupted run" (fresh-first wholesale retry, `BASELINE=1` untracked-only same-command retry, tracked-dirty manual-only continuation under the lock with the completeness proof); no blind rerun of iterate

Phase 4 — Local proof
[ ] make check (project .env exported + QS_ALLOW_BYPASSRLS=1) + browser checks on local fixtures; migrations from empty and retained volume; `makemigrations --check` clean
[ ] Project apps with donor migrations keep the donor's applied migration files byte for byte and model changes land in a delta migration; upgraded schema equals a fresh install's (`pg_dump -s` diff empty)
[ ] Effective module behavior proven where overrides/seeders can mask it (forms, analytics on/off, auth routes, metadata)
[ ] predeploy.sh then start.sh serve /ready/ and /healthcheck/ via the runtime URL
[ ] make prod-local green (/ready/ 200)
[ ] One host-port value reaches every phase (.env vs shell precedence handled or scoped out)
[ ] Writable browser checks use the reviewed disposable-database fixture for every entry point
[ ] Parity harness: full-page 1% bar fails the run on every page and viewport; no kit-shell/kit-component waiver
[ ] Templates keep donor layout classes; body-class-scoped CSS layer matches live geometry
[ ] Every remaining difference fixed or accepted by the maintainer and recorded
[ ] Maintainer compared the production image with live side by side and approved Phase 4

Swap
[ ] Both stacks down (no -v); trees clean; recipient committed
[ ] Donor renamed to ~/code/<site>-pre-v<release>; recipient renamed to ~/code/<site>
[ ] Donor history fetched from the backup, ancestry of the GitHub default branch checked, merged -s ours --allow-unrelated-histories on migrate/v<version>
[ ] origin set to the site's repository; donor remote removed
[ ] Poetry env and pnpm install rebuilt; make check green (project .env exported + QS_ALLOW_BYPASSRLS=1)
[ ] quickscale status no drift; quickscale update passes with a clean tree

Phase 5 — Deploy (operator)
[ ] Rollback rehearsed on a non-production environment
[ ] Same-target recovery baseline captured before the first remote mutation (auto-deploy disable included): settings fields, per-variable digests never values, mounts, source/path states, trigger state, domain state; every overwritten value proven restorable from a secured source; variable-name/volume inventory stopping on unexpected or unproved entries; reuse the standing baseline on a restart for a target that already has one, capture a new record only when no mutation has happened on that target, and otherwise stop for the named recovery instead of recapturing
[ ] Auto-deploy disabled on every service before any push; PR reviewed and approved
[ ] Every service (develop included) has runtime role vars, every enabled module's vendor credential (incl. required modules), storage — every variable write pinned to the proved IDs with --skip-deploys; STOP before any variable removal (retired names included): Railway 5.78 variable delete accepts no --skip-deploys and triggers a deployment, so removal is a separately gated operator action taken only when that deployment is safe
[ ] Live email delivery configured
[ ] Every deployed database (develop too) dumped, django_migrations apps listed, predeploy.sh rehearsed on a copy; upgraded schema == fresh install's
[ ] Serving-preflight launcher step adopted; CLI with pre-upload credential refusal
[ ] make prod-local green before each attempt
[ ] Intended environment linked and proved active before any deployment via the `isLinked: true` entry of `railway environment list --json` (with `.railway/railway.py` present and no `.railway/railway.ts` beside it); `railway-sdk` installed; project/environment/service IDs recorded beforehand; every affected inheritor's immutable baseline captured or verified before confirming the clear and verified again after any undo; stored Config File path cleared with `railway config migrate cutover --service <app-service-name>` (exact declared name, not ID) only when set and after the inheritance-scope check proves every affected environment and the migration/handoff record contains recorded authorization for the selected environment and each affected inheritor, stopping if scope or that recorded authorization is missing from the record (stored path recorded first); each `.railway/.cac-migration.json` snapshot archived as `<environment-id>-<app-service-id>.cac-migration.json` before the next cutover; same-target recovery record and variable-name/volume inventory captured before the first variable write, stopping on unexpected or unproved entries (separate from the inheritance proof in the same item and from the plan refusal)
[ ] Preview gate passed before invoking deploy: same-target structured (`--json`) `railway config plan` preview successful, non-destructive and in-contract, target proved — stop otherwise (the CLI's internal plan refusal runs after its variable writes; this item is separate from the post-apply evidence recorded below)
[ ] First deploy per service via quickscale deploy railway; printed environment ID checked
[ ] Same-target live settings readback on verified project/environment/service IDs matched against the contract recorded as the settings proof; config plan (no destroy) and apply output recorded as apply evidence only
[ ] django_site domain set on a fresh database; service restarted
[ ] Running revision, pre-deploy migrations, pages, login and journeys confirmed
[ ] Tested revert and data recovery point recorded in CUTOVER.md

Phase 7 — Close
[ ] Ticket closed with revision, candidate identity, evidence, open leads
[ ] Recurring gaps turned into code; changed steps edited here
```

### Maintenance checklist

```
[ ] Branch created
[ ] Railway IaC file adopted locally (`.railway/railway.py` present) and `railway-sdk` installed in the deploy environment, before any update/apply; offline parity recorded in `CUTOVER.md` (measured declared values match the contract, last recorded readback quoted with exact differences recorded, declaration-only fields recorded as such; no competing root or `.ts` config; same-target variable-name and volume inventory and independent inheritance proof before any clear or apply, with the plan refusal as a separate gate)
[ ] `posthog-js` SDK refresh adopted (raised floor and updated lockfile); Vite security floor adopted (`vite` `^8.3.7` floor and lockfile refreshed with `pnpm update vite@8.3.7`); any running frontend dev server restarted after recording
[ ] Analytics shim adoption in every project (hand-created `analyticsOverrides.ts` with its shipped
    export, hand-adopted `analytics.ts` shim, companion declaration left in a known shipped form)
[ ] Analytics cutover where Analytics is installed or being added (`posthog_host` required when enabled,
    settings composition, before apply for a first install)
[ ] Every other applicable non-deferable prerequisite satisfied (for the migrated sites: the `.dockerignore`
    removal-recovery exclusion); embedded-module targets verify after the pull
[ ] Every edit above committed from a clean tree before the recording command; frontend bundle rebuilt after that run
    and committed before deploy where used
[ ] One command for this project: quickscale update (no module being added; modules
    already embedded) /
    plain quickscale apply (new module after older embeds are updated, or no
    embedded modules with lockstep proof current — records the SDK refresh
    without adding one; see step 1)
[ ] quickscale manage migrate
[ ] Module pages and routes resolve through Django templates
[ ] pytest and pnpm test pass
[ ] Env vars set in Railway for new modules after per-environment target proof (Phase 5 step 9 proof per environment), with the same-target recovery record captured and variable-name/volume inventory stopped-on-unexpected before the first write, pinned to the proved IDs with --skip-deploys on every write; STOP before any variable removal — Railway 5.78 variable delete accepts no --skip-deploys and triggers a deployment, so removal is a separately gated operator action taken only when that deployment is safe
[ ] Intended environment linked and proved active and baseline record and inventory captured before the merge can deploy, even when no new module variables were set (Phase 5 step 9 proof per affected target); auto-deploy disabled on affected targets; then merged; preview gate passed before invoking; Railway deployment confirmed; served analytics block and capture verified
    (enabled analytics only; disabled analytics: no origins and a disabled payload)
```
