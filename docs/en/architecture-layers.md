# Architecture layers

`plyunit` integrates **raylib** directly as its sole built-in game-engine
backend, while preserving a **ports-and-adapters** boundary for optional
switchable **physics** engines and lazy isolation for optional **ImGui**.
The source root is `packages/plyunit/src/plyunit/`; the old
`common` / `engine` / `api` layer layout is not part of the current package.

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

| Boundary | May depend on | Must not depend on |
| --- | --- | --- |
| `core`, `events`, `rendering`, `tilemap`, `utils` | Domain modules, `raylib` (in rendering), `handler`, `backends.ports`, stdlib/numpy | Optional vendors (`pymunk`, `imgui`, `imgui_bundle`, `OpenGL`), `backends.physics.*`, `services.imgui.*` |
| `services` (excluding `services/imgui`) | Domain data, `raylib`, `handler`, `backends.ports`, stdlib/numpy | Optional vendors (`pymunk`, `imgui`, `imgui_bundle`, `OpenGL`), `backends.physics.pymunk.*` |
| `backends.ports` | Backend-neutral physics/unit contracts (`IPhysics`, `BodyStateView`, `AreaStateView`, `IUnit`, `IServiceUnit`) | Concrete physics backends, `pymunk`, `raylib`, `imgui`, `OpenGL` |
| `backends.physics.*` | `backends.ports`, domain types, physics vendor library (`pymunk`) | Hard domain dependency on concrete physics vendor |
| `services.imgui` | Optional `imgui_bundle`, `OpenGL`, `raylib` | Eager import from `plyunit` or `plyunit.services.imgui` |
| `plyunit._bootstrap` | Concrete raylib services, `Canvas2D`/`UnifiedBufferBatch`, optional `Physics`/`ImGui`/`Audio` | Moving optional backend instantiation into eager root imports |
| `plyunit.__init__` | Lazy export maps (`create_lazy_loader`) | Eagerly importing `pymunk`, `imgui_bundle`, or `OpenGL` on plain `import plyunit` |

## Services, rendering, and resources

Raylib services and data live directly under `plyunit/services/`:

- `window.py` (`Window`), `camera2d.py` (`Camera2D`)
- `assets/` (`schemas.py`, `atlas.py`, `service.py` with `Assets`)
- `audio/` (`_types.py`, `spatial.py`, `service.py` with `Audio`)
- `input/` (`_types.py`, `action_event.py`, `input.py`, `mouse.py`, `gamepad.py`, `touch.py`)
- `shaders/` (`uniform.py`, `service.py` with `Shaders`)
- `text/` (`shape.py` with `ShapedText`, `TemplateText`; `service.py` with `Text`)
- `animations.py`, `scene_manager.py`, `spatial_index.py`, `timers/`, `tween/`
- Optional lazy services: `services/physics/` (`_types.py` + lazy loader to `backends.physics`) and `services/imgui/` (lazy loader to `services/imgui/service.py`)

Concrete raylib resource handles — `Image` (including CPU image loading, transform, filter, and alpha methods), `Texture2D`, `RenderTexture`,
`Shader`, `Font`, and `StreamingTexture` (plus `PixelBuffer` and
`TextureTarget` aliases) — live in `plyunit/handler.py` and are lazily
re-exported from `plyunit`.

Rendering components live directly under `plyunit/rendering/`, including
`Canvas2D` (`canvas.py`), `UnifiedBufferBatch` (`ubr.py`), `Renderer`
(`renderer.py`), `FrameBuffer` (`frame_buffer.py`), `stencil.py`, and
`streaming_texture.py` (with shared CFFI/GL helpers in `plyunit/utils/ffi.py`).

`Texture2D.texture_id` is a logical string asset ID. Only
`UnifiedBufferBatch.texture_id(handle)` resolves the numeric GPU ID used by
native texture runs. Render-target, font-atlas, and streaming attachments are
borrowed; `Assets` must not adopt or free them separately.

## Composition and initialization

`plyunit._bootstrap.init` constructs `Window`, `Canvas2D()`,
`UnifiedBufferBatch()`, `Renderer`, `SceneManager`, `Assets`, and `Animations`,
then calls `app.init(cfg)`. `App.init` opens the window, sets up the default
camera, and only then calls `Renderer.init()` to initialize native GPU
resources. Optional `Physics`, `ImGui`, and `Audio` services are constructed
after `app.init(cfg)` returns. Game loading and GPU asset creation belong in
`on_load` / `on_ready`, after bootstrap.

`Canvas2D` is a concrete class (`Canvas2D()`) wrapping raylib drawing functions
directly via `staticmethod` bindings (`__slots__ = ()`).

## Guards

`packages/plyunit/tests/common/test_import_boundaries.py` verifies that core
modules, non-optional services, and `backends.ports` never import optional
vendors (`pymunk`, `imgui`, `imgui_bundle`, `OpenGL`) or concrete optional
adapter paths (`backends.physics.*`, `services.imgui.*`), and that
`backends.ports` stays free of `raylib`. The import checks cover
typing-only, relative, and literal dynamic imports.

See [architecture-hexagonal-audit.md](architecture-hexagonal-audit.md) for the
source map and [migration.md](migration.md) for breaking API changes.
