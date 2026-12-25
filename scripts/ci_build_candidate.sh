#!/usr/bin/env bash
# Build one release candidate: every roster package into <root>/dist, then the
# core-wheel manifest check and <root>/release-candidate.json.
#
# Shared by the hosted `build` job in .github/workflows/verify.yml and
# `make ci-github`.  prepare_publish.py rewrites each package's pyproject.toml
# for the build and restores it afterwards, so a local caller passes a scratch
# copy of the tree as --root, never the working checkout.  --python names the
# interpreter that runs the repository tooling; it must import `packaging`,
# `markdown-it-py`, `mdit-py-plugins` and render Markdown with
# `readme-renderer[md]` (every caller probes or provisions that set).  The
# hosted job passes its setup-python interpreter, `make ci-github` the
# project environment's.
#
# Usage: scripts/ci_build_candidate.sh --root <tree> --python <executable>
set -euo pipefail

ROOT=""
PY=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --root)
            ROOT="${2:?--root needs a path}"
            shift 2
            ;;
        --python)
            PY="${2:?--python needs an executable}"
            shift 2
            ;;
        *)
            echo "Unknown argument: $1" >&2
            exit 2
            ;;
    esac
done
if [[ -z "$ROOT" || -z "$PY" ]]; then
    echo "Usage: $0 --root <tree> --python <executable>" >&2
    exit 2
fi
ROOT="$(cd "$ROOT" && pwd)"

VERSION="$(tr -d '\r' < "$ROOT/VERSION")"
BUILD_DIR="$ROOT/dist"
read -r -a PACKAGES <<< "$("$PY" "$ROOT/scripts/workspace_packages.py" --format=shell)"
if [[ ${#PACKAGES[@]} -eq 0 ]]; then
    echo "Release roster export is empty"
    exit 1
fi

rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"

restore_sources() {
    "$PY" "$ROOT/scripts/prepare_publish.py" restore --all --repo-root "$ROOT" \
        >/dev/null 2>&1 || true
}
trap restore_sources EXIT

# Canonical metadata preparation: the roster-derived dependency and
# README rewrites live in one owner, shared with the manual publisher.
"$PY" "$ROOT/scripts/prepare_publish.py" prepare --all \
    --repo-root "$ROOT" --version "$VERSION"

for pkg in "${PACKAGES[@]}"; do
    pkg_dir="$ROOT/$pkg"

    echo "Building $pkg..."

    if [[ ! -f "$pkg_dir/pyproject.toml" ]]; then
        echo "pyproject.toml not found for $pkg"
        exit 1
    fi

    rm -rf "$pkg_dir/dist"
    if [[ "$pkg" == "quickscale_core" ]]; then
        # The one shared core-build step materializes the bundled module
        # manifests before the wheel build.
        bash "$ROOT/scripts/build_core_wheel.sh" --root "$ROOT" --package-dir "$pkg_dir"
    else
        (cd "$pkg_dir" && poetry build)  # non-core wheel build
    fi

    cp "$pkg_dir"/dist/* "$BUILD_DIR"/
done

restore_sources
trap - EXIT
ls -la "$BUILD_DIR"

"$PY" "$ROOT/scripts/check_core_wheel_manifests.py" "$ROOT"
"$PY" "$ROOT/scripts/release_candidate.py" write --repo-root "$ROOT"
