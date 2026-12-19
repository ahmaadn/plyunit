from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core.models.asset_document import ImageDocument  # noqa: E402
from scripts.core.models.document import DocumentKind  # noqa: E402
from scripts.core.models.texture_params import TextureParams  # noqa: E402
from scripts.editor_nodes.region_overlay import RegionOverlay  # noqa: E402
from scripts.services.history_service import HistoryService  # noqa: E402
from scripts.services.project_service import ProjectService  # noqa: E402
from scripts.services.scene_gateway import SceneGateway  # noqa: E402
from scripts.ui.panels.asset_properties import AssetProperties  # noqa: E402
from scripts.ui.screens.editor_screen import EditorScreen  # noqa: E402


@dataclass
class _RegionStub:
    texture_id: str = "r0"
    source_rect: tuple[float, float, float, float] = (10.0, 10.0, 20.0, 20.0)


class _FakeMouse:
    def __init__(self) -> None:
        self.position: tuple[float, float] = (0.0, 0.0)
        self._pressed: set[str] = set()
        self._down: set[str] = set()
        self.cursor: str = "arrow"

    def is_pressed(self, button: str) -> bool:
        return button in self._pressed

    def is_down(self, button: str) -> bool:
        return button in self._down

    def set_cursor(self, shape: str) -> None:
        self.cursor = shape


class _FakeCamera:
    @staticmethod
    def screen_to_world(x: float, y: float) -> tuple[float, float]:
        return (x, y)


def test_region_overlay_drag_marks_dirty_and_coalesces_undo(tmp_path: Path) -> None:
    project = ProjectService(global_config_path=tmp_path / "settings.json")
    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id="sheet",
        image_path=tmp_path / "sheet.png",
        asset_type="spritesheet",
        texture_property=TextureParams(),
        _regions=[_RegionStub("r0", (10.0, 10.0, 20.0, 20.0))],
    )
    doc.selected_region = 0
    project.workspace.add(doc)
    history = HistoryService(SceneGateway(), project=project)
    mouse = _FakeMouse()
    overlay = RegionOverlay()
    overlay.bind(
        project=project,
        history=history,
        camera=_FakeCamera(),  # type: ignore[arg-type]
        mouse=mouse,  # type: ignore[arg-type]
    )

    assert not doc.dirty
    assert not project.dirty

    # Press inside center (20, 20) -> drag move to (25, 22) -> (35, 30) -> release
    mouse.position = (20.0, 20.0)
    mouse._pressed = {"left"}
    mouse._down = {"left"}
    overlay.update(0.016)

    mouse._pressed = set()
    mouse.position = (25.0, 22.0)
    overlay.update(0.016)

    mouse.position = (35.0, 30.0)
    overlay.update(0.016)

    mouse._down = set()
    overlay.update(0.016)

    assert doc.dirty
    assert project.dirty
    assert doc.regions[0].source_rect == (25.0, 20.0, 20.0, 20.0)
    assert history.undo_count == 1
    assert not history.in_gesture

    history.undo()
    assert doc.regions[0].source_rect == (10.0, 10.0, 20.0, 20.0)
    assert not history.can_undo

    # Resize right edge (30, 20) -> drag to (45, 20) -> release
    mouse.position = (30.0, 20.0)
    mouse._pressed = {"left"}
    mouse._down = {"left"}
    overlay.update(0.016)

    mouse._pressed = set()
    mouse.position = (38.0, 20.0)
    overlay.update(0.016)

    mouse.position = (45.0, 20.0)
    overlay.update(0.016)

    mouse._down = set()
    overlay.update(0.016)

    assert doc.regions[0].source_rect == (10.0, 10.0, 35.0, 20.0)
    assert history.undo_count == 1

    history.undo()
    assert doc.regions[0].source_rect == (10.0, 10.0, 20.0, 20.0)


def test_editor_screen_history_shortcuts_work_for_image_document(
    tmp_path: Path, monkeypatch
) -> None:
    from scripts.core.commands.region_commands import MoveRegionCommand
    from scripts.ui.screens import editor_screen as screen_mod

    project = ProjectService(global_config_path=tmp_path / "settings.json")
    bus = plyunit.EventBus()
    history = HistoryService(SceneGateway(), project=project)
    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id="sheet",
        image_path=tmp_path / "sheet.png",
        asset_type="spritesheet",
        texture_property=TextureParams(),
        _regions=[_RegionStub("r0", (0.0, 0.0, 16.0, 16.0))],
    )
    project.workspace.add(doc)
    history.execute(
        MoveRegionCommand(doc, 0, (0.0, 0.0, 16.0, 16.0), (8.0, 8.0, 16.0, 16.0))
    )
    assert doc.regions[0].source_rect == (8.0, 8.0, 16.0, 16.0)

    screen = EditorScreen(project, bus, history=history)

    pressed_keys: set[object] = set()
    fake_io = SimpleNamespace(key_ctrl=True, key_shift=False, want_text_input=False)
    monkeypatch.setattr(screen_mod.imgui, "get_io", lambda: fake_io)
    monkeypatch.setattr(screen_mod.imgui, "is_any_item_active", lambda: False)
    monkeypatch.setattr(screen_mod.imgui, "is_popup_open", lambda _s, _f: False)
    monkeypatch.setattr(
        screen_mod.imgui,
        "is_key_pressed",
        lambda key, repeat=False: key in pressed_keys,
    )

    pressed_keys.add(screen_mod.imgui.Key.z)
    screen._handle_history_shortcuts(doc)
    assert doc.regions[0].source_rect == (0.0, 0.0, 16.0, 16.0)

    pressed_keys.clear()
    pressed_keys.add(screen_mod.imgui.Key.y)
    screen._handle_history_shortcuts(doc)
    assert doc.regions[0].source_rect == (8.0, 8.0, 16.0, 16.0)


def test_asset_properties_syncs_id_text_on_external_undo(tmp_path: Path) -> None:
    from imgui_bundle import imgui

    project = ProjectService(global_config_path=tmp_path / "settings.json")
    bus = plyunit.EventBus()
    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id="hero",
        image_path=tmp_path / "hero.png",
        asset_type="image",
        texture_property=TextureParams(),
    )
    panel = AssetProperties(project, bus)
    panel._reset_state(doc)
    panel._id_text = "hero"
    panel._last_asset_id = "hero"
    panel._id_editing = False

    # Simulate external undo reverting doc.asset_id to "player"
    doc.asset_id = "player"

    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(800, 600)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        io.fonts.add_font_default()
        imgui.new_frame()
        imgui.begin("##test_asset_props")
        panel._draw_header(doc)
        imgui.end()
        imgui.end_frame()
    finally:
        imgui.destroy_context(ctx)

    assert panel._id_text == "player"
    assert panel._last_asset_id == "player"
