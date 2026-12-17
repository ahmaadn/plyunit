# Unified Buffer Renderer (UBR)

`plyunit` menggambar seluruh sprite dan glyph text melalui `plyunit-native`, yaitu ekstensi C yang melakukan ekspansi quad, upload vertex buffer, dan draw call dalam satu pemanggilan FFI per flush group (`ubr_submit_frame`). Tidak ada fallback pure-Python untuk menggambar sprite.

## Instalasi dan build

`plyunit-native` otomatis dikompilasi saat Anda menjalankan `./init.sh` atau `uv sync`:

- Jika compiler C (`cl`, `gcc`, atau `clang`) tersedia di `PATH`, modul `.pyd` atau `.so` langsung dibuat dan dipasang ke `plyunit`. Di Windows, MinGW-w64 `gcc` dipilih otomatis jika MSVC tidak ada.
- Jika ekstensi native tidak ditemukan saat runtime, `Renderer` langsung memunculkan `RuntimeError` ketika inisialisasi.

Jika Anda baru memasang compiler C setelah `uv sync` sebelumnya, kompilasi ulang ekstensi dengan:

```bash
uv sync --reinstall-package plyunit-native
./verify.sh
```

## Cara kerja UBR

1. Pemanggilan `render_sprite`, `render_batch`, `render_sprites`, dan `render_shaped_text` memasukkan data sprite beserta koordinat UV ke dalam `FrameBuffer` Structure-of-Arrays (SoA).
2. `Renderer.flush_all()` mengelompokkan item berdasarkan pass dan layer, lalu mengurutkannya berdasarkan GPU texture ID numerik (atau depth/Y-sort key jika diaktifkan).
3. Setiap run yang berurutan dikirim lewat `UnifiedBufferBatch` ke `plyunit._native.batch.ubr_submit_frame(...)` untuk ekspansi quad, upload VBO, dan rendering di C.

`Texture2D.texture_id` adalah string ID aset logis, sedangkan `UnifiedBufferBatch.texture_id(handle)` menerjemahkannya menjadi GPU texture ID numerik untuk batching.

Kapasitas default `FrameBuffer` adalah `16384` sprite (`AppConfig.max_sprites`).
