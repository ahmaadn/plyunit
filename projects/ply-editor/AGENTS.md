# AGENTS.md (`projects/ply-editor`)

Instructions for coding agents working in `projects/ply-editor`. Inherits root monorepo rules from `../../AGENTS.md`.

## Project Overview

`ply-editor` is a 2D map and asset editor built on `plyunit` (raylib renderer + Dear ImGui chrome). It provides project folder scanning, an image/spritesheet asset index, a VS Code-style file explorer, tabbed documents, an asset properties inspector, and an animation timeline/inspector.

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
  - `engine_port.py` (`ServiceLocator`, `NodePort`, `EditorNodePort`, `SceneAccess`, `EditorSceneAccess`), `node_ref.py`, `errors.py`, `limits.py`, `events.py`, `exclude.py`, `schema.py`.
  - `command.py` & `history.py` — `Command` / `CompositeCommand` and bounded `History` with gesture coalescing (`begin_gesture` / `end_gesture`).
  - `commands/` — Concrete undoable commands for scene nodes, components, regions, assets, and animations.
  - `serialization/` — Atomic JSON I/O, `scene_codec.py`, and versioned migrations (`versioning.py`).
  - `models/` — Pure dataclasses/enums (`document.py`, `map_document.py`, `scene_components.py`, `asset_document.py`, `animation_document.py`, `project.py`, `settings.py`, `ui.py`, `workspace.py`, `file_tree_types.py`, `scan_types.py`, `tab_actions.py`, `texture_params.py`, `color.py`).
- `scripts/services/` — `plyunit.ServiceUnit` adapters: `scene_gateway.py`, `history_service.py`, `selection_service.py`, `editor_state_service.py`, `workspace_service.py`, `project_service.py`, `document_service.py`, `asset_service.py`, `scan_service.py`, `file_tree_service.py`, `dialog_service.py`, `job_service.py`, `play_service.py`, `clipboard_service.py`, `log_service.py`.
- `scripts/editor_nodes/` — Non-serialized viewport overlays and nodes: `viewport_provider.py`, `editor_camera.py`, `grid.py`, `image_canvas.py`, `map_canvas.py`, `region_overlay.py`, `animation_canvas.py`, `gizmos/`.
- `scripts/ui/` — ImGui-only presentation layer:
  - `framework/` — `theme.py`, `icons.py`, `layout.py`, `text_utils.py`, `metrics.py`, `imgui_ctx.py`, `registry.py`.
  - `widgets/` — Domain-agnostic reusable widgets (local lazy loader, zero `plyunit._lazy`).
  - `inspectors/` — Schema-driven field and component drawers with gesture coalescing.
  - `panels/` — `explorer.py`, `tabs.py`, `status_bar.py`, `asset_properties.py`, `animation_properties.py`, `animation_timeline.py`, `hierarchy.py`, `inspector.py`, `asset_browser.py`, `viewport.py`, `console.py` (the last 5 registered via `@register_panel`).
  - `menus/` — Ordered menu registry + `bar.py`, `file_menu.py`, `edit_menu.py`, `view_menu.py`, `assets_menu.py` (registered via `@register_menu`).
  - `modals/` — `asset_picker.py`.
  - `screens/` — `start_screen.py`, `editor_screen.py`.

## Coding & Architecture Rules

1. Only `scripts/ui/` may import `imgui_bundle`.
2. `scripts/core/` and `scripts/ui/` must not import `raylib` or `pyray`.
3. Every `imgui.begin*()` must be paired with `end*()` in `finally` (use `scripts/ui/framework/imgui_ctx.py`).
4. Route data mutations through `HistoryService` using explicit `Command` subclasses with gesture coalescing for drags.
5. Pass `global_config_path` explicitly when testing `ProjectService` so `data/settings.json` is never modified by tests.
6. Never look up `@Assets` or global units inside draw loops; inject services explicitly at construction or `bind_services()`.
7. `EditorApp` is the single owner of `events.APP_SAVE`.
8. Never forward `**kwargs` to another call; use explicit typed parameters.

## Testing Guidelines

- Place unit tests in `projects/ply-editor/tests/` (`core/`, `services/`, and UI integration tests).
- Run `uv run pytest projects/ply-editor/tests --no-cov` before finishing any change.
