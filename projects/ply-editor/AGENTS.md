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
- `scripts/app/` — Composition root (`editor_app.py`) and filesystem paths (`paths.py`).
- `scripts/core/` — Pure Python domain layer (zero `plyunit`, `raylib`, `pyray`, or `imgui_bundle`):
  - `errors.py` (`EditorError`, `ProjectError`, `AssetError`, `MapSchemaError`), `limits.py`, `events.py`, `exclude.py`.
  - `command.py` & `history.py` — Zero-arg `Command` / `CompositeCommand` and bounded `History` with gesture coalescing (`begin_gesture` / `end_gesture`).
  - `commands/` — Concrete undoable commands for tilemaps (`map_commands.py`), regions (`region_commands.py`), assets (`asset_commands.py`), and animations (`animation_commands.py`).
  - `serialization/` — Atomic JSON I/O (`json_io.py`, lazy `__init__.py`).
  - `models/` — Pure dataclasses/enums (`document.py`, `map_document.py`, `asset_document.py`, `animation_document.py`, `project.py`, `settings.py`, `ui.py`, `workspace.py`, `file_tree_types.py`, `scan_types.py`, `tab_actions.py`, `texture_params.py`, `color.py`).
- `scripts/services/` — Flat services/adapters (keep flat for small/simple modules; use `plyunit.ServiceUnit` only when lifecycle hooks like `on_detach` are needed): `map_io_service.py` (module functions `load_map_document`, `build_raw_map_dict`, `bake_and_write_map`; sole `plyunit.services.tilemap` adapter), `history_service.py`, `editor_state_service.py` (plain dataclass), `project_service.py`, `document_service.py`, `asset_service.py`, `scan_service.py`, `file_tree_service.py` (plain class), `dialog_service.py`, `job_service.py` (async physics baking on save), `play_service.py`, `clipboard_service.py` (plain class), `log_service.py`.
- `scripts/editor_nodes/` — Non-serialized viewport overlays and nodes: `viewport_provider.py`, `editor_camera.py`, `grid.py` (non-square `cell_size`), `_canvas_input.py` (shared pan/zoom/color helpers), `image_canvas.py`, `map_canvas.py` (delegating to `_map_tools.py` and `_map_render.py`), `map_chunk_cache.py`, `region_overlay.py`, `animation_canvas.py`.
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
3. `scripts/core/` must not import `plyunit`; isolate `plyunit.services.tilemap` in `scripts/services/map_io_service.py`.
4. Every `imgui.begin*()` must be paired with `end*()` in `finally` (use `imgui_ctx.py` or `theme.disabled()`).
5. Route all document mutations through `HistoryService` using explicit `Command` subclasses with gesture coalescing for drags — never add `else: doc.mark_dirty()` bypass fallbacks or duplicate per-document undo stacks.
6. Explicit lookups, single-phase init, & required dependencies: never add `_resolve_*` / `_get_*` service lookup wrappers, redundant `None` checks after `one()`, two-phase `bind()` / `bind_project()` methods, or `Service | None = None` optional dependency parameters. If a class or function needs a dependency, require it explicitly in `__init__()` (or its signature).
7. Explicit signatures: never forward untyped `**kwargs`; use explicit typed parameters (typed `Unpack[TypedDict]` is fine for ImGui style helpers in `theme.py`).
8. Lazy `__getattr__` only on `__init__.py` files that actually re-export public symbols (`serialization/`, `ui/widgets/`, `ui/menus/`, `ui/screens/`).
9. Keep services flat (`*_service.py`); avoid creating registries, locator shims, or single-file subpackages for static components. Split a module only when it mixes clearly distinct large responsibilities.
10. Reuse existing helpers (`_canvas_input`, `text_utils.elide_text`, `text_utils.set_tooltip`, `register_asset_to_tileset`, `imgui_ctx`).
11. `EditorApp` is the single owner of `events.APP_SAVE`.
12. Do not add defensive redundant `int()`/`bool()`/`float()` casts on values already typed as such.

## Testing Guidelines

- Place unit tests in `projects/ply-editor/tests/` (`core/`, `services/`, and UI integration tests).
- Reuse `tests/conftest.py` (`imgui_ctx`, `project_service`, `FakeTexture`, `FakeRawTexture`) and always pass `global_config_path` to `ProjectService` so `data/settings.json` is never modified by tests.
- Run `pytest`, `ruff check`, `pyrefly check` (0 errors), and `lint-imports` before finishing any change.
