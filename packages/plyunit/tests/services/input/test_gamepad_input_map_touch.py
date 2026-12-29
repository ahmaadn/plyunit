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


def test_binding_device_classification() -> None:
    from raylib.enums import KeyboardKey

    from plyunit.services.input._action_map import binding_device
    from plyunit.services.input._bindings import (
        GamepadAxisBinding,
        GamepadButtonBinding,
        MouseButtonBinding,
        MouseWheelBinding,
        TouchBinding,
    )

    assert binding_device(KeyBinding(key=int(KeyboardKey.KEY_SPACE))) == "keyboard"
    assert binding_device(MouseButtonBinding(button="left")) == "mouse"
    assert binding_device(MouseWheelBinding(direction=1)) == "mouse"
    assert binding_device(GamepadButtonBinding(button="a", player=0)) == "gamepad"
    assert binding_device(GamepadAxisBinding(axis="left_x", direction=1, player=0)) == "gamepad"
    assert binding_device(TouchBinding(pointer_index=0)) == "touch"


def test_keyboard_and_modifier_polling() -> None:
    from unittest.mock import patch

    from raylib.enums import KeyboardKey

    from plyunit.services.input._action_map import (
        binding_strength,
        poll_binding_down,
        poll_binding_pressed,
        poll_binding_released,
        poll_binding_repeat,
    )

    ctrl_key = KeyBinding(key=int(KeyboardKey.KEY_S), ctrl=True)
    plain_key = KeyBinding(key=int(KeyboardKey.KEY_SPACE))
    left_ctrl = int(KeyboardKey.KEY_LEFT_CONTROL)
    right_ctrl = int(KeyboardKey.KEY_RIGHT_CONTROL)

    def _is_down(k: int) -> bool:
        return k in {int(KeyboardKey.KEY_S), left_ctrl, int(KeyboardKey.KEY_SPACE)}

    with (
        patch("plyunit.services.input._action_map.rl.IsKeyDown", side_effect=_is_down),
        patch("plyunit.services.input._action_map.rl.IsKeyPressed", return_value=True),
        patch("plyunit.services.input._action_map.rl.IsKeyReleased", return_value=True),
        patch("plyunit.services.input._action_map.rl.IsKeyPressedRepeat", return_value=True),
    ):
        assert binding_strength(ctrl_key) == 1.0
        assert poll_binding_down(ctrl_key) is True
        assert poll_binding_pressed(ctrl_key, {}) is True
        assert poll_binding_released(ctrl_key, {}) is True
        assert poll_binding_repeat(ctrl_key) is True

        # plain_key fails modifier check because left_ctrl is down
        assert binding_strength(plain_key) == 0.0
        assert poll_binding_down(plain_key) is False

        # specific right_ctrl required fails when only left_ctrl is down
        rctrl_key = KeyBinding(key=int(KeyboardKey.KEY_S), ctrl=True, right_ctrl=True)
        assert poll_binding_down(rctrl_key) is False

        # right_ctrl alias check
        assert _is_down(right_ctrl) is False


def test_mouse_gamepad_wheel_and_touch_polling() -> None:
    from unittest.mock import patch

    from plyunit.services.input._action_map import (
        binding_strength,
        poll_binding_down,
        poll_binding_pressed,
        poll_binding_released,
        poll_binding_repeat,
    )
    from plyunit.services.input._bindings import (
        GamepadAxisBinding,
        GamepadButtonBinding,
        MouseButtonBinding,
        MouseWheelBinding,
        TouchBinding,
    )

    mb = MouseButtonBinding(button="left")
    mw = MouseWheelBinding(direction=1, threshold=0.1)
    gb = GamepadButtonBinding(button="a", player=0)
    ga = GamepadAxisBinding(axis="left_x", direction=1, player=0, deadzone=0.2, threshold=0.5)
    tb = TouchBinding(pointer_index=0)

    with (
        patch("plyunit.services.input._action_map.rl.IsMouseButtonDown", return_value=True),
        patch("plyunit.services.input._action_map.rl.IsMouseButtonPressed", return_value=True),
        patch("plyunit.services.input._action_map.rl.IsMouseButtonReleased", return_value=True),
        patch("plyunit.services.input._action_map.rl.GetMouseWheelMove", return_value=0.8),
        patch("plyunit.services.input._action_map.rl.IsGamepadAvailable", return_value=True),
        patch("plyunit.services.input._action_map.rl.IsGamepadButtonDown", return_value=True),
        patch("plyunit.services.input._action_map.rl.IsGamepadButtonPressed", return_value=True),
        patch("plyunit.services.input._action_map.rl.IsGamepadButtonReleased", return_value=True),
        patch("plyunit.services.input._action_map.rl.GetGamepadAxisMovement", return_value=0.8),
        patch("plyunit.services.input._action_map.rl.GetTouchPointCount", return_value=1),
    ):
        assert binding_strength(mb) == 1.0
        assert poll_binding_down(mb) is True
        assert poll_binding_pressed(mb, {}) is True
        assert poll_binding_released(mb, {}) is True
        assert poll_binding_repeat(mb) is False

        assert binding_strength(mw) == 0.8
        assert poll_binding_down(mw) is True
        assert poll_binding_pressed(mw, {mw: False}) is True
        assert poll_binding_released(mw, {mw: True}) is False

        assert binding_strength(gb) == 1.0
        assert poll_binding_down(gb) is True
        assert poll_binding_pressed(gb, {}) is True
        assert poll_binding_released(gb, {}) is True

        assert binding_strength(ga) == pytest.approx(0.75)
        assert poll_binding_down(ga) is True
        assert poll_binding_pressed(ga, {ga: False}) is True
        assert poll_binding_released(ga, {ga: True}) is False

        assert binding_strength(tb) == 1.0
        assert poll_binding_down(tb) is True
        assert poll_binding_pressed(tb, {tb: False}) is True

    # Gamepad unavailable branches
    with patch("plyunit.services.input._action_map.rl.IsGamepadAvailable", return_value=False):
        assert binding_strength(gb) == 0.0
        assert poll_binding_down(gb) is False
        assert poll_binding_pressed(gb, {}) is False
        assert poll_binding_released(gb, {}) is False
        assert binding_strength(ga) == 0.0


def test_action_map_apply_deadzone_bounds() -> None:
    assert action_map_mod._apply_deadzone(0.5, 1.0) == 0.0
    assert action_map_mod._apply_deadzone(1.0, 1.5) == 0.0
    assert action_map_mod._apply_deadzone(-0.5, -0.2) == pytest.approx(-0.5)


def test_poll_binding_released_ignores_modifier_release_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from raylib.enums import KeyboardKey

    ctrl_key = KeyBinding(key=int(KeyboardKey.KEY_S), ctrl=True)
    monkeypatch.setattr(
        action_map_mod,
        "rl",
        SimpleNamespace(
            IsKeyReleased=lambda k: k == int(KeyboardKey.KEY_S),
            IsKeyDown=lambda _k: False,  # Modifier already released before main key.
        ),
    )
    assert action_map_mod.poll_binding_released(ctrl_key, {}) is True
