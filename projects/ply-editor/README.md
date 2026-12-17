# ply-editor

Desktop project explorer and 2D asset/spritesheet editor built on `plyunit` (raylib + Dear ImGui).

> [!NOTE]
> **Status:** Active development. Project scanning, asset indexing, image/spritesheet inspection, and sidecar saving work today; map creation/editing and *Save As* are not implemented yet.

## Quick Start

**Prerequisites:** Python `>=3.13`, [`uv`](https://docs.astral.sh/uv/), and the monorepo dependencies synced from the repository root (`uv sync`).

Run from the monorepo root:

```bash
uv run python projects/ply-editor/main.py
```

On first launch, open any folder via **Open Folder...** (or `File > ...`). `ply-editor` creates a `.ply-editor/` directory inside that folder, scans assets in a background thread, and remembers the project for the next launch.

## Capabilities & Scope

**Available now:**
- **One-pass project scanner** (`os.scandir`) with configurable global and per-project folder excludes (`.ply-editor` and `.git` are always excluded).
- **VS Code-style Explorer** with search filtering, "editor files only" toggle, and file-kind icons.
- **Image & Spritesheet Inspector** with pan/zoom canvas, grid overlay settings, region selection/renaming/deletion, texture preview, and atomic JSON sidecar persistence.
- **Light & dark themes** and persistent window/layout state.

**Not yet implemented:**
- Map document creation and tilemap editing (`APP_NEW_MAP`, `APP_OPEN_MAP`).
- *Save As* (`APP_SAVE_AS`) and multi-tab bulk actions (*Close Others*, *Close All*).

## Configuration Files on Disk

| File | Purpose |
| :--- | :--- |
| `projects/ply-editor/data/settings.json` | Global editor settings: recent projects, theme, and global scan exclude patterns. |
| `<project>/.ply-editor/project.json` | Per-project metadata and exclude overrides. |
| `<project>/.ply-editor/editor.json` | Per-project UI state (active camera, sidebar widths, last opened file). |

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
