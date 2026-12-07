# Canvas2D Scopes, Texture Baking, and Direct Drawing

`Canvas2D` provides immediate-mode drawing primitives alongside `ContextDecorator`-based GPU state modes (`blend_mode`, `texture_mode`, `scissor_mode`, `shader_mode`, `stencil_mode`) and zero-boilerplate offscreen texture baking (`create_texture`). The current renderer has no `RenderPipeline.IMMEDIATE`, `set_immediate`, or immediate callback scheduler.

Use `render_sprite`, `render_batch`, `render_sprites`, and shaped text for reusable content. Use `render_custom` for dynamic geometry and Canvas work; `Canvas2D` mode scopes add exception-safe state management (`ExitStack` + `ContextDecorator`) when a callback needs it.

## Queued custom drawing

`render_custom` is the safest way to schedule `Canvas2D` work because it keeps the callback in render-pass, layer, state, and depth ordering:

```python
from plyunit import BlendMode, Canvas2D


def render_submit(self, renderer: pu.Renderer, context: pu.RenderContext | None = None) -> None:
    def draw_special(canvas: Canvas2D) -> None:
        with canvas.blend_mode(BlendMode.ADDITIVE):
            canvas.draw_circle(center=(400, 220), radius=36, color=(255, 90, 50, 160))

        with canvas.scissor_mode(40, 120, 400, 280):
            canvas.draw_rectangle(rect=(50, 140, 120, 80), color=(200, 180, 90, 220))

    renderer.render_custom(
        draw_func=draw_special,
        pass_name=context.pass_name if context is not None else "world",
        layer=context.layer if context is not None else 0,
        z=context.z if context is not None else 0,
        state_id=context.state_id if context is not None else None,
        y_sort=context.y_sort if context is not None else False,
        y_sort_origin=context.y_sort_origin if context is not None else 0.0,
        screen_space=context.screen_space if context is not None else False,
    )
```

Custom callbacks can break surrounding sprite runs. Prefer cached `canvas.create_texture` textures and `render_sprite` / `render_batch` for reusable shapes. Former `Renderer` primitive submit methods are removed; dynamic/debug geometry belongs in a custom callback. Call only `Canvas2D` methods inside the callback, never renderer submit/flush methods.

## Baking reusable textures (`create_texture`) & caching

Use `canvas.create_texture(...)` to bake arbitrary `Canvas2D` drawing commands (including `blend_mode` and `shader_mode`) into a standalone `Texture2D` without `RenderTexture` / `ImageFlipVertical` / cleanup boilerplate:

```python
# Bake once in on_load / on_ready and cache in Assets (or on self).
tex = self.canvas.create_texture(
    128,
    128,
    lambda c: (
        c.draw_circle(center=(64, 64), radius=60, color=(255, 90, 40, 160)),
        c.draw_circle(center=(64, 64), radius=28, color=(255, 230, 180, 255)),
    ),
    clear_color=(0, 0, 0, 0),
    blend=self.canvas.blend_mode(pu.BlendMode.ADDITIVE),
)
self.assets.store_texture("glow_orb", tex)
```

> **Important (Texture Caching):** Do **not** call `create_texture` every frame inside `update(dt)` to recreate the same texture. Baking allocates a GPU render target, reads pixels back to CPU, and uploads a new `Texture2D` every call. Always bake once (e.g., in `on_load` / `on_ready`), cache the result in `Assets.store_texture(...)` or an instance attribute, and reuse it with `render_sprite`, `render_batch`, or `draw_texture`.

## Direct use

`Canvas2D` mode scopes do not schedule themselves and do not validate the raylib drawing lifetime. Direct calls are valid only while the application is inside an active drawing context, such as controlled code within `App.update(dt)`:

```python
with self.canvas.scissor_mode(20, 20, 200, 120):
    self.canvas.draw_rectangle(rect=(24, 24, 80, 40), color=(40, 80, 140, 255))
```

`Canvas2D` is a concrete class (`Canvas2D()`) wrapping raylib drawing functions in `plyunit.rendering.canvas`. Resource handles (`Texture2D`, `RenderTexture`, `Shader`, `Font`, `Image`, `StreamingTexture`) live in `plyunit.handler` and are re-exported from `plyunit`.

Do not call `Canvas2D`, raylib, or raw OpenGL drawing methods from fixed-update code or outside `window.begin_drawing()` / `window.end_drawing()`. Resource creation is different from screen drawing: bake/load textures in `on_load` / `on_ready` after bootstrap has opened the graphics context.

## Context managers & decorators

All `Canvas2D` mode classes inherit `ContextDecorator` (usable as `with canvas.<mode>(...):`, `@canvas.<mode>(...)`, or imperatively via `.begin()` / `.end()`):

```python
with canvas.scissor_mode(x, y, w, h):
    ...
with canvas.scissor_mode(rect=(x, y, w, h), intersect=True):
    ...
with canvas.blend_mode(pu.BlendMode.ADDITIVE):
    ...
with canvas.shader_mode(shader_handle, blend=canvas.blend_mode(pu.BlendMode.ADDITIVE)):
    ...
with canvas.texture_mode(render_target, clear_color=(0, 0, 0, 0), blend=canvas.blend_mode(pu.BlendMode.ALPHA)):
    ...
with canvas.stencil_mode(inverse=False) as stencil:
    with stencil.mask():
        canvas.draw_circle(center=(200, 200), radius=80, color=(255, 255, 255, 255))
    canvas.draw_rectangle(rect=(0, 0, 400, 400), color=(70, 130, 220, 255))
```

Common drawing operations:

```python
canvas.draw_circle(center=(x, y), radius=r, color=color)
canvas.draw_rectangle(rect=(x, y, w, h), color=color)
canvas.draw_line(start=(x1, y1), end=(x2, y2), color=color)
canvas.draw_texture(texture=tex, pos=(x, y), tint=tint)
```

## Tradeoffs

| Typed queue | Direct `Canvas2D` |
| --- | --- |
| Layer, depth, and render-pass ordering | Caller controls execution point |
| Scene culling support | No automatic culling |
| Sprite FrameBuffer and native UBR batching | Does not enter sprite UBR batches |
| Default for gameplay rendering | Special effects, masks, tools, offscreen work |

For thousands of homogeneous sprites, use `Renderer.render_batch` with the native UBR path rather than direct drawing.

## App draw order

The render pipeline is user-owned; it lives inside `App.update(dt)`:

```text
renderer.reset_frame()
window.begin_drawing() / clear
SceneManager.render(renderer)
...app-level submissions / controlled Canvas2D calls...
renderer.flush_all(camera=...)
ImGui.frame(dt)                # optional, when imgui is enabled
window.end_drawing()
```

## Gotchas

| Issue | Guidance |
| --- | --- |
| Direct `Canvas2D` outside drawing context | Unsupported; use `render_custom` or a controlled drawing phase |
| Calling `create_texture` every frame | Avoid recreating identical textures per frame; bake once and cache |
| Nested stencil | Not supported |
| Nested scissor | Scope replaces the clip (or intersects when `intersect=True`) and restores its parent on exit |
| Heavy custom callback | It can interrupt batching; prefer cached textures and sprite submissions |
| ImGui ordering | ImGui is separate and renders via `ImGui.frame(dt)` after `flush_all` |
| Borrowed attachments | Never store render-target/font/stream attachments in `Assets`; release their owner after draws finish |

## See also

- [rendering/index.md](rendering/index.md)
- [rendering/queued-submit.md](rendering/queued-submit.md)
- [imgui.md](imgui.md)
