"""Contextual right-sidebar inspector for ``MapDocument``."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, ClassVar

from imgui_bundle import imgui

from scripts.core.commands.map_commands import (
    OptimizeGidsCommand,
    UpdateLayerMetaCommand,
    UpdateMapSettingsCommand,
)
from scripts.core.models.map_document import (
    MapDocument,
    RenderMode,
    build_gid_optimization_plan,
)
from scripts.core.models.ui import StatusType
from scripts.ui import widgets
from scripts.ui.framework import icons
from scripts.ui.panels import _map_inspector_editors
from scripts.ui.panels._map_inspector_editors import (
    draw_auto_clear_empty_chunks_toggle,
    draw_clear_empty_chunks_button,
)
from scripts.ui.panels.base import DockPanel
from scripts.ui.widgets.physics_shape_editor import PhysicsShapeEditor

if TYPE_CHECKING:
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
_SETTINGS_LABEL_EM = 7.0


class MapInspectorPanel(DockPanel):
    """Contextual inspector for map settings, layer meta, tile physics, and objects."""

    title: ClassVar[str] = "Map Inspector"

    def __init__(self) -> None:
        super().__init__()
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
                    "##tile_size", [s.tile_size[0], s.tile_size[1]]
                )
                if changed_ts and self._history is not None:
                    nw, nh = max(1, vals[0]), max(1, vals[1])
                    if (nw, nh) != s.tile_size:
                        new_s = s.clone()
                        new_s.tile_size = (nw, nh)
                        self._history.execute(
                            UpdateMapSettingsCommand(
                                doc=doc, old_settings=s.clone(), new_settings=new_s
                            )
                        )

            with widgets.form_row("Chunk Size"):
                changed_cs, new_cs = imgui.input_int("##chunk_size", s.chunk_size)
                if changed_cs and self._history is not None:
                    clamped = max(1, new_cs)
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
                changed, new_z = imgui.input_int("##layer_z", meta.z_offset)
                if changed and self._history is not None:
                    updated = meta.clone()
                    updated.z_offset = new_z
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
        _map_inspector_editors._draw_tile_physics_section(self, doc)

    def _draw_pending_tile_section(self, doc: MapDocument) -> None:
        _map_inspector_editors._draw_pending_tile_section(self, doc)

    def _draw_object_section(self, doc: MapDocument) -> None:
        _map_inspector_editors._draw_object_section(self, doc)
