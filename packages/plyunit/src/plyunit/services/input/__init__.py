"""Input types, action-event data, and raylib input services."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from ._events import AxisBinding, InputEvents, MouseEvents
    from ._gamepad import Gamepad
    from ._mouse import Mouse
    from ._touch import Touch
    from ._types import CursorShape, GamepadAxis, GamepadButton, MouseButton
    from .exceptions import InputError
    from .service import Input

__all__ = (
    "AxisBinding",
    "CursorShape",
    "Gamepad",
    "GamepadAxis",
    "GamepadButton",
    "Input",
    "InputError",
    "InputEvents",
    "Mouse",
    "MouseButton",
    "MouseEvents",
    "Touch",
)


__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Gamepad": "plyunit.services.input._gamepad",
        "Input": "plyunit.services.input.service",
        "InputError": "plyunit.services.input.exceptions",
        "Mouse": "plyunit.services.input._mouse",
        "Touch": "plyunit.services.input._touch",
        "CursorShape": "plyunit.services.input._types",
        "GamepadAxis": "plyunit.services.input._types",
        "GamepadButton": "plyunit.services.input._types",
        "MouseButton": "plyunit.services.input._types",
        "AxisBinding": "plyunit.services.input._events",
        "InputEvents": "plyunit.services.input._events",
        "MouseEvents": "plyunit.services.input._events",
    },
    global_dict=globals(),
    all_exports=__all__,
)
