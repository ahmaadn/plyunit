# Panduan rendering plyunit

Ringkasan pipeline rendering di `plyunit` dan panduan memilih API yang tepat untuk tiap kebutuhan.

Semua dokumen engine: [../index.md](../index.md).

## Baca lebih dulu

| Dokumen | Isi |
| --- | --- |
| [ubr.md](ubr.md) | Pipeline native Rust Unified Buffer Renderer (UBR) |
| [best-practices.md](best-practices.md) | Decision tree dan performa |
| [queued-submit.md](queued-submit.md) | `render_sprite`, `render_batch`, `render_sprites`, shape, text, dan sorting |
| [layers-sort-cull.md](layers-sort-cull.md) | Pass, layer, `z_index`, Y-sort, dan frustum culling |

## Panduan terkait

| Dokumen | Isi |
| --- | --- |
| [../node-rendering-guide.md](../node-rendering-guide.md) | Pola `NodeUnit` dan `SpriteRenderer` |
| [../batch-render.md](../batch-render.md) | Flat sprite batching dan penggunaan benchmark |
| [../immediate-rendering.md](../immediate-rendering.md) | `Canvas2D` scope, texture baking, dan custom drawing |
| [../frame-execution-order.md](../frame-execution-order.md) | Urutan fixed step dan render frame |

## Alur pipeline

```text
Logika game (App.fixed_update / NodeUnit.update)
  -> TransformStore.sync() (+ update SpatialIndex jika aktif)
  -> SceneManager.render(renderer)
       NodeUnit / Component render_submit(renderer, context)
         -> FrameBuffer SoA (sprite dan shaped glyph)
         -> Custom render queue (callback render_custom)
  -> renderer.flush_all(camera)
       -> Sort run berdasarkan pass, layer, serta texture atau depth/Y-sort
       -> ubr_submit_frame(...) di Rust (expand, upload VBO, draw)
       -> eksekusi callback Canvas2D dari render_custom
```

## Memilih API rendering

| Kebutuhan | API yang disarankan |
| --- | --- |
| Satu sprite per actor | Component `SpriteRenderer` pada `NodeUnit` |
| Ratusan hingga ribuan sprite dengan satu texture | `renderer.render_batch(..., pass_name=...)` |
| Banyak sprite dengan texture berbeda-beda | `renderer.render_sprites(textures=..., positions=..., pass_name=...)` |
| Simulasi datar berjumlah sangat banyak | `renderer.render_batch(..., pos_xy=float32_array, pass_name=...)` |
| Geometri dinamis atau garis debug | `renderer.render_custom(draw_func=..., pass_name=...)` |
| Shape yang dipakai berulang kali | Bake sekali dengan `canvas.create_texture(...)`, simpan di `Assets`, lalu render sebagai sprite |
| UI screen-space | `render_*` dengan `screen_space=True` dan `Text.render(..., pass_name=...)` |

`App.update(dt)` bertanggung jawab memanggil `renderer.reset_frame()`, `window.begin_drawing()`, `scene_manager.render(renderer)`, `renderer.flush_all(camera=...)`, dan `window.end_drawing()`.

Lakukan texture baking di `on_load` atau `on_ready` setelah `pu.init()` membuka graphics context. Attachment pinjaman dari `RenderTexture`, font atlas, dan `StreamingTexture` dimiliki oleh objek induknya dan tidak boleh disimpan ke `Assets` atau dilepas secara terpisah.
