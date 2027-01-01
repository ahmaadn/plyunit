# Unified Buffer Renderer (UBR)

`plyunit` menggambar seluruh sprite dan glyph text melalui `plyunit-native`, yaitu ekstensi Rust PyO3 (`abi3-py313`) yang melakukan ekspansi quad, upload vertex buffer, dan draw call dalam satu pemanggilan FFI per flush group (`ubr_submit_frame`). Tidak ada fallback pure-Python untuk menggambar sprite.

## Instalasi dan build

`uv sync` di Windows memasang `plyunit-native` sebagai paket metadata ringan dan tidak mengompilasi Rust di Windows. Untuk membangun atau membangun ulang `plyunit._native.pyd`, jalankan script cross-compile di WSL Debian (seluruh artefak Rust tetap berada di WSL `$HOME/.cache/`):

```bash
sudo apt update && sudo apt install -y lld clang   # sekali saja di WSL Debian
./scripts/build_native_wsl.sh
plyunit-cli verify
```

Jika ekstensi native tidak ditemukan saat runtime, `Renderer` langsung memunculkan `RuntimeError` ketika inisialisasi.

## Cara kerja UBR

1. Pemanggilan `render_sprite`, `render_batch`, `render_sprites`, dan `render_shaped_text` memasukkan data sprite beserta koordinat UV ke dalam `FrameBuffer` Structure-of-Arrays (SoA) native Rust.
2. `Renderer.flush_all()` mengelompokkan item berdasarkan pass dan layer, lalu mengurutkannya berdasarkan GPU texture ID numerik (atau depth/Y-sort key jika diaktifkan).
3. Setiap run yang berurutan dikirim lewat `UnifiedBufferBatch` ke `plyunit._native.batch.ubr_submit_frame(...)` untuk ekspansi quad, upload VBO, dan rendering di Rust.

`UnifiedBufferBatch.submit_frame` menerima `NativeBuffer`, `NativeArrayView`, NumPy `ndarray` (berbagai dtype numerik maupun view ber-stride), atau objek `Buffer` PEP 3118 apa pun. Buffer contiguous dengan dtype `float32`/`uint8`/`int32`/`uint32` sesuai kolom target memakai jalur baca zero-copy.

`Texture2D.texture_id` adalah string ID aset logis, sedangkan `UnifiedBufferBatch.texture_id(handle)` menerjemahkannya menjadi GPU texture ID numerik untuk batching.

Kapasitas default `FrameBuffer` adalah `16384` sprite (`AppConfig.max_sprites`).
