"""Demonstrate Y-sorting in a top-down scene.

Objects nearer the bottom of the screen appear in front of objects above them.
Static trees and moving characters share the Y-sorted ``ENTITIES`` layer.
Use WASD to move the player.
"""

import math

import raylib as rl
from raylib import defines as rl_defs

import plyunit as pu
from examples._helpers import (
    LAYER_BACKGROUND,
    LAYER_UI,
    LAYER_WORLD,
    default_app_config,
    setup_default_passes,
)
from plyunit import Canvas2D, RenderTexture


class Tree(pu.NodeUnit):
    """Draw a static tree, sorted by the Y coordinate at its base."""

    def __init__(
        self, color: tuple[int, int, int, int], trunk_height: float = 60.0
    ) -> None:
        super().__init__(name="Tree")
        self.color = color
        self.trunk_height = trunk_height
        self.y_sort_enabled = True
        self.layer = LAYER_WORLD

    def draw(self, canvas: Canvas2D) -> None:
        wt = self.world_transform_lerp()
        x, y = wt.position

        # Shadow
        canvas.draw_ellipse(
            center=(x, y + 5),
            radius_h=20.0,
            radius_v=8.0,
            color=(0, 0, 0, 60),
        )

        # Trunk
        trunk_color = (
            max(0, self.color[0] - 100),
            max(0, self.color[1] - 60),
            max(0, self.color[2] - 80),
            255,
        )
        canvas.draw_rectangle(
            rect=(x - 6, y - self.trunk_height, 12, self.trunk_height),
            color=trunk_color,
        )

        # Foliage
        leaf_y = y - self.trunk_height
        canvas.draw_circle(center=(x, leaf_y - 10), radius=22.0, color=self.color)
        canvas.draw_circle(
            center=(x - 12, leaf_y + 5),
            radius=16.0,
            color=(
                max(0, self.color[0] - 30),
                max(0, self.color[1] - 20),
                max(0, self.color[2] - 30),
                255,
            ),
        )
        canvas.draw_circle(
            center=(x + 14, leaf_y + 3),
            radius=18.0,
            color=(
                min(255, self.color[0] + 20),
                min(255, self.color[1] + 10),
                min(255, self.color[2] + 20),
                255,
            ),
        )


class Character(pu.NodeUnit):
    """Move a filtered, cached character image, Y-sorted at its feet."""

    SPRITE_SIZE = (40, 68)
    SPRITE_ORIGIN = (20, 58)

    def __init__(
        self,
        name: str,
        body_color: tuple[int, int, int, int],
        is_player: bool = False,
    ) -> None:
        super().__init__(name=name)
        self.body_color = body_color
        self.is_player = is_player
        self.y_sort_enabled = True
        self.layer = LAYER_WORLD
        self.time = 0.0
        self.speed = 150.0
        self.blend_mode = pu.BlendMode.ALPHA_PREMULTIPLY
        self._sprite: RenderTexture | None = None
        self._canvas: Canvas2D | None = None

    def on_enter_tree(self) -> None:
        if self._sprite is not None:
            return
        canvas: Canvas2D = self.one("@Renderer").canvas
        target = canvas.load_render_texture(*self.SPRITE_SIZE)
        try:
            canvas.begin_texture_mode(target)
            try:
                canvas.clear_background((0, 0, 0, 0))
                rl.rlSetBlendFactorsSeparate(
                    rl_defs.RL_SRC_ALPHA,
                    rl_defs.RL_ONE_MINUS_SRC_ALPHA,
                    rl_defs.RL_ONE,
                    rl_defs.RL_ONE_MINUS_SRC_ALPHA,
                    rl_defs.RL_FUNC_ADD,
                    rl_defs.RL_FUNC_ADD,
                )
                canvas.begin_blend_mode(pu.BlendMode.CUSTOM_SEPARATE)
                try:
                    self._draw_sprite(canvas, *self.SPRITE_ORIGIN)
                finally:
                    canvas.end_blend_mode()
            finally:
                canvas.end_texture_mode()
            canvas.set_texture_filter(target, rl.TEXTURE_FILTER_BILINEAR)
        except BaseException:
            canvas.unload_render_texture(target)
            raise
        self._canvas = canvas
        self._sprite = target

    def on_exit_tree(self) -> None:
        if self._canvas is not None and self._sprite is not None:
            self._canvas.unload_render_texture(self._sprite)
            self._sprite = None
            self._canvas = None
        super().on_exit_tree()

    def update(self, dt: float) -> None:
        self.time += dt

        if self.is_player:
            kb = self.one("@Input", scope="global")
            dx = kb.get_axis("move_left", "move_right")
            dy = kb.get_axis("move_up", "move_down")
            if dx != 0 or dy != 0:
                length = math.sqrt(dx * dx + dy * dy)
                dx /= length
                dy /= length
                cx, cy = self.transform.local.position
                self.transform.set_position(
                    cx + dx * self.speed * dt,
                    cy + dy * self.speed * dt,
                )
        else:
            # Idle movement for NPCs
            cx, cy = self.transform.local.position
            base_y = getattr(self, "_base_y", cy)
            if not hasattr(self, "_base_y"):
                self._base_y = cy
            # pyrefly: ignore [unsupported-operation]
            new_y = base_y + math.sin(self.time * 0.8) * 30.0
            self.transform.set_position(cx, new_y)

    def draw(self, canvas: Canvas2D) -> None:
        if self._sprite is None:
            return
        x, y = self.world_transform_lerp().position
        width, height = self.SPRITE_SIZE
        ox, oy = self.SPRITE_ORIGIN
        canvas.draw_texture(
            texture=self._sprite.texture,
            source=(0, 0, width, -height),
            dest=(x - ox, y - oy, width, height),
        )

    def _draw_sprite(self, canvas: Canvas2D, x: float, y: float) -> None:
        canvas.draw_ellipse(
            center=(x, y + 2),
            radius_h=14.0,
            radius_v=5.0,
            color=(0, 0, 0, 60),
        )
        canvas.draw_rectangle(
            rect=(x - 10, y - 30, 20, 30),
            color=self.body_color,
            roundness=0.3,
            segments=6,
        )
        head_color = (
            min(255, self.body_color[0] + 40),
            min(255, self.body_color[1] + 40),
            min(255, self.body_color[2] + 40),
            255,
        )
        canvas.draw_circle(center=(x, y - 38), radius=10.0, color=head_color)
        if self.is_player:
            canvas.draw_text(
                text="YOU",
                pos=(x - 12, y - 55),
                font_size=12,
                color=(255, 255, 100, 255),
            )


class Ground(pu.NodeUnit):
    """Draw a ground grid for visual reference."""

    def __init__(self) -> None:
        super().__init__(name="Ground")
        self.layer = LAYER_BACKGROUND

    def draw(self, canvas: Canvas2D) -> None:
        # Grid
        for gx in range(0, 640, 40):
            canvas.draw_line(
                start=(gx, 0),
                end=(gx, 500),
                color=(40, 50, 40, 80),
                thickness=1.0,
            )
        for gy in range(0, 500, 40):
            canvas.draw_line(
                start=(0, gy),
                end=(640, gy),
                color=(40, 50, 40, 80),
                thickness=1.0,
            )


class YSortInfo(pu.NodeUnit):
    """Display the current Y-sort order in a screen-space overlay."""

    def __init__(self, player: Character, entities: list[pu.NodeUnit]) -> None:
        super().__init__(name="YSortInfo")
        self.player_ref = player
        self.entity_refs = entities
        self.layer = LAYER_UI
        self.pass_name = "ui"
        self.screen_space = True

    def draw(self, canvas: Canvas2D) -> None:
        canvas.draw_text(
            text="WASD: move player | Entities Y-sorted automatically",
            pos=(10, 10),
            font_size=14,
            color=(180, 180, 180, 255),
        )

        # Display the Y-sort order.
        sorted_entities = sorted(
            self.entity_refs,
            key=lambda e: e.world_transform_lerp().position[1],
        )

        y_offset = 30
        canvas.draw_text(
            text="Y-Sort Order:",
            pos=(10, y_offset),
            font_size=13,
            color=(150, 150, 150, 255),
        )
        y_offset += 18
        for i, entity in enumerate(sorted_entities):
            ey = entity.world_transform_lerp().position[1]
            name = entity.name
            color = (
                (255, 255, 100, 255)
                if entity is self.player_ref
                else (150, 150, 150, 255)
            )
            canvas.draw_text(
                text=f"  {i + 1}. {name} (y={ey:.0f})",
                pos=(10, y_offset),
                font_size=12,
                color=color,
            )
            y_offset += 15


class MainScene(pu.SceneUnit):
    def __init__(self) -> None:
        super().__init__("Main", tags={"main"}, pass_name="world")

    def on_load(self) -> None:
        # Enable Y-sorting for the entities layer.
        pu.Renderer.enable_y_sort_layer(LAYER_WORLD)

        # Ground
        ground = Ground()
        self.root.attach(ground)

        entities: list[pu.NodeUnit] = []

        # Trees
        tree_data = [
            ((60, 200, 60, 255), (150, 200)),
            ((40, 180, 40, 255), (350, 150)),
            ((80, 220, 80, 255), (500, 300)),
            ((50, 190, 50, 255), (250, 350)),
            ((70, 210, 70, 255), (450, 180)),
        ]
        for i, (color, pos) in enumerate(tree_data):
            tree = Tree(color, trunk_height=50.0 + i * 5)
            self.root.attach(tree)
            tree.transform.set_position(*pos)
            entities.append(tree)

        # Player
        player = Character("Player", (80, 120, 220, 255), is_player=True)
        self.root.attach(player)
        player.transform.set_position(300, 250)
        entities.append(player)

        # NPCs
        npc1 = Character("NPC_Red", (220, 80, 80, 255))
        self.root.attach(npc1)
        npc1.transform.set_position(200, 280)
        entities.append(npc1)

        npc2 = Character("NPC_Blue", (80, 80, 220, 255))
        self.root.attach(npc2)
        npc2.transform.set_position(400, 220)
        entities.append(npc2)

        # UI info
        info = YSortInfo(player, entities)
        self.root.attach(info)


class YSortApp(pu.App):
    def on_load(self) -> None:
        setup_default_passes(self.renderer)
        self.input = pu.Input()
        self.input.bind("move_up", pu.KeyBinding.KEY_W)
        self.input.bind("move_down", pu.KeyBinding.KEY_S)
        self.input.bind("move_left", pu.KeyBinding.KEY_A)
        self.input.bind("move_right", pu.KeyBinding.KEY_D)
        self.scene_manager.push(MainScene())

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((25, 30, 25, 255))
        self.scene_manager.render(self.renderer)
        self.renderer.flush_all()
        self.window.end_drawing()


def main():
    rl.SetConfigFlags(rl.FLAG_VSYNC_HINT | rl.FLAG_MSAA_4X_HINT)
    app = pu.init(
        YSortApp(),
        default_app_config(
            title="Y-Sort Top-Down Example",
            window_width=640,
            window_height=500,
            target_fps=0,
        ),
    )
    app.run()


if __name__ == "__main__":
    main()
