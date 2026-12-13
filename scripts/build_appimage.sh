#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

DIST_DIR="${PROJECT_ROOT}/dist"
BINARY_PATH="${DIST_DIR}/ranarama-remake"
APPDIR="${PROJECT_ROOT}/build/Ranarama.AppDir"
CACHE_DIR="${PROJECT_ROOT}/.build-cache"
OUT_APPIMAGE="${DIST_DIR}/Ranarama-x86_64.AppImage"
INSTALL_DIR="${HOME}/Applications"

if [ ! -x "$BINARY_PATH" ]; then
    echo "[1/4] Building standalone binary first..."
    ./scripts/build_linux.sh
else
    echo "[1/4] Using existing standalone binary at ${BINARY_PATH}..."
fi

echo "[2/4] Assembling AppDir layout..."
rm -rf "$APPDIR"
mkdir -p "${APPDIR}/usr/bin"
cp "$BINARY_PATH" "${APPDIR}/usr/bin/ranarama-remake"
chmod +x "${APPDIR}/usr/bin/ranarama-remake"

cat << 'DESKTOP' > "${APPDIR}/ranarama-remake.desktop"
[Desktop Entry]
Type=Application
Name=Ranarama
Comment=1987 Arcade Dungeon Crawler Remake
Exec=ranarama-remake
Icon=ranarama-remake
Categories=Game;ArcadeGame;
Terminal=false
DESKTOP

cat << 'APPRUN' > "${APPDIR}/AppRun"
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "${0}")")"
exec "${HERE}/usr/bin/ranarama-remake" "$@"
APPRUN
chmod +x "${APPDIR}/AppRun"

# Generate a clean 256x256 pixel-art frog-sorcerer icon using the project's Pygame venv
"${PROJECT_ROOT}/.venv/bin/python" - "${APPDIR}/ranarama-remake.png" << 'PYICON'
import sys
import pygame

pygame.init()
surf = pygame.Surface((256, 256), pygame.SRCALPHA)
surf.fill((22, 26, 38, 255))
pygame.draw.rect(surf, (248, 196, 64, 255), (8, 8, 240, 240), 8)
# Sorcerer hat
pygame.draw.polygon(surf, (64, 92, 188, 255), [(128, 28), (68, 108), (188, 108)])
pygame.draw.rect(surf, (248, 196, 64, 255), (56, 102, 144, 14))
# Frog head & eyes
pygame.draw.ellipse(surf, (68, 184, 92, 255), (64, 112, 128, 96))
pygame.draw.circle(surf, (68, 184, 92, 255), (92, 114), 22)
pygame.draw.circle(surf, (68, 184, 92, 255), (164, 114), 22)
pygame.draw.circle(surf, (248, 232, 96, 255), (92, 114), 12)
pygame.draw.circle(surf, (248, 232, 96, 255), (164, 114), 12)
pygame.draw.circle(surf, (18, 20, 32, 255), (94, 114), 6)
pygame.draw.circle(surf, (18, 20, 32, 255), (166, 114), 6)
pygame.image.save(surf, sys.argv[1])
PYICON
cp "${APPDIR}/ranarama-remake.png" "${APPDIR}/.DirIcon"

echo "[3/4] Locating or fetching appimagetool..."
if command -v appimagetool >/dev/null 2>&1; then
    APPIMAGETOOL="$(command -v appimagetool)"
else
    mkdir -p "$CACHE_DIR"
    APPIMAGETOOL="${CACHE_DIR}/appimagetool-x86_64.AppImage"
    if [ ! -x "$APPIMAGETOOL" ]; then
        curl -fL "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage" -o "$APPIMAGETOOL"
        chmod +x "$APPIMAGETOOL"
    fi
fi

echo "[4/4] Packaging AppImage..."
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$APPIMAGETOOL" "$APPDIR" "$OUT_APPIMAGE"
chmod +x "$OUT_APPIMAGE"

mkdir -p "$INSTALL_DIR"
cp "$OUT_APPIMAGE" "${INSTALL_DIR}/Ranarama-x86_64.AppImage"
chmod +x "${INSTALL_DIR}/Ranarama-x86_64.AppImage"

echo "AppImage ready:"
ls -lh "$OUT_APPIMAGE" "${INSTALL_DIR}/Ranarama-x86_64.AppImage"
