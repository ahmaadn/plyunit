# Typed renderer queue

`Renderer` accepts submissions from node/component
`render_submit(renderer, context)` hooks or from `App.update(dt)`. Sprites and
shaped glyph quads use the SoA `FrameBuffer`; dynamic Canvas geometry and
custom callbacks use the typed render queue. `Renderer.flush_all` draws both.

## Lifecycle

```text
App.update(dt)  (user hook untuk render pipeline)
  renderer.reset_frame()
  window.begin_drawing()
  SceneManager.render(renderer)
    SceneUnit.dispatch_render(renderer)
      NodeUnit.render_submit(renderer, context) / component render_submit
      renderer.render_sprite / render_batch / render_sprites / render_shaped_text
      renderer.render_custom
  ...app-level submissions...
  renderer.flush_all(camera=...)
  window.end_drawing()
```

Submit every render frame. Do not submit from fixed-update hooks.
`SceneUnit` has no `render_submit` hook; attach renderer nodes to `scene.root`.

Use `Canvas2D` and resource handle types (`Texture2D`, `RenderTexture`,
`Shader`, `Font`) from `plyunit` / `plyunit.handler` for type annotations.
`Canvas2D` is a concrete class (`Canvas2D()`) in `plyunit.rendering.canvas`.
Raw textures and native GPU IDs are not renderer inputs.

## One sprite

```python
def render_submit(
    self, renderer: pu.Renderer, context: pu.RenderContext | None = None
) -> None:
    world = context.render_transform if context is not None else None
    if world is None:
        world = self.world_transform_lerp(1.0)
    renderer.render_sprite(
        texture=self.texture,
        pos=world.position,
        layer=context.layer if context is not None else self.layer,
        z=context.z if context is not None else self.z_index,
        scale=1.0,
        rotation=world.rotation,
        origin=(8.0, 8.0),
        source=None,
        tint=(255, 255, 255, 255),
        pass_name=context.pass_name if context is not None else "world",
        state_id=context.state_id if context is not None else None,
        y_sort=context.y_sort if context is not None else self.y_sort_enabled,
        y_sort_origin=context.y_sort_origin
        if context is not None
        else world.position[1],
        screen_space=context.screen_space if context is not None else False,
    )
```

Each call appends one sprite to the FrameBuffer. Passing the resolved context
preserves inherited pass, scissor/blend/shader state, screen space, and y-sort.
`texture` is a `Texture2D`, including a spritesheet/atlas region.
`source=None` uses its `source_rect`; its logical `texture_id` is a string,
while `UnifiedBufferBatch.texture_id(handle)` resolves the GPU integer.

## Many sprites

`render_batch` shares texture, source, origin, rotation, scale, tint, state,
layer, and depth across all positions:

```python
renderer.render_batch(
    texture=texture,
    positions=positions,
    pass_name="world",
    layer=0,
    z=0,
    source=None,
    origin=(0.0, 0.0),
    rotation=0.0,
    scale=1.0,
    tint=(255, 255, 255, 255),
)
```

Untuk hot path `Buffer` / `NativeBuffer` / NumPy:

```python
renderer.render_batch(
    texture=texture,
    pos_xy=pos_xy,  # NativeBuffer atau Buffer Python (n, 2) (NumPy ndarray, array.array, memoryview)
    pass_name="world",
    layer=1,
)
```

`positions` dapat dihilangkan saat `pos_xy` diberikan (mengirim `Buffer` langsung ke `positions=` juga memakai jalur bulk). Buffer `float32` contiguous memakai jalur baca zero-copy; dtype numerik lain atau view ber-stride dikonversi otomatis.
The renderer still copies positions into its FrameBuffer;
this is a vectorized bulk append, not zero-copy simulation-to-GPU storage.

## Many sprites, many textures

`render_sprites` is the opposite of `render_batch`: N different textures at N
positions in one submit. Render state (pass, layer, z, scissor, blend, shader)
is interned once; only texture, UV, size, and transform vary per sprite. It
replaces a loop of `render_sprite` calls when the batch comes from
`canvas.create_texture` :

```python
# Buat sekali di on_load/on_ready, setelah konteks grafis tersedia, lalu cache.
red_rect = canvas.create_texture(
    32,
    32,
    lambda c: c.draw_rectangle(rect=(0, 0, 32, 32), color=(255, 0, 0, 255)),
)
green_rect = canvas.create_texture(
    16,
    48,
    lambda c: c.draw_rectangle(rect=(0, 0, 16, 48), color=(0, 255, 0, 255)),
)
assets.store_textures({"red_rect": red_rect, "green_rect": green_rect})

# Submit each render frame; resolve handles again if assets are repacked.
renderer.render_sprites(
    textures=[assets["red_rect"], assets["green_rect"]],
    positions=[(10.0, 10.0), (60.0, 40.0)],
    pass_name="world",
    layer=0,
    z=0,
)
```

Per-sprite `sources`, `origins`, `rotations`, `scales`, and `tints` sequences
are optional; a `pos_xy` contiguous `float32` array is accepted instead of
`positions`. `None` textures are skipped.

## Primitives as textures

Method submit primitif `Renderer` yang lama sudah dihapus, termasuk
varian jamaknya. Untuk geometri yang dipakai ulang, bake texture sekali dengan
`canvas.create_texture`, simpan ke cache `Assets`, dan gambar lewat
jalur sprite. Jangan membuat ulang texture yang sama setiap frame.

```python
# App.on_load, setelah bootstrap.
self.assets.store_texture(
    "paddle",
    self.canvas.create_texture(
        32,
        8,
        lambda c: c.draw_rectangle(rect=(0, 0, 32, 8), color=(255, 255, 255, 255)),
    ),
)

# App.update, setelah reset_frame dan sebelum flush_all.
self.renderer.render_sprite(
    texture=self.assets["paddle"], pos=(80.0, 120.0), pass_name="world"
)
```

Setiap texture dibake ke target offscreen transparan sesuai ukurannya,
lalu disalin menjadi `Texture2D` mandiri. `Assets.store_texture`
mengadopsi resource mandiri ini dan memberinya asset ID logis. Resolve
kembali ID tersebut setelah penyimpanan atau atlas packing; jangan simpan handle lama sebelum packing.
Texture hasil bake dapat dikemas dengan `Assets.build_texture_atlas`.

`texture` milik render target, atlas font, dan attachment streaming texture
bersifat **pinjaman** (borrowed), berbeda dari texture hasil bake mandiri ini. `Assets`
tidak dapat mengadopsi atau membebaskannya. Pertahankan pemiliknya tetap hidup sampai draw selesai,
dan bebaskan hanya pemiliknya sebelum konteks grafis ditutup.

## Dynamic and debug geometry

For geometry whose shape changes every frame, queue a Canvas callback.
The callback runs during flush in the selected pass/layer/state. The rectangle
Canvas method is `draw_rectangle`, not `draw_rect`:

```python
renderer.render_custom(
    draw_func=lambda canvas: canvas.draw_rectangle(
        rect=(20.0, 20.0, 200.0 * hp_ratio, 16.0),
        color=(220, 50, 50, 255),
    ),
    pass_name="ui",
    screen_space=True,
)
```

There are no `render_ui_*` or `render_debug_*` families. Use sprite/text
submissions or `render_custom` with `screen_space=True` and an explicit
`pass_name` (registered via `renderer.create_pass(...)`).

## Text

Use `Text.render(...)` for the normal shaped-text path, or
`Renderer.render_shaped_text(...)` when text has already been shaped. Glyph
quads enter the same native sprite batch and carry a borrowed font-atlas
handle; the font must stay loaded until flush. Use `Text.draw` only for
intentional immediate Canvas drawing inside a drawing context.

```python
text = pu.Text()  # construct once while the App registry is active
text.render(
    "Score: 10",
    pos=(20, 20),
    color=(255, 255, 255, 255),
    pass_name="ui",
    screen_space=True,
)
```

## Custom drawing

```python
renderer.render_custom(
    draw_func=lambda canvas: canvas.draw_circle(
        center=(64, 64),
        radius=32,
        color=(255, 255, 0, 180),
    ),
    pass_name="world",
    layer=1,
    z=0,
)
```

Use custom callbacks for dynamic/debug geometry and operations the sprite
path cannot express. Draw through the supplied `Canvas2D`; do not submit
renderer work inside a callback (submissions during flush are rejected).
Callbacks can interrupt sprite runs. See [../immediate-rendering.md](../immediate-rendering.md).

## Render state

```python
renderer.render_sprite(
    texture=texture,
    pos=(0, 0),
    pass_name="world",
    scissor=(10, 10, 100, 100),
    blend_mode=pu.BlendMode.ADDITIVE,
    shader=shader,
)
```

Different scissor, blend, shader, or explicit state IDs form separate groups.

## Sorting behavior

Pass and layer order are resolved first. Exact painter-order behavior then
depends on the layer:

- Depth-sorted and y-sorted sprites retain depth/y ordering.
- Ordinary sprite layers may regroup same-state sprites by texture to create
  longer native UBR runs; `z` is not a strict painter-order guarantee there.
- `Renderer.enable_y_sort_layer(layer, enabled=True)` controls global y-sort
  layer behavior.

When overlapping sprites require strict order, use a depth-sorted/y-sorted
layer or separate state/layer boundaries. Do not rely on unique `z` values on
an ordinary texture-sorted layer.

## Anti-pattern

```python
# Expensive and unnecessary for homogeneous sprites
for position in positions:
    renderer.render_sprite(texture=texture, pos=position, pass_name="world")

# One vectorized append
renderer.render_batch(texture=texture, positions=positions, pass_name="world")

# Also expensive: N distinct textures through N render_sprite calls
for texture, position in zip(textures, positions):
    renderer.render_sprite(texture=texture, pos=position, pass_name="world")

# One vectorized append
renderer.render_sprites(textures=textures, positions=positions, pass_name="world")
```

## See also

- [best-practices.md](best-practices.md)
- [ubr.md](ubr.md)
- [layers-sort-cull.md](layers-sort-cull.md)
- [../node-rendering-guide.md](../node-rendering-guide.md)
