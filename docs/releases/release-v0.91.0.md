# Release v0.91.0 — Next maintenance release

**Date:** Not yet scheduled · **Status:** Prepared, not published.

## Summary

The optional client extensions example uses a stable signal receiver identity, so
repeated registration handles a user creation once. Existing projects that copied
the example must update their own receiver registration; package upgrades do not
rewrite project-owned code.

## Highlights

- The example registers its user-save receiver with a stable dispatch UID.

## Breaking changes

The unused alternative app configuration in `backend_extensions.py` is removed.

## Upgrade steps

If you copied the example, update your project-owned registration to use a stable,
distinct `dispatch_uid` per logical receiver. If your configuration points to the
removed alternative, use `client_extensions.apps.ClientExtensionsConfig` instead.
See the [client extensions example](../../examples/client_extensions/README.md).
