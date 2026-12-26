# Rendering best practices

Panduan praktis untuk game plyunit: pilih jalur render yang benar, jaga batch hidup, dan hindari pola mahal.

## 1. Decision tree

```
Perlu gambar apa?
│
├─ Satu sprite terikat actor/node
│     → NodeUnit + SpriteRenderer
│
├─ Banyak posisi, material sama (texture/tint/scale/rot)
│     → Satu system/node + render_batch
│     → Hot path: simpan pos sebagai float32 (n,2), pass pos_xy=
│
├─ Shape / line / circle
│     → canvas.create_texture(...) (bake sekali lalu cache)
│     → simpan via Assets.store_texture, render via render_sprite / render_sprites
│     → Dynamic/debug outlines: render_custom + canvas.draw_*
│
├─ UI (screen space)
│     → typed render_* dengan screen_space=True / Text.render(..., pass_name="ui")
│
└─ Benar-benar custom (shader procedural, multi-draw Canvas)
      → draw(canvas) + enable_custom_draw()  [terakhir]
```

## 2. Do

- **Nodes/components submit in `render_submit(renderer, context)`**, not fixed `update`. App-level submissions belong in `App.update(dt)` after `reset_frame` and before `flush_all`.
- **Samakan material** dalam satu batch: texture, source, layer, z, tint, scale, rotation, origin, blend, shader, scissor.
- **Pakai `z` / `z_index` sama** untuk objek yang tidak butuh urutan unik (z unik memecah run).
- **Transform lewat setter**: `set_position` / `set_rotation` / `set_scale` agar SoA dirty tracking benar.
- **Cull opt-in**: `SpatialIndex` hanya jika perlu query gameplay / cull besar; **matikan** di bunny-style stress (flat list).
- **Hot path data-oriented**: kirim `NativeBuffer("f32", (n, 2))` atau objek `Buffer` Python apa pun (seperti NumPy `ndarray`, `array.array`, `memoryview`) ke `pos_xy=` agar bulk append tanpa loop Python; data `float32` contiguous disalin langsung ke Rust `NativeFrameBuffer` (dtype numerik lain atau view ber-stride dikonversi otomatis).
- **Opaque handles**: resolve textures from `Assets`; do not read raw resource fields or assume the logical `texture_id` is a GPU integer.
- **Load once**: bake reusable geometry in load hooks after bootstrap; `Assets` owns standalone textures, never borrowed render-target/font/stream attachments.

## 3. Don't

| Anti-pattern | Kenapa mahal |
| --- | --- |
| Override `draw()` untuk sprite biasa | Melewati typed queue / batch |
| 8k `NodeUnit` + `SpriteRenderer` untuk particle | Overhead tree + component |
| `z_index` unik per particle | Sort key beda → batch pecah |
| Ganti texture/tint tiap submit dalam loop | State change → run pendek |
| `dest=` pada `render_sprite` jika `pos+scale` cukup | Fallback path lebih umum |
| Assign `transform.local.position = ...` di runtime | Dirty/SoA bisa meleset |
| Panggil `rl_*` / raw GL di luar `begin_drawing` | Crash / undefined (butuh GL context) |
| Memuat raylib kedua di native | Double context (dilarang; rlgl berasal dari proses raylib utama) |

## 4. Pola yang disarankan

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
        # list of (x, y) atau Vector2 (cocok untuk ratusan sprite)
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

### 4.3 Hot path (ribuan, 60 FPS)

Sim + draw share buffer float32; biarkan ekstensi native Rust melakukan pack dan upload:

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

`Canvas2D` adalah concrete class (`Canvas2D()`) yang membungkus fungsi draw
raylib di `plyunit.rendering.canvas`. Untuk geometri dinamis gunakan
`render_custom` dengan `Canvas2D` yang disediakan beserta method
`draw_rectangle` / `draw_circle` / `draw_line`. Method primitive-submit
`Renderer` yang lama sudah dihapus tanpa alias fallback.
`SceneUnit` has no `render_submit`; put rendering in a node/system or the App.

Details: [ubr.md](ubr.md).

## 5. Entity density cheat sheet

Pilih pola sesuai jumlah objek. Salah memilih pola adalah penyebab paling umum FPS turun di Python.

| Pola | Rekomendasi jumlah | Alasan |
| --- | --- | --- |
| `NodeUnit` + `SpriteRenderer` (actor) | < 500 | Overhead scene tree dan component per node |
| `render_batch` (particles / FX) | 1.000 sampai 10.000+ | Satu call Python + native run; nol overhead `NodeUnit` per item |
| Stress test sprite homogen (8k+) | 8.000 sampai 10.000 | Flat SoA + UBR (`render_batch`), bukan 8.000 `NodeUnit` |

Jika butuh area query untuk ribuan entity, aktifkan `SpatialIndex` (diperbarui secara inkremental hanya untuk node yang bergerak).

### Karakteristik performa

- `TransformStore.sync()` berjalan sepenuhnya di native Rust SoA (`plyunit._native.transform`) dan mengembalikan `NativeBuffer("i32", (k,))` tanpa alokasi Python list.
- `SpriteRenderer` meng-cache `@Assets` per component lewat `weakref` sambil tetap me-resolve region atlas tiap frame.
- `NodeUnit` melewati loop update component untuk node yang hanya melakukan render dan meng-cache `@Window` lewat `weakref`.

Dengan 400 `NodeUnit` aktif, biaya fixed step sekitar 3 sampai 4 ms per substep, render submit sekitar 13 ms per frame, dan UBR flush di bawah 1 ms. Jika jumlah actor di atas ~500, pindahkan objek massal ke `render_batch`.

## 6. Bacaan lanjutan

- [queued-submit.md](queued-submit.md): API queue lengkap
- [ubr.md](ubr.md): `FrameBuffer` dan `ubr_submit_frame`
- [layers-sort-cull.md](layers-sort-cull.md): urutan dan culling
- [../node-rendering-guide.md](../node-rendering-guide.md): panduan `NodeUnit` rendering
