#!/usr/bin/env bash
# `make ci-github`: run locally everything the hosted CI workflow checks.
#
# The driver runs independent lanes and keeps going after a failure, so one run
# reports every red lane, as the hosted jobs do:
#
#   static    make ci's install and static stages (lint, typecheck, frontend
#             lint, every registry gate, including the local-only vintage and
#             quality gates), without PostgreSQL, so a provisioning failure
#             cannot hide a lint failure.
#   database  make ci's coverage and integration stages, under the restricted
#             PostgreSQL profile, run whatever the static lane did.
#   <step>    every other hosted verify.yml step (the standalone backups
#             suite, E2E and BYPASSRLS included), each run regardless.
#
# A lane that stops early names the stages it did not reach in the summary.
#
#   scripts/ci_github.sh               full run: preflight, then every lane
#   scripts/ci_github.sh --step NAME   one lane (what `make retry` replays)
#   scripts/ci_github.sh --list        every lane name, one per line
#   scripts/ci_github.sh --release     `make check-release`: every lane except
#                                      module-seals (seal freshness is a
#                                      publish step, never a tier lane)
#   scripts/ci_github.sh --release-list  the release lane names, one per line
#
# Retry records: each lane owns its records.  A lane that passes clears them.
# A lane that fails keeps what it recorded in this run and drops what an
# earlier run left; a lane that recorded nothing writes one record whose replay
# is the lane itself.  The database lane keeps its focused coverage and
# integration records; a hosted step's nested make targets never record (they
# run with `_QS_RETRY=1`), so a failing step writes exactly `hosted-<step>`.
# An interrupted run restores the records the interrupted lane found.
#
# A run, or a replayed lane, refuses the scoping variables (ONLY, FROM,
# SKIP_INSTALL, K, ARGS, SECTIONS, SECTION, MODULE) from the environment or
# MAKEFLAGS: a narrowed run must never print a pass.
#
# What a local run cannot reproduce: the hosted runner's size and load, its
# fresh images and caches, and its network.  The hosted run on the release
# branch stays the release evidence.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 2
WORKFLOW="$ROOT/.github/workflows/verify.yml"
STATE_DIR="$ROOT/.quickscale/ci-github"
RECORD_PATH="$ROOT/.quickscale/last-failures.json"
RECORDER=(poetry run python "$ROOT/scripts/record_failures.py")
SCOPE_VARIABLES=(ONLY FROM SKIP_INSTALL K ARGS SECTIONS SECTION MODULE)

# Every lane, in run order: make ci's two halves, then the hosted steps.  The
# verify.yml job and command each one mirrors is pinned by
# scripts/test_ci_github.py.
LANES=(
    static
    database
    backups
    testimony
    gate-parity
    stale-venvs
    frontend-proof
    module-seals
    ui-snapshots
    unit
    manifest-contract
    isolation
    bypassrls
    e2e
    build-smoke
    docker-build
)

# The release tier (`make check-release`) is this lane set minus module-seals:
# that lane runs the seal-freshness publish step whenever HEAD is a tag, and
# a validation verdict must not depend on whether the version is stamped.
# Every release-tier closeout lane is already in this set (the topology suite
# through the database lane's coverage stage, the generated-project proof
# through the e2e lane's Core sweep, ui-snapshots as its own lane), so the
# release set adds no lane of its own.
RELEASE_LANES=()
for lane in "${LANES[@]}"; do
    [ "$lane" = module-seals ] || RELEASE_LANES+=("$lane")
done
RUN_MODE=full
EXPECTED_LANES=("${LANES[@]}")

# Scratch trees, test images and the interrupted lane's record snapshot,
# handled on any exit (an interrupt included).
declare -a CLEANUP_DIRS=()
declare -a CLEANUP_IMAGES=()
LANE_SNAPSHOT=""
LANE_HAD_RECORD=false
cleanup() {
    local item
    for item in "${CLEANUP_IMAGES[@]}"; do
        docker image rm -f "$item" >/dev/null 2>&1 || true
    done
    for item in "${CLEANUP_DIRS[@]}"; do
        rm -rf "$item"
    done
    CLEANUP_DIRS=()
    CLEANUP_IMAGES=()
}
on_signal() {
    restore_records
    exit "$1"
}
trap cleanup EXIT
trap 'on_signal 130' INT
trap 'on_signal 143' TERM

project_python() {
    # The project environment's interpreter runs the repository tooling.
    poetry run python -c 'import sys; print(sys.executable)'
}

require_candidate_render_python() {
    local python_bin="$1"
    if ! "$python_bin" -c 'import markdown_it, mdit_py_plugins, readme_renderer.markdown as _m; raise SystemExit(0 if _m.render("# Fixture") else 1)' 2>/dev/null; then
        echo "ERROR: candidate build and verification need packaging, poetry-core, markdown-it-py, mdit-py-plugins and readme-renderer[md] with a working Markdown renderer for $python_bin." >&2
        return 1
    fi
}

restricted() {
    # The hosted `test` job provisions the restricted profile before these.
    scripts/provision_ci_postgres.sh run --profile restricted -- "$@"
}

copy_tree() {
    # Tracked plus untracked-but-not-ignored files: the working tree as it
    # would be committed, so a build never rewrites the checkout's pyprojects.
    local dest="$1"
    mkdir -p "$dest"
    git -C "$ROOT" ls-files -z --cached --others --exclude-standard \
        | rsync -a --from0 --files-from=- --ignore-missing-args "$ROOT/" "$dest/"
}

smoke_python() {
    # Candidate smoke needs one executable that imports packaging,
    # poetry-core, markdown-it-py and mdit-py-plugins and renders Markdown
    # through readme-renderer[md], satisfying requires-python (the hosted job
    # pip-installs all of them).  Build it
    # from the project interpreter,
    # by construction, and reuse a cached venv only when it runs the same
    # major.minor as that interpreter.
    local venv="$STATE_DIR/smoke-python" base want have
    base="$(project_python)" || return 1
    want="$("$base" -c 'import sys; print("%d.%d" % sys.version_info[:2])')" || return 1
    have="$("$venv/bin/python" -c 'import sys, packaging, poetry.core, markdown_it, mdit_py_plugins, readme_renderer; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)"
    if [ -n "$have" ] && [ "$have" = "$want" ] \
        && "$venv/bin/python" -c 'import mdit_py_plugins, readme_renderer.markdown as _m; raise SystemExit(0 if _m.render("# Fixture") else 1)' 2>/dev/null; then
        printf '%s\n' "$venv/bin/python"
        return 0
    fi
    rm -rf "$venv"
    mkdir -p "$STATE_DIR"
    if "$base" -m venv "$venv" >&2 \
        && "$venv/bin/python" -m pip install --disable-pip-version-check --quiet \
            packaging poetry-core markdown-it-py mdit-py-plugins readme-renderer[md] >&2 \
        && "$venv/bin/python" -c 'import mdit_py_plugins, readme_renderer.markdown as _m; raise SystemExit(0 if _m.render("# Fixture") else 1)' 2>/dev/null; then
        printf '%s\n' "$venv/bin/python"
        return 0
    fi
    rm -rf "$venv"
    echo "ERROR: could not provision the candidate smoke interpreter from $base (needs packaging, poetry-core, markdown-it-py, mdit-py-plugins and readme-renderer[md])." >&2
    return 1
}

testimony_base() {
    # TESTIMONY_BASE_REF when set; otherwise every commit that will reach
    # main, a superset of what one push checks.  Resolved to a commit SHA, so
    # a recorded replay checks the same range from a fresh shell.
    local ref="${TESTIMONY_BASE_REF:-}"
    if [ -z "$ref" ]; then
        if git rev-parse --verify -q origin/main >/dev/null; then
            ref=origin/main
        else
            ref=HEAD^
        fi
    fi
    git rev-parse --verify -q "$ref^{commit}" 2>/dev/null || printf '%s\n' "$ref"
}

step_static() {
    # No PostgreSQL: the static stage never uses it, and a provisioning
    # failure must not hide a lint failure.  Hosted CI always lints the
    # rendered frontend, so a missing Node.js or pnpm fails here instead of
    # skipping.  check_ci_locally.sh calls this run PARTIAL; the summary below
    # is what decides the pass.
    _QS_REQUIRE_FRONTEND_LINT=1 scripts/check_ci_locally.sh --only install,static
}
step_database() {
    restricted scripts/check_ci_locally.sh --only coverage,integration
}
step_backups() {
    # The standalone hosted backups-validation job.  A local run offers only
    # the restricted profile, which maps the backups database to the
    # restricted role (hosted uses its own backups profile).
    restricted env PYTHONPATH="quickscale_modules/backups:quickscale_modules/backups/src" \
        poetry run pytest quickscale_modules/backups/tests -q --no-cov \
        -p pytest_django --ds=tests.settings
}
step_testimony() {
    local base count
    base="$(testimony_base)"
    count="$(git rev-list --count --no-merges "$base..HEAD" 2>/dev/null || echo "?")"
    echo "Testimony range: $base..HEAD ($count non-merge commit(s))"
    if [ "$count" = "0" ]; then
        echo "⚠ Empty range: no commit is checked.  To replay a hosted run, set"
        echo "  TESTIMONY_BASE_REF to its base: the previous head SHA of a push"
        echo "  (the run's 'before'), or the base branch of a pull request."
    fi
    TESTIMONY_BASE_REF="$base" make check-commit-testimony
}
step_gate-parity() { make check-gate-parity; }
step_stale-venvs() { make check-workspace-environments; }
step_frontend-proof() { restricted make frontend-proof; }
step_module-seals() {
    # Hosted runs this on tag builds only; seals are cut at release time.
    if ! git describe --exact-match --tags HEAD >/dev/null 2>&1; then
        echo "HEAD is not a tag: skipped, as on a hosted branch build."
        return 0
    fi
    make release-check-module-seals
}
step_ui-snapshots() { restricted make ui-snapshots; }
step_unit() { restricted env UNIT_COVERAGE_REPORT_ONLY=1 make test-unit; }
step_manifest-contract() {
    poetry run pytest quickscale_cli/tests/test_module_manifest_contract.py -q
}
step_isolation() { make isolation-conformance; }
step_bypassrls() { make test-bypassrls; }
step_e2e() {
    # Hosted CI fails when Playwright cannot install or launch Chromium, so the
    # local run must not skip the browser tests either.
    _QS_REQUIRE_BROWSER=1 make test-e2e
}
step_build-smoke() {
    local work python py status
    work="$(mktemp -d "${TMPDIR:-/tmp}/qs-ci-github-build.XXXXXX")" || return 1
    CLEANUP_DIRS+=("$work")
    status=0
    {
        py="$(project_python)" \
            && require_candidate_render_python "$py" \
            && copy_tree "$work/tree" \
            && "$ROOT/scripts/ci_build_candidate.sh" --root "$work/tree" --python "$py" \
            && python="$(smoke_python)" \
            && PYTHON="$python" \
                _QS_CANDIDATE_DIST_DIR="$work/tree/dist" \
                _QS_CANDIDATE_MANIFEST="$work/tree/release-candidate.json" \
                make smoke-install
    } || status=$?
    cleanup
    return "$status"
}
step_docker-build() {
    local work image py status
    work="$(mktemp -d "${TMPDIR:-/tmp}/qs-ci-github-docker.XXXXXX")" || return 1
    image="qs-ci-github-docker:$(basename "$work" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9\n' '-')"
    CLEANUP_DIRS+=("$work")
    CLEANUP_IMAGES+=("$image")
    status=0
    {
        py="$(project_python)" \
            && copy_tree "$work/tree" \
            && scripts/ci_docker_build_test.sh --root "$ROOT" --python "$py" \
                --build-root "$work/tree" --work-dir "$work/run" --image "$image"
    } || status=$?
    cleanup
    return "$status"
}

is_lane() {
    local name="$1" lane
    for lane in "${LANES[@]}"; do
        [ "$lane" = "$name" ] && return 0
    done
    return 1
}

run_lane() {
    # make ci's lanes record their own focused failures.  A hosted step's
    # nested make targets must not record (`_QS_RETRY=1` suppresses child
    # recording, as `make retry` does): the driver writes the step's one
    # record.
    case "$1" in
        static | database) "step_$1" ;;
        *) _QS_RETRY=1 "step_$1" ;;
    esac
}

lane_trace_stages() {
    # The check_ci_locally.sh stages a lane runs, in order.
    case "$1" in
        static) printf '%s\n' install static ;;
        database) printf '%s\n' coverage integration ;;
    esac
}

lane_stages() {
    # Every record stage a lane owns.
    case "$1" in
        static) printf '%s\n' install static ci-static ;;
        database) printf '%s\n' coverage integration ci-database ;;
        unit) printf '%s\n' unit hosted-unit ;;
        e2e) printf '%s\n' e2e hosted-e2e ;;
        *) printf '%s\n' "hosted-$1" ;;
    esac
}

lane_record_stage() {
    case "$1" in
        static | database) echo "ci-$1" ;;
        *) echo "hosted-$1" ;;
    esac
}

replay_command() {
    case "$1" in
        testimony)
            printf 'TESTIMONY_BASE_REF=%q scripts/ci_github.sh --step testimony\n' \
                "$(testimony_base)"
            ;;
        *) printf 'scripts/ci_github.sh --step %s\n' "$1" ;;
    esac
}

lane_stage_args() {
    local stage
    while IFS= read -r stage; do
        printf '%s\n' --stage "$stage"
    done < <(lane_stages "$1")
}

snapshot_records() {
    # Keep the records the lane starts from, so an interrupt restores them.
    LANE_SNAPSHOT="$(mktemp "${TMPDIR:-/tmp}/qs-ci-github-records.XXXXXX")" || return 1
    LANE_HAD_RECORD=false
    if [ -f "$RECORD_PATH" ]; then
        cp "$RECORD_PATH" "$LANE_SNAPSHOT" || return 1
        LANE_HAD_RECORD=true
    fi
}

restore_records() {
    [ -n "$LANE_SNAPSHOT" ] || return 0
    if [ "$LANE_HAD_RECORD" = true ]; then
        cp "$LANE_SNAPSHOT" "$RECORD_PATH" \
            || echo "ERROR: could not restore the saved failures; the snapshot is kept at $LANE_SNAPSHOT." >&2
    else
        rm -f "$RECORD_PATH"
    fi
    if [ "$LANE_HAD_RECORD" != true ] || cmp -s "$LANE_SNAPSHOT" "$RECORD_PATH"; then
        rm -f "$LANE_SNAPSHOT"
    fi
    LANE_SNAPSHOT=""
}

drop_snapshot() {
    [ -n "$LANE_SNAPSHOT" ] && rm -f "$LANE_SNAPSHOT"
    LANE_SNAPSHOT=""
}

settle_records() {
    # After a definitive result: a green lane clears its records; a red lane
    # drops what an earlier run left and, when it recorded nothing itself,
    # records its own replay.
    local name="$1" status="$2" lane_started="$3" args stage recorded
    mapfile -t args < <(lane_stage_args "$name")
    if [ "$status" -eq 0 ]; then
        "${RECORDER[@]}" forget "${args[@]}" || true
        return 0
    fi
    "${RECORDER[@]}" forget "${args[@]}" --recorded-before "$lane_started" || true
    recorded="$("${RECORDER[@]}" stages 2>/dev/null)"
    while IFS= read -r stage; do
        if grep -qxF -- "$stage" <<< "$recorded"; then
            return 0
        fi
    done < <(lane_stages "$name")
    "${RECORDER[@]}" record --stage "$(lane_record_stage "$name")" \
        --fallback "$(replay_command "$name")" --fallback-only >/dev/null || true
}

refuse_scoped_run() {
    local name scoped=()
    for name in "${SCOPE_VARIABLES[@]}"; do
        # A command-line assignment to an outer make reaches every nested make
        # through MAKEFLAGS even when the variable is not exported.
        if [ -n "${!name:-}" ] || [[ " ${MAKEFLAGS:-} " =~ [[:space:]]${name}= ]]; then
            scoped+=("$name")
        fi
    done
    [ "${#scoped[@]}" -eq 0 ] && return 0
    echo "ERROR: make ci-github is always a full run; it refuses ${scoped[*]}." >&2
    echo "       Re-run one failed part with 'make retry', or use make ci ONLY=<stage>." >&2
    exit 2
}

preflight() {
    # Warn where the local toolchain differs from the versions verify.yml pins.
    local want have
    want="$(grep -m1 -oP 'python-version: "\K[^"]+' "$WORKFLOW")"
    have="$(poetry run python -c 'import platform; print(platform.python_version())' 2>/dev/null)"
    [ "$want" = "$have" ] || echo "⚠ Python ${have:-missing} locally; hosted CI pins $want."
    want="$(grep -m1 -A3 'snok/install-poetry' "$WORKFLOW" | grep -oP 'version: \K\S+')"
    have="$(poetry --version 2>/dev/null | grep -oP '[0-9]+(\.[0-9]+)+')"
    [ "$want" = "$have" ] || echo "⚠ Poetry ${have:-missing} locally; hosted CI pins $want."
    want="$(grep -m1 -oP 'node-version: "\K[^"]+' "$WORKFLOW")"
    have="$(node --version 2>/dev/null | tr -d v)"
    [ "$want" = "$have" ] || echo "⚠ Node.js ${have:-missing} locally; hosted CI pins $want."
    want="$(grep -m1 -A2 'pnpm/action-setup' "$WORKFLOW" | grep -oP 'version: \K\S+')"
    have="$(pnpm --version 2>/dev/null)"
    [ "$want" = "$have" ] || echo "⚠ pnpm ${have:-missing} locally; hosted CI pins $want."
}

# Make uses PYTHON as a command prefix (for example `poetry run python`),
# while several scripts invoked below require an executable path in PYTHON.
# Resolve the configured launcher once, export its interpreter path, and drop
# the command-line PYTHON assignment from MAKEFLAGS so nested makes inherit it.
sanitize_makeflags_python() {
    local flags="${MAKEFLAGS:-}" out="" token="" char index=0
    local length=${#flags}
    while [ "$index" -lt "$length" ]; do
        char="${flags:index:1}"
        if [ "$char" = "\\" ] && [ $((index + 1)) -lt "$length" ]; then
            token+="${flags:index:2}"
            index=$((index + 2))
            continue
        fi
        if [ "$char" = " " ] || [ "$char" = $'\t' ]; then
            if [ -n "$token" ]; then
                case "$token" in
                    PYTHON=*) ;;
                    *) out+="${out:+ }$token" ;;
                esac
                token=""
            fi
            index=$((index + 1))
            continue
        fi
        token+="$char"
        index=$((index + 1))
    done
    if [ -n "$token" ]; then
        case "$token" in
            PYTHON=*) ;;
            *) out+="${out:+ }$token" ;;
        esac
    fi
    MAKEFLAGS="$out"
    export MAKEFLAGS
}

normalize_python_launcher() {
    if [ -z "${PYTHON:-}" ]; then
        return 0
    fi
    local -a command
    read -r -a command <<< "$PYTHON"
    local resolved
    if [ "${#command[@]}" -eq 0 ] \
        || ! resolved="$("${command[@]}" -c 'import sys; print(sys.executable)' 2>/dev/null)" \
        || [ -z "$resolved" ] || [ ! -x "$resolved" ]; then
        echo "ERROR: PYTHON launcher cannot resolve an interpreter: $PYTHON" >&2
        return 1
    fi
    export PYTHON="$resolved"
    sanitize_makeflags_python
}

select_lanes() {
    # Tests narrow the run through _QS_CI_GITHUB_LANES.  Each name must be a
    # lane and appear once, and any selection other than every lane in order
    # reports itself as partial.  The release mode refuses that selector
    # outright: it is a full-run entrypoint, and a narrowed selection could
    # reach the publish-only seal lane the release set excludes.
    if [ "$RUN_MODE" = release ] && [ -n "${_QS_CI_GITHUB_LANES:-}" ]; then
        echo "ERROR: make check-release is always a full run; it refuses _QS_CI_GITHUB_LANES lane narrowing." >&2
        exit 2
    fi
    local name seen=" "
    if [ -z "${_QS_CI_GITHUB_LANES:-}" ]; then
        if [ "$RUN_MODE" = release ]; then
            SELECTED_LANES=("${RELEASE_LANES[@]}")
        else
            SELECTED_LANES=("${LANES[@]}")
        fi
        return 0
    fi
    read -r -a SELECTED_LANES <<< "$_QS_CI_GITHUB_LANES"
    for name in "${SELECTED_LANES[@]}"; do
        if ! is_lane "$name"; then
            echo "Unknown lane in _QS_CI_GITHUB_LANES: $name (see scripts/ci_github.sh --list)" >&2
            exit 2
        fi
        if [[ "$seen" == *" $name "* ]]; then
            echo "Lane named twice in _QS_CI_GITHUB_LANES: $name" >&2
            exit 2
        fi
        seen+="$name "
    done
}

case "${1:-}" in
    --list)
        printf '%s\n' "${LANES[@]}"
        exit 0
        ;;
    --release-list)
        printf '%s\n' "${RELEASE_LANES[@]}"
        exit 0
        ;;
    --release)
        RUN_MODE=release
        EXPECTED_LANES=("${RELEASE_LANES[@]}")
        ;;
    --step)
        name="${2:-}"
        if ! is_lane "$name"; then
            echo "Unknown step: ${name:-<none>} (see scripts/ci_github.sh --list)" >&2
            exit 2
        fi
        refuse_scoped_run
        normalize_python_launcher || exit 2
        run_lane "$name"
        exit $?
        ;;
    "") ;;
    *)
        echo "Usage: $0 [--list | --release-list | --release | --step NAME]" >&2
        exit 2
        ;;
esac

refuse_scoped_run
select_lanes
normalize_python_launcher || exit 2
started=$(date +%s)
preflight
if [ "$RUN_MODE" = release ]; then
    scripts/version_tool.sh check || {
        echo "ERROR: VERSION parity check failed." >&2
        exit 1
    }
fi

declare -a RESULTS=()
failed=0
for name in "${SELECTED_LANES[@]}"; do
    echo ""
    case "$name" in
        static) echo "━━━ lane: static (make ci's install and static stages, no PostgreSQL) ━━━" ;;
        database) echo "━━━ lane: database (make ci's coverage and integration stages) ━━━" ;;
        *) echo "━━━ hosted step: $name ━━━" ;;
    esac
    recording=false
    if [ "${_QS_RETRY:-}" != "1" ]; then
        recording=true
        snapshot_records || { echo "ERROR: cannot snapshot the saved failures." >&2; exit 2; }
    fi
    trace="$(mktemp "${TMPDIR:-/tmp}/qs-ci-github-stages.XXXXXX")" || exit 2
    CLEANUP_DIRS+=("$trace")
    lane_started=$(date +%s)
    _QS_CI_STAGE_TRACE="$trace" run_lane "$name"
    status=$?
    elapsed=$(( $(date +%s) - lane_started ))
    if [ "$status" -ge 128 ]; then
        echo "Interrupted during $name (exit $status)." >&2
        restore_records
        exit "$status"
    fi
    if [ "$recording" = true ]; then
        settle_records "$name" "$status" "$lane_started"
        drop_snapshot
    fi
    if [ "$status" -eq 0 ]; then
        RESULTS+=("✓ $name (${elapsed}s)")
        continue
    fi
    failed=1
    line="✗ $name (${elapsed}s, exit $status)"
    skipped=()
    while IFS= read -r stage; do
        grep -qx "$stage" "$trace" 2>/dev/null || skipped+=("$stage")
    done < <(lane_trace_stages "$name")
    [ "${#skipped[@]}" -eq 0 ] || line+=" — not reached after the failure: ${skipped[*]}"
    RESULTS+=("$line")
done

echo ""
if [ "$RUN_MODE" = release ]; then
    echo "━━━ make check-release summary ($(( ($(date +%s) - started) / 60 )) min) ━━━"
else
    echo "━━━ make ci-github summary ($(( ($(date +%s) - started) / 60 )) min) ━━━"
fi
printf '%s\n' "${RESULTS[@]}"
if [ "$failed" -ne 0 ]; then
    echo ""
    echo "Fix, then run 'make retry' (re-runs only what failed; 'make retry-show' lists it)."
    if [ "$RUN_MODE" = release ]; then
        echo "Finish with one full 'make check-release' on the final tree."
    else
        echo "Finish with one full 'make ci-github' on the final tree."
    fi
    exit 1
fi
echo ""
if [ "${SELECTED_LANES[*]}" != "${EXPECTED_LANES[*]}" ]; then
    echo "⚠ PARTIAL run (lanes: ${SELECTED_LANES[*]}): not a full pass."
    exit 0
fi
echo "All local checks passed. Push to the release branch and confirm the hosted run."
