# Release v0.90.0 — Post-Cutover Maintenance

**Date:** 2026-11-02 · **Status:** Prepared release artifact

## Summary

The generated `showcase_react` starter now resolves patched versions of `zod`, `undici`,
`postcss-selector-parser`, and `minimatch`, and its form schema uses the zod 4 API. A freshly
generated project's full and production dependency audits report no known vulnerabilities.
Generated production settings also stop inventing `<project>.com` error-mail addresses: the
notifications sender supplies the fallbacks when that module is installed, and `ADMINS` stays
empty otherwise unless `ADMIN_EMAIL` is set.

Existing projects adopt the current frontend dependency files together; the zod upgrade is a
major-version change that touches the generated form schema.

## Highlights

- **Patched React theme dependencies.** A fresh `showcase_react` project resolves zod 4.6.7,
  undici 8.12.x, postcss-selector-parser 6.1.5, and minimatch 11.0.x, with no known
  vulnerabilities in the full or production audit.
- **Untouched optional form fields submit.** A generated React form accepts a blank optional email,
  URL, minimum-length or regex field instead of blocking the submission, while required blanks and
  invalid non-empty values still fail.
- **Organization selection is session-backed.** The generated SaaS shell shows the active
  organization without a switcher and offers no second-organization create action; opening a
  workspace is a full document navigation through `/orgs/<slug>/select/`, which records the active
  organization before the SPA loads, so flat blog, listings, and CRM content follow it.
- **Organization lists keep every page.** The organization JSON API returns one bare page sized by
  `QUICKSCALE_ORGS_ORGANIZATIONS_PER_PAGE`, and the generated theme follows pages to the empty
  page, so a multi-membership account keeps every workspace reachable.
- **Non-interactive CLI runs.** `quickscale plan`, `apply`, `update`, and `remove` accept
  `--yes`/`--non-interactive` and answer each prompt with its declared default, so CI and upgrade
  automation run without reproducing a keystroke sequence.
- **Generated error mail has a real sender.** Production settings derive `DEFAULT_FROM_EMAIL`,
  `SERVER_EMAIL`, and `ADMINS` from the notifications module's applied sender when it is
  installed, and otherwise leave `ADMINS` empty unless `ADMIN_EMAIL` is set.

## Breaking changes

- **Update's continue prompt defaults to yes.** Pressing Enter at `quickscale update`'s
  "Continue with update?" prompt proceeds, and a declined prompt now exits nonzero like the other
  automated commands instead of returning success.

- **zod 4.** The theme's form schema moves from zod 3 to zod 4 and uses `z.email()`/`z.url()` for
  typed fields. A project that keeps its earlier `frontend/src/components/forms/FormRenderer.tsx`
  or lockfile will fail type-checking or keep resolving the advisory-affected packages; adopt the
  four dependency files together.

- **An account creates one organization.** Ordinary organization creation through `/orgs/new/` or
  `/orgs/api/` succeeds only while the account has no organization membership; a second create
  returns a validation error, writes no organization or membership rows, and leaves the
  active-organization session unchanged. Invitation acceptance, Django admin, and
  `quickscale_orgs_create_site_org` remain separate operator or invitation paths.

- **Ordinary workspace switching leaves the generated shell.** Fresh `showcase_react` generations
  show the active organization without a selector and remove the organizations page's create
  action. A retained legacy multi-membership account opens a workspace through the document route
  `/orgs/<slug>/select/`, which records the session before the SPA reloads. Existing projects keep
  their user-owned theme files until they adopt `OrgSwitcher.tsx`, `OrgListPage.tsx`,
  `useModules.ts`, and the current orgs module mount.

- **The organization list API returns a bare page.** `GET /orgs/api/` no longer wraps memberships
  in `{"organizations": [...]}`. It returns one page sized by
  `QUICKSCALE_ORGS_ORGANIZATIONS_PER_PAGE` (default 50), ordered by organization name then id, and
  answers `[]` past the end. A client that reads the old envelope, including a retained user-owned
  `useOrgs.ts`, sees no organizations until it adopts the paged consumer.

## Upgrade steps

1. Compare and adopt the current `frontend/package.json`, `frontend/pnpm-workspace.yaml`,
   `frontend/pnpm-lock.yaml`, and `frontend/src/components/forms/FormRenderer.tsx` together. The
   workspace override resolves `minimatch` 11; the lock resolves the patched `zod`, `undici`, and
   `postcss-selector-parser` versions; and the form schema uses the zod 4 API.
2. Run `pnpm install --frozen-lockfile` and rebuild the frontend with `pnpm build`.
3. Compare and adopt the current `settings/production.py` email block. The block remembers the
   sender a module projects onto `DEFAULT_FROM_EMAIL` before installing Django's localhost
   fallbacks, and `ADMINS` uses that sender or an explicit `ADMIN_EMAIL`, staying empty when
   neither exists.
4. Replace scripted keystroke sequences with `--yes`/`--non-interactive` on `plan`, `apply`,
   `update`, and `remove`; unattended removal continues to use `--force`.
5. Compare and adopt the current `frontend/src/components/forms/FormRenderer.tsx` so an untouched
   optional field submits its empty string while required blanks and invalid non-empty values still
   fail, then rebuild the frontend with `pnpm build`.
6. Compare and adopt the current `frontend/src/components/orgs/OrgSwitcher.tsx`,
   `frontend/src/pages/orgs/OrgListPage.tsx`, and `frontend/src/hooks/useModules.ts` to remove the
   ordinary workspace selector and route workspace opening through the orgs module's
   `/orgs/<slug>/select/` document path; update the embedded orgs module so the route exists.
7. Update the embedded orgs module and adopt the current `frontend/src/hooks/useApi.ts`,
   `frontend/src/hooks/useOrgs.ts`, `frontend/src/pages/orgs/OrgListPage.tsx`, and
   `frontend/src/components/orgs/OrgSwitcher.tsx` together: the API returns one bare page and the
   hook follows pages until the empty page. Replace user-owned imports of the removed
   `OrgListResponse` type with `OrgSummary[]`, then rebuild the frontend with `pnpm build`.
