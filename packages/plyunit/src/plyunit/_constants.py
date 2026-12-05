"""Shared constants for the plyunit engine."""

#: Default analog stick / trigger deadzone used by input services.
DEFAULT_DEADZONE = 0.15

# Single default capacity constant (configurable via init max_sprites).
MAX_SPRITES = 16384

# Default supported extensions for batch loading.
DEFAULT_IMAGE_EXTENSIONS = [".png", ".jpg", ".jpeg", ".bmp", ".tga"]

#: Layer IDs that have y-sorting enabled globally.
Y_SORT_LAYERS: set[int] = set()

# Text rendering & shaping defaults.
DEFAULT_TEXT_COLOR: tuple[int, int, int, int] = (255, 255, 255, 255)
DEFAULT_COLOR_KEY: tuple[int, int, int, int] = (255, 0, 255, 255)
DEFAULT_FIRST_CHAR = 32
BASE_TEMPLATE_NAME = "base"
DEFAULT_TEMPLATE_SIZE = 16
SPACING_DIVISOR = 10.0

# Tilemap defaults.
DEFAULT_RENDER_MODE = "auto"
TILE_ANCHOR = "bottom_left"
