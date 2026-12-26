# plyunit rendering guide

Overview of the `plyunit` rendering pipeline and which API to use for each workload.

All engine documents: [../index.md](../index.md).

## Read first

| Document | Contents |
| --- | --- |
| [ubr.md](ubr.md) | Unified Buffer Renderer (UBR) native Rust pipeline |
| [best-practices.md](best-practices.md) | Decision tree and performance |
| [queued-submit.md](queued-submit.md) | `render_sprite`, `render_batch`, `render_sprites`, shapes, text, and sorting |
| [layers-sort-cull.md](layers-sort-cull.md) | Passes, layers, `z_index`, Y-sort, and frustum culling |

## Related guides

| Document | Contents |
| --- | --- |
| [../node-rendering-guide.md](../node-rendering-guide.md) | `NodeUnit` and `SpriteRenderer` patterns |
| [../batch-render.md](../batch-render.md) | Flat sprite batching and benchmark usage |
| [../immediate-rendering.md](../immediate-rendering.md) | `Canvas2D` scopes, texture baking, and custom drawing |
| [../frame-execution-order.md](../frame-execution-order.md) | Fixed step and render frame order |

## Pipeline flow

```text
Game logic (App.fixed_update / NodeUnit.update)
  -> TransformStore.sync() (+ optional SpatialIndex update)
  -> SceneManager.render(renderer)
       NodeUnit / Component render_submit(renderer, context)
         -> FrameBuffer SoA (sprites and shaped glyphs)
         -> Custom render queue (render_custom callbacks)
  -> renderer.flush_all(camera)
       -> Sort runs by pass, layer, and texture or depth/Y-sort
       -> ubr_submit_frame(...) in Rust (expand, VBO upload, draw)
       -> execute render_custom Canvas2D callbacks
```

## Choosing a render API

| Use case | Recommended API |
| --- | --- |
| One sprite per actor | `SpriteRenderer` component on `NodeUnit` |
| Hundreds or thousands of sprites sharing one texture | `renderer.render_batch(..., pass_name=...)` |
| Many sprites with different textures | `renderer.render_sprites(textures=..., positions=..., pass_name=...)` |
| High-throughput flat simulation | `renderer.render_batch(..., pos_xy=float32_array, pass_name=...)` |
| Dynamic geometry or debug lines | `renderer.render_custom(draw_func=..., pass_name=...)` |
| Reusable shapes | Bake once with `canvas.create_texture(...)`, store in `Assets`, submit as sprites |
| Screen-space UI | `render_*` with `screen_space=True` and `Text.render(..., pass_name=...)` |

`App.update(dt)` owns `renderer.reset_frame()`, `window.begin_drawing()`, `scene_manager.render(renderer)`, `renderer.flush_all(camera=...)`, and `window.end_drawing()`.

Bake reusable textures in `on_load` or `on_ready` after `pu.init()` has opened the graphics context. Borrowed attachments from `RenderTexture`, font atlases, and `StreamingTexture` are owned by their parent objects and should never be stored in `Assets` or freed separately.
