"""Tile physics, pending tile, and object property editors for ``MapInspectorPanel``."""

from __future__ import annotations

import copy
import json
import logging
from typing import TYPE_CHECKING, Any

from imgui_bundle import imgui

from scripts.core.commands.map_commands import (
    ClearEmptyChunksCommand,
    SetTilePhysicsCommand,
    UpdateObjectCommand,
)
from scripts.core.models.map_document import (
    MapDocument,
    TilePhysicsModel,
    default_box_shape,
)
from scripts.core.models.ui import StatusType
from scripts.ui import widgets
from scripts.ui.framework import icons, text_utils, theme
from scripts.ui.modals.asset_picker import compute_texture_uvs
from scripts.ui.panels.map_assets import register_asset_to_tileset
from scripts.ui.widgets.physics_shape_editor import shape_for_kind

if TYPE_CHECKING:
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService
    from scripts.ui.panels.map_inspector import MapInspectorPanel

logger = logging.getLogger(__name__)

_SHAPE_KINDS = ("box", "circle", "polygon")
_PROP_TYPES = ("str", "int", "float", "bool", "json")
_AUTO_CLEAR_TOOLTIP = (
    "Per-project setting saved in project.json.\n"
    "When enabled, chunks where every layer has no non-zero "
    "tiles are omitted when saving map JSON.\n"
    "In-memory chunks stay intact during editing so undo "
    "remains predictable."
)
_CLEAR_CHUNKS_TOOLTIP = (
    "Remove all chunks where every layer has only empty tiles "
    "(GID 0). Undoable with Ctrl+Z."
)


def draw_auto_clear_empty_chunks_toggle(
    project: ProjectService,
    *,
    id_suffix: str,
    label: str | None = None,
) -> None:
    """Draw the per-project empty-chunk auto-clear toggle and persist changes."""
    auto_clear = project.project.auto_clear_empty_chunks
    text = label if label is not None else "Auto-clear empty chunks"
    changed, new_val = imgui.checkbox(
        f"{text}##{id_suffix}",
        auto_clear,
    )
    text_utils.set_tooltip(_AUTO_CLEAR_TOOLTIP)
    if not changed:
        return
    prev_val = project.project.auto_clear_empty_chunks
    project.project.auto_clear_empty_chunks = new_val
    if project.project_active and not project.save_project_config():
        project.project.auto_clear_empty_chunks = prev_val
        msg = "Failed to save auto-clear setting to project.json."
        logger.warning(msg)
        project.ui.set_status(msg, StatusType.ERROR)
        return
    logger.info("Set project auto_clear_empty_chunks=%s", new_val)
    state = "ON" if new_val else "OFF"
    project.ui.set_status(f"Auto-clear empty chunks: {state}", StatusType.INFO)


def draw_clear_empty_chunks_button(
    doc: MapDocument,
    *,
    project: ProjectService | None,
    history: HistoryService | None,
    id_suffix: str,
    label: str | None = None,
) -> None:
    """Draw the undoable manual button to clear all completely empty chunks."""
    empty_count = doc.empty_chunk_count()
    disabled = empty_count == 0 or history is None
    text = (
        label
        if label is not None
        else f"{icons.DELETE}  Clear Empty Chunks ({empty_count})"
    )
    with theme.disabled(disabled):
        clicked = widgets.button(
            f"{text}##{id_suffix}",
            size=imgui.ImVec2(-1.0, 0.0),
            tooltip=_CLEAR_CHUNKS_TOOLTIP,
        )
    if clicked and history is not None:
        cmd = ClearEmptyChunksCommand(doc=doc)
        history.execute(cmd)
        msg = f"Cleared {cmd.cleared_count} empty chunk(s)."
        logger.info(msg)
        if project is not None:
            project.ui.set_status(msg, StatusType.INFO)


def _prop_type_name(val: object) -> str:
    if isinstance(val, bool):
        return "bool"
    if isinstance(val, int):
        return "int"
    if isinstance(val, float):
        return "float"
    if isinstance(val, str):
        return "str"
    return "json"


def _default_for_type(kind: str) -> object:
    if kind == "int":
        return 0
    if kind == "float":
        return 0.0
    if kind == "bool":
        return False
    if kind == "json":
        return {}
    return ""


def _draw_tile_physics_section(panel: MapInspectorPanel, doc: MapDocument) -> None:
    entry = doc.tilesets.get(doc.active_gid)
    if entry is None:
        _draw_pending_tile_section(panel, doc)
        return
    flags = imgui.TreeNodeFlags_.default_open if doc.inspector_context == "tile" else 0
    if not imgui.collapsing_header(f"Tile Physics (GID {entry.gid})", flags):
        return

    tw, th = doc.settings.tile_size
    tex = (
        panel._assets.try_get_asset(entry.asset_id)
        if panel._assets is not None
        else None
    )
    if panel._assets is not None and tex is None:
        widgets.error_text(f"Missing asset_id: '{entry.asset_id}'")

    has_phys = entry.physics is not None
    changed, enabled = imgui.checkbox("Enable Collision", has_phys)
    if changed and panel._history is not None:
        new_phys = (
            TilePhysicsModel(shape=default_box_shape(tw, th)) if enabled else None
        )
        panel._history.execute(
            SetTilePhysicsCommand(
                doc=doc,
                gid=entry.gid,
                old_physics=entry.physics.clone() if entry.physics else None,
                new_physics=new_phys,
            )
        )
        return

    if entry.physics is None:
        imgui.text_disabled("No collision body for this tile.")
        return

    phys = entry.physics
    cur_kind = str(phys.shape.get("kind", "box"))
    kind_idx = _SHAPE_KINDS.index(cur_kind) if cur_kind in _SHAPE_KINDS else 0
    changed, new_kind_idx = imgui.combo("Shape", kind_idx, list(_SHAPE_KINDS))
    if changed and panel._history is not None:
        new_phys = phys.clone()
        new_phys.shape = shape_for_kind(_SHAPE_KINDS[new_kind_idx], tw, th)
        panel._history.execute(
            SetTilePhysicsCommand(
                doc=doc,
                gid=entry.gid,
                old_physics=phys.clone(),
                new_physics=new_phys,
            )
        )
        phys = new_phys

    edited_shape = panel._shape_editor.draw(
        gid=entry.gid,
        physics=phys,
        tile_size=(tw, th),
        texture=tex,
    )
    if edited_shape is not None and panel._history is not None:
        new_phys = phys.clone()
        new_phys.shape = edited_shape
        panel._history.execute(
            SetTilePhysicsCommand(
                doc=doc,
                gid=entry.gid,
                old_physics=phys.clone(),
                new_physics=new_phys,
                label="Edit Physics Shape",
            )
        )
        phys = new_phys

    imgui.separator()

    with widgets.form_table("##tile_phys_tbl") as opened:
        if not opened:
            return
        shape_kind = phys.shape.get("kind", "box")
        if shape_kind == "box":
            ox, oy = phys.shape.get("offset", (0.0, 0.0))
            sw, sh = phys.shape.get("size", (float(tw), float(th)))
            with widgets.form_row("Offset"):
                c_off, n_off = imgui.input_float2("##box_off", [float(ox), float(oy)])
                if c_off and panel._history is not None:
                    np = phys.clone()
                    np.shape["offset"] = [float(n_off[0]), float(n_off[1])]
                    panel._history.execute(
                        SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                    )
            with widgets.form_row("Size"):
                c_sz, n_sz = imgui.input_float2("##box_sz", [float(sw), float(sh)])
                if c_sz and panel._history is not None:
                    np = phys.clone()
                    np.shape["size"] = [
                        max(0.5, float(n_sz[0])),
                        max(0.5, float(n_sz[1])),
                    ]
                    panel._history.execute(
                        SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                    )
        elif shape_kind == "circle":
            ox, oy = phys.shape.get("offset", (tw / 2.0, th / 2.0))
            rad = float(phys.shape.get("radius", min(tw, th) / 2.0))
            with widgets.form_row("Offset"):
                c_off, n_off = imgui.input_float2("##circ_off", [float(ox), float(oy)])
                if c_off and panel._history is not None:
                    np = phys.clone()
                    np.shape["offset"] = [float(n_off[0]), float(n_off[1])]
                    panel._history.execute(
                        SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                    )
            with widgets.form_row("Radius"):
                c_rad, n_rad = imgui.input_float("##circ_rad", rad)
                if c_rad and panel._history is not None:
                    np = phys.clone()
                    np.shape["radius"] = max(0.5, float(n_rad))
                    panel._history.execute(
                        SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                    )
        elif shape_kind == "polygon":
            verts = [[float(v[0]), float(v[1])] for v in phys.shape.get("vertices", [])]
            for vidx, (vx, vy) in enumerate(verts):
                with widgets.form_row(f"Vertex {vidx}"):
                    c_v, n_v = imgui.input_float2(
                        f"##poly_v_{vidx}", [float(vx), float(vy)]
                    )
                    if c_v and panel._history is not None:
                        np = phys.clone()
                        new_verts = copy.deepcopy(verts)
                        new_verts[vidx] = [float(n_v[0]), float(n_v[1])]
                        np.shape["vertices"] = new_verts
                        panel._history.execute(
                            SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                        )
                    if len(verts) > 3:
                        imgui.same_line()
                        if (
                            widgets.button(
                                f"x##poly_del_{vidx}",
                                tooltip=f"Remove vertex {vidx}",
                            )
                            and panel._history is not None
                        ):
                            np = phys.clone()
                            np.shape["vertices"] = [
                                v for i, v in enumerate(verts) if i != vidx
                            ]
                            panel._history.execute(
                                SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                            )
                            break
            with widgets.form_row("Vertices", stretch_width=False):
                if (
                    widgets.button("+ Add Vertex", tooltip="Append a polygon vertex")
                    and panel._history is not None
                ):
                    np = phys.clone()
                    cx = sum(v[0] for v in verts) / len(verts) if verts else tw * 0.5
                    cy = sum(v[1] for v in verts) / len(verts) if verts else th * 0.5
                    np.shape["vertices"] = [*verts, [round(cx, 2), round(cy, 2)]]
                    panel._history.execute(
                        SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                    )

        with widgets.form_row("Layer"):
            c_lay, n_lay = imgui.input_int("##phys_layer", phys.layer)
            if c_lay and panel._history is not None:
                np = phys.clone()
                np.layer = n_lay
                panel._history.execute(
                    SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                )

        with widgets.form_row("Mask"):
            c_msk, n_msk = imgui.input_int("##phys_mask", phys.mask)
            if c_msk and panel._history is not None:
                np = phys.clone()
                np.mask = n_msk
                panel._history.execute(
                    SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                )

        with widgets.form_row("One-Way", stretch_width=False):
            c_ow, n_ow = imgui.checkbox("##phys_oneway", phys.is_one_way)
            if c_ow and panel._history is not None:
                np = phys.clone()
                np.is_one_way = n_ow
                panel._history.execute(
                    SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                )

        with widgets.form_row("Friction"):
            c_fr, n_fr = imgui.slider_float(
                "##phys_friction", phys.friction, 0.0, 2.0, "%.2f"
            )
            if c_fr and panel._history is not None:
                np = phys.clone()
                np.friction = max(0.0, float(n_fr))
                panel._history.execute(
                    SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                )

        with widgets.form_row("Restitution"):
            c_re, n_re = imgui.slider_float(
                "##phys_restitution", phys.restitution, 0.0, 1.0, "%.2f"
            )
            if c_re and panel._history is not None:
                np = phys.clone()
                np.restitution = max(0.0, min(1.0, float(n_re)))
                panel._history.execute(
                    SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                )


def _draw_pending_tile_section(panel: MapInspectorPanel, doc: MapDocument) -> None:
    pending_id = doc.pending_asset_id
    if not pending_id:
        return
    flags = imgui.TreeNodeFlags_.default_open if doc.inspector_context == "tile" else 0
    if not imgui.collapsing_header("Tile Physics (Pending)", flags):
        return

    tex = panel._assets.try_get_asset(pending_id) if panel._assets is not None else None
    if tex is not None:
        uv0, uv1, src_w, src_h = compute_texture_uvs(tex)
        max_sz = 56.0
        scale = min(max_sz / max(1.0, src_w), max_sz / max(1.0, src_h))
        dw = max(1.0, src_w * scale)
        dh = max(1.0, src_h * scale)
        imgui.image(
            imgui.ImTextureRef(tex.raw_texture.id),  # pyrefly: ignore [missing-attribute]
            imgui.ImVec2(dw, dh),
            uv0,
            uv1,
        )
        imgui.same_line()
        imgui.text_wrapped(pending_id)
    elif panel._assets is not None:
        widgets.error_text(f"Missing asset_id: '{pending_id}'")
    else:
        imgui.text_wrapped(pending_id)

    widgets.vspace(4.0)
    widgets.disabled_text(
        "Not yet in map tileset — draw on canvas to auto-register a GID.",
        wrapped=True,
    )
    widgets.vspace(4.0)
    if widgets.button(
        icons.with_icon(icons.ADD, "Add to Tileset Now"),
        size=imgui.ImVec2(-1.0, 0.0),
        tooltip=(
            "Register this asset in the map tileset now to configure "
            "physics before drawing"
        ),
    ):
        register_asset_to_tileset(doc, pending_id, history=panel._history)


# ── 4. Object Properties ─────────────────────────────────────────────


def _draw_object_section(panel: MapInspectorPanel, doc: MapDocument) -> None:
    if not doc.selected_object_indices:
        return
    idx = doc.selected_object_indices[0]
    if not (0 <= idx < len(doc.objects)):
        return
    obj = doc.objects[idx]
    flags = (
        imgui.TreeNodeFlags_.default_open if doc.inspector_context == "object" else 0
    )
    if not imgui.collapsing_header(f"Object Properties (#{idx})", flags):
        return

    with widgets.form_table("##obj_props_tbl") as opened:
        if opened:
            with widgets.form_row("Type"):
                c_t, n_t = imgui.input_text("##obj_type", obj.type)
                if c_t and panel._history is not None:
                    updated = obj.clone()
                    updated.type = n_t
                    panel._history.execute(
                        UpdateObjectCommand(doc, idx, obj.clone(), updated)
                    )

            with widgets.form_row("World X"):
                c_x, n_x = imgui.input_float("##obj_wx", float(obj.world_x))
                if c_x and panel._history is not None:
                    updated = obj.clone()
                    updated.world_x = float(n_x)
                    panel._history.execute(
                        UpdateObjectCommand(doc, idx, obj.clone(), updated)
                    )

            with widgets.form_row("World Y"):
                c_y, n_y = imgui.input_float("##obj_wy", float(obj.world_y))
                if c_y and panel._history is not None:
                    updated = obj.clone()
                    updated.world_y = float(n_y)
                    panel._history.execute(
                        UpdateObjectCommand(doc, idx, obj.clone(), updated)
                    )

    imgui.separator()
    imgui.text_disabled("Custom Properties")

    keys = list(obj.properties.keys())
    doc_id = id(doc)
    for key in keys:
        val = obj.properties[key]
        ptype = _prop_type_name(val)
        prop_id = (doc_id, idx, key)
        imgui.push_id(f"oprop_{idx}_{key}")
        rename_buf = panel._rename_drafts.get(prop_id, key)
        imgui.set_next_item_width(86.0)
        c_key, n_key = imgui.input_text(
            "##pkey", rename_buf, imgui.InputTextFlags_.enter_returns_true
        )
        if c_key:
            new_key = n_key.strip()
            if new_key and new_key != key and new_key not in obj.properties:
                if panel._history is not None:
                    updated = obj.clone()
                    updated.properties = {
                        (new_key if k == key else k): v
                        for k, v in obj.properties.items()
                    }
                    panel._rename_drafts.pop(prop_id, None)
                    panel._json_drafts.pop(prop_id, None)
                    panel._prop_errors.pop(prop_id, None)
                    panel._history.execute(
                        UpdateObjectCommand(doc, idx, obj.clone(), updated)
                    )
                    imgui.pop_id()
                    continue
            else:
                panel._rename_drafts.pop(prop_id, None)
        elif imgui.is_item_active():
            panel._rename_drafts[prop_id] = n_key
        else:
            panel._rename_drafts.pop(prop_id, None)
        imgui.same_line()
        imgui.set_next_item_width(60.0)
        t_idx = _PROP_TYPES.index(ptype)
        c_pt, n_pt = imgui.combo("##ptype", t_idx, list(_PROP_TYPES))
        if c_pt and panel._history is not None:
            updated = obj.clone()
            updated.properties[key] = _default_for_type(_PROP_TYPES[n_pt])
            panel._prop_errors.pop(prop_id, None)
            panel._json_drafts.pop(prop_id, None)
            panel._history.execute(UpdateObjectCommand(doc, idx, obj.clone(), updated))
        imgui.same_line()
        _draw_prop_value(panel, doc, idx, obj, key, val, ptype)
        imgui.same_line()
        if (
            widgets.button("x", tooltip=f"Remove '{key}'")
            and panel._history is not None
        ):
            updated = obj.clone()
            updated.properties.pop(key, None)
            panel._prop_errors.pop(prop_id, None)
            panel._json_drafts.pop(prop_id, None)
            panel._rename_drafts.pop(prop_id, None)
            panel._history.execute(UpdateObjectCommand(doc, idx, obj.clone(), updated))
        err = panel._prop_errors.get(prop_id)
        if err:
            widgets.error_text(err)
        imgui.pop_id()

    # Add property row
    imgui.set_next_item_width(max(80.0, imgui.get_content_region_avail().x - 56.0))
    _, panel._new_prop_key = imgui.input_text_with_hint(
        "##new_prop_key", "key name", panel._new_prop_key
    )
    imgui.same_line()
    if widgets.button("Add", tooltip="Add property") and panel._history is not None:
        cleaned = panel._new_prop_key.strip()
        if cleaned and cleaned not in obj.properties:
            updated = obj.clone()
            updated.properties[cleaned] = ""
            panel._new_prop_key = ""
            panel._history.execute(UpdateObjectCommand(doc, idx, obj.clone(), updated))


def _draw_prop_value(
    panel: MapInspectorPanel,
    doc: MapDocument,
    idx: int,
    obj: Any,
    key: str,
    val: object,
    ptype: str,
) -> None:
    imgui.set_next_item_width(max(60.0, imgui.get_content_region_avail().x - 28.0))
    if ptype == "bool":
        changed, nv = imgui.checkbox("##pval", bool(val))
        if changed and panel._history is not None:
            updated = obj.clone()
            updated.properties[key] = nv
            panel._history.execute(UpdateObjectCommand(doc, idx, obj.clone(), updated))
    elif ptype == "int":
        changed, nv = imgui.input_int("##pval", int(val))  # type: ignore[arg-type]
        if changed and panel._history is not None:
            updated = obj.clone()
            updated.properties[key] = nv
            panel._history.execute(UpdateObjectCommand(doc, idx, obj.clone(), updated))
    elif ptype == "float":
        changed, nv = imgui.input_float("##pval", float(val))  # type: ignore[arg-type]
        if changed and panel._history is not None:
            updated = obj.clone()
            updated.properties[key] = float(nv)
            panel._history.execute(UpdateObjectCommand(doc, idx, obj.clone(), updated))
    elif ptype == "json":
        prop_id = (id(doc), idx, key)
        raw = panel._json_drafts.get(prop_id, json.dumps(val))
        changed, nv = imgui.input_text("##pval", raw)
        if changed:
            panel._json_drafts[prop_id] = nv
            if panel._history is not None:
                try:
                    parsed = json.loads(nv)
                    panel._prop_errors.pop(prop_id, None)
                    panel._json_drafts.pop(prop_id, None)
                    updated = obj.clone()
                    updated.properties[key] = copy.deepcopy(parsed)
                    panel._history.execute(
                        UpdateObjectCommand(doc, idx, obj.clone(), updated)
                    )
                except json.JSONDecodeError as exc:
                    panel._prop_errors[prop_id] = f"Invalid JSON: {exc.msg}"
        elif not imgui.is_item_active() and prop_id not in panel._prop_errors:
            panel._json_drafts.pop(prop_id, None)
    else:
        changed, nv = imgui.input_text("##pval", str(val))
        if changed and panel._history is not None:
            updated = obj.clone()
            updated.properties[key] = nv
            panel._history.execute(UpdateObjectCommand(doc, idx, obj.clone(), updated))
