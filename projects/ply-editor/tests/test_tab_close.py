from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

EDITOR_ROOT = Path(__file__).resolve().parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.core import events  # noqa: E402
from scripts.core.models.animation_document import AnimationDocument  # noqa: E402
from scripts.core.models.tab_actions import TabAction, TabActionKind  # noqa: E402
from scripts.editor_nodes.image_canvas import ImageCanvas  # noqa: E402
from scripts.services.document_service import DocumentService  # noqa: E402
from tests.conftest import (  # noqa: E402
    make_document_service,
    make_editor_screen,
    make_image_canvas,
)
from scripts.services.project_service import ProjectService  # noqa: E402
from scripts.ui.screens.editor_screen import EditorScreen  # noqa: E402


class _StubCanvas:
    def clear_preview(self) -> None:
        pass

    def disable(self) -> None:
        pass

    def set_active(self) -> None:
        pass

    def reset(self) -> None:
        pass


def _make_wired_editor(
    tmp_path: Path,
) -> tuple[ProjectService, plyunit.EventBus, DocumentService, EditorScreen]:
    ctx = ProjectService(global_config_path=tmp_path / "settings.json")
    bus = plyunit.EventBus()

    camera = SimpleNamespace(
        pos=(0.0, 0.0),
        zoom=1.0,
        center_on=lambda _x, _y: None,
        set_zoom=lambda _z: None,
    )
    documents = make_document_service(
        project=ctx,
        bus=bus,
        camera=camera,
        image_canvas=_StubCanvas(),
        animation_canvas=_StubCanvas(),
    )
    documents.subscribe()

    screen = make_editor_screen(ctx, bus)
    return ctx, bus, documents, screen


def test_close_clean_animation_tab_closes_immediately(tmp_path: Path) -> None:
    ctx, bus, documents, screen = _make_wired_editor(tmp_path)
    doc = AnimationDocument.new_empty(tmp_path / "animations.json")
    ctx.workspace.add(doc)
    assert not doc.dirty

    confirm_events: list[int] = []

    def _on_confirm_req(index: int) -> None:
        confirm_events.append(index)

    bus.subscribe(events.TAB_CLOSE_CONFIRM_REQUESTED, _on_confirm_req)

    bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.CLOSE, 0)])

    assert ctx.workspace.is_empty
    assert confirm_events == []
    assert documents.close_prompt_index is None
    assert screen._close_confirm._pending is None


def test_close_dirty_animation_tab_opens_confirm_modal_and_forces_close(
    tmp_path: Path,
) -> None:
    ctx, bus, documents, screen = _make_wired_editor(tmp_path)
    doc = AnimationDocument.new_empty(tmp_path / "animations.json")
    doc.mark_dirty()
    ctx.workspace.add(doc)

    bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.CLOSE, 0)])

    assert len(ctx.workspace.tabs) == 1
    assert documents.close_prompt_index == 0
    pending = screen._close_confirm._pending
    assert pending is not None
    assert "animations.json" in pending.message
    assert pending.confirm_label == "Close Anyway"

    pending.on_confirm()
    assert ctx.workspace.is_empty
    assert documents.close_prompt_index is None  # pyrefly: ignore [unnecessary-comparison]


def test_close_dirty_tab_confirm_tracks_moved_tab_and_ignores_missing(
    tmp_path: Path,
) -> None:
    ctx, bus, _documents, screen = _make_wired_editor(tmp_path)
    doc_a = AnimationDocument.new_empty(tmp_path / "a.json")
    doc_b = AnimationDocument.new_empty(tmp_path / "b.json")
    doc_b.mark_dirty()
    ctx.workspace.add(doc_a)
    ctx.workspace.add(doc_b)

    bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.CLOSE, 1)])
    pending = screen._close_confirm._pending
    assert pending is not None

    bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.CLOSE, 0)])
    assert ctx.workspace.tabs == [doc_b]

    pending.on_confirm()
    assert ctx.workspace.is_empty

    pending.on_confirm()
    assert ctx.workspace.is_empty


def test_close_tab_invalid_index_is_safe(tmp_path: Path) -> None:
    ctx, bus, documents, screen = _make_wired_editor(tmp_path)
    doc = AnimationDocument.new_empty(tmp_path / "animations.json")
    ctx.workspace.add(doc)

    assert documents.close_tab(-1) is False
    assert documents.close_tab(5) is False
    bus.publish(events.TAB_CLOSE_CONFIRM_REQUESTED, 5)
    assert screen._close_confirm._pending is None
    assert ctx.workspace.tabs == [doc]


def test_dirty_tab_close_modal_imgui_open_cancel_and_reopen(tmp_path: Path) -> None:
    from imgui_bundle import imgui

    imgui_ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(1280, 720)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        io.fonts.add_font_default()

        ctx, bus, _documents, screen = _make_wired_editor(tmp_path)
        doc = AnimationDocument.new_empty(tmp_path / "animations.json")
        doc.mark_dirty()
        ctx.workspace.add(doc)

        left, center, right = screen.layout.compute(has_tabs=True)
        _ = left, right

        imgui.new_frame()
        screen._draw_tab_bar(center)
        screen._close_confirm.draw()
        imgui.end_frame()

        bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.CLOSE, 0)])
        for _ in range(2):
            imgui.new_frame()
            screen._draw_tab_bar(center)
            screen._close_confirm.draw()
            assert screen._close_confirm._pending is not None
            imgui.end_frame()

        io.add_key_event(imgui.Key.escape, True)
        imgui.new_frame()
        screen._draw_tab_bar(center)
        screen._close_confirm.draw()
        imgui.end_frame()
        io.add_key_event(imgui.Key.escape, False)

        assert screen._close_confirm._pending is None
        assert ctx.workspace.tabs == [doc]

        bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.CLOSE, 0)])
        imgui.new_frame()
        screen._draw_tab_bar(center)
        screen._close_confirm.draw()
        pending = screen._close_confirm._pending
        assert pending is not None
        imgui.end_frame()

        pending.on_confirm()
        assert ctx.workspace.is_empty
    finally:
        imgui.destroy_context(imgui_ctx)


def test_image_canvas_set_active_and_disable_are_idempotent() -> None:
    bus = plyunit.EventBus()
    calls: list[str] = []

    canvas = make_image_canvas()
    canvas.bus = bus
    canvas.fit_asset = lambda: calls.append("fit")  # type: ignore[method-assign]

    canvas.set_active()
    canvas.set_active()
    bus.publish(events.ASSET_FIT_REQUESTED)
    assert calls == ["fit"]

    canvas.disable()
    canvas.disable()
    bus.publish(events.ASSET_FIT_REQUESTED)
    assert calls == ["fit"]
