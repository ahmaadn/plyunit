"""Cross-device input binding types and JSON serialization helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar, Literal, get_args

from raylib.enums import KeyboardKey

from ._types import GamepadAxis, GamepadButton, MouseButton

__all__ = (
    "GamepadAxisBinding",
    "GamepadButtonBinding",
    "InputBinding",
    "InputDeviceName",
    "KeyBinding",
    "MouseButtonBinding",
    "MouseWheelBinding",
    "TouchBinding",
    "binding_from_dict",
    "binding_to_dict",
)

type InputDeviceName = Literal["keyboard", "mouse", "gamepad", "touch"]

_MODIFIER_FIELDS: tuple[str, ...] = (
    "left_ctrl",
    "right_ctrl",
    "left_shift",
    "right_shift",
    "left_alt",
    "right_alt",
    "left_super",
    "right_super",
    "ctrl",
    "shift",
    "alt",
    "super",
)


@dataclass(frozen=True, slots=True)
class KeyBinding:
    key: int
    left_ctrl: bool = False
    right_ctrl: bool = False
    left_shift: bool = False
    right_shift: bool = False
    left_alt: bool = False
    right_alt: bool = False
    left_super: bool = False
    right_super: bool = False
    ctrl: bool = False
    shift: bool = False
    alt: bool = False
    super: bool = False

    # Pre-built keyboard binding constants matching ``raylib.enums.KeyboardKey``.
    KEY_NULL: ClassVar[KeyBinding]
    KEY_APOSTROPHE: ClassVar[KeyBinding]
    KEY_COMMA: ClassVar[KeyBinding]
    KEY_MINUS: ClassVar[KeyBinding]
    KEY_PERIOD: ClassVar[KeyBinding]
    KEY_SLASH: ClassVar[KeyBinding]
    KEY_ZERO: ClassVar[KeyBinding]
    KEY_ONE: ClassVar[KeyBinding]
    KEY_TWO: ClassVar[KeyBinding]
    KEY_THREE: ClassVar[KeyBinding]
    KEY_FOUR: ClassVar[KeyBinding]
    KEY_FIVE: ClassVar[KeyBinding]
    KEY_SIX: ClassVar[KeyBinding]
    KEY_SEVEN: ClassVar[KeyBinding]
    KEY_EIGHT: ClassVar[KeyBinding]
    KEY_NINE: ClassVar[KeyBinding]
    KEY_SEMICOLON: ClassVar[KeyBinding]
    KEY_EQUAL: ClassVar[KeyBinding]
    KEY_A: ClassVar[KeyBinding]
    KEY_B: ClassVar[KeyBinding]
    KEY_C: ClassVar[KeyBinding]
    KEY_D: ClassVar[KeyBinding]
    KEY_E: ClassVar[KeyBinding]
    KEY_F: ClassVar[KeyBinding]
    KEY_G: ClassVar[KeyBinding]
    KEY_H: ClassVar[KeyBinding]
    KEY_I: ClassVar[KeyBinding]
    KEY_J: ClassVar[KeyBinding]
    KEY_K: ClassVar[KeyBinding]
    KEY_L: ClassVar[KeyBinding]
    KEY_M: ClassVar[KeyBinding]
    KEY_N: ClassVar[KeyBinding]
    KEY_O: ClassVar[KeyBinding]
    KEY_P: ClassVar[KeyBinding]
    KEY_Q: ClassVar[KeyBinding]
    KEY_R: ClassVar[KeyBinding]
    KEY_S: ClassVar[KeyBinding]
    KEY_T: ClassVar[KeyBinding]
    KEY_U: ClassVar[KeyBinding]
    KEY_V: ClassVar[KeyBinding]
    KEY_W: ClassVar[KeyBinding]
    KEY_X: ClassVar[KeyBinding]
    KEY_Y: ClassVar[KeyBinding]
    KEY_Z: ClassVar[KeyBinding]
    KEY_LEFT_BRACKET: ClassVar[KeyBinding]
    KEY_BACKSLASH: ClassVar[KeyBinding]
    KEY_RIGHT_BRACKET: ClassVar[KeyBinding]
    KEY_GRAVE: ClassVar[KeyBinding]
    KEY_SPACE: ClassVar[KeyBinding]
    KEY_ESCAPE: ClassVar[KeyBinding]
    KEY_ENTER: ClassVar[KeyBinding]
    KEY_TAB: ClassVar[KeyBinding]
    KEY_BACKSPACE: ClassVar[KeyBinding]
    KEY_INSERT: ClassVar[KeyBinding]
    KEY_DELETE: ClassVar[KeyBinding]
    KEY_RIGHT: ClassVar[KeyBinding]
    KEY_LEFT: ClassVar[KeyBinding]
    KEY_DOWN: ClassVar[KeyBinding]
    KEY_UP: ClassVar[KeyBinding]
    KEY_PAGE_UP: ClassVar[KeyBinding]
    KEY_PAGE_DOWN: ClassVar[KeyBinding]
    KEY_HOME: ClassVar[KeyBinding]
    KEY_END: ClassVar[KeyBinding]
    KEY_CAPS_LOCK: ClassVar[KeyBinding]
    KEY_SCROLL_LOCK: ClassVar[KeyBinding]
    KEY_NUM_LOCK: ClassVar[KeyBinding]
    KEY_PRINT_SCREEN: ClassVar[KeyBinding]
    KEY_PAUSE: ClassVar[KeyBinding]
    KEY_F1: ClassVar[KeyBinding]
    KEY_F2: ClassVar[KeyBinding]
    KEY_F3: ClassVar[KeyBinding]
    KEY_F4: ClassVar[KeyBinding]
    KEY_F5: ClassVar[KeyBinding]
    KEY_F6: ClassVar[KeyBinding]
    KEY_F7: ClassVar[KeyBinding]
    KEY_F8: ClassVar[KeyBinding]
    KEY_F9: ClassVar[KeyBinding]
    KEY_F10: ClassVar[KeyBinding]
    KEY_F11: ClassVar[KeyBinding]
    KEY_F12: ClassVar[KeyBinding]
    KEY_LEFT_SHIFT: ClassVar[KeyBinding]
    KEY_LEFT_CONTROL: ClassVar[KeyBinding]
    KEY_LEFT_ALT: ClassVar[KeyBinding]
    KEY_LEFT_SUPER: ClassVar[KeyBinding]
    KEY_RIGHT_SHIFT: ClassVar[KeyBinding]
    KEY_RIGHT_CONTROL: ClassVar[KeyBinding]
    KEY_RIGHT_ALT: ClassVar[KeyBinding]
    KEY_RIGHT_SUPER: ClassVar[KeyBinding]
    KEY_KB_MENU: ClassVar[KeyBinding]
    KEY_KP_0: ClassVar[KeyBinding]
    KEY_KP_1: ClassVar[KeyBinding]
    KEY_KP_2: ClassVar[KeyBinding]
    KEY_KP_3: ClassVar[KeyBinding]
    KEY_KP_4: ClassVar[KeyBinding]
    KEY_KP_5: ClassVar[KeyBinding]
    KEY_KP_6: ClassVar[KeyBinding]
    KEY_KP_7: ClassVar[KeyBinding]
    KEY_KP_8: ClassVar[KeyBinding]
    KEY_KP_9: ClassVar[KeyBinding]
    KEY_KP_DECIMAL: ClassVar[KeyBinding]
    KEY_KP_DIVIDE: ClassVar[KeyBinding]
    KEY_KP_MULTIPLY: ClassVar[KeyBinding]
    KEY_KP_SUBTRACT: ClassVar[KeyBinding]
    KEY_KP_ADD: ClassVar[KeyBinding]
    KEY_KP_ENTER: ClassVar[KeyBinding]
    KEY_KP_EQUAL: ClassVar[KeyBinding]
    KEY_BACK: ClassVar[KeyBinding]
    KEY_MENU: ClassVar[KeyBinding]
    KEY_VOLUME_UP: ClassVar[KeyBinding]
    KEY_VOLUME_DOWN: ClassVar[KeyBinding]

    def with_mods(
        self,
        *,
        ctrl: bool = False,
        shift: bool = False,
        alt: bool = False,
        super: bool = False,
        left_ctrl: bool = False,
        right_ctrl: bool = False,
        left_shift: bool = False,
        right_shift: bool = False,
        left_alt: bool = False,
        right_alt: bool = False,
        left_super: bool = False,
        right_super: bool = False,
    ) -> KeyBinding:
        """Return a new binding for the same key with the given modifiers."""
        return KeyBinding(
            key=self.key,
            left_ctrl=left_ctrl,
            right_ctrl=right_ctrl,
            left_shift=left_shift,
            right_shift=right_shift,
            left_alt=left_alt,
            right_alt=right_alt,
            left_super=left_super,
            right_super=right_super,
            ctrl=ctrl,
            shift=shift,
            alt=alt,
            super=super,
        )


for _member in KeyboardKey:
    setattr(KeyBinding, _member.name, KeyBinding(int(_member)))


@dataclass(frozen=True, slots=True)
class MouseButtonBinding:
    button: MouseButton

    # Pre-built mouse button binding constants matching ``MouseButton``.
    left: ClassVar[MouseButtonBinding]
    right: ClassVar[MouseButtonBinding]
    middle: ClassVar[MouseButtonBinding]
    side: ClassVar[MouseButtonBinding]
    extra: ClassVar[MouseButtonBinding]
    forward: ClassVar[MouseButtonBinding]
    back: ClassVar[MouseButtonBinding]


for _button_name in get_args(MouseButton):
    setattr(MouseButtonBinding, _button_name, MouseButtonBinding(_button_name))


@dataclass(frozen=True, slots=True)
class MouseWheelBinding:
    direction: Literal[-1, 1] = 1
    threshold: float = 0.0


@dataclass(frozen=True, slots=True)
class GamepadButtonBinding:
    button: GamepadButton
    player: int = 0


@dataclass(frozen=True, slots=True)
class GamepadAxisBinding:
    axis: GamepadAxis
    player: int = 0
    direction: Literal[-1, 1] = 1
    threshold: float = 0.5
    deadzone: float = 0.15


@dataclass(frozen=True, slots=True)
class TouchBinding:
    pointer_index: int = 0


type InputBinding = (
    KeyBinding
    | MouseButtonBinding
    | MouseWheelBinding
    | GamepadButtonBinding
    | GamepadAxisBinding
    | TouchBinding
)


def binding_to_dict(binding: InputBinding) -> dict[str, Any]:
    if isinstance(binding, KeyBinding):
        data: dict[str, Any] = {"type": "key", "key": int(binding.key)}
        for field_name in _MODIFIER_FIELDS:
            if getattr(binding, field_name):
                data[field_name] = True
        return data
    if isinstance(binding, MouseButtonBinding):
        return {"type": "mouse_button", "button": binding.button}
    if isinstance(binding, MouseWheelBinding):
        return {
            "type": "mouse_wheel",
            "direction": int(binding.direction),
            "threshold": float(binding.threshold),
        }
    if isinstance(binding, GamepadButtonBinding):
        return {
            "type": "gamepad_button",
            "button": binding.button,
            "player": int(binding.player),
        }
    if isinstance(binding, GamepadAxisBinding):
        return {
            "type": "gamepad_axis",
            "axis": binding.axis,
            "player": int(binding.player),
            "direction": int(binding.direction),
            "threshold": float(binding.threshold),
            "deadzone": float(binding.deadzone),
        }
    return {"type": "touch", "pointer_index": int(binding.pointer_index)}


def binding_from_dict(data: Any) -> InputBinding:
    if not isinstance(data, dict):
        raise ValueError(f"binding entry must be a dict, got {type(data).__name__}")
    kind = data.get("type")
    if kind == "key":
        key = data.get("key")
        if isinstance(key, bool) or not isinstance(key, int):
            raise ValueError("KeyBinding 'key' must be an int")
        mods: dict[str, bool] = {}
        for field_name in _MODIFIER_FIELDS:
            if field_name in data:
                val = data[field_name]
                if not isinstance(val, bool):
                    raise ValueError(f"KeyBinding {field_name!r} must be a bool")
                mods[field_name] = val
        return KeyBinding(
            key=key,
            left_ctrl=mods.get("left_ctrl", False),
            right_ctrl=mods.get("right_ctrl", False),
            left_shift=mods.get("left_shift", False),
            right_shift=mods.get("right_shift", False),
            left_alt=mods.get("left_alt", False),
            right_alt=mods.get("right_alt", False),
            left_super=mods.get("left_super", False),
            right_super=mods.get("right_super", False),
            ctrl=mods.get("ctrl", False),
            shift=mods.get("shift", False),
            alt=mods.get("alt", False),
            super=mods.get("super", False),
        )
    if kind == "mouse_button":
        button = data.get("button")
        if not isinstance(button, str):
            raise ValueError("MouseButtonBinding 'button' must be a string")
        return MouseButtonBinding(button=button)  # type: ignore[arg-type]
    if kind == "mouse_wheel":
        direction = data.get("direction", 1)
        if direction not in (-1, 1):
            raise ValueError("MouseWheelBinding 'direction' must be -1 or 1")
        threshold = float(data.get("threshold", 0.0))
        return MouseWheelBinding(direction=direction, threshold=threshold)
    if kind == "gamepad_button":
        button = data.get("button")
        if not isinstance(button, str):
            raise ValueError("GamepadButtonBinding 'button' must be a string")
        player = data.get("player", 0)
        if isinstance(player, bool) or not isinstance(player, int) or player < 0:
            raise ValueError("GamepadButtonBinding 'player' must be a non-negative int")
        return GamepadButtonBinding(button=button, player=player)  # type: ignore[arg-type]
    if kind == "gamepad_axis":
        axis = data.get("axis")
        if not isinstance(axis, str):
            raise ValueError("GamepadAxisBinding 'axis' must be a string")
        player = data.get("player", 0)
        if isinstance(player, bool) or not isinstance(player, int) or player < 0:
            raise ValueError("GamepadAxisBinding 'player' must be a non-negative int")
        direction = data.get("direction", 1)
        if direction not in (-1, 1):
            raise ValueError("GamepadAxisBinding 'direction' must be -1 or 1")
        threshold = float(data.get("threshold", 0.5))
        deadzone = float(data.get("deadzone", 0.15))
        if not (0.0 <= deadzone < 1.0):
            raise ValueError("GamepadAxisBinding 'deadzone' must be in [0.0, 1.0)")
        return GamepadAxisBinding(
            axis=axis,  # type: ignore[arg-type]
            player=player,
            direction=direction,
            threshold=threshold,
            deadzone=deadzone,
        )
    if kind == "touch":
        pointer_index = data.get("pointer_index", 0)
        if (
            isinstance(pointer_index, bool)
            or not isinstance(pointer_index, int)
            or pointer_index < 0
        ):
            raise ValueError("TouchBinding 'pointer_index' must be a non-negative int")
        return TouchBinding(pointer_index=pointer_index)
    raise ValueError(f"unknown input binding type: {kind!r}")
