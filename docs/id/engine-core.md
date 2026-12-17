# Engine core

Penjelasan cara kerja `App`, hierarki unit, service, `SceneManager`, dan `Window`.

## 1. Composition root

```python
import plyunit as pu

app = pu.init(pu.App(), pu.AppConfig(...))
app.run()
```

`pu.init` menyiapkan komponen berikut:

- `Window` (window raylib dan frame clock)
- `Canvas2D`, `Renderer`, `Camera2D`
- `SceneManager`, `Assets`, `Animations`
- `Physics`, `ImGui`, dan `Audio` opsional sesuai konfigurasi `AppConfig`

Service yang terdaftar bisa diambil memakai identifier unik berawalan `@`:

```python
physics: pu.Physics = app.one("@Physics")
bus = scene.one_or_none("@EventBus", scope="global")
```

Gunakan `one(...)` jika service wajib ada (otomatis raise error jika tidak ditemukan), dan gunakan `one_or_none(...)` hanya jika kondisi tidak ada memang valid.

## 2. Lifecycle App

```text
pu.init(...)
app.run()
  on_load
  on_load_complete
  while running:
    on_start_frame
    fixed_update steps (0..max_substeps_per_frame)
    update(dt)          # render pipeline milik game
    on_end_frame
  SceneManager.shutdown
  on_unload
  service on_detach (urutan terbalik)
  cleanup animations / assets / renderer
  tutup window
```

### Signal dan hook App

| Hook / Signal | Waktu eksekusi |
| --- | --- |
| `on_load` | Sekali sebelum main loop dimulai |
| `on_load_complete` | Tepat setelah `on_load` selesai |
| `on_unload` | Sekali saat shutdown, sebelum service di-detach |
| `on_start_frame` / `on_end_frame` | Setiap wall-clock frame |
| `on_begin_update` / `on_end_update` | Sebelum dan sesudah `fixed_update` pada tiap substep |
| `on_after_update` | Setelah `fixed_update` selesai pada tiap substep |
| `on_fixed_update` | Setelah transform sync (physics, timer, dan tween berjalan di sini) |

```python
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
        self.window.clear_background((24, 32, 48, 255))
        self.scene_manager.render(self.renderer)
        self.renderer.flush_all(camera=self.camera)
        self.window.end_drawing()

    def on_unload(self) -> None:
        pass
```

Panggil `self.quit()` untuk menghentikan loop dengan rapi. `App.run()` selalu menjalankan shutdown tepat satu kali: meng-unload scene, men-detach service, membersihkan renderer, dan menutup window.

## 3. Hierarki unit

| Class | Peran |
| --- | --- |
| `Unit` | Entity dasar dengan name, tag, dan query (`one`, `one_or_none`, `group`) |
| `ServiceUnit` | Global singleton service (`is_unique=True`, di-query lewat `"@Name"`) |
| `NodeUnit` | Node scene graph dengan parent/children, `Transform`, dan component |
| `SceneUnit` | Container scene yang memiliki `root` (`NodeUnit`) dan `TransformStore` |

```text
App (ServiceUnit)
  services: SceneManager, Renderer, Physics?, ImGui?, Input?, EventBus?
  SceneManager stack
    SceneUnit
      root: NodeUnit
        children (NodeUnit...)
          components...
```

### Scope query

```python
unit.one("@Camera2D", scope="global")         # registry global
unit.one("Player", scope="scene")             # registry scene aktif
unit.one_or_none("@EventBus", scope="mixed")  # cek scene dulu, lalu global
```

- Query pada `ServiceUnit` selalu memakai scope `global`.
- Nama unik memakai awalan `@` (misalnya `"@Physics"`).
- Query berdasarkan tag memakai `find_by_tag("enemy")` atau `group("#enemy", scope="scene")`.

## 4. NodeUnit

```python
node = pu.NodeUnit(name="Hero", tags={"player"})
parent.attach(node)
parent.detach(node)
node.destroy()
```

### Lifecycle

| Hook | Waktu eksekusi |
| --- | --- |
| `on_enter_tree` | Setelah seluruh subtree terdaftar dan terikat ke `TransformStore` |
| `on_ready` | Sekali setelah `on_enter_tree` saat parent sudah siap |
| `on_exit_tree` | Saat keluar dari scene tree (child lebih dulu) |
| `update(dt)` | Setiap fixed step saat aktif |
| `render_submit(renderer, context)` | Setiap render frame saat visible |
| `draw(canvas)` | Hanya saat memakai custom draw |

Karena seluruh subtree sudah didaftarkan sebelum `on_enter_tree` dipanggil, query sibling atau nama sudah aman dipakai di `on_enter_tree` maupun `on_ready`.

### Aturan mutasi tree

| Operasi | Saat traversal / fixed step | Perilaku |
| --- | --- | --- |
| `attach` | Kapan saja | Langsung masuk hierarki dan registry. `update()` pertama berjalan pada fixed step berikutnya; rendering pada frame yang sama tetap berjalan. |
| `detach` / `destroy` | Saat traversal | Langsung ditandai dan disembunyikan; penghapusan struktur dan `on_exit_tree` dijalankan di akhir fase update. |
| `detach` / `destroy` | Di luar traversal | Langsung dijalankan. |

Node yang di-attach di dalam `SceneUnit.on_load()` tidak ditunda dan langsung ikut update pada fixed step pertama.

### Transform

```python
node.transform.set_position(x, y)
node.transform.set_rotation(deg)
node.transform.set_scale(sx, sy)
world = node.world_transform_lerp()  # world transform terinterpolasi untuk render
```

Selalu ubah transform lewat `set_position`, `set_rotation`, dan `set_scale`, bukan mengubah `local.position` secara langsung, agar dirty flag di `TransformStore` tetap akurat.

### Component

```python
node.add_component(MyComponent())  # maksimal satu instance per tipe component di satu node
comp = node[MyComponent]
has_comp = node.has_component(MyComponent)
node.destroy_component(comp)
```

Hook component: `on_attach`, `on_start`, `update`, `render_submit`, `on_destroy`.

### Flag dan render state

```python
node.set_active(True)
node.set_visible(True)
node.set_scissor(world_rect)  # world-space AABB
node.set_blend_mode(pu.BlendMode.ADDITIVE)
node.set_shader(shader)
node.layer = 0
node.z_index = 0
node.y_sort_enabled = False
```

## 5. SceneUnit

```python
class Level(pu.SceneUnit):
    def on_load(self) -> None: ...
    def on_unload(self) -> None: ...
    def update(self, dt: float) -> None: ...
```

`SceneUnit` meneruskan `update` dan `render_submit` ke seluruh `NodeUnit` di dalamnya. Untuk menggambar sesuatu di level scene, pasang `NodeUnit` dengan `render_submit(renderer, context)` ke `self.root`.

## 6. SceneManager

```python
from plyunit.services.scene_manager import SceneController, TransitionKind

sm = app.scene_manager  # atau app.one("@SceneManager")

# Diterapkan di akhir fixed step lewat apply_pending()
sm.push(scene)
sm.pop()
sm.change(scene)
sm.replace_all(scene)

# Behavior transisi dan request berbasis factory
sm.set_transition_behavior(SceneController(duration=0.35))
sm.request_transition(TransitionKind.PUSH, lambda: MenuScene())
sm.request_transition(TransitionKind.CHANGE, lambda: Level1())
```

Transisi scene ditunda sampai `scene_manager.apply_pending()` dijalankan di akhir `fixed_update`, sehingga scene tree tidak pernah tertukar di tengah proses update.

## 7. ServiceUnit

Service yang dibuat saat `App` aktif langsung menerima `on_attach()`, lalu `on_detach()` dalam urutan terbalik saat shutdown.

```python
audio: pu.Audio = self.one("@Audio", scope="global")
audio.load_sound("sfx/jump.wav", sound_id="jump")
audio.play_sound("jump")
```

Lihat [audio.md](audio.md) untuk panduan lengkap `Audio`.

## 8. Window, display mode, scaling, dan clock

```python
window: pu.Window = app.one("@Window")
# Properti clock: dt, unscaled_dt, fixed_delta_time, alpha, accumulator, time_scale
```

- **Display mode (`pu.DisplayMode`)**: `WINDOWED`, `BORDERLESS`, `FULLSCREEN` melalui `window.set_display_mode(...)`.
- **Ukuran window**: `window.set_window_size(w, h)`, `window.get_monitor_size()`, dan `window.center_window()`.
- **Scale mode (`pu.ScaleMode`)**: `LETTERBOX`, `INTEGER`, `STRETCH`, `EXPAND` melalui `window.set_scale_mode(...)` dan `window.set_virtual_size(w, h)`:

```python
with self.window.virtual_frame():
    self.window.clear_background((24, 32, 48, 255))
    self.scene_manager.render(self.renderer)
    self.renderer.flush_all(camera=self.camera)

self.window.begin_drawing()
self.window.present_virtual()
self.window.end_drawing()
```

- **Kontrol grafis**: `window.set_vsync(enabled)` (otomatis menonaktifkan FPS cap saat VSync aktif untuk mencegah judder), `window.set_always_run(...)`, `window.set_resizable(...)`, `window.set_texture_filter(...)`, dan `window.set_letterbox_color(...)`.
- **Screenshot**: `window.screenshot(path)` menjadwalkan capture PNG tepat sebelum `EndDrawing()`.
- **Interpolasi**: `window.alpha` dipakai oleh `world_transform_lerp()` di antara fixed step. Jika frame melampaui `max_substeps_per_frame`, sisa accumulator dibuang agar tidak terjadi spiral of death.

## 9. Hal yang perlu dihindari

| Masalah | Solusi |
| --- | --- |
| Memanggil `app.run()` sebelum `pu.init()` | Selalu inisialisasi lewat `pu.init(app, config)` |
| Double-stepping physics | Biarkan `on_fixed_update` yang menjalankan `Physics.step()` |
| Input one-shot terpanggil berkali-kali saat lag | Pakai edge method `Input`/`Mouse` atau cek `app.is_first_fixed_step` |
| Query service dari node tanpa scope global | Berikan `scope="global"` dengan `"@Name"` |
| Mengubah `local.position` secara langsung | Gunakan `node.transform.set_position(...)` |
| Membuat ribuan `NodeUnit` untuk partikel | Gunakan `render_batch` atau `ParticlePool` |

## 10. Lihat juga

- [getting-started.md](getting-started.md)
- [frame-execution-order.md](frame-execution-order.md)
- [cheatsheet.md](cheatsheet.md)
