# Release v0.91.0 — Next maintenance release

**Date:** Not yet scheduled · **Status:** Prepared, not published.

## Summary

QuickScale verifies embedded module updates against the delivered files, changes
how generated projects build frontend assets, and tightens configuration checks.
Existing projects may need changes in their own build files and settings.

## Highlights

- The CLI checks installed module contents before recording sealed delivery.
- Production images copy the complete frontend output, including nested public assets.
- The client extensions example registers its user-save receiver with a stable dispatch UID.

## Breaking changes

The unused alternative app configuration in `backend_extensions.py` is removed.

## Upgrade steps

1. Upgrade the QuickScale packages using the [migration procedure](../technical/project_migration_procedure.md).
   Review the [maintenance changelog](../../CHANGELOG.md) for steps that apply to your project.
2. Run `quickscale update` for embedded modules. Review local edits and outstanding
   adoption steps before recording credit. Use boolean values for module enabled flags.
   When analytics is enabled, set `posthog_host` in `quickscale.yml`.
3. Review project-owned Dockerfile and Compose frontend steps. Add the required
   marker pairs around the frontend installs and the Dockerfile whole-output copy
   before preflight. Record the three adoption steps, rebuild and verify nested assets.

If you copied the example, update your project-owned registration to use a stable,
distinct `dispatch_uid` per logical receiver. If your configuration points to the
removed alternative, use `client_extensions.apps.ClientExtensionsConfig` instead.
See the [client extensions example](../../examples/client_extensions/README.md).
