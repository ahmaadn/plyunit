# Batch rendering

Panduan game: [rendering/index.md](rendering/index.md).  
Arsitektur UBR: [rendering/ubr.md](rendering/ubr.md).

## Ringkasan

Sprite dengan texture yang sama diantrekan lewat `render_batch` (atau `render_sprite` per item) ke dalam `FrameBuffer` Structure-of-Arrays (SoA), diurutkan berdasarkan texture ID, lalu digambar dengan satu pemanggilan native `ubr_submit_frame` per flush group.

`plyunit-native` wajib terpasang. Jika ekstensi native tidak ada, `Renderer` langsung memunculkan `RuntimeError` saat inisialisasi.

## Aturan sort

```text
FrameBuffer -> sort berdasarkan tex_id (layer biasa) atau sort_key (layer depth/Y-sort)
            -> run berurutan (start, count, tex_id)
            -> ubr_submit_frame(...)
```

Pass dan layer diurutkan lebih dulu. Layer dengan depth atau Y-sort mempertahankan urutan depth, sedangkan layer sprite biasa dikelompokkan ulang berdasarkan texture agar GPU run lebih panjang.

## Layout SoA FrameBuffer

| Buffer | dtype | shape |
| --- | --- | --- |
| `pos_xy` | `float32` | `(n, 2)` |
| `size_wh` | `float32` | `(n, 2)` |
| `origin_xy` | `float32` | `(n, 2)` |
| `rotation_deg` | `float32` | `(n,)` |
| `rgba` | `uint8` | `(n, 4)` |
| `uv_rect` | `float32` | `(n, 4)` |
| `tex_id` | `int32` | `(n,)` |
| runs | `int32` | `(run_count, 3)` berisi `(start, count, tex_id)` |

Kapasitas default adalah `16384` sprite (`AppConfig.max_sprites`).

## Bunny benchmark

Jalankan benchmark sprite batching dari root monorepo (biarkan `SpatialIndex` nonaktif saat mengukur flat batch):

```bash
# 8000 sprite pada >= 60 FPS
uv run python benchmarks/bunny_benchmark.py \
  --bunnies 8000 --target-bunnies 8000 --max-bunnies 8000 \
  --target-fps 60 --fps-mode capped --duration-seconds 10 \
  --profile strict --pass-ratio 1.0 \
  --report-file bunny_8k_60.txt --no-overlay --no-keyboard-controls

# 10000 sprite pada >= 30 FPS
uv run python benchmarks/bunny_benchmark.py \
  --bunnies 10000 --target-bunnies 10000 --max-bunnies 10000 \
  --target-fps 30 --fps-mode capped --duration-seconds 10 \
  --profile strict --pass-ratio 1.0 \
  --report-file bunny_10k_30.txt --no-overlay --no-keyboard-controls
```

Laporan hasil tersimpan di `benchmarks/reports/*_<YYYYMMDD_HHMMSS>.txt`.

## Pola hot path

Kirim objek `Buffer` Python `(n, 2)` apa pun — seperti `NativeBuffer("f32", (n, 2))`, NumPy `ndarray`, `array.array`, atau `memoryview` — langsung ke parameter `pos_xy=` untuk menghindari loop Python per sprite (`float32` contiguous memakai jalur baca zero-copy; dtype numerik lain atau view ber-stride dikonversi otomatis):

```python
renderer.render_batch(
    texture=tex,
    pass_name="world",
    pos_xy=pos_xy,
    scale=1.0,
    rotation=0.0,
    layer=0,
    z=0,
)
```
