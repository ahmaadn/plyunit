"""Shared pytest configuration and fixtures for ply-editor tests."""

from __future__ import annotations

import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui

EDITOR_ROOT = Path(__file__).resolve().parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.canvases.animation_canvas import AnimationCanvas  # noqa: E402
from scripts.canvases.map_canvas._grid import EditorGrid  # noqa: E402
from scripts.canvases.image_canvas import ImageCanvas  # noqa: E402
from scripts.canvases.map_canvas import MapCanvas  # noqa: E402
from scripts.canvases.map_canvas._chunk_cache import MapChunkCache  # noqa: E402
from scripts.services.region_overlay import RegionOverlay  # noqa: E402
from scripts.utils.clipboard import ClipboardService  # noqa: E402
from scripts.services.documents import DocumentService  # noqa: E402
from scripts.core.models.editor_state import EditorStateService  # noqa: E402
from scripts.utils.file_tree import FileTree  # noqa: E402
from scripts.services.history import HistoryService  # noqa: E402
from scripts.services.jobs import JobService  # noqa: E402
from scripts.services.logs import LogService  # noqa: E402
from scripts.services.metadata import MetadataService  # noqa: E402
from scripts.services.play import PlayService  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.ui.screens.editor_screen import EditorScreen  # noqa: E402


class FakeRawTexture:
    """Minimal texture handle compatible with ``imgui.ImTextureRef``."""

    def __init__(self, tex_id: int = 1, width: int = 32, height: int = 32) -> None:
        self.id = tex_id
        self.width = width
        self.height = height


class FakeTexture:
    """Minimal ``Texture2D`` test double."""

    def __init__(
        self,
        tex_id: int = 1,
        width: int = 32,
        height: int = 32,
        source_rect: tuple[float, float, float, float] | None = None,
    ) -> None:
        self.raw_texture = FakeRawTexture(tex_id=tex_id, width=width, height=height)
        self.source_rect = source_rect or (0.0, 0.0, float(width), float(height))


@pytest.fixture
def imgui_ctx() -> Generator[None]:
    """Create and tear down an isolated Dear ImGui context."""
    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(1280.0, 720.0)
        yield
    finally:
        imgui.destroy_context(ctx)


@pytest.fixture
def project_service(tmp_path: Path) -> ProjectService:
    """Construct a ``ProjectService`` isolated from ``data/settings.json``."""
    return ProjectService(global_config_path=tmp_path / "settings.json")


def make_project_service(tmp_path: Path) -> ProjectService:
    """Helper to create an isolated ``ProjectService`` in tests with custom paths."""
    return ProjectService(global_config_path=tmp_path / "settings.json")


def make_metadata_service(
    project: ProjectService | None = None,
    *,
    tmp_path: Path | None = None,
    debounce_seconds: float = 0.5,
) -> MetadataService:
    """Helper to create a ``MetadataService`` bound to ``project``."""
    proj = project if project is not None else make_project_service(tmp_path or Path())
    return MetadataService(project=proj, debounce_seconds=debounce_seconds)


def make_map_canvas(
    *,
    project: Any = None,
    metadata: Any = None,
    history: Any = None,
    camera: Any = None,
    bus: Any = None,
    assets: Any = None,
    input_svc: Any = None,
    mouse: Any = None,
    viewport: Any = None,
    editor_state: Any = None,
    grid: EditorGrid | None = None,
    chunk_cache: MapChunkCache | None = None,
) -> MapCanvas:
    """Build a ``MapCanvas`` with explicit test collaborators."""
    proj = project if project is not None else MagicMock()
    meta = metadata if metadata is not None else MagicMock()
    return MapCanvas(
        project=proj,
        metadata=meta,
        history=history if history is not None else MagicMock(),
        camera=camera if camera is not None else MagicMock(),
        bus=bus if bus is not None else plyunit.EventBus(),
        assets=assets if assets is not None else MagicMock(),
        input_svc=input_svc if input_svc is not None else MagicMock(),
        mouse=mouse if mouse is not None else MagicMock(),
        viewport=viewport if viewport is not None else MagicMock(),
        editor_state=editor_state if editor_state is not None else EditorStateService(),
        grid=grid,
        chunk_cache=chunk_cache,
    )


def make_image_canvas(
    region_overlay: RegionOverlay | None = None,
    *,
    project: Any = None,
    metadata: Any = None,
    history: Any = None,
    camera: Any = None,
    bus: Any = None,
    assets: Any = None,
    input_svc: Any = None,
    mouse: Any = None,
    viewport: Any = None,
) -> ImageCanvas:
    """Build an ``ImageCanvas`` with explicit test collaborators."""
    proj = project if project is not None else MagicMock()
    meta = metadata if metadata is not None else MagicMock()
    hist = history if history is not None else MagicMock()
    cam = camera if camera is not None else MagicMock()
    m = mouse if mouse is not None else MagicMock()
    overlay = (
        region_overlay
        if region_overlay is not None
        else RegionOverlay(project=proj, history=hist, camera=cam, mouse=m)
    )
    return ImageCanvas(
        overlay,
        project=proj,
        metadata=meta,
        history=hist,
        camera=cam,
        bus=bus if bus is not None else plyunit.EventBus(),
        assets=assets if assets is not None else MagicMock(),
        input_svc=input_svc if input_svc is not None else MagicMock(),
        mouse=m,
        viewport=viewport if viewport is not None else MagicMock(),
    )


def make_animation_canvas(
    *,
    project: Any = None,
    camera: Any = None,
    bus: Any = None,
    assets: Any = None,
    input_svc: Any = None,
    mouse: Any = None,
    viewport: Any = None,
) -> AnimationCanvas:
    """Build an ``AnimationCanvas`` with explicit test collaborators."""
    return AnimationCanvas(
        project=project if project is not None else MagicMock(),
        camera=camera if camera is not None else MagicMock(),
        bus=bus if bus is not None else plyunit.EventBus(),
        assets=assets if assets is not None else MagicMock(),
        input_svc=input_svc if input_svc is not None else MagicMock(),
        mouse=mouse if mouse is not None else MagicMock(),
        viewport=viewport if viewport is not None else MagicMock(),
    )


def make_document_service(
    *,
    project: Any,
    bus: plyunit.EventBus,
    metadata: Any = None,
    assets: Any = None,
    camera: Any = None,
    image_canvas: Any = None,
    animation_canvas: Any = None,
    map_canvas: Any = None,
    jobs: Any = None,
) -> DocumentService:
    """Build a ``DocumentService`` with explicit test collaborators."""
    meta = (
        metadata
        if metadata is not None
        else (
            MetadataService(project=project)
            if isinstance(project, ProjectService)
            else MagicMock()
        )
    )
    default_map_canvas = MagicMock()
    default_map_canvas.editor_state = EditorStateService()
    return DocumentService(
        project=project,
        metadata=meta,
        assets=assets if assets is not None else MagicMock(),
        bus=bus,
        camera=camera if camera is not None else MagicMock(),
        image_canvas=image_canvas if image_canvas is not None else MagicMock(),
        animation_canvas=(
            animation_canvas if animation_canvas is not None else MagicMock()
        ),
        map_canvas=map_canvas if map_canvas is not None else default_map_canvas,
        jobs=jobs if jobs is not None else JobService(),
    )


def make_editor_screen(
    project: ProjectService,
    bus: plyunit.EventBus,
    *,
    metadata: MetadataService | None = None,
    assets: Any = None,
    history: HistoryService | None = None,
    clipboard: ClipboardService | None = None,
    play_service: PlayService | None = None,
    log_service: LogService | None = None,
    editor_state: EditorStateService | None = None,
    jobs: JobService | None = None,
    camera: Any = None,
    file_tree: FileTree | None = None,
    on_delete_map_confirmed: object = None,
) -> EditorScreen:
    """Build an ``EditorScreen`` with explicit test collaborators."""
    log = log_service if log_service is not None else LogService()
    meta = metadata if metadata is not None else MetadataService(project=project)
    return EditorScreen(
        project,
        bus,
        metadata=meta,
        assets=assets if assets is not None else MagicMock(),
        history=history if history is not None else HistoryService(project),
        clipboard=clipboard if clipboard is not None else ClipboardService(),
        play_service=play_service if play_service is not None else PlayService(log),
        log_service=log,
        editor_state=editor_state if editor_state is not None else EditorStateService(),
        jobs=jobs if jobs is not None else JobService(),
        camera=camera if camera is not None else MagicMock(),
        file_tree=file_tree if file_tree is not None else FileTree(),
        on_delete_map_confirmed=on_delete_map_confirmed,
    )


__all__ = (
    "EDITOR_ROOT",
    "FakeRawTexture",
    "FakeTexture",
    "imgui_ctx",
    "make_animation_canvas",
    "make_document_service",
    "make_editor_screen",
    "make_image_canvas",
    "make_map_canvas",
    "make_metadata_service",
    "make_project_service",
    "project_service",
)
