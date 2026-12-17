#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
echo "[1/5] Updating v1.0.0 tag to latest master..."
git tag -fa v1.0.0 -m "Ranarama v1.0.0 public release"
git push -f origin v1.0.0
echo "[2/5] Rebuilding Linux binary and AppImage..."
rm -rf build dist
./scripts/build_linux.sh
./scripts/build_appimage.sh
sha256sum dist/Ranarama-x86_64.AppImage dist/ranarama-remake
echo "[3/5] Uploading assets to GitHub Release v1.0.0..."
if command -v gh >/dev/null 2>&1; then
  if gh release view v1.0.0 >/dev/null 2>&1; then
    gh release upload v1.0.0 dist/Ranarama-x86_64.AppImage dist/ranarama-remake --clobber
  else
    gh release create v1.0.0 dist/Ranarama-x86_64.AppImage dist/ranarama-remake --title "Ranarama v1.0.0" --notes "Initial public release of Ranarama (Linux x86_64 AppImage and standalone binary)."
  fi
else
  echo "gh CLI not found; upload dist/Ranarama-x86_64.AppImage and dist/ranarama-remake manually on GitHub."
fi
echo "[4/5] Refreshing AUR PKGBUILD checksum and .SRCINFO..."
cd packaging/aur/ranarama-remake
rm -rf src pkg ranarama-remake-1.0.0.tar.gz *.pkg.tar.*
updpkgsums
makepkg --printsrcinfo > .SRCINFO
echo "[5/5] Building and installing updated Manjaro/AUR package..."
makepkg -si
echo "Done! Run ranarama-remake to verify."
