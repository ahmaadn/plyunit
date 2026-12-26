"""Event-bus intent topic names for the editor.

The UI publishes these topics on the event bus; application and service
handlers subscribe to perform the corresponding actions.
"""

from __future__ import annotations

from typing import Final

# Application lifecycle & commands
APP_NEW_MAP: Final[str] = "app.new_map"
APP_NEW_ANIMATION: Final[str] = "app.new_animation"
APP_OPEN_MAP: Final[str] = "app.open_map"
APP_SAVE: Final[str] = "app.save"
APP_SAVE_AS: Final[str] = "app.save_as"
APP_OPEN_FOLDER_PROJECT: Final[str] = "app.open_folder_project"
APP_REFRESH_ASSETS: Final[str] = "app.refresh.assets"
APP_CLOSE_PROJECT: Final[str] = "app.close_project"
APP_TOGGLE_THEME: Final[str] = "app.toggle_theme"
APP_PLAY_TOGGLE: Final[str] = "app.play_toggle"
APP_CONSOLE_TOGGLE: Final[str] = "app.console_toggle"
MAP_ASSETS_PANEL_TOGGLE: Final[str] = "map.assets_panel_toggle"

# Edit intents
EDIT_COPY: Final[str] = "edit.copy"
EDIT_CUT: Final[str] = "edit.cut"
EDIT_PASTE: Final[str] = "edit.paste"
EDIT_DUPLICATE: Final[str] = "edit.duplicate"
EDIT_DELETE: Final[str] = "edit.delete"

# Map viewport & editor intents
MAP_FIT_REQUESTED: Final[str] = "map.fit_requested"
MAP_ZOOM_ACTUAL_REQUESTED: Final[str] = "map.zoom_actual_requested"
# payload: (tool=<MapTool>)
MAP_TOOL_CHANGED: Final[str] = "map.tool_changed"
# payload: (field=<str>, value=<bool>)
MAP_GRID_TOGGLED: Final[str] = "map.grid_toggled"
# payload: (context=<"settings"|"layer"|"tile"|"object">)
MAP_SELECTION_CHANGED: Final[str] = "map.selection_changed"
# payload: (baking=<bool>, message=<str>)
MAP_BAKE_STATUS: Final[str] = "map.bake_status"
# payload: (asset_ids=<list[str]>)
MAP_ADD_TILES_REQUESTED: Final[str] = "map.add_tiles_requested"
# payload: (world_x=<float>, world_y=<float>)
MAP_FOCUS_WORLD_POS: Final[str] = "map.focus_world_pos"

# Explorer context intents
# payload: (path=<Path>)
EXPLORER_REVEAL_REQUESTED: Final[str] = "explorer.reveal_requested"
# payload: (path=<Path>)
EXPLORER_DELETE_MAP_REQUESTED: Final[str] = "explorer.delete_map_requested"

# payload: (path=<str>)
APP_OPEN_PROJECT_BY_PATH: Final[str] = "app.open_project_by_path"

# payload: (index=<int>, rect=<tuple[float, float, float, float]>)
REGION_PICKED: Final[str] = "image_canvas.region_picked"

# payload: (path=<str | Path>)
MAP_OPEN_REQUESTED: Final[str] = "map.open_requested"

# payload: (asset_id=<str>)
ASSET_OPEN_REQUESTED: Final[str] = "asset.open_requested"

# payload: (actions=<list[TabAction]>)
TAB_ACTION_REQUEST: Final[str] = "tab_bar.action_requested"

# payload: (index=<int>)
TAB_CLOSE_CONFIRM_REQUESTED: Final[str] = "tab_bar.close_confirm_requested"

# Asset property intents
REGION_SELECTED: Final[str] = "asset_property.region_selected"
ASSET_FIT_REQUESTED: Final[str] = "asset_property.fit_request"
ASSET_ZOOM_ACTUAL_REQUESTED: Final[str] = "asset_property.zoom_actual_requested"
ASSET_GRID_CHANGE_REQUESTED: Final[str] = "asset_property.grid_change_requested"
ASSET_TEXTURE_PREVIEW_REQUESTED: Final[str] = "asset_property.texture_preview_requested"
ASSET_TEXTURE_PREVIEW_CLEARED: Final[str] = "asset_property.texture_preview_cleared"
ASSET_TEXTURE_APPLY_REQUESTED: Final[str] = "asset_property.texture_apply_requested"

# Animation editor events
ANIMATION_OPEN_REQUESTED: Final[str] = "animation.open_requested"
ANIMATION_FIT_REQUESTED: Final[str] = "animation.fit_requested"
ANIMATION_ZOOM_ACTUAL_REQUESTED: Final[str] = "animation.zoom_actual_requested"
ANIMATION_PLAY_TOGGLE: Final[str] = "animation.play_toggle"
ANIMATION_STOP: Final[str] = "animation.stop"
ANIMATION_STEP_FRAME: Final[str] = "animation.step_frame"
