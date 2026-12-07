"""Shared internal constants for the plyunit engine."""

# Single default capacity constant (configurable via init max_sprites).
MAX_SPRITES = 16384

#: Layer IDs that have y-sorting enabled globally.
Y_SORT_LAYERS: set[int] = set()

SPACING_DIVISOR = 10.0
