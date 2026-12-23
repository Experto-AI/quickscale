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

`make check-release` owns the local version and manifest integrity checks: its release preflight
runs the VERSION parity check across every package and module manifest, and its static gate lane
runs the core-compatibility gate and the contract-vintage gate. The candidate-build lane builds
the wheels and runs `scripts/check_core_wheel_manifests.py` against the source root, which checks
bundled wheel-manifest parity.

The `quickscale-core` lockstep pin is **derived**, not hand-maintained. Module manifests list the
bare `quickscale-core` name (rule 39); the bounded pin a generated project receives is derived from
`VERSION` — floor = the release being published, ceiling = the next minor, for `0.88.0`,
`quickscale-core>=0.88.0,<0.89.0`. The core-compatibility gate asserts the exact specifier owned by
the module `pyproject.toml` against `VERSION`, so a stale pin is a red gate rather than something to
catch by eye. The e2e constraint literal derives from `VERSION` for the same reason.

Note that `scripts/sync_module_manifests.py` only materializes a module-owned `module.yml` into
the bundled data directory the wheel ships; the publish build runs it before the core wheel build.
Manifests carry no pin to restamp — the dependency name stays bare and the specifier
lives in the module `pyproject.toml` — so the core-compatibility gate covers that surface.

A module vintage's `minimum` is **not** a lockstep field: it is the adoption boundary for module-specific contracts; leave it alone and give a genuinely new manual adoption step its own id instead.
Contract changes are declared once in the shipping release's file,
`quickscale_core/src/quickscale_core/data/contract_steps/<major.minor.patch>.yml` (the
`project_contract.yml` beside it stays the index): every change to a template the generator
emits, every generator change that alters the emitted file set — the gate derives its watched
set from the generator's emission mapping and evaluates a generator-touching revision with
its own code — every change to a public module of `quickscale_core.runtime`, and, from the
`runtime_adoption_since` boundary, every change under a shipped module's `src/` runtime tree
must add its adoption step in that release file under a new step id in the same change (the gate
compares the base and head trees, not individual commits); a private runtime
module is an internal refactor and stays outside the rule. The runtime watch applies when either
compared declaration carries `runtime_watch_since`; a range whose base tree predates the
declaration stays exempt. A comment- or docstring-only Python edit changes no
behavior and may carry an `informational` step; the gate filters it from the runtime watch. Any other
new step for a runtime change cannot be `informational`: a core runtime change is `package` with its
`package_minimum` or `manual`, while a shipped module runtime change is `manual` and its content
check carries a target under `modules/<name>/` for every changed module, because the core pin does
not prove the embedded copy.
A module vintage whose text changes needs a new id in its release-file entry. A module carries at most one vintage in the shipped tree: while the entry is in the release in progress, replace it under the fresh id; renewing an entry in an already released file has no supported path yet — record it as a follow-up rather than rewriting that file or adding a second entry.
An existing project step's class, content/hash check (including every target and its optionality),
package minimum, supersession, structured-evidence marker, or lockstep witness minimum release
threshold is its evidence: changing one under the same id must reissue the step, while a prose-only
edit keeps its id only with an explicit `prose_only: true` marker. That identity rule applies when
either compared declaration carries `step_identity_since`. A step's identity is `<release>/<name>`, unique in its
release file; a new legacy id must stay unused elsewhere while legacy ids remain readable
aliases, or an adopted project could pass a different step. The contract-vintage gate in the
static lane fails when any does not. A changed contract gets a new id so already-adopted projects are flagged again. Existing-project `update`, `apply`, and Railway deploy enforce the project-level steps
and the module declarations before mutation; `apply` and `update` record every step they can prove
(verified manual targets, informational steps, pin-proven package steps, and the managed/region
steps they write) in `.quickscale/state.yml` with no flag, and `--confirm-contract-adoption`
proceeds for one invocation while recording only the steps whose check passes and naming each
failing target. `--acknowledge-contract-vintage` is a one-invocation assertion that the operator
completed the steps, not permission to omit the declaration. The gate's range base is selected in
order from an explicit `--base-ref`, then `PROJECT_VINTAGE_BASE_REF`, then the GitHub event base,
then `GITHUB_BASE_REF`; when none of those is set, the resolver's last-resort fallback is the
highest-version release tag strictly ancestral to the head being checked (a tag at that head is
excluded), or that head's root commit when no release tag is eligible; the publish path sets no
base prefix of its own.

### 1.2 Release-tier validation

Verification is branch-first. A local green run is the **pre-push filter**; the hosted
`verify.yml` run that `ci.yml` triggers on the release-branch push is the **authoritative
release evidence** on those exact bytes. The local command below earns the push — it never
replaces the hosted verdict, and nothing in Part 2 proceeds on a red hosted run.
`make check-release` is the release-tier command before and after the stamp: it runs every
hosted `verify.yml` lane locally except the publish-only seal-freshness step, so it never
reads seals. Every later reference to the full Part 1 gate means this command.

```bash
_QS_E2E_INTEGRATION_REF=<release-branch> make check-release
```

Pass `_QS_E2E_INTEGRATION_REF` explicitly — the default is a previous release branch and the
provenance banner will otherwise compare against the wrong ref. `make check-release` is always
a full run: it refuses scoping and runs the hosted lanes, including E2E and the dedicated
BYPASSRLS lane, once. The target owns the lane list and the exact pytest invocations, so this
document does not restate them and there is no second copy to drift. The VERSION parity preflight
stops the run before any lane on failure. Within the static lane, a failed install stage stops that
lane before its gates. By default the static lane starts every gate concurrently, joins them, and
reports every failing gate; with `CI_PARALLEL=0` its gates run serially and the lane stops at the
first failure. The database stages overlap by default and are joined, each reporting its own result;
with `CI_PARALLEL=0` they run in order and the lane stops at the first failure. Across lanes, the
driver continues to independent lanes and its summary reports every failing lane.

The generated-project proof is non-skippable: acceptance is **one pass, zero skips**.

Seal freshness is a publish step, not part of the gate: `make release-check-module-seals` runs
in Phase 5 after sealing and before the push. Any edit after a `make check-release` run voids
its verdict; run it again on the edited tree. The local verdict is a pre-push filter only: the
pushed bytes still owe a green hosted `verify.yml` run before Part 2 moves on.
Once per release, before the last run, also run `scripts/check_ai_hydration.py` (not a gate: [release check](ai_hydration_topology.md#release-check)).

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
immediately before upload. Its member suites run under the root Poetry interpreter captured at the repository root, so a fresh shell resolves the project environment, not a member-local one. Candidate creation and verification run their metadata checks through `poetry run`, so the Poetry project environment needs `markdown-it-py`, `mdit-py-plugins` and `readme-renderer[md]` independently of the smoke interpreter. The smoke interpreter is the caller's `PYTHON` when set, otherwise the
project environment, Poetry's own interpreter, or `python3`; if none imports `packaging`, `poetry-core`, `markdown-it-py`, `mdit-py-plugins` and
`readme-renderer[md]` (render-probed) within the project's Python range, the path provisions a temporary smoke venv with
those packages and fails closed only when no compatible provisioning route is available. A retry
reuses the same retained candidate with `--manifest`/`--dist-dir`; Poetry skips files already
present, and `test`/`full` reconcile every candidate file's indexed TestPyPI SHA-256 after
staging, so different skipped bytes fail instead of reporting success or offering promotion;
`prod`/`full` reconcile the same files on PyPI. A `test`-only run publishes to TestPyPI and does
not establish PyPI byte equality. A locally built candidate can be checked with
`poetry run python scripts/release_candidate.py verify --repo-root . --dist-dir <dir> --manifest
<manifest>`: it rejects a missing, extra or mutated artifact, verifies every wheel's and sdist's
coordinated dependency ranges against the source declaration, refuses a coordinated sibling
path or direct reference, and rejects a wheel with a relative-link long description. With `--build-sdists` it also builds a wheel from each archived sdist
with its supported backend and checks that rebuilt wheel's dependency ranges and console/GUI entry
points against the source package. The same verification plus the installed probes is available through
`PYTHON=python _QS_CANDIDATE_DIST_DIR="$PWD/dist"
_QS_CANDIDATE_MANIFEST="$PWD/release-candidate.json" make smoke-install` in a Poetry-free shell
(candidate mode requires absolute paths plus `packaging`, `poetry-core`, `markdown-it-py`, `mdit-py-plugins` and `readme-renderer[md]` for that interpreter;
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

`publish.yml` carries no gate of its own: it verifies the tag against `VERSION`, calls the
same shared `verify.yml` the release branch ran, and publishes the candidate that workflow
built, by the [publish-path full-coverage decision](release_gates_policy.md#publish-path-gate-coverage) — publish does not
trust upstream, so the tag run re-verifies the tagged commit end to end. A gate failing there is a real defect: before the tag push, close it by fixing the cause on the
release branch (see the [Phase 6 failure loop](#phase-6--publish)); after the push, the loop no longer applies and a defect costs a new version. Never close it by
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

Phases are ordered, and the procedure runs **branch-first**, step by step:

1. Task branches merge into the release branch after their local gates (Phase 1 entry).
2. Push the release branch and fix there until the hosted `verify.yml` run is green on GitHub
   (Phase 1 entry).
3. Stamp and seal on the release branch, push the stamped tree, and get a green hosted run on
   those bytes (Phases 1–5; restamp on any package or module change).
4. Merge the release branch into `develop` with `git merge --no-ff` and push `develop` — a
   confirmation run only (Phase 6).
5. Create the annotated release tag on that merge commit and push it explicitly — the
   irreversible publish (Phase 6).
6. Bring `main` to the tagged merge through the Phase 7 release pull request from `develop`,
   with the closeout record attached (Phase 7).

Phase 1 pushes only the named release branch (mutable and re-enterable); the Phase 2 core
tooling tag stays local and is never pushed. Phase 3 writes the mutable split branches to the
remote and is re-enterable. Phase 5 pushes the immutable versioned split seal tags,
correctable only by deleting them deliberately. Phase 6 pushes the annotated core release
tag and is irreversible.

**Automation boundary.** Phases 1–4 are executable by a coding assistant in a session authorized
for those pushes: every step is a `make`
target with a red/green verdict, split branches are mutable, every push names its ref
explicitly, and no core version tag leaves the machine until Phase 6 (the Phase 5 split seal
tags are remote versioned tags). Phases
5–7 are operator-only — sealing, publication, and close-out each require a judgement that is
expensive or impossible to unwind. An assistant running this procedure stops after Phase 4b and
reports.

### Phase 1 — Stamp the version

**Fill the release branch first (steps 1–2).** Work on the release branch (e.g. `v90`) for
Phases 1–6. Merge each completed task branch into it after that task's local gates pass. The
**pre-seal filter** — the one local filter this procedure defines, here at the Phase 1
stamp/resume point — is the §1.2 local `make check-release` run, which includes the §1.1
version and manifest integrity checks. Seal freshness is a separate publish step, so the same
command runs before and after the stamp (see §1.2). Later phases run this same named filter;
they do not restate it or substitute a subset.
Run that filter on the current release tip every time this phase is entered or resumed — a
verdict earned on earlier bytes does not carry over. Distinguish the resume state before any
push. On an **unstamped** tip (`VERSION` is still the previous release) no seal decision
applies — the previous release's seals are not this candidate's, and routing them into repair
would delete published tags: the filter pass is followed by the push below, and a hosted-red
retry on an unstamped tip likewise re-runs only the filter before pushing again. On a
**stamped** tip (`VERSION` equals the release being published) decide by positive seal
observation — never by the `publish-module-status` label alone (that diagnostic reads an
unobservable seal as `unsealed`): first `git fetch origin` (with tags), then run the
read-only `make release-check-module-seals` as the decision probe (no `VERSION=` argument:
the recipe reads the checkout's `VERSION` file, which a stamped tip has already set to this
release; this probe alone is not the full Part 1 gate, which is `make check-release` (see §1.2)).
Exit 0 — every seal fresh, or confirmed absent — takes the forward path: that filter pass is
followed by the push below. A stale seal named in its report takes the repair path: do not
push from here; correct through the
[Phase 5 order](#phase-5--seal-the-split-tags) first (delete the affected seals, republish,
reseal), whose final step is the push of the corrected stamped tip. An unobservable result
stops the decision: restore remote access or fetch the missing refs and re-run the probe —
unknown is not absent and never takes the forward path. Otherwise push the
branch, naming the ref explicitly and disabling tag following so an unrelated local tag can
never ride along:

```bash
git push --no-follow-tags origin <release-branch>    # explicit ref only — never --tags, never --all
```

`ci.yml` calls `verify.yml` on a push to a `v[0-9]*` release branch. Fix defects on the
release branch, re-run the pre-seal filter on the corrected tip (a verdict from the previous
tip does not carry over), and on a stamped tip send that corrected tip back through the
seal-state decision above before pushing again — if the fix staled a provisional seal, do
not push: correct through the Phase 5 order first, whose final step is the push. Otherwise
push again, and
repeat until that hosted run is green; the hosted
run, not the pre-seal filter, is the release evidence for the unstamped tree. Only then stamp. The
`<release-branch>` is also the ref passed to `make check-release` in §1.2. Nothing merges into `main`
until [Phase 7](#phase-7--close-out); the `develop` merge in Phase 6 is confirmation only and
does not move `main`. Merge task branches with a merge commit or fast-forward, never squash or
rebase — either rewrites commits that must stay reachable from the tagged merge when it enters
`main`'s history.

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
the module vintage's release-file entry if a module genuinely gained manual adoption steps. Stage every tracked
change — the refreshed pins and the version stamp must both be in this commit — inspect the staged
set, and commit the release state with the conventional subject:

```bash
git add --update
git diff --cached --stat
git commit -m "vX.Y.Z: QuickScale X.Y.Z"
```

Confirm `git status --short` is empty before running the **pre-seal filter** defined above
on the stamped commit: its local verdicts and the Phase 2 local tag both belong to this exact
commit, so an unstaged refresh would ship the old pins. The full
[Part 1](#part-1--publish-quality-check) gate is `make check-release`, the same command before
and after the stamp; seal freshness is the separate publish step `make release-check-module-seals`
that Phase 5 runs after sealing and before the push. On a resume whose provisional seal is
stale, the pre-seal filter still runs here so the Phase 3/5 repair stays reachable. Do not
proceed on a red gate — local or hosted.

### Phase 2 — Create the core tag locally

```bash
git tag X.Y.Z          # local tooling tag only — DO NOT push
```

This lightweight, local-only tag is **not** the published release tag. It exists so the
mutating publish and seal tooling accepts `HEAD` as release-authoritative (`VERSION` matches a
tag at `HEAD`); Phases 3 and 5 cannot run without it. It is never pushed: in Phase 6 it is
deleted locally and replaced by the annotated tag created on the `develop` merge commit, which
is the tag that publishes.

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

Every publish records a `Split '…' into commit '…'` merge on the release branch (`git subtree split
--rejoin`). The merge leaves the tree byte-identical but moves `HEAD` off the `X.Y.Z` tag, and every
mutating flow — the next publish, and sealing — requires the tag at `HEAD`. The batch checks the gate once
and then refuses to continue if the `HEAD` tree changes, so all modules come from the gated bytes; when it
has published anything — including a batch that stopped partway — it prints the `git tag -f X.Y.Z` to
run. The tag is still the local Phase 2 tooling tag, never pushed, so moving it is free. After a partial batch, re-tag and re-run: modules already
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

Run from the **repository root**. The chosen project path must be **absent** before this
procedure starts — never plan into a pre-existing directory you did not create here: pick a
different slug, or a sibling path via `--output`, instead. Record the slug, path, and Compose
namespace (the slug itself, set explicitly on the apply below and reused for every teardown)
before planning, and record the **repository root** with them: while at the root, run
`git rev-parse --show-toplevel` and keep its output — below, `<repository-root>` is that
recorded absolute path, and every return to the root is an explicit `cd <repository-root>`,
whether the shell is inside the fixture, at a sibling fixture, or already at the root. Never
use `cd ..` or `cd -` for the return: both assume fixture depth or shell history the procedure
must not depend on. Also verify the daemon holds no retained volume for that namespace
(`docker volume ls --filter name=<slug>_` prints none; any match or an unreachable daemon
means choose a different slug or stop).

```bash
quickscale plan myapp        # interactive: theme, modules, Docker options
cd myapp
docker volume ls --filter name=myapp_    # expect header only — retained volume means new slug
COMPOSE_PROJECT_NAME=myapp quickscale apply --split-refs-from-branches
quickscale manage createsuperuser
```

With a sibling `--output` path instead of the default in-checkout directory, `cd` to that
recorded project path in place of `cd myapp`.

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
release branch is therefore not a usable value — which is why Phase 3 comes first.

Services start during `apply`. The site serves on **http://localhost:8000**. Walk the public
surface: `/`, `/blog`, `/listings`, `/orgs`, `/crm`, `/forms`, `/profile`, `/settings`, `/social`,
`/social/embeds`, `/admin/`, `/healthcheck/`. There is no demo-data seeder, so add a post and a
listing through `/admin/` to exercise the public pages. Keep the generated `quickscale.yml` if you
want the same site shape next release.

### Phase 4b — Verify by deployment

Deploy the same generated project from Phase 4a. Replace `myapp` with your project slug; it is also
the Railway app service name. Steps 0–4 and Cleanup run **inside that generated project
directory** — enter it with `cd <recorded Phase 4a project path>` (the path recorded at
Phase 4a; entering it again when already there is harmless). Before Phase 5, `cd <repository-root>`.

**Step 0 — Rehearse the image locally.** From the Phase 4a project, create `.env.prod.local` as
described in [railway.md § Test locally before deploying](../deployment/railway.md#test-locally-before-deploying)
and run `make prod-local` until it reaches `/ready/` 200. The rehearsal builds the production image,
runs the pre-deploy and serving steps against a disposable database on the Compose server, and names
every missing module credential at the serving preflight. It reads `.env` and `.env.prod.local`,
so put the Phase 4a test-only module credentials in one of those files; the target does not forward
a shell export. It MUST pass before Step 1: a failure fixed here costs no Railway deployment.

**Step 1 — Deploy.** Install the Railway Python SDK in the environment that runs the deploy (`pip install railway-sdk`): the CLI evaluates `.railway/railway.py` with that environment's `python3`, and a missing SDK fails the config plan before any settings write. From the Phase 4a project directory (`cd <recorded Phase 4a project path>` first if needed), choosing *create a new project* when prompted. Pass the recorded Phase 4a slug explicitly, so a sibling `--output` directory whose name differs from the slug cannot retarget the deploy:

```bash
quickscale deploy railway --project-name myapp
```

It must finish with `✅ Deployment process completed successfully!` and no `⚠️ Warning` lines. The deploy provisions the restricted runtime database role (`QS_RUNTIME_DB_ROLE`, `QS_RUNTIME_DB_PASSWORD`, `QS_RUNTIME_DB_URL`). It runs `railway config plan` on `.railway/railway.py`, refuses any plan that destroys an undeclared resource, applies the contract's settings with `railway config apply --yes`, reads the live service settings back on the same verified project, environment and service IDs and refuses the upload unless they match the contract, and only then uploads; the printed plan and apply output are apply evidence only, and that same-target live readback is the settings proof. The declared pre-deploy command runs `./predeploy.sh` (role, migrations, cache table) before the new deployment starts, and `start.sh` strips the superuser and dedicated backup URLs before serving under the restricted role ([railway.md §Runtime Role Setup](../deployment/railway.md#runtime-role-setup)). There is no manual database step.

The verification deployment must also satisfy the production media contract: a project whose
`storage` module still uses its default `local` backend refuses to serve, because container-local
media is lost on redeploy. Configure S3-compatible object storage for this deployment, or set
`QS_ALLOW_LOCAL_MEDIA=1` on this test service only; a production service uses external
storage and never sets that flag.

The deploy's variable batch covers the core variables only. For a selection with vendor-backed
modules, the deploy refuses before the IaC apply and upload while a required Phase 4a test-only
credential is missing on the application service; set each missing credential without triggering
a deployment, then rerun `quickscale deploy railway --project-name myapp` on the intended target ([railway.md § Module Vendor Credentials](../deployment/railway.md#module-vendor-credentials)).
Run without a TTY, the deploy's initialization creates the Railway project non-interactively and
names it automatically; record the created project for cleanup. A directory already linked with
`railway link` is reused, so a pre-linked project is not initialized again
([railway.md § Deployment Workflow](../deployment/railway.md#deployment-workflow)).

**Step 2 — Watch it boot.**

First verify in the Railway dashboard history for the proved project, environment and service that the deployment just submitted is the latest one, then watch that deployment:

```bash
railway logs --latest --project <project-id> --environment <environment-id> --service <app-service-id>
```

If it is no longer the latest, open the submitted deployment in the dashboard to inspect its logs instead. Service-name-only logs select the most recent successful deployment by default and never prove this submission.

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

1. Run [Phase 4a](#phase-4a--verify-by-generated-project) starting from the **repository
   root**: `cd <repository-root>` first, wherever the shell and fixture are — running
   the plan block from inside the fixture nests `myapp/myapp`. On a retry, reuse the recorded
   fixture (re-run its apply/verification steps from inside it) unless it is stale or
   unusable; only then remove the owned fixture (ownership proof: its `quickscale.yml` names
   the recorded slug) and plan a fresh owned one at the root. If it passes, run
   [Phase 4b](#phase-4b--verify-by-deployment). If both pass with no defect, **exit the loop** and go to
   [Phase 5](#phase-5--seal-the-split-tags). Otherwise take the first defect and route it: if its cause is
   a tracked file in this repository, go to step 2; if it is Phase 4b environment state, go to step 4.

2. **Repository defect** — the cause is a tracked file, whether under `quickscale_modules/<module>/` or in
   `quickscale_core/`, `quickscale_cli/`, or `quickscale/`. This also covers a failing `make test`, a bad
   `quickscale apply`, and wrong wheel contents. `cd <repository-root>` first — wherever the
   defect was found, nested fixture or sibling — then fix and commit. Because publication requires a tag at `HEAD`
   matching `VERSION`, keep the same `X.Y.Z` and recreate the local tag after the commit:

   ```bash
   git tag -d X.Y.Z && git tag X.Y.Z    # local tooling tag only — still never pushed
   ```

   Re-run the **pre-seal filter** — `make check-release` — on the new bytes; a verdict earned
   before the fix does not carry over. The command is seal-independent and may run before seal
   repair; a later byte change requires another `make check-release` verdict. If a provisional
   seal for this version already exists and the fix stales it, repair the stale seals through
   the [Phase 5 correction order](#phase-5--seal-the-split-tags) (delete the affected seals,
   republish, reseal) before the push, and run the publish seal-freshness step
   `make release-check-module-seals` after resealing and before the push. Then go to step 3.

3. **Republish exactly what changed.** Run `make publish-modules`, per
   [Phase 3](#phase-3--publish-the-split-branches-re-enterable): it republishes only modules whose split
   changed. Do not decide by hand which modules were affected. If it published anything, run the
   `git tag -f X.Y.Z` it prints.

   A split branch carries only its own `quickscale_modules/<module>/` subtree, so a fix confined to core, the
   CLI, or the generator leaves all twelve branches byte-identical and status reports every module up to date.
   That is the expected result, not a missed step: there is nothing to republish, and you return to step 1
   with the rebuilt install from Phase 4a.

4. **Deployment-environment defect** (Phase 4b only) — the cause is outside the repository: a missing runtime
   role, a wrong Railway variable, a deleted Postgres service. Fix the environment, re-deploy
   from the project directory, then `cd <repository-root>` and go to step 1 (reusing
   the recorded fixture per step 1). No commit, no tag, and no republish are involved.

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

Run this phase from the **repository root** — `cd <repository-root>` first (the path recorded
at Phase 4a), whether the shell is still in the Phase 4a project, at a sibling fixture, or
already at the root:

```bash
make seal-modules VERSION=X.Y.Z
```

This creates and pushes the twelve immutable split tags. It takes no expected-SHA input: it samples
each branch tip, rereads it, requires the tag to be absent or already at the intended commit, and
verifies after pushing.

Then verify twelve-of-twelve seals from the repository root (still at `<repository-root>`):
`make seal-status VERSION=X.Y.Z` prints every module sealed and fresh.

The override-free apply runs in a **fresh** all-module generated project — not the already
applied Phase 4a project, whose success would prove nothing about sealed-tag resolution, and
never in the maintainer checkout, which has no project `quickscale.yml`. Isolate it from any
earlier verification stack — this transition is idempotent, so it reads the same on first
entry and on a reseal re-entry: stop **every** still-running verification stack you own,
regardless of which directories remain — the Phase 4a stack and/or any previous fresh
sibling, including after an interruption that left the Phase 4a directory in place beside a
running sibling (in each project directory, `docker compose down` with that project's
recorded `COMPOSE_PROJECT_NAME` identity — the slug recorded at its apply) — so the fresh
apply does not bind the same host port. Verify each owned stack is actually down before
replanning (`docker ps --filter name=<identity>` prints no container for it; an unreachable
daemon proves nothing — stop).
Compose's named volumes survive `docker compose down`, and a first-start apply refuses a
volume left by the same namespace. A new slug and path alone do not allocate a new namespace:
an inherited `COMPOSE_PROJECT_NAME` overrides the directory-derived name. So give **every
pass a verified-unused effective namespace**: a new, previously unused slug and sibling path
per pass (first entry and every reseal re-entry), record it, and set
`COMPOSE_PROJECT_NAME=<fresh-project>` explicitly on both the apply and its teardown so the
same identity starts and stops the stack. Unused means **verified on the daemon before
apply**: `docker volume ls` for that identity prints no retained volume and no earlier
verification pass on this host recorded that name (Phase 4a's recorded namespace counts,
even though its stack is down) — any match, or a daemon that cannot be queried, means pick a
different identity or stop.
Delete a previous sibling only when it positively is the recorded fresh project from this
procedure (its `quickscale.yml` is present and names the slug you recorded); a path that
pre-existed your first entry is never yours to delete — pick a different slug instead. Plan
the fresh project **outside** the maintainer checkout (a sibling directory), so verification
output never dirties the tree Phase 6 requires clean: the slug is the project name, and
`--output` directs its `quickscale.yml` to the sibling path (a path is not a valid slug).
Apply with no override so embedding resolves the sealed tags, **stop the fresh stack before
leaving it**, and `cd <repository-root>`. Afterwards remove the Phase 4a project
directory from the repository root only if it positively is the recorded Phase 4a project
(its `quickscale.yml` is present and names the slug recorded at Phase 4a) — leave any
unproven pre-existing directory untouched. It is unignored verification output, and
`git status --porcelain` must be empty before Phase 6.

Before the apply below, in **this shell on every pass** (including a fresh-shell reseal
retry), export the same six test-only vendor values as the Phase 4a block
(`STRIPE_PUBLISHABLE_KEY`, `STRIPE_SECRET_KEY`, `QS_BILLING_WEBHOOK_SECRET`,
`RESEND_API_KEY`, `QS_NOTIFICATIONS_WEBHOOK_SECRET`, `POSTHOG_API_KEY`): this pass selects
all modules, so billing/notification/analytics startup checks require them even when Phase 4a
skipped them. When the planner asks about Docker options, keep Docker startup enabled — this
apply must prove the startup checks, not bypass them.

```bash
cd <repository-root>
make install                              # stage the unpublished wheels (Phase 4a prerequisite)
docker volume ls --filter name=<fresh-project>_   # expect header only; any match -> new identity
quickscale plan <fresh-project> --output ../<fresh-project>/quickscale.yml   # new unused slug/path this pass, all modules
cd ../<fresh-project>
COMPOSE_PROJECT_NAME=<fresh-project> quickscale apply    # no overrides: no --split-ref, no --split-refs-from-branches
COMPOSE_PROJECT_NAME=<fresh-project> docker compose down # stop this stack, same namespace, before leaving it
cd <repository-root>                      # recorded root — regardless of fixture placement
```

Before pushing, commit the final release wording on the release branch: reword the
`- vX.Y.Z` CHANGELOG line and drop the "prepared" labelling from the release note — the
workflow reads that line from the tagged tree for the GitHub Release body. This is a
docs-only commit (CHANGELOG and release note; no package or module file), so it does not
disturb the seals just cut, but it must land **before** the push so the hosted green below
covers the exact bytes the tag will carry. On that final tree run the full
[Part 1](#part-1--publish-quality-check) gate, `make check-release`, and the publish
seal-freshness step `make release-check-module-seals` after sealing and before the push —
neither verdict carries across this edit. The order is: `make check-release`, push, green
hosted `verify.yml` run, `make release-tag-check`, tag.

Push the stamped release branch and wait for the hosted `verify.yml` run on those exact bytes
to go green before Phase 6:

```bash
git push --no-follow-tags origin <release-branch>    # the stamped, sealed tree — explicit ref only
```

That hosted green proves the stamped tree's gates. It does **not** prove the seals:
`verify.yml` runs the seal-freshness step only on tag runs. The seal evidence for this
candidate is the local twelve-of-twelve `seal-status`, the `make release-check-module-seals`
step and the override-free apply above, obtained on the final tree, plus that tag-run
freshness step at publish time. Any package or module change after stamping voids the hosted
green and can stale a provisional seal; run the pre-seal filter on the changed bytes and repair
stale seals in the order below, then run the seal-freshness step before pushing again.

**Sealing is still correctable — order matters.** A tag is permanent at PyPI publication, not
at push. Until Phase 6, fix a sealed mistake in this order, from the repository root on the
release branch (`cd <repository-root>` first; [decisions.md Rule 4](release_gates_policy.md#module-version-lockstep)):

1. Commit the fix, then restore the local tooling tag at the corrected tip (see the
   [Phase 6 failure loop](#phase-6--publish)) — the mutating publish and seal flows refuse to
   run without a tag at `HEAD`.
2. Delete the affected seal tags, remote and local.
3. Republish through [Phase 3](#phase-3--publish-the-split-branches-re-enterable), re-tagging
   after any rejoin merge the batch prints.
4. Reseal through this phase: `seal-status` twelve-of-twelve and a clean override-free apply
   in a fresh project (above).
5. On the corrected candidate bytes, run [Part 1](#part-1--publish-quality-check) with
   `make check-release` when the tree changed since its last verdict (seal repair's rejoin
   merges are tree-identical; validation is seal-independent and may run before seal repair).
   Run the publish seal-freshness step `make release-check-module-seals` after resealing and
   before the push, then push the release branch and take the hosted green on the final
   stamped tree.

The tooling refuses to move a seal tag on its own; the deletion in step 2 is the explicit,
deliberate override.

### Phase 6 — Publish

Final CHANGELOG and release-note wording is already committed on the release branch and
covered by the Phase 5 hosted green — do not edit it here, or the tagged tree would carry
bytes no authoritative run verified. Require a clean checkout before merging
(`git status --porcelain` prints nothing).

**Merge the sealed release branch into `develop` (step 4).** This merge is confirmation only:
it puts the exact sealed tree onto `develop` so the tag below lands on a commit in `main`'s
future history via [Phase 7](#phase-7--close-out), and the hosted run on `develop` re-verifies
it. It does not publish anything.

The merge commit's tree must equal the verified release tip's tree — the merge adds history,
not content. Confirm that equality **before** pushing `develop`, and bind the tag and the
confirming run to this exact merge commit (`HEAD` here). The sequence below is chained with
`&&` from directory entry onward: the push runs only when fetch, checkout, both merges and
the equality check all exit 0 (expect no diff output), so the tree compared at `HEAD` is the
`develop` commit being pushed.

```bash
cd <repository-root> && \
git fetch origin && \
git checkout develop && \
git merge --ff-only origin/develop && \
git merge --no-ff <release-branch> -m "vX.Y.Z: QuickScale X.Y.Z" && \
git diff --exit-code <release-branch> HEAD && \
git push --no-follow-tags origin develop
```

Exit nonzero at the equality check means `develop` carried divergent content into the merge:
stop, do not tag, and reconcile on the release branch through the failure loop (an earlier
nonzero exit stops the chain before any push). Watch the hosted
`verify.yml` run on
`develop`. If it goes red, use the failure loop below — do not tag a red tree.

**Failure loop (until the tag is pushed).** First prove the local tag is still unpublished —
moving or deleting a pushed tag is never part of this loop:

```bash
git ls-remote --exit-code origin refs/tags/X.Y.Z    # exit 2 = absent/unpublished
```

Exit `0` means a pushed ref exists — stop: the version is spent and the correction is a new
version. Any other exit (for example `128`, an inaccessible remote) proves nothing — stop and
restore remote access first. While the tag is unpublished, fix the cause on the release
branch and re-run the pre-seal filter defined at Phase 1 (`make check-release`) on the changed
bytes; validation is seal-independent and may run before seal repair. A package or module fix
restamps and reseals in exactly the Phase 5 order, from the repository root
(`cd <repository-root>` first): commit the fix,
restore the local tooling tag at
the corrected tip (it may currently sit on the earlier `develop` merge, where the
publish/seal gate cannot see it), delete the affected seal tags, republish, re-tag after any
rejoin merge, and reseal:

```bash
cd <repository-root>
git checkout <release-branch>
git tag -f X.Y.Z    # local tooling tag back at the corrected release tip — still unpublished
```

After resealing, run the publish seal-freshness step `make release-check-module-seals` before
the push; a later byte change requires another `make check-release` verdict. Then push the
release branch until its hosted run is green on the final stamped tree. Merge
the release branch into `develop` again with the same `--no-ff` message, under the same
executable equality gate as the first path — the sequence is chained with `&&` from
directory entry onward, so the push runs only when fetch, checkout, both merges and the
tree-equality check all exit 0:

```bash
cd <repository-root> && \
git fetch origin && \
git checkout develop && \
git merge --ff-only origin/develop && \
git merge --no-ff <release-branch> -m "vX.Y.Z: QuickScale X.Y.Z" && \
git diff --exit-code <release-branch> HEAD && \
git push --no-follow-tags origin develop
```

Then wait for the hosted `verify.yml` run **on that exact replacement merge commit**
to go green — the retry path converges on the same predicate as the first path: no tag
placement or push until the `develop` merge commit's own hosted run succeeds. Place the
tag on the new merge commit by the single route in step 5 below: the failure-loop retag
above restored a lightweight tooling tag at the corrected release tip, so no annotated tag
remains to move — always delete the tooling tag, create the annotated tag on this merge
commit, and push that one ref. Moving an unpublished local tag is free. **Never move a
pushed tag, and never run `git push --tags`** — every push names its ref explicitly.

**Create the published tag on the merge commit (step 5).** Retire the local tooling tag
(never pushed, so deleting it locally costs nothing) and create the annotated release tag
on the `develop` merge commit, then push that one ref. This one route serves both paths:
the first path's tooling tag is the lightweight Phase 2/3 tag, and the retry path's is the
lightweight tag the failure loop restored at the corrected tip. `--no-follow-tags` on every
branch push above is load-bearing: an explicit ref alone does not stop Git's follow-tags
setting sending this still-unpublished local tag along with a replacement `develop` push.
Here the explicit tag ref is the only tag that moves, and the sequence is chained with
`&&` so the push runs only after the annotated tag is created on this exact commit:

First run the pre-tag check on that commit. A tag push takes paths no branch run takes: its event
has no base commit, and the module-seal check runs only there. `make release-tag-check` runs them on
`HEAD` under both a new-tag and a moved-tag event, and refuses a dirty tree, stale version
metadata, or a commit whose own hosted CI run is not green. It never touches a tag.

It also refuses a distribution that has no project on TestPyPI or PyPI yet, because Trusted
Publishing cannot create one without a pending publisher. An index accepts one pending publisher per
workflow and environment, so when exactly one project is new, register it and confirm with
`make release-tag-check PENDING_PUBLISHERS="pypi:<name>"`. When several are new, upload all but one
manually once and add a publisher in each project's settings: owner `Experto-AI`, repository
`quickscale`, workflow `publish.yml`, environment `testpypi` or `pypi`. If the upload still fails
there, fix the publisher and use **Re-run failed jobs** on the same run: it reuses the verified
files, while moving the tag would rebuild them.

```bash
cd <repository-root> && \
make release-tag-check && \
git tag -d X.Y.Z && \
git tag -a X.Y.Z -m "vX.Y.Z: QuickScale X.Y.Z" && \
git push --no-follow-tags origin X.Y.Z
```

**The tag push is the irreversible step.** It triggers `publish.yml`, which verifies the tag
against `VERSION`, calls the same `verify.yml` the branch ran (building one candidate with
path dependencies rewritten to `^X.Y.Z`), verifies its file/SHA-256 manifest and installs its
exact wheels in an isolated job,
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

Generate and validate the live closeout record **before** merging anything: a missing,
changed or additional release file blocks closeout, and the record must exist before the PR
merge, not after it.

- [ ] Run the closeout check from the tagged, clean checkout, using the publish run's
      `release-candidate-<run-attempt>` artifact (the candidate `publish.yml` consumed by
      artifact ID) unpacked outside the tree:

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
      closeout. Attach `release-closeout.json` to the release PR before merging it. The check re-runs the
      installed-artifact smoke, whose interpreter must import `packaging`, `poetry-core`, `markdown-it-py`, `mdit-py-plugins` and `readme-renderer[md]` and render Markdown with it and
      whose path must contain no whitespace; the hosted candidate-smoke job installs all of them. In a
      fresh project environment install all of them first:
      `poetry run pip install packaging poetry-core markdown-it-py mdit-py-plugins readme-renderer[md]`. Name `--output` outside the candidate's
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
- [ ] Open the release PR from `develop` into `main`, bringing `main` to the tagged merge
      commit, with the validated closeout record attached. Merge it with a merge commit
      (or fast-forward) — never squash or rebase this PR, or `main` gains the content without
      the tagged history.
- [ ] Confirm the peeled release tag is an ancestor of `main` after the merge:

      ```bash
      git fetch origin main
      git merge-base --is-ancestor X.Y.Z^{} origin/main    # exit 0
      ```

- [ ] Confirm the GitHub Release links the public note.
- [ ] Update the `CHANGELOG.md` entry to published wording if anything still reads as prepared.
- [ ] The sealed split tags and the published release now correspond exactly. **Leave them alone** —
      they are the released identity and are never re-pointed.

---

## Re-entrancy summary

| Artifact | Mutable until | How to correct |
|---|---|---|
| Local release commit and tag | always (pre-push) | amend; delete the unpublished local tag (`git tag -d X.Y.Z`) and place it by [Phase 6](#phase-6--publish)'s single route — never move it after its push |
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
