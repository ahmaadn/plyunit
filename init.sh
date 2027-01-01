#!/usr/bin/env bash
# Bootstrap shortcut: install plyunit-cli globally, then run `plyunit-cli init`.
#
# Usage:
#   ./init.sh                # install plyunit-cli + setup + verify
#   ./init.sh --shapes       # ...and run `examples/cli.py --shapes`
#   ./init.sh --list         # ...and list available examples
set -euo pipefail
cd "$(dirname "$0")"

echo "==> Installing plyunit-cli (uv tool install --editable packages/plyunit-cli)"
uv tool install --editable packages/plyunit-cli --force

if command -v plyunit-cli >/dev/null 2>&1; then
    exec plyunit-cli init "$@"
fi

echo "==> Note: plyunit-cli is not on PATH yet (restart shell or run 'uv tool update-shell')."
exec uv run plyunit-cli init "$@"
