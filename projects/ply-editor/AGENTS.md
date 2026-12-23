# AGENTS.md (`projects/ply-editor`)

Instructions for coding agents working in `projects/ply-editor`. Inherits root monorepo rules from `../../AGENTS.md`.

## Project Overview

`ply-editor` is a 2D **tilemap map**, asset, and animation editor built on `plyunit` (raylib renderer + Dear ImGui chrome). `packages/plyunit` has no JSON scene format — scenes and nodes are authored directly in Python code — so `ply-editor` focuses exclusively on `plyunit.services.tilemap` JSON maps (zero scene-editor compatibility).

## Commands

Run all commands from the monorepo root (`d:\Dev\!Project-Me\plyunit`):

- Run editor: `uv run python projects/ply-editor/scripts/main.py`
- Run tests: `uv run pytest projects/ply-editor/tests --no-cov`
- Lint: `uv run ruff check projects/ply-editor`
- Typecheck: `uv run pyrefly check projects/ply-editor`
- Architecture check (PowerShell): `$env:PYTHONPATH = "projects/ply-editor"; uv run lint-imports --no-cache projects/ply-editor/.importlinter`
- Format touched files: `uv run ruff format <file1> <file2>`

## Architecture & Module Map

Dependencies flow strictly one way (enforced by `.importlinter`):
`app -> ui -> services -> core -> engine` (and `editor_nodes -> {core, services, engine}`, zero `imgui_bundle`).

- `scripts/main.py` — Sole entry point calling `scripts.app.editor_app.main()`.
- `scripts/app/` — Composition root (`editor_app.py`), decorator registration (`registration.py`), and filesystem paths (`paths.py`).
- `scripts/core/` — Pure Python domain layer (zero `plyunit`, `raylib`, `pyray`, or `imgui_bundle`):
  - `engine_port.py` (`ServiceLocator`), `errors.py` (`EditorError`, `ProjectError`, `AssetError`, `MapSchemaError`), `limits.py`, `events.py`, `exclude.py`.
  - `command.py` & `history.py` — Zero-arg `Command` / `CompositeCommand` and bounded `History` with gesture coalescing (`begin_gesture` / `end_gesture`).
  - `commands/` — Concrete undoable commands for tilemaps (`map_commands.py`), regions (`region_commands.py`), assets (`asset_commands.py`), and animations (`animation_commands.py`).
  - `serialization/` — Atomic JSON I/O (`json_io.py`).
  - `models/` — Pure dataclasses/enums (`document.py`, `map_document.py`, `asset_document.py`, `animation_document.py`, `project.py`, `settings.py`, `ui.py`, `workspace.py`, `file_tree_types.py`, `scan_types.py`, `tab_actions.py`, `texture_params.py`, `color.py`).
- `scripts/services/` — `plyunit.ServiceUnit` adapters: `map_io_service.py` (sole `plyunit.services.tilemap` adapter), `history_service.py`, `editor_state_service.py`, `workspace_service.py`, `project_service.py`, `document_service.py`, `asset_service.py`, `scan_service.py`, `file_tree_service.py`, `dialog_service.py`, `job_service.py` (async physics baking on save), `play_service.py`, `clipboard_service.py` (tile-rect & object clipboard), `log_service.py`.
- `scripts/editor_nodes/` — Non-serialized viewport overlays and nodes: `viewport_provider.py`, `editor_camera.py`, `grid.py` (non-square `cell_size`), `image_canvas.py`, `map_canvas.py` (Paint/Erase/Fill/Rect/Eyedropper/Marquee/Object tools), `region_overlay.py`, `animation_canvas.py`.
- `scripts/ui/` — ImGui-only presentation layer:
  - `framework/` — `theme.py`, `icons.py`, `layout.py`, `text_utils.py`, `metrics.py`, `imgui_ctx.py`, `registry.py`.
  - `widgets/` — Domain-agnostic reusable widgets + `physics_shape_editor.py` (interactive `box`/`circle`/`polygon` drag-handle editor).
  - `panels/` — `explorer.py`, `tabs.py`, `status_bar.py`, `asset_properties.py`, `animation_properties.py`, `animation_timeline.py`, `map_layers.py`, `tileset_palette.py`, `map_objects.py`, `map_inspector.py`, `asset_browser.py`, `viewport.py`, `console.py` (the last 7 registered via `@register_panel`).
  - `menus/` — Ordered menu registry + `bar.py`, `file_menu.py`, `edit_menu.py`, `view_menu.py`, `assets_menu.py` (registered via `@register_menu`).
  - `modals/` — `asset_picker.py`.
  - `screens/` — `start_screen.py`, `editor_screen.py`.

## Coding & Architecture Rules

1. Only `scripts/ui/` may import `imgui_bundle`.
2. `scripts/core/` and `scripts/ui/` must not import `raylib` or `pyray`.
3. `scripts/core/` must not import `plyunit`; isolate `plyunit.services.tilemap` in `scripts/services/map_io_service.py`.
4. Every `imgui.begin*()` must be paired with `end*()` in `finally` (use `scripts/ui/framework/imgui_ctx.py`).
5. Route data mutations through `HistoryService` using explicit `Command` subclasses with gesture coalescing for drags.
6. Pass `global_config_path` explicitly when testing `ProjectService` so `data/settings.json` is never modified by tests.
7. Never look up `@Assets` or global units inside draw loops; inject services explicitly at construction or `bind()`.
8. `EditorApp` is the single owner of `events.APP_SAVE`.
9. Never forward `**kwargs` to another call; use explicit typed parameters.

## Testing Guidelines

- Place unit tests in `projects/ply-editor/tests/` (`core/`, `services/`, and UI integration tests).
- Run `uv run pytest projects/ply-editor/tests --no-cov` before finishing any change.
