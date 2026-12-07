# SpatialIndex

## 1. SpatialIndex

Service opsional (spatial hash) untuk query area dan culling di luar layar.

```python
pu.SpatialIndex(cell_size=64.0)
# unique name: SpatialIndex → query "@SpatialIndex"
```

### Auto refresh (incremental, M5)

Setelah transform di-sync tiap fixed update:

1. **Bootstrap** (first encounter): `spatial.refresh_scene(scene)` — full rebuild
   so the scene root + pre-existing nodes enter the index.
2. **Default path**: `spatial.mark_dirty_many(recomputed) + flush_dirty()` —
   only nodes whose world transform changed this step are upserted.
3. **Physics movers**: `Physics._post_step_sync` marks dynamic bodies
   dirty after `apply_physics_state` (which bypasses transform dirty).
4. **Full rebuild** remains available for debug / teleport-all:

```python
spatial.refresh_scene(scene)  # clear + rebuild all in-scene nodes
```

Bounds: `get_render_bounds()` **(x, y, w, h)** atau point di world position.

Opt-in counters: `SpatialIndex(cell_size=64.0, stats_enabled=True)` → `spatial.stats.last_dirty_count`
/ `last_full_count` / `last_update_ms`.

### Manual API

```python
spatial.set_bounds(key, min_x, min_y, max_x, max_y)
spatial.detach(key)
hits = spatial.query_aabb(min_x, min_y, max_x, max_y)
spatial.clear()
```

### Cull

Jika service terdaftar + camera view:

- `candidates = query_aabb(view as min/max)`
- Node tidak di set → skip **submit**, tetap **recurse** children

Tanpa service: AABB fallback.
**Bunny / flat batch:** biarkan SpatialIndex off.

Detail: [rendering/layers-sort-cull.md](rendering/layers-sort-cull.md).

## 2. Gotchas

| Issue | Fix |
| --- | --- |
| Weak unique registry tests | Simpan strong ref ke service di test |
| cell_size | ~2–4× ukuran entity rata-rata |

## 3. Lihat juga

- [engine-core.md](engine-core.md)
- [frame-execution-order.md](frame-execution-order.md)
