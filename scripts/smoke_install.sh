#!/usr/bin/env bash
# QuickScale installed-artifact smoke gate
#
# Provisions an installed wheel venv via the installed-wheel provisioner seam
# ``quickscale_provision_installed_venv REPO_ROOT OUTPUT_DIR`` (see
# scripts/_installed_wheel_venv.sh): builds all wheels from per-run staged
# copies (never touches source pyproject.toml), installs them into a throwaway
# venv OUTSIDE the source tree (so ``parents[4]/quickscale_modules`` cannot
# resolve), and runs 20 probes: 18 version/help commands assert exit 0 and no
# traceback; the 19th runs ``quickscale status`` outside a project and asserts
# exit 1, the expected diagnostic, and no traceback; the 20th runs
# ``quickscale plan`` from an external workdir with all 12 modules via scripted
# stdin, exercising the full module-implication graph.  All probes
# execute from an external workdir with a sanitized environment.
#
# Stage isolation guarantees concurrent build/publish activity cannot share
# backups, rewritten metadata, or dist directories.
#
# --- installed-artifact regression proof (for QG use) ---
# The env var _QS_SMOKE_REGRESSION_CORE can point to a disposable modified
# copy of quickscale_core.  When set, the smoke gate stages from that copy
# instead of the real source tree.  The QG uses this to prove the gate goes
# red when the installed-wheel bundled fallback is removed:
#
#   REGRESSION_DIR=$(mktemp -d)
#   cp -a quickscale_core/. "$REGRESSION_DIR/"
#   rm -rf "$REGRESSION_DIR/src/quickscale_core/data/manifests"
#   _QS_SMOKE_REGRESSION_CORE="$REGRESSION_DIR" make smoke-install
#   # Expected: exit 1 — gate red, ImproperlyConfigured from discovery
#   # (same installed-artifact failure class), NOT an ImportError.
#   rm -rf "$REGRESSION_DIR"
#   make smoke-install
#   # Expected: exit 0 — gate green with installed-artifact regression fix in place.
#
# The manifests removal semantically disables the bundled-manifest fallback
# while preserving all Python import contracts (discover_bundled_module_names
# still exists and is importable).  Source-workspace discovery is unaffected
# because it resolves quickscale_modules/ from parent-directory traversal,
# not from the manifests directory.
#
# Must run from the repository root.
#
# Excludes state-changing / outward-facing commands:
#   up down shell manage logs ps deploy dr update push apply remove
#
# Usage:
#   ./scripts/smoke_install.sh
#   _QS_CANDIDATE_DIST_DIR=/abs/dist _QS_CANDIDATE_MANIFEST=/abs/release-candidate.json \
#       ./scripts/smoke_install.sh
#   (both paths must be absolute; set PYTHON to the interpreter that has
#    packaging, poetry-core, markdown-it-py, mdit-py-plugins and
#    readme-renderer[md] (render-probed), e.g. PYTHON=python. PYTHON must be one
#    executable name or an absolute path without spaces; for a venv under a
#    spaced path, put it on PATH and use its command name.)
#
# The source-build mode provisions the wheels as described above.  The
# candidate mode verifies a release-candidate manifest (file set, sizes and
# SHA-256 digests), builds each archived sdist with its supported backend and
# checks the rebuilt wheel's dependency ranges and console/GUI entry points,
# and installs exactly the wheels it lists, so the hosted publish workflow can
# exercise the same bytes it later publishes.  Both modes run the identical
# probes.  Candidate mode needs ``packaging``, ``poetry-core``, ``markdown-it-py``,
# ``mdit-py-plugins`` and ``readme-renderer[md]`` (render-probed) for the selected
# interpreter; the hosted install job provides them.
#
# Exit codes:
#   0 — all smoke tests passed
#   1 — one or more smoke tests failed

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=./_installed_wheel_venv.sh
source "$ROOT/scripts/_installed_wheel_venv.sh"

VERSION_FILE="$ROOT/VERSION"

# Optional verified-candidate input.  Set both variables to install the exact
# wheels a release-candidate manifest lists instead of rebuilding from source;
# set neither for the ordinary source smoke.  A partial pair is an error.
CANDIDATE_DIST_DIR="${_QS_CANDIDATE_DIST_DIR:-}"
CANDIDATE_MANIFEST="${_QS_CANDIDATE_MANIFEST:-}"

# Working directories.  The provisioner (scripts/_installed_wheel_venv.sh)
# owns the stage, Poetry build-venv, and wheel-collection allocation classes
# and cleans them on every path; this gate owns the output class after the
# provisioner transfers it on success.
SMOKE_OUTPUT_DIR=""   # Output class: venv + retained wheels + external workdir
SMOKE_VENV_DIR=""     # Throwaway venv for wheel installation
SMOKE_WORK_DIR=""     # External cwd for sanitized probe execution
SMOKE_QUICKSCALE=""   # Installed quickscale binary in the throwaway venv

# ---- helpers ----

read_version() {
    if [[ -f "$VERSION_FILE" ]]; then
        tr -d '\r' < "$VERSION_FILE" | sed -e 's/^\s*//' -e 's/\s*$//'
    else
        echo "ERROR: VERSION file not found at $VERSION_FILE" >&2
        exit 1
    fi
}

# The reusable staging/build/venv machinery (Python spec selection, staged
# package copies, Poetry builds, isolated wheel installation, and the four
# allocation classes) lives in scripts/_installed_wheel_venv.sh, sourced
# above.  This gate keeps only its own probe runner and output-class cleanup.

# Run a smoke test with environment and cwd sanitization.
# Every probe runs in a subshell with PYTHONPATH and PYTHONHOME unset,
# cwd set to the external SMOKE_WORK_DIR.
run_smoke_probe() {
    local description="$1"
    shift

    (
        # Prevent source-tree leakage through environment variables.
        unset PYTHONPATH
        unset PYTHONHOME

        # Run from the external workdir so source-tree parents cannot resolve.
        cd "$SMOKE_WORK_DIR"
        run_smoke_test "$description" "$@"
    )
}

run_smoke_test() {
    local description="$1"
    shift

    echo "    🔍 $description"

    # Capture combined stdout+stderr and actual exit code.
    local output=""
    local exit_code=0
    output="$("$@" 2>&1)" && exit_code=0 || exit_code=$?

    # Fail on any Python traceback in output (regardless of exit code).
    if echo "$output" | grep -q 'Traceback (most recent call last)'; then
        echo "      ❌ TRACEBACK DETECTED"
        echo "      Output:"
        echo "$output" | sed 's/^/        /'
        return 1
    fi

    # Check exit code expectations.
    # NOTE: avoid literal parentheses in the glob pattern — bash's [[ ==
    # *...* ]] with extglob can misparse *( as an extended-glob operator.
    if [[ "$description" == *"expect exit 1"* ]]; then
        if [[ $exit_code -ne 1 ]]; then
            echo "      ❌ Expected exit code 1 but got $exit_code"
            echo "      Output:"
            echo "$output" | sed 's/^/        /'
            return 1
        fi
    else
        if [[ $exit_code -ne 0 ]]; then
            echo "      ❌ Expected exit code 0 but got $exit_code"
            echo "      Output:"
            echo "$output" | sed 's/^/        /'
            return 1
        fi
    fi

    # For status outside project, verify expected diagnostic.
    if [[ "$description" == *"outside project"* ]]; then
        if ! echo "$output" | grep -q "Not in a QuickScale project directory"; then
            echo "      ❌ Expected diagnostic 'Not in a QuickScale project directory' not found"
            echo "      Output:"
            echo "$output" | sed 's/^/        /'
            return 1
        fi
    fi

    echo "      ✅ exit $exit_code, no traceback"
    return 0
}

# ---- cleanup ----

cleanup() {
    local status=$?

    # The output class is the only allocation class this gate owns after the
    # provisioner transfers it on success.  The provisioner's three internal
    # classes (stage, build venvs, wheel collection) are its own cleanup on
    # every path.
    if [[ -n "${SMOKE_OUTPUT_DIR:-}" ]] && [[ -d "$SMOKE_OUTPUT_DIR" ]]; then
        rm -rf "$SMOKE_OUTPUT_DIR"
    fi

    if [[ $status -eq 0 ]]; then
        echo ""
        echo "✅ Smoke install gate passed — all checks green."
    else
        echo ""
        echo "❌ Smoke install gate FAILED (exit $status)."
    fi

    exit "$status"
}

# ====== Main ======

VERSION="$(read_version)"
trap cleanup EXIT

if [[ -n "$CANDIDATE_DIST_DIR" && -z "$CANDIDATE_MANIFEST" ]] \
    || [[ -z "$CANDIDATE_DIST_DIR" && -n "$CANDIDATE_MANIFEST" ]]; then
    echo "ERROR: set both _QS_CANDIDATE_DIST_DIR and _QS_CANDIDATE_MANIFEST, or neither." >&2
    exit 1
fi

echo "🔍 Smoke Install Gate — version $VERSION"
if [[ -n "$CANDIDATE_DIST_DIR" ]]; then
    echo "   Mode: verified release candidate"
else
    echo "   Mode: source build"
fi
echo ""

# ---- Prerequisites ----

echo "📋 Checking prerequisites..."

if [[ -z "$CANDIDATE_DIST_DIR" ]]; then
    quickscale_ensure_installed_wheel_python "$ROOT"
    quickscale_ensure_installed_wheel_python_venv_available
    if ! command -v poetry &> /dev/null; then
        echo "❌ Poetry is required but not installed."
        exit 1
    fi
    POETRY_VERSION="$(poetry --version)"
    echo "   ✅ Python $_QS_IV_PYTHON_DISPLAY_VERSION ($("$_QS_IV_PYTHON_BIN" --version 2>&1)) at $_QS_IV_PYTHON_BIN"
    echo "   ✅ $POETRY_VERSION"
else
    if [[ "$CANDIDATE_DIST_DIR" != /* || "$CANDIDATE_MANIFEST" != /* ]]; then
        echo "ERROR: _QS_CANDIDATE_DIST_DIR and _QS_CANDIDATE_MANIFEST must be absolute paths." >&2
        exit 1
    fi
    if [[ ! -d "$CANDIDATE_DIST_DIR" ]]; then
        echo "ERROR: _QS_CANDIDATE_DIST_DIR is not a directory: $CANDIDATE_DIST_DIR" >&2
        exit 1
    fi
    if [[ ! -f "$CANDIDATE_MANIFEST" ]]; then
        echo "ERROR: _QS_CANDIDATE_MANIFEST is not a file: $CANDIDATE_MANIFEST" >&2
        exit 1
    fi
    if [[ -z "${PYTHON:-}" || "$PYTHON" == *" "* ]]; then
        echo "ERROR: candidate mode requires PYTHON=<executable> so Make and verification" >&2
        echo "       use the same interpreter (for example PYTHON=python)." >&2
        exit 1
    fi
    CANDIDATE_PYTHON="$(command -v "$PYTHON" 2>/dev/null || true)"
    if [[ -z "$CANDIDATE_PYTHON" ]]; then
        echo "ERROR: PYTHON does not name an executable: $PYTHON" >&2
        exit 1
    fi
    CANDIDATE_SPEC="$(quickscale_requires_python_spec "$ROOT")"
    if ! quickscale_installed_wheel_python_within_spec "$CANDIDATE_PYTHON" "$CANDIDATE_SPEC"; then
        echo "ERROR: $CANDIDATE_PYTHON does not satisfy requires-python $CANDIDATE_SPEC" >&2
        exit 1
    fi
    _QS_IV_PYTHON_BIN="$CANDIDATE_PYTHON"
    _QS_IV_PYTHON_DISPLAY_VERSION="$(quickscale_python_major_minor "$CANDIDATE_PYTHON")"
    quickscale_ensure_installed_wheel_python_venv_available
    if ! "$_QS_IV_PYTHON_BIN" -c 'import packaging, poetry.core, markdown_it, mdit_py_plugins, readme_renderer.markdown as _m; raise SystemExit(0 if _m.render("# Fixture") else 1)' >/dev/null 2>&1; then
        echo "ERROR: candidate mode needs packaging, poetry-core, markdown-it-py, mdit-py-plugins and readme-renderer[md] for $_QS_IV_PYTHON_BIN." >&2
        echo "       Install all of them for that interpreter, then retry." >&2
        exit 1
    fi
    echo "   ✅ Python $_QS_IV_PYTHON_DISPLAY_VERSION ($("$_QS_IV_PYTHON_BIN" --version 2>&1)) at $_QS_IV_PYTHON_BIN"
    echo "   ✅ Candidate: $CANDIDATE_MANIFEST"
fi
echo ""

# ---- Install the wheels ----
# Candidate mode verifies the manifest and installs exactly the wheels it
# lists.  Source mode calls the provisioner in scripts/_installed_wheel_venv.sh,
# which builds all four wheels from staged copies, installs them into a
# throwaway venv, retains the exact wheels, and creates the external workdir
# under the output class.

if [[ -n "$CANDIDATE_DIST_DIR" ]]; then
    echo "📦 Verifying and installing the release candidate..."
    "$_QS_IV_PYTHON_BIN" "$ROOT/scripts/release_candidate.py" verify \
        --repo-root "$ROOT" \
        --dist-dir "$CANDIDATE_DIST_DIR" \
        --manifest "$CANDIDATE_MANIFEST" \
        --build-sdists

    SMOKE_OUTPUT_DIR="$(mktemp -d "/tmp/quickscale-smoke-output-XXXXXX")"
    SMOKE_VENV_DIR="$SMOKE_OUTPUT_DIR/venv"
    SMOKE_WORK_DIR="$SMOKE_OUTPUT_DIR/work"
    "$_QS_IV_PYTHON_BIN" -m venv "$SMOKE_VENV_DIR"

    mapfile -t CANDIDATE_WHEELS < <(
        "$_QS_IV_PYTHON_BIN" "$ROOT/scripts/release_candidate.py" list \
            --manifest "$CANDIDATE_MANIFEST" \
            --dist-dir "$CANDIDATE_DIST_DIR" \
            --kind wheel
    )
    if [[ ${#CANDIDATE_WHEELS[@]} -eq 0 ]]; then
        echo "ERROR: the candidate manifest lists no wheels." >&2
        exit 1
    fi
    _qs_iv_pip_install_isolated "$SMOKE_VENV_DIR" "${CANDIDATE_WHEELS[@]}" >&2
    mkdir -p "$SMOKE_WORK_DIR"
else
    echo "📦 Provisioning installed wheel venv..."
    SMOKE_OUTPUT_DIR="$(mktemp -d "/tmp/quickscale-smoke-output-XXXXXX")"
    SMOKE_PROVISIONED_DIR="$(quickscale_provision_installed_venv "$ROOT" "$SMOKE_OUTPUT_DIR")"

    if [[ "$SMOKE_PROVISIONED_DIR" != "$SMOKE_OUTPUT_DIR" ]]; then
        echo "ERROR: provisioner returned an unexpected output directory: $SMOKE_PROVISIONED_DIR" >&2
        exit 1
    fi

    SMOKE_VENV_DIR="$SMOKE_OUTPUT_DIR/venv"
    SMOKE_WORK_DIR="$SMOKE_OUTPUT_DIR/work"
fi

SMOKE_QUICKSCALE="$SMOKE_VENV_DIR/bin/quickscale"

if [[ -n "$CANDIDATE_DIST_DIR" ]]; then
    INSTALLED_VERSION="$("$SMOKE_QUICKSCALE" --version 2>&1)"
    if [[ "$INSTALLED_VERSION" != *"$VERSION"* ]]; then
        echo "ERROR: installed quickscale version does not name $VERSION: $INSTALLED_VERSION" >&2
        exit 1
    fi
    echo "   ✅ Installed version: $INSTALLED_VERSION"
fi

echo "   ✅ Installed wheel venv ready: $SMOKE_VENV_DIR"
echo ""

# ---- Run smoke tests ----
# All probes go through run_smoke_probe which sanitizes PYTHONPATH, PYTHONHOME,
# and cds to SMOKE_WORK_DIR so the installed artifact cannot resolve back into
# the source tree.

echo "🔬 Running smoke tests..."

FAILED=0
SMOKE_COMMANDS=(
    "--version"
    "version"
    "--help"
)

# All registered top-level subcommands (from main.py), excluding
# state-changing/outward-facing commands.
SUBCOMMANDS=(
    "version"
    "up"
    "down"
    "shell"
    "manage"
    "logs"
    "ps"
    "deploy"
    "dr"
    "update"
    "push"
    "plan"
    "apply"
    "status"
    "remove"
)

# Root-level smoke tests (--version, version, --help).
for cmd in "${SMOKE_COMMANDS[@]}"; do
    if ! run_smoke_probe "quickscale $cmd" \
        "$SMOKE_QUICKSCALE" "$cmd"; then
        FAILED=1
    fi
done

# --help for every registered subcommand.
for sub in "${SUBCOMMANDS[@]}"; do
    if ! run_smoke_probe "quickscale $sub --help" \
        "$SMOKE_QUICKSCALE" "$sub" "--help"; then
        FAILED=1
    fi
done

# quickscale status from outside a project: exit 1, expected diagnostic, no traceback.
if ! run_smoke_probe "quickscale status (outside project, expect exit 1)" \
    "$SMOKE_QUICKSCALE" "status"; then
    FAILED=1
fi

# quickscale plan probe: scripted wizard with all 12 modules via
# scripted stdin, exercising the full module-implication graph from an
# installed context.  Must exit 0 with no traceback.
PLAN_TEST_DIR="$(mktemp -d -p "$SMOKE_WORK_DIR" quickscale-plan-test-XXXXXX)"
(
    cd "$PLAN_TEST_DIR"
    # Prevent source-tree leakage through environment variables.
    unset PYTHONPATH
    unset PYTHONHOME
    echo "    🔍 quickscale plan testproj (all 12 modules, expect exit 0)"
    output="$(
        # Analytics is the first module. Supply its required explicit host,
        # then accept the remaining manifest prompts' defaults.
        {
            printf '\n\n1,2,3,4,5,6,7,8,9,10,11,12\ny\ny\ny\n\n\n\nhttps://eu.i.posthog.com\n'
            printf '\n%.0s' {1..200}
        } | "$SMOKE_QUICKSCALE" plan testproj --configure-modules 2>&1
    )" && exit_code=0 || exit_code=$?

    if echo "$output" | grep -q 'Traceback (most recent call last)'; then
        echo "      ❌ TRACEBACK DETECTED"
        echo "      Output:"
        echo "$output" | sed 's/^/        /'
        exit 1
    fi

    if [[ $exit_code -ne 0 ]]; then
        echo "      ❌ Expected exit code 0 but got $exit_code"
        echo "      Output:"
        echo "$output" | sed 's/^/        /'
        exit 1
    fi

    echo "      ✅ exit $exit_code, no traceback"
) || FAILED=1

echo ""

if [[ $FAILED -ne 0 ]]; then
    echo "❌ Smoke install gate: $FAILED test(s) failed."
    exit 1
fi

echo "✅ All smoke tests passed!"
exit 0
