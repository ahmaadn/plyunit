"""Interactive showcase for ``PhysicsJoint`` (pin & distance joints).

Demonstrates:
- A ``pin`` joint pendulum swinging from a static anchor body.
- A spring-damped ``distance`` joint connecting two dynamic bob nodes.
- Live joint attach/detach lifecycle (SPACE) and scene reset (R).
- ``Line2D`` tethers synced to live joint endpoints alongside ``PhysicsDebugDraw``.

Controls:
    SPACE   Toggle distance joint (detach / recreate cleanly)
    R       Reset scene and recreate joints
    ESC     Quit
"""

from __future__ import annotations

import plyunit as pu
from examples._helpers import (
    LAYER_UI,
    LAYER_WORLD,
    default_app_config,
    default_graphics_config,
    setup_default_passes,
)
from plyunit.services.physics import (
    BodyType,
    BoxShape,
    CircleShape,
    Physics,
    PhysicsBody,
    PhysicsDebugDraw,
    PhysicsJoint,
)

WINDOW_W = 960
WINDOW_H = 540


def _make_circle_node(
    name: str,
    *,
    pos: tuple[float, float],
    radius: float,
    body_type: BodyType,
    color: tuple[int, int, int, int],
    mass: float = 1.0,
    is_sensor: bool = False,
) -> tuple[pu.NodeUnit, PhysicsBody]:
    node = pu.NodeUnit(name)
    node.layer = LAYER_WORLD
    node.transform.set_position(*pos)
    node.transform.reset_interpolation()

    body = PhysicsBody(body_type=body_type, mass=mass)
    body.add_shape(
        CircleShape(radius=radius, friction=0.4, elasticity=0.3, is_sensor=is_sensor)
    )
    body.linear_damping = 0.05
    body.angular_damping = 0.05
    node.add_component(body)
    node.add_component(
        pu.ShapeRenderer(
            pu.CircleShapeSpec(radius=radius, segments=24),
            fill_color=color,
            stroke_color=(240, 248, 255, 255),
            stroke_width=2.5,
        )
    )
    return node, body


class PhysicsJointsScene(pu.SceneUnit):
    """Scene demonstrating pin and distance joints with live detach/recreate."""

    def __init__(self) -> None:
        super().__init__("PhysicsJoints", tags={"main"}, pass_name="world")
        self.anchor_node: pu.NodeUnit | None = None
        self.bob_a: pu.NodeUnit | None = None
        self.bob_b: pu.NodeUnit | None = None
        self.pin_joint: PhysicsJoint | None = None
        self.dist_joint: PhysicsJoint | None = None
        self.tether_pin: pu.Line2D | None = None
        self.tether_dist: pu.Line2D | None = None
        self.distance_attached = True

    def on_load(self) -> None:
        anchor_node, _ = _make_circle_node(
            "Anchor",
            pos=(480.0, 120.0),
            radius=16.0,
            body_type=BodyType.KINEMATIC,
            color=(210, 220, 235, 255),
            is_sensor=True,
        )
        self.anchor_node = anchor_node
        self.root.attach(anchor_node)

        bob_a, _ = _make_circle_node(
            "BobA",
            pos=(340.0, 220.0),
            radius=24.0,
            body_type=BodyType.DYNAMIC,
            color=(80, 170, 255, 245),
            mass=2.0,
        )
        self.bob_a = bob_a
        self.pin_joint = PhysicsJoint(kind="pin", target=anchor_node)
        bob_a.add_component(self.pin_joint)
        self.root.attach(bob_a)

        bob_b, _ = _make_circle_node(
            "BobB",
            pos=(520.0, 310.0),
            radius=20.0,
            body_type=BodyType.DYNAMIC,
            color=(255, 130, 110, 245),
            mass=1.2,
        )
        self.bob_b = bob_b
        self.dist_joint = PhysicsJoint(
            kind="distance",
            target=bob_a,
            rest_length=150.0,
            stiffness=60.0,
            damping=3.0,
        )
        bob_b.add_component(self.dist_joint)
        self.root.attach(bob_b)

        # Floor box so detached bob bounces in view.
        floor = pu.NodeUnit("Floor")
        floor.layer = LAYER_WORLD
        floor.transform.set_position(480.0, 500.0)
        floor_body = PhysicsBody(body_type=BodyType.KINEMATIC, mass=0.0)
        floor_body.add_shape(
            BoxShape(width=820.0, height=28.0, friction=0.6, elasticity=0.5)
        )
        floor.add_component(floor_body)
        floor.add_component(
            pu.ShapeRenderer(
                pu.RectShapeSpec(width=820.0, height=28.0, roundness=0.2),
                fill_color=(52, 62, 78, 255),
                stroke_color=(120, 140, 165, 255),
                stroke_width=2.0,
                pivot=(410.0, 14.0),
            )
        )
        self.root.attach(floor)

        self.tether_pin = pu.Line2D(
            "TetherPin",
            width=3.0,
            color=(200, 225, 255, 220),
            cap_mode="round",
            layer=LAYER_WORLD - 1,
        )
        self.tether_dist = pu.Line2D(
            "TetherDist",
            width=3.0,
            color=(255, 195, 150, 220),
            cap_mode="round",
            layer=LAYER_WORLD - 1,
        )
        self.root.attach(self.tether_pin)
        self.root.attach(self.tether_dist)

        debug_node = pu.NodeUnit("PhysicsDebug")
        debug_node.add_component(PhysicsDebugDraw())
        self.root.attach(debug_node)
        self.distance_attached = True

    def toggle_distance_joint(self) -> None:
        if self.bob_a is None or self.bob_b is None:
            return
        if self.distance_attached and self.dist_joint is not None:
            self.dist_joint.remove()
            self.bob_b.destroy_component(self.dist_joint)
            self.dist_joint = None
            self.distance_attached = False
        else:
            self.dist_joint = PhysicsJoint(
                kind="distance",
                target=self.bob_a,
                rest_length=150.0,
                stiffness=60.0,
                damping=3.0,
            )
            self.bob_b.add_component(self.dist_joint)
            self.distance_attached = True

    def sync_tethers(self) -> None:
        if (
            self.anchor_node is not None
            and self.bob_a is not None
            and self.tether_pin is not None
        ):
            self.tether_pin.set_points((
                self.anchor_node.transform.world.position,
                self.bob_a.transform.world.position,
            ))
        if self.tether_dist is not None:
            if (
                self.distance_attached
                and self.bob_a is not None
                and self.bob_b is not None
            ):
                self.tether_dist.set_points((
                    self.bob_a.transform.world.position,
                    self.bob_b.transform.world.position,
                ))
            else:
                self.tether_dist.clear_points()


class PhysicsJointsApp(pu.App):
    """App shell mounting ``Physics`` and ``PhysicsJointsScene``."""

    def on_load(self) -> None:
        setup_default_passes(self.renderer)

        self.input = pu.Input(emit_to_bus=False)
        self.input.bind("toggle", pu.KeyBinding.KEY_SPACE)
        self.input.bind("reset", pu.KeyBinding.KEY_R)
        self.input.bind("quit", pu.KeyBinding.KEY_ESCAPE)

        self.text = pu.Text()
        self.text.set_template("ui", "default", size=15)
        self.text["ui"]

        Physics(gravity=(0.0, 680.0))

        self.scene = PhysicsJointsScene()
        self.scene_manager.push(self.scene)

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        if self.input.is_pressed("quit"):
            self.quit()
            return
        if self.input.is_pressed("toggle"):
            self.scene.toggle_distance_joint()
        if self.input.is_pressed("reset"):
            self.scene = PhysicsJointsScene()
            self.scene_manager.replace_all(self.scene)
        self.scene.sync_tethers()
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((16, 20, 30, 255))
        self.scene_manager.render(self.renderer)

        status = "ATTACHED" if self.scene.distance_attached else "DETACHED"
        attached = (
            self.scene.dist_joint.is_attached
            if self.scene.dist_joint is not None
            else False
        )
        self.text.render(
            f"PhysicsJoint Demo [{status} | is_attached={attached}]"
            "  |  SPACE: Toggle  |  R: Reset  |  ESC: Quit",
            pos=(20, 18),
            color=(220, 234, 252, 255),
            pass_name="ui",
            font_size=15,
            layer=LAYER_UI,
            screen_space=True,
        )

        self.renderer.flush_all()
        self.window.end_drawing()


def main() -> None:
    app = pu.init(
        PhysicsJointsApp(),
        default_app_config(
            title="plyunit — PhysicsJoints Example",
            window_width=WINDOW_W,
            window_height=WINDOW_H,
            target_fps=60,
            graphics=default_graphics_config(
                virtual_size=(WINDOW_W, WINDOW_H),
                scale_mode=pu.ScaleMode.LETTERBOX,
                stretch_mode=pu.StretchMode.CANVAS_ITEMS,
                vsync=True,
                msaa_4x=True,
                map_mouse=True,
            ),
        ),
        asset=None,
        animations=None,
    )
    app.run()


if __name__ == "__main__":
    main()
