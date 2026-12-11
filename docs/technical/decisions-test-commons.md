# Test-Commons Ownership (Authoritative)

<a id="test-commons-ownership"></a>
## Test-Commons Ownership Rule

**Rule:** Define the boundary between
org-context runtime helpers and cross-module test plumbing, citing the
`apply_force_rls`/`revert_force_rls` seam as the existing house pattern
for a working shared-commons precedent.

**Ownership:**

1. **`quickscale_modules/orgs/` owns org-context runtime helpers** — the
   `reset_current_org_id()`, `org_scope()`, `operator_access()`, and
   `operator_access_for_command()` public
   API surface is owned by the orgs module and lives in
   `quickscale_modules_orgs.current_org`.  No test code may maintain a
   private copy of these helpers.
2. **`tests_shared/` owns cross-module test plumbing** — reusable fixture
   modules (e.g. `isolation.py`, `reset_state.py`) and any future
   cross-module test infrastructure live under `tests_shared/`.  No module
   conftest may maintain a private copy of the per-test state-reset
   contract or any sanctioned cross-module test utility that already exists
   in `tests_shared/`.  The one core-shipped exception is the shared
   test-settings base and conftest plugin (rule 18): they live in
   `quickscale_core.testing`, because every module suite already depends on
   core and a split module branch carries core while it cannot import the
   repo-root `tests_shared/` package.

**Precedent — `apply_force_rls`/`revert_force_rls`:** The
`apply_force_rls`/`revert_force_rls` seam is the house pattern for a working
shared-commons relationship.  Orgs owns the RLS policy-management helper,
each tenant module calls it during its own migration, and no module
maintains a private copy.  This same principle extends to the test
plumbing layer.

**Enforcement:** Any module conftest that defines a fixture whose
documentation or identifier references resetting `app.current_org_id`,
`SET ROLE`, execute-wrapper priming memo, or the Django cache MUST import
the shared `reset_test_state` fixture from `tests_shared.reset_state`.
New cross-module test utilities must be placed in `tests_shared/` rather
than duplicated across module conftests.

**Related docs:** [decisions.md](./decisions.md) | [roadmap.md](./roadmap.md) | [CHANGELOG.md](../../CHANGELOG.md)
