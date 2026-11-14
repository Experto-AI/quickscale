#!/usr/bin/env bash
# Run the QuickScale UI kit's pinned-Chromium PNG snapshot lanes.
#
# Usage:
#   scripts/ui_snapshots.sh check    # compare committed references
#   scripts/ui_snapshots.sh update   # rewrite references inside the pinned image
#
# Both modes render the kit fixture and the generated theme pages on the host
# (Django needs the Poetry environment), then capture and compare inside the
# image pinned in quickscale_ui/tests/visual/pinned_image.txt.  Host Chromium
# never writes a reference.  The same run also checks partial-vs-island parity
# for the kit React components an island reuses.

set -euo pipefail

MODE="${1:-check}"
case "$MODE" in
	check | update) ;;
	*)
		echo "Usage: $0 [check|update]" >&2
		exit 2
		;;
esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PIN_FILE="$ROOT/quickscale_ui/tests/visual/pinned_image.txt"
DOCKERFILE="$ROOT/quickscale_ui/tests/visual/Dockerfile"
SPIKE_DIR="$ROOT/quickscale_ui/spike"
ASSETS_CSS="$SPIKE_DIR/dist/spike.css"
ASSETS_JS="$SPIKE_DIR/dist/kit.js"
FAILURE_DIR="$ROOT/.quickscale/ui-snapshots-failures"

if ! command -v docker >/dev/null 2>&1; then
	echo "❌ Docker is required for the pinned kit and generated-page PNG lanes." >&2
	exit 1
fi
if ! command -v poetry >/dev/null 2>&1; then
	echo "❌ Poetry is required to render the kit snapshot fixture." >&2
	exit 1
fi

PINNED_IMAGE="$(awk '!/^[[:space:]]*#/ && NF {print $1; exit}' "$PIN_FILE")"
if [ -z "$PINNED_IMAGE" ]; then
	echo "❌ No pinned Playwright image in $PIN_FILE." >&2
	exit 1
fi
PLAYWRIGHT_VERSION="$(printf '%s' "$PINNED_IMAGE" | sed -n 's/.*:v\([0-9][0-9.]*\)-.*/\1/p')"
if [ -z "$PLAYWRIGHT_VERSION" ]; then
	echo "❌ Cannot derive a Playwright version from $PINNED_IMAGE." >&2
	exit 1
fi

echo "📦 Building the kit scratch assets from current sources..."
poetry run python "$ROOT/scripts/ui_snapshot_assets.py" "$SPIKE_DIR"

TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/qs-kit-png.XXXXXX")"
cleanup() {
	rm -rf "$TMP_DIR"
}
trap cleanup EXIT

echo "🖼️  Rendering the kit snapshot fixture..."
poetry run python "$ROOT/quickscale_ui/tests/render_kit_snapshot_page.py" \
	"$TMP_DIR/kit_snapshots.html"

echo "🖼️  Rendering the generated theme pages..."
poetry run python "$ROOT/quickscale_ui/tests/render_theme_snapshot_pages.py" \
	"$TMP_DIR/theme"

IMAGE_TAG="quickscale-ui-snapshots:v${PLAYWRIGHT_VERSION}"
echo "🐳 Building $IMAGE_TAG from $PINNED_IMAGE..."
docker build \
	--build-arg "BASE_IMAGE=$PINNED_IMAGE" \
	--build-arg "PLAYWRIGHT_VERSION=$PLAYWRIGHT_VERSION" \
	-t "$IMAGE_TAG" \
	-f "$DOCKERFILE" \
	"$ROOT/quickscale_ui/tests/visual"

rm -rf "$FAILURE_DIR"
mkdir -p "$FAILURE_DIR"
MODE_FLAG=(--mode "$MODE")
echo "🎯 Running the pinned kit PNG lane ($MODE)..."
docker run --rm \
	--user "$(id -u):$(id -g)" \
	-e HOME=/tmp \
	-e PYTHONPATH=/repo/quickscale_ui \
	-v "$ROOT:/repo" \
	-v "$TMP_DIR:/fixture:ro" \
	-w /repo \
	"$IMAGE_TAG" \
	python3 -m tests.visual.capture \
	--html /fixture/kit_snapshots.html \
	--assets-css /repo/quickscale_ui/spike/dist/spike.css \
	--assets-js /repo/quickscale_ui/spike/dist/kit.js \
	--snapshots-dir /repo/quickscale_ui/tests/snapshots \
	--pinned-image-file /repo/quickscale_ui/tests/visual/pinned_image.txt \
	--failure-dir /repo/.quickscale/ui-snapshots-failures \
	"${MODE_FLAG[@]}"

echo "🎯 Running the pinned generated-page PNG lane ($MODE)..."
docker run --rm \
	--user "$(id -u):$(id -g)" \
	-e HOME=/tmp \
	-e PYTHONPATH=/repo/quickscale_ui \
	-v "$ROOT:/repo" \
	-v "$TMP_DIR:/fixture:ro" \
	-w /repo \
	"$IMAGE_TAG" \
	python3 -m tests.visual.capture_pages \
	--pages-dir /fixture/theme/pages \
	--css /fixture/theme/theme.css \
	--snapshots-dir /repo/quickscale_ui/tests/snapshots/pages \
	--pinned-image-file /repo/quickscale_ui/tests/visual/pinned_image.txt \
	--failure-dir /repo/.quickscale/ui-snapshots-failures \
	"${MODE_FLAG[@]}"

if [ -z "$(find "$FAILURE_DIR" -type f -print -quit 2>/dev/null)" ]; then
	rmdir "$FAILURE_DIR" 2>/dev/null || true
fi

echo "🧪 Checking the PNG lane's host-side guards..."
_QS_REQUIRE_PARITY=1 poetry run pytest \
	"$ROOT/quickscale_ui/tests/test_kit_png_snapshots.py" \
	"$ROOT/quickscale_ui/tests/test_theme_page_snapshots.py" \
	"$ROOT/quickscale_ui/tests/test_kit_island_parity.py" \
	-q
