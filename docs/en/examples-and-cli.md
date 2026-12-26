# Examples and CLI entry points

The `examples/` and `benchmarks/` directories live at the monorepo root.

## Run examples

```bash
# List available examples
uv run plyunit-example --list
# or
uv run python examples/cli.py --list

# Run by flag
uv run plyunit-example --shapes
uv run plyunit-example --physics
uv run plyunit-example --example shapes
```

## Available flags

| Flag | Topic |
| --- | --- |
| `--input` | Keyboard polling and `NodeUnit` movement |
| `--event-bus-input` | `EventBus` with keyboard and mouse events |
| `--gamepad` | Gamepad polling, sticks, triggers, and vibration |
| `--imgui` | `ImGui` debug UI overlay |
| `--shapes` | Primitive shapes baked to textures |
| `--ysort` | Y-sorting |
| `--blend-modes` | Blend modes |
| `--shader` | Custom shaders |
| `--scissor` | Scissor clipping |
| `--scissor-camera` | Scissor clipping with `Camera2D` |
| `--render-target` | Offscreen `RenderTexture` |
| `--stencil` | Stencil masking |
| `--streaming-texture` | Streaming / PBO texture updates |
| `--text-font` | Fonts and text rendering |
| `--particles` | `ParticlePool` and `ParticleEmitter` |
| `--physics` | `Physics` bodies, areas, and colliders |
| `--assets` | Asset loading |
| `--texture-atlas` | In-memory texture atlas |
| `--transition-scene` | Scene `push`, `pop`, and transitions |
| `--tween` | `Timer` and `TweenAnimation` |
| `--window` | Display modes, `ScaleMode`, VSync, and screenshots |

## Benchmarks

```bash
uv run python benchmarks/bunny_benchmark.py
uv run python benchmarks/node_benchmark/main.py
uv run python benchmarks/physics_benchmark.py
uv run python benchmarks/shapes_benchmark.py
```

Reports are saved to `benchmarks/reports/*_<YYYYMMDD_HHMMSS>.txt`. See [batch-render.md](batch-render.md) for sprite-batching benchmark options.

## Related guides

| Topic | Document |
| --- | --- |
| Setup & minimal game | [getting-started.md](getting-started.md) |
| Physics | [physics.md](physics.md) |
| Input & events | [input-and-events.md](input-and-events.md) |
| ImGui | [imgui.md](imgui.md) |
| Immediate rendering | [immediate-rendering.md](immediate-rendering.md) |
| Batch rendering | [rendering/index.md](rendering/index.md) |
