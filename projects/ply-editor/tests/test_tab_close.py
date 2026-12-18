from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

EDITOR_ROOT = Path(__file__).resolve().parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

import plyunit  # noqa: E402
from scripts.app import events  # noqa: E402
from scripts.app.context import Context  # noqa: E402
from scripts.services.main_content import MainContent  # noqa: E402
from scripts.state.documents.animation_document import AnimationDocument  # noqa: E402
from scripts.ui.panels.tabs import TabAction, TabActionKind  # noqa: E402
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


def _make_wired_editor() -> tuple[Context, plyunit.EventBus, MainContent, EditorScreen]:
    ctx = Context()
    bus = plyunit.EventBus()

    main_content = MainContent()
    main_content.ctx = ctx
    main_content.bus = bus
    main_content.image_canvas = _StubCanvas()  # type: ignore[assignment]
    main_content.animation_canvas = _StubCanvas()  # type: ignore[assignment]
    camera = SimpleNamespace(
        pos=(0.0, 0.0),
        zoom=1.0,
        center_on=lambda _x, _y: None,
        set_zoom=lambda _z: None,
    )
    main_content.one = lambda _target: camera  # type: ignore[method-assign]
    bus.subscribe(events.TAB_ACTION_REQUEST, main_content.on_handle_tab_actions)

    screen = EditorScreen(ctx, bus)
    return ctx, bus, main_content, screen


def test_close_clean_animation_tab_closes_immediately(tmp_path: Path) -> None:
    ctx, bus, main_content, screen = _make_wired_editor()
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
    assert main_content._close_prompt_index is None  # pyrefly: ignore [unnecessary-comparison]
    assert screen._close_confirm._pending is None


def test_close_dirty_animation_tab_opens_confirm_modal_and_forces_close(
    tmp_path: Path,
) -> None:
    ctx, bus, main_content, screen = _make_wired_editor()
    doc = AnimationDocument.new_empty(tmp_path / "animations.json")
    doc.mark_dirty()
    ctx.workspace.add(doc)

    # Clicking 'x' emits TabAction(CLOSE, 0) without force.
    bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.CLOSE, 0)])

    # Tab stays open until confirmed, and the confirmation modal is queued.
    assert len(ctx.workspace.tabs) == 1
    assert main_content._close_prompt_index == 0
    pending = screen._close_confirm._pending
    assert pending is not None
    assert "animations.json" in pending.message
    assert pending.confirm_label == "Close Anyway"

    # Confirming closes the dirty tab.
    pending.on_confirm()
    assert ctx.workspace.is_empty
    assert main_content._close_prompt_index is None  # pyrefly: ignore [unnecessary-comparison]


def test_close_dirty_tab_confirm_tracks_moved_tab_and_ignores_missing(
    tmp_path: Path,
) -> None:
    ctx, bus, _main_content, screen = _make_wired_editor()
    doc_a = AnimationDocument.new_empty(tmp_path / "a.json")
    doc_b = AnimationDocument.new_empty(tmp_path / "b.json")
    doc_b.mark_dirty()
    ctx.workspace.add(doc_a)
    ctx.workspace.add(doc_b)

    # Request closing doc_b at index 1.
    bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.CLOSE, 1)])
    pending = screen._close_confirm._pending
    assert pending is not None

    # Close clean doc_a first so doc_b shifts from index 1 to index 0.
    bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.CLOSE, 0)])
    assert ctx.workspace.tabs == [doc_b]

    # Confirming still closes doc_b at its updated index 0.
    pending.on_confirm()
    assert ctx.workspace.is_empty

    # Calling a stale confirm callback after doc_b is already gone is a safe no-op.
    pending.on_confirm()
    assert ctx.workspace.is_empty


def test_close_tab_invalid_index_is_safe(tmp_path: Path) -> None:
    ctx, bus, main_content, screen = _make_wired_editor()
    doc = AnimationDocument.new_empty(tmp_path / "animations.json")
    ctx.workspace.add(doc)

    assert main_content.close_tab(-1) is False
    assert main_content.close_tab(5) is False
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

        ctx, bus, _main_content, screen = _make_wired_editor()
        doc = AnimationDocument.new_empty(tmp_path / "animations.json")
        doc.mark_dirty()
        ctx.workspace.add(doc)

        left, center, right = screen.layout.compute(has_tabs=True)
        _ = left, right

        imgui.new_frame()
        screen._draw_tab_bar(center)
        screen._close_confirm.draw()
        imgui.end_frame()

        # Request close -> modal opens and stays open across frames.
        bus.publish(events.TAB_ACTION_REQUEST, [TabAction(TabActionKind.CLOSE, 0)])
        for _ in range(2):
            imgui.new_frame()
            screen._draw_tab_bar(center)
            screen._close_confirm.draw()
            assert screen._close_confirm._pending is not None
            imgui.end_frame()

        # Pressing Escape cancels the modal and keeps the dirty tab open.
        io.add_key_event(imgui.Key.escape, True)
        imgui.new_frame()
        screen._draw_tab_bar(center)
        screen._close_confirm.draw()
        imgui.end_frame()
        io.add_key_event(imgui.Key.escape, False)

        assert screen._close_confirm._pending is None
        assert ctx.workspace.tabs == [doc]

        # Requesting close again re-opens the modal, and confirming closes the tab.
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
    from scripts.services.main_content import ImageCanvas

    bus = plyunit.EventBus()
    calls: list[str] = []

    canvas = ImageCanvas()
    canvas.one = lambda _target: bus  # type: ignore[method-assign]
    canvas.fit_asset = lambda: calls.append("fit")  # type: ignore[method-assign]

    canvas.set_active()
    canvas.set_active()
    bus.publish(events.ASSET_FIT_REQUESTED)
    assert calls == ["fit"]

    canvas.disable()
    canvas.disable()
    bus.publish(events.ASSET_FIT_REQUESTED)
    assert calls == ["fit"]
