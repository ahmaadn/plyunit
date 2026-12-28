import plyunit as pu
from examples._helpers import LAYER_WORLD, default_app_config, setup_default_passes


class VelocityComponent(pu.Component):
    def __init__(self, x: float = 0.0, y: float = 0.0) -> None:
        super().__init__()
        self.x = x
        self.y = y


class PlayerControllerComponent(pu.Component):
    def update(self, dt: float) -> None:
        unit = self.unit
        if not isinstance(unit, PlayerUnit):
            return
        dir_x = unit.one("@Input").get_axis("move_left", "move_right")
        dir_y = unit.one("@Input").get_axis("move_up", "move_down")

        velocity = unit[VelocityComponent]
        velocity.x = dir_x * unit.speed
        velocity.y = dir_y * unit.speed


class PlayerUnit(pu.NodeUnit):
    def __init__(self) -> None:
        super().__init__(name="Player", tags={"player"})

        self.speed = 200.0
        self.add_component(VelocityComponent())
        self.add_component(PlayerControllerComponent())

    def update(self, dt: float) -> None:
        vx, vy = (
            self[VelocityComponent].x,
            self[VelocityComponent].y,
        )
        cur_x, cur_y = self.transform.local.position

        new_x = cur_x + vx * dt
        new_y = cur_y + vy * dt

        self.transform.set_position(new_x, new_y)

    def on_ready(self) -> None:
        """Cache the handle owned by the application's asset service."""
        self._texture = self.one("@Assets").get_asset("input_player")

    def render_submit(self, renderer: pu.Renderer, context=None) -> None:

        # Interpolate the world transform for smooth rendering.
        world_transform = self.world_transform_lerp()

        x, y = world_transform.position
        renderer.render_sprite(
            pass_name="world",
            z=0,
            layer=LAYER_WORLD,
            texture=self._texture,
            pos=(x, y),
        )


class MainScene(pu.SceneUnit):
    def __init__(self) -> None:
        super().__init__("Main", tags={"main"}, pass_name="world")

    def on_load(self) -> None:
        player = PlayerUnit()
        self.root.attach(player)
        player.transform.set_position(200, 200)


class MyApp(pu.App):
    def on_load(self) -> None:
        setup_default_passes(self.renderer)
        if not hasattr(self, "input"):
            self.input = pu.Input()

        self.input.bind("move_up", pu.KeyBinding.KEY_W, pu.KeyBinding.KEY_UP)
        self.input.bind("move_down", pu.KeyBinding.KEY_S, pu.KeyBinding.KEY_DOWN)
        self.input.bind("move_left", pu.KeyBinding.KEY_A, pu.KeyBinding.KEY_LEFT)
        self.input.bind("move_right", pu.KeyBinding.KEY_D, pu.KeyBinding.KEY_RIGHT)

        self.assets.store_texture(
            "input_player",
            self.canvas.create_texture(
                30,
                30,
                lambda c: c.draw_rectangle(rect=(0, 0, 30, 30), color=(0, 255, 0, 255)),
            ),
        )
        self.scene_manager.push(MainScene())

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((245, 245, 245, 255))
        self.scene_manager.render(self.renderer)
        self.renderer.flush_all()
        self.window.end_drawing()


def main():
    app = pu.init(
        MyApp(),
        default_app_config(
            title="Input Service Example",
            window_height=400,
            window_width=300,
        ),
    )
    app.run()


if __name__ == "__main__":
    main()
