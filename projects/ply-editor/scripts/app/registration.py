"""Side-effect imports that register decorator-based drawers and registries.

Future panels (``hierarchy``, ``inspector``, ``asset_browser``, ``viewport``,
``console``) and ``edit_menu`` are intentionally NOT registered into the active
editor screen so the visible UI stays identical.
"""

from __future__ import annotations

from scripts.ui.inspectors import (
    components as _components,  # noqa: F401
    fields as _fields,  # noqa: F401
)


def register_editor_extensions() -> None:
    """Trigger registration of inspector drawers (idempotent)."""
