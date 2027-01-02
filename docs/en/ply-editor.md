# ply-editor guide

`ply-editor` (`projects/ply-editor/`) is the desktop editor for `plyunit`. It lets you browse a game project folder, edit orthogonal `plyunit.nodes.tilemap` JSON maps (`version = "2.0"`), configure image and spritesheet regions, and edit animations.

`plyunit` has no JSON scene format (scenes and nodes are written in Python), so `ply-editor` handles tilemap maps, assets, and animations. It does not edit Python scenes.

## 1. Prerequisites and launch

You need Python `>=3.13`, `uv`, and the monorepo dependencies synced from the repository root (`uv sync`).

Run the editor from the monorepo root:

```bash
uv run python projects/ply-editor/main.py
```

You can also use the task runner shortcuts from the root `Makefile` or `justfile`:

```bash
make editor
# or
just editor
```

On the first run, the start screen asks you to open a project folder. Selecting a folder creates a `.ply-editor/` directory inside it, scans files in a background thread (`os.scandir`), and saves the folder path as `last_project` in `projects/ply-editor/data/settings.json` so the next launch reopens it automatically.

## 2. Interface layout

The main window has five regions:

- Top menu bar with `File`, `Edit`, and `View` menus, the active project name, a `Play` / `Stop` button that runs the project's `main.py` in a child process, and a dark/light theme toggle.
- Left sidebar with six tabs: `Explorer`, `Layers`, `Tileset Palette`, `Objects`, `Assets`, and `Settings`.
- Center tab bar and 2D viewport showing the active map, image, or animation document.
- Right sidebar that switches based on the active document (`MapInspectorPanel` for maps, `AnimationProperties` for animations, and `AssetProperties` for images/assets).
- Bottom drawer for the `AnimationTimeline` (when an animation is open), the `MapAssetsPanel` (when a map is open and enabled in `View`), and the `Console` log panel.

To switch what is visible, open the `View` menu. For map documents, `View` also toggles `Tile Grid`, `Chunk Grid`, `Origin Axes`, `Collision Overlay`, `Objects Overlay`, and `Map Assets Panel`, plus `Fit Map` and `Zoom 100%`.

## 3. Working with a project

### Opening and rescanning folders

Use `File > Open Folder...` to pick a game folder. When files change on disk outside the editor, click the refresh icon in `Explorer` or choose `File > Rescan Folder`.

### Explorer panel

`Explorer` shows the scanned project tree. You can filter by name in the search box, toggle `Editor files only` to hide files other than images, maps, and configs, reveal a file in the OS file manager, or delete a map file with a confirmation dialog.

### Running the project

Click `Play` in the top-right menu bar to run the active project's `main.py` via `PlayService`. Standard output and standard error stream into the `Console` panel (`View > Console`). Click `Stop` to terminate the child process, or check the status bar for the exit code when it finishes.

## 4. Editing tilemap maps

Create a map with `File > New Map` (`Ctrl+N`) or open an existing JSON file with `File > Open Map...` or by clicking it in `Explorer`. Maps use the `plyunit.nodes.tilemap` schema (`version = "2.0"`) described in [tilemap-system.md](tilemap-system.md) and [configuration-schemas.md](configuration-schemas.md#tilemap-and-tileset-configuration).

### Map tools

Select a tool from the viewport toolbar or press its shortcut while no text input or popup is active:

| Key | Tool | Purpose |
| --- | --- | --- |
| `B` | Paint | Stamp the active GID onto cells (right-click drag erases) |
| `E` | Erase | Clear cells to GID `0` |
| `G` | Fill | Flood-fill connected matching cells on the active layer |
| `R` | Rect | Fill a dragged rectangle of cells |
| `I` | Eyedropper | Pick the GID under the cursor |
| `M` | Marquee select | Select a rectangle of tiles for copy, cut, paste, duplicate, or delete |
| `V` | Select/move object | Select and drag objects on the map |

Pan the map viewport with the middle mouse button or `Space` + left drag. Scroll the mouse wheel to zoom. Press `F` to fit the map in the viewport or `1` to zoom to 100%.

### Layers, tilesets, and objects

Use the left sidebar tabs to manage map contents:

- `Layers` controls layer order, active layer, visibility (`visible`), `opacity`, `z_offset`, `physics_enabled`, `y_sort_enabled`, and `render_mode` (`"auto"`, `"baked"`, `"tiles"`).
- `Tileset Palette` picks the active tile GID to paint.
- `Objects` lists map objects and lets you focus the camera on them.
- `Assets` in the left sidebar browses scanned project assets; `Map Assets Panel` in the bottom drawer registers image textures into the map's tileset.

All edits route through `HistoryService`, so drag strokes coalesce into a single undoable step (`Ctrl+Z` / `Ctrl+Y` or `Ctrl+Shift+Z`).

### Per-tile physics shapes

In the right sidebar inspector for a tile with physics data, `PhysicsShapeEditor` draws the tile preview with interactive handles:

- `box`: drag any of the 8 corner or edge handles to resize, drag inside to move the offset, or click `Full Tile` to snap to the cell bounds.
- `circle`: drag the center handle for `offset` and the perimeter handle for `radius`.
- `polygon`: drag vertex handles, click empty space to append a vertex, or right-click a vertex to remove it (at least 3 vertices remain). The editor warns on concave or self-intersecting polygons.

Each drag commits one `SetTilePhysicsCommand` on mouse release. You can also set `layer`, `mask`, `is_one_way`, `friction`, and `restitution`. Saving a map runs physics baking asynchronously through `JobService` and updates the status bar.

### Empty chunks

In the `Settings` tab of the left sidebar, you can toggle automatic clearing of empty chunks or manually remove empty chunks from the active map.

## 5. Editing images and spritesheets

Click an image file in `Explorer` to open it in `ImageCanvas`:

- Scroll to zoom, and pan with the middle mouse button or `Space` + left drag.
- Use `Fit` and `1:1` in the viewport toolbar to frame the texture or reset zoom.
- Edit grid overlay settings, spritesheet regions (select, rename, delete), and live texture properties in the right sidebar (`AssetProperties`). Changes persist atomically to the asset's JSON sidecar.

## 6. Editing animations

Create an animation with `File > New Animation...` or open an existing animation file from `Explorer`.

- The center `AnimationCanvas` previews the active clip with optional onion skinning (`Onion Skin` toggle in the viewport toolbar).
- The bottom `AnimationTimeline` displays proportional frame blocks where you can add, duplicate, reorder, delete, and adjust frame durations.
- The right sidebar (`AnimationProperties`) edits clip properties and frame metadata.
- Pan the animation canvas with the middle mouse button or `Alt` + left drag (`Space` plays and pauses here instead of panning).

## 7. Keyboard shortcuts

| Shortcut | Context | Action |
| --- | --- | --- |
| `Ctrl+S` | Global (when viewport/app has focus) | Save active document |
| `Ctrl+Shift+S` | Global | Save As |
| `Ctrl+N` | Global | New Map |
| `Ctrl+Z` | Global | Undo |
| `Ctrl+Y` or `Ctrl+Shift+Z` | Global | Redo |
| `Ctrl+C` / `Ctrl+X` / `Ctrl+V` | Map | Copy, cut, paste selected tiles or objects |
| `Ctrl+D` / `Del` | Map | Duplicate or delete selected tiles or objects |
| `F` / `1` | Map | Fit map / Zoom 100% |
| `B`, `E`, `G`, `R`, `I`, `M`, `V` | Map | Switch map tool |
| `Space` + drag, or middle drag | Map, Image | Pan viewport |
| `Alt` + drag, or middle drag | Animation | Pan viewport |
| `Space` | Animation | Play or pause |
| `Left` / `Right` | Animation | Step one frame backward or forward |
| `F` / `Del` | Animation | Fit animation / Delete selected frame |
| Mouse wheel | All viewports | Zoom in or out |

Menu labels currently display `F5` (`File > Rescan Folder`), `Ctrl+B` (`View > Left Sidebar`), and `Ctrl+J` (`View > Right Sidebar`), though those three key bindings are not yet wired to keyboard handlers. Use the menu items or the refresh button in `Explorer` for those actions.

## 8. Configuration files

| File | Scope | Contents |
| --- | --- | --- |
| `projects/ply-editor/data/settings.json` | Global | Recent projects, `last_project`, window size/maximized state, `theme`, global `exclude_folders`, and UI font/spacing/color settings |
| `<project>/.ply-editor/project.json` | Per project | Project metadata, map defaults, and exclude overrides |
| `<project>/.ply-editor/editor.json` | Per project | Project-wide UI state such as `explorer_relevant_only`, `panels`, `sidebar`, `open_list`, and `last_open` (per-map state lives in `metadata/maps/`) |
| `<project>/.ply-editor/metadata/<kind>/<relative-path>[.json]` | Per project | Editor-only per-file state managed by `MetadataService` (never read by game runtime), using a shared envelope (`schema_version`, `kind`, `target`, `data`). Non-JSON targets append `.json` (for example `hero.png.json`), while `.json` targets keep their filename (`hand.json`, `world.json`). Supports `animations/` (`asset_grids`), `maps/` (`camera`, `grid`, `active_layer`, `active_tool`, `snap_enabled`, `physics_snap_px`, `selected_tileset_gid`, `inspector_context`, `layer_ui`, `map_assets_visible`, `map_assets_thumb_size`), and `assets/` (`camera`, `grid`, `show_grid`, `show_region_labels`, `selected_region_name`). Discrete changes save immediately; camera pan/zoom debounces and flushes on tab switch, save, close, and unload |

In the animation timeline, clicking `+ Add Frames...` opens the asset picker with two actions: `Add Selected (N)` to append chosen assets as-is, and `Grid Frames...` (enabled when exactly 1 asset or region is selected) to slice cells into explicit per-frame `source_rect` entries without creating asset regions. The Frame Inspector also provides a `Grid...` button beside `Override source_rect` to pick a single cell for the selected frame.

All config writes use atomic file replacement. Corrupt config files fall back to defaults. The scanner always excludes `.ply-editor` and `.git` alongside any patterns configured in `exclude_folders`.

## 9. Checks for contributors

Run these commands from the monorepo root before committing changes inside `projects/ply-editor/`:

```bash
uv run pytest projects/ply-editor/tests --no-cov
uv run ruff check projects/ply-editor
uv run pyrefly check projects/ply-editor
PYTHONPATH=projects/ply-editor uv run lint-imports --no-cache projects/ply-editor/.importlinter
```

The same suite is available via `make editor-check` or `just editor-check`. Architecture rules and coding conventions for the editor live in `projects/ply-editor/AGENTS.md`.
