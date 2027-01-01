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
#   ./scripts/build_native_wsl.sh                  # include both rapier & imgui (default)
#   ./scripts/build_native_wsl.sh --rapier         # include rapier2d physics only
#   ./scripts/build_native_wsl.sh --imgui          # include native ImGui GL3 renderer only
#   ./scripts/build_native_wsl.sh --rapier --imgui # include both optional features
set -euo pipefail

ENABLE_RAPIER=0
ENABLE_IMGUI=0
HAS_FEATURE_FLAG=0
for arg in "$@"; do
    case "$arg" in
        --rapier)
            ENABLE_RAPIER=1
            HAS_FEATURE_FLAG=1
            ;;
        --imgui)
            ENABLE_IMGUI=1
            HAS_FEATURE_FLAG=1
            ;;
        -h|--help)
            cat <<'EOF'
Usage: ./scripts/build_native_wsl.sh [--rapier] [--imgui]

Cross-compiles plyunit._native.pyd (abi3-py313 -> x86_64-pc-windows-msvc)
inside WSL Debian using cargo-xwin.

With no feature flags, both 'rapier' and 'imgui' are included by default.
When one or more flags are passed, only the specified features are built.

Options:
  --rapier   Compile with Cargo feature 'rapier' (adds plyunit._native.physics
             backed by rapier2d with parallel + simd8).
  --imgui    Compile with Cargo feature 'imgui' (adds plyunit._native.imgui
             native OpenGL 3.3 renderer for Dear ImGui).
EOF
            exit 0
            ;;
        *)
            echo "ERROR: unknown argument '$arg' (use --rapier, --imgui, or --help)" >&2
            exit 2
            ;;
    esac
done

if [ "$HAS_FEATURE_FLAG" -eq 0 ]; then
    ENABLE_RAPIER=1
    ENABLE_IMGUI=1
fi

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

FEATURES_LIST=()
LABELS_LIST=()
if [ "$ENABLE_RAPIER" -eq 1 ]; then
    FEATURES_LIST+=("rapier")
    LABELS_LIST+=("rapier")
fi
if [ "$ENABLE_IMGUI" -eq 1 ]; then
    FEATURES_LIST+=("imgui")
    LABELS_LIST+=("imgui")
fi

CARGO_FEATURES=()
FEATURE_LABEL="core"
if [ "${#FEATURES_LIST[@]}" -gt 0 ]; then
    JOINED_FEATURES="$(IFS=,; echo "${FEATURES_LIST[*]}")"
    CARGO_FEATURES=(--features "$JOINED_FEATURES")
    FEATURE_LABEL="core + ${LABELS_LIST[*]}"
fi

echo "==> Building plyunit._native [$FEATURE_LABEL] -> x86_64-pc-windows-msvc"
echo "    CARGO_TARGET_DIR = $CARGO_TARGET_DIR"
echo "    XWIN_CACHE_DIR   = $XWIN_CACHE_DIR"

cargo xwin build \
    --manifest-path "$CRATE_DIR/Cargo.toml" \
    --release \
    --target x86_64-pc-windows-msvc \
    "${CARGO_FEATURES[@]}"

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
echo "==> Done! Installed -> $OUT_DIR/_native.pyd ($FEATURE_LABEL)"
