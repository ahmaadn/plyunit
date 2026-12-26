# Rendering best practices

A practical guide for plyunit games: pick the right render path, keep batches
alive, and avoid expensive patterns.

## 1. Decision tree

```
What do you need to draw?
│
├─ One sprite bound to an actor/node
│     → NodeUnit + SpriteRenderer
│
├─ Many positions, same material (texture/tint/scale/rot)
│     → One system/node + render_batch
│     → Hot path: store positions as float32 (n,2), pass pos_xy=
│
├─ Shapes / lines / circles
│     → canvas.create_texture(...) (bake once and cache)
│     → store via Assets.store_texture, render via render_sprite / render_sprites
│     → Dynamic/debug outlines: render_custom + canvas.draw_*
│
├─ UI (screen space)
│     → typed render_* with screen_space=True / Text.render(..., pass_name="ui")
│
└─ Truly custom (procedural shaders, multi-draw Canvas)
      → draw(canvas) + enable_custom_draw()  [last resort]
```

## 2. Do

- **Nodes/components submit in `render_submit(renderer, context)`**, not fixed `update`. App-level submissions belong in `App.update(dt)` after `reset_frame` and before `flush_all`.
- **Share material** within a batch: texture, source, layer, z, tint, scale, rotation, origin, blend, shader, scissor.
- **Use the same `z` / `z_index`** for objects that do not need a unique order (unique z breaks runs).
- **Transforms via setters**: `set_position` / `set_rotation` / `set_scale` so SoA dirty tracking stays correct.
- **Opt-in culling**: `SpatialIndex` only for large gameplay queries / culling; **turn it off** for bunny-style stress (flat lists).
- **Data-oriented hot path**: pass `NativeBuffer("f32", (n, 2))` or any Python `Buffer` (such as NumPy `ndarray`, `array.array`, `memoryview`) to `pos_xy=` for a bulk append without a Python loop; contiguous `float32` data is copied directly into Rust `NativeFrameBuffer` (other numeric dtypes or strided views are converted automatically).
- **Opaque handles**: resolve textures from `Assets`; do not read raw resource fields or assume the logical `texture_id` is a GPU integer.
- **Load once**: bake reusable geometry in load hooks after bootstrap; `Assets` owns standalone textures, never borrowed render-target/font/stream attachments.

## 3. Don't

| Anti-pattern | Why it is expensive |
| --- | --- |
| Overriding `draw()` for an ordinary sprite | Bypasses the typed queue / batch |
| 8k `NodeUnit` + `SpriteRenderer` for particles | Tree + component overhead |
| Unique `z_index` per particle | Different sort keys → batch breaks |
| Changing texture/tint every submit in a loop | State changes → short runs |
| `dest=` on `render_sprite` when `pos+scale` suffices | More common fallback path |
| Assigning `transform.local.position = ...` at runtime | Dirty/SoA tracking can drift |
| Calling `rl_*` / raw GL outside `begin_drawing` | Crash / undefined (needs a GL context) |
| Loading a second raylib inside native | Double context (not allowed; rlgl comes from the raylib process) |

## 4. Recommended patterns

### 4.1 Actor (1 sprite)

```python
import plyunit as pu
from plyunit.core.components.builtin import SpriteRenderer


class Player(pu.NodeUnit):
    def __init__(self, texture) -> None:
        super().__init__(name="Player")
        self.transform.set_position(100.0, 120.0)
        self.add_component(
            SpriteRenderer(
                texture=texture,
                layer=0,
                z_index=0,
                scale=1.0,
            )
        )

    def update(self, dt: float) -> None:
        x, y = self.transform.local.position
        self.transform.set_position(x + 80.0 * dt, y)
```

### 4.2 Crowd / bullets (batch queue)

```python
class BulletField(pu.NodeUnit):
    def __init__(self, texture) -> None:
        super().__init__(name="BulletField")
        self.texture = texture
        # list of (x, y) or Vector2 (good for hundreds of sprites)
        self.positions: list[tuple[float, float]] = []

    def render_submit(self, renderer, context=None) -> None:
        if not self.positions:
            return
        renderer.render_batch(
            texture=self.texture,
            positions=self.positions,
            pass_name=context.pass_name if context else "world",
            layer=1,
            z=0,
            scale=1.0,
            tint=(255, 255, 255, 255),
        )
```

### 4.3 Hot path (thousands, 60 FPS)

Sim + draw share a float32 buffer; let the native Rust extension pack and upload:

```python
from plyunit.native import load_buffer


class BunnyLikeField(pu.NodeUnit):
    def __init__(self, texture, n: int = 8000) -> None:
        super().__init__(name="HotField")
        nb = load_buffer().NativeBuffer
        self.texture = texture
        self.pos_xy = nb.zeros("f32", (n, 2))
        self.vel_xy = nb.zeros("f32", (n, 2))

    def update(self, dt: float) -> None:
        self.pos_xy.clamp_reflect_2d(self.vel_xy, 0.0, 1280.0, 0.0, 720.0)

    def render_submit(self, renderer, context=None) -> None:
        renderer.render_batch(
            texture=self.texture,
            pos_xy=self.pos_xy,  # vectorized copy → FrameBuffer → UBR
            pass_name=context.pass_name if context else "world",
            layer=0,
            z=0,
            tint=(255, 255, 255, 255),
        )
```

`Canvas2D` is a concrete class (`Canvas2D()`) wrapping raylib drawing functions
in `plyunit.rendering.canvas`. For dynamic geometry use `render_custom` with the
supplied `Canvas2D` and its `draw_rectangle` / `draw_circle` / `draw_line`
methods. The former `Renderer` primitive-submit methods are removed, with no
fallback aliases.
`SceneUnit` has no `render_submit`; put rendering in a node/system or the App.

Details: [ubr.md](ubr.md).

## 5. Entity density cheat sheet

Pick a pattern based on object count. Choosing the wrong pattern is the most common cause of FPS drops in Python.

| Pattern | Recommended count | Why |
| --- | --- | --- |
| `NodeUnit` + `SpriteRenderer` (actor) | < 500 | Per-node tree and component overhead |
| `render_batch` (particles / FX) | 1,000 to 10,000+ | One Python call and native runs; zero per-item `NodeUnit` cost |
| Homogeneous sprite stress (8k+) | 8,000 to 10,000 | Flat SoA + UBR (`render_batch`), not 8,000 `NodeUnit`s |

If you need area queries over thousands of entities, enable `SpatialIndex` (updates incrementally for moving nodes only).

### Performance characteristics

- `TransformStore.sync()` runs entirely in native Rust SoA (`plyunit._native.transform`) and returns a contiguous `NativeBuffer("i32", (k,))` with zero Python list allocation.
- `SpriteRenderer` caches `@Assets` per component via `weakref` while still resolving atlas regions per frame.
- `NodeUnit` skips component update loops on render-only nodes and caches `@Window` via `weakref`.

With 400 active `NodeUnit`s, fixed-step overhead is roughly 3 to 4 ms per substep, render submit is roughly 13 ms per frame, and UBR flush is under 1 ms. Above ~500 actors, move bulk objects to `render_batch`.

## 6. Further reading

- [queued-submit.md](queued-submit.md): full queue API
- [ubr.md](ubr.md): `FrameBuffer` and `ubr_submit_frame`
- [layers-sort-cull.md](layers-sort-cull.md): ordering and culling
- [../node-rendering-guide.md](../node-rendering-guide.md): `NodeUnit` rendering guide
