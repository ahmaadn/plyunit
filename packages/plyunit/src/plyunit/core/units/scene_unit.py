"""``SceneUnit``: scene root unit managing transforms, state propagation, and
traversal."""

from __future__ import annotations

import logging
import math
import time
from typing import TYPE_CHECKING

from plyunit.components.transform import Transform2D
from plyunit.rendering.enum import BlendMode
from plyunit.utils.math import (
    aabb_intersection,
    aabb_intersects,
    expand_aabb,
)

from .node_unit import NodeUnit
from .transform_store import TransformStore
from .unit import Unit
from .unit_registry import UnitRegistry

if TYPE_CHECKING:
    from plyunit.core.types import RectType
    from plyunit.nodes.camera2d import Camera2D
    from plyunit.nodes.canvas_layer import CanvasLayer
    from plyunit.nodes.parallax2d import Parallax2D
    from plyunit.nodes.visibility_notifier import VisibleOnScreenNotifier2D
    from plyunit.rendering.renderer import Renderer

logger = logging.getLogger(__name__)


def _intersect_rects(a: RectType | None, b: RectType) -> RectType:
    """Return the intersection of two rects (``a`` ∩ ``b``).

    If ``a`` is ``None``, return ``b`` as-is.
    """
    if a is None:
        return b
    return aabb_intersection(a, b)


def _reanchor_transform(
    world_tf: Transform2D,
    anchor_world: Transform2D,
    layer_tf: Transform2D,
) -> Transform2D:
    """Strip ``anchor_world`` from ``world_tf`` and apply ``layer_tf``."""
    ax, ay = anchor_world.position
    asx, asy = anchor_world.scale
    arot = anchor_world.rotation

    dx = world_tf.position[0] - ax
    dy = world_tf.position[1] - ay
    if arot != 0.0:
        rad = math.radians(arot)
        cos_r = math.cos(rad)
        sin_r = math.sin(rad)
        ux = dx * cos_r + dy * sin_r
        uy = -dx * sin_r + dy * cos_r
    else:
        ux, uy = dx, dy

    rel_x = ux / asx if asx != 0.0 else 0.0
    rel_y = uy / asy if asy != 0.0 else 0.0
    rel_rot = world_tf.rotation - arot
    rel_sx = world_tf.scale[0] / asx if asx != 0.0 else 0.0
    rel_sy = world_tf.scale[1] / asy if asy != 0.0 else 0.0

    return Transform2D(
        position=(rel_x, rel_y),
        rotation=rel_rot,
        scale=(rel_sx, rel_sy),
    ).combine(layer_tf)


def _transform_bounds_by_canvas(
    bounds: RectType,
    anchor_world: Transform2D,
    layer_tf: Transform2D,
) -> RectType:
    """Map world AABB ``bounds`` through a ``CanvasLayer`` re-anchoring transform."""
    bx, by, bw, bh = bounds
    corners = (
        (bx, by),
        (bx + bw, by),
        (bx + bw, by + bh),
        (bx, by + bh),
    )
    ax, ay = anchor_world.position
    asx, asy = anchor_world.scale
    arot = anchor_world.rotation
    cos_a = math.cos(math.radians(arot)) if arot != 0.0 else 1.0
    sin_a = math.sin(math.radians(arot)) if arot != 0.0 else 0.0

    lx, ly = layer_tf.position
    lsx, lsy = layer_tf.scale
    lrot = layer_tf.rotation
    cos_l = math.cos(math.radians(lrot)) if lrot != 0.0 else 1.0
    sin_l = math.sin(math.radians(lrot)) if lrot != 0.0 else 0.0

    xs: list[float] = []
    ys: list[float] = []
    for cx, cy in corners:
        dx = cx - ax
        dy = cy - ay
        if arot != 0.0:
            ux = dx * cos_a + dy * sin_a
            uy = -dx * sin_a + dy * cos_a
        else:
            ux, uy = dx, dy
        rx = (ux / asx if asx != 0.0 else 0.0) * lsx
        ry = (uy / asy if asy != 0.0 else 0.0) * lsy
        if lrot != 0.0:
            ox = rx * cos_l - ry * sin_l + lx
            oy = rx * sin_l + ry * cos_l + ly
        else:
            ox = rx + lx
            oy = ry + ly
        xs.append(ox)
        ys.append(oy)
    min_x = min(xs)
    min_y = min(ys)
    return (min_x, min_y, max(xs) - min_x, max(ys) - min_y)


class SceneUnit(Unit):
    """
    Special unit that acts as the root of a scene's unit hierarchy.
    Responsible for managing world transforms, active/visible state
    propagation, and update/draw traversal.
    """

    def __init__(
        self,
        name: str | None = None,
        *,
        is_unique: bool = False,
        tags: set[str] | None = None,
        pass_name: str = "",
        cull_margin: float = 0.0,
    ) -> None:
        super().__init__(name, is_unique=is_unique, tags=tags, unit_kind="scene")
        self.scene_units: UnitRegistry | None = UnitRegistry()
        self.units = self.scene_units
        self.root = NodeUnit(name="Root", tags={"root"})
        self.transform_store = TransformStore()

        self.active_camera: Camera2D | None = None
        self._visibility_notifiers: list[VisibleOnScreenNotifier2D] = []

        self._is_traversing = False
        self.is_loaded = False

        # Fixed step: spawn gate + deferred detach/destroy.
        self._stepping = False
        self._loading = False
        self._spawn_gated: list[NodeUnit] = []
        self._pending: list[tuple[str, NodeUnit, NodeUnit | None]] = []
        self._flushing = False

        self.pass_name = pass_name
        self._cull_margin = float(cull_margin)
        self.profile_enabled = False
        self.frame_profile: dict[str, float] = {}
        self.last_frame_profile: dict[str, float] = {}

    def _dispatch_update(self, dt: float) -> None:
        """Dispatch update scene then sync transforms (PLAN frame order)."""
        owns_step = not self._stepping
        if owns_step:
            self._begin_step()
        update_start = time.perf_counter() if self.profile_enabled else 0.0
        self._is_traversing = True
        try:
            dirty_count = 0
            if self.profile_enabled:
                stack = [self.root]
                while stack:
                    unit = stack.pop()
                    if unit.transform.dirty:
                        dirty_count += 1
                    stack.extend(reversed(unit.children))

            self.update(dt)
            stack = [self.root]
            while stack:
                unit = stack.pop()
                if unit._pending_removal or unit._skip_update:
                    continue
                if unit.active_tree:
                    if unit._has_update_override:
                        unit.update(dt)
                    unit._update_components(dt)
                stack.extend(reversed(unit.children))
            if self.profile_enabled:
                self.frame_profile["update_nodes_ms"] = (
                    time.perf_counter() - update_start
                ) * 1000.0

            sync_start = time.perf_counter() if self.profile_enabled else 0.0
            recomputed = self.sync_hierarchy_and_world_transforms()
            spatial = self.one_or_none("@SpatialIndex", scope="global")
            if spatial is not None:
                if not spatial._bootstrapped:
                    spatial.refresh_scene(self)
                else:
                    spatial.mark_dirty_many(recomputed)
                    spatial.flush_dirty()
            if self.profile_enabled:
                self.frame_profile["update_sync_ms"] = (
                    time.perf_counter() - sync_start
                ) * 1000.0
                self.frame_profile["transform_dirty_count"] = float(dirty_count)

            if self._visibility_notifiers:
                for notifier in list(self._visibility_notifiers):
                    if not notifier._pending_removal and notifier._scene_tree is self:
                        notifier.refresh()

            self._flush_pending()
            self._clear_spawn_gates()
        finally:
            self._is_traversing = False
            if owns_step:
                self._end_step()

    def dispatch_render(self, renderer: Renderer) -> None:
        """Dispatch render submit for the scene and its visible subtree."""
        render_start = time.perf_counter() if self.profile_enabled else 0.0
        self._is_traversing = True

        try:
            view_rect = self._get_frustum_cull_rect()
            screen_view_rect = self._get_screen_cull_rect()
            candidates: set[object] | None = None
            if view_rect is not None:
                spatial = self.one_or_none("@SpatialIndex", scope="global")
                if spatial is not None:
                    vx, vy, vw, vh = view_rect
                    candidates = set(spatial.query_aabb(vx, vy, vx + vw, vy + vh))
            self._traverse_render(
                self.root,
                renderer,
                parent_scissor=None,
                parent_blend=BlendMode.ALPHA,
                parent_shader=None,
                view_rect=view_rect,
                screen_view_rect=screen_view_rect,
                candidates=candidates,
            )
        finally:
            self._is_traversing = False
            if self.profile_enabled:
                self.frame_profile["render_submit_ms"] = (
                    time.perf_counter() - render_start
                ) * 1000.0
                self.last_frame_profile = dict(self.frame_profile)

    def _count_dirty_transforms(self) -> int:
        """Count nodes with ``transform.dirty`` for profiling."""
        return sum(1 for unit in self.root.traverse_preorder() if unit.transform.dirty)

    def _get_frustum_cull_rect(self) -> tuple[float, float, float, float] | None:
        """Get expanded active camera view rect (x, y, w, h) for frustum culling."""
        camera = self.active_camera
        if camera is None:
            return None
        try:
            left, top, right, bottom = camera.get_view_rect()
            xywh = (
                float(left),
                float(top),
                float(right) - float(left),
                float(bottom) - float(top),
            )
            return expand_aabb(xywh, self._cull_margin)
        except Exception:
            return None

    def _get_screen_cull_rect(self) -> tuple[float, float, float, float] | None:
        """Get expanded screen/viewport bounds for screen-space CanvasLayer culling."""
        window = self.one_or_none("@Window", scope="global")
        if window is None:
            return None
        size = (
            getattr(window, "virtual_size", None)
            if getattr(window, "has_virtual_canvas", False) is True
            else getattr(window, "window_size", None)
        )
        if (
            isinstance(size, (tuple, list))
            and len(size) == 2
            and isinstance(size[0], (int, float))
            and isinstance(size[1], (int, float))
            and size[0] > 0
            and size[1] > 0
        ):
            return expand_aabb(
                (0.0, 0.0, float(size[0]), float(size[1])), self._cull_margin
            )
        return None

    def _safe_node_lerp(self, node: NodeUnit) -> Transform2D:
        try:
            return node.world_transform_lerp()
        except Exception:
            return node.transform.world

    def _traverse_render(
        self,
        node: NodeUnit,
        renderer: Renderer,
        *,
        parent_scissor: tuple[float, float, float, float] | None = None,
        parent_blend: BlendMode = BlendMode.ALPHA,
        parent_shader=None,
        view_rect: tuple[float, float, float, float] | None = None,
        screen_view_rect: tuple[float, float, float, float] | None = None,
        candidates: set[object] | None = None,
        layer_offset: int = 0,
        pass_override: str = "",
        force_screen_space: bool = False,
        canvas_reanchor: tuple[Transform2D, Transform2D] | None = None,
        parallax_offset: tuple[float, float] | None = None,
    ) -> None:
        """Depth-first render submit with state, CanvasLayer, and Parallax2D."""
        if not node.visible_tree or node._pending_removal:
            return

        if node._is_canvas_layer:
            cl: CanvasLayer = node  # type: ignore[assignment]
            next_screen_space = not cl.follow_viewport
            next_layer_offset = cl.layer
            next_pass = cl.pass_name if cl.pass_name else pass_override
            anchor_world = self._safe_node_lerp(cl)
            layer_tf = cl.layer_transform()
            reanchor = (anchor_world, layer_tf)
            blend_mode = cl.blend_mode if cl.blend_mode is not None else parent_blend
            shader = cl.shader if cl.shader is not None else parent_shader
            resolved_scissor = parent_scissor
            if cl._scissor_rect is not None:
                sc_rect = (
                    cl._scissor_rect
                    if next_screen_space
                    else self._world_rect_to_screen(cl._scissor_rect)
                )
                resolved_scissor = (
                    aabb_intersection(resolved_scissor, sc_rect)
                    if resolved_scissor is not None
                    else sc_rect
                )
            cl._resolved_scissor = resolved_scissor
            cl._render_context = None
            for child in cl.children:
                self._traverse_render(
                    child,
                    renderer,
                    parent_scissor=resolved_scissor,
                    parent_blend=blend_mode,
                    parent_shader=shader,
                    view_rect=view_rect,
                    screen_view_rect=screen_view_rect,
                    candidates=None,
                    layer_offset=next_layer_offset,
                    pass_override=next_pass,
                    force_screen_space=next_screen_space,
                    canvas_reanchor=reanchor,
                    parallax_offset=None,
                )
            return

        if node._is_parallax2d:
            par: Parallax2D = node  # type: ignore[assignment]
            if self.active_camera is not None:
                fx, fy, _ = self.active_camera._effective_pose(interpolated=True)
                cam_pos = (fx, fy)
            else:
                cam_pos = (0.0, 0.0)
            next_screen_space = force_screen_space or (not par.follow_viewport)
            blend_mode = par.blend_mode if par.blend_mode is not None else parent_blend
            shader = par.shader if par.shader is not None else parent_shader
            resolved_scissor = parent_scissor
            if par._scissor_rect is not None:
                sc_rect = (
                    par._scissor_rect
                    if next_screen_space
                    else self._world_rect_to_screen(par._scissor_rect)
                )
                resolved_scissor = (
                    aabb_intersection(resolved_scissor, sc_rect)
                    if resolved_scissor is not None
                    else sc_rect
                )
            par._resolved_scissor = resolved_scissor
            par._render_context = None
            bx, by = parallax_offset if parallax_offset is not None else (0.0, 0.0)
            for ox, oy in par.tile_offsets(cam_pos):
                combined_offset = (bx + ox, by + oy)
                for child in par.children:
                    self._traverse_render(
                        child,
                        renderer,
                        parent_scissor=resolved_scissor,
                        parent_blend=blend_mode,
                        parent_shader=shader,
                        view_rect=view_rect,
                        screen_view_rect=screen_view_rect,
                        candidates=None,
                        layer_offset=layer_offset,
                        pass_override=pass_override,
                        force_screen_space=next_screen_space,
                        canvas_reanchor=canvas_reanchor,
                        parallax_offset=combined_offset,
                    )
            return

        effective_screen_space = force_screen_space or node.screen_space
        has_transform_mod = canvas_reanchor is not None or parallax_offset is not None

        skip_submit = False
        active_cull_rect = (
            screen_view_rect
            if (effective_screen_space and canvas_reanchor is not None)
            else (None if effective_screen_space else view_rect)
        )
        if active_cull_rect is not None:
            if candidates is not None and not has_transform_mod:
                if node is not self.root and node not in candidates:
                    skip_submit = True
            else:
                bounds = node.get_render_bounds()
                if bounds is None and not has_transform_mod:
                    try:
                        pos = node.transform.world.position
                        bounds = (float(pos[0]), float(pos[1]), 0.0, 0.0)
                    except Exception:
                        bounds = None
                if bounds is not None:
                    if canvas_reanchor is not None:
                        bounds = _transform_bounds_by_canvas(
                            bounds, canvas_reanchor[0], canvas_reanchor[1]
                        )
                    if parallax_offset is not None:
                        bounds = (
                            bounds[0] + parallax_offset[0],
                            bounds[1] + parallax_offset[1],
                            bounds[2],
                            bounds[3],
                        )
                    if not aabb_intersects(active_cull_rect, bounds):
                        skip_submit = True

        resolved_scissor = parent_scissor
        if node._scissor_rect is not None:
            node_scissor_screen = (
                node._scissor_rect
                if effective_screen_space
                else self._world_rect_to_screen(node._scissor_rect)
            )
            if resolved_scissor is not None:
                resolved_scissor = aabb_intersection(
                    resolved_scissor, node_scissor_screen
                )
            else:
                resolved_scissor = node_scissor_screen

        node._resolved_scissor = resolved_scissor

        blend_mode = node.blend_mode if node.blend_mode is not None else parent_blend
        shader = node.shader if node.shader is not None else parent_shader

        if not skip_submit:
            needs_node_submit = (
                node._has_render_submit_override or node._should_submit_custom_draw()
            )
            render_transform = node.world_transform_lerp()
            if canvas_reanchor is not None:
                render_transform = _reanchor_transform(
                    render_transform, canvas_reanchor[0], canvas_reanchor[1]
                )
            if parallax_offset is not None:
                render_transform = Transform2D(
                    position=(
                        render_transform.position[0] + parallax_offset[0],
                        render_transform.position[1] + parallax_offset[1],
                    ),
                    rotation=render_transform.rotation,
                    scale=render_transform.scale,
                )

            effective_layer = layer_offset + node.layer
            effective_pass = node.pass_name or pass_override or self.pass_name

            if not needs_node_submit:
                handled_fast = self._submit_fast_render_components(
                    node,
                    renderer,
                    render_transform,
                    resolved_scissor=resolved_scissor,
                    blend_mode=blend_mode,
                    shader=shader,
                    layer_offset=layer_offset,
                    effective_pass=effective_pass,
                    effective_screen_space=effective_screen_space,
                )
                if handled_fast:
                    context = None
                else:
                    context = self._context_for_node(
                        node,
                        renderer,
                        resolved_scissor=resolved_scissor,
                        blend_mode=blend_mode,
                        shader=shader,
                        render_transform=render_transform,
                        effective_layer=effective_layer,
                        effective_pass=effective_pass,
                        effective_screen_space=effective_screen_space,
                    )
                    node._render_components(renderer, context)
            else:
                context = self._context_for_node(
                    node,
                    renderer,
                    resolved_scissor=resolved_scissor,
                    blend_mode=blend_mode,
                    shader=shader,
                    render_transform=render_transform,
                    effective_layer=effective_layer,
                    effective_pass=effective_pass,
                    effective_screen_space=effective_screen_space,
                )
                node.render_submit(renderer, context)
                node._render_components(renderer, context)

            node._render_context = context
        else:
            node._render_context = None

        for child in node.children:
            self._traverse_render(
                child,
                renderer,
                parent_scissor=resolved_scissor,
                parent_blend=blend_mode,
                parent_shader=shader,
                view_rect=view_rect,
                screen_view_rect=screen_view_rect,
                candidates=candidates,
                layer_offset=layer_offset,
                pass_override=pass_override,
                force_screen_space=force_screen_space,
                canvas_reanchor=canvas_reanchor,
                parallax_offset=parallax_offset,
            )

    def _context_for_node(
        self,
        node: NodeUnit,
        renderer: Renderer,
        *,
        resolved_scissor: tuple[float, float, float, float] | None,
        blend_mode: BlendMode,
        shader,
        render_transform,
        effective_layer: int | None = None,
        effective_pass: str | None = None,
        effective_screen_space: bool | None = None,
    ):
        """Build the ``RenderContext`` for a node's render submit."""
        y_sort_origin = render_transform.position[1] if node.y_sort_enabled else 0.0
        return renderer.context_for_node(
            pass_name=(
                effective_pass
                if effective_pass is not None
                else (node.pass_name or self.pass_name)
            ),
            layer=node.layer if effective_layer is None else effective_layer,
            z=node.z_index,
            scissor=resolved_scissor,
            blend_mode=blend_mode,
            shader=shader,
            y_sort=node.y_sort_enabled,
            y_sort_origin=y_sort_origin,
            screen_space=(
                node.screen_space
                if effective_screen_space is None
                else effective_screen_space
            ),
            world_transform=node.transform.world,
            render_transform=render_transform,
        )

    def _submit_fast_render_components(
        self,
        node: NodeUnit,
        renderer: Renderer,
        render_transform,
        *,
        resolved_scissor: tuple[float, float, float, float] | None,
        blend_mode: BlendMode,
        shader,
        layer_offset: int = 0,
        effective_pass: str | None = None,
        effective_screen_space: bool | None = None,
    ) -> bool:
        """Submit a node's render components without allocating a RenderContext."""
        components = node.components
        if not components:
            return True

        for component in components.values():
            if component.is_destroyed or not component.enabled or not component.renders:
                continue
            if getattr(component, "render_submit_fast", None) is None:
                return False

        state_id = 0
        if (
            resolved_scissor is not None
            or blend_mode != BlendMode.ALPHA
            or shader is not None
        ):
            state_id = renderer.intern_state(
                scissor=resolved_scissor,
                blend_mode=blend_mode,
                shader=shader,
            )
        y_sort_origin = render_transform.position[1] if node.y_sort_enabled else 0.0
        pass_name = (
            effective_pass
            if effective_pass is not None
            else (node.pass_name or self.pass_name)
        )
        screen_space = (
            node.screen_space
            if effective_screen_space is None
            else effective_screen_space
        )

        for component in components.values():
            if component.is_destroyed or not component.enabled or not component.renders:
                continue
            submit_fast = getattr(component, "render_submit_fast", None)
            if submit_fast is None:
                return False
            if layer_offset != 0:
                orig_comp_layer = getattr(component, "layer", None)
                base_layer = (
                    orig_comp_layer if orig_comp_layer is not None else node.layer
                )
                orig_node_layer = node.layer
                try:
                    if orig_comp_layer is not None:
                        component.layer = base_layer + layer_offset  # type: ignore[attr-defined]
                    else:
                        node.layer = orig_node_layer + layer_offset
                    submit_fast(
                        renderer,
                        render_transform,
                        pass_name=pass_name,
                        state_id=state_id,
                        y_sort=node.y_sort_enabled,
                        y_sort_origin=y_sort_origin,
                        screen_space=screen_space,
                    )
                finally:
                    if orig_comp_layer is not None:
                        component.layer = orig_comp_layer  # type: ignore[attr-defined]
                    else:
                        node.layer = orig_node_layer
            else:
                submit_fast(
                    renderer,
                    render_transform,
                    pass_name=pass_name,
                    state_id=state_id,
                    y_sort=node.y_sort_enabled,
                    y_sort_origin=y_sort_origin,
                    screen_space=screen_space,
                )
        return True

    def _world_rect_to_screen(
        self, rect: tuple[float, float, float, float]
    ) -> tuple[float, float, float, float]:
        """Convert a rectangle from world coordinates to screen coordinates."""
        camera = self.active_camera
        if camera is None:
            return rect

        x, y, w, h = rect
        sx1, sy1 = camera.world_to_screen(x, y)
        sx2, sy2 = camera.world_to_screen(x + w, y + h)

        sw = abs(sx2 - sx1)
        sh = abs(sy2 - sy1)
        sx = min(sx1, sx2)
        sy = min(sy1, sy2)
        return (sx, sy, sw, sh)

    def sync_hierarchy_and_world_transforms(self) -> list:
        """Sync active/visible state and recompute world transforms."""
        self.root.active_tree = self.root.active
        self.root.visible_tree = self.root.visible

        stack: list[NodeUnit] = [self.root]
        while stack:
            unit = stack.pop()
            for child in reversed(unit.children):
                child.active_tree = unit.active_tree and child.active
                child.visible_tree = unit.visible_tree and child.visible
                stack.append(child)

        indices = self.transform_store.sync()
        if not indices:
            return []
        nodes = self.transform_store
        recomputed: list[NodeUnit] = []
        for i in indices:
            node = nodes._nodes[i]
            if node is not None:
                recomputed.append(node)
        return recomputed

    def _attach_subtree(self, unit: NodeUnit) -> None:
        """Register full subtree, then on_enter_tree preorder (sibling queries OK)."""
        subtree = list(unit.traverse_preorder())
        for node in subtree:
            if node.is_singleton:
                raise ValueError("NodeUnit cannot be singleton in SceneTree")

        gate = self.is_loaded and self._stepping and not self._loading

        for node in subtree:
            node._scene_tree = self
            node.units = self.scene_units
            if self.scene_units is not None:
                self.scene_units.register(node)
            self.transform_store.bind(node)
            if gate:
                node._skip_update = True
                self._spawn_gated.append(node)
            else:
                node._skip_update = False

        spatial = self.one_or_none("@SpatialIndex", scope="global")
        if spatial is not None:
            for node in subtree:
                spatial.attach(node)

        for node in subtree:
            node.on_enter_tree()
            for comp in list(node.components.values()):
                if comp.is_started and not comp.is_destroyed:
                    comp.on_enter_tree()

    def _detach_subtree(self, unit: NodeUnit) -> None:
        """Detach unit + descendants: exit_tree children-first, no destroy."""
        spatial = self.one_or_none("@SpatialIndex", scope="global")
        if spatial is not None:
            for node in unit.traverse_preorder():
                spatial.detach(node)
        for child in list(unit.children):
            self._detach_subtree(child)
        if self.scene_units is not None:
            self.scene_units.unregister(unit)

        self.transform_store.unbind(unit)
        for comp in list(unit.components.values()):
            if comp.is_started and not comp.is_destroyed:
                comp.on_exit_tree()
        unit.on_exit_tree()
        unit._scene_tree = None
        unit._skip_update = False
        unit._pending_removal = False
        unit.units = unit.global_units

    def _destroy_subtree(self, unit: NodeUnit) -> None:
        """Destroy unit + descendants (components, exit_tree, unbind)."""
        spatial = self.one_or_none("@SpatialIndex", scope="global")
        if spatial is not None:
            for node in unit.traverse_preorder():
                spatial.detach(node)
        for child in list(unit.children):
            self._destroy_subtree(child)

        unit.destroy_all_components()

        if unit.parent is not None:
            unit.parent.children.remove(unit)
            unit.parent = None

        if self.scene_units is not None:
            self.scene_units.unregister(unit=unit)

        self.transform_store.unbind(unit)
        unit.on_exit_tree()
        unit._scene_tree = None
        unit._skip_update = False
        unit._pending_removal = False
        unit.units = unit.global_units

    def _scene_registry(self) -> UnitRegistry | None:
        """Returns this scene's own registry for scene-scoped queries."""
        return self.scene_units

    def destroy(self) -> None:
        """Unload the tree before removing the scene from the global registry."""
        if self.is_loaded:
            self.unload()
        super().destroy()

    @property
    def is_traversing(self) -> bool:
        """Whether the scene tree is currently traversing update/draw."""
        return self._is_traversing

    @property
    def _defer_tree_ops(self) -> bool:
        """Whether tree operations (attach/detach/destroy) must be deferred."""
        return self._is_traversing or self._flushing

    def _begin_step(self) -> None:
        """Internal hook: open spawn gate and snapshot previous_world transforms."""
        if self._stepping:
            return
        self._stepping = True
        self.transform_store.snapshot_previous_world()

    def _end_step(self) -> None:
        """Internal hook: close the spawn-gate window."""
        if self._spawn_gated:
            self._clear_spawn_gates()
        self._stepping = False

    def _clear_spawn_gates(self) -> None:
        """Internal hook: open the spawn gate for every gated node."""
        for node in self._spawn_gated:
            node._skip_update = False
        self._spawn_gated.clear()

    def _enqueue_detach(self, parent: NodeUnit | None, child: NodeUnit) -> None:
        """Internal hook: enqueue detaching ``child`` from ``parent``."""
        if child._pending_removal:
            return
        self._mark_hidden(child)
        self._pending.append(("detach", child, parent))

    def _enqueue_destroy(self, unit: NodeUnit) -> None:
        """Internal hook: enqueue destroying ``unit`` at a later flush."""
        for i, (kind, u, parent) in enumerate(self._pending):
            if u is unit:
                if kind == "destroy":
                    return
                self._pending[i] = ("destroy", unit, parent)
                return
        self._mark_hidden(unit)
        self._pending.append(("destroy", unit, unit.parent))

    def _mark_hidden(self, unit: NodeUnit) -> None:
        """Internal hook: mark ``unit``'s subtree as hidden and unregister it."""
        for node in unit.traverse_preorder():
            node._pending_removal = True
            if self.scene_units is not None:
                self.scene_units.unregister(node)

    def _flush_pending(self) -> None:
        """Internal hook: flush pending detach/destroy ops at phase end."""
        if not self._pending:
            return
        self._flushing = True
        try:
            for _ in range(16):
                if not self._pending:
                    break
                batch = self._pending
                self._pending = []
                for kind, unit, parent in batch:
                    if kind == "destroy":
                        unit._pending_removal = False
                        if unit._scene_tree is not None:
                            self._destroy_subtree(unit)
                        else:
                            unit.destroy_all_components()
                    else:
                        if unit.parent is not parent:
                            unit._pending_removal = False
                            continue
                        if parent is not None:
                            parent.children.remove(unit)
                        unit.parent = None
                        self._detach_subtree(unit)
            else:
                if self._pending:
                    logger.error(
                        "Pending tree ops flush stalled (%d left); clearing",
                        len(self._pending),
                    )
                    self._pending.clear()
        finally:
            self._flushing = False

    def set_registry(self, registry: UnitRegistry | None) -> None:
        """Set the registry for this scene tree and every unit in it."""
        if registry is self.scene_units:
            return

        if self.scene_units is not None:
            for unit in self.root.traverse_preorder():
                self.scene_units.unregister(unit)

        self.scene_units = registry
        self.units = registry

        for unit in self.root.traverse_preorder():
            unit.units = registry if registry is not None else unit.global_units

        if self.scene_units is None:
            return

        for unit in self.root.traverse_preorder():
            self.scene_units.register(unit)

    def on_load(self) -> None:
        pass

    def on_unload(self) -> None:
        pass

    def load(self) -> None:
        if self.is_loaded:
            return
        if self.scene_units is None:
            self.set_registry(UnitRegistry())
        self.is_loaded = True
        self._loading = True
        try:
            self.on_load()
            self._attach_subtree(self.root)
            self.root._call_on_ready()
        finally:
            self._loading = False

    def unload(self) -> None:
        if not self.is_loaded:
            return

        self.on_unload()

        self.transform_store.begin_suppress_topo()
        try:
            self._destroy_subtree(self.root)
        finally:
            self.transform_store.end_suppress_topo()

        self._pending.clear()
        self._spawn_gated.clear()
        self._visibility_notifiers.clear()
        self.active_camera = None
        self._stepping = False

        self.set_registry(None)

        self.transform_store = TransformStore()
        self.root = NodeUnit(name="Root", tags={"root"})
        self.is_loaded = False

    def update(self, dt: float) -> None:
        """Override for scene-level update logic."""
        pass
