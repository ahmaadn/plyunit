# plyunit

A 2D game engine for Python (`>=3.13`) built on `raylib` and a unified native Rust extension (`plyunit-native`, PyO3 `abi3-py313`), with optional `Rapier2D` physics and `ImGui` support.

**Status:** Active development (`v1.1.0`, not yet published to PyPI).  
**License:** [GPL-3.0](https://github.com/ahmaadn/plyunit/blob/main/LICENSE) (copyleft — distributed games and forks must comply with GPL-3.0).

## Why plyunit

- **Rust-backed rendering:** Sprite batching, framebuffers, particles, transforms, and contiguous buffers run in the compiled `plyunit._native` extension on top of `raylib` rather than pure-Python draw loops.
- **No mandatory NumPy dependency, full Buffer interop:** The engine does not depend on NumPy; user code can freely pass NumPy `ndarray`s (any numeric dtype or strided view) or any Python `Buffer` (`NativeBuffer`, `array.array`, `memoryview`).
- **Explicit lifecycle:** Games compose `App`, `SceneUnit`, `NodeUnit`, and `Component` and drive stepping and rendering explicitly in `fixed_update(dt, step)` and `update(dt)`.
- **Lazy optional extras:** `plyunit-vfs` (`vfs` extra) and `imgui-bundle` (`imgui` extra) are not imported by `import plyunit` unless used. Physics runs in the compiled Rust extension (`rapier2d` Cargo feature).
- **What it does not do:** There is no visual editor and no pure-Python draw fallback — `Renderer` fails fast if `plyunit._native` cannot be loaded.

## Install

`plyunit` is currently installed from the [monorepo](https://github.com/ahmaadn/plyunit) using [uv](https://docs.astral.sh/uv/) and requires Python `>=3.13` (plus WSL Debian with `cargo-xwin`, `lld`, and `clang` when rebuilding `plyunit._native.pyd`):

```bash
git clone https://github.com/ahmaadn/plyunit.git
cd plyunit
uv sync --package plyunit
```

Optional extras (`vfs`, `imgui`, `all`):

```bash
uv sync --package plyunit --extra all
```

## Quick start

```python
import plyunit as pu


class Main(pu.SceneUnit):
    def on_load(self) -> None:
        node = pu.NodeUnit(name="Hero")
        node.transform.set_position(100, 100)
        self.root.attach(node)


class App(pu.App):
    def on_load(self) -> None:
        self.scene_manager.push(Main())

    def fixed_update(self, dt: float, step: int) -> None:
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background(self.config.background_color)
        self.scene_manager.render(self.renderer)
        self.renderer.flush_all()
        self.window.end_drawing()


pu.init(App(), pu.AppConfig(title="Game")).run()
```

The engine owns frame timing and fixed-step scheduling; your `update(dt)` hook owns the render pass. See the [hook migration & contract guide](https://github.com/ahmaadn/plyunit/blob/main/docs/en/migration.md) for details.

## Native extension & platform notes

- `plyunit-native` builds `plyunit._native` from Rust sources (`buffer`, `batch`, `fb`, `mesh`, `particle`, `transform`, plus `physics` and `imgui` by default) via PyO3 `abi3-py313` using `./scripts/build_native_wsl.sh` (Windows `_native.pyd`) or `./scripts/build_native_linux.sh` (Linux `_native.abi3.so`), keeping `target/` under `$HOME/.cache/`. Pass `--rapier` or `--imgui` to build only one optional feature. See [plyunit-native](https://github.com/ahmaadn/plyunit/blob/main/packages/plyunit-native/README.md).
- Regression benchmarks in [`benchmarks/bunny_benchmark.py`](https://github.com/ahmaadn/plyunit/blob/main/benchmarks/bunny_benchmark.py) (`uv run --no-sync python -m benchmarks.bunny_benchmark`) target 8,000 sprites at >=60 FPS and 10,000 sprites at >=30 FPS.

## Documentation & development

- English docs: [docs/en/](https://github.com/ahmaadn/plyunit/tree/main/docs/en) ([Getting started](https://github.com/ahmaadn/plyunit/blob/main/docs/en/getting-started.md), [Engine core](https://github.com/ahmaadn/plyunit/blob/main/docs/en/engine-core.md), [Cheatsheet](https://github.com/ahmaadn/plyunit/blob/main/docs/en/cheatsheet.md))
- Indonesian docs: [docs/id/](https://github.com/ahmaadn/plyunit/tree/main/docs/id)

Run package tests from the monorepo root:

```bash
uv run --no-sync --package plyunit pytest
```
