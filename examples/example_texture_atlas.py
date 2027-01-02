"""Demonstrate an optional in-memory texture atlas with animated sprites.

Load resources once, then pack their pixels through ``Assets.build_texture_atlas``.
Logical asset IDs remain unchanged; resolve their handles again after packing.
No image files are written, and sprites sharing an atlas can share native runs.
"""

import random
from pathlib import Path

import plyunit as pu
from examples._helpers import (
    LAYER_UI,
    default_app_config,
    setup_default_passes,
)
from examples.test_assets.run_assets import load_tiles

SPRITE_COUNT = 100
TILE_KEYS = [
    "showcase_tiles#well",
    "showcase_tiles#dirt_path_rect_1",
    "showcase_tiles#dirt_path_rect_3",
    "showcase_tiles#dirt_path_rect_5",
    "showcase_tiles#dirt_path_rect_7",
    "showcase_tiles#dirt_path_rect_2",
    "showcase_tiles#dirt_path_rect_4",
    "showcase_tiles#dirt_path_rect_6",
]
PLAYER_KEYS = [f"player/run_{i}" for i in range(4)]
ALL_KEYS = TILE_KEYS + PLAYER_KEYS


class Bouncer(pu.NodeUnit):
    """Satu sprite memantul; texture diselesaikan lazy lewat asset_id."""

    def __init__(self, asset_id: str) -> None:
        super().__init__(name=f"bouncer-{asset_id}")
        self.velocity = (
            random.uniform(-60.0, 60.0),
            random.uniform(-60.0, 60.0),
        )
        self.add_component(pu.SpriteRenderer(asset_id=asset_id))

    def update(self, dt: float) -> None:
        x, y = self.transform.local.position
        vx, vy = self.velocity
        x += vx * dt
        y += vy * dt
        if not 0.0 <= x <= 640.0 - 16.0:
            vx = -vx
            x += vx * dt
        if not 0.0 <= y <= 360.0 - 16.0:
            vy = -vy
            y += vy * dt
        self.velocity = (vx, vy)
        self.transform.set_position(x, y)


class MainScene(pu.SceneUnit):
    def __init__(self) -> None:
        super().__init__(pass_name="world")

    def on_load(self) -> None:
        for i in range(SPRITE_COUNT):
            bouncer = Bouncer(ALL_KEYS[i % len(ALL_KEYS)])
            bouncer.transform.set_position(
                random.uniform(0.0, 624.0),
                random.uniform(0.0, 344.0),
            )
            self.root.attach(bouncer)


class AtlasApp(pu.App):
    # Virtual view 640x360 dipusatkan di tengah field pantul (320, 180),
    # sehingga seluruh area permainan tepat mengisi layar.
    FIELD_SIZE = (640, 360)

    def on_load(self) -> None:
        setup_default_passes(self.renderer)
        self.camera = pu.Camera2D(
            name="MainCamera",
            size=self.FIELD_SIZE,
            current=True,
        )
        self.camera.transform.set_position(
            self.FIELD_SIZE[0] / 2.0, self.FIELD_SIZE[1] / 2.0
        )

        assets = self.one("@Assets")
        load_tiles(assets)
        assets.load_folder(
            "vfs://player/run",
            allow_extensions=[".png", ".jpg", ".jpeg", ".bmp", ".tga"],
        )

        # --- Opsional: gabungkan semua aset di atas menjadi satu atlas ---
        # Hapus/komentari baris ini untuk membandingkan jumlah draw call;
        # game tetap berjalan identik tanpa atlas.
        page_ids = assets.build_texture_atlas(
            atlas_id="atlas", max_size=2048, padding=2
        )
        print(f"atlas pages: {page_ids}")

        self.animations.load("vfs://player/animations.json")

        self.one("@SceneManager").push(MainScene())
        self.text = pu.Text()
        self.text.set_template("ui", "default", size=14)
        self.text["ui"]
        self.renderer.profile_enabled = True
        self._hud_text = ""
        self._hud_frame = -1

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        self.camera.update(self.window.unscaled_dt)
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((245, 245, 245, 255))
        self.scene_manager.render(self.renderer)

        # HUD dibangun ulang tiap 15 frame (4x/detik) — angka FPS yang
        # berubah tiap frame akan memicu glyph shape cache-miss setiap
        # kali teksnya di-render ulang.
        stats = self.renderer.last_frame_profile
        if self._hud_frame != self.window.frame_count // 15:
            self._hud_frame = self.window.frame_count // 15
            self._hud_text = (
                f"FPS: {self.window.average_fps:.0f} | sprites: "
                f"{stats.get('sprite_count', 0):.0f} | texture runs: "
                f"{stats.get('texture_run_count', 0):.0f} | draw calls: "
                f"{stats.get('draw_call_count', 0):.0f} | atlas: aktif"
            )
        vx, vy = self.camera.viewport[:2]
        self.text.render(
            self._hud_text,
            pos=(vx + 8, vy + 8),
            color=(20, 20, 20, 255),
            pass_name="ui",
            z=0,
            layer=LAYER_UI,
            screen_space=True,
        )
        self.renderer.flush_all(camera=self.camera)
        self.window.end_drawing()


def main():
    data_dir = Path(__file__).parent / "test_assets" / "data"
    app = pu.init(
        AtlasApp(),
        default_app_config(
            title="Texture Atlas Example",
            assets_path=data_dir,
            window_width=1280,
            window_height=720,
            target_fps=60,
        ),
    )
    app.run()


if __name__ == "__main__":
    main()
