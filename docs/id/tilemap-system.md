# Sistem tilemap

`TileMapNode` memuat map JSON orthogonal, memetakan GID tile melalui `Assets`, melakukan culling per chunk, merender chunk hasil bake atau per-tile, serta opsional membuat static collider melalui `Physics`.

Contoh JSON untuk map, tileset GID, dan collision shape tersedia di [configuration-schemas.md](configuration-schemas.md#tilemap-and-tileset-configuration).

## Setup

```python
import plyunit as pu


class Level(pu.SceneUnit):
    def on_load(self) -> None:
        tilemap = pu.TileMapNode(
            name="WorldMap",
            config_path="data/maps/level.json",
            on_objects=self._load_objects,
            pass_name="world",
            margin_chunks=1,
            max_loaded_chunks=64,
        )
        self.root.attach(tilemap)

    def _load_objects(self, objects) -> None: ...
```

`Assets` diambil dari registry global. Jika `Assets` tidak tersedia, pemuatan map tetap berjalan dengan peringatan dan tile tidak bisa ditampilkan.

Jika `Physics` aktif di `AppConfig`, `TileMapNode` otomatis mengekstrak static collision body dari metadata physics tileset dan mengirimkannya lewat `Physics.add_static_batch`.

## Alur data

```text
map JSON
  -> chunk store & pemetaan GID ke texture lewat Assets
  -> render-target baking opsional lewat Renderer.canvas
  -> seleksi chunk terlihat dari area pandang Camera2D
  -> submit ke Renderer.render_sprite

metadata collision
  -> ekstraksi & penggabungan static body
  -> Physics.add_static_batch
```

## Render mode

Setiap layer tile mendukung `render_mode`:

| Mode | Perilaku |
| --- | --- |
| `"auto"` | Saat ini berperilaku sama seperti `"tiles"` |
| `"baked"` | Meng-bake layer chunk ke `RenderTexture` lalu mengirim satu sprite per chunk |
| `"tiles"` | Mengirim satu sprite untuk setiap tile yang tidak kosong |

Untuk semua layer (termasuk layer `"1"`), `y_sort_enabled=True` memaksa mode per-tile (mengesampingkan `"baked"`) agar setiap tile dapat diurutkan berdasarkan koordinat Y. Texture hasil bake memakai point filtering tanpa mipmap agar pixel art tetap tajam. Nilai `tile_size: [w, h]` non-square didukung secara menyeluruh.

## Field pada layer

| Field | Di-parse | Diterapkan saat runtime |
| --- | --- | --- |
| `render_mode` | Ya | Ya (`"auto"` sama dengan `"tiles"`) |
| `y_sort_enabled` | Ya | Ya (mengesampingkan `"baked"` pada semua layer) |
| `z_offset` | Ya | Ya |
| `visible` | Ya | Ya (layer tersembunyi tidak di-bake dan tidak di-submit) |
| `opacity` | Ya | Ya (dibatasi `[0.0, 1.0]`, diterapkan ke alpha tint sprite) |
| `physics_enabled` | Ya | Ya (layer nonaktif tidak di-bake dan tidak membuat body) |

## Export helper publik

`plyunit.services.tilemap` mengekspor helper secara lazy untuk kebutuhan editor dan tool di samping `TileMapNode` serta loader skema:

- Registry encoding: `DECODER_REGISTRY`, `ENCODER_REGISTRY`
- Geometri tile: `source_size`, `tile_dest_rect`, `tile_is_oversized`, `tile_overhang`
- Baking physics: `bake_all_chunks`, `bake_chunk_physics`, `build_gid_physics_map`

## Gambar tile berukuran besar (oversized)

Tile dengan ukuran gambar melebihi satu cell map:

- Mempertahankan ukuran aslinya.
- Diposisikan dari sudut kiri-bawah cell map.
- Dikecualikan dari baked chunk texture dan di-submit secara terpisah.

## Camera culling dan masa hidup chunk

Area pandang `Camera2D` aktif menentukan chunk mana yang dirender ditambah `margin_chunks`. Chunk yang sudah dimuat dikelola dengan LRU cache (`max_loaded_chunks`). Culling chunk tilemap berjalan terpisah dari broadphase `Physics` dan `SpatialIndex`.

## Runtime editing

```python
gid = tilemap.get_gid_at(world_x, world_y, layer_id="1")

tilemap.set_tile(world_x, world_y, 12, "1")
tilemap.set_tile(world_x, world_y, 0, "1")  # hapus tile (GID 0)
tilemap.fill((x, y, width, height), 4, "1")

bodies = tilemap.get_physics_bodies_in_chunk(chunk_key, layer_id="1")
```

Perubahan saat runtime memperbarui array GID chunk dan memicu signal `tile_changed`. Perubahan ini tidak otomatis meng-bake ulang render texture atau membangun ulang physics collider.

## Lifecycle physics

Saat `@Physics` terdaftar, collision shape hasil bake dikirim lewat `Physics.add_static_batch`. Proses baking physics fallback dapat berjalan di background thread; callback `on_objects` dipanggil setelah parsing map selesai dan tidak menjamin baking physics di background sudah tuntas. Unload scene dengan benar agar static body ikut dibersihkan sebelum memuat map lain.

## Y-sort

Layer tile memakai `y_sort_enabled`. Sprite lain di dalam scene bisa mengaktifkan Y-sort per node atau mengaktifkannya secara global untuk satu layer:

```python
pu.Renderer.enable_y_sort_layer(0, enabled=True)
```

Pengaturan ini berlaku global pada renderer, jadi matikan kembali jika tidak lagi diperlukan di scene berikutnya.

## Batasan

- Hanya mendukung map orthogonal.
- `render_mode: "auto"` saat ini berperilaku sama seperti `"tiles"`.
- Texture hasil bake memakai point filtering tanpa mipmap.
- Gambar tile oversized selalu di-submit terpisah.
