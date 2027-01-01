![plyunit](../assets/plyunit-logo-light.svg#only-light)
![plyunit](../assets/plyunit-logo-dark.svg#only-dark)

# Dokumentasi plyunit

`plyunit` adalah game engine 2D berbasis Python dan raylib, dilengkapi ekstensi native Rust terpadu (`plyunit-native`, PyO3 `abi3-py313`) dengan dukungan opsional fisika Rapier2D (`--rapier`) dan `ImGui`.

## Mulai di sini

| Dokumen | Isi |
| --- | --- |
| [getting-started.md](getting-started.md) | Instalasi, setup project, scene pertama, dan contoh game minimal |
| [engine-core.md](engine-core.md) | `App`, `Unit`/`NodeUnit`/`SceneUnit`, service, `SceneManager`, `Window` |
| [frame-execution-order.md](frame-execution-order.md) | Urutan fixed-step simulation dan render pipeline per frame |
| [configuration-schemas.md](configuration-schemas.md) | Skema JSON dan dataclass untuk app, assets, spritesheet, animation, map, tileset, dan audio |

## Sistem gameplay

| Dokumen | Isi |
| --- | --- |
| [physics.md](physics.md) | `Physics` service, `PhysicsBody`, `PhysicsArea`, `StaticBody`, collision filter, dan debug draw |
| [input-and-events.md](input-and-events.md) | `Input`, `Mouse`, `Gamepad`, `Touch`, `Signal`, dan `EventBus` |
| [imgui.md](imgui.md) | `ImGui` opsional untuk debug UI dan tool |
| [audio.md](audio.md) | SFX, music stream, 2D spatial audio, audio bank, dan `AudioSource` |
| [assets-tilemap-particles.md](assets-tilemap-particles.md) | `Assets`, `TileMapNode`, dan `ParticlePool` / `ParticleEmitter` |
| [tilemap-system.md](tilemap-system.md) | Chunk tilemap, texture baking, physics collider, dan Y-sort |
| [spatial-index.md](spatial-index.md) | `SpatialIndex` untuk area query dan off-screen culling |
| [gameplay-utilities.md](gameplay-utilities.md) | `Timer`, `TweenAnimation`, dan event animasi |

## Rendering

| Dokumen | Isi |
| --- | --- |
| [rendering/index.md](rendering/index.md) | Ringkasan rendering dan panduan memilih API |
| [rendering/best-practices.md](rendering/best-practices.md) | Decision tree rendering dan performa |
| [rendering/queued-submit.md](rendering/queued-submit.md) | `render_sprite`, `render_batch`, `render_sprites`, shape, text, dan sorting |
| [rendering/layers-sort-cull.md](rendering/layers-sort-cull.md) | Pass, layer, depth/Y-sort, dan frustum culling |
| [rendering/ubr.md](rendering/ubr.md) | Pipeline native Rust Unified Buffer Renderer (UBR) |
| [immediate-rendering.md](immediate-rendering.md) | `Canvas2D` scope, texture baking, dan custom drawing |
| [node-rendering-guide.md](node-rendering-guide.md) | Pola `NodeUnit` dan `SpriteRenderer` |
| [batch-render.md](batch-render.md) | Flat sprite batching dan penggunaan benchmark |

## Referensi

| Dokumen | Isi |
| --- | --- |
| [examples-and-cli.md](examples-and-cli.md) | Daftar CLI example dan benchmark bawaan |
| [cheatsheet.md](cheatsheet.md) | Referensi cepat untuk game loop, query, dan rendering |
| [observability/stats.md](observability/stats.md) | Counter profiling opsional untuk `Renderer`, `SceneUnit`, dan `SpatialIndex` |

## Alur frame

```text
pu.init(App, AppConfig)
  -> Window, Canvas2D, Renderer, SceneManager, Assets, Animations, Camera2D
  -> opsional Physics, ImGui, Audio

app.run()
  on_load -> push scene awal, map input, buat render pass
  loop:
    fixed_update(dt, step) (0..max_substeps_per_frame kali)
      EventBus dispatch (early)
      App.fixed_update -> SceneManager.update -> TransformStore.sync -> SceneManager.apply_pending
      on_after_update / on_end_update
      on_fixed_update -> Physics.step / Timer / TweenAnimation
      EventBus dispatch (late)
    update(dt) (sekali per wall-clock frame)
      camera.update -> renderer.reset_frame -> window.begin_drawing
      SceneManager.render -> renderer.flush_all(camera)
      ImGui.frame(dt) (jika aktif) -> window.end_drawing
```

## Instalasi

`plyunit` belum dipublikasikan ke PyPI. Clone repositori lalu jalankan shortcut bootstrap:

```bash
git clone https://github.com/ahmaadn/plyunit.git
cd plyunit
./init.sh   # memasang plyunit-cli dan menjalankan plyunit-cli init
```

Kebutuhan: [uv](https://docs.astral.sh/uv/), Python 3.13 atau lebih baru, serta (jika perlu membangun ulang `plyunit._native`) WSL Debian dengan `cargo-xwin`, `lld`, dan `clang` melalui `./scripts/build_native_wsl.sh` (Windows `_native.pyd`) atau `./scripts/build_native_linux.sh` (Linux `_native.abi3.so`). Keduanya menyertakan `rapier` dan `imgui` secara default.

Untuk memasang `plyunit` beserta optional extras (`vfs` dan `imgui`):

```bash
uv sync --package plyunit --extra all
```

Buat project standalone di dalam `projects/` dengan `plyunit-cli new my_project` dan jalankan dari mana saja dengan `plyunit-cli run my_project`. Tambahkan `--isolated` untuk menyalin `plyunit` ke `scripts/plyunit/` agar terisolasi dari perubahan engine di root (lihat [getting-started.md](getting-started.md)).
