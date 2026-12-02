# Architecture layers

`plyunit` mengintegrasikan **raylib** secara langsung sebagai satu-satunya backend
engine game bawaan, sambil tetap mempertahankan batas **ports-and-adapters** untuk
engine **physics** yang opsional dan dapat di-switch serta isolasi lazy untuk
**ImGui** opsional. Source root berada di `packages/plyunit/src/plyunit/`; tata
letak layer `common` / `engine` / `api` lama tidak lagi digunakan.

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

| Boundary | Boleh bergantung pada | Tidak boleh bergantung pada |
| --- | --- | --- |
| `core`, `events`, `rendering`, `tilemap`, `utils` | Modul domain, `raylib` (di rendering), `handler`, `backends.ports`, stdlib/numpy | Vendor opsional (`pymunk`, `imgui`, `imgui_bundle`, `OpenGL`), `backends.physics.*`, `services.imgui.*` |
| `services` (selain `services/imgui`) | Data domain, `raylib`, `handler`, `backends.ports`, stdlib/numpy | Vendor opsional (`pymunk`, `imgui`, `imgui_bundle`, `OpenGL`), `backends.physics.pymunk.*` |
| `backends.ports` | Kontrak physics/unit netral-backend (`IPhysics`, `BodyStateView`, `AreaStateView`, `IUnit`, `IServiceUnit`) | Backend physics konkret, `pymunk`, `raylib`, `imgui`, `OpenGL` |
| `backends.physics.*` | `backends.ports`, tipe domain, library vendor physics (`pymunk`) | Ketergantungan domain langsung ke vendor physics konkret |
| `services.imgui` | `imgui_bundle`, `OpenGL`, `raylib` opsional | Import eager dari `plyunit` atau `plyunit.services.imgui` |
| `plyunit._bootstrap` | Service raylib konkret, `Canvas2D`/`UnifiedBufferBatch`, `Physics`/`ImGui`/`Audio` opsional | Memindahkan inisialisasi backend opsional ke root import eager |
| `plyunit.__init__` | Peta export lazy (`create_lazy_loader`) | Meng-import `pymunk`, `imgui_bundle`, atau `OpenGL` secara eager saat `import plyunit` |

## Services, rendering, dan resource

Service raylib dan data domain berada langsung di `plyunit/services/`:

- `window.py` (`Window`), `camera2d.py` (`Camera2D`)
- `assets/` (`schemas.py`, `atlas.py`, `service.py` berisi `Assets`)
- `audio/` (`_types.py`, `spatial.py`, `service.py` berisi `Audio`)
- `input/` (`_types.py`, `action_event.py`, `input.py`, `mouse.py`, `gamepad.py`, `touch.py`)
- `shaders/` (`uniform.py`, `service.py` berisi `Shaders`)
- `text/` (`shape.py` berisi `ShapedText`, `TemplateText`; `service.py` berisi `Text`)
- `animations.py`, `scene_manager.py`, `spatial_index.py`, `timers/`, `tween/`
- Service opsional lazy: `services/physics/` (`_types.py` + lazy loader ke `backends.physics`) dan `services/imgui/` (lazy loader ke `services/imgui/service.py`)

Resource handle raylib konkret — `Image` (termasuk operasi CPU loading, transform, filter, dan alpha), `Texture2D`, `RenderTexture`, `Shader`,
`Font`, dan `StreamingTexture` (plus alias `PixelBuffer` dan `TextureTarget`) —
berada di `plyunit/handler.py` dan di-reexport secara lazy dari `plyunit`.

Komponen rendering berada langsung di `plyunit/rendering/`, mencakup
`Canvas2D` (`canvas.py`), `UnifiedBufferBatch` (`ubr.py`), `Renderer`
(`renderer.py`), `FrameBuffer` (`frame_buffer.py`), `stencil.py`, dan
`streaming_texture.py` (dengan helper CFFI/GL bersama di `plyunit/utils/ffi.py`).

`Texture2D.texture_id` adalah string asset ID logis. Hanya
`UnifiedBufferBatch.texture_id(handle)` yang me-resolve numeric GPU ID untuk run
native. Attachment milik render-target, font-atlas, dan streaming texture
bersifat pinjaman (*borrowed*); `Assets` tidak boleh mengadopsi atau melepasnya
secara terpisah.

## Komposisi dan inisialisasi

`plyunit._bootstrap.init` mengonstruksi `Window`, `Canvas2D()`,
`UnifiedBufferBatch()`, `Renderer`, `SceneManager`, `Assets`, dan `Animations`,
lalu memanggil `app.init(cfg)`. `App.init` membuka window, menyiapkan camera
default, dan baru kemudian memanggil `Renderer.init()` untuk menginisialisasi
resource GPU native. Service opsional `Physics`, `ImGui`, dan `Audio` dibuat
setelah `app.init(cfg)` selesai. Pemuatan resource game dan aset GPU dilakukan di
`on_load` / `on_ready`, setelah bootstrap.

`Canvas2D` adalah concrete class (`Canvas2D()`) yang membungkus langsung fungsi
gambar raylib melalui binding `staticmethod` (`__slots__ = ()`).

## Penjaga batas arsitektur

`packages/plyunit/tests/common/test_import_boundaries.py` memastikan modul core,
service non-opsional, dan `backends.ports` tidak pernah meng-import vendor
opsional (`pymunk`, `imgui`, `imgui_bundle`, `OpenGL`) ataupun path adapter
opsional konkret (`backends.physics.*`, `services.imgui.*`), serta memastikan
`backends.ports` bebas dari `raylib`. Aturan import ini memeriksa import
biasa, typing-only, relatif, maupun dynamic import literal.

Lihat [architecture-hexagonal-audit.md](architecture-hexagonal-audit.md) untuk
peta source lengkap dan [migration.md](migration.md) untuk perubahan API.
