# Publish Quality Check and Release Procedure (Authoritative)

> **Related docs**: [Decisions](release_gates_policy.md#module-version-lockstep) | [Validation policy](validation_policy.md) | [Versioning](versioning.md) | [Railway deployment](../deployment/railway.md) | [Changelog](../../CHANGELOG.md)

This document is the single source of truth for **how a QuickScale release is quality-checked and
published**. It is version-generic: substitute `X.Y.Z` for the release being published.

**What this document owns:** the pre-publish quality gate, the ordered publish phases, the
re-entrancy rules, and the irreversibility boundary.

**What it does not own, and must not restate:**

| Concern | Owner |
|---|---|
| Why the ordering exists; lockstep, embed, and seal *rules* | [release_gates_policy.md § Module Version Lockstep](release_gates_policy.md#module-version-lockstep) |
| Validation tiers and what each command covers | [validation_policy.md](validation_policy.md#validation-tiers) |
| `VERSION` single-source semantics and the version tool's scope | [versioning.md](versioning.md) |
| Railway mechanics, runtime role SQL, troubleshooting | [railway.md](../deployment/railway.md) |
| Public release-note shape | [§1.3.1 below](#131-release-note-format) |
| Current release status | [roadmap.md](roadmap.md) and [CHANGELOG.md](../../CHANGELOG.md) |

---

## Part 1 — Publish quality check

Every item must be green on **the exact bytes being published**. A version bump changes bytes, so a
verdict earned before the bump does not carry over.

### 1.1 Version and manifest integrity

```bash
make version-check          # VERSION parity across all packages and module manifests
make check-core-compat      # quickscale-core lockstep pins equal the derived specifier
```

The `quickscale-core` lockstep pin is **derived**, not hand-maintained. Module manifests list the
bare `quickscale-core` name (rule 39); the bounded pin a generated project receives is derived from
`VERSION` — floor = the release being published, ceiling = the next minor, for `0.88.0`,
`quickscale-core>=0.88.0,<0.89.0`. `make check-core-compat` asserts the exact specifier owned by
the module `pyproject.toml` against `VERSION`, so a stale pin is a red gate rather than something to
catch by eye. The e2e constraint literal derives from `VERSION` for the same reason.

Note that `scripts/sync_module_manifests.py` only materializes a module-owned `module.yml` into
the bundled data directory the wheel ships; the publish build runs it before the core wheel build.
Manifests carry no pin to restamp — the dependency name stays bare and the specifier
lives in the module `pyproject.toml` — so `make check-core-compat` covers that surface.

`contract_vintage.minimum` is **not** a lockstep field. It is the adoption boundary for
module-specific contracts; leave it alone, and give a genuinely new manual adoption step its own
id instead. Contract changes are declared once in
`quickscale_core/src/quickscale_core/data/project_contract.yml`: every change to a
template the generator emits, every generator change that alters the emitted file set — the gate
derives its watched set from the generator's emission mapping and evaluates a generator-touching
revision with its own code — every change to a public module of `quickscale_core.runtime`, and,
from the `runtime_adoption_since` boundary, every change under a shipped module's `src/` runtime
tree must add its adoption step there under a new step id in the same commit; a private runtime
module is an internal refactor and stays outside the rule. The runtime watch applies from the
commit that introduces the declaration's `runtime_watch_since` boundary onward, so historical
runtime changes in a release range stay exempt. A comment- or docstring-only Python edit changes no
behavior and may carry an `informational` step; the gate filters it from the runtime watch. Any other
new step for a runtime change cannot be `informational`: a core runtime change is `package` with its
`package_minimum` or `manual`, while a shipped module runtime change is `manual` and its content
check carries a target under `modules/<name>/` for every changed module, because the core pin does
not prove the embedded copy.
A module manifest's `contract_vintage` step whose
text changes needs a new id in the same manifest. An existing project step's class, content/hash
check (including every target and its optionality), or package minimum is its evidence: changing
one under the same id must reissue the step, while a prose-only edit keeps its id only with an
explicit `prose_only: true` marker. That identity rule applies from the declaration's
`step_identity_since` boundary onward. A new id must be unused by every other
declaration; adopted ids share one namespace in applied state. `make check-project-contract-vintage`
fails when any does not. A changed contract gets a new id so already-adopted projects are flagged again. Existing-project `update`, `apply`, and Railway deploy enforce the project-level steps
and the module declarations before mutation; `apply` and `update` record every step they can prove
(verified manual targets, informational steps, pin-proven package steps, and the managed/region
steps they write) in `.quickscale/state.yml` with no flag, and `--confirm-contract-adoption`
proceeds for one invocation while recording only the steps whose check passes and naming each
failing target. `--acknowledge-contract-vintage` is a one-invocation assertion that the operator
completed the steps, not permission to omit the declaration.

### 1.2 Release-tier validation

```bash
_QS_E2E_INTEGRATION_REF=<integration-branch> make ci-e2e
```

Pass `_QS_E2E_INTEGRATION_REF` explicitly — the default is a previous release branch and the
provenance banner will otherwise compare against the wrong ref. **A partial run never satisfies this
gate**; it announces itself as `PARTIAL CI — NOT a full pass`. The unscoped target follows its
restricted aggregate with the dedicated `make test-bypassrls` lane exactly once; partial stage
reruns do not acquire the privileged profile.

Then the closeout lanes from
[validation_policy.md §Clean-Initial Migration Acceptance](validation_policy.md#clean-initial-migration-acceptance):

```bash
make release-gate
```

The target owns the lane list and the exact pytest invocations, so this document does not
restate them and there is no second copy to drift. It aborts at the first failing lane.

When the unscoped `make ci-e2e` above passed on the exact bytes being published, skip the
lanes it already ran (integration, typecheck, E2E, quality):

```bash
make release-gate SKIP_STEPS_COVERED_BY_CI_E2E=1
```

Seal freshness, the migration topology guard, the generated-project proof and UI snapshots
still run. Any edit after that `ci-e2e` run voids the shortcut; run the full `make release-gate`.

The generated-project proof is non-skippable: acceptance is **one pass, zero skips**.

### 1.3 Release artifacts

- [ ] `docs/releases/release-vX.Y.Z.md` exists, follows [§1.3.1](#131-release-note-format),
      and is labelled a prepared artifact while the tag does not yet exist. It is the **only** file
      created in `docs/releases/` for this version, and it is the note linked from the GitHub tag
      and the release PR. Keep maintainer-only review detail in the release PR or the roadmap —
      never in a second release document, which only drifts against this one.
- [ ] `CHANGELOG.md` carries a version-ordered `- vX.Y.Z` entry. **The publish workflow greps
      `^- v?X.Y.Z\b` and uses that single line as the GitHub Release body**, so it must read as a
      published release before the tag is pushed (see [Phase 6](#phase-6--publish)).

Both the hosted publish workflow and the manual `scripts/publish.sh` path use one release-candidate
contract. Dependency metadata is staged through `scripts/prepare_publish.py`, which derives every
coordinated-sibling rewrite from `scripts/gate_registry.json`. The E2E wheel build, the global-install
station and the installed-wheel provisioner stage through the same helper, so one roster edit reaches
every wheel consumer. The hosted workflow builds one
candidate in an unprivileged job: one wheel and one sdist per coordinated release distribution, then
`scripts/release_candidate.py write` records each file's name, size and SHA-256 digest in
`release-candidate.json` beside a `sha256sum -c` compatible `release-candidate.sha256`. An isolated
install job verifies that manifest, builds a wheel from each archived sdist, installs exactly the
wheels the manifest lists, and runs the installed-artifact smoke probes; the publish jobs verify the
checksum file and consume only that verified artifact. Before production promotion, another
unprivileged job confirms the same candidate's filenames and SHA-256 on TestPyPI, so a failed
staging upload, a missing file or a different digest stops the normal publisher. After PyPI accepts
the upload, the release gate compares every candidate filename, version and SHA-256 with the index
and fails before the GitHub Release is created when an already-present file carries different bytes.

The manual path follows the same rule. `scripts/publish.sh build` writes a fresh candidate in `dist/`
with `release-candidate.json` and `release-candidate.sha256`. `scripts/publish.sh test|prod|full`
either builds that fresh candidate or consumes an explicitly supplied verified candidate
(`--manifest PATH --dist-dir PATH`); in both cases it verifies the manifest and its checksum
companion, runs the same candidate-mode installed smoke, and publishes only the manifest-listed
wheel and sdist for each distribution. It never reuses leftover per-package `dist/` contents as
publication evidence. The smoke runs from an invocation-private snapshot of the candidate, so a
concurrent rebuild cannot change what either index receives, and the candidate is verified again
immediately before upload. The smoke interpreter is the caller's `PYTHON` when set, otherwise the
project environment, Poetry's own interpreter, or `python3`; if none imports `packaging` and
`poetry-core` within the project's Python range, the path provisions a temporary smoke venv with
those packages and fails closed only when no compatible provisioning route is available. A retry
reuses the same retained candidate with `--manifest`/`--dist-dir`; Poetry skips files already
present, and `prod`/`full` reconcile every already-present file's indexed PyPI SHA-256 against the
candidate, so a retry that skipped a file built with different bytes fails the run instead of
reporting success. A `test`-only run publishes to TestPyPI and does not establish PyPI byte
equality. A locally built candidate can be checked with
`poetry run python scripts/release_candidate.py verify --repo-root . --dist-dir <dir> --manifest
<manifest>`: it rejects a missing, extra or mutated artifact, verifies every wheel's and sdist's
coordinated dependency ranges against the source declaration, and refuses a coordinated sibling
path or direct reference. With `--build-sdists` it also builds a wheel from each archived sdist
with its supported backend and checks that rebuilt wheel's dependency ranges and console/GUI entry
points against the source package. The same verification plus the installed probes is available through
`PYTHON=python _QS_CANDIDATE_DIST_DIR="$PWD/dist"
_QS_CANDIDATE_MANIFEST="$PWD/release-candidate.json" make smoke-install` in a Poetry-free shell
(candidate mode requires absolute paths plus `packaging` and `poetry-core` for that interpreter;
`PYTHON` must be one executable name or an absolute path without spaces — for a venv under a spaced
path, put it on `PATH` and use its command name). The wheel half is the same policy as
`poetry run python scripts/check_release_wheel_metadata.py --dist-dir <dir>`.

#### 1.3.1 Release-note format

A release note is reader-facing. It contains exactly these sections. Upgrade steps are complete, however long. Every other section is brief:

```markdown
# Release vX.Y.Z — <name>

**Date:** YYYY-MM-DD · **Status:** Prepared release artifact | Released

## Summary
1–2 paragraphs: what shipped and what changed for adopters.

## Highlights
- **<Capability>.** One sentence of observable behavior.

## Breaking changes
- <change and impact>, or `- None.`

## Upgrade steps
1. <step>, or `None.`
```

Ticket IDs, validation commands and results, completed-task checklists, deferred follow-ups and
maintainer publish steps are prohibited in a release note. They belong in the release PR or
the roadmap.

### 1.4 What CI re-checks at publish time

`publish.yml` re-runs the full gate set on the tagged commit by the
[publish-path full-coverage decision](release_gates_policy.md#publish-path-gate-coverage) — publish does not
trust upstream. A gate failing there is a real defect; close it by fixing the cause, never by
declaring an exclusion. The workflow's build job applies the canonical metadata preparation, builds
the candidate and writes its file/SHA-256 manifest; a separate unprivileged job verifies that
manifest and installs its exact wheels before either index publisher runs. Each index publisher
also checks the extracted files and their exact inventory against the checksum list. TestPyPI is a
blocking staging station, not an advisory one: its upload failure fails the workflow, and a
dedicated unprivileged job reconciles every candidate filename and SHA-256 against TestPyPI before
the PyPI job may start. The PyPI job requires both that verification and the isolated install
smoke. The release job verifies the same artifact before attaching it, and the post-publish job
reconciles every candidate filename, version and SHA-256 with the index before that attachment.
The supply-chain gates join that set: `check-workflow-security` fails
on an unpinned `uses:` ref or a workflow missing a top-level `permissions:` block, and
`check-secret-scanning` fails on any secret in the working tree or reachable history that the
expiring, justified entries in `scripts/secret_scan_suppressions.json` and the structural
exclusions in `scripts/gitleaks.toml` do not cover. The set also runs the publish-bound
`check-module-seals` freshness check together with `check-generated-project-automation`,
`check-generated-workflow-lint`, `check-migration-hashes`, and `check-security-negative-probes`.
None of these gates may be waived to publish.

---

## Part 2 — Release procedure

Phases are ordered. Phases 1–2 are local and reversible. Phase 3 writes to the remote but is
re-enterable. Phase 5 writes immutable remote tags, correctable only by deleting them deliberately.
Phase 6 is irreversible.

**Automation boundary.** Phases 1–4 are executable by a coding assistant: every step is a `make`
target with a red/green verdict, split branches are mutable, and no tag leaves the machine. Phases
5–7 are operator-only — sealing, publication, and close-out each require a judgement that is
expensive or impossible to unwind. An assistant running this procedure stops after Phase 4b and
reports.

### Phase 1 — Stamp the version

**Work on the integration branch** (the release branch, e.g. `v88`) for Phases 1–6: the release
commit and the `X.Y.Z` tag both live there, and it is the `<integration-branch>` passed to
`make ci-e2e`. Nothing merges into `main` (or any intermediate branch) until
[Phase 7](#phase-7--close-out). Merge with a merge commit or fast-forward, never squash or rebase —
either rewrites the tagged commit, leaving the published tag outside `main`'s history.

Refresh the supply-chain pins before stamping — the refresh mutates tracked files, so it belongs in
the release commit whose bytes [Part 1](#part-1--publish-quality-check) validates below:

```bash
make refresh-action-pins     # CHECK=1 reports stale pins without writing anything
git diff .github/workflows scripts/sync_ci_gate_jobs.py
```

Every third-party `uses:` in `.github/workflows/` is pinned to a commit SHA, so the pins are only as
fresh as the last release that refreshed them. The tool resolves each action's latest release, moves
the generated hosted jobs' pins through `scripts/sync_ci_gate_jobs.py`'s constants and its
regenerated region, and rewrites every other pin in place; review the diff, since a major-version
move can change action inputs. It needs network access and is not a registered gate, so no CI
context runs it.

Then stamp the version:

```bash
make bump-version X.Y.Z
```

This writes `VERSION` and propagates it to every package, module manifest, and core snapshot; the
`quickscale-core` lockstep pin is derived from `VERSION`
([§1.1](#11-version-and-manifest-integrity)). Review
`contract_vintage.minimum` if a module genuinely gained manual adoption steps. Stage every tracked
change — the refreshed pins and the version stamp must both be in this commit — inspect the staged
set, and commit the release state with the conventional subject:

```bash
git add --update
git diff --cached --stat
git commit -m "vX.Y.Z: QuickScale X.Y.Z"
```

Confirm `git status --short` is empty before running
[Part 1](#part-1--publish-quality-check): its verdicts and the Phase 2 tag both belong to this exact
commit, so an unstaged refresh would ship the old pins. Do not proceed on a red gate.

### Phase 2 — Create the core tag locally

```bash
git tag X.Y.Z          # local only — DO NOT push
```

Tags are bare `X.Y.Z`. **Never run `git push --tags`**: it can push this tag and trigger
publication before the modules are ready. Every push in this procedure names its ref explicitly.

### Phase 3 — Publish the split branches (re-enterable)

Split branches are **mutable working artifacts**. This phase is designed to be repeated as many
times as verification requires — that is the point, not a failure path. Before the first mutating
call, configure repository-local credentials and identity (publication disables system/global Git
config and fails once when any value is absent):

```bash
git config --local credential.helper '<credential-helper>'
git config --local user.name  '<name>'
git config --local user.email '<email>'
```

Keep credentials in the helper or an SSH agent — never in a remote URL or command argument.

Publish every module that status reports as outdated. On a normal first pass that is all twelve
existing split branches; an absent or unobservable branch must be recovered first. On a re-entry
from [Phase 4a/4b](#re-entry-loop-for-phase-4a4b-defects) the outdated set is normally a subset.
One command handles that set:

```bash
make publish-modules                                        # every outdated module, fresh lease each
git tag -f X.Y.Z                                            # re-point the local tag (see below)
make publish-module-status                                  # confirm: every branch is up to date
```

`make publish-modules` walks the shipped-module inventory serially. For each module it observes the remote
split-branch SHA live, skips the module if that already equals its local split, and otherwise requires that
SHA to be an ancestor of the local split before publishing that exact split commit with it as the
force-with-lease expectation; a mutable local branch name is never the push source.
A non-ancestor tip stops the batch before any further push and names the module; single-module publication
enforces the same ancestry rule. The batch also stops at any absent or unobservable remote branch and ends
by printing status.

Every publish records a `Split '…' into commit '…'` merge on the integration branch (`git subtree split
--rejoin`). The merge leaves the tree byte-identical but moves `HEAD` off the `X.Y.Z` tag, and every
mutating flow — the next publish, and sealing — requires the tag at `HEAD`. The batch checks the gate once
and then refuses to continue if the `HEAD` tree changes, so all modules come from the gated bytes; when it
has published anything — including a batch that stopped partway — it prints the `git tag -f X.Y.Z` to
run. The tag is still local, so moving it is free. After a partial batch, re-tag and re-run: modules already
published are skipped. Commit nothing between the batch and the re-tag: the tag must land on the rejoin
merge, not on new work.

`make publish-module-status` reports four live-remote states: up to date, outdated, unpublished
(the remote branch was confirmed absent), and unobservable. For each outdated module whose existing
remote tip was observed, it prints a ready-to-paste `make publish-module …` line with the full
40-hex SHA already filled in. An absent branch is not publication authorization and must be restored
through maintainer recovery; an unobservable branch requires restoring remote access and re-running
status. Neither state emits a publish command that is guaranteed to fail.

A module whose `splits/<module>-module/X.Y.Z` seal tag no longer points at its current split is
reported as **sealed but stale** by `make publish-module-status`; the release seal check also fails
when the published split branch tip no longer carries the seal's tree. Correct either state before
publishing through the [Phase 5](#phase-5--seal-the-split-tags) reseal path.

**Then verify before sealing.** Phases 4a and 4b below are the verification loop; a failure there means fixing
the cause, re-running the quality gate, and republishing whatever status then reports as outdated, per the
[re-entry loop](#re-entry-loop-for-phase-4a4b-defects). Nothing is consumed by iterating.

### Phase 4a — Verify by generated project

A locally installed build resolves its own unpublished wheels, so install from the repository first:

```bash
make install            # builds the wheels and stages <venv>/quickscale_wheels
quickscale --version    # expect X.Y.Z
```

Without that staged wheelhouse every generated project pins `quickscale-core` and `quickscale-ui`
versions PyPI does not have yet and `quickscale apply` fails at `poetry lock`. `QS_LOCAL_WHEELHOUSE` overrides
the location with an absolute directory.

```bash
quickscale plan myapp        # interactive: theme, modules, Docker options
cd myapp
quickscale apply --split-refs-from-branches
quickscale manage createsuperuser
```

The container refuses to start while any selected module's startup checks fail. A selection that
includes `billing`, `notifications`, or `analytics` gates those checks on vendor credentials, so
export the test-only values the repository's installed-wheel lifecycle E2E uses
(`quickscale_cli/tests/test_e2e_installed_wheel_lifecycle.py`) before `quickscale apply`; Docker
Compose forwards them into the backend container:

```bash
export STRIPE_PUBLISHABLE_KEY=pk_test_installed_wheel
export STRIPE_SECRET_KEY=sk_test_installed_wheel
export QS_BILLING_WEBHOOK_SECRET=whsec_test_installed_wheel
export RESEND_API_KEY=re_test_installed_wheel
export QS_NOTIFICATIONS_WEBHOOK_SECRET=whsec_YWFhYWFhYWFhYWFhYWFhYQ==
export POSTHOG_API_KEY=ph_test_installed_wheel
```

`quickscale manage createsuperuser` needs a TTY; a non-interactive run self-skips it, and the same
user can be created inside the container with
`quickscale manage shell -c "from django.contrib.auth import get_user_model; get_user_model().objects.create_superuser('<username>', '<email>', '<password>')"`.

`--split-refs-from-branches` embeds every module from its own `splits/<module>-module` branch. It
derives the same mapping you would otherwise type as a dozen repeated `--split-ref MODULE=REF`
arguments, and covers the embed set exactly by construction, so it can neither miss a module nor
name one that is not being embedded. Use repeated `--split-ref` only when some module needs a ref
that is *not* its own split branch.

Until the immutable tags exist, embedding needs one of those two flags, because the default embed path
resolves `splits/<module>-module/X.Y.Z` and fails closed when that tag is absent
([decisions.md Rule 5](release_gates_policy.md#module-version-lockstep)). Overrides must cover **exactly** the
modules being added, they resolve refs on `origin` rather than your working tree, and a local-only
integration branch is therefore not a usable value — which is why Phase 3 comes first.

Services start during `apply`. The site serves on **http://localhost:8000**. Walk the public
surface: `/`, `/blog`, `/listings`, `/orgs`, `/crm`, `/forms`, `/profile`, `/settings`, `/social`,
`/social/embeds`, `/admin/`, `/healthcheck/`. There is no demo-data seeder, so add a post and a
listing through `/admin/` to exercise the public pages. Keep the generated `quickscale.yml` if you
want the same site shape next release.

### Phase 4b — Verify by deployment

Deploy the same generated project from Phase 4a. Replace `myapp` with your project slug; it is also
the Railway app service name.

**Step 0 — Rehearse the image locally.** From the Phase 4a project, create `.env.prod.local` as
described in [railway.md § Test locally before deploying](../deployment/railway.md#test-locally-before-deploying)
and run `make prod-local` until it reaches `/ready/` 200. The rehearsal builds the production image,
runs the pre-deploy and serving steps against a disposable database on the Compose server, and names
every missing module credential at the serving preflight. It reads `.env` and `.env.prod.local`,
so put the Phase 4a test-only module credentials in one of those files; the target does not forward
a shell export. It MUST pass before Step 1: a failure fixed here costs no Railway deployment.

**Step 1 — Deploy.** From the project directory, choosing *create a new project* when prompted:

```bash
cd myapp
quickscale deploy railway
```

It must finish with `✅ Deployment process completed successfully!` and no `⚠️ Warning` lines. The
deploy also provisions the restricted runtime database role: it sets `QS_RUNTIME_DB_ROLE`,
`QS_RUNTIME_DB_PASSWORD`, and `QS_RUNTIME_DB_URL`. It applies the project contract's service
settings through the Railway API, reads them back, and refuses a mismatch before deploying; the
applied pre-deploy command runs `./predeploy.sh` (runtime-role provisioning, migrations and the
cache table) before the new deployment starts, and the generated `start.sh` strips the superuser and dedicated backup URLs before serving under the
restricted role
([railway.md §Runtime Role Setup](../deployment/railway.md#runtime-role-setup)).
There is no manual database step.

The verification deployment must also satisfy the production media contract: a project whose
`storage` module still uses its default `local` backend refuses to serve, because container-local
media is lost on redeploy. Configure S3-compatible object storage for this deployment, or set
`QS_ALLOW_LOCAL_MEDIA=1` on this test service only; a production service uses external
storage and never sets that flag.

The deploy's variable batch covers the core variables only. For a selection with vendor-backed
modules, expect the first boot to fail its module startup checks until the Phase 4a test-only
credentials are set on the application service; `railway redeploy --service myapp` then picks them
up ([railway.md § Module Vendor Credentials](../deployment/railway.md#module-vendor-credentials)).
Run without a TTY, the deploy's initialization creates the Railway project non-interactively and
names it automatically; record the created project for cleanup. A directory already linked with
`railway link` is reused, so a pre-linked project is not initialized again
([railway.md § Deployment Workflow](../deployment/railway.md#deployment-workflow)).

**Step 2 — Watch it boot.**

```bash
railway logs --service myapp
```

Pass: `✅ Runtime role 'quickscale_runtime' created`, then pre-deploy migrations and the cache table
complete, then `Booting worker` with no traceback, and `/healthcheck/` plus `/ready/` green in the
dashboard. The first deploy takes 5–10 minutes.

**Step 3 — Create a superuser.**

```bash
railway ssh --service myapp python manage.py createsuperuser
```

Use `railway ssh`, which runs inside the deployed container; its first use asks you to create an SSH
key (`ssh-keygen -t ed25519`) and then retry. `railway run` would run on your machine, which cannot
reach the `*.railway.internal` database host. To avoid SSH, set `DJANGO_SUPERUSER_USERNAME`,
`DJANGO_SUPERUSER_EMAIL`, and `DJANGO_SUPERUSER_PASSWORD` as Railway variables instead; `start.sh`
creates the user on the next deploy.

**Step 4 — Exercise the site.** Open the URL from the deploy summary and walk the same routes as
Phase 4a, including `/admin/`.

**Cleanup.** When the loop is finished, delete the Railway project in the dashboard or with
`railway delete --project <name-or-id> --yes` (the deletion is scheduled, not immediate). A re-run
in the same linked directory reuses that project; a fresh project requires an unlinked directory
or deleting the previous one first, and the free tier allows two.

A failure in any step is routed by its cause: a wrong Railway setting is an environment defect
(re-entry step 4); anything the CLI or the generated project gets wrong is a repository defect
(re-entry step 2). See [railway.md](../deployment/railway.md#runtime-role-setup) for troubleshooting.

#### Re-entry loop for Phase 4a/4b defects

Any defect found in Phase 4a or 4b is fixed before sealing and is **never carried past Phase 5**. Fix the
cause where it lives, then replay forward. This loop is written to be executed literally, by a person or by a
coding assistant.

**Loop until Phase 4a and 4b both pass with zero defects:**

1. Run [Phase 4a](#phase-4a--verify-by-generated-project). If it passes, run
   [Phase 4b](#phase-4b--verify-by-deployment). If both pass with no defect, **exit the loop** and go to
   [Phase 5](#phase-5--seal-the-split-tags). Otherwise take the first defect and route it: if its cause is
   a tracked file in this repository, go to step 2; if it is Phase 4b environment state, go to step 4.

2. **Repository defect** — the cause is a tracked file, whether under `quickscale_modules/<module>/` or in
   `quickscale_core/`, `quickscale_cli/`, or `quickscale/`. This also covers a failing `make test`, a bad
   `quickscale apply`, and wrong wheel contents. Fix and commit. Because publication requires a tag at `HEAD`
   matching `VERSION`, keep the same `X.Y.Z` and recreate the local tag after the commit:

   ```bash
   git tag -d X.Y.Z && git tag X.Y.Z    # local only — still never pushed
   ```

   Re-run [Part 1](#part-1--publish-quality-check) in full: a verdict earned before the fix does not carry
   over to the new bytes. Then go to step 3.

3. **Republish exactly what changed.** Run `make publish-modules`, per
   [Phase 3](#phase-3--publish-the-split-branches-re-enterable): it republishes only modules whose split
   changed. Do not decide by hand which modules were affected. If it published anything, run the
   `git tag -f X.Y.Z` it prints.

   A split branch carries only its own `quickscale_modules/<module>/` subtree, so a fix confined to core, the
   CLI, or the generator leaves all twelve branches byte-identical and status reports every module up to date.
   That is the expected result, not a missed step: there is nothing to republish, and you return to step 1
   with the rebuilt install from Phase 4a.

4. **Deployment-environment defect** (Phase 4b only) — the cause is outside the repository: a missing runtime
   role, a wrong Railway variable, a deleted Postgres service. Fix the environment, re-deploy, and go to
   step 1. No commit, no tag, and no republish are involved.

Nothing is consumed by iterating: split branches are mutable, no tag is pushed, and the version is not spent
until [Phase 6](#phase-6--publish). If the same defect survives two passes, stop and escalate rather than
looping again — a repeating failure means the cause was located in the wrong layer at step 2.

This loop runs **before** any tag is sealed. The superficially similar loop for a mistake discovered *after*
sealing is narrower and is described in [Phase 5](#phase-5--seal-the-split-tags) and the
[re-entrancy summary](#re-entrancy-summary); it additionally requires deleting the affected split tags.

<a id="downstream-site-re-entry"></a>

#### Downstream-site re-entry after a fix

An existing or migrated site that must carry a fix before publication re-enters here. A module fix
is republished through [Phase 3](#phase-3--publish-the-split-branches-re-enterable) and, when its
immutable tag already exists but the version is unpublished, the affected
`splits/<module>-module/X.Y.Z` tags are deleted and recreated through
[Phase 5](#phase-5--seal-the-split-tags); `quickscale update` refuses a split branch that moved
past its seal. A core fix rebuilds the core wheel with `make build-core`; a UI fix builds the UI package wheel
(`make build`, or `cd quickscale_ui && poetry build`). Replace the changed wheel under
`.quickscale/wheels/` and re-lock. A generated-file fix is adopted by the site by hand and
recorded with `quickscale apply --confirm-contract-adoption` (or `quickscale update`).

### Phase 5 — Seal the split tags

```bash
make seal-modules VERSION=X.Y.Z
```

This creates and pushes the twelve immutable split tags. It takes no expected-SHA input: it samples
each branch tip, rereads it, requires the tag to be absent or already at the intended commit, and
verifies after pushing.

Then verify twelve-of-twelve seals and a clean installed all-module apply with **no override**:

```bash
make seal-status VERSION=X.Y.Z
quickscale apply        # no --split-ref, no --split-refs-from-branches, no other override
```

**Sealing is still correctable.** A tag is permanent at PyPI publication, not at push. Until
Phase 6, fix a sealed mistake by deleting the affected remote and local tags, returning to Phase 3,
and resealing ([decisions.md Rule 4](release_gates_policy.md#module-version-lockstep)). The tooling refuses to
move a tag on its own; the deletion is the explicit, deliberate override.

### Phase 6 — Publish

Last chance to reword the `- vX.Y.Z` CHANGELOG line and drop the "prepared" labelling from the
release note — the workflow reads that line for the GitHub Release body at publish time.

```bash
git push origin X.Y.Z
```

**This is the irreversible step.** The tag push triggers `publish.yml`, which verifies the tag
against `VERSION`, re-runs the full gate set, builds one candidate with path dependencies rewritten
to `^X.Y.Z`, verifies its file/SHA-256 manifest and installs its exact wheels in an isolated job,
publishes that verified artifact to TestPyPI, confirms every candidate filename and SHA-256 there,
and only then promotes it to PyPI via Trusted Publishing, reconciles every pinned distribution's
indexed filenames and SHA-256 against the verified candidate, and creates the GitHub Release with
those artifacts attached. The TestPyPI upload is a blocking staging step: a failed upload, a
missing file or a different digest stops the workflow before the PyPI job starts.

Do **not** also run `make publish-prod` / `scripts/publish.sh prod`. That is a separate manual
upload path for out-of-band situations; running both double-publishes the same version. Pick the tag
push. The manual path now builds or consumes one verified candidate and smokes that exact bundle
before uploading; pass `--manifest PATH --dist-dir PATH` to use a candidate produced and verified
elsewhere. It still must not be combined with the tag push for the same version, and production-only
manual publication keeps its verified-candidate exact-file check and operator approval without
requiring a TestPyPI round.

If the manual `scripts/publish.sh` path is interrupted or fails during a fresh build, it restores
every prepared `pyproject.toml` from its `.backup` sibling before exiting. When that restore fails,
the backup remains in place as recovery evidence; `scripts/prepare_publish.py restore` is the
explicit recovery step, and a later prepare refuses to overwrite a backup that matches neither the
original file nor its prepared form.

After this point the version is spent: a published release can be yanked, never recalled, and a
defect costs a new version.

### Phase 7 — Close out

- [ ] Open the release PR from the integration branch into `main`.
- [ ] Run the closeout check from the tagged, clean checkout, using the publish run's
      `release-candidate` artifact unpacked outside the tree:

      ```bash
      CANDIDATE=/path/to/unpacked/release-candidate  # replace with the unpacked artifact path
      poetry run python scripts/check_release_closeout.py \
          --repo-root . \
          --manifest "$CANDIDATE/release-candidate.json" \
          --dist-dir "$CANDIDATE/dist" \
          --output "$CANDIDATE/release-closeout.json" \
          --retries 5 --retry-delay 30
      ```

      It must exit 0 and the attached record must say `"mode": "live"`. It verifies the candidate
      and its checksum companion again, re-runs the installed-artifact smoke on the exact wheels,
      requires the checked-out revision to be tagged with the release version on a clean tree, and
      records the release source revision, the candidate manifest, the install result and each
      index's observed filename, version and SHA-256. A missing, changed or additional file blocks
      closeout. Attach `release-closeout.json` to the release PR. The check re-runs the
      installed-artifact smoke, whose interpreter must import `packaging` and `poetry-core` and
      whose path must contain no whitespace; the hosted candidate-smoke job installs both. In a
      fresh project environment install them first:
      `poetry run pip install packaging poetry-core`. Name `--output` outside the candidate's
      `dist/` and, for a live run, outside the tagged checkout, distinct from its manifest,
      checksum companion and evidence inputs. Use the immutable candidate artifact from the
      publish run; do not rebuild or edit it while the check runs. A manual
      `publish.sh prod|full` run reuses the manifest, checksum companion and distribution
      directory that run produced or was supplied; retain that exact set and do not rebuild it.
      `--index-fixture <file>` replaces only the index reads with fixture payloads, and
      `--install-evidence <file>` consumes a recorded result for the same manifest; together they
      form an offline rehearsal whose `"mode": "dry-run"` record is not release evidence. A live
      closeout uses `--dist-dir`. `--production-only` attests PyPI alone for the documented manual
      production-only path.
- [ ] Confirm the GitHub Release links the public note.
- [ ] Update the `CHANGELOG.md` entry to published wording if anything still reads as prepared.
- [ ] The sealed split tags and the published release now correspond exactly. **Leave them alone** —
      they are the released identity and are never re-pointed.

---

## Re-entrancy summary

| Artifact | Mutable until | How to correct |
|---|---|---|
| Local release commit and tag | always (pre-push) | amend; `git tag -d X.Y.Z` |
| `splits/<module>-module` branches | always | `make publish-modules` (fresh lease and fast-forward check per module) |
| `splits/<module>-module/X.Y.Z` tags | PyPI publication | delete remote + local tag, republish branch, reseal |
| PyPI distributions and the GitHub Release | never | ship a new version |

Split-tag permanence rests on client-side fail-closed checks and ordinary transport permissions, not
a server-side policy; a force-privileged maintainer can still move a tag. That residual is accepted
and recorded in [decisions.md](release_gates_policy.md#module-version-lockstep).

## Ordering rationale

Publishing core before the split branches carry matching manifests ships a `quickscale apply` that
fails for every user selecting any module, because an embedded manifest whose version differs from
the running core is a hard error. `publish.yml` does not enforce this ordering — it only keeps
namespaced split tags from triggering publication — so the ordering is the operator's obligation.
