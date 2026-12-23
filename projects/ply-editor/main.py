"""ply-editor sole entry point.

Run from the monorepo root:

    uv run python projects/ply-editor/main.py

Or from ``projects/ply-editor``:

    uv run python main.py
"""

from __future__ import annotations

import sys
from pathlib import Path

_EDITOR_ROOT = Path(__file__).resolve().parent
if str(_EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(_EDITOR_ROOT))

from scripts.app.editor_app import main  # noqa: E402

if __name__ == "__main__":
    main()
