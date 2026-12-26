# Tilemap system

`TileMapNode` loads orthogonal JSON maps, resolves tile GIDs through `Assets`, culls by chunk, renders baked chunks or individual tiles, and optionally spawns static collision through `Physics`.

JSON examples for maps, GID tilesets, and collision shapes are in [configuration-schemas.md](configuration-schemas.md#tilemap-and-tileset-configuration).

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

`Assets` is resolved from the global registry. If `Assets` is missing, map loading logs a warning and tiles will not render.

If `Physics` is enabled in `AppConfig`, `TileMapNode` also extracts static collision bodies from tileset physics metadata and submits them via `Physics.add_static_batch`.

## Data flow

```text
map JSON
  -> chunk store & GID-to-texture mapping via Assets
  -> optional render-target baking via Renderer.canvas
  -> visible chunk selection from Camera2D view
  -> Renderer.render_sprite submissions

collision metadata
  -> static body extraction & merging
  -> Physics.add_static_batch
```

## Rendering modes

Each tile layer supports `render_mode`:

| Mode | Behavior |
| --- | --- |
| `"auto"` | Currently behaves identically to `"tiles"` |
| `"baked"` | Bakes a chunk layer to a `RenderTexture` and submits one sprite per chunk |
| `"tiles"` | Submits one sprite per non-empty tile |

For all layers (including layer `"1"`), `y_sort_enabled=True` forces per-tile rendering (overriding `"baked"`) so individual tiles can sort by Y. Baked textures use point filtering with no mipmaps to keep pixel art sharp. Non-square `tile_size: [w, h]` is supported end-to-end.

## Layer fields

| Field | Parsed | Applied at runtime |
| --- | --- | --- |
| `render_mode` | Yes | Yes (`"auto"` matches `"tiles"`) |
| `y_sort_enabled` | Yes | Yes (overrides `"baked"` on all layers) |
| `z_offset` | Yes | Yes |
| `visible` | Yes | Yes (hidden layers skip baking and submission) |
| `opacity` | Yes | Yes (clamped `[0.0, 1.0]`, applied to sprite tint alpha) |
| `physics_enabled` | Yes | Yes (disabled layers skip baking and body spawning) |

## Public helper exports

`plyunit.services.tilemap` lazily exports editor- and tool-facing helpers alongside `TileMapNode` and schema loaders:

- Encoding registries: `DECODER_REGISTRY`, `ENCODER_REGISTRY`
- Tile geometry: `source_size`, `tile_dest_rect`, `tile_is_oversized`, `tile_overhang`
- Physics baking: `bake_all_chunks`, `bake_chunk_physics`, `build_gid_physics_map`

## Oversized tile images

Tiles whose source image is larger than one map cell:

- Keep their native dimensions.
- Anchor from the bottom-left of the map cell.
- Are excluded from baked chunk textures and submitted individually.

## Camera culling and chunk lifetime

The active `Camera2D` view selects visible chunk keys plus `margin_chunks`. Loaded chunks are managed with an LRU cache (`max_loaded_chunks`). Tilemap chunk culling is independent from `Physics` broadphase and `SpatialIndex`.

## Runtime editing

```python
gid = tilemap.get_gid_at(world_x, world_y, layer_id="1")

tilemap.set_tile(world_x, world_y, 12, "1")
tilemap.set_tile(world_x, world_y, 0, "1")  # clear tile (GID 0)
tilemap.fill((x, y, width, height), 4, "1")

bodies = tilemap.get_physics_bodies_in_chunk(chunk_key, layer_id="1")
```

Runtime edits update the chunk GID array and emit `tile_changed`. They do not automatically re-bake render textures or rebuild physics colliders.

## Physics lifecycle

When `@Physics` is registered, baked collision shapes are submitted with `Physics.add_static_batch`. Fallback physics baking may run on a background thread; `on_objects` fires after map parsing and does not guarantee background physics baking has finished. Unload the scene cleanly to remove spawned static bodies before loading another map.

## Y-sort

Tile layers use `y_sort_enabled`. Other scene sprites can opt in per node or enable Y-sorting on a layer globally:

```python
pu.Renderer.enable_y_sort_layer(0, enabled=True)
```

This setting is process-global renderer state, so disable it when leaving a scene that no longer needs it.

## Limitations

- Orthogonal maps only.
- `render_mode: "auto"` currently behaves identically to `"tiles"`.
- Baked textures use point filtering without mipmaps.
- Oversized tile images are always submitted individually.
