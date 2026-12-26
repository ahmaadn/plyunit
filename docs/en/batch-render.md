# Batch rendering

Game guide: [rendering/index.md](rendering/index.md).  
UBR architecture: [rendering/ubr.md](rendering/ubr.md).

## Overview

Sprites sharing the same texture are queued through `render_batch` (or individual `render_sprite` calls) into the `FrameBuffer` Structure-of-Arrays (SoA), sorted by texture ID, and drawn with one native `ubr_submit_frame` call per flush group.

`plyunit-native` is required. If the native extension is missing, `Renderer` raises a `RuntimeError` at init.

## Sort rules

```text
FrameBuffer -> sort by tex_id (ordinary layers) or sort_key (depth/Y-sort layers)
            -> contiguous runs (start, count, tex_id)
            -> ubr_submit_frame(...)
```

Passes and layers are ordered first. Depth and Y-sort layers preserve depth order, while ordinary sprite layers regroup by texture for longer GPU runs.

## FrameBuffer SoA layout

| Buffer | dtype | shape |
| --- | --- | --- |
| `pos_xy` | `float32` | `(n, 2)` |
| `size_wh` | `float32` | `(n, 2)` |
| `origin_xy` | `float32` | `(n, 2)` |
| `rotation_deg` | `float32` | `(n,)` |
| `rgba` | `uint8` | `(n, 4)` |
| `uv_rect` | `float32` | `(n, 4)` |
| `tex_id` | `int32` | `(n,)` |
| runs | `int32` | `(run_count, 3)` as `(start, count, tex_id)` |

Default capacity is `16384` sprites (`AppConfig.max_sprites`).

## Bunny benchmark

Run the sprite-batching benchmark from the monorepo root (keep `SpatialIndex` off when benchmarking flat batches):

```bash
# 8000 sprites at >= 60 FPS
uv run python benchmarks/bunny_benchmark.py \
  --bunnies 8000 --target-bunnies 8000 --max-bunnies 8000 \
  --target-fps 60 --fps-mode capped --duration-seconds 10 \
  --profile strict --pass-ratio 1.0 \
  --report-file bunny_8k_60.txt --no-overlay --no-keyboard-controls

# 10000 sprites at >= 30 FPS
uv run python benchmarks/bunny_benchmark.py \
  --bunnies 10000 --target-bunnies 10000 --max-bunnies 10000 \
  --target-fps 30 --fps-mode capped --duration-seconds 10 \
  --profile strict --pass-ratio 1.0 \
  --report-file bunny_10k_30.txt --no-overlay --no-keyboard-controls
```

Reports are written to `benchmarks/reports/*_<YYYYMMDD_HHMMSS>.txt`.

## Hot-path recipe

Pass any `(n, 2)` Python `Buffer` — such as `NativeBuffer("f32", (n, 2))`, NumPy `ndarray`, `array.array`, or `memoryview` — directly to `pos_xy=` to skip per-sprite Python loops (contiguous `float32` uses the zero-copy read path; other numeric dtypes or strided views are converted automatically):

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
