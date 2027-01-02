# Assets, tilemap, and particles

Overview of `Assets`, `TileMapNode`, `ParticlePool` / `ParticleEmitter`, `Camera2D`, shaders, and text.

## 1. Assets

`pu.init` creates `Assets` and attaches it to `app.assets` (also available via `self.one("@Assets", scope="global")`).

Example: `uv run plyunit-example --assets` (`examples/test_assets/`).

```python
from pathlib import Path
import plyunit as pu


class MyApp(pu.App):
    def on_load(self) -> None:
        self.assets.load_spritesheet("vfs://tile/tileset.json")
        self.assets.load_asset("vfs://sprites/player.png")
        tex = self.assets.get_asset("sprites/player")  # or self.assets["sprites/player"]
```

Complete JSON schemas for assets, spritesheets, and animations are in [configuration-schemas.md](configuration-schemas.md).

### In-memory texture atlas

`Assets.build_texture_atlas()` packs loaded textures into one or more in-memory atlas pages without writing files to disk:

```python
class MyApp(pu.App):
    def on_load(self) -> None:
        self.assets.load_spritesheet("vfs://tile/tileset.json")
        self.assets.load_asset("vfs://sprites/player.png")
        self.assets.build_texture_atlas(
            atlas_id="atlas",
            max_size=2048,
            padding=2,
        )
```

- Asset IDs stay the same; cache entries are redirected to atlas regions.
- Spritesheet regions and `Animations` frames are remapped automatically, and old standalone textures are unloaded from the GPU.
- Textures larger than `max_size` remain standalone; overflow assets spill into extra atlas pages.
- Call `build_texture_atlas()` after loading assets and before scenes or entities cache raw `Texture2D` references (`SpriteRenderer` using `asset_id` resolves lazily per frame).

Example: `uv run plyunit-example --texture-atlas` (`examples/example_texture_atlas.py`).

## 2. Tilemap

`TileMapNode` loads orthogonal JSON maps, culls chunks against the camera, renders baked chunks or individual tiles, and optionally spawns static physics colliders.

```python
class Level(pu.SceneUnit):
    def on_load(self) -> None:
        self.tilemap = pu.TileMapNode("WorldMap", "vfs://maps/level.json")
        self.root.attach(self.tilemap)
```

See [tilemap-system.md](tilemap-system.md) for chunk streaming, rendering modes, runtime editing, and physics integration, and [configuration-schemas.md](configuration-schemas.md#tilemap-and-tileset-configuration) for the JSON format.

## 3. Particles

### Option A: `ParticlePool` service

`ParticlePool` is a global `ServiceUnit` (`@ParticlePool`) backed by a native Rust Structure-of-Arrays (SoA) pool (`plyunit._native.particle`) with explicit batch `ParticleView` methods and optional spritesheet animation.

```python
import plyunit as pu


@pu.register_particle("fire_puff")
class FirePuffView(pu.ParticleView):
    def init(self) -> None:
        self.set_acc_y(-60.0)
        self.set_spritesheet("explosion_sheet", fps=12.0, loop=False)

    def behave(self, dt: float) -> None:
        self.set_alpha_from_life(255.0)


# In App.on_load:
self.particles = pu.ParticlePool()

# Emit particles:
self.particles.play_effect("explosion", (x, y))
self.particles.emit_burst(
    16, behavior="fire_puff", position=(x, y), speed_range=(40.0, 120.0)
)

# In fixed_update (or pass auto_update=True when constructing ParticlePool):
self.particles.update(dt)

# In render_submit:
self.particles.submit(pass_name="world", layer=2)
```

`ParticleView` animation helpers:

- `set_spritesheet("sheet_id", regions=..., fps=..., loop=...)`: uses regions registered in `Assets`.
- `set_frames(["frame_0", "frame_1"], ...)`: uses ordered `Assets` IDs or `Texture2D` handles.
- `set_spritesheet_grid("sheet_id", frame_count, sheet_cols, frame_size, ...)`: uniform grid slicing.
- `set_animation_clip("clip_name", ...)`: uses clips from `Animations`.

Example: `uv run plyunit-example --particles` (`examples/example_particles.py`).

### Option B: `ParticleEmitter` component

Attach `ParticleEmitter` to any `NodeUnit` to emit into `@ParticlePool` at the node's world position:

```python
from plyunit.services.particles.components import ParticleEmitter

emitter = ParticleEmitter(behavior="spark", rate=40.0, playing=True)
node.add_component(emitter)
```

### Option C: Flat sprite batch

For thousands of simple quads without per-particle Python behavior, use `renderer.render_batch(...)` directly. See [batch-render.md](batch-render.md).

## 4. Camera2D

`Camera2D` is a center-follow camera with optional easing, dead zone, and world limits. Update it once per render frame inside `App.update(dt)`:

```python
self.camera = pu.Camera2D(size=(320, 240), position=(0, 0), slowness=0.3)
self.camera.setup(800, 600)
self.camera.set_target(player)  # NodeUnit or (x, y)
self.camera.set_dead_zone(64, 48)
self.camera.teleport(player)  # snap immediately
```

| Member | Meaning |
| --- | --- |
| `pos` | Current camera focus (world center) |
| `slowness` | Follow easing; `<= 0` snaps immediately (alias: `lerp_speed`) |
| `set_dead_zone(w, h)` | Dead zone before the camera starts following |
| `set_limits(...)` | Optional world-space clamp on `pos` |

Example: `uv run plyunit-example --scissor-camera`.

## 5. Shaders, render targets, and text

| Example CLI | Topic |
| --- | --- |
| `uv run plyunit-example --shader` | Custom shaders (`Shaders`, `Shader`) |
| `uv run plyunit-example --render-target` | Offscreen `RenderTexture` |
| `uv run plyunit-example --blend-modes` | `BlendMode` states |
| `uv run plyunit-example --stencil` | Stencil masking |
| `uv run plyunit-example --streaming-texture` | `StreamingTexture` updates |
| `uv run plyunit-example --text-font` | `Text`, `TemplateText`, and `Renderer.render_shaped_text` |

## 6. Common pitfalls

| Issue | Fix |
| --- | --- |
| Assets fail to load | Ensure `AppConfig.assets_path` points to your asset root and use `vfs://` or `uid://` URIs |
| Blank tilemap | Verify map path and tileset JSON paths |
| Particles do not appear | Call `particles.submit(...)` inside `render_submit` or `App.update` |
| Leftover tilemap colliders | Clear statics or unload the scene cleanly |
| Wrong sprite region after atlas build | Call `build_texture_atlas()` before scenes or entities cache `Texture2D` handles |
