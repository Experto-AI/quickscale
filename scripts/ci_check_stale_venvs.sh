#!/usr/bin/env bash
# Fail when a sub-package carries its own .venv.
#
# Sub-packages use the root monorepo environment; a package-local .venv lets
# dependency versions drift between packages.  Shared by the hosted `test` job
# in .github/workflows/verify.yml and `make ci-github`.
set -euo pipefail

ROOT="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
cd "$ROOT"

STALE_VENVS=$(find quickscale_core quickscale_cli quickscale quickscale_modules -maxdepth 2 -type d -name ".venv" 2>/dev/null || true)
if [ -n "$STALE_VENVS" ]; then
    echo "ERROR: Found stale .venv directories in sub-packages:"
    echo "$STALE_VENVS"
    echo ""
    echo "Sub-packages must use the root monorepo venv to prevent version drift."
    echo "Delete these directories and use 'poetry install' from root instead."
    exit 1
fi
echo "✓ No stale .venv directories found"
