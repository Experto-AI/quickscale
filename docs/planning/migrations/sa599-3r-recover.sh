#!/usr/bin/env bash
# Finish an interrupted SA599 (3r) recipient promotion in place.
#
# Ticket-scoped recovery helper: it is deleted with the v0.90 migration records.
# It applies the pinned carry parts beside this script to a recipient whose
# promotion/apply completed (the last commit is an "Add module:" commit) but
# whose report, prompt, or manual carry is missing. It never regenerates the
# recipient and never reads or writes the donor.
#
# Usage: sa599-3r-recover.sh <recipient> [backup-dir]
set -euo pipefail

RECIPIENT="${1:?usage: sa599-3r-recover.sh <recipient> [backup-dir]}"
BACKUP="${2:-/tmp/sa599-3r-recovery-$(date +%Y%m%d%H%M%S)}"
PARTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ ! -d "${RECIPIENT}/.git" ]; then
	echo "not a git checkout: ${RECIPIENT}" >&2
	exit 2
fi
if ! git -C "${RECIPIENT}" log -1 --format=%s | grep -q '^Add module:'; then
	echo "recipient HEAD is not an apply commit (expected 'Add module: ...')" >&2
	exit 3
fi

mkdir -p "${BACKUP}"
: >"${BACKUP}/carry.patch"
for part in "${PARTS_DIR}"/sa599-3r-carry.part*.patch.gz; do
	gunzip -c "${part}" >>"${BACKUP}/carry.patch"
done

# An interrupted run may have staged the whole carry already; do not reset it.
if git -C "${RECIPIENT}" apply --reverse --check --cached --binary \
	"${BACKUP}/carry.patch" 2>/dev/null; then
	echo "the pinned carry is already applied to the index; leaving the tree unchanged"
	echo "next: cd ${RECIPIENT} && poetry install && make check && make test-e2e"
	exit 0
fi

echo "backing up the partial state to ${BACKUP}"
git -C "${RECIPIENT}" diff HEAD >"${BACKUP}/tracked.diff"
git -C "${RECIPIENT}" ls-files --others --exclude-standard -z |
	tar -C "${RECIPIENT}" --null -T - -czf "${BACKUP}/untracked.tgz"

# Restore tracked files to the apply commit; the backup keeps the interrupted edits.
git -C "${RECIPIENT}" checkout HEAD -- .

# Move aside untracked files the pinned carry adds.
python3 - "${RECIPIENT}" "${BACKUP}" "${BACKUP}/carry.patch" <<'PY'
import re
import shutil
import subprocess
import sys
from pathlib import Path

recipient = Path(sys.argv[1])
backup = Path(sys.argv[2])
patch = Path(sys.argv[3])
existing_dir = backup / "existing"
moved = []
for section in re.split(r"(?=^diff --git )", patch.read_text(), flags=re.M):
    if "new file mode" not in section:
        continue
    match = re.search(r"^\+\+\+ b/(.+)$", section, re.M)
    if match is None:
        continue
    relative = match.group(1)
    target = recipient / relative
    if not target.exists():
        continue
    tracked = subprocess.run(
        ["git", "-C", str(recipient), "ls-files", "--error-unmatch", relative],
        capture_output=True,
    )
    if tracked.returncode == 0:
        print(f"refusing: carried new file is already tracked: {relative}", file=sys.stderr)
        sys.exit(4)
    destination = existing_dir / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(target), str(destination))
    moved.append(relative)
print(f"moved aside {len(moved)} colliding untracked carry additions into {existing_dir}")
PY

git -C "${RECIPIENT}" apply --index --binary --whitespace=nowarn "${BACKUP}/carry.patch"
echo "carry applied to the index and working tree; backup at ${BACKUP}"
echo "next: cd ${RECIPIENT} && poetry install && make check && make test-e2e"
