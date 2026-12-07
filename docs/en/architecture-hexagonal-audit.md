# Architecture & boundary audit

This document describes the current `packages/plyunit/src/plyunit` layout,
its direct **raylib** engine integration, the optional lazy **ImGui** service,
and the retained **ports-and-adapters** boundary for switchable **physics**
backends. See [migration.md](migration.md) for breaking changes from the prior
multi-engine layout.

## Dependency direction

```text
   core / events / tilemap / utils / services (non-optional)
              │                              │
              │                              ▼
              │                 backends.ports (IPhysics)
              ▼                              ▲
   rendering + handler                       │
   (Canvas2D, UBR, Handles)    backends.physics.pymunk / services.imgui (optional, lazy)
              ▲                              ▲
              └──────────────┬───────────────┘
                             │
                _bootstrap + lazy public facade
```

The package root `plyunit.__init__` owns a lazy export map. Plain
`import plyunit` never loads `pymunk`, `imgui_bundle`, or `OpenGL`. Non-optional
engine subsystems integrate raylib directly without intermediate port protocols,
while optional physics backends isolate their vendor library behind
`plyunit.backends.ports.physics` (`IPhysics`) and optional ImGui isolates
`imgui_bundle`/`OpenGL` behind the lazy facade at `plyunit.services.imgui`.

## Current boundaries

| Domain | Core-facing API | Boundary / isolation | Concrete implementation |
| --- | --- | --- | --- |
| Window | `App`, `Window` root export | Direct raylib service | `services/window.py` (`Window`) |
| Camera | `Camera2D` root export | Direct raylib service | `services/camera2d.py` (`Camera2D`) |
| Canvas/rendering | `Renderer`, `RenderPass`, `Canvas2D`, `UnifiedBufferBatch` | Direct raylib + native C UBR | `rendering/canvas.py`, `rendering/scopes.py`, `rendering/ubr.py` |
| Resource handles & CPU images | `Image`, `Texture2D`, `RenderTexture`, `Shader`, `Font`, `StreamingTexture` | Direct raylib dataclasses/classes (`Image` owns CPU pixel operations) | `handler.py` |
| Assets | `Assets` | Direct raylib service + asset schemas | `services/assets/` |
| Text/fonts | `Text`, `ShapedText`, `TemplateText` | Direct raylib service + shape data | `services/text/` |
| Shaders | `Shaders`, `Shader` (uniform types via `raylib.enums.ShaderUniformDataType`) | Direct raylib service | `services/shaders/` |
| Input | `Input`, `Mouse`, `Gamepad`, `Touch` | Direct raylib device services | `services/input/` |
| Audio | `Audio` | Direct raylib service + spatial helpers | `services/audio/` |
| Physics (optional) | `Physics`, `IPhysics`, body/area/shape APIs | `backends.ports.physics` + `_selector.py` (`PLYUNIT_PHYSICS`) | `backends/physics/pymunk/` |
| ImGui (optional) | `ImGui`, `DrawCallback` | Lazy facade `services/imgui/__init__.py` | `services/imgui/service.py` |

`TileMapNode` uses the configured `Renderer.canvas` (`Canvas2D`) for
render-target baking and submits baked chunks or tiles through
`Renderer.render_sprite`.

## Composition root

`init` in `plyunit._bootstrap` wires the application:

1. Construct concrete `Window`, `Canvas2D()`, `UnifiedBufferBatch()`, `Renderer`,
   `SceneManager`, `Assets`, `Animations`, and the default camera. Renderer
   construction prepares CPU buffers without initializing native GPU state.
2. Call `app.init(cfg)`: open the window, set up the camera, then call
   `Renderer.init()` / `ubr.init()` once a live graphics context exists.
3. Construct optional `Physics` (`PLYUNIT_PHYSICS`, default `"pymunk"`),
   `ImGui` (`services/imgui`), and `Audio` services when enabled in `AppConfig`;
   the active global registry retains them.
4. `app.run()` calls `on_load` before entering the loop. Load textures/fonts or
   bake reusable shapes here (or in scene/node load hooks), not before bootstrap.

Gameplay utilities are explicit services:

```python
timers = pu.Timer()
tweens = pu.TweenAnimation()
bus = pu.EventBus()
spatial = pu.SpatialIndex(cell_size=64.0)
```

They must be constructed while an App/global registry is active when automatic
service attachment is required.

## Public service names

The service class and unique registry name are intentionally the same:

| Class | Unique query |
| --- | --- |
| `Physics` | `@Physics` |
| `ImGui` | `@ImGui` |
| `Audio` | `@Audio` |
| `Timer` | `@Timer` |
| `TweenAnimation` | `@TweenAnimation` |
| `EventBus` | `@EventBus` |
| `SpatialIndex` | `@SpatialIndex` |

The old `*Service` names are not compatibility aliases.

## Current rendering boundary

```text
SceneManager.render(renderer)
  → SceneUnit.dispatch_render(renderer)
  → NodeUnit/component render_submit(renderer, context)
  → Renderer.render_sprite / render_batch / render_sprites → FrameBuffer SoA
  → Renderer.render_shaped_text                            → glyph quads in SoA
  → Renderer.render_custom                                → queued Canvas2D callback
  → Renderer.flush_all                                    → passes/state/native UBR
```

`SceneUnit` has no `render_submit` hook. Attach renderer nodes to its root,
or submit app-level work from `App.update(dt)` before `flush_all`.
Reusable shapes use cached `canvas.create_*` textures and the sprite path;
dynamic/debug geometry uses `render_custom(draw_func=lambda canvas:
canvas.draw_*())`. The former primitive submit methods are removed.

There is no `RenderPipeline` enum or immediate callback scheduler. Scoped GPU
state modes (`blend_mode`, `texture_mode`, `scissor_mode`, `shader_mode`,
`stencil_mode`) live directly on `Canvas2D`; direct Canvas lifecycle control
remains with the caller.

## Resource handles and ownership

Concrete raylib handles `Image`, `Texture2D`, `RenderTexture`, `Shader`, `Font`,
and `StreamingTexture` (along with `PixelBuffer` and `TextureTarget`) are
defined in `plyunit/handler.py` and re-exported lazily from `plyunit`.

- `Assets.get_asset(id)` / `Assets[id]` returns a `Texture2D` handle directly.
  `texture_id` is a logical string ID; `source_rect` and `parent_id` describe
  its region and owning cache entry. There is no `get_texture_data(...).texture`.
- `UnifiedBufferBatch.texture_id(handle)` extracts the numeric GPU identifier
  used by the FrameBuffer/native runs.
- `Assets.store_texture` transfers ownership of a standalone root texture
  (including a baked shape). Resolve its new handle from the assigned asset ID.
- `render_target.texture`, `font.texture`, and `stream.texture` are borrowed
  attachments. Never adopt them into `Assets` or unload them separately.
- Reloading, unloading, or atlas packing invalidates captured asset handles.
  Resolve the logical ID again; keep owners alive until queued draws finish.
- Shutdown releases scene/app resources and services, then assets and the
  renderer/native batch, before closing the window.

## Known boundary caveats

- **Switchable physics:** `Physics` isolates `pymunk` inside
  `plyunit.backends.physics.pymunk` behind `IPhysics` and
  `plyunit.backends._selector` (`PLYUNIT_PHYSICS`). Consumers should import via
  `plyunit.services.physics`, `plyunit.backends.physics`, or root `plyunit`.
- **Optional ImGui:** `plyunit.services.imgui` lazy-loads
  `plyunit.services.imgui.service` on attribute access so importing `plyunit` or
  `plyunit.services.imgui` never requires `imgui_bundle` or `PyOpenGL`.
- **Mandatory native UBR:** `Renderer` requires the native C `UnifiedBufferBatch`
  extension and fails fast at init without it.
- Some deep-module helpers are internal implementation details; treat package
  `__all__` lists as the public stability boundary.
- `Input` maps keyboard actions only; `Gamepad` is separate. Keyboard events
  require `Input(emit_to_bus=True)` and an already registered `EventBus`.
- Input services do not automatically poll themselves on fixed steps; apps
  using deferred input events must poll before the early EventBus dispatch.

## Source map

All paths below are relative to `packages/plyunit/`.

| Area | Current path |
| --- | --- |
| App/config/logging | `src/plyunit/core/` |
| Unit tree/components | `src/plyunit/core/units/`, `core/components/` |
| Events | `src/plyunit/events/` |
| Raylib handles | `src/plyunit/handler.py` |
| Renderer, Canvas2D, UBR, stencil | `src/plyunit/rendering/` |
| Core services (assets, audio, camera2d, input, particles, scene, shaders, text, timers, tween, window) | `src/plyunit/services/` |
| Optional ImGui service | `src/plyunit/services/imgui/` |
| Physics types & lazy service facade | `src/plyunit/services/physics/` |
| Physics ports (backend-neutral contracts) | `src/plyunit/backends/ports/` |
| Switchable physics backend (`pymunk`) | `src/plyunit/backends/physics/pymunk/` |
| Tilemap | `src/plyunit/services/tilemap/` |
| Composition root | `src/plyunit/_bootstrap.py` |

## Audit conclusion

Raylib now backs core windowing, rendering, audio, input, assets, shaders, and
text directly without unnecessary proxy ports, while switchable physics remains
strictly decoupled behind `backends.ports.physics` (`IPhysics`) and optional
ImGui stays lazy-isolated under `services/imgui/`.
`packages/plyunit/tests/common/test_import_boundaries.py` enforces optional
vendor isolation, and `packages/plyunit/tests/common/test_public_facades.py`
verifies lazy root exports and removed obsolete paths. The native UBR
requirement is intentional; do not add a pure-Python draw fallback.
