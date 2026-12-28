"""Cross-device input binding types and JSON serialization helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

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


@dataclass(frozen=True, slots=True)
class KeyBinding:
    key: int


@dataclass(frozen=True, slots=True)
class MouseButtonBinding:
    button: MouseButton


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
        return {"type": "key", "key": int(binding.key)}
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
        return KeyBinding(key=key)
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
