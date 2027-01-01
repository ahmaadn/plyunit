# ImGui (debug and tool UI)

Immediate-mode UI using `imgui-bundle`, rendered after the game passes inside `begin_drawing` / `end_drawing`.

Install the `imgui` extra:

```bash
uv sync --package plyunit --extra imgui
```

Run the bundled example: `uv run plyunit-example --imgui` (`examples/example_imgui.py`).

## 1. Enable ImGui

```python
import plyunit as pu

app = pu.init(
    MyApp(),
    pu.AppConfig(
        title="Debug UI",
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
        imgui=pu.ImGuiConfig(
            enabled=True,
            dark_style=True,
            no_ini=True,  # disables imgui.ini persistence
        ),
    ),
)
app.run()
```

`ImGui` lives in `plyunit.services.imgui` and is lazy-loaded so plain `import plyunit` does not import `imgui_bundle` until `ImGui` is enabled. Its OpenGL 3.3 renderer runs in `plyunit._native.imgui` (included by default in `./scripts/build_native_wsl.sh` for Windows and `./scripts/build_native_linux.sh` for Linux; pass `--imgui` to build only ImGui) and resolves GL entry points through `plyunit.utils.ffi` (`rlGetProcAddress`).

## 2. Draw callbacks

```python
from imgui_bundle import imgui


class MyApp(pu.App):
    def on_load(self) -> None:
        ui: pu.ImGui = self.one("@ImGui", scope="global")
        ui.add_draw(self._draw_ui)

    def _draw_ui(self) -> None:
        imgui.begin("Debug")
        imgui.text(f"FPS: {imgui.get_io().framerate:.1f}")
        if imgui.button("Reset"):
            self._reset()
        imgui.end()
```

Call `ImGui.frame(dt)` manually inside `App.update(dt)`, after `renderer.flush_all()` and before `window.end_drawing()`:

```python
def update(self, dt: float) -> None:
    self.renderer.reset_frame()
    self.window.begin_drawing()
    self.window.clear_background((24, 32, 48, 255))
    self.scene_manager.render(self.renderer)
    self.renderer.flush_all()
    self.one("@ImGui").frame(dt)
    self.window.end_drawing()
```

`frame(dt)` uses `app.window.dt` if `dt` is omitted. ImGui draws directly on top of the frame and is not part of the scene tree or render queue.

## 3. ImGui service API

| Member | Meaning |
| --- | --- |
| `frame(dt=None)` | Runs one ImGui frame (`NewFrame`, user callbacks, `Render`) |
| `add_draw(cb)` | Register a `() -> None` draw callback |
| `remove_draw(cb)` | Unregister a draw callback |
| `set_draw(cb)` | Replace all callbacks with a single callback |
| `clear_draw()` | Remove all draw callbacks |
| `want_capture_mouse()` | `True` when ImGui is consuming mouse input |
| `want_capture_keyboard()` | `True` when ImGui is consuming keyboard input |
| `active` | `True` while attached and ready to draw |
| `context` | Active ImGui context, or `None` when inactive |

## 4. Input gating

Check capture flags before processing gameplay input so UI clicks do not trigger game actions:

```python
def fixed_update(self, dt: float, step: int) -> None:
    ui = self.one_or_none("@ImGui", scope="global")
    if ui is not None and ui.want_capture_keyboard():
        return
    # game input...
    self.scene_manager.update(dt)
    self.scene_manager.apply_pending()
```

## 5. ImGui vs in-game HUDs

Use `ImGui` for debug panels, inspectors, and level editors. For shipping game HUDs and menus, submit sprites and text through `Renderer` on a dedicated UI pass or layer so they scale with your virtual resolution and stay batched.

## 6. See also

- [immediate-rendering.md](immediate-rendering.md)
- [input-and-events.md](input-and-events.md)
- [rendering/queued-submit.md](rendering/queued-submit.md)
