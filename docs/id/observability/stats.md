# Statistik dan profiling

Counter dan timing opsional untuk memantau performa hot path di `plyunit`. Semua hook ini nonaktif secara default tanpa beban performa. Matikan kembali pada build rilis.

> Index: [../index.md](../index.md)

## 1. Daftar counter

| Stat | Pemilik | Satuan | Flag |
| --- | --- | --- | --- |
| `sprite_count`, `sprite_batch_count` | `Renderer.frame_profile` | item | `renderer.profile_enabled = True` |
| `custom_item_count` | `Renderer.frame_profile` | item | `renderer.profile_enabled = True` |
| `render_item_count`, `draw_call_count` | `Renderer.frame_profile` | jumlah | `renderer.profile_enabled = True` |
| `render_total_ms`, `render_sort_ms`, `render_flush_ms` | `Renderer.frame_profile` | ms | `renderer.profile_enabled = True` |
| `update_nodes_ms`, `update_sync_ms`, `render_submit_ms` | `SceneUnit.frame_profile` | ms | `scene.profile_enabled = True` |
| `transform_dirty_count` | `SceneUnit.frame_profile` | jumlah | `scene.profile_enabled = True` |
| `last_dirty_count`, `last_full_count`, `last_update_ms` | `SpatialIndex.stats` | jumlah / ms | `SpatialIndex(cell_size=64.0, stats_enabled=True)` |
| `fixed_step_count` | `App` | jumlah | Selalu tercatat |

## 2. Renderer profile

```python
renderer.profile_enabled = True
# ... jalankan satu frame ...
fp = renderer.last_frame_profile
print(fp["sprite_count"], fp["draw_call_count"], fp["render_total_ms"])
```

Saat `profile_enabled` bernilai `False`, `frame_profile` tetap kosong dan semua pencatatan dilewati.

## 3. SpatialIndex stats

```python
spatial = pu.SpatialIndex(cell_size=64.0, stats_enabled=True)
# ... jalankan beberapa frame ...
print(spatial.stats.last_dirty_count)   # node yang diperbarui pada flush terakhir
print(spatial.stats.last_full_count)    # node yang diindeks oleh refresh_scene terakhir
```

Biarkan `stats_enabled=False` pada build rilis untuk menghindari state tambahan.

## 4. SceneUnit profile

```python
scene.profile_enabled = True
# ... jalankan satu frame ...
print(scene.last_frame_profile)
```

`transform_dirty_count` dicatat sebelum `TransformStore.sync()` berjalan, sehingga menunjukkan berapa banyak node yang transform-nya berubah pada step tersebut.

## 5. Menampilkan stats di ImGui overlay

Anda bisa membaca dictionary ini di dalam draw callback `ImGui` untuk membuat debug overlay. Matikan overlay saat menjalankan benchmark agar tidak memengaruhi pengukuran frame time.
