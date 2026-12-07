# Batch render

> Panduan game: [rendering/index.md](rendering/index.md)
> Arsitektur UBR: [rendering/ubr.md](rendering/ubr.md)

## Ringkas

Banyak sprite dengan texture yang sama di-antri lewat `render_batch`
(atau `render_sprite` per item) ke **FrameBuffer SoA**, di-sort by `tex_id`,
lalu digambar dengan **satu** panggilan native `ubr_submit_frame` per flush grup.

**Tidak ada fallback Python** untuk draw sprite produksi. Extensi
`plyunit-native` wajib; tanpa itu `Renderer` fail-fast saat init.

## Aturan sort

```
FrameBuffer → sort by tex_id (opaque) / sort_key (depth/y-sort layers)
           → runs (start, count, tex_id)
           → ubr_submit_frame(...)
```

Pass dan layer diurutkan lebih dulu. Layer depth/y-sort menjaga urutan depth;
layer sprite biasa dapat dikelompokkan ulang berdasarkan texture untuk run GPU
yang panjang, sehingga `z` bukan jaminan painter order yang ketat pada layer itu.

## SoA layout (FrameBuffer)

| Buffer | dtype | shape |
| --- | --- | --- |
| `pos_xy` | float32 | `(n, 2)` |
| `size_wh` | float32 | `(n, 2)` |
| `origin_xy` | float32 | `(n, 2)` |
| `rotation_deg` | float32 | `(n,)` |
| `rgba` | uint8 | `(n, 4)` |
| `uv_rect` | float32 | `(n, 4)` UV 0–1 |
| `tex_id` | int32 | `(n,)` |
| runs | int32 | `(run_count, 3)` → `(start, count, tex_id)` |

Kapasitas default: **16384** (`MAX_SPRITES` / `max_sprites`).
`tex_id` adalah numeric GPU ID milik `UnifiedBufferBatch`; sedangkan `texture_id`
pada handle texture adalah string asset ID logis. `UnifiedBufferBatch.texture_id(handle)`
me-resolve numeric ID tanpa menggandengkan `FrameBuffer` ke field texture mentah.

## C / plyunit-native

- Package: **`plyunit-native`** (dependensi inti)
- Module: `plyunit._native.batch` (`plyunit.native.load_batch`)
- API: `ubr_init` / `ubr_submit_frame` / `ubr_shutdown` / `set_rlgl`
- Wire: `plyunit._bootstrap.init` mengonstruksi `Window`, `Canvas2D()`, dan `UnifiedBufferBatch()` → `Renderer(canvas=…, ubr=…)`

```bash
uv sync --package plyunit
```

| Condition | Path |
| --- | --- |
| Extension + binding OK | `ubr_submit_frame` (satu-satunya path) |
| Extension hilang / gagal load | `RuntimeError` di `Renderer` init — **bukan** silent Python |

## Bunny performance targets

Penerimaan utama: flat `render_batch` (bukan 8k NodeUnit), dengan
**SpatialIndex OFF**. Jalankan script benchmark langsung dari root
repositori; tidak ada console entry point bunny. `--pass-ratio 1.0`
memastikan target eksak (profil `strict` default mengizinkan rasio 0.95).

```bash
# 8000 sprites @ >=60 FPS
uv run python benchmarks/bunny_benchmark.py \
  --bunnies 8000 --target-bunnies 8000 --max-bunnies 8000 \
  --target-fps 60 --fps-mode capped --duration-seconds 10 \
  --profile strict --pass-ratio 1.0 \
  --report-file bunny_8k_60.txt --no-overlay --no-keyboard-controls

# 10000 sprites @ >=30 FPS
uv run python benchmarks/bunny_benchmark.py \
  --bunnies 10000 --target-bunnies 10000 --max-bunnies 10000 \
  --target-fps 30 --fps-mode capped --duration-seconds 10 \
  --profile strict --pass-ratio 1.0 \
  --report-file bunny_10k_30.txt --no-overlay --no-keyboard-controls
```

Setiap perintah keluar dengan status non-zero jika rata-rata fase target gagal
memenuhi batas FPS-nya. Lihat [perf/regression-check.md](perf/regression-check.md).

All benchmark reports: `benchmarks/reports/*_<YYYYMMDD_HHMMSS>.txt`.

Catat CPU/GPU/OS saat menyimpan hasil benchmark.

## Hot path recipe

```python
# sim: float32 (n,2)
renderer.render_batch(
    texture=tex,
    pass_name="world",
    positions=pos_xy,
    pos_xy=pos_xy,
    layer=0,
    z=0,
)
```

## See also

- [rendering/ubr.md](rendering/ubr.md)
- [architecture-plan-alignment.md](architecture-plan-alignment.md)
