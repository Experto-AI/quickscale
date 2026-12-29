# Release v0.91.0 — Verified Updates and Canonical Origin

**Date:** 2026-12-29 · **Status:** Released

## Summary

QuickScale verifies embedded module updates against the delivered files, changes
how generated projects build frontend assets, and tightens configuration checks.
Sites can name one canonical public origin, and backup capture and restore report
only what they can prove. Existing projects may need changes in their own build
files and settings.

## Highlights

- The CLI checks installed module contents before recording sealed delivery.
- The optional `QS_SITE_BASE_URL` setting gives public pages one canonical origin and redirects only its exact `www` counterpart.
- Backup capture distinguishes a preserved database dump from a full snapshot, and routed restores prove the backup file before replacing the database.
- Blog posts and listings publish only with a routable slug.
- Production images copy the complete frontend output, including nested public assets.
- The generated React theme resolves Vite 8.3.7 and Rolldown 1.2.19 instead of the advisory-affected Vite 8.3.4 and Rolldown 1.2.13, and the `vite` floor in `frontend/package.json` is `^8.3.7`.
- The client extensions example registers its user-save receiver with a stable dispatch UID.

## Breaking changes

- The unused alternative app configuration in `backend_extensions.py` is removed.
- Direct upgrades start at 0.90.0: `quickscale update` with installed modules and
  `quickscale deploy railway` refuse a project recorded below that version.
- Enabled analytics requires `posthog_host` in `quickscale.yml`; there is no fallback host.

## Upgrade steps

1. Upgrade the QuickScale packages using the [migration procedure](../technical/project_migration_procedure.md).
   Review the [maintenance changelog](../../CHANGELOG.md) for applicable adoption steps.
2. In `quickscale.yml`, use booleans for module enabled flags and set `posthog_host`
   if analytics is enabled. Review local module edits before updating.
3. Before preflight, mark both frontend install blocks in the Dockerfile and Compose
   file and replace per-folder Dockerfile copies with the marked whole-output copy.
   Commit project-owned edits so the working tree is clean.
4. Before preflight, adopt the canonical site origin in the project settings: assign
   `QS_SITE_BASE_URL` through `site_base_url(config)` immediately after `ALLOWED_HOSTS`
   and place `CanonicalHostMiddleware` immediately after `SecurityMiddleware` in
   `MIDDLEWARE`. Leaving the value empty changes no URL; keep both the configured
   origin hostname and its redirecting counterpart (the `www` host when the origin
   is bare, the bare host when it is `www`) in `ALLOWED_HOSTS`, and build the home
   page canonical through `absolute_public_url` in the project views.
5. In existing projects, adopt the Vite security floor in the same clean-tree
   pre-run commit: set `vite` to `^8.3.7` in `frontend/package.json` and run
   `pnpm update vite@8.3.7` in `frontend/` so `frontend/pnpm-lock.yaml`
   resolves Vite 8.3.7 with Rolldown 1.2.19. Confirm
   `pnpm install --frozen-lockfile` passes and `pnpm audit` reports no
   critical advisory, and restart the frontend dev server after recording so
   no running process keeps serving the affected Vite.
6. Run `quickscale update` for existing embedded modules. Review the adoption
   records, rebuild the frontend and production image, and verify nested assets.
   For analytics, adopt the settings and browser changes listed in the changelog,
   then run `quickscale apply` before deploying.

If you copied the example, update your project-owned registration to use a stable,
distinct `dispatch_uid` per logical receiver. If your configuration points to the
removed alternative, use `client_extensions.apps.ClientExtensionsConfig` instead.
See the [client extensions example](../../examples/client_extensions/README.md).
