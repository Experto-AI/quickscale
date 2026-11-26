# Website Migration Upgrade Path (Authoritative)

> **Related docs**: [decisions.md](./decisions.md) | [roadmap.md](./roadmap.md) | [beta-site-migration.md](../planning/beta-site-migration.md)

This companion owns the two-stage upgrade path for newer projects: the `website_migration`
maintainer tool plus the maintained recipient prompt. [decisions.md](./decisions.md) remains the
tie-breaker.

## Two-stage path

**Decision:** One upgrade path in two stages.

- ✅ `website_migration` MUST perform the deterministic work: classification, identity
  reconciliation, the file copies, project-owned app carry, dependency merges, the design port,
  and the local verification stack.
- ✅ The tool MUST emit every unresolved gap it recorded into the recipient's
  `MIGRATION_PROMPT.md` in the prompt's remaining-work form: the action slug, its detail, its
  paths, and the governing rule.
- ✅ The prompt-driven port (`MIGRATION_PROMPT.md`, worked with `CUTOVER.md` for the live step)
  MUST close only what the tool reports it could not.
- ✅ The emitted prompt MUST name its format version (`HANDOFF_PROMPT_VERSION`) from the versioned
  renderer in QuickScale, so the recipient does not rely on a copy only it holds.
- ✅ The emitted module list MUST be a divergence triage, not a verdict: classification compares
  donor module content against the recipient's current modules, so the list holds both older
  copies the current content supersedes and real local edits.
- ✅ The [gap ledger](../planning/beta-site-migration.md#gap-ledger) MUST be the prompt's input:
  an iteration's open gaps arrive as remaining-work items, and the ledger records what each stage
  covered so neither stage repeats the other.

## Boundary rule

A gap that recurs across releases MUST move into code — a `tool fix`, a `playbook step`, or an
`upstream to module` change. A one-off MUST stay in the prompt as a `project decision`.

The 2026-10 gap ledger is the worked example: the pre-facade settings rewrite (G-001), the carried
migration operations (G-002), the missing CI/runtime environment inheritance (G-008, G-009), the
carried Django symbols (G-010), and the adopted package-root modules (G-011) each became tool
behavior; the staged wheelhouse export (G-004) became a playbook step; and the pre-port manual-port
surfaces (G-007) stayed with the prompt as a recorded decision.

## Revocation trigger

A second long-lived project or a template security fix MUST revoke the two-stage split. The prompt
stage is written for one port at a time, and a security fix MUST ship in code the generator and the
tool control, not in a prompt a port skips. Supporting further projects meets the "second
long-lived project" trigger.

## Count to watch

The count is declared adoption steps per release, measured from
`quickscale_core/src/quickscale_core/data/project_contract.yml`: the top-level `steps` entries and
their nested `adoption_steps`. It went 58 steps on 2026-10-23 (61 at the 2026-10-29 audit), 68
steps / 131 sub-steps at the 2026-11-02 architecture audit (`1edc5293`), and **72 steps / 135
sub-steps** after the request-only shell-route, read-only admin-field, generated error-mail, and
generated React theme dependency-refresh slices; later slices added the operator-read-scope,
purge-writer binding, session-backed org selection, org-list pagination, and purge-authority port
steps; the blank-optional form-field manual step and the restore-purge-preflight package step
raised that count to **80 steps / 146 sub-steps**.
The ownership-class work adds each step's ownership class and
the manual content/hash-check rule, the deterministic-write rule makes a managed/region step's
deterministic write its adoption, the manual-check gate verifies every manual check before recording
it and refuses an unchecked tenant-isolation lane, and the declaration sweep declares the checks on
every manual step; none mints a step, so the count is unchanged. The package-only, automatic-record
and region-refresh slices record a pin-proven package-only step with no flag, record every verified
manual and informational step automatically, and give a no-delta apply a non-bulk region refresh;
the acceptance probe closes with an existing project recording the request-only shell-route step
from its installed pin and serving the routes with no hand edit. The
current measured count is **178 steps / 334 sub-steps**, including the Gunicorn access-log
steps; a later purge-journal update replaces the retired purge-journal
location step with one manual step carrying three adoption entries. The target is zero:
`website_migration` and the playbook MUST absorb what the port did by hand.

## Port evidence — what the tool covered, what the port did by hand

From the landed `bap-web-new` run report and the prompt's recorded slices:

| Area | Covered by |
|---|---|
| Preflight, file classification, and identity reconciliation | `website_migration` |
| Frontend page and component copies, selected Django files, symbol merge | `website_migration` |
| Project-owned app carry, registration, URL mount, migration regeneration | `website_migration` |
| Pre-facade `settings/production.py` rewrite onto the runtime facade | `website_migration` |
| Path-dependency sync, frontend dependency merge, and the donor design port | `website_migration` |
| Local verification stack and the handoff prompt | `website_migration` |
| Reconciling the donor's divergent frontend sources and tests (the pre-port surfaces) | the prompt-driven port |
| Triaging the donor's module divergences (older copies accepted, local edits upstreamed or re-expressed) | the prompt-driven port |
| Test parity, live parity, and the committed design baselines | the prompt-driven port |
| The cutover script, its reseed step, and the rehearsal | the prompt-driven port (`CUTOVER.md`) |
| Repinning to the moving `v89` tree and the module re-embed | the prompt-driven port |

Re-read against this evidence at the 2026-11-02 confirmation, the split still holds: every
recurring 2026-10 gap is tool behavior or a playbook step, the one-off surfaces stay in the
prompt, and `bap-web` remains the only long-lived project, so the second-project trigger has not
fired.

**Related docs:** [roadmap.md](./roadmap.md) | [arch-audit.md](../others/arch-audit.md) |
[beta-site-migration.md](../planning/beta-site-migration.md)
