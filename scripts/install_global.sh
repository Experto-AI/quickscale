#!/usr/bin/env bash
# Install QuickScale globally from the codebase

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=./_python_requirement.sh
source "$ROOT/scripts/_python_requirement.sh"

VERSION_FILE="$ROOT/VERSION"
PYTHON_BIN=""
PYTHON_DISPLAY_VERSION=""
REQUIRED_PYTHON_SPEC="$(quickscale_requires_python_spec "$ROOT")"
REQUIRED_PYTHON_VERSION="$(quickscale_min_python_version "$ROOT")"
POETRY_BUILD_VENVS_DIR=""
INSTALL_BASE_DIR=""
INSTALL_VENVS_DIR=""
INSTALL_VENV_DIR=""
INSTALL_CURRENT_LINK=""
INSTALL_BIN_DIR=""
INSTALL_SHIM_PATH=""
INSTALL_PENDING_VENV=""
INSTALL_PENDING_CURRENT_LINK=""
INSTALL_PENDING_SHIM_PATH=""
INSTALL_ACTIVATION_STARTED=false
PREVIOUS_INSTALL_VENV=""
ROSTER_EXPORTER="$ROOT/scripts/workspace_packages.py"
RELEASE_PACKAGES=()

ensure_compatible_python_available() {
    if PYTHON_BIN="$(quickscale_find_compatible_python "$ROOT")"; then
        PYTHON_DISPLAY_VERSION="$(quickscale_python_major_minor "$PYTHON_BIN")"
        return 0
    fi

    echo ""
    echo "❌ Python ${REQUIRED_PYTHON_VERSION} or newer is required to build/install QuickScale (project constraint: ${REQUIRED_PYTHON_SPEC})."
    echo ""
    echo "Install a compatible interpreter and retry. For Ubuntu/Debian, for example:"
    echo "  sudo add-apt-repository ppa:deadsnakes/ppa -y"
    echo "  sudo apt update"
    echo "  sudo apt install -y python${REQUIRED_PYTHON_VERSION} python${REQUIRED_PYTHON_VERSION}-venv"
    echo "  # Or install Python ${REQUIRED_PYTHON_VERSION}+ via pyenv / your distro package manager"
    echo ""
    echo "Then run:"
    echo "  make install"
    echo ""
    exit 1
}

ensure_compatible_python_venv_available() {
    if "$PYTHON_BIN" - <<'PY' >/dev/null 2>&1
import ensurepip
import venv
PY
    then
        return 0
    fi

    echo ""
    echo "❌ Compatible Python ${PYTHON_DISPLAY_VERSION:-$REQUIRED_PYTHON_VERSION} was found at $PYTHON_BIN, but its venv/ensurepip modules are unavailable."
    echo ""
    echo "Install the matching venv support and retry. For Ubuntu/Debian, for example:"
    echo "  sudo apt install -y python${PYTHON_DISPLAY_VERSION:-$REQUIRED_PYTHON_VERSION}-venv"
    echo ""
    echo "Then run:"
    echo "  make install"
    echo ""
    exit 1
}

configure_user_install_paths() {
    INSTALL_BASE_DIR="${_QS_HOME:-$HOME/.local/share/quickscale}"
    INSTALL_VENVS_DIR="$INSTALL_BASE_DIR/venvs"
    INSTALL_CURRENT_LINK="$INSTALL_BASE_DIR/current"
    INSTALL_BIN_DIR="${_QS_BIN_DIR:-$HOME/.local/bin}"
    INSTALL_SHIM_PATH="$INSTALL_BIN_DIR/quickscale"
}

prepare_user_install_dirs() {
    mkdir -p "$INSTALL_VENVS_DIR" "$INSTALL_BIN_DIR"
}

record_previous_install() {
    if [[ -L "$INSTALL_CURRENT_LINK" ]]; then
        PREVIOUS_INSTALL_VENV="$(readlink -f "$INSTALL_CURRENT_LINK" 2>/dev/null || true)"
    else
        PREVIOUS_INSTALL_VENV=""
    fi
}

create_install_venv() {
    # Allocate a fresh invocation-owned directory; a reused candidate could be
    # the active environment and the EXIT cleanup would delete it.
    INSTALL_VENV_DIR="$(mktemp -d "$INSTALL_VENVS_DIR/quickscale-${VERSION}-XXXXXXXXXX")"
    INSTALL_PENDING_VENV="$INSTALL_VENV_DIR"
    "$PYTHON_BIN" -m venv "$INSTALL_VENV_DIR"
}

ensure_poetry_uses_compatible_python() {
    local pkg_dir="$1"

    (
        cd "$pkg_dir"
        POETRY_VIRTUALENVS_CREATE=true \
        POETRY_VIRTUALENVS_IN_PROJECT=false \
        POETRY_VIRTUALENVS_PATH="$POETRY_BUILD_VENVS_DIR" \
        poetry env use "$PYTHON_BIN" >/dev/null 2>&1
    )
}

# Run a build command for one package directory inside the selected
# compatible-Python Poetry environment.
run_in_compatible_poetry_env() {
    local pkg_dir="$1"
    shift
    local venv_path

    venv_path="$(
        cd "$pkg_dir"
        POETRY_VIRTUALENVS_CREATE=true \
        POETRY_VIRTUALENVS_IN_PROJECT=false \
        POETRY_VIRTUALENVS_PATH="$POETRY_BUILD_VENVS_DIR" \
        poetry env info -p
    )"

    (
        cd "$pkg_dir"
        VIRTUAL_ENV="$venv_path" \
        PATH="$venv_path/bin:$PATH" \
        POETRY_ACTIVE=1 \
        POETRY_VIRTUALENVS_CREATE=true \
        POETRY_VIRTUALENVS_IN_PROJECT=false \
        POETRY_VIRTUALENVS_PATH="$POETRY_BUILD_VENVS_DIR" \
        "$@"
    )
}

build_with_poetry_compatible_python() {
    local pkg_dir="$1"

    run_in_compatible_poetry_env "$pkg_dir" poetry build  # non-core wheel build
}

# Build quickscale_core through the one shared core-build step (SA285 (b)):
# the step materializes the bundled module manifests and builds the wheel in
# the selected compatible-Python Poetry environment.
build_core_with_shared_step() {
    local pkg_dir="$1"

    run_in_compatible_poetry_env "$pkg_dir" \
        "$ROOT/scripts/build_core_wheel.sh" --root "$ROOT" --package-dir "$pkg_dir" \
        --python "$PYTHON_BIN"
}

read_version() {
    if [[ -f "$VERSION_FILE" ]]; then
        tr -d '\r' < "$VERSION_FILE" | sed -e 's/^\s*//' -e 's/\s*$//'
    else
        echo "ERROR: VERSION file not found at $VERSION_FILE" >&2
        exit 1
    fi
}

# Read the coordinated-release package directories from the one workspace
# roster; the install station keeps no package list of its own.
load_release_packages() {
    local exported

    if [[ ! -f "$ROSTER_EXPORTER" ]]; then
        echo "ERROR: workspace roster export not found at $ROSTER_EXPORTER" >&2
        exit 1
    fi
    if ! exported="$("$PYTHON_BIN" "$ROSTER_EXPORTER" --format=shell)"; then
        echo "ERROR: workspace roster export failed" >&2
        exit 1
    fi
    read -r -a RELEASE_PACKAGES <<< "$exported"
    if [[ ${#RELEASE_PACKAGES[@]} -eq 0 ]]; then
        echo "ERROR: workspace roster export is empty" >&2
        exit 1
    fi
}

# Stage every release package for building through the one shared publish
# preparation. It copies the root README and rewrites the readme path and every
# coordinated-sibling path dependency from the workspace roster, keeping a
# .backup of each pyproject.toml so the source tree can be restored.
prepare_release_packages() {
    "$PYTHON_BIN" "$ROOT/scripts/prepare_publish.py" prepare --all \
        --repo-root "$ROOT" --version "$VERSION"
}

# Restore every source pyproject.toml from the shared preparation's backup and
# remove the helper-created README copies. The safe mode refuses to overwrite a
# file that matches neither the backed-up original nor its prepared form, so an
# interrupted install that was edited before a retry keeps both files.
restore_release_packages() {
    [[ -n "$PYTHON_BIN" ]] || return 0
    "$PYTHON_BIN" "$ROOT/scripts/prepare_publish.py" restore --all --if-safe \
        --repo-root "$ROOT" --version "$VERSION" >/dev/null
}

cleanup_build_state() {
    local status=$?
    local restore_status=0
    restore_release_packages || restore_status=$?

    # Once a live link can change, the pending venv may be selected by a rename
    # that is already in flight. Never remove it then; an interrupted upgrade
    # may leave an unused complete venv for a later run instead of a dangling
    # active link.
    if [[ "${INSTALL_ACTIVATION_STARTED:-false}" != "true" ]] \
        && [[ -n "${INSTALL_PENDING_VENV:-}" ]] && [[ -d "$INSTALL_PENDING_VENV" ]]; then
        rm -rf "$INSTALL_PENDING_VENV"
    fi

    if [[ -n "${INSTALL_PENDING_CURRENT_LINK:-}" ]]; then
        rm -f "$INSTALL_PENDING_CURRENT_LINK"
    fi

    if [[ -n "${INSTALL_PENDING_SHIM_PATH:-}" ]]; then
        rm -f "$INSTALL_PENDING_SHIM_PATH"
    fi

    if [[ -n "${POETRY_BUILD_VENVS_DIR:-}" ]] && [[ -d "$POETRY_BUILD_VENVS_DIR" ]]; then
        rm -rf "$POETRY_BUILD_VENVS_DIR"
    fi

    if [[ "$restore_status" -ne 0 ]]; then
        echo "⚠️  Could not fully restore staged pyproject metadata; the .backup files are preserved." >&2
        if [[ "$status" -eq 0 ]]; then
            exit 1
        fi
    fi
}

pip_install_isolated() {
    local venv_dir="$1"
    shift

    PYTHONWARNINGS=ignore::SyntaxWarning \
    "$venv_dir/bin/python" -m pip install \
        --disable-pip-version-check \
        --force-reinstall \
        "$@"
}

# Publish a fully built installation. Both links are staged beside their
# destinations and published with same-directory renames. On an upgrade the
# shim is published first and the active-link rename is the single commit that
# activates the new command, so an interruption before it leaves the previous
# command running. Once publication starts the pending venv is retained for the
# rest of the run, including when a rename reports failure: a nonzero status
# does not prove the rename did not commit. An interrupted or failed activation
# may leave an unused complete venv; it never leaves a dangling active link.
activate_installed_command() {
    local staged_current="$INSTALL_BASE_DIR/.current.$$"
    local staged_shim="$INSTALL_BIN_DIR/.quickscale-shim.$$"

    if [[ -e "$INSTALL_CURRENT_LINK" ]] && [[ ! -L "$INSTALL_CURRENT_LINK" ]]; then
        echo "❌ Install location $INSTALL_CURRENT_LINK exists and is not a symlink."
        echo "   Move or remove it, then re-run make install."
        exit 1
    fi
    if [[ -d "$INSTALL_SHIM_PATH" ]] && [[ ! -L "$INSTALL_SHIM_PATH" ]]; then
        echo "❌ Command shim path $INSTALL_SHIM_PATH is a directory." >&2
        echo "   Move or remove it, then re-run make install." >&2
        exit 1
    fi
    if [[ ! -f "$INSTALL_VENV_DIR/bin/quickscale" ]] || [[ ! -x "$INSTALL_VENV_DIR/bin/quickscale" ]]; then
        echo "❌ The prepared environment has no executable QuickScale command file at $INSTALL_VENV_DIR/bin/quickscale." >&2
        echo "   The previous installation was kept." >&2
        exit 1
    fi

    INSTALL_PENDING_CURRENT_LINK="$staged_current"
    INSTALL_PENDING_SHIM_PATH="$staged_shim"
    rm -f "$staged_current" "$staged_shim"
    ln -sfnT "$INSTALL_VENV_DIR" "$staged_current"
    ln -sfnT "$INSTALL_CURRENT_LINK/bin/quickscale" "$staged_shim"

    INSTALL_ACTIVATION_STARTED=true

    if [[ -n "$PREVIOUS_INSTALL_VENV" ]] && [[ -d "$PREVIOUS_INSTALL_VENV" ]]; then
        if ! mv -Tf "$staged_shim" "$INSTALL_SHIM_PATH"; then
            echo "❌ Could not publish the QuickScale command shim at $INSTALL_SHIM_PATH." >&2
            echo "   The previous installation is still active." >&2
            exit 1
        fi
        if ! mv -Tf "$staged_current" "$INSTALL_CURRENT_LINK"; then
            echo "❌ Could not activate the QuickScale environment at $INSTALL_CURRENT_LINK." >&2
            exit 1
        fi
    else
        if ! mv -Tf "$staged_current" "$INSTALL_CURRENT_LINK"; then
            echo "❌ Could not activate the QuickScale environment at $INSTALL_CURRENT_LINK." >&2
            exit 1
        fi
        if ! mv -Tf "$staged_shim" "$INSTALL_SHIM_PATH"; then
            echo "❌ Could not publish the QuickScale command shim at $INSTALL_SHIM_PATH." >&2
            echo "   No previous installation existed; repair the shim path and retry." >&2
            exit 1
        fi
    fi
    INSTALL_PENDING_CURRENT_LINK=""
    INSTALL_PENDING_SHIM_PATH=""
    INSTALL_PENDING_VENV=""
    INSTALL_ACTIVATION_STARTED=false

    if [[ -n "$PREVIOUS_INSTALL_VENV" ]] \
        && [[ "$PREVIOUS_INSTALL_VENV" != "$INSTALL_VENV_DIR" ]] \
        && [[ "$PREVIOUS_INSTALL_VENV" == "$INSTALL_VENVS_DIR"/quickscale-* ]] \
        && [[ -d "$PREVIOUS_INSTALL_VENV" ]]; then
        rm -rf "$PREVIOUS_INSTALL_VENV"
    fi
}

stage_install_wheelhouse() {
    # Retain the exact wheels this install was built from next to the venv.
    # A locally installed (unpublished) build must resolve quickscale-core
    # from these wheels; otherwise every generated project pins a PyPI
    # version that does not exist yet and `quickscale apply` fails at
    # `poetry lock`.  Read by quickscale_cli.utils.module_dependency_sync
    # via sys.prefix/quickscale_wheels.
    local pkg
    local wheelhouse="$INSTALL_VENV_DIR/quickscale_wheels"

    rm -rf "$wheelhouse"
    mkdir -p "$wheelhouse"
    for pkg in "${RELEASE_PACKAGES[@]}"; do
        cp "$ROOT/$pkg/dist/$pkg-"*.whl "$wheelhouse/"
    done
    echo "📦 Staged local wheelhouse: $wheelhouse"
}

path_contains_dir() {
    local candidate="$1"
    local entry

    IFS=':' read -r -a path_entries <<< "${PATH:-}"
    for entry in "${path_entries[@]}"; do
        if [[ "$entry" == "$candidate" ]]; then
            return 0
        fi
    done

    return 1
}

VERSION=$(read_version)

trap cleanup_build_state EXIT

ensure_compatible_python_available
ensure_compatible_python_venv_available
configure_user_install_paths
prepare_user_install_dirs
record_previous_install
POETRY_BUILD_VENVS_DIR="$(mktemp -d)"

echo "🚀 Installing QuickScale globally (version $VERSION)..."

load_release_packages
prepare_release_packages

# Build every coordinated-release package from the roster.  quickscale_core
# routes through the one shared core-build step (SA285 (b)); every other
# package builds with Poetry.
for pkg in "${RELEASE_PACKAGES[@]}"; do
    pkg_dir="$ROOT/$pkg"

    echo "📦 Building $pkg..."
    ensure_poetry_uses_compatible_python "$pkg_dir"
    rm -rf "$pkg_dir/dist"
    if [[ "$pkg" == "quickscale_core" ]]; then
        build_core_with_shared_step "$pkg_dir"
    else
        build_with_poetry_compatible_python "$pkg_dir"
    fi
done

# The source tree is needed only for building. Settle the shared-preparation
# restore before touching the active installation so a restore failure cannot
# replace the previous install or print success.
if ! restore_release_packages; then
    echo "ERROR: could not restore staged pyproject metadata" >&2
    exit 1
fi

# Install the packages into an isolated user environment
create_install_venv
echo "📦 Installing into isolated user environment: $INSTALL_VENV_DIR"
WHEEL_PATHS=()
for pkg in "${RELEASE_PACKAGES[@]}"; do
    WHEEL_PATHS+=("$ROOT/$pkg/dist/$pkg-"*.whl)
done
pip_install_isolated "$INSTALL_VENV_DIR" "${WHEEL_PATHS[@]}"
stage_install_wheelhouse
activate_installed_command

echo "✅ QuickScale installed for the current user. You can now run 'quickscale' from any directory."
echo "   Environment: $INSTALL_CURRENT_LINK"
echo "   Command shim: $INSTALL_SHIM_PATH"

if ! path_contains_dir "$INSTALL_BIN_DIR"; then
    echo ""
    echo "⚠️  $INSTALL_BIN_DIR is not on your PATH."
    echo "   Add it to your shell profile, for example:"
    echo "   export PATH=\"$INSTALL_BIN_DIR:\$PATH\""
fi

echo ""
echo "🔄 To use the new version in this terminal session, run:"
echo "   hash -r && quickscale --version"
