# ply-editor

Desktop project explorer, 2D **tilemap map** editor, and asset/spritesheet/animation editor built on `plyunit` (raylib + Dear ImGui).

## Quick Start

**Prerequisites:** Python `>=3.13`, [`uv`](https://docs.astral.sh/uv/), and the monorepo dependencies synced from the repository root (`uv sync`).

Run from the monorepo root:

```bash
uv run python projects/ply-editor/scripts/main.py
```

On first launch, open any folder via **Open Folder...** (or `File > ...`). `ply-editor` creates a `.ply-editor/` directory inside that folder, scans assets in a background thread, and remembers the project for the next launch.

## Capabilities

- **Tilemap Map Editor (`version = "2.0"`):**
  - Full editing for `settings` (including non-square `tile_size: [w, h]`, `chunk_size`, `encoding` = `base64_zlib` / `csv` / `array`, `background_color`), `tilesets`, `layers` (`visible`, `opacity`, `z_offset`, `physics_enabled`, `y_sort_enabled`, `render_mode`), `objects` (with typed key-value properties), `chunks`, and pre-baked `baked_physics`.
  - Tools: **Paint (`B`)**, **Erase (`E`)**, **Fill (`G`)**, **Rect (`R`)**, **Eyedropper (`I`)**, **Marquee Select (`M`)**, **Select/Move Object (`V`)**, plus tile-rect & object copy/cut/paste/duplicate (`Ctrl+C`/`X`/`V`/`D`, `Del`).
  - Interactive **Tile Physics Shape Editor** with draggable handles for `box`, `circle`, and `polygon` shapes directly over the tile preview, plus `layer`, `mask`, `is_one_way`, `friction`, `restitution`.
  - Asynchronous physics baking on save via `JobService` with live status indicator.
- **One-pass project scanner** (`os.scandir`) with configurable global and per-project folder excludes (`.ply-editor` and `.git` are always excluded).
- **VS Code-style Explorer** with search filtering, "editor files only" toggle, file-kind icons, **Reveal in File Explorer**, and **Delete Map** confirmation.
- **Image & Spritesheet Inspector** with pan/zoom canvas, grid overlay settings, region selection/renaming/deletion, texture preview, and atomic JSON sidecar persistence.
- **Animation Timeline & Inspector** with clip/frame editing, onion skin, and playback preview.
- **Light & dark themes** and persistent window/layout state.

## Configuration Files on Disk

| File | Purpose |
| :--- | :--- |
| `projects/ply-editor/data/settings.json` | Global editor settings: recent projects, theme, and global scan exclude patterns. |
| `<project>/.ply-editor/project.json` | Per-project metadata, map defaults, and exclude overrides. |
| `<project>/.ply-editor/editor.json` | Per-project UI state (active camera, grid toggles, sidebar widths, last opened file). |

All config writes use atomic replacement; corrupt files fall back to defaults.

## Development & Checks

Run from the monorepo root:

```bash
# Headless unit tests
uv run pytest projects/ply-editor/tests --no-cov

# Lint and typecheck
uv run ruff check projects/ply-editor
uv run pyrefly check projects/ply-editor
```

For architecture details, module boundaries, and coding conventions, see [AGENTS.md](./AGENTS.md).
