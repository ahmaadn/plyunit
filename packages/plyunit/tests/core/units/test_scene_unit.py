from __future__ import annotations

import importlib
import math
from types import SimpleNamespace
from typing import cast

import pytest

import plyunit as pu

unit_module = importlib.import_module("plyunit.core.units.unit")


class ProbeComponent(pu.Component):
    updates = True
    renders = True

    def __init__(self) -> None:
        super().__init__()
        self.start_count = 0
        self.update_count = 0
        self.render_submit_count = 0
        self.destroy_count = 0

    def on_start(self) -> None:
        self.start_count += 1

    def update(self, dt: float) -> None:
        _ = dt
        self.update_count += 1

    def render_submit(self, renderer: object, context: object | None = None) -> None:
        _ = renderer
        _ = context
        self.render_submit_count += 1

    def on_destroy(self) -> None:
        self.destroy_count += 1


class ProbeNode(pu.NodeUnit):
    def __init__(self, name: str) -> None:
        super().__init__(name=name)
        self.enter_calls = 0
        self.exit_calls = 0
        self.update_calls = 0
        self.render_submit_calls = 0
        self.traversing_flags: list[bool] = []

    def on_enter_tree(self) -> None:
        self.enter_calls += 1

    def on_exit_tree(self) -> None:
        self.exit_calls += 1

    def update(self, dt: float) -> None:
        _ = dt
        self.update_calls += 1
        if self._scene_tree is not None:
            self.traversing_flags.append(self._scene_tree.is_traversing)

    def render_submit(self, renderer: object, context: object | None = None) -> None:
        _ = renderer
        _ = context
        self.render_submit_calls += 1
        if self._scene_tree is not None:
            self.traversing_flags.append(self._scene_tree.is_traversing)


class RecordingRenderer:
    """Minimal renderer double that records node contexts and custom submits."""

    def __init__(self) -> None:
        self.contexts: list[SimpleNamespace] = []
        self.custom_items: list[dict[str, object]] = []

    def context_for_node(self, **kwargs):
        context = SimpleNamespace(
            pass_name=kwargs["pass_name"],
            layer=kwargs["layer"],
            z=kwargs["z"],
            state_id=0,
            y_sort=kwargs["y_sort"],
            y_sort_origin=kwargs["y_sort_origin"],
            screen_space=kwargs.get("screen_space", False),
            world_transform=kwargs.get("world_transform"),
            render_transform=kwargs.get("render_transform"),
        )
        self.contexts.append(context)
        return context

    def render_custom(self, **kwargs):
        self.custom_items.append(kwargs)


class LifecycleScene(pu.SceneUnit):
    def __init__(self, name: str) -> None:
        super().__init__(name=name)
        self.load_calls = 0
        self.unload_calls = 0

    def on_load(self) -> None:
        self.load_calls += 1

    def on_unload(self) -> None:
        self.unload_calls += 1


class _StubWindow(pu.Unit):
    alpha = 1.0


@pytest.fixture()
def isolated_registry(monkeypatch: pytest.MonkeyPatch) -> pu.UnitRegistry:
    registry = pu.UnitRegistry()
    monkeypatch.setattr(unit_module, "units", registry)
    monkeypatch.setattr(pu, "units", registry, raising=False)
    window = _StubWindow(name="Window", is_unique=True)
    registry.register(window)
    return registry


def test_nodeunit_child_management_traversal_and_scene_callbacks() -> None:
    class StubScene:
        def __init__(self) -> None:
            self.is_traversing = True
            # Immediate detach path for this double (not a real SceneUnit).
            self._defer_tree_ops = False
            self.attached: list[pu.NodeUnit] = []
            self.detached: list[pu.NodeUnit] = []

        def _attach_subtree(self, unit: pu.NodeUnit) -> None:
            self.attached.append(unit)

        def _detach_subtree(self, unit: pu.NodeUnit) -> None:
            self.detached.append(unit)

    parent = pu.NodeUnit(name="Parent")
    child = pu.NodeUnit(name="Child")
    grandchild = pu.NodeUnit(name="Grand")

    with pytest.raises(TypeError, match="Child must be an instance of NodeUnit"):
        parent.attach(object())  # type: ignore[arg-type]

    parent.attach(child)
    child.attach(grandchild)
    assert [unit.name for unit in parent.traverse_preorder()] == [
        "Parent",
        "Child",
        "Grand",
    ]

    parent.attach(child)
    assert parent.children == [child]

    other = pu.NodeUnit(name="Other")
    other.attach(child)
    assert child.parent is other
    assert child not in parent.children

    parent.detach(child)
    assert child.parent is other

    stub_scene = StubScene()
    other._scene_tree = stub_scene  # type: ignore[assignment]

    in_scene = pu.NodeUnit(name="InScene")
    other.attach(in_scene)
    other.detach(in_scene)

    assert stub_scene.attached == [in_scene]
    assert stub_scene.detached == [in_scene]
    assert in_scene.parent is None
    assert parent.is_root() is True


def test_nodeunit_interpolated_transform_flags_and_noop_methods() -> None:
    node = pu.NodeUnit(name="Actor")

    node.set_active(False)
    node.set_visible(False)
    assert node.active is False
    assert node.visible is False

    node.transform.set_position(10.0, 20.0)
    node.transform.recalc_world(parent_world=None)

    half = node.world_transform_lerp(0.5)
    assert math.isclose(half.position[0], 5.0)
    assert math.isclose(half.position[1], 10.0)

    quarter = node.world_transform_lerp(0.25)
    assert math.isclose(quarter.position[0], 2.5)
    assert math.isclose(quarter.position[1], 5.0)

    full = node.world_transform_lerp(1)
    assert math.isclose(full.position[0], 10.0)
    assert math.isclose(full.position[1], 20.0)

    node.on_enter_tree()
    node.on_exit_tree()
    node.update(0.016)
    # node.render_submit({"frame": 1})


def test_default_node_render_submit_skips_custom_item() -> None:
    node = pu.NodeUnit(name="Plain")
    calls: list[dict[str, object]] = []

    class Renderer:
        def render_custom(self, **kwargs):
            calls.append(kwargs)

    node.render_submit(Renderer())

    assert calls == []


def test_draw_override_and_custom_draw_opt_in_submit_custom_item() -> None:
    class DrawNode(pu.NodeUnit):
        def draw(self, canvas: object) -> None:
            _ = canvas

    calls: list[dict[str, object]] = []

    class Renderer:
        def context_for_node(self, **kwargs):
            _ = kwargs
            return SimpleNamespace(
                pass_name="world",
                layer=0,
                z=0.0,
                state_id=0,
                y_sort=False,
                y_sort_origin=0.0,
                screen_space=False,
            )

        def render_custom(self, **kwargs):
            calls.append(kwargs)

    DrawNode(name="Override").render_submit(Renderer())

    opt_in = pu.NodeUnit(name="OptIn")
    opt_in.enable_custom_draw()
    opt_in.render_submit(Renderer())

    assert len(calls) == 2
    # pyrefly: ignore [missing-attribute]
    assert calls[0]["draw_func"].__self__.name == "Override"
    # pyrefly: ignore [missing-attribute]
    assert calls[1]["draw_func"].__self__ is opt_in


def test_scene_dispatch_passes_render_context() -> None:
    class ContextNode(pu.NodeUnit):
        def __init__(self) -> None:
            super().__init__(name="ContextNode")
            self.calls = 0
            self.context = None

        def render_submit(self, renderer: object, context=None) -> None:
            _ = renderer
            self.calls += 1
            self.context = context

    scene = pu.SceneUnit(name="ContextScene")
    scene._attach_subtree(scene.root)
    node = ContextNode()
    scene.root.attach(node)

    class Renderer:
        def context_for_node(self, **kwargs):
            _ = kwargs
            return SimpleNamespace(
                pass_name="world",
                layer=0,
                z=0.0,
                state_id=0,
                y_sort=False,
                y_sort_origin=0.0,
                screen_space=False,
                render_transform=None,
            )

    scene.dispatch_render(Renderer())

    assert node.calls == 1
    assert node.context is node._render_context
    assert node.context.pass_name == "world"


def test_no_camera_render_submit_does_not_query_bounds() -> None:
    scene = pu.SceneUnit(name="Culling")
    scene._attach_subtree(scene.root)
    child = pu.NodeUnit(name="Child")
    scene.root.attach(child)
    calls = 0

    def get_render_bounds():
        nonlocal calls
        calls += 1
        return (0.0, 0.0, 1.0, 1.0)

    child.get_render_bounds = get_render_bounds  # type: ignore[method-assign]

    class Renderer:
        def context_for_node(self, **kwargs):
            _ = kwargs
            return SimpleNamespace(
                pass_name="world",
                layer=0,
                z=0.0,
                state_id=0,
                y_sort=False,
                y_sort_origin=0.0,
                screen_space=False,
                render_transform=None,
            )

    scene.dispatch_render(Renderer())

    assert calls == 0


def test_scene_traversal_sync_and_lifecycle_hooks(
    isolated_registry: pu.UnitRegistry,
) -> None:
    scene = LifecycleScene(name="Gameplay")
    scene._attach_subtree(scene.root)

    class Renderer:
        def context_for_node(self, **kwargs):
            _ = kwargs
            return SimpleNamespace(
                pass_name="world",
                layer=0,
                z=0.0,
                state_id=0,
                y_sort=False,
                y_sort_origin=0.0,
                screen_space=False,
            )

        def render_custom(self, **kwargs):
            _ = kwargs

    active = ProbeNode(name="Active")
    inactive = ProbeNode(name="Inactive")
    hidden = ProbeNode(name="Hidden")

    active_component = active.add_component(ProbeComponent())
    inactive_component = inactive.add_component(ProbeComponent())
    hidden_component = hidden.add_component(ProbeComponent())

    inactive.set_active(False)
    hidden.set_visible(False)

    scene.root.attach(active)
    scene.root.attach(inactive)
    scene.root.attach(hidden)

    assert scene.scene_units is not None
    assert scene.scene_units.one("Active") is active
    assert scene.scene_units.one("Inactive") is inactive
    assert scene.scene_units.one("Hidden") is hidden

    assert isolated_registry.one_or_none("Active") is None
    assert isolated_registry.one_or_none("Inactive") is None
    assert isolated_registry.one_or_none("Hidden") is None

    scene.sync_hierarchy_and_world_transforms()
    assert active.active_tree is True
    assert inactive.active_tree is False
    assert hidden.visible_tree is False

    scene.sync_hierarchy_and_world_transforms()
    assert active.transform.previous_world is not active.transform.world

    scene._dispatch_update(0.1)
    scene.dispatch_render(Renderer())

    assert active.update_calls == 1
    assert inactive.update_calls == 0
    assert hidden.update_calls == 1

    assert active.render_submit_calls == 1
    assert inactive.render_submit_calls == 1
    assert hidden.render_submit_calls == 0

    assert active_component.start_count == 1
    assert active_component.update_count == 1
    assert active_component.render_submit_count == 1

    assert inactive_component.start_count == 0
    assert inactive_component.update_count == 0
    assert inactive_component.render_submit_count == 1

    assert hidden_component.start_count == 1
    assert hidden_component.update_count == 1
    assert hidden_component.render_submit_count == 0

    assert active.traversing_flags
    assert set(active.traversing_flags) == {True}
    assert scene.is_traversing is False

    scene.load()
    scene.load()
    assert scene.load_calls == 1
    assert scene.is_loaded is True

    old_root = scene.root
    scene.unload()

    assert scene.unload_calls == 1
    assert scene.is_loaded is False
    assert scene.units is None
    assert scene.root is not old_root

    scene.unload()
    assert scene.unload_calls == 1


def test_scene_attach_detach_destroy_and_registry_setter(
    isolated_registry: pu.UnitRegistry,
) -> None:
    scene = pu.SceneUnit(name="Runtime")
    scene._attach_subtree(scene.root)

    parent = ProbeNode(name="Parent")
    child = ProbeNode(name="Child")
    parent.attach(child)

    scene.root.attach(parent)
    assert parent.enter_calls == 1
    assert child.enter_calls == 1
    assert scene.scene_units is not None
    assert scene.scene_units.one("Parent") is parent
    assert isolated_registry.one_or_none("Parent") is None

    scene.set_registry(scene.units)
    old_registry = scene.units
    new_registry = pu.UnitRegistry()
    scene.set_registry(new_registry)

    assert old_registry is not None
    assert old_registry.one_or_none("Parent") is None
    assert new_registry.one("Parent") is parent

    scene._detach_subtree(parent)
    assert parent._scene_tree is None
    assert child._scene_tree is None
    assert parent.exit_calls == 1
    assert child.exit_calls == 1

    scene._attach_subtree(parent)
    assert parent.enter_calls == 2
    assert child.enter_calls == 2

    parent_component = parent.add_component(ProbeComponent())
    child_component = child.add_component(ProbeComponent())
    parent.destroy()

    assert parent_component.destroy_count == 1
    assert child_component.destroy_count == 1
    assert parent.parent is None
    assert child.parent is None
    assert parent not in scene.root.children
    assert new_registry.one_or_none("Parent") is None


def test_scene_rejects_singleton_scoped_attach_and_base_hooks() -> None:
    scene = pu.SceneUnit(name="BaseScene")

    scene.on_load()
    scene.on_unload()

    singleton_scoped = pu.NodeUnit(name="SingletonLike")
    singleton_scoped.singleton_kind = "service"  # type: ignore[assignment]

    with pytest.raises(ValueError, match="NodeUnit cannot be singleton in SceneTree"):
        scene._attach_subtree(singleton_scoped)


def test_moving_node_is_submitted_at_interpolated_transform(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Y-sort origin and context transform follow the drawn (lerped) position."""

    class DrawNode(pu.NodeUnit):
        def draw(self, canvas: object) -> None:
            _ = canvas

    class FakeWindow:
        alpha = 0.5

    scene = pu.SceneUnit(name="Interp")
    scene._attach_subtree(scene.root)
    node = DrawNode(name="Mover")
    node.y_sort_enabled = True
    scene.root.attach(node)

    node.transform.set_position(100.0, 100.0)
    scene.sync_hierarchy_and_world_transforms()
    node.transform.set_position(100.0, 200.0)
    scene.sync_hierarchy_and_world_transforms()

    window = FakeWindow()
    monkeypatch.setattr(
        node,
        "one",
        lambda ref, scope="mixed": window if ref == "@Window" else None,
    )

    renderer = RecordingRenderer()
    scene.dispatch_render(cast(pu.Renderer, renderer))

    context = node._render_context
    assert context is not None
    assert context.world_transform is not None
    assert context.render_transform is not None
    assert context.world_transform.position == (100.0, 200.0)
    assert context.render_transform.position == (100.0, 150.0)
    assert context.y_sort_origin == 150.0
    assert renderer.custom_items[-1]["y_sort_origin"] == 150.0


def test_scene_traversal_uses_interpolated_transform_and_alpha(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Scene render traversal must not fall back to the raw world transform."""

    class DrawNode(pu.NodeUnit):
        def draw(self, canvas: object) -> None:
            _ = canvas

    class FakeWindow:
        alpha = 0.25

    scene = pu.SceneUnit(name="InterpTraversal")
    scene._attach_subtree(scene.root)
    node = DrawNode(name="Mover")
    node.y_sort_enabled = True
    scene.root.attach(node)

    node.transform.set_position(10.0, 10.0)
    scene.sync_hierarchy_and_world_transforms()
    node.transform.set_position(10.0, 30.0)
    scene.sync_hierarchy_and_world_transforms()

    window = FakeWindow()
    monkeypatch.setattr(
        node,
        "one",
        lambda ref, scope="mixed": window if ref == "@Window" else None,
    )

    renderer = RecordingRenderer()
    scene.dispatch_render(cast(pu.Renderer, renderer))

    assert node.render_alpha == 0.25
    context = node._render_context
    assert context is not None
    assert context.world_transform is not None
    assert context.render_transform is not None
    assert context.world_transform.position == (10.0, 30.0)
    assert context.render_transform.position == (10.0, 15.0)
    assert context.y_sort_origin == 15.0
    assert renderer.custom_items[-1]["y_sort_origin"] == 15.0


@pytest.mark.parametrize("render_hz", [30, 60, 120, 144])
@pytest.mark.parametrize(
    ("action", "direction"),
    [
        ("move_left", (-1.0, 0.0)),
        ("move_right", (1.0, 0.0)),
        ("move_up", (0.0, -1.0)),
        ("move_down", (0.0, 1.0)),
    ],
)
def test_ysort_held_key_motion_stays_continuous_across_fixed_steps(
    isolated_registry, monkeypatch, render_hz, action, direction
):
    from examples.example_ysort import Character
    from plyunit.services.input import Input
    from plyunit.services.input import service as input_module
    from plyunit.services.window import Window

    keys = {
        "move_left": 65,
        "move_right": 68,
        "move_up": 87,
        "move_down": 83,
    }
    from types import SimpleNamespace

    import plyunit.services.input._action_map as action_map_module
    from plyunit.services.input import KeyBinding

    monkeypatch.setattr(
        action_map_module,
        "rl",
        SimpleNamespace(IsKeyDown=lambda key: key == keys[action]),
    )
    monkeypatch.setattr(Character, "on_enter_tree", lambda self: None)
    controls = Input()
    for name, key in keys.items():
        controls.bind(name, KeyBinding(key))
    isolated_registry.unregister(isolated_registry.one("@Window"))  # drop stub
    window = Window()
    window.set_fixed_timestep_hz(60)
    window.max_frame_delta_time = 0.25
    scene = pu.SceneUnit(name="SmoothMotion")
    scene.load()
    player = Character("Player", (80, 120, 220, 255), is_player=True)
    scene.root.attach(player)
    initial = (300.0, 250.0)
    player.transform.set_position(*initial)
    scene.sync_hierarchy_and_world_transforms()
    frame_delta = [0.0]
    monkeypatch.setattr(window, "get_frame_time", lambda: frame_delta[0])
    renderer = RecordingRenderer()
    step_counts = set()
    previous_distance = 0.0
    try:
        for frame in range(120):
            frame_delta[0] = (0.7, 1.3, 0.9, 1.1)[frame % 4] / render_hz
            window.start_frame()
            steps = window.consume_fixed_steps(5)
            step_counts.add(steps)
            for _ in range(steps):
                scene._dispatch_update(window.fixed_delta_time)
            scene.dispatch_render(cast(pu.Renderer, renderer))
            render_time = max(0.0, window.total_time - window.fixed_delta_time)
            expected = tuple(
                initial[axis] + direction[axis] * player.speed * render_time
                for axis in (0, 1)
            )
            position = player.world_transform_lerp().position
            assert position == pytest.approx(expected, abs=1e-7)
            context = player._render_context
            assert context is not None
            assert context.render_transform is not None
            assert context.render_transform.position == pytest.approx(
                expected, abs=1e-7
            )
            assert renderer.custom_items[-1]["y_sort_origin"] == pytest.approx(
                expected[1], abs=1e-7
            )
            distance = sum(
                (position[axis] - initial[axis]) * direction[axis] for axis in (0, 1)
            )
            assert distance >= previous_distance - 1e-7
            previous_distance = distance
        if render_hz > 60:
            assert 0 in step_counts
        if render_hz < 60:
            assert max(step_counts) > 1
    finally:
        scene.destroy()
        controls.destroy()
        window.destroy()


def test_scene_unit_profiling_spatial_and_notifiers(
    isolated_registry: pu.UnitRegistry,
) -> None:
    class FakeSpatial:
        def __init__(self) -> None:
            self._bootstrapped = False
            self.refreshed = 0
            self.dirty_many: list[object] = []
            self.flushed = 0
            self.attached: list[object] = []
            self.detached: list[object] = []
            self.queried: list[tuple[float, float, float, float]] = []

        def refresh_scene(self, scene: object) -> None:
            _ = scene
            self._bootstrapped = True
            self.refreshed += 1

        def mark_dirty_many(self, nodes: list[object]) -> None:
            self.dirty_many.extend(nodes)

        def flush_dirty(self) -> None:
            self.flushed += 1

        def attach(self, node: object) -> None:
            self.attached.append(node)

        def detach(self, node: object) -> None:
            self.detached.append(node)

        def query_aabb(self, x1: float, y1: float, x2: float, y2: float) -> list[object]:
            self.queried.append((x1, y1, x2, y2))
            return []

    spatial = FakeSpatial()
    spatial_unit = pu.Unit(name="SpatialIndex", is_unique=True)
    for attr in (
        "_bootstrapped",
        "refresh_scene",
        "mark_dirty_many",
        "flush_dirty",
        "attach",
        "detach",
        "query_aabb",
    ):
        setattr(spatial_unit, attr, getattr(spatial, attr))
    isolated_registry.register(spatial_unit)

    scene = pu.SceneUnit(name="Profiled")
    scene.profile_enabled = True
    scene.load()

    notifier_calls = 0

    def _refresh() -> None:
        nonlocal notifier_calls
        notifier_calls += 1

    notifier = SimpleNamespace(_pending_removal=False, _scene_tree=scene, refresh=_refresh)
    scene._visibility_notifiers.append(notifier)  # type: ignore[arg-type]

    node = pu.NodeUnit(name="N")
    scene.root.attach(node)
    assert scene._count_dirty_transforms() >= 1

    # First update bootstraps spatial index.
    scene._dispatch_update(0.016)
    assert notifier_calls == 1
    assert "update_nodes_ms" in scene.frame_profile
    assert "update_sync_ms" in scene.frame_profile
    assert "transform_dirty_count" in scene.frame_profile

    # Second update uses mark_dirty_many + flush_dirty.
    spatial_unit._bootstrapped = True  # type: ignore[attr-defined]
    node.transform.set_position(5.0, 5.0)
    scene._dispatch_update(0.016)
    assert spatial.flushed == 1

    # Render populates last_frame_profile.
    scene.dispatch_render(cast(pu.Renderer, RecordingRenderer()))
    assert "render_submit_ms" in scene.last_frame_profile

    scene.unload()
    assert spatial.detached


def test_scene_unit_culling_rects_and_world_rect_to_screen(
    isolated_registry: pu.UnitRegistry,
) -> None:
    scene = pu.SceneUnit(name="CullRects", cull_margin=10.0)
    assert scene._get_frustum_cull_rect() is None
    assert scene._world_rect_to_screen((1.0, 2.0, 3.0, 4.0)) == (1.0, 2.0, 3.0, 4.0)

    # Camera returning valid rect and world_to_screen
    scene.active_camera = SimpleNamespace(
        get_view_rect=lambda: (0.0, 0.0, 100.0, 50.0),
        world_to_screen=lambda x, y: (x * 2.0, y * 2.0),
    )  # type: ignore[assignment]
    assert scene._get_frustum_cull_rect() == (-10.0, -10.0, 120.0, 70.0)
    assert scene._world_rect_to_screen((10.0, 20.0, 30.0, 40.0)) == (20.0, 40.0, 60.0, 80.0)

    # Camera raising returns None
    scene.active_camera = SimpleNamespace(
        get_view_rect=lambda: (_ for _ in ()).throw(RuntimeError("boom"))
    )  # type: ignore[assignment]
    assert scene._get_frustum_cull_rect() is None

    # Screen cull rect with virtual canvas vs window_size vs missing
    win = isolated_registry.one("@Window")
    win.has_virtual_canvas = True  # type: ignore[attr-defined]
    win.virtual_size = (320, 180)  # type: ignore[attr-defined]
    assert scene._get_screen_cull_rect() == (-10.0, -10.0, 340.0, 200.0)

    win.has_virtual_canvas = False  # type: ignore[attr-defined]
    win.window_size = (800, 600)  # type: ignore[attr-defined]
    assert scene._get_screen_cull_rect() == (-10.0, -10.0, 820.0, 620.0)

    win.window_size = (0, 0)  # type: ignore[attr-defined]
    assert scene._get_screen_cull_rect() is None

    isolated_registry.unregister(win)
    assert scene._get_screen_cull_rect() is None


def test_scene_unit_canvas_layer_parallax_scissor_and_fast_components(
    isolated_registry: pu.UnitRegistry,
) -> None:
    from plyunit.components.transform import Transform2D
    from plyunit.core.units.scene_unit import _intersect_rects, _reanchor_transform, _transform_bounds_by_canvas
    from plyunit.rendering.enum import BlendMode

    assert _intersect_rects(None, (1.0, 2.0, 3.0, 4.0)) == (1.0, 2.0, 3.0, 4.0)
    assert _intersect_rects((0.0, 0.0, 10.0, 10.0), (5.0, 5.0, 10.0, 10.0)) == (
        5.0,
        5.0,
        5.0,
        5.0,
    )

    reanchored = _reanchor_transform(
        Transform2D(position=(20.0, 10.0), rotation=45.0, scale=(2.0, 2.0)),
        Transform2D(position=(10.0, 10.0), rotation=90.0, scale=(2.0, 2.0)),
        Transform2D(position=(5.0, 5.0), rotation=0.0, scale=(1.0, 1.0)),
    )
    assert math.isclose(reanchored.rotation, -45.0, abs_tol=1e-6)

    mapped = _transform_bounds_by_canvas(
        (10.0, 10.0, 20.0, 10.0),
        Transform2D(position=(10.0, 10.0), rotation=90.0, scale=(1.0, 1.0)),
        Transform2D(position=(0.0, 0.0), rotation=90.0, scale=(1.0, 1.0)),
    )
    assert mapped[2] > 0.0 and mapped[3] > 0.0

    mapped_no_rot = _transform_bounds_by_canvas(
        (0.0, 0.0, 10.0, 20.0),
        Transform2D(position=(0.0, 0.0), rotation=0.0, scale=(1.0, 1.0)),
        Transform2D(position=(5.0, 5.0), rotation=0.0, scale=(1.0, 1.0)),
    )
    assert mapped_no_rot == (5.0, 5.0, 10.0, 20.0)

    win = isolated_registry.one("@Window")
    win.window_size = (640, 480)  # type: ignore[attr-defined]
    win.has_virtual_canvas = False  # type: ignore[attr-defined]

    scene = pu.SceneUnit(name="Layers")
    scene.load()
    scene.active_camera = SimpleNamespace(
        get_view_rect=lambda: (-100.0, -100.0, 200.0, 200.0),
        _effective_pose=lambda interpolated=True: (10.0, 20.0, 0.0),
        world_to_screen=lambda x, y: (x, y),
    )  # type: ignore[assignment]

    class FastComp(pu.Component):
        renders = True

        def __init__(self, layer: int | None = None) -> None:
            super().__init__()
            self.layer = layer
            self.calls = 0

        def render_submit_fast(self, renderer, transform, **kwargs) -> None:
            _ = (renderer, transform, kwargs)
            self.calls += 1

    class SlowComp(pu.Component):
        renders = True

        def __init__(self) -> None:
            super().__init__()
            self.calls = 0

        def render_submit(self, renderer, context=None) -> None:
            _ = (renderer, context)
            self.calls += 1

    class InternRenderer(RecordingRenderer):
        def __init__(self) -> None:
            super().__init__()
            self.interned = 0

        def intern_state(self, **kwargs) -> int:
            _ = kwargs
            self.interned += 1
            return self.interned

    # CanvasLayer with scissor, blend mode, and a child having FastComp
    canvas = pu.NodeUnit(name="CL")
    canvas._is_canvas_layer = True
    canvas.follow_viewport = False  # type: ignore[attr-defined]
    canvas.layer = 5
    canvas.pass_name = "ui"
    canvas.blend_mode = BlendMode.ALPHA
    canvas.shader = None
    canvas._scissor_rect = (0.0, 0.0, 400.0, 300.0)
    canvas.layer_transform = lambda: Transform2D(position=(0.0, 0.0))  # type: ignore[attr-defined]
    scene.root.attach(canvas)

    hud_fast = pu.NodeUnit(name="HudFast")
    hud_fast._scissor_rect = (10.0, 10.0, 200.0, 100.0)
    hud_fast.blend_mode = BlendMode.ADDITIVE
    hud_comp = hud_fast.add_component(FastComp(layer=1))
    canvas.attach(hud_fast)

    hud_no_layer = pu.NodeUnit(name="HudNoLayer")
    hud_no_layer_comp = hud_no_layer.add_component(FastComp(layer=None))
    canvas.attach(hud_no_layer)

    # Parallax2D with child having SlowComp (forces RenderContext fallback)
    parallax = pu.NodeUnit(name="Par")
    parallax._is_parallax2d = True
    parallax.follow_viewport = True  # type: ignore[attr-defined]
    parallax._scissor_rect = (0.0, 0.0, 300.0, 300.0)
    parallax.tile_offsets = lambda cam_pos: [(0.0, 0.0), (50.0, 0.0)]  # type: ignore[attr-defined]
    scene.root.attach(parallax)

    par_child = pu.NodeUnit(name="ParChild")
    slow_comp = par_child.add_component(SlowComp())
    parallax.attach(par_child)

    # Off-screen node culled by frustum
    offscreen = pu.NodeUnit(name="Offscreen")
    offscreen.transform.set_position(5000.0, 5000.0)
    offscreen_comp = offscreen.add_component(FastComp())
    scene.root.attach(offscreen)

    scene.sync_hierarchy_and_world_transforms()
    renderer = InternRenderer()
    scene.dispatch_render(cast(pu.Renderer, renderer))

    assert hud_comp.calls == 1
    assert hud_no_layer_comp.calls == 1
    assert slow_comp.calls == 2
    assert offscreen_comp.calls == 0
    assert renderer.interned >= 1
    assert scene._safe_node_lerp(hud_fast) is not None

    # Exercise _safe_node_lerp fallback when world_transform_lerp raises
    hud_fast.world_transform_lerp = lambda alpha=None: (_ for _ in ()).throw(RuntimeError("x"))  # type: ignore[method-assign]
    assert scene._safe_node_lerp(hud_fast) is not None
    assert scene._scene_registry() is scene.scene_units

    scene.unload()


def test_scene_unit_deferred_pending_ops_and_spawn_gate() -> None:
    scene = pu.SceneUnit(name="Deferred")
    scene.load()

    a = ProbeNode(name="A")
    b = ProbeNode(name="B")
    c = ProbeNode(name="C")
    scene.root.attach(a)
    scene.root.attach(b)
    scene.root.attach(c)

    # Duplicate enqueue_detach ignored; enqueue_destroy upgrades pending detach
    scene._enqueue_detach(scene.root, a)
    scene._enqueue_detach(scene.root, a)
    assert len(scene._pending) == 1
    scene._enqueue_destroy(a)
    scene._enqueue_destroy(a)
    assert len(scene._pending) == 1
    assert scene._pending[0][0] == "destroy"

    # Detach with valid parent and detach with mismatched parent
    scene._enqueue_detach(scene.root, b)
    scene._enqueue_detach(a, c)  # parent mismatch: skipped safely
    scene._flush_pending()

    assert a.parent is None
    assert b.parent is None
    assert c.parent is scene.root
    assert c._pending_removal is False

    # Spawn gate opened during _dispatch_update while loaded
    class Spawner(pu.NodeUnit):
        def update(self, dt: float) -> None:
            _ = dt
            if not getattr(self, "_spawned", False):
                self._spawned = True
                self._child = ProbeNode(name="Spawned")
                self.attach(self._child)

    spawner = Spawner(name="Spawner")
    scene.root.attach(spawner)
    scene._dispatch_update(0.016)
    assert spawner._child._skip_update is False

    scene.unload()


def test_scene_unload_then_load_recreates_registry() -> None:
    """Regression: load() after unload() must recreate scene_units registry."""
    scene = pu.SceneUnit(name="Reloadable")
    scene.load()
    node = pu.NodeUnit(name="Hero")
    scene.root.attach(node)
    assert scene.scene_units is not None
    assert scene.scene_units.one("Hero") is node

    scene.unload()
    assert scene.scene_units is None

    scene.load()
    assert scene.scene_units is not None
    assert scene.units is scene.scene_units
    new_node = pu.NodeUnit(name="Hero2")
    scene.root.attach(new_node)
    assert scene.scene_units.one("Hero2") is new_node
    scene.unload()
