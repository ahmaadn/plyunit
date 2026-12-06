"""Example: ``ParticlePool`` ServiceUnit with flyweight behaviors, effects,
animated spritesheets, and ``TileMapCollider`` tile collisions.

Demonstrates:
- Registering ``ParticlePool`` as a singleton ``ServiceUnit`` on the app
- Built-in composite effects (``"explosion"``) and flyweight ``ParticleView`` behaviors
- Animated spritesheet particles backed by ``Assets``
- Particle-tile collisions using ``TileMapCollider`` + ``TileMapNode`` (solid blocks
  bounce particles while ``is_one_way`` tiles let particles pass through)

Controls:
- Left mouse click: trigger ``explosion`` effect at cursor
- Right mouse click: spawn animated spritesheet burst at cursor
- Middle mouse click: toggle ``TileMapCollider`` ON / OFF
"""

from __future__ import annotations

import math

import plyunit as pu
from plyunit.services.tilemap.schemas import parse_map_config


@pu.register_particle("sparkle_sheet")
class SparkleSheetView(pu.ParticleView):
    """Animated 4-frame spritesheet particle registered through ``Assets``."""

    __slots__ = ()

    def init(self) -> None:
        self.acc_y = 260.0
        self.bounce = 0.6
        self.size = self.rand_uniform(0.9, 1.8)
        self.angular_velocity = self.rand_uniform(-160.0, 160.0)
        self.set_spritesheet_grid(
            "sparkle_sheet",
            frame_count=4,
            sheet_cols=4,
            frame_size=(16.0, 16.0),
            fps=10.0,
            loop=True,
            phase=self.rand_uniform(0.0, 4.0),
        )

    def behave(self, dt: float) -> None:
        _ = dt
        self.alpha = self.life_ratio * 255.0


def _register_tile_textures(assets: pu.Assets) -> None:
    """Create procedural solid and one-way tile textures in ``Assets``."""
    solid = pu.Image.gen_color(32, 32, (46, 56, 82, 255))
    inner = pu.Image.gen_color(28, 28, (32, 40, 60, 255))
    try:
        solid.blit(inner, (2, 2))
    finally:
        inner.unload()
    assets.load_from_image("tile_solid", solid, take_ownership=True)

    oneway = pu.Image.gen_color(32, 32, (0, 0, 0, 0))
    plank = pu.Image.gen_color(32, 8, (70, 195, 185, 255))
    try:
        oneway.blit(plank, (0, 0))
    finally:
        plank.unload()
    assets.load_from_image("tile_oneway", oneway, take_ownership=True)


def _build_arena_tilemap() -> pu.TileMapNode:
    """Build a 25x16 tile arena (800x512 px) with solid blocks and a one-way bridge."""
    tile_size = 32
    chunk_size = 32
    cols = 25
    rows = 16
    grid = [0] * (chunk_size * chunk_size)

    def set_cell(c: int, r: int, gid: int) -> None:
        grid[r * chunk_size + c] = gid

    # Solid floor (row 15) and side walls (col 0, col 24)
    for c in range(cols):
        set_cell(c, rows - 1, 1)
    for r in range(rows):
        set_cell(0, r, 1)
        set_cell(cols - 1, r, 1)

    # Stepped solid platforms and center pedestal (GID 1 -> solid)
    for c in range(4, 10):
        set_cell(c, 11, 1)
    for c in range(15, 21):
        set_cell(c, 10, 1)
    for c in range(11, 14):
        set_cell(c, 13, 1)

    # One-way pass-through bridge (GID 2 -> is_one_way=True, ignored by collider)
    for c in range(9, 16):
        set_cell(c, 7, 2)

    cfg = parse_map_config({
        "version": "1",
        "settings": {
            "tile_size": [tile_size, tile_size],
            "chunk_size": chunk_size,
            "encoding": "array",
        },
        "tilesets": {
            "1": {
                "gid": 1,
                "asset_id": "tile_solid",
                "physics": {
                    "layer": 1,
                    "mask": 1,
                    "is_one_way": False,
                    "shape": {
                        "kind": "box",
                        "offset": (0.0, 0.0),
                        "size": (float(tile_size), float(tile_size)),
                    },
                },
            },
            "2": {
                "gid": 2,
                "asset_id": "tile_oneway",
                "physics": {
                    "layer": 1,
                    "mask": 1,
                    "is_one_way": True,
                    "shape": {
                        "kind": "box",
                        "offset": (0.0, 0.0),
                        "size": (float(tile_size), float(tile_size)),
                    },
                },
            },
        },
        "layers": {"1": {"render_mode": "tiles", "visible": True}},
        "chunks": {
            "0,0": {
                "chunk_x": 0,
                "chunk_y": 0,
                "layers": {"1": grid},
            }
        },
    })
    tilemap = pu.TileMapNode("ParticleArena")
    tilemap.config = cfg
    tilemap.tile_size = tile_size
    tilemap.chunk_size = chunk_size
    return tilemap


class ParticleApp(pu.App):
    def on_load(self) -> None:
        self.mouse = pu.Mouse()
        self._emit_timer = 0.0
        self._time = 0.0
        self._collider_enabled = True
        self.text = pu.Text()

        # Register a 4-frame (64x16) procedural spritesheet in Assets
        sheet = pu.Image.gen_color(64, 16, (0, 0, 0, 0))
        colors = (
            (255, 240, 120, 255),
            (255, 170, 70, 255),
            (130, 220, 255, 255),
            (210, 150, 255, 255),
        )
        for idx, color in enumerate(colors):
            cell = pu.Image.gen_color(12, 12, color)
            try:
                sheet.blit(cell, (idx * 16 + 2, 2))
            finally:
                cell.unload()
        self.assets.load_from_image("sparkle_sheet", sheet, take_ownership=True)
        _register_tile_textures(self.assets)

        # Attach TileMapNode to a SceneUnit so it renders and exposes tile queries
        self.tilemap = _build_arena_tilemap()
        arena_scene = pu.SceneUnit("ParticleArenaScene")
        arena_scene.root.attach(self.tilemap)
        self.scene_manager.push(arena_scene)
        self.scene_manager.apply_pending()

        # TileMapCollider checks GID 1 (solid) and skips GID 2 (is_one_way=True)
        self.collider = pu.TileMapCollider(
            self.tilemap, layer_id="1", require_physics=True
        )
        self.particles = pu.ParticlePool(
            physics_source=self.collider,
            initial_capacity=512,
            max_alive=16384,
        )

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        self.mouse.update(dt)
        self._time += dt
        self._emit_timer += dt

        while self._emit_timer >= 0.03:
            self._emit_timer -= 0.03
            x = 400.0 + math.sin(self._time * 1.7) * 200.0
            y = 140.0 + math.cos(self._time * 2.1) * 40.0
            self.particles.emit_burst(
                count=3,
                behavior="spark",
                position=(x, y),
                speed_range=(40.0, 140.0),
                lifetime_range=(1.4, 2.2),
            )
            self.particles.emit(
                behavior="sparkle_sheet",
                position=(x, y),
                velocity=(math.cos(self._time * 4.0) * 80.0, -90.0),
                lifetime=1.8,
            )

        if self.mouse.is_pressed("left"):
            self.particles.play_effect("explosion", self.mouse.position)

        if self.mouse.is_pressed("right"):
            self.particles.emit_burst(
                count=24,
                behavior="sparkle_sheet",
                position=self.mouse.position,
                speed_range=(80.0, 240.0),
                lifetime_range=(1.0, 2.0),
            )

        if self.mouse.is_pressed("middle"):
            self._collider_enabled = not self._collider_enabled
            self.particles.set_physics_source(
                self.collider if self._collider_enabled else None
            )

        self.particles.update(dt)
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((12, 14, 24, 255))
        self.scene_manager.render(self.renderer)

        particles = self.particles
        particles.submit(layer=pu.Layer.EFFECTS)

        state = "ON" if self._collider_enabled else "OFF"
        self.text.render(
            z=0,
            layer=pu.Layer.UI,
            text=(
                f"LMB: explosion | RMB: spritesheet | MMB: TileMapCollider ({state})"
            ),
            pos=(42, 14),
            font_size=16,
            color=(235, 238, 255, 255),
        )
        fps = self.window.get_fps()
        self.text.render(
            z=0,
            layer=pu.Layer.UI,
            text=(
                f"FPS: {fps} | Alive: {particles.count}/{particles.max_alive}  "
                f"cap={particles.capacity}  rejected={particles.spawn_rejected}"
            ),
            pos=(42, 36),
            font_size=14,
            color=(160, 170, 200, 255),
        )

        self.renderer.flush_all()
        self.window.end_drawing()


def main() -> None:
    app = pu.init(
        ParticleApp(),
        pu.AppConfig(
            title="ParticlePool + TileMapCollider Example",
            window_width=800,
            window_height=520,
        ),
    )
    app.run()


if __name__ == "__main__":
    main()
