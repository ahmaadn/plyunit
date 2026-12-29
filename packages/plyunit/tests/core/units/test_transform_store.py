from __future__ import annotations

import math

from plyunit.components.transform import Transform2D
from plyunit.core.units.node_unit import NodeUnit
from plyunit.core.units.scene_unit import SceneUnit


def test_world_matches_combine_after_sync():
    scene = SceneUnit(name="Scene")
    scene.load()
    parent = NodeUnit(name="Parent")
    child = NodeUnit(name="Child")
    scene.root.attach(parent)
    parent.attach(child)

    parent.transform.set_position(100.0, 50.0)
    parent.transform.set_rotation(90.0)
    child.transform.set_position(10.0, 0.0)

    scene.sync_hierarchy_and_world_transforms()

    expected = Transform2D(position=(10.0, 0.0)).combine(parent.transform.world)
    assert math.isclose(
        child.transform.world.position[0], expected.position[0], abs_tol=1e-9
    )
    assert math.isclose(
        child.transform.world.position[1], expected.position[1], abs_tol=1e-9
    )
    assert math.isclose(child.transform.world.rotation, expected.rotation, abs_tol=1e-9)


def test_parent_index_less_than_child():
    scene = SceneUnit(name="Scene")
    scene.load()
    parent = NodeUnit(name="P")
    child = NodeUnit(name="C")
    scene.root.attach(parent)
    parent.attach(child)
    assert parent._transform_index >= 0
    assert child._transform_index >= 0
    assert parent._transform_index < child._transform_index


def test_update_then_sync_reflects_local_writes():
    scene = SceneUnit(name="Scene")
    scene.load()
    node = NodeUnit(name="N")

    class Mover(NodeUnit):
        def update(self, dt: float) -> None:
            _ = dt
            self.transform.set_position(42.0, 7.0)

    mover = Mover(name="Mover")
    scene.root.attach(mover)
    scene._dispatch_update(0.016)
    assert math.isclose(mover.transform.world.position[0], 42.0)
    assert math.isclose(mover.transform.world.position[1], 7.0)
    assert mover.transform.dirty is False


def test_unbind_on_detach():
    scene = SceneUnit(name="Scene")
    scene.load()
    node = NodeUnit(name="N")
    scene.root.attach(node)
    assert node._transform_index >= 0
    scene.root.detach(node)
    assert node._transform_index < 0
    assert node._transform_store is None


def test_apply_physics_state_keeps_soa_aligned():
    scene = SceneUnit(name="Scene")
    scene.load()
    node = NodeUnit(name="Body")
    scene.root.attach(node)
    scene.sync_hierarchy_and_world_transforms()

    node.transform.apply_physics_state(
        (3.0, 4.0),
        15.0,
        (3.0, 4.0),
        15.0,
        (1.0, 2.0),
        5.0,
    )
    idx = node._transform_index
    store = scene.transform_store
    assert math.isclose(float(store._local_x[idx]), 3.0)
    assert math.isclose(float(store._world_x[idx]), 3.0)
    assert node.transform.dirty is False
    assert math.isclose(node.transform.world.position[0], 3.0)


def test_reparent_and_setters_scale_rotation():
    scene = SceneUnit(name="Scene")
    scene.load()
    a = NodeUnit(name="A")
    b = NodeUnit(name="B")
    c = NodeUnit(name="C")
    scene.root.attach(a)
    a.attach(b)
    scene.root.attach(c)
    b.transform.set_rotation(45.0)
    b.transform.set_scale(2.0, 3.0)
    c.attach(b)
    assert b.parent is c
    assert c._transform_index < b._transform_index
    scene.sync_hierarchy_and_world_transforms()
    assert b.transform.dirty is False


def test_store_grow_and_swap_with_last_unbind():
    scene = SceneUnit(name="Scene")
    scene.transform_store = scene.transform_store.__class__(capacity=2)
    scene.load()
    nodes = [NodeUnit(name=f"N{i}") for i in range(5)]
    for n in nodes:
        scene.root.attach(n)
    assert all(n._transform_index >= 0 for n in nodes)
    store = scene.transform_store
    count_before = store.count
    middle = nodes[1]
    middle_idx = middle._transform_index
    last_node = None
    for n in nodes:
        if n._transform_index == store.count - 1:
            last_node = n
            break
    scene.root.detach(middle)
    assert middle._transform_index < 0
    assert store.count == count_before - 1
    # Dense: no free-list holes; last live node moved into the hole when needed.
    live = [n for n in nodes if n is not middle]
    assert all(0 <= n._transform_index < store.count for n in live)
    if (
        last_node is not None
        and last_node is not middle
        and middle_idx < count_before - 1
    ):
        assert last_node._transform_index == middle_idx
    again = NodeUnit(name="Reuse")
    scene.root.attach(again)
    assert again._transform_index == store.count - 1


def test_in_scene_reparent_uses_store_reparent():
    scene = SceneUnit(name="Scene")
    scene.load()
    a = NodeUnit(name="A")
    b = NodeUnit(name="B")
    c = NodeUnit(name="C")
    scene.root.attach(a)
    a.attach(b)
    scene.root.attach(c)
    b_idx_before = b._transform_index
    c.attach(b)
    assert b.parent is c
    assert b._transform_index >= 0
    assert b._transform_store is scene.transform_store
    # In-scene reparent keeps the same store; index may move for topo.
    assert c._transform_index < b._transform_index
    scene.sync_hierarchy_and_world_transforms()
    assert b.transform.dirty is False
    _ = b_idx_before


def test_clean_sync_preserves_previous_world_stability():
    scene = SceneUnit(name="Scene")
    scene.load()
    n = NodeUnit(name="Stable")
    scene.root.attach(n)
    n.transform.set_position(1.0, 2.0)
    scene.sync_hierarchy_and_world_transforms()
    prev = n.transform.previous_world.position
    scene.sync_hierarchy_and_world_transforms()
    assert n.transform.previous_world.position == n.transform.world.position
    _ = prev


def test_apply_physics_off_tree():
    n = NodeUnit(name="Off")
    n.transform.apply_physics_state(
        (1.0, 2.0),
        10.0,
        (1.0, 2.0),
        10.0,
        (0.0, 0.0),
        0.0,
        world_scale=(1.0, 1.0),
        previous_world_scale=(1.0, 1.0),
    )
    assert n.transform.world.position == (1.0, 2.0)
    assert n.transform.dirty is False


def test_freshly_bound_node_does_not_interpolate_from_origin():
    """A newly attached node must not be lerped from (0, 0).

    Regression: spawning a box/circle via mouse click used to draw at the
    top-left, then "teleport" to the cursor position on the next frame.
    """
    scene = SceneUnit(name="Scene")
    scene.load()

    node = NodeUnit(name="Spawned")
    node.transform.set_position(640.0, 360.0)
    scene.root.attach(node)

    scene.sync_hierarchy_and_world_transforms()

    assert node.transform.world.position == (640.0, 360.0)
    assert node.transform.previous_world.position == (640.0, 360.0)
    # Any alpha must yield the spawn position, not a lerp from the origin.
    for alpha in (0.0, 0.25, 0.5, 1.0):
        lerped = node.transform.lerp_world(alpha)
        assert math.isclose(lerped.position[0], 640.0, abs_tol=1e-9)
        assert math.isclose(lerped.position[1], 360.0, abs_tol=1e-9)


def test_fresh_flag_cleared_so_later_motion_still_interpolates():
    """The fresh flag applies only once; subsequent motion still interpolates."""
    scene = SceneUnit(name="Scene")
    scene.load()

    node = NodeUnit(name="Spawned")
    node.transform.set_position(100.0, 100.0)
    scene.root.attach(node)
    scene.sync_hierarchy_and_world_transforms()

    node.transform.set_position(200.0, 100.0)
    scene.sync_hierarchy_and_world_transforms()

    assert node.transform.previous_world.position == (100.0, 100.0)
    assert node.transform.world.position == (200.0, 100.0)
    mid = node.transform.lerp_world(0.5)
    assert math.isclose(mid.position[0], 150.0, abs_tol=1e-9)


def test_spawn_position_set_after_attach_also_collapses_interpolation():
    """set_position after attach (the TransformStore path) also skips lerping from the origin."""
    scene = SceneUnit(name="Scene")
    scene.load()

    node = NodeUnit(name="Spawned")
    scene.root.attach(node)
    node.transform.set_position(320.0, 240.0)

    scene.sync_hierarchy_and_world_transforms()

    assert node.transform.world.position == (320.0, 240.0)
    assert node.transform.previous_world.position == (320.0, 240.0)


def _assert_store_links_consistent(scene: SceneUnit) -> None:
    """TransformStore invariant: sibling chains acyclic, parents consistent,
    no out-of-range links, root has no sibling."""
    from plyunit.core.units.transform_store import _NONE

    store = scene.transform_store
    count = store._count
    for i in range(count):
        for field in ("_first_child", "_next_sibling"):
            v = getattr(store, field)[i]
            assert v == _NONE or 0 <= v < count, (
                f"{field}[{i}]={v} out of dense range [0,{count})"
            )
        if store._parent[i] == _NONE:
            assert store._next_sibling[i] == _NONE, f"root {i} punya sibling"
    for p in range(count):
        child = store._first_child[p]
        seen: set[int] = set()
        while child != _NONE:
            assert child not in seen, f"cycle di sibling chain slot {p}"
            assert store._parent[child] == p, (
                f"child {child} parent-nya {store._parent[child]}, bukan {p}"
            )
            seen.add(child)
            child = store._next_sibling[child]


def test_random_tree_teardown_keeps_store_consistent():
    """Regression: random-tree teardown once caused slot corruption.

    Latent bug in ``unbind``: ``last`` was computed before the
    ``_ensure_topo`` cascade; nested unbinds relocated from slots already
    vacated (overwriting other nodes' data). Under certain failure modes
    the sibling chain formed a cycle → infinite loop during teardown of
    large scenes (the 2000-node benchmark hung on exit).
    """
    import random

    rng = random.Random(42)
    scene = SceneUnit(name="Scene")
    scene.load()
    store = scene.transform_store

    nodes = [NodeUnit(name=f"n{i}") for i in range(48)]
    for i, n in enumerate(nodes):
        parent = scene.root if i < 6 else rng.choice(nodes[:i])
        parent.attach(n)

    _assert_store_links_consistent(scene)
    assert store.count == 49  # 48 node + root

    # Destroy random children-first (mirroring _destroy_subtree) until empty.
    remaining = list(nodes)
    while remaining:
        victim = rng.choice(remaining)
        remaining.remove(victim)
        victim.destroy()
        _assert_store_links_consistent(scene)

    assert store.count == 1  # only the root remains
    _assert_store_links_consistent(scene)


def test_scene_unload_large_tree_completes():
    """Regression: unloading a large scene used to hang / hit RecursionError.

    The ``unbind → _ensure_topo → _reassign_subtree_high → unbind``
    cascade recursed without bound during full teardown (the 2000-node
    benchmark hung on exit, or RecursionError after the slot-corruption
    fix). ``SceneUnit.unload`` must complete teardown for any tree size
    without exceeding the recursion limit.
    """
    import sys

    scene = SceneUnit(name="Scene")
    scene.load()

    # Breadth-first tree: first 6 branches + random children → a structure
    # that triggers the reassign cascade when slots are reordered.
    nodes: list[NodeUnit] = []
    for i in range(400):
        n = NodeUnit(name=f"u{i}")
        parent = scene.root if i < 6 else nodes[(i * 7) % i]
        parent.attach(n)
        nodes.append(n)

    assert scene.transform_store.count == 401

    old_limit = sys.getrecursionlimit()
    sys.setrecursionlimit(old_limit // 2)  # stricter than the default
    try:
        scene.unload()
    finally:
        sys.setrecursionlimit(old_limit)

    assert scene.is_loaded is False
    assert scene.transform_store.count == 0  # fresh, empty store


def test_transform_store_fails_fast_without_native_extension(monkeypatch):
    import importlib
    import pytest

    import plyunit.core.units.transform_store as ts_mod
    import plyunit.native as native_mod

    real_import = importlib.import_module

    def fake_import(name: str, package: str | None = None):
        if name == "plyunit._native":
            raise ImportError("simulated missing extension")
        return real_import(name, package)

    monkeypatch.setattr(native_mod.importlib, "import_module", fake_import)
    with pytest.raises(RuntimeError, match="plyunit._native"):
        ts_mod.TransformStore()


def test_transform_store_has_no_numpy_dependency():
    import inspect

    import plyunit.core.units.transform_store as ts_mod

    source = inspect.getsource(ts_mod)
    assert "import numpy" not in source
    assert "numpy" not in ts_mod.__dict__


def test_capacity_clamping_grow_and_buffer_views():
    import pytest

    from plyunit.core.units.transform_store import TransformStore

    clamped = TransformStore(capacity=0)
    assert clamped.capacity == 1
    assert clamped._capacity == 1

    store = TransformStore(capacity=2)
    assert store.capacity == 2

    scene = SceneUnit(name="Scene")
    scene.transform_store = store
    scene.load()  # binds root at index 0

    n1 = NodeUnit(name="N1")
    scene.root.attach(n1)  # index 1; store is now full (count == capacity == 2)
    assert store.count == 2
    assert store.capacity == 2

    mv_lx = memoryview(store._local_x)
    mv_pw = memoryview(store._prev_world_x)
    mv_par = memoryview(store._parent)
    mv_dirty = memoryview(store._dirty)

    assert mv_lx.readonly is True
    assert mv_lx.format == "d"
    assert mv_lx.shape == (2,)
    assert mv_pw.format == "d"
    assert mv_par.format == "i"
    assert mv_dirty.format == "?"

    # Cannot resize while a memoryview buffer is exported.
    n2 = NodeUnit(name="N2")
    with pytest.raises(BufferError):
        store.bind(n2)
    assert store.count == 2
    assert n2._transform_index < 0

    mv_lx.release()
    mv_pw.release()
    mv_par.release()
    mv_dirty.release()

    scene.root.attach(n2)
    assert store.capacity == 4
    assert store.count == 3
    assert len(store._local_x) == 4
    assert len(store._local_x[: store.count]) == 3
    assert isinstance(store._local_x[-1], float)


def test_bound_previous_world_lerp_world_and_reset_interpolation():
    scene = SceneUnit(name="Scene")
    scene.load()
    node = NodeUnit(name="Mover")
    node.transform.set_position(10.0, 20.0)
    scene.root.attach(node)
    scene.sync_hierarchy_and_world_transforms()

    # First sync collapses fresh node interpolation.
    assert node.transform.previous_world.position == (10.0, 20.0)
    assert node.transform.world.position == (10.0, 20.0)

    node.transform.set_position(30.0, 60.0)
    node.transform.set_rotation(90.0)
    node.transform.set_scale(3.0, 5.0)
    scene.sync_hierarchy_and_world_transforms()

    assert node.transform.previous_world is not node.transform.world
    assert node.transform.previous_world.position == (10.0, 20.0)
    assert math.isclose(node.transform.previous_world.rotation, 0.0)
    assert node.transform.previous_world.scale == (1.0, 1.0)
    assert node.transform.world.position == (30.0, 60.0)
    assert math.isclose(node.transform.world.rotation, 90.0)
    assert node.transform.world.scale == (3.0, 5.0)

    for alpha, exp_pos, exp_rot, exp_scale in (
        (-0.5, (10.0, 20.0), 0.0, (1.0, 1.0)),
        (0.0, (10.0, 20.0), 0.0, (1.0, 1.0)),
        (0.5, (20.0, 40.0), 45.0, (2.0, 3.0)),
        (1.0, (30.0, 60.0), 90.0, (3.0, 5.0)),
        (2.0, (30.0, 60.0), 90.0, (3.0, 5.0)),
    ):
        lerped = node.transform.lerp_world(alpha)
        assert math.isclose(lerped.position[0], exp_pos[0], abs_tol=1e-9)
        assert math.isclose(lerped.position[1], exp_pos[1], abs_tol=1e-9)
        assert math.isclose(lerped.rotation, exp_rot, abs_tol=1e-9)
        assert math.isclose(lerped.scale[0], exp_scale[0], abs_tol=1e-9)
        assert math.isclose(lerped.scale[1], exp_scale[1], abs_tol=1e-9)

    node.transform.reset_interpolation()
    assert node.transform.previous_world == node.transform.world
    assert node.transform.lerp_world(0.0).position == (30.0, 60.0)

    # Direct view mutations propagate straight to native SoA.
    node.transform.world.position = (100.0, 200.0)
    node.transform.previous_world.position = (50.0, 100.0)
    idx = node._transform_index
    store = scene.transform_store
    assert math.isclose(store._world_x[idx], 100.0)
    assert math.isclose(store._prev_world_x[idx], 50.0)
    assert node.transform.lerp_world(0.5).position == (75.0, 150.0)


def test_previous_world_preserved_across_relocate_reparent_and_detach():
    scene = SceneUnit(name="Scene")
    scene.load()

    a = NodeUnit(name="A")
    b = NodeUnit(name="B")
    p = NodeUnit(name="P")
    scene.root.attach(a)
    scene.root.attach(b)
    scene.root.attach(p)

    # Move b twice so previous_world != world, and move p so parent has non-zero pos.
    b.transform.set_position(10.0, 20.0)
    p.transform.set_position(100.0, 0.0)
    scene.sync_hierarchy_and_world_transforms()

    b.transform.set_position(40.0, 60.0)
    scene.sync_hierarchy_and_world_transforms()
    assert b.transform.previous_world.position == (10.0, 20.0)
    assert b.transform.world.position == (40.0, 60.0)

    # Detach a so swap-with-last moves p into a's lower slot, then reparent b under
    # a higher-index parent to exercise topo reassignment without losing previous_world.
    scene.root.detach(a)
    q = NodeUnit(name="Q")
    scene.root.attach(q)
    assert b._transform_index < q._transform_index
    q.attach(b)
    assert q._transform_index < b._transform_index
    assert b.transform.previous_world.position == (10.0, 20.0)
    assert b.transform.world.position == (40.0, 60.0)

    # Detach preserves state off-tree as well.
    q.detach(b)
    assert b._transform_index < 0
    assert b.transform.previous_world.position == (10.0, 20.0)
    assert b.transform.world.position == (40.0, 60.0)
    assert b.transform.lerp_world(0.5).position == (25.0, 40.0)


def test_transform2d_eq_and_combine_without_out():
    t = Transform2D(position=(10.0, 0.0), rotation=15.0, scale=(2.0, 3.0))
    assert (t == "not a transform") is False
    assert t == t.copy()

    parent = Transform2D(position=(100.0, 200.0), rotation=90.0, scale=(2.0, 2.0))
    combined = t.combine(parent)
    assert math.isclose(combined.position[0], 100.0, abs_tol=1e-9)
    assert math.isclose(combined.position[1], 220.0, abs_tol=1e-9)
    assert math.isclose(combined.rotation, 105.0, abs_tol=1e-9)
    assert combined.scale == (4.0, 6.0)


def test_bound_and_unbound_transform_view_and_state_setters():
    scene = SceneUnit(name="Scene")
    scene.load()
    node = NodeUnit(name="ViewNode")
    other = NodeUnit(name="OtherNode")
    scene.root.attach(node)
    scene.root.attach(other)

    # Capture bound views before detaching.
    local_view = node.transform.local
    world_view = node.transform.world
    prev_view = node.transform.previous_world

    # Bound setters & getters
    local_view.position = (5.0, 6.0)
    local_view.rotation = 30.0
    local_view.scale = (2.0, 4.0)
    assert local_view.position == (5.0, 6.0)
    assert math.isclose(local_view.rotation, 30.0)
    assert local_view.scale == (2.0, 4.0)
    assert "Transform2D(" in repr(local_view)
    assert local_view.copy() == Transform2D(
        position=(5.0, 6.0), rotation=30.0, scale=(2.0, 4.0)
    )

    # set_from with another _BoundTransform2D and plain Transform2D
    other.transform.local.set_from(local_view)
    assert other.transform.local.position == (5.0, 6.0)
    world_view.set_from(Transform2D(position=(1.0, 2.0), rotation=3.0, scale=(4.0, 5.0)))
    assert world_view.position == (1.0, 2.0)

    # State-level bound property setters
    node.transform.local = Transform2D(position=(7.0, 8.0), rotation=9.0, scale=(1.5, 2.5))
    node.transform.world = Transform2D(position=(10.0, 11.0), rotation=12.0, scale=(2.0, 2.0))
    node.transform.previous_world = Transform2D(
        position=(13.0, 14.0), rotation=15.0, scale=(3.0, 3.0)
    )
    node.transform.dirty = False
    assert node.transform.dirty is False
    node.transform.mark_dirty()
    assert node.transform.dirty is True
    assert node.transform.local.position == (7.0, 8.0)
    assert node.transform.world.position == (10.0, 11.0)
    assert prev_view.position == (13.0, 14.0)

    # Detach: captured views fall back to raw off-tree Transform2D storage.
    scene.root.detach(node)
    local_view.position = (20.0, 21.0)
    local_view.rotation = 45.0
    local_view.scale = (3.0, 4.0)
    assert local_view.position == (20.0, 21.0)
    assert math.isclose(local_view.rotation, 45.0)
    assert local_view.scale == (3.0, 4.0)
    assert local_view.copy() == Transform2D(
        position=(20.0, 21.0), rotation=45.0, scale=(3.0, 4.0)
    )
    local_view.set_from(Transform2D(position=(1.0, 1.0), rotation=0.0, scale=(1.0, 1.0)))
    assert local_view.position == (1.0, 1.0)


def test_off_tree_transform_state_operations():
    node = NodeUnit(name="OffTree")
    node.transform.local = Transform2D(position=(2.0, 3.0), rotation=10.0, scale=(1.0, 1.0))
    node.transform.world = Transform2D(position=(4.0, 5.0), rotation=20.0, scale=(1.0, 1.0))
    node.transform.previous_world = Transform2D(
        position=(0.0, 0.0), rotation=0.0, scale=(1.0, 1.0)
    )
    node.transform.set_rotation(25.0)
    node.transform.set_scale(2.0, 3.0)
    node.transform.dirty = False
    node.transform.mark_dirty()
    assert node.transform.dirty is True

    parent = Transform2D(position=(10.0, 10.0), rotation=0.0, scale=(1.0, 1.0))
    node.transform.recalc_world(parent)
    assert node.transform.world.position == (12.0, 13.0)
    assert node.transform.dirty is False

    node.transform.reset_interpolation()
    assert node.transform.previous_world == node.transform.world

    node.transform.apply_physics_state(
        (5.0, 6.0), 15.0, (5.0, 6.0), 15.0, (1.0, 2.0), 5.0
    )
    assert node.transform.previous_world.scale == node.transform.world.scale
    assert node.transform.lerp_world(1.0).position == (5.0, 6.0)
    mid = node.transform.lerp_world(0.5)
    assert math.isclose(mid.position[0], 3.0)
    assert math.isclose(mid.position[1], 4.0)

