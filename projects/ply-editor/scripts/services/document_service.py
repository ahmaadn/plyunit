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
from scripts.core.models.tab_actions import TabAction, TabActionKind
from scripts.core.models.ui import StatusType
from scripts.services.dialog_service import ask_save_json

if TYPE_CHECKING:
    from scripts.services.asset_service import AssetService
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
    """Owns tab switching, document open/save, and camera synchronization."""

    def __init__(
        self,
        *,
        project: ProjectService | None = None,
        assets: AssetService | None = None,
        bus: plyunit.EventBus | None = None,
        camera: Any = None,
        image_canvas: Any = None,
        animation_canvas: Any = None,
    ) -> None:
        super().__init__("DocumentService", tags={"service", "document_service"})
        self.project: ProjectService | None = project
        self.assets: AssetService | None = assets
        self.bus: plyunit.EventBus | None = bus
        self.camera: Any = camera
        self.image_canvas: Any = image_canvas
        self.animation_canvas: Any = animation_canvas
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
    ) -> None:
        """Wire runtime dependencies and subscribe to tab/document intents."""
        self.project = project
        self.assets = assets
        self.bus = bus
        self.camera = camera
        self.image_canvas = image_canvas
        self.animation_canvas = animation_canvas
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
            events.APP_NEW_ANIMATION,
            self.on_new_animation,  # pyrefly: ignore [bad-argument-type]
        )

    def on_detach(self, app: Any) -> None:
        _ = app
        self.unsubscribe()

    @property
    def close_prompt_index(self) -> int | None:
        return self._close_prompt_index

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
            self.image_canvas.set_active()
        if self.animation_canvas is not None:
            self.animation_canvas.disable()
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
        if self.image_canvas is not None:
            self.image_canvas.disable()
        if self.animation_canvas is not None:
            self.animation_canvas.set_active()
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

    def save_active(self) -> bool:
        """Save the active document, returning ``True`` when saved."""
        assert self.project is not None
        doc = self.project.workspace.active
        if doc is None:
            return False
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
        if doc.kind is DocumentKind.IMAGE and self.image_canvas is not None:
            self.image_canvas.imgui_wants_mouse = imgui_wants_mouse
            self.image_canvas.imgui_wants_keyboard = imgui_wants_keyboard
            self.image_canvas.update(dt)
        elif doc.kind is DocumentKind.ANIMATION and self.animation_canvas is not None:
            self.animation_canvas.imgui_wants_mouse = imgui_wants_mouse
            self.animation_canvas.imgui_wants_keyboard = imgui_wants_keyboard
            self.animation_canvas.update(dt)

    def render_submit(self, renderer: plyunit.Renderer) -> None:
        if self.project is None:
            return
        doc = self.project.workspace.active
        if doc is None:
            return
        if doc.kind is DocumentKind.IMAGE and self.image_canvas is not None:
            self.image_canvas.render_submit(renderer)
        elif doc.kind is DocumentKind.ANIMATION and self.animation_canvas is not None:
            self.animation_canvas.render_submit(renderer)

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

        if prev_kind is DocumentKind.IMAGE and self.image_canvas is not None:
            self.image_canvas.disable()
        elif prev_kind is DocumentKind.ANIMATION and self.animation_canvas is not None:
            self.animation_canvas.disable()

        if active.kind is DocumentKind.IMAGE and self.image_canvas is not None:
            self.image_canvas.set_active()
        elif (
            active.kind is DocumentKind.ANIMATION and self.animation_canvas is not None
        ):
            self.animation_canvas.set_active()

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

        self.project.workspace.close(index)
        self._close_prompt_index = None
        if isinstance(tab, ImageDocument) and self.image_canvas is not None:
            self.image_canvas.clear_preview()
        if self.project.workspace.is_empty:
            if self.image_canvas is not None:
                self.image_canvas.disable()
            if self.animation_canvas is not None:
                self.animation_canvas.disable()
        else:
            self._bind_active_tab()
            active = self.project.workspace.active
            if active is not None and active.kind is DocumentKind.IMAGE:
                if self.animation_canvas is not None:
                    self.animation_canvas.disable()
                if self.image_canvas is not None:
                    self.image_canvas.set_active()
            elif active is not None and active.kind is DocumentKind.ANIMATION:
                if self.image_canvas is not None:
                    self.image_canvas.disable()
                if self.animation_canvas is not None:
                    self.animation_canvas.set_active()
        return True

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
        if isinstance(doc, ImageDocument) and self.image_canvas is not None:
            self.image_canvas.reset()
        elif isinstance(doc, AnimationDocument) and self.animation_canvas is not None:
            self.animation_canvas.reset()

    def on_handle_tab_actions(self, actions: list[TabAction]) -> None:
        for action in actions:
            if action.kind is TabActionKind.ACTIVATE:
                self.activate_tab(action.index)
            elif action.kind is TabActionKind.CLOSE:
                self.close_tab(action.index, force=action.force)

    def store_active_camera(self) -> None:
        assert self.project is not None
        doc = self.project.workspace.active
        if doc is None or self.camera is None:
            return
        doc.camera.x = float(self.camera.pos[0])
        doc.camera.y = float(self.camera.pos[1])
        doc.camera.zoom = float(self.camera.zoom)
