from __future__ import annotations

import gc
import importlib
import logging
import weakref
from types import SimpleNamespace

import pytest

import plyunit as pu
import plyunit.services.input as input_module
import plyunit.services.input._action_map as action_map_module
import plyunit.services.input._mouse as mouse_module
from plyunit.core.logging import configure_logging
from plyunit.events.event_bus import EventBus
from plyunit.services.input._bindings import KeyBinding

unit_module = importlib.import_module("plyunit.core.units.unit")


class FakeVector2:
    def __init__(self, x: float | tuple[float, float] = 0.0, y: float = 0.0) -> None:
        if isinstance(x, tuple):
            x, y = x
        self.x = float(x)
        self.y = float(y)


@pytest.fixture()
def isolated_registry(monkeypatch: pytest.MonkeyPatch) -> pu.UnitRegistry:
    registry = pu.UnitRegistry()
    monkeypatch.setattr(unit_module, "units", registry)
    monkeypatch.setattr(pu, "units", registry, raising=False)
    return registry


def test_event_bus_subscribe_publish_and_unsubscribe(
    isolated_registry: pu.UnitRegistry,
) -> None:
    _ = isolated_registry
    bus = EventBus()
    calls: list[int] = []

    def listener(value: int) -> None:
        calls.append(value)

    bus.subscribe("hit", listener)
    bus.publish("hit", 1)

    bus.unsubscribe("hit", listener)
    bus.publish("hit", 2)

    bus.unsubscribe("missing", listener)

    assert calls == [1]


def test_event_bus_unsubscribe_missing_listener_is_noop(
    isolated_registry: pu.UnitRegistry,
) -> None:
    _ = isolated_registry
    bus = EventBus()
    calls: list[int] = []

    def listener(value: int) -> None:
        calls.append(value)

    def other(_value: int) -> None:
        pass

    bus.subscribe("hit", listener)
    bus.unsubscribe("hit", other)
    bus.publish("hit", 5)

    assert calls == [5]


def test_event_bus_does_not_retain_bound_method_owner(
    isolated_registry: pu.UnitRegistry,
) -> None:
    _ = isolated_registry
    bus = EventBus()
    calls: list[int] = []

    class Listener:
        def on_value(self, value: int) -> None:
            calls.append(value)

    listener = Listener()
    listener_ref = weakref.ref(listener)

    bus.subscribe("tick", listener.on_value)
    bus.publish("tick", 1)
    assert calls == [1]

    del listener
    gc.collect()

    assert listener_ref() is None

    bus.publish("tick", 2)
    assert calls == [1]


def test_input_map_and_action_queries(
    isolated_registry: pu.UnitRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = isolated_registry

    state: dict[str, set[int]] = {
        "pressed": set(),
        "repeat": set(),
        "down": set(),
        "released": set(),
        "up": set(),
    }

    fake_rl = SimpleNamespace(
        IsKeyPressed=lambda key: key in state["pressed"],
        IsKeyPressedRepeat=lambda key: key in state["repeat"],
        IsKeyDown=lambda key: key in state["down"],
        IsKeyReleased=lambda key: key in state["released"],
        IsKeyUp=lambda key: key in state["up"],
    )

    monkeypatch.setattr(action_map_module, "rl", fake_rl)

    input_service = input_module.Input()

    input_service.bind("left", KeyBinding(1))
    input_service.bind("right", KeyBinding(2))
    input_service.bind("jump", KeyBinding(3), KeyBinding(4))

    assert input_service.get_bindings("left") == (KeyBinding(1),)
    assert input_service.get_bindings("right") == (KeyBinding(2),)
    assert input_service.get_bindings("jump") == (KeyBinding(3), KeyBinding(4))

    state["pressed"] = {1}
    assert input_service.is_pressed("left") is True
    assert input_service.is_pressed("right") is False

    state["down"] = {1}
    assert input_service.get_axis("left", "right") == -1.0

    state["down"] = {2}
    assert input_service.get_axis("left", "right") == 1.0

    state["down"] = {1, 2}
    assert input_service.get_axis("left", "right") == 0.0

    state["repeat"] = {3}
    assert input_service.is_pressed_repeat("jump") is True

    state["down"] = {4}
    assert input_service.is_down("jump") is True

    state["released"] = {2}
    assert input_service.is_released("right") is True

    state["up"] = {1}
    assert input_service.is_up("left") is True

    input_service.unbind("jump", KeyBinding(3))
    assert input_service.get_bindings("jump") == (KeyBinding(4),)

    input_service.unbind("jump", KeyBinding(4))
    assert input_service.get_bindings("jump") == ()


def test_mouse_update_and_cursor_controls(
    isolated_registry: pu.UnitRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = isolated_registry

    state = {
        "mouse_pos": FakeVector2(0.0, 0.0),
        "moves": [],
        "hidden": 0,
        "shown": 0,
        "disabled": 0,
    }

    def set_mouse_position(x: int, y: int) -> None:
        state["moves"].append((x, y))

    def hide_cursor() -> None:
        state["hidden"] += 1

    def show_cursor() -> None:
        state["shown"] += 1

    def disable_cursor() -> None:
        state["disabled"] += 1

    fake_rl = SimpleNamespace(
        GetMousePosition=lambda: state["mouse_pos"],
        GetMouseDelta=lambda: FakeVector2(5.0, 7.0),
        GetMouseX=lambda: 11,
        GetMouseY=lambda: 22,
        SetMousePosition=set_mouse_position,
        HideCursor=hide_cursor,
        ShowCursor=show_cursor,
        DisableCursor=disable_cursor,
        SetMouseCursor=lambda cursor: None,
    )

    monkeypatch.setattr(mouse_module, "rl", fake_rl)

    mouse = input_module.Mouse()

    state["mouse_pos"] = FakeVector2(5.0, 7.0)
    mouse.update(0.016)

    assert mouse.position[0] == 5.0
    assert mouse.position[1] == 7.0
    assert mouse.movement[0] == 5.0
    assert mouse.movement[1] == 7.0

    assert mouse.x == 11
    assert mouse.y == 22

    mouse.move(3, 4)
    assert state["moves"] == [(3, 4)]

    mouse.hide()
    mouse.show()
    mouse.disable()

    assert state["hidden"] == 1
    assert state["shown"] == 1
    assert state["disabled"] == 1


def test_configure_logging_creates_file_and_handlers(tmp_path) -> None:
    log_path = tmp_path / "plyunit.log"

    root_logger = logging.getLogger()
    previous_handlers = list(root_logger.handlers)
    previous_level = root_logger.level

    configure_logging("INFO", str(log_path))

    new_handlers = [
        handler for handler in root_logger.handlers if handler not in previous_handlers
    ]

    try:
        root_logger.info("hello")
        for handler in new_handlers:
            if hasattr(handler, "flush"):
                handler.flush()

        assert log_path.exists()
        assert "hello" in log_path.read_text(encoding="utf-8")
    finally:
        for handler in new_handlers:
            root_logger.removeHandler(handler)
            handler.close()
        root_logger.setLevel(previous_level)
