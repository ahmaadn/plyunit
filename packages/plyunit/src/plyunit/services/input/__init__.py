"""Input types, action-event data, and raylib input services."""

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from ._types import CursorShape, GamepadAxis, GamepadButton, MouseButton
    from .action_event import AxisBinding, InputEvents, MouseEvents
    from .gamepad import Gamepad
    from .input import Input
    from .mouse import Mouse
    from .touch import Touch

__all__ = (
    "AxisBinding",
    "CursorShape",
    "Gamepad",
    "GamepadAxis",
    "GamepadButton",
    "Input",
    "InputEvents",
    "Mouse",
    "MouseButton",
    "MouseEvents",
    "Touch",
)


__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Gamepad": "plyunit.services.input.gamepad",
        "Input": "plyunit.services.input.input",
        "Mouse": "plyunit.services.input.mouse",
        "Touch": "plyunit.services.input.touch",

        "CursorShape": "plyunit.services.input._types",
        "GamepadAxis": "plyunit.services.input._types",
        "GamepadButton": "plyunit.services.input._types",
        "MouseButton": "plyunit.services.input._types",

        "AxisBinding": "plyunit.services.input.action_event",
        "InputEvents": "plyunit.services.input.action_event",
        "MouseEvents": "plyunit.services.input.action_event",


    },
    global_dict=globals(),
    all_exports=__all__,
)
