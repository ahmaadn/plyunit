# Migrasi: integrasi raylib langsung dan alur App (breaking)

> **Perubahan breaking — tanpa jalur kompatibilitas.** Raylib kini terintegrasi
> langsung sebagai satu-satunya backend engine game (`plyunit.handler`,
> `plyunit.rendering`, `plyunit.services.*`), sementara **Physics** tetap
> opsional dan dapat di-switch (`plyunit.backends.ports.physics`,
> `plyunit.backends.physics`) dan **ImGui** tetap opsional serta lazy-loaded
> (`plyunit.services.imgui`). Modul integrasi lama, port non-physics, alias
> `*Handle`, `PLYUNIT_BACKEND`, `late_update`, dan render pipeline milik engine
> telah dihapus tanpa shim kompatibilitas.

## Penyederhanaan ke raylib tunggal (terbaru)

| Pemakaian lama / dihapus | Kontrak saat ini |
| --- | --- |
| Extra `plyunit[raylib]`, `plyunit[native]`, atau `plyunit[raylib,native]` | `raylib` dan `plyunit-native` kini dependensi inti; pakai `plyunit` |
| Env var `PLYUNIT_BACKEND` / `backends._config.BACKEND` | Dihapus; raylib bawaan langsung (hanya `PLYUNIT_PHYSICS` yang tersisa untuk physics) |
| `plyunit.backends.integrations.raylib` / `plyunit.backends.integrations` | Modul konkret di `plyunit.handler`, `plyunit.rendering.*`, `plyunit.services.*` |
| `plyunit.backends.imgui.raylib_integration` / `plyunit.backends.imgui` | `plyunit.services.imgui` (opsional `plyunit[imgui]`, lazy-loaded) |
| `plyunit.backends.ports.*` non-physics (`assets`, `audio`, `camera2d`, `handler`, `imgui`, `input`, `renderer`, `shaders`, `text`) | Hanya kontrak physics/unit di `plyunit.backends.ports` (`IPhysics`, `BodyStateView`, `AreaStateView`, `IUnit`, `IServiceUnit`) |
| `ICanvas2D`, `IWindow`, `IAssets`, `IImageProcessor`, `IAudio`, `ICamera2D`, `IText`, `ITextRenderer`, `IShaders`, `IInput`, `IMouse`, `IGamepad`, `ITouch`, `ImGuiPort`, `IUnifiedBufferBatch` | Class konkret (`Canvas2D`, `Window`, `Assets`, `Image`, `Audio`, `Camera2D`, `Text`, `Shaders`, `Input`, `Mouse`, `Gamepad`, `Touch`, `ImGui`, `UnifiedBufferBatch`) |
| `ImageProcessor` (`plyunit.ImageProcessor` / `plyunit.services.assets.ImageProcessor`) | Method langsung di `plyunit.handler.Image` (`Image.load`, `Image.from_memory`, `Image.from_texture`, `Image.gen_color`, `image.copy`, `image.unload`, `image.is_valid`, `image.get_color`, `image.get_alpha_border`, `image.blit`, `image.transform`, `image.apply_filters`, `image.apply_alpha`) |
| `plyunit._enums.TextureFilter`, `plyunit._enums.TextureWrap` (serta string `"nearest"` / `"linear"` / `"mirror"`) | `raylib.enums.TextureFilter` / `TextureWrap` atau konstanta `rl.TEXTURE_FILTER_*` / `rl.TEXTURE_WRAP_*` (string JSON/config: `"point"`, `"bilinear"`, `"trilinear"`, `"anisotropic_4x"`, `"anisotropic_8x"`, `"anisotropic_16x"`, `"repeat"`, `"clamp"`, `"mirror_repeat"`, `"mirror_clamp"`) |
| `plyunit._enums.ShaderUniform` (`plyunit.ShaderUniform`) | `raylib.enums.ShaderUniformDataType` atau konstanta `rl.SHADER_UNIFORM_*` (`_enums.py` dihapus) |
| `Texture2DHandle`, `RenderTextureHandle`, `ShaderHandle`, `FontHandle`, `ImageHandle`, `StreamingTextureHandle` | Handle konkret di `plyunit.handler` / root `plyunit` (`Texture2D`, `RenderTexture`, `Shader`, `Font`, `Image`, `StreamingTexture`) |
| Pemakaian class `Canvas` atau factory modul `Canvas2D()` berkembalikan port | Concrete class `Canvas2D` (`Canvas2D()`) di `plyunit.rendering.canvas` |

## Perubahan engine & resource sebelumnya

| Pemakaian dihapus | Kontrak saat ini |
| --- | --- |
| `plyunit.backends.interfaces` | `plyunit.backends.ports` (kontrak physics/unit) |
| Package top-level lama `plyunit.assets` / `plyunit.audio` | `plyunit.services.assets`, `plyunit.services.audio`, dst. |
| Raw native resource atau konstruksi wrapper GPU sebelum init | Handle di `plyunit.handler`; muat/buat aset GPU setelah `init()` di `on_load` |
| `get_texture_data(id).texture` | `Assets.get_asset(id)` / `Assets[id]`, langsung mengembalikan `Texture2D` |
| Menganggap `Texture2D.texture_id` sebagai integer GPU | String asset ID logis; `UnifiedBufferBatch.texture_id(handle)` me-resolve numeric batch ID |
| Memasukkan attachment render-target/font/stream ke `Assets` | Pinjam attachment dan lepas pemiliknya (*owner*), jangan lepas terpisah |
| `Input(gamepad=...)`, `map(..., buttons=...)`, field pad di `map_axis` | Service terpisah: `Input` (keyboard action map) dan `Gamepad` |
| Emisi EventBus keyboard implisit | Buat `EventBus` dulu, lalu `Input(emit_to_bus=True)` dan poll eksplisit |
| `Input.load` / `Input.save` | Serialisasi binding milik aplikasi + `map` / `map_axis` |
| `build_physics_service` | Aktifkan `PhysicsConfig` lewat `pu.init`, atau instansiasi `Physics` via `plyunit.backends.physics` |
| `AppConfig.background_color` | Berikan warna clear ke `window.clear_background` di `App.update` |
| `SceneUnit.render_submit` | Pasang `NodeUnit` dengan `render_submit(renderer, context)` ke `scene.root` |
| `Renderer.render_rect/circle/line/triangle` dan varian jamaknya | Texture cache `canvas.create_*` + sprite submit, atau antrean custom `Canvas2D` draw |
| Enum `Layer` & pass default `Renderer` | Konstanta `int` buatan user + `renderer.create_pass(...)`; `pass_name` wajib pada `render_*` |
| `Text.push(...)` | `Text.render(..., color=..., pass_name=...)` |
| `PhysicsBody.dynamic/kinematic`, `PhysicsArea.sensor`, `WORLD_STATIC` dll. | `PhysicsBody(body_type=..., mass=...)`, `PhysicsArea(...)`, bitmask buatan user di `CollisionFilter(...)`, dimensi & `friction` eksplisit pada shape |
| `SpatialIndex()` / `SpatialIndex.remove` | `SpatialIndex(cell_size=...)` / `SpatialIndex.detach(...)` |
| `TileMapNode.remove_tile` / `layer_id` default | `set_tile(..., 0, layer_id)`; `layer_id` eksplisit pada `get_gid_at`/`set_tile`/`fill`; `pass_name=`, `margin_chunks=`, `max_loaded_chunks=` pada `TileMapNode` |
| `Gamepad()` deadzone default / `get_vector()` / `set_vibration()` | `Gamepad(deadzone=...)`, `get_vector(axis_x, axis_y)`, `set_vibration(left, right, duration=...)` |

Handle resource raylib `Image`, `Texture2D`, `RenderTexture`, `Shader`, `Font`,
dan `StreamingTexture` (plus `PixelBuffer` dan `TextureTarget`) berada di
`plyunit.handler`. Service konkret berada di `plyunit.services.*` (`window.py`,
`camera2d.py`, `assets/service.py`, `audio/service.py`, `input/`,
`shaders/service.py`, `text/service.py`, serta `imgui/service.py` yang opsional
dan lazy). Physics tetap dapat di-switch melalui
`plyunit.backends.ports.physics.IPhysics` dan `plyunit.backends.physics`
(`PLYUNIT_PHYSICS`, default `"pymunk"`).

### Inisialisasi dan kepemilikan

`plyunit._bootstrap.init` mengonstruksi `Window`, `Canvas2D()`,
`UnifiedBufferBatch()`, `Renderer`, `SceneManager`, `Assets`, dan `Animations`,
lalu memanggil `app.init(cfg)` sebelum membuat service opsional physics, ImGui,
atau audio. `App.init` membuka window, menyiapkan camera default, dan memanggil
`Renderer.init()` hanya setelah graphics context tersedia. Konstruktor
renderer tidak memanggil `ubr.init()`.

Muat aset GPU dan bake shape di `on_load` / `on_ready`, setelah bootstrap.
`Assets.store_texture` mengambil alih kepemilikan hanya untuk root texture
mandiri; resolve ulang asset ID yang diberikan sesudahnya. Handle aset yang
disimpan sebelumnya menjadi usang setelah reload, unload, atau atlas packing.
`render_target.texture`, `font.texture`, dan `stream.texture` bersifat pinjaman
dan harus tetap bersama render target, text service, atau stream pemiliknya.
Lepas pemiliknya setelah draw yang mengantre selesai dan sebelum window ditutup.

### Shape yang dapat dipakai ulang

Bake sekali, serahkan kepemilikan ke `Assets`, lalu submit handle hasil cache
di setiap render frame:

```python
# App.on_load, setelah bootstrap.
self.assets.store_texture(
    "disc",
    self.canvas.create_texture(
        24,
        24,
        lambda c: c.draw_circle(center=(12.0, 12.0), radius=12.0, color=(255, 255, 255, 255)),
    ),
)

# App.update, setelah reset_frame dan sebelum flush_all.
self.renderer.render_sprite(
    texture=self.assets["disc"],
    pos=(100.0, 100.0),
    pass_name="world",
    tint=(80, 200, 120, 255),
    layer=0,
)
```

Untuk geometri yang bentuknya berubah tiap frame, atau debug overlay, antrekan
callback `Canvas2D` daripada me-bake texture baru setiap frame:

```python
self.renderer.render_custom(
    draw_func=lambda canvas: canvas.draw_rectangle(
        rect=(20.0, 20.0, 200.0 * self.hp_ratio, 16.0),
        color=(220, 50, 50, 255),
    ),
    pass_name="ui",
    screen_space=True,
)
```

Callback tersebut menggambar saat flush; di dalamnya tidak boleh melakukan
submit renderer tambahan. Geometri custom tidak ikut dalam native sprite batching.

## API App flow yang dihapus

| API dihapus | Pengganti |
| --- | --- |
| `App._render_frame()` / pipeline render milik engine | Hook `update(dt)` milik user mengendalikan seluruh pipeline render |
| `App.on_render(dt)` | Pindahkan ke dalam `update(dt)` |
| `App.render_submit(renderer)` | Pindahkan submit ke `update(dt)` (setelah `SceneManager.render`) |
| Signal `App.on_begin_render` / `App.on_end_render` | Dihapus — orkestrasi render dikelola user |
| `App.update(dt)` sebagai hook per substep | `App.fixed_update(dt, step)` (per substep) + `App.update(dt)` (per frame) |
| `App.late_update`, `on_begin_late_update`, `on_end_late_update` | Tetap dihapus — gunakan `on_after_update` |
| `Component.late_update()` / `Component.late_updates` | Dihapus — hubungkan ke `App.on_after_update` jika komponen perlu post-update |
| `NodeUnit.late_update()` / `SceneUnit._dispatch_late_update()` | Dihapus |
| `SceneManager.begin_fixed_step` / `end_fixed_step` / `late_update` | `SceneManager.begin_step()` / `end_step()` (internal engine) |
| Auto-draw ImGui lewat `on_end_render` | Panggil `ImGui.frame(dt)` manual di dalam `update(dt)` |

## Kontrak baru

Selama main loop, `App` mengatur timing frame dan penjadwalan fixed-step, bukan
penggambaran. Inisialisasi tetap membuka window dan menyiapkan camera serta
renderer default. Dua hook mendefinisikan kerja milik user:

```python
class GameApp(pu.App):
    def on_load(self) -> None:
        # Bootstrap sudah menyiapkan dan mengatur camera default.
        self.renderer.create_pass("world", camera=self.camera)
        self.renderer.create_pass("ui", screen_space=True)
        self.scene_manager.push(MainScene(pass_name="world"))

    def fixed_update(self, dt: float, step: int) -> None:
        # Simulasi deterministik, sekali per fixed substep.
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        # Pipeline render per-frame, sepenuhnya dikelola user.
        self.camera.update(self.window.unscaled_dt)
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((24, 32, 48, 255))
        self.scene_manager.render(self.renderer)
        self.renderer.flush_all(camera=self.camera)
        self.window.end_drawing()
```

Urutan frame di dalam `App.run()`:

```text
_start_frame()      # window clock + on_start_frame
step_fixed()        # 0..N substeps (SceneManager.begin_step/end_step + signals)
update(dt)          # USER HOOK — sekali per frame
_end_frame()        # on_end_frame
```

Urutan substep di dalam `_fixed_step(dt, step)`:

```text
SceneManager.begin_step()
on_begin_update(dt)
EventBus.dispatch()
fixed_update(dt, step)          # USER HOOK — SceneManager.update/apply_pending
on_after_update(dt)
on_end_update(dt)
on_fixed_update(dt)
EventBus.dispatch()
SceneManager.end_step()
```

## Catatan migrasi

- **`SceneManager.update`/`apply_pending` tidak lagi otomatis.** Jika Anda
  tidak memanggil `apply_pending()` di dalam `fixed_update`, transisi scene
  yang antre (`push`/`pop`/`change`) tidak akan diterapkan.
- **Satu traversal per substep.** Dispatch `late_update`, sinyalnya, dan
  traversal tree kedua telah dihapus. `_flush_pending()` dan
  `_clear_spawn_gates()` kini berjalan di akhir `SceneUnit._dispatch_update()`.
- **`on_after_update`** dipanggil sekali per substep setelah `fixed_update`
  selesai. Service yang butuh hook post-update sebaiknya menghubungkan
  `app.on_after_update.connect(...)` di `on_attach` dan memutusnya di
  `on_destroy` — jangan menambahkan kembali lifecycle per-node tambahan.
- **Kepemilikan camera:** `Renderer.flush_all(camera=...)` adalah satu-satunya
  pemilik `Camera2D.start_frame()`/`end_frame()`. Jangan memanggil keduanya
  secara manual.
- **Urutan antar service** dikendalikan lewat pemanggilan langsung di dalam
  `fixed_update`/`update` atau lewat urutan `connect()` pada `on_after_update`.

## ImGui

Service ini tidak lagi menghubungkan dirinya sendiri ke `App.on_end_render`.
Panggil manual dari `update(dt)`, setelah `flush_all` dan sebelum
`end_drawing`:

```python
def update(self, dt: float) -> None:
    ...
    self.renderer.flush_all(camera=self.camera)
    imgui = self.one_or_none("@ImGui", scope="global")
    if imgui is not None:
        imgui.frame(dt)
    self.window.end_drawing()
```

## Referensi

- [architecture-layers.md](architecture-layers.md)
- [architecture-hexagonal-audit.md](architecture-hexagonal-audit.md)
- [input-and-events.md](input-and-events.md)
- [rendering/queued-submit.md](rendering/queued-submit.md)
- [frame-execution-order.md](frame-execution-order.md)
- [engine-core.md](engine-core.md)
- [imgui.md](imgui.md)
