"""Tilemap world-space rendering and overlay helpers extracted from ``map_canvas``."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import pyray as pr

import plyunit
from scripts.core.models.map_document import (
    ChunkModel,
    MapDocument,
    layer_sort_key,
    rect_cells,
)
from scripts.editor_nodes.map_chunk_cache import (
    TierName,
    compute_layer_order_and_tiers,
)
from scripts.services.map_io_service import (
    tile_dest_rect,
)

if TYPE_CHECKING:
    from scripts.editor_nodes.map_canvas import MapCanvas

logger = logging.getLogger(__name__)

_SOLID_COL = (34, 211, 238, 220)
_SOLID_FILL = (34, 211, 238, 48)
_ONEWAY_COL = (245, 158, 11, 230)
_ONEWAY_FILL = (245, 158, 11, 56)
_BAKED_COL = (16, 185, 129, 220)
_BAKED_FILL = (16, 185, 129, 52)
_OBJ_COL = (148, 163, 184, 240)
_OBJ_SEL_COL = (34, 197, 94, 255)
_MARQUEE_COL = (56, 189, 248, 230)
_MARQUEE_FILL = (56, 189, 248, 45)


def _draw_map(mc: MapCanvas, draw_canvas: plyunit.Canvas2D) -> None:
    _ = draw_canvas
    doc = mc.document
    if mc.camera is None or doc is None:
        return
    pr.rl_set_texture(0)
    tw = max(1, doc.settings.tile_size[0])
    th = max(1, doc.settings.tile_size[1])
    cs = max(1, doc.settings.chunk_size)
    px_w = cs * tw
    px_h = cs * th

    # Subtle map background bounds fill
    bg = doc.settings.background_color
    bx, by, bw, bh = doc.map_world_bounds()
    pr.draw_rectangle(
        round(bx),
        round(by),
        max(1, round(bw)),
        max(1, round(bh)),
        pr.Color(bg[0], bg[1], bg[2], bg[3]),
    )

    # Resolve tileset textures and overhang once per frame.
    assets_gen = mc._assets_generation()
    gid_textures, gid_oversized, overhang = mc._resolve_frame_textures(
        doc, tw, th, assets_gen
    )
    # Invalidate any stale RTs without touching begin_texture_mode / unload here.
    mc.chunk_cache.sync(doc, assets_generation=assets_gen, defer_unload=True)

    # O(visible) integer chunk culling using math.floor
    view_rect = mc.camera.get_view_rect()
    visible_pairs = mc._collect_visible_chunks(doc, view_rect, px_w, px_h, overhang)
    visible_chunks = [chunk for _ck, chunk in visible_pairs]

    origin = pr.Vector2(0.0, 0.0)
    white = pr.Color(255, 255, 255, 255)
    has_oversized = overhang[0] > 0.0 or overhang[1] > 0.0
    if mc.chunk_cache.mode == "per_layer":
        _draw_layers_per_layer_mode(
            mc,
            doc,
            visible_pairs,
            tw,
            th,
            cs,
            px_w,
            px_h,
            gid_textures=gid_textures,
            gid_oversized=gid_oversized,
            has_oversized=has_oversized,
            origin=origin,
        )
    else:
        _draw_layers_three_tier_mode(
            mc,
            doc,
            visible_pairs,
            tw,
            th,
            cs,
            px_w,
            px_h,
            gid_textures=gid_textures,
            gid_oversized=gid_oversized,
            has_oversized=has_oversized,
            origin=origin,
            white=white,
        )

    view_size = (
        (mc._viewport.viewport.width, mc._viewport.viewport.height)
        if mc._viewport is not None
        else (640.0, 400.0)
    )
    mc.grid.draw(mc.camera, view_size)

    zoom = max(0.001, mc.camera.effective_zoom())
    thickness = max(0.15, 1.3 / zoom)
    toggles = mc._grid_toggles()

    if toggles is not None and toggles.collision:
        _draw_collision_overlay(mc, doc, visible_chunks, tw, th, cs, thickness)
    if toggles is None or toggles.objects:
        _draw_objects_overlay(mc, doc, zoom, thickness, view_rect=view_rect)

    _draw_tool_preview(mc, doc, tw, th, thickness, gid_textures=gid_textures)
    mc._frame_tex_cache = None


def _draw_rt_quad(
    mc: MapCanvas,
    rt: Any,
    world_x: int,
    world_y: int,
    px_w: int,
    px_h: int,
    tint: pr.Color,
    origin: pr.Vector2,
) -> None:
    tex = rt.texture
    tw_rt = float(tex.width)
    th_rt = float(tex.height)
    pr.draw_texture_pro(
        tex,
        pr.Rectangle(0.0, th_rt, tw_rt, -th_rt),
        pr.Rectangle(float(world_x), float(world_y), float(px_w), float(px_h)),
        origin,
        0.0,
        tint,
    )


def _draw_chunk_layer_tiles(
    mc: MapCanvas,
    arr: list[int],
    world_x: int,
    world_y: int,
    tw: int,
    th: int,
    cs: int,
    tint: pr.Color,
    *,
    gid_textures: dict[int, Any],
    gid_oversized: dict[int, bool],
    origin: pr.Vector2,
    oversized_mode: str = "all",
) -> None:
    placeholder: Any = None
    ph_checked = False
    ts = (tw, th)
    draw_tex_pro = pr.draw_texture_pro
    rect_cls = pr.Rectangle
    oversized_only = oversized_mode == "oversized_only"
    normal_only = oversized_mode == "normal_only"

    for idx, gid in enumerate(arr):
        if gid == 0:
            continue
        is_over = gid_oversized.get(gid, False)
        if oversized_only and not is_over:
            continue
        if normal_only and is_over:
            continue
        col = idx % cs
        row = idx // cs
        tex = gid_textures.get(gid)
        if tex is not None:
            sx, sy, sw, sh = tex.source_rect
            dx, dy, dw, dh = tile_dest_rect(col, row, ts, sw, sh)
            draw_tex_pro(
                tex.raw_texture,  # pyrefly: ignore [bad-argument-type]
                rect_cls(float(sx), float(sy), float(sw), float(sh)),
                rect_cls(
                    float(world_x + dx),
                    float(world_y + dy),
                    float(dw),
                    float(dh),
                ),
                origin,
                0.0,
                tint,
            )
            continue
        if oversized_only:
            continue
        if not ph_checked:
            placeholder = mc.chunk_cache.get_placeholder_texture()
            ph_checked = True
        if placeholder is not None:
            draw_tex_pro(
                placeholder,
                rect_cls(
                    0.0,
                    0.0,
                    float(placeholder.width),
                    float(placeholder.height),
                ),
                rect_cls(
                    float(world_x + col * tw),
                    float(world_y + row * th),
                    float(tw),
                    float(th),
                ),
                origin,
                0.0,
                tint,
            )


def _draw_ysort_layer(
    mc: MapCanvas,
    layer_id: str,
    visible_pairs: list[tuple[str, ChunkModel]],
    tw: int,
    th: int,
    cs: int,
    px_w: int,
    px_h: int,
    tint: pr.Color,
    *,
    gid_textures: dict[int, Any],
    origin: pr.Vector2,
) -> None:
    ts = (tw, th)
    # Collect visible tiles and sort by bottom-row Y (matching TileMapNode).
    items: list[tuple[int, int, int, int, int, int, int]] = []
    for _ck, chunk in visible_pairs:
        arr = chunk.layers.get(layer_id)
        if not arr:
            continue
        world_x = chunk.chunk_x * px_w
        world_y = chunk.chunk_y * px_h
        for idx, gid in enumerate(arr):
            if gid == 0:
                continue
            col = idx % cs
            row = idx // cs
            sort_y = world_y + row * th
            items.append((
                sort_y,
                world_x + col * tw,
                world_x,
                world_y,
                col,
                row,
                gid,
            ))

    if not items:
        return
    items.sort(key=lambda t: (t[0], t[1]))

    placeholder: Any = None
    ph_checked = False
    draw_tex_pro = pr.draw_texture_pro
    rect_cls = pr.Rectangle

    for _sort_y, _sx_key, world_x, world_y, col, row, gid in items:
        tex = gid_textures.get(gid)
        if tex is not None:
            sx, sy, sw, sh = tex.source_rect
            dx, dy, dw, dh = tile_dest_rect(col, row, ts, sw, sh)
            draw_tex_pro(
                tex.raw_texture,  # pyrefly: ignore [bad-argument-type]
                rect_cls(float(sx), float(sy), float(sw), float(sh)),
                rect_cls(
                    float(world_x + dx),
                    float(world_y + dy),
                    float(dw),
                    float(dh),
                ),
                origin,
                0.0,
                tint,
            )
            continue
        if not ph_checked:
            placeholder = mc.chunk_cache.get_placeholder_texture()
            ph_checked = True
        if placeholder is not None:
            draw_tex_pro(
                placeholder,
                rect_cls(
                    0.0,
                    0.0,
                    float(placeholder.width),
                    float(placeholder.height),
                ),
                rect_cls(
                    float(world_x + col * tw),
                    float(world_y + row * th),
                    float(tw),
                    float(th),
                ),
                origin,
                0.0,
                tint,
            )


def _draw_layers_per_layer_mode(
    mc: MapCanvas,
    doc: MapDocument,
    visible_pairs: list[tuple[str, ChunkModel]],
    tw: int,
    th: int,
    cs: int,
    px_w: int,
    px_h: int,
    *,
    gid_textures: dict[int, Any],
    gid_oversized: dict[int, bool],
    has_oversized: bool,
    origin: pr.Vector2,
) -> None:
    ordered = sorted(
        doc.layers.keys(),
        key=lambda lid: (doc.layers[lid].z_offset, *layer_sort_key(lid)),
    )
    cache = mc.chunk_cache
    fallback_mode = "normal_only" if has_oversized else "all"
    for layer_id in ordered:
        meta = doc.layers[layer_id]
        if not meta.visible:
            continue
        alpha = round(max(0.0, min(1.0, meta.opacity)) * 255.0)
        if alpha <= 0:
            continue
        tint = pr.Color(255, 255, 255, alpha)
        if meta.y_sort_enabled:
            _draw_ysort_layer(
                mc,
                layer_id,
                visible_pairs,
                tw,
                th,
                cs,
                px_w,
                px_h,
                tint,
                gid_textures=gid_textures,
                origin=origin,
            )
            continue
        oversized_chunks: list[tuple[int, int, list[int]]] = []
        for ck, chunk in visible_pairs:
            arr = chunk.layers.get(layer_id)
            if not arr:
                continue
            world_x = chunk.chunk_x * px_w
            world_y = chunk.chunk_y * px_h
            rt = cache.get_rt((ck, layer_id))
            if rt is not None:
                _draw_rt_quad(mc, rt, world_x, world_y, px_w, px_h, tint, origin)
            else:
                _draw_chunk_layer_tiles(
                    mc,
                    arr,
                    world_x,
                    world_y,
                    tw,
                    th,
                    cs,
                    tint,
                    gid_textures=gid_textures,
                    gid_oversized=gid_oversized,
                    origin=origin,
                    oversized_mode=fallback_mode,
                )
            if has_oversized:
                oversized_chunks.append((world_x, world_y, arr))
        # Pass 2: draw oversized tiles after all chunk RTs so neighbor RTs
        # never overwrite overhanging tiles extending right or upward.
        for world_x, world_y, arr in oversized_chunks:
            _draw_chunk_layer_tiles(
                mc,
                arr,
                world_x,
                world_y,
                tw,
                th,
                cs,
                tint,
                gid_textures=gid_textures,
                gid_oversized=gid_oversized,
                origin=origin,
                oversized_mode="oversized_only",
            )


def _draw_tier(
    mc: MapCanvas,
    doc: MapDocument,
    tier: TierName,
    tier_layers: tuple[str, ...],
    visible_pairs: list[tuple[str, ChunkModel]],
    tw: int,
    th: int,
    cs: int,
    px_w: int,
    px_h: int,
    *,
    gid_textures: dict[int, Any],
    gid_oversized: dict[int, bool],
    has_oversized: bool,
    origin: pr.Vector2,
    rt_tint: pr.Color,
) -> None:
    if not tier_layers:
        return
    cache = mc.chunk_cache
    layer_tints: dict[str, pr.Color] = {}
    for lid in tier_layers:
        alpha = round(max(0.0, min(1.0, doc.layers[lid].opacity)) * 255.0)
        if alpha > 0:
            layer_tints[lid] = (
                rt_tint if tier == "active" else pr.Color(255, 255, 255, alpha)
            )
    fallback_mode = "normal_only" if has_oversized else "all"
    oversized_chunks: list[tuple[int, int, ChunkModel]] = []
    for ck, chunk in visible_pairs:
        if not any(lid in chunk.layers for lid in tier_layers):
            continue
        world_x = chunk.chunk_x * px_w
        world_y = chunk.chunk_y * px_h
        rt = cache.get_rt((ck, tier))
        if rt is not None:
            _draw_rt_quad(mc, rt, world_x, world_y, px_w, px_h, rt_tint, origin)
        else:
            for lid in tier_layers:
                arr = chunk.layers.get(lid)
                tint = layer_tints.get(lid)
                if arr and tint is not None:
                    _draw_chunk_layer_tiles(
                        mc,
                        arr,
                        world_x,
                        world_y,
                        tw,
                        th,
                        cs,
                        tint,
                        gid_textures=gid_textures,
                        gid_oversized=gid_oversized,
                        origin=origin,
                        oversized_mode=fallback_mode,
                    )
        if has_oversized:
            oversized_chunks.append((world_x, world_y, chunk))
    # Pass 2: draw oversized tiles after all chunk RTs in this tier so
    # neighbor RTs never overwrite overhanging tiles.
    for world_x, world_y, chunk in oversized_chunks:
        for lid in tier_layers:
            arr = chunk.layers.get(lid)
            tint = layer_tints.get(lid)
            if arr and tint is not None:
                _draw_chunk_layer_tiles(
                    mc,
                    arr,
                    world_x,
                    world_y,
                    tw,
                    th,
                    cs,
                    tint,
                    gid_textures=gid_textures,
                    gid_oversized=gid_oversized,
                    origin=origin,
                    oversized_mode="oversized_only",
                )


def _draw_ysort_list(
    mc: MapCanvas,
    doc: MapDocument,
    layer_ids: tuple[str, ...],
    visible_pairs: list[tuple[str, ChunkModel]],
    tw: int,
    th: int,
    cs: int,
    px_w: int,
    px_h: int,
    *,
    gid_textures: dict[int, Any],
    origin: pr.Vector2,
) -> None:
    for lid in layer_ids:
        alpha = round(max(0.0, min(1.0, doc.layers[lid].opacity)) * 255.0)
        if alpha > 0:
            _draw_ysort_layer(
                mc,
                lid,
                visible_pairs,
                tw,
                th,
                cs,
                px_w,
                px_h,
                pr.Color(255, 255, 255, alpha),
                gid_textures=gid_textures,
                origin=origin,
            )


def _draw_layers_three_tier_mode(
    mc: MapCanvas,
    doc: MapDocument,
    visible_pairs: list[tuple[str, ChunkModel]],
    tw: int,
    th: int,
    cs: int,
    px_w: int,
    px_h: int,
    *,
    gid_textures: dict[int, Any],
    gid_oversized: dict[int, bool],
    has_oversized: bool,
    origin: pr.Vector2,
    white: pr.Color,
) -> None:
    plan = mc.chunk_cache.tier_plan or compute_layer_order_and_tiers(doc)
    _draw_ysort_list(
        mc,
        doc,
        plan.below_ysort_before,
        visible_pairs,
        tw,
        th,
        cs,
        px_w,
        px_h,
        gid_textures=gid_textures,
        origin=origin,
    )
    _draw_tier(
        mc,
        doc,
        "below",
        plan.below_layers,
        visible_pairs,
        tw,
        th,
        cs,
        px_w,
        px_h,
        gid_textures=gid_textures,
        gid_oversized=gid_oversized,
        has_oversized=has_oversized,
        origin=origin,
        rt_tint=white,
    )
    _draw_ysort_list(
        mc,
        doc,
        plan.below_ysort_after,
        visible_pairs,
        tw,
        th,
        cs,
        px_w,
        px_h,
        gid_textures=gid_textures,
        origin=origin,
    )

    if plan.active_id:
        active_meta = doc.layers[plan.active_id]
        active_alpha = round(max(0.0, min(1.0, active_meta.opacity)) * 255.0)
        if active_meta.visible and active_alpha > 0:
            active_tint = (
                white if active_alpha == 255 else pr.Color(255, 255, 255, active_alpha)
            )
            if plan.active_ysort:
                _draw_ysort_layer(
                    mc,
                    plan.active_id,
                    visible_pairs,
                    tw,
                    th,
                    cs,
                    px_w,
                    px_h,
                    active_tint,
                    gid_textures=gid_textures,
                    origin=origin,
                )
            else:
                _draw_tier(
                    mc,
                    doc,
                    "active",
                    plan.active_layers,
                    visible_pairs,
                    tw,
                    th,
                    cs,
                    px_w,
                    px_h,
                    gid_textures=gid_textures,
                    gid_oversized=gid_oversized,
                    has_oversized=has_oversized,
                    origin=origin,
                    rt_tint=active_tint,
                )

    _draw_ysort_list(
        mc,
        doc,
        plan.above_ysort_before,
        visible_pairs,
        tw,
        th,
        cs,
        px_w,
        px_h,
        gid_textures=gid_textures,
        origin=origin,
    )
    _draw_tier(
        mc,
        doc,
        "above",
        plan.above_layers,
        visible_pairs,
        tw,
        th,
        cs,
        px_w,
        px_h,
        gid_textures=gid_textures,
        gid_oversized=gid_oversized,
        has_oversized=has_oversized,
        origin=origin,
        rt_tint=white,
    )
    _draw_ysort_list(
        mc,
        doc,
        plan.above_ysort_after,
        visible_pairs,
        tw,
        th,
        cs,
        px_w,
        px_h,
        gid_textures=gid_textures,
        origin=origin,
    )


def _draw_tile(
    mc: MapCanvas,
    doc: MapDocument,
    gid: int,
    chunk_wx: int,
    chunk_wy: int,
    col: int,
    row: int,
    tw: int,
    th: int,
    tint: pr.Color,
    *,
    gid_textures: dict[int, Any] | None = None,
) -> None:
    tex: Any = None
    if gid_textures is not None:
        tex = gid_textures.get(gid)
    else:
        entry = doc.tilesets.get(gid)
        if entry is not None and mc.assets is not None:
            tex = mc.assets.try_get_asset(entry.asset_id)

    if tex is not None:
        sx, sy, sw, sh = tex.source_rect
        dx, dy, dw, dh = tile_dest_rect(col, row, (tw, th), sw, sh)
        pr.draw_texture_pro(
            tex.raw_texture,  # pyrefly: ignore [bad-argument-type]
            pr.Rectangle(float(sx), float(sy), float(sw), float(sh)),
            pr.Rectangle(
                float(chunk_wx + dx),
                float(chunk_wy + dy),
                float(dw),
                float(dh),
            ),
            pr.Vector2(0.0, 0.0),
            0.0,
            tint,
        )
        return

    # Single lazily-created placeholder texture so batching is preserved.
    placeholder = mc.chunk_cache.get_placeholder_texture()
    if placeholder is not None:
        pr.draw_texture_pro(
            placeholder,
            pr.Rectangle(
                0.0,
                0.0,
                float(placeholder.width),
                float(placeholder.height),
            ),
            pr.Rectangle(
                float(chunk_wx + col * tw),
                float(chunk_wy + row * th),
                float(tw),
                float(th),
            ),
            pr.Vector2(0.0, 0.0),
            0.0,
            tint,
        )


def _draw_collision_overlay(
    mc: MapCanvas,
    doc: MapDocument,
    visible_chunks: list[Any],
    tw: int,
    th: int,
    cs: int,
    thickness: float,
) -> None:
    for chunk in visible_chunks:
        px_w = chunk.chunk_x * cs * tw
        px_h = chunk.chunk_y * cs * th
        baked_layers: set[str] = set()

        # Prefer merged baked physics outlines (skip inner per-tile boxes)
        for layer_id, baked_chunk in chunk.baked_physics.items():
            meta = doc.layers.get(layer_id)
            if meta is not None and (not meta.visible or not meta.physics_enabled):
                baked_layers.add(layer_id)
                continue
            bodies = baked_chunk.get("bodies", [])
            if not bodies:
                continue
            baked_layers.add(layer_id)
            for body in bodies:
                shape = body.get("shape")
                wpos = body.get("world_pos", (0.0, 0.0))
                if isinstance(shape, dict):
                    _draw_shape(
                        mc,
                        shape,
                        float(wpos[0]),
                        float(wpos[1]),
                        is_one_way=bool(body.get("is_one_way", False)),
                        thickness=thickness * 1.3,
                        baked=True,
                    )

        # Fallback to per-tile physics outlines only for unbaked layers
        for layer_id, arr in chunk.layers.items():
            if layer_id in baked_layers:
                continue
            meta = doc.layers.get(layer_id)
            if meta is not None and (not meta.visible or not meta.physics_enabled):
                continue
            for idx, gid in enumerate(arr):
                if gid == 0:
                    continue
                entry = doc.tilesets.get(gid)
                if entry is None or entry.physics is None:
                    continue
                col = idx % cs
                row = idx // cs
                wx = float(px_w + col * tw)
                wy = float(px_h + row * th)
                _draw_shape(
                    mc,
                    entry.physics.shape,
                    wx,
                    wy,
                    is_one_way=entry.physics.is_one_way,
                    thickness=thickness,
                    baked=False,
                )


def _draw_shape(
    _mc: MapCanvas,
    shape: dict[str, Any],
    wx: float,
    wy: float,
    *,
    is_one_way: bool,
    thickness: float,
    baked: bool,
) -> None:
    line_col = pr.Color(
        *(_ONEWAY_COL if is_one_way else (_BAKED_COL if baked else _SOLID_COL))
    )
    fill_col = pr.Color(
        *(_ONEWAY_FILL if is_one_way else (_BAKED_FILL if baked else _SOLID_FILL))
    )
    kind = shape.get("kind")
    if kind == "box":
        ox, oy = shape.get("offset", (0.0, 0.0))
        sw, sh = shape.get("size", (16.0, 16.0))
        rect = pr.Rectangle(wx + float(ox), wy + float(oy), float(sw), float(sh))
        pr.draw_rectangle_rec(rect, fill_col)
        pr.draw_rectangle_lines_ex(rect, thickness, line_col)
    elif kind == "circle":
        ox, oy = shape.get("offset", (8.0, 8.0))
        rad = float(shape.get("radius", 4.0))
        cx, cy = wx + float(ox), wy + float(oy)
        pr.draw_circle(round(cx), round(cy), rad, fill_col)
        pr.draw_circle_lines(round(cx), round(cy), rad, line_col)
    elif kind == "polygon":
        verts = shape.get("vertices", [])
        if len(verts) >= 3:
            for i in range(len(verts)):
                a = verts[i]
                b = verts[(i + 1) % len(verts)]
                pr.draw_line_ex(
                    pr.Vector2(wx + float(a[0]), wy + float(a[1])),
                    pr.Vector2(wx + float(b[0]), wy + float(b[1])),
                    thickness,
                    line_col,
                )


def _draw_objects_overlay(
    mc: MapCanvas,
    doc: MapDocument,
    zoom: float,
    thickness: float,
    *,
    view_rect: tuple[float, float, float, float] | None = None,
) -> None:
    radius = max(3.0, 5.5 / zoom)
    font_size = max(8, round(11 / max(0.5, zoom)))
    left = top = right = bottom = 0.0
    offscreen_left_margin = offscreen_right_margin = margin_y = 0.0
    if view_rect is not None:
        left, top, right, bottom = view_rect
        # Generous margins so right-extending labels (offscreen left) and
        # circles (offscreen right) never pop at viewport edges.
        offscreen_left_margin = max(160.0, radius * 4.0 + font_size * 12.0)
        offscreen_right_margin = max(48.0, radius * 4.0)
        margin_y = max(48.0, radius * 4.0 + font_size * 2.0)
    selected_set = set(doc.selected_object_indices)
    sel_col = pr.Color(*_OBJ_SEL_COL)
    sel_fill = pr.Color(sel_col.r, sel_col.g, sel_col.b, 140)
    obj_col = pr.Color(*_OBJ_COL)
    obj_fill = pr.Color(obj_col.r, obj_col.g, obj_col.b, 140)
    for idx, obj in enumerate(doc.objects):
        x, y = float(obj.world_x), float(obj.world_y)
        if view_rect is not None and (
            x < left - offscreen_left_margin
            or x > right + offscreen_right_margin
            or y < top - margin_y
            or y > bottom + margin_y
        ):
            continue
        is_sel = idx in selected_set
        col = sel_col if is_sel else obj_col
        fill = sel_fill if is_sel else obj_fill
        pr.draw_circle(round(x), round(y), radius * 0.65, fill)
        pr.draw_circle_lines(round(x), round(y), radius, col)
        if is_sel:
            pr.draw_circle_lines(round(x), round(y), radius + thickness * 2.0, col)
        pr.draw_text(
            obj.type,
            round(x + radius + 3.0),
            round(y - font_size * 0.5),
            font_size,
            col,
        )


def _draw_texture_ghost(
    mc: MapCanvas,
    tex: Any,
    gx: int,
    gy: int,
    tw: int,
    th: int,
    tint: pr.Color,
) -> None:
    if tex is not None:
        sx, sy, sw, sh = tex.source_rect
        dx, dy, dw, dh = tile_dest_rect(gx, gy, (tw, th), sw, sh)
        pr.draw_texture_pro(
            tex.raw_texture,  # pyrefly: ignore [bad-argument-type]
            pr.Rectangle(float(sx), float(sy), float(sw), float(sh)),
            pr.Rectangle(float(dx), float(dy), float(dw), float(dh)),
            pr.Vector2(0.0, 0.0),
            0.0,
            tint,
        )
        return
    placeholder = mc.chunk_cache.get_placeholder_texture()
    if placeholder is not None:
        pr.draw_texture_pro(
            placeholder,
            pr.Rectangle(
                0.0,
                0.0,
                float(placeholder.width),
                float(placeholder.height),
            ),
            pr.Rectangle(float(gx * tw), float(gy * th), float(tw), float(th)),
            pr.Vector2(0.0, 0.0),
            0.0,
            tint,
        )


def _draw_tool_preview(
    mc: MapCanvas,
    doc: MapDocument,
    tw: int,
    th: int,
    thickness: float,
    *,
    gid_textures: dict[int, Any] | None = None,
) -> None:
    if doc.selected_tiles_rect is not None:
        sx, sy, sw, sh = doc.selected_tiles_rect
        rect = pr.Rectangle(
            float(sx * tw), float(sy * th), float(sw * tw), float(sh * th)
        )
        pr.draw_rectangle_rec(rect, pr.Color(*_MARQUEE_FILL))
        pr.draw_rectangle_lines_ex(rect, thickness * 1.4, pr.Color(*_MARQUEE_COL))

    pending_tex: Any = None
    if doc.pending_asset_id and mc.assets is not None:
        pending_tex = mc.assets.try_get_asset(doc.pending_asset_id)

    ghost_tint = pr.Color(255, 255, 255, 140)
    if doc.pending_asset_id and mc._pending_stroke_cells:
        for pgx, pgy in mc._pending_stroke_cells:
            _draw_texture_ghost(mc, pending_tex, pgx, pgy, tw, th, ghost_tint)

    cell = mc.hovered_cell
    if cell is None or mc.imgui_wants_mouse:
        return
    tool = mc.active_tool
    if tool == "rect" and mc._rect_start is not None:
        x0 = min(mc._rect_start[0], cell[0])
        y0 = min(mc._rect_start[1], cell[1])
        w = abs(cell[0] - mc._rect_start[0]) + 1
        h = abs(cell[1] - mc._rect_start[1]) + 1
        if doc.pending_asset_id and w * h <= 256:
            for pgx, pgy in rect_cells(x0, y0, x0 + w - 1, y0 + h - 1):
                _draw_texture_ghost(mc, pending_tex, pgx, pgy, tw, th, ghost_tint)
        pr.draw_rectangle_lines_ex(
            pr.Rectangle(float(x0 * tw), float(y0 * th), float(w * tw), float(h * th)),
            thickness * 1.5,
            pr.Color(245, 158, 11, 255)
            if doc.pending_asset_id
            else pr.Color(56, 189, 248, 255),
        )
    elif tool == "select_tiles" and mc._marquee_start is not None:
        x0 = min(mc._marquee_start[0], cell[0])
        y0 = min(mc._marquee_start[1], cell[1])
        w = abs(cell[0] - mc._marquee_start[0]) + 1
        h = abs(cell[1] - mc._marquee_start[1]) + 1
        rect = pr.Rectangle(
            float(x0 * tw), float(y0 * th), float(w * tw), float(h * th)
        )
        pr.draw_rectangle_rec(rect, pr.Color(*_MARQUEE_FILL))
        pr.draw_rectangle_lines_ex(rect, thickness * 1.4, pr.Color(*_MARQUEE_COL))
    elif tool in ("paint", "erase", "fill", "rect", "eyedropper"):
        gx, gy = cell
        if tool in ("paint", "fill", "rect") and doc.pending_asset_id:
            _draw_texture_ghost(mc, pending_tex, gx, gy, tw, th, ghost_tint)
        elif tool == "paint" and doc.active_gid > 0:
            _draw_tile(
                mc,
                doc,
                doc.active_gid,
                0,
                0,
                gx,
                gy,
                tw,
                th,
                ghost_tint,
                gid_textures=gid_textures,
            )
        if tool == "erase":
            outline = pr.Color(239, 68, 68, 220)
        elif doc.pending_asset_id and tool in ("paint", "fill", "rect"):
            outline = pr.Color(245, 158, 11, 220)
        else:
            outline = pr.Color(56, 189, 248, 220)
        pr.draw_rectangle_lines_ex(
            pr.Rectangle(float(gx * tw), float(gy * th), float(tw), float(th)),
            thickness * 1.2,
            outline,
        )
