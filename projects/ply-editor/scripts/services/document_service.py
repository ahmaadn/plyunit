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

if TYPE_CHECKING:
    from scripts.services.asset_service import AssetService
    from scripts.services.project_service import ProjectService
    from scripts.services.scene_gateway import SceneGateway
    from scripts.services.selection_service import SelectionService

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
    """Owns tab switching, document open/save, and camera/scene synchronization."""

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
        scene_gateway: SceneGateway | None = None,
        selection: SelectionService | None = None,
    ) -> None:
        super().__init__("DocumentService", tags={"service", "document_service"})
        self.project: ProjectService | None = project
        self.assets: AssetService | None = assets
        self.bus: plyunit.EventBus | None = bus
        self.camera: Any = camera
        self.image_canvas: Any = image_canvas
        self.animation_canvas: Any = animation_canvas
        self.map_canvas: Any = map_canvas
        self.scene_gateway: SceneGateway | None = scene_gateway
        self.selection: SelectionService | None = selection
        self._close_prompt_index: int | None = None
        self._subscribed: bool = False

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
        scene_gateway: SceneGateway | None = None,
        selection: SelectionService | None = None,
    ) -> None:
        """Wire runtime dependencies and subscribe to tab/document intents."""
        self.project = project
        self.assets = assets
        self.bus = bus
        self.camera = camera
        self.image_canvas = image_canvas
        self.animation_canvas = animation_canvas
        self.map_canvas = map_canvas
        self.scene_gateway = scene_gateway
        self.selection = selection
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

    def store_active_map_snapshot(self) -> None:
        """Persist the live ``SceneGateway`` tree into the active ``MapDocument``."""
        if self.project is None or self.scene_gateway is None:
            return
        doc = self.project.workspace.active
        if isinstance(doc, MapDocument):
            doc.nodes_snapshot = self.scene_gateway.export_nodes()

    def _load_active_map_snapshot(self) -> None:
        if self.project is None or self.scene_gateway is None:
            return
        doc = self.project.workspace.active
        if isinstance(doc, MapDocument):
            self.scene_gateway.load_nodes(doc.nodes_snapshot)
            if self.map_canvas is not None:
                self.map_canvas.sync_from_document(doc)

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
        self.store_active_map_snapshot()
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
        self.store_active_map_snapshot()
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
        """Create a new empty map JSON file and open it in a tab."""
        assert self.project is not None
        start_dir = (
            initial_dir if initial_dir is not None else self.project.project_root
        )
        chosen = ask_save_json(
            title="New Map File",
            initial_dir=start_dir,
            default_name="scene.json",
        )
        if chosen is None:
            return False

        doc = MapDocument.new_empty(chosen)
        try:
            doc.save(chosen)
        except OSError as exc:
            logger.exception("Failed to create map file %s", chosen)
            self.project.ui.set_status(f"Failed to create map: {exc}", StatusType.ERROR)
            return False

        if self.bus is not None:
            self.bus.publish(events.APP_REFRESH_ASSETS)
        return self.on_open_map(chosen)

    def on_open_map(self, path: str | Path | None = None) -> bool:
        """Open an existing map/scene JSON file (prompting if ``path`` is ``None``)."""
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
            doc = MapDocument.load_from_file(target)
        except Exception as exc:
            logger.exception("Failed to open map file %s", target)
            self.project.ui.set_status(f"Failed to open map: {exc}", StatusType.ERROR)
            return False

        self.store_active_camera()
        self.store_active_map_snapshot()
        self.project.workspace.add(doc)
        self._bind_active_tab()
        self.project.workspace.select_tab_externally(
            self.project.workspace.active_index
        )
        self._switch_canvas_to(DocumentKind.MAP)
        self.project.ui.set_status(f"Opened {doc.title}", status=StatusType.INFO)
        return True

    def save_tab(self, index: int) -> bool:
        """Save the document at ``index`` without changing the active tab."""
        assert self.project is not None
        tabs = self.project.workspace.tabs
        if not (0 <= index < len(tabs)):
            return False
        doc = tabs[index]
        is_active = index == self.project.workspace.active_index
        if (
            is_active
            and isinstance(doc, MapDocument)
            and self.scene_gateway is not None
        ):
            doc.nodes_snapshot = self.scene_gateway.export_nodes()
        try:
            saved_path = doc.save()
        except Exception as exc:
            logger.exception("Failed to save document %s", doc.title)
            self.project.ui.set_status(f"Save failed: {exc}", StatusType.ERROR)
            return False
        if isinstance(doc, ImageDocument) and doc.error_message:
            self.project.ui.set_status(doc.error_message, StatusType.ERROR)
            doc.error_message = None
            return False
        self.project.ui.set_status(f"Saved {saved_path.name}", status=StatusType.INFO)
        return True

    def save_active(self) -> bool:
        """Save the active document, returning ``True`` when saved."""
        assert self.project is not None
        idx = self.project.workspace.active_index
        if idx < 0:
            return False
        return self.save_tab(idx)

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

        if isinstance(doc, MapDocument) and self.scene_gateway is not None:
            doc.nodes_snapshot = self.scene_gateway.export_nodes()
        try:
            saved_path = doc.save(chosen)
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
        self.store_active_map_snapshot()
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
            if self.selection is not None:
                self.selection.clear()
            if self.scene_gateway is not None:
                self.scene_gateway.clear()
        elif was_active:
            self._bind_active_tab()
            active = self.project.workspace.active
            self._switch_canvas_to(active.kind if active is not None else None)
        return True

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
        if self.selection is not None:
            self.selection.clear()
        if self.image_canvas is not None:
            self.image_canvas.clear_preview()
        doc = self.project.workspace.active
        if doc is None:
            if self.scene_gateway is not None:
                self.scene_gateway.clear()
            return
        if self.camera is not None:
            self.camera.center_on(doc.camera.x, doc.camera.y)
            self.camera.set_zoom(doc.camera.zoom)
        if isinstance(doc, MapDocument):
            self._load_active_map_snapshot()
            if self.map_canvas is not None:
                self.map_canvas.reset()
        else:
            if self.scene_gateway is not None:
                self.scene_gateway.clear()
            if isinstance(doc, ImageDocument) and self.image_canvas is not None:
                self.image_canvas.reset()
            elif (
                isinstance(doc, AnimationDocument) and self.animation_canvas is not None
            ):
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
