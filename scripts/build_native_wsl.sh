#!/usr/bin/env bash
# Cross-compile plyunit._native (Rust PyO3 abi3-py313 -> x86_64-pc-windows-msvc)
# inside WSL Debian while keeping ALL Rust build artifacts and xwin SDK cache
# under WSL $HOME/.cache/ (zero Rust artifacts on Windows disk).
#
# One-time prerequisite in WSL Debian:
#   sudo apt update && sudo apt install -y lld clang
#
# Usage (from WSL Debian):
#   cd /mnt/d/Dev/\!Project-Me/plyunit
#   ./scripts/build_native_wsl.sh
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CRATE_DIR="$REPO_ROOT/packages/plyunit-native"
OUT_DIR="$REPO_ROOT/packages/plyunit/src/plyunit"

export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$HOME/.cache/plyunit-native-target}"
export XWIN_CACHE_DIR="${XWIN_CACHE_DIR:-$HOME/.cache/plyunit-xwin}"

mkdir -p "$CARGO_TARGET_DIR" "$XWIN_CACHE_DIR" "$OUT_DIR"

for tool in lld-link clang-cl; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "ERROR: '$tool' not found in WSL."
        echo "Run once in WSL Debian:"
        echo "  sudo apt update && sudo apt install -y lld clang"
        exit 1
    fi
done

echo "==> Building plyunit._native (Rust PyO3 abi3-py313 -> x86_64-pc-windows-msvc)"
echo "    CARGO_TARGET_DIR = $CARGO_TARGET_DIR"
echo "    XWIN_CACHE_DIR   = $XWIN_CACHE_DIR"

cargo xwin build \
    --manifest-path "$CRATE_DIR/Cargo.toml" \
    --release \
    --target x86_64-pc-windows-msvc

BUILT_DLL="$CARGO_TARGET_DIR/x86_64-pc-windows-msvc/release/plyunit_native.dll"
if [ ! -f "$BUILT_DLL" ]; then
    echo "ERROR: Built DLL not found at $BUILT_DLL"
    exit 1
fi

# CRITICAL: Remove stale version-specific _native.cp313-*.pyd binaries because
# CPython 3.13 prioritizes them over the abi3 _native.pyd file.
rm -f "$OUT_DIR"/_native.*.pyd "$OUT_DIR"/_native.pyd
cp "$BUILT_DLL" "$OUT_DIR/_native.pyd"
ls -lh "$OUT_DIR/_native.pyd"
echo "==> Done! Installed -> $OUT_DIR/_native.pyd"
