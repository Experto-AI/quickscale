#!/usr/bin/env bash
set -euo pipefail

# QuickScale Publishing Script for PyPI
# Usage:
#   scripts/publish.sh test       # Publish to TestPyPI only
#   scripts/publish.sh prod       # Publish to production PyPI only
#   scripts/publish.sh full       # Publish to TestPyPI, verify, then PyPI
#   scripts/publish.sh build      # Build packages only (no publish)

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION_FILE="$ROOT/VERSION"
VERSION_TOOL="$ROOT/scripts/version_tool.sh"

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
    local python_bin="${PYTHON:-python3}"

    if [[ ! -f "$exporter" ]]; then
        log_error "Workspace roster export not found at $exporter"
        exit 1
    fi
    if ! release_list="$("$python_bin" "$exporter" --format=shell)"; then
        log_error "Workspace roster package export failed"
        exit 1
    fi
    if ! distribution_list="$("$python_bin" "$exporter" --format=shell --field=distribution)"; then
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

run_tests() {
    ensure_release_roster
    log_info "Running tests for all release packages..."

    local exporter="$ROOT/scripts/workspace_packages.py"
    local python_bin="${PYTHON:-python3}"
    local failed=0
    local repo_pythonpath="$ROOT/quickscale/src:$ROOT/quickscale_core/src:$ROOT/quickscale_cli/src"
    local tests_list=""
    local tests_root=""
    local package=""

    if ! tests_list="$("$python_bin" "$exporter" --format=shell --field=tests)"; then
        log_error "Workspace roster test export failed"
        exit 1
    fi

    for tests_root in $tests_list; do
        package="${tests_root%%/*}"
        log_info "Testing $package..."
        if [[ "$package" == "quickscale_core" ]]; then
            if (cd "$ROOT/$package" && PYTHONPATH="$repo_pythonpath${PYTHONPATH:+:$PYTHONPATH}" poetry run pytest); then
                log_success "$package tests passed"
            else
                log_error "$package tests failed"
                failed=1
            fi
        elif [[ "$package" == "quickscale_ui" ]]; then
            if (cd "$ROOT" && poetry run pytest "$tests_root" -q); then
                log_success "$package tests passed"
            else
                log_error "$package tests failed"
                failed=1
            fi
        else
            if (cd "$ROOT/$package" && poetry run pytest); then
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

    # SA285 (b): quickscale_core builds through the one shared core-build
    # step, which materializes the bundled module manifests (build artifacts
    # derived from quickscale_modules/) before the wheel build; every other
    # package builds in place.
    local build_status=0
    if [[ "$pkg_name" == "quickscale_core" ]]; then
        "$ROOT/scripts/build_core_wheel.sh" --root "$ROOT" --package-dir "$pkg_dir" || build_status=$?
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
        poetry publish --repository testpypi 2>&1 | tee "$temp_output"
        exit_code=${PIPESTATUS[0]}
    else
        poetry publish 2>&1 | tee "$temp_output"
        exit_code=${PIPESTATUS[0]}
    fi
    set -e

    local output
    output=$(cat "$temp_output")
    rm -f "$temp_output"

    echo ""  # Add newline for better formatting

    # Check if publish succeeded
    if [[ $exit_code -eq 0 ]]; then
        log_success "Published $pkg_name to $repository"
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

publish_to_testpypi() {
    prepare_for_publish

    log_info "Publishing to TestPyPI..."

    local failed=0
    for pkg in "${PACKAGES[@]}"; do
        if ! publish_package "$pkg" "testpypi"; then
            failed=1
            break
        fi
    done

    restore_all_pyprojects

    if [[ $failed -eq 1 ]]; then
        exit 1
    fi

    log_success "All packages published to TestPyPI"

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

    prepare_for_publish

    log_info "Publishing to PyPI..."

    local failed=0
    for pkg in "${PACKAGES[@]}"; do
        if ! publish_package "$pkg" "pypi"; then
            failed=1
            break
        fi
    done

    restore_all_pyprojects

    if [[ $failed -eq 1 ]]; then
        exit 1
    fi

    log_success "All packages published to PyPI"

    if ! verify_published_release; then
        exit 1
    fi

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
    # from PyPI breaks every `apply` run at `poetry lock`.
    log_info "Verifying published releases on PyPI..."
    if (cd "$ROOT" && poetry run python "$ROOT/scripts/check_release_published.py" \
            --repo-root "$ROOT"); then
        log_success "All pinned QuickScale distributions are published"
        return 0
    fi
    log_error "Published-release verification failed (see above)"
    return 1
}

cmd_build() {
    check_prerequisites
    check_version_consistency
    run_tests
    build_all_packages

    log_success "Build complete! Packages are in dist/ directories."
    log_info "To publish, run:"
    echo "  ./scripts/publish.sh test   # Publish to TestPyPI"
    echo "  ./scripts/publish.sh prod   # Publish to PyPI"
    echo "  ./scripts/publish.sh full   # Publish to both"
}

cmd_test() {
    check_prerequisites
    check_pypi_config "testpypi"
    check_version_consistency
    run_tests
    build_all_packages
    publish_to_testpypi
}

cmd_prod() {
    check_prerequisites
    check_pypi_config "pypi"
    check_version_consistency
    ensure_release_roster

    # Check if packages are already built
    local all_built=true
    for pkg in "${PACKAGES[@]}"; do
        if [[ ! -d "$ROOT/$pkg/dist" ]] || [[ -z "$(ls -A "$ROOT/$pkg/dist" 2>/dev/null)" ]]; then
            all_built=false
            break
        fi
    done

    if [[ "$all_built" == false ]]; then
        log_warning "Packages not built yet. Building now..."
        run_tests
        build_all_packages
    else
        log_info "Using existing builds in dist/ directories"
    fi

    publish_to_pypi
}

cmd_full() {
    check_prerequisites
    check_pypi_config "testpypi"
    check_pypi_config "pypi"
    check_version_consistency
    run_tests
    build_all_packages
    publish_to_testpypi

    echo ""
    log_info "TestPyPI publish complete."
    read -p "After verifying on TestPyPI, press Enter to publish to production PyPI (or Ctrl+C to abort)..."

    publish_to_pypi
}

usage() {
    cat <<EOF
QuickScale Publishing Script for PyPI

Usage: $0 <command>

Commands:
  build    Build all packages (no publish)
  test     Build and publish to TestPyPI only
  prod     Build and publish to production PyPI
  full     Build, publish to TestPyPI, verify, then publish to PyPI
  verify   Verify the current VERSION is fully published on PyPI

Prerequisites:
  - Poetry installed and configured
  - PyPI credentials configured:
      poetry config pypi-token.pypi <your-token>
      poetry config repositories.testpypi https://test.pypi.org/legacy/
      poetry config pypi-token.testpypi <your-testpypi-token>

Workflow:
  1. The script checks version consistency
  2. Runs tests for all packages
  3. Builds every coordinated-release package in roster release order
  4. Automatically handles path dependencies (backs up, replaces, restores)
  5. Publishes to TestPyPI and/or PyPI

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
  # Safe workflow: test on TestPyPI first
  $0 test
  # After verifying, publish to production
  $0 prod

  # Or do everything in one go (with verification step)
  $0 full

  # Just build without publishing
  $0 build

Notes:
  - Always test on TestPyPI before publishing to production
  - The script automatically handles path→version dependency conversion
  - All pyproject.toml files are restored after build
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
            cmd_build ;;
        test)
            cmd_test ;;
        prod)
            cmd_prod ;;
        full)
            cmd_full ;;
        verify)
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
