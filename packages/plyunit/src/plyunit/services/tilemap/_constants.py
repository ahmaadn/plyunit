"""Internal constants and static configuration values for tilemap."""

from __future__ import annotations

from plyunit._constants import DEFAULT_RENDER_MODE as DEFAULT_RENDER_MODE

MAP_TYPE_ORTHOGONAL: str = "orthogonal"
"""The only supported ``map_type``. The isometric format is not yet implemented."""

LAYER_WORLD: int = 100
"""Z-layer constant for all tiles rendered to the world."""

LAYER_BAKED_BASE: int = -1000
"""Default z-layer for the baked base layer (``layer_id == "1"``)."""
