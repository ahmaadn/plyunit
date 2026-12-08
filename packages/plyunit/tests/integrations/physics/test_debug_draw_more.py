from __future__ import annotations

from types import SimpleNamespace
from typing import cast

import pytest

import plyunit as pu
from plyunit.backends.physics.pymunk.debug_draw import PhysicsDebugDraw


class FakeRenderer:
    def __init__(self):
        self.primitives = []
        self.passes = []

    def create_pass(self, name, **kwargs):
        self.passes.append((name, kwargs))

    def render_custom(self, *, draw_func, **state):
        draw_func(self)

    def draw_circle(self, **kwargs):
        self.primitives.append(("circle", kwargs))

    def draw_rectangle(self, **kwargs):
        self.primitives.append(("rect", kwargs))

    def draw_line(self, **kwargs):
        self.primitives.append(("line", kwargs))


def test_debug_draw_visibility_and_camera():
    svc = pu.Physics(
        world_bounds=(-2000.0, -2000.0, 4000.0, 4000.0),
        gravity=(0.0, 0.0),
        spatial_hash_dim=100.0,
        spatial_hash_count=1000,
        sleep_time_threshold=0.5,
        idle_speed_threshold=5.0,
        iterations=10,
        damping=1.0,
        enable_spatial_hash=False,
    )
    svc.add_static(
        pu.StaticBody(
            position=(0, 0),
            shapes=[
                pu.BoxShape(width=20, height=20, friction=0.5),
                pu.CircleShape(radius=5, friction=0.5),
                pu.SegmentShape(a=(-5, 0), b=(5, 0), radius=1.0, friction=0.5),
                pu.PolygonShape(vertices=[(-3, -3), (3, -3), (0, 3)], friction=0.5),
            ],
        )
    )
    svc.add_static(
        pu.StaticBody(
            position=(1000, 1000), shapes=[pu.CircleShape(radius=7, friction=0.5)]
        )
    )
    handle = svc.create_body(
        position=(0, 0),
        shapes=[pu.BoxShape(width=10, height=10, friction=0.5)],
        filter=pu.CollisionFilter(),
    )
    svc.step(1 / 60)

    cam_spec = SimpleNamespace(
        get_view_rect=lambda: (-100, -100, 100, 100),
        viewport=(0, 0, 200, 200),
    )
    registry = pu.UnitRegistry()
    registry.register(svc)

    class Camera2D(pu.Unit):
        def __init__(self):
            super().__init__(name="Camera2D", is_unique=True, register=False)
            self.get_view_rect = cam_spec.get_view_rect
            self.viewport = cam_spec.viewport

    camera = Camera2D()
    registry.register(camera)
    node = pu.NodeUnit(name="debug-node")
    node.global_units = registry
    dbg = node.add_component(
        PhysicsDebugDraw(
            draw_bodies=True,
            draw_statics=True,
            draw_areas=True,
            draw_contacts=True,
            draw_aabb=True,
        )
    )
    dbg.on_start()
    renderer = FakeRenderer()
    dbg.render_submit(cast(pu.Renderer, renderer), pu.RenderContext(pass_name="physics_debug"))

    assert renderer.passes[0][1]["camera"] is camera
    assert renderer.passes[0][1]["viewport_scissor"] == (0, 0, 200, 200)
    assert any(kind == "circle" for kind, _ in renderer.primitives)
    assert any(kind == "rect" for kind, _ in renderer.primitives)
    assert not any(
        kind == "circle" and payload["radius"] == 7
        for kind, payload in renderer.primitives
    )
    assert PhysicsDebugDraw._is_visible([], None) is True
    assert PhysicsDebugDraw._is_visible([], (-1, -1, 1, 1)) is False
    assert PhysicsDebugDraw._is_visible([pu.AABB(-10, -10, 10, 10)], (-5, -5, 5, 5))
    assert not PhysicsDebugDraw._is_visible([pu.AABB(10, 10, 20, 20)], (-5, -5, 5, 5))

    node.destroy_component(dbg)
    svc.destroy_body(handle)
    svc.clear_statics()


def test_debug_draw_start_requires_global_service():
    node = pu.NodeUnit(name="debug-node")
    node.global_units = pu.UnitRegistry()
    dbg = node.add_component(PhysicsDebugDraw())

    with pytest.raises(pu.NoResultFound, match="@Physics"):
        dbg.on_start()

    renderer = FakeRenderer()
    dbg.render_submit(cast(pu.Renderer, renderer), pu.RenderContext(pass_name="physics_debug"))
    assert renderer.passes == []
    assert renderer.primitives == []
    node.destroy_component(dbg)


def test_debug_draw_without_camera():
    svc = pu.Physics(
        world_bounds=(-200.0, -200.0, 200.0, 200.0),
        gravity=(0.0, 0.0),
        spatial_hash_dim=100.0,
        spatial_hash_count=1000,
        sleep_time_threshold=0.5,
        idle_speed_threshold=5.0,
        iterations=10,
        damping=1.0,
        enable_spatial_hash=False,
    )
    svc.add_static(
        pu.StaticBody(
            position=(0, 0),
            shapes=[pu.CircleShape(radius=10, friction=0.5)],
        )
    )
    svc.step(1 / 60)

    registry = pu.UnitRegistry()
    registry.register(svc)

    node = pu.NodeUnit(name="debug-node")
    node.global_units = registry
    dbg = node.add_component(PhysicsDebugDraw(draw_statics=True))
    dbg.on_start()

    renderer = FakeRenderer()
    dbg.render_submit(cast(pu.Renderer, renderer), pu.RenderContext(pass_name="physics_debug"))

    assert renderer.passes[0][1]["camera"] is None
    assert renderer.passes[0][1]["viewport_scissor"] is None
    assert any(kind == "circle" for kind, _ in renderer.primitives)

    node.destroy_component(dbg)
    svc.clear_statics()
