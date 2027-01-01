"""Tests for StatusBar FPS readout and layout states."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from imgui_bundle import imgui

from scripts.core.models.map_document import MapDocument
from scripts.core.models.ui import StatusType
from scripts.services.logs import LogService
from scripts.services.play import PlayService
from scripts.services.project import ProjectService
from scripts.ui.framework.layout import DockLayout
from scripts.ui.panels.status_bar import StatusBar


def test_status_bar_fps_zero_map_baking_and_playing(tmp_path: Path) -> None:
    import plyunit

    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.backend_flags |= int(imgui.BackendFlags_.renderer_has_textures)
        io.display_size = imgui.ImVec2(1280.0, 720.0)
        io.fonts.add_font_default()

        proj = ProjectService(global_config_path=tmp_path / "settings.json")
        bus = plyunit.EventBus()
        layout = DockLayout()
        play = PlayService(LogService())
        jobs = MagicMock()
        jobs.pending_count = 0
        sb = StatusBar(proj, bus, layout, play_service=play, jobs=jobs)

        # Case 1: framerate == 0.0 (first frame) -> must not divide by zero
        io.framerate = 0.0
        proj.ui.set_status("Ready", status=StatusType.INFO)
        imgui.new_frame()
        sb.draw()
        imgui.render()

        # Case 2: active map + baking + error status + nonzero framerate
        io.framerate = 59.8
        proj.workspace.add(MapDocument.new_empty(path=tmp_path / "m.json"))
        proj.ui.set_status("Oops", status=StatusType.ERROR)
        jobs.pending_count = 3
        imgui.new_frame()
        sb.draw()
        imgui.render()

        # Case 3: very narrow viewport width -> must not crash or pass negative x
        io.display_size = imgui.ImVec2(120.0, 120.0)
        io.framerate = 144.4
        imgui.new_frame()
        sb.draw()
        imgui.render()
    finally:
        imgui.destroy_context(ctx)
