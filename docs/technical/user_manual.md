# QuickScale — User Manual (CLI)

How to use the `quickscale` CLI with worked examples. Installation: [README.md](../../README.md#installation).
Repository commands for contributors (bootstrap, tests, lint, E2E, Poetry): [development.md](development.md).
The authoritative command list is [implementation_contract.md § CLI Commands](implementation_contract.md#cli-command-matrix).

## QuickScale CLI

The CLI entry point is `quickscale`. After you install the package (via Poetry or an editable install), the following commands are available:

```bash
# Show general help and version
quickscale --help
quickscale --version

# Create a project configuration (interactive wizard)
quickscale plan <project_slug>
# Optional explicit Python package name
quickscale plan <project_slug> --package <python_package>

# Execute the configuration to generate a project
quickscale apply
```

An explicit package name must be a lowercase Python identifier and must not shadow a reserved
import or a generated scaffold path: names such as `django`, `tests` or `frontend` are refused
before any project file is written. The same check applies to the package inferred from the slug,
so `quickscale plan frontend` is refused when the prompt's default package is accepted; use
`quickscale plan frontend --package backend_app` to keep the slug and choose a distinct package.
See the [desired-state schema](plan-apply-system.md#schema-definitions) for the `project.package`
contract.

**Theme Selection**:

QuickScale uses the `showcase_react` React + TypeScript SPA as its sole theme. The former `showcase_html` (pure HTML + CSS) secondary option has been removed. Plans created before the removal that specified `showcase_html` will fail closed on apply; switch to `showcase_react` or create a fresh configuration.

```bash
# Create configuration - theme is always showcase_react
quickscale plan myapp
# → Generates quickscale.yml with theme: showcase_react
```

**Important**: Theme selection is one-time during project generation. Generated code is yours to own and customize - no updates or tracking after initialization, except the QuickScale-managed files (`<package>/settings/modules.py`, `<package>/urls_modules.py`, `<package>/quickscale_managed/`, `frontend/src/quickscaleSources.css`, `frontend/src/quickscaleUi.css`, `frontend/src/quickscaleIslands.ts`, the generated `frontend/src/islands/quickscale/` Vite shims, `frontend/src/quickscaleAnalytics.ts`, `frontend/src/posthog-js.d.ts`, `frontend/src/analytics.ts`, `.github/quickscale-ci-env`, and `quickscale-operations.md`), which apply, update, and remove regenerate; a local edit to any of them is reported as managed-file drift by `quickscale status` while its hash record stands. The managed analytics pair and shim replace only known shipped bytes: a refused regeneration leaves unknown bytes untouched and pops the record, after which they carry no drift baseline until the shipped bytes are adopted by hand and a rerun records them. Custom PostHog init options belong in the user-owned `frontend/src/analyticsOverrides.ts`, which regeneration creates only when absent and never overwrites. The backend-managed social transport remains theme-agnostic, but only fresh `showcase_react` auto-generates the public page files; existing projects must adopt those public pages manually if they want them.

**Typical flow** to create and run a generated project:

```bash
quickscale plan myapp
cd myapp             # Enter the created directory
quickscale apply     # Apply from within the project directory
poetry install
# Schema work selects the one-shot privileged mode and clears the runtime URL;
# the restricted runtime role cannot run DDL.
QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" poetry run python manage.py migrate
poetry run python manage.py runserver
```

The generated project is meant to be fully owned by the user — templates and guidance are in `generated_project_structure.md` and generated README files.

### 4.1) Development Commands

> **Status**: ✅ Available
>
> The following commands simplify Docker and Django operations, eliminating the need to remember complex `docker compose` and `docker exec` syntax.

Generated projects keep the `docker-compose.yml` file name, but QuickScale and this repo's guidance use the Docker Compose v2 plugin command syntax: `docker compose`.

**Docker Service Management**:
```bash
# Start Docker services
quickscale up
# Equivalent to: docker compose up -d

# Stop Docker services
quickscale down
# Equivalent to: docker compose down

# View service logs
quickscale logs           # All services
quickscale logs backend       # Backend service only
quickscale logs db        # Database only
# Equivalent to: docker compose logs [service]

# Check service status
quickscale ps
# Equivalent to: docker compose ps
```

**Development Tools**:
```bash
# Interactive bash shell in backend container
quickscale shell
# Equivalent to: docker exec -it <container> /bin/bash

# Run Django management commands
quickscale manage migrate
quickscale manage createsuperuser
quickscale manage collectstatic
# Equivalent to: docker exec <container> python manage.py <command>
```

**Typical Development Workflow**:
```bash
# Create new project
quickscale plan myapp
cd myapp
quickscale apply
# ↑ If docker.start: true (the default) and you did not pass --no-docker,
#   apply runs Docker startup here

# Services already running - check status:
quickscale ps                    # Check services
quickscale logs backend              # View logs

# OR if you need to start manually:
# (e.g., after 'quickscale down', on a fresh project with docker.start: false,
#  or after --no-docker)
quickscale up
# ↑ Use this when Docker was not auto-started or needs a restart

# If apply did not already run migrations for your path:
quickscale manage migrate

# Development
quickscale manage createsuperuser  # Create admin user
quickscale shell                 # Access container shell
quickscale manage test           # Run tests

# Shutdown
quickscale down                  # Stop services
```

**Note on Docker auto-start:**
- With `docker.start: true` and no `--no-docker` flag, apply follows the [Docker startup admission rules](docker_workflows.md#auto-start-behavior) before starting services and running container migrations.
- Existing-project `quickscale apply` with `docker.start: false` → QuickScale skips Docker startup but still runs local migrations after dependency refresh
- Fresh-project `quickscale apply` with `docker.start: false`, and any `quickscale apply --no-docker` run, leave startup as a manual step
- After `quickscale down`, services stay stopped until you run `quickscale up` or another qualifying `quickscale apply`

See [roadmap.md](./roadmap.md) for historical implementation context and follow-on enhancements.

### 4.2) Module Management Commands

> **Status**: ✅ Available — `quickscale update`, `quickscale push --module <name>`, `quickscale status`, and `quickscale remove <module>`
>
> These commands manage installed modules; they wrap the git-subtree mechanics, and running `git subtree` by hand is unsupported for module management.

```bash
# Check installed modules and project status
quickscale status

# Update installed modules
quickscale update

# Remove an installed module
quickscale remove blog

# Push improvements for a specific module back upstream
quickscale push --module blog
```

**Note**: Initial module embedding is handled by running `quickscale plan`, entering the generated directory, and then running `quickscale apply`. If an update is interrupted, rerun `quickscale update`; it resumes the journaled transaction. Manual `git subtree` commands are unsupported for module management.

See [decisions.md: CLI Command Matrix](./implementation_contract.md#cli-command-matrix) for the authoritative command list.

#### What `quickscale update` changes, and what stays yours

`quickscale update` pulls module code into `modules/<name>/` through `git subtree` and regenerates
the QuickScale-managed files. It never rewrites the rest of what generation copied into your
project. Before pulling, it compares each `modules/<name>/` tree with the split commit recorded in
`.quickscale/state.yml` (the `pyproject.toml` dependency rewrite the embed path applies is
allowed). If a file was added, changed, or removed, the update stops before any pull and lists the
changed paths; restore the recorded content by reverting the edit before a normal update, or pass
`--allow-local-changes` to proceed. A change you want to keep must be published upstream and
brought in by that allowed update, since upstreaming alone does not move the recorded baseline.
`quickscale status` reports the same drift. The check needs the recorded split commit in the
project's history; when it is
unavailable, status reports the check as unverifiable rather than clean and the update refuses the
module unless `--allow-local-changes` is passed. An update also refuses to replace an applied
migration file while the module's version label is unchanged, and on every pull once the project's
applied vintage is at or after the migration-freeze release: from that release on, the applied
migration files are the database's schema identity, so replacing one would leave it unidentified
and an update refuses to proceed while that identity cannot be established from the embedded
module. A refused update keeps the transaction recorded and the next `quickscale update` re-checks
the applied migration identity, so reconcile the module content before retrying; a migration file
the pull adds is applied forward on the next `migrate`.

Before the first pull, the update also resolves each module's immutable
`splits/<module>-module/<version>` tag for the running QuickScale version and requires the split
branch tip to carry the same tree. A missing tag or a branch that moved after sealing stops the
update before any module is touched, so a fixed version label cannot silently change content. After
the pulls, it refreshes `poetry.lock` once for the whole updated set. When the running CLI resolves
`quickscale-core` or `quickscale-ui` from a local wheelhouse (`QS_LOCAL_WHEELHOUSE`, or the
wheelhouse staged beside a locally installed CLI), the update's dependency sync also repins
committed wheel pins in `pyproject.toml` and in embedded module `pyproject.toml` files to a staged
candidate wheel that orders at or after the pinned wheel, and the new wheel files join the set
commit under `.quickscale/wheels/`; an older candidate, a same-name wheel, and the
no-wheelhouse case leave committed wheel pins untouched, local labels and pre-release-plus-post
forms never supersede a pin, and an unresolvable embedded path may still be rewritten to the
pinned wheel or the published spec. If an interrupted update published a wheel, resuming it
requires a wheelhouse containing that exact wheel; without it the resume refuses and names the
wheel. When a fix must reach an
existing or migrated site before publication, follow the
[downstream-site re-entry note](publish_procedure.md#downstream-site-re-entry): a module fix is
republished and its unpublished seal tag is recreated, a core or UI fix rebuilds the wheel and
re-locks, and a generated-file fix is adopted by hand and recorded with
`--confirm-contract-adoption`.

An update journals the whole set before the first pull: `.quickscale/update-journal.yml` records
the pre-update commit, every module's target and the digest of each tracking file and module tree
the update writes, while the update writes `.quickscale/state.yml` once and commits the set once. If the
process is killed mid-set, the next `quickscale update` restores the transaction's tracking files
to the recorded baseline, keeps any module already at its target, pulls the rest, and finalizes
the set; it never re-pulls an already merged split commit. The resume refuses a commit or an
unrecorded change to a file it would restore, so later operator work is never overwritten. A crash
that lands between a tracking-file write and its recorded digest makes the next resume refuse that
path rather than guess; reconcile or revert it manually. Clear a stale `.quickscale/state.lock`
first, as for any interrupted QuickScale command. While the journal exists, `quickscale apply`,
`quickscale deploy railway` and `quickscale remove` refuse and ask you to update first. `quickscale
apply` and `quickscale deploy railway` repeat that check under the project lock before any write or
remote dispatch, and deploy also refuses a pending apply recovery ledger there. A pending apply
recovery ledger similarly makes `quickscale update` refuse until `quickscale apply` resumes or clears
it.

| Project part | Changed by `quickscale update`? | Notes |
| --- | --- | --- |
| `modules/<name>/` — module code, including its Django templates and static files | Yes | Local edits are unsupported; `quickscale update` refuses and lists them unless `--allow-local-changes` is passed. |
| Managed wiring and generated pages — `<package>/settings/modules.py`, `<package>/urls_modules.py`, `<package>/quickscale_managed/`, `frontend/src/quickscaleSources.css`, `frontend/src/quickscaleUi.css`, `frontend/src/quickscaleIslands.ts`, `frontend/src/islands/quickscale/`, `frontend/src/quickscaleAnalytics.ts`, `frontend/src/posthog-js.d.ts`, `frontend/src/analytics.ts`, `.github/quickscale-ci-env`, and `quickscale-operations.md` | Yes | QuickScale-owned; never edit them. `quickscale status` reports a local edit as managed-file drift while its hash record stands. The analytics pair and shim replace only known shipped bytes; a refused regeneration pops their record, leaving refused bytes with no drift baseline. |
| Marker-paired managed regions inside `Makefile`, `.github/workflows/ci.yml`, `docker-compose.yml`, and the two core-owned regions in `Dockerfile` | The region body only | The surrounding lines stay yours. `quickscale status` reports a missing marker pair or a modified region body as region drift. The frontend install in `docker-compose.yml` is also a core-owned managed region with the same body-only rule. |
| `frontend/` — the build-time asset layer | Never, except the managed `frontend/src/quickscaleSources.css`, `frontend/src/quickscaleUi.css`, `frontend/src/quickscaleIslands.ts`, `frontend/src/islands/quickscale/`, `frontend/src/quickscaleAnalytics.ts`, `frontend/src/posthog-js.d.ts`, and `frontend/src/analytics.ts` above | Copied once at generation; the user-owned `frontend/src/analyticsOverrides.ts` holds custom PostHog init options and regeneration never overwrites it. New theme features reach existing projects only by manual adoption or migration. |
| `templates/` — generated `base.html`, error pages, and any overrides of module templates | Never | Module pages extend your `base.html`, which loads the token source from Vite in DEBUG and the compiled React stylesheet otherwise; shell changes in new releases arrive as manual adoption steps. An override hides every later change to the module template it replaces. |
| Other generated files (`settings/base.py`, `start.sh`, `predeploy.sh`, `gunicorn.conf.py`, CI) | Never | Changes arrive as documented adoption steps; `quickscale status` reports contract-vintage gaps. |
| Project-owned apps (for example a `properties` app) | Never | Yours entirely. |

**Contract-vintage enforcement.** Before `quickscale update`, an existing-project `quickscale
apply`, or `quickscale deploy railway` can combine current code with generated files, QuickScale
compares the adopted contract steps recorded in `.quickscale/state.yml` with the current
generated-project declaration and each installed module's declared step id. An unknown legacy
project (no recorded `project_contract`) uses the all-steps window unless its stored
`contract_version` has completed the floor window's declared vintage; then actionable checks use
that floor window while read-only diagnostics such as `quickscale status` keep the all-steps
window (see **Direct-upgrade floor** below). A command stops before mutation only for
outstanding actionable obligations, naming each outstanding generated-project step and each
incompatible module or command, with its minimum and manual adoption steps; a project recorded
at a known version below the direct-upgrade floor stops with the intermediate-path instruction
below instead. Fresh projects
without state keep the normal generation flow. A step classified `managed` or `region` does not
stop `quickscale apply` or `quickscale update`: the command rewrites that managed file or
marker-paired region and records the step itself. A `package` step does not stop a command whose
declared lockstep bounds admit it **on a run that will reach dependency installation** — a delta
`quickscale apply` or a resume at or before its install step (`quickscale update` does not
install, but rechecks after refreshing the lock and reports any remaining mismatch): its change
ships inside the lockstep packages, so the
command records it with no flag once the declared `quickscale-core` and `quickscale-ui` bounds,
the versions resolved in `poetry.lock`, and the versions installed in the project's environment
all agree at or above the step's `package_minimum` release. A downgraded, mismatched, or partly
installed lockstep pair leaves it outstanding, and the refusal names the required versions and
the failing source. On a run that will not install — a no-delta `apply` whose desired state
already matches applied state, or a deploy — admissible declared bounds alone do **not** defer
the step: the run refuses naming the missing or mismatched distribution. Recovery for that
case is explicit: refresh `poetry.lock` with Poetry if it is stale, run `poetry install` in the
project environment, then retry `apply`/`update`. `quickscale update` refreshes dependency
entries and `poetry.lock` but does not install them, and a plain no-delta `apply` retry does not
repair a partial install either; only a run that reaches dependency installation (for example a
delta `apply`) refreshes lock and installed versions together in one command.
An `informational` step
changes no generated-project runtime behavior and records with no flag, and a `manual` step records
with no flag when every applicable target of its declared content/hash check verifies. An
unsatisfied `package` step, or a manual check that still fails and that the command cannot write,
blocks a plain run and names the step and each failing file, except
that a proven sealed Forms delivery at `quickscale update` finalization settles its adopted
module-target failures and does not block publication on them. An `informational` step whose
adoption steps name user-owned edits records as acknowledged only: its recorded id is not
proof those edits were adopted; follow the combined sequence in the
[maintenance route](project_migration_procedure.md#maintenance-route).

**First module installs.** A module absent from the modules recorded in `.quickscale/state.yml`
is current by construction when `quickscale apply` installs it: apply records its module
`contract_vintage` release-keyed version key in state at install, with no adoption flag —
including when a completed embed checkpoint from an interrupted first install proves the pending
operation embedded it. A module already recorded in state whose vintage has no recorded credit
token blocks a plain run, and the refusal names the missing legacy step id and the release that
introduced it; a recorded release-keyed version key or unique legacy alias credits it.
Adding a module with `quickscale plan --add` lists each pulled-in required module with the
module that requires it.

**Rolling back the release-keyed writer.** A project written by a version-keyed release keeps
its release-keyed adoption records readable only on the immediately preceding dual-read build
(the build before the version-keyed writer). Published CLIs from `0.90.0` or earlier read bare
legacy ids only and report release-keyed steps as behind; downgrading to them is not supported,
and the scalar-clearing procedure below does not make them read release keys. On the
immediately preceding dual-read build, a partial `contract_version` below the declared vintage
stops confirmation from recording an installed module's legacy vintage alias. To finish
adoption there, repair any failing witness, confirm `.quickscale/state.lock` is idle, remove
`contract_version` from the `project` section of `.quickscale/state.yml` (or set it to `null`),
then run `quickscale deploy railway --confirm-contract-adoption` or `quickscale apply
--confirm-contract-adoption`; the confirmation records the installed module vintage by legacy
alias and plain lifecycle commands pass.

**Direct-upgrade floor.** Direct upgrades are supported only from the migrated `0.90.0`
baseline: a recorded `project_contract` of `0.90.0` with the migrated site's module pins at
that release, the baseline the two migrated v0.90 site shapes proved for post-release update
delivery (the evidence owner for this floor). A project recorded below `0.90.0` — including a
`0.89.0` project — stops before mutation with an instruction
to reach the baseline first, instead of a step list: adopt the `0.90.0` release's contract
steps with that release (see the [v0.90.0 release notes](../releases/release-v0.90.0.md)), or take the
maintainer [migration-procedure route](project_migration_procedure.md#2-choose-the-route) for an
older donor, then re-run the command to upgrade directly. When the canonical module splits have
advanced past `0.90.0`, that release's update seal refuses the moved branches by design; update
through a local mirror instead. The unmodified `0.90.0` CLI hard-codes the canonical remote URL,
so point the project's git configuration at the mirror for that one run (the acceptance probe
exercises exactly this routing end to end):

```bash
git clone --bare https://github.com/Experto-AI/quickscale.git quickscale-mirror.git
for m in <each installed module>; do
  git -C quickscale-mirror.git update-ref \
    refs/heads/splits/$m-module "refs/tags/splits/$m-module/0.90.0^{commit}"
done
git -C <project> config \
  url."<absolute path to quickscale-mirror.git>".insteadOf \
  https://github.com/Experto-AI/quickscale.git
# Install the 0.90.0 CLI, adopt its contract steps (see its release notes),
# then run `quickscale update` in <project>.
git -C <project> config --unset \
  url."<absolute path to quickscale-mirror.git>".insteadOf
```

Remove the rewrite before updating with the current release, so the candidate update uses the
canonical remote again. No flag on this release — plain,
`--acknowledge-contract-vintage`, or `--confirm-contract-adoption` — bypasses the floor;
confirmed adoption applies at or after the floor. At or
after the floor, the active predicates being retired are the 79 generated-project steps first
declared at `0.89.0` (55 `manual`, 13 `informational`, 9 `package`, and 2 `managed`) and every
step named by an active step's `supersedes` list: their declarations and recorded step ids stay
readable in state, but they no longer appear behind, block a run, pend for recording, or
re-verify after adoption, so a superseded check can neither authorize a stale implementation nor
raise false drift. A replacement step carries a new id and a behavior witness, so a stale
implementation or comment cannot satisfy it. Active steps declared at `0.90.0` or later stay
active, and a missing one still rejects the run. Module `contract_vintage` steps are credited by
their release-keyed version key or a unique legacy id, and the website-migration donor window
keeps its existing policy.

`quickscale apply` and `quickscale update` record the steps they can prove in the same run —
the verified manual steps, any package step the effective lockstep pin state proves, and the
managed/region steps the command wrote — and record `informational` steps without proof:
that recording acknowledges the guidance and proves no user-owned edit its adoption steps
name. New adoptions are recorded by release-keyed version key while tokens already in state
are preserved by union; each recording write also persists the monotonic `contract_version`
completion scalar without lowering a stored value (except a plain update whose publication
depended on the sealed Forms proof, which leaves the scalar unchanged), and a fresh project
snapshot stamps
`contract_version` at generation while withholding sealed-module step tokens
until the adopted proof evaluates them, so a withheld applicable sealed step
leaves the fresh scalar at the last fully credited release below its release.
The plain run advances
`project_contract` when every active project step is recorded and the state carries no covering
`contract_version` (a legacy ledger; at or after the floor, the retired pre-floor steps are not
required for advancement). A state with no recorded `project_contract` whose stored
`contract_version` has completed the floor window's declared vintage keeps
`project_contract` unset; the adoption recorder writes no state when a retry records no new
token and the stored `contract_version` already equals the derived completion scalar, although a
full `quickscale apply` run may still publish managed-file hashes. Pending,
shared enforcement, apply's post-write content gate and deploy's witness admission use that
floor window, while read-only diagnostics such as `quickscale status` keep listing the
all-steps window. A known `project_contract` below the direct-upgrade floor still refuses; a
known value at or after the floor uses the floor window. When `project_contract` is unknown and
the stored `contract_version` does not yet cover that vintage, the run uses the all-steps
window: it records every individually proven step, leaves `project_contract` unset while any
required obligation remains outstanding, and reports those outstanding steps; it mints no
installed module vintage on that run while the marker is unknown, the stored
`contract_version` sits at or above the direct-upgrade floor without covering the declared
vintage, and the scalar is not below the floor, and
a stored scalar below the direct-upgrade floor lets a repaired confirmation that verifies every
applicable project step record installed module vintage keys and complete the scalar. Once the
marker is known — advancing on this confirmation or already recorded at the declared
vintage — a confirmation that verifies every applicable project step and recorded witness
records outstanding installed module vintages independently of a lagging scalar, and its
report names any module it could not record with that module's declared recovery steps.
Once the full window completes, it advances `project_contract` like a legacy ledger.
`quickscale deploy railway
--confirm-contract-adoption` records the verified manual steps, the informational steps, and
any package step the effective pin state proves; deploy
writes no managed file or region, so those steps stay outstanding for the next apply or update,
except steps below the direct-upgrade floor, which retire from the enforcement window once the
completion scalar covers it (`quickscale status` still lists them in the all-steps window).

`--confirm-contract-adoption` lets a command proceed for that invocation while an unrecorded manual
check still fails: it records only the steps whose check passes, leaves every failing unrecorded
step unrecorded, and names each failing target. A recorded step whose applicable witness or pin
proof no longer verifies still stops `quickscale apply` before destructive effects; confirmation never
records over it. In `quickscale update` the same recorded recheck runs at locked publication,
after the pulls, dependency sync, lockfile refresh and wiring regeneration have written their
targets and before the single state write: the module trees and tracked outputs can already have
changed while `.quickscale/state.yml` keeps the baseline provenance and the update journal stays
pending (blocking apply, deploy and remove) until the recorded set resumes or the operator
reconciles manually as the refusal prints. For Forms, that recheck proves the final installed
tree against the sealed release tag (the module `pyproject.toml` lockstep pin aside): a proven
tree settles its adopted Forms module failures at plain finalization, so an upstream helper
rename alone does not stop a plain publication, while a confirming run still requires the
declared witness and refuses the renamed tree; a diverged Forms tree refuses naming the
divergent paths. Apply, deploy and `quickscale status` keep verifying the declared Forms text
witness after publication until successor steps recast it.
`--acknowledge-contract-vintage` also proceeds for that invocation at or
after the floor (below the floor it stops with the floor instruction above), but it
asserts nothing about the ledger: the command still records only the steps its automatic path can
prove, and a recorded step whose lockstep pin proof fails still stops apply, and stops
`quickscale update` from publishing state on any posture: acknowledgement offers no resume past a
lockstep refusal, only the manual recovery the refusal prints (reset to the journal's pre-update
commit, restore every tracked file to that baseline, remove only files the attempt itself
created that the baseline lacks while preserving pre-existing ignored files such as `.env`,
drop the journal and staging, commit the fix, then re-run update with the original
options). A failure naming a target under `modules/<name>/` is a sealed-candidate failure, not a
local repair: correct and re-seal the candidate upstream (recreate the seal tag before
publication; ship a new version after the candidate version has published) instead of editing
the pulled tree, which the next update refuses as drift. Neither flag records
a step the project does not carry. A check may name several targets,
and the step passes only while every target verifies. A check that declares `requires_modules` applies only
while every named module is installed and is re-verified even after its step is recorded; the
`sa486-tenant-isolation-lane-v3` step names `orgs`, so a project with orgs must carry the whole generated tenant-isolation
lane — `tests/conftest.py`, `tests/test_tenant_isolation.py`, the `Makefile`
`test-tenant-isolation` target, the `.github/workflows/ci.yml` tenant-isolation job, and the
production serving contract in `<package>/settings/production.py` — before it is recorded and on
every later contract check while the step is active. The `sa320c-project-blocks` step names
`orgs` too and requires the generated CI job, but it retired at the floor: a project at or
after the floor no longer re-verifies it.
A manual step that names an embedded module's own source is verified after `quickscale update`
pulls the module, so the update can install the implementation and records the step only once
the new source is in place. `quickscale status` lists any recorded active step whose declared
targets no longer verify under `Recorded steps failing their content check` (a retired
pre-floor step or a superseded step is skipped at or after the floor), so a target edited after
adoption stays visible. It likewise re-adjudicates recorded `package` steps against the
current declared bounds, `poetry.lock` entries, and installed `quickscale-core` /
`quickscale-ui` versions, listing failures under `Recorded package steps failing their
effective pin proof`; the recorded step id is kept either way, and a later apply or update
that restores the effective state satisfies the proof again. A step that changes a
project-owned file (CI,
tests, docs, or a lockfile) can never be classified `package`: the pin proves a version, not those
files, so it is `informational` when it changes no runtime behavior and `manual` with a check
when it changes runtime behavior in those files. The declared 0.91.0
`posthog-personless-anonymous-captures` guidance step is superseded by
`analytics-reader-shim-adoption`, whose checks verify the exact shipped
`frontend/src/analytics.ts` shim bytes and the `frontend/src/analyticsOverrides.ts`
export: hand-create the overrides file with its shipped export intact and hand-adopt
the shipped shim bytes in the same pre-run commit, or a plain run refuses at
admission (missing overrides) or leaves the successor outstanding. Every new `manual` step also states its reason — which user-owned target must change
and why the installed pin alone cannot prove it — in its title and adoption steps; the loader
refuses a `manual` step without a verifiable check and a non-empty adoption-step list. The
superseded informational step's recorded id stays readable historically, but it no longer
credits the browser adoption: the checked successor above is the current obligation.

Neither flag rewrites the
user-owned generated files an adoption step names, but for `quickscale update` and `quickscale
apply` the automatic and confirming paths regenerate the QuickScale-managed files (`<package>/settings/modules.py`,
`<package>/urls_modules.py`, `<package>/quickscale_managed/`,
`frontend/src/quickscaleSources.css`, `frontend/src/quickscaleUi.css`,
`frontend/src/quickscaleIslands.ts`, the generated `frontend/src/islands/quickscale/` Vite shims,
`frontend/src/quickscaleAnalytics.ts`, `frontend/src/posthog-js.d.ts`,
`frontend/src/analytics.ts`, `.github/quickscale-ci-env`, and
`quickscale-operations.md`)
from the installed modules — which is how an adoption step whose
deliverable is managed wiring, such as the generated settings schema, completes. Such a step therefore
runs in this order: make and commit the manual edit (`quickscale update` refuses a dirty tree),
then run the command; `quickscale update` updates the embedded modules,
regenerates the wiring, and records the adoption; a no-delta `quickscale apply` also
regenerates the wiring when a managed, region, informational, or verified manual step is pending,
or a present managed region's body drifted, or a registered analytics destination sits at candidate
shipped bytes with no managed hash record yet (for example after hand-adopting the shipped
declaration or implementation following a refusal), with no flag.

For a project taking the intermediate adoption path from below the floor, the shared-design
step is part of reaching the baseline, taken with the 0.90.0 release's CLI (see the
[v0.90.0 release notes](../releases/release-v0.90.0.md)) or the migration procedure: adopt all
of the following project-owned generated-file changes before recording adoption under that
release. With the current CLI a plain or acknowledged run stops at the floor with the
intermediate-path instruction above instead, and a project already at or after the floor does
not need this step — it retired with the pre-floor set:

1. Compare and adopt the current `templates/base.html` and generated
   `templates/social/*.html` files (`templates/index.html` is retired by the templates-first
   baseline — do not restore it). Together they select the live DEBUG Vite token source or the
   production `frontend/assets/index.css` build without letting a child host override the shell's
   choice; `base.html` also restores the persisted theme before paint.
2. Compare and adopt the current `frontend/vite.config.ts` static proxy and exact-Host rules. Vite
   must serve `/static/frontend/` itself while forwarding other Django-owned `/static` paths to
   Django. It derives `http://localhost:<QS_FRONTEND_HOST_PORT>` when the full origin is
   blank, rejects a missing Host, and rejects every differing HTTP/WebSocket Host, including Vite's
   normal localhost and IP exceptions.
3. Compare and adopt the current `<package>/settings/local.py` definitions of
   `QS_FRONTEND_HOST_PORT` and `QS_FRONTEND_ORIGIN`. Django uses the full
   browser-visible Vite origin when it renders the DEBUG stylesheet URL for both React and module
   pages, and rejects a non-canonical value instead of rendering a broken URL.
4. Compare and adopt the current `docker-compose.yml` frontend workflow. It runs `pnpm build`
   before `pnpm dev`, publishes `${QS_FRONTEND_HOST_PORT:-5173}:5173`, passes the port and
   optional full origin to Vite and Django, probes Vite with the effective origin's Host, and waits
   for the Vite-served stylesheet before the backend starts.
5. With DEBUG enabled, run `pnpm dev` in `frontend/`. For non-DEBUG deployments, run `pnpm build`
   so `static/frontend/assets/index.css` exists.

For the Tailwind 4 design-layer steps declared in the project-level contract, adopt all of the
following project-owned changes before recording adoption or using
`--acknowledge-contract-vintage`:

1. Keep `frontend/design/tokens.css` as the one design source: it carries the Tailwind 4 entry
   (`@import "tailwindcss";`), the `@theme inline` mapping, and the `oklch()` `:root`/`.dark`
   custom properties. Add `fonts/` for project webfonts and `brand/` for brand assets when you
   need them.
2. Reduce `frontend/src/index.css` to imports of `../design/tokens.css`,
   `./quickscaleSources.css`, and `./quickscaleUi.css`, then add `@tailwindcss/vite` to the dev dependencies and to
   `frontend/vite.config.ts`'s `plugins`, and remove the old `tailwind.config.js` and
   `postcss.config.js`; Tailwind 4 reads neither.
3. Adopt the current `Dockerfile` frontend-builder stage: install with the working directory at
   `frontend/` so Corepack reads the pinned `packageManager`, then copy the whole project context
   to `/app` before `pnpm run build`, so Tailwind's managed `@source` paths for `templates/` and
   each embedded `modules/<name>/` exist in the production image build. `quickscale update`
   refreshes only the two managed region bodies inside the Dockerfile and leaves every line
   outside the markers untouched.
4. Preserve relative references while moving the design. A `url()` or `@import` target that was
   relative to `frontend/src/` resolves one directory off after the move, so rebase it to the
   equivalent `../src/...` path (or move the referenced file into `frontend/design/`). The
   maintainer migration blocks and names any reference it cannot preserve instead of silently
   dropping a design resource.
5. Keep future color, radius, font, and brand changes in `frontend/design/`: nothing overwrites
   that folder on an upgrade or `quickscale apply` run, so it is the one design source for the
   React host and the Django-rendered shell.
6. Do not edit `frontend/src/quickscaleSources.css` or `frontend/src/quickscaleUi.css` by hand.
   `quickscale apply` and `quickscale update` regenerate them from the embedded module set and
   the installed QuickScale version. The kit classes are compiled into the theme entry, and the
   generated `templates/base.html` renders its header, main region, flash messages and footer
   through the `qs_ui` partials; an existing project adopts that shell and the kit
   `FORM_RENDERER` through the `sa376b-kit-base-shell-form-renderer` contract step.

Both stylesheet paths originate from the project-owned `frontend/design/tokens.css`: change colors and
radii there once, then keep Vite running for local development or rebuild for deployment. Module
styles consume those variables; Tailwind scans project and embedded-module templates through the
generated `@source` list, so a utility written there is emitted. The default
browser-facing Vite port remains 5173; set `QS_FRONTEND_HOST_PORT` to a canonical decimal
from 1 through 65535 when Docker must publish a different host port. With a blank
`QS_FRONTEND_ORIGIN`, both servers derive
`http://localhost:<QS_FRONTEND_HOST_PORT>` and accept only that exact Host. Set the full
origin when the browser reaches Vite through another hostname or an HTTPS development tunnel. Use
a canonical HTTP(S) origin with no path, query, fragment, or user information.

**Keeping the frontend separate from updates.** It already is: `frontend/` is your code and no
QuickScale command rewrites it, except the managed `frontend/src/quickscaleSources.css`,
`frontend/src/quickscaleUi.css`, `frontend/src/quickscaleIslands.ts`,
`frontend/src/islands/quickscale/`, `frontend/src/quickscaleAnalytics.ts`,
`frontend/src/posthog-js.d.ts`, and `frontend/src/analytics.ts` that apply, update, and remove
regenerate. Custom PostHog init options live in the user-owned
`frontend/src/analyticsOverrides.ts`; regeneration creates it only when absent and never
overwrites it. What can still
change under it is the backend it calls — module services and the optional JSON APIs. Keep the frontend in the same
repository and deploy: the Dockerfile builds it into `static/frontend/` and Django serves it on the
same domain, so session cookies and CSRF work without configuration. Moving it to a separate
repository or host adds CORS, cookie-domain, and `CSRF_TRUSTED_ORIGINS` configuration and a second
deploy to coordinate, and it does not remove the dependency on module APIs.

<a id="customizing-a-module-template"></a>
**Customizing a module template.** Prefer module settings and documented extension surfaces first
(see [module-extension.md](./module-extension.md)). When you do need a template override, copy the
module template into the project's `templates/` directory at the same relative path — for example,
`modules/auth/.../templates/account/login.html` becomes `templates/account/login.html`. Django
searches `templates/` before module templates, so your copy wins. The path is the one under the
module's own `templates/` folder: a module-owned template starts with the module's app label, not
its Python package name (the blog's post list is `templates/quickscale_blog/post_list.html`, not
`templates/quickscale_modules_blog/...`), while Django-provided admin and account templates keep
their own prefix (for example `templates/admin/quickscale_backups/...` or
`templates/account/login.html`). A copy at the wrong path changes nothing and raises no
error, so after adding one, load the page and confirm your edit shows; `quickscale status` warns
about a copy under a module's package name or another path that shadows no module template. The
listing follows a linked template file or directory as Django does.
The cost is drift: your copy no
longer receives the module's fixes to that template, including security and accessibility fixes.
`quickscale status` marks the copy when Git shows the module template changed since your copy's
content last matched it (or since its first commit when it never matched), so you can port the
fix. Only the copied file freezes: the kit tags it calls (`{% qs_header %}` and
the other `qs_ui` partials) and any module template it includes (such as the blog's
`_post_card.html`) still come from the module and the installed QuickScale version, so they keep
changing on upgrade unless you copy them too. To undo an override, delete your copy; the module's
current template serves the page from the next restart or deploy, and your edits survive only in
Git history. Override as few templates as possible; `quickscale status` lists your overrides and
flags a likely misplaced copy, so you do not need to keep your own list. Do not override a
template only to restyle it. Module pages extend your `base.html`, so change shared
colors and radii in `frontend/design/tokens.css`, change shell structure in `base.html`, run `pnpm dev`
for DEBUG development or rebuild for deployment, and leave each page's own styling to the module
so updates keep delivering it.

When you override a module *page* template, copy its block structure exactly. A module page fills a
module-named block — `auth_content`, `billing_content`, `blog_content`, `listings_content`,
`crm_content`, `orgs_content`, `analytics_content`, or `forms_content` — not `content`, which the
module's own base template occupies. An override left on `{% block content %}` parses without error
and renders nothing.

**After every update:**

1. Run the project's test suite, including frontend tests.
2. Exercise the pages that use the updated modules, including any project page or island that
   calls a module API (orgs, forms, CRM, and any project API).
3. `quickscale status` lists each overridden template and marks the ones that are behind the
   module template because Git shows it changed since your copy's content last matched it (or
   since your copy's first commit when it never matched). Compare those with the updated module
   version (`git diff <commit-before-update> -- modules/<name>/` shows what changed) and port
   relevant changes, or delete your copy to take the module's current template. A copy without
   the mark only means Git could not prove the module changed, so compare it when in doubt.
4. Check `quickscale status` for contract-vintage warnings; distinguish diagnostic-only
   retired-witness warnings from actionable adoption steps, and complete the actionable steps it
   names.

### 4.3) Plan/Apply Commands

> **Status**: ✅ Available
>
> These commands provide a Terraform-style declarative workflow for project generation, replacing the imperative `init` command.

**The `plan` command** creates a `quickscale.yml` configuration file through an interactive wizard:

```bash
# Create configuration interactively
quickscale plan myapp

# Take the wizard defaults without prompting
quickscale plan myapp --yes

# Save to custom location
quickscale plan myapp --output ./configs/myapp.yml

# Overwrite existing config: rerun the wizard and answer the "Overwrite?" prompt
quickscale plan myapp
```

`quickscale plan` asks before replacing an existing `quickscale.yml`. `--yes` takes each
prompt's declared default, and the overwrite prompt's default is No, so an unattended run
cancels instead of overwriting the file.

The wizard guides you through:
1. **Theme selection**: The sole theme is `showcase_react` (the former `showcase_html` option has been removed). Fresh `showcase_react` generations scaffold Django-owned public `/social` and `/social/embeds` pages.
2. **Module selection**: Select optional modules to include. In the current implementation line, implemented first-party modules include analytics, auth, backups, billing, blog, crm, forms, listings, notifications, orgs, social, and storage. Billing now participates in public `quickscale plan`, `quickscale.yml`, and `quickscale apply` flows, and fresh starter output links into the billing module's Django-owned `/billing/pricing/` (public) and `/billing/dashboard/` (authenticated) pages without generating a starter-owned billing React page. `quickscale apply` requires `auth` whenever billing is selected.
3. **Docker configuration**: Configure Docker build/start options and optional first-start superuser creation

**Generated `quickscale.yml` example**:
```yaml
version: "1"
project:
  slug: myapp
  package: myapp
  theme: showcase_react
modules:
  blog: {}
  listings: {}
docker:
  build: true
  start: true
  create_superuser: false
```

`version` is the plan/apply schema version string, not the CLI release number.
Use `"1"` in `quickscale.yml`.

For `auth`, `quickscale.yml` accepts only the canonical desired-config keys
`registration_enabled`, `email_verification`, `authentication_method`, and
optional `session_cookie_age`. Legacy keys such as `allow_registration` and
`social_providers` are rejected during desired-config validation.

For `notifications`, local development keeps the default placeholder sender
`noreply@example.com` on the console email backend. If you set
`modules.notifications.resend_domain`, also set a real sender email plus the
API-key env-var reference before re-running `quickscale apply`; otherwise apply
stops instead of leaving a live-delivery target on the console backend.

In the current release line, `backups` is the admin/ops-first safety option in that set: private local artifacts are the default, optional private remote offload is supported, and generated local Docker and Railway PostgreSQL projects use PostgreSQL 18 custom dumps as the real backup/restore path. JSON artifacts are export-only rather than restore inputs, admin download and validate stay local-file-only in v1, and the BackupPolicy admin page exposes a guarded restore action only for row-backed local artifacts already present on disk when the process is not the serving web worker. Exact filename confirmation and the existing environment gate remain required, admin restore never materializes remote-only artifacts, and CLI restore keeps its existing syntax. Capture refuses while the database has an unapplied migration, so the recorded identity always describes the dump; run `quickscale manage migrate` locally or `./predeploy.sh` on a deployment, then capture again. A capture reports its `capture_outcome` as `full` for a complete snapshot or `dump-only` when the database dump survived a full-snapshot failure; a dump-only capture keeps and reports the readable dump's identifiers and exits nonzero, and `--resume <snapshot_id>` retries an eligible snapshot while a damaged recorded media set or missing original dump requires a fresh capture. Restore compatibility uses the recorded migration content identity, not a version label: every capture records the hashes of each installed module's applied migration files, a recorded artifact whose migration file is missing or has changed content — or that records no identity — is refused before `pg_restore` runs, and a backup that is behind the installed modules restores and migrates forward through the DR snapshot route because the direct restore surfaces do not run migrations; that forward migration runs in a fresh privileged command bound to the restored target, and the post-restore system check still runs under the restricted serving role. Before an in-place forward restore, the engine also compares the target's schema objects with the archive's definitions: a target table, view, sequence or enum/domain type the archive does not define — ignoring the tables every capture excludes — refuses the restore before `pg_restore` because it would survive the restore and make the migration that recreates it fail, so back up and remove those target-only objects and their migration-recorder rows after review, then retry — the forward migration recreates them; a target whose objects are all in the archive keeps working. Backup and restore connect under the selected privileged connection's TLS settings — `sslmode`, `sslrootcert`, `sslcert`, `sslkey`, and `connect_timeout` reach `pg_dump` and `pg_restore` as libpq environment variables — so a deployment that requires verified TLS fails its backup instead of silently completing it in plaintext. That connection is `QS_BACKUPS_DB_URL` when a dedicated backup role is configured, otherwise the superuser `DATABASE_URL`; TLS parameters must be carried on that URL rather than only on `QS_RUNTIME_DB_URL`. On a CLI-managed Railway service the selected URL must be re-checked after `quickscale deploy railway`, which rewrites it without query parameters. A capture or restore refuses when the backup URL names a different database than the running project, or reaches the same name through a different host or port; set `QS_BACKUPS_ALLOW_DB_HOST_ALIAS=1` only when that host and port are documented proxy aliases of the same database, because the database name must still match, and the post-restore migration reuses the restore's guarded connection. A malformed backup URL reports only the variable name and the parse-error class and reason, never the URL or its credentials. Backup maintenance — prune, pin/unpin, restore-source use and direct artifact deletion — takes the shared catalog-maintenance boundary: one PostgreSQL session advisory lock in the default catalog database under the existing `quickscale.lifecycle` namespace, keyed by the catalog database name and opened from the default catalog connection settings rather than a privileged backup credential. Restore execution takes the target catalog boundary before resolving its source, and a cross-target restore whose `QS_BACKUPS_SOURCE_DB_URL` declares a reachable source database also takes that source catalog's boundary; an unprovable source proof or invalid lost-source acknowledgement refuses before source archive bytes are read or claim metadata is written. Direct deletion is owner-only: deleting a copied catalog row whose recorded source catalog differs from the current catalog refuses before any tombstone or storage effect, even when that source catalog's boundary is available, and the artifact must be deleted from the owning catalog; an unlinked snapshot with backing storage refuses — except a failed-preparation snapshot whose retained root holds an uncataloged dump, which prune skips before preflight while other candidates continue — and prune or bulk admin deletion otherwise preflights every owner before the first deletion; see the capture and prune rules in the [implementation contract](implementation_contract.md); bulk deletion freezes the admitted primary keys rather than mutable filters, and retention keeps the newest independently eligible complete snapshot without promoting a failed dump under a transient claim. Admin restore upload staging writes only a temporary copy, resolution and publication happen under the shared admission, and the lease is released before child launch; a busy child restores only the parent's pre-claim state by claim match and a release-only failure rolls that exact claim back. The organization purge and media sync use the same `quickscale.lifecycle` advisory-lock namespace on the database they operate on, so two host spellings of one database contend for the same lock; a routed media sync uses the target service's connection when the target runtime supplies one, so a destination reachable only on a private network refuses the sync rather than locking the source database. A non-PostgreSQL process keeps the file-lease fallback, and a lease file from an earlier release still blocks during the transition. A refused operation reports that a purge, restore, media sync or backup maintenance operation is already in progress and asks the operator to wait. See the [Backup catalog maintenance boundary](../deployment/railway-operations.md#backup-catalog-maintenance-boundary) for the entry-point table, security rules and rehearsal command.

If you enable `backups` in a generated PostgreSQL project, a local or otherwise non-serving instance can restore a row-backed local artifact from the BackupPolicy admin page under those same confirmation and environment guards; a deployed serving instance refuses admin create/restore dispatch, so use the CLI from a separate one-off operator job when you need a stored artifact id restore:

```bash
poetry run python manage.py quickscale_backups_create
poetry run python manage.py quickscale_backups_restore 12 --confirm BACKUP_FILENAME.dump --dry-run

export QS_BACKUPS_ALLOW_RESTORE=true
poetry run python manage.py quickscale_backups_restore 12 --confirm BACKUP_FILENAME.dump
```

The generated `start.sh` declares the web process as the serving service
(`QS_SERVING_PROCESS=1`), so backup capture and the admin create/restore dispatch refuse to
resolve a maintenance credential there; that path never reads an inherited `DATABASE_URL` or a
project `.env`. Run the CLI commands from a separate one-off operator job; the management
commands and the DR adapter bridge label that job with `QS_MAINTENANCE_JOB`, but the serving
declaration always wins.

JSON artifacts remain export-only, not restore inputs. Existing generated projects must manually adopt later Docker/CI/E2E PostgreSQL 18 tooling updates because `quickscale apply` does not rewrite those user-owned files.

An M5 restore runs under confirmed exclusive maintenance with a named and validated rollback point, drained serving writers, suspended retention and a retry only after the earlier writer is proved stopped. The end-to-end operator procedure, including the resume criteria and the disposable-target rehearsal, is the [M5 exclusive-maintenance restore runbook](../deployment/railway-operations.md#m5-exclusive-maintenance-restore-runbook).

### 4.4) Disaster Recovery and Environment Promotion Commands

> **Status**: ✅ Available
>
> QuickScale uses one `quickscale dr` command group for two related but separate operator jobs:
> - **Environment promotion** moves a validated source environment forward, such as local → Railway develop or Railway develop → Railway production.
> - **Disaster recovery / rehearsal** restores a stored snapshot into a recovery target, such as Railway production → Railway develop.
>
> In both cases, QuickScale keeps `database`, `media`, and `env_vars` as separate operational surfaces instead of one opaque full-environment action.

QuickScale exposes one top-level DR group:

```bash
quickscale dr --help
```

Supported route labels are fixed:

```text
local-to-railway-develop
railway-develop-to-railway-production
railway-production-to-railway-develop
```

For Railway-backed routes, pass explicit service names instead of relying on guessed naming:

```bash
# Capture a local source snapshot for later promotion into Railway develop
quickscale dr capture \
  --route local-to-railway-develop

# Capture from a Railway source service
quickscale dr capture \
  --route railway-develop-to-railway-production \
  --source-service myapp-develop

# Resume an interrupted capture on the same stored snapshot
quickscale dr capture \
  --route railway-develop-to-railway-production \
  --source-service myapp-develop \
  --resume <snapshot_id>
```

A resume continues a snapshot whose authoritative dump artifact was already recorded; a dump left by an interrupted pre-artifact capture is refused, so start a new capture. A capture reports `capture_outcome: full` for a complete snapshot and `capture_outcome: dump-only` when the dump survived a failed full snapshot; a dump-only capture prints the dump details and exits nonzero, and `--resume <snapshot_id>` retries an eligible snapshot while a damaged recorded media set or missing original dump requires a fresh capture; treat the point as complete only after a `full` result. See the [Implementation Contract](implementation_contract.md#mvp-vs-post-mvp-scope) for the command-surface summary.

Build and persist a dry-run plan for a stored snapshot:

```bash
quickscale dr plan \
  --route railway-develop-to-railway-production \
  --snapshot-id <snapshot_id> \
  --source-service myapp-develop \
  --target-service myapp-production
```

`quickscale dr plan` evaluates three separate operational surfaces:

- `env_vars`: only a conservative allowlist of portable variables is eligible for automatic sync
- `database`: validates the stored authoritative dump against the target environment through the guarded restore dry run (the DR adapter invokes it directly; the standalone `quickscale_backups_restore` command also requires `--confirm`)
- `media`: validates source-side media sync using the stored media manifest and target runtime overrides

Provider-owned, secret, storage, host, and other environment-specific variables are surfaced as manual actions instead of being copied automatically.

Execute one or more surfaces explicitly:

```bash
quickscale dr execute \
  --route railway-develop-to-railway-production \
  --snapshot-id <snapshot_id> \
  --source-service myapp-develop \
  --target-service myapp-production \
  --database \
  --media \
  --env-vars \
  --rollback-pin-hours 24 \
  --rollback-pin-reason "pre-production cutover"
```

Resume the latest partial execute record for the same snapshot, route, source and target:

```bash
quickscale dr execute \
  --route railway-develop-to-railway-production \
  --snapshot-id <snapshot_id> \
  --source-service myapp-develop \
  --target-service myapp-production \
  --resume
```

Execution rules to remember:

- Choose at least one surface: `--database`, `--media`, or `--env-vars`, unless you use `--resume`, which retries only the surfaces from the latest execute record that still need follow-up
- Routes that involve Railway production require both `--rollback-pin-hours` and `--rollback-pin-reason` before first execution
- `snapshot_id` is the public stored-snapshot locator for DR workflows
- Database restore and media sync remain separate operational surfaces
- Media sync is source-side rather than a second restore path
- `quickscale dr execute --resume` uses stored verification records for the same snapshot, route, source and target to skip completed work and retry only incomplete, failed, partial, or manual-required surfaces; a receipt recorded for a different identity refuses the resume before any effect, and the operator reconciles the target by hand before a fresh execute without `--resume`; completed-with-warning database surfaces and do-not-rerun manual database evidence skip exactly like completed surfaces, and a stale receipt whose carried database evidence predates the dump's `restored_at` in the current catalog (or that never selected the database surface while the dump stands restored) refuses the database surface instead of repeating the replacement
- `--resume` requires the recorded Railway route identity to match the current run: the same services and the same Railway environments (an explicit `--source-railway-environment`/`--target-railway-environment`, or the linked environment resolved when the command builds its context). Matching route identity does not prove the database destination the earlier restore used; the backend container's configured database determines the restore connection. A completed media surface also requires the recorded object-store destination (backend, bucket, effective endpoint and object-key location as the transfer resolves them) to match a fresh dry run's destination
- A selected surface that ends `failed` or `partial` makes `quickscale dr execute` report failure after it stores and prints the same human or JSON report; a completed surface and an intentional skip (not selected, or already completed during `--resume`) keep their success status, except a completed database surface carrying a `post_restore_check_failed`, `restore_relink_failed`, or `restore_post_replacement_failed` warning, which fails the run (aggregate `partial`, nonzero exit, remaining surfaces stop) while the surface itself stays `completed` so resume never re-runs the replacement — on that later resume the carried warning keeps the aggregate `partial` but the resume exits `0` when its retried surfaces succeed, because no new check ran; an interrupted or unconfirmed-outcome database surface records `manual_required` with `do_not_rerun` and is treated by resume as completed do-not-rerun evidence, never as ordinary retryable follow-up, and a bare or database resume stopped by that current unresolved evidence reports `partial` with `manual_reconciliation` and exits nonzero without dispatching the database, while a resume limited to other surfaces keeps the ordinary follow-up exit and other `manual_required` surfaces stay reported follow-up rather than a command failure; if the verification report cannot be recorded, the command still prints the aggregated report (aggregate `partial`, nonzero exit) with any surface refusal visible, signals whether the verification record was proved not stored (a `verification_record_error` field in JSON output, with `verification_record_unconfirmed` set when storage is unconfirmed rather than proved not stored), and carries a `manual_reconciliation` instruction when the database already completed or its effects are uncertain — and the [CLI command contract](implementation_contract.md#cli-command-matrix) owns this exit behavior
- Railway-target `--media` requires the `storage` module backed by external object storage; Railway container disk is not a durable media target
- Raw secret values are never persisted into snapshot sidecars

Review the latest stored plan and execute records for one route:

```bash
quickscale dr report \
  --route railway-develop-to-railway-production \
  --snapshot-id <snapshot_id> \
  --source-service myapp-develop
```

Use `--json` on `capture`, `plan`, `execute`, and `report` when you need structured output for automation.

**The `apply` command** executes a configuration file to generate the project:

```bash
# Apply configuration (looks for quickscale.yml in current directory)
quickscale apply

# Apply specific configuration file
quickscale apply myconfig.yml

# Skip Docker operations
quickscale apply --no-docker

# Skip module embedding
quickscale apply --no-modules

# Replace a non-empty project directory after staging the new generation
quickscale apply --force

# At or after the 0.90.0 floor, continue an existing project after manually adopting every
# named contract step (below the floor this stops with the intermediate-path instruction)
quickscale apply --acknowledge-contract-vintage

# Proceed past an unrecorded manual check, recording only the verified steps
# (a recorded step whose witness or pin proof fails still stops apply)
quickscale apply --confirm-contract-adoption

# Run without prompts, accepting each prompt's declared default
quickscale apply --yes
```

`--no-modules` skips embedding without claiming the skipped modules are installed: managed
wiring is regenerated from the modules recorded in `.quickscale/state.yml`, and a module listed
only in `quickscale.yml` stays pending in `quickscale status` until a later apply embeds it.

`plan`, `apply`, `update`, and `remove` accept `--yes` (alias
`--non-interactive`). A prompt's declared default is used, so a new prompt with
a default cannot change an unattended run. `remove`'s deletion confirmation
declares "no", so unattended removal still requires `--force`. The CLI exits `0`
on success, `1` when a prompt is cancelled or the command fails, and `2` on a
usage error. The cancellation status covers terminal prompts in every command,
including `quickscale push` and `quickscale deploy railway`; declining an
optional choice that lets the command continue is not a cancellation.

**Apply execution order**:
1. Validate configuration file
2. Generate project from theme
3. Initialize git repository
4. Create initial commit
5. Auto-commit pending `quickscale.yml` / `.quickscale/` changes in existing projects so git subtree embed runs from a clean tree
6. Embed selected modules (via git subtree)
7. Refresh the Poetry lockfile and install dependencies
8. If this is an existing project and Docker will not serve it (`docker.start: false` or `--no-docker`), run local migrations and the cache-table bootstrap under the one-shot privileged command mode after the dependency refresh (these commands use `DATABASE_URL`; ordinary serving keeps `QS_RUNTIME_DB_URL`)
9. If Docker auto-start is enabled, follow the [Docker startup admission rules](docker_workflows.md#auto-start-behavior) before starting services and running container migrations
10. Otherwise leave startup as a manual next step; a fresh project without Docker auto-start, and `--no-docker` on a fresh project, also keep migrations as operator-managed steps (use the privileged prefix shown above)

For existing projects, that pre-embed auto-commit is limited to QuickScale-managed config/state files. User-owned code changes are not swept into the commit.

**Installed module version tracking**:
- After embedding, QuickScale reads each installed module version from the embedded `modules/<name>/module.yml` file.
- `.quickscale/state.yml` records that canonical manifest version, and `.quickscale/config.yml` mirrors the same normalized value for legacy update/push compatibility.
- If a packaged module also exposes a package version string, treat `module.yml` as authoritative and expect the package metadata to match it.

**Typical Plan/Apply Workflow**:
```bash
# Step 1: Create configuration
quickscale plan myapp
# → Interactive wizard runs
# → Creates myapp/ directory with quickscale.yml inside

# Step 2: Enter project directory
cd myapp

# Step 3: Review configuration (optional)
cat quickscale.yml

# Step 4: Apply configuration
quickscale apply

# Step 5: Start development
quickscale ps                    # If Docker auto-start was enabled
quickscale manage createsuperuser

# If Docker auto-start was disabled on a fresh project, or you used --no-docker
# on a fresh project:
quickscale up
quickscale manage migrate
# or: QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" poetry run python manage.py migrate

# Existing-project apply with docker.start: false or --no-docker already ran
# the privileged local schema bootstrap (migrations and cache table) against
# DATABASE_URL; the server keeps QS_RUNTIME_DB_URL.
# use quickscale up only if you want Docker services running afterward.
```

**Benefits over `init`**:
- ✅ Declarative: Configuration is version-controllable
- ✅ Reproducible: Same config produces same project
- ✅ Reviewable: Preview before execution
- ✅ Modular: Includes module embedding in one step

### 4.5) Module Reconfiguration Lifecycle (Remove → Re-add)

Use this workflow when you need to change immutable module options or fully refresh a module embed.

**Step-by-step runbook**:

```bash
# 1) Remove module from current project
quickscale remove <module>

# 2) Re-add module through plan wizard (can update options)
quickscale plan --add <module>

# 3) Re-apply desired state (re-embeds module and reconciles state/wiring)
quickscale apply
```

**Do you need `quickscale apply` after remove?**
- **Yes** when you re-add a module or want QuickScale to reconcile desired/applied state and managed wiring.
- **Recommended** even after remove-only operations to ensure no config drift remains.

**Do you need `quickscale down` / `quickscale up`?**
- Existing-project `quickscale apply` follows the [Docker startup admission rules](docker_workflows.md#auto-start-behavior). With `docker.start: false` or `--no-docker`, it runs the privileged local schema bootstrap (migrations and cache table) instead.
- Use `quickscale down` + `quickscale up` only if:
  - you already stopped services,
  - you changed Docker/runtime settings and want a clean restart,
  - or you need to verify startup from a clean container state.

**Database note**:
- `quickscale remove <module>` accepts only a bare module slug whose directory resolves inside `modules/`; `.`, `..`, path separators, and symlinks escaping that directory are rejected before any state read or deletion.
- `quickscale remove` removes module code and state references, but does not automatically drop module tables.
- It also removes the module's managed `pyproject.toml` path dependency and refreshes `poetry.lock`; if the lock refresh fails, the removal rolls back the module tree and project files. A same-named user replacement that points somewhere else is left untouched.
- If you need full data removal, run reverse migrations before/after removal as appropriate for your module.

**Quick decision guide**:
- Change mutable options only → `quickscale plan --reconfigure` + `quickscale apply`
- Change immutable options → `quickscale remove <module>` + `quickscale plan --add <module>` + `quickscale apply`
- Update embedded module code from upstream split branch → `quickscale update`

### Docker deployment

Generated projects include Docker support for both development and production. After generating a project:

```bash
# Development with Docker Compose v2
cd myapp
# The generator wrote .env with your host UID/GID. A fresh clone has none,
# so create it from .env.example and set DOCKER_UID/DOCKER_GID to your host IDs.
docker compose up --build
docker compose exec -e QS_PRIVILEGED_COMMAND=migrate -e QS_RUNTIME_DB_URL= backend python manage.py migrate

# Production Docker build
docker build -t myapp:latest .
docker run -p 8000:8000 \
  -e SECRET_KEY=your-secret \
  -e ALLOWED_HOSTS=yourdomain.com \
  -e DATABASE_URL=postgresql://user:pass@host:5432/db \
  -e QS_RUNTIME_DB_URL=postgresql://runtime_user:pass@host:5432/db \
  myapp:latest
```

`QS_RUNTIME_DB_URL` is required for runtime serving, and the app fails closed when it is unset;
`DATABASE_URL` remains the privileged connection for migrations and one-shot commands. Before the
serving container starts, provision the restricted `NOSUPERUSER`/`NOBYPASSRLS` role named in
`QS_RUNTIME_DB_URL` and run `./predeploy.sh` against the target database, because the serving
container never applies migrations. Configure the storage module for uploads, or set
`QS_ALLOW_LOCAL_MEDIA=1` for a development or test deployment that accepts container-local media
loss.

The bare `docker run` example above is a container smoke check, not a deploy rehearsal: it does not
run `./predeploy.sh`, wire the disposable database, or check `/ready/`. Use `make prod-local` before
a Railway deploy; see [Test locally before deploying](../deployment/railway.md#test-locally-before-deploying).

The `Dockerfile` uses multi-stage builds (builder + runtime) for production efficiency. The generated project keeps the `docker-compose.yml` file name, and that file includes PostgreSQL for local development.

## Commands quick reference

**CLI Commands (Current)**:
- CLI help: `quickscale --help` (the full command tree, with every option and argument)
- Create config: `quickscale plan <project-slug>`; use `--yes` to take the wizard defaults without prompting
- Apply config: `quickscale apply [config.yml]`; use `--yes` for unattended runs

**CLI Commands (Development)**:
- Start services: `quickscale up`
- Stop services: `quickscale down`
- View logs: `quickscale logs [service]`
- Service status: `quickscale ps`
- Container shell: `quickscale shell`
- Django commands: `quickscale manage <cmd>`; `quickscale manage --help` lists them by app
- Logs: `quickscale logs [service]`, where `service` is declared in `docker-compose.yml`

**CLI Commands (Modules)**:
- Update installed modules: `quickscale update`; `--yes` accepts the continue prompt's declared default
- Push module changes: `quickscale push --module <name>`
- Remove module: `quickscale remove <module>`; `--force` skips the removal confirmation
- Project status: `quickscale status`

**CLI Commands (Disaster Recovery & Promotion)**:
- Capture a route source snapshot: `quickscale dr capture --route <label> [--resume <snapshot_id>]`
- Build a DR plan: `quickscale dr plan --route <label> --snapshot-id <snapshot_id>`
- Execute selected or retryable DR surfaces: `quickscale dr execute --route <label> --snapshot-id <snapshot_id> [--database] [--media] [--env-vars] [--resume]`
- Review stored route reports: `quickscale dr report --route <label> --snapshot-id <snapshot_id>`

## Git subtree

`quickscale plan`/`apply`, `quickscale update` and `quickscale push --module <name>` wrap the git-subtree mechanics; running `git subtree` by hand is unsupported for module management. Distribution model: [decisions.md § Module & Theme Architecture](decisions.md#module-theme-architecture).

## Where to find more information

- Technical decisions and authoritative feature scope: [decisions.md](./decisions.md)
- Scaffolding and generated project structure: [generated_project_structure.md](./generated_project_structure.md)
- Roadmap and release milestones: [roadmap.md](./roadmap.md)
- Generator templates (look under `quickscale_core/src/quickscale_core/generator/templates/`)
- Top-level README for newcomer guidance: [README.md](../../README.md)
