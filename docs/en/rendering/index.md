# plyunit rendering guide

Rendering guide for games built on **plyunit**. Start here, then follow the
relevant topics.

**All engine documents:** [../index.md](../index.md)

## Read first

| Document | Contents |
| --- | --- |
| [**ubr.md**](ubr.md) | **UBR (current):** FrameBuffer SoA → sort → `ubr_submit_frame` |
| [best-practices.md](best-practices.md) | Decision tree, do/don't, performance checklist |
| [queued-submit.md](queued-submit.md) | `render_sprite`, `render_batch`, `render_sprites`, baked shapes, dynamic Canvas geometry, text, sorting |
| [layers-sort-cull.md](layers-sort-cull.md) | Layers, z, y-sort, frustum cull, SpatialIndex |

## Related documents (docs root)

| Document | Contents |
| --- | --- |
| [../node-rendering-guide.md](../node-rendering-guide.md) | NodeUnit + SpriteRenderer patterns |
| [../batch-render.md](../batch-render.md) | Sprite batching, native C, bunny FPS targets |
| [../frame-execution-order.md](../frame-execution-order.md) | Sync → spatial → physics → render |
| [../architecture-plan-alignment.md](../architecture-plan-alignment.md) | PLAN ↔ implementation map |

## One-slide mental model

```
Game logic (App.fixed_update / node.update)
    │
    ▼
TransformStore.sync()  (+ optional incremental SpatialIndex updates)
    │
    ▼
Scene DFS NodeUnit/component render_submit(renderer, context)
    │  SpriteRenderer / render_sprite / render_batch / render_shaped_text
    ▼
FrameBuffer SoA  →  sort (tex_id / depth)  →  runs
    │
    ├─ sprites / shaped glyphs → ubr_submit_frame (expand + VBO + draw in C)
    └─ render_custom          → queued Canvas drawing (not sprite-batched)
```

Install: `./init.sh` or `uv sync --package plyunit` — see [ubr.md](ubr.md).


## Pick a path (quick)

| Situation | API |
| --- | --- |
| 1 sprite / actor | `SpriteRenderer` on `NodeUnit` |
| Hundreds–thousands of sprites, same texture | `renderer.render_batch(..., pass_name=...)` |
| N sprites, N textures (e.g. `canvas.create_texture`) | `renderer.render_sprites(textures=..., positions=..., pass_name=...)` |
| Hot path (particle / bunny-class) | `render_batch(..., pos_xy=float32_array, pass_name=...)` → UBR |
| Dynamic geometry / debug | `render_custom(draw_func=lambda canvas: canvas.draw_*(), pass_name=...)` |
| Reusable shape sprites | Cache `canvas.create_texture` textures in `Assets`, then `render_sprite` / `render_sprites` |
| UI | Sprite submissions (`screen_space=True`) and `Text.render(..., color=..., pass_name=...)` |
| Custom Canvas | `render_custom` / `Canvas2D` scopes |

`SceneUnit` only dispatches its tree; it has no `render_submit` hook.
`App.update(dt)` owns reset, drawing, scene submission, and flush each frame.
Use `Canvas2D` and resource handles (`Texture2D`, `RenderTexture`, `Shader`,
`Font`, `Image`, `StreamingTexture`) from `plyunit` / `plyunit.handler`.
`Canvas2D` is a concrete class (`Canvas2D()`) in `plyunit.rendering.canvas`.

The former rectangle/circle/line/triangle submit methods and their plural
variants are removed with no compatibility path. Bake reusable shapes once
in load hooks after bootstrap; use queued Canvas callbacks for changing
geometry. Render-target, font-atlas, and streaming attachments are borrowed,
so never transfer them into `Assets` or free them separately.

Details: [ubr.md](ubr.md), [best-practices.md](best-practices.md). Native C extension: `plyunit-native` (included with `plyunit`).
