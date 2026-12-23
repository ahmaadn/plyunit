"""Document tab lifecycle, open/save coordination, and canvas routing.

``EditorApp`` is the single owner of ``events.APP_SAVE`` and calls
:meth:`DocumentService.save_active`; this service intentionally does NOT
subscribe to ``APP_SAVE`` itself (preventing duplicate save invocations).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

import plyunit
from scripts.core import events
from scripts.core.models.animation_document import AnimationDocument
from scripts.core.models.asset_document import ImageDocument
from scripts.core.models.document import DocumentKind
from scripts.core.models.map_document import MapDocument
from scripts.core.models.tab_actions import TabAction, TabActionKind
from scripts.core.models.ui import StatusType
from scripts.services.dialog_service import ask_open_json, ask_save_json
from scripts.services.map_io_service import (
    MapIOService,
    bake_and_write_map,
    build_raw_map_dict,
    load_map_document,
)

if TYPE_CHECKING:
    from scripts.services.asset_service import AssetService
    from scripts.services.job_service import JobService
    from scripts.services.project_service import ProjectService

__all__ = ("CanvasControllerPort", "DocumentService")

logger = logging.getLogger(__name__)


class CanvasControllerPort(Protocol):
    """Minimal canvas interface driven by :class:`DocumentService`."""

    imgui_wants_mouse: bool
    imgui_wants_keyboard: bool

    def set_active(self) -> None: ...
    def disable(self) -> None: ...
    def reset(self) -> None: ...
    def update(self, dt: float) -> None: ...
    def render_submit(self, renderer: Any) -> None: ...


class DocumentService(plyunit.ServiceUnit):
    """Owns tab switching, document open/save, async map baking, and camera sync."""

    def __init__(
        self,
        *,
        project: ProjectService | None = None,
        assets: AssetService | None = None,
        bus: plyunit.EventBus | None = None,
        camera: Any = None,
        image_canvas: Any = None,
        animation_canvas: Any = None,
        map_canvas: Any = None,
        map_io: MapIOService | None = None,
        jobs: JobService | None = None,
    ) -> None:
        super().__init__("DocumentService", tags={"service", "document_service"})
        self.project: ProjectService | None = project
        self.assets: AssetService | None = assets
        self.bus: plyunit.EventBus | None = bus
        self.camera: Any = camera
        self.image_canvas: Any = image_canvas
        self.animation_canvas: Any = animation_canvas
        self.map_canvas: Any = map_canvas
        self.map_io: MapIOService | None = map_io
        self.jobs: JobService | None = jobs
        self._close_prompt_index: int | None = None
        self._subscribed: bool = False
        self._save_generation: dict[int, int] = {}

    def bind(
        self,
        *,
        project: ProjectService,
        assets: AssetService,
        bus: plyunit.EventBus,
        camera: Any,
        image_canvas: Any,
        animation_canvas: Any,
        map_canvas: Any = None,
        map_io: MapIOService | None = None,
        jobs: JobService | None = None,
    ) -> None:
        """Wire runtime dependencies and subscribe to tab/document intents."""
        self.project = project
        self.assets = assets
        self.bus = bus
        self.camera = camera
        self.image_canvas = image_canvas
        self.animation_canvas = animation_canvas
        self.map_canvas = map_canvas
        self.map_io = map_io
        self.jobs = jobs
        self.subscribe()

    def subscribe(self) -> None:
        if self._subscribed or self.bus is None:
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
        if not self._subscribed or self.bus is None:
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
        if self.bus is not None:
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
        if self.project is not None:
            self.project.ui.set_status(msg, status=StatusType.INFO)

    def save_map_sync(self, doc: MapDocument, path: Path | None = None) -> Path:
        """Synchronously bake physics and write ``doc`` atomically to disk."""
        target = path or doc.file_path
        if target is None:
            raise ValueError("Map document has no save path")
        resolved = target.resolve()
        snapshot_rev = doc.revision
        save_gen = self._next_save_gen(doc)
        auto_clear = (
            self.project.project.auto_clear_empty_chunks
            if self.project is not None
            else False
        )
        raw_dict = (
            self.map_io.build_snapshot(doc, clear_empty_chunks=auto_clear)
            if self.map_io is not None
            else build_raw_map_dict(doc, clear_empty_chunks=auto_clear)
        )
        baked_all = (
            self.map_io.bake_and_save(raw_dict, resolved)
            if self.map_io is not None
            else bake_and_write_map(raw_dict, resolved)
        )
        self._apply_baked_result(doc, resolved, snapshot_rev, save_gen, baked_all)
        return resolved

    def _save_map_async(self, doc: MapDocument, path: Path | None = None) -> bool:
        assert self.project is not None
        target = path or doc.file_path
        if target is None:
            self.project.ui.set_status(
                "Map document has no save path", StatusType.ERROR
            )
            return False
        resolved = target.resolve()
        if self.jobs is None:
            try:
                self.save_map_sync(doc, resolved)
            except Exception as exc:
                logger.exception("Failed to save map %s", resolved)
                self.project.ui.set_status(f"Save failed: {exc}", StatusType.ERROR)
                return False
            return True

        snapshot_rev = doc.revision
        save_gen = self._next_save_gen(doc)
        auto_clear = self.project.project.auto_clear_empty_chunks
        raw_dict = (
            self.map_io.build_snapshot(doc, clear_empty_chunks=auto_clear)
            if self.map_io is not None
            else build_raw_map_dict(doc, clear_empty_chunks=auto_clear)
        )
        doc.is_baking = True
        self._publish_bake_status(True, f"Baking {resolved.name}...")
        self.project.ui.set_status(
            f"Baking physics for {resolved.name}...", StatusType.INFO
        )

        map_io = self.map_io

        def _work() -> dict[str, dict[str, dict[str, Any]]]:
            if map_io is not None:
                return map_io.bake_and_save(raw_dict, resolved)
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
            if self.project is not None:
                self.project.ui.set_status(msg, status=StatusType.ERROR)

        self.jobs.submit(_work, _on_done, _on_error)
        return True

    def on_open_asset_request(self, asset_id: str) -> bool:
        assert self.project is not None and self.assets is not None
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
        self.store_active_camera()
        self.project.workspace.add(doc)
        self._bind_active_tab()
        self.project.workspace.select_tab_externally(
            self.project.workspace.active_index
        )
        if self.image_canvas is not None:
            self.image_canvas.fit_asset()
            self.image_canvas.reset()
        self._switch_canvas_to(DocumentKind.IMAGE)
        self.project.ui.set_status(f"Opened {doc.title}", status=StatusType.INFO)
        return True

    def on_open_animation_request(self, path: str | Path) -> bool:
        assert self.project is not None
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

        self.store_active_camera()
        self.project.workspace.add(doc)
        self._bind_active_tab()
        self.project.workspace.select_tab_externally(
            self.project.workspace.active_index
        )
        self._switch_canvas_to(DocumentKind.ANIMATION)
        if self.animation_canvas is not None:
            self.animation_canvas.fit_animation()
        self.project.ui.set_status(f"Opened {doc.title}", status=StatusType.INFO)
        return True

    def on_new_animation(self, initial_dir: Path | None = None) -> bool:
        assert self.project is not None and self.bus is not None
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
        assert self.project is not None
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

        if self.bus is not None:
            self.bus.publish(events.APP_REFRESH_ASSETS)
        return self.on_open_map(chosen)

    def on_open_map(self, path: str | Path | None = None) -> bool:
        """Open an existing tilemap JSON file (prompting if ``path`` is ``None``)."""
        assert self.project is not None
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
            doc = (
                self.map_io.load(target)
                if self.map_io is not None
                else load_map_document(target)
            )
        except Exception as exc:
            logger.exception("Failed to open map file %s", target)
            self.project.ui.set_status(f"Failed to open map: {exc}", StatusType.ERROR)
            return False

        self.store_active_camera()
        self.project.workspace.add(doc)
        self._bind_active_tab()
        self.project.workspace.select_tab_externally(
            self.project.workspace.active_index
        )
        self._switch_canvas_to(DocumentKind.MAP)
        if self.map_canvas is not None:
            self.map_canvas.fit_map()
        self.project.ui.set_status(f"Opened {doc.title}", status=StatusType.INFO)
        return True

    def save_tab(self, index: int, *, force_sync: bool = False) -> bool:
        """Save the document at ``index`` without changing the active tab."""
        assert self.project is not None
        tabs = self.project.workspace.tabs
        if not (0 <= index < len(tabs)):
            return False
        doc = tabs[index]
        if isinstance(doc, MapDocument):
            if force_sync or self.jobs is None:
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
            if self.assets is not None:
                self.assets.sync_image_document(doc)
            if not was_created and self.bus is not None:
                self.bus.publish(events.APP_REFRESH_ASSETS)
        self.project.ui.set_status(f"Saved {saved_path.name}", status=StatusType.INFO)
        return True

    def save_active(self, *, force_sync: bool = False) -> bool:
        """Save the active document, returning ``True`` when saved/queued."""
        assert self.project is not None
        idx = self.project.workspace.active_index
        if idx < 0:
            return False
        return self.save_tab(idx, force_sync=force_sync)

    def save_active_as(self) -> bool:
        """Prompt for a new path and save the active map or animation document."""
        assert self.project is not None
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

        if self.bus is not None:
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
        if self.project is None:
            return
        doc = self.project.workspace.active
        if doc is None:
            return
        canvas = self._canvas_for_kind(doc.kind)
        if canvas is not None:
            canvas.imgui_wants_mouse = imgui_wants_mouse
            canvas.imgui_wants_keyboard = imgui_wants_keyboard
            canvas.update(dt)

    def render_submit(self, renderer: plyunit.Renderer) -> None:
        if self.project is None:
            return
        doc = self.project.workspace.active
        if doc is None:
            return
        canvas = self._canvas_for_kind(doc.kind)
        if canvas is not None:
            canvas.render_submit(renderer)

    def activate_tab(self, index: int) -> None:
        assert self.project is not None
        if index == self.project.workspace.active_index:
            return
        prev_kind = (
            self.project.workspace.active.kind
            if self.project.workspace.active is not None
            else None
        )
        self.store_active_camera()
        if self.project.workspace.activate(index):
            self._bind_active_tab()
        active = self.project.workspace.active
        if active is None or prev_kind == active.kind:
            return
        self._switch_canvas_to(active.kind)

    def close_tab(self, index: int, *, force: bool = False) -> bool:
        assert self.project is not None
        if not (0 <= index < len(self.project.workspace.tabs)):
            return False

        tab = self.project.workspace.tabs[index]
        if tab.dirty and not force:
            self._close_prompt_index = index
            if self.bus is not None:
                self.bus.publish(events.TAB_CLOSE_CONFIRM_REQUESTED, index)
            return False

        was_active = index == self.project.workspace.active_index
        self.project.workspace.close(index)
        self._close_prompt_index = None
        if isinstance(tab, ImageDocument) and self.image_canvas is not None:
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
        assert self.project is not None
        resolved = path.resolve()
        for idx in range(len(self.project.workspace.tabs) - 1, -1, -1):
            tab = self.project.workspace.tabs[idx]
            if tab.path is not None and tab.path.resolve() == resolved:
                self.close_tab(idx, force=True)

    def close_other_tabs(self, keep_index: int) -> None:
        assert self.project is not None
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
        assert self.project is not None
        for idx in range(len(self.project.workspace.tabs) - 1, -1, -1):
            if not self.close_tab(idx):
                break

    def _bind_active_tab(self) -> None:
        assert self.project is not None
        if self.image_canvas is not None:
            self.image_canvas.clear_preview()
        doc = self.project.workspace.active
        if doc is None:
            return
        if self.camera is not None:
            self.camera.center_on(doc.camera.x, doc.camera.y)
            self.camera.set_zoom(doc.camera.zoom)
        if isinstance(doc, MapDocument):
            if self.map_canvas is not None:
                self.map_canvas.sync_from_document(doc)
                self.map_canvas.reset()
        elif isinstance(doc, ImageDocument) and self.image_canvas is not None:
            self.image_canvas.reset()
        elif isinstance(doc, AnimationDocument) and self.animation_canvas is not None:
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

    def store_active_camera(self) -> None:
        assert self.project is not None
        doc = self.project.workspace.active
        if doc is None or self.camera is None:
            return
        doc.camera.x = float(self.camera.pos[0])
        doc.camera.y = float(self.camera.pos[1])
        doc.camera.zoom = float(self.camera.zoom)
