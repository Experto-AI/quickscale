#!/usr/bin/env bash
# Generate a project from local wheels and build its Docker image.
#
# Shared by the hosted `docker-build-test` job in .github/workflows/verify.yml
# and `make ci-github`.
#
# The release under test is unpublished until the tag's publish run, so the
# generated project resolves its quickscale-core and quickscale-ui lockstep
# pins from a local wheelhouse.  The package list and build order come from
# the one workspace roster in scripts/gate_registry.json.  Building rewrites
# each package's pyproject.toml (restored afterwards), so a local caller passes
# a scratch copy of the tree as --build-root; --root is the checkout whose
# Poetry environment runs `quickscale`; --python names the interpreter that
# runs the roster export.
#
# Usage: scripts/ci_docker_build_test.sh --root <checkout> --python <executable>
#            [--build-root <tree>] [--work-dir <dir>] [--image <name:tag>]
set -euo pipefail

ROOT=""
PY=""
BUILD_ROOT=""
WORK_DIR="/tmp"
IMAGE="test_docker_project:test"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --root) ROOT="${2:?--root needs a path}"; shift 2 ;;
        --python) PY="${2:?--python needs an executable}"; shift 2 ;;
        --build-root) BUILD_ROOT="${2:?--build-root needs a path}"; shift 2 ;;
        --work-dir) WORK_DIR="${2:?--work-dir needs a path}"; shift 2 ;;
        --image) IMAGE="${2:?--image needs a name:tag}"; shift 2 ;;
        *) echo "Unknown argument: $1" >&2; exit 2 ;;
    esac
done
if [[ -z "$ROOT" || -z "$PY" ]]; then
    echo "Usage: $0 --root <checkout> --python <executable> [--build-root <tree>] [--work-dir <dir>] [--image <name:tag>]" >&2
    exit 2
fi
ROOT="$(cd "$ROOT" && pwd)"
BUILD_ROOT="$(cd "${BUILD_ROOT:-$ROOT}" && pwd)"
mkdir -p "$WORK_DIR"
WORK_DIR="$(cd "$WORK_DIR" && pwd)"
WHEELHOUSE="$WORK_DIR/qs_wheelhouse"
PROJECT="$WORK_DIR/test_docker_project"
WORKFLOW="$PROJECT/.github/workflows/ci.yml"

echo "▶ Build local QuickScale wheels"
mkdir -p "$WHEELHOUSE"
VERSION="$(tr -d '\r' < "$BUILD_ROOT/VERSION")"
read -r -a PACKAGES <<< "$("$PY" "$BUILD_ROOT/scripts/workspace_packages.py" --format=shell)"
if [[ ${#PACKAGES[@]} -eq 0 ]]; then
    echo "Release roster export is empty"
    exit 1
fi
for pkg in "${PACKAGES[@]}"; do
    pkg_dir="$BUILD_ROOT/$pkg"
    pyproject="$pkg_dir/pyproject.toml"
    backup="$pyproject.backup"
    readme_copied=0
    cp "$pyproject" "$backup"
    if [[ -f "$BUILD_ROOT/README.md" && ! -f "$pkg_dir/README.md" ]]; then
        cp "$BUILD_ROOT/README.md" "$pkg_dir/README.md"
        readme_copied=1
    fi
    sed -i 's|readme = "\.\./README\.md"|readme = "README.md"|' "$pyproject"
    sed -Ei "s|^([A-Za-z0-9_.-]+) = \{path = \"\.\./[A-Za-z0-9_.-]+\"(, develop = true)?\}|\\1 = \"^${VERSION}\"|" "$pyproject"
    rm -rf "$pkg_dir/dist"
    if [[ "$pkg" == "quickscale_core" ]]; then
        "$BUILD_ROOT/scripts/build_core_wheel.sh" --root "$BUILD_ROOT" --package-dir "$pkg_dir"
    else
        (cd "$pkg_dir" && poetry build)  # non-core wheel build
    fi
    cp "$pkg_dir"/dist/*.whl "$WHEELHOUSE/"
    mv "$backup" "$pyproject"
    if [[ "$readme_copied" -eq 1 ]]; then
        rm -f "$pkg_dir/README.md"
    fi
done

echo "▶ Generate test project"
(
    cd "$WORK_DIR"
    poetry -P "$ROOT" run quickscale plan test_docker_project --yes
    cd "$PROJECT"
    QS_LOCAL_WHEELHOUSE="$WHEELHOUSE" poetry -P "$ROOT" run quickscale apply quickscale.yml --no-docker --yes
)

echo "▶ Verify Dockerfile exists"
test -f "$PROJECT/Dockerfile"
test -f "$PROJECT/docker-compose.yml"

echo "▶ Verify generated CI workflow contract"
# Action refs are asserted as parsed `uses:` pin shapes in
# quickscale_core/tests/test_generator/test_generated_project_release_artifacts.py;
# grepping a mutable tag here only goes stale when the pin is refreshed.
grep -qF "runs-on: ubuntu-24.04" "$WORKFLOW"
grep -qF "apt.postgresql.org" "$WORKFLOW"
grep -qF "apt.postgresql.org.asc" "$WORKFLOW"
grep -qF "postgresql-client-18" "$WORKFLOW"
grep -qF 'echo "/usr/lib/postgresql/18/bin" >> "$GITHUB_PATH"' "$WORKFLOW"
grep -qF 'test -x /usr/lib/postgresql/18/bin/pg_dump' "$WORKFLOW"
grep -qF 'test -x /usr/lib/postgresql/18/bin/pg_restore' "$WORKFLOW"
grep -qF 'test "$(command -v pg_dump)" = "/usr/lib/postgresql/18/bin/pg_dump"' "$WORKFLOW"
grep -qF 'test "$(command -v pg_restore)" = "/usr/lib/postgresql/18/bin/pg_restore"' "$WORKFLOW"
grep -qF '/usr/lib/postgresql/18/bin/pg_dump --version | grep -F "(PostgreSQL) 18"' "$WORKFLOW"
grep -qF '/usr/lib/postgresql/18/bin/pg_restore --version | grep -F "(PostgreSQL) 18"' "$WORKFLOW"
# `! grep` does not trip errexit mid-script, so the refusal is explicit.
if grep -qF "gpg --dearmor" "$WORKFLOW"; then
    echo "ERROR: generated CI workflow still uses gpg --dearmor" >&2
    exit 1
fi

echo "▶ Validate docker compose configuration"
(cd "$PROJECT" && docker compose config >/dev/null)

echo "▶ Build Docker image (no push)"
(cd "$PROJECT" && docker build -t "$IMAGE" .)

echo "▶ Verify image was created"
docker image inspect "$IMAGE" >/dev/null

echo "▶ Verify generated image includes PostgreSQL 18 client tooling"
docker run --rm "$IMAGE" pg_dump --version | grep "PostgreSQL) 18"
docker run --rm "$IMAGE" pg_restore --version | grep "PostgreSQL) 18"
