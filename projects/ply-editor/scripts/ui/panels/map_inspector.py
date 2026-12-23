"""Contextual right-sidebar inspector for ``MapDocument``."""

from __future__ import annotations

import copy
import json
import logging
from typing import TYPE_CHECKING, Any, ClassVar

from imgui_bundle import imgui

from scripts.core.commands.map_commands import (
    AddTilesetEntriesCommand,
    ClearEmptyChunksCommand,
    OptimizeGidsCommand,
    SetTilePhysicsCommand,
    UpdateLayerMetaCommand,
    UpdateMapSettingsCommand,
    UpdateObjectCommand,
)
from scripts.core.models.map_document import (
    MapDocument,
    RenderMode,
    TilePhysicsModel,
    TilesetEntryModel,
    build_gid_optimization_plan,
    default_box_shape,
)
from scripts.core.models.ui import StatusType
from scripts.ui import widgets
from scripts.ui.framework import icons
from scripts.ui.framework.registry import register_panel
from scripts.ui.modals.asset_picker import compute_texture_uvs
from scripts.ui.panels.base import DockPanel
from scripts.ui.widgets.physics_shape_editor import (
    PhysicsShapeEditor,
    shape_for_kind,
)

if TYPE_CHECKING:
    from scripts.core.engine_port import ServiceLocator
    from scripts.services.asset_service import AssetService
    from scripts.services.clipboard_service import ClipboardService
    from scripts.services.editor_state_service import EditorStateService
    from scripts.services.history_service import HistoryService
    from scripts.services.project_service import ProjectService

__all__ = (
    "MapInspectorPanel",
    "draw_auto_clear_empty_chunks_toggle",
    "draw_clear_empty_chunks_button",
)

logger = logging.getLogger(__name__)

_ENCODINGS = ("base64_zlib", "csv", "array")
_RENDER_MODES: tuple[RenderMode, ...] = ("tiles", "baked", "auto")
_SHAPE_KINDS = ("box", "circle", "polygon")
_PROP_TYPES = ("str", "int", "float", "bool", "json")
_SETTINGS_LABEL_EM = 7.0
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
    if imgui.is_item_hovered():
        imgui.set_tooltip(_AUTO_CLEAR_TOOLTIP)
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
    if disabled:
        imgui.begin_disabled()
    text = (
        label
        if label is not None
        else f"{icons.DELETE}  Clear Empty Chunks ({empty_count})"
    )
    clicked = widgets.button(
        f"{text}##{id_suffix}",
        size=imgui.ImVec2(-1.0, 0.0),
        tooltip=_CLEAR_CHUNKS_TOOLTIP,
    )
    if disabled:
        imgui.end_disabled()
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


@register_panel("map_inspector")
class MapInspectorPanel(DockPanel):
    """Contextual inspector for map settings, layer meta, tile physics, and objects."""

    title: ClassVar[str] = "Map Inspector"

    def __init__(self, services: ServiceLocator) -> None:
        super().__init__(services)
        self._project: ProjectService | None = None
        self._history: HistoryService | None = None
        self._assets: AssetService | None = None
        self._clipboard: ClipboardService | None = None
        self._editor_state: EditorStateService | None = None
        self._optimize_modal = widgets.ConfirmModal("optimize_gids_confirm_modal")
        self._shape_editor = PhysicsShapeEditor()
        self._new_prop_key: str = ""
        self._prop_errors: dict[tuple[int, int, str], str] = {}
        self._json_drafts: dict[tuple[int, int, str], str] = {}
        self._rename_drafts: dict[tuple[int, int, str], str] = {}

    def bind(
        self,
        *,
        project: ProjectService,
        history: HistoryService,
        assets: AssetService,
        clipboard: ClipboardService | None = None,
        editor_state: EditorStateService | None = None,
    ) -> None:
        self._project = project
        self._history = history
        self._assets = assets
        self._clipboard = clipboard
        self._editor_state = editor_state

    def draw_content(self) -> None:
        if self._project is None:
            return
        doc = self._project.workspace.active
        if not isinstance(doc, MapDocument):
            imgui.text_disabled("Open a map to inspect properties.")
            return

        if doc.is_baking:
            imgui.text_colored(
                imgui.ImVec4(0.22, 0.74, 0.97, 1.0), "Baking physics & saving..."
            )
            imgui.separator()

        self._draw_settings_section(doc)
        self._draw_layer_section(doc)
        self._draw_tile_physics_section(doc)
        self._draw_object_section(doc)
        self._optimize_modal.draw()

    # ── 1. Map Settings ──────────────────────────────────────────────────

    def _draw_settings_section(self, doc: MapDocument) -> None:
        default_open = doc.inspector_context == "settings"
        flags = imgui.TreeNodeFlags_.default_open if default_open else 0
        if not imgui.collapsing_header("Map Settings", flags):
            return

        s = doc.settings
        with widgets.form_table(
            "##map_settings_tbl", label_em=_SETTINGS_LABEL_EM
        ) as opened:
            if not opened:
                return
            with widgets.form_row("Version"):
                imgui.text_disabled(doc.version)

            with widgets.form_row("Type"):
                imgui.text_disabled(doc.map_type)

            with widgets.form_row("Tile Size"):
                changed_ts, vals = imgui.input_int2(
                    "##tile_size", [int(s.tile_size[0]), int(s.tile_size[1])]
                )
                if changed_ts and self._history is not None:
                    nw, nh = max(1, int(vals[0])), max(1, int(vals[1]))
                    if (nw, nh) != s.tile_size:
                        new_s = s.clone()
                        new_s.tile_size = (nw, nh)
                        self._history.execute(
                            UpdateMapSettingsCommand(
                                doc=doc, old_settings=s.clone(), new_settings=new_s
                            )
                        )

            with widgets.form_row("Chunk Size"):
                changed_cs, new_cs = imgui.input_int("##chunk_size", int(s.chunk_size))
                if changed_cs and self._history is not None:
                    clamped = max(1, int(new_cs))
                    if clamped != s.chunk_size:
                        new_s = s.clone()
                        new_s.chunk_size = clamped
                        self._history.execute(
                            UpdateMapSettingsCommand(
                                doc=doc, old_settings=s.clone(), new_settings=new_s
                            )
                        )

            with widgets.form_row("Encoding"):
                cur_idx = (
                    _ENCODINGS.index(s.encoding) if s.encoding in _ENCODINGS else 0
                )
                changed_enc, new_idx = imgui.combo(
                    "##encoding", cur_idx, list(_ENCODINGS)
                )
                if changed_enc and self._history is not None:
                    new_s = s.clone()
                    new_s.encoding = _ENCODINGS[new_idx]
                    self._history.execute(
                        UpdateMapSettingsCommand(
                            doc=doc, old_settings=s.clone(), new_settings=new_s
                        )
                    )

            with widgets.form_row("Background"):
                bg = [c / 255.0 for c in s.background_color]
                changed_bg, new_bg = imgui.color_edit4(
                    "##bg_color",
                    bg,
                    imgui.ColorEditFlags_.no_inputs,
                )
                if changed_bg and self._history is not None:
                    new_s = s.clone()
                    new_s.background_color = (
                        round(max(0.0, min(1.0, new_bg[0])) * 255),
                        round(max(0.0, min(1.0, new_bg[1])) * 255),
                        round(max(0.0, min(1.0, new_bg[2])) * 255),
                        round(max(0.0, min(1.0, new_bg[3])) * 255),
                    )
                    self._history.execute(
                        UpdateMapSettingsCommand(
                            doc=doc, old_settings=s.clone(), new_settings=new_s
                        )
                    )

            empty_count = doc.empty_chunk_count()
            with widgets.form_row("Summary"):
                summary = f"{len(doc.chunks)} chunks · {doc.total_tile_count()} tiles"
                if empty_count > 0:
                    summary = (
                        f"{len(doc.chunks)} chunks ({empty_count} empty)"
                        f" · {doc.total_tile_count()} tiles"
                    )
                imgui.text_disabled(summary)

            if self._project is not None:
                with widgets.form_row("Auto-Clear", stretch_width=False):
                    draw_auto_clear_empty_chunks_toggle(
                        self._project,
                        id_suffix="auto_clear_empty_chunks",
                        label="On save",
                    )

            with widgets.form_row("Empty Chunks"):
                draw_clear_empty_chunks_button(
                    doc,
                    project=self._project,
                    history=self._history,
                    id_suffix="clear_empty_chunks",
                    label=f"{icons.DELETE}  Clear ({empty_count})",
                )

            with widgets.form_row("GIDs"):
                if widgets.button(
                    f"{icons.REFRESH}  Optimize GID##optimize_gids",
                    size=imgui.ImVec2(-1.0, 0.0),
                    tooltip=(
                        "Remove unused GIDs, merge duplicate asset IDs "
                        "(preferring entries with physics), and compact GIDs to 1..N"
                    ),
                ):
                    self._request_optimize_gids(doc)

    def _request_optimize_gids(self, doc: MapDocument) -> None:
        plan = build_gid_optimization_plan(doc)
        if not plan.has_changes:
            msg = f"GIDs are already optimal ({len(doc.tilesets)} tile(s))."
            logger.info(msg)
            if self._project is not None:
                self._project.ui.set_status(msg, StatusType.INFO)
            return

        def _confirm() -> None:
            if self._history is None:
                return
            saved_clipboard: list[int] | None = None
            saved_edit_gid: int | None = None
            clipboard = self._clipboard
            editor_state = self._editor_state

            def _capture() -> None:
                nonlocal saved_clipboard, saved_edit_gid
                if clipboard is not None:
                    saved_clipboard = clipboard.snapshot_tiles_for_doc(doc)
                if editor_state is not None:
                    saved_edit_gid = editor_state.editing_physics_gid

            def _remap(gid_map: dict[int, int], removed_set: set[int]) -> None:
                if clipboard is not None:
                    clipboard.remap_tiles_for_doc(doc, gid_map, removed_set)
                if editor_state is not None and editor_state.editing_physics_gid:
                    cur = editor_state.editing_physics_gid
                    if cur in gid_map:
                        editor_state.editing_physics_gid = gid_map[cur]
                    elif cur in removed_set:
                        editor_state.editing_physics_gid = None

            def _restore() -> None:
                if clipboard is not None:
                    clipboard.restore_tiles_for_doc(doc, saved_clipboard)
                if editor_state is not None:
                    editor_state.editing_physics_gid = saved_edit_gid

            cmd = OptimizeGidsCommand(
                doc=doc,
                plan=plan,
                on_capture_state=_capture,
                on_remap_state=_remap,
                on_restore_state=_restore,
            )
            self._history.execute(cmd)
            msg = (
                f"Optimized GIDs: {len(plan.removed_unused)} unused removed, "
                f"{len(plan.merged_duplicates)} duplicate(s) merged, "
                f"{plan.renumbered_count} renumbered."
            )
            logger.info(msg)
            if self._project is not None:
                self._project.ui.set_status(msg, StatusType.INFO)

        self._optimize_modal.open(
            "Optimize GIDs",
            plan.format_summary(),
            "Optimize",
            _confirm,
        )

    # ── 2. Layer Properties ──────────────────────────────────────────────

    def _draw_layer_section(self, doc: MapDocument) -> None:
        layer_id = doc.ensure_active_layer()
        meta = doc.layers.get(layer_id)
        if meta is None:
            return
        flags = (
            imgui.TreeNodeFlags_.default_open if doc.inspector_context == "layer" else 0
        )
        if not imgui.collapsing_header(f"Layer Properties ({layer_id})", flags):
            return

        with widgets.form_table("##map_layer_tbl") as opened:
            if not opened:
                return
            with widgets.form_row("Name"):
                changed, new_name = imgui.input_text("##layer_name", meta.name)
                if changed and self._history is not None:
                    updated = meta.clone()
                    updated.name = new_name
                    self._commit_layer(doc, layer_id, meta, updated)

            with widgets.form_row("Visible", stretch_width=False):
                changed, new_vis = imgui.checkbox("##layer_vis", meta.visible)
                if changed and self._history is not None:
                    updated = meta.clone()
                    updated.visible = new_vis
                    self._commit_layer(doc, layer_id, meta, updated)

            with widgets.form_row("Opacity"):
                changed, new_op = imgui.slider_float(
                    "##layer_opacity", meta.opacity, 0.0, 1.0, "%.2f"
                )
                if changed and self._history is not None:
                    updated = meta.clone()
                    updated.opacity = max(0.0, min(1.0, float(new_op)))
                    self._commit_layer(doc, layer_id, meta, updated)

            with widgets.form_row("Z Offset"):
                changed, new_z = imgui.input_int("##layer_z", int(meta.z_offset))
                if changed and self._history is not None:
                    updated = meta.clone()
                    updated.z_offset = int(new_z)
                    self._commit_layer(doc, layer_id, meta, updated)

            with widgets.form_row("Physics", stretch_width=False):
                changed, new_phys = imgui.checkbox("##layer_phys", meta.physics_enabled)
                if changed and self._history is not None:
                    updated = meta.clone()
                    updated.physics_enabled = new_phys
                    self._commit_layer(doc, layer_id, meta, updated)

            with widgets.form_row("Y-Sort", stretch_width=False):
                changed, new_ys = imgui.checkbox("##layer_ysort", meta.y_sort_enabled)
                if changed and self._history is not None:
                    updated = meta.clone()
                    updated.y_sort_enabled = new_ys
                    self._commit_layer(doc, layer_id, meta, updated)

            with widgets.form_row("Render Mode"):
                mode_idx = (
                    _RENDER_MODES.index(meta.render_mode)
                    if meta.render_mode in _RENDER_MODES
                    else 0
                )
                changed, new_mode_idx = imgui.combo(
                    "##layer_mode", mode_idx, [str(m) for m in _RENDER_MODES]
                )
                if imgui.is_item_hovered():
                    imgui.set_tooltip(
                        '"auto" currently behaves identically to "tiles".\n'
                        'When y_sort_enabled is true, runtime forces "tiles".'
                    )
                if changed and self._history is not None:
                    updated = meta.clone()
                    updated.render_mode = _RENDER_MODES[new_mode_idx]
                    self._commit_layer(doc, layer_id, meta, updated)

    def _commit_layer(
        self,
        doc: MapDocument,
        layer_id: str,
        old_meta: Any,
        new_meta: Any,
    ) -> None:
        if self._history is not None:
            self._history.execute(
                UpdateLayerMetaCommand(
                    doc=doc,
                    layer_id=layer_id,
                    old_meta=old_meta.clone(),
                    new_meta=new_meta,
                )
            )

    # ── 3. Tile Physics ──────────────────────────────────────────────────

    def _draw_tile_physics_section(self, doc: MapDocument) -> None:
        entry = doc.tilesets.get(doc.active_gid)
        if entry is None:
            self._draw_pending_tile_section(doc)
            return
        flags = (
            imgui.TreeNodeFlags_.default_open if doc.inspector_context == "tile" else 0
        )
        if not imgui.collapsing_header(f"Tile Physics (GID {entry.gid})", flags):
            return

        tw, th = doc.settings.tile_size
        tex = (
            self._assets.try_get_asset(entry.asset_id)
            if self._assets is not None
            else None
        )
        if self._assets is not None and tex is None:
            widgets.error_text(f"Missing asset_id: '{entry.asset_id}'")

        has_phys = entry.physics is not None
        changed, enabled = imgui.checkbox("Enable Collision", has_phys)
        if changed and self._history is not None:
            new_phys = (
                TilePhysicsModel(shape=default_box_shape(tw, th)) if enabled else None
            )
            self._history.execute(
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
        if changed and self._history is not None:
            new_phys = phys.clone()
            new_phys.shape = shape_for_kind(_SHAPE_KINDS[new_kind_idx], tw, th)
            self._history.execute(
                SetTilePhysicsCommand(
                    doc=doc,
                    gid=entry.gid,
                    old_physics=phys.clone(),
                    new_physics=new_phys,
                )
            )
            phys = new_phys

        edited_shape = self._shape_editor.draw(
            gid=entry.gid,
            physics=phys,
            tile_size=(tw, th),
            texture=tex,
        )
        if edited_shape is not None and self._history is not None:
            new_phys = phys.clone()
            new_phys.shape = edited_shape
            self._history.execute(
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
                    c_off, n_off = imgui.input_float2(
                        "##box_off", [float(ox), float(oy)]
                    )
                    if c_off and self._history is not None:
                        np = phys.clone()
                        np.shape["offset"] = [float(n_off[0]), float(n_off[1])]
                        self._history.execute(
                            SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                        )
                with widgets.form_row("Size"):
                    c_sz, n_sz = imgui.input_float2("##box_sz", [float(sw), float(sh)])
                    if c_sz and self._history is not None:
                        np = phys.clone()
                        np.shape["size"] = [
                            max(0.5, float(n_sz[0])),
                            max(0.5, float(n_sz[1])),
                        ]
                        self._history.execute(
                            SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                        )
            elif shape_kind == "circle":
                ox, oy = phys.shape.get("offset", (tw / 2.0, th / 2.0))
                rad = float(phys.shape.get("radius", min(tw, th) / 2.0))
                with widgets.form_row("Offset"):
                    c_off, n_off = imgui.input_float2(
                        "##circ_off", [float(ox), float(oy)]
                    )
                    if c_off and self._history is not None:
                        np = phys.clone()
                        np.shape["offset"] = [float(n_off[0]), float(n_off[1])]
                        self._history.execute(
                            SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                        )
                with widgets.form_row("Radius"):
                    c_rad, n_rad = imgui.input_float("##circ_rad", rad)
                    if c_rad and self._history is not None:
                        np = phys.clone()
                        np.shape["radius"] = max(0.5, float(n_rad))
                        self._history.execute(
                            SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                        )
            elif shape_kind == "polygon":
                verts = [
                    [float(v[0]), float(v[1])] for v in phys.shape.get("vertices", [])
                ]
                for vidx, (vx, vy) in enumerate(verts):
                    with widgets.form_row(f"Vertex {vidx}"):
                        c_v, n_v = imgui.input_float2(
                            f"##poly_v_{vidx}", [float(vx), float(vy)]
                        )
                        if c_v and self._history is not None:
                            np = phys.clone()
                            new_verts = copy.deepcopy(verts)
                            new_verts[vidx] = [float(n_v[0]), float(n_v[1])]
                            np.shape["vertices"] = new_verts
                            self._history.execute(
                                SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                            )
                        if len(verts) > 3:
                            imgui.same_line()
                            if (
                                widgets.button(
                                    f"x##poly_del_{vidx}",
                                    tooltip=f"Remove vertex {vidx}",
                                )
                                and self._history is not None
                            ):
                                np = phys.clone()
                                np.shape["vertices"] = [
                                    v for i, v in enumerate(verts) if i != vidx
                                ]
                                self._history.execute(
                                    SetTilePhysicsCommand(
                                        doc, entry.gid, phys.clone(), np
                                    )
                                )
                                break
                with widgets.form_row("Vertices", stretch_width=False):
                    if (
                        widgets.button(
                            "+ Add Vertex", tooltip="Append a polygon vertex"
                        )
                        and self._history is not None
                    ):
                        np = phys.clone()
                        cx = (
                            sum(v[0] for v in verts) / len(verts) if verts else tw * 0.5
                        )
                        cy = (
                            sum(v[1] for v in verts) / len(verts) if verts else th * 0.5
                        )
                        np.shape["vertices"] = [*verts, [round(cx, 2), round(cy, 2)]]
                        self._history.execute(
                            SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                        )

            with widgets.form_row("Layer"):
                c_lay, n_lay = imgui.input_int("##phys_layer", int(phys.layer))
                if c_lay and self._history is not None:
                    np = phys.clone()
                    np.layer = int(n_lay)
                    self._history.execute(
                        SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                    )

            with widgets.form_row("Mask"):
                c_msk, n_msk = imgui.input_int("##phys_mask", int(phys.mask))
                if c_msk and self._history is not None:
                    np = phys.clone()
                    np.mask = int(n_msk)
                    self._history.execute(
                        SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                    )

            with widgets.form_row("One-Way", stretch_width=False):
                c_ow, n_ow = imgui.checkbox("##phys_oneway", phys.is_one_way)
                if c_ow and self._history is not None:
                    np = phys.clone()
                    np.is_one_way = n_ow
                    self._history.execute(
                        SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                    )

            with widgets.form_row("Friction"):
                c_fr, n_fr = imgui.slider_float(
                    "##phys_friction", phys.friction, 0.0, 2.0, "%.2f"
                )
                if c_fr and self._history is not None:
                    np = phys.clone()
                    np.friction = max(0.0, float(n_fr))
                    self._history.execute(
                        SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                    )

            with widgets.form_row("Restitution"):
                c_re, n_re = imgui.slider_float(
                    "##phys_restitution", phys.restitution, 0.0, 1.0, "%.2f"
                )
                if c_re and self._history is not None:
                    np = phys.clone()
                    np.restitution = max(0.0, min(1.0, float(n_re)))
                    self._history.execute(
                        SetTilePhysicsCommand(doc, entry.gid, phys.clone(), np)
                    )

    def _draw_pending_tile_section(self, doc: MapDocument) -> None:
        pending_id = doc.pending_asset_id
        if not pending_id:
            return
        flags = (
            imgui.TreeNodeFlags_.default_open if doc.inspector_context == "tile" else 0
        )
        if not imgui.collapsing_header("Tile Physics (Pending)", flags):
            return

        tex = (
            self._assets.try_get_asset(pending_id) if self._assets is not None else None
        )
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
        elif self._assets is not None:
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
            existing = doc.find_gid_for_asset(pending_id)
            doc.pending_asset_id = None
            if existing is not None:
                doc.active_gid = existing
            else:
                new_gid = doc.next_gid()
                new_entry = TilesetEntryModel(gid=new_gid, asset_id=pending_id)
                if self._history is not None:
                    self._history.execute(
                        AddTilesetEntriesCommand(doc=doc, entries=[new_entry])
                    )
                else:
                    doc.tilesets[new_gid] = new_entry
                    doc.active_gid = new_gid
                    doc.mark_dirty()
            doc.inspector_context = "tile"

    # ── 4. Object Properties ─────────────────────────────────────────────

    def _draw_object_section(self, doc: MapDocument) -> None:
        if not doc.selected_object_indices:
            return
        idx = doc.selected_object_indices[0]
        if not (0 <= idx < len(doc.objects)):
            return
        obj = doc.objects[idx]
        flags = (
            imgui.TreeNodeFlags_.default_open
            if doc.inspector_context == "object"
            else 0
        )
        if not imgui.collapsing_header(f"Object Properties (#{idx})", flags):
            return

        with widgets.form_table("##obj_props_tbl") as opened:
            if opened:
                with widgets.form_row("Type"):
                    c_t, n_t = imgui.input_text("##obj_type", obj.type)
                    if c_t and self._history is not None:
                        updated = obj.clone()
                        updated.type = n_t
                        self._history.execute(
                            UpdateObjectCommand(doc, idx, obj.clone(), updated)
                        )

                with widgets.form_row("World X"):
                    c_x, n_x = imgui.input_float("##obj_wx", float(obj.world_x))
                    if c_x and self._history is not None:
                        updated = obj.clone()
                        updated.world_x = float(n_x)
                        self._history.execute(
                            UpdateObjectCommand(doc, idx, obj.clone(), updated)
                        )

                with widgets.form_row("World Y"):
                    c_y, n_y = imgui.input_float("##obj_wy", float(obj.world_y))
                    if c_y and self._history is not None:
                        updated = obj.clone()
                        updated.world_y = float(n_y)
                        self._history.execute(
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
            rename_buf = self._rename_drafts.get(prop_id, key)
            imgui.set_next_item_width(86.0)
            c_key, n_key = imgui.input_text(
                "##pkey", rename_buf, imgui.InputTextFlags_.enter_returns_true
            )
            if c_key:
                new_key = n_key.strip()
                if new_key and new_key != key and new_key not in obj.properties:
                    if self._history is not None:
                        updated = obj.clone()
                        updated.properties = {
                            (new_key if k == key else k): v
                            for k, v in obj.properties.items()
                        }
                        self._rename_drafts.pop(prop_id, None)
                        self._json_drafts.pop(prop_id, None)
                        self._prop_errors.pop(prop_id, None)
                        self._history.execute(
                            UpdateObjectCommand(doc, idx, obj.clone(), updated)
                        )
                        imgui.pop_id()
                        continue
                else:
                    self._rename_drafts.pop(prop_id, None)
            elif imgui.is_item_active():
                self._rename_drafts[prop_id] = n_key
            else:
                self._rename_drafts.pop(prop_id, None)
            imgui.same_line()
            imgui.set_next_item_width(60.0)
            t_idx = _PROP_TYPES.index(ptype)
            c_pt, n_pt = imgui.combo("##ptype", t_idx, list(_PROP_TYPES))
            if c_pt and self._history is not None:
                updated = obj.clone()
                updated.properties[key] = _default_for_type(_PROP_TYPES[n_pt])
                self._prop_errors.pop(prop_id, None)
                self._json_drafts.pop(prop_id, None)
                self._history.execute(
                    UpdateObjectCommand(doc, idx, obj.clone(), updated)
                )
            imgui.same_line()
            self._draw_prop_value(doc, idx, obj, key, val, ptype)
            imgui.same_line()
            if (
                widgets.button("x", tooltip=f"Remove '{key}'")
                and self._history is not None
            ):
                updated = obj.clone()
                updated.properties.pop(key, None)
                self._prop_errors.pop(prop_id, None)
                self._json_drafts.pop(prop_id, None)
                self._rename_drafts.pop(prop_id, None)
                self._history.execute(
                    UpdateObjectCommand(doc, idx, obj.clone(), updated)
                )
            err = self._prop_errors.get(prop_id)
            if err:
                widgets.error_text(err)
            imgui.pop_id()

        # Add property row
        imgui.set_next_item_width(max(80.0, imgui.get_content_region_avail().x - 56.0))
        _, self._new_prop_key = imgui.input_text_with_hint(
            "##new_prop_key", "key name", self._new_prop_key
        )
        imgui.same_line()
        if widgets.button("Add", tooltip="Add property") and self._history is not None:
            cleaned = self._new_prop_key.strip()
            if cleaned and cleaned not in obj.properties:
                updated = obj.clone()
                updated.properties[cleaned] = ""
                self._new_prop_key = ""
                self._history.execute(
                    UpdateObjectCommand(doc, idx, obj.clone(), updated)
                )

    def _draw_prop_value(
        self,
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
            if changed and self._history is not None:
                updated = obj.clone()
                updated.properties[key] = nv
                self._history.execute(
                    UpdateObjectCommand(doc, idx, obj.clone(), updated)
                )
        elif ptype == "int":
            changed, nv = imgui.input_int("##pval", int(val))  # type: ignore[arg-type]
            if changed and self._history is not None:
                updated = obj.clone()
                updated.properties[key] = int(nv)
                self._history.execute(
                    UpdateObjectCommand(doc, idx, obj.clone(), updated)
                )
        elif ptype == "float":
            changed, nv = imgui.input_float("##pval", float(val))  # type: ignore[arg-type]
            if changed and self._history is not None:
                updated = obj.clone()
                updated.properties[key] = float(nv)
                self._history.execute(
                    UpdateObjectCommand(doc, idx, obj.clone(), updated)
                )
        elif ptype == "json":
            prop_id = (id(doc), idx, key)
            raw = self._json_drafts.get(prop_id, json.dumps(val))
            changed, nv = imgui.input_text("##pval", raw)
            if changed:
                self._json_drafts[prop_id] = nv
                if self._history is not None:
                    try:
                        parsed = json.loads(nv)
                        self._prop_errors.pop(prop_id, None)
                        self._json_drafts.pop(prop_id, None)
                        updated = obj.clone()
                        updated.properties[key] = copy.deepcopy(parsed)
                        self._history.execute(
                            UpdateObjectCommand(doc, idx, obj.clone(), updated)
                        )
                    except json.JSONDecodeError as exc:
                        self._prop_errors[prop_id] = f"Invalid JSON: {exc.msg}"
            elif not imgui.is_item_active() and prop_id not in self._prop_errors:
                self._json_drafts.pop(prop_id, None)
        else:
            changed, nv = imgui.input_text("##pval", str(val))
            if changed and self._history is not None:
                updated = obj.clone()
                updated.properties[key] = nv
                self._history.execute(
                    UpdateObjectCommand(doc, idx, obj.clone(), updated)
                )
