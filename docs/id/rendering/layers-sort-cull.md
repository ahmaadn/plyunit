# Layer, sort, dan culling

Urutan gambar dan culling menentukan hasil visual sekaligus seberapa panjang texture run bisa digabung oleh GPU.

## 1. Layer vs `z` / `z_index`

| Konsep | Fungsi | Dampak ke batching |
| --- | --- | --- |
| `layer` (`int`) | Pengelompokan besar (misalnya background, world, effects, UI) | Layer berbeda selalu dipisah menjadi run terpisah |
| `z` / `z_index` (`int` atau `float`) | Urutan di dalam satu layer | Nilai `z` berbeda memecah texture run saat depth sorting aktif |

Definisikan konstanta layer Anda sendiri di kode game:

```python
LAYER_WORLD = 0
LAYER_EFFECTS = 1

SpriteRenderer(texture=tex, layer=LAYER_WORLD, z_index=0)
renderer.render_batch(..., pass_name="world", layer=LAYER_EFFECTS, z=0)
```

Gunakan nilai `z` yang sama untuk objek yang tidak butuh urutan ketat (seperti partikel, rumput, atau kerumunan) agar tetap tergabung dalam satu batch.

## 2. Urutan sort

Pass dan layer selalu diurutkan lebih dulu. Di dalam satu layer, renderer memilih antara depth/Y-sort atau mengelompokkan berdasarkan texture dalam render state yang sama:

- Layer dengan depth-sort atau Y-sort mempertahankan urutan depth/Y.
- Layer sprite biasa bisa dikelompokkan ulang berdasarkan texture untuk mengurangi draw call, sehingga `z` bukan jaminan painter-order yang ketat pada layer tanpa sort.
- `Renderer.enable_y_sort_layer(layer, enabled=True)` mengaktifkan Y-sort secara global untuk satu layer.

## 3. Y-sort

Aktifkan Y-sort pada node atau layer saat sprite yang posisinya lebih rendah di layar harus digambar di depan sprite yang lebih tinggi:

```python
node.y_sort_enabled = True
```

Hindari mengaktifkan Y-sort pada ribuan partikel jika urutan tidak berpengaruh, karena hal ini memecah texture run.

## 4. Off-camera culling

Saat `SceneManager.render(renderer)` berjalan:

1. `SceneUnit` mengambil area pandang dari `@Camera2D.get_view_rect()` (beserta margin).
2. Jika `@SpatialIndex` terdaftar, `SceneUnit` menjalankan `spatial.query_aabb(...)`. Node di luar area tersebut melewati `render_submit`, tetapi traversal tetap memeriksa child node di bawahnya.
3. Tanpa `SpatialIndex`, `SceneUnit` memakai pengecekan AABB per node lewat `node.get_render_bounds()` (atau titik di `transform.world.position`).

| Skenario | `SpatialIndex` | Catatan |
| --- | --- | --- |
| Open world dengan banyak `NodeUnit` ber-bounds | Aktif | Atur `cell_size` sekitar 2 sampai 4 kali ukuran rata-rata entity |
| Daftar `render_batch` datar (partikel, peluru) | Nonaktif | Tidak ada overhead per-entity `NodeUnit` |

Lihat [../spatial-index.md](../spatial-index.md) untuk setup dan update inkremental `SpatialIndex`.
