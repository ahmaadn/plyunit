"""Tests for PhysicsDebugDraw component."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from plyunit.services.physics._types import (
    AABB,
    BodyType,
    BoxShape,
    CircleShape,
    PolygonShape,
    SegmentShape,
    StaticBody,
)
from plyunit.services.physics.components.debug_draw import PhysicsDebugDraw


def _make_fake_record(shapes, body_type=BodyType.DYNAMIC, sleeping=False):
    aabb = AABB(min_x=-20.0, min_y=-20.0, max_x=20.0, max_y=20.0)
    return SimpleNamespace(
        shape_defs=shapes,
        shape_bounds=(aabb,),
        body_type=body_type,
        is_sleeping=sleeping,
        interpolated=lambda alpha: (10.0, 20.0, 15.0),
    )


def test_physics_debug_draw_submits_all_shape_types_and_callbacks() -> None:
    shapes = [
        CircleShape(radius=10.0, offset=(0.0, 0.0), friction=0.5),
        BoxShape(width=20.0, height=12.0, radius=2.0, offset=(1.0, 2.0), friction=0.5),
        SegmentShape(a=(-5.0, 0.0), b=(5.0, 0.0), radius=1.0, friction=0.5),
        PolygonShape(vertices=((0.0, 0.0), (10.0, 0.0), (5.0, 10.0)), friction=0.5),
    ]
    static = StaticBody(id=1, position=(0.0, 0.0), shapes=[shapes[0]])
    aabb = AABB(min_x=-10.0, min_y=-10.0, max_x=10.0, max_y=10.0)
    body_dyn = _make_fake_record(shapes, BodyType.DYNAMIC, sleeping=False)
    body_sleep = _make_fake_record([shapes[1]], BodyType.DYNAMIC, sleeping=True)
    body_kin = _make_fake_record([shapes[0]], BodyType.KINEMATIC, sleeping=False)
    area_rec = _make_fake_record([shapes[0]])

    physics = SimpleNamespace(
        get_statics=lambda: [static],
        get_static_shape_bounds=lambda s: (aabb,),
        iter_body_states=lambda: [body_dyn, body_sleep, body_kin],
        iter_area_states=lambda: [area_rec],
        iter_contact_points=lambda: [(5.0, 6.0), (5000.0, 5000.0)],
    )
    cam = SimpleNamespace(get_view_rect=lambda: (-100.0, -100.0, 100.0, 100.0), viewport=None)
    scene = SimpleNamespace(active_camera=cam, root=None)
    unit = SimpleNamespace(
        _scene_tree=scene,
        one=lambda target, scope=None: physics,
        one_or_none=lambda target, scope=None: SimpleNamespace(alpha=0.5),
    )

    dd = PhysicsDebugDraw(draw_aabb=True, draw_contacts=True, draw_raycasts=True)
    dd.unit = unit  # type: ignore[assignment]
    dd.on_start()

    renderer = MagicMock()
    dd.render_submit(renderer)
    renderer.create_pass.assert_called_once()
    assert renderer.render_custom.call_count > 10

    # Execute every submitted draw_func against a mock canvas to cover lambdas too
    canvas = MagicMock()
    for call in renderer.render_custom.call_args_list:
        call.kwargs["draw_func"](canvas)
    assert canvas.draw_circle.called
    assert canvas.draw_rectangle.called
    assert canvas.draw_line.called

    # Caps stop submission cleanly
    dd_cap = PhysicsDebugDraw(max_debug_shapes=1, max_contact_points=0)
    dd_cap.unit = unit  # type: ignore[assignment]
    dd_cap.on_start()
    renderer.reset_mock()
    dd_cap.render_submit(renderer)
    assert renderer.render_custom.call_count >= 1

    # No physics service is a safe no-op
    dd_none = PhysicsDebugDraw()
    renderer.reset_mock()
    dd_none.render_submit(renderer)
    renderer.render_custom.assert_not_called()


def test_physics_debug_draw_draw_paused_forwards_include_paused() -> None:
    shapes = [BoxShape(width=16.0, height=16.0, friction=0.0)]
    body_rec = _make_fake_record(shapes, BodyType.KINEMATIC, sleeping=False)
    area_rec = _make_fake_record(shapes)
    calls: list[tuple[str, bool]] = []

    def _bodies(*, include_paused: bool = False):
        calls.append(("bodies", include_paused))
        return [body_rec] if include_paused else []

    def _areas(*, include_paused: bool = False):
        calls.append(("areas", include_paused))
        return [area_rec] if include_paused else []

    physics = SimpleNamespace(
        get_statics=lambda: [],
        get_static_shape_bounds=lambda s: (),
        iter_body_states=_bodies,
        iter_area_states=_areas,
        iter_contact_points=lambda: (),
    )
    cam = SimpleNamespace(
        get_view_rect=lambda: (-100.0, -100.0, 100.0, 100.0),
        viewport=None,
    )
    scene = SimpleNamespace(active_camera=cam, root=None)
    unit = SimpleNamespace(
        _scene_tree=scene,
        one=lambda target, scope=None: physics,
        one_or_none=lambda target, scope=None: SimpleNamespace(alpha=1.0),
    )

    renderer = MagicMock()
    dd_default = PhysicsDebugDraw()
    dd_default.unit = unit  # type: ignore[assignment]
    dd_default.on_start()
    dd_default.render_submit(renderer)
    assert calls == [("bodies", False), ("areas", False)]
    renderer.render_custom.assert_not_called()

    calls.clear()
    dd_paused = PhysicsDebugDraw(draw_paused=True)
    dd_paused.unit = unit  # type: ignore[assignment]
    dd_paused.on_start()
    dd_paused.render_submit(renderer)
    assert calls == [("bodies", True), ("areas", True)]
    assert renderer.render_custom.call_count >= 2
