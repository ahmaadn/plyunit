# Examples dan CLI

Direktori `examples/` dan `benchmarks/` berada di root monorepo.

## Menjalankan example

```bash
# Lihat daftar example yang tersedia
uv run plyunit-example --list
# atau
uv run python examples/cli.py --list

# Jalankan dengan flag
uv run plyunit-example --shapes
uv run plyunit-example --physics
uv run plyunit-example --example shapes
```

## Daftar flag

| Flag | Topik |
| --- | --- |
| `--input` | Keyboard polling dan pergerakan `NodeUnit` |
| `--event-bus-input` | `EventBus` dengan event keyboard dan mouse |
| `--gamepad` | Gamepad polling, analog stick, trigger, dan vibration |
| `--imgui` | Debug UI overlay dengan `ImGui` |
| `--shapes` | Primitive shape yang di-bake ke texture |
| `--ysort` | Y-sorting |
| `--blend-modes` | Blend mode |
| `--shader` | Custom shader |
| `--scissor` | Scissor clipping |
| `--scissor-camera` | Scissor clipping dengan `Camera2D` |
| `--render-target` | Offscreen `RenderTexture` |
| `--stencil` | Stencil masking |
| `--streaming-texture` | Update texture streaming / PBO |
| `--text-font` | Font dan text rendering |
| `--particles` | `ParticlePool` dan `ParticleEmitter` |
| `--physics` | `Physics` body, area, dan collider |
| `--assets` | Memuat asset |
| `--texture-atlas` | Texture atlas di memori |
| `--transition-scene` | `push`, `pop`, dan transisi scene |
| `--tween` | `Timer` dan `TweenAnimation` |
| `--window` | Display mode, `ScaleMode`, VSync, dan screenshot |

## Benchmark

```bash
uv run python benchmarks/bunny_benchmark.py
uv run python benchmarks/node_benchmark/main.py
uv run python benchmarks/physics_benchmark.py
uv run python benchmarks/shapes_benchmark.py
```

Laporan hasil tersimpan di `benchmarks/reports/*_<YYYYMMDD_HHMMSS>.txt`. Lihat [batch-render.md](batch-render.md) untuk opsi benchmark sprite batching.

## Panduan terkait

| Topik | Dokumen |
| --- | --- |
| Setup & game minimal | [getting-started.md](getting-started.md) |
| Physics | [physics.md](physics.md) |
| Input & event | [input-and-events.md](input-and-events.md) |
| ImGui | [imgui.md](imgui.md) |
| Immediate rendering | [immediate-rendering.md](immediate-rendering.md) |
| Batch rendering | [rendering/index.md](rendering/index.md) |
