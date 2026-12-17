# AGENTS.md (`projects/ply-editor`)

Instructions for coding agents working in `projects/ply-editor`. Inherits root monorepo rules from `../../AGENTS.md`.

## Project Overview

`ply-editor` is a 2D map and asset editor built on `plyunit` (raylib renderer + Dear ImGui chrome). It provides project folder scanning, an image/spritesheet asset index, a VS Code-style file explorer, tabbed documents, and an asset properties inspector.

## Commands

Run all commands from the monorepo root (`d:\Dev\!Project-Me\plyunit`):

- Run editor: `uv run python projects/ply-editor/main.py`
- Run tests: `uv run pytest projects/ply-editor/tests --no-cov`
- Lint: `uv run ruff check projects/ply-editor`
- Typecheck: `uv run pyrefly check projects/ply-editor`
- Format touched files: `uv run ruff format <file1> <file2>`

## Architecture & Module Map

Dependencies flow one way: `ui -> app -> services -> state / core`.

- `main.py` — Window/font bootstrap and app launch.
- `app.py` (`EditorApp`) — Composition root, frame loop (`update`, `_draw_ui`), and event-bus intent handlers. Owns `StartScreen` and `EditorScreen` directly.
- `scripts/app/context.py` (`Context`) — Single owner of global/project/editor configs, `.ply-editor/` scaffold, `open_project()`, `close_project()`, and `save()`.
- `scripts/app/events.py` — Event-bus topic constants.
- `scripts/core/exclude.py` — Pure exclude-rule glob matching and merging (no I/O, no ImGui).
- `scripts/services/scan.py` & `scan_worker.py` — `os.scandir` project walker (`ScanEntry`, `ScanResult`, `scan_project`) and background `ScanWorker` whose `poll()` returns `ScanResult | None`.
- `scripts/services/assets.py` (`Assets`) — Asset index and texture/sidecar loader populated from `ScanResult`.
- `scripts/services/file_tree.py` (`FileTree`, `FileKind`, `FileEntry`, `DirEntry`) — Explorer tree built from `ScanResult` with an explicit `resolve_asset_id` callback.
- `scripts/services/main_content.py` (`MainContent`, `ImageCanvas`) — `MainContent` owns tab lifecycle, document open/save, and camera sync; `ImageCanvas` handles viewport input and rendering for the active `ImageDocument`.
- `scripts/state/` — Pure state dataclasses (`document.py` owns the single `CameraState`, `workspace.py`, `project.py`, `settings.py`, `ui.py`).
- `scripts/ui/` — ImGui panels (`Panel(ctx, bus)`), `DockLayout`, `MainMenuBar`, `StartScreen`, `EditorScreen`, and widgets.

## Coding & Architecture Rules

### 1. Explicit over Implicit
- **Explicit construction**: Pass dependencies as arguments (`Panel(ctx, bus)`, `FileTree.build(..., resolve_asset_id=...)`). Never hide `plyunit.units` lookups inside `__new__` or constructors just to save a parameter.
- **Direct unit lookups**: When querying `plyunit` units inside a service, use `self.one("@Name")` with a type annotation directly. Do not write `_resolve_*` / `_get_*` wrapper methods or redundant `None` checks after `one()`.
- **Explicit signatures**: Never forward `**kwargs` to another call. List every needed parameter with its type, using `/` (positional-only) and `*` (keyword-only) where appropriate.
- **Explicit state transitions**: Mutate state through named methods on its owner (e.g., `workspace.consume_forced_tab()` instead of UI panels clearing private `_force_select_tab`).

### 2. Less Boilerplate, Deep Modules
- **No shallow pass-through modules**: Do not add facade classes (`EditorShell`-style) or single-callsite helper files (`keymap.py`-style) whose interface is nearly as complex as their implementation. Inline single-use helpers next to their caller.
- **Co-locate domain models**: Keep single-consumer dataclasses and enums inside the module that produces/owns them (e.g., `ScanResult` in `services/scan.py`, `FileKind`/`DirEntry`/`FileEntry` in `services/file_tree.py`). Extract to `core/` or `state/` only when genuinely shared across multiple modules.
- **No duplicate models or dead code**: Reuse shared types (e.g., `CameraState` in `scripts/state/document.py`) and delete unused functions or empty `...` stubs.

### 3. Single Responsibility & Directionality
- **One owner per lifecycle**:
  - `Context` owns project session and config persistence.
  - `ScanWorker` owns `workspace.scanning` (raised in `start()`, lowered in `cancel()`/`poll()`).
  - `MainContent` owns tab switching, opening assets, saving documents, and syncing camera state; `ImageCanvas` never looks up `@MainContent`.
  - `ExplorerPanel` reads `FileTree` directly every frame; it never maintains a second copy of the tree.
- **Canonical engine hooks**: Use `update(dt)`, `fixed_update(dt, step)`, `render_submit(queue)`, `draw(canvas)`. Never invent `on_update`-style synonyms.

## Testing Guidelines

- Place unit tests in `projects/ply-editor/tests/`.
- Write tests against deep module interfaces (`Context`, `scan_project`, `FileTree`, `WorkspaceState`, `Panel` subclasses) without requiring a GPU window or global `plyunit.units` registry.
- Run `uv run pytest projects/ply-editor/tests --no-cov` before finishing any change.
