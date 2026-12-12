#!/usr/bin/env bash
# Pre-tag check: run on HEAD what only a release-tag run would otherwise check.
#
# publish.yml reuses verify.yml, but a tag push differs from a branch push:
# its event has no base commit, and the module-seal check runs only there.  A
# green branch run therefore does not prove the tag run.  Read-only: this
# never creates, moves or pushes a tag.  Needs `gh` and network access.
# PENDING_PUBLISHERS confirms a new project (see check_index_projects.py).
#
# Every check runs even after one fails.  Exit 0 only when all pass.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1
PYTHON="${PYTHON:-poetry run python}"
read -r -a PY <<< "$PYTHON"

WORK="$(mktemp -d "${TMPDIR:-/tmp}/qs-release-tag-check.XXXXXX")" || exit 1
trap 'rm -rf "$WORK"' EXIT

version="$(tr -d '[:space:]' < VERSION)"
head_sha="$(git rev-parse HEAD)" || exit 1
failed=()

check() {
    local name="$1"
    shift
    echo "▶ $name"
    if "$@"; then
        echo "✓ $name"
    else
        echo "✗ $name" >&2
        failed+=("$name")
    fi
}

clean_tree() {
    local changes
    changes="$(git status --porcelain)" || return 1
    [ -z "$changes" ] && return 0
    echo "The tag would not contain these changes:" >&2
    printf '%s\n' "$changes" >&2
    return 1
}

hosted_ci_green() {
    local conclusion
    conclusion="$(gh run list --workflow ci.yml --commit "$head_sha" --limit 1 \
        --json status,conclusion --jq '.[0] | .status + "/" + .conclusion')" || return 1
    [ "$conclusion" = "completed/success" ] && return 0
    echo "Hosted CI for this commit: ${conclusion:-no run}. Push the branch and wait for green." >&2
    return 1
}

tag_event_testimony() {
    # $1 is the event's `before`: zeros for a new tag, or an object this
    # checkout lacks, as when a pushed tag is moved.
    printf '{"ref": "refs/tags/%s", "before": "%s", "after": "%s"}\n' \
        "$version" "$1" "$head_sha" > "$WORK/event.json"
    env -u TESTIMONY_BASE_REF -u GITHUB_BASE_REF GITHUB_EVENT_PATH="$WORK/event.json" \
        "${PY[@]}" scripts/check_commit_testimony.py
}

echo "Pre-tag check for $version at $head_sha"
check "Clean working tree" clean_tree
check "Green hosted CI run on this commit" hosted_ci_green
check "Version metadata matches VERSION" env PYTHON="$("${PY[@]}" -c 'import sys; print(sys.executable)')" \
    scripts/version_tool.sh check
check "Commit testimony, new-tag event" tag_event_testimony "$(printf '0%.0s' {1..40})"
check "Commit testimony, moved-tag event" tag_event_testimony "$(printf 'f%.0s' {1..40})"
check "Module seals" "${PY[@]}" scripts/check_module_seals.py
check "Projects exist on TestPyPI and PyPI" "${PY[@]}" scripts/check_index_projects.py

if [ "${#failed[@]}" -gt 0 ]; then
    echo "✗ Do not push tag $version: ${#failed[@]} check(s) failed." >&2
    printf '  - %s\n' "${failed[@]}" >&2
    exit 1
fi
echo "✓ $version is ready to tag at $head_sha"
