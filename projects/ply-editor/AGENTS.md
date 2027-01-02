# AGENTS.md (`projects/ply-editor`)

Instructions for coding agents working in `projects/ply-editor`. Inherits root monorepo rules from `../../AGENTS.md`.

## Project Overview

`ply-editor` is a 2D **tilemap map**, asset, and animation editor built on `plyunit` (raylib renderer + Dear ImGui chrome). `packages/plyunit` has no JSON scene format — scenes and nodes are authored directly in Python code — so `ply-editor` focuses exclusively on `plyunit.nodes.tilemap` JSON maps (zero scene-editor compatibility).

## Commands

Run all commands from the monorepo root (`d:\Dev\!Project-Me\plyunit`):

- Run editor: `uv run python projects/ply-editor/main.py`
- Run tests: `uv run pytest projects/ply-editor/tests --no-cov`
- Lint: `uv run ruff check projects/ply-editor`
- Typecheck: `uv run pyrefly check projects/ply-editor`
- Architecture check (PowerShell): `$env:PYTHONPATH = "projects/ply-editor"; uv run lint-imports --no-cache projects/ply-editor/.importlinter`
- Format touched files: `uv run ruff format <file1> <file2>`

## Architecture & Module Map

Dependencies flow strictly one way (enforced by `.importlinter`):
`app -> ui -> services -> utils -> core -> engine` (and `canvases -> {services, utils, core, engine}`, zero `imgui_bundle` outside `ui/`).

- `main.py` — Sole entry point calling `scripts.app.editor_app.main()`.
- `scripts/app/` — Composition root (`editor_app.py`) and filesystem paths (`paths.py`).
- `scripts/core/` — Pure Python domain layer (zero `plyunit`, `raylib`, `pyray`, or `imgui_bundle`):
  - `errors.py` (`EditorError`, `ProjectError`, `AssetError`, `MapSchemaError`), `limits.py`, `events.py`, `exclude.py`.
  - `command.py` & `history.py` — Zero-arg `Command` / `CompositeCommand` and bounded `History` with gesture coalescing (`begin_gesture` / `end_gesture`).
  - `commands/` — Concrete undoable commands for tilemaps (`map_commands.py`), regions (`region_commands.py`), assets (`asset_commands.py`), and animations (`animation_commands.py`).
  - `serialization/` — Atomic JSON I/O (`json_io.py`, lazy `__init__.py`).
  - `models/` — Pure dataclasses/enums (`document.py`, `map_document.py`, `asset_document.py`, `animation_document.py`, `editor_state.py`, `metadatas/` [`base.py`, `animation.py`, `map.py`, `asset.py`, lazy `__init__.py`], `project.py`, `settings.py`, `ui.py`, `workspace.py`, `file_tree_types.py`, `scan_types.py`, `tab_actions.py`, `texture_params.py`, `color.py`).
- `scripts/utils/` — Non-service shared utilities (lazy `__init__.py`, zero `pyray`/`imgui_bundle`): `dialog.py` (native open/save dialogs), `file_tree.py` (`FileTree` builder), `clipboard.py` (tile-rect & object clipboard), `map_io.py` (sole `plyunit.nodes.tilemap` adapter), `viewport.py` (`ViewportProvider`, `ViewportRect`).
- `scripts/services/` — Lazy facade + package-per-service layout matching root `AGENTS.md` (`<name>/__init__.py` lazy + `service.py`): `assets/`, `documents/`, `history/`, `jobs/`, `logs/`, `metadata/`, `play/`, `project/`, `scan/`, `region_overlay/`, `editor_camera/`.
- `scripts/canvases/` — Lazy facade + package-per-canvas layout (`<name>/__init__.py` lazy + `service.py`): `map_canvas/` (with `_tools.py`, `_render.py`, `_chunk_cache.py`, `_grid.py`), `image_canvas/`, `animation_canvas/`, plus shared `_canvas_input.py`.
- `scripts/ui/` — Sole layer allowed to import `imgui_bundle` directly:
  - `framework/` — `theme.py` (includes `load_font`), `icons.py`, `layout.py`, `text_utils.py`, `metrics.py`, `imgui_ctx.py`.
  - `widgets/` — Lazy `__init__.py` facade + domain-agnostic widgets (`buttons.py`, `containers.py`, `inputs.py`, `menus.py`, `modals.py`, `text.py`, `tree.py`) + `physics_shape_editor.py` (interactive `box`/`circle`/`polygon` drag-handle editor).
  - `panels/` — `base.py` (`Panel`, `DockPanel` with zero locator shim), `explorer.py`, `tabs.py`, `status_bar.py`, `asset_properties.py`, `animation_properties.py`, `animation_timeline.py`, `map_layers.py`, `tileset_palette.py`, `map_objects.py`, `map_assets.py` (exposes `register_asset_to_tileset`), `map_inspector.py` (delegating editors to `_map_inspector_editors.py`), `asset_browser.py`, `viewport.py`, `console.py`.
  - `menus/` — Direct menu functions called explicitly from `bar.py` (`file_menu.py` incl. Rescan Folder, `edit_menu.py`, `view_menu.py`; lazy `__init__.py`).
  - `modals/` — `asset_picker.py`.
  - `screens/` — `start_screen.py`, `editor_screen.py` (direct panel construction, lazy `__init__.py`).

## Coding & Architecture Rules (Pragmatic, Zero Boilerplate)

1. Only `scripts/ui/` may directly import `imgui_bundle` (`scripts.app` uses `allow_indirect_imports = True` in `.importlinter` so it can compose `scripts.ui`).
2. `scripts/core/` and `scripts/ui/` must not import `raylib` or `pyray`.
3. `scripts/core/` must not import `plyunit`; isolate `plyunit.nodes.tilemap` in `scripts/utils/map_io.py`.
4. Every `imgui.begin*()` must be paired with `end*()` in `finally` (use `imgui_ctx.py` or `theme.disabled()`).
5. Route all document mutations through `HistoryService` using explicit `Command` subclasses with gesture coalescing for drags — never add `else: doc.mark_dirty()` bypass fallbacks or duplicate per-document undo stacks.
6. Explicit lookups, single-phase init, & required dependencies: never add `_resolve_*` / `_get_*` service lookup wrappers, redundant `None` checks after `one()`, two-phase `bind()` / `bind_project()` methods, or `Service | None = None` optional dependency parameters. If a class or function needs a dependency, require it explicitly in `__init__()` (or its signature).
7. Explicit signatures: never forward untyped `**kwargs`; use explicit typed parameters (typed `Unpack[TypedDict]` is fine for ImGui style helpers in `theme.py`).
8. Lazy `__getattr__` on package facades (`utils/`, `services/`, `services/<name>/`, `canvases/`, `canvases/<name>/`, `core/serialization/`, `ui/widgets/`, `ui/menus/`, `ui/screens/`).
9. Non-canvas `plyunit.ServiceUnit` / engine subclasses live in `scripts/services/<name>/`; viewport canvas services (`map_canvas/`, `image_canvas/`, `animation_canvas/`) live in `scripts/canvases/<name>/`; non-service utilities live in `scripts/utils/` (or `core/models/` if pure data). Avoid creating empty boilerplate files inside packages.
10. Reuse existing helpers (`_canvas_input`, `text_utils.elide_text`, `text_utils.set_tooltip`, `register_asset_to_tileset`, `imgui_ctx`).
11. `EditorApp` is the single owner of `events.APP_SAVE`.
12. Do not add defensive redundant `int()`/`bool()`/`float()` casts on values already typed as such.

## Testing Guidelines

- Place unit tests in `projects/ply-editor/tests/` (`core/`, `services/`, and UI integration tests).
- Reuse `tests/conftest.py` (`imgui_ctx`, `project_service`, `FakeTexture`, `FakeRawTexture`) and always pass `global_config_path` to `ProjectService` so `data/settings.json` is never modified by tests.
- Run `pytest`, `ruff check`, `pyrefly check` (0 errors), and `lint-imports` before finishing any change.
