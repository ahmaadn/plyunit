from __future__ import annotations

from typing import NamedTuple


class MouseEvents(NamedTuple):
    """A mouse button with its pre-built ``mouse.*`` event names."""

    action: str
    code: int
    pressed: str
    down: str
    released: str

    @classmethod
    def for_action(cls, action: str, code: int) -> MouseEvents:
        """Build the event names for ``action``.

        Args:
            action: Name of the action.
            code: raylib mouse button constant.

        Returns:
            MouseEvents: The three event names for the action.
        """
        return cls(
            action=action,
            code=code,
            pressed=f"mouse.{action}.pressed",
            down=f"mouse.{action}.down",
            released=f"mouse.{action}.released",
        )
