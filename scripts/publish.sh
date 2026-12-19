#!/usr/bin/env bash
set -euo pipefail

# QuickScale Publishing Script for PyPI
# Usage:
#   scripts/publish.sh test       # Build/verify one candidate, smoke it, publish to TestPyPI
#   scripts/publish.sh prod       # Build/verify one candidate, smoke it, publish to PyPI
#   scripts/publish.sh full       # Build/verify one candidate, smoke it, TestPyPI, confirm, PyPI
#   scripts/publish.sh build      # Build one candidate (no publish)
#   scripts/publish.sh <command> --manifest /abs/candidate.json --dist-dir /abs/dist
#                                 # Publish an explicitly supplied verified candidate
#
# Manual publication consumes one release candidate.  Without --manifest the
# script always builds a fresh bundle in <repo>/dist and writes
# <repo>/release-candidate.json; it never reuses per-package dist/ directories.
# With --manifest/--dist-dir it verifies the supplied candidate and leaves it
# unchanged.  Either way it smokes those exact files and stages one wheel and
# one sdist per release distribution for upload, so a stale or mutated artifact
# fails closed.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION_FILE="$ROOT/VERSION"
VERSION_TOOL="$ROOT/scripts/version_tool.sh"
if [[ -f "$ROOT/scripts/_python_requirement.sh" ]]; then
    # shellcheck source=./_python_requirement.sh
    source "$ROOT/scripts/_python_requirement.sh"
fi

# Package directories in publish order.  The workspace roster
# (`scripts/gate_registry.json` entries with a `release_order`) owns membership
# and order; `load_release_roster` fills both arrays from
# `scripts/workspace_packages.py` for the repository in `$ROOT`.
#
# NOTE: `quickscale_devtools` is not in the roster's release set (its
# `release_order` is null). It is a maintainer-only package consumed from the
# monorepo via the root `pyproject.toml` path dependency; it is not part of the
# coordinated public release. If a maintainer ever needs to distribute it
# separately (one-off share, isolated backport), publish it directly from
# `quickscale_devtools/` — see `quickscale_devtools/README.md` and the
# "Publishing Contract" section for the out-of-band procedure. Do NOT give it a
# `release_order` without reviewing its sibling path dependencies and updating
# the documentation in `quickscale_devtools/pyproject.toml` /
# `quickscale_devtools/README.md` in the same change; publish preparation
# rewrites any dependency on a release-roster sibling from the roster.
PACKAGES=()
DISTRIBUTIONS=()
ROSTER_LOADED=0

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Load the coordinated-release roster from the repository at $ROOT.  The same
# export feeds every publish station, so a roster edit changes what this script
# builds, verifies and prints with no other edit.
load_release_roster() {
    local exporter="$ROOT/scripts/workspace_packages.py"
    local release_list=""
    local distribution_list=""
    if [[ ! -f "$exporter" ]]; then
        log_error "Workspace roster export not found at $exporter"
        exit 1
    fi
    if ! release_list="$(run_repo_python "$exporter" --format=shell)"; then
        log_error "Workspace roster package export failed"
        exit 1
    fi
    if ! distribution_list="$(run_repo_python "$exporter" --format=shell --field=distribution)"; then
        log_error "Workspace roster distribution export failed"
        exit 1
    fi

    read -r -a PACKAGES <<< "$release_list"
    read -r -a DISTRIBUTIONS <<< "$distribution_list"
    if [[ ${#PACKAGES[@]} -eq 0 ]] || [[ ${#PACKAGES[@]} -ne ${#DISTRIBUTIONS[@]} ]]; then
        log_error "Workspace roster export is empty or inconsistent"
        exit 1
    fi
}

ensure_release_roster() {
    if [[ "$ROSTER_LOADED" == "1" ]]; then
        return 0
    fi
    load_release_roster
    ROSTER_LOADED=1
}

# Packages whose pyproject.toml may have been prepared, and the version used
# for that preparation. Shell cleanup uses both so a failed or interrupted
# build/upload returns the original path dependencies instead of leaving the
# prepared form behind.
PREPARED_PACKAGES=""
PUBLICATION_VERSION=""

# One verified release candidate: a flat directory holding one wheel and one
# sdist per release distribution plus its manifest and checksum companion.
# The smoke and both index uploads use one private snapshot so a concurrent
# build cannot replace the candidate between phases.
CANDIDATE_DIST_DIR=""
CANDIDATE_MANIFEST=""
CANDIDATE_SUPPLIED=0
CANDIDATE_SNAPSHOT_DIR=""
SMOKE_PYTHON_VENV=""

mark_prepared() {
    local pkg_name="$1"
    case " $PREPARED_PACKAGES " in
        *" $pkg_name "*) ;;
        *) PREPARED_PACKAGES="${PREPARED_PACKAGES:+$PREPARED_PACKAGES }$pkg_name" ;;
    esac
}

mark_restored() {
    local pkg_name="$1"
    local remaining=""
    local existing
    for existing in $PREPARED_PACKAGES; do
        if [[ "$existing" != "$pkg_name" ]]; then
            remaining="${remaining:+$remaining }$existing"
        fi
    done
    PREPARED_PACKAGES="$remaining"
}

cleanup_publication_state() {
    local status=$?
    trap - EXIT INT TERM HUP
    if [[ -n "$PREPARED_PACKAGES" ]]; then
        log_warning "Restoring pyproject.toml files left prepared by the failed or interrupted run..."
        local pkg_name
        for pkg_name in $PREPARED_PACKAGES; do
            restore_pyproject "$ROOT/$pkg_name" "$PUBLICATION_VERSION" || true
        done
        PREPARED_PACKAGES=""
    fi
    if [[ -n "$CANDIDATE_SNAPSHOT_DIR" && -d "$CANDIDATE_SNAPSHOT_DIR" ]]; then
        rm -rf "$CANDIDATE_SNAPSHOT_DIR" || true
    fi
    if [[ -n "$SMOKE_PYTHON_VENV" && -d "$SMOKE_PYTHON_VENV" ]]; then
        rm -rf "$SMOKE_PYTHON_VENV" || true
    fi
    exit "$status"
}

trap cleanup_publication_state EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

read_version() {
    if [[ -f "$VERSION_FILE" ]]; then
        cat "$VERSION_FILE" | tr -d '\r' | sed -e 's/^\s*//' -e 's/\s*$//'
    else
        log_error "VERSION file not found at $VERSION_FILE"
        exit 1
    fi
}

check_prerequisites() {
    log_info "Checking prerequisites..."

    # Check poetry
    if ! command -v poetry &> /dev/null; then
        log_error "Poetry is not installed. Please install it first."
        exit 1
    fi
    log_success "Poetry found: $(poetry --version)"

    # Check if version_tool.sh exists
    if [[ ! -f "$VERSION_TOOL" ]]; then
        log_error "version_tool.sh not found at $VERSION_TOOL"
        exit 1
    fi

    # Check git status
    if [[ -n $(git status --porcelain) ]]; then
        log_warning "Working directory has uncommitted changes"
        read -p "Continue anyway? (y/N): " -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Yy]$ ]]; then
            log_error "Aborted by user"
            exit 1
        fi
    else
        log_success "Git working tree is clean"
    fi
}

check_pypi_config() {
    local target="$1"  # "testpypi" or "pypi"

    log_info "Checking PyPI configuration for $target..."

    # Check if auth.toml exists
    local auth_file="${HOME}/.config/pypoetry/auth.toml"

    if [[ "$target" == "testpypi" ]]; then
        # Check if testpypi repository is configured
        local repo_url
        repo_url=$(poetry config repositories.testpypi 2>/dev/null || echo "")
        if [[ -z "$repo_url" ]]; then
            log_error "TestPyPI repository not configured."
            echo ""
            echo "Please run:"
            echo "  poetry config repositories.testpypi https://test.pypi.org/legacy/"
            echo "  poetry config pypi-token.testpypi <your-testpypi-token>"
            echo ""
            echo "Get your TestPyPI token at: https://test.pypi.org/manage/account/token/"
            exit 1
        fi

        # Check if testpypi token exists in auth.toml
        if [[ ! -f "$auth_file" ]] || ! grep -q "testpypi" "$auth_file" 2>/dev/null; then
            log_error "TestPyPI token not configured."
            echo ""
            echo "Please run:"
            echo "  poetry config pypi-token.testpypi <your-testpypi-token>"
            echo ""
            echo "Get your TestPyPI token at: https://test.pypi.org/manage/account/token/"
            exit 1
        fi

        log_success "TestPyPI is configured"
    else
        # Check if pypi token exists in auth.toml
        if [[ ! -f "$auth_file" ]] || ! grep -q 'pypi = ' "$auth_file" 2>/dev/null; then
            log_error "PyPI token not configured."
            echo ""
            echo "Please run:"
            echo "  poetry config pypi-token.pypi <your-pypi-token>"
            echo ""
            echo "Get your PyPI token at: https://pypi.org/manage/account/token/"
            echo ""
            echo "Example: poetry config pypi-token.pypi pypi-AgEIcH..."
            exit 1
        fi

        log_success "PyPI is configured"
    fi
}

check_version_consistency() {
    log_info "Checking version consistency..."
    if "$VERSION_TOOL" check; then
        log_success "All versions are consistent"
    else
        log_error "Version mismatch detected. Run 'scripts/version_tool.sh update' to fix."
        exit 1
    fi
}

ROOT_TEST_PYTHON=""

root_test_python() {
    # Capture the interpreter Poetry selects at the repository root, before
    # run_tests enters any member directory. Poetry resolves its project
    # from the working directory, so a member-local `poetry run pytest`
    # would use that member's environment (or none) instead of the root
    # test environment. This deliberately ignores the caller's PYTHON and
    # the smoke/build interpreter selection: PYTHON chooses the candidate
    # smoke interpreter, which need not carry pytest. Fail closed when the
    # root environment does not resolve instead of falling back to an
    # ambient interpreter.
    local env_path=""
    # Poetry honors an unrelated active virtualenv or Conda environment
    # over the project environment, so probe with those activations unset:
    # Poetry then selects the environment owned by the project at $ROOT
    # (re-selecting the root env itself when the activated env is the root
    # env).
    env_path="$(cd "$ROOT" && unset VIRTUAL_ENV CONDA_PREFIX CONDA_DEFAULT_ENV && poetry env info --path 2>/dev/null)"
    # Poetry can report a relative environment path (for example ".venv"
    # under VIRTUAL_ENV=.venv); anchor it at $ROOT while still here, because
    # the captured interpreter must keep resolving inside member directories.
    if [[ -n "$env_path" && "$env_path" != /* ]]; then
        env_path="$ROOT/${env_path#./}"
    fi
    if [[ -z "$env_path" || ! -x "$env_path/bin/python" ]]; then
        printf '[ERROR] Cannot resolve the root Poetry interpreter for member tests. Run publish.sh from the repository root Poetry environment (poetry env info --path must name an installed environment), then retry.\n' >&2
        return 1
    fi
    ROOT_TEST_PYTHON="$env_path/bin/python"
}

run_tests() {
    ensure_release_roster
    log_info "Running tests for all release packages..."

    local exporter="$ROOT/scripts/workspace_packages.py"
    local failed=0
    local repo_pythonpath="$ROOT/quickscale/src:$ROOT/quickscale_core/src:$ROOT/quickscale_cli/src"
    local tests_list=""
    local tests_root=""
    local package=""

    if ! tests_list="$(run_repo_python "$exporter" --format=shell --field=tests)"; then
        log_error "Workspace roster test export failed"
        exit 1
    fi

    if [[ -n "$tests_list" ]] && ! root_test_python; then
        exit 1
    fi

    for tests_root in $tests_list; do
        package="${tests_root%%/*}"
        log_info "Testing $package..."
        if [[ "$package" == "quickscale_core" ]]; then
            if (cd "$ROOT/$package" && PYTHONPATH="$repo_pythonpath${PYTHONPATH:+:$PYTHONPATH}" "$ROOT_TEST_PYTHON" -m pytest); then
                log_success "$package tests passed"
            else
                log_error "$package tests failed"
                failed=1
            fi
        elif [[ "$package" == "quickscale_ui" ]]; then
            if (cd "$ROOT" && "$ROOT_TEST_PYTHON" -m pytest "$tests_root" -q); then
                log_success "$package tests passed"
            else
                log_error "$package tests failed"
                failed=1
            fi
        else
            if (cd "$ROOT/$package" && "$ROOT_TEST_PYTHON" -m pytest); then
                log_success "$package tests passed"
            else
                log_error "$package tests failed"
                failed=1
            fi
        fi
    done

    cd "$ROOT"

    if [[ $failed -eq 1 ]]; then
        log_error "Some tests failed. Please fix them before publishing."
        exit 1
    fi

    log_success "All tests passed"
}

run_prepare_helper() {
    # Run ``scripts/prepare_publish.py`` against the repository root using
    # the active Poetry environment so the helper sees the same Python
    # version and stdlib that the rest of the build/publish flow uses.
    local subcommand="$1"
    shift
    if ! (cd "$ROOT" && poetry run python "$ROOT/scripts/prepare_publish.py" \
            "$subcommand" --repo-root "$ROOT" "$@"); then
        log_error "prepare_publish.py $subcommand failed"
        return 1
    fi
}

repo_python_executable() {
    # Prefer the configured project interpreter for repository helpers.  A
    # clean setup may not expose python3 on PATH even though Poetry has a
    # usable environment.
    if [[ -n "${PYTHON:-}" ]]; then
        printf '%s\n' "$PYTHON"
        return 0
    fi
    local env_path=""
    if env_path="$(poetry env info --path 2>/dev/null)" \
        && [[ -n "$env_path" && -x "$env_path/bin/python" ]]; then
        printf '%s\n' "$env_path/bin/python"
        return 0
    fi
    command -v python3 || true
}

run_repo_python() {
    # Run a repository Python helper through Poetry's project environment.
    # This keeps the early publish path independent of a python3 executable on
    # PATH, which a clean setup may not provide.
    (cd "$ROOT" && poetry run python "$@")
}

run_release_candidate() {
    # Run the shared candidate manifest reader in the repository environment.
    local subcommand="$1"
    if ! (cd "$ROOT" && poetry run python "$ROOT/scripts/release_candidate.py" "$@"); then
        log_error "release_candidate.py $subcommand failed"
        return 1
    fi
}

restore_pyproject() {
    # The Python helper is now the single source of truth for the
    # ``.backup`` shadow file. This shim delegates the restore so any
    # older caller (e.g. the build_package failure path) still cleans up
    # the temporary README copy and removes the shadow backup. A version
    # selects the safe mode: the helper restores only a file that is still
    # the backed-up original or its prepared form, so cleanup cannot
    # clobber an unexpected local edit.
    local pkg_dir="$1"
    local version="${2:-}"
    local pkg_name
    pkg_name="$(basename "$pkg_dir")"
    local helper_args=(restore --package "$pkg_name")
    if [[ -n "$version" ]]; then
        helper_args+=(--if-safe --version "$version")
    fi
    local status=0
    if ! run_prepare_helper "${helper_args[@]}" >/dev/null 2>&1; then
        log_warning "Could not restore $pkg_name/pyproject.toml; its recovery backup is preserved"
        status=1
    fi
    remove_readme "$pkg_dir"
    return "$status"
}

clean_dist() {
    local pkg_dir="$1"
    local dist_dir="$pkg_dir/dist"

    if [[ -d "$dist_dir" ]]; then
        log_info "Cleaning $dist_dir..."
        rm -rf "$dist_dir"/*
        log_success "Cleaned $dist_dir"
    else
        mkdir -p "$dist_dir"
        log_info "Created $dist_dir"
    fi
}

prepare_for_publish() {
    ensure_release_roster
    local version
    version=$(read_version)
    PUBLICATION_VERSION="$version"

    log_info "Preparing pyproject.toml files for publishing..."

    for pkg in "${PACKAGES[@]}"; do
        local pkg_dir="$ROOT/$pkg"
        copy_readme "$pkg_dir"
        # Register the package before the helper runs so an interruption
        # after it writes the prepared file but before it returns is still
        # recovered by the exit trap.
        mark_prepared "$pkg"
        # The Python helper backs up, rewrites the readme path, and
        # replaces the path-based inter-package dependencies in one
        # validated pass. It only writes the file when the rewritten
        # TOML re-parses cleanly, so a broken rewrite can never reach
        # disk.
        run_prepare_helper prepare --package "$pkg" --version "$version"
    done

    log_success "All pyproject.toml files prepared for publishing"
}

restore_all_pyprojects() {
    ensure_release_roster
    log_info "Restoring original pyproject.toml files..."

    local failed=0
    for pkg in "${PACKAGES[@]}"; do
        local pkg_dir="$ROOT/$pkg"
        if restore_pyproject "$pkg_dir" "$PUBLICATION_VERSION"; then
            mark_restored "$pkg"
        else
            failed=1
        fi
    done

    PREPARED_PACKAGES=""
    if [[ $failed -ne 0 ]]; then
        log_warning "Some pyproject.toml files were not restored; their recovery backups are preserved"
        return 1
    fi

    log_success "All pyproject.toml files restored"
}

copy_readme() {
    local pkg_dir="$1"
    local readme_src="$ROOT/README.md"
    local readme_dst="$pkg_dir/README.md"

    if [[ -f "$readme_src" ]] && [[ ! -f "$readme_dst" ]]; then
        cp "$readme_src" "$readme_dst"
        log_info "Copied README.md to $pkg_dir"
    fi
}

remove_readme() {
    local pkg_dir="$1"
    local readme="$pkg_dir/README.md"
    local readme_src="$ROOT/README.md"

    if [[ ! -f "$readme" ]]; then
        return 0
    fi

    # Only delete the package README when it is a temporary copy of the
    # root README (byte-identical content).  Real package-owned READMEs
    # have different content and must be preserved.
    if [[ -f "$readme_src" ]]; then
        if ! cmp -s "$readme" "$readme_src"; then
            log_info "Preserving real package README.md in $pkg_dir"
            return 0
        fi
    fi

    rm "$readme"
    log_info "Removed temporary README.md from $pkg_dir"
}

build_package() {
    local pkg_name="$1"
    local version="$2"
    local pkg_dir="$ROOT/$pkg_name"
    PUBLICATION_VERSION="$version"

    log_info "Building $pkg_name..."

    # Copy README.md for Poetry build
    copy_readme "$pkg_dir"

    # Register the package before the helper runs so an interruption after
    # it writes the prepared file but before it returns is still recovered
    # by the exit trap.
    mark_prepared "$pkg_name"

    # Backup, fix readme path, and replace path dependencies via the
    # Python helper. The helper is the single source of truth for the
    # rewrite and validates the result before writing it to disk.
    run_prepare_helper prepare --package "$pkg_name" --version "$version"

    # Clean dist directory
    clean_dist "$pkg_dir"

    # The shared core-build step: quickscale_core builds through the one shared core-build
    # step, which materializes the bundled module manifests (build artifacts
    # derived from quickscale_modules/) before the wheel build; every other
    # package builds in place.
    local build_status=0
    if [[ "$pkg_name" == "quickscale_core" ]]; then
        local core_python=""
        local -a core_args=(--root "$ROOT" --package-dir "$pkg_dir")
        core_python="$(repo_python_executable)"
        if [[ -n "$core_python" ]]; then
            core_args+=(--python "$core_python")
        fi
        "$ROOT/scripts/build_core_wheel.sh" "${core_args[@]}" || build_status=$?
    else
        cd "$pkg_dir"
        poetry build || build_status=$?  # non-core wheel build
    fi
    if [[ "$build_status" -eq 0 ]]; then
        log_success "Built $pkg_name"
    else
        log_error "Failed to build $pkg_name"
        if restore_pyproject "$pkg_dir" "$version"; then
            mark_restored "$pkg_name"
        fi
        exit 1
    fi

    # Restore original pyproject.toml (and remove the temporary README).
    if restore_pyproject "$pkg_dir" "$version"; then
        mark_restored "$pkg_name"
    else
        log_error "Failed to restore $pkg_name/pyproject.toml after build"
        exit 1
    fi

    cd "$ROOT"
}

publish_package() {
    local pkg_name="$1"
    local repository="$2"  # "testpypi" or "pypi"
    local dist_dir="${3:-}"
    local pkg_dir="$ROOT/$pkg_name"

    log_info "Publishing $pkg_name to $repository..."

    cd "$pkg_dir"

    # Use a temporary file to capture output while showing it in real-time
    local temp_output
    temp_output=$(mktemp)

    local exit_code

    # Temporarily disable exit-on-error to handle expected failures
    set +e
    if [[ "$repository" == "testpypi" ]]; then
        if [[ -n "$dist_dir" ]]; then
            poetry publish --dist-dir "$dist_dir" --repository testpypi --skip-existing \
                2>&1 | tee "$temp_output"
        else
            poetry publish --repository testpypi 2>&1 | tee "$temp_output"
        fi
        exit_code=${PIPESTATUS[0]}
    else
        if [[ -n "$dist_dir" ]]; then
            poetry publish --dist-dir "$dist_dir" --skip-existing 2>&1 | tee "$temp_output"
        else
            poetry publish 2>&1 | tee "$temp_output"
        fi
        exit_code=${PIPESTATUS[0]}
    fi
    set -e

    local output
    output=$(cat "$temp_output")
    rm -f "$temp_output"

    echo ""  # Add newline for better formatting

    # Check if publish succeeded.  Poetry can exit zero after skipping every
    # already-present file, so do not claim an upload in that case.
    if [[ $exit_code -eq 0 ]]; then
        if echo "$output" | grep -Eiq 'skipping|already exists'; then
            log_warning "$pkg_name had already-present files on $repository; Poetry skipped those files"
        else
            log_success "Published $pkg_name to $repository"
        fi
        cd "$ROOT"
        return 0
    fi

    # Check if the error is because the file already exists (version already published)
    if echo "$output" | grep -q "File already exists"; then
        log_warning "$pkg_name version already exists on $repository, skipping..."
        cd "$ROOT"
        return 0
    fi

    # Check if the error is because of invalid dependency format
    if echo "$output" | grep -q "Can't have direct dependency"; then
        log_error "Failed to publish $pkg_name: invalid dependency format"
        cd "$ROOT"
        exit 1
    fi

    # Any other error - fail
    log_error "Failed to publish $pkg_name to $repository"
    cd "$ROOT"
    exit 1
}

build_all_packages() {
    ensure_release_roster
    local version
    version=$(read_version)

    log_info "Building all packages (version $version)..."

    for pkg in "${PACKAGES[@]}"; do
        build_package "$pkg" "$version"
    done

    log_success "All packages built successfully"
}

parse_candidate_options() {
    CANDIDATE_DIST_DIR=""
    CANDIDATE_MANIFEST=""
    CANDIDATE_SUPPLIED=0

    while [[ $# -gt 0 ]]; do
        case "$1" in
            --manifest)
                if [[ $# -lt 2 || -z "$2" ]]; then
                    log_error "--manifest requires a path"
                    exit 2
                fi
                CANDIDATE_MANIFEST="$2"
                shift 2
                ;;
            --dist-dir)
                if [[ $# -lt 2 || -z "$2" ]]; then
                    log_error "--dist-dir requires a path"
                    exit 2
                fi
                CANDIDATE_DIST_DIR="$2"
                shift 2
                ;;
            *)
                log_error "Unknown argument: $1"
                usage
                exit 2
                ;;
        esac
    done

    if [[ -n "$CANDIDATE_MANIFEST" && -z "$CANDIDATE_DIST_DIR" ]] \
        || [[ -z "$CANDIDATE_MANIFEST" && -n "$CANDIDATE_DIST_DIR" ]]; then
        log_error "Pass both --manifest and --dist-dir, or neither."
        exit 2
    fi

    if [[ -n "$CANDIDATE_MANIFEST" ]]; then
        if [[ "$CANDIDATE_MANIFEST" != /* || "$CANDIDATE_DIST_DIR" != /* ]]; then
            log_error "--manifest and --dist-dir must be absolute paths."
            exit 2
        fi
        CANDIDATE_SUPPLIED=1
    fi
}

build_candidate() {
    ensure_release_roster
    local version
    version=$(read_version)
    CANDIDATE_DIST_DIR="$ROOT/dist"
    CANDIDATE_MANIFEST="$ROOT/release-candidate.json"

    log_info "Building one fresh release candidate (version $version)..."
    rm -rf "$CANDIDATE_DIST_DIR"
    rm -f "$CANDIDATE_MANIFEST" "$ROOT/release-candidate.sha256"
    mkdir -p "$CANDIDATE_DIST_DIR"

    # build_package cleans each package dist, prepares and restores its
    # metadata, and builds the wheel and sdist through the shared core step.
    build_all_packages

    local pkg
    for pkg in "${PACKAGES[@]}"; do
        if ! compgen -G "$ROOT/$pkg/dist/*" >/dev/null; then
            log_error "No build artifacts found for $pkg"
            exit 1
        fi
        cp "$ROOT/$pkg"/dist/* "$CANDIDATE_DIST_DIR"/
    done

    if ! run_repo_python -c 'import markdown_it, mdit_py_plugins, readme_renderer.markdown as _m; raise SystemExit(0 if _m.render("# Fixture") else 1)'; then
        log_error "candidate creation needs markdown-it-py, mdit-py-plugins and readme-renderer[md] in the project environment (poetry run)"
        exit 1
    fi
    run_release_candidate write \
        --repo-root "$ROOT" \
        --dist-dir "$CANDIDATE_DIST_DIR" \
        --manifest "$CANDIDATE_MANIFEST"

    log_success "Release candidate ready: $CANDIDATE_MANIFEST"
    log_info "Candidate artifacts: $CANDIDATE_DIST_DIR"
}

verify_candidate_manifest() {
    if ! run_repo_python -c 'import markdown_it, mdit_py_plugins, readme_renderer.markdown as _m; raise SystemExit(0 if _m.render("# Fixture") else 1)'; then
        log_error "candidate verification needs markdown-it-py, mdit-py-plugins and readme-renderer[md] in the project environment (poetry run)"
        exit 1
    fi
    if ! run_release_candidate verify \
            --repo-root "$ROOT" \
            --dist-dir "$CANDIDATE_DIST_DIR" \
            --manifest "$CANDIDATE_MANIFEST"; then
        exit 1
    fi
    if ! run_release_candidate check-sums --manifest "$CANDIDATE_MANIFEST"; then
        exit 1
    fi
}

pin_candidate() {
    # Copy the selected candidate into an invocation-private snapshot.  Smoke
    # and both index uploads then consume the same bytes even if another
    # process rebuilds or replaces the workspace candidate.
    local source_dist="$1"
    local source_manifest="$2"
    local source_sums
    source_sums="$(dirname "$source_manifest")/release-candidate.sha256"

    if [[ ! -d "$source_dist" ]]; then
        log_error "Candidate dist directory not found: $source_dist"
        exit 1
    fi
    if [[ ! -f "$source_manifest" ]]; then
        log_error "Candidate manifest not found: $source_manifest"
        exit 1
    fi
    if [[ ! -f "$source_sums" ]]; then
        log_error "Candidate checksum companion not found: $source_sums"
        exit 1
    fi

    CANDIDATE_SNAPSHOT_DIR="$(mktemp -d "${TMPDIR:-/tmp}/quickscale-candidate-XXXXXX")"
    CANDIDATE_DIST_DIR="$CANDIDATE_SNAPSHOT_DIR/dist"
    CANDIDATE_MANIFEST="$CANDIDATE_SNAPSHOT_DIR/release-candidate.json"
    mkdir -p "$CANDIDATE_DIST_DIR"
    cp -a "$source_dist"/. "$CANDIDATE_DIST_DIR"/
    # The source bundle may be read-only.  The private copy must stay
    # removable without changing the supplied directory.
    chmod -R u+rwX "$CANDIDATE_DIST_DIR"
    cp "$source_manifest" "$CANDIDATE_MANIFEST"
    cp "$source_sums" "$CANDIDATE_SNAPSHOT_DIR/release-candidate.sha256"

    verify_candidate_manifest
    log_info "Pinned candidate snapshot: $CANDIDATE_SNAPSHOT_DIR"
}

resolve_candidate() {
    ensure_release_roster
    if [[ "$CANDIDATE_SUPPLIED" == "1" ]]; then
        log_info "Using supplied release candidate: $CANDIDATE_MANIFEST"
        pin_candidate "$CANDIDATE_DIST_DIR" "$CANDIDATE_MANIFEST"
    else
        run_tests
        build_candidate
        pin_candidate "$CANDIDATE_DIST_DIR" "$CANDIDATE_MANIFEST"
    fi
}

requires_python_spec() {
    if declare -F quickscale_requires_python_spec >/dev/null 2>&1; then
        quickscale_requires_python_spec "$ROOT"
    else
        return 1
    fi
}

interpreter_meets_requires_python() {
    local candidate="$1"
    local spec
    if ! spec="$(requires_python_spec)"; then
        # A sourced test fixture may not carry the project requirement file.
        return 0
    fi
    "$candidate" - "$spec" <<'PY'
import sys

spec = sys.argv[1]
version = sys.version_info[:3]
for part in (item.strip() for item in spec.split(",") if item.strip()):
    if part.startswith(">="):
        bound = tuple(int(value) for value in part[2:].split("."))
        if not version >= bound + (0,) * (3 - len(bound)):
            sys.exit(1)
    elif part.startswith("<"):
        bound = tuple(int(value) for value in part[1:].split("."))
        if not version < bound + (0,) * (3 - len(bound)):
            sys.exit(1)
    else:
        sys.exit(1)
sys.exit(0)
PY
}

interpreter_has_smoke_deps() {
    [[ "$1" != *" "* ]] \
        && "$1" -c 'import packaging, poetry.core, markdown_it, mdit_py_plugins, readme_renderer.markdown as _m; raise SystemExit(0 if _m.render("# Fixture") else 1)' >/dev/null 2>&1 \
        && interpreter_meets_requires_python "$1"
}

poetry_python() {
    # Poetry's launcher shebang names the interpreter of its own environment,
    # which ships poetry-core and packaging even when the project environment
    # does not.
    local launcher shebang candidate
    launcher="$(command -v poetry || true)"
    [[ -n "$launcher" ]] || return 1
    IFS= read -r shebang < "$launcher" || true
    shebang="${shebang#\#\!}"
    candidate="${shebang%% *}"
    if [[ "$candidate" == *python* && -x "$candidate" ]]; then
        printf '%s\n' "$candidate"
        return 0
    fi
    return 1
}

provision_smoke_python() {
    # A clean project environment and Poetry's own environment can both be
    # unsuitable for candidate smoke.  Build a throwaway interpreter with the
    # smoke dependencies instead of asking the operator to mutate either one.
    # Compatible callers are tried first, including the project environment
    # when it lacks the smoke dependencies.
    local base base_path candidate
    local -a bases=("$@")
    local template="${TMPDIR:-/tmp}/quickscale-smoke-python-XXXXXX"
    if [[ "$template" == *" "* ]]; then
        template="/tmp/quickscale-smoke-python-XXXXXX"
    fi
    for base in "${bases[@]}" python3.15 python3.14 python3; do
        if [[ -z "$base" ]]; then
            continue
        fi
        if [[ "$base" == */* ]]; then
            base_path="$base"
        else
            base_path="$(command -v "$base" 2>/dev/null || true)"
        fi
        if [[ -z "$base_path" || ! -x "$base_path" ]]; then
            continue
        fi
        if ! interpreter_meets_requires_python "$base_path"; then
            continue
        fi
        if ! SMOKE_PYTHON_VENV="$(mktemp -d "$template")"; then
            printf '[ERROR] Cannot allocate a temporary smoke interpreter directory.\n' >&2
            SMOKE_PYTHON_VENV=""
            return 1
        fi
        printf '[INFO] Provisioning a temporary smoke interpreter with packaging, poetry-core, markdown-it-py, mdit-py-plugins and readme-renderer[md]...\n' >&2
        if "$base_path" -m venv "$SMOKE_PYTHON_VENV" >&2 \
            && "$SMOKE_PYTHON_VENV/bin/python" -m pip install --disable-pip-version-check \
                --quiet packaging poetry-core markdown-it-py mdit-py-plugins readme-renderer[md] >&2; then
            candidate="$SMOKE_PYTHON_VENV/bin/python"
            if interpreter_has_smoke_deps "$candidate"; then
                return 0
            fi
        fi
        rm -rf "$SMOKE_PYTHON_VENV" || true
        SMOKE_PYTHON_VENV=""
    done
    return 1
}

candidate_python() {
    # Candidate smoke needs one executable that can import packaging,
    # poetry-core, markdown-it-py, mdit-py-plugins and readme-renderer[md]
    # (render-probed) and satisfies the project requires-python range.  The
    # selected path is returned in CANDIDATE_PYTHON so provisioning can keep
    # its temporary environment visible to this shell's cleanup trap.
    CANDIDATE_PYTHON=""
    if [[ -n "${PYTHON:-}" ]]; then
        CANDIDATE_PYTHON="$PYTHON"
        return 0
    fi

    local env_path="" candidate="" project_python="" poetry_candidate="" system_candidate=""
    if env_path="$(poetry env info --path 2>/dev/null)" \
        && [[ -n "$env_path" && -x "$env_path/bin/python" ]]; then
        project_python="$env_path/bin/python"
        if interpreter_has_smoke_deps "$project_python"; then
            CANDIDATE_PYTHON="$project_python"
            return 0
        fi
    fi

    poetry_candidate="$(poetry_python || true)"
    if [[ -n "$poetry_candidate" ]] && interpreter_has_smoke_deps "$poetry_candidate"; then
        CANDIDATE_PYTHON="$poetry_candidate"
        return 0
    fi

    system_candidate="$(command -v python3 || true)"
    if [[ -n "$system_candidate" ]] && interpreter_has_smoke_deps "$system_candidate"; then
        CANDIDATE_PYTHON="$system_candidate"
        return 0
    fi

    if provision_smoke_python "$project_python" "$poetry_candidate" "$system_candidate"; then
        CANDIDATE_PYTHON="$SMOKE_PYTHON_VENV/bin/python"
        return 0
    fi

    printf '[ERROR] Candidate smoke needs an interpreter that renders Markdown with readme-renderer[md] (importing packaging, poetry-core, markdown-it-py and mdit-py-plugins) and satisfies the project requires-python range.\n' >&2
    printf '[ERROR] Set PYTHON=<executable>, or install packaging, poetry-core, markdown-it-py, mdit-py-plugins and readme-renderer[md] for python3, then retry.\n' >&2
    return 1
}

smoke_candidate() {
    local python_bin
    if ! candidate_python; then
        exit 1
    fi
    python_bin="$CANDIDATE_PYTHON"

    log_info "Smoking the exact release candidate artifacts..."
    if ! _QS_CANDIDATE_DIST_DIR="$CANDIDATE_DIST_DIR" \
        _QS_CANDIDATE_MANIFEST="$CANDIDATE_MANIFEST" \
        PYTHON="$python_bin" \
        "$ROOT/scripts/smoke_install.sh"; then
        log_error "Release candidate smoke failed; refusing to publish."
        exit 1
    fi
}

publish_candidate() {
    local repository="$1"
    ensure_release_roster

    # A candidate that changed after its smoke check must not reach an index.
    log_info "Re-verifying the candidate before upload..."
    verify_candidate_manifest

    local staging_root
    staging_root="$(mktemp -d "${TMPDIR:-/tmp}/quickscale-publish-XXXXXX")"
    local status=0

    # The subshell runs with its own errexit.  Do not put it in an `||` list:
    # Bash disables errexit for a compound command in that position, so a
    # failed stage could fall through to an upload.
    set +e
    (
        set -euo pipefail
        local index pkg distribution stage
        for index in "${!PACKAGES[@]}"; do
            pkg="${PACKAGES[$index]}"
            distribution="${DISTRIBUTIONS[$index]}"
            stage="$staging_root/$pkg"
            mkdir -p "$stage"
            run_release_candidate stage \
                --manifest "$CANDIDATE_MANIFEST" \
                --dist-dir "$CANDIDATE_DIST_DIR" \
                --distribution "$distribution" \
                --output "$stage" >/dev/null
            publish_package "$pkg" "$repository" "$stage"
        done
    )
    status=$?
    set -e

    rm -rf "$staging_root"
    if [[ $status -ne 0 ]]; then
        log_error "Publication stopped after a failed upload."
        return "$status"
    fi
}

publish_to_testpypi() {
    log_info "Publishing the verified candidate to TestPyPI..."

    publish_candidate "testpypi"

    # Staging success must prove the indexed bytes are this candidate:
    # Poetry skips already-present files, so a same-name file from an
    # earlier attempt could differ from the smoked candidate. Reuse the
    # hosted manifest verification against TestPyPI before reporting
    # success or, in `full`, prompting for production. Identical retries
    # pass because the verifier reconciles SHA-256 digests every attempt.
    if [[ -z "$CANDIDATE_MANIFEST" ]]; then
        log_error "TestPyPI verification needs the pinned candidate manifest; refusing to claim staging success."
        exit 1
    fi
    log_info "Verifying candidate files on TestPyPI..."
    if ! verify_published_release "https://test.pypi.org/pypi" "TestPyPI"; then
        exit 1
    fi

    log_success "Candidate files are present on TestPyPI with matching SHA-256 digests"

    local version
    version=$(read_version)

    echo ""
    log_info "Verify the packages on TestPyPI:"
    for distribution in "${DISTRIBUTIONS[@]}"; do
        echo "  - https://test.pypi.org/project/$distribution/$version/"
    done
    echo ""
    log_info "You can test installation with:"
    echo "  pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ quickscale==$version"
    echo ""
}

publish_to_pypi() {
    log_warning "You are about to publish to production PyPI. This action cannot be undone."
    read -p "Are you sure you want to continue? (yes/N): " -r
    echo
    if [[ ! $REPLY =~ ^yes$ ]]; then
        log_error "Aborted by user"
        exit 1
    fi

    log_info "Publishing the verified candidate to PyPI..."

    publish_candidate "pypi"

    log_info "Candidate upload finished; reconciling the indexed bytes..."
    if ! verify_published_release; then
        exit 1
    fi
    log_success "Candidate files are present on PyPI with matching SHA-256 digests"

    local version
    version=$(read_version)

    echo ""
    log_info "Packages are now live on PyPI:"
    for distribution in "${DISTRIBUTIONS[@]}"; do
        echo "  - https://pypi.org/project/$distribution/$version/"
    done
    echo ""
    log_info "Users can now install with:"
    echo "  pip install quickscale==$version"
    echo ""
}

verify_published_release() {
    # Post-publish gate: a generated project pins quickscale-core from the
    # module manifests, so shipping the CLI while that distribution is missing
    # from the index breaks every `apply` run at `poetry lock`.  When this run
    # selected a candidate, the same check reconciles every candidate filename
    # and SHA-256 against the index, including a file an earlier attempt
    # uploaded.  The hosted publish workflow runs this verifier for both
    # indexes; $1 is its --index-url (empty keeps the PyPI default) and $2
    # names the index in diagnostics.
    local index_url="${1:-}"
    local index_name="${2:-PyPI}"
    log_info "Verifying published releases on $index_name..."
    local -a verify_args=(
        --repo-root "$ROOT"
    )
    if [[ -n "$index_url" ]]; then
        verify_args+=(--index-url "$index_url")
    fi
    if [[ -n "$CANDIDATE_MANIFEST" ]]; then
        verify_args+=(--manifest "$CANDIDATE_MANIFEST")
    fi
    verify_args+=(--retries 5 --retry-delay 30)
    if (cd "$ROOT" && poetry run python "$ROOT/scripts/check_release_published.py" \
            "${verify_args[@]}"); then
        if [[ -n "$CANDIDATE_MANIFEST" ]]; then
            log_success "All pinned QuickScale distributions and candidate files are published"
        else
            log_success "All pinned QuickScale distributions are published"
        fi
        return 0
    fi
    log_error "Published-release verification failed against $index_name (see above)"
    return 1
}

print_candidate_publish_commands() {
    printf '  ./scripts/publish.sh test --manifest %q --dist-dir %q\n' \
        "$CANDIDATE_MANIFEST" "$CANDIDATE_DIST_DIR"
    printf '  ./scripts/publish.sh prod --manifest %q --dist-dir %q\n' \
        "$CANDIDATE_MANIFEST" "$CANDIDATE_DIST_DIR"
    printf '  ./scripts/publish.sh full --manifest %q --dist-dir %q\n' \
        "$CANDIDATE_MANIFEST" "$CANDIDATE_DIST_DIR"
}

cmd_build() {
    parse_candidate_options "$@"
    if [[ "$CANDIDATE_SUPPLIED" == "1" ]]; then
        log_error "build creates a fresh candidate; do not pass --manifest or --dist-dir"
        exit 2
    fi

    check_prerequisites
    check_version_consistency
    run_tests
    build_candidate

    log_success "Build complete! Candidate files are in $CANDIDATE_DIST_DIR"
    log_info "Candidate manifest: $CANDIDATE_MANIFEST"
    log_info "To publish this exact candidate, pass its manifest and dist directory:"
    print_candidate_publish_commands
    log_info "Without those flags, test/prod/full build a new candidate first."
}

cmd_test() {
    parse_candidate_options "$@"
    check_prerequisites
    check_pypi_config "testpypi"
    check_version_consistency
    resolve_candidate
    smoke_candidate
    publish_to_testpypi
}

cmd_prod() {
    parse_candidate_options "$@"
    check_prerequisites
    check_pypi_config "pypi"
    check_version_consistency
    resolve_candidate
    smoke_candidate
    publish_to_pypi
}

cmd_full() {
    parse_candidate_options "$@"
    check_prerequisites
    check_pypi_config "testpypi"
    check_pypi_config "pypi"
    check_version_consistency
    resolve_candidate
    smoke_candidate
    publish_to_testpypi

    echo ""
    log_info "TestPyPI publish complete."
    read -p "After verifying on TestPyPI, press Enter to publish to production PyPI (or Ctrl+C to abort)..."

    publish_to_pypi
}

usage() {
    cat <<EOF
QuickScale Publishing Script for PyPI

Usage: $0 <command> [--manifest PATH --dist-dir PATH]

Commands:
  build    Build one fresh release candidate (no publish)
  test     Build/verify a candidate, smoke it, publish to TestPyPI only
  prod     Build/verify a candidate, smoke it, publish to production PyPI
  full     Build/verify a candidate, smoke it, publish TestPyPI, confirm, PyPI
  verify   Verify the current VERSION and pinned distributions are on PyPI

Candidate input:
  --manifest PATH   Publish an explicitly supplied, already-verified candidate
                    manifest instead of building. Requires --dist-dir.
  --dist-dir PATH   Directory holding the supplied candidate artifacts.
                    Both paths must be absolute.

  Without --manifest, test/prod/full always build a fresh bundle in
  <repo>/dist with <repo>/release-candidate.json and
  <repo>/release-candidate.sha256.  Stale per-package dist/ contents are never
  reused.  The exact candidate files are smoked before upload and staged one
  wheel and one sdist per distribution for publication.

Prerequisites:
  - Poetry installed and configured
  - Candidate creation and verification need markdown-it-py, mdit-py-plugins
    and readme-renderer[md] in the Poetry project environment (poetry run)
  - Candidate smoke needs an interpreter importing packaging, poetry-core,
    markdown-it-py, mdit-py-plugins and readme-renderer[md]; the script selects
    an existing interpreter or provisions a temporary one
  - PyPI credentials configured:
      poetry config pypi-token.pypi <your-token>
      poetry config repositories.testpypi https://test.pypi.org/legacy/
      poetry config pypi-token.testpypi <your-testpypi-token>

Workflow:
  1. The script checks version consistency
  2. Without --manifest it runs tests and builds every coordinated-release
     package in roster release order
  3. Automatically handles path dependencies (backs up, replaces, restores)
  4. Verifies the candidate manifest and its checksum companion
  5. Smokes the exact candidate artifacts
  6. Publishes those same files to TestPyPI and/or PyPI; for test/full it
     then verifies TestPyPI has every pinned distribution and each
     candidate file's SHA-256 before reporting staging success or
     prompting for PyPI
  7. For prod/full, verifies PyPI has every pinned distribution and each
     candidate file's SHA-256

Maintainer-only packages (e.g. quickscale_devtools):
  - This script publishes ONLY the coordinated release entries in
    scripts/gate_registry.json (entries with a release_order).
  - quickscale_devtools is a maintainer-side package consumed from the
    monorepo and has no release_order, so it is excluded by design.
  - If you ever need to distribute it separately, follow the one-off
    procedure documented in quickscale_devtools/README.md and
    quickscale_devtools/pyproject.toml (do not give it a release_order
    without reviewing its sibling path dependencies and updating the
    package docs in the same change).

Examples:
  # Safe workflow: build once, smoke, publish TestPyPI, verify, then publish
  # the same candidate to production.
  $0 full

  # Production-only route; builds and smokes a new candidate unless
  # --manifest/--dist-dir selects an already-verified candidate.
  $0 prod

  # Build a candidate without publishing
  $0 build

  # Publish a candidate produced and verified elsewhere without rebuilding
  $0 prod --manifest /abs/candidate/release-candidate.json --dist-dir /abs/candidate/dist

Notes:
  - Always test on TestPyPI before publishing to production
  - The script automatically handles path to version dependency conversion
  - All pyproject.toml files are restored after build
  - Publication always re-verifies the candidate before upload
  - Git working tree should be clean (warnings if not)

EOF
}

main() {
    if [[ $# -lt 1 ]]; then
        usage
        exit 2
    fi

    cmd="$1"
    shift

    case "$cmd" in
        build)
            cmd_build "$@" ;;
        test)
            cmd_test "$@" ;;
        prod)
            cmd_prod "$@" ;;
        full)
            cmd_full "$@" ;;
        verify)
            if [[ $# -gt 0 ]]; then
                log_error "verify takes no arguments"
                exit 2
            fi
            verify_published_release ;;
        -h|--help|help)
            usage ;;
        *)
            log_error "Unknown command: $cmd"
            usage
            exit 2 ;;
    esac
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
