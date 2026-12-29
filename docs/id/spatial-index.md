# SpatialIndex

`SpatialIndex` adalah service spatial hash opsional untuk query area cepat dan off-screen frustum culling.

```python
spatial = pu.SpatialIndex(cell_size=64.0)
# Terdaftar secara global sebagai "@SpatialIndex"
```

Pilih `cell_size` sekitar 2 sampai 4 kali ukuran rata-rata entity di game Anda.

## Update inkremental

Saat `SpatialIndex` terdaftar, engine otomatis menjaganya tetap sinkron setelah `TransformStore.sync()` pada tiap fixed step:

1. Saat scene pertama kali ditemui, `spatial.refresh_scene(scene)` mengindeks seluruh node yang sudah ada.
2. Pada step berikutnya, hanya node yang world transform-nya berubah yang diperbarui (`mark_dirty_many` dan `flush_dirty`).
3. Dynamic physics body ditandai dirty setelah `Physics` menulis posisi barunya ke transform.

Anda bisa memicu rebuild penuh secara manual jika memindahkan banyak entity sekaligus:

```python
spatial.refresh_scene(scene)
```

Bounds tiap node diambil dari `get_render_bounds()` `(x, y, w, h)`, atau memakai titik posisi world jika tidak ada bounds.

Untuk melihat statistik performa, aktifkan `stats_enabled=True`:

```python
spatial = pu.SpatialIndex(cell_size=64.0, stats_enabled=True)
print(
    spatial.stats.last_dirty_count,
    spatial.stats.last_full_count,
    spatial.stats.last_update_ms,
)
```

## Manual API

```python
spatial.set_bounds(key, min_x, min_y, max_x, max_y)
spatial.detach(key)
hits = spatial.query_aabb(min_x, min_y, max_x, max_y)
spatial.clear()
```

## Perilaku culling

Saat `@SpatialIndex` aktif bersama kamera:

- `SceneUnit` memanggil `query_aabb(...)` memakai area pandang kamera.
- Node yang tidak masuk hasil query melewati `render_submit`, tetapi traversal tetap memeriksa child node di bawahnya.

Tanpa `SpatialIndex`, `SceneUnit` memakai pengecekan AABB per node. Untuk workload `render_batch` datar (seperti ribuan partikel atau benchmark sprite), biarkan `SpatialIndex` nonaktif.

Detail: [rendering/layers-sort-cull.md](rendering/layers-sort-cull.md).
