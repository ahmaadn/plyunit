# Layers, sort, and culling

Draw order and culling control both visual layering and how long GPU texture runs stay merged.

## 1. Layer vs `z` / `z_index`

| Concept | Purpose | Batching impact |
| --- | --- | --- |
| `layer` (`int`) | Coarse grouping (for example background, world, effects, UI) | Different layers always form separate runs |
| `z` / `z_index` (`int` or `float`) | Ordering within a layer | Different `z` keys split texture runs when depth sorting is active |

Define your own integer layer constants in game code:

```python
LAYER_WORLD = 0
LAYER_EFFECTS = 1

SpriteRenderer(texture=tex, layer=LAYER_WORLD, z_index=0)
renderer.render_batch(..., pass_name="world", layer=LAYER_EFFECTS, z=0)
```

Share the same `z` value for objects that do not need strict relative ordering (such as particles, grass, or crowds) so they stay in one batch.

## 2. Sort order

Passes and layers are ordered first. Within a layer, the renderer either sorts by depth/Y-sort key or regroups by texture within the same render state:

- Depth-sorted or Y-sorted layers preserve depth/Y ordering.
- Ordinary sprite layers may regroup by texture to reduce draw calls, so `z` is not a strict painter-order guarantee on un-sorted layers.
- `Renderer.enable_y_sort_layer(layer, enabled=True)` toggles Y-sorting globally for a layer.

## 3. Y-sort

Enable Y-sort on a node or layer when sprites lower on screen should draw in front of sprites higher up:

```python
node.y_sort_enabled = True
```

Avoid enabling Y-sort on thousands of particles when ordering does not matter, as it fragments texture runs.

## 4. Off-camera culling

During `SceneManager.render(renderer)`:

1. `SceneUnit` reads the view rectangle from `@Camera2D.get_view_rect()` (with margin).
2. If `@SpatialIndex` is registered, `SceneUnit` queries `spatial.query_aabb(...)`. Nodes outside the candidate set skip `render_submit`, while traversal still visits their children.
3. Without `SpatialIndex`, `SceneUnit` falls back to per-node AABB culling using `node.get_render_bounds()` (or a point at `transform.world.position`).

| Workload | `SpatialIndex` | Notes |
| --- | --- | --- |
| Open world with many bounded `NodeUnit` objects | On | Set `cell_size` to 2 to 4 times the average entity size |
| Flat `render_batch` lists (particles, bullets) | Off | No per-entity `NodeUnit` overhead |

See [../spatial-index.md](../spatial-index.md) for `SpatialIndex` setup and incremental updates.
