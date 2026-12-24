# QuickScale Plan/Apply System

## Overview

QuickScale implements a Terraform-style plan/apply workflow for project configuration. Users declare desired state in YAML, and QuickScale applies changes incrementally.

**Core Principle**: Declarative YAML (WHAT, not HOW). The YAML describes what you want; the execution engine knows the correct order.

---

## Commands

| Command | Purpose |
|---------|---------|
| `quickscale plan <project-slug>` | Interactive wizard → creates `quickscale.yml` |
| `quickscale plan --add` | Add modules to existing project |
| `quickscale plan --reconfigure` | Reconfigure existing modules |
| `quickscale apply [config]` | Execute configuration (default: `quickscale.yml`) |
| `quickscale status` | Show current vs desired state |
| `quickscale remove <module>` | Remove an embedded module and its managed dependency |

Full CLI surface: [implementation_contract.md § CLI Commands](implementation_contract.md#cli-command-matrix). Interactive mode is the default; `--yes`/`--non-interactive` accepts each prompt's declared default for unattended runs.

---

**Two Orthogonal Concerns**:
| Concern | Commands | Purpose |
|---------|----------|---------|
| **Configuration** | `plan`, `apply`, `status`, `remove` | What modules to install and how to configure them |
| **Code Updates** | `update`, `push` | Sync module code with QuickScale upstream |

---

## File Structure

```
myapp/
├── quickscale.yml              # Desired state (user edits)
├── .quickscale/
│   ├── state.yml               # Sole authoritative applied-state store (auto-managed)
│   └── <name>.lock             # Advisory lock for project-operation serialization
├── modules/
│   ├── auth/                   # Embedded modules
│   └── blog/
└── myapp/
    └── settings.py             # Contains mutable module config
```

---

## Schema Definitions

### `quickscale.yml` (Desired State)

```yaml
version: "1"

project:
  slug: myapp
  package: myapp
  theme: showcase_react

modules:
  auth:
    registration_enabled: true   # Mutable
    email_verification: optional # Mutable
    session_cookie_age: 1209600  # Mutable
    authentication_method: email # Immutable
  blog:
    posts_per_page: 20

docker:
  start: true
  build: true
```

`version` is the desired-state schema version, not the QuickScale release
number. The current desired-state contract requires the string `"1"`.

`project.package` must be a lowercase Python identifier that does not shadow a
reserved import, a shipped QuickScale module import root, or a generated
scaffold path; plan, YAML validation and direct generation apply the same rule
before writing files. The inferred package (the slug with hyphens replaced by
underscores) is checked too, so a refused slug can keep its name with an
explicit distinct `--package`.

Auth desired config fails hard at the `quickscale.yml` boundary before
sanitize/normalize compatibility helpers run. Only the canonical desired-config
keys are accepted: `registration_enabled`, `email_verification`,
`authentication_method`, and optional `session_cookie_age`. Already-written
`.quickscale/state.yml` snapshots and state-derived wiring remain tolerant of
legacy auth keys so older projects can re-apply without rewriting historical
state first.

### `.quickscale/state.yml` (Applied State — Sole Authoritative Store)

```yaml
version: 0.87.0

project:
  slug: myapp
  package: myapp
  theme: showcase_react
  created_at: "2025-11-28T10:00:00"
  last_applied: "2025-11-28T10:30:00"

modules:
  auth:
    version: 0.87.0
    commit_sha: "abc1234"
    embedded_at: "2025-11-28T10:05:00"
    options:
      registration_enabled: true
      email_verification: optional
      session_cookie_age: 1209600
      authentication_method: email
    # Consolidated tracking fields (Phase 2 / M2):
    prefix: splits
    branch: splits/auth-module
    installed_at: "2025-11-28T10:05:00"

managed_files:
  - path: myapp/settings/base.py
    hash: sha256hex...
    applied_at: "2025-11-28T10:30:00"

managed_regions:
  - path: Makefile
    region: module make targets
    hash: sha256hex...
    applied_at: "2025-11-28T10:30:00"
```

`project_contract` records the contract version the project was generated or
last applied against; it is the independent direct-upgrade-floor
discriminator: a known value below the floor refuses, and a value at or after
the floor narrows actionable checks to the floor window.
The nullable `project.contract_version` is a monotonic completion mark: it
records the last release in the contiguous sequence of fully credited
applicable releases — every applicable obligation credited by its version key
or a qualifying recorded alias, stopping at the first incomplete applicable
release — and a write never lowers it. It is omitted when unset, a malformed
value refuses state loading, and the recorded `adopted_contract_steps` tokens
stay the authority for which steps are adopted — pending is always computed
from that ledger and the currently installed modules, so a module installed
after the mark was stored can leave an older vintage pending while the stored
scalar stands. Writers record newly adopted steps and first-install module
vintages by their release-keyed version key, preserve legacy tokens already
in `adopted_contract_steps` by union, stamp a fresh snapshot's
`contract_version` with the generation release while withholding
sealed-module step tokens until the adopted proof evaluates them, so a
withheld applicable sealed step leaves the fresh scalar at the last fully
credited release below its release, and persist the derived
monotonic scalar on each locked recording write; a recorded package proof that
fails on that run blocks advancement through its release without lowering a
stored scalar.  An absent `project_contract`
whose stored `contract_version` has completed the floor window's declared
vintage narrows actionable checks — shared pending/enforcement, apply's
post-write content gate and deploy's witness admission — to the floor window
without stamping `project_contract`, while read-only diagnostics keep the
declared all-steps window.  Shared pending-step, status and enforcement checks
apply that dual read: a recorded token credits an obligation by its version key
or a unique legacy alias, and displayed pending lists keep the legacy ids.

``managed_regions`` records the hash of each marker-paired managed region's
body; the surrounding lines in ``Makefile``, ``.github/workflows/ci.yml``,
``docker-compose.yml``, and ``Dockerfile`` stay user-owned.

Legacy `.quickscale/config.yml` and `.quickscale/file_hashes.yml` are compatibility inputs only: read-through imported when the consolidated sections above are absent, ignored when present.

### Module Manifest (`module.yml`)

```yaml
name: auth
version: 0.87.0

config:
  mutable:                       # Can change after embed
    registration_enabled:
      type: boolean
      default: true
      django_setting: ACCOUNT_ALLOW_REGISTRATION
    email_verification:
      type: string
      default: none
      django_setting: ACCOUNT_EMAIL_VERIFICATION
      validation:
        choices: [none, optional, mandatory]
    session_cookie_age:
      type: integer
      default: 1209600
      django_setting: SESSION_COOKIE_AGE

  immutable:                     # Cannot change after embed
    authentication_method:
      type: string
      default: email
      validation:
        choices: [email, username, both]
```

Optional sections: `extension_surfaces`, `managed_files`, `ci_env`, `operations`,
`throttle_scopes`, `frontend_resources`, `islands`, `project_blocks`, `derivation`, and
`contract_vintage`. `extension_surfaces` declares the module's documented extension mechanisms
from the Module Conventions rule 52 vocabulary; it is declaration metadata with no runtime
wiring, and `make check-module-conventions` keeps it in agreement with the README and the files
the module ships.
`frontend_resources`
is the retired SPA's theme resource contract: `paths` mapped a resource name to
a module-relative API subpath and `payload_types` declared a response type; the
SPA retirement no longer renders the managed hooks file, and template pages call
the module's services directly. The field remains in the schema for
compatibility until the naming release removes it. `islands` declares each custom-element island as a
`{tag, entry}` pair: the tag is a `qs-<module>-` custom-element name and
`entry` is the module-relative file that registers it; the declaration is the
manifest's source for one Vite entry, and `quickscale check` validates the tag
and the entry file. `project_blocks` declares the module's generated-project
Make targets and test environment, CI environment/steps/jobs, and Compose credential
pass-through; `apply` renders each into the marker-paired managed region of the
user-owned `Makefile`, `.github/workflows/ci.yml`, and `docker-compose.yml`, and
renders the core-owned Dockerfile and Compose frontend regions from their
constant bodies
([generated_file_ownership.md](generated_file_ownership.md#managed-module-regions-in-user-owned-root-files)).
`serving_strip_env` is the one generation-only declaration: it names the privileged
maintenance credentials the generated `start.sh` removes before any Django import, and
`apply` does not rewrite an existing launcher.

---

## State Management

**Operational properties** the desired/applied state split produces:

- **Declarative**: the user specifies desired state in YAML; the tool computes and executes the changes
- **Idempotent**: running apply with unchanged config is a safe no-op
- **Incremental**: apply computes the delta between desired and applied state and only applies what is necessary
- **Traceable**: the state file records which modules, versions, and commits were applied, and when
- **Recoverable**: state enables drift detection and recovery workflows

**Consolidated State (Phase 2 / M2)**:
1. **State file** (`.quickscale/state.yml`): Sole authoritative applied-state store, with consolidated sub-sections for module-tracking metadata (`prefix`, `branch`, `installed_at`), managed-file drift/hash records (`managed_files`), and marker-paired region body hashes (`managed_regions`).
2. **Advisory lock** (`.quickscale/<name>.lock`): Exclusive-create file-based lock that serializes concurrent project operations (apply, update, remove and deploy's admission through its remote phase). Fail-fast contention; stale-lock inspection and manual-clear guidance only.
3. **Legacy compatibility**: `.quickscale/config.yml` and `.quickscale/file_hashes.yml` are compatibility inputs only — read-through imported when `state.yml` lacks consolidated sections, ignored when consolidated sections are present. Leftover legacy files may remain on disk as ignored compatibility debris after a successful authoritative save.
4. **Drift diagnostics**: `quickscale status` text and `--json` output report state consolidation status, legacy files on disk, legacy-compat active mode, per-module tracking completeness, managed-files consolidation, filesystem drift, managed-file drift, managed-region drift (including a missing or malformed marker pair), version drift, and module template overrides (see the [module-template guidance](user_manual.md#customizing-a-module-template)).
5. **Update journal** (`.quickscale/update-journal.yml`): recovery intent for one `quickscale update`; it records the pre-pull commit, module targets, the transaction's phase (`prepared`, `mutating`, `finishing`, `committed`) and the intended image of every tracked replacement before that replacement publishes, then the recorded output digests after it, and the state writer's exact published state bytes as its state intent before the atomic rename, never applied state. The update writes `state.yml` once for the set and clears the journal only after a just-completed set commit, a just-returned no-op or the resumed complete proof; a `committed` record whose proof fails keeps the journal. Pre-publication stages are transaction-owned under `.quickscale/update-staging/<transaction id>/`; a resume removes only that root and refuses another transaction's entry. Versions 1 and 2 stay readable with no phase or intended images; a reader that predates version 3 refuses it. `apply`, `deploy railway` and `remove` refuse while it is pending; apply and deploy recheck it under the operation lock before any state write or remote dispatch, deploy also refuses a pending apply recovery ledger there, and `update` likewise refuses under that lock while a pending apply recovery ledger exists. The next update resumes the recorded set, refusing a commit, foreign stage, unproven `committed` record or unrecorded change it would restore over.

**Apply logic**:
1. Acquire advisory lock on `state.yml` (fail-fast if held)
2. Read desired state from `quickscale.yml`
3. Read applied state from `.quickscale/state.yml` (read-through import from legacy files when consolidated sections are absent)
4. Verify filesystem matches state file
5. Calculate delta (what's new, changed, or removed)
6. Apply only the delta
7. Write new state to `.quickscale/state.yml` with consolidated sub-sections
8. Release advisory lock

---

## Configuration Mutability

Following Terraform's pattern:

| Type | Storage | Can Change? | How to Change |
|------|---------|-------------|---------------|
| **Mutable** | `settings.py` | ✅ Yes | Edit YAML → apply |
| **Immutable** | Generated code | ❌ No | Remove module → re-embed |

**Mutable config update**:
```
quickscale apply
→ Detects email_verification: none → mandatory
→ Updates settings.py: ACCOUNT_EMAIL_VERIFICATION = "mandatory"
→ Restarts Docker
```

**Immutable config change attempt**:
```
quickscale apply
→ Detects authentication_method: email → username (IMMUTABLE)
→ Error: "Cannot change immutable config"
→ Suggests: quickscale remove auth → edit YAML → apply
```

---

## Execution Order

When `quickscale apply` runs:

1. Generate the project (first time); a first provision interrupted before its
   state snapshot resumes without regenerating when the recovery ledger names an
   intent and every present module prefix is a verified completed embed
2. Initialize git + initial commit (first time)
3. For each module:
   - Reuse a scheduled module whose local `Add module` checkpoint, subtree
     trailer and clean worktree prove the earlier embed (carry its verified ref);
     refuse any other existing module path as ambiguous
   - Otherwise embed module with config
   - Stage the authoritative QuickScale files and `modules/<module>`, then commit
     (the transient `.quickscale/apply-recovery*` ledger and unrelated staged
     edits stay out; an already-tracked legacy ledger is untracked first)
4. Refresh the lockfile and install dependencies
5. If an existing project will not be served by Docker (`docker.start: false` or `--no-docker`), run migrations and the cache-table bootstrap under the one-shot privileged command mode (`DATABASE_URL`; ordinary serving keeps `QS_RUNTIME_DB_URL`)
6. If `docker.start: true` and `--no-docker` is not set, start Docker services and run migrations in the backend container
7. Otherwise — a fresh project without Docker auto-start, or a fresh `--no-docker` apply — leave startup and migrations as operator-managed steps; use the one-shot privileged prefix shown in the user manual

**This order is fixed** — there's only one correct sequence.

---

## Error Handling

| Scenario | Behavior |
|----------|----------|
| Directory exists, no `state.yml` | A verified first-provision retry (an intent-bearing ledger and every present prefix proven complete) resumes without `--force` and without regenerating; any other nonempty target refuses without `--force`, while an eligible stateless target without embedded module evidence is staged and swapped with `--force` (an unrecorded module directory refuses even with `--force`) |
| Directory exists, with `state.yml` | Apply resumes incrementally; `--force` does not replace an applied project or override recovery and unrecorded-module refusals |
| Stranded interrupted force swap (retained sibling backup not settled) | Apply refuses and names the exact `.qs-swap-*` backup beside the target; status reports the same backup and procedure; recover manually following the git model — move the backup's `.git` back into the target when one is there, `git status`, restore tracked files from the backed-up copies (preserving uncommitted changes), leave tracked files still in place untouched as live originals, rename a live entry colliding with a backed-up path to a quarantine sibling first (preserved, never deleted) so the original lands at its exact path, and run `git restore -- <path>` only for a tracked path `git status` shows deleted with no copy in the target or the backup, never a blanket `git clean`, move untracked and ignored files back too (in a non-git project every backed-up file), verify the restored files, then remove the marker and backup from beside the target and re-run the original apply command with its selected config, working directory, and options (`--force` for a restored stateless target). See [Plan/Apply Contract Summary](implementation_contract.md#planapply-architecture) |
| Module recorded in `state.yml` | The delta leaves it alone; its recorded tracking is reused and it is not re-embedded |
| Scheduled module prefix | Reuse a verified completed embed and carry its exact ref; refuse an existing path that cannot be proven (dirty, partially cleaned, or tracked but missing from the worktree) |
| Changed intent with `--discard-recovery` and a generated scaffold or an unresolved module prefix | Refuse before the recovery pointer changes; re-run with the original intent, or reconcile and remove the scaffold or prefix. Omitting a module from the desired YAML does not reconcile its interrupted prefix. |
| Retry drops a recorded `--confirm-contract-adoption` or `--acknowledge-contract-vintage` flag | Refuse before any write; re-run with the original flag. Adding a flag the bound run did not pass is accepted. |
| Immutable config changed | Error + suggest remove/re-embed |
| Project package changed | Error + reconcile the selected configuration with the recorded package (or restore the recorded state) and re-run the original invocation; package renames are not supported after generation (see [Plan/Apply Contract Summary](implementation_contract.md#planapply-architecture)) |
| Legacy or non-canonical auth keys in `quickscale.yml` | Error + show the canonical auth desired-config contract before sanitization |
| `notifications` targets live Resend delivery with the placeholder sender or a missing API-key env-var reference | Error + refuse apply rather than silently keep production on the console backend |
| Git has uncommitted changes | Warning + ask to continue |
| Docker not running | Skip restart + show instructions |

---

## References

- **Decisions**: [decisions.md](./decisions.md)
- **Roadmap**: [roadmap.md](./roadmap.md)
- **User Manual**: [user_manual.md](./user_manual.md)
