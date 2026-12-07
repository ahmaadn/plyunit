# Scope Canvas2D, Baking Texture, dan Gambar Langsung

`Canvas2D` menyediakan primitif gambar immediate-mode beserta mode state GPU berbasis `ContextDecorator` (`blend_mode`, `texture_mode`, `scissor_mode`, `shader_mode`, `stencil_mode`) serta pembuatan texture offscreen tanpa boilerplate (`create_texture`). Renderer saat ini tidak memiliki `RenderPipeline.IMMEDIATE`, `set_immediate`, maupun penjadwal callback immediate.

Gunakan `render_sprite`, `render_batch`, `render_sprites`, dan shaped text untuk konten yang dipakai ulang. Gunakan `render_custom` untuk geometri dinamis dan pekerjaan Canvas; mode scope `Canvas2D` menambahkan manajemen state yang aman terhadap error (`ExitStack` + `ContextDecorator`) saat callback memerlukannya.

## Queued custom drawing

`render_custom` adalah cara teraman untuk menjadwalkan pekerjaan `Canvas2D` karena menjaga callback tetap berada dalam urutan render-pass, layer, state, dan depth:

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

Callback custom dapat memutus batch sprite di sekitarnya. Utamakan texture hasil cache `canvas.create_texture` dan `render_sprite` / `render_batch` untuk bentuk yang dipakai ulang. Method submit primitif `Renderer` yang lama sudah dihapus; geometri dinamis/debug masuk ke custom callback. Panggil hanya method `Canvas2D` di dalam callback, jangan method submit/flush renderer.

## Baking texture yang dipakai ulang (`create_texture`) & caching

Gunakan `canvas.create_texture(...)` untuk membake perintah gambar `Canvas2D` (termasuk `blend_mode` dan `shader_mode`) menjadi `Texture2D` mandiri tanpa boilerplate `RenderTexture` / `ImageFlipVertical` / cleanup:

```python
# Bake sekali di on_load / on_ready lalu simpan ke cache Assets (atau atribut self).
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

> **Penting (Caching Texture):** Disarankan **tidak** memanggil `create_texture` setiap frame di dalam `update(dt)` untuk membuat texture yang sama. Setiap pemanggilan membake render target GPU, membaca piksel ke CPU, dan mengunggah `Texture2D` baru. Selalu bake sekali (misalnya di `on_load` / `on_ready`), simpan hasilnya ke cache (`Assets.store_texture(...)` atau atribut instance), lalu gunakan ulang lewat `render_sprite`, `render_batch`, atau `draw_texture`.

## Pemakaian langsung

Mode scope `Canvas2D` tidak menjadwalkan dirinya sendiri dan tidak memvalidasi siklus hidup drawing raylib. Pemanggilan langsung hanya valid saat aplikasi berada di dalam konteks drawing yang aktif, misalnya kode terkontrol di dalam `App.update(dt)`:

```python
with self.canvas.scissor_mode(20, 20, 200, 120):
    self.canvas.draw_rectangle(rect=(24, 24, 80, 40), color=(40, 80, 140, 255))
```

`Canvas2D` adalah kelas konkret (`Canvas2D()`) yang membungkus fungsi gambar raylib di `plyunit.rendering.canvas`. Handle resource (`Texture2D`, `RenderTexture`, `Shader`, `Font`, `Image`, `StreamingTexture`) berada di `plyunit.handler` dan diekspor ulang dari `plyunit`.

Jangan memanggil method gambar `Canvas2D`, raylib, atau OpenGL mentah dari kode fixed-update maupun di luar `window.begin_drawing()` / `window.end_drawing()`. Pembuatan resource berbeda dari penggambaran ke layar: bake/load texture di `on_load` / `on_ready` setelah bootstrap membuka konteks grafis.

## Context manager & decorator

Seluruh kelas mode `Canvas2D` mewarisi `ContextDecorator` (bisa dipakai sebagai `with canvas.<mode>(...):`, `@canvas.<mode>(...)`, atau secara imperatif lewat `.begin()` / `.end()`):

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

Operasi gambar umum:

```python
canvas.draw_circle(center=(x, y), radius=r, color=color)
canvas.draw_rectangle(rect=(x, y, w, h), color=color)
canvas.draw_line(start=(x1, y1), end=(x2, y2), color=color)
canvas.draw_texture(texture=tex, pos=(x, y), tint=tint)
```

## Tradeoff

| Typed queue | `Canvas2D` langsung |
| --- | --- |
| Urutan layer, depth, dan render-pass | Pemanggil mengontrol titik eksekusi |
| Dukungan culling scene | Tidak ada culling otomatis |
| FrameBuffer sprite dan batching native UBR | Tidak masuk batch UBR sprite |
| Default untuk rendering gameplay | Efek khusus, mask, tools, kerja offscreen |

Untuk ribuan sprite homogen, gunakan `Renderer.render_batch` dengan jalur native UBR alih-alih gambar langsung.

## Urutan draw aplikasi

Pipeline render dimiliki oleh pengguna; letaknya di dalam `App.update(dt)`:

```text
renderer.reset_frame()
window.begin_drawing() / clear
SceneManager.render(renderer)
...submission level-app / pemanggilan Canvas2D terkontrol...
renderer.flush_all(camera=...)
ImGui.frame(dt)                # opsional, bila imgui aktif
window.end_drawing()
```

## Hal yang perlu diperhatikan

| Masalah | Panduan |
| --- | --- |
| `Canvas2D` langsung di luar konteks drawing | Tidak didukung; gunakan `render_custom` atau fase drawing terkontrol |
| Memanggil `create_texture` tiap frame | Hindari membuat ulang texture yang sama tiap frame; bake sekali lalu cache |
| Nested stencil | Tidak didukung |
| Nested scissor | Scope mengganti area clip (atau beririsan saat `intersect=True`) dan memulihkan parent saat keluar |
| Callback custom berat | Dapat memutus batching; utamakan texture cache dan submission sprite |
| Urutan ImGui | ImGui terpisah dan dirender lewat `ImGui.frame(dt)` setelah `flush_all` |
| Attachment pinjaman | Jangan simpan attachment render-target/font/stream ke `Assets`; bebaskan pemiliknya setelah draw selesai |

## Lihat juga

- [rendering/index.md](rendering/index.md)
- [rendering/queued-submit.md](rendering/queued-submit.md)
- [imgui.md](imgui.md)
