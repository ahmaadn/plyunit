"""Event-bus intent topic names for the editor.

The thin UI publishes these topics on the event bus; the application
layer (`EditorApp`) subscribes handlers that perform the action. Each
name is a plain string constant that doubles as the bus topic.
"""

from typing import Final

APP_NEW_MAP: Final = "app.new_map"
APP_NEW_ANIMATION: Final = "app.new_animation"
APP_OPEN_MAP: Final = "app.open_map"
APP_SAVE: Final = "app.save"
APP_SAVE_AS: Final = "app.save_as"
APP_OPEN_FOLDER_PROJECT: Final = "app.open_folder_project"
APP_REFRESH_ASSETS: Final = "app.refresh.assets"
APP_CLOSE_PROJECT: Final = "app.close_project"
APP_TOGGLE_THEME: Final = "app.toggle_theme"

# payload parameter (``path=<str>``).
APP_OPEN_PROJECT_BY_PATH: Final = "app.open_project_by_path"
"""Open a project by an absolute folder path."""

# payload parameter (``id=<int>``, ``rect=<tuple[int, int, int, int]>``).
REGION_PICKED = "image_canvas.region_picked"
"""A region was picked on the image canvas."""

# payload parameter (``path=<str | Path>``).
MAP_OPEN_REQUESTED = "map.open_requested"
"""Request to open a map document."""

# payload parameter (``asset_id=<str>``).
ASSET_OPEN_REQUESTED = "asset.open_requested"
"""Request to open an asset document."""

# payload parameter (``asset_id=<list[ActionTab]>``).
TAB_ACTION_REQUEST = "tab_bar.action_requested"
"""A tab-bar action was requested."""

# payload parameter (``index=<int>``).
TAB_CLOSE_CONFIRM_REQUESTED: Final = "tab_bar.close_confirm_requested"
"""Request confirmation before closing a dirty tab."""


ASSET_CHANGED = "asset_property.change"
REGION_SELECTED = "asset_property.region_selected"
ASSET_FIT_REQUESTED = "asset_property.fit_request"
ASSET_ZOOM_ACTUAL_REQUESTED = "asset_property.zoom_actual_requested"
ASSET_GRID_CHANGE_REQUESTED = "asset_property.grid_change_requested"
ASSET_TEXTURE_PREVIEW_REQUESTED = "asset_property.texture_preview_requested"
ASSET_TEXTURE_PREVIEW_CLEARED = "asset_property.texture_preview_cleared"
ASSET_TEXTURE_APPLY_REQUESTED = "asset_property.texture_apply_requested"

# Animation editor events
ANIMATION_OPEN_REQUESTED: Final = "animation.open_requested"
ANIMATION_FIT_REQUESTED: Final = "animation.fit_requested"
ANIMATION_ZOOM_ACTUAL_REQUESTED: Final = "animation.zoom_actual_requested"
ANIMATION_PLAY_TOGGLE: Final = "animation.play_toggle"
ANIMATION_STOP: Final = "animation.stop"
ANIMATION_STEP_FRAME: Final = "animation.step_frame"
