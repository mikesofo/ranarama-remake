#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

VERSION="1.1.2"
TAG="v${VERSION}"
DIST_DIR="${PROJECT_ROOT}/dist"
NOTES_FILE="${DIST_DIR}/itch-release-notes-${VERSION}.md"

echo "[1/5] Staging and committing v${VERSION} release changes..."
git add -A
# Keep local build/cache scratch out of the release commit if tracked/present
git reset -q -- pygbag-build build-flatpak flatpak-repo .flatpak-builder .build-venv .build-cache 2>/dev/null || true

if ! git diff --cached --quiet; then
    git commit -m "Release ${TAG}: GeneralUser-GS metal audio, footsteps, itch web & Flatpak"
else
    echo "[info] No staged changes to commit."
fi

if git rev-parse -q --verify "refs/tags/${TAG}" >/dev/null; then
    echo "[info] Tag ${TAG} already exists; keeping existing tag."
else
    git tag -a "${TAG}" -m "Ranarama ${TAG}"
    echo "[ok] Created tag ${TAG}"
fi

echo "[2/5] Building Linux binary and AppImage for ${TAG}..."
./scripts/build_linux.sh
./scripts/build_appimage.sh

APPIMAGE_SRC="${DIST_DIR}/Ranarama-x86_64.AppImage"
APPIMAGE_VER="${DIST_DIR}/Ranarama-${VERSION}-x86_64.AppImage"
if [ -f "$APPIMAGE_SRC" ]; then
    cp -f "$APPIMAGE_SRC" "$APPIMAGE_VER"
    chmod +x "$APPIMAGE_VER"
fi

echo "[3/5] Verifying expected dist artifacts..."
for f in \
    "${DIST_DIR}/ranarama-remake-${VERSION}-itch-web.zip" \
    "${DIST_DIR}/ranarama-remake-${VERSION}.flatpak" \
    "$APPIMAGE_VER"
do
    if [ -f "$f" ]; then
        ls -lh "$f"
    else
        echo "[warn] Missing expected artifact: $f"
    fi
done

echo "[4/5] Computing SHA-256 checksums..."
mkdir -p "$DIST_DIR"
(
    cd "$DIST_DIR"
    sha256sum \
        "ranarama-remake-${VERSION}-itch-web.zip" \
        "ranarama-remake-${VERSION}.flatpak" \
        "Ranarama-${VERSION}-x86_64.AppImage" \
        2>/dev/null || true
) | tee "${DIST_DIR}/SHA256SUMS-${VERSION}.txt"

echo "[5/5] Writing itch.io release notes to ${NOTES_FILE}..."
cat <<NOTES > "$NOTES_FILE"
Ranarama ${TAG}

What is new:
- Heavier EPIC METAL soundtrack tracks re-rendered offline via FluidSynth + GeneralUser-GS.sf2 with stereo tube-style saturation and cabinet EQ.
- Stride-paced footstep sound effects in gameplay (muted against walls and room transitions).
- Updated assets/audio/manifest.json checksums and v${VERSION} package metadata.

Downloads & hosting:
- Web (itch.io HTML5): dist/ranarama-remake-${VERSION}-itch-web.zip (1280 x 720 viewport, fullscreen enabled).
- Linux Flatpak: dist/ranarama-remake-${VERSION}.flatpak
  Install: flatpak install --user --reinstall ranarama-remake-${VERSION}.flatpak
  Run: flatpak run io.github.mikesofo.ranarama
- Linux AppImage: dist/Ranarama-${VERSION}-x86_64.AppImage
NOTES

echo ""
cat "$NOTES_FILE"
