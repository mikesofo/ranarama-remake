#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

BUILD_VENV="${PROJECT_ROOT}/.build-venv"
DIST_DIR="${PROJECT_ROOT}/dist"
BINARY_PATH="${DIST_DIR}/ranarama-remake"

echo "[1/5] Checking Python 3.12+ environment..."
PYTHON_BIN="${PYTHON_BIN:-python3}"
"$PYTHON_BIN" -c 'import sys; assert sys.version_info >= (3, 12), f"Python 3.12+ required, got {sys.version}"'

echo "[2/5] Preparing isolated build venv at ${BUILD_VENV}..."
if [ ! -d "$BUILD_VENV" ]; then
    "$PYTHON_BIN" -m venv "$BUILD_VENV"
fi
# shellcheck disable=SC1091
source "${BUILD_VENV}/bin/activate"

python -m pip install --upgrade pip wheel >/dev/null
python -m pip install -e . "pyinstaller>=6.10.0" >/dev/null

echo "[3/5] Cleaning previous build artifacts..."
rm -rf "${PROJECT_ROOT}/build" "${DIST_DIR}/ranarama-remake" "${DIST_DIR}/Ranarama-x86_64.AppImage"

echo "[4/5] Building standalone Linux ELF executable..."
pyinstaller --clean --noconfirm "${PROJECT_ROOT}/ranarama.spec"

chmod +x "$BINARY_PATH"

echo "[5/5] Verifying standalone binary via headless smoke test..."
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy "$BINARY_PATH" --headless-smoke --seed 1987

echo "Build succeeded: ${BINARY_PATH}"
ls -lh "$BINARY_PATH"
