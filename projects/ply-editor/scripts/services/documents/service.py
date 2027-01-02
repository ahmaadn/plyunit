"""Document tab lifecycle, open/save coordination, and canvas routing.

``EditorApp`` is the single owner of ``events.APP_SAVE`` and calls
:meth:`DocumentService.save_active`; this service intentionally does NOT
subscribe to ``APP_SAVE`` itself (preventing duplicate save invocations).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

import plyunit
from scripts.core import events
from scripts.core.models.animation_document import AnimationDocument
from scripts.core.models.asset_document import ImageDocument
from scripts.core.models.document import CameraState, DocumentKind
from scripts.core.models.map_document import MapDocument
from scripts.core.models.tab_actions import TabAction, TabActionKind
from scripts.core.models.ui import StatusType
from scripts.utils.dialog import ask_open_json, ask_save_json
from scripts.utils.map_io import (
    bake_and_write_map,
    build_raw_map_dict,
    load_map_document,
)

if TYPE_CHECKING:
    from scripts.services.assets import AssetService
    from scripts.services.jobs import JobService
    from scripts.services.metadata import MetadataService
    from scripts.services.project import ProjectService

__all__ = ("DocumentService",)

logger = logging.getLogger(__name__)


class DocumentService(plyunit.ServiceUnit):
    """Owns tab switching, document open/save, async map baking, and camera sync."""

    def __init__(
        self,
        *,
        project: ProjectService,
        metadata: MetadataService,
        assets: AssetService,
        bus: plyunit.EventBus,
        camera: Any,
        image_canvas: Any,
        animation_canvas: Any,
        map_canvas: Any,
        jobs: JobService,
    ) -> None:
        super().__init__("DocumentService", tags={"service", "document_service"})
        self.project: ProjectService = project
        self.metadata: MetadataService = metadata
        self.assets: AssetService = assets
        self.bus: plyunit.EventBus = bus
        self.camera: Any = camera
        self.image_canvas: Any = image_canvas
        self.animation_canvas: Any = animation_canvas
        self.map_canvas: Any = map_canvas
        self.jobs: JobService = jobs
        self._close_prompt_index: int | None = None
        self._subscribed: bool = False
        self._save_generation: dict[int, int] = {}
        self.subscribe()

    def subscribe(self) -> None:
        if self._subscribed:
            return
        self._subscribed = True
        self.bus.subscribe(events.TAB_ACTION_REQUEST, self.on_handle_tab_actions)
        self.bus.subscribe(events.ASSET_OPEN_REQUESTED, self.on_open_asset_request)
        self.bus.subscribe(
            events.ANIMATION_OPEN_REQUESTED, self.on_open_animation_request
        )
        self.bus.subscribe(events.MAP_OPEN_REQUESTED, self.on_open_map)
        self.bus.subscribe(events.APP_NEW_ANIMATION, self.on_new_animation)

    def unsubscribe(self) -> None:
        if not self._subscribed:
            return
        self._subscribed = False
        self.bus.unsubscribe(events.TAB_ACTION_REQUEST, self.on_handle_tab_actions)
        self.bus.unsubscribe(
            events.ASSET_OPEN_REQUESTED,
            self.on_open_asset_request,  # pyrefly: ignore [bad-argument-type]
        )
        self.bus.unsubscribe(
            events.ANIMATION_OPEN_REQUESTED,
            self.on_open_animation_request,  # pyrefly: ignore [bad-argument-type]
        )
        self.bus.unsubscribe(
            events.MAP_OPEN_REQUESTED,
            self.on_open_map,  # pyrefly: ignore [bad-argument-type]
        )
        self.bus.unsubscribe(
            events.APP_NEW_ANIMATION,
            self.on_new_animation,  # pyrefly: ignore [bad-argument-type]
        )

    def on_detach(self, app: Any) -> None:
        _ = app
        self.unsubscribe()

    @property
    def close_prompt_index(self) -> int | None:
        return self._close_prompt_index

    def _canvas_for_kind(self, kind: DocumentKind | None) -> Any:
        if kind is DocumentKind.IMAGE:
            return self.image_canvas
        if kind is DocumentKind.ANIMATION:
            return self.animation_canvas
        if kind is DocumentKind.MAP:
            return self.map_canvas
        return None

    def _switch_canvas_to(self, active_kind: DocumentKind | None) -> None:
        for kind in (DocumentKind.IMAGE, DocumentKind.ANIMATION, DocumentKind.MAP):
            if kind is active_kind:
                continue
            canvas = self._canvas_for_kind(kind)
            if canvas is not None:
                canvas.disable()
        active_canvas = self._canvas_for_kind(active_kind)
        if active_canvas is not None:
            active_canvas.set_active()

    def _publish_bake_status(self, baking: bool, message: str) -> None:
        self.bus.publish(events.MAP_BAKE_STATUS, baking, message)

    def _next_save_gen(self, doc: MapDocument) -> int:
        gen = self._save_generation.get(id(doc), 0) + 1
        self._save_generation[id(doc)] = gen
        return gen

    def _apply_baked_result(
        self,
        doc: MapDocument,
        target: Path,
        snapshot_rev: int,
        save_gen: int,
        baked_all: dict[str, dict[str, dict[str, Any]]],
    ) -> None:
        if save_gen != self._save_generation.get(id(doc), save_gen):
            # A newer save (e.g. Save As to another path) superseded this one.
            return
        doc.is_baking = False
        doc.file_path = target
        if doc.revision == snapshot_rev:
            for key, chunk in doc.chunks.items():
                baked = baked_all.get(key)
                if baked:
                    chunk.baked_physics = baked
                else:
                    chunk.baked_physics = {}
            doc.is_dirty = False
            msg = f"Saved {target.name}"
        else:
            msg = f"Saved {target.name} (newer unsaved edits remain)"
        self._publish_bake_status(False, msg)
        self.project.ui.set_status(msg, status=StatusType.INFO)

    def save_map_sync(self, doc: MapDocument, path: Path | None = None) -> Path:
        """Synchronously bake physics and write ``doc`` atomically to disk."""
        target = path or doc.file_path
        if target is None:
            raise ValueError("Map document has no save path")
        resolved = target.resolve()
        snapshot_rev = doc.revision
        save_gen = self._next_save_gen(doc)
        auto_clear = self.project.project.auto_clear_empty_chunks
        raw_dict = build_raw_map_dict(doc, clear_empty_chunks=auto_clear)
        baked_all = bake_and_write_map(raw_dict, resolved)
        self._apply_baked_result(doc, resolved, snapshot_rev, save_gen, baked_all)
        return resolved

    def _save_map_async(self, doc: MapDocument, path: Path | None = None) -> bool:
        target = path or doc.file_path
        if target is None:
            self.project.ui.set_status(
                "Map document has no save path", StatusType.ERROR
            )
            return False
        resolved = target.resolve()
        snapshot_rev = doc.revision
        save_gen = self._next_save_gen(doc)
        auto_clear = self.project.project.auto_clear_empty_chunks
        raw_dict = build_raw_map_dict(doc, clear_empty_chunks=auto_clear)
        doc.is_baking = True
        self._publish_bake_status(True, f"Baking {resolved.name}...")
        self.project.ui.set_status(
            f"Baking physics for {resolved.name}...", StatusType.INFO
        )

        def _work() -> dict[str, dict[str, dict[str, Any]]]:
            return bake_and_write_map(raw_dict, resolved)

        def _on_done(baked_all: dict[str, dict[str, dict[str, Any]]]) -> None:
            self._apply_baked_result(doc, resolved, snapshot_rev, save_gen, baked_all)

        def _on_error(exc: Exception) -> None:
            if save_gen != self._save_generation.get(id(doc), save_gen):
                return
            doc.is_baking = False
            logger.exception("Async physics bake/save failed for %s", resolved)
            msg = f"Save failed: {exc}"
            self._publish_bake_status(False, msg)
            self.project.ui.set_status(msg, status=StatusType.ERROR)

        self.jobs.submit(_work, _on_done, _on_error)
        return True

    def on_open_asset_request(self, asset_id: str) -> bool:
        logger.info("Asset request to open: %s", asset_id)
        if self.assets.get_config_for(asset_id) is None:
            self.project.ui.set_status(f"Asset not found: {asset_id}", StatusType.ERROR)
            return False

        for index, doc in enumerate(self.project.workspace.tabs):
            if (
                doc.kind is DocumentKind.IMAGE
                and isinstance(doc, ImageDocument)
                and doc.asset_id == asset_id
            ):
                self.activate_tab(index)
                self.project.workspace.select_tab_externally(index)
                return True

        doc = self.assets.build_image_document(asset_id)
        asset_meta = self.metadata.load_asset(doc.image_path, session_id=doc.session_id)
        doc.show_grid = asset_meta.show_grid
        doc.show_region_labels = asset_meta.show_region_labels
        if asset_meta.grid is not None:
            # Apply persisted slicing grid without dirtying the sidecar document.
            doc.grid = asset_meta.grid.with_updates(
                width=doc.grid.width,
                height=doc.grid.height,
            )
        if asset_meta.selected_region_name is not None:
            doc.selected_region = next(
                (
                    i
                    for i, region in enumerate(doc.regions)
                    if region.texture_id == asset_meta.selected_region_name
                ),
                -1,
            )
        has_saved_camera = asset_meta.camera is not None
        if asset_meta.camera is not None:
            doc.camera = CameraState(
                x=asset_meta.camera.x,
                y=asset_meta.camera.y,
                zoom=asset_meta.camera.zoom,
            )

        self.store_active_camera(immediate=True)
        self.project.workspace.add(doc)
        self._bind_active_tab()
        self.project.workspace.select_tab_externally(
            self.project.workspace.active_index
        )
        if not has_saved_camera:
            self.image_canvas.fit_asset()
            self.store_active_camera(immediate=False)
        self.image_canvas.reset()
        self._switch_canvas_to(DocumentKind.IMAGE)
        self.project.ui.set_status(f"Opened {doc.title}", status=StatusType.INFO)
        return True

    def on_open_animation_request(self, path: str | Path) -> bool:
        target = Path(path).resolve()
        for index, doc in enumerate(self.project.workspace.tabs):
            if (
                doc.kind is DocumentKind.ANIMATION
                and isinstance(doc, AnimationDocument)
                and doc.file_path is not None
                and doc.file_path.resolve() == target
            ):
                self.activate_tab(index)
                self.project.workspace.select_tab_externally(index)
                return True

        try:
            doc = AnimationDocument.load_from_file(target)
        except Exception as exc:
            logger.exception("Failed to open animation file %s", target)
            self.project.ui.set_status(
                f"Failed to open animation: {exc}", StatusType.ERROR
            )
            return False

        self.store_active_camera(immediate=True)
        self.project.workspace.add(doc)
        self._bind_active_tab()
        self.project.workspace.select_tab_externally(
            self.project.workspace.active_index
        )
        self._switch_canvas_to(DocumentKind.ANIMATION)
        self.animation_canvas.fit_animation()
        self.project.ui.set_status(f"Opened {doc.title}", status=StatusType.INFO)
        return True

    def on_new_animation(self, initial_dir: Path | None = None) -> bool:
        start_dir = (
            initial_dir if initial_dir is not None else self.project.project_root
        )
        chosen = ask_save_json(
            title="New Animation File",
            initial_dir=start_dir,
            default_name="animations.json",
        )
        if chosen is None:
            return False

        doc = AnimationDocument.new_empty(chosen)
        try:
            doc.save(chosen)
        except OSError as exc:
            logger.exception("Failed to create animation file %s", chosen)
            self.project.ui.set_status(
                f"Failed to create animation: {exc}", StatusType.ERROR
            )
            return False

        self.bus.publish(events.APP_REFRESH_ASSETS)
        return self.on_open_animation_request(chosen)

    def on_new_map(self, initial_dir: Path | None = None) -> bool:
        """Create a new empty tilemap JSON file and open it in a tab."""
        start_dir = (
            initial_dir if initial_dir is not None else self.project.project_root
        )
        chosen = ask_save_json(
            title="New Map File",
            initial_dir=start_dir,
            default_name="map.json",
        )
        if chosen is None:
            return False

        defaults = (
            self.project.project.defaults if self.project.project is not None else None
        )
        doc = MapDocument.new_empty(defaults=defaults, path=chosen)
        try:
            self.save_map_sync(doc, chosen)
        except Exception as exc:
            logger.exception("Failed to create map file %s", chosen)
            self.project.ui.set_status(f"Failed to create map: {exc}", StatusType.ERROR)
            return False

        self.bus.publish(events.APP_REFRESH_ASSETS)
        return self.on_open_map(chosen)

    def on_open_map(self, path: str | Path | None = None) -> bool:
        """Open an existing tilemap JSON file (prompting if ``path`` is ``None``)."""
        target_path: Path | None
        if path is None:
            target_path = ask_open_json(
                title="Open Map File",
                initial_dir=self.project.project_root,
            )
            if target_path is None:
                return False
        else:
            target_path = Path(path)

        target = target_path.resolve()
        for index, doc in enumerate(self.project.workspace.tabs):
            if (
                doc.kind is DocumentKind.MAP
                and isinstance(doc, MapDocument)
                and doc.file_path is not None
                and doc.file_path.resolve() == target
            ):
                self.activate_tab(index)
                self.project.workspace.select_tab_externally(index)
                return True

        try:
            doc = load_map_document(target)
        except Exception as exc:
            logger.exception("Failed to open map file %s", target)
            self.project.ui.set_status(f"Failed to open map: {exc}", StatusType.ERROR)
            return False

        map_meta = self.metadata.load_map(doc.file_path, session_id=doc.session_id)
        doc.grid = map_meta.grid.clone()
        doc.map_assets_visible = map_meta.map_assets_visible
        doc.map_assets_thumb_size = map_meta.map_assets_thumb_size
        if map_meta.active_layer in doc.layers:
            doc.active_layer_id = map_meta.active_layer
        if (
            map_meta.selected_tileset_gid == 0
            or map_meta.selected_tileset_gid in doc.tilesets
        ):
            doc.active_gid = map_meta.selected_tileset_gid
        doc.inspector_context = map_meta.inspector_context
        has_saved_camera = map_meta.camera is not None
        if map_meta.camera is not None:
            doc.camera = CameraState(
                x=map_meta.camera.x,
                y=map_meta.camera.y,
                zoom=map_meta.camera.zoom,
            )

        self.store_active_camera(immediate=True)
        self.project.workspace.add(doc)
        self._bind_active_tab()
        self.project.workspace.select_tab_externally(
            self.project.workspace.active_index
        )
        self._switch_canvas_to(DocumentKind.MAP)
        if not has_saved_camera:
            self.map_canvas.fit_map()
            self.store_active_camera(immediate=False)
        self.project.ui.set_status(f"Opened {doc.title}", status=StatusType.INFO)
        return True

    def save_tab(self, index: int, *, force_sync: bool = False) -> bool:
        """Save the document at ``index`` without changing the active tab."""
        tabs = self.project.workspace.tabs
        if not (0 <= index < len(tabs)):
            return False
        doc = tabs[index]
        if isinstance(doc, MapDocument):
            self.save_doc_metadata(doc, immediate=True)
            if force_sync:
                try:
                    self.save_map_sync(doc)
                except Exception as exc:
                    logger.exception("Failed to save map %s", doc.title)
                    self.project.ui.set_status(f"Save failed: {exc}", StatusType.ERROR)
                    return False
                return True
            return self._save_map_async(doc)

        was_created = isinstance(doc, ImageDocument) and doc.is_created
        try:
            if isinstance(doc, ImageDocument):
                base_dir = self.project.project.resolve_assets_dir(
                    self.project.project_root
                )
                saved_path = doc.save(base_dir=base_dir)
            else:
                saved_path = doc.save()
        except Exception as exc:
            logger.exception("Failed to save document %s", doc.title)
            self.project.ui.set_status(f"Save failed: {exc}", StatusType.ERROR)
            return False
        if isinstance(doc, ImageDocument):
            if doc.error_message:
                self.project.ui.set_status(doc.error_message, StatusType.ERROR)
                doc.error_message = None
                return False
            self.save_doc_metadata(doc, immediate=True)
            self.assets.sync_image_document(doc)
            if not was_created:
                self.bus.publish(events.APP_REFRESH_ASSETS)
        self.project.ui.set_status(f"Saved {saved_path.name}", status=StatusType.INFO)
        return True

    def save_active(self, *, force_sync: bool = False) -> bool:
        """Save the active document, returning ``True`` when saved/queued."""
        idx = self.project.workspace.active_index
        if idx < 0:
            return False
        return self.save_tab(idx, force_sync=force_sync)

    def save_active_as(self) -> bool:
        """Prompt for a new path and save the active map or animation document."""
        doc = self.project.workspace.active
        if doc is None:
            return False
        if isinstance(doc, ImageDocument):
            self.project.ui.set_status(
                "Save As is only supported for Map and Animation documents.",
                StatusType.WARNING,
            )
            return False

        default_name = doc.path.name if doc.path is not None else f"{doc.title}.json"
        start_dir = (
            doc.path.parent if doc.path is not None else self.project.project_root
        )
        chosen = ask_save_json(
            title=f"Save {doc.title} As",
            initial_dir=start_dir,
            default_name=default_name,
        )
        if chosen is None:
            return False

        old_path = doc.path
        try:
            saved_path = (
                self.save_map_sync(doc, chosen)
                if isinstance(doc, MapDocument)
                else doc.save(chosen)
            )
        except Exception as exc:
            logger.exception("Failed to save document %s to %s", doc.title, chosen)
            self.project.ui.set_status(f"Save As failed: {exc}", StatusType.ERROR)
            return False

        if isinstance(doc, AnimationDocument):
            self.metadata.migrate_animation(
                old_path, saved_path, session_id=doc.session_id
            )
        elif isinstance(doc, MapDocument):
            self.metadata.migrate_map(old_path, saved_path, session_id=doc.session_id)

        self.bus.publish(events.APP_REFRESH_ASSETS)
        self.project.ui.set_status(f"Saved as {saved_path.name}", StatusType.INFO)
        return True

    def update(
        self,
        dt: float,
        *,
        imgui_wants_mouse: bool = False,
        imgui_wants_keyboard: bool = False,
    ) -> None:
        doc = self.project.workspace.active
        if doc is None:
            return
        canvas = self._canvas_for_kind(doc.kind)
        if canvas is not None:
            canvas.imgui_wants_mouse = imgui_wants_mouse
            canvas.imgui_wants_keyboard = imgui_wants_keyboard
            canvas.update(dt)

    def render_submit(self, renderer: plyunit.Renderer) -> None:
        doc = self.project.workspace.active
        if doc is None:
            return
        canvas = self._canvas_for_kind(doc.kind)
        if canvas is not None:
            canvas.render_submit(renderer)

    def activate_tab(self, index: int) -> None:
        if index == self.project.workspace.active_index:
            return
        prev_kind = (
            self.project.workspace.active.kind
            if self.project.workspace.active is not None
            else None
        )
        self.store_active_camera(immediate=True)
        if self.project.workspace.activate(index):
            self._bind_active_tab()
        active = self.project.workspace.active
        if active is None or prev_kind == active.kind:
            return
        self._switch_canvas_to(active.kind)

    def close_tab(self, index: int, *, force: bool = False) -> bool:
        if not (0 <= index < len(self.project.workspace.tabs)):
            return False

        tab = self.project.workspace.tabs[index]
        if tab.dirty and not force:
            self._close_prompt_index = index
            self.bus.publish(events.TAB_CLOSE_CONFIRM_REQUESTED, index)
            return False

        was_active = index == self.project.workspace.active_index
        if was_active:
            self.store_active_camera(immediate=True)
            self.save_doc_metadata(tab, immediate=True)
        self.project.workspace.close(index)
        if self._close_prompt_index is not None:
            if self._close_prompt_index == index:
                self._close_prompt_index = None
            elif index < self._close_prompt_index:
                self._close_prompt_index -= 1
        if isinstance(tab, ImageDocument):
            self.image_canvas.clear_preview()
        if self.project.workspace.is_empty:
            self._switch_canvas_to(None)
        elif was_active:
            self._bind_active_tab()
            active = self.project.workspace.active
            self._switch_canvas_to(active.kind if active is not None else None)
        return True

    def close_tabs_for_path(self, path: Path) -> None:
        """Force-close any open tabs pointing to ``path`` (e.g. after deletion)."""
        resolved = path.resolve()
        for idx in range(len(self.project.workspace.tabs) - 1, -1, -1):
            tab = self.project.workspace.tabs[idx]
            if tab.path is not None and tab.path.resolve() == resolved:
                self.close_tab(idx, force=True)

    def close_other_tabs(self, keep_index: int) -> None:
        tabs = self.project.workspace.tabs
        if not (0 <= keep_index < len(tabs)):
            return
        keep_doc = tabs[keep_index]
        for idx in range(len(tabs) - 1, -1, -1):
            if tabs[idx] is keep_doc:
                continue
            if not self.close_tab(idx):
                break

    def close_all_tabs(self) -> None:
        for idx in range(len(self.project.workspace.tabs) - 1, -1, -1):
            if not self.close_tab(idx):
                break

    def _bind_active_tab(self) -> None:
        self.image_canvas.clear_preview()
        doc = self.project.workspace.active
        if doc is None:
            return
        self.camera.center_on(doc.camera.x, doc.camera.y)
        self.camera.set_zoom(doc.camera.zoom)
        if isinstance(doc, MapDocument):
            map_meta = self.metadata.load_map(doc.file_path, session_id=doc.session_id)
            self.map_canvas.editor_state.active_tool = map_meta.active_tool
            self.map_canvas.editor_state.snap_enabled = map_meta.snap_enabled
            self.map_canvas.editor_state.physics_snap_px = map_meta.physics_snap_px
            self.map_canvas.sync_from_document(doc)
            self.map_canvas.reset()
        elif isinstance(doc, ImageDocument):
            self.image_canvas.reset()
        elif isinstance(doc, AnimationDocument):
            self.animation_canvas.reset()

    def on_handle_tab_actions(self, actions: list[TabAction]) -> None:
        for action in actions:
            if action.kind is TabActionKind.ACTIVATE:
                self.activate_tab(action.index)
            elif action.kind is TabActionKind.CLOSE:
                self.close_tab(action.index, force=action.force)
            elif action.kind is TabActionKind.SAVE:
                self.save_tab(action.index)
            elif action.kind is TabActionKind.CLOSE_OTHERS:
                self.close_other_tabs(action.index)
            elif action.kind is TabActionKind.CLOSE_ALL:
                self.close_all_tabs()
            elif action.kind is TabActionKind.NEW_MAP:
                self.on_new_map()

    def save_doc_metadata(self, doc: Any, *, immediate: bool = True) -> None:
        """Capture and persist current editor metadata for a map or asset doc."""
        if isinstance(doc, MapDocument):
            editor_state = self.map_canvas.editor_state
            self.metadata.update_map_state(
                doc.file_path,
                session_id=doc.session_id,
                grid=doc.grid,
                active_layer=doc.active_layer_id,
                active_tool=editor_state.active_tool,
                snap_enabled=editor_state.snap_enabled,
                physics_snap_px=editor_state.physics_snap_px,
                selected_tileset_gid=doc.active_gid,
                inspector_context=doc.inspector_context,
                map_assets_visible=doc.map_assets_visible,
                map_assets_thumb_size=doc.map_assets_thumb_size,
                immediate=immediate,
            )
            self.metadata.update_map_camera(
                doc.file_path,
                doc.camera,
                session_id=doc.session_id,
                immediate=immediate,
            )
        elif isinstance(doc, ImageDocument):
            selected_name = (
                doc.regions[doc.selected_region].texture_id
                if 0 <= doc.selected_region < len(doc.regions)
                else None
            )
            self.metadata.update_asset_state(
                doc.image_path,
                session_id=doc.session_id,
                grid=doc.grid,
                show_grid=doc.show_grid,
                show_region_labels=doc.show_region_labels,
                selected_region_name=selected_name,
                immediate=immediate,
            )
            self.metadata.update_asset_camera(
                doc.image_path,
                doc.camera,
                session_id=doc.session_id,
                immediate=immediate,
            )

    def store_active_camera(self, *, immediate: bool = False) -> None:
        doc = self.project.workspace.active
        if doc is None:
            return
        doc.camera.x = float(self.camera.pos[0])
        doc.camera.y = float(self.camera.pos[1])
        doc.camera.zoom = float(self.camera.zoom)
        if isinstance(doc, MapDocument):
            self.metadata.update_map_camera(
                doc.file_path,
                doc.camera,
                session_id=doc.session_id,
                immediate=immediate,
            )
        elif isinstance(doc, ImageDocument):
            self.metadata.update_asset_camera(
                doc.image_path,
                doc.camera,
                session_id=doc.session_id,
                immediate=immediate,
            )
