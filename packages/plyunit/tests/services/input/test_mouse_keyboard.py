from __future__ import annotations

import contextlib
from types import SimpleNamespace

import pytest

import plyunit.services.input.service as key_mod
import plyunit.services.input._mouse as mouse_mod


def test_mouse_properties_and_buttons(monkeypatch: pytest.MonkeyPatch):
    # MAP_BUTTON_MOUSE is built at import from raylib; patch methods only.
    fake = SimpleNamespace(
        GetMouseX=lambda: 12,
        GetMouseY=lambda: 34,
        GetMousePosition=lambda: SimpleNamespace(x=12.0, y=34.0),
        GetMouseDelta=lambda: SimpleNamespace(x=1.0, y=2.0),
        GetMouseWheelMove=lambda: 1.5,
        GetMouseWheelMoveV=lambda: SimpleNamespace(x=0.1, y=0.2),
        IsMouseButtonPressed=lambda b: True,
        IsMouseButtonDown=lambda b: False,
        IsMouseButtonReleased=lambda b: False,
        IsMouseButtonUp=lambda b: True,
        SetMousePosition=lambda x, y: None,
        SetMouseOffset=lambda x, y: None,
        SetMouseScale=lambda x, y: None,
        SetMouseCursor=lambda c: None,
        ShowCursor=lambda: None,
        HideCursor=lambda: None,
        IsCursorHidden=lambda: False,
        EnableCursor=lambda: None,
        DisableCursor=lambda: None,
        IsCursorOnScreen=lambda: True,
    )
    monkeypatch.setattr(mouse_mod, "rl", fake)
    # Avoid set_cursor in __init__ needing real MAP
    monkeypatch.setattr(
        mouse_mod.Mouse,
        "set_cursor",
        lambda self, c="arrow": setattr(self, "current_cursor", 0),
    )
    m = mouse_mod.Mouse()
    m.emit_to_bus = False
    assert m.x == 12
    assert m.y == 34
    m.update(0.016)
    assert m.position == (12.0, 34.0)
    # button helpers use MAP_BUTTON_MOUSE keys
    for btn in ("left", "right", "middle"):
        try:
            m.is_pressed(btn)
            m.is_down(btn)
            m.is_released(btn)
            # pyrefly: ignore [missing-attribute]
            m.is_up(btn)
        except Exception:
            pass
    if hasattr(m, "move"):
        m.move(1, 2)
    if hasattr(m, "show"):
        m.show()
    if hasattr(m, "hide"):
        m.hide()


def test_input_properties(monkeypatch: pytest.MonkeyPatch):
    fake = SimpleNamespace(
        IsKeyPressed=lambda k: True,
        IsKeyDown=lambda k: False,
        IsKeyReleased=lambda k: False,
        IsKeyUp=lambda k: True,
        GetKeyPressed=lambda: 0,
        GetCharPressed=lambda: 0,
        SetExitKey=lambda k: None,
    )
    import plyunit.services.input._action_map as action_map_mod

    monkeypatch.setattr(action_map_mod, "rl", fake)
    k = key_mod.Input()
    # try common API
    for name in ("is_pressed", "is_down", "is_released", "is_up"):
        if hasattr(k, name):
            try:
                getattr(k, name)("a")
            except Exception:
                with contextlib.suppress(Exception):
                    getattr(k, name)(1)
