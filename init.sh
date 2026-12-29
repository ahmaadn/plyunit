#!/usr/bin/env bash
# Bootstrap the plyunit workspace after cloning: sync Python deps and verify
# the install (including the WSL-built Rust plyunit._native extension).
#
# Usage:
#   ./init.sh                # setup + verify, print how to run examples
#   ./init.sh --shapes       # setup + verify + run `examples/cli.py --shapes`
#   ./init.sh --list         # setup + verify + list available examples
set -euo pipefail
cd "$(dirname "$0")"

echo "==> Configuring git hooks (.githooks)"
if git rev-parse --git-dir >/dev/null 2>&1; then
    git config core.hooksPath .githooks
fi

echo "==> Syncing workspace (uv sync)"
uv sync

if ! uv run --no-sync python -c "import plyunit._native" 2>/dev/null; then
    echo "==> WARNING: plyunit._native.pyd is missing."
    echo "    Build it inside WSL Debian (zero Rust artifacts on Windows):"
    echo "      sudo apt update && sudo apt install -y lld clang   # one-time"
    echo "      ./scripts/build_native_wsl.sh"
fi

echo "==> Verifying install"
./verify.sh

if [ "$#" -gt 0 ]; then
    echo "==> Running example: $*"
    exec uv run python examples/cli.py "$@"
fi

echo ""
echo "Workspace ready. Next steps:"
echo "  uv run python examples/cli.py --list          # list examples"
echo "  uv run python examples/cli.py --shapes        # run an example"
echo "  ./new_project.sh my_project                   # scaffold a project in projects/"
