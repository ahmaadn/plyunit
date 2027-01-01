#!/usr/bin/env bash
# Build plyunit._native (Rust PyO3 abi3-py313 -> native Linux _native.abi3.so)
# inside Linux/WSL while keeping Rust build artifacts under $HOME/.cache/.
#
# Usage (from Linux/WSL):
#   cd /mnt/d/Dev/\!Project-Me/plyunit
#   ./scripts/build_native_linux.sh                  # include both rapier & imgui (default)
#   ./scripts/build_native_linux.sh --rapier         # include rapier2d physics only
#   ./scripts/build_native_linux.sh --imgui          # include native ImGui GL3 renderer only
#   ./scripts/build_native_linux.sh --rapier --imgui # include both optional features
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
Usage: ./scripts/build_native_linux.sh [--rapier] [--imgui]

Builds plyunit._native.abi3.so (abi3-py313 -> native Linux) using cargo.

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

mkdir -p "$CARGO_TARGET_DIR" "$OUT_DIR"

for tool in cargo cc; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "ERROR: '$tool' not found." >&2
        echo "Install Rust (https://rustup.rs) and a C compiler (e.g. build-essential)." >&2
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

echo "==> Building plyunit._native [$FEATURE_LABEL] -> native Linux (.abi3.so)"
echo "    CARGO_TARGET_DIR = $CARGO_TARGET_DIR"

cargo build \
    --manifest-path "$CRATE_DIR/Cargo.toml" \
    --release \
    "${CARGO_FEATURES[@]}"

BUILT_SO="$CARGO_TARGET_DIR/release/libplyunit_native.so"
if [ ! -f "$BUILT_SO" ]; then
    echo "ERROR: Built .so not found at $BUILT_SO" >&2
    exit 1
fi

# Remove stale Linux native binaries so CPython 3.13 loads the new abi3 binary.
rm -f "$OUT_DIR"/_native.cpython-*.so "$OUT_DIR"/_native.abi3.so "$OUT_DIR"/_native.so
cp "$BUILT_SO" "$OUT_DIR/_native.abi3.so"
ls -lh "$OUT_DIR/_native.abi3.so"
echo "==> Done! Installed -> $OUT_DIR/_native.abi3.so ($FEATURE_LABEL)"
