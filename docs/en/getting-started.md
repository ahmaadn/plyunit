# Getting started

How to install `plyunit`, scaffold a project, and run your first scene.

`plyunit` is not published to PyPI yet. Install it directly from the monorepo.

## 1. Requirements

- [uv](https://docs.astral.sh/uv/)
- Python 3.13 or newer
- When rebuilding `plyunit._native` from source: WSL Debian with `cargo-xwin`, `lld`, and `clang` via `./scripts/build_native_wsl.sh` (Windows `_native.pyd`), or `cargo` and `cc` via `./scripts/build_native_linux.sh` (Linux `_native.abi3.so`). Both include `rapier` and `imgui` by default; pass `--rapier` or `--imgui` to build only one optional feature.

## 2. Install

Clone the repository and run `./init.sh` (installs `plyunit-cli` globally and delegates to `plyunit-cli init`):

```bash
git clone https://github.com/ahmaadn/plyunit.git
cd plyunit
./init.sh
```

`plyunit-cli init` configures git hooks, runs `uv sync` (which installs `plyunit[all]` and dev tools), and verifies the installation (including `plyunit._native.pyd`). You can re-run `plyunit-cli verify` anytime to check the environment.

Without bash (PowerShell):

```powershell
uv tool install --editable packages/plyunit-cli
plyunit-cli init
```

Core dependencies are `raylib` and `plyunit-native` (Rust PyO3 `abi3-py313` extension built via `./scripts/build_native_wsl.sh` for Windows or `./scripts/build_native_linux.sh` for Linux). Both scripts include the built-in Rust + Rapier2D physics feature (`plyunit._native.physics`) and native ImGui renderer (`plyunit._native.imgui`) by default; pass `--rapier` or `--imgui` to build only one. The engine itself does not require NumPy as a dependency, and user game code is completely free to use NumPy `ndarray`s (any numeric dtype or strided view) or any Python `Buffer` seamlessly with engine buffer APIs. Optional `ImGui` Python bindings (`imgui-bundle`) are available as an extra:

```bash
uv sync --package plyunit --extra all
```

## 3. Create a new project

Scaffold a standalone project in `projects/<name>` (excluded from the root `uv.lock`, with its own `.venv` and `uv.lock`):

```bash
plyunit-cli new my_project
plyunit-cli run my_project   # from anywhere (auto-detects entry via plyunit-build.json)
```

From inside the project directory, omit the name:

```bash
cd projects/my_project
plyunit-cli run
```

By default, the project references the root `packages/*` via editable local paths (engine changes apply immediately):

```text
projects/my_project/
  main.py                 # entrypoint (configured in plyunit-build.json)
  scripts/                # game Python modules (main_scene.py, player.py, ...)
  data/                   # assets (images, audio, maps)
  plyunit-build.json      # entry & build config used by plyunit-cli and plyunit-build
  pyproject.toml          # standalone project metadata (editable path to ../../packages/*)
  uv.lock                 # project-local lockfile
  .gitignore
```

To decouple your project from root engine edits, pass `--isolated`:

```bash
plyunit-cli new my_project --isolated
```

This copies the `plyunit` source and compiled `.pyd`/`.so` extension into `scripts/plyunit/` and keeps only core external dependencies in `pyproject.toml`:

```text
projects/my_project/
  main.py                 # entrypoint (prefers scripts/plyunit at runtime)
  scripts/
  scripts/plyunit/        # standalone plyunit copy
  data/
  plyunit-build.json
  pyproject.toml
  uv.lock
  .gitignore
```

Other helpful `plyunit-cli` commands:

- `plyunit-cli list` — list projects under `projects/` that have `plyunit-build.json`.
- `plyunit-cli sync [name]` — run `uv sync` for the project's `.venv` (or the root workspace for workspace members such as `ply-editor`).
- `plyunit-cli build [name] [args...]` — delegate to `plyunit-build build` inside the project's `.venv`.

Set `PLYUNIT_ROOT` if `plyunit-cli` cannot infer the monorepo root automatically (editable installs detect it automatically).

## 4. Minimal game

```python
import plyunit as pu


class MainScene(pu.SceneUnit):
    def __init__(self) -> None:
        super().__init__(name="Main")

    def on_load(self) -> None:
        player = pu.NodeUnit(name="Player")
        player.transform.set_position(100.0, 100.0)
        self.root.attach(player)

    def update(self, dt: float) -> None:
        _ = dt  # optional scene-level logic


class GameApp(pu.App):
    def on_load(self) -> None:
        self.renderer.create_pass("world")
        self.scene_manager.push(MainScene())

    def fixed_update(self, dt: float, step: int) -> None:
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((245, 245, 245, 255))
        self.scene_manager.render(self.renderer)
        self.renderer.flush_all()
        self.window.end_drawing()


def main() -> None:
    app = pu.init(
        GameApp(),
        pu.AppConfig(
            title="My Game",
            window_width=1280,
            window_height=720,
            assets_path="./data",
            target_fps=60,
            fixed_update_hz=60,
            max_frame_delta_time=0.25,
            max_substeps_per_frame=5,
            log_level="INFO",
            graphics=pu.GraphicsConfig(
                display_mode="windowed",
                scale_mode="letterbox",
                vsync=True,
                resizable=True,
                letterbox_color=(0, 0, 0, 255),
                map_mouse=True,
            ),
        ),
    )
    app.run()


if __name__ == "__main__":
    main()
```

### Startup order

1. Subclass `App` and `SceneUnit`.
2. Call `pu.init(app, config)` to create the window, renderer, and core services.
3. In `App.on_load()`, create render passes, map inputs, and push your initial scene.
4. Call `app.run()` to start the main loop.
5. Use `App.on_unload()` for custom cleanup before services and the window close.

Never call `app.run()` before `pu.init(...)`.

`App.run()` manages frame timing and fixed-step scheduling. You own `fixed_update(dt, step)` (call `scene_manager.update(dt)` and `scene_manager.apply_pending()` there) and `update(dt)` (the render pipeline). Call `app.quit()` to exit cleanly instead of `sys.exit()`.

## 5. Key AppConfig fields

| Field | Meaning |
| --- | --- |
| `target_fps` | Frame rate cap (`0` for uncapped) |
| `fixed_update_hz` | Fixed timestep frequency in Hz for simulation and physics |
| `max_frame_delta_time` | Clamps large frame spikes (in seconds) |
| `max_substeps_per_frame` | Maximum fixed steps per frame to avoid a spiral of death |
| `physics` | Optional `PhysicsConfig` (auto-creates Rapier2D `Physics` and steps it on `on_fixed_update`) |
| `imgui` | Optional `ImGuiConfig` (auto-creates `ImGui`; call `ImGui.frame(dt)` in `update`) |
| `audio` | Optional `AudioConfig` (auto-creates `Audio`) |

You can also load configuration from JSON via `pu.AppConfig.from_file("config.json")`. See [configuration-schemas.md](configuration-schemas.md) for full field references.

## 6. Scenes and node tree

```python
class MainScene(pu.SceneUnit):
    def on_load(self) -> None:
        hero = Player()
        self.root.attach(hero)

    def on_unload(self) -> None:
        pass
```

- `SceneUnit.root` is the root `NodeUnit`.
- `attach()` and `detach()` manage parent-child relationships and `TransformStore` bindings.
- Node lifecycle order: `on_enter_tree` -> `on_ready` (once) -> recurring `update(dt)` / `render_submit(renderer, context)`.

## 7. Adding your first sprite

```python
from plyunit.components.sprite import SpriteRenderer

node = pu.NodeUnit(name="Coin")
node.transform.set_position(200.0, 160.0)
node.add_component(
    SpriteRenderer(
        texture=texture,  # Texture2D loaded from Assets or Canvas2D
        layer=0,
        z_index=0,
    )
)
scene.root.attach(node)
```

See [node-rendering-guide.md](node-rendering-guide.md) and [rendering/index.md](rendering/index.md).

## 8. Quick input polling

```python
import raylib as rl


class GameApp(pu.App):
    def on_load(self) -> None:
        self.input = pu.Input()
        self.input.map("jump", rl.KEY_SPACE)
        self.renderer.create_pass("world")
        self.scene_manager.push(MainScene())

    def fixed_update(self, dt: float, step: int) -> None:
        if self.input.is_pressed("jump"):
            ...
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()
```

See [input-and-events.md](input-and-events.md) for `Mouse`, `Gamepad`, `Touch`, and `EventBus`.

## 9. Optional physics and ImGui

Enable physics by passing `PhysicsConfig` (included by default in `./scripts/build_native_wsl.sh` and `./scripts/build_native_linux.sh`; or pass `--rapier` for physics only) to `AppConfig`:

```python
physics = pu.PhysicsConfig(
    enabled=True,
    gravity=(0.0, 900.0),
    length_unit=100.0,
    sleep_time_threshold=0.5,
    idle_speed_threshold=10.0,
    iterations=4,
    damping=1.0,
)
```

Do not call `Physics.step()` manually when `Physics` is managed by `pu.init`. See [physics.md](physics.md) or run `uv run plyunit-example --physics`.

Enable ImGui by passing `ImGuiConfig(enabled=True, dark_style=True, no_ini=True)` to `AppConfig`. Register draw callbacks in `on_load()` with `self.one("@ImGui").add_draw(self._draw_ui)` and call `self.one("@ImGui").frame(dt)` inside `update(dt)` after `renderer.flush_all()` and before `window.end_drawing()`. See [imgui.md](imgui.md) or run `uv run plyunit-example --imgui`.

## 10. Next steps

| Topic | Document |
| --- | --- |
| Core architecture & units | [engine-core.md](engine-core.md) |
| Frame execution order | [frame-execution-order.md](frame-execution-order.md) |
| Rendering guide | [rendering/index.md](rendering/index.md) |
| Examples CLI | [examples-and-cli.md](examples-and-cli.md) |
