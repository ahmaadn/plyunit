"""Direct raylib cross-device binding evaluator and edge-state tracker."""

from __future__ import annotations

import raylib as rl
from raylib.enums import KeyboardKey

from ._bindings import (
    GamepadAxisBinding,
    GamepadButtonBinding,
    InputBinding,
    InputDeviceName,
    KeyBinding,
    MouseButtonBinding,
    MouseWheelBinding,
    TouchBinding,
)
from ._gamepad import MAP_GAMEPAD_AXES, MAP_GAMEPAD_BUTTONS
from ._mouse import MAP_BUTTON_MOUSE

__all__ = (
    "binding_device",
    "binding_strength",
    "poll_binding_down",
    "poll_binding_pressed",
    "poll_binding_released",
    "poll_binding_repeat",
)

_KEY_LEFT_CONTROL = int(KeyboardKey.KEY_LEFT_CONTROL)
_KEY_RIGHT_CONTROL = int(KeyboardKey.KEY_RIGHT_CONTROL)
_KEY_LEFT_SHIFT = int(KeyboardKey.KEY_LEFT_SHIFT)
_KEY_RIGHT_SHIFT = int(KeyboardKey.KEY_RIGHT_SHIFT)
_KEY_LEFT_ALT = int(KeyboardKey.KEY_LEFT_ALT)
_KEY_RIGHT_ALT = int(KeyboardKey.KEY_RIGHT_ALT)
_KEY_LEFT_SUPER = int(KeyboardKey.KEY_LEFT_SUPER)
_KEY_RIGHT_SUPER = int(KeyboardKey.KEY_RIGHT_SUPER)


def _family_matches(
    *,
    key: int,
    left_key: int,
    right_key: int,
    alias_flag: bool,
    left_flag: bool,
    right_flag: bool,
) -> bool:
    left_down = bool(rl.IsKeyDown(left_key))
    right_down = bool(rl.IsKeyDown(right_key))
    eff_left = False if key == left_key else left_down
    eff_right = False if key == right_key else right_down
    if alias_flag:
        if not (left_down or right_down):
            return False
        if left_flag and not left_down:
            return False
        return not (right_flag and not right_down)
    return eff_left == left_flag and eff_right == right_flag


def _modifiers_match(binding: KeyBinding) -> bool:
    return (
        _family_matches(
            key=binding.key,
            left_key=_KEY_LEFT_CONTROL,
            right_key=_KEY_RIGHT_CONTROL,
            alias_flag=binding.ctrl,
            left_flag=binding.left_ctrl,
            right_flag=binding.right_ctrl,
        )
        and _family_matches(
            key=binding.key,
            left_key=_KEY_LEFT_SHIFT,
            right_key=_KEY_RIGHT_SHIFT,
            alias_flag=binding.shift,
            left_flag=binding.left_shift,
            right_flag=binding.right_shift,
        )
        and _family_matches(
            key=binding.key,
            left_key=_KEY_LEFT_ALT,
            right_key=_KEY_RIGHT_ALT,
            alias_flag=binding.alt,
            left_flag=binding.left_alt,
            right_flag=binding.right_alt,
        )
        and _family_matches(
            key=binding.key,
            left_key=_KEY_LEFT_SUPER,
            right_key=_KEY_RIGHT_SUPER,
            alias_flag=binding.super,
            left_flag=binding.left_super,
            right_flag=binding.right_super,
        )
    )


def binding_device(binding: InputBinding) -> InputDeviceName:
    if isinstance(binding, KeyBinding):
        return "keyboard"
    if isinstance(binding, (MouseButtonBinding, MouseWheelBinding)):
        return "mouse"
    if isinstance(binding, (GamepadButtonBinding, GamepadAxisBinding)):
        return "gamepad"
    return "touch"


def _apply_deadzone(value: float, deadzone: float) -> float:
    if deadzone >= 1.0:
        return 0.0
    dz = 0.0 if deadzone < 0.0 else deadzone
    mag = abs(value)
    if mag <= dz:
        return 0.0
    sign = 1.0 if value >= 0.0 else -1.0
    return sign * min(1.0, (mag - dz) / (1.0 - dz))


def _gamepad_axis_strength(binding: GamepadAxisBinding) -> float:
    if not rl.IsGamepadAvailable(binding.player):
        return 0.0
    axis_code = MAP_GAMEPAD_AXES.get(binding.axis)
    if axis_code is None:
        return 0.0
    raw = float(rl.GetGamepadAxisMovement(binding.player, axis_code))
    val = _apply_deadzone(raw, binding.deadzone)
    directed = val * binding.direction
    if directed <= 0.0:
        return 0.0
    return min(1.0, directed)


def _mouse_wheel_strength(binding: MouseWheelBinding) -> float:
    wheel = float(rl.GetMouseWheelMove())
    directed = wheel * binding.direction
    if directed <= binding.threshold:
        return 0.0
    return min(1.0, directed)


def _touch_is_down(binding: TouchBinding) -> bool:
    return int(rl.GetTouchPointCount()) > binding.pointer_index


def binding_strength(binding: InputBinding) -> float:
    if isinstance(binding, KeyBinding):
        return 1.0 if (rl.IsKeyDown(binding.key) and _modifiers_match(binding)) else 0.0
    if isinstance(binding, MouseButtonBinding):
        code = MAP_BUTTON_MOUSE.get(binding.button)
        return 1.0 if (code is not None and rl.IsMouseButtonDown(code)) else 0.0
    if isinstance(binding, MouseWheelBinding):
        return _mouse_wheel_strength(binding)
    if isinstance(binding, GamepadButtonBinding):
        if not rl.IsGamepadAvailable(binding.player):
            return 0.0
        code = MAP_GAMEPAD_BUTTONS.get(binding.button)
        return (
            1.0
            if (code is not None and rl.IsGamepadButtonDown(binding.player, code))
            else 0.0
        )
    if isinstance(binding, GamepadAxisBinding):
        return _gamepad_axis_strength(binding)
    return 1.0 if _touch_is_down(binding) else 0.0


def poll_binding_down(binding: InputBinding) -> bool:
    if isinstance(binding, KeyBinding):
        return bool(rl.IsKeyDown(binding.key)) and _modifiers_match(binding)
    if isinstance(binding, MouseButtonBinding):
        code = MAP_BUTTON_MOUSE.get(binding.button)
        return bool(code is not None and rl.IsMouseButtonDown(code))
    if isinstance(binding, MouseWheelBinding):
        return _mouse_wheel_strength(binding) > 0.0
    if isinstance(binding, GamepadButtonBinding):
        if not rl.IsGamepadAvailable(binding.player):
            return False
        code = MAP_GAMEPAD_BUTTONS.get(binding.button)
        return bool(code is not None and rl.IsGamepadButtonDown(binding.player, code))
    if isinstance(binding, GamepadAxisBinding):
        return _gamepad_axis_strength(binding) >= binding.threshold
    return _touch_is_down(binding)


def poll_binding_pressed(
    binding: InputBinding, prev_analog_down: dict[InputBinding, bool]
) -> bool:
    if isinstance(binding, KeyBinding):
        return bool(rl.IsKeyPressed(binding.key)) and _modifiers_match(binding)
    if isinstance(binding, MouseButtonBinding):
        code = MAP_BUTTON_MOUSE.get(binding.button)
        return bool(code is not None and rl.IsMouseButtonPressed(code))
    if isinstance(binding, GamepadButtonBinding):
        if not rl.IsGamepadAvailable(binding.player):
            return False
        code = MAP_GAMEPAD_BUTTONS.get(binding.button)
        return bool(
            code is not None and rl.IsGamepadButtonPressed(binding.player, code)
        )
    cur = poll_binding_down(binding)
    prev = prev_analog_down.get(binding, False)
    return cur and not prev


def poll_binding_released(
    binding: InputBinding, prev_analog_down: dict[InputBinding, bool]
) -> bool:
    if isinstance(binding, KeyBinding):
        return bool(rl.IsKeyReleased(binding.key))
    if isinstance(binding, MouseButtonBinding):
        code = MAP_BUTTON_MOUSE.get(binding.button)
        return bool(code is not None and rl.IsMouseButtonReleased(code))
    if isinstance(binding, GamepadButtonBinding):
        if not rl.IsGamepadAvailable(binding.player):
            return False
        code = MAP_GAMEPAD_BUTTONS.get(binding.button)
        return bool(
            code is not None and rl.IsGamepadButtonReleased(binding.player, code)
        )
    cur = poll_binding_down(binding)
    prev = prev_analog_down.get(binding, False)
    return (not cur) and prev


def poll_binding_repeat(binding: InputBinding) -> bool:
    if isinstance(binding, KeyBinding):
        return bool(rl.IsKeyPressedRepeat(binding.key)) and _modifiers_match(binding)
    return False
