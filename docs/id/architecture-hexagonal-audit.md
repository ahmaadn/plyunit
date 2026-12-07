# Audit arsitektur & batas modul

Dokumen ini menjelaskan tata letak `packages/plyunit/src/plyunit` saat ini,
integrasi langsung engine **raylib**, layanan **ImGui** yang opsional dan lazy,
serta batas **ports-and-adapters** yang dipertahankan untuk backend **physics**
yang dapat di-switch. Lihat [migration.md](migration.md) untuk daftar perubahan
dari arsitektur multi-engine sebelumnya.

## Arah ketergantungan

```text
   core / events / tilemap / utils / services (non-optional)
              │                              │
              │                              ▼
              │                 backends.ports (IPhysics)
              ▼                              ▲
   rendering + handler                       │
   (Canvas2D, UBR, Handles)    backends.physics.pymunk / services.imgui (optional, lazy)
              ▲                              ▲
              └──────────────┬───────────────┘
                             │
                _bootstrap + lazy public facade
```

Root package `plyunit.__init__` memiliki peta export lazy. `import plyunit`
biasa tidak pernah memuat `pymunk`, `imgui_bundle`, atau `OpenGL`. Subsistem
engine non-opsional terintegrasi langsung dengan raylib tanpa lapisan protokol
perantara, sementara backend physics opsional mengisolasi vendornya di balik
`plyunit.backends.ports.physics` (`IPhysics`) dan ImGui opsional mengisolasi
`imgui_bundle`/`OpenGL` di balik facade lazy `plyunit.services.imgui`.

## Batas arsitektur saat ini

| Domain | API untuk core/user | Isolasi / batas | Implementasi konkret |
| --- | --- | --- | --- |
| Window | Export root `App`, `Window` | Service raylib langsung | `services/window.py` (`Window`) |
| Camera | Export root `Camera2D` | Service raylib langsung | `services/camera2d.py` (`Camera2D`) |
| Canvas/rendering | `Renderer`, `RenderPass`, `Canvas2D`, `UnifiedBufferBatch` | Raylib langsung + UBR C native | `rendering/canvas.py`, `rendering/scopes.py`, `rendering/ubr.py` |
| Resource handles & gambar CPU | `Image`, `Texture2D`, `RenderTexture`, `Shader`, `Font`, `StreamingTexture` | Dataclass/class raylib langsung (`Image` memuat operasi piksel CPU) | `handler.py` |
| Assets | `Assets` | Service raylib langsung + skema aset | `services/assets/` |
| Text/fonts | `Text`, `ShapedText`, `TemplateText` | Service raylib langsung + data shape | `services/text/` |
| Shaders | `Shaders`, `Shader` (tipe uniform via `raylib.enums.ShaderUniformDataType`) | Service raylib langsung | `services/shaders/` |
| Input | `Input`, `Mouse`, `Gamepad`, `Touch` | Service device raylib langsung | `services/input/` |
| Audio | `Audio` | Service raylib langsung + helper spasial | `services/audio/` |
| Physics (opsional) | `Physics`, `IPhysics`, API body/area/shape | `backends.ports.physics` + `_selector.py` (`PLYUNIT_PHYSICS`) | `backends/physics/pymunk/` |
| ImGui (opsional) | `ImGui`, `DrawCallback` | Facade lazy `services/imgui/__init__.py` | `services/imgui/service.py` |

`TileMapNode` memakai `Renderer.canvas` (`Canvas2D`) untuk render-target baking
dan mengirim chunk hasil bake atau tile satuan melalui `Renderer.render_sprite`.

## Composition root

`init` di `plyunit._bootstrap` merangkai aplikasi:

1. Mengonstruksi `Window`, `Canvas2D()`, `UnifiedBufferBatch()`, `Renderer`,
   `SceneManager`, `Assets`, `Animations`, dan camera default. Konstruksi
   `Renderer` hanya menyiapkan buffer CPU tanpa menginisialisasi GPU native.
2. Memanggil `app.init(cfg)`: membuka window, menyiapkan camera, lalu
   memanggil `Renderer.init()` / `ubr.init()` saat graphics context aktif.
3. Mengonstruksi service opsional `Physics` (`PLYUNIT_PHYSICS`, default
   `"pymunk"`), `ImGui` (`services/imgui`), dan `Audio` bila diaktifkan di
   `AppConfig`; registry global aktif menyimpannya.
4. `app.run()` memanggil `on_load` sebelum masuk ke main loop. Muat texture/font
   atau bake shape di sini (atau di hook load scene/node), bukan sebelum
   bootstrap.

Utilitas gameplay adalah service eksplisit:

```python
timers = pu.Timer()
tweens = pu.TweenAnimation()
bus = pu.EventBus()
spatial = pu.SpatialIndex(cell_size=64.0)
```

Service tersebut harus dikonstruksi saat registry App/global aktif jika
membutuhkan penyambungan otomatis.

## Nama service publik

Nama class service dan nama registry unik sengaja disamakan:

| Class | Query unik |
| --- | --- |
| `Physics` | `@Physics` |
| `ImGui` | `@ImGui` |
| `Audio` | `@Audio` |
| `Timer` | `@Timer` |
| `TweenAnimation` | `@TweenAnimation` |
| `EventBus` | `@EventBus` |
| `SpatialIndex` | `@SpatialIndex` |

Nama `*Service` yang lama bukan lagi alias kompatibilitas.

## Batas rendering saat ini

```text
SceneManager.render(renderer)
  → SceneUnit.dispatch_render(renderer)
  → NodeUnit/component render_submit(renderer, context)
  → Renderer.render_sprite / render_batch / render_sprites → FrameBuffer SoA
  → Renderer.render_shaped_text                            → glyph quads in SoA
  → Renderer.render_custom                                → callback Canvas2D terantre
  → Renderer.flush_all                                    → passes/state/native UBR
```

`SceneUnit` tidak memiliki hook `render_submit`. Pasang node renderer ke
`root`-nya, atau submit render level-app dari `App.update(dt)` sebelum
`flush_all`. Shape yang dipakai berulang memakai texture hasil cache
`canvas.create_*` lewat jalur sprite; geometri dinamis/debug memakai
`render_custom(draw_func=lambda canvas: canvas.draw_*())`. Method primitive
submit yang lama sudah dihapus.

Tidak ada enum `RenderPipeline` maupun penjadwal callback immediate. Mode scope GPU
(`blend_mode`, `texture_mode`, `scissor_mode`, `shader_mode`, `stencil_mode`)
berada langsung di `Canvas2D`; kendali siklus hidup Canvas tetap di
tangan pemanggil.

## Resource handle dan kepemilikan

Handle raylib konkret `Image`, `Texture2D`, `RenderTexture`, `Shader`, `Font`,
dan `StreamingTexture` (beserta alias `PixelBuffer` dan `TextureTarget`)
didefinisikan di `plyunit/handler.py` dan di-reexport secara lazy dari
`plyunit`.

- `Assets.get_asset(id)` / `Assets[id]` mengembalikan handle `Texture2D` secara
  langsung. `texture_id` adalah string ID logis; `source_rect` dan `parent_id`
  mendeskripsikan region dan entry cache pemiliknya. Tidak ada lagi
  `get_texture_data(...).texture`.
- `UnifiedBufferBatch.texture_id(handle)` mengekstrak numeric GPU identifier yang
  dipakai FrameBuffer/native runs.
- `Assets.store_texture` memindahkan kepemilikan root texture mandiri (termasuk
  shape yang di-bake). Resolve ulang handle barunya dari asset ID yang diberikan.
- `render_target.texture`, `font.texture`, dan `stream.texture` adalah
  attachment pinjaman (*borrowed*). Jangan pernah memasukkannya ke `Assets` atau
  meng-unload-nya secara terpisah.
- Reload, unload, atau atlas packing membuat handle aset sebelumnya tidak valid.
  Resolve kembali string ID logisnya; pastikan pemiliknya tetap hidup sampai draw
  yang antre selesai.
- Shutdown melepas resource scene/app dan service, lalu assets dan
  renderer/native batch, sebelum menutup window.

## Catatan batas yang diketahui

- **Physics dapat di-switch:** `Physics` mengisolasi `pymunk` di dalam
  `plyunit.backends.physics.pymunk` di balik `IPhysics` dan
  `plyunit.backends._selector` (`PLYUNIT_PHYSICS`). Pemakai disarankan import
  melalui `plyunit.services.physics`, `plyunit.backends.physics`, atau root `plyunit`.
- **ImGui opsional:** `plyunit.services.imgui` melakukan lazy-load terhadap
  `plyunit.services.imgui.service` saat atribut diakses sehingga `import plyunit`
  atau `import plyunit.services.imgui` tidak membutuhkan `imgui_bundle` atau `PyOpenGL`.
- **UBR native wajib:** `Renderer` mewajibkan ekstensi C `UnifiedBufferBatch`
  dan langsung gagal (*fail fast*) saat init bila ekstensi tidak ada.
- Sebagian helper modul dalam bersifat internal; anggap daftar `__all__` pada
  facade sebagai batas stabilitas publik.
- `Input` hanya memetakan aksi keyboard; `Gamepad` terpisah. Event keyboard
  membutuhkan `Input(emit_to_bus=True)` dan `EventBus` yang sudah terdaftar.
- Service input tidak melakukan poll otomatis pada fixed step; aplikasi yang
  memakai input event tunda harus melakukan poll sebelum dispatch `EventBus` awal.

## Peta source

Semua path di bawah ini relatif terhadap `packages/plyunit/`.

| Area | Path saat ini |
| --- | --- |
| App/config/logging | `src/plyunit/core/` |
| Unit tree/components | `src/plyunit/core/units/`, `core/components/` |
| Events | `src/plyunit/events/` |
| Raylib handles | `src/plyunit/handler.py` |
| Renderer, Canvas2D, UBR, stencil | `src/plyunit/rendering/` |
| Core services (assets, audio, camera2d, input, particles, scene, shaders, text, timers, tween, window) | `src/plyunit/services/` |
| Service ImGui opsional | `src/plyunit/services/imgui/` |
| Tipe & facade service physics lazy | `src/plyunit/services/physics/` |
| Physics ports (kontrak netral-backend) | `src/plyunit/backends/ports/` |
| Backend physics switchable (`pymunk`) | `src/plyunit/backends/physics/pymunk/` |
| Tilemap | `src/plyunit/services/tilemap/` |
| Composition root | `src/plyunit/_bootstrap.py` |

## Kesimpulan audit

Raylib kini menopang windowing, rendering, audio, input, assets, shader, dan text
secara langsung tanpa port perantara yang tidak perlu, sementara physics yang
dapat di-switch tetap terisolasi ketat di balik `backends.ports.physics`
(`IPhysics`) dan ImGui opsional tetap terisolasi lazy di bawah `services/imgui/`.
`packages/plyunit/tests/common/test_import_boundaries.py` menjaga isolasi vendor
opsional tersebut, dan `packages/plyunit/tests/common/test_public_facades.py`
memverifikasi lazy root export serta hilangnya path usang. Kewajiban UBR native
bersifat disengaja; jangan menambahkan fallback gambar pure-Python.
