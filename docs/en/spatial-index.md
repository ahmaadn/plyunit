# SpatialIndex

`SpatialIndex` is an optional spatial hash service for fast area queries and off-screen frustum culling.

```python
spatial = pu.SpatialIndex(cell_size=64.0)
# Registered globally under "@SpatialIndex"
```

Choose `cell_size` around 2 to 4 times the size of an average entity.

## Incremental updates

When `SpatialIndex` is registered, the engine keeps it in sync automatically after `TransformStore.sync()` on each fixed step:

1. On first encounter with a scene, `spatial.refresh_scene(scene)` indexes the scene root and existing nodes.
2. On subsequent steps, only nodes whose world transform changed are updated (`mark_dirty_many` and `flush_dirty`).
3. Dynamic physics bodies are marked dirty after `Physics` writes their poses back to transforms.

You can trigger a full rebuild manually after teleporting many entities at once:

```python
spatial.refresh_scene(scene)
```

Node bounds come from `get_render_bounds()` `(x, y, w, h)` or fall back to a point at the node's world position.

For profiling counters, construct with `stats_enabled=True`:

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

## Culling behavior

When `@SpatialIndex` is registered and a camera view is active:

- `SceneUnit` queries `query_aabb(...)` for the camera bounds.
- Nodes outside the candidate set skip `render_submit`, while traversal still recurses into their children.

Without `SpatialIndex`, `SceneUnit` falls back to per-node AABB culling. For flat `render_batch` workloads (such as thousands of particles or a bunny benchmark), leave `SpatialIndex` disabled.

Details: [rendering/layers-sort-cull.md](rendering/layers-sort-cull.md).
