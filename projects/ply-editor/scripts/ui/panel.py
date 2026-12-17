"""Base class for editor UI panels."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import plyunit
from scripts.app.context import Context


class Panel(ABC):
    """Base class for docked or floating pieces of editor UI.

    Panels are thin views: they read shared state from the context and
    publish intents on the event bus. Both are handed in explicitly at
    construction — no hidden lookups, so a panel can also be built in
    tests with fakes.

    Args:
        ctx: The shared app state hub.
        bus: The event bus used to publish user intents.
    """

    def __init__(self, ctx: Context, bus: plyunit.EventBus) -> None:
        self.ctx = ctx
        self.bus = bus

    @abstractmethod
    def draw(self) -> Any:
        """Draw the panel.

        Docked panels draw content only (the caller owns
        ``imgui.begin``/``imgui.end``). Floating panels own their whole
        window.
        """
