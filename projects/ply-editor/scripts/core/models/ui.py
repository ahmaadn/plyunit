"""Ephemeral UI state: never persisted, replaced as needed."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum, auto

__all__ = ("StatusType", "UIState")


class StatusType(IntEnum):
    """Severity of a status-bar message."""

    NONE = auto()
    INFO = auto()
    WARNING = auto()
    ERROR = auto()


@dataclass
class UIState:
    """Ephemeral status-bar state."""

    status_msg: str = ""
    status_type: StatusType = StatusType.NONE

    def set_status(self, message: str, status: StatusType | None = None) -> None:
        """Replace the status-bar message and optional severity."""
        self.status_msg = message
        if isinstance(status, StatusType):
            self.status_type = status
