from __future__ import annotations

from types import SimpleNamespace

import pytest

import plyunit as pu
import plyunit.services.input._action_map as action_map_mod
import plyunit.services.input._gamepad as gamepad_mod
from plyunit.services.input._bindings import KeyBinding
from plyunit.services.input._gamepad import Gamepad, _apply_deadzone
from plyunit.services.input.service import Input

unit_module = __import__("plyunit.core.units.unit", fromlist=["units"])


@pytest.fixture()
def isolated_registry(monkeypatch: pytest.MonkeyPatch) -> pu.UnitRegistry:
    registry = pu.UnitRegistry()
    monkeypatch.setattr(unit_module, "units", registry)
    monkeypatch.setattr(pu, "units", registry, raising=False)
    return registry


def test_apply_deadzone() -> None:
    assert _apply_deadzone(0.1, 0.15) == 0.0
    assert _apply_deadzone(0.5, 0.15) == 0.5


def test_gamepad_poll(monkeypatch: pytest.MonkeyPatch) -> None:
    state = {
        "available": True,
        "pressed": set(),
        "down": set(),
        "released": set(),
        "axes": {},
        "name": "FakePad",
        "vib": [],
    }
    a = gamepad_mod.MAP_GAMEPAD_BUTTONS["a"]
    lx = gamepad_mod.MAP_GAMEPAD_AXES["left_x"]
    ly = gamepad_mod.MAP_GAMEPAD_AXES["left_y"]

    monkeypatch.setattr(
        gamepad_mod,
        "rl",
        SimpleNamespace(
            IsGamepadAvailable=lambda p: state["available"],
            GetGamepadName=lambda p: state["name"],
            IsGamepadButtonPressed=lambda p, b: b in state["pressed"],
            IsGamepadButtonDown=lambda p, b: b in state["down"],
            IsGamepadButtonReleased=lambda p, b: b in state["released"],
            IsGamepadButtonUp=lambda p, b: b not in state["down"],
            GetGamepadAxisMovement=lambda p, ax: float(state["axes"].get(ax, 0.0)),
            SetGamepadVibration=lambda p, left, right, d: state["vib"].append(
                (p, left, right, d)
            ),
            ffi=SimpleNamespace(
                NULL=None,
                string=lambda raw: (
                    raw if isinstance(raw, bytes) else str(raw).encode("utf-8")
                ),
            ),
        ),
    )
    # pyrefly: ignore [bad-instantiation]
    pad = Gamepad(deadzone=0.2)
    state["pressed"] = {a}
    state["down"] = {a}
    assert pad.is_available()
    assert pad.is_pressed("a")
    assert pad.is_down("a")
    assert pad.name_on_device == "FakePad"

    state["axes"][lx] = 0.1
    assert pad.get_axis("left_x") == 0.0
    state["axes"][lx] = 0.8
    state["axes"][ly] = -0.5
    assert pad.get_vector("left_x", "left_y") == (0.8, -0.5)
    pad.set_vibration(0.5, 0.25, duration=0.1)
    assert state["vib"][-1] == (0, 0.5, 0.25, 0.1)

    state["available"] = False
    assert not pad.is_available()
    assert pad.get_axis("left_x") == 0.0


def test_input_keyboard_only(
    isolated_registry: pu.UnitRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bus = pu.EventBus()
    isolated_registry.register(bus)
    state = {"pressed": set(), "down": set(), "released": set(), "repeat": set()}
    monkeypatch.setattr(
        action_map_mod,
        "rl",
        SimpleNamespace(
            IsKeyPressed=lambda k: k in state["pressed"],
            IsKeyDown=lambda k: k in state["down"],
            IsKeyReleased=lambda k: k in state["released"],
            IsKeyPressedRepeat=lambda k: k in state["repeat"],
            IsKeyUp=lambda k: k not in state["down"],
        ),
    )
    inp = Input(emit_to_bus=True)
    isolated_registry.register(inp)
    inp.bind("jump", KeyBinding.KEY_SPACE)

    received: list[str] = []
    bus.subscribe("action.jump.pressed", lambda **kw: received.append("p"))
    bus.subscribe("action.jump.down", lambda **kw: received.append("d"))
    state["pressed"] = {32}
    state["down"] = {32}
    assert inp.is_pressed("jump")
    assert inp.is_down("jump")
    app = SimpleNamespace(
        is_first_fixed_step=True,
        one_or_none=lambda ref, scope="global": bus if ref == "@EventBus" else None,
    )
    inp.on_attach(app)
    inp.update(0.016)
    bus.dispatch()
    assert "p" in received and "d" in received


def test_input_virtual_axis_from_keys(
    isolated_registry: pu.UnitRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = isolated_registry
    state = {"pressed": set(), "down": set(), "released": set(), "repeat": set()}
    monkeypatch.setattr(
        action_map_mod,
        "rl",
        SimpleNamespace(
            IsKeyPressed=lambda k: k in state["pressed"],
            IsKeyDown=lambda k: k in state["down"],
            IsKeyReleased=lambda k: k in state["released"],
            IsKeyPressedRepeat=lambda k: k in state["repeat"],
            IsKeyUp=lambda k: k not in state["down"],
        ),
    )
    inp = Input()
    inp.bind_axis(
        "move_x",
        negative=(KeyBinding.KEY_A,),
        positive=(KeyBinding.KEY_D,),
    )

    state["down"] = {65}
    assert inp.get_axis("move_x") == -1.0
    state["down"] = {68}
    assert inp.get_axis("move_x") == 1.0
    state["down"] = {65, 68}
    assert inp.get_axis("move_x") == 0.0
    state["down"] = set()
    assert inp.get_axis("move_x") == 0.0
    assert inp.get_axis("unmapped") == 0.0


def test_strict_modifier_combos(
    isolated_registry: pu.UnitRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = isolated_registry
    from raylib.enums import KeyboardKey

    lc = int(KeyboardKey.KEY_LEFT_CONTROL)
    rc = int(KeyboardKey.KEY_RIGHT_CONTROL)
    ls = int(KeyboardKey.KEY_LEFT_SHIFT)
    la = int(KeyboardKey.KEY_LEFT_ALT)
    key_a = KeyBinding.KEY_A.key
    key_w = KeyBinding.KEY_W.key

    state: dict[str, set[int]] = {
        "pressed": set(),
        "down": set(),
        "released": set(),
        "repeat": set(),
    }
    monkeypatch.setattr(
        action_map_mod,
        "rl",
        SimpleNamespace(
            IsKeyPressed=lambda k: k in state["pressed"],
            IsKeyDown=lambda k: k in state["down"],
            IsKeyReleased=lambda k: k in state["released"],
            IsKeyPressedRepeat=lambda k: k in state["repeat"],
        ),
    )

    inp = Input()
    inp.bind("forward", KeyBinding.KEY_W)
    inp.bind("select_all", KeyBinding.KEY_A.with_mods(ctrl=True))
    inp.bind("left_ctrl_a", KeyBinding.KEY_A.with_mods(left_ctrl=True))
    inp.bind("ctrl_alt_a", KeyBinding.KEY_A.with_mods(left_ctrl=True, left_alt=True))
    inp.bind("sprint", KeyBinding.KEY_LEFT_SHIFT)

    # Strict: Shift+W must not match plain KEY_W.
    state["down"] = {key_w}
    assert inp.is_down("forward") is True
    state["down"] = {key_w, ls}
    assert inp.is_down("forward") is False
    state["down"] = {key_w, lc}
    assert inp.is_down("forward") is False

    # Generic ctrl alias matches either Left Ctrl or Right Ctrl, rejects extra Alt.
    state["pressed"] = {key_a}
    state["down"] = {key_a, lc}
    assert inp.is_pressed("select_all") is True
    assert inp.is_pressed("left_ctrl_a") is True
    assert inp.is_pressed("ctrl_alt_a") is False

    state["down"] = {key_a, rc}
    assert inp.is_pressed("select_all") is True
    assert inp.is_pressed("left_ctrl_a") is False

    state["down"] = {key_a, lc, la}
    assert inp.is_pressed("select_all") is False
    assert inp.is_pressed("ctrl_alt_a") is True

    # Self-modifier key binding matches itself, rejects extra modifiers.
    state["pressed"] = set()
    state["down"] = {ls}
    assert inp.is_down("sprint") is True
    state["down"] = {ls, lc}
    assert inp.is_down("sprint") is False


def test_touch_edges(monkeypatch: pytest.MonkeyPatch) -> None:
    import plyunit.services.input._touch as touch_mod
    from plyunit.services.input._touch import Touch

    state = {"count": 0, "x": 0.0, "y": 0.0}

    class Pos:
        def __init__(self, x, y):
            self.x = x
            self.y = y

    monkeypatch.setattr(
        touch_mod,
        "rl",
        SimpleNamespace(
            GetTouchPointCount=lambda: state["count"],
            GetTouchPosition=lambda i: Pos(state["x"], state["y"]),
        ),
    )
    touch = Touch()
    touch.update(0.016)
    assert not touch.is_down()

    state["count"] = 1
    state["x"], state["y"] = 12.0, 34.0
    touch.update(0.016)
    assert touch.is_down() and touch.is_pressed()
    assert touch.position == (12.0, 34.0)

    state["count"] = 0
    touch.update(0.016)
    assert touch.is_released()


def test_unknown_button_raises() -> None:
    # pyrefly: ignore [bad-instantiation]
    pad = Gamepad(deadzone=0.15)
    with pytest.raises(ValueError, match="Unknown gamepad button"):
        # will call rl — monkeypatch not needed if we raise before rl on unknown name
        pad.is_down("not_a_button")  # pyrefly: ignore [bad-argument-type]


def test_input_alias() -> None:
    # No Keyboard alias any more — Input is the only class.
    from plyunit.services.input import Input

    assert Input.__name__ == "Input"
