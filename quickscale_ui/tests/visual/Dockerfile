# Pinned image for the QuickScale UI kit PNG lane.
# Build through scripts/ui_snapshots.sh; it passes the image reference from
# pinned_image.txt and the Playwright version derived from that tag.
ARG BASE_IMAGE
FROM ${BASE_IMAGE}

ARG BASE_IMAGE
ARG PLAYWRIGHT_VERSION

ENV PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

# Pillow performs the pixel comparison; the Playwright package is pinned to the
# same version as the image tag so a bump rebuilds both together.
RUN python3 -m pip install --no-cache-dir \
        "playwright==${PLAYWRIGHT_VERSION}" \
        "pillow==13.0.0"

# The lane refuses to capture outside this marker, so host fonts and
# rasterisation can never produce a committed reference.
RUN printf '%s\n' "${BASE_IMAGE}" > /etc/qs-ui-snapshots-image

WORKDIR /repo
