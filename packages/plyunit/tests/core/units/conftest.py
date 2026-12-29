from __future__ import annotations

import pytest

from plyunit.core.units.unit import Unit
from plyunit.core.units.unit_registry import NoResultFound


class Window(Unit):
    """Minimal stand-in for the Window service (``@Window``)."""

    alpha: float = 1.0


@pytest.fixture(autouse=True)
def fake_window():
    """Register a fake ``@Window`` so ``NodeUnit.render_alpha`` resolves."""
    probe = Unit(name="probe")
    registry = probe.global_units
    try:
        existing = registry.one("@Window")
    except NoResultFound:
        existing = None
    if existing is not None:
        yield existing
        return
    window = Window(name="Window", is_unique=True)
    registry.register(window)
    try:
        yield window
    finally:
        registry.unregister(window)
