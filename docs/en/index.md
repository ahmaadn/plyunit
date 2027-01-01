![plyunit](../assets/plyunit-logo-light.svg#only-light)
![plyunit](../assets/plyunit-logo-dark.svg#only-dark)

# plyunit documentation

`plyunit` is a Python 2D game engine built on raylib, with a unified native Rust extension (`plyunit-native`, PyO3 `abi3-py313`) supporting optional Rapier2D physics (`--rapier`) and `ImGui`.

## Start here

| Document | Contents |
| --- | --- |
| [getting-started.md](getting-started.md) | Install, project setup, first scene, minimal game |
| [engine-core.md](engine-core.md) | `App`, `Unit`/`NodeUnit`/`SceneUnit`, services, `SceneManager`, `Window` |
| [frame-execution-order.md](frame-execution-order.md) | Fixed-step simulation and per-frame render order |
| [configuration-schemas.md](configuration-schemas.md) | JSON and dataclass schemas for app, assets, spritesheets, animations, maps, tilesets, and audio |

## Gameplay systems

| Document | Contents |
| --- | --- |
| [physics.md](physics.md) | `Physics` service, `PhysicsBody`, `PhysicsArea`, `StaticBody`, collision filters, debug draw |
| [input-and-events.md](input-and-events.md) | `Input`, `Mouse`, `Gamepad`, `Touch`, `Signal`, and `EventBus` |
| [imgui.md](imgui.md) | Optional `ImGui` debug and tool UI |
| [audio.md](audio.md) | SFX, music streams, 2D spatial audio, audio banks, `AudioSource` |
| [assets-tilemap-particles.md](assets-tilemap-particles.md) | `Assets`, `TileMapNode`, and `ParticlePool` / `ParticleEmitter` |
| [tilemap-system.md](tilemap-system.md) | Tilemap chunks, texture baking, physics colliders, and Y-sorting |
| [spatial-index.md](spatial-index.md) | `SpatialIndex` for area queries and off-screen culling |
| [gameplay-utilities.md](gameplay-utilities.md) | `Timer`, `TweenAnimation`, and animation events |

## Rendering

| Document | Contents |
| --- | --- |
| [rendering/index.md](rendering/index.md) | Rendering overview and API selection guide |
| [rendering/best-practices.md](rendering/best-practices.md) | Rendering decision tree and performance |
| [rendering/queued-submit.md](rendering/queued-submit.md) | `render_sprite`, `render_batch`, `render_sprites`, shapes, text, and sorting |
| [rendering/layers-sort-cull.md](rendering/layers-sort-cull.md) | Passes, layers, depth/Y-sort, and frustum culling |
| [rendering/ubr.md](rendering/ubr.md) | Unified Buffer Renderer (UBR) native Rust pipeline |
| [immediate-rendering.md](immediate-rendering.md) | `Canvas2D` scopes, texture baking, and custom drawing |
| [node-rendering-guide.md](node-rendering-guide.md) | `NodeUnit` and `SpriteRenderer` patterns |
| [batch-render.md](batch-render.md) | Flat sprite batching and benchmark usage |

## Reference

| Document | Contents |
| --- | --- |
| [examples-and-cli.md](examples-and-cli.md) | Running the bundled CLI examples and benchmarks |
| [cheatsheet.md](cheatsheet.md) | Quick reference for the game loop, queries, and rendering |
| [observability/stats.md](observability/stats.md) | Opt-in profiling counters for `Renderer`, `SceneUnit`, and `SpatialIndex` |

## Frame flow overview

```text
pu.init(App, AppConfig)
  -> Window, Canvas2D, Renderer, SceneManager, Assets, Animations, Camera2D
  -> optional Physics, ImGui, Audio

app.run()
  on_load -> push initial scene, map input, configure render passes
  loop:
    fixed_update(dt, step) (0..max_substeps_per_frame times)
      EventBus dispatch (early)
      App.fixed_update -> SceneManager.update -> TransformStore.sync -> SceneManager.apply_pending
      on_after_update / on_end_update
      on_fixed_update -> Physics.step / Timer / TweenAnimation
      EventBus dispatch (late)
    update(dt) (once per wall-clock frame)
      camera.update -> renderer.reset_frame -> window.begin_drawing
      SceneManager.render -> renderer.flush_all(camera)
      ImGui.frame(dt) (if enabled) -> window.end_drawing
```

## Installation

`plyunit` is not published to PyPI. Clone the repository and run the bootstrap shortcut:

```bash
git clone https://github.com/ahmaadn/plyunit.git
cd plyunit
./init.sh   # installs plyunit-cli and runs plyunit-cli init
```

Requirements: [uv](https://docs.astral.sh/uv/), Python 3.13 or newer, and (when rebuilding `plyunit._native`) WSL Debian with `cargo-xwin`, `lld`, and `clang` via `./scripts/build_native_wsl.sh` (Windows `_native.pyd`) or `./scripts/build_native_linux.sh` (Linux `_native.abi3.so`). Both include `rapier` and `imgui` by default.

To install `plyunit` with optional extras (`vfs` and `imgui`):

```bash
uv sync --package plyunit --extra all
```

Create a standalone project inside `projects/` with `plyunit-cli new my_project` and run it from anywhere with `plyunit-cli run my_project`. Pass `--isolated` to embed a standalone copy of `plyunit` inside `scripts/plyunit/` (see [getting-started.md](getting-started.md)).
