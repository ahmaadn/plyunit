# Getting started

Panduan memasang `plyunit`, membuat project baru, dan menjalankan scene pertama.

`plyunit` belum dipublikasikan ke PyPI, jadi pasang langsung dari repositori monorepo.

## 1. Kebutuhan

- [uv](https://docs.astral.sh/uv/)
- Python 3.13 atau lebih baru
- Saat membangun ulang `plyunit._native` dari source: WSL Debian dengan `cargo-xwin`, `lld`, dan `clang` melalui `./scripts/build_native_wsl.sh` (Windows `_native.pyd`), atau `cargo` dan `cc` melalui `./scripts/build_native_linux.sh` (Linux `_native.abi3.so`). Keduanya menyertakan `rapier` dan `imgui` secara default; gunakan `--rapier` atau `--imgui` untuk membangun satu fitur opsional saja.

## 2. Instalasi

Clone repositori lalu jalankan `./init.sh` (memasang `plyunit-cli` secara global lalu memanggil `plyunit-cli init`):

```bash
git clone https://github.com/ahmaadn/plyunit.git
cd plyunit
./init.sh
```

`plyunit-cli init` mengatur git hooks, menjalankan `uv sync` (memasang `plyunit[all]` dan dev tools), lalu memverifikasi instalasi (termasuk `plyunit._native.pyd`). Jalankan `plyunit-cli verify` kapan saja untuk mengecek ulang environment.

Tanpa bash (PowerShell):

```powershell
uv tool install --editable packages/plyunit-cli
plyunit-cli init
```

Dependensi inti adalah `raylib` dan `plyunit-native` (ekstensi Rust PyO3 `abi3-py313` yang dibuild lewat `./scripts/build_native_wsl.sh` untuk Windows atau `./scripts/build_native_linux.sh` untuk Linux). Kedua script menyertakan feature fisika Rust + Rapier2D (`plyunit._native.physics`) dan renderer ImGui native (`plyunit._native.imgui`) secara default; gunakan `--rapier` atau `--imgui` untuk membangun satu fitur saja. Engine sendiri tidak bergantung pada NumPy, namun kode game Anda bebas menggunakan NumPy `ndarray` (berbagai dtype numerik maupun view ber-stride) atau objek `Buffer` Python apa pun secara langsung dengan API buffer engine. Binding Python `ImGui` opsional (`imgui-bundle`) tersedia melalui extra:

```bash
uv sync --package plyunit --extra all
```

## 3. Membuat project baru

Buat project standalone di `projects/<name>` (tidak masuk ke `uv.lock` root, punya `.venv` dan `uv.lock` sendiri):

```bash
plyunit-cli new my_project
plyunit-cli run my_project   # dari mana saja (entry dibaca dari plyunit-build.json)
```

Dari dalam folder project, nama project boleh dihilangkan:

```bash
cd projects/my_project
plyunit-cli run
```

Secara default, project mengacu ke `packages/*` di root lewat path lokal editable (perubahan pada engine langsung terasa):

```text
projects/my_project/
  main.py                 # entrypoint (diatur di plyunit-build.json)
  scripts/                # script Python game (main_scene.py, player.py, ...)
  data/                   # aset (gambar, audio, map)
  plyunit-build.json      # config entry & build yang dipakai plyunit-cli dan plyunit-build
  pyproject.toml          # metadata project standalone (editable path ke ../../packages/*)
  uv.lock                 # lockfile lokal project
  .gitignore
```

Jika ingin project terlepas dari perubahan engine di root, tambahkan `--isolated`:

```bash
plyunit-cli new my_project --isolated
```

Opsi ini menyalin source `plyunit` beserta file `.pyd`/`.so` ke dalam `scripts/plyunit/` dan hanya mencantumkan dependency eksternal inti di `pyproject.toml`:

```text
projects/my_project/
  main.py                 # entrypoint (memakai scripts/plyunit saat runtime)
  scripts/
  scripts/plyunit/        # salinan standalone plyunit
  data/
  plyunit-build.json
  pyproject.toml
  uv.lock
  .gitignore
```

Perintah `plyunit-cli` lain yang berguna:

- `plyunit-cli list` — menampilkan daftar project di `projects/` yang memiliki `plyunit-build.json`.
- `plyunit-cli sync [name]` — menjalankan `uv sync` untuk `.venv` project (atau root workspace untuk member workspace seperti `ply-editor`).
- `plyunit-cli build [name] [args...]` — mendelegasikan ke `plyunit-build build` di dalam `.venv` project.

Atur env var `PLYUNIT_ROOT` jika lokasi monorepo tidak terdeteksi otomatis (instalasi editable otomatis mendeteksinya).

## 4. Contoh game minimal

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
        _ = dt  # logika level scene (opsional)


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

### Urutan startup

1. Buat subclass `App` dan `SceneUnit`.
2. Panggil `pu.init(app, config)` untuk membuat window, renderer, dan service inti.
3. Di `App.on_load()`, buat render pass, atur mapping input, dan push scene awal.
4. Panggil `app.run()` untuk memulai main loop.
5. Gunakan `App.on_unload()` untuk cleanup sebelum service dan window ditutup.

Jangan memanggil `app.run()` sebelum `pu.init(...)`.

`App.run()` mengatur frame timing dan jadwal fixed step. Anda mengisi `fixed_update(dt, step)` (panggil `scene_manager.update(dt)` dan `scene_manager.apply_pending()` di sini) serta `update(dt)` untuk render pipeline. Gunakan `app.quit()` untuk keluar dengan rapi alih-alih `sys.exit()`.

## 5. Field penting di AppConfig

| Field | Fungsi |
| --- | --- |
| `target_fps` | Batas FPS (`0` berarti tanpa batas) |
| `fixed_update_hz` | Frekuensi fixed timestep (Hz) untuk simulasi dan physics |
| `max_frame_delta_time` | Batas maksimum delta time (detik) saat frame spike |
| `max_substeps_per_frame` | Batas maksimum fixed step per frame agar tidak terjadi spiral of death |
| `physics` | `PhysicsConfig` opsional (otomatis membuat `Physics` Rapier2D dan step di `on_fixed_update`) |
| `imgui` | `ImGuiConfig` opsional (otomatis membuat `ImGui`; panggil `ImGui.frame(dt)` di `update`) |
| `audio` | `AudioConfig` opsional (otomatis membuat `Audio`) |

Konfigurasi juga bisa dimuat dari file JSON lewat `pu.AppConfig.from_file("config.json")`. Lihat [configuration-schemas.md](configuration-schemas.md) untuk daftar field lengkap.

## 6. Scene dan node tree

```python
class MainScene(pu.SceneUnit):
    def on_load(self) -> None:
        hero = Player()
        self.root.attach(hero)

    def on_unload(self) -> None:
        pass
```

- `SceneUnit.root` adalah `NodeUnit` akar di dalam scene.
- `attach()` dan `detach()` mengatur relasi parent-child sekaligus binding `TransformStore`.
- Urutan lifecycle node: `on_enter_tree` -> `on_ready` (sekali) -> `update(dt)` / `render_submit(renderer, context)` tiap step/frame.

## 7. Menampilkan sprite pertama

```python
from plyunit.components.sprite import SpriteRenderer

node = pu.NodeUnit(name="Coin")
node.transform.set_position(200.0, 160.0)
node.add_component(
    SpriteRenderer(
        texture=texture,  # Texture2D dari Assets atau Canvas2D
        layer=0,
        z_index=0,
    )
)
scene.root.attach(node)
```

Lihat [node-rendering-guide.md](node-rendering-guide.md) dan [rendering/index.md](rendering/index.md).

## 8. Input polling cepat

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

Lihat [input-and-events.md](input-and-events.md) untuk penggunaan `Mouse`, `Gamepad`, `Touch`, dan `EventBus`.

## 9. Physics dan ImGui opsional

Aktifkan physics dengan mengisi `PhysicsConfig` (sudah termasuk default di `./scripts/build_native_wsl.sh` dan `./scripts/build_native_linux.sh`; atau gunakan `--rapier` untuk physics saja) di `AppConfig`:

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

Jangan memanggil `Physics.step()` secara manual jika `Physics` sudah dikelola oleh `pu.init`. Lihat [physics.md](physics.md) atau jalankan `uv run plyunit-example --physics`.

Aktifkan ImGui dengan `ImGuiConfig(enabled=True, dark_style=True, no_ini=True)` di `AppConfig`. Daftarkan draw callback di `on_load()` lewat `self.one("@ImGui").add_draw(self._draw_ui)` lalu panggil `self.one("@ImGui").frame(dt)` di dalam `update(dt)` setelah `renderer.flush_all()` dan sebelum `window.end_drawing()`. Lihat [imgui.md](imgui.md) atau jalankan `uv run plyunit-example --imgui`.

## 10. Langkah selanjutnya

| Topik | Dokumen |
| --- | --- |
| Arsitektur inti & unit | [engine-core.md](engine-core.md) |
| Urutan eksekusi frame | [frame-execution-order.md](frame-execution-order.md) |
| Panduan rendering | [rendering/index.md](rendering/index.md) |
| Contoh CLI | [examples-and-cli.md](examples-and-cli.md) |
