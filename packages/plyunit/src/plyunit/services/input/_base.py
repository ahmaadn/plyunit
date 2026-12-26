"""Shared base class for input services (edge-step gating & EventBus attach)."""

from __future__ import annotations

import logging
from typing import Any

from plyunit.core.units.service_unit import ServiceUnit


class _InputServiceBase(ServiceUnit):
    """Common ``ServiceUnit`` base for Input, Mouse, Touch, and Gamepad."""

    _app: Any
    _bus: Any
    emit_to_bus: bool

    def _attach_event_bus(self, app: Any, log: logging.Logger) -> None:
        """Bind ``@EventBus`` if available, disabling ``emit_to_bus`` otherwise."""
        bus = app.one_or_none("@EventBus", scope="global")
        if bus is not None:
            self._bus = bus
            return
        self._bus = None
        if getattr(self, "emit_to_bus", False):
            self.emit_to_bus = False
            log.info("Event bus not found; emit_to_bus auto-disabled")

    def on_attach(self, app: Any) -> None:
        """Remember the owning app and attach to ``@EventBus`` when used."""
        self._app = app
        if hasattr(self, "emit_to_bus"):
            self._attach_event_bus(app, logging.getLogger(type(self).__module__))

    def on_detach(self, app: Any) -> None:
        """Forget the owning app and cached EventBus."""
        self._app = None
        if hasattr(self, "_bus"):
            self._bus = None

    def _allow_edge(self) -> bool:
        """Check whether edge polling is allowed on this substep.

        Returns ``True`` when there is no App (e.g. isolated unit
        tests) or when this is the first fixed step within the
        current wall-clock frame.

        Returns:
            bool: ``True`` if edge polling is allowed.
        """
        return self._app is None or bool(self._app.is_first_fixed_step)
