# Assets, tilemap, dan particles

Ringkasan penggunaan `Assets`, `TileMapNode`, `ParticlePool` / `ParticleEmitter`, `Camera2D`, shader, dan text.

## 1. Assets

`pu.init` membuat instance `Assets` di `app.assets` (juga bisa diambil lewat `self.one("@Assets", scope="global")`).

Contoh bawaan: `uv run plyunit-example --assets` (`examples/test_assets/`).

```python
from pathlib import Path
import plyunit as pu


class MyApp(pu.App):
    def on_load(self) -> None:
        self.assets.set_assets_path(Path(__file__).parent / "data")
        self.assets.load_spritesheet("tile/tileset.json")
        self.assets.load_asset("sprites/player.png")
        tex = self.assets.get_asset("player")  # atau self.assets["player"]
```

Skema JSON lengkap untuk asset, spritesheet, dan animasi ada di [configuration-schemas.md](configuration-schemas.md).

### Texture atlas di memori

`Assets.build_texture_atlas()` menggabungkan texture yang sudah dimuat ke satu atau beberapa halaman atlas di memori tanpa menulis file ke disk:

```python
class MyApp(pu.App):
    def on_load(self) -> None:
        self.assets.load_spritesheet("tile/tileset.json")
        self.assets.load_asset("sprites/player.png")
        self.assets.build_texture_atlas(
            atlas_id="atlas",
            max_size=2048,
            padding=2,
        )
```

- Asset ID tidak berubah; cache otomatis diarahkan ke region atlas.
- Region spritesheet dan frame `Animations` ikut di-remap, dan texture lama dilepas dari GPU.
- Texture yang lebih besar dari `max_size` tetap berdiri sendiri, sedangkan kelebihan asset masuk ke halaman atlas tambahan.
- Panggil `build_texture_atlas()` setelah memuat asset dan sebelum scene atau entity menyimpan referensi `Texture2D` mentah (`SpriteRenderer` dengan `asset_key` aman karena di-resolve tiap frame).

Contoh bawaan: `uv run plyunit-example --texture-atlas` (`examples/example_texture_atlas.py`).

## 2. Tilemap

`TileMapNode` memuat map JSON orthogonal, melakukan culling chunk berdasarkan kamera, merender chunk hasil bake atau per-tile, dan opsional membuat static physics collider.

```python
class Level(pu.SceneUnit):
    def on_load(self) -> None:
        self.tilemap = pu.TileMapNode("WorldMap", "data/maps/level.json")
        self.root.attach(self.tilemap)
```

Lihat [tilemap-system.md](tilemap-system.md) untuk detail chunk streaming, render mode, runtime editing, dan integrasi physics, serta [configuration-schemas.md](configuration-schemas.md#tilemap-and-tileset-configuration) untuk format JSON.

## 3. Particles

### Opsi A: Service `ParticlePool`

`ParticlePool` adalah `ServiceUnit` global (`@ParticlePool`) berbasis native Rust Structure-of-Arrays (SoA) (`plyunit._native.particle`) dengan method batch eksplisit `ParticleView` dan dukungan animasi spritesheet opsional.

```python
import plyunit as pu


@pu.register_particle("fire_puff")
class FirePuffView(pu.ParticleView):
    def init(self) -> None:
        self.set_acc_y(-60.0)
        self.set_spritesheet("explosion_sheet", fps=12.0, loop=False)

    def behave(self, dt: float) -> None:
        self.set_alpha_from_life(255.0)


# Di App.on_load:
self.particles = pu.ParticlePool()

# Memunculkan partikel:
self.particles.play_effect("explosion", (x, y))
self.particles.emit_burst(
    16, behavior="fire_puff", position=(x, y), speed_range=(40.0, 120.0)
)

# Di fixed_update (atau set auto_update=True saat membuat ParticlePool):
self.particles.update(dt)

# Di render_submit:
self.particles.submit(pass_name="world", layer=2)
```

Helper animasi pada `ParticleView`:

- `set_spritesheet("sheet_id", regions=..., fps=..., loop=...)`: memakai region yang terdaftar di `Assets`.
- `set_frames(["frame_0", "frame_1"], ...)`: memakai daftar ID `Assets` atau handle `Texture2D`.
- `set_spritesheet_grid("sheet_id", frame_count, sheet_cols, frame_size, ...)`: memotong spritesheet berbentuk grid seragam.
- `set_animation_clip("clip_name", ...)`: memakai clip dari `Animations`.

Contoh bawaan: `uv run plyunit-example --particles` (`examples/example_particles.py`).

### Opsi B: Component `ParticleEmitter`

Pasang `ParticleEmitter` ke `NodeUnit` agar partikel muncul mengikuti posisi world node tersebut ke dalam `@ParticlePool`:

```python
from plyunit.services.particles.components import ParticleEmitter

emitter = ParticleEmitter(behavior="spark", rate=40.0, playing=True)
node.add_component(emitter)
```

### Opsi C: Flat sprite batch

Untuk ribuan quad sederhana tanpa perilaku per-partikel di Python, gunakan `renderer.render_batch(...)` secara langsung. Lihat [batch-render.md](batch-render.md).

## 4. Camera2D

`Camera2D` adalah kamera center-follow dengan dukungan easing, dead zone, dan batas area world. Perbarui kamera sekali per render frame di dalam `App.update(dt)`:

```python
self.camera = pu.Camera2D(size=(320, 240), position=(0, 0), slowness=0.3)
self.camera.setup(800, 600)
self.camera.set_target(player)  # NodeUnit atau (x, y)
self.camera.set_dead_zone(64, 48)
self.camera.teleport(player)  # langsung pindah ke target
```

| Member | Fungsi |
| --- | --- |
| `pos` | Titik fokus kamera saat ini (tengah world) |
| `slowness` | Easing pergerakan kamera; `<= 0` langsung snap (alias: `lerp_speed`) |
| `set_dead_zone(w, h)` | Area dead zone sebelum kamera mulai mengikuti target |
| `set_limits(...)` | Batas area opsional untuk `pos` kamera |

Contoh bawaan: `uv run plyunit-example --scissor-camera`.

## 5. Shader, render target, dan text

| CLI example | Topik |
| --- | --- |
| `uv run plyunit-example --shader` | Custom shader (`Shaders`, `Shader`) |
| `uv run plyunit-example --render-target` | Offscreen `RenderTexture` |
| `uv run plyunit-example --blend-modes` | Mode blending (`BlendMode`) |
| `uv run plyunit-example --stencil` | Stencil masking |
| `uv run plyunit-example --streaming-texture` | Update `StreamingTexture` |
| `uv run plyunit-example --text-font` | `Text`, `TemplateText`, dan `Renderer.render_shaped_text` |

## 6. Masalah umum

| Masalah | Solusi |
| --- | --- |
| Asset gagal dimuat | Berikan path absolut atau yang sudah di-resolve ke `set_assets_path` |
| Tilemap kosong | Pastikan path map dan JSON tileset valid |
| Partikel tidak muncul | Panggil `particles.submit(...)` di `render_submit` atau `App.update` |
| Sisa collider tilemap tertinggal | Bersihkan static body atau unload scene dengan benar |
| Region sprite salah setelah build atlas | Panggil `build_texture_atlas()` sebelum scene/entity menyimpan `Texture2D` |
