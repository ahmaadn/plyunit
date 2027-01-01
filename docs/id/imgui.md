# ImGui (debug dan tool UI)

Immediate-mode UI memakai `imgui-bundle` yang dirender setelah game pass selesai, di dalam blok `begin_drawing` / `end_drawing`.

Pasang extra `imgui`:

```bash
uv sync --package plyunit --extra imgui
```

Jalankan example bawaan: `uv run plyunit-example --imgui` (`examples/example_imgui.py`).

## 1. Mengaktifkan ImGui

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
            no_ini=True,  # nonaktifkan file imgui.ini
        ),
    ),
)
app.run()
```

Service `ImGui` berada di `plyunit.services.imgui` dan dimuat secara lazy sehingga `import plyunit` tidak memuat `imgui_bundle` sampai `ImGui` diaktifkan. Renderer OpenGL 3.3-nya berjalan di `plyunit._native.imgui` (sudah disertakan secara default di `./scripts/build_native_wsl.sh` untuk Windows dan `./scripts/build_native_linux.sh` untuk Linux; gunakan `--imgui` untuk membangun ImGui saja) dan me-resolve entry point GL melalui `plyunit.utils.ffi` (`rlGetProcAddress`).

## 2. Draw callback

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

Panggil `ImGui.frame(dt)` secara manual di `App.update(dt)`, setelah `renderer.flush_all()` dan sebelum `window.end_drawing()`:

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

`frame(dt)` otomatis memakai `app.window.dt` jika argumen `dt` tidak diisi. ImGui digambar langsung di atas frame dan bukan bagian dari scene tree maupun render queue.

## 3. API service ImGui

| Member | Fungsi |
| --- | --- |
| `frame(dt=None)` | Menjalankan satu frame ImGui (`NewFrame`, callback, `Render`) |
| `add_draw(cb)` | Mendaftarkan draw callback `() -> None` |
| `remove_draw(cb)` | Menghapus draw callback |
| `set_draw(cb)` | Mengganti semua callback dengan satu callback |
| `clear_draw()` | Menghapus semua draw callback |
| `want_capture_mouse()` | `True` saat ImGui sedang memakai input mouse |
| `want_capture_keyboard()` | `True` saat ImGui sedang memakai input keyboard |
| `active` | `True` saat service aktif dan siap menggambar |
| `context` | Context ImGui yang aktif, atau `None` saat tidak aktif |

## 4. Input gating

Periksa flag capture sebelum memproses input gameplay agar klik di UI tidak memicu aksi di dalam game:

```python
def fixed_update(self, dt: float, step: int) -> None:
    ui = self.one_or_none("@ImGui", scope="global")
    if ui is not None and ui.want_capture_keyboard():
        return
    # input game...
    self.scene_manager.update(dt)
    self.scene_manager.apply_pending()
```

## 5. ImGui vs HUD in-game

Gunakan `ImGui` untuk panel debug, inspector, dan editor. Untuk HUD atau menu game yang dirilis ke pemain, submit sprite dan text melalui `Renderer` pada UI pass atau layer khusus agar ikut terskala dengan resolusi virtual dan tetap masuk batching.

## 6. Lihat juga

- [immediate-rendering.md](immediate-rendering.md)
- [input-and-events.md](input-and-events.md)
- [rendering/queued-submit.md](rendering/queued-submit.md)
